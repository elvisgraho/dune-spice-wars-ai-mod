"""Solari upkeep bloat guard, Solari-safe demolition pickers, and 2nd-Spice Annex priority helpers.

Standalone cached HL helpers called from `rules/econ.py`, `rules/build.py`, and `rules/annex/scoring.py`
to keep those modules well within the 1,300-line rule-size limit and `CHAIN_BUDGET`.
"""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403
from rules.common import _annex_cost, _global_map, _log_ev, _ratio, _uid
from rules.quirks import get_mb_adj_hops

SILO_SOL_STRESS = 25.0      # net Solari/day below which excess SpiceSilos are hard-vetoed & upkeep bloat is curbed
SILO_EXCESS_PEN = 60.0      # score penalty on excess SpiceSilos (silos >= max(1, 2 * refs)) when Solari >= 25
RH_STRESS_CAP = 4           # ResearchHub count at/above which Solari-stressed factions penalize extra ResearchHubs
RH_STRESS_PEN = 50.0        # ResearchHub penalty when soln < 25 & count >= 4
RH_NEG_PEN = 80.0           # ResearchHub penalty when soln < 0 & count >= 4 (hard veto at count >= 5)
MON_STRESS_CAP = 2          # MonitoringStation count at/above which Solari-stressed factions curb extra builds
MON_STRESS_PEN = 45.0       # MonitoringStation penalty when soln < 25 & count >= 2 (hard veto when soln < 0)
MKT_STRESS_BONUS = 25.0     # Marketplace boost when soln < 25
MKT_NEG_BONUS = 40.0        # Marketplace boost when soln < 0
INV_STRESS_BONUS = 20.0     # realized-synergy InvestmentOffice boost when soln < 25
REF_STRESS_BONUS = 25.0     # Refinery boost when soln < 25
DEM_SOL_PROTECT = 30.0      # net Solari/day below which wdem/sdem avoid Marketplace if any non-Solari building exists
TURRET_SOL_FLOOR = 100.0    # min net Solari/day for static map-exposure MissileBattery / tdem (matches build.py)
TURRET_WATER_FLOOR = 10.0   # min net Water/day for static map-exposure MissileBattery / tdem (prevents Water crash)
WAT_STRESS = 10.0           # net Water/day below which non-essential water-draining fillers are penalized
WAT_CRIT = 6.0              # net Water/day below which excess (>= 2) water-draining fillers are hard-vetoed
WAT_FILLER_PEN = 60.0       # score penalty on water-draining fillers when watn < WAT_STRESS
WAT_MKT_SOL_EXEMPT = 20.0   # net Solari/day below which Marketplace is exempt from water-stress penalty
WAT_FILLERS = (
    'MonitoringStation', 'CraftsWorkshop', 'PlascreteFactory', 'ResearchHub',
    'MilitaryBase', 'RecruitmentOffice', 'Marketplace',
)

WDEM_FILLERS_NORM = (
    'MonitoringStation', 'Marketplace', 'PlascreteFactory', 'DataCenter',
    'RecruitmentOffice', 'CraftsWorkshop',
)
WDEM_FILLERS_STRESS = (
    'MonitoringStation', 'PlascreteFactory', 'DataCenter', 'RecruitmentOffice',
    'ResearchHub', 'MilitaryBase', 'SpiceSilos', 'CraftsWorkshop', 'Marketplace',
)
SDEM_FILLERS_STRESS = (
    'MonitoringStation', 'DataCenter', 'PlascreteFactory', 'ResearchHub',
    'MilitaryBase', 'RecruitmentOffice', 'SpiceSilos', 'Marketplace',
)

SPICE2_MIN_VILS = 2         # min owned villages before strong 2nd-Spice Annex priority activates
SPICE2_MAX_COST = 300.0     # max cost for affordable 2nd-Spice boost
SPICE2_HOLD_MAX_COST = 220.0  # max cost for saving Authority toward an unaffordable neutral 2nd Spice village


def _nan_f(fb, b, cx):
    r = fb.reg(cx.t('f64'))
    z = b.const('f64', 0)
    fb.op('SDiv', dst=r, a=z, b=z)
    return r


def _call_nulls(fb, cx, name, args):
    fn = cx.fn(name)
    ft = cx.code.types[fn.type.value].definition
    nulls = [fb.reg(a.value) for a in ft.args[len(args):]]
    for r_ in nulls:
        fb.op('Null', dst=r_)
    out = fb.reg(ft.ret.value)
    fb.op('CallN', dst=out, fun=fn.findex.value, args=list(args) + nulls)
    return out


