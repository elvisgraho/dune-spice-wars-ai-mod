"""Base-kill campaign go/muster helpers extracted to keep go.py and muster.py under the 1,300-line cap."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.commands import _move_to, _moving_to_point, _patrol_to
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.bkcamp.ring import BC_KS_RING
from rules.factions.common import jump_if_attr
from rules.opsbrain.fieldops import _bk_cd
from rules.travel import SHUTTLE_MAXD

BC_KS_DA_FLOOR = 150000  # Da floor (replaces 0.4 * D gun-cover inflation)
BC_KS_SPD_MIN, BC_KS_SPD_MAX = 0.5, 2.0  # speed clamp shares of CONTEST_SPD for walk time
BC_DEPLOY_LEAD = 10.0  # s: departure lead for deployed / speed<1 deployables (C_Drone)
BC_STAGE_HOLD_P = 20  # staged gfar hold: above P_IDLE (10, blocks checkPatrols) and below P_HEAL (30, keeps Annex/Resupply open)
BC_PRI_AUTH_GAP = 100.0  # max Authority gap to hold off a neutral stepping stone while saving for a direct foothold
BC_GO_MIN_D = 0.70       # hard minimum total combat viability floor on D_eff = Da + Dg_eff for Phase-2 entry (incl. late+solo)
BC_GO_URG_MIN_D = 0.50   # relaxed viability floor under urgent finish (urg / elr <= 20d) when Pm >= 1.15 * Da (or urg + CP-capped/damaged base)
BC_GO_URG_ETA = 20.0     # days: leader REAL_ETA horizon qualifying for urgent viability floor relaxation
BC_GO_URG_BEAT_K = 1.15  # min Pm / Da ratio required to relax BC_GO_MIN_D -> BC_GO_URG_MIN_D under urgent finish
BC_GO_URG_CP_MIN = 55.0  # min CP cap for urgent CP-capped viability floor relaxation (matches phase.py BC_SOLO_CP_MIN)
BC_GO_URG_CP_UTIL = 0.85 # min CP utilization ratio for urgent CP-capped viability floor relaxation (matches phase.py BC_SOLO_CP_UTIL)
BC_GO_URG_DMG_HP = 0.75  # target base lifeRatio < this qualifies for urgent viability floor relaxation without Pm >= 1.15 * Da
BC_GO_KIT_MIN_D = 0.55   # relaxed kill_bar floor on D_eff when kit held, CP-capped/damaged, and Pm >= 1.15 * Da
BC_GO_KIT_POT_D = 0.50   # relaxed pot_bar floor on D_eff under the same kit + CP-capped/damaged + Pm >= 1.15 * Da condition
BC_GO_KIT_BEAT_K = 1.15  # min Pm / Da ratio for kit + CP-capped viability floor relaxation
BC_GO_KIT_HARD_MIN = 480000.0  # hard minimum floor for kit + CP-capped kill_bar / pot_bar relaxation
BC_POT_MIN_D = 0.55      # relaxed Phase 0->1 muster-entry floor on D_eff when Pm >= 1.25 * Da and Pm >= BC_POT_HARD_MIN
BC_POT_URG_MIN_D = 0.35  # relaxed Phase 0->1 muster-entry floor on D_eff under urgent finish when CP-capped or base damaged
BC_POT_BEAT_K = 1.25     # min Pm / Da ratio required to relax pot_bar floor from BC_GO_MIN_D -> BC_POT_MIN_D
BC_POT_HARD_MIN = 520000.0  # min Pm floor (matches go.py BC_SOLO_HARD_MIN) for Phase 0->1 pot_bar floor relaxation
BC_POT_CAP_K = 0.75      # CP-capped / damaged-base relaxation on BC_POT_HARD_MIN (390k) when Pm >= 1.25 * Da
BC_KITFIT_MIN_D = 0.85   # hard minimum total combat viability floor on D_eff for kitfit bypass without MDefenseSabotage
BC_KIT_DG_K = 0.70       # MDefenseSabotage effective base-gun discount factor
BC_GEAR_GUN_CUT = 0.30   # MGearSabotage reduces gun power for 90 s once the assault makes contact
BC_FINISH_HP = 0.08      # base lifeRatio <= 8% (~3,200 HP): finish-off Da scaling & coup-de-grace bypasses
BC_FINISH_DA_K = 0.45    # effective Da multiplier at <= BC_FINISH_HP (pot/kill/out/D_eff drop to ~45%)
BC_FINISH_STALL_HP = 0.06  # base lifeRatio <= 6%: double kspent stall tolerance (2 * BC_KS_STALL = 120s)
BC_DMG_STALL_HP = 0.35     # base lifeRatio <= 35% with P >= kill_bar: 1.5 * BC_KS_STALL (90s)
BC_COUP_DIST = 160.0     # max dist from low-HP base for close-reinforcement coup-de-grace bypass
BC_COUP_LIFE = 0.35      # min lifeRatio for close-reinforcement coup-de-grace admission
BC_COUP_SUP = 0.15       # min supply share (when maxSupply > 0) for coup-de-grace admission
BC_LAST_GASP_HP = 0.025  # base lifeRatio <= 2.5% (~1,000 HP, 1-3 volleys): bypass starved/hold & relax coup supply to 0.0
BC_LAST_GASP_R = 150.0   # max dist from <= BC_LAST_GASP_HP base for last-gasp finish-off bypass
BC_LAST_GASP_LIFE = 0.15 # min unit lifeRatio to survive ~2s and land a killing volley on a <= BC_LAST_GASP_HP base
BC_BAIT_HP_MIN = 0.35    # min base lifeRatio for Army-First field-army baiting (finish nearly dead bases directly)
BC_BAIT_DA_ABS = 220000.0  # min living enemy army Da for Army-First baiting
BC_BAIT_DA_SHARE = 0.30  # min Da share of M_eff for Army-First baiting
BC_BAIT_PARITY = 1.15    # phase p1->p2 bait threshold: M_eff < 1.15 * (Da + Dg_eff)
BC_BAIT_GO_PARITY = 1.10 # go.py kstrike bait threshold: rsum < 1.10 * (Da + Dg_eff)
BC_BAIT_CRUSH_DA_MAX = 450000.0  # max Da for reduced-gun (!kit) clean-crush bypass of baithold
BC_BAIT_CRUSH_K = 1.50           # min M_eff / Da ratio for reduced-gun (!kit) clean-crush bypass
BC_BAIT_KIT_CRUSH_K = 1.25       # min M_eff / Da ratio for sabotaged (`kit`) clean-launch bypass of baithold
BC_BAIT_CRUSH_DG_MAX = 350000.0  # reduced base-gun Dg threshold for clean-crush bypass
BC_LATE_WIPE_DA = 500000.0       # Da floor where un-breached (!kit) late=True Phase 1->2 strikes are guarded
BC_LATE_WIPE_K = 0.75            # min M / D ratio required for un-breached (!kit) late=True strike into Da >= 500k
BC_BAIT_HOLD_MAX = 240.0 # s: hard cap on Phase-1 bait hold (no-deadlock safety valve)
BC_BAIT_DROP_K = 0.80    # legacy constant (kept exported; bait hold clock no longer resets on patrol dips)
BC_BAIT_FRESH = 4 * BC_T # s: freshness window for BAIT_TGT posted by muster.py
BAIT_TGT = 'bcbtt'       # faction -> reachable bait village Entity (posted by muster.py when sbait picks a leader border village)
BAIT_TGT_T = 'bcbttt'    # faction -> timestamp of BAIT_TGT
BAIT_HOLD_T = 'bcbht'    # faction -> start time of current Phase-1 bait hold (hard-capped at BC_BAIT_HOLD_MAX, cleared on nb=False or fresh muster)
BAIT_HOLD_DA = 'bcbhd'   # faction -> initial Da snapshot when Phase-1 bait hold started


def _emit_walk_time(fb, b, cx, helpers, unit, be, spd_ref, gmq, gst, glead, zero, tag, f_ring_at=None):
    """Compute `gmq` = walk s for `unit` to ring around `be` (+ BC_DEPLOY_LEAD if deployed or speed < 1.0)."""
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
    """Kit-strike defender power Da = max(D - Dg, BC_KS_DA_FLOOR); shared by go.py and phase.py."""
    kda = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=kda, a=dd, b=dg)
    kdf = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=kdf, src=b.const('f64', BC_KS_DA_FLOOR))
    fb.op('JSGte', a=kda, b=kdf, offset=label)
    fb.op('Mov', dst=kda, src=kdf)
    fb.label(label)
    return kda


def _emit_gfar_hold(cx, helpers, arg_types):
    """Hold staged `gfar` army at BC_STAGE_HOLD_P (above P_IDLE checkPatrols, below P_HEAL Annex/Resupply). Own HL fn."""
    fb = FB(cx, arg_types, cx.t('void'))
    b, void = B(fb), fb.reg(cx.t('void'))
    fb.op('JNull', reg=0, offset='gfh_d')
    fb.op('JTrue', cond=2, offset='gfh_c')
    _foreign_order(fb, b, cx, 3, 0, 'gfh_d')
    ad = fb.dyn(0)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAPTURE_TARGET), ad), offset='gfh_d')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'tkp'), ad, fb.dyn(b.const('f64', BC_STAGE_HOLD_P)))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'tkt'), ad, fb.dyn(1))
    fb.op('JAlways', offset='gfh_d')
    fb.label('gfh_c')
    fb.op('Call2', dst=fb.reg(cx.t('bool')), fun=helpers['claim'], arg0=0, arg1=b.const('f64', BC_STAGE_HOLD_P))
    fb.label('gfh_d')
    fb.op('Ret', ret=void)
    return fb.build()


def _emit_go_shuttle(cx, helpers, arg_types):
    """Phase-2 cross-map shuttle helper (own HL fn, 0 regs in build_bk_campaign).
    (fac, a, stg, be, orders, ctrl) -> bool: True = in Patrol(stg), undeploying, stepping into airfield, throttled, or dispatched."""
    fb = FB(cx, arg_types, cx.t('bool'))
    b = B(fb)
    fac, a, stg, be, orders, ctrl = 0, 1, 2, 3, 4, 5
    ret, pold = fb.reg(cx.t('bool')), fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('Bool', dst=ret, value=False)
    fb.op('Null', dst=pold)
    fb.op('JNull', reg=stg, offset='gs_d')
    fb.op('JNull', reg=a, offset='gs_d')
    fb.op('JNull', reg=be, offset='gs_d')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=a)
    ds = b.call('ent.Entity.getDistTo', ae, stg)
    fb.op('JSLt', a=ds, b=b.const('f64', SHUTTLE_MIN), offset='gs_d')
    dmb = fb.reg(cx.t('f64'))
    fb.op('Add', dst=dmb, a=b.call('ent.Entity.getDistTo', stg, be), b=b.const('f64', 150))
    fb.op('JSGte', a=dmb, b=b.call('ent.Entity.getDistTo', ae, be), offset='gs_d')
    fb.op('JNull', reg=orders, offset='gs_np')
    k, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    ad = fb.dyn(a)
    fb.op('Mov', dst=k, src=b.field(orders, 'length'))
    b.loop_head('gs_ol')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='gs_np')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    po = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder', 'gs_ol')
    pou = b.field(po, 'units')
    fb.op('JNull', reg=pou, offset='gs_ol')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', pou, ad), offset='gs_ol')
    fb.op('EnumIndex', dst=ix, value=b.field(po, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', PATROL), offset='gs_ol')
    fb.op('JEq', a=b.call('logic.ai.AIOrder.getTarget', po), b=stg, offset='gs_ok')
    fb.op('Mov', dst=pold, src=po)
    fb.op('JAlways', offset='gs_ol')
    fb.label('gs_np')
    fb.op('JNull', reg=fac, offset='gs_d')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)), b=b.const('f64', SHUTTLE_SOLARI), offset='gs_d')
    et, wk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Call3', dst=et, fun=helpers['eta'], arg0=fac, arg1=ae, arg2=stg)
    fb.op('SDiv', dst=wk, a=ds, b=b.const('f64', CONTEST_SPD))
    fb.op('Sub', dst=wk, a=wk, b=b.const('f64', 1))
    fb.op('JSGte', a=et, b=wk, offset='gs_d')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='gs_d')
    fb.op('JFalse', cond=b.call('ent.Unit.canUndeploy', a), offset='gs_ud')
    tu_fn = cx.fn('ent.Unit.tryUndeploy')
    ua, uo = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    ur = fb.reg(cx.code.types[tu_fn.type.value].definition.args[1].value)
    fb.op('Bool', dst=ua, value=False)
    fb.op('Ref', dst=ur, src=ua)
    fb.op('Call2', dst=uo, fun=tu_fn.findex.value, arg0=a, arg1=ur)
    fb.op('JAlways', offset='gs_ok')
    fb.label('gs_ud')
    fb.op('JNull', reg=ctrl, offset='gs_d')
    aio = b.field(ctrl, 'aiOrders')
    fb.op('JNull', reg=aio, offset='gs_d')
    mns = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=mns, value=False)
    _slot_test(fb, b, cx, b.field(ae, 'posx'), b.field(ae, 'posy'), stg, mns, aio)
    fb.op('JTrue', cond=mns, offset='gs_d')
    # Step inside nearest own airfield circle before Patrol(stg): avoids vanilla's 4u boundary AirfieldRange downgrade.
    fb.op('JTrue', cond=b.call('ent.Entity.isInAirfieldRange', ae), offset='gs_air')
    ga_ = cx.fn('ent.Faction.getAirfields')
    gnul = fb.reg(cx.code.types[ga_.type.value].definition.args[1].value)
    fb.op('Null', dst=gnul)
    afs0 = fb.reg(cx.code.types[ga_.type.value].definition.ret.value)
    fb.op('Call2', dst=afs0, fun=ga_.findex.value, arg0=fac, arg1=gnul)
    fb.op('JNull', reg=afs0, offset='gs_d')
    afs = b.call('hl.types.ArrayObj.copy', b.cast(fb.dyn(afs0), 'hl.types.ArrayObj'))
    naf, bsd = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('f64'))
    fb.op('Null', dst=naf)
    fb.op('Mov', dst=bsd, src=ds)
    fb.op('JSLt', a=bsd, b=b.const('f64', SHUTTLE_MAXD), offset='gs_ab')
    fb.op('Mov', dst=bsd, src=b.const('f64', SHUTTLE_MAXD))
    fb.label('gs_ab')
    afi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=afi, src=b.const('i32', 0))
    b.loop_head('gs_al')
    fb.op('JSGte', a=afi, b=b.field(afs, 'length'), offset='gs_ad')
    afraw = b.call('hl.types.ArrayObj.getDyn', afs, afi)
    fb.op('Incr', dst=afi)
    afe = b.as_a(afraw, 'ent.Entity', 'gs_al')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', afe), offset='gs_al')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', afe), b=fac, offset='gs_al')
    afd = b.call('ent.Entity.getDistTo', ae, afe)
    fb.op('JSGte', a=afd, b=bsd, offset='gs_al')
    fb.op('Mov', dst=bsd, src=afd)
    fb.op('Mov', dst=naf, src=afe)
    fb.op('JAlways', offset='gs_al')
    fb.label('gs_ad')
    fb.op('JNull', reg=naf, offset='gs_d')
    _moving_to_point(fb, b, cx, a, b.field(naf, 'posx'), b.field(naf, 'posy'), 8, 'gs_ok')
    _throttle(fb, b, cx, 'bcaf', a, BC_MOVE_T, 'gs_ok')
    fb.op('JNull', reg=pold, offset='gs_ao')
    _take_army(fb, b, cx, pold, a)
    fb.label('gs_ao')
    _move_to(fb, b, cx, a, b.field(naf, 'posx'), b.field(naf, 'posy'), fac, rejected='gs_d')
    fb.op('JAlways', offset='gs_ok')
    fb.label('gs_air')
    _throttle(fb, b, cx, 'bcmv', a, BC_MOVE_T, 'gs_ok')
    fb.op('JNull', reg=pold, offset='gs_no')
    _take_army(fb, b, cx, pold, a)
    fb.label('gs_no')
    _patrol_to(fb, b, cx, helpers, aio, a, stg, 'gs_d')
    fb.label('gs_ok')
    fb.op('Bool', dst=ret, value=True)
    fb.label('gs_d')
    fb.op('Ret', ret=ret)
    return fb.build()


def _emit_go_far_shuttle(cx, helpers, shuttle_fn, arg_types):
    """Phase-2 far-army shuttle sweep (own HL fn, 0 regs in build_bk_campaign): airlift free/claimed armies via Patrol(stg)."""
    fb = FB(cx, arg_types, cx.t('void'))
    b = B(fb)
    fac, my, mlen, stg, be, orders, ctrl, t, bcmc = 0, 1, 2, 3, 4, 5, 6, 7, 8
    void = fb.reg(cx.t('void'))
    fb.op('JNull', reg=stg, offset='gfs_d')
    fb.op('JNull', reg=be, offset='gfs_d')
    fb.op('JNull', reg=my, offset='gfs_d')
    k, r = fb.reg(cx.t('i32')), fb.reg(cx.t('bool'))
    ae, dmb = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('f64'))
    fb.op('Add', dst=dmb, a=b.call('ent.Entity.getDistTo', stg, be), b=b.const('f64', 150))
    a = _army_loop(fb, b, my, mlen, k, 'gfs_l', 'gfs_d')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='gfs_l')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', a), offset='gfs_l')
    fb.op('Mov', dst=ae, src=a)
    fb.op('JSLt', a=b.call('ent.Entity.getDistTo', ae, stg), b=b.const('f64', SHUTTLE_MIN), offset='gfs_l')
    fb.op('JSGte', a=dmb, b=b.call('ent.Entity.getDistTo', ae, be), offset='gfs_l')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='gfs_l')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, PICK_LIFE), offset='gfs_l')
    flee_owned(fb, b, cx, a, t, 'gfs_nf')
    fb.op('JAlways', offset='gfs_l')
    fb.label('gfs_nf')
    for hk_, arg_ in (('striking', ae), ('wormonly', ae), ('occhold', a)):
        fb.op('Call1', dst=r, fun=helpers[hk_], arg0=arg_)
        fb.op('JTrue', cond=r, offset='gfs_l')
    _foreign_order(fb, b, cx, orders, a, 'gfs_l')
    _claimed(fb, b, cx, a, _ratio(fb, b, P_RALLY), t, 'gfs_l', 'gfs_ok')
    fb.label('gfs_ok')
    fb.op('CallN', dst=r, fun=shuttle_fn, args=[fac, a, stg, be, orders, ctrl])
    fb.op('JFalse', cond=r, offset='gfs_l')
    _claim_member(fb, b, cx, helpers, bcmc, a, t, 'gfs_l')
    fb.op('JAlways', offset='gfs_l')
    fb.label('gfs_d')
    fb.op('Ret', ret=void)
    return fb.build()


def emit_pri_foot_guard(fb, b, cx, fac, vsm, ocap, oce, ffv, ffbs, ffau, ffpm, ffcm, ffnk, ffnc, ffq, zero):
    """Hold off burning campaign Authority on a neutral stepping stone (`ffbs` True, owner null) when a direct foothold
    (`not ffst`, cost `ffpm <= DEN_AUTH_CAP`) is within BC_PRI_AUTH_GAP Authority and net Authority production > 0."""
    u = _uid('pfg')
    fb.op('JTrue', cond=vsm, offset=u + 'd')
    fb.op('JNull', reg=ffv, offset=u + 'd')
    fb.op('JFalse', cond=ffbs, offset=u + 'd')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', ffv), offset=u + 'd')
    fb.op('JFalse', cond=ocap, offset=u + 'nr')
    fb.op('JEq', a=ffv, b=oce, offset=u + 'd')
    fb.label(u + 'nr')
    fb.op('JSLte', a=ffpm, b=zero, offset=u + 'd')
    fb.op('JSGt', a=ffpm, b=b.const('f64', DEN_AUTH_CAP), offset=u + 'd')
    fb.op('Sub', dst=ffq, a=ffpm, b=ffau)
    fb.op('JSLte', a=ffq, b=zero, offset=u + 'd')
    fb.op('JSGt', a=ffq, b=b.const('f64', BC_PRI_AUTH_GAP), offset=u + 'd')
    fb.op('JSLte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)), b=zero, offset=u + 'd')
    fb.op('Null', dst=ffv)
    fb.op('Mov', dst=ffnk, src=ffnc)
    fb.op('JSGte', a=ffpm, b=ffcm, offset=u + 'd')
    fb.op('Mov', dst=ffcm, src=ffpm)
    fb.label(u + 'd')


def _emit_solo_kfl(cx, arg_types, *, gun_floor, urg_floor, da_k, low_hp):
    """Compute solo ring floor `kfl` (own HL fn, 0 regs in build_bk_campaign).
    `(fac, be, kda, bsc, kfl) -> f64`:
    - Urgent solo (`bcurg[fac]` True or `bcsfl[fac]` False): `max(kfl, urg_floor * bsc)`.
    - Non-urgent solo: `max(kfl, gun_floor * bsc)` plus `max(..., da_k * kda)` while `be.lifeRatio > low_hp`
      (living enemy army `kda` is NEVER discounted by `bsc = sqrt(hp)`)."""
    fb = FB(cx, arg_types, cx.t('f64'))
    b = B(fb)
    fac, be, kda, bsc, kfl = 0, 1, 2, 3, 4
    ret, req = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    flag = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=ret, src=kfl)
    fb.op('JNull', reg=fac, offset='sk_ret')
    fb.op('JNull', reg=be, offset='sk_ret')
    fac_d = fb.dyn(fac)
    uv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcurg'), fac_d)
    fb.op('JNull', reg=uv, offset='sk_nu')
    fb.op('SafeCast', dst=flag, src=uv)
    fb.op('JTrue', cond=flag, offset='sk_urg')
    fb.label('sk_nu')
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsfl'), fac_d)
    fb.op('JNull', reg=sv, offset='sk_non')
    fb.op('SafeCast', dst=flag, src=sv)
    fb.op('JFalse', cond=flag, offset='sk_urg')
    fb.label('sk_non')
    fb.op('Mul', dst=req, a=bsc, b=b.const('f64', float(gun_floor)))
    fb.op('JSGte', a=ret, b=req, offset='sk_da')
    fb.op('Mov', dst=ret, src=req)
    fb.label('sk_da')
    fb.op('JSLte', a=b.call('ent.Entity.get_lifeRatio', be), b=b.const('f64', float(low_hp)), offset='sk_ret')
    fb.op('Mul', dst=req, a=kda, b=b.const('f64', float(da_k)))
    fb.op('JSGte', a=ret, b=req, offset='sk_ret')
    fb.op('Mov', dst=ret, src=req)
    fb.op('JAlways', offset='sk_ret')
    fb.label('sk_urg')
    fb.op('Mul', dst=req, a=bsc, b=b.const('f64', float(urg_floor)))
    fb.op('JSGte', a=ret, b=req, offset='sk_ret')
    fb.op('Mov', dst=ret, src=req)
    fb.label('sk_ret')
    fb.op('Ret', ret=ret)
    return fb.build()


def _emit_d_eff(cx):
    """Standalone HL helper: `(dd, dg, bsc, kit) -> f64`.
    Returns `D_eff = max(0, dd - dg) * finish_k + max(0, dg) * (0.70 if kit else 1.0) * bsc` (0 when `dd <= 0`).
    Damaged base HP (`bsc = sqrt(hp)`) shrinks base guns `Dg`, and when `hp <= BC_FINISH_HP` (`bsc <= sqrt(0.08)`),
    scales effective `Da` by `BC_FINISH_DA_K` (0.45)."""
    fb = FB(cx, [cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('bool')], cx.t('f64'))
    b = B(fb)
    dd, dg, bsc, kit = 0, 1, 2, 3
    zero = b.const('f64', 0)
    res, da, dge = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=zero)
    fb.op('JSLte', a=dd, b=zero, offset='end')
    fb.op('Sub', dst=da, a=dd, b=dg)
    fb.op('JSGte', a=da, b=zero, offset='da_ok')
    fb.op('Mov', dst=da, src=zero)
    fb.label('da_ok')
    fb.op('JSGt', a=bsc, b=b.const('f64', float(BC_FINISH_HP ** 0.5)), offset='da_fin')
    fb.op('Mul', dst=da, a=da, b=b.const('f64', float(BC_FINISH_DA_K)))
    fb.label('da_fin')
    fb.op('Mov', dst=dge, src=dg)
    fb.op('JSGte', a=dge, b=zero, offset='dg_ok')
    fb.op('Mov', dst=dge, src=zero)
    fb.label('dg_ok')
    fb.op('Mul', dst=dge, a=dge, b=bsc)
    fb.op('JFalse', cond=kit, offset='nk')
    fb.op('Mul', dst=dge, a=dge, b=b.const('f64', float(BC_KIT_DG_K)))
    fb.label('nk')
    fb.op('Add', dst=res, a=da, b=dge)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def _emit_phase_da(cx):
    """Standalone HL helper (0 extra regs in build_bk_campaign): `(dd, dg, bsc) -> f64`.
    Returns `max(dd - dg, BC_KS_DA_FLOOR)`, scaled by `BC_FINISH_DA_K` (0.45) when `bsc <= sqrt(BC_FINISH_HP)`."""
    fb = FB(cx, [cx.t('f64'), cx.t('f64'), cx.t('f64')], cx.t('f64'))
    b = B(fb)
    dd, dg, bsc = 0, 1, 2
    da = _emit_da(fb, b, cx, dd, dg, 'da_ok')
    fb.op('JSGt', a=bsc, b=b.const('f64', float(BC_FINISH_HP ** 0.5)), offset='end')
    fb.op('Mul', dst=da, a=da, b=b.const('f64', float(BC_FINISH_DA_K)))
    fb.label('end')
    fb.op('Ret', ret=da)
    return fb.build()


def emit_phase_da(fb, cx, helpers, dd, dg, bsc, dst, *, new_ids=None):
    """Call cached `_emit_phase_da` into `dst` (f64 reg), saving 3 regs vs inline `_emit_da`."""
    fid = helpers.get('_phase_da')
    if fid is None:
        fid = _emit_phase_da(cx)
        helpers['_phase_da'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    fb.op('Call3', dst=dst, fun=fid, arg0=dd, arg1=dg, arg2=bsc)


def _emit_spent_stall(cx, stall):
    """Standalone HL helper (0 extra regs in build_bk_campaign): `(hnow, pm, kill_bar) -> f64`.
    Returns `2 * stall` when `hnow <= BC_FINISH_STALL_HP` (0.06), `1.5 * stall` when `hnow <= BC_DMG_STALL_HP` (0.35)
    and `pm >= kill_bar`, else `stall`."""
    fb = FB(cx, [cx.t('f64'), cx.t('f64'), cx.t('f64')], cx.t('f64'))
    b = B(fb)
    hnow, pm, kill_bar = 0, 1, 2
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=b.const('f64', float(stall)))
    fb.op('JSGt', a=hnow, b=b.const('f64', float(BC_FINISH_STALL_HP)), offset='chk_mid')
    fb.op('Add', dst=res, a=res, b=res)
    fb.op('JAlways', offset='end')
    fb.label('chk_mid')
    fb.op('JSGt', a=hnow, b=b.const('f64', float(BC_DMG_STALL_HP)), offset='end')
    fb.op('JSLt', a=pm, b=kill_bar, offset='end')
    fb.op('Mov', dst=res, src=b.const('f64', float(stall) * 1.5))
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def emit_spent_stall(fb, cx, helpers, hnow, pm, kill_bar, dst, stall, *, new_ids=None):
    """Call cached `_emit_spent_stall` into `dst` (f64 reg), adding 0 extra regs to caller."""
    key = ('_spent_stall', float(stall))
    fid = helpers.get(key)
    if fid is None:
        fid = _emit_spent_stall(cx, stall)
        helpers[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    fb.op('Call3', dst=dst, fun=fid, arg0=hnow, arg1=pm, arg2=kill_bar)


def emit_d_eff(fb, cx, helpers, dd, dg, bsc, kit, dst, *, new_ids=None):
    """Call cached `_emit_d_eff` into `dst` (f64 reg), adding 0 extra regs to caller."""
    fid = helpers.get('_d_eff')
    if fid is None:
        fid = _emit_d_eff(cx)
        helpers['_d_eff'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    fb.op('Call4', dst=dst, fun=fid, arg0=dd, arg1=dg, arg2=bsc, arg3=kit)


def _get_urg_viab_ok(cx):
    """Cached HL helper `(fac: ent.Faction, leader: ent.Faction) -> bool`:
    True when `fac` is CP-capped (`cp_cap >= BC_GO_URG_CP_MIN` and `used >= BC_GO_URG_CP_UTIL * cp_cap`)
    OR the bound campaign target base is already damaged (`lifeRatio < BC_GO_URG_DMG_HP`)."""
    fid = cx.__dict__.get('_urg_viab_ok_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    c_cp = b.const('i32', RES_CP)
    cp_cap = b.call('ent.Faction.getCachedResProd', 0, c_cp)
    fb.op('JSLt', a=cp_cap, b=b.const('f64', BC_GO_URG_CP_MIN), offset='chk_hp')
    cp_free = b.call('ent.Faction.getCachedResNetProd', 0, c_cp)
    used, thr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=used, a=cp_cap, b=cp_free)
    fb.op('Mul', dst=thr, a=cp_cap, b=b.const('f64', float(BC_GO_URG_CP_UTIL)))
    fb.op('JSGte', a=used, b=thr, offset='yes')
    fb.label('chk_hp')
    fb.op('JNull', reg=1, offset='end')
    cb = bks.camp_base(fb, b, cx, 0, 1, 'end')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', cb), b=b.const('f64', float(BC_GO_URG_DMG_HP)), offset='yes')
    fb.op('JAlways', offset='end')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_urg_viab_ok_fid'] = fid
    return fid


def emit_paired_ops(fb, b, cx, ready, kit, sab, solo, cpok, stg, be, t, pmo, dda):
    """Credit a short solo assault with both operations in hand and a clear field advantage."""
    end = _uid('pair_end')
    paired = b.var_bool(False)
    for flag in (solo, cpok, kit, sab, *ready):
        fb.op('JFalse', cond=flag, offset=end)
    fb.op('JNull', reg=stg, offset=end)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', stg, be), b=b.const('f64', BC_FOOT_NEAR), offset=end)
    q = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=q, a=dda, b=b.const('f64', BC_BAIT_KIT_CRUSH_K))
    fb.op('JSLt', a=pmo, b=q, offset=end)
    for key in (bks.BREACH_CAST, bks.GEAR_SAB_CAST):
        _bk_cd(fb, b, _global_map(fb, b, cx, key), be, t, q, end, _uid('pair_cd'))
    zone = b.call('ent.Entity.get_zone', be)
    fb.op('JNull', reg=zone, offset=end)
    jump_if_attr(fb, b, cx, zone, ATTR_OPBLOCK, end)
    jump_if_attr(fb, b, cx, zone, ATTR_NOFIGHT, end)
    _has_trait(fb, b, cx, zone, 'TGearSabotage', end)
    _has_trait(fb, b, cx, be, 'TDefenseSabotage_MainBase', end)
    fb.op('Bool', dst=paired, value=True)
    fb.label(end)
    return paired


def emit_phase_viab_bars(fb, b, cx, deff, dd, dg, pmo, urg, routes, leader, pot_bar, kill_bar, out_bar, kit, paired, cpok):
    """Apply separate assembly and launch floors. Return the launch floor for staging, timeout and re-arm."""
    u = _uid('pvb')
    floor, army = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    uok = fb.reg(cx.t('bool'))
    zero = b.const('f64', 0)
    fb.op('Mov', dst=floor, src=zero)
    fb.op('Bool', dst=uok, value=False)
    fb.op('JSLte', a=deff, b=zero, offset=u + 'd')
    fb.op('Mul', dst=floor, a=deff, b=b.const('f64', BC_GO_MIN_D))
    fb.op('JEq', a=routes, b=b.const('i32', 0), offset=u + 'ap')
    fb.op('JTrue', cond=urg, offset=u + 'ug')
    eta = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), leader, u + 'ap')
    fb.op('JSLt', a=eta, b=zero, offset=u + 'ap')
    fb.op('JSGt', a=eta, b=b.const('f64', BC_GO_URG_ETA), offset=u + 'ap')
    fb.label(u + 'ug')
    # Only discount the guns. Both reachable and staged troops must beat the unscaled field army,
    # EXCEPT under urgent finish (`urg`) when already CP-capped or target base is damaged (`hp < 0.75`):
    # set `floor = BC_GO_URG_MIN_D * D_eff` (0.50) unconditionally so resupply dips don't snap `kill_bar` back to 0.70.
    fb.op('JFalse', cond=urg, offset=u + 'ug_a')
    fb.op('Mov', dst=uok, src=cpok)
    fb.op('JFalse', cond=uok, offset=u + 'ug_a')
    fb.op('Mul', dst=army, a=deff, b=b.const('f64', BC_GO_URG_MIN_D))
    fb.op('JSGte', a=army, b=floor, offset=u + 'ap')
    fb.op('Mov', dst=floor, src=army)
    fb.op('JAlways', offset=u + 'ap')
    fb.label(u + 'ug_a')
    fb.op('JSLte', a=pmo, b=zero, offset=u + 'ap')
    fb.op('Sub', dst=army, a=dd, b=dg)
    fb.op('Mul', dst=army, a=army, b=b.const('f64', BC_GO_URG_BEAT_K))
    fb.op('JSLt', a=pmo, b=army, offset=u + 'ap')
    fb.op('JSGte', a=army, b=floor, offset=u + 'ap')
    fb.op('Mul', dst=floor, a=deff, b=b.const('f64', BC_GO_URG_MIN_D))
    fb.op('JSGte', a=floor, b=army, offset=u + 'ap')
    fb.op('Mov', dst=floor, src=army)
    fb.label(u + 'ap')
    # Full-CP / damaged-base + MDefenseSabotage (`kit`) floor relaxation (even when !urg):
    # when `kit && cpok && pmo > 0 && pmo >= 1.15 * Da`, relax `floor` (kill_bar) to
    # `max(0.55 * D_eff, 1.15 * Da, 480k)` and `pfloor` (pot_bar) to `max(0.50 * D_eff, 1.15 * Da, 480k)`.
    kpot_ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=kpot_ok, value=False)
    kmin = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=kmin, src=zero)
    kit_eff = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=kit_eff, src=deff)
    if kit is not None:
        fb.op('JFalse', cond=kit, offset=u + 'kn')
        fb.op('JFalse', cond=cpok, offset=u + 'kn')
        fb.op('JSLte', a=pmo, b=zero, offset=u + 'kn')
        fb.op('Sub', dst=army, a=dd, b=dg)
        fb.op('Mul', dst=army, a=army, b=b.const('f64', BC_GO_KIT_BEAT_K))
        fb.op('JSLt', a=pmo, b=army, offset=u + 'kn')
        fb.op('Bool', dst=kpot_ok, value=True)
        fb.op('Mov', dst=kmin, src=b.const('f64', BC_GO_KIT_HARD_MIN))
        fb.op('JSLte', a=army, b=kmin, offset=u + 'km')
        fb.op('Mov', dst=kmin, src=army)
        fb.label(u + 'km')
        # Defense Breaches is already in D_eff. Only discount its remaining gun component for
        # Gear Sabotage. Keep the unscaled field-army requirement and the 480k minimum.
        fb.op('JFalse', cond=paired, offset=u + 'guns')
        fb.op('Sub', dst=army, a=dd, b=dg)
        fb.op('JSLt', a=army, b=zero, offset=u + 'guns')
        fb.op('JSGte', a=army, b=deff, offset=u + 'guns')
        fb.op('Sub', dst=army, a=deff, b=army)
        fb.op('Mul', dst=army, a=army, b=b.const('f64', BC_GEAR_GUN_CUT))
        fb.op('Sub', dst=kit_eff, a=deff, b=army)
        fb.label(u + 'guns')
        fb.op('Mul', dst=army, a=kit_eff, b=b.const('f64', BC_GO_KIT_MIN_D))
        fb.op('JSGte', a=army, b=kmin, offset=u + 'kf')
        fb.op('Mov', dst=army, src=kmin)
        fb.label(u + 'kf')
        fb.op('JSGte', a=army, b=floor, offset=u + 'kn')
        fb.op('Mov', dst=floor, src=army)
        fb.label(u + 'kn')
    # Phase 0->1 muster entry (`pot_bar` ONLY; `kill_bar` keeps full `floor` / 0.70 * D_eff):
    # - Urgent + CP-capped/damaged base (`uok`): relax `pfloor` to `BC_POT_URG_MIN_D * D_eff` (0.35; `pot_bar` already
    #   carries `BC_SOLO_HARD_MIN * BC_SOLO_URG_MIN_K * bsc` from phase.py) so muster & MDefenseSabotage prep don't stall in Phase 0.
    # - Otherwise, when `pmo >= f_pmin` (520k, or 0.75 * 520k = 390k when CP-capped / target base damaged via
    #   `_get_urg_viab_ok`) and `Pm >= 1.25 * Da`, relax `pfloor` to `max(0.55 * D_eff, 1.25 * Da, f_pmin)`.
    pfloor = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pfloor, src=floor)
    fb.op('JFalse', cond=uok, offset=u + 'pn')
    fb.op('Mul', dst=pfloor, a=deff, b=b.const('f64', BC_POT_URG_MIN_D))
    fb.op('JSLt', a=pfloor, b=floor, offset=u + 'pf')
    fb.op('Mov', dst=pfloor, src=floor)
    fb.op('JAlways', offset=u + 'pf')
    fb.label(u + 'pn')
    f_pmin = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=f_pmin, src=b.const('f64', BC_POT_HARD_MIN))
    fb.op('JFalse', cond=cpok, offset=u + 'pchk')
    fb.op('Mov', dst=f_pmin, src=b.const('f64', BC_POT_HARD_MIN * BC_POT_CAP_K))
    fb.label(u + 'pchk')
    fb.op('JSLt', a=pmo, b=f_pmin, offset=u + 'pf')
    fb.op('Sub', dst=army, a=dd, b=dg)
    fb.op('Mul', dst=army, a=army, b=b.const('f64', BC_POT_BEAT_K))
    fb.op('JSLt', a=pmo, b=army, offset=u + 'pf')
    fb.op('JSGte', a=army, b=f_pmin, offset=u + 'pm')
    fb.op('Mov', dst=army, src=f_pmin)
    fb.label(u + 'pm')
    fb.op('Mul', dst=pfloor, a=deff, b=b.const('f64', BC_POT_MIN_D))
    fb.op('JSGte', a=pfloor, b=army, offset=u + 'pc')
    fb.op('Mov', dst=pfloor, src=army)
    fb.label(u + 'pc')
    fb.op('JSLt', a=pfloor, b=floor, offset=u + 'pf')
    fb.op('Mov', dst=pfloor, src=floor)
    fb.label(u + 'pf')
    if kit is not None:
        fb.op('JFalse', cond=kpot_ok, offset=u + 'kp_d')
        fb.op('Mul', dst=army, a=kit_eff, b=b.const('f64', BC_GO_KIT_POT_D))
        fb.op('JSGte', a=army, b=kmin, offset=u + 'kp_c')
        fb.op('Mov', dst=army, src=kmin)
        fb.label(u + 'kp_c')
        fb.op('JSGte', a=army, b=pfloor, offset=u + 'kp_d')
        fb.op('Mov', dst=pfloor, src=army)
        fb.label(u + 'kp_d')
    for bar, flr in ((pot_bar, pfloor), (kill_bar, floor)):
        ready = _uid('pvok')
        fb.op('JSGte', a=bar, b=flr, offset=ready)
        fb.op('Mov', dst=bar, src=flr)
        fb.label(ready)
    fb.op('Mov', dst=out_bar, src=kill_bar)
    fb.op('JSLte', a=kill_bar, b=pot_bar, offset=u + 'd')
    fb.op('Mov', dst=out_bar, src=pot_bar)
    fb.label(u + 'd')
    return floor


def emit_kitfit_viab(fb, b, cx, solo, kit, mc, mm_, deff, fail_lbl, m_reg, thr):
    """Block `kitfit` bypass (`fail_lbl`) unless mustered power meets `0.85 * D_eff` without `MDefenseSabotage` (`0.70` with it)."""
    u = _uid('kfv')
    fb.op('JSLte', a=deff, b=b.const('f64', 0), offset=u + 'ok')
    fb.op('Mov', dst=m_reg, src=mc)
    fb.op('JTrue', cond=solo, offset=u + 'm')
    fb.op('JSGte', a=m_reg, b=mm_, offset=u + 'm')
    fb.op('Mov', dst=m_reg, src=mm_)
    fb.label(u + 'm')
    fb.op('Mov', dst=thr, src=b.const('f64', float(BC_KITFIT_MIN_D)))
    fb.op('JFalse', cond=kit, offset=u + 'k')
    fb.op('Mov', dst=thr, src=b.const('f64', float(BC_GO_MIN_D)))
    fb.label(u + 'k')
    fb.op('Mul', dst=thr, a=thr, b=deff)
    fb.op('JSLt', a=m_reg, b=thr, offset=fail_lbl)
    fb.label(u + 'ok')


def _emit_need_bait(cx, parity_k=BC_BAIT_PARITY):
    """Standalone HL helper: `need_bait(M_eff, Da, Dg, hp, kit, urg, late, anv) -> bool`.
    True iff `!urg && !late && !anv && hp > 0.35`, AND `Da >= max(220_000, 0.30 * M_eff)`,
    AND `M_eff < parity_k * (Da + Dg_eff)` where `Dg_eff = max(0, Dg) * (0.70 if kit else 1.0) * sqrt(hp)`."""
    fb = FB(cx, [cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('f64'),
                 cx.t('bool'), cx.t('bool'), cx.t('bool'), cx.t('bool')], cx.t('bool'))
    b = B(fb)
    m_eff, da, dg, hp, kit, urg, late, anv = range(8)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JSLte', a=hp, b=b.const('f64', float(BC_FINISH_HP)), offset='end')
    fb.op('JTrue', cond=urg, offset='end')
    fb.op('JTrue', cond=late, offset='end')
    fb.op('JTrue', cond=anv, offset='end')
    fb.op('JSLte', a=hp, b=b.const('f64', float(BC_BAIT_HP_MIN)), offset='end')
    da_min = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=da_min, a=m_eff, b=b.const('f64', float(BC_BAIT_DA_SHARE)))
    f_abs = b.const('f64', float(BC_BAIT_DA_ABS))
    fb.op('JSGte', a=da_min, b=f_abs, offset='dm_ok')
    fb.op('Mov', dst=da_min, src=f_abs)
    fb.label('dm_ok')
    fb.op('JSLt', a=da, b=da_min, offset='end')
    # Clean-launch bypass:
    # 1. With MDefenseSabotage (`kit`) ready, launch immediately when beating mobile defenders by 25%+ (`M_eff >= 1.25 * Da`).
    # 2. Without `kit`, require reduced base guns (`dg <= 350k`) and crushing living defenders (`Da <= 450k`, `M_eff >= 1.50 * Da`).
    fb.op('JFalse', cond=kit, offset='cr_nk')
    fb.op('Mul', dst=da_min, a=da, b=b.const('f64', float(BC_BAIT_KIT_CRUSH_K)))
    fb.op('JSGte', a=m_eff, b=da_min, offset='end')
    fb.op('JAlways', offset='cr_no')
    fb.label('cr_nk')
    fb.op('JSGt', a=dg, b=b.const('f64', float(BC_BAIT_CRUSH_DG_MAX)), offset='cr_no')
    fb.op('JSGt', a=da, b=b.const('f64', float(BC_BAIT_CRUSH_DA_MAX)), offset='cr_no')
    fb.op('Mul', dst=da_min, a=da, b=b.const('f64', float(BC_BAIT_CRUSH_K)))
    fb.op('JSGte', a=m_eff, b=da_min, offset='end')
    fb.label('cr_no')
    dge = fb.reg(cx.t('f64'))
    zero = b.const('f64', 0)
    fb.op('Mov', dst=dge, src=dg)
    fb.op('JSGte', a=dge, b=zero, offset='dg_ok')
    fb.op('Mov', dst=dge, src=zero)
    fb.label('dg_ok')
    fb.op('Mul', dst=dge, a=dge, b=b.call('hxd.$Math.sqrt', hp))
    fb.op('JFalse', cond=kit, offset='nk')
    fb.op('Mul', dst=dge, a=dge, b=b.const('f64', float(BC_KIT_DG_K)))
    fb.label('nk')
    bar = fb.reg(cx.t('f64'))
    fb.op('Add', dst=bar, a=da, b=dge)
    fb.op('Mul', dst=bar, a=bar, b=b.const('f64', float(parity_k)))
    fb.op('JSGte', a=m_eff, b=bar, offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def get_need_bait(cx, helpers, parity_k=BC_BAIT_PARITY, *, new_ids=None):
    """Return cached HL function id for `_emit_need_bait(cx, parity_k)`."""
    key = ('_need_bait', float(parity_k))
    fid = helpers.get(key)
    if fid is None:
        fid = _emit_need_bait(cx, parity_k=float(parity_k))
        helpers[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_bait_hold(cx, helpers, new_ids=None):
    """Standalone HL helper (0 regs in build_bk_campaign): `(fac, ld, be, t, m_eff, dd, dg, kit, urg, late, anv) -> bool`.
    Returns True to hold Phase 1 instead of committing `p1 -> p2` when `need_bait` holds AND a live reachable bait target
    is posted in `BAIT_TGT[fac]` AND elapsed hold `< 240s` (resetting whenever `Da` drops by `>= 20%`)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction'), cx.t('ent.Entity'),
                 cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('f64'),
                 cx.t('bool'), cx.t('bool'), cx.t('bool'), cx.t('bool')], cx.t('bool'))
    b = B(fb)
    fac, ld, be, t, m_eff, dd, dg, kit, urg, late, anv = range(11)
    res, nb = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=ld, offset='end')
    fb.op('JNull', reg=be, offset='end')
    zero = b.const('f64', 0)
    da = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=da, a=dd, b=dg)
    fb.op('JSGte', a=da, b=zero, offset='da_ok')
    fb.op('Mov', dst=da, src=zero)
    fb.label('da_ok')
    hp = b.call('ent.Entity.get_lifeRatio', be)
    nb_fn = get_need_bait(cx, helpers, BC_BAIT_PARITY, new_ids=new_ids)
    fb.op('CallN', dst=nb, fun=nb_fn, args=[m_eff, da, dg, hp, kit, urg, late, anv])
    fac_d = fb.dyn(fac)
    ht_m = _global_map(fb, b, cx, BAIT_HOLD_T)
    hd_m = _global_map(fb, b, cx, BAIT_HOLD_DA)
    fb.op('JTrue', cond=nb, offset='chk_t')
    b.call('haxe.ds.ObjectMap.remove', ht_m, fac_d)
    b.call('haxe.ds.ObjectMap.remove', hd_m, fac_d)
    fb.op('JAlways', offset='end')
    fb.label('chk_t')
    btv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, BAIT_TGT), fac_d)
    fb.op('JNull', reg=btv, offset='end')
    bttv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, BAIT_TGT_T), fac_d)
    fb.op('JNull', reg=bttv, offset='end')
    age = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=age, src=bttv)
    fb.op('Sub', dst=age, a=t, b=age)
    fb.op('JSLt', a=age, b=zero, offset='end')
    fb.op('JSGt', a=age, b=b.const('f64', BC_BAIT_FRESH), offset='end')
    bte = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=bte, src=btv)
    fb.op('JNull', reg=bte, offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', bte), offset='end')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', bte), b=ld, offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.canBeAttacked', bte, fac), offset='bt_ok')
    bts = b.as_a(bte, 'ent.Structure', 'end')
    bsg = b.field(bts, 'siege')
    fb.op('JNull', reg=bsg, offset='end')
    fb.op('JEq', a=b.field(bsg, 'besiegingFaction'), b=fac, offset='bt_ok')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', bsg), b=fac, offset='end')
    fb.label('bt_ok')
    ht, el, pht = (fb.reg(cx.t('f64')) for _ in range(3))
    htv = b.call('haxe.ds.ObjectMap.get', ht_m, fac_d)
    fb.op('JNull', reg=htv, offset='bh_init')
    fb.op('SafeCast', dst=ht, src=htv)
    ptv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE_T), fb.dyn(be))
    fb.op('JNull', reg=ptv, offset='bh_el')
    fb.op('SafeCast', dst=pht, src=ptv)
    fb.op('JSLt', a=ht, b=pht, offset='bh_init')
    fb.label('bh_el')
    fb.op('Sub', dst=el, a=t, b=ht)
    fb.op('JSGte', a=el, b=b.const('f64', float(BC_BAIT_HOLD_MAX)), offset='end')
    fb.op('JAlways', offset='bh_yes')
    fb.label('bh_init')
    b.call('haxe.ds.ObjectMap.set', ht_m, fac_d, fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', hd_m, fac_d, fb.dyn(da))
    fb.op('Mov', dst=el, src=zero)
    fb.label('bh_yes')
    fb.op('Bool', dst=res, value=True)
    if helpers and 'log' in helpers:
        _throttle(fb, b, cx, 'bcbhl', fac_d, 30, 'end')
        _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)),
                                              ('act', 'baithold'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', bte),
                                              ('Da', da), ('Dg', dg), ('M', m_eff), ('el', el)])
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def emit_bait_hold(fb, cx, helpers, fac, ld, be, t, m_eff, dd, dg, kit, urg, late, anv, dst, *, new_ids=None):
    """Call cached `_emit_bait_hold` into `dst` (bool reg), adding 0 extra regs to caller."""
    fid = helpers.get('_bait_hold')
    if fid is None:
        fid = _emit_bait_hold(cx, helpers, new_ids=new_ids)
        helpers['_bait_hold'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    fb.op('CallN', dst=dst, fun=fid, args=[fac, ld, be, t, m_eff, dd, dg, kit, urg, late, anv])


def _emit_late_wipe_guard(cx):
    """Standalone HL helper (0 extra regs in build_bk_campaign): `(late, kit, dda, m_val, dd, be, t) -> bool`.
    Returns True to block suicidal un-breached (`!kit`) `late=True` Phase 1->2 escalation when `Da >= 500,000`
    and `M < 0.75 * D`; stamps `KIT_WANT[be] = t` so `buying.py` prepares `MDefenseSabotage` while holding."""
    fb = FB(cx, [cx.t('bool'), cx.t('bool'), cx.t('f64'), cx.t('f64'),
                 cx.t('f64'), cx.t('ent.Entity'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    late, kit, dda, m_val, dd, be, t = range(7)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JFalse', cond=late, offset='end')
    fb.op('JTrue', cond=kit, offset='end')
    fb.op('JNull', reg=be, offset='lw_hp')
    fb.op('JSLte', a=b.call('ent.Entity.get_lifeRatio', be), b=b.const('f64', float(BC_FINISH_HP)), offset='end')
    fb.label('lw_hp')
    fb.op('JSLte', a=dd, b=b.const('f64', 0), offset='end')
    fb.op('JSLt', a=dda, b=b.const('f64', float(BC_LATE_WIPE_DA)), offset='end')
    req = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=req, a=dd, b=b.const('f64', float(BC_LATE_WIPE_K)))
    fb.op('JSGte', a=m_val, b=req, offset='end')
    fb.op('JNull', reg=be, offset='lw_ok')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KIT_WANT), fb.dyn(be), fb.dyn(t))
    fb.label('lw_ok')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def emit_late_wipe_guard(fb, cx, helpers, late, kit, dda, m_val, dd, be, t, dst, *, new_ids=None):
    """Call cached `_emit_late_wipe_guard` into `dst` (bool reg), adding 0 extra regs to caller."""
    fid = helpers.get('_late_wipe_g')
    if fid is None:
        fid = _emit_late_wipe_guard(cx)
        helpers['_late_wipe_g'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    fb.op('CallN', dst=dst, fun=fid, args=[late, kit, dda, m_val, dd, be, t])


def _emit_go_bait_kfl(cx, helpers, arg_types, new_ids=None):
    """Standalone HL helper for `go.py` ring commit (0 regs in build_bk_campaign):
    `(fac, be, rsum, kda, dg, kfl) -> f64`. When `need_bait` (at `BC_BAIT_GO_PARITY = 1.10`) holds on the ring,
    raises `kfl` to `max(kfl, 1.10 * (kda + dg_eff))` (> `rsum`) so `kfl` is unmet instead of suicide-committing."""
    fb = FB(cx, arg_types, cx.t('f64'))
    b = B(fb)
    fac, be, rsum, kda, dg, kfl = range(6)
    ret = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ret, src=kfl)
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=be, offset='end')
    fac_d = fb.dyn(fac)
    # If no bait village is posted OR the Phase-1 bait-hold cap already elapsed, let the Phase-2 wave commit.
    btv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, BAIT_TGT), fac_d)
    fb.op('JNull', reg=btv, offset='end')
    htv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, BAIT_HOLD_T), fac_d)
    fb.op('JNull', reg=htv, offset='gk_go')
    ht, el = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ht, src=htv)
    fb.op('Sub', dst=el, a=b.field(_state(fb, b, cx), 'time'), b=ht)
    fb.op('JSGte', a=el, b=b.const('f64', float(BC_BAIT_HOLD_MAX)), offset='end')
    fb.label('gk_go')
    kit, urg, late, anv, nb = (fb.reg(cx.t('bool')) for _ in range(5))
    for dst_r, mname, lbl in ((kit, 'bckit', 'gk_k'), (urg, 'bcurg', 'gk_u'),
                              (late, 'bclate', 'gk_l'), (anv, 'bcanv', 'gk_a')):
        fb.op('Bool', dst=dst_r, value=False)
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mname), fac_d)
        fb.op('JNull', reg=mv, offset=lbl)
        fb.op('SafeCast', dst=dst_r, src=mv)
        fb.label(lbl)
    hp = b.call('ent.Entity.get_lifeRatio', be)
    nb_fn = get_need_bait(cx, helpers, BC_BAIT_GO_PARITY, new_ids=new_ids)
    fb.op('CallN', dst=nb, fun=nb_fn, args=[rsum, kda, dg, hp, kit, urg, late, anv])
    fb.op('JFalse', cond=nb, offset='end')
    dge, req = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    zero = b.const('f64', 0)
    fb.op('Mov', dst=dge, src=dg)
    fb.op('JSGte', a=dge, b=zero, offset='dg_ok')
    fb.op('Mov', dst=dge, src=zero)
    fb.label('dg_ok')
    fb.op('Mul', dst=dge, a=dge, b=b.call('hxd.$Math.sqrt', hp))
    fb.op('JFalse', cond=kit, offset='nk')
    fb.op('Mul', dst=dge, a=dge, b=b.const('f64', float(BC_KIT_DG_K)))
    fb.label('nk')
    fb.op('Add', dst=req, a=kda, b=dge)
    fb.op('Mul', dst=req, a=req, b=b.const('f64', float(BC_BAIT_GO_PARITY)))
    fb.op('JSGte', a=ret, b=req, offset='end')
    fb.op('Mov', dst=ret, src=req)
    fb.label('end')
    fb.op('Ret', ret=ret)
    return fb.build()


