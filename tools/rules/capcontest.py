"""Leader capture contest (raid.py): which neutral villages the base-kill leader is about to capture, and whether a member's
Pillage of a neutral village may skip the race rule. Split out of raid.py (rule size limit) so the race skip and the ranking
read one test."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.hegfinish import VH_STAT, VH_UIDS


def _forecast_capture(fb, b, cx, ld, ve, no):
    """Fall through when village ve (Entity register) is one of leader `ld`'s counted forecast captures (hegfinish.py `vhu1`-`vhu3`
    uid with verdict `vhs` 1 saves days or 3 counted; 2 = lands after its finish, not a contest); else jump to `no`."""
    yes = _uid('fcy')
    ccid = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ccid, src=b.cast(fb.get(ve, '__uid'), 'i32'))
    for ck in range(3):
        nx = _uid('ccs')
        ccs = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_STAT[ck]), fb.dyn(ld))
        fb.op('JNull', reg=ccs, offset=nx)
        ccq = fb.reg(cx.t('i32'))
        fb.op('SafeCast', dst=ccq, src=ccs)
        fb.op('JEq', a=ccq, b=b.const('i32', 2), offset=nx)
        ccu = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_UIDS[ck]), fb.dyn(ld))
        fb.op('JNull', reg=ccu, offset=nx)
        ccw = fb.reg(cx.t('i32'))
        fb.op('SafeCast', dst=ccw, src=ccu)
        fb.op('JNotEq', a=ccw, b=ccid, offset=nx)
        fb.op('JAlways', offset=yes)
        fb.label(nx)
    fb.op('JAlways', offset=no)
    fb.label(yes)
