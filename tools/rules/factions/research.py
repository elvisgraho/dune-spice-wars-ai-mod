"""Growth research by faction. Each slot offers the first eligible, unresearched goal.

Foundations and opportunities run independently. The selector still prices the
prerequisite path and compares the winning offers with other research owners.
Each offer lists key, priority, days until first use and value per day.
Guards emit runtime checks. Fallbacks run after all regular opportunities miss.
"""
from dataclasses import dataclass
from typing import Callable

from rules.common import _uid
from rules.research.catalog import (
    BUILDINGS, CHOAM_BRANCH, FUSION_PLANT, HARVESTER_WORKS, INTEL_AGENCY, MONUMENT, PASSIVE_BUILDING, SPICE_SILOS,
    K_ANNEX_ALL, K_ANNEX_COST, K_ATR_BEAUTY, K_ATR_CULT, K_ATR_MERC,
    K_CORR_ADMIN, K_CORR_DIP, K_CORR_GND, K_CORR_RES, K_CORR_SPY, K_CORR_TAX, K_CP5,
    K_ECAZ_ART, K_ECAZ_MYTHOS, K_ECAZ_NATIVE, K_ECAZ_POLART, K_ECAZ_STAND, K_ECAZ_TOUR,
    K_FREM_DUNE, K_FREM_FAITH, K_FREM_HEG, K_FREM_SKY, K_FREM_TREK, K_FUSION, K_GRIDEX,
    K_HARK_BUTCH, K_HARK_FEAR, K_HARK_MARTIAL, K_HARK_SYM,
    K_INTEL_AGENCY, K_KNOW, K_MOD_PARTS, K_MONUMENT, K_SMUG_AEGIS, K_SMUG_BOSS,
    K_SMUG_CONT, K_SMUG_CRIM, K_SMUG_GUER, K_SMUG_LOOT, K_SMUG_UNDR, K_VERN_AUTODEF,
    K_VERN_EXCH, K_VERN_HOLISTIC, K_VERN_NEURAL, K_VERN_SEQ,
    K_VERN_SPICE, K_VERN_WBAT,
)
from rules.research.state import RR_P_CORRINO_CORE, RR_P_CORRINO_LATE, RR_P_GROW

EV_GROW_CORE = 30.0
EV_GROW_OPP = 31.0
EV_GROW_CORR_CORE = 32.0
EV_GROW_CORR_LATE = 33.0
EV_GROW_MONUMENT = 34.0
EV_GROW_ECON = 35.0
ECON_MULT_PRIO = 47.0  # economic multipliers ahead of routine growth
WORKSHOP_DAYS = float(BUILDINGS[PASSIVE_BUILDING]['build_days'])
MONUMENT_DAYS = float(BUILDINGS[MONUMENT]['build_days'])
SILOS_DAYS = float(BUILDINGS[SPICE_SILOS]['build_days'])
HARV_WORKS_DAYS = float(BUILDINGS[HARVESTER_WORKS]['build_days'])
BRANCH_DAYS = float(BUILDINGS[CHOAM_BRANCH]['build_days'])
AGENCY_DAYS = float(BUILDINGS[INTEL_AGENCY]['build_days'])
FUSION_DAYS = float(BUILDINGS[FUSION_PLANT]['build_days'])


@dataclass(frozen=True)
class Offer:
    key: int
    priority: float
    use_days: float
    value: float
    evidence: float = EV_GROW_OPP
    when: Callable | None = None
    # (net Solari below, replacement priority, replacement value)
    low_income: tuple[float, float, float] | None = None


@dataclass(frozen=True)
class Plan:
    foundations: tuple[Offer, ...]
    opportunities: tuple[Offer, ...]
    fallbacks: tuple[Offer, ...] = ()


@dataclass(frozen=True)
class Growth:
    """Registers available to opportunity guards, initialized before faction dispatch."""
    fb: object
    b: object
    fac: int
    snap: object
    numbers: dict
    counts: dict
    capped: int
    saving_base: int
    fuel_ready: int
    passive: int

    def count(self, n):
        # A new threshold must also work without editing the shared register pool.
        return self.counts[n] if n in self.counts else self.b.const('i32', n)

    def number(self, value):
        return self.numbers[value] if value in self.numbers else self.b.const('f64', value)


def structures(n):
    def check(g, skip):
        g.fb.op('JSLt', a=g.snap.structs, b=g.count(n), offset=skip)
    return check


