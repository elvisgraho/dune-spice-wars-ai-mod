"""Economy buildout (`econ-score`, `bres`/`bstall`, `rdem`, `demo-gate`, `goal-smooth`). Fails safe on error."""
from rules.common import (
    B, CN_RES_STANDING, FB, PASSIVE_HEG_PRICE, RES_FUEL, RES_INTEL, RES_PLASCRETE, RES_SOLARI, RES_WATER, STAND_BONUS,
    TRANSIENT, TRES_T, _global_map, _log_ev, _ratio, _state, _throttle, _uid, game_rows,
)
from rules.vgate import gate_site
from rules.bscore import stage_fb
from rules.build import _write_names, redirect_all
from rules.econ_util import _call_nulls, _nan_f, _sub_map
from rules.authbuild import auth_kinds
from rules.factions.harkonnen.economy import OFFICE, check_office_budget, score_office
from rules.doctrine_util import get_frig_fc_reserve_helper
from rules import bkstate as bks, reserve
from rules.need import emit_need
from rules.quirks import (EARLY_WATER_STRUCTS, WATER_EMERG_HI, WAT_CAMP_MIN_STRUCTS, WAT_CAMP_TARGET, Q_WTRAD,
                          clamp_res_need, emit_early_water_cap, emit_fc_needed, emit_fcf_bonus, emit_full_village_skip,
                          emit_mp_emerg, emit_pc_early_ramp, emit_pc_excess_pen, emit_rdem_protect, emit_water_emerg,
                          get_mb_adj_hops)
from rules.quirkscore import get_quirk_score_helper, get_village_qmask_helper
from rules.solcarry import emit_upkeep_pick
from rules.wdem import WBUSY, _can_add, _wcache, _wind, _wvillage
from rules.econ_guard import get_upkeep_guard_helper, get_wdem_solari_safe_helper

WX_BONUS = 50       # Water Extractor + this (user: always, after the turret / airfield bonuses of 100)
BSTALL_T = 120      # s: the same picked building refused at a village this long (not a full village) is banned there ...
BSTALL_RES_T = 300  # ... this long while only resources are missing (saving for it)
BSTALL_BAN = 300    # s: ban length
BSTALL_GAP = 90     # s: refusals of a pair further apart than this are not one stall: 3 pick passes (`bpick` every ~30 s per village, build.py; the pair is one of 2 best picks, so it can miss one pass or two)
FULL_BAN = 900      # s: a pair refused twice within this at a full village is out of the scoring while the village is full, this long
FULL_ALL = '*'    # key in `bstc` of the village-wide full ban (no kind is named like this)
DEMO_HOLD = 300     # s: vanilla's surplus demolition only after the surplus held this long, then one per this
GOAL_TAU = 120      # s: averaging time of the over / under-producing goal readings used by building scores
PC_BUILD = ('PlascreteFactory', 'SIHiddenPlascreteFactory')  # resource Plascrete aiRelatedBuildings
PC_DUMP = 700       # plascrete stock: triggers bleed-dump (pcn >= 45 & soln < 40) or full-village dump (pcdump.py)
PC_DUMP_T = 300     # ... one per this many s per faction
PC_NET_CAP = 75     # minimum net Plascrete/day floor (scales +6/village in quirks.emit_pc_excess_pen) before excess penalty
PC_STOCK_CAP = 900  # Plascrete stock (with net >= 65/d) at or above which non-quirk PlascreteFactory gets PC_EXCESS_PEN
PC_EXCESS_PEN = 40  # score penalty on excess PlascreteFactory (prevents -20 Sol/day bleed without starving growth)
MON_CAP = 3         # hard cap on MonitoringStation count per faction (prevents zero-upkeep slot spam)
MON_SLOT_PEN = 25   # score penalty on MonitoringStation in a village's last slot when fuel/intel are short
FC_LOW = 20         # net FuelCell below which dfuel gets FC_LOW_BONUS on FuelCellFactory (unlocks 3-4 C_Drones)
FC_LOW_SOL = 300    # minimum Solari stock for DataCenter bonus
FC_LOW_BONUS = 90   # strong FuelCellFactory bonus when dfuel & fc_free < FC_LOW (costs 150 Plascrete, 0 Solari)
FC_NEED = 30        # net FuelCell below which a dfuel faction gets FC_BONUS on FuelCellFactory
FC_BONUS = 25       # mild FuelCellFactory bonus while dfuel & FC_LOW <= net FuelCell < FC_NEED
FC_UPK_MIN = 15     # min free FuelCell before dfuel builds 10-FC-upkeep village buildings (10 upkeep + 5 drone reserve)
FC_BLD_UPK = 10     # FuelCell upkeep of fc_upkeep_kinds() buildings (MilitaryFactory, ExperimentalAlloyFurnace, ResearchStation)
DC_MIN_T = 900      # s: game time after which standard low-Intel DataCenter bonus activates
DC_INTEL_MIN = 18   # net Intel/day below which DataCenter gets DC_BONUS (after DC_MIN_T)
DC_BONUS = 35       # standard DataCenter bonus while t >= DC_MIN_T & net Intel < DC_INTEL_MIN
DC_FLOOR_STRUCTS = 5   # min owned structures for urgent early/mid DataCenter floor
DC_FLOOR_NET = 10      # net Intel/day below which urgent DataCenter floor activates
DC_FLOOR_LOW_STK = 150 # Intel stock below which net Intel < DC_FLOOR_LOW_NET also triggers urgent floor
DC_FLOOR_LOW_NET = 15  # net Intel/day threshold paired with DC_FLOOR_LOW_STK
DC_FLOOR_BONUS = 75    # urgent DataCenter bonus so factions never flatline at 0 Intel income mid-game
DC_SOL_NET_MIN = 15    # min net Solari/day (else require Solari stock >= FC_LOW_SOL & net >= 0) for DC bonus
DC_WAT_NET_MIN = 6     # min net Water/day for DataCenter bonus (respects econ_guard.WAT_CRIT)
FACTION_BUILD = ('Main_Bazaar', 'Main_Temple', 'Main_CouncilChamber', 'Main_InterrogationCenter',
                 'Main_BlackMarketBranch', OFFICE, 'MaintenanceCenter',
                 'Main_AdministrativeHall', 'Main_MasonGuild', 'Main_HarvesterWorks', 'Main_ChoamBranch',
                 'Main_IntelAgency', 'Main_Monument', 'InvestmentOffice', 'SpiceSilos')
FACTION_W, SILO_W, MAINT_W = 15, 25, 28  # boosts: generic faction, SpiceSilos (own/adj Spice), MaintenanceCenter (cluster)
MAIN_CHOAM_BOOST = 65                    # extra Main_ChoamBranch boost in econ-score (beats fillers once GridexPlane unlocks)
MB_CORE_KINDS = ('Main_Command', 'Main_FusionPlant', 'Main_AdministrativeHall', 'Main_HarvesterWorks', 'SpacingGuildBranch')
MB_LOW_FILLERS = ('Main_Fortifications', 'Main_RecruitCenter', 'Main_MasonGuild',
                  'Main_Embassy', 'Main_Embassy_Fremen', 'Main_LandsraadQuarters')
WAT_MID_HI, WAT_MID_LO, WAT_MID_CRIT = 20, 12, 8  # mid/late Water thresholds (structs >= EARLY_WATER_STRUCTS)
WAT_MID_B_CRIT, WAT_MID_B_LO, WAT_MID_B_BEST, WAT_MID_B_ALT = 80, 50, 32, 18
MAINT_MIN_BLD = 2                        # MaintenanceCenter min cluster buildings
BMB_HQS = 3         # Black Market Branch: from this many Underworld HQs
NUKE = ('NuclearSilo',)  # never: NukeTargeting is aiProhibited for Economy / Military / Statecraft AIs
# Economy value model: resource -> (base Solari worth, target net/day, target stock or 0).
# value = base x max(0, 1 + need); score += ECON_K x (output x quirk factor x value - upkeep x value).
RES_SOFT = {'Water': (18, 0.3)}  # resource -> (floor, weight): above floor net/day, need counts x weight
WATER_EFF = 1.0     # per-wind water producer making < this x Solari upkeep is dropped while net water >= floor
WATER_NEED = 25     # net water / day below which per-wind water buildings are steered:
WFIRST_W = 20       # + this x q at an open village with best wind (q = 1 below floor 18, fading to 0 at WATER_NEED)
WMB_W = 10          # ... else + this x q next to our main base while >= WMB_MIN of ours are (WMB_MIN/WBUSY/WPER_VIL/WBEST_T in rules/wdem.py)
RES_VALUE = {'Solari': (1, 150, 2000), 'Plascrete': (3, 80, 700), 'Manpower': (8, 12, 250), 'Water': (4, 25, 0),
             'Knowledge': (32, 20, 0), 'Influence': (20, 4, 50), 'Intel': (10, 14, 550), 'FuelCell': (6, 20, 0),
             'CommandPoint': (10, 4, 0)}   # Intel bank 550 keeps DataCenter positive up to MDefenseSabotage (500 Intel)
RES_GATE = {'FuelCell': 'dfuel'}  # valued only for a faction whose doctrine style fields fuel units (rules/doctrine.py
                                  # map `dfuel`); else 0, and a building making only it keeps vanilla's score
BANK_W = 0.5        # stock shortfall weight in need
ECON_K = 1.0        # value -> score units (vanilla building scores ~10-40)
PROD_REFS = ('TRes_Prod_Flat', 'TRes_ProdPerRegionWind_Flat')
RES_CAPPED = ('Manpower',)  # resources whose stock stops at `Faction.getMaxResStock`: a producer's output counts only up to the room left
NO_DEMO = ('Manpower', 'Plascrete')  # vanilla surplus demolition off (Recruitment Office: army at the CP cap;
                                     # plascrete: `pcdump` keeps the quirk villages' factories)


def siege_keep():
    """The building ids a besieged base still builds: the data's Military domain plus the Plascrete factories (the Command Post costs Plascrete)."""
    return sorted({r['id'] for r in game_rows('building', False) if r.get('domain') == 'Military'} | set(PC_BUILD) | set(auth_kinds()))  # + the Authority kinds: `auth-build` scores them


