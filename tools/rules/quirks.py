"""Village quirk-stacking and Corrino AdministrativeConsolidation scoring (`rules/econ.py` helper).

Reads `ent.Structure.villageTraits` (`hxbit.ArrayProxyData.array` of trait ID strings) directly because
`logic.Upgrades.getUpgradeFactor()` returns 1.0 on domain/conversion/all-domain village quirks (`Merchants`,
`DataBrokers`, `DesertMiners`, `SupplyChains`, `Versatile`, `IntersectingData`, `WaterTraders`, `GlassSculptors`,
`HardWorkers`, `WellDiggers`, `StrongNetwork`, `Plunderers`). Scores `InvestmentOffice`, Corrino `PropagandaOffice`,
quirk-matched domain outputs, 3-domain completion, Corrino 4-same-domain upkeep consolidation, and `ProcessingPlant`.
"""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403
from rules.deploybase import DEPLOY_RES_MAP
from rules.vgate import vanilla_gate

INV_SOL_NET_MIN = -10     # min net Solari/day for InvestmentOffice unless Solari stock >= INV_SOL_STOCK_MIN
INV_SOL_STOCK_MIN = 200   # fallback Solari stock floor for InvestmentOffice when net Solari < INV_SOL_NET_MIN
INV_BONUS_LO = 30         # InvestmentOffice score boost on 1 econ quirk / Spice+ing_hw / special region
INV_BONUS_HI = 50         # InvestmentOffice score boost on >=2 econ quirks or 1-hop Corrino with >=1 econ quirk
PROP_AUTH_NET_MIN = 6.0   # min net Authority/day before Corrino builds PropagandaOffice (-1 Auth/day upkeep; post-build >= 5.0/day)
PROP_VILLAGES_MIN = 8     # min owned villages before Corrino builds PropagandaOffice (preserve Authority during expansion)
PROP_MAX_BUILT = 2        # empire-wide cap on PropagandaOffice (caps permanent Authority drain at -2.0/day)
PROP_OCC_MIN = 3          # min occupied building slots on a qualifying high-output village for PropagandaOffice
PROP_BONUS = 35           # PropagandaOffice score boost on qualifying Corrino villages
PROP_PEN = 250.0          # fallback PropagandaOffice score penalty when called without a hard-veto `nan_lbl`
THREE_DOM_BONUS = 25      # base 3rd-domain completion bonus on SupplyChains / Versatile / IntersectingData / FussyPeople (x stacks)
COR_CONS2_BONUS = 18      # Corrino AdministrativeConsolidation synergy at domainCount == 2 (Economy / Statecraft)
COR_CONS3_BONUS = 34      # Corrino AdministrativeConsolidation synergy at domainCount == 3 (completes 4-same -20% upkeep)
PROC_PLANT_BONUS = 22     # ProcessingPlant priority boost on PreciousMetals villages (+16..+42 net Solari/day)
MERCH_SOL_PER_BLD = 3     # Merchants: +3 Solari/day per Economy building per quirk stack
DBROK_SOL_PER_BLD = 3     # DataBrokers: +3 Solari/day per Statecraft building per quirk stack
DMIN_PC_PER_BLD = 1       # DesertMiners: +1 Plascrete/day per Economy building per quirk stack
GLASS_SOL_PER_FAC = 5     # GlassSculptors: 0.5 x 10 Plascrete = +5 Solari/day per PlascreteFactory per quirk stack
COR_DUP_BONUS = (         # Corrino 1-hop 2x stacking bonuses on high-ROI buildings (when count == 1 & empty slot > 0)
    ('SpiceSilos', 30),
    ('InvestmentOffice', 32),
    ('ResearchHub', 22),
    ('Marketplace', 28),
    ('CraftsWorkshop', 25),
)
RH_KN_LOW = 12            # net Knowledge/day below which ResearchHub gets RH_LOW_BONUS
RH_KN_MID = 17            # net Knowledge/day below which ResearchHub gets RH_MID_BONUS
RH_KN_HIGH = 24.0         # net Knowledge/day below which booming mid-game empires get RH_HIGH_BONUS
RH_LOW_BONUS = 24         # early Knowledge ramp bonus for ResearchHub when kn < RH_KN_LOW
RH_MID_BONUS = 12         # mid Knowledge ramp bonus for ResearchHub when RH_KN_LOW <= kn < RH_KN_MID
RH_HIGH_BONUS = 9.0       # mid-game Knowledge scaling bonus when RH_KN_MID <= kn < RH_KN_HIGH
RH_HIGH_MIN_STRUCTS = 7   # min owned structures for mid-game RH_HIGH_BONUS tier
RH_HIGH_SOL_MIN = 60.0    # min net Solari/day for mid-game RH_HIGH_BONUS tier (unless stock >= RH_HIGH_SOL_STOCK)
RH_HIGH_SOL_STOCK = 950.0 # fallback Solari stock floor for mid-game RH_HIGH_BONUS tier
RH_OPEN_PC_MIN = 45.0     # min net Plascrete/day before opening ResearchHub ramp fires (or g >= RH_OPEN_TIME / Scientists)
RH_OPEN_TIME = 450.0      # game time (s) after which opening ResearchHub ramp fires regardless of Plascrete/day
RH_WATER_MIN = 8          # min net Water/day for ResearchHub ramp bonus (preserves Water headroom before deficit)
RH_MAX_COR_1HOP = 2       # max ResearchHubs per village (matches Corrino 1-hop 2x passive; stops 3x/4x slot spam)
RH_MAX_OTHER = 1          # max ResearchHubs getting ramp bonus on non-Corrino / non-1-hop villages
RH_SOL_NET_MIN = 20       # min net Solari/day for first 2 ResearchHubs ramp bonus (unless stock >= RH_SOL_STOCK_MIN)
RH_SOL_STOCK_MIN = 400    # fallback Solari stock floor for first 2 ResearchHubs ramp bonus
RH_THIRD_CNT = 2          # empire-wide ResearchHub count at/above which Solari gating tightens (3rd+ ResearchHub)
RH_THIRD_SOL_MIN = 35.0   # min net Solari/day for 3rd+ ResearchHub ramp & Corrino dup bonus (spicearb-safe)
RH_CRUNCH_SOL_MIN = 25.0  # net Solari/day below which 3rd+ ResearchHub gets -RH_CRUNCH_PEN (unless stock bypass holds)
RH_CRUNCH_PEN = 25        # score penalty on 3rd+ ResearchHub when sol_net < RH_CRUNCH_SOL_MIN
SOL_STOCK_BYPASS = 950.0        # Solari stock bypassing 3rd+ PlascreteFactory/ResearchHub sol_net gates (when no dbres)
SOL_STOCK_DBRES_BYPASS = 2500.0 # Solari stock bypassing those gates even while Corrino dbres Base #2 hold is active
RES_NEED_CAP_NOBANK = 2   # max need for bank==0 resources (Water/Knowledge/FuelCell/CP); guards emit_need div-by-0 at stock < 0
RES_NEED_CAP_BANK = 3     # max need for banked resources; guards Inf/NaN under extreme debt (int consts reuse B.const)
WATER_EMERG_HI = 10       # net Water/day below which DewCollector gets tier-1 emergency boost (+40 best / +20 MB)
WATER_EMERG_LO = 6        # net Water/day below which DewCollector gets tier-2 critical boost (+70 best / +35 fallback)
WATER_EMERG_BEST1 = 40    # added atop WFIRST_W (20) -> +60 on best open wind when 6 <= wat < 10
WATER_EMERG_BEST2 = 70    # added atop WFIRST_W (20) -> +90 on best open wind when wat < 6 (still < first-Spice Refinery)
WATER_EMERG_ALT1 = 20     # added atop WMB_W (10) -> +30 on 1-hop MB (or +20 on wind >= 3 / WindTrap >= 2) when 6 <= wat < 10
WATER_EMERG_ALT2 = 35     # added atop WMB_W (10) -> +45 on 1-hop MB (or +35 on any open wind >= 2) when wat < 6
WAT_MARG_MIN_STRUCTS = 4  # min owned structures before proactive midgame Water-margin boost activates
WAT_MARG_HI = 14          # net Water/day below which DewCollector (wind >= 3) / WindTrap (wind >= 2) gets +WAT_MARG_BONUS_LO (+30)
WAT_MARG_MID = 12         # net Water/day below which 1-hop MB DewCollector on wind >= 2 gets +WAT_MARG_BONUS_LO (+30)
WAT_MARG_LO = 8           # net Water/day below which DewCollector/WindTrap gets +WAT_MARG_BONUS_HI (+55)
WAT_MARG_BONUS_LO = 30    # proactive midgame Water-margin boost when 8 <= wat_net < 14 (keeps maxSupply >= 170-200)
WAT_MARG_BONUS_HI = 55    # critical midgame Water-margin boost when wat_net < 8 (before < 5 crashes maxSupply to 70)
WAT_CAMP_TARGET = 30.0    # net Water/day target during active PLAN_LEVEL >= 2 campaigns (unlocks maxSupply ~195 reach)
WAT_CAMP_MIN_STRUCTS = 6  # min owned structures before late-game campaign Water-for-supply target activates
WAT_CAMP_SUP_BONUS = 25.0 # campaign Water-for-supply bonus when PLAN_LEVEL >= 2, 12 <= wat < 30, structs >= 6, high-wind/MB/WT
EARLY_WATER_STRUCTS = 5   # owned structures below which wrank uses EARLY_WATER_NEED instead of WATER_NEED (25)
EARLY_WATER_NEED = 14     # opening net Water/day target (0..3 villages): avoids DewCollector spam at +18..23 starting water
EARLY_WATER_FLOOR = 8     # opening net Water/day floor for full WFIRST_W ramp (0 at 14 -> full +20 at <= 8)
MP_EMERG_WATER_MIN = 10   # min net Water/day before RecruitmentOffice gets Manpower-starvation boost
MP_EMERG_STOCK = 45       # Manpower stock below which Manpower-starvation boost can fire
MP_EMERG_NET = 2          # net Manpower/day at or below which tier-2 critical boost fires (+MP_EMERG_BONUS_HI)
MP_EMERG_NET_LO = 6       # net Manpower/day below which tier-1 boost fires when free CP >= MP_EMERG_CPF
MP_EMERG_NET_MID = 18.0   # net Manpower/day below which sustained-starvation tier fires when free CP >= MP_EMERG_CPF
MP_EMERG_CPF = 8          # min free CP for tier-1 / sustained-starvation Manpower boost (unfilled army stuck on Manpower)
MP_EMERG_BONUS_HI = 55    # critical RecruitmentOffice boost when mp < 45 & mpn <= 2 (below first-Spice Refinery / crit Water)
MP_EMERG_BONUS_LO = 40    # tier-1 RecruitmentOffice boost when mp < 45 & mpn < 6 & cpf >= 8 (bridges +4/-3 mpn oscillation)
MP_EMERG_MID = 32.0       # sustained-starvation RecruitmentOffice boost when mp < 45 & mpn < 18 & cpf >= 8
MP_EMERG_MAX = 2          # early-game empire-wide cap on owned+building RecruitmentOffices when structs < MP_EMERG_LATE_STRUCTS
MP_EMERG_MAX_LATE = 3     # mid/late-game cap on owned+building RecruitmentOffices when structs >= 8 & sol_net >= 40
MP_EMERG_LATE_STRUCTS = 8 # min owned structures to unlock 3rd RecruitmentOffice under Manpower starvation
MP_EMERG_SOL_MIN = 30.0   # net Solari/day below which empire-wide RecruitmentOffice cap tightens to 1
MP_EMERG_SOL_LATE = 40.0  # net Solari/day required to unlock 3rd RecruitmentOffice when structs >= 8
PC_NET_BASE = 45          # base Plascrete/day excess-penalty cap (plus PC_NET_PER_VIL x owned villages)
PC_NET_PER_VIL = 6        # additional Plascrete/day headroom per owned village before excess penalty fires
PC_EARLY_NET_MAX = 60     # net Plascrete/day below which first PlascreteFactory on an open village gets PC_EARLY_BONUS
PC_EARLY_SOL_MIN = 25.0   # min net Solari/day for early PlascreteFactory ramp bonus (first 2 factories)
PC_EARLY_SOL_STOCK_MIN = 500.0  # fallback Solari stock floor for first 2 PlascreteFactory ramp bonus
PC_EARLY_WAT_MIN = 12     # min net Water/day for early PlascreteFactory ramp bonus
PC_EARLY_MAX = 2          # empire-wide PlascreteFactory count at/above which 3rd+ factory requires PC_THIRD_SOL_MIN
PC_THIRD_SOL_MIN = 35.0   # min net Solari/day for 3rd+ PlascreteFactory (spicearb-safe; bypassed on high stock)
PC_THIRD_GLASS_SOL_MIN = 30  # lower Solari net floor for 3rd+ PlascreteFactory on GlassSculptors villages
PC_EARLY_BONUS = 28       # early PlascreteFactory ramp bonus (gets 2 early factories online by g=650)
PC_DUP_NET_MIN = 75       # net Plascrete/day at/above which a 2nd+ non-GlassSculptors PlascreteFactory gets penalized
PC_STOCK_NET_MIN = 65     # min net Plascrete/day before stock >= PC_STOCK_CAP triggers excess penalty / pcdump veto
PC_HARD_STOCK = 1500      # Plascrete stock at which non-quirk PlascreteFactory is hard-vetoed (with net >= PC_STOCK_NET_MIN)
PC_VETO_QUIRK_STOCK = 2000  # Plascrete stock (with net >= PC_HARD_NET) at which even GlassSculptors/Industrious are hard-vetoed
PC_VETO_SOLN_PCN = 45     # min net Plascrete/day (with stock >= 900 & soln < 40) for non-quirk PlascreteFactory hard veto
PC_HARD_NET = 80          # net Plascrete/day threshold for hard Plascrete saturation (all exemptions disabled)
PC_HARD_SOLN = 40         # net Solari/day below which non-quirk PlascreteFactory is hard-vetoed once stock >= pc_stock_cap
PC_HARD_SOLN_PCN = 30     # min net Plascrete/day for Solari-crunch soft excess penalty
PC_CONS_STOCK_CAP = 900   # Plascrete stock at or above which Corrino consolidation bonuses skip PlascreteFactory
PC_CONS_NET_CAP = 75      # net Plascrete/day at or above which Corrino consolidation bonuses skip PlascreteFactory
RDEM_AF_REDUNDANT_DIST = 150.0  # Airfield within this of an active Main Base is redundant (matches AF_CAMP_FWD_MIN)
RDEM_PROTECT_SCORE = 1e6        # replace-demolition sentinel score protecting forward Airfields & active SpiceSilos
MILB_CP_FREE = 5                # free CP below which village MilitaryBase gets CP-cap infrastructure boost
MILB_MIN_STRUCTS = 6            # min owned structures for MilitaryBase CP-cap boost
MILB_SOL_NET_MIN = 30           # min net Solari/day for MilitaryBase (-12 Sol/d upkeep)
MILB_WATER_MIN = 8              # min net Water/day for MilitaryBase (-2 Water/d upkeep)
MILB_TARGET_HI = 2              # empire-wide MilitaryBase count below which full MILB_BONUS_HI applies
MILB_TARGET_MAX = 4             # standard max empire-wide MilitaryBase count receiving CP-cap boost (scales to 70 CP)
MILB_TARGET_BOOM = 5            # booming-economy max MilitaryBase count when sol_net >= MILB_BOOM_SOL_NET (scales to 75 CP)
MILB_BOOM_SOL_NET = 250         # net Solari/day threshold unlocking 5th MilitaryBase CP-cap boost
MILB_BONUS_HI = 48              # MilitaryBase boost when cp_free < 5, structs >= 6, count < 2
MILB_BONUS_LO = 32              # MilitaryBase boost when cp_free < 5, structs >= 6, count in [2, max)
FC_GROSS_TARGET = 20            # target gross FuelCell production for dfuel factions (Cronos + drones + airfields)
FC_CRIT_FREE = 10               # free FuelCell below which dfuel FuelCellFactory / Main_FusionPlant gets critical boost
FC_CRIT_BONUS = 145             # critical FuelCellFactory boost (beats Main_* reservations so 150-PC factory builds immediately)
FC_FUSION_CRIT_BONUS = 45       # extra Main_FusionPlant boost when dfuel & (fc_cap < 20 or fc_free < 10)
MAINT_SOL_LOW = 80              # net Solari/day below which MaintenanceCenter gets extra upkeep-hygiene boost
MAINT_SOL_CRIT = 30             # net Solari/day below which MaintenanceCenter gets critical upkeep-hygiene boost
MAINT_WAT_MIN = 6               # min net Water/day for extra MaintenanceCenter boost (-2 Water/d upkeep)
MAINT_LOW_BONUS_LO = 24         # added atop MAINT_W (28 -> +52) when 30 <= sol_net < 80
MAINT_LOW_BONUS_HI = 42         # added atop MAINT_W (28 -> +70) when sol_net < 30
SILO_EARLY_WAT_MIN = 10         # min net Water/day for early SpiceSilos bonus (-2 Water/d upkeep)
SILO_EARLY_MAX = 2              # empire-wide SpiceSilos cap for early SpiceSilos timing bonus
SILO_EARLY_BONUS = 25           # extra SpiceSilos boost (+50 total atop SILO_W) on/adj to owned Spice with Refinery
FULL_VILLAGE_KEEP = ('Refinery', 'MissileBattery', 'CraftsWorkshop', 'SpacingGuildBranch', 'Airfield', 'WaterExtractor')

