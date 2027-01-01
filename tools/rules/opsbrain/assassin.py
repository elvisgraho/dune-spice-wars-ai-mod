"""Assassination outcome rows (offense and defense) and the Cell Search candidate filter.

The engine owns mission execution, progress and cancellation when cells are lost.
The racer rule steers target selection. These wrappers also handle recruitment,
dispatch, cell defense and investigation recovery, alongside the outcome rows.

Rows (sparse: on change, never a heartbeat):
  `opatg` f, to, was, lv, ag, cia, race, eta, need: the assassination target of a faction changed (to / was null = none). lv = the
         attacker's Faction infiltration level on `to` (3 needed), ag = its agents, cia = the target's counter-intel
         agents (ground truth read from the engine; the attacker's own view of it is not logged). race 1 = the target was taken by
         the racer rule (asnrace.py: eta = the racer's days to its Hegemony finish, need = the days an assassination needs).
  `opatk` f, ev, to, pc, det, ic, dc, uin, uso, intel, sol: the attacker's assassination changed. ev `start`
         (`startAssassination`), `det` (first detected), `prog` (progress crossed a fifth of the cap), `cancel`
         (`doCancelAssassination`, whoever called it: ic 0 = vanilla's cells-lost cancel, ic > 0 = a treaty effect, the
         owner's defeat or a player), `done` (`assassinationDone`: the target is eliminated). pc = progress x100 of
         the cap (over 100 = done), det = detected by the target, ic = the cells the engine counts for it, dc = the
         detection threshold x100 (`getTargetDetectionChances`: detection comes once pc/100 passes it), uin / uso =
         the running upkeep per resource (Intel / Solari: `getAssassinationResUpkeep`), in / sol = the attacker's stock
         now. With the stock and the upkeep the funding runway is readable.
  `opinv` f, v, nc, by: an Investigate order finished on village v: nc cells destroyed (0 = the engine's
         "InvestigationFailed"), by = the owner of the first one.
  `opinvr` f, v, n, oid, ph, why: an Investigate(v) order was cancelled so vanilla checkInvestigateVillages re-dispatches
         it cleanly: why `stuck` (Action with no live unit running InvestigateVillage for >= INV_STUCK_T s, or 0 units),
         `far` (phase 2..4 unit > INV_FAR_R from v while a closer eligible army stands within INV_NEAR_R of v), or
         `starve` (phase 2..4 unit > INV_STARVE_R from v with supply share < INV_STARVE_SUP).
  `opcsf` f, n, drop: the Cell Search candidate filter dropped `drop` of `n` villages (below).

Cell Search candidate filter (the defect of match 20261217-103134: Harkonnen searched village 864 twice, 20 s apart):
vanilla scores a search target by the number of neighbouring villages only (`HScoring.cellSearch`, Constant
AI_Spying_CellSearch_Surrounding_Score) and excludes just the villages carrying `RecentPurge`. A search that finds a
cell leaves the village in `InfiltrationState.CellFound` (and `canBeInvestigated`), not purged, so the next search may
pick it again: the engine writes the same state, the 200 Solari and the slot are spent for no new evidence. The
village is only cleared by an Investigate order (`completeInvestigation`: cells destroyed, `RecentPurge`). The wrapper
removes the located villages from the candidate list before vanilla scores it; when every candidate is located it
passes vanilla's list through (an empty list would hand `pickMapWeight` nothing). A faction on vanilla AI
(`VANILLA_FACTIONS`) keeps vanilla's list (vgate)."""
from rules.common import (
    ACTION, B, CANCEL, FB, P_CONTEST, RES_INTEL, RES_SOLARI, _army_loop, _global_map, _has_trait,
    _log_ev, _my_armies, _new_array, _order_of, _ratio, _slot_test, _state, _throttle, _uid, game_rows,
)
from rules import bkstate as bks
from rules.armyclaims import _claimed, assassination_detected, release_campaign_claim
from rules.commands import SHUTTLE_GUARD_D, _order_change
from rules.vgate import gate_site
from rules.opsbrain.asnbudget import recruit_intel, setup, target_budget
from rules.opsbrain.asnrace import _get_cell_count_fn, emit_race
from rules.opsbrain.celldef import build_celldef

ASN_BANDS = 5        # `opatk` prog rows: one per fifth of the cap (progress / Const.valueCache[492])
ASN_FACTOR_SEND = 0.75   # factor floor to dispatch an Assassin (up from vanilla's 0.50 on Hard/Insane)
CSF_LOG = 30         # s: `opcsf` period per faction
INV_STUCK_T = 5      # s: grace window before cancelling an Investigate(v) order in Action with no unit doing InvestigateVillage
INV_PREP = 2         # AIOrder.phase: Preparation (2..4 = Preparation / Regroup / Engage)
INV_FAR_R = 350      # u: Investigate(v) in phase 2..4 whose unit is farther than this swaps when a closer army is near v
INV_NEAR_R = 250     # u: closer eligible army within this of v triggers the far-marcher rescue
INV_SWAP_MARGIN = 150  # u: replacement army must be at least this much closer than the far Investigate marcher
INV_NEAR_LIFE = 0.40 # minimum lifeRatio for the closer replacement army
INV_STARVE_SUP = 0.25  # supply share below which a marcher farther than INV_STARVE_R is cancelled
INV_STARVE_R = 150   # u: distance floor for the starving-marcher rescue
INV_MAX_SLOTS = 3    # simultaneous Investigate orders when 1 enemy assassination is detected
INV_MAX_SLOTS_MULTI = 4  # ... when >= 2 enemy assassinations are detected simultaneously


def _wrap(cx, name):
    """(orig function, its argument types, FB, B) of a wrapper with the original's signature."""
    orig = cx.fn(name)
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    return orig, args, fb, B(fb)


def _patch(cx, orig, w, new_ids, name):
    """Point every call of `orig` outside our own functions at `w`."""
    n = 0
    for f in cx.code.functions:
        if f.findex.value in new_ids:
            continue
        for op in f.ops:
            if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == orig.findex.value:
                op.df['fun'].value = w
                n += 1
    if not n:
        raise ValueError(f'{name}: no call of {name} found')
    return n


def _enum_index(cx, enum, ctor):
    """Constructor index of enum `enum` (by name: the index differs between builds)."""
    for t in cx.code.types:
        try:
            d = t.definition
            if d.name.resolve(cx.code) != enum or not getattr(d, 'constructs', None):
                continue
            return [c.name.resolve(cx.code) for c in d.constructs].index(ctor)
        except (AttributeError, ValueError, IndexError):
            continue
    raise ValueError(f'enum {enum}.{ctor} not found')


class _Snap:
    """The registers `_snap` fills."""
    __slots__ = ('tgt', 'pc', 'det', 'ic', 'dc', 'uin', 'uso')


def _snap_new(fb, b, cx):
    """The snapshot registers with their empty values (set on every path before any read)."""
    s = _Snap()
    s.tgt = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=s.tgt)
    s.pc, s.dc, s.uin, s.uso = (fb.reg(cx.t('f64')) for _ in range(4))
    for r in (s.pc, s.dc, s.uin, s.uso):
        fb.op('Mov', dst=r, src=b.const('f64', 0))
    s.det = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=s.det, value=False)
    s.ic = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=s.ic, src=b.const('i32', 0))
    return s


def _snap_fill(fb, b, cx, spm, s):
    """Read the assassination `spm` (a SpyManager register) runs now into `s`; `s` keeps its empty values when it runs
    none. pc is the progress as a fraction of the cap."""
    none = _uid('asnn')
    t = b.call('logic.faction.SpyManager.getAssassinationTarget', spm)  # null while no assassination runs
    fb.op('JNull', reg=t, offset=none)
    fb.op('Mov', dst=s.tgt, src=t)
    fb.op('Mov', dst=s.pc, src=b.call('logic.faction.SpyManager.getAssassinationPercent', spm, t))
    fb.op('Mov', dst=s.det, src=b.call('logic.faction.SpyManager.isAssassinatingTargetDetected', spm, t))
    fb.op('Mov', dst=s.ic, src=b.call('logic.faction.SpyManager.getAssassinationInfiltrationCellCount', spm))
    fb.op('Mov', dst=s.dc, src=b.call('logic.faction.SpyManager.getTargetDetectionChances', spm))
    ru = cx.fn('logic.faction.SpyManager.getAssassinationResUpkeep')
    nul = fb.reg(cx.code.types[ru.type.value].definition.args[2].value)  # hl.Ref<Bool> ignoreReplacements: null = false
    fb.op('Null', dst=nul)
    fb.op('Mov', dst=s.uin, src=b.call('logic.faction.SpyManager.getAssassinationResUpkeep', spm, fb.string('Intel'), nul))
    fb.op('Mov', dst=s.uso, src=b.call('logic.faction.SpyManager.getAssassinationResUpkeep', spm, fb.string('Solari'), nul))
    fb.label(none)


