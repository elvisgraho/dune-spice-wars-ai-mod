"""Compatibility facade for the `rules.research` package.

Re-exports public symbols required by `behave.py`, `econ.py`, `annex/focus.py`,
`test_research_steer.py`, and `campaign_probe.py` from `catalog`, `state`, `obs`, and `select`.
"""
from rules.research.catalog import (
    BONUS, BUILDINGS, CAMPAIGN, CAP, CAP_FUEL_KEY, CAP_STAGES, CHOAM, CHOAM_TECHS, DEFEND,
    DEFENSE_KEYS, DEV_SCALE, DEV_STEPS_PER_TIER, FACTION_CATALOG, FACTION_OPPORTUNITY_KEYS,
    GROW, GROW_CORRINO_CORE, GROW_CORRINO_LATE, GROW_EXTRA, GROW_ORDER,
    K_ANNEX_ALL, K_ANNEX_COST, K_ATR_BEAUTY, K_ATR_CULT, K_ATR_MERC, K_AUTH_PROP,
    K_BORDER_DEF, K_CHOAM_SUP, K_CMD_POST, K_CORR_ADMIN, K_CORR_DIP, K_CORR_GND,
    K_CORR_RES, K_CORR_SPY, K_CORR_TAX, K_COUNTER_M, K_CP5, K_ECAZ_ART, K_ECAZ_MYTHOS,
    K_ECAZ_NATIVE, K_ECAZ_POLART, K_ECAZ_STAND, K_ECAZ_TOUR, K_EQUIP_SLOT,
    K_FREM_FAITH, K_FREM_HEG, K_FUSION, K_HARK_BUTCH, K_HARK_FEAR, K_HARK_SYM,
    K_HIGH_CMD, K_KNOW, K_MONUMENT, K_SIEGE, K_SMUG_AEGIS, K_SMUG_BOSS, K_SMUG_CONT,
    K_SMUG_CRIM, K_SMUG_GUER, K_SMUG_LOOT, K_SMUG_UNDR,
    K_SPEC_IMG, K_VERN_AUTODEF, K_VERN_EXCH, K_VERN_HOLISTIC, K_VERN_NEURAL, K_VERN_SEQ,
    K_VERN_SPICE, K_VERN_WBAT, K_WORKSHOP,
    KEYS, OWNERS, PASSIVE, PASSIVE_BUILDING, TRACKED_BUILDINGS, WHY, Key,
    building_info, candidates, candidates_steps, check_catalog, effect_gain, factions, plan,
)
from rules.research.obs import (
    build_research_cut, build_research_done, build_research_obs,
    build_research_start, build_research_steer,
)
from rules.research.select import build_research_selector
from rules.research.state import (
    MAX_CANDS_PER_OWNER, RR_GOAL, RR_PICK, RR_SEQ, RR_SERVED, RR_TTL, RR_W,
    _live_row, _load_owner, _post_key_reg, emit_snap, post_candidate,
    post_research_request, route_objective, withdraw_research_request,
)

__all__ = [
    'OWNERS', 'CAMPAIGN', 'GROW', 'PASSIVE', 'DEFEND', 'CAP', 'CHOAM',
    'Key', 'KEYS', 'CAP_STAGES', 'CAP_FUEL_KEY', 'BONUS', 'PASSIVE_BUILDING',
    'DEV_SCALE', 'DEV_STEPS_PER_TIER', 'FACTION_CATALOG', 'BUILDINGS', 'WHY',
    'GROW_ORDER', 'GROW_EXTRA', 'GROW_CORRINO_CORE', 'GROW_CORRINO_LATE',
    'CHOAM_TECHS', 'DEFENSE_KEYS', 'FACTION_OPPORTUNITY_KEYS', 'TRACKED_BUILDINGS',
    'candidates', 'candidates_steps', 'effect_gain', 'factions', 'plan',
    'building_info', 'check_catalog',
    'K_SIEGE', 'K_ANNEX_COST', 'K_ANNEX_ALL', 'K_ATR_CULT', 'K_WORKSHOP',
    'K_CMD_POST', 'K_KNOW', 'K_HIGH_CMD', 'K_SMUG_AEGIS', 'K_CHOAM_SUP',
    'K_EQUIP_SLOT', 'K_FUSION', 'K_CORR_TAX', 'K_CORR_RES', 'K_CORR_ADMIN',
    'K_CORR_DIP', 'K_CORR_SPY', 'K_AUTH_PROP', 'K_CP5', 'K_MONUMENT',
    'K_SPEC_IMG', 'K_BORDER_DEF', 'K_COUNTER_M', 'K_SMUG_LOOT', 'K_SMUG_BOSS',
    'K_SMUG_CRIM', 'K_SMUG_UNDR', 'K_SMUG_GUER', 'K_SMUG_CONT',
    'K_FREM_FAITH', 'K_FREM_HEG', 'K_HARK_BUTCH', 'K_HARK_FEAR', 'K_HARK_SYM',
    'K_ATR_MERC', 'K_ATR_BEAUTY', 'K_CORR_GND', 'K_ECAZ_ART',
    'K_ECAZ_NATIVE', 'K_ECAZ_MYTHOS', 'K_ECAZ_TOUR', 'K_ECAZ_STAND', 'K_ECAZ_POLART',
    'K_VERN_SEQ', 'K_VERN_EXCH', 'K_VERN_WBAT',
    'K_VERN_NEURAL', 'K_VERN_HOLISTIC', 'K_VERN_SPICE', 'K_VERN_AUTODEF',
    'MAX_CANDS_PER_OWNER', 'RR_PICK', 'RR_SERVED', 'RR_GOAL', 'RR_SEQ', 'RR_W', 'RR_TTL',
    'post_candidate', 'post_research_request', 'withdraw_research_request',
    '_post_key_reg', '_load_owner', 'route_objective', '_live_row', 'emit_snap',
    'build_research_steer', 'build_research_start', 'build_research_done',
    'build_research_cut', 'build_research_obs', 'build_research_selector',
]
