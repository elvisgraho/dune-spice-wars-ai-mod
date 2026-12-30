"""Main-base buildings rank above village buildings once the income supports them (`main-rank`; docs/AI-POLICY.md "Main-base
buildings at normal stock"; killplan 20261218-112940, first match at the normal start of 1000 Solari, 500 Plascrete, +30-35 Plascrete a day).

The failure: every `Main_*` building costs 1000 Solari + 500 Plascrete (data `building`, first state) and vanilla scores them
0-17 (`bpick`: Hall -1..15, Command Post 1-13, Recruit Center 1-3, Recycling Vats -1..13), under every village building it
competes with (ResearchHub up to 41, Processing Plant 37, Recruitment Office 25, Refinery 24, Marketplace 22; 150 Plascrete each). The
pick that waits is noted by rules/reserve.py at its own score, so a main-base building never held anything from a village
building: Fremen built none, Smugglers the first at g6783, Harkonnen the Hall at g1947 and Command Post at g4164, Atreides the
Hall at g3784 and five more by g6286 while it ended on 11k idle Solari. GENERAL.md: "main base buildings outrank harvesters and
new villages"; experts build one as soon as 1000 Solari + 500 Plascrete exist (C10).

- **Rank**: a pair of a `Main_*` kind (data; the Authority kinds are rules/authbuild.py's, scored by the Authority they add) that
  can go up (checkAddUpgrade Success / MissingResources / TRANSIENT) and whose every short resource has a net production that
  pays the shortfall within RESERVE_DAYS scores max(vanilla, 0) + MAINB_RANK (rules/thresholds.py). Vanilla's order among the main
  buildings stays (the rank is added to each). A shortfall beyond the horizon (Solari at ~0 net production is hundreds of days) is
  not ranked: it keeps vanilla's score and holds nothing.
- **Reservation**: the pair notes its score on each resource it is short of (`reserve.put`, as rules/authbuild.py does), so the
  outermost hold (rules/reserve.py `reserve-hold`) keeps that resource from every lower-valued pair until it is paid; the
  highest-valued main-base building holds, the others wait behind it. A battery is held by its worth (rules/reserve.py `tdv`), not its +100 pick bonus: an uncovered standing stack stays above.
- **Unlocks** (what the building does, not only that it is a main-base building): the Command Post (+10 Command Points) scores one more
  MAINB_RANK while the net CommandPoint is below the cheapest army unit's upkeep (`cp_need`, data: Atreides 4) and its Solari is in stock (125938: Atreides `cp` 55 with `cpf` 0-2 from
  g1260, 219 `buyx` failures, 20k Solari idle, the Command Post at g5160). It goes into the reservation's score.
- **Districts**: a kind counts as buildable when any district of the main base takes it. The check passed district 0 only; in 125938
  Atreides' Command Post / Intel Agency / Embassy and, after their first buildings, Harkonnen's and Smugglers' main kinds read their
  vanilla score (`rwait` sc 13 / 16 / -13 against 58 for Harkonnen's Command Post), i.e. were not ranked (unverified cause: live check
  `mrank` rows for Main_Command / Main_IntelAgency).
- **Space and use (`mdead`)**: a kind whose every district answers NotEnoughSpace (a district's slots are full: `implInlineAddUpgrade`
  compares the buildings in the district with `getAllDistrictSlotTypes`, a count per district, no slot type) scores NaN: vanilla scored
  it 1-3 with no village building to beat it and picked it every pass (144005 d11fa3c: Atreides' LandsraadQuarters x5, ChoamBranch x3,
  CouncilChamber x2, HarvesterWorks x3 all `bres` r 77 after ten buildings). A kind whose benefit the faction cannot use now scores
  NaN too, so the slot stays free for one it can: from the data (`main_use`), a kind that gives Manpower or TrainingSlot needs the net
  CommandPoint to reach the cheapest army unit's upkeep (the Recruit Center and Military Academy at `cpf` <= 3 and Manpower at its
  cap), a kind that gives Influence capacity, charter cost or vote refund needs the Influence stock at CN_SURPLUS_KEEP of its cap or a
  live charter / Governor plan: the council objective's reserve (CN_RESERVE > 0) or a surplus investment (CN_PLAN, posted by
  rules/councilinv.py within CN_BEAT). Landsraad Quarters halves every click (`getInvestmentCost` multiplies by attribute 834).
  Re-read every pass: the kind returns when the state changes.
Log `mrank`: f, k, sc (vanilla), w (days to pay), new. Log `mdead`: f, k, sc (vanilla), why (`space` | `use`).
Fails safe: inner's score on error."""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.bscore import stage_fb
from rules.build import _AF_READY
from rules.econ_util import _nan_f
from rules.factions.vernius.economy import emit_bolig_district_bonus
from rules.reserve import put_cost

CP_RES = 13   # resource sheet index of CommandPoint (net a day = free Command Points)
_NOT_ARMY = ('Ship', 'Drone', 'Harvester', 'Ornithopter', 'Conquest', 'Aramsham')
MDOM_MAP = 'mdom'   # ObjectMap keyed by ent.Structure -> packed 3-bit-per-district domain mask (1=Econ, 2=Mil, 4=State at 3*d)
_DOM_BITS = (('Economy', 1), ('Military', 2), ('Statecraft', 4))
ECON_MAIN_RESERVE_DAYS = 45   # relaxed horizon for Solari/Intel-generating Main Base buildings (vs RESERVE_DAYS = 20)
ECON_MAIN_KINDS = (
    'Main_AdministrativeHall', 'Main_MasonGuild', 'Main_HarvesterWorks',
    'Main_ChoamBranch', 'Main_IntelAgency', 'Main_Monument', 'Main_ResearchCenter',
)
MIL_CP_KINDS = ('Main_Barracks', 'Main_MilitaryAcademy')
MAINB_MIL_CP_FREE = 5         # free CP below which Main_Command / Main_Barracks / Main_MilitaryAcademy get CP-cap priority
MAINB_MIL_MIN_STRUCTS = 6     # min owned structures for Main_Barracks / Main_MilitaryAcademy CP-cap priority
MAINB_MIL_CP_BONUS = 60       # strong CP-cap boost for Main_Barracks / Main_MilitaryAcademy (behind Main_Command)
MAINB_SGB_MIN_STRUCTS = 6     # min owned structures for dfuel SpacingGuildBranch ranking & reservation
MAINB_SGB_FC_FREE = 10        # min free FuelCell alternative threshold for SpacingGuildBranch priority
MAINB_SGB_FC_MIN = 10         # min gross FuelCell production before SpacingGuildBranch boost fires
MAINB_SGB_BONUS = 50          # SpacingGuildBranch score bonus (+45 MAINB_RANK + 50 + wonder-steer ~15 = ~110)
MAINB_SGB_SOL_NET = 25        # min net Solari/day for SpacingGuildBranch (-20 Sol/d upkeep)
MAINB_SGB_WAT_NET = 6         # min net Water/day for SpacingGuildBranch (-3 Water/d upkeep)
SGB_DEMOLISH = ('Marketplace', 'MonitoringStation', 'ResearchHub', 'DataCenter', 'PlascreteFactory',
                'RecruitmentOffice')
