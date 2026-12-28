"""Off-land supply-floor withdrawal (retreat stage `_rt_supfloor` and unit-level Resupply release `_sup_floor_release`).

Prevents deep-desert starvation wipes by withdrawing off-land combat units *before* supply drops below the return-walk
cost (`max(SUP_FLOOR_MIN, land_dist * SUP_WALK + SUP_FLOOR_MARGIN)`, capped at `SUP_FLOOR_MAX_SHARE * maxSupply`) when
no friendly Supply Drop is active on the unit's zone and the unit is not in an imminent-kill final push on a target
Main Base (< SUP_FLOOR_BASE_HP). When a ready held/locked Supply Drop covers the engagement, the floor relaxes to
emergency-only `SUP_FLOOR_MIN` (20.0) so `sdrop.py` gets to cast first; when the unit is actively occupying a village
or in a crushing village siege (`raw >= SUP_FLOOR_CRUSH`), the floor relaxes to `SUP_FLOOR_CAP` (8.0) so winning
Annexes/Pillages finish before capture restores supply."""
from rules.common import *  # noqa: F401,F403
from rules.common import _global_map, _take
from rules.armyclaims import _bk_target
from rules import bkstate as bks
from rules.heal.rcause import rc_note

SUP_FLOOR_MIN = 20.0        # minimum absolute supply floor off-land (emergency floor below sdrop's 35% trigger)
SUP_FLOOR_CAP = 8.0         # emergency-only floor while actively occupying a village or in a crushing village siege
SUP_FLOOR_MARGIN = 18.0     # safety margin above straight-line return-walk cost (land_dist * SUP_WALK)
SUP_FLOOR_MAX_SHARE = 0.85  # cap floor at 85% of maxSupply so low-cap units do not bounce at full supply
SUP_FLOOR_BASE_HP = 0.25    # exempt imminent-kill final push when target Main Base HP < 25%
SUP_FLOOR_SHARE = 0.50      # warzone withdrawal when >= 50% of supply-using off-land combat power is below floor
SUP_FLOOR_CRUSH = 2.0       # warzone raw advantage threshold to exempt finishing enemy village sieges above SUP_FLOOR_MIN
SUP_FLOOR_NEUT_RAW = 0.99   # warzone raw threshold for uncontested neutral village sieges (Warzone sets raw == 1.0)


def _near_dying_base(fb, b, cx, fac, x, y, yes_lbl, no_lbl):
    """Jump to `yes_lbl` when `(x, y)` is within `BK_BAL_R` of `fac`'s live campaign target Main Base with HP < 25%."""
    dx, dy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    ld = _bk_target(fb, b, cx, fac, no_lbl)
    be = bks.camp_base(fb, b, cx, fac, ld, no_lbl)
    fb.op('JNull', reg=be, offset=no_lbl)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', be), offset=no_lbl)
    _dist2(fb, b, be, x, y, dx, dy)
    fb.op('JSGt', a=dx, b=b.const('f64', BK_BAL_R * BK_BAL_R), offset=no_lbl)
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', be), b=_ratio(fb, b, SUP_FLOOR_BASE_HP), offset=no_lbl)
    fb.op('JAlways', offset=yes_lbl)


def _is_occupying_village(fb, b, cx, fac, a, yes_lbl, no_lbl):
    """Jump to `yes_lbl` when army `a` is actively occupying a non-main-base structure (village Annex/Liberate/Pillage)
    for `fac`; else jump to `no_lbl`."""
    oc = b.field(a, 'occupiedStructure')
    fb.op('JNull', reg=oc, offset=no_lbl)
    fb.op('JTrue', cond=b.call('ent.Structure.get_isActiveMainBase', oc), offset=no_lbl)
    sg = b.field(oc, 'siege')
    fb.op('JNull', reg=sg, offset=no_lbl)
    fb.op('JNull', reg=b.field(sg, 'occupationAction'), offset=no_lbl)
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset=no_lbl)
    fb.op('JAlways', offset=yes_lbl)