def fc_upkeep_kinds():
    """Non-nuke buildings whose first state consumes FuelCell upkeep (CDB: MilitaryFactory,
    ExperimentalAlloyFurnace, ResearchStation; Airfield consumes 0 FC)."""
    return sorted(r['id'] for r in game_rows('building', False)
                  if r.get('id') not in NUKE
                  and any(u.get('res') == 'FuelCell' and (u.get('qty') or 0) > 0
                          for u in ((r.get('states') or [{}])[0].get('upkeep') or [])))


def _is(fb, b, ks, ids, yes):
    for i in ids:
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(i))), b=b.const('i32', 0), offset=yes)


def _check_add_idx(fb, b, cx, up, kind_r, d_val):
    ca = cx.fn('logic.Upgrades.checkAddUpgrade')
    ft = cx.code.types[ca.type.value].definition
    rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[ft.ret.value].definition.constructs]
    dref = fb.reg(ft.args[2].value)
    fb.op('Ref', dst=dref, src=d_val)
    rr = _call_nulls(fb, cx, 'logic.Upgrades.checkAddUpgrade', [up, kind_r, dref])
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=rr)
    return ri, rnames


def _map_f64(fb, b, mp, key, dst, miss, smap=False):
    got = b.call('haxe.ds.StringMap.get' if smap else 'haxe.ds.ObjectMap.get', mp, key if smap else fb.dyn(key))
    fb.op('JNull', reg=got, offset=miss)
    fb.op('SafeCast', dst=dst, src=got)


def value_table():
    """{building id: ([(res index, amount, per wind level?)], [(res index, qty)])} for buildings whose first state
    produces a valued resource flat (or per wind level) without a faction condition, from the data in effect."""
    rows = game_rows('resource', False)
    ridx = {r['id']: i for i, r in enumerate(rows)}
    out = {}
    for r in game_rows('building', False):
        st = (r.get('states') or [{}])[0]
        prod = [(ridx[a['target']['resource']], float(a.get('val') or 0), a['ref'] == 'TRes_ProdPerRegionWind_Flat')
                for a in st.get('attributes') or []
                if a.get('ref') in PROD_REFS and not a.get('faction') and (a.get('target') or {}).get('resource') in RES_VALUE]
        if not prod:
            continue
        upk = [(ridx[u['res']], float(u.get('qty') or 0)) for u in st.get('upkeep') or [] if u.get('res') in RES_VALUE]
        out[r['id']] = (prod, upk)
    return out


def ratio_value_table():
    """{building id: ([(res index, ratio, 'ratio')], [(res index, qty)])} for unconditional `TRes_Prod_ARatio`
    buildings targeting a valued resource (`Main_RecruitCenter`, `Main_Embassy_Fremen`) not priced elsewhere."""
    ridx = {r['id']: i for i, r in enumerate(game_rows('resource', False))}
    skip = set(value_table()) | set(FACTION_BUILD) | {'Main_ResearchCenter'}
    out = {}
    for r in game_rows('building', False):
        if r['id'] in skip:
            continue
        st = (r.get('states') or [{}])[0]
        prod = [(ridx[a['target']['resource']], float(a.get('val') or 0), 'ratio')
                for a in st.get('attributes') or []
                if a.get('ref') == 'TRes_Prod_ARatio' and not a.get('faction')
                and (a.get('target') or {}).get('resource') in RES_VALUE and float(a.get('val') or 0) > 0]
        if prod:
            out[r['id']] = (prod, [(ridx[u['res']], float(u.get('qty') or 0))
                                   for u in st.get('upkeep') or [] if u.get('res') in RES_VALUE])
    return out


def _res_value(fb, b, cx, fac, ri, dst, bank=None):
    """dst = the current value of resource index ri for faction fac (RES_VALUE); bank: a stock to save up to instead of
    RES_VALUE's own (a reserve the caller knows of)."""
    rid = game_rows('resource', False)[ri]['id']
    base, target, bank0 = RES_VALUE[rid]
    bank = bank0 if bank is None else bank
    need = fb.reg(cx.t('f64'))
    u = _uid('rv')
    emit_need(fb, b, cx, fac, ri, rid, target, bank, RES_SOFT.get(rid), BANK_W, need)   # rules/need.py
    clamp_res_need(fb, b, cx, need, bank)   # guard +Inf/NaN at bank==0 & stock<0 (rules/quirks.py)
    fb.op('Add', dst=dst, a=need, b=b.const('f64', 1))
    fb.op('JSGte', a=dst, b=b.const('f64', 0), offset=u + 'z')
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    fb.label(u + 'z')
    fb.op('Mul', dst=dst, a=dst, b=b.const('f64', base))
    if rid in RES_GATE:
        if rid == 'FuelCell':
            emit_fc_needed(fb, b, cx, fac, u + 'g')
        else:
            fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, RES_GATE[rid]), fb.dyn(fac)),
                  offset=u + 'g')
        fb.op('Mov', dst=dst, src=b.const('f64', 0))
        fb.label(u + 'g')


def swap_kinds():
    """[(building id, [(res index, amount)], [(res index, qty)])]: buildings `_passive_swap` can price from flat
    unconditional TRes_Prod_Flat outputs and valued upkeep (excludes quirks, per-wind, NO_DEMO, Main_*/SI*/MB*/faction/nuke)."""
    ids = [r['id'] for r in game_rows('resource', False)]
    skip = set(FACTION_BUILD) | set(NUKE)
    out = []
    for r in game_rows('building', False):
        bid = r.get('id') or ''
        pr = r.get('props') or {}
        st = (r.get('states') or [{}])[0]
        at = st.get('attributes') or []
        if (bid in skip or bid.startswith(('Main_', 'SI', 'MB')) or pr.get('onlyForFactions') or pr.get('masterpiece')
                or not at or any(a.get('ref') != 'TRes_Prod_Flat' or a.get('faction') for a in at)):
            continue
        prod = [(ids.index(a['target']['resource']), float(a.get('val') or 0)) for a in at]
        if any(ids[ri] not in RES_VALUE or ids[ri] in NO_DEMO for ri, _ in prod):
            continue
        upk = [(ids.index(u['res']), float(u.get('qty') or 0)) for u in st.get('upkeep') or []]
        if any(ids[ri] not in RES_VALUE for ri, _ in upk):
            continue
        out.append((bid, prod, upk))
    return out


def passive_workshop():
    """(Hegemony per day, [(res index, qty)] upkeep) of the passive building, from its data row (THegemony_BaseGain_Flat)."""
    from rules.research import PASSIVE_BUILDING   # local: research imports the build rules
    ids = [r['id'] for r in game_rows('resource', False)]
    r = next(r for r in game_rows('building', False) if r.get('id') == PASSIVE_BUILDING)
    st = (r.get('states') or [{}])[0]
    heg = sum(float(a.get('val') or 0) for a in st.get('attributes') or [] if a.get('ref') == 'THegemony_BaseGain_Flat')
    return heg, [(ids.index(u['res']), float(u.get('qty') or 0)) for u in st.get('upkeep') or []]


def _passive_worth(fb, b, cx, dst):
    """dst = passive workshop worth in value-model units: Heg/day x PASSIVE_HEG_PRICE x (1 + min(1, h / H_WIN))."""
    heg, _ = passive_workshop()
    hv = b.call('ent.Faction.getResource', 1, b.const('i32', 7))   # Hegemony (siege.py RES_HEGEMONY)
    fb.op('Mov', dst=dst, src=hv)
    fb.op('SDiv', dst=dst, a=dst, b=b.const('f64', bks.H_WIN))
    u = _uid('pw')
    fb.op('JSLte', a=dst, b=b.const('f64', 1), offset=u)
    fb.op('Mov', dst=dst, src=b.const('f64', 1))
    fb.label(u)
    fb.op('Add', dst=dst, a=dst, b=b.const('f64', 1))
    fb.op('Mul', dst=dst, a=dst, b=b.const('f64', PASSIVE_HEG_PRICE * heg))


