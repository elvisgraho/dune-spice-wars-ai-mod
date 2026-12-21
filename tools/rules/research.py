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

The base-kill campaign is the first owner: while its plan level is 2 (intervene) and the leader is another faction, it
requests the development that grants Unit_DamageVsMainBases_ARatio (Siege Incentives) at the leader's REAL finish minus
the faction's kill days (rules/victory.py `VK_RAW`) / gain (gain 1 + the attribute), RR_P_CAMPAIGN; at any other level it withdraws.

The passive owner asks for the development that unlocks the Crafts Workshop (`PASSIVE_BUILDING`; the data names the
source per faction: Valuable Trinkets, Harkonnen's Symbols of Authority behind Instill Fear and Monitoring Networks) from
the first pick on while the workshop can pay (the faction owns a special-region village, or its capture plan lands one within RR_PASSIVE_SOON days; else it withdraws, `_passive_request`), at RR_P_PASSIVE (under the campaign, reach and expansion requests, over the cap owners': workshops yield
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
The passive cut (`_passive_cut`): with no special village owned or landing soon (`_passive_live`, the passive owner's own test) the faction's own Crafts Workshop unlock development loses RR_W in vanilla's score map, so vanilla's pick does not take it either (killplan 73d9e4d5: Harkonnen's Symbols of Authority, cost 403, g4251-4886, no special village all match); row `rpass`.
The choam owner (`_choam_cut`, `_choam_request`): CHOAM Integration / CHOAM Support lose RR_W in the score map while the faction has no live
stake plan (map CH_PLAN, rules/chstake.py `plan_stamp`), and with one the owner asks for CHOAM Support (docs/AI-POLICY.md "CHOAM research by
stake plan"); row `rchoam`.
`rdev` (observer, every faction): the engine's own research start / completion (`build_research_start` / `_done`), with the
last pick (maps `rrpk` / `rrsv`, written at every pick call, not only on a change); see docs/TESTBED.md. `rdev` act `cut`
(`build_research_cut`): a rival's patent interrupted the faction's research or queue."""
from collections import namedtuple

from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules import bkstate as bks
from rules.bkstate import DAY, ETA_MAX, REAL_ETA, ROUTE_NAME, V_RESP, own_base_siege, plan_level_below
from rules.common import _age, _global_map, _log_ev, _map_val, _ratio, _state, _uid
from rules.annexstamp import auth_bound
from rules.armyclaims import _bk_target
from rules.build import redirect_all
from rules.wrappers import _call_orig, _shell
from rules.doctrine import _is_fac
from rules.game_data import game_rows
from rules.hegfinish import VH_CAPS, VH_SPECIAL, VH_VALS
from rules.victory import VK_RAW
from rules.vgate import gate_site

BONUS = 'Unit_DamageVsMainBases_ARatio'
EQUIP_SLOT = 'Unlock_EquipmentSlot'   # 2nd equipment slot (val > 0 skips SurvivalTraining val=0): ImperialCommand / ArmyLogistics / WaterBatteries / IndustrialScavenging / StalwartAlliance / BloodCommand
Key = namedtuple('Key', 'kind ref res', defaults=(None,))
ANNEX_COST = 'Outpost_NumberCost_MRatio'   # Outpost Logistics: the owned-village term of every Annex cost x0.7
ANNEX_ALL = 'Faction_Outpost_Cost_MRatio'   # Local Dialect Studies (T0, not replaced for Atreides): every Annex cost x0.85
ANNEX_PEACE = 'Outpost_PeacefulAnnex_TRes_Cost_MRatio'   # Atreides' Embrace Culture (replaces Outpost Logistics): PeacefullyAnnex x0.8
PASSIVE_BUILDING = 'CraftsWorkshop'   # the passive-Hegemony building (GENERAL: 8 / day each, special regions only)
COMMAND_POST = 'Main_Command'   # the Command Post: +10 CP (data `building` Main_Command), unlocked by the Military T1 development (+5 CP)
FUSION_PLANT = 'Main_FusionPlant'   # the Fusion Plant (+10 FuelCell, Main Base building), unlocked by DefenseSystems / IndustrialScavenging / InspiringStandart
KNOW = 'TRes_ProdPerVillageOwned_Flat'   # Lay of the Land: +0.5 Knowledge per owned village (Fremen's Freedom Fighters: Solari)
KEYS = (Key('effect', BONUS), Key('effect', ANNEX_COST), Key('effect', ANNEX_ALL), Key('effect', ANNEX_PEACE),
        Key('unlock', PASSIVE_BUILDING), Key('unlock', COMMAND_POST),
        Key('effect', KNOW, 'Knowledge'), Key('dev', 'HighCommand'),
        Key('dev', 'AegisoftheUnderworld'), Key('dev', 'StructuredWarehouses'),
        Key('effect', EQUIP_SLOT), Key('unlock', FUSION_PLANT),
        Key('dev', 'ImperialTaxes', 'Corrino'), Key('dev', 'ImperialResearchers', 'Corrino'),
        Key('dev', 'ImperialAdministration', 'Corrino'), Key('dev', 'DiplomaticSpying', 'Corrino'),
        Key('dev', 'SpyingLogistic', 'Corrino'))   # every key a request may carry (index = the stored key id)
GROW_ORDER = (2, 6, 1, 3)   # the grow owner's keys in the order it asks for them (cheapest tier first, Knowledge before the owned-village Annex term); see `_grow_key`
GROW_EXTRA = {'Smugglers': (8,)}   # per faction, after GROW_ORDER: Illicit Methods (key 8, the `dev` slot of Outpost Logistics: Pillaged +100% x 0, +1 Arrakis agent slot = Authority)
GROW_CORRINO_CORE = (12, 13, 14)   # Corrino econ snowball: SolidMaterials -> AdvancedEngineering -> ImperialTaxes, ImperialResearchers, ImperialAdministration
GROW_CORRINO_LATE = (15, 16, 1)    # Corrino macro follow-up after CAP (Main_Command / DefenseSystems): DiplomaticSpying, SpyingLogistic, OutpostLogistics (Main_Monument)
RR_P_CORRINO_CORE = 47             # ahead of T3 military (35/41), passive (44), cap (42); yields to defend (100) / active campaign (50)
RR_P_CORRINO_LATE = 41.5           # yields to CAP (42: Main_Command + DefenseSystems), still ahead of T3 military (41/35) & CHOAM (30)
RR_P_FUEL_EARLY = 51               # dfuel faction with < CAP_FUEL_EARLY FuelCell capacity: beats voluntary campaign (50) & Corrino core (47), yields to capped CP unlock (52), urgent campaign (55), defend (100)
RR_P_CAP_CAPPED = 52               # stage-0 Command Post unlock while CP-capped (cpf < CP_SHORT): beats voluntary campaign (50) & Corrino core (47), yields to urgent finite-deadline campaign (55) & defend (100)
RR_P_CAMPAIGN_URG = 55             # non-voluntary campaign (`pro=0`) with finite REAL_ETA deadline: beats capped CP unlock (52), yields to defend (100)
OWNERS = ('campaign', 'grow', 'passive', 'defend', 'cap', 'choam')   # every owner (bit 1 << index in the `req` mask)
CAMPAIGN, GROW, PASSIVE, DEFEND, CAP, CHOAM = OWNERS
CHOAM_TECHS = ('StructuredWarehouses', 'CHOAMManipulation')   # CHOAM Support and Corrino's CHOAM Manipulation (GridexPlane / Main_ChoamBranch kept unpenalized: +0.8 Spice rate at 0 extra shares)
CHOAM_REQ_MIN_SHARES = 0.10   # minimum CHOAM share ratio before requesting/allowing CHOAM Support / CHOAMManipulation
CHOAM_REQ_MIN_SOL = 2000      # minimum Solari stock before requesting/allowing CHOAM Support / CHOAMManipulation
VOL_MATURE_STRUCTS = 7        # owned structures (6 villages + 1 main base) at which voluntary Phase-0 campaign research stops yielding to grow
CAP_STAGES = (5, 7)   # the cap owner's keys in order: the Command Post unlock (Military T1: +5 CP, the building's +10), then Military Propaganda's slot (HighCommand: +10 CP)
CAP_FUEL_KEY = KEYS.index(Key('unlock', FUSION_PLANT))   # index 11: Main_FusionPlant unlock for dfuel factions
CAP_FUEL_MIN = 25   # net FuelCell production below this requests KEYS[CAP_FUEL_KEY] for dfuel factions (5 C_Drones need 25-30 FC)
CAP_FUEL_EARLY = 10 # FuelCell capacity/net/stock below this boosts KEYS[CAP_FUEL_KEY] to RR_P_FUEL_EARLY (51) so Main_FusionPlant unlocks before voluntary campaign
PASSIVE_ROW = 'rpsl'   # map: faction -> last passive-unlock state logged as `rpass` (1 the workshop can pay / 0 not)
CHOAM_ROW = 'rchl'   # map: faction -> last stake-plan state logged as `rchoam` (1 live / 0 none)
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
    """The grow owner: always (no victory response, no deadline), the faction's next expansion source (`_ladder_key`).
    Corrino follows its two-stage macro ladder: core economy snowball (`GROW_CORRINO_CORE` at `RR_P_CORRINO_CORE = 47`)
    before `CAP` (`Main_Command` / `DefenseSystems`), then statecraft/expansion follow-up (`GROW_CORRINO_LATE` at
    `RR_P_CORRINO_LATE = 41.5`) ahead of T3 military and CHOAM."""
    done, post = _uid('rrd'), _uid('rrp')
    kr, pr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pr, src=b.const('f64', RR_P_GROW))
    for name in factions():
        nf = _uid('rrf')
        _is_fac(fb, b, cx, fac, name, nf)
        if name == 'Corrino':
            for k in GROW_CORRINO_CORE:
                nxt = _uid('rrn')
                for t, _ in candidates(name, KEYS[k]):
                    fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(t)), offset=nxt)
                fb.op('Mov', dst=kr, src=b.const('f64', k))
                fb.op('Mov', dst=pr, src=b.const('f64', RR_P_CORRINO_CORE))
                fb.op('JAlways', offset=post)
                fb.label(nxt)
            fb.op('Mov', dst=pr, src=_ratio(fb, b, RR_P_CORRINO_LATE))
            _ladder_key(fb, b, cx, name, res, kr, post, GROW_CORRINO_LATE)
        else:
            _ladder_key(fb, b, cx, name, res, kr, post, GROW_ORDER + GROW_EXTRA.get(name, ()))
        fb.label(nf)
    withdraw_research_request(fb, b, cx, fac, GROW)   # no development rows for this faction kind: no request
    fb.op('JAlways', offset=done)
    fb.label(post)
    _post_key_reg(fb, b, cx, fac, GROW, kr, pr, None, now)
    fb.label(done)


def _passive_live(fb, b, cx, fac, now, no):
    """Jump to `no` unless the Crafts Workshop can pay the faction (it stands only in a special-region village, GENERAL
    "Hegemony sources"): the faction OWNS a special-region village (`state.villages`: owner the faction, region aiWeight >= 20, as
    rules/vheg.py), or its own capture plan (hegfinish maps `vhc1`.. landing time, `vhw1`.. Hegemony) holds a village worth
    VH_SPECIAL more that lands within RR_PASSIVE_SOON days. Read by the request and the cut, so both follow the same village state."""
    yes, nx = _uid('rpp'), _uid('rpn')
    vl = b.field(_state(fb, b, cx), 'villages')
    fb.op('JNull', reg=vl, offset=nx)
    j = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    lp = _uid('rpl')
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=b.field(vl, 'length'), offset=nx)
    ve = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=ve, offset=lp)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=fac, offset=lp)   # not the faction's own
    zb = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=zb, offset=lp)
    awd = fb.get(zb, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=awd, offset=lp)
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=awd)
    fb.op('JSLt', a=awf, b=b.const('f64', 20), offset=lp)
    fb.op('JAlways', offset=yes)   # an owned special-region village
    fb.label(nx)
    for k in range(len(VH_CAPS)):
        skip = _uid('rpk')
        age = _age(fb, b, cx, _global_map(fb, b, cx, VH_CAPS[k]), fac, now, skip)   # now - landing time: negative before it
        fb.op('JSLt', a=age, b=b.const('f64', -RR_PASSIVE_SOON * DAY), offset=skip)
        val = _map_val(fb, b, cx, _global_map(fb, b, cx, VH_VALS[k]), fac, skip)
        fb.op('JSLt', a=val, b=b.const('f64', VH_SPECIAL), offset=skip)
        fb.op('JAlways', offset=yes)   # a special-region village lands soon
        fb.label(skip)
    fb.op('JAlways', offset=no)
    fb.label(yes)


def _passive_request(fb, b, cx, fac, now):
    """The passive owner: the development that unlocks the Crafts Workshop, while the workshop can pay (`_passive_live`);
    otherwise it withdraws and the research goes to what pays now (killplan 99cff71a: Harkonnen researched Instill Fear,
    Monitoring Networks and Symbols of Authority g534-1353, ~600 s of its queue, and owned no special village all match, `vheg`
    `p` 0). No deadline (a workshop pays from the day it stands), under the grow owner's. A faction that has it reads why
    `have`. Ac46f57 made the request unconditional (a special village was always near in the killplans before); this keeps its
    priority and key."""
    no, done = _uid('rpq'), _uid('rpd')
    _passive_live(fb, b, cx, fac, now, no)
    post_research_request(fb, b, cx, fac, PASSIVE, Key('unlock', PASSIVE_BUILDING), b.const('f64', RR_P_PASSIVE), None, now)
    fb.op('JAlways', offset=done)
    fb.label(no)
    withdraw_research_request(fb, b, cx, fac, PASSIVE)
    fb.label(done)


def _passive_cut(fb, b, cx, helpers, fac, now, res):
    """The Crafts Workshop unlock is worth Knowledge only while the workshop can pay (`_passive_live`). Without a special-region
    village in hand or landing soon, the faction's own unlock development (per faction `candidates`: Valuable Trinkets, Harkonnen's
    Symbols of Authority) loses RR_W in score map `res`, so vanilla's own pick (killplan 73d9e4d5: Harkonnen researched Symbols
    of Authority, cost 403, g4251-4886 with no special village all match, ahead of Spying Logistic and Cruel Reputation) does
    not take it. A village taken later lifts the cut at the next pick. Only the unlock itself is cut: its prerequisites keep their
    own value. Logs `rpass` (f, live 0 / 1) on a change."""
    f64 = cx.t('f64')
    cut, done, st = _uid('rpc'), _uid('rpe'), fb.reg(f64)
    fb.op('Mov', dst=st, src=b.const('f64', 1))
    _passive_live(fb, b, cx, fac, now, cut)
    fb.op('JAlways', offset=done)
    fb.label(cut)
    fb.op('Mov', dst=st, src=b.const('f64', 0))
    key = Key('unlock', PASSIVE_BUILDING)
    for name in factions():
        nf = _uid('rpf')
        _is_fac(fb, b, cx, fac, name, nf)
        for target, _ in candidates(name, key):
            nx = _uid('rpt')
            fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(target)), offset=nx)
            sc = fb.reg(f64)
            fb.op('SafeCast', dst=sc, src=b.call('haxe.ds.StringMap.get', res, fb.string(target)))
            fb.op('Sub', dst=sc, a=sc, b=b.const('f64', RR_W))
            b.call('haxe.ds.StringMap.set', res, fb.string(target), fb.dyn(sc))
            fb.label(nx)
        fb.op('JAlways', offset=done)
        fb.label(nf)
    fb.label(done)
    _live_row(fb, b, cx, helpers, fac, st, PASSIVE_ROW, 'rpass', 'live')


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
    Post-Trauma Reintegration, Ecaz' Martial Perfectionism, Vernius' Guild Collaboration) at RR_P_CAP_CAPPED (52, above
    voluntary campaign 50 and Corrino core 47, below urgent finite-deadline campaign 55 and defend 100), then (after
    stage 0 Command Post when capped, or even before CP-capped so Main Base still has free slots) if the faction rolled
    a FuelCell doctrine (`dfuel[fac]` set) with net FuelCell production below CAP_FUEL_MIN and its `Main_FusionPlant`
    unlock (`KEYS[11]`: DefenseSystems / IndustrialScavenging / InspiringStandart; skipped for factions with none like
    Fremen) is still available in `res`, it asks for `KEYS[11]` at RR_P_FUEL_EARLY (51) while FuelCell capacity, net
    production, and stock are all below CAP_FUEL_EARLY (10: beats voluntary campaign 50 & Corrino core 47 so
    Main_FusionPlant comes online before Waves 1-2; still below capped Command Post 52, urgent campaign 55, defend 100),
    else RR_P_CAP (42); then, with stage 0 had and still capped,
    the Military T3 slot (HighCommand: +10 CP, `dev` key, its own faction rows) at RR_P_CAP2; else withdraw.
    Authority-bound too (`annexstamp.auth_bound`: a fresh Annex reserve above the Authority stock, capped or not): the
    T3 slot is asked at RR_P_AUTH (the dearer of that and RR_P_CAP2). The `rsteer` mask reads bit `cap` for all."""
    from rules.army import CP_RES, CP_SHORT   # local: army does not import research, but the build rules it reaches may
    f64 = cx.t('f64')
    kr, pr = fb.reg(f64), fb.reg(f64)
    capped, dfuel_need, dfuel_early = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    ncp, nfu, nfe, in_loop, stage2, nc2, post, wd, done = (
        _uid(p) for p in ('rcp', 'rfu', 'rfe', 'rcl', 'rc2', 'rcs', 'rco', 'rcw', 'rcd'))
    fb.op('Bool', dst=capped, value=False)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CP_RES)),
          b=b.const('f64', CP_SHORT), offset=ncp)
    fb.op('Bool', dst=capped, value=True)
    fb.label(ncp)
    fb.op('Bool', dst=dfuel_need, value=False)
    fb.op('Bool', dst=dfuel_early, value=False)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfuel'), fb.dyn(fac)), offset=nfu)
    fc_net = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_FUEL))
    fb.op('JSGte', a=fc_net, b=b.const('f64', CAP_FUEL_MIN), offset=nfu)
    fb.op('Bool', dst=dfuel_need, value=True)
    fc_cap = b.call('ent.Faction.getCachedResProd', fac, b.const('i32', RES_FUEL))
    fb.op('JSGte', a=fc_cap, b=b.const('f64', CAP_FUEL_EARLY), offset=nfe)
    fb.op('JSGte', a=fc_net, b=b.const('f64', CAP_FUEL_EARLY), offset=nfe)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_FUEL)),
          b=b.const('f64', CAP_FUEL_EARLY), offset=nfe)
    fb.op('Bool', dst=dfuel_early, value=True)
    fb.label(nfe)
    fb.label(nfu)
    fb.op('JTrue', cond=capped, offset=in_loop)
    fb.op('JTrue', cond=dfuel_need, offset=in_loop)
    fb.op('JAlways', offset=stage2)
    fb.label(in_loop)
    for name in factions():
        nf = _uid('rcf')
        _is_fac(fb, b, cx, fac, name, nf)
        (t1, _), = candidates(name, KEYS[CAP_STAGES[0]])
        nxt1 = _uid('rcn')
        fb.op('JFalse', cond=capped, offset=nxt1)
        fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(t1)), offset=nxt1)   # source not yet researched
        fb.op('Mov', dst=kr, src=b.const('f64', CAP_STAGES[0]))
        fb.op('Mov', dst=pr, src=b.const('f64', RR_P_CAP_CAPPED))
        fb.op('JAlways', offset=post)
        fb.label(nxt1)
        f_cands = candidates(name, KEYS[CAP_FUEL_KEY])
        if f_cands:
            nxtf, fe_done = _uid('rcm'), _uid('rcq')
            fb.op('JFalse', cond=dfuel_need, offset=nxtf)
            for tf, _ in f_cands:
                fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(tf)), offset=nxtf)
            fb.op('Mov', dst=kr, src=b.const('f64', CAP_FUEL_KEY))
            fb.op('Mov', dst=pr, src=b.const('f64', RR_P_CAP))
            fb.op('JFalse', cond=dfuel_early, offset=fe_done)
            fb.op('Mov', dst=pr, src=b.const('f64', RR_P_FUEL_EARLY))
            fb.label(fe_done)
            fb.op('JAlways', offset=post)
            fb.label(nxtf)
        fb.op('JAlways', offset=stage2)
        fb.label(nf)
    fb.op('JAlways', offset=wd)
    fb.label(stage2)
    fb.op('JFalse', cond=capped, offset=nc2)
    fb.op('Mov', dst=kr, src=b.const('f64', CAP_STAGES[1]))
    fb.op('Mov', dst=pr, src=b.const('f64', RR_P_CAP2))
    auth_bound(fb, b, cx, fac, post)   # Authority-bound as well: the slot is worth the dearer priority
    fb.op('Mov', dst=pr, src=b.const('f64', max(RR_P_CAP2, RR_P_AUTH)))
    fb.op('JAlways', offset=post)
    fb.label(nc2)
    auth_bound(fb, b, cx, fac, wd)
    fb.op('Mov', dst=kr, src=b.const('f64', CAP_STAGES[1]))
    fb.op('Mov', dst=pr, src=b.const('f64', RR_P_AUTH))
    fb.label(post)
    _post_key_reg(fb, b, cx, fac, CAP, kr, pr, None, now)
    fb.op('JAlways', offset=done)
    fb.label(wd)
    withdraw_research_request(fb, b, cx, fac, CAP)
    fb.label(done)


