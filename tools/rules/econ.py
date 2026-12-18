"""Economy buildout (user: the AI decides badly what to build; resources drop for a while (Harkonnen rebellions,
Landsraad resolutions, revolts) and it must not panic over it).

- `econ-score` (score wrapper on the scoring closure's getBuildingStructureScore chain, between wonder-steer and
  spice-first): a pair whose build stalled at that village (`bstall` below) scores NaN until its ban ends (full village: until its capacity changes); a producer
  of a valued resource (value_table: flat / per-wind production from the data in effect) scores + ECON_K x (output x
  quirk factor x value - upkeep x value), value from RES_VALUE (a resource in
  surplus is worth ~0, a short one ~2 x its base; RES_SOFT: Water's need above a net 18 / day counts x 0.3);
  Water Extractor + WX_BONUS on top (user: always, after turret and airfield); a per-wind water producer below WATER_EFF
  water per Solari upkeep at its village's wind is NaN while net water >= 18 (why weakwater). NaN stays NaN. Logs `esteer` (s, k, sc vanilla, why, new) once per village per 60 s.
- besieged base (same wrapper, `bkstate.own_base_siege`; docs/AI-POLICY.md "Base siege spending"): every pair whose kind is not in the data's
  Military domain (or a Plascrete factory) scores NaN (why `defend`) while the faction's own main base is besieged; the Command Post
  (Main_Command, +10 CP) scores + STAND_BONUS, as a battery at a threatened village does.
- `water-rank` (same wrapper, per-wind water producers: Dew Collector, Fremen Wind Trap; user: water in the best-wind
  villages first, and the 2-3 low-wind villages next to the main base still get some): while net water < WATER_NEED
  25, + WFIRST_W x q at an open village (< WPER_VIL of them there, buildable without a demolition) whose wind is the
  best among our open villages, else + WMB_W x q at an open village next to our main base (getDistanceToPlayerBase 1)
  while >= WMB_MIN of ours are; q = 1 below 18 net, fading to 0 at 25. Such main-base neighbours are exempt from
  weakwater while net water < 25. Logs `wrank` (s, k, w wind, best, mb, wat net, sc vanilla, b bonus, new) once per
  village per 60 s.
- `bres` / `bstall`: the checkAddUpgrade call in BuildingManager.checkBuildings (the picked pair) -> wrapper: per
  village (Upgrades) the picked k and since when it has been refused (maps `bstk` village -> kind -> since; Success or a full
  village ends that kind's timed streak).
  Full village (VillageUpgradesLimitReached: the engine's own test at all 18 return sites of Upgrades.implInlineAddUpgrade is
  `inf.group != 0 && extensionSlots != null && Structure.getEmptyOutpostSlots() <= 0`, not the district slot count; vanilla then demolishes the lowest-scored building if it scores below the pick, else nothing happens):
  two refusals of k within FULL_BAN s (`bstgt` first one, per village and kind) ban that pair for FULL_BAN s (`bstc` = ban
  end; `econ-score` NaN, why `full`; the 2nd refusal also bans EVERY kind there, key `*`: vanilla picks the best kind first, so
  once that one failed the replace test no lower pick will pass it, yet the pair ban alone let ~11 kinds queue up two
  refusals each per village per 900 s, match 2026-12-17 15:11, 792 `bstall` r 157 = 364 pairs, none above 2 per 900 s)
  WHILE the village is full (`getEmptyOutpostSlots` <= 0, read at scoring
  time: a freed slot lifts the ban at once, so a pick that can really go up is never blocked). A capacity change does
  not reset it (it did: vanilla's replace path demolishes a building on every refusal, the freed slot went to another
  kind, the reset let the same pair be refused and demolish again: 348 `bstall` r 157 over 40 pairs, up to 20 each,
  134810). A pick whose structure already has a build request for another kind scores NaN (why `req`): the slot a
  replace demolition freed goes to the request it was made for, not to the next pick. Success of k ends its own records, not the village-wide ban (the slot it took makes the village full again: 20261217-165117 village 894, 4 kinds in 620 s, each Success lifted the ban and the next kind was refused twice). A pair's own expired entry never hides the village-wide ban. Bans are per kind so alternating picks keep their own history. Any
  other refusal (resources, combat, ...): the same k refused for BSTALL_T s (BSTALL_RES_T while only resources are
  missing: saving is fine for a while) is banned there for BSTALL_BAN s (map `bstb` village -> kind -> until). Vanilla
  re-picked one pair every ~30 s for 30-60 min while nothing else went up there (Atreides' Listening Post at Al-mur
  52x 24:02-61:54, Fremen's Plascrete Factory at Tuo-Al'nit 50x, match 2026-10-23 18:17; later logs: 270 of 305
  stalls were full villages, 91 village / building pairs, Research Hub at Rab-mur 16x). Logs `bres` (s, k, r result
  name index) per village per 60 s, `bstall` (s, k, r, for s since the first refusal of an unbroken run: map `bstl` = the pair's last refusal; one further than BSTALL_GAP back starts the run over).
- `rdem`: vanilla's replace demolition (`build_rdem`, docstring).
- `demo-gate`: the compareGoals call in BuildingManager.regularUpdate (vanilla demolishes the first aiRelatedBuildings
  building of a resource at a random village every 15 s while its net rate AND stock are above goal (= 2)) ->
  wrapper: 2 only once that has held for DEMO_HOLD s (maps `dsur` ResourceManager -> StringMap res -> since; one
  demolition per DEMO_HOLD), else 1; never for Manpower (its building is the Recruitment Office: the army is always
  at the CP cap, user rule). A dip in upkeep (an army lost) made a surplus for seconds. Logs `dsur` (res).
- `goal-smooth`: the compareGoals call in HScoring.prepareContext (over / under-producing resources: building scores
  -2 / +6 for their aiRelatedBuildings) -> wrapper: an exponential average of vanilla's result per resource
  (GOAL_TAU s; maps `gsm` / `gst` ResourceManager -> StringMap res -> average / time), rounded half away from 0: a
  production drop must last ~GOAL_TAU s before the buildout turns towards that resource, and a short surplus doesn't
  push it away (vanilla flips on any one reading).
- plascrete (user: vanilla builds plascrete factories until +100 / day and more): the value model prices it out once
  plascrete is plentiful (a quirk village's factor still counts); `pcdump` (late game, stock >= PC_DUMP): one factory
  without a quirk leaves a full village per PC_DUMP_T s; vanilla's own Plascrete surplus demolition (random village,
  quirks too) is off.
  *Unverified:* quirks that convert plascrete into Solari etc. aren't seen by the upgrade factor.
- faction buildings (FACTION_BUILD, strategy docs: Bazaar, Al-Gaib Temple, Council Chamber, Interrogation Center,
  Black Market Branch from BMB_HQS Underworld HQs, Office of Order: 2 x on a spice / special village, elsewhere
  while net Solari > 0) + FACTION_W where
  checkAddUpgrade allows it without a demolition (`esteer` why faction); Nuclear Silo NaN (why nuke).
- passive Hegemony (Crafts Workshop, 8 / day, special regions only (trait R_SpecialGeneric authorizes it; the unlock is Valuable Trinkets, Harkonnen's Symbols
  of Authority), 150 Plascrete, upkeep 25 Solari + 2 Water): + `_passive_worth` (PASSIVE_HEG_PRICE x 8 x (1 + h / 30000), a day of Hegemony counts more the nearer the finish) for every faction (`esteer` why `passive`, own throttle); a full special village without one demolishes the first of
  the present priced building of lowest live worth, if below the workshop's (`swap_kinds`, `_res_value` prices, `_passive_worth`;
  `_passive_swap`, log `cdem`, why `swap`: every other pair NaN for TRES_T s, the workshop too until the slot is free), because vanilla's replace path compares vanilla scores only (workshop -2 .. 17).
- Solari carry (rules/solcarry.py `upkeep-pick`): a pair adding Solari upkeep the persistent net cannot carry (net of the Spice income it adds) scores NaN (why `carry`); a kind the model
  does not price pays its upkeep at the Solari value (`esteer` why `upkeep`). Also `sol-recruit` / `sol-balance` there.
- need (rules/need.py, `_res_value`): the target rate rises by what the highest-valued waiting pick is short of (map `rvq`), the bank to its cost, and stock above the
  bank counts as income over NEED_DAYS: a resource every main pick waits on is not read as a surplus, a rich stock is not read as short.
- RES_CAPPED (Manpower, `Faction.getMaxResStock`): a producer's day of output counts up to the room left under the cap, so a
  Recruitment Office at 300 Manpower scores its vanilla score only (20261218-182515: 5 Atreides / 2 Fremen offices at the cap, 150
  Plascrete each, while a Main_* building waited on Plascrete).
- Manpower (user: +4 / +11 a day can't rebuild a wiped army): its RES_VALUE target 20 / day and bank 300 price
  Recruitment Offices up while short; vanilla's Manpower goals stay (raising them would starve crews / militia).
Fails safe: every wrapper returns vanilla's value on error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site
from rules.build import _nan_f, _write_names, redirect_all
from rules.authbuild import auth_kinds
from rules import bkstate as bks, reserve
from rules.need import emit_need
from rules.solcarry import emit_upkeep_pick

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
PC_DUMP = 2500      # plascrete stock: from here a plascrete factory without a quirk is removed from a full village ...
PC_DUMP_T = 300     # ... one per this many s per faction (user: late game, make room for other buildings)
FACTION_BUILD = ('Main_Bazaar', 'Main_Temple', 'Main_CouncilChamber', 'Main_InterrogationCenter',
                 'Main_BlackMarketBranch', 'OppressionHeadquarter')  # faction buildings the strategy docs rate
FACTION_W = 15      # ... + this where one can go up without a demolition (user: faction buildings never got built:
                    # 0 of these in match 2026-10-23 20:41 but Smugglers' Black Market Branch at 63 min)
BMB_HQS = 3         # Black Market Branch (+1% spice / plascrete / manpower / intel per Underworld HQ): from this many HQs
NUKE = ('NuclearSilo',)  # never: NukeTargeting is aiProhibited for Economy / Military / Statecraft AIs (3000 spent
                         # for nothing; Harkonnen picked it at 5 villages, Smugglers 3)
# Economy value model: resource -> (base worth per unit in Solari terms, target net
# rate per day, target stock or 0). value = base x max(0, 1 + need); need = clamp((target - net) / target, -1, 1)
# + BANK_W x (bank - stock) / bank while below the bank. A producer's score + ECON_K x (output x quirk factor x value
# - upkeep at the current values): a resource in surplus is worth ~0 (no more water / plascrete buildings), a short
# one ~2 x base (Manpower at +4 / +11 with nothing banked: user; Solari upkeep counts as Solari gets short)
RES_SOFT = {'Water': (18, 0.3)}  # resource -> (floor, weight): at or above the floor net rate / day the need towards
                                 # the target counts only x weight (user: 25 water is a good target, but many play the
                                 # whole game on 18 or less: below 18 it is urgent, 18-25 a mild want)
WATER_EFF = 1.0     # a per-wind water producer making less water / day than this x its Solari upkeep (Dew Collector
                    # at wind 2: 2 for 4) is dropped (NaN, log `esteer` why weakwater) while net water >= the floor
WATER_NEED = 25     # net water / day below which per-wind water buildings (Dew Collector, Wind Trap) are steered:
WFIRST_W = 20       # + this x q at an open village with the best wind among our open villages (user: water in the
                    # best-wind villages first; q = 1 below RES_SOFT's floor 18, fading to 0 at WATER_NEED) ...
WMB_W = 10          # ... else + this x q at a village next to our main base while >= WMB_MIN of ours are (user: the
WMB_MIN = 2         # 2-3 low-wind villages around the base got none; Insulated Valley later helps wind <= 2), and
                    # weakwater doesn't drop it there while net water < WATER_NEED
WBUSY = ('ConstructionInProgress', 'UpgradeInProgress', 'SameConstructionInProgress')  # open while busy
WPER_VIL = 3        # open = fewer than this many per-wind water buildings there and one can go up without a demolition
WBEST_T = 5         # s: per-faction cache of the best open wind / main-base neighbour count
RES_VALUE = {'Solari': (1, 150, 2000), 'Plascrete': (2, 30, 500), 'Manpower': (12, 20, 300), 'Water': (4, 25, 0),
             'Knowledge': (25, 20, 0), 'Influence': (20, 4, 50), 'Intel': (6, 6, 200), 'FuelCell': (6, 15, 0),
             'CommandPoint': (10, 4, 0)}   # CommandPoint: net = free points; target 4 = the cheapest army unit's CP upkeep (rules/mainrank.py
                                           # cp_need), so a faction at its CP cap (net 0: 2 x 10 a point) prices the Command Post's +10 CP at
                                           # 200 against the Fusion Plant's +10 FuelCell at 120 (153731 Harkonnen: sc 145 vs 58), and a
                                           # faction with free points (net >= 8) at 0. The Command Post is the only producer (data)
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


def _is(fb, b, ks, ids, yes):
    for i in ids:
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(i))), b=b.const('i32', 0), offset=yes)


def _can_add(fb, b, cx, up, ks, extra=()):
    """Bool register: Upgrades.checkAddUpgrade(up, ks) is Success, MissingResources, TRANSIENT or one of `extra`
    (no demolition)."""
    ca = cx.fn('logic.Upgrades.checkAddUpgrade')
    cat = [a.value for a in cx.code.types[ca.type.value].definition.args]
    cret = cx.code.types[ca.type.value].definition.ret.value
    rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[cret].definition.constructs]
    dref = fb.reg(cat[2])
    fb.op('Ref', dst=dref, src=b.const('i32', 0))
    cnul = []
    for t_ in cat[3:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        cnul.append(r_)
    rr = fb.reg(cret)
    fb.op('CallN', dst=rr, fun=ca.findex.value, args=[up, ks, dref] + cnul)
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=rr)
    ok = fb.reg(cx.t('bool'))
    u = _uid('ca')
    fb.op('Bool', dst=ok, value=True)
    for nm in ('Success', 'MissingResources') + TRANSIENT + tuple(extra):
        fb.op('JEq', a=ri, b=b.const('i32', rnames.index(nm)), offset=u)
    fb.op('Bool', dst=ok, value=False)
    fb.label(u)
    return ok


def _wind(fb, b, cx, z, dst):
    """dst (f64) = zone z's windForce (z non-null)."""
    wf = b.field(z, 'windForce')
    if fb.regs[wf] != cx.t('f64'):
        fb.op('ToSFloat', dst=dst, src=wf)
    else:
        fb.op('Mov', dst=dst, src=wf)


