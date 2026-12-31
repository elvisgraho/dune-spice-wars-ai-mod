"""Static CastleDB development catalog for the research selector (pure Python, zero HL bytecode).

Reads `work/data.effective.cdb` via `rules.game_data.game_rows` and resolves every typed key
against each playable faction's effective development tree (original slot `requires` mapped
through faction `replaces` rows). Used at build time by `rules.research` emitters and by
static CDB contract tests.
"""
from collections import namedtuple

from rules.game_data import game_rows

# ---- core effect / unlock / trait identifiers

BONUS = 'Unit_DamageVsMainBases_ARatio'
EQUIP_SLOT = 'Unlock_EquipmentSlot'   # 2nd equipment slot (val > 0 skips SurvivalTraining val=0)
ANNEX_COST = 'Outpost_NumberCost_MRatio'   # Outpost Logistics: owned-village term of Annex cost x0.7
ANNEX_ALL = 'Faction_Outpost_Cost_MRatio'   # Local Dialect Studies: every Annex cost x0.85
ANNEX_PEACE = 'Outpost_PeacefulAnnex_TRes_Cost_MRatio'   # Atreides' Embrace Culture: PeacefullyAnnex x0.8
PASSIVE_BUILDING = 'CraftsWorkshop'   # passive-Hegemony building (+8/day in special regions)
COMMAND_POST = 'Main_Command'   # Command Post (+10 CP, -30% army Solari upkeep)
FUSION_PLANT = 'Main_FusionPlant'   # Fusion Plant (+10 FuelCell, Main Base building)
MONUMENT = 'Main_Monument'   # Corrino Monument (+10 Hegemony/day, extra district bonus)
SPICE_SILOS = 'SpiceSilos'   # +20% Spice prod in region & adjacent (ModularParts / faction repl)
HARVESTER_WORKS = 'Main_HarvesterWorks'   # Main Base Harvester Works (+1 Harvester slot & crew)
CHOAM_BRANCH = 'Main_ChoamBranch'   # Main Base CHOAM Branch (+30% Spice-to-Solari exchange; GridexPlane)
INTEL_AGENCY = 'Main_IntelAgency'   # Main Base Intelligence Agency (+Intel & agent recruitment; SpyingLogistic / HereticalComputing)
LANDSRAAD_QUARTERS = 'Main_LandsraadQuarters'  # Main Base Landsraad Quarters (+200 max Influence, -50% charter investment cost)
EXTRA_CELL = 'Faction_ExtraInfiltrationCell_Flat'  # +1 max InfiltrationCell (NegotiationTactics / Ecaz InfluentialPlots)
ASN_UNIT = 'Assassin'  # Assassin training authorization (Unlock_TUnit_Authorize: SpyingLogistic / Vernius PhysicalWiring)
KNOW = 'TRes_ProdPerVillageOwned_Flat'   # Lay of the Land: +0.5 Knowledge per owned village
AUTH_PROP_TRAIT = 'TMilitaryPropaganda'   # HighCommand conditional Authority trait (Atreides / Ecaz / Fremen only)

Key = namedtuple('Key', 'kind ref res', defaults=(None,))

# ---- typed keys (indices 0..16 preserve exact legacy ids; 17+ add corrected / opportunity / defense keys)