SGB_DEMOLISH_LAST = ('InvestmentOffice',)  # last-resort SGB victim only when no SGB_DEMOLISH filler stands
MAINB_DIST_BONUS = 25         # universal pure-district progression score bonus (partial L3 district)
MAINB_DIST_FINISH_BONUS = 35  # universal pure-district completion score bonus (final slot of L2 or L3 district)
MAINB_MONUMENT_BONUS = 40     # ImpBase Main_Monument score bonus once >= 1 Statecraft L2/L3 district is active
MAINB_MONUMENT_EC_BONUS = 95  # ImpBase Main_Monument bonus when Economy or Military L2/L3 (n_ec >= 2 or n_mi >= 2) is active
MAINB_MONUMENT_WRONG_BASE = 40  # ImpBase Main_Monument penalty on a base with 0 L2/L3 districts when another active ImpBase has one
MAINB_CORR_B2_MIL_BONUS = 35  # Corrino Base #2 (s != mb0, tot == 0) Military seeding bonus when Base #1 has n_ec >= 3
MAINB_MASON_BONUS = 25        # Main_MasonGuild bonus once >= MAINB_MASON_FULL full villages stand (+10 Sol/d each)
MAINB_MASON_FULL = 3          # min owned villages with 0 empty building slots for Main_MasonGuild bonus
MAINB_FUSION_BONUS = 40       # Main_FusionPlant bonus when dfuel & net FuelCell < MAINB_FUSION_FC
MAINB_FUSION_FC = 15          # net/free FuelCell below which Main_FusionPlant gets priority
MAINB_INTEL_BONUS = 85        # Main_IntelAgency bonus when net Intel/day < MAINB_INTEL_MIN & core up / Base #2+ (0+45+85=130 > Monument 104 / RecyclingVats 119, < FusionPlant 213 / Command 236)
MAINB_INTEL_MIN = 15          # net Intel/day below which Main_IntelAgency gets priority
RES_SPICE = 0                 # resource sheet index of Spice (getCachedResProd -> Spice/day)
MAINB_HARV_SPP = 25           # min gross Spice/day for Main_HarvesterWorks bonus
MAINB_HARV_REFS = 1           # min owned Spice Refineries for Main_HarvesterWorks bonus
MAINB_HARV_BONUS = 35         # Main_HarvesterWorks bonus once spp >= 25 or refs >= 1
MAINB_HARV_EC_BONUS = 50      # Main_HarvesterWorks bonus when n_ec >= 2 on `s`
MAINB_CHOAM_BONUS = 45        # Main_ChoamBranch bonus once >= MAINB_CHOAM_REFS Refineries or Spice prod >= MAINB_CHOAM_SPP
MAINB_CHOAM_REFS = 2          # min owned Spice Refineries for Main_ChoamBranch bonus
MAINB_CHOAM_SPP = 35          # min gross Spice/day for Main_ChoamBranch bonus (also covers Fremen/Vernius)
MAINB_CMD_UPK_BONUS = 35      # Main_Command bonus once cp_used >= MAINB_CMD_CP_USED (-30% army Solari upkeep ROI)
MAINB_CMD_CP_USED = 20        # army CP used at or above which Main_Command gets upkeep-ROI priority
MAINB_CMD_STRESS_CP = 18      # army CP used at or above which Solari-stress bonus can fire for Main_Command
MAINB_CMD_STRESS_SOL = 40.0   # net Solari/day below which Main_Command gets +MAINB_CMD_STRESS_BONUS
MAINB_CMD_STRESS_BONUS = 15.0 # extra Main_Command priority when cp_used >= 18 and sol_net < 40
MAINB_RESEARCH_BONUS = 90.0   # Main_ResearchCenter priority boost while net Knowledge/day < MAINB_RESEARCH_KN_MAX (> Main_IntelAgency 85)
MAINB_RESEARCH_BASE = 30      # Main_ResearchCenter baseline boost once net Knowledge/day >= MAINB_RESEARCH_KN_MAX
MAINB_RESEARCH_KN_MAX = 20    # net Knowledge/day below which Main_ResearchCenter gets full MAINB_RESEARCH_BONUS
MAINB_RECRUIT_BONUS = 35.0    # Main_RecruitCenter priority boost under Manpower starvation (mp < 45 & (cpf >= 8 or mpn < 15))
MAINB_RECRUIT_STRUCTS = 5     # min owned structures for Main_RecruitCenter Manpower-starvation priority
MAINB_RECRUIT_MP = 45.0       # Manpower stock below which Main_RecruitCenter starvation priority can fire
MAINB_RECRUIT_CPF = 8         # free CP at/above which Main_RecruitCenter starvation priority fires
MAINB_RECRUIT_MPN = 15.0      # net Manpower/day below which Main_RecruitCenter starvation priority fires
MAINB_VATS_WAT_LO = 15        # net Water/day below which Main_RecyclingVats* gets +MAINB_VATS_BONUS
MAINB_VATS_WAT_HI = 22        # net Water/day at/above which Main_RecyclingVats* takes -MAINB_VATS_PENALTY
MAINB_VATS_BONUS = 35         # Main_RecyclingVats* boost when Water is tight (watn < 15)
MAINB_VATS_PENALTY = 25       # Main_RecyclingVats* penalty when Water is flush (watn >= 22)
MAINB_FORT_PENALTY = 30       # Main_Fortifications penalty when main base is not under own_base_siege
MAINB_GOV_EMBASSY_BONUS = 75  # Main_Embassy bonus when gov_lane == 1 & Standing < 450 (+10 Standing/council)
MAINB_GOV_LQ_BONUS = 85       # Main_LandsraadQuarters bonus when gov_lane == 1 (+200 max Influence, -50% charter cost)


def cp_need():
    """{faction kind: the Command Points its cheapest army unit upkeeps} (data `unit` costs.upkeep CommandPoint; ships, drones, harvesters
    and event / alternate rows left out): net CommandPoint below it = no recruit fits (Atreides 4, Harkonnen / Fremen / Smugglers 3)."""
    out = {}
    for r in game_rows('unit', False):
        if not r.get('faction') or any(x in str(r['id']) for x in _NOT_ARMY):
            continue
        for c in (r.get('costs') or {}).get('upkeep') or []:
            if c.get('res') == 'CommandPoint' and float(c.get('qty') or 0) > 0:
                out[r['faction']] = min(out.get(r['faction'], 1e9), float(c['qty']))
    return out


_RECRUIT_RES = ('Manpower', 'TrainingSlot')
_BANK_REFS = ('Landsraad_CharterInvestmentCost_MRatio', 'Votes_Loss_VoteRatioToTRes_Flat')


def main_use():
    """{building id: 'bank'} for the `Main_*` kinds whose benefit has a usable-now test (data `building` first state
    attributes): 'bank' = it gives Influence capacity (`TRes_Max_Flat` on Influence) or a charter-cost / vote-refund
    attribute (needs an Influence bank). `Main_RecruitCenter` and `Main_MilitaryAcademy` are never killed when CP-capped
    so military districts, training slots, and Manpower recovery keep building under CP pressure."""
    out = {}
    for r in game_rows('building', False):
        if not str(r['id']).startswith('Main_'):
            continue
        for a in ((r.get('states') or [{}])[0].get('attributes') or []):
            res = (a.get('target') or {}).get('resource')
            if a.get('ref') in _BANK_REFS or (a.get('ref') == 'TRes_Max_Flat' and res == 'Influence'):
                out.setdefault(r['id'], 'bank')
    return out


def district_count():
    """How many districts a main base has (data `structure` props.districtSlots; the fewest of the rows that list any, 1 if none)."""
    n = [len((r.get('props') or {}).get('districtSlots') or []) for r in game_rows('structure', False)]
    n = [x for x in n if x > 0]
    return min(n) if n else 1
from rules.authbuild import auth_kinds, _wait_days
from rules.uhq import _days_left


def main_kinds():
    """{building id: ((resource index, cost qty), ...)} for every `Main_*` building that costs something (including
    ECON_MAIN_KINDS such as Main_AdministrativeHall so they get the 45-day horizon and district-completion bonus when
    not already boosted by authbuild)."""
    ridx = {r['id']: i for i, r in enumerate(game_rows('resource', False))}
    auth = auth_kinds()
    out = {}
    for r in game_rows('building', False):
        if not str(r['id']).startswith('Main_'):
            continue
        if r['id'] in auth and r['id'] not in ECON_MAIN_KINDS:
            continue
        cost = tuple((ridx[c['res']], float(c.get('qty') or 0)) for c in ((r.get('states') or [{}])[0].get('cost') or [])
                     if c.get('res') in ridx and float(c.get('qty') or 0) > 0)
        if cost:
            out[r['id']] = cost
    return out


def main_domains():
    """{domain: tuple of Main_* building ids} for Economy / Military / Statecraft (from data `building`)."""
    out = {'Economy': [], 'Military': [], 'Statecraft': []}
    for r in game_rows('building', False):
        if str(r['id']).startswith('Main_') and r.get('domain') in out:
            out[r['domain']].append(r['id'])
    return {d: tuple(sorted(v)) for d, v in out.items()}


def main_faction_limits():
    """{building id: int factionLimit} for `Main_*` buildings with `props.factionLimit >= 1` in CDB."""
    out = {}
    for r in game_rows('building', False):
        if not str(r['id']).startswith('Main_'):
            continue
        fl = (r.get('props') or {}).get('factionLimit')
        if fl is not None and int(fl) >= 1:
            out[r['id']] = int(fl)
    return out


def _cp_thr(fb, b, cx, need, need_d, fac=1):
    """f64 register: the Command Points the faction's cheapest army unit upkeeps (`need`, by faction kind of register `fac`)."""
    thr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=thr, src=b.const('f64', need_d))
    tdone = _uid('mrt')
    for fk_, v_ in sorted(need.items()):
        tn = _uid('mrn')
        fb.op('JNotEq', a=b.call('String.__compare', b.cast(fb.get(fac, 'kind'), 'String'), fb.dyn(fb.string(fk_))), b=b.const('i32', 0), offset=tn)
        fb.op('Mov', dst=thr, src=b.const('f64', v_))
        fb.op('JAlways', offset=tdone)
        fb.label(tn)
    fb.label(tdone)
    return thr


def _sgb_cost():
    """((resource index, cost qty), ...) for SpacingGuildBranch from CDB."""
    ridx = {r['id']: i for i, r in enumerate(game_rows('resource', False))}
    for r in game_rows('building', False):
        if r.get('id') == 'SpacingGuildBranch':
            return tuple((ridx[c['res']], float(c.get('qty') or 0))
                         for c in ((r.get('states') or [{}])[0].get('cost') or [])
                         if c.get('res') in ridx and float(c.get('qty') or 0) > 0)
    return ()


def _emit_struct_gate(fb, b, cx, fac, min_structs, fail_lbl):
    """Jump to `fail_lbl` unless `fac` owns >= `min_structs` structures."""
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=fail_lbl)
    fb.op('JSLt', a=b.field(sts, 'length'), b=b.const('i32', min_structs), offset=fail_lbl)


def _emit_recruit_starved(fb, b, cx, fac, fail_lbl):
    """Fall through when `fac` is Manpower-starved (`structs >= 5`, `mp < 45`, and `cpf >= 8` or `mpn < 15`),
    else jump to `fail_lbl`."""
    ok = _uid('mrs')
    _emit_struct_gate(fb, b, cx, fac, MAINB_RECRUIT_STRUCTS, fail_lbl)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', fac, b.const('i32', DEN_RES_MP)),
          b=b.const('f64', MAINB_RECRUIT_MP), offset=fail_lbl)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CP_RES)),
          b=b.const('f64', MAINB_RECRUIT_CPF), offset=ok)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', DEN_RES_MP)),
          b=b.const('f64', MAINB_RECRUIT_MPN), offset=fail_lbl)
    fb.label(ok)


