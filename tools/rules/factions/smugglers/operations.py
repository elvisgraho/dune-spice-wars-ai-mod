"""Smugglers mission casting: Extraction Network, Communication Jamming, and Poison the Reserves."""
from rules import bkstate as bks
from rules.commands import _move_to, _moving_to_point, _order_change, _take_army
from rules.common import (
    ACTION, ATTR_NOFIGHT, ATTR_OPBLOCK, CANCEL, ENGAGE_R, OPS_EXTRACT_B, OPS_EXTRACT_HP, OPS_EXTRACT_LAND,
    OPS_EXTRACT_MIN, OPS_EXTRACT_N, P_HEAL, RALLY_MIN_H, RESUPPLY, RETREAT, SD_EMERG, _age, _army_loop, _fac_map,
    _global_map, _has_trait, _log_ev, _my_armies, _new_array, _ratio, _slost_set, _throttle, _uid,
)
from rules.tasks import _release_owner

RULE_LOG_GROUP = 'opsbrain'
ENGAGE = 4
OPS_DUR = 90           # s: Extraction Network open-circle duration (matches casting.OPS_DUR)
JAM_MIN_OPS = 2        # Communication Jamming in a fight: at least this many enemy op traits in the zone (user)
JAM_TRAITS = ('TCombatDrugs', 'TSleeperAgents', 'TFremenHiddingTracks', 'TToxicVapors')
EXN_R = 300            # open circle: our armies in trouble this close step in (~50 s walk, the network lasts 90 s)
EXN_LIFE = 0.6         # ... trouble: life at most this ...
EXN_SUP = 0.3          # ... or supply at most this share, or retreating (Resupply), or orderless in a hostile zone
EXN_MOVE_T = 8         # s between moves per army
EXTRACT_R = 29         # Extraction Network circle radius around the village (trait TExtractionNetwork, attr 1403)
EXN_STRAND_R = 180     # stranded_extract: scan our doomed/low-HP-Hero armies within this radius of a village
EXN_STRAND_LAND = 150  # ... village & army at least this far from our land (cannot just step across the border)
EXN_STRAND_SUP = 0.15  # ... supply ratio doomed threshold (or supply <= SD_EMERG)
EXN_STRAND_HERO_HP = 0.45  # ... low-HP Hero extraction threshold


def _extractable(fb, b, cx, fac, army, village, radius, skip, *, remaining=None, inside=None):
    """Keep our ground combat troops within reach. Units already inside count but need no Move."""
    fb.op('JNotNull', reg=b.field(army, 'harvestComponent'), offset=skip)
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', army), offset=skip)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', army), b=fac, offset=skip)
    dist = b.call('ent.Entity.getDistTo', army, village)
    fb.op('JSGt', a=dist, b=b.const('f64', radius), offset=skip)
    done = _uid('inside')
    fb.op('JSLte', a=dist, b=b.const('f64', EXTRACT_R), offset=inside or done)
    # Even the straight walk to the edge must fit before the effect expires.
    ref = fb.reg(cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value)
    fb.op('Null', dst=ref)
    reach = fb.reg(cx.t('f64'))
    seconds = b.const('f64', OPS_DUR) if remaining is None else remaining
    fb.op('Mul', dst=reach, a=b.call('ent.Unit.getSpeed', army, ref), b=seconds)
    fb.op('Add', dst=reach, a=reach, b=b.const('f64', EXTRACT_R))
    fb.op('JSGte', a=dist, b=reach, offset=skip)
    fb.label(done)
    return dist


