"""Executable press-mode resolution (EARLY-PRESSURE.md Stage 2): check occupation legality, visibility, active
sieges, own orders, protections and affordability before committing a press candidate.

Exports:
- PM_NONE / PM_ANNEX / PM_LIBERATE / PM_PILLAGE (0..3)
- `build_lib_list(cx)` and `build_lib_listed(cx, listing)` share a tick-cached Liberate scan per faction.
- `build_press_mode(cx, helpers)` -> `aimod_pressmode(mil, fac, v, vo, bkp, orders) -> i32`
  Writes the last rejection triple for `fac` into global maps `'pmact'`, `'pmwhy'`, `'pmclr'`."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.earlybully import emit_bully_prefer_lib
from rules.siegeforecast import emit_besieged

PM_NONE = 0
PM_ANNEX = 1
PM_LIBERATE = 2
PM_PILLAGE = 3


def _has_action(fb, b, cx, s, fac, name, yes, no):
    """Jump to `yes` if `name` is among `s.siege.getAvailableOccupationActions(fac)`, else to `no`."""
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset=no)
    acts = b.call('ent.comp.SiegeComponent.getAvailableOccupationActions', sg, fac)
    fb.op('JNull', reg=acts, offset=no)
    n = b.field(acts, 'length')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    key = fb.dyn(fb.string(name))
    lbl = _uid('pma')
    b.loop_head(lbl)
    fb.op('JSGte', a=i, b=n, offset=no)
    a_s = b.cast(b.call('hl.types.ArrayObj.getDyn', acts, i), 'String')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=a_s, offset=lbl)
    fb.op('JNotEq', a=b.call('String.__compare', a_s, key), b=b.const('i32', 0), offset=lbl)
    fb.op('JAlways', offset=yes)


def _can_pay(fb, b, cx, ctrl, s, fac, name, no):
    """Fall through when `ctrl.hasResources(s.siege.getOccupationActionCost(name, null, fac), null)` is true,
    else jump to `no`."""
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset=no)
    cfn = cx.fn('ent.comp.SiegeComponent.getOccupationActionCost')
    cnull = fb.reg(cx.code.types[cfn.type.value].definition.args[2].value)
    fb.op('Null', dst=cnull)
    costs = fb.reg(cx.code.types[cfn.type.value].definition.ret.value)
    fb.op('Call4', dst=costs, fun=cfn.findex.value, arg0=sg, arg1=fb.string(name), arg2=cnull, arg3=fac)
    hfn = cx.fn('logic.ai.AIController.hasResources')
    hnull = fb.reg(cx.code.types[hfn.type.value].definition.args[2].value)
    fb.op('Null', dst=hnull)
    ok = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=ok, fun=hfn.findex.value, arg0=ctrl, arg1=costs, arg2=hnull)
    fb.op('JFalse', cond=ok, offset=no)


def build_lib_list(cx):
    """Engine-approved Liberate candidates, cached per faction and tick. Callers must leave the array intact."""
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('hl.types.ArrayObj'))
    b = B(fb)
    from rules import cost  # lazy: rules.cost imports log helpers of rules.common
    t0 = cost.start(fb, cx)
    arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=arr)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    mp = _global_map(fb, b, cx, 'liblst')
    cur = b.call('haxe.ds.ObjectMap.get', mp, fb.dyn(0))
    fb.op('JNull', reg=cur, offset='miss')
    ctv = fb.get(cur, 't')
    fb.op('JNull', reg=ctv, offset='miss')
    ct = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ct, src=ctv)
    fb.op('JNotEq', a=ct, b=t, offset='miss')
    carr = b.cast(fb.get(cur, 'arr'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=carr, offset='miss')
    fb.op('Mov', dst=arr, src=carr)
    fb.op('JAlways', offset='end')
    fb.label('miss')
    scan = _global_map(fb, b, cx, 'rscan')
    nodyn = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nodyn)
    fb.op('Mov', dst=arr, src=_new_array(fb, b, cx))
    lib_s = fb.string('Liberate')
    b.call('haxe.ds.ObjectMap.set', scan, fb.dyn(0), fb.dyn(t))
    g2 = fb.try_()
    b.call('logic.ai.$AIMilitary.getSiegeableVillages', arr, lib_s, 0,
           b.call('$HAI.getDefaultStructureArgs', lib_s))
    fb.end_try(g2)
    b.call('haxe.ds.ObjectMap.set', scan, fb.dyn(0), nodyn)
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    b.put(rec, 't', t)
    b.put(rec, 'arr', arr)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(0), fb.dyn(rec))
    fb.label('end')
    fb.end_try(guard)
    cost.stop(fb, b, cx, 'hook.liblisted', t0)
    fb.op('Ret', ret=arr)
    return fb.build()


def build_lib_listed(cx, listing):
    """Whether vanilla lists this specific village for Liberate."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Call1', dst=arr, fun=listing, arg0=0)
    fb.op('JNull', reg=arr, offset='end')
    fb.op('Mov', dst=res, src=b.call('hl.types.ArrayObj.contains', arr, fb.dyn(1)))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_press_mode(cx, helpers):
    """aimod_pressmode(mil, fac, v, vo, bkp, orders) -> i32 (PM_NONE / PM_ANNEX / PM_LIBERATE / PM_PILLAGE).

    `bkp` (`bool`, arg 4) is true when `v` is a real-deadline base-kill leader village (Liberate-only among non-Annex
    modes; false for voluntary presses or non-leader villages). Writes the last rejection triple `(pmact, pmwhy, pmclr)`
    for `fac` (`'-'` on success). Expects `helpers` keys: `dmzv`, `dmzin`, `ddclean`, `liblisted`."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('ent.Faction'), cx.t('ent.Structure'),
                 cx.t('ent.Faction'), cx.t('bool'), cx.t('hl.types.ArrayObj')], cx.t('i32'))
    b = B(fb)
    res = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=res, src=b.const('i32', PM_NONE))
    dash = fb.string('-')
    ract, rwhy, rclr = fb.reg(cx.t('String')), fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    fb.op('Mov', dst=ract, src=dash)
    fb.op('Mov', dst=rwhy, src=dash)
    fb.op('Mov', dst=rclr, src=dash)

    def set_rej(act_s, why_s, clr_s):
        fb.op('Mov', dst=ract, src=fb.string(act_s))
        fb.op('Mov', dst=rwhy, src=fb.string(why_s))
        fb.op('Mov', dst=rclr, src=fb.string(clr_s))

    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='end')
    fb.op('JNotEq', a=3, b=1, offset='not_own')
    set_rej('any', 'own', 'none')
    fb.op('JAlways', offset='store')
    fb.label('not_own')
    ve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ve, src=2)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))

    # 1. Visibility
    fb.op('JTrue', cond=b.call('ent.Faction.isInVisibleCell', 1, ve), offset='vis_ok')
    set_rej('any', 'fog', 'scout')
    fb.op('JAlways', offset='store')
    fb.label('vis_ok')

    # 2. Active visible siege by another faction
    emit_besieged(fb, b, cx, 1, 2, 'not_bsg')
    set_rej('any', 'besieged', 'wait_siege')
    fb.op('JAlways', offset='store')
    fb.label('not_bsg')

    # 3. Existing own MILITARY order targeting `v`
    fb.op('JNull', reg=5, offset='ord_ok')
    on = b.field(5, 'length')
    oi = fb.reg(cx.t('i32'))
    oix = fb.reg(cx.t('i32'))
    mil_t = b.const('i32', MILITARY)
    fb.op('Mov', dst=oi, src=b.const('i32', 0))
    b.loop_head('ol')
    fb.op('JSGte', a=oi, b=on, offset='ord_ok')
    oo = b.cast(b.call('hl.types.ArrayObj.getDyn', 5, oi), 'logic.ai.AIOrder')
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=oo, offset='ol')
    fb.op('EnumIndex', dst=oix, value=b.field(oo, 'type'))
    fb.op('JNotEq', a=oix, b=mil_t, offset='ol')
    otg = b.call('logic.ai.AIOrder.getTarget', oo)
    fb.op('JNotEq', a=otg, b=ve, offset='ol')
    set_rej('any', 'own_ord', 'active')
    fb.op('JAlways', offset='store')
    fb.label('ord_ok')

    # Precompute DMZ membership once for Annex and Liberate checks
    is_dmz = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=is_dmz, fun=helpers['dmzv'], arg0=1, arg1=2)
    ok = fb.reg(cx.t('bool'))

    # 4. Try Annex
    fb.op('JTrue', cond=b.call('logic.ai.AIMilitary.isInSupplyRange', 0, ve), offset='anx_rng')
    set_rej('Annex', 'range', 'step')
    fb.op('JAlways', offset='trynon')
    fb.label('anx_rng')
    fb.op('JFalse', cond=is_dmz, offset='anx_dmz_ok')
    fb.op('Call2', dst=ok, fun=helpers['dmzin'], arg0=1, arg1=2)
    fb.op('JTrue', cond=ok, offset='anx_dmz_ok')
    set_rej('Annex', 'dmz', 'liberate')
    fb.op('JAlways', offset='trynon')
    fb.label('anx_dmz_ok')
    _has_action(fb, b, cx, 2, 1, 'Annex', 'anx_act', 'anx_noact')
    fb.label('anx_noact')
    set_rej('Annex', 'no_act', 'wait')
    fb.op('JAlways', offset='trynon')
    fb.label('anx_act')
    _can_pay(fb, b, cx, ctrl, 2, 1, 'Annex', 'anx_cost')
    fb.op('Mov', dst=res, src=b.const('i32', PM_ANNEX))
    fb.op('JAlways', offset='ok_ret')
    fb.label('anx_cost')
    set_rej('Annex', 'cost', 'auth')

    # 5. Protections before non-Annex (ddclean, akeep)
    fb.label('trynon')
    pz = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=pz, offset='no_dd')
    fb.op('Call2', dst=ok, fun=helpers['ddclean'], arg0=1, arg1=pz)
    fb.op('JFalse', cond=ok, offset='no_dd')
    set_rej('non_annex', 'ddclean', 'annex_ring')
    fb.op('JAlways', offset='store')
    fb.label('no_dd')
    akt = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'akeep', 1), fb.dyn(ve))
    fb.op('JNull', reg=akt, offset='no_ak')
    akq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=akq, src=akt)
    fb.op('Sub', dst=akq, a=t, b=akq)
    fb.op('JSGte', a=akq, b=b.const('f64', AKEEP_T), offset='no_ak')
    set_rej('non_annex', 'akeep', 'wait_annex')
    fb.op('JAlways', offset='store')
    fb.label('no_ak')

    # Check Pillage action once (gates whether Liberate is the only viable mode)
    has_pil = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=has_pil, value=False)
    _has_action(fb, b, cx, 2, 1, 'Pillage', 'hp_y', 'hp_n')
    fb.label('hp_y')
    fb.op('Bool', dst=has_pil, value=True)
    fb.label('hp_n')

    # 6. Try Liberate when DMZ, real-deadline bkp, Pillage is unavailable, or bully target prefers Liberate
    fb.op('JTrue', cond=is_dmz, offset='trylib')
    fb.op('JTrue', cond=4, offset='trylib')
    fb.op('JFalse', cond=has_pil, offset='trylib')
    emit_bully_prefer_lib(fb, b, cx, 1, 3, 'trylib')
    fb.op('JAlways', offset='trypil')

    fb.label('trylib')
    _has_action(fb, b, cx, 2, 1, 'Liberate', 'lib_act', 'lib_noact')
    fb.label('lib_noact')
    set_rej('Liberate', 'no_act', 'wait')
    fb.op('JAlways', offset='trypil')
    fb.label('lib_act')
    _can_pay(fb, b, cx, ctrl, 2, 1, 'Liberate', 'lib_cost')
    # When Liberate is the only viable mode (Pillage unavailable), confirm engine's Liberate list admits `v`
    fb.op('JTrue', cond=has_pil, offset='lib_ok')
    fb.op('Call2', dst=ok, fun=helpers['liblisted'], arg0=1, arg1=2)
    fb.op('JTrue', cond=ok, offset='lib_ok')
    set_rej('Liberate', 'liblist', 'reach')
    fb.op('JAlways', offset='trypil')
    fb.label('lib_cost')
    set_rej('Liberate', 'cost', 'res')
    fb.op('JAlways', offset='trypil')
    fb.label('lib_ok')
    fb.op('Mov', dst=res, src=b.const('i32', PM_LIBERATE))
    fb.op('JAlways', offset='ok_ret')

    # 7. Try Pillage (only when not real-deadline bkp)
    fb.label('trypil')
    fb.op('JTrue', cond=4, offset='store')
    fb.op('JFalse', cond=has_pil, offset='store')
    _can_pay(fb, b, cx, ctrl, 2, 1, 'Pillage', 'pil_cost')
    fb.op('Mov', dst=res, src=b.const('i32', PM_PILLAGE))
    fb.op('JAlways', offset='ok_ret')
    fb.label('pil_cost')
    set_rej('Pillage', 'cost', 'res')
    fb.op('JAlways', offset='store')

    fb.label('ok_ret')
    fb.op('Mov', dst=ract, src=dash)
    fb.op('Mov', dst=rwhy, src=dash)
    fb.op('Mov', dst=rclr, src=dash)
    fb.label('store')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'pmact'), fb.dyn(1), fb.dyn(ract))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'pmwhy'), fb.dyn(1), fb.dyn(rwhy))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'pmclr'), fb.dyn(1), fb.dyn(rclr))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()