def reach_days(fb, b, cx, fac, ks, dst):
    """dst (f64 reg) = the days a pick's shortfall may take to pay for the reservation to hold it (`ks`: the kind, a String reg, or None
    when the caller knows it is the Command Post; `fac`: the faction): RESERVE_DAYS (20), ECON_MAIN_RESERVE_DAYS (45) for
    Solari/Intel-generating Main Base buildings (`ECON_MAIN_KINDS`), CP-capped `Main_Barracks`/`Main_MilitaryAcademy`,
    early `dfuel` `SpacingGuildBranch` / `Main_FusionPlant`, and for the Command Post of a faction at its CP cap the days left."""
    need = cp_need()
    need_d = min(need.values()) if need else 3.0
    done = _uid('mrh')
    fb.op('Mov', dst=dst, src=b.const('f64', RESERVE_DAYS))
    if ks is not None:
        for ek_ in ECON_MAIN_KINDS:
            nx = _uid('mre')
            fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(ek_))), b=b.const('i32', 0), offset=nx)
            fb.op('Mov', dst=dst, src=b.const('f64', ECON_MAIN_RESERVE_DAYS))
            fb.op('JAlways', offset=done)
            fb.label(nx)
        for mk_ in MIL_CP_KINDS:
            nm = _uid('mrm')
            fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(mk_))), b=b.const('i32', 0), offset=nm)
            fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CP_RES)),
                  b=b.const('f64', MAINB_MIL_CP_FREE), offset=done)
            _emit_struct_gate(fb, b, cx, fac, MAINB_MIL_MIN_STRUCTS, done)
            fb.op('Mov', dst=dst, src=b.const('f64', ECON_MAIN_RESERVE_DAYS))
            fb.op('JAlways', offset=done)
            fb.label(nm)
        nsg = _uid('mrs')
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('SpacingGuildBranch'))), b=b.const('i32', 0), offset=nsg)
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(fac)), offset=done)
        _emit_struct_gate(fb, b, cx, fac, MAINB_SGB_MIN_STRUCTS, done)
        fb.op('Mov', dst=dst, src=b.const('f64', ECON_MAIN_RESERVE_DAYS))
        fb.op('JAlways', offset=done)
        fb.label(nsg)
        nfp = _uid('mrf')
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_FusionPlant'))), b=b.const('i32', 0), offset=nfp)
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(fac)), offset=done)
        fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_FUEL)),
              b=b.const('f64', MAINB_FUSION_FC), offset=done)
        fb.op('Mov', dst=dst, src=b.const('f64', ECON_MAIN_RESERVE_DAYS))
        fb.op('JAlways', offset=done)
        fb.label(nfp)
        nrc = _uid('mrc')
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_RecruitCenter'))), b=b.const('i32', 0), offset=nrc)
        _emit_recruit_starved(fb, b, cx, fac, done)
        fb.op('Mov', dst=dst, src=b.const('f64', ECON_MAIN_RESERVE_DAYS))
        fb.op('JAlways', offset=done)
        fb.label(nrc)
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_Command'))), b=b.const('i32', 0), offset=done)
    thr = _cp_thr(fb, b, cx, need, need_d, fac)
    cp_free = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CP_RES))
    fb.op('JSLt', a=cp_free, b=thr, offset=done + 'c')
    fb.op('JSGte', a=cp_free, b=b.const('f64', MAINB_MIL_CP_FREE), offset=done + 'u')
    fb.label(done + 'c')
    _days_left(fb, b, cx, dst)
    fb.op('JAlways', offset=done)
    fb.label(done + 'u')
    cp_used = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=cp_used, a=b.call('ent.Faction.getCachedResProd', fac, b.const('i32', CP_RES)), b=cp_free)
    fb.op('JSGte', a=cp_used, b=b.const('f64', MAINB_CMD_CP_USED), offset=done + 'e')
    fb.op('JSLt', a=cp_used, b=b.const('f64', MAINB_CMD_STRESS_CP), offset=done)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', MAINB_CMD_STRESS_SOL), offset=done)
    fb.label(done + 'e')
    fb.op('Mov', dst=dst, src=b.const('f64', ECON_MAIN_RESERVE_DAYS))
    fb.label(done)


def emit_record_mdom(fb, b, cx, st, k_reg, d_reg, domains):
    """Record a Main_* building's domain bit (`1=Econ, 2=Mil, 4=State` at shift `3*d`) into ObjectMap `mdom[st]`.
    Called from `econ.build_build_start` right after `Upgrades.doAddUpgrade` succeeds; skips `Main_Bazaar`
    (`AllDistricts_Eligible`), non-main-base structures, and out-of-range district indices."""
    u = _uid('mdm')
    done, found, noc = u + 'd', u + 'f', u + 'n'
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    fb.op('JNull', reg=st, offset=done)
    fb.op('JNull', reg=k_reg, offset=done)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', st), offset=done)
    fb.op('JSLt', a=d_reg, b=zi, offset=done)
    fb.op('JSGte', a=d_reg, b=b.const('i32', 10), offset=done)
    dom_bit = fb.reg(i32)
    fb.op('Mov', dst=dom_bit, src=zi)
    for dname, dbit in _DOM_BITS:
        for bid in domains[dname]:
            if bid == 'Main_Bazaar':
                continue
            nx = _uid('mdr')
            fb.op('JNotEq', a=b.call('String.__compare', k_reg, fb.dyn(fb.string(bid))), b=zi, offset=nx)
            fb.op('Mov', dst=dom_bit, src=b.const('i32', dbit))
            fb.op('JAlways', offset=found)
            fb.label(nx)
    fb.op('JAlways', offset=done)
    fb.label(found)
    sh, bit, cur = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    fb.op('Mul', dst=sh, a=d_reg, b=b.const('i32', 3))
    fb.op('Shl', dst=bit, a=dom_bit, b=sh)
    mm = _global_map(fb, b, cx, MDOM_MAP)
    fb.op('Mov', dst=cur, src=zi)
    mv = b.call('haxe.ds.ObjectMap.get', mm, fb.dyn(st))
    fb.op('JNull', reg=mv, offset=noc)
    fb.op('SafeCast', dst=cur, src=mv)
    fb.label(noc)
    fb.op('Or', dst=cur, a=cur, b=bit)
    b.call('haxe.ds.ObjectMap.set', mm, fb.dyn(st), fb.dyn(cur))
    fb.label(done)


def _count_base_domains(fb, b, cx, st, domains, n_ec, n_mi, n_st, tot):
    """Count Economy / Military / Statecraft buildings and total on main base `st` into `n_ec, n_mi, n_st, tot`."""
    u = _uid('mcd')
    done, lp, ldone = u + 'd', u + 'l', u + 'e'
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    for r_ in (n_ec, n_mi, n_st, tot):
        fb.op('Mov', dst=r_, src=zi)
    fb.op('JNull', reg=st, offset=done)
    bp = b.field(st, 'buildings')
    fb.op('JNull', reg=bp, offset=done)
    arr = b.cast(b.field(bp, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=done)
    bi = fb.reg(i32)
    fb.op('Mov', dst=bi, src=zi)
    blen = b.field(arr, 'length')
    b.loop_head(lp)
    fb.op('JSGte', a=bi, b=blen, offset=ldone)
    bd = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, bi), 'ent.BaseBuilding')
    fb.op('Incr', dst=bi)
    fb.op('JNull', reg=bd, offset=lp)
    bk = b.field(bd, 'kind')
    fb.op('JNull', reg=bk, offset=lp)
    for dname, dreg in (('Economy', n_ec), ('Military', n_mi), ('Statecraft', n_st)):
        for bid in domains[dname]:
            nx = _uid('mck')
            fb.op('JNotEq', a=b.call('String.__compare', bk, fb.dyn(fb.string(bid))), b=zi, offset=nx)
            fb.op('Incr', dst=dreg)
            fb.op('JAlways', offset=lp)
            fb.label(nx)
    fb.op('JAlways', offset=lp)
    fb.label(ldone)
    fb.op('Add', dst=tot, a=n_ec, b=n_mi)
    fb.op('Add', dst=tot, a=tot, b=n_st)
    fb.label(done)


