"""One match style per faction. Only the strategic director changes an army's purpose."""
from rules import bkstate as bks
from rules.common import B, FB, RECOVER_POST, START, _age, _global_map, _log_ev, _map_val, _state, _uid
from rules.factions.common import is_faction

RULE_LOG_GROUP = 'doctrine'

# Column numbers are shared by the tables, dpick diagnostics and faction rules.
GEAR_COLUMNS = {'Field': ('Early', 'Late'), 'Siege': ('Siege',), 'Hold': ('Hold',)}
COLS = tuple(column for columns in GEAR_COLUMNS.values() for column in columns)
SETS = tuple(GEAR_COLUMNS)
FIELD, SIEGE, HOLD = (SETS.index(name) for name in ('Field', 'Siege', 'Hold'))
SIEGE_COL = COLS.index('Siege')
EARLY_T = 1200   # seconds until Field switches from Early to Late
SET_HOLD = 600   # paid gear swaps can cost 500 Solari per unit kind
CAND_T = 120     # seconds of continuous evidence before changing purpose
SIEGE_T = 120    # grace for an existing siege during regroup
SAMPLE_GAP = 3 * START  # restart confirmation after missed strategy updates


def build_style(cx, helpers, doctrine, fuel):
    """First recruitment or armory decision rolls once. Publish the economy hint with the choice."""
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('i32'))
    b = B(fb)
    style = b.const('i32', -1)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    key = fb.dyn(0)
    saved = _global_map(fb, b, cx, 'dsty')
    _map_val(fb, b, cx, saved, key, 'roll', dst=style, typ='i32')
    fb.op('JAlways', offset='done')
    fb.label('roll')
    dfuel = _global_map(fb, b, cx, 'dfuel')
    draw = fb.reg(cx.t('f64'))
    for fac, styles in doctrine.items():
        nxt = _uid('dst')
        is_faction(fb, b, cx, 0, fac, nxt)
        fb.op('Call0', dst=draw, fun=cx.fn('$Math.random').findex.value)
        fb.op('Mul', dst=draw, a=draw, b=b.const('f64', sum(w for _, w, _ in styles)))
        limit = 0
        for index, (name, weight, _) in enumerate(styles):
            limit += weight
            skip = _uid('droll')
            if index + 1 < len(styles):
                fb.op('JSGte', a=draw, b=b.const('f64', limit), offset=skip)
            fb.op('Mov', dst=style, src=b.const('i32', index))
            if fuel[fac, name]:
                b.call('haxe.ds.ObjectMap.set', dfuel, key, fb.dyn(b.const('i32', 1)))
            fb.op('JAlways', offset='save')
            fb.label(skip)
        fb.label(nxt)
    fb.op('JAlways', offset='done')  # unlisted faction
    fb.label('save')
    b.call('haxe.ds.ObjectMap.set', saved, key, fb.dyn(style))
    _log_ev(fb, b, cx, helpers, 'dstyle', [('f', fb.get(0, 'kind')), ('st', fb.dyn(style))])
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=style)
    return fb.build()