def _passive_swap(fb, b, cx, helpers, s, se, up, ks, t, why):
    """Swap lowest-worth priced building on a full special village for CraftsWorkshop when affordable and higher-worth
    (logs `cdem`, holds slot in `cres` for TRES_T). Disabled while our own base is besieged."""
    from rules.research import PASSIVE_BUILDING   # local: research imports the build rules
    fb.op('JNull', reg=up, offset='cpend')
    # besieged: the `defend` filter drops the workshop, so the freed slot went to a MilitaryBase (20261218-091121 g1118)
    bks.own_base_siege(fb, b, cx, 1, 'cpend')
    craft = fb.string(PASSIVE_BUILDING)
    iscr = b.call('String.__compare', ks, fb.dyn(craft))
    slots = b.call('ent.Structure.getEmptyOutpostSlots', s)
    cres = _global_map(fb, b, cx, 'cres')      # village -> when a building was demolished for its workshop
    cwq = fb.reg(cx.t('f64'))
    _map_f64(fb, b, cres, se, cwq, 'cpfree')
    fb.op('Sub', dst=cwq, a=t, b=cwq)
    fb.op('JSGt', a=cwq, b=b.const('f64', TRES_T), offset='cpfree')
    fb.op('JNotEq', a=iscr, b=b.const('i32', 0), offset='cpnan')       # inside the window every other pair drops
    fb.op('JSGt', a=slots, b=b.const('i32', 0), offset='cpend')        # the workshop goes up into the freed slot
    fb.label('cpnan')
    fb.op('Mov', dst=why, src=fb.string('swap'))
    fb.op('JAlways', offset='nan')
    fb.label('cpfree')
    fb.op('JNotEq', a=iscr, b=b.const('i32', 0), offset='cpend')       # only the workshop's own scoring starts it
    fb.op('JSGt', a=slots, b=b.const('i32', 0), offset='cpend')        # a slot is free: no demolition
    cz = b.call('ent.Entity.get_zone', se)                             # special region only (vheg.py's test)
    fb.op('JNull', reg=cz, offset='cpend')
    caw = fb.get(cz, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=caw, offset='cpend')
    cawf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cawf, src=caw)
    fb.op('JSLt', a=cawf, b=b.const('f64', 20), offset='cpend')
    ku = _call_nulls(fb, cx, 'logic.Upgrades.getKind', [up, craft])
    fb.op('JNotNull', reg=ku, offset='cpend')                          # one workshop per village
    cri, rnames = _check_add_idx(fb, b, cx, up, craft, b.const('i32', 0))
    _write_names(rnames)
    fb.op('JNotEq', a=cri, b=b.const('i32', rnames.index('VillageUpgradesLimitReached')), offset='cpend')
    ctl = b.field(1, 'aiController')
    fb.op('JNull', reg=ctl, offset='cpend')
    cost = _call_nulls(fb, cx, 'logic.Upgrades.getCost', [up, craft])
    fb.op('JNull', reg=cost, offset='cpend')
    miss = b.call('logic.ai.AIController.getMissingResources', ctl, cost, fb.dyn(b.const('i32', 3)))
    fb.op('JNull', reg=miss, offset='cpaff')
    fb.op('JSGt', a=b.field(miss, 'length'), b=b.const('i32', 0), offset='cpend')   # not affordable now: keep what stands
    fb.label('cpaff')
    from rules.opsbrain.buying import CF_INTEL   # local: the ops rules import the build rules
    kinds, (_, wupk) = swap_kinds(), passive_workshop()
    ids_ = [r['id'] for r in game_rows('resource', False)]
    used = sorted({ri for _, pr_, uk_ in kinds for ri, _ in pr_ + uk_} | {ri for ri, _ in wupk})
    rv = {}
    for ri in used:
        rv[ri] = fb.reg(cx.t('f64'))
        _res_value(fb, b, cx, 1, ri, rv[ri], CF_INTEL if ids_[ri] == 'Intel' else None)
    wv, q, best, w = (fb.reg(cx.t('f64')) for _ in range(4))
    _passive_worth(fb, b, cx, wv)
    fb.op('Mul', dst=wv, a=wv, b=b.call('logic.Upgrades.getUpgradeFactor', up, craft))
    for ri, qty in wupk:
        fb.op('Mul', dst=q, a=rv[ri], b=b.const('f64', qty))
        fb.op('Sub', dst=wv, a=wv, b=q)
    fb.op('Mov', dst=best, src=b.const('f64', 1e9))
    bestk, buid = fb.reg(cx.t('String')), fb.reg(cx.t('i32'))
    fb.op('Null', dst=bestk)
    fb.op('Mov', dst=buid, src=b.const('i32', 0))
    for kind, prod, upk in kinds:
        nxt, kr = _uid('pd'), fb.string(kind)
        ku = _call_nulls(fb, cx, 'logic.Upgrades.getKind', [up, kr])
        fb.op('JNull', reg=ku, offset=nxt)
        fb.op('Mov', dst=w, src=b.const('f64', 0))
        for ri, amt in prod:
            fb.op('Mul', dst=q, a=rv[ri], b=b.const('f64', amt))
            fb.op('Add', dst=w, a=w, b=q)
        fb.op('Mul', dst=w, a=w, b=b.call('logic.Upgrades.getUpgradeFactor', up, kr))
        for ri, qty in upk:
            fb.op('Mul', dst=q, a=rv[ri], b=b.const('f64', qty))
            fb.op('Sub', dst=w, a=w, b=q)
        fb.op('JSGte', a=w, b=best, offset=nxt)
        fb.op('Mov', dst=best, src=w)
        fb.op('Mov', dst=bestk, src=kr)
        fb.op('SafeCast', dst=buid, src=fb.get(ku, 'uid'))
        fb.label(nxt)
    fb.op('JNull', reg=bestk, offset='cpend')
    fb.op('JSGte', a=best, b=wv, offset='cpend')
    rm = cx.fn('logic.Upgrades.removeUpgrade')
    rmret = cx.code.types[rm.type.value].definition.ret.value
    rmnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[rmret].definition.constructs]
    rr2, ri2 = _call_nulls(fb, cx, 'logic.Upgrades.removeUpgrade', [up, buid]), fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri2, value=rr2)
    fb.op('JNotEq', a=ri2, b=b.const('i32', rmnames.index('Success')), offset='cpend')
    b.call('haxe.ds.ObjectMap.set', cres, fb.dyn(se), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'cdem', [('f', fb.get(1, 'kind')), ('s', se), ('k', bestk), ('v', best), ('w', wv)])
    fb.op('Mov', dst=why, src=fb.string('swap'))
    fb.op('JAlways', offset='nan')
    fb.label('cpend')


def _get_mb_slot_guard(cx, helpers, new_ids):
    """Cached `(Faction, Structure, Upgrades, String) -> i32`: 0 normal, 1 veto Main filler (`mbslot`), 2 boost `Main_ChoamBranch`."""
    fid = helpers.get('_mb_slot_guard')
    if fid is not None:
        return fid
    i32 = cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure'), cx.t('logic.Upgrades'), cx.t('String')], i32)
    b = B(fb)
    zi, i1, res = b.const('i32', 0), b.const('i32', 1), fb.reg(i32)
    fb.op('Mov', dst=res, src=zi)
    guard = fb.try_()
    for r_ in (0, 1, 2, 3):
        fb.op('JNull', reg=r_, offset='end')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', 1), offset='end')
    cb = fb.string('Main_ChoamBranch')
    fb.op('JNotEq', a=b.call('String.__compare', 3, fb.dyn(cb)), b=zi, offset='ncb')
    fb.op('Mov', dst=res, src=b.const('i32', 2))
    fb.op('JAlways', offset='end')
    fb.label('ncb')
    fcnt = _call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [0, cb])
    fb.op('JSGt', a=fcnt, b=zi, offset='end')
    _is(fb, b, 3, MB_CORE_KINDS, 'end')
    from rules.govlane import gov_lane
    gov = fb.reg(i32)
    gov_lane(fb, b, cx, helpers, 0, gov, new_ids=new_ids)
    fb.op('JEq', a=gov, b=zi, offset='ngov')
    fb.op('JEq', a=b.call('String.__compare', 3, fb.dyn(fb.string('Main_LandsraadQuarters'))), b=zi, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', 3, fb.dyn(fb.string('Main_Embassy'))), b=zi, offset='ngov')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', 0, b.const('i32', CN_RES_STANDING)), b=b.const('f64', 450), offset='end')
    fb.label('ngov')
    d_r = b.call('logic.ai.$BuildingManager.findBestDistrict', 1, cb)
    fb.op('JSLt', a=d_r, b=zi, offset='chk_last')
    ri, rnames = _check_add_idx(fb, b, cx, 2, cb, d_r)
    for nm in ('Success', 'MissingResources') + TRANSIENT:
        fb.op('JEq', a=ri, b=b.const('i32', rnames.index(nm)), offset='veto')
    fb.label('chk_last')
    slots = b.call('logic.Upgrades.getAllDistrictSlotTypes', 2)
    fb.op('JNull', reg=slots, offset='end')
    tot_sl, si, sc, rem = (fb.reg(i32) for _ in range(4))
    fb.op('Mov', dst=tot_sl, src=zi)
    fb.op('Mov', dst=si, src=zi)
    b.loop_head('slp')
    fb.op('JSGte', a=si, b=b.field(slots, 'length'), offset='sld')
    fb.op('SafeCast', dst=sc, src=b.call('hl.types.ArrayBytes_Int.getDyn', slots, si))
    fb.op('Add', dst=tot_sl, a=tot_sl, b=sc)
    fb.op('Incr', dst=si)
    fb.op('JAlways', offset='slp')
    fb.label('sld')
    barr = b.cast(fb.get(1, 'buildings', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=barr, offset='end')
    fb.op('Sub', dst=rem, a=tot_sl, b=b.field(barr, 'length'))
    fb.op('JSGt', a=rem, b=i1, offset='end')
    dvl = b.call('ent.Faction.get_developments', 0)
    fb.op('JNull', reg=dvl, offset='chk_f6')
    gx = fb.string('GridexPlane')
    fb.op('JTrue', cond=b.call('logic.faction.Developments.has', dvl, gx), offset='veto')
    fb.op('JSGt', a=b.call('logic.faction.Developments.getDevProgress', dvl, gx), b=b.const('f64', 0), offset='veto')
    fb.label('chk_f6')
    fb.op('JSGt', a=tot_sl, b=b.const('i32', 6), offset='end')
    _is(fb, b, 3, MB_LOW_FILLERS, 'veto')
    fb.op('JAlways', offset='end')
    fb.label('veto')
    fb.op('Mov', dst=res, src=i1)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_mb_slot_guard'] = fid
    return fid


def _get_water_mid_boost(cx, helpers, new_ids):
    """Cached `(Faction, f64, f64, f64, bool, bool, i32) -> f64`: mid/late Water boost (`structs >= 5`, `wn < 20`)."""
    fid = helpers.get('_water_mid_boost')
    if fid is not None:
        return fid
    f64 = cx.t('f64')
    fb = FB(cx, [cx.t('ent.Faction'), f64, f64, f64, cx.t('bool'), cx.t('bool'), cx.t('i32')], f64)
    b = B(fb)
    fac, wn, wfr, best, wmb, wopen, min_w = range(7)
    out, mwf = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=out, src=b.const('f64', 0))
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JFalse', cond=wopen, offset='end')
    fb.op('JSGte', a=wn, b=b.const('f64', WAT_MID_HI), offset='end')
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset='end')
    fb.op('JSLt', a=b.field(sts, 'length'), b=b.const('i32', EARLY_WATER_STRUCTS), offset='end')
    fb.op('ToSFloat', dst=mwf, src=min_w)
    fb.op('JSLt', a=wn, b=b.const('f64', WAT_MID_CRIT), offset='crit')
    fb.op('JSGte', a=wfr, b=mwf, offset='w_ok')
    fb.op('JFalse', cond=wmb, offset='end')
    fb.op('JSLt', a=wfr, b=b.const('f64', 2), offset='end')
    fb.label('w_ok')
    fb.op('Mov', dst=out, src=b.const('f64', WAT_MID_B_LO))
    fb.op('JSLt', a=wn, b=b.const('f64', WAT_MID_LO), offset='end')
    fb.op('Mov', dst=out, src=b.const('f64', WAT_MID_B_ALT))
    fb.op('JSLt', a=wfr, b=best, offset='end')
    fb.op('Mov', dst=out, src=b.const('f64', WAT_MID_B_BEST))
    fb.op('JAlways', offset='end')
    fb.label('crit')
    fb.op('JSGte', a=wfr, b=b.const('f64', 2), offset='cr_y')
    fb.op('JSLt', a=wn, b=b.const('f64', 6), offset='cr_y')
    fb.op('JFalse', cond=wmb, offset='end')
    fb.label('cr_y')
    fb.op('Mov', dst=out, src=b.const('f64', WAT_MID_B_CRIT))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=out)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_water_mid_boost'] = fid
    return fid