def _has_held_drop(fb, b, cx, fac, a, yes_lbl, no_lbl):
    """Jump to `yes_lbl` when `fac` holds a fresh ready `MSupplyDrop` (`DROP_HELD` or `DROP_CAMP` within `SD_FRESH`)
    covering army `a`: either `DROP_LOCK[fac]` covers `a`'s order, OR `a` is near `fac`'s live Phase 1-3 campaign
    target Main Base (within `BK_BAL_R`) or participating in its active Phase-2 `STRIKE`; else jump to `no_lbl`."""
    chk_camp, chk_lk, chk_snt = _uid('sfhc'), _uid('sfhl'), _uid('sfhn')
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    ts = fb.reg(cx.t('f64'))
    # Must hold a fresh ready Supply Drop (`DROP_HELD` or `DROP_CAMP` within SD_FRESH)
    hv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_HELD), fb.dyn(fac))
    fb.op('JNull', reg=hv, offset=chk_camp)
    fb.op('SafeCast', dst=ts, src=hv)
    fb.op('Sub', dst=ts, a=now, b=ts)
    fb.op('JSLte', a=ts, b=b.const('f64', SD_FRESH), offset=chk_lk)
    fb.label(chk_camp)
    cv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_CAMP), fb.dyn(fac))
    fb.op('JNull', reg=cv, offset=no_lbl)
    fb.op('SafeCast', dst=ts, src=cv)
    fb.op('Sub', dst=ts, a=now, b=ts)
    fb.op('JSGt', a=ts, b=b.const('f64', SD_FRESH), offset=no_lbl)
    fb.label(chk_lk)
    # 1. Locked order covering `a`
    lk_n = _uid('sfln')
    lkv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_LOCK), fb.dyn(fac))
    fb.op('JNull', reg=lkv, offset=lk_n)
    lko = b.as_a(lkv, 'logic.ai.AIOrder', lk_n)
    lku = b.field(lko, 'units')
    fb.op('JNull', reg=lku, offset=lk_n)
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', lku, fb.dyn(a)), offset=yes_lbl)
    fb.label(lk_n)
    # 2. Live Phase 1-3 campaign target Main Base: near `be` (<= BK_BAL_R) OR active Phase-2 STRIKE participant
    ld = _bk_target(fb, b, cx, fac, no_lbl)
    be = bks.camp_base(fb, b, cx, fac, ld, no_lbl)
    fb.op('JNull', reg=be, offset=no_lbl)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', be), offset=no_lbl)
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(be))
    fb.op('JNull', reg=pv, offset=no_lbl)
    ph = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ph, src=pv)
    fb.op('JSLt', a=ph, b=b.const('i32', 1), offset=no_lbl)
    fb.op('JSGt', a=ph, b=b.const('i32', 3), offset=no_lbl)
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SEEN), fb.dyn(be))
    fb.op('JNull', reg=sv, offset=no_lbl)
    fb.op('SafeCast', dst=ts, src=sv)
    fb.op('Sub', dst=ts, a=now, b=ts)
    fb.op('JSGt', a=ts, b=b.const('f64', BK_LIVE_T), offset=no_lbl)
    dx, dy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _dist2(fb, b, be, b.field(a, 'posx'), b.field(a, 'posy'), dx, dy)
    fb.op('JSLte', a=dx, b=b.const('f64', BK_BAL_R * BK_BAL_R), offset=yes_lbl)
    # Active Phase-2 STRIKE participant (marcher or freshly direct-razed)
    fb.op('JNotEq', a=ph, b=b.const('i32', 2), offset=no_lbl)
    gov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO), fb.dyn(be))
    fb.op('JNull', reg=gov, offset=no_lbl)
    skv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be))
    fb.op('JNull', reg=skv, offset=no_lbl)
    go_t, sk_t = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=go_t, src=gov)
    fb.op('SafeCast', dst=sk_t, src=skv)
    fb.op('JSLt', a=sk_t, b=go_t, offset=no_lbl)
    bks.march_member(fb, b, cx, a, yes_lbl, chk_snt, be=be, fac=fac)
    fb.label(chk_snt)
    sntv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SENT), fb.dyn(a))
    fb.op('JNull', reg=sntv, offset=no_lbl)
    fb.op('SafeCast', dst=ts, src=sntv)
    fb.op('Sub', dst=ts, a=now, b=ts)
    fb.op('JSLte', a=ts, b=b.const('f64', DR_HOLD_T), offset=yes_lbl)
    fb.op('JAlways', offset=no_lbl)


