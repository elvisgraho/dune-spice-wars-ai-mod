"""Research candidate producers (`build_research_producers` -> HL helper `aimod_rprod`).

Evaluates the shared runtime snapshot once (`emit_snap`), resolves `passive_live` and `choam_live`
in a single pass (caching `RR_CUTP` / `RR_CUTC` and removing cut developments from `res` so
`select.py` can never boost a cut node), and populates multi-slot (`0..1`) candidate requests for:
  - `passive`: Crafts Workshop unlock while a special-region village is held or imminent.
  - `choam`:   CHOAM Support / Manipulation while a live stake plan, Solari floor, and viable
               CHOAM route (`CH_FINISH < 90d` or deep stake `>= 25%`) hold outside base siege.
  - `cap`:     CP expansion (`K_CP5` / `K_HIGH_CMD`), separate Command Post unlock (`K_CMD_POST`
               for Ecaz `LogisticalFlourish` & army upkeep relief), gated early `dfuel` Fusion Plant
               (`K_FUSION` at `RR_P_FUEL_EARLY` once buildable, else `CAP_FUEL_PRE_PRIO`), and
               `K_AUTH_PROP` (`TMilitaryPropaganda`, slot 1 ONLY for Atreides / Ecaz / Fremen).
  - `campaign`: Split deadlines & slots — slot 0 `K_SIEGE` (1.5x divisor applied ONLY to future
               base-damage days, excluding assembly/travel `asm_d`), plus pre-campaign prep when
               `plan_lvl >= 1` or `structs >= 6 & cp_used >= 30`; slot 1 `K_EQUIP_SLOT` with its
               own un-divided combat-readiness deadline (not gated on `V_RESP == 'none'`).
  - `grow`:    Faction-aware economic foundations (slot 0) and live faction opportunities (slot 1)
               covering all seven playable factions with realistic `use_d` and `val_d` estimates.
"""
from rules import bkstate as bks
from rules.annexstamp import auth_bound
from rules.armyclaims import _bk_target
from rules.bkstate import DAY, ETA_MAX, REAL_ETA
from rules.common import B, FB, _age, _global_map, _map_val, _ratio, _state, _uid
from rules.doctrine import _is_fac
from rules.hegfinish import VH_CAPS, VH_SPECIAL, VH_VALS
from rules.research.catalog import (
    BONUS, BUILDINGS, CAMPAIGN, CAP, CHOAM, CHOAM_BRANCH, CHOAM_TECHS, COMMAND_POST,
    FACTION_CATALOG, FUSION_PLANT, GROW, HARVESTER_WORKS, INTEL_AGENCY, KEYS, MONUMENT, PASSIVE,
    PASSIVE_BUILDING, SPICE_SILOS,
    K_ANNEX_ALL, K_ANNEX_COST, K_ASN_CELL, K_ASN_UNIT, K_ATR_BEAUTY, K_ATR_CULT, K_ATR_MERC,
    K_AUTH_PROP, K_CHOAM_SUP, K_CMD_POST, K_CP5, K_ECAZ_ART, K_EQUIP_SLOT,
    K_CORR_ADMIN, K_CORR_DIP, K_CORR_GND, K_CORR_RES, K_CORR_SPY, K_CORR_TAX,
    K_FREM_FAITH, K_FREM_HEG, K_FUSION, K_GRIDEX, K_HARK_BUTCH, K_HARK_FEAR, K_HARK_MARTIAL, K_HARK_SYM,
    K_HIGH_CMD, K_INTEL_AGENCY, K_KNOW, K_MOD_PARTS, K_MONUMENT, K_SIEGE, K_SMUG_AEGIS, K_SMUG_BOSS,
    K_SMUG_LOOT, K_VERN_EXCH, K_VERN_SEQ, K_VERN_WBAT, K_WORKSHOP,
    candidates, effect_gain, factions,
)
from rules.research.state import (
    CHOAM_ROW, PASSIVE_ROW, RR_CUTC, RR_CUTP,
    RR_P_AUTH, RR_P_CAMPAIGN, RR_P_CAMPAIGN_URG, RR_P_CAP, RR_P_CAP2,
    RR_P_CAP_CAPPED, RR_P_CHOAM, RR_P_CORRINO_CORE, RR_P_CORRINO_LATE,
    RR_P_FUEL_EARLY, RR_P_GROW, RR_P_PASSIVE, RR_PASSIVE_SOON,
    _live_row, clear_owner_slots, clear_slot, emit_snap, lit, post_candidate,
)
from rules.thresholds import CH_FINISH, CH_PLAN, CH_PLAN_TTL
from rules.victory import VK_RAW, VP_ASM_D, VP_ASM_MIN_D

# ---- producer thresholds

CHOAM_REQ_MIN_SHARES = 0.10   # minimum CHOAM share ratio (with viable ETA < CHOAM_REQ_MAX_ETA) for CHOAM Support / Manipulation
CHOAM_REQ_DEEP_SHARES = 0.25  # minimum CHOAM share ratio to allow CHOAM tech when CHOAM victory ETA is unviable (>= 90d)
CHOAM_REQ_MAX_ETA = 90.0      # days: max CH_FINISH ETA counting as a viable CHOAM victory route (below CH_NONE = 99d)
CHOAM_REQ_MIN_SOL = 2000.0    # minimum Solari stock before requesting/allowing CHOAM Support / Manipulation
VOL_MATURE_STRUCTS = 7        # owned structures at which voluntary Phase-0 campaign stops yielding to grow
CAP_FUEL_MIN = 25.0           # net FuelCell production below this requests K_FUSION for dfuel factions
CAP_FUEL_EARLY = 10.0         # FuelCell capacity below this boosts K_FUSION once buildable
CAP_FUEL_TIGHT = 2.0          # net FuelCell at/below this triggers midgame K_FUSION / FuelCell tech priority
CAP_FUEL_MIN_STRUCTS = 3      # minimum owned structures (Main Base + >=2 villages) before K_FUSION is requested
CAP_FUEL_PRE_PRIO = 43.5      # K_FUSION priority when fc_cap < 10 before Main_FusionPlant is buildable (strictly below RR_P_GROW 45.0)
CAP_FUEL_EARLY_STRUCTS = 5    # minimum owned structures to boost K_FUSION to RR_P_FUEL_EARLY (51.0)
CAP_FUEL_EARLY_SOL_NET = 40.0 # minimum Solari net/day (or stock >= CAP_FUEL_EARLY_SOL) to boost K_FUSION early
CAP_FUEL_EARLY_SOL = 600.0    # minimum Solari stock (alternative to sol_net) to boost K_FUSION early
FUEL_TECH_DFUEL_NET = 10.0    # net FuelCell below this lifts startable MilitaryThreat / EnergyMarkets for dfuel factions
FUEL_TECH_MIL_BONUS = 600.0   # direct res score lift for startable MilitaryThreat (+30% FC, -1 mech FC upkeep)
FUEL_TECH_MKT_BONUS = 500.0   # direct res score lift for startable EnergyMarkets (FuelCellFactory +10 Sol / +5 Wat / +10%)
FUEL_TECH_CUT_FLOOR = -500.0  # matches select.py CUT_FLOOR: ignore cut/NaN res entries
CAP_HC_PEACE_PRIO = 46.0      # sustained CP-capped K_HIGH_CMD priority outside active level-2 campaigns (yields to econ multipliers)
CAP_CP5_EARLY_STRUCTS = 5     # owned structures at/above which K_CP5 (CalltoArms) is pulled proactively ahead of late core fillers
CAP_CP5_EARLY_PRIO = 49.5     # proactive K_CP5 priority once structs >= 5 (beats RR_P_CORRINO_CORE 48.5, yields to capped 52.0 / fuel 51.0)
CORR_GND_EARLY_PRIO = 49.0    # Corrino GroundCommand priority once structs >= 5 or cp_free < 5 (beats late core fillers & Monument)
CORR_MON_B2_PRIO = 47.5       # Corrino K_MONUMENT priority once structs >= 7 or countAllMainBases >= 2 (unlocks around Base #2)
ECON_MULT_PRIO = 47.0         # early-midgame economy multiplier unlock priority (ModularParts / GridexPlane)
GRIDEX_MIN_STRUCTS = 6        # minimum owned structures before K_GRIDEX (GridexPlane) is prioritized
GRIDEX_MAX_SOL_NET = 200.0    # Solari net/day ceiling above which K_GRIDEX yields to other priorities
PREP_MIN_STRUCTS = 6          # pre-campaign prep structure threshold (generalizes pending Corrino prep)
PREP_MIN_CP_USED = 30.0       # pre-campaign prep fielded CP threshold
PASSIVE_OWNED_STRUCTS = 5     # min owned structures to lift K_WORKSHOP when a Special Region is imminent
PASSIVE_OWNED_PRIO = 52.5     # K_WORKSHOP priority when Special Region is owned (or structs >= 5 w/ imminent spec); below Tier-1 (55)
PASSIVE_OWNED_VAL = 60.0      # WSJF value/day for K_WORKSHOP when Special Region is owned (beats mid-game fillers)
ASN_SPY_PRIO = 49.5           # Assassin auth (K_ASN_UNIT: SpyingLogistic / Vernius PhysicalWiring) priority during active assassination
ASN_CELL_PRIO = 49.0          # NegotiationTactics (K_ASN_CELL: +1 max cell & -50% Assassin cost) priority during active assassination
ASN_CELL_SPEC_PRIO = 46.5     # NegotiationTactics priority when only ASN_TARGET is set (speculative; yields to core econ compounders)
ASN_SPY_VAL = 64.0            # value/day weight for Assassin unit auth during active assassination
ASN_CELL_VAL = 62.0           # value/day weight for NegotiationTactics during active assassination

# ---- evidence codes (`ev_code` written to `rre_*` and surfaced in `rdec.ev`)

