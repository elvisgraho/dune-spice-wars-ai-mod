"""Vanilla gates opened for the pressed faction only (policy §5b levers; split from strat.py for the rule-size limit):
the getTargetStatus / isInSupplyRange / get_aggressiveness wrappers that list the pressed village to vanilla's siege scans.
behave.py reaches `strat_levers` through strat.py's star import."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target
from rules import bkstate as bks
from rules.vgate import gate_site
from rules.vheg import emit_heg_emerg


def strat_levers(cx, new_ids):
    """Vanilla gates opened for the pressed faction only (policy §5b levers):
    - `Diplomacy.getTargetStatus` in getSiegeableVillages -> >= 1 for the pressed village's owner (vanilla lists an
      enemy's villages only for its daily diplomatic target); also for an at-war owner one of whose villages is our
      contact partner at tension >= TEN_GATE (the target scores keep only such partner villages of it);
    - `isInSupplyRange` in getSiegeableVillages -> + FAR_ZONES zones for a faction without Annex distance cost, + RAID_ZONES
      during raid's own pillage scan (`rscan`); for an at-war owner with the DMZ on (rules/dmz.py cache `dmz`);
    - `get_aggressiveness` in tryAnnexation -> GAUGE_FIRE-scale max (100) while pressing in annex mode (enemy
      villages need aggressiveness >= 50).
    The target scores (siege.build_scoring) then keep only the pressed village among that faction's."""
    report = {}
    # desiredStatus gate
    orig = cx.fn('logic.ai.Diplomacy.getTargetStatus')
    args = [a.value for a in cx.code.types[orig.type.value].definition.args]
    fb = FB(cx, args, cx.t('i32'), fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=res, fun=orig.findex.value, arg0=0, arg1=1)
    guard = fb.try_()
    fb.op('JSGte', a=res, b=b.const('i32', 1), offset='end')
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    owner = b.call('logic.ai.AIModule.get_aiOwner', 0)
    fb.op('JNull', reg=owner, offset='end')
    fb.op('JEq', a=owner, b=1, offset='end')  # our own villages: vanilla's answer (areAtWar(us, us) logs a warning)
    # raid's own pillage scan (rules/raid.py, map `rscan` = the game time it started): every at-war owner
    rs = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rscan'), fb.dyn(owner))
    fb.op('JNull', reg=rs, offset='press')
    rt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rt, src=rs)
    state = _state(fb, b, cx)
    fb.op('JNotEq', a=rt, b=b.field(state, 'time'), offset='press')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, owner, 1), offset='press')
    fb.op('JAlways', offset='lift')
    fb.label('press')
    # base-kill plan (rules/bkill.py, level >= 1): the leader's villages are listed when we're at war with it
    bkt = _bk_target(fb, b, cx, owner, 'bk_no')  # receiver owns the scan, argument 1 owns the candidate
    fb.op('JNotEq', a=bkt, b=1, offset='bk_no')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), owner, 1), offset='lift')
    fb.label('bk_no')
    pf = b.as_a(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spf'), fb.dyn(owner)), 'ent.Faction', 'dmzg')
    fb.op('JEq', a=pf, b=1, offset='lift')
    # DMZ on against this at-war owner (rules/dmz.py: it holds >= DMZ_WAR regions next to ours): listed, so vanilla
    # can annex / liberate its border villages (the target scores keep only those and drop them from Pillage)
    fb.label('dmzg')
    from rules.dmz import _pair_map
    dcv = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'dmz', owner), fb.dyn(1))
    fb.op('JNull', reg=dcv, offset='tens')
    dcn = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=dcn, src=dcv)
    fb.op('JSLt', a=dcn, b=b.const('i32', DMZ_WAR), offset='tens')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), owner, 1), offset='lift')
    # contact tension at the cap (rules/tension.py, AI-POLICY §5c): one of our villages rubs a village of this at-war
    # owner at T >= TEN_GATE: its villages are listed; the target scores keep only the partner ones (annex.py)
    fb.label('tens')
    st2 = _state(fb, b, cx)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st2, owner, 1), offset='end')
    tenw, tenv = _global_map(fb, b, cx, 'tenw'), _global_map(fb, b, cx, 'tenv')
    mine = b.cast(fb.get(owner, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=mine, offset='end')
    ti = fb.reg(cx.t('i32'))
    tq = fb.reg(cx.t('f64'))
    twe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ti, src=b.const('i32', 0))
    b.loop_head('tl')
    fb.op('JSGte', a=ti, b=b.field(mine, 'length'), offset='end')
    tsv = b.call('hl.types.ArrayObj.getDyn', mine, ti)
    fb.op('Incr', dst=ti)
    fb.op('JNull', reg=tsv, offset='tl')
    tw = b.call('haxe.ds.ObjectMap.get', tenw, tsv)
    fb.op('JNull', reg=tw, offset='tl')
    fb.op('Mov', dst=twe, src=b.cast(tw, 'ent.Entity'))
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', twe), b=1, offset='tl')
    tvv = b.call('haxe.ds.ObjectMap.get', tenv, tsv)
    fb.op('JNull', reg=tvv, offset='tl')
    fb.op('SafeCast', dst=tq, src=tvv)
    fb.op('JSLt', a=tq, b=_ratio(fb, b, TEN_GATE), offset='tl')
    fb.label('lift')
    fb.op('Int', dst=res, ptr=cx.code.add_i32(1).value)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    report['press-target'] = _redirect(cx, 'logic.ai.Diplomacy.getTargetStatus',
                                       ['logic.ai.$AIMilitary.getSiegeableVillages'], w, new_ids, 0, ('@ai',))
    # supply range of siege targets: vanilla lists villages within maxSupplyDistZones of our territory, 1 zone in
    # practice (+1 per AI_SupplyEstimation_MaxDistance_BonusesCount 3 / 5 / 15 reached by Recycling Vats + Spectral
    # Imaging, at most 2). A faction whose Annex cost doesn't grow with distance (attribute 952
    # Outpost_DistanceCost_MRatio <= 0: Smugglers) gets FAR_ZONES more: far villages cost them the same (Smugglers
    # saw 1-8 candidates all match and annexed 8 villages in 69 min). Vanilla's -10 / zone score keeps near ones first
    orig = cx.fn('logic.ai.AIMilitary.isInSupplyRange')
    args = [a.value for a in cx.code.types[orig.type.value].definition.args]
    fb = FB(cx, args, cx.t('bool'), fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('bool'))  # reg-rebind: a separate builder function with its own fb
    fb.op('Call2', dst=res, fun=orig.findex.value, arg0=0, arg1=1)
    guard = fb.try_()
    fb.op('JTrue', cond=res, offset='end')
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    owner = b.call('logic.ai.AIModule.get_aiOwner', 0)
    fb.op('JNull', reg=owner, offset='end')
    gav = cx.fn('ent.Object.getAtbVal')
    gat = [a.value for a in cx.code.types[gav.type.value].definition.args]
    gobj, gref, gfac = fb.reg(gat[0]), fb.reg(gat[2]), fb.reg(gat[3])
    fb.op('Mov', dst=gobj, src=owner)
    fb.op('Null', dst=gref)
    fb.op('Null', dst=gfac)
    dcr = fb.reg(cx.t('f64'))
    fb.op('Call4', dst=dcr, fun=gav.findex.value, arg0=gobj, arg1=b.const('i32', DIST_COST_ATB), arg2=gref, arg3=gfac)
    # extra zones: FAR_ZONES without Annex distance cost; + RAID_ZONES during raid's own pillage scan (map `rscan`,
    # set around that one call): Smugglers raided the same 5 neutral villages in reach and sat 8-11 min between
    # waves while they were Devastated (no candidate, no row); the raid's supply budget, relief and home tests still
    # judge the farther ones
    ext = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ext, src=b.const('i32', 0))
    fb.op('JSGt', a=dcr, b=b.const('f64', 0), offset='nofar')
    fb.op('Mov', dst=ext, src=b.const('i32', FAR_ZONES))
    fb.label('nofar')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rscan'), fb.dyn(owner)), offset='noraid')
    fb.op('Add', dst=ext, a=ext, b=b.const('i32', RAID_ZONES))
    fb.label('noraid')
    # the plan leader's counted slot villages at its HS_HEG Hegemony are in reach of a member's Annex / Pillage scan whatever their distance
    # (rules/hegsrc.py: Marnit of killplan 100309 sat 170 from the leader's land and in no member's list for 170 days)
    from rules.hegsrc import source_reach  # lazy: hegsrc imports the chain that imports strat
    source_reach(fb, b, cx, owner, 1, 'hs_no')
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='end')
    fb.label('hs_no')
    # vanilla's Annex scan (map `ascan` faction -> the game time of the call, set by the getSiegeableVillages wrapper
    # below; stale next frame): + ANNEX_ZONES for every faction (1-2 candidates per pick gave the Annex value nothing
    # to choose; far ones still pay vanilla's per-zone score, the cost ratio and compactness)
    fb.op('JSLte', a=dcr, b=b.const('f64', 0), offset='noann')  # no distance cost: FAR_ZONES already (not both)
    asv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'ascan'), fb.dyn(owner))
    fb.op('JNull', reg=asv, offset='noann')
    asq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=asq, src=asv)
    fb.op('JNotEq', a=asq, b=b.field(_state(fb, b, cx), 'time'), offset='noann')
    fb.op('Add', dst=ext, a=ext, b=b.const('i32', ANNEX_ZONES))
    fb.label('noann')
    # a free Supply Drop (rules/sdrop.py map `sdfree`, refreshed every SD_CHECK s while held and unlocked): + SD_ZONES
    # for every siege kind, in military target scans only (vanilla's pickers: `mscan` / Annex `ascan` == now; raid's
    # own scan: `rscan`); the first far order locks it (sdrop-trip) and the reach shrinks back
    now_t = b.field(_state(fb, b, cx), 'time')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rscan'), fb.dyn(owner)), offset='sdmil')
    # denial reading (bkstate `denial_need`: our foothold capture is bound by Authority, the base is out of our reach): the
    # drop's reach goes to raid.py's scan (the leader's villages; `rscan` above) and the campaign, not to vanilla's Annex /
    # Pillage pickers, whose far trips went to neutral villages (killplan 132825: `sdrop lock sa` Annex / Pillage)
    bks.denial_need(fb, b, cx, owner, 'sd_nd')
    fb.op('JAlways', offset='nosd')
    fb.label('sd_nd')
    for mp in ('mscan', 'ascan'):
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mp), fb.dyn(owner))
        nx = mp + '_no'
        fb.op('JNull', reg=mv, offset=nx)
        mq = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=mq, src=mv)
        fb.op('JEq', a=mq, b=now_t, offset='sdmil')
        fb.label(nx)
    fb.op('JAlways', offset='nosd')
    fb.label('sdmil')
    sdv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sdfree'), fb.dyn(owner))
    fb.op('JNull', reg=sdv, offset='nosd')
    sdq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sdq, src=sdv)
    fb.op('Sub', dst=sdq, a=b.field(_state(fb, b, cx), 'time'), b=sdq)
    fb.op('JSGt', a=sdq, b=b.const('f64', SD_FRESH), offset='nosd')
    fb.op('Add', dst=ext, a=ext, b=b.const('i32', SD_ZONES))
    fb.label('nosd')
    # a worm ride available (rules/ride.py map `wfree`: a thumper no order has claimed): + RIDE_ZONES, the same military
    # scans as the drop (user: Fremen reach farther by worm); the ride covers RIDE_LEG of the trip at no supply and
    # vanilla's worm plan has no supply check. Stacks with the drop (the ride gets there, the drop keeps it there)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rscan'), fb.dyn(owner)), offset='wrmil')
    for mp in ('mscan', 'ascan'):
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mp), fb.dyn(owner))
        nx = mp + '_wno'
        fb.op('JNull', reg=mv, offset=nx)
        mq = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=mq, src=mv)
        fb.op('JEq', a=mq, b=now_t, offset='wrmil')
        fb.label(nx)
    fb.op('JAlways', offset='nowr')
    fb.label('wrmil')
    _ride_free(fb, b, cx, owner, now_t, 'nowr')
    fb.op('Add', dst=ext, a=ext, b=b.const('i32', RIDE_ZONES))
    fb.label('nowr')
    # ring progress (Fremen / DeepDesert_Surounded_GainControl, Annex scan only): a village bordering an unowned deep
    # desert that one of our zones already borders is in reach. Vanilla counts the desert as foreign ground (zones to
    # our territory), but closing its ring makes it ours: the far side of a half-closed ring stayed out of the list
    # (user: reach doesn't account for the ring closure; Fremen's focus desert kept 3 neutral villages missing that
    # were never candidates, match 2026-10-04 20:2x, and Fremen expanded to Pel-anim instead)
    rzv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'ascan'), fb.dyn(owner))
    fb.op('JNull', reg=rzv, offset='rg_no')
    rzq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rzq, src=rzv)
    fb.op('JNotEq', a=rzq, b=now_t, offset='rg_no')
    rkd = b.field(owner, 'kind')
    fb.op('JNull', reg=rkd, offset='rg_atb')
    fb.op('JEq', a=b.call('String.__compare', rkd, fb.dyn(fb.string('Fremen'))), b=b.const('i32', 0), offset='rg_go')
    fb.label('rg_atb')
    rhas = cx.fn('ent.Object.hasAttribute')
    rhat = [a_.value for a_ in cx.code.types[rhas.type.value].definition.args]
    robj, rref, rfac = fb.reg(rhat[0]), fb.reg(rhat[2]), fb.reg(rhat[3])
    fb.op('Mov', dst=robj, src=owner)
    fb.op('Null', dst=rref)
    fb.op('Null', dst=rfac)
    rhr = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=rhr, fun=rhas.findex.value, arg0=robj, arg1=b.const('i32', DD_ATB), arg2=rref, arg3=rfac)
    fb.op('JFalse', cond=rhr, offset='rg_no')
    fb.label('rg_go')
    rz = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=rz, offset='rg_no')
    rzn = b.field(rz, 'neighbors')
    fb.op('JNull', reg=rzn, offset='rg_no')
    ri, rj = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ri, src=b.const('i32', 0))
    b.loop_head('rg_d')
    fb.op('JSGte', a=ri, b=b.field(rzn, 'length'), offset='rg_no')
    rdz = b.cast(b.call('hl.types.ArrayObj.getDyn', rzn, ri), 'ent.Zone')
    fb.op('Incr', dst=ri)
    fb.op('JNull', reg=rdz, offset='rg_d')
    fb.op('JFalse', cond=b.call('ent.Zone.isDeepDesert', rdz), offset='rg_d')
    fb.op('JNotNull', reg=b.field(rdz, 'owner'), offset='rg_d')
    rdn = b.field(rdz, 'neighbors')
    fb.op('JNull', reg=rdn, offset='rg_d')
    fb.op('Mov', dst=rj, src=b.const('i32', 0))
    b.loop_head('rg_e')
    fb.op('JSGte', a=rj, b=b.field(rdn, 'length'), offset='rg_d')
    rmz = b.cast(b.call('hl.types.ArrayObj.getDyn', rdn, rj), 'ent.Zone')
    fb.op('Incr', dst=rj)
    fb.op('JNull', reg=rmz, offset='rg_e')
    fb.op('JNotEq', a=b.field(rmz, 'owner'), b=owner, offset='rg_e')
    fb.op('Bool', dst=res, value=True)  # we already hold a village on this desert's ring
    fb.op('JAlways', offset='end')
    fb.label('rg_no')
    fb.op('JSLte', a=ext, b=b.const('i32', 0), offset='end')
    z = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=z, offset='end')
    gd = cx.fn('ent.Zone.getDistanceToPlayerTerritory')
    gdt = [a.value for a in cx.code.types[gd.type.value].definition.args]
    pf2, tr = fb.reg(gdt[1]), fb.reg(gdt[2])
    fb.op('Mov', dst=pf2, src=owner)
    _box_true(fb, cx, tr)  # considerAirfields is Null<Bool>: box it (a raw Bool there threw in the trap)
    zd = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=zd, fun=gd.findex.value, arg0=z, arg1=pf2, arg2=tr)
    mx = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=mx, src=b.field(0, 'maxSupplyDistZones'))
    fb.op('Add', dst=mx, a=mx, b=ext)
    fb.op('JSGt', a=zd, b=mx, offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    report['far-annex'] = _redirect(cx, 'logic.ai.AIMilitary.isInSupplyRange',
                                    ['logic.ai.$AIMilitary.getSiegeableVillages'], w, new_ids, 0, ('@ai',))
    # Annex scan marker: vanilla's getSiegeableVillages(out, k, faction, args) calls with k "Annex" (target choice in
    # tryAction / forceAction, the gauge's target test in increaseGauges, peaceful annex) set map `ascan`
    # faction -> now around the call, read by the supply-range wrapper above
    orig = cx.fn('logic.ai.$AIMilitary.getSiegeableVillages')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)  # reg-rebind: a separate builder function with its own fb
    g0 = fb.try_()
    fb.op('JNull', reg=1, offset='mk')
    fb.op('JNull', reg=2, offset='mk')
    # any siege kind from these callers: map `mscan` (a military target scan: the Supply Drop reach applies, not to
    # Underworld HQ placement or building scores, which call getSiegeableVillages too)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mscan'), fb.dyn(2), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='mk')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'ascan'), fb.dyn(2), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.label('mk')
    fb.end_try(g0)
    fb.op('CallN', dst=res, fun=orig.findex.value, args=list(range(len(args))))
    g1 = fb.try_()
    fb.op('JNull', reg=2, offset='um')
    nd = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nd)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'ascan'), fb.dyn(2), nd)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mscan'), fb.dyn(2), nd)
    fb.label('um')
    fb.end_try(g1)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    tid = orig.findex.value
    nr = 0
    for caller, want in (('logic.ai.AIMilitary.tryAction', 1), ('logic.ai.AIMilitary.forceAction', 1),
                         ('logic.ai.AIMilitary.increaseGauges', 0),  # 0: any number (one per gauge kind)
                         ('logic.ai.ResourceManager.checkPeacefulAnnexation', 1)):
        sites = [op for op in cx.fn(caller).ops if op.op.startswith('Call') and op.df.get('fun') is not None
                 and op.df['fun'].value == tid]
        if (want and len(sites) != want) or not sites:
            raise ValueError(f'annex-reach: expected {want} getSiegeableVillages calls in {caller}, found {len(sites)}')
        for op in sites:
            gate_site(cx, op, w, new_ids, 2, ())  # rules/vgate.py
        nr += len(sites)
    report['annex-reach'] = nr
    # aggressiveness gate (tryAnnexation only)
    orig = cx.fn('logic.ai.AIMilitary.get_aggressiveness')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary')], cx.t('f64'), fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('f64'))  # reg-rebind: a separate builder function with its own fb
    fb.op('Call1', dst=res, fun=orig.findex.value, arg0=0)
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    pa = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spa'), fb.dyn(fac))
    fb.op('JNull', reg=pa, offset='emg')
    ab = fb.reg(cx.t('bool'))
    fb.op('SafeCast', dst=ab, src=pa)
    fb.op('JTrue', cond=ab, offset='lift')
    fb.label('emg')
    plv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=plv, offset='end')
    pli = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=pli, src=plv)
    fb.op('JSLt', a=pli, b=b.const('i32', 1), offset='end')
    vtv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=vtv, offset='end')
    vt = b.cast(vtv, 'ent.Faction')
    fb.op('JNull', reg=vt, offset='end')
    tier = fb.reg(cx.t('i32'))
    emit_heg_emerg(fb, b, cx, _state(fb, b, cx), fac, vt, tier)
    fb.op('JSLte', a=tier, b=b.const('i32', 0), offset='end')
    fb.label('lift')
    fb.op('Mov', dst=res, src=b.const('f64', 100))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    report['press-aggr'] = _redirect(cx, 'logic.ai.AIMilitary.get_aggressiveness',
                                     ['logic.ai.AIMilitary.tryAnnexation'], w, new_ids, 0, ('controller', 'owner'))
    return report
