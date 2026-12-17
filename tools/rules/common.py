"""Bytecode-building helpers and shared build state for the AI rules.
Tuning values live in thresholds.py; CastleDB reads and their cache live in game_data.py.
Rules import this shared interface; `__all__` exports the underscore helpers too."""
import json
import weakref
from fractions import Fraction
from pathlib import Path

from inject import FB  # noqa: F401
import logschema
from aware import B  # noqa: F401

from rules.game_data import _WORK, _DB, game_rows, const_index, no_building_factions
from rules.thresholds import *  # noqa: F401,F403


def __getattr__(name):
    """`from rules.common import *` reads `__all__` here, after the whole body ran: every name defined anywhere in this
    file (underscore helpers too) is exported, wherever it sits. Never write a hand-placed `__all__` list."""
    if name == '__all__':
        return [n for n in globals() if not n.startswith('__')]
    raise AttributeError(name)


def _fcache_int(fb, b, cx, idx, fac):
    """i32 = Const.fValuesCache[const_index(idx)][fac.aiDifficulty] (idx: constant id; per-difficulty, read as tryAction does)."""
    c = fb.reg(cx.t('$Const'))
    fb.op('GetGlobal', dst=c, **{'global': cx.global_of('$Const')})
    out = b.const('i32', 0)
    done = _uid('fc')
    cache = b.field(c, 'fValuesCache')
    fb.op('JNull', reg=cache, offset=done)
    row = b.cast(b.call('hl.types.ArrayObj.getDyn', cache, b.const('i32', const_index(idx))), 'hl.types.ArrayBytes_Float')
    fb.op('JNull', reg=row, offset=done)
    v = b.call('hl.types.ArrayBytes_Float.getDyn', row, b.call('ent.Faction.get_aiDifficulty', fac))
    fb.op('JNull', reg=v, offset=done)
    f = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=f, src=v)
    fb.op('ToInt', dst=out, src=f)
    fb.label(done)
    return out


def _alloc_fn(cx):
    """Static ArrayObj.alloc (unnamed): the Call1 after `Type; Call2 alloc_array; UnsafeCast` in tryArmyAction.
    Returns (alloc_array, alloc, [type reg type, native array type, cast type]) copied from that site."""
    f = cx.fn('logic.ai.AIMilitary.tryArmyAction')
    ops = f.ops
    nat = {n.findex.value for n in cx.code.natives if n.name.resolve(cx.code) == 'alloc_array'}
    for i in range(len(ops) - 2):
        if ops[i].op == 'Call2' and ops[i].df['fun'].value in nat and ops[i + 1].op == 'UnsafeCast' \
                and ops[i + 2].op == 'Call1':
            c = ops[i].df
            regs = [f.regs[c['arg0'].value].value, f.regs[c['dst'].value].value, f.regs[ops[i + 1].df['dst'].value].value]
            return c['fun'].value, ops[i + 2].df['fun'].value, regs
    raise ValueError('behave: ArrayObj.alloc pattern not found')


def _ratio(fb, b, v):
    """f64 register = v (crashlink has no float constants: an int / int division, correctly rounded, so any exact
    fraction gives its nearest double). A multiple of 0.01 emits n / 100 as always. Else the nearest fraction with a
    denominator up to 1000 (TEN_UP 0.056 = 56 / 1000, SUP_RESERVE 16.667 = 50 / 3) when it matches v to 1e-9. A value
    with no such fraction (a trig value, data-derived) keeps the two-decimal rounding: never a tuned constant."""
    r = fb.reg(fb.cx.t('f64'))
    n100 = round(v * 100)
    if abs(v * 100 - n100) <= 1e-9:
        num, den = n100, 100
    else:
        fr = Fraction(v).limit_denominator(1000)
        num, den = (fr.numerator, fr.denominator) if abs(float(fr) - v) <= 1e-9 else (n100, 100)
    fb.op('SDiv', dst=r, a=b.const('f64', int(num)), b=b.const('f64', int(den)))
    return r


def _state(fb, b, cx):
    gs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    return b.field(b.field(gs, 'inst'), 'state')


def _army_loop(fb, b, arr, alen, i, name, done, transported=False):
    """Loop head: next live ent.Army from arr (skips null, militia, transported, dead). Returns the army register.
    transported=True keeps armies in transit (worm ride, shuttle): the hostile-army queries judge them by the fog
    memory only (rules/intel._ghost), where they were last seen boarding."""
    fb.op('Int', dst=i, ptr=b.code.add_i32(0).value)
    b.loop_head(name)
    fb.op('JSGte', a=i, b=alen, offset=done)
    a = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'ent.Army')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=a, offset=name)
    fb.op('JTrue', cond=b.field(a, 'isMilitia'), offset=name)
    if not transported:
        fb.op('JTrue', cond=b.call('ent.Entity.isTransported', a), offset=name)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', a), offset=name)
    return a


def _defends(fb, b, cx, fac, a, ds, none):
    """ds = the entity fac's Defense order defends (AIOrderType 2 Defense(ent.Entity): a structure of ours) for
    the order army a is in; jump to `none` when a is in no Defense order (the scan goes newest order first)."""
    ords = b.field(b.field(b.field(fac, 'aiController'), 'aiOrders'), 'orders')
    fb.op('JNull', reg=ords, offset=none)
    k, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    lo = _uid('dfo')
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head(lo)
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset=none)
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', lo)
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset=lo)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ou, fb.dyn(a)), offset=lo)
    ot = b.field(o, 'type')
    fb.op('EnumIndex', dst=ix, value=ot)
    nxt = lo  # an army in two orders (Patrol and Defense) is found in either
    fb.op('JNotEq', a=ix, b=b.const('i32', DEFENSE), offset=nxt)
    st = fb.reg(cx.t('ent.Entity'))
    fb.op('EnumField', dst=st, value=ot, construct=DEFENSE, field=0)
    fb.op('JNull', reg=st, offset=nxt)
    fb.op('Mov', dst=ds, src=st)


def _order_of(fb, b, cx, fac, a, dst, none):
    """dst = the live order of fac holding army a (highest priority, the newest on a tie: vanilla's hasOrder scan);
    jump to `none` when it is in none. Never read `Unit.aiOrder`: only AIOrders.init (controller start / save load)
    writes it, so it is null all match long and stale after a load."""
    fb.op('Null', dst=dst)
    fb.op('JNull', reg=fac, offset=none)
    ctl = b.field(fac, 'aiController')  # null for a human player
    fb.op('JNull', reg=ctl, offset=none)
    aio = b.field(ctl, 'aiOrders')
    fb.op('JNull', reg=aio, offset=none)
    ords = b.field(aio, 'orders')
    fb.op('JNull', reg=ords, offset=none)
    k, bp = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=bp, src=b.const('i32', -1))
    lo, dn = _uid('oof'), _uid('oofd')
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head(lo)
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset=dn)
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', lo)
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset=lo)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ou, fb.dyn(a)), offset=lo)
    pr = b.field(o, 'priority')
    fb.op('JSLte', a=pr, b=bp, offset=lo)  # newest first (backwards): a tie keeps the newer one
    fb.op('Mov', dst=bp, src=pr)
    fb.op('Mov', dst=dst, src=o)
    fb.op('JAlways', offset=lo)
    fb.label(dn)
    fb.op('JNull', reg=dst, offset=none)


def _unreach(fb, b, cx, s_e, t, yes, fac=None):
    """Jump to `yes` when siege target s_e is out of supply reach: our last order on it (map `aord`, set by the
    launch gate; fac given: only an order of fac's, the maps are keyed by target and another faction's launch must not
    block us) died in Waiting (phase < REGROUP, units emptied by stop: vanilla's path supply check or a refused
    Shuttle step), launched (map `alaunch`) less than UNREACH_T before t, and its faction holds no free Supply Drop
    (map `sdfree` within SD_FRESH: sdrop-trip lifts the check) or that launch already ran with one (map `asd`)."""
    no = _uid('unr')
    ov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'aord'), fb.dyn(s_e))
    fb.op('JNull', reg=ov, offset=no)
    po = b.cast(ov, 'logic.ai.AIOrder')
    fb.op('JNull', reg=po, offset=no)
    pos = b.field(po, 'orders')
    fb.op('JNull', reg=pos, offset=no)
    pct = b.field(pos, 'controller')
    fb.op('JNull', reg=pct, offset=no)
    pfac = b.field(pct, 'owner')
    fb.op('JNull', reg=pfac, offset=no)
    if fac is not None:
        fb.op('JNotEq', a=pfac, b=fac, offset=no)
    fb.op('JSGte', a=b.field(po, 'phase'), b=b.const('i32', REGROUP), offset=no)
    pu = b.field(po, 'units')
    fb.op('JNull', reg=pu, offset=no + 'd')
    fb.op('JSGt', a=b.field(pu, 'length'), b=b.const('i32', 0), offset=no)  # still waiting, alive
    fb.label(no + 'd')
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'alaunch'), fb.dyn(s_e))
    fb.op('JNull', reg=lv, offset=no)
    lq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=lq, src=lv)
    fb.op('Sub', dst=lq, a=t, b=lq)
    fb.op('JSGte', a=lq, b=b.const('f64', UNREACH_T), offset=no)
    # that launch already had a free drop's lift (map `asd`, siege.py launch record) and still died: the drop can't
    # make this trip, no waiver
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'asd'), fb.dyn(s_e)), offset=yes)
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sdfree'), fb.dyn(pfac))
    fb.op('JNull', reg=sv, offset=no + 'w')
    sq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sq, src=sv)
    fb.op('Sub', dst=sq, a=t, b=sq)
    fb.op('JSLte', a=sq, b=b.const('f64', SD_FRESH), offset=no)
    # a worm ride available (rules/ride.py map `wfree`): the worm plan has no supply check and rides most of the way;
    # not for a target whose ride plan failed lately (map `wbad`, within UNREACH_T: no thumper slots from there)
    fb.label(no + 'w')
    wbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wbad'), fb.dyn(s_e))
    fb.op('JNull', reg=wbv, offset=no + 'wr')
    wbq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=wbq, src=wbv)
    fb.op('Sub', dst=wbq, a=t, b=wbq)
    fb.op('JSLt', a=wbq, b=b.const('f64', UNREACH_T), offset=yes)
    fb.label(no + 'wr')
    _ride_free(fb, b, cx, pfac, t, yes)
    fb.label(no)


