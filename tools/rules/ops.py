"""Operations takeover, vanilla side: vanilla launches no military operation.

- `ops-block`: checkOperations' tryLaunchOperation call -> wrapper: a held op outside OPS_VANILLA (Cell Search,
  Infiltration Cells, Assassination, Marauders Raid, CB_*: spying / politics, vanilla's) is never launched by
  vanilla (logs `opveto` f, op: what vanilla would have tried, once per held mission per OPV_LOG s; a vanilla op that
  launched logs `opvan` f, op). Every call of
  tryLaunchOperationFromOrder (order-phase launches) returns false the same way.
- `ops-strip`: tryArmyAction's addOrder call(s) -> wrapper: the order's mandatory (Raze -> Defense Breaches) and
  optional (per gauge kind) operation lists become empty for every target. Logs `opgate` (f, s, k siege action,
  n dropped) once per target per OPG_LOG s.
Our casts: rules/opsbrain/casting.py (triggers), rules/sdrop.py (Supply Drop)."""
from rules.common import B, FB, VANILLA_FACTIONS, _global_map, _log_ev, _new_array, _throttle, _uid, game_rows
from rules.opsbrain.loadouts import OPS_VANILLA, WANTS, WANTS_DEFAULT, _ops_mission
from rules.vgate import vanilla_gate_path

OPG_LOG = 120  # s between `opgate` rows per target (a refused launch re-fires every 0.5 s)
# Held ops the 15 day sweep never cancels: the base-kill kit, campaign Supply Drop (`MSupplyDrop`), and every loadout op
# priced >= OPS_KEEP_INTEL Intel (a sweep refunds at Mission_Refund_Ratio 0.5, so each 15 day cycle of an unused
# 200-500 Intel op burned half its price: killplan 153731, Atreides' Cease Fire held g3854-4218 and refunded, rebought;
# Fremen / Smugglers cycled Decoy Thumper, Extraction Network ... with ~0 Intel income). Keep Ambient Connection
# ready for the next off-grid fight. The slot arbiter can still replace it for a campaign or Cell Search.
OPS_KEEP_INTEL = 200
OPS_KEPT = tuple(dict.fromkeys(
    ['MDefenseSabotage', 'MGearSabotage', 'MSupplyDrop', 'MEMPBomb', 'MAmbientConnection'] +
    [mid for ws in list(WANTS.values()) + [WANTS_DEFAULT] for mid, _ in ws
     for r in game_rows('mission') if r['id'] == mid
     for q in r.get('cost', []) if q['res'] == 'Intel' and q['qty'] >= OPS_KEEP_INTEL]))
OPV_LOG = 120  # s between `opveto` rows per held mission


def _vanilla_op(fb, b, mid, yes):
    """Jump to `yes` when mission id `mid` (String reg) stays vanilla's."""
    for v in OPS_VANILLA:
        fb.op('JEq', a=b.call('String.__compare', mid, fb.dyn(fb.string(v))), b=b.const('i32', 0), offset=yes)
    fb.op('JTrue', cond=b.call('$StringTools.startsWith', mid, fb.string('CB_')), offset=yes)


