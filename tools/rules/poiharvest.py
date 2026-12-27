"""Smart POI harvester: zero-unit `FieldAgents` (type 4) world-event harvesting and opportunistic `PayResources`
(type 0) Authority buys (`Ruins` Preserve, `WaterSellerCaravan` Hire).

**Engine path**: same `WorldEventComponent.canStartOrContinueAction` / `startOrContinueAction` entry point as
`rules/blackmarket.py` (`WorldEventComponent` f@9370, passing `investigator = null`). `canStartOrContinueAction`
enforces unlocked/discovered state, zone/neighbour ownership (`reqZoneOrNbr`), free `IField` agent / Fenring,
`WorldEvent_AgentsBusy`, cooldowns, and resource costs (`hasResources`).

**Rule** (`aimod_poiharvest(mil, dt)`, chain entry, every `POI_T` s):
- **A) `FieldAgents` (`ACT_AGENT = 4`)**: scans `st.worldEventManager.worldEvents.array`, scores every eligible
  `FieldAgents` POI by strategic value (`MinorHousesDonation` 100, dev wrecks 90, `SpaceCruiserScrap` /
  `BeneGesseritRelic` 85, `Hiereg` / Intel wrecks 75, camps 60, fallback 40), starts the top-scoring POI, and
  logs `poih` (`f`, `k`, `m='agent'`). Zero units, zero risk, 100% concurrent with army Discoveries.
- **B) `PayResources` (`ACT_PAY = 0`)**: when `Authority < PAY_AU_MAX` (350), buys `Ruins` (`Preserve`, Plascrete >=
  700; preferred) or `WaterSellerCaravan` (`Hire`, Solari >= 1800) if `canStartOrContinueAction` passes, and logs
  `poih` (`f`, `k`, `m='pay'`). Fails safe: nothing on error."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.pairs import _reasons

POI_T = 10            # s between passes per faction
ACT_PAY = 0           # WorldEventActionType: PayResources
ACT_AGENT = 4         # WorldEventActionType: FieldAgents
PAY_AU_MAX = 350.0    # buy Authority only below this floor (headroom below 500 cap)
RUINS_PLAS_MIN = 700.0
CARAVAN_SOL_MIN = 1800.0
CARAVAN_EST_COST = 1400.0      # late-game WaterSellerCaravan Hire Solari cost (~1396)
CARAVAN_NEG_SOL_FLOOR = 800.0  # min post-payment Solari floor when soln < 0 (requires sol >= 2200)
CARAVAN_CHOAM_SH = 0.35        # living rival CHOAM share ratio skipping expensive Solari POI pays
CARAVAN_CHOAM_D = 30.0         # days: living rival ROUTE_CHOAM horizon skipping expensive Solari POI pays
FA_DEFAULT_SCORE = 40
FA_SCORES = (
    ('MinorHousesDonation', 100),
    ('CrashedShuttle', 90),
    ('CrashedShip', 90),
    ('CrashedHarvester', 90),
    ('SpaceCruiserScrap', 85),
    ('BeneGesseritRelic', 85),
    ('Hiereg', 75),
    ('CrashedOrnithopter', 75),
    ('LostDonation', 75),
    ('MaraudersCamp', 60),
    ('AbandonnedFremenCamp', 60),
)


def build_poi_harvest(cx, helpers, new_ids=None):
    """aimod_poiharvest(mil, dt): see module doc. Matches `blackmarket.build_black_market` HL signature
    `(logic.ai.AIMilitary, f64) -> void`."""
    succ = _reasons(cx).index('Success')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = b.field(st, 'time')
    _tick(fb, b, cx, t, POI_T, 'end')
    wem = b.field(st, 'worldEventManager')
    fb.op('JNull', reg=wem, offset='end')
    arr = b.cast(fb.get(wem, 'worldEvents', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset='end')
    alen = b.field(arr, 'length')
    zi = b.const('i32', 0)
    fb.op('JSLte', a=alen, b=zi, offset='end')
    # Skip FieldAgents (type 4) when an agent investigation is already active (`canStartOrContinueAction` returns True
    # during an active 60 s harvest, which spammed ~6 identical `poih m=agent` rows per real harvest in Match #41)
    can_agent = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=can_agent, value=False)
    fb.op('JSGt', a=b.call('logic.state.WorldEventManager.getNbAgentInvestigations', wem, fac), b=zi,
          offset='ag_chk_done')
    fb.op('Bool', dst=can_agent, value=True)
    fb.label('ag_chk_done')
    # Pre-check PayResources affordability once per pass
    can_ruins = fb.reg(cx.t('bool'))
    can_caravan = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=can_ruins, value=False)
    fb.op('Bool', dst=can_caravan, value=False)
    au = b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))
    fb.op('JSGte', a=au, b=b.const('f64', PAY_AU_MAX), offset='pay_chk_done')
    plas = b.call('ent.Faction.getResource', fac, b.const('i32', RES_PLASCRETE))
    fb.op('JSLt', a=plas, b=b.const('f64', RUINS_PLAS_MIN), offset='chk_car')
    fb.op('Bool', dst=can_ruins, value=True)
    fb.label('chk_car')
    sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    fb.op('JSLt', a=sol, b=b.const('f64', CARAVAN_SOL_MIN), offset='pay_chk_done')
    # Skip expensive Solari POI payment when soln < 0 and paying would drop Solari below CARAVAN_NEG_SOL_FLOOR (800).
    soln = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    fb.op('JSGte', a=soln, b=b.const('f64', 0), offset='chk_car_ch')
    fb.op('JSLt', a=sol, b=b.const('f64', CARAVAN_NEG_SOL_FLOOR + CARAVAN_EST_COST), offset='pay_chk_done')
    # Skip expensive Solari POI payment when Economy victory is enabled and any living rival is in CHOAM emergency.
    fb.label('chk_car_ch')
    rr_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), fb.dyn(st))
    fb.op('JNull', reg=rr_v, offset='chk_car_mk')
    rr_i = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=rr_i, src=rr_v)
    fb.op('And', dst=rr_i, a=rr_i, b=b.const('i32', 2))
    fb.op('JEq', a=rr_i, b=zi, offset='car_ok')
    fb.label('chk_car_mk')
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset='car_ok')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset='car_ok')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='car_ok')
    rcm = _global_map(fb, b, cx, bks.ROUTE_CHOAM)
    rsh_min = _ratio(fb, b, CARAVAN_CHOAM_SH)
    rd_max = b.const('f64', CARAVAN_CHOAM_D)
    fi = fb.reg(cx.t('i32'))
    rd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=fi, src=zi)
    b.loop_head('car_rlp')
    fb.op('JSGte', a=fi, b=b.field(facs, 'length'), offset='car_ok')
    rf = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction')
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=rf, offset='car_rlp')
    fb.op('JEq', a=rf, b=fac, offset='car_rlp')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', rf), offset='car_rlp')
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', mkt, rf), offset='car_rct')
    fb.op('JSGte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, rf),
          b=rsh_min, offset='pay_chk_done')
    fb.label('car_rct')
    _map_val(fb, b, cx, rcm, rf, 'car_rlp', dst=rd)
    fb.op('JSLte', a=rd, b=rd_max, offset='pay_chk_done')
    fb.op('JAlways', offset='car_rlp')
    fb.label('car_ok')
    fb.op('Bool', dst=can_caravan, value=True)
    fb.label('pay_chk_done')
    # Hoist all kind strings outside the scan loop to avoid per-iteration allocations
    fa_kinds = [(fb.dyn(fb.string(k)), sc) for k, sc in FA_SCORES]
    k_ruins = fb.dyn(fb.string('Ruins'))
    k_caravan = fb.dyn(fb.string('WaterSellerCaravan'))
    inv = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=inv)
    act_agent = b.const('i32', ACT_AGENT)
    act_pay = b.const('i32', ACT_PAY)
    succ_r = b.const('i32', succ)
    best_fa = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=best_fa)
    best_sc = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=best_sc, src=zi)
    pay_pick = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=pay_pick)
    pay_sc = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pay_sc, src=zi)
    sc = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=sc, src=zi)
    rs = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rs, src=b.const('i32', -1))
    i = fb.reg(cx.t('i32'))
    fb.op('Int', dst=i, ptr=b.code.add_i32(0).value)
    head = _uid('phl')
    b.loop_head(head)
    fb.op('JSGte', a=i, b=alen, offset='scanned')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=head)
    comp = b.field(s, 'worldEvent')
    fb.op('JNull', reg=comp, offset=head)
    sk = b.field(s, 'kind')
    fb.op('JNull', reg=sk, offset=head)
    # A) FieldAgents (type 4) candidate check and strategic scoring (only when no agent investigation is already running)
    fb.op('JFalse', cond=can_agent, offset='try_pay')
    fb.op('JFalse', cond=b.call('ent.comp.WorldEventComponent.canStartOrContinueAction', comp, fac, act_agent, inv),
          offset='try_pay')
    fb.op('Mov', dst=sc, src=b.const('i32', FA_DEFAULT_SCORE))
    for idx_k, (kd, val) in enumerate(fa_kinds):
        nx = f'fak{idx_k}'
        fb.op('JNotEq', a=b.call('String.__compare', sk, kd), b=zi, offset=nx)
        fb.op('Mov', dst=sc, src=b.const('i32', val))
        fb.op('JAlways', offset='fa_scored')
        fb.label(nx)
    fb.label('fa_scored')
    fb.op('JSLte', a=sc, b=best_sc, offset='try_pay')
    fb.op('Mov', dst=best_sc, src=sc)
    fb.op('Mov', dst=best_fa, src=s)
    # B) Opportunistic PayResources (type 0) Authority buys (Ruins Preserve preferred over WaterSellerCaravan Hire)
    fb.label('try_pay')
    fb.op('JFalse', cond=can_ruins, offset='try_car')
    fb.op('JSGte', a=pay_sc, b=b.const('i32', 2), offset='try_car')
    fb.op('JNotEq', a=b.call('String.__compare', sk, k_ruins), b=zi, offset='try_car')
    fb.op('JFalse', cond=b.call('ent.comp.WorldEventComponent.canStartOrContinueAction', comp, fac, act_pay, inv),
          offset=head)
    fb.op('Mov', dst=pay_sc, src=b.const('i32', 2))
    fb.op('Mov', dst=pay_pick, src=s)
    fb.op('JAlways', offset=head)
    fb.label('try_car')
    fb.op('JFalse', cond=can_caravan, offset=head)
    fb.op('JSGte', a=pay_sc, b=b.const('i32', 1), offset=head)
    fb.op('JNotEq', a=b.call('String.__compare', sk, k_caravan), b=zi, offset=head)
    fb.op('JFalse', cond=b.call('ent.comp.WorldEventComponent.canStartOrContinueAction', comp, fac, act_pay, inv),
          offset=head)
    fb.op('Mov', dst=pay_sc, src=b.const('i32', 1))
    fb.op('Mov', dst=pay_pick, src=s)
    fb.op('JAlways', offset=head)
    fb.label('scanned')
    # Execute top-scoring FieldAgents POI
    fb.op('JNull', reg=best_fa, offset='do_pay')
    ret_a = b.call('ent.comp.WorldEventComponent.startOrContinueAction', b.field(best_fa, 'worldEvent'), fac,
                   act_agent, inv)
    fb.op('EnumIndex', dst=rs, value=ret_a)
    fb.op('JNotEq', a=rs, b=succ_r, offset='do_pay')
    _log_ev(fb, b, cx, helpers, 'poih', [('f', fb.get(fac, 'kind')), ('k', b.field(best_fa, 'kind')), ('m', 'agent')])
    # Execute opportunistic PayResources Authority buy
    fb.label('do_pay')
    fb.op('JNull', reg=pay_pick, offset='end')
    ret_p = b.call('ent.comp.WorldEventComponent.startOrContinueAction', b.field(pay_pick, 'worldEvent'), fac,
                   act_pay, inv)
    fb.op('EnumIndex', dst=rs, value=ret_p)
    fb.op('JNotEq', a=rs, b=succ_r, offset='end')
    _log_ev(fb, b, cx, helpers, 'poih', [('f', fb.get(fac, 'kind')), ('k', b.field(pay_pick, 'kind')), ('m', 'pay')])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    w = fb.build()
    if new_ids is not None:
        new_ids.add(w)
    return w
