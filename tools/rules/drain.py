"""Siege drain (`drain`): a siege in Action whose armies wear down without a fight we see is called off.

Why: Fremen's 16-army Annex of Harkonnen's Zay-nit (match 2026-10-03 23:08, 38:44-41:59) sat in Action 3 min
while turret fire and unseen armies took every army from 100% to 4-30% life, then 13 of them died within 12 s.
The fight retreat check never fired: the warzone balance read 1.0 (no enemy army power found), so nothing judged
the siege lost.

aimod_drain(mil, dt), in the tick chain every DRAIN_CHECK s: each of our Military orders on a structure in Action
whose capture progress there < DRAIN_PR and whose militia still stands (aimod_militia > 0) or at-war guns other than
its own cover it (aimod_cover > 0: the wear is the guns; Fremen at Arkkhelon under Arrakeen) is judged per army (user):
an army is worn when its life < DRAIN_HP and at least DRAIN_DROP below its life when first seen in this order's Action
(maps `drain0a` army -> life, `drain0o` army -> order). Worn armies leave the order (removeUnit; never the last one;
they heal through vanilla) while the rest keep capturing (log `drain` act split, n of), but only while the healthy
ones hold the target alone (battle forecast over DRAIN_FC_T with them >= DRAIN_KEEP; else log `drain` act hold and
the worn ones stay). Every army left worn: the order
is cancelled and the target goes into lost-siege memory (`slost`, no second assault the same way for LOST_T; a neutral
village gets `nbump` instead). Logs `drain` act cancel (f, s, hp% mean now, hp0% mean start, pr% progress, n armies)."""
from rules.commands import _move_to, _order_change, _take_army
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.microflee import flee_owned, record_flee
from rules.strand import _nearest_home
from rules.tasks import _pay_row

DRAIN_CHECK = 2
DRAIN_FC_T = 60     # s: the forecast window for the healthy armies left holding a capture after a split
DRAIN_KEEP = 1.0    # ... they must hold at least an even fight, else the worn armies stay with them
DRAIN_SMALL_N = 2   # orders with <= this many armies never peel a non-critical unit (leaving 1 triggers vanilla retreat)
DRAIN_SMALL_AVG = 0.45  # ... while order mean HP >= this ...
DRAIN_SMALL_HP = 0.30   # ... and the worn unit's own HP >= this (not about to die)
DRAIN_EARLY_HP = 0.15   # ... lowered to this on uncontested neutral 2-unit captures (1st-2nd village or 3x crush)
DRAIN_CRUSH = 3.0   # overwhelmingly won siege (order power >= 3x remaining enemy/militia): finish instead of peeling
DRAIN_CRUSH_HP = 0.35   # ... while the worn unit's HP >= this (still peel below this to prevent deaths)
DRAIN_PULL_HP = 0.60    # cancel disengage: actively pull surviving units below this HP ratio out of melee


def _disengage_home(fb, b, cx, helpers, fac, army, t, u):
    """Move surviving `army` to nearest safe own structure (fallback: main base) via `_move_to` to leave melee."""
    done, fb_mb, go = u + 'd', u + 'm', u + 'g'
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', army), offset=done)
    flee_owned(fb, b, cx, army, t, u + 'free')
    fb.op('JAlways', offset=done)
    fb.label(u + 'free')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=army)
    near, nd = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('f64'))
    _nearest_home(fb, b, cx, helpers, fac, army, ae, near, nd, fb_mb, u)
    fb.op('JAlways', offset=go)
    fb.label(fb_mb)
    mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb, offset=done)
    fb.op('Mov', dst=near, src=mb)
    fb.label(go)
    # The generic Move hold expires in melee. Protect the walk to the actual snapped
    # destination so the old fight cannot immediately pull a wounded unit back.
    sx, sy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _move_to(fb, b, cx, army, b.field(near, 'posx'), b.field(near, 'posy'), fac,
             rejected=done, sent_point=(sx, sy))
    record_flee(fb, b, cx, army, sx, sy, t)
    # The army left the capture. Its previous return-to-village walk is obsolete.
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'clt'), fb.dyn(army))
    fb.label(done)


