"""Structure damage observations used by group focus."""
from rules.common import FGRP_FRESH_T, FGRP_OBS_K, FGRP_OBS_T, _map_val, _uid


def siege_work(fb, b, cx, maps, target, now, life, power, defender):
    """Return remaining work in the group's damage model, for both siege and diversion estimates.

    A rate correction lasts until the next sample. Applying it only on sampling ticks made
    the group alternate between clearing defenders and burning the base. Keep the ratio,
    so current life and changes to the available force still affect both estimates.
    """
    u = _uid('siege_rate')
    zero, one = b.const('f64', 0), b.const('f64', 1)
    work, dt, scale, rate, limit = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=scale, src=one)
    fb.op('JSLte', a=life, b=zero, offset=u + 'reset')
    fb.op('JSLte', a=power, b=zero, offset=u + 'reset')
    # A detachment on ANY intervening pass invalidates the sample, even if it is
    # back on the structure by the end. defender is the previous pass's assignment.
    fb.op('JNull', reg=defender, offset=u + 'time')
    b.call('haxe.ds.ObjectMap.set', maps['bq'], fb.dyn(target), fb.dyn(zero))
    fb.label(u + 'time')
    _map_val(fb, b, cx, maps['bt'], target, u + 'reset', dt)
    fb.op('Sub', dst=dt, a=now, b=dt)
    fb.op('JSLt', a=dt, b=zero, offset=u + 'reset')
    fb.op('JSGt', a=dt, b=b.const('f64', FGRP_OBS_T + FGRP_FRESH_T), offset=u + 'reset')
    fb.op('JSLt', a=dt, b=b.const('f64', FGRP_OBS_T), offset=u + 'reuse')
    quiet = _map_val(fb, b, cx, maps['bq'], target, u + 'reset')
    fb.op('JSLte', a=quiet, b=zero, offset=u + 'reset')
    _map_val(fb, b, cx, maps['bl'], target, u + 'reset', rate)
    fb.op('Sub', dst=rate, a=rate, b=life)
    fb.op('JSLte', a=rate, b=zero, offset=u + 'reset')
    fb.op('SDiv', dst=rate, a=rate, b=dt)
    fb.op('Mul', dst=limit, a=rate, b=b.const('f64', FGRP_OBS_K))
    fb.op('JSLt', a=limit, b=power, offset=u + 'correct')
    fb.op('Mul', dst=limit, a=power, b=b.const('f64', FGRP_OBS_K))
    fb.op('JSGte', a=limit, b=rate, offset=u + 'reset')
    fb.label(u + 'correct')
    fb.op('SDiv', dst=scale, a=power, b=rate)
    fb.label(u + 'reset')
    for name, value in (('bt', now), ('bl', life), ('bq', one), ('bscale', scale)):
        b.call('haxe.ds.ObjectMap.set', maps[name], fb.dyn(target), fb.dyn(value))
    fb.op('JAlways', offset=u + 'apply')
    fb.label(u + 'reuse')
    _map_val(fb, b, cx, maps['bscale'], target, u + 'apply', scale)
    fb.label(u + 'apply')
    fb.op('Mul', dst=work, a=life, b=scale)
    return work