ECO_DOM_QUIRKS = frozenset({'Merchants', 'DesertMiners'})
STATE_DOM_QUIRKS = frozenset({'DataBrokers', 'StrongNetwork'})
THREE_DOM_QUIRKS = frozenset({'SupplyChains', 'Versatile', 'IntersectingData', 'FussyPeople'})
WATER_QUIRKS = frozenset({'WaterTraders'})
GLASS_QUIRKS = frozenset({'GlassSculptors'})
ING_HW_QUIRKS = frozenset({'IngeniousMind', 'HardWorkers', 'Versatile'})
_EXTRA_ECON_QUIRKS = frozenset({'WellDiggers', 'Contacts', 'Scholarly', 'Industrious', 'Scientists',
                                'SecretHolders', 'YouthfullEargerness'})

# Compact i32 bitmask of CDB VillageSpecialty traits (computed once per structure in rules/quirkscore.py).
Q_MERCH = 1 << 0
Q_DBROK = 1 << 1
Q_DMIN = 1 << 2
Q_PLUND = 1 << 3
Q_SNET = 1 << 4
Q_SUPPLY = 1 << 5
Q_VERS = 1 << 6
Q_INTER = 1 << 7
Q_FUSSY = 1 << 8
Q_WTRAD = 1 << 9
Q_GLASS = 1 << 10
Q_HW = 1 << 11
Q_ING = 1 << 12
Q_SCHOL = 1 << 13
Q_SCI = 1 << 14
Q_SEC = 1 << 15
Q_IND = 1 << 16
Q_YOUTH = 1 << 17
Q_WELL = 1 << 18
Q_CONT = 1 << 19
Q_HANDY = 1 << 20
Q_3DOM = Q_SUPPLY | Q_VERS | Q_INTER | Q_FUSSY
Q_PC_PROT = Q_GLASS | Q_IND
QUIRK_BITS = (
    ('Merchants', Q_MERCH),
    ('DataBrokers', Q_DBROK),
    ('DesertMiners', Q_DMIN),
    ('Plunderers', Q_PLUND),
    ('StrongNetwork', Q_SNET),
    ('SupplyChains', Q_SUPPLY),
    ('Versatile', Q_VERS),
    ('IntersectingData', Q_INTER),
    ('FussyPeople', Q_FUSSY),
    ('WaterTraders', Q_WTRAD),
    ('GlassSculptors', Q_GLASS),
    ('HardWorkers', Q_HW),
    ('IngeniousMind', Q_ING),
    ('Scholarly', Q_SCHOL),
    ('Scientists', Q_SCI),
    ('SecretHolders', Q_SEC),
    ('Industrious', Q_IND),
    ('YouthfullEargerness', Q_YOUTH),
    ('WellDiggers', Q_WELL),
    ('Contacts', Q_CONT),
    ('GoodHandymen', Q_HANDY),
)


