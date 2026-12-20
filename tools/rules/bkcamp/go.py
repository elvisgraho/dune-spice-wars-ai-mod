"""Base-kill campaign section: the go (re-claims, the strike point, gather / approach, the foothold hold, the strike
commit)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.commands import _move_to
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.bkcamp.member import BC_GUN_R
from rules.bkcamp.numbers import BC_AMP_K, BC_AMP_MIN, BC_D_FRESH
from rules.focus import struct_amp_units
from rules.bkcamp.screen import emit_kroute, emit_screen
from rules.bkcamp.ring import BC_KS_RING, _emit_ring
from rules.bkcamp.gobasis import GO_APPR_B, GO_PW_B

BC_AP_STEP = 25      # strike point: the staging -> base line sampled this often (our land's edge, deep desert)
BC_APPROACH = 250    # go: the strike point this far from the base (outside its guns, range 80), on our staging side;
                     # match 35: every Raze from 150 died InvalidRallySlots (the base's buildings leave no free
                     # slots), from 241-332 (matches 33 / 34) they reached Action
BC_RING_K = 1.0      # the go strikes once the members' ready power >= this x D ...
BC_RING_M = 0.7      # ... or >= this x the strongest member's M (most of the mustered force at the strike points) ...
BC_KS_DA_K = 0.6     # ... or the ring's power >= this x Da = D - Dg (the defender's armies; the guns only reach inside 80, the ring stands at 100). Match 141526: the Atreides
                     # power that engaged our armies at the ring (`retreat` en) was 416k-600k = 0.55-0.75 x Da, and the coalition's ring power peaked at 0.81 / 0.60 / 0.82 x Da in goes 1-3
                     # (never above 0.49 x D, which carries 600k of gun cover): the bar sits at parity with what meets the ring
BC_KS_DA_FLOOR = 150000  # ... Da never reads below this flat garrison floor (replaces 0.4 * D gun-cover inflation)
BC_HELD_FREE_T = 30  # an army held on its ground more than this many s before its stack's departure is free of the campaign (a guess)
BC_KS_GATHER_MAX = 120  # ... s after the stack was due on the ring (`kdue`: the go time + the longest walk of a member, map `bcgdu`) the wave enters
                     # whatever the ring holds (a ring under the floor ends the go). The clocks count from the planned arrival, not from a dispatch: the march is not a wait
BC_KS_SLIP_MAX = BC_FF_GO_T  # ... a member whose stack first leaves later than `kdue` moves the due to its landing time when the slip is at most this (the longest a capture hold keeps
                     # a member out, thresholds.py; killplan 20261218-082449: due 1255, left g1340, landing 1398 / 1420 = 143 / 165 s later); later: a straggler
BC_KS_PLATEAU = 60  # ... arrival plateau (`kstrike why plateau`): the ring + arriving power has not grown by BC_KS_GROW x the floor for this
                     # many s from BC_KS_DECIDE_T on: a ring at the floor strikes now, one under it ends the go (`kabort`), neither waits out
                     # the max (175800: 6 of 8 strikes went at the 10-day timeout, the ring formed in days 8-9 at best)
BC_KS_GROW = 0.05    # ... a growth counts at this share of the floor (BC_KS_DA_K x BC_KS_TO_K x Da)
BC_KS_RING_M = 0.65  # ... and the ring holds this x M (the strongest fresh member's) too (go 1 of match 152618 passed at 0.17 x M).
                     # Mass, not power, kills the base (REVERSING "Base-kill arithmetic": gun-limited, damage ~ N^2): killplan 20261217-004150
                     # struck at 0.42 x M (ring 501k of M 1.185M = 9-10 armies of ~24) and took 9.5k of 40k hp with the Breaches
                     # kit, so a kill needs 9 x sqrt(40000 / 9535) = 18.4 armies at once (15.4 with Defense Sabotage's x1.43
                     # army life): 15.4 / 24 = 0.64 of M. Below it the wave spends the kit and the armies for ~24% of the hp
BC_KS_ARR_R = 600    # ... an army that passes the gate within this of the ring point is still arriving (`arr`)
BC_ARR_PROG_T = BC_CLAIM_KEEP  # ... an arriving army must have shortened its remaining route within this many s (the arrival estimate, `gr_ar`)
BC_KS_TO_K = 0.5     # ... the ring commits at the timeout, the plateau and the decide time only with this x the Da bar (BC_KS_DA_K x Da): below
                     # it no strike (6 of 8 strikes of 20261216 went at the timeout, three with zero ring power) and the go restages
BC_KS_MELT = 0.1     # ... a ring below this share under its peak this go, holding the Da bar, strikes now (`kstrike why melt`): waiting on the
                     # mass or the arrivals it is fought where it stands. A guess (killplan 165117: 872k -> 757k -> 630k -> 467k -> 356k in 75 s)
BC_KS_SPD_MIN = 0.5  # ... the army speed read for a walk time counts within these shares of CONTEST_SPD (aw spd 6-8.4): a bad reading moves a
BC_KS_SPD_MAX = 2.0  # departure by at most a factor of two (a guess)
BC_DEP_TOL = BC_T * 0.5  # s: departure tolerance (half a pass cadence: rounds to nearest pass and eliminates IEEE-754 (t+gwk)-gwk > t stalls; 120413 Fremen g6155-6205)
BC_KS_DECIDE_T = 60   # ... from this many s after the stack was due, ring + arriving power under that floor ends the go at once (`kabort`): the armies
                     # are on the ring, and every second there is paid in supply (0.5-0.6 % of max a second, killplan 194621)
BC_DEPLOY_LEAD = 10.0  # s: 2 * deployTime + 2 departure lead for deployed / speed<1 deployables (C_Drone)
BC_UNDEPLOY_PAD = 15.0  # pre-undeploy idle campaign deployables when dist(z, be) > attackRange + this
BC_UNDEPLOY_T = 10     # s: per-army throttle on muster/pre-departure tryUndeploy
BC_SOLO_HARD_MIN = 320000.0  # solo minimum floor clamp (x sqrt(hp)); shared with phase.py
BC_KS_SOLO_FLOOR_K = 0.5     # solo ring floor share of BC_SOLO_HARD_MIN (x sqrt(hp)): 160k at 100% HP, ~121k at 57% HP


def _emit_walk_time(fb, b, cx, helpers, unit, be, spd_ref, gmq, gst, glead, zero, tag, f_ring_at=None):
    """Compute `gmq` = walk seconds for `unit` to the ring around `be`, adding `BC_DEPLOY_LEAD` when deployed
    (`canUndeploy`) or immobile (`getSpeed < 1.0`) so deployables depart early and arrive with the wave."""
    f_smax = b.const('f64', CONTEST_SPD * BC_KS_SPD_MAX)
    fb.op('Mov', dst=glead, src=b.call('ent.Unit.canUndeploy', unit))
    fb.op('Call3', dst=gmq, fun=helpers['rlenm'], arg0=unit, arg1=be,
          arg2=f_ring_at if f_ring_at is not None else b.const('f64', BC_KS_RING + BC_KS_AT))
    fb.op('Mov', dst=gst, src=b.call('ent.Unit.getSpeed', unit, spd_ref))
    fb.op('JSGte', a=gst, b=b.const('f64', 1.0), offset=tag + '0')
    fb.op('Bool', dst=glead, value=True)
    fb.label(tag + '0')
    fb.op('JSGte', a=gst, b=b.const('f64', CONTEST_SPD * BC_KS_SPD_MIN), offset=tag + '1')
    fb.op('Mov', dst=gst, src=b.const('f64', CONTEST_SPD))  # no reading (a stuck army): the plan's speed
    fb.label(tag + '1')
    fb.op('JSLte', a=gst, b=f_smax, offset=tag + '2')
    fb.op('Mov', dst=gst, src=f_smax)
    fb.label(tag + '2')
    fb.op('Sub', dst=gmq, a=gmq, b=b.const('f64', BC_KS_RING))
    fb.op('JSGte', a=gmq, b=zero, offset=tag + '3')
    fb.op('Mov', dst=gmq, src=zero)
    fb.label(tag + '3')
    fb.op('SDiv', dst=gmq, a=gmq, b=gst)
    fb.op('JFalse', cond=glead, offset=tag + 'l')
    fb.op('Add', dst=gmq, a=gmq, b=b.const('f64', BC_DEPLOY_LEAD))
    fb.label(tag + 'l')


def _emit_da(fb, b, cx, dd, dg, label):
    """The kit strike's defender power Da = D - Dg (the guns only reach inside 80), floored at BC_KS_DA_FLOOR
    (a flat garrison floor, not 0.4 x D carrying 600k of gun cover). One definition for the ring bar (go.py) and
    the phase bars (phase.py). `label` is a free label name for the floor's jump."""
    kda = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=kda, a=dd, b=dg)
    kdf = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=kdf, src=b.const('f64', BC_KS_DA_FLOOR))
    fb.op('JSGte', a=kda, b=kdf, offset=label)
    fb.op('Mov', dst=kda, src=kdf)
    fb.label(label)
    return kda




def _emit_go_claim_renewal(c):
    """Opening claim-renewal loop of the go: keep campaign armies within the staging radius claimed through `gcd`.
    Returns `(gcr, gca)` so `_emit_go` keeps the radius register `gcr` and exposes `gca` in its frame for probes."""
    (_ours_claimed, b, bcmc, be, cx, fac, fb, free, helpers, mlen, my, ok, orders, stg, t) = _take(
        c, '_ours_claimed b bcmc be cx fac fb free helpers mlen my ok orders stg t')
    # every pass of the go, before anything else: our armies in the campaign area (within BC_MUSTER_R of the base,
    # or no farther from it than our staging structure + 200) that are free or still hold our claim are claimed
    # P_RALLY again (a supporter waiting on its running fight returned early and its other armies' claims lapsed
    # after CLAIM_TTL: 11 of Harkonnen's 13 approaching armies went to a prio-1 Liberate of Mim-lon 10 s after the
    # approach, match 2026-10-24 21:37; the lead's armies likewise after its launch)
    gcr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gcr, src=b.const('f64', BC_MUSTER_R))
    fb.op('JNull', reg=stg, offset='gc_r')
    gce = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=gce, src=stg)
    gcq = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gcq, src=b.call('ent.Entity.getDistTo', gce, be))
    fb.op('Add', dst=gcq, a=gcq, b=b.const('f64', BC_STAGE_AT + 50))
    fb.op('JSLte', a=gcq, b=gcr, offset='gc_r')
    fb.op('Mov', dst=gcr, src=gcq)
    fb.label('gc_r')
    gck = fb.reg(cx.t('i32'))
    gca = _army_loop(fb, b, my, mlen, gck, 'gcl', 'gcd')
    fb.op('JNotNull', reg=b.field(gca, 'harvestComponent'), offset='gcl')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', gca, be), b=gcr, offset='gcl')
    fb.op('Call2', dst=ok, fun=free, arg0=gca, arg1=orders)
    fb.op('JTrue', cond=ok, offset='gc_ok')
    _ours_claimed(gca, 'gc_ok', 'gcl')
    fb.label('gc_ok')
    # an army the go cannot send (`gfar`, the pmx row's test) is not re-claimed at P_RALLY (the renewed claim hid 13-18 armies from Annex launches, P_HEAL 30: 100309, 42 `nolaunch`); the muster's pack claim stays
    bks.march_member(fb, b, cx, gca, 'gc_pm', 'gc_nm', be=be, fac=fac)
    fb.label('gc_nm')
    _arrive_gate(fb, b, cx, helpers, gca, be, 'gcl', 'gc_pm', full=True, route=True, idle=True)
    _claim_member(fb, b, cx, helpers, bcmc, gca, t, 'gcl', march=(fac, be))  # a marcher renews at the assault's priority, every other at the rally's
    fb.op('JAlways', offset='gcl')
    fb.label('gcd')
    return gcr, gca


