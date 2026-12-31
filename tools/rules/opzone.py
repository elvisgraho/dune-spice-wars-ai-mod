"""Operation zones (`opz`): our armies leave a zone under an area operation that wears units down, unless staying wins more.

Why: the game has two such operations (data `mission` / `trait` sheets). Toxic Vapors (Harkonnen, trait `TToxicVapors` on the
zone, `TToxicVapors_Armies` on each non-mechanical army inside: no regeneration, -0.3 life per day = 1% / s) and Orbital Strike
(Corrino, zone trait `OrbitalStrike`: a missile ship fires every 2-6 s at ground units, area 7, friendly fire; units, villages
and main bases). Both last 3 days (~90 s). Vanilla never reacts: its units stand in the zone until the operation ends
(vanilla Harkonnen casts vapors around its own sieges, a human may cast either anywhere). No one of ours moved an army for it.

aimod_opzone(mil, dt), tick chain after leash, every OPZ_T s per faction, over our armies (not harvesters). An army is
under an operation when it carries `TToxicVapors_Armies` or its zone carries `OrbitalStrike` (Object.hasTrait via
TraitsManager.has). Facts per army: `left` = the zone application's end (TraitsManager.getAppEndTime of the application of
that trait id on the zone) - now, OPZ_OP_T when none is found; `rate` = life share lost per s = the larger of the operation's
data rate (OPZ_VAPOR_RATE / OPZ_ORB_RATE) and the loss seen since the last sample (maps `opzl` / `opzt`, at most
OPZ_NEAR_T x OPZ_T old); `ex` = the walk out: half the way to the nearest neighbour zone's centre (not under an operation;
a zone of a faction at war with us counts DETOUR farther) at CONTEST_SPD.
Decision (first match):
  - not ours to move: another emergency owner holds it (common `_emerg_held`: the rotation), a worm flee holds it
    (aimod_wormonly), it is on an en-route strike (strike_fresh), or the base-kill campaign claimed it (_campaign_owned):
    choice rot / worm / strike / camp, no Move.
    Those owners decide for themselves; this rule never fights them.
  - a Move of this rule is under way (OPZ_RESEND_T s, map `opzm`): nothing.
  - occupying an enemy / neutral structure (Army.occupiedStructure, owner not ours): value of staying = the capture. eta =
    (1 - progress) / progress rate (map `opzp`, sampled like the loss); no sample yet: choice wait (decides next pass);
    progress frozen: eta infinite. Stays (choice siege) when life - rate x min(eta, left) >= OPZ_END_LIFE: the siege completes
    before the operation kills the army, or the operation ends first with the army alive.
  - otherwise leaves when staying costs more than walking out by OPZ_GAIN: min(life, rate x left) - min(life, rate x ex).
    Else choice stay (the operation is nearly over). No neighbour found: nodest.
A siege of ours in Action on another owner's structure is not dissolved: its order is paused (phase 0, `checkOrder` ignores it; map
`opzr`) with its armies, which walk out, and goes back to Action when the target's zone no longer carries the operation's trait
(134810 g1408: Fremen's 8-army Liberate of Harkonnen's Zay-dak lost 7 armies one by one to Toxic Vapors and ended). Unverified
live: that vanilla's termination checks leave a paused order alone.
Leaving: the shared emergency hold (`_emerg_set`, EMERG_OPZ, min(left, OPZ_HOLD_T) s) keeps every other rule off the army (vanilla micro,
`_skip_striking` rules, strike's march, claims and picks through `_claimed`) while it walks out; then the army leaves its AI order (`_order_of` + `_take_army`: the last army ends the order) and Moves to that neighbour
zone's centre (`_move_to`, which stamps `ourmv`: vanilla micro waits OUR_HOLD_T s). Row `opz` (f, a, op, left s, hp%, rpm%
life per minute, eta s (-1 not occupying, -2 no sample, 1048576 frozen), gain%, ex s, d to the destination, zx / zy zone
centre, ch): ch go (Move sent), fail (Move refused), stay, siege, wait, nodest, rot, worm, strike, camp; go / fail always
log, the rest once per army per OPZ_LOG_T s. In a trap."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import EMERG_OPZ, _emerg_set, _emerg_held
from rules.commands import _move_to, _take_army
from rules.strike import strike_fresh

OPZ_MOVED = 'opzm'  # army -> time of this rule's last Move
OPZ_LIFE = 'opzl'   # army -> life at the last sample
OPZ_TIME = 'opzt'   # army -> time of the last sample
OPZ_PROG = 'opzp'   # army -> capture progress at the last sample
OPZ_HELD = 'opzr'   # AIOrder -> time this rule paused it (siege in Action, its armies walked out of the operation)
OPZ_FROZEN = 1 << 20  # eta of a capture whose progress did not move


def _op_left(fb, b, cx, z, hid, now, left):
    """left (f64 reg) = seconds until the zone's longest running application of trait `hid` (String reg) ends; OPZ_OP_T
    when none has an end (TraitsManager.getAppEndTime null: not temporary). Falls through."""
    head, fin, done = _uid('olh'), _uid('olf'), _uid('old')
    fb.op('Mov', dst=left, src=b.const('f64', OPZ_OP_T))
    tm = b.call('ent.Object.get_traits', z)
    fb.op('JNull', reg=tm, offset=done)
    arr = b.cast(fb.get(tm, 'applications', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=done)
    i = fb.reg(cx.t('i32'))
    best, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    fb.op('Mov', dst=best, src=b.const('f64', -1))
    b.loop_head(head)
    fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=fin)
    app = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'logic.Application')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=app, offset=head)
    aid = b.field(app, 'id')
    fb.op('JNull', reg=aid, offset=head)
    fb.op('JNotEq', a=b.call('String.__compare', aid, fb.dyn(hid)), b=b.const('i32', 0), offset=head)
    fb.op('JNull', reg=b.field(app, 'style'), offset=head)
    et = b.call('logic.TraitsManager.getAppEndTime', tm, app)
    fb.op('JNull', reg=et, offset=head)
    fb.op('SafeCast', dst=q, src=et)
    fb.op('Sub', dst=q, a=q, b=now)
    fb.op('JSLte', a=q, b=best, offset=head)
    fb.op('Mov', dst=best, src=q)
    fb.op('JAlways', offset=head)
    fb.label(fin)
    fb.op('JSLt', a=best, b=b.const('f64', 0), offset=done)
    fb.op('Mov', dst=left, src=best)
    fb.label(done)


def build_opzone(cx, helpers):
    """aimod_opzone(mil, dt) (see module doc)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(state, 'time'))
    _tick(fb, b, cx, t, OPZ_T, 'end')
    arr, alen = _my_armies(fb, b, fac, 'end')
    mm, ml, mt, mp = (_global_map(fb, b, cx, n) for n in (OPZ_MOVED, OPZ_LIFE, OPZ_TIME, OPZ_PROG))
    mr = _global_map(fb, b, cx, OPZ_HELD)
    ox = fb.reg(cx.t('i32'))
    zero, neg, one = b.const('f64', 0), b.const('f64', -1), b.const('f64', 1)
    i, k = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    f64s = [fb.reg(cx.t('f64')) for _ in range(26)]
    (life, left, rate, obs, dflt, dt, q, l0, t0, p0, pr, eta, gain, ex, dd, zcx, zcy, bk, bd2, bx, by, key, d2, tmp,
     ls, lg) = f64s
    has_s, ok, wo = (fb.reg(cx.t('bool')) for _ in range(3))
    hid, ch = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    ae = fb.reg(cx.t('ent.Entity'))
    oe = fb.reg(cx.t('ent.Entity'))
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    a = _army_loop(fb, b, arr, alen, i, 'oa', 'end')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='oa')
    fb.op('Mov', dst=ae, src=a)
    for r_ in f64s:  # every path reads defined registers (a skip path logs the row, the walk reads the destination)
        fb.op('Mov', dst=r_, src=zero)
    # a siege this rule paused (below): once the operation has left the target's zone (the zone's own traits, no timer of ours) the order
    # goes back to Action; vanilla then sends its idle armies in again (checkActionOrder, f@8198: an idle order army without
    # a target gets `doAction(ArmySiege)`)
    _order_of(fb, b, cx, fac, a, o, 'oz_nrs')
    fb.op('JNotEq', a=b.field(o, 'phase'), b=b.const('i32', 0), offset='oz_nrs')
    rv0 = b.call('haxe.ds.ObjectMap.get', mr, fb.dyn(o))
    fb.op('JNull', reg=rv0, offset='oz_nrs')  # not paused by us
    rtg = b.call('logic.ai.AIOrder.getTarget', o)
    fb.op('JNull', reg=rtg, offset='oz_rs')
    rtz = b.call('ent.Entity.get_zone', rtg)
    fb.op('JNull', reg=rtz, offset='oz_rs')
    _has_trait(fb, b, cx, rtz, 'TToxicVapors', 'oz_nrs')
    _has_trait(fb, b, cx, rtz, 'OrbitalStrike', 'oz_nrs')
    fb.label('oz_rs')
    b.call('logic.ai.AIOrder.changePhase', o, b.const('i32', ACTION))
    b.call('haxe.ds.ObjectMap.remove', mr, fb.dyn(o))
    fb.label('oz_nrs')
    z = b.call('ent.Entity.get_zone', a)
    fb.op('JNull', reg=z, offset='oa')
    # under an operation: the army's own affliction (mechanical units are spared Toxic Vapors) or the zone's missile trait
    _has_trait(fb, b, cx, a, 'TToxicVapors_Armies', 'oz_hv')
    _has_trait(fb, b, cx, z, 'OrbitalStrike', 'oz_ho')
    fb.op('JAlways', offset='oa')
    fb.label('oz_hv')
    fb.op('Mov', dst=hid, src=fb.string('TToxicVapors'))
    fb.op('Mov', dst=dflt, src=_ratio(fb, b, OPZ_VAPOR_RATE))
    fb.op('JAlways', offset='oz_hz')
    fb.label('oz_ho')
    fb.op('Mov', dst=hid, src=fb.string('OrbitalStrike'))
    fb.op('Mov', dst=dflt, src=_ratio(fb, b, OPZ_ORB_RATE))
    fb.label('oz_hz')
    for r_ in (gain, ex, dd, zcx, zcy, obs):
        fb.op('Mov', dst=r_, src=zero)
    fb.op('Mov', dst=eta, src=neg)
    fb.op('Bool', dst=has_s, value=False)
    zc = b.call('ent.Zone.getCenter', z)
    fb.op('JNull', reg=zc, offset='oz_nzc')
    fb.op('Mov', dst=zcx, src=b.field(zc, 'x'))
    fb.op('Mov', dst=zcy, src=b.field(zc, 'y'))
    fb.label('oz_nzc')
    fb.op('Mov', dst=life, src=b.call('ent.Entity.get_lifeRatio', a))
    _op_left(fb, b, cx, z, hid, t, left)
    # samples: loss rate, capture progress (read, then written)
    lv = b.call('haxe.ds.ObjectMap.get', ml, fb.dyn(a))
    tv = b.call('haxe.ds.ObjectMap.get', mt, fb.dyn(a))
    fb.op('JNull', reg=lv, offset='oz_nos')
    fb.op('JNull', reg=tv, offset='oz_nos')
    fb.op('SafeCast', dst=l0, src=lv)
    fb.op('SafeCast', dst=t0, src=tv)
    fb.op('Sub', dst=dt, a=t, b=t0)
    fb.op('JSLte', a=dt, b=zero, offset='oz_nos')
    fb.op('JSGt', a=dt, b=b.const('f64', OPZ_NEAR_T * OPZ_T), offset='oz_nos')
    fb.op('Bool', dst=has_s, value=True)
    fb.op('Sub', dst=q, a=l0, b=life)
    fb.op('JSLte', a=q, b=zero, offset='oz_nos')
    fb.op('SDiv', dst=obs, a=q, b=dt)
    fb.label('oz_nos')
    # occupying a structure of another owner: the capture is what staying wins
    pr_set = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=pr_set, value=False)
    occ = b.field(a, 'occupiedStructure')
    fb.op('JNull', reg=occ, offset='oz_nsg')
    fb.op('Mov', dst=oe, src=occ)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', oe), b=fac, offset='oz_nsg')  # resting home, not a siege
    sg = b.field(occ, 'siege')
    fb.op('JNull', reg=sg, offset='oz_nsg')
    fb.op('Mov', dst=pr, src=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg))
    fb.op('Bool', dst=pr_set, value=True)
    fb.op('Mov', dst=eta, src=b.const('f64', -2))
    pv = b.call('haxe.ds.ObjectMap.get', mp, fb.dyn(a))
    fb.op('JNull', reg=pv, offset='oz_nsg')
    fb.op('JFalse', cond=has_s, offset='oz_nsg')
    fb.op('SafeCast', dst=p0, src=pv)
    fb.op('Sub', dst=q, a=pr, b=p0)
    fb.op('JSLte', a=q, b=zero, offset='oz_frz')
    fb.op('SDiv', dst=q, a=q, b=dt)
    fb.op('Sub', dst=eta, a=one, b=pr)
    fb.op('SDiv', dst=eta, a=eta, b=q)
    fb.op('JAlways', offset='oz_nsg')
    fb.label('oz_frz')
    fb.op('Mov', dst=eta, src=b.const('f64', OPZ_FROZEN))
    fb.label('oz_nsg')
    b.call('haxe.ds.ObjectMap.set', ml, fb.dyn(a), fb.dyn(life))
    b.call('haxe.ds.ObjectMap.set', mt, fb.dyn(a), fb.dyn(t))
    fb.op('JFalse', cond=pr_set, offset='oz_nps')
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(a), fb.dyn(pr))
    fb.label('oz_nps')
    fb.op('Mov', dst=rate, src=dflt)
    fb.op('JSLte', a=obs, b=dflt, offset='oz_rk')
    fb.op('Mov', dst=rate, src=obs)
    fb.label('oz_rk')
    # not ours to move: each owner decides for its army
    fb.op('Bool', dst=ok, value=False)
    _emerg_held(fb, b, cx, a, ok, 'oz_nrot', not_owner=EMERG_OPZ)  # another emergency owner (rotation) holds it
    fb.op('Mov', dst=ch, src=fb.string('rot'))
    fb.op('JAlways', offset='oz_log')
    fb.label('oz_nrot')
    fb.op('Call1', dst=wo, fun=helpers['wormonly'], arg0=ae)
    fb.op('JFalse', cond=wo, offset='oz_nw')
    fb.op('Mov', dst=ch, src=fb.string('worm'))
    fb.op('JAlways', offset='oz_log')
    fb.label('oz_nw')
    fb.op('Bool', dst=wo, value=False)
    strike_fresh(fb, b, cx, a, wo, 'oz_nst')  # an en-route strike (not aimod_striking: that reads our own hold too)
    fb.op('Mov', dst=ch, src=fb.string('strike'))
    fb.op('JAlways', offset='oz_log')
    fb.label('oz_nst')
    # Transit campaign marchers CAN sidestep hostile Toxic Vapors / Orbital Strike zones, but units actively
    # hitting an enemy Main Base stay on the final base-kill.
    ft = b.call('ent.Entity.getFightingTarget', ae)
    fb.op('JNull', reg=ft, offset='oz_nc')
    fts = b.as_a(ft, 'ent.Structure', 'oz_nc')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', fts), offset='oz_nc')
    fb.op('Mov', dst=ch, src=fb.string('camp'))
    fb.op('JAlways', offset='oz_log')
    fb.label('oz_nc')
    # a Move of ours is on its way
    _age(fb, b, cx, mm, a, t, 'oz_nmv', dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', OPZ_RESEND_T), offset='oa')
    fb.label('oz_nmv')
    # value of staying: the capture completes before the operation kills the army
    fb.op('JSGte', a=eta, b=zero, offset='oz_eta')
    fb.op('JSGte', a=eta, b=neg, offset='oz_ns')  # -1: not occupying
    fb.op('Mov', dst=ch, src=fb.string('wait'))  # -2: occupying, no progress sample yet
    fb.op('JAlways', offset='oz_log')
    fb.label('oz_eta')
    fb.op('Mov', dst=q, src=eta)
    fb.op('JSLte', a=q, b=left, offset='oz_mn')
    fb.op('Mov', dst=q, src=left)
    fb.label('oz_mn')
    fb.op('Mul', dst=q, a=q, b=rate)
    fb.op('Sub', dst=q, a=life, b=q)
    fb.op('JSLt', a=q, b=_ratio(fb, b, OPZ_END_LIFE), offset='oz_ns')
    fb.op('Mov', dst=ch, src=fb.string('siege'))
    fb.op('JAlways', offset='oz_log')
    fb.label('oz_ns')
    # destination: the nearest neighbour zone with no operation (an at-war owner's zone DETOUR farther)
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset='oz_nd')
    fb.op('Mov', dst=bk, src=b.const('f64', 1 << 30))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('oz_nb')
    fb.op('JSGte', a=k, b=b.field(nb, 'length'), offset='oz_nbd')
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', nb, k), 'ent.Zone')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=nz, offset='oz_nb')
    _has_trait(fb, b, cx, nz, 'TToxicVapors', 'oz_nb')
    _has_trait(fb, b, cx, nz, 'OrbitalStrike', 'oz_nb')
    cc = b.call('ent.Zone.getCenter', nz)
    fb.op('JNull', reg=cc, offset='oz_nb')
    cxx, cyy = b.field(cc, 'x'), b.field(cc, 'y')
    _dist2(fb, b, a, cxx, cyy, d2, tmp)
    fb.op('Mov', dst=key, src=d2)
    nopen = _uid('ozp')
    zo = b.field(nz, 'owner')
    fb.op('JNull', reg=zo, offset=nopen)
    fb.op('JEq', a=zo, b=fac, offset=nopen)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, zo), offset=nopen)
    fb.op('Add', dst=key, a=key, b=b.const('f64', DETOUR * DETOUR))
    fb.label(nopen)
    fb.op('JSGte', a=key, b=bk, offset='oz_nb')
    fb.op('Mov', dst=bk, src=key)
    fb.op('Mov', dst=bd2, src=d2)
    fb.op('Mov', dst=bx, src=cxx)
    fb.op('Mov', dst=by, src=cyy)
    fb.op('JAlways', offset='oz_nb')
    fb.label('oz_nbd')
    fb.op('JSGte', a=bk, b=b.const('f64', 1 << 29), offset='oz_nd')
    # the walk out against the wear left (half the way to the next centre is the border)
    fb.op('Mov', dst=dd, src=b.call('hxd.$Math.sqrt', bd2))
    fb.op('Mul', dst=ex, a=dd, b=_ratio(fb, b, 0.5))
    fb.op('SDiv', dst=ex, a=ex, b=b.const('f64', CONTEST_SPD))
    fb.op('Mul', dst=ls, a=rate, b=left)
    fb.op('JSLte', a=ls, b=life, offset='oz_ls')
    fb.op('Mov', dst=ls, src=life)
    fb.label('oz_ls')
    fb.op('Mul', dst=lg, a=rate, b=ex)
    fb.op('JSLte', a=lg, b=life, offset='oz_lg')
    fb.op('Mov', dst=lg, src=life)
    fb.label('oz_lg')
    fb.op('Sub', dst=gain, a=ls, b=lg)
    fb.op('JSGte', a=gain, b=_ratio(fb, b, OPZ_GAIN), offset='oz_go')
    fb.op('Mov', dst=ch, src=fb.string('stay'))
    fb.op('JAlways', offset='oz_log')
    fb.label('oz_nd')
    fb.op('Mov', dst=ch, src=fb.string('nodest'))
    fb.op('JAlways', offset='oz_log')
    fb.label('oz_go')
    fb.op('Mov', dst=ch, src=fb.string('go'))
    _order_of(fb, b, cx, fac, a, o, 'oz_noo')
    # a siege of ours in Action on a structure of another owner: the order is paused (phase 0: checkOrder does nothing for it,
    # f@8193) with its armies, so they don't walk back in as idle order armies; the resume above ends it. Any other order
    # loses the army as before
    fb.op('EnumIndex', dst=ox, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ox, b=b.const('i32', MILITARY), offset='oz_dis')
    ott = b.field(o, 'targetType')
    fb.op('JNull', reg=ott, offset='oz_dis')
    fb.op('EnumIndex', dst=ox, value=ott)
    fb.op('JNotEq', a=ox, b=b.const('i32', T_STRUCT), offset='oz_dis')
    fb.op('JNotEq', a=b.field(o, 'phase'), b=b.const('i32', 0), offset='oz_act')
    # already paused by this rule (another army of it walking out): the order stays as it is
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mr, fb.dyn(o)), offset='oz_dis')
    fb.op('JAlways', offset='oz_mv')
    fb.label('oz_act')
    fb.op('JNotEq', a=b.field(o, 'phase'), b=b.const('i32', ACTION), offset='oz_dis')
    otg = b.call('logic.ai.AIOrder.getTarget', o)
    fb.op('JNull', reg=otg, offset='oz_dis')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', otg), b=fac, offset='oz_dis')
    b.call('logic.ai.AIOrder.changePhase', o, b.const('i32', 0))
    b.call('haxe.ds.ObjectMap.set', mr, fb.dyn(o), fb.dyn(t))
    fb.op('JAlways', offset='oz_mv')
    fb.label('oz_dis')
    _take_army(fb, b, cx, o, a)
    fb.label('oz_noo')
    fb.label('oz_mv')
    _move_to(fb, b, cx, a, bx, by, fac, rejected='oz_rej')
    b.call('haxe.ds.ObjectMap.set', mm, fb.dyn(a), fb.dyn(t))
    fb.op('Mov', dst=q, src=left)  # held (common `_emerg_set`) for the rest of the operation, at most OPZ_HOLD_T
    fb.op('JSLte', a=q, b=b.const('f64', OPZ_HOLD_T), offset='oz_hd')
    fb.op('Mov', dst=q, src=b.const('f64', OPZ_HOLD_T))
    fb.label('oz_hd')
    _emerg_set(fb, b, cx, a, EMERG_OPZ, q)
    fb.op('JAlways', offset='oz_logf')
    fb.label('oz_rej')
    fb.op('Mov', dst=ch, src=fb.string('fail'))
    fb.op('JAlways', offset='oz_logf')
    fb.label('oz_log')
    _throttle(fb, b, cx, 'opzlog', a, OPZ_LOG_T, 'oa')
    fb.label('oz_logf')
    rpm = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=rpm, a=rate, b=b.const('f64', 60))
    _log_ev(fb, b, cx, helpers, 'opz', [('f', fb.get(fac, 'kind')), ('a', ae), ('op', hid), ('left', left),
                                        ('hp%', life), ('rpm%', rpm), ('eta', eta), ('gain%', gain), ('ex', ex),
                                        ('d', dd), ('zx', zcx), ('zy', zcy), ('ch', ch)])
    fb.op('JAlways', offset='oa')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
