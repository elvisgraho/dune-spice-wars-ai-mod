"""Pure-Python contract & invariant tests for:
1. `rules/opsbrain/buying.py` (`build_ops_buy`): kit Intel reserve (`KIT_KEEP` / `KIT_NEED`) when `prep=True` and
   `due=False` (must scan `getAvailableMissions`, not filtered `res`, keep `MDefenseSabotage` un-offered until `due`,
   spare `MCeaseFire` while `due=False`, and clear reserves when locked / started / held / not preparer).
2. `rules/cgwar.py` (`build_cg_war`) & `rules/ballotviews.py` (`_cg_score`): Diplomatic Congresses war valuation and
   coalition-assault scoring invariants (no self-sabotage of active Phase 2 assaults, no spurious peace credit for
   ephemeral DMZ / racer / leader / third-party-besieged / unseen wars, monotone assault penalties).

Runs offline without `work/data.original.cdb` or `backup/hlboot.dat`: emits the real ops through a lightweight
fake bytecode builder, validates CFG contracts (labels, traps, definite register assignment), and executes the
emitted ops directly. Checks contracts and invariants only (README "What offline tests may check")."""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from rules import game_data  # noqa: E402


def _seed_fake_cdb():
    """Minimal synthetic CDB sheets so rules modules import without work/data.original.cdb."""
    if 'original' in game_data._DB:
        return False
    if (game_data._WORK / 'data.original.cdb').exists():
        return False
    game_data._DB['original'] = {
        'attribute': {'lines': [
            {'id': 'Village_NotAdjacentToSelfRegion_GainTTrait'},
            {'id': 'Outpost_DistanceCost_MRatio'},
            {'id': 'Outpost_PreviouslyOwned_AnnexCost_MRatio'},
            {'id': 'AnnexationCost_PillagePenalty_MRatio'},
            {'id': 'DeepDesert_Surounded_GainControl'},
        ]},
        'constant': {'lines': [
            {'id': 'AI_PowerBalance_ArmyLengthFactor', 'value': 0.5},
            {'id': 'Assassination_Score_Required', 'value': 50.0},
            {'id': 'Assassination_Progress_Per_Agent', 'value': 1.0},
            {'id': 'Assassination_Progress_Per_CounterAgent', 'value': -0.065},
            {'id': 'AI_Assassination_Factor_SendAssassin', 'values': [{'val': 0.4}, {'val': 0.6}]},
        ]},
        'building': {'lines': [{'id': 'Airfield', 'props': {'notForFactions': [{'faction': 'Fremen'}]}}]},
        'faction': {'lines': [{'id': k} for k in ('Atreides', 'Harkonnen', 'Smugglers', 'Fremen')]},
        'infiltration': {'lines': [{'id': 'IFaction', 'productionPerAgent': [{'res': 'Intel', 'qty': 2.0}]}]},
        'mission': {'lines': [
            {'id': 'MCeaseFire', 'cost': [{'res': 'Intel', 'qty': 500.0}, {'res': 'Solari', 'qty': 500.0}]},
            {'id': 'MDefenseSabotage', 'cost': [{'res': 'Intel', 'qty': 500.0}, {'res': 'Solari', 'qty': 500.0}]},
            {'id': 'MAdministrativeBurden', 'cost': [{'res': 'Intel', 'qty': 500.0}, {'res': 'Solari', 'qty': 500.0}]},
            {'id': 'MGearSabotage', 'cost': [{'res': 'Intel', 'qty': 100.0}, {'res': 'Solari', 'qty': 200.0}]},
            {'id': 'MSupplyDrop', 'cost': [{'res': 'Intel', 'qty': 100.0}, {'res': 'Solari', 'qty': 100.0}]},
            {'id': 'CellSearch', 'cost': [{'res': 'Solari', 'qty': 200.0}]},
            {'id': 'Assassination', 'cost': [{'res': 'Intel', 'qty': 500.0}, {'res': 'Solari', 'qty': 1000.0}],
             'requiredLevels': [{'category': 'IFaction', 'level': 3}, {'category': 'ILandsraad', 'level': 1}]},
            {'id': 'InfiltrationCells', 'cost': [{'res': 'Intel', 'qty': 150.0}, {'res': 'Solari', 'qty': 200.0}]},
        ]},
    }
    return True


_SEEDED = _seed_fake_cdb()

from rules import bkstate as bks  # noqa: E402
from rules import ballotviews  # noqa: E402
from rules import cgwar  # noqa: E402
from rules.opsbrain import buying  # noqa: E402


class Obj(dict):
    __hash__ = object.__hash__
    __eq__ = object.__eq__
    __ne__ = object.__ne__


class Arr(list):
    def get(self, name, default=None):
        if name == 'array':
            return self
        if name == 'length':
            return len(self)
        return default


class _Val:
    def __init__(self, v):
        self.value = v


class _FnDef:
    def __init__(self, args, ret):
        self.args = [_Val(a) for a in args]
        self.ret = _Val(ret)


class _TypeDef:
    def __init__(self, definition=None):
        self.definition = definition


class _FnRec:
    def __init__(self, name, findex, tid):
        self.name = name
        self.findex = _Val(findex)
        self.type = _Val(tid)
        self.ops = []


class _FakeCode:
    def __init__(self):
        self.types = {}
        self.i32s = []
        self.f64s = []
        self.strings = []

    def add_i32(self, v):
        self.i32s.append(int(v))
        return _Val(len(self.i32s) - 1)

    def add_f64(self, v):
        self.f64s.append(float(v))
        return _Val(len(self.f64s) - 1)

    def add_string(self, s):
        self.strings.append(s)
        return _Val(len(self.strings) - 1)


