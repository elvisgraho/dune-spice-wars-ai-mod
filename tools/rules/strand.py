"""Strand: idle armies left on hostile land walk home (AI-POLICY §5a goal 1: armies never starve outside our land).

Vanilla has a gap: `checkPatrols` takes only idle armies at 100% life AND supply, and `checkUnits` sends Resupply only
below 90%. An idle army at 90-99% supply in a neutral or enemy zone gets no order and stands there draining supply
(3 full-health Fremen stood ~55 s next to Harkonnen's Dal-Al'tar after auto-fighting a raider, while a Harkonnen hunt
on them gathered).

Every START s per faction, after hunt and raid (they claim armies first): each of our armies in no order at all
(strand variant of aimod_free: any life / supply, a Patrol order counts as busy, never a harvester), not fighting,
with `Army.isInHostileZone` gets a vanilla-style Patrol (prio 0, "Move") to the nearest structure on our land, keyed
like safe-heal. Contested and crossed destinations carry penalties, overwhelming threats are skipped.
A cancelled Patrol falls back to a walk only if supply covers the terrain and reserve. When the army is
within AT_HOME_R the Patrol would end at once, so an army still losing supply
(outside the structure's supply radius, in the neighbouring zone) is moved straight into its safe position instead
(once per STRAND_NEAR_T s; logged near=move). Patrol armies stay free
for hunts, raids and sieges; once home the army is off hostile land, so it is never re-issued (no loop).
Logs `strand` (a army, s target, d distance). Fails safe: in a trap, nothing issued on error."""
from rules.common import (
    AF_NONE, AT_HOME_R, B, CROSS_R, DETOUR, DISCOVERY, FB, LOCAL, OWN_T, PATROL, PATROL_AT,
    P_IDLE, RALLY_MIN_H, REMOTE_D, RESUPPLY, SAFE_R, START, STRAND_NEAR_T, _af_spaced,
    _army_loop, _crosses, _global_map, _has_trait, _log_ev, _my_armies, _order_of, _ratio,
    _slot_test, _slot_test_units, _state, _throttle, _tick,
)
from rules.armyclaims import _campaign_owned, _pick_filter
from rules.bkcamp.vleg import P0_STAGE_MAP, P0_STAGE_TTL
from rules.vgate import gate_site
from rules.commands import (
    SHUTTLE_GUARD_D, _move_to, _moving_to_point, _patrol_to, _patrol_under_attack, _shuttle_invalid, _take_army,
)
from rules.travel import SH_WALK_MAX_D, nearest_airfield, require_walk_budget
from rules.shipbrain import ship_micro_block
from rules.objectivechain import emit_pchain_hold
from rules.factions.smugglers.operations import hold_for_extraction

PATROL_MAX_D = 450    # checkPatrols: drop units farther than this from the patrol target
SH_STEP_MAX_D = 350   # AirfieldRange hold: max distance to step into a live owned airfield
SH_STEP_T = 2         # s: throttle for AirfieldRange step-in Move
SH_AF_RETRY_T = 28    # s: bounded retry window for AirfieldRange hold
SH_CD_RETRY_T = 20    # s: bounded retry window for AbilityOnCooldown / IsInCombat hold
SH_RETRY_GAP = 5      # s: gap after which a fresh retry episode starts
SH_PREPARATION = 2    # AIOrder.phase: never unlink below Preparation (Waiting/Planning)


def _nearest_home(fb, b, cx, helpers, fac, a, ae, near, nd, no, u, strict=False, *, direct_near=False, check_walk=None):
    """The walk target of rsguard and leash: near (ent.Entity reg) = our structure nearest army a (ae: the same army
    as an ent.Entity reg), nd = its distance; jump to `no` when we own none. Skips one with no free cell beside it for the army (common._slot_test).
    Also skips one aimod_unsafe rates overwhelming and counts a contested one DETOUR farther, as the
    strand scan does (helpers['unsafe'], set by build_strand). strict: a contested one is skipped too (only a safe one
    is a candidate; rotate: a wave army at 35 % life that walks into a contested village dies there). u = unique label prefix.
    check_walk(site, distance, skip) may reject a candidate before it displaces the best reachable structure."""
    unsafe = helpers.get('unsafe')
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset=no)
    fb.op('Null', dst=near)
    fb.op('Mov', dst=nd, src=b.const('f64', 1 << 30))
    si, sd = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    if unsafe is not None:
        bk, key, lvl = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
        fb.op('Mov', dst=bk, src=b.const('f64', 1 << 30))
        nf, t_false = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('bool'))
        fb.op('Null', dst=nf)  # ownerless structure: judged for the army's owner
        fb.op('Bool', dst=t_false, value=False)
    b.loop_head(u + 's')
    fb.op('JSGte', a=si, b=b.field(ss, 'length'), offset=u + 'sd')
    if unsafe is None:
        se = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, si), 'ent.Entity')
    else:
        st = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, si), 'ent.Structure')
        se = fb.reg(cx.t('ent.Entity'))
    fb.op('Incr', dst=si)
    if unsafe is None:
        fb.op('JNull', reg=se, offset=u + 's')
    else:
        fb.op('JNull', reg=st, offset=u + 's')
        fb.op('Mov', dst=se, src=st)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset=u + 's')
    z = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=z, offset=u + 's')
    fb.op('JNotEq', a=b.field(z, 'owner'), b=fac, offset=u + 's')
    fb.op('Mov', dst=sd, src=b.call('ent.Entity.getDistTo', ae, se))
    if unsafe is None:
        fb.op('JSGte', a=sd, b=nd, offset=u + 's')
    else:
        fb.op('Mul', dst=key, a=sd, b=sd)
        fb.op('Call4', dst=lvl, fun=unsafe, arg0=st, arg1=a, arg2=t_false, arg3=nf)
        fb.op('JSGt', a=lvl, b=b.const('i32', 0 if strict else 2), offset=u + 's')  # strict: safe only; else skip truly unsafe (3), keep h==0 crossed (2) as fallback
        fb.op('JSLte', a=lvl, b=b.const('i32', 0), offset=u + 'f')
        if not strict:
            fb.op('JSGt', a=lvl, b=b.const('i32', 1), offset=u + 'cr')
        fb.op('Add', dst=key, a=key, b=b.const('f64', DETOUR * DETOUR))
        if not strict:
            from rules.heal.destinations import CROSS_PENALTY
            fb.op('JAlways', offset=u + 'f')
            fb.label(u + 'cr')
            fb.op('Add', dst=key, a=key, b=b.const('f64', CROSS_PENALTY))
        fb.label(u + 'f')
        fb.op('JSGte', a=key, b=bk, offset=u + 's')
    # only a candidate that would win is tested: no free cell beside it for this army (common._slot_test) means its
    # Move order is cancelled in Waiting (InvalidMoveSlots), so it isn't where the army walks to
    sns = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sns, value=False)
    if direct_near:
        # Strand uses a direct safe-position Move here, so no Patrol slot is needed.
        fb.op('JSLte', a=sd, b=b.const('f64', AT_HOME_R), offset=u + 'nt')
    # findPositions runs on an AIOrders (AIOrders.get_pathGrid = get_aiOwner().pathGrid), and the caller's reg 0 is not
    # one in the fight retreat's rotate (a Warzone: `trap` retreat.build_retreat `Null access .pathGrid` x7 / x3,
    # 2026-12-17): the faction's own. A faction without an AI controller has no slot search to ask: no verdict, taken
    sctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=sctl, offset=u + 'nt')
    saio = b.field(sctl, 'aiOrders')
    fb.op('JNull', reg=saio, offset=u + 'nt')
    _slot_test(fb, b, cx, b.field(a, 'posx'), b.field(a, 'posy'), se, sns, saio)
    fb.label(u + 'nt')
    fb.op('JTrue', cond=sns, offset=u + 's')
    if check_walk is not None:
        check_walk(se, sd, u + 's')
    if unsafe is not None:
        # A blocked candidate must not rule out a farther reachable refuge.
        fb.op('Mov', dst=bk, src=key)
    fb.op('Mov', dst=nd, src=sd)
    fb.op('Mov', dst=near, src=se)
    fb.op('JAlways', offset=u + 's')
    fb.label(u + 'sd')
    fb.op('JNull', reg=near, offset=no)


