"""Travel time with airfields (user: the AI walked to defenses it could have flown to from its main base).

Vanilla plans Shuttle steps itself (AIOrders.findPathSteps: Walk to the nearest airfield in range, Shuttle, Walk; only
for hops >= AI_Army_Shuttle_MinDist 250 and airfields within AI_Army_MaxWalkDist 2000; main bases have airfieldRange
80 and count). Our arrival tests judged every army as walking the straight line, so an army at the main base that
vanilla would fly in counted as unable to arrive (rally race, contest `late`).

aimod_eta(fac, from, to) -> s: min(walk, shuttle). walk = d / CONTEST_SPD; shuttle (d >= SHUTTLE_MIN only) =
(gap(from) + gap(to)) / CONTEST_SPD + SHUTTLE_T, gap(x) = distance from x into the range of fac's nearest airfield
(Faction.getAirfields: structures and buildings with an airfield range, main bases included; max(0, d - range)), none
within SHUTTLE_MAXD: no shuttle. Fails safe: the walking time on error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.thresholds import _attr_index

SHUTTLE_MIN = 250   # AI_Army_Shuttle_MinDist: vanilla shuttles only hops at least this long
SHUTTLE_MAXD = 2000  # AI_Army_MaxWalkDist: an airfield farther than this from either end isn't used
SHUTTLE_T = 20      # s: take-off, flight and landing (*unverified*: flight speed unmeasured)


def build_eta(cx):
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Entity')], cx.t('f64'))
    b = B(fb)
    d, walk, ga, gt, q, rng = (fb.reg(cx.t('f64')) for _ in range(6))
    spd = b.const('f64', CONTEST_SPD)
    fb.op('Mov', dst=walk, src=b.const('f64', 1 << 30))
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', 1, 2))
    fb.op('SDiv', dst=walk, a=d, b=spd)
    fb.op('JSLt', a=d, b=b.const('f64', SHUTTLE_MIN), offset='end')
    fb.op('JNull', reg=0, offset='end')
    ga_ = cx.fn('ent.Faction.getAirfields')
    gat = [a.value for a in cx.code.types[ga_.type.value].definition.args]
    nul = fb.reg(gat[1])
    fb.op('Null', dst=nul)
    afs0 = fb.reg(cx.code.types[ga_.type.value].definition.ret.value)
    fb.op('Call2', dst=afs0, fun=ga_.findex.value, arg0=0, arg1=nul)
    fb.op('JNull', reg=afs0, offset='end')
    afs = b.call('hl.types.ArrayObj.copy', b.cast(fb.dyn(afs0), 'hl.types.ArrayObj'))  # a shared temp array
    big = b.const('f64', SHUTTLE_MAXD)
    i = fb.reg(cx.t('i32'))
    for gap, end in ((ga, 1), (gt, 2)):
        u = _uid('af')
        fb.op('Mov', dst=gap, src=big)
        fb.op('Mov', dst=i, src=b.const('i32', 0))
        b.loop_head(u)
        fb.op('JSGte', a=i, b=b.field(afs, 'length'), offset=u + 'd')
        e = b.cast(b.call('hl.types.ArrayObj.getDyn', afs, i), 'ent.Entity')
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=e, offset=u)
        fb.op('Mov', dst=q, src=b.call('ent.Entity.getDistTo', end, e))
        fb.op('Mov', dst=rng, src=b.call('ent.Entity.getAirfieldRange', e))
        fb.op('Sub', dst=q, a=q, b=rng)
        fb.op('JSGte', a=q, b=b.const('f64', 0), offset=u + 'p')
        fb.op('Mov', dst=q, src=b.const('f64', 0))
        fb.label(u + 'p')
        fb.op('JSGte', a=q, b=gap, offset=u)
        fb.op('Mov', dst=gap, src=q)
        fb.op('JAlways', offset=u)
        fb.label(u + 'd')
        fb.op('JSGte', a=gap, b=big, offset='end')  # no airfield of ours near this end
    fb.op('Add', dst=q, a=ga, b=gt)
    fb.op('SDiv', dst=q, a=q, b=spd)
    fb.op('Add', dst=q, a=q, b=b.const('f64', SHUTTLE_T))
    fb.op('JSGte', a=q, b=walk, offset='end')
    fb.op('Mov', dst=walk, src=q)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=walk)
    return fb.build()


TRIP_SEG = 40     # trip sampling step along the straight path
TRIP_MAX = 40     # at most this many samples (a longer path: coarser steps)
DD_DRAIN_ATB = _attr_index('Army_DeepDesertDailySupplyDrain_MRatio')  # attribute Army_DeepDesertDailySupplyDrain_MRatio: Army.getSupplyChanges x this in a DeepDesert zone


def build_trip(cx):
    """aimod_trip(a, to) -> effective walk distance for supply: the straight path from army a to `to` sampled every
    TRIP_SEG (at most TRIP_MAX samples), a stretch in a deep desert zone counted x a's own drain factor there
    (getAtbVal(Army_DeepDesertDailySupplyDrain_MRatio): faction-specific, as Army.getSupplyChanges reads it; >= 1).
    Supply budgets multiply it by SUP_U as they did the plain distance (Smugglers' raid of O-Al'wahad crossed 374 of
    sand budgeted as normal ground: 3 of 6 armies starved to 0 health before the capture, match 2026-10-23 21:5x).
    Fails safe: the straight distance on error."""
    fb = FB(cx, [cx.t('ent.Army'), cx.t('ent.Entity')], cx.t('f64'))
    b = B(fb)
    d, eff, m, seg, x, y, dx, dy, q = (fb.reg(cx.t('f64')) for _ in range(9))
    fb.op('Mov', dst=eff, src=b.const('f64', 0))
    fb.op('JNull', reg=0, offset='out')
    fb.op('JNull', reg=1, offset='out')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=0)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', ae, 1))
    fb.op('Mov', dst=eff, src=d)
    guard = fb.try_()
    gav = cx.fn('ent.Object.getAtbVal')
    gat = [a_.value for a_ in cx.code.types[gav.type.value].definition.args]
    gref, gfac = fb.reg(gat[2]), fb.reg(gat[3])
    fb.op('Null', dst=gref)
    fb.op('Null', dst=gfac)
    gobj = fb.reg(gat[0])
    fb.op('Mov', dst=gobj, src=0)
    fb.op('Call4', dst=m, fun=gav.findex.value, arg0=gobj, arg1=b.const('i32', DD_DRAIN_ATB), arg2=gref, arg3=gfac)
    one = b.const('f64', 1)
    fb.op('JSLte', a=m, b=one, offset='end')  # no extra drain in the desert: the plain distance
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    wd = b.field(b.field(gm, 'inst'), 'world')
    fb.op('JNull', reg=wd, offset='end')
    n = fb.reg(cx.t('i32'))
    nf = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=nf, a=d, b=b.const('f64', TRIP_SEG))
    fb.op('ToInt', dst=n, src=nf)
    fb.op('Incr', dst=n)
    fb.op('JSLte', a=n, b=b.const('i32', TRIP_MAX), offset='nok')
    fb.op('Mov', dst=n, src=b.const('i32', TRIP_MAX))
    fb.label('nok')
    fb.op('ToSFloat', dst=nf, src=n)
    fb.op('SDiv', dst=seg, a=d, b=nf)
    fb.op('Sub', dst=dx, a=b.field(1, 'posx'), b=b.field(ae, 'posx'))
    fb.op('Sub', dst=dy, a=b.field(1, 'posy'), b=b.field(ae, 'posy'))
    fb.op('SDiv', dst=dx, a=dx, b=nf)
    fb.op('SDiv', dst=dy, a=dy, b=nf)
    fb.op('Mov', dst=x, src=b.field(ae, 'posx'))
    fb.op('Mov', dst=y, src=b.field(ae, 'posy'))
    half = _ratio(fb, b, 0.5)
    fb.op('Mul', dst=q, a=dx, b=half)
    fb.op('Add', dst=x, a=x, b=q)
    fb.op('Mul', dst=q, a=dy, b=half)
    fb.op('Add', dst=y, a=y, b=q)
    extra = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=extra, a=m, b=one)
    fb.op('Mul', dst=extra, a=extra, b=seg)  # extra distance per desert sample
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('s')
    fb.op('JSGte', a=i, b=n, offset='end')
    fb.op('Incr', dst=i)
    z = b.call('world.World.getZoneAt', wd, x, y)
    fb.op('Add', dst=x, a=x, b=dx)
    fb.op('Add', dst=y, a=y, b=dy)
    fb.op('JNull', reg=z, offset='s')
    fb.op('JFalse', cond=b.call('ent.Zone.isDeepDesert', z), offset='s')
    fb.op('Add', dst=eff, a=eff, b=extra)
    fb.op('JAlways', offset='s')
    fb.label('end')
    fb.end_try(guard)
    fb.label('out')
    fb.op('Ret', ret=eff)
    return fb.build()


DDL_SEG = 50   # aimod_ddline: the line is sampled this often
DDL_END = 30   # ... skipping this much at both ends (the endpoints' own zones)
DDL_MAX = 60   # ... at most this many samples


def build_ddline(cx):
    """aimod_ddline(a, b) -> bool: the straight line from entity a to entity b crosses a deep desert zone (sampled
    every DDL_SEG, DDL_END kept off both ends, at most DDL_MAX samples). Fails safe: false on error. (User
    2026-10-24: coalition armies walked over the deep desert straight to the leader's base and died there.)"""
    fb = FB(cx, [cx.t('ent.Entity'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    r = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=r, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    d, s, f, x, y = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', 0, 1))
    fb.op('JSLte', a=d, b=b.const('f64', 2 * DDL_END), offset='end')
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    wd = b.field(b.field(gm, 'inst'), 'world')
    fb.op('JNull', reg=wd, offset='end')
    n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    fb.op('Mov', dst=s, src=b.const('f64', DDL_END))
    b.loop_head('s')
    fb.op('Mov', dst=f, src=d)
    fb.op('Sub', dst=f, a=f, b=b.const('f64', DDL_END))
    fb.op('JSGt', a=s, b=f, offset='end')
    fb.op('JSGte', a=n, b=b.const('i32', DDL_MAX), offset='end')
    fb.op('Incr', dst=n)
    fb.op('SDiv', dst=f, a=s, b=d)
    fb.op('Sub', dst=x, a=b.field(1, 'posx'), b=b.field(0, 'posx'))
    fb.op('Mul', dst=x, a=x, b=f)
    fb.op('Add', dst=x, a=x, b=b.field(0, 'posx'))
    fb.op('Sub', dst=y, a=b.field(1, 'posy'), b=b.field(0, 'posy'))
    fb.op('Mul', dst=y, a=y, b=f)
    fb.op('Add', dst=y, a=y, b=b.field(0, 'posy'))
    fb.op('Add', dst=s, a=s, b=b.const('f64', DDL_SEG))
    z = b.call('world.World.getZoneAt', wd, x, y)
    fb.op('JNull', reg=z, offset='s')
    fb.op('JFalse', cond=b.call('ent.Zone.isDeepDesert', z), offset='s')
    fb.op('Bool', dst=r, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    return fb.build()


ROUTE_SCR_EXTRA = 0  # screened route (below): it may take this many more zone hops than the plain worm pass (a guess: Built 62 measured a 76 s detour costing 59 supply, 100 -> 41, and the supply projection of the movers reads this same route; one more hop is ~40 s)


def build_route(cx, worm=True):
    """aimod_route(from, to) -> ent.Zone: the next zone on a shortest zone path (Zone.neighbors, breadth first) from
    zone `from` to zone `to` that never enters a deep desert zone other than `to` itself (`from` may be one: the
    way out); `to` when they are neighbours or equal; null when no such path exists or on error. (User 2026-10-24:
    armies walked straight over the deep desert to the leader's base and died instead of going around it.)
    Two passes: first a path that also avoids zones with current worm activity (Zone.getCurrentWormActivity > 0, `to`
    excepted), else the deep-desert-only one (match 53: Harkonnen's 12 campaign armies crossed worm sand, fled to
    rock again and again (`wflee` 46, `whold` 310 in 5 min) and never reached Arrakeen). worm=False: the
    deep-desert pass only (aimod_route_nw: callers fall back to it when the worm pass leads backwards).
    Screened pass (worm=True only, first): when map `bcsrz` has an entry for `to` (go.py / screen.py: the base-kill column's own power on its way
    to the ring zone), the worm pass is first run again skipping every zone whose standing defender power (map `bcsrb` zone -> power x the
    strike start ratio) is above it; its path is the answer when it has at most ROUTE_SCR_EXTRA more hops than the plain worm / desert pass
    (never a longer walk than the supply gate counted), else the plain path: a screened route is a choice, never a refusal."""
    fb = FB(cx, [cx.t('ent.Zone'), cx.t('ent.Zone')], cx.t('ent.Zone'))
    b = B(fb)
    res = fb.reg(cx.t('ent.Zone'))
    fb.op('Null', dst=res)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('Mov', dst=res, src=1)
    fb.op('JEq', a=0, b=1, offset='end')
    fb.op('Null', dst=res)
    i, k = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    z, nb = fb.reg(cx.t('ent.Zone')), fb.reg(cx.t('ent.Zone'))
    c, p = fb.reg(cx.t('ent.Zone')), fb.reg(cx.t('ent.Zone'))
    v = fb.reg(cx.t('void'))
    scr = worm  # the screened pass belongs to the worm-pass builder (`route`), not to `route_nw`
    sres = fb.reg(cx.t('ent.Zone'))  # the screened pass's first hop (null: none) and its path's hop count
    fb.op('Null', dst=sres)
    sdep, steps, own, tmp = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=sdep, src=b.const('f64', 0))
    fb.op('Mov', dst=steps, src=b.const('f64', 0))
    fb.op('Mov', dst=own, src=b.const('f64', 0))
    fb.op('Mov', dst=tmp, src=b.const('f64', 0))
    if scr:
        blk = _global_map(fb, b, cx, 'bcsrb')
        ovv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsrz'), fb.dyn(1))
        fb.op('JNull', reg=ovv, offset='pass_a')
        fb.op('SafeCast', dst=own, src=ovv)
        fb.op('JSLte', a=own, b=b.const('f64', 0), offset='pass_a')
    passes = ((('s', True), ('a', True), ('b', False)) if scr else (('b', False),)) if worm else (('b', False),)
    for ps, worm in passes:
        nxt = {'s': 'pass_a', 'a': 'pass_b', 'b': 'end'}[ps]
        prev = fb.reg(cx.t('haxe.ds.ObjectMap'))
        fb.op('New', dst=prev)
        fb.op('Call1', dst=v, fun=cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value, arg0=prev)
        q = _new_array(fb, b, cx)
        b.call('hl.types.ArrayObj.push', q, fb.dyn(0))
        b.call('haxe.ds.ObjectMap.set', prev, fb.dyn(0), fb.dyn(0))
        fb.op('Mov', dst=i, src=b.const('i32', 0))
        b.loop_head(ps + 'q')
        fb.op('JSGte', a=i, b=b.field(q, 'length'), offset=nxt)  # no path
        fb.op('Mov', dst=z, src=b.cast(b.call('hl.types.ArrayObj.getDyn', q, i), 'ent.Zone'))
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=z, offset=ps + 'q')
        nbs = b.field(z, 'neighbors')
        fb.op('JNull', reg=nbs, offset=ps + 'q')
        fb.op('Mov', dst=k, src=b.const('i32', 0))
        b.loop_head(ps + 'n')
        fb.op('JSGte', a=k, b=b.field(nbs, 'length'), offset=ps + 'q')
        fb.op('Mov', dst=nb, src=b.cast(b.call('hl.types.ArrayObj.getDyn', nbs, k), 'ent.Zone'))
        fb.op('Incr', dst=k)
        fb.op('JNull', reg=nb, offset=ps + 'n')
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', prev, fb.dyn(nb)), offset=ps + 'n')
        fb.op('JEq', a=nb, b=1, offset=ps + 'n_ok')
        fb.op('JTrue', cond=b.call('ent.Zone.isDeepDesert', nb), offset=ps + 'n')
        if worm:
            fb.op('JSGt', a=b.call('ent.Zone.getCurrentWormActivity', nb), b=b.const('f64', 0), offset=ps + 'n')
        if ps == 's':
            bqv = b.call('haxe.ds.ObjectMap.get', blk, fb.dyn(nb))
            fb.op('JNull', reg=bqv, offset=ps + 'n_ok')
            bqq = fb.reg(cx.t('f64'))
            fb.op('SafeCast', dst=bqq, src=bqv)
            fb.op('JSLte', a=bqq, b=own, offset=ps + 'n_ok')  # standing power under the column's own: clear
            fb.op('JAlways', offset=ps + 'n')  # a standing defender group above it: the zone is skipped
        fb.label(ps + 'n_ok')
        b.call('haxe.ds.ObjectMap.set', prev, fb.dyn(nb), fb.dyn(z))
        b.call('hl.types.ArrayObj.push', q, fb.dyn(nb))
        fb.op('JNotEq', a=nb, b=1, offset=ps + 'n')
        # found: walk back from `to` to the zone right after `from`
        fb.op('Mov', dst=c, src=1)
        fb.op('Mov', dst=steps, src=b.const('f64', 0))
        b.loop_head(ps + 'w')
        fb.op('Mov', dst=p, src=b.cast(b.call('haxe.ds.ObjectMap.get', prev, fb.dyn(c)), 'ent.Zone'))
        fb.op('JNull', reg=p, offset=nxt)
        fb.op('JEq', a=p, b=0, offset=ps + 'w_d')
        fb.op('Mov', dst=c, src=p)
        fb.op('Add', dst=steps, a=steps, b=b.const('f64', 1))
        fb.op('JAlways', offset=ps + 'w')
        fb.label(ps + 'w_d')
        if ps == 's':
            fb.op('Mov', dst=sres, src=c)  # kept: taken by the plain pass below when it is no longer than that + ROUTE_SCR_EXTRA hops
            fb.op('Mov', dst=sdep, src=steps)
            fb.op('JAlways', offset='pass_a')
        else:
            fb.op('Mov', dst=res, src=c)
            fb.op('JNull', reg=sres, offset='end')
            fb.op('Add', dst=tmp, a=steps, b=b.const('f64', ROUTE_SCR_EXTRA))
            fb.op('JSGt', a=sdep, b=tmp, offset='end')
            fb.op('Mov', dst=res, src=sres)
            fb.op('JAlways', offset='end')
        if ps == 's':
            fb.label('pass_a')
        if ps == 'a':
            fb.label('pass_b')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


RHOP_T = 20  # game s: one `rhop` row per army this often


def build_rhop(cx, helpers):
    """aimod_rhop(a, from, hop): log one `rhop` row for army a's zone hop (killplan 20261218-020953: 4 of 7 waves met a worm
    on the zones the route chose and the rows could not say which pass chose them). `aact` / `hact` / `mact`: x100
    Zone.getCurrentWormActivity of a's zone, of the hop zone and of the zone at the midpoint of the straight leg a -> hop
    centre (`md` true: that zone isn't the hop zone, the leg cuts through a third zone the route never checked); `hx` / `hy`
    the hop centre. A `hact` above 0 means the desert-only fallback chose the hop (the worm pass never enters such a zone).
    At most one row per army per RHOP_T s (map `rhopt`). Log only; in a trap."""
    fb = FB(cx, [cx.t('ent.Entity'), cx.t('ent.Zone'), cx.t('ent.Zone')], cx.t('void'))
    b = B(fb)
    guard = fb.try_()
    for r in (0, 1, 2):
        fb.op('JNull', reg=r, offset='end')
    _throttle(fb, b, cx, 'rhopt', 0, RHOP_T, 'end')
    hc = b.call('ent.Zone.getCenter', 2)
    fb.op('JNull', reg=hc, offset='end')
    hx, hy, mx, my = (fb.reg(cx.t('f64')) for _ in range(4))
    half = b.const('f64', 0.5)
    fb.op('Mov', dst=hx, src=b.field(hc, 'x'))
    fb.op('Mov', dst=hy, src=b.field(hc, 'y'))
    fb.op('Add', dst=mx, a=hx, b=b.field(0, 'posx'))
    fb.op('Mul', dst=mx, a=mx, b=half)
    fb.op('Add', dst=my, a=hy, b=b.field(0, 'posy'))
    fb.op('Mul', dst=my, a=my, b=half)
    gw = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gw, **{'global': cx.global_of('$Game')})
    world = b.field(b.field(gw, 'inst'), 'world')
    fb.op('JNull', reg=world, offset='end')
    mz = b.call('world.World.getZoneAt', world, mx, my)
    fb.op('JNull', reg=mz, offset='end')
    aact, hact, mact = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=aact, src=b.call('ent.Zone.getCurrentWormActivity', 1))
    fb.op('Mov', dst=hact, src=b.call('ent.Zone.getCurrentWormActivity', 2))
    fb.op('Mov', dst=mact, src=b.call('ent.Zone.getCurrentWormActivity', mz))
    md = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=md, value=False)
    fb.op('JEq', a=mz, b=2, offset='same')
    fb.op('Bool', dst=md, value=True)
    fb.label('same')
    own = b.call('ent.Entity.get_owner', 0)
    fb.op('JNull', reg=own, offset='end')
    _log_ev(fb, b, cx, helpers, 'rhop', [('f', fb.get(own, 'kind')), ('a', 0), ('aact%', aact), ('hact%', hact), ('mact%', mact),
                                         ('md', md), ('hx', hx), ('hy', hy)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=fb.reg(cx.t('void')))
    return fb.build()


RLEN_HOPS = 40  # aimod_rlen follows at most this many hops (the zone graph's diameter is far smaller; a loop bound, not a limit)
# aimod_rlenw's worm hold, in walk units: a march over worm-prone ground meets a worm, flees to rock and is held WORM_HOLD s (worm.py), which
# the walk's supply drain pays at the walk's own rate (SUP_U per unit = SUP_DRAIN_S per s): WORM_HOLD s x (SUP_DRAIN_S / SUP_U) units of walk
RLEN_WORM_D = WORM_HOLD * SUP_DRAIN_S / SUP_U


def _worm_touch(fb, b, z, wx):
    """Set f64 register `wx` to 1 when zone register `z` is worm-prone ground (`Zone.getCurrentWormActivity` > 0: 0 on a main-base
    zone, the zone's own worm level elsewhere); a null zone touches nothing."""
    u = _uid('wt')
    fb.op('JNull', reg=z, offset=u)
    fb.op('JSLte', a=b.call('ent.Zone.getCurrentWormActivity', z), b=b.const('f64', 0), offset=u)
    fb.op('Mov', dst=wx, src=b.const('f64', 1))
    fb.label(u)


def _worm_leg(fb, b, world, ax, ay, bx, by, mx, my, z, wx):
    """`wx` = 1 when the zone at the midpoint of the leg (ax, ay) -> (bx, by) (f64 registers; `mx`, `my`, `z` scratch) is worm-prone:
    the leg cuts through a zone the route's hop test never looked at (rhop `md`)."""
    half = b.const('f64', 0.5)
    fb.op('Add', dst=mx, a=ax, b=bx)
    fb.op('Mul', dst=mx, a=mx, b=half)
    fb.op('Add', dst=my, a=ay, b=by)
    fb.op('Mul', dst=my, a=my, b=half)
    fb.op('Mov', dst=z, src=b.call('world.World.getZoneAt', world, mx, my))
    _worm_touch(fb, b, z, wx)


def build_rlen(cx, route, worm=False):
    """aimod_rlen(a, to, near) -> f64: the length of the walk the base-kill marches send army `a` on toward entity `to`:
    a's position -> the centre of each zone hop of `aimod_route` (the next zone of a desert-free zone path, taken again
    from every hop reached) -> `to`. The march ends its hops where a hop centre lies within `near` of `to` (straight on
    from there: go.py `gz_dir`) or the next hop is `to`'s own zone (`_route_move` goes direct). The straight distance
    when a or `to` has no zone, no path exists or on error, so a projection built on it never reads shorter than the
    straight line. Same helper as the movers' (`route`), so the supply projection and the march cannot disagree.
    worm=True (aimod_rlenw, the supply projection's leg, `_arrive_gate`): the walk also pays the worm hold. The route's hops are
    chosen to avoid worm ground, but the legs between hop centres cut through zones the route never checks and the fallback pass
    walks worm zones (rhop rows: `md` on 23 of 29 first hops, `hact` > 0 on 16; killplan 20261218-043714 / 040226: Smugglers'
    marchers that met worm ground fled to rock 1-3 times and each flee cost them ~WORM_HOLD s before the campaign's next Move, median
    21-23 s, ~28 s behind a clean walk by the ring, ~47 supply, which the straight-line projection never charged). When the army's
    zone, a hop zone or the zone at a leg's midpoint (the last leg's too) is worm-prone, the result is RLEN_WORM_D longer: one hold
    per walk, as the rows show (1.3 flees per marcher that started on worm ground, 0 for the rest).
    `near` > 0 with a base `to` that has an assembly ring point (maps bcsrx / bcsry): the route runs to the ZONE of that point, as the
    movers' does (go.py `gz_mv`), and the result is the walk to the point plus the point's distance to the base (the callers subtract the
    ring radius), so the length, the departure times and the supply projection are those of the walk actually made."""
    fb = FB(cx, [cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('f64')], cx.t('f64'))
    b = B(fb)
    tot, run, px, py, dx, dy = (fb.reg(cx.t('f64')) for _ in range(6))
    wx, wmx, wmy = (fb.reg(cx.t('f64')) for _ in range(3))
    wz = fb.reg(cx.t('ent.Zone'))
    fb.op('Mov', dst=wx, src=b.const('f64', 0))
    k = fb.reg(cx.t('i32'))
    cur, tz, hop = (fb.reg(cx.t('ent.Zone')) for _ in range(3))
    fb.op('Mov', dst=tot, src=b.const('f64', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('Mov', dst=tot, src=b.call('ent.Entity.getDistTo', 0, 1))
    fb.op('Mov', dst=cur, src=b.call('ent.Entity.get_zone', 0))
    fb.op('JNull', reg=cur, offset='end')
    fb.op('Mov', dst=tz, src=b.call('ent.Entity.get_zone', 1))
    fb.op('JNull', reg=tz, offset='end')
    # the base-kill marches walk to the assembly ring's point (go.py `_emit_ring`, maps bcsrx / bcsry: B -> x / y), not to the base: the zone route
    # of the movers runs to the ZONE OF THAT POINT, so the length asked of a base target (`near` > 0: the callers that end their walk at the ring)
    # follows the route to the ring point's zone and adds the point's distance to the base, which the callers subtract again (BC_KS_RING /
    # BC_ARR_RING). Killplan 20261218-070433: Fremen's departures were timed by the route to Arrakeen's zone (stack walk 70 s, west group ~31 s
    # by its estimate) while the movers ran to the ring zone on the far side of the base (hop (617,687) north of it, (856,1196) south: 61 s and
    # 125 s walked), so the stack reached the ring 30-65 s apart and the slow group arrived at 16-24 % supply
    fx, fy, rpd = (fb.reg(cx.t('f64')) for _ in range(3))  # the walk's last target (the base, or the ring point) and the point's distance to the base
    fb.op('Mov', dst=fx, src=b.field(1, 'posx'))
    fb.op('Mov', dst=fy, src=b.field(1, 'posy'))
    fb.op('Mov', dst=rpd, src=b.const('f64', 0))
    fb.op('JSLte', a=2, b=b.const('f64', 0), offset='rn')
    rxv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsrx'), fb.dyn(1))
    fb.op('JNull', reg=rxv, offset='rn')
    ryv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsry'), fb.dyn(1))
    fb.op('JNull', reg=ryv, offset='rn')
    rgw = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=rgw, **{'global': cx.global_of('$Game')})
    rwd = b.field(b.field(rgw, 'inst'), 'world')
    fb.op('JNull', reg=rwd, offset='rn')
    rpx, rpy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rpx, src=rxv)
    fb.op('SafeCast', dst=rpy, src=ryv)
    rtz = b.call('world.World.getZoneAt', rwd, rpx, rpy)
    fb.op('JNull', reg=rtz, offset='rn')
    fb.op('Mov', dst=tz, src=rtz)
    fb.op('Mov', dst=fx, src=rpx)
    fb.op('Mov', dst=fy, src=rpy)
    fb.op('Sub', dst=rpx, a=rpx, b=b.field(1, 'posx'))
    fb.op('Sub', dst=rpy, a=rpy, b=b.field(1, 'posy'))
    fb.op('Mul', dst=rpx, a=rpx, b=rpx)
    fb.op('Mul', dst=rpy, a=rpy, b=rpy)
    fb.op('Add', dst=rpd, a=rpx, b=rpy)
    fb.op('Mov', dst=rpd, src=b.call('hxd.$Math.sqrt', rpd))
    fb.label('rn')
    fb.op('Mov', dst=px, src=b.field(0, 'posx'))
    fb.op('Mov', dst=py, src=b.field(0, 'posy'))
    fb.op('Mov', dst=run, src=b.const('f64', 0))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    if worm:
        gw = fb.reg(cx.t('$Game'))
        fb.op('GetGlobal', dst=gw, **{'global': cx.global_of('$Game')})
        world = b.field(b.field(gw, 'inst'), 'world')
        fb.op('JNull', reg=world, offset='end')
        _worm_touch(fb, b, cur, wx)
    b.loop_head('h')
    fb.op('JSGte', a=k, b=b.const('i32', RLEN_HOPS), offset='fin')
    fb.op('Incr', dst=k)
    fb.op('JEq', a=cur, b=tz, offset='fin')
    fb.op('Call2', dst=hop, fun=route, arg0=cur, arg1=tz)
    fb.op('JNull', reg=hop, offset='end')  # no path: the straight distance stays
    fb.op('JEq', a=hop, b=tz, offset='fin')
    hc = b.call('ent.Zone.getCenter', hop)
    fb.op('JNull', reg=hc, offset='end')
    fb.op('Sub', dst=dx, a=b.field(hc, 'x'), b=b.field(1, 'posx'))
    fb.op('Sub', dst=dy, a=b.field(hc, 'y'), b=b.field(1, 'posy'))
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('Mul', dst=dy, a=2, b=2)
    fb.op('JSLte', a=dx, b=dy, offset='fin')  # the hop lies within `near` of the target: straight on from here
    if worm:
        _worm_touch(fb, b, hop, wx)
        _worm_leg(fb, b, world, px, py, b.field(hc, 'x'), b.field(hc, 'y'), wmx, wmy, wz, wx)
    fb.op('Sub', dst=dx, a=b.field(hc, 'x'), b=px)
    fb.op('Sub', dst=dy, a=b.field(hc, 'y'), b=py)
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('Add', dst=run, a=run, b=b.call('hxd.$Math.sqrt', dx))
    fb.op('Mov', dst=px, src=b.field(hc, 'x'))
    fb.op('Mov', dst=py, src=b.field(hc, 'y'))
    fb.op('Mov', dst=cur, src=hop)
    fb.op('JAlways', offset='h')
    fb.label('fin')
    fb.op('Sub', dst=dx, a=fx, b=px)
    fb.op('Sub', dst=dy, a=fy, b=py)
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('Add', dst=run, a=run, b=b.call('hxd.$Math.sqrt', dx))
    fb.op('Add', dst=run, a=run, b=rpd)  # to the base through the ring point (0 with no ring): the callers subtract the ring's radius
    if worm:
        _worm_leg(fb, b, world, px, py, fx, fy, wmx, wmy, wz, wx)
        fb.op('Mul', dst=wx, a=wx, b=b.const('f64', RLEN_WORM_D))
        fb.op('Add', dst=run, a=run, b=wx)
    fb.op('Mov', dst=tot, src=run)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=tot)
    return fb.build()
