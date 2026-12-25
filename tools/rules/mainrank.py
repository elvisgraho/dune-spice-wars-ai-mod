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
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.build import _AF_READY, _af_can, _nan_f
from rules.reserve import put_cost

CP_RES = 13   # resource sheet index of CommandPoint (net a day = free Command Points)
_NOT_ARMY = ('Ship', 'Drone', 'Harvester', 'Ornithopter', 'Conquest', 'Aramsham')
ECON_MAIN_RESERVE_DAYS = 45   # relaxed horizon for Solari/Intel-generating Main Base buildings (vs RESERVE_DAYS = 20)
ECON_MAIN_KINDS = (
    'Main_AdministrativeHall', 'Main_MasonGuild', 'Main_HarvesterWorks',
    'Main_ChoamBranch', 'Main_IntelAgency', 'Main_Monument', 'Main_ResearchCenter',
)
MIL_CP_KINDS = ('Main_Barracks', 'Main_MilitaryAcademy')
MAINB_MIL_CP_FREE = 5         # free CP below which Main_Command / Main_Barracks / Main_MilitaryAcademy get CP-cap priority
MAINB_MIL_MIN_STRUCTS = 6     # min owned structures for Main_Barracks / Main_MilitaryAcademy CP-cap priority
MAINB_MIL_CP_BONUS = 60       # strong CP-cap boost for Main_Barracks / Main_MilitaryAcademy (behind Main_Command)
MAINB_SGB_MIN_STRUCTS = 6     # min owned structures for early dfuel SpacingGuildBranch ranking & reservation
MAINB_SGB_EARLY_T = 2800      # game time cutoff for early dfuel SpacingGuildBranch priority once FC >= 10
MAINB_SGB_FC_GROSS = 20       # target gross FuelCell production for SpacingGuildBranch priority
MAINB_SGB_FC_FREE = 10        # target free FuelCell threshold for SpacingGuildBranch priority
MAINB_SGB_FC_MIN = 10         # minimum gross FuelCell production before early SpacingGuildBranch boost fires
MAINB_SGB_BONUS = 50          # SpacingGuildBranch score bonus (+45 MAINB_RANK + 50 + wonder-steer ~15 = ~110)
MAINB_SGB_SOL_NET = 25        # min net Solari/day for SpacingGuildBranch (-20 Sol/d upkeep)
MAINB_SGB_WAT_NET = 6         # min net Water/day for SpacingGuildBranch (-3 Water/d upkeep)
MAINB_DIST_BONUS = 25         # ImpBase district progression / completion score bonus
MAINB_MONUMENT_BONUS = 40     # ImpBase Main_Monument score bonus once >= 1 non-Econ L2/L3 district is completed
MAINB_MONUMENT_EC_BONUS = 95  # ImpBase Main_Monument bonus when Economy L2/L3 (n_ec >= 2) is active (beats IntelAgency +85)
MAINB_MASON_BONUS = 25        # Main_MasonGuild bonus once >= MAINB_MASON_FULL full villages stand (+10 Sol/d each)
MAINB_MASON_FULL = 3          # min owned villages with 0 empty building slots for Main_MasonGuild bonus
MAINB_FUSION_BONUS = 40       # Main_FusionPlant bonus when dfuel & net FuelCell < MAINB_FUSION_FC
MAINB_FUSION_FC = 15          # net/free FuelCell below which Main_FusionPlant gets priority
MAINB_INTEL_BONUS = 85        # Main_IntelAgency bonus when net Intel/day < MAINB_INTEL_MIN & core up / Base #2+ (0+45+85=130 > Monument 104 / RecyclingVats 119, < FusionPlant 213 / Command 236)
MAINB_INTEL_MIN = 15          # net Intel/day below which Main_IntelAgency gets priority
RES_SPICE = 0                 # resource sheet index of Spice (getCachedResProd -> Spice/day)
MAINB_CHOAM_BONUS = 45        # Main_ChoamBranch bonus once >= MAINB_CHOAM_REFS Refineries or Spice prod >= MAINB_CHOAM_SPP
MAINB_CHOAM_REFS = 2          # min owned Spice Refineries for Main_ChoamBranch bonus
MAINB_CHOAM_SPP = 45          # min gross Spice/day for Main_ChoamBranch bonus (also covers Fremen/Vernius)
MAINB_CMD_UPK_BONUS = 35      # Main_Command bonus once cp_used >= MAINB_CMD_CP_USED (-30% army Solari upkeep ROI)
MAINB_CMD_CP_USED = 30        # army CP used at or above which Main_Command gets upkeep-ROI priority
MAINB_RESEARCH_BONUS = 45     # Main_ResearchCenter priority boost while net Knowledge/day < MAINB_RESEARCH_KN_MAX
MAINB_RESEARCH_BASE = 25      # Main_ResearchCenter baseline boost once net Knowledge/day >= MAINB_RESEARCH_KN_MAX
MAINB_RESEARCH_KN_MAX = 16    # net Knowledge/day below which Main_ResearchCenter gets full MAINB_RESEARCH_BONUS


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
    fb.op('JSLt', a=cp_used, b=b.const('f64', MAINB_CMD_CP_USED), offset=done)
    fb.op('Mov', dst=dst, src=b.const('f64', ECON_MAIN_RESERVE_DAYS))
    fb.label(done)


