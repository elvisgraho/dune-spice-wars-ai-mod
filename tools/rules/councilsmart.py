"""Smart Landsraad voting tier system and 0-Influence free-vote reallocator (split from rules/council.py, the 1,300-line
limit). Four public emitters, backed by standalone cached HL helper functions so `build_council_vote`'s stack frame stays
well below FRAME_BUDGET (128 KB):

- `emit_is_tier0(fb, b, cx, r, tr, fac, tier0_lbl, keep_lbl)`: runtime `possibleChoices`-aware classifier (handles
  `ImperialEdict` flipping target kinds). Keeps active objective `tr`, charters, `DiplomaticCongresses`, `TerritoryContest`,
  and faction-targeted non-low-ROI resolutions (except self-targeted `FACTION_MALUSES`); everything else is Tier 0.
- `emit_tier0_reclaim`: reclaims paid Influence on Tier-0 ballots (`keep = max(free, mine - ceil10(pi))`, row `cnact` act
  `t0cut`) and zeroes ALL votes (including free standing votes, even when `pi == 0`) on `GLOBAL_MALUSES` `RCSupport(true)`
  (`yes`) ballots and self-targeted faction penalties, freeing votes for `emit_free_vote_reallocate`,
  while sparing pledged resolutions and active `cv_cap` guard stances (`LossOfRights`, `CHOAMDilution` yes,
  `SaleIncentive` no, `WaterRegulation` no).
- `emit_faction_malus_defense`: defends against faction-targeted `ArchitecturalSurveys`, `VehicleRegulation`, and
  (`shares >= 30`) `SaleIncentive` when `RCFaction(fac)` leads the open ballot: zeroes any self-votes and deflects onto the
  leading rival candidate (preferring public leader `bkl`) within non-reserved budget (row `cnact` act `fmalus`).
- `emit_free_vote_reallocate`: reallocates unused standing `CouncilVote` income (`unused = floor10(floor(vprod) - placed)`)
  onto the highest-priority winnable choice (P0 strategic defense, P1 faction flip, P2 global or low-cost faction flip,
  P3 reinforce a preferred winner) with a hard 0-Influence rollback guarantee (`pi_after >
  pi_before` restores `(prev_ch, prev_mine)`; row `cnact` act `realloc`)."""
import weakref

from rules import bkstate as bks
from rules.ballotviews import _choice_text, _faction_list, _null_arg, _open_votes, _pick_choice, _same_choice
from rules.common import *  # noqa: F401,F403
from rules.councilpledge import emit_pledge_cap_clamp, emit_pledge_skip
from rules.wrappers import _nul

LM = 'logic.state.LandsraadManager.'
CR = 'logic.state.CouncilResolution.'
HRES = '$HResolutions.'

TIER0_LOW_FACTION = ('ImperialAudit', 'WarOfAssassins', 'TroopInventories', 'ImperialSupport')
SMART_SI_MIN_SHARES = 30.0
SMART_DIL_MIN_SH = 0.12     # CHOAM share ratio sparing CHOAMDilution NO from t0cut & qualifying leader defense
SMART_DIL_SELF_SH = 0.15    # CHOAM share ratio opposing CHOAMDilution YES when no rival >= SMART_DIL_RIVAL_SH
SMART_DIL_RIVAL_SH = 0.18   # rival CHOAM share ratio (matches councilinv.CN_DIL_RIVAL) allowing offensive dilution
SMART_DIL_HIGH_SH = 0.20    # CHOAM share ratio unconditionally defending CHOAMDilution/PortfolioScrutiny NO (matches councilinv)
ANTI_CHOAM_RES = ('CHOAMDilution', 'PortfolioScrutiny')
REALLOC_MAX_PASSES = 3
GLOBAL_MALUSES = (
    'EconomicInvestigation', 'PortfolioScrutiny', 'WaterRegulation', 'LandSales', 'LaborRights',
    'MilitaryInvestigations', 'Deescalation', 'StatecraftInvestigations', 'TrialoftheGreatHouses',
    'SaleIncentive', 'ControlledMarkets', 'ArchitecturalSurveys', 'VehicleRegulation',
)
# ImperialEdict can turn a global penalty into a faction ballot. Contextual effects
# (cancel assassinations, abandon villages, freeze trading) are not generic weapons.
FACTION_MALUSES = tuple(k for k in GLOBAL_MALUSES if k not in (
    'Deescalation', 'LandSales', 'PortfolioScrutiny',
)) + ('CHOAMDilution',)
GLOBAL_BONUSES = (
    'CHOAMContracts', 'IndustrialRegulations', 'CHOAMSubsidies', 'WaterSubsidies', 'LandsraadWitnesses',
    'ScientificCongress', 'SisterhoodInvolvement', 'SurveillanceCommittee', 'ImperialIntelligence',
    'LandsraadInvestigation', 'InfrastructureValidations', 'TaxNegociations', 'CHOAMNegotiations',
    'MilitaryService', 'SpacingGuildRessources', 'ImperialPropaganda', 'TroopInventories',
    'ImperialSupport', 'ImperialAudit', 'WarOfAssassins',
)

_T0_CACHE = {}


def _enum_idx(cx):
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    names = [c.name.resolve(cx.code) for c in mb.constructs]
    return mb, names.index('RCFaction'), names.index('RCSupport')


def _deesc_side(fb, b, cx, fac, idle):
    # Only use attempts our faction has detected. Survival takes precedence over our own mission.
    yes = fb.reg(cx.t('bool'))
    loop, outgoing, done = _uid('dal'), _uid('dao'), _uid('dad')
    arr = b.cast(fb.get(fac, 'stateData', 'assassinationDetected', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=outgoing)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(loop)
    fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=outgoing)
    att = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'ent.Faction')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=att, offset=loop)
    fb.op('JEq', a=att, b=fac, offset=loop)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', att), offset=loop)
    fb.op('Bool', dst=yes, value=True)
    fb.op('JAlways', offset=done)
    fb.label(outgoing)
    _emit_has_active_asn(fb, b, cx, fac, idle)
    fb.op('Bool', dst=yes, value=False)
    fb.label(done)
    return yes


def _emit_has_active_asn(fb, b, cx, fac, no_lbl):
    """Fall through when `fac` has an active running assassination (`SpyManager.isAssassinating`) OR an
    `Assassination` mission started / held unused (`mission_present`); else jump to `no_lbl`."""
    from rules.opsbrain.asnrace import mission_present
    yes = _uid('hasn')
    fb.op('JNull', reg=fac, offset=no_lbl)
    spm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=spm, offset=yes + 'm')
    fb.op('JTrue', cond=b.call('logic.faction.SpyManager.isAssassinating', spm), offset=yes)
    fb.label(yes + 'm')
    mm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=mm, offset=no_lbl)
    mission_present(fb, b, cx, mm, 'Assassination', yes)
    fb.op('JAlways', offset=no_lbl)
    fb.label(yes)


def _emit_choam_dil_def_gate(fb, b, cx, fac, st, no_lbl, strong_reg=None, spare_only=False):
    """Fall through when `CHOAMDilution` threatens `fac`'s CHOAM shares (so `CHOAMDilution NO` must be spared/defended
    and `YES` zeroed); else jump to `no_lbl`.
    - `spare_only=True`: `ROUTE_NAME == 'choam'` OR `shareRatio >= SMART_DIL_MIN_SH` (12%).
    - `spare_only=False`: `ROUTE_NAME == 'choam'` OR `shareRatio >= SMART_DIL_HIGH_SH` (20%) OR (`>= 12%` and CHOAM
      leader `osh >= max_rival_sh`) OR (`>= 15%` and no living rival `>= 18%`). Mutually exclusive with
      `councilinv._emit_dilute_ballot`. Sets `strong_reg = True` for CHOAM route, `>= 20%`, or `>= 15%` leader."""
    u = _uid('cdg')
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi = b.const('i32', 0)
    if strong_reg is not None:
        fb.op('Bool', dst=strong_reg, value=False)
    fb.op('JNull', reg=fac, offset=no_lbl)
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_NAME), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=u + 'cm')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(rv, 'String'), fb.dyn(fb.string('choam'))), b=zi, offset=u + 'cm')
    if strong_reg is not None:
        fb.op('Bool', dst=strong_reg, value=True)
    fb.op('JAlways', offset=u + 'yes')
    fb.label(u + 'cm')
    fb.op('JNull', reg=st, offset=no_lbl)
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=no_lbl)
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset=no_lbl)
    osh = fb.reg(f64)
    fb.op('Mov', dst=osh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, fac))
    fb.op('JSLt', a=osh, b=_ratio(fb, b, SMART_DIL_MIN_SH), offset=no_lbl)
    if not spare_only:
        fb.op('JSLt', a=osh, b=_ratio(fb, b, SMART_DIL_HIGH_SH), offset=u + 'riv')
        if strong_reg is not None:
            fb.op('Bool', dst=strong_reg, value=True)
        fb.op('JAlways', offset=u + 'yes')
        fb.label(u + 'riv')
        facs, nf = _faction_list(fb, b, st, no_lbl)
        max_rsh, rsh = fb.reg(f64), fb.reg(f64)
        fb.op('Mov', dst=max_rsh, src=b.const('f64', 0))
        di = fb.reg(i32)
        dy = fb.reg(cx.t('ent.Faction'))
        fb.op('Mov', dst=di, src=zi)
        b.loop_head(u + 'lp')
        fb.op('JSGte', a=di, b=nf, offset=u + 'dn')
        fb.op('Mov', dst=dy, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, di), 'ent.Faction'))
        fb.op('Incr', dst=di)
        fb.op('JNull', reg=dy, offset=u + 'lp')
        fb.op('JEq', a=dy, b=fac, offset=u + 'lp')
        fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', dy), offset=u + 'lp')
        fb.op('Mov', dst=rsh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, dy))
        fb.op('JSLte', a=rsh, b=max_rsh, offset=u + 'lp')
        fb.op('Mov', dst=max_rsh, src=rsh)
        fb.op('JAlways', offset=u + 'lp')
        fb.label(u + 'dn')
        fb.op('JSGte', a=osh, b=max_rsh, offset=u + 'ldr')
        fb.op('JSLt', a=osh, b=_ratio(fb, b, SMART_DIL_SELF_SH), offset=no_lbl)
        fb.op('JSGte', a=max_rsh, b=_ratio(fb, b, SMART_DIL_RIVAL_SH), offset=no_lbl)
        fb.op('JAlways', offset=u + 'yes')
        fb.label(u + 'ldr')
        if strong_reg is not None:
            fb.op('JSLt', a=osh, b=_ratio(fb, b, SMART_DIL_SELF_SH), offset=u + 'yes')
            fb.op('Bool', dst=strong_reg, value=True)
    fb.label(u + 'yes')