def _village_specialty_rows():
    return [r for r in game_rows('trait', False)
            if ((r.get('props') or {}).get('tip') or {}).get('cat') == 'VillageSpecialty']


def sol_quirks():
    """CDB-derived VillageSpecialty trait IDs that directly produce or multiply village Solari/Spice output."""
    out = set()
    for r in _village_specialty_rows():
        tid = r['id']
        if tid in ING_HW_QUIRKS:
            out.add(tid)
            continue
        for a in r.get('attributes') or []:
            if (a.get('target') or {}).get('resource') == 'Solari' and a.get('ref') != 'EnemyDeath_AllyRegionTResGain_Flat':
                out.add(tid)
                break
    return frozenset(out)


def econ_quirks():
    """CDB-derived VillageSpecialty trait IDs worth multiplying with InvestmentOffice."""
    valid = {r['id'] for r in _village_specialty_rows()}
    wanted = (sol_quirks() | ECO_DOM_QUIRKS | STATE_DOM_QUIRKS | THREE_DOM_QUIRKS
              | WATER_QUIRKS | GLASS_QUIRKS | _EXTRA_ECON_QUIRKS)
    return frozenset(wanted & valid)


SOL_QUIRKS = sol_quirks()
ECON_QUIRKS = econ_quirks()


def village_domain_kinds():
    """{'Economy': tuple, 'Statecraft': tuple, 'Military': tuple} of buildable village buildings from CDB."""
    out = {'Economy': [], 'Statecraft': [], 'Military': []}
    for r in game_rows('building', False):
        bid = r.get('id') or ''
        dom = r.get('domain')
        cat = ((r.get('props') or {}).get('tip') or {}).get('cat')
        if (dom in out and cat in ('Buildings', 'MajorBuilding')
                and not bid.startswith(('Main_', 'MB', 'SI')) and bid != 'NuclearSilo'):
            out[dom].append(bid)
    return {d: tuple(sorted(v)) for d, v in out.items()}


def _emit_fac_upg_cnt(fb, cx, fac, kind_reg):
    """i32 reg: `fac.getUpgradeFactionCount(kind_reg, null)`."""
    gufc = cx.fn('ent.Faction.getUpgradeFactionCount')
    fnul = fb.reg(cx.code.types[gufc.type.value].definition.args[2].value)
    fb.op('Null', dst=fnul)
    cnt = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=cnt, fun=gufc.findex.value, arg0=fac, arg1=kind_reg, arg2=fnul)
    return cnt


def _emit_sol_stock_bypass(fb, b, cx, fac, ok_lbl):
    """Jump to `ok_lbl` when `sol_stock >= SOL_STOCK_BYPASS` (950) and either `dbres[fac]` is inactive or
    `sol_stock >= SOL_STOCK_DBRES_BYPASS` (2500), so `spicearb`-suppressed `sol_net` never stalls 3rd+ buildings."""
    u = _uid('ssb')
    sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    fb.op('JSLt', a=sol, b=b.const('f64', SOL_STOCK_BYPASS), offset=u + 'n')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, DEPLOY_RES_MAP), fb.dyn(fac)),
          offset=ok_lbl)
    fb.op('JSGte', a=sol, b=b.const('f64', SOL_STOCK_DBRES_BYPASS), offset=ok_lbl)
    fb.label(u + 'n')


def emit_full_village_skip(fb, b, cx, fac, s, ks, why, nan_lbl):
    """Immediately drop (`NaN`, why=`full`) ordinary village building pairs on full villages (`getEmptyOutpostSlots <= 0`),
    exempting `FULL_VILLAGE_KEEP` unconditionally (`rules/wdem.py` already runs upstream for water crises)."""
    del fac
    zi = b.const('i32', 0)
    u = _uid('fvs')
    done, vil = u + 'd', u + 'v'
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset=done)
    sk = b.field(s, 'kind')
    fb.op('JNull', reg=sk, offset=done)
    for vk in ('Village', 'VillageFortified'):
        fb.op('JEq', a=b.call('String.__compare', sk, fb.dyn(fb.string(vk))), b=zi, offset=vil)
    fb.op('JAlways', offset=done)
    fb.label(vil)
    fb.op('JSGt', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=zi, offset=done)
    for keep_k in FULL_VILLAGE_KEEP:
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(keep_k))), b=zi, offset=done)
    fb.op('Mov', dst=why, src=fb.string('full'))
    fb.op('JAlways', offset=nan_lbl)
    fb.label(done)


