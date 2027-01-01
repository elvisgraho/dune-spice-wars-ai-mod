"""Harkonnen Oppression (AI-POLICY "Harkonnen oppression").

Vanilla `AIController.checkOppression` (regularUpdate, every need cycle): Harkonnen's villages without TOppression and
with <= AI_Ability_Oppression_MaxEndedStacks 2 TOppression_Ended stacks; running oppressions < floor(armies /
(TroopsPerRebels 1 x the Rebels raid's unit count)); every cost line (20 Manpower) must pass
`ResourceManager.compareGoals(res, 0, false, 2, 0, -qty) >= 1`, i.e. Manpower left above the AI's goals after paying;
then `$HScoring.scoreOppression` -> pickMapWeight -> `useAbilityOn("Oppression", {src: Structure(v)})`.
The Manpower goals follow recruiting (our CP prodGoals keep the army at its cap and the mp-gate lifts the unit-pick
test), so the goal test reads Manpower as needed while Harkonnen holds 60-120 of it mid-match.
`scoreOppression` scores a village by its production P = sum over the 7 resources of getResourceProduction x trade value
(Solari-equivalent per day; x2 on the Office of Order village) minus AI_Ability_Oppression_MinimumScore 60, drops
scores <= 0, and pickMapWeight then draws one at random by weight. A cast pays only when its net is above 0 (below), and
the draw ignores that, so the rule picks the village itself.

- `oppgate`: keep enough Manpower for a replacement when infantry fits, even on vanilla approval.
  At a full army Cron can use the lower floor. Logs `oppgate` on a lift, throttled per faction.
  While the last scoring found no village worth a cast (map
  `oppnone`) the answer is 0 for OPP_RECHECK_T s: vanilla returns before scoring, so an unchanged set is not rescored.
- `opscore`: the scoreOppression call -> wrapper: vanilla's map, reduced to the one candidate with the highest net
  (skip auto-casting Offices of Order and protect Spice villages during a live muster, attack or regroup)
  when that net is above 0, else to nothing (pickMapWeight
  then picks no village and the wrapper records `oppnone`). Net = P x OPP_NET + Feyd's bonus - Manpower cost x
  Manpower's price now; the price is 4 x mv, mv = 1 - stock / cap (Faction.getMaxResStock), and Cron Vatia's refund of
  2 per empty slot (getEmptyOutpostSlots) comes off the 20. Logs `opick` (f, s = best candidate, p = its P, pay 1 / 0,
  bn = Cron bounty plus incremental Feyd income, mv% = mv (the row key is `mv`, x100),
  cr / fy = active Cron / Feyd passives) once per scoring.
- `oppress`: the useAbilityOn call -> logs its result (f, r), except NoVillageSelected (vanilla casts with an
  empty pick every cycle: 1811 of 2013 calls in match 2026-10-04 19:36).
Original answer / call on any error."""
from rules import bkstate as bks
from rules.common import (
    B, FB, RES_CP, RES_SOLARI, _global_map, _has_trait, _log_ev, _map_val,
    _ratio, _state, _throttle, _uid, game_rows,
)
from rules.factions.common import has_attr, has_councillor
from rules.factions.harkonnen.economy import MP_REBUILD, MP_REBUILD_CPF
from rules.vgate import gate_site
from rules.army import _one_site, MP_RES
from rules.armyclaims import _bk_target

RULE_LOG_GROUP = 'oppress'

OPP_MP = 40            # cost 20 + 20 for healing while no infantry fits
OPP_MP_CRON = 28.0     # Cron Vatia's empty-slot refund only relaxes the floor when no infantry fits
OPP_MP_HORIZON = 3.0   # game days (= Oppression duration) of positive net MP/day added to effective MP pool
OPP_MP_COMFORT = 200.0 # effective MP pool target (healthy army) replacing the 500-600 storage ceiling in mv
OPP_CRON_MV_CAP = 0.70  # cap on Manpower marginal value mv when Cron Vatia is active
OPP_CAMP_SOL_EMERG = 300.0  # Solari floor (with net < 0) allowing Oppression during active base-kill muster/assault
OPP_SOL_SLUMP = 50.0   # net Solari/day below which Oppression production value scales by OPP_SLUMP_MULT
OPP_SLUMP_MP = 60.0    # minimum Manpower stock for Solari-slump Oppression valuation boost
OPP_SLUMP_MULT = 1.5   # multiplier on P * OPP_NET during Solari slump (when MP >= 60 and free CP < 12)
OPP_LOG_T = 60         # s: `oppgate` log throttle per faction
OPP_RECHECK_T = 30  # s (one game day): scoring again after a pass that found no village worth a cast
CHECK = 'logic.ai.AIController.checkOppression'
SCORE = 'logic.ai.$HScoring.scoreOppression'

