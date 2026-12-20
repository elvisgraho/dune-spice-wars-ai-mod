"""Base-kill campaign section: the shared phase machine per base (attrition / muster / go / regroup)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.opsbrain.designate import post_land
from rules.bkcamp.go import BC_KS_DA_K, _emit_da
from rules.bkcamp.gobasis import GO_APPR_B, GO_PW_B, _emit_gobasis, _emit_gomc_row
from rules.bkill import LATE_HEG, LATE_KEEP

BC_GO_NEAR = BC_KS_DA_K  # muster -> go also needs this x Da of M already in the staging circle (a ring's worth)
BC_KILL = 1.5       # muster -> go: the mustered power >= this x the defense
BC_POT = BC_KILL * 1.1  # attrition -> muster: the coalition's whole army >= this x the base's defense (it can reach
                     # go; match 2026-10-24 13:3x: muster at P 1.44 D could never reach M 1.5 D and held its armies)
                     # (muster -> attrition has no bar of its own: the reach under BC_KILL x Da, after BC_COMMIT. An exit bar under the go
                     # bar (it was 1.3) left a reach between the two where the muster could neither go nor leave, and the base's Da
                     # moves +-20% inside one muster: killplan 050843, Da 567k-880k)
BC_MUSTER_MAX = 300  # s: a muster still short of go after this: go at M >= BC_EVEN x D (solo: BC_EVEN_SOLO x Da), else exit test
BC_EVEN = 1.0
BC_EVEN_SOLO = 1.10  # solo BC_MUSTER_MAX fallback bar on Da (keeps timeout solo stronger than Da without 600k guns)
BC_SOLO_RATIO = 1.05 # pp <= po x this: no meaningful coalition partner force posted (solo campaign)
BC_POT_SOLO = 1.35   # solo attrition -> muster bar on Da (coalition keeps BC_POT = 1.65)
BC_KILL_SOLO = 1.25  # solo muster -> go bar on Da (coalition keeps BC_KILL = 1.5)
BC_POT_SOLO_URG = 0.85  # solo urgent / late attrition -> muster bar on Da
BC_KILL_SOLO_URG = 0.8  # solo urgent / late muster -> go bar on Da
BC_SOLO_MIN_P = 580000.0     # solo 0->1 minimum reachable power Pm (at 100% HP, x sqrt(hp))
BC_SOLO_MIN_KILL = 540000.0  # solo 1->2 / p1b / p_rearm / gobasis minimum power (at 100% HP, x sqrt(hp))
BC_SOLO_URG_ETA = 20.0       # days: bypass solo floor when urg OR leader REAL_ETA <= 20d
BC_URG_ETA = 10     # days: the leader this close to winning (map `bke`) -> urgent: the bars below replace BC_POT / BC_KILL
BC_POT_URG = 1.2    # (match 2026-10-24 18:00: P 1.5M vs D 1.2M all match, ETA 1 day, the coalition never
BC_KILL_URG = 1.25  # mustered; better a thin go than a leader's win)
BC_LATE_H = LATE_HEG * LATE_KEEP  # hegemony: a leader this far into the race to 30k (the window the game ends in; rules/bkill.py `late`) takes the urgent bars at any
                     # ETA. Killplan 20261217-201717: leader marked g1270 at 21.6k, ETA 146 d, the bars 1.65 / 1.5 held phase 0 to g2930 (Pm 0.14-1.5 Da,
                     # P 2.5-3.5 Da, the far members' 0.6-1.2M `gfar` all game) with ONE strike in the match (Fremen 514k, base 99 -> 85); the bars ask a
                     # force that wins in one go, but no faction kills the base on the first try and the damage stays (user: strikes early and repeat)
BC_HOLD = 20         # s a phase change's condition must hold
BC_GOHOLD = BC_T * 0.8  # s `kgohold` (2 -> 1) must hold: one confirmation pass (< BC_T for tick jitter), so a failed Mc basis
                        # returns to muster inside go.py's 2*BC_T+1 pre-departure sync window (11 s) before any member marches solo
BC_COMMIT = 600      # s: no return to attrition sooner than this after leaving it
BC_REGROUP = 120     # s of regroup before mustering again
BC_GO_MAX = 300      # s: a try lasts at most this, then regroup (300: a Raze dead in Waiting gets its drop and a retry) (match 2026-10-24 15:00: one failed try, then go held
                     # to the end with nobody launching again)
BC_GO_CAP = 600      # s: a go held by its live Raze ends after this anyway ...
BC_GO_CAP_DMG = 1200 # ... this long once the base is below BC_DMG_HP of its life (keep pressing)
BC_DMG_HP = 0.97
BC_STALE = 30       # s: a campaign no member ran this long is paused: its clocks stand still, a go re-arms at its force test
BC_KS_KIT_WAIT = 600  # kit strike: a go waits for Defense Breaches held by a member this long into the muster
BC_KS_NOPREP = 120   # s: with no member holding / starting Defense Breaches and none at Landsraad 2 (nobody can buy it), a go waits only this long
                     # (151125: ~540 s wait for a kit the designated member, at Landsraad 0 with every agent placed, could not start; a guess)
BC_REL_K = 1.2       # kit wait release: the muster holds this x the go bar (BC_KILL x Da) across the coalition, split by each member's Pm share; its other armies are free for its own asks
BC_REL_BACK = 150    # ... and only while the wait has this many s left (the march back from a far Annex / raid: ~130 s) ...
BC_REL_ETA = 270     # ... and the soonest Landsraad 2 member's kit ETA (`kit_eta`: s until it pays Defense Breaches) is over this (was: best Intel under 400 = 100 Intel at ~0.37/s). Guesses, one run (killplan 590cda3d)
BC_KS_LEAD = 150     # s from the go to its first damage: the approach walk (`approach` walk 84-86 in killplan 043714) and the ring's decide time. The kit wait counts it behind the kit's ETA against the kill's own clock (victory.py KILL_FIT). A guess
BC_PRESS_RATE_T = 30  # s of muster before its gain rate (M / elapsed) is read for the `press` release below; a guess (a shorter muster is one army's walk, not a rate)
BC_KS_FRESH = 3 * BC_T  # s: a member's kit post counts this long (its pass runs every BC_T)
BC_KS_LOST_MIN = 3   # kit strike: the trade is read once this many wave armies are gone from the campaign area ...
BC_KS_TRADE = MARCH_TRADE_BASE  # (thresholds.py: 0.6; also the march stack's base credit) ... and is bad when more than this many are gone per 1% of the base's life taken since the strike
BC_KS_BAD_T = 60     # s the trade reads bad before the go ends
BC_KS_STALL = 60     # s: a strike whose base life has not dropped by BC_KS_DROP for this long is spent (the go re-arms in place)
BC_KS_DROP = 0.001   # a life ratio drop that counts as damage (40 of 40000 hp)
BC_ANV_NL = 2        # anvil (Plan B): the strike window is open (Da under half its median for BC_WIN_T s: member.py) AND the leader keeps at
                     # most this many armies within its home radius. The window alone is not enough: killplan 132825 g1075 read Da 343k
                     # against a median 815k while `Larm` stayed 9 (a D reading dip, not an army away). A guess, no archive had a real absence


def _kit_held(fb, b, cx, fac, mid, yes):
    """Jump to `yes` when faction `fac` holds mission `mid` complete and unused, or has it started (in preparation: it will be
    held within ~2 game days, killplan 134810 `ophold` started -> held in 62 s; the BC_KS_KIT_WAIT wait counts it). Both arrays
    are the manager's one shared static scratch array (getMissions): each is scanned at once, before the next call."""
    no = _uid('kh')
    mm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=mm, offset=no)
    for fn, used in (('getCompleteMissions', True), ('getStartedMissions', False)):
        nx = _uid('kh')
        gf = cx.fn('logic.faction.MissionManager.' + fn)
        nul = fb.reg(cx.code.types[gf.type.value].definition.args[1].value)
        fb.op('Null', dst=nul)
        arr = b.call('logic.faction.MissionManager.' + fn, mm, nul)
        fb.op('JNull', reg=arr, offset=nx)
        i = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=i, src=b.const('i32', 0))
        b.loop_head(nx + 'l')
        fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=nx)
        m = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'logic.faction.Mission')
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=m, offset=nx + 'l')
        mi = b.field(m, 'id')
        fb.op('JNull', reg=mi, offset=nx + 'l')
        fb.op('JNotEq', a=b.call('String.__compare', mi, fb.dyn(fb.string(mid))), b=b.const('i32', 0), offset=nx + 'l')
        if used:
            fb.op('JTrue', cond=b.field(m, 'hasBeenUsed'), offset=nx + 'l')
        fb.op('JAlways', offset=yes)
        fb.label(nx)
    fb.label(no)