def _emit_choam_anti_gate(fb, b, cx, fac, st, no_lbl):
    """Fall through when a non-self rival threatens CHOAM victory (`max_rsh >= SMART_DIL_RIVAL_SH` or CHOAM-route
    `V_TGT` while `osh < SMART_DIL_SELF_SH`) and `fac` is neither on the CHOAM route, `>= SMART_DIL_HIGH_SH`, nor
    the CHOAM leader (`max_rsh > osh`); else jump to `no_lbl`. Mirrors `councilinv._emit_dilute_ballot` and is
    strictly mutually exclusive with `_emit_choam_dil_def_gate(..., spare_only=False)`."""
    u = _uid('cag')
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi = b.const('i32', 0)
    fb.op('JNull', reg=fac, offset=no_lbl)
    fb.op('JNull', reg=st, offset=no_lbl)
    bkrt = _global_map(fb, b, cx, bks.ROUTE_NAME)
    rv = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=u + 'cm')
    fb.op('JEq', a=b.call('String.__compare', b.cast(rv, 'String'), fb.dyn(fb.string('choam'))), b=zi, offset=no_lbl)
    fb.label(u + 'cm')
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=no_lbl)
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset=no_lbl)
    osh = fb.reg(f64)
    fb.op('Mov', dst=osh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, fac))
    fb.op('JSGte', a=osh, b=_ratio(fb, b, SMART_DIL_HIGH_SH), offset=no_lbl)
    facs, nf = _faction_list(fb, b, st, no_lbl)
    max_rsh, rsh = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=max_rsh, src=b.const('f64', 0))
    di = fb.reg(i32)
    dy = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=di, src=zi)
    b.loop_head(u + 'lp')
    fb.op('JSGte', a=di, b=nf, offset=u + 'dn')
    fb.op('Mov', dst=dy, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, di), 'ent.Faction'))
    fb.op('Incr', dst=di)
    fb.op('JNull', reg=dy, offset=u + 'lp')
    fb.op('JEq', a=dy, b=fac, offset=u + 'lp')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', dy), offset=u + 'lp')
    fb.op('Mov', dst=rsh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, dy))
    fb.op('JSLte', a=rsh, b=max_rsh, offset=u + 'lp')
    fb.op('Mov', dst=max_rsh, src=rsh)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'dn')
    fb.op('JSLte', a=max_rsh, b=osh, offset=no_lbl)
    fb.op('JSGte', a=max_rsh, b=_ratio(fb, b, SMART_DIL_RIVAL_SH), offset=u + 'yes')
    fb.op('JSGte', a=osh, b=_ratio(fb, b, SMART_DIL_SELF_SH), offset=no_lbl)
    rsv_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_RESP), fb.dyn(fac))
    tv_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=rsv_v, offset=no_lbl)
    fb.op('JNull', reg=tv_v, offset=no_lbl)
    rs_s = b.cast(rsv_v, 'String')
    for lit in ('deny', 'intervene', 'disrupt'):
        fb.op('JEq', a=b.call('String.__compare', rs_s, fb.dyn(fb.string(lit))), b=zi, offset=u + 'rh')
    fb.op('JAlways', offset=no_lbl)
    fb.label(u + 'rh')
    tg_f = b.cast(tv_v, 'ent.Faction')
    fb.op('JEq', a=tg_f, b=fac, offset=no_lbl)
    tgr = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(tg_f))
    fb.op('JNull', reg=tgr, offset=no_lbl)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(tgr, 'String'), fb.dyn(fb.string('choam'))), b=zi, offset=no_lbl)
    fb.op('JSLte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, tg_f), b=osh, offset=no_lbl)
    fb.label(u + 'yes')


def _get_is_tier0_fn(cx):
    """Cached standalone HL helper `(r, tr, fac) -> i32` (1 = Tier 0, 0 = keep)."""
    key = id(cx.code)
    entry = _T0_CACHE.get(key)
    if entry is not None and entry[0]() is cx.code:
        return entry[1]
    from rules.councilsteer import _first_choice
    i32 = cx.t('i32')
    crt = cx.t('logic.state.CouncilResolution')
    fb = FB(cx, [crt, crt, cx.t('ent.Faction')], i32)
    b = B(fb)
    zi, one = b.const('i32', 0), b.const('i32', 1)
    res = fb.reg(i32)
    fb.op('Mov', dst=res, src=zi)  # fail-safe: 0 = keep
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JEq', a=0, b=1, offset='end')
    kd = b.cast(fb.get(0, 'kind'), 'String')
    fb.op('JNull', reg=kd, offset='t0')
    fb.op('JTrue', cond=b.call(HRES + 'isCharter', kd), offset='end')
    for k_nm in ('DiplomaticCongresses', 'TerritoryContest'):
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='end')
    mb, fi, si = _enum_idx(cx)
    # Protect only the strategic side of Deescalation from reclamation.
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('Deescalation'))), b=zi, offset='chk_dil')
    support = _deesc_side(fb, b, cx, 2, 'chk_low')
    dmc = fb.reg(cx.t('EResolutionChoice'))
    _first_choice(fb, b, 0, 2, zi, dmc, 'end')
    dix = fb.reg(i32)
    fb.op('EnumIndex', dst=dix, value=dmc)
    fb.op('JNotEq', a=dix, b=b.const('i32', si), offset='end')
    dtb = fb.reg(mb.constructs[si].params[0].value)
    fb.op('EnumField', dst=dtb, value=dmc, construct=si, field=0)
    fb.op('JNotEq', a=dtb, b=support, offset='t0')
    fb.op('JAlways', offset='end')
    # Anti-CHOAM resolutions (`CHOAMDilution`, `PortfolioScrutiny`):
    # - Rival CHOAM threat (`_emit_choam_anti_gate`): YES is high-priority (keep), NO is Tier 0 (so t0cut zeroes NO).
    # - Own CHOAM stake (`_emit_choam_dil_def_gate`, spare_only): NO is high-priority (keep), YES is Tier 0 (so t0cut zeroes YES).
    fb.label('chk_dil')
    for k_nm in ANTI_CHOAM_RES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='ac_hit')
    fb.op('JAlways', offset='chk_low')
    fb.label('ac_hit')
    dmc2 = fb.reg(cx.t('EResolutionChoice'))
    _first_choice(fb, b, 0, 2, zi, dmc2, 'chk_low')
    dix2 = fb.reg(i32)
    fb.op('EnumIndex', dst=dix2, value=dmc2)
    fb.op('JNotEq', a=dix2, b=b.const('i32', si), offset='end')
    dtb2 = fb.reg(mb.constructs[si].params[0].value)
    fb.op('EnumField', dst=dtb2, value=dmc2, construct=si, field=0)
    st_ac = _state(fb, b, cx)
    _emit_choam_anti_gate(fb, b, cx, 2, st_ac, 'ac_def')
    fb.op('JTrue', cond=dtb2, offset='end')
    fb.op('JAlways', offset='t0')
    fb.label('ac_def')
    _emit_choam_dil_def_gate(fb, b, cx, 2, st_ac, 'chk_low', spare_only=True)
    fb.op('JTrue', cond=dtb2, offset='t0')
    fb.op('JAlways', offset='end')
    fb.label('chk_low')
    for k_nm in TIER0_LOW_FACTION:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='t0')
    ca = b.cast(fb.get(0, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset='t0')
    nc = b.field(ca, 'length')
    i, ix = fb.reg(i32), fb.reg(i32)
    e = fb.reg(cx.t('EResolutionChoice'))
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('lp')
    fb.op('JSGte', a=i, b=nc, offset='t0')
    fb.op('Mov', dst=e, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, i), 'EResolutionChoice'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset='lp')
    fb.op('EnumIndex', dst=ix, value=e)
    fb.op('JEq', a=ix, b=b.const('i32', fi), offset='hasf')
    fb.op('JAlways', offset='lp')
    fb.label('hasf')
    for k_nm in FACTION_MALUSES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='chk_m')
    fb.op('JAlways', offset='end')
    fb.label('chk_m')
    fb.op('JNull', reg=2, offset='end')
    mc = fb.reg(cx.t('EResolutionChoice'))
    _first_choice(fb, b, 0, 2, zi, mc, 'end')
    fb.op('EnumIndex', dst=ix, value=mc)
    fb.op('JNotEq', a=ix, b=b.const('i32', fi), offset='end')
    tf = fb.reg(mb.constructs[fi].params[0].value)
    fb.op('EnumField', dst=tf, value=mc, construct=fi, field=0)
    fb.op('JNotEq', a=tf, b=2, offset='end')
    fb.label('t0')
    fb.op('Mov', dst=res, src=one)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    fid = fb.build()
    _T0_CACHE[key] = (weakref.ref(cx.code), fid)
    return fid


