"""AI decision logging injected into hlboot*.dat (patch id `ai-log`).

Technique: append new functions; redirect existing `Call` ops to them by changing only the
function index. No existing op is inserted/removed, so jump offsets never change.

Output: one line per event appended to game.log via lib.Log.fileLog:
    AIMOD {e : pick, f : Smugglers, t : 812.3, ...}
Parse with `mod log`. All ids are resolved by name, so this works on both boot files.
"""
import struct
import sys
from pathlib import Path

from crashlink.core import (DebugInfo, Enum, Fun, Function, Obj, Opcode, Reg, SerialisableF64, Type, VarInt,
                            fileRef, fIndex, floatRef, tIndex)
from crashlink.opcodes import opcodes

import logschema

KIND = {'void': 0, 'i32': 3, 'f64': 6, 'bool': 7, 'bytes': 8, 'dyn': 9, 'dynobj': 16}

_SRC_MOD_CACHE = {}


def _src_mod(f):
    """The rule module name of frame f: its file stem, the package name for a package's __init__ (rules/bkcamp/)."""
    fn = f.f_code.co_filename
    mod = _SRC_MOD_CACHE.get(fn)
    if mod is None:
        p = Path(fn)
        mod = p.parent.name if p.stem == '__init__' else p.stem
        _SRC_MOD_CACHE[fn] = mod
    return mod


def _op_src():
    """'rule.py:line' of the rule code emitting an op (helpers in inject / common are skipped: 'common.py:L <- rule.py:L'
    when the op comes from a common helper)."""
    f = sys._getframe(2)
    parts = []
    while f is not None:
        mod = _src_mod(f)
        if mod != 'inject':
            parts.append(f'{mod}:{f.f_lineno}')
            if mod not in ('common', 'aware'):
                break
        f = f.f_back
    return ' <- '.join(parts[-3:]) if parts else '?'


def _trap_src():
    """Name of the rule building this trap: the nearest `build_*` (else module.function) on the Python stack.
    A module's RULE_LOG_GROUP preserves emitted log identities across file moves; source locations still use
    _src_mod's physical filename."""
    f = sys._getframe(2)
    first = None
    while f is not None:
        name = f.f_code.co_name
        mod = _src_mod(f)
        log_group = f.f_globals.get('RULE_LOG_GROUP', mod)
        if first is None and mod != 'inject':
            first = f'{log_group}.{name}'
        if name.startswith('build_') or name in ('safe_heal', 'pick_life', 'no_regen_heal'):
            return f'{log_group}.{name}'
        f = f.f_back
    return first or 'unknown'


class Ctx:
    """Name -> id lookups for one Bytecode image."""

    def __init__(self, code):
        self.code = code
        self.funcs = {}
        for f in code.functions:
            try:
                self.funcs.setdefault(code.full_func_name(f), f)
            except Exception:
                pass
        self.objs = {}  # enums first so classes win on a name clash (an enum is also called 'String')
        for cls in (Enum, Obj):
            self.objs.update({t.definition.name.resolve(code): i for i, t in enumerate(code.types)
                              if isinstance(t.definition, cls)})
        self.kinds = {}
        for i, t in enumerate(code.types):
            self.kinds.setdefault(t.kind.value, i)
        self._strings = {}
        self._strings_len = 0
        self._globals = None
        self._globals_scanned = 0
        self._fields = {}
        self._ints = None
        self._ints_len = 0
        self._ints_list = None
        self._floats = None
        self._floats_len = 0
        self._floats_list = None
        self._once = {}
        self._emitted_ids = set()
        self._built_fbs = {}
        self._alloc_fid = None

    def _scan_globals(self):
        funcs = self.code.functions
        if self._globals is None or len(funcs) < self._globals_scanned:
            self._globals = {}
            self._globals_scanned = 0
        sd = self._globals.setdefault
        for f in funcs[self._globals_scanned:]:
            regs = f.regs
            for op in f.ops:
                if op.op == 'GetGlobal':
                    df = op.df
                    sd(regs[df['dst'].value].value, df['global'].value)
        self._globals_scanned = len(funcs)

    def global_of(self, type_name):
        """Global index holding the static object of a class (found from existing GetGlobal ops)."""
        t = self.t(type_name)
        funcs = self.code.functions
        if self._globals is None or len(funcs) < self._globals_scanned:
            self._scan_globals()
        g = self._globals.get(t)
        if g is None and len(funcs) > self._globals_scanned:
            self._scan_globals()
            g = self._globals.get(t)
        if g is None:
            raise ValueError(f'no global of type {type_name}')
        return g

    def _obj_fields(self, obj_type):
        entry = self._fields.get(obj_type)
        if entry is None:
            code = self.code
            fields = code.types[obj_type].definition.resolve_fields(code)
            by_name = {}
            first_type = {}
            for i, f in enumerate(fields):
                fn = f.name.resolve(code)
                if fn in by_name:
                    by_name[fn] = -1
                else:
                    by_name[fn] = i
                    first_type[fn] = f.type.value
            entry = (fields, by_name, first_type)
            self._fields[obj_type] = entry
        return entry

    def field_info(self, obj_type, name):
        fields, by_name, _ = self._obj_fields(obj_type)
        idx = by_name.get(name, -1)
        if idx < 0:
            raise ValueError(f'field {name} not found on t@{obj_type}')
        return idx, fields[idx].type.value

    def field_type(self, obj_type, name):
        return self.field_info(obj_type, name)[1]

    def fn(self, name):
        if name not in self.funcs:
            raise ValueError(f'function not found: {name}')
        return self.funcs[name]

    def t(self, name):
        return self.kinds[KIND[name]] if name in KIND else self.objs[name]

    def field(self, obj_type, name):
        return self.field_info(obj_type, name)[0]

    def s(self, text):
        """String-table index (for DynGet/DynSet field names and String ops)."""
        vals = self.code.strings.value
        idx = self._strings.get(text)
        if idx is not None and idx < len(vals) and vals[idx] == text:
            return idx
        n = len(vals)
        if n < self._strings_len:
            self._strings.clear()
            self._strings_len = 0
        if n > self._strings_len:
            sd = self._strings.setdefault
            for i in range(self._strings_len, n):
                sd(vals[i], i)
            self._strings_len = n
            idx = self._strings.get(text)
            if idx is not None:
                return idx
        idx = len(vals)
        vals.append(text)
        self._strings[text] = idx
        self._strings_len = idx + 1
        return idx

    def i32(self, value):
        """Int-table index for signed/unsigned 32-bit integer `value` (deduplicated against code.ints)."""
        if not -(1 << 31) <= value < (1 << 32):
            raise ValueError('Integer pool value must fit an i32 or raw u32 word')
        raw = value & 0xFFFFFFFF
        ints = self.code.ints
        cache = self._ints
        if cache is None or self._ints_list is not ints or len(ints) < self._ints_len:
            cache = self._ints = {}
            self._ints_len = 0
            self._ints_list = ints
        idx = cache.get(raw)
        if idx is not None and idx < len(ints) and (ints[idx].value & 0xFFFFFFFF) == raw:
            return idx
        n = len(ints)
        if n > self._ints_len:
            sd = cache.setdefault
            for i in range(self._ints_len, n):
                sd(ints[i].value & 0xFFFFFFFF, i)
            self._ints_len = n
            idx = cache.get(raw)
            if idx is not None:
                return idx
        idx = self.code.add_i32(value).value
        cache[raw] = idx
        self._ints_len = len(ints)
        return idx

    def f64(self, value):
        """Float-table index for IEEE-754 f64 `value` (bit-exact deduplication against code.floats)."""
        v = float(value)
        key = struct.pack('<d', v)
        fl = self.code.floats
        cache = self._floats
        if cache is None or self._floats_list is not fl or len(fl) < self._floats_len:
            cache = self._floats = {}
            self._floats_len = 0
            self._floats_list = fl
        idx = cache.get(key)
        if idx is not None and idx < len(fl) and struct.pack('<d', fl[idx].value) == key:
            return idx
        n = len(fl)
        if n > self._floats_len:
            sd = cache.setdefault
            for i in range(self._floats_len, n):
                sd(struct.pack('<d', fl[i].value), i)
            self._floats_len = n
            idx = cache.get(key)
            if idx is not None:
                return idx
        s = SerialisableF64()
        s.value = v
        fl.append(s)
        idx = floatRef(len(fl) - 1).value
        cache[key] = idx
        self._floats_len = len(fl)
        return idx

    def emit_once(self, key, builder_fn, new_ids=None):
        """Emit a shared HL helper function once per Ctx, caching its findex under `key` and registering it."""
        fid = self._once.get(key)
        if fid is None:
            fid = builder_fn(self)
            self._once[key] = fid
            self._emitted_ids.add(fid)
        if new_ids is not None:
            new_ids.add(fid)
        return fid


_OP_META = {}
for _oname, _ospec in opcodes.items():
    _wkeys, _rkeys, _rskeys, _refkeys, _allr = [], [], [], [], []
    for _fk, _ft in _ospec.items():
        if _ft == 'Reg':
            _allr.append(_fk)
            if _fk == 'dst' or (_oname == 'Trap' and _fk == 'exc'):
                _wkeys.append(_fk)
                if _oname in ('Incr', 'Decr'):
                    _rkeys.append(_fk)
            else:
                _rkeys.append(_fk)
                if _oname == 'Ref' and _fk == 'src':
                    _refkeys.append(_fk)
        elif _ft == 'Regs':
            _rskeys.append(_fk)
    _OP_META[_oname] = (tuple(_wkeys), tuple(_rkeys), tuple(_rskeys), tuple(_refkeys), tuple(_allr))


def _make_op(name, **kw):
    """Build a standalone Opcode (no symbolic jump fixups)."""
    o = Opcode(name, {})
    for field, typ in opcodes[name].items():
        v = Opcode.TYPE_MAP[typ]()
        if typ == 'Regs':
            v.value = [Reg(x) for x in kw[field]]
        else:
            v.value = kw[field]
        o.df[field] = v
    return o


