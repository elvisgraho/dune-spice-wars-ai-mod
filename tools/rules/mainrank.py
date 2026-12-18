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
  highest-valued main-base building holds, the others wait behind it. A battery at a threatened village (+100) stays above.
- **Unlocks** (what the building does, not only that it is a main-base building): the Command Post (+10 Command Points) scores one more
  MAINB_RANK while the net CommandPoint is below the cheapest army unit's upkeep (`cp_need`, data: Atreides 4) and its Solari is in stock (125938: Atreides `cp` 55 with `cpf` 0-2 from
  g1260, 219 `buyx` failures, 20k Solari idle, the Command Post at g5160); Recycling Vats (+10 water, +1 per Dew Collector) one more
  while `reach_want` reads a supply lack (Smugglers' water 25-33 g720-4300, the Vats at g5123). Both go into the reservation's score.
- **Districts**: a kind counts as buildable when any district of the main base takes it. The check passed district 0 only; in 125938
  Atreides' Command Post / Intel Agency / Embassy and, after their first buildings, Harkonnen's and Smugglers' main kinds read their
  vanilla score (`rwait` sc 13 / 16 / -13 against 58 for Harkonnen's Command Post), i.e. were not ranked (unverified cause: live check
  `mrank` rows for Main_Command / Main_IntelAgency).
Log `mrank`: f, k, sc (vanilla), w (days to pay), new.
Fails safe: inner's score on error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.build import _af_can
from rules.reserve import put_cost
from rules.reachwater import reach_want

CP_RES = 13   # resource sheet index of CommandPoint (net a day = free Command Points)
_NOT_ARMY = ('Ship', 'Drone', 'Harvester', 'Ornithopter', 'Conquest', 'Aramsham')
WATER_MAIN = ('Main_RecyclingVats', 'Main_RecyclingVats_Fremen')   # +10 water and 1 per Dew Collector, once (data)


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


def district_count():
    """How many districts a main base has (data `structure` props.districtSlots; the fewest of the rows that list any, 1 if none)."""
    n = [len((r.get('props') or {}).get('districtSlots') or []) for r in game_rows('structure', False)]
    n = [x for x in n if x > 0]
    return min(n) if n else 1
from rules.authbuild import auth_kinds, _wait_days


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


def build_main_rank(cx, helpers, new_ids, inner):
    """Score wrapper for getBuildingStructureScore (pair {s, k}, f, context, noStocks) called by reach-water instead of `inner`
    (auth-build under it); see the module doc. NaN is kept. Fails safe: inner's score on error."""
    orig = cx.fn('logic.ai.$HScoring.getBuildingStructureScore')
    ft = cx.code.types[orig.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    kinds = main_kinds()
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
    for n_, kid in enumerate(sorted(kinds)):
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(kid))), b=b.const('i32', 0), offset=f'mk{n_}')
    fb.op('JAlways', offset='end')
    for n_, kid in enumerate(sorted(kinds)):
        fb.label(f'mk{n_}')
        s = b.cast(so, 'ent.Structure')
        fb.op('JNull', reg=s, offset='end')
        up = b.field(s, 'upgrades')
        fb.op('JNull', reg=up, offset='end')
        okd = _uid('mrd')
        for d_ in range(nd):   # a main base has several districts: the kind goes up if any of them takes it (district 0 alone filled up after the first buildings)
            fb.op('JTrue', cond=_af_can(fb, b, cx, up, ks, d_), offset=okd)
        fb.op('JAlways', offset='end')
        fb.label(okd)
        wait = fb.reg(cx.t('f64'))
        _wait_days(fb, b, cx, 1, kinds[kid], wait, 'end')   # no net production of a short resource: out of reach, not ranked
        fb.op('JSGt', a=wait, b=b.const('f64', RESERVE_DAYS), offset='end')
        fb.op('JSGte', a=res, b=b.const('f64', 0), offset=f'mp{n_}')
        fb.op('Mov', dst=res, src=b.const('f64', 0))
        fb.label(f'mp{n_}')
        fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RANK))
        if kid == 'Main_Command':   # what it unlocks: +10 Command Points. Capped (no unit fits) with its Solari in stock: above every other main-base building
            skp = _uid('mrc')
            thr = fb.reg(cx.t('f64'))   # the faction's cheapest army unit in Command Points
            fb.op('Mov', dst=thr, src=b.const('f64', need_d))
            tdone = _uid('mrt')
            for fk_, v_ in sorted(need.items()):
                tn = _uid('mrn')
                fb.op('JNotEq', a=b.call('String.__compare', b.cast(fb.get(1, 'kind'), 'String'), fb.dyn(fb.string(fk_))), b=b.const('i32', 0), offset=tn)
                fb.op('Mov', dst=thr, src=b.const('f64', v_))
                fb.op('JAlways', offset=tdone)
                fb.label(tn)
            fb.label(tdone)
            fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', CP_RES)), b=thr, offset=skp)
            for ri_, qty_ in kinds[kid]:
                if rids[ri_] == 'Solari':
                    fb.op('JSLt', a=b.call('ent.Faction.getResource', 1, b.const('i32', ri_)), b=b.const('f64', qty_), offset=skp)
            fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RANK))
            fb.label(skp)
        if kid in WATER_MAIN:   # what it unlocks: max supply, while a walk the faction priced lacked supply
            skp = _uid('mrw')
            reach_want(fb, b, cx, 1, skp)
            fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RANK))
            fb.label(skp)
        put_cost(fb, b, cx, 1, kinds[kid], rids, ks, res, now)   # the reservation: this pair's score on its cost while it is short of any of it
        _throttle(fb, b, cx, 'mrank', 1, 60, 'end')
        _log_ev(fb, b, cx, helpers, 'mrank', [('f', fb.get(1, 'kind')), ('k', k), ('sc', v0), ('w', wait), ('new', res)])
        fb.op('JAlways', offset='end')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return w
