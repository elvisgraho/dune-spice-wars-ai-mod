"""Worm test (testbed lever, not AI behavior): natural matches rarely put a sandworm on an AI army while its order is
in the phase a worm check needs, so `mod check-worm` could not observe the flee, its order fate or the release.

Built only when the active scenario has `wormTest` {"every": s, "max": n, "orders": [kind, ...]} (mod.cmd_testbed ->
boot.apply -> inject.apply -> helpers['wormtest']); without it nothing is emitted and both boots stay byte-identical.
Every WTEST_T s per faction, at most once per `every` game seconds over all factions and `max` times per match (map
`wtest`: the State -> {t, n, k}): try the configured kinds in turn, starting after the last one served; for the first
WTEST_GRACE s past `every` only the kind whose turn it is (else the kind found first won). The first army
of this faction whose live order (common._order_of) matches the kind, that the engine could mark
(`Unit.canBeWormTarget`: on sand, worm activity, no Zone_NoSandworm, no sietch nearby), that no worm marks yet and that
has no worm within WORM_NEAR gets `State.spawnDebugWorm` WTEST_R away on worm-strikable sand (the first of WTEST_DIRS
directions; none: next army). Not instant: the worm marks the army and the flee gets its normal warning. Logs `wtest`
(f, a, oid, ot order type, ph phase, x y spawn point, k kind). In a trap."""
import math

from rules.common import *  # noqa: F401,F403
from rules.worm import _no_worm_zone

ENGAGE = REGROUP + 1  # AIOrder.phase Engage
# kind -> (AIOrderType index, AIOrder.phase): Resupply walks to its target in Regroup (logs: 3 -> 4 at the target)
KINDS = {'Regroup': (MILITARY, REGROUP), 'Engage': (MILITARY, ENGAGE), 'Resupply': (RESUPPLY, REGROUP)}
WTEST_T = 1      # s: candidate scan per faction while the spawn gate is open
WTEST_R = 45     # spawn distance: inside the worm's detect radius (80), beyond its attack distance (40)
WTEST_DIRS = 8   # spawn directions tried around the army
WTEST_GRACE = 40  # game s: the kind whose turn it is waits this long past `every` before the next kinds are tried (match
                  # 2026-12-15 16:30: whichever kind stood on sand first won, Regroup got 2 of 14 episodes)


def parse_config(raw):
    """Scenario `wormTest` -> (every s, max episodes, [(kind, order type, phase)]). Raises ValueError."""
    if not isinstance(raw, dict) or set(raw) - {'every', 'max', 'orders'}:
        raise ValueError(f'wormTest must be {{"every", "max", "orders"}}, got {raw!r}')
    every, most, names = raw.get('every'), raw.get('max'), raw.get('orders', list(KINDS))
    for key, value in (('every', every), ('max', most)):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError(f'wormTest.{key} must be a positive integer, got {value!r}')
    if not isinstance(names, list) or not names or len(set(names)) != len(names) or set(names) - set(KINDS):
        raise ValueError(f'wormTest.orders must list distinct kinds from {sorted(KINDS)}, got {names!r}')
    return every, most, [(name, *KINDS[name]) for name in names]