def get_upkeep_guard_helper(cx, helpers, new_ids):
    """Cached `(ent.Faction, ent.Structure, String, f64) -> f64` called after `qscore_fn` in `econ.py`:
    - Caps/penalizes extra `SpiceSilos` relative to owned `Refinery` count (or `numSpiceVillages` for `SPICE_ANY`):
      hard-veto (`NaN`) at `silos >= cap + 1` or (`silos >= cap` & `soln < 25`), else `-60` at `silos >= cap` where
      `cap = max(1, eff * 2)`.
    - When `soln < 25`, penalizes `ResearchHub` (`count >= 4`, veto at `soln < 0 & count >= 5`) and
      `MonitoringStation` (`count >= 2`, veto at `soln < 0`) while boosting `Marketplace`, `InvestmentOffice`,
      and `Refinery`."""
    fid = helpers.get('_upkeep_guard')
    if fid is not None:
        return fid
    i32, f64 = cx.t('i32'), cx.t('f64')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure'), cx.t('String'), f64], f64)
    b = B(fb)
    fac, s, ks, sc = 0, 1, 2, 3
    res = fb.reg(f64)
    fb.op('Mov', dst=res, src=sc)
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=ks, offset='end')
    zi, i1, i2 = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2)
    soln = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    stress = b.const('f64', SILO_SOL_STRESS)
    zero = b.const('f64', 0)

    # 1) SpiceSilos cap relative to owned Refineries (or numSpiceVillages for SPICE_ANY)
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('SpiceSilos'))), b=zi, offset='chk_sol')
    silos = _call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [fac, fb.string('SpiceSilos')])
    eff = fb.reg(i32)
    fb.op('Mov', dst=eff, src=zi)
    fk = b.field(fac, 'kind')
    fb.op('JNull', reg=fk, offset='silo_ref')
    for sp_nm in SPICE_ANY:
        fb.op('JEq', a=b.call('String.__compare', fk, fb.dyn(fb.string(sp_nm))), b=zi, offset='silo_sp')
    fb.label('silo_ref')
    fb.op('Mov', dst=eff, src=_call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [fac, fb.string('Refinery')]))
    fb.op('JAlways', offset='silo_cap')
    fb.label('silo_sp')
    nsd = fb.get(fac, 'cacheData', 'numSpiceVillages')
    fb.op('JNull', reg=nsd, offset='silo_cap')
    fb.op('SafeCast', dst=eff, src=nsd)
    fb.label('silo_cap')
    cap = fb.reg(i32)
    fb.op('Mul', dst=cap, a=eff, b=i2)
    fb.op('JSGte', a=cap, b=i1, offset='silo_c1')
    fb.op('Mov', dst=cap, src=i1)
    fb.label('silo_c1')
    fb.op('JSLt', a=silos, b=cap, offset='end')
    cap1 = fb.reg(i32)
    fb.op('Add', dst=cap1, a=cap, b=i1)
    fb.op('JSGte', a=silos, b=cap1, offset='veto')
    fb.op('JSLt', a=soln, b=stress, offset='veto')
    fb.op('Sub', dst=res, a=res, b=b.const('f64', SILO_EXCESS_PEN))
    fb.op('JAlways', offset='end')

    # 2) Solari-stressed upkeep bloat curb (soln < 25)
    fb.label('chk_sol')
    fb.op('JSGte', a=soln, b=stress, offset='chk_wat')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('ResearchHub'))), b=zi, offset='chk_mon')
    rhc = _call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [fac, fb.string('ResearchHub')])
    fb.op('JSLt', a=rhc, b=b.const('i32', RH_STRESS_CAP), offset='chk_wat')
    fb.op('JSGte', a=soln, b=zero, offset='rh_pen')
    fb.op('JSGte', a=rhc, b=b.const('i32', RH_STRESS_CAP + 1), offset='veto')
    fb.op('Sub', dst=res, a=res, b=b.const('f64', RH_NEG_PEN))
    fb.op('JAlways', offset='chk_wat')
    fb.label('rh_pen')
    fb.op('Sub', dst=res, a=res, b=b.const('f64', RH_STRESS_PEN))
    fb.op('JAlways', offset='chk_wat')

    fb.label('chk_mon')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('MonitoringStation'))), b=zi, offset='chk_mkt')
    mnc = _call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [fac, fb.string('MonitoringStation')])
    fb.op('JSLt', a=mnc, b=b.const('i32', MON_STRESS_CAP), offset='chk_wat')
    fb.op('JSLt', a=soln, b=zero, offset='veto')
    fb.op('Sub', dst=res, a=res, b=b.const('f64', MON_STRESS_PEN))
    fb.op('JAlways', offset='chk_wat')

    fb.label('chk_mkt')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Marketplace'))), b=zi, offset='chk_inv')
    fb.op('JSLt', a=soln, b=zero, offset='mkt_neg')
    fb.op('Add', dst=res, a=res, b=b.const('f64', MKT_STRESS_BONUS))
    fb.op('JAlways', offset='chk_wat')
    fb.label('mkt_neg')
    fb.op('Add', dst=res, a=res, b=b.const('f64', MKT_NEG_BONUS))
    fb.op('JAlways', offset='chk_wat')

    fb.label('chk_inv')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('InvestmentOffice'))), b=zi, offset='chk_ref')
    fb.op('Add', dst=res, a=res, b=b.const('f64', INV_STRESS_BONUS))
    fb.op('JAlways', offset='chk_wat')

    fb.label('chk_ref')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Refinery'))), b=zi, offset='chk_wat')
    fb.op('Add', dst=res, a=res, b=b.const('f64', REF_STRESS_BONUS))
    fb.op('JAlways', offset='end')

    # 3) Water-floor guard (watn < 10): penalize non-essential water-draining fillers (-60; veto at watn < 6 & n >= 2)
    fb.label('chk_wat')
    watn = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER))
    fb.op('JSGte', a=watn, b=b.const('f64', WAT_STRESS), offset='end')
    wcrit = b.const('f64', WAT_CRIT)
    wpen = b.const('f64', WAT_FILLER_PEN)
    for wkind in WAT_FILLERS:
        nx = _uid('wf')
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(wkind))), b=zi, offset=nx)
        if wkind == 'Marketplace':
            fb.op('JSLt', a=soln, b=b.const('f64', WAT_MKT_SOL_EXEMPT), offset='end')
        wc = _call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [fac, fb.string(wkind)])
        if wkind == 'PlascreteFactory':
            fb.op('JSLt', a=wc, b=i2, offset='end')
        w_pen_lbl = _uid('wfp')
        fb.op('JSGte', a=watn, b=wcrit, offset=w_pen_lbl)
        fb.op('JSGte', a=wc, b=i2, offset='veto')
        fb.label(w_pen_lbl)
        fb.op('Sub', dst=res, a=res, b=wpen)
        fb.op('JAlways', offset='end')
        fb.label(nx)
    fb.op('JAlways', offset='end')

    fb.label('veto')
    fb.op('Mov', dst=res, src=_nan_f(fb, b, cx))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_upkeep_guard'] = fid
    return fid