def emit_pc_early_ramp(fb, b, cx, fac, s, up, res):
    """Boost the first `PlascreteFactory` on an open village by `+PC_EARLY_BONUS` (+28) while net Plascrete < 60/d,
    Water net >= 12/d, and Solari net >= `PC_EARLY_SOL_MIN` (25, or stock >= 500, first 2) / `PC_THIRD_SOL_MIN`
    (35, 3rd+, or `_emit_sol_stock_bypass`)."""
    zi = b.const('i32', 0)
    u = _uid('pcr')
    done, s_ok, c3 = u + 'd', u + 's', u + 'c3'
    fb.op('JNull', reg=up, offset=done)
    fb.op('JSLte', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=zi, offset=done)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_PLASCRETE)),
          b=b.const('f64', PC_EARLY_NET_MAX), offset=done)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER)),
          b=b.const('f64', PC_EARLY_WAT_MIN), offset=done)
    soln = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    fcnt = _emit_fac_upg_cnt(fb, cx, fac, fb.string('PlascreteFactory'))
    fb.op('JSGte', a=fcnt, b=b.const('i32', PC_EARLY_MAX), offset=c3)
    fb.op('JSGte', a=soln, b=b.const('f64', PC_EARLY_SOL_MIN), offset=s_ok)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', PC_EARLY_SOL_STOCK_MIN), offset=s_ok)
    fb.op('JAlways', offset=done)
    fb.label(c3)
    fb.op('JSGte', a=soln, b=b.const('f64', PC_THIRD_SOL_MIN), offset=s_ok)
    _emit_sol_stock_bypass(fb, b, cx, fac, s_ok)
    fb.op('JAlways', offset=done)
    fb.label(s_ok)
    gkc = cx.fn('logic.Upgrades.getKindCount')
    nref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=nref)
    kcnt = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=kcnt, fun=gkc.findex.value, arg0=up, arg1=fb.string('PlascreteFactory'), arg2=nref)
    fb.op('JNotEq', a=kcnt, b=zi, offset=done)
    fb.op('Add', dst=res, a=res, b=b.const('f64', PC_EARLY_BONUS))
    fb.label(done)


def emit_pc_excess_pen(fb, b, cx, fac, up, qmask, res, pc_stock_cap, pc_excess_pen, pc_net_floor,
                       nan_lbl=None, why=None):
    """Hard `NaN`-veto `PlascreteFactory` under `pcdump` saturation (`pc >= 1500 && pcn >= 65`, OR
    `pc >= 900 && pcn >= 45 && soln < 40`, exempting `GlassSculptors` & `Industrious` until `pc >= 2000 && pcn >= 80`),
    and apply `-pc_excess_pen` for softer excess conditions (3rd+ Solari gate, duplicate >= 75/d, village-scaled cap)."""
    i32, f64 = cx.t('i32'), cx.t('f64')
    zi = b.const('i32', 0)
    u = _uid('pcx')
    done, pen, veto, chk_q, nc, chk3 = u + 'x', u + 'p', u + 'v', u + 'q', u + 'nc', u + 'c3'
    pcn = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_PLASCRETE))
    pc = b.call('ent.Faction.getResource', fac, b.const('i32', RES_PLASCRETE))
    soln = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    is_pcq, is_gl = fb.reg(i32), fb.reg(i32)
    fb.op('And', dst=is_pcq, a=qmask, b=b.const('i32', Q_PC_PROT))
    fb.op('And', dst=is_gl, a=qmask, b=b.const('i32', Q_GLASS))
    # Hard saturation veto (all villages, including GlassSculptors & Industrious): pc >= 2000 & pcn >= 80
    fb.op('JSLt', a=pc, b=b.const('f64', PC_VETO_QUIRK_STOCK), offset=u + 'vq')
    fb.op('JSGte', a=pcn, b=b.const('f64', PC_HARD_NET), offset=veto if nan_lbl is not None else pen)
    fb.label(u + 'vq')
    # Standard pcdump saturation veto (non-GlassSculptors/Industrious): (pc>=1500 & pcn>=65) OR (pc>=900 & pcn>=45 & soln<40)
    fb.op('JNotEq', a=is_pcq, b=zi, offset=chk3)
    fb.op('JSLt', a=pc, b=b.const('f64', PC_HARD_STOCK), offset=u + 'vs')
    fb.op('JSGte', a=pcn, b=b.const('f64', PC_STOCK_NET_MIN), offset=veto if nan_lbl is not None else pen)
    fb.label(u + 'vs')
    fb.op('JSLt', a=pc, b=b.const('f64', pc_stock_cap), offset=chk3)
    fb.op('JSLt', a=pcn, b=b.const('f64', PC_VETO_SOLN_PCN), offset=u + 'vs2')
    fb.op('JSLt', a=soln, b=b.const('f64', PC_HARD_SOLN), offset=veto if nan_lbl is not None else pen)
    fb.label(u + 'vs2')
    fb.op('JSLt', a=pcn, b=b.const('f64', PC_HARD_SOLN_PCN), offset=chk3)
    fb.op('JSLt', a=soln, b=b.const('f64', PC_HARD_SOLN), offset=pen)
    fb.label(chk3)
    fcnt = _emit_fac_upg_cnt(fb, cx, fac, fb.string('PlascreteFactory'))
    fb.op('JSLt', a=fcnt, b=b.const('i32', PC_EARLY_MAX), offset=chk_q)
    fb.op('JSGte', a=soln, b=b.const('f64', PC_THIRD_SOL_MIN), offset=chk_q)
    _emit_sol_stock_bypass(fb, b, cx, fac, chk_q)
    fb.op('JEq', a=is_gl, b=zi, offset=pen)
    fb.op('JSLt', a=soln, b=b.const('f64', PC_THIRD_GLASS_SOL_MIN), offset=pen)
    fb.label(chk_q)
    fb.op('JNotEq', a=is_pcq, b=zi, offset=done)
    fb.op('JNull', reg=up, offset=u + 'nd')
    fb.op('JSLt', a=pcn, b=b.const('f64', PC_DUP_NET_MIN), offset=u + 'nd')
    gkc = cx.fn('logic.Upgrades.getKindCount')
    nref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=nref)
    kcnt = fb.reg(i32)
    fb.op('Call3', dst=kcnt, fun=gkc.findex.value, arg0=up, arg1=fb.string('PlascreteFactory'), arg2=nref)
    fb.op('JSGte', a=kcnt, b=b.const('i32', 1), offset=pen)
    fb.label(u + 'nd')
    cap, nv = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=cap, src=b.const('f64', pc_net_floor))
    vs = b.call('ent.Faction.getVillages', fac)
    fb.op('JNull', reg=vs, offset=nc)
    fb.op('ToSFloat', dst=nv, src=b.field(vs, 'length'))
    fb.op('Mul', dst=nv, a=nv, b=b.const('f64', PC_NET_PER_VIL))
    fb.op('Add', dst=nv, a=nv, b=b.const('f64', PC_NET_BASE))
    fb.op('JSLte', a=nv, b=cap, offset=nc)
    fb.op('Mov', dst=cap, src=nv)
    fb.label(nc)
    fb.op('JSGte', a=pcn, b=cap, offset=pen)
    fb.op('JSLt', a=pcn, b=b.const('f64', PC_STOCK_NET_MIN), offset=done)
    fb.op('JSLt', a=pc, b=b.const('f64', pc_stock_cap), offset=done)
    fb.label(pen)
    fb.op('Sub', dst=res, a=res, b=b.const('f64', pc_excess_pen))
    fb.op('JAlways', offset=done)
    if nan_lbl is not None:
        fb.label(veto)
        if why is not None:
            fb.op('Mov', dst=why, src=fb.string('pccap'))
        fb.op('JAlways', offset=nan_lbl)
    fb.label(done)


def _emit_mb_adj_hops(fb, b, cx, fac, z, hops):
    """Set `hops = 1` if zone `z` borders ANY owned active Main Base in `fac.mainBases` (covers Base #1 and Base #2)."""
    i32 = cx.t('i32')
    zi, i1 = b.const('i32', 0), b.const('i32', 1)
    u = _uid('mbh')
    done, ml, nl = u + 'd', u + 'ml', u + 'nl'
    fb.op('JEq', a=hops, b=i1, offset=done)
    fb.op('JNull', reg=z, offset=done)
    mbs = b.field(fac, 'mainBases')
    fb.op('JNull', reg=mbs, offset=done)
    znb = b.field(z, 'neighbors')
    fb.op('JNull', reg=znb, offset=done)
    mi, ni = fb.reg(i32), fb.reg(i32)
    me = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=mi, src=zi)
    b.loop_head(ml)
    fb.op('JSGte', a=mi, b=b.field(mbs, 'length'), offset=done)
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, mi), 'ent.Structure')
    fb.op('Incr', dst=mi)
    fb.op('JNull', reg=ms, offset=ml)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms), offset=ml)
    fb.op('Mov', dst=me, src=ms)
    mz = b.call('ent.Entity.get_zone', me)
    fb.op('JNull', reg=mz, offset=ml)
    fb.op('Mov', dst=ni, src=zi)
    b.loop_head(nl)
    fb.op('JSGte', a=ni, b=b.field(znb, 'length'), offset=ml)
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', znb, ni), 'ent.Zone')
    fb.op('Incr', dst=ni)
    fb.op('JNull', reg=nz, offset=nl)
    fb.op('JNotEq', a=nz, b=mz, offset=nl)
    fb.op('Mov', dst=hops, src=i1)
    fb.label(done)


