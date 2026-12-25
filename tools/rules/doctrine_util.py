"""Helper utilities for rules/doctrine.py (keeps doctrine.py within the 1,300-line limit)."""
from rules.common import *  # noqa: F401,F403

FRIGATE_FUEL_MIN = 10.0  # gross FuelCell production required before holding C_Drone for a 10-FC flagship
FRIGATE_FC_CLEAR = 15.0  # free FuelCell at/above which a 5-FC C_Drone still leaves >= 10 FC for a flagship (no over-lock)
SHIP_FC_CLEAR = 9.0      # free FuelCell below which a 5-FC C_Drone would drop free FC < 4 and lock out C_Ship (Cronos)
SHIP_GF_MIN = 12.0       # GuildFavor floor before holding C_Drone for a 4-FC Ship (C_Ship costs 12 GuildFavor)
DRONE_MIN_FLOOR = 2      # min live C_Drone (+ C_Drone_Deployed) before holding FC for C_Ship / flagship
DRONE_FC_COST = 5.0      # C_Drone FuelCell upkeep (below this C_Drone cannot recruit anyway)
RES_GUILD_FAVOR = 17     # resource sheet index of GuildFavor


def tune_siege_weights(fac, tab):
    """Build-time adjustment to Corrino's Siege column: trim excessive C_Special (1.1 dmg/hit vs sabotaged Main Base)
    from 32% -> 15% (~2 flamers for burn/debuff coverage) and shift the freed CP weight into C_Drone (+10, 128.9 dmg/hit)
    and C_Elite (+7, 26.6 dmg/hit) before column normalization."""
    if fac != 'Corrino':
        return
    sp = tab.get('C_Special')
    if sp is None or sp[2] <= 15:
        return
    excess = sp[2] - 15
    sp[2] = 15
    dr = tab.get('C_Drone')
    el = tab.get('C_Elite')
    to_dr = min(10, excess)
    if dr is not None and dr[2] > 0:
        dr[2] += to_dr
        excess -= to_dr
    if el is not None and el[2] > 0:
        el[2] += excess


def emit_mur_classify(fb, b, cx, rr, mur_idx, marr, mlen, mi, rnm, k, cp_arr, frig_ids, frig_fc_need, drop_lbl):
    """Inside build_unit_pick's `a_mur` (MissingUpkeepResources): push pure-CommandPoint blocks to `cp_arr`,
    and mark `frig_fc_need = True` when a flagship in `frig_ids` is blocked ONLY by FuelCell upkeep (unlocked,
    maxCount available, and affordable on Guild Favor + Solari)."""
    u = _uid('dmur')
    is_cp = fb.reg(cx.t('bool'))
    is_fc = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=is_cp, value=True)
    fb.op('Bool', dst=is_fc, value=True)
    fb.op('EnumField', dst=marr, value=rr, construct=mur_idx, field=0)
    fb.op('JNull', reg=marr, offset=drop_lbl)
    fb.op('Mov', dst=mlen, src=b.field(marr, 'length'))
    fb.op('JSLte', a=mlen, b=b.const('i32', 0), offset=drop_lbl)
    fb.op('Mov', dst=mi, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=mi, b=mlen, offset=u + 'd')
    item = b.call('hl.types.ArrayObj.getDyn', marr, mi)
    fb.op('Incr', dst=mi)
    fb.op('JNull', reg=item, offset=drop_lbl)
    fb.op('DynGet', dst=rnm, obj=item, field=cx.s('res'))
    fb.op('JNull', reg=rnm, offset=drop_lbl)
    fb.op('JEq', a=b.call('String.__compare', rnm, fb.dyn(fb.string('CommandPoint'))), b=b.const('i32', 0),
          offset=u + 'cp')
    fb.op('Bool', dst=is_cp, value=False)
    fb.op('JEq', a=b.call('String.__compare', rnm, fb.dyn(fb.string('FuelCell'))), b=b.const('i32', 0),
          offset=u + 'l')
    fb.op('Bool', dst=is_fc, value=False)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'cp')
    fb.op('Bool', dst=is_fc, value=False)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')
    fb.op('JFalse', cond=is_cp, offset=u + 'fc')
    b.call('hl.types.ArrayObj.push', cp_arr, fb.dyn(k))
    fb.op('JAlways', offset=drop_lbl)
    fb.label(u + 'fc')
    fb.op('JFalse', cond=is_fc, offset=drop_lbl)
    for fid in frig_ids:
        fb.op('JEq', a=b.call('String.__compare', k, fb.dyn(fb.string(fid))), b=b.const('i32', 0), offset=u + 'hit')
    fb.op('JAlways', offset=drop_lbl)
    fb.label(u + 'hit')
    fb.op('Bool', dst=frig_fc_need, value=True)