KEYS = (
    Key('effect', BONUS),                                   # 0  K_SIEGE
    Key('effect', ANNEX_COST),                              # 1  K_ANNEX_COST
    Key('effect', ANNEX_ALL),                               # 2  K_ANNEX_ALL
    Key('effect', ANNEX_PEACE),                             # 3  K_ATR_CULT (Atreides EmbraceCulture)
    Key('unlock', PASSIVE_BUILDING),                        # 4  K_WORKSHOP
    Key('unlock', COMMAND_POST),                            # 5  K_CMD_POST
    Key('effect', KNOW, 'Knowledge'),                       # 6  K_KNOW
    Key('dev', 'HighCommand'),                              # 7  K_HIGH_CMD (+10 CP slot)
    Key('dev', 'AegisoftheUnderworld', 'Smugglers'),        # 8  K_SMUG_AEGIS (Smugglers Illicit Methods)
    Key('dev', 'StructuredWarehouses'),                     # 9  K_CHOAM_SUP (CHOAM Support / Manipulation)
    Key('effect', EQUIP_SLOT),                              # 10 K_EQUIP_SLOT (2nd gear slot)
    Key('unlock', FUSION_PLANT),                            # 11 K_FUSION (Main_FusionPlant)
    Key('dev', 'ImperialTaxes', 'Corrino'),                 # 12 K_CORR_TAX
    Key('dev', 'ImperialResearchers', 'Corrino'),           # 13 K_CORR_RES
    Key('dev', 'ImperialAdministration', 'Corrino'),        # 14 K_CORR_ADMIN
    Key('dev', 'DiplomaticSpying', 'Corrino'),              # 15 K_CORR_DIP
    Key('dev', 'SpyingLogistic', 'Corrino'),                # 16 K_CORR_SPY
    # ---- corrected capability / unlock keys (docs/RESEARCH.md)
    Key('trait', AUTH_PROP_TRAIT),                          # 17 K_AUTH_PROP (Atreides/Ecaz/Fremen only)
    Key('dev', 'CalltoArms'),                               # 18 K_CP5 (T1 +5 CP; Ecaz MartialPerfectionism)
    Key('unlock', MONUMENT),                                # 19 K_MONUMENT (Corrino AdministrativeConsolidation)
    # ---- defense slot keys (resolve faction replacements automatically)
    Key('dev', 'SpectralImaging'),                          # 20 K_SPEC_IMG
    Key('dev', 'BorderDefense'),                            # 21 K_BORDER_DEF
    Key('dev', 'CounterMeasures'),                          # 22 K_COUNTER_M
    # ---- faction opportunity keys
    Key('dev', 'OrganizedLooting', 'Smugglers'),            # 23 K_SMUG_LOOT
    Key('dev', 'UnderworldBosses', 'Smugglers'),            # 24 K_SMUG_BOSS
    Key('dev', 'SpreadingTheFaith', 'Fremen'),              # 25 K_FREM_FAITH
    Key('dev', 'SpiceHegemony', 'Fremen'),                  # 26 K_FREM_HEG
    Key('dev', 'AraakisButchers', 'Harkonnen'),             # 27 K_HARK_BUTCH
    Key('dev', 'InstillFear', 'Harkonnen'),                 # 28 K_HARK_FEAR
    Key('dev', 'SymbolsOfAuthority', 'Harkonnen'),          # 29 K_HARK_SYM
    Key('dev', 'AtreidesMerchants', 'Atreides'),            # 30 K_ATR_MERC
    Key('dev', 'UnderstandTheBeauty', 'Atreides'),          # 31 K_ATR_BEAUTY
    Key('dev', 'GroundCommand', 'Corrino'),                 # 32 K_CORR_GND
    Key('dev', 'ArtisticAspirations', 'Ecaz'),              # 33 K_ECAZ_ART
    Key('dev', 'SequentialThinking', 'Vernius'),            # 34 K_VERN_SEQ
    Key('dev', 'TechnologicalExchange', 'Vernius'),         # 35 K_VERN_EXCH
    Key('dev', 'WaterBatteries', 'Vernius'),                # 36 K_VERN_WBAT
    # ---- economy multiplier keys (resolve faction replacements automatically across all 7 factions)
    Key('dev', 'ModularParts'),                             # 37 K_MOD_PARTS (SpiceSilos / Main_HarvesterWorks / crew)
    Key('dev', 'GridexPlane'),                              # 38 K_GRIDEX (Main_ChoamBranch / CHOAM agent slot)
    Key('unlock', INTEL_AGENCY),                            # 39 K_INTEL_AGENCY (Main_IntelAgency: SpyingLogistic / HereticalComputing)
    Key('effect', EXTRA_CELL),                              # 40 K_ASN_CELL (+1 max InfiltrationCell: NegotiationTactics / Ecaz InfluentialPlots)
    Key('unit_auth', ASN_UNIT),                             # 41 K_ASN_UNIT (Assassin auth: SpyingLogistic / Vernius PhysicalWiring)
    Key('dev', 'MartialEconomy', 'Harkonnen'),              # 42 K_HARK_MARTIAL (unlocks OppressionHeadquarter + 1 Militia slot)
    # ---- political statecraft keys (resolve faction replacements automatically)
    Key('dev', 'IntelligenceNetwork'),                      # 43 K_INTEL_NET (Corrino AbsolutePower / Harkonnen & Ecaz IntelligenceNetwork)
    Key('unlock', LANDSRAAD_QUARTERS),                      # 44 K_LANDSRAAD_Q (Main_LandsraadQuarters: Corrino AbsolutePower / DiplomaticManoeuvers / LandsraadWhispers)
    Key('dev', 'PoliticalStrength'),                        # 45 K_POL_STR (+50 max Influence/Landsraad agent, +1 Landsraad slot)
    Key('dev', 'MilitaryThreat'),                           # 46 K_MIL_THREAT (+30% FuelCell, -1 mech FC upkeep; post-DefenseSystems)
    # ---- Fremen military & expansion keys
    Key('dev', 'SkyGazing', 'Fremen'),                      # 47 K_FREM_SKY (Mobile Turret unlock + -20% air damage taken)
    Key('dev', 'DuneWanderers', 'Fremen'),                  # 48 K_FREM_DUNE (Heir of Arrakis: +20% Auth/deep desert + 2x village quirks + InvestmentOffice)
    Key('dev', 'DesertTrekkers', 'Fremen'),                 # 49 K_FREM_TREK (+10 Water, +20% neutral ground speed)
    # ---- Ecaz & Vernius faction keys
    Key('dev', 'NativeArtists', 'Ecaz'),                    # 50 K_ECAZ_NATIVE (Expansion T1, replaces Paracompass)
    Key('dev', 'NationalMythos', 'Ecaz'),                   # 51 K_ECAZ_MYTHOS (Military T1, replaces DefenseSystems)
    Key('dev', 'CulturalTourism', 'Ecaz'),                  # 52 K_ECAZ_TOUR (Economy T2, replaces EnergyMarkets)
    Key('dev', 'InspiringStandart', 'Ecaz'),                # 53 K_ECAZ_STAND (Military T2, replaces MilitaryThreat; unlocks Main_FusionPlant)
    Key('dev', 'PoliticalArt', 'Ecaz'),                     # 54 K_ECAZ_POLART (Statecraft T3, replaces SandDiplomacy)
    Key('dev', 'NeuralTropism', 'Vernius'),                 # 55 K_VERN_NEURAL (Expansion T1, replaces Paracompass; unlocks Main_NeuralCore)
    Key('dev', 'HolisticThinking', 'Vernius'),              # 56 K_VERN_HOLISTIC (Statecraft T2, replaces NegotiationTactics)
    Key('dev', 'SpiceEnlightenment', 'Vernius'),            # 57 K_VERN_SPICE (Economy T3, replaces VeteranCrews)
    Key('dev', 'AutomatedDefenses', 'Vernius'),             # 58 K_VERN_AUTODEF (Expansion T3, replaces BorderDefense)
    # ---- Smugglers faction keys
    Key('dev', 'CriminalPast', 'Smugglers'),                # 59 K_SMUG_CRIM (Expansion T0, replaces LocalDialectStudies: -15% UHQ cost, +0.5 Water/UHQ)
    Key('dev', 'UndergroundNetwork', 'Smugglers'),          # 60 K_SMUG_UNDR (Expansion T1, replaces LocalHubs: +5 Solari/adj UHQ, unlocks Main_BlackMarketBranch)
    Key('dev', 'GuerrillaTactics', 'Smugglers'),            # 61 K_SMUG_GUER (Military T1, replaces ArmyLogistics: +15 Water, night +20% dmg & +20% OOC speed)
    Key('dev', 'UnderworldContacts', 'Smugglers'),          # 62 K_SMUG_CONT (Economy T3, replaces VeteranCrews: +2 Crew, UHQs produce +20% host Spice)
)

