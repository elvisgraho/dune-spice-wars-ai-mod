"""Use one visible-air threat assessment for both unit recruitment and the armory."""
from rules.army import _new_smap
from rules.common import B, FB, _age, _army_loop, _global_map, _log_ev, _state, _throttle, _uid, game_rows

RULE_LOG_GROUP = 'doctrine'
AIR_MIN = 3        # anti-air counter: at least this many visible at-war air armies ...
AIR_PCT = 20       # ... making at least this percent of the visible at-war armies ...
AIR_HOLD = 600     # s: ... switch the counter on for this long (map `dair` faction -> since)
AIR_W = 30         # the counter gear's bonus on top of GEAR_W (it beats the set's first gear)
AA_GEAR = ('bird slayer', 'whistling ammo')
AIR_SCAN_T = 30  # game seconds between army scans across both callers
AIR_SHIFT = 10   # raise the counter share by at most ten points, preserving a front line
AIR_CAP = 35     # leave already ranged-heavy mixes alone


def air_kinds():
    """Unit ids whose inheritance reaches the Ship / Frigate templates (combat air), faction units only."""
    units = {u['id']: u for u in game_rows('unit', False)}
    out = set()
    for uid, u in units.items():
        if not u.get('faction') or 'Freighter' in uid:
            continue
        x, seen = u, set()
        while x is not None and x['id'] not in seen:
            seen.add(x['id'])
            if x['id'] in ('Ship', 'Frigate'):
                out.add(uid)
                break
            x = units.get(x.get('inherits'))
    return out


def aa_gear(armory):
    """{faction: (unit id, gear id)}: the first unit of the faction's armory tables with an anti-air gear option."""
    units = {u['id']: u for u in game_rows('unit', False)}
    gear = {g['id']: (g.get('name') or '').lower() for g in game_rows('equipment', False)}
    out = {}
    for fac, us in armory.items():
        for uid in us:
            hit = [r['ref'] for r in units[uid].get('equipment') or [] if gear.get(r['ref']) in AA_GEAR]
            if hit:
                out[fac] = (uid, hit[0])
                break
    return out


def counter_mix(weights, counter):
    """Raise an existing anti-air recruit's share, scaling the rest together to preserve the total."""
    current = weights.get(counter, 0)
    if not 0 < current < AIR_CAP:
        return weights
    others = sum(weights.values()) - current
    if others <= 0:
        return weights
    shift = min(AIR_SHIFT, AIR_CAP - current, others)
    return {kind: current + shift if kind == counter else weight * (others - shift) / others
            for kind, weight in weights.items()}


def build_air_alert(cx, helpers):
    """dair holds the last qualifying sighting per faction for AIR_HOLD seconds.
    dairscan throttles only observation. Both callers read the same unexpired sighting.
    """
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('bool'))
    b, fac = B(fb), 0
    active = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=active, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='done')
    st = _state(fb, b, cx)
    dair, t = _global_map(fb, b, cx, 'dair'), b.field(st, 'time')
    age = _age(fb, b, cx, dair, fac, t, 'scan')
    fb.op('JSGt', a=age, b=b.const('f64', AIR_HOLD), offset='scan')
    fb.op('Bool', dst=active, value=True)
    fb.label('scan')
    _throttle(fb, b, cx, 'dairscan', fac, AIR_SCAN_T, 'done')
    airk = _new_smap(fb, b, cx)
    for aid in sorted(air_kinds()):
        b.call('haxe.ds.StringMap.set', airk, fb.string(aid), fb.dyn(b.const('i32', 1)))
    u = _uid('air')
    arr = b.field(st, 'armies')
    fb.op('JNull', reg=arr, offset='done')
    na, nt, i = (fb.reg(cx.t('i32')) for _ in range(3))
    fb.op('Mov', dst=na, src=b.const('i32', 0))
    fb.op('Mov', dst=nt, src=b.const('i32', 0))
    a = _army_loop(fb, b, arr, b.field(arr, 'length'), i, u, u + 'd')
    ao = b.call('ent.Entity.get_owner', a)
    fb.op('JNull', reg=ao, offset=u)
    fb.op('JEq', a=ao, b=fac, offset=u)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, ao), offset=u)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', a, fac), offset=u)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u)
    fb.op('Incr', dst=nt)
    k = b.cast(fb.get(a, 'kind'), 'String')
    fb.op('JNull', reg=k, offset=u)
    fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', airk, k), offset=u)
    fb.op('Incr', dst=na)
    fb.op('JAlways', offset=u)
    fb.label(u + 'd')
    fb.op('JSLt', a=na, b=b.const('i32', AIR_MIN), offset='done')
    q, h = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mul', dst=q, a=na, b=b.const('i32', 100))
    fb.op('Mul', dst=h, a=nt, b=b.const('i32', AIR_PCT))
    fb.op('JSLt', a=q, b=h, offset='done')
    fb.op('JTrue', cond=active, offset='refresh')
    _log_ev(fb, b, cx, helpers, 'dcounter', [('f', fb.get(fac, 'kind')), ('k', 'air'), ('n', fb.dyn(na)), ('of', fb.dyn(nt))])
    fb.label('refresh')
    b.call('haxe.ds.ObjectMap.set', dair, fb.dyn(fac), fb.dyn(t))
    fb.op('Bool', dst=active, value=True)
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=active)
    return fb.build()