class FB:
    """Tiny function builder. Jumps use labels resolved at build()."""

    def __init__(self, cx, arg_types, ret_type, fun_type=None):
        self.cx, self.code = cx, cx.code
        self.regs = list(arg_types)
        self.ret = ret_type
        self.fun_type = fun_type
        self.ops, self.fix, self.labels, self.srcs = [], [], {}, []
        self._prologue_ops, self._prologue_srcs = [], []
        self._const_i32, self._const_f64, self._const_str = {}, {}, {}
        self._nargs = len(arg_types)
        self.dyn_static = {}  # Dyn register from get() or dyn() -> the static type behind it (log contract tags)
        self._reg_remap = None

    def _prologue_op(self, name, **kw):
        self._prologue_ops.append(_make_op(name, **kw))
        if FB.TRACK_SRC:
            self._prologue_srcs.append(_op_src())

    def const_i32(self, value):
        """Immutable i32 register hoisted once into the function entry block (never mutate the returned register)."""
        raw = int(value) & 0xFFFFFFFF
        r = self._const_i32.get(raw)
        if r is None:
            r = self.reg(self.cx.t('i32'))
            self._prologue_op('Int', dst=r, ptr=self.cx.i32(int(value)))
            self._const_i32[raw] = r
        return r

    def const_f64(self, value):
        """Immutable f64 register hoisted once into the function entry block (never mutate the returned register)."""
        v = float(value)
        key = struct.pack('<d', v)
        r = self._const_f64.get(key)
        if r is None:
            r = self.reg(self.cx.t('f64'))
            self._prologue_op('Float', dst=r, ptr=self.cx.f64(v))
            self._const_f64[key] = r
        return r

    def string_const(self, text):
        """Immutable String register hoisted once into the function entry block (never mutate the returned register)."""
        sp = self.cx.s(text)
        r = self._const_str.get(sp)
        if r is None:
            b = self.reg(self.cx.t('bytes'))
            n = self.const_i32(len(text.encode('utf-16-le')) // 2)
            r = self.reg(self.cx.t('String'))
            self._prologue_op('String', dst=b, ptr=sp)
            self._prologue_op('Call2', dst=r, fun=self.cx.fn('$String.__alloc__').findex.value, arg0=b, arg1=n)
            self._const_str[sp] = r
        return r

    def reg(self, t):
        self.regs.append(t)
        return len(self.regs) - 1

    # rules.crumbs._crumb_begin: hook(fb) emitted before every Call op (step marker for `rfail`); None = off
    crumb = None
    _crumbing = False

    def op(self, name, **kw):
        if self.crumb is not None and name.startswith('Call') and not self._crumbing:
            self._crumbing = True
            try:
                self.crumb(self)
            finally:
                self._crumbing = False
        o = Opcode(name, {})
        for field, typ in opcodes[name].items():
            v = Opcode.TYPE_MAP[typ]()
            if typ == 'Regs':
                v.value = [Reg(x) for x in kw[field]]
            elif typ == 'JumpOffset':
                v.value = 0
                self.fix.append((len(self.ops), field, kw[field]))
            else:
                v.value = kw[field]
            o.df[field] = v
        self.ops.append(o)
        if FB.TRACK_SRC:
            self.srcs.append(_op_src())

    def label(self, name):
        """A jump target. Always a Label op: HL needs one at every backward-jump target, and a Label is a no-op at a
        forward one, so no caller has to know which kind it is making. A label is the Label op's own index."""
        if name in self.labels:  # a reused name would silently retarget every jump to it
            raise ValueError(f'duplicate label {name!r}')
        self.labels[name] = len(self.ops)
        self.op('Label')

    def string(self, text):
        b, n, r = self.reg(self.cx.t('bytes')), self.reg(self.cx.t('i32')), self.reg(self.cx.t('String'))
        self.op('String', dst=b, ptr=self.cx.s(text))
        self.op('Int', dst=n, ptr=self.cx.i32(len(text.encode('utf-16-le')) // 2))
        self.op('Call2', dst=r, fun=self.cx.fn('$String.__alloc__').findex.value, arg0=b, arg1=n)
        return r

    def dyn(self, r):
        """Register as Dyn, the way the Haxe compiler does it: ToDyn boxes primitives only;
        pointer types (obj, virtual, dynobj, enum, Null<T>, String...) are Mov'd as-is.
        (ToDyn on a pointer wraps it in a new box: DynGet/DynSet then hit the box, not the object.)"""
        if self.regs[r] == self.cx.t('dyn'):
            return r
        d = self.reg(self.cx.t('dyn'))
        kind = self.code.types[self.regs[r]].kind.value
        self.op('ToDyn' if kind in (1, 2, 3, 4, 5, 6, 7, 8, 13, 17) else 'Mov', dst=d, src=r)
        self.dyn_static[d] = self.regs[r]  # its log tag (logschema.reg_tag)
        return d

    def get(self, obj, *path):
        """Null-safe field path -> Dyn register (null if any link is null or the field is missing).
        Uses Reflect.field (returns null for unknown fields); DynGet would throw 'Invalid field access'."""
        st = self.regs[obj]
        cur = self.dyn(obj)
        for i, name in enumerate(path):
            st = self._field_type(st, name)
            nxt = self.reg(self.cx.t('dyn'))
            end = f'_g{len(self.ops)}_{i}'
            self.op('Null', dst=nxt)
            self.op('JNull', reg=cur, offset=end)
            self.op('Call2', dst=nxt, fun=self.cx.fn('$Reflect.field').findex.value, arg0=cur, arg1=self.string(name))
            self.label(end)
            cur = nxt
        if path and st is not None:
            self.dyn_static[cur] = st
        return cur

    def _field_type(self, t, name):
        """Static type of field `name` of class or virtual type t (inherited fields included), else None."""
        if t is None:
            return None
        if self.code.types[t].kind.value not in (11, 15):
            return None
        return self.cx._obj_fields(t)[2].get(name)

    # set by behave.install for the rule builds only (cleared after: the next boot file has other function ids):
    # hook(fb, exc, src) emits the handler's log; None = silent handler
    trap_hook = None
    BUILT = {}  # findex -> (building rule, {label: op index}, [op source]), for tools/bcheck.py
    TRACK_SRC = False  # bcheck sets it: record each op's rule source line

    def try_(self):
        """Start an exception trap; returns a token for end_try. Anything thrown inside is swallowed (logged as
        `trap` with the building function's name when trap_hook is set)."""
        exc, label = self.reg(self.cx.t('dyn')), f'_trap{len(self.ops)}'
        self.op('Trap', exc=exc, offset=label)
        return exc, label, _trap_src()

    def end_try(self, token):
        exc, label, src = token
        self.op('EndTrap', exc=exc)
        hook = FB.trap_hook
        if hook is None:
            self.label(label)  # handler = continue after the guarded block
            return
        done = f'_trapok{len(self.ops)}'
        self.op('JAlways', offset=done)  # normal path skips the handler's log
        self.label(label)
        hook(self, exc, src)
        self.label(done)

    def _optimize_and_compact(self):
        """Read-only constant / string / global-map CSE + entry-block hoisting + dead-register compaction.
        Only deduplicates registers provably written once and never taken by Ref; mutable registers are untouched."""
        if self.code is None or (not self.ops and not self._prologue_ops):
            return
        cx, code = self.cx, self.code
        nregs = len(self.regs)
        writes = [0] * nregs
        reads = [0] * nregs
        for r in range(self._nargs):
            writes[r] = 1
        set_globals = set()
        for seq in (self._prologue_ops, self.ops):
            for op in seq:
                wkeys, rkeys, rskeys, refkeys, _ = _OP_META[op.op]
                df = op.df
                for k in wkeys:
                    writes[df[k].value] += 1
                for k in refkeys:
                    writes[df[k].value] += 2
                for k in rkeys:
                    reads[df[k].value] += 1
                for k in rskeys:
                    for x in df[k].value:
                        reads[x.value] += 1
                if op.op == 'SetGlobal':
                    set_globals.add(df['global'].value)

        i32_t = cx.t('i32')
        f64_t = cx.t('f64')
        om_t = cx.objs.get('haxe.ds.ObjectMap')
        alloc_fid = cx._alloc_fid
        if alloc_fid is None:
            af = cx.funcs.get('$String.__alloc__')
            alloc_fid = cx._alloc_fid = af.findex.value if af is not None else -1

        safe_gmaps = set()
        if om_t is not None:
            from rules import common as _rc
            for g in _rc.globals_of(code).values():
                if g not in set_globals and g < len(code.global_types) and code.global_types[g].value == om_t:
                    safe_gmaps.add(g)

        # Single-write definition lookup in self.ops (plus _prologue_ops for Int lengths)
        str_def = {}
        int_def = {}
        pro_int = {}
        for op in self._prologue_ops:
            if op.op == 'Int':
                r = op.df['dst'].value
                if writes[r] == 1 and self.regs[r] == i32_t:
                    pro_int[r] = op.df['ptr'].value
        for i, op in enumerate(self.ops):
            o = op.op
            if o == 'String':
                r = op.df['dst'].value
                if writes[r] == 1:
                    str_def[r] = i
            elif o == 'Int':
                r = op.df['dst'].value
                if writes[r] == 1 and self.regs[r] == i32_t:
                    int_def[r] = i

        canon_i32 = dict(self._const_i32)
        canon_f64 = dict(self._const_f64)
        canon_str = dict(self._const_str)
        canon_gmap = {}
        hoist_int_ops, hoist_int_srcs = [], []
        hoist_flt_ops, hoist_flt_srcs = [], []
        hoist_gmap_ops, hoist_gmap_srcs = [], []
        hoist_str_ops, hoist_str_srcs = [], []
        remove_idx = set()
        cse_map = {}
        track = FB.TRACK_SRC and len(self.srcs) == len(self.ops)

        def _ensure_hoisted_i32(raw_u32, src_str):
            r_c = canon_i32.get(raw_u32)
            if r_c is not None:
                return r_c
            r_c = self.reg(i32_t)
            writes.append(1)
            reads.append(1)
            val = raw_u32 - (1 << 32) if raw_u32 >= (1 << 31) else raw_u32
            hoist_int_ops.append(_make_op('Int', dst=r_c, ptr=cx.i32(val)))
            if track:
                hoist_int_srcs.append(src_str)
            canon_i32[raw_u32] = r_c
            return r_c

        # 1. Read-only String literals (hoist 2+-use or already-prologued strings; never hoist 1-use strings)
        if alloc_fid >= 0:
            str_groups = {}
            strings_val = code.strings.value
            ints_val = code.ints
            for i, op in enumerate(self.ops):
                if op.op == 'Call2' and op.df['fun'].value == alloc_fid:
                    r = op.df['dst'].value
                    if writes[r] != 1:
                        continue
                    b = op.df['arg0'].value
                    n = op.df['arg1'].value
                    bi = str_def.get(b)
                    if bi is None:
                        continue
                    ni = int_def.get(n)
                    if ni is not None:
                        ip = self.ops[ni].df['ptr'].value
                    elif n in pro_int:
                        ip = pro_int[n]
                    else:
                        continue
                    sp = self.ops[bi].df['ptr'].value
                    raw_len = ints_val[ip].value & 0xFFFFFFFF
                    if raw_len == len(strings_val[sp].encode('utf-16-le')) // 2:
                        str_groups.setdefault(sp, []).append((i, bi, ni, r, b, n, raw_len))

            for sp, occs in str_groups.items():
                if sp not in canon_str and len(occs) < 2:
                    continue
                start_k = 0
                if sp not in canon_str:
                    i0, bi0, ni0, r0, b0, n0, raw_len = occs[0]
                    src0 = self.srcs[i0] if track else ''
                    n_reg = _ensure_hoisted_i32(raw_len, src0)
                    hoist_str_ops.append(_make_op('String', dst=b0, ptr=sp))
                    hoist_str_ops.append(_make_op('Call2', dst=r0, fun=alloc_fid, arg0=b0, arg1=n_reg))
                    if track:
                        hoist_str_srcs.append(src0)
                        hoist_str_srcs.append(src0)
                    remove_idx.add(i0)
                    reads[b0] -= 1
                    if reads[b0] == 0:
                        remove_idx.add(bi0)
                    reads[n0] -= 1
                    if ni0 is not None and reads[n0] == 0:
                        remove_idx.add(ni0)
                    canon_str[sp] = r0
                    start_k = 1
                rc = canon_str[sp]
                for i, bi, ni, r, b, n, _ in occs[start_k:]:
                    cse_map[r] = rc
                    remove_idx.add(i)
                    reads[b] -= 1
                    if reads[b] == 0:
                        remove_idx.add(bi)
                    reads[n] -= 1
                    if ni is not None and reads[n] == 0:
                        remove_idx.add(ni)

        # 2. Read-only Int, Float, and GetGlobal (ObjectMap) duplicates
        int_groups = {}
        flt_groups = {}
        gmap_groups = {}
        ints_val = code.ints
        flts_val = code.floats
        for i, op in enumerate(self.ops):
            if i in remove_idx:
                continue
            o = op.op
            if o == 'Int':
                r = op.df['dst'].value
                if writes[r] == 1 and self.regs[r] == i32_t:
                    raw = ints_val[op.df['ptr'].value].value & 0xFFFFFFFF
                    int_groups.setdefault(raw, []).append((i, r))
            elif o == 'Float':
                r = op.df['dst'].value
                if writes[r] == 1 and self.regs[r] == f64_t:
                    key = struct.pack('<d', flts_val[op.df['ptr'].value].value)
                    flt_groups.setdefault(key, []).append((i, r))
            elif o == 'GetGlobal':
                g = op.df['global'].value
                r = op.df['dst'].value
                if g in safe_gmaps and writes[r] == 1:
                    gmap_groups.setdefault(g, []).append((i, r))

        for raw, occs in int_groups.items():
            if raw not in canon_i32 and len(occs) < 2:
                continue
            start_k = 0
            if raw not in canon_i32:
                i0, r0 = occs[0]
                hoist_int_ops.append(self.ops[i0])
                if track:
                    hoist_int_srcs.append(self.srcs[i0])
                remove_idx.add(i0)
                canon_i32[raw] = r0
                start_k = 1
            rc = canon_i32[raw]
            for i, r in occs[start_k:]:
                cse_map[r] = rc
                remove_idx.add(i)

        for key, occs in flt_groups.items():
            if key not in canon_f64 and len(occs) < 2:
                continue
            start_k = 0
            if key not in canon_f64:
                i0, r0 = occs[0]
                hoist_flt_ops.append(self.ops[i0])
                if track:
                    hoist_flt_srcs.append(self.srcs[i0])
                remove_idx.add(i0)
                canon_f64[key] = r0
                start_k = 1
            rc = canon_f64[key]
            for i, r in occs[start_k:]:
                cse_map[r] = rc
                remove_idx.add(i)

        for g, occs in gmap_groups.items():
            if g not in canon_gmap and len(occs) < 2:
                continue
            start_k = 0
            if g not in canon_gmap:
                i0, r0 = occs[0]
                hoist_gmap_ops.append(self.ops[i0])
                if track:
                    hoist_gmap_srcs.append(self.srcs[i0])
                remove_idx.add(i0)
                canon_gmap[g] = r0
                start_k = 1
            rc = canon_gmap[g]
            for i, r in occs[start_k:]:
                cse_map[r] = rc
                remove_idx.add(i)

        pro_ops = self._prologue_ops + hoist_int_ops + hoist_flt_ops + hoist_gmap_ops + hoist_str_ops
        if not pro_ops and not remove_idx:
            return
        pro_srcs = (self._prologue_srcs + hoist_int_srcs + hoist_flt_srcs + hoist_gmap_srcs + hoist_str_srcs) if track else []

        final_ops = list(pro_ops)
        final_srcs = list(pro_srcs)
        old_to_new = {}
        for i, op in enumerate(self.ops):
            old_to_new[i] = len(final_ops)
            if i not in remove_idx:
                final_ops.append(op)
                if track:
                    final_srcs.append(self.srcs[i])
        old_to_new[len(self.ops)] = len(final_ops)

        for name in list(self.labels):
            self.labels[name] = old_to_new[self.labels[name]]
        self.fix[:] = [(old_to_new[idx], field, name) for idx, field, name in self.fix]

        # Apply CSE register substitution and compact dead registers
        if cse_map:
            cse_get = cse_map.get
            for op in final_ops:
                _, _, rskeys, _, allr = _OP_META[op.op]
                df = op.df
                for k in allr:
                    rv = df[k]
                    nv = cse_get(rv.value)
                    if nv is not None:
                        rv.value = nv
                for k in rskeys:
                    for rv in df[k].value:
                        nv = cse_get(rv.value)
                        if nv is not None:
                            rv.value = nv

        used = set(range(self._nargs))
        for op in final_ops:
            _, _, rskeys, _, allr = _OP_META[op.op]
            df = op.df
            for k in allr:
                used.add(df[k].value)
            for k in rskeys:
                for rv in df[k].value:
                    used.add(rv.value)

        if len(used) < len(self.regs):
            kept = sorted(used)
            compact = {old: new for new, old in enumerate(kept)}
            for op in final_ops:
                _, _, rskeys, _, allr = _OP_META[op.op]
                df = op.df
                for k in allr:
                    df[k].value = compact[df[k].value]
                for k in rskeys:
                    for rv in df[k].value:
                        rv.value = compact[rv.value]
            self._reg_remap = {
                old: compact[cse_map.get(old, old)]
                for old in range(len(self.regs))
                if cse_map.get(old, old) in compact
            }
            self.regs[:] = [self.regs[r] for r in kept]

        self.ops[:] = final_ops
        if track:
            self.srcs[:] = final_srcs
        self._prologue_ops.clear()
        self._prologue_srcs.clear()

    def build(self):
        self._optimize_and_compact()
        for idx, field, name in self.fix:
            self.ops[idx].df[field].value = self.labels[name] - (idx + 1)
        f = Function()
        f.findex = fIndex(_next_findex(self.code))
        f.regs = [tIndex(t) for t in self.regs]
        f.ops = self.ops
        f.type = tIndex(self.fun_type if self.fun_type is not None else _fun_type(self.code, self.regs[:self._nargs], self.ret))
        f.version = self.code.version.value
        f.has_debug = bool(self.code.has_debug_info)
        if f.has_debug:
            f.debuginfo = DebugInfo()
            f.debuginfo.value = [fileRef(0, 0) for _ in f.ops]
            f.nassigns, f.assigns = VarInt(0), []
        self.code.functions.append(f)
        fmap = self.code._findex_map
        if fmap is not None:
            fmap[f.findex.value] = f
        self.code._enum_global_map = None
        self.cx._built_fbs[f.findex.value] = self
        FB.BUILT[f.findex.value] = (_trap_src(), dict(self.labels), list(self.srcs))  # bcheck: findings -> source
        return f.findex.value


def _fun_type(code, args, ret):
    st = getattr(code, '_aimod_fun_types', None)  # [n types seen, {(arg_types, ret): type_idx}]
    types = code.types
    if st is None or st[0] > len(types):
        st = code._aimod_fun_types = [0, {}]
    n_seen, cache = st
    if n_seen < len(types):
        sd = cache.setdefault
        for i in range(n_seen, len(types)):
            existing = types[i]
            if existing.kind.value == 10:
                defn = existing.definition
                if isinstance(defn, Fun):
                    sd((tuple(a.value for a in defn.args), defn.ret.value), i)
        st[0] = len(types)
    key = (tuple(args), ret)
    idx = cache.get(key)
    if idx is not None:
        return idx
    fun = Fun()
    fun.args = [tIndex(a) for a in args]
    fun.ret = tIndex(ret)
    typ = Type()
    typ.kind.value = 10  # Fun
    typ.definition = fun
    types.append(typ)
    idx = len(types) - 1
    cache[key] = idx
    st[0] = len(types)
    return idx


# ------------------------------------------------------------------ helpers

def build_log(cx):
    """aimod_log(d: Dyn): d.t = appTime; fileLog.writeString('AIMOD ' + Std.string(d) + '\\n'); flush."""
    fb = FB(cx, [cx.t('dyn')], cx.t('void'))
    dolog = cx.fn('lib.$Log.doLog')
    log_t = cx.t('lib.$Log')
    g = next(op.df['global'].value for op in dolog.ops
             if op.op == 'GetGlobal' and dolog.regs[op.df['dst'].value].value == log_t)
    lg, fl, v = fb.reg(log_t), fb.reg(cx.t('sys.io.FileOutput')), fb.reg(cx.t('void'))
    from rules.thresholds import LOG_OFF  # test lever (scenario switch): the logger returns at once, no row is built or written
    if LOG_OFF:
        fb.op('Ret', ret=v)
        return fb.build()
    from rules import cost  # real time per section (row `cost`, rules/cost.py): this is the `log` slot, the whole row
    timed = cost.enabled()
    t0 = cost.now(fb, cx) if timed else None
    guard = fb.try_()
    fb.op('GetGlobal', dst=lg, **{'global': g})
    fb.op('Field', dst=fl, obj=lg, field=cx.field(log_t, 'fileLog'))
    fb.op('JNull', reg=fl, offset='end')
    tm = fb.reg(cx.t('f64'))
    fb.op('Call0', dst=tm, fun=cx.fn('$Const.get_appTime').findex.value)
    fb.op('DynSet', obj=0, field=cx.s('t'), src=tm)
    game_t = cx.t('$Game')  # g = Game.inst.state.time (game seconds; independent of speed)
    gs = fb.reg(game_t)
    gi = fb.reg(cx.field_type(game_t, 'inst'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    fb.op('Field', dst=gi, obj=gs, field=cx.field(game_t, 'inst'))
    fb.op('DynSet', obj=0, field=cx.s('g'), src=fb.get(gi, 'state', 'time'))
    body = fb.reg(cx.t('String'))
    fb.op('Call1', dst=body, fun=cx.fn('$Std.string').findex.value, arg0=0)
    add = cx.fn('$String.__add__').findex.value
    line = fb.reg(cx.t('String'))
    fb.op('Call2', dst=line, fun=add, arg0=fb.string('AIMOD '), arg1=body)
    fb.op('Call2', dst=line, fun=add, arg0=line, arg1=fb.string('\n'))
    enc = fb.reg(cx.t('haxe.io.Encoding'))
    fb.op('Null', dst=enc)
    fb.op('Call3', dst=v, fun=cx.fn('haxe.io.Output.writeString').findex.value, arg0=fl, arg1=line, arg2=enc)
    fb.op('Call1', dst=v, fun=cx.fn('sys.io.FileOutput.flush').findex.value, arg0=fl)
    fb.label('end')
    fb.end_try(guard)
    if timed:
        from aware import B
        cost.lap(fb, B(fb), cx, 'log', t0)
    fb.op('Ret', ret=v)
    return fb.build()


def build_ent(cx):
    """aimod_ent(e: Dyn) -> Dyn: {k: kind, o: owner.kind, p: placeName, x, y} or null."""
    fb = FB(cx, [cx.t('dyn')], cx.t('dyn'))
    out = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=out)
    guard = fb.try_()  # called from log rows inside vanilla's functions: an error gives null, not a throw into vanilla
    fb.op('JNull', reg=0, offset='end')
    obj = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=obj)
    for key, path in (('id', ('__uid',)), ('k', ('kind',)), ('o', ('_owner', 'kind')), ('p', ('placeName',)), ('x', ('posx',)), ('y', ('posy',))):
        fb.op('DynSet', obj=obj, field=cx.s(key), src=fb.get(0, *path))
    fb.op('Mov', dst=out, src=obj)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=out)
    return fb.build()


def build_str(cx, limit=240):
    """aimod_str(x: Dyn) -> Dyn: Std.string(x), truncated to `limit` chars (null stays null)."""
    code = cx.code
    fb = FB(cx, [cx.t('dyn')], cx.t('dyn'))
    out = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=out)
    fb.op('JNull', reg=0, offset='end')
    s = fb.reg(cx.t('String'))
    fb.op('Call1', dst=s, fun=cx.fn('$Std.string').findex.value, arg0=0)
    substr = cx.fn('String.substr')
    null_t = substr.type.resolve(code).definition.args[2].value
    n, lim, zero, nlim = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(null_t)
    fb.op('Field', dst=n, obj=s, field=cx.field(cx.t('String'), 'length'))
    fb.op('Int', dst=lim, ptr=cx.i32(limit))
    fb.op('JSLte', a=n, b=lim, offset='keep')
    fb.op('Int', dst=zero, ptr=cx.i32(0))
    fb.op('ToDyn', dst=nlim, src=lim)
    fb.op('Call3', dst=s, fun=substr.findex.value, arg0=s, arg1=zero, arg2=nlim)
    fb.label('keep')
    fb.op('Mov', dst=out, src=s)
    fb.label('end')
    fb.op('Ret', ret=out)
    return fb.build()


def build_fac(cx):
    """aimod_fac(x: Dyn) -> Dyn: faction kind of an AI module/controller/order/entity/faction."""
    fb = FB(cx, [cx.t('dyn')], cx.t('dyn'))
    out = fb.reg(cx.t('dyn'))
    for path in (('controller', 'owner', 'kind'), ('orders', 'controller', 'owner', 'kind'),
                 ('owner', 'kind'), ('_owner', 'kind')):
        fb.op('Mov', dst=out, src=fb.get(0, *path))
        skip = f'_f{len(fb.ops)}'
        fb.op('JNull', reg=out, offset=skip)
        fb.op('Ret', ret=out)
        fb.label(skip)
    fb.op('JNull', reg=fb.get(0, 'isAI'), offset='none')  # x is itself a faction
    fb.op('Mov', dst=out, src=fb.get(0, 'kind'))
    fb.op('Ret', ret=out)
    fb.label('none')
    fb.op('Null', dst=out)
    fb.op('Ret', ret=out)
    return fb.build()


def build_armu(cx):
    """aimod_armu(unit: Dyn, target: Dyn) -> String `id/distance/b`: the unit's id, its distance to the target (ints; -1
    without a target entity) and b when it is one of the target structure's besiegers, - when not (`?` for a null unit)."""
    from aware import B
    fb = FB(cx, [cx.t('dyn'), cx.t('dyn')], cx.t('String'))
    b = B(fb)
    out = fb.reg(cx.t('String'))
    fb.op('Mov', dst=out, src=fb.string('?'))
    fb.op('JNull', reg=0, offset='end')
    add = cx.fn('$String.__add__').findex.value
    ue = b.as_a(0, 'ent.Entity', 'end')
    uid = b.call('$Std.string', fb.get(0, '__uid'))
    dist = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dist, src=b.const('f64', -1))
    flag = fb.reg(cx.t('String'))
    fb.op('Mov', dst=flag, src=fb.string('-'))
    te = b.as_a(1, 'ent.Entity', 'nodist')
    fb.op('Mov', dst=dist, src=b.call('ent.Entity.getDistTo', ue, te))
    fb.label('nodist')
    st = b.as_a(1, 'ent.Structure', 'nob')
    sg = b.field(st, 'siege')
    fb.op('JNull', reg=sg, offset='nob')
    bs = b.field(sg, 'besiegers')
    fb.op('JNull', reg=bs, offset='nob')
    ba = b.cast(b.field(bs, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ba, offset='nob')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ba, 0), offset='nob')
    fb.op('Mov', dst=flag, src=fb.string('b'))
    fb.label('nob')
    sep = fb.string('/')
    ds = b.call('$Std.string', fb.dyn(b.to_int(dist)))
    for part in (sep, ds, sep, flag):
        fb.op('Call2', dst=uid, fun=add, arg0=uid, arg1=part)
    fb.op('Mov', dst=out, src=uid)
    fb.label('end')
    fb.op('Ret', ret=out)
    return fb.build()