def _campaign_request(fb, b, cx, fac, now, gain, res):
    """The campaign owner: plan level 2 against a target -> ladder 2nd equipment slot (`KEYS[10]`) before Siege
    Incentives (`KEYS[0]`). When the target has a finite real finish ETA (`REAL_ETA < ETA_MAX`), deadline is that
    finish less kill time / gain; when voluntary (`plan_voluntary`), deadline binds to `now + SOON_D[st] * DAY` when
    finite, and idle Phase 0 yields below core expansion (`RR_P_GROW`) only while immature (`structures < VOL_MATURE_STRUCTS`),
    returning to `RR_P_GROW + 5` (50) once mature (`>= 7` structures). Withdraws below level 2 or with no target."""
    wd, done, dl_ok, post = _uid('rcw'), _uid('rcd'), _uid('rck'), _uid('rcp')
    nvol, ph0, vlo, vdl = _uid('rcv'), _uid('rcz'), _uid('rcu'), _uid('rcy')
    plan_level_below(fb, b, cx, fac, 2, wd)
    ld = _bk_target(fb, b, cx, fac, wd)
    f64 = cx.t('f64')
    dl, pri, days = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=dl, src=b.const('f64', 0))   # 0: no deadline (Domination-only / no finite race finish)
    fb.op('Mov', dst=pri, src=b.const('f64', RR_P_CAMPAIGN))
    bks.plan_voluntary(fb, b, cx, fac, nvol)
    # voluntary campaign: Phase 0 yields below core expansion only while immature (< VOL_MATURE_STRUCTS structures);
    # once mature (6 villages + 1 base), restore RR_P_GROW + 5 (50) so SupportStructures finishes before Strike 1
    vbe = bks.camp_base(fb, b, cx, fac, ld, ph0)
    vph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(vbe))
    fb.op('JNull', reg=vph, offset=ph0)
    vpi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=vpi, src=vph)
    fb.op('JSGte', a=vpi, b=b.const('i32', 1), offset=vdl)
    fb.label(ph0)
    vst = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=vst, offset=vlo)
    fb.op('JSLt', a=b.field(vst, 'length'), b=b.const('i32', VOL_MATURE_STRUCTS), offset=vlo)
    fb.op('Mov', dst=pri, src=b.const('f64', RR_P_GROW + 5))
    fb.op('JAlways', offset=vdl)
    fb.label(vlo)
    fb.op('Mov', dst=pri, src=b.const('f64', max(1, RR_P_CHOAM - 1)))
    fb.label(vdl)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.SOON_D), _state(fb, b, cx), dl_ok, dst=days)
    fb.op('JSGte', a=days, b=b.const('f64', ETA_MAX), offset=dl_ok)
    fb.op('Mul', dst=dl, a=days, b=b.const('f64', DAY))
    fb.op('Add', dst=dl, a=dl, b=now)
    fb.op('JSGte', a=dl, b=b.const('f64', 1), offset=dl_ok)
    fb.op('Mov', dst=dl, src=b.const('f64', 1))   # past already: 1 s is never 'no deadline' (0)
    fb.op('JAlways', offset=dl_ok)
    fb.label(nvol)
    _map_val(fb, b, cx, _global_map(fb, b, cx, REAL_ETA), ld, dl_ok, dst=days)
    fb.op('JSGte', a=days, b=b.const('f64', ETA_MAX), offset=dl_ok)
    kd = _map_val(fb, b, cx, _global_map(fb, b, cx, VK_RAW), fac, dl_ok)  # rules/victory.py: the kill days it needs now
    fb.op('Mov', dst=pri, src=b.const('f64', RR_P_CAMPAIGN_URG))
    fb.op('SDiv', dst=kd, a=kd, b=_ratio(fb, b, gain))
    fb.op('Sub', dst=dl, a=days, b=kd)
    fb.op('Mul', dst=dl, a=dl, b=b.const('f64', DAY))
    fb.op('Add', dst=dl, a=dl, b=now)
    fb.op('JSGte', a=dl, b=b.const('f64', 1), offset=dl_ok)
    fb.op('Mov', dst=dl, src=b.const('f64', 1))   # past already: 1 s is never 'no deadline' (0)
    fb.label(dl_ok)
    kr = fb.reg(f64)
    fb.op('Mov', dst=kr, src=b.const('f64', 0))   # default: KEYS[0] (Siege Incentives)
    for name in factions():
        nf = _uid('rnf')
        _is_fac(fb, b, cx, fac, name, nf)
        for t, _ in candidates(name, KEYS[10]):
            nx = _uid('rnx')
            fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(t)), offset=nx)
            fb.op('Mov', dst=kr, src=b.const('f64', 10))
            fb.op('JAlways', offset=post)
            fb.label(nx)
        fb.op('JAlways', offset=post)
        fb.label(nf)
    fb.label(post)
    _post_key_reg(fb, b, cx, fac, CAMPAIGN, kr, pri, dl, now)
    fb.op('JAlways', offset=done)
    fb.label(wd)
    withdraw_research_request(fb, b, cx, fac, CAMPAIGN)
    fb.label(done)


