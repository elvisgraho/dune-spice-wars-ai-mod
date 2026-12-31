"""Base-kill rotation: a wave army that leaves the base's gun on a life bar walks to our nearest safe structure,
owned by the rotation until it is released, and heals there.

Hook: the fight retreat wrapper (heal/retreat.py build_retreat) runs from vanilla's unitMicroManagement for every fight
of ours on every micro tick (0.5 s), the cadence that catches a gun kill of 10-13 s; the campaign pass (5 s) and the
strike tick (2 s) are too slow. `rotate_block` runs after the balance is final (terrain, supply, bkbal, bkdr, the wave
hold) and never starts a rotation while the balance is at or under RETREAT: the fight retreat (ours, vanilla's, the
wave hold) keeps its fight and the rotation does not touch its armies.

Start: an active-siege army of this faction's current go (`bcdpa` >= `bcgt`, or Phase 2 active with `bcdr` live) in this fight (within FLEE_R
of the warzone centroid), within ROT_R of the campaign base B, with life under ROT_LIFE, while our direct raze runs
(`bcdr` within BK_DR_LIVE s), gets a Move to our nearest SAFE structure (strand._nearest_home strict: aimod_unsafe level 1 (contested) and 2 skipped;
each new walk must fit ROT_HOME_MAX and the deep-desert supply budget, including redirects. No rotation if already
within ROT_HOME_R or no safe structure qualifies). Killplan 203635: the walk went to the Arslulah sietch (contested,
an Atreides MissileBattery and militia beside it, our own trickling armies counted in its `own`) as often as to our safe
Fremen sietch (both ~340 away): 11 of 15 dead armies died there, held by this rotation under the gun. An army whose every
structure is contested stays in the fight (retreat / micro logic); one already walking whose structure turns contested or
whose way is crossed by an enemy village's guns (aimod_unsafe) is released at the next re-send (`back` why nohome). The rows are keyed by army: map `rotm`
army -> out time, `rotp` army -> phase (0 walking out, 1 seen alive beyond ROT_SAFE_D, 2 released), `rotv` army -> life
at exit, and `rotl` faction -> the armies it tracks (the scan walks this list: a dead army still shows up in it).

Owner: while the phase is under 2 and ROT_CAP s have not passed, the rotation is the army's only commander: it writes the
shared emergency hold (common `_emerg_set` at the exit, `_emerg_clear` at release; one record for every emergency owner, read by
`_emerg_held`). Every micro
site of unitMicroManagement (Attack = ArmyFight / ArmySiege, Reposition, Flee; micro.py `_hold_pre`, `rot_held`) skips its
command, and `aimod_striking` (heal strike.py build_striking) reads true so the direct raze, vanilla's march, the
strike and our gather / stage / desert-step / spos moves leave it alone. Before this the micro sites only waited
OUR_HOLD_T s after a Move and the rotation stopped sending Moves at a radius: vanilla's Attack site then sent the army
back at the gun (Smuggler 2493: 4 ArmyFight and 5 ArmySiege after crossing 100, dead 1.5 s after its release timer).
The emergency escape stays: a worm flee (worm.py) sends its Move from its own rule, not through the micro sites, and
the scan sends no Move while the army waits out a worm flee (aimod_wormonly). The scan (every ROT_T s per faction, while
any fight of the faction runs) retries a stopped or redirected Move after ROT_RESEND_T s until the army is within ROT_HOME_R of the
structure, releases the army at ROT_BACK life or ROT_CAP s (phase 2), and follows it ROT_TRACK_T s. The release clears the army's
wave stamp (map `bcdpa`), so it is no wave member of this go any more: before, the raze sent it straight at the base on its
next pass, alone and (released at ROT_CAP with little life) above LIFE_CRIT only (killplan 134810: `in` 80-150 s after `back`,
singly, `direct` n 1-2 every ~25 s). Now it goes through the ring like any army: the refill gate (life, supply), the ring point,
then the wave join (BC_WAVE_JOIN s after a wave left) or the second-wave pack bar (raze.py), and the next ring commit takes it
with the others.

Release (checked 20261217-151125, 7 `back`): life only rises at a healing structure (REVERSING `updateHealingStructures`), so a
`life` release at ROT_BACK is an army that healed, wherever it stands (6 of 7, 300-470 from B); only `cap` releases away from
home (1: S_Elite 74163 stuck at d 101-107 for 150 s, life 30 -> 1, no heal to wait for) are not healed, and holding it longer would only
keep micro from fighting back, so the cap stays.

Rows `rot` (f, act, a, hp%, hp0, d, age, why, ph; hp0 = life at exit, hp% - hp0 = health regained): `out`, `safe`
(alive beyond ROT_SAFE_D), `back` (released; why life | cap), `in` (within ROT_R of B again), `end` (still alive and
outside when the ROT_TRACK_T tracking ended), `dead` (isDead; ph says where). `hold` (micro.py, a micro command
skipped for a rotating army: n per army per 10 s) names the owner of the commands that used to go out untagged.
Survival, health regained and a useful return (`in` / `end` hp at or above ROT_BACK) read from these rows whatever
radius the army crossed. Proven if the armies seen alive at `end` or `in` with hp above ROT_BACK are most of the exits."""
from rules.common import (
    BK_DR_LIVE, FLEE_R, RETREAT, ROT_BACK, ROT_CAP, ROT_HOME_R, ROT_LIFE, ROT_R, ROT_RESEND_T, ROT_SAFE_D,
    ROT_T, ROT_TRACK_T, _age, _army_loop, _dist2, _global_map, _log_ev, _map_val, _my_armies, _new_array,
    _ratio, _state, _throttle, _uid,
)
from rules.armyclaims import EMERG_ROT, _emerg_set, _emerg_clear, _emerg_held, _bk_target
from rules.deployunits import deploy_move_owned
from rules.factions.harkonnen.combat import ROT_HARK_LOW_HP, rotation_limits
from rules import bkstate as bks
from rules.commands import _move_to, _moving_to_point
from rules.strand import _nearest_home
from rules.travel import require_walk_budget