def _wopen(fb, b, cx, up, ks, no):
    """Jump to `no` unless village upgrades `up` (non-null) holds < WPER_VIL of ks and ks can go up there now or
    once paid (no demolition)."""
    gkc = cx.fn('logic.Upgrades.getKindCount')
    nref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=nref)
    n = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=n, fun=gkc.findex.value, arg0=up, arg1=ks, arg2=nref)
    fb.op('JSGte', a=n, b=b.const('i32', WPER_VIL), offset=no)
    # busy building now is still open (at any moment most villages were mid-construction, so the best open wind read
    # 2 or none (-1) and every candidate counted as best: no wind steering at all, match 2026-10-24 22:3x)
    fb.op('JFalse', cond=_can_add(fb, b, cx, up, ks, WBUSY), offset=no)


def _wcache(fb, b, cx, t, ks):
    """(best, nmb) f64 registers for faction reg 1 and per-wind water building ks: the best windForce among our open
    villages (-1: none) and how many of our villages lie next to our main base (getDistanceToPlayerBase 1). Cached
    per faction for WBEST_T s (maps `wct` / `wcw` / `wcm`; one per-wind water kind per faction: Fremen Wind Trap,
    the others Dew Collector)."""
    best, nmb, w, tf = (fb.reg(cx.t('f64')) for _ in range(4))
    u = _uid('wc')
    mt, mw, mm = (_global_map(fb, b, cx, n) for n in ('wct', 'wcw', 'wcm'))
    fk = fb.dyn(1)
    tv = b.call('haxe.ds.ObjectMap.get', mt, fk)
    fb.op('JNull', reg=tv, offset=u + 'c')
    fb.op('SafeCast', dst=tf, src=tv)
    fb.op('Sub', dst=tf, a=t, b=tf)
    fb.op('JSGte', a=tf, b=b.const('f64', WBEST_T), offset=u + 'c')
    fb.op('JSLt', a=tf, b=b.const('f64', 0), offset=u + 'c')
    fb.op('SafeCast', dst=best, src=b.call('haxe.ds.ObjectMap.get', mw, fk))
    fb.op('SafeCast', dst=nmb, src=b.call('haxe.ds.ObjectMap.get', mm, fk))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'c')
    fb.op('Mov', dst=best, src=b.const('f64', -1))
    fb.op('Mov', dst=nmb, src=b.const('f64', 0))
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    hops = fb.reg(cx.t('i32'))
    ss = b.cast(fb.get(1, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset=u + 'p')
    i = fb.reg(cx.t('i32'))
    ve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=i, b=b.field(ss, 'length'), offset=u + 'p')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=st, offset=u + 'l')
    sk = fb.get(st, 'kind')
    fb.op('JNull', reg=sk, offset=u + 'l')
    sks = b.cast(sk, 'String')
    for vk in ('Village', 'VillageFortified'):
        fb.op('JEq', a=b.call('String.__compare', sks, fb.dyn(fb.string(vk))), b=b.const('i32', 0), offset=u + 'v')
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'v')
    fb.op('Mov', dst=ve, src=st)
    z = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=z, offset=u + 'l')
    fb.op('Call3', dst=hops, fun=gdb.findex.value, arg0=z, arg1=1, arg2=gnull)
    fb.op('JNotEq', a=hops, b=b.const('i32', 1), offset=u + 'nb')
    fb.op('Add', dst=nmb, a=nmb, b=b.const('f64', 1))
    fb.label(u + 'nb')
    up = b.field(st, 'upgrades')
    fb.op('JNull', reg=up, offset=u + 'l')
    _wopen(fb, b, cx, up, ks, u + 'l')
    _wind(fb, b, cx, z, w)
    fb.op('JSLte', a=w, b=best, offset=u + 'l')
    fb.op('Mov', dst=best, src=w)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'p')
    b.call('haxe.ds.ObjectMap.set', mt, fk, fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', mw, fk, fb.dyn(best))
    b.call('haxe.ds.ObjectMap.set', mm, fk, fb.dyn(nmb))
    fb.label(u + 'd')
    return best, nmb


def _wvillage(fb, b, cx, s, z, ks, nmb):
    """(mb, open) Bool registers for village s (ent.Structure) in zone z (may be null), faction reg 1: mb = s lies next
    to our main base while >= WMB_MIN of our villages do (nmb); open = _wopen."""
    mb, op = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    u = _uid('wv')
    fb.op('Bool', dst=mb, value=False)
    fb.op('Bool', dst=op, value=False)
    fb.op('JNull', reg=z, offset=u + 'o')
    fb.op('JSLt', a=nmb, b=b.const('f64', WMB_MIN), offset=u + 'o')
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    hops = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=hops, fun=gdb.findex.value, arg0=z, arg1=1, arg2=gnull)
    fb.op('JNotEq', a=hops, b=b.const('i32', 1), offset=u + 'o')
    fb.op('Bool', dst=mb, value=True)
    fb.label(u + 'o')
    up = b.field(s, 'upgrades')
    fb.op('JNull', reg=up, offset=u + 'd')
    _wopen(fb, b, cx, up, ks, u + 'd')
    fb.op('Bool', dst=op, value=True)
    fb.label(u + 'd')
    return mb, op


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