def _box_true(fb, cx, dst):
    """dst (a Null<Bool> register, e.g. Zone.getDistanceToPlayerTerritory's considerAirfields) = boxed true. A raw
    Bool op into a Null<Bool> register leaves a non-pointer the callee dereferences: it threw inside our traps, and
    the rules calling it (Annex scores, the Supply Drop / worm reach in isInSupplyRange, raid expansion room, the
    sdrop trip lock) silently fell back to vanilla (bcheck `Bool ptr`)."""
    tb = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=tb, value=True)
    fb.op('ToDyn', dst=dst, src=tb)


def _ride_free(fb, b, cx, fac, t, no):
    """Jump to `no` unless fac can ride a worm now (rules/ride.py map `wfree`: a thumper not claimed by another
    order, refreshed every RIDE_CHECK s, fresh within RIDE_FRESH)."""
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfree'), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=no)
    rq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rq, src=rv)
    fb.op('Sub', dst=rq, a=t, b=rq)
    fb.op('JSGt', a=rq, b=b.const('f64', RIDE_FRESH), offset=no)


def _ride_reach(fb, b, cx, fac, s, no):
    """Jump to `no` when the engine would refuse a worm ride plan to the structure s (ent.Entity reg; null: no verdict,
    falls through) of fac (REVERSING "Worm ride thumper slots"): fillWormAttackSteps floods the faction's PathGrid from the
    landing point (the sand cell nearest the target) within WormRiding.getMaxTravelDist, and the thumper slots are only
    accepted on cells of OUR zones that are sand (gameFlags 1 | 16, all required), so the flood must reach such a cell.
    The same two PathGrid.findNearest queries, run synchronously; the cost metric is the engine's (sand +0.25, a zone
    not ours +1, a deep desert not ours +3 per unit), so a target behind enemy deep desert is refused at ~95 units while
    one beside our land rides 300. The verdict is kept RIDE_REACH_T s per target (map `wrch`: +time = rides, -time =
    refused). Any error or missing grid: no verdict (the ride stays assumed). Not the slot packing (n armies in a 30 disc):
    that stays the engine's refusal (`wstall` plan)."""
    u = _uid('rrc')
    refuse = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=refuse, value=False)
    g = fb.try_()
    fb.op('JNull', reg=fac, offset=u + 'e')
    fb.op('JNull', reg=s, offset=u + 'e')
    f64 = cx.t('f64')
    now, v, age, zero = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('Mov', dst=zero, src=b.const('f64', 0))
    wrch = _global_map(fb, b, cx, 'wrch')
    cv = b.call('haxe.ds.ObjectMap.get', wrch, fb.dyn(s))
    fb.op('JNull', reg=cv, offset=u + 'f')
    fb.op('SafeCast', dst=v, src=cv)
    fb.op('JSLt', a=v, b=zero, offset=u + 'n')
    fb.op('Sub', dst=age, a=now, b=v)  # a fresh "rides"
    fb.op('JSGt', a=age, b=b.const('f64', RIDE_REACH_T), offset=u + 'f')
    fb.op('JAlways', offset=u + 'e')
    fb.label(u + 'n')
    fb.op('Add', dst=age, a=now, b=v)  # a fresh "refused"
    fb.op('JSGt', a=age, b=b.const('f64', RIDE_REACH_T), offset=u + 'f')
    fb.op('Bool', dst=refuse, value=True)
    fb.op('JAlways', offset=u + 'e')
    fb.label(u + 'f')
    pg = b.field(fac, 'pathGrid')
    fb.op('JNull', reg=pg, offset=u + 'e')
    fn = cx.fn('world.PathGrid.findNearest')
    pt_t = cx.code.types[fn.type.value].definition.ret.value
    # 1: the landing point, the sand cell nearest the target (the engine's own query: walk 128, stop 158 | 32, flag 16)
    p1 = fb.reg(pt_t)
    fb.op('New', dst=p1)
    fb.op('SetField', obj=p1, field=cx.field(pt_t, 'x'), src=b.field(s, 'posx'))
    fb.op('SetField', obj=p1, field=cx.field(pt_t, 'y'), src=b.field(s, 'posy'))
    q1 = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=q1)
    b.put(q1, 'from', p1)
    b.put(q1, 'walkCollision', b.const('i32', 128))
    b.put(q1, 'stopCollision', b.const('i32', 158 | 32))
    b.put(q1, 'gameFlags', b.const('i32', 16))
    land = b.call('world.PathGrid.findNearest', pg, fb.dyn(q1))
    fb.op('JNull', reg=land, offset=u + 'x')  # no landing point: no ride
    # 2: our own sand within the worm range of it (the flood of the plan; flags 1 | 16 | 4096 = own zone AND sand)
    wr = b.call('ent.Faction.get_wormRiding', fac)
    fb.op('JNull', reg=wr, offset=u + 'e')
    q2 = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=q2)
    b.put(q2, 'from', land)
    b.put(q2, 'walkCollision', b.const('i32', 222 | 32))
    b.put(q2, 'maxCost', b.call('logic.faction.WormRiding.getMaxTravelDist', wr))
    b.put(q2, 'gameFlags', b.const('i32', 1 | 16 | 4096))
    own = b.call('world.PathGrid.findNearest', pg, fb.dyn(q2))
    fb.op('JNotNull', reg=own, offset=u + 'y')
    fb.label(u + 'x')
    fb.op('Bool', dst=refuse, value=True)
    fb.op('Neg', dst=v, src=now)
    fb.op('JAlways', offset=u + 's')
    fb.label(u + 'y')
    fb.op('Mov', dst=v, src=now)
    fb.label(u + 's')
    b.call('haxe.ds.ObjectMap.set', wrch, fb.dyn(s), fb.dyn(v))
    fb.label(u + 'e')
    fb.end_try(g)
    fb.op('JTrue', cond=refuse, offset=no)


def _ride_leg(fb, b, cx, fac, t, d, critical=False, s=None):
    """d (f64 reg) -> the walking part of a trip d long when fac's plan gate (rules/ride.py) would ride it, in place:
    a thumper free (_ride_free), d >= RIDE_MIN, and d >= RIDE_FAR or RIDE_SPARE free (map `wfreen`; critical=True: a
    contest, the last free one is enough), and the engine would accept a ride plan to the structure s when given
    (_ride_reach). The ride covers RIDE_LEG of it at no supply. Unchanged otherwise."""
    u = _uid('rleg')
    fb.op('JSLt', a=d, b=b.const('f64', RIDE_MIN), offset=u)
    _ride_free(fb, b, cx, fac, t, u)
    if not critical:
        fb.op('JSGte', a=d, b=b.const('f64', RIDE_FAR), offset=u + 'f')
        fv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfreen'), fb.dyn(fac))
        fb.op('JNull', reg=fv, offset=u)
        fq = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=fq, src=fv)
        fb.op('JSLt', a=fq, b=b.const('f64', RIDE_SPARE), offset=u)
        fb.label(u + 'f')
    if s is not None:
        _ride_reach(fb, b, cx, fac, s, u)
    fb.op('Sub', dst=d, a=d, b=b.const('f64', RIDE_LEG))
    fb.op('JSGte', a=d, b=b.const('f64', 0), offset=u)
    fb.op('Mov', dst=d, src=b.const('f64', 0))
    fb.label(u)


def _my_armies(fb, b, fac, fail):
    arr = b.cast(fb.get(fac, 'armies', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=fail)
    return arr, b.field(arr, 'length')


def _riding(fb, b, cx, helpers, fac, order, units, event, skip):
    """Jump to `skip` when an army of `units` is transported (worm ride, shuttle: _army_loop skips it, so an order's
    power reads 0 in transit); logs `event` (f, a) once per order per 10 s."""
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    head, done, clr = _uid('rd'), _uid('rdd'), _uid('rdc')
    rm = _global_map(fb, b, cx, 'ride')
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(units, 'length'), offset=clr)
    a = b.cast(b.call('hl.types.ArrayObj.getDyn', units, k), 'ent.Army')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=a, offset=head)
    fb.op('JFalse', cond=b.call('ent.Entity.isTransported', a), offset=head)
    # held at most RIDE_MAX s per order (map `ride` order -> first seen): a hidden army must not freeze it
    q = fb.reg(cx.t('f64'))
    rv = b.call('haxe.ds.ObjectMap.get', rm, fb.dyn(order))
    tnow = b.field(_state(fb, b, cx), 'time')
    first = _uid('rdf')
    fb.op('JNull', reg=rv, offset=first)
    fb.op('SafeCast', dst=q, src=rv)
    fb.op('Sub', dst=q, a=tnow, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', RIDE_MAX), offset=done)
    fb.op('JAlways', offset=first + 'l')
    fb.label(first)
    b.call('haxe.ds.ObjectMap.set', rm, fb.dyn(order), fb.dyn(tnow))
    fb.label(first + 'l')
    _throttle(fb, b, cx, event, order, 10, skip)
    _log_ev(fb, b, cx, helpers, event, [('f', fb.get(fac, 'kind')), ('a', a)])
    fb.op('JAlways', offset=skip)
    fb.label(clr)  # nobody in transit: the next ride gets a fresh RIDE_MAX
    b.call('haxe.ds.ObjectMap.remove', rm, fb.dyn(order))
    fb.label(done)


def _redirect(cx, target, callers, wrapper, new_ids=None, arg=None, path=()):
    """Point the one `target` call in each of `callers` at `wrapper`. `arg` (+ `path`) names the faction of a wrapper
    that carries a decision: a vanilla faction (rules/vgate.py) then reaches `target` itself."""
    tid = cx.fn(target).findex.value
    from rules import cost  # lazy: rules.cost imports the log helpers of this module
    short = '.'.join(target.replace('$', '').split('.')[-2:])
    cost.split(cx, wrapper, tid, 'vanilla.' + short, new_ids)  # rules/cost.py: the vanilla call inside the wrapper, apart
    wrapper = cost.proxy(cx, wrapper, 'redir.' + short, new_ids)  # rules/cost.py: its real time
    if arg is not None:
        from rules.vgate import gated  # local: rules.vgate imports this module
        wrapper = gated(cx, tid, wrapper, new_ids, arg, path)
    n = 0
    for caller in callers:
        sites = [op for op in cx.fn(caller).ops if op.op.startswith('Call') and op.df.get('fun') is not None
                 and op.df['fun'].value == tid]
        if len(sites) != 1:
            raise ValueError(f'turret cover: expected 1 {target} call in {caller}, found {len(sites)}')
        sites[0].df['fun'].value = wrapper
        n += 1
    return n


def _new_array(fb, b, cx):
    """Empty hl.types.ArrayObj, built the way the compiler does it."""
    nat, alloc, (t_ty, t_raw, t_cast) = _alloc_fn(cx)
    ty = fb.reg(t_ty)
    fb.op('Type', dst=ty, ty=cx.t('ent.Unit'))
    raw, raw2 = fb.reg(t_raw), fb.reg(t_cast)
    fb.op('Call2', dst=raw, fun=nat, arg0=ty, arg1=b.const('i32', 0))
    fb.op('UnsafeCast', dst=raw2, src=raw)
    arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Call1', dst=arr, fun=alloc, arg0=raw2)
    return arr


def _tick(fb, b, cx, t, period, skip):
    """Jump to `skip` unless floor(t/period) != floor((t-dt)/period) (dt = reg 1)."""
    p = b.const('f64', period)
    q1, t2, q2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=q1, a=t, b=p)
    fb.op('Sub', dst=t2, a=t, b=1)
    fb.op('SDiv', dst=q2, a=t2, b=p)
    fb.op('JEq', a=b.to_int(q1), b=b.to_int(q2), offset=skip)


