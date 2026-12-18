"""Research requests (docs/AI-POLICY.md "Research requests"; docs/REVERSING.md "Faction development tree").

Vanilla (`AIController.startDevelopment`, only when its own `researchQueue` is empty) scores every unresearched
development with `HScoring.developments`, picks among the best few by weight and queues the pick's `requires` chain.
`rsteer` wraps that one call (the doctrine gear-pick pattern: vanilla runs first, the wrapper edits its score map).
Any rule can ask for an outcome through ONE request API; the next pick serves every live request that one chain can
satisfy. A chain vanilla already queued is never touched (the wrapper does not run while the queue holds items, and it
only adds to a score).

Request = (owner, key, priority, deadline), posted by `post_research_request` from the owner's own tick and withdrawn
by `withdraw_research_request`; an owner that stops posting lapses after RR_TTL s. One live request per owner (a new post
replaces the owner's old one). Owners and keys are compile-time lists here (`OWNERS`, `KEYS`): a new owner adds its name,
a new key its `Key`. A key is typed:
- `Key('effect', attribute id[, resource])`: any development that grants the attribute (resolved on the faction's EFFECTIVE
  tree: a replacement that lacks the effect, e.g. Atreides' Proud Liberator for Siege Incentives, is not a source; why
  `tree`); with a resource only an attribute on that resource counts (Fremen's Freedom Fighters carry the same
  per-village attribute as Lay of the Land, but on Solari);
  once any source is researched the effect counts as had (why `have`: bonuses are never stacked from a second source);
- `Key('unlock', building id)`: any development that unlocks the building (`Unlock_TBuilding`, resolved on the faction's
  effective tree like an effect: Harkonnen's Symbols of Authority replaces Wonders of the Desert as the Crafts Workshop
  source, its replaced Valuable Trinkets no longer unlocks it); a source researched counts as had;
- `Key('dev', development id)`: a tree slot (the original id); a faction that replaces it researches its replacement.
priority 1-100 (higher wins; RR_P_*); deadline = absolute game second by which the development must be done (0: none).

Effective tree (`candidates`): per faction the original rows, each slot replaced by the faction's row (data
`development.faction` / `replaces`). The prerequisites are the ORIGINAL row's `requires`, each mapped to the faction's
replacement (decompiled `Developments.getTreeItem` / `isBasicUnlocked` read `Data.development.byId[original].requires`
then `getValidDevelopmentKind`; a replacement's own `requires` column, Vernius', is not read).
Chain time (decompiled `Developments.getDevelopmentDuration`): days = cost / speed, speed = the faction's net Knowledge
per day x bonuses; the chain is researched one at a time, each later item costs growth = Development_ScalePerStep ^
Development_StepsPerTier[tier] more (`candidates` growth): T = sum duration_i x (1 - progress_i) x prod(growth_j, j < i)
over the unresearched items at today's speed (progress from `getDevProgress`); a speed of 0 reads why `nospeed`. A
request with a deadline is feasible when T x DAY fits before it, else why `late`.

The pick: among live requests that are feasible, the highest priority (an earlier owner on a tie); RR_W is added to its
target's score, so vanilla's loop queues the target and its prerequisites. Requests whose target lies in the picked chain
are served by it too (`req` mask), the others stay live for the next pick. A withdrawn or lapsed request leaves the
rest unchanged. Research costs Knowledge speed only (no Authority, Solari or Influence): `startDevelopment` runs from
`checkAlerts` per alert and reads no AI reservation, so an Annex waiting for Authority holds nothing here.

The defend owner (`_defend_request`) asks for the Command Post's unlock while the faction's own base is besieged or hostile
armies stand at its door, at RR_P_DEFEND (the scale's 100, over every other owner).

The cap owner (`_cap_request`) asks for more Command Points while the faction's free CP are below CP_SHORT (its army is at
its cap): the Command Post unlock slot at RR_P_CAP, then with it had the Military T3 +10 CP slot at RR_P_CAP2 (govlead
065454 / killplan 061533: cp 40 for most of the match with Manpower and Solari idle; vanilla weighs the slots for the Military
AI type only). It adds to the defend owner, which stays the siege's (e2cc238).

The reach owner (`_reach_request`) asks for a water source (`Key('effect', TRes_Prod_Flat, Water)`: Desert Trekkers / Army
Logistics, +10 water a day, one level-1 military slot) at RR_P_REACH, over the expansion request's, while the faction is held
back by its reach (rules/reachwater.py: its last launch ended NotEnoughArmies / ArmyNotStrongEnough and the max supply it lacked for a failed walk is within
REACH_NEED_MS). While the lack is read it keeps asking down REACH_ORDER (`_ladder_key`): the Military T1 source, then Local Dialect Studies' water per
village (Smugglers: Criminal Past's per-HQ water); research has no other water source (data scan of every development attribute on Water), so the later
levers are buildings (Dew Collector, Recycling Vats: rules/build.py) and the UHQ water extension (rules/uhq.py). Max supply is the faction's base + attribute x net water, so every walk off our land costs more of it the lower the
water is (killplan 20261218-091121: Fremen 5.3 water / day g1000-2460, 10-17 Annex candidates dropped as unreachable every 60 s,
au 500, no Annex g372-g2533; the grow owner's picks (Outpost Logistics, Call to Arms, Support Structures, Water Sellers
Contacts, High Command, then Sky Gazing) came first, Desert Trekkers at g2198-2504, and the next Annex order 29 s later). Vanilla weighs
Desert Trekkers for the Military AI type only (data aiWeights 20).

The base-kill campaign is the first owner: while its plan level is 2 (intervene) and the leader is another faction, it
requests the development that grants Unit_DamageVsMainBases_ARatio (Siege Incentives) at the leader's REAL finish minus
the faction's kill days (rules/victory.py `VK_RAW`) / gain (gain 1 + the attribute), RR_P_CAMPAIGN; at any other level it withdraws.

The passive owner asks for the development that unlocks the Crafts Workshop (`PASSIVE_BUILDING`; the data names the
source per faction: Valuable Trinkets, Harkonnen's Symbols of Authority behind Instill Fear and Monitoring Networks) from
the first pick on, at RR_P_PASSIVE (under the campaign, reach and expansion requests, over the cap owners': workshops yield
Hegemony without Authority, 8 a day each; Atreides' HighCommand ran g1721-2522 ahead of its unlock, killplan 20261218-140258), no deadline (killplan 590cda3d: Harkonnen researched Symbols of Authority only from g4559,
`vheg` `p` 0 all game, flat 21-23k g3300-5100, while Fremen's workshops gave `p` 1140-1368).

Log `rsteer` once per pick change per faction (f, why, pick, req, n, eta%, dl%): why none / tree / have / nospeed / late /
pick, pick the development id raised ('-' none), req the served owners' bit mask (OWNERS order, bit 1 first), n the
unresearched chain items left of the pick, eta% its chain time T in days x100, dl% the days left to the deadline x100
(0: none). Fails safe: vanilla's score map is returned unchanged from a trap.

The grow owner (expansion research) asks from the first pick on, with no deadline and no victory-response gate, for the
faction's own next expansion source (`_grow_key`, order GROW_ORDER: Local Dialect Studies, Lay of the Land, Outpost
Logistics, Atreides' Embrace Culture), the first not yet had; a faction with none of them reads why `tree`. Why it is
unconditional (govlead 065454, killplan 5df3d8a7): every `vplan` plan was `none` all game, so the old route / passive
owners (victory response + a deadline of half the real finish ETA) never posted: Lay of the Land came d136-171 or never,
Local Dialect Studies behind the CHOAM chain, Outpost Logistics only for Fremen / Harkonnen. Annex is Authority-bound for
every faction and each village is +600 Hegemony and +0.5 Knowledge a day, so the savings pay from the first village.
`rdev` (observer, every faction): the engine's own research start / completion (`build_research_start` / `_done`), with the
last pick (maps `rrpk` / `rrsv`, written at every pick call, not only on a change); see docs/TESTBED.md. `rdev` act `cut`
(`build_research_cut`): a rival's patent interrupted the faction's research or queue."""
from collections import namedtuple