def _emit_district_bonus(fb, b, cx, s, up, ks, dom_reg, d_reg, n_ec, n_mi, n_st, tot, res, domains):
    """Universal pure-district progression/completion (+25 partial / +35 final slot of L2 or L3) across ALL
    factions' main bases, plus Corrino Main_Monument synergy (+95 when n_ec >= 2 or n_mi >= 2; -40 when s has
    0 L2/L3 districts while another active ImpBase has one) and Corrino Base #2 Military seeding (+35 to
    Main_Barracks / Main_MilitaryAcademy when s != mb0, tot == 0, and Base #1 has n_ec >= 3)."""
    u = _uid('mdb')
    done = u + 'd'
    i32 = cx.t('i32')
    zi, i1, i2, i3 = (b.const('i32', v) for v in (0, 1, 2, 3))

    # 1. Corrino Main_Monument placement synergy
    nmon, mon_hi2, mon_st, mon_lo, mon_wrong = u + 'm', u + 'e', u + 's', u + 'o', u + 'w'
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_Monument'))), b=zi, offset=nmon)
    fb.op('JSGte', a=n_ec, b=i2, offset=mon_hi2)
    fb.op('JSGte', a=n_mi, b=i2, offset=mon_hi2)
    fb.op('JSGte', a=n_st, b=i2, offset=mon_st)
    # s has 0 L2/L3 districts: penalize (-40) if another active ImpBase already has an L2/L3 district
    mbs = b.field(1, 'mainBases')
    mon_chk_lo = u + 'c'
    fb.op('JNull', reg=mbs, offset=mon_chk_lo)
    omi = fb.reg(i32)
    o_ec, o_mi, o_st, o_tot = (fb.reg(i32) for _ in range(4))
    fb.op('Mov', dst=omi, src=zi)
    olp = u + 'ol'
    b.loop_head(olp)
    fb.op('JSGte', a=omi, b=b.field(mbs, 'length'), offset=mon_chk_lo)
    oms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, omi), 'ent.Structure')
    fb.op('Incr', dst=omi)
    fb.op('JNull', reg=oms, offset=olp)
    fb.op('JEq', a=oms, b=s, offset=olp)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', oms), offset=olp)
    omk = b.field(oms, 'kind')
    fb.op('JNull', reg=omk, offset=olp)
    fb.op('JNotEq', a=b.call('String.__compare', omk, fb.dyn(fb.string('ImpBase'))), b=zi, offset=olp)
    _count_base_domains(fb, b, cx, oms, domains, o_ec, o_mi, o_st, o_tot)
    fb.op('JSGte', a=o_ec, b=i2, offset=mon_wrong)
    fb.op('JSGte', a=o_mi, b=i2, offset=mon_wrong)
    fb.op('JSGte', a=o_st, b=i2, offset=mon_wrong)
    fb.op('JAlways', offset=olp)
    fb.label(mon_chk_lo)
    fb.op('JSGte', a=tot, b=i1, offset=mon_lo)
    fb.op('JAlways', offset=done)
    fb.label(mon_hi2)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_MONUMENT_EC_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(mon_st)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_MONUMENT_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(mon_lo)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_DIST_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(mon_wrong)
    fb.op('Sub', dst=res, a=res, b=b.const('f64', MAINB_MONUMENT_WRONG_BASE))
    fb.op('JAlways', offset=done)
    fb.label(nmon)

    # 2. Corrino Base #2 (s != mb0, tot == 0) Military seeding into 3-slot d0 when Base #1 has n_ec >= 3
    nb2, b2_hit = u + 'b', u + 'h'
    sk = b.field(s, 'kind')
    fb.op('JNull', reg=sk, offset=nb2)
    fb.op('JNotEq', a=b.call('String.__compare', sk, fb.dyn(fb.string('ImpBase'))), b=zi, offset=nb2)
    fb.op('JNotEq', a=tot, b=zi, offset=nb2)
    for mk_ in MIL_CP_KINDS:
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(mk_))), b=zi, offset=b2_hit)
    fb.op('JAlways', offset=nb2)
    fb.label(b2_hit)
    mb0 = b.call('ent.Faction.get_mainBase', 1)
    fb.op('JNull', reg=mb0, offset=nb2)
    fb.op('JEq', a=s, b=mb0, offset=nb2)
    b0p = b.field(mb0, 'buildings')
    fb.op('JNull', reg=b0p, offset=nb2)
    b0a = b.cast(b.field(b0p, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=b0a, offset=nb2)
    b0i, b0_ec = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=b0i, src=zi)
    fb.op('Mov', dst=b0_ec, src=zi)
    b0lp, b0ok = u + 'bl', u + 'bo'
    b0len = b.field(b0a, 'length')
    b.loop_head(b0lp)
    fb.op('JSGte', a=b0i, b=b0len, offset=nb2)
    b0d = b.cast(b.call('hl.types.ArrayObj.getDyn', b0a, b0i), 'ent.BaseBuilding')
    fb.op('Incr', dst=b0i)
    fb.op('JNull', reg=b0d, offset=b0lp)
    b0k = b.field(b0d, 'kind')
    fb.op('JNull', reg=b0k, offset=b0lp)
    for ebid in domains['Economy']:
        nx = _uid('mbe')
        fb.op('JNotEq', a=b.call('String.__compare', b0k, fb.dyn(fb.string(ebid))), b=zi, offset=nx)
        fb.op('Incr', dst=b0_ec)
        fb.op('JSGte', a=b0_ec, b=i3, offset=b0ok)
        fb.op('JAlways', offset=b0lp)
        fb.label(nx)
    fb.op('JAlways', offset=b0lp)
    fb.label(b0ok)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_CORR_B2_MIL_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(nb2)

    # 3. Universal pure-district progression (+25) and L2/L3 completion (+35) for ALL factions' main bases
    fb.op('JSLt', a=d_reg, b=zi, offset=done)
    slots = b.call('logic.Upgrades.getAllDistrictSlotTypes', up)
    fb.op('JNull', reg=slots, offset=done)
    fb.op('JSGte', a=d_reg, b=b.field(slots, 'length'), offset=done)
    d_cap = fb.reg(i32)
    fb.op('SafeCast', dst=d_cap, src=b.call('hl.types.ArrayBytes_Int.getDyn', slots, d_reg))
    fb.op('JSLt', a=d_cap, b=i2, offset=done)
    # Require pure district (guards Vernius mixed districts while letting Main_Bazaar / clean saves pass)
    pur_d = u + 'pd'
    fb.op('JEq', a=dom_reg, b=zi, offset=pur_d)
    fb.op('JSGte', a=d_reg, b=b.const('i32', 10), offset=pur_d)
    mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, MDOM_MAP), fb.dyn(s))
    fb.op('JNull', reg=mv, offset=pur_d)
    mask, sh, d_mask = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    fb.op('SafeCast', dst=mask, src=mv)
    fb.op('Mul', dst=sh, a=d_reg, b=i3)
    fb.op('UShr', dst=d_mask, a=mask, b=sh)
    fb.op('And', dst=d_mask, a=d_mask, b=b.const('i32', 7))
    fb.op('JEq', a=d_mask, b=zi, offset=pur_d)
    fb.op('JNotEq', a=d_mask, b=dom_reg, offset=done)
    fb.label(pur_d)
    acu = cx.fn('logic.Upgrades.allContainedUpgrades')
    dref = fb.reg(cx.code.types[acu.type.value].definition.args[1].value)
    fb.op('Ref', dst=dref, src=d_reg)
    arr_d = fb.reg(cx.code.types[acu.type.value].definition.ret.value)
    fb.op('Call2', dst=arr_d, fun=acu.findex.value, arg0=up, arg1=dref)
    fb.op('JNull', reg=arr_d, offset=done)
    in_d = b.field(arr_d, 'length')
    fb.op('JSLt', a=in_d, b=i1, offset=done)
    nxt_d = fb.reg(i32)
    fb.op('Add', dst=nxt_d, a=in_d, b=i1)
    fin_l, bol_l = _uid('mdbf'), _uid('mdbb')
    fb.op('JSGte', a=nxt_d, b=d_cap, offset=fin_l)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_DIST_BONUS))
    fb.op('JAlways', offset=bol_l)
    fb.label(fin_l)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_DIST_FINISH_BONUS))
    fb.label(bol_l)
    emit_bolig_district_bonus(fb, b, cx, 1, nxt_d, d_cap, res)
    fb.label(done)


def _emit_intel_agency_bonus(fb, b, cx, s, ks, res):
    """Add +MAINB_INTEL_BONUS to Main_IntelAgency when net Intel/day < MAINB_INTEL_MIN and either `s` is a 2nd+
    main base or core Economy (Main_AdministrativeHall / Main_RecyclingVats*) and Main_Command are up."""
    done, add_b, chk_mb, lp, ldone = (_uid('mi' + c) for c in ('d', 'a', 'c', 'l', 'e'))
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_IntelAgency'))), b=b.const('i32', 0), offset=done)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_INTEL)),
          b=b.const('f64', MAINB_INTEL_MIN), offset=done)
    mb0 = b.call('ent.Faction.get_mainBase', 1)
    fb.op('JNull', reg=mb0, offset=chk_mb)
    fb.op('JNotEq', a=s, b=mb0, offset=add_b)  # Base #2+: elevate Main_IntelAgency immediately
    fb.label(chk_mb)
    mbs = b.field(1, 'mainBases')
    fb.op('JNull', reg=mbs, offset=done)
    gkc = cx.fn('logic.Upgrades.getKindCount')
    nref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=nref)
    has_ec, has_cm = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=has_ec, value=False)
    fb.op('Bool', dst=has_cm, value=False)
    mi, cnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    zi = b.const('i32', 0)
    fb.op('Mov', dst=mi, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=mi, b=b.field(mbs, 'length'), offset=ldone)
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, mi), 'ent.Structure')
    fb.op('Incr', dst=mi)
    fb.op('JNull', reg=ms, offset=lp)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms), offset=lp)
    mup = b.field(ms, 'upgrades')
    fb.op('JNull', reg=mup, offset=lp)
    ncm = _uid('mic')
    fb.op('Call3', dst=cnt, fun=gkc.findex.value, arg0=mup, arg1=fb.string('Main_Command'), arg2=nref)
    fb.op('JSLte', a=cnt, b=zi, offset=ncm)
    fb.op('Bool', dst=has_cm, value=True)
    fb.label(ncm)
    for ek in ('Main_AdministrativeHall', 'Main_RecyclingVats', 'Main_RecyclingVats_Fremen'):
        nek = _uid('mie')
        fb.op('Call3', dst=cnt, fun=gkc.findex.value, arg0=mup, arg1=fb.string(ek), arg2=nref)
        fb.op('JSLte', a=cnt, b=zi, offset=nek)
        fb.op('Bool', dst=has_ec, value=True)
        fb.label(nek)
    fb.op('JAlways', offset=lp)
    fb.label(ldone)
    fb.op('JFalse', cond=has_ec, offset=done)
    fb.op('JFalse', cond=has_cm, offset=done)
    fb.label(add_b)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_INTEL_BONUS))
    fb.label(done)


def _emit_gov_buildings_bonus(fb, b, cx, ks, gov_on, res):
    """When `gov_on != 0`, boost `Main_Embassy` (while Standing < 450) and `Main_LandsraadQuarters`."""
    u = _uid('mgov')
    done, chk_lq = u + 'd', u + 'l'
    zi = b.const('i32', 0)
    fb.op('JEq', a=gov_on, b=zi, offset=done)
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_Embassy'))), b=zi, offset=chk_lq)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', 1, b.const('i32', CN_RES_STANDING)),
          b=b.const('f64', 450), offset=done)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_GOV_EMBASSY_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(chk_lq)
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_LandsraadQuarters'))), b=zi, offset=done)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_GOV_LQ_BONUS))
    fb.label(done)