def get_turret_econ_ok_helper(cx, helpers, new_ids):
    """Cached `(ent.Faction) -> bool`: True when `soln >= TURRET_SOL_FLOOR` (100) AND `watn >= TURRET_WATER_FLOOR`
    (10.0) so static map-exposure `MissileBattery` pushes / `tdem` demolitions never crash net Water below 10."""
    fid = helpers.get('_turret_econ_ok')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', 0, b.const('i32', RES_SOLARI)),
          b=b.const('f64', TURRET_SOL_FLOOR), offset='end')
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', 0, b.const('i32', RES_WATER)),
          b=b.const('f64', TURRET_WATER_FLOOR), offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_turret_econ_ok'] = fid
    return fid


def get_demolish_victim_helper(cx, helpers, new_ids):
    """Cached `(ent.Faction, logic.Upgrades) -> String`: first demolishable building kind on `up` for `sdem`
    (`build.py`), protecting `Marketplace` when `soln < 30` whenever any non-Solari building exists."""
    fid = helpers.get('_sdem_victim')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('logic.Upgrades')], cx.t('String'))
    b = B(fb)
    out = fb.reg(cx.t('String'))
    fb.op('Null', dst=out)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    gk = cx.fn('logic.Upgrades.getKind')
    gkn = [fb.reg(t_) for t_ in [a.value for a in cx.code.types[gk.type.value].definition.args][2:]]
    for r_ in gkn:
        fb.op('Null', dst=r_)
    ku = fb.reg(cx.code.types[gk.type.value].definition.ret.value)
    soln = b.call('ent.Faction.getCachedResNetProd', 0, b.const('i32', RES_SOLARI))
    fb.op('JSLt', a=soln, b=b.const('f64', DEM_SOL_PROTECT), offset='stress')
    for kind in TURRET_DEMOLISH:
        nx = _uid('sdn')
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[1, fb.string(kind)] + gkn)
        fb.op('JNull', reg=ku, offset=nx)
        fb.op('Mov', dst=out, src=fb.string(kind))
        fb.op('JAlways', offset='end')
        fb.label(nx)
    fb.op('JAlways', offset='end')
    fb.label('stress')
    for kind in SDEM_FILLERS_STRESS:
        nx = _uid('sds')
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[1, fb.string(kind)] + gkn)
        fb.op('JNull', reg=ku, offset=nx)
        fb.op('Mov', dst=out, src=fb.string(kind))
        fb.op('JAlways', offset='end')
        fb.label(nx)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=out)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_sdem_victim'] = fid
    return fid


def _get_wdem_rank_helper(cx, helpers, new_ids):
    """Cached `(ent.Structure, ent.Zone, logic.Upgrades, bool) -> i32`: lowest victim priority index on `up`
    under `WDEM_FILLERS_STRESS` (when `sol_stress` is True, protecting `Marketplace` until last) or
    `WDEM_FILLERS_NORM`, skipping Special-Region `CraftsWorkshop` and quirk-protected `PlascreteFactory`.
    Returns `99` if no victim exists."""
    fid = helpers.get('_wdem_rank')
    if fid is not None:
        return fid
    from rules.wdem import _is_pc_protected, _is_special_zone
    i32 = cx.t('i32')
    fb = FB(cx, [cx.t('ent.Structure'), cx.t('ent.Zone'), cx.t('logic.Upgrades'), cx.t('bool')], i32)
    b = B(fb)
    res = fb.reg(i32)
    fb.op('Mov', dst=res, src=b.const('i32', 99))
    guard = fb.try_()
    for r_ in (0, 2):
        fb.op('JNull', reg=r_, offset='end')
    spec = _is_special_zone(fb, b, cx, 1)
    pcp = _is_pc_protected(fb, b, cx, 0, 2)
    gk = cx.fn('logic.Upgrades.getKind')
    gkn = [fb.reg(t_) for t_ in [a.value for a in cx.code.types[gk.type.value].definition.args][2:]]
    for r_ in gkn:
        fb.op('Null', dst=r_)
    ku = fb.reg(cx.code.types[gk.type.value].definition.ret.value)
    fb.op('JTrue', cond=3, offset='stress')
    for idx, nm in enumerate(WDEM_FILLERS_NORM):
        nx = _uid('wrn')
        if nm == 'CraftsWorkshop':
            fb.op('JTrue', cond=spec, offset=nx)
        elif nm == 'PlascreteFactory':
            fb.op('JTrue', cond=pcp, offset=nx)
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[2, fb.string(nm)] + gkn)
        fb.op('JNull', reg=ku, offset=nx)
        fb.op('Mov', dst=res, src=b.const('i32', idx))
        fb.op('JAlways', offset='end')
        fb.label(nx)
    fb.op('JAlways', offset='end')
    fb.label('stress')
    for idx, nm in enumerate(WDEM_FILLERS_STRESS):
        nx = _uid('wrs')
        if nm == 'CraftsWorkshop':
            fb.op('JTrue', cond=spec, offset=nx)
        elif nm == 'PlascreteFactory':
            fb.op('JTrue', cond=pcp, offset=nx)
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[2, fb.string(nm)] + gkn)
        fb.op('JNull', reg=ku, offset=nx)
        fb.op('Mov', dst=res, src=b.const('i32', idx))
        fb.op('JAlways', offset='end')
        fb.label(nx)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_wdem_rank'] = fid
    return fid