def _emit(fb, b, cx, helpers, spm, ev, s):
    """Row `opatk` for the snapshot `s` (the attacker is the spy manager's owner)."""
    own = b.field(spm, 'owner')
    _log_ev(fb, b, cx, helpers, 'opatk', [
        ('f', fb.get(own, 'kind')), ('ev', ev), ('to', fb.get(s.tgt, 'kind')), ('pc%', s.pc), ('det', fb.dyn(s.det)),
        ('ic', fb.dyn(s.ic)), ('dc%', s.dc), ('uin', s.uin), ('uso', s.uso),
        ('intel', b.call('ent.Faction.getResource', own, b.const('i32', RES_INTEL))),
        ('sol', b.call('ent.Faction.getResource', own, b.const('i32', RES_SOLARI)))])


def _put_state(fb, b, cx, own, band, det):
    """Remember the progress band and the detection flag last logged for attacker `own` (i32 registers)."""
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'opatkb'), fb.dyn(own), fb.dyn(band))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'opatkd'), fb.dyn(own), fb.dyn(det))


def _get_state(fb, b, cx, name, own):
    """The remembered i32 of map `name` for `own`, 0 when none."""
    r = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=r, src=b.const('i32', 0))
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name), fb.dyn(own))
    skip = _uid('gst')
    fb.op('JNull', reg=v, offset=skip)
    fb.op('SafeCast', dst=r, src=v)
    fb.label(skip)
    return r


def build_asn_update(cx, helpers, new_ids):
    """`updateAssassinations` (every frame, per spy manager): after vanilla, log the first detection and each fifth of
    the cap crossed. The cheap reads (target, progress, detected) run every frame; the full snapshot only when a row
    is written. Vanilla may finish the assassination inside the call: `assassinationDone` logs that."""
    orig, args, fb, b = _wrap(cx, 'logic.faction.SpyManager.updateAssassinations')
    void = fb.reg(cx.t('void'))
    fb.op('CallN', dst=void, fun=orig.findex.value, args=list(range(len(args))))  # vanilla, outside any trap
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    tgt = b.call('logic.faction.SpyManager.getAssassinationTarget', 0)
    fb.op('JNull', reg=tgt, offset='end')
    own = b.field(0, 'owner')
    fb.op('JNull', reg=own, offset='end')
    pc = b.call('logic.faction.SpyManager.getAssassinationPercent', 0, tgt)
    det = b.call('logic.faction.SpyManager.isAssassinatingTargetDetected', 0, tgt)
    x = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=x, a=pc, b=b.const('f64', ASN_BANDS))
    band = b.to_int(x)
    cap = b.const('i32', ASN_BANDS)
    fb.op('JSLte', a=band, b=cap, offset='u_cap')
    fb.op('Mov', dst=band, src=cap)
    fb.label('u_cap')
    pb, pd = _get_state(fb, b, cx, 'opatkb', own), _get_state(fb, b, cx, 'opatkd', own)
    nd = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nd, src=pd)
    fb.op('JFalse', cond=det, offset='u_nd')
    fb.op('JSGt', a=pd, b=b.const('i32', 0), offset='u_nd')
    fb.op('Mov', dst=nd, src=b.const('i32', 1))
    _put_state(fb, b, cx, own, pb, nd)
    s1 = _snap_new(fb, b, cx)
    _snap_fill(fb, b, cx, 0, s1)
    _emit(fb, b, cx, helpers, 0, 'det', s1)
    fb.label('u_nd')
    fb.op('JEq', a=band, b=pb, offset='end')
    _put_state(fb, b, cx, own, band, nd)
    s2 = _snap_new(fb, b, cx)
    _snap_fill(fb, b, cx, 0, s2)
    _emit(fb, b, cx, helpers, 0, 'prog', s2)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    return _patch(cx, orig, w, new_ids, 'assassin-update')


def build_asn_start(cx, helpers, new_ids):
    orig, args, fb, b = _wrap(cx, 'logic.faction.SpyManager.startAssassination')
    void = fb.reg(cx.t('void'))
    fb.op('CallN', dst=void, fun=orig.findex.value, args=list(range(len(args))))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    own = b.field(0, 'owner')
    fb.op('JNull', reg=own, offset='end')
    s = _snap_new(fb, b, cx)
    _snap_fill(fb, b, cx, 0, s)
    fb.op('JNull', reg=s.tgt, offset='end')
    zero = b.const('i32', 0)
    _put_state(fb, b, cx, own, zero, zero)
    _emit(fb, b, cx, helpers, 0, 'start', s)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    return _patch(cx, orig, w, new_ids, 'assassin-start')


def build_asn_end(cx, helpers, new_ids, name, ev, running_ok):
    """`doCancelAssassination` / `assassinationDone`: read the assassination before vanilla ends it, log after.
    running_ok: the call may leave an assassination running (a cancel of another target): then nothing is logged."""
    orig, args, fb, b = _wrap(cx, name)
    void = fb.reg(cx.t('void'))
    own = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=own)
    s = _snap_new(fb, b, cx)
    g1 = fb.try_()
    fb.op('JNull', reg=0, offset='pre_end')
    fb.op('Mov', dst=own, src=b.field(0, 'owner'))
    _snap_fill(fb, b, cx, 0, s)
    fb.label('pre_end')
    fb.end_try(g1)
    fb.op('CallN', dst=void, fun=orig.findex.value, args=list(range(len(args))))
    g2 = fb.try_()
    fb.op('JNull', reg=own, offset='end')
    fb.op('JNull', reg=s.tgt, offset='end')
    if running_ok:
        fb.op('JTrue', cond=b.call('logic.faction.SpyManager.isAssassinating', 0), offset='end')
    zero = b.const('i32', 0)
    _put_state(fb, b, cx, own, zero, zero)
    _emit(fb, b, cx, helpers, 0, ev, s)
    fb.label('end')
    fb.end_try(g2)
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    return _patch(cx, orig, w, new_ids, 'assassin-' + ev)


def build_asn_target(cx, helpers, new_ids):
    """`checkAssassinationTarget`: row `opatg` when `Spying.assassinationTarget` changed."""
    orig, args, fb, b = _wrap(cx, 'logic.ai.Spying.checkAssassinationTarget')
    void = fb.reg(cx.t('void'))
    prev = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=prev)
    g1 = fb.try_()
    fb.op('JNull', reg=0, offset='pre_end')
    fb.op('Mov', dst=prev, src=b.field(0, 'assassinationTarget'))
    fb.label('pre_end')
    fb.end_try(g1)
    fb.op('CallN', dst=void, fun=orig.findex.value, args=list(range(len(args))))
    # a racer to 30k that our decision names and that finishes after an assassination could (rules/opsbrain/asnrace.py): the
    # target is set here whatever the AI type; `race` 1 / `eta` / `need` ride on the `opatg` row below
    race, eta, need = fb.reg(cx.t('i32')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=race, src=b.const('i32', 0))
    fb.op('Mov', dst=eta, src=b.const('f64', 0))
    fb.op('Mov', dst=need, src=b.const('f64', 0))
    g4 = fb.try_()
    fb.op('JNull', reg=0, offset='rc_end')
    rf = b.field(0, 'f')
    fb.op('JNull', reg=rf, offset='rc_end')
    emit_race(fb, b, cx, helpers, 0, rf, race, eta, need, 'rc_end')
    fb.label('rc_end')
    fb.end_try(g4)
    g2 = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    cur = b.field(0, 'assassinationTarget')
    fb.op('JEq', a=cur, b=prev, offset='end')
    f = b.field(0, 'f')
    fb.op('JNull', reg=f, offset='end')
    lv, ag, cia = (fb.reg(cx.t('i32')) for _ in range(3))
    for r in (lv, ag, cia):
        fb.op('Mov', dst=r, src=b.const('i32', 0))
    spm = b.call('ent.Faction.get_spyManager', f)
    fb.op('JNull', reg=spm, offset='emit')
    fb.op('Mov', dst=ag, src=b.call('logic.faction.SpyManager.getCurrentAgentsNb', spm))
    fb.op('JNull', reg=cur, offset='emit')
    asg = b.call('$HSpying.getAssignmentFromInfiltration', fb.string('IFaction'), cur)
    gl = cx.fn('logic.faction.SpyManager.getCurrentLevel')
    nul = fb.reg(cx.code.types[gl.type.value].definition.args[2].value)
    fb.op('Null', dst=nul)
    fb.op('Mov', dst=lv, src=b.call('logic.faction.SpyManager.getCurrentLevel', spm, asg, nul))
    tsp = b.call('ent.Faction.get_spyManager', cur)
    fb.op('JNull', reg=tsp, offset='emit')
    fb.op('Mov', dst=cia, src=b.call('logic.faction.SpyManager.getNbCounterIntelAgents', tsp))
    fb.label('emit')
    _log_ev(fb, b, cx, helpers, 'opatg', [('f', fb.get(f, 'kind')), ('to', fb.get(cur, 'kind')),
                                          ('was', fb.get(prev, 'kind')), ('lv', fb.dyn(lv)), ('ag', fb.dyn(ag)),
                                          ('cia', fb.dyn(cia)), ('race', fb.dyn(race)), ('eta', eta), ('need', need)])
    fb.label('end')
    fb.end_try(g2)
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    return _patch(cx, orig, w, new_ids, 'assassin-target')


