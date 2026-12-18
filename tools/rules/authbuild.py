"""Authority buildings (`auth-build`; docs/AI-POLICY.md "Authority-producing buildings"): a building whose data row adds
Authority production (today only `Main_AdministrativeHall`, `TRes_Prod_ARatio` 0.3, 1000 Solari + 500 Plascrete, one per
faction) is worth what that Authority buys while the faction is Authority-bound.

The failure (killplan 20261218-100309): Atreides was Authority-bound the whole match (`aup` 7.4-12.6 against `acand` 264-321)
and never built the hall; Smugglers neither (`aup` 7.7). Vanilla scores the hall 3 (+2 Expansion), `sc` -1..1 in the rows,
below Embassy 5, Intel Agency 4, Command Post 13: it was picked once at best (Smugglers g742-802, `bres` r 16) and no vanilla
reserve keeps 500 Plascrete for a pick that waits (Atreides' Plascrete 3096 at g510, 409 at g750, never above 428 after:
fifteen 150-Plascrete village buildings took every 150 that came in, `bstart`). Atreides' pair was also NaN (`esteer` why
`defend`, 34 rows g849-2854): `siege_keep` held Military kinds only while `bkstate.own_base_siege` stood, which for the
leader it did all match (a base-kill campaign live on it; Arrakeen at 39925 / 40000 life).

- **Value** (score wrapper on getBuildingStructureScore, outside econ-score): for a pair of an Authority kind (`auth_kinds`:
  data, state 0, attribute target Authority with `TRes_Prod_ARatio` or `TRes_Prod_Flat`) that can go up (checkAddUpgrade
  Success / MissingResources / TRANSIENT, not full) while `trade.auth_bound` holds (a fresh Annex reserve above the stock): the
  Authority it adds = (ratio x net Authority production + flat) x days it works; days = days left to the earliest forecast
  finish (`vhfin0`, uhq `_days_left`) less the days to save what is missing (shortfall / net production per resource; a short
  resource with no net production is out of reach: no value). The Annex it buys is the next one (`acmin`): worth = that
  Authority x Hegemony of a village (`ControlledRegions`) / the Annex's Authority, the same Hegemony per Authority the UHQ
  weighing uses (rules/uhq.py "Weigh"). The pair scores max(vanilla, 0) + AUTHB_HEG_SCORE x worth. Log `aauth`.
- **Hold**: while that pair stands (record `ahs` score, `aht` time, AUTHB_HOLD_T), a pair of another kind that costs a
  resource the hall is short of (stock below its cost) and scores below it is NaN (why `ahold`): the hall's Plascrete and Solari
  are kept from lower-value spends only, a pair worth more (a battery at a threatened village, the Command Post under siege:
  +100) goes through. The hold ends with the record: the hall refused for BSTALL_RES_T is banned by econ-score (NaN reaches this
  wrapper first), a faction that stops being Authority-bound or whose days run out writes no record.
- **Siege**: econ-score's `defend` filter lets Authority kinds through (`econ.siege_keep` names them); this wrapper then NaNs the pair
  again while the base is besieged and the value is nil, so a besieged faction builds the hall only for its Authority.
Fails safe: inner's score on error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.build import _af_can, _nan_f
from rules.hegfinish import _heg_val, VH_VILLAGE
from rules.uhq import _days_left

AUTH_RATIO_REF = 'TRes_Prod_ARatio'   # data attribute: x production of the target resource (data building row, scope 2)
AUTH_FLAT_REF = 'TRes_Prod_Flat'      # data attribute: flat production a day
HOLD_MAP, HOLD_T_MAP = 'ahs', 'aht'   # faction -> the Authority pair's score / game time of the scoring that wrote it


def auth_kinds():
    """{building id: (ratio, flat, ((resource index, cost qty), ...))} for every building whose first state adds Authority
    production (no faction condition), from the data in effect."""
    ridx = {r['id']: i for i, r in enumerate(game_rows('resource', False))}
    out = {}
    for r in game_rows('building', False):
        st = (r.get('states') or [{}])[0]
        ratio = flat = 0.0
        for a in st.get('attributes') or []:
            if (a.get('target') or {}).get('resource') != 'Authority' or a.get('faction'):
                continue
            if a.get('ref') == AUTH_RATIO_REF:
                ratio += float(a.get('val') or 0)
            elif a.get('ref') == AUTH_FLAT_REF:
                flat += float(a.get('val') or 0)
        if ratio > 0 or flat > 0:
            out[r['id']] = (ratio, flat, tuple((ridx[c['res']], float(c.get('qty') or 0)) for c in st.get('cost') or []
                                               if c.get('res') in ridx and float(c.get('qty') or 0) > 0))
    return out


def _hold_table(kinds):
    """[(resource index, the largest cost an Authority kind has in it, [building ids of other kinds that cost it])]."""
    need = {}
    for _, _, cost in kinds.values():
        for ri, q in cost:
            need[ri] = max(need.get(ri, 0.0), q)
    rows = game_rows('resource', False)
    out = []
    for ri in sorted(need):
        rid = rows[ri]['id']
        users = sorted(r['id'] for r in game_rows('building', False) if r['id'] not in kinds
                       and any(c.get('res') == rid and float(c.get('qty') or 0) > 0
                               for c in ((r.get('states') or [{}])[0].get('cost') or [])))
        out.append((ri, need[ri], users))
    return out


def _is(fb, b, ks, ids, yes):
    for i in ids:
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(i))), b=b.const('i32', 0), offset=yes)


def _wait_days(fb, b, cx, fac, cost, wait, no):
    """wait = days to save what the cost is short of (the longest of the resources); jump to `no` when a short resource has no
    net production."""
    fb.op('Mov', dst=wait, src=b.const('f64', 0))
    for ri, qty in cost:
        ok = _uid('awk')
        stk = b.call('ent.Faction.getResource', fac, b.const('i32', ri))
        fb.op('JSGte', a=stk, b=b.const('f64', qty), offset=ok)
        net = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', ri))
        fb.op('JSLte', a=net, b=b.const('f64', 0), offset=no)
        w = fb.reg(cx.t('f64'))
        fb.op('Sub', dst=w, a=b.const('f64', qty), b=stk)
        fb.op('SDiv', dst=w, a=w, b=net)
        fb.op('JSLte', a=w, b=wait, offset=ok)
        fb.op('Mov', dst=wait, src=w)
        fb.label(ok)


def build_auth_build(cx, helpers, new_ids, inner):
    """Score wrapper for getBuildingStructureScore (pair {s, k}, f, context, noStocks) called by reach-water instead of `inner`
    (the econ score under it); see the module doc. NaN (an invalid, banned or besieged pair) is kept for every pair but an
    Authority kind that econ let through under siege. Fails safe: inner's score on error."""
    from rules.trade import auth_bound   # local: trade reaches the council and research rules
    orig = cx.fn('logic.ai.$HScoring.getBuildingStructureScore')
    ft = cx.code.types[orig.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    kinds = auth_kinds()
    holds = _hold_table(kinds)
    res = fb.reg(cx.t('f64'))
    fb.op('Call4', dst=res, fun=inner, arg0=0, arg1=1, arg2=2, arg3=3)  # outside the trap
    guard = fb.try_()
    nan = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=nan, src=_nan_f(fb, b, cx))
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
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(kid))), b=b.const('i32', 0), offset=f'ak{n_}')
    fb.op('JAlways', offset='other')
    for n_, kid in enumerate(sorted(kinds)):
        ratio, flat, cost = kinds[kid]
        no = f'an{n_}'
        fb.label(f'ak{n_}')
        s = b.cast(so, 'ent.Structure')
        fb.op('JNull', reg=s, offset='end')
        auth_bound(fb, b, cx, 1, no)    # falls through: Authority-bound; else jump to `no`
        up = b.field(s, 'upgrades')
        fb.op('JNull', reg=up, offset=no)
        fb.op('JFalse', cond=_af_can(fb, b, cx, up, ks), offset=no)
        gain = fb.reg(cx.t('f64'))
        fb.op('Mul', dst=gain, a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_AUTHORITY)),
              b=b.const('f64', ratio))
        fb.op('Add', dst=gain, a=gain, b=b.const('f64', flat))
        fb.op('JSLte', a=gain, b=b.const('f64', 0), offset=no)
        wait, days, eff = (fb.reg(cx.t('f64')) for _ in range(3))
        _wait_days(fb, b, cx, 1, cost, wait, no)
        _days_left(fb, b, cx, days)
        fb.op('Sub', dst=eff, a=days, b=wait)
        fb.op('JSLte', a=eff, b=b.const('f64', 0), offset=no)
        cmv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acmin'), fb.dyn(1))
        fb.op('JNull', reg=cmv, offset=no)
        cmf, worth = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=cmf, src=cmv)
        fb.op('JSLte', a=cmf, b=b.const('f64', 0), offset=no)
        # Authority gained x Hegemony of a village / Annex Authority (rules/uhq.py "Weigh": the Annex's Hegemony per Authority)
        fb.op('Mul', dst=worth, a=gain, b=eff)
        fb.op('Mul', dst=worth, a=worth, b=_heg_val(fb, b, cx, 1, 'ControlledRegions', VH_VILLAGE))
        fb.op('SDiv', dst=worth, a=worth, b=cmf)
        fb.op('JSGte', a=res, b=b.const('f64', 0), offset=f'ap{n_}')
        fb.op('Mov', dst=res, src=b.const('f64', 0))
        fb.label(f'ap{n_}')
        fb.op('Mul', dst=cmf, a=worth, b=b.const('f64', AUTHB_HEG_SCORE))
        fb.op('Add', dst=res, a=res, b=cmf)
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, HOLD_MAP), fb.dyn(1), fb.dyn(res))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, HOLD_T_MAP), fb.dyn(1), fb.dyn(now))
        _throttle(fb, b, cx, 'aauth', 1, 60, 'end')
        _log_ev(fb, b, cx, helpers, 'aauth', [('f', fb.get(1, 'kind')), ('k', k), ('sc', v0), ('gain%', gain), ('eff', eff),
                                              ('w', worth), ('new', res)])
        fb.op('JAlways', offset='end')
        fb.label(no)
        # no value: econ's siege filter let the pair through for this; a besieged base builds it only for its Authority
        bks.own_base_siege(fb, b, cx, 1, f'ax{n_}')
        fb.op('JAlways', offset='end')
        fb.label(f'ax{n_}')
        fb.op('Mov', dst=res, src=nan)
        fb.op('JAlways', offset='end')
    # any other pair: held while a fresh Authority pair stands and it costs a resource that pair is short of
    fb.label('other')
    hv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, HOLD_MAP), fb.dyn(1))
    fb.op('JNull', reg=hv, offset='end')
    ht = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, HOLD_T_MAP), fb.dyn(1))
    fb.op('JNull', reg=ht, offset='end')
    hs, age = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=age, src=ht)
    fb.op('Sub', dst=age, a=now, b=age)
    fb.op('JSGt', a=age, b=b.const('f64', AUTHB_HOLD_T), offset='end')
    fb.op('SafeCast', dst=hs, src=hv)
    fb.op('JSGte', a=res, b=hs, offset='end')    # worth at least the hall: not held
    for ri, need, users in holds:
        nxt = _uid('ahn')
        fb.op('JSGte', a=b.call('ent.Faction.getResource', 1, b.const('i32', ri)), b=b.const('f64', need), offset=nxt)
        _is(fb, b, ks, users, 'ahit')
        fb.label(nxt)
    fb.op('JAlways', offset='end')
    fb.label('ahit')
    _throttle(fb, b, cx, 'ahold', 1, 60, 'ahnan')
    _log_ev(fb, b, cx, helpers, 'ahold', [('f', fb.get(1, 'kind')), ('k', k), ('sc', res), ('hs', hs)])
    fb.label('ahnan')
    fb.op('Mov', dst=res, src=nan)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return w