# What one cast is worth, in production-days of the village (one unit of its production per day), all from the data:
#   + the ability's days x (Outpost_Prod_MRatio of TOppression - 1)                  burst
#   - the TOppression_Ended days x (1 - Res_LocalProd_MRatio)                         aftermath of this stack
#   - the Ended days x Outpost_RebellionChancePerDay_Flat x OPP_REBEL_DAYS            expected rebellion (-100% production)
# against the Manpower cost: 20 at its trade value 4 (the unit of P), times the Manpower's marginal value v = 1 - stock /
# cap (a stock at its cap is wasted, so a cast then costs nothing; a drained stock is needed for recruits). A cast at
# v = 1 needs P >= 80 / 0.2 = 400 (none reaches it on a normal start: P 73-263 logged), at v = 0.25 P >= 100.
# Day = 30 s (docs/strategy/GENERAL.md: D `Pillaged` 2700 s = 90 days; data Army_Supply_DailyDrain 50 per 30 s day). Match 20261216-152618: 246 casts, 47 rebellions (all after a cast), rebels live 1.9 game days on average
# (Harkonnen soln: +37 per oppressed village, -10 per Ended stack, -52 per rebelling village).
OPP_DAY_S = 30          # game s per day (Trait durations are seconds, ability durations days)
OPP_REBEL_DAYS = 2.0    # game days a village's production is lost per rebellion (killed within 70 s)
OPP_CRON_REBEL_CRED = 25.0   # expected Solari bounty per cast from Cron's +50 Solari/rebel (0.25 rebellions x ~2 rebels)
OPP_CRON_BUILD_BONUS = 40.0  # Solari-eq bonus on villages actively constructing a building (+200% build speed under Cron)


def _row(sheet, rid):
    return next(r for r in game_rows(sheet) if r['id'] == rid)


def _val(trait, ref):
    return next(a['val'] for a in _row('trait', trait)['attributes'] if a['ref'] == ref)


def _tv(res):
    return _row('resource', res)['stats'][0]['tradeValue'][0]['val']


def _res_ix(res):
    return [r['id'] for r in game_rows('resource')].index(res)


def _atb_ix(atb):
    return [r['id'] for r in game_rows('attribute')].index(atb)


def opp_model():
    """(OPP_NET production-days a cast nets per unit of P, its Manpower cost, Manpower's trade value, Cron Vatia's
    Manpower per empty slot, Feyd-Rautha's value per unit of Influence production, per unit of Agent production; values
    in the trade value unit of P)."""
    ab, ended = _row('ability', 'Oppression'), _row('trait', 'TOppression_Ended')
    days = ended['props']['duration'] / OPP_DAY_S
    net = (ab['duration'] * (_val('TOppression', 'Outpost_Prod_MRatio') - 1)
           - days * (1 - _val('TOppression_Ended', 'Res_LocalProd_MRatio'))
           - days * _val('TOppression_Ended', 'Outpost_RebellionChancePerDay_Flat') * OPP_REBEL_DAYS)
    assert [c['res'] for c in ab['props']['cost']] == ['Manpower']  # the cost is priced as Manpower below
    cost = ab['props']['cost'][0]['qty']
    cron = _val('SlavemasterPassive', 'Outpost_OnTAbilityStart_TRes2Gain_PerEmptySlot_Flat')
    # Feyd (FeydPassive -> Harkonnen_Oppressing, while >= 1 village is under TOppression): the ability's days of
    # +20% Influence and +100% Agent production
    fe = {a['target']['resource']: a['val'] for a in _row('trait', 'Harkonnen_Oppressing')['attributes']
          if a['ref'] == 'TRes_Prod_ARatio'}
    return (net, cost, _tv('Manpower'), cron, ab['duration'] * fe['Influence'] * _tv('Influence'), ab['duration'] * fe['Agent'] * _tv('Agent'))