def _emit_kit_posts(fb, b, cx, fac, ld, be, st, t):
    """Kit strike: this member posts each pass whether it holds Defense Breaches / Defense Sabotage (maps `bckb` /
    `bckg` faction -> pass time, removed when not held); returns bool registers (kit, sab): some member's post (bound to
    base `be`: bkstate.same_base) is fresh (BC_KS_FRESH); and keta (f64): the least kit ETA (`bcin`, designate.kit_eta: seconds until the
    member pays Defense Breaches) among the members bound to `be` and at war with `ld` whose Landsraad 2 post (`bcl2`) is fresh, bks.KIT_ETA_NONE with none."""
    post_land(fb, b, cx, fac, t)
    for mid, name in (('MDefenseSabotage', bks.KIT_BREACH), ('MGearSabotage', bks.KIT_SAB)):
        mp = _global_map(fb, b, cx, name)
        yes, done = _uid('ksy'), _uid('ksd')
        _kit_held(fb, b, cx, fac, mid, yes)
        b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
        fb.op('JAlways', offset=done)
        fb.label(yes)
        b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(fac), fb.dyn(t))
        fb.label(done)
    kit, sab = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=kit, value=False)
    fb.op('Bool', dst=sab, value=False)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset='ks_kd')
    k, q = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('ks_kl')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset='ks_kd')
    fx = b.call('hl.types.ArrayObj.getDyn', fs, k)
    fb.op('Incr', dst=k)
    for name, reg in ((bks.KIT_BREACH, kit), (bks.KIT_SAB, sab)):
        nx = _uid('ksn')
        bks.same_base(fb, b, cx, fx, be, nx)  # a kit held for another base's campaign is not this go's
        pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name), fx)
        fb.op('JNull', reg=pv, offset=nx)
        fb.op('SafeCast', dst=q, src=pv)
        fb.op('Sub', dst=q, a=t, b=q)
        fb.op('JSGt', a=q, b=b.const('f64', BC_KS_FRESH), offset=nx)
        fb.op('Bool', dst=reg, value=True)
        fb.label(nx)
    fb.op('JAlways', offset='ks_kl')
    fb.label('ks_kd')
    keta = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=keta, src=b.const('f64', bks.KIT_ETA_NONE))
    fs2 = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs2, offset='ks_ld')
    k2 = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k2, src=b.const('i32', 0))
    b.loop_head('ks_ll')
    fb.op('JSGte', a=k2, b=b.field(fs2, 'length'), offset='ks_ld')
    fx2 = b.call('hl.types.ArrayObj.getDyn', fs2, k2)
    fb.op('Incr', dst=k2)
    bks.same_base(fb, b, cx, fx2, be, 'ks_ll')  # only members of this base's campaign (matching KIT_BREACH / KIT_SAB above)
    ft2 = b.cast(fx2, 'ent.Faction')
    fb.op('JNull', reg=ft2, offset='ks_ll')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, ft2, ld), offset='ks_ll')
    pv2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.LAND_L2), fx2)
    fb.op('JNull', reg=pv2, offset='ks_ll')
    fb.op('SafeCast', dst=q, src=pv2)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', BC_KS_FRESH), offset='ks_ll')
    ev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KIT_ETA), fx2)
    fb.op('JNull', reg=ev, offset='ks_ll')
    fb.op('SafeCast', dst=q, src=ev)
    fb.op('JSGte', a=q, b=keta, offset='ks_ll')
    fb.op('Mov', dst=keta, src=q)
    fb.op('JAlways', offset='ks_ll')
    fb.label('ks_ld')
    return kit, sab, keta


def _emit_trade(fb, b, cx, helpers, fac, be, st, t, nph, kit, urg):
    """Kit strike: the go ends on the measured trade instead of M / D (jumps `p_none` while the go goes on; ends in
    regroup through `p_set` once the trade has read bad BC_KS_BAD_T s). Wave armies gone = the most the coalition
    had in the campaign area this go (`bcspk`) minus those there now (members' `bcsw`, fresh); base life taken =
    B's life ratio at the strike commit (`bcsh0`) minus now. Bad: BC_KS_LOST_MIN gone and more than BC_KS_TRADE per 1%.
    Nothing before the strike commit. Log `bcamp` act kitend; the go then re-arms in place (kit held or urgent) or regroups."""
    fb.label('ks_tr')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be)), offset='p_none')
    h0v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KS_HP0), fb.dyn(be))
    fb.op('JNull', reg=h0v, offset='p_none')
    h0, now, q, pk, lost = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('SafeCast', dst=h0, src=h0v)
    fb.op('Mov', dst=now, src=b.const('f64', 0))
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset='ks_td')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('ks_tl')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset='ks_td')
    fx = b.call('hl.types.ArrayObj.getDyn', fs, k)
    fb.op('Incr', dst=k)
    bks.same_base(fb, b, cx, fx, be, 'ks_tl')  # wave armies of this base's campaign only
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KS_WAVE_T), fx)
    fb.op('JNull', reg=tv, offset='ks_tl')
    fb.op('SafeCast', dst=q, src=tv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', 2 * BC_T + 1), offset='ks_tl')
    wv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KS_WAVE), fx)
    fb.op('JNull', reg=wv, offset='ks_tl')
    fb.op('SafeCast', dst=q, src=wv)
    fb.op('Add', dst=now, a=now, b=q)
    fb.op('JAlways', offset='ks_tl')
    fb.label('ks_td')
    bkp = _global_map(fb, b, cx, bks.KS_PEAK)
    pv = b.call('haxe.ds.ObjectMap.get', bkp, fb.dyn(be))
    fb.op('Mov', dst=pk, src=now)
    fb.op('JNull', reg=pv, offset='ks_ps')
    fb.op('SafeCast', dst=pk, src=pv)
    fb.op('JSGte', a=pk, b=now, offset='ks_pk')
    fb.op('Mov', dst=pk, src=now)
    fb.label('ks_ps')
    b.call('haxe.ds.ObjectMap.set', bkp, fb.dyn(be), fb.dyn(pk))
    fb.label('ks_pk')
    fb.op('Sub', dst=lost, a=pk, b=now)
    fb.op('JSLt', a=lost, b=b.const('f64', BC_KS_LOST_MIN), offset='ks_good')
    dhp = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dhp, a=h0, b=b.call('ent.Entity.get_lifeRatio', be))
    fb.op('JSGte', a=dhp, b=b.const('f64', 0), offset='ks_dp')
    fb.op('Mov', dst=dhp, src=b.const('f64', 0))
    fb.label('ks_dp')
    fb.op('Mul', dst=q, a=dhp, b=b.const('f64', int(round(BC_KS_TRADE * 100))))
    fb.op('JSLte', a=lost, b=q, offset='ks_good')
    bdm = _global_map(fb, b, cx, bks.KS_BAD)
    bv = b.call('haxe.ds.ObjectMap.get', bdm, fb.dyn(be))
    fb.op('JNotNull', reg=bv, offset='ks_bt')
    b.call('haxe.ds.ObjectMap.set', bdm, fb.dyn(be), fb.dyn(t))
    fb.op('JAlways', offset='p_none')
    fb.label('ks_bt')
    fb.op('SafeCast', dst=q, src=bv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', BC_KS_BAD_T), offset='p_none')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kitend'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('lost', lost),
                                          ('peak', pk), ('dhp%', dhp)])
    # the wave is lost: the go re-arms in place (phase 2 -> 2: a new go time, the strike markers and the ring dropped through
    # p_set, the survivors and reinforcements regather at the ring) while a kit is held or the finish is urgent; else the
    # kit is spent and the muster waits for the next one (regroup). A ring under the floor ends the go through `kabort`,
    # the plan, the war and the regen window are the entry checks: nothing here guesses them
    fb.op('Mov', dst=nph, src=b.const('i32', 3))
    fb.op('JTrue', cond=kit, offset='ks_rearm')
    fb.op('JFalse', cond=urg, offset='p_set')
    fb.label('ks_rearm')
    fb.op('Mov', dst=nph, src=b.const('i32', 2))
    fb.op('JAlways', offset='p_rearm')
    fb.label('ks_good')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.KS_BAD), fb.dyn(be))
    fb.op('JAlways', offset='p_none')


def _emit_spent(fb, b, cx, helpers, fac, be, t, nph):
    """A spent strike re-arms the go in place. Falls through while the strike goes on (no strike committed, or B's life dropped
    by BC_KS_DROP within BC_KS_STALL s); once it has stood that long without damage it sets `nph` 2 and jumps `p_set` (phase 2 -> 2:
    a new go time, so every wave stamp is old and the survivors, the healed and the late members regather at the ring; the strike
    markers, the ring and the damage clock are dropped). Maps `bcsdh` / `bcsdt` (B -> its life ratio / the time of the last
    damage reading) start at the first pass after the commit. Damage is permanent (REVERSING "Base death": no regen outside the
    Landsraad window), so a spent strike must neither hold the go nor send the muster back to the start: killplan 125641 struck
    once (g3420, base 100 -> 66), then single armies walking in held the go 900 g with M at 1.0-1.27M and no second ring.
    Log `bcamp` act kspent (age = s since the last damage)."""
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be)), offset='ss_ok')
    sh, st_, sq, hnow = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=hnow, src=b.call('ent.Entity.get_lifeRatio', be))
    bdh, bdt = _global_map(fb, b, cx, bks.KS_DMG_HP), _global_map(fb, b, cx, bks.KS_DMG_T)
    sv = b.call('haxe.ds.ObjectMap.get', bdh, fb.dyn(be))
    fb.op('JNull', reg=sv, offset='ss_new')
    fb.op('SafeCast', dst=sh, src=sv)
    fb.op('Sub', dst=sq, a=sh, b=hnow)
    fb.op('JSGt', a=sq, b=_ratio(fb, b, BC_KS_DROP), offset='ss_new')  # damaged since the last reading: the clock restarts
    stv = b.call('haxe.ds.ObjectMap.get', bdt, fb.dyn(be))
    fb.op('JNull', reg=stv, offset='ss_new')
    fb.op('SafeCast', dst=st_, src=stv)
    fb.op('Sub', dst=sq, a=t, b=st_)
    fb.op('JSLt', a=sq, b=b.const('f64', BC_KS_STALL), offset='ss_ok')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kspent'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('age', sq), ('hp%', hnow)])
    fb.op('Mov', dst=nph, src=b.const('i32', 2))
    fb.op('JAlways', offset='p_rearm')  # the go's own force test decides: go again, or muster
    fb.label('ss_new')
    b.call('haxe.ds.ObjectMap.set', bdh, fb.dyn(be), fb.dyn(hnow))
    b.call('haxe.ds.ObjectMap.set', bdt, fb.dyn(be), fb.dyn(t))
    fb.label('ss_ok')