def _emit_harvester_works_bonus(fb, b, cx, ks, n_ec, res):
    """Add +MAINB_HARV_BONUS (+35, or +50 if n_ec >= 2 on `s`) to Main_HarvesterWorks once gross Spice/day
    >= MAINB_HARV_SPP (25) or >= MAINB_HARV_REFS (1) owned Spice Refinery stands (45d horizon via ECON_MAIN_KINDS)."""
    done, qual, hi, lp = (_uid('mhw' + c) for c in ('d', 'q', 'h', 'l'))
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_HarvesterWorks'))), b=b.const('i32', 0), offset=done)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResProd', 1, b.const('i32', RES_SPICE)),
          b=b.const('f64', MAINB_HARV_SPP), offset=qual)
    vs = b.call('ent.Faction.getVillages', 1)
    fb.op('JNull', reg=vs, offset=done)
    gkc = cx.fn('logic.Upgrades.getKindCount')
    nref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=nref)
    zi, i, refs, cnt = b.const('i32', 0), fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=refs, src=zi)
    vlen = b.field(vs, 'length')
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=vlen, offset=done)
    v = b.cast(b.call('hl.types.ArrayObj.getDyn', vs, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=v, offset=lp)
    vup = b.field(v, 'upgrades')
    fb.op('JNull', reg=vup, offset=lp)
    fb.op('Call3', dst=cnt, fun=gkc.findex.value, arg0=vup, arg1=fb.string('Refinery'), arg2=nref)
    fb.op('Add', dst=refs, a=refs, b=cnt)
    fb.op('JSGte', a=refs, b=b.const('i32', MAINB_HARV_REFS), offset=qual)
    fb.op('JAlways', offset=lp)
    fb.label(qual)
    fb.op('JSGte', a=n_ec, b=b.const('i32', 2), offset=hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_HARV_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_HARV_EC_BONUS))
    fb.label(done)


def _emit_recycling_vats_gate(fb, b, cx, ks, res):
    """Gate Main_RecyclingVats / Main_RecyclingVats_Fremen by net Water/day: +35 when watn < 15,
    -25 penalty when watn >= 22 so Econ multipliers take priority when Water is flush."""
    u = _uid('mrv')
    done, hit, chk_hi = u + 'd', u + 'h', u + 'c'
    zi = b.const('i32', 0)
    for vk_ in ('Main_RecyclingVats', 'Main_RecyclingVats_Fremen'):
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(vk_))), b=zi, offset=hit)
    fb.op('JAlways', offset=done)
    fb.label(hit)
    watn = b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_WATER))
    fb.op('JSGte', a=watn, b=b.const('f64', MAINB_VATS_WAT_LO), offset=chk_hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_VATS_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(chk_hi)
    fb.op('JSLt', a=watn, b=b.const('f64', MAINB_VATS_WAT_HI), offset=done)
    fb.op('Sub', dst=res, a=res, b=b.const('f64', MAINB_VATS_PENALTY))
    fb.label(done)


def _emit_fortifications_gate(fb, b, cx, ks, res):
    """Penalize Main_Fortifications (-30) when main base is not under own_base_siege."""
    done = _uid('mft')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_Fortifications'))), b=b.const('i32', 0), offset=done)
    bks.own_base_siege(fb, b, cx, 1, done)
    fb.op('Sub', dst=res, a=res, b=b.const('f64', MAINB_FORT_PENALTY))
    fb.label(done)


def _emit_choam_branch_bonus(fb, b, cx, ks, res):
    """Add +MAINB_CHOAM_BONUS to Main_ChoamBranch once gross Spice/day >= MAINB_CHOAM_SPP or >= MAINB_CHOAM_REFS
    owned Spice Refineries stand (resilient to worm recall and covers Fremen/Vernius via Spice prod)."""
    done, add_b, lp = (_uid('mcb' + c) for c in ('d', 'a', 'l'))
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_ChoamBranch'))), b=b.const('i32', 0), offset=done)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResProd', 1, b.const('i32', RES_SPICE)),
          b=b.const('f64', MAINB_CHOAM_SPP), offset=add_b)
    vs = b.call('ent.Faction.getVillages', 1)
    fb.op('JNull', reg=vs, offset=done)
    gkc = cx.fn('logic.Upgrades.getKindCount')
    nref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=nref)
    zi, i, refs, cnt = b.const('i32', 0), fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=refs, src=zi)
    vlen = b.field(vs, 'length')
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=vlen, offset=done)
    v = b.cast(b.call('hl.types.ArrayObj.getDyn', vs, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=v, offset=lp)
    vup = b.field(v, 'upgrades')
    fb.op('JNull', reg=vup, offset=lp)
    fb.op('Call3', dst=cnt, fun=gkc.findex.value, arg0=vup, arg1=fb.string('Refinery'), arg2=nref)
    fb.op('Add', dst=refs, a=refs, b=cnt)
    fb.op('JSGte', a=refs, b=b.const('i32', MAINB_CHOAM_REFS), offset=add_b)
    fb.op('JAlways', offset=lp)
    fb.label(add_b)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_CHOAM_BONUS))
    fb.label(done)


def _emit_mason_guild_bonus(fb, b, cx, ks, res):
    """Add +MAINB_MASON_BONUS to Main_MasonGuild once >= MAINB_MASON_FULL owned villages have 0 empty slots."""
    done, add_b, lp = (_uid('mmg' + c) for c in ('d', 'a', 'l'))
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_MasonGuild'))), b=b.const('i32', 0), offset=done)
    vs = b.call('ent.Faction.getVillages', 1)
    fb.op('JNull', reg=vs, offset=done)
    zi, i, full = b.const('i32', 0), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=full, src=zi)
    vlen = b.field(vs, 'length')
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=vlen, offset=done)
    v = b.cast(b.call('hl.types.ArrayObj.getDyn', vs, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=v, offset=lp)
    fb.op('JNotEq', a=b.call('ent.Structure.getEmptyOutpostSlots', v), b=zi, offset=lp)
    fb.op('Incr', dst=full)
    fb.op('JSGte', a=full, b=b.const('i32', MAINB_MASON_FULL), offset=add_b)
    fb.op('JAlways', offset=lp)
    fb.label(add_b)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_MASON_BONUS))
    fb.label(done)


def _emit_research_center_bonus(fb, b, cx, ks, res):
    """Add +MAINB_RESEARCH_BONUS (when net Knowledge/day < MAINB_RESEARCH_KN_MAX) or +MAINB_RESEARCH_BASE to
    Main_ResearchCenter (+20% Knowledge & research Hegemony; outranks Main_IntelAgency while kn < 20)."""
    done, base_b = _uid('mrcd'), _uid('mrcb')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_ResearchCenter'))), b=b.const('i32', 0), offset=done)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_KNOWLEDGE)),
          b=b.const('f64', MAINB_RESEARCH_KN_MAX), offset=base_b)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RESEARCH_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(base_b)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RESEARCH_BASE))
    fb.label(done)


def _emit_recruit_center_bonus(fb, b, cx, ks, res):
    """Add +MAINB_RECRUIT_BONUS (+35) to Main_RecruitCenter when Manpower-starved
    (`structs >= 5`, `mp < 45`, and `cpf >= 8` or `mpn < 15`)."""
    done = _uid('mrcr')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_RecruitCenter'))), b=b.const('i32', 0), offset=done)
    _emit_recruit_starved(fb, b, cx, 1, done)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RECRUIT_BONUS))
    fb.label(done)


def _emit_mil_cp_bonus(fb, b, cx, ks, res):
    """Add +MAINB_MIL_CP_BONUS to `Main_Barracks` and `Main_MilitaryAcademy` when CP-capped (`cp_free < 5`)
    and `structs >= 6`, so military main-base infrastructure builds alongside `Main_Command`."""
    u = _uid('mmcp')
    done, hit = u + 'd', u + 'h'
    for mk_ in MIL_CP_KINDS:
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(mk_))), b=b.const('i32', 0), offset=hit)
    fb.op('JAlways', offset=done)
    fb.label(hit)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', CP_RES)),
          b=b.const('f64', MAINB_MIL_CP_FREE), offset=done)
    _emit_struct_gate(fb, b, cx, 1, MAINB_MIL_MIN_STRUCTS, done)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_MIL_CP_BONUS))
    fb.label(done)


