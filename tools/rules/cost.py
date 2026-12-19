"""Per-section real-time cost (row `cost`): where the real time of our injected code goes. No behavior change.

Each measured entry point reads the app clock (`$Const.get_appTime`: sys_time minus the start, the clock every log row's
`t` carries) before and after, and adds the difference to two f64 globals of its own, its total seconds and its call
count. No string, map or box per call: a lap is one clock read, a Sub, two Add and two SetGlobal. Every 60 game s one
call of the tick wrapper (`flush`) writes the totals of the slots called since the last row as one `cost` row and zeroes
them: `a` = [{s section, us total microseconds, n calls}] (a slot never called is left out), `k` = slots listed.
`mod log` sums the rows per section (logfeedback.cost_summary).

Measured sections (names in the row; a repeated name gets `#2`, ...):
- `vanilla.updateBlockers` / `aware.scan` / `tick`: the AIMilitary.regularUpdate wrapper (aware.install): the vanilla call it
  wraps, our `aw` scan, and our whole tick chain (one per faction per tick).
- one slot per chain element (`<module>.<builder>`, e.g. `hunt.build_hunt`): rules/common.build_chain, one clock read
  between two rules, so a rule's slot is its call (its own throttle returns at once on most ticks). The chain slots
  sum to `tick` less the gate.
- `obs.<event>`: an ai-log observer wrapper (inject.wrapper) or combat outcome observer wrapper (rules/combatobs.py:
  `obs.sown`, `obs.sdone`, `obs.edmg`, `obs.edead`, `obs.bdie`, `obs.bdead`, `obs.occ`) WITHOUT its vanilla call: the
  before / after work and log call only (`obs.occ` skips clock reads on its unoccupied fast path). `fpw` and `fightb`
  wrap vanilla's fight evaluation, so these see its call rate.
- counter-only combat observer slots (`cost.count`): `obs.edmg.zero` (zero life-delta hits filtered at source),
  `obs.edmg.drop` (records dropped at `DMG_MAX_SRC` / `DMG_MAX_VICTIMS`), `obs.edmg.cap` (flush deferred at
  `DMG_FLUSH_CAP`).
- pre-selector opening observer slots (rules/openobs.py, CF-4): `obs.open` (timed full target-enumeration scan) and
  counter-only `obs.open.skip` (fast-path skip when no free/idle/patrolling group, between `OPEN_T` ticks with no
  post-order-end wake, or unchanged snapshot suppressed by deduplication).
- `hook.<query>`: one of our query functions, called from vanilla's closures and from the chain (`hook.unsafe`: the heal
  sort key, `hook.threat*`, `hook.own`), inclusive of what it calls.
- `vanilla.<Class.fn>` (not `vanilla.updateBlockers`): the vanilla function a `redir.` wrapper calls; `redir.X` less
  `vanilla.X` is our own time in that wrapper (rules/common._redirect).
- `log`: aimod_log, the whole row (Std.string, the file write, the flush). Inclusive: every row's cost also sits in the
  section that wrote it.
- `redir.<vanilla function>`: a rule wrapper vanilla calls through `_redirect` (rules/common.py), inclusive of any rule it
  calls.
- counter-only slots (`cost.count`, no clock read so `us` stays 0): `pass.bkill` (actual observation passes after
  throttle), `heg.fac` (living factions evaluated), `heg.scan` / `heg.scan.own` / `heg.scan.pub` (actual capture scans
  after `VH_T` throttle), `heg.cand.own` / `heg.cand.pub` (eligible candidates ranked), `heg.pw` (candidates reaching
  the power/field/forecast test). Timed sub-sections: `heg.finish` (`_bisect` finish calculation), `hook.field`
  (`aimod_field`), `hook.forecast` / `hook.forecast_c` (`aimod_forecast`). No new shared global ObjectMaps are added:
  all slots are pairs of `f64` globals owned by `_slots(cx)`, flushed and zeroed every `COST_T` game s.
Sections nest (a rule's `log` time is inside its slot, a chain rule's redirected helper inside the chain), so slots do not
add up; `tick`, `vanilla.updateBlockers`, `aware.scan` and the `obs.*` slots are disjoint from each other.

COST_LOG (rules/thresholds.py; scenario switch) False emits none of it: the build is unchanged."""
from inject import FB
from aware import B