def build_econ_score(cx, helpers, new_ids):
    mb_adj_fn = get_mb_adj_hops(cx, helpers, new_ids)
    wdem_fn = get_wdem_solari_safe_helper(cx, helpers, new_ids)
    upkeep_fn = get_upkeep_guard_helper(cx, helpers, new_ids)
    qmask_fn = get_village_qmask_helper(cx, helpers, new_ids)
    qscore_fn = get_quirk_score_helper(cx, helpers, new_ids)
    frig_res_fn = get_frig_fc_reserve_helper(cx, helpers, new_ids)
    mb_guard_fn = _get_mb_slot_guard(cx, helpers, new_ids)
    wmid_fn = _get_water_mid_boost(cx, helpers, new_ids)
    fb, b, res = stage_fb(cx)
    guard = fb.try_()
    fb.op('JSGte', a=res, b=b.const('f64', -(1 << 30)), offset='real')  # NaN = not buildable: keep it
    fb.op('JAlways', offset='end')
    fb.label('real')
    for r_ in (1,):
        fb.op('JNull', reg=r_, offset='end')
    k, so = fb.get(0, 'k'), fb.get(0, 's')
    for r_ in (k, so):
        fb.op('JNull', reg=r_, offset='end')
    ks, s = b.cast(k, 'String'), b.cast(so, 'ent.Structure')
    fb.op('JNull', reg=s, offset='end')
    se, v0, why, t = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('f64')), fb.reg(cx.t('String')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=se, src=s)
    fb.op('Mov', dst=v0, src=res)
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    up = b.field(s, 'upgrades')
    wdem_hit = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=wdem_hit, fun=wdem_fn, args=[1, s, se, up, ks, t])
    fb.op('JFalse', cond=wdem_hit, offset='nowdem')
    fb.op('Mov', dst=why, src=fb.string('wdem'))
    fb.op('JAlways', offset='nan')
    fb.label('nowdem')
    vt, rvt = value_table(), ratio_value_table()
    emit_upkeep_pick(fb, b, cx, helpers, se, ks, v0, res, why, _res_value, set(vt) | set(rvt))
    fb.op('Mov', dst=v0, src=res)
    _passive_swap(fb, b, cx, helpers, s, se, up, ks, t, why)
    fb.op('JNull', reg=up, offset='noban')
    until = fb.reg(cx.t('f64'))
    _map_f64(fb, b, _sub_map(fb, b, cx, 'bstb', up), ks, until, 'noban', True)
    fb.op('JSGte', a=t, b=until, offset='noban')
    fb.op('Mov', dst=why, src=fb.string('stall'))
    fb.op('JAlways', offset='nan')
    fb.label('noban')
    fb.op('JNull', reg=up, offset='nocap')
    fbm, funtil = _sub_map(fb, b, cx, 'bstc', up), fb.reg(cx.t('f64'))
    _map_f64(fb, b, fbm, ks, funtil, 'fball', True)
    fb.op('JSLt', a=t, b=funtil, offset='fbact')
    fb.label('fball')
    _map_f64(fb, b, fbm, fb.string(FULL_ALL), funtil, 'nocap', True)
    fb.op('JSGte', a=t, b=funtil, offset='nocap')
    fb.label('fbact')
    fb.op('JSGt', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=b.const('i32', 0), offset='nocap')
    fb.op('Mov', dst=why, src=fb.string('full'))
    fb.op('JAlways', offset='nan')
    fb.label('nocap')
    emit_full_village_skip(fb, b, cx, 1, s, ks, why, 'nan')
    # FULL_VILLAGE_KEEP kinds whose demolition/swap already ran upstream (Refinery sdem, CraftsWorkshop cdem) or
    # that never demolish (Airfield, WaterExtractor): drop on full villages so they cannot trigger r=157 stalls.
    _is(fb, b, ks, ('Refinery', 'CraftsWorkshop', 'Airfield', 'WaterExtractor'), 'fvk_c')
    fb.op('JAlways', offset='fvk_d')
    fb.label('fvk_c')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset='fvk_d')
    fsk = b.field(s, 'kind')
    fb.op('JNull', reg=fsk, offset='fvk_d')
    _is(fb, b, fsk, ('Village', 'VillageFortified'), 'fvk_v')
    fb.op('JAlways', offset='fvk_d')
    fb.label('fvk_v')
    fb.op('JSGt', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=b.const('i32', 0), offset='fvk_d')
    fb.op('Mov', dst=why, src=fb.string('full'))
    fb.op('JAlways', offset='nan')
    fb.label('fvk_d')
    # Drop other kinds on a village with a pending BuildingManager request (`req`) so the freed slot isn't stolen.
    reqs = b.cast(fb.get(1, 'aiController', 'buildingManager', 'requests'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=reqs, offset='noreq')
    ri_ = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ri_, src=b.const('i32', 0))
    b.loop_head('rql')
    fb.op('JSGte', a=ri_, b=b.field(reqs, 'length'), offset='noreq')
    pr = b.call('hl.types.ArrayObj.getDyn', reqs, ri_)
    fb.op('Incr', dst=ri_)
    fb.op('JNull', reg=pr, offset='rql')
    fb.op('JNotEq', a=b.cast(fb.get(pr, 's'), 'ent.Structure'), b=s, offset='rql')
    rk = b.cast(fb.get(pr, 'k'), 'String')
    fb.op('JNull', reg=rk, offset='rql')
    fb.op('JEq', a=b.call('String.__compare', rk, fb.dyn(ks)), b=b.const('i32', 0), offset='noreq')
    fb.op('Mov', dst=why, src=fb.string('req'))
    fb.op('JAlways', offset='nan')
    fb.label('noreq')
    # Besieged main base: only Military / Plascrete / Authority stay in pick; Main_Command gets STAND_BONUS.
    bks.own_base_siege(fb, b, cx, 1, 'sgy')
    fb.op('JAlways', offset='sgn')
    fb.label('sgy')
    # the Command Post (+10 CP, the army's cap) goes first, like a battery or airfield at a threatened village (STAND_BONUS)
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_Command'))), b=b.const('i32', 0), offset='sgk')
    fb.op('Add', dst=res, a=res, b=b.const('f64', STAND_BONUS))
    fb.op('Mov', dst=why, src=fb.string('defend'))
    fb.op('JAlways', offset='log')
    fb.label('sgk')
    _is(fb, b, ks, siege_keep(), 'sgn')
    fb.op('Mov', dst=why, src=fb.string('defend'))
    fb.op('JAlways', offset='nan')
    fb.label('sgn')
    mbg = fb.reg(cx.t('i32'))
    fb.op('Call4', dst=mbg, fun=mb_guard_fn, arg0=1, arg1=s, arg2=up, arg3=ks)
    fb.op('JEq', a=mbg, b=b.const('i32', 0), offset='mbg_d')
    fb.op('JEq', a=mbg, b=b.const('i32', 2), offset='mbg_cb')
    fb.op('Mov', dst=why, src=fb.string('mbslot'))
    fb.op('JAlways', offset='nan')
    fb.label('mbg_cb')
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAIN_CHOAM_BOOST))
    fb.label('mbg_d')
    wz = b.call('ent.Entity.get_zone', se)
    qmask = fb.reg(cx.t('i32'))
    fb.op('Call1', dst=qmask, fun=qmask_fn, arg0=s)
    _is(fb, b, ks, FACTION_BUILD, 'fac')
    _is(fb, b, ks, NUKE, 'nuke')
    # Protect FuelCell budget: block 10-FC-upkeep village buildings for dfuel (< FC_UPK_MIN) or active flagship FC reserve
    _is(fb, b, ks, fc_upkeep_kinds(), 'fcupk')
    fb.op('JAlways', offset='nfcupk')
    fb.label('fcupk')
    fc_free = b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_FUEL))
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(1)), offset='fcupk_f')
    fb.op('JSLt', a=fc_free, b=b.const('f64', FC_UPK_MIN), offset='fcupk_ban')
    fb.label('fcupk_f')
    fres = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=fres, fun=frig_res_fn, arg0=1)
    fb.op('JSLte', a=fres, b=b.const('f64', 0), offset='nfcupk')
    fb.op('Sub', dst=fc_free, a=fc_free, b=b.const('f64', FC_BLD_UPK))
    fb.op('JSGte', a=fc_free, b=fres, offset='nfcupk')
    fb.label('fcupk_ban')
    fb.op('Mov', dst=why, src=fb.string('fcupk'))
    fb.op('JAlways', offset='nan')
    fb.label('nfcupk')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('MonitoringStation'))), b=b.const('i32', 0), offset='nmon')
    mcnt, mi = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=mcnt, src=b.const('i32', 0))
    mss = b.cast(fb.get(1, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=mss, offset='mond')
    fb.op('Mov', dst=mi, src=b.const('i32', 0))
    b.loop_head('monl')
    fb.op('JSGte', a=mi, b=b.field(mss, 'length'), offset='mond')
    mst = b.cast(b.call('hl.types.ArrayObj.getDyn', mss, mi), 'ent.Structure')
    fb.op('Incr', dst=mi)
    fb.op('JNull', reg=mst, offset='monl')
    mup = b.field(mst, 'upgrades')
    fb.op('JNull', reg=mup, offset='monl')
    fb.op('Add', dst=mcnt, a=mcnt, b=_call_nulls(fb, cx, 'logic.Upgrades.getKindCount', [mup, ks]))
    fb.op('JAlways', offset='monl')
    fb.label('mond')
    fb.op('JSLt', a=mcnt, b=b.const('i32', MON_CAP), offset='monok')
    fb.op('Mov', dst=why, src=fb.string('moncap'))
    fb.op('JAlways', offset='nan')
    fb.label('monok')
    fb.op('JSGt', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=b.const('i32', 1), offset='fqrk')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_INTEL)), b=b.const('f64', 400), offset='monpen')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(1)), offset='fqrk')
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_FUEL)), b=b.const('f64', 15), offset='fqrk')
    fb.label('monpen')
    fb.op('Sub', dst=res, a=res, b=b.const('f64', MON_SLOT_PEN))
    fb.op('Mov', dst=why, src=fb.string('moncap'))
    fb.op('JAlways', offset='qbonus')
    fb.label('nmon')
    # Passive Hegemony: +`_passive_worth` x `getUpgradeFactor` (captures Scholarly +20-60% & R_WhiteRift +100%).
    from rules.research import PASSIVE_BUILDING   # local: research imports the build rules
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(PASSIVE_BUILDING))), b=b.const('i32', 0),
          offset='ncraft')
    pw = fb.reg(cx.t('f64'))
    _passive_worth(fb, b, cx, pw)
    fb.op('JNull', reg=up, offset='cwnf')
    fb.op('Mul', dst=pw, a=pw, b=b.call('logic.Upgrades.getUpgradeFactor', up, ks))
    fb.label('cwnf')
    fb.op('Add', dst=res, a=res, b=pw)
    fb.op('Mov', dst=why, src=fb.string('passive'))
    _throttle(fb, b, cx, 'pasv', se, 60, 'qbonus')   # its own throttle: `esteer`'s per village is spent by the other pairs
    _log_ev(fb, b, cx, helpers, 'esteer', [('f', fb.get(1, 'kind')), ('s', se), ('k', ks), ('sc', v0), ('why', why),
                                           ('new', res)])
    fb.op('JAlways', offset='qbonus')
    fb.label('ncraft')
    all_vt = {**vt, **rvt}
    vids = sorted(all_vt)
    for n_, bid in enumerate(vids):
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(bid))), b=b.const('i32', 0), offset=f'vb{n_}')
    fb.op('Mov', dst=why, src=fb.string('quirk'))
    fb.op('JAlways', offset='qbonus')
    # the value model: + ECON_K x (output x quirk factor x value - upkeep x value)
    acc, rv, amt, fct = (fb.reg(cx.t('f64')) for _ in range(4))
    for n_, bid in enumerate(vids):
        prod, upk = all_vt[bid]
        fb.label(f'vb{n_}')
        rids = {game_rows('resource', False)[ri]['id'] for ri, _, _ in prod}
        if rids and rids <= set(RES_GATE):  # only gated outputs, gate closed: vanilla's score unchanged
            if rids == {'FuelCell'}:
                gu = _uid('rg')
                emit_fc_needed(fb, b, cx, 1, gu)
                fb.op('JAlways', offset='end')
                fb.label(gu)
            else:
                for gm in {RES_GATE[r] for r in rids}:
                    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, gm), fb.dyn(1)),
                          offset='end')
        fb.op('Mov', dst=acc, src=b.const('f64', 0))
        fb.op('Mov', dst=fct, src=b.const('f64', 1))
        fb.op('JNull', reg=up, offset=f'vf{n_}')
        fb.op('Mov', dst=fct, src=b.call('logic.Upgrades.getUpgradeFactor', up, ks))
        fb.label(f'vf{n_}')
        for ri, a_, wind in prod:
            if wind == 'ratio':
                fb.op('Mov', dst=amt, src=b.call('ent.Faction.getCachedResProd', 1, b.const('i32', ri)))
                fb.op('Mul', dst=amt, a=amt, b=_ratio(fb, b, a_))
            else:
                fb.op('Mov', dst=amt, src=b.const('f64', int(a_)) if a_ == int(a_) else _ratio(fb, b, a_))
                if wind:  # per wind level of the region
                    wk = _uid('wk')
                    fb.op('JNull', reg=wz, offset=wk)
                    wf = b.field(wz, 'windForce')
                    if fb.regs[wf] != cx.t('f64'):
                        wff = fb.reg(cx.t('f64'))
                        fb.op('ToSFloat', dst=wff, src=wf)
                        wf = wff
                    fb.op('Mul', dst=amt, a=amt, b=wf)
                    fb.label(wk)
                fb.op('Mul', dst=amt, a=amt, b=fct)
                if game_rows('resource', False)[ri]['id'] in RES_CAPPED:
                    # Capped resource stock: day's output counts only up to remaining headroom below max stock.
                    cu, croom = _uid('cp'), fb.reg(cx.t('f64'))
                    cxm = b.call('ent.Faction.getMaxResStock', 1, fb.string(game_rows('resource', False)[ri]['id']))
                    fb.op('JNull', reg=cxm, offset=cu)
                    fb.op('SafeCast', dst=croom, src=cxm)
                    fb.op('JSLte', a=croom, b=b.const('f64', 0), offset=cu)   # no cap known
                    fb.op('Sub', dst=croom, a=croom, b=b.call('ent.Faction.getResource', 1, b.const('i32', ri)))
                    fb.op('JSGte', a=croom, b=amt, offset=cu)
                    fb.op('Mov', dst=amt, src=croom)
                    fb.op('JSGte', a=amt, b=b.const('f64', 0), offset=cu)
                    fb.op('Mov', dst=amt, src=b.const('f64', 0))
                    fb.label(cu)
            _res_value(fb, b, cx, 1, ri, rv)
            fb.op('Mul', dst=amt, a=amt, b=rv)
            fb.op('Add', dst=acc, a=acc, b=amt)
        for ri, qty in upk:
            _res_value(fb, b, cx, 1, ri, rv)
            fb.op('Mul', dst=amt, a=rv, b=b.const('f64', int(qty)) if qty == int(qty) else _ratio(fb, b, qty))
            fb.op('Sub', dst=acc, a=acc, b=amt)
        wprod = [(ri, a_) for ri, a_, wind in prod if wind is True and game_rows('resource', False)[ri]['id'] == 'Water']
        sol = sum(q_ for ri, q_ in upk if game_rows('resource', False)[ri]['id'] == 'Solari')
        if wprod:
            wri, wa = wprod[0]
            u = _uid('ww')
            wn, wfr, wb = (fb.reg(cx.t('f64')) for _ in range(3))
            fb.op('Mov', dst=wn, src=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', wri)))
            fb.op('Mov', dst=wfr, src=b.const('f64', 0))
            fb.op('JNull', reg=wz, offset=u + 'nz')
            _wind(fb, b, cx, wz, wfr)
            fb.label(u + 'nz')
            best, nmb = _wcache(fb, b, cx, 1, t, ks, wn, mb_adj_fn)
            wmb, wopen = _wvillage(fb, b, cx, 1, s, wz, ks, nmb, mb_adj_fn)
            min_w = 2 if bid == 'WindTrap' else 3
            wcamp = fb.reg(cx.t('bool'))
            fb.op('Bool', dst=wcamp, value=False)
            fb.op('JSGte', a=wn, b=b.const('f64', WAT_CAMP_TARGET), offset=u + 'nc')
            bks.plan_level_below(fb, b, cx, 1, 2, u + 'nc')
            wsts = b.cast(fb.get(1, 'structures', 'array'), 'hl.types.ArrayObj')
            fb.op('JNull', reg=wsts, offset=u + 'nc')
            fb.op('JSLt', a=b.field(wsts, 'length'), b=b.const('i32', WAT_CAMP_MIN_STRUCTS), offset=u + 'nc')
            fb.op('Bool', dst=wcamp, value=True)
            fb.label(u + 'nc')
            if sol > 0:
                # Weak water: output/Solari < WATER_EFF -> dropped unless WaterTraders, crisis (< WATER_EMERG_HI),
                # near main base (< WATER_NEED, or < WAT_CAMP_TARGET when wcamp & wind >= 2), or decent wind
                # (wfr >= 3; WindTrap >= 2) below soft floor (18) or WAT_CAMP_TARGET (30) when wcamp.
                ww = fb.reg(cx.t('f64'))
                wt_m = fb.reg(cx.t('i32'))
                fb.op('And', dst=wt_m, a=qmask, b=b.const('i32', Q_WTRAD))
                fb.op('JNotEq', a=wt_m, b=b.const('i32', 0), offset=u + 'ok')
                fb.op('Mul', dst=ww, a=wfr, b=b.const('f64', int(wa)) if wa == int(wa) else _ratio(fb, b, wa))
                fb.op('Mul', dst=ww, a=ww, b=fct)
                fb.op('JSGte', a=ww, b=_ratio(fb, b, WATER_EFF * sol), offset=u + 'ok')
                fb.op('JSLt', a=wn, b=b.const('f64', WATER_EMERG_HI), offset=u + 'ok')
                fb.op('JFalse', cond=wmb, offset=u + 'wfar')
                fb.op('JSLt', a=wn, b=b.const('f64', WATER_NEED), offset=u + 'ok')
                fb.op('JFalse', cond=wcamp, offset=u + 'weak')
                fb.op('JSGte', a=wfr, b=b.const('f64', 2), offset=u + 'ok')
                fb.op('JAlways', offset=u + 'weak')
                fb.label(u + 'wfar')
                fb.op('JSLt', a=wfr, b=b.const('f64', min_w), offset=u + 'weak')
                fb.op('JSLt', a=wn, b=b.const('f64', RES_SOFT['Water'][0]), offset=u + 'ok')
                fb.op('JTrue', cond=wcamp, offset=u + 'ok')
                fb.label(u + 'weak')
                fb.op('Mov', dst=why, src=fb.string('weakwater'))
                fb.op('JAlways', offset='nan')
                fb.label(u + 'ok')
            # Wind rank: while net water < wcap (EARLY_WATER_NEED 14 in opening, WATER_NEED 25 midgame,
            # WAT_CAMP_TARGET 30 in campaigns), +WFIRST_W*q at best open wind, else +WMB_W*q next to main base.
            fb.op('Mov', dst=wb, src=b.const('f64', 0))
            fb.op('JFalse', cond=wopen, offset=u + 'rd')
            wcap, wden = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
            emit_early_water_cap(fb, b, cx, 1, wcamp, wcap, wden, WATER_NEED, RES_SOFT['Water'][0])
            fb.op('JSGte', a=wn, b=wcap, offset=u + 'rd')
            q = fb.reg(cx.t('f64'))
            fb.op('Sub', dst=q, a=wcap, b=wn)
            fb.op('SDiv', dst=q, a=q, b=wden)
            fb.op('JSLte', a=q, b=b.const('f64', 1), offset=u + 'q1')
            fb.op('Mov', dst=q, src=b.const('f64', 1))
            fb.label(u + 'q1')
            fb.op('JSLt', a=wfr, b=best, offset=u + 'mb')
            fb.op('JTrue', cond=wmb, offset=u + 'wfm')
            fb.op('JSLt', a=wn, b=b.const('f64', WATER_EMERG_HI), offset=u + 'wf')
            fb.op('JSLt', a=wfr, b=b.const('f64', min_w), offset=u + 'rd')
            fb.op('JAlways', offset=u + 'wf')
            fb.label(u + 'wfm')
            fb.op('JSLt', a=wn, b=wcap, offset=u + 'wf')
            fb.op('JSLt', a=wfr, b=b.const('f64', 2), offset=u + 'rd')
            fb.label(u + 'wf')
            fb.op('Mul', dst=wb, a=q, b=b.const('f64', WFIRST_W))
            fb.op('JAlways', offset=u + 'rd')
            fb.label(u + 'mb')
            fb.op('JFalse', cond=wmb, offset=u + 'rd')
            fb.op('JSLt', a=wn, b=wcap, offset=u + 'mbw')
            fb.op('JSLt', a=wfr, b=b.const('f64', 2), offset=u + 'rd')
            fb.label(u + 'mbw')
            fb.op('Mul', dst=wb, a=q, b=b.const('f64', WMB_W))
            fb.label(u + 'rd')
            emit_water_emerg(fb, b, cx, wn, wfr, best, wmb, wopen, wb, min_alt1=min_w)
            wmb_ = fb.reg(cx.t('f64'))
            fb.op('CallN', dst=wmb_, fun=wmid_fn, args=[1, wn, wfr, best, wmb, wopen, b.const('i32', min_w)])
            fb.op('Add', dst=wb, a=wb, b=wmb_)
        fb.op('Mul', dst=acc, a=acc, b=_ratio(fb, b, ECON_K))
        fb.op('Add', dst=res, a=res, b=acc)
        if bid == 'WaterExtractor':  # user: always, after the turret / airfield
            fb.op('Add', dst=res, a=res, b=b.const('f64', WX_BONUS))
        if bid == 'FuelCellFactory':  # dfuel or SGB verified above: early/gross FC & free FC boost (rules/quirks.py)
            emit_fcf_bonus(fb, b, cx, 1, res, t, FC_LOW, FC_LOW_BONUS, FC_NEED, FC_BONUS)
        if bid == 'DataCenter':  # early/mid Intel floor (DC_FLOOR_BONUS) + standard low-Intel boost (DC_BONUS)
            du_ = _uid('dcf')
            fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_WATER)),
                  b=b.const('f64', DC_WAT_NET_MIN), offset=du_)
            dsoln = b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_SOLARI))
            fb.op('JSLt', a=dsoln, b=b.const('f64', 0), offset=du_)
            fb.op('JSGte', a=dsoln, b=b.const('f64', DC_SOL_NET_MIN), offset=du_ + 's')
            fb.op('JSLt', a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_SOLARI)),
                  b=b.const('f64', FC_LOW_SOL), offset=du_)
            fb.label(du_ + 's')
            dinet = b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_INTEL))
            fb.op('JSGte', a=dinet, b=b.const('f64', DC_INTEL_MIN), offset=du_)
            dsts = b.cast(fb.get(1, 'structures', 'array'), 'hl.types.ArrayObj')
            fb.op('JNull', reg=dsts, offset=du_ + 'm')
            fb.op('JSLt', a=b.field(dsts, 'length'), b=b.const('i32', DC_FLOOR_STRUCTS), offset=du_ + 'm')
            fb.op('JSLt', a=dinet, b=b.const('f64', DC_FLOOR_NET), offset=du_ + 'f')
            fb.op('JSGte', a=dinet, b=b.const('f64', DC_FLOOR_LOW_NET), offset=du_ + 'm')
            fb.op('JSGte', a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_INTEL)),
                  b=b.const('f64', DC_FLOOR_LOW_STK), offset=du_ + 'm')
            fb.label(du_ + 'f')
            fb.op('Add', dst=res, a=res, b=b.const('f64', DC_FLOOR_BONUS))
            fb.op('JAlways', offset=du_)
            fb.label(du_ + 'm')
            fb.op('JSLt', a=t, b=b.const('f64', DC_MIN_T), offset=du_)
            fb.op('Add', dst=res, a=res, b=b.const('f64', DC_BONUS))
            fb.label(du_)
        if bid == 'PlascreteFactory':  # early ramp & saturation veto / excess penalty (rules/quirks.py)
            emit_pc_early_ramp(fb, b, cx, 1, s, up, res)
            emit_pc_excess_pen(fb, b, cx, 1, up, qmask, res, PC_STOCK_CAP, PC_EXCESS_PEN, PC_NET_CAP,
                               nan_lbl='nan', why=why)
        if bid == 'RecruitmentOffice':  # early Manpower-starvation boost (rules/quirks.py)
            emit_mp_emerg(fb, b, cx, 1, s, res)
        fb.op('Mov', dst=why, src=fb.string('value'))
        if wprod:
            fb.op('Add', dst=res, a=res, b=wb)
            mbf = fb.reg(cx.t('f64'))
            fb.op('Mov', dst=mbf, src=b.const('f64', 0))
            fb.op('JFalse', cond=wmb, offset=u + 'lg')
            fb.op('Mov', dst=mbf, src=b.const('f64', 1))
            fb.label(u + 'lg')
            _throttle(fb, b, cx, 'wrank', se, 60, 'qbonus')
            _log_ev(fb, b, cx, helpers, 'wrank', [('f', fb.get(1, 'kind')), ('s', se), ('k', ks), ('w', wfr),
                                                  ('best', best), ('mb', mbf), ('wat', wn), ('sc', v0), ('b', wb),
                                                  ('new', res)])
        fb.op('JAlways', offset='qbonus')
    fb.label('nuke')
    fb.op('Mov', dst=why, src=fb.string('nuke'))
    fb.op('JAlways', offset='nan')
    fb.label('fac')
    check_office_budget(fb, b, 1, ks, why, 'nan')
    fb.op('JNull', reg=up, offset='end')
    fb.op('JFalse', cond=_can_add(fb, b, cx, up, ks), offset='end')  # full (a demolition) or not possible: vanilla's
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(OFFICE))), b=b.const('i32', 0), offset='fbmb')
    score_office(fb, b, cx, 1, wz, ks, res, FACTION_W, skip='end', log='flog')
    fb.label('fbmb')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_BlackMarketBranch'))), b=b.const('i32', 0), offset='fsp')
    hn, hi = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=hn, src=b.const('i32', 0))
    hss = b.cast(fb.get(1, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=hss, offset='end')
    fb.op('Mov', dst=hi, src=b.const('i32', 0))
    b.loop_head('hq')
    fb.op('JSGte', a=hi, b=b.field(hss, 'length'), offset='hqd')
    hs = b.cast(b.call('hl.types.ArrayObj.getDyn', hss, hi), 'ent.Entity')
    fb.op('Incr', dst=hi)
    fb.op('JNull', reg=hs, offset='hq')
    hk = fb.get(hs, 'kind')
    fb.op('JNull', reg=hk, offset='hq')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(hk, 'String'), fb.dyn(fb.string('UWHeadquarters'))), b=b.const('i32', 0), offset='hq')
    fb.op('Incr', dst=hn)
    fb.op('JAlways', offset='hq')
    fb.label('hqd')
    fb.op('JSLt', a=hn, b=b.const('i32', BMB_HQS), offset='end')
    fb.op('JAlways', offset='fadd')
    # SpiceSilos (+SILO_W on/adjacent to owned Spice), MaintenanceCenter (+MAINT_W on >=2-bld cluster); route to qbonus
    fb.label('fsp')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('SpiceSilos'))), b=b.const('i32', 0), offset='fmnt')
    fb.op('JNull', reg=wz, offset='fqrk')
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', wz), offset='fsadd')
    snb = b.field(wz, 'neighbors')
    fb.op('JNull', reg=snb, offset='fqrk')
    sni = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=sni, src=b.const('i32', 0))
    b.loop_head('spl')
    fb.op('JSGte', a=sni, b=b.field(snb, 'length'), offset='fqrk')
    snz = b.cast(b.call('hl.types.ArrayObj.getDyn', snb, sni), 'ent.Zone')
    fb.op('Incr', dst=sni)
    fb.op('JNull', reg=snz, offset='spl')
    fb.op('JNotEq', a=b.field(snz, 'owner'), b=1, offset='spl')
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', snz), offset='fsadd')
    fb.op('JAlways', offset='spl')
    fb.label('fsadd')
    fb.op('Add', dst=res, a=res, b=b.const('f64', SILO_W))
    fb.op('JAlways', offset='flog')
    fb.label('fmnt')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('MaintenanceCenter'))), b=b.const('i32', 0), offset='finv')
    fb.op('JNull', reg=wz, offset='fqrk')
    mtot, mni = _call_nulls(fb, cx, 'ent.Structure.getOccupiedOutpostSlots', [s]), fb.reg(cx.t('i32'))
    fb.op('JSGte', a=mtot, b=b.const('i32', MAINT_MIN_BLD), offset='fmadd')
    mnb = b.field(wz, 'neighbors')
    fb.op('JNull', reg=mnb, offset='fqrk')
    fb.op('Mov', dst=mni, src=b.const('i32', 0))
    b.loop_head('mntl')
    fb.op('JSGte', a=mni, b=b.field(mnb, 'length'), offset='fqrk')
    mnz = b.cast(b.call('hl.types.ArrayObj.getDyn', mnb, mni), 'ent.Zone')
    fb.op('Incr', dst=mni)
    fb.op('JNull', reg=mnz, offset='mntl')
    fb.op('JNotEq', a=b.field(mnz, 'owner'), b=1, offset='mntl')
    mnv = b.call('ent.Zone.getVillage', mnz)
    fb.op('JNull', reg=mnv, offset='mntl')
    fb.op('Add', dst=mtot, a=mtot, b=_call_nulls(fb, cx, 'ent.Structure.getOccupiedOutpostSlots', [mnv]))
    fb.op('JSGte', a=mtot, b=b.const('i32', MAINT_MIN_BLD), offset='fmadd')
    fb.op('JAlways', offset='mntl')
    fb.label('fmadd')
    fb.op('Add', dst=res, a=res, b=b.const('f64', MAINT_W))
    fb.op('JAlways', offset='flog')
    fb.label('finv')
    fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('InvestmentOffice'))), b=b.const('i32', 0), offset='fqrk')
    fb.label('fadd')
    fb.op('Add', dst=res, a=res, b=b.const('f64', FACTION_W))
    fb.label('flog')
    fb.op('Mov', dst=why, src=fb.string('faction'))
    fb.op('JAlways', offset='qbonus')
    fb.label('fqrk')
    fb.op('Mov', dst=why, src=fb.string('quirk'))
    fb.label('qbonus')
    rv_sol, rv_pc = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _res_value(fb, b, cx, 1, RES_SOLARI, rv_sol)
    _res_value(fb, b, cx, 1, RES_PLASCRETE, rv_pc)
    fb.op('CallN', dst=res, fun=qscore_fn, args=[s, 1, up, ks, wz, qmask, res, rv_sol, rv_pc])
    fb.op('JSGte', a=res, b=b.const('f64', -(1 << 30)), offset='qok')
    fb.op('JAlways', offset='nan')
    fb.label('qok')
    fb.op('Call4', dst=res, fun=upkeep_fn, arg0=1, arg1=s, arg2=ks, arg3=res)
    fb.op('JSGte', a=res, b=b.const('f64', -(1 << 30)), offset='uok')
    fb.op('JAlways', offset='nan')
    fb.label('uok')
    fb.op('JSLt', a=res, b=v0, offset='log')
    fb.op('JSGt', a=res, b=v0, offset='log')
    fb.op('JAlways', offset='end')
    fb.label('nan')
    fb.op('Mov', dst=res, src=_nan_f(fb, b, cx))
    fb.label('log')
    _throttle(fb, b, cx, 'esteer', se, 60, 'end')
    _log_ev(fb, b, cx, helpers, 'esteer', [('f', fb.get(1, 'kind')), ('s', se), ('k', ks), ('sc', v0), ('why', why),
                                           ('new', res)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return w


def build_bres(cx, helpers, new_ids):
    cau = cx.fn('logic.Upgrades.checkAddUpgrade')
    cb = cx.fn('logic.ai.BuildingManager.checkBuildings')
    sites = [op for op in cb.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == cau.findex.value]
    if len(sites) != 1:
        raise ValueError(f'bres: expected 1 checkAddUpgrade call in checkBuildings, found {len(sites)}')
    ft = cx.code.types[cau.type.value].definition
    args = [a.value for a in ft.args]
    rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[ft.ret.value].definition.constructs]
    _write_names(rnames)
    fb = FB(cx, args, ft.ret.value, fun_type=cau.type.value)
    b = B(fb)
    r = fb.reg(ft.ret.value)
    fb.op('CallN', dst=r, fun=reserve.build_reserve_wait(cx, helpers, new_ids, cau), args=list(range(len(args))))  # vanilla + the reservation's writer (rules/reserve.py), outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=r)
    full = b.const('i32', rnames.index('VillageUpgradesLimitReached'))
    fb.op('JNotEq', a=ri, b=b.const('i32', rnames.index('Success')), offset='fail')
    for n_ in ('bstk', 'bstgt', 'bstc'):   # this kind's streak and full-village records end (the village-wide `*` ban stays: Success fills the slot)
        b.call('haxe.ds.StringMap.remove', _sub_map(fb, b, cx, n_, 0), 1)
    fb.op('JAlways', offset='end')
    fb.label('fail')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    se = b.cast(b.field(0, 'entity'), 'ent.Entity')
    fb.op('JNull', reg=se, offset='end')
    fac = b.call('ent.Entity.get_owner', se)
    fb.op('JNull', reg=fac, offset='end')
    rf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=rf, src=ri)
    _throttle(fb, b, cx, 'bres', se, 60, 'blog')
    _log_ev(fb, b, cx, helpers, 'bres', [('f', fb.get(fac, 'kind')), ('s', se), ('k', 1), ('r', rf)])
    fb.label('blog')
    fb.op('JNotEq', a=ri, b=full, offset='tstall')
    # Time blocked by capacity cannot count toward a resource or combat stall.
    b.call('haxe.ds.StringMap.remove', _sub_map(fb, b, cx, 'bstk', 0), 1)
    stm, sc = (_sub_map(fb, b, cx, n_, 0) for n_ in ('bstgt', 'bstc'))
    since, el, q0 = (fb.reg(cx.t('f64')) for _ in range(3))
    _map_f64(fb, b, stm, 1, since, 'cnew', True)
    fb.op('Sub', dst=el, a=t, b=since)
    fb.op('JSGt', a=el, b=b.const('f64', FULL_BAN), offset='cnew')
    fb.op('Add', dst=q0, a=t, b=b.const('f64', FULL_BAN))
    b.call('haxe.ds.StringMap.set', sc, 1, fb.dyn(q0))
    b.call('haxe.ds.StringMap.set', sc, fb.string(FULL_ALL), fb.dyn(q0))
    b.call('haxe.ds.StringMap.remove', stm, 1)
    _log_ev(fb, b, cx, helpers, 'bstall', [('f', fb.get(fac, 'kind')), ('s', se), ('k', 1), ('r', rf), ('for', el)])
    fb.op('JAlways', offset='end')
    fb.label('cnew')
    b.call('haxe.ds.StringMap.set', stm, 1, fb.dyn(t))
    fb.op('JAlways', offset='end')
    fb.label('tstall')
    for nm in WBUSY:
        fb.op('JEq', a=ri, b=b.const('i32', rnames.index(nm)), offset='wbusy')
    fb.op('JAlways', offset='nobusy')
    fb.label('wbusy')
    b.call('haxe.ds.StringMap.remove', _sub_map(fb, b, cx, 'bstk', 0), 1)
    fb.op('JAlways', offset='end')
    fb.label('nobusy')
    rm, lm = (_sub_map(fb, b, cx, n_, 0) for n_ in ('bstk', 'bstl'))
    since, el, lim, gp, q = (fb.reg(cx.t('f64')) for _ in range(5))
    _map_f64(fb, b, rm, 1, since, 'new', True)
    _map_f64(fb, b, lm, 1, gp, 'new', True)
    fb.op('Sub', dst=gp, a=t, b=gp)
    b.call('haxe.ds.StringMap.set', lm, 1, fb.dyn(t))
    fb.op('JSGt', a=gp, b=b.const('f64', BSTALL_GAP), offset='new')
    fb.op('Sub', dst=el, a=t, b=since)
    fb.op('Mov', dst=lim, src=b.const('f64', BSTALL_T))
    fb.op('JNotEq', a=ri, b=b.const('i32', rnames.index('MissingResources')), offset='lim')
    fb.op('Mov', dst=lim, src=b.const('f64', BSTALL_RES_T))
    fb.label('lim')
    fb.op('JSLt', a=el, b=lim, offset='end')
    fb.op('Add', dst=q, a=t, b=b.const('f64', BSTALL_BAN))
    b.call('haxe.ds.StringMap.set', _sub_map(fb, b, cx, 'bstb', 0), 1, fb.dyn(q))
    b.call('haxe.ds.StringMap.remove', rm, 1)
    from rules.solcarry import solari_carry
    sn, _, _ = solari_carry(fb, b, cx, fac)
    _log_ev(fb, b, cx, helpers, 'bstall', [('f', fb.get(fac, 'kind')), ('s', se), ('k', 1), ('r', rf), ('for', el), ('sn', sn)])
    fb.op('JAlways', offset='end')
    fb.label('new')
    b.call('haxe.ds.StringMap.set', rm, 1, fb.dyn(t))
    b.call('haxe.ds.StringMap.set', lm, 1, fb.dyn(t))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    new_ids.add(w)
    gate_site(cx, sites[0], w, new_ids, 0, ('entity', '@owner'))  # rules/vgate.py
    return {'bres': 1, **build_rdem(cx, helpers, new_ids), **build_build_start(cx, helpers, new_ids), **build_build_done(cx, helpers, new_ids),
            **build_heg_add(cx, helpers, new_ids)}