ROT_MOVED = 'rotm'  # army -> game time it left
ROT_PHASE = 'rotp'  # army -> 0 walking out, 1 seen alive beyond ROT_SAFE_D, 2 released
ROT_LIST = 'rotl'   # faction -> ArrayObj of the armies it tracks
ROT_LIFE0 = 'rotv'  # army -> its life when it left (rows `hp0`: health regained = hp - hp0)
ROT_LONGRANGE_R = 80.0   # main-base gun range: units outranging > 80 take 0 base damage and never rotate
ROT_FINISH_LIFE = 0.12   # base lifeRatio at or below which we fight to finish the base instead of rotating
ROT_OUT_HP = 0.36        # critical unit lifeRatio: still rotate during Defense Breaches or nearby defender pursuit
ROT_BREACH_DUR = 90.0    # s: Defense Breaches (MDefenseSabotage) duration (OPS_DUR)
ROT_HOME_MAX = 350.0     # max distance for a new walk to a safe structure
ROT_HERO_LIFE = 0.50     # Hero early rotation lifeRatio threshold
ROT_HERO_CRIT = 0.38     # Hero critical rotation lifeRatio threshold
ROT_CHAMP_LIFE = 0.60    # Ecaz Champion early rotation lifeRatio threshold (preserves +100 Hegemony/kill trophies)
ROT_CHAMP_CRIT = 0.48    # Ecaz Champion critical rotation lifeRatio threshold


