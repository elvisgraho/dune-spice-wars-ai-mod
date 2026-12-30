"""Corrino-specific doctrine unit floors and low-budget armory bypasses.

Extracted from `rules/doctrine.py` so Corrino's `C_Drone` / `C_Special` recruitment floors
and `C_Drone` `LongCannons` paid-swap bypass live under `rules/factions/corrino/`.
"""
from rules.common import B, FB, _global_map
from rules.doctrine_plan import SIEGE_COL
from rules.factions.common import is_faction

DRONE_TARGET = 4.0         # target C_Drone (+ C_Drone_Deployed + queued) count when dfuel & fc >= DRONE_FUEL_MIN
DRONE_FUEL_MIN = 5.0       # free FuelCell required to prioritize C_Drone over generic filler
DRONE_PRIO_BONUS = 200.0   # score / wait-deficit bonus for C_Drone below DRONE_TARGET when fc >= DRONE_FUEL_MIN
FLAMER_TARGET = 2.0        # target Corrino C_Special (+ queued) count during confirmed Siege (burn/debuff only)
FLAMER_PRIO_BONUS = 150.0  # score / wait-deficit bonus for C_Special below FLAMER_TARGET (below DRONE_PRIO_BONUS)
GEAR_DRONE_SOL = 400.0     # raw Solari floor for Corrino C_Drone LongCannons paid-swap bypass below the normal buffer


def _under_target(fb, b, cx, cnt, kind, target, dst, tag):
    cv_ = b.call('haxe.ds.StringMap.get', cnt, fb.string(kind))
    fb.op('JNull', reg=cv_, offset=tag + 'y')
    q_ = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q_, src=cv_)
    fb.op('JSGte', a=q_, b=b.const('f64', target), offset=tag + 'd')
    fb.label(tag + 'y')
    fb.op('Bool', dst=dst, value=True)
    fb.label(tag + 'd')


def emit_unit_floor_flags(fb, b, cx, fac, col, cnt, dfuel, fc_free, reserve_fc):
    """Emit `(drone_prio, flamer_prio)` bool registers for Corrino's `C_Drone` and `C_Special` floors."""
    drone_prio, flamer_prio = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=drone_prio, value=False)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', dfuel, fb.dyn(fac)), offset='dp_d')
    fb.op('JSLt', a=fc_free, b=b.const('f64', DRONE_FUEL_MIN), offset='dp_d')
    dp_rem = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dp_rem, a=fc_free, b=b.const('f64', DRONE_FUEL_MIN))
    fb.op('JSLt', a=dp_rem, b=reserve_fc, offset='dp_d')
    _under_target(fb, b, cx, cnt, 'C_Drone', DRONE_TARGET, drone_prio, 'dp_')
    fb.op('Bool', dst=flamer_prio, value=False)
    is_faction(fb, b, cx, fac, 'Corrino', 'fp_d')
    # A tentative base plan must not override the current style's recruitment and savings.
    fb.op('JNotEq', a=col, b=b.const('i32', SIEGE_COL), offset='fp_d')
    _under_target(fb, b, cx, cnt, 'C_Special', FLAMER_TARGET, flamer_prio, 'fp_')
    return drone_prio, flamer_prio


def emit_unit_floor_bonus(fb, b, drone_prio, flamer_prio, k_reg, prio_b, tag, hit_lbl, miss_lbl):
    """Set `prio_b` to `DRONE_PRIO_BONUS` / `FLAMER_PRIO_BONUS` and jump to `hit_lbl` when `k_reg` matches."""
    fb.op('Mov', dst=prio_b, src=b.const('f64', 0))
    for cond_r, kname, bonus, nxt in ((drone_prio, 'C_Drone', DRONE_PRIO_BONUS, tag + 's'),
                                      (flamer_prio, 'C_Special', FLAMER_PRIO_BONUS, miss_lbl)):
        fb.op('JFalse', cond=cond_r, offset=nxt)
        fb.op('JNotEq', a=b.call('String.__compare', k_reg, fb.dyn(fb.string(kname))), b=b.const('i32', 0), offset=nxt)
        fb.op('Mov', dst=prio_b, src=b.const('f64', bonus))
        fb.op('JAlways', offset=hit_lbl)
        if nxt != miss_lbl:
            fb.label(nxt)