def _rescue_power(ops, units, village, pw, miss, *, siege_zone=None):
    """Check the power and health of potential evacuees separately from total battle strength."""
    fb, b, cx = ops.fb, ops.b, ops.cx
    loop = _uid('rescue')
    total, health, power = (fb.reg(cx.t('f64')) for _ in range(3))
    count = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=total, src=b.const('f64', 0))
    fb.op('Mov', dst=health, src=b.const('f64', 0))
    fb.op('Mov', dst=count, src=b.const('i32', 0))
    fb.op('JNull', reg=units, offset=miss)
    army = _army_loop(fb, b, units, b.field(units, 'length'), fb.reg(cx.t('i32')), loop, loop + 'd')
    _extractable(fb, b, cx, ops.fac, army, village, 3 * EXTRACT_R, loop)
    if siege_zone is not None:
        # A siege can include idle occupiers. Only order members in this zone are redirected.
        fb.op('JNotEq', a=b.call('ent.Entity.get_zone', army), b=siege_zone, offset=loop)
    else:
        fb.op('JFalse', cond=b.call('ent.Entity.isFighting', army), offset=loop)
    fb.op('Call1', dst=power, fun=pw, arg0=army)
    fb.op('JSLte', a=power, b=b.const('f64', 0), offset=loop)
    fb.op('Incr', dst=count)
    fb.op('Add', dst=total, a=total, b=power)
    fb.op('Mul', dst=power, a=power, b=b.call('ent.Entity.get_lifeRatio', army))
    fb.op('Add', dst=health, a=health, b=power)
    fb.op('JAlways', offset=loop)
    fb.label(loop + 'd')
    fb.op('JSLt', a=count, b=b.const('i32', OPS_EXTRACT_N), offset=miss)
    fb.op('JSLt', a=total, b=b.const('f64', OPS_EXTRACT_MIN), offset=miss)
    fb.op('Mul', dst=power, a=total, b=_ratio(fb, b, OPS_EXTRACT_HP))
    fb.op('JSGt', a=health, b=power, offset=miss)
    return total


def _exn_open(ops, village_ent):
    """Record an active Extraction Network at village entity `village_ent` (maps `exn` / `exnt`)."""
    from rules.opzone import _op_left

    fb, b, cx, fac, t = ops.fb, ops.b, ops.cx, ops.fac, ops.t
    remaining, exp = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _op_left(fb, b, cx, village_ent, fb.string('TExtractionNetwork'), t, remaining)
    fb.op('Add', dst=exp, a=t, b=remaining)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'exnt'), fb.dyn(fac), fb.dyn(exp))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'exn'), fb.dyn(fac), fb.dyn(village_ent))
    return remaining


def _active_circle(fb, b, cx, fac, t, miss):
    """Return village and seconds left. The effect can disappear before its recorded expiry."""
    exv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'exn'), fb.dyn(fac))
    fb.op('JNull', reg=exv, offset=miss)
    expiry = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'exnt'), fb.dyn(fac))
    fb.op('JNull', reg=expiry, offset=miss)
    remaining = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=remaining, src=expiry)
    fb.op('Sub', dst=remaining, a=remaining, b=t)
    fb.op('JSLte', a=remaining, b=b.const('f64', 0), offset=miss)
    village = b.cast(exv, 'ent.Entity')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', village), offset=miss)
    live = _uid('exn_live')
    _has_trait(fb, b, cx, village, 'TExtractionNetwork', live)
    fb.op('JAlways', offset=miss)
    fb.label(live)
    return village, remaining


def hold_for_extraction(fb, b, cx, fac, t, army, hold):
    """Yield the idle walk home only inside a live circle or while heading to one."""
    from rules.micro import OUR_HOLD_T

    miss = _uid('noexn')
    village, left = _active_circle(fb, b, cx, fac, t, miss)
    _extractable(fb, b, cx, fac, army, village, EXN_R, miss, remaining=left, inside=hold)
    _moving_to_point(fb, b, cx, army, b.field(village, 'posx'), b.field(village, 'posy'), EXTRACT_R, hold)
    # A just-accepted Move can still be waiting on its path this tick.
    age = _age(fb, b, cx, _global_map(fb, b, cx, 'ourmv'), army, t, miss)
    fb.op('JSLt', a=age, b=b.const('f64', OUR_HOLD_T), offset=hold)
    fb.label(miss)