def get_wdem_solari_safe_helper(cx, helpers, new_ids):
    """Solari-aware `wdem` helper `(Faction, Structure, Entity, Upgrades, String, f64) -> bool`:
    identical to `rules.wdem.get_wdem_helper` except when `soln < 30` (`DEM_SOL_PROTECT`), `Marketplace` is ranked
    LAST behind `MonitoringStation`, unprotected `PlascreteFactory`, `DataCenter`, `RecruitmentOffice`,
    `ResearchHub`, `MilitaryBase`, `SpiceSilos`, and non-Special `CraftsWorkshop` (both within a village and
    across equal-wind villages)."""
    fid = helpers.get('_wdem_safe')
    if fid is not None:
        return fid
    from rules.wdem import (
        WATER_PRIO, WDEM_COOLDOWN, WDEM_PHASE1_EXEMPT, WDEM_RES_T, WDEM_WATER_CLEAR, WDEM_WATER_MAX,
        _skip_fresh_res, _skip_unref_spice,
    )
    mb_adj_fn = get_mb_adj_hops(cx, helpers, new_ids)
    rank_fn = _get_wdem_rank_helper(cx, helpers, new_ids)
    i32, f64, b_t = cx.t('i32'), cx.t('f64'), cx.t('bool')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure'), cx.t('ent.Entity'),
                 cx.t('logic.Upgrades'), cx.t('String'), f64], b_t)
    b = B(fb)
    fac, s, se, up, ks, t = 0, 1, 2, 3, 4, 5
    res = fb.reg(b_t)
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()

    zi, i1, i2 = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2)
    for r_ in (fac, s, se, up, ks):
        fb.op('JNull', reg=r_, offset='done')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset='done')
    sk = b.field(s, 'kind')
    fb.op('JNull', reg=sk, offset='done')
    for vk_nm in ('Village', 'VillageFortified'):
        fb.op('JEq', a=b.call('String.__compare', sk, fb.dyn(fb.string(vk_nm))), b=zi, offset='vil')
    fb.op('JAlways', offset='done')
    fb.label('vil')

    is_wk = fb.reg(b_t)
    fb.op('Bool', dst=is_wk, value=False)
    for wk_nm in ('DewCollector', 'WindTrap'):
        nx_w = _uid('wdk')
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(wk_nm))), b=zi, offset=nx_w)
        fb.op('Bool', dst=is_wk, value=True)
        fb.label(nx_w)
    wn = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER))
    slots = b.call('ent.Structure.getEmptyOutpostSlots', s)

    gkc = cx.fn('logic.Upgrades.getKindCount')
    nref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=nref)
    ca = cx.fn('logic.Upgrades.checkAddUpgrade')
    cat = [a.value for a in cx.code.types[ca.type.value].definition.args]
    cret = cx.code.types[ca.type.value].definition.ret.value
    rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[cret].definition.constructs]
    dval = fb.reg(i32)
    fb.op('Mov', dst=dval, src=zi)
    dref = fb.reg(cat[2])
    fb.op('Ref', dst=dref, src=dval)
    cnul = [fb.reg(t_) for t_ in cat[3:]]
    for r_ in cnul:
        fb.op('Null', dst=r_)
    rr, ri = fb.reg(cret), fb.reg(i32)
    same_i = b.const('i32', rnames.index('SameConstructionInProgress'))
    full_i = b.const('i32', rnames.index('VillageUpgradesLimitReached'))

    # Phase 1: protect active wdemr slot reservation on se
    wdemr = _global_map(fb, b, cx, 'wdemr')
    wdemc = _global_map(fb, b, cx, 'wdemc')
    wrv = b.call('haxe.ds.ObjectMap.get', wdemr, fb.dyn(se))
    fb.op('JNull', reg=wrv, offset='trig')
    el = fb.reg(f64)
    fb.op('SafeCast', dst=el, src=wrv)
    fb.op('Sub', dst=el, a=t, b=el)
    fb.op('JSGt', a=el, b=b.const('f64', WDEM_RES_T), offset='exp')
    fb.op('JSLt', a=el, b=b.const('f64', 0), offset='exp')
    fb.op('JSGte', a=wn, b=b.const('f64', WDEM_WATER_CLEAR), offset='clr')
    tgt_f, wcnt_f = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=tgt_f, src=b.const('f64', 1))
    wcv = b.call('haxe.ds.ObjectMap.get', wdemc, fb.dyn(se))
    fb.op('JNull', reg=wcv, offset='p1cnt')
    fb.op('SafeCast', dst=tgt_f, src=wcv)
    fb.label('p1cnt')
    wcnt, wcur = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=wcnt, src=zi)
    for wk_chk in ('DewCollector', 'WindTrap'):
        wk_s = fb.string(wk_chk)
        fb.op('Call3', dst=wcur, fun=gkc.findex.value, arg0=up, arg1=wk_s, arg2=nref)
        fb.op('Add', dst=wcnt, a=wcnt, b=wcur)
        fb.op('Mov', dst=dval, src=zi)
        fb.op('CallN', dst=rr, fun=ca.findex.value, args=[up, wk_s, dref] + cnul)
        fb.op('EnumIndex', dst=ri, value=rr)
        fb.op('JEq', a=ri, b=same_i, offset='clr')
    fb.op('ToSFloat', dst=wcnt_f, src=wcnt)
    fb.op('JSGte', a=wcnt_f, b=tgt_f, offset='clr')
    fb.op('JAlways', offset='rkeep')
    fb.label('exp')
    b.call('haxe.ds.ObjectMap.remove', wdemr, fb.dyn(se))
    b.call('haxe.ds.ObjectMap.remove', wdemc, fb.dyn(se))
    fb.op('JAlways', offset='trig')
    fb.label('clr')
    b.call('haxe.ds.ObjectMap.remove', wdemr, fb.dyn(se))
    b.call('haxe.ds.ObjectMap.remove', wdemc, fb.dyn(se))
    fb.op('JAlways', offset='done')
    fb.label('rkeep')
    for ex_k in WDEM_PHASE1_EXEMPT:
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(ex_k))), b=zi, offset='done')
    fb.op('JFalse', cond=is_wk, offset='rnan')
    fb.op('JSGt', a=slots, b=zi, offset='done')
    fb.label('rnan')
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='done')

    # Phase 2: trigger demolition on best full village when net Water < WDEM_WATER_MAX
    fb.label('trig')
    fb.op('JFalse', cond=is_wk, offset='done')
    fb.op('JSGte', a=wn, b=b.const('f64', WDEM_WATER_MAX), offset='done')
    fb.op('JSGt', a=slots, b=zi, offset='done')
    bks.own_base_siege(fb, b, cx, fac, 'done')
    fb.op('JTrue', cond=b.call('ent.Structure.isFighting', s), offset='done')
    wdemt = _global_map(fb, b, cx, 'wdemt')
    wtv = b.call('haxe.ds.ObjectMap.get', wdemt, fb.dyn(fac))
    fb.op('JNull', reg=wtv, offset='cdok')
    wdt = fb.reg(f64)
    fb.op('SafeCast', dst=wdt, src=wtv)
    fb.op('Sub', dst=wdt, a=t, b=wdt)
    fb.op('JSLt', a=wdt, b=b.const('f64', 0), offset='cdok')
    fb.op('JSLt', a=wdt, b=b.const('f64', WDEM_COOLDOWN), offset='done')
    fb.label('cdok')
    _skip_fresh_res(fb, b, cx, se, t, 'done')
    sz = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=sz, offset='done')
    sw = fb.reg(f64)
    swf = b.field(sz, 'windForce')
    fb.op('ToSFloat' if fb.regs[swf] != f64 else 'Mov', dst=sw, src=swf)
    fb.op('JSLt', a=sw, b=b.const('f64', 1), offset='done')

    is_cor, is_spice_any = fb.reg(b_t), fb.reg(b_t)
    fb.op('Bool', dst=is_cor, value=False)
    fb.op('Bool', dst=is_spice_any, value=False)
    fk = fb.get(fac, 'kind')
    fb.op('JNull', reg=fk, offset='fkd')
    fks = b.cast(fk, 'String')
    fb.op('JNotEq', a=b.call('String.__compare', fks, fb.dyn(fb.string('Corrino'))), b=zi, offset='fks')
    fb.op('Bool', dst=is_cor, value=True)
    fb.label('fks')
    for sp_nm in SPICE_ANY:
        nx_sp = _uid('wspn')
        fb.op('JNotEq', a=b.call('String.__compare', fks, fb.dyn(fb.string(sp_nm))), b=zi, offset=nx_sp)
        fb.op('Bool', dst=is_spice_any, value=True)
        fb.label(nx_sp)
    fb.label('fkd')
    ref_k = fb.string('Refinery')
    _skip_unref_spice(fb, b, cx, is_spice_any, sz, up, gkc, nref, ref_k, 'done')

    fb.op('Mov', dst=dval, src=zi)
    fb.op('CallN', dst=rr, fun=ca.findex.value, args=[up, ks, dref] + cnul)
    fb.op('EnumIndex', dst=ri, value=rr)
    fb.op('JNotEq', a=ri, b=full_i, offset='done')

    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset='done')
    gc = cx.fn('logic.Upgrades.getCost')
    gcn = [fb.reg(t_) for t_ in [a.value for a in cx.code.types[gc.type.value].definition.args][2:]]
    for r_ in gcn:
        fb.op('Null', dst=r_)
    cost = fb.reg(cx.code.types[gc.type.value].definition.ret.value)
    fb.op('CallN', dst=cost, fun=gc.findex.value, args=[up, ks] + gcn)
    fb.op('JNull', reg=cost, offset='done')
    miss = b.call('logic.ai.AIController.getMissingResources', ctl, cost, fb.dyn(b.const('i32', WATER_PRIO)))
    fb.op('JNull', reg=miss, offset='afok')
    fb.op('JSGt', a=b.field(miss, 'length'), b=zi, offset='done')
    fb.label('afok')

    sol_stress = fb.reg(b_t)
    fb.op('Bool', dst=sol_stress, value=False)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', DEM_SOL_PROTECT), offset='sol_ok')
    fb.op('Bool', dst=sol_stress, value=True)
    fb.label('sol_ok')

    vidx = fb.reg(i32)
    fb.op('Call4', dst=vidx, fun=rank_fn, arg0=s, arg1=sz, arg2=up, arg3=sol_stress)
    fb.op('JSGte', a=vidx, b=b.const('i32', 99), offset='done')

    # Resolve victim kind name and uid on s from (sol_stress, vidx)
    vk = fb.reg(cx.t('String'))
    fb.op('Null', dst=vk)
    fb.op('JTrue', cond=sol_stress, offset='vk_str')
    for idx, nm in enumerate(WDEM_FILLERS_NORM):
        nx = _uid('vkn')
        fb.op('JNotEq', a=vidx, b=b.const('i32', idx), offset=nx)
        fb.op('Mov', dst=vk, src=fb.string(nm))
        fb.op('JAlways', offset='vk_got')
        fb.label(nx)
    fb.op('JAlways', offset='done')
    fb.label('vk_str')
    for idx, nm in enumerate(WDEM_FILLERS_STRESS):
        nx = _uid('vks')
        fb.op('JNotEq', a=vidx, b=b.const('i32', idx), offset=nx)
        fb.op('Mov', dst=vk, src=fb.string(nm))
        fb.op('JAlways', offset='vk_got')
        fb.label(nx)
    fb.op('JAlways', offset='done')
    fb.label('vk_got')
    gk = cx.fn('logic.Upgrades.getKind')
    gkn = [fb.reg(t_) for t_ in [a.value for a in cx.code.types[gk.type.value].definition.args][2:]]
    for r_ in gkn:
        fb.op('Null', dst=r_)
    ku = fb.reg(cx.code.types[gk.type.value].definition.ret.value)
    fb.op('CallN', dst=ku, fun=gk.findex.value, args=[up, vk] + gkn)
    fb.op('JNull', reg=ku, offset='done')
    vuid = fb.reg(i32)
    fb.op('SafeCast', dst=vuid, src=fb.get(ku, 'uid'))

    # Determine s's eligibility tier: tier 2 = 0 copies; tier 1 = Corrino 1-hop with 1 copy & wind >= 3
    sn = fb.reg(i32)
    fb.op('Call3', dst=sn, fun=gkc.findex.value, arg0=up, arg1=ks, arg2=nref)
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    stier = fb.reg(i32)
    fb.op('Mov', dst=stier, src=i2)
    fb.op('JEq', a=sn, b=zi, offset='tok')
    fb.op('JNotEq', a=sn, b=i1, offset='done')
    fb.op('JFalse', cond=is_cor, offset='done')
    fb.op('JSLt', a=sw, b=b.const('f64', 3), offset='done')
    shops = fb.reg(i32)
    fb.op('Call3', dst=shops, fun=gdb.findex.value, arg0=sz, arg1=fac, arg2=gnull)
    fb.op('Call3', dst=shops, fun=mb_adj_fn, arg0=fac, arg1=sz, arg2=shops)
    fb.op('JNotEq', a=shops, b=i1, offset='done')
    fb.op('Mov', dst=stier, src=i1)
    fb.label('tok')

    # Empire-wide scan: abort if any eligible village is open/building ks, or beats s on (tier, wind, -vidx)
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset='done')
    li, stn, stri, stier2, sthops, max_vi, vidx2 = (fb.reg(i32) for _ in range(7))
    ste = fb.reg(cx.t('ent.Entity'))
    stw = fb.reg(f64)
    fb.op('Mov', dst=li, src=zi)
    b.loop_head('lp')
    fb.op('JSGte', a=li, b=b.field(ss, 'length'), offset='ldone')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, li), 'ent.Structure')
    fb.op('Incr', dst=li)
    fb.op('JNull', reg=st, offset='lp')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', st), offset='lp')
    stk = b.field(st, 'kind')
    fb.op('JNull', reg=stk, offset='lp')
    for vk_nm2 in ('Village', 'VillageFortified'):
        fb.op('JEq', a=b.call('String.__compare', stk, fb.dyn(fb.string(vk_nm2))), b=zi, offset='sv')
    fb.op('JAlways', offset='lp')
    fb.label('sv')
    stup = b.field(st, 'upgrades')
    fb.op('JNull', reg=stup, offset='lp')
    fb.op('Call3', dst=stn, fun=gkc.findex.value, arg0=stup, arg1=ks, arg2=nref)
    fb.op('JSLt', a=stn, b=i2, offset='nd')
    fb.op('JEq', a=stier, b=i1, offset='done')
    fb.label('nd')
    fb.op('Mov', dst=dval, src=zi)
    fb.op('CallN', dst=rr, fun=ca.findex.value, args=[stup, ks, dref] + cnul)
    fb.op('EnumIndex', dst=stri, value=rr)
    fb.op('JEq', a=stri, b=same_i, offset='done')
    fb.op('Mov', dst=ste, src=st)
    stz = b.call('ent.Entity.get_zone', ste)
    _skip_unref_spice(fb, b, cx, is_spice_any, stz, stup, gkc, nref, ref_k, 'lp')
    _skip_fresh_res(fb, b, cx, ste, t, 'lp')
    for opn_nm in ('Success', 'MissingResources') + TRANSIENT:
        fb.op('JEq', a=stri, b=b.const('i32', rnames.index(opn_nm)), offset='done')
    for bsy_nm in ('ConstructionInProgress', 'UpgradeInProgress'):
        nx_b = _uid('wdb')
        fb.op('JNotEq', a=stri, b=b.const('i32', rnames.index(bsy_nm)), offset=nx_b)
        fb.op('JNotEq', a=stn, b=zi, offset=nx_b)
        fb.op('JSGt', a=b.call('ent.Structure.getEmptyOutpostSlots', st), b=zi, offset='done')
        fb.label(nx_b)
    fb.op('JEq', a=st, b=s, offset='lp')
    fb.op('JNotEq', a=stri, b=full_i, offset='lp')
    fb.op('JTrue', cond=b.call('ent.Structure.isFighting', st), offset='lp')
    fb.op('JNull', reg=stz, offset='lp')
    stwf = b.field(stz, 'windForce')
    fb.op('ToSFloat' if fb.regs[stwf] != f64 else 'Mov', dst=stw, src=stwf)
    fb.op('JSLt', a=stw, b=b.const('f64', 1), offset='lp')
    fb.op('Mov', dst=stier2, src=i2)
    fb.op('JEq', a=stn, b=zi, offset='t2')
    fb.op('JNotEq', a=stn, b=i1, offset='lp')
    fb.op('JFalse', cond=is_cor, offset='lp')
    fb.op('JSLt', a=stw, b=b.const('f64', 3), offset='lp')
    fb.op('Call3', dst=sthops, fun=gdb.findex.value, arg0=stz, arg1=fac, arg2=gnull)
    fb.op('Call3', dst=sthops, fun=mb_adj_fn, arg0=fac, arg1=stz, arg2=sthops)
    fb.op('JNotEq', a=sthops, b=i1, offset='lp')
    fb.op('Mov', dst=stier2, src=i1)
    fb.label('t2')
    fb.op('JSLt', a=stier2, b=stier, offset='lp')
    fb.op('Mov', dst=max_vi, src=b.const('i32', 99))
    fb.op('JSGt', a=stier2, b=stier, offset='cf')
    fb.op('JSLt', a=stw, b=sw, offset='lp')
    fb.op('JSGt', a=stw, b=sw, offset='cf')
    fb.op('Mov', dst=max_vi, src=vidx)
    fb.label('cf')
    fb.op('JSLte', a=max_vi, b=zi, offset='lp')
    fb.op('Call4', dst=vidx2, fun=rank_fn, arg0=st, arg1=stz, arg2=stup, arg3=sol_stress)
    fb.op('JSLt', a=vidx2, b=max_vi, offset='done')
    fb.op('JAlways', offset='lp')

    fb.label('ldone')
    rm = cx.fn('logic.Upgrades.removeUpgrade')
    rmt = [a.value for a in cx.code.types[rm.type.value].definition.args]
    rmret = cx.code.types[rm.type.value].definition.ret.value
    rmnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[rmret].definition.constructs]
    inst = fb.reg(rmt[2])
    fb.op('Null', dst=inst)
    rr2, ri2 = fb.reg(rmret), fb.reg(i32)
    fb.op('CallN', dst=rr2, fun=rm.findex.value, args=[up, vuid, inst])
    fb.op('EnumIndex', dst=ri2, value=rr2)
    fb.op('JNotEq', a=ri2, b=b.const('i32', rmnames.index('Success')), offset='done')
    tgt_i = fb.reg(i32)
    fb.op('Add', dst=tgt_i, a=sn, b=i1)
    fb.op('ToSFloat', dst=tgt_f, src=tgt_i)
    b.call('haxe.ds.ObjectMap.set', wdemr, fb.dyn(se), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', wdemc, fb.dyn(se), fb.dyn(tgt_f))
    b.call('haxe.ds.ObjectMap.set', wdemt, fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'wct'), fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'wdem', [('f', fb.get(fac, 'kind')), ('s', se), ('k', vk), ('w', sw), ('wat', wn)])
    fb.op('Bool', dst=res, value=True)
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_wdem_safe'] = fid
    return fid