GLOBALS = {}       # name -> (weak ref to the code, global index): added globals, one set per boot file build. Weak, so
                   # a released build's code is freed: a strong ref kept the last build (~1.1 GB) alive into the next


def globals_of(code):
    """{name: global index} of the globals added to `code`."""
    return {name: g for name, (ref, g) in GLOBALS.items() if ref() is code}


_UID = [0]


def _strong_site(fb, b, st, yes):
    """Jump to `yes` if structure st (ent.Structure reg, may be null) is a sietch or a renegade base."""
    no = _uid('_ss')
    fb.op('JNull', reg=st, offset=no)
    fb.op('JTrue', cond=b.call('ent.Structure.isSietch', st), offset=yes)
    fb.op('JTrue', cond=b.call('ent.Structure.isRenegadeBase', st), offset=yes)
    fb.label(no)


def _atk_cover(fb, b, m, st=None):
    """m = our turret cover at an attack target -> x OWN_COVER_ATK; 0 when st (the target structure, ent.Structure
    reg) is a sietch / renegade base: its garrison is fought at the target, not under our guns."""
    z, d = _uid('_acz'), _uid('_acd')
    if st is not None:
        _strong_site(fb, b, st, z)
    fb.op('Mul', dst=m, a=m, b=_ratio(fb, b, OWN_COVER_ATK))
    fb.op('JAlways', offset=d)
    fb.label(z)
    fb.op('Mov', dst=m, src=b.const('f64', 0))
    fb.label(d)


def _strong_tf(fb, b, tf, st):
    """tf = 1 when st is a sietch / renegade base: the terrain factor's reasons (we heal and resupply on our zone,
    they drain) don't hold for a garrison that needs neither (Tabmah lay in Harkonnen's zone: bar / 1.3)."""
    d = _uid('_stf')
    one = _uid('_st1')
    _strong_site(fb, b, st, one)
    fb.op('JAlways', offset=d)
    fb.label(one)
    fb.op('Mov', dst=tf, src=b.const('f64', 1))
    fb.label(d)


def _uid(prefix):
    _UID[0] += 1
    return f'{prefix}{_UID[0]}'


def _global_map(fb, b, cx, name):
    """Added global haxe.ds.ObjectMap `name` (state kept between calls; not saved with the game), created on
    first use. Maps: 'hunt' faction -> last hunt start time; 'heal'/'retreat' key -> last log time (throttle)."""
    om_t = cx.t('haxe.ds.ObjectMap')
    if name not in GLOBALS or GLOBALS[name][0]() is not cx.code:
        from crashlink.core import tIndex
        ti = tIndex()
        ti.value = om_t
        cx.code.global_types.append(ti)
        GLOBALS[name] = (weakref.ref(cx.code), len(cx.code.global_types) - 1)
    g = GLOBALS[name][1]
    r = fb.reg(om_t)
    have = _uid('havemap')
    fb.op('GetGlobal', dst=r, **{'global': g})
    fb.op('JNotNull', reg=r, offset=have)
    fb.op('New', dst=r)
    v = fb.reg(cx.t('void'))
    ctor = cx.fn('haxe.ds.$ObjectMap.__constructor__')
    fb.op('Call1', dst=v, fun=ctor.findex.value, arg0=r)
    fb.op('SetGlobal', src=r, **{'global': g})
    fb.label(have)
    return r


def _fac_map(fb, b, cx, name, fac):
    """Per-faction ObjectMap: global map `name` faction -> its own ObjectMap (created on first use). For state two
    factions must not overwrite (one-value-per-key maps flip when both write the same key)."""
    top = _global_map(fb, b, cx, name)
    om_t = cx.t('haxe.ds.ObjectMap')
    r = fb.reg(om_t)
    have, new = _uid('fmh'), _uid('fmn')
    cur = b.call('haxe.ds.ObjectMap.get', top, fb.dyn(fac))
    fb.op('JNull', reg=cur, offset=new)
    fb.op('Mov', dst=r, src=b.cast(cur, 'haxe.ds.ObjectMap'))
    fb.op('JAlways', offset=have)
    fb.label(new)
    fb.op('New', dst=r)
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value, arg0=r)
    b.call('haxe.ds.ObjectMap.set', top, fb.dyn(fac), fb.dyn(r))
    fb.label(have)
    return r


def _throttle(fb, b, cx, name, key, period, skip):
    """Jump to `skip` if map `name` saw `key` less than `period` game seconds ago; else record now and fall through."""
    mp = _global_map(fb, b, cx, name)
    t = b.field(_state(fb, b, cx), 'time')
    last = b.call('haxe.ds.ObjectMap.get', mp, fb.dyn(key))
    go = _uid('thr')
    fb.op('JNull', reg=last, offset=go)
    lf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=lf, src=last)
    fb.op('Sub', dst=lf, a=t, b=lf)
    fb.op('JSLt', a=lf, b=b.const('f64', period), offset=skip)
    fb.label(go)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(key), fb.dyn(t))




def _annex_cost(fb, b, cx, st, fac):
    """f64 register: structure `st`'s Annex cost for faction `fac` (sum of the cost entries' qty, as rules/annex.py
    reads it; 0 when it has no siege component or no cost)."""
    oc = cx.fn('ent.comp.SiegeComponent.getOccupationActionCost')
    ft = cx.code.types[oc.type.value].definition
    onull = fb.reg(ft.args[2].value)
    fb.op('Null', dst=onull)
    dst, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    done, head = _uid('acd'), _uid('acl')
    sg = b.field(st, 'siege')
    fb.op('JNull', reg=sg, offset=done)
    arr = fb.reg(ft.ret.value)
    fb.op('Call4', dst=arr, fun=oc.findex.value, arg0=sg, arg1=fb.string('Annex'), arg2=onull, arg3=fac)
    fb.op('JNull', reg=arr, offset=done)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=done)
    qd = fb.get(b.call('hl.types.ArrayObj.getDyn', arr, k), 'qty')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=qd, offset=head)
    fb.op('SafeCast', dst=q, src=qd)
    fb.op('Add', dst=dst, a=dst, b=q)
    fb.op('JAlways', offset=head)
    fb.label(done)
    return dst


def _has_trait(fb, b, cx, obj, tid, yes):
    """Jump to `yes` when game object `obj` (a zone, structure, unit) carries trait `tid` (TraitsManager.has)."""
    tm = b.call('ent.Object.get_traits', obj)
    no = _uid('htn')
    fb.op('JNull', reg=tm, offset=no)
    hf = cx.fn('logic.TraitsManager.has')
    ha = [a.value for a in cx.code.types[hf.type.value].definition.args]
    regs = [tm, fb.string(tid)]
    for k in range(2, len(ha)):
        r = fb.reg(ha[k])
        fb.op('Null', dst=r)
        regs.append(r)
    hr = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=hr, fun=hf.findex.value, args=regs)
    fb.op('JTrue', cond=hr, offset=yes)
    fb.label(no)


def _map_val(fb, b, cx, m, key, missing, dst=None, typ='f64'):
    """Map `m`[key] cast to `typ` in a register (`dst`, or a new one allocated after the read, like the inline form);
    jump to `missing` when the key is absent."""
    v = b.call('haxe.ds.ObjectMap.get', m, fb.dyn(key))
    fb.op('JNull', reg=v, offset=missing)
    q = dst if dst is not None else fb.reg(cx.t(typ))
    fb.op('SafeCast', dst=q, src=v)
    return q

def _age(fb, b, cx, m, key, t, missing, dst=None):
    """Age of a time stamp: `t` - map `m`[key] (an f64 game time) in an f64 register (`dst`, or a new one allocated
    after the read, like the inline form); jump to `missing` when the key is absent. The caller compares it."""
    v = b.call('haxe.ds.ObjectMap.get', m, fb.dyn(key))
    fb.op('JNull', reg=v, offset=missing)
    q = dst if dst is not None else fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=v)
    fb.op('Sub', dst=q, a=t, b=q)
    return q