EV_NONE = 0.0
EV_PASSIVE_SPEC = 1.0         # special-region village owned or landing within RR_PASSIVE_SOON days
EV_CHOAM_PLAN = 2.0           # live CHOAM stake plan + viable ETA (<90d) or deep stake (>=25%) & Solari floor
EV_CAP_CP = 10.0              # CP-capped (cp_free < CP_SHORT)
EV_CAP_FUEL = 11.0            # dfuel faction net FuelCell below CAP_FUEL_MIN
EV_CAP_FUEL_EARLY = 12.0      # dfuel faction FuelCell capacity below CAP_FUEL_EARLY
EV_CAP_CMD = 13.0             # Command Post unlock (+10 CP / -30% army Solari upkeep)
EV_CAP_AUTH = 14.0            # Authority-bound with TMilitaryPropaganda trait (Atreides / Ecaz / Fremen)
EV_CAMP_URG = 20.0            # non-voluntary plan_lvl >= 2 with finite REAL_ETA deadline
EV_CAMP_ACTIVE = 21.0         # active plan_lvl >= 2 (voluntary or Domination)
EV_CAMP_PREP = 22.0           # pre-campaign prep (plan_lvl >= 1 or structs >= 6 & cp_used >= 30)
EV_GROW_CORE = 30.0           # general economic / expansion foundation
EV_GROW_OPP = 31.0            # faction-specific economic / tactical opportunity
EV_GROW_CORR_CORE = 32.0      # Corrino core economy snowball
EV_GROW_CORR_LATE = 33.0      # Corrino follow-up statecraft / expansion
EV_GROW_MONUMENT = 34.0       # Corrino AdministrativeConsolidation -> Main_Monument unlock
EV_GROW_ECON = 35.0           # high-ROI economy multiplier unlock (ModularParts / GridexPlane)
EV_GROW_ASN = 36.0            # active assassination push (ASN_TARGET set or SpyManager.isAssassinating)

# ---- CDB-derived build durations (days to first use after unlock)

_WORKSHOP_DAYS = float(BUILDINGS[PASSIVE_BUILDING]['build_days'])
_CMD_POST_DAYS = float(BUILDINGS[COMMAND_POST]['build_days'])
_FUSION_DAYS = float(BUILDINGS[FUSION_PLANT]['build_days'])
_MONUMENT_DAYS = float(BUILDINGS[MONUMENT]['build_days'])
_SILOS_DAYS = float(BUILDINGS[SPICE_SILOS]['build_days'])
_HARV_WORKS_DAYS = float(BUILDINGS[HARVESTER_WORKS]['build_days'])
_CHOAM_BRANCH_DAYS = float(BUILDINGS[CHOAM_BRANCH]['build_days'])
_INTEL_AGENCY_DAYS = float(BUILDINGS[INTEL_AGENCY]['build_days'])

# ---- declarative foundation ladders per faction: (key_idx, prio, use_d, val_d, ev_code)

_GROW_FOUNDATIONS = {
    'Atreides': (
        (K_ANNEX_ALL, float(RR_P_GROW), 1.0, 54.0, EV_GROW_CORE),
        (K_KNOW, float(RR_P_GROW), 0.0, 52.0, EV_GROW_CORE),
        (K_ATR_CULT, float(RR_P_GROW), 3.0, 44.0, EV_GROW_OPP),
        (K_MOD_PARTS, ECON_MULT_PRIO, _SILOS_DAYS, 54.0, EV_GROW_ECON),
        (K_INTEL_AGENCY, float(RR_P_GROW), _INTEL_AGENCY_DAYS, 48.0, EV_GROW_CORE),
        (K_GRIDEX, ECON_MULT_PRIO, _CHOAM_BRANCH_DAYS, 48.0, EV_GROW_ECON),
    ),
    'Corrino': (
        (K_CORR_ADMIN, float(RR_P_CORRINO_CORE), 0.0, 60.0, EV_GROW_CORR_CORE),
        (K_MOD_PARTS, float(RR_P_CORRINO_CORE), _SILOS_DAYS, 58.0, EV_GROW_ECON),
        (K_CORR_RES, float(RR_P_CORRINO_CORE), 0.0, 56.0, EV_GROW_CORR_CORE),
        (K_CORR_TAX, float(RR_P_CORRINO_CORE), 0.0, 54.0, EV_GROW_CORR_CORE),
        (K_CORR_SPY, float(RR_P_CORRINO_CORE), _INTEL_AGENCY_DAYS, 52.0, EV_GROW_CORR_CORE),
        (K_GRIDEX, float(RR_P_CORRINO_CORE), _CHOAM_BRANCH_DAYS, 50.0, EV_GROW_ECON),
        (K_MONUMENT, 45.5, _MONUMENT_DAYS, 46.0, EV_GROW_MONUMENT),
        (K_ANNEX_COST, float(RR_P_CORRINO_LATE), 2.0, 34.0, EV_GROW_CORR_LATE),
    ),
    'Ecaz': (
        (K_ANNEX_ALL, float(RR_P_GROW), 1.0, 54.0, EV_GROW_CORE),
        (K_KNOW, float(RR_P_GROW), 0.0, 52.0, EV_GROW_CORE),
        (K_MOD_PARTS, ECON_MULT_PRIO, _SILOS_DAYS, 54.0, EV_GROW_ECON),
        (K_INTEL_AGENCY, float(RR_P_GROW), _INTEL_AGENCY_DAYS, 48.0, EV_GROW_CORE),
        (K_ANNEX_COST, float(RR_P_GROW), 2.0, 44.0, EV_GROW_CORE),
        (K_GRIDEX, ECON_MULT_PRIO, _CHOAM_BRANCH_DAYS, 48.0, EV_GROW_ECON),
    ),
    'Fremen': (
        (K_ANNEX_ALL, float(RR_P_GROW), 1.0, 54.0, EV_GROW_CORE),
        (K_MOD_PARTS, ECON_MULT_PRIO, _SILOS_DAYS, 54.0, EV_GROW_ECON),
        (K_INTEL_AGENCY, float(RR_P_GROW), _INTEL_AGENCY_DAYS, 48.0, EV_GROW_CORE),
        (K_ANNEX_COST, float(RR_P_GROW), 2.0, 46.0, EV_GROW_CORE),
        (K_FREM_HEG, 44.0, 0.0, 44.0, EV_GROW_OPP),
        (K_GRIDEX, ECON_MULT_PRIO, _CHOAM_BRANCH_DAYS, 48.0, EV_GROW_ECON),
    ),
    'Harkonnen': (
        (K_ANNEX_ALL, float(RR_P_GROW), 1.0, 54.0, EV_GROW_CORE),
        (K_KNOW, float(RR_P_GROW), 0.0, 52.0, EV_GROW_CORE),
        (K_HARK_FEAR, float(RR_P_GROW), 1.0, 46.0, EV_GROW_OPP),
        (K_MOD_PARTS, ECON_MULT_PRIO, _SILOS_DAYS, 54.0, EV_GROW_ECON),
        (K_INTEL_AGENCY, float(RR_P_GROW), _INTEL_AGENCY_DAYS, 48.0, EV_GROW_CORE),
        (K_ANNEX_COST, float(RR_P_GROW), 2.0, 44.0, EV_GROW_CORE),
        (K_GRIDEX, ECON_MULT_PRIO, _CHOAM_BRANCH_DAYS, 48.0, EV_GROW_ECON),
    ),
    'Smugglers': (
        (K_KNOW, float(RR_P_GROW), 0.0, 52.0, EV_GROW_CORE),
        (K_SMUG_AEGIS, float(RR_P_GROW), 3.0, 44.0, EV_GROW_OPP),
        (K_MOD_PARTS, ECON_MULT_PRIO, _HARV_WORKS_DAYS, 52.0, EV_GROW_ECON),
        (K_INTEL_AGENCY, float(RR_P_GROW), _INTEL_AGENCY_DAYS, 48.0, EV_GROW_CORE),
        (K_GRIDEX, ECON_MULT_PRIO, _CHOAM_BRANCH_DAYS, 48.0, EV_GROW_ECON),
        (K_SMUG_BOSS, 43.0, 2.0, 38.0, EV_GROW_OPP),
    ),
    'Vernius': (
        (K_VERN_SEQ, float(RR_P_GROW), 0.0, 56.0, EV_GROW_OPP),
        (K_KNOW, float(RR_P_GROW), 0.0, 52.0, EV_GROW_CORE),
        (K_MOD_PARTS, ECON_MULT_PRIO, _SILOS_DAYS, 54.0, EV_GROW_ECON),
        (K_INTEL_AGENCY, float(RR_P_GROW), _INTEL_AGENCY_DAYS, 48.0, EV_GROW_CORE),
        (K_ANNEX_COST, float(RR_P_GROW), 2.0, 44.0, EV_GROW_CORE),
        (K_GRIDEX, ECON_MULT_PRIO, _CHOAM_BRANCH_DAYS, 48.0, EV_GROW_ECON),
    ),
}

_GROW_MIN_STRUCTS = {
    ('Corrino', K_MONUMENT): 5,
}

_VOL_LO_PRIO = float(max(1, RR_P_CHOAM - 1))
_VOL_MAT_SIEGE_PRIO = float(RR_P_GROW + 5)
_VOL_MAT_GEAR_PRIO = float(RR_P_GROW + 3)
_AUTH_CAP_PRIO = float(max(RR_P_CAP2, RR_P_AUTH))

