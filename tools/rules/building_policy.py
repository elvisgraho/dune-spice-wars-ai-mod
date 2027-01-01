"""Central CDB-validated declarative building policy table & shared bytecode emitters.

Single source of truth for building metadata and placement/keep/veto/demolition policies
consumed by `econ.py`, `mainrank.py`, `build.py`, `quirks.py`, `econ_guard.py`, and
`quirkscore.py`. Every declared building ID is validated against `game_rows('building', False)`
at import time so a game update or typo fails fast at build time.
"""
from dataclasses import dataclass

from rules.common import TRANSIENT, _global_map, _uid, game_rows
from rules.econ_util import _call_nulls
from rules.factions.common import is_faction
from rules.factions.harkonnen.economy import OFFICE
from rules.factions.profiles import SPICE_ANY


@dataclass(frozen=True)
class BuildingSpec:
    """Declarative policy row for a village / wonder / special building."""
    bid: str
    full_village_keep: bool = False       # exempt from generic full-village NaN skip (FULL_VILLAGE_KEEP)
    full_village_post_drop: bool = False  # dropped on full village after upstream swap/demolition
    dfuel_relax: bool = False             # relaxed wonder/front/centre rules for dfuel factions
    faction_boost: bool = False           # included in econ.FACTION_BUILD
    water_filler: bool = False            # penalized/vetoed under watn < WAT_STRESS (WAT_FILLERS)
    hardwork: bool = False                # high-output producer boosted by HardWorkers
    scholarly: bool = False               # boosted by Scholarly quirk
    water_producer: bool = False          # boosted by R_CrescentRidge (+100% Water prod)
    per_wind_water: bool = False          # DewCollector / WindTrap (per-wind water steering & wdem)


@dataclass(frozen=True)
class MainBaseSpec:
    """Declarative policy row for a `Main_*` building."""
    bid: str
    econ_horizon: bool = False            # 45-day reserve horizon (ECON_MAIN_KINDS)
    core_slot: bool = False               # exempt from _mb_slot_guard filler veto (MB_CORE_KINDS)
    low_filler: bool = False              # vetoed on last slot of <=6-slot base (MB_LOW_FILLERS)
    mix_exempt: str | None = None         # 'always' (Main_Bazaar) or 'gov_standing' (Main_Embassy)
    mil_cp: bool = False                  # CP-cap military main building (MIL_CP_KINDS)
    faction_boost: bool = False           # included in econ.FACTION_BUILD
    core_econ_prereq: bool = False        # satisfies Main_IntelAgency core-econ prereq
    vats_water_gate: bool = False         # Main_RecyclingVats* water gate
    gov_lane: bool = False                # boosted/relaxed when gov_lane == 1


# ---- declarative policy tables

VILLAGE_ECON_SPECS = (
    BuildingSpec('Refinery', full_village_keep=True, full_village_post_drop=True, hardwork=True),
    BuildingSpec('MissileBattery', full_village_keep=True),
    BuildingSpec('CraftsWorkshop', full_village_keep=True, full_village_post_drop=True, water_filler=True, scholarly=True),
    BuildingSpec('SpacingGuildBranch', full_village_keep=True, dfuel_relax=True),
    BuildingSpec('Airfield', full_village_keep=True, full_village_post_drop=True),
    BuildingSpec('WaterExtractor', full_village_keep=True, full_village_post_drop=True, hardwork=True, water_producer=True),
    BuildingSpec('FuelCellFactory', full_village_keep=True),
    BuildingSpec('NeuralNode'),
    BuildingSpec('PlascreteFactory', water_filler=True, hardwork=True),
    BuildingSpec('RecruitmentOffice', water_filler=True, hardwork=True),
    BuildingSpec('DewCollector', hardwork=True, water_producer=True, per_wind_water=True),
    BuildingSpec('WindTrap', hardwork=True, water_producer=True, per_wind_water=True),
    BuildingSpec('ProcessingPlant', hardwork=True),
    BuildingSpec('ResearchHub', water_filler=True, hardwork=True, scholarly=True),
    BuildingSpec('DataCenter', scholarly=True),
    BuildingSpec('ListeningPost', scholarly=True),
    BuildingSpec('MonitoringStation', water_filler=True),
    BuildingSpec('MilitaryBase', water_filler=True),
    BuildingSpec('Marketplace', water_filler=True),
    BuildingSpec('InvestmentOffice', faction_boost=True),
    BuildingSpec('SpiceSilos', faction_boost=True),
    BuildingSpec('MaintenanceCenter', faction_boost=True),
    BuildingSpec('AtreidesFremenEmbassy', faction_boost=True),
    BuildingSpec('SmugglingCenter', faction_boost=True),
    BuildingSpec(OFFICE, faction_boost=True),
)