def build_asn_investigate(cx, helpers, new_ids):
    """`Structure.completeInvestigation(f)`: the end of an Investigate order on a village. Row `opinv` with the cells it
    destroys (read before vanilla removes them)."""
    orig, args, fb, b = _wrap(cx, 'ent.Structure.completeInvestigation')
    void = fb.reg(cx.t('void'))
    nc = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nc, src=b.const('i32', 0))
    by = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=by)
    g1 = fb.try_()
    fb.op('JNull', reg=0, offset='pre_end')
    zone = b.call('ent.Entity.get_zone', 0)
    fb.op('JNull', reg=zone, offset='pre_end')
    cells = b.call('ent.Zone.getAllStructuresKind', zone, fb.string('InfiltrationCell'))
    fb.op('JNull', reg=cells, offset='pre_end')
    fb.op('Mov', dst=nc, src=b.field(cells, 'length'))
    fb.op('JSLte', a=nc, b=b.const('i32', 0), offset='pre_end')
    c0 = b.cast(b.call('hl.types.ArrayObj.getDyn', cells, b.const('i32', 0)), 'ent.Entity')
    fb.op('JNull', reg=c0, offset='pre_end')
    fb.op('Mov', dst=by, src=b.call('ent.Entity.get_owner', c0))
    fb.label('pre_end')
    fb.end_try(g1)
    fb.op('CallN', dst=void, fun=orig.findex.value, args=list(range(len(args))))
    g2 = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    _log_ev(fb, b, cx, helpers, 'opinv', [('f', fb.get(1, 'kind')), ('v', 0), ('nc', fb.dyn(nc)),
                                          ('by', fb.get(by, 'kind'))])
    fb.label('end')
    fb.end_try(g2)
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    return _patch(cx, orig, w, new_ids, 'assassin-investigate')