_BASE_FLOATS = (
    0.0, 1.0, 2.0, 3.0, 4.0, 15.0, 20.0, 22.0, 25.0, 28.0, 30.0, 32.0, 34.0, 35.0,
    36.0, 38.0, 40.0, 41.0, 41.5, 42.0, 42.5, 43.0, 43.5, 44.0, 44.5, 45.0, 45.5,
    46.0, 46.5, 47.0, 48.0, 50.0, 51.0, 52.0, 54.0, 55.0, 56.0, 58.0, 60.0, 65.0, 80.0, 95.0,
    float(DAY), float(ETA_MAX), float(RR_P_PASSIVE), float(RR_P_CHOAM),
    float(RR_P_CAP), float(RR_P_CAP2), float(RR_P_CAP_CAPPED), float(RR_P_FUEL_EARLY),
    float(RR_P_AUTH), float(RR_P_CAMPAIGN), float(RR_P_CAMPAIGN_URG),
    float(RR_P_GROW), float(RR_P_CORRINO_CORE), float(RR_P_CORRINO_LATE),
    _VOL_LO_PRIO, _VOL_MAT_SIEGE_PRIO, _VOL_MAT_GEAR_PRIO, _AUTH_CAP_PRIO,
    float(CAP_FUEL_MIN), float(CAP_FUEL_EARLY), float(CAP_FUEL_TIGHT), float(CAP_FUEL_PRE_PRIO),
    float(CAP_FUEL_EARLY_SOL_NET), float(CAP_FUEL_EARLY_SOL), float(CAP_HC_PEACE_PRIO),
    float(FUEL_TECH_DFUEL_NET), float(FUEL_TECH_MIL_BONUS), float(FUEL_TECH_MKT_BONUS), float(FUEL_TECH_CUT_FLOOR),
    float(CAP_CP5_EARLY_PRIO), float(CORR_GND_EARLY_PRIO), float(CORR_MON_B2_PRIO),
    float(ECON_MULT_PRIO), float(GRIDEX_MAX_SOL_NET), float(PREP_MIN_CP_USED),
    float(PASSIVE_OWNED_PRIO), float(PASSIVE_OWNED_VAL),
    float(ASN_SPY_PRIO), float(ASN_CELL_PRIO), float(ASN_CELL_SPEC_PRIO),
    float(ASN_SPY_VAL), float(ASN_CELL_VAL),
    float(CHOAM_REQ_MIN_SHARES), float(CHOAM_REQ_DEEP_SHARES), float(CHOAM_REQ_MAX_ETA),
    float(CHOAM_REQ_MIN_SOL), float(VP_ASM_D), float(VP_ASM_MIN_D),
    _WORKSHOP_DAYS, _CMD_POST_DAYS, _FUSION_DAYS, _MONUMENT_DAYS,
    _SILOS_DAYS, _HARV_WORKS_DAYS, _CHOAM_BRANCH_DAYS, _INTEL_AGENCY_DAYS,
    EV_NONE, EV_PASSIVE_SPEC, EV_CHOAM_PLAN, EV_CAP_CP, EV_CAP_FUEL,
    EV_CAP_FUEL_EARLY, EV_CAP_CMD, EV_CAP_AUTH, EV_CAMP_URG, EV_CAMP_ACTIVE,
    EV_CAMP_PREP, EV_GROW_CORE, EV_GROW_OPP, EV_GROW_CORR_CORE,
    EV_GROW_CORR_LATE, EV_GROW_MONUMENT, EV_GROW_ECON, EV_GROW_ASN,
)


class _Scratch:
    """Unconditionally initialized constants, string pool, and 2-slot candidate registers."""

    def __init__(self, fb, b, cx):
        f64, bl = cx.t('f64'), cx.t('bool')
        all_f = {float(v) for v in _BASE_FLOATS}
        all_f.update(float(ki) for ki in range(len(KEYS)))
        for specs in _GROW_FOUNDATIONS.values():
            for ki, pr, ud, vd, ev in specs:
                all_f.update((float(ki), float(pr), float(ud), float(vd), float(ev)))
        self.fc = {v: b.const('f64', v) for v in sorted(all_f)}
        self.f0 = self.fc[0.0]
        self.f1 = self.fc[1.0]
        self.i0 = b.const('i32', 0)
        self.i1 = b.const('i32', 1)
        self.s0 = (fb.reg(bl),) + tuple(fb.reg(f64) for _ in range(6))
        self.s1 = (fb.reg(bl),) + tuple(fb.reg(f64) for _ in range(6))
        for sl in (self.s0, self.s1):
            fb.op('Bool', dst=sl[0], value=False)
            for reg in sl[1:]:
                fb.op('Mov', dst=reg, src=self.f0)
        devs = set(CHOAM_TECHS) | {'MilitaryThreat', 'EnergyMarkets'}
        for fac_name in factions():
            for key in KEYS:
                for t, _ in candidates(fac_name, key):
                    devs.add(t)
        self.strs = {cid: fb.string(cid) for cid in sorted(devs)}

    def f(self, v):
        return self.fc[float(v)]

    def str(self, cid):
        return self.strs[cid]


def _reset_slots(fb, s):
    """Clear both shared slot tuples before evaluating the next owner."""
    for sl in (s.s0, s.s1):
        fb.op('Bool', dst=sl[0], value=False)
        for reg in sl[1:]:
            fb.op('Mov', dst=reg, src=s.f0)


def _src_f64(fb, cx, s, val):
    """Resolve `float` literal from pre-allocated `s.fc` or verify `f64` HL register."""
    if isinstance(val, float):
        return s.fc[val]
    if isinstance(val, int) and not isinstance(val, bool):
        if not 0 <= val < len(fb.regs) or fb.regs[val] != cx.t('f64'):
            raise ValueError(f'producers: expected f64 reg or float literal, got {val!r}')
        return val
    raise TypeError(f'producers: unsupported f64 source {val!r}')


def _set_slot(fb, cx, sl, s, key_idx, prio, dl, use_d, val_d, ev_code):
    """Populate a shared candidate slot tuple `(ok, k, p, d, u, v, e)`."""
    ok, kr, pr, dr, ur, vr, er = sl
    fb.op('Bool', dst=ok, value=True)
    for dst, val in ((kr, key_idx), (pr, prio), (dr, dl), (ur, use_d), (vr, val_d), (er, ev_code)):
        fb.op('Mov', dst=dst, src=_src_f64(fb, cx, s, val))


def _commit_owner(fb, b, cx, fac, owner, s, now):
    """Single post/clear point per `(owner, slot)`: posts when `ok` is True, else clears slot."""
    for slot_i, sl in enumerate((s.s0, s.s1)):
        ok, kr, pr, dr, ur, vr, er = sl
        clr, dn = _uid('rco'), _uid('rcd')
        fb.op('JFalse', cond=ok, offset=clr)
        post_candidate(fb, b, cx, fac, owner, slot_i, kr, pr, dr, ur, vr, er, now)
        fb.op('JAlways', offset=dn)
        fb.label(clr)
        clear_slot(fb, b, cx, fac, owner, slot_i)
        fb.label(dn)


def _avail_key(fb, b, res, s, fac_name, ki, miss_lbl):
    """Fall through when `KEYS[ki]` has an unresearched target in `res`; else jump to `miss_lbl`."""
    cands = candidates(fac_name, KEYS[ki])
    if not cands:
        fb.op('JAlways', offset=miss_lbl)
        return
    if len(cands) == 1:
        fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, s.str(cands[0][0])), offset=miss_lbl)
        return
    hit = _uid('rav')
    for t, _ in cands:
        fb.op('JNotNull', reg=b.call('haxe.ds.StringMap.get', res, s.str(t)), offset=hit)
    fb.op('JAlways', offset=miss_lbl)
    fb.label(hit)


# ---- 0. direct FuelCell follow-up tech lift (MilitaryThreat / EnergyMarkets)

def _emit_fuel_tech_boost(fb, b, cx, fac, res, dvl, snap, s):
    """When midgame (`structs >= 5`) non-Fremen factions are FuelCell-tight (`dfuel` & `fc_net < 10`, or
    `fc_cap > 0` & `fc_net <= 2`), lift immediately startable `MilitaryThreat` (+600) and `EnergyMarkets` (+500)
    in `res` and return `fuel_ready` so low-priority late fillers & non-urgent passive crafts yield for one pick."""
    fuel_ready = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fuel_ready, value=False)
    done_lbl, chk_cap, do_chk = _uid('rftd'), _uid('rftc'), _uid('rftg')
    not_fr = _uid('rftf')
    _is_fac(fb, b, cx, fac, 'Fremen', not_fr)
    fb.op('JAlways', offset=done_lbl)
    fb.label(not_fr)
    fb.op('JSLt', a=snap.structs, b=b.const('i32', CAP_FUEL_EARLY_STRUCTS), offset=done_lbl)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(fac)), offset=chk_cap)
    fb.op('JSLt', a=snap.fc_net, b=s.f(FUEL_TECH_DFUEL_NET), offset=do_chk)
    fb.label(chk_cap)
    fb.op('JSLte', a=snap.fc_cap, b=s.f0, offset=done_lbl)
    fb.op('JSGt', a=snap.fc_net, b=s.f(CAP_FUEL_TIGHT), offset=done_lbl)
    fb.label(do_chk)
    sc = fb.reg(cx.t('f64'))
    for cid, bonus in (('MilitaryThreat', FUEL_TECH_MIL_BONUS), ('EnergyMarkets', FUEL_TECH_MKT_BONUS)):
        nx = _uid('rftn')
        cs = s.str(cid)
        val = b.call('haxe.ds.StringMap.get', res, cs)
        fb.op('JNull', reg=val, offset=nx)
        fb.op('SafeCast', dst=sc, src=val)
        fb.op('JSLt', a=sc, b=s.f(FUEL_TECH_CUT_FLOOR), offset=nx)
        fb.op('JFalse', cond=b.call('logic.faction.Developments.canStartResearch', dvl, cs), offset=nx)
        fb.op('Add', dst=sc, a=sc, b=s.f(bonus))
        b.call('haxe.ds.StringMap.set', res, cs, fb.dyn(sc))
        fb.op('Bool', dst=fuel_ready, value=True)
        fb.label(nx)
    fb.label(done_lbl)
    return fuel_ready


# ---- 1. single-pass passive & CHOAM live / cut / request

