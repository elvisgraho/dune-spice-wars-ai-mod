"""Smugglers mission casting: Extraction Network, Communication Jamming, and Poison the Reserves."""
from rules import bkstate as bks
from rules.commands import _move_to, _order_change, _take_army
from rules.common import (
    ACTION, ATTR_NOFIGHT, ATTR_OPBLOCK, CANCEL, ENGAGE_R, OPS_EXTRACT_B, OPS_EXTRACT_HP, OPS_EXTRACT_LAND,
    OPS_EXTRACT_MIN, OPS_EXTRACT_N, P_HEAL, RALLY_MIN_H, RESUPPLY, RETREAT, _army_loop, _fac_map,
    _global_map, _log_ev, _my_armies, _ratio, _slost_set, _throttle, _uid,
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


def _exn_open(ops, village_ent):
    """Record an active Extraction Network at village entity `village_ent` (maps `exn` / `exnt`)."""
    fb, b, cx, fac, t = ops.fb, ops.b, ops.cx, ops.fac, ops.t
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'exn'), fb.dyn(fac), fb.dyn(village_ent))
    exp = fb.reg(cx.t('f64'))
    fb.op('Add', dst=exp, a=t, b=b.const('f64', OPS_DUR))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'exnt'), fb.dyn(fac), fb.dyn(exp))


