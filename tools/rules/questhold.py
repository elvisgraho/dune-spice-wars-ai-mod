"""Quest hold (docs/AI-POLICY.md "Quest Spice"): vanilla's AI completes the quests it is offered by itself
(`AIQuests.checkQuests`: a pending subquest is completed `AI_Quests_AutoSolveTime` days after it appears, with the chance
`AI_Quests_AutoSolveChances`). The Contraband Supply quests (`CSW_*`; a new one every `Quest_Contraband_CommonDuration` +
`Quest_Contraband_GracePeriod` = 30 days = 900 s once `Unlock_ContrabandQuests` is held) each cost the condition's Spice (100:
`Me_HasTRes` Spice 100, effect `TRes_Lose` Spice by that condition's value) for 30-100 of another resource. The tax never
enters that choice: killplan 20261218-082449, Atreides `snap spi` 269 -> 192 at g1410-1440, 106 -> 25 at g2310-2340, 239 -> 163 at
g3210-3240 (net Spice rate +12 to +25 / 30 s over each, no trade, no Spice-costing building, operation or unit in the data) and
the tax missed at g1500 (`taxat` 240 vs 273).

The `Subquest.complete` call in `AIQuests.checkQuests` is wrapped, and so is the one in `AIQuests.tryResolveSubquest`: a subquest of
group 3 (`AIQuests.canSolve`) is completed there the moment its conditions hold, with no pending timer (killplan 20261218-140258:
Fremen `RM_FindValuables` (`Me_HasTRes` Spice 300, `TRes_Lose` Spice, +2000 Solari) took 300 of 330 Spice at g1930, 320 s before a
tax of 516, `taxat` g2250 stk 30 ok 0; no `qhold` row: that call site was not wrapped; Atreides lost 284 the same way at g3430).
Both callers get the same wrapper (the hold below). The Spice the subquest takes is read from its own data: the
`Me_HasTRes` conditions on the Spice resource (`inf.conditions`: target.resource, vals[0].val), the largest. A subquest that takes no
Spice runs as vanilla. A Spice one is refused (vanilla's `Invalid`; the pending record stays and the next pass asks again until the
quest expires) when the stock after paying plus the conservative harvest to the tax (net Spice rate x time left x TR_HARVEST) is
under the cost of the tax (`getCurrentContractCost`), read through the one reserve reading `rules/taxreading.py`: a tax past its
date and not yet paid (it is paid 0.3-1.4 s after the date) is due now, time left 0, never "no tax" (killplan 20261218-100309:
Fremen's quest took 100 Spice at g1500.2-1500.9, `taxat` stk 305 vs cost 365; the old `rem <= 0 -> vanilla` let it through).
Row `qhold` (f, price, stock, cost, rem, net, late, slack) once per faction per QH_LOG_T s, every 2 s inside TR_MINREM of the date
and past it (late = seconds past the date, slack = what the stock would be short of the tax after paying). Fails safe: any error runs vanilla."""
from rules.common import *  # noqa: F401,F403
from rules.army import _one_site
from rules.taxreading import emit_tax_reading
from rules.vgate import vanilla_gate

CALLERS = ('logic.ai.AIQuests.checkQuests', 'logic.ai.AIQuests.tryResolveSubquest')  # every caller of Subquest.complete in the AI


