"""Offline lint of the appended (testbed) functions: register-kind mismatches and trap leaks.

Usage: .venv\\Scripts\\python.exe tools\\bcheck.py  (from ai-mod). Exits 1 on any issue. Builds boots in memory from
backup/ in parallel worker processes when checking multiple (scenario, boot) pairs (pass --serial for sequential).
The default build of hlboot.dat is also linted by tools/test_bcheck.py on the build the unit tests share
(campaign_probe.Probe.shared), so that build is made once per check; run this CLI for the other boot
(`--boot hlbootdx.dat`) and for builds with other AIMOD_SWITCHES.
Add --boot hlboot.dat (or hlbootdx.dat; repeatable) to pick boots (default: both).
Add --commands to list direct engine command sites in emitted functions, including diagnostic wrappers.
Add --scenario NAME (repeatable; "default" or "" means default build) to lint scenario AI builds (switches, roleplay,
wormTest, opTest and campaignTarget).
Add --serial to force sequential execution instead of parallel worker processes.

- kinds: Mov / arithmetic / compares / call args and results / Ret / Field / SetField / constants with registers of
  different kinds (int, float, bool, pointer). A float result stored in a pointer register (a Python variable reused
  for two values) runs but reads garbage. Known harmless: Bool / Mov between bool and Null<Bool> (far-annex,
  harvester run: in-game fine).
- traps: a Ret or jump leaving a try_() block without its EndTrap leaves the trap installed (REVERSING "Traps").
- downcast: a SafeCast of a class value (an `ent.Entity` register, or one Mov'd to Dyn just before) to another class,
  followed by a JNull on the result. SafeCast throws on another class; the JNull catches only null. Use B.as_a. Three
  rules threw on every structure target this way until the trap log showed it (2026-12-16).
- frame: a function whose registers take more than FRAME_BUDGET bytes of stack (frame_bytes). The game quit at the
  first AI frame once the function with 1324 traps reached 209 KB (148 KB ran; TRAP_LOG bisect 2026-12-16).
- chain: the frames of appended functions that call one another add up on the stack (a wrapper holds its frame while its inner
  wrapper runs, even if its own body runs after the inner returned). The sum along the heaviest direct-call path of appended
  functions over CHAIN_BUDGET. Every frame was under FRAME_BUDGET while the building-score chain (reserve-hold, turret-steer,
  airfield, wonder, main-rank, auth-build, econ-score, spice-first, uhq-ext) summed 197 KB and the game quit silently ~5 s into
  the match, at the first building pass, no exception, no dump (20261218-172756, 173139). Fix by emitting less per function
  (one body per distinct behaviour, not per kind), or by moving a wrapper's body into its own function called after the inner
  returned. Not baselinable.
- unassigned: a register read on some path before any write (definite assignment over the control-flow graph; a
  trap handler starts from the state at its Trap). The builder pitfall: a forward jump over the code that loads a
  value leaves the register null (pointer: the rule's trap swallows the exception, the rule silently does nothing)
  or 0 (number). Reviewed findings are accepted in tools/bcheck_baseline.txt; a new one is an issue. After
  reviewing new ones: `bcheck.py --update-baseline --reason "why"` (prints each added/dropped entry, keeps a dated
  reason line in the file).
- untrapped: an appended function reachable from a vanilla call site, over direct calls outside any try_() block,
  with an op outside every try_() that can throw (not in _NO_THROW, not a wrapper's pass-through call of the
  original). A throw in it propagates into vanilla code. Accepted the same way as unassigned reads.
- enum: a MakeEnum whose argument count or register kinds differ from the construct's parameters, an EnumField past the
  construct's parameters, a construct index out of range. The JIT compiles the whole module at load and a wrong count
  crashes D4X.exe before game.log opens (0xc0000005 at +0x13d05, 2026-12-17). Never baselined.
- argtype: a call op (Call0-4, CallN, CallMethod, CallThis, CallClosure on a fun-typed register) whose pointer
  argument has a type the callee's parameter does not accept (arg_type_issue; README "Argument types"): a dynobj /
  obj / Dyn register into a Virtual parameter without ToVirtual (tradegoods compareGoals, 2026-12-17), a parent class
  into a subclass parameter, a bare bytes / ref into Dyn, unrelated classes. Names function, op, source line,
  argument position and both types. Accepted in the baseline like unassigned (a Dyn register into a class parameter
  is not judged).
- dead trap: a try_() whose body holds only ops that cannot throw. Not baselinable: drop the try_().
Not a load test: the JIT can still reject what this passes; only a Steam launch proves a build loads."""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot  # noqa: E402
from crashlink.opcodes import opcodes  # noqa: E402
from inject import FB  # noqa: E402

NL = chr(10)
BOOTS = ('hlboot.dat', 'hlbootdx.dat')
BASELINE = Path(__file__).resolve().parent / 'bcheck_baseline.txt'
FRAME_BUDGET = 128 * 1024  # bytes: below the 148 KB that ran, with room for vanilla's frames under ours
CHAIN_BUDGET = 160 * 1024  # bytes: the longest chain of nested appended frames. 160 KB ran (the building-score wrappers at 1d1d595);
#                            196.6 KB quit at the first building pass (4d5733f: main-rank's unrolled kinds 78 -> 115 KB); the limit lies between
FRAME_WARN = FRAME_BUDGET * 7 // 8   # 112 KB (87.5% of FRAME_BUDGET): early warning threshold (non-failing)
CHAIN_WARN = CHAIN_BUDGET * 7 // 8   # 140 KB (87.5% of CHAIN_BUDGET): early warning threshold (non-failing)
JUMPS = {'JTrue', 'JFalse', 'JNull', 'JNotNull', 'JSLt', 'JSGte', 'JSGt', 'JSLte', 'JULt', 'JUGte', 'JNotLt',
         'JNotGte', 'JEq', 'JNotEq', 'JAlways'}
_TERM_OPS = frozenset(('Ret', 'Throw', 'Rethrow'))
_ARITH = frozenset(('Add', 'Sub', 'Mul', 'SDiv', 'UDiv', 'SMod'))
_NULL_JUMPS = frozenset(('JNull', 'JNotNull'))
_BOOL_JUMPS = frozenset(('JTrue', 'JFalse'))
_INT_DST_OPS = frozenset(('Incr', 'Int', 'EnumIndex'))
_FIELD_OPS = frozenset(('Field', 'SetField'))
_ENUM_OPS = frozenset(('MakeEnum', 'EnumAlloc', 'EnumField'))
_KIND_CLS = {0: 'void', 1: 'i1', 2: 'i2', 3: 'i3', 4: 'i4', 5: 'f5', 6: 'f6', 7: 'bool'}
_DIRECT_ARG_KEYS = {
    'Call0': (),
    'Call1': ('arg0',),
    'Call2': ('arg0', 'arg1'),
    'Call3': ('arg0', 'arg1', 'arg2'),
    'Call4': ('arg0', 'arg1', 'arg2', 'arg3'),
}
_MISSING = object()

