"""Observe village follow-ups without consuming the stamps used by orders and the rally planner."""
from rules.common import _age, _fac_map, _global_map, _log_ev, _state
from rules.objectivechain import PCHAIN_T
from rules.state_registry import CHAIN_SOURCE, CHAIN_TRIGGER, PCHAIN

NEXT_T = 30  # game seconds, also catch routine orders after the 12 s hold expires


def next_order(fb, b, cx, helpers, fac, order, target):
    """First accepted addOrder per stamped army. Read actual membership, never the requested roster."""
    guard = fb.try_()
    fb.op('JNull', reg=order, offset='cn_end')
    fb.op('JNull', reg=fac, offset='cn_end')
    trigger = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CHAIN_TRIGGER), fb.dyn(fac))
    fb.op('JNull', reg=trigger, offset='cn_end')
    now = b.field(_state(fb, b, cx), 'time')
    dt = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dt, a=now, b=b.cast(fb.get(trigger, 'at'), 'f64'))
    limit = b.const('f64', NEXT_T)
    fb.op('JSGte', a=dt, b=limit, offset='cn_end')
    units = b.field(order, 'units')
    fb.op('JNull', reg=units, offset='cn_end')
    oid = fb.get(order, '__uid')
    fb.op('JNull', reg=oid, offset='cn_end')
    sources = _fac_map(fb, b, cx, CHAIN_SOURCE, fac)
    times = _global_map(fb, b, cx, PCHAIN)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('cn_unit')
    fb.op('JSGte', a=i, b=b.field(units, 'length'), offset='cn_end')
    unit = b.call('hl.types.ArrayObj.getDyn', units, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=unit, offset='cn_unit')
    prev = b.call('haxe.ds.ObjectMap.get', sources, unit)
    fb.op('JNull', reg=prev, offset='cn_unit')
    fb.op('JEq', a=prev, b=oid, offset='cn_unit')
    a = b.as_a(unit, 'ent.Army', 'cn_unit')
    age = _age(fb, b, cx, times, a, now, 'cn_unit')
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset='cn_unit')
    fb.op('JSGte', a=age, b=limit, offset='cn_unit')
    inside = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=inside, value=False)
    fb.op('JSGte', a=age, b=b.const('f64', PCHAIN_T), offset='cn_log')
    fb.op('Bool', dst=inside, value=True)
    fb.label('cn_log')
    _log_ev(fb, b, cx, helpers, 'chainnext', [
        ('f', fb.get(fac, 'kind')), ('prev', prev), ('oid', oid), ('a', a),
        ('type', fb.dyn(b.field(order, 'type'))), ('sa', fb.get(order, 'siegeAction')), ('tgt', target),
        ('dt', age), ('inside', inside), ('hp%', b.call('ent.Entity.get_lifeRatio', a)),
        ('sup', b.call('ent.Army.get_supply', a)), ('max', b.call('ent.Army.get_maxSupply', a))])
    b.call('haxe.ds.ObjectMap.remove', sources, unit)
    fb.op('JAlways', offset='cn_unit')
    fb.label('cn_end')
    fb.end_try(guard)


class ChainScan:
    """Collect a single result at the exit of a bonus scan, independent of ordinary raid throttles."""

    def __init__(self, fb, b, cx):
        self.fb = fb
        self.why = fb.reg(cx.t('String'))
        self.tgt = fb.reg(cx.t('ent.Entity'))
        fb.op('Null', dst=self.tgt)
        self.listed = b.const('i32', -1)
        self.checked = fb.reg(cx.t('bool'))
        self.near = fb.reg(cx.t('bool'))
        self.fit = fb.reg(cx.t('bool'))
        for flag in (self.checked, self.near, self.fit):
            fb.op('Bool', dst=flag, value=False)
        self.detail = fb.string('-')
        self.exits = {}

    def exit(self, why, tgt=None):
        """Both paths past a throttled refusal reach the same result label."""
        return self.exits.setdefault((why, tgt), f'cs_exit_{len(self.exits)}')

    def no_target(self, b, rej, reason, detail):
        fb = self.fb
        fb.op('JNull', reg=rej, offset='cs_empty')
        fb.op('Mov', dst=self.tgt, src=rej)
        fb.op('Mov', dst=self.why, src=reason)
        fb.op('Mov', dst=self.detail, src=detail)
        fb.op('JAlways', offset='cs_result')
        fb.label('cs_empty')
        fb.op('JSLte', a=self.listed, b=b.const('i32', 0), offset=self.exit('unlisted'))
        fb.op('JFalse', cond=self.checked, offset=self.exit('filtered'))
        fb.op('JFalse', cond=self.near, offset=self.exit('range'))
        fb.op('JFalse', cond=self.fit, offset=self.exit('condition'))
        fb.op('JAlways', offset=self.exit('noPick'))

    def finish(self, b, cx, helpers, fac, fast, t, ok, best):
        fb = self.fb
        fb.op('JTrue', cond=ok, offset=self.exit('start', best))
        fb.op('JAlways', offset=self.exit('rejected', best))
        for (why, target), label in self.exits.items():
            fb.label(label)
            fb.op('JFalse', cond=fast, offset='end')
            fb.op('Mov', dst=self.why, src=fb.string(why))
            if target is not None:
                fb.op('Mov', dst=self.tgt, src=target)
            fb.op('JAlways', offset='cs_result')
        fb.label('cs_result')
        fb.op('JFalse', cond=fast, offset='end')
        guard = fb.try_()
        trigger = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CHAIN_TRIGGER), fb.dyn(fac))
        fb.op('JNull', reg=trigger, offset='cs_done')
        elapsed = fb.reg(cx.t('f64'))
        fb.op('Sub', dst=elapsed, a=t, b=b.cast(fb.get(trigger, 'at'), 'f64'))
        _log_ev(fb, b, cx, helpers, 'chainscan', [
            ('f', fb.get(fac, 'kind')), ('prev', fb.get(trigger, 'oid')), ('dt', elapsed),
            ('why', self.why), ('tgt', self.tgt), ('nc', self.listed), ('arw', self.detail)])
        fb.label('cs_done')
        fb.end_try(guard)