def _dist2(fb, b, e, x, y, dst, tmp):
    """`dst` = squared distance from entity `e` to point (x, y) (registers); `tmp` is scratch."""
    fb.op('Sub', dst=dst, a=b.field(e, 'posx'), b=x)
    fb.op('Mul', dst=dst, a=dst, b=dst)
    fb.op('Sub', dst=tmp, a=b.field(e, 'posy'), b=y)
    fb.op('Mul', dst=tmp, a=tmp, b=tmp)
    fb.op('Add', dst=dst, a=dst, b=tmp)


def _supply_share(fb, b, cx, a, nosup, q=None):
    """Army `a`'s supply / max supply in an f64 register (`q`, or a new one allocated after the max-supply test, like
    the inline form); jump to `nosup` for an army without supply (max <= 0)."""
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', a), b=b.const('f64', 0), offset=nosup)
    if q is None:
        q = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=q, a=b.call('ent.Army.get_supply', a), b=b.call('ent.Army.get_maxSupply', a))
    return q

def _log_ev(fb, b, cx, helpers, event, fields):
    """Log one AIMOD event: fields = [(key, reg | str[, tag])]; f64 regs are logged x100 as ints when key ends with
    '%', entities through the entity describer, strings as given. The row is declared in the log contract
    (logschema, docs/LOG-CONTRACT.md); a field's tag comes from its register unless given."""
    logschema.declare(event, [(f[0].rstrip('%'), f[2] if len(f) > 2 else 'str' if isinstance(f[1], str)
                               else 'int' if f[0].endswith('%') else logschema.reg_tag(fb, f[1], f64='int'))
                              for f in fields], True, logschema.caller())
    fields = [f[:2] for f in fields]
    d = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=d)
    b.put(d, 'e', fb.string(event))
    for k, r in fields:
        if isinstance(r, str):
            b.put(d, k, fb.string(r))
        elif k.endswith('%'):
            x = fb.reg(cx.t('f64'))
            fb.op('Mul', dst=x, a=r, b=b.const('f64', 100))
            b.put(d, k[:-1], b.to_int(x))
        elif fb.regs[r] == cx.t('f64'):
            b.put(d, k, b.to_int(r))
        elif fb.regs[r] in (cx.t('ent.Entity'), cx.t('ent.Army'), cx.t('ent.Structure')):
            er = fb.reg(cx.t('dyn'))
            src = r
            if fb.regs[r] != cx.t('ent.Entity'):
                src = fb.reg(cx.t('ent.Entity'))
                fb.op('Mov', dst=src, src=r)
            fb.op('Call1', dst=er, fun=helpers['ent'], arg0=fb.dyn(src))
            b.put(d, k, er)
        else:
            b.put(d, k, r)
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=helpers['log'], arg0=fb.dyn(d))


def field_name_t(cx, obj_type, index):
    return cx.code.types[obj_type].definition.resolve_fields(cx.code)[index].name.resolve(cx.code)



def _fc_theirs(fb, b, cx, helpers, fac, place, dst, T=FC_REACT_T, contest=False, partner_credit=True):
    """dst = the battle forecast's their side at entity `place` over T (rules/forecast.py: hostile armies that can be
    there, at least the owner's armies as we know them for another faction's structure, enemy turret cover, the
    militia of a structure not ours): the one sizing measure for hunt / raid / strat (rules/forecast.py; was
    aimod_react within LOCAL + each rule's cover / militia sum). Our side isn't computed (an empty unit list). 0 when
    the forecast failed. Neutral raiders aren't in it: callers that face them add aimod_neutral. contest=True: the
    place is a village we contest against its besieger: its militia / owner aren't counted (aimod_forecast_c).
    partner_credit=False reads the same forecast before partner credit, for callers summing coalition armies."""
    arr = _new_array(fb, b, cx)
    tt = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=tt, value=True)
    r = fb.reg(cx.t('f64'))
    pe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=pe, src=place)
    fb.op('CallN', dst=r, fun=helpers['forecast_c' if contest else 'forecast'], args=[fac, pe, b.const('f64', T), tt, arr])
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    skip = _uid('fcth')
    # A caller summing coalition armies on its own side must not also discount them from the enemy.
    side = 'fct' if partner_credit else 'fct_raw'
    vt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, side), fb.dyn(fac))
    fb.op('JNull', reg=vt, offset=skip)
    fb.op('SafeCast', dst=dst, src=vt)
    fb.label(skip)


def _has_op(fb, b, cx, fac, mid, yes):
    """Jump to `yes` when faction fac has mission `mid` in preparation (started) or complete and unused (any
    target). Each getMissions result is a shared static array: scanned before the next mission call."""
    no = _uid('hop')
    mm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=mm, offset=no)
    for getter, held in (('getStartedMissions', False), ('getCompleteMissions', True)):
        gf = cx.fn('logic.faction.MissionManager.' + getter)
        nul = fb.reg(cx.code.types[gf.type.value].definition.args[1].value)
        fb.op('Null', dst=nul)
        arr = b.call('logic.faction.MissionManager.' + getter, mm, nul)
        u = _uid('hopl')
        fb.op('JNull', reg=arr, offset=u + 'd')
        i = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=i, src=b.const('i32', 0))
        b.loop_head(u)
        fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=u + 'd')
        m = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'logic.faction.Mission')
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=m, offset=u)
        mi = b.field(m, 'id')
        fb.op('JNull', reg=mi, offset=u)
        fb.op('JNotEq', a=b.call('String.__compare', mi, fb.dyn(fb.string(mid))), b=b.const('i32', 0), offset=u)
        if held:
            fb.op('JTrue', cond=b.field(m, 'hasBeenUsed'), offset=u)
        fb.op('JAlways', offset=yes)
        fb.label(u + 'd')
    fb.label(no)


def _bk_partner(fb, b, cx, fac, e, yes):
    """Jump to `yes` when fac and e are both in a base-kill plan (rules/victory.py, level >= 1) against the same target and e
    isn't that target: partners (no war between them; user: the coalition broke its own truces over border villages). Two
    factions aimed at different enemies are not partners."""
    no = _uid('bkpn')
    bkt = _bk_target(fb, b, cx, fac, no)
    fb.op('JEq', a=bkt, b=e, offset=no)
    et = _bk_target(fb, b, cx, e, no)
    fb.op('JEq', a=et, b=bkt, offset=yes)
    fb.label(no)


def _bk_split(fb, b, cx, fac, owner, yes, no):
    """Jump to `yes` when `owner` (a Faction register) is fac's base-kill target (rules/victory.py, fac's level >= 1)
    and another faction in the plan against the same target (level >= 1, not fac, not the target) is at war with it: the army is
    pulled several ways (BK_SPLIT); else to `no`. Used by the siege sizing (siege.py), the forecast's their side
    (forecast.py) and the home need (world.aimod_home)."""
    bkt = _bk_target(fb, b, cx, fac, no)
    fb.op('JNull', reg=owner, offset=no)
    fb.op('JNotEq', a=bkt, b=owner, offset=no)
    pst = _state(fb, b, cx)
    pfs = b.cast(fb.get(pst, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=pfs, offset=no)
    pk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pk, src=b.const('i32', 0))
    lp = _uid('bks')
    b.loop_head(lp)
    fb.op('JSGte', a=pk, b=b.field(pfs, 'length'), offset=no)
    pfx = b.cast(b.call('hl.types.ArrayObj.getDyn', pfs, pk), 'ent.Faction')
    fb.op('Incr', dst=pk)
    fb.op('JNull', reg=pfx, offset=lp)
    fb.op('JEq', a=pfx, b=fac, offset=lp)
    fb.op('JEq', a=pfx, b=owner, offset=lp)
    ptg = _bk_target(fb, b, cx, pfx, lp)  # in a plan (level >= 1) against the same leader as fac
    fb.op('JNotEq', a=ptg, b=bkt, offset=lp)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', pst, pfx, owner), offset=lp)
    fb.op('JAlways', offset=yes)


def _fc_sides(fb, b, cx, fac, ours, theirs, missing):
    """ours / theirs registers = the last forecast's sides for fac (maps `fco` / `fct`); jump to `missing` if unset."""
    vo = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'fco'), fb.dyn(fac))
    vt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'fct'), fb.dyn(fac))
    fb.op('JNull', reg=vo, offset=missing)
    fb.op('JNull', reg=vt, offset=missing)
    fb.op('SafeCast', dst=ours, src=vo)
    fb.op('SafeCast', dst=theirs, src=vt)


EMERG_UNTIL = 'emu'  # army -> game time its emergency owner holds it until (the one record; readers: _emerg_held)
EMERG_BY = 'emb'     # army -> who holds it (EMERG_ROT / EMERG_OPZ)
EMERG_ROT, EMERG_OPZ = 1, 2
EMERG_P = 1000  # the priority an emergency hold reads as in `_claimed` (above every ask, P_MAINBASE 100 included)  # rules/rotate.py base-kill rotation, rules/opzone.py operation-zone exit


def _emerg_set(fb, b, cx, army, owner, span):
    """An emergency owner takes `army` for `span` s (f64 register; `owner` an EMERG_* int): the army's other commanders
    (vanilla micro, _skip_striking rules, strike's march, every claim / pick) leave it alone until then or `_emerg_clear`.
    One record for every owner: a hold written again replaces the earlier one."""
    until = fb.reg(cx.t('f64'))
    fb.op('Add', dst=until, a=b.field(_state(fb, b, cx), 'time'), b=span)
    ov = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ov, src=b.const('f64', owner))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, EMERG_UNTIL), fb.dyn(army), fb.dyn(until))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, EMERG_BY), fb.dyn(army), fb.dyn(ov))


def _emerg_clear(fb, b, cx, army):
    """The emergency owner lets `army` go."""
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, EMERG_UNTIL), fb.dyn(army))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, EMERG_BY), fb.dyn(army))