# Precomputed per-opcode register roles for _flow(): (write_key_or_None, read_reg_keys, read_regs_keys).
_OP_REG_SPEC = {}
for _op_name, _op_spec in opcodes.items():
    _wk = None
    _rkeys = []
    _rskeys = []
    for _k, _kind in _op_spec.items():
        if _kind == 'Reg':
            if _k == 'dst' or (_op_name == 'Trap' and _k == 'exc'):
                _wk = _k
            else:
                _rkeys.append(_k)
            if _op_name == 'Incr' and _k == 'dst':
                _rkeys.append(_k)
        elif _kind == 'Regs':
            _rskeys.append(_k)
    _OP_REG_SPEC[_op_name] = (_wk, tuple(_rkeys), tuple(_rskeys))


def backward_non_label(f):
    """[(jump op index, target index, target op name)] for backward jumps (target = i + 1 + offset <= i) that land
    on anything but a Label: HL needs a Label at every backward-jump target (the original boot has no exception)."""
    out = []
    for i, op in enumerate(f.ops):
        if op.op in JUMPS:
            offs = [op.df['offset'].value]
        elif op.op == 'Switch':
            offs = [v.value for v in op.df['offsets'].value]
        else:
            continue
        for off in offs:
            t = i + 1 + off
            if t <= i and f.ops[t].op != 'Label':
                out.append((i, t, f.ops[t].op))
    return out


def _flow(f, nargs, T, cls):
    """Definite-assignment check of one function: [(op index, op name, reg, kind)] for reads of registers that
    some path reaches unwritten."""
    ops = f.ops
    n = len(ops)
    if not n:
        return []
    R = [r.value for r in f.regs]
    write_masks = [0] * n
    read_masks = [0] * n
    succs = [()] * n
    op_spec_get = _OP_REG_SPEC.get
    jumps = JUMPS
    term_ops = _TERM_OPS
    for i, op in enumerate(ops):
        o = op.op
        df = op.df
        wk, rkeys, rskeys = op_spec_get(o, (None, (), ()))
        if wk is not None and wk in df:
            write_masks[i] = 1 << df[wk].value
        if rkeys or rskeys:
            rm = 0
            for k in rkeys:
                if k in df:
                    rm |= 1 << df[k].value
            for k in rskeys:
                if k in df:
                    for x in df[k].value:
                        rm |= 1 << x.value
            read_masks[i] = rm
        if o in term_ops:
            continue
        if o in jumps:
            t = i + 1 + df['offset'].value
            if o == 'JAlways':
                if t < n:
                    succs[i] = (t,)
            else:
                nxt = i + 1
                if t < n:
                    succs[i] = (t, nxt) if nxt < n else (t,)
                elif nxt < n:
                    succs[i] = (nxt,)
        elif o == 'Switch':
            s = [i + 1 + v.value for v in df['offsets'].value if i + 1 + v.value < n]
            if i + 1 < n:
                s.append(i + 1)
            succs[i] = tuple(s)
        elif o == 'Trap':  # the handler: what was assigned at the Trap, plus the exception (already in write_masks[i])
            h = i + 1 + df['offset'].value
            nxt = i + 1
            if h < n:
                succs[i] = (h, nxt) if nxt < n else (h,)
            elif nxt < n:
                succs[i] = (nxt,)
        elif i + 1 < n:
            succs[i] = (i + 1,)

    entry = (1 << nargs) - 1
    state = [None] * n
    state[0] = entry
    in_work = bytearray(n)
    in_work[0] = 1
    work = [0]
    while work:
        i = work.pop()
        in_work[i] = 0
        out = state[i] | write_masks[i]
        for t in succs[i]:
            st = state[t]
            if st is None:
                state[t] = out
                if not in_work[t]:
                    in_work[t] = 1
                    work.append(t)
            else:
                ns = st & out
                if ns != st:
                    state[t] = ns
                    if not in_work[t]:
                        in_work[t] = 1
                        work.append(t)

    bad = []
    for i, st in enumerate(state):
        if st is None or not (read_masks[i] & ~st):
            continue
        op = ops[i]
        o = op.op
        df = op.df
        _, rkeys, rskeys = op_spec_get(o, (None, (), ()))
        for k in rkeys:
            if k in df:
                r = df[k].value
                if not (st >> r & 1):
                    c = cls(R[r])
                    if c != 'void':
                        bad.append((i, o, r, c))
        for k in rskeys:
            if k in df:
                for x in df[k].value:
                    r = x.value
                    if not (st >> r & 1):
                        c = cls(R[r])
                        if c != 'void':
                            bad.append((i, o, r, c))
    return bad


def command_sites(code, appended, built):
    """Direct calls in generated bytecode only. Patched vanilla callers may also reach these wrappers."""
    names = ('ent.Entity.doAction', 'logic.ai.AIOrders.addOrder', 'logic.ai.AIOrder.removeUnit',
             'logic.ai.AIOrder.stop')
    engine = {boot.func_by_name(code, name).findex.value: name for name in names}
    for fn in appended:
        rule, _, locations = built[fn.findex.value]
        for pc, op in enumerate(fn.ops):
            if op.op not in DIRECT:
                continue
            name = engine.get(op.df['fun'].value)
            if name:
                location = locations[pc]
                route = 'shared' if location.startswith('commands:') else 'direct'
                yield rule, pc, name, route, location


def _is_sub(T, t, base):
    """Class t is base or extends it (an upcast, which can't throw)."""
    while t is not None and t >= 0:
        if t == base:
            return True
        sup = getattr(T[t].definition, 'super_', None) or getattr(T[t].definition, 'super', None)
        t = getattr(sup, 'value', None)
    return False


def _unguarded_downcast(code, f, i, R, T):
    """SafeCast op i casts a class value (a class register, or one Mov'd to Dyn just before) to another class with no
    isOfType test (B.as_a: isOfType, JFalse, Mov, cast) before it.
    - Class-to-unrelated-class SafeCast (neither is a subclass of the other, excluding ArrayDyn -> ArrayObj): ALWAYS
      flagged, even when JNull does not follow at i + 1 (SafeCast throws on an unrelated class).
    - Super-to-subclass SafeCast: flagged when a JNull on the result immediately follows (catching `cast + JNull`
      instead of `B.as_a`).
    Returns `(have_name, dst_name)` or None."""
    d = {k: v.value for k, v in f.ops[i].df.items()}
    dst = R[d['dst']]
    if T[dst].kind.value != 11:
        return None
    have = R[d['src']]
    prev = f.ops[i - 1] if i else None
    if T[have].kind.value != 11 and prev is not None and prev.op == 'Mov' and prev.df['dst'].value == d['src']:
        have = R[prev.df['src'].value]  # fb.dyn of a class register
    if T[have].kind.value != 11 or _is_sub(T, have, dst):
        return None
    if any(q.op == 'JFalse' for q in f.ops[max(0, i - 3):i]):
        return None
    names = tuple(T[x].definition.name.resolve(code) for x in (have, dst))
    if names == ('hl.types.ArrayDyn', 'hl.types.ArrayObj'):  # an array unwrap, not a class test
        return None
    unrelated = not _is_sub(T, dst, have)
    if unrelated:
        return names
    if i + 1 >= len(f.ops):
        return None
    nxt = f.ops[i + 1]
    if nxt.op != 'JNull' or nxt.df['reg'].value != d['dst']:
        return None
    return names


