"""Resource reservation (`reserve`; docs/AI-POLICY.md "Resource reservation"): a resource is kept for the highest-valued building
pick that waits on it. Generalises 271090d (`auth-build`'s hold of the Authority hall's Plascrete / Solari from lower-valued pairs).

The failure (killplan 20261218-100309, Atreides): vanilla reserves nothing for a pick that is short of resources.
`BuildingManager.checkBuildings` picks one pair by weight (`pickMapWeight` over the closure's scores), `checkAddUpgrade` answers
MissingResources and nothing happens: the pick is kept only by being picked again ~30 s later (`bpick` Main_Command every ~31 s
g848-1125, `bres` r 16 every 61 s) until `bstall` bans it after BSTALL_RES_T. Atreides' Plascrete: 5000 at g0, 3096 at g510, 409 at
g750, then 32-428 with +57-83 a day (one day = 30 s); the Command Post (1000 Solari + 500 Plascrete, vanilla score 13) waited from
g848, banned and re-picked, and the next main picks (Recruit Center, Barracks, Academy, score 0-1) after it, while fifteen village
buildings at 150 Plascrete each (Missile Battery -2, Recruitment Office -2, Airfield 1, Military Base 2, `bpick` sc; `bstart`
g855-2615) took every 150 that came in. A building's score carries no price, so a cheap pick that fits the stock goes up at once
and the dear, higher-valued one never fits. 500 Plascrete is ~8 days (~230 s) of that income: saving fits BSTALL_RES_T.

- **Record**: per faction and resource id, the score of the highest-valued pick waiting on it and when it was noted (maps `rvs` /
  `rvt`: faction -> StringMap resource id -> value). `_put` replaces it only with a score at least as high or once it is older than
  RESERVE_T. Writers: (1) `build_reserve_wait`, the checkAddUpgrade call of checkBuildings (the picked pair): MissingResources ->
  for every resource `AIController.getMissingResources` lists, noted at the pair's score (map `rsc`: the score the hold wrapper
  last saw for the pair, Upgrades -> StringMap kind -> score), provided every one can be paid within RESERVE_DAYS (shortfall / net
  production, the longest of them, at most RESERVE_DAYS and less than `_days_left`; a short resource with no net production is out of
  reach: no record), and then the pick's stall streak (`bstk`, econ's `bres` reads it after this wrapper) starts over: a pick that waits on
  income inside the horizon is not banned as stalled (BSTALL_RES_T 300 s = 10 days could never cover a 15-17 day Hall wait at +30-35
  Plascrete a day; it was tuned on the boosted testbed stock, where the wait was under a day);
  Success -> the records of the resources it cost at or below that score end (it was built). (2) rules/authbuild.py: the Authority pair, at its own
  scoring. Log `rwait` (f, k, sc, w days to pay, left days left over) per faction per 60 s.
- **Hold** (`build_reserve_hold`, the outermost score wrapper: after every bonus, so the score compared is the one the pick is
  weighted by): a pair scoring below a fresh record of a resource its cost has (data, `_spend_table`) is NaN (why `rhold`):
  lower-valued spends of that resource yield until it is paid; higher-valued ones and ties pass. A steer's flat position bonus
  (MissileBattery STAND_BONUS, Airfield AF_BONUS) orders the pick against village buildings but is not its worth here: the steer
  writes the worth (map `tdv`, kind -> value, read once by the hold in the same call) and the hold compares and notes THAT: a battery
  = vanilla score + STAND_BONUS x the share of the nearby at-war power (full from STAND_MIN_H) our cover does not hold yet, so a
  standing uncovered stack outbids a waiting main-base building and a front village with no army near yields to it (match
  20261218-182515: 9 batteries at +100 took 1350 Plascrete while Fremen's Research Center waited 2342 s); the Airfield = its vanilla
  score. Log `rhold` / `turret` carry it as `dv`. A producer that pays its own cost back inside RESERVE_DAYS (`_spend_table`: the
  Plascrete Factory, 50 for +10 a day) is not held off the resource it makes: it shortens the wait.
- **Ends**, with no timer of its own: a record lapses RESERVE_T after its last write, so the reservation ends when the pick is
  built (Success clears it at once), is no longer the best (a lower score is not written over a fresh higher one, a pick that
  is no longer picked is not noted again), cannot be paid within the days left or its production is gone (not noted), or `bstall`
  bans it (econ-score's NaN: it is never picked, so not noted again). It cannot deadlock: the pick itself and every higher-valued
  pair pass the hold, and what the pick waits on is only ever held from lower-valued spends.
- **Normal stock (killplan 20261218-112940, c563968; supersedes the horizon of the first build, the days left)**: `rwait` read `left`
  632 days, so Harkonnen / Fremen / Smugglers held Solari for a Hall / Recruit Center / Academy their Solari (< 1000, `soln` ~0) could
  never pay; RESERVE_DAYS (rules/thresholds.py) bounds it by what the income pays. A record's own kind is never held by it (`rvk`: the
  Hall's score drifted 437 -> 435 and its own record held it off Plascrete for 75 s: `rhold` k Main_AdministrativeHall hs 437). Log
  `rwait` adds rs (the resource of the longest wait), q (units short of it), st (stock), rv (vanilla reservations of it,
  `getReservedResources(rs, -1)`): q = cost - (st - rv) when vanilla's reservations hold part of the stock (the unexplained r 16 at
  sol 1748 / pc 675-739: w 4-6 days at +32 a day is ~130-190 Plascrete short of a 500 cost).
- **One ledger (killplan 20261218-112940)**: the record holds the pick's whole cost while it waits (map `rvc`, `put_cost` / the writer), not
  only what it is short of; `held` is what the other spenders read (stake `rules/choam.py`, trade gives `rules/trade.py` /
  `tradegoods.py`): they pay from stock - held. The hold wrapper still yields only to a shortfall (`rvq` > 0).
Fails safe: inner's score on error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.bscore import stage_fb
from rules.econ_util import _call_nulls, _nan_f, _sub_map, faction_limits
from rules.uhq import _days_left

RSV_S, RSV_T, RSV_SC = 'rvs', 'rvt', 'rsc'   # maps: faction -> StringMap resource id -> held score / game time it was noted; Upgrades -> StringMap kind -> last score
RSV_K = 'rvk'   # map: faction -> StringMap resource id -> kind of the pick that holds it (its own pair is never held by its own record)
RSV_C = 'rvc'   # map: faction -> StringMap resource id -> the units of it the held pick costs (written for every resource of its cost while it waits, not only the short ones; the ledger's reserved amount)
RSV_Q = 'rvq'   # map: faction -> StringMap resource id -> what the held pick is still short of (units; rules/need.py reads it as demand)
RSV_H = 'rvh'   # map: faction -> StringMap resource id -> game time the current continuous hold began (caps rhold stalls)
RSV_CD = 'rvcd' # map: faction -> StringMap resource id -> game time until which rhold is paused after a hold timeout
WATER_HOLD_EXEMPT = 14  # net Water/day below which DewCollector / WindTrap bypass Plascrete reserve-hold (matches WDEM_WATER_CLEAR)
RHOLD_MAX_T = 180      # s (6 game days): max continuous hold before releasing so village economy never freezes indefinitely
RHOLD_MAIN_MAX_T = 420 # s (14 game days): max continuous hold for Main_* / SpacingGuildBranch (eliminates premature rrel)
RHOLD_COOL_T = 90      # s (3 game days): breathing window after a hold timeout before the same resource may re-hold
PC_FACT_YIELD_Q = 180  # Plascrete shortfall at or below which PlascreteFactory yields so an almost-funded Main_* lands cleanly
SRES_SCRUB_T = 30      # s: per-faction cadence for vanilla ERRStructureBuilding ghost-sres scrub
SRES_STALE_T = 240     # s (8 game days): evict orphaned ERRStructureBuilding with no active reserve.py rwait
SRES_RM_CAP = 16       # max removeReservedResources calls per evicted entry (handles stacked count > 1)


def _spend_table():
    """[(resource id, [building ids whose first state costs it])] for every resource some building costs, except a producer of
    that resource that pays its own cost back within RESERVE_DAYS (flat output x RESERVE_DAYS > its cost: the Plascrete Factory, 50
    for +10 a day): it shortens the wait of the pick the resource is kept for, so the hold does not hold it off."""
    users = {}
    for r in game_rows('building', False):
        st = (r.get('states') or [{}])[0]
        out = {}
        for a in st.get('attributes') or []:
            if a.get('ref') == 'TRes_Prod_Flat' and not a.get('faction'):
                rs = (a.get('target') or {}).get('resource')
                out[rs] = out.get(rs, 0.0) + float(a.get('val') or 0)
        for c in st.get('cost') or []:
            if float(c.get('qty') or 0) > 0 and out.get(c.get('res'), 0.0) * RESERVE_DAYS <= float(c['qty']):
                users.setdefault(c.get('res'), set()).add(r['id'])
    return [(rid, sorted(users[rid])) for rid in (r['id'] for r in game_rows('resource', False)) if rid in users]


def _self_producers():
    """{resource id: [building ids]} for producers excluded from `_spend_table` (pay back their cost within RESERVE_DAYS,
    e.g. PlascreteFactory): they still yield when the waiting pick's shortfall <= PC_FACT_YIELD_Q so it lands cleanly."""
    out = {}
    for r in game_rows('building', False):
        st = (r.get('states') or [{}])[0]
        prod = {}
        for a in st.get('attributes') or []:
            if a.get('ref') == 'TRes_Prod_Flat' and not a.get('faction'):
                rs = (a.get('target') or {}).get('resource')
                prod[rs] = prod.get(rs, 0.0) + float(a.get('val') or 0)
        for c in st.get('cost') or []:
            if float(c.get('qty') or 0) > 0 and prod.get(c.get('res'), 0.0) * RESERVE_DAYS > float(c['qty']):
                out.setdefault(c.get('res'), set()).add(r['id'])
    return {rid: sorted(ks) for rid, ks in out.items()}