ARM_MAX = 24  # armies listed per row


def build_arm(cx, armu):
    """aimod_arm(units: ArrayObj, target: Dyn) -> String: aimod_armu of each of the first ARM_MAX units, `|` between."""
    from aware import B
    fb = FB(cx, [cx.t('hl.types.ArrayObj'), cx.t('dyn')], cx.t('String'))
    b = B(fb)
    out = fb.reg(cx.t('String'))
    fb.op('Mov', dst=out, src=fb.string('?'))
    fb.op('JNull', reg=0, offset='end')
    add = cx.fn('$String.__add__').findex.value
    fb.op('Mov', dst=out, src=fb.string(''))
    sep = fb.string('|')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    n = b.field(0, 'length')
    b.loop_head('al')
    fb.op('JSGte', a=i, b=n, offset='end')
    fb.op('JSGte', a=i, b=b.const('i32', ARM_MAX), offset='end')
    u = b.call('hl.types.ArrayObj.getDyn', 0, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=u, offset='al')
    fb.op('JSLte', a=i, b=b.const('i32', 1), offset='first')
    fb.op('Call2', dst=out, fun=add, arg0=out, arg1=sep)
    fb.label('first')
    piece = fb.reg(cx.t('String'))
    fb.op('Call2', dst=piece, fun=armu, arg0=u, arg1=1)
    fb.op('Call2', dst=out, fun=add, arg0=out, arg1=piece)
    fb.op('JAlways', offset='al')
    fb.label('end')
    fb.op('Ret', ret=out)
    return fb.build()