# HL type kinds used by the argument-type rule.
_K_BYTES, _K_DYN, _K_FUN, _K_OBJ, _K_ARRAY, _K_TYPE, _K_REF, _K_VIRTUAL, _K_DYNOBJ, _K_ABSTRACT, _K_ENUM, _K_NULL, \
    _K_STRUCT = 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 21
# Pointer kinds that are themselves a vdynamic (the first word is the type): they enter a Dyn parameter as they are.
# Bytes, hl.Type, abstract values and Ref are bare pointers: the Haxe compiler (and inject.FB.dyn) boxes them with
# ToDyn, so a bare one in a Dyn parameter is read as a vdynamic and faults.
_VDYN = frozenset((_K_DYN, _K_FUN, _K_OBJ, _K_ARRAY, _K_VIRTUAL, _K_DYNOBJ, _K_ENUM, _K_NULL, _K_STRUCT))
_KIND_NAME = {8: 'bytes', 9: 'Dyn', 10: 'fun', 11: 'obj', 12: 'array', 13: 'type', 14: 'ref', 15: 'virtual',
              16: 'dynobj', 17: 'abstract', 18: 'enum', 19: 'Null', 20: 'method', 21: 'struct', 22: 'packed'}


def _tname(code, T, t, depth=0):
    """A readable name of type t: a class / enum name, Virtual[fields], Null<T>, fun(n args)."""
    d, k = T[t].definition, T[t].kind.value
    try:
        if k in (_K_OBJ, _K_STRUCT, _K_ENUM, _K_ABSTRACT):
            return f'{_KIND_NAME[k]} {d.name.resolve(code)}'
        if k == _K_VIRTUAL:
            return 'virtual{' + ', '.join(f.name.resolve(code) for f in d.fields) + '}'
        if k in (_K_NULL, _K_REF) and depth < 3:
            return f'{_KIND_NAME[k]}<{_tname(code, T, d.type.value, depth + 1)}>'
        if k == _K_FUN:
            return f'fun({len(d.args)} args)'
    except Exception:  # a type the resolver can't name: the kind is still shown
        pass
    return _KIND_NAME.get(k, f'kind{k}')


def _ptr_same(code, T, a, p, cls):
    """Type a and type p are one type for a pointer argument: the same index, or the same layout (a Virtual with the
    same fields in order, same class / enum / abstract name, a Null / Ref of one type, a fun with the same arity and
    register kinds)."""
    if a == p:
        return True
    ka, kp = T[a].kind.value, T[p].kind.value
    if ka != kp:
        return False
    da, dp = T[a].definition, T[p].definition
    if ka in (_K_ARRAY, _K_TYPE, _K_BYTES):
        return True
    if ka in (_K_OBJ, _K_STRUCT, _K_ENUM, _K_ABSTRACT):
        return da.name.resolve(code) == dp.name.resolve(code)
    if ka in (_K_NULL, _K_REF):
        return _ptr_same(code, T, da.type.value, dp.type.value, cls) if cls(da.type.value) == 'ptr' \
            else da.type.value == dp.type.value
    if ka == _K_VIRTUAL:  # a field's position is its slot: names and types in order
        return len(da.fields) == len(dp.fields) and all(
            x.name.resolve(code) == y.name.resolve(code) and x.type.value == y.type.value
            for x, y in zip(da.fields, dp.fields))
    if ka == _K_FUN:
        return len(da.args) == len(dp.args) and all(
            cls(x.value) == cls(y.value) for x, y in zip(da.args + [da.ret], dp.args + [dp.ret]))
    return False


def arg_type_issue(code, T, have, want, cls):
    """Why a register of type `have` cannot be a call argument of parameter type `want`, else None. Only pointer-class
    pairs are judged here (a pointer against an int / float / bool is the `args` kind rule's). HashLink does not
    convert a call argument: the JIT moves the register into the callee's slot as it is, so the callee reads a
    layout the value does not have. Rules (README "Argument types"):
    - same type, or the same layout (_ptr_same): fine. An obj to a parent class parameter: fine (an upcast).
    - a Dyn parameter takes any vdynamic pointer (obj, enum, fun, array, virtual, dynobj, Null<T>, Dyn). Bytes, hl.Type,
      abstract and Ref need ToDyn / are no vdynamic.
    - a Virtual parameter takes only a Virtual of the same layout. An obj, a dynobj or a Dyn-typed register needs
      ToVirtual first: the callee's SetField / Field read the Virtual's value / field-table slots (the tradegoods
      compareGoals Access violation).
    - a Dyn register into a class / enum / fun / array / Null<T> parameter is fine when it holds that value; it is
      not judged (the HL compiler would insert a cast, which no op here shows). Into a Virtual, bytes, type or Ref
      parameter it is flagged.
    - everything else (a parent class into a subclass parameter, a class into an enum, a fun of another arity, ...)
      is a different layout."""
    if have == want or cls(have) != 'ptr' or cls(want) != 'ptr':
        return None
    kh, kw = T[have].kind.value, T[want].kind.value
    if kw == _K_DYN:
        return None if kh in _VDYN else f'{_KIND_NAME.get(kh, kh)} is no vdynamic: box it with ToDyn'
    if kh == _K_DYN:
        if kw in (_K_VIRTUAL, _K_BYTES, _K_TYPE, _K_REF, _K_ABSTRACT):
            return f'a Dyn register into a {_KIND_NAME[kw]} parameter' + (': ToVirtual it' if kw == _K_VIRTUAL else '')
        return None
    if kw == _K_VIRTUAL:
        if kh == _K_VIRTUAL and _ptr_same(code, T, have, want, cls):
            return None
        return 'not a virtual of that layout: emit ToVirtual first'
    if kh in (_K_OBJ, _K_STRUCT) and kw in (_K_OBJ, _K_STRUCT):
        return None if _is_sub(T, have, want) or _ptr_same(code, T, have, want, cls) else 'not a subclass of the parameter class'
    if kh == kw and _ptr_same(code, T, have, want, cls):
        return None
    return 'a different layout'


def _callee_params(code, T, f, op, R, funs):
    """(callee function-type definition, index of the first checked argument, callee name) for a call op whose callee
    is statically known, else None. Call0-4 / CallN: the function itself. CallThis / CallMethod: the method of the
    receiver's class found by its proto index (vtable slot), searched up the super chain; the receiver is not checked
    for CallThis (reg 0) and, for CallMethod, is argument 0. CallClosure: the parameters of the closure register's
    function type; a Dyn closure is dynamic and not judged."""
    o, d = op.op, {k: v.value for k, v in op.df.items()}
    if 'fun' in d and o != 'CallClosure':
        fn = funs.get(d['fun'])
        return (T[fn.type.value].definition, 0, boot._name(code, fn)) if fn is not None else None
    if o == 'CallClosure':
        ft = T[R[d['fun']]]
        return (ft.definition, 0, 'closure r%d' % d['fun']) if ft.kind.value == _K_FUN else None
    if o in ('CallMethod', 'CallThis'):
        t = R[0] if o == 'CallThis' else R[d['args'][0].value] if d['args'] else None
        while t is not None and t >= 0 and T[t].kind.value == _K_OBJ:
            for pr in T[t].definition.protos:
                if pr.pindex.value == d['field']:
                    fn = funs.get(pr.findex.value)
                    return (T[fn.type.value].definition, 1, boot._name(code, fn)) if fn is not None else None
            sup = T[t].definition.super
            t = sup.value if sup.value >= 0 else None
    return None