def open_extraction_circle(ops, ctrl):
    """Pull nearby troubled non-flying armies into an active Extraction Network circle.

    While the effect lasts (maps `exn` / `exnt`), our non-flying armies within
    EXN_R of the circle that are in trouble (life <= EXN_LIFE, supply <= EXN_SUP, retreating via
    Resupply, or orderless in a hostile zone) step into the circle to return home. Logs `exn` once per 30 s.
    """
    fb, b, cx, helpers, fac, t = ops.fb, ops.b, ops.cx, ops.helpers, ops.fac, ops.t
    ge = fb.try_()
    exe, remaining = _active_circle(fb, b, cx, fac, t, 'exn_end')
    exx, exy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=exx, src=b.field(exe, 'posx'))
    fb.op('Mov', dst=exy, src=b.field(exe, 'posy'))
    exo = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=exo, offset='exn_end')
    exmy, exml = _my_armies(fb, b, fac, 'exn_end')
    exn_n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=exn_n, src=b.const('i32', 0))
    exk, exj = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    exr = fb.reg(cx.t('f64'))
    resupply = fb.reg(cx.t('logic.ai.AIOrder'))
    trouble = fb.reg(cx.t('bool'))
    exa = _army_loop(fb, b, exmy, exml, exk, 'exa', 'exad')
    _extractable(fb, b, cx, fac, exa, exe, EXN_R, 'exa', remaining=remaining, inside='exa')
    fb.op('Null', dst=resupply)
    fb.op('Bool', dst=trouble, value=False)
    fb.op('JSLte', a=b.call('ent.Entity.get_lifeRatio', exa), b=_ratio(fb, b, EXN_LIFE), offset='ex_low')
    exms = b.call('ent.Army.get_maxSupply', exa)
    fb.op('JSLte', a=exms, b=b.const('f64', 0), offset='ex_ord')
    fb.op('SDiv', dst=exr, a=b.call('ent.Army.get_supply', exa), b=exms)
    fb.op('JSGt', a=exr, b=_ratio(fb, b, EXN_SUP), offset='ex_ord')
    fb.label('ex_low')
    fb.op('Bool', dst=trouble, value=True)
    fb.label('ex_ord')
    # Find Resupply even for a wounded army so its walk home cannot override extraction.
    fb.op('Mov', dst=exj, src=b.field(exo, 'length'))
    b.loop_head('exo')
    fb.op('JSLte', a=exj, b=b.const('i32', 0), offset='ex_none')
    fb.op('Sub', dst=exj, a=exj, b=b.const('i32', 1))
    exoo = b.as_a(b.call('hl.types.ArrayObj.getDyn', exo, exj), 'logic.ai.AIOrder', 'exo')
    exou = b.field(exoo, 'units')
    fb.op('JNull', reg=exou, offset='exo')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', exou, fb.dyn(exa)), offset='exo')
    exti = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=exti, value=b.field(exoo, 'type'))
    fb.op('JNotEq', a=exti, b=b.const('i32', RESUPPLY), offset='ex_other')
    # Waiting orders still have pathfinding callbacks that own the unit list.
    fb.op('JEq', a=b.field(exoo, 'phase'), b=b.const('i32', 1), offset='exa')
    fb.op('Mov', dst=resupply, src=exoo)
    fb.op('JAlways', offset='ex_go')
    fb.label('ex_other')
    fb.op('JTrue', cond=trouble, offset='ex_go')
    fb.op('JAlways', offset='exa')
    fb.label('ex_none')
    fb.op('JTrue', cond=trouble, offset='ex_go')
    fb.op('JFalse', cond=b.call('ent.Army.isInHostileZone', exa), offset='exa')
    fb.label('ex_go')
    _throttle(fb, b, cx, 'exnm', exa, EXN_MOVE_T, 'exa')
    _move_to(fb, b, cx, exa, exx, exy, fac, rejected='exa')
    fb.op('JNull', reg=resupply, offset='ex_moved')
    _take_army(fb, b, cx, resupply, exa, preserve_action=True)
    fb.label('ex_moved')
    _release_owner(fb, b, cx, helpers, exa, 'extract', b.const('f64', P_HEAL))
    fb.op('Incr', dst=exn_n)
    fb.op('JAlways', offset='exa')
    fb.label('exad')
    fb.op('JSLte', a=exn_n, b=b.const('i32', 0), offset='exn_end')
    _throttle(fb, b, cx, 'exnl', fac, 30, 'exn_end')
    _log_ev(fb, b, cx, helpers, 'exn', [('f', fb.get(fac, 'kind')), ('s', exe), ('n', fb.dyn(exn_n))])
    fb.label('exn_end')
    fb.end_try(ge)