def enabled():
    from rules import thresholds
    return bool(thresholds.COST_LOG)


def _slots(cx):
    """name -> (total seconds global, calls global), in creation order (the row's order), one table per parsed image."""
    return cx.__dict__.setdefault('_cost_slots', {})


def unique(cx, name):
    """`name`, or `name#k` when a slot of that name exists (two chain rules built by one builder)."""
    s = _slots(cx)
    k, n = 1, name
    while n in s:
        k += 1
        n = f'{name}#{k}'
    return n


def _f64_global(cx):
    from crashlink.core import tIndex
    ti = tIndex()
    ti.value = cx.t('f64')
    cx.code.global_types.append(ti)
    return len(cx.code.global_types) - 1


def slot(cx, name):
    s = _slots(cx)
    if name not in s:
        s[name] = (_f64_global(cx), _f64_global(cx))
    return s[name]


def build_clock(cx):
    """aimod_clock() -> f64: the app clock, read inside its own try_() (0 when it throws). Every measured function (a
    vanilla-reached wrapper has no trap of its own around its laps) calls this appended function instead of
    `$Const.get_appTime`, so no clock read sits outside a trap (bcheck untrapped)."""
    k = cx.__dict__.get('_cost_clock')
    if k is None:
        fb = FB(cx, [], cx.t('f64'))
        t = B(fb).const('f64', 0)
        guard = fb.try_()
        fb.op('Call0', dst=t, fun=cx.fn('$Const.get_appTime').findex.value)
        fb.end_try(guard)
        fb.op('Ret', ret=t)
        k = cx.__dict__['_cost_clock'] = fb.build()
    return k


def now(fb, cx):
    """f64 register: the app clock."""
    t = fb.reg(cx.t('f64'))
    fb.op('Call0', dst=t, fun=build_clock(cx))
    return t


def count(fb, b, cx, name):
    """Counter-only slot `name`: calls += 1 (no clock read; `us` stays 0). No-op when COST_LOG is off."""
    if not enabled():
        return
    _gs, gn = slot(cx, name)
    n = fb.reg(cx.t('f64'))
    fb.op('GetGlobal', dst=n, **{'global': gn})
    fb.op('Add', dst=n, a=n, b=b.const('f64', 1))
    fb.op('SetGlobal', src=n, **{'global': gn})


def acc(fb, b, cx, name, d):
    """Slot `name`: total += d (an f64 register, seconds), calls += 1."""
    gs, gn = slot(cx, name)
    s = fb.reg(cx.t('f64'))
    fb.op('GetGlobal', dst=s, **{'global': gs})
    fb.op('Add', dst=s, a=s, b=d)
    fb.op('SetGlobal', src=s, **{'global': gs})
    n = fb.reg(cx.t('f64'))
    fb.op('GetGlobal', dst=n, **{'global': gn})
    fb.op('Add', dst=n, a=n, b=b.const('f64', 1))
    fb.op('SetGlobal', src=n, **{'global': gn})


def lap(fb, b, cx, name, t0):
    """Slot `name` += the time since t0 (a clock register); returns the new clock register, the next lap's start."""
    t1 = now(fb, cx)
    d = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=d, a=t1, b=t0)
    acc(fb, b, cx, name, d)
    return t1


