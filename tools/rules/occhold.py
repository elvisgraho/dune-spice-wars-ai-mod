"""Occupiers stay (`aimod_occhold`): keeper-only hold out of vanilla's Resupply during active occupation.

Engine (`SiegeComponent.updateOccupation`): occupation speed does NOT scale with army count — 1 permanent ground keeper
occupies at the exact same speed as 19 units. Holding every occupying army froze entire stacks for 165+ s.

Rule: `aimod_occhold(army) -> bool`, read by heal/picks.py `no_regen_heal` (the Resupply pull):
- Fast-reject (`False`): null/no `occupiedStructure`, no `occupationAction`, not our occupation, main base, flying, out of
  occupation range, life < LIFE_CRIT, or supply share < DR_HOLD_SUP.
- Active combat (`sg.contested` or `sg.hasActiveMilitia()`): hold all in-range armies (`True`).
- Uncontested active occupation: scan `sg.occupyingArmies` for the single designated keeper = weakest eligible
  non-flying ground army in range (preferring `hasSafeRegen` permanent over temporary, lowest `__uid` tie-break).
  Check local hostile threat near `oc` within LOCAL (250u: `nvil_threat` / `threat` + `neutral` + `cover`).
  If `local_threat <= 0`: return `True` ONLY for `army == keeper` (`False` for all excess armies).
  If `local_threat > 0`: return `True` for `keeper` and deterministic lowest-`__uid` defenders until cumulative power
  covers `ENTER * local_threat`; release all excess (`False`). False on any error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers


def build_occhold(cx, helpers):
    fb = FB(cx, [cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    oc = b.field(0, 'occupiedStructure')
    fb.op('JNull', reg=oc, offset='end')
    sg = b.field(oc, 'siege')
    fb.op('JNull', reg=sg, offset='end')
    fb.op('JNull', reg=b.field(sg, 'occupationAction'), offset='end')  # no action running: nothing to hold the gauge for
    own = b.call('ent.Entity.get_owner', 0)
    fb.op('JNull', reg=own, offset='end')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=own, offset='end')  # not our occupation
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', oc), offset='end')  # the base-kill campaign's own
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', 0), offset='end')  # flyers cannot occupy
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, 0), offset='end')  # out of range
    life_min, sup_min = _ratio(fb, b, LIFE_CRIT), _ratio(fb, b, DR_HOLD_SUP)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', 0), b=life_min, offset='end')
    q = _supply_share(fb, b, cx, 0, 'end')
    fb.op('JSLt', a=q, b=sup_min, offset='end')
    # Active combat: keep holding every in-range occupier
    fb.op('JTrue', cond=b.field(sg, 'contested'), offset='hold')
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.hasActiveMilitia', sg), offset='hold')
    # Uncontested active occupation: scan sg.occupyingArmies for the single designated keeper
    occ_apd = b.field(sg, 'occupyingArmies')
    fb.op('JNull', reg=occ_apd, offset='hold')
    occ_raw = b.field(occ_apd, 'array')
    fb.op('JNull', reg=occ_raw, offset='hold')
    occ_arr = b.cast(occ_raw, 'hl.types.ArrayObj')
    fb.op('JNull', reg=occ_arr, offset='hold')
    olen = b.field(occ_arr, 'length')
    fb.op('JSLte', a=olen, b=b.const('i32', 0), offset='hold')
    oce = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=oce, src=oc)
    no_ent = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=no_ent)
    t_false = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_false, value=False)
    no_arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=no_arr)
    zero, local = b.const('f64', 0), b.const('f64', LOCAL)
    lth = fb.reg(cx.t('f64'))
    th_fn = helpers.get('nvil_threat') or helpers['threat']
    fb.op('Call3', dst=lth, fun=th_fn, arg0=own, arg1=oce, arg2=local)
    if 'neutral' in helpers:
        fb.op('Call3', dst=q, fun=helpers['neutral'], arg0=own, arg1=oce, arg2=local)
        fb.op('Add', dst=lth, a=lth, b=q)
    fb.op('CallN', dst=q, fun=helpers['cover'], args=[own, oce, no_ent, t_false, no_arr])
    fb.op('Add', dst=lth, a=lth, b=q)
    pw = helpers['pw']
    i = fb.reg(cx.t('i32'))
    p, sq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    u = fb.reg(cx.t('i32'))
    big, big_i = b.const('f64', 1 << 30), b.const('i32', 0x7fffffff)
    weak, weakr = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=weak)
    fb.op('Null', dst=weakr)
    best, bestr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best, src=big)
    fb.op('Mov', dst=bestr, src=big)
    best_u, bestr_u = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=best_u, src=big_i)
    fb.op('Mov', dst=bestr_u, src=big_i)
    # Pass 1: weakest eligible non-flying ground occupier (prefer hasSafeRegen, deterministic lowest __uid tie-break)
    a = _army_loop(fb, b, occ_arr, olen, i, 'p1', 'p1d')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', a), b=own, offset='p1')
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, a), offset='p1')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='p1')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=life_min, offset='p1')
    _supply_share(fb, b, cx, a, 'p1', q=sq)
    fb.op('JSLt', a=sq, b=sup_min, offset='p1')
    fb.op('Call1', dst=p, fun=pw, arg0=a)
    fb.op('Mov', dst=u, src=b.field(a, '__uid'))
    fb.op('JSGt', a=p, b=best, offset='p1r')
    fb.op('JSLt', a=p, b=best, offset='p1w_set')
    fb.op('JSGte', a=u, b=best_u, offset='p1r')
    fb.label('p1w_set')
    fb.op('Mov', dst=best, src=p)
    fb.op('Mov', dst=best_u, src=u)
    fb.op('Mov', dst=weak, src=a)
    fb.label('p1r')
    fb.op('JFalse', cond=b.call('ent.Unit.hasSafeRegen', a), offset='p1')
    fb.op('JSGt', a=p, b=bestr, offset='p1')
    fb.op('JSLt', a=p, b=bestr, offset='p1r_set')
    fb.op('JSGte', a=u, b=bestr_u, offset='p1')
    fb.label('p1r_set')
    fb.op('Mov', dst=bestr, src=p)
    fb.op('Mov', dst=bestr_u, src=u)
    fb.op('Mov', dst=weakr, src=a)
    fb.op('JAlways', offset='p1')
    fb.label('p1d')
    fb.op('JNull', reg=weakr, offset='p1k')
    fb.op('Mov', dst=weak, src=weakr)
    fb.op('Mov', dst=best, src=bestr)
    fb.label('p1k')
    fb.op('JNotNull', reg=weak, offset='has_kp')
    fb.op('JAlways', offset='hold')
    fb.label('has_kp')
    fb.op('JEq', a=0, b=weak, offset='hold')
    fb.op('JSLte', a=lth, b=zero, offset='end')
    # Local threat > 0: hold keeper + lowest-__uid defenders until cumulative power reaches ENTER * local_threat
    req_pw = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=req_pw, a=lth, b=_ratio(fb, b, ENTER))
    acc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=acc, src=best)
    fb.op('JSGte', a=acc, b=req_pw, offset='end')
    my_u = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=my_u, src=b.field(0, '__uid'))
    x = _army_loop(fb, b, occ_arr, olen, i, 'p2', 'hold')
    fb.op('JEq', a=x, b=weak, offset='p2')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', x), b=own, offset='p2')
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, x), offset='p2')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', x), b=life_min, offset='p2')
    _supply_share(fb, b, cx, x, 'p2', q=sq)
    fb.op('JSLt', a=sq, b=sup_min, offset='p2')
    fb.op('Mov', dst=u, src=b.field(x, '__uid'))
    fb.op('JSGte', a=u, b=my_u, offset='p2')
    fb.op('Call1', dst=p, fun=pw, arg0=x)
    fb.op('Add', dst=acc, a=acc, b=p)
    fb.op('JSGte', a=acc, b=req_pw, offset='end')
    fb.op('JAlways', offset='p2')
    fb.label('hold')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()