# ---- named key index constants

K_SIEGE = 0
K_ANNEX_COST = 1
K_ANNEX_ALL = 2
K_ATR_CULT = 3
K_WORKSHOP = 4
K_CMD_POST = 5
K_KNOW = 6
K_HIGH_CMD = 7
K_SMUG_AEGIS = 8
K_CHOAM_SUP = 9
K_EQUIP_SLOT = 10
K_FUSION = 11
K_CORR_TAX = 12
K_CORR_RES = 13
K_CORR_ADMIN = 14
K_CORR_DIP = 15
K_CORR_SPY = 16
K_AUTH_PROP = 17
K_CP5 = 18
K_MONUMENT = 19
K_SPEC_IMG = 20
K_BORDER_DEF = 21
K_COUNTER_M = 22
K_SMUG_LOOT = 23
K_SMUG_BOSS = 24
K_FREM_FAITH = 25
K_FREM_HEG = 26
K_HARK_BUTCH = 27
K_HARK_FEAR = 28
K_HARK_SYM = 29
K_ATR_MERC = 30
K_ATR_BEAUTY = 31
K_CORR_GND = 32
K_ECAZ_ART = 33
K_VERN_SEQ = 34
K_VERN_EXCH = 35
K_VERN_WBAT = 36
K_MOD_PARTS = 37
K_GRIDEX = 38
K_INTEL_AGENCY = 39
K_ASN_CELL = 40
K_ASN_UNIT = 41
K_HARK_MARTIAL = 42
K_INTEL_NET = 43
K_LANDSRAAD_Q = 44
K_POL_STR = 45
K_MIL_THREAT = 46
K_FREM_SKY = 47
K_FREM_DUNE = 48
K_FREM_TREK = 49
K_ECAZ_NATIVE = 50
K_ECAZ_MYTHOS = 51
K_ECAZ_TOUR = 52
K_ECAZ_STAND = 53
K_ECAZ_POLART = 54
K_VERN_NEURAL = 55
K_VERN_HOLISTIC = 56
K_VERN_SPICE = 57
K_VERN_AUTODEF = 58
K_SMUG_CRIM = 59
K_SMUG_UNDR = 60
K_SMUG_GUER = 61
K_SMUG_CONT = 62