def build_mode_update(cx, helpers):
    """Sample each completed strategy pass, including passes with no recruitment or gear checks."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('i32'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    fac, posture, t = 0, 1, 2
    guard = fb.try_()
    key = fb.dyn(fac)
    mode, since, pending, start, seen = (
        _global_map(fb, b, cx, name) for name in ('dmd', 'dmdt', 'dmc', 'dmct', 'dmseen'))
    current, wanted = b.const('i32', FIELD), b.const('i32', FIELD)
    zero = b.const('f64', 0)
    _map_val(fb, b, cx, mode, key, 'initial', dst=current, typ='i32')
    fb.op('JAlways', offset='sample')
    fb.label('initial')
    b.call('haxe.ds.ObjectMap.set', mode, key, fb.dyn(current))
    b.call('haxe.ds.ObjectMap.set', since, key, fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'dmode', [('f', fb.get(fac, 'kind')), ('m', fb.dyn(current))])
    fb.label('sample')
    # Urgent transitions:
    # - Active own Main Base siege (`urg_siege`) immediately preempts into `HOLD` (bypassing `CAND_T`/`SET_HOLD`).
    # - Non-voluntary `PLAN_LEVEL >= 2` (`urg_iv`, outside `defend`/`RECOVER_POST`) sets `wanted = SIEGE` and
    #   fast-switches ONLY from `FIELD -> SIEGE` (never flipping straight out of `HOLD`, preventing HOLD<->SIEGE thrash).
    urg_siege = b.var_bool(False)
    urg_iv = b.var_bool(False)
    if 'threat' in helpers and 'forecast' in helpers:
        bks.own_base_siege(fb, b, cx, fac, 'urg_bs_yes')
        fb.op('JAlways', offset='urg_bs_done')
        fb.label('urg_bs_yes')
        fb.op('Bool', dst=urg_siege, value=True)
        fb.label('urg_bs_done')
    fb.op('JFalse', cond=urg_siege, offset='not_bs')
    fb.op('Mov', dst=wanted, src=b.const('i32', HOLD))
    fb.op('JAlways', offset='compare')
    fb.label('not_bs')
    fb.op('JEq', a=posture, b=b.const('i32', 1), offset='defend')
    fb.op('JEq', a=posture, b=b.const('i32', RECOVER_POST), offset='defend')
    bks.plan_level_below(fb, b, cx, fac, 2, 'attack')
    bks.plan_voluntary(fb, b, cx, fac, 'urg_iv_yes')
    fb.op('JAlways', offset='attack')
    fb.label('urg_iv_yes')
    fb.op('Bool', dst=urg_iv, value=True)
    fb.op('Mov', dst=wanted, src=b.const('i32', SIEGE))
    fb.op('JAlways', offset='compare')
    fb.label('defend')
    fb.op('Mov', dst=wanted, src=b.const('i32', HOLD))
    fb.label('attack')
    age = _age(fb, b, cx, _global_map(fb, b, cx, bks.SIEGE_MARK), key, t, 'compare')
    fb.op('JSLt', a=age, b=zero, offset='compare')
    fb.op('JSGte', a=age, b=b.const('f64', SIEGE_T), offset='compare')
    # A single abandoned order must not qualify by aging through the confirmation window.
    fb.op('JEq', a=current, b=b.const('i32', SIEGE), offset='siege')
    fb.op('JSGt', a=age, b=b.const('f64', 2 * START), offset='compare')
    fb.label('siege')
    fb.op('Mov', dst=wanted, src=b.const('i32', SIEGE))
    fb.label('compare')
    fb.op('JEq', a=wanted, b=current, offset='clear')
    fb.op('JTrue', cond=urg_siege, offset='switch')
    fb.op('JFalse', cond=urg_iv, offset='wait_hyst')
    fb.op('JEq', a=current, b=b.const('i32', FIELD), offset='switch')
    fb.label('wait_hyst')
    prior = _map_val(fb, b, cx, pending, key, 'new', typ='i32')
    fb.op('JNotEq', a=prior, b=wanted, offset='new')
    gap = _age(fb, b, cx, seen, key, t, 'new')
    fb.op('JSLt', a=gap, b=zero, offset='new')
    fb.op('JSGt', a=gap, b=b.const('f64', SAMPLE_GAP), offset='new')
    elapsed = _age(fb, b, cx, start, key, t, 'new')
    fb.op('JSLt', a=elapsed, b=b.const('f64', CAND_T), offset='stamp')
    held = _age(fb, b, cx, since, key, t, 'switch')
    fb.op('JSLt', a=held, b=b.const('f64', SET_HOLD), offset='stamp')
    fb.label('switch')
    b.call('haxe.ds.ObjectMap.set', mode, key, fb.dyn(wanted))
    b.call('haxe.ds.ObjectMap.set', since, key, fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'dmode', [('f', fb.get(fac, 'kind')), ('m', fb.dyn(wanted))])
    fb.label('clear')
    b.call('haxe.ds.ObjectMap.remove', pending, key)
    fb.op('JAlways', offset='end')
    fb.label('new')
    b.call('haxe.ds.ObjectMap.set', pending, key, fb.dyn(wanted))
    b.call('haxe.ds.ObjectMap.set', start, key, fb.dyn(t))
    fb.label('stamp')
    b.call('haxe.ds.ObjectMap.set', seen, key, fb.dyn(t))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=fb.reg(cx.t('void')))
    return fb.build()


def build_dmode(cx):
    """Read the committed purpose. Shopping frequency never changes the confirmation timers."""
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('i32'))
    b = B(fb)
    col = b.const('i32', COLS.index('Early'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    purpose = _map_val(fb, b, cx, _global_map(fb, b, cx, 'dmd'), 0, 'field', typ='i32')
    for name in ('Siege', 'Hold'):
        nxt = _uid('dcol')
        fb.op('JNotEq', a=purpose, b=b.const('i32', SETS.index(name)), offset=nxt)
        fb.op('Mov', dst=col, src=b.const('i32', COLS.index(name)))
        fb.op('JAlways', offset='end')
        fb.label(nxt)
    fb.label('field')
    fb.op('JSLt', a=b.field(_state(fb, b, cx), 'time'), b=b.const('f64', EARLY_T), offset='end')
    fb.op('Mov', dst=col, src=b.const('i32', COLS.index('Late')))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=col)
    return fb.build()
