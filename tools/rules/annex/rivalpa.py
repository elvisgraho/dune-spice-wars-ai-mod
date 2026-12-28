"""Filter public rival Peaceful Annexations before focus, Spice priority and the weighted Annex draw.

A neutral occupation must finish before the rival takes ownership. Otherwise the army faces a six-day enemy capture
instead of the expected 1.5 days. Re-evaluate each scan so an aborted rival capture or a newly available army can
reopen the village. Preserve explicit player targets and the director's press. A winnable race short on Authority
keeps its wait only if it leads the final ranking. See REVERSING "Is a rival's Peaceful Annexation of a village public?".
"""
from rules.common import (ASCORE_T, CAP_DAY, CAP_DAYS_NEUTRAL, _annex_cost, _log_ev, _new_array,
                          _state, _throttle, _uid)
from rules.goals import _capture_focus
from rules.annex.hold import authority_eta

PA_KIND = 'PeacefullyAnnex'  # `CaptureComponent.captures` entry kind (REVERSING "Peaceful annexation"); hegfinish.PA_KIND is the same
NONE_S = float(1 << 30)


def rival_pa_left(fb, b, cx, fac, facs, sv, now, left):
    """Seconds until the earliest rival capture on neutral structure sv, or NONE_S when there is none."""
    fb.op('Mov', dst=left, src=b.const('f64', NONE_S))
    done, fl = _uid('rpd'), _uid('rpf')
    pcc = b.cast(fb.get(sv, 'capture'), 'ent.comp.CaptureComponent')
    fb.op('JNull', reg=pcc, offset=done)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    st_, du, r = (fb.reg(cx.t('f64')) for _ in range(3))
    b.loop_head(fl)
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset=done)
    of = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=of, offset=fl)
    fb.op('JEq', a=of, b=fac, offset=fl)
    cap = b.call('ent.comp.CaptureComponent.get', pcc, of, fb.string(PA_KIND))
    fb.op('JNull', reg=cap, offset=fl)
    pv = fb.get(cap, 'startTime')
    fb.op('JNull', reg=pv, offset=fl)
    fb.op('SafeCast', dst=st_, src=pv)
    pv = fb.get(cap, 'duration')
    fb.op('JNull', reg=pv, offset=fl)
    fb.op('SafeCast', dst=du, src=pv)
    fb.op('Add', dst=r, a=st_, b=du)
    fb.op('Sub', dst=r, a=r, b=now)
    ok = _uid('rpz')
    fb.op('JSGte', a=r, b=b.const('f64', 0), offset=ok)
    fb.op('Mov', dst=r, src=b.const('f64', 0))
    fb.label(ok)
    fb.op('JSGte', a=r, b=left, offset=fl)
    fb.op('Mov', dst=left, src=r)
    fb.op('JAlways', offset=fl)
    fb.label(done)


def filter_races(fb, b, cx, helpers, fac, res, pressed, count):
    """Remove late contenders from scores and return a nullable list of winnable targets worth saving for."""
    head, done, scan = _uid('rr'), _uid('rrd'), _uid('rrs')
    waits = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=waits)
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    annex = fb.string('Annex')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(annex)), b=zi, offset=done)
    external = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=external, src=b.const('i32', -1))
    _, uid, rev = _capture_focus(fb, b, cx, fac, scan)
    fb.op('JSLte', a=rev, b=zi, offset=scan)
    fb.op('Mov', dst=external, src=uid)
    fb.label(scan)
    state = _state(fb, b, cx)
    facs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=done)
    now = b.field(state, 'time')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(head)
    fb.op('JSGte', a=i, b=count, offset=done)
    raw = b.call('hl.types.ArrayObj.getDyn', 0, i)
    fb.op('Incr', dst=i)
    st = b.as_a(raw, 'ent.Structure', head)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', st), offset=head)
    fb.op('JEq', a=raw, b=pressed, offset=head)
    score = b.call('haxe.ds.ObjectMap.get', res, raw)
    fb.op('JNull', reg=score, offset=head)
    fb.op('JEq', a=b.cast(score, 'f64'), b=zero, offset=head)  # negative scores can recover in valuation
    fb.op('JEq', a=b.cast(fb.get(st, '__uid'), 'i32'), b=external, offset=head)
    left, walk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    rival_pa_left(fb, b, cx, fac, facs, st, now, left)
    fb.op('JSGte', a=left, b=b.const('f64', NONE_S), offset=head)
    village = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=village, src=st)
    eta = authority_eta(fb, b, cx, fac, _annex_cost(fb, b, cx, st, fac))
    fb.op('Sub', dst=walk, a=left, b=eta)
    fb.op('Sub', dst=walk, a=walk, b=b.const('f64', CAP_DAYS_NEUTRAL * CAP_DAY))
    lost, save, report = _uid('rrl'), _uid('rrw'), _uid('rrlog')
    n, win = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', -1))
    fb.op('JSLte', a=walk, b=zero, offset=lost)
    pool = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Call4', dst=pool, fun=helpers['field'], arg0=fac, arg1=village, arg2=walk, arg3=annex)
    fb.op('JNull', reg=pool, offset=head)  # unknown reach: leave the score alone
    fb.op('Mov', dst=n, src=b.field(pool, 'length'))
    fb.op('JSLte', a=n, b=zi, offset=lost)
    fb.op('JSLte', a=eta, b=zero, offset=head)  # can go now
    fb.op('JNotNull', reg=waits, offset=save)
    fb.op('Mov', dst=waits, src=_new_array(fb, b, cx))
    fb.label(save)
    b.call('hl.types.ArrayObj.push', waits, raw)
    fb.op('Mov', dst=win, src=b.const('i32', 1))
    fb.op('JAlways', offset=report)
    fb.label(lost)
    b.call('haxe.ds.ObjectMap.remove', res, raw)
    fb.op('Mov', dst=win, src=zi)
    fb.label(report)
    _throttle(fb, b, cx, 'arace', fac, ASCORE_T, head)
    _log_ev(fb, b, cx, helpers, 'arace', [('f', fb.get(fac, 'kind')), ('tgt', village), ('left', left),
                                          ('eta', eta), ('n', n), ('w', win)])
    fb.op('JAlways', offset=head)
    fb.label(done)
    return waits