# ---- owners & shared compatibility tables

OWNERS = ('campaign', 'grow', 'passive', 'defend', 'cap', 'choam')
CAMPAIGN, GROW, PASSIVE, DEFEND, CAP, CHOAM = OWNERS

CAP_STAGES = (K_CMD_POST, K_HIGH_CMD)
CAP_FUEL_KEY = K_FUSION
GROW_ORDER = (K_ANNEX_ALL, K_KNOW, K_ANNEX_COST, K_ATR_CULT)
GROW_EXTRA = {'Smugglers': (K_SMUG_AEGIS,)}
GROW_CORRINO_CORE = (K_CORR_TAX, K_CORR_RES, K_CORR_ADMIN)
GROW_CORRINO_LATE = (K_CORR_DIP, K_CORR_SPY, K_ANNEX_COST)
CHOAM_TECHS = ('StructuredWarehouses', 'CHOAMManipulation', 'SandDiplomacy')
WHY = ('none', 'tree', 'have', 'nospeed', 'late', 'pick')

DEFENSE_KEYS = (K_SPEC_IMG, K_BORDER_DEF, K_COUNTER_M)
FACTION_OPPORTUNITY_KEYS = {
    'Atreides': (K_ATR_CULT, K_ATR_MERC, K_ATR_BEAUTY),
    'Corrino': (K_CORR_TAX, K_CORR_RES, K_CORR_ADMIN, K_CORR_DIP, K_CORR_SPY, K_CORR_GND, K_MONUMENT),
    'Ecaz': (K_ECAZ_ART, K_CP5, K_ECAZ_NATIVE, K_ECAZ_MYTHOS, K_ECAZ_TOUR, K_ECAZ_STAND, K_ECAZ_POLART),
    'Fremen': (K_FREM_FAITH, K_FREM_HEG, K_FREM_SKY, K_FREM_DUNE, K_FREM_TREK),
    'Harkonnen': (K_HARK_BUTCH, K_HARK_FEAR, K_HARK_SYM, K_HARK_MARTIAL),
    'Smugglers': (K_SMUG_LOOT, K_SMUG_BOSS, K_SMUG_AEGIS, K_SMUG_CRIM, K_SMUG_UNDR, K_SMUG_GUER, K_SMUG_CONT),
    'Vernius': (K_VERN_SEQ, K_VERN_EXCH, K_VERN_WBAT, K_VERN_NEURAL, K_VERN_HOLISTIC, K_VERN_SPICE, K_VERN_AUTODEF),
}

TRACKED_BUILDINGS = (
    PASSIVE_BUILDING,
    COMMAND_POST,
    FUSION_PLANT,
    MONUMENT,
    SPICE_SILOS,
    HARVESTER_WORKS,
    'MissileBattery',
    'ResearchHub',
    'Airfield',
    CHOAM_BRANCH,
    INTEL_AGENCY,
    LANDSRAAD_QUARTERS,
    'Main_MilitaryAcademy',
)


# ---- CastleDB helpers

def _const(cid):
    return next(r for r in game_rows('constant', False) if r['id'] == cid)


DEV_SCALE = _const('Development_ScalePerStep')['value']
DEV_STEPS_PER_TIER = tuple(int(v['val']) for v in _const('Development_StepsPerTier')['values'])


