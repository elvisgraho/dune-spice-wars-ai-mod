"""Own-base fight hold: `_rt_mbd` finds a main-base Defense at the fight, `_rt_homehold` holds the fight (heal/retreat.py stages)."""
from rules.common import *  # noqa: F401,F403
from rules.common import _take
from rules.army import _one_site
from rules.vgate import gate_site

MBD_PRIO = 10  # AIOrder priority of a main-base Defense (the base-kill campaign's and vanilla's own-base Defense)


def _rt_mbd(rc):
    """Gather: `mbd` = a main-base Defense (priority >= MBD_PRIO) of ours defends a structure within FLEE_R of the fight (its armies
    may still be walking in, outside the warzone), or one of our armies within FLEE_R of the centroid is on such a Defense, or
    our main base itself is within HOME_HOLD_R of the centroid (no order needed: see the last block). Runs
    before the judge on every path: killplan 030945 read it only on the no-enemy-power path (raw 1.0), the retreat path
    ended at its log, so a base fight with raw 0 never held (`stay why home` 0, 39 of 67 Atreides Defense orders < 1 s)."""
    (fb, b, cx, mbd,) = _take(rc, 'fb b cx mbd')
    g = fb.try_()
    end = _uid('mbe')
    fb.op('JNull', reg=0, offset=end)
    c = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=c, offset=end)
    ccx, ccy = b.field(c, 'x'), b.field(c, 'y')
    fac_ctl = b.field(1, 'aiController')  # null for a human player
    fb.op('JNull', reg=fac_ctl, offset=end)
    ords = b.field(b.field(fac_ctl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=ords, offset=end)
    k, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    ex, ey = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    lo, nxt = _uid('mbo'), _uid('mbn')
    b.loop_head(lo)
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset=nxt)
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', lo)
    ot = b.field(o, 'type')
    fb.op('EnumIndex', dst=ix, value=ot)
    fb.op('JNotEq', a=ix, b=b.const('i32', DEFENSE), offset=lo)
    fb.op('JSLt', a=b.field(o, 'priority'), b=b.const('i32', MBD_PRIO), offset=lo)
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset=lo)
    fb.op('JSLte', a=b.field(ou, 'length'), b=b.const('i32', 0), offset=lo)
    st = fb.reg(cx.t('ent.Entity'))
    fb.op('EnumField', dst=st, value=ot, construct=DEFENSE, field=0)
    fb.op('JNull', reg=st, offset=lo)
    _dist2(fb, b, st, ccx, ccy, ex, ey)
    fb.op('JSGt', a=ex, b=b.const('f64', FLEE_R * FLEE_R), offset=lo)
    fb.op('Bool', dst=mbd, value=True)
    fb.op('JAlways', offset=end)
    # ... or one of our armies at the fight on such a Defense (whatever structure it defends)
    fb.label(nxt)
    arr, alen = _my_armies(fb, b, 1, end)
    i = fb.reg(cx.t('i32'))
    la, ld = _uid('mba'), _uid('mbd')
    a = _army_loop(fb, b, arr, alen, i, la, ld)
    _dist2(fb, b, a, ccx, ccy, ex, ey)
    fb.op('JSGt', a=ex, b=b.const('f64', FLEE_R * FLEE_R), offset=la)
    ao = fb.reg(cx.t('logic.ai.AIOrder'))
    _order_of(fb, b, cx, 1, a, ao, la)  # the live order holding it (Unit.aiOrder is never maintained)
    fb.op('EnumIndex', dst=ix, value=b.field(ao, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', DEFENSE), offset=la)
    fb.op('JSLt', a=b.field(ao, 'priority'), b=b.const('i32', MBD_PRIO), offset=la)
    fb.op('Bool', dst=mbd, value=True)
    fb.op('JAlways', offset=end)
    # ... or the fight is at any of our active main bases (1st/2nd/3rd ImpBase), order or not: vanilla makes the base's
    # Defense only once a siege has started (SiegeComponent.isUnderAttack), so the ring fight before it and every gap
    # after a cancelled order had none and fled (killplan 040226 g2586-2610: 11-14 armies home, no Defense order, raw 0-12 vs 730-865k)
    fb.label(ld)
    mbs = b.field(1, 'mainBases')
    bm_l, bm_fb = _uid('mbl'), _uid('mbf')
    seen = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=seen, src=b.const('i32', 0))
    fb.op('JNull', reg=mbs, offset=bm_fb)
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(bm_l)
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=bm_fb)
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=mb, offset=bm_l)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset=bm_l)
    fb.op('Incr', dst=seen)
    _dist2(fb, b, mb, ccx, ccy, ex, ey)
    fb.op('JSGt', a=ex, b=b.const('f64', HOME_HOLD_R * HOME_HOLD_R), offset=bm_l)
    fb.op('Bool', dst=mbd, value=True)
    fb.op('JAlways', offset=end)
    fb.label(bm_fb)
    fb.op('JSGt', a=seen, b=b.const('i32', 0), offset=end)
    mb0 = b.call('ent.Faction.get_mainBase', 1)
    fb.op('JNull', reg=mb0, offset=end)
    _dist2(fb, b, mb0, ccx, ccy, ex, ey)
    fb.op('JSGt', a=ex, b=b.const('f64', HOME_HOLD_R * HOME_HOLD_R), offset=end)
    fb.op('Bool', dst=mbd, value=True)
    fb.label(end)
    fb.end_try(g)