def _emerg_held(fb, b, cx, army, ok, end, not_owner=None):
    """The one reader of the emergency record: set bool `ok` and fall through when `army` is held by an emergency owner
    (now before its hold's end); jump to `end` otherwise. not_owner (an EMERG_* int): a hold of that owner doesn't count
    (the owner asking about its own army)."""
    u = _uid('emh')
    uv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, EMERG_UNTIL), fb.dyn(army))
    fb.op('JNull', reg=uv, offset=end)
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=uv)
    fb.op('JSGte', a=b.field(_state(fb, b, cx), 'time'), b=q, offset=end)
    if not_owner is not None:
        bv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, EMERG_BY), fb.dyn(army))
        fb.op('JNull', reg=bv, offset=u)
        fb.op('SafeCast', dst=q, src=bv)
        fb.op('JEq', a=q, b=b.const('f64', not_owner), offset=end)
        fb.label(u)
    fb.op('Bool', dst=ok, value=True)


def _claimed(fb, b, cx, a, prio, t, held, free):
    """Jump to `held` if army a is held by an emergency owner (_emerg_held), holds a live claim above register prio at time t,
    or an equal one owned by a mission (map bkstate.CAPTURE_TARGET: a tie keeps the incumbent), else to `free`."""
    from rules import bkstate as bks  # bkstate imports this module
    u = _uid('cl')
    cp, ct = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cp, src=b.const('f64', EMERG_P))  # an emergency owner's hold outranks every claim and ask
    eh = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=eh, value=False)
    _emerg_held(fb, b, cx, a, eh, u + 'ne')
    fb.op('JAlways', offset=held)
    fb.label(u + 'ne')
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkp'), fb.dyn(a))
    fb.op('JNull', reg=pv, offset=free)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkt'), fb.dyn(a))
    fb.op('JNull', reg=tv, offset=free)
    fb.op('SafeCast', dst=cp, src=pv)
    fb.op('SafeCast', dst=ct, src=tv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSGt', a=ct, b=b.const('f64', CLAIM_TTL), offset=free)
    fb.op('JSGt', a=cp, b=prio, offset=held)
    fb.op('JNotEq', a=cp, b=prio, offset=free)
    owner = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAPTURE_TARGET), fb.dyn(a))
    fb.op('JNotNull', reg=owner, offset=held)
    fb.op('JAlways', offset=free)
    return cp


def _bk_target(fb, b, cx, fac, no):
    """The faction's own campaign target (docs/AI-POLICY.md "Campaign target"): the enemy faction register when fac's level is
    >= 1 (disrupt / intervene), else jump to `no`. The target is fac's victory decision (rules/victory.py: map `vtgt`
    faction -> the leader its response is about), never a State-wide reading, so another faction's decision cannot move
    it. A deny, accelerate or lead response is level 0, so a label alone never makes the leader a target. Map `bkv`
    faction -> level (the projection of the response). The exact base is bkstate.camp_base (map `bcb`)."""
    from rules import bkstate as bks  # bkstate imports this module
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkv'), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=no)
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JSLt', a=li, b=b.const('i32', 1), offset=no)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=tv, offset=no)
    ld = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=ld, src=b.cast(tv, 'ent.Faction'))
    fb.op('JNull', reg=ld, offset=no)
    fb.op('JEq', a=ld, b=fac, offset=no)
    return ld


def _rallying(fb, b, cx, a, t, yes, no):
    """Jump to `yes` if army a holds a live rally claim (P_RALLY: walking to a rally point) at time t, else to `no`."""
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkp'), fb.dyn(a))
    fb.op('JNull', reg=pv, offset=no)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkt'), fb.dyn(a))
    fb.op('JNull', reg=tv, offset=no)
    cp, ct = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cp, src=pv)
    fb.op('SafeCast', dst=ct, src=tv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSGt', a=ct, b=b.const('f64', CLAIM_TTL), offset=no)
    fb.op('JEq', a=cp, b=b.const('f64', P_RALLY), offset=yes)
    fb.op('JAlways', offset=no)


def _campaign_owned(fb, b, cx, a, t, yes, no):
    """Jump to `yes` if army a belongs to the base-kill campaign at time t, else to `no`: the campaign claimed it (map
    bkstate.CLAIMED: muster, ring march, strike, direct raze; each pass renews it every BC_T s) within CLAIM_TTL s. The one
    definition of "a ring / raze army is the campaign's until its go ends": a rule that moves armies on its own account
    (rally, vanilla micro's Reposition, the fight retreat's Resupply) reads this instead of adding its own exception."""
    from rules import bkstate as bks  # bkstate imports this module
    cv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CLAIMED), fb.dyn(a))
    fb.op('JNull', reg=cv, offset=no)
    ct = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ct, src=cv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSGt', a=ct, b=b.const('f64', CLAIM_TTL), offset=no)
    fb.op('JAlways', offset=yes)


def _pick_filter(fb, b, cx, helpers, res, ask, tag, keep_lbl):
    """In a pick wrapper: remove from array register `res` every army held above `ask` (an f64 register); log
    `claimx`. Jumps to keep_lbl when done."""
    u = _uid('pf')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.field(res, 'length'))
    b.loop_head(u)
    fb.op('JSLte', a=i, b=b.const('i32', 0), offset=keep_lbl)
    fb.op('Sub', dst=i, a=i, b=b.const('i32', 1))
    a = b.as_a(b.call('hl.types.ArrayObj.getDyn', res, i), 'ent.Army', u)
    cp = _claimed(fb, b, cx, a, ask, t, u + 'h', u)
    fb.label(u + 'h')
    b.call('hl.types.ArrayObj.remove', res, fb.dyn(a))
    _throttle(fb, b, cx, 'claimx', a, 30, u)
    _log_ev(fb, b, cx, helpers, 'claimx', [('f', fb.get(b.call('ent.Entity.get_owner', a), 'kind')), ('a', a),
                                           ('held', cp), ('ask', ask), ('src', tag)])
    fb.op('JAlways', offset=u)


def _cap_rem(fb, b, cx, v, t, stalled, unknown=None):
    """Remaining s of the occupation at village v (anyone's: contest hunt, release): (1 - progress) / the progress
    rate since v was first judged (maps `cpgt` / `cpgp`; restarted when progress drops or the record is older than
    CAP_STALE), (1 - progress) x CAP_EST before a rate is known (< 5 s). Jumps to `stalled` when v has no siege or
    its occupation makes no progress. Returns the (remaining, progress) registers (0 on the stalled path).
    unknown: jump there instead of using the CAP_EST guess while no rate is measured yet (the rally race conceded on
    the guess: 90 s for captures that took 100-370 s)."""
    u = _uid('cr')
    sg = b.field(v, 'siege')
    lp, lq, lrem, lp0 = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=lrem, src=b.const('f64', 0))
    fb.op('Mov', dst=lp, src=b.const('f64', 0))
    fb.op('JNull', reg=sg, offset=stalled)
    fb.op('Mov', dst=lp, src=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg))
    cpgt, cpgp = _global_map(fb, b, cx, 'cpgt'), _global_map(fb, b, cx, 'cpgp')
    vt = b.call('haxe.ds.ObjectMap.get', cpgt, fb.dyn(v))
    fb.op('JNull', reg=vt, offset=u + 'new')
    fb.op('SafeCast', dst=lp0, src=b.call('haxe.ds.ObjectMap.get', cpgp, fb.dyn(v)))
    fb.op('JSLt', a=lp, b=lp0, offset=u + 'new')  # a new capture there: restart
    fb.op('SafeCast', dst=lq, src=vt)
    fb.op('Sub', dst=lq, a=t, b=lq)
    fb.op('JSGt', a=lq, b=b.const('f64', CAP_STALE), offset=u + 'new')
    fb.op('JSLt', a=lq, b=b.const('f64', 5), offset=unknown or u + 'est')
    fb.op('Sub', dst=lp0, a=lp, b=lp0)
    fb.op('JSLte', a=lp0, b=b.const('f64', 0), offset=stalled)  # no progress: stalled
    fb.op('SDiv', dst=lp0, a=lp0, b=lq)  # rate per s
    fb.op('Sub', dst=lrem, a=b.const('f64', 1), b=lp)
    fb.op('SDiv', dst=lrem, a=lrem, b=lp0)
    fb.op('JAlways', offset=u + 'done')
    fb.label(u + 'new')
    b.call('haxe.ds.ObjectMap.set', cpgt, fb.dyn(v), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', cpgp, fb.dyn(v), fb.dyn(lp))
    if unknown:
        fb.op('JAlways', offset=unknown)
    fb.label(u + 'est')
    fb.op('Sub', dst=lrem, a=b.const('f64', 1), b=lp)
    fb.op('Mul', dst=lrem, a=lrem, b=b.const('f64', CAP_EST))
    fb.label(u + 'done')
    return lrem, lp


def _crosses(fb, b, cx, ax, ay, sx, sy, px, py, r, yes):
    """Jump to `yes` when the straight walk (ax, ay) -> (sx, sy) passes within r of (px, py) on the way: the point
    projects strictly inside the segment and lies within r of it (f64 registers; a point behind the start or past
    the end is not on the way)."""
    no = _uid('cr')
    vx, vy, wx, wy, dt, ll = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Sub', dst=vx, a=sx, b=ax)
    fb.op('Sub', dst=vy, a=sy, b=ay)
    fb.op('Sub', dst=wx, a=px, b=ax)
    fb.op('Sub', dst=wy, a=py, b=ay)
    fb.op('Mul', dst=dt, a=vx, b=wx)
    fb.op('Mul', dst=ll, a=vy, b=wy)
    fb.op('Add', dst=dt, a=dt, b=ll)
    fb.op('JSLte', a=dt, b=b.const('f64', 0), offset=no)
    fb.op('Mul', dst=ll, a=vx, b=vx)
    fb.op('Mul', dst=vy, a=vy, b=vy)
    fb.op('Add', dst=ll, a=ll, b=vy)
    fb.op('JSGte', a=dt, b=ll, offset=no)
    # squared distance to the line: |w|^2 - (v.w)^2 / |v|^2
    fb.op('Mul', dst=dt, a=dt, b=dt)
    fb.op('SDiv', dst=dt, a=dt, b=ll)
    fb.op('Mul', dst=wx, a=wx, b=wx)
    fb.op('Mul', dst=wy, a=wy, b=wy)
    fb.op('Add', dst=wx, a=wx, b=wy)
    fb.op('Sub', dst=wx, a=wx, b=dt)
    fb.op('JSLt', a=wx, b=b.const('f64', r * r), offset=yes)
    fb.label(no)


def build_chain(cx, fns):
    """One (AIMilitary, dt) -> void function calling each of fns in order (each has its own throttle and trap)."""
    from rules import cost  # lazy: rules.cost imports the log helpers of this module
    timed = cost.enabled()
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    t = cost.now(fb, cx) if timed else None
    for f in fns:
        fb.op('Call2', dst=void, fun=f, arg0=0, arg1=1)
        if timed:  # one clock read per rule: its slot is the time since the previous read (rules/cost.py)
            t = cost.lap(fb, b, cx, cost.unique(cx, FB.BUILT.get(f, ('fn%d' % f,))[0]), t)
    fb.op('Ret', ret=void)
    return fb.build()


def _skip_striking(fb, b, cx, helpers, army, skip):
    """Jump to `skip` while army is in an en-route strike (aimod_striking, rules/strike.py) or waits on rock after a
    worm flee (aimod_wormonly, rules/worm.py: a siege army keeps its order there): rules that move order armies
    (gather, stage, desert-step, spos) leave it alone (desert-step ran right after worm-flee in the same tick and
    walked it back across the sand to the village)."""
    e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=e, src=army)
    r = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=r, fun=helpers['striking'], arg0=e)
    fb.op('JTrue', cond=r, offset=skip)
    fb.op('Call1', dst=r, fun=helpers['wormonly'], arg0=e)
    fb.op('JTrue', cond=r, offset=skip)