def build_strand(cx, helpers, idle, unsafe):
    """aimod_strand(mil, dt) (see module doc)."""
    helpers['unsafe'] = unsafe  # for _nearest_home (rsguard, leash: built after this)
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = b.field(_state(fb, b, cx), 'time')
    _tick(fb, b, cx, t, START, 'end')
    orders_obj = b.field(ctrl, 'aiOrders')
    orders = b.field(orders_obj, 'orders')
    fb.op('JNull', reg=orders, offset='end')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')
    i = fb.reg(cx.t('i32'))
    ok = fb.reg(cx.t('bool'))
    bd = fb.reg(cx.t('f64'))
    best = fb.reg(cx.t('ent.Entity'))

    a = _army_loop(fb, b, my_armies, mlen, i, 'army', 'end')
    fb.op('Call2', dst=ok, fun=idle, arg0=a, arg1=orders)
    fb.op('JFalse', cond=ok, offset='army')
    fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', a), offset='army')
    ship_micro_block(fb, b, cx, a, t, 'army')
    fb.op('JTrue', cond=b.call('ent.Unit.isFrigate', a), offset='army')
    fb.op('JTrue', cond=b.call('ent.Unit.isShip', a), offset='army')
    fb.op('JFalse', cond=b.call('ent.Unit.isFlying', a), offset='st_sup')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', a), offset='army')
    fb.label('st_sup')
    # a base-kill campaign army (armyclaims._campaign_owned, CLAIM_TTL) stays: a Raze cancelled in Waiting left Smugglers'
    # 15 armies orderless next to Arrakeen and this walked them home over the sand (user 2026-10-24: they stepped into
    # the deep desert, froze and retreated)
    _campaign_owned(fb, b, cx, a, t, 'army', 'nobc')
    fb.label('nobc')
    emit_pchain_hold(fb, b, cx, a, t, 'army')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', a), offset='army')
    fb.op('JFalse', cond=b.call('ent.Army.isInHostileZone', a), offset='army')
    hold_for_extraction(fb, b, cx, fac, t, a, 'army')
    _nearest_home(fb, b, cx, helpers, fac, a, a, best, bd, 'army', 'strand_home', direct_near=True)
    # already next to it (a zone border runs close to our village): a Patrol there ends at once and was re-issued
    # every scan. Its supply radius doesn't always cover the spot: Smugglers' 3 pillage armies stood 15-30 from
    # Allon on Devastated Sandnun losing supply (264 -> 230) for 25+ s; Atreides' A_Elite 19 from Ara-dud. So an army
    # there still losing supply is moved straight into the structure's safe position (our zone: no longer stranded,
    # no loop), at most once per STRAND_NEAR_T s
    fb.op('JSGt', a=bd, b=b.const('f64', AT_HOME_R), offset='patrol')
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', a), offset='army')
    fb.op('JAlways', offset='near_walk')
    fb.label('patrol')
    _moving_to_point(fb, b, cx, a, b.field(best, 'posx'), b.field(best, 'posy'), 8, 'army')
    _patrol_to(fb, b, cx, helpers, orders_obj, a, best, 'refused', check_slot=True)
    fb.op('Bool', dst=ok, value=True)
    fb.op('JAlways', offset='lg')
    fb.label('refused')
    fb.op('Bool', dst=ok, value=False)
    fb.label('lg')
    _log_ev(fb, b, cx, helpers, 'strand', [('f', fb.get(fac, 'kind')), ('a', a), ('s', best), ('d', bd), ('ok', ok)])
    fb.op('JTrue', cond=ok, offset='army')
    require_walk_budget(fb, b, cx, helpers, a, best, 'army')
    _move_to(fb, b, cx, a, b.field(best, 'posx'), b.field(best, 'posy'), fac)
    fb.op('JAlways', offset='army')
    fb.label('near_walk')
    _throttle(fb, b, cx, 'strandn', a, STRAND_NEAR_T, 'army')
    gsp = cx.fn('ent.Entity.getSafePosition')
    sp_args = [fb.reg(x.value) for x in cx.code.types[gsp.type.value].definition.args[1:]]
    for r_ in sp_args:
        fb.op('Null', dst=r_)
    pt = b.call('ent.Entity.getSafePosition', best, *sp_args)
    fb.op('JNull', reg=pt, offset='army')
    px, py = b.field(pt, 'x'), b.field(pt, 'y')
    _moving_to_point(fb, b, cx, a, px, py, 2, 'army')
    mok = _move_to(fb, b, cx, a, px, py, fac)
    _log_ev(fb, b, cx, helpers, 'strand', [('f', fb.get(fac, 'kind')), ('a', a), ('s', best), ('d', bd), ('ok', mok),
                                           ('near', 'move')])
    fb.op('JAlways', offset='army')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def build_patrol_gate(cx, helpers, hsafe, own, pw, new_ids):
    """Patrol gate: vanilla `checkPatrols` walks idle 100% armies to its best border village with no threat check.
    Harkonnen sent 4 armies (247k) to patrol Ara-Al'wan, 25 from the Fremen stack (450k+) pillaging Aeg-waz: they
    walked into it and were ground down (fight balance 0.07 -> 0, 31:30-33:10). The per-border call site (not the
    main-base one) goes through this wrapper: a Patrol is dropped when the hostile power at its village (undiscounted
    threat within SAFE_R, the heal / strand safety measure: armies rest there) exceeds OWN_T x (our armies there +
    the whole patrol group): the group couldn't hold it. A group that would win still reinforces a threatened border.
    Also dropped (why noaf): a remote village (airfield-steer's measure) with no Airfield of ours at it or within
    AF_SPACING while every army of the group is REMOTE_D or more away (not for AF_NONE factions): the walk crosses the
    map; its Airfield goes up first, then the patrol shuttles.
    First, armies already within PATROL_AT of the village leave the group (they are there; at a crater village vanilla
    re-sent the one on the rim every 8-10 s into the unreachable centre); an empty group isn't sent (why there).
    Claimed armies (a live claim above P_IDLE: a campaign muster / approach, a rally walk) leave the group first,
    at both call sites (the main-base one too: patrol-home). Dropped: the armies stay idle where they are (free for rally, hunts, sieges). Logs `patrol` (s, a first army,
    n armies, h, m, why threat / noaf) once per village per 30 s. Fails safe: in a trap, vanilla's order on error."""
    orig = cx.fn('logic.ai.AIOrders.addOrder')
    ids = {orig.findex.value, helpers.get('addOrder')}
    cp = cx.fn('logic.ai.AIMilitary.checkPatrols')
    sites = [op for op in cp.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value in ids]
    if len(sites) != 2:
        raise ValueError(f'patrol-gate: expected 2 addOrder calls in checkPatrols, found {len(sites)}')
    site = sites[1]  # the per-border loop (the first one sends everyone to the main base when no border exists)
    callee = site.df['fun'].value
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Null', dst=res)
    skip = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    idx = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=idx, value=1)
    fb.op('JNotEq', a=idx, b=b.const('i32', PATROL), offset='end')
    fb.op('JNull', reg=3, offset='end')
    fb.op('JNull', reg=4, offset='end')
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    # claimed armies (rules/tasks.py: a campaign muster / approach, a rally walk, ...) leave the group: a patrol asks
    # P_IDLE (user 2026-10-24: Smugglers hesitated, couldn't run with their army: checkPatrols re-sent the
    # approaching campaign armies home every 15-30 s)
    pga = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pga, src=b.const('f64', P_IDLE))
    _pick_filter(fb, b, cx, helpers, 3, pga, 'patrol', 'pg_cl')
    fb.label('pg_cl')
    fb.op('JSGt', a=b.field(3, 'length'), b=b.const('i32', 0), offset='pg_some')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='end')
    fb.label('pg_some')
    # Phase-0 forward-staged armies (bkcamp/vleg.py `p0stg`, P0_STAGE_TTL): exclude from vanilla checkPatrols so
    # forward-staged armies stay parked at Base #2 / forward hub instead of being shuttled back East to Base #1
    # (bkcamp, hunt, Defense, Annex, Resupply are unaffected because no P_RALLY claim is held)
    p0gw = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=p0gw, **{'global': cx.global_of('$Game')})
    fb.op('JNull', reg=p0gw, offset='p0s_d')
    p0gi = b.field(p0gw, 'inst')
    fb.op('JNull', reg=p0gi, offset='p0s_d')
    p0gs = b.field(p0gi, 'state')
    fb.op('JNull', reg=p0gs, offset='p0s_d')
    p0t = b.field(p0gs, 'time')
    p0m = _global_map(fb, b, cx, P0_STAGE_MAP)
    p0k = fb.reg(cx.t('i32'))
    p0q = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=p0k, src=b.field(3, 'length'))
    b.loop_head('p0s')
    fb.op('JSLte', a=p0k, b=b.const('i32', 0), offset='p0s_d')
    fb.op('Sub', dst=p0k, a=p0k, b=b.const('i32', 1))
    p0a = b.as_a(b.call('hl.types.ArrayObj.getDyn', 3, p0k), 'ent.Army', 'p0s')
    emit_pchain_hold(fb, b, cx, p0a, p0t, 'p0s_rm')
    p0v = b.call('haxe.ds.ObjectMap.get', p0m, fb.dyn(p0a))
    fb.op('JNull', reg=p0v, offset='p0s')
    fb.op('SafeCast', dst=p0q, src=p0v)
    fb.op('Sub', dst=p0q, a=p0t, b=p0q)
    fb.op('JSLt', a=p0q, b=b.const('f64', 0), offset='p0s')
    fb.op('JSGt', a=p0q, b=b.const('f64', P0_STAGE_TTL), offset='p0s')
    fb.label('p0s_rm')
    b.call('hl.types.ArrayObj.splice', 3, p0k, b.const('i32', 1))
    fb.op('JAlways', offset='p0s')
    fb.label('p0s_d')
    fb.op('JSGt', a=b.field(3, 'length'), b=b.const('i32', 0), offset='p0s_go')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='end')
    fb.label('p0s_go')
    # Always exclude Assassin units (`Assassin_Trait` or kind Assassin / Assassin_Resolution / Assassin_Conquest)
    # from `checkPatrols` so owned/pre-trained Assassins are never dragged into Patrol orders.
    ak = fb.reg(cx.t('i32'))
    azi = b.const('i32', 0)
    fb.op('Mov', dst=ak, src=b.field(3, 'length'))
    b.loop_head('asn_l')
    fb.op('JSLte', a=ak, b=azi, offset='asn_d')
    fb.op('Sub', dst=ak, a=ak, b=b.const('i32', 1))
    aa = b.as_a(b.call('hl.types.ArrayObj.getDyn', 3, ak), 'ent.Army', 'asn_l')
    _has_trait(fb, b, cx, aa, 'Assassin_Trait', 'asn_rm')
    akd = b.field(aa, 'kind')
    fb.op('JNull', reg=akd, offset='asn_l')
    for nm in ('Assassin', 'Assassin_Resolution', 'Assassin_Conquest'):
        fb.op('JEq', a=b.call('String.__compare', akd, fb.dyn(fb.string(nm))), b=azi, offset='asn_rm')
    fb.op('JAlways', offset='asn_l')
    fb.label('asn_rm')
    b.call('hl.types.ArrayObj.splice', 3, ak, b.const('i32', 1))
    fb.op('JAlways', offset='asn_l')
    fb.label('asn_d')
    fb.op('JSGt', a=b.field(3, 'length'), b=azi, offset='asn_go')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='end')
    fb.label('asn_go')
    # already there: an army within PATROL_AT or s.isInSupplyRange(a) is patrolling it; it leaves the group (crater
    # rim or developed village / Main Base whose supply radius finishes Patrol with immediate Success).
    ps_s = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=ps_s)
    ps_tmp = b.as_a(4, 'ent.Structure', 'pat_ns')
    fb.op('Mov', dst=ps_s, src=ps_tmp)
    fb.label('pat_ns')
    pk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pk, src=b.field(3, 'length'))
    b.loop_head('pat')
    fb.op('JSLte', a=pk, b=b.const('i32', 0), offset='pat_d')
    fb.op('Sub', dst=pk, a=pk, b=b.const('i32', 1))
    pae = b.as_a(b.call('hl.types.ArrayObj.getDyn', 3, pk), 'ent.Entity', 'pat')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', pae, 4), b=b.const('f64', PATROL_AT), offset='pat_rm')
    fb.op('JNull', reg=ps_s, offset='pat')
    fb.op('JFalse', cond=b.call('ent.Structure.isInSupplyRange', ps_s, pae), offset='pat')
    fb.label('pat_rm')
    b.call('hl.types.ArrayObj.splice', 3, pk, b.const('i32', 1))
    fb.op('JAlways', offset='pat')
    fb.label('pat_d')
    fb.op('JSGt', a=b.field(3, 'length'), b=b.const('i32', 0), offset='pat_go')
    fb.op('Bool', dst=skip, value=True)
    _throttle(fb, b, cx, 'patrol', 4, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'patrol', [('f', fb.get(fac, 'kind')), ('s', 4), ('why', 'there')])
    fb.op('JAlways', offset='end')
    fb.label('pat_go')
    # Skip Patrol on a structure under siege attack: vanilla checkOrderTerminations cancels Patrol(s) in Waiting.
    _patrol_under_attack(fb, b, cx, 4, 'pua_drop')
    fb.op('JAlways', offset='pua_ok')
    fb.label('pua_drop')
    fb.op('Bool', dst=skip, value=True)
    _throttle(fb, b, cx, 'patrol', 4, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'patrol', [('f', fb.get(fac, 'kind')), ('s', 4), ('why', 'siege')])
    fb.op('JAlways', offset='end')
    fb.label('pua_ok')
    # Skip Patrol into a zone under TInterdictionZone: Shuttle is blocked, _shuttle_unsafe_fn forbids Patrol Walk
    # downgrade, and sk_drop bails in Waiting -> immediate cancel-recreate loop every tick.
    tz = b.call('ent.Entity.get_zone', 4)
    fb.op('JNull', reg=tz, offset='iz_ok')
    _has_trait(fb, b, cx, tz, 'TInterdictionZone', 'iz_drop')
    fb.op('JAlways', offset='iz_ok')
    fb.label('iz_drop')
    fb.op('Bool', dst=skip, value=True)
    _throttle(fb, b, cx, 'patrol', 4, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'patrol', [('f', fb.get(fac, 'kind')), ('s', 4), ('why', 'interdict')])
    fb.op('JAlways', offset='end')
    fb.label('iz_ok')
    s = b.cast(4, 'ent.Structure')
    # Filter out units in an interdicted zone, farther than PATROL_MAX_D from tgt, or whose path crosses hostile
    # territory (aimod_unsafe >= 2): prevents TInterdictionZone Shuttle loops, cross-base Patrols through enemy
    # capitals, and whole-map foot runs to isolated forward bases. If 0 units remain, skip addOrder and return null.
    pwhy = fb.reg(cx.t('String'))
    fb.op('Mov', dst=pwhy, src=fb.string('far'))
    punsafe = helpers.get('unsafe')
    pf_false = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=pf_false, value=False)
    pfk, pflvl = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pfk, src=b.field(3, 'length'))
    b.loop_head('pf_l')
    fb.op('JSLte', a=pfk, b=b.const('i32', 0), offset='pf_d')
    fb.op('Sub', dst=pfk, a=pfk, b=b.const('i32', 1))
    pfa = b.as_a(b.call('hl.types.ArrayObj.getDyn', 3, pfk), 'ent.Army', 'pf_l')
    pfae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=pfae, src=pfa)
    uz = b.call('ent.Entity.get_zone', pfae)
    fb.op('JNull', reg=uz, offset='pf_dchk')
    _has_trait(fb, b, cx, uz, 'TInterdictionZone', 'pf_iz')
    fb.op('JAlways', offset='pf_dchk')
    fb.label('pf_iz')
    fb.op('Mov', dst=pwhy, src=fb.string('interdict'))
    fb.op('JAlways', offset='pf_rm')
    fb.label('pf_dchk')
    pfd = b.call('ent.Entity.getDistTo', pfae, 4)
    fb.op('JSLte', a=pfd, b=b.const('f64', PATROL_MAX_D), offset='pf_sh')
    fb.op('Mov', dst=pwhy, src=fb.string('far'))
    fb.op('JAlways', offset='pf_rm')
    fb.label('pf_sh')
    fb.op('JSLt', a=pfd, b=b.const('f64', SHUTTLE_GUARD_D), offset='pf_u')
    pfu = b.as_a(pfae, 'ent.Unit', 'pf_u')
    _shuttle_invalid(fb, b, cx, fac, pfu, 'pf_ns')
    fb.op('JAlways', offset='pf_u')
    fb.label('pf_ns')
    fb.op('Mov', dst=pwhy, src=fb.string('noshuttle'))
    fb.op('JAlways', offset='pf_rm')
    fb.label('pf_u')
    if punsafe is not None:
        fb.op('JNull', reg=s, offset='pf_l')
        fb.op('Call4', dst=pflvl, fun=punsafe, arg0=s, arg1=pfa, arg2=pf_false, arg3=fac)
        fb.op('JSLt', a=pflvl, b=b.const('i32', 2), offset='pf_l')
        fb.op('Mov', dst=pwhy, src=fb.string('unsafe'))
    else:
        fb.op('JAlways', offset='pf_l')
    fb.label('pf_rm')
    b.call('hl.types.ArrayObj.splice', 3, pfk, b.const('i32', 1))
    fb.op('JAlways', offset='pf_l')
    fb.label('pf_d')
    fb.op('JSGt', a=b.field(3, 'length'), b=b.const('i32', 0), offset='pf_go')
    fb.op('Bool', dst=skip, value=True)
    _throttle(fb, b, cx, 'patrol', 4, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'patrol', [('f', fb.get(fac, 'kind')), ('s', 4), ('why', pwhy)])
    fb.op('JAlways', offset='end')
    fb.label('pf_go')
    n = b.field(3, 'length')
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='end')
    # Multi-unit centroid slot check: vanilla fillMoveSteps cancels Patrol in Waiting (InvalidMoveSlots) if blocked.
    pns = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=pns, value=False)
    _slot_test_units(fb, b, cx, 3, 4, pns, 0)
    fb.op('JFalse', cond=pns, offset='psl_ok')
    fb.op('Bool', dst=skip, value=True)
    _throttle(fb, b, cx, 'patrol', 4, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'patrol', [('f', fb.get(fac, 'kind')), ('s', 4), ('why', 'noslot')])
    fb.op('JAlways', offset='end')
    fb.label('psl_ok')
    h, m, p = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    a0 = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=a0)
    why = fb.reg(cx.t('String'))
    fb.op('Mov', dst=why, src=fb.string('threat'))
    # When every remaining unit in the group is >= REMOTE_D away from target s, require a usable airfield at or near s
    # (never trust _base_dist(s) == 0 on isolated forward Imperial Bases). Not for factions without Airfields (AF_NONE).
    fkd = b.field(fac, 'kind')
    fb.op('JNull', reg=fkd, offset='pthr')
    for nm in AF_NONE:
        fb.op('JEq', a=b.call('String.__compare', fkd, fb.dyn(fb.string(nm))), b=b.const('i32', 0), offset='pthr')
    fb.op('JNull', reg=s, offset='pthr')
    ka = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ka, src=b.const('i32', 0))
    b.loop_head('pnr')
    fb.op('JSGte', a=ka, b=b.field(3, 'length'), offset='pfar')
    pa = b.cast(b.call('hl.types.ArrayObj.getDyn', 3, ka), 'ent.Army')
    fb.op('Incr', dst=ka)
    fb.op('JNull', reg=pa, offset='pnr')
    fb.op('JSLt', a=b.call('ent.Entity.getDistTo', pa, 4), b=b.const('f64', REMOTE_D), offset='pthr')  # near already
    fb.op('JAlways', offset='pnr')
    fb.label('pfar')
    # Built-in usable airfield on s itself (e.g. working Main Base)
    fb.op('JSLte', a=b.call('ent.Structure.getAirfieldRange', s), b=b.const('f64', 0), offset='paf_u')
    fb.op('JTrue', cond=b.call('ent.Entity.canUseAirfield', 4, fac), offset='pthr')
    fb.label('paf_u')
    gk = cx.fn('logic.Upgrades.getKind')
    gkn = []
    for t_ in [a.value for a in cx.code.types[gk.type.value].definition.args][2:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        gkn.append(r_)
    ku = fb.reg(cx.code.types[gk.type.value].definition.ret.value)
    airfield = fb.string('Airfield')
    sup = b.field(s, 'upgrades')
    fb.op('JNull', reg=sup, offset='paf_sp')
    fb.op('CallN', dst=ku, fun=gk.findex.value, args=[sup, airfield] + gkn)
    fb.op('JNotNull', reg=ku, offset='pthr')  # its own Airfield (built or going up)
    fb.label('paf_sp')
    fb.op('JTrue', cond=_af_spaced(fb, b, cx, s, 4, fac, airfield, gk, gkn, ku), offset='pthr')  # one nearby
    fb.op('Mov', dst=why, src=fb.string('noaf'))
    fb.op('Mov', dst=h, src=b.const('f64', 0))
    fb.op('Mov', dst=m, src=b.const('f64', 0))
    fb.op('JAlways', offset='pdrop')
    fb.label('pthr')
    rr = b.const('f64', SAFE_R)
    fb.op('Call3', dst=h, fun=hsafe, arg0=fac, arg1=4, arg2=rr)
    fb.op('JSLte', a=h, b=b.const('f64', 0), offset='end')
    na = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=na)
    fb.op('CallN', dst=m, fun=own, args=[fac, 4, rr, na])
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('grp')
    fb.op('JSGte', a=k, b=n, offset='grpd')
    a = b.cast(b.call('hl.types.ArrayObj.getDyn', 3, k), 'ent.Army')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=a, offset='grp')
    fb.op('Mov', dst=a0, src=a)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', a, 4), b=rr, offset='grp')  # already counted in own
    fb.op('Call1', dst=p, fun=pw, arg0=a)
    fb.op('Add', dst=m, a=m, b=p)
    fb.op('JAlways', offset='grp')
    fb.label('grpd')
    fb.op('Mul', dst=p, a=m, b=_ratio(fb, b, OWN_T))
    fb.op('JSLte', a=h, b=p, offset='end')
    fb.label('pdrop')
    fb.op('Bool', dst=skip, value=True)
    _throttle(fb, b, cx, 'patrol', s, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'patrol', [('f', fb.get(fac, 'kind')), ('s', s), ('a', a0), ('n', n), ('h', h),
                                           ('m', m), ('why', why)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('JTrue', cond=skip, offset='ret')
    fb.op('CallN', dst=res, fun=callee, args=list(range(len(args))))
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    # the other call (every idle army home to the main base when no border is scored): claimed armies stay out of it
    # too (Smugglers' 13 / 9 / 2 approaching campaign armies got a Patrol to Tuek every 15-30 s, match 2026-10-24 23:2x)
    site0 = sites[0]
    callee0 = site0.df['fun'].value
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res0 = fb.reg(ft.ret.value)
    fb.op('Null', dst=res0)
    skip0 = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip0, value=False)
    g0 = fb.try_()
    # never sent at all (user 2026-10-24: Smugglers' idle armies, 8-15 at a time, walked home to Tuek 7 x in 4 min
    # between raids that took them back out: a commute, not a defense): idle armies on our land stay where they are;
    # `strand` brings armies out of hostile zones to our nearest structure; per-border patrols (the other call) stay
    fb.op('Bool', dst=skip0, value=True)
    hfac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=hfac, offset='h_end')
    _throttle(fb, b, cx, 'patrolh', hfac, 60, 'h_end')
    _log_ev(fb, b, cx, helpers, 'patrol', [('f', fb.get(hfac, 'kind')), ('why', 'home'), ('n', b.field(3, 'length'))])
    fb.label('h_end')
    fb.end_try(g0)
    fb.op('JTrue', cond=skip0, offset='h_ret')
    fb.op('CallN', dst=res0, fun=callee0, args=list(range(len(args))))
    fb.label('h_ret')
    fb.op('Ret', ret=res0)
    w0 = fb.build()
    new_ids.add(w0)
    gate_site(cx, site0, w0, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    return {'patrol-gate': 1, 'patrol-home': 1}


def _shuttle_unsafe_fn(cx, helpers, new_ids):
    """Cached standalone HL helper: `(fac: ent.Faction, u: ent.Army, o: logic.ai.AIOrder, tx: f64, ty: f64) -> bool`.
    True when downgrading `u`'s refused Shuttle step to Walk toward `(tx, ty)` is unsafe:
    1) order `o` is `Patrol` or `Discovery`;
    2) straight distance `u -> (tx, ty)` exceeds `SH_WALK_MAX_D` (450u);
    3) `o.getTarget()` is an own/neutral structure with `aimod_unsafe(tgt, u, false, fac) >= 2`;
    4) segment `u -> (tx, ty)` crosses an at-war enemy Main Base (unconditionally, including inside `CROSS_R` when
       moving toward/past it) or a threatened at-war enemy structure (`threat >= RALLY_MIN_H`, excluding `o.getTarget()`).
    Shared by `build_shuttle_hold` (checkRegroupOrder) and `orders.build_term_probe` (`skeep`)."""
    fid = helpers.get('shuttle_unsafe')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('logic.ai.AIOrder'), cx.t('f64'), cx.t('f64')],
            cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    # 0. Non-deployed flying ships/frigates fly directly instead of using Airfield Shuttle
    fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', 1), offset='chk_ot')
    fb.op('JTrue', cond=b.call('ent.Unit.isShip', 1), offset='end')
    fb.op('JTrue', cond=b.call('ent.Unit.isFrigate', 1), offset='end')
    fb.label('chk_ot')
    # 1. Patrol / Discovery orders never downgrade a refused Shuttle to a foot walk
    ot = b.field(2, 'type')
    fb.op('JNull', reg=ot, offset='chk_d')
    oix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=oix, value=ot)
    fb.op('JEq', a=oix, b=b.const('i32', PATROL), offset='bad')
    fb.op('JEq', a=oix, b=b.const('i32', DISCOVERY), offset='bad')
    # 2. Distance u -> (tx, ty) > SH_WALK_MAX_D
    fb.label('chk_d')
    ux, uy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    dx, dy, d2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ux, src=b.field(1, 'posx'))
    fb.op('Mov', dst=uy, src=b.field(1, 'posy'))
    fb.op('Sub', dst=dx, a=3, b=ux)
    fb.op('Sub', dst=dy, a=4, b=uy)
    fb.op('Mul', dst=d2, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=d2, a=d2, b=dy)
    fb.op('JSGt', a=d2, b=b.const('f64', SH_WALK_MAX_D * SH_WALK_MAX_D), offset='bad')
    # 3. Own/neutral target structure rated aimod_unsafe >= 2
    tgt_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=tgt_e, src=b.call('logic.ai.AIOrder.getTarget', 2))
    fb.op('JNull', reg=tgt_e, offset='chk_cr')
    unsafe = helpers.get('unsafe')
    if unsafe is not None:
        tgt_s = b.as_a(tgt_e, 'ent.Structure', 'chk_cr')
        tow = b.call('ent.Entity.get_owner', tgt_e)
        fb.op('JNull', reg=tow, offset='su_un')
        fb.op('JNotEq', a=tow, b=0, offset='chk_cr')
        fb.label('su_un')
        t_false = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=t_false, value=False)
        ulvl = fb.reg(cx.t('i32'))
        fb.op('Call4', dst=ulvl, fun=unsafe, arg0=tgt_s, arg1=1, arg2=t_false, arg3=0)
        fb.op('JSGte', a=ulvl, b=b.const('i32', 2), offset='bad')
    # 4. Direct segment u -> (tx, ty) crosses an at-war enemy Main Base or threatened at-war structure
    fb.label('chk_cr')
    st = _state(fb, b, cx)
    xfs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=xfs, offset='end')
    xfi, xfn, xsi, xsn = (fb.reg(cx.t('i32')) for _ in range(4))
    xf = fb.reg(cx.t('ent.Faction'))
    ce = fb.reg(cx.t('ent.Entity'))
    is_mb = fb.reg(cx.t('bool'))
    px, py, cq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    dvx, dvy, dwx, dwy, ddt = (fb.reg(cx.t('f64')) for _ in range(5))
    cr, ch, loc_r = b.const('f64', CROSS_R), b.const('f64', RALLY_MIN_H), b.const('f64', LOCAL)
    threat = helpers.get('threat')
    fb.op('Mov', dst=xfn, src=b.field(xfs, 'length'))
    fb.op('Mov', dst=xfi, src=b.const('i32', 0))
    b.loop_head('su_f')
    fb.op('JSGte', a=xfi, b=xfn, offset='end')
    fb.op('Mov', dst=xf, src=b.cast(b.call('hl.types.ArrayObj.getDyn', xfs, xfi), 'ent.Faction'))
    fb.op('Incr', dst=xfi)
    fb.op('JNull', reg=xf, offset='su_f')
    fb.op('JEq', a=xf, b=0, offset='su_f')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, xf), offset='su_f')
    xss = b.cast(fb.get(xf, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=xss, offset='su_f')
    fb.op('Mov', dst=xsn, src=b.field(xss, 'length'))
    fb.op('Mov', dst=xsi, src=b.const('i32', 0))
    b.loop_head('su_s')
    fb.op('JSGte', a=xsi, b=xsn, offset='su_f')
    c = b.cast(b.call('hl.types.ArrayObj.getDyn', xss, xsi), 'ent.Structure')
    fb.op('Incr', dst=xsi)
    fb.op('JNull', reg=c, offset='su_s')
    fb.op('Mov', dst=is_mb, src=b.call('ent.Structure.get_isMainBase', c))
    fb.op('JTrue', cond=is_mb, offset='su_m')
    fb.op('JNull', reg=b.field(c, 'siege'), offset='su_s')
    fb.label('su_m')
    fb.op('Mov', dst=ce, src=c)
    fb.op('JEq', a=ce, b=tgt_e, offset='su_s')
    fb.op('Mov', dst=px, src=b.field(ce, 'posx'))
    fb.op('Mov', dst=py, src=b.field(ce, 'posy'))
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', 1, ce), b=cr, offset='su_cr')
    fb.op('JFalse', cond=is_mb, offset='su_s')
    fb.op('Sub', dst=dvx, a=3, b=ux)
    fb.op('Sub', dst=dvy, a=4, b=uy)
    fb.op('Sub', dst=dwx, a=px, b=ux)
    fb.op('Sub', dst=dwy, a=py, b=uy)
    fb.op('Mul', dst=ddt, a=dvx, b=dwx)
    fb.op('Mul', dst=dwy, a=dvy, b=dwy)
    fb.op('Add', dst=ddt, a=ddt, b=dwy)
    fb.op('JSLte', a=ddt, b=b.const('f64', 0), offset='su_s')
    fb.op('JAlways', offset='bad')
    fb.label('su_cr')
    _crosses(fb, b, cx, ux, uy, 3, 4, px, py, CROSS_R, 'su_h')
    fb.op('JAlways', offset='su_s')
    fb.label('su_h')
    fb.op('JTrue', cond=is_mb, offset='bad')
    if threat is not None:
        fb.op('Call3', dst=cq, fun=threat, arg0=0, arg1=ce, arg2=loc_r)
        fb.op('JSGte', a=cq, b=ch, offset='bad')
    fb.op('JAlways', offset='su_s')
    fb.label('bad')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    helpers['shuttle_unsafe'] = fid
    new_ids.add(fid)
    return fid


def build_shuttle_hold(cx, helpers, new_ids):
    """Prevent `AIOrders.checkRegroupOrder` from permanently downgrading a refused `Shuttle` step to `Walk`:
    - `Success`: clear retry timestamps, proceed to vanilla `useAbilityOn`.
    - `AirfieldRange`: step toward the nearest usable circle reachable within the remaining
      `SH_AF_RETRY_T` (28s), keeping the `SH_STEP_MAX_D` (350u) center-distance limit.
    - `AbilityOnCooldown` / `IsInCombat`: keep `step.mode = Shuttle` and wait up to `SH_CD_RETRY_T` (20s).
    - Hard refusal / timeout / no nearby airfield: if `_shuttle_unsafe_fn` is true (Patrol/Discovery, >450u, or crosses
      hostile territory), remove unit from order (`_take_army`) and skip both `useAbilityOn` and `unitPaths.set`; else
      allow vanilla `Walk` fallback.
    Wraps `canUseAbilityOn`, `useAbilityOn` (both gated via `vgate.gate_site` on `owner`), and the post-loop
    `ObjectMap.set` (`order.unitPaths.set`) in `checkRegroupOrder`."""
    cro = cx.fn('logic.ai.AIOrders.checkRegroupOrder')
    can_fn = cx.fn('logic.faction.AbilityManager.canUseAbilityOn')
    use_fn = cx.fn('logic.faction.AbilityManager.useAbilityOn')
    chk_fn = cx.fn('logic.faction.AbilityManager.checkUseAbilityOn')
    om_set = cx.fn('haxe.ds.ObjectMap.set')
    can_ft = cx.code.types[can_fn.type.value].definition
    use_ft = cx.code.types[use_fn.type.value].definition
    chk_ft = cx.code.types[chk_fn.type.value].definition
    set_ft = cx.code.types[om_set.type.value].definition
    can_args = [a.value for a in can_ft.args]
    chk_args = [a.value for a in chk_ft.args]
    if can_args != chk_args:
        raise ValueError(f'shuttle-hold: canUseAbilityOn args {can_args} != checkUseAbilityOn args {chk_args}')
    can_sites = [(i, op) for i, op in enumerate(cro.ops)
                 if op.op.startswith('Call') and op.df.get('fun') is not None
                 and op.df['fun'].value == can_fn.findex.value]
    use_sites = [(i, op) for i, op in enumerate(cro.ops)
                 if op.op.startswith('Call') and op.df.get('fun') is not None
                 and op.df['fun'].value == use_fn.findex.value]
    if len(can_sites) != 1 or len(use_sites) != 1:
        raise ValueError(f'shuttle-hold: expected 1 canUseAbilityOn & 1 useAbilityOn in checkRegroupOrder, '
                         f'found {len(can_sites)} & {len(use_sites)}')
    _, can_op = can_sites[0]
    use_i, use_op = use_sites[0]
    upset_sites = [op for i, op in enumerate(cro.ops) if i > use_i and op.op == 'Call3'
                   and op.df['fun'].value == om_set.findex.value]
    if len(upset_sites) != 1:
        raise ValueError(f'shuttle-hold: expected 1 post-use ObjectMap.set in checkRegroupOrder, '
                         f'found {len(upset_sites)}')
    upset_op = upset_sites[0]
    np_fn = cx.fn('logic.ai.AIOrder.nextPhase')
    ftypes = {f.findex.value: f.type.value for f in cx.code.functions}
    np_sites = [op for i, op in enumerate(cro.ops) if i > use_i and op.op == 'Call1'
                and ftypes.get(op.df['fun'].value) == np_fn.type.value]
    if len(np_sites) != 1:
        raise ValueError(f'shuttle-hold: expected 1 post-use nextPhase in checkRegroupOrder, found {len(np_sites)}')
    np_op = np_sites[0]
    sh_unsafe = _shuttle_unsafe_fn(cx, helpers, new_ids)
    names = [c.name.resolve(cx.code) for c in cx.code.types[chk_ft.ret.value].definition.constructs]
    r_ok = names.index('Success')
    r_af = names.index('AirfieldRange')
    r_cd = names.index('AbilityOnCooldown')
    r_cb = names.index('IsInCombat')

    # 1. Wrapper for canUseAbilityOn
    fb = FB(cx, can_args, can_ft.ret.value, fun_type=can_fn.type.value)
    b = B(fb)
    ret = fb.reg(can_ft.ret.value)
    fb.op('Bool', dst=ret, value=False)
    run_van = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=run_van, value=True)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('Shuttle'))), b=b.const('i32', 0), offset='end')
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    srcd = fb.get(2, 'src')
    fb.op('JNull', reg=srcd, offset='end')
    dt = b.cast(srcd, 'DisplayTarget')
    fb.op('JNull', reg=dt, offset='end')
    dix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=dix, value=dt)
    fb.op('JNotEq', a=dix, b=b.const('i32', 3), offset='end')  # DisplayTarget.Unit(u)
    su = fb.reg(cx.t('ent.Unit'))
    fb.op('EnumField', dst=su, value=dt, construct=3, field=0)
    fb.op('JNull', reg=su, offset='end')
    sa = b.as_a(su, 'ent.Army', 'end')
    ue = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ue, src=sa)
    pxd, pyd = fb.get(2, 'point', 'x'), fb.get(2, 'point', 'y')
    fb.op('JNull', reg=pxd, offset='end')
    fb.op('JNull', reg=pyd, offset='end')
    tx, ty = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=tx, src=pxd)
    fb.op('SafeCast', dst=ty, src=pyd)
    sad = fb.dyn(sa)
    m_ret = _global_map(fb, b, cx, 'shret')
    m_retz = _global_map(fb, b, cx, 'shretz')
    m_skip = _global_map(fb, b, cx, 'shskip')
    m_drop = _global_map(fb, b, cx, 'shdrop')
    # Non-deployed flying ships/frigates cannot use Airfield Shuttle: let vanilla downgrade Shuttle to Walk (direct flight).
    fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', su), offset='sh_chk')
    fb.op('JTrue', cond=b.call('ent.Unit.isShip', su), offset='allow_w')
    fb.op('JTrue', cond=b.call('ent.Unit.isFrigate', su), offset='allow_w')
    fb.label('sh_chk')
    res = fb.reg(chk_ft.ret.value)
    fb.op('CallN', dst=res, fun=chk_fn.findex.value, args=[0, 1, 2, 3, 4])
    rix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=rix, value=res)
    fb.op('JNotEq', a=rix, b=b.const('i32', r_ok), offset='not_ok')
    b.call('haxe.ds.ObjectMap.remove', m_ret, sad)
    b.call('haxe.ds.ObjectMap.remove', m_retz, sad)
    b.call('haxe.ds.ObjectMap.remove', m_skip, sad)
    b.call('haxe.ds.ObjectMap.remove', m_drop, sad)
    fb.op('Bool', dst=ret, value=True)
    fb.op('Bool', dst=run_van, value=False)
    fb.op('JAlways', offset='end')
    fb.label('not_ok')
    now, q, lim = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('JEq', a=rix, b=b.const('i32', r_af), offset='af_try')
    fb.op('JEq', a=rix, b=b.const('i32', r_cd), offset='cd_try')
    fb.op('JEq', a=rix, b=b.const('i32', r_cb), offset='cd_try')
    fb.op('JAlways', offset='hard')
    # AirfieldRange: step toward nearest live owned airfield within SH_STEP_MAX_D (if unit is outside airfield range)
    fb.label('af_try')
    fb.op('JTrue', cond=b.call('ent.Entity.isInAirfieldRange', ue), offset='hard')
    fb.op('Mov', dst=lim, src=b.const('f64', SH_AF_RETRY_T))
    # Track bounded retry episode
    lv = b.call('haxe.ds.ObjectMap.get', m_retz, sad)
    b.call('haxe.ds.ObjectMap.set', m_retz, sad, fb.dyn(now))
    fb.op('JNull', reg=lv, offset='af_fr')
    fb.op('SafeCast', dst=q, src=lv)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', SH_RETRY_GAP), offset='af_fr')
    fv = b.call('haxe.ds.ObjectMap.get', m_ret, sad)
    fb.op('JNotNull', reg=fv, offset='af_old')
    fb.label('af_fr')
    b.call('haxe.ds.ObjectMap.set', m_ret, sad, fb.dyn(now))
    fb.op('JAlways', offset='af_find')
    fb.label('af_old')
    fb.op('SafeCast', dst=q, src=fv)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSGt', a=q, b=lim, offset='hard')
    fb.op('Sub', dst=lim, a=lim, b=q)
    fb.label('af_find')
    # A retreat or worm dodge owns the walk. Keep the original timeout running.
    from rules.micro import FLEE_VILL_ARRIVE_R, skip_withdrawing
    skip_withdrawing(fb, b, cx, sa, now, 'hold')
    worm = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=worm, fun=helpers['wormonly'], arg0=ue)
    fb.op('JTrue', cond=worm, offset='hold')
    # Even a straight approach to the edge must fit the remaining retry window.
    speed_ref = fb.reg(cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value)
    fb.op('Null', dst=speed_ref)
    reach = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=reach, a=lim, b=b.call('ent.Unit.getSpeed', su, speed_ref))
    naf = nearest_airfield(fb, b, cx, fac, ue, 'hard', max_walk=reach,
                           closer_than=b.const('f64', SH_STEP_MAX_D + 0.001))
    _moving_to_point(fb, b, cx, sa, b.field(naf, 'posx'), b.field(naf, 'posy'), FLEE_VILL_ARRIVE_R, 'hold')
    _throttle(fb, b, cx, 'shstep', sa, SH_STEP_T, 'hold')
    _move_to(fb, b, cx, sa, b.field(naf, 'posx'), b.field(naf, 'posy'), fac, rejected='hold')
    fb.op('JAlways', offset='hold')
    # AbilityOnCooldown / IsInCombat: hold Shuttle up to SH_CD_RETRY_T
    fb.label('cd_try')
    fb.op('Mov', dst=lim, src=b.const('f64', SH_CD_RETRY_T))
    lv2 = b.call('haxe.ds.ObjectMap.get', m_retz, sad)
    b.call('haxe.ds.ObjectMap.set', m_retz, sad, fb.dyn(now))
    fb.op('JNull', reg=lv2, offset='cd_fr')
    fb.op('SafeCast', dst=q, src=lv2)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', SH_RETRY_GAP), offset='cd_fr')
    fv2 = b.call('haxe.ds.ObjectMap.get', m_ret, sad)
    fb.op('JNotNull', reg=fv2, offset='cd_old')
    fb.label('cd_fr')
    b.call('haxe.ds.ObjectMap.set', m_ret, sad, fb.dyn(now))
    fb.op('JAlways', offset='hold')
    fb.label('cd_old')
    fb.op('SafeCast', dst=q, src=fv2)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSGt', a=q, b=lim, offset='hard')
    fb.label('hold')
    b.call('haxe.ds.ObjectMap.set', m_skip, sad, fb.dyn(now))
    fb.op('Bool', dst=ret, value=True)
    fb.op('Bool', dst=run_van, value=False)
    _throttle(fb, b, cx, 'shholdl', sa, 10, 'end')
    _log_ev(fb, b, cx, helpers, 'shhold', [('f', fb.get(fac, 'kind')), ('a', ue), ('r', fb.dyn(res))])
    fb.op('JAlways', offset='end')
    # Hard refusal / timeout / no nearby airfield: drop unsafe/long walks, else allow vanilla Walk fallback
    fb.label('hard')
    b.call('haxe.ds.ObjectMap.remove', m_ret, sad)
    b.call('haxe.ds.ObjectMap.remove', m_retz, sad)
    so = fb.reg(cx.t('logic.ai.AIOrder'))
    _order_of(fb, b, cx, fac, ue, so, 'allow_w')
    fb.op('JSLt', a=b.field(so, 'phase'), b=b.const('i32', SH_PREPARATION), offset='allow_w')
    # Never strip an active Resupply (ot=4) order on shuttle refusal/timeout: cancelling freezes the unit in a 2s
    # re-issue/cancel loop; let vanilla downgrade the step to Walk so it walks home to refill.
    sot = b.field(so, 'type')
    fb.op('JNull', reg=sot, offset='h_chk')
    soix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=soix, value=sot)
    fb.op('JEq', a=soix, b=b.const('i32', RESUPPLY), offset='allow_w')
    fb.label('h_chk')
    bad = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=bad, fun=sh_unsafe, args=[fac, sa, so, tx, ty])
    fb.op('JFalse', cond=bad, offset='allow_w')
    _take_army(fb, b, cx, so, sa)
    b.call('haxe.ds.ObjectMap.set', m_drop, sad, fb.dyn(now))
    b.call('haxe.ds.ObjectMap.set', m_skip, sad, fb.dyn(now))
    fb.op('Bool', dst=ret, value=True)
    fb.op('Bool', dst=run_van, value=False)
    _throttle(fb, b, cx, 'shdropl', sa, 10, 'end')
    _log_ev(fb, b, cx, helpers, 'shdrop', [('f', fb.get(fac, 'kind')), ('a', ue), ('r', fb.dyn(res))])
    fb.op('JAlways', offset='end')
    fb.label('allow_w')
    b.call('haxe.ds.ObjectMap.remove', m_skip, sad)
    b.call('haxe.ds.ObjectMap.remove', m_drop, sad)
    fb.op('Bool', dst=ret, value=False)
    fb.op('Bool', dst=run_van, value=False)
    fb.label('end')
    fb.end_try(guard)
    fb.op('JFalse', cond=run_van, offset='ret')
    fb.op('CallN', dst=ret, fun=can_fn.findex.value, args=[0, 1, 2, 3, 4])
    fb.label('ret')
    fb.op('Ret', ret=ret)
    w_can = fb.build()
    gate_site(cx, can_op, w_can, new_ids, 0, ('owner',))
    new_ids.add(w_can)

    # 2. Wrapper for useAbilityOn: skip vanilla useAbilityOn when w_can held or dropped the unit
    fb2 = FB(cx, [a.value for a in use_ft.args], use_ft.ret.value, fun_type=use_fn.type.value)
    b2 = B(fb2)
    ures = fb2.reg(use_ft.ret.value)
    uskip = fb2.reg(cx.t('bool'))
    fb2.op('Bool', dst=uskip, value=False)
    g2 = fb2.try_()
    usrcd = fb2.get(2, 'src')
    fb2.op('JNull', reg=usrcd, offset='u_end')
    udt = b2.cast(usrcd, 'DisplayTarget')
    fb2.op('JNull', reg=udt, offset='u_end')
    udix = fb2.reg(cx.t('i32'))
    fb2.op('EnumIndex', dst=udix, value=udt)
    fb2.op('JNotEq', a=udix, b=b2.const('i32', 3), offset='u_end')
    usu = fb2.reg(cx.t('ent.Unit'))
    fb2.op('EnumField', dst=usu, value=udt, construct=3, field=0)
    fb2.op('JNull', reg=usu, offset='u_end')
    usa = b2.as_a(usu, 'ent.Army', 'u_end')
    um_skip = _global_map(fb2, b2, cx, 'shskip')
    usad = fb2.dyn(usa)
    fb2.op('JNull', reg=b2.call('haxe.ds.ObjectMap.get', um_skip, usad), offset='u_end')
    b2.call('haxe.ds.ObjectMap.remove', um_skip, usad)
    fb2.op('Bool', dst=uskip, value=True)
    fb2.label('u_end')
    fb2.end_try(g2)
    fb2.op('JFalse', cond=uskip, offset='u_van')
    fb2.op('MakeEnum', dst=ures, construct=r_ok, args=[])
    fb2.op('Ret', ret=ures)
    fb2.label('u_van')
    fb2.op('CallN', dst=ures, fun=use_fn.findex.value, args=[0, 1, 2, 3, 4])
    fb2.op('Ret', ret=ures)
    w_use = fb2.build()
    gate_site(cx, use_op, w_use, new_ids, 0, ('owner',))
    new_ids.add(w_use)

    # 3. Wrapper for post-loop ObjectMap.set(order.unitPaths, u, path): skip re-inserting a unit we just removed
    fb3 = FB(cx, [a.value for a in set_ft.args], set_ft.ret.value, fun_type=om_set.type.value)
    b3 = B(fb3)
    v3 = fb3.reg(set_ft.ret.value)
    sskip = fb3.reg(cx.t('bool'))
    fb3.op('Bool', dst=sskip, value=False)
    g3 = fb3.try_()
    fb3.op('JNull', reg=1, offset='s_end')
    sm_drop = _global_map(fb3, b3, cx, 'shdrop')
    fb3.op('JNull', reg=b3.call('haxe.ds.ObjectMap.get', sm_drop, 1), offset='s_end')
    b3.call('haxe.ds.ObjectMap.remove', sm_drop, 1)
    fb3.op('Bool', dst=sskip, value=True)
    fb3.label('s_end')
    fb3.end_try(g3)
    fb3.op('JTrue', cond=sskip, offset='s_ret')
    fb3.op('Call3', dst=v3, fun=om_set.findex.value, arg0=0, arg1=1, arg2=2)
    fb3.label('s_ret')
    fb3.op('Ret', ret=v3)
    w_upset = fb3.build()
    upset_op.df['fun'].value = w_upset
    new_ids.add(w_upset)

    # 4. Guard post-loop nextPhase(order): if _take_army stopped a 1-unit order (units.length == 0), skip nextPhase
    np_callee = np_op.df['fun'].value
    np_ft = cx.code.types[np_fn.type.value].definition
    fb4 = FB(cx, [a.value for a in np_ft.args], np_ft.ret.value, fun_type=np_fn.type.value)
    b4 = B(fb4)
    v4 = fb4.reg(np_ft.ret.value)
    np_go = fb4.reg(cx.t('bool'))
    fb4.op('Bool', dst=np_go, value=True)
    g4 = fb4.try_()
    fb4.op('JNull', reg=0, offset='np_skip')
    npu = b4.field(0, 'units')
    fb4.op('JNull', reg=npu, offset='np_skip')
    fb4.op('JSGt', a=b4.field(npu, 'length'), b=b4.const('i32', 0), offset='np_end')
    fb4.label('np_skip')
    fb4.op('Bool', dst=np_go, value=False)
    fb4.label('np_end')
    fb4.end_try(g4)
    fb4.op('JFalse', cond=np_go, offset='np_ret')
    fb4.op('Call1', dst=v4, fun=np_callee, arg0=0)
    fb4.label('np_ret')
    fb4.op('Ret', ret=v4)
    w_np = fb4.build()
    gate_site(cx, np_op, w_np, new_ids, 0, ('orders', 'controller', 'owner'))
    new_ids.add(w_np)
    return {'shuttle-hold': 1}