def siege_extract(ops, lst, order_loop, order_power, their_side, order, target, zone, pw, land, miss, casted):
    """Cast Extraction Network (MSmugglingOperation) on a losing siege far from home as a last-moment escape."""
    fb, b, cx, helpers, fac, t = ops.fb, ops.b, ops.cx, ops.helpers, ops.fac, ops.t
    zero = b.const('f64', 0)
    mpow, hpow, q, d = (fb.reg(cx.t('f64')) for _ in range(4))
    mx = ops.held(lst, 'MSmugglingOperation', miss)
    order_loop('x_o', miss, ENGAGE, ACTION)
    vz = b.call('ent.Zone.getVillage', zone)
    fb.op('JNull', reg=vz, offset='x_o')
    order_power(mpow, ENGAGE_R)
    fb.op('JSLte', a=mpow, b=zero, offset='x_o')
    their_side(hpow)
    fb.op('JSLt', a=hpow, b=b.const('f64', RALLY_MIN_H), offset='x_o')
    fb.op('Mul', dst=q, a=hpow, b=_ratio(fb, b, OPS_EXTRACT_B))
    fb.op('JSGte', a=mpow, b=q, offset='x_o')
    fb.op('Call2', dst=d, fun=land, arg0=fac, arg1=vz)
    fb.op('JSLt', a=d, b=b.const('f64', OPS_EXTRACT_LAND), offset='x_o')
    rescue = _rescue_power(ops, b.field(order, 'units'), vz, pw, 'x_o', siege_zone=zone)
    ops.attr(zone, ATTR_OPBLOCK, 'x_o')
    ops.cast('MSmugglingOperation', mx, 'extract', 'x_o', zone=zone,
             extra=[('s', target), ('M', mpow), ('H', hpow), ('U', rescue)])
    # cancel the order, walk its armies in the zone into the circle, lost-siege memory
    vx, vy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    vze = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=vze, src=vz)
    remaining = _exn_open(ops, vze)
    fb.op('Mov', dst=vx, src=b.field(vze, 'posx'))
    fb.op('Mov', dst=vy, src=b.field(vze, 'posy'))
    un = b.field(order, 'units')
    fb.op('JNull', reg=un, offset='x_mv')
    arr = b.call('hl.types.ArrayObj.copy', un)
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    _order_change(fb, b, cx, order, 'stop', cancel)
    j = fb.reg(cx.t('i32'))
    x = _army_loop(fb, b, arr, b.field(arr, 'length'), j, 'x_a', 'x_mv')
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', x), b=zone, offset='x_a')
    _extractable(fb, b, cx, fac, x, vze, EXN_R, 'x_a', remaining=remaining, inside='x_a')
    _move_to(fb, b, cx, x, vx, vy, fac, rejected='x_a')
    _release_owner(fb, b, cx, helpers, x, 'extract', b.const('f64', P_HEAL))
    fb.op('JAlways', offset='x_a')
    fb.label('x_mv')
    _slost_set(fb, b, cx, fac, target, t)
    fb.op('Bool', dst=casted, value=True)


def fight_extract(ops, lst, zone, ours, retreat_val, mpow, hpow, pw, land, miss, cast):
    """Cast Extraction Network (MSmugglingOperation) on a retreating fight near a village far from home."""
    fb, b, cx, helpers, fac = ops.fb, ops.b, ops.cx, ops.helpers, ops.fac
    d = fb.reg(cx.t('f64'))
    fb.op('JSGt', a=retreat_val, b=_ratio(fb, b, RETREAT), offset=miss)
    mxf = ops.held(lst, 'MSmugglingOperation', miss)
    xvz = b.call('ent.Zone.getVillage', zone)
    fb.op('JNull', reg=xvz, offset=miss)
    fb.op('Call2', dst=d, fun=land, arg0=fac, arg1=xvz)
    fb.op('JSLt', a=d, b=b.const('f64', OPS_EXTRACT_LAND), offset=miss)
    xu = _rescue_power(ops, ours, xvz, pw, miss)
    ops.cast('MSmugglingOperation', mxf, 'flee', miss, zone=zone,
             extra=[('B%', retreat_val), ('M', mpow), ('H', hpow), ('U', xu)])
    remaining = _exn_open(ops, xvz)
    jx = fb.reg(cx.t('i32'))
    xx = _army_loop(fb, b, ours, b.field(ours, 'length'), jx, 'f_xa', cast)
    _extractable(fb, b, cx, fac, xx, xvz, 3 * EXTRACT_R, 'f_xa', remaining=remaining, inside='f_xa')
    _move_to(fb, b, cx, xx, b.field(xvz, 'posx'), b.field(xvz, 'posy'), fac, rejected='f_xa')
    _release_owner(fb, b, cx, helpers, xx, 'extract', b.const('f64', P_HEAL))
    fb.op('JAlways', offset='f_xa')