def ai_prio():
    """{building id: the aiPrio vanilla's `checkAddUpgrade` holds the pick to} (data `building` props.aiPrio; every `Main_*` row MAIN_AIPRIO,
    which patches/data.json sets): reservations of a priority strictly above it count against the pick (`getReservedResources`)."""
    out = {}
    for r in game_rows('building', False):
        pr = (r.get('props') or {}).get('aiPrio')
        if str(r['id']).startswith('Main_'):
            pr = MAIN_AIPRIO
        if pr:
            out[r['id']] = int(pr)
    return out


def _sub(fb, b, cx, name, key):
    return _sub_map(fb, b, cx, name, key)


def rec_maps(fb, b, cx, fac):
    """(score map, time map): faction `fac`'s StringMaps resource id -> held score / game time it was noted."""
    return _sub(fb, b, cx, RSV_S, fac), _sub(fb, b, cx, RSV_T, fac)


def kind_map(fb, b, cx, fac):
    """Faction `fac`'s StringMap resource id -> kind of the pick that wrote the record."""
    return _sub(fb, b, cx, RSV_K, fac)


def qty_map(fb, b, cx, fac):
    """Faction `fac`'s StringMap resource id -> the units the held pick is still short of (written with the score, same lifetime)."""
    return _sub(fb, b, cx, RSV_Q, fac)


def cost_map(fb, b, cx, fac):
    """Faction `fac`'s StringMap resource id -> the units of it the held pick costs (record lifetime: `rvt`)."""
    return _sub(fb, b, cx, RSV_C, fac)


def start_map(fb, b, cx, fac):
    """Faction `fac`'s StringMap resource id -> game time the current continuous hold began (`rvh`)."""
    return _sub(fb, b, cx, RSV_H, fac)


def cool_map(fb, b, cx, fac):
    """Faction `fac`'s StringMap resource id -> game time until which rhold is paused after a timeout (`rvcd`)."""
    return _sub(fb, b, cx, RSV_CD, fac)