RESUP_INV_HP = 0.70   # units in Resupply below this lifeRatio are never stolen by Investigate
RESUP_INV_SUP = 0.65  # units in Resupply below this supply share are never stolen by Investigate


def _get_resup_healing_fn(cx, new_ids):
    """Cached HL helper `(ent.Faction, ent.Army) -> bool`: True iff army `a` is currently in an active `Resupply`
    order and still below healthy HP (`RESUP_INV_HP`) or supply (`RESUP_INV_SUP`), so `Investigate` will not strip it."""
    fid = cx.__dict__.get('_aimod_resup_heal')
    if fid is not None:
        new_ids.add(fid)
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=1)
    ord_r = fb.reg(cx.t('logic.ai.AIOrder'))
    oix = fb.reg(cx.t('i32'))
    _order_of(fb, b, cx, 0, ae, ord_r, 'end')
    ot = b.field(ord_r, 'type')
    fb.op('JNull', reg=ot, offset='end')
    fb.op('EnumIndex', dst=oix, value=ot)
    fb.op('JNotEq', a=oix, b=b.const('i32', RESUPPLY), offset='end')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ae), b=_ratio(fb, b, RESUP_INV_HP), offset='yes')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', 1), offset='end')
    ms = b.call('ent.Army.get_maxSupply', 1)
    fb.op('JSLte', a=ms, b=b.const('f64', 0), offset='end')
    sr = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=sr, a=b.call('ent.Army.get_supply', 1), b=ms)
    fb.op('JSGte', a=sr, b=_ratio(fb, b, RESUP_INV_SUP), offset='end')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_aimod_resup_heal'] = fid
    new_ids.add(fid)
    return fid


