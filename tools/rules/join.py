"""Siege force: `siege-join` (vanilla pickUnits sizing: nearest idle armies join until JOIN_TO x the defense,
sietch / renegade floors, ground pick) and `siege-engage` (our siege orders leave Regroup once the armies near the
target pass enter)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site
from rules import bkstate as bks
from rules.armyclaims import _bk_target
from rules.joint import joint_launch
from rules.siegeforecast import emit_fc_bar, NEUTRAL_FC_T
from rules.commands import _order_change
from rules.forecast import (FC_PEND, FC_STAGE_GATE, FC_STAGE_SEL, emit_fc_pop_pending, emit_fc_set_pending)
from rules.intel import _ghost, _seen_map
from rules.world import _approaching, _raider_vs


JOIN_FC_T = NEUTRAL_FC_T  # s: a siege's forecast window (the walk in, the militia fight, the start of the capture) for every target the
                # launch gate 1d doesn't judge (neutral village, sietch, renegade base, main base) and the task board's
                # forecast; an owned village is sized over the gate's own window (rules/siege.py siege_window, map `sfw`)
OPEN_VSUP_K = 0.85  # supply cap factor for opening expansion (<= 2 structs) or neutral 1-hop Annex (up from SD_VAN_K 0.70):
                    # covers Corrino's adjacent opening village (cst 107..115 vs 150 x 0.85 = 127.5), leaving 35-43 supply + resupply
NEUTRAL_THREAT_R = 220  # u: enemy-army threat radius on a neutral village (within 220u, inside its zone, or moving with path end <= 220u within HORIZON)


def _build_neutral_vil_threat(cx, pw):
    """aimod_nvil_threat(fac, tgt, r) -> FoW-safe hostile army power threatening a neutral village `tgt`:
    counts only hostile armies within `r` of `tgt` (NEUTRAL_THREAT_R = 220u), inside `tgt`'s zone, or
    actively moving to arrive within `r` inside HORIZON (path end <= r). Distant border armies standing
    350u+ away across the border are NOT summed into neutral village H (owned villages keep full forecast)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')], cx.t('f64'))
    b = B(fb)
    tot = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tot, src=b.const('f64', 0))
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    state = _state(fb, b, cx)
    armies = b.field(state, 'armies')
    fb.op('JNull', reg=armies, offset='end')
    alen = b.field(armies, 'length')
    tz = b.call('ent.Entity.get_zone', 1)
    horizon, zero = b.const('f64', HORIZON), b.const('f64', 0)
    i = fb.reg(cx.t('i32'))
    d, eta, p = (fb.reg(cx.t('f64')) for _ in range(3))
    ref_t = cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value
    noref = fb.reg(ref_t)
    fb.op('Null', dst=noref)
    mp = _seen_map(fb, b, cx, 0)
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(state, 'time'))
    qx, qy = b.field(1, 'posx'), b.field(1, 'posy')
    lxo = fb.reg(cx.t('ent.Faction'))
    lwar = fb.reg(cx.t('bool'))
    fb.op('Null', dst=lxo)
    fb.op('Bool', dst=lwar, value=False)
    x = _army_loop(fb, b, armies, alen, i, 'loop', 'end', transported=True)
    fb.op('JNotNull', reg=b.field(x, 'harvestComponent'), offset='loop')
    xo = b.call('ent.Entity.get_owner', x)
    fb.op('JNotNull', reg=xo, offset='owned')
    _raider_vs(fb, b, x, 0, 'rvis', 'loop')
    fb.label('rvis')
    gp0 = _ghost(fb, b, cx, 0, mp, now, x, 'live', 'loop', qx, qy, 2, busy=True)
    fb.op('Add', dst=tot, a=tot, b=gp0)
    fb.op('JAlways', offset='loop')
    fb.label('owned')
    fb.op('JEq', a=xo, b=0, offset='loop')
    fb.op('JNotEq', a=xo, b=lxo, offset='wc')
    fb.op('JTrue', cond=lwar, offset='wo')
    fb.op('JAlways', offset='loop')
    fb.label('wc')
    fb.op('Mov', dst=lxo, src=xo)
    fb.op('Mov', dst=lwar, src=b.call('logic.state.State.areAtWar', state, 0, xo))
    fb.op('JFalse', cond=lwar, offset='loop')
    fb.label('wo')
    gp1 = _ghost(fb, b, cx, 0, mp, now, x, 'live', 'loop', qx, qy, 2, busy=True)
    fb.op('Add', dst=tot, a=tot, b=gp1)
    fb.op('JAlways', offset='loop')
    fb.label('live')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', x, 1))
    fb.op('JSLte', a=d, b=2, offset='count')
    fb.op('JNull', reg=tz, offset='chk_mv')
    fb.op('JEq', a=b.call('ent.Entity.get_zone', x), b=tz, offset='count')
    fb.label('chk_mv')
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', x), offset='loop')
    spd = b.call('ent.Unit.getSpeed', x, noref)
    fb.op('JSLte', a=spd, b=zero, offset='loop')
    fb.op('Sub', dst=eta, a=d, b=2)
    fb.op('SDiv', dst=eta, a=eta, b=spd)
    fb.op('JSGt', a=eta, b=horizon, offset='loop')
    _approaching(fb, b, cx, x, 1, d, 'loop', r=2)
    fb.label('count')
    occ = b.field(x, 'occupiedStructure')
    fb.op('JNull', reg=occ, offset='full')
    oe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=oe, src=occ)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', oe), b=xo, offset='full')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', oe, 1), b=b.const('f64', BUSY_R), offset='full')
    fb.op('Call1', dst=p, fun=pw, arg0=x)
    fb.op('Mul', dst=p, a=p, b=_ratio(fb, b, OCC_W))
    fb.op('Add', dst=tot, a=tot, b=p)
    fb.op('JAlways', offset='loop')
    fb.label('full')
    fb.op('Call1', dst=p, fun=pw, arg0=x)
    fb.op('Add', dst=tot, a=tot, b=p)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    fb.op('Ret', ret=tot)
    return fb.build()


def _tighten_neutral_h(fb, b, cx, nt_fn, fac, s, st, h, tfw=None):
    """For a neutral village (`owner == null`, `st.isVillage()`), replace `h` (forecast's `fct`: 540u threat + cover + militia)
    with tightened local neutral-village threat (`nt_fn` within NEUTRAL_THREAT_R / same zone) + `fcp_c` + `fcp_m`.
    Enemy-owned villages, sietches, renegade bases and main bases keep the full forecast `h` intact."""
    u = _uid('nvh')
    if tfw is not None:
        fb.op('JNotNull', reg=tfw, offset=u)
    fb.op('JNull', reg=st, offset=u)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', s), offset=u)
    fb.op('JFalse', cond=b.call('ent.Structure.isVillage', st), offset=u)
    nt, nc, nm = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Call3', dst=nt, fun=nt_fn, arg0=fac, arg1=s, arg2=b.const('f64', NEUTRAL_THREAT_R))
    fb.op('Mov', dst=nc, src=b.const('f64', 0))
    _map_val(fb, b, cx, _global_map(fb, b, cx, 'fcp_c'), fac, u + 'c', dst=nc)
    fb.label(u + 'c')
    fb.op('Mov', dst=nm, src=b.const('f64', 0))
    _map_val(fb, b, cx, _global_map(fb, b, cx, 'fcp_m'), fac, u + 'm', dst=nm)
    fb.label(u + 'm')
    fb.op('Add', dst=h, a=nt, b=nc)
    fb.op('Add', dst=h, a=h, b=nm)
    fb.label(u)


def _is_open_expand(fb, b, cx, fac, target_ent):
    """Bool reg: True during opening expansion (`fac.structures.array.length <= 2`: main base + at most 1 village)
    OR when `target_ent` is a neutral village 1 hop (adjacent zone) from a zone owned by `fac`."""
    u = _uid('opx')
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    fb.op('JNull', reg=fac, offset=u + 'd')
    sa = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sa, offset=u + 'n1')
    fb.op('JSGt', a=b.field(sa, 'length'), b=b.const('i32', 2), offset=u + 'n1')
    fb.op('Bool', dst=out, value=True)
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'n1')
    fb.op('JNull', reg=target_ent, offset=u + 'd')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', target_ent), offset=u + 'd')
    tst = b.as_a(target_ent, 'ent.Structure', u + 'd')
    fb.op('JFalse', cond=b.call('ent.Structure.isVillage', tst), offset=u + 'd')
    tz = b.call('ent.Entity.get_zone', target_ent)
    fb.op('JNull', reg=tz, offset=u + 'd')
    nbrs = b.field(tz, 'neighbors')
    fb.op('JNull', reg=nbrs, offset=u + 'd')
    ni = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ni, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=ni, b=b.field(nbrs, 'length'), offset=u + 'd')
    nzd = b.call('hl.types.ArrayObj.getDyn', nbrs, ni)
    fb.op('Incr', dst=ni)
    fb.op('JNull', reg=nzd, offset=u + 'l')
    nz = b.as_a(nzd, 'ent.Zone', u + 'l')
    fb.op('JNotEq', a=b.field(nz, 'owner'), b=fac, offset=u + 'l')
    fb.op('Bool', dst=out, value=True)
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'd')
    return out


