"""Vernius Patent (`PatentDev`) & Tech Obfuscation (`BlackoutDev`) steering.

Replaces vanilla `logic.ai.AIController.checkDevelopments` (f@8258) for mod-controlled Vernius
only (vanilla Vernius via `vgate` and non-Vernius factions pass straight through to vanilla):
- Vanilla shuffles all researched developments randomly and picks the first legal target for both
  `PatentDev` and `BlackoutDev`, frequently obfuscating `WaterSellersContacts` ("Valuable Trinkets")
  or Vernius's own core techs (since `implInlineBlackoutDev` disables the tech for Vernius too!).
- `PatentDev` (600 Solari, 5k Hegemony): requires Solari >= 950 with positive net Solari income
  (`getCachedResNetProd(SOLARI) > 0`), or Solari >= 1,300 unconditionally, so economy/army are
  never starved while catching early patent windows; uses competitive mod cap `PATENT_MAX = 50`
  (not Medium-difficulty `AI_PatentDev_Amount`), and prioritizes high-demand universal techs
  (`WaterSellersContacts` is #1, followed by CHOAM Integration, FuelCell/Energy, Knowledge/Expansion,
  and Vernius-origin core slots), falling back deterministically to any other eligible researched tech.
- `BlackoutDev` (20 Standing, 10k Hegemony, 1 use): requires Standing >= 220, caps uses at
  `min(BLACKOUT_MAX_USES, Const.getMapValue(AI_BlackoutDev_Amount_ByMap, mapSize))` (ignoring
  Medium-difficulty `AI_BlackoutDev_Amount = 0` while still respecting 0-blackout Conquest maps).
  Enforces a HARD BAN on `WaterSellersContacts` and all Vernius core techs, preferring high-impact
  rival techs (`StructuredWarehouses`, `SandDiplomacy`, `PoliticalStrength`, `CounterMeasures`, etc.).
"""
from rules.common import (
    B, CN_RES_STANDING, FB, RES_SOLARI, _log_ev, _uid, const_index, game_rows,
)
from rules.factions.common import is_faction
from rules.vgate import gate_site, vanilla_gate

PATENT_MIN_SOLARI = 950.0
PATENT_UNCOND_SOLARI = 1300.0
PATENT_MAX = 50
BLACKOUT_MIN_STANDING = 220.0
BLACKOUT_MAX_USES = 1

# High-demand techs rivals pay 500 Solari to research (`WaterSellersContacts` is #1).
# Vernius replacements map to their universal origin slot inside `implInlinePatentDev`.
PATENT_PRIORITY = (
    'WaterSellersContacts',   # "Valuable Trinkets" — #1 Patent target (NEVER obfuscated!)
    'GridexPlane',            # "CHOAM Integration"
    'MilitaryThreat',         # "Energy Efficiency" (FuelCell / Fusion Plant)
    'EnergyMarkets',          # "Geothermal Condensers"
    'LayoftheLand',           # "Lay of the Land" (+Knowledge/village)
    'OutpostLogistics',       # "Outpost Logistics"
    'SequentialThinking',     # origin: LocalDialectStudies
    'EntropicEngineering',    # origin: ModularParts
    'WaterBatteries',         # origin: ArmyLogistics
    'HereticalComputing',     # origin: SpyingLogistic
    'GuildCollaboration',     # origin: CalltoArms
    'NeuralTropism',          # origin: Paracompass
    'TechnologicalExchange',  # origin: IntelligenceNetwork
    'HolisticThinking',       # origin: NegotiationTactics
    'SurvivalTraining',
    'CompositeMaterials',
    'DefenseSystems',
    'LocalHubs',
    'DiplomaticManoeuvers',
    'PoliticalStrength',
    'StructuredWarehouses',   # "CHOAM Support"
    'SupportStructures',      # "Siege Incentives"
    'SpectralImaging',
    'CounterMeasures',
    'SandDiplomacy',
)