def _emit_last_gasp(cx, helpers):
    """Standalone HL helper (0 extra regs in build_bk_campaign): `(be, dx) -> bool`.
    True when `be` is alive with `lifeRatio <= BC_LAST_GASP_HP` (0.025), `dx` is alive within `BC_LAST_GASP_R` (150u)
    of `be`, `dx.lifeRatio >= BC_LAST_GASP_LIFE` (0.15), and `!wormonly`."""
    fb = FB(cx, [cx.t('ent.Entity'), cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    be, dx = 0, 1
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=be, offset='end')
    fb.op('JNull', reg=dx, offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', be), offset='end')
    fb.op('JSGt', a=b.call('ent.Entity.get_lifeRatio', be), b=b.const('f64', float(BC_LAST_GASP_HP)), offset='end')
    dxe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=dxe, src=dx)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', dxe), offset='end')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', dxe, be), b=b.const('f64', float(BC_LAST_GASP_R)), offset='end')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', dxe), b=b.const('f64', float(BC_LAST_GASP_LIFE)), offset='end')
    r = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=r, fun=helpers['wormonly'], arg0=dxe)
    fb.op('JTrue', cond=r, offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def get_last_gasp(cx, helpers, *, new_ids=None):
    """Return cached HL function id for `_emit_last_gasp(cx, helpers)`."""
    fid = helpers.get('_last_gasp')
    if fid is None:
        fid = _emit_last_gasp(cx, helpers)
        helpers['_last_gasp'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def emit_last_gasp(fb, cx, helpers, be, dx, dst, *, new_ids=None):
    """Call cached `_emit_last_gasp` into `dst` (bool reg), adding 0 extra regs to caller."""
    fid = get_last_gasp(cx, helpers, new_ids=new_ids)
    fb.op('Call2', dst=dst, fun=fid, arg0=be, arg1=dx)


def _emit_last_gasp_why(cx, helpers, *, take=False, new_ids=None):
    """Standalone HL helper (0 extra regs in build_bk_campaign): `(orders, be, dx, why) -> bool`.
    True when `_emit_last_gasp(be, dx)` holds, `why` is `'starved'`, `'hold'`, `'refill'`, `'dying'`, or `'busy'`
    on a vanilla `RESUPPLY` order, and `!striking && !occhold`. When `take=True`, also strips any foreign order
    (`_take_army`) off `dx`."""
    fb = FB(cx, [cx.t('hl.types.ArrayObj'), cx.t('ent.Entity'), cx.t('ent.Army'), cx.t('String')], cx.t('bool'))
    b = B(fb)
    orders, be, dx, why = 0, 1, 2, 3
    res, r = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=why, offset='end')
    lg_fn = get_last_gasp(cx, helpers, new_ids=new_ids)
    fb.op('Call2', dst=r, fun=lg_fn, arg0=be, arg1=dx)
    fb.op('JFalse', cond=r, offset='end')
    i0 = b.const('i32', 0)
    ot = fb.reg(cx.t('i32'))
    oo = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('Mov', dst=ot, src=b.const('i32', -1))
    fb.op('Null', dst=oo)
    for w_ in ('starved', 'hold', 'refill', 'dying'):
        fb.op('JEq', a=b.call('String.__compare', why, fb.dyn(fb.string(w_))), b=i0, offset='lg_ref')
    fb.op('JNotEq', a=b.call('String.__compare', why, fb.dyn(fb.string('busy'))), b=i0, offset='end')
    _foreign_order(fb, b, cx, orders, dx, 'lg_bz', ot, oo)
    fb.op('JAlways', offset='end')
    fb.label('lg_bz')
    fb.op('JNotEq', a=ot, b=b.const('i32', RESUPPLY), offset='end')
    fb.op('JAlways', offset='lg_chk')
    fb.label('lg_ref')
    if take:
        _foreign_order(fb, b, cx, orders, dx, 'lg_chk', ot, oo)
    fb.label('lg_chk')
    dxe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=dxe, src=dx)
    fb.op('Call1', dst=r, fun=helpers['striking'], arg0=dxe)
    fb.op('JTrue', cond=r, offset='end')
    fb.op('Call1', dst=r, fun=helpers['occhold'], arg0=dx)
    fb.op('JTrue', cond=r, offset='end')
    if take:
        fb.op('JNull', reg=oo, offset='lg_ok')
        _take_army(fb, b, cx, oo, dx)
        fb.label('lg_ok')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def emit_last_gasp_why(fb, cx, helpers, orders, be, dx, why, dst, *, take=False, new_ids=None):
    """Call cached `_emit_last_gasp_why` into `dst` (bool reg), adding 0 extra regs to caller."""
    key = '_last_gasp_why_t' if take else '_last_gasp_why'
    fid = helpers.get(key)
    if fid is None:
        fid = _emit_last_gasp_why(cx, helpers, take=take, new_ids=new_ids)
        helpers[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
        if '_last_gasp' in helpers:
            new_ids.add(helpers['_last_gasp'])
    fb.op('Call4', dst=dst, fun=fid, arg0=orders, arg1=be, arg2=dx, arg3=why)


def _emit_coup_ready(cx, helpers):
    """Standalone HL helper (0 extra regs in build_bk_campaign): `(be, dx) -> bool`.
    True when `be` is alive with `lifeRatio <= BC_FINISH_HP` (0.08), `dx` is alive within `BC_COUP_DIST` (160u) of `be`,
    `!wormonly`, and either last-gasp (`be.lifeRatio <= BC_LAST_GASP_HP` 0.025 and `dist <= BC_LAST_GASP_R` 150u:
    `dx.lifeRatio >= BC_LAST_GASP_LIFE` 0.15 with supply floor relaxed to 0.0) or standard coup (`dx.lifeRatio >=
    BC_COUP_LIFE` 0.35 and `maxSupply <= 0 || supply >= BC_COUP_SUP * maxSupply` 0.15)."""
    fb = FB(cx, [cx.t('ent.Entity'), cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    be, dx = 0, 1
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=be, offset='end')
    fb.op('JNull', reg=dx, offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', be), offset='end')
    bhp = b.call('ent.Entity.get_lifeRatio', be)
    fb.op('JSGt', a=bhp, b=b.const('f64', float(BC_FINISH_HP)), offset='end')
    dxe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=dxe, src=dx)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', dxe), offset='end')
    dist = b.call('ent.Entity.getDistTo', dxe, be)
    fb.op('JSGt', a=dist, b=b.const('f64', float(BC_COUP_DIST)), offset='end')
    uhp = b.call('ent.Entity.get_lifeRatio', dxe)
    fb.op('JSGt', a=bhp, b=b.const('f64', float(BC_LAST_GASP_HP)), offset='std')
    fb.op('JSGt', a=dist, b=b.const('f64', float(BC_LAST_GASP_R)), offset='std')
    fb.op('JSLt', a=uhp, b=b.const('f64', float(BC_LAST_GASP_LIFE)), offset='end')
    fb.op('JAlways', offset='sup_ok')
    fb.label('std')
    fb.op('JSLt', a=uhp, b=b.const('f64', float(BC_COUP_LIFE)), offset='end')
    ms = b.call('ent.Army.get_maxSupply', dx)
    fb.op('JSLte', a=ms, b=b.const('f64', 0), offset='sup_ok')
    req_s = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=req_s, a=ms, b=b.const('f64', float(BC_COUP_SUP)))
    fb.op('JSLt', a=b.call('ent.Army.get_supply', dx), b=req_s, offset='end')
    fb.label('sup_ok')
    r = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=r, fun=helpers['wormonly'], arg0=dxe)
    fb.op('JTrue', cond=r, offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def get_coup_ready(cx, helpers, *, new_ids=None):
    """Return cached HL function id for `_emit_coup_ready(cx, helpers)`."""
    fid = helpers.get('_coup_ready')
    if fid is None:
        fid = _emit_coup_ready(cx, helpers)
        helpers['_coup_ready'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def emit_coup_ready(fb, cx, helpers, be, dx, dst, *, new_ids=None):
    """Call cached `_emit_coup_ready` into `dst` (bool reg), adding 0 extra regs to caller."""
    fid = get_coup_ready(cx, helpers, new_ids=new_ids)
    fb.op('Call2', dst=dst, fun=fid, arg0=be, arg1=dx)


def _emit_coup_refill(cx, helpers, *, new_ids=None):
    """Standalone HL helper (0 extra regs in build_bk_campaign): `(orders, be, dx, t, why) -> bool`.
    When `_ready_gate` rejects `dx` with `why == 'refill'` (or `why == 'busy'` on a vanilla `RESUPPLY` order), or
    under last-gasp (`be.lifeRatio <= BC_LAST_GASP_HP` and `dist(dx, be) <= BC_LAST_GASP_R`) also with `why` in
    `('starved', 'hold', 'dying')`, and `_emit_coup_ready(be, dx)` holds, verifies `!striking`, `!occhold` (plus
    `!flee_owned` for non-last-gasp `RESUPPLY`), takes any foreign order off `dx`, and returns True to admit `dx`
    straight into the live strike on `be`."""
    fb = FB(cx, [cx.t('hl.types.ArrayObj'), cx.t('ent.Entity'), cx.t('ent.Army'),
                 cx.t('f64'), cx.t('String')], cx.t('bool'))
    b = B(fb)
    orders, be, dx, t, why = range(5)
    res, r, lg = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=why, offset='end')
    cr_fn = get_coup_ready(cx, helpers, new_ids=new_ids)
    fb.op('Call2', dst=r, fun=cr_fn, arg0=be, arg1=dx)
    fb.op('JFalse', cond=r, offset='end')
    dxe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=dxe, src=dx)
    fb.op('Bool', dst=lg, value=False)
    fb.op('JSGt', a=b.call('ent.Entity.get_lifeRatio', be), b=b.const('f64', float(BC_LAST_GASP_HP)), offset='cr_nlg')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', dxe, be), b=b.const('f64', float(BC_LAST_GASP_R)), offset='cr_nlg')
    fb.op('Bool', dst=lg, value=True)
    fb.label('cr_nlg')
    i0 = b.const('i32', 0)
    ot = fb.reg(cx.t('i32'))
    oo = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('Mov', dst=ot, src=b.const('i32', -1))
    fb.op('Null', dst=oo)
    fb.op('JEq', a=b.call('String.__compare', why, fb.dyn(fb.string('refill'))), b=i0, offset='cr_ref')
    fb.op('JEq', a=b.call('String.__compare', why, fb.dyn(fb.string('busy'))), b=i0, offset='cr_b')
    fb.op('JFalse', cond=lg, offset='end')
    for w_ in ('starved', 'hold', 'dying'):
        fb.op('JEq', a=b.call('String.__compare', why, fb.dyn(fb.string(w_))), b=i0, offset='cr_ref')
    fb.op('JAlways', offset='end')
    fb.label('cr_b')
    _foreign_order(fb, b, cx, orders, dx, 'cr_bz', ot, oo)
    fb.op('JAlways', offset='end')
    fb.label('cr_bz')
    fb.op('JNotEq', a=ot, b=b.const('i32', RESUPPLY), offset='end')
    fb.op('JTrue', cond=lg, offset='cr_chk')
    flee_owned(fb, b, cx, dx, t, 'cr_chk')
    fb.op('JAlways', offset='end')
    fb.label('cr_ref')
    _foreign_order(fb, b, cx, orders, dx, 'cr_chk', ot, oo)
    fb.label('cr_chk')
    fb.op('Call1', dst=r, fun=helpers['striking'], arg0=dxe)
    fb.op('JTrue', cond=r, offset='end')
    fb.op('Call1', dst=r, fun=helpers['occhold'], arg0=dx)
    fb.op('JTrue', cond=r, offset='end')
    fb.op('JNull', reg=oo, offset='cr_ok')
    _take_army(fb, b, cx, oo, dx)
    fb.label('cr_ok')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def emit_coup_refill(fb, cx, helpers, orders, be, dx, t, why, dst, *, new_ids=None):
    """Call cached `_emit_coup_refill` into `dst` (bool reg), adding 0 extra regs to caller."""
    fid = helpers.get('_coup_refill')
    if fid is None:
        fid = _emit_coup_refill(cx, helpers, new_ids=new_ids)
        helpers['_coup_refill'] = fid
    if new_ids is not None:
        new_ids.add(fid)
        if '_coup_ready' in helpers:
            new_ids.add(helpers['_coup_ready'])
    fb.op('CallN', dst=dst, fun=fid, args=[orders, be, dx, t, why])