def _wz_crushing_village_siege(fb, b, cx, fac, cxp, cyp, raw, yes_lbl, no_lbl):
    """Jump to `yes_lbl` when the warzone centroid `(cxp, cyp)` is within `SITE_WZ_R` of a live non-owned village
    that is either an uncontested neutral village (`owner == null` and `raw >= SUP_FLOOR_NEUT_RAW`, since `Warzone`
    sets `raw == 1.0` when no rival faction is present) or an enemy village under a crushing siege
    (`raw >= SUP_FLOOR_CRUSH`); else jump to `no_lbl`."""
    lp, chk_d = _uid('sfvl'), _uid('sfvd')
    fb.op('JSLt', a=raw, b=_ratio(fb, b, SUP_FLOOR_NEUT_RAW), offset=no_lbl)
    vs = b.field(_state(fb, b, cx), 'villages')
    fb.op('JNull', reg=vs, offset=no_lbl)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    n = b.field(vs, 'length')
    ve = fb.reg(cx.t('ent.Entity'))
    dx, dy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    vr2 = b.const('f64', SITE_WZ_R * SITE_WZ_R)
    crush_r = _ratio(fb, b, SUP_FLOOR_CRUSH)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=no_lbl)
    fb.op('Mov', dst=ve, src=b.cast(b.call('hl.types.ArrayObj.getDyn', vs, i), 'ent.Entity'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=ve, offset=lp)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ve), offset=lp)
    own = b.call('ent.Entity.get_owner', ve)
    fb.op('JNull', reg=own, offset=chk_d)
    fb.op('JEq', a=own, b=fac, offset=lp)
    fb.op('JSLt', a=raw, b=crush_r, offset=lp)
    fb.label(chk_d)
    _dist2(fb, b, ve, cxp, cyp, dx, dy)
    fb.op('JSLte', a=dx, b=vr2, offset=yes_lbl)
    fb.op('JAlways', offset=lp)


