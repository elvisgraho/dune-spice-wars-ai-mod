"""Harkonnen Oppression (AI-POLICY "Harkonnen oppression").

Vanilla `AIController.checkOppression` (regularUpdate, every need cycle): Harkonnen's villages without TOppression and
with <= AI_Ability_Oppression_MaxEndedStacks 2 TOppression_Ended stacks; running oppressions < floor(armies /
(TroopsPerRebels 1 x the Rebels raid's unit count)); every cost line (20 Manpower) must pass
`ResourceManager.compareGoals(res, 0, false, 2, 0, -qty) >= 1`, i.e. Manpower left above the AI's goals after paying;
then `$HScoring.scoreOppression` -> pickMapWeight -> `useAbilityOn("Oppression", {src: Structure(v)})`.
The Manpower goals follow recruiting (our CP prodGoals keep the army at its cap and the mp-gate lifts the unit-pick
test), so the goal test reads Manpower as needed while Harkonnen holds 60-120 of it mid-match. The burst does not pay for the aftermath
and the rebellions of a village with little production (AI-POLICY "Harkonnen oppression"), so the pick is kept only
above OPP_MIN_P (the Office of Order, Martial Economy, oppresses its village for free).

- `oppgate`: the compareGoals call in checkOppression -> wrapper: vanilla's answer, or 1 when the stock
  (getResource Manpower) >= OPP_MP (cost 20 + a reinforcement's worth). Logs `oppgate` (f, van, mp) once per
  faction per OPP_LOG_T s when ours differs from vanilla's.
- `opick`: the pickMapWeight call -> the one decision "does this cast pay": vanilla's pick is kept only when the
  village's production P (the score the pick came from, + AI_Ability_Oppression_MinimumScore) is at least OPP_MIN_P
  and the village has no Office of Order (it oppresses its village for free, so a paid cast is wasted Manpower);
  otherwise the pick is dropped (no cast this cycle). Logs (f, s, p = P, pay 1 / 0).
- `oppress`: the useAbilityOn call -> logs its result (f, r), except NoVillageSelected (vanilla casts with an
  empty pick every cycle: 1811 of 2013 calls in match 2026-10-04 19:36).
Original answer / call on any error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site
from rules.vgate import vanilla_gate
from rules.army import _one_site, MP_RES

OPP_MP = 40       # Manpower stock at which Harkonnen oppresses (cost 20 + 20 kept for a reinforcement)
OPP_LOG_T = 60    # s: `oppgate` log throttle per faction
CHECK = 'logic.ai.AIController.checkOppression'

# What one cast is worth, in production-days of the village (one unit of its production per day), all from the data:
#   + the ability's days x (Outpost_Prod_MRatio of TOppression - 1)                  burst
#   - the TOppression_Ended days x (1 - Res_LocalProd_MRatio)                         aftermath of this stack
#   - the Ended days x Outpost_RebellionChancePerDay_Flat x OPP_REBEL_DAYS            expected rebellion (-100% production)
# against the Manpower cost at its trade value (the unit of the pick's score). Match 20261216-152618: 246 casts, 47
# rebellions (all after a cast), rebels live 1.9 game days on average (Harkonnen soln: +37 per oppressed village, -10
# per Ended stack, -52 per rebelling village).
OPP_DAY_S = 30          # game s per day (Trait durations are seconds, ability durations days)
OPP_REBEL_DAYS = 2.0    # game days a village's production is lost per rebellion (killed within 70 s)


def _row(sheet, rid):
    return next(r for r in game_rows(sheet) if r['id'] == rid)


def _val(trait, ref):
    return next(a['val'] for a in _row('trait', trait)['attributes'] if a['ref'] == ref)


def opp_floor():
    """(production P below which a cast loses, MinimumScore): net production-days of a cast, then the cost over it."""
    ab, ended = _row('ability', 'Oppression'), _row('trait', 'TOppression_Ended')
    days = ended['props']['duration'] / OPP_DAY_S
    net = (ab['duration'] * (_val('TOppression', 'Outpost_Prod_MRatio') - 1)
           - days * (1 - _val('TOppression_Ended', 'Res_LocalProd_MRatio'))
           - days * _val('TOppression_Ended', 'Outpost_RebellionChancePerDay_Flat') * OPP_REBEL_DAYS)
    cost = sum(c['qty'] * _row('resource', c['res'])['stats'][0]['tradeValue'][0]['val'] for c in ab['props']['cost'])
    return (cost / net if net > 0 else 1e9), _row('constant', 'AI_Ability_Oppression_MinimumScore')['value']


OPP_MIN_P, OPP_MIN_SCORE = opp_floor()
OFFICE_ATB = [r['id'] for r in game_rows('attribute')].index('Outpost_OnRebellion_MilitiaSpawn')


def build_oppress(cx, helpers, new_ids):
    # 1. Manpower gate
    cg = cx.fn('logic.ai.ResourceManager.compareGoals')
    site = _one_site(cx, CHECK, 'logic.ai.ResourceManager.compareGoals')
    ct = cx.code.types[cg.type.value].definition
    fb = FB(cx, [x.value for x in ct.args], ct.ret.value, fun_type=cg.type.value)
    b = B(fb)
    r = fb.reg(ct.ret.value)
    fb.op('CallN', dst=r, fun=site.df['fun'].value, args=list(range(len(ct.args))))
    guard = fb.try_()
    one = b.const('i32', 1)
    fb.op('JSGte', a=r, b=one, offset='end')
    fac = b.cast(b.field(b.field(0, 'controller'), 'owner'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='end')
    mp = b.call('ent.Faction.getResource', fac, b.const('i32', MP_RES))
    fb.op('JSLt', a=mp, b=b.const('f64', OPP_MP), offset='end')
    van = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=van, src=r)
    fb.op('Mov', dst=r, src=one)
    _throttle(fb, b, cx, 'oppgate', fac, OPP_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'oppgate', [('f', fb.get(fac, 'kind')), ('van', van), ('mp', mp)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)

    # 2. chosen village: kept only where the cast pays (module docstring)
    pk_site = _one_site(cx, CHECK, 'lib.$Extensions_pickMapWeight_ent_Structure.pickMapWeight')
    pk = cx.fn('lib.$Extensions_pickMapWeight_ent_Structure.pickMapWeight')
    pt = cx.code.types[pk.type.value].definition
    fb = FB(cx, [x.value for x in pt.args], pt.ret.value, fun_type=pk.type.value)
    b = B(fb)
    s = fb.reg(pt.ret.value)
    fb.op('CallN', dst=s, fun=pk_site.df['fun'].value, args=list(range(len(pt.args))))
    guard = fb.try_()
    fb.op('JNull', reg=s, offset='end')
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=s)
    ow = b.call('ent.Entity.get_owner', se)
    fb.op('JNull', reg=ow, offset='end')
    vanilla_gate(fb, b, ow, 'end')
    sc = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, 0, s, 'end', dst=sc)  # the score the pick came from (arg 0: village -> P - MinimumScore)
    p = fb.reg(cx.t('f64'))
    fb.op('Add', dst=p, a=sc, b=b.const('f64', OPP_MIN_SCORE))
    pay = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pay, src=b.const('i32', 0))
    fb.op('JSLt', a=p, b=_ratio(fb, b, OPP_MIN_P), offset='log')
    ha = cx.fn('ent.Object.hasAttribute')
    hat = [a.value for a in cx.code.types[ha.type.value].definition.args]
    ho, hr, hf = fb.reg(hat[0]), fb.reg(hat[2]), fb.reg(hat[3])
    fb.op('Mov', dst=ho, src=s)
    fb.op('Null', dst=hr)
    fb.op('Null', dst=hf)
    office = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=office, fun=ha.findex.value, arg0=ho, arg1=b.const('i32', OFFICE_ATB), arg2=hr, arg3=hf)
    fb.op('JTrue', cond=office, offset='log')
    fb.op('Mov', dst=pay, src=b.const('i32', 1))
    fb.label('log')
    _log_ev(fb, b, cx, helpers, 'opick', [('f', fb.get(ow, 'kind')), ('s', se), ('p', p), ('pay', pay)])
    fb.op('JNotEq', a=pay, b=b.const('i32', 0), offset='end')
    fb.op('Null', dst=s)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=s)
    w2 = fb.build()
    pk_site.df['fun'].value = w2
    new_ids.add(w2)

    # 3. cast result
    ua_site = _one_site(cx, CHECK, 'logic.faction.AbilityManager.useAbilityOn')
    ua = cx.fn('logic.faction.AbilityManager.useAbilityOn')
    ut = cx.code.types[ua.type.value].definition
    fb = FB(cx, [x.value for x in ut.args], ut.ret.value, fun_type=ua.type.value)
    b = B(fb)
    res = fb.reg(ut.ret.value)
    fb.op('CallN', dst=res, fun=ua_site.df['fun'].value, args=list(range(len(ut.args))))
    guard = fb.try_()
    rn = [c.name.resolve(cx.code) for c in cx.code.types[ut.ret.value].definition.constructs]
    rix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=rix, value=res)
    fb.op('JEq', a=rix, b=b.const('i32', rn.index('NoVillageSelected')), offset='end')  # nothing picked: every cycle
    ow = b.field(0, 'owner')
    fb.op('JNull', reg=ow, offset='end')
    _log_ev(fb, b, cx, helpers, 'oppress', [('f', fb.get(ow, 'kind')), ('r', fb.dyn(res))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w3 = fb.build()
    gate_site(cx, ua_site, w3, new_ids, 0, ('owner',))  # rules/vgate.py
    new_ids.add(w3)
    return {'oppress': 3}