def _res_value(fb, b, cx, fac, ri, dst, bank=None):
    """dst = the current value of resource index ri for faction fac (RES_VALUE); bank: a stock to save up to instead of
    RES_VALUE's own (a reserve the caller knows of)."""
    rid = game_rows('resource', False)[ri]['id']
    base, target, bank0 = RES_VALUE[rid]
    bank = bank0 if bank is None else bank
    need = fb.reg(cx.t('f64'))
    u = _uid('rv')
    emit_need(fb, b, cx, fac, ri, rid, target, bank, RES_SOFT.get(rid), BANK_W, need)   # rules/need.py
    fb.op('Add', dst=dst, a=need, b=b.const('f64', 1))
    fb.op('JSGte', a=dst, b=b.const('f64', 0), offset=u + 'z')
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    fb.label(u + 'z')
    fb.op('Mul', dst=dst, a=dst, b=b.const('f64', base))
    if rid in RES_GATE:
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, RES_GATE[rid]), fb.dyn(fac)),
              offset=u + 'g')
        fb.op('Mov', dst=dst, src=b.const('f64', 0))
        fb.label(u + 'g')


def swap_kinds():
    """[(building id, [(res index, amount)], [(res index, qty)])]: the buildings `_passive_swap` can price from the data
    alone. A kind is priced when its first state's attributes are all flat, unconditional-by-faction production of a valued
    resource (TRes_Prod_Flat; at least one) and every upkeep resource is valued. A kind with any other attribute (a trait for
    the villages around, stealth detection, a bonus to another building: SpiceSilos, MaintenanceCenter, ResearchStation,
    MonitoringStation, Military Base ...) has its worth in effects nothing here prices, so it is not comparable and is never
    a victim; nor is a per-wind producer (its output needs the zone), a Manpower / Plascrete producer (vanilla's surplus
    demolition is off for them: NO_DEMO, `pcdump`), a main-base, special-investment, faction or nuke kind."""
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
    """dst = what one passive building is worth the faction (register 1) now, in the score units of the value model: its
    Hegemony per day (`passive_workshop`) x PASSIVE_HEG_PRICE x (1 + h / H_WIN) (h / H_WIN capped at 1): a day of Hegemony counts
    more the nearer the 30k that ends the game, because the other routes (captures, a special region) dry up and the
    per-day comparison with the model's resource producers has no time term to discount (killplan 20261218-144005: the
    share-left factor (H_WIN - h) / H_WIN (Built (160)) read 36 at 18.8k, 27 at 20.8k against ~57 of Solari + Water upkeep
    priced while Solari was short; Harkonnen's only special village, Pelesek, got a Dew Collector and an Airfield instead and
    stood at 21.1k with 8 Hegemony a day unbuilt; killplan 20261218-140258's early read, 96 at h 0, is unchanged)."""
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
    """Passive Hegemony swap, inside `econ-score` before its bans (labels `nan`, `cpend` = fall through). Vanilla's replace
    path (VillageUpgradesLimitReached) demolishes the lowest-scored building only when it scores below the pick on
    vanilla's own score (the re-scorings in checkBuildings skip every steer), so a Crafts Workshop (vanilla -2 .. 17,
    killplan 5df3d8a7 `bstall` r 157 at Atreides Sha-dud / Zay-dak, Fremen Hal-Al'fir / Rab-mur 13) never took a slot.
    Same remedy as turret-steer's and spice-first's: a FULL special-region village of ours without a workshop, the
    workshop's check refused for the slot limit and its cost affordable now: the present priced kind (`swap_kinds`) with the
    lowest live worth, if that is below the workshop's (`_passive_worth` minus its upkeep, same prices), is
    demolished (`removeUpgrade(uid, null)`, log `cdem` f, s, k, v its worth, w the workshop's; map `cres` village -> when). For TRES_T s every other pair
    there scores NaN (why `swap`), the workshop too while no slot is free, so the freed slot goes to it (boosted by
    `_passive_worth` below) and neither vanilla's replace path nor another pick spends it. Fires only from the Crafts pair's
    own scoring; none of the kinds present: nothing happens (vanilla's replace path, the `bres` bans). Never while our
    own base is besieged (`bkstate.own_base_siege`): the `defend` filter keeps only Military kinds then."""
    from rules.research import PASSIVE_BUILDING   # local: research imports the build rules
    fb.op('JNull', reg=up, offset='cpend')
    # besieged: the `defend` filter drops the workshop, so the freed slot went to a MilitaryBase (20261218-091121 g1118)
    bks.own_base_siege(fb, b, cx, 1, 'cpend')
    craft = fb.string(PASSIVE_BUILDING)
    iscr = b.call('String.__compare', ks, fb.dyn(craft))
    slots = b.call('ent.Structure.getEmptyOutpostSlots', s)
    cres = _global_map(fb, b, cx, 'cres')      # village -> when a building was demolished for its workshop
    cwv = b.call('haxe.ds.ObjectMap.get', cres, fb.dyn(se))
    fb.op('JNull', reg=cwv, offset='cpfree')
    cwq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cwq, src=cwv)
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
    gk = cx.fn('logic.Upgrades.getKind')
    gkt = [a.value for a in cx.code.types[gk.type.value].definition.args]
    gkn = []
    for t_ in gkt[2:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        gkn.append(r_)
    ku = fb.reg(cx.code.types[gk.type.value].definition.ret.value)
    fb.op('CallN', dst=ku, fun=gk.findex.value, args=[up, craft] + gkn)
    fb.op('JNotNull', reg=ku, offset='cpend')                          # one workshop per village
    ca = cx.fn('logic.Upgrades.checkAddUpgrade')
    cat = [a.value for a in cx.code.types[ca.type.value].definition.args]
    cret = cx.code.types[ca.type.value].definition.ret.value
    rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[cret].definition.constructs]
    dref = fb.reg(cat[2])
    fb.op('Ref', dst=dref, src=b.const('i32', 0))
    cnul = []
    for t_ in cat[3:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        cnul.append(r_)
    rr = fb.reg(cret)
    fb.op('CallN', dst=rr, fun=ca.findex.value, args=[up, craft, dref] + cnul)
    cri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=cri, value=rr)
    _write_names(rnames)
    fb.op('JNotEq', a=cri, b=b.const('i32', rnames.index('VillageUpgradesLimitReached')), offset='cpend')
    ctl = b.field(1, 'aiController')
    fb.op('JNull', reg=ctl, offset='cpend')
    gc = cx.fn('logic.Upgrades.getCost')
    gcn = []
    for t_ in [a.value for a in cx.code.types[gc.type.value].definition.args][2:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        gcn.append(r_)
    cost = fb.reg(cx.code.types[gc.type.value].definition.ret.value)
    fb.op('CallN', dst=cost, fun=gc.findex.value, args=[up, craft] + gcn)
    fb.op('JNull', reg=cost, offset='cpend')
    miss = b.call('logic.ai.AIController.getMissingResources', ctl, cost, fb.dyn(b.const('i32', 3)))
    fb.op('JNull', reg=miss, offset='cpaff')
    fb.op('JSGt', a=b.field(miss, 'length'), b=b.const('i32', 0), offset='cpend')   # not affordable now: keep what stands
    fb.label('cpaff')
    # the victim by the faction's live resource values (`_res_value`: need against target, the stock against its bank; Intel
    # banks up to Cease Fire's price, the reserve the ops brain saves for), against what the workshop is worth now
    from rules.opsbrain.buying import CF_INTEL   # local: the ops rules import the build rules
    kinds = swap_kinds()
    _, wupk = passive_workshop()
    ids_ = [r['id'] for r in game_rows('resource', False)]
    used = sorted({ri for _, pr_, uk_ in kinds for ri, _ in pr_ + uk_} | {ri for ri, _ in wupk})
    rv = {}
    for ri in used:
        rv[ri] = fb.reg(cx.t('f64'))
        _res_value(fb, b, cx, 1, ri, rv[ri], CF_INTEL if ids_[ri] == 'Intel' else None)
    wv = fb.reg(cx.t('f64'))
    _passive_worth(fb, b, cx, wv)
    q = fb.reg(cx.t('f64'))
    for ri, qty in wupk:
        fb.op('Mul', dst=q, a=rv[ri], b=b.const('f64', qty))
        fb.op('Sub', dst=wv, a=wv, b=q)
    best, w = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best, src=b.const('f64', 1e9))  # integral f64 consts go through the i32 pool
    bestk = fb.reg(cx.t('String'))
    fb.op('Null', dst=bestk)
    buid = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=buid, src=b.const('i32', 0))
    for kind, prod, upk in kinds:
        nxt = _uid('pd')
        kr = fb.string(kind)
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[up, kr] + gkn)
        fb.op('JNull', reg=ku, offset=nxt)
        fb.op('Mov', dst=w, src=b.const('f64', 0))
        for ri, amt in prod:
            fb.op('Mul', dst=q, a=rv[ri], b=b.const('f64', amt))
            fb.op('Add', dst=w, a=w, b=q)
        fb.op('Mul', dst=w, a=w, b=b.call('logic.Upgrades.getUpgradeFactor', up, kr))   # a quirk's factor scales the output
        for ri, qty in upk:
            fb.op('Mul', dst=q, a=rv[ri], b=b.const('f64', qty))
            fb.op('Sub', dst=w, a=w, b=q)
        fb.op('JSGte', a=w, b=best, offset=nxt)
        fb.op('Mov', dst=best, src=w)
        fb.op('Mov', dst=bestk, src=kr)
        fb.op('SafeCast', dst=buid, src=fb.get(ku, 'uid'))
        fb.label(nxt)
    fb.op('JNull', reg=bestk, offset='cpend')                              # nothing priced stands here
    fb.op('JSGte', a=best, b=wv, offset='cpend')                           # the workshop is worth no more than it
    rm = cx.fn('logic.Upgrades.removeUpgrade')
    rmt = [a.value for a in cx.code.types[rm.type.value].definition.args]
    rmret = cx.code.types[rm.type.value].definition.ret.value
    rmnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[rmret].definition.constructs]
    inst = fb.reg(rmt[2])
    fb.op('Null', dst=inst)
    rr2, ri2 = fb.reg(rmret), fb.reg(cx.t('i32'))
    fb.op('CallN', dst=rr2, fun=rm.findex.value, args=[up, buid, inst])
    fb.op('EnumIndex', dst=ri2, value=rr2)
    fb.op('JNotEq', a=ri2, b=b.const('i32', rmnames.index('Success')), offset='cpend')
    b.call('haxe.ds.ObjectMap.set', cres, fb.dyn(se), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'cdem', [('f', fb.get(1, 'kind')), ('s', se), ('k', bestk), ('v', best), ('w', wv)])
    fb.op('Mov', dst=why, src=fb.string('swap'))
    fb.op('JAlways', offset='nan')
    fb.label('cpend')