def call_arg_issues(code, T, f, funs, cls, srcs=(), *, callee_cache=None, arg_memo=None):
    """[(op index, message)] for each call argument of f whose pointer type the callee's parameter does not accept
    (arg_type_issue). Message: `argtype <op> arg <j> <have> -> parameter <want> of <callee>: <why>`. Arguments of CallMethod
    /CallThis are numbered as the callee's parameters (this = 0)."""
    R = [r.value for r in f.regs]
    out = []
    memo = {} if arg_memo is None else arg_memo
    ccache = {} if callee_cache is None else callee_cache
    for i, op in enumerate(f.ops):
        o = op.op
        if not o.startswith('Call'):
            continue
        df = op.df
        if o == 'CallClosure':
            reg = df['fun'].value
            ckey = (o, R[reg], reg)
        elif o == 'CallThis':
            ckey = (o, R[0], df['field'].value)
        elif o == 'CallMethod':
            a0 = df['args'].value
            ckey = (o, R[a0[0].value] if a0 else None, df['field'].value)
        elif 'fun' in df:
            ckey = (o, df['fun'].value, None)
        else:
            continue
        got = ccache.get(ckey, _MISSING)
        if got is _MISSING:
            res = _callee_params(code, T, f, op, R, funs)
            got = (tuple(a.value for a in res[0].args), res[1], res[2]) if res is not None else None
            ccache[ckey] = got
        if got is None:
            continue
        want, first, name = got
        if 'args' in df:
            args = [x.value for x in df['args'].value]
        else:
            args = [df[k].value for k in _DIRECT_ARG_KEYS[o]]
        if o == 'CallThis':
            args = [0] + args
        for j in range(first, min(len(args), len(want))):
            key = (R[args[j]], want[j])
            issue = memo.get(key, _MISSING)
            if issue is _MISSING:
                issue = arg_type_issue(code, T, key[0], key[1], cls)
                memo[key] = issue
            if issue:
                out.append((i, f'argtype {o} arg {j} {_tname(code, T, key[0])} -> parameter {_tname(code, T, key[1])} '
                               f'of {name}: {issue}'))
    return out


def _enum_issue(code, f, i, R, T, cls):
    """Why enum op i of f is wrong, else None. The JIT compiles the whole module at load: a MakeEnum whose argument
    count differs from the construct's parameter count reads a register that does not exist and crashes D4X.exe before
    game.log opens (0xc0000005 at +0x13d05; dipobs 2026-12-17). Not baselinable (not an unassigned / untrapped finding)."""
    op = f.ops[i]
    d = {k: v.value for k, v in op.df.items()}
    et = R[d['dst'] if op.op != 'EnumField' else d['value']]
    if T[et].kind.value != 18:  # HL type kind ENUM
        return f'{op.op} on a register that is not an enum (type kind {T[et].kind.value})' if op.op == 'MakeEnum' else None
    cons = T[et].definition.constructs
    k = d['construct']
    if not 0 <= k < len(cons):
        return f'{op.op} construct {k} out of range ({len(cons)} constructs)'
    name = f'{T[et].definition.name.resolve(code) or "enum"}.{cons[k].name.resolve(code)}'
    want = [p.value for p in cons[k].params]
    if op.op == 'EnumField':
        if not 0 <= d['field'] < len(want):
            return f'EnumField {name} field {d["field"]} but it has {len(want)} parameters'
        if cls(R[d['dst']]) != cls(want[d['field']]):
            return f'EnumField {name} field {d["field"]} reads into {cls(R[d["dst"]])}, parameter is {cls(want[d["field"]])}'
        return None
    if op.op == 'EnumAlloc':
        return None  # the fields are set after it (SetEnumField); only the construct has to exist
    args = [a.value for a in d['args']]
    if len(args) != len(want):
        return f'MakeEnum {name} gets {len(args)} args, the construct has {len(want)} parameters (JIT crash at load)'
    bad = [(j, cls(R[a]), cls(w)) for j, (a, w) in enumerate(zip(args, want)) if cls(R[a]) != cls(w)]
    return f'MakeEnum {name} arg kind mismatch (index, got, parameter) {bad}' if bad else None


def frame_bytes(f):
    """The stack a function's registers take, 8 bytes each: the JIT gives every register a stack slot."""
    return 8 * len(f.regs)


def _trap_ranges(f):
    """[(first op, last op)] inside each try_() block of f: from the op after Trap to its EndTrap."""
    out = []
    for i, op in enumerate(f.ops):
        if op.op == 'Trap':
            e = i + op.df['offset'].value  # the op before the handler: EndTrap, or the JAlways over a logging handler
            if 0 < e < len(f.ops) and f.ops[e].op == 'JAlways' and f.ops[e - 1].op == 'EndTrap':
                e -= 1
            out.append((i + 1, e))
    return out


def _chain_over(code, n0, n1, built, limit, max_limit=None):
    """Roots of direct-call paths of appended functions whose summed frame bytes exceed `limit` (and <= `max_limit`
    when given). Returns `[(size, path, fns)]` sorted descending by size."""
    fns = {f.findex.value: f for f in code.functions[n0:n1]}
    kids = {i: sorted({t for _, t in _static_calls(f) if t in fns and t != i}) for i, f in fns.items()}
    memo, busy = {}, set()

    def deep(i):  # (bytes, path) of the heaviest path from i; a call cycle is cut where it closes
        if i in memo:
            return memo[i]
        busy.add(i)
        best = (0, [])
        for t in kids[i]:
            if t not in busy:
                d = deep(t)
                if d[0] > best[0]:
                    best = d
        busy.discard(i)
        memo[i] = (frame_bytes(fns[i]) + best[0], [i] + best[1])
        return memo[i]

    over = {i: deep(i) for i in fns if deep(i)[0] > limit and (max_limit is None or deep(i)[0] <= max_limit)}
    inner = {t for i in over for t in over[i][1][1:]}
    return [(size, path, fns) for i, (size, path) in sorted(over.items(), key=lambda kv: -kv[1][0]) if i not in inner]


def chain_issues(code, n0, n1, built):
    """Issues for the heaviest direct-call path of appended functions whose frames sum over CHAIN_BUDGET (the roots only: a path
    inside an over-budget path is the same finding). Vanilla's frames under and between ours are not counted."""
    out = []
    for size, path, fns in _chain_over(code, n0, n1, built, CHAIN_BUDGET):
        names = ' > '.join(f'f@{j} {built.get(j, ("?",))[0]} {frame_bytes(fns[j]) / 1024:.1f} KB' for j in path)
        out.append(f'chain {size / 1024:.1f} KB over CHAIN_BUDGET {CHAIN_BUDGET // 1024} KB: {names}')
    return out