def _emit_passive_pass(fb, b, cx, helpers, fac, res, st, snap, now, s):
    """Evaluate `passive_live` ONCE, cache `RR_CUTP`, apply cut to `res`, log `rpass`, post/clear PASSIVE."""
    pass_live = fb.reg(cx.t('bool'))
    owned_spec = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=pass_live, value=False)
    fb.op('Bool', dst=owned_spec, value=False)
    yes_own, yes, nx, eval_done = _uid('rpo'), _uid('rpp'), _uid('rpn'), _uid('rpd')
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=nx)
    vi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=vi, src=s.i0)
    lp = _uid('rpl')
    b.loop_head(lp)
    fb.op('JSGte', a=vi, b=b.field(vl, 'length'), offset=nx)
    ve = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, vi), 'ent.Structure')
    fb.op('Incr', dst=vi)
    fb.op('JNull', reg=ve, offset=lp)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=fac, offset=lp)
    zb = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=zb, offset=lp)
    awd = fb.get(zb, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=awd, offset=lp)
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=awd)
    fb.op('JSLt', a=awf, b=s.f(20.0), offset=lp)
    fb.op('JAlways', offset=yes_own)
    fb.label(nx)
    soon_neg = b.const('f64', -RR_PASSIVE_SOON * DAY)
    vh_spec = b.const('f64', VH_SPECIAL)
    for k_idx in range(len(VH_CAPS)):
        skip = _uid('rpk')
        age = _age(fb, b, cx, _global_map(fb, b, cx, VH_CAPS[k_idx]), fac, now, skip)
        fb.op('JSLt', a=age, b=soon_neg, offset=skip)
        val = _map_val(fb, b, cx, _global_map(fb, b, cx, VH_VALS[k_idx]), fac, skip)
        fb.op('JSLt', a=val, b=vh_spec, offset=skip)
        fb.op('JAlways', offset=yes)
        fb.label(skip)
    fb.op('JAlways', offset=eval_done)
    fb.label(yes_own)
    fb.op('Bool', dst=owned_spec, value=True)
    fb.label(yes)
    fb.op('Bool', dst=pass_live, value=True)
    fb.label(eval_done)

    live_f, cut_f, prio_r, val_r = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=live_f, src=s.f0)
    fb.op('Mov', dst=cut_f, src=s.f1)
    fb.op('Mov', dst=prio_r, src=s.f(RR_P_PASSIVE))
    fb.op('Mov', dst=val_r, src=s.f(32.0))
    cut_lbl, p_lift, p_ok, done_lbl = (
        _uid('rpc'), _uid('rplf'), _uid('rpw'), _uid('rpe')
    )
    fb.op('JFalse', cond=pass_live, offset=cut_lbl)
    fb.op('Mov', dst=live_f, src=s.f1)
    fb.op('Mov', dst=cut_f, src=s.f0)
    fb.op('JTrue', cond=owned_spec, offset=p_lift)
    fb.op('JSLt', a=snap.structs, b=b.const('i32', PASSIVE_OWNED_STRUCTS), offset=p_ok)
    fb.label(p_lift)
    fb.op('Mov', dst=prio_r, src=s.f(PASSIVE_OWNED_PRIO))
    fb.op('Mov', dst=val_r, src=s.f(PASSIVE_OWNED_VAL))
    fb.label(p_ok)
    post_candidate(
        fb, b, cx, fac, PASSIVE, 0,
        lit(K_WORKSHOP), prio_r, lit(0.0),
        lit(_WORKSHOP_DAYS), val_r, lit(EV_PASSIVE_SPEC), now,
    )
    clear_slot(fb, b, cx, fac, PASSIVE, 1)
    fb.op('JAlways', offset=done_lbl)
    fb.label(cut_lbl)
    clear_owner_slots(fb, b, cx, fac, PASSIVE)
    ws_targets = sorted({t for fn in factions() for t, _ in candidates(fn, KEYS[K_WORKSHOP])})
    for t in ws_targets:
        b.call('haxe.ds.StringMap.remove', res, s.str(t))
    fb.label(done_lbl)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, RR_CUTP), fb.dyn(fac), fb.dyn(cut_f))
    _live_row(fb, b, cx, helpers, fac, live_f, PASSIVE_ROW, 'rpass', 'live')
    return pass_live


def _emit_choam_pass(fb, b, cx, helpers, fac, res, st, snap, now, s):
    """Evaluate `choam_live` ONCE, cache `RR_CUTC`, apply cut to `res`, log `rchoam`, post/clear CHOAM."""
    choam_live = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=choam_live, value=False)
    no_ch, viable_ok, eta_miss = _uid('rcn'), _uid('rcv'), _uid('rcx')
    fb.op('JTrue', cond=snap.base_siege, offset=no_ch)
    age = _age(fb, b, cx, _global_map(fb, b, cx, CH_PLAN), fac, now, no_ch)
    fb.op('JSGt', a=age, b=b.const('f64', CH_PLAN_TTL), offset=no_ch)
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=no_ch)
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset=no_ch)
    shr = b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, fac)
    fb.op('JSLt', a=shr, b=s.f(CHOAM_REQ_MIN_SHARES), offset=no_ch)
    fb.op('JSLt', a=snap.sol, b=s.f(CHOAM_REQ_MIN_SOL), offset=no_ch)
    ch_eta = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ch_eta, src=s.f(ETA_MAX))
    _map_val(fb, b, cx, _global_map(fb, b, cx, CH_FINISH), fac, eta_miss, dst=ch_eta)
    fb.op('JSLt', a=ch_eta, b=s.f(CHOAM_REQ_MAX_ETA), offset=viable_ok)
    fb.label(eta_miss)
    fb.op('JSLt', a=shr, b=s.f(CHOAM_REQ_DEEP_SHARES), offset=no_ch)
    fb.label(viable_ok)
    fb.op('Bool', dst=choam_live, value=True)
    fb.label(no_ch)

    live_f, cut_f = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=live_f, src=s.f0)
    fb.op('Mov', dst=cut_f, src=s.f1)
    cut_lbl, done_lbl = _uid('rcc'), _uid('rce')
    fb.op('JFalse', cond=choam_live, offset=cut_lbl)
    fb.op('Mov', dst=live_f, src=s.f1)
    fb.op('Mov', dst=cut_f, src=s.f0)
    post_candidate(
        fb, b, cx, fac, CHOAM, 0,
        lit(K_CHOAM_SUP), lit(RR_P_CHOAM), lit(0.0),
        lit(0.0), lit(22.0), lit(EV_CHOAM_PLAN), now,
    )
    clear_slot(fb, b, cx, fac, CHOAM, 1)
    fb.op('JAlways', offset=done_lbl)
    fb.label(cut_lbl)
    clear_owner_slots(fb, b, cx, fac, CHOAM)
    for t in CHOAM_TECHS:
        b.call('haxe.ds.StringMap.remove', res, s.str(t))
    fb.label(done_lbl)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, RR_CUTC), fb.dyn(fac), fb.dyn(cut_f))
    _live_row(fb, b, cx, helpers, fac, live_f, CHOAM_ROW, 'rchoam', 'plan')
    return choam_live


# ---- 2. cap owner (slots 0 & 1)