def _emit_go(c):
    """The go: re-claims, the strike point, gather / approach, the foothold hold, the strike commit."""
    (b, bcgo, bcmc, be, cx, dd, dg, fac, fb, gm, helpers, j, ld, mlen, mm_, mn, my, n,
     orders, pw, q, st, stg, t, zero,) = _take(c, 'b bcgo bcmc be cx dd dg fac fb gm helpers j ld mlen mm_ mn my n orders pw q '
        'st stg t zero')
    fb.label('go')
    gcr, gca = _emit_go_claim_renewal(c)  # noqa: F841  (gca kept in _emit_go frame for campaign_probe)
    gv = b.call('haxe.ds.ObjectMap.get', bcgo, fb.dyn(be))
    fb.op('JNull', reg=gv, offset='end')
    gt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gt, src=gv)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.GO_TIME), fb.dyn(fac), fb.dyn(gt))  # heal.py's wave test
    bcl = _global_map(fb, b, cx, bks.LAUNCH)
    fb.label('go_new')
    garr = _new_array(fb, b, cx)
    gprs, gpw = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gprs, src=zero)
    fb.op('Mov', dst=gpw, src=zero)  # member's dispatch-ready go power (`bcgp`), wherever the army stands
    # logging: this member's armies counted at / near the ring, and of them inside the guns
    gpn, gp80 = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=gpn, src=b.const('i32', 0))
    fb.op('Mov', dst=gp80, src=b.const('i32', 0))
    gmq = fb.reg(cx.t('f64'))
    # ... and the longest time the member's armies need to walk to the ring at their own speed (`ent.Unit.getSpeed`, clamped to
    # BC_KS_SPD_MIN..MAX x CONTEST_SPD): Fremen walked 20 s faster than the CONTEST_SPD plan, stood on the ring while Smugglers marched
    # in, and bled alone (killplan 20261217-221611, `due` 3673, Fremen on the ring from g3650, Smugglers' first armies g3695)
    gmt, gst, gmtr, gmyw = (fb.reg(cx.t('f64')) for _ in range(4))
    for r_ in (gmt, gmtr, gmyw):
        fb.op('Mov', dst=r_, src=zero)
    spd_ref = fb.reg(cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value)
    fb.op('Null', dst=spd_ref)
    glead = fb.reg(cx.t('bool'))
    tu_fn = cx.fn('ent.Unit.tryUndeploy')
    und_auto = fb.reg(cx.t('bool'))
    und_ref = fb.reg(cx.code.types[tu_fn.type.value].definition.args[1].value)
    und_ok = fb.reg(cx.t('bool'))
    ye_u, gu_r = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('f64'))
    hfq = fb.reg(cx.t('f64'))  # s until the stack's departure (the held-free test of the approach loop)
    kdue, gdep, gwk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # the stack's planned arrival, its departure and its walk (set at `rsd`, before any `gap`)
    fb.op('Mov', dst=kdue, src=zero)
    fb.op('Mov', dst=gdep, src=zero)
    fb.op('Mov', dst=gwk, src=zero)
    zdp = fb.reg(cx.t('f64'))  # the approach loop's army: when it leaves (the due less its own walk; the stack's `gdep` for a marcher)
    fb.op('Mov', dst=zdp, src=zero)
    # the strike point (apx, apy) (march, then strike: user 2026-10-24): the edge of our own land on the line from our
    # staging structure to the base (sampled every BC_AP_STEP, one sample back from the first one off our land, never
    # nearer the base than BC_APPROACH): vanilla's walk plan rallies a structure attack on our own land (cell flag 1,
    # or our airfield range), nearest the order's centroid, with one slot per army there, then prices the supply from
    # there (REVERSING: rally point). Gathered anywhere else, the Raze walked back to our land first and died in
    # Waiting (InvalidRallySlots / InsufficientSupply, matches 32-37). With no staging structure the old point (on the
    # line to the army)
    apok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=apok, value=False)
    apx, apy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=apx, src=zero)  # set on every path (read behind `apok` only; bcheck unassigned)
    fb.op('Mov', dst=apy, src=zero)
    fb.op('JNull', reg=stg, offset='ap_d')
    sge = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=sge, src=stg)
    asd = fb.reg(cx.t('f64'))
    f_app, f_step = b.const('f64', BC_APPROACH), b.const('f64', BC_AP_STEP)
    fb.op('Mov', dst=asd, src=b.call('ent.Entity.getDistTo', sge, be))
    fb.op('JSLte', a=asd, b=f_app, offset='ap_d')
    sgx, sgy = b.field(sge, 'posx'), b.field(sge, 'posy')
    bex_a, bey_a = b.field(be, 'posx'), b.field(be, 'posy')
    fb.op('Mov', dst=apx, src=sgx)
    fb.op('Mov', dst=apy, src=sgy)
    fb.op('Bool', dst=apok, value=True)
    gsw = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gsw, **{'global': cx.global_of('$Game')})
    awd = b.field(b.field(gsw, 'inst'), 'world')
    fb.op('JNull', reg=awd, offset='ap_d')
    asx, asy, asf, ass = (fb.reg(cx.t('f64')) for _ in range(4))
    alx, aly = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # the last own sample (apx / apy lag one behind it)
    fb.op('Mov', dst=alx, src=apx)
    fb.op('Mov', dst=aly, src=apy)
    fb.op('Mov', dst=ass, src=f_step)
    b.loop_head('ap')
    fb.op('Sub', dst=asf, a=asd, b=ass)
    fb.op('JSLt', a=asf, b=f_app, offset='ap_d')  # reached BC_APPROACH from the base
    fb.op('SDiv', dst=asf, a=ass, b=asd)
    fb.op('Sub', dst=asx, a=bex_a, b=sgx)
    fb.op('Mul', dst=asx, a=asx, b=asf)
    fb.op('Add', dst=asx, a=asx, b=sgx)
    fb.op('Sub', dst=asy, a=bey_a, b=sgy)
    fb.op('Mul', dst=asy, a=asy, b=asf)
    fb.op('Add', dst=asy, a=asy, b=sgy)
    azn = b.call('world.World.getZoneAt', awd, asx, asy)
    fb.op('JNull', reg=azn, offset='ap_d')
    fb.op('JTrue', cond=b.call('ent.Zone.isDeepDesert', azn), offset='ap_d')
    _nodrain_zone(fb, b, cx, fac, azn, 'ap_d')  # off the ground where our armies don't drain (the arrival gate's test)
    fb.op('Mov', dst=apx, src=alx)
    fb.op('Mov', dst=apy, src=aly)
    fb.op('Mov', dst=alx, src=asx)
    fb.op('Mov', dst=aly, src=asy)
    fb.op('Add', dst=ass, a=ass, b=f_step)
    fb.op('JAlways', offset='ap')
    fb.label('ap_d')
    # a foothold: our staging structure within BC_FOOT_NEAR of the base is the strike point (our land: no drain while
    # gathering, healing)
    fb.op('JNull', reg=stg, offset='ap_ft')
    fb.op('JSGt', a=asd, b=b.const('f64', BC_FOOT_NEAR), offset='ap_ft')
    fb.op('Mov', dst=apx, src=b.field(sge, 'posx'))
    fb.op('Mov', dst=apy, src=b.field(sge, 'posy'))
    fb.op('Bool', dst=apok, value=True)
    fb.label('ap_ft')
    _emit_ring(fb, b, cx, helpers, fac, be, ld, stg, gt, apx, apy, apok, st)
    # the strike point's zone: routes to it go there, not to our staging structure's zone (match 69: Harkonnen's
    # armies ahead of its staging village were walked back toward it, then forward to the strike point, every pass)
    apz = fb.reg(cx.t('ent.Zone'))
    fb.op('Null', dst=apz)
    fb.op('JFalse', cond=apok, offset='apz_d')
    gsz = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gsz, **{'global': cx.global_of('$Game')})
    awz = b.field(b.field(gsz, 'inst'), 'world')
    fb.op('JNull', reg=awz, offset='apz_d')
    fb.op('Mov', dst=apz, src=b.call('world.World.getZoneAt', awz, apx, apy))
    fb.label('apz_d')
    # the route to the ring zone is screened against the defender's standing villages (screen.py, travel.py `aimod_route`): filled here, before the
    # first walk length of the pass (`rlen` of the departure times and the supply gate) and the movers read it
    emit_screen(fb, b, cx, helpers, fac, be, ld, apz, t)
    # vanilla's siege supply check (AIOrders estimateSupplyCost > SD_VAN_K x the lowest order army's supply cancels the
    # whole order in Waiting): an army whose walk off our land (min(distance, its + the base's distance to our land)
    # x SUP_U) fails it stays out, a free Supply Drop or not (match 2026-10-24 17:00: Fremen's 24-army Raze at M 2.0M
    # vs D 0.97M died in Waiting 0.3 s after launch, stop src <none>; 19:00: a waiver for a held free drop let an
    # F_Special at supply 39 in, the drop locked to the order and vanilla's check still cancelled it, twice)
    nlow = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nlow, src=b.const('i32', 0))
    nlsp = fb.reg(cx.t('i32'))  # the part of `low` that failed the supply share (the rest is not on the ring yet: a stack waiting for its departure)
    fb.op('Mov', dst=nlsp, src=b.const('i32', 0))
    nbusy = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nbusy, src=b.const('i32', 0))
    ndd = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ndd, src=b.const('i32', 0))
    nrch = fb.reg(cx.t('i32'))  # campaign armies (garr) the walk to the base does not refuse even at max supply (not `gfar`)
    fb.op('Mov', dst=nrch, src=b.const('i32', 0))
    # the ready attackers (`grdy`: on the ring point, through the shared gate: the commit's power, the wave's members), the
    # nearby support (`gsup`: any campaign army near the base, fighting or not: logged, never ready), the ones still
    # arriving (`gparr`: through the gate, not yet on the point) and the worm-held ones on it (`ghold`: they hold the wave)
    gsup, gparr, ghold, gwhy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('String'))
    fb.op('Mov', dst=gsup, src=zero)
    fb.op('Mov', dst=gparr, src=zero)
    fb.op('Mov', dst=ghold, src=zero)
    grdy = _new_array(fb, b, cx)
    amp_kinds = sorted(struct_amp_units())
    if amp_kinds:
        amp_g, amp_r = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
        fb.op('Mov', dst=amp_g, src=b.const('i32', 0))
        fb.op('Mov', dst=amp_r, src=b.const('i32', 0))
        is_amp = fb.reg(cx.t('bool'))
    y = _army_loop(fb, b, my, mlen, j, 'ga', 'gad')
    fb.op('Mov', dst=gmyw, src=zero)
    fb.op('JNotNull', reg=b.field(y, 'harvestComponent'), offset='ga')
    y_d, t_dg = fb.dyn(y), fb.dyn(t)
    f_at2, f_app60, f_ra = (b.const('f64', BC_KS_AT * BC_KS_AT), b.const('f64', BC_APPROACH + 60),
                            b.const('f64', BC_KS_RING + BC_KS_AT))
    # a protected marcher of this go stays in the set wherever it walks (the stage ring and the base's ring are not its leash:
    # the approach's middle is neither, and its claim lapsed there; `bks.march_member`)
    bks.march_member(fb, b, cx, y, 'ga_in', 'ga_nmb', be=be, fac=fac)
    fb.label('ga_nmb')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', y, be), b=b.const('f64', BC_MUSTER_R), offset='ga_in')
    # ... or claimed by the campaign within BC_CLAIM_KEEP s, wherever it is (match 49: the direct raze's armies walking
    # from the strike points were neither near the base nor at staging, garr emptied and every pass ended early)
    gcm = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SENT), y_d)  # sent by the direct raze
    fb.op('JNull', reg=gcm, offset='ga_ncm')
    gcq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gcq, src=gcm)
    fb.op('Sub', dst=gcq, a=t, b=gcq)
    fb.op('JSLte', a=gcq, b=b.const('f64', BC_CLAIM_KEEP), offset='ga_in')
    fb.label('ga_ncm')
    fb.op('JNull', reg=stg, offset='ga')
    # same staging circle as numbers.py (`inm`): within `gcr` of B and on the staging side (`gcr - 50` of `stg`)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', y, be), b=gcr, offset='ga')
    gsc = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=gsc, a=gcr, b=b.const('f64', 50))
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', y, stg), b=gsc, offset='ga')
    fb.label('ga_in')
    # an army in another order of priority >= BC_PRIO stays out: vanilla addOrder returns null for the whole order
    # when any of its armies is (AIOrders.addOrder busyUnits; match 2026-10-24 20:02: 5 Smugglers fights and a 4-army
    # Raze refused)
    gbk = fb.reg(cx.t('i32'))
    i0_g = b.const('i32', 0)
    fb.op('Mov', dst=gbk, src=b.field(orders, 'length'))
    b.loop_head('gab')
    fb.op('JSLte', a=gbk, b=i0_g, offset='gab_d')
    fb.op('Sub', dst=gbk, a=gbk, b=b.const('i32', 1))
    gbo = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, gbk), 'logic.ai.AIOrder', 'gab')
    gbu = b.field(gbo, 'units')
    fb.op('JNull', reg=gbu, offset='gab')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', gbu, y_d), offset='gab')
    fb.op('JSLt', a=b.field(gbo, 'priority'), b=b.const('i32', BC_PRIO), offset='gab')
    fb.op('Incr', dst=nbusy)
    fb.op('JAlways', offset='ga')
    fb.label('gab_d')
    b.call('hl.types.ArrayObj.push', garr, y_d)
    # `gfar` is the pmx row's test (`_arrive_gate(full=True, idle=True)`): an army that passes it can reach the base: at max supply when vanilla's
    # idle resupply refills it (under 90 %), at the supply it has otherwise, i.e. the dispatch's own number (killplan 052625: 12 held `skip refill` at su 93-99 %)
    _arrive_gate(fb, b, cx, helpers, y, be, 'ga_gf', 'ga_gr', full=True, route=True, idle=True)
    fb.op('Incr', dst=nrch)
    _emit_walk_time(fb, b, cx, helpers, y, be, spd_ref, gmq, gst, glead, zero, 'ga_s', f_ring_at=f_ra)
    fb.op('Mov', dst=gmyw, src=gmq)
    fb.op('JSLte', a=gmq, b=gmt, offset='ga_s4')
    fb.op('Mov', dst=gmt, src=gmq)
    fb.label('ga_s4')
    fb.label('ga_gf')
    # Pre-undeploy idle/non-fighting campaign deployables far from B during muster/pre-departure so they march on time.
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', y), offset='ga_undd')
    fb.op('JFalse', cond=b.call('ent.Unit.canUndeploy', y), offset='ga_undd')
    fb.op('Mov', dst=ye_u, src=y)
    fb.op('Add', dst=gu_r, a=b.call('ent.Entity.get_attackRange', ye_u), b=b.const('f64', BC_UNDEPLOY_PAD))
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ye_u, be), b=gu_r, offset='ga_undd')
    _throttle(fb, b, cx, 'bcund', y_d, BC_UNDEPLOY_T, 'ga_undd')
    fb.op('Bool', dst=und_auto, value=False)
    fb.op('Ref', dst=und_ref, src=und_auto)
    fb.op('Call2', dst=und_ok, fun=tu_fn.findex.value, arg0=y, arg1=und_ref)
    fb.label('ga_undd')
    # support: near the base or on the ring point, busy fighting or not (the base's fight is theirs). Never ready.
    gsq, gsq2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', y, be), b=f_app60, offset='gs_in')
    fb.op('JFalse', cond=apok, offset='gs_d')
    _dist2(fb, b, y, apx, apy, gsq, gsq2)
    fb.op('JSGt', a=gsq, b=f_at2, offset='gs_d')
    fb.label('gs_in')
    fb.op('Call1', dst=gsq, fun=pw, arg0=y)
    fb.op('Add', dst=gsup, a=gsup, b=gsq)
    fb.label('gs_d')
    # ready attackers: the same gate and the same point the dispatch uses (`_ready_gate`; a wave member of this go already
    # left: not waiting). On the point they count (`gprs`); on their way (within BC_KS_ARR_R) they are arriving
    gdq = bks.wave_left(fb, b, cx, y, 'gr_nw')
    fb.op('JSGte', a=gdq, b=gt, offset='gr_d')
    fb.label('gr_nw')
    # a protected marcher of this go is counted (ready on the ring, or arriving) by the march's projection, the test that sends and pulls it (`gz`
    # below, raze.py's wave dispatch): the entry gate charges the ring fight and the worm hold on top of the walk it has made, so a marcher that
    # fell under it mid-march was dropped from `arr` while the march loop still walked it in, the `arrive` commit (nothing arriving) went in
    # without it and the wave dispatch refused it `skip refill` on the ring (killplan 20261218-070433: `arr` 406k at g2625, 35k at g2655, wave g2675
    # with 7 of 12, the 5 slow ones at su 16-24 %)
    gmm = fb.reg(cx.t('bool'))
    bks.march_member(fb, b, cx, y, 'gr_mk', 'gr_en', be=be, fac=fac)
    fb.label('gr_mk')
    fb.op('Bool', dst=gmm, value=True)
    # a marcher in the campaign's own en-route strike (strike.py pass 3, map `strc`) is still a committed marcher of this go:
    # `_ready_gate` rejects `striking == True` as `hold`, which zeroed GO_PW / GO_PW_NOW / GO_PW_ARR and triggered false `kabort`
    # / premature solo commits (matching `gz_mk` / `raze.py` `strc` bypass)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'strc'), y_d), offset='gr_ma')
    _ready_gate(fb, b, cx, helpers, orders, y, t, gwhy, 'gr_sk', refill=False, worm='gr_wm')
    fb.label('gr_ma')
    _arrive_gate(fb, b, cx, helpers, y, be, 'gr_st', 'gr_mok', route=True, march=True)
    fb.op('JAlways', offset='gr_rg')
    fb.label('gr_st')
    fb.op('Mov', dst=gwhy, src=fb.string('starved'))
    fb.op('JAlways', offset='gr_sk')
    fb.label('gr_en')
    fb.op('Bool', dst=gmm, value=False)
    _ready_gate(fb, b, cx, helpers, orders, y, t, gwhy, 'gr_sk', refill=True, worm='gr_wm', be=be)
    fb.label('gr_rg')
    fb.op('JSLte', a=gmyw, b=gmtr, offset='gr_mw')
    fb.op('Mov', dst=gmtr, src=gmyw)  # slowest walk among ready armies (an unready refilling army must not inflate `bcet` and freeze ready armies behind `dp_n`; 120413 Fremen g5635)
    fb.label('gr_mw')
    gqx = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=gqx, fun=pw, arg0=y)
    fb.op('Add', dst=gpw, a=gpw, b=gqx)  # member's dispatch-ready go power (`bcgp`): every ready campaign army, at staging or marching
    if amp_kinds:
        fb.op('Bool', dst=is_amp, value=False)
        fb.op('JFalse', cond=b.call('ent.Unit.hasControl', y), offset='gr_ampd')
        gak = b.cast(fb.get(y, 'kind'), 'String')
        fb.op('JNull', reg=gak, offset='gr_ampd')
        ak_b, ak_n, ak_r, ak_d, ak_c = (fb.reg(cx.t('bytes')), fb.reg(cx.t('i32')), fb.reg(cx.t('String')),
                                        fb.reg(cx.t('dyn')), fb.reg(cx.t('i32')))
        a_alloc, a_cmp = cx.fn('$String.__alloc__').findex.value, cx.fn('String.__compare').findex.value
        for ak_ in amp_kinds:
            fb.op('String', dst=ak_b, ptr=cx.s(ak_))
            fb.op('Int', dst=ak_n, ptr=cx.code.add_i32(len(ak_.encode('utf-16-le')) // 2).value)
            fb.op('Call2', dst=ak_r, fun=a_alloc, arg0=ak_b, arg1=ak_n)
            fb.op('Mov', dst=ak_d, src=ak_r)
            fb.op('Call2', dst=ak_c, fun=a_cmp, arg0=gak, arg1=ak_d)
            fb.op('JEq', a=ak_c, b=i0_g, offset='gr_amph')
        fb.op('JAlways', offset='gr_ampd')
        fb.label('gr_amph')
        fb.op('Bool', dst=is_amp, value=True)
        fb.op('Incr', dst=amp_g)
        fb.label('gr_ampd')
    fb.op('JFalse', cond=apok, offset='gr_np')
    _dist2(fb, b, y, apx, apy, gdq, gsq2)
    fb.op('JSLte', a=gdq, b=f_at2, offset='gr_ry')
    # armies already inside/at the assembly ring radius around B (`BC_KS_RING + BC_KS_AT`), or departed marchers / fighting
    # armies pulled off `(apx, apy)` within `BC_APPROACH + 60` of B, count as present on the ring (`gprs`), not stuck in `gr_ar`
    # where `gprs == 0` fires `go_nr` / `kabort` and blocks `kstrike` (194701: 7-11 armies inside 80 of B, sup 463-720k, ring 0-70k).
    # Non-marchers still waiting at staging or a foothold beyond `BC_KS_RING + BC_KS_AT` still go to `gr_ar`.
    fb.op('Mov', dst=gdq, src=b.call('ent.Entity.getDistTo', y, be))
    fb.op('JSLte', a=gdq, b=f_ra, offset='gr_ry')
    fb.op('JSGt', a=gdq, b=f_app60, offset='gr_ar')
    fb.op('JTrue', cond=gmm, offset='gr_ry')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', y), offset='gr_ry')
    fb.op('JAlways', offset='gr_ar')
    fb.label('gr_np')  # no strike point: the ring is the base's surroundings
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', y, be), b=f_app60, offset='gr_d')
    fb.label('gr_ry')
    fb.op('Add', dst=gprs, a=gprs, b=gqx)
    if amp_kinds:
        fb.op('JFalse', cond=is_amp, offset='gr_ram')
        fb.op('Incr', dst=amp_r)
        fb.label('gr_ram')
    fb.op('Incr', dst=gpn)
    b.call('hl.types.ArrayObj.push', grdy, y_d)
    i8d = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=i8d, src=b.call('ent.Entity.getDistTo', y, be))
    fb.op('JSGt', a=i8d, b=b.const('f64', BC_GUN_R), offset='gr_d')
    fb.op('Incr', dst=gp80)
    # which army stands inside the guns before the commit (`bcamp` act in80, once per army per 20 s)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be)), offset='gr_d')
    _throttle(fb, b, cx, 'bcin8', y_d, 20, 'gr_d')
    i8e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=i8e, src=y)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'in80'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('a', i8e), ('d', i8d)])
    fb.op('JAlways', offset='gr_d')
    fb.label('gr_ar')  # on its way to the point
    # Arrival by power, expected apart from observed (COMBAT-PUSH 2). The gate (supply: `_ready_gate`'s route projection) has
    # passed it; it counts as arriving only if (1) the walk still left (the zone route to the ring, `aimod_rlen`, at CONTEST_SPD)
    # ends before the strike must be decided (this go's due + BC_KS_GATHER_MAX) and (2) it is seen to make progress: its
    # remaining route fell within BC_ARR_PROG_T s (maps `bcgrl` last best remaining, `bcgrp` when it last shrank, `bcgrs` last
    # seen; a first sight counts, one not seen last pass starts over). Before this go has a due, the old test: within
    # BC_KS_ARR_R of the ring point. One that cannot contribute is not waited for (`arr` is the plateau / decide time's wait)
    arl, aq, ats = (fb.reg(cx.t('f64')) for _ in range(3))
    adue = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_DUE), fb.dyn(be))
    fb.op('JNull', reg=adue, offset='gr_old')
    fb.op('SafeCast', dst=ats, src=adue)
    fb.op('JSLt', a=ats, b=gt, offset='gr_old')  # a due of an earlier go
    fb.op('Add', dst=ats, a=ats, b=b.const('f64', BC_KS_GATHER_MAX))
    fb.op('Sub', dst=ats, a=ats, b=t)  # s left until the strike is decided
    fb.op('Call3', dst=arl, fun=helpers['rlenm'], arg0=y, arg1=be, arg2=f_ra)
    fb.op('Sub', dst=arl, a=arl, b=b.const('f64', BC_KS_RING))
    fb.op('JSGte', a=arl, b=zero, offset='ga_rl')
    fb.op('Mov', dst=arl, src=zero)
    fb.label('ga_rl')
    fb.op('Mul', dst=aq, a=arl, b=b.const('f64', 1.0 / CONTEST_SPD))
    fb.op('JSGt', a=aq, b=ats, offset='gr_d')  # it cannot reach the ring in time
    ags, agl, agp = (_global_map(fb, b, cx, n) for n in (bks.GO_ARR_SEEN, bks.GO_ARR_RL, bks.GO_ARR_PT))
    asv = b.call('haxe.ds.ObjectMap.get', ags, y_d)
    b.call('haxe.ds.ObjectMap.set', ags, y_d, t_dg)
    fb.op('JNull', reg=asv, offset='ga_first')
    fb.op('SafeCast', dst=ats, src=asv)
    fb.op('Sub', dst=ats, a=t, b=ats)
    fb.op('JSGt', a=ats, b=b.const('f64', 2 * BC_T + 1), offset='ga_first')
    arv = b.call('haxe.ds.ObjectMap.get', agl, y_d)
    fb.op('JNull', reg=arv, offset='ga_first')
    fb.op('SafeCast', dst=ats, src=arv)
    fb.op('JSLt', a=arl, b=ats, offset='ga_prog')  # the remaining route shrank
    apv = b.call('haxe.ds.ObjectMap.get', agp, y_d)
    fb.op('JNull', reg=apv, offset='ga_first')
    fb.op('SafeCast', dst=ats, src=apv)
    fb.op('Sub', dst=ats, a=t, b=ats)
    fb.op('JSGt', a=ats, b=b.const('f64', BC_ARR_PROG_T), offset='gr_d')  # no progress for BC_ARR_PROG_T s: not arriving
    fb.op('JAlways', offset='ga_cnt')
    fb.label('ga_first')
    fb.label('ga_prog')
    b.call('haxe.ds.ObjectMap.set', agl, y_d, fb.dyn(arl))
    b.call('haxe.ds.ObjectMap.set', agp, y_d, t_dg)
    fb.op('JAlways', offset='ga_cnt')
    fb.label('gr_old')
    fb.op('JSGt', a=gdq, b=b.const('f64', BC_KS_ARR_R * BC_KS_ARR_R), offset='gr_d')
    fb.label('ga_cnt')
    fb.op('Add', dst=gparr, a=gparr, b=gqx)
    fb.op('JAlways', offset='gr_d')
    fb.label('gr_wm')  # worm-held on the point: not ready, but it holds the wave (raze.py's BC_PACK_WORM_T)
    fb.op('JFalse', cond=apok, offset='gr_d')
    _dist2(fb, b, y, apx, apy, gdq, gqx)
    fb.op('JSGt', a=gdq, b=f_at2, offset='gr_d')
    fb.op('Call1', dst=gqx, fun=pw, arg0=y)
    fb.op('Add', dst=ghold, a=ghold, b=gqx)
    fb.op('JAlways', offset='gr_d')
    fb.label('gr_sk')  # not ready: the dispatch loops log the reason per army (`skip`)
    fb.label('gr_d')
    # march, then strike (user 2026-10-24: gating our launches on an estimate of vanilla's supply check shrank every
    # Raze to 1-4 armies): an army at the strike point (within BC_KS_AT of the ring point) or within BC_APPROACH + 60 of the base is
    # ready (a short path passes vanilla's check); the rest march there first (`gap`).
    ye = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ye, src=y)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ye, be), b=f_app60, offset='ga_ring')
    fb.op('JFalse', cond=apok, offset='ga_low')
    grx, gry = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _dist2(fb, b, ye, apx, apy, grx, gry)
    fb.op('JSGt', a=grx, b=f_at2, offset='ga_low')
    fb.label('ga_ring')
    gsr = _supply_share(fb, b, cx, y, 'ga')
    fb.op('JSLte', a=gsr, b=zero, offset='ga_ls')
    fb.op('JAlways', offset='ga')
    fb.label('ga_ls')
    fb.op('Incr', dst=nlsp)
    fb.label('ga_low')
    fb.op('Incr', dst=nlow)
    fb.op('JAlways', offset='ga')
    fb.label('gad')
    # prefer the slowest walk among ready armies (`gmtr`), falling back to `gmt` only when none are ready yet
    fb.op('JSLte', a=gmtr, b=zero, offset='et_rg')
    fb.op('Mov', dst=gmt, src=gmtr)
    fb.label('et_rg')
    # BC_AMP_K parity with numbers.py: credit structure-amplifying units (>= BC_AMP_MIN ready controllable) on gpw and gprs
    # so bcgp / gobasis / ring match Mc / Pm / M in effective-siege-power units
    if amp_kinds:
        c_amin, f_ampk = b.const('i32', BC_AMP_MIN), b.const('f64', float(BC_AMP_K))
        fb.op('JSLt', a=amp_g, b=c_amin, offset='ga_ampg')
        fb.op('Mul', dst=gpw, a=gpw, b=f_ampk)
        fb.label('ga_ampg')
        fb.op('JSLt', a=amp_r, b=c_amin, offset='ga_ampr')
        fb.op('Mul', dst=gprs, a=gprs, b=f_ampk)
        fb.label('ga_ampr')
    # our dispatch-ready go power (`gpw`: every army in `garr` that passed `_ready_gate` above, wherever it stands),
    # posted each pass (maps `bcgp` / `bcgpt` faction -> power / time; read by gobasis.py, phase.py `p_rearm`, screen.py)
    bcgp, bcgpt = _global_map(fb, b, cx, bks.GO_PW), _global_map(fb, b, cx, bks.GO_PW_T)
    m_gap_e, m_gapb_e = _global_map(fb, b, cx, bks.GO_APPR), _global_map(fb, b, cx, GO_APPR_B)
    dfac_, t_de, be_de = fb.dyn(fac), fb.dyn(t), fb.dyn(be)
    i0_e = b.const('i32', 0)
    b.call('haxe.ds.ObjectMap.set', bcgp, dfac_, fb.dyn(gpw))
    b.call('haxe.ds.ObjectMap.set', bcgpt, dfac_, t_de)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, GO_PW_B), dfac_, be_de)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.GO_PW_NOW), dfac_, fb.dyn(gprs))  # ready power only
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.GO_PW_ARR), dfac_, fb.dyn(gparr))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.GO_PW_SUP), dfac_, fb.dyn(gsup))
    # wave armies of this go still in the campaign area (`bcsw`): the trade's armies-gone count (phase.py `kitend`)
    kwn, kwq, kwk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kwn, src=zero)
    kwa = _army_loop(fb, b, garr, b.field(garr, 'length'), kwk, 'ksw', 'kswd')
    bks.wave_left(fb, b, cx, kwa, 'ksw', dst=kwq)
    fb.op('JSLt', a=kwq, b=gt, offset='ksw')
    fb.op('Add', dst=kwn, a=kwn, b=b.const('f64', 1))
    fb.op('JAlways', offset='ksw')
    fb.label('kswd')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KS_WAVE), dfac_, fb.dyn(kwn))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KS_WAVE_T), dfac_, t_de)
    # the stack stands on the ring: one row per 60 s (`onring`: its ready power `p`, armies `n`, inside the guns `n80`, `since` its departure)
    fb.op('JSLte', a=gprs, b=zero, offset='ar_d')
    _throttle(fb, b, cx, 'bcarv', dfac_, 60, 'ar_d')
    gas = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gas, src=zero)
    arab = b.call('haxe.ds.ObjectMap.get', m_gapb_e, dfac_)
    fb.op('JNull', reg=arab, offset='ar_ab')
    fb.op('JNotEq', a=arab, b=be_de, offset='ar_na')
    fb.label('ar_ab')
    _age(fb, b, cx, m_gap_e, dfac_, t, 'ar_na', dst=gas)
    fb.label('ar_na')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'onring'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('p', gprs), ('n', fb.dyn(gpn)), ('n80', fb.dyn(gp80)), ('arr', gparr), ('since', gas)])
    fb.label('ar_d')
    # the stack's walk (map `bcget` faction -> s): the farthest of the member's armies that can reach the base, to the ring, at the
    # walking speed of its slowest army (`gmt`: route length / its own getSpeed). Posted until the stack has left (`bcapt` of this go), then frozen: the
    # planned arrival `kdue` of the go must not move with the march. A member with no army that can walk to the base posts none
    # (it extends its ground instead, `gofoot`, and joins as a late member)
    bcet = _global_map(fb, b, cx, bks.GO_ETA)
    gev = fb.reg(cx.t('f64'))
    fb.label('et_a')
    etb = b.call('haxe.ds.ObjectMap.get', m_gapb_e, dfac_)
    fb.op('JNull', reg=etb, offset='et_ab')
    fb.op('JNotEq', a=etb, b=be_de, offset='et_p')
    fb.label('et_ab')
    eto = b.call('haxe.ds.ObjectMap.get', m_gap_e, dfac_)
    fb.op('JNull', reg=eto, offset='et_p')
    fb.op('SafeCast', dst=gev, src=eto)
    fb.op('JSGte', a=gev, b=gt, offset='et_d')
    fb.label('et_p')
    fb.op('JSGt', a=nrch, b=i0_e, offset='et_s')
    b.call('haxe.ds.ObjectMap.remove', bcet, dfac_)
    fb.op('JAlways', offset='et_d')
    fb.label('et_s')
    fb.op('Mov', dst=gev, src=gmt)  # the slowest army's walk at its own speed (a far army that cannot walk to the base posts none)
    b.call('haxe.ds.ObjectMap.set', bcet, dfac_, fb.dyn(gev))
    fb.label('et_d')
    # every member posts before anyone acts (the first pass after the go time would crown itself)
    gw = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=gw, a=t, b=gt)
    fb.op('JSLt', a=gw, b=b.const('f64', 2 * BC_T + 1), offset='end')
    # no campaign armies of ours (a far member, user 2026-10-25: Fremen did nothing for a whole go): the muster's
    # part instead (its foothold or stepping-stone capture, else gathering at its staging point)
    # a member whose stack read a bad trade in this go (`mbbad` >= the go time) while another stack still marches (phase.py `kfbad` keep 1) sits it out
    gbd = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'mbbad'), dfac_)
    fb.op('JNull', reg=gbd, offset='gb_ok')
    fb.op('SafeCast', dst=q, src=gbd)
    fb.op('JSLt', a=q, b=gt, offset='gb_ok')
    fb.op('JAlways', offset='mu_start')
    fb.label('gb_ok')
    fb.op('JSLte', a=b.field(garr, 'length'), b=i0_e, offset='mu_start')
    fb.op('JSGt', a=nrch, b=i0_e, offset='go_raze')  # an army that can reach the base: the base attack keeps it
    # every campaign army is `gfar` (its walk to the base costs more supply than it carries: killplan 190306, Smugglers g2205-2680,
    # `pmx` `pmo` 0, the go could use none and the muster's foothold capture, run in phases 0 / 1 / 3 only, sat idle): the muster's
    # part instead, i.e. the capture of the foothold that brings the base into reach. It is the muster's own pick (`_foot_reach`);
    # no candidate leaves the armies at staging as before (`footx`). Armies that become reachable are the go's again (the test above)
    _throttle(fb, b, cx, 'bcgfl', fac, 30, 'mu_start')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'gofoot'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('n', b.field(garr, 'length'))])
    fb.op('JAlways', offset='mu_start')
    # not yet gathered: march on the base (BC_APPROACH from it, on our side) until the strike (match 2026-10-24 16:31:
    # Harkonnen and Smugglers sat at their staging points 550-670 away while Fremen's 10 armies razed Arrakeen alone
    # and retreated at 0.75)
    fb.label('gap')
    gsm = fb.reg(cx.t('f64'))  # the lowest supply share among the armies this pass sent (`approach` row `su`)
    fb.op('Mov', dst=gsm, src=b.const('f64', 1))
    zk = fb.reg(cx.t('i32'))
    z = _army_loop(fb, b, garr, b.field(garr, 'length'), zk, 'gz', 'gzd')
    # the dispatch's eligibility is the commit's (`_ready_gate`: orders, life / supply, hold, claim at the raze's priority),
    # then the campaign's own claim; one skip reason per army is logged at `gz_sk`
    # a marcher of this go keeps going down to the withdrawal floor only (dying, starving: the wave's own gate, `dr_wd`); the
    # refill gate is the dispatch's: it sorts who leaves, never who turns back (killplan 203635: ten of Fremen's eleven marchers
    # logged `skip refill` on the way)
    fb.op('Mov', dst=zdp, src=gdep)  # a marcher has left already; an army that has not is timed by its own walk below (`gz_nm`)
    bks.march_member(fb, b, cx, z, 'gz_mk', 'gz_nm', be=be, fac=fac)
    fb.label('gz_mk')
    # a marcher in the campaign's own en-route strike (strike.py pass 3, map `strc`) is neither sent nor released: the gate below reads its
    # strike as `hold` and released it (`bcmem loss hold` + `skip hold`), and the strike, which recruits members only, ended `owner` a second
    # later with the column off its walk (killplan 20261218-005819 g1304: Fremen's 11 marchers, re-admitted 10 s on). It keeps its membership
    # and the strike hands the march back when it ends
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'strc'), fb.dyn(z)), offset='gz')
    _ready_gate(fb, b, cx, helpers, orders, z, t, gwhy, 'gz_sk', refill=False, worm='gz_wm')
    _arrive_gate(fb, b, cx, helpers, z, be, 'gz_st', 'gz_g2x', route=True, march=True)  # the gate's projection (one test: count, send, pull)
    fb.op('JAlways', offset='gz_g2')
    fb.label('gz_st')
    fb.op('Mov', dst=gwhy, src=fb.string('starved'))
    fb.op('JAlways', offset='gz_sk')
    fb.label('gz_nm')
    # an army that has not left, whose stack's departure is more than BC_HELD_FREE_T s away, is nobody's yet: no claim, no take (user 2026-12-18:
    # "when someone is leading hedge, we also can take that faction's territories ... if we can't attack the base yet"). Killplan 20261218-000633:
    # Fremen's Annexes of Zay-dak / Hal-Al'fir found no candidate behind the campaign's held claim 65 while the go waited for its departure. Within
    # BC_HELD_FREE_T s of `gdep` the dispatch below claims it again and takes a siege that is still walking in (`_takeable`), so the base push is
    # never delayed by more than an occupation already in Action
    # Each army leaves at the due less ITS OWN walk (route to the ring / its own speed), not at its member's `gdep` (the longest walk of the
    # member's stack): killplan 20261218-052625 go 3, Smugglers' 9 armies all left at g2450 (`walk 92`) from 100-640 out and stood strung
    # over ~480 along the route at g2510-2530 (g1 (778,1073), (955,1105), (703,1018)); the near ones reached the ring or a hop 40-60 s before
    # the far ones and were fought alone by the defenders' 0.4-0.6M (`retreat` raw 0-3 en 437-597k, `loss flee`), so the ring held 1 army
    # (`onring` n 1) at 44k-125k against a floor of 187k for the whole go and the go ended in `kabort`. The stack now arrives as one
    _emit_walk_time(fb, b, cx, helpers, z, be, spd_ref, gmq, gst, glead, zero, 'gzq')
    fb.op('Mov', dst=zdp, src=gdep)  # an army already on the ring has no walk: it stays with the stack's departure
    fb.op('JSLte', a=gmq, b=zero, offset='gzq4')
    fb.op('Sub', dst=zdp, a=kdue, b=gmq)  # no due yet (kdue 0): negative, the army leaves at once
    fb.label('gzq4')
    fb.op('Sub', dst=hfq, a=zdp, b=t)
    fb.op('JSGt', a=hfq, b=b.const('f64', BC_HELD_FREE_T), offset='gz')
    # an army that would walk onto the ring after the go's decide time is not sent (killplan 20261218-005819: 8 stragglers re-admitted after
    # `kdue` with `left` -4 to -61, one army at a time into the defenders, then `release go` at the abort; Harkonnen's go 6 late stack
    # `wait` -57 walked 109 s and its freed armies were cancelled out of a neutral Annex). From BC_KS_DECIDE_T s after `kdue` the go ends
    # at once when the ring plus the arriving power is under the floor, so a later arrival never counts. Not a stack that is due (the
    # first dispatch lands on `kdue`), not once the strike is committed (a late member joins the wave: `_late_member_wave`)
    # Only a straggler of a stack that left: a member whose stack has not left in this go (`bcapt` of an earlier go or none: its armies
    # were out of reach, `gofoot`, until after `kdue`) joins as the stack it is, not one army at a time (killplan 20261218-052625: Harkonnen's
    # 15 ready armies at Zay-dak, d 541, `skip late` g2765-2905 and vanilla used 3 of them; the bar is 240fea0's, whose rows were the
    # singles of members that had left)
    glab = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, GO_APPR_B), fb.dyn(fac))
    fb.op('JNull', reg=glab, offset='gz_lab')
    fb.op('JNotEq', a=glab, b=fb.dyn(be), offset='gz_lt')
    fb.label('gz_lab')
    gla = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_APPR), fb.dyn(fac))
    fb.op('JNull', reg=gla, offset='gz_lt')
    fb.op('SafeCast', dst=hfq, src=gla)
    fb.op('JSLt', a=hfq, b=gt, offset='gz_lt')
    fb.op('JSLte', a=kdue, b=gt, offset='gz_lt')
    fb.op('JSLte', a=gmq, b=zero, offset='gz_lt')
    fb.op('Add', dst=hfq, a=t, b=gmq)
    fb.op('Sub', dst=hfq, a=hfq, b=kdue)
    fb.op('JSLte', a=hfq, b=b.const('f64', BC_KS_DECIDE_T), offset='gz_lt')
    lsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be))
    fb.op('JNull', reg=lsv, offset='gz_lw')
    fb.op('SafeCast', dst=hfq, src=lsv)
    fb.op('JSGte', a=hfq, b=gt, offset='gz_lt')
    fb.label('gz_lw')
    fb.op('Mov', dst=gwhy, src=fb.string('late'))
    fb.op('JAlways', offset='gz_sk')
    fb.label('gz_lt')
    _ready_gate(fb, b, cx, helpers, orders, z, t, gwhy, 'gz_sk', refill=True, be=be)
    fb.label('gz_g2')
    _claim_member(fb, b, cx, helpers, bcmc, z, t, 'gz_cl', march=(fac, be))
    fb.op('JAlways', offset='gz_el')
    fb.label('gz_cl')
    fb.op('Mov', dst=gwhy, src=fb.string('claim'))
    fb.op('JAlways', offset='gz_sk')
    fb.label('gz_el')
    fb.op('Add', dst=hfq, a=t, b=b.const('f64', float(BC_DEP_TOL)))
    fb.op('JSLt', a=hfq, b=zdp, offset='gz')  # claimed and held on its own ground until its own departure (`zdp`, within BC_DEP_TOL: rounds to nearest pass and prevents IEEE-754 ULP stalls)
    zx, zy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    # the kit strike's ring lies inside B's zone and nearer than BC_RZ_MIN: an army is never backed out of it
    fb.label('gz_out')
    fb.op('JTrue', cond=apok, offset='gz_apc')  # to the strike point (our land's edge) from anywhere
    zd = b.call('ent.Entity.getDistTo', z, be)
    fb.op('JSGt', a=zd, b=b.const('f64', BC_APPROACH + 50), offset='gz_old')
    _march_admit(fb, b, cx, helpers, z, fac, be)  # already standing in the strike: an explicit admission, no send
    fb.op('JAlways', offset='gz')
    fb.label('gz_apc')
    # at the approach point already (or nearer the base than it): stays
    zpx, zpy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _dist2(fb, b, z, apx, apy, zpx, zpy)
    fb.op('JSGt', a=zpx, b=b.const('f64', BC_KS_AT * BC_KS_AT), offset='gz_mvp')
    # on the point: the engaged stack still calls it in (killplan 071904 g1395-1435: 5 healthy armies stood on the ring, hp 91-100, 130 from
    # a fight the other 7 lost, while `mbal` called the stack in: this branch admitted them before the join was read)
    _march_slot(fb, b, cx, 'bcap', z, 'gz_pa')
    _march_join(fb, b, cx, z, fac, t, zx, zy, 'gz_dir')
    fb.label('gz_pa')
    _march_admit(fb, b, cx, helpers, z, fac, be)  # on the point: an explicit admission, no send
    fb.op('JAlways', offset='gz')
    fb.label('gz_mvp')
    _march_slot(fb, b, cx, 'bcap', z, 'gz')
    fb.op('Mov', dst=zx, src=apx)
    fb.op('Mov', dst=zy, src=apy)
    fb.op('JAlways', offset='gz_mv')
    fb.label('gz_old')
    _march_slot(fb, b, cx, 'bcap', z, 'gz')
    zf = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=zf, a=b.const('f64', BC_APPROACH), b=zd)
    fb.op('Sub', dst=zx, a=b.field(z, 'posx'), b=b.field(be, 'posx'))
    fb.op('Mul', dst=zx, a=zx, b=zf)
    fb.op('Add', dst=zx, a=zx, b=b.field(be, 'posx'))
    fb.op('Sub', dst=zy, a=b.field(z, 'posy'), b=b.field(be, 'posy'))
    fb.op('Mul', dst=zy, a=zy, b=zf)
    fb.op('Add', dst=zy, a=zy, b=b.field(be, 'posy'))
    fb.label('gz_mv')
    _march_join(fb, b, cx, z, fac, t, zx, zy, 'gz_dir')  # the engaged stack's fight point, shared with the raze's wave loop (shared.py)
    # around the deep desert toward the approach point's zone (the next zone of a desert-free zone path)
    gwm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gwm, **{'global': cx.global_of('$Game')})
    gwd = b.field(b.field(gwm, 'inst'), 'world')
    fb.op('JNull', reg=gwd, offset='gz_rf')
    gtz = b.call('world.World.getZoneAt', gwd, zx, zy)
    fb.op('JNull', reg=gtz, offset='gz_rf')
    gze = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=gze, src=z)
    gaz = b.call('ent.Entity.get_zone', gze)
    fb.op('JNull', reg=gaz, offset='gz_rf')
    ghop = fb.reg(cx.t('ent.Zone'))
    # the walk the gate took: an army whose gate passed the screened route (`_arrive_gate`, map `bcsrk` army -> 1) takes `aimod_route_scr`'s hop
    # (screen.py: the zones with a standing defender group above the column's power skipped), every other the plain route's
    gsk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsrk'), fb.dyn(z))
    fb.op('JNull', reg=gsk, offset='gz_plr')
    gsf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gsf, src=gsk)
    fb.op('JSLte', a=gsf, b=zero, offset='gz_plr')
    fb.op('Call3', dst=ghop, fun=helpers['route_scr'], arg0=fac, arg1=gaz, arg2=gtz)
    fb.op('JAlways', offset='gz_rd')
    fb.label('gz_plr')
    fb.op('Call2', dst=ghop, fun=helpers['route'], arg0=gaz, arg1=gtz)
    fb.label('gz_rd')
    fb.op('JNull', reg=ghop, offset='gz_rf')
    fb.op('JEq', a=ghop, b=gtz, offset='gz_dir')
    ghc = b.call('ent.Zone.getCenter', ghop)
    fb.op('JNull', reg=ghc, offset='gz_rf')
    # a hop whose centre lies near B (B's own zone: 27 from it in match 141526) is no waypoint, it is the guns: straight to the ring
    ghx, ghy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=ghx, a=b.field(ghc, 'x'), b=b.field(be, 'posx'))
    fb.op('Mul', dst=ghx, a=ghx, b=ghx)
    fb.op('Sub', dst=ghy, a=b.field(ghc, 'y'), b=b.field(be, 'posy'))
    fb.op('Mul', dst=ghy, a=ghy, b=ghy)
    fb.op('Add', dst=ghx, a=ghx, b=ghy)
    fb.op('JSLte', a=ghx, b=b.const('f64', (BC_KS_RING + BC_KS_AT) ** 2), offset='gz_dir')
    fb.op('Call3', dst=fb.reg(cx.t('void')), fun=helpers['rhop'], arg0=gze, arg1=gaz, arg2=ghop)  # the `rhop` row (travel.py)
    fb.op('Mov', dst=zx, src=b.field(ghc, 'x'))
    fb.op('Mov', dst=zy, src=b.field(ghc, 'y'))
    fb.label('gz_dir')
    _move_to(fb, b, cx, z, zx, zy, fac, rejected='gz_mf')
    _march_admit(fb, b, cx, helpers, z, fac, be)  # the accepted departure
    fb.op('Incr', dst=n)
    gsq_ = _supply_share(fb, b, cx, z, 'gz_nsm')
    fb.op('JSGte', a=gsq_, b=gsm, offset='gz_nsm')
    fb.op('Mov', dst=gsm, src=gsq_)
    fb.label('gz_nsm')
    fb.op('JAlways', offset='gz')
    fb.label('gz_mf')  # a refused send: no membership, the army stays where it is and is sent again next pass
    bks.march_release(fb, b, cx, helpers, z, 'loss', 'rejected')
    fb.op('JAlways', offset='gz')
    fb.label('gz_rf')  # no zone / no desert-free path: the army still moves straight, the reason is logged
    fb.op('Mov', dst=gwhy, src=fb.string('route'))
    _log_skip(fb, b, cx, helpers, fac, be, z, gwhy, 'gz_dir')
    fb.op('JAlways', offset='gz_dir')
    fb.label('gz_wm')  # a marcher waiting out a worm on rock (killplan 20261218-020953: 4 of 7 waves lost 6-13 marchers to `bcmem loss worm`, then `skip late`): neither sent nor released, its claim renewed; the march resumes when the hold ends
    _claim_member(fb, b, cx, helpers, bcmc, z, t, 'gz_cl', march=(fac, be))
    _log_skip(fb, b, cx, helpers, fac, be, z, gwhy, 'gz')
    fb.op('JAlways', offset='gz')
    fb.label('gz_sk')
    bks.march_release(fb, b, cx, helpers, z, 'loss', gwhy)  # a marcher the gate refuses (worm, hold, busy, dying, claim) is its owner's until it rejoins
    _log_skip(fb, b, cx, helpers, fac, be, z, gwhy, 'gz')
    fb.op('JAlways', offset='gz')
    fb.label('gzd')
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='end')
    # this member's gather clock: the first pass of this go that sent its armies (`bcapt`; the commit's clocks read the base's
    # latest one, so a member whose armies left late, e.g. after its foothold wait, is not counted out by the go time)
    fac_dz, be_dz, t_dz = fb.dyn(fac), fb.dyn(be), fb.dyn(t)
    apm = _global_map(fb, b, cx, bks.GO_APPR)
    apbm = _global_map(fb, b, cx, GO_APPR_B)
    apbv = b.call('haxe.ds.ObjectMap.get', apbm, fac_dz)
    fb.op('JNull', reg=apbv, offset='ad_ab')
    fb.op('JNotEq', a=apbv, b=be_dz, offset='ad_set')
    fb.label('ad_ab')
    apo = b.call('haxe.ds.ObjectMap.get', apm, fac_dz)
    fb.op('JNull', reg=apo, offset='ad_set')
    apq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=apq, src=apo)
    fb.op('JSGte', a=apq, b=gt, offset='ad_done')
    fb.label('ad_set')
    b.call('haxe.ds.ObjectMap.set', apm, fac_dz, t_dz)
    b.call('haxe.ds.ObjectMap.set', apbm, fac_dz, be_dz)
    # a stack that leaves late moves the planned arrival with it (killplan 20261218-082449: `kdue` 1255 was fixed by the first pass with a walk, the
    # members' armies sat in the foothold hold / `gofoot` until g1340, then walked 58 / 80 s; at g1370 Smugglers' 16 armies were 50 s out, "cannot
    # reach the ring before kdue + BC_KS_GATHER_MAX" (`gr_ar`), `arr` 0, and the `arrive` commit sent Fremen's 2 armies (197k vs Da 400k) in alone
    # 114 s "after due"). The first send of a member this go lands its stack at t + its walk: when that is later than `kdue` (and no more than
    # BC_KS_SLIP_MAX later: a capture hold's own bound) the due is that time, so the members that left together count as arriving together
    adl, ads = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('JSLte', a=gwk, b=zero, offset='ad_done')  # no walk posted: nothing to land
    fb.op('Add', dst=adl, a=t, b=gwk)
    fb.op('Sub', dst=ads, a=adl, b=kdue)
    fb.op('JSLte', a=ads, b=zero, offset='ad_done')  # on time
    fb.op('JSGt', a=ads, b=b.const('f64', BC_KS_SLIP_MAX), offset='ad_done')  # a straggler (the late rules below)
    fb.op('Mov', dst=kdue, src=adl)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.GO_DUE), be_dz, fb.dyn(kdue))
    fb.label('ad_done')
    _throttle(fb, b, cx, 'bcapl', fac_dz, 30, 'end')
    emit_kroute(fb, b, cx, helpers, fac, be, stg, apz)  # the route's hops and the standing power on them (`kroute`)
    gev2, gev3 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=gev2, a=kdue, b=t)
    fb.op('Sub', dst=gev3, a=gdep, b=gt)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'approach'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('n', fb.dyn(n)), ('walk', gwk), ('left', gev2), ('wait', gev3), ('su%', gsm)])
    fb.op('JAlways', offset='end')
    fb.label('go_raze')
    # our foothold Annex still running (map `bcfan` faction -> village, set at footann): this member sits the go out,
    # its armies keep occupying (user 2026-10-25, match 60: Fremen's Annex of Arknun started at 17:00, the go at 17:20
    # took its armies to Arrakeen and the capture stalled; Arknun stayed Atreides'). Done (ours) or lost: dropped
    fac_dr, be_dr, t_dr = fb.dyn(fac), fb.dyn(be), fb.dyn(t)
    f_ffgo = b.const('f64', BC_FF_GO_T)
    m_fann, m_fseen, m_fgo = (_global_map(fb, b, cx, n_) for n_ in (bks.FOOT_ANNEX, bks.FOOT_SEEN, bks.FOOT_GO))
    fhv = b.call('haxe.ds.ObjectMap.get', m_fann, fac_dr)
    fb.op('JNull', reg=fhv, offset='fh_d')
    fhs = b.cast(fhv, 'ent.Structure')
    fb.op('JNull', reg=fhs, offset='fh_rm')
    fhe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=fhe, src=fhs)
    fhe_d = fb.dyn(fhe)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', fhe), b=fac, offset='fh_rm')  # ours now: done
    fhg = b.field(fhs, 'siege')
    fb.op('JNull', reg=fhg, offset='fh_rm')
    # our siege is live (we besiege it, or occupy it): the capture runs (match 62: every capture was given up 60-90 s in, when the go
    # began); stamp it (map `bcffsn` village -> time seen live)
    fb.op('JNotEq', a=b.field(fhg, 'besiegingFaction'), b=fac, offset='fh_oc')
    b.call('haxe.ds.ObjectMap.set', m_fseen, fhe_d, t_dr)
    fb.op('JAlways', offset='fh_hold')
    fb.label('fh_oc')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', fhg), b=fac, offset='fh_nl')
    b.call('haxe.ds.ObjectMap.set', m_fseen, fhe_d, t_dr)
    fb.op('JAlways', offset='fh_hold')
    # not live now. A siege we had seen live that is gone is lost: the hold ends, whatever pack launched since (killplan 20261217-194621:
    # Fremen's Ulval siege ended g1745 with the village ownerless, the pack launched g1690 held the member 130 s more, `foothold` rows
    # to g1840, and the go's armies sat in the capture). Only a pack still walking in (never seen live) holds, BC_FF_GO_T from
    # its launch (match 69: Harkonnen's 8 armies on their way into Talsan were pulled back to the strike point when the go began)
    fb.label('fh_nl')
    _age(fb, b, cx, m_fseen, fhe_d, t, 'fh_ns')
    b.call('haxe.ds.ObjectMap.remove', m_fseen, fhe_d)
    fb.op('JAlways', offset='fh_rm')
    fb.label('fh_ns')
    fhgq = _age(fb, b, cx, m_fgo, fhe_d, t, 'fh_rm')
    fb.op('JSLte', a=fhgq, b=f_ffgo, offset='fh_hold')
    fb.op('JAlways', offset='fh_rm')
    fb.label('fh_hold')
    # the hold ends where the stack's departure is due (`GO_DUE` less this member's own walk, `bcet`): the capture is a supply aid, not a
    # gate, so the member leaves with the others and arrives with them (the due already counted the pack's BC_FF_GO_T, kdm above); its
    # armies are free for the march (the record goes, `_takeable`). No due yet (first pass) or no walk posted: the hold stands
    dhv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_DUE), be_dr)
    fb.op('JNull', reg=dhv, offset='fh_stay')
    dhw = b.call('haxe.ds.ObjectMap.get', bcet, fac_dr)
    fb.op('JNull', reg=dhw, offset='fh_stay')
    dhq, dhr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=dhq, src=dhv)
    fb.op('SafeCast', dst=dhr, src=dhw)
    fb.op('Sub', dst=dhq, a=dhq, b=dhr)
    fb.op('JSLte', a=dhq, b=t, offset='fh_rm')
    fb.label('fh_stay')
    _throttle(fb, b, cx, 'bcfhl', fac_dr, 30, 'mu_start')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'foothold'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', fhe)])
    fb.op('JAlways', offset='mu_start')  # the muster's part: its capture goes on
    fb.label('fh_rm')
    b.call('haxe.ds.ObjectMap.remove', m_fann, fac_dr)
    fb.label('fh_d')
    # a far member joins the ring too (a position assembles, not a clock): no `farstage` sit-out
    fb.label('gf_d')
    # the go's strike (map `bcsk` base -> time), committed by the first member whose pass finds the force
    # gathered (the gate below): every member then goes in directly, its late armies too
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), be_dr),
          offset='go_dr')
    # the ring's power and the members on it (`kstrike` ring / nm), read before either commit test so a timeout commit
    # logs the real ring: the members' fresh present power (`bcgpr`, posted at `bcgp` fresh) and those with armies on it
    rsum, rq2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rsum, src=zero)
    rsup = fb.reg(cx.t('f64'))  # the members' near-base power (`gsup`, posted by each pass), summed beside the ring's
    fb.op('Mov', dst=rsup, src=zero)
    ksring, ksnm, rsarr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ksnm, src=zero)
    fb.op('Mov', dst=rsarr, src=zero)
    # `Msum` (logged, never a bar; was `Ms`): the members' fresh posted M summed. NOT a coalition total: every posted M already counts the partners'
    # armies by position, so a three-member go counts them up to three times (killplan 190306: Msum 2.8M vs M 0.97M); the coalition's M is `M`. Maps `bcmm` / `bcmmt`), each already arrival-tested at its own
    # post (numbers.py: the refill / arrival gate). The commit bar stays the STRONGEST M (`gm`): see docs/AI-POLICY.md "Base-kill
    # campaign" (commit bar). This sum lets a killplan read what a sum bar would have asked of the same pass.
    rms = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rms, src=zero)
    kdm = fb.reg(cx.t('f64'))  # the longest walk among the members' stacks (`bcget`; 0: none can walk to the base)
    fb.op('Mov', dst=kdm, src=zero)
    rfs2 = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=rfs2, offset='rsd')
    rk2 = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rk2, src=b.const('i32', 0))
    b.loop_head('rsl')
    fb.op('JSGte', a=rk2, b=b.field(rfs2, 'length'), offset='rsd')
    rfx2 = b.call('hl.types.ArrayObj.getDyn', rfs2, rk2)
    fb.op('Incr', dst=rk2)
    bks.same_base(fb, b, cx, rfx2, be, 'rsl')  # only the members of this base's campaign are on its ring
    rmt2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.M_POST_T), rfx2)
    fb.op('JNull', reg=rmt2, offset='rsl_ms')
    fb.op('SafeCast', dst=rq2, src=rmt2)
    fb.op('Sub', dst=rq2, a=t, b=rq2)
    fb.op('JSGt', a=rq2, b=b.const('f64', BC_D_FRESH), offset='rsl_ms')
    rmv2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.M_POST), rfx2)
    fb.op('JNull', reg=rmv2, offset='rsl_ms')
    fb.op('SafeCast', dst=rq2, src=rmv2)
    fb.op('Add', dst=rms, a=rms, b=rq2)
    fb.label('rsl_ms')
    rpb2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, GO_PW_B), rfx2)
    fb.op('JNull', reg=rpb2, offset='rsl_pb')
    fb.op('JNotEq', a=rpb2, b=be_dr, offset='rsl')
    fb.label('rsl_pb')
    rpt2 = b.call('haxe.ds.ObjectMap.get', bcgpt, rfx2)
    fb.op('JNull', reg=rpt2, offset='rsl')
    fb.op('SafeCast', dst=rq2, src=rpt2)
    fb.op('JSLt', a=rq2, b=gt, offset='rsl')  # post from a prior go before re-arm
    fb.op('Sub', dst=rq2, a=t, b=rq2)
    fb.op('JSGt', a=rq2, b=b.const('f64', 2 * BC_T + 1), offset='rsl')
    rev2 = b.call('haxe.ds.ObjectMap.get', bcet, rfx2)  # its stack's walk (a fresh member's)
    fb.op('JNull', reg=rev2, offset='rsl_ne')
    fb.op('SafeCast', dst=rq2, src=rev2)
    # a member whose foothold capture runs (map `bcfan`, ours not yet) holds out of the go for what is left of its pack's BC_FF_GO_T
    # (map `bcffgo` launch time), then marches: the stack is due that much later, so the member that holds still makes it (killplan
    # 20261217-231522 g2710-2895: Harkonnen at Birnin, `footann` Success g2795 after `kdue` 2787, its walk started ~100 s late). Bounded
    # by BC_FF_GO_T, never a wait without end
    fhl = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=fhl, src=zero)
    fav = b.call('haxe.ds.ObjectMap.get', m_fann, rfx2)
    fb.op('JNull', reg=fav, offset='rsl_nf')
    fas2 = b.cast(fav, 'ent.Structure')
    fb.op('JNull', reg=fas2, offset='rsl_nf')
    fae2 = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=fae2, src=fas2)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', fae2), b=b.cast(rfx2, 'ent.Faction'), offset='rsl_nf')
    fhg2 = _age(fb, b, cx, m_fgo, fae2, t, 'rsl_nf')
    fb.op('JSGte', a=fhg2, b=f_ffgo, offset='rsl_nf')
    fb.op('Sub', dst=fhl, a=f_ffgo, b=fhg2)
    fb.label('rsl_nf')
    fb.op('Add', dst=rq2, a=rq2, b=fhl)
    fb.op('JSLte', a=rq2, b=kdm, offset='rsl_ne')
    fb.op('Mov', dst=kdm, src=rq2)
    fb.label('rsl_ne')
    rpv2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_PW_NOW), rfx2)  # present power
    fb.op('JNull', reg=rpv2, offset='rsl')
    fb.op('SafeCast', dst=rq2, src=rpv2)
    fb.op('Add', dst=rsum, a=rsum, b=rq2)
    rsv2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_PW_SUP), rfx2)
    fb.op('JNull', reg=rsv2, offset='rsl_ns')
    rq4 = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rq4, src=rsv2)
    fb.op('Add', dst=rsup, a=rsup, b=rq4)
    fb.label('rsl_ns')
    rav2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_PW_ARR), rfx2)  # ... and arriving power
    fb.op('JNull', reg=rav2, offset='rsl_na')
    rq3 = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rq3, src=rav2)
    fb.op('Add', dst=rsarr, a=rsarr, b=rq3)
    fb.label('rsl_na')
    fb.op('JSLte', a=rq2, b=zero, offset='rsl')  # members with armies on the ring (present power > 0)
    fb.op('Add', dst=ksnm, a=ksnm, b=b.const('f64', 1))
    fb.op('JAlways', offset='rsl')
    fb.label('rsd')
    fb.op('Mov', dst=ksring, src=rsum)
    # the stack is due on the ring the go time + the longest walk after it (map `bcgdu` B -> time, read by the phase's go cap): fixed at the
    # first pass that has a walk, so a member whose armies become reachable later (a foothold taken) joins late instead of moving the
    # ring's clocks (c75ce4e). One exception, `ad_set` above: a stack that actually leaves later than its slot (<= BC_KS_SLIP_MAX) moves the due to its landing
    # time, as it is walking then, not a wait. A member leaves its staging at the due time less its own walk, so the stacks arrive together: the coalition is
    # synchronized by departure, not by a point to wait on. Left already (`bcapt` of this go): its late armies follow at once
    be_ds, fac_ds = fb.dyn(be), fb.dyn(fac)
    m_gdue = _global_map(fb, b, cx, bks.GO_DUE)
    dvo = b.call('haxe.ds.ObjectMap.get', m_gdue, be_ds)
    fb.op('JNull', reg=dvo, offset='dv_n')
    fb.op('SafeCast', dst=kdue, src=dvo)
    fb.op('JSGt', a=kdue, b=gt, offset='dv_d')
    fb.label('dv_n')
    fb.op('Add', dst=kdue, a=gt, b=kdm)
    b.call('haxe.ds.ObjectMap.set', m_gdue, be_ds, fb.dyn(kdue))
    fb.label('dv_d')
    fb.op('Mov', dst=gdep, src=gt)
    fb.op('Mov', dst=gwk, src=zero)
    dpv = b.call('haxe.ds.ObjectMap.get', bcet, fac_ds)
    fb.op('JNull', reg=dpv, offset='dp_d')
    fb.op('SafeCast', dst=gwk, src=dpv)
    fb.op('Sub', dst=gdep, a=kdue, b=gwk)
    fb.label('dp_d')
    dpap = _global_map(fb, b, cx, bks.GO_APPR)
    dpapb = _global_map(fb, b, cx, GO_APPR_B)
    dpab = b.call('haxe.ds.ObjectMap.get', dpapb, fac_ds)
    fb.op('JNull', reg=dpab, offset='dp_ab')
    fb.op('JNotEq', a=dpab, b=be_ds, offset='dp_n')
    fb.label('dp_ab')
    dpa = b.call('haxe.ds.ObjectMap.get', dpap, fac_ds)
    fb.op('JNull', reg=dpa, offset='dp_n')
    fb.op('SafeCast', dst=gev, src=dpa)
    fb.op('JSLt', a=gev, b=gt, offset='dp_n')
    fb.op('Mov', dst=gdep, src=gt)
    fb.op('JAlways', offset='dp_e')
    fb.label('dp_n')
    # this member's stack has not sent an army in this go and its departure is genuinely late (> BC_T past `gdep`, not normal pass-cadence jitter)
    # before ANY member of this base has departed in this go: shift the initial stale due to `t + gwk` (082d348, 153731 g5240). Refined on
    # 20261219-120413 g6155-6205: Harkonnen had already departed at g6130 for kdue 6204, and Fremen's 3.2 s cadence lag at g6155 triggered `dp_n`
    # every 5 s, sliding shared `GO_DUE` 6204 -> 6247 while all 21 Fremen armies stayed frozen at `n=0` and Harkonnen walked into 900k alone.
    fb.op('JSLte', a=gwk, b=zero, offset='dp_e')
    fb.op('Sub', dst=q, a=t, b=gdep)
    fb.op('JSLte', a=q, b=b.const('f64', BC_T), offset='dp_e')
    fb.op('Sub', dst=q, a=t, b=gt)
    fb.op('JSGt', a=q, b=b.const('f64', BC_KS_SLIP_MAX), offset='dp_e')
    fb.op('JNull', reg=st, offset='dp_sl')
    dpfs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=dpfs, offset='dp_sl')
    dpk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=dpk, src=b.const('i32', 0))
    b.loop_head('dpl')
    fb.op('JSGte', a=dpk, b=b.field(dpfs, 'length'), offset='dp_sl')
    dpf = b.call('hl.types.ArrayObj.getDyn', dpfs, dpk)
    fb.op('Incr', dst=dpk)
    bks.same_base(fb, b, cx, dpf, be, 'dpl')
    dpfb = b.call('haxe.ds.ObjectMap.get', dpapb, dpf)
    fb.op('JNull', reg=dpfb, offset='dpl_b')
    fb.op('JNotEq', a=dpfb, b=be_ds, offset='dpl')
    fb.label('dpl_b')
    dpao = b.call('haxe.ds.ObjectMap.get', dpap, dpf)
    fb.op('JNull', reg=dpao, offset='dpl')
    fb.op('SafeCast', dst=q, src=dpao)
    fb.op('JSGte', a=q, b=gt, offset='dp_e')
    fb.op('JAlways', offset='dpl')
    fb.label('dp_sl')
    fb.op('Add', dst=kdue, a=t, b=gwk)
    fb.op('Mov', dst=gdep, src=t)
    b.call('haxe.ds.ObjectMap.set', m_gdue, be_ds, fb.dyn(kdue))
    fb.label('dp_e')
    # the strike's time: BC_KS_GATHER_MAX s into the go the strike is decided whatever the ring holds (`ks_to`: it commits
    # only a ring that can still fight, else the go restages); from BC_KS_DECIDE_T s on, a go whose ring plus the armies
    # still arriving can never reach the bar's floor restages at once (map `bcsgu`, read by the phase) instead of
    # waiting out the timer
    kda = _emit_da(fb, b, cx, dd, dg, 'ks_da')  # Da = D - Dg, floored at BC_KS_DA_FLOOR
    be_dk, t_dk = fb.dyn(be), fb.dyn(t)
    f_grow = b.const('f64', float(BC_KS_GROW))
    f_dec, f_plat = b.const('f64', BC_KS_DECIDE_T), b.const('f64', BC_KS_PLATEAU)
    kneed = fb.reg(cx.t('f64'))  # the floor: BC_KS_TO_K x the Da bar
    fb.op('Mul', dst=kneed, a=kda, b=b.const('f64', float(BC_KS_DA_K * BC_KS_TO_K)))
    # the floor shrinks with the base's remaining life, as the mass bar and the phase bars do (damage ~ N^2: the armies that shoot the rest off scale
    # with sqrt(life ratio)): killplan 20261217-221611 left the base at 1593 of 40000 hp (about 16 s of one stack's siege) and every later go
    # ended at the floor of 206-247k (`kabort` Fremen g4110, ring 103k, need 247k, hp 3): a nearly dead base is finished by what can reach it
    fb.op('Mov', dst=q, src=b.call('hxd.$Math.sqrt', b.call('ent.Entity.get_lifeRatio', be)))
    fb.op('Mul', dst=kneed, a=kneed, b=q)
    # the strike's floor (the plateau, the decide time and the timeout commit at it, `kabort` below it) is `kneed`, BC_KS_TO_K x the
    # Da bar. The mass bar (BC_KS_RING_M x M) stays the bar of the early commit (`ks_bw` below) but is no floor: as one (c4e8166,
    # 1ecb7bb) it ended every go in `kabort` (killplan 165117: six rings of 356k / 429k / 165k / 0 / 0 / 0 against M 1.0-1.5M and
    # floors of 0.65 M = 0.7-1.0M, zero strikes in 2100 s). No faction kills the base on the first try (REVERSING "Base-kill
    # arithmetic": damage ~ N^2, the kit x1.5): a strike that takes part of its life and retreats is progress, and damage is
    # permanent. Killplan 125641 took the base 100 -> 85 with one ring of 307k and to 66 with a 165k wave
    kfl = fb.reg(cx.t('f64'))
    # the mass a kill needs shrinks with the base's remaining life: damage ~ N^2 (REVERSING "Base-kill arithmetic"), so the armies
    # needed to shoot the rest off scale with sqrt(life ratio); damage is permanent, so a struck base needs a smaller ring
    kmk = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=kmk, a=q, b=b.const('f64', float(BC_KS_RING_M)))
    fb.op('Mov', dst=kfl, src=kneed)
    # solo ring floor: never let a 1-unit stray commit into 600k base guns on any strike path (`bar`, `arrive`, `melt`, `plateau`, `timeout`)
    ks_sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsol'), fac_ds)
    fb.op('JNull', reg=ks_sv, offset='ks_fl')
    fb.op('SafeCast', dst=glead, src=ks_sv)
    fb.op('JFalse', cond=glead, offset='ks_fl')
    fb.op('Mul', dst=rq2, a=q, b=b.const('f64', float(BC_SOLO_HARD_MIN * BC_KS_SOLO_FLOOR_K)))
    fb.op('JSGte', a=kfl, b=rq2, offset='ks_fl')
    fb.op('Mov', dst=kfl, src=rq2)
    fb.label('ks_fl')
    # the ring's peak this go (map `bcsrp`, dropped with the go by phase.py): a ring that stood at the floor and has shrunk since
    # is being fought where it waits (killplan 165117: ring 872k at g2230, defender's armies 520-740k on it from g2234, 356k at
    # g2305), so waiting for the mass or the arrivals only feeds it to the defenders: `ks_mt` commits what is left
    # The melt reads the power standing at the base (`rnr`: the ring, or the near-base support when that is more): an army the fight
    # call or its own order walked off the ring point into the base's fight is not lost, it only left the ring's count (144005:
    # Harkonnen's strike g6010 read ring 448k -> 333k as melt while 331k were arriving and Fremen's marchers stood in the base's fight)
    rpk, rnr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rnr, src=rsum)
    fb.op('JSGte', a=rnr, b=rsup, offset='rn_d')
    fb.op('Mov', dst=rnr, src=rsup)
    fb.label('rn_d')
    bcrp = _global_map(fb, b, cx, bks.KS_RING_PK)
    rpv = b.call('haxe.ds.ObjectMap.get', bcrp, be_dk)
    fb.op('Mov', dst=rpk, src=rnr)
    fb.op('JNull', reg=rpv, offset='rp_set')
    fb.op('SafeCast', dst=rpk, src=rpv)
    fb.op('JSGte', a=rpk, b=rnr, offset='rp_d')
    fb.op('Mov', dst=rpk, src=rnr)
    fb.label('rp_set')
    b.call('haxe.ds.ObjectMap.set', bcrp, be_dk, fb.dyn(rpk))
    fb.label('rp_d')
    # the arrival plateau: ring + arriving power (`rtot`) against its peak this go (maps `bcsap` / `bcsat`, dropped with the go by
    # phase.py): a growth of BC_KS_GROW x the floor restarts the timer, `plq` = s since. Armies still marching out of the
    # BC_KS_ARR_R reach add nothing, so the decision waits for BC_KS_DECIDE_T (the far march) before the plateau is read
    rtot, pkq, plq = (fb.reg(cx.t('f64')) for _ in range(3))
    ksw = fb.reg(cx.t('String'))  # the commit's reason (plateau / timeout / bar)
    fb.label('ks_pl')
    fb.op('Add', dst=rtot, a=rsum, b=rsarr)
    bcap, bcat = _global_map(fb, b, cx, bks.KS_ARR_PK), _global_map(fb, b, cx, bks.KS_ARR_T)
    pkv = b.call('haxe.ds.ObjectMap.get', bcap, be_dk)
    fb.op('JNull', reg=pkv, offset='pk_new')
    fb.op('SafeCast', dst=pkq, src=pkv)
    fb.op('Mul', dst=q, a=kneed, b=f_grow)
    fb.op('Add', dst=pkq, a=pkq, b=q)
    fb.op('JSLte', a=rtot, b=pkq, offset='pk_hold')
    fb.label('pk_new')
    b.call('haxe.ds.ObjectMap.set', bcap, be_dk, fb.dyn(rtot))
    b.call('haxe.ds.ObjectMap.set', bcat, be_dk, t_dk)
    fb.label('pk_hold')
    fb.op('Mov', dst=plq, src=zero)
    ptv = b.call('haxe.ds.ObjectMap.get', bcat, be_dk)
    fb.op('JNull', reg=ptv, offset='pl_d')
    fb.op('SafeCast', dst=plq, src=ptv)
    fb.op('Sub', dst=plq, a=t, b=plq)
    fb.label('pl_d')
    # the clocks below (decide / plateau / max) count from the planned arrival `kdue`: negative while the stack still marches, so the march
    # is never a wait (killplan 194621: clocks from a dispatch ended go 2 at Harkonnen's 750-out first `approach`, then outlasted the supply
    # of the armies that stood on the rendezvous)
    fb.op('Sub', dst=q, a=t, b=kdue)
    fb.op('JSGte', a=q, b=b.const('f64', BC_KS_GATHER_MAX), offset='ks_to')
    fb.op('JSLt', a=q, b=f_dec, offset='go_ef')
    fb.op('JSGte', a=rtot, b=kfl, offset='go_ef')
    fb.op('JSLt', a=plq, b=f_plat, offset='go_ef')  # still arriving: wait
    fb.op('JAlways', offset='ks_ab')  # the plateau under the floor: the go restages (no wait-out of the max)
    fb.label('go_ef')
    # kit strike: the ring lies inside B's zone and nearer than BC_RZ_MIN, so every army on it is `gin` (kept out of rarr,
    # the Raze order's list): rarr stayed empty, this gate always read nogo and the bar was never read (matches
    # 20261216-131648 / -122625: 0 `gather` rows, every strike on the timeout). The direct raze takes garr, no order, so
    # the gate asks for present power (gprs: armies on the ring or within BC_APPROACH + 60 of B) instead
    fb.op('JSLte', a=gprs, b=zero, offset='go_nr')
    # gathered: the ring's power >= BC_RING_K x D, BC_RING_M x the strongest member's M, or the Da bar and BC_KS_RING_M x M
    fb.op('Mul', dst=rq2, a=dd, b=b.const('f64', float(BC_RING_K)))
    fb.op('JSGte', a=rsum, b=rq2, offset='ks_bar')
    # ... or most of the mustered force arrived (user 2026-10-24: Smugglers struck alone at the 120 s cap with the
    # ring at 0.45 x D while Fremen's 12 and Harkonnen's 5 armies were still marching; the supporters never fought)
    fb.op('JSLte', a=gm, b=zero, offset='ks_rm')
    fb.op('JSLt', a=rsum, b=kfl, offset='ks_rm')
    fb.op('Mul', dst=rq2, a=gm, b=b.const('f64', float(BC_RING_M)))
    fb.op('JSGte', a=rsum, b=rq2, offset='ks_bw')
    fb.label('ks_rm')
    fb.op('Mul', dst=rq2, a=kda, b=b.const('f64', float(BC_KS_DA_K)))
    # ... and the ring holds BC_KS_RING_M x M too (the commit is the coalition's, not one near member's)
    fb.op('JSLt', a=rsum, b=rq2, offset='ks_mf')
    fb.op('JSLte', a=gm, b=zero, offset='ks_mt')
    fb.op('JSLt', a=rsum, b=kfl, offset='ks_mt')
    fb.op('Mul', dst=rq2, a=gm, b=kmk)
    fb.op('JSGte', a=rsum, b=rq2, offset='ks_bw')
    # ... or the ring holds the Da bar, is under the mass bar and has melted below BC_KS_MELT of its peak: commit it now
    fb.label('ks_mt')
    fb.op('Mul', dst=rq2, a=rpk, b=b.const('f64', float(1 - BC_KS_MELT)))
    fb.op('JSGte', a=rnr, b=rq2, offset='ks_rs')
    fb.op('Mov', dst=ksw, src=fb.string('melt'))
    fb.op('JAlways', offset='ks_go')
    fb.label('ks_mf')
    # a ring under the Da bar but at the floor is fought where it waits just as well (killplan 20261218-052625 go 2: ring 218k vs floor 170k and
    # 63-89k arriving, held 50 s on the ring against the defenders' 360k, 218k -> 196k -> 0, `kabort` g2285, no damage): the melt test
    # commits it too, the floor being the ring that can do damage (2f76ae6 put the melt at the Da bar, the floor of the other commits)
    fb.op('JSLt', a=rsum, b=kfl, offset='ks_rs')
    fb.op('JAlways', offset='ks_mt')
    fb.label('ks_rs')
    # ... or the stack is due on the ring (`kdue` passed), the ring holds the floor and nothing is still arriving (`arrive`): it walked in as one,
    # every second on the ring is paid in supply, and the mass bar no longer holds the commit
    fb.op('JSLt', a=rsum, b=kfl, offset='ks_dn')
    fb.op('JSLt', a=q, b=zero, offset='ks_dn')
    fb.op('Mul', dst=rq2, a=kneed, b=f_grow)
    fb.op('JSGt', a=rsarr, b=rq2, offset='ks_dn')
    fb.op('Mov', dst=ksw, src=fb.string('arrive'))
    fb.op('JAlways', offset='ks_go')
    fb.label('ks_dn')
    # ... or the arrivals stopped: the ring holds the floor and has not grown for BC_KS_PLATEAU s (from BC_KS_DECIDE_T on)
    fb.op('JSLt', a=q, b=f_dec, offset='ks_gl')
    fb.op('JSLt', a=rsum, b=kfl, offset='ks_gl')
    fb.op('JSLt', a=plq, b=f_plat, offset='ks_gl')
    fb.op('Mov', dst=ksw, src=fb.string('plateau'))
    fb.op('JAlways', offset='ks_go')
    fb.label('ks_gl')
    _throttle(fb, b, cx, 'bcgat', fac, 30, 'gap')
    # what the bar needs judged: Da / Dg, M / Mn, this member's armies on the ring and inside 80
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'gather'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('ring', rsum), ('D', dd),
                                          ('Da', kda), ('Dg', dg), ('M', gm), ('Msum', rms), ('Mn', mn), ('n', fb.dyn(gpn)), ('n80', fb.dyn(gp80)),
                                          ('arr', rsarr), ('sup', gsup), ('hold', ghold), ('need', kfl), ('due', kdue)])
    fb.op('JAlways', offset='gap')
    fb.label('go_nr')
    _throttle(fb, b, cx, 'bcng', fac, 30, 'gap')  # the log only: the march still runs (review 2026-10-25)
    ndp = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=ndp, a=gdep, b=t)  # s until this member's stack departs (negative: due already, a late member)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'nogo'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('n', b.field(garr, 'length')), ('low', fb.dyn(nlow)), ('lsup', fb.dyn(nlsp)), ('busy', fb.dyn(nbusy)),
                                          ('dd', fb.dyn(ndd)), ('due', kdue), ('dep', ndp)])
    fb.op('JAlways', offset='gap')  # its armies approach meanwhile
    # the strike commit by the ring's bar or the timeout (log `kstrike` why, the ring's power, D, M); B's life now is
    # the trade's baseline (`bcsh0`)
    fb.label('ks_to')
    fb.op('JSLt', a=rsum, b=kfl, offset='ks_ab')  # a ring under the floor does not strike: the go restages
    fb.op('Mov', dst=ksw, src=fb.string('timeout'))
    fb.op('JAlways', offset='ks_go')
    fb.label('ks_ab')
    # the go cannot bring the force together in time (the ring plus the armies still arriving under the floor, or the
    # timeout with a ring under it): the phase regroups now (reinforce at the muster, a new go restages the ring)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KS_GIVEUP), be_dk, t_dk)
    _throttle(fb, b, cx, 'bcgu', fac, 30, 'gap')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kabort'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('s', q), ('ring', rsum),
                                          ('arr', rsarr), ('need', kfl), ('D', dd), ('Da', kda), ('M', gm), ('Msum', rms), ('nm', ksnm), ('sup', gsup),
                                          ('hp%', b.call('ent.Entity.get_lifeRatio', be))])
    fb.op('JAlways', offset='gap')
    # arrival sync: the ring holds the bar, but a member's armies are still on their way in (within BC_KS_ARR_R of the ring point,
    # through the gate): the wave waits for them instead of going in alone (killplan 134810: Fremen struck at ring 389k with 179k
    # arriving, its own and Harkonnen's reinforcements reached the base 100-300 s after the wave had rotted out and 1-3 at a time).
    # The wait is bounded by what already bounds the go: the go clock's BC_KS_GATHER_MAX (the timeout commit above), and the plateau
    # (arrivals stopped growing for BC_KS_PLATEAU s from BC_KS_DECIDE_T on commits through `ks_rs`). No arrivals: the bar strikes at once
    fb.label('ks_bw')
    fb.op('Mul', dst=rq2, a=kneed, b=f_grow)
    fb.op('JSLte', a=rsarr, b=rq2, offset='ks_bar')
    fb.op('JAlways', offset='ks_rs')
    fb.label('ks_bar')
    fb.op('Mov', dst=ksw, src=fb.string('bar'))
    fb.label('ks_go')
    # the Landsraad SpacingGuildRessources window (the base heals 5% a day outside combat and has +10 armor: a Trooper's
    # hit sits at the 1-damage floor): no strike while it runs; the go's own cap ends the wait (log `kwindow`)
    kwr = _base_atb(fb, b, cx, be, BC_ATB_REGEN)
    fb.op('JSLte', a=kwr, b=zero, offset='ks_nw')
    _throttle(fb, b, cx, 'bckwn', fac, 30, 'gap')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kwindow'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('s', q),
                                          ('resregen', kwr), ('ring', ksring)])
    fb.op('JAlways', offset='gap')
    fb.label('ks_nw')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KS_HP0), be_dk, fb.dyn(b.call('ent.Entity.get_lifeRatio', be)))
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kstrike'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('why', ksw),
                                          ('s', q), ('D', dd), ('M', gm), ('Msum', rms), ('ring', ksring), ('nm', ksnm), ('arr', rsarr), ('near', rnr), ('pk', rpk),
                                          ('sup', gsup), ('hold', ghold), ('hp%', b.call('ent.Entity.get_lifeRatio', be))])
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.KS_GIVEUP), be_dk)
    fb.label('go_r')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.STRIKE), be_dk, t_dk)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'strike'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('D', dd), ('M', gm), ('hp%', b.call('ent.Entity.get_lifeRatio', be))])
    fb.op('JAlways', offset='go_dr')
    _give(c, apok=apok, apx=apx, apy=apy, apz=apz, bcl=bcl, garr=garr, gt=gt, gprs=gprs, gsup=gsup, ghold=ghold)
