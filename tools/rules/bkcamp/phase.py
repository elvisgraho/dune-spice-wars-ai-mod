"""Base-kill campaign section: the shared phase machine per base (attrition / muster / go / regroup)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.opsbrain.designate import post_land
from rules.bkcamp.go import BC_KS_DA_FLOOR, BC_KS_DA_K, BC_SOLO_HARD_MIN, _emit_da
from rules.bkcamp.gobasis import GO_APPR_B, GO_PW_B, _emit_gobasis, _emit_gomc_row
from rules.bkill import LATE_HEG, LATE_KEEP
from rules.focus import struct_amp_units

BC_GO_NEAR = BC_KS_DA_K  # muster -> go also needs this x Da of M already in the staging circle (a ring's worth)
BC_KILL = 1.5       # muster -> go: the mustered power >= this x the defense
BC_POT = BC_KILL * 1.1  # attrition -> muster: the coalition's whole army >= this x the base's defense (it can reach
                     # go; match 2026-10-24 13:3x: muster at P 1.44 D could never reach M 1.5 D and held its armies)
                     # (muster -> attrition has no bar of its own: the reach under BC_KILL x Da, after BC_COMMIT. An exit bar under the go
                     # bar (it was 1.3) left a reach between the two where the muster could neither go nor leave, and the base's Da
                     # moves +-20% inside one muster: killplan 050843, Da 567k-880k)
BC_MUSTER_MAX = 300  # s: a muster still short of go after this: go at M >= BC_EVEN x D (solo: BC_EVEN_SOLO x Da), else exit test
BC_EVEN = 1.0
BC_EVEN_SOLO = 1.05  # solo BC_MUSTER_MAX fallback bar on Da (keeps timeout solo stronger than Da without 600k guns)
BC_SOLO_RATIO = 1.05 # pp <= po x this: no meaningful coalition partner force posted (solo campaign)
BC_POT_SOLO = 1.25   # solo attrition -> muster bar on Da (coalition keeps BC_POT = 1.65)
BC_KILL_SOLO = 1.15  # solo muster -> go bar on Da (coalition keeps BC_KILL = 1.5)
BC_POT_SOLO_MAT = 1.05   # CP-mature solo attrition -> muster bar on Da (matches BC_EVEN_SOLO; breaks Phase-0 deadlock at maxed CP)
BC_KILL_SOLO_MAT = 1.00  # CP-mature solo muster -> go bar on Da
BC_POT_SOLO_URG = 0.85  # solo urgent / late attrition -> muster bar on Da
BC_KILL_SOLO_URG = 0.8  # solo urgent / late muster -> go bar on Da
BC_SOLO_GUN_BASE = 480000.0  # solo base gun floor before siege_k scaling (at 100% HP, x sqrt(hp))
BC_SOLO_MIN_P = BC_SOLO_GUN_BASE  # exported alias for solo 0->1 base gun floor
BC_SOLO_MIN_KILL = 440000.0  # solo 1->2 base gun floor before siege_k scaling (at 100% HP, x sqrt(hp))
BC_SOLO_URG_MIN_K = 0.65     # urgent solo keeps this share of BC_SOLO_HARD_MIN (x sqrt(hp)) as gun floor (~208k at 100% HP, ~157k at 57% HP)
BC_SOLO_NEAR_KILL_K = 0.5    # solo 1->2 near-base floor: at least min(0.5 * kill_bar, 0.45 * pmo) mustered near target
BC_SOLO_NEAR_PMO_K = 0.45
BC_SOLO_CP_MIN = 55.0        # CP cap required for solo CP-maturity floor override
BC_SOLO_CP_UTIL = 0.85       # CP utilization ratio ((cap - free) / cap) for solo CP-maturity
BC_SOLO_REACH_K = 0.75       # reachable army share (pmo >= 0.75 * po) and staging share (0.75 * pmo) for CP-maturity
BC_SOLO_AMP_MIN = 2          # ready struct_amp_units() count for x1.20 siege_k bonus
BC_SOLO_AMP_K = 1.20
BC_SOLO_DEMO_STEP = 0.06     # +0.06 siege_k per ready HeavyDemo_Trait unit ...
BC_SOLO_DEMO_MAX = 4         # ... capped at +0.24 (4 units)
BC_SOLO_KIT_K = 1.25         # x1.25 siege_k bonus when MDefenseSabotage (kit) is held/started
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
BC_KS_WAIT_MAX = 120    # s: max time unstarted kitwait holds a ready army once it reaches kg_in
BC_KS_UNSTART_EL = 240  # s: max Phase-1 elapsed time before unstarted kitwait stops blocking 1 -> 2
BC_KS_WAIT_LATE = 20    # s: grace window past BC_KS_UNSTART_EL so buying.py sees KIT_WANT on late arrival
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
BC_KS_CLR_K = 1.25   # kitend skip: defenders cleared when Da <= BC_KS_DA_FLOOR * 1.25 (187.5k: virtually 0 defenders left)
BC_KS_CLR_MN = 150000  # ... and surviving near-base power Mn >= 150k (or >= BC_KS_CLR_N live wave armies) keeps sieging
BC_KS_CLR_N = 3      # ... minimum live wave armies to keep sieging an undefended base
BC_KS_DOM_K = 1.15   # kitend skip: surviving near-base power Mn >= 1.15 * Da (and >= BC_KS_DOM_MN) dominates defenders
BC_KS_DOM_MN = 200000  # ... minimum near-base power Mn for dominance skip
BC_ANV_NL = 2        # anvil (Plan B): the strike window is open (Da under half its median for BC_WIN_T s: member.py) AND the leader keeps at
                     # most this many armies within its home radius. The window alone is not enough: killplan 132825 g1075 read Da 343k
                     # against a median 815k while `Larm` stayed 9 (a D reading dip, not an army away). A guess, no archive had a real absence


def heavy_demo_units():
    """Unit ids carrying `HeavyDemo_Trait` (directly or via `inherits`), data-derived from game_rows('unit')."""
    units = {u['id']: u for u in game_rows('unit', False)}
    out = set()
    for uid, u in units.items():
        x, seen_u = u, set()
        while x is not None and x['id'] not in seen_u:
            seen_u.add(x['id'])
            for te in x.get('traits') or []:
                if te.get('ref') == 'HeavyDemo_Trait':
                    out.add(uid)
            x = units.get(x.get('inherits'))
    return out


def _clear_maps(fb, cx, df, names):
    """Remove key `df` (dyn) from each global ObjectMap in `names`, reusing 2 registers (`mp`, `rm`)."""
    om_t = cx.t('haxe.ds.ObjectMap')
    mp, rm = fb.reg(om_t), fb.reg(cx.t('bool'))
    rm_fn = cx.fn('haxe.ds.ObjectMap.remove').findex.value
    for name in names:
        if name not in GLOBALS or GLOBALS[name][0]() is not cx.code:
            from crashlink.core import tIndex
            ti = tIndex()
            ti.value = om_t
            cx.code.global_types.append(ti)
            GLOBALS[name] = (weakref.ref(cx.code), len(cx.code.global_types) - 1)
        sk = _uid('crm')
        fb.op('GetGlobal', dst=mp, **{'global': GLOBALS[name][1]})
        fb.op('JNull', reg=mp, offset=sk)
        fb.op('Call2', dst=rm, fun=rm_fn, arg0=mp, arg1=df)
        fb.label(sk)


def _str_eq_any(fb, cx, s_reg, kinds, hit_lbl, i0, regs=None):
    """Jump to `hit_lbl` when String register `s_reg` matches any literal in `kinds`, reusing 5 scratch registers."""
    if regs is None:
        regs = (fb.reg(cx.t('bytes')), fb.reg(cx.t('i32')), fb.reg(cx.t('String')),
                fb.reg(cx.t('dyn')), fb.reg(cx.t('i32')))
    sb, sn, sr, sd, sc = regs
    alloc_fn = cx.fn('$String.__alloc__').findex.value
    cmp_fn = cx.fn('String.__compare').findex.value
    for k_ in kinds:
        fb.op('String', dst=sb, ptr=cx.s(k_))
        fb.op('Int', dst=sn, ptr=cx.code.add_i32(len(k_.encode('utf-16-le')) // 2).value)
        fb.op('Call2', dst=sr, fun=alloc_fn, arg0=sb, arg1=sn)
        fb.op('Mov', dst=sd, src=sr)
        fb.op('Call2', dst=sc, fun=cmp_fn, arg0=s_reg, arg1=sd)
        fb.op('JEq', a=sc, b=i0, offset=hit_lbl)
    return regs


def _kit_held(fb, b, cx, fac, mid, yes):
    """Jump to `yes` when faction `fac` holds mission `mid` complete and unused, or has it started (in preparation: it will be
    held within ~2 game days, killplan 134810 `ophold` started -> held in 62 s; the BC_KS_KIT_WAIT wait counts it). Both arrays
    are the manager's one shared static scratch array (getMissions): each is scanned at once, before the next call."""
    no = _uid('kh')
    mm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=mm, offset=no)
    mid_d = fb.dyn(fb.string(mid))
    i0 = b.const('i32', 0)
    i = fb.reg(cx.t('i32'))
    for fn, used in (('getCompleteMissions', True), ('getStartedMissions', False)):
        nx = _uid('kh')
        gf = cx.fn('logic.faction.MissionManager.' + fn)
        nul = fb.reg(cx.code.types[gf.type.value].definition.args[1].value)
        fb.op('Null', dst=nul)
        arr = b.call('logic.faction.MissionManager.' + fn, mm, nul)
        fb.op('JNull', reg=arr, offset=nx)
        fb.op('Mov', dst=i, src=i0)
        b.loop_head(nx + 'l')
        fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=nx)
        m = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'logic.faction.Mission')
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=m, offset=nx + 'l')
        mi = b.field(m, 'id')
        fb.op('JNull', reg=mi, offset=nx + 'l')
        fb.op('JNotEq', a=b.call('String.__compare', mi, mid_d), b=i0, offset=nx + 'l')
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
    fac_d, t_d = fb.dyn(fac), fb.dyn(t)
    kit_maps = []
    for mid, name in (('MDefenseSabotage', bks.KIT_BREACH), ('MGearSabotage', bks.KIT_SAB)):
        mp = _global_map(fb, b, cx, name)
        kit_maps.append(mp)
        yes, done = _uid('ksy'), _uid('ksd')
        _kit_held(fb, b, cx, fac, mid, yes)
        b.call('haxe.ds.ObjectMap.remove', mp, fac_d)
        fb.op('JAlways', offset=done)
        fb.label(yes)
        b.call('haxe.ds.ObjectMap.set', mp, fac_d, t_d)
        fb.label(done)
    kit, sab = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=kit, value=False)
    fb.op('Bool', dst=sab, value=False)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset='ks_kd')
    k, q = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    f_fresh = b.const('f64', BC_KS_FRESH)
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('ks_kl')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset='ks_kd')
    fx = b.call('hl.types.ArrayObj.getDyn', fs, k)
    fb.op('Incr', dst=k)
    for mp, reg in zip(kit_maps, (kit, sab)):
        nx = _uid('ksn')
        bks.same_base(fb, b, cx, fx, be, nx)  # a kit held for another base's campaign is not this go's
        pv = b.call('haxe.ds.ObjectMap.get', mp, fx)
        fb.op('JNull', reg=pv, offset=nx)
        fb.op('SafeCast', dst=q, src=pv)
        fb.op('Sub', dst=q, a=t, b=q)
        fb.op('JSGt', a=q, b=f_fresh, offset=nx)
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


