"""Helper utilities for rules/doctrine.py and rules/econ.py (keeps rule modules within the 1,300-line limit)."""
from rules.common import *  # noqa: F401,F403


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


def emit_mur_classify(fb, b, cx, rr, mur_idx, marr, mlen, mi, rnm, k, cp_arr, drop_lbl):
    """Inside build_unit_pick's `a_mur` (MissingUpkeepResources): push pure-CommandPoint blocks to `cp_arr`."""
    u = _uid('dmur')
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
          offset=u + 'l')
    fb.op('JAlways', offset=drop_lbl)
    fb.label(u + 'd')
    b.call('hl.types.ArrayObj.push', cp_arr, fb.dyn(k))


def _cr_info(cx):
    cr = cx.fn('ent.Structure.checkRecruit')
    crt = cx.code.types[cr.type.value].definition
    er_names = [c.name.resolve(cx.code) for c in cx.code.types[crt.ret.value].definition.constructs]
    return (cr, crt, er_names.index('Success'), er_names.index('MissingResources'),
            er_names.index('MissingUpkeepResources'))


def emit_frig_fc_reserve(fb, b, cx, fac, mb, frig_id_out, reserve_fc_out, cr_ctx=None):
    """Faction-universal flagship detection & FuelCell reservation.
    Sets `frig_id_out` to the faction's `*_Frigate` id (via `$HUnit.getFactionUnitById("Frigate", fac.inf)`, else null),
    and sets `reserve_fc_out` to its FuelCell upkeep when `frig_fc > 0`, `fc_cap >= frig_fc`, and either
    `checkRecruit(mb, frig_id)` returns `Success`, `MissingResources`, or `MissingUpkeepResources` (unlocked and
    below max cap) OR returns `RequireUnlock` while `SpacingGuildBranch` is already owned or under construction
    (`fac.getUpgradeFactionCount('SpacingGuildBranch', null) > 0`). Auto-releases on `MaxLimitReached`, `BlockedBy`, etc."""
    u = _uid('dffr')
    fb.op('Null', dst=frig_id_out)
    fb.op('Mov', dst=reserve_fc_out, src=b.const('f64', 0))
    fb.op('JNull', reg=mb, offset=u + 'd')
    inf = b.call('ent.Faction.get_inf', fac)
    fb.op('JNull', reg=inf, offset=u + 'd')
    frig_data = b.call('$HUnit.getFactionUnitById', fb.string('Frigate'), inf)
    fb.op('JNull', reg=frig_data, offset=u + 'd')
    fid = b.field(frig_data, 'id')
    fb.op('JNull', reg=fid, offset=u + 'd')
    fb.op('Mov', dst=frig_id_out, src=fid)
    c_fc = b.const('i32', RES_FUEL)
    frig_fc = b.call('ent.Faction.getUnitResUpkeep', fac, frig_data, c_fc)
    fb.op('JSLte', a=frig_fc, b=b.const('f64', 0), offset=u + 'd')
    fc_cap = b.call('ent.Faction.getCachedResProd', fac, c_fc)
    fb.op('JSLt', a=fc_cap, b=frig_fc, offset=u + 'd')
    if cr_ctx is None:
        cr, crt, ok_idx, mr_idx, mur_idx = _cr_info(cx)
        nulls = []
        for a in crt.args[2:]:
            r = fb.reg(a.value)
            fb.op('Null', dst=r)
            nulls.append(r)
    else:
        cr, crt, nulls, ok_idx, mr_idx, mur_idx = cr_ctx
    rr = fb.reg(crt.ret.value)
    fb.op('CallN', dst=rr, fun=cr.findex.value, args=[mb, frig_id_out] + nulls)
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=rr)
    for idx in (ok_idx, mr_idx, mur_idx):
        fb.op('JEq', a=ri, b=b.const('i32', idx), offset=u + 'ok')
    req_idx = [c.name.resolve(cx.code)
               for c in cx.code.types[crt.ret.value].definition.constructs].index('RequireUnlock')
    fb.op('JNotEq', a=ri, b=b.const('i32', req_idx), offset=u + 'd')
    gufc = cx.fn('ent.Faction.getUpgradeFactionCount')
    fnul = fb.reg(cx.code.types[gufc.type.value].definition.args[2].value)
    fb.op('Null', dst=fnul)
    sgb_cnt = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=sgb_cnt, fun=gufc.findex.value, arg0=fac, arg1=fb.string('SpacingGuildBranch'), arg2=fnul)
    fb.op('JSLte', a=sgb_cnt, b=b.const('i32', 0), offset=u + 'd')
    fb.label(u + 'ok')
    fb.op('Mov', dst=reserve_fc_out, src=frig_fc)
    fb.label(u + 'd')


def emit_fc_unit_blocked(fb, b, cx, fac, k, fc_free, reserve_fc, frig_id, blocked_lbl, u_byid=None):
    """Jump to `blocked_lbl` when flagship FuelCell reservation (`reserve_fc > 0`) is active, `k != frig_id`,
    and `k` has positive FuelCell upkeep (`u_fc > 0`) that would drop `fc_free - u_fc < reserve_fc`."""
    u = _uid('dfub')
    zero = b.const('f64', 0)
    fb.op('JSLte', a=reserve_fc, b=zero, offset=u + 'd')
    fb.op('JNull', reg=frig_id, offset=u + 'nf')
    fb.op('JEq', a=b.call('String.__compare', k, fb.dyn(frig_id)), b=b.const('i32', 0), offset=u + 'd')
    fb.label(u + 'nf')
    if u_byid is None:
        data = fb.reg(cx.t('$Data'))
        fb.op('GetGlobal', dst=data, **{'global': cx.global_of('$Data')})
        u_byid = b.field(b.field(data, 'unit'), 'byId')
    u_data = b.call('haxe.ds.StringMap.get', u_byid, k)
    fb.op('JNull', reg=u_data, offset=u + 'd')
    u_fc = b.call('ent.Faction.getUnitResUpkeep', fac, u_data, b.const('i32', RES_FUEL))
    fb.op('JSLte', a=u_fc, b=zero, offset=u + 'd')
    rem = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=rem, a=fc_free, b=u_fc)
    fb.op('JSLt', a=rem, b=reserve_fc, offset=blocked_lbl)
    fb.label(u + 'd')


def get_frig_fc_reserve_helper(cx, helpers, new_ids):
    """Cached standalone HL helper `(ent.Faction) -> f64` returning active flagship FuelCell reservation (`0.0` if
    none). Outlined so `econ.build_econ_score` stays well within `CHAIN_BUDGET`."""
    if '_frig_fc_res' in helpers:
        return helpers['_frig_fc_res']
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('f64'))
    b = B(fb)
    frig_id = fb.reg(cx.t('String'))
    reserve_fc = fb.reg(cx.t('f64'))
    fb.op('Null', dst=frig_id)
    fb.op('Mov', dst=reserve_fc, src=b.const('f64', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    mb = b.call('ent.Faction.get_mainBase', 0)
    emit_frig_fc_reserve(fb, b, cx, 0, mb, frig_id, reserve_fc)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=reserve_fc)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_frig_fc_res'] = fid
    return fid


def emit_frig_lock(fb, b, cx, frig_pick, res, n_left, best, bk, log_lbl):
    """When an affordable faction flagship (`frig_pick`) survived recruitment checks, isolate it as the sole pick
    (0 CP / 0 MP / 0 Solari) so weighted random never spends its Fuel Cells on other units and mid-army wait never holds it."""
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