def _emit_cap_owner(fb, b, cx, fac, res, snap, now, s):
    """CAP owner (slots 0 & 1): fixes Bug 1 (Authority trait) & Bug 2 (Ecaz CP vs Command Post),
    gates dfuel early Fusion Plant boost (`RR_P_FUEL_EARLY` once buildable, else `CAP_FUEL_PRE_PRIO`),
    and handles capped CP."""
    from rules.army import CP_SHORT

    _reset_slots(fb, s)
    bl, i32 = cx.t('bool'), cx.t('i32')
    capped = fb.reg(bl)
    cp5_early = fb.reg(bl)
    dfuel_need = fb.reg(bl)
    dfuel_low = fb.reg(bl)
    dfuel_early = fb.reg(bl)
    auth_b = fb.reg(bl)
    s0_kind = fb.reg(i32)  # 0 none / 1 cp5 / 2 fusion / 3 cmd_post / 4 high_cmd
    fb.op('Bool', dst=capped, value=False)
    fb.op('Bool', dst=cp5_early, value=False)
    fb.op('Bool', dst=dfuel_need, value=False)
    fb.op('Bool', dst=dfuel_low, value=False)
    fb.op('Bool', dst=dfuel_early, value=False)
    fb.op('Bool', dst=auth_b, value=False)
    fb.op('Mov', dst=s0_kind, src=s.i0)

    k1 = s.i1
    k2 = b.const('i32', 2)
    k3 = b.const('i32', 3)
    k4 = b.const('i32', 4)
    i_fe_st = b.const('i32', CAP_FUEL_EARLY_STRUCTS)

    ncp = _uid('rcp')
    fb.op('JSGte', a=snap.cp_free, b=b.const('f64', CP_SHORT), offset=ncp)
    fb.op('Bool', dst=capped, value=True)
    fb.label(ncp)
    nc5e = _uid('rc5e')
    fb.op('JSLt', a=snap.structs, b=b.const('i32', CAP_CP5_EARLY_STRUCTS), offset=nc5e)
    fb.op('Bool', dst=cp5_early, value=True)
    fb.label(nc5e)

    nfu, fu_alt, fu_go, fl_yes, nfe, fe_yes = _uid('rfu'), _uid('rfa'), _uid('rfg'), _uid('rfly'), _uid('rfe'), _uid('rfey')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(fac)), offset=fu_alt)
    fb.op('JSLt', a=snap.structs, b=b.const('i32', CAP_FUEL_MIN_STRUCTS), offset=fu_alt)
    fb.op('JSLt', a=snap.fc_net, b=s.f(CAP_FUEL_MIN), offset=fu_go)
    fb.label(fu_alt)
    fb.op('JSLt', a=snap.structs, b=i_fe_st, offset=nfu)
    fb.op('JSGt', a=snap.fc_net, b=s.f(CAP_FUEL_TIGHT), offset=nfu)
    fb.label(fu_go)
    fb.op('Bool', dst=dfuel_need, value=True)
    fb.op('JSLt', a=snap.fc_cap, b=s.f(CAP_FUEL_EARLY), offset=fl_yes)
    fb.op('JSGt', a=snap.fc_net, b=s.f(CAP_FUEL_TIGHT), offset=nfe)
    fb.label(fl_yes)
    fb.op('Bool', dst=dfuel_low, value=True)
    # Gate RR_P_FUEL_EARLY (51.0) until Main_FusionPlant (1000 Sol + 500 PC) is realistically buildable:
    # plan_lvl >= 2 OR (structs >= 5 AND (sol_net >= 40.0 OR sol >= 600.0))
    fb.op('JSGte', a=snap.plan_lvl, b=k2, offset=fe_yes)
    fb.op('JSLt', a=snap.structs, b=i_fe_st, offset=nfe)
    fb.op('JSGte', a=snap.sol_net, b=s.f(CAP_FUEL_EARLY_SOL_NET), offset=fe_yes)
    fb.op('JSLt', a=snap.sol, b=s.f(CAP_FUEL_EARLY_SOL), offset=nfe)
    fb.label(fe_yes)
    fb.op('Bool', dst=dfuel_early, value=True)
    fb.label(nfe)
    fb.label(nfu)

    nab = _uid('rab')
    auth_bound(fb, b, cx, fac, nab)
    fb.op('Bool', dst=auth_b, value=True)
    fb.label(nab)

    # Pre-compute fuel priority/value/ev once for both slots
    f_pri, f_val, f_ev = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=f_pri, src=s.f(RR_P_CAP))
    fb.op('Mov', dst=f_val, src=s.f(38.0))
    fb.op('Mov', dst=f_ev, src=s.f(EV_CAP_FUEL))
    nfe1, nfe2 = _uid('rfe1'), _uid('rfe2')
    fb.op('JFalse', cond=dfuel_low, offset=nfe2)
    fb.op('Mov', dst=f_pri, src=s.f(CAP_FUEL_PRE_PRIO))
    fb.op('Mov', dst=f_val, src=s.f(44.0))
    fb.op('JFalse', cond=dfuel_early, offset=nfe1)
    fb.op('Mov', dst=f_pri, src=s.f(RR_P_FUEL_EARLY))
    fb.op('Mov', dst=f_val, src=s.f(58.0))
    fb.op('Mov', dst=f_ev, src=s.f(EV_CAP_FUEL_EARLY))
    fb.label(nfe1)
    fb.label(nfe2)

    # HighCommand priority when CP-capped and sustained (>= 45 CP used & solvent):
    # RR_P_CAP_CAPPED (52.0) during active level-2 campaigns, else CAP_HC_PEACE_PRIO (46.0)
    # so T3 HighCommand beats late statecraft/annex discounts without starving core economy multipliers.
    hc_pri, hc_val = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hc_pri, src=s.f(RR_P_CAP2))
    fb.op('Mov', dst=hc_val, src=s.f(34.0))
    nhc, nhc_war = _uid('rhc'), _uid('rhcw')
    fb.op('JSLt', a=snap.cp_used, b=s.f(45.0), offset=nhc)
    fb.op('JSLt', a=snap.sol_net, b=s.f(25.0), offset=nhc)
    fb.op('Mov', dst=hc_pri, src=s.f(CAP_HC_PEACE_PRIO))
    fb.op('Mov', dst=hc_val, src=s.f(46.0))
    fb.op('JSLt', a=snap.plan_lvl, b=k2, offset=nhc_war)
    fb.op('Mov', dst=hc_pri, src=s.f(RR_P_CAP_CAPPED))
    fb.op('Mov', dst=hc_val, src=s.f(48.0))
    fb.label(nhc_war)
    fb.label(nhc)

    cap_done = _uid('rcdn')
    for name in factions():
        nf = _uid('rcf')
        _is_fac(fb, b, cx, fac, name, nf)
        cat = FACTION_CATALOG[name]
        has_auth = cat['has_auth_prop']
        splits_cmd = cat['cp5_splits_cmd_post']
        has_fuel = cat['has_fusion']
        s1_lbl = _uid('rcs1')

        # --- Slot 0: primary CP / early Fuel / Command Post / HighCommand
        c_fuel = _uid('rcfl')
        fb.op('JFalse', cond=capped, offset=c_fuel)
        _avail_key(fb, b, res, s, name, K_CP5, c_fuel)
        _set_slot(fb, cx, s.s0, s, lit(K_CP5), lit(RR_P_CAP_CAPPED), lit(0.0), lit(0.0), lit(65.0), lit(EV_CAP_CP))
        fb.op('Mov', dst=s0_kind, src=k1)
        fb.op('JAlways', offset=s1_lbl)

        fb.label(c_fuel)
        c_cp5e = _uid('rcc5')
        if has_fuel:
            fb.op('JFalse', cond=dfuel_need, offset=c_cp5e)
            _avail_key(fb, b, res, s, name, K_FUSION, c_cp5e)
            _set_slot(fb, cx, s.s0, s, lit(K_FUSION), f_pri, lit(0.0), lit(_FUSION_DAYS), f_val, f_ev)
            fb.op('Mov', dst=s0_kind, src=k2)
            fb.op('JAlways', offset=s1_lbl)

        fb.label(c_cp5e)
        c_cmd = _uid('rccm')
        fb.op('JFalse', cond=cp5_early, offset=c_cmd)
        _avail_key(fb, b, res, s, name, K_CP5, c_cmd)
        _set_slot(fb, cx, s.s0, s, lit(K_CP5), lit(CAP_CP5_EARLY_PRIO), lit(0.0), lit(0.0), lit(58.0), lit(EV_CAP_CP))
        fb.op('Mov', dst=s0_kind, src=k1)
        fb.op('JAlways', offset=s1_lbl)

        fb.label(c_cmd)
        c_hc = _uid('rchc')
        if splits_cmd:
            fb.op('JFalse', cond=capped, offset=c_hc)
            _avail_key(fb, b, res, s, name, K_CMD_POST, c_hc)
            _set_slot(fb, cx, s.s0, s, lit(K_CMD_POST), lit(RR_P_CAP), lit(0.0), lit(_CMD_POST_DAYS), lit(46.0), lit(EV_CAP_CMD))
            fb.op('Mov', dst=s0_kind, src=k3)
            fb.op('JAlways', offset=s1_lbl)

        fb.label(c_hc)
        c_upk = _uid('rcup')
        fb.op('JFalse', cond=capped, offset=c_upk)
        _avail_key(fb, b, res, s, name, K_HIGH_CMD, c_upk)
        _set_slot(fb, cx, s.s0, s, lit(K_HIGH_CMD), hc_pri, lit(0.0), lit(0.0), hc_val, lit(EV_CAP_CP))
        if has_auth:
            n_ha = _uid('rcha')
            fb.op('JFalse', cond=auth_b, offset=n_ha)
            fb.op('JSGte', a=s.s0[2], b=s.f(_AUTH_CAP_PRIO), offset=n_ha)
            fb.op('Mov', dst=s.s0[2], src=s.f(_AUTH_CAP_PRIO))
            fb.label(n_ha)
        fb.op('Mov', dst=s0_kind, src=k4)
        fb.op('JAlways', offset=s1_lbl)

        fb.label(c_upk)
        # Army upkeep relief via Main_Command when fielding >= 30 CP and Solari net < 45
        fb.op('JSLt', a=snap.cp_used, b=s.f(30.0), offset=s1_lbl)
        fb.op('JSGte', a=snap.sol_net, b=s.f(45.0), offset=s1_lbl)
        _avail_key(fb, b, res, s, name, K_CMD_POST, s1_lbl)
        _set_slot(fb, cx, s.s0, s, lit(K_CMD_POST), lit(RR_P_CAP), lit(0.0), lit(_CMD_POST_DAYS), lit(40.0), lit(EV_CAP_CMD))
        fb.op('Mov', dst=s0_kind, src=k3)

        # --- Slot 1: secondary distinct cap candidate (early fuel, proactive CP5, Ecaz Command Post, Auth trait, HighCommand)
        fb.label(s1_lbl)
        s1_cp5 = _uid('rs1p')
        if has_fuel:
            fb.op('JEq', a=s0_kind, b=k2, offset=s1_cp5)
            fb.op('JFalse', cond=dfuel_need, offset=s1_cp5)
            _avail_key(fb, b, res, s, name, K_FUSION, s1_cp5)
            _set_slot(fb, cx, s.s1, s, lit(K_FUSION), f_pri, lit(0.0), lit(_FUSION_DAYS), f_val, f_ev)
            fb.op('JAlways', offset=cap_done)

        fb.label(s1_cp5)
        s1_cmd = _uid('rs1c')
        fb.op('JEq', a=s0_kind, b=k1, offset=s1_cmd)
        fb.op('JFalse', cond=cp5_early, offset=s1_cmd)
        _avail_key(fb, b, res, s, name, K_CP5, s1_cmd)
        _set_slot(fb, cx, s.s1, s, lit(K_CP5), lit(CAP_CP5_EARLY_PRIO), lit(0.0), lit(0.0), lit(58.0), lit(EV_CAP_CP))
        fb.op('JAlways', offset=cap_done)

        fb.label(s1_cmd)
        s1_au = _uid('rs1a')
        if splits_cmd:
            fb.op('JEq', a=s0_kind, b=k3, offset=s1_au)
            ok_ec = _uid('rsec')
            fb.op('JTrue', cond=capped, offset=ok_ec)
            fb.op('JSLt', a=snap.cp_used, b=s.f(30.0), offset=s1_au)
            fb.label(ok_ec)
            _avail_key(fb, b, res, s, name, K_CMD_POST, s1_au)
            _set_slot(fb, cx, s.s1, s, lit(K_CMD_POST), lit(RR_P_CAP), lit(0.0), lit(_CMD_POST_DAYS), lit(42.0), lit(EV_CAP_CMD))
            fb.op('JAlways', offset=cap_done)

        fb.label(s1_au)
        s1_hc = _uid('rs1h')
        if has_auth:
            # Bug 1 fix: ONLY Atreides / Ecaz / Fremen have TMilitaryPropaganda (`has_auth_prop == True`)
            fb.op('JEq', a=s0_kind, b=k4, offset=s1_hc)
            fb.op('JFalse', cond=auth_b, offset=s1_hc)
            _avail_key(fb, b, res, s, name, K_AUTH_PROP, s1_hc)
            _set_slot(fb, cx, s.s1, s, lit(K_AUTH_PROP), lit(RR_P_AUTH), lit(0.0), lit(0.0), lit(30.0), lit(EV_CAP_AUTH))
            fb.op('JAlways', offset=cap_done)

        fb.label(s1_hc)
        fb.op('JEq', a=s0_kind, b=k4, offset=cap_done)
        fb.op('JFalse', cond=capped, offset=cap_done)
        _avail_key(fb, b, res, s, name, K_HIGH_CMD, cap_done)
        _set_slot(fb, cx, s.s1, s, lit(K_HIGH_CMD), lit(RR_P_CAP2), lit(0.0), lit(0.0), lit(35.0), lit(EV_CAP_CP))
        fb.op('JAlways', offset=cap_done)
        fb.label(nf)

    fb.label(cap_done)
    _commit_owner(fb, b, cx, fac, CAP, s, now)