def _emit_trade(fb, b, cx, helpers, fac, be, st, t, nph, kit, urg, zero, dda, mn, be_d):
    """Kit strike: the go ends on the measured trade instead of M / D (jumps `p_none` while the go goes on; ends in
    regroup through `p_set` once the trade has read bad BC_KS_BAD_T s). Wave armies gone = the most the coalition
    had in the campaign area this go (`bcspk`) minus those there now (members' `bcsw`, fresh); base life taken =
    B's life ratio at the strike commit (`bcsh0`) minus now. Bad: BC_KS_LOST_MIN gone and more than BC_KS_TRADE per 1%,
    unless defenders are cleared with a surviving siege force or near-base power Mn still dominates Da.
    Nothing before the strike commit. Log `bcamp` act kitend; the go then re-arms in place (kit held or urgent) or regroups."""
    fb.label('ks_tr')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), be_d), offset='p_none')
    h0v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KS_HP0), be_d)
    fb.op('JNull', reg=h0v, offset='p_none')
    h0, now, q, pk, lost = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('SafeCast', dst=h0, src=h0v)
    fb.op('Mov', dst=now, src=zero)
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
    bkp, bdm = _global_map(fb, b, cx, bks.KS_PEAK), _global_map(fb, b, cx, bks.KS_BAD)
    pv = b.call('haxe.ds.ObjectMap.get', bkp, be_d)
    fb.op('Mov', dst=pk, src=now)
    fb.op('JNull', reg=pv, offset='ks_ps')
    fb.op('SafeCast', dst=pk, src=pv)
    fb.op('JSGte', a=pk, b=now, offset='ks_pk')
    fb.op('Mov', dst=pk, src=now)
    fb.label('ks_ps')
    b.call('haxe.ds.ObjectMap.set', bkp, be_d, fb.dyn(pk))
    fb.label('ks_pk')
    fb.op('Sub', dst=lost, a=pk, b=now)
    fb.op('JSLt', a=lost, b=b.const('f64', BC_KS_LOST_MIN), offset='ks_good')
    dhp = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dhp, a=h0, b=b.call('ent.Entity.get_lifeRatio', be))
    fb.op('JSGte', a=dhp, b=zero, offset='ks_dp')
    fb.op('Mov', dst=dhp, src=zero)
    fb.label('ks_dp')
    fb.op('Mul', dst=q, a=dhp, b=b.const('f64', int(round(BC_KS_TRADE * 100))))
    fb.op('JSLte', a=lost, b=q, offset='ks_good')
    # Do not abort a winning fight or an undefended-base siege (focus.py clears defenders before hitting the base, so
    # early defender-fight losses leave dhp small): keep pounding & clear KS_BAD when defenders are wiped with a
    # surviving siege force, or while near-base power Mn still dominates remaining defenders Da.
    fb.op('Int', dst=k, ptr=cx.code.add_i32(int(round(BC_KS_DA_FLOOR * BC_KS_CLR_K))).value)
    fb.op('ToSFloat', dst=q, src=k)
    fb.op('JSGt', a=dda, b=q, offset='ks_dom')
    fb.op('Int', dst=k, ptr=cx.code.add_i32(BC_KS_CLR_MN).value)
    fb.op('ToSFloat', dst=q, src=k)
    fb.op('JSGte', a=mn, b=q, offset='ks_good')
    fb.op('Int', dst=k, ptr=cx.code.add_i32(BC_KS_CLR_N).value)
    fb.op('ToSFloat', dst=q, src=k)
    fb.op('JSGte', a=now, b=q, offset='ks_good')
    fb.label('ks_dom')
    fb.op('Int', dst=k, ptr=cx.code.add_i32(BC_KS_DOM_MN).value)
    fb.op('ToSFloat', dst=q, src=k)
    fb.op('JSLt', a=mn, b=q, offset='ks_chk')
    fb.op('Mul', dst=q, a=dda, b=b.const('f64', float(BC_KS_DOM_K)))
    fb.op('JSGte', a=mn, b=q, offset='ks_good')
    fb.label('ks_chk')
    bv = b.call('haxe.ds.ObjectMap.get', bdm, be_d)
    fb.op('JNotNull', reg=bv, offset='ks_bt')
    b.call('haxe.ds.ObjectMap.set', bdm, be_d, fb.dyn(t))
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
    b.call('haxe.ds.ObjectMap.remove', bdm, be_d)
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
    be_d = fb.dyn(be)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), be_d), offset='ss_ok')
    sh, st_, sq, hnow = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=hnow, src=b.call('ent.Entity.get_lifeRatio', be))
    bdh, bdt = _global_map(fb, b, cx, bks.KS_DMG_HP), _global_map(fb, b, cx, bks.KS_DMG_T)
    sv = b.call('haxe.ds.ObjectMap.get', bdh, be_d)
    fb.op('JNull', reg=sv, offset='ss_new')
    fb.op('SafeCast', dst=sh, src=sv)
    fb.op('Sub', dst=sq, a=sh, b=hnow)
    fb.op('JSGt', a=sq, b=b.const('f64', float(BC_KS_DROP)), offset='ss_new')  # damaged since the last reading: the clock restarts
    stv = b.call('haxe.ds.ObjectMap.get', bdt, be_d)
    fb.op('JNull', reg=stv, offset='ss_new')
    fb.op('SafeCast', dst=st_, src=stv)
    fb.op('Sub', dst=sq, a=t, b=st_)
    fb.op('JSLt', a=sq, b=b.const('f64', BC_KS_STALL), offset='ss_ok')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kspent'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('age', sq), ('hp%', hnow)])
    fb.op('Mov', dst=nph, src=b.const('i32', 2))
    fb.op('JAlways', offset='p_rearm')  # the go's own force test decides: go again, or muster
    fb.label('ss_new')
    b.call('haxe.ds.ObjectMap.set', bdh, be_d, fb.dyn(hnow))
    b.call('haxe.ds.ObjectMap.set', bdt, be_d, fb.dyn(t))
    fb.label('ss_ok')


