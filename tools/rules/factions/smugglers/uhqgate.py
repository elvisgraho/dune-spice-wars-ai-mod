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
  its Authority, and the wrapper runs only after it passed. Vanilla's refusal (< 0) is overruled (returns 0) only when the Solari
  carry (`solcarry.solari_carry`: net a day + stock / NEED_DAYS) still covers the install: carry - price / NEED_DAYS >= 0, price =
  UHQ_SOL x (our HQs + 1); the HQ has no upkeep or Solari production of its own (data `structure` UWHeadquarters; its extensions
  are priced by `uhq-ext`). Otherwise vanilla's answer stands: a Solari stock below 0 destroys village buildings (SolariDeficit,
  Built (123)). The ability's own cost step still needs the Solari in stock, so the overrule also needs the stock to cover the price
  (face: UHQ_SOL x (HQs + 1); a development's discount, -15% for Smugglers' Criminal Barons, only makes the real price lower, so the
  install waits at most that part of the price in income): 125938 had 26 `uhqtry` MissingResources, every one with `rv` 0 and the
  stock below the price (`uhqgoal` sol 234-390; the installs that landed paid ~340 at n 7 and ~460 at n 10 = 0.85 x face, stock
  339 and 390 refused), while the carry (net + stock / NEED_DAYS, positive at 53-88) said yes every 11 s. Log `uhqgoal` (throttled): van (vanilla's answer), sol,
  net, carry, after (carry - price / NEED_DAYS), au, rv (`getReservedResources("Authority", 2)`: what Annex orders and the rest hold above the
  install's priority, which `hasResource(Authority, qty + rv)` then needs on top of the price).
- **Try** (`uhq-try`, wrapper of the useAbilityOn call): the result of the install, which vanilla drops. Log `uhqtry`: rs = the EReason
  construct name (`Success` = installed; `MissingResources` with sol / au below the price, or with both at the price = a reserve
  holds it), a throttled row per faction. Vanilla picks again on its next call (a random pick among its top
  `AI_HeadquarterStructureScore_BestStructuresCount` candidates), so a refused host is followed by the next.
Fails safe: vanilla's answer on error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site
from rules.army import _one_site
from rules.need import NEED_DAYS
from rules.budget import SOL_DISCRETIONARY, emit_solari_free
from rules.solcarry import solari_carry
from rules.factions.smugglers.uhq import _count_hqs

RULE_LOG_GROUP = 'uhqgate'

CHECK = 'logic.ai.AIController.checkUWHeadquarters'
CG = 'logic.ai.ResourceManager.compareGoals'
USE = 'logic.faction.AbilityManager.useAbilityOn'
UHQ_SOL = 50   # Solari per HQ step (data InstallUWHeadquarter: 50 + RCostPerExistingHQ 50 per HQ of ours; the HQ has no upkeep or Solari production of its own)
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
    # the Solari carry (rules/solcarry.py: net a day + stock / NEED_DAYS) must still cover the price spread over NEED_DAYS
    n = fb.reg(cx.t('i32'))
    _count_hqs(fb, b, cx, fac, n, 'end')
    price = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=price, src=n)
    fb.op('Add', dst=price, a=price, b=b.const('f64', 1))
    fb.op('Mul', dst=price, a=price, b=b.const('f64', UHQ_SOL))
    net, sol, carry = solari_carry(fb, b, cx, fac)
    after = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=after, a=price, b=b.const('f64', NEED_DAYS))
    fb.op('Sub', dst=after, a=carry, b=after)
    au = b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))
    rv = b.call('logic.ai.ResourceManager.getReservedResources', 0, fb.string('Authority'), b.const('i32', UHQ_PRIO))
    _throttle(fb, b, cx, 'uhqgoal', fac, UHQ_GATE_LOG_T, 'dec')
    _log_ev(fb, b, cx, helpers, 'uhqgoal', [('f', fb.get(fac, 'kind')), ('van', van), ('sol', sol), ('net', net), ('carry', carry),
                                            ('after', after), ('au', au), ('rv', rv)])
    fb.label('dec')
    fb.op('JSLt', a=after, b=b.const('f64', 0), offset='end')  # the carry cannot pay it: vanilla's refusal stands
    fsol = emit_solari_free(fb, b, cx, fac, SOL_DISCRETIONARY)
    fb.op('JSLt', a=fsol, b=price, offset='end')  # free Solari above reserves cannot cover the install price
    fb.op('Mov', dst=r, src=b.const('i32', 0))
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
