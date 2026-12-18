"""The latch of vanilla's own fight retreat (stage `_rt_vlatch` of heal/retreat.py `build_retreat`, the last judge before the log).

A fight whose balance reaches the bar (RETREAT) is latched: for RETREAT_LATCH_T s every call for that warzone returns 0
(map `rvlatch`, per faction: warzone -> time), so a balance hovering at the bar doesn't flip the armies Attack / Flee every 0.5 s
(match 74). Two faults showed in killplan 030945 (Harkonnen g1975-2010, Arrakeen): the latch was one map with our forced retreats
(`rlatch`: disengage / trespass), which the raise-only passes of the march stack (`_rt_march`) and the base fights (`bkbal`) never lift, and it read 0 for
the whole 10 s whatever the fight turned into: `wzb` raw 13826 % adj 0 at g1976.5, 1.5 s after the first army fled, and the armies
that walked in next (the stack the raise calls in) were sent home one by one.
Now the vanilla latch has its own map (`rvlatch`; `rlatch` keeps the forced retreats only), is read AFTER the raise-only passes and
ends when the fight reads above RETREAT_RELEASE (we are no longer the weaker side) before RETREAT_LATCH_T s are over. A fight
that stays at or under the release keeps its 10 s as before. Logs `vret` (f, raw%, adj%, nm, nj, x, y) when a retreat latches:
nm = protected marchers (bkstate.march_member) of ours within FLEE_R of the fight, nj = those farther, within MARCH_JOIN_R: a
retreat with nm > 0 is the row to read for why the stack's raise did not hold at that call."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.bkcamp.shared import _take


def vanilla_latch(rc):
    """Act: vanilla's own retreat (final balance <= RETREAT) is latched, released above RETREAT_RELEASE."""
    (fb, zforce, bal, b, cx, helpers, raw,) = _take(rc, 'fb zforce bal b cx helpers raw')
    g5 = fb.try_()
    fb.op('JTrue', cond=zforce, offset='vl_d')  # a deliberate 0 is already latched (`rlatch`)
    fb.op('JNull', reg=0, offset='vl_d')
    fb.op('JNull', reg=1, offset='vl_d')
    now = b.field(_state(fb, b, cx), 'time')
    vm = _fac_map(fb, b, cx, 'rvlatch', 1)
    held = b.call('haxe.ds.ObjectMap.get', vm, fb.dyn(0))
    fb.op('JNull', reg=held, offset='vl_new')
    age = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=age, src=held)
    fb.op('Sub', dst=age, a=now, b=age)
    fb.op('JSGte', a=age, b=b.const('f64', RETREAT_LATCH_T), offset='vl_new')
    fb.op('JSGt', a=bal, b=_ratio(fb, b, RETREAT_RELEASE), offset='vl_free')
    fb.op('Mov', dst=bal, src=b.const('f64', 0))  # held: the retreat goes on
    fb.op('JAlways', offset='vl_d')
    fb.label('vl_free')
    b.call('haxe.ds.ObjectMap.remove', vm, fb.dyn(0))
    fb.op('JAlways', offset='vl_d')
    fb.label('vl_new')
    fb.op('JSGt', a=bal, b=_ratio(fb, b, RETREAT), offset='vl_d')
    b.call('haxe.ds.ObjectMap.set', vm, fb.dyn(0), fb.dyn(now))
    mc = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=mc, offset='vl_d')
    mcx, mcy, dx, dy = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=mcx, src=b.field(mc, 'x'))
    fb.op('Mov', dst=mcy, src=b.field(mc, 'y'))
    arm = b.field(_state(fb, b, cx), 'armies')
    fb.op('JNull', reg=arm, offset='vl_d')
    nm, nj, k = (fb.reg(cx.t('i32')) for _ in range(3))
    fb.op('Int', dst=nm, ptr=cx.code.add_i32(0).value)
    fb.op('Int', dst=nj, ptr=cx.code.add_i32(0).value)
    mo = fb.reg(cx.t('ent.Faction'))
    ma = _army_loop(fb, b, arm, b.field(arm, 'length'), k, 'vl_l', 'vl_e')
    fb.op('Mov', dst=mo, src=b.call('ent.Entity.get_owner', ma))
    fb.op('JNotEq', a=mo, b=1, offset='vl_l')
    bks.march_member(fb, b, cx, ma, 'vl_m', 'vl_l')
    fb.label('vl_m')
    _dist2(fb, b, ma, mcx, mcy, dx, dy)
    fb.op('JSGt', a=dx, b=b.const('f64', MARCH_JOIN_R * MARCH_JOIN_R), offset='vl_l')
    fb.op('JSGt', a=dx, b=b.const('f64', FLEE_R * FLEE_R), offset='vl_far')
    fb.op('Incr', dst=nm)
    fb.op('JAlways', offset='vl_l')
    fb.label('vl_far')
    fb.op('Incr', dst=nj)
    fb.op('JAlways', offset='vl_l')
    fb.label('vl_e')
    _throttle(fb, b, cx, 'vret', 0, 5, 'vl_d')
    _log_ev(fb, b, cx, helpers, 'vret', [('f', fb.get(1, 'kind')), ('raw%', raw), ('adj%', bal), ('nm', fb.dyn(nm)),
                                         ('nj', fb.dyn(nj)), ('x', mcx), ('y', mcy)])
    fb.label('vl_d')
    fb.end_try(g5)