# ---- 3. campaign owner (slots 0 & 1)

def _emit_campaign_owner(fb, b, cx, fac, res, st, snap, now, gain, s):
    """CAMPAIGN owner:
      - Slot 0: `K_SIEGE` (Siege Incentives) with 1.5x divisor applied ONLY to future base-damage days
        (`eff_kd = asm_d + max(0, kd - asm_d) / gain`), plus pre-campaign prep (`plan_lvl >= 1` or
        `structs >= 6 & cp_used >= 30`).
      - Slot 1: `K_EQUIP_SLOT` (2nd equipment slot) with its own un-divided combat-readiness deadline
        (`days - asm_d` or `SOON_D`), NOT gated out by `V_RESP == 'none'`.
    """
    from rules.army import CP_SHORT

    _reset_slots(fb, s)
    f64 = cx.t('f64')
    want_siege = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=want_siege, value=True)
    pri_s, pri_g = fb.reg(f64), fb.reg(f64)
    dl_s, dl_g = fb.reg(f64), fb.reg(f64)
    use_s, val_s, val_g, ev_c = (fb.reg(f64) for _ in range(4))
    asm_d, days, kd, dmg_d, tmp = (fb.reg(f64) for _ in range(5))
    fb.op('Mov', dst=pri_s, src=s.f(RR_P_CAMPAIGN))
    fb.op('Mov', dst=pri_g, src=s.f(RR_P_CAMPAIGN))
    fb.op('Mov', dst=dl_s, src=s.f0)
    fb.op('Mov', dst=dl_g, src=s.f0)
    fb.op('Mov', dst=use_s, src=s.f(VP_ASM_D))
    fb.op('Mov', dst=val_s, src=s.f(65.0))
    fb.op('Mov', dst=val_g, src=s.f(58.0))
    fb.op('Mov', dst=ev_c, src=s.f(EV_CAMP_ACTIVE))
    fb.op('Mov', dst=asm_d, src=s.f(VP_ASM_D))

    prep_lbl, emit_lbl, wd_lbl = _uid('cmpr'), _uid('cmem'), _uid('cmwd')
    nvol_lbl, vlo_lbl, vdl_lbl = _uid('cmnv'), _uid('cmvl'), _uid('cmvd')

    fb.op('JSLt', a=snap.plan_lvl, b=b.const('i32', 2), offset=prep_lbl)
    ld = _bk_target(fb, b, cx, fac, prep_lbl)

    # Read campaign phase once to separate fresh assembly (`VP_ASM_D`) from in-flight muster/walk (`VP_ASM_MIN_D`)
    vpi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=vpi, src=s.i0)
    no_ph = _uid('cmnp')
    vbe = bks.camp_base(fb, b, cx, fac, ld, no_ph)
    vph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(vbe))
    fb.op('JNull', reg=vph, offset=no_ph)
    fb.op('SafeCast', dst=vpi, src=vph)
    fb.op('JSLt', a=vpi, b=s.i1, offset=no_ph)
    fb.op('Mov', dst=asm_d, src=s.f(VP_ASM_MIN_D))
    fb.op('Mov', dst=use_s, src=s.f(VP_ASM_MIN_D))
    fb.label(no_ph)

    fb.op('JFalse', cond=snap.plan_vol, offset=nvol_lbl)
    # Voluntary level-2 campaign
    fb.op('JSGte', a=vpi, b=s.i1, offset=vdl_lbl)
    fb.op('JSLt', a=snap.structs, b=b.const('i32', VOL_MATURE_STRUCTS), offset=vlo_lbl)
    fb.op('Mov', dst=pri_s, src=s.f(_VOL_MAT_SIEGE_PRIO))
    fb.op('Mov', dst=pri_g, src=s.f(_VOL_MAT_GEAR_PRIO))
    fb.op('JAlways', offset=vdl_lbl)
    fb.label(vlo_lbl)
    fb.op('Mov', dst=pri_s, src=s.f(_VOL_LO_PRIO))
    fb.op('Mov', dst=pri_g, src=s.f(_VOL_LO_PRIO))
    fb.op('JAlways', offset=vdl_lbl)

    # Non-voluntary level-2 campaign: split Bug-4 deadlines (Siege Incentives vs 2nd gear)
    fb.label(nvol_lbl)
    _map_val(fb, b, cx, _global_map(fb, b, cx, REAL_ETA), ld, emit_lbl, dst=days)
    fb.op('JSGte', a=days, b=s.f(ETA_MAX), offset=emit_lbl)
    fb.op('Mov', dst=pri_s, src=s.f(RR_P_CAMPAIGN_URG))
    fb.op('Mov', dst=pri_g, src=s.f(RR_P_CAMPAIGN))
    fb.op('Mov', dst=val_s, src=s.f(95.0))
    fb.op('Mov', dst=val_g, src=s.f(80.0))
    fb.op('Mov', dst=ev_c, src=s.f(EV_CAMP_URG))

    # Gear deadline (slot 1): un-divided combat-readiness horizon `days - asm_d` (or `days` if tighter)
    g_tight, g_cl = _uid('cmgt'), _uid('cmgc')
    fb.op('Sub', dst=tmp, a=days, b=asm_d)
    fb.op('JSGt', a=tmp, b=s.f0, offset=g_tight)
    fb.op('Mov', dst=tmp, src=days)
    fb.label(g_tight)
    fb.op('Mul', dst=dl_g, a=tmp, b=s.f(DAY))
    fb.op('Add', dst=dl_g, a=dl_g, b=now)
    fb.op('JSGte', a=dl_g, b=s.f1, offset=g_cl)
    fb.op('Mov', dst=dl_g, src=s.f1)
    fb.label(g_cl)

    # Siege deadline (slot 0): 1.5x divisor ONLY on future base-damage days `max(0, kd - asm_d)`
    no_kd, dmg_ok, s_cl = _uid('cmnk'), _uid('cmdo'), _uid('cmsc')
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_RAW), fac, no_kd, dst=kd)
    fb.op('Sub', dst=dmg_d, a=kd, b=asm_d)
    fb.op('JSGt', a=dmg_d, b=s.f0, offset=dmg_ok)
    fb.op('Mov', dst=dmg_d, src=s.f0)
    fb.label(dmg_ok)
    fb.op('SDiv', dst=dmg_d, a=dmg_d, b=_ratio(fb, b, gain))
    fb.op('Add', dst=tmp, a=asm_d, b=dmg_d)   # eff_kd = asm_d + dmg_d / 1.5
    fb.op('Sub', dst=tmp, a=days, b=tmp)
    fb.op('Mul', dst=dl_s, a=tmp, b=s.f(DAY))
    fb.op('Add', dst=dl_s, a=dl_s, b=now)
    fb.op('JSGte', a=dl_s, b=s.f1, offset=s_cl)
    fb.op('Mov', dst=dl_s, src=s.f1)
    fb.label(s_cl)
    fb.op('JAlways', offset=emit_lbl)

    fb.label(no_kd)
    fb.op('Mov', dst=dl_s, src=dl_g)
    fb.op('JAlways', offset=emit_lbl)

    # Pre-campaign prep: `plan_lvl >= 1` OR (`structs >= 6` & `cp_used >= 30`), any faction, any V_RESP
    fb.label(prep_lbl)
    prep_l1, prep_ok = _uid('cmpl1'), _uid('cmpok')
    fb.op('JSGte', a=snap.plan_lvl, b=s.i1, offset=prep_l1)
    fb.op('JSLt', a=snap.structs, b=b.const('i32', PREP_MIN_STRUCTS), offset=wd_lbl)
    fb.op('JSLt', a=snap.cp_used, b=s.f(PREP_MIN_CP_USED), offset=wd_lbl)
    fb.op('Mov', dst=pri_s, src=s.f(RR_P_GROW))
    fb.op('Mov', dst=pri_g, src=s.f(RR_P_GROW))
    ncp_p = _uid('cmcp')
    fb.op('JSGte', a=snap.cp_free, b=b.const('f64', CP_SHORT), offset=ncp_p)
    fb.op('Mov', dst=pri_g, src=s.f(46.0))
    fb.label(ncp_p)
    fb.op('Mov', dst=val_s, src=s.f(44.0))
    fb.op('Mov', dst=val_g, src=s.f(48.0))
    fb.op('Mov', dst=ev_c, src=s.f(EV_CAMP_PREP))
    fb.op('JAlways', offset=prep_ok)

    fb.label(prep_l1)
    fb.op('Mov', dst=pri_s, src=s.f(46.0))
    fb.op('Mov', dst=pri_g, src=s.f(46.0))
    fb.op('Mov', dst=val_s, src=s.f(48.0))
    fb.op('Mov', dst=val_g, src=s.f(52.0))
    fb.op('Mov', dst=ev_c, src=s.f(EV_CAMP_PREP))
    fb.label(prep_ok)
    # Never speculatively prep K_SIEGE while winning peacefully (V_RESP is 'lead' or 'accelerate')
    # without an active level-2 base-kill commitment.
    vr_ok, vr_no = _uid('cmvo'), _uid('cmvx')
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_RESP), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=vr_ok)
    resp_s = b.cast(rv, 'String')
    for lit_s in ('lead', 'accelerate'):
        fb.op('JEq', a=b.call('String.__compare', resp_s, fb.dyn(fb.string(lit_s))), b=s.i0, offset=vr_no)
    fb.op('JAlways', offset=vr_ok)
    fb.label(vr_no)
    fb.op('Bool', dst=want_siege, value=False)
    fb.label(vr_ok)

    # Shared voluntary / prep race-horizon deadline from SOON_D
    fb.label(vdl_lbl)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.SOON_D), st, emit_lbl, dst=days)
    fb.op('JSGte', a=days, b=s.f(ETA_MAX), offset=emit_lbl)
    fb.op('Mul', dst=dl_s, a=days, b=s.f(DAY))
    fb.op('Add', dst=dl_s, a=dl_s, b=now)
    v_cl = _uid('cmvc')
    fb.op('JSGte', a=dl_s, b=s.f1, offset=v_cl)
    fb.op('Mov', dst=dl_s, src=s.f1)
    fb.label(v_cl)
    fb.op('Mov', dst=dl_g, src=dl_s)

    # Populate slot 0 (K_SIEGE) & slot 1 (K_EQUIP_SLOT) per faction when unresearched
    fb.label(emit_lbl)
    camp_done = _uid('cmdn')
    for name in factions():
        nf = _uid('cmf')
        _is_fac(fb, b, cx, fac, name, nf)
        s1_c = _uid('cms1')
        if FACTION_CATALOG[name]['has_siege']:
            fb.op('JFalse', cond=want_siege, offset=s1_c)
            _avail_key(fb, b, res, s, name, K_SIEGE, s1_c)
            _set_slot(fb, cx, s.s0, s, lit(K_SIEGE), pri_s, dl_s, use_s, val_s, ev_c)
        fb.label(s1_c)
        _avail_key(fb, b, res, s, name, K_EQUIP_SLOT, camp_done)
        _set_slot(fb, cx, s.s1, s, lit(K_EQUIP_SLOT), pri_g, dl_g, lit(2.0), val_g, ev_c)
        fb.op('JAlways', offset=camp_done)
        fb.label(nf)

    fb.label(wd_lbl)
    fb.label(camp_done)
    _commit_owner(fb, b, cx, fac, CAMPAIGN, s, now)