def open_extraction_circle(ops, ctrl):
    """Pull nearby troubled non-flying armies into an active Extraction Network circle.

    For OPS_DUR after casting Extraction Network (maps `exn` / `exnt`), our non-flying armies within
    EXN_R of the circle that are in trouble (life <= EXN_LIFE, supply <= EXN_SUP, retreating via
    Resupply, or orderless in a hostile zone) step into the circle to return home. Logs `exn` once per 30 s.
    """
    fb, b, cx, helpers, fac, t = ops.fb, ops.b, ops.cx, ops.helpers, ops.fac, ops.t
    ge = fb.try_()
    exv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'exn'), fb.dyn(fac))
    fb.op('JNull', reg=exv, offset='exn_end')
    exq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=exq, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'exnt'), fb.dyn(fac)))
    fb.op('JSLte', a=exq, b=t, offset='exn_end')
    exe = b.cast(exv, 'ent.Entity')
    fb.op('JNull', reg=exe, offset='exn_end')
    exx, exy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=exx, src=b.field(exe, 'posx'))
    fb.op('Mov', dst=exy, src=b.field(exe, 'posy'))
    exo = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=exo, offset='exn_end')
    exmy, exml = _my_armies(fb, b, fac, 'exn_end')
    exn_n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=exn_n, src=b.const('i32', 0))
    exk, exj = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    exd, exr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    exa = _army_loop(fb, b, exmy, exml, exk, 'exa', 'exad')
    fb.op('JNotNull', reg=b.field(exa, 'harvestComponent'), offset='exa')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', exa), offset='exa')
    exae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=exae, src=exa)
    fb.op('Mov', dst=exd, src=b.call('ent.Entity.getDistTo', exae, exe))
    fb.op('JSGt', a=exd, b=b.const('f64', EXN_R), offset='exa')
    fb.op('JSLte', a=exd, b=b.const('f64', EXTRACT_R - 6), offset='exa')  # inside already
    fb.op('JSLte', a=b.call('ent.Entity.get_lifeRatio', exae), b=_ratio(fb, b, EXN_LIFE), offset='ex_go')
    exms = b.call('ent.Army.get_maxSupply', exa)
    fb.op('JSLte', a=exms, b=b.const('f64', 0), offset='ex_ord')
    fb.op('SDiv', dst=exr, a=b.call('ent.Army.get_supply', exa), b=exms)
    fb.op('JSLte', a=exr, b=_ratio(fb, b, EXN_SUP), offset='ex_go')
    fb.label('ex_ord')
    # its order, if any: a Resupply walk home leaves it for the circle; any other keeps it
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
    fb.op('JNotEq', a=exti, b=b.const('i32', RESUPPLY), offset='exa')
    _throttle(fb, b, cx, 'exnm', exa, EXN_MOVE_T, 'exa')
    _take_army(fb, b, cx, exoo, exa)
    fb.op('JAlways', offset='ex_mv')
    fb.label('ex_none')
    fb.op('JFalse', cond=b.call('ent.Army.isInHostileZone', exa), offset='exa')
    fb.label('ex_go')
    _throttle(fb, b, cx, 'exnm', exa, EXN_MOVE_T, 'exa')
    fb.label('ex_mv')
    # an extraction is a safety exit: the army leaves its capture explicitly (`ownrel` why extract)
    _release_owner(fb, b, cx, helpers, exa, 'extract', b.const('f64', P_HEAL))
    _move_to(fb, b, cx, exa, exx, exy, fac)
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
    fb.op('Call2', dst=d, fun=land, arg0=fac, arg1=target)
    fb.op('JSLt', a=d, b=b.const('f64', OPS_EXTRACT_LAND), offset='x_o')
    # Only as a last-moment escape: the order's armies near the village are down to OPS_EXTRACT_HP health (power-weighted)
    xhs, xhw, xhq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=xhs, src=zero)
    fb.op('Mov', dst=xhw, src=zero)
    xhn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=xhn, src=b.const('i32', 0))
    xhu = b.field(order, 'units')
    fb.op('JNull', reg=xhu, offset='x_o')
    xhk = fb.reg(cx.t('i32'))
    xha = _army_loop(fb, b, xhu, b.field(xhu, 'length'), xhk, 'x_h', 'x_hd')
    xhe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=xhe, src=xha)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', xhe, target), b=b.const('f64', ENGAGE_R), offset='x_h')
    fb.op('Call1', dst=xhq, fun=pw, arg0=xha)
    fb.op('Incr', dst=xhn)
    fb.op('Add', dst=xhw, a=xhw, b=xhq)
    fb.op('Mul', dst=xhq, a=xhq, b=b.call('ent.Entity.get_lifeRatio', xhe))
    fb.op('Add', dst=xhs, a=xhs, b=xhq)
    fb.op('JAlways', offset='x_h')
    fb.label('x_hd')
    fb.op('JSLte', a=xhw, b=zero, offset='x_o')
    fb.op('JSLt', a=xhn, b=b.const('i32', OPS_EXTRACT_N), offset='x_o')
    fb.op('JSLt', a=xhw, b=b.const('f64', OPS_EXTRACT_MIN), offset='x_o')
    fb.op('Mul', dst=xhq, a=xhw, b=_ratio(fb, b, OPS_EXTRACT_HP))
    fb.op('JSGt', a=xhs, b=xhq, offset='x_o')
    ops.attr(zone, ATTR_OPBLOCK, 'x_o')
    ops.cast('MSmugglingOperation', mx, 'extract', 'x_o', zone=zone, extra=[('s', target), ('M', mpow), ('H', hpow)])
    # cancel the order, walk its armies in the zone into the circle, lost-siege memory
    vx, vy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    vze = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=vze, src=vz)
    _exn_open(ops, vze)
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
    xe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=xe, src=x)
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', xe), b=zone, offset='x_a')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', xe, vze), b=b.const('f64', EXTRACT_R - 6), offset='x_a')
    _release_owner(fb, b, cx, helpers, x, 'extract', b.const('f64', P_HEAL))
    _move_to(fb, b, cx, x, vx, vy, fac)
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
    fb.op('JNull', reg=ours, offset=miss)
    fb.op('JSLte', a=b.field(ours, 'length'), b=b.const('i32', 0), offset=miss)
    xa0 = b.as_a(b.call('hl.types.ArrayObj.getDyn', ours, b.const('i32', 0)), 'ent.Army', miss)
    xa0e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=xa0e, src=xa0)
    fb.op('Call2', dst=d, fun=land, arg0=fac, arg1=xa0e)
    fb.op('JSLt', a=d, b=b.const('f64', OPS_EXTRACT_LAND), offset=miss)
    xve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=xve, src=xvz)
    xvx, xvy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=xvx, src=b.field(xve, 'posx'))
    fb.op('Mov', dst=xvy, src=b.field(xve, 'posy'))
    # worth it only for armies that would use the circle: still fighting within 3 x EXTRACT_R, >= OPS_EXTRACT_MIN power
    xu, xuh = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=xu, src=b.const('f64', 0))
    fb.op('Mov', dst=xuh, src=b.const('f64', 0))
    xun = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=xun, src=b.const('i32', 0))
    jx0 = fb.reg(cx.t('i32'))
    xu0 = _army_loop(fb, b, ours, b.field(ours, 'length'), jx0, 'f_xu', 'f_xud')
    xu0e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=xu0e, src=xu0)
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', xu0e), offset='f_xu')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', xu0e, xve), b=b.const('f64', 3 * EXTRACT_R), offset='f_xu')
    xup = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=xup, fun=pw, arg0=xu0)
    fb.op('Incr', dst=xun)
    fb.op('Add', dst=xu, a=xu, b=xup)
    fb.op('Mul', dst=xup, a=xup, b=b.call('ent.Entity.get_lifeRatio', xu0e))
    fb.op('Add', dst=xuh, a=xuh, b=xup)
    fb.op('JAlways', offset='f_xu')
    fb.label('f_xud')
    fb.op('JSLt', a=xun, b=b.const('i32', OPS_EXTRACT_N), offset=miss)
    fb.op('JSLt', a=xu, b=b.const('f64', OPS_EXTRACT_MIN), offset=miss)
    fb.op('Mul', dst=xup, a=xu, b=_ratio(fb, b, OPS_EXTRACT_HP))
    fb.op('JSGt', a=xuh, b=xup, offset=miss)
    ops.cast('MSmugglingOperation', mxf, 'flee', miss, zone=zone,
             extra=[('B%', retreat_val), ('M', mpow), ('H', hpow), ('U', xu)])
    _exn_open(ops, xve)
    jx = fb.reg(cx.t('i32'))
    xx = _army_loop(fb, b, ours, b.field(ours, 'length'), jx, 'f_xa', cast)
    xxe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=xxe, src=xx)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', xxe, xve), b=b.const('f64', 3 * EXTRACT_R), offset='f_xa')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', xxe, xve), b=b.const('f64', EXTRACT_R - 6), offset='f_xa')
    _release_owner(fb, b, cx, helpers, xx, 'extract', b.const('f64', P_HEAL))
    _move_to(fb, b, cx, xx, xvx, xvy, fac)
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