CRUMBS = []        # step id -> 'module.py:line' (_crumb_begin), reset per build, written to work/crumbs.json
CRUMB_LOG_T = 30   # s: `rfail` at most this often per rule and faction


def _crumb_src():
    import sys
    from pathlib import Path
    f = sys._getframe(2)
    while f is not None:
        stem = Path(f.f_code.co_filename).stem
        if stem == '__init__':  # a package (rules/bkcamp/): its name
            stem = Path(f.f_code.co_filename).parent.name
        if stem not in ('inject', 'aware', 'common'):
            return f'{stem}.py:{f.f_lineno}'
        f = f.f_back
    return 'unknown'


def _crumb_begin(fb, b, cx, helpers, rule):
    """Step probe for a tick rule (reg 0 = AIMilitary), no exception handler involved (logging trap handlers
    crashed the game): map `crumb_<rule>` faction module -> step. A run sets 0, then before every Call op the step
    id of that call (CRUMBS: its source line), and _crumb_end sets -1. A run that finds a step >= 0 knows the last run
    died there (an exception its trap swallowed) and logs `rfail` {r, f, at = step id; mod log maps it to the line}."""
    name = 'crumb_' + rule
    m = _global_map(fb, b, cx, name)
    prev = b.call('haxe.ds.ObjectMap.get', m, fb.dyn(0))
    go = _uid('cbg')
    fb.op('JNull', reg=prev, offset=go)
    pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=pi, src=prev)
    fb.op('JSLt', a=pi, b=b.const('i32', 0), offset=go)
    _throttle(fb, b, cx, 'rfail_' + rule, 0, CRUMB_LOG_T, go)
    _log_ev(fb, b, cx, helpers, 'rfail', [('r', rule), ('f', fb.get(0, 'controller', 'owner', 'kind')),
                                          ('at', fb.dyn(pi))])
    fb.label(go)
    b.call('haxe.ds.ObjectMap.set', m, fb.dyn(0), fb.dyn(b.const('i32', 0)))
    gidx = GLOBALS[name][1]
    om_t = cx.t('haxe.ds.ObjectMap')

    def hook(fb_):
        cid = len(CRUMBS)
        CRUMBS.append(_crumb_src())
        bb = B(fb_)
        r = fb_.reg(om_t)
        fb_.op('GetGlobal', dst=r, **{'global': gidx})
        bb.call('haxe.ds.ObjectMap.set', r, fb_.dyn(0), fb_.dyn(bb.const('i32', cid)))
    fb.crumb = hook


def _crumb_end(fb, b, cx, rule):
    """Normal end of the probed run (after the rule's 'end' label, inside its trap): step -1."""
    fb.crumb = None
    r = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('GetGlobal', dst=r, **{'global': GLOBALS['crumb_' + rule][1]})
    b.call('haxe.ds.ObjectMap.set', r, fb.dyn(0), fb.dyn(b.const('i32', -1)))


TRAP_LOG = True   # rule trap handlers log `trap` (aimod_traplog; the first version crashed the game: see make_trap_hook)
TRAP_LOG_T = 30    # s: a rule's caught exception is logged (`trap` src, err) at most this often per rule


def build_traplog(cx, helpers):
    """aimod_traplog(src bytes, src length, exc): logs `trap` {src: the rule's building function, err: the exception}
    at most every TRAP_LOG_T game s per src and match (map `trapm`: the State -> StringMap src -> time), inside its own
    trap so the log can't throw into vanilla. Built before FB.trap_hook is set: its own trap has no logging handler."""
    fb = FB(cx, [cx.t('bytes'), cx.t('i32'), cx.t('dyn')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    st = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    per_match = _global_map(fb, b, cx, 'trapm')
    sm = fb.reg(cx.t('haxe.ds.StringMap'))
    fb.op('Mov', dst=sm, src=b.cast(b.call('haxe.ds.ObjectMap.get', per_match, fb.dyn(st)), 'haxe.ds.StringMap'))
    fb.op('JNotNull', reg=sm, offset='have')
    fb.op('New', dst=sm)
    fb.op('Call1', dst=void, fun=cx.fn('haxe.ds.$StringMap.__constructor__').findex.value, arg0=sm)
    b.call('haxe.ds.ObjectMap.set', per_match, fb.dyn(st), fb.dyn(sm))
    fb.label('have')
    src = fb.reg(cx.t('String'))
    fb.op('Call2', dst=src, fun=cx.fn('$String.__alloc__').findex.value, arg0=0, arg1=1)
    last = b.call('haxe.ds.StringMap.get', sm, src)
    fb.op('JNull', reg=last, offset='log')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=last)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', TRAP_LOG_T), offset='end')
    fb.label('log')
    b.call('haxe.ds.StringMap.set', sm, src, fb.dyn(t))
    err = fb.reg(cx.t('String'))
    fb.op('Call1', dst=err, fun=cx.fn('$Std.string').findex.value, arg0=2)
    _log_ev(fb, b, cx, helpers, 'trap', [('src', src), ('err', err)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def make_trap_hook(traplog):
    """FB.trap_hook for the rule builds (behave.install): a trap's handler calls aimod_traplog(src, exc). Rule traps
    were silent: Atreides' strat and every rally stopped logging mid-match with no trace. The handler adds no register
    (three per function, shared by its handlers): the first version inlined the throttle and the log, ~15 registers per
    handler, and grew the function with 1324 traps from an 82 KB to a 528 KB frame; the game quit at the first AI frame
    from 209 KB on (148 KB ran; bisect 2026-12-16, a stack overflow by all appearances)."""
    def hook(fb, exc, src):
        cx = fb.cx
        regs = fb.__dict__.get('_traplog_regs')
        if regs is None:
            regs = fb._traplog_regs = (fb.reg(cx.t('bytes')), fb.reg(cx.t('i32')), fb.reg(cx.t('void')))
        sb, sn, v = regs
        fb.op('String', dst=sb, ptr=cx.s(src))
        fb.op('Int', dst=sn, ptr=fb.code.add_i32(len(src.encode('utf-16-le')) // 2).value)
        fb.op('Call3', dst=v, fun=traplog, arg0=sb, arg1=sn, arg2=exc)
    return hook


def _pillaging(fb, b, cx, s, yes):
    """Jump to `yes` when structure s's running occupation is a Pillage (`SiegeComponent.getOccupationActionKind`):
    a 20-day loss of production, while an Annex / Liberate / Takeover loses the village. A siege still in its militia
    fight (no occupation yet) isn't known to be one and counts as a capture."""
    sg = b.field(s, 'siege')
    no = _uid('pln')
    fb.op('JNull', reg=sg, offset=no)
    k = b.call('ent.comp.SiegeComponent.getOccupationActionKind', sg)
    fb.op('JNull', reg=k, offset=no)
    fb.op('JEq', a=b.call('String.__compare', k, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset=yes)
    fb.label(no)


def _base_near(fb, b, cx, fac, e, r, yes):
    """Jump to `yes` when entity e is within r of one of fac's active main bases."""
    lo = _uid('bnr')
    k = fb.reg(cx.t('i32'))
    ee, me = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ee, src=e)
    mbs = b.field(fac, 'mainBases')
    fb.op('JNull', reg=mbs, offset=lo + 'd')
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(lo)
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=lo + 'd')
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=mb, offset=lo)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset=lo)
    fb.op('Mov', dst=me, src=mb)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ee, me), b=b.const('f64', r), offset=yes)
    fb.op('JAlways', offset=lo)
    fb.label(lo + 'd')


def _pannex_ok(fb, b, cx, fac, s, no):
    """Jump to `no` unless fac may spend PeacefullyAnnex on structure s (pannex fallback and vanilla's
    checkPeacefulAnnexation, rules/pannex.py): we own >= PANNEX_MIN_VILLAGES villages, hold >= PANNEX_INF Influence
    PLUS the council reserve (rules/council.py `inf_reserve`: the Annex spends Influence the council objective needs)
    and s's zone lies >= PANNEX_HOPS zones from our main base (no main base: any distance)."""
    from rules.council import inf_reserve  # lazy: council.py star-imports this module
    fb.op('JSLt', a=b.field(b.call('ent.Faction.getVillages', fac), 'length'), b=b.const('i32', PANNEX_MIN_VILLAGES),
          offset=no)
    inf = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=inf, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=fac,
          arg1=b.const('i32', RES_INFLUENCE))
    rsv = inf_reserve(fb, b, cx, fac, fb.reg(cx.t('f64')))
    fb.op('Add', dst=rsv, a=rsv, b=b.const('f64', PANNEX_INF))
    fb.op('JSLt', a=inf, b=rsv, offset=no)
    z = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=z, offset=no)
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    hops = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=hops, fun=gdb.findex.value, arg0=z, arg1=fac, arg2=gnull)
    fb.op('JSLt', a=hops, b=b.const('i32', PANNEX_HOPS), offset=no)