def build_cell_filter(cx, helpers, new_ids):
    """`HScoring.cellSearch(villages, f)`: drop the villages the engine already marked `CellFound` for f (module doc)
    unless that would drop them all."""
    orig, args, fb, b = _wrap(cx, 'logic.ai.$HScoring.cellSearch')
    cf = _enum_index(cx, 'ent.InfiltrationState', 'CellFound')
    res = fb.reg(fb.ret)
    use = fb.reg(args[0])
    fb.op('Mov', dst=use, src=0)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    keep = b.call('hl.types.ArrayObj.copy', 0)
    i, drop = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.field(keep, 'length'))
    fb.op('Mov', dst=drop, src=b.const('i32', 0))
    b.loop_head('cs_l')
    fb.op('JSLte', a=i, b=b.const('i32', 0), offset='cs_d')
    fb.op('Sub', dst=i, a=i, b=b.const('i32', 1))
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', keep, i), 'ent.Structure')
    fb.op('JNull', reg=s, offset='cs_l')
    st = b.call('ent.Structure.getFactionInfiltrationState', s, 1)
    ei = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ei, value=st)
    fb.op('JNotEq', a=ei, b=b.const('i32', cf), offset='cs_l')
    b.call('hl.types.ArrayObj.splice', keep, i, b.const('i32', 1))
    fb.op('Incr', dst=drop)
    fb.op('JAlways', offset='cs_l')
    fb.label('cs_d')
    fb.op('JSLte', a=drop, b=b.const('i32', 0), offset='end')
    fb.op('JSLte', a=b.field(keep, 'length'), b=b.const('i32', 0), offset='end')  # all located: vanilla's list
    fb.op('Mov', dst=use, src=keep)
    _throttle(fb, b, cx, 'opcsf', 1, CSF_LOG, 'end')
    _log_ev(fb, b, cx, helpers, 'opcsf', [('f', fb.get(1, 'kind')), ('n', fb.dyn(b.field(0, 'length'))),
                                          ('drop', fb.dyn(drop))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Call2', dst=res, fun=orig.findex.value, arg0=use, arg1=1)  # vanilla, outside any trap
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    caller = cx.fn('logic.ai.Spying.tryLaunchOperation')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'cell-search-filter: expected 1 cellSearch call in tryLaunchOperation, found {len(sites)}')
    gate_site(cx, sites[0], w, new_ids, 1, ())  # rules/vgate.py: a vanilla faction keeps vanilla's list
    return 1


def build_cell_zone_fix(cx, new_ids):
    """CellSearch stale `args.zone` fix in `Spying.tryLaunchOperation`: vanilla allocates one `args` object (`zone == null`),
    loops `faction.zones` calling `canUseAbilityOn('CellSearch', args)` (where `$HAbility.initDefaultArgs` permanently writes
    `args.zone = first_village.get_zone()`), then after `cellSearch` + `pickMapWeight` writes only `args.struct = picked`
    without clearing `args.zone`. `AbilityManager.getApplyTarget` reads `args.zone` (apply.need == 0), hitting the first
    village forever. Clearing `args.zone = null` whenever `args.struct != null` lets `initDefaultArgs` derive `args.zone`
    from `args.struct.get_zone()`. Gated via `gate_site`: vanilla factions keep vanilla's call."""
    orig, args, fb, _ = _wrap(cx, 'logic.faction.AbilityManager.useAbilityOn')
    caller = cx.fn('logic.ai.Spying.tryLaunchOperation')
    cs_id = cx.fn('logic.ai.$HScoring.cellSearch').findex.value
    ua_id = orig.findex.value
    cs_hits = [i for i, op in enumerate(caller.ops) if op.op.startswith('Call') and op.df.get('fun') is not None
               and op.df['fun'].value == cs_id]
    if len(cs_hits) != 1:
        raise ValueError(f'cell-search-zone: expected 1 cellSearch call in tryLaunchOperation, found {len(cs_hits)}')
    ua_i = next((i for i in range(cs_hits[0] + 1, len(caller.ops))
                 if caller.ops[i].op.startswith('Call') and caller.ops[i].df.get('fun') is not None
                 and caller.ops[i].df['fun'].value == ua_id), None)
    if ua_i is None or ua_i - cs_hits[0] >= 80:
        raise ValueError(f'cell-search-zone: CellSearch useAbilityOn site not found after cellSearch op {cs_hits[0]}')
    vt = cx.code.types[args[2]].definition
    flds = {fld.name.resolve(cx.code): (idx, fld.type.value) for idx, fld in enumerate(vt.fields)}
    struct_i, struct_t = flds['struct']
    zone_i, zone_t = flds['zone']
    res = fb.reg(fb.ret)
    guard = fb.try_()
    fb.op('JNull', reg=2, offset='end')
    st = fb.reg(struct_t)
    fb.op('Field', dst=st, obj=2, field=struct_i)
    fb.op('JNull', reg=st, offset='end')
    zn = fb.reg(zone_t)
    fb.op('Null', dst=zn)
    fb.op('SetField', obj=2, field=zone_i, src=zn)
    fb.label('end')
    fb.end_try(guard)
    fb.op('CallN', dst=res, fun=ua_id, args=list(range(len(args))))
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    gate_site(cx, caller.ops[ua_i], w, new_ids, 0, ('owner',))  # rules/vgate.py: AbilityManager.owner -> ent.Faction
    return 1


def _build_inv_getunits(cx, helpers, new_ids):
    """Filter `Spying.checkInvestigateVillages`'s `getUnits` result: drop starving armies (`supply / maxSupply <
    INV_STARVE_SUP`), drop `wormheld` armies, drop armies claimed `>= P_CONTEST` (bypassing `bkcamp` claims under active
    detected assassination via `inv_exempt`), and prefer non-`Assassin_Trait` armies when at least one other eligible
    unit exists. Gated via `gate_site`: vanilla factions keep vanilla's call."""
    gu = cx.fn('logic.ai.AIUnits.getUnits')
    ftypes = {f.findex.value: f.type.value for f in cx.code.functions}
    caller = cx.fn('logic.ai.Spying.checkInvestigateVillages')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and ftypes.get(op.df['fun'].value) == gu.type.value]
    if len(sites) != 1:
        raise ValueError(f'investigate-recover: expected 1 getUnits call in checkInvestigateVillages, found {len(sites)}')
    inner = sites[0].df['fun'].value
    ft = cx.code.types[gu.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=gu.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Call2', dst=res, fun=inner, arg0=0, arg1=1)  # vanilla first, outside any trap
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    zero_f, floor = b.const('f64', 0), _ratio(fb, b, INV_STARVE_SUP)
    now = b.field(_state(fb, b, cx), 'time')
    p_skip = b.const('f64', P_CONTEST - 1)
    det_act = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=det_act, value=False)
    ctrl_g = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl_g, offset='igu_nd')
    assassination_detected(fb, b, cx, b.field(ctrl_g, 'owner'), det_act)
    fb.label('igu_nd')
    wh_fn = helpers.get('wormheld')
    whr = fb.reg(cx.t('bool')) if wh_fn is not None else None
    i = fb.reg(cx.t('i32'))
    ms, ss = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    has_reg = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=has_reg, value=False)
    fb.op('Mov', dst=i, src=b.field(res, 'length'))
    b.loop_head('igu_l')
    fb.op('JSLte', a=i, b=zi, offset='igu_p2')
    fb.op('Sub', dst=i, a=i, b=one)
    a = b.as_a(b.call('hl.types.ArrayObj.getDyn', res, i), 'ent.Army', 'igu_l')
    if wh_fn is not None:
        fb.op('Call1', dst=whr, fun=wh_fn, arg0=a)
        fb.op('JTrue', cond=whr, offset='igu_rm')
    _claimed(fb, b, cx, a, p_skip, now, 'igu_rm', 'igu_sup', inv_exempt=det_act)
    fb.label('igu_sup')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', a), offset='igu_keep')
    fb.op('Mov', dst=ms, src=b.call('ent.Army.get_maxSupply', a))
    fb.op('JSLte', a=ms, b=zero_f, offset='igu_keep')
    fb.op('SDiv', dst=ss, a=b.call('ent.Army.get_supply', a), b=ms)
    fb.op('JSLt', a=ss, b=floor, offset='igu_rm')
    fb.label('igu_keep')
    _has_trait(fb, b, cx, a, 'Assassin_Trait', 'igu_l')
    fb.op('Bool', dst=has_reg, value=True)
    fb.op('JAlways', offset='igu_l')
    fb.label('igu_rm')
    b.call('hl.types.ArrayObj.remove', res, fb.dyn(a))
    fb.op('JAlways', offset='igu_l')
    fb.label('igu_p2')
    fb.op('JFalse', cond=has_reg, offset='end')
    fb.op('Mov', dst=i, src=b.field(res, 'length'))
    b.loop_head('igu_a')
    fb.op('JSLte', a=i, b=zi, offset='end')
    fb.op('Sub', dst=i, a=i, b=one)
    a2 = b.as_a(b.call('hl.types.ArrayObj.getDyn', res, i), 'ent.Army', 'igu_a')
    _has_trait(fb, b, cx, a2, 'Assassin_Trait', 'igu_arm')
    fb.op('JAlways', offset='igu_a')
    fb.label('igu_arm')
    b.call('hl.types.ArrayObj.remove', res, fb.dyn(a2))
    fb.op('JAlways', offset='igu_a')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    gate_site(cx, sites[0], w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py: vanilla factions keep vanilla's pick
    new_ids.add(w)
    return 1


def _build_inv_dispatch(cx, helpers, new_ids):
    """Helper `(logic.ai.Spying) -> bool`: priority-ordered, multi-slot `InvestigateVillage` dispatch.
    Replaces vanilla's Medium 1-slot cap and raw zone-order scan with:
    - Simultaneous cap `INV_MAX_SLOTS` (3) for 1 detected assassination, `INV_MAX_SLOTS_MULTI` (4) for >= 2.
    - Two-pass village selection: Pass 1 dispatches `InfiltrationState.CellFound` villages first, Pass 2 fills
      remaining slots with other `canFactionInvestigateInfiltrationCell` (`CellClose`) villages.
    - Picks nearest eligible non-fighting, non-starving, non-`NoVillageInvestigation`, unclaimed (`< P_CONTEST`),
      order-priority `< 3` army (preferring non-`Assassin_Trait`, falling back to Assassin if none else).
    Returns `True` on clean completion; `False` on exception so caller falls back to vanilla."""
    inv_i = _enum_index(cx, 'logic.ai.AIOrderType', 'Investigate')
    cf_i = _enum_index(cx, 'ent.InfiltrationState', 'CellFound')
    no_inv_attr = [r['id'] for r in game_rows('attribute')].index('NoVillageInvestigation')
    ha_fn = cx.fn('ent.Object.hasAttribute')
    ha_args = [a.value for a in cx.code.types[ha_fn.type.value].definition.args]
    add = cx.fn('logic.ai.AIOrders.addOrder')
    add_args = [a_.value for a_ in cx.code.types[add.type.value].definition.args]
    fb = FB(cx, [cx.t('logic.ai.Spying')], cx.t('bool'))
    b = B(fb)
    ran_ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ran_ok, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='ok')
    fac = b.field(0, 'f')
    fb.op('JNull', reg=fac, offset='ok')
    sd_f = b.field(fac, 'stateData')
    fb.op('JNull', reg=sd_f, offset='ok')
    ad_f = b.field(sd_f, 'assassinationDetected')
    fb.op('JNull', reg=ad_f, offset='ok')
    det_arr = b.cast(b.field(ad_f, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=det_arr, offset='ok')
    det = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=det, src=b.field(det_arr, 'length'))
    zi, one = b.const('i32', 0), b.const('i32', 1)
    fb.op('JSLte', a=det, b=zi, offset='ok')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='ok')
    aio = b.field(ctrl, 'aiOrders')
    fb.op('JNull', reg=aio, offset='ok')
    ords = b.field(aio, 'orders')
    fb.op('JNull', reg=ords, offset='ok')
    # 1. Collect villages already under an active Investigate(v) order
    already = _new_array(fb, b, cx)
    oi, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    st = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=st)
    fb.op('Mov', dst=oi, src=zi)
    b.loop_head('id_ol')
    fb.op('JSGte', a=oi, b=b.field(ords, 'length'), offset='id_od')
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, oi), 'logic.ai.AIOrder', 'id_on')
    ot = b.field(o, 'type')
    fb.op('JNull', reg=ot, offset='id_on')
    fb.op('EnumIndex', dst=ix, value=ot)
    fb.op('JNotEq', a=ix, b=b.const('i32', inv_i), offset='id_on')
    fb.op('EnumField', dst=st, value=ot, construct=inv_i, field=0)
    fb.op('JNull', reg=st, offset='id_on')
    b.call('hl.types.ArrayObj.push', already, fb.dyn(st))
    fb.label('id_on')
    fb.op('Incr', dst=oi)
    fb.op('JAlways', offset='id_ol')
    fb.label('id_od')
    # 2. Compute available simultaneous Investigate slots (3 for det==1, 4 for det>=2)
    cap, slots = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cap, src=b.const('i32', INV_MAX_SLOTS))
    fb.op('JSLt', a=det, b=b.const('i32', 2), offset='id_cap')
    fb.op('Mov', dst=cap, src=b.const('i32', INV_MAX_SLOTS_MULTI))
    fb.label('id_cap')
    fb.op('Sub', dst=slots, a=cap, b=b.field(already, 'length'))
    fb.op('JSLte', a=slots, b=zi, offset='ok')
    # 3. Two-pass village selection: Pass 0 = CellFound only, Pass 1 = remaining canBeInvestigated (CellClose)
    zf = b.field(fac, 'zones')
    fb.op('JNull', reg=zf, offset='ok')
    zarr = b.cast(b.field(zf, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=zarr, offset='ok')
    targets = _new_array(fb, b, cx)
    pid, zi_i, si = (fb.reg(cx.t('i32')) for _ in range(3))
    fb.op('Mov', dst=pid, src=zi)
    b.loop_head('id_pl')
    fb.op('JSGte', a=pid, b=b.const('i32', 2), offset='id_pd')
    fb.op('JSLte', a=slots, b=zi, offset='id_pd')
    fb.op('Mov', dst=zi_i, src=zi)
    b.loop_head('id_zl')
    fb.op('JSGte', a=zi_i, b=b.field(zarr, 'length'), offset='id_pn')
    fb.op('JSLte', a=slots, b=zi, offset='id_pd')
    z = b.as_a(b.call('hl.types.ArrayObj.getDyn', zarr, zi_i), 'ent.Zone', 'id_zn')
    sf = b.field(z, 'structures')
    fb.op('JNull', reg=sf, offset='id_zn')
    sarr = b.cast(b.field(sf, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sarr, offset='id_zn')
    fb.op('Mov', dst=si, src=zi)
    b.loop_head('id_sl')
    fb.op('JSGte', a=si, b=b.field(sarr, 'length'), offset='id_zn')
    fb.op('JSLte', a=slots, b=zi, offset='id_pd')
    s = b.as_a(b.call('hl.types.ArrayObj.getDyn', sarr, si), 'ent.Structure', 'id_sn')
    fb.op('JFalse', cond=b.call('ent.Structure.canFactionInvestigateInfiltrationCell', s, fac), offset='id_sn')
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset='id_nsg')
    bs = b.field(sg, 'besiegers')
    fb.op('JNull', reg=bs, offset='id_nsg')
    bsa = b.cast(b.field(bs, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=bsa, offset='id_nsg')
    fb.op('JSGt', a=b.field(bsa, 'length'), b=zi, offset='id_sn')
    fb.label('id_nsg')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', already, fb.dyn(s)), offset='id_sn')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', targets, fb.dyn(s)), offset='id_sn')
    fb.op('JNotEq', a=pid, b=zi, offset='id_add')
    ist = b.call('ent.Structure.getFactionInfiltrationState', s, fac)
    fb.op('JNull', reg=ist, offset='id_sn')
    fb.op('EnumIndex', dst=ix, value=ist)
    fb.op('JNotEq', a=ix, b=b.const('i32', cf_i), offset='id_sn')
    fb.label('id_add')
    b.call('hl.types.ArrayObj.push', targets, fb.dyn(s))
    fb.op('Sub', dst=slots, a=slots, b=one)
    fb.label('id_sn')
    fb.op('Incr', dst=si)
    fb.op('JAlways', offset='id_sl')
    fb.label('id_zn')
    fb.op('Incr', dst=zi_i)
    fb.op('JAlways', offset='id_zl')
    fb.label('id_pn')
    fb.op('Incr', dst=pid)
    fb.op('JAlways', offset='id_pl')
    fb.label('id_pd')
    fb.op('JSLte', a=b.field(targets, 'length'), b=zi, offset='ok')
    # 4. Dispatch nearest eligible unit for each target village (non-Assassin preferred)
    mya, myl = _my_armies(fb, b, fac, 'ok')
    now = b.field(_state(fb, b, cx), 'time')
    p_skip = b.const('f64', P_CONTEST - 1)
    zero_f, inf_f = b.const('f64', 0), b.const('f64', 1e9)
    starve_sup = _ratio(fb, b, INV_STARVE_SUP)
    ha_n2, ha_n3 = fb.reg(ha_args[2]), fb.reg(ha_args[3])
    fb.op('Null', dst=ha_n2)
    fb.op('Null', dst=ha_n3)
    used = _new_array(fb, b, cx)
    wh_fn = helpers.get('wormheld')
    whr = fb.reg(cx.t('bool')) if wh_fn is not None else None
    ti, ai = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    ve, ue = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    best_r, best_a, pick = (fb.reg(cx.t('ent.Army')) for _ in range(3))
    uo = fb.reg(cx.t('logic.ai.AIOrder'))
    best_rd, best_ad, ud, ms, ss = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=ti, src=zi)
    b.loop_head('id_tl')
    fb.op('JSGte', a=ti, b=b.field(targets, 'length'), offset='ok')
    v = b.as_a(b.call('hl.types.ArrayObj.getDyn', targets, ti), 'ent.Structure', 'id_tn')
    fb.op('Mov', dst=ve, src=v)
    vz = b.call('ent.Entity.get_zone', ve)
    v_iz = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=v_iz, value=False)
    fb.op('JNull', reg=vz, offset='id_vizd')
    _has_trait(fb, b, cx, vz, 'TInterdictionZone', 'id_vizy')
    fb.op('JAlways', offset='id_vizd')
    fb.label('id_vizy')
    fb.op('Bool', dst=v_iz, value=True)
    fb.label('id_vizd')
    fb.op('Null', dst=best_r)
    fb.op('Null', dst=best_a)
    fb.op('Mov', dst=best_rd, src=inf_f)
    fb.op('Mov', dst=best_ad, src=inf_f)
    u = _army_loop(fb, b, mya, myl, ai, 'id_al', 'id_ad')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', used, fb.dyn(u)), offset='id_al')
    fb.op('JNotNull', reg=b.field(u, 'harvestComponent'), offset='id_al')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', u), offset='id_al')
    if wh_fn is not None:
        fb.op('Call1', dst=whr, fun=wh_fn, arg0=u)
        fb.op('JTrue', cond=whr, offset='id_al')
    fb.op('JTrue', cond=b.call('ent.Object.hasAttribute', u, b.const('i32', no_inv_attr), ha_n2, ha_n3),
          offset='id_al')
    fb.op('Mov', dst=ue, src=u)
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ue), offset='id_al')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', u), offset='id_usok')
    fb.op('Mov', dst=ms, src=b.call('ent.Army.get_maxSupply', u))
    fb.op('JSLte', a=ms, b=zero_f, offset='id_usok')
    fb.op('SDiv', dst=ss, a=b.call('ent.Army.get_supply', u), b=ms)
    fb.op('JSLt', a=ss, b=starve_sup, offset='id_al')
    fb.label('id_usok')
    _claimed(fb, b, cx, u, p_skip, now, 'id_al', 'id_uok', inv_exempt=True)
    fb.label('id_uok')
    _order_of(fb, b, cx, fac, ue, uo, 'id_uord')
    fb.op('JSGte', a=b.field(uo, 'priority'), b=b.const('i32', 3), offset='id_al')
    fb.label('id_uord')
    fb.op('Mov', dst=ud, src=b.call('ent.Entity.getDistTo', ue, ve))
    fb.op('JSLt', a=ud, b=b.const('f64', SHUTTLE_GUARD_D), offset='id_uizok')
    uz = b.call('ent.Entity.get_zone', ue)
    fb.op('JEq', a=uz, b=vz, offset='id_uizok')
    fb.op('JTrue', cond=v_iz, offset='id_al')
    fb.op('JNull', reg=uz, offset='id_uizok')
    _has_trait(fb, b, cx, uz, 'TInterdictionZone', 'id_al')
    fb.label('id_uizok')
    _has_trait(fb, b, cx, u, 'Assassin_Trait', 'id_uasn')
    fb.op('JSGte', a=ud, b=best_rd, offset='id_al')
    fb.op('Mov', dst=best_rd, src=ud)
    fb.op('Mov', dst=best_r, src=u)
    fb.op('JAlways', offset='id_al')
    fb.label('id_uasn')
    fb.op('JSGte', a=ud, b=best_ad, offset='id_al')
    fb.op('Mov', dst=best_ad, src=ud)
    fb.op('Mov', dst=best_a, src=u)
    fb.op('JAlways', offset='id_al')
    fb.label('id_ad')
    fb.op('Mov', dst=pick, src=best_r)
    fb.op('JNotNull', reg=pick, offset='id_go')
    fb.op('Mov', dst=pick, src=best_a)
    fb.op('JNull', reg=pick, offset='ok')  # no eligible units left at all
    fb.label('id_go')
    fb.op('Mov', dst=ue, src=pick)
    inv_ns = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=inv_ns, value=False)
    _slot_test(fb, b, cx, b.field(ue, 'posx'), b.field(ue, 'posy'), ve, inv_ns, aio)
    fb.op('JTrue', cond=inv_ns, offset='id_tn')
    b.call('hl.types.ArrayObj.push', used, fb.dyn(pick))
    release_campaign_claim(fb, b, cx, helpers, pick)
    uarr = _new_array(fb, b, cx)
    b.call('hl.types.ArrayObj.push', uarr, fb.dyn(pick))
    okind = fb.reg(cx.t('logic.ai.AIOrderType'))
    fb.op('MakeEnum', dst=okind, construct=inv_i, args=[v])
    nulls = []
    for ai_idx in range(6, len(add_args)):
        nr = fb.reg(add_args[ai_idx])
        fb.op('Null', dst=nr)
        nulls.append(nr)
    res_o = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('CallN', dst=res_o, fun=helpers.get('addOrder', add.findex.value),
          args=[aio, okind, b.const('i32', 4), uarr, ve, fb.string('InvestigateVillage')] + nulls)
    fb.label('id_tn')
    fb.op('Incr', dst=ti)
    fb.op('JAlways', offset='id_tl')
    fb.label('ok')
    fb.op('Bool', dst=ran_ok, value=True)
    fb.end_try(guard)
    fb.op('Ret', ret=ran_ok)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_cell_nodowngrade(cx, new_ids):
    """Stop neighboring `CellSearch` from downgrading an already-located `InfiltrationState.CellFound` village back to
    `InfiltrationState.CellClose` (still allowing `None` / `RecentPurge` resets). Wraps `AbilityManager.doUseAbility`'s
    `(AbilityManager, Zone, InfiltrationState) -> void` closure via `gate_site` so vanilla factions stay untouched."""
    am_t, zn_t, is_t, vd_t = (cx.t(n) for n in ('logic.faction.AbilityManager', 'ent.Zone', 'ent.InfiltrationState', 'void'))
    sis_id = cx.fn('ent.FactionData.set_infiltrationState').findex.value
    by_id = {f.findex.value: f for f in cx.code.functions}
    caller = cx.fn('logic.faction.AbilityManager.doUseAbility')
    hits = []
    for op in caller.ops:
        if op.op != 'InstanceClosure':
            continue
        fn = by_id.get(op.df['fun'].value)
        if fn is None:
            continue
        d = cx.code.types[fn.type.value].definition
        if [a.value for a in d.args] != [am_t, zn_t, is_t] or d.ret.value != vd_t:
            continue
        if any(o.op.startswith('Call') and o.df.get('fun') is not None and o.df['fun'].value == sis_id for o in fn.ops):
            hits.append((op, fn))
    if len(hits) != 1:
        raise ValueError(f'cell-no-downgrade: expected 1 CellSearch closure in doUseAbility, found {len(hits)}')
    site, orig = hits[0]
    cc_i = _enum_index(cx, 'ent.InfiltrationState', 'CellClose')
    cf_i = _enum_index(cx, 'ent.InfiltrationState', 'CellFound')
    ft = cx.code.types[orig.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    void = fb.reg(ft.ret.value)
    skip = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip, value=False)
    guard = fb.try_()
    for r_ in (0, 1, 2):
        fb.op('JNull', reg=r_, offset='end')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=2)
    fb.op('JNotEq', a=ix, b=b.const('i32', cc_i), offset='end')
    own = b.field(0, 'owner')
    fb.op('JNull', reg=own, offset='end')
    v = b.call('ent.Zone.getVillage', 1)
    fb.op('JNull', reg=v, offset='end')
    cur = b.call('ent.Structure.getFactionInfiltrationState', v, own)
    fb.op('JNull', reg=cur, offset='end')
    fb.op('EnumIndex', dst=ix, value=cur)
    fb.op('JNotEq', a=ix, b=b.const('i32', cf_i), offset='end')
    fb.op('Bool', dst=skip, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('JTrue', cond=skip, offset='ret')
    fb.op('Call3', dst=void, fun=orig.findex.value, arg0=0, arg1=1, arg2=2)
    fb.label('ret')
    fb.op('Ret', ret=void)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('owner',))  # rules/vgate.py: vanilla factions keep vanilla CellSearch state write
    new_ids.add(w)
    return 1


