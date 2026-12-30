"""Press supply-failure classification and change-gated selector-rejection logging (EARLY-PRESSURE.md Stage 2).

Pure diagnostics: reads cached maps (`rswhy`, `vsq`, `wfree`, `wslot`, `wrch`, `sdfree`) and unit fields only.
Never calls `PathGrid`, never modifies claims or orders.

Exports:
- SD_NONE / SD_REFILL / SD_FULL / SD_PATH / SD_ARR / SD_RET (0..5)
- `build_sup_diag(cx, helpers, land)` -> `aimod_supdiag(fac, y, ve, sd, rdo, orders) -> i32`
  Writes `'sdwhy'[fac]` and `'sdclr'[fac]` (`'resupply' | 'ride' | 'drop' | 'step' | 'none'`).
- `build_press_rej(cx, helpers)` -> `aimod_pressrej(fac, v, act, why, clr, pm, pt, dc, th) -> void`
  Change-gated per faction via `'srej'[fac]`; emits `strat` `act='rej'` only when `(v, act, why, clr)` changes."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks

SD_NONE = 0
SD_REFILL = 1
SD_FULL = 2
SD_PATH = 3
SD_ARR = 4
SD_RET = 5


def build_sup_diag(cx, helpers, land):
    """aimod_supdiag(fac, y, ve, sd, rdo, orders) -> i32: classify why army `y` failed `aimod_raidsup` for target
    `ve` (`sd` = land distance, `rdo` = owned target flag) using cached `rswhy[y]` and `vsq[y]` (zero new PathGrid
    calls), and record `'sdwhy'[fac]` / `'sdclr'[fac]`."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('ent.Entity'),
                 cx.t('f64'), cx.t('bool'), cx.t('hl.types.ArrayObj')], cx.t('i32'))
    b = B(fb)
    f64, i32 = cx.t('f64'), cx.t('i32')
    res = fb.reg(i32)
    fb.op('Mov', dst=res, src=b.const('i32', SD_NONE))
    why_s = fb.reg(cx.t('String'))
    clr_s = fb.reg(cx.t('String'))
    fb.op('Mov', dst=why_s, src=fb.string('-'))
    fb.op('Mov', dst=clr_s, src=fb.string('none'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='store')
    fb.op('JNull', reg=2, offset='store')

    # Read cached raidsup failure code (0 ok, 1 path, 2 arrive, 3 return)
    rsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rswhy'), fb.dyn(1))
    fb.op('JNull', reg=rsv, offset='store')
    rsw = fb.reg(i32)
    fb.op('SafeCast', dst=rsw, src=rsv)
    fb.op('JSLte', a=rsw, b=b.const('i32', 0), offset='store')

    sup, ms, sd_r, su, q, lvw, vcost = (fb.reg(f64) for _ in range(7))
    fb.op('Mov', dst=ms, src=b.call('ent.Army.get_maxSupply', 1))
    fb.op('JSLte', a=ms, b=b.const('f64', 0), offset='store')
    fb.op('Mov', dst=sup, src=b.call('ent.Army.get_supply', 1))
    fb.op('Mov', dst=sd_r, src=3)
    fb.op('JSGte', a=sd_r, b=b.const('f64', 0), offset='sd_ok')
    fb.op('Call2', dst=sd_r, fun=land, arg0=0, arg1=2)
    fb.label('sd_ok')

    fb.op('Mov', dst=su, src=_ratio(fb, b, SUP_U))
    fb.op('JFalse', cond=4, offset='su_ok')
    fb.op('Mov', dst=su, src=_ratio(fb, b, RAID_WALK_U))
    fb.label('su_ok')

    not_full = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=not_full, value=False)
    fb.op('Mul', dst=q, a=ms, b=_ratio(fb, b, 0.95))
    fb.op('JSGte', a=sup, b=q, offset='nf_ok')
    fb.op('Bool', dst=not_full, value=True)
    fb.label('nf_ok')

    # Classify failure code (1..5)
    fb.op('JNotEq', a=rsw, b=b.const('i32', 1), offset='chk_arr')
    # rsw == 1: engine PathGrid check; read cached vsq[y] (zero PathGrid calls)
    ye = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ye, src=1)
    vqv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'vsq'), fb.dyn(ye))
    fb.op('JNull', reg=vqv, offset='p_novsq')
    fb.op('SafeCast', dst=vcost, src=vqv)
    fb.op('Mul', dst=q, a=ms, b=_ratio(fb, b, SD_VAN_K))
    fb.op('JFalse', cond=not_full, offset='p_fullchk')
    fb.op('JSLte', a=vcost, b=q, offset='is_refill')
    fb.label('p_fullchk')
    fb.op('JSGt', a=vcost, b=ms, offset='is_full')
    fb.op('JAlways', offset='is_path')
    fb.label('p_novsq')
    fb.op('JTrue', cond=not_full, offset='is_refill')
    fb.op('JAlways', offset='is_path')

    fb.label('chk_arr')
    fb.op('JNotEq', a=rsw, b=b.const('i32', 2), offset='chk_ret')
    # rsw == 2: arrival reserve check
    fb.op('Mul', dst=q, a=sd_r, b=su)
    fb.op('Add', dst=q, a=q, b=_ratio(fb, b, RAID_ARRIVE))
    fb.op('JSGt', a=q, b=ms, offset='is_full')
    fb.op('JTrue', cond=not_full, offset='is_refill')
    fb.op('JAlways', offset='is_arr')

    fb.label('chk_ret')
    # rsw == 3: return trip check
    fb.op('Mul', dst=q, a=sd_r, b=su)
    fb.op('Add', dst=q, a=q, b=q)
    fb.op('Add', dst=q, a=q, b=_ratio(fb, b, SUP_RESERVE))
    fb.op('JTrue', cond=4, offset='ret_noocc')
    occ = fb.reg(f64)
    fb.op('Mul', dst=occ, a=ms, b=_ratio(fb, b, OCC_REFILL))
    fb.op('Sub', dst=q, a=q, b=occ)
    fb.label('ret_noocc')
    fb.op('JFalse', cond=not_full, offset='is_ret')
    fb.op('JSGte', a=ms, b=q, offset='is_refill')
    fb.op('JAlways', offset='is_ret')

    for lbl, code, name in (
        ('is_refill', SD_REFILL, 'sup_refill'),
        ('is_full', SD_FULL, 'sup_full'),
        ('is_path', SD_PATH, 'sup_path'),
        ('is_arr', SD_ARR, 'sup_arr'),
        ('is_ret', SD_RET, 'sup_ret'),
    ):
        fb.label(lbl)
        fb.op('Mov', dst=res, src=b.const('i32', code))
        fb.op('Mov', dst=why_s, src=fb.string(name))
        fb.op('JAlways', offset='clr_chk')

    # Classify enabling step: resupply | ride | drop | step | none
    fb.label('clr_chk')
    fb.op('JEq', a=res, b=b.const('i32', SD_REFILL), offset='c_resup')
    # Existing RESUPPLY order holding this depleted army
    fb.op('JFalse', cond=not_full, offset='c_try_ride')
    fb.op('JNull', reg=5, offset='c_try_ride')
    on = b.field(5, 'length')
    oi, oix = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=oi, src=b.const('i32', 0))
    resup_t = b.const('i32', RESUPPLY)
    me = fb.dyn(1)
    b.loop_head('rol')
    fb.op('JSGte', a=oi, b=on, offset='c_try_ride')
    oo = b.cast(b.call('hl.types.ArrayObj.getDyn', 5, oi), 'logic.ai.AIOrder')
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=oo, offset='rol')
    fb.op('EnumIndex', dst=oix, value=b.field(oo, 'type'))
    fb.op('JNotEq', a=oix, b=resup_t, offset='rol')
    units = b.field(oo, 'units')
    fb.op('JNull', reg=units, offset='rol')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', units, me), offset='c_resup')
    fb.op('JAlways', offset='rol')

    fb.label('c_resup')
    fb.op('Mov', dst=clr_s, src=fb.string('resupply'))
    fb.op('JAlways', offset='store')

    # Fresh legal worm ride (cached _ride_free + wrch + !wslot: zero PathGrid calls)
    fb.label('c_try_ride')
    tnow = fb.reg(f64)
    fb.op('Mov', dst=tnow, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('JFalse', cond=4, offset='c_try_drop')
    _ride_free(fb, b, cx, 0, tnow, 'c_try_drop')
    wsl = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wslot'), fb.dyn(2))
    fb.op('JNull', reg=wsl, offset='c_wchk')
    fb.op('SafeCast', dst=q, src=wsl)
    fb.op('Sub', dst=q, a=tnow, b=q)
    fb.op('JSLte', a=q, b=b.const('f64', RIDE_SLOT_T), offset='c_try_drop')
    fb.label('c_wchk')
    wcv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wrch'), fb.dyn(2))
    fb.op('JNull', reg=wcv, offset='c_try_drop')
    fb.op('SafeCast', dst=q, src=wcv)
    fb.op('JSLt', a=q, b=b.const('f64', 0), offset='c_try_drop')  # negative = cached refusal
    fb.op('Sub', dst=q, a=tnow, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', RIDE_REACH_T), offset='c_try_drop')
    fb.op('Mov', dst=clr_s, src=fb.string('ride'))
    fb.op('JAlways', offset='store')

    # Available Supply Drop (sdfree fresh + non-mechanical army + not impossible at full supply)
    fb.label('c_try_drop')
    fb.op('JEq', a=res, b=b.const('i32', SD_FULL), offset='c_try_step')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', 1), offset='c_try_step')
    sdv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_FREE), fb.dyn(0))
    fb.op('JNull', reg=sdv, offset='c_try_step')
    fb.op('SafeCast', dst=q, src=sdv)
    fb.op('Sub', dst=q, a=tnow, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', SD_FRESH), offset='c_try_step')
    fb.op('Mov', dst=clr_s, src=fb.string('drop'))
    fb.op('JAlways', offset='store')

    # Stepping stone: target lies beyond vanilla's full-supply walk lvw = ms * SD_VAN_K / (SUP_U * VSUP_PATH)
    fb.label('c_try_step')
    fb.op('Mul', dst=lvw, a=ms, b=_ratio(fb, b, SD_VAN_K / (SUP_U * VSUP_PATH)))
    fb.op('JSLte', a=sd_r, b=lvw, offset='store')
    fb.op('Mov', dst=clr_s, src=fb.string('step'))

    fb.label('store')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'sdwhy'), fb.dyn(0), fb.dyn(why_s))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'sdclr'), fb.dyn(0), fb.dyn(clr_s))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_press_rej(cx, helpers):
    """aimod_pressrej(fac, v, act, why, clr, pm, pt, dc, th) -> void: change-gated selector rejection logger.
    Emits `strat` `act='rej'` only when `(v, act, why, clr)` changes for `fac` (cached in `'srej'[fac]`)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('String'), cx.t('String'), cx.t('String'),
                 cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')

    dash = fb.string('-')
    sa, sw, sc = fb.reg(cx.t('String')), fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    fb.op('Mov', dst=sa, src=dash)
    fb.op('JNull', reg=2, offset='sa_ok')
    fb.op('Mov', dst=sa, src=2)
    fb.label('sa_ok')
    fb.op('Mov', dst=sw, src=dash)
    fb.op('JNull', reg=3, offset='sw_ok')
    fb.op('Mov', dst=sw, src=3)
    fb.label('sw_ok')
    fb.op('Mov', dst=sc, src=dash)
    fb.op('JNull', reg=4, offset='sc_ok')
    fb.op('Mov', dst=sc, src=4)
    fb.label('sc_ok')

    srej = _global_map(fb, b, cx, 'srej')
    cur = b.call('haxe.ds.ObjectMap.get', srej, fb.dyn(0))
    fb.op('JNull', reg=cur, offset='emit')
    cv = b.cast(fb.get(cur, 'v'), 'ent.Entity')
    fb.op('JNotEq', a=cv, b=1, offset='emit')
    zi = b.const('i32', 0)
    for key, sreg in (('act', sa), ('why', sw), ('clr', sc)):
        cs = b.cast(fb.get(cur, key), 'String')
        fb.op('JNull', reg=cs, offset='emit')
        fb.op('JNotEq', a=b.call('String.__compare', cs, fb.dyn(sreg)), b=zi, offset='emit')
    fb.op('JAlways', offset='end')

    fb.label('emit')
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    b.put(rec, 'v', 1)
    b.put(rec, 'act', sa)
    b.put(rec, 'why', sw)
    b.put(rec, 'clr', sc)
    b.call('haxe.ds.ObjectMap.set', srej, fb.dyn(0), fb.dyn(rec))
    _log_ev(fb, b, cx, helpers, 'strat', [
        ('f', fb.get(0, 'kind')),
        ('vd', bks.plan_did(fb, b, cx, 0)),
        ('act', 'rej'),
        ('tgt', 1),
        ('sa', sa),
        ('why', sw),
        ('clr', sc),
        ('pm', 5),
        ('pt', 6),
        ('dc', 7),
        ('th', 8),
    ])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
