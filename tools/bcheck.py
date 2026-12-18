"""Offline lint of the appended (testbed) functions: register-kind mismatches and trap leaks.

Usage: .venv\\Scripts\\python.exe tools\\bcheck.py  (from ai-mod). Exits 1 on any issue. Builds both boots in
memory from backup/, one after the other (one parse per build because inject.apply edits the parsed code in place).
The default build of hlboot.dat is also linted by tools/test_bcheck.py on the build the unit tests share
(campaign_probe.Probe.shared), so that build is made once per check; run this CLI for the other boot
(`--boot hlbootdx.dat`) and for builds with other AIMOD_SWITCHES.
Add --boot hlboot.dat (or hlbootdx.dat) to lint one boot only.
Add --commands to list direct engine command sites in emitted functions, including diagnostic wrappers.
Add --scenario NAME to lint the scenario's AI build (switches, roleplay, wormTest, opTest and campaignTarget).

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
JUMPS = {'JTrue', 'JFalse', 'JNull', 'JNotNull', 'JSLt', 'JSGte', 'JSGt', 'JSLte', 'JULt', 'JUGte', 'JNotLt',
         'JNotGte', 'JEq', 'JNotEq', 'JAlways'}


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
    R = [r.value for r in f.regs]

    def succ(i):
        op = ops[i]
        o = op.op
        d = op.df
        out = []
        if o in ('Ret', 'Throw', 'Rethrow'):
            return out
        if o in JUMPS:
            out.append(i + 1 + d['offset'].value)
            if o != 'JAlways':
                out.append(i + 1)
            return out
        if o == 'Switch':
            out.extend(i + 1 + x for x in [v.value for v in d['offsets'].value])
            out.append(i + 1)
            return out
        out.append(i + 1)
        return out

    def regs_of(op):
        spec = opcodes.get(op.op, {})
        reads, writes = [], []
        for k, kind in spec.items():
            if k not in op.df:
                continue
            v = op.df[k]
            if kind == 'Reg':
                (writes if k == 'dst' or (op.op == 'Trap' and k == 'exc') else reads).append(v.value)
                if op.op == 'Incr' and k == 'dst':
                    reads.append(v.value)
            elif kind == 'Regs':
                reads.extend(x.value for x in v.value)
        return reads, writes

    entry = (1 << nargs) - 1
    state = [None] * n
    state[0] = entry
    work = [0]
    while work:
        i = work.pop()
        if i >= n:
            continue
        cur = state[i]
        reads, writes = regs_of(ops[i])
        out = cur
        for w in writes:
            out |= 1 << w
        targets = succ(i)
        if ops[i].op == 'Trap':  # the handler: what was assigned at the Trap, plus the exception
            h = i + 1 + ops[i].df['offset'].value
            hs = cur | (1 << ops[i].df['exc'].value)
            targets = [i + 1]
            if h < n and (state[h] is None or state[h] & hs != state[h]):
                state[h] = hs if state[h] is None else state[h] & hs
                work.append(h)
        for t in targets:
            if t >= n:
                continue
            if state[t] is None:
                state[t] = out
                work.append(t)
            elif state[t] & out != state[t]:
                state[t] &= out
                work.append(t)
    bad = []
    for i, op in enumerate(ops):
        if state[i] is None:
            continue
        reads, _ = regs_of(op)
        for r in reads:
            if not state[i] >> r & 1 and cls(R[r]) != 'void':
                bad.append((i, op.op, r, cls(R[r])))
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
    """SafeCast op i casts a class value (a class register, or one Mov'd to Dyn just before) to another class and a
    JNull on the result follows, with no isOfType test (B.as_a: isOfType, JFalse, Mov, cast) before it: the two class
    names, else None."""
    d = {k: v.value for k, v in f.ops[i].df.items()}
    dst = R[d['dst']]
    if T[dst].kind.value != 11 or i + 1 >= len(f.ops):
        return None
    nxt = f.ops[i + 1]
    if nxt.op != 'JNull' or nxt.df['reg'].value != d['dst']:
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


def call_arg_issues(code, T, f, funs, cls, srcs=()):
    """[(op index, message)] for each call argument of f whose pointer type the callee's parameter does not accept
    (arg_type_issue). Message: `argtype <op> arg <j> <have> -> parameter <want> of <callee>: <why>`. Arguments of CallMethod
    /CallThis are numbered as the callee's parameters (this = 0)."""
    R = [r.value for r in f.regs]
    out, memo = [], {}
    for i, op in enumerate(f.ops):
        if not op.op.startswith('Call'):
            continue
        got = _callee_params(code, T, f, op, R, funs)
        if got is None:
            continue
        ft, first, name = got
        d = {k: v.value for k, v in op.df.items()}
        args = [x.value for x in d['args']] if 'args' in d else [d[f'arg{j}'] for j in range(int(op.op[4:]))]
        want = [a.value for a in ft.args]
        if op.op == 'CallThis':
            args = [0] + args
        for j in range(first, min(len(args), len(want))):
            key = (R[args[j]], want[j])
            if key not in memo:
                memo[key] = arg_type_issue(code, T, key[0], key[1], cls)
            if memo[key]:
                out.append((i, f'argtype {op.op} arg {j} {_tname(code, T, key[0])} -> parameter {_tname(code, T, key[1])} '
                               f'of {name}: {memo[key]}'))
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


def chain_issues(code, n0, n1, built):
    """Issues for the heaviest direct-call path of appended functions whose frames sum over CHAIN_BUDGET (the roots only: a path
    inside an over-budget path is the same finding). Vanilla's frames under and between ours are not counted."""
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

    over = {i: deep(i) for i in fns if deep(i)[0] > CHAIN_BUDGET}
    inner = {t for i in over for t in over[i][1][1:]}
    out = []
    for i, (size, path) in sorted(over.items(), key=lambda kv: -kv[1][0]):
        if i in inner:
            continue
        names = ' > '.join(f'f@{j} {built.get(j, ("?",))[0]} {frame_bytes(fns[j]) / 1024:.1f} KB' for j in path)
        out.append(f'chain {size / 1024:.1f} KB over CHAIN_BUDGET {CHAIN_BUDGET // 1024} KB: {names}')
    return out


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


def call_targets(code, n=None):
    """Multiset of direct calls and closure bindings. Several vanilla predicates are wrapped at binding time."""
    from collections import Counter
    return Counter(op.df['fun'].value for f in code.functions[:n] for op in f.ops
                   if op.op in REFERENCES)


def mark_wrapped(code, before, n0):
    """Set code.wrapped_originals: the vanilla functions whose calls or bindings the build redirected (the multiset
    `call_targets(code)` taken before the build lost them, counted over the vanilla functions only). A wrapper's call of one is its pass-through of the original.
    Every build that is linted calls this: bcheck.build and campaign_probe.Probe."""
    originals = {f.findex.value for f in code.functions[:n0]}
    code.wrapped_originals = originals.intersection(before - call_targets(code, n0))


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
    alloc = boot.func_by_name(code, _ALLOC).findex.value
    wrapped = getattr(code, 'wrapped_originals', frozenset())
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

    def cls(t):
        k = T[t].kind.value
        if k in (1, 2, 3, 4):
            return f'i{k}'
        if k in (5, 6):
            return f'f{k}'
        return {7: 'bool', 0: 'void'}.get(k, 'ptr')

    funs = {f.findex.value: f for f in code.functions}
    funs.update({n.findex.value: n for n in code.natives})
    issues = []
    for f in code.functions[n0:n1]:
        R = [r.value for r in f.regs]
        rc = lambda r: cls(R[r])  # noqa: E731
        fret = cls(T[f.type.value].definition.ret.value)
        for i, op in enumerate(f.ops):
            d = {k: v.value for k, v in op.df.items()}
            o, msg = op.op, None
            if o == 'Mov' and rc(d['dst']) != rc(d['src']):
                msg = (rc(d['dst']), rc(d['src']))
            elif o in ('Add', 'Sub', 'Mul', 'SDiv', 'UDiv', 'SMod') and len({rc(d['dst']), rc(d['a']), rc(d['b'])}) > 1:
                msg = (rc(d['dst']), rc(d['a']), rc(d['b']))
            elif o in JUMPS and 'a' in d and rc(d['a']) != rc(d['b']):
                msg = (rc(d['a']), rc(d['b']))
            elif o in ('JNull', 'JNotNull') and rc(d['reg']) != 'ptr':
                msg = rc(d['reg'])
            elif o in ('JTrue', 'JFalse') and rc(d['cond']) != 'bool':
                msg = rc(d['cond'])
            elif o == 'ToSFloat' and not (rc(d['src'])[0] == 'i' and rc(d['dst'])[0] == 'f'):
                msg = (rc(d['dst']), rc(d['src']))
            elif o == 'ToInt' and not (rc(d['src'])[0] == 'f' and rc(d['dst'])[0] == 'i'):
                msg = (rc(d['dst']), rc(d['src']))
            elif o in ('Incr', 'Int', 'EnumIndex') and rc(d['dst'])[0] != 'i':
                msg = rc(d['dst'])
            elif o == 'Bool' and rc(d['dst']) != 'bool':
                msg = rc(d['dst'])
            elif o == 'Null' and rc(d['dst']) != 'ptr':
                msg = rc(d['dst'])
            elif o in ('Field', 'SetField'):
                fs = T[R[d['obj']]].definition.resolve_fields(code)
                want, have = cls(fs[d['field']].type.value), rc(d['dst'] if o == 'Field' else d['src'])
                if want != have:
                    msg = (have, want)
            elif o.startswith('Call') and o not in ('CallMethod', 'CallThis', 'CallClosure') and 'fun' in d:
                ft = T[funs[d['fun']].type.value].definition
                args = [x.value for x in d['args']] if 'args' in d else [d[f'arg{j}'] for j in range(int(o[4:]))]
                want = [a.value for a in ft.args]
                if len(args) != len(want):
                    msg = ('argc', len(args), len(want))
                elif any(rc(a) != cls(w) for a, w in zip(args, want)):
                    msg = ('args', [(j, rc(a), cls(w)) for j, (a, w) in enumerate(zip(args, want)) if rc(a) != cls(w)])
                elif rc(d['dst']) not in ('void', cls(ft.ret.value)):
                    msg = ('ret', rc(d['dst']), cls(ft.ret.value))
            elif o == 'SafeCast' and (dc := _unguarded_downcast(code, f, i, R, T)):
                srcs = built.get(f.findex.value, ('?', {}, []))[2]
                msg = ('downcast without is_a: use B.as_a', *dc, srcs[i] if i < len(srcs) else '?')
            elif o in ('MakeEnum', 'EnumAlloc', 'EnumField') and (em := _enum_issue(code, f, i, R, T, cls)):
                msg = em
            elif o == 'Ret' and fret != 'void' and rc(d['ret']) != fret:
                msg = (rc(d['ret']), fret)
            elif o == 'Trap':
                h = i + 1 + d['offset']
                e = h - 1  # EndTrap, or EndTrap + JAlways over a logging handler (inject.FB.trap_hook)
                if f.ops[e].op == 'JAlways' and f.ops[e - 1].op == 'EndTrap':
                    e -= 1
                if f.ops[e].op != 'EndTrap':
                    msg = 'no EndTrap before handler'
                else:
                    for j in range(i + 1, e):
                        q = f.ops[j]
                        t = j + 1 + q.df['offset'].value if q.op in JUMPS else None
                        if q.op == 'Ret' or (t is not None and not i + 1 <= t <= e):
                            issues.append(f'f@{f.findex.value} op{j} {q.op} leaves trap@{i}')
            if msg:
                b_ = built.get(f.findex.value, ('?', {}, []))  # rule name + source line, like the unassigned-read line
                issues.append(f'f@{f.findex.value} {b_[0]} op{i} [{b_[2][i] if i < len(b_[2]) else "?"}] {o} {msg}')
        srcs_ = built.get(f.findex.value, ('?', {}, []))[2]
        for i, why in call_arg_issues(code, T, f, funs, cls):
            issues.append(f'f@{f.findex.value} {built.get(f.findex.value, ("?",))[0]} op{i} '
                          f'[{srcs_[i] if i < len(srcs_) else "?"}] {why}')
        for i, t, name in backward_non_label(f):
            issues.append(f'f@{f.findex.value} op{i} backward jump lands on {name} at op{t}, not a Label')
        nargs = len(T[f.type.value].definition.args)
        src, labels, srcs = built.get(f.findex.value, ('?', {}, []))
        if frame_bytes(f) > FRAME_BUDGET:
            issues.append(f'f@{f.findex.value} {src} frame {frame_bytes(f)} bytes over FRAME_BUDGET {FRAME_BUDGET}')
        for i, o, r, k in _flow(f, nargs, T, cls):
            at = srcs[i] if i < len(srcs) else '?'
            issues.append(f'f@{f.findex.value} {src} op{i} [{at}] {o} reads r{r} ({k}) unassigned on some path')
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


def _boots():
    """--boot NAME (repeatable) picks boots; the default is both. Function ids differ between hlboot.dat and
    hlbootdx.dat, so an id-keyed lint of one says nothing certain about the other."""
    names = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--boot' and i + 1 < len(sys.argv)]
    bad = [n for n in names if n not in BOOTS]
    if bad:
        sys.exit(f'bcheck: unknown boot {bad}; choose from {BOOTS}')
    return names or list(BOOTS)


def _reason():
    i = sys.argv.index('--reason') if '--reason' in sys.argv else -1
    return sys.argv[i + 1].strip() if 0 <= i < len(sys.argv) - 1 else ''


def _update_baseline(keys, known):
    """Rewrite the baseline to exactly `keys`, but only with `--reason "why"`: print every entry added or dropped
    and keep a `# date reason` trail line in the file so a review of the file shows who accepted what and why."""
    reason = _reason()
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


def main():
    if '--update-baseline' in sys.argv and not _reason():
        sys.exit('bcheck: --update-baseline needs --reason "why these unassigned reads are fine" (nothing built)')
    keys = {}
    if '--scenario' in sys.argv:
        import mod
        keys = mod.load_scenario(sys.argv[sys.argv.index('--scenario') + 1])
        mod.set_switches(keys.get('switches'))
        mod.check_roleplay(keys)
    known = accepted()
    total, seen = 0, set()
    for name in _boots():
        code, n0, n1, built = build(name, keys.get('wormTest'), keys.get('campaignTarget'), keys.get('opTest'),
                                    keys.get('roleplay'))
        if '--commands' in sys.argv:
            for site in command_sites(code, code.functions[n0:n1], built):
                print('command', *site, sep=chr(9))
        other, flow, key, n_funcs, n_ops = lint(code, n0, n1, built)
        seen |= {key(x) for x in flow}
        new = [x for x in flow if key(x) not in known]
        issues = other + new
        print(NL.join(issues))
        print(f'{name}: {n_funcs} appended functions ({n_ops} ops), {len(issues)} issues ({len(flow) - len(new)} accepted '
              f'unassigned / untrapped in {BASELINE.name})', flush=True)
        total += len(issues)
        del code, built
    if '--update-baseline' in sys.argv:
        _update_baseline(seen, known)
    print(f'{total} issues')
    return 1 if total else 0


if __name__ == '__main__':
    sys.exit(main())