def get_mb_adj_hops(cx, helpers, new_ids):
    """Return cached HL helper `(ent.Faction, ent.Zone, i32) -> i32` setting `hops = 1` if `z` borders any owned
    active Main Base in `fac.mainBases` (shared by `econ.py`, `wdem.py`, and `emit_quirk_building_bonus`)."""
    fid = helpers.get('_mb_adj_hops')
    if fid is not None:
        return fid
    i32 = cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Zone'), i32], i32)
    b = B(fb)
    res = fb.reg(i32)
    fb.op('Mov', dst=res, src=2)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    _emit_mb_adj_hops(fb, b, cx, 0, 1, res)
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_mb_adj_hops'] = fid
    return fid


def clamp_res_need(fb, b, cx, need, bank):
    """Clamp `need` (f64 reg from `need.emit_need`) to `[-1, cap]` so `bank == 0` resources in deficit (`stock < 0`,
    where `emit_need` divides `0 - stock` by `b2 == 0.0` -> `+Inf`) and `NaN` never corrupt `econ.py` scores to
    `-2147483648` (`Inf`/`NaN`). Ordered `JSLte` fails on both `> cap` (`+Inf`) and `NaN`."""
    cap_r = b.const('f64', RES_NEED_CAP_BANK if bank else RES_NEED_CAP_NOBANK)
    neg1 = b.const('f64', -1)
    u = _uid('crn')
    fb.op('JSLte', a=need, b=cap_r, offset=u + 'hi')
    fb.op('Mov', dst=need, src=cap_r)
    fb.label(u + 'hi')
    fb.op('JSGte', a=need, b=neg1, offset=u + 'ok')
    fb.op('Mov', dst=need, src=neg1)
    fb.label(u + 'ok')


def emit_water_emerg(fb, b, cx, wn, wfr, best, wmb, wopen, wb, min_alt1=3):
    """Escalate per-wind Water (`DewCollector`) bonus `wb` when net Water/day < `WATER_EMERG_HI` (10), ramping harder
    below `WATER_EMERG_LO` (6) so Water outscores ResearchHub / SpiceSilos / InvestmentOffice / Marketplace before Water
    ever drops to 0, while staying below first-Spice `Refinery` (`SPICE_FIRST_W` + Spice income). In tier-1
    (`6 <= wn < 10`, `wfr < best`), non-MB villages require `wfr >= min_alt1` (3 for `DewCollector`, 2 for `WindTrap`)."""
    u = _uid('wem')
    done = u + 'd'
    fb.op('JFalse', cond=wopen, offset=done)
    fb.op('JSGte', a=wn, b=b.const('f64', WATER_EMERG_HI), offset=done)
    fb.op('JSLt', a=wn, b=b.const('f64', WATER_EMERG_LO), offset=u + 'lo')
    fb.op('JSLt', a=wfr, b=best, offset=u + 'm1')
    fb.op('Add', dst=wb, a=wb, b=b.const('f64', WATER_EMERG_BEST1))
    fb.op('JAlways', offset=done)
    fb.label(u + 'm1')
    fb.op('JTrue', cond=wmb, offset=u + 'a1')
    fb.op('JSLt', a=wfr, b=b.const('f64', min_alt1), offset=done)
    fb.label(u + 'a1')
    fb.op('Add', dst=wb, a=wb, b=b.const('f64', WATER_EMERG_ALT1))
    fb.op('JAlways', offset=done)
    fb.label(u + 'lo')
    fb.op('JSLt', a=wfr, b=best, offset=u + 'm2')
    fb.op('Add', dst=wb, a=wb, b=b.const('f64', WATER_EMERG_BEST2))
    fb.op('JAlways', offset=done)
    fb.label(u + 'm2')
    fb.op('JTrue', cond=wmb, offset=u + 'a2')
    fb.op('JSLt', a=wfr, b=b.const('f64', 2), offset=done)
    fb.label(u + 'a2')
    fb.op('Add', dst=wb, a=wb, b=b.const('f64', WATER_EMERG_ALT2))
    fb.label(done)


def emit_mp_emerg(fb, b, cx, fac, s, res):
    """Boost `RecruitmentOffice` when Manpower is starving (`mp < MP_EMERG_STOCK` and Water >= `MP_EMERG_WATER_MIN`
    and village `s` has an empty slot; capped at `< 1` if `sol_net < 30`, `< MP_EMERG_MAX` (2) when `structs < 8`,
    and `< MP_EMERG_MAX_LATE` (3) once `structs >= 8` and `sol_net >= 40`): `+MP_EMERG_BONUS_HI` if `mpn <= 2`,
    else `+MP_EMERG_BONUS_LO` if `mpn < 6` & `cpf >= 8`, else `+MP_EMERG_MID` if `mpn < 18` & `cpf >= 8`."""
    u = _uid('mpe')
    done, lo, mid, rok, late = u + 'd', u + 'l', u + 'm', u + 'r', u + 't'
    fb.op('JSLte', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=b.const('i32', 0), offset=done)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER)),
          b=b.const('f64', MP_EMERG_WATER_MIN), offset=done)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', fac, b.const('i32', DEN_RES_MP)),
          b=b.const('f64', MP_EMERG_STOCK), offset=done)
    rcnt = _emit_fac_upg_cnt(fb, cx, fac, fb.string('RecruitmentOffice'))
    fb.op('JSGte', a=rcnt, b=b.const('i32', MP_EMERG_MAX_LATE), offset=done)
    fb.op('JSLt', a=rcnt, b=b.const('i32', 1), offset=rok)
    soln = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    fb.op('JSGte', a=rcnt, b=b.const('i32', MP_EMERG_MAX), offset=late)
    fb.op('JSLt', a=soln, b=b.const('f64', MP_EMERG_SOL_MIN), offset=done)
    fb.op('JAlways', offset=rok)
    fb.label(late)
    fb.op('JSLt', a=soln, b=b.const('f64', MP_EMERG_SOL_LATE), offset=done)
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=done)
    fb.op('JSLt', a=b.field(sts, 'length'), b=b.const('i32', MP_EMERG_LATE_STRUCTS), offset=done)
    fb.label(rok)
    mpn = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', DEN_RES_MP))
    fb.op('JSGt', a=mpn, b=b.const('f64', MP_EMERG_NET), offset=lo)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MP_EMERG_BONUS_HI))
    fb.op('JAlways', offset=done)
    fb.label(lo)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_CP)),
          b=b.const('f64', MP_EMERG_CPF), offset=done)
    fb.op('JSGte', a=mpn, b=b.const('f64', MP_EMERG_NET_LO), offset=mid)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MP_EMERG_BONUS_LO))
    fb.op('JAlways', offset=done)
    fb.label(mid)
    fb.op('JSGte', a=mpn, b=b.const('f64', MP_EMERG_NET_MID), offset=done)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MP_EMERG_MID))
    fb.label(done)


def emit_fc_needed(fb, b, cx, fac, yes_lbl):
    """Jump to `yes_lbl` when `fac` needs FuelCell infrastructure: `dfuel[fac]` is set, OR `fac` owns or is
    constructing `SpacingGuildBranch` (`getUpgradeFactionCount > 0`) AND (`fc_cap < FC_GROSS_TARGET` (20) or
    `fc_free < FC_CRIT_FREE` (10))."""
    u = _uid('fcn')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(fac)),
          offset=yes_lbl)
    fb.op('JSLte', a=_emit_fac_upg_cnt(fb, cx, fac, fb.string('SpacingGuildBranch')),
          b=b.const('i32', 0), offset=u + 'n')
    c_fc = b.const('i32', RES_FUEL)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResProd', fac, c_fc),
          b=b.const('f64', FC_GROSS_TARGET), offset=yes_lbl)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, c_fc),
          b=b.const('f64', FC_CRIT_FREE), offset=yes_lbl)
    fb.label(u + 'n')


