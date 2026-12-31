"""Static per-faction strategy profile tables (re-exported by `rules/thresholds.py`).

Pure data module with no runtime or CastleDB dependencies: keeps faction-specific
CHOAM, diplomacy, spice, geothermal, and special-region weights organized in one place.
"""

# Peace-force skip list: factions that break treaties at no Landsraad cost (Influence is wasted).
FP_SKIP = ('Fremen',)

# Factions that harvest spice anywhere: vanilla's first-spice (+100) and SpiceArea (+40) bonuses are removed.
SPICE_ANY = ('Fremen', 'Vernius')

# Factions that always value GeothermalEnergy villages (in addition to any doctrine `dfuel` faction).
ANNEX_GEOTHERMAL_FACS = ('Corrino', 'Vernius')

# Standing CHOAM stake target (share of total): 30% is the vote / Corrino-buff line (GENERAL "CHOAM");
# Harkonnen and Smugglers are the strongest CHOAM factions. Others hold no standing stake target.
CH_STAKE = (
    ('Corrino', 0.30),
    ('Harkonnen', 0.30),
    ('Smugglers', 0.30),
)

# Special region Annex bonus table: region id -> (default bonus, {faction: override bonus}).
# Region IDs come from data `region` (variants listed); strategy GENERAL "Specials" table.
# Unlisted specials (aiWeight >= 20) keep ANNEX_SPECIAL; Desolation is unownable.
_SP_FREMEN = {'Fremen': 50}
ANNEX_SPECIALS = {
    'Pit': (50, {'Corrino': 70, 'Fremen': 40}),
    'Pit_Polar': (50, {'Corrino': 70, 'Fremen': 40}),
    'Pit_Volcanic': (50, {'Corrino': 70, 'Fremen': 40}),
    'SandFall': (50, {'Fremen': 40}),
    'WormNest': (50, {'Fremen': 40}),  # Fremen 40: their deep desert first (user)
    'Pole': (20, {'Atreides': 50, 'Harkonnen': 50}),
    'ImperialBasin': (20, {'Smugglers': 50}),
    'MoonDewVale': (20, {'Fremen': 40, 'Smugglers': 50}),
    'MoonDewVale_Volcanic': (20, {'Fremen': 40, 'Smugglers': 50}),
    'Volcano': (20, {'Fremen': 40, 'Corrino': 50, 'Vernius': 50}),
    'SpaceCruiserWreck': (20, _SP_FREMEN),
    'SpaceCruiserWreck_Red': (20, _SP_FREMEN),
    'SpaceCruiserWreck_Polar': (20, _SP_FREMEN),
    'SpaceCruiserWreck_Volcanic': (20, _SP_FREMEN),
    'CrescentRidge': (20, _SP_FREMEN),
    'CrescentRidge_Red': (20, _SP_FREMEN),
    'CrescentRidge_Idaho': (20, _SP_FREMEN),
    'CrescentRidge_Polar': (20, _SP_FREMEN),
    'ShieldWall': (10, {}),
    'ShieldWall_Volcano': (10, {}),
    'RichPit': (10, {}),
    'RichPit_Volcanic': (10, {}),
    'RichPit_Red': (10, {}),
    'AcidLake': (10, {}),
    'AcidLake_Red': (10, {}),
    'AcidLake_Volcanic': (10, {}),
}

# Early-game special regions: region id -> (early bonus while villages < ANNEX_SP_EARLY_N, later bonus).
ANNEX_SPECIALS_EARLY = {
    'MountIdaho': (40, 15),
    'ObservatoryM': (40, 15),
}

# Minimum ILandsraad agent floor enforced by `opsbrain/agents.py` (Atreides needs Landsraad 2 for Cease Fire).
LANDSRAAD_AGENT_FLOOR = {
    'Atreides': 2,
}

# Factions that break truces at minimal Landsraad/Standing penalty (`dmz.py` / `peace.py` use `DMZ_B_FREMEN`).
DMZ_TRUCE_BREAKER_FACS = ('Fremen',)

# Factions that skip vanilla distance-penalty hop-cap refunds (3x distance surcharge makes far villages genuinely costly).
ANNEX_NO_HOP_CAP_FACS = ('Corrino',)

# Per-faction cap on special-region Annex bonuses (keeps 50-wt ImperialBasin/MoonDewVale/Pit unclamped).
ANNEX_SPECIAL_CAP = {
    'Smugglers': 60,
}

# Factions that value deep-desert surround rings even before acquiring `DD_ATB` (`DeepDesert_Surounded_GainControl`).
DEEP_DESERT_PRE_FACS = ('Fremen',)

# Councillor capability tables (validated at import time in `rules/factions/hooks.py` against CDB-verified `COUNCILLORS`):
# - TRUCE_POWER_COUNCILLORS: gain combat power per Truce -> accept voluntary truce on minor DMZ friction (`peace.py`)
#   and seek standing pacts above `SP_GOAL` / `SP_MAX + 1` (`standpact.py`).
TRUCE_POWER_COUNCILLORS = ('garon',)

# - FORCE_PEACE_COUNCILLORS: carry `Allow_PeaceForce` -> may impose Non-aggression Pacts (`peace.py`).
FORCE_PEACE_COUNCILLORS = ('jessica',)

# - LIBERATE_AUTH_COUNCILLORS: grant flat Authority when liberating an enemy village (`oppcost.py`: councillor -> Authority).
LIBERATE_AUTH_COUNCILLORS = {
    'jamis': 70.0,
}

# - ANNEX_ISOLATED_COUNCILLORS: carry `Village_NotAdjacentToSelfRegion_GainTTrait` -> non-adjacent Annex bonus (`smugglers/annex.py`).
ANNEX_ISOLATED_COUNCILLORS = ('stakkanov',)

# Early-game bully profiles (`rules/earlybully.py`, `rules/pressmode.py`):
# faction -> (start_s, end_s, min_armies, pow_ratio, max_dist_u, prefer_liberate)
EARLY_BULLY_FACS = {
    'Fremen':    (350.0, 2800.0, 3, 0.85, 500.0, True),   # early stealth/worm/Jamis bully, prefers Liberate
    'Smugglers': (400.0, 2600.0, 3, 0.90, 480.0, False),  # early skirmish/pillage bully
    'Harkonnen': (400.0, 2800.0, 4, 0.90, 480.0, False),  # early remax/fear/pillage bully
}