def emit_is_tier0(fb, b, cx, r, tr, fac, tier0_lbl, keep_lbl):
    """Jump to `tier0_lbl` when resolution `r` is Tier 0 / low-ROI (or self-targeted faction malus), else `keep_lbl`."""
    fid = _get_is_tier0_fn(cx)
    tr_r = tr if tr is not None else _nul(fb, cx.t('logic.state.CouncilResolution'))
    res = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=res, fun=fid, arg0=r, arg1=tr_r, arg2=fac)
    fb.op('JNotEq', a=res, b=b.const('i32', 0), offset=tier0_lbl)
    fb.op('JAlways', offset=keep_lbl)


def _get_t0_reclaim_fn(cx, helpers):
    fid = helpers.get('cnsm_t0rec')
    if fid is not None:
        return fid
    from rules.councilsteer import _first_choice
    i32 = cx.t('i32')
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    fb = FB(cx, [cx.t('logic.ai.Politics'), cx.t('ent.Faction'), cx.t('logic.state.LandsraadManager'),
                 cx.t('hl.types.ArrayObj'), i32, cx.t('String'), crt], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zi, one = b.const('i32', 0), b.const('i32', 1)
    g = fb.try_()
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    mb, fi, si = _enum_idx(cx)
    r = fb.reg(crt)
    mine_c = fb.reg(ect)
    j, pi, mine, free, keep, cv, ix = (fb.reg(i32) for _ in range(7))
    tb = fb.reg(mb.constructs[si].params[0].value)
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('lp')
    fb.op('JSGte', a=j, b=4, offset='end')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 3, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset='lp')
    emit_pledge_skip(fb, b, cx, 1, 2, r, 'lp')
    emit_is_tier0(fb, b, cx, r, 6, 1, 'is_t0', 'lp')
    fb.label('is_t0')
    fb.op('Mov', dst=mine, src=b.call(CR + 'getPlayerVotes', r, 1))
    fb.op('JSLte', a=mine, b=zi, offset='lp')
    _first_choice(fb, b, r, 1, zi, mine_c, 'lp')
    kd = b.cast(fb.get(r, 'kind'), 'String')
    fb.op('JNull', reg=kd, offset='lp')
    fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('LossOfRights'))), b=zi, offset='lp')
    fb.op('EnumIndex', dst=ix, value=mine_c)
    # A self-targeted penalty costs us even when all its votes were free.
    fb.op('JNotEq', a=ix, b=b.const('i32', fi), offset='check_support')
    target = fb.reg(mb.constructs[fi].params[0].value)
    fb.op('EnumField', dst=target, value=mine_c, construct=fi, field=0)
    fb.op('JNotEq', a=target, b=1, offset='chk_paid')
    for k_nm in FACTION_MALUSES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='zero_mal')
    fb.op('JAlways', offset='chk_paid')
    fb.label('check_support')
    fb.op('JNotEq', a=ix, b=b.const('i32', si), offset='chk_paid')
    fb.op('EnumField', dst=tb, value=mine_c, construct=si, field=0)
    for k_nm in ANTI_CHOAM_RES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='chk_ac')
    fb.op('JFalse', cond=tb, offset='chk_no')
    # Global malus YES (`RCSupport(true)`): actively harmful — zero ALL votes (including free votes!)
    # so we never pass a global malus against ourselves and `emit_free_vote_reallocate` moves them elsewhere.
    for k_nm in GLOBAL_MALUSES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='zero_mal')
    fb.op('JAlways', offset='chk_paid')
    fb.label('chk_no')
    for k_nm in ('SaleIncentive', 'WaterRegulation'):
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='lp')
    fb.op('JAlways', offset='chk_paid')
    fb.label('chk_ac')
    # Anti-CHOAM (`CHOAMDilution`, `PortfolioScrutiny`):
    # 1. Rival CHOAM threat: spare YES (`lp`), ZERO self-harming NO (`zero_mal`, even when pi == 0).
    # 2. Own CHOAM stake: spare NO (`lp`, spare_only), ZERO self-harming YES (`zero_mal`, strict).
    # 3. Neutral market: zero idle `PortfolioScrutiny` YES; spare `CHOAMDilution` YES; trim paid NO.
    st_ac = _state(fb, b, cx)
    _emit_choam_anti_gate(fb, b, cx, 1, st_ac, 'ac_def')
    fb.op('JTrue', cond=tb, offset='lp')
    fb.op('JAlways', offset='zero_mal')
    fb.label('ac_def')
    fb.op('JFalse', cond=tb, offset='ac_dno')
    _emit_choam_dil_def_gate(fb, b, cx, 1, st_ac, 'ac_yneu')
    fb.op('JAlways', offset='zero_mal')
    fb.label('ac_yneu')
    fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('PortfolioScrutiny'))), b=zi, offset='zero_mal')
    fb.op('JAlways', offset='lp')
    fb.label('ac_dno')
    _emit_choam_dil_def_gate(fb, b, cx, 1, st_ac, 'chk_paid', spare_only=True)
    fb.op('JAlways', offset='lp')
    fb.label('chk_paid')
    fb.op('Mov', dst=pi, src=b.call(LM + 'getFactionPlacedInfluence', 2, 1, nulp))
    fb.op('JSLte', a=pi, b=zi, offset='lp')
    fb.op('Mov', dst=free, src=b.call(CR + 'getFreeVotes', r, 1))
    fb.op('JSLte', a=mine, b=free, offset='lp')
    fb.op('Add', dst=cv, a=pi, b=b.const('i32', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
    fb.op('Mul', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
    fb.op('Sub', dst=keep, a=mine, b=cv)
    fb.op('JSGte', a=keep, b=free, offset='kf')
    fb.op('Mov', dst=keep, src=free)
    fb.label('kf')
    fb.op('JSGte', a=keep, b=mine, offset='lp')
    fb.op('JAlways', offset='do_set')
    fb.label('zero_mal')
    fb.op('Mov', dst=keep, src=zi)
    fb.label('do_set')
    stock = b.call('ent.Faction.getResource', 1, b.const('i32', RES_INFLUENCE))
    b.call('logic.ai.Politics.setVotes', 0, r, mine_c, keep)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(1, 'kind')), ('act', 't0cut'), ('r', kd), ('n', mine), ('want', keep),
             ('inf', stock), ('inf2', b.call(LM + 'getFactionPlacedInfluence', 2, 1, nulp)),
             ('obj', 5), ('res', one)])
    fb.op('JAlways', offset='lp')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=void)
    fid = fb.build()
    helpers['cnsm_t0rec'] = fid
    return fid


def emit_tier0_reclaim(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr):
    """Reclaim Influence paid on Tier-0 / low-ROI ballots (delegates to cached HL helper)."""
    fid = _get_t0_reclaim_fn(cx, helpers)
    tr_r = tr if tr is not None else _nul(fb, cx.t('logic.state.CouncilResolution'))
    fb.op('CallN', dst=fb.reg(cx.t('void')), fun=fid, args=[0, fac, lm, arr, np_, obj, tr_r])