def budget_warnings(code, n0, n1, built):
    """Non-failing early warnings for frames > FRAME_WARN (112 KB, 87.5%) and chains > CHAIN_WARN (140 KB, 87.5%)."""
    warns = []
    for f in code.functions[n0:n1]:
        fb_bytes = frame_bytes(f)
        if FRAME_WARN < fb_bytes <= FRAME_BUDGET:
            fidx = f.findex.value
            src = built.get(fidx, ('?',))[0]
            warns.append(f'WARNING: f@{fidx} {src} frame {fb_bytes / 1024:.1f} KB over FRAME_WARN '
                         f'{FRAME_WARN // 1024} KB (budget {FRAME_BUDGET // 1024} KB)')
    for size, path, fns in _chain_over(code, n0, n1, built, CHAIN_WARN, max_limit=CHAIN_BUDGET):
        names = ' > '.join(f'f@{j} {built.get(j, ("?",))[0]} {frame_bytes(fns[j]) / 1024:.1f} KB' for j in path)
        warns.append(f'WARNING: chain {size / 1024:.1f} KB over CHAIN_WARN {CHAIN_WARN // 1024} KB '
                     f'(budget {CHAIN_BUDGET // 1024} KB): {names}')
    return warns


DIRECT = frozenset(('Call0', 'Call1', 'Call2', 'Call3', 'Call4', 'CallN'))
REFERENCES = DIRECT | {'InstanceClosure', 'StaticClosure'}


def _static_calls(f):
    """Direct calls and vgate's immediate call of a static closure. CallClosure.fun is a register."""
    for j, op in enumerate(f.ops):
        if op.op in DIRECT:
            yield j, op.df['fun'].value
        elif op.op == 'CallClosure' and j:
            prev = f.ops[j - 1]
            if prev.op == 'StaticClosure' and prev.df['dst'].value == op.df['fun'].value:
                yield j, prev.df['fun'].value


# Ops that cannot throw: constants, register moves, every jump (a compare of two registers or a null test), plain
# int / float arithmetic and conversions, returns, a string constant load, a global slot read or write (`GetGlobal` / `SetGlobal`: a plain load / store in the module's global table, no null check; rules/cost.py's f64 totals), and a constructor alloc (HL's
# out-of-memory is a fatal abort, not a catchable exception). Calls, field reads, casts, indexing and the integer
# divisions do not. A DynSet on an object this function built itself (`_fresh`) and the string-box alloc
# `$String.__alloc__` (`_ALLOC`) cannot throw either: _leaks() excepts them, so a log row can be built before its try_().
_NO_THROW = frozenset(('Bool', 'Int', 'Float', 'Null', 'Mov', 'Ret', 'Label', 'Not', 'MakeEnum', 'Incr', 'Decr',
                       'Add', 'Sub', 'Mul', 'Neg', 'ToInt', 'ToSFloat', 'ToUFloat', 'New', 'String', 'GetGlobal',
                       'SetGlobal', 'StaticClosure')) | JUMPS
_ALLOC = '$String.__alloc__'


def _find_alloc_in_types(code, valid_ids=None):
    """Find _ALLOC ('$String.__alloc__') via code.types (O(types)); returns findex int or None if not uniquely found."""
    cls_name, _, method_name = _ALLOC.rpartition('.')
    hits = []
    for t in getattr(code, 'types', ()):
        d = getattr(t, 'definition', None)
        if d is None or not hasattr(d, 'name') or not hasattr(d, 'protos'):
            continue
        try:
            if d.name.resolve(code) != cls_name:
                continue
        except Exception:
            continue
        for pr in d.protos:
            if pr.name.resolve(code) == method_name:
                hits.append(pr.findex.value)
        if getattr(d, 'bindings', None):
            fields = d.resolve_fields(code)
            for b in d.bindings:
                if fields[b.field.value].name.resolve(code) == method_name:
                    hits.append(b.findex.value)
    if hits:
        if valid_ids is None:
            valid_ids = {f.findex.value for f in code.functions}
        hits = [h for h in hits if h in valid_ids]
    return hits[0] if len(hits) == 1 else None


def _alloc_findex(code, valid_ids=None):
    """Resolve _ALLOC ('$String.__alloc__') via code.types (O(types)), caching on `code`, with boot.func_by_name fallback."""
    cached = getattr(code, '_bcheck_alloc_findex', None)
    if cached is not None:
        return cached
    fid = _find_alloc_in_types(code, valid_ids)
    if fid is None:
        fid = boot.func_by_name(code, _ALLOC).findex.value
    try:
        code._bcheck_alloc_findex = fid
    except AttributeError:
        pass
    return fid


def call_targets(code, n=None):
    """Multiset of direct calls and closure bindings. Several vanilla predicates are wrapped at binding time."""
    from collections import Counter
    refs = REFERENCES
    counts = {}
    get = counts.get
    funcs = code.functions if n is None else code.functions[:n]
    for f in funcs:
        for op in f.ops:
            if op.op in refs:
                fid = op.df['fun'].value
                counts[fid] = get(fid, 0) + 1
    return Counter(counts)


def mark_wrapped(code, before, n0):
    """Set code.wrapped_originals: the vanilla functions whose calls or bindings the build redirected (the multiset
    `call_targets(code)` taken before the build lost them, counted over the vanilla functions only). A wrapper's call of one is its pass-through of the original.
    Also caches the vanilla-to-appended static call roots and _ALLOC findex on `code` in the same pass so `untrapped()`
    does not rescan `code.functions[:n0]`. Every build that is linted calls this: bcheck.build and campaign_probe.Probe."""
    from collections import Counter
    refs = REFERENCES
    direct = DIRECT
    n1 = len(code.functions)
    appended_ids = {f.findex.value for f in code.functions[n0:n1]}
    originals = set()
    after = {}
    after_get = after.get
    parent = {}
    for f in code.functions[:n0]:
        originals.add(f.findex.value)
        ops = f.ops
        calls = None
        for j, op in enumerate(ops):
            o = op.op
            if o in refs:
                fid = op.df['fun'].value
                after[fid] = after_get(fid, 0) + 1
                if fid in appended_ids and o in direct:
                    if calls is None:
                        calls = [(j, fid)]
                    else:
                        calls.append((j, fid))
            elif o == 'CallClosure' and j:
                prev = ops[j - 1]
                if prev.op == 'StaticClosure' and prev.df['dst'].value == op.df['fun'].value:
                    fid = prev.df['fun'].value
                    if fid in appended_ids:
                        if calls is None:
                            calls = [(j, fid)]
                        else:
                            calls.append((j, fid))
        if calls:
            ranges = _trap_ranges(f)
            fname = None
            for j, t in calls:
                if t not in parent and not any(a <= j <= b for a, b in ranges):
                    if fname is None:
                        fname = boot._name(code, f)
                    parent[t] = (None, fname)
    code.wrapped_originals = originals.intersection(before - Counter(after))
    try:
        code._bcheck_vanilla_scan = (n0, n1, parent)
        alloc_fid = _find_alloc_in_types(code, originals)
        if alloc_fid is not None:
            code._bcheck_alloc_findex = alloc_fid
    except AttributeError:
        pass