def build_inv_recover(cx, helpers, new_ids, pretrain_fid=None):
    """Defense-in-depth `Investigate(v)` recovery: wraps `Spying.regularUpdate`'s `checkInvestigateVillages` call
    (gated via `gate_site`).
    1. `phase == ACTION (5)`: vanilla `checkActionOrder` never re-issues `InvestigateVillage` and `checkOrderTerminations`
       never cancels an interrupted investigation. Any `Investigate(v)` in `ACTION` with 0 units, or with no live unit
       running `InvestigateVillage` for >= INV_STUCK_T s, is cancelled (`why=stuck`).
    2. `phase` in `2..4` (`PREPARATION`/`REGROUP`/`ENGAGE`): rescues desert death-marches where vanilla locked a distant
       unit on `Investigate(v)`: cancels (`why=starve`) when its unit has `hasSupply` and `supply / maxSupply < INV_STARVE_SUP`
       at `dist(u, v) > INV_STARVE_R`, or (`why=far`) when `dist(u, v) > INV_FAR_R` and a closer living, controllable,
       non-harvester, non-militia, non-fighting, `lifeRatio >= INV_NEAR_LIFE` eligible army stands within `INV_NEAR_R` of `v`.
    Stopping right before `checkInvestigateVillages` lets vanilla immediately re-dispatch the nearest healthy free unit."""
    disp_fid = _build_inv_dispatch(cx, helpers, new_ids)
    orig, args, fb, b = _wrap(cx, 'logic.ai.Spying.checkInvestigateVillages')
    inv_i = _enum_index(cx, 'logic.ai.AIOrderType', 'Investigate')
    no_inv_attr = [r['id'] for r in game_rows('attribute')].index('NoVillageInvestigation')
    ha_fn = cx.fn('ent.Object.hasAttribute')
    ha_args = [a.value for a in cx.code.types[ha_fn.type.value].definition.args]
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    void = fb.reg(fb.ret)
    guard = fb.try_()
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    fb.op('JNull', reg=0, offset='end')
    fac = b.field(0, 'f')
    fb.op('JNull', reg=fac, offset='end')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='end')
    aio = b.field(ctrl, 'aiOrders')
    fb.op('JNull', reg=aio, offset='end')
    ords = b.field(aio, 'orders')
    fb.op('JNull', reg=ords, offset='end')
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    mp = _global_map(fb, b, cx, 'invst')
    det_act = fb.reg(cx.t('bool'))
    assassination_detected(fb, b, cx, fac, det_act)
    wh_fn = helpers.get('wormheld')
    whr = fb.reg(cx.t('bool')) if wh_fn is not None else None
    k, j, wi, ix, nu, ph = (fb.reg(cx.t('i32')) for _ in range(6))
    ok = fb.reg(cx.t('bool'))
    ft0, age, du, dw, dw_max, ms, ss = (fb.reg(cx.t('f64')) for _ in range(7))
    st = fb.reg(cx.t('ent.Structure'))
    ste, ue, we = (fb.reg(cx.t('ent.Entity')) for _ in range(3))
    ua = fb.reg(cx.t('ent.Army'))
    wo = fb.reg(cx.t('logic.ai.AIOrder'))
    why = fb.reg(cx.t('String'))
    ha_n2, ha_n3 = fb.reg(ha_args[2]), fb.reg(ha_args[3])
    fb.op('Null', dst=ha_n2)
    fb.op('Null', dst=ha_n3)
    fb.op('Null', dst=st)
    fb.op('Mov', dst=why, src=fb.string('stuck'))
    zero_f = b.const('f64', 0)
    near_life = _ratio(fb, b, INV_NEAR_LIFE)
    starve_sup = _ratio(fb, b, INV_STARVE_SUP)
    p_skip = b.const('f64', P_CONTEST - 1)
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head('ir_o')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='end')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', 'ir_o')
    ot = b.field(o, 'type')
    fb.op('JNull', reg=ot, offset='ir_o')
    fb.op('EnumIndex', dst=ix, value=ot)
    fb.op('JNotEq', a=ix, b=b.const('i32', inv_i), offset='ir_o')
    fb.op('EnumField', dst=st, value=ot, construct=inv_i, field=0)
    fb.op('JNull', reg=st, offset='ir_o')
    od = fb.dyn(o)
    fb.op('Mov', dst=ph, src=b.field(o, 'phase'))
    fb.op('JEq', a=ph, b=b.const('i32', ACTION), offset='ir_act')
    fb.op('JSLt', a=ph, b=b.const('i32', INV_PREP), offset='ir_o')
    fb.op('JSGt', a=ph, b=b.const('i32', ACTION - 1), offset='ir_o')
    # phase 2..4: far/starving-marcher rescue
    fb.op('Mov', dst=ste, src=st)
    mou = b.field(o, 'units')
    fb.op('JNull', reg=mou, offset='ir_o')
    fb.op('Mov', dst=nu, src=b.field(mou, 'length'))
    fb.op('JSLte', a=nu, b=b.const('i32', 0), offset='ir_o')
    fb.op('Null', dst=ua)
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('ir_mu')
    fb.op('JSGte', a=j, b=nu, offset='ir_mchk')
    mu = b.as_a(b.call('hl.types.ArrayObj.getDyn', mou, j), 'ent.Army', 'ir_mun')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', mu), offset='ir_mun')
    fb.op('Mov', dst=ua, src=mu)
    fb.op('JAlways', offset='ir_mchk')
    fb.label('ir_mun')
    fb.op('Incr', dst=j)
    fb.op('JAlways', offset='ir_mu')
    fb.label('ir_mchk')
    fb.op('JNull', reg=ua, offset='ir_o')
    fb.op('Mov', dst=ue, src=ua)
    fb.op('Mov', dst=du, src=b.call('ent.Entity.getDistTo', ue, ste))
    fb.op('JSLte', a=du, b=b.const('f64', INV_STARVE_R), offset='ir_far')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', ua), offset='ir_far')
    fb.op('Mov', dst=ms, src=b.call('ent.Army.get_maxSupply', ua))
    fb.op('JSLte', a=ms, b=zero_f, offset='ir_far')
    fb.op('SDiv', dst=ss, a=b.call('ent.Army.get_supply', ua), b=ms)
    fb.op('JSGte', a=ss, b=starve_sup, offset='ir_far')
    fb.op('Mov', dst=why, src=fb.string('starve'))
    fb.op('JAlways', offset='ir_stop')
    fb.label('ir_far')
    fb.op('JSLte', a=du, b=b.const('f64', INV_FAR_R), offset='ir_o')
    fb.op('Sub', dst=dw_max, a=du, b=b.const('f64', INV_SWAP_MARGIN))
    mya, myl = _my_armies(fb, b, fac, 'ir_o')
    w = _army_loop(fb, b, mya, myl, wi, 'ir_wl', 'ir_o')
    fb.op('JEq', a=w, b=ua, offset='ir_wl')
    fb.op('JNotNull', reg=b.field(w, 'harvestComponent'), offset='ir_wl')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', w), offset='ir_wl')
    if wh_fn is not None:
        fb.op('Call1', dst=whr, fun=wh_fn, arg0=w)
        fb.op('JTrue', cond=whr, offset='ir_wl')
    fb.op('JTrue', cond=b.call('ent.Object.hasAttribute', w, b.const('i32', no_inv_attr), ha_n2, ha_n3), offset='ir_wl')
    fb.op('Mov', dst=we, src=w)
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', we), offset='ir_wl')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', we), b=near_life, offset='ir_wl')
    fb.op('Mov', dst=dw, src=b.call('ent.Entity.getDistTo', we, ste))
    fb.op('JSGt', a=dw, b=b.const('f64', INV_NEAR_R), offset='ir_wl')
    fb.op('JSGte', a=dw, b=dw_max, offset='ir_wl')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', w), offset='ir_wsok')
    fb.op('Mov', dst=ms, src=b.call('ent.Army.get_maxSupply', w))
    fb.op('JSLte', a=ms, b=zero_f, offset='ir_wsok')
    fb.op('SDiv', dst=ss, a=b.call('ent.Army.get_supply', w), b=ms)
    fb.op('JSLt', a=ss, b=starve_sup, offset='ir_wl')
    fb.label('ir_wsok')
    _claimed(fb, b, cx, w, p_skip, now, 'ir_wl', 'ir_wcl', inv_exempt=det_act)
    fb.label('ir_wcl')
    _order_of(fb, b, cx, fac, we, wo, 'ir_wok')
    fb.op('JSGte', a=b.field(wo, 'priority'), b=b.const('i32', 3), offset='ir_wl')
    fb.label('ir_wok')
    fb.op('Mov', dst=why, src=fb.string('far'))
    fb.op('JAlways', offset='ir_stop')
    # phase == ACTION (5): existing stuck-action recovery
    fb.label('ir_act')
    fb.op('Mov', dst=why, src=fb.string('stuck'))
    fb.op('Bool', dst=ok, value=False)
    fb.op('Mov', dst=nu, src=b.const('i32', 0))
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset='ir_chk')
    fb.op('Mov', dst=nu, src=b.field(ou, 'length'))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('ir_u')
    fb.op('JSGte', a=j, b=nu, offset='ir_chk')
    u = b.as_a(b.call('hl.types.ArrayObj.getDyn', ou, j), 'ent.Entity', 'ir_un')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', u), offset='ir_un')
    ak = b.call('ent.Entity.getCurrentActionKind', u)
    fb.op('JNull', reg=ak, offset='ir_un')
    fb.op('JNotEq', a=b.call('String.__compare', ak, fb.dyn(fb.string('InvestigateVillage'))),
          b=b.const('i32', 0), offset='ir_un')
    fb.op('Bool', dst=ok, value=True)
    fb.op('JAlways', offset='ir_chk')
    fb.label('ir_un')
    fb.op('Incr', dst=j)
    fb.op('JAlways', offset='ir_u')
    fb.label('ir_chk')
    fb.op('JFalse', cond=ok, offset='ir_bad')
    b.call('haxe.ds.ObjectMap.remove', mp, od)
    fb.op('JAlways', offset='ir_o')
    fb.label('ir_bad')
    fb.op('JSLte', a=nu, b=b.const('i32', 0), offset='ir_stop')
    fv = b.call('haxe.ds.ObjectMap.get', mp, od)
    fb.op('JNotNull', reg=fv, offset='ir_age')
    b.call('haxe.ds.ObjectMap.set', mp, od, fb.dyn(now))
    fb.op('JAlways', offset='ir_o')
    fb.label('ir_age')
    fb.op('SafeCast', dst=ft0, src=fv)
    fb.op('Sub', dst=age, a=now, b=ft0)
    fb.op('JSLt', a=age, b=b.const('f64', INV_STUCK_T), offset='ir_o')
    fb.label('ir_stop')
    b.call('haxe.ds.ObjectMap.remove', mp, od)
    b.call('logic.ai.AIOrder.stop', o, cancel)
    _log_ev(fb, b, cx, helpers, 'opinvr', [('f', fb.get(fac, 'kind')), ('v', st),
                                           ('n', fb.dyn(nu)), ('oid', fb.get(o, '__uid')),
                                           ('ph', fb.dyn(ph)), ('why', why)])
    fb.op('JAlways', offset='ir_o')
    fb.label('end')
    fb.end_try(guard)
    if pretrain_fid is not None:
        # Pre-train 1 Assassin once ASN_TARGET is set, Assassin auth (SpyingLogistic / Vernius PhysicalWiring)
        # is unlocked, and >= 1 cell is placed (regularUpdate only calls checkAssassins after isAssassinating()).
        g_pt = fb.try_()
        fb.op('JNull', reg=0, offset='pt_end')
        pt_f = b.field(0, 'f')
        fb.op('JNull', reg=pt_f, offset='pt_end')
        pt_sp = b.call('ent.Faction.get_spyManager', pt_f)
        fb.op('JNull', reg=pt_sp, offset='pt_end')
        fb.op('JTrue', cond=b.call('logic.faction.SpyManager.isAssassinating', pt_sp), offset='pt_end')
        pt_at = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(pt_f)),
                       'ent.Faction')
        fb.op('JNull', reg=pt_at, offset='pt_end')
        fb.op('Call2', dst=void, fun=pretrain_fid, arg0=0, arg1=pt_at)
        fb.label('pt_end')
        fb.end_try(g_pt)
    disp_ok = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=disp_ok, fun=disp_fid, arg0=0)
    fb.op('JTrue', cond=disp_ok, offset='ir_ret')
    fb.op('CallN', dst=void, fun=orig.findex.value, args=list(range(len(args))))  # fallback only on exception
    fb.label('ir_ret')
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    caller = cx.fn('logic.ai.Spying.regularUpdate')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'investigate-recover: expected 1 checkInvestigateVillages call in regularUpdate, found {len(sites)}')
    gate_site(cx, sites[0], w, new_ids, 0, ('f',))  # rules/vgate.py: vanilla factions skip recovery
    _build_inv_getunits(cx, helpers, new_ids)
    return 1