def _get_fmalus_def_fn(cx, helpers):
    fid = helpers.get('cnsm_fmalus')
    if fid is not None:
        return fid
    from rules.councilobj import inf_reserve
    from rules.councilsteer import CN_TIE_VOTES, _first_choice
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    fb = FB(cx, [cx.t('logic.ai.Politics'), cx.t('ent.Faction'), cx.t('logic.state.State'),
                 cx.t('logic.state.LandsraadManager'), cx.t('hl.types.ArrayObj'), i32, string, crt], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zi, one = b.const('i32', 0), b.const('i32', 1)
    g = fb.try_()
    facs, nf = _faction_list(fb, b, 2, 'end')
    lead = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(2)), 'ent.Faction')
    fkd = fb.dyn(b.cast(fb.get(1, 'kind'), 'String'))
    mb, fi, _ = _enum_idx(cx)
    tf = fb.reg(mb.constructs[fi].params[0].value)
    nl3 = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    r = fb.reg(crt)
    kd, chs = fb.reg(string), fb.reg(string)
    self_ch, def_ch, mc, prev_ch, c = (_nul(fb, ect) for _ in range(5))
    j, k, nc, ix = (fb.reg(i32) for _ in range(4))
    mine, prev_mine, mine_def, self_v, best_o, best_rv, cv, def_v = (fb.reg(i32) for _ in range(8))
    base, free, avail, want_s, want_m, want, now = (fb.reg(i32) for _ in range(7))
    stock, rsv, pb, lim_inf, q = (fb.reg(f64) for _ in range(5))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('lp')
    fb.op('JSGte', a=j, b=5, offset='end')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 4, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset='lp')
    fb.op('JEq', a=r, b=7, offset='lp')
    emit_pledge_skip(fb, b, cx, 1, 3, r, 'lp')
    fb.op('Mov', dst=kd, src=b.cast(fb.get(r, 'kind'), 'String'))
    fb.op('JNull', reg=kd, offset='lp')
    for k_nm in ('ArchitecturalSurveys', 'VehicleRegulation'):
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='hit')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('SaleIncentive'))), b=zi, offset='lp')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_SHARE)),
          b=b.const('f64', SMART_SI_MIN_SHARES), offset='lp')
    fb.label('hit')
    fb.op('Null', dst=self_ch)
    _pick_choice(fb, b, cx, r, 'self', fkd, self_ch)
    fb.op('JNull', reg=self_ch, offset='lp')
    # Zero self-votes immediately; keep any existing non-self ballot for rollback / room math
    fb.op('Mov', dst=mine, src=b.call(CR + 'getPlayerVotes', r, 1))
    fb.op('Mov', dst=prev_mine, src=zi)
    fb.op('Null', dst=prev_ch)
    fb.op('JSLte', a=mine, b=zi, offset='p1d')
    _first_choice(fb, b, r, 1, zi, mc, 'p1d')
    _same_choice(fb, b, cx, mc, self_ch, 'nself')
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', 1, b.const('i32', RES_INFLUENCE)))
    b.call('logic.ai.Politics.setVotes', 0, r, self_ch, zi)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(1, 'kind')), ('act', 'fmalus'), ('r', kd), ('n', mine), ('want', zi),
             ('inf', stock), ('inf2', b.call(LM + 'getFactionPlacedInfluence', 3, 1, nulp)),
             ('obj', 6), ('ch', fb.get(1, 'kind')), ('res', one)])
    fb.op('JAlways', offset='p1d')
    fb.label('nself')
    fb.op('Mov', dst=prev_ch, src=mc)
    fb.op('Mov', dst=prev_mine, src=mine)
    fb.label('p1d')
    _open_votes(fb, b, cx, r, facs, nf, self_ch, self_v)
    fb.op('JSLte', a=self_v, b=zi, offset='lp')
    ca = b.cast(fb.get(r, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset='lp')
    fb.op('Mov', dst=nc, src=b.field(ca, 'length'))
    fb.op('Mov', dst=best_o, src=zi)
    fb.op('Mov', dst=best_rv, src=b.const('i32', -1))
    fb.op('Null', dst=def_ch)
    # Seed def_ch with public leader `bkl` so ties prefer `bkl`
    fb.op('JNull', reg=lead, offset='sl0')
    fb.op('JEq', a=lead, b=1, offset='sl0')
    _pick_choice(fb, b, cx, r, 'self', fb.dyn(b.cast(fb.get(lead, 'kind'), 'String')), def_ch)
    fb.op('JNull', reg=def_ch, offset='sl0')
    _open_votes(fb, b, cx, r, facs, nf, def_ch, best_rv)
    fb.label('sl0')
    fb.op('Mov', dst=k, src=zi)
    b.loop_head('cl')
    fb.op('JSGte', a=k, b=nc, offset='cd')
    fb.op('Mov', dst=c, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, k), 'EResolutionChoice'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset='cl')
    _same_choice(fb, b, cx, c, self_ch, 'cdiff')
    fb.op('JAlways', offset='cl')
    fb.label('cdiff')
    _open_votes(fb, b, cx, r, facs, nf, c, cv)
    fb.op('JSLte', a=cv, b=best_o, offset='co')
    fb.op('Mov', dst=best_o, src=cv)
    fb.label('co')
    fb.op('EnumIndex', dst=ix, value=c)
    fb.op('JNotEq', a=ix, b=b.const('i32', fi), offset='cl')
    fb.op('EnumField', dst=tf, value=c, construct=fi, field=0)
    fb.op('JNull', reg=tf, offset='cl')
    fb.op('JEq', a=tf, b=1, offset='cl')
    fb.op('JSLte', a=cv, b=best_rv, offset='cl')
    fb.op('Mov', dst=best_rv, src=cv)
    fb.op('Mov', dst=def_ch, src=c)
    fb.op('JAlways', offset='cl')
    fb.label('cd')
    fb.op('JSGt', a=best_o, b=self_v, offset='lp')  # another choice already strictly beats RCFaction(fac)
    fb.op('JNotNull', reg=def_ch, offset='hd')
    _pick_choice(fb, b, cx, r, 'no', fkd, def_ch)
    fb.op('JNull', reg=def_ch, offset='lp')
    fb.label('hd')
    fb.op('Mov', dst=mine_def, src=zi)
    fb.op('JNotNull', reg=prev_ch, offset='pck')
    fb.op('Mov', dst=prev_ch, src=def_ch)
    fb.op('JAlways', offset='mdd')
    fb.label('pck')
    _same_choice(fb, b, cx, prev_ch, def_ch, 'mdd')
    fb.op('Mov', dst=mine_def, src=prev_mine)
    fb.label('mdd')
    _open_votes(fb, b, cx, r, facs, nf, def_ch, def_v)
    fb.op('Sub', dst=base, a=def_v, b=mine_def)
    fb.op('Mov', dst=free, src=b.call(CR + 'getFreeVotes', r, 1))

    def _step(target_v, dst_r):
        fb.op('Sub', dst=cv, a=target_v, b=base)
        fb.op('Incr', dst=cv)
        fb.op('Mov', dst=dst_r, src=free)
        lz = _uid('fmz')
        fb.op('JSLte', a=cv, b=zi, offset=lz)
        fb.op('Add', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP - 1))
        fb.op('SDiv', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
        fb.op('Mul', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
        fb.op('JSLte', a=cv, b=free, offset=lz)
        fb.op('Mov', dst=dst_r, src=cv)
        fb.label(lz)

    fb.op('Add', dst=cv, a=self_v, b=b.const('i32', CN_TIE_VOTES))
    _step(cv, want_s)
    _step(self_v, want_m)
    fb.op('JSLte', a=want_m, b=mine_def, offset='lp')
    fb.op('Add', dst=avail, a=prev_mine, b=b.call(LM + 'getFactionVotesLeft', 3, r, 1, nl3))
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', 1, b.const('i32', RES_INFLUENCE)))
    inf_reserve(fb, b, cx, 1, rsv)
    fb.op('ToSFloat', dst=pb, src=b.call(LM + 'getFactionPlacedInfluence', 3, 1, nulp))
    fb.op('Sub', dst=lim_inf, a=stock, b=rsv)
    fb.op('JSGte', a=lim_inf, b=pb, offset='lpb')
    fb.op('Mov', dst=lim_inf, src=pb)
    fb.label('lpb')
    emit_pledge_cap_clamp(fb, b, cx, 1, 3, lim_inf)
    fb.op('Mov', dst=want, src=want_s)
    fb.op('JSLte', a=want_s, b=avail, offset='try_v')
    fb.op('JSGt', a=want_m, b=avail, offset='lp')
    fb.op('Mov', dst=want, src=want_m)
    b.loop_head('try_v')
    b.call('logic.ai.Politics.setVotes', 0, r, def_ch, want)
    fb.op('Mov', dst=now, src=b.call(CR + 'getPlayerVotes', r, 1))
    fb.op('JSLt', a=now, b=want, offset='fbk')
    fb.op('ToSFloat', dst=q, src=b.call(LM + 'getFactionPlacedInfluence', 3, 1, nulp))
    fb.op('JSLte', a=q, b=lim_inf, offset='ok_v')
    fb.label('fbk')
    fb.op('JSLte', a=want, b=want_m, offset='rb')
    fb.op('JSGt', a=want_m, b=avail, offset='rb')
    fb.op('Mov', dst=want, src=want_m)
    fb.op('JAlways', offset='try_v')
    fb.label('rb')
    b.call('logic.ai.Politics.setVotes', 0, r, prev_ch, prev_mine)
    fb.op('JAlways', offset='lp')
    fb.label('ok_v')
    _choice_text(fb, b, cx, def_ch, chs)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(1, 'kind')), ('act', 'fmalus'), ('r', kd), ('n', mine_def), ('want', want),
             ('cap', self_v), ('ld', self_v), ('sd', base), ('lv', avail), ('inf', stock),
             ('inf2', b.call(LM + 'getFactionPlacedInfluence', 3, 1, nulp)), ('obj', 6), ('ch', chs), ('res', one)])
    fb.op('JAlways', offset='lp')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=void)
    fid = fb.build()
    helpers['cnsm_fmalus'] = fid
    return fid


