"""House infiltration priorities and ordered mission loadouts.

AGENT_CATS fills the first slot in each category before stacking agents.
WANTS is in descending purchase priority. A 'war' entry requires an active war.
'field_war' also requires a safe home base. 'supply' requires a campaign or
a fresh request for a payable Annex and a unit that can use the drop.
The Guild staffing target follows the missions' CastleDB requirements.
"""

AGENT_CATS = {
    'Atreides': ['ILandsraad', 'ISpaceGuild', 'IChoam', 'IField', 'ICounterIntel'],
    'Harkonnen': ['IField', 'IChoam', 'ISpaceGuild', 'ICounterIntel'],
    'Smugglers': ['ISpaceGuild', 'IChoam', 'IField', 'ICounterIntel'],
    'Fremen': ['IField', 'ISpaceGuild', 'IChoam', 'ICounterIntel'],
    'Corrino': ['IChoam', 'ISpaceGuild', 'IField', 'ICounterIntel'],
    'Ecaz': ['ISpaceGuild', 'IField', 'ICounterIntel'],
    'Vernius': ['ILandsraad', 'IChoam', 'ISpaceGuild', 'IField', 'ICounterIntel'],
}  # ICounterIntel last: every faction sat at level 0 there (match 00:25), Atreides needed 7 Cell Searches in 10 min


WANTS = {
    'Atreides': [('MCeaseFire', None), ('MSupplyDrop', None), ('MScavengerTeam', None), ('MDecoyThumper', None),
                 ('MGearSabotage', None)],
    'Harkonnen': [('MSleeperAgents', None), ('MCombatDrugs', None), ('MScavengerTeam', None), ('MDecoyThumper', None),
                  ('MSupplyDrop', None), ('MGearSabotage', None), ('MToxicVapors', None)],
    'Smugglers': [('MSmugglingOperation', None), ('MSupplyDrop', None), ('MCommunicationJamming', None),
                  ('MScavengerTeam', None), ('MPoisonReserves', None), ('MGearSabotage', None)],
    'Fremen': [('MDecoyThumper', None), ('MSandCloak', None), ('MSupplyDrop', None), ('MAwakePeople', None),
               ('MGearSabotage', None)],
    'Corrino': [('MSupplyDrop', None), ('MGearSabotage', None), ('MInterdictionZone', None), ('MEMPBomb', 'war'),
                ('MScavengerTeam', None)],
    'Ecaz': [('MSupplyDrop', None), ('MScavengerTeam', None), ('MGearSabotage', None), ('MEMPBomb', 'war')],
    'Vernius': [('MAmbientConnection', 'field_war'), ('MEmpiricalData', None), ('MHiddenBackdoor', 'war'),
                ('MGearSabotage', 'war'), ('MEMPBomb', 'war'), ('MSupplyDrop', 'supply')],
}