from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules.bkstate import DAY, REAL_ETA, ROUTE_NAME, V_RESP, own_base_siege, plan_level_below
from rules.common import _age, _global_map, _log_ev, _map_val, _ratio, _state, _uid
from rules.armyclaims import _bk_target
from rules.build import redirect_all
from rules.dipobs import _call_orig, _shell
from rules.reachwater import reach_want
from rules.denwait import clear_reach_eta, post_reach_eta
from rules.doctrine import _is_fac
from rules.game_data import game_rows
from rules.victory import VK_RAW
from rules.vgate import gate_site

BONUS = 'Unit_DamageVsMainBases_ARatio'
Key = namedtuple('Key', 'kind ref res', defaults=(None,))
ANNEX_COST = 'Outpost_NumberCost_MRatio'   # Outpost Logistics: the owned-village term of every Annex cost x0.7
ANNEX_ALL = 'Faction_Outpost_Cost_MRatio'   # Local Dialect Studies (T0, not replaced for Atreides): every Annex cost x0.85
ANNEX_PEACE = 'Outpost_PeacefulAnnex_TRes_Cost_MRatio'   # Atreides' Embrace Culture (replaces Outpost Logistics): PeacefullyAnnex x0.8
PASSIVE_BUILDING = 'CraftsWorkshop'   # the passive-Hegemony building (GENERAL: 8 / day each, special regions only)
COMMAND_POST = 'Main_Command'   # the Command Post: +10 CP (data `building` Main_Command), unlocked by the Military T1 development (+5 CP)
WATER_SRC = 'TRes_Prod_Flat'   # Desert Trekkers / Army Logistics (Fremen, Military T1) and the faction replacements: +10 Water a day (Smugglers' Guerrilla Tactics +15)
WATER_VILLAGE = 'Outpost_TResProd_PerVillageOwned_Flat'   # Local Dialect Studies (Expansion T0): +1 Water per owned village (not Smugglers: Criminal Past replaces it)
WATER_UHQ = 'UH_TRes_Flat'   # Smugglers' Criminal Past (Expansion T0, replaces Local Dialect Studies): +0.5 Water per Underworld HQ
KNOW = 'TRes_ProdPerVillageOwned_Flat'   # Lay of the Land: +0.5 Knowledge per owned village (Fremen's Freedom Fighters: Solari)
KEYS = (Key('effect', BONUS), Key('effect', ANNEX_COST), Key('effect', ANNEX_ALL), Key('effect', ANNEX_PEACE),
        Key('unlock', PASSIVE_BUILDING), Key('unlock', COMMAND_POST),
        Key('effect', KNOW, 'Knowledge'), Key('dev', 'HighCommand'), Key('effect', WATER_SRC, 'Water'),
        Key('dev', 'AegisoftheUnderworld'),
        Key('effect', WATER_VILLAGE, 'Water'), Key('effect', WATER_UHQ, 'Water'))   # every key a request may carry (index = the stored key id)
GROW_ORDER = (2, 6, 1, 3)   # the grow owner's keys in the order it asks for them (cheapest tier first, Knowledge before the owned-village Annex term); see `_grow_key`
GROW_EXTRA = {'Smugglers': (8, 9)}   # per faction, after GROW_ORDER: Smugglers' water source (Guerrilla Tactics +15: its walks are paid from water, Annex and Pillage alike) and Illicit Methods (key 9, the `dev` slot of Outpost Logistics: Pillaged +100% x 0, +1 Arrakis agent slot = Authority)
OWNERS = ('campaign', 'grow', 'passive', 'defend', 'cap', 'reach')   # every owner (bit 1 << index in the `req` mask)
CAMPAIGN, GROW, PASSIVE, DEFEND, CAP, REACH = OWNERS
REACH_KEY = KEYS.index(Key('effect', WATER_SRC, 'Water'))   # the reach owner's first key: the Military T1 water source
REACH_ORDER = (REACH_KEY, KEYS.index(Key('effect', WATER_VILLAGE, 'Water')), KEYS.index(Key('effect', WATER_UHQ, 'Water')))   # the reach owner's keys in the order it asks for them (`_ladder_key`): the biggest source first (+10 / +15 for ~300 s of research), then the T0 per-village and per-HQ ones (+1 per village, +0.5 per HQ for ~140 s)
CAP_STAGES = (5, 7)   # the cap owner's keys in order: the Command Post unlock (Military T1: +5 CP, the building's +10), then Military Propaganda's slot (HighCommand: +10 CP)
RR_PICK, RR_SERVED = 'rrpk', 'rrsv'   # maps faction -> its last pick (String, '-' none) / served-owner mask (f64): the `rdev` rows read them
WHY = ('none', 'tree', 'have', 'nospeed', 'late', 'pick')   # the code of a pick state: the highest reached wins