def build_econ_score(cx, helpers, new_ids, inner):
    orig = cx.fn('logic.ai.$HScoring.getBuildingStructureScore')
    ft = cx.code.types[orig.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Call4', dst=res, fun=inner, arg0=0, arg1=1, arg2=2, arg3=3)  # outside the trap
    guard = fb.try_()
    fb.op('JSGte', a=res, b=b.const('f64', -(1 << 30)), offset='real')  # NaN = not buildable: keep it
    fb.op('JAlways', offset='end')
    fb.label('real')
    fb.op('JNull', reg=1, offset='end')
    k = fb.get(0, 'k')
    fb.op('JNull', reg=k, offset='end')
    ks = b.cast(k, 'String')
    so = fb.get(0, 's')
    fb.op('JNull', reg=so, offset='end')
    s = b.cast(so, 'ent.Structure')
    fb.op('JNull', reg=s, offset='end')
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=s)
    v0 = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=v0, src=res)
    why = fb.reg(cx.t('String'))
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    # a stalled pick banned at this village
    up = b.field(s, 'upgrades')
    # Solari carry (rules/solcarry.py): upkeep a pick adds beyond what the persistent net carries (net of its own Spice income) scores NaN (why carry); non-producers pay it
    emit_upkeep_pick(fb, b, cx, helpers, se, ks, v0, res, why, _res_value, set(value_table()))
    _passive_swap(fb, b, cx, helpers, s, se, up, ks, t, why)
    fb.op('JNull', reg=up, offset='noban')
    bu = b.call('haxe.ds.StringMap.get', _sub_map(fb, b, cx, 'bstb', up), ks)
    fb.op('JNull', reg=bu, offset='noban')
    until = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=until, src=bu)
    fb.op('JSGte', a=t, b=until, offset='noban')
    fb.op('Mov', dst=why, src=fb.string('stall'))
    fb.op('JAlways', offset='nan')
    fb.label('noban')
    # a pair refused twice for a full village stays out while the village is full (no empty outpost slot), until its ban ends
    fb.op('JNull', reg=up, offset='nocap')
    fbm = _sub_map(fb, b, cx, 'bstc', up)
    funtil = fb.reg(cx.t('f64'))
    # the pair's own entry counts only while it runs: an expired one (an earlier cycle's) must not hide the village-wide
    # ban (live 20261217-165117: 87 of 92 refusals inside a ban were kinds with such a stale entry)
    banned = b.call('haxe.ds.StringMap.get', fbm, ks)
    fb.op('JNull', reg=banned, offset='fball')
    fb.op('SafeCast', dst=funtil, src=banned)
    fb.op('JSLt', a=t, b=funtil, offset='fbact')
    fb.label('fball')
    banned = b.call('haxe.ds.StringMap.get', fbm, fb.string(FULL_ALL))   # the village-wide ban
    fb.op('JNull', reg=banned, offset='nocap')
    fb.op('SafeCast', dst=funtil, src=banned)
    fb.op('JSGte', a=t, b=funtil, offset='nocap')
    fb.label('fbact')
    fb.op('JSGt', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=b.const('i32', 0), offset='nocap')   # the engine's own full test
    fb.op('Mov', dst=why, src=fb.string('full'))
    fb.op('JAlways', offset='nan')
    fb.label('nocap')
    # the slot a replace demolition freed belongs to the pick it was made for: while BuildingManager.requests holds a
    # request for this structure (`addBuildRequest`, one per structure), any other kind there scores NaN. Otherwise
    # checkBuildings' next pick takes the slot, the request is refused for the full village, and the same replace path
    # demolishes a second building for a request that is never served (doAddBuilding retries it every regularUpdate)
    ctl = b.field(1, 'aiController')
    fb.op('JNull', reg=ctl, offset='noreq')
    bm = b.field(ctl, 'buildingManager')
    fb.op('JNull', reg=bm, offset='noreq')
    reqs = b.cast(b.field(bm, 'requests'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=reqs, offset='noreq')
    ri_ = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ri_, src=b.const('i32', 0))
    b.loop_head('rql')
    fb.op('JSGte', a=ri_, b=b.field(reqs, 'length'), offset='noreq')
    pr = b.call('hl.types.ArrayObj.getDyn', reqs, ri_)
    fb.op('Incr', dst=ri_)
    fb.op('JNull', reg=pr, offset='rql')
    rs = b.cast(fb.get(pr, 's'), 'ent.Structure')
    fb.op('JNotEq', a=rs, b=s, offset='rql')
    rk = b.cast(fb.get(pr, 'k'), 'String')
    fb.op('JNull', reg=rk, offset='rql')
    fb.op('JEq', a=b.call('String.__compare', rk, fb.dyn(ks)), b=b.const('i32', 0), offset='noreq')
    fb.op('Mov', dst=why, src=fb.string('req'))
    fb.op('JAlways', offset='nan')
    fb.label('noreq')
    # a besieged base's Solari and Plascrete go to fighting power first (docs/AI-POLICY.md "Base siege spending"): only a Military-domain
    # building (data: Command Post, Recruitment Office, Airfield, Missile Battery, ...) and the Plascrete factory that pays the Command Post
    # stay in the pick; every other pair scores NaN (why `defend`) until the siege is over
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
    _is(fb, b, ks, FACTION_BUILD, 'fac')
    _is(fb, b, ks, NUKE, 'nuke')
    # passive Hegemony: + `_passive_worth` for every faction (killplan 5df3d8a7: Atreides unlocked the workshop d41, scored
    # it vanilla -2 and first picked it d106; the game ends at 30k Hegemony whatever a faction's route, so the passive
    # 8 / day is worth building for all). `_passive_swap` (top of this function) frees the slot of a full village
    from rules.research import PASSIVE_BUILDING   # local: research imports the build rules
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(PASSIVE_BUILDING))), b=b.const('i32', 0),
          offset='ncraft')
    pw = fb.reg(cx.t('f64'))
    _passive_worth(fb, b, cx, pw)
    fb.op('Add', dst=res, a=res, b=pw)
    fb.op('Mov', dst=why, src=fb.string('passive'))
    _throttle(fb, b, cx, 'pasv', se, 60, 'end')   # its own throttle: `esteer`'s per village is spent by the other pairs
    _log_ev(fb, b, cx, helpers, 'esteer', [('f', fb.get(1, 'kind')), ('s', se), ('k', ks), ('sc', v0), ('why', why),
                                           ('new', res)])
    fb.op('JAlways', offset='end')
    fb.label('ncraft')
    vt = value_table()
    vids = sorted(vt)
    # the village's zone before the jump table (fetched after it, it was never set: per-wind output counted wind 1
    # and weakwater never fired, matches up to 2026-10-24)
    wz = b.call('ent.Entity.get_zone', se)
    for n_, bid in enumerate(vids):
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(bid))), b=b.const('i32', 0), offset=f'vb{n_}')
    fb.op('JAlways', offset='end')
    # the value model: + ECON_K x (output x quirk factor x value - upkeep x value)
    acc, rv, amt, fct = (fb.reg(cx.t('f64')) for _ in range(4))
    for n_, bid in enumerate(vids):
        prod, upk = vt[bid]
        fb.label(f'vb{n_}')
        rids = {game_rows('resource', False)[ri]['id'] for ri, _, _ in prod}
        if rids and rids <= set(RES_GATE):  # only gated outputs, gate closed: vanilla's score unchanged
            for gm in {RES_GATE[r] for r in rids}:
                fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, gm), fb.dyn(1)),
                      offset='end')
        fb.op('Mov', dst=acc, src=b.const('f64', 0))
        fb.op('Mov', dst=fct, src=b.const('f64', 1))
        fb.op('JNull', reg=up, offset=f'vf{n_}')
        fb.op('Mov', dst=fct, src=b.call('logic.Upgrades.getUpgradeFactor', up, ks))
        fb.label(f'vf{n_}')
        for ri, a_, wind in prod:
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
                # a stock that cannot grow past its cap stores only what fits (user rule: the Recruitment Office's +3 Manpower a day
                # at the 300 cap is lost): the day's output counts up to the room left
                cu = _uid('cp')
                croom = fb.reg(cx.t('f64'))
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
        wprod = [(ri, a_) for ri, a_, wind in prod if wind and game_rows('resource', False)[ri]['id'] == 'Water']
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
            best, nmb = _wcache(fb, b, cx, t, ks)
            wmb, wopen = _wvillage(fb, b, cx, s, wz, ks, nmb)
            if sol > 0:
                # weak water (user: Atreides built water on a 2-wind village): output / Solari upkeep < WATER_EFF
                # while net water >= RES_SOFT's floor -> dropped; below the floor any water is welcome; a village next
                # to our main base (wmb) is kept while net water < WATER_NEED (user: build there anyway)
                ww = fb.reg(cx.t('f64'))
                fb.op('JSLt', a=wn, b=b.const('f64', RES_SOFT['Water'][0]), offset=u + 'ok')
                fb.op('Mul', dst=ww, a=wfr, b=b.const('f64', int(wa)) if wa == int(wa) else _ratio(fb, b, wa))
                fb.op('Mul', dst=ww, a=ww, b=fct)
                fb.op('JSGte', a=ww, b=_ratio(fb, b, WATER_EFF * sol), offset=u + 'ok')
                fb.op('JFalse', cond=wmb, offset=u + 'weak')
                fb.op('JSLt', a=wn, b=b.const('f64', WATER_NEED), offset=u + 'ok')
                fb.label(u + 'weak')
                fb.op('Mov', dst=why, src=fb.string('weakwater'))
                fb.op('JAlways', offset='nan')
                fb.label(u + 'ok')
            # wind rank (user: water in the best-wind villages first): while net water < WATER_NEED, + WFIRST_W x q at
            # an open village with the best wind among our open ones, else + WMB_W x q next to our main base;
            # q = 1 below RES_SOFT's floor, fading to 0 at WATER_NEED
            fb.op('Mov', dst=wb, src=b.const('f64', 0))
            fb.op('JFalse', cond=wopen, offset=u + 'rd')
            fb.op('JSGte', a=wn, b=b.const('f64', WATER_NEED), offset=u + 'rd')
            q = fb.reg(cx.t('f64'))
            flo = RES_SOFT['Water'][0]
            fb.op('Sub', dst=q, a=b.const('f64', WATER_NEED), b=wn)
            fb.op('SDiv', dst=q, a=q, b=b.const('f64', WATER_NEED - flo))
            fb.op('JSLte', a=q, b=b.const('f64', 1), offset=u + 'q1')
            fb.op('Mov', dst=q, src=b.const('f64', 1))
            fb.label(u + 'q1')
            fb.op('JSLt', a=wfr, b=best, offset=u + 'mb')
            fb.op('Mul', dst=wb, a=q, b=b.const('f64', WFIRST_W))
            fb.op('JAlways', offset=u + 'rd')
            fb.label(u + 'mb')
            fb.op('JFalse', cond=wmb, offset=u + 'rd')
            fb.op('Mul', dst=wb, a=q, b=b.const('f64', WMB_W))
            fb.label(u + 'rd')
        fb.op('Mul', dst=acc, a=acc, b=_ratio(fb, b, ECON_K))
        fb.op('Add', dst=res, a=res, b=acc)
        if bid == 'WaterExtractor':  # user: always, after the turret / airfield
            fb.op('Add', dst=res, a=res, b=b.const('f64', WX_BONUS))
        fb.op('Mov', dst=why, src=fb.string('value'))
        if wprod:
            fb.op('Add', dst=res, a=res, b=wb)
            mbf = fb.reg(cx.t('f64'))
            fb.op('Mov', dst=mbf, src=b.const('f64', 0))
            fb.op('JFalse', cond=wmb, offset=u + 'lg')
            fb.op('Mov', dst=mbf, src=b.const('f64', 1))
            fb.label(u + 'lg')
            _throttle(fb, b, cx, 'wrank', se, 60, 'log')
            _log_ev(fb, b, cx, helpers, 'wrank', [('f', fb.get(1, 'kind')), ('s', se), ('k', ks), ('w', wfr),
                                                  ('best', best), ('mb', mbf), ('wat', wn), ('sc', v0), ('b', wb),
                                                  ('new', res)])
        fb.op('JAlways', offset='log')
    fb.label('nuke')
    fb.op('Mov', dst=why, src=fb.string('nuke'))
    fb.op('JAlways', offset='nan')
    fb.label('fac')
    fb.op('JNull', reg=up, offset='end')
    fb.op('JFalse', cond=_can_add(fb, b, cx, up, ks), offset='end')  # full (a demolition) or not possible: vanilla's
    # Office of Order (user: Harkonnen's economy core, it oppresses its village for free: +100% production): a spice
    # or special village + 2 x FACTION_W; elsewhere + FACTION_W while our net Solari rate is positive (high upkeep)
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('OppressionHeadquarter'))), b=b.const('i32', 0),
          offset='fbmb')
    oz = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=oz, offset='end')
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', oz), offset='ofbig')
    oaw = fb.get(oz, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=oaw, offset='ofsol')
    oawf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=oawf, src=oaw)
    fb.op('JSGte', a=oawf, b=b.const('f64', 20), offset='ofbig')
    fb.label('ofsol')
    fb.op('JSLte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_SOLARI)), b=b.const('f64', 0),
          offset='end')
    fb.op('JAlways', offset='fadd')
    fb.label('ofbig')
    fb.op('Add', dst=res, a=res, b=b.const('f64', FACTION_W))
    # Black Market Branch: from BMB_HQS Underworld HQs
    fb.label('fbmb')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_BlackMarketBranch'))),
          b=b.const('i32', 0), offset='fadd')
    hn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=hn, src=b.const('i32', 0))
    hss = b.cast(fb.get(1, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=hss, offset='end')
    hi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=hi, src=b.const('i32', 0))
    b.loop_head('hq')
    fb.op('JSGte', a=hi, b=b.field(hss, 'length'), offset='hqd')
    hs = b.cast(b.call('hl.types.ArrayObj.getDyn', hss, hi), 'ent.Entity')
    fb.op('Incr', dst=hi)
    fb.op('JNull', reg=hs, offset='hq')
    hk = fb.get(hs, 'kind')
    fb.op('JNull', reg=hk, offset='hq')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(hk, 'String'), fb.dyn(fb.string('UWHeadquarters'))),
          b=b.const('i32', 0), offset='hq')
    fb.op('Incr', dst=hn)
    fb.op('JAlways', offset='hq')
    fb.label('hqd')
    fb.op('JSLt', a=hn, b=b.const('i32', BMB_HQS), offset='end')
    fb.label('fadd')
    fb.op('Add', dst=res, a=res, b=b.const('f64', FACTION_W))
    fb.op('Mov', dst=why, src=fb.string('faction'))
    fb.op('JAlways', offset='log')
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
    sv = b.call('haxe.ds.StringMap.get', stm, 1)
    fb.op('JNull', reg=sv, offset='cnew')
    since, el = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=since, src=sv)
    fb.op('Sub', dst=el, a=t, b=since)
    fb.op('JSGt', a=el, b=b.const('f64', FULL_BAN), offset='cnew')   # an old first refusal does not count
    q0 = fb.reg(cx.t('f64'))
    fb.op('Add', dst=q0, a=t, b=b.const('f64', FULL_BAN))
    b.call('haxe.ds.StringMap.set', sc, 1, fb.dyn(q0))
    b.call('haxe.ds.StringMap.set', sc, fb.string(FULL_ALL), fb.dyn(q0))   # ... and every other kind there
    b.call('haxe.ds.StringMap.remove', stm, 1)
    _log_ev(fb, b, cx, helpers, 'bstall', [('f', fb.get(fac, 'kind')), ('s', se), ('k', 1), ('r', rf), ('for', el)])
    fb.op('JAlways', offset='end')
    fb.label('cnew')
    b.call('haxe.ds.StringMap.set', stm, 1, fb.dyn(t))
    fb.op('JAlways', offset='end')
    fb.label('tstall')
    # any other refusal: this kind's own streak (per village and kind: picks that alternate between two kinds must
    # each keep their history, one record per village was reset by every switch and never reached the limit)
    rm, lm = (_sub_map(fb, b, cx, n_, 0) for n_ in ('bstk', 'bstl'))
    sv = b.call('haxe.ds.StringMap.get', rm, 1)
    fb.op('JNull', reg=sv, offset='new')
    lv = b.call('haxe.ds.StringMap.get', lm, 1)
    fb.op('JNull', reg=lv, offset='new')
    since, el, lim, gp = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('SafeCast', dst=gp, src=lv)
    fb.op('Sub', dst=gp, a=t, b=gp)
    b.call('haxe.ds.StringMap.set', lm, 1, fb.dyn(t))   # the pair's last refusal, read above
    fb.op('JSGt', a=gp, b=b.const('f64', BSTALL_GAP), offset='new')   # a gap: not the same stall, it starts over
    fb.op('SafeCast', dst=since, src=sv)
    fb.op('Sub', dst=el, a=t, b=since)
    fb.op('Mov', dst=lim, src=b.const('f64', BSTALL_T))
    fb.op('JNotEq', a=ri, b=b.const('i32', rnames.index('MissingResources')), offset='lim')
    fb.op('Mov', dst=lim, src=b.const('f64', BSTALL_RES_T))
    fb.label('lim')
    fb.op('JSLt', a=el, b=lim, offset='end')
    # stalled: banned at this village for BSTALL_BAN, the record restarts
    q = fb.reg(cx.t('f64'))
    fb.op('Add', dst=q, a=t, b=b.const('f64', BSTALL_BAN))
    b.call('haxe.ds.StringMap.set', _sub_map(fb, b, cx, 'bstb', 0), 1, fb.dyn(q))
    b.call('haxe.ds.StringMap.remove', rm, 1)
    from rules.solcarry import solari_carry   # local: the structural Solari net the reserve's reach test divides by (`sn`)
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
    """`rdem`'s first half: the last getBuildingStructureScore call of checkBuildings (the replace path's minimum loop)
    keeps the lowest score and its kind per village (maps `bdsc`, `bdkn`; `bpick` clears them)."""
    sc = cx.fn('logic.ai.$HScoring.getBuildingStructureScore')
    cb = cx.fn('logic.ai.BuildingManager.checkBuildings')
    sites = [op for op in cb.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == sc.findex.value]
    if not sites:
        raise ValueError('rdem: no getBuildingStructureScore call in checkBuildings')
    ft = cx.code.types[sc.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=sc.type.value)
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Call4', dst=res, fun=sc.findex.value, arg0=0, arg1=1, arg2=2, arg3=3)  # vanilla, outside the trap
    guard = fb.try_()
    so = fb.get(0, 's')
    fb.op('JNull', reg=so, offset='end')
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=b.cast(so, 'ent.Structure'))
    fb.op('JNull', reg=se, offset='end')
    k = fb.get(0, 'k')
    fb.op('JNull', reg=k, offset='end')
    ks = b.cast(k, 'String')
    msc = _global_map(fb, b, cx, 'bdsc')
    cur = b.call('haxe.ds.ObjectMap.get', msc, fb.dyn(se))
    fb.op('JNull', reg=cur, offset='keep')
    cf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cf, src=cur)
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
    """`rdem` (observer only): vanilla's replace demolition. After a VillageUpgradesLimitReached refusal checkBuildings
    scores every scored pair of the village whose kind it already holds (not the pick, not a masterpiece) and, when that
    vanilla score is strictly below the pick's (no margin), removes the lowest with `removeUpgrade(uid, null)` and queues
    the pick (decompiled 2026-12-17, REVERSING). The removeUpgrade call there is wrapped: one row per demolition: f, s,
    k the demolished kind, sc% its score, pk the pick, ps% its score, sl the village's empty outpost slots before the
    call. The lowest score comes from `build_rdem_min`, the pick from `bpick` (rules/build.py)."""
    rm = cx.fn('logic.Upgrades.removeUpgrade')
    cb = cx.fn('logic.ai.BuildingManager.checkBuildings')
    tid = rm.findex.value
    rsites = [op for op in cb.ops if op.op.startswith('Call') and op.df.get('fun') is not None
              and op.df['fun'].value == tid]
    if len(rsites) != 1:
        raise ValueError(f'rdem: {len(rsites)} removeUpgrade sites in checkBuildings')
    build_rdem_min(cx, new_ids)
    rt = [a.value for a in cx.code.types[rm.type.value].definition.args]
    rret = cx.code.types[rm.type.value].definition.ret.value
    fb = FB(cx, rt, rret, fun_type=rm.type.value)
    b = B(fb)
    slf = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=slf, src=b.const('f64', -1))
    gs = cx.fn('logic.Upgrades.get_structure')
    st = fb.reg(cx.code.types[gs.type.value].definition.ret.value)
    fb.op('Null', dst=st)
    g0 = fb.try_()   # the slot read runs before vanilla: trapped, so a throw here never skips the demolition
    fb.op('Mov', dst=st, src=b.call('logic.Upgrades.get_structure', 0))
    fb.op('JNull', reg=st, offset='go')
    fb.op('ToSFloat', dst=slf, src=b.call('ent.Structure.getEmptyOutpostSlots', st))
    fb.label('go')
    fb.end_try(g0)
    r = fb.reg(rret)
    fb.op('CallN', dst=r, fun=rm.findex.value, args=list(range(len(rt))))  # vanilla, outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=st, offset='end')
    fac = b.call('logic.Upgrades.get_factionOwner', 0)
    fb.op('JNull', reg=fac, offset='end')
    vk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bdkn'), fb.dyn(st))
    fb.op('JNull', reg=vk, offset='end')
    vs = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bdsc'), fb.dyn(st))
    fb.op('JNull', reg=vs, offset='end')
    pk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bdpk'), fb.dyn(st))
    fb.op('JNull', reg=pk, offset='end')
    ps = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bdps'), fb.dyn(st))
    fb.op('JNull', reg=ps, offset='end')
    vsf, psf = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=vsf, src=vs)
    fb.op('SafeCast', dst=psf, src=ps)
    _log_ev(fb, b, cx, helpers, 'rdem', [('f', fb.get(fac, 'kind')), ('s', st), ('k', b.cast(vk, 'String')),
                                         ('sc%', vsf), ('pk', b.cast(pk, 'String')), ('ps%', psf), ('sl', slf)])
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=r)
    w2 = fb.build()
    new_ids.add(w2)
    rsites[0].df['fun'].value = w2
    return {'rdem': 1}