def build_ops_block(cx, helpers, new_ids):
    report = {}
    orig = cx.fn('logic.ai.Spying.tryLaunchOperation')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 2 or ft.ret.value != cx.t('bool') or args[1] != cx.t('logic.faction.Mission'):
        raise ValueError('ops-block: tryLaunchOperation(spying, mission) -> Bool expected')
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res, blk = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=blk, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='g_end')
    vanilla_gate_path(fb, b, 0, ('f',), 'g_end')  # rules/vgate.py: a vanilla faction launches what vanilla picks
    mid = b.field(1, 'id')
    fb.op('JNull', reg=mid, offset='g_end')
    # roleplay ban (rules/roleplay.py): vanilla's Marauders Raid picks its village among every player whose desired status
    # is not peace, without a War test (Spying.tryLaunchOperation), so an actor holding any active ban launches none
    fb.op('JNotEq', a=b.call('String.__compare', mid, fb.dyn(fb.string('MMaraudersRaid'))), b=b.const('i32', 0), offset='g_nr')
    hf = b.field(0, 'f')
    fb.op('JNull', reg=hf, offset='g_end')
    nov, ban = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('bool'))
    fb.op('Null', dst=nov)
    fb.op('Call2', dst=ban, fun=helpers['rpban'], arg0=hf, arg1=nov)
    fb.op('JFalse', cond=ban, offset='g_nr')
    fb.op('Bool', dst=blk, value=True)
    _throttle(fb, b, cx, 'rpblo', hf, OPV_LOG, 'g_end')
    _log_ev(fb, b, cx, helpers, 'rpblk', [('f', fb.get(hf, 'kind')), ('src', 'op'), ('op', mid)])
    fb.op('JAlways', offset='g_end')
    fb.label('g_nr')
    _vanilla_op(fb, b, mid, 'g_end')
    _ops_mission(fb, b, mid, 'g_ours')
    fb.op('JAlways', offset='g_end')  # a modded mission: vanilla launches it
    fb.label('g_ours')
    fb.op('Bool', dst=blk, value=True)
    fac = b.field(0, 'f')
    fb.op('JNull', reg=fac, offset='g_end')
    _throttle(fb, b, cx, 'opveto', 1, OPV_LOG, 'g_end')
    _log_ev(fb, b, cx, helpers, 'opveto', [('f', fb.get(fac, 'kind')), ('op', mid)])
    fb.label('g_end')
    fb.end_try(guard)
    fb.op('JTrue', cond=blk, offset='no')
    gp = fb.try_()  # forget the target of the faction's last operation use: only this launch's may reach `opvan`
    pf = b.field(0, 'f')
    fb.op('JNull', reg=pf, offset='p_end')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'opvt'), fb.dyn(pf))
    fb.label('p_end')
    fb.end_try(gp)
    fb.op('Call2', dst=res, fun=orig.findex.value, arg0=0, arg1=1)  # vanilla, outside any trap
    # a vanilla launch that went through (Cell Search during an assassination, ...): `opvan` f, op
    fb.op('JFalse', cond=res, offset='ret')
    g2 = fb.try_()
    vf = b.field(0, 'f')
    fb.op('JNull', reg=vf, offset='v_end')
    # the launch's target: `build_ops_target` keeps the object the engine passed to MissionManager.onOperationUsed, which
    # doUseAbilityOn calls inside this launch: a Structure (s) or a Zone (zs its village, zid)
    tvm = _global_map(fb, b, cx, 'opvt')
    tv = b.call('haxe.ds.ObjectMap.get', tvm, fb.dyn(vf))
    se, zs = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    zid = fb.reg(cx.t('dyn'))
    for r in (se, zs, zid):
        fb.op('Null', dst=r)
    cf, cn = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cf, src=b.const('i32', 0))
    fb.op('Mov', dst=cn, src=b.const('i32', 0))
    st = b.as_a(tv, 'ent.Structure', 'v_nst')
    fb.op('Mov', dst=se, src=st)
    fb.label('v_nst')
    zn = b.as_a(tv, 'ent.Zone', 'v_nzn')
    zv = b.call('ent.Zone.getVillage', zn)
    fb.op('JNull', reg=zv, offset='v_nvl')
    fb.op('Mov', dst=zs, src=zv)
    fb.label('v_nvl')
    fb.op('Mov', dst=zid, src=fb.dyn(b.field(zn, 'id')))
    # the Cell Search outcome from the engine's own inputs (AbilityManager.doUseAbility CellSearch): a cell in the searched
    # zone (cf) or in a neighbouring zone of the searcher (cn zones) = SearchCellFound / Maybe, neither = Failed
    nof = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=nof)
    fb.op('JFalse', cond=b.call('ent.Zone.hasInfiltrationCell', zn, nof), offset='v_ncf')
    fb.op('Mov', dst=cf, src=b.const('i32', 1))
    fb.label('v_ncf')
    nbs = b.field(zn, 'neighbors')
    fb.op('JNull', reg=nbs, offset='v_nzn')
    nbi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nbi, src=b.const('i32', 0))
    b.loop_head('v_nb')
    fb.op('JSGte', a=nbi, b=b.field(nbs, 'length'), offset='v_nzn')
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', nbs, nbi), 'ent.Zone')
    fb.op('Incr', dst=nbi)
    fb.op('JNull', reg=nz, offset='v_nb')
    fb.op('JNotEq', a=b.field(nz, 'owner'), b=vf, offset='v_nb')
    fb.op('JFalse', cond=b.call('ent.Zone.hasInfiltrationCell', nz, nof), offset='v_nb')
    fb.op('Incr', dst=cn)
    fb.op('JAlways', offset='v_nb')
    fb.label('v_nzn')
    _log_ev(fb, b, cx, helpers, 'opvan', [('f', fb.get(vf, 'kind')), ('op', b.field(1, 'id')), ('s', se), ('zs', zs),
                                          ('zid', zid), ('cf', fb.dyn(cf)), ('cn', fb.dyn(cn))])
    fb.label('v_end')
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    fb.label('no')
    fb.op('Bool', dst=res, value=False)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    caller = cx.fn('logic.ai.Spying.checkOperations')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'ops-block: expected 1 tryLaunchOperation call in checkOperations, found {len(sites)}')
    sites[0].df['fun'].value = w
    report['ops-block'] = 1
    # order-phase launches (spying, order, mission id, phase): false for vanilla missions (the lists are empty
    # anyway: ops-strip); a modded mission goes to vanilla
    orig2 = cx.fn('logic.ai.Spying.tryLaunchOperationFromOrder')
    ft2 = cx.code.types[orig2.type.value].definition
    args2 = [a.value for a in ft2.args]
    if len(args2) != 4 or args2[2] != cx.t('String') or ft2.ret.value != cx.t('bool'):
        raise ValueError('ops-block: tryLaunchOperationFromOrder(spying, order, String, phase) -> Bool expected')
    fb2 = FB(cx, args2, ft2.ret.value, fun_type=orig2.type.value)
    b2 = B(fb2)  # fb / b stay the launch wrapper's (the probe reads that frame)
    r2, blk2 = fb2.reg(cx.t('bool')), fb2.reg(cx.t('bool'))
    fb2.op('Bool', dst=blk2, value=True)
    g3 = fb2.try_()
    fb2.op('JNull', reg=2, offset='o_end')
    vanilla_gate_path(fb2, b2, 0, ('f',), 'o_van')
    _ops_mission(fb2, b2, 2, 'o_end')
    if VANILLA_FACTIONS:
        fb2.label('o_van')  # a vanilla faction's launch goes to vanilla like a modded mission
    fb2.op('Bool', dst=blk2, value=False)  # a modded mission
    fb2.label('o_end')
    fb2.end_try(g3)
    fb2.op('Bool', dst=r2, value=False)
    fb2.op('JTrue', cond=blk2, offset='o_ret')
    fb2.op('CallN', dst=r2, fun=orig2.findex.value, args=[0, 1, 2, 3])  # vanilla, outside any trap
    fb2.label('o_ret')
    fb2.op('Ret', ret=r2)
    w2 = fb2.build()
    new_ids.add(w2)
    n = 0
    for f in cx.code.functions:
        if f.findex.value in new_ids:
            continue
        for op in f.ops:
            if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == orig2.findex.value:
                op.df['fun'].value = w2
                n += 1
    report['ops-block:fromOrder'] = n
    report.update(build_ops_keep(cx, new_ids))
    report.update(build_ops_target(cx, new_ids))
    return report