def _emit_fightbad(fb, b, cx, helpers, fac, be, st, t, nph, be_d):
    """The go ends in regroup while a committed strike's march fight of this base's campaign reads a bad trade (heal/retreat.py
    `_march_trade`: the stack lost MARCH_TRADE_LOSS of its power, more than the enemy and the base's damage pay back; map `mbbad`
    faction -> the last pass that read bad). Requires active STRIKE on `be` so en-route waves before strike commit are never aborted
    by `kfbad`. Any member of the base's campaign, a stamp from this go (>= its go time) not older than MARCH_BAD_T s. Falls through
    otherwise. Log `bcamp` act `kfbad` (the stamp's age)."""
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), be_d), offset='fb_ok')
    gv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO), be_d)
    fb.op('JNull', reg=gv, offset='fb_ok')
    gt, q, tq = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('SafeCast', dst=gt, src=gv)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset='fb_ok')
    m_mb = _global_map(fb, b, cx, 'mbbad')
    i0 = b.const('i32', 0)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=i0)
    b.loop_head('fb_l')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset='fb_ok')
    fx = b.call('hl.types.ArrayObj.getDyn', fs, k)
    fb.op('Incr', dst=k)
    bks.same_base(fb, b, cx, fx, be, 'fb_l')
    tv = b.call('haxe.ds.ObjectMap.get', m_mb, fx)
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
    fb.op('Mov', dst=gk, src=i0)
    gapm = _global_map(fb, b, cx, bks.GO_APPR)
    b.loop_head('fb_g')
    fb.op('JSGte', a=gk, b=b.field(fs, 'length'), offset='fb_rg')
    gx = b.call('hl.types.ArrayObj.getDyn', fs, gk)
    fb.op('Incr', dst=gk)
    bks.same_base(fb, b, cx, gx, be, 'fb_g')
    gxb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, GO_APPR_B), gx)
    fb.op('JNull', reg=gxb, offset='fb_gb')
    fb.op('JNotEq', a=gxb, b=be_d, offset='fb_g')
    fb.label('fb_gb')
    gav = b.call('haxe.ds.ObjectMap.get', gapm, gx)
    fb.op('JNull', reg=gav, offset='fb_g')
    fb.op('SafeCast', dst=tq, src=gav)
    fb.op('JSLt', a=tq, b=gt, offset='fb_g')  # has not sent an army in this go
    gbv = b.call('haxe.ds.ObjectMap.get', m_mb, gx)
    fb.op('JNull', reg=gbv, offset='fb_kp')
    fb.op('SafeCast', dst=tq, src=gbv)
    fb.op('JSLt', a=tq, b=gt, offset='fb_kp')  # no stamp of this go: a stack that still marches
    fb.op('JAlways', offset='fb_g')
    fb.label('fb_kp')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kfbad'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('age', q), ('keep', b.const('i32', 1))])
    fb.op('JAlways', offset='fb_ok')
    fb.label('fb_rg')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kfbad'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('age', q), ('keep', i0)])
    fb.op('Mov', dst=nph, src=b.const('i32', 3))
    fb.op('JAlways', offset='p_set')
    fb.label('fb_ok')