def build_build_start(cx, helpers, new_ids):
    """`bstart` (observer only): vanilla `Upgrades.doAddUpgrade(uid, k, district, pos, invested)` is the one place a
    construction really begins (the pick was accepted and paid; `bres` logs only refusals, `wrank` / `esteer` only
    scores). Wrapper: vanilla first, then one row per start (f the owner, s the structure, k the kind, d the district
    slot). Every faction, the vanilla ones too. The completion is `bdone` (`build_build_done`)."""
    orig = cx.fn('logic.Upgrades.doAddUpgrade')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    tid = orig.findex.value
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('CallN', dst=res, fun=tid, args=list(range(len(args))))  # vanilla, outside the trap
    guard = fb.try_()
    st = b.call('logic.Upgrades.get_structure', 0)
    fb.op('JNull', reg=st, offset='end')
    fac = b.call('logic.Upgrades.get_factionOwner', 0)
    _log_ev(fb, b, cx, helpers, 'bstart', [('f', fb.get(fac, 'kind')), ('s', st), ('k', 2), ('d', 3)])
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    from inject import _sites   # local: inject imports the rules
    n = 0
    for refs in _sites(cx.code, tid, new_ids).values():
        for ref in refs:
            ref.value = w
            n += 1
    if not n:
        raise ValueError('bstart: no direct call site of Upgrades.doAddUpgrade')
    return {'bstart': n}