class MiniCx:
    """Lightweight type/function/global table matching inject.Ctx's emitter API."""

    def __init__(self):
        self.code = _FakeCode()
        self._types = {}
        self._funcs = {}
        self._by_fid = {}
        self._globals = {}
        self._next_fid = 100
        self.helpers = {}
        self.built = {}
        for name in ('void', 'i32', 'f64', 'bool', 'bytes', 'dyn', 'dynobj', 'String',
                     'ent.Faction', 'ent.Entity', 'ent.Structure', 'ent.Army', 'ent.Zone',
                     'logic.state.State', 'logic.ai.Spying', 'logic.faction.MissionManager',
                     'hl.types.ArrayObj', 'haxe.ds.StringMap', 'haxe.ds.ObjectMap'):
            self.t(name)
        # Seed functions whose signatures builders inspect directly
        self._reg_fn('logic.ai.Spying.getAllPossibleMissions', ['logic.ai.Spying'], 'hl.types.ArrayObj')
        self._reg_fn('logic.ai.Spying.checkMissions', ['logic.ai.Spying'], 'void')
        # Add one Call1 site in checkMissions pointing to getAllPossibleMissions
        orig = self.fn('logic.ai.Spying.getAllPossibleMissions')
        caller = self.fn('logic.ai.Spying.checkMissions')
        caller.ops.append(types.SimpleNamespace(op='Call1', df={'fun': _Val(orig.findex.value)}))
        self._reg_fn('haxe.ds.$StringMap.__constructor__', ['haxe.ds.StringMap'], 'void')
        self._reg_fn('haxe.ds.$ObjectMap.__constructor__', ['haxe.ds.ObjectMap'], 'void')
        self._reg_fn('logic.faction.MissionManager.getStartedMissions',
                     ['logic.faction.MissionManager', 'dyn'], 'hl.types.ArrayObj')
        self._reg_fn('logic.faction.MissionManager.getCompleteMissions',
                     ['logic.faction.MissionManager', 'dyn'], 'hl.types.ArrayObj')

    def t(self, name):
        if name not in self._types:
            tid = len(self._types) + 1
            self._types[name] = tid
            self.code.types[tid] = _TypeDef()
        return self._types[name]

    def _reg_fn(self, name, arg_names, ret_name):
        fid = self._next_fid
        self._next_fid += 1
        tid = len(self.code.types) + 1000
        self.code.types[tid] = _TypeDef(_FnDef([self.t(a) for a in arg_names], self.t(ret_name)))
        rec = _FnRec(name, fid, tid)
        self._funcs[name] = rec
        self._by_fid[fid] = name
        return rec

    def fn(self, name):
        if name not in self._funcs:
            return self._reg_fn(name, [], 'dyn')
        return self._funcs[name]

    def global_of(self, name):
        if name not in self._globals:
            self._globals[name] = f'G:{name}'
        return self._globals[name]

    def s(self, text):
        return self.code.add_string(text).value


class MiniFB:
    """Records emitted instructions and checks structural / CFG invariants on build()."""

    def __init__(self, cx, arg_types, ret_type, fun_type=None):
        self.cx = cx
        self.code = cx.code
        self.regs = list(arg_types)
        self.ret = ret_type
        self.fun_type = fun_type
        self._nargs = len(arg_types)
        self.ops = []
        self.labels = {}

    def reg(self, t):
        self.regs.append(t)
        return len(self.regs) - 1

    def op(self, _op, **kw):
        self.ops.append((_op, kw))

    def label(self, name):
        if name in self.labels:
            raise ValueError(f'duplicate label {name!r}')
        self.labels[name] = len(self.ops)
        self.ops.append(('Label', {'name': name}))

    def string(self, text):
        r = self.reg(self.cx.t('String'))
        self.op('ConstVal', dst=r, val=text)
        return r

    def dyn(self, r):
        return r

    def get(self, obj, *path):
        cur = obj
        for name in path:
            nxt = self.reg(self.cx.t('dyn'))
            self.op('DynField', dst=nxt, obj=cur, name=name)
            cur = nxt
        return cur

    def try_(self):
        exc = self.reg(self.cx.t('dyn'))
        lbl = f'_trap_{len(self.ops)}'
        self.op('Trap', exc=exc, offset=lbl)
        return exc, lbl

    def end_try(self, tok):
        exc, lbl = tok
        self.op('EndTrap', exc=exc)
        self.label(lbl)

    def build(self):
        # Validate every jump target exists and backward jumps target a Label
        for idx, (name, kw) in enumerate(self.ops):
            if 'offset' in kw:
                tgt = kw['offset']
                if tgt not in self.labels:
                    raise AssertionError(f'op {idx} ({name}) targets missing label {tgt!r}')
                if name != 'Trap' and self.labels[tgt] <= idx:
                    if self.ops[self.labels[tgt]][0] != 'Label':
                        raise AssertionError(f'backward jump {idx} ({name}) targets non-Label {tgt!r}')
        fid = self.cx._next_fid
        self.cx._next_fid += 1
        self.cx.built[fid] = self
        return fid


class MiniB:
    """Emitter helper matching inject.B."""

    def __init__(self, fb):
        self.fb = fb
        self.cx = fb.cx

    def const(self, kind, val):
        r = self.fb.reg(self.cx.t(kind))
        self.fb.op('ConstVal', dst=r, val=int(val) if kind == 'i32' else float(val))
        return r

    def loop_head(self, name):
        self.fb.label(name)

    def field(self, obj, name):
        r = self.fb.reg(self.cx.t('dyn'))
        self.fb.op('Field', dst=r, obj=obj, name=name)
        return r

    def cast(self, r, type_name):
        dst = self.fb.reg(self.cx.t(type_name))
        self.fb.op('SafeCast', dst=dst, src=r)
        return dst

    def as_a(self, r, type_name, fail_label):
        dst = self.fb.reg(self.cx.t(type_name))
        self.fb.op('AsA', dst=dst, src=r, typ=type_name, offset=fail_label)
        return dst

    def call(self, fn_name, *args):
        rec = self.cx.fn(fn_name)
        dst = self.fb.reg(self.cx.t('dyn'))
        self.fb.op('CallByName', dst=dst, name=fn_name, fid=rec.findex.value, args=list(args))
        return dst

    def to_int(self, r):
        dst = self.fb.reg(self.cx.t('i32'))
        self.fb.op('ToInt', dst=dst, src=r)
        return dst


JUMPS = {'JTrue', 'JFalse', 'JNull', 'JNotNull', 'JSLt', 'JSGte', 'JSGt', 'JSLte', 'JEq', 'JNotEq', 'JAlways', 'AsA'}


