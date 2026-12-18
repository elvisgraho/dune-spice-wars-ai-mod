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
from rules.build import _af_can, _nan_f
from rules.reserve import put_cost

CP_RES = 13   # resource sheet index of CommandPoint (net a day = free Command Points)
_NOT_ARMY = ('Ship', 'Drone', 'Harvester', 'Ornithopter', 'Conquest', 'Aramsham')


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
    """{building id: 'recruit' | 'bank'} for the `Main_*` kinds whose benefit has a usable-now test (data `building` first state
    attributes): 'recruit' = it gives a resource of _RECRUIT_RES (units to field: needs free Command Points), 'bank' = it gives
    Influence capacity (`TRes_Max_Flat` on Influence) or a charter-cost / vote-refund attribute (needs an Influence bank). A kind with
    anything else (Barracks, Command Post, Embassy, ...) has no test and is never dropped for use."""
    out = {}
    for r in game_rows('building', False):
        if not str(r['id']).startswith('Main_'):
            continue
        for a in ((r.get('states') or [{}])[0].get('attributes') or []):
            res = (a.get('target') or {}).get('resource')
            if res in _RECRUIT_RES and a.get('ref') in ('TRes_Prod_Flat', 'TRes_Prod_ARatio', 'TRes_Max_Flat'):
                out[r['id']] = 'recruit'
            elif a.get('ref') in _BANK_REFS or (a.get('ref') == 'TRes_Max_Flat' and res == 'Influence'):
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
    """{building id: ((resource index, cost qty), ...)} for every `Main_*` building that costs something and is not an Authority
    kind (data in effect)."""
    ridx = {r['id']: i for i, r in enumerate(game_rows('resource', False))}
    auth = auth_kinds()
    out = {}
    for r in game_rows('building', False):
        if not str(r['id']).startswith('Main_') or r['id'] in auth:
            continue
        cost = tuple((ridx[c['res']], float(c.get('qty') or 0)) for c in ((r.get('states') or [{}])[0].get('cost') or [])
                     if c.get('res') in ridx and float(c.get('qty') or 0) > 0)
        if cost:
            out[r['id']] = cost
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


def reach_days(fb, b, cx, fac, ks, dst):
    """dst (f64 reg) = the days a pick's shortfall may take to pay for the reservation to hold it (`ks`: the kind, a String reg, or None
    when the caller knows it is the Command Post; `fac`: the faction): RESERVE_DAYS, but for the Command Post of a faction at its CP cap (net CommandPoint below the cheapest army unit's
    upkeep) the days left. The cap is why: no unit fits, so the Solari has no other use than upkeep room, and the Command Post
    (+10 CP, army Solari upkeep x0.7) is the only building that turns it into fielded armies. 20 days of +12..+50 a day pays 240-1000
    Solari, so it read unreachable all match (164535: `bres` r16 of Main_Command 1500-2000 s per faction, no `rwait`, the stall
    streak banning it, while Missile Batteries, Marketplaces, a Refinery and an Airfield took the Plascrete and added Solari upkeep
    that held the net at ~0); the net itself must still be > 0 (`_wait_days`) and the wait inside the days left."""
    need = cp_need()
    need_d = min(need.values()) if need else 3.0
    done = _uid('mrh')
    fb.op('Mov', dst=dst, src=b.const('f64', RESERVE_DAYS))
    if ks is not None:
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Main_Command'))), b=b.const('i32', 0), offset=done)
    thr = _cp_thr(fb, b, cx, need, need_d, fac)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CP_RES)), b=thr, offset=done)
    _days_left(fb, b, cx, dst)
    fb.label(done)