def build_build_done(cx, helpers, new_ids):
    """`bdone` (observer only): a building became active. `BaseBuilding.updateStatus` calls the virtual
    `onFinishConstruction` only when the status leaves 3 (under construction) or -1 and the building is then working,
    so the call is both completion and activation (a building that finishes into status 2, conditions not met, is
    silent until it is working and then still silent: only 3 / -1 -> working calls it). Overrides: `Building` and
    `Refinery`, each calls `super.onFinishConstruction()` first (a direct call), so one wrapper of
    `BaseBuilding.onFinishConstruction` covers all three when both its proto entry and the super call sites point at
    it (`rules/build.py redirect_all`); a second wrapper on an override would log twice. Wrapper: vanilla first, then
    one row (f the owner, s the structure, k the building kind). Joins `bstart` on (s, k); upkeep and output are read
    offline from the `snap` net rates around it (tools/econjoin.py)."""
    orig = cx.fn('ent.BaseBuilding.onFinishConstruction')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    tid = orig.findex.value
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Call1', dst=res, fun=tid, arg0=0)  # vanilla, outside the trap
    guard = fb.try_()
    fac = b.call('ent.BaseBuilding.get_owner', 0)
    fb.op('JNull', reg=fac, offset='end')
    st = b.field(0, 'structure')
    fb.op('JNull', reg=st, offset='end')
    _log_ev(fb, b, cx, helpers, 'bdone', [('f', fb.get(fac, 'kind')), ('s', st), ('k', b.field(0, 'kind'))])
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return {'bdone': redirect_all(cx, tid, w, new_ids, 'bdone')}