def emit_frig_fc_gate(fb, b, cx, col, frig_fc_need, hold_fc):
    """Set `hold_fc = True` during Late/Siege (`col >= 1`) when `fc_cap >= FRIGATE_FUEL_MIN` (10), and we EITHER
    already field `>= DRONE_MIN_FLOOR` (2) live `C_Drone`/`C_Drone_Deployed` artillery drones OR `fc_free < DRONE_FC_COST`
    (5, where `C_Drone` cannot recruit anyway), AND either:
    (1) a flagship is blocked ONLY by FuelCell upkeep (`frig_fc_need`) and `fc_free < FRIGATE_FC_CLEAR` (15, so once
        gross/free FC scales cleanly a 5-FC `C_Drone` is never over-locked), or
    (2) `SpacingGuildBranch` is built, `GuildFavor >= SHIP_GF_MIN` (12), and `fc_free < SHIP_FC_CLEAR` (9, so `C_Drone`
        does not burn the last 5 FC and lock out 4-FC `C_Ship` Cronos).
    Never locks out the first 2 `C_Drone` artillery units when `fc_free >= 5`."""
    u = _uid('dffg')
    c_fc = b.const('i32', RES_FUEL)
    fb.op('Bool', dst=hold_fc, value=False)
    fb.op('JSLt', a=col, b=b.const('i32', 1), offset=u + 'd')
    fc_cap = b.call('ent.Faction.getCachedResProd', 1, c_fc)
    fb.op('JSLt', a=fc_cap, b=b.const('f64', FRIGATE_FUEL_MIN), offset=u + 'd')
    fc_free = b.call('ent.Faction.getCachedResNetProd', 1, c_fc)
    # When fc_free >= 5, never lock out C_Drone until >= DRONE_MIN_FLOOR (2) live drones exist
    fb.op('JSLt', a=fc_free, b=b.const('f64', DRONE_FC_COST), offset=u + 'ok')
    nd = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nd, src=b.const('i32', 0))
    darr = b.cast(fb.get(1, 'armies', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=darr, offset=u + 'cd')
    dlen = b.field(darr, 'length')
    di = fb.reg(cx.t('i32'))
    da = _army_loop(fb, b, darr, dlen, di, u + 'al', u + 'cd', transported=True)
    dk = b.cast(fb.get(da, 'kind'), 'String')
    fb.op('JNull', reg=dk, offset=u + 'al')
    for dkind in ('C_Drone', 'C_Drone_Deployed'):
        fb.op('JEq', a=b.call('String.__compare', dk, fb.dyn(fb.string(dkind))),
              b=b.const('i32', 0), offset=u + 'dh')
    fb.op('JAlways', offset=u + 'al')
    fb.label(u + 'dh')
    fb.op('Incr', dst=nd)
    fb.op('JAlways', offset=u + 'al')
    fb.label(u + 'cd')
    fb.op('JSLt', a=nd, b=b.const('i32', DRONE_MIN_FLOOR), offset=u + 'd')
    fb.label(u + 'ok')
    fb.op('JFalse', cond=frig_fc_need, offset=u + 'sh')
    fb.op('JSGte', a=fc_free, b=b.const('f64', FRIGATE_FC_CLEAR), offset=u + 'sh')
    fb.op('Bool', dst=hold_fc, value=True)
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'sh')
    fb.op('JSGte', a=fc_free, b=b.const('f64', SHIP_FC_CLEAR), offset=u + 'd')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_GUILD_FAVOR)),
          b=b.const('f64', SHIP_GF_MIN), offset=u + 'd')
    gufc = cx.fn('ent.Faction.getUpgradeFactionCount')
    nref = fb.reg(cx.code.types[gufc.type.value].definition.args[2].value)
    fb.op('Null', dst=nref)
    scnt = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=scnt, fun=gufc.findex.value, arg0=1, arg1=fb.string('SpacingGuildBranch'), arg2=nref)
    fb.op('JSLte', a=scnt, b=b.const('i32', 0), offset=u + 'd')
    fb.op('Bool', dst=hold_fc, value=True)
    fb.label(u + 'd')


def emit_frig_lock(fb, b, cx, frig_pick, res, n_left, best, bk, log_lbl):
    """When an affordable table flagship (`frig_pick`) survived scoring into `res`, isolate it as the sole pick
    (0 CP / 0 MP / 0 Solari) so weighted random never spends its Fuel Cells on a C_Drone and mid-army wait never holds it."""
    u = _uid('dflk')
    fb.op('JNull', reg=frig_pick, offset=u + 'd')
    sm = fb.reg(cx.t('haxe.ds.StringMap'))
    fb.op('New', dst=sm)
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=cx.fn('haxe.ds.$StringMap.__constructor__').findex.value, arg0=sm)
    fb.op('Mov', dst=best, src=b.const('f64', 1000))
    b.call('haxe.ds.StringMap.set', sm, frig_pick, fb.dyn(best))
    fb.op('Mov', dst=res, src=sm)
    fb.op('Mov', dst=n_left, src=b.const('i32', 1))
    fb.op('Mov', dst=bk, src=frig_pick)
    fb.op('JAlways', offset=log_lbl)
    fb.label(u + 'd')
