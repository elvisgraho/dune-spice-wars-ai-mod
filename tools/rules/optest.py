"""Operation-zone test (testbed lever, not AI behavior): natural matches rarely put a Toxic Vapors cast on an AI army, so
`mod check-opzone` could not observe rules/opzone.py (`opz`) act.

Built only when the active scenario has `opTest` {"every": s, "max": n, "op": "TToxicVapors"} (mod.cmd_testbed ->
boot.apply -> inject.apply -> helpers['optest']); without it nothing is emitted and both boots stay byte-identical.
Every OTEST_T s per faction, at most once per `every` game seconds over all factions and `max` times per match (map
`otest`: the State -> {t, n}): the first army of this faction (not a harvester) standing in a zone that does not carry the
trait yet gets the zone trait applied the way the game applies an ability's zone trait (AbilityManager.doUseAbility, apply
kind 0 case, ToxicVapors: flags without 1<<0 / 1<<20): `zone.traits.apply(trait, Ability(ability id String), null faction,
ETemporary(OPZ_OP_T s), null instigator, null, null)`. Toxic Vapors needs no caster faction (its ability sets neither the caster
nor the instigator). Orbital Strike is not offered: its ability is another apply kind with the casting faction as instigator,
unread. The trait is temporary, so the zone clears itself after OPZ_OP_T s. Logs `optest` (f, a, zx, zy zone centre, op, ok 1 =
the engine returned an Application). The mechanical-only armies do not take TToxicVapors_Armies: such a cast gets no `opz` row.
In a trap."""
from rules.common import *  # noqa: F401,F403
from rules.peace import _enum_index

OTEST_T = 1  # s: candidate scan per faction while the gate is open
OPS = {'TToxicVapors': 'ToxicVapors'}  # zone trait -> the ability that applies it (data `ability` sheet)


def parse_config(raw):
    """Scenario `opTest` -> (every s, max casts, zone trait). Raises ValueError."""
    if not isinstance(raw, dict) or set(raw) - {'every', 'max', 'op'}:
        raise ValueError(f'opTest must be {{"every", "max", "op"}}, got {raw!r}')
    every, most, op = raw.get('every'), raw.get('max'), raw.get('op', 'TToxicVapors')
    for key, value in (('every', every), ('max', most)):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError(f'opTest.{key} must be a positive integer, got {value!r}')
    if op not in OPS:
        raise ValueError(f'opTest.op must be one of {sorted(OPS)}, got {op!r}')
    return every, most, op


def _construct(cx, t, name, params):
    """Index of enum construct `name` of type t; the build fails unless its parameters are exactly `params` (type names)."""
    k = _enum_index(cx, t, name)
    got = [p.value for p in cx.code.types[t].definition.constructs[k].params]
    if got != [cx.t(p) for p in params]:
        raise ValueError(f'optest: enum construct {name} takes {got}, expected {params}')
    return k


def build_op_test(cx, helpers, new_ids):
    """[aimod_optest(mil, dt)] for the tick chain, or [] without an opTest config (see module doc)."""
    if helpers.get('optest') is None:
        return []
    every, most, op = parse_config(helpers['optest'])
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = b.field(st, 'time')
    _tick(fb, b, cx, t, OTEST_T, 'end')
    zi = b.const('i32', 0)
    tests = _global_map(fb, b, cx, 'otest')
    rec = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=rec, src=b.call('haxe.ds.ObjectMap.get', tests, fb.dyn(st)))
    fb.op('JNotNull', reg=rec, offset='have')
    first = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=first)
    b.put(first, 't', b.const('f64', 0))
    b.put(first, 'n', zi)
    fb.op('Mov', dst=rec, src=fb.dyn(first))
    b.call('haxe.ds.ObjectMap.set', tests, fb.dyn(st), rec)
    fb.label('have')
    last, n = fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=last, obj=rec, field=cx.s('t'))
    fb.op('DynGet', dst=n, obj=rec, field=cx.s('n'))
    fb.op('JSGte', a=n, b=b.const('i32', most), offset='end')
    q = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=q, a=t, b=last)
    fb.op('JSLt', a=q, b=b.const('f64', every), offset='end')
    my, mlen = _my_armies(fb, b, fac, 'end')
    i = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, my, mlen, i, 'oarmy', 'end')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='oarmy')
    z = b.call('ent.Entity.get_zone', a)
    fb.op('JNull', reg=z, offset='oarmy')
    _has_trait(fb, b, cx, z, op, 'oarmy')  # a zone already under the trait is left to run out
    zc = b.call('ent.Zone.getCenter', z)
    fb.op('JNull', reg=zc, offset='oarmy')
    zx, zy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=zx, src=b.field(zc, 'x'))
    fb.op('Mov', dst=zy, src=b.field(zc, 'y'))
    tm = b.call('ent.Object.get_traits', z)
    fb.op('JNull', reg=tm, offset='oarmy')
    # the gate counts the attempt before the engine call: a throwing apply can't retry every second
    b.put(rec, 't', t)
    fb.op('Incr', dst=n)
    b.put(rec, 'n', n)
    ap = cx.fn('logic.TraitsManager.apply')
    aargs = [x.value for x in cx.code.types[ap.type.value].definition.args]
    src, style = fb.reg(aargs[2]), fb.reg(aargs[4])
    fb.op('MakeEnum', dst=src, construct=_construct(cx, aargs[2], 'Ability', ['String']),
          args=[fb.string(OPS[op])])
    fb.op('MakeEnum', dst=style, construct=_construct(cx, aargs[4], 'ETemporary', ['f64']),
          args=[b.const('f64', OPZ_OP_T)])
    nulls = [fb.reg(aargs[k]) for k in (3, 5, 6, 7)]  # caster faction, instigator, application / blocking conditions
    for r in nulls:
        fb.op('Null', dst=r)
    res = fb.reg(cx.code.types[ap.type.value].definition.ret.value)
    fb.op('CallN', dst=res, fun=ap.findex.value, args=[tm, fb.string(op), src, nulls[0], style, *nulls[1:]])
    ok = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ok, src=zi)
    fb.op('JNull', reg=res, offset='log')
    fb.op('Mov', dst=ok, src=b.const('i32', 1))
    fb.label('log')
    _log_ev(fb, b, cx, helpers, 'optest', [('f', fb.get(fac, 'kind')), ('a', a), ('zx', zx), ('zy', zy), ('op', op),
                                          ('ok', ok)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return [fid]
