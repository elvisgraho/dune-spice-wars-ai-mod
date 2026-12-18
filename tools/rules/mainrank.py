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
Log `mrank`: f, k, sc (vanilla), w (days to pay), new.
Fails safe: inner's score on error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.build import _af_can
from rules.reserve import put, rec_maps, qty_map, kind_map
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
        fb.op('JFalse', cond=_af_can(fb, b, cx, up, ks), offset='end')
        wait = fb.reg(cx.t('f64'))
        _wait_days(fb, b, cx, 1, kinds[kid], wait, 'end')   # no net production of a short resource: out of reach, not ranked
        fb.op('JSGt', a=wait, b=b.const('f64', RESERVE_DAYS), offset='end')
        fb.op('JSGte', a=res, b=b.const('f64', 0), offset=f'mp{n_}')
        fb.op('Mov', dst=res, src=b.const('f64', 0))
        fb.label(f'mp{n_}')
        fb.op('Add', dst=res, a=res, b=b.const('f64', MAINB_RANK))
        hsm, htm = rec_maps(fb, b, cx, 1)    # the reservation: this pair's score on each resource it is short of
        hqm = qty_map(fb, b, cx, 1)
        hkm = kind_map(fb, b, cx, 1)
        for ri, qty in kinds[kid]:
            ok = _uid('mrk')
            have, short = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
            fb.op('Mov', dst=have, src=b.call('ent.Faction.getResource', 1, b.const('i32', ri)))
            fb.op('JSGte', a=have, b=b.const('f64', qty), offset=ok)
            fb.op('Sub', dst=short, a=b.const('f64', qty), b=have)
            put(fb, b, cx, hsm, htm, hqm, hkm, fb.string(rids[ri]), ks, res, short, now)
            fb.label(ok)
        _throttle(fb, b, cx, 'mrank', 1, 60, 'end')
        _log_ev(fb, b, cx, helpers, 'mrank', [('f', fb.get(1, 'kind')), ('k', k), ('sc', v0), ('w', wait), ('new', res)])
        fb.op('JAlways', offset='end')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return w
