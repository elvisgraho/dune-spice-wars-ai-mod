"""Off-land supply-floor withdrawal (retreat stage `_rt_supfloor` and unit-level Resupply release `_sup_floor_release`).

Prevents deep-desert starvation wipes by withdrawing off-land combat units *before* supply drops below the return-walk
cost (`max(SUP_FLOOR_MIN, land_dist * SUP_WALK + SUP_FLOOR_MARGIN)`, capped at `SUP_FLOOR_MAX_SHARE * maxSupply`) when
no friendly Supply Drop is active on the unit's zone and the unit is not in an imminent-kill final push on a target
Main Base (< SUP_FLOOR_BASE_HP)."""
from rules.common import *  # noqa: F401,F403
from rules.common import _take
from rules.armyclaims import _bk_target
from rules import bkstate as bks
from rules.heal.rcause import rc_note

SUP_FLOOR_MIN = 20.0        # minimum absolute supply floor off-land
SUP_FLOOR_MARGIN = 18.0     # safety margin above straight-line return-walk cost (land_dist * SUP_WALK)
SUP_FLOOR_MAX_SHARE = 0.85  # cap floor at 85% of maxSupply so low-cap units do not bounce at full supply
SUP_FLOOR_BASE_HP = 0.25    # exempt imminent-kill final push when target Main Base HP < 25%
SUP_FLOOR_SHARE = 0.50      # warzone withdrawal when >= 50% of supply-using off-land combat power is below floor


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


def _sup_below_floor(fb, b, cx, fac, a, land, low_lbl, ok_lbl):
    """Jump to `low_lbl` when off-land non-mech combat army `a` is losing supply, has no active friendly Supply Drop on
    its zone, is below `min(max(SUP_FLOOR_MIN, land_dist * SUP_WALK + SUP_FLOOR_MARGIN), SUP_FLOOR_MAX_SHARE * maxSup)`,
    and can still survive the walk home (not already doomed); else jump to `ok_lbl`."""
    nd_ok, fl_ok, cap_ok = _uid('sfnd'), _uid('sffl'), _uid('sfcp')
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
    fb.op('Add', dst=fl, a=wn, b=b.const('f64', SUP_FLOOR_MARGIN))
    fb.op('JSGte', a=fl, b=b.const('f64', SUP_FLOOR_MIN), offset=fl_ok)
    fb.op('Mov', dst=fl, src=b.const('f64', SUP_FLOOR_MIN))
    fb.label(fl_ok)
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
    active Supply Drop (and not in an imminent-kill final push on a target Main Base < 25% HP)."""
    (fb, zforce, b, cx, pw, land, bal, helpers, raw,) = _take(rc, 'fb zforce b cx pw land bal helpers raw')
    end, scan, lp, done, low = (_uid('sfe'), _uid('sfs'), _uid('sflp'), _uid('sfdn'), _uid('sfhi'))
    g = fb.try_()
    fb.op('JTrue', cond=zforce, offset=end)
    fb.op('JNull', reg=0, offset=end)
    fb.op('JNull', reg=1, offset=end)
    c = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=c, offset=end)
    cxp, cyp = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cxp, src=b.field(c, 'x'))
    fb.op('Mov', dst=cyp, src=b.field(c, 'y'))
    _near_dying_base(fb, b, cx, 1, cxp, cyp, end, scan)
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
    _sup_below_floor(fb, b, cx, 1, a, land, low, lp)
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