def proxy(cx, w, name, new_ids=None):
    """A function with w's signature that calls w and adds its time to slot `name`: for a wrapper vanilla calls
    (`_redirect`). Returns w itself when the measurement is off."""
    if not enabled():
        return w
    from rules.vgate import _call
    wf = cx.code.fn(w)
    ft = cx.code.types[wf.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=wf.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    t0 = now(fb, cx)
    _call(fb, res, w, len(args))
    lap(fb, b, cx, unique(cx, name), t0)
    fb.op('Ret', ret=res)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def start(fb, cx):
    """The clock register at the top of one of our query functions (hook laps below), None when the measurement is off."""
    return now(fb, cx) if enabled() else None


def stop(fb, b, cx, name, t0):
    """Slot `name` (unique) += the time since `start`, at the function's one exit."""
    if t0 is not None:
        lap(fb, b, cx, unique(cx, name), t0)


def split(cx, w, tid, name, new_ids=None):
    """Our wrapper `w` calls vanilla `tid` itself: point those calls at a proxy that times them as slot `name`, so
    `redir.X` less `vanilla.X` is the time of our own code inside the wrapper (a vanilla function's own time otherwise
    sits inside `redir.X`). One proxy per target. Returns the calls pointed."""
    if not enabled():
        return 0
    ops = [op for op in cx.code.fn(w).ops if op.op.startswith('Call') and op.df.get('fun') is not None
           and op.df['fun'].value == tid]
    if not ops:
        return 0
    cache = cx.__dict__.setdefault('_cost_split', {})
    if tid not in cache:
        cache[tid] = proxy(cx, tid, name, new_ids)
    for op in ops:
        op.df['fun'].value = cache[tid]
    return len(ops)


def build_flush(cx, helpers):
    """aimod_cost(mil, dt): once per COST_T game s (one throttle for every faction), log the slots called since the last
    row as `cost` and zero them. Built last (inject.apply -> finish): every slot exists by then."""
    from rules.common import _state, _throttle, _log_ev
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    st = _state(fb, b, cx)
    _throttle(fb, b, cx, 'costlog', st, COST_T, 'end')
    zero, zi = b.const('f64', 0), b.const('i32', 0)
    us_scale = b.const('f64', 1000000)
    text, comma = fb.string(''), fb.string(',')
    cnt = b.const('i32', 0)
    add = '$String.__add__'
    for k, (name, (gs, gn)) in enumerate(_slots(cx).items()):
        skip, first = f'cs{k}', f'cf{k}'
        n = fb.reg(cx.t('f64'))
        fb.op('GetGlobal', dst=n, **{'global': gn})
        fb.op('JSLte', a=n, b=zero, offset=skip)
        s = fb.reg(cx.t('f64'))
        fb.op('GetGlobal', dst=s, **{'global': gs})
        fb.op('Mul', dst=s, a=s, b=us_scale)
        e = fb.reg(cx.t('dynobj'))
        fb.op('New', dst=e)
        b.put(e, 's', fb.string(name))
        b.put(e, 'us', b.to_int(s))
        b.put(e, 'n', b.to_int(n))
        fb.op('SetGlobal', src=zero, **{'global': gs})
        fb.op('SetGlobal', src=zero, **{'global': gn})
        fb.op('JEq', a=cnt, b=zi, offset=first)
        fb.op('Mov', dst=text, src=b.call(add, text, comma))
        fb.label(first)
        fb.op('Mov', dst=text, src=b.call(add, text, b.call('$Std.string', fb.dyn(e))))
        fb.op('Incr', dst=cnt)
        fb.label(skip)
    lst = b.call(add, b.call(add, fb.string('['), text), fb.string(']'))
    _log_ev(fb, b, cx, helpers, 'cost', [('k', cnt), ('a', lst, 'list')])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


COST_T = 60  # game s between `cost` rows


def site(cx, fb):
    """The tick wrapper (aware.install) calls the flush through the last op of fb: remembered, pointed at the real flush
    by `finish` once every slot exists."""
    cx.__dict__['_cost_site'] = fb.ops[-1]


def finish(cx, helpers, new_ids):
    """Build the flush and point the tick wrapper's call at it (inject.apply, after every measured function)."""
    op = cx.__dict__.get('_cost_site')
    if not enabled() or op is None:
        return {}
    f = build_flush(cx, helpers)
    op.df['fun'].value = f
    new_ids.update({f, build_clock(cx)})
    return {'cost': len(_slots(cx))}