def check_cfg_contracts(fb):
    """Static CFG checks: balanced traps + definite register assignment on all paths."""
    ops = fb.ops
    n = len(ops)
    # 1. Trap balance
    depth = 0
    for name, _ in ops:
        if name == 'Trap':
            depth += 1
        elif name == 'EndTrap':
            depth -= 1
            if depth < 0:
                raise AssertionError('unmatched EndTrap')
    if depth != 0:
        raise AssertionError(f'unclosed Trap (depth={depth})')

    # 2. Definite assignment over CFG (dataflow intersection)
    def reads_writes(op):
        name, kw = op
        r, w = set(), set()
        if name in ('Label', 'EndTrap'):
            return r, w
        if name == 'Trap':
            return r, {kw['exc']}
        if name in ('ConstVal', 'Bool', 'Null', 'New', 'Int', 'Float', 'GetGlobal'):
            return r, {kw['dst']}
        if name in ('Mov', 'SafeCast', 'ToInt', 'ToSFloat', 'ToDyn'):
            return {kw['src']}, {kw['dst']}
        if name in ('Field', 'DynField'):
            return {kw['obj']}, {kw['dst']}
        if name == 'AsA':
            return {kw['src']}, {kw['dst']}
        if name == 'Incr':
            return {kw['dst']}, {kw['dst']}
        if name in ('Add', 'Sub', 'Mul', 'SDiv'):
            return {kw['a'], kw['b']}, {kw['dst']}
        if name == 'Ret':
            return {kw['ret']}, w
        if name in ('JTrue', 'JFalse'):
            return {kw['cond']}, w
        if name in ('JNull', 'JNotNull'):
            return {kw['reg']}, w
        if name in ('JSLt', 'JSGte', 'JSGt', 'JSLte', 'JEq', 'JNotEq'):
            return {kw['a'], kw['b']}, w
        if name == 'JAlways':
            return r, w
        if name == 'CallByName':
            return set(kw['args']), {kw['dst']}
        if name == 'CallN':
            return set(kw['args']), {kw['dst']}
        if name.startswith('Call'):
            for k, v in kw.items():
                if k.startswith('arg'):
                    r.add(v)
            if 'dst' in kw:
                w.add(kw['dst'])
            return r, w
        return r, w

    all_regs = set(range(len(fb.regs)))
    in_set = [None] * n
    in_set[0] = set(range(fb._nargs))
    changed = True
    while changed:
        changed = False
        for i in range(n):
            if in_set[i] is None:
                continue
            name, kw = ops[i]
            _, w = reads_writes(ops[i])
            out = in_set[i] | w
            succs = []
            if name == 'Ret':
                pass
            elif name == 'JAlways':
                succs.append(fb.labels[kw['offset']])
            elif name == 'Trap':
                succs.append(i + 1)
                # trap handler gets state at Trap entry + exc
                t_idx = fb.labels[kw['offset']]
                t_in = in_set[i] | {kw['exc']}
                if in_set[t_idx] is None:
                    in_set[t_idx] = set(t_in)
                    changed = True
                else:
                    merged = in_set[t_idx] & t_in
                    if merged != in_set[t_idx]:
                        in_set[t_idx] = merged
                        changed = True
            elif name == 'AsA':
                # failure branch jumps without writing dst; fallthrough writes dst
                t_idx = fb.labels[kw['offset']]
                if in_set[t_idx] is None:
                    in_set[t_idx] = set(in_set[i])
                    changed = True
                else:
                    merged = in_set[t_idx] & in_set[i]
                    if merged != in_set[t_idx]:
                        in_set[t_idx] = merged
                        changed = True
                if i + 1 < n:
                    succs.append(i + 1)
            elif name in JUMPS:
                succs.append(fb.labels[kw['offset']])
                if i + 1 < n:
                    succs.append(i + 1)
            else:
                if i + 1 < n:
                    succs.append(i + 1)
            for s in succs:
                if in_set[s] is None:
                    in_set[s] = set(out)
                    changed = True
                else:
                    merged = in_set[s] & out
                    if merged != in_set[s]:
                        in_set[s] = merged
                        changed = True
    unassigned = []
    for i in range(n):
        if in_set[i] is None:
            continue
        r, _ = reads_writes(ops[i])
        bad = (r & all_regs) - in_set[i]
        if bad:
            unassigned.append((i, ops[i][0], sorted(bad)))
    if unassigned:
        raise AssertionError(f'unassigned register read(s): {unassigned[:5]}')