# ---- the effective tree (data only)

def _const(cid):
    return next(r for r in game_rows('constant', False) if r['id'] == cid)


def _tree():
    """(rows by id, {faction: {original id: its replacement id}}) of the effective development data."""
    rows = {r['id']: r for r in game_rows('development', False)}
    repl = {}
    for r in rows.values():
        if r.get('faction') and r.get('replaces'):
            repl.setdefault(r['faction'], {})[r['replaces']] = r['id']
    return rows, repl


def factions():
    """The playable factions: each has its own development rows."""
    return sorted(_tree()[1])


def _grants(row, ref, res=None):
    return any(a.get('ref') == ref and isinstance(a.get('val'), (int, float)) and a['val'] > 0
               and (res is None or (a.get('target') or {}).get('resource') == res)
               for a in row.get('attributes', []))


def _unlocks(row, building):
    return any(a.get('ref') == 'Unlock_TBuilding' and (a.get('target') or {}).get('building') == building
               for a in row.get('attributes', []))


def effect_gain(ref):
    """1 + the largest value the effect has in any development row (the damage factor of Siege Incentives: 1.5)."""
    rows, _ = _tree()
    vals = [a['val'] for r in rows.values() for a in r.get('attributes', [])
            if a.get('ref') == ref and isinstance(a.get('val'), (int, float)) and a['val'] > 0]
    if not vals:
        raise ValueError(f'research: no development grants {ref}')
    return 1 + max(vals)


def candidates(fac, key):
    """[(target development id, chain)] of faction `fac` for `key`; chain = [(id, growth)] root first, ending in the
    target, ids as the faction researches them. Empty when the faction's tree has no source (Atreides: Siege Incentives
    is replaced by Proud Liberator, which has no main-base damage)."""
    rows, repl = _tree()
    rp = repl[fac]
    scale = _const('Development_ScalePerStep')['value']
    steps = [v['val'] for v in _const('Development_StepsPerTier')['values']]
    if key.kind == 'effect':
        slots = [s for s, r in rows.items() if not r.get('faction') and _grants(rows[rp.get(s, s)], key.ref, key.res)]
    elif key.kind == 'unlock':
        slots = [s for s, r in rows.items() if not r.get('faction') and _unlocks(rows[rp.get(s, s)], key.ref)]
    elif key.kind == 'dev':
        slots = [rows[key.ref].get('replaces') or key.ref]
    else:
        raise ValueError(f'research: unknown key kind {key.kind!r}')
    out = []
    for slot in slots:
        ids, x = [], slot
        while x:
            ids.append(rp.get(x, x))
            x = rows[x].get('requires')
        out.append((ids[0], [(i, scale ** steps[rows[i]['tier']]) for i in reversed(ids)]))
    return out


def plan(fac):
    """[(key index, target id, chain)] over all KEYS for faction `fac`."""
    return [(k, t, ch) for k, key in enumerate(KEYS) for t, ch in candidates(fac, key)]


def _check():
    if not 0 < len(OWNERS) <= RR_MAX_OWNERS:
        raise ValueError(f'research: {len(OWNERS)} owners, at most {RR_MAX_OWNERS}')
    for key in KEYS:
        if not any(candidates(f, key) for f in factions()):
            raise ValueError(f'research: key {key} has no development in any faction tree')


# ---- the request API (emitters: inline code of the calling rule)

def _rr(field, owner):
    return f'rr{field}_{owner}'   # map: faction -> k key index / p priority / d deadline / t time posted (f64)


def post_research_request(fb, b, cx, fac, owner, key, pri, dl, now):
    """Emit: owner `owner` asks faction register `fac` for `key` (a KEYS entry) at priority register `pri` (f64), done by
    absolute game second register `dl` (f64; None or 0: no deadline). `now` is the game time register. Replaces the
    owner's earlier request."""
    if key not in KEYS or owner not in OWNERS:
        raise ValueError(f'research request: {owner!r} / {key} is not in OWNERS / KEYS (rules/research.py)')
    _post_key_reg(fb, b, cx, fac, owner, b.const('f64', KEYS.index(key)), pri, dl, now)


def _post_key_reg(fb, b, cx, fac, owner, kreg, pri, dl, now):
    """post_research_request with the key's KEYS index in f64 register `kreg` (one post serves a ladder of keys)."""
    for field, reg in (('k', kreg), ('p', pri), ('d', dl if dl is not None else b.const('f64', 0)), ('t', now)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, _rr(field, owner)), fb.dyn(fac), fb.dyn(reg))


def withdraw_research_request(fb, b, cx, fac, owner):
    """Emit: owner `owner` has no request for faction register `fac` any more."""
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, _rr('t', owner)), fb.dyn(fac))


def _load_owner(fb, b, cx, fac, now, owner):
    """(live, k, p, d) registers: owner's request for `fac` when it was posted within RR_TTL s."""
    live = fb.reg(cx.t('bool'))
    k, p, d = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Bool', dst=live, value=False)
    for r in (k, p, d):
        fb.op('Mov', dst=r, src=b.const('f64', 0))
    skip = _uid('rro')
    age = _age(fb, b, cx, _global_map(fb, b, cx, _rr('t', owner)), fac, now, skip)
    fb.op('JSGt', a=age, b=b.const('f64', RR_TTL), offset=skip)
    for field, reg in (('k', k), ('p', p), ('d', d)):
        _map_val(fb, b, cx, _global_map(fb, b, cx, _rr(field, owner)), fac, skip, reg)
    fb.op('Bool', dst=live, value=True)
    fb.label(skip)
    return live, k, p, d


