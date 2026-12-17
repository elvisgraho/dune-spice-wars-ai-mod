"""Joint press (AI-POLICY §5b step 1): the coalition members aimed at one leader (common._bk_target) press its villages
together. Each member judged a leader village's softness alone against only its own spare armies (killplan 090152:
`bkpress` best% 0-103 against the 120 bar, every press dropped `weak`), although the members together had the power near
it. Now each member posts the power it has in reach of each leader village and counts the others' posts.

Maps: `jpv` faction -> ObjectMap village -> f64 power (our power there as the soft test reads it: armies in reach + cover,
x terrain; posted by the strat pick for every leader village in reach, by the keep for the pressed one), `jpt` faction ->
time of its last post, `jcn` faction -> how many allies the last `aimod_joint` call found pressing that village.

aimod_joint(fac, village, pressing) -> f64: JOINT_W x the posts of the other members of fac's plan (same target, not at war
with fac) younger than JOINT_TTL. pressing=False (the pick): a member counts when it presses nothing or presses this village;
pressing=True (the keep, raid's launch, the siege gate): only members pressing this very village. 0 for a faction with no
plan. Each member still sends only its own armies; the credit only lifts the softness / keep / launch tests."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers

JPV, JPT, JCN, SPV = 'jpv', 'jpt', 'jcn', 'spv'


def joint_post(fb, b, cx, fac, ve, val, t):
    """Faction fac posts `val` (an f64 register) as its power at village ve at time t (f64 register)."""
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, JPV, fac), fb.dyn(ve), fb.dyn(val))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, JPT), fb.dyn(fac), fb.dyn(t))


def joint_clear(fb, b, cx, fac):
    """Faction fac withdraws every post (a new pick pass, a dropped press)."""
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, JPV), fb.dyn(fac))


def build_joint(cx):
    """aimod_joint(fac, ve, pressing) -> f64 (module doc)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('bool')], cx.t('f64'))
    b = B(fb)
    res, cnt, w, t = (fb.reg(cx.t('f64')) for _ in range(4))
    zero = b.const('f64', 0)
    fb.op('Mov', dst=res, src=zero)
    fb.op('Mov', dst=cnt, src=zero)
    fb.op('Mov', dst=w, src=zero)
    fb.op('JNull', reg=0, offset='ret')
    fb.op('JNull', reg=1, offset='ret')
    guard = fb.try_()
    bkt = _bk_target(fb, b, cx, 0, 'end')  # no plan: no credit
    st = _state(fb, b, cx)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset='end')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('lp')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset='done')
    g = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=g, offset='lp')
    fb.op('JEq', a=g, b=0, offset='lp')
    fb.op('JEq', a=g, b=bkt, offset='lp')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, 0, g), offset='lp')  # a partner, not a rival
    gt = _bk_target(fb, b, cx, g, 'lp')
    fb.op('JNotEq', a=gt, b=bkt, offset='lp')  # the same plan
    # its posts are fresh
    age = _age(fb, b, cx, _global_map(fb, b, cx, JPT), g, t, 'lp')
    fb.op('JSGt', a=age, b=b.const('f64', JOINT_TTL), offset='lp')
    # what it presses: this village (counted), nothing (counted in the pick only), another village (its power is spent)
    sp = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, SPV), fb.dyn(g))
    fb.op('JNull', reg=sp, offset='none')
    fb.op('JNotEq', a=sp, b=fb.dyn(1), offset='lp')
    fb.op('Add', dst=cnt, a=cnt, b=b.const('f64', 1))
    fb.op('JAlways', offset='post')
    fb.label('none')
    fb.op('JTrue', cond=2, offset='lp')  # pressing: only an ally pressing this very village
    fb.label('post')
    wv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, JPV, g), fb.dyn(1))
    fb.op('JNull', reg=wv, offset='lp')
    fb.op('SafeCast', dst=w, src=wv)
    fb.op('Add', dst=res, a=res, b=w)
    fb.op('JAlways', offset='lp')
    fb.label('done')
    fb.op('Mul', dst=res, a=res, b=b.const('f64', JOINT_W))
    fb.label('end')
    fb.end_try(guard)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, JCN), fb.dyn(0), fb.dyn(cnt))
    fb.label('ret')
    fb.op('Ret', ret=res)
    return fb.build()