def _choam_live(fb, b, cx, fac, now, no):
    """Jump to `no` unless faction register `fac` has a live CHOAM stake plan: map CH_PLAN (rules/chstake.py `plan_stamp`: shares at
    the first line, or a stake whose path to it is paid) stamped within CH_PLAN_TTL s, AND holds at least CHOAM_REQ_MIN_SHARES
    (10%) of CHOAM shares AND at least CHOAM_REQ_MIN_SOL (2000) Solari (guards Corrino from spending 60+ days on CHOAMManipulation
    when shares or Solari are low)."""
    age = _age(fb, b, cx, _global_map(fb, b, cx, CH_PLAN), fac, now, no)
    fb.op('JSGt', a=age, b=b.const('f64', CH_PLAN_TTL), offset=no)
    u = _uid('chm')
    mkt = b.field(_state(fb, b, cx), 'choamMarket')
    fb.op('JNull', reg=mkt, offset=u)
    shr = b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, fac)
    fb.op('JSLt', a=shr, b=_ratio(fb, b, CHOAM_REQ_MIN_SHARES), offset=no)
    sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    fb.op('JSLt', a=sol, b=b.const('f64', CHOAM_REQ_MIN_SOL), offset=no)
    fb.label(u)


def _live_row(fb, b, cx, helpers, fac, st, row_map, event, field):
    """Log `event` (f, `field` = f64 register `st`) once when `st` differs from the last one logged for the faction (map `row_map`)."""
    f64 = cx.t('f64')
    lm = _global_map(fb, b, cx, row_map)
    lv, last = b.call('haxe.ds.ObjectMap.get', lm, fb.dyn(fac)), fb.reg(f64)
    fb.op('Mov', dst=last, src=b.const('f64', -1))
    nl, same = _uid('rcl'), _uid('rcs')
    fb.op('JNull', reg=lv, offset=nl)
    fb.op('SafeCast', dst=last, src=lv)
    fb.label(nl)
    fb.op('JEq', a=st, b=last, offset=same)
    b.call('haxe.ds.ObjectMap.set', lm, fb.dyn(fac), fb.dyn(st))
    _log_ev(fb, b, cx, helpers, event, [('f', fb.get(fac, 'kind')), (field, st)])
    fb.label(same)


