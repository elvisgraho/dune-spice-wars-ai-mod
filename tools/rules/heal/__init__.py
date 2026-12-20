"""Healing and fight retreat builders.

retreat owns mission eligibility and fight balance (delegating stages to
homehold, marchhold/marchtrade, siegekeep, vlatch, and rcause); destinations
owns healing structure selection; picks owns army eligibility and retreat stamps
(using homespare and defdiv). Modules share rules.common/rules.thresholds and
rules.bkstate, and do not import rules.bkcamp.
"""
from rules.heal.retreat import build_mission, fix_retreat_all, build_retreat
from rules.heal.destinations import build_unsafe, safe_heal
from rules.heal.homehold import build_base_alarm
from rules.heal.picks import build_flee_stamp, pick_life, no_regen_heal

__all__ = [
    'build_mission', 'fix_retreat_all', 'build_retreat', 'build_unsafe',
    'safe_heal', 'build_flee_stamp', 'pick_life', 'no_regen_heal',
    'build_base_alarm',
]