def route_objective(fb, b, cx, fac, no):
    """Jump to `no` unless faction register `fac` grows its own Hegemony route: it has a victory response (rules/victory.py
    `vobj`: lead, accelerate, or a coalition member's intervene / disrupt / deny; only `none` is out) and the route of its
    own real finish (`bkrt`, per faction) is heg. A member's armies serve the base attack through the campaign claim
    (priority above every Annex and Annex focus order, the Annex orders' own priority under RR_P_CAMPAIGN), so its Hegemony keeps growing
    with what the attack leaves free (killplan 590cda3d: Harkonnen 21-23k flat g3300-5100 under intervene while Fremen
    won at 30k). The predicate of the Annex focus (rules/annex/focus.py) and the Crafts Workshop build bonus
    (rules/econ.py); the research requests no longer read it (they are unconditional, module doc)."""
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_RESP), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=no)
    resp = b.cast(rv, 'String')
    yes = _uid('rtl')
    for lit in ('lead', 'accelerate', 'intervene', 'disrupt', 'deny'):
        fb.op('JEq', a=b.call('String.__compare', resp, fb.dyn(fb.string(lit))), b=b.const('i32', 0), offset=yes)
    fb.op('JAlways', offset=no)
    fb.label(yes)
    rt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, ROUTE_NAME), fb.dyn(fac))
    fb.op('JNull', reg=rt, offset=no)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(rt, 'String'), fb.dyn(fb.string('heg'))), b=b.const('i32', 0),
          offset=no)


def _ladder_key(fb, b, cx, name, res, kr, post, order):
    """The key for faction `name` (inside its `_is_fac` branch), its KEYS index into f64 register `kr`, then a jump to
    `post` (the owner's one post, `_post_key_reg`): the first key of `order` that the faction's tree has a source for and
    does not have yet (a source researched = absent from the score map `res`); the last such key even when had (the pick
    then reads why `have`); a faction with no source at all takes the first key and reads why `tree`."""
    ks = [k for k in order if candidates(name, KEYS[k])] or [order[0]]
    for i, k in enumerate(ks):
        nxt = _uid('rrn')
        if i < len(ks) - 1:
            for t, _ in candidates(name, KEYS[k]):
                fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(t)), offset=nxt)
        fb.op('Mov', dst=kr, src=b.const('f64', k))
        fb.op('JAlways', offset=post)
        fb.label(nxt)


def _grow_request(fb, b, cx, fac, now, res):
    """The grow owner: always (no victory response, no deadline), the faction's next expansion source (`_ladder_key`)."""
    done, post = _uid('rrd'), _uid('rrp')
    kr = fb.reg(cx.t('f64'))
    for name in factions():
        nf = _uid('rrf')
        _is_fac(fb, b, cx, fac, name, nf)
        _ladder_key(fb, b, cx, name, res, kr, post, GROW_ORDER + GROW_EXTRA.get(name, ()))
        fb.label(nf)
    withdraw_research_request(fb, b, cx, fac, GROW)   # no development rows for this faction kind: no request
    fb.op('JAlways', offset=done)
    fb.label(post)
    _post_key_reg(fb, b, cx, fac, GROW, kr, b.const('f64', RR_P_GROW), None, now)
    fb.label(done)


def _passive_request(fb, b, cx, fac, now):
    """The passive owner: the development that unlocks the Crafts Workshop (no deadline: workshops pay from the day they
    stand), always, under the grow owner's. A faction that has it reads why `have`."""
    post_research_request(fb, b, cx, fac, PASSIVE, Key('unlock', PASSIVE_BUILDING), b.const('f64', RR_P_PASSIVE), None, now)


def _defend_request(fb, b, cx, fac, now):
    """The defend owner: while the faction's own main base is besieged or hostile armies stand at its door
    (`own_base_siege`), the development that unlocks the Command Post (the Military T1 slot: +5 CP and the building, +10 CP; Atreides'
    Post-Trauma Reintegration, Ecaz' Logistical Flourish, Vernius' Guild Collaboration), RR_P_DEFEND, no deadline; else
    withdraw. Research costs Knowledge only, so it takes nothing from the Solari that recruits and heals need. Vanilla weighs
    that slot for the Military AI type alone (data aiWeights), so an Economy-type Atreides held 40 CP the whole of killplan 211827."""
    yes, done = _uid('rdy'), _uid('rdd')
    own_base_siege(fb, b, cx, fac, yes)
    withdraw_research_request(fb, b, cx, fac, DEFEND)
    fb.op('JAlways', offset=done)
    fb.label(yes)
    post_research_request(fb, b, cx, fac, DEFEND, Key('unlock', COMMAND_POST), b.const('f64', RR_P_DEFEND), None, now)
    fb.label(done)