def _choam_cut(fb, b, cx, helpers, fac, now, res):
    """The CHOAM tree is worth Knowledge only to a faction that holds or funds shares (`_choam_live`). Without a plan the two
    techs of CHOAM_TECHS in score map `res` lose RR_W, so vanilla's pick (aiWeights 20 / 25 for the Economy type, killplan
    144005: Atreides g5924 / g6401 and Harkonnen g4404 / g6009 researched both with 0 lots bought and 10 shares) never takes them;
    a pick whose own `requires` chain runs through CHOAM Integration (Veteran Crews, Spice Enlightenment) still queues it. Logs
    `rchoam` (f, plan 0 / 1) on a change."""
    f64 = cx.t('f64')
    cut, done, st = _uid('rcc'), _uid('rcd'), fb.reg(f64)
    fb.op('Mov', dst=st, src=b.const('f64', 1))
    _choam_live(fb, b, cx, fac, now, cut)
    fb.op('JAlways', offset=done)
    fb.label(cut)
    fb.op('Mov', dst=st, src=b.const('f64', 0))
    for t in CHOAM_TECHS:
        nx = _uid('rcn')
        fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, fb.string(t)), offset=nx)
        sc = fb.reg(f64)
        fb.op('SafeCast', dst=sc, src=b.call('haxe.ds.StringMap.get', res, fb.string(t)))
        fb.op('Sub', dst=sc, a=sc, b=b.const('f64', RR_W))
        b.call('haxe.ds.StringMap.set', res, fb.string(t), fb.dyn(sc))
        fb.label(nx)
    fb.label(done)
    _live_row(fb, b, cx, helpers, fac, st, CHOAM_ROW, 'rchoam', 'plan')