def _get_side_def_fn(cx, helpers, cache_key, res_kind, act_name, fl_name, emit_gate, try_open_fb=False):
    """Defend NO by default, or YES if the gate returns a true support register.
    Clear the opposite ballot before budgeting. Preserve pledge, reserve and rollback rules."""
    fid = helpers.get(cache_key)
    if fid is not None:
        return fid
    from rules.councilsteer import CN_TIE_VOTES, _answer, _first_choice, _turn_of
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    fb = FB(cx, [cx.t('logic.ai.Politics'), cx.t('ent.Faction'), cx.t('logic.state.State'),
                 cx.t('logic.state.LandsraadManager'), cx.t('hl.types.ArrayObj'), i32, string, crt], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zi, one, zf = b.const('i32', 0), b.const('i32', 1), b.const('f64', 0)
    g = fb.try_()
    is_strong = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=is_strong, value=False)
    support = emit_gate(fb, b, cx, 1, 2, is_strong, 'end')
    side_text = fb.reg(string)
    facs, nf = _faction_list(fb, b, 2, 'end')
    fkd = fb.dyn(fb.string(''))
    nl3 = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    r, r2 = fb.reg(crt), fb.reg(crt)
    kd, kd2 = fb.reg(string), fb.reg(string)
    against, backed, mc, prev_ch, c, c2 = (_nul(fb, ect) for _ in range(6))
    (j, sj, sk, mine, prev_mine, mine_backed, against_v, backed_v, ans, start, fd, opp_min, opp_safe, base,
     free, want_s, want_m, want_o, want, avail, avail_inf, now, oth, sh_goal, m2, fr2, o2, b2, fl2, cv) = (
        fb.reg(i32) for _ in range(30)
    )
    stock, rsv, pb, lim_inf, q, over, tmpf = (fb.reg(f64) for _ in range(7))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('lp')
    fb.op('JSGte', a=j, b=5, offset='end')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 4, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset='lp')
    fb.op('JEq', a=r, b=7, offset='lp')
    fb.op('Mov', dst=kd, src=b.cast(fb.get(r, 'kind'), 'String'))
    fb.op('JNull', reg=kd, offset='lp')
    res_kinds = (res_kind,) if isinstance(res_kind, str) else res_kind
    if len(res_kinds) == 1:
        fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(res_kinds[0]))), b=zi, offset='lp')
    else:
        rk_hit = _uid('nrh')
        for k_nm in res_kinds:
            fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset=rk_hit)
        fb.op('JAlways', offset='lp')
        fb.label(rk_hit)
    emit_pledge_skip(fb, b, cx, 1, 3, r, 'lp')
    fb.op('Null', dst=against)
    fb.op('Null', dst=backed)
    _pick_choice(fb, b, cx, r, 'yes', fkd, against)
    _pick_choice(fb, b, cx, r, 'no', fkd, backed)
    fb.op('JNull', reg=against, offset='lp')
    fb.op('JNull', reg=backed, offset='lp')
    if support is not None:
        fb.op('JFalse', cond=support, offset='sides_ready')
        fb.op('Mov', dst=mc, src=against)
        fb.op('Mov', dst=against, src=backed)
        fb.op('Mov', dst=backed, src=mc)
        fb.label('sides_ready')
    # Part 1: remove opposing votes and snapshot the remaining ballot for rollback.
    fb.op('Mov', dst=mine, src=b.call(CR + 'getPlayerVotes', r, 1))
    fb.op('Mov', dst=prev_mine, src=zi)
    fb.op('Mov', dst=mine_backed, src=zi)
    fb.op('Mov', dst=prev_ch, src=backed)
    fb.op('JSLte', a=mine, b=zi, offset='p1d')
    _first_choice(fb, b, r, 1, zi, mc, 'p1d')
    _same_choice(fb, b, cx, mc, against, 'not_against')
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', 1, b.const('i32', RES_INFLUENCE)))
    b.call('logic.ai.Politics.setVotes', 0, r, against, zi)
    _choice_text(fb, b, cx, against, side_text)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(1, 'kind')), ('act', act_name), ('r', kd), ('n', mine), ('want', zi),
             ('inf', stock), ('inf2', b.call(LM + 'getFactionPlacedInfluence', 3, 1, nulp)),
             ('obj', 6), ('ch', side_text), ('res', one)])
    fb.op('JAlways', offset='p1d')
    fb.label('not_against')
    fb.op('Mov', dst=prev_ch, src=mc)
    fb.op('Mov', dst=prev_mine, src=mine)
    _same_choice(fb, b, cx, mc, backed, 'p1d')
    fb.op('Mov', dst=mine_backed, src=mine)
    fb.label('p1d')
    # Part 2: measure both sides' open votes and opposition answer
    _open_votes(fb, b, cx, r, facs, nf, against, against_v)
    _open_votes(fb, b, cx, r, facs, nf, backed, backed_v)
    _turn_of(fb, b, cx, 3, facs, nf, 1, start, fd)
    _answer(fb, b, cx, 3, facs, nf, 1, r, backed, ans, start, fd)
    fb.op('Add', dst=opp_min, a=against_v, b=ans)
    fb.op('JSLte', a=opp_min, b=zi, offset='lp')
    fb.op('Add', dst=opp_safe, a=opp_min, b=b.const('i32', CN_TIE_VOTES))
    fb.op('JSGt', a=backed_v, b=opp_safe, offset='lp')
    fb.op('Sub', dst=base, a=backed_v, b=mine_backed)
    fb.op('Mov', dst=free, src=b.call(CR + 'getFreeVotes', r, 1))

    def _dstep(opp_r, dst_r):
        fb.op('Sub', dst=cv, a=opp_r, b=base)
        fb.op('Incr', dst=cv)
        fb.op('Mov', dst=dst_r, src=free)
        lz = _uid('dsz')
        fb.op('JSLte', a=cv, b=zi, offset=lz)
        fb.op('Add', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP - 1))
        fb.op('SDiv', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
        fb.op('Mul', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
        fb.op('JSLte', a=cv, b=free, offset=lz)
        fb.op('Mov', dst=dst_r, src=cv)
        fb.label(lz)

    _dstep(opp_safe, want_s)
    fb.op('JSLte', a=want_s, b=mine_backed, offset='lp')
    _dstep(opp_min, want_m)
    fb.op('Mov', dst=want_o, src=want_m)
    if try_open_fb:
        _dstep(against_v, want_o)
    # Part 3: Influence budget (honors BREAK_RESERVE, active WAR_RESERVE, CN_RESERVE w/ cycle credit if obj=='none', pledge cap)
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', 1, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=rsv, src=zf)
    _map_val(fb, b, cx, _global_map(fb, b, cx, BREAK_RESERVE), 1, 'd_nbk', dst=q)
    fb.op('JSLte', a=q, b=rsv, offset='d_nbk')
    fb.op('Mov', dst=rsv, src=q)
    fb.label('d_nbk')
    _map_val(fb, b, cx, _global_map(fb, b, cx, WAR_RESERVE), 1, 'd_nwr', dst=q)
    bks.plan_level_below(fb, b, cx, 1, 1, 'd_nwr')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(1)), offset='d_nwr')
    fb.op('JSLte', a=q, b=rsv, offset='d_nwr')
    fb.op('Mov', dst=rsv, src=q)
    fb.label('d_nwr')
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_RESERVE), 1, 'd_ncn', dst=q)
    fb.op('JNotEq', a=b.call('String.__compare', 6, fb.dyn(fb.string('none'))), b=zi, offset='d_cnc')
    fb.op('Mov', dst=tmpf, src=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_INFLUENCE)))
    fb.op('JSLte', a=tmpf, b=zf, offset='d_cnc')
    fb.op('Mul', dst=tmpf, a=tmpf, b=b.const('f64', CN_CYCLE_DAYS))
    fb.op('Sub', dst=q, a=q, b=tmpf)
    fb.label('d_cnc')
    fb.op('JSLte', a=q, b=rsv, offset='d_ncn')
    fb.op('Mov', dst=rsv, src=q)
    fb.label('d_ncn')
    fb.op('ToSFloat', dst=pb, src=b.call(LM + 'getFactionPlacedInfluence', 3, 1, nulp))
    fb.op('Sub', dst=lim_inf, a=stock, b=rsv)
    fb.op('JSGte', a=lim_inf, b=pb, offset='d_lpb')
    fb.op('Mov', dst=lim_inf, src=pb)
    fb.label('d_lpb')
    emit_pledge_cap_clamp(fb, b, cx, 1, 3, lim_inf)
    fb.op('Add', dst=avail, a=prev_mine, b=b.call(LM + 'getFactionVotesLeft', 3, r, 1, nl3))
    keep_crit = ('LossOfRights', 'SaleIncentive', 'WaterRegulation', 'Deescalation') + ANTI_CHOAM_RES

    def _def_scan(do_shed, mode=None):
        """Scan or shed other non-pledged ballots (`r2 != r`, `r2 != tr`).
        - `do_shed=False`: totals all sheddable votes into `oth` (pure surplus + non-leading, plus non-charter
          non-critical votes when `is_strong`).
        - `do_shed=True`: Pass 0 trims ONLY pure surplus / non-leading votes (zero collateral damage); Pass 1 (only if
          still short and `is_strong`) trims remaining non-charter non-critical ballots down to `fr2`."""
        if not do_shed:
            fb.op('Mov', dst=oth, src=zi)
        passes = (0, 1) if do_shed else (0,)
        sdn_all = _uid('ddsa')
        for ps in passes:
            slp, spe = _uid('ddsl'), _uid('ddse')
            if ps == 1:
                fb.op('JFalse', cond=is_strong, offset=sdn_all)
            fb.op('Mov', dst=sj, src=zi)
            b.loop_head(slp)
            if do_shed and mode == 'room':
                fb.op('Add', dst=avail, a=prev_mine, b=b.call(LM + 'getFactionVotesLeft', 3, r, 1, nl3))
                fb.op('JSGte', a=avail, b=sh_goal, offset=sdn_all)
            elif do_shed and mode == 'inf':
                fb.op('ToSFloat', dst=q, src=b.call(LM + 'getFactionPlacedInfluence', 3, 1, nulp))
                fb.op('JSLte', a=q, b=lim_inf, offset=sdn_all)
                fb.op('JSLte', a=q, b=zf, offset=sdn_all)
            fb.op('JSGte', a=sj, b=5, offset=spe)
            fb.op('Mov', dst=r2, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 4, sj), 'logic.state.CouncilResolution'))
            fb.op('Incr', dst=sj)
            fb.op('JNull', reg=r2, offset=slp)
            fb.op('JEq', a=r2, b=r, offset=slp)
            fb.op('JEq', a=r2, b=7, offset=slp)
            emit_pledge_skip(fb, b, cx, 1, 3, r2, slp)
            fb.op('Mov', dst=kd2, src=b.cast(fb.get(r2, 'kind'), 'String'))
            fb.op('JNull', reg=kd2, offset=slp)
            fb.op('Mov', dst=m2, src=b.call(CR + 'getPlayerVotes', r2, 1))
            fb.op('Mov', dst=fr2, src=b.call(CR + 'getFreeVotes', r2, 1))
            fb.op('JSLte', a=m2, b=fr2, offset=slp)
            _first_choice(fb, b, r2, 1, zi, c2, slp)
            fb.op('Mov', dst=fl2, src=fr2)
            fl_ok = _uid('ddfo')
            if ps == 1:
                # Pass 1: spare charters and core defense resolutions; shed remaining non-charters down to fr2
                fb.op('JTrue', cond=b.call(HRES + 'isCharter', kd2), offset=slp)
                for keep_k in keep_crit:
                    fb.op('JEq', a=b.call('String.__compare', kd2, fb.dyn(fb.string(keep_k))), b=zi, offset=slp)
            else:
                if not do_shed:
                    # In dry-run scan, non-charter non-critical ballots under is_strong can be shed down to fr2 in Pass 1
                    chk_surp = _uid('ddcs')
                    fb.op('JFalse', cond=is_strong, offset=chk_surp)
                    fb.op('JTrue', cond=b.call(HRES + 'isCharter', kd2), offset=chk_surp)
                    for keep_k in keep_crit:
                        fb.op('JEq', a=b.call('String.__compare', kd2, fb.dyn(fb.string(keep_k))), b=zi, offset=chk_surp)
                    fb.op('JAlways', offset=fl_ok)
                    fb.label(chk_surp)
                # Compute safe winning floor `fl2`: if non-leading -> fr2; else max(fr2, ceil10(b2 + CN_TIE_VOTES + 1 - (o2 - m2)))
                _open_votes(fb, b, cx, r2, facs, nf, c2, o2)
                ca2 = b.cast(fb.get(r2, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
                fb.op('JNull', reg=ca2, offset=slp)
                fb.op('Mov', dst=b2, src=zi)
                fb.op('Mov', dst=sk, src=zi)
                kl2, kd2l, df2 = _uid('ddk2'), _uid('ddd2'), _uid('ddf2')
                b.loop_head(kl2)
                fb.op('JSGte', a=sk, b=b.field(ca2, 'length'), offset=kd2l)
                fb.op('Mov', dst=c, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca2, sk), 'EResolutionChoice'))
                fb.op('Incr', dst=sk)
                fb.op('JNull', reg=c, offset=kl2)
                _same_choice(fb, b, cx, c, c2, df2)
                fb.op('JAlways', offset=kl2)
                fb.label(df2)
                _open_votes(fb, b, cx, r2, facs, nf, c, cv)
                fb.op('JSLte', a=cv, b=b2, offset=kl2)
                fb.op('Mov', dst=b2, src=cv)
                fb.op('JAlways', offset=kl2)
                fb.label(kd2l)
                fb.op('JSLte', a=o2, b=b2, offset=fl_ok)  # non-leading: all votes above fr2 are sheddable
                fb.op('Sub', dst=cv, a=o2, b=m2)          # o2 - m2 (side without our votes)
                fb.op('Add', dst=b2, a=b2, b=b.const('i32', CN_TIE_VOTES + 1))
                fb.op('Sub', dst=cv, a=b2, b=cv)          # votes needed from us to still win safely
                fb.op('JSLte', a=cv, b=zi, offset=fl_ok)
                fb.op('Add', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP - 1))
                fb.op('SDiv', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
                fb.op('Mul', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
                fb.op('JSLte', a=cv, b=fl2, offset=fl_ok)
                fb.op('Mov', dst=fl2, src=cv)
            fb.label(fl_ok)
            fb.op('JSGte', a=fl2, b=m2, offset=slp)
            if do_shed:
                if mode == 'room':
                    fb.op('Sub', dst=cv, a=sh_goal, b=avail)
                    fb.op('Add', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP - 1))
                    fb.op('SDiv', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
                    fb.op('Mul', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
                else:
                    fb.op('Sub', dst=over, a=q, b=lim_inf)
                    fb.op('Add', dst=over, a=over, b=b.const('f64', CN_VOTE_STEP - 0.0001))
                    fb.op('SDiv', dst=over, a=over, b=b.const('f64', CN_VOTE_STEP))
                    fb.op('Mul', dst=cv, a=b.to_int(over), b=b.const('i32', CN_VOTE_STEP))
                fb.op('Sub', dst=cv, a=m2, b=cv)
                sh_fl = _uid('ddsf')
                fb.op('JSGte', a=cv, b=fl2, offset=sh_fl)
                fb.op('Mov', dst=cv, src=fl2)
                fb.label(sh_fl)
                fb.op('JSGte', a=cv, b=m2, offset=slp)
                b.call('logic.ai.Politics.setVotes', 0, r2, c2, cv)
                _log_ev(fb, b, cx, helpers, 'cnact',
                        [('f', fb.get(1, 'kind')), ('act', 'zero'), ('r', kd2), ('n', m2), ('inf', stock),
                         ('obj', 6), ('fl', fl_name), ('res', one)])
            else:
                fb.op('Sub', dst=cv, a=m2, b=fl2)
                fb.op('Add', dst=oth, a=oth, b=cv)
            fb.op('JAlways', offset=slp)
            fb.label(spe)
        fb.label(sdn_all)

    # Part 4: Shed other ballots for vote room when `want_s > avail` and shedding makes `want_s` / `want_m` (/ `want_o`) affordable
    fb.op('JSLte', a=want_s, b=avail, offset='d_pick')
    fb.op('Mov', dst=avail_inf, src=avail)
    fb.op('Sub', dst=q, a=stock, b=lim_inf)
    fb.op('JSLte', a=q, b=zf, offset='d_nofb')
    fb.op('Sub', dst=avail_inf, a=avail_inf, b=b.to_int(q))
    fb.label('d_nofb')
    _def_scan(False)
    fb.op('JSLte', a=oth, b=zi, offset='d_pick')
    fb.op('Add', dst=cv, a=avail, b=oth)
    fb.op('Add', dst=m2, a=avail_inf, b=oth)
    fb.op('Mov', dst=sh_goal, src=want_s)
    fb.op('JSLt', a=cv, b=want_s, offset='d_chkm')
    fb.op('JSGte', a=m2, b=want_s, offset='d_shrm')
    fb.label('d_chkm')
    next_chk = 'd_chko' if try_open_fb else 'd_pick'
    fb.op('JSGte', a=avail, b=want_m, offset='d_pick')
    fb.op('JSLte', a=want_m, b=mine_backed, offset=next_chk)
    fb.op('Mov', dst=sh_goal, src=want_m)
    fb.op('JSLt', a=cv, b=want_m, offset=next_chk)
    fb.op('JSGte', a=m2, b=want_m, offset='d_shrm')
    if try_open_fb:
        fb.label('d_chko')
        fb.op('JSGte', a=avail, b=want_o, offset='d_pick')
        fb.op('JSLte', a=want_o, b=mine_backed, offset='d_pick')
        fb.op('JSLt', a=cv, b=want_o, offset='d_pick')
        fb.op('JSLt', a=m2, b=want_o, offset='d_pick')
        fb.op('Mov', dst=sh_goal, src=want_o)
    else:
        fb.op('JAlways', offset='d_pick')
    fb.label('d_shrm')
    _def_scan(True, 'room')
    fb.label('d_pick')
    # Part 5: Place `want_s`, falling back to `want_m` (and `want_o` if `try_open_fb`), shedding for Influence cap if needed
    fb.op('Mov', dst=want, src=want_s)
    fb.op('JSLte', a=want_s, b=avail, offset='d_try')
    fb.op('JSLte', a=want_m, b=mine_backed, offset='d_pko')
    fb.op('JSGt', a=want_m, b=avail, offset='d_pko')
    fb.op('Mov', dst=want, src=want_m)
    fb.op('JAlways', offset='d_try')
    fb.label('d_pko')
    if not try_open_fb:
        fb.op('JAlways', offset='lp')
    else:
        fb.op('JSLte', a=want_o, b=mine_backed, offset='lp')
        fb.op('JSGt', a=want_o, b=avail, offset='lp')
        fb.op('Mov', dst=want, src=want_o)
    b.loop_head('d_try')
    b.call('logic.ai.Politics.setVotes', 0, r, backed, want)
    fb.op('Mov', dst=now, src=b.call(CR + 'getPlayerVotes', r, 1))
    fb.op('JSLt', a=now, b=want, offset='d_fbk')
    fb.op('ToSFloat', dst=q, src=b.call(LM + 'getFactionPlacedInfluence', 3, 1, nulp))
    fb.op('JSLte', a=q, b=lim_inf, offset='d_ok')
    _def_scan(False)
    fb.op('JSLte', a=oth, b=zi, offset='d_fbk')
    fb.op('Sub', dst=over, a=q, b=lim_inf)
    fb.op('ToSFloat', dst=tmpf, src=oth)
    fb.op('JSGt', a=over, b=tmpf, offset='d_fbk')
    _def_scan(True, 'inf')
    fb.op('JSLte', a=q, b=lim_inf, offset='d_ok')
    fb.label('d_fbk')
    fb.op('JSLte', a=want, b=want_m, offset='d_fbko')
    fb.op('JSLte', a=want_m, b=mine_backed, offset='d_fbko')
    fb.op('JSGt', a=want_m, b=avail, offset='d_fbko')
    fb.op('Mov', dst=want, src=want_m)
    fb.op('JAlways', offset='d_try')
    fb.label('d_fbko')
    if try_open_fb:
        fb.op('JSLte', a=want, b=want_o, offset='d_rb')
        fb.op('JSLte', a=want_o, b=mine_backed, offset='d_rb')
        fb.op('JSGt', a=want_o, b=avail, offset='d_rb')
        fb.op('Mov', dst=want, src=want_o)
        fb.op('JAlways', offset='d_try')
    fb.label('d_rb')
    b.call('logic.ai.Politics.setVotes', 0, r, prev_ch, prev_mine)
    fb.op('JAlways', offset='lp')
    fb.label('d_ok')
    _choice_text(fb, b, cx, backed, side_text)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(1, 'kind')), ('act', act_name), ('r', kd), ('n', mine_backed), ('want', want),
             ('cap', against_v), ('ld', opp_safe), ('sd', base), ('lv', avail), ('inf', stock),
             ('inf2', b.call(LM + 'getFactionPlacedInfluence', 3, 1, nulp)), ('obj', 6), ('ch', side_text), ('res', one)])
    fb.op('JAlways', offset='lp')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=void)
    fid = fb.build()
    helpers[cache_key] = fid
    return fid