# HARD BAN on `BlackoutDev` — NEVER obfuscate `WaterSellersContacts` or Vernius core techs.
BLACKOUT_BANNED_TECHS = (
    'WaterSellersContacts',   # HARD BAN: "Valuable Trinkets"
    # All 12 Vernius faction replacement techs:
    'SequentialThinking',
    'NeuralTropism',
    'EntropicEngineering',
    'SpiceEnlightenment',
    'WaterBatteries',
    'GuildCollaboration',
    'AutomatedManufacture',
    'AutomatedDefenses',
    'TechnologicalExchange',
    'HereticalComputing',
    'HolisticThinking',
    'PhysicalWiring',
    # Core universal economic / FuelCell techs Vernius relies on:
    'GridexPlane',            # CHOAM Integration
    'MilitaryThreat',         # Energy Efficiency
    'EnergyMarkets',          # Geothermal Condensers
)

# High-impact rival techs Vernius can safely obfuscate (strictly disjoint from BLACKOUT_BANNED_TECHS).
BLACKOUT_PRIORITY = (
    'StructuredWarehouses',   # "CHOAM Support"
    'SandDiplomacy',          # "Insider Trading"
    'PoliticalStrength',      # "Landsraad Support"
    'CounterMeasures',        # "Counter Measures"
    'WaterTrade',             # "Wonders of the Desert"
    'SpectralImaging',        # "Civilian Defense Force"
    'SupportStructures',      # "Siege Incentives"
    'GroundCommand',          # "Parallel Training"
    'AirCommand',             # "Parts Production"
    'AraakisRiches',          # "Riches of Arrakis"
    'EconomicLobbying',       # "Insulated Valley"
    'StealthGear',            # "Stealth Gear"
    'DiplomaticManoeuvers',   # "Diplomatic Maneuvers"
    'DefenseSystems',         # "Mechanization"
    'LocalHubs',              # "Local Hubs"
    'AdvancedEngineering',    # "Advanced Engineering"
)


def _validate_tech_lists():
    known = {r['id'] for r in game_rows('development', False)}
    assert 'WaterSellersContacts' in BLACKOUT_BANNED_TECHS
    overlap = set(BLACKOUT_PRIORITY) & set(BLACKOUT_BANNED_TECHS)
    if overlap:
        raise ValueError(f'vernius.patents: banned tech in BLACKOUT_PRIORITY: {sorted(overlap)}')
    for name, seq in (('PATENT_PRIORITY', PATENT_PRIORITY),
                      ('BLACKOUT_PRIORITY', BLACKOUT_PRIORITY),
                      ('BLACKOUT_BANNED_TECHS', BLACKOUT_BANNED_TECHS)):
        missing = [k for k in seq if k not in known]
        if missing:
            raise ValueError(f'vernius.patents: unknown dev IDs in {name}: {missing}')


_validate_tech_lists()


def _emit_can_use_ability(fb, b, cx, abilities, by_id, ab_name, dev_target, skip_lbl):
    """Look up `Data.ability.byId.get(ab_name)` and jump to `skip_lbl` unless `canUseAbility` is true.
    Returns the virtual ability data register (for `abilityCanBeUsedOn`)."""
    cua = cx.fn('logic.faction.AbilityManager.canUseAbility')
    cua_args = [a.value for a in cx.code.types[cua.type.value].definition.args]
    ab_dyn = b.call('haxe.ds.StringMap.get', by_id, fb.string(ab_name))
    fb.op('JNull', reg=ab_dyn, offset=skip_lbl)
    ab_virt = fb.reg(cua_args[1])
    fb.op('ToVirtual', dst=ab_virt, src=ab_dyn)
    nuls = []
    for ty in cua_args[3:]:
        nr = fb.reg(ty)
        fb.op('Null', dst=nr)
        nuls.append(nr)
    ok = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=ok, fun=cua.findex.value, args=[abilities, ab_virt, dev_target] + nuls)
    fb.op('JFalse', cond=ok, offset=skip_lbl)
    return ab_virt