def build_worm_test(cx, helpers, new_ids):
    """[aimod_wormtest(mil, dt)] for the tick chain, or [] without a wormTest config (see module doc)."""
    if helpers.get('wormtest') is None:
        return []
    every, most, kinds = parse_config(helpers['wormtest'])
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = b.field(st, 'time')
    _tick(fb, b, cx, t, WTEST_T, 'end')
    zi = b.const('i32', 0)
    tests = _global_map(fb, b, cx, 'wtest')
    rec = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=rec, src=b.call('haxe.ds.ObjectMap.get', tests, fb.dyn(st)))
    fb.op('JNotNull', reg=rec, offset='have')
    first = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=first)
    b.put(first, 't', b.const('f64', 0))
    b.put(first, 'n', zi)
    b.put(first, 'k', zi)
    fb.op('Mov', dst=rec, src=fb.dyn(first))
    b.call('haxe.ds.ObjectMap.set', tests, fb.dyn(st), rec)
    fb.label('have')
    last, n, k = fb.reg(cx.t('f64')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=last, obj=rec, field=cx.s('t'))
    fb.op('DynGet', dst=n, obj=rec, field=cx.s('n'))
    fb.op('DynGet', dst=k, obj=rec, field=cx.s('k'))
    fb.op('JSGte', a=n, b=b.const('i32', most), offset='end')
    q = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=q, a=t, b=last)
    fb.op('JSLt', a=q, b=b.const('f64', every), offset='end')
    gs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    world = b.field(b.field(gs, 'inst'), 'world')
    fb.op('JNull', reg=world, offset='end')
    my, mlen = _my_armies(fb, b, fac, 'end')
    worms = b.field(st, 'worms')
    kn = b.const('i32', len(kinds))
    lim = fb.reg(cx.t('i32'))  # kinds tried this pass: the turn's kind alone within the grace window
    fb.op('Mov', dst=lim, src=kn)
    fb.op('JSGte', a=q, b=b.const('f64', every + WTEST_GRACE), offset='lim')
    fb.op('Mov', dst=lim, src=b.const('i32', 1))
    fb.label('lim')
    j, cur, i, w, ix = (fb.reg(cx.t('i32')) for _ in range(5))
    want_t, want_ph = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    kname = fb.reg(cx.t('String'))
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    cbw = cx.fn('ent.Unit.canBeWormTarget')
    env = fb.reg(cx.code.types[cbw.type.value].definition.args[1].value)  # null: the full environment test
    fb.op('Null', dst=env)
    ax, ay, px, py = (fb.reg(cx.t('f64')) for _ in range(4))
    radius = b.const('f64', WTEST_R)
    turns = [2 * math.pi * d / WTEST_DIRS for d in range(WTEST_DIRS)]
    dirs = [(_ratio(fb, b, math.cos(r)), _ratio(fb, b, math.sin(r))) for r in turns]
    # kinds in turn from k: cur = (k + j) mod len(kinds)
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('kind')
    fb.op('JSGte', a=j, b=lim, offset='end')
    fb.op('Add', dst=cur, a=k, b=j)
    fb.op('Incr', dst=j)
    fb.op('JSLt', a=cur, b=kn, offset='pick')
    fb.op('Sub', dst=cur, a=cur, b=kn)
    fb.label('pick')
    for idx, (name, otype, phase) in enumerate(kinds):
        nxt = _uid('wtk')
        fb.op('JNotEq', a=cur, b=b.const('i32', idx), offset=nxt)
        fb.op('Mov', dst=want_t, src=b.const('i32', otype))
        fb.op('Mov', dst=want_ph, src=b.const('i32', phase))
        fb.op('Mov', dst=kname, src=fb.string(name))
        fb.op('JAlways', offset='scan')
        fb.label(nxt)
    fb.op('JAlways', offset='kind')
    fb.label('scan')
    a = _army_loop(fb, b, my, mlen, i, 'army', 'kind')
    fb.op('JTrue', cond=b.call('ent.Unit.isWormTarget', a), offset='army')
    fb.op('JFalse', cond=b.call('ent.Unit.canBeWormTarget', a, env), offset='army')
    _order_of(fb, b, cx, fac, a, o, 'army')
    fb.op('EnumIndex', dst=ix, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ix, b=want_t, offset='army')
    fb.op('JNotEq', a=b.field(o, 'phase'), b=want_ph, offset='army')
    # a worm already near would blur which worm caused the warning
    fb.op('JNull', reg=worms, offset='clear')
    fb.op('Mov', dst=w, src=zi)
    b.loop_head('near')
    fb.op('JSGte', a=w, b=b.field(worms, 'length'), offset='clear')
    we = b.cast(b.call('hl.types.ArrayObj.getDyn', worms, w), 'ent.Sandworm')
    fb.op('Incr', dst=w)
    fb.op('JNull', reg=we, offset='near')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', a, we), b=b.const('f64', WORM_NEAR), offset='army')
    fb.op('JAlways', offset='near')
    fb.label('clear')
    fb.op('Mov', dst=ax, src=b.field(a, 'posx'))
    fb.op('Mov', dst=ay, src=b.field(a, 'posy'))
    for c, s in dirs:
        nxt = _uid('wtd')
        fb.op('Mul', dst=q, a=radius, b=c)
        fb.op('Add', dst=px, a=ax, b=q)
        fb.op('Mul', dst=q, a=radius, b=s)
        fb.op('Add', dst=py, a=ay, b=q)
        fb.op('JFalse', cond=b.call('world.WorldBase.isSandAt', world, px, py), offset=nxt)
        _no_worm_zone(fb, b, cx, b.call('world.World.getZoneAt', world, px, py), nxt)
        fb.op('JAlways', offset='spawn')
        fb.label(nxt)
    fb.op('JAlways', offset='army')
    fb.label('spawn')
    # the gate counts the attempt before the engine call: a throwing spawn can't retry every second
    b.put(rec, 't', t)
    fb.op('Incr', dst=n)
    b.put(rec, 'n', n)
    fb.op('Incr', dst=cur)
    fb.op('JSLt', a=cur, b=kn, offset='knext')
    fb.op('Mov', dst=cur, src=zi)
    fb.label('knext')
    b.put(rec, 'k', cur)
    sdw = cx.fn('logic.state.State.spawnDebugWorm')
    sargs = [x.value for x in cx.code.types[sdw.type.value].definition.args]
    pt = fb.reg(sargs[1])
    fb.op('New', dst=pt)
    fb.op('SetField', obj=pt, field=cx.field(sargs[1], 'x'), src=px)
    fb.op('SetField', obj=pt, field=cx.field(sargs[1], 'y'), src=py)
    instant, show = fb.reg(sargs[2]), fb.reg(sargs[3])
    fb.op('Null', dst=instant)
    fb.op('Null', dst=show)
    b.call('logic.state.State.spawnDebugWorm', st, pt, instant, show)
    _log_ev(fb, b, cx, helpers, 'wtest', [('f', fb.get(fac, 'kind')), ('a', a), ('oid', fb.get(o, '__uid')),
                                          ('ot', ix), ('ph', b.field(o, 'phase')), ('x', px), ('y', py),
                                          ('k', kname)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return [fid]