def _emit_fightbad(fb, b, cx, helpers, fac, be, st, t, nph):
    """The go ends in regroup while a march fight of this base's campaign reads a bad trade (heal/retreat.py `_march_trade`: the
    stack lost MARCH_TRADE_LOSS of its power, more than the enemy and the base's damage pay back; map `mbbad` faction -> the last pass
    that read bad). Any member of the base's campaign, a stamp from this go (>= its go time) not older than MARCH_BAD_T s. Works before
    and after the strike commit (the kit trade `kitend` counts only wave armies after the commit, and the strike's damage clock waits
    out BC_KS_STALL): killplan 082449 left Fremen's stack in its fight 50 s while 15 armies became 5. Falls through otherwise. Log `bcamp`
    act `kfbad` (the stamp's age)."""
    gv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO), fb.dyn(be))
    fb.op('JNull', reg=gv, offset='fb_ok')
    gt, q, tq = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('SafeCast', dst=gt, src=gv)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset='fb_ok')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('fb_l')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset='fb_ok')
    fx = b.call('hl.types.ArrayObj.getDyn', fs, k)
    fb.op('Incr', dst=k)
    bks.same_base(fb, b, cx, fx, be, 'fb_l')
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'mbbad'), fx)
    fb.op('JNull', reg=tv, offset='fb_l')
    fb.op('SafeCast', dst=tq, src=tv)
    fb.op('JSLt', a=tq, b=gt, offset='fb_l')
    fb.op('Sub', dst=q, a=t, b=tq)
    fb.op('JSGt', a=q, b=b.const('f64', MARCH_BAD_T), offset='fb_l')
    # a bad trade ends the go only when no other member's stack is left to carry it: a member that has sent its armies in this go (`bcapt`
    # >= the go time) and has no stamp of this go is still marching, and the ring it joins is judged by the commit's own floor (`kneed`,
    # `kabort`), not by a fight the others were not in (killplan 20261218-100309 go 2: Fremen's marchers bled before the ring and the
    # whole go regrouped at g2250 with the other stacks still walking). The stamped member's own part sits out the go (go.py `gobad`)
    gk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=gk, src=b.const('i32', 0))
    gapm = _global_map(fb, b, cx, bks.GO_APPR)
    b.loop_head('fb_g')
    fb.op('JSGte', a=gk, b=b.field(fs, 'length'), offset='fb_rg')
    gx = b.call('hl.types.ArrayObj.getDyn', fs, gk)
    fb.op('Incr', dst=gk)
    bks.same_base(fb, b, cx, gx, be, 'fb_g')
    gxb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, GO_APPR_B), gx)
    fb.op('JNull', reg=gxb, offset='fb_gb')
    fb.op('JNotEq', a=gxb, b=fb.dyn(be), offset='fb_g')
    fb.label('fb_gb')
    gav = b.call('haxe.ds.ObjectMap.get', gapm, gx)
    fb.op('JNull', reg=gav, offset='fb_g')
    fb.op('SafeCast', dst=tq, src=gav)
    fb.op('JSLt', a=tq, b=gt, offset='fb_g')  # has not sent an army in this go
    gbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'mbbad'), gx)
    fb.op('JNull', reg=gbv, offset='fb_kp')
    fb.op('SafeCast', dst=tq, src=gbv)
    fb.op('JSLt', a=tq, b=gt, offset='fb_kp')  # no stamp of this go: a stack that still marches
    fb.op('JAlways', offset='fb_g')
    fb.label('fb_kp')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kfbad'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('age', q), ('keep', b.const('i32', 1))])
    fb.op('JAlways', offset='fb_ok')
    fb.label('fb_rg')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kfbad'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('age', q), ('keep', b.const('i32', 0))])
    fb.op('Mov', dst=nph, src=b.const('i32', 3))
    fb.op('JAlways', offset='p_set')
    fb.label('fb_ok')