class MiniVM:
    """Executes MiniFB bytecode against explicit engine fixtures."""

    def __init__(self, cx, *, state=None, wars=None, handlers=None, maps=None):
        self.cx = cx
        self.state = state or Obj(time=100.0, factions=Arr([]))
        self.wars = set(wars or ())
        self.handlers = dict(handlers or {})
        self.maps = dict(maps or {})  # global map name -> dict
        self.globals = {cx.global_of('$Game'): Obj(inst=Obj(state=self.state))}
        self.logs = []
        self.traps = []

    def gmap(self, name):
        return self.maps.setdefault(name, {})

    def _default_call(self, name, args):
        if name in self.handlers:
            return self.handlers[name](*args)
        if name == 'haxe.ds.$StringMap.__constructor__':
            return None
        if name == 'haxe.ds.$ObjectMap.__constructor__':
            return None
        if name == 'haxe.ds.ObjectMap.get':
            return args[0].get(args[1]) if args[0] is not None else None
        if name == 'haxe.ds.ObjectMap.set':
            args[0][args[1]] = args[2]
            return None
        if name == 'haxe.ds.ObjectMap.remove':
            return args[0].pop(args[1], None) is not None
        if name == 'haxe.ds.StringMap.exists':
            return args[1] in args[0]
        if name == 'haxe.ds.StringMap.set':
            args[0][args[1]] = args[2]
            return None
        if name == 'haxe.ds.StringMap.get':
            return args[0].get(args[1])
        if name == 'hl.types.ArrayObj.getDyn':
            return args[0][args[1]]
        if name == 'hl.types.ArrayObj.contains':
            return args[1] in args[0]
        if name == 'hl.types.ArrayObj.push':
            args[0].append(args[1])
            return len(args[0])
        if name == 'hl.types.ArrayObj.remove':
            if args[1] in args[0]:
                args[0].remove(args[1])
                return True
            return False
        if name == 'hl.types.ArrayObj.splice':
            arr, pos, ln = args
            out = Arr(arr[pos:pos + ln])
            del arr[pos:pos + ln]
            return out
        if name == 'hl.types.ArrayObj.copy':
            return Arr(list(args[0]))
        if name == 'String.__compare':
            a, b = args
            return (a > b) - (a < b)
        if name == '$StringTools.startsWith':
            return str(args[0]).startswith(str(args[1]))
        if name == 'logic.state.State.areAtWar':
            return frozenset({args[1], args[2]}) in self.wars
        if name == 'ent.Faction.get_mainBase':
            return args[0].get('base')
        if name == 'ent.Structure.get_isMainBase':
            return bool(args[0].get('mainBase', False))
        if name == 'ent.Structure.get_isActiveMainBase':
            return bool(args[0].get('mainBase', False))
        if name == 'ent.Faction.getResource':
            res = args[0].get('res', {})
            return float(res.get(args[1], 0.0))
        if name == 'ent.Faction.get_missionManager':
            return args[0].get('mm')
        if name == '$HTools.getResAmount':
            rname, cost = args
            for q in (cost or ()):
                if q.get('res') == rname:
                    return float(q.get('qty', 0.0))
            return 0.0
        if name == 'logic.faction.MissionManager.getAvailableMissions':
            return args[0].get('avail', Arr([]))
        if name == 'logic.faction.MissionManager.getStartedMissions':
            return args[0].get('started', Arr([]))
        if name == 'logic.faction.MissionManager.getCompleteMissions':
            return args[0].get('complete', Arr([]))
        if name == 'logic.faction.MissionManager.isMissionLocked':
            mm, inf, _tf = args
            return inf['id'] in mm.get('locked', set())
        if name == 'logic.faction.MissionManager.isMissionStarted':
            mm, mid, _tf = args
            return mid in mm.get('started_ids', set())
        if name == 'logic.faction.MissionManager.isMissionComplete':
            mm, mid, _tf = args
            return mid in mm.get('complete_ids', set())
        if name == 'logic.faction.MissionManager.getMissionCost':
            mm, inf, _tf = args
            return mm.get('costs', {}).get(inf['id'], inf.get('cost', []))
        raise KeyError(f'unhandled call {name!r} with {args!r}')

    def run(self, fb, init_regs=None, max_steps=20000):
        regs = [None] * len(fb.regs)
        for k, v in (init_regs or {}).items():
            regs[k] = v
        ip = 0
        traps = []
        steps = 0
        ops = fb.ops
        while ip < len(ops):
            steps += 1
            if steps > max_steps:
                raise RuntimeError(f'infinite loop at ip={ip} ({ops[ip]})')
            name, kw = ops[ip]
            try:
                if name == 'Label':
                    ip += 1
                elif name == 'Trap':
                    traps.append((kw['exc'], fb.labels[kw['offset']]))
                    ip += 1
                elif name == 'EndTrap':
                    traps.pop()
                    ip += 1
                elif name == 'ConstVal':
                    regs[kw['dst']] = kw['val']
                    ip += 1
                elif name == 'Bool':
                    regs[kw['dst']] = bool(kw['value'])
                    ip += 1
                elif name == 'Null':
                    regs[kw['dst']] = None
                    ip += 1
                elif name == 'New':
                    regs[kw['dst']] = {}
                    ip += 1
                elif name == 'Int':
                    regs[kw['dst']] = self.cx.code.i32s[kw['ptr']]
                    ip += 1
                elif name == 'GetGlobal':
                    regs[kw['dst']] = self.globals[kw['global']]
                    ip += 1
                elif name == 'Mov':
                    regs[kw['dst']] = regs[kw['src']]
                    ip += 1
                elif name == 'SafeCast':
                    regs[kw['dst']] = regs[kw['src']]
                    ip += 1
                elif name == 'ToInt':
                    regs[kw['dst']] = int(regs[kw['src']])
                    ip += 1
                elif name == 'ToSFloat':
                    regs[kw['dst']] = float(regs[kw['src']])
                    ip += 1
                elif name == 'AsA':
                    v = regs[kw['src']]
                    if v is None or (isinstance(v, dict) and v.get('_cls') not in (None, kw['typ'])):
                        ip = fb.labels[kw['offset']]
                    else:
                        regs[kw['dst']] = v
                        ip += 1
                elif name in ('Field', 'DynField'):
                    obj = regs[kw['obj']]
                    fld = kw['name']
                    if obj is None:
                        if name == 'DynField':
                            regs[kw['dst']] = None
                        else:
                            raise RuntimeError(f'null field access .{fld}')
                    elif isinstance(obj, list) and fld == 'length':
                        regs[kw['dst']] = len(obj)
                    elif hasattr(obj, 'get'):
                        regs[kw['dst']] = obj.get(fld)
                    else:
                        regs[kw['dst']] = getattr(obj, fld, None)
                    ip += 1
                elif name == 'Incr':
                    regs[kw['dst']] += 1
                    ip += 1
                elif name == 'Add':
                    regs[kw['dst']] = regs[kw['a']] + regs[kw['b']]
                    ip += 1
                elif name == 'Sub':
                    regs[kw['dst']] = regs[kw['a']] - regs[kw['b']]
                    ip += 1
                elif name == 'Mul':
                    regs[kw['dst']] = regs[kw['a']] * regs[kw['b']]
                    ip += 1
                elif name == 'SDiv':
                    regs[kw['dst']] = regs[kw['a']] / regs[kw['b']]
                    ip += 1
                elif name == 'JAlways':
                    ip = fb.labels[kw['offset']]
                elif name == 'JTrue':
                    ip = fb.labels[kw['offset']] if regs[kw['cond']] else ip + 1
                elif name == 'JFalse':
                    ip = fb.labels[kw['offset']] if not regs[kw['cond']] else ip + 1
                elif name == 'JNull':
                    ip = fb.labels[kw['offset']] if regs[kw['reg']] is None else ip + 1
                elif name == 'JNotNull':
                    ip = fb.labels[kw['offset']] if regs[kw['reg']] is not None else ip + 1
                elif name == 'JEq':
                    ip = fb.labels[kw['offset']] if regs[kw['a']] == regs[kw['b']] else ip + 1
                elif name == 'JNotEq':
                    ip = fb.labels[kw['offset']] if regs[kw['a']] != regs[kw['b']] else ip + 1
                elif name == 'JSLt':
                    ip = fb.labels[kw['offset']] if regs[kw['a']] < regs[kw['b']] else ip + 1
                elif name == 'JSLte':
                    ip = fb.labels[kw['offset']] if regs[kw['a']] <= regs[kw['b']] else ip + 1
                elif name == 'JSGt':
                    ip = fb.labels[kw['offset']] if regs[kw['a']] > regs[kw['b']] else ip + 1
                elif name == 'JSGte':
                    ip = fb.labels[kw['offset']] if regs[kw['a']] >= regs[kw['b']] else ip + 1
                elif name == 'CallByName':
                    cargs = [regs[a] for a in kw['args']]
                    regs[kw['dst']] = self._default_call(kw['name'], cargs)
                    ip += 1
                elif name.startswith('Call'):
                    fid = kw['fun']
                    cargs = [regs[kw[f'arg{k}']] for k in range(10) if f'arg{k}' in kw]
                    if 'args' in kw:
                        cargs = [regs[a] for a in kw['args']]
                    if fid in self.handlers:
                        res = self.handlers[fid](*cargs)
                    elif fid in self.cx.built:
                        sub = self.cx.built[fid]
                        res, _ = self.run(sub, {i: v for i, v in enumerate(cargs)})
                    elif fid in self.cx._by_fid:
                        res = self._default_call(self.cx._by_fid[fid], cargs)
                    else:
                        raise KeyError(f'unknown fid {fid}')
                    if 'dst' in kw:
                        regs[kw['dst']] = res
                    ip += 1
                elif name == 'Ret':
                    return regs[kw['ret']], regs
                else:
                    raise NotImplementedError(f'op {name!r}')
            except Exception as exc:
                if not traps:
                    raise
                self.traps.append((ip, name, exc))
                exc_reg, target = traps.pop()
                regs[exc_reg] = exc
                ip = target
        return None, regs


