"""What an Annex gauge fire may draw (docs/AI-POLICY.md "Annex pick"): two emitters for the end of valuation.py's top-3 swap,
reached only when an affordable candidate exists (the best itself, or the one the swap walked to).

`drop_unaffordable`: vanilla's `tryAction` takes `pickMapBest(scores, valueCache[877])` (Insane 2 ... Easy 5) and then a
weighted random `pickWeight` over that top, and ends `MissingResources` (gauge x0.85, Authority reserved for the dearer village)
when the draw is unaffordable. The swap only reordered: the unaffordable best stayed in the map at 0.99 x the pick's score, a
coin flip. Killplan 043714 (Smugglers g2806): Damwahad (cost 175, 36) affordable at Authority 211, Aldalus (410, 34) drawn,
`MissingResources` 199, and the next fire ~220 g later (the gauge fills at Authority production / the average cost of the top 3).
Every scored candidate that cannot be paid now leaves the map while another can (the pressed village and the leading goal
target stay), so the fire takes a payable one.

`wake_gauge`: a fire that ended `MissingResources` (map `amiss` faction -> time, set by rules/annexkeep.py's onActionEnd
wrapper, cleared by any other Annexation end) leaves the Authority to arrive and waits for the gauge to fill again from x0.85:
Smugglers g2578 was 7.6 short of Damwahad, affordable ~20 g later, and the next fire came at g2806. The first scan after that
with a payable candidate lifts the Annexation gauge to GAUGE_FIRE once (the flag is cleared at once, so a launch that fails for
armies waits for the gauge as before, no re-lift). Log `alift` (f, au, gv the gauge before, n scored candidates)."""
from rules.common import *  # noqa: F401,F403
from rules.common import _global_map, _log_ev, _uid


def drop_unaffordable(fb, b, cx, fac, n, res, i, se, prs, gld, affordable):
    """Remove from `res` every candidate of list reg 0 (length n) whose Annex cost is not payable now (`affordable(st, no)`:
    falls through when payable, else jumps to `no`), except the pressed village `prs` (dyn) and the goal target `gld` (entity
    reg or None). `i` / `se` are scratch registers; falls through at the end."""
    head, no, done = _uid('apd'), _uid('apm'), _uid('apx')
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=i, b=n, offset=done)
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=head)
    fb.op('Mov', dst=se, src=s)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', res, fb.dyn(se)), offset=head)
    fb.op('JEq', a=fb.dyn(se), b=prs, offset=head)
    if gld is not None:
        fb.op('JEq', a=se, b=gld, offset=head)
    affordable(se, no)
    fb.op('JAlways', offset=head)
    fb.label(no)
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(se))
    fb.op('JAlways', offset=head)
    fb.label(done)


def wake_gauge(fb, b, cx, helpers, fac, n):
    """After a `MissingResources` Annexation end (map `amiss`) and with a payable candidate (the caller's contract): lift the
    faction's Annexation gauge to GAUGE_FIRE once and log `alift`. Falls through at the end."""
    done, head = _uid('awd'), _uid('awl')
    amiss = _global_map(fb, b, cx, 'amiss')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', amiss, fb.dyn(fac)), offset=done)
    b.call('haxe.ds.ObjectMap.remove', amiss, fb.dyn(fac))
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset=done)
    mil = b.field(ctl, 'aiMilitary')
    fb.op('JNull', reg=mil, offset=done)
    gauges = b.cast(fb.get(mil, 'gauges'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=gauges, offset=done)
    zi = b.const('i32', 0)
    fire = b.const('f64', GAUGE_FIRE)
    j = fb.reg(cx.t('i32'))
    gk = fb.reg(cx.t('String'))
    gv = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(head)
    fb.op('JSGte', a=j, b=b.field(gauges, 'length'), offset=done)
    g = b.call('hl.types.ArrayObj.getDyn', gauges, j)
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=g, offset=head)
    fb.op('DynGet', dst=gk, obj=g, field=cx.s('kind'))
    fb.op('JNull', reg=gk, offset=head)
    fb.op('JNotEq', a=b.call('String.__compare', gk, fb.dyn(fb.string('Annexation'))), b=zi, offset=head)
    fb.op('DynGet', dst=gv, obj=g, field=cx.s('value'))
    fb.op('JSGte', a=gv, b=fire, offset=done)  # full already: the fire is coming
    fb.op('DynSet', obj=g, field=cx.s('value'), src=fire)
    _log_ev(fb, b, cx, helpers, 'alift', [('f', fb.get(fac, 'kind')),
                                          ('au', b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))),
                                          ('gv', gv), ('n', n)])
    fb.label(done)