def _base_dist(fb, b, s, fac):
    """Distance from structure s to fac's nearest active main base (1 << 30: none)."""
    cx = fb.cx
    d, bd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    k = fb.reg(cx.t('i32'))
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=s)
    fb.op('Mov', dst=bd, src=b.const('f64', 1 << 30))
    lo = _uid('bdl')
    mbs = b.field(fac, 'mainBases')
    fb.op('JNull', reg=mbs, offset=lo + 'd')
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(lo)
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=lo + 'd')
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=mb, offset=lo)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset=lo)
    me = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=me, src=mb)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', se, me))
    fb.op('JSGte', a=d, b=bd, offset=lo)
    fb.op('Mov', dst=bd, src=d)
    fb.op('JAlways', offset=lo)
    fb.label(lo + 'd')
    return bd


def _af_remote(fb, b, cx, s, z, fac, yes, no, none):
    """Airfield-steer's remote test for village s (zone z) of fac: jump to `yes` when >= TURRET_REMOTE zones
    (Zone.getDistanceToPlayerBase) or >= REMOTE_D in a straight line from fac's nearest active main base, `none` when
    fac has no active main base (no measure), else `no`. Returns (db, hops) registers."""
    db = _base_dist(fb, b, s, fac)
    hops = fb.reg(cx.t('i32'))
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    fb.op('Call3', dst=hops, fun=gdb.findex.value, arg0=z, arg1=fac, arg2=gnull)
    fb.op('JSGte', a=db, b=b.const('f64', 1 << 29), offset=none)  # no main base of ours: no measure
    fb.op('JSGte', a=db, b=b.const('f64', REMOTE_D), offset=yes)
    fb.op('JSGte', a=hops, b=b.const('i32', 99), offset=no)
    fb.op('JSGte', a=hops, b=b.const('i32', TURRET_REMOTE), offset=yes)
    fb.op('JAlways', offset=no)
    return db, hops


def _af_behind(fb, b, cx, se, fac, fail):
    """Bool register: entity se lies behind fac's nearest active main base B (every other faction's active main base
    M has d(se, M) >= d(B, M): between us and the map border). `fail` when fac has no main base list / none active."""
    zi = b.const('i32', 0)
    L = {n: _uid('afb' + n) for n in ('mb', 'mbd', 'of', 'ofd', 'om', 'bhd')}
    bm = fb.reg(cx.t('ent.Entity'))  # our nearest active main base
    fb.op('Null', dst=bm)
    d, bd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bd, src=b.const('f64', 1 << 30))
    i, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    me = fb.reg(cx.t('ent.Entity'))
    mbs = b.field(fac, 'mainBases')
    fb.op('JNull', reg=mbs, offset=fail)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(L['mb'])
    fb.op('JSGte', a=i, b=b.field(mbs, 'length'), offset=L['mbd'])
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=mb, offset=L['mb'])
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset=L['mb'])
    fb.op('Mov', dst=me, src=mb)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', se, me))
    fb.op('JSGte', a=d, b=bd, offset=L['mb'])
    fb.op('Mov', dst=bd, src=d)
    fb.op('Mov', dst=bm, src=me)
    fb.op('JAlways', offset=L['mb'])
    fb.label(L['mbd'])
    fb.op('JNull', reg=bm, offset=fail)
    behind = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=behind, value=False)
    facs = b.cast(fb.get(_state(fb, b, cx), 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=L['bhd'])
    nb = fb.reg(cx.t('i32'))  # other active main bases seen
    fb.op('Mov', dst=nb, src=zi)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(L['of'])
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset=L['ofd'])
    of = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=of, offset=L['of'])
    fb.op('JEq', a=of, b=fac, offset=L['of'])
    ombs = b.field(of, 'mainBases')
    fb.op('JNull', reg=ombs, offset=L['of'])
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(L['om'])
    fb.op('JSGte', a=j, b=b.field(ombs, 'length'), offset=L['of'])
    om = b.cast(b.call('hl.types.ArrayObj.getDyn', ombs, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=om, offset=L['om'])
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', om), offset=L['om'])
    fb.op('Mov', dst=me, src=om)
    fb.op('Incr', dst=nb)
    # s nearer to this base than our base is: s is on the way somewhere, not behind us
    fb.op('JSLt', a=b.call('ent.Entity.getDistTo', se, me), b=b.call('ent.Entity.getDistTo', bm, me), offset=L['bhd'])
    fb.op('JAlways', offset=L['om'])
    fb.label(L['ofd'])
    fb.op('JSLte', a=nb, b=zi, offset=L['bhd'])  # nobody else: no "behind"
    fb.op('Bool', dst=behind, value=True)
    fb.label(L['bhd'])
    return behind


def _af_spaced(fb, b, cx, s, se, fac, airfield, gk, gkn, ku):
    """Bool register: another structure of fac (not s) within AF_SPACING of se holds an Airfield (built or going
    up: Upgrades.getKind)."""
    zi = b.const('i32', 0)
    lo = _uid('afs')
    i = fb.reg(cx.t('i32'))
    me = fb.reg(cx.t('ent.Entity'))
    spaced = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=spaced, value=False)
    mine = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=mine, offset=lo + 'd')
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(lo)
    fb.op('JSGte', a=i, b=b.field(mine, 'length'), offset=lo + 'd')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', mine, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=st, offset=lo)
    fb.op('JEq', a=st, b=s, offset=lo)
    fb.op('Mov', dst=me, src=st)
    fb.op('JSGte', a=b.call('ent.Entity.getDistTo', se, me), b=b.const('f64', AF_SPACING), offset=lo)
    sup = b.field(st, 'upgrades')
    fb.op('JNull', reg=sup, offset=lo)
    fb.op('CallN', dst=ku, fun=gk.findex.value, args=[sup, airfield] + gkn)
    fb.op('JNull', reg=ku, offset=lo)
    fb.op('Bool', dst=spaced, value=True)
    fb.label(lo + 'd')
    return spaced


def _neutral_village(fb, b, cx, s_e, no):
    """Jump to `no` unless s_e is a neutral village (no owner; not a sietch / renegade base, which keep the lost-siege
    memory and SITE_REQ: their garrison spawns harass units mid-strike)."""
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', s_e), offset=no)
    ss = b.as_a(s_e, 'ent.Structure', no)
    _strong_site(fb, b, ss, no)


def _nbump_mark(fb, b, cx, fac, s_e, t):
    """Our siege of neutral village s_e lost to its militia: map `nbump` (per faction) s_e -> t (read by _nbump)."""
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'nbump', fac), fb.dyn(s_e), fb.dyn(t))


def _nbump(fb, b, cx, fac, s_e, r):
    """r (f64 reg) x NBUMP_K in place while fac's siege of s_e lost to its militia within NBUMP_T (user: a neutral
    village that beat us gets a little more next time, no fear memory)."""
    u = _uid('nbp')
    fb.op('JNull', reg=fac, offset=u)
    v = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'nbump', fac), fb.dyn(s_e))
    fb.op('JNull', reg=v, offset=u)
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=v)
    fb.op('Sub', dst=q, a=b.field(_state(fb, b, cx), 'time'), b=q)
    fb.op('JSGt', a=q, b=b.const('f64', NBUMP_T), offset=u)
    fb.op('Mul', dst=r, a=r, b=_ratio(fb, b, NBUMP_K))
    fb.label(u)


def _slost_set(fb, b, cx, fac, tgt, t):
    """Lost-siege memory: fac lost its siege at tgt at time t, kept per faction (`_fac_map` `slostp`, read in
    _recent_launch: a second faction's loss at the same target must not overwrite the first one's)."""
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'slostp', fac), fb.dyn(tgt), fb.dyn(t))