def _is_sub(cx, t, base):
    code = cx.code
    while t is not None and t >= 0:
        d = code.types[t].definition
        if not isinstance(d, Obj):
            return False
        if d.name.resolve(code) == base:
            return True
        t = d.super.value if d.super.value >= 0 else None
    return False


def describe(fb, reg, ctx):
    """Dyn register describing any value compactly, chosen by its static type (None = skip)."""
    cx, t = fb.cx, fb.regs[reg]
    typ = cx.code.types[t]
    kind = typ.kind.value
    if kind in (1, 2, 3, 4, 5, 6, 7, 18, 19):  # numbers, bool, enum (prints its name), Null<T>
        return fb.dyn(reg)
    if kind == 11:
        name = typ.definition.name.resolve(cx.code)
        if name == 'String':
            return fb.dyn(reg)
        if name.startswith('hl.types.Array'):
            return length(fb, reg)
        if name.startswith('hxbit.ArrayProxy'):
            return fb.get(reg, 'array', 'length')
        if _is_sub(cx, t, 'ent.Entity'):
            out = fb.reg(cx.t('dyn'))
            fb.op('Call1', dst=out, fun=ctx['ent'], arg0=fb.dyn(reg))
            return out
        if name == 'logic.ai.AIOrder':
            sub = fb.reg(cx.t('dynobj'))
            fb.op('New', dst=sub)
            _order_fields(fb, sub, reg, ctx)
            return fb.dyn(sub)
    if kind in (9, 11, 15, 16):  # dyn / other class / virtual / anon: truncated text
        out = fb.reg(cx.t('dyn'))
        fb.op('Call1', dst=out, fun=ctx['str'], arg0=fb.dyn(reg))
        return out
    return None  # functions, refs, native arrays


