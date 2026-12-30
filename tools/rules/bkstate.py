"""Unified state facade re-exporting domain state modules so existing callers (`from rules import bkstate as bks`,
`from rules.bkstate import ...`) keep working without changes.

Domain modules:
- `rules/camp_state.py`: base-kill campaign map keys, `REBIND_RESET`, and lightweight accessors
- `rules/camp_march.py`: march membership, campaign target base binding, and campaign reach helpers
- `rules/camp_home.py`: own-base siege detection, damage-rate sampling, and home-defense helpers
- `rules/victory_state.py`: victory observation / decision / leader / rival / ETA / proactive front state
- `rules/trade_state.py`: trade, delegated trade command, and assassination race keys
- `rules/state_registry.py`: canonical cross-module keys & unified global uniqueness assertion"""
from rules.camp_state import *  # noqa: F401,F403
from rules.camp_home import *  # noqa: F401,F403
from rules.camp_march import *  # noqa: F401,F403
from rules.victory_state import *  # noqa: F401,F403
from rules.trade_state import *  # noqa: F401,F403
from rules.state_registry import DEPLOY_RES_MAP, assert_unique_keys  # noqa: F401

assert_unique_keys()
