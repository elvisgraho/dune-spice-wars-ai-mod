"""Assassination outcome rows (offense and defense) and the Cell Search candidate filter.

Vanilla owns the whole assassination: target pick (`Spying.checkAssassinationTarget`, Statecraft AIs only, once the
spy manager holds more than five agents), cells (`InfiltrationCells`), purchase and launch (`Assassination` ability ->
`SpyManager.startAssassination`), progress (`updateAssassinations`), the cancel when the cells are gone
(`Spying.checkCancelAssassination`: `getAssassinationInfiltrationCellCount() == 0`) and the cell hunt (Cell Search ->
village `InfiltrationState` -> `Investigate` order -> `Structure.completeInvestigation`). Nothing here decides the
attack. Every wrapper below calls vanilla first (or reads before it) and logs from the same engine reads the engine
uses; it consumes no randomness and scans nothing the engine does not already scan.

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
from rules.common import *  # noqa: F401,F403
from rules.vgate import gate_site
from rules.opsbrain.asnrace import emit_race

ASN_BANDS = 5   # `opatk` prog rows: one per fifth of the cap (progress / Const.valueCache[492])
CSF_LOG = 30    # s: `opcsf` period per faction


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


def build_assassin_rows(cx, helpers, new_ids):
    """The assassination observation wrappers and the Cell Search candidate filter (module doc)."""
    return {'assassin-update': build_asn_update(cx, helpers, new_ids),
            'assassin-start': build_asn_start(cx, helpers, new_ids),
            'assassin-cancel': build_asn_end(cx, helpers, new_ids, 'logic.faction.SpyManager.doCancelAssassination',
                                          'cancel', True),
            'assassin-done': build_asn_end(cx, helpers, new_ids, 'logic.faction.SpyManager.assassinationDone', 'done', False),
            'assassin-target': build_asn_target(cx, helpers, new_ids),
            'assassin-investigate': build_asn_investigate(cx, helpers, new_ids),
            'cell-search-filter': build_cell_filter(cx, helpers, new_ids)}