MAIN_BASE_SPECS = (
    MainBaseSpec('Main_Command', core_slot=True),
    MainBaseSpec('Main_FusionPlant', core_slot=True),
    MainBaseSpec('Main_AdministrativeHall', econ_horizon=True, core_slot=True, faction_boost=True, core_econ_prereq=True),
    MainBaseSpec('Main_HarvesterWorks', econ_horizon=True, core_slot=True, faction_boost=True),
    MainBaseSpec('Main_ChoamBranch', econ_horizon=True, faction_boost=True),
    MainBaseSpec('Main_IntelAgency', econ_horizon=True, faction_boost=True),
    MainBaseSpec('Main_Monument', econ_horizon=True, faction_boost=True),
    MainBaseSpec('Main_MasonGuild', econ_horizon=True, low_filler=True, faction_boost=True),
    MainBaseSpec('Main_ResearchCenter', econ_horizon=True),
    MainBaseSpec('Main_Barracks', mil_cp=True),
    MainBaseSpec('Main_MilitaryAcademy', mil_cp=True),
    MainBaseSpec('Main_Fortifications', low_filler=True),
    MainBaseSpec('Main_RecruitCenter', low_filler=True),
    MainBaseSpec('Main_Embassy', low_filler=True, mix_exempt='gov_standing', gov_lane=True),
    MainBaseSpec('Main_Embassy_Fremen', low_filler=True),
    MainBaseSpec('Main_LandsraadQuarters', low_filler=True, gov_lane=True),
    MainBaseSpec('Main_Bazaar', mix_exempt='always', faction_boost=True),
    MainBaseSpec('Main_Temple', faction_boost=True),
    MainBaseSpec('Main_CouncilChamber', faction_boost=True),
    MainBaseSpec('Main_InterrogationCenter', faction_boost=True),
    MainBaseSpec('Main_BlackMarketBranch', faction_boost=True),
    MainBaseSpec('Main_SpiceLaboratory', econ_horizon=True, core_slot=True, faction_boost=True),
    MainBaseSpec('Main_NeuralCore', econ_horizon=True, core_slot=True, faction_boost=True),
    MainBaseSpec('Main_MuseumOfUnboundArts', econ_horizon=True, faction_boost=True),
    MainBaseSpec('Main_RecyclingVats', core_econ_prereq=True, vats_water_gate=True),
    MainBaseSpec('Main_RecyclingVats_Fremen', core_econ_prereq=True, vats_water_gate=True),
)

# ---- derived canonical policy sets (single edit in tables above updates every rule consumer)

VILLAGE_STRUCT_KINDS = ('Village', 'VillageFortified')
FULL_VILLAGE_KEEP = tuple(s.bid for s in VILLAGE_ECON_SPECS if s.full_village_keep)
FULL_VILLAGE_POST_DROP = tuple(s.bid for s in VILLAGE_ECON_SPECS if s.full_village_post_drop)
DFUEL_RELAX_BUILDINGS = tuple(s.bid for s in VILLAGE_ECON_SPECS if s.dfuel_relax)
WAT_FILLERS = tuple(s.bid for s in VILLAGE_ECON_SPECS if s.water_filler)
HARDWORK_KINDS = frozenset(s.bid for s in VILLAGE_ECON_SPECS if s.hardwork)
SCHOLARLY_KINDS = frozenset(s.bid for s in VILLAGE_ECON_SPECS if s.scholarly)
WATER_BLD_KINDS = frozenset(s.bid for s in VILLAGE_ECON_SPECS if s.water_producer)
PER_WIND_WATER_KINDS = tuple(s.bid for s in VILLAGE_ECON_SPECS if s.per_wind_water)

