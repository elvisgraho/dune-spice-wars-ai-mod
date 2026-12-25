"""Base-kill campaign section: this member's pass setup and the shared move / claim helpers (`_route_move`, 
`_ours_claimed`), then the dispatch to the go or the muster."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _rallying
from rules import bkstate as bks
from rules.commands import _get_snap_army_fn, _move_to
from rules.bkcamp.shared import *  # noqa: F401,F403

BC_BACK_D = 100      # a route hop this much farther from the target than the army: the plain (no worm pass) path
BC_HOP_AT = 25       # a route hop whose zone centre is this close to the army: walk straight on


def _get_hop_point_fn(cx):
    """Cached standalone HL fn: `(army: MobileEntity, hop: Zone) -> PointImpl | null`.
    Snaps `Zone.getCenter(hop)` toward `army` (skipping flyers) BEFORE checking `BC_HOP_AT` and verifies the snapped
    point still lies in `hop`. Returns null when `hop` should be advanced (null center, snapped out of `hop`, or army
    already within `BC_HOP_AT` of the snapped center). Outlined to save registers in `build_bk_campaign`."""
    fid = cx.__dict__.get('_aimod_hop_pt')
    if fid is not None:
        return fid
    t_pt = cx.t('h2d.col.PointImpl')
    x_i, y_i = cx.field(t_pt, 'x'), cx.field(t_pt, 'y')
    snap_army = _get_snap_army_fn(cx)
    fb = FB(cx, [cx.t('ent.MobileEntity'), cx.t('ent.Zone')], t_pt)
    b = B(fb)
    out = fb.reg(t_pt)
    fb.op('Null', dst=out)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    fb.op('JNull', reg=1, offset='done')
    hc = b.call('ent.Zone.getCenter', 1)
    fb.op('JNull', reg=hc, offset='done')
    sx, sy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Field', dst=sx, obj=hc, field=x_i)
    fb.op('Field', dst=sy, obj=hc, field=y_i)
    sp = fb.reg(t_pt)
    fb.op('Call3', dst=sp, fun=snap_army, arg0=0, arg1=sx, arg2=sy)
    fb.op('JNull', reg=sp, offset='nosnap')
    fb.op('Field', dst=sx, obj=sp, field=x_i)
    fb.op('Field', dst=sy, obj=sp, field=y_i)
    fb.op('Mov', dst=hc, src=sp)
    gs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    wd = b.field(b.field(gs, 'inst'), 'world')
    fb.op('JNull', reg=wd, offset='nosnap')
    sz = b.call('world.World.getZoneAt', wd, sx, sy)
    fb.op('JNotEq', a=sz, b=1, offset='done')  # snapped out of hop: advance to next hop
    fb.label('nosnap')
    dx, dy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dx, a=b.field(0, 'posx'), b=sx)
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Sub', dst=dy, a=b.field(0, 'posy'), b=sy)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('JSLt', a=dx, b=b.const('f64', BC_HOP_AT * BC_HOP_AT), offset='done')
    fb.op('Mov', dst=out, src=hc)
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    fid = fb.build()
    cx.__dict__['_aimod_hop_pt'] = fid
    return fid


BC_WIN_T = 60        # s: Da under half its running median this long = a strike window (Plan B shadow log, logging only)
BC_PASSROW_T = 4     # s: the per-pass go row (`bcamp` act bcp) at most this often per faction
BC_GUN_R = 80        # armies this close to the base are inside its guns (the siege count)
BC_HOME_R = 450      # the leader's armies this close to its base are its home army
BC_NEAR_R = 300      # the `bcp` row's `n300`: our armies this close to the base (the strike's reach: 80 inside the guns, 300 one wave step away)


def _emit_instrument(fb, b, cx, helpers, fac, ld, st, be, t, dd, dg, ph, zero):
    """Logging only. Returns f64 / i32 registers:
    da = D - Dg (the defender's army part, never below 0), nlead = the leader's armies within BC_HOME_R of the base,
    n80 = our armies within BC_GUN_R of it, n300 = our armies within BC_NEAR_R of it (the inside ones included), hpv / hpm = the base's raw life and max life. Also keeps the strike window:
    a running median of Da (frugal tracker: x1.03 / x0.97 per pass, not updated while Da is under half of it) in map
    `bcdam`; Da under half of it for BC_WIN_T s logs `window` w=open (t0 = start), the end of that logs w=close."""
    da, hpv, hpm = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Sub', dst=da, a=dd, b=dg)
    u = _uid('bki')
    fb.op('JSGte', a=da, b=zero, offset=u + 'p')
    fb.op('Mov', dst=da, src=zero)
    fb.label(u + 'p')
    fb.op('Mov', dst=hpv, src=b.field(be, 'life'))
    # max life = life / lifeRatio (0 when the ratio is 0: a dead base)
    fb.op('Mov', dst=hpm, src=zero)
    lr = b.call('ent.Entity.get_lifeRatio', be)
    fb.op('JSLte', a=lr, b=zero, offset=u + 'q')
    fb.op('SDiv', dst=hpm, a=hpv, b=lr)
    fb.label(u + 'q')
    nlead, n80, n300, k = (fb.reg(cx.t('i32')) for _ in range(4))
    fb.op('Mov', dst=nlead, src=b.const('i32', 0))
    fb.op('Mov', dst=n80, src=b.const('i32', 0))
    fb.op('Mov', dst=n300, src=b.const('i32', 0))
    sarr = b.field(st, 'armies')
    fb.op('JNull', reg=sarr, offset=u + 'd')
    a = _army_loop(fb, b, sarr, b.field(sarr, 'length'), k, u + 'l', u + 'd')
    ao = b.call('ent.Entity.get_owner', a)
    fb.op('JNull', reg=ao, offset=u + 'l')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u + 'l')
    dist = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dist, src=b.call('ent.Entity.getDistTo', a, be))
    fb.op('JEq', a=ao, b=ld, offset=u + 'n')
    fb.op('JNotEq', a=ao, b=fac, offset=u + 'l')
    fb.op('JSGt', a=dist, b=b.const('f64', BC_NEAR_R), offset=u + 'l')
    fb.op('Incr', dst=n300)
    fb.op('JSGt', a=dist, b=b.const('f64', BC_GUN_R), offset=u + 'l')
    fb.op('Incr', dst=n80)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'n')
    fb.op('JSGt', a=dist, b=b.const('f64', BC_HOME_R), offset=u + 'l')
    fb.op('Incr', dst=nlead)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')
    # strike window
    bcdam, bcdaw, bcdao = (_global_map(fb, b, cx, nm) for nm in (bks.WIN_MEDIAN, bks.WIN_START, bks.WIN_OPEN))
    mv = b.call('haxe.ds.ObjectMap.get', bcdam, fb.dyn(fac))
    m = fb.reg(cx.t('f64'))
    fb.op('JNotNull', reg=mv, offset=u + 'm')
    b.call('haxe.ds.ObjectMap.set', bcdam, fb.dyn(fac), fb.dyn(da))
    fb.op('JAlways', offset=u + 'w')
    fb.label(u + 'm')
    fb.op('SafeCast', dst=m, src=mv)
    half = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=half, a=m, b=_ratio(fb, b, 0.5))
    fb.op('JSLt', a=da, b=half, offset=u + 'b')
    # not under half: close an open window, drop the start, move the median
    ov = b.call('haxe.ds.ObjectMap.get', bcdao, fb.dyn(fac))
    fb.op('JNull', reg=ov, offset=u + 'nc')
    wst = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=wst, src=ov)
    dur = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dur, a=t, b=wst)
    _log_ev(fb, b, cx, helpers, 'window', [('f', fb.get(fac, 'kind')), ('w', 'close'), ('tgt', be), ('t0', wst),
                                           ('dur', dur), ('Da', da), ('med', m)])
    b.call('haxe.ds.ObjectMap.remove', bcdao, fb.dyn(fac))
    fb.label(u + 'nc')
    b.call('haxe.ds.ObjectMap.remove', bcdaw, fb.dyn(fac))
    fb.op('JSGt', a=da, b=m, offset=u + 'up')
    fb.op('JSLt', a=da, b=m, offset=u + 'dn')
    fb.op('JAlways', offset=u + 'sv')
    fb.label(u + 'up')
    fb.op('Mul', dst=m, a=m, b=_ratio(fb, b, 1.03))
    fb.op('Add', dst=m, a=m, b=b.const('f64', 1))  # (a median stuck at 0 can rise)
    fb.op('JAlways', offset=u + 'sv')
    fb.label(u + 'dn')
    fb.op('Mul', dst=m, a=m, b=_ratio(fb, b, 0.97))
    fb.label(u + 'sv')
    b.call('haxe.ds.ObjectMap.set', bcdam, fb.dyn(fac), fb.dyn(m))
    fb.op('JAlways', offset=u + 'w')
    # under half of the median: start the clock; BC_WIN_T s on, open the window (once)
    fb.label(u + 'b')
    sv = b.call('haxe.ds.ObjectMap.get', bcdaw, fb.dyn(fac))
    wst2 = fb.reg(cx.t('f64'))
    fb.op('JNotNull', reg=sv, offset=u + 'hs')
    b.call('haxe.ds.ObjectMap.set', bcdaw, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset=u + 'w')
    fb.label(u + 'hs')
    fb.op('SafeCast', dst=wst2, src=sv)
    dur2 = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dur2, a=t, b=wst2)
    fb.op('JSLt', a=dur2, b=b.const('f64', BC_WIN_T), offset=u + 'w')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', bcdao, fb.dyn(fac)), offset=u + 'w')
    b.call('haxe.ds.ObjectMap.set', bcdao, fb.dyn(fac), fb.dyn(wst2))
    _log_ev(fb, b, cx, helpers, 'window', [('f', fb.get(fac, 'kind')), ('w', 'open'), ('tgt', be), ('t0', wst2),
                                           ('dur', dur2), ('Da', da), ('med', m)])
    fb.label(u + 'w')
    return da, nlead, n80, n300, hpv, hpm


def _emit_pass_row(fb, b, cx, helpers, fac, be, ph, dd, dg, da, n80, n300, hpv, hpm):
    """Logging only: during a go (phase 2) one `bcamp` act bcp row per pass (at most one per BC_PASSROW_T s per
    faction): the base's raw life `life` / `lifemax` (the old `hp` stays the rounded percent), our armies inside BC_GUN_R of it (`n80`) and inside BC_NEAR_R (`n300`), and D split into the gun
    part `Dg` and the defender's army part `Da` (D = Dg + Da unless Da was clamped at 0)."""
    u = _uid('bkp')
    fb.op('JNotEq', a=ph, b=b.const('i32', 2), offset=u)
    _throttle(fb, b, cx, 'bcpr', fac, BC_PASSROW_T, u)
    rg = _base_atb(fb, b, cx, be, BC_ATB_REGEN)
    ar = _base_atb(fb, b, cx, be, BC_ATB_ARMOR)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'bcp'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('life', hpv),
                                          ('lifemax', hpm), ('n80', n80), ('n300', n300), ('D', dd), ('Dg', dg), ('Da', da),
                                          ('resregen', rg), ('barm', ar)])
    fb.label(u)