def held(fb, b, cx, fac, rid, dst):
    """dst (f64 reg) = the units of resource id `rid` (str) that a fresh record's pick holds for itself (map `rvc`), else 0: the
    ledger every other spender reads (docs/AI-POLICY.md "Resource reservation"): it pays from stock - held, as the picks below the
    record already yield (`build_reserve_hold`). Records of a faction `fac` (register or object)."""
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    u = _uid('hld')
    key = fb.string(rid)
    cv = b.call('haxe.ds.StringMap.get', cost_map(fb, b, cx, fac), key)
    fb.op('JNull', reg=cv, offset=u)
    tv = b.call('haxe.ds.StringMap.get', rec_maps(fb, b, cx, fac)[1], key)
    fb.op('JNull', reg=tv, offset=u)
    age = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=age, src=tv)
    fb.op('Sub', dst=age, a=b.field(_state(fb, b, cx), 'time'), b=age)
    fb.op('JSGt', a=age, b=b.const('f64', RESERVE_T), offset=u)
    fb.op('SafeCast', dst=dst, src=cv)
    fb.label(u)


def reach_net(fb, b, cx, fac, ri, dst):
    """dst (f64 reg) = the net production a day of resource index `ri` that "payable within RESERVE_DAYS" divides the shortfall by:
    `getCachedResNetProd`, but for Solari the structural net (`solcarry.solari_carry`: the lower of two time-weighted means). The
    instant net swung -102 .. +168 within 30 s (125938 Harkonnen), so a pick ranked and held on a plus pass and was unranked, with its
    hold lapsed, on the next minus one (153731 Harkonnen: `rwait` Main_Command / Main_FusionPlant every 60 s but the held pot was
    spent between passes)."""
    fb.op('Mov', dst=dst, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', ri)))
    if ri == RES_SOLARI:
        from rules.solcarry import solari_carry   # local: solcarry reads this module's ledger
        net, _, _ = solari_carry(fb, b, cx, fac)
        fb.op('Mov', dst=dst, src=net)


def put_cost(fb, b, cx, fac, cost, rids, kind, score, now):
    """The record of a pick that waits (authbuild, mainrank: `cost` = [(resource index, qty)] constants): when it is short of
    any resource, every resource of its cost is noted at `score` (`put`): the units still short in `rvq` (0 for one the stock
    covers: the hold wrapper yields only to a shortfall) and the cost in `rvc` (what the ledger keeps back). Nothing for a pick the stock pays."""
    hsm, htm = rec_maps(fb, b, cx, fac)
    hqm, hkm, hcm = qty_map(fb, b, cx, fac), kind_map(fb, b, cx, fac), cost_map(fb, b, cx, fac)
    hhm, hcdm = start_map(fb, b, cx, fac), cool_map(fb, b, cx, fac)
    go, done = _uid('pcg'), _uid('pcd')
    for ri, qty in cost:
        fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', ri)), b=b.const('f64', qty), offset=go)
    fb.op('JAlways', offset=done)
    fb.label(go)
    for ri, qty in cost:
        short = fb.reg(cx.t('f64'))
        fb.op('Sub', dst=short, a=b.const('f64', qty), b=b.call('ent.Faction.getResource', fac, b.const('i32', ri)))
        ok = _uid('pck')
        fb.op('JSGte', a=short, b=b.const('f64', 0), offset=ok)
        fb.op('Mov', dst=short, src=b.const('f64', 0))
        fb.label(ok)
        put(fb, b, cx, hsm, htm, hqm, hkm, fb.string(rids[ri]), kind, score, short, now, hcm, b.const('f64', qty),
            hhm=hhm, hcdm=hcdm)
    fb.label(done)


def put(fb, b, cx, hsm, htm, hqm, hkm, key, kind, score, qty, now, hcm=None, cost=None, hhm=None, hcdm=None, keep_hhm=False):
    """Note `score` as the held score of resource id `key` (String reg) at time `now`, `qty` (f64 reg: what the pick is still
    short of) in `hqm` and `kind` (String reg) in `hkm`, unless a fresh record of a higher score stands. The record's own pick
    (same kind) always replaces it: its score drifts down by the day (days left, Hegemony weight), and a lower score must not
    leave the older, higher note standing to hold the pick off its own resource (`rhold` k Main_AdministrativeHall sc 435 hs 437).
    `hcm` / `cost` (f64): the pick's cost of the resource, noted with it (`held`).
    `hhm` (`rvh`): preserves the continuous hold start time across refreshes; `hcdm` (`rvcd`): skips re-locking during cooldown;
    `keep_hhm`: when writing zero-shortfall `cost` rows before `miss` rows, keep active `hhm` intact while clearing stale expired entries."""
    go, skip = _uid('rpt'), _uid('rpk')
    if hcdm is not None:
        cdv = b.call('haxe.ds.StringMap.get', hcdm, key)
        ncd = _uid('rpc')
        fb.op('JNull', reg=cdv, offset=ncd)
        cdf = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=cdf, src=cdv)
        fb.op('JSLt', a=now, b=cdf, offset=skip)
        fb.label(ncd)
    fresh = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fresh, value=False)
    cur = b.call('haxe.ds.StringMap.get', hsm, key)
    fb.op('JNull', reg=cur, offset=go)
    ct = b.call('haxe.ds.StringMap.get', htm, key)
    fb.op('JNull', reg=ct, offset=go)
    age, hv, hk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('String'))
    fb.op('SafeCast', dst=age, src=ct)
    fb.op('Sub', dst=age, a=now, b=age)
    fb.op('JSGt', a=age, b=b.const('f64', RESERVE_T), offset=go)
    fb.op('Bool', dst=fresh, value=True)
    hkd = b.call('haxe.ds.StringMap.get', hkm, key)
    nok = _uid('rpn')
    fb.op('JNull', reg=hkd, offset=nok)
    fb.op('SafeCast', dst=hk, src=hkd)
    fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(hk)), b=b.const('i32', 0), offset=go)
    fb.label(nok)
    fb.op('SafeCast', dst=hv, src=cur)
    fb.op('JSLt', a=score, b=hv, offset=skip)
    fb.label(go)
    b.call('haxe.ds.StringMap.set', hsm, key, fb.dyn(score))
    b.call('haxe.ds.StringMap.set', htm, key, fb.dyn(now))
    b.call('haxe.ds.StringMap.set', hqm, key, fb.dyn(qty))
    b.call('haxe.ds.StringMap.set', hkm, key, fb.dyn(kind))
    if hcm is not None:
        b.call('haxe.ds.StringMap.set', hcm, key, fb.dyn(cost))
    if hhm is not None:
        hh_done = _uid('rhh')
        if keep_hhm:
            fb.op('JTrue', cond=fresh, offset=hh_done)
            b.call('haxe.ds.StringMap.remove', hhm, key)
        else:
            hh_set = _uid('rhs')
            fb.op('JSGt', a=qty, b=b.const('f64', 0), offset=hh_set)
            b.call('haxe.ds.StringMap.remove', hhm, key)
            fb.op('JAlways', offset=hh_done)
            fb.label(hh_set)
            fb.op('JFalse', cond=fresh, offset=hh_set + 'w')
            fb.op('JNotNull', reg=b.call('haxe.ds.StringMap.get', hhm, key), offset=hh_done)
            fb.label(hh_set + 'w')
            b.call('haxe.ds.StringMap.set', hhm, key, fb.dyn(now))
        fb.label(hh_done)
    fb.label(skip)