def _cap_request(fb, b, cx, fac, now, res):
    """The cap owner: while the faction's free Command Points are below CP_SHORT (rules/army.py: its army is at its cap and
    no unit fits) it asks for more CP, the Military T1 slot (Command Post: +5 CP and the building's +10; Atreides'
    Post-Trauma Reintegration, Ecaz' Martial Perfectionism, Vernius' Guild Collaboration) at RR_P_CAP, then, with that
    source had and still capped, the Military T3 slot (HighCommand: +10 CP, `dev` key, its own faction rows) at RR_P_CAP2;
    else withdraw. Free CP is the engine's net CommandPoint production, the same reading as `cp-need`. The `effect` form
    does not fit: bonuses are never stacked from a second source, but these two add. Vanilla weighs both slots for the
    Military AI type alone (data aiWeights), so Atreides / Smugglers held cp 40 and Harkonnen all of killplan 061533 with
    Manpower full and 1-5k Solari idle (govlead 065454). Research costs Knowledge only.
    Authority-bound too (`trade.auth_bound`: a fresh Annex reserve above the Authority stock, capped or not): the T3 slot
    is asked at RR_P_AUTH (the dearer of that and RR_P_CAP2). It carries the only research Authority source a faction of
    the four has without a replacement row (Military Propaganda, TMilitaryPropaganda +20% Authority production while no faction
    fields more CP); Paracompass' +20% is on the Arrakis agents' 1 each, Embrace Culture / Outpost Logistics are the grow
    owner's. Killplan 20261218-091121: Smugglers cp 65, cpf 0 g1080-3510, Authority 9-234 under a 202 Annex, no HighCommand
    all game. The `rsteer` mask reads bit `cap` for both."""
    from rules.army import CP_RES, CP_SHORT   # local: army does not import research, but the build rules it reaches may
    from rules.trade import auth_bound   # local: trade reaches the council and army rules
    yes, done, nau = _uid('rcy'), _uid('rcd'), _uid('rcu')
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CP_RES)), b=b.const('f64', CP_SHORT),
          offset=yes)
    # not capped: an Authority-bound faction (a fresh Annex reserve above its stock) still asks for the Military T3 slot
    # (HighCommand: +20% Authority while no faction fields more CP, +10 CP) at RR_P_AUTH; else withdraw
    auth_bound(fb, b, cx, fac, nau)
    post_research_request(fb, b, cx, fac, CAP, KEYS[CAP_STAGES[1]], b.const('f64', RR_P_AUTH), None, now)
    fb.op('JAlways', offset=done)
    fb.label(nau)
    withdraw_research_request(fb, b, cx, fac, CAP)
    fb.op('JAlways', offset=done)
    fb.label(yes)
    for name in factions():
        nf = _uid('rcf')
        _is_fac(fb, b, cx, fac, name, nf)
        (t1, _), = candidates(name, KEYS[CAP_STAGES[0]])
        nxt = _uid('rcn')
        fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(t1)), offset=nxt)   # source not yet researched
        post_research_request(fb, b, cx, fac, CAP, KEYS[CAP_STAGES[0]], b.const('f64', RR_P_CAP), None, now)
        fb.op('JAlways', offset=done)
        fb.label(nxt)
        pr2, nab = fb.reg(cx.t('f64')), _uid('rcb')
        fb.op('Mov', dst=pr2, src=b.const('f64', RR_P_CAP2))
        auth_bound(fb, b, cx, fac, nab)   # Authority-bound as well: the slot is worth the dearer priority
        fb.op('Mov', dst=pr2, src=b.const('f64', max(RR_P_CAP2, RR_P_AUTH)))
        fb.label(nab)
        post_research_request(fb, b, cx, fac, CAP, KEYS[CAP_STAGES[1]], pr2, None, now)
        fb.op('JAlways', offset=done)
        fb.label(nf)
    withdraw_research_request(fb, b, cx, fac, CAP)
    fb.label(done)


def _reach_request(fb, b, cx, fac, now, res):
    """The reach owner: while `reach_want` (rules/reachwater.py: a walk priced in the last REACH_NEED_T s lacked a max supply one source closes, refused launch or not), the faction's next water source (`_ladder_key`, REACH_ORDER: the
    Military T1 source, then Local Dialect Studies' per-village water or Smugglers' Criminal Past per-HQ water) at RR_P_REACH, no deadline; else
    withdraw. It keeps asking down the ladder while the lack is read (a source had = the next key; the last reads why `have`), and the
    lack closes only through the water: the record lapses REACH_NEED_T s after the last walk that failed. A faction with no source (Corrino's Imperial Command) reads why `tree`."""
    no, done = _uid('rhn'), _uid('rhd')
    reach_want(fb, b, cx, fac, no)
    post = _uid('rhp')
    kr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=kr, src=b.const('f64', REACH_KEY))   # no development rows for this faction kind: the first key
    for name in factions():
        nf = _uid('rhf')
        _is_fac(fb, b, cx, fac, name, nf)
        _ladder_key(fb, b, cx, name, res, kr, post, REACH_ORDER)
        fb.label(nf)
    fb.label(post)
    _post_key_reg(fb, b, cx, fac, REACH, kr, b.const('f64', RR_P_REACH), None, now)
    fb.op('JAlways', offset=done)
    fb.label(no)
    withdraw_research_request(fb, b, cx, fac, REACH)
    fb.label(done)


def _campaign_request(fb, b, cx, fac, now, gain):
    """The campaign owner: plan level 2 against a leader with a real finish ETA -> request Siege Incentives by the
    leader's finish less the kill time; else withdraw."""
    wd, done, dl_ok = _uid('rcw'), _uid('rcd'), _uid('rck')
    plan_level_below(fb, b, cx, fac, 2, wd)
    ld = _bk_target(fb, b, cx, fac, wd)
    days = _map_val(fb, b, cx, _global_map(fb, b, cx, REAL_ETA), ld, wd)
    dl = fb.reg(cx.t('f64'))
    kd = _map_val(fb, b, cx, _global_map(fb, b, cx, VK_RAW), fac, wd)  # rules/victory.py: the kill days it needs now
    fb.op('SDiv', dst=kd, a=kd, b=_ratio(fb, b, gain))
    fb.op('Sub', dst=dl, a=days, b=kd)
    fb.op('Mul', dst=dl, a=dl, b=b.const('f64', DAY))
    fb.op('Add', dst=dl, a=dl, b=now)
    fb.op('JSGte', a=dl, b=b.const('f64', 1), offset=dl_ok)
    fb.op('Mov', dst=dl, src=b.const('f64', 1))   # past already: 1 s is never 'no deadline' (0)
    fb.label(dl_ok)
    post_research_request(fb, b, cx, fac, CAMPAIGN, KEYS[0], b.const('f64', RR_P_CAMPAIGN), dl, now)
    fb.op('JAlways', offset=done)
    fb.label(wd)
    withdraw_research_request(fb, b, cx, fac, CAMPAIGN)
    fb.label(done)


# ---- the pick

def _note(fb, b, why, code):
    s = _uid('rnt')
    fb.op('JSGte', a=why, b=b.const('i32', code), offset=s)
    fb.op('Mov', dst=why, src=b.const('i32', code))
    fb.label(s)