def _rot_list(fb, b, cx, fac):
    top = _global_map(fb, b, cx, ROT_LIST)
    arr = fb.reg(cx.t('hl.types.ArrayObj'))
    have, new = _uid('rtlh'), _uid('rtln')
    cur = b.call('haxe.ds.ObjectMap.get', top, fb.dyn(fac))
    fb.op('JNull', reg=cur, offset=new)
    fb.op('Mov', dst=arr, src=b.cast(cur, 'hl.types.ArrayObj'))
    fb.op('JAlways', offset=have)
    fb.label(new)
    fb.op('Mov', dst=arr, src=_new_array(fb, b, cx))
    b.call('haxe.ds.ObjectMap.set', top, fb.dyn(fac), fb.dyn(arr))
    fb.label(have)
    return arr


def _row(fb, b, cx, helpers, act, ae, hp, d, age, ph, h0, why=''):
    _log_ev(fb, b, cx, helpers, 'rot', [('f', fb.get(1, 'kind')), ('act', act), ('a', ae), ('hp%', hp), ('hp0%', h0),
                                        ('d', d), ('age', age), ('why', why), ('ph', ph)])


def _home_move(fb, b, cx, helpers, a, ae, rejected, gone=None):
    """Pick the nearest safe refuge we can reach. Release a retry with no viable refuge via `gone`."""
    near, nd = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('f64'))
    keep = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=keep, value=False)

    def check_walk(site, distance, skip):
        # Already healing or on a live approach? No new Move or fresh departure reserve needed.
        fb.op('JSLte', a=distance, b=b.const('f64', ROT_HOME_R), offset=rejected)
        fb.op('JSGt', a=distance, b=b.const('f64', ROT_HOME_MAX), offset=skip)
        live, ready, done = _uid('rth_live'), _uid('rth_ready'), _uid('rth_done')
        if gone is not None:
            _moving_to_point(fb, b, cx, a, b.field(site, 'posx'), b.field(site, 'posy'), ROT_HOME_R, live)
        fb.op('JFalse', cond=b.call('ent.Army.hasSupply', a), offset=ready)
        require_walk_budget(fb, b, cx, helpers, a, site, skip)
        fb.label(ready)
        if gone is not None:
            # Only change the best candidate's keep flag when this candidate wins.
            fb.op('Bool', dst=keep, value=False)
            fb.op('JAlways', offset=done)
            fb.label(live)
            fb.op('Bool', dst=keep, value=True)
            fb.label(done)

    _nearest_home(fb, b, cx, helpers, 1, a, ae, near, nd, gone or rejected, _uid('rth'), strict=True, check_walk=check_walk)
    if gone is not None:
        fb.op('JTrue', cond=keep, offset=rejected)
    _move_to(fb, b, cx, a, b.field(near, 'posx'), b.field(near, 'posy'), 1, rejected=rejected)


def _life0(fb, b, cx, e, dst):
    """dst = army e's life at exit (map `rotv`), -1 when unknown."""
    d_ = _uid('rtv')
    fb.op('Mov', dst=dst, src=b.const('f64', -1))
    _map_val(fb, b, cx, _global_map(fb, b, cx, ROT_LIFE0), e, d_, dst=dst)
    fb.label(d_)