def _fake_global_map(fb, b, cx, name):
    r = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('CallByName', dst=r, name='__gmap__', fid=-1, args=[fb.string(name)])
    return r


def _fake_pair_map(fb, b, cx, name, fac):
    r = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('CallByName', dst=r, name='__pmap__', fid=-2, args=[fb.string(name), fac])
    return r


def _fake_state(fb, b, cx):
    r = fb.reg(cx.t('logic.state.State'))
    fb.op('CallByName', dst=r, name='__state__', fid=-3, args=[])
    return r


def _fake_log_ev(fb, b, cx, helpers, ev, fields):
    return None


def _fake_throttle(fb, b, cx, key, fac, period, skip):
    fb.op('JAlways', offset=skip)


def _patch_emitters():
    """Context manager patching FB/B/_global_map/_state across our modules under test."""
    from rules import armyclaims, racewar
    from rules.opsbrain import asnrace, designate, loadouts, slots
    stack = [
        mock.patch.object(buying, 'FB', MiniFB),
        mock.patch.object(buying, 'B', MiniB),
        mock.patch.object(buying, '_global_map', _fake_global_map),
        mock.patch.object(buying, '_state', _fake_state),
        mock.patch.object(buying, '_log_ev', _fake_log_ev),
        mock.patch.object(buying, '_throttle', _fake_throttle),
        mock.patch.object(buying, '_new_array', lambda fb, b, cx: b.call('__new_arr__')),
        mock.patch.object(buying, 'gate_site', lambda cx, site, w, new_ids, *a: None),
        mock.patch.object(buying, '_wants_for', lambda fb, b, cx, fac, st, emit: (
            emit('MCeaseFire', 0), emit('MGearSabotage', 0), emit('MSupplyDrop', 0))),
        mock.patch.object(buying, '_ops_mission', lambda fb, b, mid, yes: fb.op('JAlways', offset=yes)),
        mock.patch.object(buying, '_assassination', lambda fb, b, fac, none: fb.op('JAlways', offset=none)),
        mock.patch.object(cgwar, 'FB', MiniFB),
        mock.patch.object(cgwar, 'B', MiniB),
        mock.patch.object(cgwar, '_state', _fake_state),
        mock.patch.object(cgwar, '_pair_map', _fake_pair_map),
        mock.patch.object(ballotviews, '_global_map', _fake_global_map),
        mock.patch.object(bks, '_global_map', _fake_global_map),
        mock.patch.object(bks, '_state', _fake_state),
        mock.patch.object(bks, 'own_base_siege', lambda fb, b, cx, fac, yes: None),
        mock.patch.object(armyclaims, '_global_map', _fake_global_map),
        mock.patch.object(designate, '_global_map', _fake_global_map),
        mock.patch.object(racewar, '_global_map', _fake_global_map),
        mock.patch.object(asnrace, '_global_map', _fake_global_map),
        mock.patch.object(loadouts, '_global_map', _fake_global_map),
        mock.patch.object(slots, '_global_map', _fake_global_map),
    ]
    return stack


class _EmitterTestCase(unittest.TestCase):
    def setUp(self):
        self._patches = _patch_emitters()
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()

    def _base_handlers(self, vm):
        pair_maps = {}

        def gmap(name):
            return vm.gmap(name)

        def pmap(name, fac):
            return pair_maps.setdefault((name, fac), {})

        vm.pair_maps = pair_maps
        return {
            '__gmap__': gmap,
            '__pmap__': pmap,
            '__state__': lambda: vm.state,
            '__new_arr__': lambda: Arr([]),
        }