def build_heg_add(cx, helpers, new_ids):
    """`hadd` (observer only): a discrete Hegemony payment. `HegemonyData.addValue(k, v, newCount)` is the one place a
    one-off source is added (`add(k)` = addValue(k, getValue(k)), the Spice Contract `ImperialTaxPaid` = 1000 x (1 +
    Research Center 0.2), events, votes, Landsraad `TerritoryContest` 500, kills). `Faction.updateResource` also calls it
    every tick for the accumulating sources (craft workshops ...): that call site is NOT redirected (no per-tick cost, and
    no row for a passive source, `vheg p` has it). Level sources (villages, special regions, buildings, developments) are
    set by `setProd`, not added: they stay in the ledger residual. Wrapper: vanilla first, then `hadd` (f the faction,
    src the source id, v% the amount x100). Joined with `vheg` by tools/econjoin.py `heg`."""
    orig = cx.fn('ent.HegemonyData.addValue')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    tid = orig.findex.value
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Call4', dst=res, fun=tid, arg0=0, arg1=1, arg2=2, arg3=3)  # vanilla, outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    fac = b.field(0, 'faction')
    fb.op('JNull', reg=fac, offset='end')
    _log_ev(fb, b, cx, helpers, 'hadd', [('f', fb.get(fac, 'kind')), ('src', 1), ('v%', 2)])
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    from inject import _sites   # local: inject imports the rules
    n = 0
    for caller, refs in _sites(cx.code, tid, new_ids).items():
        if caller == 'ent.Faction.updateResource':
            continue
        for ref in refs:
            ref.value = w
            n += 1
    if not n:
        raise ValueError('hadd: no call site of HegemonyData.addValue outside updateResource')
    return {'hadd': n}