def _guarded(f):
    """Indices of the ops a try_() covers: its body and its handler (the logging handler calls aimod_traplog, which
    has a trap of its own)."""
    out = set()
    for i, op in enumerate(f.ops):
        if op.op != 'Trap':
            continue
        h = i + 1 + op.df['offset'].value  # the handler's first op
        end = h
        if f.ops[h - 1].op == 'JAlways':  # the normal path jumps over a logging handler
            end = h + f.ops[h - 1].df['offset'].value
        out.update(range(i + 1, end))
    return out


def _fresh(f):
    """Registers that only a `New` writes: an object this function allocated, never null."""
    new, other = set(), set()
    for op in f.ops:
        if 'dst' in op.df:
            (new if op.op == 'New' else other).add(op.df['dst'].value)
    return new - other


def _leaks(f, wrapped, appended, alloc=None):
    """Indices of the ops of f that can throw outside every try_() and are no pass-through call."""
    guarded, fresh = _guarded(f), _fresh(f)
    calls = dict(_static_calls(f))
    return [j for j, op in enumerate(f.ops) if j not in guarded and op.op not in _NO_THROW
            and op.op not in ('Trap', 'EndTrap')
            and not (op.op == 'DynSet' and op.df['obj'].value in fresh)
            and not (j in calls and (calls[j] in wrapped or calls[j] in appended or calls[j] == alloc))]


def untrapped(code, n0, n1, built):
    """Issues for appended functions reachable from a vanilla call site with a throwing op outside every try_().
    A vanilla function that calls an appended one outside its own try block is a root; from each root follow the
    direct calls that sit outside a try_() block. In a reached function every op must be unable to throw (_NO_THROW),
    sit inside a try_() (body or handler), or call a wrapped original or an appended function.
    Dynamic closures and method calls are not followed. Accept a reviewed one with `--update-baseline --reason`."""
    appended = {f.findex.value: f for f in code.functions[n0:n1]}
    alloc = _alloc_findex(code)
    wrapped = getattr(code, 'wrapped_originals', frozenset())
    scan = getattr(code, '_bcheck_vanilla_scan', None)
    if scan is not None and scan[0] == n0 and scan[1] == n1:
        parent = dict(scan[2])
    else:
        parent = {}
        for f in code.functions[:n0]:
            calls = [(j, t) for j, t in _static_calls(f) if t in appended]
            if calls:
                ranges = _trap_ranges(f)
                for j, t in calls:
                    if t not in parent and not any(a <= j <= b for a, b in ranges):
                        parent[t] = (None, boot._name(code, f))
    queue = list(parent)
    while queue:
        t = queue.pop()
        f = appended[t]
        ranges = _trap_ranges(f)
        for j, u in _static_calls(f):
            if u in appended and u not in parent and not any(a <= j <= b for a, b in ranges):
                parent[u] = (t, None)
                queue.append(u)

    def src(t):
        return built.get(t, ('?',))[0]
    out = []
    for t, f in appended.items():
        if t not in parent:
            continue
        leak = _leaks(f, wrapped, appended, alloc)
        if not leak:
            continue
        chain, cur = [], t
        while parent[cur][0] is not None:
            chain.append(src(cur))
            cur = parent[cur][0]
        chain.append(src(cur))
        srcs = built.get(t, ('?', {}, []))[2]
        at = srcs[leak[0]] if leak[0] < len(srcs) else '?'
        out.append(f'f@{t} {src(t)} untrapped: {f.ops[leak[0]].op} [{at}] outside any try_(), reachable from vanilla '
                   f'{parent[cur][1]} without a trap, via {" <- ".join(chain)}')
    return out


def dead_traps(code, n0, n1, built):
    """Issues for a try_() whose body holds only ops that cannot throw: the trap guards nothing (an error there
    would have been a builder bug, not an exception), so drop it; a wrapper's call to the original stays outside."""
    out = []
    for f in code.functions[n0:n1]:
        for a, b in _trap_ranges(f):
            if all(op.op in _NO_THROW or op.op == 'EndTrap' for op in f.ops[a:b + 1]):
                out.append(f'f@{f.findex.value} {built.get(f.findex.value, ("?",))[0]} dead trap at op{a - 1}: '
                           'the try_() body cannot throw')
    return out


def build(boot_name, wormtest=None, campaign_target=None, optest=None, roleplay=None):
    """Parse one boot and build the mod into it, with each op's rule source line recorded (the baseline keys use them).
    Returns (code, n0, n1, built): the appended functions are code.functions[n0:n1], `built` is FB.BUILT as of this build.
    inject.apply edits the parsed code in place, so a parse serves one build."""
    FB.TRACK_SRC = True
    code = boot.load(Path(__file__).resolve().parents[1] / 'backup' / boot_name)
    n0 = len(code.functions)
    before = call_targets(code)
    boot._ai_log(code, wormtest, campaign_target, optest, roleplay)
    mark_wrapped(code, before, n0)
    return code, n0, len(code.functions), dict(FB.BUILT)