def _tree():
    """(rows by id, {faction: {original id: its replacement id}}) of the effective development data."""
    rows = {r['id']: r for r in game_rows('development', False)}
    repl = {}
    for r in rows.values():
        if r.get('faction') and r.get('replaces'):
            repl.setdefault(r['faction'], {})[r['replaces']] = r['id']
    return rows, repl


def factions():
    """Playable factions: each has its own development replacement rows."""
    return sorted(_tree()[1])


def _grants(row, ref, res=None):
    return any(
        a.get('ref') == ref and isinstance(a.get('val'), (int, float)) and a['val'] > 0
        and (res is None or (a.get('target') or {}).get('resource') == res)
        for a in row.get('attributes', [])
    )


def _unlocks(row, building):
    return any(
        a.get('ref') == 'Unlock_TBuilding' and (a.get('target') or {}).get('building') == building
        for a in row.get('attributes', [])
    )


def _unlocks_unit(row, unit):
    return any(
        a.get('ref') == 'Unlock_TUnit_Authorize' and (a.get('target') or {}).get('unit') == unit
        for a in row.get('attributes', [])
    )


def _has_trait(row, trait, res=None):
    props = row.get('props') or {}
    entries = (
        list(row.get('attributes', []))
        + list(props.get('ownEffects') or [])
        + list(props.get('anyUnlockEffects') or [])
    )
    for a in entries:
        t1 = a.get('target') or {}
        t2 = a.get('target2') or {}
        if t1.get('trait') == trait or t2.get('trait') == trait:
            if res is None or t1.get('resource') == res or t2.get('resource') == res:
                return True
    return False


def effect_gain(ref):
    """1 + the largest value the effect has in any development row (e.g. Siege Incentives: 1.5)."""
    rows, _ = _tree()
    vals = [
        a['val'] for r in rows.values() for a in r.get('attributes', [])
        if a.get('ref') == ref and isinstance(a.get('val'), (int, float)) and a['val'] > 0
    ]
    if not vals:
        raise ValueError(f'research: no development grants {ref}')
    return 1 + max(vals)


def _resolve_chains(fac, key):
    """[(target_id, [chain_id_root_first, ...])] on faction `fac`'s effective tree."""
    rows, repl = _tree()
    rp = repl[fac]
    if key.kind == 'effect':
        slots = [s for s, r in rows.items() if not r.get('faction') and _grants(rows[rp.get(s, s)], key.ref, key.res)]
    elif key.kind == 'unlock':
        slots = [s for s, r in rows.items() if not r.get('faction') and _unlocks(rows[rp.get(s, s)], key.ref)]
    elif key.kind == 'unit_auth':
        slots = [s for s, r in rows.items() if not r.get('faction') and _unlocks_unit(rows[rp.get(s, s)], key.ref)]
    elif key.kind == 'trait':
        slots = [s for s, r in rows.items() if not r.get('faction') and _has_trait(rows[rp.get(s, s)], key.ref, key.res)]
    elif key.kind == 'dev':
        if key.res is not None and key.res != fac:
            return []
        slots = [rows[key.ref].get('replaces') or key.ref]
    else:
        raise ValueError(f'research: unknown key kind {key.kind!r}')
    out = []
    for slot in slots:
        ids, x = [], slot
        while x:
            ids.append(rp.get(x, x))
            x = rows[x].get('requires')
        out.append((ids[0], list(reversed(ids))))
    return out, rows


def candidates(fac, key):
    """[(target development id, [(cid, static_growth), ...])] of faction `fac` for `key`.

    Root-first chain ending in target; `static_growth = DEV_SCALE ** DEV_STEPS_PER_TIER[tier]`.
    Empty when the faction's effective tree has no source.
    """
    resolved = _resolve_chains(fac, key)
    if not resolved:
        return []
    chains, rows = resolved
    return [
        (target, [(cid, DEV_SCALE ** DEV_STEPS_PER_TIER[rows[cid]['tier']]) for cid in ids])
        for target, ids in chains
    ]


def candidates_steps(fac, key):
    """[(target development id, [(cid, tier_steps), ...])] of faction `fac` for `key`.

    Returns each chain item's integer `Development_StepsPerTier[tier]` for runtime step-factor
    cost pricing (`DEV_SCALE ** (tier_steps * getStepFactor(dev))`).
    """
    resolved = _resolve_chains(fac, key)
    if not resolved:
        return []
    chains, rows = resolved
    return [
        (target, [(cid, DEV_STEPS_PER_TIER[rows[cid]['tier']]) for cid in ids])
        for target, ids in chains
    ]