OPP_NET, OPP_MP_COST, OPP_MP_TV, OPP_CRON_SLOT, OPP_FEYD_INF, OPP_FEYD_AGENT = opp_model()
OPP_MIN_SCORE = _row('constant', 'AI_Ability_Oppression_MinimumScore')['value']
OFFICE_ATB = _atb_ix('Outpost_OnRebellion_MilitiaSpawn')
INF_RES, AGENT_RES = _res_ix('Influence'), _res_ix('Agent')
FEYD_DAYS = _row('ability', 'Oppression')['duration']
INF_TRADE_VALUE = _tv('Influence')


def _cast_floors():
    """Reserve one regular infantry purchase before spending on Oppression, largest fit first."""
    yield MP_REBUILD_CPF, MP_REBUILD
    for kind in ('H_Trooper', 'H_Demo'):
        costs = _row('unit', kind)['costs']
        cp = next(c['qty'] for c in costs['upkeep'] if c['res'] == 'CommandPoint')
        mp = next(c['qty'] for c in costs['recruit'] if c['res'] == 'Manpower')
        yield cp, OPP_MP_COST + mp


def _fac_prod(fb, b, cx, fac, res, out):
    """out (f64) = faction `fac`'s production of resource index `res`, 0 when not positive."""
    gp = cx.fn('ent.Faction.getResourceProduction')
    nul = []
    for t_ in [a.value for a in cx.code.types[gp.type.value].definition.args][2:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        nul.append(r_)
    fb.op('CallN', dst=out, fun=gp.findex.value, args=[fac, b.const('i32', res)] + nul)
    ok = _uid('fpr')
    fb.op('JSGt', a=out, b=b.const('f64', 0), offset=ok)  # NaN fails too
    fb.op('Mov', dst=out, src=b.const('f64', 0))
    fb.label(ok)


def _feyd_bonus(fb, b, cx, fac, bonus):
    """Value only incremental Influence that fits and recruitment with an open agent slot."""
    add, agents, done = _uid('fyadd'), _uid('fyag'), _uid('fyd')
    gain = fb.reg(cx.t('f64'))
    _fac_prod(fb, b, cx, fac, INF_RES, gain)
    fb.op('Mul', dst=gain, a=gain, b=_ratio(fb, b, OPP_FEYD_INF))
    # Both gain and the storage ceiling are in Solari equivalents. Normal
    # income fills the bank first over the same three days as the bonus.
    cap = b.call('ent.Faction.getMaxResStock', fac, fb.string('Influence'))
    fb.op('JNull', reg=cap, offset=add)
    room, ordinary = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=room, src=cap)
    inf = b.const('i32', INF_RES)
    fb.op('Sub', dst=room, a=room, b=b.call('ent.Faction.getResource', fac, inf))
    fb.op('Mul', dst=ordinary, a=b.call('ent.Faction.getCachedResNetProd', fac, inf), b=_ratio(fb, b, FEYD_DAYS))
    fb.op('Sub', dst=room, a=room, b=ordinary)
    fb.op('JSLte', a=room, b=b.const('f64', 0), offset=agents)
    fb.op('Mul', dst=room, a=room, b=_ratio(fb, b, INF_TRADE_VALUE))
    fb.op('JSGte', a=room, b=gain, offset=add)
    fb.op('Mov', dst=gain, src=room)
    fb.label(add)
    fb.op('Add', dst=bonus, a=bonus, b=gain)
    fb.label(agents)
    spm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=spm, offset=done)
    fb.op('JSGte', a=b.call('logic.faction.SpyManager.getCurrentAgentsNb', spm),
          b=b.call('logic.faction.SpyManager.getMaxAgentsNb', spm), offset=done)
    _fac_prod(fb, b, cx, fac, AGENT_RES, gain)
    fb.op('Mul', dst=gain, a=gain, b=_ratio(fb, b, OPP_FEYD_AGENT))
    fb.op('Add', dst=bonus, a=bonus, b=gain)
    fb.label(done)