def emit_fcf_bonus(fb, b, cx, fac, res, t, fc_low, fc_low_bonus, fc_need, fc_bonus):
    """Boost `FuelCellFactory` on eligible `GeothermalEnergy`/`R_Volcano` villages when `dfuel` or
    `SpacingGuildBranch` owned/constructing (verified by caller via `emit_fc_needed`): unconditional critical push
    (`FC_CRIT_BONUS`) whenever gross FuelCell < `FC_GROSS_TARGET` (20) or free FuelCell < `FC_CRIT_FREE` (10),
    else (for `dfuel` only) `fc_low_bonus` below `fc_low` and `fc_bonus` below `fc_need`."""
    del t
    u = _uid('fcf')
    c_fc = b.const('i32', RES_FUEL)
    fcn = b.call('ent.Faction.getCachedResNetProd', fac, c_fc)
    fcc = b.call('ent.Faction.getCachedResProd', fac, c_fc)
    fb.op('JSLt', a=fcc, b=b.const('f64', FC_GROSS_TARGET), offset=u + 'cb')
    fb.op('JSGte', a=fcn, b=b.const('f64', FC_CRIT_FREE), offset=u + 'n')
    fb.label(u + 'cb')
    fb.op('Add', dst=res, a=res, b=b.const('f64', FC_CRIT_BONUS))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'n')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(fac)), offset=u + 'd')
    fb.op('JSGte', a=fcn, b=b.const('f64', fc_need), offset=u + 'd')
    fb.op('JSGte', a=fcn, b=b.const('f64', fc_low), offset=u + 'm')
    fb.op('Add', dst=res, a=res, b=b.const('f64', fc_low_bonus))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'm')
    fb.op('Add', dst=res, a=res, b=b.const('f64', fc_bonus))
    fb.label(u + 'd')


def _emit_fusion_plant_bonus(fb, b, cx, fac, k, res):
    """Extra boost for Main Base `Main_FusionPlant` (+10 FC, the only faction-wide FC producer when no
    `GeothermalEnergy`/`R_Volcano` tile is owned) when `dfuel` (`fc_cap < 20` or `fc_free < 10`) OR
    `SpacingGuildBranch` is owned/constructing (`fc_cap < 10`, or `fc_cap < 20` and `fc_free < 10`)."""
    u = _uid('fcp')
    done, hit, sgb = u + 'd', u + 'h', u + 's'
    fb.op('JNotEq', a=b.call('String.__compare', k, fb.dyn(fb.string('Main_FusionPlant'))),
          b=b.const('i32', 0), offset=done)
    c_fc = b.const('i32', RES_FUEL)
    fcc = b.call('ent.Faction.getCachedResProd', fac, c_fc)
    fcn = b.call('ent.Faction.getCachedResNetProd', fac, c_fc)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(fac)), offset=sgb)
    fb.op('JSLt', a=fcc, b=b.const('f64', FC_GROSS_TARGET), offset=hit)
    fb.op('JSGte', a=fcn, b=b.const('f64', FC_CRIT_FREE), offset=done)
    fb.op('JAlways', offset=hit)
    fb.label(sgb)
    fb.op('JSLte', a=_emit_fac_upg_cnt(fb, cx, fac, fb.string('SpacingGuildBranch')),
          b=b.const('i32', 0), offset=done)
    fb.op('JSLt', a=fcc, b=b.const('f64', FC_CRIT_FREE), offset=hit)
    fb.op('JSGte', a=fcc, b=b.const('f64', FC_GROSS_TARGET), offset=done)
    fb.op('JSGte', a=fcn, b=b.const('f64', FC_CRIT_FREE), offset=done)
    fb.label(hit)
    fb.op('Add', dst=res, a=res, b=b.const('f64', FC_FUSION_CRIT_BONUS))
    fb.label(done)


