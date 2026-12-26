"""Helpers for Supply Drop targeting, neutral-pillage filtering, and starvation cluster scanning (rules/sdrop.py)."""
from rules.common import *  # noqa: F401,F403  bytecode helpers


def _zone_log(fb, b, cx, zreg):
    """Return `(zs, zid)` for logging zone `zreg`: village `ent.Entity` (null if none) and `i32` zone id (-1 if null)."""
    u = _uid('zlg')
    zs, zid = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('i32'))
    fb.op('Null', dst=zs)
    fb.op('Mov', dst=zid, src=b.const('i32', -1))
    fb.op('JNull', reg=zreg, offset=u)
    fb.op('Mov', dst=zid, src=b.field(zreg, 'id'))
    zv = b.call('ent.Zone.getVillage', zreg)
    fb.op('JNull', reg=zv, offset=u)
    fb.op('Mov', dst=zs, src=zv)
    fb.label(u)
    return zs, zid


def _small_neutral_pillage(fb, b, cx, fac, ordr, zreg, skip, pil_min):
    """Jump to `skip` when `ordr` is a small or 1-hop adjacent neutral Pillage (target zone owner null,
    siegeAction == 'Pillage', and either < `pil_min` units or < 2 zones from `fac`'s territory): never tie up
    the faction's only Supply Drop for a small or 1-hop neutral pillage."""
    u = _uid('snp')
    fb.op('JNotNull', reg=b.field(zreg, 'owner'), offset=u + 'ok')
    sa = b.cast(fb.get(ordr, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset=u + 'ok')
    fb.op('JNotEq', a=b.call('String.__compare', sa, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset=u + 'ok')
    un = b.field(ordr, 'units')
    fb.op('JNull', reg=un, offset=u + 'zd')
    fb.op('JSLt', a=b.field(un, 'length'), b=b.const('i32', pil_min), offset=skip)
    fb.label(u + 'zd')
    gd = cx.fn('ent.Zone.getDistanceToPlayerTerritory')
    gdt = [x.value for x in cx.code.types[gd.type.value].definition.args]
    pf, tr = fb.reg(gdt[1]), fb.reg(gdt[2])
    fb.op('Mov', dst=pf, src=fac)
    _box_true(fb, cx, tr)  # considerAirfields is Null<Bool>: must be boxed
    zd = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=zd, fun=gd.findex.value, arg0=zreg, arg1=pf, arg2=tr)
    fb.op('JSLt', a=zd, b=b.const('i32', 2), offset=skip)
    fb.label(u + 'ok')


def _find_starve_zone(fb, b, cx, fac, arr, arr_len, sdz, t, pw, land, supok, can_cast_zone,
                      low_share, crit_share, min_n, best_z, best_n, best_l, best_pw, none_lbl,
                      allow_two_low=False, require_short=False, short_k=1.0, min_low=2, allow_hero=False,
                      draining_cluster=False, hero_min_n=2):
    """Scan `arr` (length `arr_len`) for the best off-own-land zone with an actively draining (`isLosingSupply`)
    starving non-mech cluster (no active drop in `sdz`, passing `can_cast_zone`). Writes `(best_z, best_n, best_l,
    best_pw)`; jumps to `none_lbl` if none."""
    u = _uid('stz')
    zi, zero, sk_f = b.const('i32', 0), b.const('f64', 0), b.const('f64', short_k)
    lo_r = _ratio(fb, b, low_share)
    cr_r = _ratio(fb, b, crit_share) if crit_share is not None else None
    fb.op('Null', dst=best_z)
    fb.op('Mov', dst=best_n, src=zi)
    fb.op('Mov', dst=best_l, src=zi)
    fb.op('Mov', dst=best_pw, src=zero)
    ok_i, ik_i, zn, zl, zc = (fb.reg(cx.t('i32')) for _ in range(5))
    oae, iae = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    zpw, ir, ipw, sq = (fb.reg(cx.t('f64')) for _ in range(4))
    sok = fb.reg(cx.t('bool')) if (require_short or draining_cluster) else None
    zhero = fb.reg(cx.t('bool')) if (allow_hero or draining_cluster) else None
    zsand = fb.reg(cx.t('bool')) if (allow_two_low and not draining_cluster) else None
    if allow_hero or draining_cluster:
        fb.op('Bool', dst=zhero, value=False)
    if allow_two_low and not draining_cluster:
        fb.op('Bool', dst=zsand, value=False)
    oa = _army_loop(fb, b, arr, arr_len, ok_i, u + 'o', u + 'd')
    fb.op('JNotNull', reg=b.field(oa, 'harvestComponent'), offset=u + 'o')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', oa), offset=u + 'o')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', oa), b=zero, offset=u + 'o')
    fb.op('Mov', dst=oae, src=oa)
    oz = b.call('ent.Entity.get_zone', oae)
    fb.op('JNull', reg=oz, offset=u + 'o')
    fb.op('JEq', a=b.field(oz, 'owner'), b=fac, offset=u + 'o')
    oxp = b.call('haxe.ds.ObjectMap.get', sdz, fb.dyn(oz))
    fb.op('JNull', reg=oxp, offset=u + 'on')
    fb.op('SafeCast', dst=sq, src=oxp)
    fb.op('JSGt', a=sq, b=t, offset=u + 'o')
    fb.label(u + 'on')
    fb.op('Mov', dst=zn, src=zi)
    fb.op('Mov', dst=zl, src=zi)
    fb.op('Mov', dst=zc, src=zi)
    fb.op('Mov', dst=zpw, src=zero)
    if allow_hero or draining_cluster:
        fb.op('Bool', dst=zhero, value=False)
    if allow_two_low and not draining_cluster:
        fb.op('Bool', dst=zsand, value=False)
    ia = _army_loop(fb, b, arr, arr_len, ik_i, u + 'i', u + 'id')
    fb.op('JNotNull', reg=b.field(ia, 'harvestComponent'), offset=u + 'i')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', ia), offset=u + 'i')
    ims = b.call('ent.Army.get_maxSupply', ia)
    fb.op('JSLte', a=ims, b=zero, offset=u + 'i')
    fb.op('Mov', dst=iae, src=ia)
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', iae), b=oz, offset=u + 'i')
    fb.op('JSLt', a=ik_i, b=ok_i, offset=u + 'o')  # dedup: oz already evaluated on earlier army
    fb.op('Incr', dst=zn)
    fb.op('Call1', dst=ipw, fun=pw, arg0=ia)
    fb.op('Add', dst=zpw, a=zpw, b=ipw)
    fb.op('SDiv', dst=ir, a=b.call('ent.Army.get_supply', ia), b=ims)
    fb.op('JSGt', a=ir, b=lo_r, offset=u + 'i')
    # Only actively draining armies can starve (skips occupying units, drop-fed, allied-fed)
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', ia), offset=u + 'i')
    if draining_cluster:
        # Must be unable to walk home safely via `supok` before counting toward cluster rescue
        fb.op('Call2', dst=sq, fun=land, arg0=fac, arg1=iae)
        fb.op('Call3', dst=sok, fun=supok, arg0=ia, arg1=sq, arg2=sk_f)
        fb.op('JTrue', cond=sok, offset=u + 'i')
        fb.op('JNotNull', reg=b.field(oz, 'owner'), offset=u + 'dy')
        fb.op('JFalse', cond=b.call('ent.Entity.isOnSand', iae), offset=u + 'dc')
        fb.label(u + 'dy')
        fb.op('Incr', dst=zl)
        fb.op('JFalse', cond=b.call('ent.Unit.isHero', ia), offset=u + 'i')
        fb.op('Bool', dst=zhero, value=True)
        fb.op('JAlways', offset=u + 'i')
        fb.label(u + 'dc')
        if cr_r is not None:
            fb.op('JSGt', a=ir, b=cr_r, offset=u + 'i')
            fb.op('Incr', dst=zc)
        fb.op('JAlways', offset=u + 'i')
    else:
        if require_short:
            fb.op('Call2', dst=sq, fun=land, arg0=fac, arg1=iae)
            fb.op('Call3', dst=sok, fun=supok, arg0=ia, arg1=sq, arg2=sk_f)
            fb.op('JTrue', cond=sok, offset=u + 'i')  # can still walk home
        fb.op('Incr', dst=zl)
        if allow_two_low:
            fb.op('JFalse', cond=b.call('ent.Entity.isOnSand', iae), offset=u + 'ns')
            fb.op('Bool', dst=zsand, value=True)
            fb.label(u + 'ns')
        if allow_hero:
            fb.op('JFalse', cond=b.call('ent.Unit.isHero', ia), offset=u + 'nh')
            fb.op('JTrue', cond=b.call('ent.Entity.isOnSand', iae), offset=u + 'hy')
            fb.op('JNull', reg=b.field(oz, 'owner'), offset=u + 'nh')
            fb.label(u + 'hy')
            fb.op('Bool', dst=zhero, value=True)
            fb.label(u + 'nh')
        if cr_r is not None:
            fb.op('JSGt', a=ir, b=cr_r, offset=u + 'i')
            fb.op('Incr', dst=zc)
        fb.op('JAlways', offset=u + 'i')
    fb.label(u + 'id')
    if draining_cluster:
        fb.op('JSGte', a=zl, b=b.const('i32', min_n), offset=u + 'q')
        fb.op('JFalse', cond=zhero, offset=u + 'dh')
        fb.op('JSGte', a=zn, b=b.const('i32', hero_min_n), offset=u + 'q')
        fb.label(u + 'dh')
        fb.op('JSLt', a=zn, b=b.const('i32', min_n), offset=u + 'o')
        fb.op('JSLt', a=zc, b=b.const('i32', 2), offset=u + 'o')
        fb.op('JSGte', a=zl, b=zc, offset=u + 'q')
        fb.op('Mov', dst=zl, src=zc)
    elif allow_two_low:
        fb.op('JSLt', a=zl, b=b.const('i32', 2), offset=u + 'tl')
        # zl >= 2 shortcut: hostile/sand zone (oz.owner != fac already enforced), OR >= min_n on neutral rock, OR >= 2 at crit
        fb.op('JNotNull', reg=b.field(oz, 'owner'), offset=u + 'q')
        fb.op('JTrue', cond=zsand, offset=u + 'q')
        fb.op('JSGte', a=zn, b=b.const('i32', min_n), offset=u + 'q')
        if cr_r is not None:
            fb.op('JSGte', a=zc, b=b.const('i32', 2), offset=u + 'q')
        fb.op('JAlways', offset=u + 'o')
        fb.label(u + 'tl')
        fb.op('JSLt', a=zn, b=b.const('i32', min_n), offset=u + 'o')
        fb.op('JSLt', a=zc, b=b.const('i32', 1), offset=u + 'o')
    else:
        fb.op('JSLt', a=zn, b=b.const('i32', min_n), offset=u + 'o')
        if allow_hero:
            fb.op('JTrue', cond=zhero, offset=u + 'q')
        if cr_r is not None:
            fb.op('JSGte', a=zc, b=b.const('i32', 2), offset=u + 'q')
        fb.op('JSLt', a=zl, b=b.const('i32', min_low), offset=u + 'o')
    fb.label(u + 'q')
    fb.op('JSLt', a=zl, b=best_l, offset=u + 'o')
    fb.op('JSGt', a=zl, b=best_l, offset=u + 'ck')
    fb.op('JSLte', a=zpw, b=best_pw, offset=u + 'o')
    fb.label(u + 'ck')
    can_cast_zone(oz, u + 'o')
    fb.op('Mov', dst=best_z, src=oz)
    fb.op('Mov', dst=best_n, src=zn)
    fb.op('Mov', dst=best_l, src=zl)
    fb.op('Mov', dst=best_pw, src=zpw)
    fb.op('JAlways', offset=u + 'o')
    fb.label(u + 'd')
    fb.op('JNull', reg=best_z, offset=none_lbl)