def build_ops_target(cx, new_ids):
    """ops-target: `AbilityManager.doUseAbilityOn` reports every mission operation use to `MissionManager.onOperationUsed(
    kind, target, targetFactions, success)` with the object the ability acted on (the Structure or Zone `getApplyTarget`
    chose). The wrapper keeps it per faction (global map `opvt`, faction -> target) before vanilla runs; the `opvan` row of
    ops-block reads and logs it. Vanilla picks the target inside tryLaunchOperation and stores it nowhere else."""
    orig = cx.fn('logic.faction.MissionManager.onOperationUsed')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 5 or args[1] != cx.t('String') or args[2] != cx.t('ent.Object'):
        raise ValueError('ops-target: onOperationUsed(manager, String, Object, Array, Bool) expected')
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    guard = fb.try_()
    fb.op('JNull', reg=2, offset='t_end')
    own = b.field(0, 'owner')
    fb.op('JNull', reg=own, offset='t_end')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'opvt'), fb.dyn(own), fb.dyn(2))
    fb.label('t_end')
    fb.end_try(guard)
    void = fb.reg(cx.t('void'))
    fb.op('CallN', dst=void, fun=orig.findex.value, args=list(range(len(args))))
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    n = 0
    for f in cx.code.functions:
        if f.findex.value in new_ids:
            continue
        for op in f.ops:
            if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == orig.findex.value:
                op.df['fun'].value = w
                n += 1
    if not n:
        raise ValueError('ops-target: no onOperationUsed call site found')
    return {'ops-target': n}