class KitReserveBeforeDueTests(_EmitterTestCase):
    """Contracts for opsbrain/buying.py kit reserve (`kr_q` -> `KIT_KEEP`/`KIT_NEED`)."""

    def _build_and_run(self, *, kind='Atreides', intel=200.0, solari=1500.0, phase=1, kit_want_t=None,
                       plan_level=2, locked=(), started=(), complete=(), at_war=True,
                       vanilla_cands=('MGearSabotage', 'MCeaseFire', 'MSupplyDrop', 'MDefenseSabotage')):
        cx = MiniCx()
        helpers = {}
        new_ids = set()
        buying.build_ops_buy(cx, helpers, new_ids)
        self.assertEqual(len(new_ids), 1)
        fid = next(iter(new_ids))
        fb = cx.built[fid]
        check_cfg_contracts(fb)

        cf_intel = float(buying.CF_INTEL)
        costs = {
            'MDefenseSabotage': [{'res': 'Intel', 'qty': 500.0}, {'res': 'Solari', 'qty': 500.0}],
            'MCeaseFire': [{'res': 'Intel', 'qty': cf_intel}, {'res': 'Solari', 'qty': 500.0}],
            'MGearSabotage': [{'res': 'Intel', 'qty': 100.0}, {'res': 'Solari', 'qty': 200.0}],
            'MSupplyDrop': [{'res': 'Intel', 'qty': 100.0}, {'res': 'Solari', 'qty': 100.0}],
        }
        fac = Obj(kind=kind, res={buying.RES_INTEL: intel, buying.RES_SOLARI: solari}, base=Obj(mainBase=True))
        ldr_base = Obj(mainBase=True)
        ldr = Obj(kind='Fremen', base=ldr_base, mainBases=Arr([ldr_base]))
        avail = Arr([Obj(inf=Obj(id=mid, cost=costs[mid]), targetFaction=None) for mid in costs])
        mm = Obj(avail=avail, locked=set(locked), started_ids=set(started), complete_ids=set(complete), costs=costs)
        fac['mm'] = mm
        state = Obj(time=1000.0, factions=Arr([fac, ldr]))
        wars = {frozenset({fac, ldr})} if at_war else set()
        vm = MiniVM(cx, state=state, wars=wars)
        vm.handlers.update(self._base_handlers(vm))
        orig_fid = cx.fn('logic.ai.Spying.getAllPossibleMissions').findex.value
        vm.handlers[orig_fid] = lambda sp: Arr([
            Obj(inf=Obj(id=mid, cost=costs[mid]), targetFaction=None) for mid in vanilla_cands
        ])
        vm.gmap(bks.V_TGT)[fac] = ldr
        vm.gmap(bks.PLAN_LEVEL)[fac] = plan_level
        vm.gmap(bks.PHASE)[ldr_base] = phase
        if kit_want_t is not None:
            vm.gmap(bks.KIT_WANT)[ldr_base] = kit_want_t
        vm.gmap(bks.LAND_L2)[fac] = 1000.0
        vm.gmap(bks.KIT_ETA)[fac] = 100.0
        # Pre-seed stale entries to verify cleanup on non-reserving paths
        vm.gmap(bks.KIT_KEEP)[fac] = 999.0
        vm.gmap(bks.KIT_NEED)[fac] = 999.0

        spying = Obj(f=fac)
        res, _ = vm.run(fb, {0: spying})
        self.assertEqual(vm.traps, [])
        res_ids = [el['inf']['id'] for el in res]
        return res_ids, vm.gmap(bks.KIT_KEEP).get(fac), vm.gmap(bks.KIT_NEED).get(fac)

    def test_preparer_banks_intel_during_muster_before_due_without_offering_kit(self):
        # Phase 1 muster, no KIT_WANT -> prep=True, due=False.
        # Contract: MDefenseSabotage stays withheld, yet KIT_KEEP / KIT_NEED are published and non-exempt Intel ops drop.
        res_ids, keep, need = self._build_and_run(kind='Harkonnen', intel=200.0, phase=1, kit_want_t=None)
        self.assertNotIn('MDefenseSabotage', res_ids)
        self.assertEqual(keep, 500.0)
        self.assertEqual(need, 300.0)
        self.assertNotIn('MGearSabotage', res_ids)
        self.assertIn('MSupplyDrop', res_ids)

    def test_cease_fire_is_spared_before_due_and_held_back_once_due(self):
        # Atreides at 550 Intel (covers one 500-Intel op, not both):
        # - before due: Cease Fire is spared from the kit reserve and remains offered; MDefenseSabotage stays withheld.
        # - once due (KIT_WANT fresh): MDefenseSabotage is offered and Cease Fire is held back by the kit reserve.
        res_pre, keep_pre, need_pre = self._build_and_run(kind='Atreides', intel=550.0, phase=1, kit_want_t=None)
        self.assertNotIn('MDefenseSabotage', res_pre)
        self.assertIn('MCeaseFire', res_pre)
        self.assertEqual(keep_pre, 500.0)
        self.assertIsNone(need_pre)

        res_due, keep_due, need_due = self._build_and_run(kind='Atreides', intel=550.0, phase=1, kit_want_t=995.0)
        self.assertIn('MDefenseSabotage', res_due)
        self.assertNotIn('MCeaseFire', res_due)
        self.assertEqual(keep_due, 500.0)
        self.assertIsNone(need_due)

    def test_reserve_cleared_when_kit_locked_started_held_or_not_preparer(self):
        for label, kw in (
            ('locked', {'locked': ('MDefenseSabotage',)}),
            ('started', {'started': ('MDefenseSabotage',)}),
            ('held', {'complete': ('MDefenseSabotage',)}),
            ('not_war', {'at_war': False}),
            ('level_1', {'plan_level': 1}),
        ):
            with self.subTest(label):
                _, keep, need = self._build_and_run(kind='Harkonnen', intel=200.0, phase=1, **kw)
                self.assertIsNone(keep)
                self.assertIsNone(need)