def trace_wrapper(cx, target, label, helpers, src=None):
    """Generic event 'call': fn=label, f=faction(arg0), a<i>=args, r=result, src=caller (optional)."""
    code = cx.code
    fun = target.type.resolve(code).definition
    args = [a.value for a in fun.args]
    fb = FB(cx, args, fun.ret.value, fun_type=target.type.value)
    res = fb.reg(fun.ret.value)
    d = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=d)
    fb.op('DynSet', obj=d, field=cx.s('e'), src=fb.string('call'))
    fb.log_row = (d, {})
    put(fb, d, 'fn', fb.string(label))
    if src:
        put(fb, d, 'src', fb.string(src))
    ctx = dict(helpers, args=list(range(len(args))), res=res)
    guard = fb.try_()
    if args:
        fac = fb.reg(cx.t('dyn'))
        fb.op('Call1', dst=fac, fun=helpers['fac'], arg0=fb.dyn(0))
        put(fb, d, 'f', fac)
    this_is_ai = bool(args) and code.types[args[0]].kind.value == 11 and \
        code.types[args[0]].definition.name.resolve(code).startswith('logic.ai.')
    for i in range(1 if this_is_ai else 0, len(args)):
        v = describe(fb, i, ctx)
        if v is not None:
            put(fb, d, f'a{i}', v)
    fb.end_try(guard)
    call = {0: 'Call0', 1: 'Call1', 2: 'Call2', 3: 'Call3', 4: 'Call4'}.get(len(args), 'CallN')
    kw = {'dst': res, 'fun': target.findex.value}
    kw.update({'args': list(range(len(args)))} if call == 'CallN' else {f'arg{i}': i for i in range(len(args))})
    fb.op(call, **kw)  # original call, outside any trap
    guard = fb.try_()
    if code.types[fun.ret.value].kind.value != 0:
        v = describe(fb, res, ctx)
        if v is not None:
            put(fb, d, 'r', v)
    _declare_row(fb, 'call')
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=helpers['log'], arg0=fb.dyn(d))
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


# ------------------------------------------------------------------ wrappers

GATED = frozenset({'micro', 'uleave', 'fightb', 'fpw'})  # rows whose callback decides whether the row is written (ctx['emit'])

def wrapper(cx, target, event, before, after, helpers, src=None, micro_repeats=False):
    """New function with target's exact signature: logs, calls target, returns its result.

    before/after: callbacks (fb, d, args, res) adding DynSet fields to the event object d.
    """
    code = cx.code
    fun = target.type.resolve(code).definition
    args = [a.value for a in fun.args]
    from rules import cost  # real time per section (row `cost`, rules/cost.py): the observer's own time, not vanilla's
    timed = cost.enabled()
    fb = FB(cx, args, fun.ret.value, fun_type=target.type.value)
    res = fb.reg(fun.ret.value)
    ta = cost.now(fb, cx) if timed else None
    d = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=d)
    fb.op('DynSet', obj=d, field=cx.s('e'), src=fb.string(event))
    fb.log_row = (d, {})
    if src:
        put(fb, d, 'src', fb.string(src))
    ctx = dict(helpers, args=list(range(len(args))), res=res)
    emit = None
    if event in GATED:
        emit = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=emit, value=event in ('micro', 'fightb', 'fpw'))  # micro / fightb / fpw: a logging error keeps the observation; uleave: only the callback's gate logs
        ctx.update(emit=emit, micro_repeats=micro_repeats)
    if event == 'order':
        fc_pend = fb.reg(cx.t('dyn'))
        fb.op('Null', dst=fc_pend)
        ctx['fc_pend'] = fc_pend
    if before:
        guard = fb.try_()
        before(fb, d, ctx)
        fb.end_try(guard)
    call = {0: 'Call0', 1: 'Call1', 2: 'Call2', 3: 'Call3', 4: 'Call4'}.get(len(args), 'CallN')
    kw = {'dst': res, 'fun': target.findex.value}
    if call == 'CallN':
        kw['args'] = list(range(len(args)))
    else:
        kw.update({f'arg{i}': i for i in range(len(args))})
    if timed:
        tb = cost.now(fb, cx)
    fb.op(call, **kw)  # the original call: never inside a trap, so game behaviour is unchanged
    if timed:
        tc = cost.now(fb, cx)
    guard = fb.try_()
    if after:
        after(fb, d, ctx)
    if emit is not None:
        fb.op('JFalse', cond=emit, offset='log_done')
    _declare_row(fb, event)
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=helpers['log'], arg0=fb.dyn(d))
    if emit is not None:
        fb.label('log_done')
    fb.end_try(guard)
    if timed:  # before the vanilla call + after it
        from aware import B
        td = cost.now(fb, cx)
        pre, post = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Sub', dst=pre, a=tb, b=ta)
        fb.op('Sub', dst=post, a=td, b=tc)
        fb.op('Add', dst=pre, a=pre, b=post)
        cost.acc(fb, B(fb), cx, cost.unique(cx, 'obs.' + event + (f'.{src}' if src else '')), pre)
    fb.op('Ret', ret=res)
    return fb.build()


def put(fb, d, key, reg, tag=None):
    """d.key = reg. On the row a wrapper is building (fb.log_row), the field is recorded for its log contract."""
    row = getattr(fb, 'log_row', None)
    if row is not None and row[0] == d:
        t = tag or logschema.reg_tag(fb, reg, f64='num')
        row[1][key] = t if row[1].get(key, t) == t else 'any'  # set on two paths with two types
    fb.op('DynSet', obj=d, field=fb.cx.s(key), src=reg)


def _declare_row(fb, event):
    """The wrapper's row is complete: declare it as a hook row (a field whose value threw may be missing)."""
    logschema.declare(event, list(fb.log_row[1].items()), False, f'inject:{event}')
    fb.log_row = None


def put_ent(fb, d, key, reg, ctx):
    out = fb.reg(fb.cx.t('dyn'))
    fb.op('Call1', dst=out, fun=ctx['ent'], arg0=fb.dyn(reg))
    put(fb, d, key, out, tag='ent')


def faction_of_module(fb, reg):
    return fb.get(reg, 'controller', 'owner', 'kind')


def faction_of_order(fb, reg):
    return fb.get(reg, 'orders', 'controller', 'owner', 'kind')


def length(fb, reg):
    return fb.get(reg, 'length')


# event specs: (event, target function, caller filter or None, before, after)
def _pick_after(fb, d, c):
    a = c['args']
    put(fb, d, 'f', faction_of_module(fb, a[0]))
    put_ent(fb, d, 'tgt', fb.get(a[1], 'enemyStructure'), c)
    put(fb, d, 'tf', fb.get(a[1], 'targetFaction', 'kind'))
    put(fb, d, 'req', fb.get(a[1], 'requiredPowerBalance'))
    put(fb, d, 'allIn', fb.get(a[1], 'allIn'))
    put(fb, d, 'ign3rd', fb.get(a[1], 'ignoreOtherFactionArmies'))
    put(fb, d, 'sim', fb.get(a[1], 'simulatePendingArmies'))
    put(fb, d, 'cand', length(fb, fb.get(a[1], 'consideredUnits')))
    put(fb, d, 'eu', length(fb, fb.get(a[1], 'enemyUnits')))
    put(fb, d, 'sel', length(fb, c['res']))
    _first_pos(fb, d, c['res'])


def _first_pos(fb, d, arr_reg):
    """ax/ay = position of element 0 of an ArrayObj of entities (order armies / selected units)."""
    cx = fb.cx
    idx, first = fb.reg(cx.t('i32')), fb.reg(cx.t('dyn'))
    fb.op('Int', dst=idx, ptr=cx.i32(0))
    fb.op('Call2', dst=first, fun=cx.fn('hl.types.ArrayObj.getDyn').findex.value, arg0=arr_reg, arg1=idx)
    put(fb, d, 'ax', fb.get(first, 'posx'))
    put(fb, d, 'ay', fb.get(first, 'posy'))


def _snap_before(fb, d, c):
    a = c['args'][0]  # AIController, once per game day per AI faction
    put(fb, d, 'f', fb.get(a, 'owner', 'kind'))
    put(fb, d, 'aggr', fb.get(a, 'aiMilitary', '_aggressiveness'))
    # Gauge attempts and outcomes have their own trace events. The truncated
    # ObjectMap dump corrupted otherwise useful economy snapshots.
    put(fb, d, 'armies', fb.get(a, 'owner', 'armies', 'array', 'length'))
    put(fb, d, 'structs', fb.get(a, 'owner', 'structures', 'array', 'length'))
    # stocks (resource sheet indices: 6 Authority, 10 Influence, 1 Solari) and the net Authority rate: explains an
    # Annex gauge that fires with no pick (vanilla reserves for an unaffordable target and waits)
    cx = fb.cx
    fr = fb.reg(cx.t('ent.Faction'))
    fb.op('SafeCast', dst=fr, src=fb.get(a, 'owner'))
    skip = f'_snapres{len(fb.ops)}'
    fb.op('JNull', reg=fr, offset=skip)
    for key, k in (('au', 6), ('inf', 10), ('sol', 1), ('mp', 3), ('wat', 5), ('pc', 2), ('spi', 0), ('fc', 4), ('ts', 14), ('kn', 9)):  # kn: Knowledge = the research speed base (rules/research.py `rdev`)
        ki, v = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
        fb.op('Int', dst=ki, ptr=cx.i32(k))
        fb.op('Call2', dst=v, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=fr, arg1=ki)
        put(fb, d, key, fb.dyn(v))
    # army size (13 CommandPoint, no stock): cap = production, free = net (cap - unit upkeep)
    # ... and net rates of the economy resources (econ steers: water need, temporary drops): 5 Water, 2 Plascrete,
    # 1 Solari, 4 FuelCell
    for key, fn, k in (('cp', 'ent.Faction.getCachedResProd', 13), ('cpf', 'ent.Faction.getCachedResNetProd', 13),
                       ('watn', 'ent.Faction.getCachedResNetProd', 5), ('pcn', 'ent.Faction.getCachedResNetProd', 2),
                       ('soln', 'ent.Faction.getCachedResNetProd', 1), ('fcn', 'ent.Faction.getCachedResNetProd', 4),
                       ('mpn', 'ent.Faction.getCachedResNetProd', 3), ('tsp', 'ent.Faction.getCachedResProd', 14),
                       ('spn', 'ent.Faction.getCachedResNetProd', 0), ('spp', 'ent.Faction.getCachedResProd', 0)):  # spn / spp: Spice net / raw per day (rules/trade.py tgap reads the net)
        ki, v = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
        fb.op('Int', dst=ki, ptr=cx.i32(k))
        fb.op('Call2', dst=v, fun=cx.fn(fn).findex.value, arg0=fr, arg1=ki)
        put(fb, d, key, fb.dyn(v))
    gp = cx.fn('ent.Faction.getResourceProduction')
    gpa = [t.value for t in cx.code.types[gp.type.value].definition.args]
    ki, v = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('Int', dst=ki, ptr=cx.i32(6))
    nulls = []
    for t in gpa[2:]:
        r = fb.reg(t)
        fb.op('Null', dst=r)
        nulls.append(r)
    fb.op('CallN', dst=v, fun=gp.findex.value, args=[fr, ki] + nulls)
    put(fb, d, 'aup', fb.dyn(v))
    fb.label(skip)