def _emit_member(c):
    """This member's pass setup: the state log, the Siege-doctrine mark, our orders / armies, the shared move / claim
    helpers, and the dispatch to the go or the muster."""
    (b, be, cfh, ctrl, cx, dd, dg, fac, fb, helpers, kkill, kpot, ld, mm_, mn, new_ids, ph, pm, pp, st, t, zero,) = _take(c, 'b be cfh ctrl cx dd dg fac fb helpers kkill kpot ld mm_ mn new_ids ph pm pp st t zero')
    fb.label('act')
    fb.op('JTrue', cond=c.lo, offset='bki_end')  # a level-1 member: no numbers, no state / pass rows
    da, nlead, n80, n300, hpv, hpm = _emit_instrument(fb, b, cx, helpers, fac, ld, st, be, t, dd, dg, ph, zero)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.WIN_NL), fb.dyn(fac), fb.dyn(nlead))  # the anvil's confirmation (phase.py reads it next pass)
    _throttle(fb, b, cx, 'bcst', fac, 60, 'act2')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'state'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('ph', fb.dyn(ph)),
                                          ('D', dd), ('M', mm_), ('Mn', mn), ('P', pp), ('Pm', pm), ('kp', kpot), ('kk', kkill),
                                          ('Da', da), ('Larm', nlead), ('cg', bks.camp_gen(fb, b, cx, fac)),
                                          ('hp%', b.call('ent.Entity.get_lifeRatio', be))])
    fb.label('act2')
    _emit_pass_row(fb, b, cx, helpers, fac, be, ph, dd, dg, da, n80, n300, hpv, hpm)
    fb.label('bki_end')
    # base-cracking prep (user 2026-10-25: "AI wants to crack the base, it prepares proper units for this"): a member
    # committed to the assault (plan level >= 2, map `bkv`) holds the doctrine's Siege mode (rules/doctrine.py: the
    # base-crack unit mix and gear, docs/strategy/DOCTRINE.md) from then on, not only from its first raze pass (the
    # mode needs CAND_T s as candidate first: at the go it came too late to re-recruit / re-gear)
    sgv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=sgv, offset='sg_d')
    sgi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=sgi, src=sgv)
    fb.op('JSLt', a=sgi, b=b.const('i32', 2), offset='sg_d')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.SIEGE_MARK), fb.dyn(fac), fb.dyn(t))
    fb.label('sg_d')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    my, mlen = _my_armies(fb, b, fac, 'end')
    _march_sweep(fb, b, cx, helpers, my, mlen, fac, be, ph, t)  # the membership records that no longer hold, every phase
    # aimod_free rejects an army held above a chase, our own P_RALLY claim included, so the claim lapsed every
    # other pass (8 of 10 s held; review 2026-10-24): an army we claimed (map `bcmc` army -> time, within CLAIM_TTL)
    # that still holds a live P_RALLY claim stays ours
    bcmc = _global_map(fb, b, cx, bks.CLAIMED)
    ocq = fb.reg(cx.t('f64'))

    def _route_move(a_, target, direct, moved, tzone=None, tx=None, ty=None, fail=None):
        """Army a_ toward entity `target` (or toward point tx, ty in zone `tzone`): the next zone of a desert-free
        zone path when that isn't the target's zone (doAction Move to its centre, then jump to `moved`); else (or no
        path / no zone) fall to `direct`. `fail`: a label the refused Move jumps to (the caller's release); None: as before."""
        u = _uid('rm')
        ae_ = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ae_, src=a_)
        az_ = b.call('ent.Entity.get_zone', ae_)
        fb.op('JNull', reg=az_, offset=direct)
        tpx, tpy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        if tzone is None:
            te_ = fb.reg(cx.t('ent.Entity'))
            fb.op('Mov', dst=te_, src=target)
            tz_ = b.call('ent.Entity.get_zone', te_)
            fb.op('Mov', dst=tpx, src=b.field(te_, 'posx'))
            fb.op('Mov', dst=tpy, src=b.field(te_, 'posy'))
        else:
            tz_ = fb.reg(cx.t('ent.Zone'))
            fb.op('Mov', dst=tz_, src=tzone)
            fb.op('Mov', dst=tpx, src=tx)
            fb.op('Mov', dst=tpy, src=ty)
        fb.op('JNull', reg=tz_, offset=direct)
        hop = fb.reg(cx.t('ent.Zone'))
        fb.op('Call2', dst=hop, fun=helpers['route'], arg0=az_, arg1=tz_)
        fb.op('JNull', reg=hop, offset=direct)
        fb.op('JEq', a=hop, b=tz_, offset=direct)
        hc = b.call('ent.Zone.getCenter', hop)
        fb.op('JNull', reg=hc, offset=direct)
        # a hop BC_BACK_D farther from the target than the army: the worm pass (zones with worm activity avoided) flips
        # as worms move, so take the plain path (match 66: Smugglers' capture walk to Sab-rekh went 784,1190 <->
        # 808,990 every 20 s for 4 min)
        hbq, hbt = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        hbr = fb.reg(cx.t('f64'))
        _dist2(fb, b, ae_, tpx, tpy, hbt, hbr)
        fb.op('Mov', dst=hbt, src=b.call('hxd.$Math.sqrt', hbt))
        fb.op('Add', dst=hbt, a=hbt, b=b.const('f64', BC_BACK_D))
        fb.op('Sub', dst=hbq, a=tpx, b=b.field(hc, 'x'))
        fb.op('Mul', dst=hbq, a=hbq, b=hbq)
        fb.op('Sub', dst=hbr, a=tpy, b=b.field(hc, 'y'))
        fb.op('Mul', dst=hbr, a=hbr, b=hbr)
        fb.op('Add', dst=hbq, a=hbq, b=hbr)
        fb.op('Mul', dst=hbt, a=hbt, b=hbt)
        fb.op('JSLte', a=hbq, b=hbt, offset=u + 'f')
        fb.op('Call2', dst=hop, fun=helpers['route_nw'], arg0=az_, arg1=tz_)
        fb.op('JNull', reg=hop, offset=direct)
        fb.op('JEq', a=hop, b=tz_, offset=direct)
        fb.op('Mov', dst=hc, src=b.call('ent.Zone.getCenter', hop))
        fb.op('JNull', reg=hc, offset=direct)
        fb.label(u + 'f')
        # snap hop center BEFORE BC_HOP_AT (eliminates 32.6u hill-snap loop) and advance if snapped out of hop
        hop_pt_fn = _get_hop_point_fn(cx)
        if new_ids is not None:
            new_ids.add(hop_pt_fn)
        fb.op('Call2', dst=hc, fun=hop_pt_fn, arg0=a_, arg1=hop)
        fb.op('JNotNull', reg=hc, offset=u + 'm')
        fb.op('Call2', dst=hop, fun=helpers['route'], arg0=hop, arg1=tz_)  # the hop after it (review: no straight
        fb.op('JNull', reg=hop, offset=direct)  # walk over the desert from here)
        fb.op('JEq', a=hop, b=tz_, offset=direct)
        fb.op('Call2', dst=hc, fun=hop_pt_fn, arg0=a_, arg1=hop)
        fb.op('JNull', reg=hc, offset=direct)
        fb.label(u + 'm')
        fb.op('Call3', dst=fb.reg(cx.t('void')), fun=helpers['rhop'], arg0=ae_, arg1=az_, arg2=hop)  # the `rhop` row
        _move_to(fb, b, cx, a_, b.field(hc, 'x'), b.field(hc, 'y'), fac, rejected=fail)
        fb.op('Incr', dst=n)
        fb.op('JAlways', offset=moved)

    def _ours_claimed(a_, yes, no):
        _age(fb, b, cx, bcmc, a_, t, no, dst=ocq)
        fb.op('JSGt', a=ocq, b=b.const('f64', CLAIM_TTL), offset=no)
        mu = _uid('oc')
        _rallying(fb, b, cx, a_, t, yes, mu)
        fb.label(mu)
        bks.march_member(fb, b, cx, a_, yes, no, be=be, fac=fac)  # a protected marcher holds the assault's claim, not the rally's
    add = cx.fn('logic.ai.AIOrders.addOrder')
    at = [x_.value for x_ in cx.code.types[add.type.value].definition.args]
    j = fb.reg(cx.t('i32'))
    ok = fb.reg(cx.t('bool'))
    n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    # attrition (phase 0): only our own foothold / stepping-stone capture runs: no staging, no partner backing (match
    # 63: Smugglers' Qart-nun capture stopped when the campaign fell to attrition; user: keep expanding toward the base).
    # It takes the free armies within BC_ATT_R of the village, until BC_ATT_K x its H is sent
    att = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=att, value=False)
    ffcap, ffsp = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    ffneed = fb.reg(cx.t('f64'))  # the capture's launch need (BC_FF_K x its H), set with it
    fb.op('Mov', dst=ffneed, src=zero)
    fb.op('Mov', dst=ffcap, src=zero)
    fb.op('Mov', dst=ffsp, src=zero)
    fb.op('JTrue', cond=cfh, offset='mu_start')  # a Cease Fire on B's zone holds the go: the muster's part (cfhold.py)
    fb.op('JEq', a=ph, b=b.const('i32', 2), offset='go')
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset='mu_start')
    fb.op('Bool', dst=att, value=True)
    _give(c, _ours_claimed=_ours_claimed, _route_move=_route_move, add=add, at=at, att=att, bcmc=bcmc, ffcap=ffcap,
          ffneed=ffneed, ffsp=ffsp, j=j, mlen=mlen, my=my, n=n, ok=ok, orders=orders)