def emit_keep_drone_long_cannons(fb, b, mode, unit, gear, keep_lbl, drop_lbl):
    """In low-budget `gdl` mode 3, keep Corrino `C_Drone` `LongCannons` paid swaps; drop all other paid swaps."""
    fb.op('JNotEq', a=mode, b=b.const('i32', 3), offset=drop_lbl)
    fb.op('JNotEq', a=b.call('String.__compare', unit, fb.dyn(fb.string('C_Drone'))), b=b.const('i32', 0), offset=drop_lbl)
    fb.op('JEq', a=b.call('String.__compare', gear, fb.dyn(fb.string('LongCannons'))), b=b.const('i32', 0), offset=keep_lbl)


def emit_drone_gear_bypass(fb, b, cx, fac, sol, mode, gear_unit_ok, done_lbl):
    """When Corrino has `>= GEAR_DRONE_SOL` raw Solari and can equip `C_Drone` `LongCannons`, lift `mode` to 3."""
    is_faction(fb, b, cx, fac, 'Corrino', done_lbl)
    fb.op('JSLt', a=sol, b=b.const('f64', GEAR_DRONE_SOL), offset=done_lbl)
    eq = b.call('ent.Faction.get_equipments', fac)
    fb.op('JNull', reg=eq, offset=done_lbl)
    fb.op('JFalse', cond=b.call('logic.faction.Equipments.canApply', eq, fb.string('C_Drone'), fb.string('LongCannons'), b.const('i32', 0)), offset=done_lbl)
    gok = fb.reg(cx.t('bool'))
    no_mix = fb.reg(cx.t('haxe.ds.StringMap'))
    fb.op('Null', dst=no_mix)
    fb.op('Call3', dst=gok, fun=gear_unit_ok, arg0=fac, arg1=fb.string('C_Drone'), arg2=no_mix)
    fb.op('JFalse', cond=gok, offset=done_lbl)
    fb.op('Mov', dst=mode, src=b.const('i32', 3))


def build_drone_only_scores(cx, eqf, score):
    """When `gear-gate` admitted a below-buffer pass (`gdl`: 2 = empty unlocked slots only, 3 = empty slots or
    Corrino C_Drone LongCannons), keep free empty-slot upgrades and strip full-slot paid replacements."""
    ft = cx.code.types[eqf.type.value].definition
    fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=eqf.type.value)
    b = B(fb)
    result = fb.reg(ft.ret.value)
    fb.op('Call2', dst=result, fun=score, arg0=0, arg1=1)
    guard = fb.try_()
    for r in (0, 1, result):
        fb.op('JNull', reg=r, offset='done')
    gdl = _global_map(fb, b, cx, 'gdl')
    mode = fb.reg(cx.t('i32'))
    mv = b.call('haxe.ds.ObjectMap.get', gdl, fb.dyn(1))
    fb.op('JNull', reg=mv, offset='done')
    fb.op('SafeCast', dst=mode, src=mv)
    b.call('haxe.ds.ObjectMap.remove', gdl, fb.dyn(1))
    eq = b.call('ent.Faction.get_equipments', 1)
    fb.op('JNull', reg=eq, offset='done')
    i, s = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('next')
    fb.op('JSGte', a=i, b=b.field(0, 'length'), offset='done')
    item = b.call('hl.types.ArrayObj.getDyn', 0, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=item, offset='next')
    uobj = fb.get(item, 'unit')
    fb.op('JNull', reg=uobj, offset='drop')
    unit, gear = b.cast(fb.get(uobj, 'id'), 'String'), b.cast(fb.get(item, 'equipment', 'id'), 'String')
    for r_ in (unit, gear):
        fb.op('JNull', reg=r_, offset='drop')
    used, cap = b.call('logic.faction.Equipments.countCurrentFor', eq, uobj), b.call('logic.faction.Equipments.getMaxSlots', eq, unit)
    fb.op('Mov', dst=s, src=b.const('i32', 0))
    b.loop_head('sl')
    fb.op('JSGte', a=s, b=cap, offset='sl_d')
    fb.op('JFalse', cond=b.call('logic.faction.Equipments.hasUnlockedSlot', eq, s), offset='sl_d')
    fb.op('Incr', dst=s)
    fb.op('JAlways', offset='sl')
    fb.label('sl_d')
    fb.op('JSLt', a=used, b=s, offset='next')  # free empty unlocked slot (slot 0 or unlocked slot 1): keep
    emit_keep_drone_long_cannons(fb, b, mode, unit, gear, 'next', 'drop')
    fb.label('drop')
    b.call('haxe.ds.ObjectMap.remove', result, item)
    fb.op('JAlways', offset='next')
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=result)
    return fb.build()
