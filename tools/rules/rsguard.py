"""Resupply guard (`rsguard`, user): a resupply walk that leads away from its heal target is turned around.

Why: Atreides' A_Elite on a vanilla Resupply(1,1) to its own Aish-fir (match 2026-10-04 09:28, 50:33) walked ~950 the
other way through neutral and Harkonnen land, supply 88 -> 0 of 135, life 100 -> 10%, and died at Tuotar next to
Smugglers' Tuek at 54:33, still on that order; no rule of ours moved it (none logged it) and nothing watched a
Resupply walk.

aimod_rsguard(mil, dt), tick chain every RSG_CHECK s per faction: for each army of our Resupply orders (AIOrderType 4)
with a target: map `rsgd` army -> best (smallest) distance to the target seen, `rsgt` army -> when. A new best
updates both (map `rsgo` army -> that target, `rsgq` army -> that order: a re-targeted Resupply or a new Resupply order
starts a new best, RSG_PER_ORDER). When the army is in a hostile zone (Army.isInHostileZone: it loses supply), its best is RSG_T s old
and it now stands >= RSG_GROW farther than that best: the order is stopped (Cancel) and the army walks (Move) to
our nearest structure not marked dead (common._heal_dead); both maps forget it. Logs `rsg` (a, tgt, d, best, s = where it is sent, ds).
Fails safe: in a trap."""
from rules.commands import _move_to, _order_change
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers

RSG_CHECK = 2
RSG_T = 20        # s: no closer than its best for this long
RSG_GROW = 40     # ... and this much farther than its best


def build_rsguard(cx, helpers):
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _tick(fb, b, cx, t, RSG_CHECK, 'end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    mpd = _global_map(fb, b, cx, 'rsgd')
    mpt = _global_map(fb, b, cx, 'rsgt')
    mpo = _global_map(fb, b, cx, 'rsgo')  # army -> the target its best belongs to
    mpq = _global_map(fb, b, cx, 'rsgq') if RSG_PER_ORDER else None  # army -> the order its best belongs to
    k, ix, j = (fb.reg(cx.t('i32')) for _ in range(3))
    d, bd, q = (fb.reg(cx.t('f64')) for _ in range(3))
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    tgt = fb.reg(cx.t('ent.Entity'))
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=k, src=b.field(orders, 'length'))
    b.loop_head('o')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='end')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    fb.op('Mov', dst=o, src=b.cast(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder'))
    fb.op('JNull', reg=o, offset='o')
    fb.op('EnumIndex', dst=ix, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', RESUPPLY), offset='o')
    fb.op('JNull', reg=b.field(o, 'targetType'), offset='o')
    fb.op('Mov', dst=tgt, src=b.call('logic.ai.AIOrder.getTarget', o))
    fb.op('JNull', reg=tgt, offset='o')
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='o')
    a = _army_loop(fb, b, units, b.field(units, 'length'), j, 'u', 'o')
    fb.op('Mov', dst=ae, src=a)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', ae, tgt))
    # a new target (vanilla re-targeted the Resupply): its best starts over (the best kept from the last target made a
    # fresh walk to Haymur, 471 away, read as walking away from a best of 11: cancelled at once, match 2026-10-05 00:19)
    ov = b.call('haxe.ds.ObjectMap.get', mpo, fb.dyn(a))
    fb.op('JNull', reg=ov, offset='best')
    fb.op('JNotEq', a=b.cast(ov, 'ent.Entity'), b=tgt, offset='best')
    if RSG_PER_ORDER:
        # a new order to the same target is a new walk: vanilla re-issues Resupply(1, 1) after a refill or a worm
        # flee, and the best kept from the last order stopped it at once (Harkonnen 1865 to Aeg-Al'sud, best 15, now 83,
        # 10 s into its new order; 43 of 52 stops hit an order younger than RSG_T, match 2026-12-15 18:16)
        qv = b.call('haxe.ds.ObjectMap.get', mpq, fb.dyn(a))
        fb.op('JNull', reg=qv, offset='best')
        fb.op('JNotEq', a=b.cast(qv, 'logic.ai.AIOrder'), b=o, offset='best')
    bv = b.call('haxe.ds.ObjectMap.get', mpd, fb.dyn(a))
    fb.op('JNull', reg=bv, offset='best')
    fb.op('SafeCast', dst=bd, src=bv)
    fb.op('JSLt', a=d, b=bd, offset='best')
    # not closer than its best: judged once it has been so for RSG_T, in a hostile zone, RSG_GROW farther
    fb.op('JFalse', cond=b.call('ent.Army.isInHostileZone', a), offset='u')
    tv = b.call('haxe.ds.ObjectMap.get', mpt, fb.dyn(a))
    fb.op('JNull', reg=tv, offset='u')
    fb.op('SafeCast', dst=q, src=tv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', RSG_T), offset='u')
    fb.op('Sub', dst=q, a=d, b=bd)
    fb.op('JSLt', a=q, b=b.const('f64', RSG_GROW), offset='u')
    # turn it around: our nearest structure
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset='u')
    near = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=near)
    nd, sd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=nd, src=b.const('f64', 1 << 30))
    si = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    b.loop_head('s')
    fb.op('JSGte', a=si, b=b.field(ss, 'length'), offset='sd')
    se = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, si), 'ent.Entity')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=se, offset='s')
    _heal_dead(fb, b, cx, se, 's')  # a dead heal target (heal-dead) isn't where it walks to
    fb.op('Mov', dst=sd, src=b.call('ent.Entity.getDistTo', ae, se))
    fb.op('JSGte', a=sd, b=nd, offset='s')
    fb.op('Mov', dst=nd, src=sd)
    fb.op('Mov', dst=near, src=se)
    fb.op('JAlways', offset='s')
    fb.label('sd')
    fb.op('JNull', reg=near, offset='u')
    _log_ev(fb, b, cx, helpers, 'rsg', [('f', fb.get(fac, 'kind')), ('a', ae), ('tgt', tgt), ('d', d), ('best', bd),
                                        ('s', near), ('ds', nd)])
    b.call('haxe.ds.ObjectMap.remove', mpd, fb.dyn(a))
    b.call('haxe.ds.ObjectMap.remove', mpt, fb.dyn(a))
    b.call('haxe.ds.ObjectMap.remove', mpo, fb.dyn(a))
    if RSG_PER_ORDER:
        b.call('haxe.ds.ObjectMap.remove', mpq, fb.dyn(a))
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    _order_change(fb, b, cx, o, 'stop', cancel)
    _move_to(fb, b, cx, ae, b.field(near, 'posx'), b.field(near, 'posy'), fac)
    fb.op('JAlways', offset='end')  # one per tick: the order list changed
    fb.label('best')
    b.call('haxe.ds.ObjectMap.set', mpd, fb.dyn(a), fb.dyn(d))
    b.call('haxe.ds.ObjectMap.set', mpt, fb.dyn(a), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', mpo, fb.dyn(a), fb.dyn(tgt))
    if RSG_PER_ORDER:
        b.call('haxe.ds.ObjectMap.set', mpq, fb.dyn(a), fb.dyn(o))
    fb.op('JAlways', offset='u')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