def build_ops_keep(cx, new_ids):
    """ops-keep: Spying.regularUpdate cancels and refunds every held complete mission its filter (`!isSpecialMission`,
    a static closure) passes once it has been held AI_Spying_MaximumOperationTime days: a finished Defense Breaches
    went uncast between its purchase and the base-kill go. The closure becomes a wrapper that also rejects
    OPS_KEPT (campaign kit, Ambient Connection and loadout ops priced from OPS_KEEP_INTEL Intel),
    so the sweep neither times nor cancels them. Evidence
    20261217-004150 `ophold`: Fremen and Smugglers each held MGearSabotage 428-432 s (~15 d) and it vanished, three
    cycles in a row, one unused at the 1315 go (the kit strike's -30% gun power never landed)."""
    caller = cx.fn('logic.ai.Spying.regularUpdate')
    special = cx.fn('$HSpying.isSpecialMission').findex.value
    by_index = {f.findex.value: f for f in cx.code.functions}
    sites = []
    for op in caller.ops:
        if op.op != 'StaticClosure':
            continue
        tgt = by_index.get(op.df['fun'].value)
        if tgt is not None and any(o.op.startswith('Call') and o.df.get('fun') is not None
                                   and o.df['fun'].value == special for o in tgt.ops):
            sites.append((op, tgt))
    if len(sites) != 1:
        raise ValueError(f'ops-keep: expected 1 isSpecialMission filter closure in Spying.regularUpdate, found {len(sites)}')
    site, orig = sites[0]
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 1 or args[0] != cx.t('logic.faction.Mission') or ft.ret.value != cx.t('bool'):
        raise ValueError('ops-keep: the filter closure must be (Mission) -> Bool')
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=res, fun=orig.findex.value, arg0=0)  # vanilla first: it null-checks the mission
    fb.op('JFalse', cond=res, offset='ret')
    vanilla_gate_path(fb, b, 0, ('owner',), 'ret')  # rules/vgate.py: vanilla sweep cancels held ops as usual
    mid = b.field(0, 'id')
    fb.op('JNull', reg=mid, offset='ret')
    for keep_id in OPS_KEPT:
        fb.op('JEq', a=b.call('String.__compare', mid, fb.dyn(fb.string(keep_id))), b=b.const('i32', 0), offset='ks_no')
    fb.op('JAlways', offset='ret')
    fb.label('ks_no')
    fb.op('Bool', dst=res, value=False)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    site.df['fun'].value = w
    return {'ops-keep': 1}


def build_ops_gate(cx, helpers, new_ids):
    add = cx.fn('logic.ai.AIOrders.addOrder')
    ids = {add.findex.value, helpers.get('addOrder', add.findex.value)}
    taa = cx.fn('logic.ai.AIMilitary.tryArmyAction')
    sites = [op for op in taa.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value in ids]
    if not sites:
        raise ValueError('ops-strip: no addOrder call in tryArmyAction')
    ft = cx.code.types[add.type.value].definition
    args = [a.value for a in ft.args]  # 0 AIOrders, 1 type, 2 prio, 3 armies, 4 target, 5 action, 6 siegeAction,
    #                                    7 mandatory, 8 optional, 9 data, 10 onComplete
    done = {}
    for site in sites:
        callee = site.df['fun'].value
        if callee in done:
            site.df['fun'].value = done[callee]
            continue
        fb = FB(cx, args, ft.ret.value, fun_type=add.type.value)
        b = B(fb)
        res = fb.reg(ft.ret.value)
        fb.op('Null', dst=res)
        guard = fb.try_()
        vanilla_gate_path(fb, b, 0, ('controller', 'owner'), 'end')  # lists stay as vanilla built them
        n = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=n, src=b.const('i32', 0))
        for r in (7, 8):
            sk = _uid('st')
            fb.op('JNull', reg=r, offset=sk)
            fb.op('Add', dst=n, a=n, b=b.field(r, 'length'))
            fb.op('Mov', dst=r, src=_new_array(fb, b, cx))
            fb.label(sk)
        fb.op('JSLte', a=n, b=b.const('i32', 0), offset='end')
        fb.op('JNull', reg=4, offset='end')
        fac = b.field(b.field(0, 'controller'), 'owner')
        fb.op('JNull', reg=fac, offset='end')
        _throttle(fb, b, cx, 'opgl', 4, OPG_LOG, 'end')
        _log_ev(fb, b, cx, helpers, 'opgate', [('f', fb.get(fac, 'kind')), ('s', 4), ('k', 6), ('n', n)])
        fb.label('end')
        fb.end_try(guard)
        fb.op('CallN', dst=res, fun=callee, args=list(range(len(args))))
        fb.op('Ret', ret=res)
        w = fb.build()
        new_ids.add(w)
        done[callee] = w
        site.df['fun'].value = w
    return {'ops-strip': len(sites)}