def _open_vsup_pass(fb, b, cx, is_open, army, pass_lbl):
    """When `is_open` holds and `vsupd` rejected `army`, allow the walk if its priced cost (`vsq[army]`) fits
    within `OPEN_VSUP_K x supply` (0.85 vs vanilla's SD_VAN_K 0.70)."""
    u = _uid('ovp')
    fb.op('JFalse', cond=is_open, offset=u + 'd')
    ov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'vsq'), fb.dyn(army))
    fb.op('JNull', reg=ov, offset=u + 'd')
    oc, ocap = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=oc, src=ov)
    fb.op('Mul', dst=ocap, a=b.call('ent.Army.get_supply', army), b=_ratio(fb, b, OPEN_VSUP_K))
    fb.op('JSLte', a=oc, b=ocap, offset=pass_lbl)
    fb.label(u + 'd')


def build_join(cx, helpers, supok, land, pw, threat, cover, militia, terrain, new_ids, neutral, sqr):
    """Siege launch sizing: the pickUnits call(s) in tryArmyAction (every vanilla siege launch after the gate).
    Vanilla requires balance 1.0 flat for a neutral target and adds idle armies closest-first only until it is
    reached, so a village gets 2 armies while more sit idle next to it: the militia fight drags on (~50 s), drains
    supply the whole time and can kill one of the two (Fremen on Ashdak, 3 attempts, 18 bunker redirects, none taken).
    0. vanilla's candidates (consideredUnits) lose armies on a Discovery trip farther than JOIN_R from the target and,
       unless a free Supply Drop is held, armies whose walk there fails vanilla's siege supply check (SUP_U x distance
       > SD_VAN_K x supply: one such army cancels the whole order with InsufficientSupply; log `trippick`);
    1. owned target (targetFaction set): requiredPowerBalance raised to OWNED_REQ; neutral target (targetFaction null): raised to NEUTRAL_REQ, except in the opening (we own
       fewer than EARLY_VILLAGES villages: vanilla's EARLY_REQ, so the starting armies take the first villages); a
       sietch or a renegade base: ENTER;
    3. a sietch / renegade base: fewer than SIETCH_ARMIES / RENEGADE_ARMIES armies (its garrison) -> empty pick,
       logs `sfloor`; a simulated pick only when we own fewer armies than that (vanilla then recruits instead of
       waiting);
    2. after the pick (and until aimod_sqr vs its militia reaches SQ_MIN), the nearest other considered armies (vanilla getUnits idle list: life/supply >= 90%, not in
       an order of the action's priority or higher, so Discovery/Patrol armies are taken as vanilla does) within
       JOIN_R of the target with supok(a, land(target), SUP_ENTER) and a walk there within vanilla's siege supply check
       (SUP_U x distance <= SD_VAN_K x supply) are appended one by one until our power there
       (+ our turret cover x OWN_COVER_ATK; a sietch / renegade base: armies only, terrain 1) reaches JOIN_TO x (the battle forecast's
       their side at the target within JOIN_FC_T, or an owned village's gate window (siege_window) + neutral raiders at it) / terrain
       (a sietch / renegade base: and the army floor of 3.):
       a short militia fight, while the rest stays free for parallel captures (joining everyone sent 8 armies to a
       33k militia at match start and made captures sequential).
    2a. a neutral village still below the launch bar x its side after that (step 4's test; the bar the gate judges an owned village
       at, SIEGE_FC_ENTER, SIEGE_FC_FINISH for the finishing Annex: emit_fc_bar): the same loop at any distance, to that bar only; its candidates already passed step 0's supply check (the engine's own, the walk fails it for armies ~350 away at supply 240);
    2b. an owned village the launch gate passed (maps `sfp` / `sfb`, rules/siege.py 1d): the nearest armies of the gate's pool (any
       distance, rules/fieldable.py) not yet in the pick are added until our power x terrain + the joint press reaches the gate's bar x their side; the pool spent below it -> empty pick, `sweak` (the order fields what the gate judged; no JOIN_R: vanilla has none);
    4. a sietch / renegade base still below ENTER x that side / terrain after joining (our measure; vanilla's own
       estimate passes picks ours puts at 1.4) -> empty pick, logs `sweak` (vanilla: NotEnoughArmies / recruits).
    Simulated picks (simulatePendingArmies: counts armies in recruitment) pass through unchanged. Logs `join` when
    armies were added (H, M = the power after joining). Original result on any error."""
    pick = cx.fn('logic.ai.AIUnits.pickUnits')
    taa = cx.fn('logic.ai.AIMilitary.tryArmyAction')
    ftypes = {f.findex.value: f.type.value for f in cx.code.functions}
    sites = [op for op in taa.ops if op.op == 'Call2' and ftypes.get(op.df['fun'].value) == pick.type.value]
    if len(sites) != 3:
        raise ValueError(f'siege-join: expected 3 pickUnits calls in tryArmyAction, found {len(sites)}')
    inner = {op.df['fun'].value for op in sites}
    if len(inner) != 1:
        raise ValueError(f'siege-join: pickUnits call sites differ ({inner})')
    inner = inner.pop()  # the logging wrapper when installed (same signature)
    nt_fn = _build_neutral_vil_threat(cx, pw)
    new_ids.add(nt_fn)
    helpers['nvil_threat'] = nt_fn
    helpers['pw'] = pw
    helpers['terrain'] = terrain
    helpers['neutral'] = neutral
    ft = cx.code.types[pick.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=pick.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    req = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=req, src=b.const('f64', 0))
    sim = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sim, value=False)
    # 1. required ratio for neutral targets
    guard = fb.try_()
    sp, _ = _vfield(fb, b, 1, 'simulatePendingArmies')
    fb.op('JNull', reg=sp, offset='nosim')
    fb.op('SafeCast', dst=sim, src=sp)
    fb.label('nosim')
    fb.op('JTrue', cond=sim, offset='req_done')
    enter = _ratio(fb, b, NEUTRAL_REQ)
    # opening: fewer than EARLY_VILLAGES villages -> vanilla's EARLY_REQ (the first captures with the starting armies)
    owner = b.call('logic.ai.AIModule.get_aiOwner', 0)
    fb.op('JNull', reg=owner, offset='req_early')
    fb.op('JSGte', a=b.field(b.call('ent.Faction.getVillages', owner), 'length'), b=b.const('i32', EARLY_VILLAGES),
          offset='req_early')
    fb.op('Mov', dst=enter, src=_ratio(fb, b, EARLY_REQ))
    fb.label('req_early')
    # a renegade base (Dismantle) or a sietch (PillageSietch): its garrison and spawns make a fight at NEUTRAL_REQ a
    # coin toss (Atreides lost Dismantles at est 1.26 / 1.33, won at 1.64; Smugglers' whole army, 8 armies at est
    # 1.32, lost Bur-Al'ur's sietch); ENTER lost too (the sietch adds its 3 harass units mid-strike): SITE_REQ, as at the target
    rb0, _ = _vfield(fb, b, 1, 'enemyStructure')
    fb.op('JNull', reg=rb0, offset='req_rb')
    rbs = b.as_a(rb0, 'ent.Structure', 'req_rb')
    fb.op('JTrue', cond=b.call('ent.Structure.isSietch', rbs), offset='req_strong')
    fb.op('JFalse', cond=b.call('ent.Structure.isRenegadeBase', rbs), offset='req_rb')
    fb.label('req_strong')
    fb.op('Mov', dst=enter, src=_ratio(fb, b, SITE_REQ))
    fb.label('req_rb')
    rq, ri = _vfield(fb, b, 1, 'requiredPowerBalance')
    fb.op('JNull', reg=rq, offset='req_tf')
    fb.op('SafeCast', dst=req, src=rq)
    fb.label('req_tf')
    tfac, _ = _vfield(fb, b, 1, 'targetFaction')
    # an owned target (at-war village): at least OWNED_REQ (35 such attacks reaching the fight, matches 2026-10-04:
    # req < 1.25 won 0 of 7 and lost 18 armies, est < 1.3 0 of 5 with 15 dead)
    fb.op('JNull', reg=tfac, offset='req_neu')
    fb.op('Mov', dst=enter, src=_ratio(fb, b, OWNED_REQ))
    # ... x (1 + (its distance from our land - OWNED_D0) / OWNED_DK): a deep attack can't retreat (Harkonnen's Zanit
    # 415 away lost 7 of 12 walking home from Smugglers' relief, Smugglers' Sinwaz 877 away 4 of 8)
    fb.op('JNull', reg=owner, offset='req_neu')
    oes, _ = _vfield(fb, b, 1, 'enemyStructure')
    fb.op('JNull', reg=oes, offset='req_neu')
    oe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=oe, src=b.cast(fb.dyn(oes), 'ent.Entity'))
    fb.op('JNull', reg=oe, offset='req_neu')
    odl = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=odl, fun=land, arg0=owner, arg1=oe)
    fb.op('Sub', dst=odl, a=odl, b=b.const('f64', OWNED_D0))
    fb.op('JSLte', a=odl, b=b.const('f64', 0), offset='req_neu')
    fb.op('SDiv', dst=odl, a=odl, b=b.const('f64', OWNED_DK))
    fb.op('Add', dst=odl, a=odl, b=b.const('f64', 1))
    fb.op('Mul', dst=enter, a=enter, b=odl)
    # capped at OWNED_REQ_MAX: a clearly stronger force still goes, however far (user: never skip a distant enemy
    # village while holding double its side)
    fb.op('JSLte', a=enter, b=_ratio(fb, b, OWNED_REQ_MAX), offset='req_neu')
    fb.op('Mov', dst=enter, src=_ratio(fb, b, OWNED_REQ_MAX))
    fb.label('req_neu')
    # a neutral village whose militia beat us lately: NBUMP_K more (common._nbump; no lost-siege block)
    fb.op('JNull', reg=rb0, offset='req_nbd')
    nbe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=nbe, src=b.cast(fb.dyn(rb0), 'ent.Entity'))
    _nbump(fb, b, cx, owner, nbe, enter)
    fb.label('req_nbd')
    fb.op('JNull', reg=rq, offset='req_set')
    fb.op('JSGte', a=req, b=enter, offset='req_hi')
    fb.label('req_set')
    fb.op('Mov', dst=req, src=enter)
    # owned target: never above OWNED_REQ_TOP. Vanilla draws its own uniformly in AI_PowerBalance_Attack_Min..Max
    # (Insane 1.0..3.5, getAttackRandomPowerBalance): Smugglers' picks on Atreides / Harkonnen villages asked
    # 2.5-3.4 (match 08:11; user: double their army must attack)
    fb.label('req_hi')
    fb.op('JNull', reg=tfac, offset='req_w')
    fb.op('JSLte', a=req, b=_ratio(fb, b, OWNED_REQ_TOP), offset='req_w')
    fb.op('Mov', dst=req, src=_ratio(fb, b, OWNED_REQ_TOP))
    fb.label('req_w')
    nr = fb.reg(fb.regs[rq])
    fb.op('ToDyn', dst=nr, src=req)  # Null<Float>, the way the compiler boxes it
    fb.op('SetField', obj=1, field=ri, src=nr)
    fb.label('req_done')
    fb.end_try(guard)
    # 0. armies on a Discovery trip farther than JOIN_R from the target leave the candidates (vanilla pulled one ~370
    # away into Fremen's Annex of Haykus: the stack arrived strung out)
    guard0 = fb.try_()
    fb.op('JTrue', cond=sim, offset='fd_done')
    es0, _ = _vfield(fb, b, 1, 'enemyStructure')
    fb.op('JNull', reg=es0, offset='fd_done')
    s0 = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=s0, src=fb.dyn(es0))
    cu0, _ = _vfield(fb, b, 1, 'consideredUnits')
    fb.op('JNull', reg=cu0, offset='fd_done')
    cand0 = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('SafeCast', dst=cand0, src=fb.dyn(cu0))
    ords0 = b.field(b.field(b.field(0, 'controller'), 'aiOrders'), 'orders')
    fb.op('JNull', reg=ords0, offset='fd_done')
    fi0, fk0, fx0 = (fb.reg(cx.t('i32')) for _ in range(3))
    fd0 = fb.reg(cx.t('f64'))
    fe0 = fb.reg(cx.t('ent.Entity'))
    # a free Supply Drop (map `sdfree` within SD_FRESH): sdrop-trip lifts vanilla's supply check, no trip filter
    trip0 = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=trip0, value=True)
    sdf0 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sdfree'), fb.dyn(b.field(b.field(0, 'controller'), 'owner')))
    fb.op('JNull', reg=sdf0, offset='trip0')
    sdq0 = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sdq0, src=sdf0)
    fb.op('Sub', dst=sdq0, a=b.field(_state(fb, b, cx), 'time'), b=sdq0)
    fb.op('JSGt', a=sdq0, b=b.const('f64', SD_FRESH), offset='trip0')
    fb.op('Bool', dst=trip0, value=False)
    fb.label('trip0')
    tfac0 = b.field(b.field(0, 'controller'), 'owner')
    open0 = _is_open_expand(fb, b, cx, tfac0, s0)
    fb.op('Mov', dst=fi0, src=b.field(cand0, 'length'))
    b.loop_head('fdl')  # backwards: removal shifts the tail
    fb.op('JSLte', a=fi0, b=b.const('i32', 0), offset='fd_done')
    fb.op('Sub', dst=fi0, a=fi0, b=b.const('i32', 1))
    fa0 = b.as_a(b.call('hl.types.ArrayObj.getDyn', cand0, fi0), 'ent.Army', 'fdl')
    fb.op('Mov', dst=fe0, src=fa0)
    fb.op('Mov', dst=fd0, src=b.call('ent.Entity.getDistTo', fe0, s0))
    # an army whose walk there fails vanilla's siege supply check (path cost > SD_VAN_K x supply; path ~ SUP_U x
    # distance) leaves the candidates: picked, it cancels the whole order at once with InsufficientSupply (Fremen's
    # Annex of Rabnih 06:10 / 25:15 / 26:32, Cancel +1 s each); with nobody in reach vanilla gets NotEnoughArmies
    # the shared check (rules/world.py aimod_vsup: leg off our land, ride, deep desert, a free drop's cap)
    s0e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=s0e, src=s0)
    fvk = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=fvk, fun=helpers['vsupd'], arg0=tfac0, arg1=fa0, arg2=s0e)
    fb.op('JTrue', cond=fvk, offset='fdtrip')
    _open_vsup_pass(fb, b, cx, open0, fa0, 'fdtrip')
    b.call('hl.types.ArrayObj.remove', cand0, fb.dyn(fa0))
    _throttle(fb, b, cx, 'trippick', fa0, PICK_LOG_T, 'fdl')
    # the check's own numbers for this army (maps `vsq` / `vsk`, as ride.py's `wfail`): cst = the priced walk, cap = what it may
    # spend, ms = max supply (50 + 5 x net water / day: killplan 065454, Fremen 105 at net water 11)
    tpc, tpk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tpc, src=b.const('f64', 0))
    fb.op('Mov', dst=tpk, src=b.const('f64', 0))
    tpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'vsq'), fb.dyn(fa0))
    fb.op('JNull', reg=tpv, offset='tp_n')
    fb.op('SafeCast', dst=tpc, src=tpv)
    tpw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'vsk'), fb.dyn(fa0))
    fb.op('JNull', reg=tpw, offset='tp_n')
    fb.op('SafeCast', dst=tpk, src=tpw)
    fb.label('tp_n')
    _log_ev(fb, b, cx, helpers, 'trippick', [('f', fb.get(b.call('ent.Entity.get_owner', fe0), 'kind')), ('a', fa0),
                                             ('tgt', s0), ('d', fd0), ('sup', b.call('ent.Army.get_supply', fa0)),
                                             ('ms', b.call('ent.Army.get_maxSupply', fa0)), ('cst', tpc), ('cap', tpk)])
    fb.op('JAlways', offset='fdl')
    fb.label('fdtrip')
    fb.op('JSLte', a=fd0, b=b.const('f64', JOIN_R), offset='fdl')
    fb.op('Mov', dst=fk0, src=b.field(ords0, 'length'))
    b.loop_head('fdo')
    fb.op('JSLte', a=fk0, b=b.const('i32', 0), offset='fdl')
    fb.op('Sub', dst=fk0, a=fk0, b=b.const('i32', 1))
    fo0 = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords0, fk0), 'logic.ai.AIOrder', 'fdo')
    fu0 = b.field(fo0, 'units')
    fb.op('JNull', reg=fu0, offset='fdo')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', fu0, fb.dyn(fa0)), offset='fdo')
    fb.op('EnumIndex', dst=fx0, value=b.field(fo0, 'type'))
    fb.op('JNotEq', a=fx0, b=b.const('i32', DISCOVERY), offset='fdl')
    b.call('hl.types.ArrayObj.remove', cand0, fb.dyn(fa0))
    _throttle(fb, b, cx, 'farpick', fa0, PICK_LOG_T, 'fdl')
    _log_ev(fb, b, cx, helpers, 'farpick', [('f', fb.get(b.call('ent.Entity.get_owner', fe0), 'kind')), ('a', fa0),
                                            ('tgt', s0), ('d', fd0)])
    fb.op('JAlways', offset='fdl')
    fb.label('fd_done')
    fb.end_try(guard0)
    fb.op('Call2', dst=res, fun=inner, arg0=0, arg1=1)
    # Forecast attempt carry-through state (AI-IMPROVEMENT-PLAN §2, diagnostics only):
    j_aid = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=j_aid)
    j_win, j_h, j_m, j_tf = (fb.reg(cx.t('f64')) for _ in range(4))
    for _jr in (j_win, j_h, j_m, j_tf):
        fb.op('Mov', dst=_jr, src=b.const('f64', 0))
    j_ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=j_ok, value=False)
    j_tgt = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=j_tgt)
    # 2. idle armies near the target join
    guard2 = fb.try_()
    fb.op('JTrue', cond=sim, offset='done')
    fb.op('JNull', reg=res, offset='done')
    n0 = b.field(res, 'length')
    # an empty pick (vanilla's own power check refused: ArmyNotStrongEnough) goes on only for a neutral village, below (2a)
    emp = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=emp, value=False)
    fb.op('JSGt', a=n0, b=b.const('i32', 0), offset='emp_no')
    fb.op('Bool', dst=emp, value=True)
    fb.label('emp_no')
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='done')
    es, _ = _vfield(fb, b, 1, 'enemyStructure')
    fb.op('JNull', reg=es, offset='done')
    s = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=s, src=fb.dyn(es))
    fb.op('Mov', dst=j_tgt, src=s)
    # Peek pending gate attempt for the `join` log row's `aid` (mutated only after guard7 in guard_fc).
    jpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, FC_PEND), fb.dyn(fac))
    fb.op('JNull', reg=jpv, offset='jaid_d')
    jpr = fb.reg(cx.t('dynobj'))
    fb.op('SafeCast', dst=jpr, src=jpv)
    fb.op('JNull', reg=jpr, offset='jaid_d')
    jpst = fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=jpst, obj=jpr, field=cx.s('st'))
    fb.op('JNotEq', a=jpst, b=b.const('i32', FC_STAGE_GATE), offset='jaid_d')
    jpok = fb.reg(cx.t('bool'))
    fb.op('DynGet', dst=jpok, obj=jpr, field=cx.s('ok'))
    fb.op('JFalse', cond=jpok, offset='jaid_d')
    jptg = fb.reg(cx.t('ent.Entity'))
    fb.op('DynGet', dst=jptg, obj=jpr, field=cx.s('tgt'))
    fb.op('JNotEq', a=jptg, b=s, offset='jaid_d')
    jpf = fb.reg(cx.t('ent.Faction'))
    fb.op('DynGet', dst=jpf, obj=jpr, field=cx.s('fac'))
    fb.op('JNotEq', a=jpf, b=fac, offset='jaid_d')
    jpaf = fb.reg(cx.t('f64'))
    fb.op('DynGet', dst=jpaf, obj=jpr, field=cx.s('aid'))
    fb.op('Mov', dst=j_aid, src=fb.dyn(b.to_int(jpaf)))
    fb.label('jaid_d')
    cu, _ = _vfield(fb, b, 1, 'consideredUnits')
    fb.op('JNull', reg=cu, offset='done')
    cand = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('SafeCast', dst=cand, src=fb.dyn(cu))
    cn = b.field(cand, 'length')
    d_home = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=d_home, fun=land, arg0=fac, arg1=s)
    k = _ratio(fb, b, SUP_ENTER)
    r = fb.reg(cx.t('f64'))  # the top-up's radius: JOIN_R, then (2a) any distance
    fb.op('Mov', dst=r, src=b.const('f64', JOIN_R))
    wide = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=wide, value=False)
    added = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=added, src=b.const('i32', 0))
    ok = fb.reg(cx.t('bool'))
    ae = fb.reg(cx.t('ent.Entity'))
    i = fb.reg(cx.t('i32'))
    h, m, p, q, tf, dd, bd = (fb.reg(cx.t('f64')) for _ in range(7))
    t_false, t_true = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_false, value=False)
    fb.op('Bool', dst=t_true, value=True)
    no_arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=no_arr)
    st = b.cast(fb.dyn(s), 'ent.Structure')
    # their side: the battle forecast's (rules/forecast.py) at the target within
    # JOIN_FC_T (walk, militia fight, capture): armies that can be there (the owner's as we know them), turrets,
    # militia; the power we want there: JOIN_TO x that / terrain
    # an owned village (targetFaction set) the launch gate judged: the gate's own window (rules/siege.py siege_window: walk +
    # action per kind, recorded in map `sfw`), so the sizing sees the side the gate saw; any other target: JOIN_FC_T
    fcq, fco_ = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    win = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=win, src=b.const('f64', JOIN_FC_T))
    tfw, _ = _vfield(fb, b, 1, 'targetFaction')
    fb.op('JNull', reg=tfw, offset='win_done')
    wv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sfw'), fb.dyn(s))
    fb.op('JNull', reg=wv, offset='win_done')
    fb.op('SafeCast', dst=win, src=wv)
    fb.label('win_done')
    fb.op('CallN', dst=fcq, fun=helpers['forecast'], args=[fac, s, win, t_true, res])
    _fc_sides(fb, b, cx, fac, fco_, h, 'done')
    _tighten_neutral_h(fb, b, cx, nt_fn, fac, s, st, h, tfw=tfw)
    # neutral raiders at it working for themselves (renegades taking it over, another faction's raiders): they
    # fight whoever contests the village (threat counts only raiders aimed at us)
    fb.op('Call3', dst=q, fun=neutral, arg0=fac, arg1=s, arg2=b.const('f64', LOCAL))
    fb.op('Add', dst=h, a=h, b=q)
    fb.op('Call2', dst=tf, fun=terrain, arg0=fac, arg1=b.call('ent.Entity.get_zone', s))
    _strong_tf(fb, b, tf, st)
    jto = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=jto, src=_ratio(fb, b, JOIN_TO))
    fb.op('JNull', reg=st, offset='jto_d')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', s), offset='jto_d')
    fb.op('JFalse', cond=b.call('ent.Structure.isVillage', st), offset='jto_d')
    jsg = b.field(st, 'siege')
    fb.op('JNull', reg=jsg, offset='jto_nv')
    fb.op('JTrue', cond=b.field(jsg, 'contested'), offset='jto_d')
    jbf = b.field(jsg, 'besiegingFaction')
    fb.op('JNull', reg=jbf, offset='jto_nv')
    fb.op('JNotEq', a=jbf, b=fac, offset='jto_d')
    fb.label('jto_nv')
    fb.op('Mov', dst=jto, src=_ratio(fb, b, NEUTRAL_JOIN_TO))
    fb.label('jto_d')
    fb.op('Mul', dst=q, a=h, b=jto)
    fb.op('SDiv', dst=q, a=q, b=tf)
    # ours: vanilla's pick (+ our turret cover there, x OWN_COVER_ATK; none at a sietch / renegade base)
    fb.op('CallN', dst=m, fun=cover, args=[fac, s, s, t_true, no_arr])
    _atk_cover(fb, b, m, st)
    sa = _army_loop(fb, b, res, n0, i, 'sl', 'sdone')
    fb.op('Call1', dst=p, fun=pw, arg0=sa)
    fb.op('Add', dst=m, a=m, b=p)
    fb.op('JAlways', offset='sl')
    fb.label('sdone')
    # a sietch / renegade base: also until the army floor (3.)
    jmin = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=jmin, src=b.const('i32', 0))
    fb.op('JNull', reg=st, offset='jmin_done')
    fb.op('Mov', dst=jmin, src=b.const('i32', SIETCH_ARMIES))
    fb.op('JTrue', cond=b.call('ent.Structure.isSietch', st), offset='jmin_done')
    fb.op('Mov', dst=jmin, src=b.const('i32', RENEGADE_ARMIES))
    fb.op('JTrue', cond=b.call('ent.Structure.isRenegadeBase', st), offset='jmin_done')
    fb.op('Mov', dst=jmin, src=b.const('i32', 0))
    fb.label('jmin_done')
    # an empty pick: only a neutral village (no owner, not a main base, sietch or renegade base) with candidates left, and only the
    # keep-bar loop of 2a (the near top-up and its JOIN_TO / square law size a vanilla pick, not a field from nothing)
    fb.op('JFalse', cond=emp, offset='emp_ok')
    fb.op('JNotNull', reg=tfw, offset='done')
    fb.op('JNull', reg=st, offset='done')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', st), offset='done')
    fb.op('JSGt', a=jmin, b=b.const('i32', 0), offset='done')
    fb.op('JSLte', a=cn, b=b.const('i32', 0), offset='done')
    fb.label('emp_ok')
    # add the nearest eligible idle army until we have q
    best = fb.reg(cx.t('ent.Army'))
    big = b.const('f64', 1 << 30)
    sqv = fb.reg(cx.t('f64'))
    sqm = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sqm, src=_ratio(fb, b, SQ_MIN))
    _nbump(fb, b, cx, fac, s, sqm)  # a neutral village whose militia beat us lately: a little more
    open2 = _is_open_expand(fb, b, cx, fac, s)
    fb.op('JTrue', cond=emp, offset='jdone')
    b.loop_head('jo')
    fb.op('JSLt', a=m, b=q, offset='jgo')
    fb.op('JSLt', a=b.field(res, 'length'), b=jmin, offset='jgo')
    # and until the square law vs its militia holds (rules/sqlaw.py: 2 armies at 1.75x summed power vs 3-6 squads
    # won 55-59%; at SQ_MIN 97%)
    fb.op('JNull', reg=st, offset='jdone')
    fb.op('Call2', dst=sqv, fun=sqr, arg0=res, arg1=st)
    fb.op('JSGte', a=sqv, b=sqm, offset='jdone')
    fb.label('jgo')
    fb.op('Null', dst=best)
    fb.op('Mov', dst=bd, src=big)
    a = _army_loop(fb, b, cand, cn, i, 'jl', 'jpick')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', res, fb.dyn(a)), offset='jnew')
    fb.op('JAlways', offset='jl')
    fb.label('jnew')
    # a protected marcher of a base-kill go is no joiner (bkstate `march_member`; the pick's claim filter says the same, this does not rest on it)
    bks.march_member(fb, b, cx, a, 'jl', 'jnmb')
    fb.label('jnmb')
    fb.op('Mov', dst=ae, src=a)
    # an army in a fight is no joiner: micro / strike / flee own it and it can't march (killplan 061533: Fremen's Annex of
    # Kul-Al'nin took 5 armies 430 away from a fight with an Atreides stack: Flee, ArmyFight and a heal walk pulled 3
    # of them off the order, cancelled after 86 s in Regroup)
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='jl')
    fb.op('Mov', dst=dd, src=b.call('ent.Entity.getDistTo', ae, s))
    fb.op('JSGt', a=dd, b=r, offset='jl')
    fb.op('JSGte', a=dd, b=bd, offset='jl')
    fb.op('Call3', dst=ok, fun=supok, arg0=a, arg1=d_home, arg2=k)
    fb.op('JFalse', cond=ok, offset='jl')
    # ... and its walk to the target passes vanilla's siege supply check (InsufficientSupply when the path cost >
    # SD_VAN_K x the lowest order army's supply: one joined army cancels the whole order at once; Fremen's Annex of
    # Rabnih 06:10 / 26:32, add=1, Cancel +1 s InsufficientSupply). Path ~ SUP_U x straight distance (margin incl.)
    jvk = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=jvk, fun=helpers['vsupd'], arg0=fac, arg1=a, arg2=s)  # the shared check (rules/vsup.py aimod_vsupd: a free drop lifts a near order that fails the plain read)
    fb.op('JTrue', cond=jvk, offset='jvk_ok')
    _open_vsup_pass(fb, b, cx, open2, a, 'jvk_ok')
    fb.op('JAlways', offset='jl')
    fb.label('jvk_ok')
    fb.op('Mov', dst=best, src=a)
    fb.op('Mov', dst=bd, src=dd)
    fb.op('JAlways', offset='jl')
    fb.label('jpick')
    fb.op('JNull', reg=best, offset='jdone')
    b.call('hl.types.ArrayObj.push', res, fb.dyn(best))
    fb.op('Incr', dst=added)
    fb.op('Call1', dst=p, fun=pw, arg0=best)
    fb.op('Add', dst=m, a=m, b=p)
    fb.op('JAlways', offset='jo')
    fb.label('jdone')
    # 2a. a neutral village (no owner, not a main base or a sietch / renegade base) still below the keep's bar of its side (step 4's
    # `sweak` test) after the near top-up: the same loop again at any distance, to that bar only (no square law, no JOIN_TO), from the
    # candidates that passed step 0 (vanilla's idle list less the armies whose walk fails the supply check) and the loop's own supply,
    # fight and claim tests. Match 153731: Harkonnen's Annex of Sablat g4491-5323, `pick` cand 8 sel 4 (the four left stood beyond JOIN_R),
    # `sweak` M 117k against H 308k x the bar, while free armies stood idle; it launched only when H fell
    lbar = fb.reg(cx.t('f64'))  # a neutral village's LAUNCH bar (the owned gate's: SIEGE_FC_ENTER, the finishing Annex SIEGE_FC_FINISH), not the keep's
    emit_fc_bar(fb, b, cx, fac, None, lbar)
    fb.op('JTrue', cond=wide, offset='jdone2')
    fb.op('JNotNull', reg=tfw, offset='jdone2')
    fb.op('JNull', reg=st, offset='jdone2')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', st), offset='jdone2')
    fb.op('JSGt', a=jmin, b=b.const('i32', 0), offset='jdone2')
    fb.op('Mul', dst=q, a=h, b=lbar)
    fb.op('SDiv', dst=q, a=q, b=tf)
    fb.op('JSGte', a=m, b=q, offset='jdone2')
    fb.op('Bool', dst=wide, value=True)
    fb.op('Mov', dst=r, src=b.const('f64', 1 << 30))
    fb.op('Mov', dst=sqm, src=b.const('f64', 0))
    fb.op('JAlways', offset='jo')
    fb.label('jdone2')
    # 2b. an owned village the launch gate passed: the order fields what the gate judged. The gate read our side over the pool of
    # armies a siege order can take that are in time (rules/fieldable.py, any distance: vanilla's pick has no radius), map `sfp`, and
    # its bar `sfb`; the near top-up above stops at JOIN_R, so a launch passed at 765k marched at 353k (match 140258, Smugglers'
    # Liberate of Hay-ur g6889, fc 186 vs the order's M 353k / H 411k). Here the nearest pool armies not yet in the pick are added
    # (supply and walk were checked by the pool) until our power x terrain + the joint press reaches the bar x their side (the gate's own scale: the joint press is added after the terrain); a pool
    # that cannot reach it empties the pick, like step 4's `sweak` (the gate read a side the order cannot field)
    tu_pool = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sfp'), fb.dyn(s))
    fb.op('JNull', reg=tu_pool, offset='tu_done')
    tu_bar = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sfb'), fb.dyn(s))
    fb.op('JNull', reg=tu_bar, offset='tu_done')
    tu_arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('SafeCast', dst=tu_arr, src=tu_pool)
    tu_b, tu_e, tu_j, tu_m = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('SafeCast', dst=tu_b, src=tu_bar)
    for mk_ in ('sfp', 'sfb'):  # one launch's record
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, mk_), fb.dyn(s))
    fb.op('JNull', reg=tu_arr, offset='tu_done')
    fb.op('Mul', dst=tu_e, a=h, b=tu_b)  # the gate's scale (emit_fc_ratio): (our power x terrain + the joint press) / their side >= bar
    fb.op('Call3', dst=tu_j, fun=helpers['joint'], arg0=fac, arg1=s, arg2=t_true)
    b.loop_head('tu_h')
    fb.op('Mul', dst=tu_m, a=m, b=tf)
    fb.op('Add', dst=tu_m, a=tu_m, b=tu_j)
    fb.op('JSGte', a=tu_m, b=tu_e, offset='tu_done')
    fb.op('Null', dst=best)
    fb.op('Mov', dst=bd, src=big)
    ta_ = _army_loop(fb, b, tu_arr, b.field(tu_arr, 'length'), i, 'tl', 'tpick')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', res, fb.dyn(ta_)), offset='tl')
    fb.op('Mov', dst=dd, src=b.call('ent.Entity.getDistTo', ta_, s))
    fb.op('JSGte', a=dd, b=bd, offset='tl')
    fb.op('Mov', dst=best, src=ta_)
    fb.op('Mov', dst=bd, src=dd)
    fb.op('JAlways', offset='tl')
    fb.label('tpick')
    fb.op('JNull', reg=best, offset='jw_empty')  # the pool is spent below the bar
    b.call('hl.types.ArrayObj.push', res, fb.dyn(best))
    fb.op('Incr', dst=added)
    fb.op('Call1', dst=p, fun=pw, arg0=best)
    fb.op('Add', dst=m, a=m, b=p)
    fb.op('JAlways', offset='tu_h')
    fb.label('tu_done')
    # 4. a sietch / renegade base the joined force can't take at SITE_REQ by our measure (the one siege-engage judges):
    # empty pick (vanilla's own estimate passed Smugglers' whole army, 10 armies, 6 of them Sneaks / Demos / a
    # Drone, at 1.42 on Qaf-tah's 289k militia: -80% in 19 s; Ubanim at 2.1 x terrain 1.3 won)
    # a neutral village (no owner, not a main base): the same empty pick below the LAUNCH bar x its side (emit_fc_bar: the owned gate's
    # bar), not the keep's SIEGE_KEEP_BAR (heal/siegekeep.py `sinc`: the bar a RUNNING siege stays at, below the launch bar on purpose).
    # 140258: Harkonnen's 7 Annexes of Tuoin sized at M / H 0.34-0.74 were cancelled by the keep on arrival, so the pick was emptied
    # below the keep's bar; 164535 showed that bar is too low to launch at: neutral Annexes launched at M / H 0.75-0.9 lost armies or the
    # order (Smugglers' Shatar 0.81 11 -> 4, Hay-ur 0.91 12 -> 5, Arkanim 0.79 7 -> 4, Harkonnen's Eshsud 0.75 10 -> 7, Pelesek 0.76
    # cancelled after 82 s, Fremen's Alifras 0.76 cancelled after 44 s). H here is the forecast's side: the armies that can reach the
    # village within the window fight the order (the militia alone read 40-65k of H 240-550k). The top-up above takes every free
    # candidate to this bar; short of it with none left the order does not go, and goes when that side leaves or armies free up
    # (Pelesek: H 442k at 0.76, relaunched at H 96k). Log `sweak` like the sietch's
    e = fb.reg(cx.t('f64'))
    fb.op('JSGt', a=jmin, b=b.const('i32', 0), offset='jw_site')
    fb.op('JNotNull', reg=tfw, offset='jlog')
    fb.op('JNull', reg=st, offset='jlog')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', st), offset='jlog')
    fb.op('Mul', dst=e, a=h, b=lbar)
    fb.op('SDiv', dst=e, a=e, b=tf)
    fb.op('JSGte', a=m, b=e, offset='jlog')
    fb.op('JAlways', offset='jw_empty')
    fb.label('jw_site')
    fb.op('Mul', dst=e, a=h, b=_ratio(fb, b, SITE_REQ))
    fb.op('SDiv', dst=e, a=e, b=tf)
    fb.op('JSGte', a=m, b=e, offset='sgo')
    fb.label('jw_empty')
    wn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=wn, src=b.field(res, 'length'))
    b.loop_head('jw_pop')
    fb.op('JSLte', a=b.field(res, 'length'), b=b.const('i32', 0), offset='jw_log')
    b.call('hl.types.ArrayObj.pop', res)
    fb.op('JAlways', offset='jw_pop')
    fb.label('jw_log')
    _throttle(fb, b, cx, 'sweak', st, PICK_LOG_T, 'done')
    _log_ev(fb, b, cx, helpers, 'sweak', [('f', fb.get(fac, 'kind')), ('tgt', s), ('n', wn), ('H', h), ('M', m),
                                          ('tf%', tf)])
    fb.op('JAlways', offset='done')
    # passed: `sgo` (armies only, tf 1 at a sietch / renegade base) to check against the strike's `sact` / outcome
    fb.label('sgo')
    _throttle(fb, b, cx, 'sgo', st, PICK_LOG_T, 'jlog')
    _log_ev(fb, b, cx, helpers, 'sgo', [('f', fb.get(fac, 'kind')), ('tgt', s), ('n', b.field(res, 'length')), ('H', h),
                                        ('M', m), ('tf%', tf)])
    fb.label('jlog')
    fb.op('Mov', dst=j_win, src=win)
    fb.op('Mov', dst=j_h, src=h)
    fb.op('Mov', dst=j_m, src=m)
    fb.op('Mov', dst=j_tf, src=tf)
    fb.op('Bool', dst=j_ok, value=True)
    fb.op('JSLte', a=added, b=b.const('i32', 0), offset='done')
    _log_ev(fb, b, cx, helpers, 'join', [('f', fb.get(fac, 'kind')), ('tgt', s), ('sel', n0), ('add', added),
                                         ('req%', req), ('H', h), ('M', m), ('tf%', tf), ('win', win),
                                         ('aid', j_aid, 'int')])
    fb.label('done')
    fb.end_try(guard2)
    # 3. army floor: a sietch / renegade base always spawns its whole garrison (SIETCH_ARMIES 8 / RENEGADE_ARMIES 10
    # defenders); fewer armies than that are each fought by more than one (Smugglers' 8 armies, half of them 20k
    # Sneaks / Demos, lost Bur-Al'ur's sietch at est 1.32): a short pick is emptied (vanilla: not enough armies)
    # Simulated picks (tryArmyAction after an empty real pick: all our armies + recruits): non-empty = NotEnoughArmies
    # (wait for busy armies), empty = ArmyNotStrongEnough (vanilla requests recruitment). A short simulated pick stays
    # only when we own at least the floor's count of armies, else it is emptied too: with fewer armies than the
    # garrison, waiting would never end and nothing would be recruited
    guard3 = fb.try_()
    fb.op('JNull', reg=res, offset='fl_done')
    fes, _ = _vfield(fb, b, 1, 'enemyStructure')
    fb.op('JNull', reg=fes, offset='fl_done')
    fst = b.as_a(fes, 'ent.Structure', 'fl_done')
    fmin = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fmin, src=b.const('i32', SIETCH_ARMIES))
    fb.op('JTrue', cond=b.call('ent.Structure.isSietch', fst), offset='fl_chk')
    fb.op('JFalse', cond=b.call('ent.Structure.isRenegadeBase', fst), offset='fl_done')
    fb.op('Mov', dst=fmin, src=b.const('i32', RENEGADE_ARMIES))
    fb.label('fl_chk')
    fn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fn, src=b.field(res, 'length'))
    fb.op('JSLte', a=fn, b=b.const('i32', 0), offset='fl_done')
    fb.op('JSGte', a=fn, b=fmin, offset='fl_done')
    fb.op('JFalse', cond=sim, offset='fl_empty')
    fcu, _ = _vfield(fb, b, 1, 'consideredUnits')
    fb.op('JNull', reg=fcu, offset='fl_empty')
    fca = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('SafeCast', dst=fca, src=fb.dyn(fcu))
    fb.op('JNull', reg=fca, offset='fl_empty')
    fcn, fci = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))  # fighting armies we own (the list holds harvesters too)
    fb.op('Mov', dst=fcn, src=b.const('i32', 0))
    fa = _army_loop(fb, b, fca, b.field(fca, 'length'), fci, 'fl_c', 'fl_cd')
    fb.op('JNotNull', reg=b.field(fa, 'harvestComponent'), offset='fl_c')
    fb.op('Incr', dst=fcn)
    fb.op('JAlways', offset='fl_c')
    fb.label('fl_cd')
    fb.op('JSGte', a=fcn, b=fmin, offset='fl_done')
    fb.label('fl_empty')
    b.loop_head('fl_pop')
    fb.op('JSLte', a=b.field(res, 'length'), b=b.const('i32', 0), offset='fl_log')
    b.call('hl.types.ArrayObj.pop', res)
    fb.op('JAlways', offset='fl_pop')
    fb.label('fl_log')
    ffac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=ffac, offset='fl_done')
    _throttle(fb, b, cx, 'sfloor', fst, PICK_LOG_T, 'fl_done')
    _log_ev(fb, b, cx, helpers, 'sfloor', [('f', fb.get(ffac, 'kind')), ('tgt', fst), ('n', fn), ('min', fmin)])
    fb.label('fl_done')
    fb.end_try(guard3)
    # 5. no ground army in the pick (real or simulated): flyers (Unit.isFlying) can't occupy, a ship-only siege stands at
    # the village for good (Harkonnen's H_Ship at Tab-Al'lon, 8+ min): the nearest ground army of consideredUnits is
    # added, else the pick is emptied (vanilla waits / recruits), log `airpick`
    guard5 = fb.try_()
    fb.op('JNull', reg=res, offset='ap_done')
    apn, api = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=apn, src=b.field(res, 'length'))
    fb.op('JSLte', a=apn, b=b.const('i32', 0), offset='ap_done')
    apa = _army_loop(fb, b, res, apn, api, 'ap_l', 'ap_air')
    fb.op('JFalse', cond=b.call('ent.Unit.isFlying', apa), offset='ap_done')  # a ground army: fine
    fb.op('JAlways', offset='ap_l')
    fb.label('ap_air')
    # vanilla adds the nearest idle armies first, so a strong ship alone is picked every time: add the nearest ground
    # army of its own candidates (consideredUnits) instead; empty only when it has none
    gcu, _ = _vfield(fb, b, 1, 'consideredUnits')
    fb.op('JNull', reg=gcu, offset='ap_pop0')
    gca = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('SafeCast', dst=gca, src=fb.dyn(gcu))
    fb.op('JNull', reg=gca, offset='ap_pop0')
    ges, _ = _vfield(fb, b, 1, 'enemyStructure')
    fb.op('JNull', reg=ges, offset='ap_pop0')
    gst = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=gst, src=fb.dyn(ges))
    fb.op('JNull', reg=gst, offset='ap_pop0')
    gbest, gd = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('f64'))
    gbd = fb.reg(cx.t('f64'))
    fb.op('Null', dst=gbest)
    fb.op('Mov', dst=gbd, src=b.const('f64', 1 << 30))
    gi = fb.reg(cx.t('i32'))
    ga = _army_loop(fb, b, gca, b.field(gca, 'length'), gi, 'ap_g', 'ap_gd')
    fb.op('JNotNull', reg=b.field(ga, 'harvestComponent'), offset='ap_g')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', ga), offset='ap_g')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', res, fb.dyn(ga)), offset='ap_g')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', ga), b=b.const('f64', 0), offset='ap_gs')
    fb.op('JSLt', a=b.call('ent.Army.get_supply', ga), b=_ratio(fb, b, SUP_RESERVE), offset='ap_g')
    fb.label('ap_gs')
    fb.op('Mov', dst=gd, src=b.call('ent.Entity.getDistTo', ga, gst))
    fb.op('JSGte', a=gd, b=gbd, offset='ap_g')
    fb.op('Mov', dst=gbd, src=gd)
    fb.op('Mov', dst=gbest, src=ga)
    fb.op('JAlways', offset='ap_g')
    fb.label('ap_gd')
    fb.op('JNull', reg=gbest, offset='ap_pop0')
    b.call('hl.types.ArrayObj.push', res, fb.dyn(gbest))
    fb.op('JAlways', offset='ap_done')
    fb.label('ap_pop0')
    b.loop_head('ap_pop')
    fb.op('JSLte', a=b.field(res, 'length'), b=b.const('i32', 0), offset='ap_log')
    b.call('hl.types.ArrayObj.pop', res)
    fb.op('JAlways', offset='ap_pop')
    fb.label('ap_log')
    afac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=afac, offset='ap_done')
    aes, _ = _vfield(fb, b, 1, 'enemyStructure')
    fb.op('JNull', reg=aes, offset='ap_done')
    ast = b.as_a(aes, 'ent.Structure', 'ap_done')
    _throttle(fb, b, cx, 'airpick', ast, PICK_LOG_T, 'ap_done')
    _log_ev(fb, b, cx, helpers, 'airpick', [('f', fb.get(afac, 'kind')), ('tgt', ast), ('n', apn), ('sim', fb.dyn(sim))])
    fb.label('ap_done')
    fb.end_try(guard5)
    # task board (rules/board.py, shadow): vanilla's siege launch with its final armies
    guard6 = fb.try_()
    fb.op('JTrue', cond=sim, offset='bd_done')
    fb.op('JNull', reg=res, offset='bd_done')
    fb.op('JSLte', a=b.field(res, 'length'), b=b.const('i32', 0), offset='bd_done')
    bfac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=bfac, offset='bd_done')
    bes, _ = _vfield(fb, b, 1, 'enemyStructure')
    fb.op('JNull', reg=bes, offset='bd_done')
    bse = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=bse, src=fb.dyn(bes))
    bfc = fb.reg(cx.t('f64'))
    btr = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=btr, value=True)
    fb.op('CallN', dst=bfc, fun=helpers['forecast'], args=[bfac, bse, b.const('f64', JOIN_FC_T), btr, res])
    _bd = fb.reg(cx.t('bool'))
    _bk = fb.reg(cx.t('String'))
    fb.op('Mov', dst=_bk, src=fb.string('siege'))
    _bT = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=_bT, src=b.const('f64', 0))
    _ba = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Mov', dst=_ba, src=res)
    _bq = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=_bq, value=True)
    _be = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=_be, src=bse)
    fb.op('CallN', dst=_bd, fun=helpers['board'], args=[bfac, _bk, _be, bfc, _bT, _ba, _bq])
    fb.op('JTrue', cond=_bd, offset='bd_done')  # true = go; false (a live kind yields to a better task): an empty pick
    b.call('hl.types.ArrayObj.splice', res, b.const('i32', 0), b.field(res, 'length'))
    fb.label('bd_done')
    fb.end_try(guard6)
    # 6. joint arrival (rules/joint.py, as raid's launch): a launch on a village of the base-kill leader waits for the plan partners
    # whose launch there is due later than ours (aimod_jsync: an empty pick, vanilla asks again; it ends when their due time
    # comes), else records where and when ours is due, with its power (partners' jsync / credit). The Liberate of Hay-ur (140258
    # g6889, `join`) left no record and waited for none, so the members' orders came one at a time against the turrets
    guard7 = fb.try_()
    fb.op('JTrue', cond=sim, offset='jn_done')
    fb.op('JNull', reg=res, offset='jn_done')
    fb.op('JSLte', a=b.field(res, 'length'), b=b.const('i32', 0), offset='jn_done')
    jfac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=jfac, offset='jn_done')
    jes, _ = _vfield(fb, b, 1, 'enemyStructure')
    fb.op('JNull', reg=jes, offset='jn_done')
    jse = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=jse, src=fb.dyn(jes))
    fb.op('JNull', reg=jse, offset='jn_done')
    jlt = _bk_target(fb, b, cx, jfac, 'jn_done')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', jse), b=jlt, offset='jn_done')
    jhold = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=jhold, fun=helpers['jsync'], arg0=jfac, arg1=jse, arg2=res)
    fb.op('JSLte', a=jhold, b=b.const('f64', 0), offset='jn_go')
    _throttle(fb, b, cx, 'jwait', jfac, PICK_LOG_T, 'jn_emp')
    _log_ev(fb, b, cx, helpers, 'jwait', [('f', fb.get(jfac, 'kind')), ('tgt', jse), ('dly', jhold), ('n', b.field(res, 'length'))])
    fb.label('jn_emp')
    b.call('hl.types.ArrayObj.splice', res, b.const('i32', 0), b.field(res, 'length'))
    fb.op('JAlways', offset='jn_done')
    fb.label('jn_go')
    joint_launch(fb, b, cx, jfac, jse, res, pw)
    fb.label('jn_done')
    fb.end_try(guard7)
    # Advance the pending gate attempt through selection (or clear it on mismatch / empty pick / ambiguous second pick).
    guard_fc = fb.try_()
    fb.op('JTrue', cond=sim, offset='fc_j_done')
    fc_jf = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fc_jf, offset='fc_j_done')
    fc_jp = fb.reg(cx.t('dyn'))
    emit_fc_pop_pending(fb, b, cx, fc_jf, fc_jp)
    fb.op('JNull', reg=fc_jp, offset='fc_j_done')
    fb.op('JFalse', cond=j_ok, offset='fc_j_done')
    fb.op('JNull', reg=res, offset='fc_j_done')
    fb.op('JSLte', a=b.field(res, 'length'), b=b.const('i32', 0), offset='fc_j_done')
    fb.op('JNull', reg=j_tgt, offset='fc_j_done')
    fc_jr = fb.reg(cx.t('dynobj'))
    fb.op('SafeCast', dst=fc_jr, src=fc_jp)
    fb.op('JNull', reg=fc_jr, offset='fc_j_done')
    fc_jst = fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=fc_jst, obj=fc_jr, field=cx.s('st'))
    fb.op('JNotEq', a=fc_jst, b=b.const('i32', FC_STAGE_GATE), offset='fc_j_done')
    fc_jok = fb.reg(cx.t('bool'))
    fb.op('DynGet', dst=fc_jok, obj=fc_jr, field=cx.s('ok'))
    fb.op('JFalse', cond=fc_jok, offset='fc_j_done')
    fc_jtg = fb.reg(cx.t('ent.Entity'))
    fb.op('DynGet', dst=fc_jtg, obj=fc_jr, field=cx.s('tgt'))
    fb.op('JNull', reg=fc_jtg, offset='fc_j_done')
    fb.op('JNotEq', a=fc_jtg, b=j_tgt, offset='fc_j_done')
    fc_jfc = fb.reg(cx.t('ent.Faction'))
    fb.op('DynGet', dst=fc_jfc, obj=fc_jr, field=cx.s('fac'))
    fb.op('JNull', reg=fc_jfc, offset='fc_j_done')
    fb.op('JNotEq', a=fc_jfc, b=fc_jf, offset='fc_j_done')
    b.put(fc_jr, 'st', b.const('i32', FC_STAGE_SEL))
    b.put(fc_jr, 'sel', b.call('hl.types.ArrayObj.copy', res))
    b.put(fc_jr, 'nsel', b.field(res, 'length'))
    b.put(fc_jr, 'jwin', j_win)
    b.put(fc_jr, 'jH', j_h)
    b.put(fc_jr, 'jM', j_m)
    b.put(fc_jr, 'jtf', j_tf)
    emit_fc_set_pending(fb, b, cx, fc_jf, fc_jr)
    fb.label('fc_j_done')
    fb.end_try(guard_fc)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    for op in sites:
        gate_site(cx, op, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    return {'siege-join': len(sites)}


SREF_T = 15  # s: siege-engage's refusal row (`sengref`) per order
SENGAGE_FC_T = 30  # s: siege-engage's forecast window (what can join the militia fight)


def build_siege_engage(cx, helpers, pw, threat, cover, militia, terrain, neutral):
    """aimod_sengage(mil, dt), every CHECK s: early Engage for our siege orders (Military on a Structure: vanilla
    Annex/Pillage/Raze/..., `raid`). Vanilla Regroup waits until every order army reached the regroup point, so a
    stack standing next to the target walked away from it towards a far member first (Fremen raid on Tuoron: 5 armies
    36-55 from it went to 85-106 while a 6th came from home); siege-join makes far members common. An order in
    Regroup moves on to Engage (nextPhase) once the battle forecast (rules/forecast.py) with its armies within
    ENGAGE_R of the target over SENGAGE_FC_T (+ neutral raiders at it on their side) reaches
    ENTER (a main base; an owned village: the launch gate's bar, SIEGE_FC_ENTER or SIEGE_FC_FINISH; NEUTRAL_REQ for a neutral target, EARLY_REQ in the opening, SITE_REQ at a sietch / renegade base, as at
    launch), and at least one army is there; the others walk straight in (policy §4 Gathering). Only
    armies at the target count: armies strung out within LOCAL walked in one by one, the weakest first (Harkonnen
    raid on Har-Al'sud lost H_Demo 2v3 before its third army arrived). Logs `sengage`. In a trap: nothing on error."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = b.field(_state(fb, b, cx), 'time')
    _tick(fb, b, cx, t, CHECK, 'end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    on = b.field(orders, 'length')
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    local, at = b.const('f64', LOCAL), b.const('f64', ENGAGE_R)
    enter, nreq = _ratio(fb, b, ENTER), _ratio(fb, b, NEUTRAL_REQ)
    t_false, t_true = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_false, value=False)
    fb.op('Bool', dst=t_true, value=True)
    no_arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=no_arr)
    i, j, idx, near, nfar, nsoon, nground = (fb.reg(cx.t('i32')) for _ in range(7))
    h, m, p, q, tf, req, du, keepb = (fb.reg(cx.t('f64')) for _ in range(8))
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    one, strag = b.const('i32', 1), b.const('f64', STRAG_R)
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('o')
    fb.op('JSGte', a=i, b=on, offset='end')
    o = b.cast(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=o, offset='o')
    fb.op('JNotEq', a=b.field(o, 'phase'), b=b.const('i32', REGROUP), offset='o')
    fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset='o')
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset='o')
    fb.op('EnumIndex', dst=idx, value=tt)
    fb.op('JNotEq', a=idx, b=b.const('i32', T_STRUCT), offset='o')
    tg = b.call('logic.ai.AIOrder.getTarget', o)
    fb.op('JNull', reg=tg, offset='o')
    s = b.cast(fb.dyn(tg), 'ent.Structure')
    fb.op('Mov', dst=se, src=s)
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='o')
    un = b.field(units, 'length')
    # the order's armies at the target (within ENGAGE_R)
    narr = _new_array(fb, b, cx)
    fb.op('Mov', dst=near, src=zi)
    fb.op('Mov', dst=nfar, src=zi)
    fb.op('Mov', dst=nsoon, src=zi)
    fb.op('Mov', dst=nground, src=zi)
    u = _army_loop(fb, b, units, un, j, 'u', 'udone')
    fb.op('Mov', dst=du, src=b.call('ent.Entity.getDistTo', u, se))
    fb.op('JSGt', a=du, b=at, offset='ufar')
    b.call('hl.types.ArrayObj.push', narr, fb.dyn(u))
    fb.op('Incr', dst=near)
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', u), offset='u')
    fb.op('Incr', dst=nground)
    fb.op('JAlways', offset='u')
    fb.label('ufar')
    fb.op('Incr', dst=nfar)
    fb.op('JSGte', a=du, b=strag, offset='u')
    fb.op('Mov', dst=nsoon, src=one)  # a member that reaches the fight inside the forecast window
    fb.op('JAlways', offset='u')
    fb.label('udone')
    fb.op('JSLte', a=near, b=zi, offset='o')
    fb.op('JSLte', a=nground, b=zi, offset='o')  # never advance to Engage without at least one ground unit at target
    # the battle forecast (rules/forecast.py) with them over SENGAGE_FC_T: ours = they +
    # our cover (attack), x terrain; theirs = what can be there, cover, militia; + neutral raiders at it (the forecast
    # counts only raiders aimed at us; these fight whoever contests the village)
    fcv = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=fcv, fun=helpers['forecast'], args=[fac, se, b.const('f64', SENGAGE_FC_T), t_true, narr])
    _fc_sides(fb, b, cx, fac, m, h, 'o')
    if helpers.get('nvil_threat') is not None:
        _tighten_neutral_h(fb, b, cx, helpers['nvil_threat'], fac, se, s, h)
    fb.op('Call3', dst=q, fun=neutral, arg0=fac, arg1=se, arg2=local)
    fb.op('Add', dst=h, a=h, b=q)
    fb.op('Mov', dst=tf, src=b.const('f64', 1))  # terrain is in the forecast's side
    fb.op('Mov', dst=keepb, src=zero)
    fb.op('Mov', dst=req, src=enter)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', se), offset='ownv')
    fb.op('Mov', dst=req, src=nreq)
    fb.op('JTrue', cond=b.call('ent.Structure.isSietch', s), offset='strong')
    fb.op('JFalse', cond=b.call('ent.Structure.isRenegadeBase', s), offset='nrb')
    fb.label('strong')
    fb.op('Mov', dst=req, src=_ratio(fb, b, SITE_REQ))  # a renegade base or a sietch: SITE_REQ, as at launch (siege-join)
    fb.op('JAlways', offset='owned')
    fb.label('nrb')
    fb.op('Mov', dst=keepb, src=_ratio(fb, b, SIEGE_KEEP_BAR))  # neutral villages are judged by `sinc` too (heal/siegekeep.py): cut below the keep bar instead of walking in to cancel
    fb.op('JSGte', a=b.field(b.call('ent.Faction.getVillages', fac), 'length'), b=b.const('i32', EARLY_VILLAGES),
          offset='owned')
    fb.op('Mov', dst=req, src=_ratio(fb, b, EARLY_REQ))  # opening (as at launch)
    fb.op('JAlways', offset='owned')
    # an owned village (not a main base: the base kill's own gates): the bar the launch gate 1d judged it at (rules/siege.py
    # emit_fc_bar: SIEGE_FC_ENTER, the finishing Annex SIEGE_FC_FINISH), so a siege that launched engages with what the gate
    # judged. ENTER here read 1.5 x PART_X 2.0 against a launch at 0.75: Fremen's finishing Annex of Gur-nun (match 153731)
    # waited 85 s in the ring and was cancelled at `sinc`
    fb.label('ownv')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset='owned')
    emit_fc_bar(fb, b, cx, fac, None, req)
    fb.op('Mov', dst=keepb, src=_ratio(fb, b, SIEGE_KEEP_BAR))  # the keep's bar (heal/siegekeep.py `sinc`): below it the siege is cancelled on arrival
    fb.label('owned')
    _nbump(fb, b, cx, fac, se, req)  # a neutral village whose militia beat us lately (as at launch)
    fb.op('Mul', dst=q, a=h, b=req)
    # part of the order still on the way: PART_X x that, else wait (re-judged every CHECK s as they arrive)
    fb.op('JSGte', a=near, b=un, offset='all')
    # ... unless every missing member is a straggler: all counted (none transported / unknown) and none within STRAG_R,
    # so none reaches the fight inside the forecast window and the near stack's forecast is the whole fight
    # (killplan 061533: Fremen's 3 of 4 elites waited 200 s at the ring for a Sneak 200-435 away)
    fb.op('JSGt', a=nsoon, b=zi, offset='part')
    fb.op('Add', dst=idx, a=near, b=nfar)
    fb.op('JSGte', a=idx, b=un, offset='all')
    fb.label('part')
    fb.op('Mul', dst=q, a=q, b=_ratio(fb, b, PART_X))
    fb.label('all')
    fb.op('JSGte', a=m, b=q, offset='sgo')
    # a village (owned or neutral; not a main base, sietch, or renegade base) whose force is all there (no member on the way
    # that reaches the fight: the near stack is the whole force, as above) and below the keep's bar of their side: waiting
    # changes nothing, `sinc` cancels it on arrival (match 153731: Gur-nun's 14 armies at M / H 0.54 walked in 44 s to be
    # cancelled at fc 46). Leave now, by the same forecast: the armies are free again
    fb.op('JSLte', a=keepb, b=zero, offset='nocut')
    fb.op('JSGte', a=near, b=un, offset='cutj')
    fb.op('JSGt', a=nsoon, b=zi, offset='nocut')
    fb.op('Add', dst=idx, a=near, b=nfar)
    fb.op('JSLt', a=idx, b=un, offset='nocut')
    fb.label('cutj')
    fb.op('Mul', dst=p, a=h, b=keepb)
    fb.op('JSGte', a=m, b=p, offset='nocut')
    _log_ev(fb, b, cx, helpers, 'sengcut', [('f', fb.get(fac, 'kind')), ('tgt', se), ('M', m), ('H', h), ('bar', keepb),
                                            ('near', near), ('n', un)])
    _order_change(fb, b, cx, o, 'stop', cancel)
    fb.op('JAlways', offset='o')
    fb.label('nocut')
    # refused: one row per order per SREF_T s (why it stays in Regroup: part = members missing, need = H x req x PART_X
    # when part, near / far = counted at / beyond ENGAGE_R, soon = a missing member within STRAG_R)
    _throttle(fb, b, cx, 'sengref', o, SREF_T, 'o')
    fb.op('Sub', dst=idx, a=un, b=near)
    _log_ev(fb, b, cx, helpers, 'sengref', [('f', fb.get(fac, 'kind')), ('tgt', se), ('M', m), ('need', q), ('H', h),
                                            ('near', near), ('far', nfar), ('n', un), ('part', idx), ('soon', nsoon)])
    fb.op('JAlways', offset='o')
    fb.label('sgo')
    fb.op('Call1', dst=void, fun=helpers.get('nextPhase', cx.fn('logic.ai.AIOrder.nextPhase').findex.value), arg0=o)
    _log_ev(fb, b, cx, helpers, 'sengage', [('f', fb.get(fac, 'kind')), ('tgt', se), ('H', h), ('M', m),
                                            ('near', near), ('n', un), ('tf%', tf)])  # near < n: partial
    fb.op('JAlways', offset='o')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