def field_fight(ops, lst, zone, nlose, extra, miss, cast):
    """Cast Communication Jamming on stacked enemy ops (or Orbital Strike), else Poison the Reserves on supply-losing foes."""
    fb, b, cx, fac, t = ops.fb, ops.b, ops.cx, ops.fac, ops.t
    mj = ops.held(lst, 'MCommunicationJamming', 'sm_po')
    # only on JAM_MIN_OPS enemy ops there at once, or an Orbital Strike (Cease Fire is jammed in siege_jam_ceasefire)
    ops.ztrait(zone, 'OrbitalStrike', 'sm_jam')
    jn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=jn, src=b.const('i32', 0))
    for tid in JAM_TRAITS:
        jy, jx = _uid('jy'), _uid('jx')
        ops.ztrait(zone, tid, jy)
        fb.op('JAlways', offset=jx)
        fb.label(jy)
        fb.op('Incr', dst=jn)
        fb.label(jx)
    fb.op('JSGte', a=jn, b=b.const('i32', JAM_MIN_OPS), offset='sm_jam')
    fb.op('JAlways', offset='sm_po')
    fb.label('sm_jam')
    # cost: our own drop there (removed by the jam) while it runs
    sdv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, bks.DROP_ZONES, fac), fb.dyn(zone))
    fb.op('JNull', reg=sdv, offset='sm_jc')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=sdv)
    fb.op('JSGt', a=q, b=t, offset='sm_po')
    fb.label('sm_jc')
    ops.cast('MCommunicationJamming', mj, 'counter', 'sm_po', zone=zone, extra=extra)
    fb.op('JAlways', offset=cast)
    fb.label('sm_po')
    mpo = ops.held(lst, 'MPoisonReserves', miss)
    fb.op('JSLt', a=nlose, b=b.const('i32', 2), offset=miss)
    ops.cast('MPoisonReserves', mpo, 'supply', miss, zone=zone, extra=extra)
    fb.op('JAlways', offset=cast)


def siege_jam_ceasefire(ops, lst, zone, target, miss, cast):
    """Cast Communication Jamming to strip a Cease Fire blocking our siege target."""
    fb = ops.fb
    ops.attr(zone, ATTR_NOFIGHT, 'sm_sjam')
    fb.op('JAlways', offset=miss)
    fb.label('sm_sjam')
    mj2 = ops.held(lst, 'MCommunicationJamming', miss)
    ops.cast('MCommunicationJamming', mj2, 'ceasefire', miss, zone=zone, extra=[('s', target)])
    fb.op('JAlways', offset=cast)