def _scan(fb, b, cx, helpers, arr, be, now, nxt):
    """Walk the faction's rotation list (newest first): rows `safe` / `back` / `in` / `dead`, the Move re-send, and the
    removal of an army that is done (`in`, dead, tracked ROT_TRACK_T s, or no state). Throttled to ROT_T s per faction:
    a throttled call jumps to `nxt`."""
    mt, mp, mo = (_global_map(fb, b, cx, n) for n in (ROT_MOVED, ROT_PHASE, 'ourmv'))
    mw = _global_map(fb, b, cx, bks.WAVE_LEFT)  # army -> wave stamp (cleared at release: the army re-enters through the ring)
    zero, neg, one_f, two_f = (b.const('f64', v) for v in (0, -1, 1, 2))
    half = _ratio(fb, b, 0.5)
    zi, one = b.const('i32', 0), b.const('i32', 1)
    r_back = _ratio(fb, b, ROT_BACK)
    _throttle(fb, b, cx, 'rotscan', 1, ROT_T, nxt)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.field(arr, 'length'))
    e = fb.reg(cx.t('ent.Army'))
    ae = fb.reg(cx.t('ent.Entity'))
    ph, age, life, d, q, h0 = (fb.reg(cx.t('f64')) for _ in range(6))
    wo = fb.reg(cx.t('bool'))
    mv = _global_map(fb, b, cx, ROT_LIFE0)
    head, drop, dead, dd1, dd2, chk, rl, rc, rs, rel, trk, rs_go, rn = (_uid(n) for n in (
        'rsh', 'rsd', 'rsx', 'rsa', 'rsb', 'rsc', 'rsl', 'rsk', 'rss', 'rsr', 'rst', 'rsg', 'rsn'))
    b.loop_head(head)
    fb.op('JSLte', a=k, b=zi, offset=nxt)
    fb.op('Sub', dst=k, a=k, b=one)
    fb.op('Mov', dst=e, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, k), 'ent.Army'))
    fb.op('JNull', reg=e, offset=head)
    fb.op('Mov', dst=ae, src=e)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', e), offset=dead)
    _map_val(fb, b, cx, mp, e, drop, dst=ph)
    _age(fb, b, cx, mt, e, now, drop, dst=age)
    fb.op('Mov', dst=life, src=b.call('ent.Entity.get_lifeRatio', e))
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', e, be))
    _life0(fb, b, cx, e, h0)
    fb.op('JSGte', a=ph, b=two_f, offset=rel)
    fb.op('JSGte', a=ph, b=half, offset=chk)
    fb.op('JSLt', a=d, b=b.const('f64', ROT_SAFE_D), offset=chk)
    fb.op('Mov', dst=ph, src=one_f)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(e), fb.dyn(ph))
    _row(fb, b, cx, helpers, 'safe', ae, life, d, age, ph, h0)
    fb.label(chk)
    fb.op('JSGte', a=life, b=r_back, offset=rl)
    fb.op('JSGte', a=age, b=b.const('f64', ROT_CAP), offset=rc)
    _age(fb, b, cx, mo, e, now, rs_go, dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', ROT_RESEND_T), offset=head)
    fb.label(rs_go)
    fb.op('Call1', dst=wo, fun=helpers['wormonly'], arg0=ae)  # a worm flee holds it: its Move stands, no resend
    fb.op('JTrue', cond=wo, offset=head)
    _home_move(fb, b, cx, helpers, e, ae, head, gone=rn)
    fb.op('JAlways', offset=head)
    fb.label(rn)  # no safe structure left (the one it walks to turned contested, or an enemy village's guns now lie on the way): released
    fb.op('Mov', dst=ph, src=two_f)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(e), fb.dyn(ph))
    b.call('haxe.ds.ObjectMap.remove', mw, fb.dyn(e))
    _emerg_clear(fb, b, cx, e, EMERG_ROT)
    _row(fb, b, cx, helpers, 'back', ae, life, d, age, ph, h0, 'nohome')
    fb.op('JAlways', offset=head)
    fb.label(rl)
    fb.op('Mov', dst=ph, src=two_f)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(e), fb.dyn(ph))
    b.call('haxe.ds.ObjectMap.remove', mw, fb.dyn(e))
    _emerg_clear(fb, b, cx, e, EMERG_ROT)
    _row(fb, b, cx, helpers, 'back', ae, life, d, age, ph, h0, 'life')
    fb.op('JAlways', offset=head)
    fb.label(rc)
    fb.op('Mov', dst=ph, src=two_f)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(e), fb.dyn(ph))
    b.call('haxe.ds.ObjectMap.remove', mw, fb.dyn(e))
    _emerg_clear(fb, b, cx, e, EMERG_ROT)
    _row(fb, b, cx, helpers, 'back', ae, life, d, age, ph, h0, 'cap')
    fb.op('JAlways', offset=head)
    fb.label(rel)  # released: followed until it is inside ROT_R again, or ROT_TRACK_T s
    fb.op('JSGt', a=d, b=b.const('f64', ROT_R), offset=trk)
    _row(fb, b, cx, helpers, 'in', ae, life, d, age, ph, h0)
    fb.op('JAlways', offset=drop)
    fb.label(trk)
    fb.op('JSLt', a=age, b=b.const('f64', ROT_TRACK_T), offset=head)
    _row(fb, b, cx, helpers, 'end', ae, life, d, age, ph, h0)  # alive when the tracking ended, never back inside
    fb.label(drop)
    b.call('hl.types.ArrayObj.remove', arr, fb.dyn(e))
    b.call('haxe.ds.ObjectMap.remove', mv, fb.dyn(e))
    b.call('haxe.ds.ObjectMap.remove', mt, fb.dyn(e))
    b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(e))
    _emerg_clear(fb, b, cx, e, EMERG_ROT)
    fb.op('JAlways', offset=head)
    fb.label(dead)
    fb.op('Mov', dst=ph, src=neg)
    fb.op('Mov', dst=age, src=neg)
    _map_val(fb, b, cx, mp, e, dd1, dst=ph)
    fb.label(dd1)
    _age(fb, b, cx, mt, e, now, dd2, dst=age)
    fb.label(dd2)
    _life0(fb, b, cx, e, h0)
    _row(fb, b, cx, helpers, 'dead', ae, zero, neg, age, ph, h0)
    fb.op('JAlways', offset=drop)