def _emit_can_district(fb, b, cx, s, up, ks, dom_reg, d_out, ok_lbl, space_lbl, mix_lbl, end_lbl, gov_on=None):
    """Verify `ks` has a valid open pure district on active main base `s` using vanilla's `findBestDistrict(s, ks)`,
    a district-purity guard against `mdom[s]` (skipped ONLY for Vernius `District_Auto_Split`, `Main_Bazaar`
    `AllDistricts_Eligible`, and `gov_lane` `Main_Embassy` while Standing < 450), and a single
    `checkAddUpgrade(up, ks, &d)` call. Stores `d_reg` into `d_out`."""
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', s), offset=end_lbl)
    d_reg = b.call('logic.ai.$BuildingManager.findBestDistrict', s, ks)
    fb.op('Mov', dst=d_out, src=d_reg)
    fb.op('JSLt', a=d_reg, b=b.const('i32', 0), offset=space_lbl)
    # District Purity Guard: reject (`NaN`, `mdead why=mix`) when d_reg already holds another domain
    pu = _uid('mpur')
    pur_ok = pu + 'o'
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    fb.op('JEq', a=dom_reg, b=zi, offset=pur_ok)
    fb.op('JSGte', a=d_reg, b=b.const('i32', 10), offset=pur_ok)
    if gov_on is not None:
        gl_sk = pu + 'gl'
        fb.op('JEq', a=gov_on, b=zi, offset=gl_sk)
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_Embassy'))), b=zi, offset=gl_sk)
        fb.op('JSLt', a=b.call('ent.Faction.getResource', 1, b.const('i32', CN_RES_STANDING)),
              b=b.const('f64', 450), offset=pur_ok)
        fb.label(gl_sk)
    fk = fb.get(1, 'kind')
    fb.op('JNull', reg=fk, offset=pu + 'nv')
    fb.op('JEq', a=b.call('String.__compare', b.cast(fk, 'String'), fb.dyn(fb.string('Vernius'))), b=zi, offset=pur_ok)
    fb.label(pu + 'nv')
    mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, MDOM_MAP), fb.dyn(s))
    fb.op('JNull', reg=mv, offset=pur_ok)
    mask, sh, d_mask, hit = (fb.reg(i32) for _ in range(4))
    fb.op('SafeCast', dst=mask, src=mv)
    fb.op('Mul', dst=sh, a=d_reg, b=b.const('i32', 3))
    fb.op('UShr', dst=d_mask, a=mask, b=sh)
    fb.op('And', dst=d_mask, a=d_mask, b=b.const('i32', 7))
    fb.op('JEq', a=d_mask, b=zi, offset=pur_ok)
    fb.op('And', dst=hit, a=d_mask, b=dom_reg)
    fb.op('JEq', a=hit, b=zi, offset=mix_lbl)
    fb.label(pur_ok)
    ca = cx.fn('logic.Upgrades.checkAddUpgrade')
    cat = [a.value for a in cx.code.types[ca.type.value].definition.args]
    cret = cx.code.types[ca.type.value].definition.ret.value
    rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[cret].definition.constructs]
    dref = fb.reg(cat[2])
    fb.op('Ref', dst=dref, src=d_reg)
    cnul = []
    for t_ in cat[3:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        cnul.append(r_)
    rr = fb.reg(cret)
    fb.op('CallN', dst=rr, fun=ca.findex.value, args=[up, ks, dref] + cnul)
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=rr)
    for tn in _AF_READY:
        fb.op('JEq', a=ri, b=b.const('i32', rnames.index(tn)), offset=ok_lbl)
    fb.op('JEq', a=ri, b=b.const('i32', rnames.index('NotEnoughSpace')), offset=space_lbl)
    fb.op('JAlways', offset=end_lbl)


def _emit_sgb_rank(fb, b, cx, helpers, so, ks, k, v0, res, now, rids, sgb_cost, not_sgb_lbl, end_lbl):
    """Rank and reserve `SpacingGuildBranch` for `dfuel` factions (`structs >= 6`, safe near-base village,
    `soln >= 25`, `watn >= 6`, `fcc >= 10` or `fcn >= 10`, no time cliff). On a full safe near-base village
    (`VillageUpgradesLimitReached`), saves resources via `put_cost` while short and demolishes 1 low-value
    filler (`Marketplace` / `MonitoringStation` / `ResearchHub`) once affordable (`sgdem`, held via `sgres_s`)."""
    u = _uid('msgb')
    zi = b.const('i32', 0)
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('SpacingGuildBranch'))), b=zi, offset=not_sgb_lbl)
    if not sgb_cost:
        fb.op('JAlways', offset=end_lbl)
        return
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(1)), offset=end_lbl)
    s = b.cast(so, 'ent.Structure')
    fb.op('JNull', reg=s, offset=end_lbl)
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset=end_lbl)
    z = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=z, offset=end_lbl)
    fb.op('JNotEq', a=b.field(z, 'owner'), b=1, offset=end_lbl)
    fb.op('JSGt', a=_base_dist(fb, b, s, 1), b=b.const('f64', WONDER_BASE_R), offset=end_lbl)
    up = b.field(s, 'upgrades')
    fb.op('JNull', reg=up, offset=end_lbl)
    _emit_struct_gate(fb, b, cx, 1, MAINB_SGB_MIN_STRUCTS, end_lbl)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_SOLARI)),
          b=b.const('f64', MAINB_SGB_SOL_NET), offset=end_lbl)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_WATER)),
          b=b.const('f64', MAINB_SGB_WAT_NET), offset=end_lbl)
    c_fc = b.const('i32', RES_FUEL)
    fcc = b.call('ent.Faction.getCachedResProd', 1, c_fc)
    fcn = b.call('ent.Faction.getCachedResNetProd', 1, c_fc)
    fb.op('JSGte', a=fcc, b=b.const('f64', MAINB_SGB_FC_MIN), offset=u + 'fc')
    fb.op('JSLt', a=fcn, b=b.const('f64', MAINB_SGB_FC_FREE), offset=end_lbl)
    fb.label(u + 'fc')
    ca = cx.fn('logic.Upgrades.checkAddUpgrade')
    cat = [a.value for a in cx.code.types[ca.type.value].definition.args]
    cret = cx.code.types[ca.type.value].definition.ret.value
    rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[cret].definition.constructs]
    dref = fb.reg(cat[2])
    fb.op('Ref', dst=dref, src=zi)
    cnul = []
    for t_ in cat[3:]:
        cn_r = fb.reg(t_)
        fb.op('Null', dst=cn_r)
        cnul.append(cn_r)
    rr = fb.reg(cret)
    fb.op('CallN', dst=rr, fun=ca.findex.value, args=[up, ks, dref] + cnul)
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=rr)
    for tn in _AF_READY:
        fb.op('JEq', a=ri, b=b.const('i32', rnames.index(tn)), offset=u + 'can')
    fb.op('JNotEq', a=ri, b=b.const('i32', rnames.index('VillageUpgradesLimitReached')), offset=end_lbl)
    # Full safe near-base village: cannot build this pass (return NaN to prevent bstall r=157); reserve or demolish 1 filler
    fb.op('Mov', dst=res, src=_nan_f(fb, b, cx))
    w_full = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=w_full, src=b.const('f64', 0))
    _wait_days(fb, b, cx, 1, sgb_cost, w_full, end_lbl)
    fb.op('JSGt', a=w_full, b=b.const('f64', ECON_MAIN_RESERVE_DAYS), offset=end_lbl)
    gk = cx.fn('logic.Upgrades.getKind')
    gkn = [fb.reg(t_) for t_ in [a.value for a in cx.code.types[gk.type.value].definition.args][2:]]
    for gk_r in gkn:
        fb.op('Null', dst=gk_r)
    ku = fb.reg(cx.code.types[gk.type.value].definition.ret.value)
    fb.op('Null', dst=ku)
    k_dem = fb.reg(cx.t('String'))
    fb.op('Mov', dst=k_dem, src=fb.string(''))
    for fkind in SGB_DEMOLISH + SGB_DEMOLISH_LAST:
        fnx = _uid('sgf')
        fks = fb.string(fkind)
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[up, fks] + gkn)
        fb.op('JNull', reg=ku, offset=fnx)
        fb.op('Mov', dst=k_dem, src=fks)
        fb.op('JAlways', offset=u + 'hasf')
        fb.label(fnx)
    fb.op('JAlways', offset=end_lbl)
    fb.label(u + 'hasf')
    # Check affordability: if short, reserve via put_cost without boosting `res`; once affordable, demolish 1 filler
    for ri_, qty_ in sgb_cost:
        fb.op('JSLt', a=b.call('ent.Faction.getResource', 1, b.const('i32', ri_)),
              b=b.const('f64', qty_), offset=u + 'rsvf')
    ctl = b.field(1, 'aiController')
    fb.op('JNull', reg=ctl, offset=end_lbl)
    gc = cx.fn('logic.Upgrades.getCost')
    gcn = [fb.reg(t_) for t_ in [a.value for a in cx.code.types[gc.type.value].definition.args][2:]]
    for gc_r in gcn:
        fb.op('Null', dst=gc_r)
    cost = fb.reg(cx.code.types[gc.type.value].definition.ret.value)
    fb.op('CallN', dst=cost, fun=gc.findex.value, args=[up, ks] + gcn)
    fb.op('JNull', reg=cost, offset=end_lbl)
    miss = b.call('logic.ai.AIController.getMissingResources', ctl, cost, fb.dyn(zi))
    fb.op('JNull', reg=miss, offset=u + 'aff')
    fb.op('JSGt', a=b.field(miss, 'length'), b=zi, offset=u + 'rsvf')
    fb.label(u + 'aff')
    bks.own_base_siege(fb, b, cx, 1, end_lbl)
    # Never demolish a filler on a front village that outer wonder-steer would veto (>= TURRET_EXPOSED at-war neighbors)
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset=u + 'nbd')
    ne, nbi = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ne, src=zi)
    fb.op('Mov', dst=nbi, src=zi)
    st_w = _state(fb, b, cx)
    b.loop_head(u + 'nb')
    fb.op('JSGte', a=nbi, b=b.field(nb, 'length'), offset=u + 'nbd')
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', nb, nbi), 'ent.Zone')
    fb.op('Incr', dst=nbi)
    fb.op('JNull', reg=nz, offset=u + 'nb')
    no_ = b.field(nz, 'owner')
    fb.op('JNull', reg=no_, offset=u + 'nb')
    fb.op('JEq', a=no_, b=1, offset=u + 'nb')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st_w, 1, no_), offset=u + 'nb')
    fb.op('Incr', dst=ne)
    fb.op('JSGte', a=ne, b=b.const('i32', TURRET_EXPOSED + 1), offset=end_lbl)
    fb.op('JAlways', offset=u + 'nb')
    fb.label(u + 'nbd')
    sgres_f = _global_map(fb, b, cx, 'sgres_f')
    sgfv = b.call('haxe.ds.ObjectMap.get', sgres_f, fb.dyn(1))
    fb.op('JNull', reg=sgfv, offset=u + 'dmok')
    sgfq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sgfq, src=sgfv)
    fb.op('Sub', dst=sgfq, a=now, b=sgfq)
    fb.op('JSLte', a=sgfq, b=b.const('f64', TRES_T), offset=end_lbl)
    fb.label(u + 'dmok')
    rm = cx.fn('logic.Upgrades.removeUpgrade')
    rmt = [a.value for a in cx.code.types[rm.type.value].definition.args]
    rmret = cx.code.types[rm.type.value].definition.ret.value
    rmnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[rmret].definition.constructs]
    inst = fb.reg(rmt[2])
    fb.op('Null', dst=inst)
    uid = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=uid, src=fb.get(ku, 'uid'))
    rr2, ri2 = fb.reg(rmret), fb.reg(cx.t('i32'))
    fb.op('CallN', dst=rr2, fun=rm.findex.value, args=[up, uid, inst])
    fb.op('EnumIndex', dst=ri2, value=rr2)
    fb.op('JNotEq', a=ri2, b=b.const('i32', rmnames.index('Success')), offset=end_lbl)
    b.call('haxe.ds.ObjectMap.set', sgres_f, fb.dyn(1), fb.dyn(now))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'sgres_s'), fb.dyn(s), fb.dyn(now))
    _log_ev(fb, b, cx, helpers, 'sgdem', [('f', fb.get(1, 'kind')), ('s', s), ('k', k_dem)])
    fb.op('JAlways', offset=end_lbl)
    fb.label(u + 'rsvf')
    sc_r = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sc_r, src=v0)
    fb.op('JSGte', a=sc_r, b=b.const('f64', 0), offset=u + 'rp')
    fb.op('Mov', dst=sc_r, src=b.const('f64', 0))
    fb.label(u + 'rp')
    fb.op('Add', dst=sc_r, a=sc_r, b=b.const('f64', MAINB_RANK + MAINB_SGB_BONUS))
    put_cost(fb, b, cx, 1, sgb_cost, rids, ks, sc_r, now)
    fb.op('JAlways', offset=end_lbl)
    fb.label(u + 'can')
    w_sg = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=w_sg, src=b.const('f64', 0))
    _wait_days(fb, b, cx, 1, sgb_cost, w_sg, end_lbl)
    fb.op('JSGt', a=w_sg, b=b.const('f64', ECON_MAIN_RESERVE_DAYS), offset=end_lbl)
    fb.op('JSGte', a=res, b=b.const('f64', 0), offset=u + 'p')
    fb.op('Mov', dst=res, src=b.const('f64', 0))
    fb.label(u + 'p')
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RANK + MAINB_SGB_BONUS))
    put_cost(fb, b, cx, 1, sgb_cost, rids, ks, res, now)
    _throttle(fb, b, cx, 'mrank', 1, 60, end_lbl)
    _log_ev(fb, b, cx, helpers, 'mrank', [('f', fb.get(1, 'kind')), ('k', k), ('sc', v0), ('w', w_sg), ('new', res)])
    fb.op('JAlways', offset=end_lbl)