def below(resource, threshold):
    def check(g, skip):
        g.fb.op('JSGte', a=getattr(g.snap, resource), b=g.number(threshold), offset=skip)
    return check


def deployed_army(g, skip):
    g.fb.op('JSLt', a=g.snap.cp_used, b=g.number(20), offset=skip)


def workshop_ready(g, skip):
    g.fb.op('JFalse', cond=g.passive, offset=skip)
    structures(5)(g, skip)


def training_needed(g, skip):
    ready = _uid('rcgo')
    g.fb.op('JTrue', cond=g.capped, offset=ready)
    structures(5)(g, skip)
    g.fb.label(ready)


def expanded_empire(g, skip):
    ready = _uid('rcmo')
    g.fb.op('JSGte', a=g.snap.structs, b=g.count(7), offset=ready)
    g.fb.op('JSLt', a=g.b.call('ent.Faction.countAllMainBases', g.fac), b=g.count(2), offset=skip)
    g.fb.label(ready)


def spare_income(g, skip):
    g.fb.op('JTrue', cond=g.saving_base, offset=skip)
    g.fb.op('JTrue', cond=g.fuel_ready, offset=skip)
    g.fb.op('JSLt', a=g.snap.sol_net, b=g.number(50), offset=skip)


# Common foundation offers. Order in each plan determines which becomes visible.
GROW = float(RR_P_GROW)
CORE = float(RR_P_CORRINO_CORE)
LATE = float(RR_P_CORRINO_LATE)
DIALECT = Offer(K_ANNEX_ALL, GROW, 1, 54, EV_GROW_CORE)
KNOWLEDGE = Offer(K_KNOW, GROW, 0, 52, EV_GROW_CORE)
SILOS = Offer(K_MOD_PARTS, ECON_MULT_PRIO, SILOS_DAYS, 54, EV_GROW_ECON)
AGENCY = Offer(K_INTEL_AGENCY, GROW, AGENCY_DAYS, 48, EV_GROW_CORE)
LOGISTICS = Offer(K_ANNEX_COST, GROW, 2, 44, EV_GROW_CORE)
BRANCH = Offer(K_GRIDEX, ECON_MULT_PRIO, BRANCH_DAYS, 48, EV_GROW_ECON)