def _emit_mil_base_bonus(fb, b, cx, s, fac, up, k, res, gkc, nref):
    """CP-cap infrastructure boost for village `MilitaryBase` (target up to 4 standard / 5 when booming with
    `sol_net >= 250` while `cp_free < 5` and `structs >= 6`, provided Solari net >= 30, Water net >= 8, empty
    slot > 0, and none here yet)."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    u = _uid('qmb')
    done, lp, ldone, lo, mx = u + 'd', u + 'l', u + 'e', u + 'o', u + 'm'
    fb.op('JNotEq', a=b.call('String.__compare', k, fb.dyn(fb.string('MilitaryBase'))), b=zi, offset=done)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_CP)),
          b=b.const('f64', MILB_CP_FREE), offset=done)
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=done)
    fb.op('JSLt', a=b.field(sts, 'length'), b=b.const('i32', MILB_MIN_STRUCTS), offset=done)
    soln = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    fb.op('JSLt', a=soln, b=b.const('f64', MILB_SOL_NET_MIN), offset=done)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER)),
          b=b.const('f64', MILB_WATER_MIN), offset=done)
    fb.op('JSLte', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=zi, offset=done)
    here = fb.reg(i32)
    fb.op('Call3', dst=here, fun=gkc.findex.value, arg0=up, arg1=k, arg2=nref)
    fb.op('JSGt', a=here, b=zi, offset=done)
    vs = b.call('ent.Faction.getVillages', fac)
    fb.op('JNull', reg=vs, offset=done)
    vlen = b.field(vs, 'length')
    mcnt, mcur, mi = (fb.reg(i32) for _ in range(3))
    fb.op('Mov', dst=mcnt, src=zi)
    fb.op('Mov', dst=mi, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=mi, b=vlen, offset=ldone)
    vs_ = b.cast(b.call('hl.types.ArrayObj.getDyn', vs, mi), 'ent.Structure')
    fb.op('Incr', dst=mi)
    fb.op('JNull', reg=vs_, offset=lp)
    vup = b.field(vs_, 'upgrades')
    fb.op('JNull', reg=vup, offset=lp)
    fb.op('Call3', dst=mcur, fun=gkc.findex.value, arg0=vup, arg1=k, arg2=nref)
    fb.op('Add', dst=mcnt, a=mcnt, b=mcur)
    fb.op('JAlways', offset=lp)
    fb.label(ldone)
    max_c = fb.reg(i32)
    fb.op('Mov', dst=max_c, src=b.const('i32', MILB_TARGET_MAX))
    fb.op('JSLt', a=soln, b=b.const('f64', MILB_BOOM_SOL_NET), offset=mx)
    fb.op('Mov', dst=max_c, src=b.const('i32', MILB_TARGET_BOOM))
    fb.label(mx)
    fb.op('JSGte', a=mcnt, b=max_c, offset=done)
    fb.op('JSGte', a=mcnt, b=b.const('i32', MILB_TARGET_HI), offset=lo)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MILB_BONUS_HI))
    fb.op('JAlways', offset=done)
    fb.label(lo)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MILB_BONUS_LO))
    fb.label(done)


def _emit_maint_sol_boost(fb, b, cx, fac, k, res):
    """Raise `MaintenanceCenter` score (atop `MAINT_W`) when Solari net drops below `MAINT_SOL_LOW` (+80/d),
    with a stronger tier below `MAINT_SOL_CRIT` (+30/d), gated on Water >= `MAINT_WAT_MIN`."""
    u = _uid('qms')
    done, lo = u + 'd', u + 'l'
    fb.op('JNotEq', a=b.call('String.__compare', k, fb.dyn(fb.string('MaintenanceCenter'))), b=b.const('i32', 0), offset=done)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER)),
          b=b.const('f64', MAINT_WAT_MIN), offset=done)
    soln = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    fb.op('JSGte', a=soln, b=b.const('f64', MAINT_SOL_LOW), offset=done)
    fb.op('JSGte', a=soln, b=b.const('f64', MAINT_SOL_CRIT), offset=lo)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINT_LOW_BONUS_HI))
    fb.op('JAlways', offset=done)
    fb.label(lo)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINT_LOW_BONUS_LO))
    fb.label(done)


def _emit_rh_ramp(fb, b, cx, fac, up, k, res, is_cor, hops, gkc, nref, nan_lbl=None, has_sci=None):
    """Cap per-village `ResearchHub` stacking (`RH_MAX_COR_1HOP` (2) / `RH_MAX_OTHER` (1), raised by +1 to 3 / 2 on
    `Scientists` villages so all factions exploit +1 limit) and boost `ResearchHub` while Knowledge lags."""
    i32 = cx.t('i32')
    u = _uid('rhr')
    done, sok, mid, s2 = u + 'd', u + 's', u + 'm', u + 's2'
    zi, i1 = b.const('i32', 0), b.const('i32', 1)
    fb.op('JNotEq', a=b.call('String.__compare', k, fb.dyn(fb.string('ResearchHub'))), b=zi, offset=done)
    rcnt = fb.reg(i32)
    fb.op('Call3', dst=rcnt, fun=gkc.findex.value, arg0=up, arg1=k, arg2=nref)
    max_cor, max_oth = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=max_cor, src=b.const('i32', RH_MAX_COR_1HOP))
    fb.op('Mov', dst=max_oth, src=b.const('i32', RH_MAX_OTHER))
    if has_sci is not None:
        fb.op('JFalse', cond=has_sci, offset=u + 'ns')
        fb.op('Incr', dst=max_cor)
        fb.op('Incr', dst=max_oth)
        fb.label(u + 'ns')
    fb.op('JSGte', a=rcnt, b=max_cor, offset=nan_lbl if nan_lbl is not None else done)
    fcnt = _emit_fac_upg_cnt(fb, cx, fac, k)
    soln = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    fb.op('JSLt', a=fcnt, b=b.const('i32', RH_THIRD_CNT), offset=u + 'r1')
    fb.op('JSGte', a=soln, b=b.const('f64', RH_CRUNCH_SOL_MIN), offset=u + 'r1')
    _emit_sol_stock_bypass(fb, b, cx, fac, u + 'r1')
    fb.op('Sub', dst=res, a=res, b=b.const('f64', RH_CRUNCH_PEN))
    fb.op('JAlways', offset=done)
    fb.label(u + 'r1')
    fb.op('JSLt', a=rcnt, b=max_oth, offset=u + 'rok')
    fb.op('JFalse', cond=is_cor, offset=done)
    fb.op('JNotEq', a=hops, b=i1, offset=done)
    fb.label(u + 'rok')
    pcok = u + 'po'
    if has_sci is not None:
        fb.op('JTrue', cond=has_sci, offset=pcok)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_PLASCRETE)),
          b=b.const('f64', RH_OPEN_PC_MIN), offset=pcok)
    fb.op('JSLt', a=b.field(_state(fb, b, cx), 'time'), b=b.const('f64', RH_OPEN_TIME), offset=done)
    fb.label(pcok)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER)),
          b=b.const('f64', RH_WATER_MIN), offset=done)
    fb.op('JSLt', a=fcnt, b=b.const('i32', RH_THIRD_CNT), offset=s2)
    fb.op('JSGte', a=soln, b=b.const('f64', RH_THIRD_SOL_MIN), offset=sok)
    _emit_sol_stock_bypass(fb, b, cx, fac, sok)
    fb.op('JAlways', offset=done)
    fb.label(s2)
    fb.op('JSGte', a=soln, b=b.const('f64', RH_SOL_NET_MIN), offset=sok)
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', RH_SOL_STOCK_MIN), offset=done)
    fb.label(sok)
    kn = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_KNOWLEDGE))
    fb.op('JSGte', a=kn, b=b.const('f64', RH_KN_LOW), offset=mid)
    fb.op('Add', dst=res, a=res, b=b.const('f64', RH_LOW_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(mid)
    fb.op('JSGte', a=kn, b=b.const('f64', RH_KN_MID), offset=u + 'hi')
    fb.op('Add', dst=res, a=res, b=b.const('f64', RH_MID_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(u + 'hi')
    fb.op('JSGte', a=kn, b=b.const('f64', RH_KN_HIGH), offset=done)
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=done)
    fb.op('JSLt', a=b.field(sts, 'length'), b=b.const('i32', RH_HIGH_MIN_STRUCTS), offset=done)
    fb.op('JSGte', a=soln, b=b.const('f64', RH_HIGH_SOL_MIN), offset=u + 'hb')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', RH_HIGH_SOL_STOCK), offset=done)
    fb.label(u + 'hb')
    fb.op('Add', dst=res, a=res, b=b.const('f64', RH_HIGH_BONUS))
    fb.label(done)


def _emit_cor_double_stack(fb, b, cx, fac, s, up, k, res, is_cor, hops, gkc, nref):
    """Reward Corrino 2x stacking of high-ROI buildings (`COR_DUP_BONUS`) on 1-hop Main-Base-adjacent villages
    when an empty slot exists and the village already holds exactly 1 copy of `k` (gating `ResearchHub` dupes on
    `sol_net >= RH_THIRD_SOL_MIN` or `_emit_sol_stock_bypass` once >= 2 `ResearchHub`s exist empire-wide)."""
    i32 = cx.t('i32')
    zi, i1 = b.const('i32', 0), b.const('i32', 1)
    u = _uid('cds')
    done = u + 'd'
    fb.op('JFalse', cond=is_cor, offset=done)
    fb.op('JNotEq', a=hops, b=i1, offset=done)
    fb.op('JSLte', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=zi, offset=done)
    kcnt = fb.reg(i32)
    fb.op('Call3', dst=kcnt, fun=gkc.findex.value, arg0=up, arg1=k, arg2=nref)
    fb.op('JNotEq', a=kcnt, b=i1, offset=done)
    for bid, bonus in COR_DUP_BONUS:
        nx = _uid('cdx')
        fb.op('JNotEq', a=b.call('String.__compare', k, fb.dyn(fb.string(bid))), b=zi, offset=nx)
        if bid == 'ResearchHub':
            fcnt = _emit_fac_upg_cnt(fb, cx, fac, k)
            r_ok = _uid('cdr')
            fb.op('JSLt', a=fcnt, b=b.const('i32', RH_THIRD_CNT), offset=r_ok)
            fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)),
                  b=b.const('f64', RH_THIRD_SOL_MIN), offset=r_ok)
            _emit_sol_stock_bypass(fb, b, cx, fac, r_ok)
            fb.op('JAlways', offset=done)
            fb.label(r_ok)
        fb.op('Add', dst=res, a=res, b=b.const('f64', bonus))
        fb.op('JAlways', offset=done)
        fb.label(nx)
    fb.label(done)


def _emit_water_margin_boost(fb, b, cx, s, fac, k, z, res, hops):
    """Proactive midgame Water-margin boost for `DewCollector` / `WindTrap` once `structs >= WAT_MARG_MIN_STRUCTS` (4):
    `+WAT_MARG_BONUS_HI` (+55) when net Water < `WAT_MARG_LO` (8, wind >= 2; or wind >= 1 when < `WATER_EMERG_LO` 6),
    `+WAT_MARG_BONUS_LO` (+30) when `< WAT_MARG_HI` (14, wind >= 3 or `WindTrap` wind >= 2) or
    `< WAT_MARG_MID` (12, 1-hop MB wind >= 2), and `+WAT_CAMP_SUP_BONUS` (+25) during active `PLAN_LEVEL >= 2`
    campaigns (`structs >= 6`, `12 <= wat < 30`, `wff >= 3` / `WindTrap wff >= 2` / 1-hop MB `wff >= 2`).
    Far non-MB 2-wind `DewCollector`s never get `+30` or `+25` at wat >= 8."""
    zi, i1 = b.const('i32', 0), b.const('i32', 1)
    u = _uid('qwm')
    hit, lo, hi, camp, done = u + 'h', u + 'l', u + 'i', u + 'c', u + 'd'
    is_wt = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=is_wt, value=False)
    fb.op('JEq', a=b.call('String.__compare', k, fb.dyn(fb.string('DewCollector'))), b=zi, offset=hit)
    fb.op('JNotEq', a=b.call('String.__compare', k, fb.dyn(fb.string('WindTrap'))), b=zi, offset=done)
    fb.op('Bool', dst=is_wt, value=True)
    fb.label(hit)
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=done)
    slen = b.field(sts, 'length')
    fb.op('JSLt', a=slen, b=b.const('i32', WAT_MARG_MIN_STRUCTS), offset=done)
    fb.op('JSLte', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=zi, offset=done)
    fb.op('JNull', reg=z, offset=done)
    wf = b.field(z, 'windForce')
    wff = fb.reg(cx.t('f64'))
    fb.op('ToSFloat' if fb.regs[wf] != cx.t('f64') else 'Mov', dst=wff, src=wf)
    fb.op('JSLt', a=wff, b=b.const('f64', 1), offset=done)
    wat = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER))
    fb.op('JSGte', a=wat, b=b.const('f64', WAT_MARG_HI), offset=camp)
    fb.op('JSLt', a=wat, b=b.const('f64', WAT_MARG_LO), offset=hi)
    fb.op('JSLt', a=wff, b=b.const('f64', 2), offset=done)
    fb.op('JSGte', a=wff, b=b.const('f64', 3), offset=lo)
    fb.op('JTrue', cond=is_wt, offset=lo)
    fb.op('JNotEq', a=hops, b=i1, offset=done)
    fb.op('JSLt', a=wat, b=b.const('f64', WAT_MARG_MID), offset=lo)
    fb.op('JAlways', offset=camp)
    fb.label(lo)
    fb.op('Add', dst=res, a=res, b=b.const('f64', WAT_MARG_BONUS_LO))
    fb.op('JAlways', offset=done)
    fb.label(hi)
    fb.op('JSGte', a=wff, b=b.const('f64', 2), offset=u + 'hb')
    fb.op('JSGte', a=wat, b=b.const('f64', WATER_EMERG_LO), offset=done)
    fb.label(u + 'hb')
    fb.op('Add', dst=res, a=res, b=b.const('f64', WAT_MARG_BONUS_HI))
    fb.op('JAlways', offset=done)
    fb.label(camp)
    fb.op('JSGte', a=wat, b=b.const('f64', WAT_CAMP_TARGET), offset=done)
    fb.op('JSLt', a=wat, b=b.const('f64', WAT_MARG_MID), offset=done)
    fb.op('JSLt', a=slen, b=b.const('i32', WAT_CAMP_MIN_STRUCTS), offset=done)
    fb.op('JSLt', a=wff, b=b.const('f64', 2), offset=done)
    fb.op('JSGte', a=wff, b=b.const('f64', 3), offset=u + 'ck')
    fb.op('JTrue', cond=is_wt, offset=u + 'ck')
    fb.op('JNotEq', a=hops, b=i1, offset=done)
    fb.label(u + 'ck')
    bks.plan_level_below(fb, b, cx, fac, 2, done)
    fb.op('Add', dst=res, a=res, b=b.const('f64', WAT_CAMP_SUP_BONUS))
    fb.label(done)


def _emit_early_silo_bonus(fb, b, cx, s, fac, up, k, z, res, gkc, nref):
    """Boost early `SpiceSilos` by `+SILO_EARLY_BONUS` (+25; +50 total atop `SILO_W`) when net Water >= 10,
    an empty slot exists, `s` has 0 `SpiceSilos`, `< SILO_EARLY_MAX` (2) exist empire-wide, and `s` is on or
    adjacent to an owned Spice village with a `Refinery`."""
    i32 = cx.t('i32')
    zi, i1 = b.const('i32', 0), b.const('i32', 1)
    u = _uid('esb')
    nb_chk, lp, boost, done = u + 'n', u + 'l', u + 'b', u + 'd'
    fb.op('JNotEq', a=b.call('String.__compare', k, fb.dyn(fb.string('SpiceSilos'))), b=zi, offset=done)
    fb.op('JNull', reg=z, offset=done)
    fb.op('JSLte', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=zi, offset=done)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER)),
          b=b.const('f64', SILO_EARLY_WAT_MIN), offset=done)
    kcnt = fb.reg(i32)
    fb.op('Call3', dst=kcnt, fun=gkc.findex.value, arg0=up, arg1=k, arg2=nref)
    fb.op('JNotEq', a=kcnt, b=zi, offset=done)
    fcnt = _emit_fac_upg_cnt(fb, cx, fac, k)
    fb.op('JSGte', a=fcnt, b=b.const('i32', SILO_EARLY_MAX), offset=done)
    ref_k = fb.string('Refinery')
    rcnt = fb.reg(i32)
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', z), offset=nb_chk)
    fb.op('Call3', dst=rcnt, fun=gkc.findex.value, arg0=up, arg1=ref_k, arg2=nref)
    fb.op('JSGte', a=rcnt, b=i1, offset=boost)
    fb.label(nb_chk)
    snb = b.field(z, 'neighbors')
    fb.op('JNull', reg=snb, offset=done)
    sni = fb.reg(i32)
    fb.op('Mov', dst=sni, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=sni, b=b.field(snb, 'length'), offset=done)
    snz = b.cast(b.call('hl.types.ArrayObj.getDyn', snb, sni), 'ent.Zone')
    fb.op('Incr', dst=sni)
    fb.op('JNull', reg=snz, offset=lp)
    fb.op('JNotEq', a=b.field(snz, 'owner'), b=fac, offset=lp)
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', snz), offset=lp)
    snv = b.call('ent.Zone.getVillage', snz)
    fb.op('JNull', reg=snv, offset=lp)
    snup = b.field(snv, 'upgrades')
    fb.op('JNull', reg=snup, offset=lp)
    fb.op('Call3', dst=rcnt, fun=gkc.findex.value, arg0=snup, arg1=ref_k, arg2=nref)
    fb.op('JSGte', a=rcnt, b=i1, offset=boost)
    fb.op('JAlways', offset=lp)
    fb.label(boost)
    fb.op('Add', dst=res, a=res, b=b.const('f64', SILO_EARLY_BONUS))
    fb.label(done)


def emit_rdem_protect(fb, b, cx, se, fac, ks, res):
    """In `checkBuildings`'s replace-demolition minimum loop (`econ.build_rdem_min`): protect our AI's non-redundant
    `Airfield`s (`_base_dist >= RDEM_AF_REDUNDANT_DIST`) and active `SpiceSilos` (own or adjacent owned Spice zone)
    from being demolished for scoring <= 0 in vanilla `getBuildingStructureScore`."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    u = _uid('rdp')
    silo, slp, prot, done = u + 's', u + 'l', u + 'p', u + 'd'
    fb.op('JNull', reg=fac, offset=done)
    vanilla_gate(fb, b, fac, done)
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Airfield'))), b=zi, offset=silo)
    db = _base_dist(fb, b, se, fac)
    fb.op('JSLt', a=db, b=b.const('f64', RDEM_AF_REDUNDANT_DIST), offset=done)
    fb.op('JAlways', offset=prot)
    fb.label(silo)
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('SpiceSilos'))), b=zi, offset=done)
    wz = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=wz, offset=done)
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', wz), offset=prot)
    snb = b.field(wz, 'neighbors')
    fb.op('JNull', reg=snb, offset=done)
    sni = fb.reg(i32)
    fb.op('Mov', dst=sni, src=zi)
    b.loop_head(slp)
    fb.op('JSGte', a=sni, b=b.field(snb, 'length'), offset=done)
    snz = b.cast(b.call('hl.types.ArrayObj.getDyn', snb, sni), 'ent.Zone')
    fb.op('Incr', dst=sni)
    fb.op('JNull', reg=snz, offset=slp)
    fb.op('JNotEq', a=b.field(snz, 'owner'), b=fac, offset=slp)
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', snz), offset=prot)
    fb.op('JAlways', offset=slp)
    fb.label(prot)
    fb.op('Mov', dst=res, src=b.const('f64', RDEM_PROTECT_SCORE))
    fb.label(done)