def _get_deesc_def_fn(cx, helpers):
    """Cancel detected attacks, otherwise protect our active or prepared assassination."""
    def _gate(fb, b, cx, fac, _st, is_strong, end):
        support = _deesc_side(fb, b, cx, fac, end)
        fb.op('Mov', dst=is_strong, src=support)
        fb.op('JTrue', cond=support, offset='dr_chk')
        dspm = b.call('ent.Faction.get_spyManager', fac)
        fb.op('JNull', reg=dspm, offset='dr_chk')
        fb.op('Mov', dst=is_strong, src=b.call('logic.faction.SpyManager.isAssassinating', dspm))
        fb.label('dr_chk')
        return support
    return _get_side_def_fn(cx, helpers, 'cnsm_deesc', 'Deescalation', 'deesc', 'deesc', _gate)


def _get_dilute_def_fn(cx, helpers):
    """Defend `CHOAMDilution` / `PortfolioScrutiny` NO whenever `fac` holds meaningful CHOAM shares or is on the CHOAM route."""
    def _gate(fb, b, cx, fac, st, is_strong, end):
        _emit_choam_dil_def_gate(fb, b, cx, fac, st, end, strong_reg=is_strong)
    return _get_side_def_fn(cx, helpers, 'cnsm_dildef', ANTI_CHOAM_RES, 'dildef', 'dildef', _gate, try_open_fb=True)


