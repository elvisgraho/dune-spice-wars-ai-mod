"""Canonical cross-module global ObjectMap state registry & unified uniqueness assertion.

Owns cross-domain map keys that don't belong exclusively to one rule (e.g., `DEPLOY_RES_MAP`),
records the canonical migrated keys enforced by `tools/namecheck.py` (`CANONICAL_KEYS`), and
verifies global map-key uniqueness across all split state modules (`camp_state`,
`victory_state`, `trade_state`, `state_registry`)."""
from rules import camp_state as _camp_state
from rules import trade_state as _trade_state
from rules import victory_state as _victory_state

# ---- cross-module canonical keys shared across economy / deploy / budget / research / earlybully
DEPLOY_RES_MAP = 'dbres'  # faction -> 1.0 while Corrino DeployMainBase reserve hysteresis is active
BULLY_TGT = 'bltg'        # faction -> ent.Faction: active early-game bully target
BULLY_STALE = 'blts'      # faction -> f64: timestamp when incumbent bully target lost attackable exposed villages
BULLY_HOT = 'blth'        # faction -> f64: timestamp when incumbent bully target entered hot_cnt == 2 grace window
PCHAIN = 'pchain'         # army -> completion time, also read by the asynchronous rally planner
PCHAIN_FAC = 'pchainf'    # faction -> latest village success eligible for another scan
PCHAIN_WAKE = 'pcwake'    # faction -> already accelerated Annexation since that success
CHAIN_SOURCE = 'pcsrc'    # diagnostic only, faction -> army -> completed village order id
CHAIN_TRIGGER = 'pctrigger'  # diagnostic only, faction -> latest {oid, at} for the bonus scan
SIEGE_CLAIM = 'tksiege'   # army -> uid of the Military order that wrote its current siege claim

# ---- canonical keys whose raw string literals are rejected by `tools/namecheck.py` in map calls
CANONICAL_KEYS = {
    'bkl': 'bkstate.LEADER',
    'bkv': 'bkstate.PLAN_LEVEL',
    'sdfree': 'bkstate.DROP_FREE',
    'dbres': 'state_registry.DEPLOY_RES_MAP (or deploybase.DEPLOY_RES_MAP)',
    'vkub': 'victory_state.VK_UNR_B (or bkstate.VK_UNR_B)',
    'vkut': 'victory_state.VK_UNR_T (or bkstate.VK_UNR_T)',
    'bltg': 'state_registry.BULLY_TGT (or earlybully.BULLY_TGT)',
    'blts': 'state_registry.BULLY_STALE (or earlybully.BULLY_STALE)',
    'blth': 'state_registry.BULLY_HOT (or earlybully.BULLY_HOT)',
    'pchain': 'state_registry.PCHAIN',
    'pchainf': 'state_registry.PCHAIN_FAC',
    'pcwake': 'state_registry.PCHAIN_WAKE',
    'pcsrc': 'state_registry.CHAIN_SOURCE',
    'pctrigger': 'state_registry.CHAIN_TRIGGER',
    'tksiege': 'state_registry.SIEGE_CLAIM',
}

STATE_MODULES = (
    ('camp_state', _camp_state),
    ('victory_state', _victory_state),
    ('trade_state', _trade_state),
)

_SKIP_NAMES = frozenset(('REBIND_RESET', 'RULE_LOG_GROUP', 'CANONICAL_KEYS', 'STATE_MODULES'))


def _iter_state_keys(mod_name, ns):
    for name, val in ns.items():
        if not name.isupper() or name in _SKIP_NAMES:
            continue
        if isinstance(val, str):
            yield name, val
        elif isinstance(val, tuple) and val and all(isinstance(x, str) for x in val):
            for k in val:
                yield name, k


def assert_unique_keys():
    """Verify every global map-key constant across all state modules has a unique string value."""
    seen = {}
    for mod_name, mod in STATE_MODULES:
        for name, k in _iter_state_keys(mod_name, vars(mod)):
            if k in seen:
                raise AssertionError(f'state_registry duplicate map key {k!r}: {seen[k]} vs {mod_name}.{name}')
            seen[k] = f'{mod_name}.{name}'
    for name, k in _iter_state_keys('state_registry', globals()):
        if k in seen:
            raise AssertionError(f'state_registry duplicate map key {k!r}: {seen[k]} vs state_registry.{name}')
        seen[k] = f'state_registry.{name}'
    rr = _camp_state.REBIND_RESET
    if len(rr) != len(set(rr)):
        raise AssertionError('camp_state REBIND_RESET contains duplicate keys')
    return seen