def _sup_below_floor(fb, b, cx, fac, a, land, low_lbl, ok_lbl, emerg_only=None):
    """Jump to `low_lbl` when off-land non-mech combat army `a` is losing supply, has no active friendly Supply Drop on
    its zone, is below `min(max(SUP_FLOOR_MIN, land_dist * SUP_WALK + SUP_FLOOR_MARGIN), SUP_FLOOR_MAX_SHARE * maxSup)`
    (relaxed to `SUP_FLOOR_CAP` when `emerg_only` is True or `a` is actively occupying a village, or `SUP_FLOOR_MIN`
    when `fac` holds a ready Supply Drop covering `a`), and can still survive the walk home (not already doomed); else
    jump to `ok_lbl`."""
    nd_ok, fl_cap, fl_set, chk_drop, calc_w, fl_ok, cap_ok = (
        _uid('sfnd'), _uid('sffc'), _uid('sffs'), _uid('sfcd'), _uid('sfcw'), _uid('sffl'), _uid('sfcp')
    )
    fb.op('JNull', reg=a, offset=ok_lbl)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=ok_lbl)
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', a), offset=ok_lbl)
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', a), offset=ok_lbl)
    z = b.call('ent.Entity.get_zone', a)
    fb.op('JNull', reg=z, offset=ok_lbl)
    fb.op('JEq', a=b.field(z, 'owner'), b=fac, offset=ok_lbl)
    dv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, bks.DROP_ZONES, fac), fb.dyn(z))
    fb.op('JNull', reg=dv, offset=nd_ok)
    exp = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=exp, src=dv)
    fb.op('JSGt', a=exp, b=b.field(_state(fb, b, cx), 'time'), offset=ok_lbl)
    fb.label(nd_ok)
    ent = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ent, src=a)
    d = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=d, fun=land, arg0=fac, arg1=ent)
    fb.op('JSGte', a=d, b=b.const('f64', 1 << 29), offset=ok_lbl)
    walk = _ratio(fb, b, SUP_WALK)
    wn, fl, ms, sup = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mul', dst=wn, a=d, b=walk)
    fb.op('Mov', dst=fl, src=b.const('f64', SUP_FLOOR_MIN))
    if emerg_only is not None:
        fb.op('JTrue', cond=emerg_only, offset=fl_cap)
    _is_occupying_village(fb, b, cx, fac, a, fl_cap, chk_drop)
    fb.label(chk_drop)
    _has_held_drop(fb, b, cx, fac, a, fl_set, calc_w)
    fb.label(calc_w)
    fb.op('Add', dst=fl, a=wn, b=b.const('f64', SUP_FLOOR_MARGIN))
    fb.op('JSGte', a=fl, b=b.const('f64', SUP_FLOOR_MIN), offset=fl_ok)
    fb.op('Mov', dst=fl, src=b.const('f64', SUP_FLOOR_MIN))
    fb.label(fl_ok)
    fb.op('JAlways', offset=fl_set)
    fb.label(fl_cap)
    fb.op('Mov', dst=fl, src=b.const('f64', SUP_FLOOR_CAP))
    fb.label(fl_set)
    fb.op('Mov', dst=ms, src=b.call('ent.Army.get_maxSupply', a))
    fb.op('JSLte', a=ms, b=b.const('f64', 0), offset=ok_lbl)
    fb.op('Mul', dst=ms, a=ms, b=_ratio(fb, b, SUP_FLOOR_MAX_SHARE))
    fb.op('JSLte', a=fl, b=ms, offset=cap_ok)
    fb.op('Mov', dst=fl, src=ms)
    fb.label(cap_ok)
    fb.op('Mov', dst=sup, src=b.call('ent.Army.get_supply', a))
    fb.op('JSGte', a=sup, b=fl, offset=ok_lbl)
    # Already doomed (dry stretch >= DRY_DEATH_D * lifeRatio): walking home kills it, leave to doomed-hold logic
    fb.op('JSGte', a=sup, b=wn, offset=low_lbl)
    dry, dlim = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dry, a=wn, b=sup)
    fb.op('SDiv', dst=dry, a=dry, b=walk)
    fb.op('Mul', dst=dlim, a=b.call('ent.Entity.get_lifeRatio', a), b=b.const('f64', DRY_DEATH_D))
    fb.op('JSGte', a=dry, b=dlim, offset=ok_lbl)
    fb.op('JAlways', offset=low_lbl)


def _sup_floor_release(fb, b, cx, a, land, rel_lbl, ok_lbl):
    """Unit-level Resupply release (heal/picks.py): jump to `rel_lbl` if off-land army `a` is below the supply floor
    and not in an imminent-kill final base push (< 25% HP); else jump to `ok_lbl`."""
    chk = _uid('sfr')
    fac = b.call('ent.Entity.get_owner', a)
    fb.op('JNull', reg=fac, offset=ok_lbl)
    _near_dying_base(fb, b, cx, fac, b.field(a, 'posx'), b.field(a, 'posy'), ok_lbl, chk)
    fb.label(chk)
    _sup_below_floor(fb, b, cx, fac, a, land, rel_lbl, ok_lbl)