def lint(code, n0, n1, built):
    """Lint the appended functions of a built code. Returns (non-flow issues, unassigned-read issues, key function
    for baseline entries, appended function count, op count)."""
    T = code.types
    kind_cls_get = _KIND_CLS.get
    cls_by_type = [kind_cls_get(t.kind.value, 'ptr') for t in T]
    cls = cls_by_type.__getitem__

    funs = {f.findex.value: f for f in code.functions}
    funs.update({n.findex.value: n for n in code.natives})
    field_cls_cache = {}
    direct_sig = {}
    callee_cache = {}
    arg_memo = {}
    issues = []
    for f in code.functions[n0:n1]:
        fidx = f.findex.value
        src, labels, srcs = built.get(fidx, ('?', {}, []))
        R = [r.value for r in f.regs]
        r_cls = [cls_by_type[r] for r in R]
        fret = cls_by_type[T[f.type.value].definition.ret.value]
        ops = f.ops
        for i, op in enumerate(ops):
            o = op.op
            df = op.df
            msg = None
            if o == 'Mov':
                dc, sc = r_cls[df['dst'].value], r_cls[df['src'].value]
                if dc != sc:
                    msg = (dc, sc)
            elif o in _ARITH:
                dc, ac, bc = r_cls[df['dst'].value], r_cls[df['a'].value], r_cls[df['b'].value]
                if not (dc == ac == bc):
                    msg = (dc, ac, bc)
            elif o in JUMPS:
                if 'a' in df:
                    ac, bc = r_cls[df['a'].value], r_cls[df['b'].value]
                    if ac != bc:
                        msg = (ac, bc)
                elif o in _NULL_JUMPS:
                    rc_v = r_cls[df['reg'].value]
                    if rc_v != 'ptr':
                        msg = rc_v
                elif o in _BOOL_JUMPS:
                    cc = r_cls[df['cond'].value]
                    if cc != 'bool':
                        msg = cc
            elif o in _FIELD_OPS:
                ot = R[df['obj'].value]
                fcls = field_cls_cache.get(ot)
                if fcls is None:
                    fcls = tuple(cls_by_type[fld.type.value] for fld in T[ot].definition.resolve_fields(code))
                    field_cls_cache[ot] = fcls
                want = fcls[df['field'].value]
                have = r_cls[df['dst'].value if o == 'Field' else df['src'].value]
                if want != have:
                    msg = (have, want)
            elif o in DIRECT:
                fun_id = df['fun'].value
                sig = direct_sig.get(fun_id)
                if sig is None:
                    ft = T[funs[fun_id].type.value].definition
                    sig = (tuple(cls_by_type[a.value] for a in ft.args), cls_by_type[ft.ret.value])
                    direct_sig[fun_id] = sig
                want_cls, ret_cls = sig
                args = [x.value for x in df['args'].value] if o == 'CallN' else [df[k].value for k in _DIRECT_ARG_KEYS[o]]
                if len(args) != len(want_cls):
                    msg = ('argc', len(args), len(want_cls))
                elif any(r_cls[a] != w for a, w in zip(args, want_cls)):
                    msg = ('args', [(j, r_cls[a], w) for j, (a, w) in enumerate(zip(args, want_cls)) if r_cls[a] != w])
                else:
                    dst_c = r_cls[df['dst'].value]
                    if dst_c != 'void' and dst_c != ret_cls:
                        msg = ('ret', dst_c, ret_cls)
            elif o == 'ToSFloat':
                dc, sc = r_cls[df['dst'].value], r_cls[df['src'].value]
                if not (sc[0] == 'i' and dc[0] == 'f'):
                    msg = (dc, sc)
            elif o == 'ToInt':
                dc, sc = r_cls[df['dst'].value], r_cls[df['src'].value]
                if not (sc[0] == 'f' and dc[0] == 'i'):
                    msg = (dc, sc)
            elif o in _INT_DST_OPS:
                dc = r_cls[df['dst'].value]
                if dc[0] != 'i':
                    msg = dc
            elif o == 'Bool':
                dc = r_cls[df['dst'].value]
                if dc != 'bool':
                    msg = dc
            elif o == 'Null':
                dc = r_cls[df['dst'].value]
                if dc != 'ptr':
                    msg = dc
            elif o == 'SafeCast':
                dc = _unguarded_downcast(code, f, i, R, T)
                if dc:
                    msg = ('downcast without is_a: use B.as_a', *dc, srcs[i] if i < len(srcs) else '?')
            elif o in _ENUM_OPS:
                em = _enum_issue(code, f, i, R, T, cls)
                if em:
                    msg = em
            elif o == 'Ret':
                if fret != 'void':
                    rc_v = r_cls[df['ret'].value]
                    if rc_v != fret:
                        msg = (rc_v, fret)
            elif o == 'Trap':
                h = i + 1 + df['offset'].value
                e = h - 1  # EndTrap, or EndTrap + JAlways over a logging handler (inject.FB.trap_hook)
                if ops[e].op == 'JAlways' and ops[e - 1].op == 'EndTrap':
                    e -= 1
                if ops[e].op != 'EndTrap':
                    msg = 'no EndTrap before handler'
                else:
                    for j in range(i + 1, e):
                        q = ops[j]
                        t = j + 1 + q.df['offset'].value if q.op in JUMPS else None
                        if q.op == 'Ret' or (t is not None and not i + 1 <= t <= e):
                            issues.append(f'f@{fidx} op{j} {q.op} leaves trap@{i}')
            if msg:
                issues.append(f'f@{fidx} {src} op{i} [{srcs[i] if i < len(srcs) else "?"}] {o} {msg}')
        for i, why in call_arg_issues(code, T, f, funs, cls, callee_cache=callee_cache, arg_memo=arg_memo):
            issues.append(f'f@{fidx} {src} op{i} [{srcs[i] if i < len(srcs) else "?"}] {why}')
        for i, t, name in backward_non_label(f):
            issues.append(f'f@{fidx} op{i} backward jump lands on {name} at op{t}, not a Label')
        nargs = len(T[f.type.value].definition.args)
        if frame_bytes(f) > FRAME_BUDGET:
            issues.append(f'f@{fidx} {src} frame {frame_bytes(f)} bytes over FRAME_BUDGET {FRAME_BUDGET}')
        for i, o, r, k in _flow(f, nargs, T, cls):
            at = srcs[i] if i < len(srcs) else '?'
            issues.append(f'f@{fidx} {src} op{i} [{at}] {o} reads r{r} ({k}) unassigned on some path')
    issues += chain_issues(code, n0, n1, built)
    issues += untrapped(code, n0, n1, built)
    issues += dead_traps(code, n0, n1, built)
    # unassigned reads: many are guarded by a separate flag set together with the register (the builder's usual
    # `ok` / `apok` pattern), which a flow check can't see. Reviewed ones are accepted in BASELINE (key = rule, source
    # line, op, kind); only new ones count. `--update-baseline` rewrites it after a review.
    src_cache = {}

    # module name (as inject._src_mod reports it: file stem, a package's __init__ by its package name) -> file
    tools_dir = Path(__file__).resolve().parent
    mod_files = {}
    for p_ in sorted(tools_dir.glob('*.py')) + sorted((tools_dir / 'rules').rglob('*.py')):
        mod_files.setdefault(p_.parent.name if p_.stem == '__init__' else p_.stem, p_)

    def line_text(ref):  # 'mod:line' -> that line's code (line numbers shift with every edit; the code doesn't)
        mod, _, ln = ref.partition(':')
        p = mod_files.get(mod)
        if p is None:
            return ref
        lines = src_cache.setdefault(p, p.read_text(encoding='utf-8').splitlines())
        return lines[int(ln) - 1].strip() if ln.isdigit() and int(ln) <= len(lines) else ref

    def key(x):
        m = re.search(r'\[([^\]]*)\]', x)
        chain = ' <- '.join(line_text(r) for r in m.group(1).split(' <- ')) if m else ''
        return re.sub(r'f@\d+ | op\d+| reads r\d+|\[[^\]]*\]', '', x) + ' | ' + chain
    reviewed = ('unassigned', 'untrapped', 'argtype')  # kinds a reviewer can accept in BASELINE
    flow = [x for x in issues if any(k in x for k in reviewed)]
    other = [x for x in issues if not any(k in x for k in reviewed)]
    n_ops = sum(len(f.ops) for f in code.functions[n0:n1])
    return other, flow, key, n1 - n0, n_ops


def _boots(names=None):
    """--boot NAME (repeatable) picks boots; the default is both. Function ids differ between hlboot.dat and
    hlbootdx.dat, so an id-keyed lint of one says nothing certain about the other."""
    if names is None:
        names = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--boot' and i + 1 < len(sys.argv)]
    bad = [n for n in names if n not in BOOTS]
    if bad:
        sys.exit(f'bcheck: unknown boot {bad}; choose from {BOOTS}')
    return list(dict.fromkeys(names)) if names else list(BOOTS)