def build_quest_hold(cx, helpers, new_ids):
    """quest-hold wrapper (module doc) on the Subquest.complete call in each of CALLERS."""
    for caller in CALLERS:
        site = _one_site(cx, caller, 'logic.faction.Subquest.complete')
        fn = cx.fn('logic.faction.Subquest.complete')
        ft = cx.code.types[fn.type.value].definition
        fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=fn.type.value)
        b = B(fb)
        res = fb.reg(ft.ret.value)
        names = [c.name.resolve(cx.code) for c in cx.code.types[ft.ret.value].definition.constructs]
        held = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=held, value=False)
        guard = fb.try_()
        zero = b.const('f64', 0)
        fac = b.as_a(b.call('logic.faction.Subquest.get_owner', 0), 'ent.Faction', 'e')
        fb.op('JNull', reg=fac, offset='e')
        vanilla_gate(fb, b, fac, 'e')  # a VANILLA_FACTIONS faction runs vanilla's completion unchanged
        price, v, proj, slack = (fb.reg(cx.t('f64')) for _ in range(4))
        fb.op('Mov', dst=price, src=zero)
        conds = b.cast(fb.get(0, 'inf', 'conditions'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=conds, offset='e')
        k = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=k, src=b.const('i32', 0))
        b.loop_head('cl')
        fb.op('JSGte', a=k, b=b.field(conds, 'length'), offset='cd')
        el = b.call('hl.types.ArrayObj.getDyn', conds, k)
        fb.op('Incr', dst=k)
        rd = fb.get(el, 'target', 'resource')
        fb.op('JNull', reg=rd, offset='cl')
        rs = fb.reg(cx.t('String'))
        fb.op('SafeCast', dst=rs, src=rd)
        fb.op('JNull', reg=rs, offset='cl')
        fb.op('JNotEq', a=b.call('String.__compare', rs, fb.dyn(fb.string('Spice'))), b=b.const('i32', 0), offset='cl')
        vs = b.cast(fb.get(el, 'vals'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=vs, offset='cl')
        fb.op('JSLte', a=b.field(vs, 'length'), b=b.const('i32', 0), offset='cl')
        vd = fb.get(b.call('hl.types.ArrayObj.getDyn', vs, b.const('i32', 0)), 'val')
        fb.op('JNull', reg=vd, offset='cl')
        fb.op('SafeCast', dst=v, src=vd)
        fb.op('JSLte', a=v, b=price, offset='cl')
        fb.op('Mov', dst=price, src=v)
        fb.op('JAlways', offset='cl')
        fb.label('cd')
        fb.op('JSLte', a=price, b=zero, offset='e')  # takes no Spice: vanilla
        cost, rem, late, stock, prod = emit_tax_reading(fb, b, cx, fac, 'e')  # rules/taxreading.py: the one tax reserve reading
        fb.op('Mul', dst=proj, a=prod, b=rem)
        fb.op('Mul', dst=proj, a=proj, b=b.const('f64', TR_HARVEST))
        fb.op('Add', dst=proj, a=proj, b=stock)
        fb.op('Sub', dst=proj, a=proj, b=price)
        fb.op('Sub', dst=slack, a=proj, b=cost)
        fb.op('JSGte', a=slack, b=zero, offset='e')  # the tax stays covered after paying: vanilla
        fb.op('Bool', dst=held, value=True)
        # the row of a refusal: every 2 s inside TR_MINREM of the due date (and past it), else every QH_LOG_T s
        far, go = _uid('qhf'), _uid('qhg')
        fb.op('JSGt', a=rem, b=b.const('f64', TR_MINREM), offset=far)
        _throttle(fb, b, cx, 'qhdue', fac, 2, 'e')
        fb.op('JAlways', offset=go)
        fb.label(far)
        _throttle(fb, b, cx, 'qhold', fac, QH_LOG_T, 'e')
        fb.label(go)
        _log_ev(fb, b, cx, helpers, 'qhold', [('f', fb.get(fac, 'kind')), ('price', price), ('stock', stock), ('cost', cost),
                                             ('rem', rem), ('net', prod), ('late', late), ('slack', slack)])
        fb.label('e')
        fb.end_try(guard)
        fb.op('JTrue', cond=held, offset='h')
        fb.op('CallN', dst=res, fun=fn.findex.value, args=list(range(len(ft.args))))
        fb.label('r')
        fb.op('Ret', ret=res)
        fb.label('h')
        fb.op('MakeEnum', dst=res, construct=names.index('Invalid'), args=[])
        fb.op('Ret', ret=res)
        w = fb.build()
        site.df['fun'].value = w  # the faction gate is inside (vanilla_gate): the owner is behind a getter, not a field path
        new_ids.add(w)
    return {'quest-hold': 1}