def build_drain(cx, helpers, militia, cover):
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _tick(fb, b, cx, t, DRAIN_CHECK, 'end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    k, ix, j, n, hg, ng = (fb.reg(cx.t('i32')) for _ in range(6))
    avg, h0, pr, q, nf, hfc, afc = (fb.reg(cx.t('f64')) for _ in range(7))
    t_true, crush, small_ok, neut_hold, occ_req, hx_gnd = (fb.reg(cx.t('bool')) for _ in range(6))
    fb.op('Bool', dst=t_true, value=True)
    cvn, cvf = fb.reg(cx.t('hl.types.ArrayObj')), fb.reg(cx.t('bool'))
    fb.op('Null', dst=cvn)
    fb.op('Bool', dst=cvf, value=False)
    zero = b.const('f64', 0)
    fb.op('Mov', dst=hfc, src=zero)
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    tgt = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=k, src=b.field(orders, 'length'))
    b.loop_head('o')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='end')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    fb.op('Mov', dst=o, src=b.cast(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder'))
    fb.op('JNull', reg=o, offset='o')
    fb.op('EnumIndex', dst=ix, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset='o')
    fb.op('JNotEq', a=b.field(o, 'phase'), b=b.const('i32', ACTION), offset='o')
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset='o')
    fb.op('EnumIndex', dst=ix, value=tt)
    fb.op('JNotEq', a=ix, b=b.const('i32', T_STRUCT), offset='o')
    fb.op('Mov', dst=tgt, src=b.call('logic.ai.AIOrder.getTarget', o))
    fb.op('JNull', reg=tgt, offset='o')
    s = b.as_a(tgt, 'ent.Structure', 'o')
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='o')
    # gates: the capture isn't under way (a capture progressing: the fight was won) and something is wearing them
    fb.op('Mov', dst=pr, src=zero)
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset='np')
    fb.op('Mov', dst=pr, src=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg))
    fb.label('np')
    fb.op('JSGte', a=pr, b=_ratio(fb, b, DRAIN_PR), offset='o')
    # militia dead = the fight is won (armies `release` freed then look like dead ones: Smugglers' Ubtar 03:12 and
    # Atreides' Qadlulah 05:06 were cancelled at 7-12% capture with no defender left)
    fb.op('Call1', dst=q, fun=militia, arg0=s)
    fb.op('JSGt', a=q, b=zero, offset='dr_go')
    # ... unless enemy guns cover the target (not its own turrets): the wear is the guns, the militia is long dead
    # (Fremen's Annex of Arkkhelon under Arrakeen's guns: vanilla's balance read 4-23 while 15 armies lost 86%, 5 dead)
    fb.op('CallN', dst=q, fun=cover, args=[fac, tgt, tgt, cvf, cvn])
    fb.op('JSLte', a=q, b=zero, offset='o')
    fb.label('dr_go')
    # per army (user: judge each army, not everybody at once): an army is worn when its life is below DRAIN_HP and
    # at least DRAIN_DROP below where it stood when first seen in this order's Action (maps `drain0a` army -> life,
    # `drain0o` army -> order). Worn armies leave the order (they heal through vanilla) while the others keep
    # capturing; the order is cancelled only when every army left is worn (Fremen's 8 armies at Atreides' Sad-po,
    # mean life 76% -> 44%, were all called off while some still stood)
    m0a, m0o = _global_map(fb, b, cx, 'drain0a'), _global_map(fb, b, cx, 'drain0o')
    nw, nh = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    lr, st = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=nw, src=b.const('i32', 0))
    fb.op('Mov', dst=nh, src=b.const('i32', 0))
    fb.op('Mov', dst=avg, src=zero)
    fb.op('Mov', dst=h0, src=zero)
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('u')
    fb.op('JSGte', a=j, b=b.field(units, 'length'), offset='ud')
    a = b.cast(b.call('hl.types.ArrayObj.getDyn', units, j), 'ent.Army')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=a, offset='u')
    fb.op('Incr', dst=n)
    fb.op('Mov', dst=lr, src=b.call('ent.Entity.get_lifeRatio', a))
    fb.op('Add', dst=avg, a=avg, b=lr)
    ov = b.call('haxe.ds.ObjectMap.get', m0o, fb.dyn(a))
    fb.op('JNotEq', a=ov, b=fb.dyn(o), offset='u_new')
    sv = b.call('haxe.ds.ObjectMap.get', m0a, fb.dyn(a))
    fb.op('JNull', reg=sv, offset='u_new')
    fb.op('SafeCast', dst=st, src=sv)
    fb.op('JAlways', offset='u_has')
    fb.label('u_new')
    b.call('haxe.ds.ObjectMap.set', m0o, fb.dyn(a), fb.dyn(o))
    b.call('haxe.ds.ObjectMap.set', m0a, fb.dyn(a), fb.dyn(lr))
    fb.op('Mov', dst=st, src=lr)
    fb.label('u_has')
    fb.op('Add', dst=h0, a=h0, b=st)
    fb.op('JSGte', a=lr, b=_ratio(fb, b, DRAIN_HP), offset='u_ok')
    fb.op('Sub', dst=q, a=st, b=lr)
    fb.op('JSLt', a=q, b=_ratio(fb, b, DRAIN_DROP), offset='u_ok')
    fb.op('Incr', dst=nw)
    fb.op('JAlways', offset='u')
    fb.label('u_ok')
    fb.op('Incr', dst=nh)
    fb.op('JAlways', offset='u')
    fb.label('ud')
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='o')
    fb.op('ToSFloat', dst=nf, src=n)
    fb.op('SDiv', dst=avg, a=avg, b=nf)
    fb.op('SDiv', dst=h0, a=h0, b=nf)
    fb.op('JSLte', a=nw, b=b.const('i32', 0), offset='o')
    fb.op('JSLte', a=nh, b=b.const('i32', 0), offset='dr_all')
    # the split leaves the healthy ones holding the capture alone: only while they hold it (the battle forecast at the
    # target over DRAIN_FC_T with the healthy armies only >= DRAIN_KEEP), else the worn ones stay with them (user:
    # Atreides' Liberate of Taliel, mid map, split 8 -> 6 at 23:38, trickled to 3 and finished with 1 army after a
    # 698k counter; leaving one army alone is worse than keeping a worn stack together). Log `drain` act hold
    # Occupation sieges on non-main-base structures must keep >=1 live mobile ground (!isFlying && !isDeployed) unit;
    # splitting off the last mobile ground unit would leave flyers or immobile deployed drones alone unable to occupy.
    fb.op('Bool', dst=occ_req, value=False)
    fb.op('JNull', reg=fb.get(o, 'siegeAction'), offset='occ_d')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset='occ_d')
    fb.op('Bool', dst=occ_req, value=True)
    fb.label('occ_d')
    hl_ = _new_array(fb, b, cx)
    fb.op('Mov', dst=hg, src=b.const('i32', 0))
    fb.op('Mov', dst=ng, src=b.const('i32', 0))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('hk')
    fb.op('JSGte', a=j, b=b.field(units, 'length'), offset='hkd')
    hx = b.cast(b.call('hl.types.ArrayObj.getDyn', units, j), 'ent.Army')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=hx, offset='hk')
    fb.op('Bool', dst=hx_gnd, value=False)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', hx), offset='hk_g0')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', hx), offset='hk_g0')
    fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', hx), offset='hk_g0')
    fb.op('Bool', dst=hx_gnd, value=True)
    fb.op('Incr', dst=ng)
    fb.label('hk_g0')
    # kept unless worn, the split's own test (life < DRAIN_HP and >= DRAIN_DROP below its start; review: dropping every
    # army under DRAIN_HP read the forecast low and held too often)
    hlr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hlr, src=b.call('ent.Entity.get_lifeRatio', hx))
    fb.op('JSGte', a=hlr, b=_ratio(fb, b, DRAIN_HP), offset='hk_keep')
    hsv = b.call('haxe.ds.ObjectMap.get', m0a, fb.dyn(hx))
    fb.op('JNull', reg=hsv, offset='hk_keep')
    hst = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=hst, src=hsv)
    fb.op('Sub', dst=hst, a=hst, b=hlr)
    fb.op('JSGte', a=hst, b=_ratio(fb, b, DRAIN_DROP), offset='hk')  # worn: leaves with the split
    fb.label('hk_keep')
    b.call('hl.types.ArrayObj.push', hl_, fb.dyn(hx))
    fb.op('JFalse', cond=hx_gnd, offset='hk')
    fb.op('Incr', dst=hg)
    fb.op('JAlways', offset='hk')
    fb.label('hkd')
    fb.op('JFalse', cond=occ_req, offset='hk_fc')
    fb.op('JSLte', a=hg, b=b.const('i32', 0), offset='dr_all')
    fb.label('hk_fc')
    fb.op('CallN', dst=hfc, fun=helpers['forecast'], args=[fac, tgt, b.const('f64', DRAIN_FC_T), t_true, hl_])
    fb.op('JSGte', a=hfc, b=_ratio(fb, b, DRAIN_KEEP), offset='split')
    fb.label('dr_hold')
    _throttle(fb, b, cx, 'drainh', o, 30, 'o')
    _log_ev(fb, b, cx, helpers, 'drain', [('f', fb.get(fac, 'kind')), ('act', 'hold'), ('s', tgt), ('hp%', avg),
                                          ('fc%', hfc), ('n', fb.dyn(nw)), ('of', fb.dyn(n))])
    fb.op('JAlways', offset='o')
    fb.label('split')
    # Finish guard: never peel a non-critical unit off a <= 2-army siege (leaves 1 -> vanilla retreat) or a 3x-crushed fight
    fb.op('Bool', dst=small_ok, value=False)
    fb.op('JSGt', a=n, b=b.const('i32', DRAIN_SMALL_N), offset='sm_d')
    fb.op('JSLt', a=avg, b=_ratio(fb, b, DRAIN_SMALL_AVG), offset='sm_d')
    fb.op('Bool', dst=small_ok, value=True)
    fb.label('sm_d')
    fb.op('Bool', dst=crush, value=True)
    fb.op('JSGte', a=hfc, b=_ratio(fb, b, DRAIN_CRUSH), offset='cr_d')
    fb.op('CallN', dst=afc, fun=helpers['forecast'], args=[fac, tgt, b.const('f64', DRAIN_FC_T), t_true, units])
    fb.op('JSGte', a=afc, b=_ratio(fb, b, DRAIN_CRUSH), offset='cr_d')
    fb.op('Bool', dst=crush, value=False)
    fb.label('cr_d')
    # Uncontested neutral 2-unit capture guard: do not peel down to 1 unit on an uncontested neutral village
    # during the 1st-2nd village opening or a 3x-crushed finish unless the unit is about to die (< DRAIN_EARLY_HP).
    fb.op('Bool', dst=neut_hold, value=False)
    fb.op('JFalse', cond=small_ok, offset='nh_d')
    _neutral_village(fb, b, cx, tgt, 'nh_d')
    fb.op('CallN', dst=q, fun=cover, args=[fac, tgt, tgt, cvf, cvn])
    fb.op('JSGt', a=q, b=zero, offset='nh_d')
    fb.op('Call3', dst=q, fun=helpers['threat'], arg0=fac, arg1=tgt, arg2=b.const('f64', LOCAL))
    fb.op('JSGt', a=q, b=zero, offset='nh_d')
    fb.op('JTrue', cond=crush, offset='nh_y')
    nvs = b.call('ent.Faction.getVillages', fac)
    fb.op('JNull', reg=nvs, offset='nh_d')
    fb.op('JSGte', a=b.field(nvs, 'length'), b=b.const('i32', EARLY_VILLAGES), offset='nh_d')
    fb.label('nh_y')
    fb.op('Bool', dst=neut_hold, value=True)
    fb.label('nh_d')
    # split: the worn ones leave, backwards (removeUnit shrinks the list), never the last army
    ns = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ns, src=b.const('i32', 0))
    fb.op('Mov', dst=j, src=b.field(units, 'length'))
    b.loop_head('sp')
    fb.op('JSLte', a=j, b=b.const('i32', 0), offset='spd')
    fb.op('Sub', dst=j, a=j, b=b.const('i32', 1))
    x = b.as_a(b.call('hl.types.ArrayObj.getDyn', units, j), 'ent.Army', 'sp')
    fb.op('JSLte', a=b.field(units, 'length'), b=b.const('i32', 1), offset='spd')
    fb.op('Mov', dst=lr, src=b.call('ent.Entity.get_lifeRatio', x))
    fb.op('JSGte', a=lr, b=_ratio(fb, b, DRAIN_HP), offset='sp')
    sv2 = b.call('haxe.ds.ObjectMap.get', m0a, fb.dyn(x))
    fb.op('JNull', reg=sv2, offset='sp')
    fb.op('SafeCast', dst=st, src=sv2)
    fb.op('Sub', dst=q, a=st, b=lr)
    fb.op('JSLt', a=q, b=_ratio(fb, b, DRAIN_DROP), offset='sp')
    fb.op('JFalse', cond=neut_hold, offset='sp_sm')
    fb.op('JSGte', a=lr, b=_ratio(fb, b, DRAIN_EARLY_HP), offset='sp')
    fb.label('sp_sm')
    fb.op('JFalse', cond=small_ok, offset='sp_cr')
    fb.op('JSGte', a=lr, b=_ratio(fb, b, DRAIN_SMALL_HP), offset='sp')
    fb.label('sp_cr')
    fb.op('JFalse', cond=crush, offset='sp_go')
    fb.op('JSGte', a=lr, b=_ratio(fb, b, DRAIN_CRUSH_HP), offset='sp')
    fb.label('sp_go')
    fb.op('JFalse', cond=occ_req, offset='sp_rm')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', x), offset='sp_rm')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', x), offset='sp_rm')
    fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', x), offset='sp_rm')
    fb.op('JSLte', a=ng, b=b.const('i32', 1), offset='sp')
    fb.op('Sub', dst=ng, a=ng, b=b.const('i32', 1))
    fb.label('sp_rm')
    _take_army(fb, b, cx, o, x)
    b.call('haxe.ds.ObjectMap.remove', m0o, fb.dyn(x))
    b.call('haxe.ds.ObjectMap.remove', m0a, fb.dyn(x))
    _disengage_home(fb, b, cx, helpers, fac, x, t, 'dsp')
    fb.op('Incr', dst=ns)
    fb.op('JAlways', offset='sp')
    fb.label('spd')
    fb.op('JSLte', a=ns, b=b.const('i32', 0), offset='dr_hold')
    _log_ev(fb, b, cx, helpers, 'drain', [('f', fb.get(fac, 'kind')), ('act', 'split'), ('s', tgt), ('hp%', avg),
                                          ('hp0%', h0), ('pr%', pr), ('n', fb.dyn(ns)), ('of', fb.dyn(n))])
    fb.op('JAlways', offset='o')
    fb.label('dr_all')
    # Finish guard: if all armies are worn but >= DRAIN_CRUSH_HP and order crushes >= 3x, hold to finish
    fb.op('JSLt', a=avg, b=_ratio(fb, b, DRAIN_CRUSH_HP), offset='dr_can')
    fb.op('CallN', dst=afc, fun=helpers['forecast'], args=[fac, tgt, b.const('f64', DRAIN_FC_T), t_true, units])
    fb.op('JSLt', a=afc, b=_ratio(fb, b, DRAIN_CRUSH), offset='dr_can')
    fb.op('Mov', dst=hfc, src=afc)
    fb.op('JAlways', offset='dr_hold')
    fb.label('dr_can')
    nb = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=nb, value=False)
    # a neutral village (militia only): no fear memory, a little more next time (user; `nbump`, common._nbump):
    # Harkonnen's first Annex (Kar-nun) drained at 1:04 kept its only Annex candidate out for 15 min
    _neutral_village(fb, b, cx, tgt, 'dr_lost')
    _nbump_mark(fb, b, cx, fac, tgt, t)
    fb.op('Bool', dst=nb, value=True)
    fb.op('JAlways', offset='dr_log')
    fb.label('dr_lost')
    _slost_set(fb, b, cx, fac, tgt, t)
    fb.label('dr_log')
    _log_ev(fb, b, cx, helpers, 'drain', [('f', fb.get(fac, 'kind')), ('s', tgt), ('hp%', avg), ('hp0%', h0),
                                          ('pr%', pr), ('n', fb.dyn(n)), ('bump', nb), ('act', 'cancel')])
    _pay_row(fb, b, cx, helpers, o, 'drain')  # a paid capture's cancel: what it would refund (docs/LOG-CONTRACT.md `apay`)
    # Snapshot surviving low-HP units before stop (stop empties o.units) so we can pull them out of melee right after.
    pull_u = _new_array(fb, b, cx)
    pj = fb.reg(cx.t('i32'))
    pu = _army_loop(fb, b, units, b.field(units, 'length'), pj, 'dcp_c', 'dcp_cd')
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', pu), b=_ratio(fb, b, DRAIN_PULL_HP), offset='dcp_c')
    b.call('hl.types.ArrayObj.push', pull_u, fb.dyn(pu))
    fb.op('JAlways', offset='dcp_c')
    fb.label('dcp_cd')
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    _order_change(fb, b, cx, o, 'stop', cancel)
    pu2 = _army_loop(fb, b, pull_u, b.field(pull_u, 'length'), pj, 'dcp_m', 'end')
    _disengage_home(fb, b, cx, helpers, fac, pu2, t, 'dcp')
    fb.op('JAlways', offset='dcp_m')  # one per tick: the order list changed
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
