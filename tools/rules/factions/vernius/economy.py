"""Vernius main-base economy helpers (Bolig: +1 Knowledge/d per MB district bonus + parallel same-district builds)."""
from rules.common import _uid
from rules.factions.common import has_councillor

BOLIG_DIST_PROG_BONUS = 12.0    # extra pure-district progression weight when advancing a partial 3-slot district
BOLIG_DIST_FINISH_BONUS = 25.0  # extra pure-district completion weight when completing an L2/L3 district


def emit_bolig_district_bonus(fb, b, cx, fac, nxt_d, d_cap, res):
    """When `fac` has Bolig, add +BOLIG_DIST_FINISH_BONUS on district completion (`nxt_d >= d_cap`) or
    +BOLIG_DIST_PROG_BONUS when advancing a partial district (`nxt_d < d_cap`)."""
    u = _uid('bol')
    fin, done = u + 'f', u + 'd'
    is_bol = fb.reg(cx.t('bool'))
    has_councillor(fb, b, cx, fac, 'bolig', is_bol)
    fb.op('JFalse', cond=is_bol, offset=done)
    fb.op('JSGte', a=nxt_d, b=d_cap, offset=fin)
    fb.op('Add', dst=res, a=res, b=b.const('f64', BOLIG_DIST_PROG_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(fin)
    fb.op('Add', dst=res, a=res, b=b.const('f64', BOLIG_DIST_FINISH_BONUS))
    fb.label(done)