def _recent_launch(fb, b, cx, s_e, t, recent, fac=None, helpers=None):
    """Jump to `recent` if vanilla launched a siege on s_e less than its block ago (map 'alaunch', set by the
    tryArmyAction wrapper; block = map 'ablk', RETRY doubling up to RETRY_MAX for a target relaunched right after
    its block ran out; at least UNREACH_T when its last order died in Waiting: out of supply reach).
    fac given: the records (keyed by target) count only when the last order on s_e (map `aord`) is fac's: another
    faction's failed launch on a village blocked ours too. Lost siege (fac given): that order reached Engage and
    ended with at least 1 / LOST_SHARE_DEN of the armies it launched with (map `aunits`, copied at launch) dead ->
    s_e is out for LOST_T s from when this is first seen within LOST_WIN of that launch, never on a village of
    ours (map `slostp` per faction; log `slost`): Harkonnen lost 10
    armies under Mar-iel / Qartnin's batteries at Atreides' Yawan (28:16) and sent 14 more the same way at 43:47."""
    old = _uid('old')
    if fac is not None:
        ao = b.as_a(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'aord'), fb.dyn(s_e)), 'logic.ai.AIOrder', old + 'own')
        aos = b.field(ao, 'orders')
        fb.op('JNull', reg=aos, offset=old + 'own')
        fb.op('JNotEq', a=b.field(b.field(aos, 'controller'), 'owner'), b=fac, offset=old)
        fb.label(old + 'own')
        # lost siege memory
        pfv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'slostp', fac), fb.dyn(s_e))
        fb.op('JNull', reg=pfv, offset=old + 'det')
        pfq = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=pfq, src=pfv)
        fb.op('Sub', dst=pfq, a=t, b=pfq)
        fb.op('JSLt', a=pfq, b=b.const('f64', LOST_T), offset=recent)
        fb.label(old + 'det')
        aum = _global_map(fb, b, cx, 'aunits')
        au = b.cast(b.call('haxe.ds.ObjectMap.get', aum, fb.dyn(s_e)), 'hl.types.ArrayObj')
        fb.op('JNull', reg=au, offset=old + 'n')
        fb.op('JNull', reg=ao, offset=old + 'n')
        aou = b.field(ao, 'units')
        fb.op('JNull', reg=aou, offset=old + 'nd')
        fb.op('JSGt', a=b.field(aou, 'length'), b=b.const('i32', 0), offset=old + 'n')  # still running
        fb.label(old + 'nd')
        fb.op('JSLte', a=b.field(ao, 'phase'), b=b.const('i32', REGROUP), offset=old + 'n')  # never fought there
        # judged only soon after it (LOST_WIN from its launch) and not on a village of ours: a costly capture that
        # succeeded and was lost much later must stay a target (the bunker retake)
        fb.op('JEq', a=b.call('ent.Entity.get_owner', s_e), b=fac, offset=old + 'n')
        alv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'alaunch'), fb.dyn(s_e))
        fb.op('JNull', reg=alv, offset=old + 'n')
        alq = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=alq, src=alv)
        fb.op('Sub', dst=alq, a=t, b=alq)
        fb.op('JSGt', a=alq, b=b.const('f64', LOST_WIN), offset=old + 'n')
        an, ad, ai = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
        fb.op('Mov', dst=an, src=b.field(au, 'length'))
        fb.op('Mov', dst=ad, src=b.const('i32', 0))
        fb.op('Mov', dst=ai, src=b.const('i32', 0))
        b.loop_head(old + 'l')
        fb.op('JSGte', a=ai, b=an, offset=old + 'ld')
        ae = b.cast(b.call('hl.types.ArrayObj.getDyn', au, ai), 'ent.Entity')
        fb.op('Incr', dst=ai)
        fb.op('JNull', reg=ae, offset=old + 'l')
        fb.op('JFalse', cond=b.call('ent.Entity.isDead', ae), offset=old + 'l')
        fb.op('Incr', dst=ad)
        fb.op('JAlways', offset=old + 'l')
        fb.label(old + 'ld')
        b.call('haxe.ds.ObjectMap.remove', aum, fb.dyn(s_e))  # judged once
        aq = fb.reg(cx.t('i32'))
        fb.op('Mul', dst=aq, a=ad, b=b.const('i32', LOST_SHARE_DEN))
        fb.op('JSLt', a=aq, b=an, offset=old + 'n')
        # a neutral village (militia only) is no fear memory (user: we always bring enough for a neutral village; if
        # we got it wrong, a little more next time): `nbump`, no block
        _neutral_village(fb, b, cx, s_e, old + 'nn')
        _nbump_mark(fb, b, cx, fac, s_e, t)
        if helpers is not None:
            _log_ev(fb, b, cx, helpers, 'slost', [('f', fb.get(fac, 'kind')), ('tgt', s_e), ('why', 'bump')])
        fb.op('JAlways', offset=old + 'n')
        fb.label(old + 'nn')
        _slost_set(fb, b, cx, fac, s_e, t)
        if helpers is not None:
            anf, adf = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
            fb.op('ToSFloat', dst=anf, src=an)
            fb.op('ToSFloat', dst=adf, src=ad)
            _log_ev(fb, b, cx, helpers, 'slost', [('f', fb.get(fac, 'kind')), ('tgt', s_e), ('n', anf), ('dead', adf),
                                                  ('ph', fb.dyn(b.field(ao, 'phase')))])
        fb.op('JAlways', offset=recent)
        fb.label(old + 'n')
    last = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'alaunch'), fb.dyn(s_e))
    fb.op('JNull', reg=last, offset=old)
    lf, bl = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=lf, src=last)
    fb.op('Sub', dst=lf, a=t, b=lf)
    fb.op('Mov', dst=bl, src=b.const('f64', RETRY))
    bv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'ablk'), fb.dyn(s_e))
    fb.op('JNull', reg=bv, offset=old + 'b')
    fb.op('SafeCast', dst=bl, src=bv)
    fb.label(old + 'b')
    # out of reach (common._unreach): at least UNREACH_T from that launch
    chk = old + 'c'
    _unreach(fb, b, cx, s_e, t, old + 'u', fac)
    fb.op('JAlways', offset=chk)
    fb.label(old + 'u')
    fb.op('JSGte', a=bl, b=b.const('f64', UNREACH_T), offset=chk)
    fb.op('Mov', dst=bl, src=b.const('f64', UNREACH_T))
    fb.label(chk)
    fb.op('JSLt', a=lf, b=bl, offset=recent)
    fb.label(old)


def _vfield(fb, b, obj, name):
    """Field of a virtual (anonymous struct) register by name -> (register of the field's type, field index)."""
    cx = fb.cx
    fields = cx.code.types[fb.regs[obj]].definition.fields
    idx = [i for i, f in enumerate(fields) if f.name.resolve(cx.code) == name]
    if len(idx) != 1:
        raise ValueError(f'siege-join: field {name} not found')
    dst = fb.reg(fields[idx[0]].type.value)
    fb.op('Field', dst=dst, obj=obj, field=idx[0])
    return dst, idx[0]



def _slot_test(fb, b, cx, ux, uy, tgt, noslot, orders, count=1):
    """Sets `noslot` when vanilla's own slot search for a trip of an army standing at (ux, uy) to `tgt` comes up empty: the point on the army's
    side of the event at radius + 5 (AIOrders.getPosNextToTarget), then AIOrders.findPositions(pos, null, n, 0, null)
    with n = `count` (an int or an i32 reg) = the order's armies (fillMoveSteps; an empty first slot ends the order at once with InvalidMoveSlots).
    Discovery and the rally's per-army Patrol: one army, n = 1. A null result is the no-slot case (PathGrid.findPositions
    f10011 returns null when it found fewer than `count` positions; fillMoveSteps tests exactly that null). Before this
    it read null as "fail open" and so never refused: Fremen's CrashedHarvester trip was cancelled in Waiting 24 times.
    `orders` (required, no default: reg 0 is whatever the emitting function takes) = the register of the AIOrders the
    search runs on: findPositions reads this.get_aiOwner().pathGrid, so pass the wrapper's own AIOrders `this` or the
    faction's `aiController.aiOrders` (trap rows `Null access .pathGrid` / `Access violation`, 2026-12-17). Callers
    outside an AIModule / AIOrders method: heal key (destinations.py), strand._nearest_home (rotate's Warzone reg 0)."""
    slk, sle = _uid('slk'), _uid('sle')
    fp = cx.fn('logic.ai.AIOrders.findPositions')
    fpa = [a.value for a in cx.code.types[fp.type.value].definition.args]  # this, around, radius, count, flags, margin
    f64 = cx.t('f64')
    zero = b.const('f64', 0)
    dx, dy, dd, k, rad, px, py = (fb.reg(f64) for _ in range(7))
    fb.op('Sub', dst=dx, a=b.field(tgt, 'posx'), b=ux)
    fb.op('Sub', dst=dy, a=b.field(tgt, 'posy'), b=uy)
    fb.op('Mul', dst=dd, a=dx, b=dx)
    fb.op('Mul', dst=k, a=dy, b=dy)
    fb.op('Add', dst=dd, a=dd, b=k)
    fb.op('Mov', dst=k, src=zero)
    fb.op('JSLte', a=dd, b=b.const('f64', 1), offset=slk)  # same spot: vanilla's dir is 0, the point is the event's
    fb.op('Mov', dst=dd, src=b.call('hxd.$Math.sqrt', dd))
    fb.op('Add', dst=rad, a=b.call('ent.Entity.get_radius', tgt), b=b.const('f64', 5))
    fb.op('SDiv', dst=k, a=rad, b=dd)
    fb.label(slk)
    fb.op('Mul', dst=px, a=dx, b=k)
    fb.op('Sub', dst=px, a=b.field(tgt, 'posx'), b=px)
    fb.op('Mul', dst=py, a=dy, b=k)
    fb.op('Sub', dst=py, a=b.field(tgt, 'posy'), b=py)
    pt = fb.reg(fpa[1])
    fb.op('New', dst=pt)
    names = [f.name.resolve(cx.code) for f in cx.code.types[fpa[1]].definition.fields]
    fb.op('SetField', obj=pt, field=names.index('x'), src=px)
    fb.op('SetField', obj=pt, field=names.index('y'), src=py)
    nref, nmargin = fb.reg(fpa[2]), fb.reg(fpa[5])
    fb.op('Null', dst=nref)
    fb.op('Null', dst=nmargin)
    slots = fb.reg(cx.code.types[fp.type.value].definition.ret.value)
    fb.op('CallN', dst=slots, fun=fp.findex.value, args=[orders, pt, nref, b.const('i32', count) if isinstance(count, int) else count, b.const('i32', 0), nmargin])
    fb.op('JNotNull', reg=slots, offset=sle)  # PathGrid.findPositions returns null unless it found all `count` positions
    fb.op('Bool', dst=noslot, value=True)
    fb.label(sle)


def _slot_test_units(fb, b, cx, units, tgt, noslot, orders):
    """Sets `noslot` (the caller starts it False) when `_slot_test` fails for any live army of the order's `units`
    (ArrayObj reg), each from its own position, with n = units.length: fillMoveSteps asks vanilla's slot search for
    all of them at once and cancels the order with InvalidMoveSlots (Waiting) when it finds fewer than n free cells
    beside `tgt` (ent.Entity reg). Resupply / heal / strand / muster destinations skip such a target before the order is sent."""
    u = _uid('slu')
    n, i = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.field(units, 'length'))
    a = _army_loop(fb, b, units, n, i, u + 'l', u + 'd')
    _slot_test(fb, b, cx, b.field(a, 'posx'), b.field(a, 'posy'), tgt, noslot, orders, n)
    fb.op('JTrue', cond=noslot, offset=u + 'd')
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')