def _can_oppress(fb, b, cx, abilities, village):
    """Mirror checkOppression's {src: Structure(v)} without paying or dispatching."""
    dt = cx.t('DisplayTarget')
    names = [c.name.resolve(cx.code) for c in cx.code.types[dt].definition.constructs]
    target = fb.reg(dt)
    fb.op('MakeEnum', dst=target, construct=names.index('Structure'), args=[village])
    obj = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=obj)
    fb.op('DynSet', obj=obj, field=cx.s('src'), src=target)
    can = cx.fn('logic.faction.AbilityManager.canUseAbilityOn')
    args = cx.code.types[can.type.value].definition.args
    params, ref, opts = (fb.reg(a.value) for a in args[2:])
    fb.op('ToVirtual', dst=params, src=obj)
    fb.op('Null', dst=ref)
    fb.op('Null', dst=opts)
    return b.call('logic.faction.AbilityManager.canUseAbilityOn', abilities, fb.string('Oppression'), params, ref, opts)


def build_oppress(cx, helpers, new_ids):
    from rules.pressready import _camp_live  # campaign imports Annex scoring during initialization

    # 1. Manpower gate, and no scoring pass again while the last one found no village worth a cast
    cg = cx.fn('logic.ai.ResourceManager.compareGoals')
    site = _one_site(cx, CHECK, 'logic.ai.ResourceManager.compareGoals')
    ct = cx.code.types[cg.type.value].definition
    fb = FB(cx, [x.value for x in ct.args], ct.ret.value, fun_type=cg.type.value)
    b = B(fb)
    r = fb.reg(ct.ret.value)
    fb.op('CallN', dst=r, fun=site.df['fun'].value, args=list(range(len(ct.args))))
    guard = fb.try_()
    fac = b.cast(b.field(b.field(0, 'controller'), 'owner'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='end')
    t = b.field(_state(fb, b, cx), 'time')
    last = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'oppnone'), fb.dyn(fac))
    go, hold = _uid('opg'), _uid('oph')
    fb.op('JNull', reg=last, offset=go)
    lf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=lf, src=last)
    fb.op('Sub', dst=lf, a=t, b=lf)
    fb.op('JSLt', a=lf, b=b.const('f64', OPP_RECHECK_T), offset=hold)
    fb.label(go)
    # Match #112: hold manual Oppression during active base-kill muster/assault (PLAN_LEVEL >= 2 && PHASE >= 1)
    # unless Solari is in emergency (sol < 300 && sol_net < 0), so backline rebellions don't pull the strike army.
    camp_ok = _uid('opcm')
    bks.plan_level_below(fb, b, cx, fac, 2, camp_ok)
    c_bkl = _bk_target(fb, b, cx, fac, camp_ok)
    c_be = bks.camp_base(fb, b, cx, fac, c_bkl, camp_ok)
    c_phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(c_be))
    fb.op('JNull', reg=c_phv, offset=camp_ok)
    c_phi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=c_phi, src=c_phv)
    fb.op('JSLt', a=c_phi, b=b.const('i32', 1), offset=camp_ok)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', OPP_CAMP_SOL_EMERG), offset=hold)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', 0), offset=hold)
    fb.label(camp_ok)
    one = b.const('i32', 1)
    mp = b.call('ent.Faction.getResource', fac, b.const('i32', MP_RES))
    cpf = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_CP))
    # #187 g2022: spending 20 of 40 MP with 6 free CP delayed even a 30 MP recruit.
    # Charge the full price here. Cron's refund depends on the village selected later.
    check = _uid('opm')
    mp_min = fb.reg(cx.t('f64'))
    for cp, floor in _cast_floors():
        fb.op('Mov', dst=mp_min, src=b.const('f64', floor))
        fb.op('JSGte', a=cpf, b=b.const('f64', cp), offset=check)
    fb.op('Mov', dst=mp_min, src=b.const('f64', OPP_MP))
    g_cron = fb.reg(cx.t('bool'))
    has_councillor(fb, b, cx, fac, 'cron', g_cron)
    fb.op('JFalse', cond=g_cron, offset=check)
    fb.op('Mov', dst=mp_min, src=b.const('f64', OPP_MP_CRON))
    fb.label(check)
    fb.op('JSLt', a=mp, b=mp_min, offset=hold)
    fb.op('JSGte', a=r, b=one, offset='end')
    van = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=van, src=r)
    fb.op('Mov', dst=r, src=one)
    _throttle(fb, b, cx, 'oppgate', fac, OPP_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'oppgate', [('f', fb.get(fac, 'kind')), ('van', van), ('mp', mp),
                                           ('cpf', cpf), ('floor', mp_min)])
    fb.op('JAlways', offset='end')
    fb.label(hold)
    fb.op('Mov', dst=r, src=b.const('i32', 0))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)

    # 2. scored villages: the one best candidate when its cast pays, else none (module docstring)
    sc_site = _one_site(cx, CHECK, SCORE)
    sc = cx.fn(SCORE)
    st = cx.code.types[sc.type.value].definition
    fb = FB(cx, [x.value for x in st.args], st.ret.value, fun_type=sc.type.value)
    b = B(fb)
    res = fb.reg(st.ret.value)
    fb.op('CallN', dst=res, fun=sc_site.df['fun'].value, args=list(range(len(st.args))))
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    # Feyd-Rautha pays Influence / Agent production while no village is oppressed yet; Cron Vatia pays Manpower back
    # per empty slot (per village, below)
    bonus = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bonus, src=b.const('f64', 0))
    has = fb.reg(cx.t('bool'))
    cron = fb.reg(cx.t('bool'))
    has_councillor(fb, b, cx, 1, 'cron', cron)
    has_councillor(fb, b, cx, 1, 'feyd', has)
    cri, fyi = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cri, src=b.const('i32', 0))
    fb.op('Mov', dst=fyi, src=b.const('i32', 0))
    for flag, out in ((cron, cri), (has, fyi)):
        sk = _uid('opi')
        fb.op('JFalse', cond=flag, offset=sk)
        fb.op('Mov', dst=out, src=b.const('i32', 1))
        fb.label(sk)
    nocr_b = _uid('opcb')
    fb.op('JFalse', cond=cron, offset=nocr_b)
    fb.op('Add', dst=bonus, a=bonus, b=b.const('f64', OPP_CRON_REBEL_CRED))
    fb.label(nocr_b)
    nofeyd = _uid('opf')
    fb.op('JFalse', cond=has, offset=nofeyd)
    fo = fb.reg(cx.t('ent.Object'))
    fb.op('Mov', dst=fo, src=1)
    _has_trait(fb, b, cx, fo, 'Harkonnen_Oppressing', nofeyd)  # one village already oppressed: nothing new
    _feyd_bonus(fb, b, cx, 1, bonus)
    fb.label(nofeyd)
    # Manpower's marginal value mv = 1 - stock / cap (1 when the cap is unknown): wasted at the cap, needed when drained.
    # Because Manpower's hard cap is 500-600 (rarely approached by an active AI), when the army is healthy (free CP < 12)
    # and net MP/day > 0 we also evaluate 1 - (stock + mpn * OPP_MP_HORIZON) / OPP_MP_COMFORT and take the minimum,
    # preventing permanent pay=0 lockouts when Feyd's passive is already active via Office of Order (Match #136).
    mp_st = b.call('ent.Faction.getResource', 1, b.const('i32', MP_RES))
    cpf_sc = b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_CP))
    mv = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=mv, src=b.const('f64', 1))
    rmx = b.call('ent.Faction.getMaxResStock', 1, fb.string('Manpower'))
    nocap = _uid('opx')
    fb.op('JNull', reg=rmx, offset=nocap)
    rmf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rmf, src=rmx)
    fb.op('JSLte', a=rmf, b=b.const('f64', 0), offset=nocap)
    fb.op('SDiv', dst=mv, a=mp_st, b=rmf)
    fb.op('Sub', dst=mv, a=b.const('f64', 1), b=mv)
    fb.op('JSGte', a=mv, b=b.const('f64', 0), offset=nocap)
    fb.op('Mov', dst=mv, src=b.const('f64', 0))
    fb.label(nocap)
    nosurp = _uid('opsur')
    fb.op('JSGte', a=cpf_sc, b=b.const('f64', MP_REBUILD_CPF), offset=nosurp)
    mpn = b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', MP_RES))
    fb.op('JSLte', a=mpn, b=b.const('f64', 0), offset=nosurp)
    smv = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=smv, a=mpn, b=b.const('f64', OPP_MP_HORIZON))
    fb.op('Add', dst=smv, a=mp_st, b=smv)
    fb.op('SDiv', dst=smv, a=smv, b=b.const('f64', OPP_MP_COMFORT))
    fb.op('Sub', dst=smv, a=b.const('f64', 1), b=smv)
    smv_ok = _uid('opsok')
    fb.op('JSGte', a=smv, b=b.const('f64', 0), offset=smv_ok)
    fb.op('Mov', dst=smv, src=b.const('f64', 0))
    fb.label(smv_ok)
    fb.op('JSGte', a=smv, b=mv, offset=nosurp)
    fb.op('Mov', dst=mv, src=smv)
    fb.label(nosurp)
    nocr_mv = _uid('opcmv')
    fb.op('JFalse', cond=cron, offset=nocr_mv)
    mv_cap = _ratio(fb, b, OPP_CRON_MV_CAP)
    fb.op('JSLte', a=mv, b=mv_cap, offset=nocr_mv)
    fb.op('Mov', dst=mv, src=mv_cap)
    fb.label(nocr_mv)
    mvt = fb.reg(cx.t('f64'))  # one Manpower's price now
    fb.op('Mul', dst=mvt, a=mv, b=b.const('f64', int(OPP_MP_TV)))
    # Solari-slump boost: when net Solari < 50, MP >= 60, and army is healthy (free CP < 12), scale P * OPP_NET by 1.5x
    eff_net = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=eff_net, src=_ratio(fb, b, OPP_NET))
    noslump = _uid('opsl')
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_SOLARI)), b=b.const('f64', OPP_SOL_SLUMP), offset=noslump)
    fb.op('JSLt', a=mp_st, b=b.const('f64', OPP_SLUMP_MP), offset=noslump)
    fb.op('JSGte', a=cpf_sc, b=b.const('f64', MP_REBUILD_CPF), offset=noslump)
    fb.op('Mul', dst=eff_net, a=eff_net, b=_ratio(fb, b, OPP_SLUMP_MULT))
    fb.label(noslump)
    # OPP_NET assumes rebels die in two days. Protect Spice when the campaign
    # holds the army that would clear them. Check once per scoring pass.
    away = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=away, value=False)
    home = _uid('ophome')
    leader = _bk_target(fb, b, cx, 1, home)
    _camp_live(fb, b, cx, 1, leader, home, fb.reg(cx.t('ent.Entity')))
    fb.op('Bool', dst=away, value=True)
    fb.label(home)
    # the candidate with the highest net (the map holds P - MinimumScore; Office of Order villages oppress for free)
    best_p = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best_p, src=b.const('f64', 0))
    best_n = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=best_n, a=b.const('f64', 0), b=b.const('f64', 1000000000))
    best = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=best)
    abilities = b.call('ent.Faction.get_abilities', 1)
    fb.op('JNull', reg=abilities, offset='end')
    blocked = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=blocked, value=False)
    n = b.field(0, 'length')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    head, done = _uid('oph'), _uid('opd')
    b.loop_head(head)
    fb.op('JSGte', a=k, b=n, offset=done)
    el = b.call('hl.types.ArrayObj.getDyn', 0, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=el, offset=head)
    v = b.cast(el, 'ent.Structure')
    p = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, res, v, head, dst=p)
    fb.op('Add', dst=p, a=p, b=b.const('f64', OPP_MIN_SCORE))
    has_attr(fb, b, cx, v, OFFICE_ATB, has)
    fb.op('JTrue', cond=has, offset=head)
    _has_trait(fb, b, cx, v, 'InCombat', head)  # useAbilityOn refuses a village in combat (IsInCombat: 12 of 80 casts)
    score = _uid('opscore')
    fb.op('JFalse', cond=away, offset=score)
    zone = b.call('ent.Entity.get_zone', v)
    fb.op('JNull', reg=zone, offset=score)
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', zone), offset=score)
    _throttle(fb, b, cx, 'opshield', v, OPP_LOG_T, head)
    _log_ev(fb, b, cx, helpers, 'opshield', [('f', fb.get(1, 'kind')), ('s', v)])
    fb.op('JAlways', offset=head)
    fb.label(score)
    mpq = fb.reg(cx.t('f64'))  # Manpower this cast costs: the price less Cron's refund for the village's empty slots
    fb.op('Mov', dst=mpq, src=b.const('f64', int(OPP_MP_COST)))
    nocr = _uid('opc')
    fb.op('JFalse', cond=cron, offset=nocr)
    es = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=es, src=b.call('ent.Structure.getEmptyOutpostSlots', v))
    fb.op('Mul', dst=es, a=es, b=b.const('f64', int(OPP_CRON_SLOT)))
    fb.op('Sub', dst=mpq, a=mpq, b=es)
    fb.label(nocr)
    nt = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=nt, a=mpq, b=mvt)
    fb.op('Sub', dst=nt, a=bonus, b=nt)
    pn = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=pn, a=p, b=eff_net)
    fb.op('Add', dst=nt, a=nt, b=pn)
    nocb = _uid('opbd')
    fb.op('JFalse', cond=cron, offset=nocb)
    cb = b.call('ent.Structure.getConstructingBuildings', v)
    fb.op('JNull', reg=cb, offset=nocb)
    fb.op('JSLte', a=b.field(cb, 'length'), b=b.const('i32', 0), offset=nocb)
    fb.op('Add', dst=nt, a=nt, b=b.const('f64', OPP_CRON_BUILD_BONUS))
    fb.label(nocb)
    fb.op('JSLte', a=nt, b=best_n, offset=head)
    # #133: Tabkhelon won seven times under Storm_Village. Check only a paying
    # improvement and let the next legal village compete in the same pass.
    legal = _uid('opok')
    fb.op('JSLte', a=nt, b=b.const('f64', 0), offset=legal)
    fb.op('JTrue', cond=_can_oppress(fb, b, cx, abilities, v), offset=legal)
    fb.op('Bool', dst=blocked, value=True)
    fb.op('JAlways', offset=head)
    fb.label(legal)
    fb.op('Mov', dst=best_n, src=nt)
    fb.op('Mov', dst=best_p, src=p)
    fb.op('Mov', dst=best, src=v)
    fb.op('JAlways', offset=head)
    fb.label(done)
    net = best_n
    pay = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pay, src=b.const('i32', 0))
    nopay = _uid('opn')
    fb.op('JNull', reg=best, offset=nopay)
    fb.op('JSLte', a=net, b=b.const('f64', 0), offset=nopay)
    fb.op('Mov', dst=pay, src=b.const('i32', 1))
    fb.label(nopay)
    # log, then drop every village but the paying best from the map
    nolog, nocand = _uid('opl'), _uid('opq')
    fb.op('JNull', reg=best, offset=nocand)
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=best)
    _log_ev(fb, b, cx, helpers, 'opick', [('f', fb.get(1, 'kind')), ('s', se), ('p', best_p), ('pay', pay), ('bn', bonus), ('mv%', mv), ('cr', cri), ('fy', fyi)])
    fb.op('JAlways', offset=nolog)
    # n counts candidates before the minimum score and our exclusions.
    fb.label(nocand)
    _throttle(fb, b, cx, 'oppcand', 1, OPP_LOG_T, nolog)
    nf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=nf, src=n)
    _log_ev(fb, b, cx, helpers, 'oppcand', [('f', fb.get(1, 'kind')), ('n', nf), ('mp', b.call('ent.Faction.getResource', 1, b.const('i32', MP_RES)))])
    fb.label(nolog)
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    head2 = _uid('opr')
    b.loop_head(head2)
    fb.op('JSGte', a=k, b=n, offset='rest')
    el2 = b.call('hl.types.ArrayObj.getDyn', 0, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=el2, offset=head2)
    v2 = b.cast(el2, 'ent.Structure')
    stay = _uid('ops')
    fb.op('JEq', a=pay, b=b.const('i32', 0), offset=stay)  # nothing pays: every village goes
    fb.op('JEq', a=v2, b=best, offset=head2)
    fb.label(stay)
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(v2))
    fb.op('JAlways', offset=head2)
    fb.label('rest')
    fb.op('JNotEq', a=pay, b=b.const('i32', 0), offset='end')
    # A storm may clear next tick. Do not cache a temporary refusal as a bad investment.
    fb.op('JTrue', cond=blocked, offset='end')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'oppnone'), fb.dyn(1),
           fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w2 = fb.build()
    gate_site(cx, sc_site, w2, new_ids, 1, ())  # rules/vgate.py
    new_ids.add(w2)

    # 3. cast result
    ua_site = _one_site(cx, CHECK, 'logic.faction.AbilityManager.useAbilityOn')
    ua = cx.fn('logic.faction.AbilityManager.useAbilityOn')
    ut = cx.code.types[ua.type.value].definition
    fb = FB(cx, [x.value for x in ut.args], ut.ret.value, fun_type=ua.type.value)
    b = B(fb)
    res = fb.reg(ut.ret.value)  # reg-rebind: the second builder function (its own fb); the first res is spent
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