def _for_entries(fb, b, cx, arr, body):
    """Loop over `arr` ([{res, qty}], non-null) and emit `body(rs, q)` once (avoids 77x unrolling when resource index is unused)."""
    i, rs, q = fb.reg(cx.t('i32')), fb.reg(cx.t('String')), fb.reg(cx.t('f64'))
    top, done = _uid('ret'), _uid('red')
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(top)
    fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=done)
    it = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=it, offset=top)
    fb.op('DynGet', dst=rs, obj=it, field=cx.s('res'))
    fb.op('DynGet', dst=q, obj=it, field=cx.s('qty'))
    fb.op('JNull', reg=rs, offset=top)
    body(rs, q)
    fb.op('JAlways', offset=top)
    fb.label(done)


def _each_missing(fb, b, cx, miss, rids, body):
    """Loop over `miss` (AIController.getMissingResources: [{res, qty}], non-null): for each entry whose resource is one of
    `rids`, emit body(resource index, resource id, qty reg) in the entry's own block."""
    i, rs, q = fb.reg(cx.t('i32')), fb.reg(cx.t('String')), fb.reg(cx.t('f64'))
    top, done = _uid('rmt'), _uid('rmd')
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(top)
    fb.op('JSGte', a=i, b=b.field(miss, 'length'), offset=done)
    it = b.call('hl.types.ArrayObj.getDyn', miss, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=it, offset=top)
    fb.op('DynGet', dst=rs, obj=it, field=cx.s('res'))
    fb.op('DynGet', dst=q, obj=it, field=cx.s('qty'))
    fb.op('JNull', reg=rs, offset=top)
    for ri, rid in enumerate(rids):
        nx = _uid('rmn')
        fb.op('JNotEq', a=b.call('String.__compare', rs, fb.dyn(fb.string(rid))), b=b.const('i32', 0), offset=nx)
        body(ri, rid, q)
        fb.op('JAlways', offset=top)
        fb.label(nx)
    fb.op('JAlways', offset=top)
    fb.label(done)


