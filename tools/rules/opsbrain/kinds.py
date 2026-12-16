"""What a faction kind we have no table for gets: our generic AI (docs/strategy/MOD-COMPAT.md section 6).

A modded faction (its `kind` string is none of KNOWN_KINDS) is not skipped and not handed to vanilla. Every per-kind
table or kind branch under opsbrain reads this module for the kind it does not name, so the answer lives in one place.
"""

KNOWN_KINDS = ('Atreides', 'Harkonnen', 'Smugglers', 'Fremen', 'Corrino', 'Ecaz', 'Vernius')

# agent steer (agents.py): the infiltration categories the shared ops need (MSupplyDrop ISpaceGuild 1, MScavengerTeam IChoam 1,
# MGearSabotage IField 1, MDecoyThumper IField 2) plus ICounterIntel
GENERIC_AGENT_CATS = ['ISpaceGuild', 'IChoam', 'IField', 'ICounterIntel']

# operation purchases (loadouts.py WANTS): the shared ops, no faction-specific op
GENERIC_WANTS = [('MSupplyDrop', None), ('MScavengerTeam', None), ('MDecoyThumper', None), ('MGearSabotage', None)]

# casting.py `is_kind` blocks: a kind-specific trigger (Smugglers' Extraction Network, Atreides' Cease Fire, Harkonnen's
# Drugs, Fremen's Hiding Tracks / Awaken the People) runs for an unknown kind too. Each block is gated by the op being
# held (`held`), so a faction without that op skips it and a modded faction that holds one is cast with it.