def build_rdem_min(cx, new_ids):
    """`rdem` helper: wraps `checkBuildings`'s replace-path minimum loop to record lowest score & kind in `bdsc`/`bdkn`."""
    sc, cb = cx.fn('logic.ai.$HScoring.getBuildingStructureScore'), cx.fn('logic.ai.BuildingManager.checkBuildings')
    sites = [op for op in cb.ops if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == sc.findex.value]
    if not sites:
        raise ValueError('rdem: no getBuildingStructureScore call in checkBuildings')
    ft = cx.code.types[sc.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=sc.type.value)
    b, res = B(fb), fb.reg(cx.t('f64'))
    fb.op('Call4', dst=res, fun=sc.findex.value, arg0=0, arg1=1, arg2=2, arg3=3)
    guard = fb.try_()
    so, k = fb.get(0, 's'), fb.get(0, 'k')
    for r_ in (so, k):
        fb.op('JNull', reg=r_, offset='end')
    se, ks = fb.reg(cx.t('ent.Entity')), b.cast(k, 'String')
    fb.op('Mov', dst=se, src=b.cast(so, 'ent.Structure'))
    fb.op('JNull', reg=se, offset='end')
    emit_rdem_protect(fb, b, cx, se, 1, ks, res)
    msc, cf = _global_map(fb, b, cx, 'bdsc'), fb.reg(cx.t('f64'))
    _map_f64(fb, b, msc, se, cf, 'keep')
    fb.op('JSGte', a=res, b=cf, offset='end')
    fb.label('keep')
    b.call('haxe.ds.ObjectMap.set', msc, fb.dyn(se), fb.dyn(res))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'bdkn'), fb.dyn(se), fb.dyn(ks))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    sites[-1].df['fun'].value = w
    return w