# ---- 4. grow owner (slots 0 & 1 — economic foundations + faction opportunities)

def _emit_foundation_ladder(fb, b, cx, res, snap, fuel_ready, s, name, min_st_regs, done_lbl):
    """Emit Slot 0 economic foundation ladder for faction `name` (defers <= RR_P_CORRINO_LATE while `fuel_ready`)."""
    for ki, prio, use_d, val_d, ev_code in _GROW_FOUNDATIONS[name]:
        nxt = _uid('rgn')
        if prio <= float(RR_P_CORRINO_LATE):
            fb.op('JTrue', cond=fuel_ready, offset=nxt)
        if ki == K_GRIDEX:
            fb.op('JSLt', a=snap.structs, b=min_st_regs[GRIDEX_MIN_STRUCTS], offset=nxt)
            fb.op('JSGte', a=snap.sol_net, b=s.f(GRIDEX_MAX_SOL_NET), offset=nxt)
        min_st = _GROW_MIN_STRUCTS.get((name, ki))
        if min_st is not None:
            fb.op('JSLt', a=snap.structs, b=min_st_regs[min_st], offset=nxt)
        _avail_key(fb, b, res, s, name, ki, nxt)
        _set_slot(fb, cx, s.s0, s, lit(ki), lit(prio), lit(0.0), lit(use_d), lit(val_d), lit(ev_code))
        fb.op('JAlways', offset=done_lbl)
        fb.label(nxt)


def _try_opp_slot1(fb, b, cx, res, s, name, ki, prio, use_d, val_d, ev_code, next_lbl, done_lbl):
    """Try posting `ki` into Slot 1 if distinct from Slot 0 and still present in `res`."""
    fb.op('JEq', a=s.s0[1], b=s.f(ki), offset=next_lbl)
    _avail_key(fb, b, res, s, name, ki, next_lbl)
    _set_slot(fb, cx, s.s1, s, lit(ki), prio, lit(0.0), use_d, val_d, ev_code)
    fb.op('JAlways', offset=done_lbl)


