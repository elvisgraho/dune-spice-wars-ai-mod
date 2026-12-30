"""The coalition's real wait for a held member's Authority (AI-POLICY "Denial reading", Built (100); refines Built (85) / (95)).

Built (95) lets a held member spend the stock above the capture's need plus what its idle wait produced. The wait that matters is the
coalition's: the go cannot start before the LAST member's foothold is affordable, so a member whose own capture is ready earlier
regains what it spends before then. `aimod_denwait(fac, leader)` reads the readiness times the muster posts (`bks.DEN_READY`: now +
days to save the missing cost; now when the pick needs no foothold) of every other member (a fresh `bcpot` post, at war with the
leader) and returns, in s:
  > 0   the member's slack: the latest other member's time less now (own capture earlier than it); the caller adds production x slack
  0     the member has no fresh reading of its own (nothing was held for it)
  -1    some other member has no estimate (reach / power bound, running capture, no reading): an unknown wait spends nothing extra
  -2    the member is the latest (the bottleneck) or alone: today's hold
The latest member always holds, so all members can never release at once; a releasing member keeps exactly what its own capture needs
by the bottleneck's time. Logged on `bkden` as `eta`.

A member held by the reach (no candidate passed: `footx` why 4, nc 0) has no time: no row or engine reading says when a walk that is
out of its supply reach opens (water is not that lever: docs/strategy/GENERAL.md Supply). A member held by the power (`footx` why 5)
posts a time only when a real cause gives one, and the time is a LOWER bound of its real readiness (it never makes the others spend
more than the truth allows):
  power  the smallest single-village shortfall `pn - pb` (`footx`), bought with Manpower: the missing power at
         DEN_PW_MP power per Manpower less the stock, at the net Manpower production, while command points are free; the Authority
         saving still counts (the later of the two). No production, a full army or a bar below the free power read unknown.
Other causes (a stepping-stone capture, a Wind Trap build) give no time: no row or engine reading says when they land."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks

def build_denwait(cx):
    """aimod_denwait(fac, leader) -> f64 (see the module doc)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('f64'))
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=b.const('f64', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    st = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    ready, ready_t = _global_map(fb, b, cx, bks.DEN_READY), _global_map(fb, b, cx, bks.DEN_READY_T)
    q, own, mx = (fb.reg(cx.t('f64')) for _ in range(3))
    # the member's own reading: fresh, else nothing is held for it
    _age(fb, b, cx, ready_t, 0, t, 'end', dst=q)
    fb.op('JSGt', a=q, b=b.const('f64', DEN_FRESH), offset='end')
    _map_val(fb, b, cx, ready, 0, 'end', dst=own)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset='end')
    k, n = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    fb.op('Mov', dst=mx, src=b.const('f64', 0))
    b.loop_head('dwl')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset='dwd')
    x = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=x, offset='dwl')
    fb.op('JEq', a=x, b=0, offset='dwl')
    fb.op('JEq', a=x, b=1, offset='dwl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, x, 1), offset='dwl')  # not at war with the leader: no member
    _age(fb, b, cx, _global_map(fb, b, cx, bks.P_POST_T), x, t, 'dwl', dst=q)  # a member posts its power every pass
    fb.op('JSGt', a=q, b=b.const('f64', DEN_FRESH), offset='dwl')
    fb.op('Incr', dst=n)
    _age(fb, b, cx, ready_t, x, t, 'dw_u', dst=q)
    fb.op('JSGt', a=q, b=b.const('f64', DEN_FRESH), offset='dw_u')
    _map_val(fb, b, cx, ready, x, 'dw_u', dst=q)
    fb.op('JSLte', a=q, b=mx, offset='dwl')
    fb.op('Mov', dst=mx, src=q)
    fb.op('JAlways', offset='dwl')
    fb.label('dw_u')  # a member without an estimate: the wait is unknown
    fb.op('Mov', dst=res, src=b.const('f64', -1))
    fb.op('JAlways', offset='end')
    fb.label('dwd')
    fb.op('Mov', dst=res, src=b.const('f64', -2))
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='end')  # alone
    fb.op('JSGte', a=own, b=mx, offset='end')  # the latest member (ties hold too)
    fb.op('Sub', dst=res, a=mx, b=t)
    fb.op('JSGt', a=res, b=b.const('f64', 0), offset='end')
    fb.op('Mov', dst=res, src=b.const('f64', 0))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def record_power_gap(fb, b, cx, power, need, count, pb, pn):
    """Keep the closest affordable attack's power and bar together, including a rejected final pick."""
    u = _uid('dpg')
    gap, best = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Add', dst=count, a=count, b=b.const('f64', 1))
    fb.op('JEq', a=count, b=b.const('f64', 1), offset=u + 'take')
    fb.op('Sub', dst=gap, a=need, b=power)
    fb.op('Sub', dst=best, a=pn, b=pb)
    fb.op('JSGte', a=gap, b=best, offset=u + 'done')
    fb.label(u + 'take')
    fb.op('Mov', dst=pb, src=power)
    fb.op('Mov', dst=pn, src=need)
    fb.label(u + 'done')