def _fight_after(fb, d, c):
    a = c['args']  # AIUnits, Warzone -> Bool
    put(fb, d, 'f', faction_of_module(fb, a[0]))
    put(fb, d, 'wx', fb.get(a[1], '_centroid', 'x'))
    put(fb, d, 'wy', fb.get(a[1], '_centroid', 'y'))
    put(fb, d, 'ents', fb.get(a[1], 'entities', 'array', 'length'))
    put(fb, d, 'ok', fb.dyn(c['res']))


def _micro_before(fb, d, c):
    a = c['args']  # AIUnits, fight, army, AIMicroBehavior
    from microtrace import previous_micro
    previous = previous_micro(fb, a, c['emit'], c['micro_repeats'])
    fb.op('JFalse', cond=c['emit'], offset='micro_done')
    put(fb, d, 'mode', fb.string('all' if c['micro_repeats'] else 'changes'))
    put(fb, d, 'f', faction_of_module(fb, a[0]))
    put_ent(fb, d, 'army', a[2], c)
    put(fb, d, 'from', previous)
    put(fb, d, 'to', fb.dyn(a[3]))
    put(fb, d, 'n', length(fb, fb.get(a[1], 'armies')))
    # the Attack target (a re-target is a command, a same-target re-set isn't) and the
    # fight's position (an army in two fights shows two)
    cx = fb.cx
    mb = cx.code.types[fb.regs[a[3]]].definition
    names = [k.name.resolve(cx.code) for k in mb.constructs]
    ai = names.index('Attack')
    u = f'_mt{len(fb.ops)}'
    ix = fb.reg(cx.t('i32'))
    fb.op('JNull', reg=a[3], offset=u)
    fb.op('EnumIndex', dst=ix, value=a[3])
    k = fb.reg(cx.t('i32'))
    fb.op('Int', dst=k, ptr=cx.i32(ai))
    fb.op('JNotEq', a=ix, b=k, offset=u)
    te = fb.reg(mb.constructs[ai].params[0].value)
    fb.op('EnumField', dst=te, value=a[3], construct=ai, field=0)
    put_ent(fb, d, 'tgt', te, c)
    fb.label(u)
    wz = fb.get(a[1], 'warzone')
    u2 = f'_mw{len(fb.ops)}'
    fb.op('JNull', reg=wz, offset=u2)
    gc = cx.fn('logic.state.Warzone.get_centroid')
    pt = fb.reg(cx.code.types[gc.type.value].definition.ret.value)
    fb.op('Call1', dst=pt, fun=gc.findex.value, arg0=wz)
    fb.op('JNull', reg=pt, offset=u2)
    put(fb, d, 'wx', fb.get(pt, 'x'))
    put(fb, d, 'wy', fb.get(pt, 'y'))
    fb.label(u2)
    fb.label('micro_done')


def _dact_before(fb, d, c):
    """ent.Entity.doAction(entity, kind, options, faction) from vanilla's fight micro: the commands it really sends
   : a = the unit, k = the action, tgt = the entity / tp = the point it targets."""
    a = c['args']
    cx = fb.cx
    put_ent(fb, d, 'a', a[0], c)
    put(fb, d, 'k', fb.dyn(a[1]))
    u0 = f'_df{len(fb.ops)}'
    fb.op('JNull', reg=a[3], offset=u0)
    put(fb, d, 'f', fb.get(a[3], 'kind'))
    fb.label(u0)
    et_t = cx.code.types[fb.regs[a[2]]].definition.fields[0].type.value  # options {actionTarget: EActionTarget}
    tg = fb.reg(et_t)
    u1 = f'_do{len(fb.ops)}'
    fb.op('Null', dst=tg)
    fb.op('JNull', reg=a[2], offset=u1)
    fb.op('Field', dst=tg, obj=a[2], field=0)
    fb.label(u1)
    et = cx.code.types[et_t].definition
    names = [k.name.resolve(cx.code) for k in et.constructs]
    u = f'_dt{len(fb.ops)}'
    fb.op('JNull', reg=tg, offset=u)
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=tg)
    for nm, key in (('EEntity', 'tgt'), ('EWorldPosition', 'tp')):
        ci = names.index(nm)
        nx = f'_dn{len(fb.ops)}'
        k = fb.reg(cx.t('i32'))
        fb.op('Int', dst=k, ptr=cx.i32(ci))
        fb.op('JNotEq', a=ix, b=k, offset=nx)
        pv = fb.reg(et.constructs[ci].params[0].value)
        fb.op('EnumField', dst=pv, value=tg, construct=ci, field=0)
        if key == 'tgt':
            put_ent(fb, d, key, pv, c)
        else:  # numbers, not the point's text ({x,y} is unparseable for the log reader)
            put(fb, d, 'tx', fb.get(pv, 'x'))
            put(fb, d, 'ty', fb.get(pv, 'y'))
        fb.label(nx)
    fb.label(u)


def _dact_after(fb, d, c):
    """Return value (`EReason`) of vanilla fight micro's doAction, matching `commands._dact_log`'s `result`."""
    put(fb, d, 'result', fb.dyn(c['res']))


def _stop_before(fb, d, c):
    o = c['args'][0]
    tgt = _order_fields(fb, d, o, c)
    put(fb, d, 'why', fb.dyn(c['args'][1]))
    _siege_arm(fb, d, c, o, tgt)
    from aware import B
    from rules.heal.rcause import rc_put
    from rules.forecast import emit_fc_clear_order
    # `rc`: the retreat stage of ours that forced the fight balance to 0 for this faction within RETREAT_LATCH_T (rules/heal/rcause.py)
    rc_put(fb, B(fb), fb.cx, fb.get(o, 'orders', 'controller', 'owner'), lambda cause: put(fb, d, 'rc', cause))
    emit_fc_clear_order(fb, B(fb), fb.cx, o)


FIGHT_ROW_GAP = 2  # s of game time: `fightb` / `fpw` rows per order (vanilla evaluates every fight order about 10 x a second)


def _balance_before(fb, d, c):
    """`fightb` / `fpw` throttle (killplan 071904: 5432 / 8461 rows, 3419 of the `fpw` identical to the row before): one
    row per order per FIGHT_ROW_GAP s. The decision is made here, before vanilla's evaluation, and left in map `fbgate`
    (key: the map itself) for the `fpw` wrapper of the compute call inside it, so the pair stays whole."""
    from aware import B
    from rules.common import _global_map, _throttle
    cx, b = fb.cx, B(fb)
    gm = _global_map(fb, b, cx, 'fbgate')
    due, skip, done = fb.reg(cx.t('bool')), f'_fbs{len(fb.ops)}', f'_fbd{len(fb.ops)}'
    fb.op('Bool', dst=due, value=True)
    fb.op('JNull', reg=c['args'][1], offset=done)
    _throttle(fb, b, cx, 'fbrow', c['args'][1], FIGHT_ROW_GAP, skip)
    fb.op('JAlways', offset=done)
    fb.label(skip)
    fb.op('Bool', dst=due, value=False)
    fb.label(done)
    b.call('haxe.ds.ObjectMap.set', gm, fb.dyn(gm), fb.dyn(due))
    fb.op('Mov', dst=c['emit'], src=due)


def _fpw_before(fb, d, c):
    """`fpw`: written only when the `fightb` of this evaluation is (its gate in map `fbgate`; no gate: written)."""
    from aware import B
    from rules.common import _global_map
    cx, b = fb.cx, B(fb)
    gm = _global_map(fb, b, cx, 'fbgate')
    v, due, done = b.call('haxe.ds.ObjectMap.get', gm, fb.dyn(gm)), fb.reg(cx.t('bool')), f'_fpd{len(fb.ops)}'
    fb.op('JNull', reg=v, offset=done)
    fb.op('SafeCast', dst=due, src=v)
    fb.op('Mov', dst=c['emit'], src=due)
    fb.label(done)


def _pw_after(fb, d, c):
    r = c['args'][0]
    put(fb, d, 'b', fb.get(r, 'balance'))
    put(fb, d, 'my', fb.get(r, 'my', 'powerScore'))
    put(fb, d, 'en', fb.get(r, 'enemy', 'powerScore'))


def _order_before(fb, d, c):
    from aware import B
    from rules.forecast import emit_fc_pop_pending
    b = B(fb)
    fac = b.field(b.field(c['args'][0], 'controller'), 'owner')
    emit_fc_pop_pending(fb, b, fb.cx, fac, c['fc_pend'])