def stranded_extract(ops, lst, state, pw, land, casted):
    """Cast an already-held Extraction Network (MSmugglingOperation) on a non-owned village >= EXN_STRAND_LAND from
    our land when our non-flying armies within EXN_STRAND_R are doomed by supply or include a low-HP Hero.
    Prefer the village that can rescue the most combat power, breaking ties by
    the shortest walk for the farthest troop. Retry other sites on refusal."""
    fb, b, cx, fac = ops.fb, ops.b, ops.cx, ops.fac
    u = _uid('sexn')
    g = fb.try_()
    mx = ops.held(lst, 'MSmugglingOperation', u + 'e')
    ops.active('MSmugglingOperation', u + 'e')
    vils = b.field(state, 'villages')
    fb.op('JNull', reg=vils, offset=u + 'e')
    my_a, my_l = _my_armies(fb, b, fac, u + 'e')
    vi, ai, cnt = (fb.reg(cx.t('i32')) for _ in range(3))
    d, al, total, p, ms, sup, sr = (fb.reg(cx.t('f64')) for _ in range(7))
    has_hero, is_hero = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    ve, ae = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    vlen = b.field(vils, 'length')
    tried = _new_array(fb, b, cx)
    attempt = b.var_i32()
    b.loop_head(u + 'pick')
    best = b.var_null('ent.Entity')
    best_cnt = b.var_i32()
    best_power, best_dist, farthest = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=best_power, src=b.const('f64', 0))
    fb.op('Mov', dst=best_dist, src=b.const('f64', EXN_STRAND_R))
    fb.op('Mov', dst=vi, src=b.const('i32', 0))
    b.loop_head(u + 'v')
    fb.op('JSGte', a=vi, b=vlen, offset=u + 'use')
    v = b.as_a(b.call('hl.types.ArrayObj.getDyn', vils, vi), 'ent.Structure', u + 'vn')
    fb.op('Incr', dst=vi)
    fb.op('Mov', dst=ve, src=v)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ve), offset=u + 'v')
    vz = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=vz, offset=u + 'v')
    fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', vz, fb.dyn(fac)), offset=u + 'v')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', ve), b=fac, offset=u + 'v')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', tried, fb.dyn(ve)), offset=u + 'v')
    ops.attr(vz, ATTR_OPBLOCK, u + 'v')
    fb.op('Call2', dst=d, fun=land, arg0=fac, arg1=ve)
    fb.op('JSLt', a=d, b=b.const('f64', EXN_STRAND_LAND), offset=u + 'v')
    fb.op('Mov', dst=total, src=b.const('f64', 0))
    fb.op('Mov', dst=farthest, src=b.const('f64', 0))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    fb.op('Bool', dst=has_hero, value=False)
    a = _army_loop(fb, b, my_a, my_l, ai, u + 'a', u + 'ad')
    distance = _extractable(fb, b, cx, fac, a, ve, EXN_STRAND_R, u + 'a')
    fb.op('Mov', dst=is_hero, src=b.call('ent.Unit.isHero', a))
    fb.op('JFalse', cond=is_hero, offset=u + 'sup')
    fb.op('JSLte', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, EXN_STRAND_HERO_HP), offset=u + 'take')
    fb.label(u + 'sup')
    fb.op('Mov', dst=ms, src=b.call('ent.Army.get_maxSupply', a))
    fb.op('JSLte', a=ms, b=b.const('f64', 0), offset=u + 'a')
    fb.op('Mov', dst=sup, src=b.call('ent.Army.get_supply', a))
    fb.op('JSLte', a=sup, b=_ratio(fb, b, SD_EMERG), offset=u + 'land')
    fb.op('SDiv', dst=sr, a=sup, b=ms)
    fb.op('JSGt', a=sr, b=_ratio(fb, b, EXN_STRAND_SUP), offset=u + 'a')
    fb.label(u + 'land')
    fb.op('Mov', dst=ae, src=a)
    fb.op('Call2', dst=al, fun=land, arg0=fac, arg1=ae)
    fb.op('JSLt', a=al, b=b.const('f64', EXN_STRAND_LAND), offset=u + 'a')
    fb.label(u + 'take')
    fb.op('Call1', dst=p, fun=pw, arg0=a)
    fb.op('JSLte', a=p, b=b.const('f64', 0), offset=u + 'a')
    fb.op('Incr', dst=cnt)
    fb.op('Add', dst=total, a=total, b=p)
    fb.op('JSLte', a=distance, b=farthest, offset=u + 'hero')
    fb.op('Mov', dst=farthest, src=distance)
    fb.label(u + 'hero')
    fb.op('JFalse', cond=is_hero, offset=u + 'a')
    fb.op('Bool', dst=has_hero, value=True)
    fb.op('JAlways', offset=u + 'a')
    fb.label(u + 'ad')
    fb.op('JSLt', a=total, b=b.const('f64', OPS_EXTRACT_MIN), offset=u + 'v')
    fb.op('JTrue', cond=has_hero, offset=u + 'compare')
    fb.op('JSLt', a=cnt, b=b.const('i32', OPS_EXTRACT_N), offset=u + 'v')
    fb.label(u + 'compare')
    fb.op('JSLt', a=total, b=best_power, offset=u + 'v')
    fb.op('JSGt', a=total, b=best_power, offset=u + 'better')
    fb.op('JSGte', a=farthest, b=best_dist, offset=u + 'v')
    fb.label(u + 'better')
    fb.op('Mov', dst=best, src=ve)
    fb.op('Mov', dst=best_cnt, src=cnt)
    fb.op('Mov', dst=best_power, src=total)
    fb.op('Mov', dst=best_dist, src=farthest)
    fb.op('JAlways', offset=u + 'v')
    fb.label(u + 'vn')
    fb.op('Incr', dst=vi)
    fb.op('JAlways', offset=u + 'v')
    fb.label(u + 'use')
    fb.op('JNull', reg=best, offset=u + 'e')
    b.call('hl.types.ArrayObj.push', tried, fb.dyn(best))
    fb.op('Incr', dst=attempt)
    best_zone = b.call('ent.Entity.get_zone', best)
    fb.op('JNull', reg=best_zone, offset=u + 'pick')
    ops.cast('MSmugglingOperation', mx, 'strand', u + 'pick', zone=best_zone,
             extra=[('s', best), ('U', best_power), ('n', fb.dyn(best_cnt)), ('far', best_dist),
                    ('attempt', fb.dyn(attempt))])
    _exn_open(ops, best)
    fb.op('Bool', dst=casted, value=True)
    fb.label(u + 'e')
    fb.end_try(g)