def build_main_rank(cx, helpers, new_ids):
    """Leaf building-score stage for getBuildingStructureScore (pair {s, k}, f, context, noStocks, score) -> f64,
    invoked by rules/bscore.py after wonder-steer; see the module doc. NaN is kept (except fresh sgfull SpacingGuildBranch
    handoff from wonder-steer). Fails safe: incoming score on error."""
    fb, b, res = stage_fb(cx)
    kinds = main_kinds()
    use = main_use()
    domains = main_domains()
    flims = main_faction_limits()
    auth_set = set(auth_kinds())
    sgb_cost = _sgb_cost()
    need = cp_need()
    need_d = min(need.values()) if need else 3.0
    rids = [x['id'] for x in game_rows('resource', False)]
    guard = fb.try_()
    v0 = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=v0, src=res)
    fb.op('JSGte', a=res, b=b.const('f64', -(1 << 30)), offset='real')  # NaN = not buildable: kept
    # Safe full SpacingGuildBranch village stamped by inner build_wonder: run _emit_sgb_rank (reserve/sgdem) keeping res=NaN
    fb.op('JNull', reg=1, offset='end')
    so_f = fb.get(0, 's')
    fb.op('JNull', reg=so_f, offset='end')
    s_f = b.cast(so_f, 'ent.Structure')
    fb.op('JNull', reg=s_f, offset='end')
    k_f = fb.get(0, 'k')
    fb.op('JNull', reg=k_f, offset='end')
    ks_f = b.cast(k_f, 'String')
    fb.op('JNotEq', a=b.call('String.__compare', ks_f, fb.dyn(fb.string('SpacingGuildBranch'))),
          b=b.const('i32', 0), offset='end')
    sgfm = _global_map(fb, b, cx, 'sgfull')
    sgfv = b.call('haxe.ds.ObjectMap.get', sgfm, fb.dyn(s_f))
    fb.op('JNull', reg=sgfv, offset='end')
    b.call('haxe.ds.ObjectMap.remove', sgfm, fb.dyn(s_f))
    sgdt_f = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sgdt_f, src=sgfv)
    fb.op('Sub', dst=sgdt_f, a=b.field(_state(fb, b, cx), 'time'), b=sgdt_f)
    fb.op('JSLt', a=sgdt_f, b=b.const('f64', 0), offset='end')
    fb.op('JSGt', a=sgdt_f, b=b.const('f64', 1), offset='end')
    fb.op('JAlways', offset='real')
    fb.label('real')
    fb.op('JNull', reg=1, offset='end')
    so = fb.get(0, 's')
    fb.op('JNull', reg=so, offset='end')
    k = fb.get(0, 'k')
    fb.op('JNull', reg=k, offset='end')
    ks = b.cast(k, 'String')
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    # Hold a village slot freed for SpacingGuildBranch (map `sgres_s`, within TRES_T) against other village buildings
    s_chk = b.cast(so, 'ent.Structure')
    fb.op('JNull', reg=s_chk, offset='m_sgok')
    sgsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sgres_s'), fb.dyn(s_chk))
    fb.op('JNull', reg=sgsv, offset='m_sgok')
    sgdt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sgdt, src=sgsv)
    fb.op('Sub', dst=sgdt, a=now, b=sgdt)
    fb.op('JSGt', a=sgdt, b=b.const('f64', TRES_T), offset='m_sgok')
    fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('SpacingGuildBranch'))),
          b=b.const('i32', 0), offset='m_sgok')
    fb.op('Mov', dst=res, src=_nan_f(fb, b, cx))
    fb.op('JAlways', offset='end')
    fb.label('m_sgok')
    # Early dfuel SpacingGuildBranch ranking & reservation (village wonder; wonder-steer still vetoes unsafe sites)
    _emit_sgb_rank(fb, b, cx, helpers, so, ks, k, v0, res, now, rids, sgb_cost, 'm_nsgb', 'end')
    fb.label('m_nsgb')
    # Match ks against main_kinds() and dispatch by (cost_idx, kuse, dom_bit) into one shared ranking tail per distinct cost
    # (only 2 distinct costs across all Main_* kinds, keeping the frame tiny inside the nested score chain).
    cost_list = sorted(set(kinds.values()))
    cost_idx = {c: i for i, c in enumerate(cost_list)}
    dom_code = {bid: dbit for dname, dbit in _DOM_BITS for bid in domains[dname]}
    dom_code['Main_Bazaar'] = 0   # AllDistricts_Eligible: exempt from purity guard
    c_reg = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=c_reg, src=b.const('i32', 0))
    u_reg = fb.reg(cx.t('i32'))  # 0: none, 1: recruit, 2: bank
    fb.op('Mov', dst=u_reg, src=b.const('i32', 0))
    dom_reg = fb.reg(cx.t('i32'))  # 0: exempt, 1: Economy, 2: Military, 4: Statecraft
    fb.op('Mov', dst=dom_reg, src=b.const('i32', 0))
    d_reg = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=d_reg, src=b.const('i32', -1))
    fl_reg = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fl_reg, src=b.const('i32', 0))
    u_code = {None: 0, 'recruit': 1, 'bank': 2}
    for kid in sorted(kinds):
        nx = _uid('mkn')
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(kid))), b=b.const('i32', 0), offset=nx)
        fb.op('Mov', dst=c_reg, src=b.const('i32', cost_idx[kinds[kid]]))
        fb.op('Mov', dst=u_reg, src=b.const('i32', u_code[use.get(kid)]))
        fb.op('Mov', dst=dom_reg, src=b.const('i32', dom_code.get(kid, 0)))
        fb.op('Mov', dst=fl_reg, src=b.const('i32', flims.get(kid, 0)))
        fb.op('JAlways', offset='m_chk')
        fb.label(nx)
    fb.op('JAlways', offset='end')

    fb.label('m_chk')
    s = b.cast(so, 'ent.Structure')
    fb.op('JNull', reg=s, offset='end')
    up = b.field(s, 'upgrades')
    fb.op('JNull', reg=up, offset='end')
    # Already at CDB factionLimit (e.g. factionLimit == 1 Main_* already built): return NaN before mdead/rhold.
    fb.op('JSLte', a=fl_reg, b=b.const('i32', 0), offset='m_flok')
    gufc = cx.fn('ent.Faction.getUpgradeFactionCount')
    fnul = fb.reg(cx.code.types[gufc.type.value].definition.args[2].value)
    fb.op('Null', dst=fnul)
    fcnt = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=fcnt, fun=gufc.findex.value, arg0=1, arg1=ks, arg2=fnul)
    fb.op('JSLt', a=fcnt, b=fl_reg, offset='m_flok')
    fb.op('Mov', dst=res, src=_nan_f(fb, b, cx))
    fb.op('JAlways', offset='end')
    fb.label('m_flok')
    from rules.govlane import gov_lane
    gov_on = fb.reg(cx.t('i32'))
    gov_lane(fb, b, cx, helpers, 1, gov_on, new_ids=new_ids)
    _emit_can_district(fb, b, cx, s, up, ks, dom_reg, d_reg, 'm_okd', 'dsp', 'dmix', 'end', gov_on=gov_on)
    fb.label('m_okd')

    # Usable-now tests (emitted once)
    fb.op('JEq', a=u_reg, b=b.const('i32', 0), offset='m_oku')
    fb.op('JEq', a=u_reg, b=b.const('i32', 2), offset='m_ubank')
    # recruit: net CommandPoint reaches the cheapest army unit's upkeep
    thr_u = _cp_thr(fb, b, cx, need, need_d)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', CP_RES)), b=thr_u, offset='m_oku')
    fb.op('JAlways', offset='duse')
    fb.label('m_ubank')
    # bank: Influence at CN_SURPLUS_KEEP of its cap, or live council reserve / surplus plan (or gov_lane LandsraadQuarters)
    fb.op('JEq', a=gov_on, b=b.const('i32', 0), offset='m_ubgov')
    fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_LandsraadQuarters'))),
          b=b.const('i32', 0), offset='m_oku')
    fb.label('m_ubgov')
    mx = b.call('ent.Faction.getMaxResStock', 1, fb.string('Influence'))
    fb.op('JNull', reg=mx, offset='m_oku')
    cap = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cap, src=mx)
    fb.op('Mul', dst=cap, a=cap, b=b.const('f64', CN_SURPLUS_KEEP))
    fb.op('JSGte', a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_INFLUENCE)), b=cap, offset='m_oku')
    rv = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_RESERVE), 1, 'm_nores', dst=rv)
    fb.op('JSGt', a=rv, b=b.const('f64', 0), offset='m_oku')
    fb.label('m_nores')
    age = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, CN_PLAN), 1, now, 'm_nopl', dst=age)
    fb.op('JSLte', a=age, b=b.const('f64', CN_BEAT), offset='m_oku')
    fb.label('m_nopl')
    fb.op('JAlways', offset='duse')
    fb.label('m_oku')

    # Wait days (one branch per distinct cost, typically 2)
    wait = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=wait, src=b.const('f64', 0))
    for ci, cost in enumerate(cost_list):
        nx = _uid('mcw')
        fb.op('JNotEq', a=c_reg, b=b.const('i32', ci), offset=nx)
        _wait_days(fb, b, cx, 1, cost, wait, 'end')
        fb.op('JAlways', offset='m_wok')
        fb.label(nx)
    fb.label('m_wok')

    horizon = fb.reg(cx.t('f64'))
    reach_days(fb, b, cx, 1, ks, horizon)
    fb.op('JEq', a=gov_on, b=b.const('i32', 0), offset='m_ghd')
    fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_LandsraadQuarters'))),
          b=b.const('i32', 0), offset='m_ghl')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_Embassy'))),
          b=b.const('i32', 0), offset='m_ghd')
    fb.op('JSGte', a=b.call('ent.Faction.getResource', 1, b.const('i32', CN_RES_STANDING)),
          b=b.const('f64', 450), offset='m_ghd')
    fb.label('m_ghl')
    fb.op('Mov', dst=horizon, src=b.const('f64', ECON_MAIN_RESERVE_DAYS))
    fb.label('m_ghd')
    fb.op('JSGt', a=wait, b=horizon, offset='end')

    # Lift by MAINB_RANK (skipping a second lift if authbuild already boosted an auth kind >= MAINB_RANK)
    for ak in sorted(auth_set & set(kinds)):
        nx = _uid('mka')
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(ak))), b=b.const('i32', 0), offset=nx)
        fb.op('JSGte', a=res, b=b.const('f64', MAINB_RANK), offset='m_lifted')
        fb.label(nx)
    fb.op('JSGte', a=res, b=b.const('f64', 0), offset='m_pos')
    fb.op('Mov', dst=res, src=b.const('f64', 0))
    fb.label('m_pos')
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RANK))
    fb.label('m_lifted')

    # Command Post: +MAINB_CMD_UPK_BONUS once cp_used >= MAINB_CMD_CP_USED (-30% army Solari upkeep ROI),
    # +MAINB_CMD_STRESS_BONUS when cp_used >= MAINB_CMD_STRESS_CP & sol_net < MAINB_CMD_STRESS_SOL,
    # plus +MAINB_RANK unlock bonus when CP-capped with Solari in stock
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_Command'))), b=b.const('i32', 0), offset='m_ncmd')
    cmd_free = b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', CP_RES))
    cmd_used = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=cmd_used, a=b.call('ent.Faction.getCachedResProd', 1, b.const('i32', CP_RES)), b=cmd_free)
    fb.op('JSLt', a=cmd_used, b=b.const('f64', MAINB_CMD_CP_USED), offset='m_cmdst')
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_CMD_UPK_BONUS))
    fb.label('m_cmdst')
    fb.op('JSLt', a=cmd_used, b=b.const('f64', MAINB_CMD_STRESS_CP), offset='m_cmdcp')
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_SOLARI)),
          b=b.const('f64', MAINB_CMD_STRESS_SOL), offset='m_cmdcp')
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_CMD_STRESS_BONUS))
    fb.label('m_cmdcp')
    thr_c = _cp_thr(fb, b, cx, need, need_d)
    fb.op('JSLt', a=cmd_free, b=thr_c, offset='m_cmdgo')
    fb.op('JSGte', a=cmd_free, b=b.const('f64', MAINB_MIL_CP_FREE), offset='m_ncmd')
    fb.label('m_cmdgo')
    for ri_, qty_ in kinds.get('Main_Command', ()):
        if rids[ri_] == 'Solari':
            fb.op('JSLt', a=b.call('ent.Faction.getResource', 1, b.const('i32', ri_)), b=b.const('f64', qty_), offset='m_ncmd')
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RANK))
    fb.label('m_ncmd')

    # Main_Barracks / Main_MilitaryAcademy CP-cap priority when cp_free < 5 & structs >= 6
    _emit_mil_cp_bonus(fb, b, cx, ks, res)

    # Fusion Plant priority when dfuel & free FuelCell < MAINB_FUSION_FC (applies on any active Main Base)
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_FusionPlant'))), b=b.const('i32', 0), offset='m_nfp')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(1)), offset='m_nfp')
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_FUEL)),
          b=b.const('f64', MAINB_FUSION_FC), offset='m_nfp')
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_FUSION_BONUS))
    fb.label('m_nfp')

    # Count domain buildings on `s` once for HarvesterWorks, universal district bonus, and Corrino synergy
    n_ec, n_mi, n_st, tot = (fb.reg(cx.t('i32')) for _ in range(4))
    _count_base_domains(fb, b, cx, s, domains, n_ec, n_mi, n_st, tot)

    # Harvester Works priority (+35 once spp >= 25 or refs >= 1; +50 if n_ec >= 2 on `s`)
    _emit_harvester_works_bonus(fb, b, cx, ks, n_ec, res)

    # CHOAM Branch priority once >= 2 Spice Refineries or gross Spice/day >= MAINB_CHOAM_SPP
    _emit_choam_branch_bonus(fb, b, cx, ks, res)

    # Recycling Vats water gate (+35 when watn < 15, -25 when watn >= 22)
    _emit_recycling_vats_gate(fb, b, cx, ks, res)

    # Fortifications siege gate (-30 when not own_base_siege)
    _emit_fortifications_gate(fb, b, cx, ks, res)

    # Mason Guild priority once >= MAINB_MASON_FULL full villages stand (+10 Solari/day per full village)
    _emit_mason_guild_bonus(fb, b, cx, ks, res)

    # Research Center priority (+20% Knowledge & research Hegemony; stronger while Knowledge < MAINB_RESEARCH_KN_MAX)
    _emit_research_center_bonus(fb, b, cx, ks, res)

    # Recruit Center Manpower-starvation priority (+35 when structs >= 5, mp < 45, and cpf >= 8 or mpn < 15)
    _emit_recruit_center_bonus(fb, b, cx, ks, res)

    # Early Intel Agency priority once core Econ + Command are up (or on Base #2+) while net Intel/day < MAINB_INTEL_MIN
    _emit_intel_agency_bonus(fb, b, cx, s, ks, res)

    # Political victory lane: boost Main_Embassy (Standing < 450) and Main_LandsraadQuarters
    _emit_gov_buildings_bonus(fb, b, cx, ks, gov_on, res)

    # Universal pure-district progression/completion & Corrino Monument / Base #2 Military synergy
    _emit_district_bonus(fb, b, cx, s, up, ks, dom_reg, d_reg, n_ec, n_mi, n_st, tot, res, domains)

    # Record reservation cost (per distinct cost)
    for ci, cost in enumerate(cost_list):
        nx = _uid('mcp')
        fb.op('JNotEq', a=c_reg, b=b.const('i32', ci), offset=nx)
        put_cost(fb, b, cx, 1, cost, rids, ks, res, now)
        fb.op('JAlways', offset='m_pok')
        fb.label(nx)
    fb.label('m_pok')
    _throttle(fb, b, cx, 'mrank', 1, 60, 'end')
    _log_ev(fb, b, cx, helpers, 'mrank', [('f', fb.get(1, 'kind')), ('k', k), ('sc', v0), ('w', wait), ('new', res)])
    fb.op('JAlways', offset='end')

    for lab, why in (('dsp', 'space'), ('dmix', 'mix'), ('duse', 'use')):   # dropped: the pair is not buildable now
        fb.label(lab)
        fb.op('Mov', dst=res, src=_nan_f(fb, b, cx))
        _throttle(fb, b, cx, 'mdead', 1, 60, 'end')
        _log_ev(fb, b, cx, helpers, 'mdead', [('f', fb.get(1, 'kind')), ('k', k), ('sc', v0), ('why', why)])
        fb.op('JAlways', offset='end')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return w