def _chain_stats(fb, b, cx, res, dvl, chain):
    """(T days, n items, bad): the unresearched part of `chain` (items absent from the score map are done)."""
    f64 = cx.t('f64')
    tt, ns, sc = (fb.reg(f64) for _ in range(3))
    bad = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=tt, src=b.const('f64', 0))
    fb.op('Mov', dst=ns, src=b.const('f64', 0))
    fb.op('Mov', dst=sc, src=b.const('f64', 1))
    fb.op('Bool', dst=bad, value=False)
    for cid, growth in chain:
        skip, good = _uid('ri'), _uid('rg')
        fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(cid)), offset=skip)
        d = b.call('logic.faction.Developments.getDevelopmentDuration', dvl, fb.string(cid))
        fb.op('JSGt', a=d, b=b.const('f64', 0), offset=good)
        fb.op('Bool', dst=bad, value=True)
        fb.label(good)
        left = fb.reg(f64)   # progress already made is not researched again
        fb.op('Sub', dst=left, a=b.const('f64', 1), b=b.call('logic.faction.Developments.getDevProgress', dvl, fb.string(cid)))
        fb.op('Mul', dst=d, a=d, b=left)
        fb.op('Mul', dst=d, a=d, b=sc)
        fb.op('Add', dst=tt, a=tt, b=d)
        fb.op('Add', dst=ns, a=ns, b=b.const('f64', 1))
        fb.op('Mul', dst=sc, a=sc, b=_ratio(fb, b, growth))
        fb.label(skip)
    return tt, ns, bad


class _Pick:
    """The registers the faction blocks share: the best request so far and why nothing was picked."""

    def __init__(self, fb, b, cx):
        f64, i32 = cx.t('f64'), cx.t('i32')
        self.p, self.t, self.n, self.left = (fb.reg(f64) for _ in range(4))
        self.k, self.why = fb.reg(i32), fb.reg(i32)   # candidate number + 1 (0: none); WHY code
        self.pick = fb.reg(cx.t('String'))
        self.srv = [fb.reg(i32) for _ in OWNERS]   # 1: the pick serves this owner
        for r in (self.p, self.t, self.n, self.left):
            fb.op('Mov', dst=r, src=b.const('f64', 0))
        for r in (self.k, self.why, *self.srv):
            fb.op('Mov', dst=r, src=b.const('i32', 0))
        fb.op('Mov', dst=self.pick, src=fb.string('-'))


def _faction(fb, b, cx, fac, res, dvl, now, owners, s):
    """One faction's candidates, requests and pick (inside its `_is_fac` branch)."""
    cands = plan(fac)
    keyed = {k for k, _, _ in cands}
    for ki in range(len(KEYS)):   # a key with no source in this tree: a live request reads why `tree`
        if ki in keyed:
            continue
        for live, k, _, _ in owners:
            sk = _uid('rtr')
            fb.op('JFalse', cond=live, offset=sk)
            fb.op('JNotEq', a=k, b=b.const('f64', ki), offset=sk)
            _note(fb, b, s.why, WHY.index('tree'))
            fb.label(sk)
    haves = {}   # key -> a source already researched (absent from the score map): never a second source
    for ki in sorted(keyed):
        h = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=h, value=False)
        for k, t, _ in cands:
            if k == ki:
                nxt = _uid('rhv')
                fb.op('JNotNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(t)), offset=nxt)
                fb.op('Bool', dst=h, value=True)
                fb.label(nxt)
        haves[ki] = h
    stats = [_chain_stats(fb, b, cx, res, dvl, ch) for _, _, ch in cands]
    for live, k, p, d in owners:
        for ci, (ki, t, ch) in enumerate(cands):
            tt, ns, bad = stats[ci]
            skip, nh, nb, okdl = _uid('rsk'), _uid('rnh'), _uid('rnb'), _uid('rdl')
            fb.op('JFalse', cond=live, offset=skip)
            fb.op('JNotEq', a=k, b=b.const('f64', ki), offset=skip)
            fb.op('JFalse', cond=haves[ki], offset=nh)
            _note(fb, b, s.why, WHY.index('have'))
            fb.op('JAlways', offset=skip)
            fb.label(nh)
            fb.op('JFalse', cond=bad, offset=nb)
            _note(fb, b, s.why, WHY.index('nospeed'))
            fb.op('JAlways', offset=skip)
            fb.label(nb)
            dleft, need = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
            fb.op('Mov', dst=dleft, src=b.const('f64', 0))
            fb.op('JSLte', a=d, b=b.const('f64', 0), offset=okdl)   # no deadline
            fb.op('Sub', dst=dleft, a=d, b=now)
            fb.op('Mul', dst=need, a=tt, b=b.const('f64', DAY))
            fb.op('JSLte', a=need, b=dleft, offset=okdl)
            _note(fb, b, s.why, WHY.index('late'))
            fb.op('JAlways', offset=skip)
            fb.label(okdl)
            fb.op('JSLte', a=p, b=s.p, offset=skip)   # a lower or equal priority (an earlier owner on a tie) stays
            fb.op('Mov', dst=s.p, src=p)
            fb.op('Mov', dst=s.k, src=b.const('i32', ci + 1))
            fb.op('Mov', dst=s.t, src=tt)
            fb.op('Mov', dst=s.n, src=ns)
            fb.op('Mov', dst=s.left, src=dleft)
            fb.label(skip)
    done = _uid('rpd')
    fb.op('JEq', a=s.k, b=b.const('i32', 0), offset=done)
    for ci, (ki, t, ch) in enumerate(cands):
        nxt = _uid('rpn')
        fb.op('JNotEq', a=s.k, b=b.const('i32', ci + 1), offset=nxt)
        sc0 = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=sc0, src=b.call('haxe.ds.StringMap.get', res, fb.string(t)))
        fb.op('Add', dst=sc0, a=sc0, b=b.const('f64', RR_W))
        b.call('haxe.ds.StringMap.set', res, fb.string(t), fb.dyn(sc0))
        fb.op('Mov', dst=s.pick, src=fb.string(t))
        if ki in REACH_ORDER:   # the pick IS a water source's chain: when it lands is the reach's ready time (rules/denwait.py)
            post_reach_eta(fb, b, cx, 1, now, s.t)
        chain_ids = {i for i, _ in ch}
        for o, (live, k, _, _) in enumerate(owners):   # the owners this chain serves: their target is on it
            for kj, tj, _ in cands:
                if tj in chain_ids:
                    s2 = _uid('rsv')
                    fb.op('JFalse', cond=live, offset=s2)
                    fb.op('JNotEq', a=k, b=b.const('f64', kj), offset=s2)
                    fb.op('Mov', dst=s.srv[o], src=b.const('i32', 1))
                    fb.label(s2)
        fb.op('Mov', dst=s.why, src=b.const('i32', WHY.index('pick')))
        fb.op('JAlways', offset=done)
        fb.label(nxt)
    fb.label(done)