def get_spice2_pre_helper(cx, helpers, new_ids):
    """Cached `(ArrayObj, Faction, String, ObjectMap) -> ent.Entity`: before `_annex_value`, locate the best
    reachable neutral Spice candidate (`owner == null`, `hasSpice()`, `score > 0`) when a non-`SPICE_ANY` faction
    owns `<= 1` Spice village and `>= 2` villages. Prefers cheapest affordable (`cost <= au` & `<= SPICE2_MAX_COST`);
    else cheapest within `SPICE2_HOLD_MAX_COST` (220 Au)."""
    fid = helpers.get('_spice2_pre')
    if fid is not None:
        return fid
    orig = cx.fn('logic.ai.$HScoring.structures')
    ft = cx.code.types[orig.type.value].definition
    sargs = [a.value for a in ft.args]
    i32, f64 = cx.t('i32'), cx.t('f64')
    fb = FB(cx, [sargs[0], sargs[1], sargs[2], ft.ret.value], cx.t('ent.Entity'))
    b = B(fb)
    out = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=out)
    guard = fb.try_()
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    for r_ in (0, 1, 2, 3):
        fb.op('JNull', reg=r_, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=zi, offset='end')
    fk = b.field(1, 'kind')
    fb.op('JNull', reg=fk, offset='sp_ok')
    for sp_nm in SPICE_ANY:
        fb.op('JEq', a=b.call('String.__compare', fk, fb.dyn(fb.string(sp_nm))), b=zi, offset='end')
    fb.label('sp_ok')
    nsd = fb.get(1, 'cacheData', 'numSpiceVillages')
    fb.op('JNull', reg=nsd, offset='end')
    nsp = fb.reg(i32)
    fb.op('SafeCast', dst=nsp, src=nsd)
    fb.op('JSGt', a=nsp, b=b.const('i32', 1), offset='end')
    vils = b.call('ent.Faction.getVillages', 1)
    fb.op('JNull', reg=vils, offset='end')
    fb.op('JSLt', a=b.field(vils, 'length'), b=b.const('i32', SPICE2_MIN_VILS), offset='end')
    au = b.call('ent.Faction.getResource', 1, b.const('i32', RES_AUTHORITY))
    best_a, best_h = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=best_a)
    fb.op('Null', dst=best_h)
    ca_min, ch_min = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=ca_min, src=b.const('f64', SPICE2_MAX_COST + 0.01))
    fb.op('Mov', dst=ch_min, src=b.const('f64', SPICE2_HOLD_MAX_COST + 0.01))
    i, n = fb.reg(i32), b.field(0, 'length')
    se, sc, c = fb.reg(cx.t('ent.Entity')), fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('lp')
    fb.op('JSGte', a=i, b=n, offset='fin')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=st, offset='lp')
    fb.op('Mov', dst=se, src=st)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', se), offset='lp')
    sv = b.call('haxe.ds.ObjectMap.get', 3, fb.dyn(se))
    fb.op('JNull', reg=sv, offset='lp')
    fb.op('SafeCast', dst=sc, src=sv)
    fb.op('JSLte', a=sc, b=zero, offset='lp')
    z = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=z, offset='lp')
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', z), offset='lp')
    fb.op('Mov', dst=c, src=_annex_cost(fb, b, cx, st, 1))
    fb.op('JSLte', a=c, b=zero, offset='lp')
    fb.op('JSGt', a=c, b=au, offset='chk_h')
    fb.op('JSGte', a=c, b=ca_min, offset='lp')
    fb.op('Mov', dst=ca_min, src=c)
    fb.op('Mov', dst=best_a, src=se)
    fb.op('JAlways', offset='lp')
    fb.label('chk_h')
    fb.op('JSGte', a=c, b=ch_min, offset='lp')
    fb.op('Mov', dst=ch_min, src=c)
    fb.op('Mov', dst=best_h, src=se)
    fb.op('JAlways', offset='lp')
    fb.label('fin')
    fb.op('JNull', reg=best_a, offset='use_h')
    fb.op('Mov', dst=out, src=best_a)
    fb.op('JAlways', offset='end')
    fb.label('use_h')
    fb.op('Mov', dst=out, src=best_h)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=out)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_spice2_pre'] = fid
    return fid