ECON_MAIN_KINDS = tuple(s.bid for s in MAIN_BASE_SPECS if s.econ_horizon)
MIL_CP_KINDS = tuple(s.bid for s in MAIN_BASE_SPECS if s.mil_cp)
MB_CORE_KINDS = tuple(s.bid for s in MAIN_BASE_SPECS if s.core_slot) + DFUEL_RELAX_BUILDINGS
MB_LOW_FILLERS = tuple(s.bid for s in MAIN_BASE_SPECS if s.low_filler)
MAIN_BASE_MIX_EXEMPT = {s.bid: s.mix_exempt for s in MAIN_BASE_SPECS if s.mix_exempt}
CORE_ECON_MAIN_KINDS = tuple(s.bid for s in MAIN_BASE_SPECS if s.core_econ_prereq)
RECYCLING_VATS_KINDS = tuple(s.bid for s in MAIN_BASE_SPECS if s.vats_water_gate)
FACTION_BUILD = (
    tuple(s.bid for s in MAIN_BASE_SPECS if s.faction_boost)
    + tuple(s.bid for s in VILLAGE_ECON_SPECS if s.faction_boost)
)

PC_BUILD = ('PlascreteFactory', 'SIHiddenPlascreteFactory')
NUKE = ('NuclearSilo',)
RDEM_FACTION_PROTECT = ('NeuralNode', 'AtreidesFremenEmbassy', 'SmugglingCenter', OFFICE)

# Ordered demolition victim lists (priority order is semantically significant)
SGB_DEMOLISH = (
    'Marketplace', 'MonitoringStation', 'ResearchHub', 'DataCenter',
    'PlascreteFactory', 'RecruitmentOffice',
)
SGB_DEMOLISH_LAST = ('InvestmentOffice',)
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

READY_RESULTS = ('Success', 'MissingResources') + TRANSIENT
BUSY_RESULTS = ('ConstructionInProgress', 'UpgradeInProgress')


def _validate_cdb_buildings():
    """Fail build fast if any declared building ID is missing from effective CDB `building` rows."""
    valid = {r.get('id') for r in game_rows('building', False)}
    declared = (
        *(s.bid for s in VILLAGE_ECON_SPECS),
        *(s.bid for s in MAIN_BASE_SPECS),
        *PC_BUILD, *NUKE, *RDEM_FACTION_PROTECT, *SGB_DEMOLISH, *SGB_DEMOLISH_LAST,
        *WDEM_FILLERS_NORM, *WDEM_FILLERS_STRESS, *SDEM_FILLERS_STRESS,
    )
    missing = sorted({bid for bid in declared if bid not in valid})
    if missing:
        raise ValueError(f'building_policy: unknown CDB building id(s): {missing}')


_validate_cdb_buildings()


# ---- shared small HL bytecode emission helpers

def emit_is_in_set(fb, b, str_reg, ids, yes_lbl):
    """Jump to `yes_lbl` when `String` register `str_reg` equals any literal in `ids`."""
    zi = b.const('i32', 0)
    for bid in ids:
        fb.op('JEq', a=b.call('String.__compare', str_reg, fb.dyn(fb.string(bid))), b=zi, offset=yes_lbl)


def emit_is_kind(fb, b, str_reg, kind, miss_lbl):
    """Jump to `miss_lbl` unless `String` register `str_reg` equals literal `kind`."""
    fb.op('JNotEq', a=b.call('String.__compare', str_reg, fb.dyn(fb.string(kind))), b=b.const('i32', 0), offset=miss_lbl)


def emit_if_kind(fb, b, str_reg, kind, yes_lbl):
    """Jump to `yes_lbl` when `String` register `str_reg` equals literal `kind`."""
    fb.op('JEq', a=b.call('String.__compare', str_reg, fb.dyn(fb.string(kind))), b=b.const('i32', 0), offset=yes_lbl)


def emit_dfuel_active(fb, b, cx, fac, miss_lbl=None, yes_lbl=None):
    """Check whether `dfuel[fac]` is set. Jumps to `miss_lbl` when null and/or `yes_lbl` when non-null."""
    val = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(fac))
    if miss_lbl is not None:
        fb.op('JNull', reg=val, offset=miss_lbl)
    if yes_lbl is not None:
        fb.op('JNotNull', reg=val, offset=yes_lbl)
    return val


def emit_fuel_dependent(fb, b, cx, fac, miss_lbl):
    """Vernius needs fuel for basic units even when no army doctrine is recorded."""
    hit = _uid('fdep')
    emit_dfuel_active(fb, b, cx, fac, yes_lbl=hit)
    is_faction(fb, b, cx, fac, 'Vernius', miss_lbl)
    fb.label(hit)


