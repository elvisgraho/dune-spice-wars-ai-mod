"""Underworld HQ install: the vanilla Solari goal gate and the refusal reasons (AI-POLICY §5a "Underworld HQ install gate").

Why an approved install never landed (killplan 20261218-112940, c563968, Normal): `uhq.py` Weigh priced only the Authority. The
install `AIController.checkUWHeadquarters` then runs, per cost line, `hasResource(Authority, qty, prio 2)` and, for the other cost
(Solari: 50 per existing HQ + 50), `ResourceManager.compareGoals("Solari", 0, true, 2, 0, -qty) < 0 -> return`. compareGoals is
clamp(prod vs the Solari prodGoals) + clamp(stock after the cost vs the stockGoals), each -1 below its low goal, 0 between, +1 above
its high goal (data resource `Solari`: net production low 15-50 / day early, stock low 200-400, high 1400-1900). Smugglers' net
Solari (`snap` soln) fell from 29 to 4-10 a day by g765 and below 0 from g2295 (stock -262 .. -1016): production -1 plus stock 0 = -1,
so the vanilla install returned before it reached the host at 512 of the 515 approved passes with one HQ. The one install (g637)
came when soln (24) still met the low goal. The goals are per aiType, not difficulty.

- **Goal gate** (`uhq-goal`, wrapper of the compareGoals call in checkUWHeadquarters): the Weigh already decided the install is worth
  its price, and the wrapper only runs after it passed, so vanilla's second opinion on the Solari economy is dropped: a refusal (< 0)
  returns 0. The ability's own cost step still needs the Solari in stock (`hasResources`), so a faction in debt still cannot pay.
  Log `uhqgoal` (throttled): van (vanilla's answer), sol, au, rv (`getReservedResources("Authority", 2)`: what Annex orders and the
  rest hold above the install's priority, which `hasResource(Authority, qty + rv)` then needs on top of the price).
- **Try** (`uhq-try`, wrapper of the useAbilityOn call): the result of the install, which vanilla drops. Log `uhqtry`: rs = the EReason
  construct name (`Success` = installed; `MissingResources` with sol / au below the price, or with both at the price = a reserve
  holds it), a throttled row per faction. Vanilla picks again on its next call (a random pick among its top
  `AI_HeadquarterStructureScore_BestStructuresCount` candidates), so a refused host is followed by the next.
Fails safe: vanilla's answer on error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site
from rules.army import _one_site

CHECK = 'logic.ai.AIController.checkUWHeadquarters'
CG = 'logic.ai.ResourceManager.compareGoals'
USE = 'logic.faction.AbilityManager.useAbilityOn'
UHQ_PRIO = 2   # the ability row's `props.ai.prio` (data ability InstallUWHeadquarter)
UHQ_GATE_LOG_T = 10   # s: row throttle per faction


def build_uhq_goal(cx, helpers, new_ids):
    """Wrapper of checkUWHeadquarters' compareGoals call (see module doc)."""
    cg = cx.fn(CG)
    site = _one_site(cx, CHECK, CG)
    ct = cx.code.types[cg.type.value].definition
    fb = FB(cx, [x.value for x in ct.args], ct.ret.value, fun_type=cg.type.value)
    b = B(fb)
    r = fb.reg(ct.ret.value)
    fb.op('CallN', dst=r, fun=site.df['fun'].value, args=list(range(len(ct.args))))
    guard = fb.try_()
    fb.op('JSGte', a=r, b=b.const('i32', 0), offset='end')  # vanilla passes: nothing to say
    fac = b.cast(b.field(b.field(0, 'controller'), 'owner'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='end')
    van = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=van, src=r)
    fb.op('Mov', dst=r, src=b.const('i32', 0))  # the Weigh approved this install: the Solari goals do not overrule it
    sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    au = b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))
    rv = b.call('logic.ai.ResourceManager.getReservedResources', 0, fb.string('Authority'), b.const('i32', UHQ_PRIO))
    _throttle(fb, b, cx, 'uhqgoal', fac, UHQ_GATE_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'uhqgoal', [('f', fb.get(fac, 'kind')), ('van', van), ('sol', sol), ('au', au), ('rv', rv)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'uhq-goal': 1}


def build_uhq_try(cx, helpers, new_ids):
    """Wrapper of checkUWHeadquarters' useAbilityOn call: logs the EReason of the install (see module doc)."""
    ua = cx.fn(USE)
    site = _one_site(cx, CHECK, USE)
    ft = cx.code.types[ua.type.value].definition
    fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=ua.type.value)
    b = B(fb)
    r = fb.reg(ft.ret.value)
    fb.op('CallN', dst=r, fun=site.df['fun'].value, args=list(range(len(ft.args))))
    guard = fb.try_()
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=r)
    rs = fb.reg(cx.t('String'))
    fb.op('Mov', dst=rs, src=fb.string('?'))
    names = [c.name.resolve(cx.code) for c in cx.code.types[ft.ret.value].definition.constructs]
    for i, nm in enumerate(names):
        nxt = _uid('utr')
        fb.op('JNotEq', a=ix, b=b.const('i32', i), offset=nxt)
        fb.op('Mov', dst=rs, src=fb.string(nm))
        fb.op('JAlways', offset='named')
        fb.label(nxt)
    fb.label('named')
    # only Smugglers reach this call (vanilla returns at once without the Smugglers-only ability): the manager keys the throttle
    _throttle(fb, b, cx, 'uhqtry', 0, UHQ_GATE_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'uhqtry', [('f', 'Smugglers'), ('rs', rs)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    site.df['fun'].value = w  # logging only: a vanilla faction runs it too (rules/vgate.py gates the decisions, not this row)
    new_ids.add(w)
    return {'uhq-try': 1}
