"""Base-kill rotation, first experiment (switch BC_ROTATE; docs/strategy/BASE-KILL-BRAINSTORM.md Plan C): does a wave army
that leaves the base's gun on a life bar get out alive?

Hook: the fight retreat wrapper (heal/retreat.py build_retreat) runs from vanilla's unitMicroManagement for every fight
of ours on every micro tick (0.5 s), the cadence that catches a gun kill of 10-13 s; the campaign pass (5 s) and the
strike tick (2 s) are too slow. `rotate_block` runs after the balance is final (terrain, supply, bkbal, bkdr, the wave
hold) and never starts a rotation while the balance is at or under RETREAT: the fight retreat (ours, vanilla's, the
DR_RETREAT_HOLD hold) keeps its fight and the rotation does not touch its armies.

Start: a wave army of this faction's current go (`bcdpa` >= `bcgt`, left within DR_WAVE_T s) in this fight (within FLEE_R
of the warzone centroid), within ROT_R of the campaign base B, with life under ROT_LIFE, while our direct raze runs
(`bcdr` within BK_DR_LIVE s), gets a Move to the point ROT_OUT_R from B on the ray B -> the army (`_move_to`: micro waits
OUR_HOLD_T s). The rows are keyed by army: map `rotm` army -> out time, `rotp` army -> phase (0 walking out, 1 seen alive
beyond ROT_SAFE_D, 2 released), and `rotl` faction -> the armies it tracks (the scan walks this list: a dead army still
shows up in it).

Hold: while the phase is under 2 and ROT_CAP s have not passed, `aimod_striking` (heal strike.py build_striking) reads
true for the army, so the direct raze, vanilla's march and our gather / stage / desert-step / spos moves leave it alone
(`held`). The wrapper scan (every ROT_T s per faction, while any fight of the faction runs) re-sends the Move every
ROT_RESEND_T s while it walks out, releases the army at ROT_BACK life or ROT_CAP s (phase 2: the raze sends it back in
on its next pass), and follows it ROT_TRACK_T s. Rows `rot` (f, act, a, hp%, d, age, why, ph): `out` (life and distance
when it left), `safe` (alive beyond ROT_SAFE_D), `back` (released; why life | cap), `in` (within ROT_R of B again),
`dead` (isDead; ph says where). Proven if 60% of exits are `safe` and `in` within 120 s; dead under 40%."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.commands import _move_to

ROT_MOVED = 'rotm'  # army -> game time it left
ROT_PHASE = 'rotp'  # army -> 0 walking out, 1 seen alive beyond ROT_SAFE_D, 2 released
ROT_LIST = 'rotl'   # faction -> ArrayObj of the armies it tracks
ROT_FAR = 15        # an army this close to the exit point (ROT_OUT_R - ROT_FAR from B) needs no more Moves


def held(fb, b, cx, army, ok, end):
    """Set bool `ok` and fall through when `army` (register) is rotating out: phase under 2 and out less than ROT_CAP s;
    jump to `end` otherwise."""
    t = b.field(_state(fb, b, cx), 'time')
    ph = _map_val(fb, b, cx, _global_map(fb, b, cx, ROT_PHASE), army, end)
    fb.op('JSGte', a=ph, b=b.const('f64', 2), offset=end)
    age = _age(fb, b, cx, _global_map(fb, b, cx, ROT_MOVED), army, t, end)
    fb.op('JSGte', a=age, b=b.const('f64', ROT_CAP), offset=end)
    fb.op('Bool', dst=ok, value=True)


def _rot_list(fb, b, cx, fac):
    top = _global_map(fb, b, cx, ROT_LIST)
    arr = fb.reg(cx.t('hl.types.ArrayObj'))
    have, new = _uid('rtlh'), _uid('rtln')
    cur = b.call('haxe.ds.ObjectMap.get', top, fb.dyn(fac))
    fb.op('JNull', reg=cur, offset=new)
    fb.op('Mov', dst=arr, src=b.cast(cur, 'hl.types.ArrayObj'))
    fb.op('JAlways', offset=have)
    fb.label(new)
    fb.op('Mov', dst=arr, src=_new_array(fb, b, cx))
    b.call('haxe.ds.ObjectMap.set', top, fb.dyn(fac), fb.dyn(arr))
    fb.label(have)
    return arr


def _row(fb, b, cx, helpers, act, ae, hp, d, age, ph, why=''):
    _log_ev(fb, b, cx, helpers, 'rot', [('f', fb.get(1, 'kind')), ('act', act), ('a', ae), ('hp%', hp), ('d', d),
                                        ('age', age), ('why', why), ('ph', ph)])


def _exit_move(fb, b, cx, a, bx, by, d, rejected):
    """Move army `a` (register; d = its distance to B, f64) to the point ROT_OUT_R from B on the ray B -> a; jump to
    `rejected` when it stands on B or the Move fails."""
    fb.op('JSLt', a=d, b=b.const('f64', 1), offset=rejected)
    f, px, py = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=f, a=b.const('f64', ROT_OUT_R), b=d)
    fb.op('Sub', dst=px, a=b.field(a, 'posx'), b=bx)
    fb.op('Mul', dst=px, a=px, b=f)
    fb.op('Add', dst=px, a=px, b=bx)
    fb.op('Sub', dst=py, a=b.field(a, 'posy'), b=by)
    fb.op('Mul', dst=py, a=py, b=f)
    fb.op('Add', dst=py, a=py, b=by)
    _move_to(fb, b, cx, a, px, py, 1, rejected=rejected)


def _scan(fb, b, cx, helpers, arr, be, bx, by, now, nxt):
    """Walk the faction's rotation list (newest first): rows `safe` / `back` / `in` / `dead`, the Move re-send, and the
    removal of an army that is done (`in`, dead, tracked ROT_TRACK_T s, or no state). Throttled to ROT_T s per faction:
    a throttled call jumps to `nxt`."""
    mt, mp, mo = (_global_map(fb, b, cx, n) for n in (ROT_MOVED, ROT_PHASE, 'ourmv'))
    zero, neg, one_f, two_f = (b.const('f64', v) for v in (0, -1, 1, 2))
    half = _ratio(fb, b, 0.5)
    zi, one = b.const('i32', 0), b.const('i32', 1)
    r_back = _ratio(fb, b, ROT_BACK)
    _throttle(fb, b, cx, 'rotscan', 1, ROT_T, nxt)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.field(arr, 'length'))
    e = fb.reg(cx.t('ent.Army'))
    ae = fb.reg(cx.t('ent.Entity'))
    ph, age, life, d, q = (fb.reg(cx.t('f64')) for _ in range(5))
    head, drop, dead, dd1, dd2, chk, rl, rc, rs, rel, trk, rs_go = (_uid(n) for n in (
        'rsh', 'rsd', 'rsx', 'rsa', 'rsb', 'rsc', 'rsl', 'rsk', 'rss', 'rsr', 'rst', 'rsg'))
    b.loop_head(head)
    fb.op('JSLte', a=k, b=zi, offset=nxt)
    fb.op('Sub', dst=k, a=k, b=one)
    fb.op('Mov', dst=e, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, k), 'ent.Army'))
    fb.op('JNull', reg=e, offset=head)
    fb.op('Mov', dst=ae, src=e)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', e), offset=dead)
    _map_val(fb, b, cx, mp, e, drop, dst=ph)
    _age(fb, b, cx, mt, e, now, drop, dst=age)
    fb.op('Mov', dst=life, src=b.call('ent.Entity.get_lifeRatio', e))
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', e, be))
    fb.op('JSGte', a=ph, b=two_f, offset=rel)
    fb.op('JSGte', a=ph, b=half, offset=chk)
    fb.op('JSLt', a=d, b=b.const('f64', ROT_SAFE_D), offset=chk)
    fb.op('Mov', dst=ph, src=one_f)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(e), fb.dyn(ph))
    _row(fb, b, cx, helpers, 'safe', ae, life, d, age, ph)
    fb.label(chk)
    fb.op('JSGte', a=life, b=r_back, offset=rl)
    fb.op('JSGte', a=age, b=b.const('f64', ROT_CAP), offset=rc)
    _age(fb, b, cx, mo, e, now, rs_go, dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', ROT_RESEND_T), offset=head)
    fb.label(rs_go)
    fb.op('JSGte', a=d, b=b.const('f64', ROT_OUT_R - ROT_FAR), offset=head)
    _exit_move(fb, b, cx, e, bx, by, d, head)
    fb.op('JAlways', offset=head)
    fb.label(rl)
    fb.op('Mov', dst=ph, src=two_f)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(e), fb.dyn(ph))
    _row(fb, b, cx, helpers, 'back', ae, life, d, age, ph, 'life')
    fb.op('JAlways', offset=head)
    fb.label(rc)
    fb.op('Mov', dst=ph, src=two_f)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(e), fb.dyn(ph))
    _row(fb, b, cx, helpers, 'back', ae, life, d, age, ph, 'cap')
    fb.op('JAlways', offset=head)
    fb.label(rel)  # released: followed until it is inside ROT_R again, or ROT_TRACK_T s
    fb.op('JSGt', a=d, b=b.const('f64', ROT_R), offset=trk)
    _row(fb, b, cx, helpers, 'in', ae, life, d, age, ph)
    fb.op('JAlways', offset=drop)
    fb.label(trk)
    fb.op('JSLt', a=age, b=b.const('f64', ROT_TRACK_T), offset=head)
    fb.label(drop)
    b.call('hl.types.ArrayObj.remove', arr, fb.dyn(e))
    b.call('haxe.ds.ObjectMap.remove', mt, fb.dyn(e))
    b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(e))
    fb.op('JAlways', offset=head)
    fb.label(dead)
    fb.op('Mov', dst=ph, src=neg)
    fb.op('Mov', dst=age, src=neg)
    _map_val(fb, b, cx, mp, e, dd1, dst=ph)
    fb.label(dd1)
    _age(fb, b, cx, mt, e, now, dd2, dst=age)
    fb.label(dd2)
    _row(fb, b, cx, helpers, 'dead', ae, zero, neg, age, ph)
    fb.op('JAlways', offset=drop)


def _start(fb, b, cx, helpers, arr, be, bx, by, now, gt, bal, end):
    """Start a rotation for each wave army of this fight (warzone reg 0) that qualifies (module doc)."""
    fb.op('JSLte', a=bal, b=_ratio(fb, b, RETREAT), offset=end)
    t = _age(fb, b, cx, _global_map(fb, b, cx, bks.RAZE_ACT), 1, now, end)
    fb.op('JSGt', a=t, b=b.const('f64', BK_DR_LIVE), offset=end)
    c = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=c, offset=end)
    wx, wy = b.field(c, 'x'), b.field(c, 'y')
    marr, mlen = _my_armies(fb, b, 1, end)
    mt, mp = _global_map(fb, b, cx, ROT_MOVED), _global_map(fb, b, cx, ROT_PHASE)
    r_life = _ratio(fb, b, ROT_LIFE)
    zero = b.const('f64', 0)
    i = fb.reg(cx.t('i32'))
    dx, dy, wl, d = (fb.reg(cx.t('f64')) for _ in range(4))
    ae = fb.reg(cx.t('ent.Entity'))
    head, done = _uid('rtsh'), _uid('rtsd')
    a = _army_loop(fb, b, marr, mlen, i, head, done)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=head)
    _dist2(fb, b, a, wx, wy, dx, dy)
    fb.op('JSGt', a=dx, b=b.const('f64', FLEE_R * FLEE_R), offset=head)
    bks.wave_left(fb, b, cx, a, head, dst=wl)
    fb.op('JSLt', a=wl, b=gt, offset=head)
    fb.op('Sub', dst=wl, a=now, b=wl)
    fb.op('JSGt', a=wl, b=b.const('f64', DR_WAVE_T), offset=head)
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', a), b=r_life, offset=head)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', a, be))
    fb.op('JSGt', a=d, b=b.const('f64', ROT_R), offset=head)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', mt, fb.dyn(a)), offset=head)
    _exit_move(fb, b, cx, a, bx, by, d, head)
    b.call('haxe.ds.ObjectMap.set', mt, fb.dyn(a), fb.dyn(now))
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(a), fb.dyn(zero))
    b.call('hl.types.ArrayObj.push', arr, fb.dyn(a))
    fb.op('Mov', dst=ae, src=a)
    _row(fb, b, cx, helpers, 'out', ae, b.call('ent.Entity.get_lifeRatio', a), d, zero, zero)
    fb.op('JAlways', offset=head)
    fb.label(done)


def rotate_block(fb, b, cx, helpers, bal, zforce):
    """Switch BC_ROTATE, in the fight retreat wrapper after the balance is final (reg 0 = warzone, reg 1 = faction)."""
    g = fb.try_()
    end, nxt = _uid('rte'), _uid('rtn')
    fb.op('JTrue', cond=zforce, offset=end)
    fb.op('JNull', reg=0, offset=end)
    fb.op('JNull', reg=1, offset=end)
    ld = _bk_target(fb, b, cx, 1, end)
    gt = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.GO_TIME), 1, end)
    mb = b.call('ent.Faction.get_mainBase', ld)
    fb.op('JNull', reg=mb, offset=end)
    be = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=be, src=mb)
    bx, by = b.field(be, 'posx'), b.field(be, 'posy')
    now = b.field(_state(fb, b, cx), 'time')
    arr = _rot_list(fb, b, cx, 1)
    _scan(fb, b, cx, helpers, arr, be, bx, by, now, nxt)
    fb.label(nxt)
    _start(fb, b, cx, helpers, arr, be, bx, by, now, gt, bal, end)
    fb.label(end)
    fb.end_try(g)