def emit_early_water_cap(fb, b, cx, fac, wcamp, wcap, wden, water_need, water_floor):
    """Set `(wcap, wden)` for `econ.py`'s `wrank` water steering: campaign target when `wcamp`,
    opening target `EARLY_WATER_NEED` (14, ramp span 6) while `structures.length < EARLY_WATER_STRUCTS`
    (prevents building DewCollectors ahead of PlascreteFactory/ResearchHub/RecruitmentOffice at +18..23
    starting water), and mid/late `WATER_NEED` (25) once the empire reaches 4+ villages."""
    u = _uid('ewc')
    fb.op('Mov', dst=wcap, src=b.const('f64', water_need))
    fb.op('Mov', dst=wden, src=b.const('f64', water_need - water_floor))
    fb.op('JFalse', cond=wcamp, offset=u + 'chk')
    fb.op('Mov', dst=wcap, src=b.const('f64', WAT_CAMP_TARGET))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'chk')
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=u + 'd')
    fb.op('JSGte', a=b.field(sts, 'length'), b=b.const('i32', EARLY_WATER_STRUCTS), offset=u + 'd')
    fb.op('Mov', dst=wcap, src=b.const('f64', EARLY_WATER_NEED))
    fb.op('Mov', dst=wden, src=b.const('f64', EARLY_WATER_NEED - EARLY_WATER_FLOOR))
    fb.label(u + 'd')
