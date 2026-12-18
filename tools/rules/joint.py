"""Joint press (AI-POLICY §5b step 1): the coalition members aimed at one leader (armyclaims._bk_target) press its villages
together. Each member judged a leader village's softness alone against only its own spare armies (killplan 090152:
`bkpress` best% 0-103 against the 120 bar, every press dropped `weak`), although the members together had the power near
it. Now each member posts the power it has in reach of each leader village and counts the others' posts.

Maps: `jpv` faction -> ObjectMap village -> f64 power (our power there as the soft test reads it: armies in reach + cover,
x terrain; posted by the strat pick for every leader village in reach, by the keep for the pressed one), `jpt` faction ->
time of its last post, `jcn` faction -> how many allies the last `aimod_joint` call counted at that village: pressing it, or (the pick) pressing
nothing with power posted in reach of it (members that pick in one window share no press yet, so the public posts are the signal).

aimod_joint(fac, village, pressing) -> f64: JOINT_W x the posts of the other members of fac's plan (same target, not at war
with fac) younger than JOINT_TTL. pressing=False (the pick): a member counts when it presses nothing or presses this village;
pressing=True (the keep, raid's launch, the siege gate): only members pressing this very village, or whose launch on it still walks there (map `jlp`: the power it launched). 0 for a faction with no
plan. Each member still sends only its own armies; the credit only lifts the softness / keep / launch tests."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target

JPV, JPT, JCN, SPV = 'jpv', 'jpt', 'jcn', 'spv'
JLV, JLA, JLP = 'jlv', 'jla', 'jlp'  # faction -> the leader village its press launched on / the game time its armies are due there / their power


def _due(fb, b, cx, ve, arr, dst):
    """dst (f64) = the game time the armies of arr (ArrayObj) are due at entity ve: now + the farthest one's distance /
    CONTEST_SPD (the walk speed every arrival time of the mod reads)."""
    u = _uid('jdu')
    far, d, i = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=far, src=b.const('f64', 0))
    a = _army_loop(fb, b, arr, b.field(arr, 'length'), i, u + 'l', u + 'd')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', a, ve))
    fb.op('JSLte', a=d, b=far, offset=u + 'l')
    fb.op('Mov', dst=far, src=d)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')
    fb.op('SDiv', dst=far, a=far, b=b.const('f64', CONTEST_SPD))
    fb.op('Add', dst=dst, a=far, b=b.field(_state(fb, b, cx), 'time'))


def joint_launch(fb, b, cx, fac, ve, arr, pw):
    """Faction fac's launch (press or plain raid) on leader village ve with the armies of arr: record where and when they are due
    (read by aimod_jsync of the partners) and their power (`pw`: the power function's index; read by aimod_joint with pressing=True
    while they still walk there)."""
    due = fb.reg(cx.t('f64'))
    _due(fb, b, cx, ve, arr, due)
    u = _uid('jlp')
    tot, p, i = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=tot, src=b.const('f64', 0))
    a = _army_loop(fb, b, arr, b.field(arr, 'length'), i, u + 'l', u + 'd')
    fb.op('Call1', dst=p, fun=pw, arg0=a)
    fb.op('Add', dst=tot, a=tot, b=p)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, JLP), fb.dyn(fac), fb.dyn(tot))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, JLV), fb.dyn(fac), fb.dyn(ve))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, JLA), fb.dyn(fac), fb.dyn(due))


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
    # its posts are fresh
    age = _age(fb, b, cx, _global_map(fb, b, cx, JPT), g, t, 'lp')
    fb.op('JSGt', a=age, b=b.const('f64', JOINT_TTL), offset='lp')
    # what it presses: this village (counted), nothing (counted in the pick only), another village (its power is spent)
    sp = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, SPV), fb.dyn(g))
    fb.op('JNull', reg=sp, offset='none')
    fb.op('JNotEq', a=sp, b=fb.dyn(1), offset='lp')
    fb.op('JAlways', offset='post')
    fb.label('none')
    fb.op('JTrue', cond=2, offset='lnch')  # pressing: only an ally pressing this very village, or walking to it (below)
    fb.label('post')
    wv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, JPV, g), fb.dyn(1))
    fb.op('JNull', reg=wv, offset='lnch')
    fb.op('SafeCast', dst=w, src=wv)
    fb.op('JSLte', a=w, b=b.const('f64', 0), offset='lnch')
    fb.label('jadd')
    fb.op('Add', dst=cnt, a=cnt, b=b.const('f64', 1))  # an ally with power in reach of this village (or pressing it)
    fb.op('Add', dst=res, a=res, b=w)
    fb.op('JAlways', offset='lp')
    # pressing=True: an ally whose launch is on this very village and still walks to it counts the power it launched (jlp): its armies are
    # no longer ready (no post) but they are the pooled stack's, on the way (killplan 052625: a partner's power was only ever counted
    # while posted ready, never once it launched)
    fb.label('lnch')
    fb.op('JFalse', cond=2, offset='lp')
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, JLV), fb.dyn(g))
    fb.op('JNull', reg=lv, offset='lp')
    fb.op('JNotEq', a=lv, b=fb.dyn(1), offset='lp')
    la = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, JLA), fb.dyn(g))
    fb.op('JNull', reg=la, offset='lp')
    fb.op('SafeCast', dst=w, src=la)
    fb.op('JSLte', a=w, b=t, offset='lp')  # already there (or gone)
    lw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, JLP), fb.dyn(g))
    fb.op('JNull', reg=lw, offset='lp')
    fb.op('SafeCast', dst=w, src=lw)
    fb.op('JSLte', a=w, b=b.const('f64', 0), offset='lp')
    fb.op('JAlways', offset='jadd')
    fb.label('done')
    fb.op('Mul', dst=res, a=res, b=b.const('f64', JOINT_W))
    fb.label('end')
    fb.end_try(guard)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, JCN), fb.dyn(0), fb.dyn(cnt))
    fb.label('ret')
    fb.op('Ret', ret=res)
    return fb.build()


def build_jsync(cx):
    """aimod_jsync(fac, ve, arr) -> f64 seconds: how much later than now fac's press force `arr` should leave for leader
    village ve so that it arrives with the partners already on their way there (0: go now). A partner = another faction (not
    the target, not at war with fac; no plan state is read) whose press launched on ve (map `jlv`) and whose armies are still due
    there later than now (map `jla`, written by joint_launch): the wait is its due time - JOINT_SLACK - ours. It ends by
    itself when that time passes, so the farthest member leaves first and the nearer ones follow, instead of each arriving
    alone against the leader's stack. 0 for a faction with no plan."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('hl.types.ArrayObj')], cx.t('f64'))
    b = B(fb)
    res, due, need, w, t = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=res, src=b.const('f64', 0))
    fb.op('JNull', reg=0, offset='ret')
    fb.op('JNull', reg=1, offset='ret')
    fb.op('JNull', reg=2, offset='ret')
    guard = fb.try_()
    bkt = _bk_target(fb, b, cx, 0, 'end')  # no plan: nothing to wait for
    st = _state(fb, b, cx)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _due(fb, b, cx, 1, 2, due)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset='end')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('lp')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset='end')
    g = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=g, offset='lp')
    fb.op('JEq', a=g, b=0, offset='lp')
    fb.op('JEq', a=g, b=bkt, offset='lp')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, 0, g), offset='lp')  # a partner, not a rival
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, JLV), fb.dyn(g))
    fb.op('JNull', reg=lv, offset='lp')
    fb.op('JNotEq', a=lv, b=fb.dyn(1), offset='lp')  # its press is on this village
    la = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, JLA), fb.dyn(g))
    fb.op('JNull', reg=la, offset='lp')
    fb.op('SafeCast', dst=w, src=la)
    fb.op('JSLte', a=w, b=t, offset='lp')  # already there (or gone): nothing to wait for
    fb.op('Sub', dst=need, a=w, b=b.const('f64', JOINT_SLACK))
    fb.op('Sub', dst=need, a=need, b=due)
    fb.op('JSLte', a=need, b=res, offset='lp')
    fb.op('Mov', dst=res, src=need)
    fb.op('JAlways', offset='lp')
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    return fb.build()
