"""Annex stall (`astall`): an Annex order that can neither pay nor start its capture is called off, so its armies are free.

Why (killplan 005819, Smugglers' order 48567 on Aldalus): the village was neutral at launch (Annex cost 205 Authority, stock
272). Atreides took it at g2833, so the order's target became an enemy village: the engine prices an Annex of a village a
faction owns higher (`concatAnnexationCostDetails`: x`Annexation_EnemyOutpost_CostFactor` 1.2 and the enemy-village term, about
295 here: the `ares` rows of the next 300 s reserve 315 = 295 + ANNEX_RISE) while Smugglers' Authority stood at 243-283. The
cost is paid when the capture starts, not at launch. `AIOrders.checkActionOrder` (SiegeAction phase) calls
`startOccupationAction` for an idle unit and ignores its refusal (MissingResources, BlockedBy, RequireUnlock: `EReason`), and no
termination closure looks at it, so the order stood 297 s (a 6-day enemy Annex is 180 s) with `sfire` `od` true (occupied),
`pr` 0, `ml` false, `dn` 0, its armies at 11-12 hp, until a forced peace cancelled it. No stall rule saw it: `drain` needs
militia or guns on the target, `release` / `rejoin` need progress > 0, `cfire` is Cease Fire, vanilla has none. Also, `ares`
counts an Annex with no progress as still owing its price, so the stuck order held 315 of Smugglers' Authority back from every
other Annex (Damwahad 490, Aranin 520) all that time.

aimod_astall(mil, dt), in the tick chain every ASTALL_CHECK s: each of our Military orders in Action with siege action Annex
on a structure whose capture has not started (`SiegeComponent.occupationAction` null: a started action is paid and runs) is
stalled while either holds:
  price: another faction owns the village and our Authority stock is below its Annex cost for us (what the order now is: an
         enemy-village Annex at its new price; neutral targets are left to `ares` / vanilla's wait, as before);
  idle:  our faction occupies it, no militia stands, and still no action runs (whatever the refusal).
A stall that lasts ASTALL_T s without a break (the stock reaching the cost, the capture starting or the order ending resets
it: map `astall0` order -> first stalled time) cancels the order (`AIOrder.stop` Cancel, `dstop` src astall): the armies go
back to the planner, which prices Annex, Liberate, Pillage and the raid choices by what the village is now (vanilla refuses an
Annex again until the stock covers the cost). No lost-siege memory is set: nothing was lost there but time. A siege that
progresses (an action running) is never touched, so a siege on the leader's village stays; a stall on it is the only case.

Regroup-stall rescue (Match #45 Dal-wahad 478.5 s Shuttle deadlock; PillageSietch 1,562 s deadlock): for ANY Military order
on a Structure in phase Regroup (3) (`Annex`, `PillageSietch`, `Dismantle`, `Liberate`, `Pillage`, `Raze`, etc.), track
the farthest live non-militia army's distance to the target (`max_d`, map `astrd`) and last progress timestamp (map `astrg`).
Any live order army currently in transit (`isTransported`: Shuttle/Worm) or fighting (`isFighting`) clears `astrd` and refreshes
`astrg` so active flights, worm rides, and en-route fights never trip the clock. Whenever `max_d` drops by at least
ASTALL_REGROUP_PROG (25 u), both `astrd` and `astrg` reset so normal long marches across the map are never cancelled; if `max_d`
fails to decrease by 25 u for ASTALL_REGROUP_T (90 s) while stuck in Regroup, the order is cancelled cleanly (`why=regroup`) so
it cannot lock armies or Authority (`annex-spacing` `owe=1`) for minutes.

Row `astall`: f, oid, tgt, why (price / idle / regroup / air_only), au, cost, age (s stalled). Fails safe: in a trap.
UNVERIFIED live: that the refusal is MissingResources (the rows fit it: `ares` need - ANNEX_RISE - own price = 295 > stock)."""
from rules.commands import _order_change
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers

ENGAGE = 4
ASTALL_REGROUP_T = 90.0     # s: Annex stuck in Regroup with no progress toward target -> cancel
ASTALL_REGROUP_PROG = 25.0  # u: farthest-army distance reduction that counts as progress and resets the Regroup clock
ASTALL_ACTION_T = 90.0      # s: ACTION occupation siege stuck with occ==0, 0 progress, no combat -> cancel (`stale`)