def emit_is_village_struct(fb, b, s, fail_lbl):
    """Jump to `fail_lbl` unless `s` is a non-MainBase `Village` or `VillageFortified` structure."""
    u = _uid('bpv')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset=fail_lbl)
    sk = b.field(s, 'kind')
    fb.op('JNull', reg=sk, offset=fail_lbl)
    emit_is_in_set(fb, b, sk, VILLAGE_STRUCT_KINDS, u)
    fb.op('JAlways', offset=fail_lbl)
    fb.label(u)


def emit_keep_protected(fb, b, cx, s, ks, why, nan_lbl, *, post_drop=False):
    """Full-village slot guard on `Village`/`VillageFortified` structures (`getEmptyOutpostSlots <= 0`):
    - `post_drop=False`: drop (`why='full'`, jump `nan_lbl`) any kind NOT in `FULL_VILLAGE_KEEP`.
    - `post_drop=True`: drop (`why='full'`, jump `nan_lbl`) `FULL_VILLAGE_POST_DROP` kinds whose
      upstream swap/demolition already ran or that never demolish (`Refinery`, `CraftsWorkshop`,
      `Airfield`, `WaterExtractor`)."""
    del cx
    u = _uid('bpk')
    done = u + 'd'
    if post_drop:
        hit = u + 'h'
        emit_is_in_set(fb, b, ks, FULL_VILLAGE_POST_DROP, hit)
        fb.op('JAlways', offset=done)
        fb.label(hit)
    emit_is_village_struct(fb, b, s, done)
    fb.op('JSGt', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=b.const('i32', 0), offset=done)
    if not post_drop:
        emit_is_in_set(fb, b, ks, FULL_VILLAGE_KEEP, done)
    fb.op('Mov', dst=why, src=fb.string('full'))
    fb.op('JAlways', offset=nan_lbl)
    fb.label(done)


def emit_struct_count_gate(fb, b, cx, fac, min_structs, fail_lbl):
    """Jump to `fail_lbl` unless `fac.structures.array.length >= min_structs`."""
    del cx
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=fail_lbl)
    fb.op('JSLt', a=b.field(sts, 'length'), b=b.const('i32', min_structs), offset=fail_lbl)


def emit_res_net(fb, b, fac, res_id):
    return b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', res_id))


def emit_res_prod(fb, b, fac, res_id):
    return b.call('ent.Faction.getCachedResProd', fac, b.const('i32', res_id))


def emit_res_stock(fb, b, fac, res_id):
    return b.call('ent.Faction.getResource', fac, b.const('i32', res_id))


def emit_fac_upg_count(fb, cx, fac, kind_reg):
    """i32 reg: `fac.getUpgradeFactionCount(kind_reg, null)`."""
    return _call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [fac, kind_reg])


def emit_get_kind(fb, cx, up, kind_reg):
    """`logic.Upgrades.getKind(up, kind_reg, null...)`."""
    return _call_nulls(fb, cx, 'logic.Upgrades.getKind', [up, kind_reg])


def emit_check_add_idx(fb, b, cx, up, kind_reg, district=0):
    """Call `logic.Upgrades.checkAddUpgrade(up, kind_reg, &district, null...)` for literal `district: int`."""
    return emit_check_add_idx_reg(fb, cx, up, kind_reg, b.const('i32', district))


def emit_check_add_idx_reg(fb, cx, up, kind_reg, d_reg):
    """Call `logic.Upgrades.checkAddUpgrade(up, kind_reg, &d_reg, null...)` for `i32` register `d_reg`."""
    ca = cx.fn('logic.Upgrades.checkAddUpgrade')
    ft = cx.code.types[ca.type.value].definition
    rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[ft.ret.value].definition.constructs]
    dref = fb.reg(ft.args[2].value)
    fb.op('Ref', dst=dref, src=d_reg)
    rr = _call_nulls(fb, cx, 'logic.Upgrades.checkAddUpgrade', [up, kind_reg, dref])
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=rr)
    return ri, rnames


