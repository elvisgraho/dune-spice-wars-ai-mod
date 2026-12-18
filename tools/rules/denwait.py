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
by the bottleneck's time. Logged on `bkden` as `eta`."""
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


def post_ready_set(fb, b, cx, fac, t, why, waiting, dng, zero):
    """Muster side, on the path that posts the denial reading (`footx` code `why` i32 reg, `waiting` f64 reg 1 = the pick waits for an
    untargetable candidate, `dng` f64 reg = the missing Authority (<= 0: affordable now) or, once positive, the days to save it): only a
    pick that ended on the cost alone (why 4, a priced candidate) has an estimate, now + the days to save at the net production (a day
    is DAY s). Anything else (armies / power, a running capture, a waited-for candidate) removes it. Falls through."""
    no, pos = _uid('drn'), _uid('drp')
    fb.op('JNotEq', a=why, b=b.const('i32', 4), offset=no)
    fb.op('JSGt', a=waiting, b=zero, offset=no)
    r = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=r, src=dng)
    fb.op('JSGte', a=r, b=zero, offset=pos)
    fb.op('Mov', dst=r, src=zero)
    fb.label(pos)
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
    now (DEN_READY = t); any other pick has no estimate (removed). Falls through."""
    rdy, done = _uid('drr'), _uid('drd')
    fb.op('JEq', a=why, b=b.const('i32', 1), offset=rdy)
    fb.op('JEq', a=why, b=b.const('i32', 3), offset=rdy)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.DEN_READY), fb.dyn(fac))
    fb.op('JAlways', offset=done)
    fb.label(rdy)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.DEN_READY), fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.DEN_READY_T), fb.dyn(fac), fb.dyn(t))
    fb.label(done)