def _start(fb, b, cx, helpers, arr, be, now, gt, bal, end):
    """Start a rotation for each active-siege army of this fight (warzone reg 0) that qualifies (module doc)."""
    fb.op('JSLte', a=bal, b=_ratio(fb, b, RETREAT), offset=end)
    t = _age(fb, b, cx, _global_map(fb, b, cx, bks.RAZE_ACT), 1, now, end)
    fb.op('JSGt', a=t, b=b.const('f64', BK_DR_LIVE), offset=end)
    # Never rotate during the genuine final finishing burst (be <= ROT_FINISH_LIFE = 12% HP).
    fb.op('JSLte', a=b.call('ent.Entity.get_lifeRatio', be), b=_ratio(fb, b, ROT_FINISH_LIFE), offset=end)
    # Active Defense Breaches (MDefenseSabotage) on be: keep pressing above ROT_OUT_HP, still rotate <= ROT_OUT_HP.
    breach = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=breach, value=False)
    no_br, br_on, no_tr, no_ph2 = _uid('rtbr'), _uid('rtbo'), _uid('rttr'), _uid('rtp2')
    bra = _age(fb, b, cx, _global_map(fb, b, cx, bks.BREACH_CAST), be, now, no_br)
    fb.op('JSLt', a=bra, b=b.const('f64', ROT_BREACH_DUR), offset=br_on)
    fb.label(no_br)
    btm = b.call('ent.Object.get_traits', be)
    fb.op('JNull', reg=btm, offset=no_tr)
    hf = cx.fn('logic.TraitsManager.has')
    ha = [a_.value for a_ in cx.code.types[hf.type.value].definition.args]
    hregs = [btm, fb.string('TDefenseSabotage_MainBase')]
    for k_ in range(2, len(ha)):
        r_ = fb.reg(ha[k_])
        fb.op('Null', dst=r_)
        hregs.append(r_)
    hres = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=hres, fun=hf.findex.value, args=hregs)
    fb.op('JFalse', cond=hres, offset=no_tr)
    fb.label(br_on)
    fb.op('Bool', dst=breach, value=True)
    fb.label(no_tr)
    in_ph2 = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=in_ph2, value=False)
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(be))
    fb.op('JNull', reg=pv, offset=no_ph2)
    phi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=phi, src=pv)
    fb.op('JNotEq', a=phi, b=b.const('i32', 2), offset=no_ph2)
    fb.op('Bool', dst=in_ph2, value=True)
    fb.label(no_ph2)
    c = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=c, offset=end)
    wx, wy = b.field(c, 'x'), b.field(c, 'y')
    st = _state(fb, b, cx)
    all_armies = b.field(st, 'armies')
    marr, mlen = _my_armies(fb, b, 1, end)
    mt, mp = _global_map(fb, b, cx, ROT_MOVED), _global_map(fb, b, cx, ROT_PHASE)
    r_life = _ratio(fb, b, ROT_LIFE)
    r_crit = _ratio(fb, b, ROT_OUT_HP)
    r_hk = _ratio(fb, b, ROT_HARK_LOW_HP)
    r_hl, r_hc = _ratio(fb, b, ROT_HERO_LIFE), _ratio(fb, b, ROT_HERO_CRIT)
    r_cl, r_cc = _ratio(fb, b, ROT_CHAMP_LIFE), _ratio(fb, b, ROT_CHAMP_CRIT)
    zero = b.const('f64', 0)
    i, ej = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    dx, dy, wl, d, life, u_life, u_crit = (fb.reg(cx.t('f64')) for _ in range(7))
    fb.op('Mov', dst=u_life, src=r_life)
    fb.op('Mov', dst=u_crit, src=r_crit)
    uk = fb.reg(cx.t('String'))
    fb.op('Null', dst=uk)
    ae = fb.reg(cx.t('ent.Entity'))
    head, done, pur_h, no_pur = _uid('rtsh'), _uid('rtsd'), _uid('rtph'), _uid('rtpn')
    elig_ok, br_ok = _uid('rtel'), _uid('rtbk')
    a = _army_loop(fb, b, marr, mlen, i, head, done)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=head)
    _dist2(fb, b, a, wx, wy, dx, dy)
    fb.op('JSGt', a=dx, b=b.const('f64', FLEE_R * FLEE_R), offset=head)
    # Active siege eligibility: Phase 2 + live RAZE_ACT (covers >600s wave veterans and late reinforcements within
    # ROT_R <= BC_DR_AT of be) OR current-go wave member (WAVE_LEFT >= gt, with no 600s DR_WAVE_T expiry).
    fb.op('JTrue', cond=in_ph2, offset=elig_ok)
    bks.wave_left(fb, b, cx, a, head, dst=wl)
    fb.op('JSLt', a=wl, b=gt, offset=head)
    fb.label(elig_ok)
    # Skip units without safe regen (Unchained Cerberus, Sleepers, Cannon Fodder, temp summons) and units under
    # active Combat Drugs (regen disabled, +30% damage burst window).
    fb.op('JFalse', cond=b.call('ent.Unit.hasSafeRegen', a), offset=head)
    rotation_limits(fb, b, cx, a, uk, r_life, r_crit, r_hk, u_life, u_crit, head)
    nh_l, nh_c, nc_l, nc_c = _uid('rthl'), _uid('rthc'), _uid('rtcl'), _uid('rtcc')
    fb.op('JFalse', cond=b.call('ent.Unit.isHero', a), offset=nh_c)
    fb.op('JSGte', a=u_life, b=r_hl, offset=nh_l)
    fb.op('Mov', dst=u_life, src=r_hl)
    fb.label(nh_l)
    fb.op('JSGte', a=u_crit, b=r_hc, offset=nh_c)
    fb.op('Mov', dst=u_crit, src=r_hc)
    fb.label(nh_c)
    fb.op('JFalse', cond=b.call('ent.Unit.isEcazChampion', a), offset=nc_c)
    fb.op('JSGte', a=u_life, b=r_cl, offset=nc_l)
    fb.op('Mov', dst=u_life, src=r_cl)
    fb.label(nc_l)
    fb.op('JSGte', a=u_crit, b=r_cc, offset=nc_c)
    fb.op('Mov', dst=u_crit, src=r_cc)
    fb.label(nc_c)
    fb.op('Mov', dst=life, src=b.call('ent.Entity.get_lifeRatio', a))
    fb.op('JSGte', a=life, b=u_life, offset=head)
    fb.op('JFalse', cond=breach, offset=br_ok)
    fb.op('JSGt', a=life, b=u_crit, offset=head)
    fb.label(br_ok)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', a, be))
    fb.op('JSGt', a=d, b=b.const('f64', ROT_R), offset=head)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', mt, fb.dyn(a)), offset=head)
    # Never rotate deployables (4s stationary undeploy = death) or long-range artillery (> 80 takes 0 base damage).
    fb.op('JTrue', cond=b.call('ent.Unit.canUndeploy', a), offset=head)
    fb.op('Mov', dst=ae, src=a)
    fb.op('JSGt', a=b.call('ent.Entity.get_attackRange', ae), b=b.const('f64', ROT_LONGRANGE_R), offset=head)
    # Never rotate under active defender pursuit (visible at-war enemy army within FLEE_R = 80), unless critically
    # wounded (<= u_crit) where the base gun is about to kill the unit.
    fb.op('JSLte', a=life, b=u_crit, offset=no_pur)
    fb.op('JNull', reg=all_armies, offset=no_pur)
    ex = _army_loop(fb, b, all_armies, b.field(all_armies, 'length'), ej, pur_h, no_pur)
    fb.op('JNotNull', reg=b.field(ex, 'harvestComponent'), offset=pur_h)
    exo = b.call('ent.Entity.get_owner', ex)
    fb.op('JNull', reg=exo, offset=pur_h)
    fb.op('JEq', a=exo, b=1, offset=pur_h)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ex, 1), offset=pur_h)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ex, ae), b=b.const('f64', FLEE_R), offset=pur_h)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 1, exo), offset=pur_h)
    fb.op('JAlways', offset=head)
    fb.label(no_pur)
    # Rotation starts in the retreat hook, outside the ordinary march and micro guards.
    held = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=held, fun=helpers['wormonly'], arg0=ae)
    fb.op('JTrue', cond=held, offset=head)
    deploy_move_owned(fb, b, cx, a, now, head)
    free = _uid('rt_free')
    _emerg_held(fb, b, cx, a, held, free)
    fb.op('JAlways', offset=head)
    fb.label(free)
    _home_move(fb, b, cx, helpers, a, ae, head)
    b.call('haxe.ds.ObjectMap.set', mt, fb.dyn(a), fb.dyn(now))
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(a), fb.dyn(zero))
    _emerg_set(fb, b, cx, a, EMERG_ROT, b.const('f64', ROT_CAP))  # the rotation is its only commander until released / capped
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, ROT_LIFE0), fb.dyn(a), fb.dyn(life))
    b.call('hl.types.ArrayObj.push', arr, fb.dyn(a))
    _row(fb, b, cx, helpers, 'out', ae, life, d, zero, zero, life)
    fb.op('JAlways', offset=head)
    fb.label(done)


def rotate_block(fb, b, cx, helpers, bal, zforce):
    """In the fight retreat wrapper after the balance is final (reg 0 = warzone, reg 1 = faction)."""
    g = fb.try_()
    end, nxt = _uid('rte'), _uid('rtn')
    fb.op('JTrue', cond=zforce, offset=end)
    fb.op('JNull', reg=0, offset=end)
    fb.op('JNull', reg=1, offset=end)
    ld = _bk_target(fb, b, cx, 1, end)
    gt = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.GO_TIME), 1, end)
    be = bks.camp_base(fb, b, cx, 1, ld, end)  # the exact base this faction's campaign is bound to
    now = b.field(_state(fb, b, cx), 'time')
    arr = _rot_list(fb, b, cx, 1)
    _scan(fb, b, cx, helpers, arr, be, now, nxt)
    fb.label(nxt)
    _start(fb, b, cx, helpers, arr, be, now, gt, bal, end)
    fb.label(end)
    fb.end_try(g)
