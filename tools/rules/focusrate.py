"""Structure damage and breach timing used by group focus."""
from rules import bkstate as bks
from rules.common import FGRP_FRESH_T, FGRP_OBS_K, FGRP_OBS_T, _age, _global_map, _map_val, _uid
from rules.leave import can_hit_target

FGRP_SAB_DUR = 90.0  # s: MDefenseSabotage duration (matches casting.OPS_DUR)


def siege_power(fb, b, cx, army, target, life, stats, armor):
    """Damage available now. A marching reinforcement can fight a blocker without costing siege DPS."""
    done = _uid('siege_power')
    power = fb.reg(cx.t('f64'))
    zero = b.const('f64', 0)
    fb.op('Mov', dst=power, src=zero)
    fb.op('JSLte', a=life, b=zero, offset=done)
    fb.op('JNull', reg=b.field(army, 'attacks'), offset=done)
    can_hit_target(fb, b, cx, army, target, done)
    delta = fb.reg(cx.code.types[cx.fn('ent.Army.isInAttackRange').type.value].definition.args[2].value)
    fb.op('Null', dst=delta)
    fb.op('JFalse', cond=b.call('ent.Army.isInAttackRange', army, target, delta), offset=done)
    fb.op('Mov', dst=power, src=b.call('$HPowerScore.offensivePotential', fb.dyn(stats), armor))
    fb.label(done)
    return power


def breach_window(fb, b, cx, target, now, armor, fall_time):
    """Negative armor signals a breach. Only a timed cast can justify racing its expiry."""
    done = _uid('breach_window')
    active, enough = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    zero = b.const('f64', 0)
    duration = b.const('f64', FGRP_SAB_DUR)
    fb.op('Bool', dst=active, value=False)
    fb.op('Bool', dst=enough, value=False)
    fb.op('JSGte', a=armor, b=zero, offset=done + 'time')
    fb.op('Bool', dst=active, value=True)
    fb.label(done + 'time')
    age = _age(fb, b, cx, _global_map(fb, b, cx, bks.BREACH_CAST), target, now, done)
    fb.op('JSLt', a=age, b=zero, offset=done)
    fb.op('JSGte', a=age, b=duration, offset=done)
    fb.op('Bool', dst=active, value=True)
    fb.op('Add', dst=age, a=age, b=fall_time)
    fb.op('JSGt', a=age, b=duration, offset=done)
    fb.op('Bool', dst=enough, value=True)
    fb.label(done)
    return active, enough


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
