"""Base-kill campaign section: the shared phase machine per base (attrition / muster / go / regroup)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.commands import _do_on, _move_to
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.opsbrain.designate import post_land
from rules.bkcamp.go import BC_GATHER_MAX, BC_KS_GATHER_MAX, BC_KS_DA_K, _emit_da

BC_GO_NEAR = BC_KS_DA_K  # muster -> go also needs this x Da of M already in the staging circle (a ring's worth)
BC_KILL = 1.5       # muster -> go: the mustered power >= this x the defense
BC_POT = BC_KILL * 1.1  # attrition -> muster: the coalition's whole army >= this x the base's defense (it can reach
                     # go; match 2026-10-24 13:3x: muster at P 1.44 D could never reach M 1.5 D and held its armies)
                     # (muster -> attrition has no bar of its own: the reach under BC_KILL x Da, after BC_COMMIT. An exit bar under the go
                     # bar (it was 1.3) left a reach between the two where the muster could neither go nor leave, and the base's Da
                     # moves +-20% inside one muster: killplan 050843, Da 567k-880k)
BC_MUSTER_MAX = 300  # s: a muster still short of go after this: go at M >= BC_EVEN x D (else the exit test below, as before)
BC_EVEN = 1.0
BC_URG_ETA = 10     # days: the leader this close to winning (map `bke`) -> urgent: the bars below replace BC_POT / BC_KILL
BC_POT_URG = 1.2    # (match 2026-10-24 18:00: P 1.5M vs D 1.2M all match, ETA 1 day, the coalition never
BC_KILL_URG = 1.25  # mustered; better a thin go than a leader's win)
BC_HOLD = 20         # s a phase change's condition must hold
BC_COMMIT = 600      # s: no return to attrition sooner than this after leaving it
BC_REGROUP = 120     # s of regroup before mustering again
BC_GO_MAX = 300      # s: a try lasts at most this, then regroup (300: a Raze dead in Waiting gets its drop and a retry) (match 2026-10-24 15:00: one failed try, then go held
                     # to the end with nobody launching again)
BC_GO_CAP = 600      # s: a go held by its live Raze ends after this anyway ...
BC_GO_CAP_DMG = 1200 # ... this long once the base is below BC_DMG_HP of its life (keep pressing)
BC_DMG_HP = 0.97
BC_STALE = 30       # s: a campaign no member ran this long starts over in attrition
BC_KS_KIT_WAIT = 600  # kit strike: a go waits for Defense Breaches held by a member this long into the muster
BC_KS_NOPREP = 120   # s: with no member holding / starting Defense Breaches and none at Landsraad 2 (nobody can buy it), a go waits only this long
                     # (151125: ~540 s wait for a kit the designated member, at Landsraad 0 with every agent placed, could not start; a guess)
BC_KIT_INTEL = 300   # Intel a Landsraad 2 member needs for the kit wait to count it as able to buy Defense Breaches (500 Intel): 500 minus the ~0.37 Intel/s
                     # Fremen earned in killplan 590cda3d (120 at g4044, 462 at g4956) x BC_KS_KIT_WAIT. A guess for the income; it was 120-312 all the 555 s wait
BC_REL_K = 1.2       # kit wait release: the muster holds this x the go bar (BC_KILL x Da) across the coalition, split by each member's Pm share; its other armies are free for its own asks
BC_REL_BACK = 150    # ... and only while the wait has this many s left (the march back from a far Annex / raid: ~130 s) ...
BC_REL_INTEL = 400   # ... and the best Landsraad 2 member's Intel is under this (the kit costs 500 at ~0.37/s: 100 Intel ~ 270 s before the buy, the same lead). Guesses, one run (killplan 590cda3d)
BC_KS_FRESH = 3 * BC_T  # s: a member's kit post counts this long (its pass runs every BC_T)
BC_KS_LOST_MIN = 3   # kit strike: the trade is read once this many wave armies are gone from the campaign area ...
BC_KS_TRADE = 0.6    # ... and is bad when more than this many are gone per 1% of the base's life taken since the strike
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


def _rel_intel(fb, b, cx, st, t, mx):
    """mx = the highest Intel among the members that post Landsraad 2 (map `bcl2` fresh within BC_KS_FRESH; Intel from `bcin`)."""
    u = _uid('ri')
    q, k = fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=mx, src=b.const('f64', 0))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset=u + 'd')
    b.loop_head(u + 'l')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset=u + 'd')
    fx = b.call('hl.types.ArrayObj.getDyn', fs, k)
    fb.op('Incr', dst=k)
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.LAND_L2), fx)
    fb.op('JNull', reg=pv, offset=u + 'l')
    fb.op('SafeCast', dst=q, src=pv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', BC_KS_FRESH), offset=u + 'l')
    iv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KIT_INTEL), fx)
    fb.op('JNull', reg=iv, offset=u + 'l')
    fb.op('SafeCast', dst=q, src=iv)
    fb.op('JSLte', a=q, b=mx, offset=u + 'l')
    fb.op('Mov', dst=mx, src=q)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')


def _emit_kit_posts(fb, b, cx, fac, be, st, t):
    """Kit strike: this member posts each pass whether it holds Defense Breaches / Defense Sabotage (maps `bckb` /
    `bckg` faction -> pass time, removed when not held); returns bool registers (kit, sab, l2): some member's post (bound to
    base `be`: bkstate.same_base) is fresh (BC_KS_FRESH), and l2: some member posts Landsraad level 2 with the Intel for the kit (`bckc`, fresh; `bcl2` alone is what opsbrain/designate.py ranks the preparer by)."""
    post_land(fb, b, cx, fac, t)
    # `bckc`: Landsraad 2 and the Intel for the kit within the wait. Killplan 590cda3d: Fremen (Landsraad 2, slots free, nothing held)
    # sat at 120-312 Intel for the whole wait against the quote's 500 (+0.37/s), so the 600 s wait could never end in a kit
    kcm = _global_map(fb, b, cx, bks.KIT_CAN)
    kno, kdn = _uid('kcn'), _uid('kcd')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.LAND_L2), fb.dyn(fac)), offset=kno)
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)), b=b.const('f64', BC_KIT_INTEL), offset=kno)
    b.call('haxe.ds.ObjectMap.set', kcm, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset=kdn)
    fb.label(kno)
    b.call('haxe.ds.ObjectMap.remove', kcm, fb.dyn(fac))
    fb.label(kdn)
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
    l2 = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=l2, value=False)
    fs2 = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs2, offset='ks_ld')
    k2 = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k2, src=b.const('i32', 0))
    b.loop_head('ks_ll')
    fb.op('JSGte', a=k2, b=b.field(fs2, 'length'), offset='ks_ld')
    fx2 = b.call('hl.types.ArrayObj.getDyn', fs2, k2)
    fb.op('Incr', dst=k2)
    pv2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KIT_CAN), fx2)
    fb.op('JNull', reg=pv2, offset='ks_ll')
    fb.op('SafeCast', dst=q, src=pv2)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', BC_KS_FRESH), offset='ks_ll')
    fb.op('Bool', dst=l2, value=True)
    fb.op('JAlways', offset='ks_ll')
    fb.label('ks_ld')
    return kit, sab, l2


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
    fb.op('JAlways', offset='p_set')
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
    fb.op('JAlways', offset='p_set')
    fb.label('ss_new')
    b.call('haxe.ds.ObjectMap.set', bdh, fb.dyn(be), fb.dyn(hnow))
    b.call('haxe.ds.ObjectMap.set', bdt, fb.dyn(be), fb.dyn(t))
    fb.label('ss_ok')


def _emit_phase(c):
    """The shared phase machine per base B (attrition / muster / go / regroup) and its change log."""
    (b, be, cx, dd, fac, fb, helpers, ld, mm_, mn, pm, pmo, pp, q, st, t, zero,) = _take(c, 'b be cx dd fac fb helpers ld mm_ mn pm pmo pp q st t zero')
    # kit wait release (`kit_gate`): relo = this pass lets the muster free the armies beyond relq (this member's share of the go bar)
    relo, relq = fb.reg(cx.t('bool')), fb.reg(cx.t('f64'))
    fb.op('Bool', dst=relo, value=False)
    fb.op('Mov', dst=relq, src=zero)
    dg = c.dg
    # the phase (shared per base)
    bcp, bcpt, bcgo = (_global_map(fb, b, cx, n) for n in (bks.PHASE, bks.PHASE_T, bks.GO))
    shift = BC_KS_GATHER_MAX - BC_GATHER_MAX  # kit strike: the go's time caps start after the longer gather
    kit, ksab, kl2 = _emit_kit_posts(fb, b, cx, fac, be, st, t)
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
    # a campaign nobody ran for BC_STALE s (the plan stopped: level drop, truce) starts over in attrition (map
    # `bcseen` base -> last pass; a stale muster / go phase fired its timeouts at once on resume; review 2026-10-24)
    bcseen = _global_map(fb, b, cx, bks.SEEN)
    snq = _age(fb, b, cx, bcseen, be, t, 'seen_ok')
    fb.op('JSLte', a=snq, b=b.const('f64', BC_STALE), offset='seen_ok')
    # the reset is a phase change like any other: one row (`why stale`, `age` s since the last pass; killplan 090152 read
    # ph 1 -> 0 across a 295 s gap with no row). Phase 0 resets nothing, so it logs nothing; the first member to see the gap
    # logs, the others read the phase it set
    fb.op('JEq', a=ph, b=b.const('i32', 0), offset='st_nl')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'phase'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('from', fb.dyn(ph)),
                                          ('to', fb.dyn(b.const('i32', 0))), ('why', 'stale'), ('age', snq)])
    fb.label('st_nl')
    fb.op('Mov', dst=ph, src=b.const('i32', 0))
    fb.op('Mov', dst=since, src=t)
    b.call('haxe.ds.ObjectMap.set', bcp, fb.dyn(be), fb.dyn(ph))
    b.call('haxe.ds.ObjectMap.set', bcpt, fb.dyn(be), fb.dyn(t))
    fb.label('seen_ok')
    b.call('haxe.ds.ObjectMap.set', bcseen, fb.dyn(be), fb.dyn(t))
    el = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=el, a=t, b=since)
    fb.op('Mov', dst=nph, src=ph)
    thr = fb.reg(cx.t('f64'))
    # the bars: urgent (the leader's ETA <= BC_URG_ETA) or normal
    kpot, kkill, kout = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    urg = fb.reg(cx.t('bool'))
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
    # the exit bar: the go bar, or the entry bar when that is lower (urgent: a muster entered below the go bar must not leave
    # at once)
    fb.op('Mov', dst=kout, src=kkill)
    fb.op('JSLte', a=kkill, b=kpot, offset='ko_d')
    fb.op('Mov', dst=kout, src=kpot)
    fb.label('ko_d')
    # the defender power the P / M bars compare with: Da = D - Dg as the ring bar reads it
    dda = _emit_da(fb, b, cx, dd, dg, _uid('pda'))
    # the campaign's reach map (docs/AI-POLICY.md "Campaign reach"): the reachable power's share of the entry bar, posted every
    # pass; REACH_S = since when it has read under 1 while the campaign sat in attrition (victory.py judges a kill on it)
    fb.op('JSLte', a=dd, b=zero, offset='rr_d')
    rrq = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=rrq, a=dda, b=kpot)
    fb.op('JSLte', a=rrq, b=zero, offset='rr_d')
    fb.op('SDiv', dst=rrq, a=pm, b=rrq)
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
        """Kit strike: a go starts only with Defense Breaches held by a member (or urgent, or BC_KS_KIT_WAIT s of muster; BC_KS_NOPREP s with no member at Landsraad 2);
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
        lim = fb.reg(cx.t('f64'))  # nobody at Landsraad 2: no kit can come soon, the wait is short
        fb.op('Mov', dst=lim, src=b.const('f64', BC_KS_KIT_WAIT))
        fb.op('JTrue', cond=kl2, offset=f'kg_l{tag}')
        fb.op('Mov', dst=lim, src=b.const('f64', BC_KS_NOPREP))
        fb.label(f'kg_l{tag}')
        fb.op('JSGte', a=el, b=lim, offset=to_)
        # the wait goes on: the muster holds only this member's share of the go bar while the kit is still far (BC_REL_*), the
        # rest of its armies serve its own Annex / raid / discovery / defense asks and come back when the release ends
        rnr = f'kg_nr{tag}'
        rwl = fb.reg(cx.t('f64'))
        fb.op('Sub', dst=rwl, a=lim, b=b.const('f64', BC_REL_BACK))
        fb.op('JSGte', a=el, b=rwl, offset=rnr)
        rmx = fb.reg(cx.t('f64'))
        _rel_intel(fb, b, cx, st, t, rmx)
        fb.op('JSGte', a=rmx, b=b.const('f64', BC_REL_INTEL), offset=rnr)
        fb.op('JSLte', a=pm, b=zero, offset=rnr)
        fb.op('Mul', dst=relq, a=dda, b=kkill)
        fb.op('Mul', dst=relq, a=relq, b=_ratio(fb, b, BC_REL_K))
        fb.op('Mul', dst=relq, a=relq, b=pmo)
        fb.op('SDiv', dst=relq, a=relq, b=pm)
        fb.op('Bool', dst=relo, value=True)
        fb.label(rnr)
        _throttle(fb, b, cx, 'bckw', fac, 30, 'p_none')
        _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kitwait'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('el', el),
                                              ('M', mm_), ('D', dd), ('sab', ksab), ('l2', kl2), ('rel', relo), ('rq', relq)])
        fb.op('JAlways', offset='p_none')
        fb.label(to_)
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KIT_TO), fb.dyn(be), fb.dyn(t))
        _throttle(fb, b, cx, 'bckwt', fac, 30, ok_)
        _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kittimeout'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('el', el),
                                              ('M', mm_), ('D', dd), ('sab', ksab)])
        fb.label(ok_)
    for n_ in range(4):
        fb.op('JEq', a=ph, b=b.const('i32', n_), offset=f'p{n_}')
    fb.op('JAlways', offset='p_none')
    fb.label('p0')  # attrition -> muster
    fb.op('JSLte', a=dd, b=zero, offset='p_none')  # the bars need a defense reading: every one would be 0
    fb.op('Mul', dst=thr, a=dda, b=kpot)
    fb.op('JSLt', a=pm, b=thr, offset='p_none')  # Pm, not P: entry must mean the go is reachable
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
    fb.op('Mul', dst=thr, a=dda, b=kkill)
    fb.op('JSLt', a=rch, b=thr, offset='p1b')
    fb.op('Mul', dst=thr, a=dda, b=_ratio(fb, b, BC_GO_NEAR))
    fb.op('JSLt', a=mm_, b=thr, offset='p1b')
    kit_gate('1')
    fb.op('Mov', dst=nph, src=b.const('i32', 2))
    fb.op('JFalse', cond=anv, offset='p_cond')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'anvil'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('Da', dda),
                                          ('M', mm_), ('Pm', pm), ('nl', fb.dyn(anq)), ('kit', kit)])
    fb.op('JAlways', offset='p_set')  # no change hold: the window is shorter than it
    fb.label('p1b')
    # a muster that doesn't reach go within BC_MUSTER_MAX: go at an even fight, else the exit test below
    fb.op('JSLt', a=el, b=b.const('f64', BC_MUSTER_MAX), offset='p1c')
    fb.op('Mul', dst=thr, a=dd, b=_ratio(fb, b, BC_EVEN))  # D with the guns: parity with the army alone loses to them
    fb.op('JSLt', a=mm_, b=thr, offset='p1c')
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
    fb.op('Mul', dst=thr, a=dda, b=kout)
    fb.op('JSGte', a=rch, b=thr, offset='p_none')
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
    # the go's time caps count from the pack's last step, as the strike's own clocks do (go.py `ks_qd` / `ks_qr`): the latest member
    # dispatch of this go (map `bcapt`) and the rendezvous release (`bcsrd`). Killplan 20261217-182854: the re-armed go (g2580)
    # sent its armies off Resupply / Annex sieges at g2665-2690, released the pack at g2890 (`krdv`, 310 s into the go) and was
    # regrouped by this cap at g3030 (450 s), 140 s after the release, when the ring leg still needed its BC_KS_DECIDE_T
    elc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=elc, src=el)
    elq = fb.reg(cx.t('f64'))
    efs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=efs, offset='p2_ed')
    ek_ = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ek_, src=b.const('i32', 0))
    b.loop_head('p2_el')
    fb.op('JSGte', a=ek_, b=b.field(efs, 'length'), offset='p2_ed')
    efx = b.call('hl.types.ArrayObj.getDyn', efs, ek_)
    fb.op('Incr', dst=ek_)
    bks.same_base(fb, b, cx, efx, be, 'p2_el')
    eav = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_APPR), efx)
    fb.op('JNull', reg=eav, offset='p2_el')
    fb.op('SafeCast', dst=elq, src=eav)
    fb.op('JSLte', a=elq, b=since, offset='p2_el')  # an older go's dispatch
    fb.op('Sub', dst=elq, a=t, b=elq)
    fb.op('JSGte', a=elq, b=elc, offset='p2_el')
    fb.op('Mov', dst=elc, src=elq)
    fb.op('JAlways', offset='p2_el')
    fb.label('p2_ed')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.KS_RDV), be, t, 'p2_er', dst=elq)  # cleared with each new go
    fb.op('JSGte', a=elq, b=elc, offset='p2_er')
    fb.op('Mov', dst=elc, src=elq)
    fb.label('p2_er')
    fb.op('JSLt', a=elc, b=b.const('f64', BC_GO_MAX + shift), offset='p2k')
    gcap = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gcap, src=b.const('f64', BC_GO_CAP + shift))
    # a damaged base (no regen: REVERSING 'Main-base Raze') keeps the go longer
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', be), b=_ratio(fb, b, BC_DMG_HP), offset='gcap_d')
    fb.op('Mov', dst=gcap, src=b.const('f64', BC_GO_CAP_DMG + shift))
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
    fb.op('JSLt', a=q, b=b.const('f64', BC_HOLD), offset='act')
    fb.label('p_set')
    b.call('haxe.ds.ObjectMap.remove', bccs, fb.dyn(be))
    b.call('haxe.ds.ObjectMap.set', bcp, fb.dyn(be), fb.dyn(nph))
    b.call('haxe.ds.ObjectMap.set', bcpt, fb.dyn(be), fb.dyn(t))
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset='p_at')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.LEFT_ATT), fb.dyn(be), fb.dyn(t))  # left attrition
    fb.label('p_at')
    fb.op('JNotEq', a=nph, b=b.const('i32', 2), offset='p_log')
    b.call('haxe.ds.ObjectMap.set', bcgo, fb.dyn(be), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be))  # a new go: the strike starts over
    for n_ in (bks.KS_RING_T, bks.KS_RDV, bks.KS_PEAK, bks.KS_HP0, bks.KS_BAD, bks.KS_ARR_PK, bks.KS_ARR_T, bks.KS_RING_PK, bks.KS_DMG_HP, bks.KS_DMG_T):  # ... the ring, the wave count's peak, the strike life, the trade timer, the arrival plateau (peak + timer) and the damage clock
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, n_), fb.dyn(be))
    fb.label('p_log')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'phase'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('from', fb.dyn(ph)),
                                          ('to', fb.dyn(nph)), ('D', dd), ('Da', dda), ('M', mm_), ('Mn', mn), ('P', pp), ('Pm', pm), ('urg', urg),
                                          ('hp%', b.call('ent.Entity.get_lifeRatio', be))])
    fb.op('Mov', dst=ph, src=nph)
    # this member's part
    _give(c, bcgo=bcgo, ph=ph, relo=relo, relq=relq)