def emit_check_affordable(fb, b, cx, fac, up, kind_reg, prio, fail_lbl, miss_lbl=None):
    """Jump to `fail_lbl` on null `aiController`/`getCost` and to `miss_lbl` (default `fail_lbl`) when
    `AIController.getMissingResources(ctl, cost, prio).length > 0`."""
    ok = _uid('bpa')
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset=fail_lbl)
    cost = _call_nulls(fb, cx, 'logic.Upgrades.getCost', [up, kind_reg])
    fb.op('JNull', reg=cost, offset=fail_lbl)
    miss = b.call('logic.ai.AIController.getMissingResources', ctl, cost, fb.dyn(b.const('i32', prio)))
    fb.op('JNull', reg=miss, offset=ok)
    fb.op('JSGt', a=b.field(miss, 'length'), b=b.const('i32', 0), offset=miss_lbl or fail_lbl)
    fb.label(ok)


def emit_remove_upgrade(fb, b, cx, up, uid_reg, fail_lbl):
    """Call `logic.Upgrades.removeUpgrade(up, uid_reg, null)` and jump to `fail_lbl` unless `Success`."""
    rm = cx.fn('logic.Upgrades.removeUpgrade')
    rmret = cx.code.types[rm.type.value].definition.ret.value
    rmnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[rmret].definition.constructs]
    rr = _call_nulls(fb, cx, 'logic.Upgrades.removeUpgrade', [up, uid_reg])
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=rr)
    fb.op('JNotEq', a=ri, b=b.const('i32', rmnames.index('Success')), offset=fail_lbl)


def emit_count_war_neighbors(fb, b, cx, z, fac, st=None, count_other=False, stop_at=None, stop_lbl=None):
    """Count neighbor zones of `z` held by factions at war with `fac`.
    Returns `(ne_n, ne_o)` when `count_other=True`, else `ne_n`. If `stop_at` & `stop_lbl` are set,
    short-circuits to `stop_lbl` as soon as `ne_n >= stop_at`."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    u = _uid('bpwn')
    lp, done = u + 'l', u + 'd'
    ne_n = fb.reg(i32)
    fb.op('Mov', dst=ne_n, src=zi)
    ne_o = fb.reg(i32) if count_other else None
    if count_other:
        fb.op('Mov', dst=ne_o, src=zi)
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset=done)
    idx = fb.reg(i32)
    fb.op('Mov', dst=idx, src=zi)
    st_r = st if st is not None else None
    b.loop_head(lp)
    fb.op('JSGte', a=idx, b=b.field(nb, 'length'), offset=done)
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', nb, idx), 'ent.Zone')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=nz, offset=lp)
    no_ = b.field(nz, 'owner')
    fb.op('JNull', reg=no_, offset=lp)
    fb.op('JEq', a=no_, b=fac, offset=lp)
    if count_other:
        fb.op('Incr', dst=ne_o)
    if st_r is None:
        from rules.common import _state
        st_r = _state(fb, b, cx)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st_r, fac, no_), offset=lp)
    fb.op('Incr', dst=ne_n)
    if stop_at is not None and stop_lbl is not None:
        fb.op('JSGte', a=ne_n, b=b.const('i32', stop_at), offset=stop_lbl)
    fb.op('JAlways', offset=lp)
    fb.label(done)
    return (ne_n, ne_o) if count_other else ne_n


def emit_map_centre(fb, b, cx, st, fail_lbl):
    """Compute mean `(cxs, cys)` of `st.villages` and centre zone `cz = World.getZoneAt(world, cxs, cys)`.
    Jumps to `fail_lbl` if `villages` is null/empty or `world` is null. Returns `(cxs, cys, cz, vl, vn)`."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi = b.const('i32', 0)
    u = _uid('bpmc')
    lp, vd = u + 'l', u + 'd'
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=fail_lbl)
    vn = b.field(vl, 'length')
    fb.op('JSLte', a=vn, b=zi, offset=fail_lbl)
    cxs, cys, vnf = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    idx = fb.reg(i32)
    fb.op('Mov', dst=cxs, src=b.const('f64', 0))
    fb.op('Mov', dst=cys, src=b.const('f64', 0))
    fb.op('Mov', dst=idx, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=idx, b=vn, offset=vd)
    vv = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, idx), 'ent.Entity')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=vv, offset=lp)
    fb.op('Add', dst=cxs, a=cxs, b=b.field(vv, 'posx'))
    fb.op('Add', dst=cys, a=cys, b=b.field(vv, 'posy'))
    fb.op('JAlways', offset=lp)
    fb.label(vd)
    fb.op('ToSFloat', dst=vnf, src=vn)
    fb.op('SDiv', dst=cxs, a=cxs, b=vnf)
    fb.op('SDiv', dst=cys, a=cys, b=vnf)
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    wd = b.field(b.field(gm, 'inst'), 'world')
    fb.op('JNull', reg=wd, offset=fail_lbl)
    cz = b.call('world.World.getZoneAt', wd, cxs, cys)
    return cxs, cys, cz, vl, vn