def build_main_rank(cx, helpers, new_ids, inner):
    """Score wrapper for getBuildingStructureScore (pair {s, k}, f, context, noStocks) called by wonder-steer instead of `inner`
    (auth-build under it); see the module doc. NaN is kept. Fails safe: inner's score on error."""
    orig = cx.fn('logic.ai.$HScoring.getBuildingStructureScore')
    ft = cx.code.types[orig.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    kinds = main_kinds()
    use = main_use()
    nd = district_count()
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
    # one body per distinct behaviour (cost, use test, the Command Post's unlock), not per kind: the kinds that share all three are one
    # group behind one label (25 kinds unrolled took the frame to 115 KB; the chain of wrappers nests every frame, see bcheck CHAIN_BUDGET)
    groups = {}
    for kid in sorted(kinds):
        groups.setdefault((kinds[kid], use.get(kid), kid == 'Main_Command'), []).append(kid)
    for n_, (_, members) in enumerate(groups.items()):
        for kid in members:
            fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(kid))), b=b.const('i32', 0), offset=f'mk{n_}')
    fb.op('JAlways', offset='end')
    for n_, ((cost, kuse, is_cmd), _) in enumerate(groups.items()):
        fb.label(f'mk{n_}')
        s = b.cast(so, 'ent.Structure')
        fb.op('JNull', reg=s, offset='end')
        up = b.field(s, 'upgrades')
        fb.op('JNull', reg=up, offset='end')
        okd = _uid('mrd')
        for d_ in range(nd):   # a main base has several districts: the kind goes up if any of them takes it (district 0 alone filled up after the first buildings)
            fb.op('JTrue', cond=_af_can(fb, b, cx, up, ks, d_), offset=okd)
        for d_ in range(nd):   # none takes it: a full district is NotEnoughSpace; any other refusal is not this rule's (vanilla's score stays)
            fb.op('JFalse', cond=_af_can(fb, b, cx, up, ks, d_, ('NotEnoughSpace',)), offset='end')
        fb.op('JAlways', offset='dsp')
        fb.label(okd)
        if kuse == 'recruit':   # units to field: net CommandPoint reaches the cheapest army unit's upkeep (as the Command Post's test)
            ok_u = _uid('mru')
            thr = _cp_thr(fb, b, cx, need, need_d)
            fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', CP_RES)), b=thr, offset=ok_u)
            fb.op('JAlways', offset='duse')
            fb.label(ok_u)
        elif kuse == 'bank':   # Influence at CN_SURPLUS_KEEP of its cap: the capacity / the charter and vote discounts have a bank to work on
            ok_u = _uid('mru')
            mx = b.call('ent.Faction.getMaxResStock', 1, fb.string('Influence'))
            fb.op('JNull', reg=mx, offset=ok_u)
            cap = fb.reg(cx.t('f64'))
            fb.op('SafeCast', dst=cap, src=mx)
            fb.op('Mul', dst=cap, a=cap, b=b.const('f64', CN_SURPLUS_KEEP))
            fb.op('JSGte', a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_INFLUENCE)), b=cap, offset=ok_u)
            rv, nores, nopl = fb.reg(cx.t('f64')), _uid('mrv'), _uid('mrp')   # a live plan: the council objective's reserve (Governor / charter, CN_RESERVE) ...
            _map_val(fb, b, cx, _global_map(fb, b, cx, CN_RESERVE), 1, nores, dst=rv)
            fb.op('JSGt', a=rv, b=b.const('f64', 0), offset=ok_u)
            fb.label(nores)
            age = fb.reg(cx.t('f64'))   # ... or the surplus investment that clicked within a beat (CN_PLAN)
            _age(fb, b, cx, _global_map(fb, b, cx, CN_PLAN), 1, now, nopl, dst=age)
            fb.op('JSLte', a=age, b=b.const('f64', CN_BEAT), offset=ok_u)
            fb.label(nopl)
            fb.op('JAlways', offset='duse')
            fb.label(ok_u)
        wait = fb.reg(cx.t('f64'))
        _wait_days(fb, b, cx, 1, cost, wait, 'end')   # no net production of a short resource: out of reach, not ranked
        horizon = fb.reg(cx.t('f64'))
        if is_cmd:
            reach_days(fb, b, cx, 1, None, horizon)   # the Command Post at the CP cap: the days left
        else:
            fb.op('Mov', dst=horizon, src=b.const('f64', RESERVE_DAYS))
        fb.op('JSGt', a=wait, b=horizon, offset='end')
        fb.op('JSGte', a=res, b=b.const('f64', 0), offset=f'mp{n_}')
        fb.op('Mov', dst=res, src=b.const('f64', 0))
        fb.label(f'mp{n_}')
        fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RANK))
        if is_cmd:   # what it unlocks: +10 Command Points. Capped (no unit fits) with its Solari in stock: above every other main-base building
            skp = _uid('mrc')
            thr = _cp_thr(fb, b, cx, need, need_d)   # the faction's cheapest army unit in Command Points
            fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', CP_RES)), b=thr, offset=skp)
            for ri_, qty_ in cost:
                if rids[ri_] == 'Solari':
                    fb.op('JSLt', a=b.call('ent.Faction.getResource', 1, b.const('i32', ri_)), b=b.const('f64', qty_), offset=skp)
            fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RANK))
            fb.label(skp)
        put_cost(fb, b, cx, 1, cost, rids, ks, res, now)   # the reservation: this pair's score on its cost while it is short of any of it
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