def build_research_steer(cx, helpers, new_ids):
    """rsteer wrapper on the HScoring.developments call in AIController.startDevelopment (see module doc)."""
    _check()
    gain = effect_gain(BONUS)
    hs = cx.fn('logic.ai.$HScoring.developments')
    sd = cx.fn('logic.ai.AIController.startDevelopment')
    sites = [op for op in sd.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == hs.findex.value]
    if len(sites) != 1:
        raise ValueError(f'rsteer: expected 1 HScoring.developments call in startDevelopment, found {len(sites)}')
    ft = cx.code.types[hs.type.value].definition
    fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=hs.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('CallN', dst=res, fun=hs.findex.value, args=[0, 1, 2, 3])  # vanilla, outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')
    fb.op('JNull', reg=1, offset='end')
    now = b.field(_state(fb, b, cx), 'time')
    _campaign_request(fb, b, cx, 1, now, gain)
    _grow_request(fb, b, cx, 1, now, res)
    _passive_request(fb, b, cx, 1, now)
    _defend_request(fb, b, cx, 1, now)
    _cap_request(fb, b, cx, 1, now, res)
    _reach_request(fb, b, cx, 1, now, res)
    owners = [_load_owner(fb, b, cx, 1, now, o) for o in OWNERS]
    dvl = b.call('ent.Faction.get_developments', 1)
    fb.op('JNull', reg=dvl, offset='end')
    s = _Pick(fb, b, cx)
    clear_reach_eta(fb, b, cx, 1)   # re-posted below when this pass's pick is the water source
    for fac in factions():
        nf = _uid('rf')
        _is_fac(fb, b, cx, 1, fac, nf)
        _faction(fb, b, cx, fac, res, dvl, now, owners, s)
        fb.op('JAlways', offset='decide')
        fb.label(nf)
    fb.label('decide')
    f64 = cx.t('f64')
    mask, sig, kf, wf = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=mask, src=b.const('f64', 0))
    for o, r in enumerate(s.srv):
        nx = _uid('rms')
        fb.op('JNotEq', a=r, b=b.const('i32', 1), offset=nx)
        fb.op('Add', dst=mask, a=mask, b=b.const('f64', 1 << o))
        fb.label(nx)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, RR_PICK), fb.dyn(1), fb.dyn(s.pick))   # for the `rdev` rows
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, RR_SERVED), fb.dyn(1), fb.dyn(mask))
    fb.op('ToSFloat', dst=kf, src=s.k)
    fb.op('ToSFloat', dst=wf, src=s.why)
    fb.op('Mul', dst=sig, a=kf, b=b.const('f64', 1000))
    fb.op('Mul', dst=wf, a=wf, b=b.const('f64', 100))
    fb.op('Add', dst=sig, a=sig, b=wf)
    fb.op('Add', dst=sig, a=sig, b=mask)
    lm = _global_map(fb, b, cx, 'rrl')   # faction -> the signature (pick, why, served owners) last logged
    last, lv = fb.reg(f64), b.call('haxe.ds.ObjectMap.get', lm, fb.dyn(1))
    fb.op('Mov', dst=last, src=b.const('f64', 0))
    nl = _uid('rnl')
    fb.op('JNull', reg=lv, offset=nl)
    fb.op('SafeCast', dst=last, src=lv)
    fb.label(nl)
    fb.op('JEq', a=sig, b=last, offset='end')
    b.call('haxe.ds.ObjectMap.set', lm, fb.dyn(1), fb.dyn(sig))
    whys = fb.reg(cx.t('String'))
    fb.op('Mov', dst=whys, src=fb.string(WHY[0]))
    wd = _uid('rwd')
    for code, name in enumerate(WHY):
        nx = _uid('rwn')
        fb.op('JNotEq', a=s.why, b=b.const('i32', code), offset=nx)
        fb.op('Mov', dst=whys, src=fb.string(name))
        fb.op('JAlways', offset=wd)
        fb.label(nx)
    fb.label(wd)
    dl = fb.reg(f64)
    fb.op('SDiv', dst=dl, a=s.left, b=b.const('f64', DAY))
    _log_ev(fb, b, cx, helpers, 'rsteer', [('f', fb.get(1, 'kind')), ('why', fb.dyn(whys)), ('pick', fb.dyn(s.pick)),
                                           ('req', mask), ('n', s.n), ('eta%', s.t), ('dl%', dl)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    wf = fb.build()
    gate_site(cx, sites[0], wf, new_ids, 1, ())  # rules/vgate.py: a VANILLA_FACTIONS faction keeps vanilla's map
    new_ids.add(wf)
    return {'rsteer': 1, **build_research_obs(cx, helpers, new_ids)}


# ---- `rdev`: the engine's own research start / completion (observer only; nothing reads it back)

DEV_START = 'logic.faction.Developments.doStartResearch'
DEV_DONE = 'logic.faction.Developments.doAcquireDevelopment'


def _rdev_pick(fb, b, cx, fac):
    """(pk, req) Dyn registers: the faction's last rsteer pick id ('-': none, vanilla's own choice; null: rsteer never
    ran for it) and the owner mask it served, as `rsteer` stored them at that pick."""
    return (b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, RR_PICK), fb.dyn(fac)),
            b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, RR_SERVED), fb.dyn(fac)))