def build_reserve_wait(cx, helpers, new_ids, cau):
    """Wrapper for the checkAddUpgrade call of checkBuildings (the picked pair; econ's `bres` wrapper calls it instead of `cau`):
    vanilla's answer first, outside the trap, then the record's writer (module doc). Same signature and result as
    checkAddUpgrade; the answer is returned unchanged, on error too."""
    ft = cx.code.types[cau.type.value].definition
    args = [a.value for a in ft.args]
    rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[ft.ret.value].definition.constructs]
    fb = FB(cx, args, ft.ret.value, fun_type=cau.type.value)
    b = B(fb)
    r = fb.reg(ft.ret.value)
    fb.op('CallN', dst=r, fun=cau.findex.value, args=list(range(len(args))))  # vanilla, outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=r)
    fb.op('JEq', a=ri, b=b.const('i32', rnames.index('Success')), offset='gate')
    fb.op('JNotEq', a=ri, b=b.const('i32', rnames.index('MissingResources')), offset='end')
    fb.label('gate')
    se = b.cast(b.field(0, 'entity'), 'ent.Entity')
    fb.op('JNull', reg=se, offset='end')
    fac = b.call('ent.Entity.get_owner', se)
    fb.op('JNull', reg=fac, offset='end')
    now, score, worst, days, eff = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    sv = b.call('haxe.ds.StringMap.get', _sub(fb, b, cx, RSV_SC, 0), 1)   # the score the hold wrapper last saw for the pair
    fb.op('JNull', reg=sv, offset='end')
    fb.op('SafeCast', dst=score, src=sv)
    hsm, htm = rec_maps(fb, b, cx, fac)
    hqm = qty_map(fb, b, cx, fac)
    hkm = kind_map(fb, b, cx, fac)
    hcm = cost_map(fb, b, cx, fac)
    hhm = start_map(fb, b, cx, fac)
    hcdm = cool_map(fb, b, cx, fac)
    rids = [x['id'] for x in game_rows('resource', False)]
    gc = cx.fn('logic.Upgrades.getCost')
    gcn = []
    for t_ in [a.value for a in cx.code.types[gc.type.value].definition.args][2:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        gcn.append(r_)
    cost = fb.reg(cx.code.types[gc.type.value].definition.ret.value)
    fb.op('CallN', dst=cost, fun=gc.findex.value, args=[0, 1] + gcn)
    fb.op('JNull', reg=cost, offset='end')
    fb.op('JEq', a=ri, b=b.const('i32', rnames.index('Success')), offset='built')
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset='end')
    ks = 1   # the kind (a String argument of checkAddUpgrade)
    pr, pdone = fb.reg(cx.t('i32')), _uid('rpd')   # the pick's own priority: vanilla's check counts the reservations above it (no aiPrio = 0)
    fb.op('Mov', dst=pr, src=b.const('i32', 0))
    for kid_, p_ in sorted(ai_prio().items()):
        pnx = _uid('rpn')
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(kid_))), b=b.const('i32', 0), offset=pnx)
        fb.op('Mov', dst=pr, src=b.const('i32', p_))
        fb.op('JAlways', offset=pdone)
        fb.label(pnx)
    fb.label(pdone)
    miss = b.call('logic.ai.AIController.getMissingResources', ctl, cost, fb.dyn(pr))
    fb.op('JNull', reg=miss, offset='end')
    fb.op('JSLte', a=b.field(miss, 'length'), b=b.const('i32', 0), offset='end')
    # every short resource must be payable from its production within RESERVE_DAYS (and the days left), else nothing is held
    # for the pick and its wait is not excused from the stall ban
    fb.op('Mov', dst=worst, src=b.const('f64', 0))
    wq, wst, wrs = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('String'))   # the longest wait's resource: units short, stock, id
    fb.op('Mov', dst=wq, src=b.const('f64', 0))
    fb.op('Mov', dst=wst, src=b.const('f64', 0))
    fb.op('Mov', dst=wrs, src=fb.string(''))

    inc = fb.reg(cx.t('f64'))   # 1 once a short resource waits on income (not only on other picks' reservations)
    fb.op('Mov', dst=inc, src=b.const('f64', 0))

    def pay(i, rid, q):
        w, nxt = fb.reg(cx.t('f64')), _uid('rwn')
        # a resource the stock covers (shortfall within the reservations above the pick's priority) is not waited for: its income
        # pays nothing of it; the pick waits on another pick's reservation (153731 Atreides: FuelCellFactory cost 130 at stock 419-492,
        # rp 400 = the Refinery's reservation: q 57-132, a record + a reset stall streak for ~630 s that held lower picks)
        rmp = b.field(ctl, 'resourceManager')
        fb.op('JNull', reg=rmp, offset=nxt + 'c')
        rpq = b.call('logic.ai.ResourceManager.getReservedResources', rmp, fb.string(rid), pr)
        fb.op('JSGt', a=q, b=rpq, offset=nxt + 'c')
        fb.op('JAlways', offset=nxt)
        fb.label(nxt + 'c')
        net = fb.reg(cx.t('f64'))
        reach_net(fb, b, cx, fac, i, net)
        fb.op('JSLte', a=net, b=b.const('f64', 0), offset='end')
        fb.op('Mov', dst=inc, src=b.const('f64', 1))
        fb.op('SDiv', dst=w, a=q, b=net)
        fb.op('JSLte', a=w, b=worst, offset=nxt)
        fb.op('Mov', dst=worst, src=w)
        fb.op('Mov', dst=wq, src=q)
        fb.op('Mov', dst=wst, src=b.call('ent.Faction.getResource', fac, b.const('i32', i)))
        fb.op('Mov', dst=wrs, src=fb.string(rid))
        fb.label(nxt)
    _each_missing(fb, b, cx, miss, rids, pay)
    fb.op('JSLte', a=inc, b=b.const('f64', 0), offset='end')   # short only by reservations: no record, no stall excuse
    _days_left(fb, b, cx, days)
    fb.op('Sub', dst=eff, a=days, b=worst)
    fb.op('JSLte', a=eff, b=b.const('f64', 0), offset='end')
    from rules.mainrank import reach_days   # local: mainrank imports this module
    horizon = fb.reg(cx.t('f64'))
    reach_days(fb, b, cx, fac, ks, horizon)   # RESERVE_DAYS; the Command Post at the CP cap: the days left
    fb.op('JSGt', a=worst, b=horizon, offset='end')   # the income does not support it: not held, stalls as before
    zero = b.const('f64', 0)
    hkr, hkq = fb.reg(cx.t('String')), _uid('rhq')   # who held the longest-wait resource before this write (rwait `hk`; '' = none)
    fb.op('Mov', dst=hkr, src=fb.string(''))
    hkg = b.call('haxe.ds.StringMap.get', hkm, wrs)
    fb.op('JNull', reg=hkg, offset=hkq)
    fb.op('SafeCast', dst=hkr, src=hkg)
    fb.label(hkq)
    # every resource of the cost is held, the stock that covers it too (units short 0, the cost in `rvc`); then the short ones
    # carry their shortfall (the pick's own record is replaced: `put`; `keep_hhm=True` on `cost` keeps active start time while clearing stale entries)
    _for_entries(fb, b, cx, cost, lambda rs, c: put(fb, b, cx, hsm, htm, hqm, hkm, rs, ks, score, zero, now, hcm, c, hhm=hhm, hcdm=hcdm, keep_hhm=True))
    _for_entries(fb, b, cx, miss, lambda rs, q: put(fb, b, cx, hsm, htm, hqm, hkm, rs, ks, score, q, now, hhm=hhm, hcdm=hcdm))
    # a pick that waits on income inside the horizon is not stalled: its streak (map `bstk`, rules/econ.py `bres`, which reads it
    # after this wrapper) starts over, as at Success
    b.call('haxe.ds.StringMap.remove', _sub(fb, b, cx, 'bstk', 0), 1)
    rsv = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rsv, src=b.const('f64', 0))
    rm = b.field(ctl, 'resourceManager')
    nrm = _uid('rwr')
    fb.op('JNull', reg=rm, offset=nrm)
    fb.op('Mov', dst=rsv, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, wrs, b.const('i32', -1)))
    fb.label(nrm)
    rpv = fb.reg(cx.t('f64'))   # vanilla's reservations above the pick's own priority (`ai_prio`): the ones its checkAddUpgrade counts against it
    fb.op('Mov', dst=rpv, src=b.const('f64', 0))
    nrp = _uid('rwp')
    fb.op('JNull', reg=rm, offset=nrp)
    fb.op('Mov', dst=rpv, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, wrs, pr))
    fb.label(nrp)
    _throttle(fb, b, cx, 'rwait', fac, 60, 'end')
    _log_ev(fb, b, cx, helpers, 'rwait', [('f', fb.get(fac, 'kind')), ('k', 1), ('sc', score), ('w', worst), ('left', eff),
                                          ('rs', wrs), ('q', wq), ('st', wst), ('rv', rsv), ('hk', hkr), ('rp', rpv)])
    fb.op('JAlways', offset='end')
    fb.label('built')

    def clear(rs, q):   # the resources it cost: a record at or below its score ends (a higher-valued pick still waits)
        nxt = _uid('rbn')
        hv = b.call('haxe.ds.StringMap.get', hsm, rs)
        fb.op('JNull', reg=hv, offset=nxt)
        h = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=h, src=hv)
        fb.op('JSGt', a=h, b=score, offset=nxt)
        for dm_ in (hsm, htm, hqm, hkm, hcm, hhm, hcdm):
            b.call('haxe.ds.StringMap.remove', dm_, rs)
        fb.label(nxt)
    _for_entries(fb, b, cx, cost, clear)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    new_ids.add(w)
    return w