def _rt_supfloor(rc):
    """Judge: force warzone withdrawal (`bal = 0`, `zforce = True`, `rlatch`, `rc = supfloor`) when >= SUP_FLOOR_SHARE
    of our off-land supply-using combat power in the warzone has dropped below the return-walk supply floor without an
    active Supply Drop (and not in an imminent-kill final push on a target Main Base < 25% HP). Crushing village sieges
    (`raw >= SUP_FLOOR_CRUSH`) and active village occupations only trigger at emergency `SUP_FLOOR_CAP` (8.0);
    engagements covered by a ready held/locked Supply Drop trigger at `SUP_FLOOR_MIN` (20.0)."""
    (fb, zforce, b, cx, pw, land, bal, helpers, raw,) = _take(rc, 'fb zforce b cx pw land bal helpers raw')
    end, chk_cr, cr_yes, scan, lp, done, low = (
        _uid('sfe'), _uid('sfcc'), _uid('sfcy'), _uid('sfs'), _uid('sflp'), _uid('sfdn'), _uid('sfhi')
    )
    g = fb.try_()
    fb.op('JTrue', cond=zforce, offset=end)
    fb.op('JNull', reg=0, offset=end)
    fb.op('JNull', reg=1, offset=end)
    c = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=c, offset=end)
    cxp, cyp = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cxp, src=b.field(c, 'x'))
    fb.op('Mov', dst=cyp, src=b.field(c, 'y'))
    _near_dying_base(fb, b, cx, 1, cxp, cyp, end, chk_cr)
    fb.label(chk_cr)
    wz_em = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=wz_em, value=False)
    _wz_crushing_village_siege(fb, b, cx, 1, cxp, cyp, raw, cr_yes, scan)
    fb.label(cr_yes)
    fb.op('Bool', dst=wz_em, value=True)
    fb.label(scan)
    arr, alen = _my_armies(fb, b, 1, end)
    zero = b.const('f64', 0)
    sup_tot, low_tot, dx, dy, p = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=sup_tot, src=zero)
    fb.op('Mov', dst=low_tot, src=zero)
    r2 = b.const('f64', FLEE_R * FLEE_R)
    i = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, arr, alen, i, lp, done)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=lp)
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', a), offset=lp)
    _dist2(fb, b, a, cxp, cyp, dx, dy)
    fb.op('JSGt', a=dx, b=r2, offset=lp)
    az = b.call('ent.Entity.get_zone', a)
    fb.op('JNull', reg=az, offset=lp)
    fb.op('JEq', a=b.field(az, 'owner'), b=1, offset=lp)
    fb.op('Call1', dst=p, fun=pw, arg0=a)
    fb.op('Add', dst=sup_tot, a=sup_tot, b=p)
    _sup_below_floor(fb, b, cx, 1, a, land, low, lp, emerg_only=wz_em)
    fb.label(low)
    fb.op('Add', dst=low_tot, a=low_tot, b=p)
    fb.op('JAlways', offset=lp)
    fb.label(done)
    fb.op('JSLte', a=sup_tot, b=zero, offset=end)
    fb.op('Mul', dst=p, a=sup_tot, b=_ratio(fb, b, SUP_FLOOR_SHARE))
    fb.op('JSLt', a=low_tot, b=p, offset=end)
    fb.op('Mov', dst=bal, src=zero)
    fb.op('Bool', dst=zforce, value=True)
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'rlatch', 1), fb.dyn(0),
           fb.dyn(b.field(_state(fb, b, cx), 'time')))
    rc_note(fb, b, cx, 1, 'supfloor')
    _throttle(fb, b, cx, 'supfloor', 0, 5, end)
    _log_ev(fb, b, cx, helpers, 'retreat', [('f', fb.get(1, 'kind')), ('act', 'supfloor'), ('raw%', raw),
                                            ('adj%', bal), ('x', cxp), ('y', cyp)])
    fb.label(end)
    fb.end_try(g)