def _emit_grow_owner(fb, b, cx, fac, res, snap, pass_live, fuel_ready, now, s):
    """GROW owner: Slot 0 core economic foundation; Slot 1 live faction opportunity for all 7 factions."""
    from rules.army import CP_SHORT
    from rules.deploybase import DEPLOY_RES_MAP

    _reset_slots(fb, s)
    bl = cx.t('bool')
    capped = fb.reg(bl)
    db_saving = fb.reg(bl)
    asn_act = fb.reg(bl)
    asn_cell_pri = fb.reg(cx.t('f64'))
    fb.op('Bool', dst=capped, value=False)
    fb.op('Bool', dst=db_saving, value=False)
    fb.op('Bool', dst=asn_act, value=False)
    fb.op('Mov', dst=asn_cell_pri, src=s.f(ASN_CELL_SPEC_PRIO))
    ncp, ndb = _uid('rgcp'), _uid('rgdb')
    fb.op('JSGte', a=snap.cp_free, b=b.const('f64', CP_SHORT), offset=ncp)
    fb.op('Bool', dst=capped, value=True)
    fb.label(ncp)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, DEPLOY_RES_MAP), fb.dyn(fac)), offset=ndb)
    fb.op('Bool', dst=db_saving, value=True)
    fb.label(ndb)
    asn_t_no, asn_d = _uid('rgat'), _uid('rgad')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(fac)), offset=asn_t_no)
    fb.op('Bool', dst=asn_act, value=True)
    fb.label(asn_t_no)
    aspm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=aspm, offset=asn_d)
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinating', aspm), offset=asn_d)
    fb.op('Bool', dst=asn_act, value=True)
    fb.op('Mov', dst=asn_cell_pri, src=s.f(ASN_CELL_PRIO))
    fb.label(asn_d)

    i2, i4, i5, i6, i7 = (b.const('i32', v) for v in (2, 4, 5, 6, 7))
    min_st_regs = {4: i4, 5: i5, 6: i6}
    for ms in sorted(set(_GROW_MIN_STRUCTS.values())):
        if ms not in min_st_regs:
            min_st_regs[ms] = b.const('i32', ms)
    grow_done = _uid('rgdn')

    for name in factions():
        nf = _uid('rgf')
        _is_fac(fb, b, cx, fac, name, nf)
        opp_lbl = _uid('rgop')
        # Active assassination push: Slot 0 boosts Assassin auth (K_ASN_UNIT: SpyingLogistic / Vernius PhysicalWiring)
        # if unresearched, else falls through to the faction's foundation ladder; Slot 1 boosts K_ASN_CELL ahead of generic opps.
        asn_s0_no = _uid('rgas0')
        fb.op('JFalse', cond=asn_act, offset=asn_s0_no)
        _avail_key(fb, b, res, s, name, K_ASN_UNIT, asn_s0_no)
        _set_slot(fb, cx, s.s0, s, lit(K_ASN_UNIT), lit(ASN_SPY_PRIO), lit(0.0), lit(0.0), lit(ASN_SPY_VAL), lit(EV_GROW_ASN))
        fb.op('JAlways', offset=opp_lbl)
        fb.label(asn_s0_no)
        _emit_foundation_ladder(fb, b, cx, res, snap, fuel_ready, s, name, min_st_regs, opp_lbl)
        fb.label(opp_lbl)
        if candidates(name, KEYS[K_ASN_CELL]):
            asn_s1_no = _uid('rgas1')
            fb.op('JFalse', cond=asn_act, offset=asn_s1_no)
            _try_opp_slot1(fb, b, cx, res, s, name, K_ASN_CELL, asn_cell_pri, lit(0.0), lit(ASN_CELL_VAL), lit(EV_GROW_ASN), asn_s1_no, grow_done)
            fb.label(asn_s1_no)

        if name == 'Corrino':
            # GroundCommand (Parallel Training: +2 TrainingSlot, Main_MilitaryAcademy, +1 Guild agent slot)
            # pulled earlier once structs >= 5 or CP-capped (beats late core fillers & Monument).
            n_gnd, n_dip, n_mon = _uid('rcg'), _uid('rcd'), _uid('rcm')
            ok_gnd = _uid('rcgo')
            fb.op('JTrue', cond=capped, offset=ok_gnd)
            fb.op('JSLt', a=snap.structs, b=i5, offset=n_gnd)
            fb.label(ok_gnd)
            _try_opp_slot1(fb, b, cx, res, s, name, K_CORR_GND, lit(CORR_GND_EARLY_PRIO), lit(1.0), lit(54.0), lit(EV_GROW_OPP), n_gnd, grow_done)
            fb.label(n_gnd)
            # Elevate K_MONUMENT to 47.5 once structs >= 7 or Base #2 deployed (countAllMainBases >= 2)
            n_mon_hi, ok_mon_hi = _uid('rcmh'), _uid('rcmo')
            fb.op('JSGte', a=snap.structs, b=i7, offset=ok_mon_hi)
            fb.op('JSLt', a=b.call('ent.Faction.countAllMainBases', fac), b=i2, offset=n_mon_hi)
            fb.label(ok_mon_hi)
            _try_opp_slot1(fb, b, cx, res, s, name, K_MONUMENT, lit(CORR_MON_B2_PRIO), lit(_MONUMENT_DAYS), lit(50.0), lit(EV_GROW_MONUMENT), n_mon_hi, grow_done)
            fb.label(n_mon_hi)
            fb.op('JTrue', cond=db_saving, offset=n_mon)
            fb.op('JTrue', cond=fuel_ready, offset=n_mon)
            fb.op('JSLt', a=snap.sol_net, b=s.f(50.0), offset=n_mon)
            _try_opp_slot1(fb, b, cx, res, s, name, K_CORR_DIP, lit(RR_P_CORRINO_LATE), lit(3.0), lit(30.0), lit(EV_GROW_CORR_LATE), n_dip, grow_done)
            fb.label(n_dip)
            fb.label(n_mon)
            n_gnd2 = _uid('rcg2')
            fb.op('JSLt', a=snap.structs, b=i5, offset=n_gnd2)
            _try_opp_slot1(fb, b, cx, res, s, name, K_MONUMENT, lit(42.5), lit(_MONUMENT_DAYS), lit(44.0), lit(EV_GROW_MONUMENT), n_gnd2, grow_done)
            fb.label(n_gnd2)
            _try_opp_slot1(fb, b, cx, res, s, name, K_CORR_GND, lit(RR_P_CORRINO_LATE), lit(2.0), lit(36.0), lit(EV_GROW_OPP), grow_done, grow_done)

        elif name == 'Smugglers':
            # Compare OrganizedLooting (+30% pillage + drones) vs UnderworldBosses (cheaper truce HQs)
            n_lt, n_bs, n_lt2 = _uid('rsl'), _uid('rsb'), _uid('rsl2')
            fb.op('JSLt', a=snap.cp_used, b=s.f(20.0), offset=n_lt)
            lt_pr, lt_val = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
            fb.op('Mov', dst=lt_pr, src=s.f(43.5))
            fb.op('Mov', dst=lt_val, src=s.f(40.0))
            n_ls = _uid('rsls')
            fb.op('JSGte', a=snap.sol_net, b=s.f(40.0), offset=n_ls)
            fb.op('Mov', dst=lt_pr, src=s.f(44.5))
            fb.op('Mov', dst=lt_val, src=s.f(46.0))
            fb.label(n_ls)
            _try_opp_slot1(fb, b, cx, res, s, name, K_SMUG_LOOT, lt_pr, lit(2.0), lt_val, lit(EV_GROW_OPP), n_lt, grow_done)
            fb.label(n_lt)
            _try_opp_slot1(fb, b, cx, res, s, name, K_SMUG_BOSS, lit(44.0), lit(2.0), lit(42.0), lit(EV_GROW_OPP), n_bs, grow_done)
            fb.label(n_bs)
            _try_opp_slot1(fb, b, cx, res, s, name, K_SMUG_LOOT, lit(42.0), lit(3.0), lit(36.0), lit(EV_GROW_OPP), n_lt2, grow_done)
            fb.label(n_lt2)

        elif name == 'Fremen':
            # Freedom Fighters (SpreadingTheFaith) when Solari carry is tight vs Desert Wisdom (SpiceHegemony)
            n_fa, n_hg, n_fa2 = _uid('rff'), _uid('rfh'), _uid('rff2')
            fb.op('JSGte', a=snap.sol_net, b=s.f(30.0), offset=n_fa)
            _try_opp_slot1(fb, b, cx, res, s, name, K_FREM_FAITH, lit(44.5), lit(0.0), lit(48.0), lit(EV_GROW_OPP), n_fa, grow_done)
            fb.label(n_fa)
            fb.op('JSLt', a=snap.structs, b=i4, offset=n_hg)
            _try_opp_slot1(fb, b, cx, res, s, name, K_FREM_HEG, lit(44.5), lit(0.0), lit(48.0), lit(EV_GROW_OPP), n_hg, grow_done)
            fb.label(n_hg)
            _try_opp_slot1(fb, b, cx, res, s, name, K_FREM_FAITH, lit(43.0), lit(0.0), lit(38.0), lit(EV_GROW_OPP), n_fa2, grow_done)
            fb.label(n_fa2)

        elif name == 'Harkonnen':
            # First eligible pick owns this slot. Surface Martial Economy before lower-priority
            # options. A live special still posts its independent Workshop request via PASSIVE.
            n_mt, n_sym, n_bt = _uid('rhm'), _uid('rhs'), _uid('rhb')
            fb.op('JSLt', a=snap.structs, b=i5, offset=n_mt)
            _try_opp_slot1(fb, b, cx, res, s, name, K_HARK_MARTIAL, lit(46.5), lit(2.0), lit(42.0), lit(EV_GROW_OPP), n_mt, grow_done)
            fb.label(n_mt)
            fb.op('JFalse', cond=pass_live, offset=n_sym)
            fb.op('JSLt', a=snap.structs, b=i5, offset=n_sym)
            _try_opp_slot1(fb, b, cx, res, s, name, K_HARK_SYM, lit(44.5), lit(_WORKSHOP_DAYS), lit(46.0), lit(EV_GROW_OPP), n_sym, grow_done)
            fb.label(n_sym)
            fb.op('JSLt', a=snap.cp_used, b=s.f(20.0), offset=n_bt)
            _try_opp_slot1(fb, b, cx, res, s, name, K_HARK_BUTCH, lit(43.5), lit(1.0), lit(40.0), lit(EV_GROW_OPP), n_bt, grow_done)
            fb.label(n_bt)

        elif name == 'Atreides':
            # Local Community (AtreidesMerchants) when Plascrete is tight; Air Network (UnderstandTheBeauty) at 6+ structs
            n_mc, n_bt, n_mc2 = _uid('ram'), _uid('rab'), _uid('ram2')
            fb.op('JSGte', a=snap.pc_net, b=s.f(20.0), offset=n_mc)
            _try_opp_slot1(fb, b, cx, res, s, name, K_ATR_MERC, lit(44.5), lit(1.0), lit(46.0), lit(EV_GROW_OPP), n_mc, grow_done)
            fb.label(n_mc)
            fb.op('JSLt', a=snap.structs, b=i6, offset=n_bt)
            _try_opp_slot1(fb, b, cx, res, s, name, K_ATR_BEAUTY, lit(43.5), lit(4.0), lit(38.0), lit(EV_GROW_OPP), n_bt, grow_done)
            fb.label(n_bt)
            _try_opp_slot1(fb, b, cx, res, s, name, K_ATR_MERC, lit(43.0), lit(2.0), lit(38.0), lit(EV_GROW_OPP), n_mc2, grow_done)
            fb.label(n_mc2)

        elif name == 'Ecaz':
            # ArtisticAspirations once villages are built up (4+ structs)
            n_ea = _uid('rea')
            fb.op('JSLt', a=snap.structs, b=i4, offset=n_ea)
            _try_opp_slot1(fb, b, cx, res, s, name, K_ECAZ_ART, lit(44.0), lit(2.0), lit(44.0), lit(EV_GROW_OPP), n_ea, grow_done)
            fb.label(n_ea)

        elif name == 'Vernius':
            # WaterBatteries when fuel is tight vs TechnologicalExchange (+2 Knowledge per truce)
            n_wb, n_ex, n_wb2 = _uid('rvw'), _uid('rvx'), _uid('rvw2')
            fb.op('JSGte', a=snap.fc_net, b=s.f(15.0), offset=n_wb)
            _try_opp_slot1(fb, b, cx, res, s, name, K_VERN_WBAT, lit(44.5), lit(1.0), lit(48.0), lit(EV_GROW_OPP), n_wb, grow_done)
            fb.label(n_wb)
            _try_opp_slot1(fb, b, cx, res, s, name, K_VERN_EXCH, lit(44.0), lit(2.0), lit(42.0), lit(EV_GROW_OPP), n_ex, grow_done)
            fb.label(n_ex)
            _try_opp_slot1(fb, b, cx, res, s, name, K_VERN_WBAT, lit(43.0), lit(2.0), lit(38.0), lit(EV_GROW_OPP), n_wb2, grow_done)
            fb.label(n_wb2)

        fb.op('JAlways', offset=grow_done)
        fb.label(nf)

    fb.label(grow_done)
    _commit_owner(fb, b, cx, fac, GROW, s, now)


# ---- public HL helper builder

def build_research_producers(cx, helpers, new_ids):
    """Build standalone HL helper `(fac, res, dvl, now) -> void` that populates all non-defend research candidates."""
    gain = effect_gain(BONUS)
    fb = FB(cx, [
        cx.t('ent.Faction'),
        cx.t('haxe.ds.StringMap'),
        cx.t('logic.faction.Developments'),
        cx.t('f64'),
    ], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')

    snap = emit_snap(fb, b, cx, 0, st, 3)
    s = _Scratch(fb, b, cx)

    fuel_ready = _emit_fuel_tech_boost(fb, b, cx, 0, 1, 2, snap, s)
    pass_live = _emit_passive_pass(fb, b, cx, helpers, 0, 1, st, snap, 3, s)
    _emit_choam_pass(fb, b, cx, helpers, 0, 1, st, snap, 3, s)
    _emit_cap_owner(fb, b, cx, 0, 1, snap, 3, s)
    _emit_campaign_owner(fb, b, cx, 0, 1, st, snap, 3, gain, s)
    _emit_grow_owner(fb, b, cx, 0, 1, snap, pass_live, fuel_ready, 3, s)

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


__all__ = [
    'CHOAM_REQ_MIN_SHARES', 'CHOAM_REQ_DEEP_SHARES', 'CHOAM_REQ_MAX_ETA', 'CHOAM_REQ_MIN_SOL',
    'VOL_MATURE_STRUCTS',
    'CAP_FUEL_MIN', 'CAP_FUEL_EARLY', 'CAP_HC_PEACE_PRIO', 'ECON_MULT_PRIO',
    'PREP_MIN_STRUCTS', 'PREP_MIN_CP_USED',
    'EV_NONE', 'EV_PASSIVE_SPEC', 'EV_CHOAM_PLAN',
    'EV_CAP_CP', 'EV_CAP_FUEL', 'EV_CAP_FUEL_EARLY', 'EV_CAP_CMD', 'EV_CAP_AUTH',
    'EV_CAMP_URG', 'EV_CAMP_ACTIVE', 'EV_CAMP_PREP',
    'EV_GROW_CORE', 'EV_GROW_OPP', 'EV_GROW_CORR_CORE', 'EV_GROW_CORR_LATE',
    'EV_GROW_MONUMENT', 'EV_GROW_ECON', 'EV_GROW_ASN',
    'ASN_SPY_PRIO', 'ASN_CELL_PRIO', 'ASN_CELL_SPEC_PRIO',
    'GRIDEX_MIN_STRUCTS', 'GRIDEX_MAX_SOL_NET',
    'build_research_producers',
]