def _choam_request(fb, b, cx, fac, now):
    """The choam owner: with a live stake plan (`_choam_live`) the faction asks for CHOAM Support (the `dev` slot; Corrino's
    CHOAM Manipulation replaces it) at RR_P_CHOAM, no deadline, under every other owner: it pays only as shares are held
    (+0.1 Solari rate per share, -15% on the next lots). No plan: withdraw."""
    no, done = _uid('rhn'), _uid('rhd')
    _choam_live(fb, b, cx, fac, now, no)
    post_research_request(fb, b, cx, fac, CHOAM, Key('dev', 'StructuredWarehouses'), b.const('f64', RR_P_CHOAM), None, now)
    fb.op('JAlways', offset=done)
    fb.label(no)
    withdraw_research_request(fb, b, cx, fac, CHOAM)
    fb.label(done)


# ---- the pick

def _note(fb, why, code_reg):
    s = _uid('rnt')
    fb.op('JSGte', a=why, b=code_reg, offset=s)
    fb.op('Mov', dst=why, src=code_reg)
    fb.label(s)


def _chain_stats(fb, b, res, dvl, chain, slot, s):
    """(T days, n items, bad): the unresearched part of `chain` (items absent from the score map are done)."""
    tt, ns, bad = slot
    fb.op('Mov', dst=tt, src=s.f0)
    fb.op('Mov', dst=ns, src=s.f0)
    fb.op('Mov', dst=s.csc, src=s.f1)
    fb.op('Bool', dst=bad, value=False)
    for cid, growth in chain:
        skip, good = _uid('ri'), _uid('rg')
        cs = s.strs[cid]
        fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, cs), offset=skip)
        d = b.call('logic.faction.Developments.getDevelopmentDuration', dvl, cs)
        fb.op('JSGt', a=d, b=s.f0, offset=good)
        fb.op('Bool', dst=bad, value=True)
        fb.label(good)
        fb.op('Sub', dst=s.cleft, a=s.f1, b=b.call('logic.faction.Developments.getDevProgress', dvl, cs))
        fb.op('Mul', dst=d, a=d, b=s.cleft)
        fb.op('Mul', dst=d, a=d, b=s.csc)
        fb.op('Add', dst=tt, a=tt, b=d)
        fb.op('Add', dst=ns, a=ns, b=s.f1)
        fb.op('Mul', dst=s.csc, a=s.csc, b=s.growth[growth])
        fb.label(skip)
    return tt, ns, bad