def build_astall(cx, helpers):
    """aimod_astall(mil, dt) (see module doc)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='end')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _tick(fb, b, cx, t, ASTALL_CHECK, 'end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    k, ix, ph, ui, ucnt = (fb.reg(cx.t('i32')) for _ in range(5))
    zi = b.const('i32', 0)
    au, age, cost, maxd, curd, prevd = (fb.reg(cx.t('f64')) for _ in range(6))
    zero = b.const('f64', 0)
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    tgt, ae = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    owner = fb.reg(cx.t('ent.Faction'))
    why = fb.reg(cx.t('String'))
    m0 = _global_map(fb, b, cx, 'astall0')
    mrg = _global_map(fb, b, cx, 'astrg')
    mrd = _global_map(fb, b, cx, 'astrd')
    msa = _global_map(fb, b, cx, 'astact')
    fb.op('Mov', dst=k, src=b.field(orders, 'length'))
    b.loop_head('o')
    fb.op('JSLte', a=k, b=zi, offset='end')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    fb.op('Mov', dst=o, src=b.cast(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder'))
    fb.op('JNull', reg=o, offset='o')
    fb.op('EnumIndex', dst=ix, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset='o')
    fb.op('Mov', dst=ph, src=b.field(o, 'phase'))
    fb.op('JEq', a=ph, b=b.const('i32', ACTION), offset='ph_ok')
    fb.op('JEq', a=ph, b=b.const('i32', ENGAGE), offset='ph_ok')
    fb.op('JNotEq', a=ph, b=b.const('i32', REGROUP), offset='o')
    fb.label('ph_ok')
    fb.op('Mov', dst=tgt, src=b.call('logic.ai.AIOrder.getTarget', o))
    fb.op('JNull', reg=tgt, offset='o')
    s = b.as_a(tgt, 'ent.Structure', 'o')
    sa = b.cast(fb.get(o, 'siegeAction'), 'String')
    # Air/deployed-only occupation siege (Mimkhelon C_Frigate 1,271s; Yedad C_Drone_Deployed 595s): flyers and
    # deployed units cannot occupy non-main-base structures. Cancel when 0 live mobile ground (!isFlying && !isDeployed)
    # units remain in o.units (and >=1 live flyer/deployed) and our faction does not already occupy s.
    fb.op('JNull', reg=sa, offset='air_ok')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset='air_ok')
    sg_a = b.field(s, 'siege')
    fb.op('JNull', reg=sg_a, offset='air_ok')
    fb.op('JEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg_a), b=fac, offset='air_ok')
    au_u = b.field(o, 'units')
    fb.op('JNull', reg=au_u, offset='air_ok')
    au_len = b.field(au_u, 'length')
    fb.op('JSLte', a=au_len, b=zi, offset='air_ok')
    fb.op('Mov', dst=ucnt, src=zi)
    fb.op('Mov', dst=ui, src=zi)
    b.loop_head('air_u')
    fb.op('JSGte', a=ui, b=au_len, offset='air_ud')
    aud = b.call('hl.types.ArrayObj.getDyn', au_u, ui)
    fb.op('Incr', dst=ui)
    fb.op('JNull', reg=aud, offset='air_u')
    aua = b.as_a(aud, 'ent.Unit', 'air_u')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', aua), offset='air_u')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', aua), offset='air_ni')
    fb.op('JFalse', cond=b.call('ent.Unit.isDeployed', aua), offset='air_ok')
    fb.label('air_ni')
    fb.op('Incr', dst=ucnt)
    fb.op('JAlways', offset='air_u')
    fb.label('air_ud')
    fb.op('JSLte', a=ucnt, b=zi, offset='air_ok')
    fb.op('Mov', dst=age, src=zero)
    fb.op('Mov', dst=cost, src=zero)
    fb.op('Call2', dst=au, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=fac,
          arg1=b.const('i32', RES_AUTHORITY))
    fb.op('Mov', dst=why, src=fb.string('air_only'))
    fb.op('JAlways', offset='ast_do')
    fb.label('air_ok')
    fb.op('JEq', a=ph, b=b.const('i32', REGROUP), offset='ast_rg')
    b.call('haxe.ds.ObjectMap.remove', mrg, fb.dyn(o))
    b.call('haxe.ds.ObjectMap.remove', mrd, fb.dyn(o))
    fb.op('JEq', a=ph, b=b.const('i32', ACTION), offset='ast_act')
    b.call('haxe.ds.ObjectMap.remove', msa, fb.dyn(o))
    fb.op('JAlways', offset='o')
    fb.label('ast_act')
    fb.op('JNull', reg=sa, offset='o')
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset='o')
    # Stale ACTION timeout: non-MainBase occupation siege stuck with occ==0, 0 progress, and no combat for >= 90s
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset='act_anx')
    fb.op('JNotNull', reg=b.field(sg, 'occupationAction'), offset='act_clr')
    fb.op('JSGt', a=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg), b=zero, offset='act_clr')
    fb.op('JEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset='act_clr')
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.hasBesiegersInCombat', sg), offset='act_clr')
    su_u = b.field(o, 'units')
    fb.op('JNull', reg=su_u, offset='act_age')
    fb.op('Mov', dst=ui, src=zi)
    b.loop_head('act_u')
    fb.op('JSGte', a=ui, b=b.field(su_u, 'length'), offset='act_age')
    sud = b.call('hl.types.ArrayObj.getDyn', su_u, ui)
    fb.op('Incr', dst=ui)
    fb.op('JNull', reg=sud, offset='act_u')
    sua = b.as_a(sud, 'ent.Army', 'act_u')
    fb.op('JTrue', cond=b.field(sua, 'isMilitia'), offset='act_u')
    fb.op('Mov', dst=ae, src=sua)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ae), offset='act_u')
    fb.op('JTrue', cond=b.call('ent.Entity.isTransported', ae), offset='act_clr')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='act_clr')
    fb.op('JAlways', offset='act_u')
    fb.label('act_age')
    _age(fb, b, cx, msa, o, t, 'act_new', dst=age)
    fb.op('JSLt', a=age, b=b.const('f64', ASTALL_ACTION_T), offset='act_anx')
    fb.op('Mov', dst=cost, src=zero)
    fb.op('JNotEq', a=b.call('String.__compare', sa, fb.dyn(fb.string('Annex'))), b=zi, offset='act_au')
    fb.op('Mov', dst=cost, src=_annex_cost(fb, b, cx, s, fac))
    fb.label('act_au')
    fb.op('Call2', dst=au, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=fac,
          arg1=b.const('i32', RES_AUTHORITY))
    fb.op('Mov', dst=why, src=fb.string('stale'))
    fb.op('JAlways', offset='ast_do')
    fb.label('act_new')
    b.call('haxe.ds.ObjectMap.set', msa, fb.dyn(o), fb.dyn(t))
    fb.op('JAlways', offset='act_anx')
    fb.label('act_clr')
    b.call('haxe.ds.ObjectMap.remove', msa, fb.dyn(o))
    fb.label('act_anx')
    fb.op('JNotEq', a=b.call('String.__compare', sa, fb.dyn(fb.string('Annex'))), b=zi, offset='o')
    fb.op('JNotNull', reg=b.field(sg, 'occupationAction'), offset='clr')  # the capture runs: paid, never stalled
    fb.op('Mov', dst=owner, src=b.call('ent.Entity.get_owner', s))
    fb.op('Mov', dst=cost, src=_annex_cost(fb, b, cx, s, fac))  # f64 register: the Annex price for us now
    fb.op('Call2', dst=au, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=fac,
          arg1=b.const('i32', RES_AUTHORITY))
    fb.op('Mov', dst=why, src=fb.string('price'))
    fb.op('JNull', reg=owner, offset='ast_occ')  # neutral: only the idle test
    fb.op('JEq', a=owner, b=fac, offset='clr')
    fb.op('JSLt', a=au, b=cost, offset='ast_st')  # another faction's village we cannot pay for
    fb.label('ast_occ')
    fb.op('Mov', dst=why, src=fb.string('idle'))
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset='clr')
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.hasActiveMilitia', sg), offset='clr')
    fb.label('ast_st')
    _age(fb, b, cx, m0, o, t, 'ast_new', dst=age)
    fb.op('JSLt', a=age, b=b.const('f64', ASTALL_T), offset='o')
    fb.label('ast_do')
    _log_ev(fb, b, cx, helpers, 'astall', [('f', fb.get(fac, 'kind')), ('oid', fb.get(o, '__uid')), ('tgt', tgt),
                                           ('why', why), ('au', au), ('cost', cost), ('age', age)])
    b.call('haxe.ds.ObjectMap.remove', m0, fb.dyn(o))
    b.call('haxe.ds.ObjectMap.remove', mrg, fb.dyn(o))
    b.call('haxe.ds.ObjectMap.remove', mrd, fb.dyn(o))
    b.call('haxe.ds.ObjectMap.remove', msa, fb.dyn(o))
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    _order_change(fb, b, cx, o, 'stop', cancel)
    fb.op('JAlways', offset='end')  # one per pass: the order list changed
    fb.label('ast_new')
    b.call('haxe.ds.ObjectMap.set', m0, fb.dyn(o), fb.dyn(t))
    fb.op('JAlways', offset='o')
    fb.label('clr')
    b.call('haxe.ds.ObjectMap.remove', m0, fb.dyn(o))
    fb.op('JAlways', offset='o')
    fb.label('ast_rg')
    b.call('haxe.ds.ObjectMap.remove', msa, fb.dyn(o))
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='o')
    ulen = b.field(units, 'length')
    fb.op('JSLte', a=ulen, b=zi, offset='o')
    fb.op('Mov', dst=ucnt, src=zi)
    fb.op('Mov', dst=maxd, src=zero)
    fb.op('Mov', dst=ui, src=zi)
    b.loop_head('rg_u')
    fb.op('JSGte', a=ui, b=ulen, offset='rg_ud')
    ud = b.call('hl.types.ArrayObj.getDyn', units, ui)
    fb.op('Incr', dst=ui)
    fb.op('JNull', reg=ud, offset='rg_u')
    ua = b.as_a(ud, 'ent.Army', 'rg_u')
    fb.op('JTrue', cond=b.field(ua, 'isMilitia'), offset='rg_u')
    fb.op('Mov', dst=ae, src=ua)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ae), offset='rg_u')
    fb.op('JTrue', cond=b.call('ent.Entity.isTransported', ae), offset='rg_act')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='rg_act')
    fb.op('Incr', dst=ucnt)
    fb.op('Mov', dst=curd, src=b.call('ent.Entity.getDistTo', ae, tgt))
    fb.op('JSLte', a=curd, b=maxd, offset='rg_u')
    fb.op('Mov', dst=maxd, src=curd)
    fb.op('JAlways', offset='rg_u')
    fb.label('rg_act')
    b.call('haxe.ds.ObjectMap.remove', mrd, fb.dyn(o))
    b.call('haxe.ds.ObjectMap.set', mrg, fb.dyn(o), fb.dyn(t))
    fb.op('JAlways', offset='o')
    fb.label('rg_ud')
    fb.op('JSLte', a=ucnt, b=zi, offset='o')
    dv = b.call('haxe.ds.ObjectMap.get', mrd, fb.dyn(o))
    fb.op('JNull', reg=dv, offset='rg_rst')
    fb.op('SafeCast', dst=prevd, src=dv)
    fb.op('Sub', dst=curd, a=prevd, b=b.const('f64', ASTALL_REGROUP_PROG))
    fb.op('JSLte', a=maxd, b=curd, offset='rg_rst')
    _age(fb, b, cx, mrg, o, t, 'rg_rst', dst=age)
    fb.op('JSLt', a=age, b=b.const('f64', ASTALL_REGROUP_T), offset='o')
    fb.op('Mov', dst=cost, src=zero)
    fb.op('JNull', reg=sa, offset='rg_au')
    fb.op('JNotEq', a=b.call('String.__compare', sa, fb.dyn(fb.string('Annex'))), b=zi, offset='rg_au')
    fb.op('Mov', dst=cost, src=_annex_cost(fb, b, cx, s, fac))
    fb.label('rg_au')
    fb.op('Call2', dst=au, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=fac,
          arg1=b.const('i32', RES_AUTHORITY))
    fb.op('Mov', dst=why, src=fb.string('regroup'))
    fb.op('JAlways', offset='ast_do')
    fb.label('rg_rst')
    b.call('haxe.ds.ObjectMap.set', mrd, fb.dyn(o), fb.dyn(maxd))
    b.call('haxe.ds.ObjectMap.set', mrg, fb.dyn(o), fb.dyn(t))
    fb.op('JAlways', offset='o')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