def build_reserve_hold(cx, helpers, new_ids):
    """Outermost leaf building-score stage for getBuildingStructureScore (pair {s, k}, f, context, noStocks, score) -> f64,
    invoked last by rules/bscore.py. Keeps the pair's score for the wait writer (map `rsc`) and makes the pair NaN while
    a fresh record of a resource it costs scores above it (log `rhold`: f, k, sc, res, hs). Fails safe: incoming score on error."""
    fb, b, res = stage_fb(cx)
    spend = _spend_table()
    selfp = _self_producers()
    guard = fb.try_()
    fb.op('JSGte', a=res, b=b.const('f64', -(1 << 30)), offset='real')  # NaN = not buildable: kept
    fb.op('JAlways', offset='end')
    fb.label('real')
    fb.op('JNull', reg=1, offset='end')
    so = fb.get(0, 's')
    fb.op('JNull', reg=so, offset='end')
    k = fb.get(0, 'k')
    fb.op('JNull', reg=k, offset='end')
    ks = b.cast(k, 'String')
    cmp_ = fb.reg(cx.t('f64'))   # the worth the pair is held and noted by: its score, or the worth a steer's flat position bonus left out (map `tdv`)
    fb.op('Mov', dst=cmp_, src=res)
    s = b.cast(so, 'ent.Structure')
    fb.op('JNull', reg=s, offset='chk')
    up = b.field(s, 'upgrades')
    fb.op('JNull', reg=up, offset='chk')
    tdm = _sub(fb, b, cx, 'tdv', up)
    tdg = b.call('haxe.ds.StringMap.get', tdm, ks)
    fb.op('JNull', reg=tdg, offset='tdn')
    fb.op('SafeCast', dst=cmp_, src=tdg)
    b.call('haxe.ds.StringMap.remove', tdm, ks)   # written by the steer in this same call: read once
    fb.label('tdn')
    b.call('haxe.ds.StringMap.set', _sub(fb, b, cx, RSV_SC, up), ks, fb.dyn(cmp_))
    fb.label('chk')
    now, hs, age = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    hsm, htm = rec_maps(fb, b, cx, 1)
    hkm = kind_map(fb, b, cx, 1)
    hqm = qty_map(fb, b, cx, 1)
    hcm = cost_map(fb, b, cx, 1)
    hhm = start_map(fb, b, cx, 1)
    hcdm = cool_map(fb, b, cx, 1)
    hq, hst, cd_end, hmax = (fb.reg(cx.t('f64')) for _ in range(4))
    hrs, hk = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    main_pre, sgb_k = fb.string('Main_'), fb.string('SpacingGuildBranch')
    for rid, users in spend:
        nxt = _uid('rhn')
        rkey = fb.string(rid)
        hv = b.call('haxe.ds.StringMap.get', hsm, rkey)
        fb.op('JNull', reg=hv, offset=nxt)
        ht = b.call('haxe.ds.StringMap.get', htm, rkey)
        fb.op('JNull', reg=ht, offset=nxt)
        fb.op('SafeCast', dst=age, src=ht)
        fb.op('Sub', dst=age, a=now, b=age)
        fb.op('JSGt', a=age, b=b.const('f64', RESERVE_T), offset=nxt)   # lapsed: the pick is built, gone, banned or out of reach
        hqd = b.call('haxe.ds.StringMap.get', hqm, rkey)
        fb.op('JNull', reg=hqd, offset=nxt)
        fb.op('SafeCast', dst=hq, src=hqd)
        fb.op('JSLte', a=hq, b=b.const('f64', 0), offset=nxt)   # the stock covers it for the pick: only a shortfall holds a pair off (the ledger's `held` keeps the rest back from the other spenders)
        hkd = b.call('haxe.ds.StringMap.get', hkm, rkey)
        # Release a stalled hold after RHOLD_MAIN_MAX_T (Main_* / SpacingGuildBranch) or RHOLD_MAX_T (village buildings)
        hhv = b.call('haxe.ds.StringMap.get', hhm, rkey)
        hok = _uid('rht')
        fb.op('JNull', reg=hhv, offset=hok)
        fb.op('SafeCast', dst=hst, src=hhv)
        fb.op('Sub', dst=hst, a=now, b=hst)
        fb.op('Mov', dst=hmax, src=b.const('f64', RHOLD_MAX_T))
        hmx = _uid('rhm')
        fb.op('JNull', reg=hkd, offset=hmx)
        fb.op('SafeCast', dst=hk, src=hkd)
        fb.op('JTrue', cond=b.call('$StringTools.startsWith', hk, main_pre), offset=hmx + 'l')
        fb.op('JNotEq', a=b.call('String.__compare', hk, fb.dyn(sgb_k)), b=b.const('i32', 0), offset=hmx)
        fb.label(hmx + 'l')
        fb.op('Mov', dst=hmax, src=b.const('f64', RHOLD_MAIN_MAX_T))
        fb.label(hmx)
        fb.op('JSLte', a=hst, b=hmax, offset=hok)
        for dm_ in (hsm, htm, hqm, hkm, hcm, hhm):
            b.call('haxe.ds.StringMap.remove', dm_, rkey)
        fb.op('Add', dst=cd_end, a=now, b=b.const('f64', RHOLD_COOL_T))
        b.call('haxe.ds.StringMap.set', hcdm, rkey, fb.dyn(cd_end))
        _throttle(fb, b, cx, 'rrel', 1, 60, nxt)
        _log_ev(fb, b, cx, helpers, 'rrel', [('f', fb.get(1, 'kind')), ('res', rkey), ('for', hst)])
        fb.op('JAlways', offset=nxt)
        fb.label(hok)
        nok = _uid('rhk')
        fb.op('JNull', reg=hkd, offset=nok)
        fb.op('SafeCast', dst=hk, src=hkd)
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(hk)), b=b.const('i32', 0), offset=nxt)   # its own record: never held by it
        fb.label(nok)
        fb.op('SafeCast', dst=hs, src=hv)
        fb.op('JSGte', a=cmp_, b=hs, offset=nxt)    # worth at least the waiting pick: not held
        if rid == 'Plascrete':
            # Exempt DewCollector / WindTrap from Plascrete holds during Water emergencies (net Water < WATER_HOLD_EXEMPT)
            w_ok = _uid('rhw')
            fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_WATER)),
                  b=b.const('f64', WATER_HOLD_EXEMPT), offset=w_ok)
            for wk_ in ('DewCollector', 'WindTrap'):
                fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(wk_))), b=b.const('i32', 0), offset=nxt)
            fb.label(w_ok)
        fb.op('Mov', dst=hrs, src=rkey)
        for i in users:
            fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(i))), b=b.const('i32', 0), offset='hit')
        if rid in selfp:
            # Self-producers (PlascreteFactory) yield once the waiting pick is almost funded (shortfall <= PC_FACT_YIELD_Q)
            fb.op('JSGt', a=hq, b=b.const('f64', PC_FACT_YIELD_Q), offset=nxt)
            for sp_ in selfp[rid]:
                fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(sp_))), b=b.const('i32', 0), offset='hit')
        fb.label(nxt)
    fb.op('JAlways', offset='end')
    fb.label('hit')
    _throttle(fb, b, cx, 'rhold', 1, 60, 'nan')
    _log_ev(fb, b, cx, helpers, 'rhold', [('f', fb.get(1, 'kind')), ('k', k), ('sc', res), ('dv', cmp_), ('res', hrs), ('hs', hs)])
    fb.label('nan')
    fb.op('Mov', dst=res, src=_nan_f(fb, b, cx))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return w


