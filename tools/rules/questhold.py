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
        site.df['fun'].value = w  # the faction gate is inside (vanilla_gate): the owner is behind a field path
        new_ids.add(w)
    return {'quest-hold': 1}


QC_PERIOD = 5          # s: per-faction throttle for legitimate quest claiming
QC_URGENT_T = 180      # s (6 days): claim fallback subquests before quest expiry
QC_LOAN_T = 120        # s (4 days): CHOAMLoan expiry fallback window
QC_UC_PROG = 0.6       # UC_WorkWithCell minimum kill tracker ratio (3/5 kills) before urgent window


def _emit_spice_safe(fb, b, cx, fac, sq, zero, unsafe_lbl):
    """Jump to `unsafe_lbl` if subquest `sq` spends Spice and paying would leave projected Spice under next Guild Tax.
    Mirrors `build_quest_hold`'s exact Spice-cost scan and `emit_tax_reading` reserve check."""
    done, cl, cd = _uid('qsd'), _uid('qscl'), _uid('qscd')
    zi = b.const('i32', 0)
    price, v, proj, slack = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=price, src=zero)
    conds = b.cast(fb.get(sq, 'inf', 'conditions'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=conds, offset=done)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(cl)
    fb.op('JSGte', a=k, b=b.field(conds, 'length'), offset=cd)
    el = b.call('hl.types.ArrayObj.getDyn', conds, k)
    fb.op('Incr', dst=k)
    rd = fb.get(el, 'target', 'resource')
    fb.op('JNull', reg=rd, offset=cl)
    rs = fb.reg(cx.t('String'))
    fb.op('SafeCast', dst=rs, src=rd)
    fb.op('JNull', reg=rs, offset=cl)
    fb.op('JNotEq', a=b.call('String.__compare', rs, fb.dyn(fb.string('Spice'))), b=zi, offset=cl)
    vs = b.cast(fb.get(el, 'vals'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=vs, offset=cl)
    fb.op('JSLte', a=b.field(vs, 'length'), b=zi, offset=cl)
    vd = fb.get(b.call('hl.types.ArrayObj.getDyn', vs, zi), 'val')
    fb.op('JNull', reg=vd, offset=cl)
    fb.op('SafeCast', dst=v, src=vd)
    fb.op('JSLte', a=v, b=price, offset=cl)
    fb.op('Mov', dst=price, src=v)
    fb.op('JAlways', offset=cl)
    fb.label(cd)
    fb.op('JSLte', a=price, b=zero, offset=done)
    cost, rem, _late, stock, prod = emit_tax_reading(fb, b, cx, fac, done)
    fb.op('Mul', dst=proj, a=prod, b=rem)
    fb.op('Mul', dst=proj, a=proj, b=b.const('f64', TR_HARVEST))
    fb.op('Add', dst=proj, a=proj, b=stock)
    fb.op('Sub', dst=proj, a=proj, b=price)
    fb.op('Sub', dst=slack, a=proj, b=cost)
    fb.op('JSLt', a=slack, b=zero, offset=unsafe_lbl)
    fb.label(done)


def build_quest_claim(cx, helpers):
    """Legitimate smart quest claiming & reward selection: (aq: logic.ai.AIQuests, dt: f64) -> Void.
    Throttled every QC_PERIOD s per faction. Scans `fac.get_quests().currentQuests.array`, filters strictly by
    `Subquest.canComplete(sq, null)` and Spice tax safety, scores completable subquests by strategic value (holding
    when a far superior option is worth waiting for), completes the best ready subquest via `Subquest.complete(sq, null)`,
    and logs `qclaim` (f, q, sq, r). Fails safe inside a trap."""
    i32, f64 = cx.t('i32'), cx.t('f64')
    fb = FB(cx, [cx.t('logic.ai.AIQuests'), f64], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='e')
    fac = b.call('logic.ai.AIModule.get_aiOwner', 0)
    fb.op('JNull', reg=fac, offset='e')
    vanilla_gate(fb, b, fac, 'e')
    _throttle(fb, b, cx, 'qclaim', fac, QC_PERIOD, 'e')
    qts = b.call('ent.Faction.get_quests', fac)
    fb.op('JNull', reg=qts, offset='e')
    cq = b.field(qts, 'currentQuests')
    fb.op('JNull', reg=cq, offset='e')
    cqa = b.field(cq, 'array')
    fb.op('JNull', reg=cqa, offset='e')
    qarr = b.cast(cqa, 'hl.types.ArrayObj')
    fb.op('JNull', reg=qarr, offset='e')

    zi = b.const('i32', 0)
    one = b.const('i32', 1)
    zero = b.const('f64', 0)
    c_120 = b.const('f64', QC_LOAN_T)
    c_150 = b.const('f64', 150)
    c_180 = b.const('f64', QC_URGENT_T)
    c_200 = b.const('f64', 200)
    c_250 = b.const('f64', 250)
    c_400 = b.const('f64', 400)
    c_650 = b.const('f64', 650)
    c_1200 = b.const('f64', 1200)
    c_inft = b.const('f64', 999999)
    c_3 = b.const('f64', 3)
    c_5 = b.const('f64', 5)
    c_ucp = b.const('f64', QC_UC_PROG)
    scores = {v: b.const('i32', v) for v in (30, 40, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100, 110)}

    can_t = cx.code.types[cx.fn('logic.faction.Subquest.canComplete').type.value].definition
    null_bool = fb.reg(can_t.args[1].value)
    fb.op('Null', dst=null_bool)

    qi, si, sc, best_sc = (fb.reg(i32) for _ in range(4))
    tleft, sol, pc, mp, inf, au, intel, tmp1, tmp2 = (fb.reg(f64) for _ in range(9))
    best_sq = fb.reg(cx.t('logic.faction.Subquest'))

    # Iterate currentQuests backwards so Subquest.complete removing q never skips another quest
    fb.op('Mov', dst=qi, src=b.field(qarr, 'length'))
    b.loop_head('ql')
    fb.op('JSLte', a=qi, b=zi, offset='e')
    fb.op('Sub', dst=qi, a=qi, b=one)
    fb.op('JSGte', a=qi, b=b.field(qarr, 'length'), offset='ql')
    q = b.as_a(b.call('hl.types.ArrayObj.getDyn', qarr, qi), 'logic.faction.Quest', 'ql')
    fb.op('JTrue', cond=b.field(q, 'completed'), offset='ql')
    sqp = b.field(q, 'subquests')
    fb.op('JNull', reg=sqp, offset='ql')
    sqad = b.field(sqp, 'array')
    fb.op('JNull', reg=sqad, offset='ql')
    sarr = b.cast(sqad, 'hl.types.ArrayObj')
    fb.op('JNull', reg=sarr, offset='ql')

    # Quest time remaining in seconds (timeless quests like SecurityProtocols get c_inft)
    fb.op('Mov', dst=tleft, src=c_inft)
    fb.op('JFalse', cond=b.call('logic.faction.BaseQuest.hasDuration', q), offset='td')
    fb.op('Mov', dst=tleft, src=b.call('logic.faction.BaseQuest.getTimeLeft', q))
    fb.label('td')

    # Fresh resource stocks per quest (claiming an earlier quest in the loop may spend resources)
    fb.op('Mov', dst=sol, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)))
    fb.op('Mov', dst=pc, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_PLASCRETE)))
    fb.op('Mov', dst=mp, src=b.call('ent.Faction.getResource', fac, b.const('i32', DEN_RES_MP)))
    fb.op('Mov', dst=inf, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=au, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('Mov', dst=intel, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)))

    fb.op('Null', dst=best_sq)
    fb.op('Mov', dst=best_sc, src=zi)
    fb.op('Mov', dst=si, src=zi)
    b.loop_head('sl')
    fb.op('JSGte', a=si, b=b.field(sarr, 'length'), offset='sd')
    sq_raw = b.call('hl.types.ArrayObj.getDyn', sarr, si)
    fb.op('Incr', dst=si)
    sq = b.as_a(sq_raw, 'logic.faction.Subquest', 'sl')
    fb.op('JTrue', cond=b.field(sq, 'completed'), offset='sl')
    fb.op('JFalse', cond=b.call('logic.faction.Subquest.canComplete', sq, null_bool), offset='sl')
    _emit_spice_safe(fb, b, cx, fac, sq, zero, 'sl')
    sqk = b.field(sq, 'kind')
    fb.op('JNull', reg=sqk, offset='sl')

    # Default score for all other quests (GinazSwordmasters, BeneGesseritDelegation, FremenEnvoys, ...)
    fb.op('Mov', dst=sc, src=scores[80])

    def _next_if_ne(kind_name, nxt_lbl):
        fb.op('JNotEq', a=b.call('String.__compare', sqk, fb.dyn(fb.string(kind_name))), b=zi, offset=nxt_lbl)

    # SecurityProtocols (assassination defense: ALWAYS claim immediately)
    _next_if_ne('SP_UpdateProtocols', 'k_spg')
    fb.op('Mov', dst=sc, src=scores[110])
    fb.op('JSGte', a=sol, b=c_1200, offset='scored')
    fb.op('Mov', dst=sc, src=scores[70])
    fb.op('JAlways', offset='scored')

    fb.label('k_spg')
    _next_if_ne('SP_GatherOutside', 'k_rms')
    fb.op('Mov', dst=sc, src=scores[90])
    fb.op('JAlways', offset='scored')

    # RenowedMerchant
    fb.label('k_rms')
    _next_if_ne('RM_SetUpMerchant', 'k_rmf')
    fb.op('Mov', dst=sc, src=scores[100])
    fb.op('JAlways', offset='scored')

    fb.label('k_rmf')
    _next_if_ne('RM_FindValuables', 'k_mrr')
    fb.op('Mov', dst=sc, src=scores[30])
    fb.op('JSLt', a=sol, b=c_400, offset='scored')
    fb.op('JSLte', a=tleft, b=c_180, offset='scored')
    fb.op('Mov', dst=sc, src=zi)
    fb.op('JAlways', offset='scored')

    # MinorHouseRefugies
    fb.label('k_mrr')
    _next_if_ne('MR_RecruitEngineers', 'k_mrb')
    fb.op('Mov', dst=sc, src=scores[100])
    fb.op('JAlways', offset='scored')

    fb.label('k_mrb')
    _next_if_ne('MR_BuildHouses', 'k_tai')
    fb.op('Mov', dst=sc, src=scores[40])
    fb.op('JSLte', a=tleft, b=c_180, offset='scored')
    fb.op('JSLt', a=mp, b=c_150, offset='scored')
    fb.op('Mov', dst=sc, src=zi)
    fb.op('JAlways', offset='scored')

    # TheArchitect
    fb.label('k_tai')
    _next_if_ne('TA_Impress', 'k_tan')
    fb.op('Mov', dst=sc, src=scores[100])
    fb.op('JAlways', offset='scored')

    fb.label('k_tan')
    _next_if_ne('TA_Inspire', 'k_gpm')
    fb.op('Mov', dst=sc, src=scores[85])
    fb.op('JAlways', offset='scored')

    # GuildProposal_SpaceportBreach
    fb.label('k_gpm')
    _next_if_ne('GP_Materials', 'k_gpw')
    fb.op('Mov', dst=sc, src=scores[95])
    fb.op('JSGte', a=pc, b=c_650, offset='scored')
    fb.op('Mov', dst=sc, src=scores[65])
    fb.op('JAlways', offset='scored')

    fb.label('k_gpw')
    _next_if_ne('GP_Workers', 'k_ish')
    fb.op('Mov', dst=sc, src=scores[85])
    fb.op('JSGte', a=mp, b=c_250, offset='scored')
    fb.op('Mov', dst=sc, src=scores[55])
    fb.op('JAlways', offset='scored')

    # IxScientists
    fb.label('k_ish')
    _next_if_ne('IS_HelpResearch', 'k_iss')
    fb.op('Mov', dst=sc, src=scores[100])
    fb.op('JAlways', offset='scored')

    fb.label('k_iss')
    _next_if_ne('IS_SearchTheirPlans', 'k_clg')
    fb.op('Mov', dst=sc, src=scores[75])
    fb.op('JAlways', offset='scored')

    # CHOAMLoan (only when actually broke or expiring)
    fb.label('k_clg')
    _next_if_ne('CL_GiveUpPower', 'k_clr')
    fb.op('Mov', dst=sc, src=scores[90])
    fb.op('JSLt', a=sol, b=zero, offset='scored')
    fb.op('JSLte', a=tleft, b=c_120, offset='scored')
    fb.op('Mov', dst=sc, src=zi)
    fb.op('JAlways', offset='scored')

    fb.label('k_clr')
    _next_if_ne('CL_RequisitionGoods', 'k_uce')
    fb.op('Mov', dst=sc, src=scores[60])
    fb.op('JSLt', a=sol, b=zero, offset='scored')
    fb.op('JSLte', a=tleft, b=c_120, offset='scored')
    fb.op('Mov', dst=sc, src=zi)
    fb.op('JAlways', offset='scored')

    # UnderworldContacts
    fb.label('k_uce')
    _next_if_ne('UC_ExtractElement', 'k_ucw')
    fb.op('Mov', dst=sc, src=scores[95])
    fb.op('JAlways', offset='scored')

    fb.label('k_ucw')
    _next_if_ne('UC_WorkWithCell', 'k_cm')
    fb.op('Mov', dst=sc, src=zi)
    fb.op('JSLte', a=tleft, b=c_180, offset='uc_go')
    uc_p = b.field(sq, 'conditions')
    fb.op('JNull', reg=uc_p, offset='scored')
    uc_ad = b.field(uc_p, 'array')
    fb.op('JNull', reg=uc_ad, offset='scored')
    uc_arr = b.cast(uc_ad, 'hl.types.ArrayObj')
    fb.op('JNull', reg=uc_arr, offset='scored')
    fb.op('JSLte', a=b.field(uc_arr, 'length'), b=zi, offset='scored')
    uc_c = b.as_a(b.call('hl.types.ArrayObj.getDyn', uc_arr, zi), 'ConditionApplication', 'scored')
    fb.op('Mov', dst=tmp1, src=b.field(uc_c, 'trackerVal'))
    fb.op('Mov', dst=tmp2, src=c_5)
    uc_m = b.field(uc_c, 'trackerValMax')
    fb.op('JNull', reg=uc_m, offset='uc_cmp')
    fb.op('SafeCast', dst=tmp2, src=uc_m)
    fb.op('JSGt', a=tmp2, b=zero, offset='uc_cmp')
    fb.op('Mov', dst=tmp2, src=c_5)
    fb.label('uc_cmp')
    fb.op('SDiv', dst=tmp1, a=tmp1, b=tmp2)
    fb.op('JSLt', a=tmp1, b=c_ucp, offset='scored')
    fb.label('uc_go')
    fb.op('Mov', dst=sc, src=scores[70])
    fb.op('JAlways', offset='scored')

    # ContrabandSupply_* (Spice tax safety already verified above; pick scarcest resource)
    fb.label('k_cm')
    _next_if_ne('CSW_Manpower', 'k_cf')
    fb.op('Mov', dst=sc, src=scores[90])
    fb.op('JSLt', a=mp, b=c_200, offset='scored')
    fb.op('Mov', dst=sc, src=scores[70])
    fb.op('JAlways', offset='scored')

    fb.label('k_cf')
    _next_if_ne('CSW_Favor', 'k_ci')
    fb.op('Mov', dst=sc, src=scores[70])
    fb.op('JSLt', a=mp, b=c_200, offset='scored')
    fb.op('Mov', dst=sc, src=scores[90])
    fb.op('JAlways', offset='scored')

    fb.label('k_ci')
    _next_if_ne('CSW_Influence', 'k_cn')
    fb.op('Mul', dst=tmp1, a=inf, b=c_5)
    fb.op('Mul', dst=tmp2, a=intel, b=c_3)
    fb.op('Mov', dst=sc, src=scores[90])
    fb.op('JSLt', a=tmp1, b=tmp2, offset='scored')
    fb.op('Mov', dst=sc, src=scores[70])
    fb.op('JAlways', offset='scored')

    fb.label('k_cn')
    _next_if_ne('CSW_Intel', 'k_ca')
    fb.op('Mul', dst=tmp1, a=inf, b=c_5)
    fb.op('Mul', dst=tmp2, a=intel, b=c_3)
    fb.op('Mov', dst=sc, src=scores[70])
    fb.op('JSLt', a=tmp1, b=tmp2, offset='scored')
    fb.op('Mov', dst=sc, src=scores[90])
    fb.op('JAlways', offset='scored')

    fb.label('k_ca')
    _next_if_ne('CSW_Authority', 'k_cp')
    fb.op('Mov', dst=sc, src=scores[90])
    fb.op('JSLt', a=au, b=c_250, offset='scored')
    fb.op('Mov', dst=sc, src=scores[70])
    fb.op('JAlways', offset='scored')

    fb.label('k_cp')
    _next_if_ne('CSW_PayBribe', 'scored')
    fb.op('Mov', dst=sc, src=scores[70])
    fb.op('JSLt', a=au, b=c_250, offset='scored')
    fb.op('Mov', dst=sc, src=scores[90])

    fb.label('scored')
    fb.op('JSLte', a=sc, b=best_sc, offset='sl')
    fb.op('Mov', dst=best_sc, src=sc)
    fb.op('Mov', dst=best_sq, src=sq)
    fb.op('JAlways', offset='sl')

    fb.label('sd')
    fb.op('JNull', reg=best_sq, offset='ql')
    qk = b.field(q, 'kind')
    bsqk = b.field(best_sq, 'kind')
    er = b.call('logic.faction.Subquest.complete', best_sq, null_bool)
    _log_ev(fb, b, cx, helpers, 'qclaim', [('f', fb.get(fac, 'kind')), ('q', qk), ('sq', bsqk), ('r', er)])
    fb.op('JAlways', offset='ql')

    fb.label('e')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def install_quest_claim(cx, helpers, new_ids):
    """Wrap AIQuests.regularUpdate's call to checkQuests so build_quest_claim runs first."""
    qclaim = build_quest_claim(cx, helpers)
    new_ids.add(qclaim)
    site = _one_site(cx, 'logic.ai.AIQuests.regularUpdate', 'logic.ai.AIQuests.checkQuests')
    fn = cx.fn('logic.ai.AIQuests.checkQuests')
    ft = cx.code.types[fn.type.value].definition
    fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=fn.type.value)
    void = fb.reg(ft.ret.value)
    fb.op('Call2', dst=void, fun=qclaim, arg0=0, arg1=1)
    fb.op('Call2', dst=void, fun=fn.findex.value, arg0=0, arg1=1)
    fb.op('Ret', ret=void)
    w = fb.build()
    site.df['fun'].value = w
    new_ids.add(w)
    return {'quest-claim': 1}