def _emit_phase(c):
    """The shared phase machine per base B (attrition / muster / go / regroup) and its change log."""
    (b, be, cx, dd, fac, fb, helpers, ld, mc, mm_, mn, pm, pmo, po, pp, q, st, t, zero,) = _take(c, 'b be cx dd fac fb helpers ld mc mm_ mn pm pmo po pp q st t zero')
    # kit wait release (`kit_gate`): relo = this pass lets the muster free the armies beyond relq (this member's share of the go bar)
    relo, relq = fb.reg(cx.t('bool')), fb.reg(cx.t('f64'))
    gmc = fb.reg(cx.t('i32'))  # 1 when this pass's muster -> go change rests on Mc (map `bcgmc`, gobasis.py); the anvil, the fallback and a re-arm leave 0
    i0_0 = b.const('i32', 0)
    be_d0 = fb.dyn(be)
    fb.op('Mov', dst=gmc, src=i0_0)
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
    fb.op('Mov', dst=ph, src=i0_0)
    pv = b.call('haxe.ds.ObjectMap.get', bcp, be_d0)
    fb.op('JNull', reg=pv, offset='ph_n')
    fb.op('SafeCast', dst=ph, src=pv)
    fb.label('ph_n')
    since = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=since, src=t)
    sv = b.call('haxe.ds.ObjectMap.get', bcpt, be_d0)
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
    snq = _age(fb, b, cx, bcseen, be_d0, t, 'seen_ok')
    fb.op('JSLte', a=snq, b=b.const('f64', BC_STALE), offset='seen_ok')
    # one row (`why paused`, `age` s since the last pass); the first member to see the gap logs, the others read the phase /
    # clocks it kept. Attrition has no clock: nothing to pause, no row
    fb.op('JEq', a=ph, b=i0_0, offset='seen_ok')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'phase'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('from', fb.dyn(ph)),
                                          ('to', fb.dyn(ph)), ('why', 'paused'), ('age', snq)])
    fb.op('JNotEq', a=ph, b=b.const('i32', 2), offset='st_fz')
    fb.op('Bool', dst=gone, value=True)
    fb.op('JAlways', offset='seen_ok')
    fb.label('st_fz')
    fb.op('Add', dst=since, a=since, b=snq)
    b.call('haxe.ds.ObjectMap.set', bcpt, be_d0, fb.dyn(since))
    fb.label('seen_ok')
    b.call('haxe.ds.ObjectMap.set', bcseen, be_d0, fb.dyn(t))
    el = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=el, a=t, b=since)
    fb.op('Mov', dst=nph, src=ph)
    thr = fb.reg(cx.t('f64'))
    # the bars: urgent (the leader's ETA <= BC_URG_ETA) or normal
    kpot, kkill, kout = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    urg = fb.reg(cx.t('bool'))
    fb.label('bar_init')
    fac_db, ld_db = fb.dyn(fac), fb.dyn(ld)
    f_kp_u, f_kk_u = b.const('f64', float(BC_POT_URG)), b.const('f64', float(BC_KILL_URG))
    # Raw enabled victory routes (`ROUTES_RAW`, bkill.py before all-on fallback; 0 = Domination-only, bit 1 = Hegemony).
    # Absent (standalone unit tests without bkill tick) defaults to 7 (all routes enabled).
    rraw = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rraw, src=b.const('i32', 7))
    fb.op('JNull', reg=st, offset='rr_ok')
    rr_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), fb.dyn(st))
    fb.op('JNull', reg=rr_v, offset='rr_ok')
    fb.op('SafeCast', dst=rraw, src=rr_v)
    fb.label('rr_ok')
    fb.op('Bool', dst=urg, value=False)
    fb.op('Mov', dst=kpot, src=b.const('f64', float(BC_POT)))
    fb.op('Mov', dst=kkill, src=b.const('f64', float(BC_KILL)))
    fb.op('JEq', a=rraw, b=i0_0, offset='urg_d')  # domination-only: never lower bars from synthetic fallback ETA
    uev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_ETA), ld_db)
    fb.op('JNull', reg=uev, offset='urg_d')
    uq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=uq, src=uev)
    fb.op('JSGt', a=uq, b=b.const('f64', BC_URG_ETA), offset='urg_d')
    fb.op('Bool', dst=urg, value=True)
    fb.op('Mov', dst=kpot, src=f_kp_u)
    fb.op('Mov', dst=kkill, src=f_kk_u)
    fb.label('urg_d')
    # a leader in the late hegemony race (>= BC_LATE_H) takes the same bars whatever its ETA says, but stays `urg` false: the kit wait and the
    # trade re-arm keep their own rule (the urgency of the last BC_URG_ETA days). Only when Hegemony victory is actually enabled (bit 1 of ROUTES_RAW).
    late, lh_d = fb.reg(cx.t('bool')), _uid('lh')
    fb.op('Bool', dst=late, value=False)
    rraw_h = fb.reg(cx.t('i32'))
    i2_r = b.const('i32', 2)
    fb.op('SDiv', dst=rraw_h, a=rraw, b=i2_r)
    fb.op('Mul', dst=rraw_h, a=rraw_h, b=i2_r)
    fb.op('JEq', a=rraw_h, b=rraw, offset=lh_d)  # bit 1 (Hegemony) clear: skip late-hegemony urgency
    fb.op('JSLt', a=b.call('ent.Faction.getResource', ld, b.const('i32', 7)), b=b.const('f64', BC_LATE_H), offset=lh_d)
    fb.op('Bool', dst=late, value=True)
    fb.op('Mov', dst=kpot, src=f_kp_u)
    fb.op('Mov', dst=kkill, src=f_kk_u)
    fb.label(lh_d)
    # solo detection: zero meaningful coalition partner force posted (pp <= po * BC_SOLO_RATIO).
    # Coalition campaigns (pp > po * BC_SOLO_RATIO) keep the exact coalition bars above untouched.
    # Posted to map `bcsol` (fac -> bool) so kit_gate, p1b and muster._ff_power read it safely (absent = False).
    solo, sol_b = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=solo, value=False)
    fb.op('Mul', dst=thr, a=po, b=b.const('f64', float(BC_SOLO_RATIO)))
    fb.op('JSGt', a=pp, b=thr, offset='solo_d')
    fb.op('Bool', dst=solo, value=True)
    fb.op('Mov', dst=kpot, src=b.const('f64', float(BC_POT_SOLO)))
    fb.op('Mov', dst=kkill, src=b.const('f64', float(BC_KILL_SOLO)))
    fb.op('JTrue', cond=urg, offset='solo_u')
    fb.op('JFalse', cond=late, offset='solo_d')
    fb.label('solo_u')
    fb.op('Mov', dst=kpot, src=b.const('f64', float(BC_POT_SOLO_URG)))
    fb.op('Mov', dst=kkill, src=b.const('f64', float(BC_KILL_SOLO_URG)))
    fb.label('solo_d')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'bcsol'), fac_db, fb.dyn(solo))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'bcsmc'), fac_db, fb.dyn(mc))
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
    # non-urgent solo applies a CP-maturity or data-derived siege_k floor (x sqrt(hp)) instead of a flat 580k/540k bar
    pot_bar, kill_bar, out_bar = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mul', dst=pot_bar, a=dda, b=kpot)
    fb.op('Mul', dst=kill_bar, a=dda, b=kkill)
    fb.op('Mul', dst=out_bar, a=dda, b=kout)
    solo_flr, cp_mat = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    flr_p, flr_k, siege_k = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Bool', dst=solo_flr, value=False)
    fb.op('Bool', dst=cp_mat, value=False)
    fb.op('Mov', dst=flr_p, src=zero)
    fb.op('Mov', dst=flr_k, src=zero)
    fb.op('Mov', dst=siege_k, src=b.const('f64', 1))
    fb.op('JFalse', cond=solo, offset='sf_d')
    fb.op('JTrue', cond=urg, offset='sf_urg')
    fb.op('JEq', a=rraw, b=i0_0, offset='sf_on')  # domination-only: synthetic REAL_ETA never bypasses solo floor
    sfev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), ld_db)
    fb.op('JNull', reg=sfev, offset='sf_on')
    fb.op('SafeCast', dst=thr, src=sfev)
    fb.op('JSLte', a=thr, b=zero, offset='sf_on')
    fb.op('JSLte', a=thr, b=b.const('f64', BC_SOLO_URG_ETA), offset='sf_urg')
    fb.op('JAlways', offset='sf_on')
    fb.label('sf_urg')
    # urgent solo still runs leaner than CP-maturity / siege_k and keeps solo_flr=False for 0 s kit-gate bypass,
    # but keeps a hard minimum gun floor (BC_SOLO_HARD_MIN * BC_SOLO_URG_MIN_K * bsc) so 1 unit never musters/launches
    fb.op('Mul', dst=flr_p, a=b.const('f64', float(BC_SOLO_HARD_MIN * BC_SOLO_URG_MIN_K)), b=bsc)
    fb.op('Mov', dst=flr_k, src=flr_p)
    fb.op('JAlways', offset='sf_ap')
    fb.label('sf_on')
    fb.op('Bool', dst=solo_flr, value=True)
    # data-derived siege_k from ready struct_amp_units() + HeavyDemo_Trait units + MDefenseSabotage kit
    amp_kinds, demo_kinds = sorted(struct_amp_units()), sorted(heavy_demo_units())
    if amp_kinds or demo_kinds:
        i0_s = b.const('i32', 0)
        amp_cnt, demo_cnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
        fb.op('Mov', dst=amp_cnt, src=i0_s)
        fb.op('Mov', dst=demo_cnt, src=i0_s)
        sfmy, sflen = _my_armies(fb, b, fac, 'sf_ad')
        sfi = fb.reg(cx.t('i32'))
        sfa = _army_loop(fb, b, sfmy, sflen, sfi, 'sf_al', 'sf_ad')
        fb.op('JNotNull', reg=b.field(sfa, 'harvestComponent'), offset='sf_al')
        fb.op('JFalse', cond=b.call('ent.Unit.hasControl', sfa), offset='sf_al')
        fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', sfa), b=b.const('f64', float(BC_DEP_LIFE)), offset='sf_al')
        sfk = b.cast(fb.get(sfa, 'kind'), 'String')
        fb.op('JNull', reg=sfk, offset='sf_al')
        sregs = None
        if amp_kinds:
            sregs = _str_eq_any(fb, cx, sfk, amp_kinds, 'sf_ah', i0_s, sregs)
            fb.op('JAlways', offset='sf_dm')
            fb.label('sf_ah')
            fb.op('Incr', dst=amp_cnt)
        fb.label('sf_dm')
        if demo_kinds:
            _str_eq_any(fb, cx, sfk, demo_kinds, 'sf_dh', i0_s, sregs)
            fb.op('JAlways', offset='sf_al')
            fb.label('sf_dh')
            fb.op('Incr', dst=demo_cnt)
        fb.op('JAlways', offset='sf_al')
        fb.label('sf_ad')
        if amp_kinds:
            fb.op('JSLt', a=amp_cnt, b=b.const('i32', BC_SOLO_AMP_MIN), offset='sf_na')
            fb.op('Mul', dst=siege_k, a=siege_k, b=b.const('f64', float(BC_SOLO_AMP_K)))
            fb.label('sf_na')
        if demo_kinds:
            c_dmax = b.const('i32', BC_SOLO_DEMO_MAX)
            fb.op('JSLte', a=demo_cnt, b=i0_s, offset='sf_nd')
            fb.op('JSLte', a=demo_cnt, b=c_dmax, offset='sf_dc')
            fb.op('Mov', dst=demo_cnt, src=c_dmax)
            fb.label('sf_dc')
            fb.op('ToSFloat', dst=thr, src=demo_cnt)
            fb.op('Mul', dst=thr, a=thr, b=b.const('f64', float(BC_SOLO_DEMO_STEP)))
            fb.op('Add', dst=siege_k, a=siege_k, b=thr)
            fb.label('sf_nd')
    fb.op('JFalse', cond=kit, offset='sf_nk')
    fb.op('Mul', dst=siege_k, a=siege_k, b=b.const('f64', float(BC_SOLO_KIT_K)))
    fb.label('sf_nk')
    # CP maturity: cp_cap >= 55, (cp_cap - cp_free) / cp_cap >= 0.85, and pmo >= 0.75 * po
    f_rk = b.const('f64', float(BC_SOLO_REACH_K))
    fb.op('JSLte', a=po, b=zero, offset='sf_cm')
    c_cp = b.const('i32', RES_CP)
    cp_cap = b.call('ent.Faction.getCachedResProd', fac, c_cp)
    fb.op('JSLt', a=cp_cap, b=b.const('f64', BC_SOLO_CP_MIN), offset='sf_cm')
    cp_free = b.call('ent.Faction.getCachedResNetProd', fac, c_cp)
    fb.op('Sub', dst=q, a=cp_cap, b=cp_free)
    fb.op('Mul', dst=thr, a=cp_cap, b=b.const('f64', float(BC_SOLO_CP_UTIL)))
    fb.op('JSLt', a=q, b=thr, offset='sf_cm')
    fb.op('Mul', dst=thr, a=po, b=f_rk)
    fb.op('JSLt', a=pmo, b=thr, offset='sf_cm')
    fb.op('Bool', dst=cp_mat, value=True)
    fb.label('sf_cm')
    # effective solo gun floor: CP-mature uses hard min + 0.75 * pmo staging floor and caps non-urgent kpot/kkill at
    # BC_POT_SOLO_MAT / BC_KILL_SOLO_MAT (x sqrt(hp)); else siege_k-scaled floor (>= hard min)
    fb.op('Mul', dst=q, a=b.const('f64', BC_SOLO_HARD_MIN), b=bsc)
    fb.op('JFalse', cond=cp_mat, offset='sf_sk')
    fb.op('Mul', dst=thr, a=b.const('f64', float(BC_POT_SOLO_MAT)), b=bsc)
    fb.op('JSLte', a=kpot, b=thr, offset='sf_mp')
    fb.op('Mov', dst=kpot, src=thr)
    fb.op('Mul', dst=pot_bar, a=dda, b=kpot)
    fb.label('sf_mp')
    fb.op('Mul', dst=thr, a=b.const('f64', float(BC_KILL_SOLO_MAT)), b=bsc)
    fb.op('JSLte', a=kkill, b=thr, offset='sf_mk')
    fb.op('Mov', dst=kkill, src=thr)
    fb.op('Mul', dst=kill_bar, a=dda, b=kkill)
    fb.label('sf_mk')
    fb.op('Mov', dst=flr_p, src=q)
    fb.op('Mul', dst=flr_k, a=pmo, b=f_rk)
    fb.op('JSGte', a=flr_k, b=q, offset='sf_ap')
    fb.op('Mov', dst=flr_k, src=q)
    fb.op('JAlways', offset='sf_ap')
    fb.label('sf_sk')
    fb.op('SDiv', dst=flr_p, a=b.const('f64', BC_SOLO_GUN_BASE), b=siege_k)
    fb.op('Mul', dst=flr_p, a=flr_p, b=bsc)
    fb.op('JSGte', a=flr_p, b=q, offset='sf_s2')
    fb.op('Mov', dst=flr_p, src=q)
    fb.label('sf_s2')
    fb.op('SDiv', dst=flr_k, a=b.const('f64', BC_SOLO_MIN_KILL), b=siege_k)
    fb.op('Mul', dst=flr_k, a=flr_k, b=bsc)
    fb.op('JSGte', a=flr_k, b=q, offset='sf_ap')
    fb.op('Mov', dst=flr_k, src=q)
    fb.label('sf_ap')
    fb.op('JSGte', a=pot_bar, b=flr_p, offset='sf_k')
    fb.op('Mov', dst=pot_bar, src=flr_p)
    fb.label('sf_k')
    fb.op('JSGte', a=kill_bar, b=flr_k, offset='sf_o')
    fb.op('Mov', dst=kill_bar, src=flr_k)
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
    # Active phase-2 assaults (including any committed strike) already exit above; stale STRIKE from a prior assault
    # must never suppress spare-army release during muster (phase 1) or regroup (phase 3).
    fb.op('JSLte', a=pm, b=zero, offset='sp_d')
    fb.op('JSLte', a=pmo, b=zero, offset='sp_d')
    fb.op('JSLte', a=dd, b=zero, offset='sp_d')
    fb.op('Mul', dst=spq, a=dda, b=b.const('f64', float(BC_KILL * BC_SPARE_K)))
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
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PRESS_CUT), fac_db), offset='sp_pk')
    spg, spr, spe = (fb.reg(cx.t('f64')) for _ in range(3))
    sptn = fb.reg(cx.t('i32'))  # 1 = the villages' share is a posted target's need
    fb.op('Mov', dst=sptn, src=i0_0)
    fb.op('Mov', dst=spg, src=kill_bar)  # the go bar, as the slow-muster release below reads it
    fb.op('Mov', dst=spr, src=zero)
    sppn = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spn'), fac_db)
    fb.op('JNull', reg=sppn, offset='sp_pr')  # no leader village the coalition reaches: nothing is held back
    spv_s = fb.reg(cx.t('ent.Structure'))
    spve = fb.reg(cx.t('ent.Entity'))
    spvb = fb.reg(cx.t('bool'))
    sppv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spv'), fac_db)
    fb.op('JNull', reg=sppv, offset='sp_pu')  # no target posted: verify a supply-reachable leader village exists
    sppf = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spf'), fac_db)
    fb.op('JNull', reg=sppf, offset='sp_pr')
    fb.op('JNotEq', a=b.cast(sppf, 'ent.Faction'), b=ld, offset='sp_pr')  # a target of another owner: not the leader's village
    fb.op('SafeCast', dst=spv_s, src=sppv)
    fb.op('Mov', dst=spve, src=spv_s)
    fb.op('Call1', dst=spvb, fun=cx.fn('ent.Entity.isDead').findex.value, arg0=spve)
    fb.op('JTrue', cond=spvb, offset='sp_pr')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', spve), b=ld, offset='sp_pr')
    fb.op('Call2', dst=spvb, fun=cx.fn('ent.Entity.canBeAttacked').findex.value, arg0=spve, arg1=fac)
    fb.op('JFalse', cond=spvb, offset='sp_pr')
    fb.op('SafeCast', dst=spr, src=sppn)
    fb.op('Mov', dst=sptn, src=b.const('i32', 1))
    fb.op('JAlways', offset='sp_pr')
    fb.label('sp_pu')
    # No posted target (`spv` null): reserve `spn` only when `ld` actually has a live, attackable, unbesieged
    # village in supply range (`AIMilitary.isInSupplyRange`), never for unreachable villages.
    spvs = b.cast(fb.get(ld, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=spvs, offset='sp_pr')
    spvn = b.field(spvs, 'length')
    spi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=spi, src=i0_0)
    b.loop_head('sp_vl')
    fb.op('JSGte', a=spi, b=spvn, offset='sp_pr')
    fb.op('SafeCast', dst=spv_s, src=b.call('hl.types.ArrayObj.getDyn', spvs, spi))
    fb.op('Incr', dst=spi)
    fb.op('JNull', reg=spv_s, offset='sp_vl')
    fb.op('Call1', dst=spvb, fun=cx.fn('ent.Structure.get_isMainBase').findex.value, arg0=spv_s)
    fb.op('JTrue', cond=spvb, offset='sp_vl')
    spv_sg = b.field(spv_s, 'siege')
    fb.op('JNull', reg=spv_sg, offset='sp_vl')
    fb.op('JNotNull', reg=b.field(spv_sg, 'besiegingFaction'), offset='sp_vl')
    fb.op('Mov', dst=spve, src=spv_s)
    fb.op('Call1', dst=spvb, fun=cx.fn('ent.Entity.isDead').findex.value, arg0=spve)
    fb.op('JTrue', cond=spvb, offset='sp_vl')
    fb.op('Call2', dst=spvb, fun=cx.fn('ent.Entity.canBeAttacked').findex.value, arg0=spve, arg1=fac)
    fb.op('JFalse', cond=spvb, offset='sp_vl')
    fb.op('Call2', dst=spvb, fun=cx.fn('logic.ai.AIMilitary.isInSupplyRange').findex.value, arg0=0, arg1=spve)
    fb.op('JFalse', cond=spvb, offset='sp_vl')
    fb.op('SafeCast', dst=spr, src=sppn)
    fb.label('sp_pr')
    fb.op('Sub', dst=spe, a=pm, b=spr)
    fb.op('JSLte', a=spe, b=spg, offset='sp_pb')
    fb.op('Mov', dst=spe, src=spg)
    fb.label('sp_pb')
    fb.op('JSGte', a=spe, b=zero, offset='sp_pq')
    fb.op('Mov', dst=spe, src=zero)
    fb.label('sp_pq')
    fb.op('Mul', dst=spq, a=spe, b=b.const('f64', float(BC_PRESS_SPARE_K)))
    fb.op('Mul', dst=spq, a=spq, b=pmo)
    fb.op('SDiv', dst=spq, a=spq, b=pm)
    # the press state, one row per 30 s and member: the pool, the go bar, the villages' share and the base's quota (`bcpc` is a map)
    _throttle(fb, b, cx, 'bcpcl', fac_db, 30, 'sp_pk')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'press'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('ph', fb.dyn(ph)), ('pm', pm), ('bar', spg), ('rv', spr), ('tn', fb.dyn(sptn)), ('rq', spq)])
    fb.label('sp_pk')
    # a `press` response (victory.py: the whole kill does not fit the leader's finish; map PRESS_CUT) holds the muster only while the go can
    # still land: KILL_FIT less now = the seconds left before the next strike would not land (the leader's finish less the strike's own days),
    # against the time this muster needs to reach the go bar at the rate it gained so far (M / elapsed: an upper bound of the rate, so the
    # release errs toward keeping the base attack) plus the ring's lead (BC_KS_LEAD: the walk to the first damage). Past it the muster is
    # not a base attack, it only keeps the armies off the leader's villages: the share is 0, every free army spare (as in the regroup).
    # killplan 20261218-140258: the muster of all three members reached the go bar in 65-100 s against ~240 s left, so it was kept
    fac_dp = fb.dyn(fac)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PRESS_CUT), fac_dp), offset='sp_pn')
    spk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KILL_FIT), fac_dp)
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
    fac_dr = fb.dyn(fac)
    # the campaign's reach map (docs/AI-POLICY.md "Campaign reach"): the reachable power's share of the entry bar, posted every
    # pass; REACH_S = since when it has read under 1 while the campaign sat in attrition (victory.py judges a kill on it)
    fb.op('JSLte', a=dd, b=zero, offset='rr_d')
    rrq = fb.reg(cx.t('f64'))
    fb.op('JSLte', a=pot_bar, b=zero, offset='rr_d')
    fb.op('SDiv', dst=rrq, a=pm, b=pot_bar)
    # a gap in the posts (level 1 runs no pass, or the plan lapsed) ends the old shortfall: the clock restarts with the campaign
    rrt_m, rrs = _global_map(fb, b, cx, bks.REACH_T), _global_map(fb, b, cx, bks.REACH_S)
    t_dp = fb.dyn(t)
    rgv = b.call('haxe.ds.ObjectMap.get', rrt_m, fac_dr)
    fb.op('JNull', reg=rgv, offset='rr_gp')
    rgq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rgq, src=rgv)
    fb.op('Sub', dst=rgq, a=t, b=rgq)
    fb.op('JSLte', a=rgq, b=b.const('f64', bks.REACH_FRESH), offset='rr_gk')
    fb.label('rr_gp')
    b.call('haxe.ds.ObjectMap.remove', rrs, fac_dr)
    fb.label('rr_gk')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.REACH), fac_dr, fb.dyn(rrq))
    b.call('haxe.ds.ObjectMap.set', rrt_m, fac_dr, t_dp)
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset='rr_clr')
    fb.op('JSGte', a=rrq, b=b.const('f64', 1), offset='rr_clr')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', rrs, fac_dr), offset='rr_d')
    b.call('haxe.ds.ObjectMap.set', rrs, fac_dr, t_dp)
    fb.op('JAlways', offset='rr_d')
    fb.label('rr_clr')
    b.call('haxe.ds.ObjectMap.remove', rrs, fac_dr)
    fb.label('rr_d')
    # the anvil (Plan B, docs/AI-POLICY.md "Anvil"): this member's strike window is open and the leader's home army is gone:
    # the go does not wait for the kit nor for the change's hold (the window is shorter than either)
    anv = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=anv, value=False)
    anq = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=anq, src=b.const('i32', -1))  # -1 = no reading (the anvil row only logs with anv, which needs one)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.WIN_OPEN), fac_dr), offset='an_d')
    anv_nl = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.WIN_NL), fac_dr)
    fb.op('JNull', reg=anv_nl, offset='an_d')
    fb.op('SafeCast', dst=anq, src=anv_nl)
    fb.op('JSGt', a=anq, b=b.const('i32', BC_ANV_NL), offset='an_d')
    fb.op('Bool', dst=anv, value=True)
    fb.label('an_d')
    kg_b = fb.reg(cx.t('bool'))  # False: `p1g` -> `p1g_ok`, True: `p1b` -> `p1b_ok` (one shared `kg_in` block)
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
    f_mmax1 = b.const('f64', BC_MUSTER_MAX)
    rch = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rch, src=mm_)
    fb.op('JSGte', a=mm_, b=pm, offset='p1r')
    fb.op('Mov', dst=rch, src=pm)
    fb.label('p1r')
    # no defense reading: no bar can be read, the time exit still runs (back to attrition after BC_MUSTER_MAX s)
    fb.op('JSGt', a=dd, b=zero, offset='p1d')
    fb.op('JSLt', a=el, b=f_mmax1, offset='p_none')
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
    fb.op('Mul', dst=thr, a=dda, b=b.const('f64', float(BC_GO_NEAR)))
    fb.op('Mul', dst=thr, a=thr, b=bsc)  # scaled with the base's life like the go bar (kkill): a nearly dead base needs no ring's worth near
    fb.op('JFalse', cond=solo, offset='p1n1_t')
    fb.op('Mul', dst=q, a=kill_bar, b=b.const('f64', float(BC_SOLO_NEAR_KILL_K)))
    fb.op('Mul', dst=siege_k, a=pmo, b=b.const('f64', float(BC_SOLO_NEAR_PMO_K)))
    fb.op('JSLte', a=q, b=siege_k, offset='p1n1_m')
    fb.op('Mov', dst=q, src=siege_k)
    fb.label('p1n1_m')
    fb.op('JSGte', a=thr, b=q, offset='p1n1_t')
    fb.op('Mov', dst=thr, src=q)
    fb.label('p1n1_t')
    fb.op('JSLt', a=mcl1, b=thr, offset='p1b')
    # ... and the go leaves as one stack: the coalition's mustered power (`mc`, every member's gated armies inside its staging circle) holds
    # the go bar itself. The reach above counts armies still on their way to the circle (Pm), a go on it sent the circle's part first and the
    # rest in columns that met the defenders apart (killplan 20261218-091121 go 1: Pm 1.32M, M 618k; go 2: M 1.12M one pass, 481k the next);
    # the armies are mustered on our own ground meanwhile (no drain, healing), which waiting on the enemy's is not. A muster whose reach never
    # walks in goes at the old test (reach + the ring's worth in the circle) after BC_MUSTER_MAX, as the even-fight test below does
    fb.op('JTrue', cond=anv, offset='p1g')  # the anvil's window is shorter than any wait
    fb.op('JSGte', a=mc, b=kill_bar, offset='p1m')
    fb.op('JSLt', a=el, b=f_mmax1, offset='p_none')
    fb.op('JAlways', offset='p1g')
    fb.label('p1m')
    fb.op('Mov', dst=gmc, src=b.const('i32', 1))
    fb.label('p1g')
    fb.op('Bool', dst=kg_b, value=False)
    fb.op('JAlways', offset='kg_in')
    fb.label('p1g_ok')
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
    fb.op('Mul', dst=thr, a=dd, b=b.const('f64', float(BC_EVEN)))  # coalition: D with the guns (parity with army alone loses to them)
    fb.op('JFalse', cond=solo, offset='p1b_t')
    fb.op('Mul', dst=thr, a=dda, b=b.const('f64', float(BC_EVEN_SOLO)))  # solo: 1.05 * Da (never times out against 600k guns)
    fb.op('Mul', dst=thr, a=thr, b=bsc)
    fb.op('JSGte', a=thr, b=flr_k, offset='p1b_t')
    fb.op('Mov', dst=thr, src=flr_k)
    fb.label('p1b_t')
    fb.op('JSLt', a=mcl2, b=thr, offset='p1c')
    fb.op('Bool', dst=kg_b, value=True)
    fb.op('JAlways', offset='kg_in')
    fb.label('p1b_ok')
    fb.op('Mov', dst=nph, src=b.const('i32', 2))
    fb.op('JAlways', offset='p_set')
    # Shared kit strike gate (entered from `p1g` with `kg_b == False` and `p1b` with `kg_b == True`): a go starts only
    # with Defense Breaches held by a member (or urgent, or BC_KS_KIT_WAIT s of muster; BC_KS_NOPREP s while no Landsraad 2
    # member can pay Defense Breaches within the wait left: `keta` + elapsed > BC_KS_KIT_WAIT); else the muster stays (`p_none`).
    fb.label('kg_in')
    be_dk, fac_dk, t_dk = fb.dyn(be), fb.dyn(fac), fb.dyn(t)
    m_kto = _global_map(fb, b, cx, bks.KIT_TO)
    # no go in the base's regen / +10 armor window (Landsraad SpacingGuildRessources, up to 20 days): the muster stays
    # (or falls back to attrition on its own timer) instead of sending a wave at the 1-damage floor (log `kwindow`)
    kwr = _base_atb(fb, b, cx, be, BC_ATB_REGEN)
    fb.op('JSLte', a=kwr, b=zero, offset='kg_nw')
    _throttle(fb, b, cx, 'bckwm', fac_dk, 30, 'p_none')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kwindow'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('el', el),
                                          ('resregen', kwr), ('M', mm_), ('D', dd)])
    fb.op('JAlways', offset='p_none')
    fb.label('kg_nw')
    # a damaged base (no regen) is followed up at once: the kit was spent on the first strike and a second one is no reason to
    # hold the muster (killplan 590cda3d: hp 29, 555 s of `kitwait` with M 1.6M against Da 0.7M)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', be), b=b.const('f64', float(BC_DMG_LIFE)), offset='kg_ok')
    # a wait that ran out stays out for this muster (map `bckto`): the Landsraad 2 post flickered false for one pass at el 180,
    # the timeout row came, and the next pass read `kitwait` again with the lim back at BC_KS_KIT_WAIT
    tov = b.call('haxe.ds.ObjectMap.get', m_kto, be_dk)
    fb.op('JNull', reg=tov, offset='kg_nt')
    tq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=tq, src=tov)
    fb.op('JSGte', a=tq, b=since, offset='kg_ok')
    fb.label('kg_nt')
    fb.op('JTrue', cond=anv, offset='kg_ok')
    fb.op('JTrue', cond=kit, offset='kg_ok')
    fb.op('JTrue', cond=urg, offset='kg_ok')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KIT_WANT), be_dk, t_dk)  # strike due: preparer buys kit now
    # Cap unstarted kitwait (!kit): record first wait in this muster (`bckws`, reset if < since);
    # lim = min(ws_el + BC_KS_WAIT_MAX, max(BC_KS_UNSTART_EL, ws_el + BC_KS_WAIT_LATE)).
    m_kws = _global_map(fb, b, cx, 'bckws')
    lim, kw_ = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=kw_, src=t)
    wsv = b.call('haxe.ds.ObjectMap.get', m_kws, be_dk)
    fb.op('JNull', reg=wsv, offset='kg_ws')
    fb.op('SafeCast', dst=kw_, src=wsv)
    fb.op('JSGte', a=kw_, b=since, offset='kg_wo')
    fb.label('kg_ws')
    fb.op('Mov', dst=kw_, src=t)
    b.call('haxe.ds.ObjectMap.set', m_kws, be_dk, t_dk)
    fb.label('kg_wo')
    fb.op('Sub', dst=kw_, a=kw_, b=since)
    f_uel, f_wmx = b.const('f64', BC_KS_UNSTART_EL), b.const('f64', BC_KS_WAIT_MAX)
    fb.op('Add', dst=lim, a=kw_, b=b.const('f64', BC_KS_WAIT_LATE))
    fb.op('JSGte', a=lim, b=f_uel, offset='kg_wm')
    fb.op('Mov', dst=lim, src=f_uel)
    fb.label('kg_wm')
    fb.op('Add', dst=kw_, a=kw_, b=f_wmx)
    fb.op('JSLte', a=lim, b=kw_, offset='kg_wc')
    fb.op('Mov', dst=lim, src=kw_)
    fb.label('kg_wc')
    fb.op('JSGte', a=el, b=lim, offset='kg_to')
    fb.op('Add', dst=kw_, a=keta, b=el)
    # solo (!kit): bypass immediately if urgent (!solo_flr) or infeasible (keta < 0 or keta + el > lim);
    # non-urgent solo with feasible keta waits up to lim (bounded by KILL_FIT and kittimeout).
    ksv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsol'), fac_dk)
    fb.op('JNull', reg=ksv, offset='kg_cs')
    fb.op('SafeCast', dst=sol_b, src=ksv)
    fb.op('JFalse', cond=sol_b, offset='kg_cs')
    fb.op('JFalse', cond=solo_flr, offset='kg_ok')
    fb.op('JSLt', a=keta, b=zero, offset='kg_ok')
    fb.op('JSGt', a=kw_, b=lim, offset='kg_ok')
    fb.label('kg_cs')
    fb.op('JSLte', a=kw_, b=lim, offset='kg_l')
    fb.op('Mov', dst=lim, src=b.const('f64', BC_KS_NOPREP))
    fb.label('kg_l')
    fb.op('JSGte', a=el, b=lim, offset='kg_to')
    # the kill's own clock (victory.py KILL_FIT, the time the kill estimate stops fitting the leader's finish while the campaign
    # idles): the wait stands only while the kit can come, and the wave walk and strike after it, inside that. Waiting past it ends in
    # `rej kill` (disrupt, no wave at all) instead of a wave without the kit; killplan 043714: wave 1 took the base to 74 %, the
    # re-muster met its bars at g1855 and waited 215 s for a kit 90-700 s away, kd 15 -> 29 against elr 38 -> 31, `rej kill` g2070.
    # No post (a kill with all the time there is) leaves the wait as it was. The go stays this muster's (KIT_TO)
    kfv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KILL_FIT), fac_dk)
    fb.op('JNull', reg=kfv, offset='kg_nf')
    kfq, krm = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=kfq, src=kfv)
    fb.op('Sub', dst=kfq, a=kfq, b=t)
    fb.op('Sub', dst=krm, a=lim, b=el)
    fb.op('JSLte', a=krm, b=keta, offset='kg_kr')
    fb.op('Mov', dst=krm, src=keta)
    fb.label('kg_kr')
    fb.op('Add', dst=krm, a=krm, b=b.const('f64', BC_KS_LEAD))
    fb.op('JSGte', a=kfq, b=krm, offset='kg_nf')
    b.call('haxe.ds.ObjectMap.set', m_kto, be_dk, t_dk)
    _throttle(fb, b, cx, 'bckwf', fac_dk, 30, 'kg_ok')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kitfit'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('el', el),
                                          ('M', mm_), ('D', dd), ('eta', keta), ('fit', kfq), ('rem', krm)])
    fb.op('JAlways', offset='kg_ok')
    fb.label('kg_nf')
    # the wait goes on: the muster holds only this member's share of the go bar while the kit is still far (BC_REL_*), the
    # rest of its armies serve its own Annex / raid / discovery / defense asks and come back when the release ends
    rwl = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=rwl, a=lim, b=b.const('f64', BC_REL_BACK))
    fb.op('JSGte', a=el, b=rwl, offset='kg_nr')
    fb.op('JSLte', a=keta, b=b.const('f64', BC_REL_ETA), offset='kg_nr')
    fb.op('JSLte', a=pm, b=zero, offset='kg_nr')
    fb.op('Mov', dst=relq, src=kill_bar)
    fb.op('Mul', dst=relq, a=relq, b=b.const('f64', float(BC_REL_K)))
    fb.op('Mul', dst=relq, a=relq, b=pmo)
    fb.op('SDiv', dst=relq, a=relq, b=pm)
    fb.op('Bool', dst=relo, value=True)
    fb.label('kg_nr')
    _throttle(fb, b, cx, 'bckw', fac_dk, 30, 'p_none')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kitwait'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('el', el),
                                          ('M', mm_), ('D', dd), ('sab', ksab), ('eta', keta), ('rel', relo), ('rq', relq)])
    fb.op('JAlways', offset='p_none')
    fb.label('kg_to')
    b.call('haxe.ds.ObjectMap.set', m_kto, be_dk, t_dk)
    _throttle(fb, b, cx, 'bckwt', fac_dk, 30, 'kg_ok')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kittimeout'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('el', el),
                                          ('M', mm_), ('D', dd), ('sab', ksab)])
    fb.label('kg_ok')
    fb.op('JTrue', cond=kg_b, offset='p1b_ok')
    fb.op('JAlways', offset='p1g_ok')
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
    be_d2 = fb.dyn(be)
    fb.op('Mov', dst=nph, src=b.const('i32', 3))
    # a member found, in this go, that the ring plus the armies still arriving cannot reach the strike's floor (go.py
    # `kabort`; map `bcsgu`): regroup now, the muster reinforces and a new go restages the ring
    gug = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KS_GIVEUP), be_d2)
    fb.op('JNull', reg=gug, offset='p2_ng')
    gugt, gugo = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gugt, src=gug)
    gugv = b.call('haxe.ds.ObjectMap.get', bcgo, be_d2)
    fb.op('JNull', reg=gugv, offset='p2_ng')
    fb.op('SafeCast', dst=gugo, src=gugv)
    fb.op('JSLt', a=gugt, b=gugo, offset='p2_ng')  # an older go's
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), be_d2), offset='p2_ng')
    fb.op('JAlways', offset='p_set')
    fb.label('p2_ng')
    _emit_spent(fb, b, cx, helpers, fac, be, t, nph)  # a spent strike re-arms the go (below the time caps: they bound a go, not a campaign)
    _emit_fightbad(fb, b, cx, helpers, fac, be, st, t, nph, be_d2)  # a committed strike whose fight trades badly regroups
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
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', be), b=b.const('f64', float(BC_DMG_HP)), offset='gcap_d')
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
    _emit_trade(fb, b, cx, helpers, fac, be, st, t, nph, kit, urg, zero, dda, mn, be_d2)  # the go ends on the trade: every path jumps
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
    f0_r = b.const('f64', 0)
    rgr, rgt = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rgr, src=mm_)
    fb.op('JSGte', a=mm_, b=pm, offset='rg_a')
    fb.op('Mov', dst=rgr, src=pm)
    fb.label('rg_a')
    fb.op('JSLt', a=rgr, b=kill_bar, offset='rg_m')
    fb.op('JSLte', a=mm_, b=f0_r, offset='rg_m')
    mcl3 = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=mcl3, src=mc)
    fb.op('JSGte', a=mcl3, b=mm_, offset='rg_mc')
    fb.op('Mov', dst=mcl3, src=mm_)
    fb.label('rg_mc')
    fb.op('Mul', dst=rgt, a=dda, b=b.const('f64', float(BC_GO_NEAR)))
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
    fb.op('Mov', dst=rdy, src=f0_r)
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
    be_dc = fb.dyn(be)
    bccp = _fac_map(fb, b, cx, bks.COND_PHASE, fac)
    bccn = _fac_map(fb, b, cx, bks.COND_TO, fac)
    cv = b.call('haxe.ds.ObjectMap.get', bccs, be_dc)
    fb.op('JNull', reg=cv, offset='p_start')
    cpv = b.call('haxe.ds.ObjectMap.get', bccp, be_dc)
    fb.op('JNull', reg=cpv, offset='p_start')
    cpi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=cpi, src=cpv)
    fb.op('JNotEq', a=cpi, b=ph, offset='p_start')
    cnv = b.call('haxe.ds.ObjectMap.get', bccn, be_dc)
    fb.op('JNull', reg=cnv, offset='p_start')
    fb.op('SafeCast', dst=cpi, src=cnv)
    fb.op('JEq', a=cpi, b=nph, offset='p_held')
    fb.label('p_start')
    b.call('haxe.ds.ObjectMap.set', bccs, be_dc, fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', bccp, be_dc, fb.dyn(ph))
    b.call('haxe.ds.ObjectMap.set', bccn, be_dc, fb.dyn(nph))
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
    be_ds, t_ds = fb.dyn(be), fb.dyn(t)
    b.call('haxe.ds.ObjectMap.remove', bccs, be_ds)
    b.call('haxe.ds.ObjectMap.set', bcp, be_ds, fb.dyn(nph))
    b.call('haxe.ds.ObjectMap.set', bcpt, be_ds, t_ds)
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset='p_at')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.LEFT_ATT), be_ds, t_ds)  # left attrition
    fb.label('p_at')
    fb.op('JNotEq', a=nph, b=b.const('i32', 2), offset='p_n2')
    _emit_gomc_row(fb, b, cx, helpers, be)  # the members' readings the go starts on (before the go time moves)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.GO_MC), be_ds, fb.dyn(gmc))
    b.call('haxe.ds.ObjectMap.set', bcgo, be_ds, t_ds)
    _clear_maps(fb, cx, be_ds, (bks.STRIKE, bks.KS_RING_T, bks.GO_DUE, bks.KS_PEAK, bks.KS_HP0, bks.KS_BAD,
                                bks.KS_ARR_PK, bks.KS_ARR_T, bks.KS_RING_PK, bks.KS_DMG_HP, bks.KS_DMG_T))
    fb.op('JAlways', offset='p_log')
    fb.label('p_n2')
    fb.op('JNotEq', a=ph, b=b.const('i32', 2), offset='p_log')
    _clear_maps(fb, cx, be_ds, (bks.STRIKE,))  # clear old strike flag on leaving phase 2 (regroup / muster / attrition)
    fb.label('p_log')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'phase'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('from', fb.dyn(ph)),
                                          ('to', fb.dyn(nph)), ('D', dd), ('Da', dda), ('M', mm_), ('Mn', mn), ('Mc', mc), ('P', pp), ('Pm', pm), ('urg', urg), ('late', late), ('kp', kpot), ('kk', kkill),
                                          ('hp%', b.call('ent.Entity.get_lifeRatio', be))])
    fb.op('Mov', dst=ph, src=nph)
    # this member's part
    _give(c, bcgo=bcgo, ph=ph, relo=relo, relq=relq, kpot=kpot, kkill=kkill)
    _give(c, spo=spo, spq=spq)