def build_sres_scrub(cx, helpers):
    """aimod_sres_scrub(mil, dt), tick chain, every SRES_SCRUB_T s per faction: scrub orphaned vanilla
    `ERRStructureBuilding(s, kind)` entries from `ctrl.resourceManager.newReservedResources` (Matches #79 & #80:
    duplicate SpacingGuildBranch reservations stayed alive forever once another village finished it, leaking sres=500-1000).
    Evicts via `ResourceManager.removeReservedResources` when ANY of:
    1. `s == null` or `s.isDead()` or `s.owner != fac` (structure lost/destroyed);
    2. `kind == null` or `s` already has `kind` built/in-progress (`logic.Upgrades.getKind(s.upgrades, kind) != null`);
    3. `kind` has a CDB `factionLimit >= 1` (`SpacingGuildBranch`, `Main_*`, wonders, ...) and `fac` already hit it;
    4. Reservation stayed >= SRES_STALE_T (240 s) since first-seen (`srseen` per-faction ObjectMap) with no matching
       active `reserve.py` `rwait` (`rvt`/`rvq`/`rvk`), letting vanilla re-reserve legitimately if still desired.
    Logs `rrel` (f, res, for) once per scrub pass that evicts >= 1 entry (reuses existing schema)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctl = b.field(0, 'controller')
    fb.op('JNull', reg=ctl, offset='end')
    fac = b.field(ctl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    _throttle(fb, b, cx, 'srscr', fac, SRES_SCRUB_T, 'end')
    rm = b.field(ctl, 'resourceManager')
    fb.op('JNull', reg=rm, offset='end')
    arr = b.field(rm, 'newReservedResources')
    fb.op('JNull', reg=arr, offset='end')
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    alen = b.field(arr, 'length')
    fb.op('JSGt', a=alen, b=zi, offset='has_res')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'srseen'), fb.dyn(fac))
    fb.op('JAlways', offset='end')
    fb.label('has_res')
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    srseen = _fac_map(fb, b, cx, 'srseen', fac)
    _, htm = rec_maps(fb, b, cx, fac)
    hqm = qty_map(fb, b, cx, fac)
    hkm = kind_map(fb, b, cx, fac)
    err_t = cx.t('logic.ai.EReservedResourceSource')
    err_sb_idx = [c_.name.resolve(cx.code) for c_ in cx.code.types[err_t].definition.constructs].index('ERRStructureBuilding')
    evict = _new_array(fb, b, cx)
    i, eidx, fl_lim, nev = (fb.reg(cx.t('i32')) for _ in range(4))
    for r_ in (i, eidx, fl_lim, nev):
        fb.op('Mov', dst=r_, src=zi)
    src_e = fb.reg(err_t)
    st = fb.reg(cx.t('ent.Structure'))
    se = fb.reg(cx.t('ent.Entity'))
    bk, res_s, rks = (fb.reg(cx.t('String')) for _ in range(3))
    for r_ in (src_e, st, se, bk, res_s, rks):
        fb.op('Null', dst=r_)
    rs_safe, log_res = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    qmark = fb.string('?')
    fb.op('Mov', dst=rs_safe, src=qmark)
    fb.op('Mov', dst=log_res, src=qmark)
    fseen, age_f, log_age, rtf, rqf = (fb.reg(cx.t('f64')) for _ in range(5))
    for r_ in (fseen, age_f, log_age, rtf, rqf):
        fb.op('Mov', dst=r_, src=zero)
    flims = sorted(faction_limits().items())
    b.loop_head('lp')
    fb.op('JSGte', a=i, b=alen, offset='lp_done')
    it = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=it, offset='lp')
    fb.op('DynGet', dst=src_e, obj=it, field=cx.s('src'))
    fb.op('JNull', reg=src_e, offset='lp')
    fb.op('EnumIndex', dst=eidx, value=src_e)
    fb.op('JNotEq', a=eidx, b=b.const('i32', err_sb_idx), offset='lp')
    fb.op('EnumField', dst=st, value=src_e, construct=err_sb_idx, field=0)
    fb.op('EnumField', dst=bk, value=src_e, construct=err_sb_idx, field=1)
    fb.op('DynGet', dst=res_s, obj=it, field=cx.s('res'))
    fb.op('Mov', dst=rs_safe, src=qmark)
    fb.op('JNull', reg=res_s, offset='rs_ok')
    fb.op('Mov', dst=rs_safe, src=res_s)
    fb.label('rs_ok')
    sv = b.call('haxe.ds.ObjectMap.get', srseen, fb.dyn(it))
    fb.op('JNull', reg=sv, offset='seen_new')
    fb.op('SafeCast', dst=fseen, src=sv)
    fb.op('Sub', dst=age_f, a=now, b=fseen)
    fb.op('JSGte', a=age_f, b=zero, offset='seen_ok')
    fb.label('seen_new')
    b.call('haxe.ds.ObjectMap.set', srseen, fb.dyn(it), fb.dyn(now))
    fb.op('Mov', dst=age_f, src=zero)
    fb.label('seen_ok')
    # 1. Structure lost, destroyed, or changed owner
    fb.op('JNull', reg=st, offset='evict_hit')
    fb.op('JTrue', cond=b.call('ent.Structure.isDead', st), offset='evict_hit')
    fb.op('Mov', dst=se, src=st)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', se), b=fac, offset='evict_hit')
    # 2. Building already built or in-progress on s
    fb.op('JNull', reg=bk, offset='evict_hit')
    up = b.field(st, 'upgrades')
    fb.op('JNull', reg=up, offset='chk_uniq')
    ku = _call_nulls(fb, cx, 'logic.Upgrades.getKind', [up, bk])
    fb.op('JNotNull', reg=ku, offset='evict_hit')
    # 3. Faction-limited building (SpacingGuildBranch, Main_*, wonders, ...) already at CDB factionLimit
    fb.label('chk_uniq')
    fb.op('Mov', dst=fl_lim, src=zi)
    for bid_, fl_ in flims:
        nx = _uid('sfl')
        fb.op('JNotEq', a=b.call('String.__compare', bk, fb.dyn(fb.string(bid_))), b=zi, offset=nx)
        fb.op('Mov', dst=fl_lim, src=b.const('i32', fl_))
        fb.op('JAlways', offset='fl_chk')
        fb.label(nx)
    fb.op('JAlways', offset='chk_stale')
    fb.label('fl_chk')
    fcnt = _call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [fac, bk])
    fb.op('JSGte', a=fcnt, b=fl_lim, offset='evict_hit')
    # 4. Stale reservation (>= SRES_STALE_T) without a matching active reserve.py rwait
    fb.label('chk_stale')
    fb.op('JSLt', a=age_f, b=b.const('f64', SRES_STALE_T), offset='lp')
    fb.op('JNull', reg=res_s, offset='evict_hit')
    rtv = b.call('haxe.ds.StringMap.get', htm, res_s)
    fb.op('JNull', reg=rtv, offset='evict_hit')
    fb.op('SafeCast', dst=rtf, src=rtv)
    fb.op('Sub', dst=rtf, a=now, b=rtf)
    fb.op('JSGt', a=rtf, b=b.const('f64', RESERVE_T), offset='evict_hit')
    rqv = b.call('haxe.ds.StringMap.get', hqm, res_s)
    fb.op('JNull', reg=rqv, offset='evict_hit')
    fb.op('SafeCast', dst=rqf, src=rqv)
    fb.op('JSLte', a=rqf, b=zero, offset='evict_hit')
    rkv = b.call('haxe.ds.StringMap.get', hkm, res_s)
    fb.op('JNull', reg=rkv, offset='evict_hit')
    fb.op('SafeCast', dst=rks, src=rkv)
    fb.op('JEq', a=b.call('String.__compare', rks, fb.dyn(bk)), b=zi, offset='lp')
    fb.label('evict_hit')
    b.call('haxe.ds.ObjectMap.remove', srseen, fb.dyn(it))
    b.call('hl.types.ArrayObj.push', evict, fb.dyn(src_e))
    fb.op('Mov', dst=log_res, src=rs_safe)
    fb.op('Mov', dst=log_age, src=age_f)
    fb.op('Incr', dst=nev)
    fb.op('JAlways', offset='lp')
    fb.label('lp_done')
    fb.op('JSLte', a=nev, b=zi, offset='end')
    ei, rc = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    esrc = fb.reg(err_t)
    fb.op('Mov', dst=ei, src=zi)
    fb.op('Mov', dst=rc, src=zi)
    fb.op('Null', dst=esrc)
    ev_len = b.field(evict, 'length')
    b.loop_head('ev_lp')
    fb.op('JSGte', a=ei, b=ev_len, offset='ev_done')
    esrc_d = b.call('hl.types.ArrayObj.getDyn', evict, ei)
    fb.op('Incr', dst=ei)
    fb.op('JNull', reg=esrc_d, offset='ev_lp')
    fb.op('SafeCast', dst=esrc, src=esrc_d)
    fb.op('Mov', dst=rc, src=zi)
    b.loop_head('rm_lp')
    fb.op('JSGte', a=rc, b=b.const('i32', SRES_RM_CAP), offset='ev_lp')
    fb.op('Incr', dst=rc)
    fb.op('JTrue', cond=b.call('logic.ai.ResourceManager.removeReservedResources', rm, esrc), offset='rm_lp')
    fb.op('JAlways', offset='ev_lp')
    fb.label('ev_done')
    _log_ev(fb, b, cx, helpers, 'rrel', [('f', fb.get(fac, 'kind')), ('res', log_res), ('for', log_age)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()