def _emit_try_use_dev(fb, b, cx, abilities, ab_virt, ab_name, dev_target, dev_str, skip_lbl):
    """Build `{src: Developments(fac), development: dev_str}`, check `abilityCanBeUsedOn`,
    and if legal dispatch `useAbilityOn(ab_name, args, null, null)`. Jumps to `skip_lbl` if not legal."""
    acbu = cx.fn('logic.faction.AbilityManager.abilityCanBeUsedOn')
    acbu_args = [a.value for a in cx.code.types[acbu.type.value].definition.args]
    uao = cx.fn('logic.faction.AbilityManager.useAbilityOn')
    uao_args = [a.value for a in cx.code.types[uao.type.value].definition.args]
    obj = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=obj)
    fb.op('DynSet', obj=obj, field=cx.s('src'), src=dev_target)
    fb.op('DynSet', obj=obj, field=cx.s('development'), src=dev_str)
    params = fb.reg(acbu_args[2])
    fb.op('ToVirtual', dst=params, src=obj)
    null_q = fb.reg(acbu_args[3])
    fb.op('Null', dst=null_q)
    ok = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=ok, fun=acbu.findex.value, arg0=abilities, arg1=ab_virt, arg2=params, arg3=null_q)
    fb.op('JFalse', cond=ok, offset=skip_lbl)
    null_f = fb.reg(uao_args[3])
    null_q2 = fb.reg(uao_args[4])
    fb.op('Null', dst=null_f)
    fb.op('Null', dst=null_q2)
    ret = fb.reg(cx.code.types[uao.type.value].definition.ret.value)
    fb.op('CallN', dst=ret, fun=uao.findex.value,
          args=[abilities, fb.string(ab_name), params, null_f, null_q2])


def _find_check_dev_site(cx, orig_fid, new_ids):
    """Locate the live `AIController.checkDevelopments` call site.

    `build_research_ignite` (rules/research/obs.py) redirects the original call in
    `AIController.regularUpdate` earlier in `behave.install` and forwards to `orig_fid`
    inside its wrapper. Check `regularUpdate` first (standalone builds), then any
    already-built wrapper in `new_ids` so both hooks chain cleanly.
    """
    ru = cx.fn('logic.ai.AIController.regularUpdate')
    sites = [op for op in ru.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig_fid]
    if len(sites) == 1:
        return sites[0]
    for fid in new_ids:
        fn = cx.code.fn(fid)
        for op in fn.ops:
            if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == orig_fid:
                sites.append(op)
    if len(sites) != 1:
        raise ValueError(f'vernius-patents: expected 1 checkDevelopments call site, found {len(sites)}')
    return sites[0]