def _sub_map(fb, b, cx, name, key):
    """StringMap stored under `key` in global ObjectMap `name` (created on first use)."""
    gm = _global_map(fb, b, cx, name)
    sm = fb.reg(cx.t('haxe.ds.StringMap'))
    u = _uid('sm')
    got = b.call('haxe.ds.ObjectMap.get', gm, fb.dyn(key))
    fb.op('JNull', reg=got, offset=u)
    fb.op('SafeCast', dst=sm, src=got)
    fb.op('JNotNull', reg=sm, offset=u + 'd')
    fb.label(u)
    fb.op('New', dst=sm)
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=cx.fn('haxe.ds.$StringMap.__constructor__').findex.value, arg0=sm)
    b.call('haxe.ds.ObjectMap.set', gm, fb.dyn(key), fb.dyn(sm))
    fb.label(u + 'd')
    return sm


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
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    sv = b.call('haxe.ds.StringMap.get', sm, 1)
    fb.op('JNotNull', reg=sv, offset='have')
    b.call('haxe.ds.StringMap.set', sm, 1, fb.dyn(t))
    fb.op('Mov', dst=r, src=one)
    fb.op('JAlways', offset='end')
    fb.label('have')
    since = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=since, src=sv)
    fb.op('Sub', dst=since, a=t, b=since)
    fb.op('JSGte', a=since, b=b.const('f64', DEMO_HOLD), offset='go')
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
    t, v, avg, t0, k = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('ToSFloat', dst=v, src=r)
    fb.op('Mov', dst=avg, src=v)  # first reading: as vanilla
    av = b.call('haxe.ds.StringMap.get', ma, 1)
    tv = b.call('haxe.ds.StringMap.get', mt, 1)
    fb.op('JNull', reg=av, offset='put')
    fb.op('JNull', reg=tv, offset='put')
    fb.op('SafeCast', dst=avg, src=av)
    fb.op('SafeCast', dst=t0, src=tv)
    # avg += (v - avg) x min(1, dt / GOAL_TAU)
    fb.op('Sub', dst=k, a=t, b=t0)
    fb.op('SDiv', dst=k, a=k, b=b.const('f64', GOAL_TAU))
    fb.op('JSLte', a=k, b=b.const('f64', 1), offset='kk')
    fb.op('Mov', dst=k, src=b.const('f64', 1))
    fb.label('kk')
    fb.op('JSGte', a=k, b=b.const('f64', 0), offset='kp')
    fb.op('Mov', dst=k, src=b.const('f64', 0))
    fb.label('kp')
    d = fb.reg(cx.t('f64'))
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