def _inv_resup_getunits_wrapper(cx, helpers, ft, fun_type, inner, rh_fn):
    """Wrap `Spying.checkInvestigateVillages`'s `AIUnits.getUnits` call to drop armies actively refilling/healing in
    `Resupply` so vanilla immediately picks the next healthy unit instead of stealing from `Resupply(1,1)`."""
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=fun_type)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Call2', dst=res, fun=inner, arg0=0, arg1=1)
    guard = fb.try_()
    zi, one = b.const('i32', 0), b.const('i32', 1)
    fb.op('JNull', reg=res, offset='end')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='end')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    i, hit = fb.reg(cx.t('i32')), fb.reg(cx.t('bool'))
    fb.op('Mov', dst=i, src=b.field(res, 'length'))
    b.loop_head('rl')
    fb.op('JSLte', a=i, b=zi, offset='end')
    fb.op('Sub', dst=i, a=i, b=one)
    a = b.as_a(b.call('hl.types.ArrayObj.getDyn', res, i), 'ent.Army', 'rl')
    fb.op('Call2', dst=hit, fun=rh_fn, arg0=fac, arg1=a)
    fb.op('JFalse', cond=hit, offset='rl')
    b.call('hl.types.ArrayObj.splice', res, i, one)
    _throttle(fb, b, cx, 'invrs', a, 15, 'rl')
    _log_ev(fb, b, cx, helpers, 'invrs', [('f', fb.get(fac, 'kind')), ('a', a), ('src', 'pick')])
    fb.op('JAlways', offset='rl')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_inv_resup_add(cx, helpers, new_ids, inv_i):
    """Wrap `AIOrders.addOrder` at every `Investigate` dispatch site (both vanilla `Spying.checkInvestigateVillages`
    and `opsbrain/assassin.py:_build_inv_dispatch`): strip armies actively refilling/healing in `Resupply`."""
    add = cx.fn('logic.ai.AIOrders.addOrder')
    ids = {add.findex.value, helpers.get('addOrder', add.findex.value)}
    otype_t = cx.t('logic.ai.AIOrderType')
    rh_fn = _get_resup_healing_fn(cx, new_ids)
    at = cx.code.types[add.type.value].definition
    callers = [cx.fn('logic.ai.Spying.checkInvestigateVillages')]
    for f in cx.code.functions:
        if f.findex.value in new_ids and any(
            op.op == 'MakeEnum' and f.regs[op.df['dst'].value].value == otype_t and op.df['construct'].value == inv_i
            for op in f.ops
        ):
            callers.append(f)
    wrappers, n = {}, 0
    for fn in callers:
        for op in fn.ops:
            if not (op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value in ids):
                continue
            inner = op.df['fun'].value
            if inner not in wrappers:
                fb = FB(cx, [a.value for a in at.args], at.ret.value, fun_type=add.type.value)
                b = B(fb)
                res = fb.reg(at.ret.value)
                fb.op('Null', dst=res)
                skip = fb.reg(cx.t('bool'))
                fb.op('Bool', dst=skip, value=False)
                guard = fb.try_()
                zi, one = b.const('i32', 0), b.const('i32', 1)
                fb.op('JNull', reg=1, offset='go')
                ix = fb.reg(cx.t('i32'))
                fb.op('EnumIndex', dst=ix, value=1)
                fb.op('JNotEq', a=ix, b=b.const('i32', inv_i), offset='go')
                fb.op('JNull', reg=3, offset='go')
                ctrl = b.field(0, 'controller')
                fb.op('JNull', reg=ctrl, offset='go')
                fac = b.field(ctrl, 'owner')
                fb.op('JNull', reg=fac, offset='go')
                i, hit = fb.reg(cx.t('i32')), fb.reg(cx.t('bool'))
                inv_tz = fb.reg(cx.t('ent.Zone'))
                fb.op('Null', dst=inv_tz)
                inv_tiz = fb.reg(cx.t('bool'))
                fb.op('Bool', dst=inv_tiz, value=False)
                fb.op('JNull', reg=4, offset='al_izd')
                fb.op('Mov', dst=inv_tz, src=b.call('ent.Entity.get_zone', 4))
                fb.op('JNull', reg=inv_tz, offset='al_izd')
                _has_trait(fb, b, cx, inv_tz, 'TInterdictionZone', 'al_izy')
                fb.op('JAlways', offset='al_izd')
                fb.label('al_izy')
                fb.op('Bool', dst=inv_tiz, value=True)
                fb.label('al_izd')
                fb.op('Mov', dst=i, src=b.field(3, 'length'))
                b.loop_head('al')
                fb.op('JSLte', a=i, b=zi, offset='ad')
                fb.op('Sub', dst=i, a=i, b=one)
                a = b.as_a(b.call('hl.types.ArrayObj.getDyn', 3, i), 'ent.Army', 'al')
                fb.op('Call2', dst=hit, fun=rh_fn, arg0=fac, arg1=a)
                fb.op('JFalse', cond=hit, offset='al_iz')
                b.call('hl.types.ArrayObj.splice', 3, i, one)
                _throttle(fb, b, cx, 'invrs', a, 15, 'al')
                _log_ev(fb, b, cx, helpers, 'invrs', [('f', fb.get(fac, 'kind')), ('a', a), ('src', 'add')])
                fb.op('JAlways', offset='al')
                fb.label('al_iz')
                fb.op('JNull', reg=4, offset='al')
                ae_i = fb.reg(cx.t('ent.Entity'))
                fb.op('Mov', dst=ae_i, src=a)
                fb.op('JSLt', a=b.call('ent.Entity.getDistTo', ae_i, 4), b=b.const('f64', SHUTTLE_GUARD_D), offset='al')
                inv_uz = b.call('ent.Entity.get_zone', ae_i)
                fb.op('JEq', a=inv_uz, b=inv_tz, offset='al')
                fb.op('JTrue', cond=inv_tiz, offset='al_izrm')
                fb.op('JNull', reg=inv_uz, offset='al')
                _has_trait(fb, b, cx, inv_uz, 'TInterdictionZone', 'al_izrm')
                fb.op('JAlways', offset='al')
                fb.label('al_izrm')
                b.call('hl.types.ArrayObj.splice', 3, i, one)
                fb.op('JAlways', offset='al')
                fb.label('ad')
                fb.op('JSGt', a=b.field(3, 'length'), b=zi, offset='go')
                fb.op('Bool', dst=skip, value=True)
                fb.label('go')
                fb.end_try(guard)
                fb.op('JTrue', cond=skip, offset='end')
                fb.op('CallN', dst=res, fun=inner, args=list(range(len(at.args))))
                fb.label('end')
                fb.op('Ret', ret=res)
                w = fb.build()
                new_ids.add(w)
                wrappers[inner] = w
            gate_site(cx, op, wrappers[inner], new_ids, 0, ('controller', 'owner'))
            n += 1
    return {'inv-resup-guard': n}