def _emit_impbase_district_bonus(fb, b, cx, s, ks, res, domains):
    """Add ImpBase district progression/completion bonus (+MAINB_DIST_BONUS = +25) or Main_Monument bonus
    (+MAINB_MONUMENT_BONUS = +40 once >= 1 L2/L3 district is completed, +25 once >= 1 district exists) to `res`.
    Null-safe on `s.kind` and `s.buildings`."""
    done = _uid('mdb')
    sk = b.field(s, 'kind')
    fb.op('JNull', reg=sk, offset=done)
    fb.op('JNotEq', a=b.call('String.__compare', sk, fb.dyn(fb.string('ImpBase'))), b=b.const('i32', 0), offset=done)
    bp = b.field(s, 'buildings')
    fb.op('JNull', reg=bp, offset=done)
    arr = b.cast(b.field(bp, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=done)
    i32 = cx.t('i32')
    zi, i1, i2, i3, i4 = (b.const('i32', v) for v in (0, 1, 2, 3, 4))
    n_ec, n_mi, n_st, tot, bi = (fb.reg(i32) for _ in range(5))
    for r_ in (n_ec, n_mi, n_st, bi):
        fb.op('Mov', dst=r_, src=zi)
    lp, ldone = _uid('mdl'), _uid('mdd')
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
            nx = _uid('mdk')
            fb.op('JNotEq', a=b.call('String.__compare', bk, fb.dyn(fb.string(bid))), b=zi, offset=nx)
            fb.op('Incr', dst=dreg)
            fb.op('JAlways', offset=lp)
            fb.label(nx)
    fb.op('JAlways', offset=lp)
    fb.label(ldone)
    fb.op('Add', dst=tot, a=n_ec, b=n_mi)
    fb.op('Add', dst=tot, a=tot, b=n_st)
    # Main_Monument: doubles all completed district bonuses (+95 on Economy L2/L3 to outrank IntelAgency +85)
    nmon, mon_ec, mon_hi, mon_lo = _uid('mdm'), _uid('mde'), _uid('mdh'), _uid('mdo')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_Monument'))), b=zi, offset=nmon)
    fb.op('JSGte', a=n_ec, b=i2, offset=mon_ec)
    fb.op('JSGte', a=n_mi, b=i2, offset=mon_hi)
    fb.op('JSGte', a=n_st, b=i2, offset=mon_hi)
    fb.op('JSGte', a=tot, b=i1, offset=mon_lo)
    fb.op('JAlways', offset=done)
    fb.label(mon_ec)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_MONUMENT_EC_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(mon_hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_MONUMENT_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(mon_lo)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_DIST_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(nmon)
    # Non-Monument: +MAINB_DIST_BONUS when progressing/finishing an Economy, Military, or Statecraft district
    dom_n = fb.reg(i32)
    is_ec = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=dom_n, src=b.const('i32', -1))
    fb.op('Bool', dst=is_ec, value=False)
    chk_d, add_b = _uid('mdc'), _uid('mda')
    for dname, dreg in (('Economy', n_ec), ('Military', n_mi), ('Statecraft', n_st)):
        for bid in domains[dname]:
            if bid == 'Main_Monument':
                continue
            nx = _uid('mds')
            fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(bid))), b=zi, offset=nx)
            fb.op('Mov', dst=dom_n, src=dreg)
            if dname == 'Economy':
                fb.op('Bool', dst=is_ec, value=True)
            fb.op('JAlways', offset=chk_d)
            fb.label(nx)
    fb.op('JAlways', offset=done)
    fb.label(chk_d)
    fb.op('JEq', a=dom_n, b=i1, offset=add_b)
    fb.op('JEq', a=dom_n, b=i2, offset=add_b)
    fb.op('JFalse', cond=is_ec, offset=done)
    fb.op('JEq', a=dom_n, b=i3, offset=add_b)
    fb.op('JEq', a=dom_n, b=i4, offset=add_b)
    fb.op('JNotEq', a=dom_n, b=zi, offset=done)
    fb.op('JNotEq', a=tot, b=zi, offset=done)
    fb.label(add_b)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_DIST_BONUS))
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
    Main_ResearchCenter (+20% Knowledge & research Hegemony) while staying behind ChoamBranch / HarvesterWorks / Command."""
    done, base_b = _uid('mrcd'), _uid('mrcb')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_ResearchCenter'))), b=b.const('i32', 0), offset=done)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_KNOWLEDGE)),
          b=b.const('f64', MAINB_RESEARCH_KN_MAX), offset=base_b)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RESEARCH_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(base_b)
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RESEARCH_BASE))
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


def _emit_can_district(fb, b, cx, s, up, ks, ok_lbl, space_lbl, end_lbl):
    """Verify `ks` has a valid open district on active main base `s` using vanilla's `findBestDistrict(s, ks)`
    followed by a single `checkAddUpgrade(up, ks, &d)` call. If `findBestDistrict` returns `-1` (domain district
    full and no open compatible/empty district) or `checkAddUpgrade` returns `NotEnoughSpace`, jumps to `space_lbl`
    (`mdead why=space`, `NaN`) so full districts never stall `checkBuildings` with repeated `r=77`."""
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', s), offset=end_lbl)
    d_reg = b.call('logic.ai.$BuildingManager.findBestDistrict', s, ks)
    fb.op('JSLt', a=d_reg, b=b.const('i32', 0), offset=space_lbl)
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
    """Rank and reserve `SpacingGuildBranch` earlier for `dfuel` factions (`structs >= 6`, safe near-base village,
    `fc_cap >= 20` or `fc_free >= 10` or early `t <= 2800 & fc_cap >= 10`) so Cronos/Ship & Flagship unlock before
    late game (`wonder-steer` outer to `mainrank` still vetoes front/centre/far villages and picks the best site)."""
    u = _uid('msgb')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('SpacingGuildBranch'))),
          b=b.const('i32', 0), offset=not_sgb_lbl)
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
    fb.op('JFalse', cond=_af_can(fb, b, cx, up, ks, 0), offset=end_lbl)
    _emit_struct_gate(fb, b, cx, 1, MAINB_SGB_MIN_STRUCTS, end_lbl)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_SOLARI)),
          b=b.const('f64', MAINB_SGB_SOL_NET), offset=end_lbl)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_WATER)),
          b=b.const('f64', MAINB_SGB_WAT_NET), offset=end_lbl)
    c_fc = b.const('i32', RES_FUEL)
    fcc = b.call('ent.Faction.getCachedResProd', 1, c_fc)
    fcn = b.call('ent.Faction.getCachedResNetProd', 1, c_fc)
    fb.op('JSGte', a=fcc, b=b.const('f64', MAINB_SGB_FC_GROSS), offset=u + 'fc')
    fb.op('JSGte', a=fcn, b=b.const('f64', MAINB_SGB_FC_FREE), offset=u + 'fc')
    fb.op('JSGt', a=now, b=b.const('f64', MAINB_SGB_EARLY_T), offset=end_lbl)
    fb.op('JSLt', a=fcc, b=b.const('f64', MAINB_SGB_FC_MIN), offset=end_lbl)
    fb.label(u + 'fc')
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


def build_main_rank(cx, helpers, new_ids, inner):
    """Score wrapper for getBuildingStructureScore (pair {s, k}, f, context, noStocks) called by wonder-steer instead of `inner`
    (auth-build under it); see the module doc. NaN is kept. Fails safe: inner's score on error."""
    orig = cx.fn('logic.ai.$HScoring.getBuildingStructureScore')
    ft = cx.code.types[orig.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    kinds = main_kinds()
    use = main_use()
    domains = main_domains()
    auth_set = set(auth_kinds())
    sgb_cost = _sgb_cost()
    need = cp_need()
    need_d = min(need.values()) if need else 3.0
    rids = [x['id'] for x in game_rows('resource', False)]
    res = fb.reg(cx.t('f64'))
    fb.op('Call4', dst=res, fun=inner, arg0=0, arg1=1, arg2=2, arg3=3)  # outside the trap
    guard = fb.try_()
    v0 = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=v0, src=res)
    fb.op('JSGte', a=res, b=b.const('f64', -(1 << 30)), offset='real')  # NaN = not buildable: kept
    fb.op('JAlways', offset='end')
    fb.label('real')
    fb.op('JNull', reg=1, offset='end')
    so = fb.get(0, 's')
    fb.op('JNull', reg=so, offset='end')
    k = fb.get(0, 'k')
    fb.op('JNull', reg=k, offset='end')
    ks = b.cast(k, 'String')
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    # Early dfuel SpacingGuildBranch ranking & reservation (village wonder; wonder-steer still vetoes unsafe sites)
    _emit_sgb_rank(fb, b, cx, helpers, so, ks, k, v0, res, now, rids, sgb_cost, 'm_nsgb', 'end')
    fb.label('m_nsgb')
    # Match ks against main_kinds() and dispatch by (cost_idx, kuse) into one shared ranking tail per distinct cost
    # (only 2 distinct costs across all Main_* kinds, keeping the frame tiny inside the nested score chain).
    cost_list = sorted(set(kinds.values()))
    cost_idx = {c: i for i, c in enumerate(cost_list)}
    c_reg = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=c_reg, src=b.const('i32', 0))
    u_reg = fb.reg(cx.t('i32'))  # 0: none, 1: recruit, 2: bank
    fb.op('Mov', dst=u_reg, src=b.const('i32', 0))
    u_code = {None: 0, 'recruit': 1, 'bank': 2}
    for kid in sorted(kinds):
        nx = _uid('mkn')
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(kid))), b=b.const('i32', 0), offset=nx)
        fb.op('Mov', dst=c_reg, src=b.const('i32', cost_idx[kinds[kid]]))
        fb.op('Mov', dst=u_reg, src=b.const('i32', u_code[use.get(kid)]))
        fb.op('JAlways', offset='m_chk')
        fb.label(nx)
    fb.op('JAlways', offset='end')

    fb.label('m_chk')
    s = b.cast(so, 'ent.Structure')
    fb.op('JNull', reg=s, offset='end')
    up = b.field(s, 'upgrades')
    fb.op('JNull', reg=up, offset='end')
    _emit_can_district(fb, b, cx, s, up, ks, 'm_okd', 'dsp', 'end')
    fb.label('m_okd')

    # Usable-now tests (emitted once)
    fb.op('JEq', a=u_reg, b=b.const('i32', 0), offset='m_oku')
    fb.op('JEq', a=u_reg, b=b.const('i32', 2), offset='m_ubank')
    # recruit: net CommandPoint reaches the cheapest army unit's upkeep
    thr_u = _cp_thr(fb, b, cx, need, need_d)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', CP_RES)), b=thr_u, offset='m_oku')
    fb.op('JAlways', offset='duse')
    fb.label('m_ubank')
    # bank: Influence at CN_SURPLUS_KEEP of its cap, or live council reserve / surplus plan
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
    # plus +MAINB_RANK unlock bonus when CP-capped with Solari in stock
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_Command'))), b=b.const('i32', 0), offset='m_ncmd')
    cmd_free = b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', CP_RES))
    cmd_used = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=cmd_used, a=b.call('ent.Faction.getCachedResProd', 1, b.const('i32', CP_RES)), b=cmd_free)
    fb.op('JSLt', a=cmd_used, b=b.const('f64', MAINB_CMD_CP_USED), offset='m_cmdcp')
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_CMD_UPK_BONUS))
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

    # CHOAM Branch priority once >= 2 Spice Refineries or gross Spice/day >= MAINB_CHOAM_SPP
    _emit_choam_branch_bonus(fb, b, cx, ks, res)

    # Mason Guild priority once >= MAINB_MASON_FULL full villages stand (+10 Solari/day per full village)
    _emit_mason_guild_bonus(fb, b, cx, ks, res)

    # Research Center priority (+20% Knowledge & research Hegemony; stronger while Knowledge < MAINB_RESEARCH_KN_MAX)
    _emit_research_center_bonus(fb, b, cx, ks, res)

    # Early Intel Agency priority once core Econ + Command are up (or on Base #2+) while net Intel/day < MAINB_INTEL_MIN
    _emit_intel_agency_bonus(fb, b, cx, s, ks, res)

    # ImpBase district completion & Main_Monument bonus
    _emit_impbase_district_bonus(fb, b, cx, s, ks, res, domains)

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

    for lab, why in (('dsp', 'space'), ('duse', 'use')):   # dropped: the pair is not buildable now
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