def plan(fac):
    """[(key index, target id, chain)] over all KEYS for faction `fac`."""
    return [(k, t, ch) for k, key in enumerate(KEYS) for t, ch in candidates(fac, key)]


def building_info(bid):
    """CDB-derived construction duration, resource costs, upkeep and faction restrictions for `bid`."""
    row = next((r for r in game_rows('building', False) if r.get('id') == bid), None)
    if row is None:
        raise ValueError(f'research: unknown building {bid!r}')
    st = (row.get('states') or [{}])[0]
    props = row.get('props') or {}
    cost = {c['res']: c['qty'] for c in st.get('cost') or [] if 'res' in c and 'qty' in c}
    upkeep = {u['res']: u['qty'] for u in st.get('upkeep') or [] if 'res' in u and 'qty' in u}
    return {
        'id': bid,
        'build_days': st.get('duration', 0),
        'cost': cost,
        'solari': cost.get('Solari', 0),
        'plascrete': cost.get('Plascrete', 0),
        'upkeep': upkeep,
        'solari_upkeep': upkeep.get('Solari', 0),
        'water_upkeep': upkeep.get('Water', 0),
        'not_for': tuple(e['faction'] for e in props.get('notForFactions') or [] if e.get('faction')),
        'only_for': tuple(e['faction'] for e in props.get('onlyForFactions') or [] if e.get('faction')),
    }


def _build_buildings():
    rows = {r['id'] for r in game_rows('building', False)}
    return {bid: building_info(bid) for bid in TRACKED_BUILDINGS if bid in rows}


def _build_faction_catalog(buildings):
    cap_keys = (
        ('cp5', KEYS[K_CP5]),
        ('cmd_post', KEYS[K_CMD_POST]),
        ('cp10', KEYS[K_HIGH_CMD]),
        ('auth_prop', KEYS[K_AUTH_PROP]),
        ('equip2', KEYS[K_EQUIP_SLOT]),
        ('fusion', KEYS[K_FUSION]),
        ('workshop', KEYS[K_WORKSHOP]),
        ('monument', KEYS[K_MONUMENT]),
        ('siege', KEYS[K_SIEGE]),
        ('choam_sup', KEYS[K_CHOAM_SUP]),
    )
    out = {}
    for fac in factions():
        by_dev = {}
        resolved = {}
        for tag, key in cap_keys:
            ts = [t for t, _ in candidates(fac, key)]
            resolved[tag] = tuple(ts)
            for t in ts:
                by_dev.setdefault(t, []).append(tag)
        combined = {dev: tuple(tags) for dev, tags in by_dev.items() if len(tags) > 1}
        fac_bldgs = {}
        for bid, info in buildings.items():
            if fac in info['not_for'] or (info['only_for'] and fac not in info['only_for']):
                continue
            unlocks = [t for t, _ in candidates(fac, Key('unlock', bid))]
            fac_bldgs[bid] = {
                'build_days': info['build_days'],
                'solari': info['solari'],
                'plascrete': info['plascrete'],
                'solari_upkeep': info['solari_upkeep'],
                'water_upkeep': info['water_upkeep'],
                'unlocked_by': unlocks[0] if unlocks else None,
            }
        mt_targets = tuple(t for t, _ in candidates(fac, KEYS[K_MIL_THREAT]))
        out[fac] = {
            'buildings': fac_bldgs,
            'combined_nodes': combined,
            'has_auth_prop': bool(resolved['auth_prop']),
            'cp5_splits_cmd_post': resolved['cp5'] != resolved['cmd_post'],
            'has_siege': bool(resolved['siege']),
            'has_fusion': bool(resolved['fusion']),
            'has_mil_threat': bool(resolved['fusion']) and mt_targets != resolved['fusion'],
            'has_monument': bool(resolved['monument']),
            'defense_keys': DEFENSE_KEYS,
            'opportunity_keys': FACTION_OPPORTUNITY_KEYS.get(fac, ()),
        }
    return out


BUILDINGS = _build_buildings()
FACTION_CATALOG = _build_faction_catalog(BUILDINGS)


def check_catalog(max_owners=6):
    """Validate owner mask limit and verify every key in KEYS resolves for at least one faction."""
    if not 0 < len(OWNERS) <= max_owners:
        raise ValueError(f'research: {len(OWNERS)} owners, at most {max_owners}')
    facs = factions()
    for key in KEYS:
        if not any(candidates(f, key) for f in facs):
            raise ValueError(f'research: key {key} has no development in any faction tree')