def emit_zone_has_owned_spice(fb, b, cx, z, fac, yes_lbl, *, own_up=None, need_refinery=False):
    """Jump to `yes_lbl` if zone `z` (already owned by `fac`) or any owned neighbor zone has Spice.
    For `SPICE_ANY` factions (`Fremen`, `Vernius`) when `need_refinery=False`, discovered neutral neighbor
    Spice zones (`owner == null`) also count because `SpiceSilos_Trait_Fremen` buffs allied harvesters there.
    When `need_refinery=True`, strictly requires `owner == fac` and `>= 1` `Refinery` on that Spice zone."""
    i32 = cx.t('i32')
    zi, i1 = b.const('i32', 0), b.const('i32', 1)
    u = _uid('bpsp')
    nb_chk, lp, own_ok, done = u + 'n', u + 'l', u + 'o', u + 'd'
    fb.op('JNull', reg=z, offset=done)
    ref_k = fb.string('Refinery') if need_refinery else None
    if need_refinery:
        fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', z), offset=nb_chk)
        rcnt = _call_nulls(fb, cx, 'logic.Upgrades.getKindCount', [own_up, ref_k])
        fb.op('JSGte', a=rcnt, b=i1, offset=yes_lbl)
    else:
        fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', z), offset=yes_lbl)
    fb.label(nb_chk)
    snb = b.field(z, 'neighbors')
    fb.op('JNull', reg=snb, offset=done)
    is_sp_any = None
    if not need_refinery:
        sp_y, sp_d = u + 'sy', u + 'sd'
        is_sp_any = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=is_sp_any, value=False)
        fk = b.field(fac, 'kind')
        fb.op('JNull', reg=fk, offset=sp_d)
        emit_is_in_set(fb, b, fk, SPICE_ANY, sp_y)
        fb.op('JAlways', offset=sp_d)
        fb.label(sp_y)
        fb.op('Bool', dst=is_sp_any, value=True)
        fb.label(sp_d)
    sni = fb.reg(i32)
    fb.op('Mov', dst=sni, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=sni, b=b.field(snb, 'length'), offset=done)
    snz = b.cast(b.call('hl.types.ArrayObj.getDyn', snb, sni), 'ent.Zone')
    fb.op('Incr', dst=sni)
    fb.op('JNull', reg=snz, offset=lp)
    sno = b.field(snz, 'owner')
    if need_refinery:
        fb.op('JNotEq', a=sno, b=fac, offset=lp)
    else:
        fb.op('JEq', a=sno, b=fac, offset=own_ok)
        fb.op('JFalse', cond=is_sp_any, offset=lp)
        fb.op('JNotNull', reg=sno, offset=lp)
        fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', snz, fb.dyn(fac)), offset=lp)
        fb.label(own_ok)
    if need_refinery:
        fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', snz), offset=lp)
        snv = b.call('ent.Zone.getVillage', snz)
        fb.op('JNull', reg=snv, offset=lp)
        snup = b.field(snv, 'upgrades')
        fb.op('JNull', reg=snup, offset=lp)
        rcnt2 = _call_nulls(fb, cx, 'logic.Upgrades.getKindCount', [snup, ref_k])
        fb.op('JSGte', a=rcnt2, b=i1, offset=yes_lbl)
    else:
        fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', snz), offset=yes_lbl)
    fb.op('JAlways', offset=lp)
    fb.label(done)