def _rt_homehold(rc):
    """Judge: a fight at our own main base is not judged by the balance. A fight within HOME_HOLD_R of our main base (the
    flag `_rt_mbd` sets), one of our armies there on a main-base Defense
    (priority >= 10), or such a Defense of ours for a structure within FLEE_R of the fight whose armies are still
    walking in, holds the fight whatever the balance: RETREAT + 0.01, so neither vanilla nor our latch retreats it and the
    retreat cannot cancel the Defense order of the armies on their way (36 of 43 Atreides Defense orders in killplan
    211827 died to unitMicroManagement 0.5-2 s after their start, the base fell 100 -> 32% with every army 150-300 away;
    `retreat-all` lets a lost fight of two stragglers cancel the nine walking in). A defender at its own base fights: the
    base's guns and the attackers' supply drain are on its side and the worn-down ring kills slower (REVERSING "Base-kill
    arithmetic"). Not over a deliberate 0 (`zforce`: recall of starving armies, disengage). Logs `stay` (f, why home,
    adj%) once per warzone per 5 s."""
    (fb, b, cx, helpers, bal, zforce, mbd,) = _take(rc, 'fb b cx helpers bal zforce mbd')
    g = fb.try_()
    end = _uid('hhe')
    fb.op('JTrue', cond=zforce, offset=end)
    fb.op('JFalse', cond=mbd, offset=end)
    fb.op('JSGt', a=bal, b=_ratio(fb, b, RETREAT), offset=end)
    adj = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=adj, src=bal)
    fb.op('Add', dst=bal, a=_ratio(fb, b, RETREAT), b=_ratio(fb, b, 0.01))
    _throttle(fb, b, cx, 'whome', 0, 5, end)
    _log_ev(fb, b, cx, helpers, 'stay', [('f', fb.get(1, 'kind')), ('why', 'home'), ('adj%', adj)])
    fb.label(end)
    fb.end_try(g)


def build_base_alarm(cx, new_ids):
    """base-alarm: AIMilitary.checkStructures makes a structure's Defense only when `SiegeComponent.isUnderAttack` (a siege
    started or an occupier) and then collects the at-war units within 80 of it as the Defense's enemies. Our main base got
    its priority-10 Defense (every idle army) only when the siege began: the ring fight before it had none (killplan 040226
    g2586-2610: Smugglers and Harkonnen fought 60 north of Arrakeen, 11-14 Atreides armies at or near home, the first
    Defense order at g2611 as the siege dacts started), and each cancelled one waited for the next siege tick. That call is
    wrapped: an active main base counts as under attack; the vanilla loop then finds no enemy unit within 80 (nothing is
    made, `continue`) or the same group it finds at a siege. Other structures, and the pick, price and filters of the
    Defense, are vanilla's and ours as before."""
    ua = cx.fn('ent.comp.SiegeComponent.isUnderAttack')
    site = _one_site(cx, 'logic.ai.AIMilitary.checkStructures', 'ent.comp.SiegeComponent.isUnderAttack')
    ft = cx.code.types[ua.type.value].definition
    fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=ua.type.value)
    b = B(fb)
    r = fb.reg(ft.ret.value)
    fb.op('Call1', dst=r, fun=ua.findex.value, arg0=0)
    guard = fb.try_()
    fb.op('JTrue', cond=r, offset='end')
    fb.op('JNull', reg=0, offset='end')
    st = b.field(0, 'entity')
    fb.op('JNull', reg=st, offset='end')
    fb.op('JFalse', cond=b.is_a(st, 'ent.Structure'), offset='end')  # the component's entity is typed Entity
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', b.cast(st, 'ent.Structure')), offset='end')
    fb.op('Bool', dst=r, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('entity', '@owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'base-alarm': 1}
