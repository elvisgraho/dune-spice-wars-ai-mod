"""Hunts: running-order checks followed by at most one new chase or contest.

build_hunt owns register allocation, shared callbacks and the new-hunt pass.
running emits checks for existing hunts into the same builder using explicit
keyword inputs. support owns shared logging, base proximity and arrival checks.
"""
from rules.common import *  # noqa: F401,F403
from rules.armyclaims import _bk_partner, _bk_target, _capture_record, _rallying
from rules.crumbs import _crumb_begin, _crumb_end
from rules import bkstate as bks
from rules.commands import _move_to
from rules.hunt.support import HUNT_FC_T, _log_hunt, _near_base, _late
from rules.hunt.running import _emit_running


def build_hunt(cx, helpers, pw, free, hthreat, land, terrain, supok, short, sieged, cover, defend, neutral,
               owner_pw):
    """aimod_hunt(mil, dt): abort pass every CHECK s, start pass every START s (see module doc). Threat is always
    aimod_hthreat around the prey's faction (a third party at war with it doesn't count, one allied with it only
    if it arrives before we finish), and the target group holds only that faction's armies, the one nearest the
    anchor first: Engage walks every hunter to group.entities[0] and they fight nobody else on the way."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    eta_fn = helpers['eta']  # rules/travel.py
    guard = fb.try_()
    _crumb_begin(fb, b, cx, helpers, 'hunt')  # step probe: `rfail` names a run that died silently
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    t = b.field(state, 'time')
    armies = b.field(state, 'armies')
    alen = b.field(armies, 'length')
    villages = b.field(state, 'villages')
    fb.op('JNull', reg=villages, offset='end')
    vlen = b.field(villages, 'length')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')
    orders_obj = b.field(ctrl, 'aiOrders')
    orders = b.field(orders_obj, 'orders')
    fb.op('JNull', reg=orders, offset='end')
    no_orders = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=no_orders)
    hunt_r, local = b.const('f64', HUNT_R), b.const('f64', LOCAL)
    home_r, home_exit = b.const('f64', HOME_R), b.const('f64', HOME_EXIT)
    defend_r, leash = b.const('f64', DEFEND_R), b.const('f64', LEASH)
    contest_r = b.const('f64', CONTEST_R)
    contact, drift_r = b.const('f64', CONTACT), b.const('f64', DRIFT_R)
    enter, abort = _ratio(fb, b, ENTER), _ratio(fb, b, ABORT)
    sup_enter = _ratio(fb, b, SUP_ENTER)
    gather_r = b.const('f64', GATHER_R)
    kill = _ratio(fb, b, KILL)
    kill_x = _ratio(fb, b, KILL / ENTER)  # need (= ENTER x threat / terrain) x this = KILL x threat / terrain
    dfs = fb.reg(cx.t('ent.Structure'))  # our besieged structure (defensive posture), else null
    tc, tm, q, tv = (fb.reg(cx.t('f64')) for _ in range(4))  # enemy / own turret cover, scratch, scratch
    no_ent = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=no_ent)
    t_false, t_true = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_false, value=False)
    fb.op('Bool', dst=t_true, value=True)

    def cover_at(dst, at, exclude, own):
        fb.op('CallN', dst=dst, fun=cover, args=[fac, at, exclude, t_true if own else t_false, no_orders])
    pf = fb.reg(cx.t('ent.Faction'))  # the prey's faction (null: neutral raiders / unknown besieger)

    def threat_at(dst, at, dn):
        fb.op('CallN', dst=dst, fun=hthreat, args=[fac, at, local, pf, dn])

    def besieger(s):
        """pf = the faction besieging structure s, else its occupier (aimod_sieged's measure; null: raiders)."""
        lbl = f'bs{len(fb.ops)}'
        fb.op('Null', dst=pf)
        sg = b.field(s, 'siege')
        fb.op('JNull', reg=sg, offset=lbl)
        fb.op('Mov', dst=pf, src=b.field(sg, 'besiegingFaction'))
        fb.op('JNotNull', reg=pf, offset=lbl)
        fb.op('Mov', dst=pf, src=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg))
        fb.label(lbl)
    gap = b.const('f64', HUNT_GAP)
    zero, zi, one = b.const('f64', 0), b.const('i32', 0), b.const('i32', 1)
    big = b.const('f64', 1 << 30)
    i, j, k = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    p, h, m, need, sd, sdx, tf = (fb.reg(cx.t('f64')) for _ in range(7))
    cnt, war, vis, home, nn = (fb.reg(cx.t('i32')) for _ in range(5))
    ok, losing, neu = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    ourdd = fb.reg(cx.t('bool'))  # one of the hunt's armies stands in a deep desert zone (abort pass)
    ent_r = fb.reg(cx.t('ent.Entity'))
    first = fb.reg(cx.t('ent.Entity'))
    core = fb.reg(cx.t('ent.Entity'))  # abort pass: the live member nearest our land (sd); the group is judged there
    ve, found = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    idx = fb.reg(cx.t('i32'))
    lastmap = _global_map(fb, b, cx, 'hunt')
    objmap = _global_map(fb, b, cx, 'hobj')
    # chase progress per order: time of the last progress, prey power and our distance to it at that moment
    pt_map, pp_map, pd_map = (_global_map(fb, b, cx, n) for n in ('hpt', 'hpp', 'hpd'))
    pp = fb.reg(cx.t('f64'))  # live prey power (group members)
    prog, close = _ratio(fb, b, 1 - PROGRESS), b.const('f64', CLOSE)
    rtf, rpf, rdf = (fb.reg(cx.t('f64')) for _ in range(3))
    givemap = _global_map(fb, b, cx, 'hgive')  # army -> time a chase on it was given up
    conmap = _global_map(fb, b, cx, 'hcon')  # contest order -> the village it defends (abort `won`)
    gvf = fb.reg(cx.t('f64'))

    tripd, tripl = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    trip_e = fb.reg(cx.t('ent.Entity'))

    def _trip(a, da, back, dst):
        """dst = back + min(da, back + land(a)): the off-land walk to the anchor (da from army a) + the way back."""
        fb.op('Mov', dst=trip_e, src=a)
        fb.op('Call2', dst=tripl, fun=land, arg0=fac, arg1=trip_e)
        fb.op('Add', dst=tripl, a=tripl, b=back)
        lbl = _uid('trip')
        fb.op('Mov', dst=dst, src=da)
        fb.op('JSLte', a=dst, b=tripl, offset=lbl)
        fb.op('Mov', dst=dst, src=tripl)
        fb.label(lbl)
        fb.op('Add', dst=dst, a=dst, b=back)

    hax, hay, hat = (_global_map(fb, b, cx, n) for n in ('hax', 'hay', 'hat'))
    ax_, ay_ = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))

    def given_up(e, skip):
        """Jump to `skip` if a chase on army e was given up less than GIVEUP_T s ago (it outruns us), or e stands
        within LOCAL of where a hunt of ours aborted on supply / weak / turret / desert less than HUNT_AREA_T s ago."""
        gv = b.call('haxe.ds.ObjectMap.get', givemap, fb.dyn(e))
        lbl, la = f'gu{len(fb.ops)}', _uid('ga')
        fb.op('JNull', reg=gv, offset=lbl)
        fb.op('SafeCast', dst=gvf, src=gv)
        fb.op('Sub', dst=gvf, a=t, b=gvf)
        fb.op('JSLt', a=gvf, b=b.const('f64', GIVEUP_T), offset=skip)
        fb.label(lbl)
        av = b.call('haxe.ds.ObjectMap.get', hat, fb.dyn(fac))
        fb.op('JNull', reg=av, offset=la)
        fb.op('SafeCast', dst=gvf, src=av)
        fb.op('Sub', dst=gvf, a=t, b=gvf)
        fb.op('JSGte', a=gvf, b=b.const('f64', HUNT_AREA_T), offset=la)
        fb.op('SafeCast', dst=ax_, src=b.call('haxe.ds.ObjectMap.get', hax, fb.dyn(fac)))
        fb.op('SafeCast', dst=ay_, src=b.call('haxe.ds.ObjectMap.get', hay, fb.dyn(fac)))
        fb.op('Sub', dst=ax_, a=b.field(e, 'posx'), b=ax_)
        fb.op('Sub', dst=ay_, a=b.field(e, 'posy'), b=ay_)
        fb.op('Mul', dst=ax_, a=ax_, b=ax_)
        fb.op('Mul', dst=ay_, a=ay_, b=ay_)
        fb.op('Add', dst=ax_, a=ax_, b=ay_)
        fb.op('JSLt', a=ax_, b=b.const('f64', LOCAL * LOCAL), offset=skip)
        fb.label(la)

    _emit_running(
        _trip=_trip, abort=abort, b=b, besieger=besieger, big=big, close=close, cnt=cnt,
        conmap=conmap, contact=contact, contest_r=contest_r, core=core, cover_at=cover_at, cx=cx,
        defend=defend, dfs=dfs, drift_r=drift_r, ent_r=ent_r, enter=enter, eta_fn=eta_fn, fac=fac,
        fb=fb, first=first, found=found, free=free, gap=gap, givemap=givemap, h=h, hat=hat,
        hax=hax, hay=hay, helpers=helpers, home=home, home_exit=home_exit, hunt_r=hunt_r, i=i,
        idx=idx, j=j, k=k, kill=kill, land=land, lastmap=lastmap, leash=leash, local=local,
        losing=losing, m=m, need=need, neu=neu, neutral=neutral, nn=nn, no_ent=no_ent,
        no_orders=no_orders, objmap=objmap, ok=ok, one=one, orders=orders, ourdd=ourdd, p=p,
        pd_map=pd_map, pf=pf, pp=pp, pp_map=pp_map, prog=prog, pt_map=pt_map, pw=pw, q=q, rdf=rdf,
        rpf=rpf, rtf=rtf, sd=sd, sdx=sdx, short=short, sieged=sieged, state=state,
        sup_enter=sup_enter, supok=supok, t=t, tc=tc, terrain=terrain, tf=tf, threat_at=threat_at,
        tm=tm, tripd=tripd, tv=tv, ve=ve, villages=villages, vis=vis, vlen=vlen, void=void,
        war=war, zero=zero, zi=zi,
    )

    # ---- 2. start pass: at most one new hunt
    fb.label('new')
    _tick(fb, b, cx, t, START, 'end')
    last = b.call('haxe.ds.ObjectMap.get', lastmap, fb.dyn(fac))
    lastf = fb.reg(cx.t('f64'))
    fb.op('JNull', reg=last, offset='gapok')
    fb.op('SafeCast', dst=lastf, src=last)
    fb.op('Sub', dst=lastf, a=t, b=lastf)
    fb.op('JSLt', a=lastf, b=gap, offset='end')
    fb.label('gapok')
    best_h, best_m, best_s = b.const('f64', 0), b.const('f64', 0), b.const('f64', 0)
    best_d, best_sd = b.const('f64', 0), b.const('f64', 0)
    bdwn = fb.reg(cx.t('bool'))  # the chosen candidate is a contest of our own village
    fb.op('Bool', dst=bdwn, value=False)
    best = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=best)
    best_pf = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=best_pf)
    anc, best_anc, prey = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=best_anc)
    # capture guard: our captures in Action that the forecast says we lose (gcaps: their targets)
    gtg, best_g = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=gtg)
    fb.op('Null', dst=best_g)
    gcaps = _new_array(fb, b, cx)
    gk, gix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    gte = fb.reg(cx.t('ent.Entity'))
    gfc = fb.reg(cx.t('f64'))
    gfa = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=gfa, value=True)
    fb.op('JNull', reg=orders, offset='gc_done')
    fb.op('Mov', dst=gk, src=zi)
    b.loop_head('gc')
    fb.op('JSGte', a=gk, b=b.field(orders, 'length'), offset='gc_done')
    go_ = b.cast(b.call('hl.types.ArrayObj.getDyn', orders, gk), 'logic.ai.AIOrder')
    fb.op('Incr', dst=gk)
    fb.op('JNull', reg=go_, offset='gc')
    fb.op('EnumIndex', dst=gix, value=b.field(go_, 'type'))
    fb.op('JNotEq', a=gix, b=b.const('i32', MILITARY), offset='gc')
    fb.op('JNotEq', a=b.field(go_, 'phase'), b=b.const('i32', ACTION), offset='gc')
    gtt = b.field(go_, 'targetType')
    fb.op('JNull', reg=gtt, offset='gc')
    fb.op('EnumIndex', dst=gix, value=gtt)
    fb.op('JNotEq', a=gix, b=b.const('i32', T_STRUCT), offset='gc')
    fb.op('Mov', dst=gte, src=b.call('logic.ai.AIOrder.getTarget', go_))
    fb.op('JNull', reg=gte, offset='gc')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', gte), b=fac, offset='gc')
    gu_ = b.field(go_, 'units')
    fb.op('JNull', reg=gu_, offset='gc')
    fb.op('CallN', dst=gfc, fun=helpers['forecast'], args=[fac, gte, b.const('f64', GUARD_FC_T), gfa, gu_])
    fb.op('JSGte', a=gfc, b=_ratio(fb, b, GUARD_FC), offset='gc')
    b.call('hl.types.ArrayObj.push', gcaps, fb.dyn(gte))
    fb.op('JAlways', offset='gc')
    fb.label('gc_done')
    dmin, w, sc = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    dmina = fb.reg(cx.t('ent.Entity'))  # the nearest free army (aimod_eta in the arrival test)
    one_f, contest_w, dist0 = b.const('f64', 1), b.const('f64', CONTEST_W), b.const('f64', DIST0)
    mode, best_mode, two = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), b.const('i32', 2)  # 0 chase 1 contest 2 neutral
    fb.op('Mov', dst=mode, src=zi)
    fb.op('Mov', dst=best_mode, src=zi)
    # minor contest: a village not ours (neutral / a third faction's) farther than CONTEST_NEAR from our land: worth
    # stopping, less than our own or one next to us; no contest priority (scored like a chase), no `objective` abort
    minor = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=minor, value=False)
    far = fb.reg(cx.t('bool'))  # neutral prey away from our land: only in contact and crushing it (KILL)
    best_far = fb.reg(cx.t('bool'))  # the chosen candidate's `far`
    fb.op('Bool', dst=best_far, value=False)
    rr, best_rr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # join radius of the candidate / of the best
    fb.op('Mov', dst=best_rr, src=hunt_r)
    best_t = b.const('f64', 0)  # enemy turret cover at the chosen anchor (logged as T)
    fb.op('Call1', dst=dfs, fun=defend, arg0=fac)
    # right after an `objective` abort only contests may start
    lo = b.call('haxe.ds.ObjectMap.get', objmap, fb.dyn(fac))
    fb.op('JNull', reg=lo, offset='chase')
    fb.op('SafeCast', dst=lastf, src=lo)
    fb.op('Sub', dst=lastf, a=t, b=lastf)
    fb.op('JSLt', a=lastf, b=gap, offset='cdone')
    fb.label('chase')
    # (a) chase candidates: visible at-war armies near our land
    e = _army_loop(fb, b, armies, alen, i, 'cand', 'cdone')
    eo = b.call('ent.Entity.get_owner', e)
    fb.op('JNull', reg=eo, offset='cand')
    fb.op('JEq', a=eo, b=fac, offset='cand')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, eo), offset='cand')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', e, fac), offset='cand')
    given_up(e, 'cand')
    fb.op('Mov', dst=ent_r, src=e)
    fb.op('Call2', dst=sd, fun=land, arg0=fac, arg1=ent_r)
    # next to a capture of ours we'd lose (gcaps): huntable however far from our land (capture guard)
    fb.op('Null', dst=gtg)
    gj = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=gj, src=zi)
    b.loop_head('gq')
    fb.op('JSGte', a=gj, b=b.field(gcaps, 'length'), offset='gq_d')
    gce = b.cast(b.call('hl.types.ArrayObj.getDyn', gcaps, gj), 'ent.Entity')
    fb.op('Incr', dst=gj)
    fb.op('JNull', reg=gce, offset='gq')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', gce, ent_r), b=b.const('f64', GUARD_R), offset='gq')
    fb.op('Mov', dst=gtg, src=gce)
    fb.op('JAlways', offset='away')
    fb.label('gq_d')
    fb.op('JSGt', a=sd, b=defend_r, offset='cand')  # only intruders near our land (defensive posture)
    z = b.call('ent.Entity.get_zone', e)
    fb.op('JNull', reg=z, offset='away')
    fb.op('JNotEq', a=b.field(z, 'owner'), b=eo, offset='away')
    fb.op('JSGt', a=sd, b=home_r, offset='cand')  # on its own land: only right next to us
    fb.label('away')
    v = fb.reg(cx.t('ent.Structure'))  # the contest village (b); null on a chase (a), where _late is not reached
    fb.op('Null', dst=v)
    fb.op('Mov', dst=pf, src=eo)
    fb.op('Mov', dst=anc, src=e)
    fb.op('Mov', dst=prey, src=e)
    fb.op('Mov', dst=w, src=one_f)
    fb.op('Mov', dst=rr, src=hunt_r)
    fb.op('Bool', dst=far, value=False)
    fb.op('JAlways', offset='eval')
    # (b) contest candidates: villages near our land besieged by an at-war faction (objective: weight CONTEST_W,
    # the group is anchored on the village)
    fb.label('cdone')
    fb.op('Null', dst=v)  # no contest village yet (the raider pass (c) reaches eval with an empty village list)
    fb.op('Null', dst=gtg)
    fb.op('Mov', dst=mode, src=one)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('vcand')
    fb.op('JSGte', a=i, b=vlen, offset='vdone')
    fb.op('Mov', dst=v, src=b.cast(b.call('hl.types.ArrayObj.getDyn', villages, i), 'ent.Structure'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=v, offset='vcand')
    fb.op('Bool', dst=minor, value=False)
    fb.op('Call2', dst=ok, fun=sieged, arg0=fac, arg1=v)
    fb.op('JFalse', cond=ok, offset='vcand')
    # stake: while we defend a capture of ours (aimod_defend), a pillage elsewhere gets no armies: they are the
    # capture's (Atreides sent 3 armies 787 to Sharas' renegade pillage while Fremen closed on Grim-in)
    fb.op('JNull', reg=dfs, offset='vstk')
    fb.op('JEq', a=v, b=dfs, offset='vstk')
    _pillaging(fb, b, cx, dfs, 'vstk')
    _pillaging(fb, b, cx, v, 'vcand')
    fb.label('vstk')
    fb.op('Mov', dst=ent_r, src=v)
    fb.op('Call2', dst=sd, fun=land, arg0=fac, arg1=ent_r)
    # one of our next Annex choices (map `akeep`, rules/raid.py annex-keep, within AKEEP_T) is contested however far
    # (user: Harkonnen pillaged Fremen's next Annex Hulsan 3 times in 25 min; a pillage leaves it Devastated 20 days)
    akx = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=akx, value=False)
    fb.op('Mov', dst=rr, src=hunt_r)
    # an at-war capture within CONTEST_R (DEFEND_R + a short run: Atreides annexed Tab-riyah / Aegkus / Ars-sud
    # 496-548 from Fremen's villages unopposed, user); farther, up to CONTEST_RIDE_R, while a thumper is free (the
    # contest rides: rules/ride.py), and our armies up to HUNT_R + RIDE_LEG away can join (the ride carries them)
    fb.op('JSLte', a=sd, b=contest_r, offset='vnear')
    fb.op('JSGt', a=sd, b=b.const('f64', CONTEST_RIDE_R), offset='vakp')
    _ride_free(fb, b, cx, fac, t, 'vakp')
    fb.op('Mov', dst=rr, src=b.const('f64', HUNT_R + RIDE_LEG))
    fb.op('JAlways', offset='vnear')
    fb.label('vakp')
    # a base-kill partner's village besieged / occupied by the leader: contested however far, like our next Annex
    # (the partner check further down sat behind this distance gate: 13 leader sieges on members' villages and no
    # partner contest, match 2026-10-25 01:05)
    vpg = b.field(v, 'siege')
    fb.op('JNull', reg=vpg, offset='vp_no')
    vpf = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=vpf, src=b.field(vpg, 'besiegingFaction'))
    fb.op('JNotNull', reg=vpf, offset='vp_have')
    fb.op('Mov', dst=vpf, src=b.call('ent.comp.SiegeComponent.getOccupierFaction', vpg))
    fb.op('JNull', reg=vpf, offset='vp_no')
    fb.label('vp_have')
    vpl = _bk_target(fb, b, cx, fac, 'vp_no')
    fb.op('JNotEq', a=vpf, b=vpl, offset='vp_no')
    vpo = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=vpo, src=b.call('ent.Entity.get_owner', ent_r))
    fb.op('JNull', reg=vpo, offset='vp_no')
    _bk_partner(fb, b, cx, fac, vpo, 'vp_yes')
    fb.op('JAlways', offset='vp_no')
    fb.label('vp_yes')
    fb.op('Bool', dst=akx, value=True)  # a full contest (not minor)
    fb.op('JAlways', offset='vnear')
    fb.label('vp_no')
    akt = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'akeep', fac), fb.dyn(v))
    fb.op('JNull', reg=akt, offset='vcand')
    fb.op('SafeCast', dst=q, src=akt)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', AKEEP_T), offset='vcand')
    fb.op('Bool', dst=akx, value=True)
    fb.label('vnear')
    # the village we defend (ours, or a neutral one in our home ring: aimod_defend) or any of ours: everyone free
    # within GATHER_R comes (vanilla Regroup gathers them)
    dfe = fb.reg(cx.t('ent.Entity'))
    fb.op('JNull', reg=dfs, offset='vchk')
    fb.op('Mov', dst=dfe, src=dfs)
    fb.op('JEq', a=ent_r, b=dfe, offset='vgath')
    fb.label('vchk')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ent_r), b=fac, offset='notown')
    fb.label('vgath')
    fb.op('Mov', dst=rr, src=gather_r)
    fb.op('JAlways', offset='vown')
    fb.label('notown')
    fb.op('JNotNull', reg=dfs, offset='vcand')  # defending: our own villages first
    fb.op('JSLte', a=sd, b=b.const('f64', CONTEST_NEAR), offset='vown')
    # a base-kill partner's village besieged / occupied by the leader: a full contest (user 2026-10-24: Atreides
    # bullied Fremen while Smugglers / Harkonnen looked on; kick him off, then go for the base)
    ptg = b.field(v, 'siege')
    fb.op('JNull', reg=ptg, offset='pt_no')
    ptf = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=ptf, src=b.field(ptg, 'besiegingFaction'))
    fb.op('JNotNull', reg=ptf, offset='pt_have')
    fb.op('Mov', dst=ptf, src=b.call('ent.comp.SiegeComponent.getOccupierFaction', ptg))
    fb.op('JNull', reg=ptf, offset='pt_no')
    fb.label('pt_have')
    ptl = _bk_target(fb, b, cx, fac, 'pt_no')
    fb.op('JNotEq', a=ptf, b=ptl, offset='pt_no')
    pto = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=pto, src=b.call('ent.Entity.get_owner', ent_r))
    fb.op('JNull', reg=pto, offset='pt_no')
    _bk_partner(fb, b, cx, fac, pto, 'vown')
    fb.label('pt_no')
    fb.op('JTrue', cond=akx, offset='vown')  # our next Annex: a full contest
    fb.op('Bool', dst=minor, value=True)
    fb.label('vown')
    besieger(v)
    fb.op('Mov', dst=anc, src=ent_r)
    fb.op('Mov', dst=prey, src=ent_r)
    fb.op('Mov', dst=w, src=contest_w)
    fb.op('Bool', dst=far, value=False)
    # shared evaluation (anc, prey, pf, w, sd = anc's distance to our land): our side first (dmin sets how long
    # the prey's allies have to arrive)
    fb.label('eval')
    # a contest of our OWN village (dwn): we defend it, our turrets / militia fight beside us, its loss gives the
    # besieger its Hegemony: every army that can come counts (armies refilling at a Resupply order too, `dfree`) and
    # the entry is parity (DEF_HOPE_IN, the defense's own bar), not the attacker's ENTER
    dwn = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=dwn, value=False)
    fb.op('JNotEq', a=mode, b=one, offset='dwn_x')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', anc), b=fac, offset='dwn_x')
    fb.op('Bool', dst=dwn, value=True)
    fb.label('dwn_x')
    cover_at(tm, anc, anc, True)
    fb.op('Mov', dst=m, src=tm)  # our turrets there fight with us
    fb.op('Mov', dst=dmin, src=big)
    fb.op('Null', dst=dmina)
    y = _army_loop(fb, b, my_armies, mlen, j, 'mloop', 'mdone2')
    dy = b.call('ent.Entity.getDistTo', y, anc)
    fb.op('JSGt', a=dy, b=rr, offset='mloop')
    fb.op('Call2', dst=ok, fun=free, arg0=y, arg1=orders)
    fb.op('JTrue', cond=ok, offset='mfree')
    # a contest (P_CONTEST, above a rally) counts and takes armies held only by a rally claim (P_RALLY: a rally
    # walk / gather, the base-kill march): aimod_free rejects every claim above a chase, so the 9 armies our rally had
    # gathered at Arntah, 185 from Shawahad, never counted for its contest (M 184-360k vs 380-620k needed, `cneed`
    # x 9) while the rally itself gave up `late` twice and Atreides' Liberate took the village (user 2026-10-24)
    fb.op('JNotEq', a=mode, b=one, offset='mloop')
    fb.op('JFalse', cond=dwn, offset='mnd')
    fb.op('Call2', dst=ok, fun=helpers['dfree'], arg0=y, arg1=orders)
    fb.op('JTrue', cond=ok, offset='mfree')
    fb.label('mnd')
    _capture_record(fb, b, cx, y, 'mloop')  # a running capture's member stays with it (armyclaims `_capture_record`)
    _rallying(fb, b, cx, y, t, 'mfree', 'mloop')
    fb.label('mfree')
    # supply for the trip: the walk there off our land (an army at home: ~sd; one already out: ~dy) + the way back
    # (the way back alone passed Smugglers' stack 313 from a Fremen harvester 282 off their land: `supply` abort
    # on arrival, three hunts into the same spot in 90 s)
    _trip(y, dy, sd, tripd)
    # a contest may ride (rules/ride.py): the ride carries up to RIDE_LEG of the way there at no supply (same as
    # trippick / the raid budget); the way back is walked
    rsk = _uid('rsk')
    fb.op('JNotEq', a=mode, b=one, offset=rsk)
    fb.op('Sub', dst=tripl, a=tripd, b=sd)
    _ride_leg(fb, b, cx, fac, t, tripl, critical=True)
    fb.op('Add', dst=tripd, a=tripl, b=sd)
    fb.label(rsk)
    fb.op('Call3', dst=ok, fun=supok, arg0=y, arg1=tripd, arg2=sup_enter)
    fb.op('JFalse', cond=ok, offset='mloop')
    fb.op('Call1', dst=p, fun=pw, arg0=y)
    fb.op('Add', dst=m, a=m, b=p)
    fb.op('JSGte', a=dy, b=dmin, offset='mloop')
    fb.op('Mov', dst=dmin, src=dy)
    fb.op('Mov', dst=dmina, src=y)
    fb.op('JAlways', offset='mloop')
    fb.label('mdone2')
    fb.op('JSGte', a=dmin, b=big, offset='cs_free')  # no free army in reach (our turrets alone don't hunt)
    # contest that can't arrive before the capture ends: skip (Smugglers' contest of Fremen's Annex of Tuoiel started
    # 329 away 36 s into the 72 s capture and arrived after it)
    fb.op('JNotEq', a=mode, b=one, offset='lt_ok')
    lq, lrem, lp = _late(fb, b, cx, v, dmin, t, 'lt_late', 'lt_ok', fac=fac, eta=(eta_fn, dmina))
    fb.label('lt_late')
    _throttle(fb, b, cx, 'hlate', v, 30, 'next')
    _log_hunt(fb, b, cx, helpers, fac, 'nogo', 'late', anc, lq, lrem, {'pr': lp})
    fb.op('JAlways', offset='next')
    fb.label('lt_ok')
    threat_at(h, anc, dmin)
    threat_at(p, prey, dmin)  # the abort pass looks at the group
    fb.op('JSGte', a=h, b=p, offset='hmax')
    fb.op('Mov', dst=h, src=p)
    fb.label('hmax')
    fb.op('JEq', a=mode, b=two, offset='hneuy')  # neutral prey: raiders busy elsewhere fight back too
    fb.op('JNotEq', a=mode, b=one, offset='hneu')
    fb.op('JNotNull', reg=pf, offset='hneu')  # contest of a raider siege: its raiders count
    fb.label('hneuy')
    fb.op('Call3', dst=p, fun=neutral, arg0=fac, arg1=prey, arg2=local)
    fb.op('Add', dst=h, a=h, b=p)
    fb.label('hneu')
    # turret cover at the anchor (not the anchor's own turrets: a besieged village's turrets are silent)
    cover_at(tc, anc, anc, False)
    # ... and an enemy main base near the prey, as the abort pass weighs it (else a chase towards it starts and
    # aborts on the next check)
    sbm, sbw = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('f64'))
    _near_base(fb, b, cx, state, fac, prey, sbm, sbw)
    fb.op('JNull', reg=sbm, offset='sbdone')
    cover_at(q, sbm, no_ent, False)
    fb.op('Mul', dst=q, a=q, b=sbw)
    fb.op('JSLte', a=q, b=tc, offset='sbdone')
    fb.op('Mov', dst=tc, src=q)
    fb.label('sbdone')
    fb.op('Add', dst=h, a=h, b=tc)
    # prey in the deep desert: supply drains several times faster there (wind + zone factor), a chase is a
    # starvation march (Smugglers 2 armies 127 -> 0 supply in ~25 s after a raider): only in contact and crushing it
    pz = b.call('ent.Entity.get_zone', prey)
    fb.op('JNull', reg=pz, offset='nodeep')
    fb.op('JFalse', cond=b.call('ent.Zone.isDeepDesert', pz), offset='nodeep')
    fb.op('Bool', dst=far, value=True)
    fb.label('nodeep')
    # contest next to our village: entry falls from ENTER to TEN_ENTER with contact tension (AI-POLICY §5c)
    enx, tq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=enx, src=enter)
    fb.op('JNotEq', a=mode, b=one, offset='tx')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=anc)
    fb.op('Call2', dst=tq, fun=helpers['tension'], arg0=fac, arg1=ae)
    fb.op('Mul', dst=tq, a=tq, b=_ratio(fb, b, ENTER - TEN_ENTER))
    fb.op('Sub', dst=enx, a=enx, b=tq)
    fb.label('tx')
    fb.op('JFalse', cond=dwn, offset='txo')
    fb.op('Mov', dst=enx, src=_ratio(fb, b, DEF_HOPE_IN))
    fb.label('txo')
    fb.op('Mul', dst=need, a=h, b=enx)
    fb.op('Call2', dst=tf, fun=terrain, arg0=fac, arg1=b.call('ent.Entity.get_zone', anc))
    fb.op('SDiv', dst=need, a=need, b=tf)  # their land: 1.5 / 0.8 = 1.9x needed; ours: 1.15x
    fb.op('JSLt', a=m, b=need, offset='cs_need')
    # contest size floor, as the sizing applies it (armies alone >= DEF_HOPE_IN x max(threat, the forecast's their
    # side) / terrain): a contest failing it at sizing after winning the pick (contests outrank chases) blocked every chase
    # Raiders only (pf null: rebels / a raid occupying our village): no forecast side. The forecast counts every at-war
    # army within REACT_R's walk as able to join, and a stack held in a fight elsewhere (Fremen at Alifin, 250-400
    # from Rabnah, never moving towards it) set the floor 330-780k against rebels worth 75-280k: 8 `cfloor` rows, the
    # village occupied for the rest of the match (AI-POLICY §5c rebels). Armies within LOCAL are in h already, and
    # the abort pass judges the group with the same HUNT_FC_T forecast at its core.
    fb.op('JNotEq', a=mode, b=one, offset='cfloor')
    fb.op('Mov', dst=q, src=zero)
    fb.op('JNull', reg=pf, offset='cfraid')
    _fc_theirs(fb, b, cx, helpers, fac, prey, q, contest=True)
    fb.label('cfraid')
    fb.op('JSGte', a=q, b=h, offset='cfmax')
    fb.op('Mov', dst=q, src=h)
    fb.label('cfmax')
    fb.op('SDiv', dst=q, a=q, b=tf)
    fb.op('Mul', dst=q, a=q, b=_ratio(fb, b, DEF_HOPE_IN))
    fb.op('Sub', dst=p, a=m, b=tm)  # armies alone
    fb.op('JSLt', a=p, b=q, offset='cs_floor')
    fb.label('cfloor')
    # a chase while we defend, or under enemy turret cover: only when the prey is in contact and we have KILL x
    # (its threat + cover)
    fb.op('JEq', a=mode, b=one, offset='score')
    fb.op('JTrue', cond=far, offset='restrict')
    fb.op('JNotNull', reg=dfs, offset='restrict')
    fb.op('JSLte', a=tc, b=zero, offset='score')
    fb.label('restrict')
    fb.op('JSGt', a=dmin, b=contact, offset='next')
    fb.op('Mul', dst=q, a=need, b=kill_x)
    fb.op('JSLt', a=m, b=q, offset='next')
    fb.label('score')
    # score = threat / (distance of our nearest free army + DIST0)^2: the enemy in front of us first (linear distance
    # let a stack twice as strong twice as far win while another walked past under our noses); contests (goal 4)
    # outrank every chase (goal 5) by CONTEST_W, else the `objective` abort cancels the chase it picked
    fb.op('Add', dst=sc, a=dmin, b=dist0)
    fb.op('Mul', dst=sc, a=sc, b=sc)
    fb.op('SDiv', dst=sc, a=h, b=sc)
    fb.op('JNotEq', a=mode, b=one, offset='scx')
    fb.op('JTrue', cond=minor, offset='scx')
    # contest band by stake: home captures > far captures > home pillages > far pillages (> every chase)
    cw = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cw, src=contest_w)
    _pillaging(fb, b, cx, v, 'scpil')
    fb.op('JAlways', offset='scnp')
    fb.label('scpil')
    fb.op('Mul', dst=cw, a=cw, b=_ratio(fb, b, CONTEST_PIL_W))
    fb.label('scnp')
    _base_near(fb, b, cx, fac, anc, DEF_NEAR_R, 'schome')
    fb.op('JAlways', offset='scadd')
    fb.label('schome')
    fb.op('Mul', dst=q, a=contest_w, b=_ratio(fb, b, CONTEST_HOME_W))
    fb.op('Add', dst=cw, a=cw, b=q)
    fb.label('scadd')
    fb.op('Add', dst=sc, a=sc, b=cw)
    fb.label('scx')
    fb.op('JNull', reg=gtg, offset='scg')
    fb.op('Mul', dst=q, a=contest_w, b=_ratio(fb, b, GUARD_CW))
    fb.op('Add', dst=sc, a=sc, b=q)
    fb.label('scg')
    fb.op('JSLte', a=sc, b=best_s, offset='next')
    fb.op('Mov', dst=best_s, src=sc)
    fb.op('Mov', dst=best_d, src=dmin)
    fb.op('Mov', dst=best_h, src=h)
    fb.op('Mov', dst=best_m, src=m)
    fb.op('Mov', dst=best_sd, src=sd)
    fb.op('Mov', dst=best_rr, src=rr)
    fb.op('Mov', dst=best_t, src=tc)
    fb.op('Mov', dst=best, src=prey)
    fb.op('Mov', dst=best_anc, src=anc)
    fb.op('Mov', dst=best_mode, src=mode)
    fb.op('Mov', dst=bdwn, src=dwn)
    fb.op('Mov', dst=best_pf, src=pf)
    fb.op('Mov', dst=best_far, src=far)
    fb.op('Mov', dst=best_g, src=gtg)
    fb.op('JAlways', offset='next')
    # a contest of our own (or the defended) village dropped: say why (Atreides' 6 full armies 443 from Sandsud
    # stayed idle while Harkonnen annexed it, no hunt row at all). free = no free army within reach, need = short of
    # the entry ratio, floor = short of the contest floor (q)
    for why in ('free', 'need', 'floor'):
        fb.label(f'cs_{why}')
        fb.op('JNotEq', a=mode, b=one, offset='next')
        fb.op('JSLt', a=rr, b=gather_r, offset='next')
        _throttle(fb, b, cx, 'cskip', anc, 30, 'next')
        _log_hunt(fb, b, cx, helpers, fac, 'nogo', 'c' + why, anc, h, m, {'dn': need, 'fl': q, 'dm': dmin})
        fb.op('JAlways', offset='next')
    fb.label('next')
    fb.op('JEq', a=mode, b=one, offset='vcand')
    fb.op('JEq', a=mode, b=two, offset='ncand')
    fb.op('JAlways', offset='cand')
    # (c) neutral candidates, only when no at-war chase or contest qualifies ("after the enemy"): visible
    # raiders (rebels, Fremen raids, marauders, ...) near our land (they raid our villages), or anywhere in
    # contact of our free armies when we crush them (far: KILL test, like a chase under turret cover)
    fb.label('vdone')
    fb.op('JNotNull', reg=best, offset='chosen')
    fb.op('Mov', dst=mode, src=two)
    e = _army_loop(fb, b, armies, alen, i, 'ncand', 'chosen')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', e), offset='ncand')
    nrd = b.field(e, 'raid')
    fb.op('JNull', reg=nrd, offset='ncand')
    # raiders on a faction we're at war with do our work (they are hostile only to their target): never help it
    # (user; Smugglers hunted Raiders raiding Harkonnen's Odlab at 93:00 / 104:40, Harkonnen those on Atreides'
    # Mar-riyah at 30:40, all rt false). Raiders on us, on nobody or on a faction at peace with us stay candidates
    ntf = b.field(nrd, 'targetFaction')
    fb.op('JNull', reg=ntf, offset='ntf_ok')
    fb.op('JEq', a=ntf, b=fac, offset='ntf_ok')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', state, fac, ntf), offset='ncand')
    fb.label('ntf_ok')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', e, fac), offset='ncand')
    given_up(e, 'ncand')
    fb.op('Mov', dst=ent_r, src=e)
    fb.op('Call2', dst=sd, fun=land, arg0=fac, arg1=ent_r)
    fb.op('Bool', dst=far, value=False)
    fb.op('JSLte', a=sd, b=defend_r, offset='nnear')
    fb.op('Bool', dst=far, value=True)
    fb.label('nnear')
    fb.op('Null', dst=pf)
    fb.op('Mov', dst=anc, src=e)
    fb.op('Mov', dst=prey, src=e)
    fb.op('Mov', dst=w, src=one_f)
    fb.op('Mov', dst=rr, src=hunt_r)
    fb.op('JAlways', offset='eval')
    fb.label('chosen')
    fb.op('JNull', reg=best, offset='end')
    fb.op('Mov', dst=sd, src=best_sd)  # logged sd = the chosen anchor's

    # target = group of the prey faction's armies around the anchor (the besieged village for a contest, else the
    # prey; neutral hunt: the raiders there), the one nearest the anchor first: Engage walks every hunter to
    # entities[0] and they fight nobody else on the way (a mixed group sent Harkonnen towards an Atreides stack past
    # the Fremen prey). Vanilla checkStructures pattern; the group drops dead members and removes itself when
    # empty; checkEngageOrder requires a Group target for ArmyFight
    def member(lp, ok):
        """Fall through to label `ok` if army x of loop `lp` belongs in the group, else jump back to `lp`. Fog of
        war: only armies we see (an unseen one can't be targeted)."""
        fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', x, fac), offset=lp)
        xo = b.call('ent.Entity.get_owner', x)
        fb.op('JNotNull', reg=xo, offset=f'{lp}own')
        fb.op('JEq', a=best_mode, b=two, offset=f'{lp}rd')
        fb.op('JNotEq', a=best_mode, b=one, offset=lp)
        fb.op('JNotNull', reg=best_pf, offset=lp)  # contest of a raider siege (no besieging faction): its raiders
        fb.label(f'{lp}rd')
        fb.op('JNull', reg=b.field(x, 'raid'), offset=lp)
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, best_anc), b=local, offset=lp)
        fb.op('JAlways', offset=ok)
        fb.label(f'{lp}own')
        fb.op('JEq', a=xo, b=fac, offset=lp)
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, best_anc), b=local, offset=lp)
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, xo), offset=lp)
        # no prey faction (raider-siege contest, neutral hunt): raiders only. A Fremen F_Harvester 201 from
        # Atreides' Qartnah joined a raider contest, outlived the raiders and was chased (H 0) to a `supply` abort, twice
        fb.op('JNull', reg=best_pf, offset=lp)
        fb.op('JNotEq', a=xo, b=best_pf, offset=lp)
        fb.label(ok)
    nx = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=nx)
    nd = b.const('f64', 1 << 30)
    x = _army_loop(fb, b, armies, alen, j, 'grp1', 'grp1done')
    member('grp1', 'g1ok')
    dx_ = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dx_, src=b.call('ent.Entity.getDistTo', x, best_anc))
    # an armed member first: Atreides walked 7 armies past a 155k escort to a 0-power F_Harvester 110 from it
    gpw = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=gpw, fun=pw, arg0=x)
    fb.op('JSGt', a=gpw, b=b.const('f64', 0), offset='g1arm')
    fb.op('Add', dst=dx_, a=dx_, b=b.const('f64', 1 << 20))
    fb.label('g1arm')
    fb.op('JSGte', a=dx_, b=nd, offset='grp1')
    fb.op('Mov', dst=nd, src=dx_)
    fb.op('Mov', dst=nx, src=x)
    fb.op('JAlways', offset='grp1')
    fb.label('grp1done')
    fb.op('JNotNull', reg=nx, offset='grp1ok')
    # siege state but no besieger in reach: logged, an `objective` abort may have released a chase for this (Fremen
    # 41:36 for a raider siege of Harkonnen's O-ram, Smugglers 50:33 Tal-ras: no contest followed either)
    _log_hunt(fb, b, cx, helpers, fac, 'nogroup', None, best_anc, best_h, best_m, {'mode': best_mode})
    fb.op('JAlways', offset='end')
    fb.label('grp1ok')
    garr = _new_array(fb, b, cx)
    b.call('hl.types.ArrayObj.push', garr, fb.dyn(nx))
    x = _army_loop(fb, b, armies, alen, j, 'grp', 'grpdone')
    member('grp', 'gpush')
    fb.op('JEq', a=x, b=nx, offset='grp')
    b.call('hl.types.ArrayObj.push', garr, fb.dyn(x))
    fb.op('JAlways', offset='grp')
    fb.label('grpdone')
    # the abort pass judges the group at its core (the member nearest our land) incl. enemy turret cover there; the
    # start judged only the anchor (the village of a contest, the nearest prey of a chase). Fremen's contest of Sandmur
    # started (T 0) and aborted `turret` 3 s later, the core standing by Harkonnen's Fa-lulah (T 100k); Fremen's chase of
    # H_Trooper 2001 started (T 0, 4 armies 265k vs 94k) and aborted `turret` 19 s later at the group's core 1889 (T 8.8k,
    # the nearest army 209 away: the abort wants contact), log 20261217-105315 g1970 / g1989. Same measure here: a
    # contest under cover at the core doesn't start; a chase only as the restricted case (our nearest army in contact,
    # KILL x (threat + cover) held), the abort's own turret test
    cco = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=cco)
    csd, cq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=csd, src=big)
    cg = _army_loop(fb, b, garr, b.field(garr, 'length'), j, 'ctg', 'ctgd')
    fb.op('Mov', dst=ent_r, src=cg)
    fb.op('Call2', dst=cq, fun=land, arg0=fac, arg1=ent_r)
    fb.op('JSGte', a=cq, b=csd, offset='ctg')
    fb.op('Mov', dst=csd, src=cq)
    fb.op('Mov', dst=cco, src=cg)
    fb.op('JAlways', offset='ctg')
    fb.label('ctgd')
    fb.op('JNull', reg=cco, offset='ct_ok')
    cover_at(cq, cco, no_ent, False)
    fb.op('JSLte', a=cq, b=zero, offset='ct_ok')
    fb.op('JEq', a=best_mode, b=one, offset='ct_no')
    fb.op('JSGt', a=best_t, b=zero, offset='ct_ok')  # the anchor is covered too: the restricted tests already ran there
    fb.op('JSGt', a=best_d, b=contact, offset='ct_no')
    cth, ctf = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Call2', dst=ctf, fun=terrain, arg0=fac, arg1=b.call('ent.Entity.get_zone', best_anc))
    fb.op('Add', dst=cth, a=best_h, b=cq)
    fb.op('Mul', dst=cth, a=cth, b=kill)
    fb.op('SDiv', dst=cth, a=cth, b=ctf)
    fb.op('JSGte', a=best_m, b=cth, offset='ct_ok')
    fb.label('ct_no')
    _throttle(fb, b, cx, 'hturt', best_anc, 30, 'end')
    _log_hunt(fb, b, cx, helpers, fac, 'nogo', 'turret', best_anc, best_h, best_m, {'T': cq})
    fb.op('JAlways', offset='end')
    fb.label('ct_ok')
    # force (policy §1.6 concentrate, not everything): our free armies in reach (same tests as the evaluation),
    # nearest first, until HUNT_TO (KILL for a restricted start) x their side / terrain; past HUNT_CAP x group + 1
    # armies, stop once the entry ratio (ENTER, or KILL restricted) holds. Their side = max(the start's threat,
    # the forecast's their side at the prey, common._fc_theirs): enemy armies free to come within REACT_R's walk
    # raise the force. Contests
    # (mode 1) take armies until HUNT_TO whatever the count, every free army in reach if short (policy §5a goal 2)
    hs, tfb, goal, gate, mt, dq = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Mov', dst=hs, src=best_h)
    fb.op('Mov', dst=dq, src=zero)
    fb.op('JNull', reg=best_pf, offset='hs_raid')  # raiders only: their side is h (see the contest floor above)
    _fc_theirs(fb, b, cx, helpers, fac, best, dq, contest=True)  # a structure here is a contested village (review)
    fb.label('hs_raid')
    fb.op('JSGte', a=hs, b=dq, offset='hs_ok')
    fb.op('Mov', dst=hs, src=dq)
    fb.label('hs_ok')
    # prey on its own faction's land (not a contest): the owner's unseen armies count as we know them
    # (aimod_owner_pw at that zone's village; fog: Smugglers lost 3 of 4 / 98% on harvester hunts in Fremen land at
    # est 355-520k vs 40-49k, the defenders out of sight)
    fb.op('JEq', a=best_mode, b=one, offset='ho_d')
    hpo = b.call('ent.Entity.get_owner', best_anc)
    fb.op('JNull', reg=hpo, offset='ho_d')
    hz = b.call('ent.Entity.get_zone', best_anc)
    fb.op('JNull', reg=hz, offset='ho_d')
    fb.op('JNotEq', a=b.field(hz, 'owner'), b=hpo, offset='ho_d')
    hv = b.call('ent.Zone.getVillage', hz)
    fb.op('JNull', reg=hv, offset='ho_d')
    fb.op('Call2', dst=dq, fun=owner_pw, arg0=fac, arg1=hv)
    fb.op('JSLte', a=dq, b=hs, offset='ho_d')
    fb.op('Mov', dst=hs, src=dq)
    fb.label('ho_d')
    fb.op('Call2', dst=tfb, fun=terrain, arg0=fac, arg1=b.call('ent.Entity.get_zone', best_anc))
    fb.op('SDiv', dst=hs, a=hs, b=tfb)
    fb.op('Mul', dst=goal, a=hs, b=_ratio(fb, b, HUNT_TO))
    fb.op('Mul', dst=gate, a=hs, b=enter)
    # restricted start (far, defending, under enemy cover; not a contest): KILL for both
    fb.op('JEq', a=best_mode, b=one, offset='sz_norm')
    fb.op('JTrue', cond=best_far, offset='sz_kill')
    fb.op('JNotNull', reg=dfs, offset='sz_kill')
    fb.op('JSLte', a=best_t, b=zero, offset='sz_norm')
    fb.label('sz_kill')
    fb.op('Mul', dst=goal, a=hs, b=kill)
    fb.op('Mov', dst=gate, src=goal)
    fb.label('sz_norm')
    cap = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cap, src=b.field(garr, 'length'))
    fb.op('Mul', dst=cap, a=cap, b=b.const('i32', HUNT_CAP))
    fb.op('Add', dst=cap, a=cap, b=one)
    # armies alone fill goal and gate, every mode (the evaluation still counts our cover): main-base guns x3 filled
    # both before one army was added, so Harkonnen sent single armies at 58k Rebels by Fonval (order balance 0.01
    # for 40 s); the prey doesn't stay under our guns, the hunt follows it
    fb.op('Mov', dst=mt, src=zero)
    arr = _new_array(fb, b, cx)
    ny = fb.reg(cx.t('ent.Army'))
    nd2 = fb.reg(cx.t('f64'))
    b.loop_head('sel')
    fb.op('Null', dst=ny)
    fb.op('Mov', dst=nd2, src=big)
    y = _army_loop(fb, b, my_armies, mlen, j, 'gloop', 'gdone')
    dg = b.call('ent.Entity.getDistTo', y, best_anc)
    fb.op('JSGt', a=dg, b=best_rr, offset='gloop')
    fb.op('JSGte', a=dg, b=nd2, offset='gloop')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', arr, fb.dyn(y)), offset='gloop')
    fb.op('Call2', dst=ok, fun=free, arg0=y, arg1=orders)
    fb.op('JTrue', cond=ok, offset='gfree')
    fb.op('JNotEq', a=best_mode, b=one, offset='gloop')  # a contest takes rally-held armies too (see eval)
    fb.op('JFalse', cond=bdwn, offset='gnd')
    fb.op('Call2', dst=ok, fun=helpers['dfree'], arg0=y, arg1=orders)
    fb.op('JTrue', cond=ok, offset='gfree')
    fb.label('gnd')
    _capture_record(fb, b, cx, y, 'gloop')
    _rallying(fb, b, cx, y, t, 'gfree', 'gloop')
    fb.label('gfree')
    _trip(y, dg, sd, tripd)
    fb.op('Call3', dst=ok, fun=supok, arg0=y, arg1=tripd, arg2=sup_enter)
    fb.op('JFalse', cond=ok, offset='gloop')
    fb.op('Mov', dst=ny, src=y)
    fb.op('Mov', dst=nd2, src=dg)
    fb.op('JAlways', offset='gloop')
    fb.label('gdone')
    fb.op('JNull', reg=ny, offset='seldone')
    b.call('hl.types.ArrayObj.push', arr, fb.dyn(ny))
    fb.op('Call1', dst=dq, fun=pw, arg0=ny)
    fb.op('Add', dst=mt, a=mt, b=dq)
    fb.op('JSGte', a=mt, b=goal, offset='seldone')
    # contest: up to the goal however many armies that takes (no cap / gate stop), all in reach if it isn't met.
    # Not everyone: Harkonnen sent all 21 armies 540 to Eyron (29k besieger, goal 56k) while 850k Fremen closed on
    # Qafiel, where those armies stood
    fb.op('JEq', a=best_mode, b=one, offset='sel')
    fb.op('JSLt', a=b.field(arr, 'length'), b=cap, offset='sel')
    fb.op('JSGte', a=mt, b=gate, offset='seldone')
    fb.op('JAlways', offset='sel')
    fb.label('seldone')
    # the force must still pass the entry ratio on their side incl. aimod_react (the evaluation saw only the
    # start's threat): Smugglers sent 2 S_Troopers (72.6k) at an F_Harvester with a 43.6k F_Trooper able to come
    # (gate 81.7k); contests go short of it (policy §5a goal 2), but not below DEF_HOPE_IN x their side, the
    # defense's own hopeless measure: Atreides sent 1 army (41k) to contest Fanih against a 297k side (gate 446k)
    # and its rally judged Fanih outmatched 2 s later; the rally / Defense own a fight we can't even match
    fb.op('Bool', dst=ok, value=False)
    fb.op('JSGte', a=mt, b=gate, offset='size_ok')
    fb.op('JNotEq', a=best_mode, b=one, offset='fail')
    fb.op('Mul', dst=dq, a=hs, b=_ratio(fb, b, DEF_HOPE_IN))
    fb.op('JSLt', a=mt, b=dq, offset='fail')
    fb.label('size_ok')
    # ... and the battle forecast at the anchor with the selected armies over HUNT_FC_T, the measure the abort pass
    # uses (entry ENTER, a contest DEF_HOPE_IN as above, a restricted chase KILL; abort ABORT): no start that the
    # next check would call weak. Neutral hunts keep their own measure (the forecast counts no foreign raiders)
    fb.op('JEq', a=best_mode, b=two, offset='fc_ok')
    sfc, sneed = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    satk = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=satk, value=True)
    fb.op('Mov', dst=sneed, src=enter)
    fb.op('JNotEq', a=best_mode, b=one, offset='fc_ch')
    fb.op('Bool', dst=satk, value=False)
    fb.op('Mov', dst=sneed, src=_ratio(fb, b, DEF_HOPE_IN))
    fb.op('JAlways', offset='fc_go')
    fb.label('fc_ch')
    fb.op('JTrue', cond=best_far, offset='fc_k')
    fb.op('JNotNull', reg=dfs, offset='fc_k')
    fb.op('JSLte', a=best_t, b=zero, offset='fc_go')
    fb.label('fc_k')
    fb.op('Mov', dst=sneed, src=kill)
    fb.label('fc_go')
    sae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=sae, src=best_anc)
    # judged where the abort pass judges it: at the group's core (the member nearest our land, `cco` above), not at
    # the anchor. The core can stand ~190 from the village with other armies within its 250, which the anchor-centred
    # forecast never saw (Fremen's Zay-dak contests, log 20261217-105315 g2130 / g2170: started at H 224k / 243k,
    # aborted `weak` 12 s / 5 s later at the core, H 577k / 590k; their side at the village itself doubled within
    # 5 s too (dhope H 449k at g2135), so part of that may have been real reinforcement)
    fb.op('JNull', reg=cco, offset='fc_at')
    fb.op('Mov', dst=sae, src=cco)
    fb.label('fc_at')
    fb.op('CallN', dst=sfc,fun=helpers['forecast'], args=[fac, sae, b.const('f64', HUNT_FC_T), satk, arr])
    fb.op('JSLt', a=sfc, b=sneed, offset='fail')
    # task board (rules/board.py, shadow): this launch vs the faction's other open tasks
    bkind = fb.reg(cx.t('String'))
    fb.op('Mov', dst=bkind, src=fb.string('chase'))
    fb.op('JNotEq', a=best_mode, b=one, offset='bk_c')
    fb.op('Mov', dst=bkind, src=fb.string('contest'))
    fb.label('bk_c')
    btg = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=btg, src=best_anc)
    fb.op('JNull', reg=best_g, offset='bk_g')
    fb.op('Mov', dst=btg, src=best_g)
    fb.op('Mov', dst=bkind, src=fb.string('guard'))
    fb.label('bk_g')
    _bd = fb.reg(cx.t('bool'))
    _bk = fb.reg(cx.t('String'))
    fb.op('Mov', dst=_bk, src=bkind)
    _bT = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=_bT, src=b.const('f64', 0))
    _ba = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Mov', dst=_ba, src=arr)
    _bq = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=_bq, value=True)
    _be = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=_be, src=btg)
    fb.op('CallN', dst=_bd, fun=helpers['board'], args=[fac, _bk, _be, sfc, _bT, _ba, _bq])
    fb.op('JFalse', cond=_bd, offset='fail')  # yields to a better task (live kinds only): no start, logged ok false
    fb.label('fc_ok')
    create = cx.fn('logic.ai.$AIEntityGroup.create')
    nul = fb.reg(cx.code.types[create.type.value].definition.args[1].value)
    fb.op('Null', dst=nul)
    grp = fb.reg(cx.t('logic.ai.AIEntityGroup'))
    fb.op('Call2', dst=grp, fun=create.findex.value, arg0=garr, arg1=nul)

    add = cx.fn('logic.ai.AIOrders.addOrder')
    at = [a.value for a in cx.code.types[add.type.value].definition.args]
    kind = fb.reg(cx.t('logic.ai.AIOrderType'))
    fb.op('MakeEnum', dst=kind, construct=MILITARY, args=[])
    fb.op('Mov', dst=ent_r, src=grp)
    nulls = []
    for n in (6, 7, 8, 9, 10):  # sa, mm, om, data, onComplete
        r = fb.reg(at[n])
        fb.op('Null', dst=r)
        nulls.append(r)
    res = fb.reg(cx.t('logic.ai.AIOrder'))
    # a contest may ride a worm (rules/ride.py plan gate, map `wcon` faction -> 1 around the call); a chase never: a
    # moving prey isn't where the worm lands
    wcon = _global_map(fb, b, cx, 'wcon')
    fb.op('JNotEq', a=best_mode, b=one, offset='wc_no')
    b.call('haxe.ds.ObjectMap.set', wcon, fb.dyn(fac), fb.dyn(b.const('i32', 1)))
    fb.label('wc_no')
    fb.op('CallN', dst=res, fun=helpers.get('addOrder', add.findex.value),
          args=[orders_obj, kind, b.const('i32', 5), arr, ent_r, fb.string('ArmyFight')] + nulls)
    b.call('haxe.ds.ObjectMap.remove', wcon, fb.dyn(fac))
    fb.op('Bool', dst=ok, value=False)
    fb.op('JNull', reg=res, offset='fail')
    fb.op('Bool', dst=ok, value=True)
    b.call('haxe.ds.ObjectMap.set', lastmap, fb.dyn(fac), fb.dyn(t))
    fb.op('JNull', reg=best_g, offset='gnorec')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'hgrd'), fb.dyn(res), fb.dyn(best_g))
    fb.label('gnorec')
    fb.op('JNotEq', a=best_mode, b=one, offset='fail')
    b.call('haxe.ds.ObjectMap.set', conmap, fb.dyn(res), fb.dyn(best_anc))  # a contest: abort `won` once it's lifted
    fb.label('fail')
    _log_hunt(fb, b, cx, helpers, fac, 'start', None, best, best_h, best_m,
              {'n': b.field(arr, 'length'), 'ng': b.field(garr, 'length'), 'ok': ok, 'sd': sd, 'dm': best_d,
               'anc': best_anc, 'T': best_t, 'goal': goal, 'gate': gate, 'Ms': mt, 'grd': best_g})
    fb.label('end')
    _crumb_end(fb, b, cx, 'hunt')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()



__all__ = ['build_hunt']