def build_rdem(cx, helpers, new_ids):
    """`rdem`: wraps `removeUpgrade` in `checkBuildings` to log replace demolitions (f, s, k, sc%, pk, ps%, sl)."""
    rm, cb = cx.fn('logic.Upgrades.removeUpgrade'), cx.fn('logic.ai.BuildingManager.checkBuildings')
    tid = rm.findex.value
    rsites = [op for op in cb.ops if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == tid]
    if len(rsites) != 1:
        raise ValueError(f'rdem: {len(rsites)} removeUpgrade sites in checkBuildings')
    build_rdem_min(cx, new_ids)
    _, fb, b, r, rt = _fn_wrap(cx, 'logic.Upgrades.removeUpgrade', new_ids)
    slf = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=slf, src=b.const('f64', -1))
    st = fb.reg(cx.code.types[cx.fn('logic.Upgrades.get_structure').type.value].definition.ret.value)
    fb.op('Null', dst=st)
    g0 = fb.try_()
    fb.op('Mov', dst=st, src=b.call('logic.Upgrades.get_structure', 0))
    fb.op('JNull', reg=st, offset='go')
    fb.op('ToSFloat', dst=slf, src=b.call('ent.Structure.getEmptyOutpostSlots', st))
    fb.label('go')
    fb.end_try(g0)
    fb.op('CallN', dst=r, fun=tid, args=list(range(len(rt))))
    guard = fb.try_()
    fb.op('JNull', reg=st, offset='end')
    fac = b.call('logic.Upgrades.get_factionOwner', 0)
    fb.op('JNull', reg=fac, offset='end')
    vk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bdkn'), fb.dyn(st))
    pk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bdpk'), fb.dyn(st))
    for r_ in (vk, pk):
        fb.op('JNull', reg=r_, offset='end')
    vsf, psf = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _map_f64(fb, b, _global_map(fb, b, cx, 'bdsc'), st, vsf, 'end')
    _map_f64(fb, b, _global_map(fb, b, cx, 'bdps'), st, psf, 'end')
    _log_ev(fb, b, cx, helpers, 'rdem', [('f', fb.get(fac, 'kind')), ('s', st), ('k', b.cast(vk, 'String')), ('sc%', vsf), ('pk', b.cast(pk, 'String')), ('ps%', psf), ('sl', slf)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w2 = fb.build()
    new_ids.add(w2)
    rsites[0].df['fun'].value = w2
    return {'rdem': 1}


def _fn_wrap(cx, name, new_ids):
    orig = cx.fn(name)
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    return orig, fb, B(fb), fb.reg(ft.ret.value), args


def build_build_start(cx, helpers, new_ids):
    """`bstart`: wraps `Upgrades.doAddUpgrade` to log accepted construction starts (f, s, k, d)."""
    orig, fb, b, res, args = _fn_wrap(cx, 'logic.Upgrades.doAddUpgrade', new_ids)
    tid = orig.findex.value
    fb.op('CallN', dst=res, fun=tid, args=list(range(len(args))))
    guard = fb.try_()
    st = b.call('logic.Upgrades.get_structure', 0)
    fb.op('JNull', reg=st, offset='end')
    _log_ev(fb, b, cx, helpers, 'bstart', [('f', fb.get(b.call('logic.Upgrades.get_factionOwner', 0), 'kind')), ('s', st), ('k', 2), ('d', 3)])
    from rules.mainrank import emit_record_mdom, main_domains
    fb.op('JNull', reg=res, offset='end')
    emit_record_mdom(fb, b, cx, st, 2, 3, main_domains())
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    from inject import _sites
    n = 0
    for refs in _sites(cx.code, tid, new_ids).values():
        for ref in refs:
            ref.value = w
            n += 1
    if not n:
        raise ValueError('bstart: no direct call site of Upgrades.doAddUpgrade')
    return {'bstart': n}


def build_build_done(cx, helpers, new_ids):
    """`bdone`: wraps `BaseBuilding.onFinishConstruction` (`redirect_all`) to log completed buildings (f, s, k)."""
    orig, fb, b, res, _ = _fn_wrap(cx, 'ent.BaseBuilding.onFinishConstruction', new_ids)
    tid = orig.findex.value
    fb.op('Call1', dst=res, fun=tid, arg0=0)
    guard = fb.try_()
    fac, st = b.call('ent.BaseBuilding.get_owner', 0), b.field(0, 'structure')
    for r_ in (fac, st):
        fb.op('JNull', reg=r_, offset='end')
    _log_ev(fb, b, cx, helpers, 'bdone', [('f', fb.get(fac, 'kind')), ('s', st), ('k', b.field(0, 'kind'))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return {'bdone': redirect_all(cx, tid, w, new_ids, 'bdone')}


def build_heg_add(cx, helpers, new_ids):
    """`hadd`: wraps `HegemonyData.addValue` (excluding `updateResource`) to log discrete Hegemony gains (f, src, v%)."""
    orig, fb, b, res, _ = _fn_wrap(cx, 'ent.HegemonyData.addValue', new_ids)
    tid = orig.findex.value
    fb.op('Call4', dst=res, fun=tid, arg0=0, arg1=1, arg2=2, arg3=3)
    guard = fb.try_()
    fac = b.field(0, 'faction')
    for r_ in (1, fac):
        fb.op('JNull', reg=r_, offset='end')
    _log_ev(fb, b, cx, helpers, 'hadd', [('f', fb.get(fac, 'kind')), ('src', 1), ('v%', 2)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    from inject import _sites
    n = 0
    for caller, refs in _sites(cx.code, tid, new_ids).items():
        if caller != 'ent.Faction.updateResource':
            for ref in refs:
                ref.value = w
                n += 1
    if not n:
        raise ValueError('hadd: no call site of HegemonyData.addValue outside updateResource')
    return {'hadd': n}


def _cg_site(cx, caller, new_ids):
    """The single compareGoals call in `caller`, vanilla's or already redirected to a wrapper of ours (same type:
    cp-need wraps prepareContext's). Returns (compareGoals, site, args, ret, callee to chain to)."""
    cg = cx.fn('logic.ai.ResourceManager.compareGoals')
    f = cx.fn(caller)
    ours = {fn.findex.value for fn in cx.code.functions if fn.findex.value in new_ids and fn.type.value == cg.type.value}
    sites = [op for op in f.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value in ours | {cg.findex.value}]
    if len(sites) != 1:
        raise ValueError(f'econ: expected 1 compareGoals call in {caller}, found {len(sites)}')
    ft = cx.code.types[cg.type.value].definition
    return cg, sites[0], [a.value for a in ft.args], ft.ret.value, sites[0].df['fun'].value


def build_demo_gate(cx, helpers, new_ids):
    cg, site, args, ret, inner = _cg_site(cx, 'logic.ai.BuildingManager.regularUpdate', new_ids)
    fb = FB(cx, args, ret, fun_type=cg.type.value)
    b = B(fb)
    r = fb.reg(ret)
    fb.op('CallN', dst=r, fun=inner, args=list(range(len(args))))  # vanilla (or the wrapper there), outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    sm = _sub_map(fb, b, cx, 'dsur', 0)
    fb.op('JSGte', a=r, b=b.const('i32', 2), offset='sur')
    b.call('haxe.ds.StringMap.remove', sm, 1)  # no surplus: the clock restarts
    fb.op('JAlways', offset='end')
    fb.label('sur')
    one = b.const('i32', 1)
    for nd in NO_DEMO:
        fb.op('JEq', a=b.call('String.__compare', 1, fb.dyn(fb.string(nd))), b=b.const('i32', 0), offset='nodemo')
    fb.op('JAlways', offset='nmp')
    fb.label('nodemo')
    fb.op('Mov', dst=r, src=one)
    fb.op('JAlways', offset='end')
    fb.label('nmp')
    t, since = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _map_f64(fb, b, sm, 1, since, 'dnew', True)
    fb.op('Sub', dst=since, a=t, b=since)
    fb.op('JSGte', a=since, b=b.const('f64', DEMO_HOLD), offset='go')
    fb.op('Mov', dst=r, src=one)
    fb.op('JAlways', offset='end')
    fb.label('dnew')
    b.call('haxe.ds.StringMap.set', sm, 1, fb.dyn(t))
    fb.op('Mov', dst=r, src=one)
    fb.op('JAlways', offset='end')
    fb.label('go')
    b.call('haxe.ds.StringMap.set', sm, 1, fb.dyn(t))  # one demolition per DEMO_HOLD
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    _log_ev(fb, b, cx, helpers, 'dsur', [('f', fb.get(fac, 'kind')), ('res', 1)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    new_ids.add(w)
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    return {'demo-gate': 1}


def build_goal_smooth(cx, helpers, new_ids):
    cg, site, args, ret, inner = _cg_site(cx, 'logic.ai.$HScoring.prepareContext', new_ids)
    fb = FB(cx, args, ret, fun_type=cg.type.value)
    b = B(fb)
    r = fb.reg(ret)
    fb.op('CallN', dst=r, fun=inner, args=list(range(len(args))))  # vanilla (or the wrapper there), outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    ma, mt = _sub_map(fb, b, cx, 'gsm', 0), _sub_map(fb, b, cx, 'gst', 0)
    t, v, avg, t0, k, d = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('ToSFloat', dst=v, src=r)
    fb.op('Mov', dst=avg, src=v)
    _map_f64(fb, b, mt, 1, t0, 'put', True)
    _map_f64(fb, b, ma, 1, avg, 'put', True)
    fb.op('Sub', dst=k, a=t, b=t0)
    fb.op('SDiv', dst=k, a=k, b=b.const('f64', GOAL_TAU))
    fb.op('JSLte', a=k, b=b.const('f64', 1), offset='kk')
    fb.op('Mov', dst=k, src=b.const('f64', 1))
    fb.label('kk')
    fb.op('JSGte', a=k, b=b.const('f64', 0), offset='kp')
    fb.op('Mov', dst=k, src=b.const('f64', 0))
    fb.label('kp')
    fb.op('Sub', dst=d, a=v, b=avg)
    fb.op('Mul', dst=d, a=d, b=k)
    fb.op('Add', dst=avg, a=avg, b=d)
    fb.label('put')
    b.call('haxe.ds.StringMap.set', ma, 1, fb.dyn(avg))
    b.call('haxe.ds.StringMap.set', mt, 1, fb.dyn(t))
    # rounded half away from 0
    half = _ratio(fb, b, 0.5)
    fb.op('JSLt', a=avg, b=b.const('f64', 0), offset='neg')
    fb.op('Add', dst=d, a=avg, b=half)
    fb.op('JAlways', offset='rd')
    fb.label('neg')
    fb.op('Sub', dst=d, a=avg, b=half)
    fb.label('rd')
    fb.op('ToInt', dst=r, src=d)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    new_ids.add(w)
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    return {'goal-smooth': 1}