PLANS = {
    'Harkonnen': Plan(
        (DIALECT, KNOWLEDGE, Offer(K_HARK_FEAR, GROW, 1, 46), SILOS, BRANCH, AGENCY, LOGISTICS),
        (   # A live special also posts an independent Workshop request through PASSIVE.
            Offer(K_HARK_MARTIAL, 48.0, 2, 42, when=structures(4)),
            Offer(K_HARK_SYM, 44.5, WORKSHOP_DAYS, 46, when=workshop_ready),
            Offer(K_HARK_BUTCH, 43.5, 1, 40, when=deployed_army),
        ),
    ),
    'Atreides': Plan(
        (DIALECT, KNOWLEDGE, Offer(K_ATR_CULT, GROW, 3, 44), SILOS, AGENCY, BRANCH),
        (
            Offer(K_ATR_MERC, 44.5, 1, 46, when=below('pc_net', 20)),
            Offer(K_ATR_BEAUTY, 43.5, 4, 38, when=structures(6)),
            Offer(K_ATR_MERC, 43, 2, 38),
        ),
    ),
    'Corrino': Plan(
        (
            Offer(K_CORR_ADMIN, CORE, 0, 60, EV_GROW_CORR_CORE),
            Offer(K_MOD_PARTS, CORE, SILOS_DAYS, 58, EV_GROW_ECON),
            Offer(K_CORR_RES, CORE, 0, 56, EV_GROW_CORR_CORE),
            Offer(K_CORR_TAX, CORE, 0, 54, EV_GROW_CORR_CORE),
            Offer(K_CORR_SPY, CORE, AGENCY_DAYS, 52, EV_GROW_CORR_CORE),
            Offer(K_GRIDEX, CORE, BRANCH_DAYS, 50, EV_GROW_ECON),
            Offer(K_MONUMENT, 45.5, MONUMENT_DAYS, 46, EV_GROW_MONUMENT, structures(5)),
            Offer(K_ANNEX_COST, LATE, 2, 34, EV_GROW_CORR_LATE),
        ),
        (
            Offer(K_CORR_GND, 49, 1, 54, when=training_needed),
            Offer(K_MONUMENT, 47.5, MONUMENT_DAYS, 50, EV_GROW_MONUMENT, expanded_empire),
            Offer(K_CORR_DIP, LATE, 3, 30, EV_GROW_CORR_LATE, spare_income),
        ),
        (
            Offer(K_MONUMENT, 42.5, MONUMENT_DAYS, 44, EV_GROW_MONUMENT, structures(5)),
            Offer(K_CORR_GND, LATE, 2, 36),
        ),
    ),
    'Ecaz': Plan(
        (DIALECT, KNOWLEDGE, Offer(K_ECAZ_NATIVE, GROW, 1, 48), SILOS, AGENCY, LOGISTICS, BRANCH),
        (
            Offer(K_ECAZ_ART, 45.0, 2, 46, when=structures(4)),
            Offer(K_ECAZ_TOUR, 44.5, 2, 46, when=structures(5)),
            Offer(K_ECAZ_MYTHOS, 44.5, 0, 44, when=deployed_army),
            Offer(K_ECAZ_STAND, 44.0, 1, 44, when=deployed_army),
            Offer(K_ECAZ_POLART, 43.0, 2, 40, when=structures(6)),
        ),
    ),
    'Fremen': Plan(
        (DIALECT, Offer(K_FREM_DUNE, GROW, 0, 52, EV_GROW_CORE),
         Offer(K_FREM_SKY, GROW, 0, 50, EV_GROW_CORE),
         SILOS, AGENCY, Offer(K_ANNEX_COST, GROW, 2, 46, EV_GROW_CORE),
         Offer(K_FREM_HEG, 44, 0, 44), BRANCH),
        (
            Offer(K_FREM_TREK, 45.0, 0, 46, when=deployed_army),
            Offer(K_FREM_FAITH, 44.5, 0, 48, when=below('sol_net', 30)),
            Offer(K_FREM_HEG, 44.5, 0, 48, when=structures(4)),
            Offer(K_FREM_FAITH, 43, 0, 38),
            Offer(K_FREM_TREK, 42.5, 0, 40),
        ),
    ),
    'Smugglers': Plan(
        (Offer(K_SMUG_CRIM, GROW, 0, 54, EV_GROW_CORE), KNOWLEDGE,
         Offer(K_SMUG_UNDR, ECON_MULT_PRIO, 2, 50, EV_GROW_ECON),
         Offer(K_SMUG_AEGIS, GROW, 3, 46),
         Offer(K_MOD_PARTS, ECON_MULT_PRIO, HARV_WORKS_DAYS, 52, EV_GROW_ECON),
         AGENCY, BRANCH, Offer(K_SMUG_BOSS, 43, 2, 38)),
        (
            Offer(K_SMUG_LOOT, 47.5, 1, 50, when=deployed_army),
            Offer(K_SMUG_GUER, 45.0, 0, 46, when=structures(3)),
            Offer(K_SMUG_CONT, 44.5, 1, 48, when=structures(6)),
            Offer(K_SMUG_BOSS, 44, 2, 42),
            Offer(K_SMUG_LOOT, 43.0, 2, 40),
        ),
    ),
    'Vernius': Plan(
        (Offer(K_VERN_SEQ, GROW, 0, 56), KNOWLEDGE, Offer(K_VERN_NEURAL, 45.0, 1, 52),
         SILOS, AGENCY, LOGISTICS, BRANCH),
        (
            Offer(K_VERN_WBAT, 49.5, 0, 60, EV_GROW_ECON, when=below('fc_net', 12)),
            Offer(K_CP5, 48.5, 0, 56, EV_GROW_ECON, when=below('fc_net', 12)),
            Offer(K_FUSION, 48.0, FUSION_DAYS, 56, EV_GROW_ECON, when=below('fc_net', 8)),
            Offer(K_VERN_EXCH, 45.5, 1, 50),
            Offer(K_VERN_WBAT, 46.5, 0, 54, EV_GROW_ECON, when=structures(4)),
            Offer(K_VERN_HOLISTIC, 44.5, 1, 46, when=structures(4)),
            Offer(K_VERN_SPICE, 45.0, 1, 50, when=structures(5)),
            Offer(K_VERN_AUTODEF, 44.5, 0, 48, when=structures(5)),
            Offer(K_VERN_WBAT, 43.0, 2, 38),
        ),
    ),
}