def get_spice2_post_helper(cx, helpers, new_ids):
    """Cached `(ArrayObj, Faction, String, ObjectMap, ent.Entity) -> void`: after `_annex_value`, break the
    1-Refinery lock by strongly boosting an affordable neutral 2nd-Spice candidate (`sp2`) above all other targets,
    or holding Authority for a reachable neutral 2nd-Spice candidate (`cost <= 220`, `au_net > 0`) when no external
    goal, pressed village, or active level-2 foothold capture takes precedence."""
    fid = helpers.get('_spice2_post')
    if fid is not None:
        return fid
    orig = cx.fn('logic.ai.$HScoring.structures')
    ft = cx.code.types[orig.type.value].definition
    sargs = [a.value for a in ft.args]
    i32, f64 = cx.t('i32'), cx.t('f64')
    fb = FB(cx, [sargs[0], sargs[1], sargs[2], ft.ret.value, cx.t('ent.Entity')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    for r_ in (0, 1, 2, 3, 4):
        fb.op('JNull', reg=r_, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=zi, offset='end')
    # Never override an external capture goal (goalfx.rev > 0) or strat's pressed village (spv)
    fx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'goalfx'), fb.dyn(1))
    fb.op('JNull', reg=fx, offset='chk_spv')
    rev = fb.reg(i32)
    fb.op('DynGet', dst=rev, obj=fx, field=cx.s('rev'))
    fb.op('JSGt', a=rev, b=zi, offset='end')
    fb.label('chk_spv')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spv'), fb.dyn(1)), offset='end')

    # Find max positive score currently in scores map
    n = b.field(0, 'length')
    i = fb.reg(i32)
    se, sc, max_sc = fb.reg(cx.t('ent.Entity')), fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=max_sc, src=zero)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('mlp')
    fb.op('JSGte', a=i, b=n, offset='mdone')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=st, offset='mlp')
    fb.op('Mov', dst=se, src=st)
    sv = b.call('haxe.ds.ObjectMap.get', 3, fb.dyn(se))
    fb.op('JNull', reg=sv, offset='mlp')
    fb.op('SafeCast', dst=sc, src=sv)
    fb.op('JSLte', a=sc, b=max_sc, offset='mlp')
    fb.op('Mov', dst=max_sc, src=sc)
    fb.op('JAlways', offset='mlp')
    fb.label('mdone')

    sp2s = b.as_a(4, 'ent.Structure', 'end')
    cost = _annex_cost(fb, b, cx, sp2s, 1)
    fb.op('JSLte', a=cost, b=zero, offset='end')
    au = b.call('ent.Faction.getResource', 1, b.const('i32', RES_AUTHORITY))
    spv = b.call('haxe.ds.ObjectMap.get', 3, fb.dyn(4))
    # A payable village removed by the army or ring filters cannot be restored as a savings target.
    fb.op('JSGt', a=cost, b=au, offset='hold')
    fb.op('JNull', reg=spv, offset='end')
    fb.op('SafeCast', dst=sc, src=spv)
    fb.op('JSLte', a=sc, b=zero, offset='end')
    # Branch 1: sp2 is affordable and survived valuation -> boost decisively to #1
    boost = fb.reg(f64)
    fb.op('Mul', dst=boost, a=max_sc, b=b.const('f64', 10.0))
    fb.op('Add', dst=boost, a=boost, b=b.const('f64', 500.0))
    b.call('haxe.ds.ObjectMap.set', 3, fb.dyn(4), fb.dyn(boost))
    fb.op('JAlways', offset='end')

    # Branch 2: sp2 is unaffordable (<= SPICE2_HOLD_MAX_COST) with positive Authority income -> hold Authority for it
    fb.label('hold')
    fb.op('JSGt', a=cost, b=b.const('f64', SPICE2_HOLD_MAX_COST), offset='end')
    fb.op('JSLte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_AUTHORITY)), b=zero, offset='end')
    # Do not block an active level-2 campaign foothold capture lacking reach
    bks.plan_level_below(fb, b, cx, 1, 2, 'hold_ok')
    bks.foot_reach(fb, b, cx, 1, 'chk_fan')
    fb.op('JAlways', offset='hold_ok')
    fb.label('chk_fan')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(1)),
          offset='end')
    fb.label('hold_ok')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'akrank'), fb.dyn(1)), offset='prune')
    # Annex-keep ranking pass: boost sp2 without pruning other candidates
    boost2 = fb.reg(f64)
    fb.op('Mul', dst=boost2, a=max_sc, b=b.const('f64', 10.0))
    fb.op('Add', dst=boost2, a=boost2, b=b.const('f64', 500.0))
    b.call('haxe.ds.ObjectMap.set', 3, fb.dyn(4), fb.dyn(boost2))
    fb.op('JAlways', offset='end')
    fb.label('prune')
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('plp')
    fb.op('JSGte', a=i, b=n, offset='pdone')
    st2 = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=st2, offset='plp')
    fb.op('Mov', dst=se, src=st2)
    fb.op('JEq', a=se, b=4, offset='plp')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', se), offset='plp')  # keep enemy targets
    z2 = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=z2, offset='pr_c')
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', z2), offset='plp')  # keep any other neutral Spice
    fb.label('pr_c')
    c2 = _annex_cost(fb, b, cx, st2, 1)
    fb.op('JSLte', a=c2, b=zero, offset='plp')  # keep free (cost 0) villages
    b.call('haxe.ds.ObjectMap.remove', 3, fb.dyn(se))
    fb.op('JAlways', offset='plp')
    fb.label('pdone')
    hsc = fb.reg(f64)
    fb.op('Mul', dst=hsc, a=max_sc, b=b.const('f64', 2.0))
    fb.op('JSGte', a=hsc, b=b.const('f64', 200.0), offset='hset')
    fb.op('Mov', dst=hsc, src=b.const('f64', 200.0))
    fb.label('hset')
    b.call('haxe.ds.ObjectMap.set', 3, fb.dyn(4), fb.dyn(hsc))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_spice2_post'] = fid
    return fid