def build_research_start(cx, helpers, new_ids):
    """Wrapper of Developments.doStartResearch(dev): vanilla first, then `rdev` act start (f, dev, q the queue left, pk /
    req the last rsteer pick and the owners it served, cost the Knowledge it needs now, dur% its days at today's net
    speed). Every faction, the vanilla ones too (no decision here)."""
    tid, args, ret_t, fb, b = _shell(cx, DEV_START)
    res = fb.reg(ret_t)
    _call_orig(fb, res, tid, len(args))
    guard = fb.try_()
    fac = b.field(0, 'owner')
    pk, req = _rdev_pick(fb, b, cx, fac)
    cost = b.call('logic.faction.Developments.getDevelopmentCostById', 0, 1)
    dur = b.call('logic.faction.Developments.getDevelopmentDuration', 0, 1)
    _log_ev(fb, b, cx, helpers, 'rdev', [('f', fb.get(fac, 'kind')), ('dev', 1), ('act', 'start'),
                                         ('q', fb.get(0, 'researchQueue', 'array', 'length')), ('pk', pk), ('req', req),
                                         ('cost', cost), ('dur%', dur)])
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_research_done(cx, helpers, new_ids):
    """Wrapper of Developments.doAcquireDevelopment(dev, ?): vanilla first, then `rdev` act done when the development was
    really added (f, dev, q the queue left, pk / req as at the start, st% the faction's total researched steps after it,
    the S of the cost formula). The same wrapper sees every grant path (queue, progress, patents)."""
    tid, args, ret_t, fb, b = _shell(cx, DEV_DONE)
    res = fb.reg(ret_t)
    _call_orig(fb, res, tid, len(args))
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')   # addDevelopment refused it: nothing was acquired
    fb.op('JNull', reg=1, offset='end')
    fac = b.field(0, 'owner')
    pk, req = _rdev_pick(fb, b, cx, fac)
    steps = b.call('logic.faction.Developments.get_totalResearchedSteps', 0)
    _log_ev(fb, b, cx, helpers, 'rdev', [('f', fb.get(fac, 'kind')), ('dev', b.field(1, 'kind')), ('act', 'done'),
                                         ('q', fb.get(0, 'researchQueue', 'array', 'length')), ('pk', pk), ('req', req),
                                         ('st%', steps)])
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


DEV_PATENT = 'logic.faction.Developments.onNewPatent'


def build_research_cut(cx, helpers, new_ids):
    """Wrapper of Developments.onNewPatent(k, f): the one way a rival interrupts a faction's research (vanilla: the
    patented development is the one being researched -> `cancelResearch`, progress is lost, alert ResearchingPatented;
    queued -> `removeFromQueue`, alert InQueuePatented). Nothing else cancels an AI's research (it never cancels itself).
    The state is read BEFORE vanilla runs (afterwards the research is gone), the row is written after it: `rdev` act cut
    (f the interrupted faction, dev the patented development, by the patenting faction, hit 1 researching / 2 queued,
    prog% the researched development's progress x100 at the cut (0 for a queued one), q the queue length left, pk / req
    the last rsteer pick and owners). Observer only; a cut that hits nothing writes no row."""
    tid, args, ret_t, fb, b = _shell(cx, DEV_PATENT)
    res = fb.reg(ret_t)
    hit, pg = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hit, src=b.const('i32', 0))
    fb.op('Mov', dst=pg, src=b.const('f64', 0))
    dev = fb.reg(cx.t('String'))
    fb.op('Null', dst=dev)
    g1 = fb.try_()
    fb.op('JNull', reg=0, offset='pend')
    fb.op('JNull', reg=1, offset='pend')
    fb.op('Mov', dst=dev, src=b.call('logic.faction.Developments.getDevReplacement', 0, 1))
    fb.op('JNull', reg=dev, offset='pend')
    cur = b.call('logic.faction.Developments.getResearched', 0)
    fb.op('JNull', reg=cur, offset='pqueue')
    ck = b.field(cur, 'kind')
    fb.op('JNull', reg=ck, offset='pqueue')
    fb.op('JNotEq', a=b.call('String.__compare', ck, fb.dyn(dev)), b=b.const('i32', 0), offset='pqueue')
    fb.op('Mov', dst=hit, src=b.const('i32', 1))
    fb.op('Mov', dst=pg, src=b.call('logic.faction.Development.get_progress', cur))
    fb.op('JAlways', offset='pend')
    fb.label('pqueue')
    fb.op('JFalse', cond=b.call('logic.faction.Developments.isQueued', 0, dev), offset='pend')
    fb.op('Mov', dst=hit, src=b.const('i32', 2))
    fb.label('pend')
    fb.end_try(g1)
    _call_orig(fb, res, tid, len(args))
    g2 = fb.try_()
    fb.op('JEq', a=hit, b=b.const('i32', 0), offset='lend')
    fb.op('JNull', reg=2, offset='lend')
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='lend')
    hf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=hf, src=hit)
    pk, req = _rdev_pick(fb, b, cx, fac)
    _log_ev(fb, b, cx, helpers, 'rdev', [('f', fb.get(fac, 'kind')), ('dev', dev), ('act', 'cut'), ('by', fb.get(2, 'kind')),
                                         ('hit', hf), ('prog%', pg),
                                         ('q', fb.get(0, 'researchQueue', 'array', 'length')), ('pk', pk), ('req', req)])
    fb.label('lend')
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_research_obs(cx, helpers, new_ids):
    """Build both `rdev` wrappers and point every direct call site of the two engine functions at them."""
    from inject import _sites   # local: inject imports the rules
    out = {}
    for tid, w in (build_research_start(cx, helpers, new_ids), build_research_done(cx, helpers, new_ids)):
        n = 0
        for refs in _sites(cx.code, tid, new_ids).values():
            for ref in refs:
                ref.value = w
                n += 1
        if not n:
            raise ValueError(f'rdev: no direct call site of function {tid}')
        out[f'rdev:{tid}'] = n
    tid, w = build_research_cut(cx, helpers, new_ids)
    out['rdev:cut'] = redirect_all(cx, tid, w, new_ids, 'rdev cut')
    return out