def _reason():
    i = sys.argv.index('--reason') if '--reason' in sys.argv else -1
    return sys.argv[i + 1].strip() if 0 <= i < len(sys.argv) - 1 else ''


def _update_baseline(keys, known, reason=None):
    """Rewrite the baseline to exactly `keys`, but only with `--reason "why"`: print every entry added or dropped
    and keep a `# date reason` trail line in the file so a review of the file shows who accepted what and why."""
    reason = _reason() if reason is None else reason
    added, dropped = sorted(keys - known), sorted(known - keys)
    print(f'baseline: accepting {len(added)} new, dropping {len(dropped)} gone ({reason})')
    for x in added:
        print('  + ' + x)
    for x in dropped:
        print('  - ' + x)
    trail = [x for x in (BASELINE.read_text(encoding='utf-8').splitlines() if BASELINE.exists() else [])
             if x.startswith('# ')]
    trail.append(f'# {time.strftime("%Y-%m-%d")} +{len(added)} -{len(dropped)}: {reason}')
    BASELINE.write_text(NL.join(trail + sorted(keys)) + NL, encoding='utf-8')


def accepted():
    """The reviewed unassigned / untrapped findings in the baseline file."""
    if not BASELINE.exists():
        return set()
    return {x for x in BASELINE.read_text(encoding='utf-8').splitlines() if x and not x.startswith('#')}


def new_issues(code, n0, n1, built):
    """Every issue of a built code that the baseline does not accept (what the exit code of bcheck.py counts)."""
    other, flow, key, _, _ = lint(code, n0, n1, built)
    known = accepted()
    return other + [x for x in flow if key(x) not in known]


def _env_switches():
    raw = os.environ.get('AIMOD_SWITCHES')
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except ValueError:
        return raw


_INITIAL_SWITCHES = _env_switches()


def _apply_scenario(scenario_name):
    if scenario_name is None:
        if 'rules.thresholds' in sys.modules and _env_switches() != _INITIAL_SWITCHES:
            raise SystemExit(
                'bcheck: cannot mix default build with scenario switches in one process; omit --serial'
            )
        return {}
    import mod
    sc = mod.load_scenario(scenario_name)
    switches = sc.get('switches') or {}
    if 'rules.thresholds' in sys.modules:
        if _env_switches() != switches:
            raise SystemExit(
                f'bcheck: scenario {scenario_name!r} has different switches than an earlier scenario in this '
                'process; omit --serial'
            )
    else:
        mod.set_switches(switches)
    mod.check_roleplay(sc)
    return sc


def _check_one(scenario_name, boot_name, want_commands, known):
    """Build and lint one (scenario, boot) pair; top-level so ProcessPoolExecutor workers can pickle it."""
    keys = _apply_scenario(scenario_name)
    code, n0, n1, built = build(boot_name, keys.get('wormTest'), keys.get('campaignTarget'), keys.get('opTest'),
                                keys.get('roleplay'))
    commands = list(command_sites(code, code.functions[n0:n1], built)) if want_commands else []
    other, flow, key, n_funcs, n_ops = lint(code, n0, n1, built)
    warnings = budget_warnings(code, n0, n1, built)
    seen = {key(x) for x in flow}
    new = [x for x in flow if key(x) not in known]
    issues = other + new
    accepted_count = len(flow) - len(new)
    del code, built
    return {
        'scenario': scenario_name,
        'boot': boot_name,
        'commands': commands,
        'issues': issues,
        'warnings': warnings,
        'seen': seen,
        'n_funcs': n_funcs,
        'n_ops': n_ops,
        'accepted': accepted_count,
    }


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description='Offline lint of appended testbed functions.')
    parser.add_argument('--boot', action='append', dest='boots', metavar='NAME',
                        help=f'boot file to lint (repeatable; default: {", ".join(BOOTS)})')
    parser.add_argument('--scenario', action='append', dest='scenarios', metavar='NAME',
                        help='scenario name to lint (repeatable; "default" or "" means default build)')
    parser.add_argument('--commands', action='store_true',
                        help='list direct engine command sites in emitted functions')
    parser.add_argument('--update-baseline', action='store_true',
                        help='rewrite bcheck_baseline.txt to the reviewed findings (requires --reason)')
    parser.add_argument('--reason', default='', help='reason recorded when using --update-baseline')
    parser.add_argument('--serial', action='store_true',
                        help='run checks sequentially instead of in parallel workers')
    args = parser.parse_args(argv)
    boots = _boots(args.boots or [])
    if args.scenarios:
        scenarios = list(dict.fromkeys(None if s in ('', 'default') else s for s in args.scenarios))
    else:
        scenarios = [None]
    return args, boots, scenarios


def _run_jobs(jobs, want_commands, known, serial=False):
    if not serial and len(jobs) > 1:
        from concurrent.futures import ProcessPoolExecutor
        workers = min(len(jobs), max(1, (os.cpu_count() or 2) // 2))
        try:
            pool = ProcessPoolExecutor(max_workers=workers, max_tasks_per_child=1)
        except (PermissionError, OSError):
            # Restricted Windows tokens may deny creation of the worker pipes.
            print('Worker pool unavailable (access denied). Running checks sequentially.', flush=True)
        else:
            with pool:
                try:
                    futs = [pool.submit(_check_one, sc, bname, want_commands, known) for sc, bname in jobs]
                except (PermissionError, OSError):
                    print('Worker pool unavailable (access denied). Running checks sequentially.', flush=True)
                else:
                    return [f.result() for f in futs]
    return [_check_one(sc, bname, want_commands, known) for sc, bname in jobs]


def main(argv=None):
    args, boots, scenarios = _parse_args(argv)
    reason = args.reason.strip()
    if args.update_baseline and not reason:
        sys.exit('bcheck: --update-baseline needs --reason "why these unassigned reads are fine" (nothing built)')
    if any(sc is not None for sc in scenarios):
        import mod
        for sc in scenarios:
            if sc is not None:
                mod.load_scenario(sc)  # fail fast on unknown scenario names before spawning workers
    known = accepted()
    jobs = [(sc, bname) for sc in scenarios for bname in boots]
    results = _run_jobs(jobs, args.commands, known, serial=args.serial)
    total, seen = 0, set()
    multi_scenario = len(scenarios) > 1
    for res in results:
        for site in res['commands']:
            print('command', *site, sep=chr(9))
        seen |= res['seen']
        warnings = res.get('warnings') or []
        if warnings:
            print(NL.join(warnings))
        issues = res['issues']
        if issues:
            print(NL.join(issues))
        label = f"{res['scenario'] or 'default'}/{res['boot']}" if multi_scenario else res['boot']
        print(f"{label}: {res['n_funcs']} appended functions ({res['n_ops']} ops), {len(issues)} issues "
              f"({res['accepted']} accepted unassigned / untrapped in {BASELINE.name})", flush=True)
        total += len(issues)
    if args.update_baseline:
        _update_baseline(seen, known, reason)
    print(f'{total} issues')
    return 1 if total else 0


if __name__ == '__main__':
    sys.exit(main())