def _order_after(fb, d, c):
    a = c['args']  # this, type, prio, units, target, action, siegeAction, ...
    put(fb, d, 'oid', fb.get(c['res'], '__uid'))
    put(fb, d, 'f', faction_of_module(fb, a[0]))
    put(fb, d, 'type', fb.dyn(a[1]))
    put(fb, d, 'prio', fb.dyn(a[2]))
    put(fb, d, 'n', length(fb, a[3]))
    put_ent(fb, d, 'tgt', a[4], c)
    put(fb, d, 'act', fb.dyn(a[5]))
    put(fb, d, 'sa', fb.dyn(a[6]))
    _first_pos(fb, d, a[3])
    skip = f'_oa{len(fb.ops)}'
    fb.op('JNull', reg=a[6], offset=skip)
    arm = fb.reg(fb.cx.t('String'))
    fb.op('Call2', dst=arm, fun=c['arm'], arg0=a[3], arg1=fb.dyn(a[4]))
    put(fb, d, 'arm', arm)
    fb.label(skip)
    from aware import B
    from rules.forecast import emit_fc_bind_order
    b = B(fb)
    fc_skip = f'_ofc{len(fb.ops)}'
    fc_fac = b.field(b.field(a[0], 'controller'), 'owner')
    fc_aid = fb.reg(fb.cx.t('f64'))
    emit_fc_bind_order(fb, b, fb.cx, c['fc_pend'], c['res'], fc_fac, a[4], a[6], fc_aid, fc_skip)
    put(fb, d, 'aid', b.to_int(fc_aid))
    fb.label(fc_skip)
    from rules.chainlog import next_order
    next_order(fb, b, fb.cx, c, fc_fac, c['res'], a[4])


def _order_target(fb, o):
    """The order's target entity (null without one). It lives in enum targetType: AIOrder.getTarget() only when
    targetType != null."""
    tt, tgt = fb.get(o, 'targetType'), fb.reg(fb.cx.t('ent.Entity'))
    skip = f'_tt{len(fb.ops)}'
    fb.op('Null', dst=tgt)
    fb.op('JNull', reg=tt, offset=skip)
    fb.op('Call1', dst=tgt, fun=fb.cx.fn('logic.ai.AIOrder.getTarget').findex.value, arg0=o)
    fb.label(skip)
    return tgt


def _siege_arm(fb, d, c, o, tgt):
    """arm = the order's armies as `id/distance to the target/b` joined by `|` (b: a besieger of the target, - not),
    for a Military siege (siegeAction set: Annex, Liberate, Pillage, ...) only. Written last: a throw loses only it."""
    skip = f'_sa{len(fb.ops)}'
    fb.op('JNull', reg=fb.get(o, 'siegeAction'), offset=skip)
    ua = fb.reg(fb.cx.t('hl.types.ArrayObj'))
    fb.op('SafeCast', dst=ua, src=fb.get(o, 'units'))
    fb.op('JNull', reg=ua, offset=skip)
    arm = fb.reg(fb.cx.t('String'))
    fb.op('Call2', dst=arm, fun=c['arm'], arg0=ua, arg1=fb.dyn(tgt))
    put(fb, d, 'arm', arm)
    fb.label(skip)


def _order_fields(fb, d, o, ctx):
    put(fb, d, 'oid', fb.get(o, '__uid'))
    put(fb, d, 'f', faction_of_order(fb, o))
    tgt = _order_target(fb, o)
    put_ent(fb, d, 'tgt', tgt, ctx)
    put(fb, d, 'type', fb.get(o, 'type'))
    put(fb, d, 'act', fb.get(o, 'action'))
    put(fb, d, 'sa', fb.get(o, 'siegeAction'))
    put(fb, d, 'tf', fb.get(o, 'targetFaction', 'kind'))
    put(fb, d, 'n', length(fb, fb.get(o, 'units')))
    put(fb, d, 'ph', fb.get(o, 'phase'))
    return tgt


def _leave_before(fb, d, c, many):
    """AIOrder.removeUnit(unit) / removeUnits(units) of a Military siege (siegeAction set): row `uleave` before the
    call (the order still lists the army): which order (oid, f, tgt, ph), its army count n, the leaving army / armies
    as `arm` (aimod_armu, the same format as the order's `arm`). removeUnit only when the army is in the order."""
    a, cx = c['args'], fb.cx
    o, skip = a[0], f'_ul{len(fb.ops)}'
    fb.op('JNull', reg=o, offset=skip)
    fb.op('JNull', reg=fb.get(o, 'siegeAction'), offset=skip)
    ua = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('SafeCast', dst=ua, src=fb.get(o, 'units'))
    fb.op('JNull', reg=ua, offset=skip)
    fb.op('JNull', reg=a[1], offset=skip)
    if many:  # vanilla calls removeUnits with an empty list on most order ticks: no army leaves, no row
        from aware import B
        la = fb.reg(cx.t('hl.types.ArrayObj'))
        fb.op('SafeCast', dst=la, src=a[1])
        fb.op('JNull', reg=la, offset=skip)
        b = B(fb)
        fb.op('JSLte', a=b.field(la, 'length'), b=b.const('i32', 0), offset=skip)
    else:
        has = fb.reg(cx.t('bool'))
        fb.op('Call2', dst=has, fun=cx.fn('hl.types.ArrayObj.contains').findex.value, arg0=ua, arg1=fb.dyn(a[1]))
        fb.op('JFalse', cond=has, offset=skip)
    fb.op('Bool', dst=c['emit'], value=True)
    put(fb, d, 'via', fb.string('removeUnits' if many else 'removeUnit'))
    put(fb, d, 'oid', fb.get(o, '__uid'))
    put(fb, d, 'f', faction_of_order(fb, o))
    put(fb, d, 'ph', fb.get(o, 'phase'))
    put(fb, d, 'n', length(fb, ua))
    tgt = _order_target(fb, o)
    put_ent(fb, d, 'tgt', tgt, c)
    arm = fb.reg(cx.t('String'))
    if many:
        fb.op('Call2', dst=arm, fun=c['arm'], arg0=a[1], arg1=fb.dyn(tgt))
    else:
        fb.op('Call2', dst=arm, fun=c['armu'], arg0=fb.dyn(a[1]), arg1=fb.dyn(tgt))
    put(fb, d, 'arm', arm)
    fb.label(skip)


def _leave_one(fb, d, c):
    _leave_before(fb, d, c, False)


def _leave_many(fb, d, c):
    _leave_before(fb, d, c, True)


def _end_before(fb, d, c):
    a = c['args']  # this(AIOrders), order, reason
    tgt = _order_fields(fb, d, a[1], c)
    put(fb, d, 'why', fb.dyn(a[2]))
    _siege_arm(fb, d, c, a[1], tgt)
    from aware import B
    from rules.forecast import emit_fc_clear_order
    emit_fc_clear_order(fb, B(fb), fb.cx, a[1])


def _phase_before(fb, d, c):
    o = c['args'][0]
    _siege_arm(fb, d, c, o, _order_fields(fb, d, o, c))  # ph = phase before


def _phase_to(fb, d, c):
    put(fb, d, 'to', fb.dyn(c['args'][1]))


def _next_after(fb, d, c):
    put(fb, d, 'to', fb.get(c['args'][0], 'phase'))


def _balance_after(fb, d, c):
    _order_fields(fb, d, c['args'][1], c)
    put(fb, d, 'b', fb.dyn(c['res']))


def _info_closure(cx):
    """The unnamed closure behind console command `info` (registered in initUser; calls Const.getVersion)."""
    init = cx.fn('ui.BaseConsole.initUser')
    version = cx.fn('$Const.getVersion').findex.value
    by_id = {f.findex.value: f for f in cx.code.functions}
    hits = [by_id[op.df['fun'].value] for op in init.ops if op.op == 'InstanceClosure'
            and any(o.df.get('fun') is not None and o.df['fun'].value == version for o in by_id[op.df['fun'].value].ops)]
    if len(hits) != 1:
        raise ValueError(f'info closure: expected 1 match, found {len(hits)}')
    return hits[0]


PER_CALLER = object()  # caller spec: one wrapper per calling function, logged as `src`

EVENTS = [
    ('pick', 'logic.ai.AIUnits.pickUnits', None, None, _pick_after),
    ('pw', '$HPowerScore.compute', 'logic.ai.AIUnits.pickUnits', None, _pw_after),
    ('order', 'logic.ai.AIOrders.addOrder', None, _order_before, _order_after),
    ('end', 'logic.ai.AIOrders.removeOrder', None, _end_before, None),
    ('phase', 'logic.ai.AIOrder.changePhase', None, _phase_before, _phase_to),
    ('phase', 'logic.ai.AIOrder.nextPhase', None, _phase_before, _next_after),
    ('fightb', 'logic.ai.AIUnits.getOrderPowerBalance', None, _balance_before, _balance_after),
    ('fpw', '$HPowerScore.compute', 'logic.ai.AIUnits.getOrderPowerBalance', _fpw_before, _pw_after),
    ('mark', _info_closure, 'ui.BaseConsole.initUser', None, None),  # console `info` = marker (macro L)
    ('snap', 'logic.ai.AIController.dailyUpdate', None, _snap_before, None),
    ('fight', 'logic.ai.AIUnits.initFight', None, None, _fight_after),
    ('micro', 'logic.ai.AIUnits.changeArmyMicro', None, _micro_before, None),
    ('dact', 'ent.Entity.doAction', 'logic.ai.AIUnits.unitMicroManagement', _dact_before, _dact_after),  # micro's commands
    ('stop', 'logic.ai.AIOrder.stop', PER_CALLER, _stop_before, None),  # src = which code cancelled it
]


LEAVES = (('logic.ai.AIOrder.removeUnit', _leave_one), ('logic.ai.AIOrder.removeUnits', _leave_many))


def trace_leaves(cx, helpers, new_ids):
    """Row `uleave` for every call of AIOrder.removeUnit / removeUnits left after the rules are built: the engine's own
    (closure of checkOrderTerminations for dead armies, an army taken by another order) and the rules' fallthrough to
    vanilla. It runs last because the rules locate those calls by name and redirect them themselves; their own
    removals (commands._order_change) are logged `dstop` and pass here as well."""
    code = cx.code
    targets, mine = {}, set()
    for name, before in LEAVES:
        target = cx.fn(name)
        w = wrapper(cx, target, 'uleave', before, None, helpers)
        targets[target.findex.value] = (name, w)
        mine.add(w)
    n = dict.fromkeys(targets, 0)
    for f in code.functions:
        if f.findex.value in mine:
            continue
        for op in f.ops:
            if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value in targets:
                tid = op.df['fun'].value
                op.df['fun'].value = targets[tid][1]
                n[tid] += 1
    if not all(n.values()):
        raise ValueError(f'uleave: no call sites for {[targets[t][0] for t, c in n.items() if not c]}')
    new_ids.update(mine)
    return {f'uleave:{_short(targets[t][0])}': c for t, c in n.items()}