class _Pick:
    """The registers the faction blocks share: the best request so far, why nothing was picked, and shared constants,
    scratch, string, and per-candidate slots reused across the 7 mutually-exclusive faction branches (keeps
    `build_research_steer`'s stack frame well under `FRAME_BUDGET`)."""

    def __init__(self, fb, b, cx):
        f64, i32, bl = cx.t('f64'), cx.t('i32'), cx.t('bool')
        self.p, self.t, self.n, self.left = (fb.reg(f64) for _ in range(4))
        self.k, self.why = fb.reg(i32), fb.reg(i32)   # candidate number + 1 (0: none); WHY code
        self.pick = fb.reg(cx.t('String'))
        self.srv = [fb.reg(i32) for _ in OWNERS]   # 1: the pick serves this owner
        self.f0 = b.const('f64', 0)
        self.f1 = b.const('f64', 1)
        self.fday = b.const('f64', DAY)
        self.fw = b.const('f64', RR_W)
        self.i0 = b.const('i32', 0)
        self.i1 = b.const('i32', 1)
        self.fk = [b.const('f64', ki) for ki in range(len(KEYS))]
        self.whyc = [b.const('i32', code) for code in range(len(WHY))]
        plans = [plan(f) for f in factions()]
        max_cands = max(len(pl) for pl in plans)
        self.ci = [b.const('i32', i + 1) for i in range(max_cands)]
        self.dleft, self.need, self.sc0, self.cleft, self.csc = (fb.reg(f64) for _ in range(5))
        for r in (self.p, self.t, self.n, self.left, self.dleft, self.need, self.sc0, self.cleft, self.csc):
            fb.op('Mov', dst=r, src=self.f0)
        for r in (self.k, self.why, *self.srv):
            fb.op('Mov', dst=r, src=self.i0)
        fb.op('Mov', dst=self.pick, src=fb.string('-'))
        self.haves = [fb.reg(bl) for _ in range(len(KEYS))]
        for h in self.haves:
            fb.op('Bool', dst=h, value=False)
        self.stats = [(fb.reg(f64), fb.reg(f64), fb.reg(bl)) for _ in range(max_cands)]
        for tt, ns, bad in self.stats:
            fb.op('Mov', dst=tt, src=self.f0)
            fb.op('Mov', dst=ns, src=self.f0)
            fb.op('Bool', dst=bad, value=False)
        devs = sorted({cid for pl in plans for _, t, ch in pl for cid, _ in ch}
                      | {t for pl in plans for _, t, _ in pl})
        self.strs = {cid: fb.string(cid) for cid in devs}
        growths = sorted({g for pl in plans for _, _, ch in pl for _, g in ch})
        self.growth = {g: _ratio(fb, b, g) for g in growths}