def build_vernius_patents(cx, helpers, new_ids):
    """Wrap `logic.ai.AIController.checkDevelopments` for mod-controlled Vernius."""
    orig = cx.fn('logic.ai.AIController.checkDevelopments')
    site = _find_check_dev_site(cx, orig.findex.value, new_ids)
    ot = cx.code.types[orig.type.value].definition
    fb = FB(cx, [a.value for a in ot.args], ot.ret.value, fun_type=orig.type.value)
    b = B(fb)
    void = fb.reg(ot.ret.value)
    run_van = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=run_van, value=False)

    guard = fb.try_()
    fb.op('JNull', reg=0, offset='van')
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='van')
    is_faction(fb, b, cx, fac, 'Vernius', 'van')
    vanilla_gate(fb, b, fac, 'van')

    devs = b.call('ent.Faction.get_developments', fac)
    fb.op('JNull', reg=devs, offset='end')
    abilities = b.call('ent.Faction.get_abilities', fac)
    fb.op('JNull', reg=abilities, offset='end')
    cache = b.field(0, 'developmentsCache')
    fb.op('JNull', reg=cache, offset='end')
    b.call('logic.faction.Developments.getAllResearchedKinds', devs, cache)
    clen = b.field(cache, 'length')
    fb.op('JSLte', a=clen, b=b.const('i32', 0), offset='end')

    dt = cx.t('DisplayTarget')
    dt_names = [c.name.resolve(cx.code) for c in cx.code.types[dt].definition.constructs]
    dev_target = fb.reg(dt)
    fb.op('MakeEnum', dst=dev_target, construct=dt_names.index('Developments'), args=[fac])

    data_g = fb.reg(cx.t('$Data'))
    fb.op('GetGlobal', dst=data_g, **{'global': cx.global_of('$Data')})
    by_id = b.field(b.field(data_g, 'ability'), 'byId')
    fb.op('JNull', reg=by_id, offset='end')

    # ---- 1. Smart PatentDev (600 Solari, 5k Hegemony; competitive cap PATENT_MAX) ----
    pat_arr = b.cast(fb.get(devs, 'patented', 'array'), 'hl.types.ArrayObj')
    pat_cnt_ok = _uid('vpco')
    fb.op('JNull', reg=pat_arr, offset=pat_cnt_ok)
    fb.op('JSGte', a=b.field(pat_arr, 'length'), b=b.const('i32', PATENT_MAX), offset='blackout')
    fb.label(pat_cnt_ok)
    sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    fb.op('JSLt', a=sol, b=b.const('f64', PATENT_MIN_SOLARI), offset='blackout')
    pat_sol_ok = _uid('vpso')
    fb.op('JSGte', a=sol, b=b.const('f64', PATENT_UNCOND_SOLARI), offset=pat_sol_ok)
    sol_net = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    fb.op('JSLte', a=sol_net, b=b.const('f64', 0.0), offset='blackout')
    fb.label(pat_sol_ok)
    pat_ab = _emit_can_use_ability(fb, b, cx, abilities, by_id, 'PatentDev', dev_target, 'blackout')

    # Priority list first (WaterSellersContacts is #1)
    for tech in PATENT_PRIORITY:
        nxt = _uid('vpp')
        ds = fb.string(tech)
        fb.op('JFalse', cond=b.call('logic.faction.Developments.canPatentDev', devs, ds), offset=nxt)
        _emit_try_use_dev(fb, b, cx, abilities, pat_ab, 'PatentDev', dev_target, ds, nxt)
        _log_ev(fb, b, cx, helpers, 'vpat', [('f', fb.get(fac, 'kind')), ('dev', ds), ('sol', sol)])
        fb.op('JAlways', offset='blackout')
        fb.label(nxt)

    # Deterministic fallback: any remaining eligible researched tech
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    p_head = _uid('vpfb')
    b.loop_head(p_head)
    fb.op('JSGte', a=k, b=clen, offset='blackout')
    el = b.call('hl.types.ArrayObj.getDyn', cache, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=el, offset=p_head)
    ds2 = b.cast(el, 'String')
    fb.op('JNull', reg=ds2, offset=p_head)
    fb.op('JFalse', cond=b.call('logic.faction.Developments.canPatentDev', devs, ds2), offset=p_head)
    _emit_try_use_dev(fb, b, cx, abilities, pat_ab, 'PatentDev', dev_target, ds2, p_head)
    _log_ev(fb, b, cx, helpers, 'vpat', [('f', fb.get(fac, 'kind')), ('dev', ds2), ('sol', sol)])

    # ---- 2. Smart BlackoutDev (20 Standing, 10k Hegemony, 1 use; respects map blackout cap) ----
    fb.label('blackout')
    max_bo = b.var_i32(BLACKOUT_MAX_USES)
    bo_map_done = _uid('vbmd')
    game = b.call('logic.ai.AILogic.get_game', 0)
    fb.op('JNull', reg=game, offset=bo_map_done)
    world = b.field(game, 'world')
    fb.op('JNull', reg=world, offset=bo_map_done)
    wdata = b.field(world, 'data')
    fb.op('JNull', reg=wdata, offset=bo_map_done)
    msize = b.field(wdata, 'mapSize')
    fb.op('JNull', reg=msize, offset=bo_map_done)
    map_bo_f = b.call('$Const.getMapValue', b.const('i32', const_index('AI_BlackoutDev_Amount_ByMap')), msize)
    map_bo = fb.reg(cx.t('i32'))
    fb.op('ToInt', dst=map_bo, src=map_bo_f)
    fb.op('JSGte', a=map_bo, b=max_bo, offset=bo_map_done)
    fb.op('Mov', dst=max_bo, src=map_bo)
    fb.label(bo_map_done)
    fb.op('JSLte', a=max_bo, b=b.const('i32', 0), offset='end')
    bo_arr = b.cast(fb.get(devs, 'blackedOut', 'array'), 'hl.types.ArrayObj')
    bo_cnt_ok = _uid('vbco')
    fb.op('JNull', reg=bo_arr, offset=bo_cnt_ok)
    fb.op('JSGte', a=b.field(bo_arr, 'length'), b=max_bo, offset='end')
    fb.label(bo_cnt_ok)
    standing = b.call('ent.Faction.getResource', fac, b.const('i32', CN_RES_STANDING))
    fb.op('JSLt', a=standing, b=b.const('f64', BLACKOUT_MIN_STANDING), offset='end')
    bo_ab = _emit_can_use_ability(fb, b, cx, abilities, by_id, 'BlackoutDev', dev_target, 'end')

    # Priority rival techs (strictly disjoint from BLACKOUT_BANNED_TECHS)
    for tech in BLACKOUT_PRIORITY:
        nxt = _uid('vbp')
        ds = fb.string(tech)
        fb.op('JFalse', cond=b.call('logic.faction.Developments.canBlackoutDev', devs, ds), offset=nxt)
        _emit_try_use_dev(fb, b, cx, abilities, bo_ab, 'BlackoutDev', dev_target, ds, nxt)
        _log_ev(fb, b, cx, helpers, 'vbo', [('f', fb.get(fac, 'kind')), ('dev', ds), ('st', standing)])
        fb.op('JAlways', offset='end')
        fb.label(nxt)

    # Deterministic fallback: any non-banned eligible researched tech (HARD BAN enforced explicitly)
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b_head = _uid('vbfb')
    b.loop_head(b_head)
    fb.op('JSGte', a=k, b=clen, offset='end')
    el2 = b.call('hl.types.ArrayObj.getDyn', cache, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=el2, offset=b_head)
    ds3 = b.cast(el2, 'String')
    fb.op('JNull', reg=ds3, offset=b_head)
    for banned in BLACKOUT_BANNED_TECHS:
        fb.op('JEq', a=b.call('String.__compare', ds3, fb.dyn(fb.string(banned))),
              b=b.const('i32', 0), offset=b_head)
    fb.op('JFalse', cond=b.call('logic.faction.Developments.canBlackoutDev', devs, ds3), offset=b_head)
    _emit_try_use_dev(fb, b, cx, abilities, bo_ab, 'BlackoutDev', dev_target, ds3, b_head)
    _log_ev(fb, b, cx, helpers, 'vbo', [('f', fb.get(fac, 'kind')), ('dev', ds3), ('st', standing)])
    fb.op('JAlways', offset='end')

    fb.label('van')
    fb.op('Bool', dst=run_van, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('JFalse', cond=run_van, offset='ret')
    fb.op('Call1', dst=void, fun=orig.findex.value, arg0=0)
    fb.label('ret')
    fb.op('Ret', ret=void)

    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('owner',))
    new_ids.add(w)
    return {'vernius-patents': 1}