def _site_refs(f):
    """(fun ref) of every direct call / closure-creation op in f."""
    refs = []
    for op in f.ops:
        fn = op.df.get('fun')
        if fn is None:
            continue
        if (op.op.startswith('Call') and op.op not in ('CallClosure', 'CallMethod', 'CallThis')) or \
                op.op in ('InstanceClosure', 'StaticClosure'):
            refs.append(fn)
    return refs


# The scan caches below are attributes of the parsed code itself, so they live and die with it. They were module dicts
# keyed by id(code), freed by hand: a build that raised before the hand-off kept its whole parsed code (~1.1 GB) alive
# for the life of the process, and a test suite retrying a failing build reached 23 GB (2026-12-16).


def _next_findex(code):
    """= code.next_free_findex() (lowest unused function / native index), without re-scanning every function per new
    function (151 scans, ~3 s per boot file). The used set only grows (functions are appended), so the answer only
    moves forward; natives changing or functions removed: full rebuild."""
    st = getattr(code, '_aimod_findex', None)  # [used findex set, n functions seen, n natives seen, lowest free]
    if st is None or st[2] != len(code.natives) or st[1] > len(code.functions):
        st = code._aimod_findex = [{n.findex.value for n in code.natives}, 0, len(code.natives), 0]
    for f in code.functions[st[1]:]:
        st[0].add(f.findex.value)
    st[1] = len(code.functions)
    i = st[3]
    while i in st[0]:
        i += 1
    st[3] = i
    return i


def _sites(code, target_id, skip, caller=None):
    """Direct call / closure-creation ops referencing target_id, grouped by caller name. The ops of each function
    are indexed once per code object (25 full scans took ~20 s per boot file); refs are compared by their current
    value, so earlier redirects and functions appended since are seen exactly as a fresh scan would."""
    idx = getattr(code, '_aimod_sites', None)  # [n functions indexed, [(function, name, refs)]]
    if idx is None or idx[0] > len(code.functions):
        idx = code._aimod_sites = [0, []]
    for f in code.functions[idx[0]:]:  # functions appended since the last call (ours, normally in skip)
        idx[1].append((f, code.full_func_name(f), _site_refs(f)))
    idx[0] = len(code.functions)
    out = {}
    for f, name, refs in idx[1]:
        if f.findex.value in skip:
            continue
        if caller and name != caller:
            continue
        for fn in refs:
            if fn.value == target_id:
                out.setdefault(name, []).append(fn)
    return out


def _short(name):
    return '.'.join(name.replace('logic.ai.', '').replace('$', '').split('.')[-2:])


def _build_init_maps(cx, map_globals, ready_g):
    """aimod_init_maps() -> void: idempotently allocate every added ObjectMap global once, setting sentinel last."""
    om_t = cx.t('haxe.ds.ObjectMap')
    ctor = cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value
    fb = FB(cx, [], cx.t('void'))
    r = fb.reg(om_t)
    v = fb.reg(cx.t('void'))
    guard = fb.try_()
    for k, g in enumerate(map_globals):
        skip = f'_im{k}'
        fb.op('GetGlobal', dst=r, **{'global': g})
        fb.op('JNotNull', reg=r, offset=skip)
        fb.op('New', dst=r)
        fb.op('Call1', dst=v, fun=ctor, arg0=r)
        fb.op('SetGlobal', src=r, **{'global': g})
        fb.label(skip)
    fb.op('New', dst=r)
    fb.op('Call1', dst=v, fun=ctor, arg0=r)
    fb.op('SetGlobal', src=r, **{'global': ready_g})
    fb.end_try(guard)
    fb.op('Ret', ret=v)
    return fb.build()


def _install_init_maps(cx, new_ids, n0):
    """Build `aimod_init_maps()` and prepend a 3-op sentinel check to every vanilla-to-appended entry point."""
    from rules.common import ensure_global_map, globals_of
    code = cx.code
    om_t = cx.t('haxe.ds.ObjectMap')
    ready_g = ensure_global_map(cx, '__maps_ready')
    map_globals = [g for nm, g in sorted(globals_of(code).items())
                   if nm != '__maps_ready' and code.global_types[g].value == om_t]
    init_fid = _build_init_maps(cx, map_globals, ready_g)
    new_ids.add(init_fid)
    appended = {f.findex.value: f for f in code.functions[n0:] if f.findex.value != init_fid}
    roots = set()
    for f in code.functions[:n0]:
        for ref in _site_refs(f):
            if ref.value in appended:
                roots.add(ref.value)
    for t in code.types:
        defn = getattr(t, 'definition', None)
        if defn is None:
            continue
        for p in getattr(defn, 'protos', None) or ():
            if p.findex.value in appended:
                roots.add(p.findex.value)
        for b in getattr(defn, 'bindings', None) or ():
            if b.findex.value in appended:
                roots.add(b.findex.value)
    void_t = cx.t('void')
    for fid in sorted(roots):
        f = appended[fid]
        s_reg = len(f.regs)
        f.regs.append(tIndex(om_t))
        v_reg = len(f.regs)
        f.regs.append(tIndex(void_t))
        guard = [
            _make_op('GetGlobal', dst=s_reg, **{'global': ready_g}),
            _make_op('JNotNull', reg=s_reg, offset=1),
            _make_op('Call0', dst=v_reg, fun=init_fid),
        ]
        f.ops[0:0] = guard
        if f.has_debug and f.debuginfo is not None:
            f.debuginfo.value[0:0] = [fileRef(0, 0)] * 3
        fb_obj = cx._built_fbs.get(fid)
        if fb_obj is not None:
            fb_obj.regs.append(om_t)
            fb_obj.regs.append(void_t)
            for k in list(fb_obj.labels):
                fb_obj.labels[k] += 3
            if fb_obj.srcs:
                fb_obj.srcs[0:0] = ['<init_maps>'] * 3
        if fid in FB.BUILT:
            src, labels, srcs = FB.BUILT[fid]
            FB.BUILT[fid] = (src, {k: v + 3 for k, v in labels.items()}, (['<init_maps>'] * 3 + srcs) if srcs else srcs)
    return {'init-maps': len(map_globals), 'init-roots': len(roots)}


def apply(code, trace=(), trace_per_caller=(), micro_repeats=False, wormtest=None, campaign_target=None,
          optest=None, roleplay=None):
    """Inject EVENTS plus generic traces (function names). Returns {event: redirected call sites}.
    wormtest: a scenario's `wormTest` for rules/wormtest.py (None: that rule is not built).
    optest: its `opTest` for rules/optest.py (None: that rule is not built).
    campaign_target: its `campaignTarget` for rules/bkcamp/muster.py (None: the campaign's village choice is unchanged).
    roleplay: its `roleplay` for rules/roleplay.py (None / empty: the declaration-ban table is always false)."""
    n0 = len(code.functions)
    cx = Ctx(code)
    FB.BUILT.clear()  # Source locations and labels belong to this boot and scenario only.
    logschema.clear()
    helpers = {'log': build_log(cx), 'ent': build_ent(cx), 'str': build_str(cx), 'fac': build_fac(cx)}
    helpers['armu'] = build_armu(cx)
    helpers['arm'] = build_arm(cx, helpers['armu'])
    report = {}
    new_ids = set(helpers.values())
    jobs = [(ev, tgt, caller, before, after, 'event') for ev, tgt, caller, before, after in EVENTS]
    jobs += [('call', name, None, None, None, 'trace') for name in trace]
    jobs += [('call', name, PER_CALLER, None, None, 'trace') for name in trace_per_caller]
    for event, target_name, caller, before, after, mode in jobs:
        target = target_name(cx) if callable(target_name) else cx.fn(target_name)
        label = target_name if isinstance(target_name, str) else target_name.__name__
        groups = _sites(code, target.findex.value, new_ids, None if caller is PER_CALLER else caller)
        if not groups:
            if mode == 'trace':
                report[f'call:{_short(label)}'] = 'NO DIRECT CALL SITES (virtual/closure only) - not traced'
                continue
            raise ValueError(f'{event}: no call sites for {label}')
        if caller is PER_CALLER:
            wrappers = {g: (wrapper(cx, target, event, before, after, helpers, src=_short(g)) if mode == 'event'
                            else trace_wrapper(cx, target, _short(label), helpers, src=_short(g))) for g in groups}
        else:
            w = (wrapper(cx, target, event, before, after, helpers, micro_repeats=micro_repeats) if mode == 'event'
                 else trace_wrapper(cx, target, _short(label), helpers))
            wrappers = {g: w for g in groups}
        new_ids.update(wrappers.values())
        n = 0
        for g, refs in groups.items():
            for ref in refs:
                ref.value = wrappers[g]
                n += 1
        report[f'{event}:{_short(label)}'] = n
        if event == 'order':
            helpers['addOrder'] = w  # logging wrapper of AIOrders.addOrder, reused by behave.hunt
        if event == 'micro':
            helpers['changeArmyMicro'] = w  # logging wrapper of AIUnits.changeArmyMicro (rules/heal.py flee stamp)
        if event == 'phase' and label.endswith('nextPhase'):
            helpers['nextPhase'] = w  # logging wrapper of AIOrder.nextPhase, reused by behave.hunt (engage)
        if event == 'dact':
            helpers['dact_w'] = w  # the micro doAction tracer: rules/micro.py redirects its Flee site past it
    import aware  # enemy army awareness scan (event `aw`)
    import behave  # behaviour on top of it: safe-heal + hunt (event `hunt`)
    helpers['log_ids'] = set(new_ids)  # the ai-log wrappers: rules/orders.py stop stamps tell them from rule functions
    helpers['wormtest'] = wormtest
    helpers['optest'] = optest
    helpers['campaign_target'] = campaign_target
    helpers['roleplay'] = roleplay
    rep, hunt = behave.install(cx, helpers, new_ids)
    report.update(rep)
    report.update(aware.install(cx, helpers, new_ids, hunt))
    report.update(trace_leaves(cx, helpers, new_ids))
    from rules import cost  # after every measured function: the `cost` row lists their slots (rules/cost.py)
    report.update(cost.finish(cx, helpers, new_ids))
    new_ids.update(cx._emitted_ids)
    report.update(_install_init_maps(cx, new_ids, n0))
    cx._built_fbs.clear()
    report['log_schema'] = logschema.snapshot()  # docs/LOG-CONTRACT.md: kept with the patched boot's record
    return report