def _power_days(fb, b, cx, fac, pb, pn, no, dst):
    """`dst` (f64 reg) = days to buy the power the refused candidates lack (`pn` bar - `pb` free power) with Manpower; jumps to `no` when no
    production closes it (the bar is not above the free power, command points are full, no net Manpower, or the stock already covers it)."""
    from rules.army import CP_RES, CP_SHORT   # local, as research.py: army's imports reach the muster
    f64 = cx.t('f64')
    gap, prod = fb.reg(f64), fb.reg(f64)
    fb.op('Sub', dst=gap, a=pn, b=pb)
    fb.op('JSLte', a=gap, b=b.const('f64', 0), offset=no)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CP_RES)), b=b.const('f64', CP_SHORT), offset=no)
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', DEN_RES_MP)))
    fb.op('JSLte', a=prod, b=b.const('f64', 0), offset=no)
    fb.op('SDiv', dst=dst, a=gap, b=b.const('f64', DEN_PW_MP))
    fb.op('Sub', dst=dst, a=dst, b=b.call('ent.Faction.getResource', fac, b.const('i32', DEN_RES_MP)))
    fb.op('JSLte', a=dst, b=b.const('f64', 0), offset=no)
    fb.op('SDiv', dst=dst, a=dst, b=prod)


def post_ready_set(fb, b, cx, fac, t, why, waiting, dng, zero, pb, pn):
    """Muster side, on the path that posts the denial reading (`footx` code `why` i32 reg, `waiting` f64 reg 1 = the pick waits for an
    untargetable candidate, `dng` f64 reg = the missing Authority (<= 0: affordable now) or, once positive, the days to save it, `pb` /
    `pn` f64 regs = free power and bar for the refused candidate with the smallest shortfall): a pick that ended on the cost
    alone (why 4, a priced candidate) is ready now + the days to save the missing cost at the net production (a day is DAY s); one that
    ended on the power (why 5) at the later of that and `_power_days`, none when no production closes the gap. Anything else (a running
    capture, a waited-for candidate) removes it. Falls through."""
    no, pos, fin = _uid('drn'), _uid('drp'), _uid('drf')
    fb.op('JSGt', a=waiting, b=zero, offset=no)
    r = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=r, src=dng)
    fb.op('JSGte', a=r, b=zero, offset=pos)
    fb.op('Mov', dst=r, src=zero)
    fb.label(pos)
    fb.op('JEq', a=why, b=b.const('i32', 4), offset=fin)
    fb.op('JNotEq', a=why, b=b.const('i32', 5), offset=no)
    pd = fb.reg(cx.t('f64'))
    _power_days(fb, b, cx, fac, pb, pn, no, pd)
    fb.op('JSGte', a=r, b=pd, offset=fin)
    fb.op('Mov', dst=r, src=pd)
    fb.label(fin)
    fb.op('Mul', dst=r, a=r, b=b.const('f64', bks.DAY))
    fb.op('Add', dst=r, a=r, b=t)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.DEN_READY), fb.dyn(fac), fb.dyn(r))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.DEN_READY_T), fb.dyn(fac), fb.dyn(t))
    done = _uid('drd')
    fb.op('JAlways', offset=done)
    fb.label(no)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.DEN_READY), fb.dyn(fac))
    fb.label(done)


def post_ready_no(fb, b, cx, fac, t, why):
    """Muster side, on the path with no denial reading: a pick that needs no foothold (`footx` why 1 / 3: the base is in reach) is ready
    now (DEN_READY = t); any other pick (a reach hold included) has no estimate (removed). Falls through."""
    rdy, done = _uid('drr'), _uid('drd')
    fb.op('JEq', a=why, b=b.const('i32', 1), offset=rdy)
    fb.op('JEq', a=why, b=b.const('i32', 3), offset=rdy)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.DEN_READY), fb.dyn(fac))
    fb.op('JAlways', offset=done)
    fb.label(rdy)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.DEN_READY), fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.DEN_READY_T), fb.dyn(fac), fb.dyn(t))
    fb.label(done)