def _faction(fb, b, cx, fac, res, dvl, now, owners, s):
    """One faction's candidates, requests and pick (inside its `_is_fac` branch)."""
    cands = plan(fac)
    keyed = {k for k, _, _ in cands}
    for ki in range(len(KEYS)):   # a key with no source in this tree: a live request reads why `tree`
        if ki in keyed or (KEYS[ki].kind == 'dev' and KEYS[ki].res not in (None, fac)):
            continue
        for live, k, _, _ in owners:
            sk = _uid('rtr')
            fb.op('JFalse', cond=live, offset=sk)
            fb.op('JNotEq', a=k, b=s.fk[ki], offset=sk)
            _note(fb, s.why, s.whyc[WHY.index('tree')])
            fb.label(sk)
    for ki in sorted(keyed):   # key -> a source already researched (absent from the score map): never a second source
        h = s.haves[ki]
        fb.op('Bool', dst=h, value=False)
        for k, t, _ in cands:
            if k == ki:
                nxt = _uid('rhv')
                fb.op('JNotNull', reg=b.call('haxe.ds.StringMap.get', res, s.strs[t]), offset=nxt)
                fb.op('Bool', dst=h, value=True)
                fb.label(nxt)
    stats = [_chain_stats(fb, b, res, dvl, ch, s.stats[ci], s) for ci, (_, _, ch) in enumerate(cands)]
    for live, k, p, d in owners:
        for ci, (ki, t, ch) in enumerate(cands):
            tt, ns, bad = stats[ci]
            skip, nh, nb, okdl = _uid('rsk'), _uid('rnh'), _uid('rnb'), _uid('rdl')
            fb.op('JFalse', cond=live, offset=skip)
            fb.op('JNotEq', a=k, b=s.fk[ki], offset=skip)
            fb.op('JFalse', cond=s.haves[ki], offset=nh)
            _note(fb, s.why, s.whyc[WHY.index('have')])
            fb.op('JAlways', offset=skip)
            fb.label(nh)
            fb.op('JFalse', cond=bad, offset=nb)
            _note(fb, s.why, s.whyc[WHY.index('nospeed')])
            fb.op('JAlways', offset=skip)
            fb.label(nb)
            fb.op('Mov', dst=s.dleft, src=s.f0)
            fb.op('JSLte', a=d, b=s.f0, offset=okdl)   # no deadline
            fb.op('Sub', dst=s.dleft, a=d, b=now)
            fb.op('Mul', dst=s.need, a=tt, b=s.fday)
            fb.op('JSLte', a=s.need, b=s.dleft, offset=okdl)
            _note(fb, s.why, s.whyc[WHY.index('late')])
            fb.op('JAlways', offset=skip)
            fb.label(okdl)
            fb.op('JSLte', a=p, b=s.p, offset=skip)   # a lower or equal priority (an earlier owner on a tie) stays
            fb.op('Mov', dst=s.p, src=p)
            fb.op('Mov', dst=s.k, src=s.ci[ci])
            fb.op('Mov', dst=s.t, src=tt)
            fb.op('Mov', dst=s.n, src=ns)
            fb.op('Mov', dst=s.left, src=s.dleft)
            fb.label(skip)
    done = _uid('rpd')
    fb.op('JEq', a=s.k, b=s.i0, offset=done)
    for ci, (ki, t, ch) in enumerate(cands):
        nxt = _uid('rpn')
        fb.op('JNotEq', a=s.k, b=s.ci[ci], offset=nxt)
        ts = s.strs[t]
        fb.op('SafeCast', dst=s.sc0, src=b.call('haxe.ds.StringMap.get', res, ts))
        fb.op('Add', dst=s.sc0, a=s.sc0, b=s.fw)
        b.call('haxe.ds.StringMap.set', res, ts, fb.dyn(s.sc0))
        fb.op('Mov', dst=s.pick, src=ts)
        chain_ids = {i for i, _ in ch}
        for o, (live, k, _, _) in enumerate(owners):   # the owners this chain serves: their target is on it
            for kj, tj, _ in cands:
                if tj in chain_ids:
                    s2 = _uid('rsv')
                    fb.op('JFalse', cond=live, offset=s2)
                    fb.op('JNotEq', a=k, b=s.fk[kj], offset=s2)
                    fb.op('Mov', dst=s.srv[o], src=s.i1)
                    fb.label(s2)
        fb.op('Mov', dst=s.why, src=s.whyc[WHY.index('pick')])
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
    _campaign_request(fb, b, cx, 1, now, gain, res)
    _grow_request(fb, b, cx, 1, now, res)
    _passive_request(fb, b, cx, 1, now)
    _defend_request(fb, b, cx, 1, now)
    _cap_request(fb, b, cx, 1, now, res)
    _choam_cut(fb, b, cx, helpers, 1, now, res)
    _passive_cut(fb, b, cx, helpers, 1, now, res)
    _choam_request(fb, b, cx, 1, now)
    owners = [_load_owner(fb, b, cx, 1, now, o) for o in OWNERS]
    dvl = b.call('ent.Faction.get_developments', 1)
    fb.op('JNull', reg=dvl, offset='end')
    s = _Pick(fb, b, cx)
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