def emit_faction_malus_defense(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr):
    """Defend the selected `Deescalation` side, defend `CHOAMDilution` NO when holding meaningful CHOAM
    shares or on the CHOAM route, and deflect leading self-targeted faction maluses onto the leading rival."""
    tr_r = tr if tr is not None else _nul(fb, cx.t('logic.state.CouncilResolution'))
    fb.op('CallN', dst=fb.reg(cx.t('void')), fun=_get_deesc_def_fn(cx, helpers),
          args=[0, fac, st, lm, arr, np_, obj, tr_r])
    fb.op('CallN', dst=fb.reg(cx.t('void')), fun=_get_dilute_def_fn(cx, helpers),
          args=[0, fac, st, lm, arr, np_, obj, tr_r])
    fb.op('CallN', dst=fb.reg(cx.t('void')), fun=_get_fmalus_def_fn(cx, helpers),
          args=[0, fac, st, lm, arr, np_, obj, tr_r])


def _get_realloc_fn(cx, helpers):
    fid = helpers.get('cnsm_realloc')
    if fid is not None:
        return fid
    from rules.councilsteer import _first_choice
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    fb = FB(cx, [cx.t('logic.ai.Politics'), cx.t('ent.Faction'), cx.t('logic.state.State'),
                 cx.t('logic.state.LandsraadManager'), cx.t('hl.types.ArrayObj'), i32, string], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zi, one, step_i = b.const('i32', 0), b.const('i32', 1), b.const('i32', CN_VOTE_STEP)
    zf = b.const('f64', 0)
    g = fb.try_()
    facs, nf = _faction_list(fb, b, 2, 'end')
    lead = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(2)), 'ent.Faction')
    fkd = fb.dyn(b.cast(fb.get(1, 'kind'), 'String'))
    mb, fi, _ = _enum_idx(cx)
    nl3 = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    r, best_r = _nul(fb, crt), _nul(fb, crt)
    kd, chs, best_fl = fb.reg(string), fb.reg(string), fb.reg(string)
    mc, c, top1_c, cand_ch, best_ch, best_prev_ch = (_nul(fb, ect) for _ in range(6))
    vprod = fb.reg(f64)
    (pass_i, vinc, tpl, unused, pi_before, pi_after, now_v, j, k, nc, ix, prev_mine, vleft, cap_add,
     has_fac, top1_v, top2_v, cv, ours, best_o, gap, add,
     best_prio, best_score, best_prev_mine, best_want, best_opp, best_ours) = (fb.reg(i32) for _ in range(28))
    fb.op('Mov', dst=pass_i, src=zi)
    b.loop_head('plp')
    fb.op('JSGte', a=pass_i, b=b.const('i32', REALLOC_MAX_PASSES), offset='end')
    fb.op('Mov', dst=vprod, src=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', CN_RES_VOTE)))
    fb.op('JSLte', a=vprod, b=zf, offset='end')
    fb.op('ToInt', dst=vinc, src=vprod)
    fb.op('Mov', dst=tpl, src=b.call(LM + 'getFactionTotalPlacedVotes', 3, 1))
    fb.op('Sub', dst=unused, a=vinc, b=tpl)
    fb.op('JSLt', a=unused, b=step_i, offset='end')
    fb.op('SDiv', dst=unused, a=unused, b=step_i)
    fb.op('Mul', dst=unused, a=unused, b=step_i)
    fb.op('JSLte', a=unused, b=zi, offset='end')
    fb.op('Mov', dst=pi_before, src=b.call(LM + 'getFactionPlacedInfluence', 3, 1, nulp))
    fb.op('Mov', dst=best_prio, src=b.const('i32', 99))
    fb.op('Mov', dst=best_score, src=b.const('i32', 999999))
    fb.op('Null', dst=best_r)
    fb.op('Null', dst=best_ch)
    fb.op('Null', dst=best_prev_ch)
    for reg in (best_prev_mine, best_want, best_opp, best_ours):
        fb.op('Mov', dst=reg, src=zi)
    fb.op('Mov', dst=best_fl, src=fb.string('-'))
    fb.op('Mov', dst=j, src=zi)

    def _consider(prio_val, score_r, ch_r, want_r, opp_r, ours_r, fl_lit, skip_lbl):
        better, done_c = _uid('rcb'), _uid('rcd')
        fb.op('JSLt', a=b.const('i32', prio_val), b=best_prio, offset=better)
        fb.op('JNotEq', a=b.const('i32', prio_val), b=best_prio, offset=skip_lbl)
        fb.op('JSGte', a=score_r, b=best_score, offset=skip_lbl)
        fb.label(better)
        fb.op('Mov', dst=best_prio, src=b.const('i32', prio_val))
        fb.op('Mov', dst=best_score, src=score_r)
        fb.op('Mov', dst=best_r, src=r)
        fb.op('Mov', dst=best_ch, src=ch_r)
        fb.op('Mov', dst=best_prev_ch, src=ch_r)
        fb.op('JSLte', a=prev_mine, b=zi, offset=done_c)
        fb.op('Mov', dst=best_prev_ch, src=mc)
        fb.label(done_c)
        fb.op('Mov', dst=best_prev_mine, src=prev_mine)
        fb.op('Mov', dst=best_want, src=want_r)
        fb.op('Mov', dst=best_opp, src=opp_r)
        fb.op('Mov', dst=best_ours, src=ours_r)
        fb.op('Mov', dst=best_fl, src=fb.string(fl_lit))

    def _eval_flip(prio_val, fl_lit, skip_lbl):
        fb.op('JNull', reg=cand_ch, offset=skip_lbl)
        ok_mc = _uid('rcm')
        fb.op('JSLte', a=prev_mine, b=zi, offset=ok_mc)
        _same_choice(fb, b, cx, mc, cand_ch, skip_lbl)
        fb.label(ok_mc)
        _open_votes(fb, b, cx, r, facs, nf, cand_ch, ours)
        fb.op('Mov', dst=best_o, src=top1_v)
        not_t1 = _uid('rct')
        fb.op('JNull', reg=top1_c, offset=not_t1)
        _same_choice(fb, b, cx, cand_ch, top1_c, not_t1)
        fb.op('Mov', dst=best_o, src=top2_v)
        fb.label(not_t1)
        fb.op('Sub', dst=gap, a=best_o, b=ours)
        fb.op('Incr', dst=gap)
        fb.op('JSLte', a=gap, b=zi, offset=skip_lbl)
        fb.op('Add', dst=add, a=gap, b=b.const('i32', CN_VOTE_STEP - 1))
        fb.op('SDiv', dst=add, a=add, b=step_i)
        fb.op('Mul', dst=add, a=add, b=step_i)
        fb.op('JSGt', a=add, b=cap_add, offset=skip_lbl)
        fb.op('Add', dst=cv, a=prev_mine, b=add)
        _consider(prio_val, add, cand_ch, cv, best_o, ours, fl_lit, skip_lbl)

    b.loop_head('rlp')
    fb.op('JSGte', a=j, b=5, offset='rdn')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 4, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset='rlp')
    emit_pledge_skip(fb, b, cx, 1, 3, r, 'rlp')
    fb.op('Mov', dst=kd, src=b.cast(fb.get(r, 'kind'), 'String'))
    fb.op('JNull', reg=kd, offset='rlp')
    fb.op('Mov', dst=vleft, src=b.call(LM + 'getFactionVotesLeft', 3, r, 1, nl3))
    fb.op('JSLt', a=vleft, b=step_i, offset='rlp')
    fb.op('SDiv', dst=cap_add, a=vleft, b=step_i)
    fb.op('Mul', dst=cap_add, a=cap_add, b=step_i)
    fb.op('JSLte', a=cap_add, b=unused, offset='capok')
    fb.op('Mov', dst=cap_add, src=unused)
    fb.label('capok')
    fb.op('Mov', dst=prev_mine, src=b.call(CR + 'getPlayerVotes', r, 1))
    fb.op('Null', dst=mc)
    fb.op('JSLte', a=prev_mine, b=zi, offset='mc0')
    _first_choice(fb, b, r, 1, zi, mc, 'rlp')
    fb.label('mc0')
    ca = b.cast(fb.get(r, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset='rlp')
    fb.op('Mov', dst=nc, src=b.field(ca, 'length'))
    fb.op('Mov', dst=has_fac, src=zi)
    fb.op('Mov', dst=top1_v, src=zi)
    fb.op('Mov', dst=top2_v, src=zi)
    fb.op('Null', dst=top1_c)
    fb.op('Mov', dst=k, src=zi)
    b.loop_head('slp')
    fb.op('JSGte', a=k, b=nc, offset='sdn')
    fb.op('Mov', dst=c, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, k), 'EResolutionChoice'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset='slp')
    fb.op('EnumIndex', dst=ix, value=c)
    fb.op('JNotEq', a=ix, b=b.const('i32', fi), offset='s_nf')
    fb.op('Mov', dst=has_fac, src=one)
    fb.label('s_nf')
    _open_votes(fb, b, cx, r, facs, nf, c, cv)
    fb.op('JSGt', a=cv, b=top1_v, offset='s_t1')
    fb.op('JSLte', a=cv, b=top2_v, offset='slp')
    fb.op('Mov', dst=top2_v, src=cv)
    fb.op('JAlways', offset='slp')
    fb.label('s_t1')
    fb.op('Mov', dst=top2_v, src=top1_v)
    fb.op('Mov', dst=top1_v, src=cv)
    fb.op('Mov', dst=top1_c, src=c)
    fb.op('JAlways', offset='slp')
    fb.label('sdn')
    # Choose once per ballot. Reinforcement must agree with the flip strategy.
    fb.op('Null', dst=cand_ch)
    fb.op('JEq', a=has_fac, b=zi, offset='try_p2')
    for k_nm in FACTION_MALUSES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='p1_mal')
    # Never infer a self-benefit just because a resolution has faction choices.
    fb.op('JTrue', cond=b.call(HRES + 'isCharter', kd), offset='p1_self')
    for k_nm in GLOBAL_BONUSES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='p1_self')
    fb.op('JAlways', offset='rlp')
    fb.label('p1_self')
    _pick_choice(fb, b, cx, r, 'self', fkd, cand_ch)
    fb.op('JAlways', offset='p1_ev')
    fb.label('p1_mal')
    fb.op('JNull', reg=lead, offset='try_p3')
    fb.op('JEq', a=lead, b=1, offset='try_p3')
    _pick_choice(fb, b, cx, r, 'self', fb.dyn(b.cast(fb.get(lead, 'kind'), 'String')), cand_ch)
    fb.label('p1_ev')
    # Low paid ROI still merits a free self-flip alongside ordinary global benefits.
    for k_nm in TIER0_LOW_FACTION:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='p2_ev')
    _eval_flip(1, 'p1', 'try_p3')
    fb.op('JAlways', offset='try_p3')
    # P2: Flip Tier 0 / Global Resolution (beneficial side: no on maluses, yes on bonuses);
    # elevate anti-CHOAM (`CHOAMDilution`/`PortfolioScrutiny` YES vs rival CHOAM threat, NO when defending own CHOAM)
    # and the strategic `Deescalation` side to P0 so spare standing votes always prioritize them first.
    fb.label('try_p2')
    for k_nm in ANTI_CHOAM_RES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='p2_ac')
    fb.op('JAlways', offset='p2_deesc')
    fb.label('p2_ac')
    _emit_choam_anti_gate(fb, b, cx, 1, 2, 'p2_ac_def')
    _pick_choice(fb, b, cx, r, 'yes', fkd, cand_ch)
    _eval_flip(0, 'p0', 'try_p3')
    fb.op('JAlways', offset='try_p3')
    fb.label('p2_ac_def')
    _emit_choam_dil_def_gate(fb, b, cx, 1, 2, 'p2_std')
    _pick_choice(fb, b, cx, r, 'no', fkd, cand_ch)
    _eval_flip(0, 'p0', 'try_p3')
    fb.op('JAlways', offset='try_p3')
    fb.label('p2_deesc')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('Deescalation'))), b=zi, offset='p2_std')
    support = _deesc_side(fb, b, cx, 1, 'rlp')
    fb.op('JFalse', cond=support, offset='deesc_no')
    _pick_choice(fb, b, cx, r, 'yes', fkd, cand_ch)
    fb.op('JAlways', offset='deesc_eval')
    fb.label('deesc_no')
    _pick_choice(fb, b, cx, r, 'no', fkd, cand_ch)
    fb.label('deesc_eval')
    _eval_flip(0, 'p0', 'try_p3')
    fb.op('JAlways', offset='try_p3')
    fb.label('p2_std')
    for k_nm in GLOBAL_MALUSES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='p2_no')
    for k_nm in GLOBAL_BONUSES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='p2_yes')
    fb.op('JAlways', offset='try_p3')
    fb.label('p2_no')
    _pick_choice(fb, b, cx, r, 'no', fkd, cand_ch)
    fb.op('JAlways', offset='p2_ev')
    fb.label('p2_yes')
    _pick_choice(fb, b, cx, r, 'yes', fkd, cand_ch)
    fb.label('p2_ev')
    _eval_flip(2, 'p2', 'try_p3')
    # P3: only reinforce a preferred winner. Keep deliberate charter spoilers and
    # existing malus deflections, but never start backing a rival's charter or bonus.
    fb.label('try_p3')
    fb.op('JNull', reg=top1_c, offset='rlp')
    fb.op('JSLte', a=top1_v, b=top2_v, offset='rlp')
    fb.op('JSLte', a=prev_mine, b=zi, offset='p3_match')
    fb.op('JNull', reg=mc, offset='rlp')
    _same_choice(fb, b, cx, mc, top1_c, 'rlp')
    fb.op('JTrue', cond=b.call(HRES + 'isCharter', kd), offset='p3_ok')
    fb.op('JEq', a=has_fac, b=zi, offset='p3_match')
    for k_nm in FACTION_MALUSES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(k_nm))), b=zi, offset='p3_malus')
    fb.label('p3_match')
    fb.op('JNull', reg=cand_ch, offset='rlp')
    _same_choice(fb, b, cx, cand_ch, top1_c, 'rlp')
    fb.op('JAlways', offset='p3_ok')
    fb.label('p3_malus')
    fb.op('EnumIndex', dst=ix, value=top1_c)
    fb.op('JNotEq', a=ix, b=b.const('i32', fi), offset='rlp')
    tf = fb.reg(mb.constructs[fi].params[0].value)
    fb.op('EnumField', dst=tf, value=top1_c, construct=fi, field=0)
    fb.op('JNull', reg=tf, offset='rlp')
    fb.op('JEq', a=tf, b=1, offset='rlp')
    fb.label('p3_ok')
    fb.op('Sub', dst=gap, a=top1_v, b=top2_v)
    fb.op('JSLte', a=prev_mine, b=zi, offset='try_p3b')
    fb.op('Add', dst=cv, a=prev_mine, b=cap_add)
    _consider(3, gap, mc, cv, top2_v, top1_v, 'p3', 'rlp')
    fb.op('JAlways', offset='rlp')
    fb.label('try_p3b')
    _consider(4, gap, top1_c, cap_add, top2_v, top1_v, 'p3p', 'rlp')
    fb.op('JAlways', offset='rlp')
    fb.label('rdn')
    fb.op('JNull', reg=best_r, offset='end')
    fb.op('JNull', reg=best_ch, offset='end')
    b.call('logic.ai.Politics.setVotes', 0, best_r, best_ch, best_want)
    fb.op('Mov', dst=pi_after, src=b.call(LM + 'getFactionPlacedInfluence', 3, 1, nulp))
    fb.op('JSLte', a=pi_after, b=pi_before, offset='pi_ok')
    b.call('logic.ai.Politics.setVotes', 0, best_r, best_prev_ch, best_prev_mine)
    fb.op('JAlways', offset='end')
    fb.label('pi_ok')
    fb.op('Mov', dst=now_v, src=b.call(CR + 'getPlayerVotes', best_r, 1))
    fb.op('JSLte', a=now_v, b=best_prev_mine, offset='end')
    _choice_text(fb, b, cx, best_ch, chs)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(1, 'kind')), ('act', 'realloc'), ('r', b.cast(fb.get(best_r, 'kind'), 'String')),
             ('n', best_prev_mine), ('want', now_v), ('cap', best_opp), ('ld', best_ours), ('lv', unused),
             ('inf', b.call('ent.Faction.getResource', 1, b.const('i32', RES_INFLUENCE))),
             ('inf2', pi_after), ('obj', 6), ('ch', chs), ('fl', best_fl), ('res', one)])
    fb.op('Incr', dst=pass_i)
    fb.op('JAlways', offset='plp')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=void)
    fid = fb.build()
    helpers['cnsm_realloc'] = fid
    return fid


def emit_free_vote_reallocate(fb, b, cx, helpers, fac, st, lm, arr, np_, obj):
    """Reallocate unused standing `CouncilVote`s onto winnable choices at 0 extra Influence (cached HL helper)."""
    fid = _get_realloc_fn(cx, helpers)
    fb.op('CallN', dst=fb.reg(cx.t('void')), fun=fid, args=[0, fac, st, lm, arr, np_, obj])