def emit_count_village_kind(fb, b, cx, fac, kind_reg, *, stop_at=None, ok_lbl=None, use_structures=False):
    """Sum `Upgrades.getKindCount(st.upgrades, kind_reg, null)` across `fac.getVillages()` (or
    `fac.structures.array` when `use_structures=True`). If `stop_at` and `ok_lbl` are provided,
    jumps to `ok_lbl` as soon as the running count reaches `stop_at`. Returns `cnt` reg."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    u = _uid('bpvk')
    lp, done = u + 'l', u + 'd'
    tot, idx = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=tot, src=zi)
    arr = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj') if use_structures else b.call('ent.Faction.getVillages', fac)
    fb.op('JNull', reg=arr, offset=done)
    fb.op('Mov', dst=idx, src=zi)
    alen = b.field(arr, 'length')
    b.loop_head(lp)
    fb.op('JSGte', a=idx, b=alen, offset=done)
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, idx), 'ent.Structure')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=st, offset=lp)
    vup = b.field(st, 'upgrades')
    fb.op('JNull', reg=vup, offset=lp)
    cur = _call_nulls(fb, cx, 'logic.Upgrades.getKindCount', [vup, kind_reg])
    fb.op('Add', dst=tot, a=tot, b=cur)
    if stop_at is not None and ok_lbl is not None:
        fb.op('JSGte', a=tot, b=b.const('i32', stop_at), offset=ok_lbl)
    fb.op('JAlways', offset=lp)
    fb.label(done)
    return tot


def emit_adj_owned_has_kind(fb, b, cx, z, fac, kind_reg, yes_lbl):
    """Jump to `yes_lbl` if any owned neighbor zone of `z` has a village with `>= 1` upgrade of `kind_reg`."""
    i32 = cx.t('i32')
    zi, i1 = b.const('i32', 0), b.const('i32', 1)
    u = _uid('bpan')
    lp, done = u + 'l', u + 'd'
    fb.op('JNull', reg=z, offset=done)
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset=done)
    idx = fb.reg(i32)
    fb.op('Mov', dst=idx, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=idx, b=b.field(nb, 'length'), offset=done)
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', nb, idx), 'ent.Zone')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=nz, offset=lp)
    fb.op('JNotEq', a=b.field(nz, 'owner'), b=fac, offset=lp)
    nv = b.call('ent.Zone.getVillage', nz)
    fb.op('JNull', reg=nv, offset=lp)
    nup = b.field(nv, 'upgrades')
    fb.op('JNull', reg=nup, offset=lp)
    cnt = _call_nulls(fb, cx, 'logic.Upgrades.getKindCount', [nup, kind_reg])
    fb.op('JSGte', a=cnt, b=i1, offset=yes_lbl)
    fb.op('JAlways', offset=lp)
    fb.label(done)


def emit_zone_has_discovered_sietch(fb, b, cx, z, fac, yes_lbl):
    """FoW-safe: jump to `yes_lbl` if zone `z` or any neighbor zone holds a Sietch visible to `fac`."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    u = _uid('bpds')
    nb_chk, lp, done = u + 'n', u + 'l', u + 'd'
    fb.op('JNull', reg=z, offset=done)
    st0 = b.call('ent.Zone.getSietch', z)
    fb.op('JNull', reg=st0, offset=nb_chk)
    fb.op('JTrue', cond=b.call('ent.Structure.isGameplayVisibleForFaction', st0, fac), offset=yes_lbl)
    fb.label(nb_chk)
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset=done)
    idx = fb.reg(i32)
    fb.op('Mov', dst=idx, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=idx, b=b.field(nb, 'length'), offset=done)
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', nb, idx), 'ent.Zone')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=nz, offset=lp)
    nst = b.call('ent.Zone.getSietch', nz)
    fb.op('JNull', reg=nst, offset=lp)
    fb.op('JTrue', cond=b.call('ent.Structure.isGameplayVisibleForFaction', nst, fac), offset=yes_lbl)
    fb.op('JAlways', offset=lp)
    fb.label(done)


def emit_adj_zone_has_spice(fb, b, cx, z, fac, yes_lbl):
    """FoW-safe: jump to `yes_lbl` if any neighbor zone of `z` is discovered by `fac` and has Spice."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    u = _uid('bpas')
    lp, done = u + 'l', u + 'd'
    fb.op('JNull', reg=z, offset=done)
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset=done)
    idx = fb.reg(i32)
    fb.op('Mov', dst=idx, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=idx, b=b.field(nb, 'length'), offset=done)
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', nb, idx), 'ent.Zone')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=nz, offset=lp)
    fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', nz, fb.dyn(fac)), offset=lp)
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', nz), offset=yes_lbl)
    fb.op('JAlways', offset=lp)
    fb.label(done)