class CgWarContractsTests(_EmitterTestCase):
    """Contracts & invariants for rules/cgwar.py `aimod_cgwar(fac, x)`."""

    def _run_cgwar(self, *, war=True, stance=0, fac_kind='Smugglers', pbs=None, psh=None,
                   mine=100.0, theirs=100.0, fac_heg=1000.0, them_heg=1000.0, leader=None,
                   dmz=0, dmzn=0, dmzc=0, dmze=0, dead=False):
        cx = MiniCx()
        helpers = {}
        new_ids = set()
        stance_fid, fpow_fid = 5001, 5002
        fid = cgwar.build_cg_war(cx, helpers, stance_fid, fpow_fid, new_ids)
        fb = cx.built[fid]
        check_cfg_contracts(fb)

        us = Obj(kind=fac_kind, base=Obj(mainBase=True), res={7: fac_heg})
        them = Obj(kind='Atreides', base=None if dead else Obj(mainBase=True), res={7: them_heg})
        state = Obj(time=1000.0, factions=Arr([us, them]))
        wars = {frozenset({us, them})} if war else set()
        vm = MiniVM(cx, state=state, wars=wars)
        vm.handlers.update(self._base_handlers(vm))
        vm.handlers[stance_fid] = lambda f, e: stance
        vm.handlers[fpow_fid] = lambda f, v: mine if f is us else theirs
        if leader == 'us':
            vm.gmap('bkl')[state] = us
        elif leader == 'them':
            vm.gmap('bkl')[state] = them
        if pbs is not None:
            if isinstance(pbs.get('siege'), dict) and pbs['siege'].get('besiegingFaction') == '__THEM__':
                pbs['siege']['besiegingFaction'] = them
            vm.pair_maps[('pbs', us)] = {them: pbs}
        if psh is not None:
            vm.pair_maps[('psh', us)] = {them: psh}
        if dmz:
            vm.pair_maps[('dmz', us)] = {them: dmz}
        if dmzn:
            vm.pair_maps[('dmzn', us)] = {them: dmzn}
        if dmzc:
            vm.pair_maps[('dmzc', us)] = {them: dmzc}
        if dmze:
            vm.pair_maps[('dmze', us)] = {them: dmze}

        val, _ = vm.run(fb, {0: us, 1: them})
        self.assertEqual(vm.traps, [])
        self.assertIn(val, (-1, 0, 1))
        return val

    def test_no_war_and_dead_are_zero(self):
        self.assertEqual(self._run_cgwar(war=False), 0)
        self.assertEqual(self._run_cgwar(dead=True), 0)

    def test_no_peace_credit_for_leader_racer_dmz_partner_or_unseen_wars(self):
        # Invariant: none of these wars may return -1 (positive peace credit) when our main base is not besieged.
        cases = (
            ('st_leader_even_with_village_siege',
             {'stance': 1, 'mine': 10.0, 'theirs': 500.0, 'pbs': Obj(mainBase=False)}),
            ('trailer_vs_racer_even_with_village_siege',
             {'them_heg': 20000.0, 'mine': 10.0, 'theirs': 500.0, 'pbs': Obj(mainBase=False)}),
            ('racer_vs_racer_not_main_base',
             {'fac_heg': 20000.0, 'them_heg': 21000.0, 'mine': 10.0, 'theirs': 500.0}),
            ('dmz_fremen_redeclare',
             {'fac_kind': 'Fremen', 'mine': 85.0, 'theirs': 100.0, 'dmzn': 3}),
            ('dmz_enclave_weaker',
             {'mine': 50.0, 'theirs': 200.0, 'dmze': 1}),
            ('dmz_active_border',
             {'mine': 50.0, 'theirs': 200.0, 'dmz': 2}),
            ('coalition_partner_unbesieged',
             {'stance': 2, 'mine': 50.0, 'theirs': 200.0}),
            ('unseen_zero_vs_zero',
             {'mine': 0.0, 'theirs': 0.0}),
        )
        for name, kw in cases:
            with self.subTest(name):
                self.assertGreaterEqual(self._run_cgwar(**kw), 0)

    def test_main_base_siege_and_direct_village_siege_monotonicity(self):
        # Besieged main base never scores higher to keep than non-besieged.
        v_safe = self._run_cgwar(stance=1, mine=200.0, theirs=100.0)
        v_mb = self._run_cgwar(stance=1, mine=200.0, theirs=100.0, pbs=Obj(mainBase=True))
        self.assertLessEqual(v_mb, v_safe)
        self.assertEqual(v_mb, -1)

        # Third-party village siege never falsely lowers `x`'s war value compared to `x` itself besieging the village.
        other = Obj(kind='Harkonnen')
        v_third = self._run_cgwar(mine=100.0, theirs=100.0, pbs=Obj(mainBase=False, siege=Obj(besiegingFaction=other)))
        v_direct = self._run_cgwar(mine=100.0, theirs=100.0, pbs=Obj(mainBase=False, siege=Obj(besiegingFaction='__THEM__')))
        self.assertGreaterEqual(v_third, 0)
        self.assertLess(v_direct, v_third)