def _emit_phase(c):
    """The shared phase machine per base B (attrition / muster / go / regroup) and its change log."""
    (b, be, cx, dd, fac, fb, helpers, ld, mc, mm_, mn, pm, pmo, po, pp, q, st, t, zero,) = _take(c, 'b be cx dd fac fb helpers ld mc mm_ mn pm pmo po pp q st t zero')
    # kit wait release (`kit_gate`): relo = this pass lets the muster free the armies beyond relq (this member's share of the go bar)
    relo, relq = fb.reg(cx.t('bool')), fb.reg(cx.t('f64'))
    gmc = fb.reg(cx.t('i32'))  # 1 when this pass's muster -> go change rests on Mc (map `bcgmc`, gobasis.py); the anvil, the fallback and a re-arm leave 0
    fb.op('Mov', dst=gmc, src=b.const('i32', 0))
    fb.op('Bool', dst=relo, value=False)
    fb.op('Mov', dst=relq, src=zero)
    dg = c.dg
    # the phase (shared per base)
    bcp, bcpt, bcgo = (_global_map(fb, b, cx, n) for n in (bks.PHASE, bks.PHASE_T, bks.GO))
    kit, ksab, keta = _emit_kit_posts(fb, b, cx, fac, ld, be, st, t)
    # the change's hold timer is per member (map `bccs` faction -> base -> since): one member's view held BC_HOLD s
    # moves the shared phase (a shared timer was reset by members seeing other numbers: Smugglers / Harkonnen read
    # P = 2 D for 3 min while Fremen's pass reset it every 10 s, match 2026-10-24 14:20)
    bccs = _fac_map(fb, b, cx, bks.COND_SINCE, fac)
    ph, nph = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ph, src=b.const('i32', 0))
    pv = b.call('haxe.ds.ObjectMap.get', bcp, fb.dyn(be))
    fb.op('JNull', reg=pv, offset='ph_n')
    fb.op('SafeCast', dst=ph, src=pv)
    fb.label('ph_n')
    since = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=since, src=t)
    sv = b.call('haxe.ds.ObjectMap.get', bcpt, fb.dyn(be))
    fb.op('JNull', reg=sv, offset='pt_n')
    fb.op('SafeCast', dst=since, src=sv)
    fb.label('pt_n')
    # a campaign nobody ran for BC_STALE s (the plan stopped: level drop, truce) is paused, not over (map `bcseen` base -> last
    # pass). What a pause breaks is the clocks: a muster / regroup timer counted the gap (fired its timeouts at once on resume;
    # review 2026-10-24), and a go's armies were released with its claims. So the clocks stand still (phase 1 / 3: `since` moves
    # on by the gap) and a go is a try that ended: it re-arms in place at the go's own force test (`p_rearm`: go again with a new
    # go time, else muster). The old reset to attrition threw away a muster that had reached the go bar: killplan 040226 g3400,
    # Fremen 2 -> 0 `stale age 45` with M 1.44M against D 1.06M, the plan's decision flipped to level 1 for 45 s (g3355-3400)
    # and back, all three members' passes stopped for it
    gone = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=gone, value=False)
    bcseen = _global_map(fb, b, cx, bks.SEEN)
    snq = _age(fb, b, cx, bcseen, be, t, 'seen_ok')
    fb.op('JSLte', a=snq, b=b.const('f64', BC_STALE), offset='seen_ok')
    # one row (`why paused`, `age` s since the last pass); the first member to see the gap logs, the others read the phase /
    # clocks it kept. Attrition has no clock: nothing to pause, no row
    fb.op('JEq', a=ph, b=b.const('i32', 0), offset='seen_ok')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'phase'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('from', fb.dyn(ph)),
                                          ('to', fb.dyn(ph)), ('why', 'paused'), ('age', snq)])
    fb.op('JNotEq', a=ph, b=b.const('i32', 2), offset='st_fz')
    fb.op('Bool', dst=gone, value=True)
    fb.op('JAlways', offset='seen_ok')
    fb.label('st_fz')
    fb.op('Add', dst=since, a=since, b=snq)
    b.call('haxe.ds.ObjectMap.set', bcpt, fb.dyn(be), fb.dyn(since))
    fb.label('seen_ok')
    b.call('haxe.ds.ObjectMap.set', bcseen, fb.dyn(be), fb.dyn(t))
    el = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=el, a=t, b=since)
    fb.op('Mov', dst=nph, src=ph)
    thr = fb.reg(cx.t('f64'))
    # the bars: urgent (the leader's ETA <= BC_URG_ETA) or normal
    kpot, kkill, kout = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    urg = fb.reg(cx.t('bool'))
    fb.label('bar_init')
    fb.op('Bool', dst=urg, value=False)
    fb.op('Mov', dst=kpot, src=_ratio(fb, b, BC_POT))
    fb.op('Mov', dst=kkill, src=_ratio(fb, b, BC_KILL))
    uev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_ETA), fb.dyn(ld))
    fb.op('JNull', reg=uev, offset='urg_d')
    uq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=uq, src=uev)
    fb.op('JSGt', a=uq, b=b.const('f64', BC_URG_ETA), offset='urg_d')
    fb.op('Bool', dst=urg, value=True)
    fb.op('Mov', dst=kpot, src=_ratio(fb, b, BC_POT_URG))
    fb.op('Mov', dst=kkill, src=_ratio(fb, b, BC_KILL_URG))
    fb.label('urg_d')
    # a leader in the late hegemony race (>= BC_LATE_H) takes the same bars whatever its ETA says, but stays `urg` false: the kit wait and the
    # trade re-arm keep their own rule (the urgency of the last BC_URG_ETA days). Logged `late` / `kp` / `kk` on the phase rows, `kp` / `kk` (the bars in force) on the state row
    late, lh_d = fb.reg(cx.t('bool')), _uid('lh')
    fb.op('Bool', dst=late, value=False)
    fb.op('JSLt', a=b.call('ent.Faction.getResource', ld, b.const('i32', 7)), b=b.const('f64', BC_LATE_H), offset=lh_d)
    fb.op('Bool', dst=late, value=True)
    fb.op('Mov', dst=kpot, src=_ratio(fb, b, BC_POT_URG))
    fb.op('Mov', dst=kkill, src=_ratio(fb, b, BC_KILL_URG))
    fb.label(lh_d)
    # solo detection: zero meaningful coalition partner force posted (pp <= po * BC_SOLO_RATIO).
    # Coalition campaigns (pp > po * BC_SOLO_RATIO) keep the exact coalition bars above untouched.
    # Posted to map `bcsol` (fac -> bool) so kit_gate, p1b and muster._ff_power read it safely (absent = False).
    solo, sol_b = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=solo, value=False)
    fb.op('Mul', dst=thr, a=po, b=_ratio(fb, b, BC_SOLO_RATIO))
    fb.op('JSGt', a=pp, b=thr, offset='solo_d')
    fb.op('Bool', dst=solo, value=True)
    fb.op('Mov', dst=kpot, src=_ratio(fb, b, BC_POT_SOLO))
    fb.op('Mov', dst=kkill, src=_ratio(fb, b, BC_KILL_SOLO))
    fb.op('JTrue', cond=urg, offset='solo_u')
    fb.op('JFalse', cond=late, offset='solo_d')
    fb.label('solo_u')
    fb.op('Mov', dst=kpot, src=_ratio(fb, b, BC_POT_SOLO_URG))
    fb.op('Mov', dst=kkill, src=_ratio(fb, b, BC_KILL_SOLO_URG))
    fb.label('solo_d')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'bcsol'), fb.dyn(fac), fb.dyn(solo))
    # a struck base needs fewer armies to die: damage ~ N^2 (REVERSING "Base-kill arithmetic"), so the armies a kill needs scale
    # with sqrt(life ratio), the law the strike's ring bar already follows (go.py `kmk`, 1ecb7bb), and the damage is permanent (no
    # regen outside the Landsraad window). The entry, go and exit bars scale with it too, all three by the same factor (no band
    # where a muster can neither go nor leave, killplan 050843). Killplan 203635: base 48 % after two strikes, the bars stayed
    # 1.25 Da on a force that had just lost 15 armies at the wave; Pm 640-880k against 745k kept the muster from the go for 200 s
    # while the armies healed and refilled
    bsc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bsc, src=b.call('hxd.$Math.sqrt', b.call('ent.Entity.get_lifeRatio', be)))
    fb.op('Mul', dst=kpot, a=kpot, b=bsc)
    fb.op('Mul', dst=kkill, a=kkill, b=bsc)
    # the exit bar: the go bar, or the entry bar when that is lower (urgent: a muster entered below the go bar must not leave
    # at once)
    fb.op('Mov', dst=kout, src=kkill)
    fb.op('JSLte', a=kkill, b=kpot, offset='ko_d')
    fb.op('Mov', dst=kout, src=kpot)
    fb.label('ko_d')
    # the defender power the P / M bars compare with: Da = D - Dg as the ring bar reads it
    dda = _emit_da(fb, b, cx, dd, dg, _uid('pda'))
    # unified phase bars: coalition (solo == False) keeps dda * kpot / kkill / kout 100% untouched;
    # non-urgent solo applies the minimum assault floor (x sqrt(hp)) across every gate so solo 0.9*Da cannot launch suicidal waves
    pot_bar, kill_bar, out_bar = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mul', dst=pot_bar, a=dda, b=kpot)
    fb.op('Mul', dst=kill_bar, a=dda, b=kkill)
    fb.op('Mul', dst=out_bar, a=dda, b=kout)
    solo_flr = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=solo_flr, value=False)
    fb.op('JFalse', cond=solo, offset='sf_d')
    fb.op('JTrue', cond=urg, offset='sf_d')
    sfev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(ld))
    fb.op('JNull', reg=sfev, offset='sf_on')
    fb.op('SafeCast', dst=thr, src=sfev)
    fb.op('JSLte', a=thr, b=zero, offset='sf_on')
    fb.op('JSLte', a=thr, b=b.const('f64', BC_SOLO_URG_ETA), offset='sf_d')
    fb.label('sf_on')
    fb.op('Bool', dst=solo_flr, value=True)
    fb.op('Mul', dst=thr, a=b.const('f64', BC_SOLO_MIN_P), b=bsc)
    fb.op('JSGte', a=pot_bar, b=thr, offset='sf_k')
    fb.op('Mov', dst=pot_bar, src=thr)
    fb.label('sf_k')
    fb.op('Mul', dst=thr, a=b.const('f64', BC_SOLO_MIN_KILL), b=bsc)
    fb.op('JSGte', a=kill_bar, b=thr, offset='sf_o')
    fb.op('Mov', dst=kill_bar, src=thr)
    fb.label('sf_o')
    fb.op('Mov', dst=out_bar, src=kill_bar)
    fb.op('JSLte', a=kill_bar, b=pot_bar, offset='sf_d')
    fb.op('Mov', dst=out_bar, src=pot_bar)
    fb.label('sf_d')
    # spare armies (thresholds BC_SPARE_K, strat `_launch_ready`): while no strike is committed the campaign claims only this
    # member's share of BC_SPARE_K x the go bar (Da x BC_KILL, split by reachable power: pmo / pm, like the kit wait release); the
    # armies beyond it (spo / spq, read by muster.py and go.py) are left unclaimed for a leader village. Never in attrition (phase
    # 0: every army is the press's already), never in the go (phase 2: the go claims and gathers every army, strike mass counts)
    # nor with a strike out (the base outranks the village)
    spo, spq = fb.reg(cx.t('bool')), fb.reg(cx.t('f64'))
    fb.op('Bool', dst=spo, value=False)
    fb.op('Mov', dst=spq, src=zero)
    fb.op('JSLt', a=ph, b=b.const('i32', 1), offset='sp_d')
    fb.op('JEq', a=ph, b=b.const('i32', 2), offset='sp_d')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be)), offset='sp_d')
    fb.op('JSLte', a=pm, b=zero, offset='sp_d')
    fb.op('JSLte', a=pmo, b=zero, offset='sp_d')
    fb.op('JSLte', a=dd, b=zero, offset='sp_d')
    fb.op('Mul', dst=spq, a=dda, b=_ratio(fb, b, BC_KILL * BC_SPARE_K))
    fb.op('Mul', dst=spq, a=spq, b=pmo)
    fb.op('SDiv', dst=spq, a=spq, b=pm)
    # a `press` response (map PRESS_CUT, victory.py) splits the pool villages first. The leader's villages' share R of the pooled reachable
    # power is the force a real village capture needs (map `spn`, strat.py: their side x BK_PRESS of the posted target, else of the cheapest
    # leader village one of our armies reaches, held or not: a pick needs a free army, so with every army claimed no target could post its
    # need, killplan 20261218-153731 `bkpress` `ah` = `ar` for 900 g, `bq` 0), and 0 when no leader village is reachable. The base campaign
    # claims what the pool leaves up to the go bar itself (BC_PRESS_SPARE_K x min(bar, Pm - R) x pmo / Pm): the full bar whenever the pool
    # meets bar + R, and continuous in Pm and R (no step to flip on). Pm between bar and bar + R: the capture is first, the base muster
    # gets Pm - R (< bar) until the village falls or the pool grows. A go in phase 2 and a committed strike are not capped (the guards
    # above); a kill that fits never posts `bcpc`
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PRESS_CUT), fb.dyn(fac)), offset='sp_pk')
    spg, spr, spe = (fb.reg(cx.t('f64')) for _ in range(3))
    sptn = fb.reg(cx.t('i32'))  # 1 = the villages' share is a posted target's need
    fb.op('Mov', dst=sptn, src=b.const('i32', 0))
    fb.op('Mov', dst=spg, src=kill_bar)  # the go bar, as the slow-muster release below reads it
    fb.op('Mov', dst=spr, src=zero)
    sppn = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spn'), fb.dyn(fac))
    fb.op('JNull', reg=sppn, offset='sp_pr')  # no leader village the coalition reaches: nothing is held back
    sppv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spv'), fb.dyn(fac))
    fb.op('JNull', reg=sppv, offset='sp_pu')  # no target posted: `spn` is the scan's cheapest reachable leader village
    sppf = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spf'), fb.dyn(fac))
    fb.op('JNull', reg=sppf, offset='sp_pr')
    fb.op('JNotEq', a=b.cast(sppf, 'ent.Faction'), b=ld, offset='sp_pr')  # a target of another owner: not the leader's village
    fb.label('sp_pu')
    fb.op('SafeCast', dst=spr, src=sppn)
    fb.op('Mov', dst=sptn, src=b.const('i32', 1))
    fb.label('sp_pr')
    fb.op('Sub', dst=spe, a=pm, b=spr)
    fb.op('JSLte', a=spe, b=spg, offset='sp_pb')
    fb.op('Mov', dst=spe, src=spg)
    fb.label('sp_pb')
    fb.op('JSGte', a=spe, b=zero, offset='sp_pq')
    fb.op('Mov', dst=spe, src=zero)
    fb.label('sp_pq')
    fb.op('Mul', dst=spq, a=spe, b=_ratio(fb, b, BC_PRESS_SPARE_K))
    fb.op('Mul', dst=spq, a=spq, b=pmo)
    fb.op('SDiv', dst=spq, a=spq, b=pm)
    # the press state, one row per 30 s and member: the pool, the go bar, the villages' share and the base's quota (`bcpc` is a map)
    _throttle(fb, b, cx, 'bcpcl', fac, 30, 'sp_pk')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'press'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('ph', fb.dyn(ph)), ('pm', pm), ('bar', spg), ('rv', spr), ('tn', fb.dyn(sptn)), ('rq', spq)])
    fb.label('sp_pk')
    # a `press` response (victory.py: the whole kill does not fit the leader's finish; map PRESS_CUT) holds the muster only while the go can
    # still land: KILL_FIT less now = the seconds left before the next strike would not land (the leader's finish less the strike's own days),
    # against the time this muster needs to reach the go bar at the rate it gained so far (M / elapsed: an upper bound of the rate, so the
    # release errs toward keeping the base attack) plus the ring's lead (BC_KS_LEAD: the walk to the first damage). Past it the muster is
    # not a base attack, it only keeps the armies off the leader's villages: the share is 0, every free army spare (as in the regroup).
    # killplan 20261218-140258: the muster of all three members reached the go bar in 65-100 s against ~240 s left, so it was kept
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PRESS_CUT), fb.dyn(fac)), offset='sp_pn')
    spk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac))
    fb.op('JNull', reg=spk, offset='sp_pn')
    fb.op('JSLt', a=el, b=b.const('f64', BC_PRESS_RATE_T), offset='sp_pn')
    # compare pooled coalition mustered power (max(M, Mc)) against the coalition go bar so far partners (> BC_MUSTER_R)
    # don't under-read the muster rate and release muster troops as spare
    spm = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=spm, src=mc)
    fb.op('JSGte', a=spm, b=mm_, offset='sp_mc')
    fb.op('Mov', dst=spm, src=mm_)
    fb.label('sp_mc')
    fb.op('JSLte', a=spm, b=zero, offset='sp_pn')
    sprm, spbr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sprm, src=spk)
    fb.op('Sub', dst=sprm, a=sprm, b=t)  # s the next strike can still land in
    fb.op('Mov', dst=spbr, src=kill_bar)
    fb.op('Sub', dst=spbr, a=spbr, b=spm)  # the go bar still to gain
    fb.op('JSGte', a=spbr, b=zero, offset='sp_pg')
    fb.op('Mov', dst=spbr, src=zero)
    fb.label('sp_pg')
    fb.op('Mul', dst=spbr, a=spbr, b=el)
    fb.op('SDiv', dst=spbr, a=spbr, b=spm)  # s to the bar at the rate so far
    fb.op('Add', dst=spbr, a=spbr, b=b.const('f64', BC_KS_LEAD))
    fb.op('JSGte', a=sprm, b=spbr, offset='sp_pn')
    fb.op('Mov', dst=spq, src=zero)
    fb.label('sp_pn')
    # regroup (phase 3): the spent wave's go is over and no go can depart before regroup, re-muster and the hold are done, so no
    # army is held for a departure and none is a share to keep: every free army is spare for a leader village (killplan
    # 20261218-020953: 18 / 28 / 6 `claimx` refusals at held 65 of the Fremen / Smugglers / Harkonnen Annex picks came in regroup,
    # the quota 2.25 x Da above `Pm`). Phase 1 keeps the quota: a go there waits on arrivals, so a lent army delays it
    fb.op('JNotEq', a=ph, b=b.const('i32', 3), offset='sp_n3')
    fb.op('Mov', dst=spq, src=zero)
    fb.label('sp_n3')
    fb.op('Bool', dst=spo, value=True)
    fb.label('sp_d')
    # the campaign's reach map (docs/AI-POLICY.md "Campaign reach"): the reachable power's share of the entry bar, posted every
    # pass; REACH_S = since when it has read under 1 while the campaign sat in attrition (victory.py judges a kill on it)
    fb.op('JSLte', a=dd, b=zero, offset='rr_d')
    rrq = fb.reg(cx.t('f64'))
    fb.op('JSLte', a=pot_bar, b=zero, offset='rr_d')
    fb.op('SDiv', dst=rrq, a=pm, b=pot_bar)
    # a gap in the posts (level 1 runs no pass, or the plan lapsed) ends the old shortfall: the clock restarts with the campaign
    rgv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REACH_T), fb.dyn(fac))
    fb.op('JNull', reg=rgv, offset='rr_gp')
    rgq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rgq, src=rgv)
    fb.op('Sub', dst=rgq, a=t, b=rgq)
    fb.op('JSLte', a=rgq, b=b.const('f64', bks.REACH_FRESH), offset='rr_gk')
    fb.label('rr_gp')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.REACH_S), fb.dyn(fac))
    fb.label('rr_gk')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.REACH), fb.dyn(fac), fb.dyn(rrq))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.REACH_T), fb.dyn(fac), fb.dyn(t))
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset='rr_clr')
    fb.op('JSGte', a=rrq, b=_ratio(fb, b, 1), offset='rr_clr')
    rrs = _global_map(fb, b, cx, bks.REACH_S)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', rrs, fb.dyn(fac)), offset='rr_d')
    b.call('haxe.ds.ObjectMap.set', rrs, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset='rr_d')
    fb.label('rr_clr')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.REACH_S), fb.dyn(fac))
    fb.label('rr_d')
    # the anvil (Plan B, docs/AI-POLICY.md "Anvil"): this member's strike window is open and the leader's home army is gone:
    # the go does not wait for the kit nor for the change's hold (the window is shorter than either)
    anv = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=anv, value=False)
    anq = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=anq, src=b.const('i32', -1))  # -1 = no reading (the anvil row only logs with anv, which needs one)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.WIN_OPEN), fb.dyn(fac)), offset='an_d')
    anv_nl = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.WIN_NL), fb.dyn(fac))
    fb.op('JNull', reg=anv_nl, offset='an_d')
    fb.op('SafeCast', dst=anq, src=anv_nl)
    fb.op('JSGt', a=anq, b=b.const('i32', BC_ANV_NL), offset='an_d')
    fb.op('Bool', dst=anv, value=True)
    fb.label('an_d')

    def kit_gate(tag):
        """Kit strike: a go starts only with Defense Breaches held by a member (or urgent, or BC_KS_KIT_WAIT s of muster; BC_KS_NOPREP s while no Landsraad 2 member can pay Defense Breaches within the wait left: `keta` + elapsed > BC_KS_KIT_WAIT);
        else the muster stays (log `kitwait` / `kittimeout`)."""
        ok_, to_ = f'kg_ok{tag}', f'kg_to{tag}'
        # no go in the base's regen / +10 armor window (Landsraad SpacingGuildRessources, up to 20 days): the muster stays
        # (or falls back to attrition on its own timer) instead of sending a wave at the 1-damage floor (log `kwindow`)
        kwr = _base_atb(fb, b, cx, be, BC_ATB_REGEN)
        fb.op('JSLte', a=kwr, b=zero, offset=f'kg_nw{tag}')
        _throttle(fb, b, cx, 'bckwm', fac, 30, 'p_none')
        _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kwindow'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('el', el),
                                              ('resregen', kwr), ('M', mm_), ('D', dd)])
        fb.op('JAlways', offset='p_none')
        fb.label(f'kg_nw{tag}')
        # a damaged base (no regen) is followed up at once: the kit was spent on the first strike and a second one is no reason to
        # hold the muster (killplan 590cda3d: hp 29, 555 s of `kitwait` with M 1.6M against Da 0.7M)
        fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', be), b=_ratio(fb, b, BC_DMG_LIFE), offset=ok_)
        # a wait that ran out stays out for this muster (map `bckto`): the Landsraad 2 post flickered false for one pass at el 180,
        # the timeout row came, and the next pass read `kitwait` again with the lim back at BC_KS_KIT_WAIT
        tov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KIT_TO), fb.dyn(be))
        fb.op('JNull', reg=tov, offset=f'kg_nt{tag}')
        tq = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=tq, src=tov)
        fb.op('JSGte', a=tq, b=since, offset=ok_)
        fb.label(f'kg_nt{tag}')
        fb.op('JTrue', cond=anv, offset=ok_)
        fb.op('JTrue', cond=kit, offset=ok_)
        fb.op('JTrue', cond=urg, offset=ok_)
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KIT_WANT), fb.dyn(be), fb.dyn(t))  # the strike is due and waits for a kit: the preparer buys it now (buying.py)
        # the long wait only while the soonest member can pay Defense Breaches inside it (its ETA, `kit_eta`, within what the wait
        # has left: killplan 5df0e23c, Smugglers 367 Intel of 500 at +0.13/s waited the whole 600 s for nothing); else the short one
        lim = fb.reg(cx.t('f64'))
        kw_ = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=lim, src=b.const('f64', BC_KS_KIT_WAIT))
        fb.op('Add', dst=kw_, a=keta, b=el)
        # solo campaign with MDefenseSabotage neither held nor started (`kit` is False; held/started already passed above):
        # bypass with 0 s wait ONLY when urgent (`not solo_flr`: urg or 0 < REAL_ETA <= BC_SOLO_URG_ETA) OR when MDefenseSabotage
        # is infeasible (`keta < 0` or `keta + el > BC_KS_KIT_WAIT`, e.g. ILandsraad < 2 or low Intel income — never hang or wait
        # BC_KS_NOPREP); non-urgent solo with feasible keta (including keta == 0 payable now) waits in kit_gate up to BC_KS_KIT_WAIT
        # (bounded by KILL_FIT and kittimeout). Coalition (`sol_b == False`) stays 100% untouched.
        ksv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsol'), fb.dyn(fac))
        fb.op('JNull', reg=ksv, offset=f'kg_cs{tag}')
        fb.op('SafeCast', dst=sol_b, src=ksv)
        fb.op('JFalse', cond=sol_b, offset=f'kg_cs{tag}')
        fb.op('JFalse', cond=solo_flr, offset=ok_)
        fb.op('JSLt', a=keta, b=zero, offset=ok_)
        fb.op('JSGt', a=kw_, b=lim, offset=ok_)
        fb.label(f'kg_cs{tag}')
        fb.op('JSLte', a=kw_, b=lim, offset=f'kg_l{tag}')
        fb.op('Mov', dst=lim, src=b.const('f64', BC_KS_NOPREP))
        fb.label(f'kg_l{tag}')
        fb.op('JSGte', a=el, b=lim, offset=to_)
        # the kill's own clock (victory.py KILL_FIT, the time the kill estimate stops fitting the leader's finish while the campaign
        # idles): the wait stands only while the kit can come, and the wave walk and strike after it, inside that. Waiting past it ends in
        # `rej kill` (disrupt, no wave at all) instead of a wave without the kit; killplan 043714: wave 1 took the base to 74 %, the
        # re-muster met its bars at g1855 and waited 215 s for a kit 90-700 s away, kd 15 -> 29 against elr 38 -> 31, `rej kill` g2070.
        # No post (a kill with all the time there is) leaves the wait as it was. The go stays this muster's (KIT_TO)
        kfv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac))
        fb.op('JNull', reg=kfv, offset=f'kg_nf{tag}')
        kfq, krm = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=kfq, src=kfv)
        fb.op('Sub', dst=kfq, a=kfq, b=t)
        fb.op('Sub', dst=krm, a=lim, b=el)
        fb.op('JSLte', a=krm, b=keta, offset=f'kg_kr{tag}')
        fb.op('Mov', dst=krm, src=keta)
        fb.label(f'kg_kr{tag}')
        fb.op('Add', dst=krm, a=krm, b=b.const('f64', BC_KS_LEAD))
        fb.op('JSGte', a=kfq, b=krm, offset=f'kg_nf{tag}')
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KIT_TO), fb.dyn(be), fb.dyn(t))
        _throttle(fb, b, cx, 'bckwf', fac, 30, ok_)
        _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kitfit'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('el', el),
                                              ('M', mm_), ('D', dd), ('eta', keta), ('fit', kfq), ('rem', krm)])
        fb.op('JAlways', offset=ok_)
        fb.label(f'kg_nf{tag}')
        # the wait goes on: the muster holds only this member's share of the go bar while the kit is still far (BC_REL_*), the
        # rest of its armies serve its own Annex / raid / discovery / defense asks and come back when the release ends
        rnr = f'kg_nr{tag}'
        rwl = fb.reg(cx.t('f64'))
        fb.op('Sub', dst=rwl, a=lim, b=b.const('f64', BC_REL_BACK))
        fb.op('JSGte', a=el, b=rwl, offset=rnr)
        fb.op('JSLte', a=keta, b=b.const('f64', BC_REL_ETA), offset=rnr)
        fb.op('JSLte', a=pm, b=zero, offset=rnr)
        fb.op('Mov', dst=relq, src=kill_bar)
        fb.op('Mul', dst=relq, a=relq, b=_ratio(fb, b, BC_REL_K))
        fb.op('Mul', dst=relq, a=relq, b=pmo)
        fb.op('SDiv', dst=relq, a=relq, b=pm)
        fb.op('Bool', dst=relo, value=True)
        fb.label(rnr)
        _throttle(fb, b, cx, 'bckw', fac, 30, 'p_none')
        _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kitwait'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('el', el),
                                              ('M', mm_), ('D', dd), ('sab', ksab), ('eta', keta), ('rel', relo), ('rq', relq)])
        fb.op('JAlways', offset='p_none')
        fb.label(to_)
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KIT_TO), fb.dyn(be), fb.dyn(t))
        _throttle(fb, b, cx, 'bckwt', fac, 30, ok_)
        _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kittimeout'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('el', el),
                                              ('M', mm_), ('D', dd), ('sab', ksab)])
        fb.label(ok_)
    fb.op('JFalse', cond=gone, offset='p_ng')  # a go the pause left behind: the re-arm's force test, not the go's timers
    fb.op('Mov', dst=nph, src=b.const('i32', 2))
    fb.op('JAlways', offset='p_rearm')
    fb.label('p_ng')
    for n_ in range(4):
        fb.op('JEq', a=ph, b=b.const('i32', n_), offset=f'p{n_}')
    fb.op('JAlways', offset='p_none')
    fb.label('p0')  # attrition -> muster
    fb.op('JSLte', a=dd, b=zero, offset='p_none')  # the bars need a defense reading: every one would be 0
    fb.op('JSLt', a=pm, b=pot_bar, offset='p_none')  # Pm, not P: entry must mean the go is reachable
    fb.op('Mov', dst=nph, src=b.const('i32', 1))
    fb.op('JAlways', offset='p_cond')
    fb.label('p1')  # muster -> go / attrition
    # the reach is read on every path into the exit test (the no-reading path skips its bar but still passes it)
    rch = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rch, src=mm_)
    fb.op('JSGte', a=mm_, b=pm, offset='p1r')
    fb.op('Mov', dst=rch, src=pm)
    fb.label('p1r')
    # no defense reading: no bar can be read, the time exit still runs (back to attrition after BC_MUSTER_MAX s)
    fb.op('JSGt', a=dd, b=zero, offset='p1d')
    fb.op('JSLt', a=el, b=b.const('f64', BC_MUSTER_MAX), offset='p_none')
    fb.op('JAlways', offset='p1c')
    fb.label('p1d')
    # the go bar reads the force the go can assemble (reach = max(Pm, M): armies free-or-claimed and arrive-gated, still on
    # their way to the staging circle included: the go marches every ready army to the ring, and its own plateau / floor
    # abort judges the arrival), as the entry and exit bars do (Pm). M alone left three bars on two quantities
    # (entry Pm >= 1.65 Da, go M >= 1.5 Da with M ~ 0.55-0.7 Pm: a muster that entered could never go). A ring's worth must
    # already stand in the circle: M >= BC_GO_NEAR x Da (the strike ring's own Da bar) keeps the go from launching armies that
    # all still have the whole march ahead
    fb.op('JSLt', a=rch, b=kill_bar, offset='p1b')
    # this member must hold non-trivial mustered power itself (an empty faction must not solo-trigger), while the
    # coalition-scale near bar reads pooled coalition mustered power max(M, Mc) so far partners (> BC_MUSTER_R) do not deadlock Phase 1
    fb.op('JSLte', a=mm_, b=zero, offset='p1b')
    mcl1 = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=mcl1, src=mc)
    fb.op('JSGte', a=mcl1, b=mm_, offset='p1n1')
    fb.op('Mov', dst=mcl1, src=mm_)
    fb.label('p1n1')
    fb.op('Mul', dst=thr, a=dda, b=_ratio(fb, b, BC_GO_NEAR))
    fb.op('Mul', dst=thr, a=thr, b=bsc)  # scaled with the base's life like the go bar (kkill): a nearly dead base needs no ring's worth near
    fb.op('JSLt', a=mcl1, b=thr, offset='p1b')
    # ... and the go leaves as one stack: the coalition's mustered power (`mc`, every member's gated armies inside its staging circle) holds
    # the go bar itself. The reach above counts armies still on their way to the circle (Pm), a go on it sent the circle's part first and the
    # rest in columns that met the defenders apart (killplan 20261218-091121 go 1: Pm 1.32M, M 618k; go 2: M 1.12M one pass, 481k the next);
    # the armies are mustered on our own ground meanwhile (no drain, healing), which waiting on the enemy's is not. A muster whose reach never
    # walks in goes at the old test (reach + the ring's worth in the circle) after BC_MUSTER_MAX, as the even-fight test below does
    fb.op('JTrue', cond=anv, offset='p1g')  # the anvil's window is shorter than any wait
    fb.op('JSGte', a=mc, b=kill_bar, offset='p1m')
    fb.op('JSLt', a=el, b=b.const('f64', BC_MUSTER_MAX), offset='p_none')
    fb.op('JAlways', offset='p1g')
    fb.label('p1m')
    fb.op('Mov', dst=gmc, src=b.const('i32', 1))
    fb.label('p1g')
    kit_gate('1')
    fb.op('Mov', dst=nph, src=b.const('i32', 2))
    fb.op('JFalse', cond=anv, offset='p_cond')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'anvil'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('Da', dda),
                                          ('M', mm_), ('Pm', pm), ('nl', fb.dyn(anq)), ('kit', kit)])
    fb.op('JAlways', offset='p_set')  # no change hold: the window is shorter than it
    fb.label('p1b')
    # a muster that doesn't reach go within BC_MUSTER_MAX: go at an even fight (pooled coalition power max(M, Mc), with non-zero local M), else the exit test below
    fb.op('JSLt', a=el, b=b.const('f64', BC_MUSTER_MAX), offset='p1c')
    fb.op('JSLte', a=mm_, b=zero, offset='p1c')
    mcl2 = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=mcl2, src=mc)
    fb.op('JSGte', a=mcl2, b=mm_, offset='p1n2')
    fb.op('Mov', dst=mcl2, src=mm_)
    fb.label('p1n2')
    fb.op('Mul', dst=thr, a=dd, b=_ratio(fb, b, BC_EVEN))  # coalition: D with the guns (parity with army alone loses to them)
    fb.op('JFalse', cond=solo, offset='p1b_t')
    fb.op('Mul', dst=thr, a=dda, b=_ratio(fb, b, BC_EVEN_SOLO))  # solo: 1.10 * Da (never times out against 600k guns)
    fb.op('JFalse', cond=solo_flr, offset='p1b_t')
    fb.op('Mul', dst=thr, a=thr, b=bsc)
    fb.op('Mul', dst=q, a=b.const('f64', BC_SOLO_MIN_KILL), b=bsc)
    fb.op('JSGte', a=thr, b=q, offset='p1b_t')
    fb.op('Mov', dst=thr, src=q)
    fb.label('p1b_t')
    fb.op('JSLt', a=mcl2, b=thr, offset='p1c')
    kit_gate('2')
    fb.op('Mov', dst=nph, src=b.const('i32', 2))
    fb.op('JAlways', offset='p_set')
    fb.label('p1c')
    # back to attrition only BC_COMMIT s after leaving it (map `bcat` base -> time) and with the go out of reach: the same
    # reach `rch` the go bar reads, against the go bar (`kout`). The muster holds its armies only while the go can still come
    # from them (they are walking in: M < BC_GO_NEAR x Da); a reach under the go bar cannot go, whatever the entry bar said
    # (the old exit read Pm against 1.3 Da, under the 1.5 Da go bar: a reach between the two held every army claimed with
    # no go and no exit; the commit time is measured from leaving attrition: review 2026-10-24)
    atq = _age(fb, b, cx, _global_map(fb, b, cx, bks.LEFT_ATT), be, t, 'p1o')
    fb.op('JSLt', a=atq, b=b.const('f64', BC_COMMIT), offset='p_none')
    fb.label('p1o')
    fb.op('JSLte', a=dd, b=zero, offset='p1n')  # no reading: the potential bar is skipped (it would read 0)
    fb.op('JSGte', a=rch, b=out_bar, offset='p_none')
    fb.label('p1n')
    fb.op('Mov', dst=nph, src=b.const('i32', 0))
    fb.op('JAlways', offset='p_cond')
    fb.label('p2')  # go -> regroup: the try's time is up, or too weak to go on
    fb.op('Mov', dst=nph, src=b.const('i32', 3))
    # a member found, in this go, that the ring plus the armies still arriving cannot reach the strike's floor (go.py
    # `kabort`; map `bcsgu`): regroup now, the muster reinforces and a new go restages the ring
    gug = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KS_GIVEUP), fb.dyn(be))
    fb.op('JNull', reg=gug, offset='p2_ng')
    gugt, gugo = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gugt, src=gug)
    gugv = b.call('haxe.ds.ObjectMap.get', bcgo, fb.dyn(be))
    fb.op('JNull', reg=gugv, offset='p2_ng')
    fb.op('SafeCast', dst=gugo, src=gugv)
    fb.op('JSLt', a=gugt, b=gugo, offset='p2_ng')  # an older go's
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be)), offset='p2_ng')
    fb.op('JAlways', offset='p_set')
    fb.label('p2_ng')
    _emit_spent(fb, b, cx, helpers, fac, be, t, nph)  # a spent strike re-arms the go (below the time caps: they bound a go, not a campaign)
    _emit_fightbad(fb, b, cx, helpers, fac, be, st, t, nph)  # a stack whose fight trades badly regroups
    _emit_gobasis(fb, b, cx, helpers, fac, be, t, nph, kill_bar)  # a go on Mc keeps its bar until an army is sent (2 -> 1)
    # the go's time caps count from the stack's planned arrival on the ring (map `bcgdu`, go.py `kdue`: the go time + the longest member walk,
    # fixed at the first pass with a walk), as the strike's own clocks do: the march is not a wait (killplan 20261217-182854: the re-armed go
    # was regrouped by a cap counted from its go time 140 s after the pack's release, while the ring leg still needed its decide time).
    # Before the arrival the cap reads negative; no posted arrival (no member could walk to the base yet) counts from the go time
    elc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=elc, src=el)
    elq = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, bks.GO_DUE), be, t, 'p2_er', dst=elq)
    fb.op('Mov', dst=elc, src=elq)
    fb.label('p2_er')
    fb.op('JSLt', a=elc, b=b.const('f64', BC_GO_MAX), offset='p2k')
    gcap = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gcap, src=b.const('f64', BC_GO_CAP))
    # a damaged base (no regen: REVERSING 'Main-base Raze') keeps the go longer
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', be), b=_ratio(fb, b, BC_DMG_HP), offset='gcap_d')
    fb.op('Mov', dst=gcap, src=b.const('f64', BC_GO_CAP_DMG))
    fb.label('gcap_d')
    fb.op('JSGte', a=elc, b=gcap, offset='p_set')  # never longer than the cap
    # time is up, unless a member's direct raze of this go (map `bcdr` faction -> last pass, launched at >= the go
    # time) ran within BK_DR_LIVE s (match 42: 6-14 armies walking 740-960 from their land were called back by the
    # regroup at 300 s)
    rgv = b.call('haxe.ds.ObjectMap.get', bcgo, fb.dyn(be))
    fb.op('JNull', reg=rgv, offset='p_set')
    rgq, rlq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rgq, src=rgv)
    rbcl = _global_map(fb, b, cx, bks.LAUNCH)
    rfs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=rfs, offset='p_set')
    rk_ = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rk_, src=b.const('i32', 0))
    b.loop_head('p2r')
    fb.op('JSGte', a=rk_, b=b.field(rfs, 'length'), offset='p_set')  # no live direct raze: regroup now
    rfx = b.call('hl.types.ArrayObj.getDyn', rfs, rk_)
    fb.op('Incr', dst=rk_)
    bks.same_base(fb, b, cx, rfx, be, 'p2r')  # a live raze of another base's campaign does not hold this go
    rbv = b.call('haxe.ds.ObjectMap.get', rbcl, rfx)
    fb.op('JNull', reg=rbv, offset='p2r')
    fb.op('SafeCast', dst=rlq, src=rbv)
    fb.op('JSLt', a=rlq, b=rgq, offset='p2r')
    rdv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.RAZE_ACT), rfx)
    fb.op('JNull', reg=rdv, offset='p2r')
    fb.op('SafeCast', dst=rlq, src=rdv)
    fb.op('Sub', dst=rlq, a=t, b=rlq)
    fb.op('JSGt', a=rlq, b=b.const('f64', BK_DR_LIVE), offset='p2r')
    fb.label('p2k')
    fb.op('Mov', dst=nph, src=ph)
    _emit_trade(fb, b, cx, helpers, fac, be, st, t, nph, kit, urg)  # the go ends on the trade: every path jumps
    fb.label('p3')  # regroup -> muster after BC_REGROUP
    fb.op('JSLt', a=el, b=b.const('f64', BC_REGROUP), offset='p_none')
    fb.op('Mov', dst=nph, src=b.const('i32', 1))
    fb.op('JAlways', offset='p_set')  # a timed change: no hold
    # a go that starts again in place (a spent strike `_emit_spent`, a lost wave with a kit or urgency `_emit_trade`) starts only where
    # a go from the muster would: the reach at the go bar and the near power in the circle. Killplan 203635: the re-armed go 3 (g2450)
    # read M 153k against a ring floor of 177k (Pm 438k, 15 wave armies dead or healing), marched 1-2 healed armies alone to the ring
    # (`approach` n 2 / 1 / 1, `onring` 17k) and ended in `kabort` + 120 s regroup. Short of either test the campaign mustered instead
    # (nothing failed, so no regroup wait); the muster's own go test, hold and exit bar then decide
    fb.label('p_rearm')
    rgr, rgt = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rgr, src=mm_)
    fb.op('JSGte', a=mm_, b=pm, offset='rg_a')
    fb.op('Mov', dst=rgr, src=pm)
    fb.label('rg_a')
    fb.op('JSLt', a=rgr, b=kill_bar, offset='rg_m')
    fb.op('JSLte', a=mm_, b=b.const('f64', 0), offset='rg_m')
    mcl3 = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=mcl3, src=mc)
    fb.op('JSGte', a=mcl3, b=mm_, offset='rg_mc')
    fb.op('Mov', dst=mcl3, src=mm_)
    fb.label('rg_mc')
    fb.op('Mul', dst=rgt, a=dda, b=_ratio(fb, b, BC_GO_NEAR))
    fb.op('Mul', dst=rgt, a=rgt, b=bsc)
    fb.op('JSLt', a=mcl3, b=rgt, offset='rg_m')
    # ... and the power the members' dispatch can send NOW (`bcgp`, posted each go pass by the armies `_ready_gate` accepts: not busy, healing,
    # refilling, held or claimed away) must reach the same near bar. M keeps a wave's armies as they are (a hurt wave must not end its
    # go by shrinking M), so right after a strike it still read the whole wave: killplan 20261218-000633 g2935, M 558k, Fremen 26 busy,
    # Harkonnen 9 refill, Smugglers 10 claim; the ring read 16k and the go ended in `kabort` + 120 s regroup (g3095). Short of it the
    # campaign musters (no regroup wait; its go test reads the dispatch-honest M of phase 1)
    rdy, rq3 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rdy, src=mm_)
    rfs3 = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=rfs3, offset='rg_rd')
    fb.op('Mov', dst=rdy, src=b.const('f64', 0))
    rk3 = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rk3, src=b.const('i32', 0))
    b.loop_head('rg_l')
    fb.op('JSGte', a=rk3, b=b.field(rfs3, 'length'), offset='rg_rd')
    rfx3 = b.call('hl.types.ArrayObj.getDyn', rfs3, rk3)
    fb.op('Incr', dst=rk3)
    bks.same_base(fb, b, cx, rfx3, be, 'rg_l')
    rpb3 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, GO_PW_B), rfx3)
    fb.op('JNull', reg=rpb3, offset='rg_pb')
    fb.op('JNotEq', a=rpb3, b=fb.dyn(be), offset='rg_l')
    fb.label('rg_pb')
    rpt3 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_PW_T), rfx3)
    fb.op('JNull', reg=rpt3, offset='rg_l')
    fb.op('SafeCast', dst=rq3, src=rpt3)
    fb.op('Sub', dst=rq3, a=t, b=rq3)
    fb.op('JSGt', a=rq3, b=b.const('f64', 2 * BC_T + 1), offset='rg_l')
    rpv3 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_PW), rfx3)
    fb.op('JNull', reg=rpv3, offset='rg_l')
    fb.op('SafeCast', dst=rq3, src=rpv3)
    fb.op('Add', dst=rdy, a=rdy, b=rq3)
    fb.op('JAlways', offset='rg_l')
    fb.label('rg_rd')
    fb.op('JSGte', a=rdy, b=rgt, offset='p_set')  # nph is 2 (set by the caller)
    fb.label('rg_m')
    fb.op('Mov', dst=nph, src=b.const('i32', 1))
    fb.op('JAlways', offset='p_set')
    fb.label('p_none')
    b.call('haxe.ds.ObjectMap.remove', bccs, fb.dyn(be))
    fb.op('JAlways', offset='act')
    fb.label('p_cond')  # the change's condition must hold BC_HOLD s, in the phase it started in (map `bccp`: another
    # member's change left a running timer that then moved the next phase within 5 s; review 2026-10-24)
    bccp = _fac_map(fb, b, cx, bks.COND_PHASE, fac)
    bccn = _fac_map(fb, b, cx, bks.COND_TO, fac)
    cv = b.call('haxe.ds.ObjectMap.get', bccs, fb.dyn(be))
    fb.op('JNull', reg=cv, offset='p_start')
    cpv = b.call('haxe.ds.ObjectMap.get', bccp, fb.dyn(be))
    fb.op('JNull', reg=cpv, offset='p_start')
    cpi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=cpi, src=cpv)
    fb.op('JNotEq', a=cpi, b=ph, offset='p_start')
    cnv = b.call('haxe.ds.ObjectMap.get', bccn, fb.dyn(be))
    fb.op('JNull', reg=cnv, offset='p_start')
    fb.op('SafeCast', dst=cpi, src=cnv)
    fb.op('JEq', a=cpi, b=nph, offset='p_held')
    fb.label('p_start')
    b.call('haxe.ds.ObjectMap.set', bccs, fb.dyn(be), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', bccp, fb.dyn(be), fb.dyn(ph))
    b.call('haxe.ds.ObjectMap.set', bccn, fb.dyn(be), fb.dyn(nph))
    fb.op('JAlways', offset='act')
    fb.label('p_held')
    fb.op('SafeCast', dst=q, src=cv)
    fb.op('Sub', dst=q, a=t, b=q)
    # 2 -> 1 (`kgohold`, gobasis.py) must decide inside go.py's 2*BC_T+1 pre-departure sync window (11 s),
    # before a single member launches `approach` at +15 s and locks out `gobasis` (163040 g5415-5430):
    # one confirmation pass (`BC_GOHOLD`) instead of BC_HOLD (20 s).
    fb.op('JNotEq', a=ph, b=b.const('i32', 2), offset='p_hb')
    fb.op('JNotEq', a=nph, b=b.const('i32', 1), offset='p_hb')
    fb.op('JSLt', a=q, b=b.const('f64', BC_GOHOLD), offset='act')
    fb.op('JAlways', offset='p_set')
    fb.label('p_hb')
    fb.op('JSLt', a=q, b=b.const('f64', BC_HOLD), offset='act')
    fb.label('p_set')
    b.call('haxe.ds.ObjectMap.remove', bccs, fb.dyn(be))
    b.call('haxe.ds.ObjectMap.set', bcp, fb.dyn(be), fb.dyn(nph))
    b.call('haxe.ds.ObjectMap.set', bcpt, fb.dyn(be), fb.dyn(t))
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset='p_at')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.LEFT_ATT), fb.dyn(be), fb.dyn(t))  # left attrition
    fb.label('p_at')
    fb.op('JNotEq', a=nph, b=b.const('i32', 2), offset='p_log')
    _emit_gomc_row(fb, b, cx, helpers, be)  # the members' readings the go starts on (before the go time moves)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.GO_MC), fb.dyn(be), fb.dyn(gmc))
    b.call('haxe.ds.ObjectMap.set', bcgo, fb.dyn(be), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be))  # a new go: the strike starts over
    for n_ in (bks.KS_RING_T, bks.GO_DUE, bks.KS_PEAK, bks.KS_HP0, bks.KS_BAD, bks.KS_ARR_PK, bks.KS_ARR_T, bks.KS_RING_PK, bks.KS_DMG_HP, bks.KS_DMG_T):  # ... the ring, the wave count's peak, the strike life, the trade timer, the arrival plateau (peak + timer) and the damage clock
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, n_), fb.dyn(be))
    fb.label('p_log')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'phase'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('from', fb.dyn(ph)),
                                          ('to', fb.dyn(nph)), ('D', dd), ('Da', dda), ('M', mm_), ('Mn', mn), ('Mc', mc), ('P', pp), ('Pm', pm), ('urg', urg), ('late', late), ('kp', kpot), ('kk', kkill),
                                          ('hp%', b.call('ent.Entity.get_lifeRatio', be))])
    fb.op('Mov', dst=ph, src=nph)
    # this member's part
    _give(c, bcgo=bcgo, ph=ph, relo=relo, relq=relq, kpot=kpot, kkill=kkill)
    _give(c, spo=spo, spq=spq)