def _build_asn_pretrain(cx, new_ids):
    """Before launch, train only from Intel left after this target's unpaid operations.

    During an active run the caller passes null. Replacement then needs only its own price.
    """
    fb = FB(cx, [cx.t('logic.ai.Spying'), cx.t('ent.Faction')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fac = b.field(0, 'f')
    fb.op('JNull', reg=fac, offset='end')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='end')
    price = recruit_intel(fb, b, cx, fac, 'end')
    stock = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL))
    fb.op('JSLt', a=stock, b=price, offset='end')
    fb.op('JNull', reg=1, offset='buy')
    cells = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=cells, fun=_get_cell_count_fn(cx, new_ids), arg0=fac, arg1=1)
    fb.op('JSLte', a=cells, b=b.const('i32', 0), offset='end')
    plan = setup(fb, b, cx, fac)
    fb.op('JNull', reg=plan.spm, offset='end')
    budget = target_budget(fb, b, cx, plan, 1, cells)
    remaining = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=remaining, a=stock, b=price)
    fb.op('JSLt', a=remaining, b=budget.intel, offset='end')
    fb.label('buy')
    b.call('logic.ai.AIController.buyUnit', ctrl, fb.string('Assassin'))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_asn_boost(cx, helpers, new_ids, pretrain_fid):
    """Wrap `Spying.regularUpdate`'s `checkAssassins` call (gated via `gate_site`: vanilla factions keep vanilla).
    1. Pre-train / maintain 1 Assassin immediately while `isAssassinating()`.
    2. Run active FoW-legal cell-search defense (`celldef.py`, throttled ~4 s, war-gated).
    3. Check remaining SendAssassin orders for a living Assassin and a usable village.
    4. Earlier, nearest-village dispatch at `factor < ASN_FACTOR_SEND` (0.75) for any idle living controllable
       `Assassin_Trait` army (covers `Assassin` and `Assassin_Resolution`), skipping fighting villages and avoiding
       investigated villages unless all cells are under investigation. Falls back to vanilla only on exception."""
    celldef_fid = build_celldef(cx, helpers, new_ids)
    orig, args, fb, b = _wrap(cx, 'logic.ai.Spying.checkAssassins')
    send_asn_i = _enum_index(cx, 'logic.ai.AIOrderType', 'SendAssassin')
    inv_i = _enum_index(cx, 'logic.ai.AIOrderType', 'Investigate')
    add = cx.fn('logic.ai.AIOrders.addOrder')
    add_args = [a_.value for a_ in cx.code.types[add.type.value].definition.args]
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    void = fb.reg(fb.ret)
    ran_ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ran_ok, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='ok')
    fac = b.field(0, 'f')
    fb.op('JNull', reg=fac, offset='ok')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='ok')
    aio = b.field(ctrl, 'aiOrders')
    fb.op('JNull', reg=aio, offset='ok')
    spm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=spm, offset='ok')
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinating', spm), offset='ok')
    no_pending_target = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=no_pending_target)
    fb.op('Call2', dst=void, fun=pretrain_fid, arg0=0, arg1=no_pending_target)
    # Last-cell defense can detach the only Assassin and remove its order.
    # Read the surviving orders afterwards so a spare can leave this tick.
    fb.op('Call1', dst=void, fun=celldef_fid, arg0=0)
    ords = b.field(aio, 'orders')
    fb.op('JNull', reg=ords, offset='ok')
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    has_send = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=has_send, value=False)
    k, j, ix = (fb.reg(cx.t('i32')) for _ in range(3))
    vs = fb.reg(cx.t('ent.Structure'))
    ve = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=vs)
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head('ab_o')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='ab_od')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', 'ab_o')
    ot = b.field(o, 'type')
    fb.op('JNull', reg=ot, offset='ab_o')
    fb.op('EnumIndex', dst=ix, value=ot)
    fb.op('JNotEq', a=ix, b=b.const('i32', send_asn_i), offset='ab_o')
    fb.op('EnumField', dst=vs, value=ot, construct=send_asn_i, field=0)
    fb.op('JNull', reg=vs, offset='ab_stop')
    vz = b.call('ent.Entity.get_zone', vs)
    fb.op('JNull', reg=vz, offset='ab_stop')
    fb.op('JFalse', cond=b.call('ent.Zone.hasInfiltrationCell', vz, fac), offset='ab_stop')
    fb.op('JTrue', cond=b.call('ent.Structure.isFighting', vs), offset='ab_stop')
    # A transported Assassin is still en route. Empty and dead-only orders
    # are cancelled even when their unit array has stale entries.
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset='ab_stop')
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('ab_ou')
    fb.op('JSGte', a=j, b=b.field(ou, 'length'), offset='ab_stop')
    unit = b.call('hl.types.ArrayObj.getDyn', ou, j)
    fb.op('Incr', dst=j)
    army = b.as_a(unit, 'ent.Army', 'ab_ou')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', army), offset='ab_ou')
    _has_trait(fb, b, cx, army, 'Assassin_Trait', 'ab_live')
    fb.op('JAlways', offset='ab_ou')
    fb.label('ab_live')
    fb.op('Bool', dst=has_send, value=True)
    fb.op('JAlways', offset='ab_o')
    fb.label('ab_stop')
    _order_change(fb, b, cx, o, 'stop', cancel)
    fb.op('JAlways', offset='ab_o')
    fb.label('ab_od')
    # 4. Earlier, nearest-village dispatch at factor < ASN_FACTOR_SEND (0.75)
    fb.op('JTrue', cond=has_send, offset='ok')
    fb.op('JSGte', a=b.call('logic.faction.SpyManager.getAssassinationFactor', spm),
          b=_ratio(fb, b, ASN_FACTOR_SEND), offset='ok')
    tgt = b.call('logic.faction.SpyManager.getAssassinationTarget', spm)
    fb.op('JNull', reg=tgt, offset='ok')
    zarr = b.cast(fb.get(tgt, 'zones', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=zarr, offset='ok')
    mya, myl = _my_armies(fb, b, fac, 'ok')
    now = b.field(_state(fb, b, cx), 'time')
    p_skip = b.const('f64', P_CONTEST - 1)
    asn = fb.reg(cx.t('ent.Army'))
    asne = fb.reg(cx.t('ent.Entity'))
    ao = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('Null', dst=asn)
    ai = fb.reg(cx.t('i32'))
    ca = _army_loop(fb, b, mya, myl, ai, 'ab_al', 'ab_ad')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', ca), offset='ab_al')
    _has_trait(fb, b, cx, ca, 'Assassin_Trait', 'ab_at')
    fb.op('JAlways', offset='ab_al')
    fb.label('ab_at')
    fb.op('Mov', dst=asne, src=ca)
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', asne), offset='ab_al')
    # Never steal an Assassin just claimed by celldef (>= P_CONTEST) or an emergency/raze owner
    _claimed(fb, b, cx, ca, p_skip, now, 'ab_al', 'ab_ac')
    fb.label('ab_ac')
    _order_of(fb, b, cx, fac, asne, ao, 'ab_apick')
    aot = b.field(ao, 'type')
    fb.op('JNull', reg=aot, offset='ab_apick')
    fb.op('EnumIndex', dst=ix, value=aot)
    fb.op('JEq', a=ix, b=b.const('i32', send_asn_i), offset='ab_al')
    fb.op('JEq', a=ix, b=b.const('i32', inv_i), offset='ab_al')
    fb.label('ab_apick')
    fb.op('Mov', dst=asn, src=ca)
    fb.label('ab_ad')
    fb.op('JNull', reg=asn, offset='ok')
    fb.op('Mov', dst=asne, src=asn)
    # Pick nearest non-fighting cell village (prefer uninvestigated; fall back to investigated if all under search)
    best_s, best_a, best_v = (fb.reg(cx.t('ent.Structure')) for _ in range(3))
    for sr in (best_s, best_a, best_v):
        fb.op('Null', dst=sr)
    inf_f = b.const('f64', 1e9)
    best_sd, best_ad, vd = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=best_sd, src=inf_f)
    fb.op('Mov', dst=best_ad, src=inf_f)
    zi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=zi, src=b.const('i32', 0))
    b.loop_head('ab_zl')
    fb.op('JSGte', a=zi, b=b.field(zarr, 'length'), offset='ab_zd')
    z = b.as_a(b.call('hl.types.ArrayObj.getDyn', zarr, zi), 'ent.Zone', 'ab_zn')
    fb.op('JFalse', cond=b.call('ent.Zone.hasInfiltrationCell', z, fac), offset='ab_zn')
    v = b.call('ent.Zone.getVillage', z)
    fb.op('JNull', reg=v, offset='ab_zn')
    fb.op('JTrue', cond=b.call('ent.Structure.isFighting', v), offset='ab_zn')
    fb.op('Mov', dst=ve, src=v)
    ab_ns = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ab_ns, value=False)
    _slot_test(fb, b, cx, b.field(asne, 'posx'), b.field(asne, 'posy'), ve, ab_ns, aio)
    fb.op('JTrue', cond=ab_ns, offset='ab_zn')
    fb.op('Mov', dst=vd, src=b.call('ent.Entity.getDistTo', asne, ve))
    fb.op('JSGte', a=vd, b=best_ad, offset='ab_zinv')
    fb.op('Mov', dst=best_ad, src=vd)
    fb.op('Mov', dst=best_a, src=v)
    fb.label('ab_zinv')
    fb.op('JNotNull', reg=b.call('ent.Structure.visibleInvestigatingFaction', v, fac), offset='ab_zn')
    fb.op('JSGte', a=vd, b=best_sd, offset='ab_zn')
    fb.op('Mov', dst=best_sd, src=vd)
    fb.op('Mov', dst=best_s, src=v)
    fb.label('ab_zn')
    fb.op('Incr', dst=zi)
    fb.op('JAlways', offset='ab_zl')
    fb.label('ab_zd')
    fb.op('Mov', dst=best_v, src=best_s)
    fb.op('JNotNull', reg=best_v, offset='ab_send')
    fb.op('Mov', dst=best_v, src=best_a)
    fb.op('JNull', reg=best_v, offset='ok')
    fb.label('ab_send')
    uarr = _new_array(fb, b, cx)
    b.call('hl.types.ArrayObj.push', uarr, fb.dyn(asn))
    okind = fb.reg(cx.t('logic.ai.AIOrderType'))
    fb.op('MakeEnum', dst=okind, construct=send_asn_i, args=[best_v])
    fb.op('Mov', dst=ve, src=best_v)
    nulls = []
    for ai_idx in range(6, len(add_args)):
        nr = fb.reg(add_args[ai_idx])
        fb.op('Null', dst=nr)
        nulls.append(nr)
    res_o = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('CallN', dst=res_o, fun=helpers.get('addOrder', add.findex.value),
          args=[aio, okind, b.const('i32', 10), uarr, ve, fb.string('SendAssassin')] + nulls)
    fb.label('ok')
    fb.op('Bool', dst=ran_ok, value=True)
    fb.end_try(guard)
    fb.op('JTrue', cond=ran_ok, offset='ret')
    fb.op('CallN', dst=void, fun=orig.findex.value, args=list(range(len(args))))  # fallback only on exception
    fb.label('ret')
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    caller = cx.fn('logic.ai.Spying.regularUpdate')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'assassin-boost: expected 1 checkAssassins call in regularUpdate, found {len(sites)}')
    gate_site(cx, sites[0], w, new_ids, 0, ('f',))  # rules/vgate.py: vanilla factions keep vanilla checkAssassins
    return 1


def build_assassin_rows(cx, helpers, new_ids):
    """The assassination observation wrappers, Cell Search fixes, Investigate recovery, and smart Assassin boost."""
    pretrain_fid = _build_asn_pretrain(cx, new_ids)
    return {'assassin-update': build_asn_update(cx, helpers, new_ids),
            'assassin-start': build_asn_start(cx, helpers, new_ids),
            'assassin-cancel': build_asn_end(cx, helpers, new_ids, 'logic.faction.SpyManager.doCancelAssassination',
                                          'cancel', True),
            'assassin-done': build_asn_end(cx, helpers, new_ids, 'logic.faction.SpyManager.assassinationDone', 'done', False),
            'assassin-target': build_asn_target(cx, helpers, new_ids),
            'assassin-investigate': build_asn_investigate(cx, helpers, new_ids),
            'cell-search-zone': build_cell_zone_fix(cx, new_ids),
            'cell-search-filter': build_cell_filter(cx, helpers, new_ids),
            'cell-no-downgrade': build_cell_nodowngrade(cx, new_ids),
            'investigate-recover': build_inv_recover(cx, helpers, new_ids, pretrain_fid),
            'assassin-boost': build_asn_boost(cx, helpers, new_ids, pretrain_fid)}