class CgScoreContractsTests(_EmitterTestCase):
    """Contracts & monotonicity invariants for rules/ballotviews.py `_cg_score`."""

    def _eval_scores(self, *, voter, tgt, candidates, wars, cgwar_fn, plan_level=2, phase=2,
                     tgt_base=None, waves=None, go_pws=None, musters=None, hegs=None, leader=None):
        cx = MiniCx()
        cgwar_fid = 6001
        helpers = {'cgwar': cgwar_fid}
        # Build a tiny wrapper function around `_cg_score`
        fb = MiniFB(cx, [cx.t('logic.state.State'), cx.t('hl.types.ArrayObj'), cx.t('i32'),
                         cx.t('ent.Faction'), cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('i32'))
        b = MiniB(fb)
        sc = fb.reg(cx.t('i32'))
        ballotviews._cg_score(fb, b, cx, helpers, 0, 1, 2, 3, 4, 5, sc)
        fb.op('Ret', ret=sc)
        fb.build()
        check_cfg_contracts(fb)

        hegs = hegs or {}
        for f in candidates:
            f.setdefault('res', {})[7] = hegs.get(f, 1000.0)
        state = Obj(time=5400.0, factions=Arr(candidates))
        vm = MiniVM(cx, state=state, wars=wars)
        vm.handlers.update(self._base_handlers(vm))
        vm.handlers[cgwar_fid] = cgwar_fn
        if leader is not None:
            vm.gmap('bkl')[state] = leader
        if plan_level:
            vm.gmap(bks.PLAN_LEVEL)[voter] = plan_level
        if tgt_base is not None:
            vm.gmap(bks.CAMP_BASE)[voter] = tgt_base
            if phase is not None:
                vm.gmap(bks.PHASE)[tgt_base] = phase
            for f, w in (waves or {}).items():
                vm.gmap(bks.CAMP_BASE)[f] = tgt_base
                vm.gmap(bks.KS_WAVE)[f] = float(w)
                vm.gmap(bks.KS_WAVE_T)[f] = 5395.0
            for f, pw in (go_pws or {}).items():
                vm.gmap(bks.CAMP_BASE)[f] = tgt_base
                vm.gmap(bks.GO_PW)[f] = float(pw)
                vm.gmap(bks.GO_PW_T)[f] = 5395.0
            for f, mp in (musters or {}).items():
                vm.gmap(bks.M_POST_B)[f] = tgt_base
                vm.gmap(bks.M_POST)[f] = float(mp)
                vm.gmap(bks.M_POST_T)[f] = 5395.0

        out = {}
        for te in candidates:
            val, _ = vm.run(fb, {0: state, 1: Arr(candidates), 2: len(candidates), 3: voter, 4: tgt, 5: te})
            self.assertEqual(vm.traps, [])
            out[te['kind']] = val
        return out

    def test_active_phase2_assault_is_penalized_below_inactive_partner_even_with_side_war(self):
        # 194701 C9 invariant: Atreides assaulting Fremen's Tabr must score strictly worse than non-assaulting
        # Harkonnen from Smugglers' view, even if Smugglers has an unwanted side war with Atreides.
        tabr = Obj(mainBase=True)
        fremen = Obj(kind='Fremen', base=tabr, mainBases=Arr([tabr]))
        atreides = Obj(kind='Atreides', base=Obj(mainBase=True))
        harkonnen = Obj(kind='Harkonnen', base=Obj(mainBase=True))
        smugglers = Obj(kind='Smugglers', base=Obj(mainBase=True))
        facs = [fremen, atreides, harkonnen, smugglers]
        wars = {
            frozenset({atreides, fremen}),
            frozenset({harkonnen, fremen}),
            frozenset({smugglers, fremen}),
            frozenset({smugglers, atreides}),
        }

        def cgwar_fn(f, o):
            if o is fremen:
                return 1
            if o is atreides:
                return -1  # even if Smugglers wanted its side war with Atreides ended
            return 0

        sc_idle = self._eval_scores(voter=smugglers, tgt=fremen, candidates=facs, wars=wars, cgwar_fn=cgwar_fn,
                                    phase=2, tgt_base=tabr)
        sc_assault = self._eval_scores(voter=smugglers, tgt=fremen, candidates=facs, wars=wars, cgwar_fn=cgwar_fn,
                                       phase=2, tgt_base=tabr, waves={atreides: 7.0})
        # Monotonicity: adding Atreides' active wave strictly lowers Atreides' score
        self.assertLess(sc_assault['Atreides'], sc_idle['Atreides'])
        # Non-sabotage: assaulting Atreides scores strictly worse than non-assaulting Harkonnen, and Smugglers never
        # beats Harkonnen by ending its own target war.
        self.assertLess(sc_assault['Atreides'], sc_assault['Harkonnen'])
        self.assertLess(sc_assault['Smugglers'], sc_assault['Harkonnen'])
        self.assertLess(sc_assault['Fremen'], sc_assault['Atreides'])

    def test_all_assaulters_symmetric_so_voter_does_not_self_vote(self):
        # When all three coalition members are actively assaulting Tabr, the voter's own candidacy must not outscore
        # the other active assaulters.
        tabr = Obj(mainBase=True)
        fremen = Obj(kind='Fremen', base=tabr, mainBases=Arr([tabr]))
        atreides = Obj(kind='Atreides', base=Obj(mainBase=True))
        harkonnen = Obj(kind='Harkonnen', base=Obj(mainBase=True))
        smugglers = Obj(kind='Smugglers', base=Obj(mainBase=True))
        facs = [fremen, atreides, harkonnen, smugglers]
        wars = {frozenset({atreides, fremen}), frozenset({harkonnen, fremen}), frozenset({smugglers, fremen})}
        scores = self._eval_scores(voter=smugglers, tgt=fremen, candidates=facs, wars=wars,
                                   cgwar_fn=lambda f, o: 1 if o is fremen else 0,
                                   phase=2, tgt_base=tabr,
                                   waves={atreides: 5.0, harkonnen: 4.0, smugglers: 6.0})
        self.assertEqual(scores['Smugglers'], scores['Atreides'])
        self.assertEqual(scores['Smugglers'], scores['Harkonnen'])
        self.assertLess(scores['Fremen'], scores['Smugglers'])

    def test_ephemeral_neutral_war_contributes_zero_score_swing(self):
        # When aimod_cgwar returns 0 (neutral/ephemeral war), every candidate without a target/racer war ties at 0.
        a = Obj(kind='Atreides', base=Obj(mainBase=True))
        h = Obj(kind='Harkonnen', base=Obj(mainBase=True))
        s = Obj(kind='Smugglers', base=Obj(mainBase=True))
        facs = [a, h, s]
        scores = self._eval_scores(voter=a, tgt=None, candidates=facs, wars={frozenset({a, h})},
                                   cgwar_fn=lambda f, o: 0, plan_level=0, phase=None)
        self.assertEqual(scores, {'Atreides': 0, 'Harkonnen': 0, 'Smugglers': 0})

    def test_active_phase1_muster_is_penalized_below_inactive_partner(self):
        # Phase 1 muster monotonicity: a member actively posting fresh M_POST for `be` scores strictly worse than an
        # inactive coalition member.
        tabr = Obj(mainBase=True)
        fremen = Obj(kind='Fremen', base=tabr, mainBases=Arr([tabr]))
        atreides = Obj(kind='Atreides', base=Obj(mainBase=True))
        harkonnen = Obj(kind='Harkonnen', base=Obj(mainBase=True))
        smugglers = Obj(kind='Smugglers', base=Obj(mainBase=True))
        facs = [fremen, atreides, harkonnen, smugglers]
        wars = {frozenset({atreides, fremen}), frozenset({harkonnen, fremen}), frozenset({smugglers, fremen})}
        sc0 = self._eval_scores(voter=smugglers, tgt=fremen, candidates=facs, wars=wars,
                                cgwar_fn=lambda f, o: 1 if o is fremen else 0,
                                phase=1, tgt_base=tabr)
        sc1 = self._eval_scores(voter=smugglers, tgt=fremen, candidates=facs, wars=wars,
                                cgwar_fn=lambda f, o: 1 if o is fremen else 0,
                                phase=1, tgt_base=tabr, musters={atreides: 300.0})
        self.assertLess(sc1['Atreides'], sc0['Atreides'])
        self.assertLess(sc1['Atreides'], sc1['Harkonnen'])

    def test_public_siege_on_racer_base_penalized_even_without_own_plan(self):
        # Even a voter with tgt=None sees a public siege on a racer's main base and penalizes ending it.
        tabr_idle = Obj(mainBase=True)
        tabr_siege = Obj(mainBase=True)
        fremen = Obj(kind='Fremen', base=tabr_idle)
        atreides = Obj(kind='Atreides', base=Obj(mainBase=True))
        smugglers = Obj(kind='Smugglers', base=Obj(mainBase=True))
        tabr_siege['siege'] = Obj(besiegingFaction=atreides)
        facs = [fremen, atreides, smugglers]
        wars = {frozenset({atreides, fremen})}
        sc0 = self._eval_scores(voter=smugglers, tgt=None, candidates=facs, wars=wars,
                                cgwar_fn=lambda f, o: 0, plan_level=0, phase=None, hegs={fremen: 22000.0})
        fremen['base'] = tabr_siege
        sc1 = self._eval_scores(voter=smugglers, tgt=None, candidates=facs, wars=wars,
                                cgwar_fn=lambda f, o: 0, plan_level=0, phase=None, hegs={fremen: 22000.0})
        self.assertLess(sc1['Atreides'], sc0['Atreides'])


if __name__ == '__main__':
    unittest.main()
