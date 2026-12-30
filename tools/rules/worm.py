"""Worm: an army a sandworm has targeted steps onto rock (reaction, no worm-risk model).

Vanilla reacts only for ent.Harvester (`checkHarvesters` recalls one when `Unit.isWormTarget()`); armies (Fremen
harvesters are armies too) keep fighting on the sand until eaten: 2 Smugglers S_Troopers at full health shooting a
deployed F_Harvester near Haththah (zone worm activity 3) vanished together. `Sandworm.targetEntity` sets
`Unit.targettedByWorm`; `updateTargeting` re-checks its target every update and drops one that is no longer
`canBeWormTarget` (off sand, near a sietch), so reaching rock is the escape.

Every WORM_T s per faction: each of our armies with `isWormTarget()` and `isOnSand()`, outside a protected zone (at most every WFLEE_T s per
army), unless it makes it on its own (moving, out of combat unless within WESC_LATE_D of safety, and its path ends >= WORM_ESC_D farther from the worm
than it is now while the worm is >= WORM_LET_D away, or off the sand within WORM_SAFE_REACH unless a close worm
and nearer rock warrant a shorter escape before the first flee Move: the worm aggroes within 30-60, strikes <= 40 away after a
5-10 s wind-up; logged `wlet` a, d worm distance, pe path left, once per army per 10 s): the AI order holding it is stopped (Cancel: a hunt / raid / siege would walk it back onto the sand), and it and
the order's exposed companions within WORM_NEAR without a short safe walk each get `doAction("Move", {actionTarget:
EWorldPosition})` to the nearest safe point: rock (`World.isSandAt`) or sand in a zone the worm can't strike (_no_worm_zone: worm activity
0 or Zone_NoSandworm, e.g. next to a Decoy Thumper) (rings of WORM_STEP up to WORM_R, WORM_DIRS directions: the nearest ring with land; an army with a destination (siege target, else its path end, kept per army WORM_DEST_T in
map `wdest`) while the worm is >= WORM_LET_D away looks WORM_DETOUR further and takes the land point with the least
escape + onward walk (user: the map's rocky middle on the way); others the first found;
none found: WORM_R straight away from the worm). Moved armies go into map `wfled`: aimod_free refuses them for
WORM_HOLD s (no hunt / raid relaunch onto the same sand; a moved harvester's zone is stamped in the faction memory so vanilla's team re-route picks another
field), and aimod_wormheld keeps them out of vanilla's Resupply and
mission picks while a worm is within WORM_NEAR (at most WORM_HOLD s): vanilla re-issued the Atreides Resupply 0.5 s
after every stop, back over the same sand, and the worm re-targeted them: stop / go every 3-4 s for 70 s, 20 moved.
Our sieges (Military order on a structure), and any other Military order (hunt) with armies besides the target, are never stopped, in any phase (user: a capture is never on sand, only a
stray army on the way is): before Action the targeted army alone steps onto rock and stays in the order, held there while the
worm is near (aimod_wormonly: vanilla's Regroup / Engage march call and our gather / stage / desert-step / spos skip it,
strike.py strike_skip / common._skip_striking); in Action it leaves the order by removeUnit
(its last army stays); when that leaves the order's live balance under WORM_CUT_B (_remnant_cut) the order is cancelled and
the remnant is free with the fled armies (`wcut`; the next launch takes them as one). A Resupply keeps its order (its armies on sand move, a Regroup walk resumes). Other orders (a lone-army Military order, raid walk, Discovery, ...) are stopped and their armies on
sand moved. Logs `wflee` per moved army (a, rock found, d to the point, w worm distance, ok). In a trap.
Each moved army's escape is scored against its ring's other land points, logged `wesc` (_esc_shadow): that evaluator
runs before the Move and its best point is sent when it beats the flee's own by WESC_GAIN. WORM_EDGE_M: a rock point then goes that much deeper along the escape ray when that is rock too
(`wflee` deep, _edge_margin). Time: with the worm inside WORM_LET_D a point whose walk passes WESC_LATE_D (5.5 units / s:
the pre-attack's 5 s) is scored WESC_W_LATE per unit beyond it, so the nearest ring's rock wins over a farther one with
more distance from the worm. An army that stands (`Unit.isMoving` false) is never left to run: its path end proves
nothing (three of the 13 eaten stood 10-14 s after a Success Move). An order with other armies (Patrol, Defense,
Discovery) is not stopped: the threatened armies leave it one by one (`_take_army`), its last army ends it.
Episodes (map `wepi`, army -> first Move's time / place / path length / order uid, Moves n): `wflee` also logs pl (the
path its Move got, only read for a standing army: 0 unknown) and still (it stood when sent); `wsafe` (f, a, dt, n, pl, sd straight distance moved,
ord0 the order at the start, ord1 the order now, 0 none) closes the episode when the army is off the sand or no
longer a target; `weaten` carries moves (-1: no episode)."""
import math

from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.commands import _move_to, _order_change, _take_army, _world_collide


def _get_nearest_rock_fn(cx):
    """Cached standalone HL fn: `(army: MobileEntity) -> PointImpl | null` via `PathGrid.findNearestSafeRocks`."""
    fid = cx.__dict__.get('_aimod_nearest_rock')
    if fid is not None:
        return fid
    fsr = cx.fn('world.PathGrid.findNearestSafeRocks')
    fsra = [a.value for a in cx.code.types[fsr.type.value].definition.args]
    t_pt = fsra[1]
    x_i, y_i = cx.field(t_pt, 'x'), cx.field(t_pt, 'y')
    fb = FB(cx, [cx.t('ent.MobileEntity')], t_pt)
    b = B(fb)
    out = fb.reg(t_pt)
    fb.op('Null', dst=out)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    pg = b.call('ent.MobileEntity.get_pathGrid', 0)
    fb.op('JNull', reg=pg, offset='done')
    q = fb.reg(t_pt)
    fb.op('New', dst=q)
    fb.op('SetField', obj=q, field=x_i, src=b.field(0, 'posx'))
    fb.op('SetField', obj=q, field=y_i, src=b.field(0, 'posy'))
    nmax = fb.reg(fsra[2])
    fb.op('Null', dst=nmax)
    fb.op('Call3', dst=out, fun=fsr.findex.value, arg0=pg, arg1=q, arg2=nmax)
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    fid = fb.build()
    cx.__dict__['_aimod_nearest_rock'] = fid
    return fid
from rules.supply import WORM_SUP_CAP, build_worm_starving, sdrop_active

WFREE_T = 5  # game s: one `wfree` row per army this often
WORM_NEUT_CUT_B = 0.20  # lower `_remnant_cut` balance floor for healthy neutral village sieges (no enemy threat)
WORM_NEUT_HP = 0.65  # minimum mean lifeRatio of remaining units on a neutral village siege to skip `wcut`
WORM_LINGER_T = 12.0  # s: post-wsafe rock linger hold so bkcamp does not yank a unit straight back onto an active worm
WORM_COHORT_HOLD = 12.0  # s: rock-cohort hold window (matches WORM_LINGER_T) so unaffected rear units don't freeze 45s


def _worm_starving(fb, b, cx, a_ent, yes, *, campaign_time=None):
    """Jump to `yes` when `a_ent` (ent.Army or ent.Entity) is a non-mech army losing supply below
    `min(max(SUP_FLOOR_MIN, nodrain_dist * SUP_WALK + SUP_FLOOR_MARGIN), WORM_SUP_CAP * maxSupply)` with no active
    friendly Supply Drop (`DROP_ST_ACTIVE`) on its zone (`aimod_worm_starving`). For campaign eligibility outside a
    confirmed worm hold, use `DR_HOLD_SUP` unless this army recently fled a worm."""
    u = _uid('wst')
    no, chk_ws = u + 'n', u + 'w'
    if fb.regs[a_ent] == cx.t('ent.Army'):
        sa = a_ent
        fb.op('JNull', reg=sa, offset=no)
    else:
        sa = b.as_a(a_ent, 'ent.Army', no)
    if campaign_time is not None:
        fb.op('JFalse', cond=b.call('ent.Army.hasSupply', sa), offset=no)
        fb.op('JTrue', cond=b.call('ent.Army.isGainingSupply', sa), offset=no)
        sq = _supply_share(fb, b, cx, sa, no)
        fb.op('JSGte', a=sq, b=_ratio(fb, b, DR_HOLD_SUP), offset=chk_ws)
        sdrop_active(fb, b, cx, None, sa, no, yes)
        fb.label(chk_ws)
    ws = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=ws, fun=build_worm_starving(cx), arg0=sa)
    fb.op('JFalse', cond=ws, offset=no)
    if campaign_time is not None:
        fled = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfled'), fb.dyn(sa))
        fb.op('JNull', reg=fled, offset=no)
        age = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=age, src=fled)
        fb.op('Sub', dst=age, a=campaign_time, b=age)
        fb.op('JSGt', a=age, b=b.const('f64', WORM_HOLD), offset=no)
    fb.op('JAlways', offset=yes)
    fb.label(no)


def _worm_cohort_rock(fb, b, cx, a_ent, held, starved):
    """Jump to `held` (or `starved` for Resupply) when a non-fighting army already safely on rock (`!isOnSand`) stands within
    WORM_NEAR of a live sandworm AND within WORM_NEAR of a teammate's recent worm-flee site (`wfledf`/`wfledx`/`wfledy`
    within WORM_COHORT_HOLD): keeps nearby wave mates cohesive on rock without freezing distant rear units."""
    u = _uid('wcr')
    no = u + 'n'
    ae = a_ent if fb.regs[a_ent] == cx.t('ent.Entity') else fb.reg(cx.t('ent.Entity'))
    if ae != a_ent:
        fb.op('Mov', dst=ae, src=a_ent)
    fb.op('JNull', reg=ae, offset=no)
    fb.op('JTrue', cond=b.call('ent.Entity.isOnSand', ae), offset=no)
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset=no)
    _no_worm_zone(fb, b, cx, b.call('ent.Entity.get_zone', ae), no)
    fac = b.call('ent.Entity.get_owner', ae)
    fb.op('JNull', reg=fac, offset=no)
    st = _state(fb, b, cx)
    dfac = fb.dyn(fac)
    fv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfledf'), dfac)
    fb.op('JNull', reg=fv, offset=no)
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=fv)
    fb.op('Sub', dst=q, a=b.field(st, 'time'), b=q)
    fb.op('JSLt', a=q, b=b.const('f64', 0), offset=no)
    fb.op('JSGt', a=q, b=b.const('f64', WORM_COHORT_HOLD), offset=no)
    fxv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfledx'), dfac)
    fb.op('JNull', reg=fxv, offset=no)
    fyv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfledy'), dfac)
    fb.op('JNull', reg=fyv, offset=no)
    fx, fy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=fx, src=fxv)
    fb.op('SafeCast', dst=fy, src=fyv)
    fb.op('Sub', dst=fx, a=b.field(ae, 'posx'), b=fx)
    fb.op('Mul', dst=fx, a=fx, b=fx)
    fb.op('Sub', dst=fy, a=b.field(ae, 'posy'), b=fy)
    fb.op('Mul', dst=fy, a=fy, b=fy)
    fb.op('Add', dst=fx, a=fx, b=fy)
    fb.op('JSGt', a=fx, b=b.const('f64', WORM_NEAR * WORM_NEAR), offset=no)
    worms = b.field(st, 'worms')
    fb.op('JNull', reg=worms, offset=no)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    we = fb.reg(cx.t('ent.Entity'))
    b.loop_head(u + 'w')
    fb.op('JSGte', a=k, b=b.field(worms, 'length'), offset=no)
    fb.op('Mov', dst=we, src=b.cast(b.call('hl.types.ArrayObj.getDyn', worms, k), 'ent.Sandworm'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=we, offset=u + 'w')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ae, we), b=b.const('f64', WORM_NEAR), offset=u + 'w')
    _worm_starving(fb, b, cx, a_ent, starved)
    fb.op('JAlways', offset=held)
    fb.label(no)


def _no_worm_zone(fb, b, cx, z, yes):
    """Jump to `yes` when a sandworm can't strike in zone z (vanilla canBeWormTarget's environment test):
    getCurrentWormActivity <= 0 (a main-base zone) or attribute Zone_NoSandworm (ZONE_NO_WORM: the regions next to
    a Decoy Thumper operation). Falls through otherwise (z null: falls through)."""
    no = _uid('nwz')
    fb.op('JNull', reg=z, offset=no)
    fb.op('JSLte', a=b.call('ent.Zone.getCurrentWormActivity', z), b=b.const('f64', 0), offset=yes)
    has = cx.fn('ent.Object.hasAttribute')
    hat = [a.value for a in cx.code.types[has.type.value].definition.args]
    zo, n2, n3 = fb.reg(hat[0]), fb.reg(hat[2]), fb.reg(hat[3])
    fb.op('Mov', dst=zo, src=z)
    fb.op('Null', dst=n2)
    fb.op('Null', dst=n3)
    hr = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=hr, fun=has.findex.value, arg0=zo, arg1=b.const('i32', ZONE_NO_WORM), arg2=n2, arg3=n3)
    fb.op('JTrue', cond=hr, offset=yes)
    fb.label(no)


def _edge_margin(fb, b, world, rock, deep, home, point):
    """WORM_EDGE_M: a rock point moves WORM_EDGE_M farther along the ray from home when that point is rock too
    (deep = true); the ring search's first land point lies on the sand edge, where an army arriving a few units short
    still stands on sand (isOnSand reads the same safeRocksPixels map as isSandAt). Thin rock keeps the point."""
    (ax, ay), (px, py) = home, point
    ex, ey, el, e2 = (fb.reg(fb.cx.t('f64')) for _ in range(4))
    done = _uid('edge')
    fb.op('JFalse', cond=rock, offset=done)
    fb.op('Sub', dst=ex, a=px, b=ax)
    fb.op('Sub', dst=ey, a=py, b=ay)
    fb.op('Mul', dst=el, a=ex, b=ex)
    fb.op('Mul', dst=e2, a=ey, b=ey)
    fb.op('Add', dst=el, a=el, b=e2)
    fb.op('Mov', dst=el, src=b.call('hxd.$Math.sqrt', el))
    fb.op('JSLte', a=el, b=b.const('f64', 1), offset=done)  # no ray: the army stands on the point
    for e, p0 in ((ex, px), (ey, py)):
        fb.op('Mul', dst=e, a=e, b=b.const('f64', WORM_EDGE_M))
        fb.op('SDiv', dst=e, a=e, b=el)
        fb.op('Add', dst=e, a=p0, b=e)
    fb.op('JTrue', cond=b.call('world.WorldBase.isSandAt', world, ex, ey), offset=done)
    fb.op('JTrue', cond=_world_collide(fb, b, fb.cx, world, ex, ey), offset=done)
    fb.op('Mov', dst=px, src=ex)
    fb.op('Mov', dst=py, src=ey)
    fb.op('Bool', dst=deep, value=True)
    fb.label(done)


def _esc_shadow(fb, b, cx, helpers, *, fac, mv, o, worm, world, dirs, home, cur, rock, dest, ring, chosen, move, urgent):
    """Escape evaluator: for army mv fleeing from home = (x, y) to cur = (x, y)
    (requested, before the path-grid snap), score the points it could have chosen and log the best beside cur.

    It runs before the Move, with move = (px, py) the registers the Move reads, and when the best
    scores at least WESC_GAIN above cur it writes the best into them (use = 1 in `wesc`): the Move (and its `dact`) and
    `wflee` d then use the point it actually goes to; `wfled` (army -> time), `wresume` (army -> order and escape point) and the zone
    mark (the army's own zone) hold no point. Candidates exist only when `rock`, so a taken point is always land and the
    flee's rock flag stays true. `chosen` then holds the point sent (cur when the gain was short); a Move that then fails still leaves its point there for this pass. The decision precedes the throttle: a
    quiet log never changes a Move. A failure before it leaves move untouched: the flee's own point goes out. A failure
    after it (the `chosen` node, the throttle, the log) still sends the best but loses its `wesc` row.

    Candidates: the land points (World.isSandAt false) in the flee's WORM_DIRS directions (`dirs`, the same
    registers: the same points) on its first ring with land and the next one, so at most 2 x WORM_DIRS; none when no
    land lay within WORM_R (rock false: the away point). cur is scored first and stays best unless a candidate scores
    strictly higher (cur may be thumper-protected sand, which the candidates don't test: no world query but
    isSandAt). Score =
    WESC_W_WORM x min(distance from the worm, WESC_WORM_CAP)
    + WESC_W_PROG x (army's distance to its destination - the point's), when dest = (hasd, tx, ty) has one
    - WESC_W_WALK x walk - WESC_COLLIDE per point chosen this pass for any other army of the faction within WESC_SEP
    (the pass runs per faction: `chosen` is the one structure holding its choices, whatever order an army is in: three
    Atreides armies in three Resupply orders all took rocks within 15 of each other and one bite ate them).
    The best goes onto `chosen` (pass-local list of {x, y, n: next}), so the faction's next army is scored as if this
    evaluator had decided. Logs `wesc` (f, a, oid, cx cy cs = cur and its score, bx by bs = best, n land candidates,
    diff = best farther than WESC_DIFF from cur) at most every WFLEE_T s per army.

    Cost per moved army, K <= 2 x WORM_DIRS = 32 candidates, M armies already moved this pass: K isSandAt calls,
    K + 1 scores of 3 sqrt each, one list step per entry of `chosen` per score: O(K x M) per army, O(K x M^2) per
    pass. The flee's own scan makes up to WORM_R / WORM_STEP x WORM_DIRS = 160 isSandAt calls
    per army. In its own trap: a failure loses this army's log, never its move."""
    f64 = cx.t('f64')
    ax, ay = home
    curx, cury = cur
    hasd, tx, ty = dest
    r, r0, rlim = ring
    fb.label('wesc')
    g = fb.try_()
    e1, e2, e3, walk, dat, wx, wy, cs, sc, bx, by, bs = (fb.reg(f64) for _ in range(12))
    er, elast, ec, es, qx, qy, nx, ny = (fb.reg(f64) for _ in range(8))
    hasw, diff = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    use = fb.reg(cx.t('bool'))
    n, en = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    node, nxt = (fb.reg(cx.t('dyn')) for _ in range(2))
    zero, step, rmax = b.const('f64', 0), b.const('f64', WORM_STEP), b.const('f64', WORM_R)
    w_worm, cap, w_prog, w_walk = (b.const('f64', v) for v in (WESC_W_WORM, WESC_WORM_CAP, WESC_W_PROG, WESC_W_WALK))
    sep2, pen = b.const('f64', WESC_SEP * WESC_SEP), b.const('f64', WESC_COLLIDE)
    late_d, w_late = b.const('f64', WESC_LATE_D), b.const('f64', WESC_W_LATE)
    late = fb.reg(cx.t('bool'))  # the worm is inside WORM_LET_D: a walk past WESC_LATE_D arrives after the strike

    def dist(dst, x1, y1, x2, y2, root=True):
        fb.op('Sub', dst=e1, a=x1, b=x2)
        fb.op('Mul', dst=e1, a=e1, b=e1)
        fb.op('Sub', dst=e2, a=y1, b=y2)
        fb.op('Mul', dst=e2, a=e2, b=e2)
        fb.op('Add', dst=dst, a=e1, b=e2)
        if root:
            fb.op('Mov', dst=dst, src=b.call('hxd.$Math.sqrt', dst))

    def score(dst, x, y):
        nw, capped, nd, nc, lp, nl = (_uid(p) for p in ('wsw', 'wsk', 'wsd', 'wsc', 'wsl', 'wsn'))
        dist(walk, x, y, ax, ay)
        fb.op('Mul', dst=dst, a=walk, b=w_walk)
        fb.op('Sub', dst=dst, a=zero, b=dst)
        fb.op('JFalse', cond=late, offset=nl)
        fb.op('JSLte', a=walk, b=late_d, offset=nl)
        fb.op('Sub', dst=e3, a=walk, b=late_d)
        fb.op('Mul', dst=e3, a=e3, b=w_late)
        fb.op('Sub', dst=dst, a=dst, b=e3)
        fb.label(nl)
        fb.op('JFalse', cond=hasw, offset=nw)
        dist(e3, x, y, wx, wy)
        fb.op('JSLte', a=e3, b=cap, offset=capped)
        fb.op('Mov', dst=e3, src=cap)
        fb.label(capped)
        fb.op('Mul', dst=e3, a=e3, b=w_worm)
        fb.op('Add', dst=dst, a=dst, b=e3)
        fb.label(nw)
        fb.op('JFalse', cond=hasd, offset=nd)
        dist(e3, x, y, tx, ty)
        fb.op('Sub', dst=e3, a=dat, b=e3)
        fb.op('Mul', dst=e3, a=e3, b=w_prog)
        fb.op('Add', dst=dst, a=dst, b=e3)
        fb.label(nd)
        fb.op('Mov', dst=node, src=chosen)
        b.loop_head(lp)
        fb.op('JNull', reg=node, offset=nc)
        fb.op('DynGet', dst=nx, obj=node, field=cx.s('x'))
        fb.op('DynGet', dst=ny, obj=node, field=cx.s('y'))
        fb.op('DynGet', dst=nxt, obj=node, field=cx.s('n'))
        fb.op('Mov', dst=node, src=nxt)
        dist(e3, x, y, nx, ny, root=False)
        fb.op('JSGte', a=e3, b=sep2, offset=lp)
        fb.op('Sub', dst=dst, a=dst, b=pen)
        fb.op('JAlways', offset=lp)
        fb.label(nc)

    fb.op('Mov', dst=wx, src=zero)
    fb.op('Mov', dst=wy, src=zero)
    fb.op('Mov', dst=dat, src=zero)
    fb.op('Bool', dst=hasw, value=False)
    fb.op('JNull', reg=worm, offset='wesc_nw')
    fb.op('Mov', dst=wx, src=b.field(worm, 'posx'))
    fb.op('Mov', dst=wy, src=b.field(worm, 'posy'))
    fb.op('Bool', dst=hasw, value=True)
    fb.label('wesc_nw')
    fb.op('JFalse', cond=hasd, offset='wesc_nd')
    dist(dat, ax, ay, tx, ty)
    fb.label('wesc_nd')
    fb.op('Bool', dst=late, value=False)
    fb.op('JFalse', cond=hasw, offset='wesc_nl')
    dist(e3, ax, ay, wx, wy)
    fb.op('JSGte', a=e3, b=b.const('f64', WORM_LET_D), offset='wesc_nl')
    fb.op('Bool', dst=late, value=True)
    fb.label('wesc_nl')
    score(cs, curx, cury)
    fb.op('Mov', dst=bs, src=cs)
    fb.op('Mov', dst=bx, src=curx)
    fb.op('Mov', dst=by, src=cury)
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    fb.op('JFalse', cond=rock, offset='wesc_pick')
    # the flee's first land ring: r where it took the first land point (no destination), else r0 = that ring + rlim
    fb.op('Mov', dst=er, src=r)
    fb.op('JFalse', cond=hasd, offset='wesc_r1')
    fb.op('Sub', dst=er, a=r0, b=rlim)
    fb.label('wesc_r1')
    fb.op('Add', dst=elast, a=er, b=step)
    # A shorter escape was the reason to interrupt a moving army. Keep it on that first ring.
    fb.op('JFalse', cond=urgent, offset='wesc_scan')
    fb.op('Mov', dst=elast, src=er)
    fb.label('wesc_scan')
    b.loop_head('wesc_ring')
    fb.op('JSGt', a=er, b=elast, offset='wesc_pick')
    fb.op('JSGt', a=er, b=rmax, offset='wesc_pick')
    fb.op('Mov', dst=en, src=b.const('i32', 0))
    b.loop_head('wesc_dir')
    fb.op('JSGte', a=en, b=b.const('i32', WORM_DIRS), offset='wesc_rn')
    for k, (c, s) in enumerate(dirs[:-1]):  # (ec, es) = dirs[en]; the last one is the fall-through
        nk = _uid('wek')
        fb.op('JNotEq', a=en, b=b.const('i32', k), offset=nk)
        fb.op('Mov', dst=ec, src=c)
        fb.op('Mov', dst=es, src=s)
        fb.op('JAlways', offset='wesc_dir1')
        fb.label(nk)
    fb.op('Mov', dst=ec, src=dirs[-1][0])
    fb.op('Mov', dst=es, src=dirs[-1][1])
    fb.label('wesc_dir1')
    fb.op('Mul', dst=qx, a=er, b=ec)
    fb.op('Add', dst=qx, a=ax, b=qx)
    fb.op('Mul', dst=qy, a=er, b=es)
    fb.op('Add', dst=qy, a=ay, b=qy)
    fb.op('JTrue', cond=b.call('world.WorldBase.isSandAt', world, qx, qy), offset='wesc_dn')
    fb.op('JTrue', cond=_world_collide(fb, b, cx, world, qx, qy), offset='wesc_dn')
    fb.op('Incr', dst=n)
    score(sc, qx, qy)
    fb.op('JSLte', a=sc, b=bs, offset='wesc_dn')
    fb.op('Mov', dst=bs, src=sc)
    fb.op('Mov', dst=bx, src=qx)
    fb.op('Mov', dst=by, src=qy)
    fb.label('wesc_dn')
    fb.op('Incr', dst=en)
    fb.op('JAlways', offset='wesc_dir')
    fb.label('wesc_rn')
    fb.op('Add', dst=er, a=er, b=step)
    fb.op('JAlways', offset='wesc_ring')
    fb.label('wesc_pick')
    mx, my = move
    sx, sy = mx, my  # the point `chosen` records
    fb.op('Bool', dst=use, value=False)
    fb.op('Sub', dst=e3, a=bs, b=cs)
    fb.op('JSLt', a=e3, b=b.const('f64', WESC_GAIN), offset='wesc_keep')
    fb.op('Bool', dst=use, value=True)
    fb.op('Mov', dst=mx, src=bx)
    fb.op('Mov', dst=my, src=by)
    fb.label('wesc_keep')
    fb.op('Bool', dst=diff, value=False)
    dist(e3, bx, by, curx, cury, root=False)
    fb.op('JSLte', a=e3, b=b.const('f64', WESC_DIFF * WESC_DIFF), offset='wesc_same')
    fb.op('Bool', dst=diff, value=True)
    fb.label('wesc_same')
    pick = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=pick)
    b.put(pick, 'x', sx)
    b.put(pick, 'y', sy)
    b.put(pick, 'n', chosen)
    fb.op('Mov', dst=chosen, src=fb.dyn(pick))
    _throttle(fb, b, cx, 'wesc', mv, WFLEE_T, 'wesc_quiet')
    _log_ev(fb, b, cx, helpers, 'wesc', [('f', fb.get(fac, 'kind')), ('a', mv), ('oid', fb.get(o, '__uid')),
                                         ('cx', curx), ('cy', cury), ('cs', cs), ('bx', bx), ('by', by),
                                         ('bs', bs), ('n', n), ('diff', diff), ('use', use)])
    fb.label('wesc_quiet')
    fb.end_try(g)
    fb.label('wesc_done')


def _episode_note(fb, b, cx, wepi, mv, o, t, home, pl):
    """One flee Move of army mv from home = (x, y) joins its warning episode (map `wepi`, army -> {t, x, y, pl, n, oid}):
    a new record holds the start time and place, the first path length `pl` and the order's uid (0: none); every Move
    counts in n (an episode has several, an army re-fled 3-18 times before it was eaten or got off the sand)."""
    ax, ay = home
    t0, x0, y0, pl0, n, oid = (fb.reg(cx.t('f64')) for _ in range(6))
    rec = fb.reg(cx.t('dyn'))
    haso, fresh = _uid('epo'), _uid('epf')
    for r, src in ((t0, t), (x0, ax), (y0, ay), (pl0, pl), (n, b.const('f64', 0)), (oid, b.const('f64', 0))):
        fb.op('Mov', dst=r, src=src)
    fb.op('JNull', reg=o, offset=haso)
    fb.op('SafeCast', dst=oid, src=fb.get(o, '__uid'))
    fb.label(haso)
    fb.op('Mov', dst=rec, src=b.call('haxe.ds.ObjectMap.get', wepi, fb.dyn(mv)))
    fb.op('JNull', reg=rec, offset=fresh)
    for r, key in ((t0, 't'), (x0, 'x'), (y0, 'y'), (pl0, 'pl'), (n, 'n'), (oid, 'oid')):
        fb.op('DynGet', dst=r, obj=rec, field=cx.s(key))
    fb.label(fresh)
    fb.op('Add', dst=n, a=n, b=b.const('f64', 1))
    ob = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=ob)
    for key, r in (('t', t0), ('x', x0), ('y', y0), ('pl', pl0), ('n', n), ('oid', oid)):
        b.put(ob, key, r)
    b.call('haxe.ds.ObjectMap.set', wepi, fb.dyn(mv), fb.dyn(ob))


def _episode_close(fb, b, cx, helpers, fac, a, wepi, t):
    """An army with an open episode that has reached safe ground (off sand or a no-worm zone), or has stayed untargeted
    past WORM_HOLD s since both episode start and its latest flee Move, has made it: log `wsafe` (f, a, dt game s since
    the first Move, n Moves, pl the first path length, sd the straight distance from its start, ord0 the order when the
    episode began, ord1 the order now (0: none; equal: the mission continued)) and drop the record. An army eaten
    mid-episode never closes it: `weaten` carries that loss."""
    rec = fb.reg(cx.t('dyn'))
    none, close = _uid('epn'), _uid('epc')
    fb.op('Mov', dst=rec, src=b.call('haxe.ds.ObjectMap.get', wepi, fb.dyn(a)))
    fb.op('JNull', reg=rec, offset=none)
    t0, x0, y0, pl0, n, oid, oid2, dt, sd, q = (fb.reg(cx.t('f64')) for _ in range(10))
    fb.op('JFalse', cond=b.call('ent.Entity.isOnSand', a), offset=close)
    _no_worm_zone(fb, b, cx, b.call('ent.Entity.get_zone', a), close)
    # Still on worm-reachable sand: never close while targeted, and ignore transient 1-tick isWormTarget flickers
    # until WORM_HOLD s have elapsed since both episode start and the latest flee Move (Match #51 C_Soldier#54513).
    fb.op('JTrue', cond=b.call('ent.Unit.isWormTarget', a), offset=none)
    fb.op('DynGet', dst=t0, obj=rec, field=cx.s('t'))
    fb.op('Sub', dst=dt, a=t, b=t0)
    fb.op('JSLt', a=dt, b=b.const('f64', WORM_HOLD), offset=none)
    _age(fb, b, cx, _global_map(fb, b, cx, 'wfled'), a, t, close, dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', WORM_HOLD), offset=none)
    fb.label(close)
    for r, key in ((t0, 't'), (x0, 'x'), (y0, 'y'), (pl0, 'pl'), (n, 'n'), (oid, 'oid')):
        fb.op('DynGet', dst=r, obj=rec, field=cx.s(key))
    fb.op('Sub', dst=dt, a=t, b=t0)
    fb.op('Sub', dst=sd, a=b.field(a, 'posx'), b=x0)
    fb.op('Mul', dst=sd, a=sd, b=sd)
    fb.op('Sub', dst=q, a=b.field(a, 'posy'), b=y0)
    fb.op('Mul', dst=q, a=q, b=q)
    fb.op('Add', dst=sd, a=sd, b=q)
    fb.op('Mov', dst=sd, src=b.call('hxd.$Math.sqrt', sd))
    fb.op('Mov', dst=oid2, src=b.const('f64', 0))
    o2 = fb.reg(cx.t('logic.ai.AIOrder'))
    nord = _uid('epq')
    _order_of(fb, b, cx, fac, a, o2, nord)
    fb.op('SafeCast', dst=oid2, src=fb.get(o2, '__uid'))
    fb.label(nord)
    b.call('haxe.ds.ObjectMap.remove', wepi, fb.dyn(a))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'wsafe'), fb.dyn(a), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'wsafe', [('f', fb.get(fac, 'kind')), ('a', a), ('dt', dt), ('n', n), ('pl', pl0),
                                          ('sd', sd), ('ord0', oid), ('ord1', oid2)])
    fb.label(none)


def _remnant_cut(fb, b, cx, helpers, ctrl, fac, o, cancel):
    """After a worm-threatened army left the siege `o` in Action (its other armies stay, see module doc): when the
    order's live balance (vanilla getOrderPowerBalance: the armies still in it vs the defenders, militia included)
    is below WORM_CUT_B the remnant cannot hold the target, so the order is cancelled and its armies are free again;
    the fled armies and the remnant are picked up together by the next launch. Never a capture under way (progress
    > 0: Atreides' Tab-lab Liberate, killplan 000633 g941, fell 12 -> 1 army at b 0.026 with the capture at 10% and won
    at b 0.001-0.05, 333 s; b is no verdict on a siege that already progresses) and never a main base (a base strike
    wears the base down with progress 0 on purpose: retreat's two-sided `bkbal` judges it, user rule). Atreides' 12-army Annex of Tuo-Al'mah
    (choamcouncil 011037, g1729-1733: the stack's 9 trailing armies stood 270 from the village on worm sand while
    3 had reached it) lost 9 in one pass: b 4.1 -> 0.03, and the 3 sat in the militia's fire 110 s (2 died, the
    last left at 34% life) because nothing judged them: retreat's village balance only raises, the warzone counts no
    militia. 0 is vanilla's "no units / no zone" answer, not a lost fight. Logs `wcut` (f, oid, n armies left, b)."""
    g = fb.try_()
    end = _uid('wcut_end')
    aiu = b.field(ctrl, 'aiUnits')
    fb.op('JNull', reg=aiu, offset=end)
    ob = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ob, src=b.call('logic.ai.AIUnits.getOrderPowerBalance', aiu, o))
    fb.op('JSLte', a=ob, b=b.const('f64', 0), offset=end)
    fb.op('JSGte', a=ob, b=b.const('f64', WORM_CUT_B), offset=end)
    ns_ = _uid('wcut_ns')  # a hunt (army target): no structure gates
    wst = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', ns_)
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', wst), offset=end)
    wpr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=wpr, src=b.const('f64', 0))
    wsg = b.field(wst, 'siege')
    np_ = _uid('wcut_np')
    fb.op('JNull', reg=wsg, offset=np_)
    fb.op('Mov', dst=wpr, src=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', wsg))
    fb.label(np_)
    fb.op('JSGt', a=wpr, b=b.const('f64', 0), offset=end)
    # Healthy neutral village siege (not a sietch/renegade base, no at-war faction threat nearby):
    # HPowerScore's count^3.8 exponent drops `ob` ~5x when 1 sand-edge unit (e.g. C_Drone_Deployed) steps off sand
    # (Match #31 Sab-Al'mur: 3->2 dropped 1.55 -> 0.365 at 94-100% HP). Keep fighting down to WORM_NEUT_CUT_B.
    wste = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=wste, src=wst)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', wste), offset=ns_)
    _strong_site(fb, b, wst, ns_)
    fb.op('JSLt', a=ob, b=_ratio(fb, b, WORM_NEUT_CUT_B), offset=ns_)
    if 'threat' in helpers:
        wth = fb.reg(cx.t('f64'))
        fb.op('Call3', dst=wth, fun=helpers['threat'], arg0=fac, arg1=wste, arg2=b.const('f64', LOCAL))
        fb.op('JSGt', a=wth, b=b.const('f64', 0), offset=ns_)
    wus = b.field(o, 'units')
    fb.op('JNull', reg=wus, offset=ns_)
    wi, wn = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    whp, wnf = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=wn, src=b.const('i32', 0))
    fb.op('Mov', dst=whp, src=b.const('f64', 0))
    wa = _army_loop(fb, b, wus, b.field(wus, 'length'), wi, ns_ + 'l', ns_ + 'd')
    fb.op('Incr', dst=wn)
    fb.op('Add', dst=whp, a=whp, b=b.call('ent.Entity.get_lifeRatio', wa))
    fb.op('JAlways', offset=ns_ + 'l')
    fb.label(ns_ + 'd')
    fb.op('JSLt', a=wn, b=b.const('i32', 2), offset=ns_)
    fb.op('ToSFloat', dst=wnf, src=wn)
    fb.op('SDiv', dst=whp, a=whp, b=wnf)
    fb.op('JSGte', a=whp, b=_ratio(fb, b, WORM_NEUT_HP), offset=end)
    fb.label(ns_)
    _log_ev(fb, b, cx, helpers, 'wcut', [('f', fb.get(fac, 'kind')), ('oid', fb.get(o, '__uid')),
                                         ('n', b.field(b.field(o, 'units'), 'length')), ('b%', ob)])
    _order_change(fb, b, cx, o, 'stop', cancel)
    fb.label(end)
    fb.end_try(g)


def build_worm_flee(cx, helpers):
    """aimod_wormflee(mil, dt) (see module doc)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = b.field(_state(fb, b, cx), 'time')
    _tick(fb, b, cx, t, WORM_T, 'end')
    fb.op('JNull', reg=b.field(b.field(ctrl, 'aiOrders'), 'orders'), offset='end')
    gs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    world = b.field(b.field(gs, 'inst'), 'world')
    fb.op('JNull', reg=world, offset='end')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    i, k = (fb.reg(cx.t('i32')) for _ in range(2))
    wfled = _global_map(fb, b, cx, 'wfled')
    pending = _global_map(fb, b, cx, 'wresume')
    from rules.memory import _faction_mem
    fmem = _faction_mem(fb, b, cx, fac, True, None)  # harvester moved: its zone counts as danger (team re-route)
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    # direction table (unrolled), ring loop over the radius
    dirs = [(_ratio(fb, b, math.cos(2 * math.pi * n / WORM_DIRS)), _ratio(fb, b, math.sin(2 * math.pi * n / WORM_DIRS)))
            for n in range(WORM_DIRS)]
    ax, ay, px, py, r, q, d, wd = (fb.reg(cx.t('f64')) for _ in range(8))
    step, rmax = b.const('f64', WORM_STEP), b.const('f64', WORM_R)
    rock = fb.reg(cx.t('bool'))
    mv = fb.reg(cx.t('ent.Army'))  # the army being moved
    still, pl = fb.reg(cx.t('bool')), fb.reg(cx.t('f64'))  # `wflee`: it stood when sent; the path length its Move got
    wepi = _global_map(fb, b, cx, 'wepi')  # warning episodes: army -> {t, x, y, pl, n, oid} (`wsafe` closes one)
    # siege army: on the nearest ring with land, the land point nearest its target (the village is land: it steps
    # towards its group, not to the far side); others take the first land point found
    hast, fnd = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    keepo = fb.reg(cx.t('bool'))  # the order stays and its armies near the worm leave it one by one (see wstop)
    tx, ty, bx, by, bd = (fb.reg(cx.t('f64')) for _ in range(5))
    big = b.const('f64', 1 << 30)
    grp = fb.reg(cx.t('hl.types.ArrayObj'))  # the stopped order's armies (null: none)
    def recently_moved(x, skip):
        """Share the last accepted escape across direct and companion dispatches."""
        mn = b.call('haxe.ds.ObjectMap.get', wfled, fb.dyn(x))
        lbl = _uid('mn')
        fb.op('JNull', reg=mn, offset=lbl)
        fb.op('SafeCast', dst=q, src=mn)
        fb.op('Sub', dst=q, a=t, b=q)
        fb.op('JSLt', a=q, b=b.const('f64', WFLEE_T), offset=skip)
        fb.label(lbl)

    # _esc_shadow: this pass's choices, the flee's own choice; tx / ty read only with a destination
    chosen = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=chosen)
    curx, cury = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tx, src=b.const('f64', 0))
    fb.op('Mov', dst=ty, src=b.const('f64', 0))
    a = _army_loop(fb, b, my_armies, mlen, i, 'army', 'end')
    _episode_close(fb, b, cx, helpers, fac, a, wepi, t)
    fb.op('JFalse', cond=b.call('ent.Unit.isWormTarget', a), offset='army')
    fb.op('JFalse', cond=b.call('ent.Entity.isOnSand', a), offset='army')
    _no_worm_zone(fb, b, cx, b.call('ent.Entity.get_zone', a), 'army')  # protected: vanilla drops the target
    recently_moved(a, 'army')
    urgent = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=urgent, value=False)
    # let it run: a moving army not stuck in a fight that walks away from the worm, or reaches safe ground within
    # WORM_SAFE_REACH, makes it on its own (re-judged every WORM_T: once it stops or turns back, it flees)
    wv = b.field(a, 'targettedByWorm')
    fb.op('JNull', reg=wv, offset='flee')
    # a standing army keeps its path end: three of the 13 eaten after a flee (match 2026-12-16) stood on their spot for
    # 10-14 s while `wlet` read the path end and let them "run"
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', a), offset='flee')
    def remaining_walk(unit, fail):
        # getCurrentPathLength sums the current position through every remaining waypoint.
        raw = b.call('ent.MobileEntity.getCurrentPathLength', unit)
        fb.op('JNull', reg=raw, offset=fail)
        length = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=length, src=raw)
        fb.op('JSLte', a=length, b=b.const('f64', 0), offset=fail)
        return length

    def safe_end(x, y, fail):
        safe = _uid('wsend')
        fb.op('JFalse', cond=b.call('world.WorldBase.isSandAt', world, x, y), offset=safe)
        _no_worm_zone(fb, b, cx, b.call('world.World.getZoneAt', world, x, y), safe)
        fb.op('JAlways', offset=fail)
        fb.label(safe)

    pe = b.call('ent.MobileEntity.getCurrentPathEnd', a)
    fb.op('JNull', reg=pe, offset='flee')
    pex, pey, lq, lr = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=pex, src=b.field(pe, 'x'))
    fb.op('Mov', dst=pey, src=b.field(pe, 'y'))
    def dist2(dst, x1, y1, x2, y2):
        fb.op('Sub', dst=lq, a=x1, b=x2)
        fb.op('Mul', dst=lq, a=lq, b=lq)
        fb.op('Sub', dst=lr, a=y1, b=y2)
        fb.op('Mul', dst=lr, a=lr, b=lr)
        fb.op('Add', dst=dst, a=lq, b=lr)
        fb.op('Mov', dst=dst, src=b.call('hxd.$Math.sqrt', dst))
    dpa, dpw, daw = (fb.reg(cx.t('f64')) for _ in range(3))
    dist2(dpa, pex, pey, b.field(a, 'posx'), b.field(a, 'posy'))
    dist2(dpw, pex, pey, b.field(wv, 'posx'), b.field(wv, 'posy'))
    dist2(daw, b.field(a, 'posx'), b.field(a, 'posy'), b.field(wv, 'posx'), b.field(wv, 'posy'))
    # A moving combatant can finish a short walk to safety, but cannot rely on outrunning a worm.
    fighting = b.call('ent.Entity.isFighting', a)
    fb.op('JTrue', cond=fighting, offset='reach')
    fb.op('JSLt', a=daw, b=b.const('f64', WORM_LET_D), offset='reach')  # already on it: no outrunning it
    fb.op('Sub', dst=lq, a=dpw, b=daw)
    fb.op('JSGte', a=lq, b=b.const('f64', WORM_ESC_D), offset='letrun')
    fb.label('reach')
    fb.op('JSGt', a=dpa, b=b.const('f64', WORM_SAFE_REACH), offset='flee')
    safe_end(pex, pey, 'flee')
    walk = remaining_walk(a, 'flee')
    fb.op('JSGt', a=walk, b=b.const('f64', WORM_SAFE_REACH), offset='flee')
    # Even the last two units count while actually moving. A stopped walker fails isMoving above.
    fb.op('JSLte', a=walk, b=b.const('f64', WESC_LATE_D), offset='letrun')
    fb.op('JTrue', cond=fighting, offset='flee')
    # Corrino g3758: two regular marches with 38/46 left to rock were let through with a worm
    # 15/22 away. Check for an on-time alternative BEFORE detaching or cancelling an order.
    # Keep an accepted escape in progress, and keep the original path if no closer rock exists.
    fb.op('JSGte', a=daw, b=b.const('f64', WORM_LET_D), offset='letrun')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', wepi, fb.dyn(a)), offset='letrun')
    fb.op('Mov', dst=ax, src=b.field(a, 'posx'))
    fb.op('Mov', dst=ay, src=b.field(a, 'posy'))
    wblk = fb.reg(cx.t('bool'))
    for c, s in dirs:
        fb.op('Mul', dst=q, a=step, b=c)
        fb.op('Add', dst=px, a=ax, b=q)
        fb.op('Mul', dst=q, a=step, b=s)
        fb.op('Add', dst=py, a=ay, b=q)
        nxt = _uid('wshort')
        fb.op('JTrue', cond=b.call('world.WorldBase.isSandAt', world, px, py), offset=nxt)
        fb.op('JFalse', cond=_world_collide(fb, b, cx, world, px, py, dst=wblk), offset='short_escape')
        fb.label(nxt)
    fb.op('JAlways', offset='letrun')
    fb.label('short_escape')
    fb.op('Bool', dst=urgent, value=True)
    fb.op('JAlways', offset='flee')
    fb.label('letrun')
    _throttle(fb, b, cx, 'wlet', a, 10, 'army')
    _log_ev(fb, b, cx, helpers, 'wlet', [('f', fb.get(fac, 'kind')), ('a', a), ('d', daw), ('pe', dpa)])
    fb.op('JAlways', offset='army')
    fb.label('flee')
    _throttle(fb, b, cx, 'wflee', a, WFLEE_T, 'army')
    worm = b.field(a, 'targettedByWorm')
    fb.op('Mov', dst=wd, src=b.const('f64', 0))
    fb.op('JNull', reg=worm, offset='nw')
    fb.op('Mov', dst=wd, src=b.call('ent.Entity.getDistTo', a, worm))
    fb.label('nw')
    # where it was going (user: solid ground on the way, e.g. the map's rocky middle, beats the nearest rock behind
    # it): the end of its current path, before the order stop below clears it; a siege target replaces it
    hasd = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=hasd, value=False)
    # remembered from this army's last flee within WORM_DEST_T (map `wdest` army -> {x, y, t}): after one flee its
    # path ends at our flee point, the real destination is gone (a Fremen trooper fled 11 times in 80 s, rock to rock
    # 20 apart, on its way to Tabr)
    wdm = _global_map(fb, b, cx, 'wdest')
    wdr = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=wdr, src=b.call('haxe.ds.ObjectMap.get', wdm, fb.dyn(a)))
    fb.op('JNull', reg=wdr, offset='wd_new')
    wdt = fb.reg(cx.t('f64'))
    fb.op('DynGet', dst=wdt, obj=wdr, field=cx.s('t'))
    fb.op('Sub', dst=wdt, a=t, b=wdt)
    fb.op('JSGt', a=wdt, b=b.const('f64', WORM_DEST_T), offset='wd_new')
    fb.op('DynGet', dst=tx, obj=wdr, field=cx.s('x'))
    fb.op('DynGet', dst=ty, obj=wdr, field=cx.s('y'))
    fb.op('Bool', dst=hasd, value=True)
    fb.op('JAlways', offset='nodest')
    fb.label('wd_new')
    pe2 = b.call('ent.MobileEntity.getCurrentPathEnd', a)
    fb.op('JNull', reg=pe2, offset='nodest')
    fb.op('Mov', dst=tx, src=b.field(pe2, 'x'))
    fb.op('Mov', dst=ty, src=b.field(pe2, 'y'))
    fb.op('Sub', dst=q, a=tx, b=b.field(a, 'posx'))
    fb.op('Mul', dst=q, a=q, b=q)
    fb.op('Sub', dst=d, a=ty, b=b.field(a, 'posy'))
    fb.op('Mul', dst=d, a=d, b=d)
    fb.op('Add', dst=q, a=q, b=d)
    fb.op('JSLt', a=q, b=b.const('f64', WORM_DEST_MIN * WORM_DEST_MIN), offset='nodest')
    fb.op('Bool', dst=hasd, value=True)
    wdo = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=wdo)
    b.put(wdo, 'x', tx)
    b.put(wdo, 'y', ty)
    b.put(wdo, 't', t)
    b.call('haxe.ds.ObjectMap.set', wdm, fb.dyn(a), fb.dyn(wdo))
    fb.label('nodest')
    # Resolve the same order as recovery, even when several orders list this army.
    fb.op('Null', dst=grp)
    fb.op('Bool', dst=hast, value=False)
    fb.op('Bool', dst=keepo, value=False)
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    resume = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('Null', dst=resume)
    _order_of(fb, b, cx, fac, a, o, 'odone')
    units = b.field(o, 'units')
    # our siege in Action (Annex / Pillage / Liberate / strike under way, user): never stopped; the worm's target
    # leaves it alone (removeUnit cancels nothing in Action while others stay), the last army stays and captures
    widx = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=widx, value=b.field(o, 'type'))
    fb.op('JEq', a=widx, b=b.const('i32', RESUPPLY), offset='wrsp')
    fb.op('JNotEq', a=widx, b=b.const('i32', MILITARY), offset='wstop')
    wtt = b.field(o, 'targetType')
    fb.op('JNull', reg=wtt, offset='wstop')
    fb.op('EnumIndex', dst=widx, value=wtt)
    fb.op('JNotEq', a=widx, b=b.const('i32', T_STRUCT), offset='whunt')
    fb.op('JNotEq', a=b.field(o, 'phase'), b=b.const('i32', REGROUP), offset='wkeep')
    fb.op('Mov', dst=resume, src=o)
    fb.op('JAlways', offset='wkeep')
    fb.label('whunt')
    # ... and any other Military order with armies besides it (hunts): Atreides' 7-army hunt on the renegades at
    # Fongah was stopped at live balance 7.1 (41:23) for one A_Soldier targeted 150 behind on sand; the rest fell into
    # Resupply and were picked off by the renegades in two smaller relaunches
    fb.op('JSLte', a=b.field(units, 'length'), b=one, offset='wstop')
    fb.label('wkeep')
    # ... nor before Action (user: a capture is never on sand, only a stray army on the way is): the targeted army
    # alone steps onto rock and stays in the order (grp null: nobody else moves). Stopping it cancelled Harkonnen's
    # 10-army Annex of Qalmara in Engage at 06:29 for one worm 30 away
    stg = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Entity', 'nostg')
    fb.op('Mov', dst=tx, src=b.field(stg, 'posx'))
    fb.op('Mov', dst=ty, src=b.field(stg, 'posy'))
    fb.op('Bool', dst=hast, value=True)
    fb.label('nostg')
    fb.op('JNotEq', a=b.field(o, 'phase'), b=b.const('i32', ACTION), offset='odone')
    fb.op('JSLte', a=b.field(units, 'length'), b=one, offset='army')
    _take_army(fb, b, cx, o, a)
    _remnant_cut(fb, b, cx, helpers, ctrl, fac, o, cancel)
    fb.op('JAlways', offset='odone')
    # a Resupply keeps its order: vanilla's fight retreat re-issues it every AIUnits
    # tick, so a Cancel only churned (a Fremen pair to Damnun: 14 cancels in 26 s, match 2026-12-15). Its armies
    # on sand step onto rock, the march skip holds them (strike.py, aimod_wormonly), the release resumes Regroup
    fb.label('wrsp')
    fb.op('Mov', dst=grp, src=b.call('hl.types.ArrayObj.copy', units))
    fb.op('JNotEq', a=b.field(o, 'phase'), b=b.const('i32', REGROUP), offset='odone')
    fb.op('Mov', dst=resume, src=o)
    fb.op('JAlways', offset='odone')
    fb.label('wstop')
    fb.op('Mov', dst=grp, src=b.call('hl.types.ArrayObj.copy', units))
    # an order with other armies (Patrol, Defense, Discovery ...) keeps going without the threatened ones: they leave it
    # one by one at their Move (keepo, `_take_army`); 83 of 87 whole-order stops in match 2026-12-16 were Patrols
    fb.op('JSLte', a=b.field(units, 'length'), b=one, offset='wstop1')
    fb.op('Bool', dst=keepo, value=True)
    fb.op('JAlways', offset='odone')
    fb.label('wstop1')
    _order_change(fb, b, cx, o, 'stop', cancel)
    fb.label('odone')
    fb.op('JFalse', cond=hast, offset='hd_k')
    fb.op('Bool', dst=hasd, value=True)  # the siege target is the destination
    fb.label('hd_k')
    # rings beyond the nearest one with land count while within WORM_DETOUR of it and the worm is still >= WORM_LET_D
    # away (closer it has aggroed: the nearest rock only)
    rlim = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rlim, src=b.const('f64', 0))
    fb.op('JFalse', cond=hasd, offset='rl_d')
    fb.op('JSLt', a=wd, b=b.const('f64', WORM_LET_D), offset='rl_d')
    fb.op('Mov', dst=rlim, src=b.const('f64', WORM_DETOUR))
    fb.label('rl_d')
    r0 = fb.reg(cx.t('f64'))
    # move a, then the order's other armies on sand
    fb.op('Mov', dst=k, src=zi)
    fb.op('Mov', dst=mv, src=a)
    b.loop_head('mv')
    fb.op('JFalse', cond=keepo, offset='mvk')
    _take_army(fb, b, cx, o, mv)
    fb.label('mvk')
    fb.op('Mov', dst=ax, src=b.field(mv, 'posx'))
    fb.op('Mov', dst=ay, src=b.field(mv, 'posy'))
    fb.op('Bool', dst=rock, value=True)
    fb.op('Mov', dst=r, src=step)
    fb.op('Bool', dst=fnd, value=False)
    fb.op('Mov', dst=bd, src=big)
    fb.op('Mov', dst=r0, src=big)
    b.loop_head('ring')
    fb.op('JSGt', a=r, b=rmax, offset='rend')
    fb.op('JSGt', a=r, b=r0, offset='rend')  # past the nearest land ring + the detour allowance
    for c, s in dirs:
        cand, nxt = _uid('wc'), _uid('wn')
        fb.op('Mul', dst=q, a=r, b=c)
        fb.op('Add', dst=px, a=ax, b=q)
        fb.op('Mul', dst=q, a=r, b=s)
        fb.op('Add', dst=py, a=ay, b=q)
        fb.op('JFalse', cond=b.call('world.WorldBase.isSandAt', world, px, py), offset=cand)
        _no_worm_zone(fb, b, cx, b.call('world.World.getZoneAt', world, px, py), cand)  # thumper-protected sand
        fb.op('JAlways', offset=nxt)
        fb.label(cand)
        fb.op('JTrue', cond=_world_collide(fb, b, cx, world, px, py, dst=wblk), offset=nxt)
        fb.op('JFalse', cond=hasd, offset='go')  # nowhere to go: the first land point
        # the first land ring found sets how far we look (r0 = it + the allowance)
        fb.op('JTrue', cond=fnd, offset=cand + 'f')
        fb.op('Add', dst=r0, a=r, b=rlim)
        fb.label(cand + 'f')
        # cost: the escape walk (r) + the way on from there to the destination
        fb.op('Sub', dst=q, a=px, b=tx)
        fb.op('Mul', dst=q, a=q, b=q)
        fb.op('Sub', dst=d, a=py, b=ty)
        fb.op('Mul', dst=d, a=d, b=d)
        fb.op('Add', dst=q, a=q, b=d)
        fb.op('Mov', dst=q, src=b.call('hxd.$Math.sqrt', q))
        fb.op('Add', dst=q, a=q, b=r)
        fb.op('JSGte', a=q, b=bd, offset=nxt)
        fb.op('Mov', dst=bd, src=q)
        fb.op('Mov', dst=bx, src=px)
        fb.op('Mov', dst=by, src=py)
        fb.op('Bool', dst=fnd, value=True)
        fb.label(nxt)
    fb.op('Add', dst=r, a=r, b=step)
    fb.op('JAlways', offset='ring')
    fb.label('rend')
    fb.op('JFalse', cond=fnd, offset='sr_fb')
    fb.op('Mov', dst=px, src=bx)
    fb.op('Mov', dst=py, src=by)
    fb.op('JAlways', offset='go')
    # ring scan found no walkable rock: try PathGrid.findNearestSafeRocks(pg, armyPt, null) before fleeing on sand
    fb.label('sr_fb')
    srp = fb.reg(cx.t('h2d.col.PointImpl'))
    fb.op('Call1', dst=srp, fun=_get_nearest_rock_fn(cx), arg0=mv)
    fb.op('JNull', reg=srp, offset='away')
    fb.op('Field', dst=px, obj=srp, field=cx.field(cx.t('h2d.col.PointImpl'), 'x'))
    fb.op('Field', dst=py, obj=srp, field=cx.field(cx.t('h2d.col.PointImpl'), 'y'))
    fb.op('JAlways', offset='go')
    # no rock in reach: straight away from the worm (or stay if it is unknown)
    fb.label('away')
    fb.op('Bool', dst=rock, value=False)
    fb.op('JNull', reg=worm, offset='next')
    fb.op('Sub', dst=px, a=ax, b=b.field(worm, 'posx'))
    fb.op('Sub', dst=py, a=ay, b=b.field(worm, 'posy'))
    fb.op('Mul', dst=q, a=px, b=px)
    fb.op('Mul', dst=d, a=py, b=py)
    fb.op('Add', dst=q, a=q, b=d)
    fb.op('JSLte', a=q, b=b.const('f64', 1), offset='next')
    fb.op('Mov', dst=q, src=b.call('hxd.$Math.sqrt', q))
    fb.op('Mul', dst=px, a=px, b=rmax)
    fb.op('SDiv', dst=px, a=px, b=q)
    fb.op('Add', dst=px, a=ax, b=px)
    fb.op('Mul', dst=py, a=py, b=rmax)
    fb.op('SDiv', dst=py, a=py, b=q)
    fb.op('Add', dst=py, a=ay, b=py)
    fb.label('go')
    esc = dict(fac=fac, mv=mv, o=o, worm=worm, world=world, dirs=dirs, home=(ax, ay), cur=(curx, cury), rock=rock,
               dest=(hasd, tx, ty), ring=(r, r0, rlim), chosen=chosen, move=(px, py), urgent=urgent)
    fb.op('Mov', dst=curx, src=px)
    fb.op('Mov', dst=cury, src=py)
    _esc_shadow(fb, b, cx, helpers, **esc)  # decides the point: before the Move
    deep = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=deep, value=False)
    if WORM_EDGE_M:
        _edge_margin(fb, b, world, rock, deep, (ax, ay), (px, py))
    fb.op('Bool', dst=still, value=False)
    fb.op('JTrue', cond=b.call('ent.Unit.isMoving', mv), offset='mvg')
    fb.op('Bool', dst=still, value=True)
    fb.label('mvg')
    fb.op('Mov', dst=pl, src=b.const('f64', 0))  # a rejected Move jumps to the log with no path
    res = _move_to(fb, b, cx, mv, px, py, fac, order=o, rejected='nohv', sent_point=(px, py))
    # the path the Move got (0: not computed yet) beside the straight walk `d`; the episode record (`wsafe`)
    plr = b.call('ent.MobileEntity.getCurrentPathLength', mv)
    fb.op('JNull', reg=plr, offset='nopl')
    fb.op('SafeCast', dst=pl, src=plr)
    fb.label('nopl')
    # the path is built after the command: a walking army still reads its OLD path (match 2026-12-16: pl 5.97 x d at
    # the median for walking armies, 1.03 x d for standing ones), so only a standing army's length counts
    fb.op('JTrue', cond=still, offset='plok')
    fb.op('Mov', dst=pl, src=b.const('f64', 0))
    fb.label('plok')
    _episode_note(fb, b, cx, wepi, mv, o, t, (ax, ay), pl)
    b.call('haxe.ds.ObjectMap.set', wfled, fb.dyn(mv), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'wfledf'), fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'wfledx'), fb.dyn(fac), fb.dyn(ax))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'wfledy'), fb.dyn(fac), fb.dyn(ay))
    b.call('haxe.ds.ObjectMap.remove', pending, fb.dyn(mv))
    fb.op('JNull', reg=resume, offset='harvest')
    ticket = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=ticket)
    for key, reg in (('o', resume), ('x', px), ('y', py), ('t', t)):
        b.put(ticket, key, reg)
    b.call('haxe.ds.ObjectMap.set', pending, fb.dyn(mv), fb.dyn(ticket))
    fb.label('harvest')
    fb.op('JNull', reg=b.field(mv, 'harvestComponent'), offset='nohv')
    hz = b.call('ent.Entity.get_zone', mv)
    fb.op('JNull', reg=hz, offset='nohv')
    b.call('haxe.ds.ObjectMap.set', fmem, fb.dyn(hz), fb.dyn(t))
    fb.label('nohv')
    fb.op('Sub', dst=px, a=px, b=ax)
    fb.op('Sub', dst=py, a=py, b=ay)
    fb.op('Mul', dst=px, a=px, b=px)
    fb.op('Mul', dst=py, a=py, b=py)
    fb.op('Add', dst=d, a=px, b=py)
    fb.op('Mov', dst=d, src=b.call('hxd.$Math.sqrt', d))
    peer = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=peer, value=False)
    fb.op('JEq', a=mv, b=a, offset='wf_log')
    fb.op('Bool', dst=peer, value=True)
    fb.label('wf_log')
    _log_ev(fb, b, cx, helpers, 'wflee', [('f', fb.get(fac, 'kind')), ('a', mv), ('peer', peer), ('rock', rock), ('deep', deep),
                                          ('d', d), ('pl', pl), ('still', still), ('w', wd), ('ok', res)])
    # next army of the stopped order still on sand (not a itself)
    fb.label('next')
    fb.op('Bool', dst=urgent, value=False)
    fb.op('JNull', reg=grp, offset='army')
    b.loop_head('gn')
    fb.op('JSGte', a=k, b=b.field(grp, 'length'), offset='army')
    fb.op('Mov', dst=mv, src=b.cast(b.call('hl.types.ArrayObj.getDyn', grp, k), 'ent.Army'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=mv, offset='gn')
    fb.op('JEq', a=mv, b=a, offset='gn')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', mv), offset='gn')
    fb.op('JFalse', cond=b.call('ent.Entity.isOnSand', mv), offset='gn')
    # A second target owns its own threat, destination and order. Never detach it here.
    fb.op('JTrue', cond=b.call('ent.Unit.isWormTarget', mv), offset='gn')
    fb.op('JNull', reg=worm, offset='gn')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', mv, worm), b=b.const('f64', WORM_NEAR), offset='gn')
    recently_moved(mv, 'gn')
    _no_worm_zone(fb, b, cx, b.call('ent.Entity.get_zone', mv), 'gn')
    # Don't replace a teammate's final approach with a sideways escape or remove it from its order.
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', mv), offset='companion')
    end = b.call('ent.MobileEntity.getCurrentPathEnd', mv)
    fb.op('JNull', reg=end, offset='companion')
    left = remaining_walk(mv, 'companion')
    fb.op('JSGt', a=left, b=b.const('f64', WESC_LATE_D), offset='companion')
    safe_end(b.field(end, 'x'), b.field(end, 'y'), 'companion')
    fb.op('JAlways', offset='gn')
    fb.label('companion')
    fb.op('Mov', dst=wd, src=b.call('ent.Entity.getDistTo', mv, worm))
    fb.op('Mov', dst=rlim, src=b.const('f64', 0))  # never inherit a distant teammate's detour allowance
    fb.op('JAlways', offset='mv')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def build_worm_release(cx, helpers):
    """aimod_wormrel(mil, dt), every WORM_T s: an army worm-flee moved (map `wfled`) whose hold is over
    (aimod_wormonly false) can resume a walk in the original Regroup order (Military on a structure, or a kept
    Resupply) once. Consume the pending order
    even if it ended or changed phase. Engage resumes order.action itself and its rally path is stale.
    Vanilla's Regroup re-commands an army only when it has no move target, a sync step only once
    every army syncs: after a Decoy Thumper's worm (2 min of flees) Fremen's 12 armies for Tuo-esek stood 160 from
    it for another minute (match 2026-10-04 22:05). Logs `wrel` (a, tgt). In a trap."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _tick(fb, b, cx, t, WORM_T, 'end')
    pending = _global_map(fb, b, cx, 'wresume')
    from rules.stage import _virtual, _vidx
    path_t = _virtual(cx, 'logic.ai.AIOrders.checkRegroupOrder', ['current', 'steps'])
    step_t = _virtual(cx, 'logic.ai.AIOrders.checkRegroupOrder', ['from', 'mode', 'sync', 'to'])
    cur_i, cur_t = _vidx(cx, path_t, 'current')
    steps_i, steps_t = _vidx(cx, path_t, 'steps')
    mode_i, mode_t = _vidx(cx, step_t, 'mode')
    sync_i, sync_t = _vidx(cx, step_t, 'sync')
    modes = [c.name.resolve(cx.code) for c in cx.code.types[mode_t].definition.constructs]
    to_i, to_t = _vidx(cx, step_t, 'to')
    my, mlen = _my_armies(fb, b, fac, 'end')
    i, ix, cur = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    held = fb.reg(cx.t('bool'))
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    a = _army_loop(fb, b, my, mlen, i, 'a', 'end')
    saved = b.call('haxe.ds.ObjectMap.get', pending, fb.dyn(a))
    fb.op('JNull', reg=saved, offset='a')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=a)
    fb.op('Call1', dst=held, fun=helpers['wormonly'], arg0=ae)
    fb.op('JTrue', cond=held, offset='a')
    b.call('haxe.ds.ObjectMap.remove', pending, fb.dyn(a))
    _order_of(fb, b, cx, fac, a, o, 'a')
    original = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('DynGet', dst=original, obj=saved, field=cx.s('o'))
    fb.op('JNotEq', a=o, b=original, offset='a')
    fb.op('JNotEq', a=b.field(o, 'phase'), b=b.const('i32', REGROUP), offset='a')
    tge = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=tge)
    fb.op('EnumIndex', dst=ix, value=b.field(o, 'type'))
    fb.op('JEq', a=ix, b=b.const('i32', RESUPPLY), offset='rs_ok')  # a kept Resupply resumes too (no siege target: tgt null)
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset='a')
    tg = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', 'a')
    fb.op('Mov', dst=tge, src=tg)
    fb.label('rs_ok')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', a), offset='a')
    # The hold can end at a protected zone boundary while the escape is still walking.
    # Retry only during that same escape. A different destination consumes the ticket.
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', a), offset='stationary')
    stamp, dx, dy = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('DynGet', dst=stamp, obj=saved, field=cx.s('t'))
    fb.op('Sub', dst=stamp, a=t, b=stamp)
    fb.op('JSGte', a=stamp, b=b.const('f64', WORM_HOLD), offset='a')
    pe = b.call('ent.MobileEntity.getCurrentPathEnd', a)
    fb.op('JNull', reg=pe, offset='a')
    for axis, delta in (('x', dx), ('y', dy)):
        fb.op('DynGet', dst=delta, obj=saved, field=cx.s(axis))
        fb.op('Sub', dst=delta, a=delta, b=b.field(pe, axis))
        fb.op('Mul', dst=delta, a=delta, b=delta)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('JSGt', a=dx, b=b.const('f64', 4), offset='a')
    b.call('haxe.ds.ObjectMap.set', pending, fb.dyn(a), saved)
    fb.op('JAlways', offset='a')
    fb.label('stationary')
    ups = b.field(o, 'unitPaths')
    fb.op('JNull', reg=ups, offset='a')
    pv = b.call('haxe.ds.ObjectMap.get', ups, fb.dyn(a))
    fb.op('JNull', reg=pv, offset='a')
    path, step, steps = fb.reg(path_t), fb.reg(step_t), fb.reg(steps_t)
    ci, to = fb.reg(cur_t), fb.reg(to_t)
    fb.op('ToVirtual', dst=path, src=pv)
    fb.op('Field', dst=steps, obj=path, field=steps_i)
    fb.op('JNull', reg=steps, offset='a')
    fb.op('Field', dst=ci, obj=path, field=cur_i)
    fb.op('Mov', dst=cur, src=ci)
    fb.op('JSLt', a=cur, b=b.const('i32', 0), offset='a')
    fb.op('JSGte', a=cur, b=b.field(steps, 'length'), offset='a')
    sv = b.call('hl.types.ArrayObj.getDyn', steps, cur)
    fb.op('JNull', reg=sv, offset='a')
    fb.op('ToVirtual', dst=step, src=sv)
    mode, sync, syncing = fb.reg(mode_t), fb.reg(sync_t), fb.reg(cx.t('bool'))
    fb.op('Field', dst=mode, obj=step, field=mode_i)
    fb.op('JNull', reg=mode, offset='a')
    fb.op('EnumIndex', dst=ix, value=mode)
    fb.op('JNotEq', a=ix, b=b.const('i32', modes.index('Walk')), offset='a')
    fb.op('Field', dst=sync, obj=step, field=sync_i)
    fb.op('JNull', reg=sync, offset='walk')
    fb.op('SafeCast', dst=syncing, src=sync)
    fb.op('JTrue', cond=syncing, offset='a')
    fb.label('walk')
    fb.op('Field', dst=to, obj=step, field=to_i)
    fb.op('JNull', reg=to, offset='a')
    x_i, x_t = _vidx(cx, to_t, 'x')
    y_i, y_t = _vidx(cx, to_t, 'y')
    px, py = fb.reg(x_t), fb.reg(y_t)
    fb.op('Field', dst=px, obj=to, field=x_i)
    fb.op('Field', dst=py, obj=to, field=y_i)
    fb.label('resume_walk')
    _move_to(fb, b, cx, a, px, py, fac, order=o, rejected='a')
    _log_ev(fb, b, cx, helpers, 'wrel', [('f', fb.get(fac, 'kind')), ('a', ae), ('tgt', tge)])
    fb.op('JAlways', offset='a')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def worm_free_log(fb, b, cx, helpers, a, src='micro', thr='wfree_log'):
    """`wfree` (f, a, q s since the flee, nz no-worm zone, wd nearest worm or -1, wn worms): army a (an ent.Entity
    register) that worm-flee moved less than WORM_HOLD s ago was let through by aimod_wormonly; says which of its tests
    failed. One row per army per WFREE_T s. src: which writer let it through (micro: unitMicroManagement's command;
    regroup / engage: the march of checkRegroupOrder / checkEngageOrder, strike.strike_skip; thr: its throttle map)."""
    done = _uid('wfr')
    st = _state(fb, b, cx)
    wv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfled'), fb.dyn(a))
    fb.op('JNull', reg=wv, offset=done)
    q, wd, d = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=wv)
    fb.op('Sub', dst=q, a=b.field(st, 'time'), b=q)
    fb.op('JSGt', a=q, b=b.const('f64', WORM_HOLD), offset=done)
    _throttle(fb, b, cx, thr, a, WFREE_T, done)
    nz = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=nz, value=True)
    yes = _uid('wfz')
    _no_worm_zone(fb, b, cx, b.call('ent.Entity.get_zone', a), yes)
    fb.op('Bool', dst=nz, value=False)
    fb.label(yes)
    fb.op('Mov', dst=wd, src=b.const('f64', -1))
    k, wn = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=wn, src=b.const('i32', 0))
    worms = b.field(st, 'worms')
    out, head = _uid('wfo'), _uid('wfl')
    fb.op('JNull', reg=worms, offset=out)
    fb.op('Mov', dst=wn, src=b.field(worms, 'length'))
    we = fb.reg(cx.t('ent.Entity'))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=wn, offset=out)
    fb.op('Mov', dst=we, src=b.cast(b.call('hl.types.ArrayObj.getDyn', worms, k), 'ent.Sandworm'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=we, offset=head)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', a, we))
    fb.op('JSLt', a=wd, b=b.const('f64', 0), offset=head + 's')
    fb.op('JSGte', a=d, b=wd, offset=head)
    fb.label(head + 's')
    fb.op('Mov', dst=wd, src=d)
    fb.op('JAlways', offset=head)
    fb.label(out)
    _log_ev(fb, b, cx, helpers, 'wfree', [('f', fb.get(b.call('ent.Entity.get_owner', a), 'kind')), ('a', a),
                                          ('q', q, 'num'), ('nz', nz), ('wd', wd), ('wn', wn), ('src', src)])
    fb.label(done)


def worm_dest_open(fb, b, cx, opts, held):
    """Jump to `held` when the target of doAction's options (register opts: an EEntity's zone, an EZone, an
    EWorldPosition's zone) is a zone a sandworm can strike. For an army waiting out a worm inside a protected zone
    (aimod_wormnear true, aimod_wormonly false): micro's Flee Move walked Fremen 2817 from its flee point across the
    zone border, and the worm turned on it again 2 s later, 4 times in 25 s (2026-12-16 00:40). A target with no zone,
    or another kind of target, falls through."""
    from rules.stage import _vidx
    et_t = cx.code.types[fb.regs[opts]].definition.fields[0].type.value  # options {actionTarget: EActionTarget}
    et = cx.code.types[et_t].definition
    names = [k.name.resolve(cx.code) for k in et.constructs]
    out, test = _uid('wdo'), _uid('wdz')
    tg, ix, z = fb.reg(et_t), fb.reg(cx.t('i32')), fb.reg(cx.t('ent.Zone'))
    fb.op('JNull', reg=opts, offset=out)
    fb.op('Field', dst=tg, obj=opts, field=0)
    fb.op('JNull', reg=tg, offset=out)
    fb.op('EnumIndex', dst=ix, value=tg)
    for nm in ('EEntity', 'EZone', 'EWorldPosition'):
        ci, nx = names.index(nm), _uid('wdn')
        fb.op('JNotEq', a=ix, b=b.const('i32', ci), offset=nx)
        pt = et.constructs[ci].params[0].value
        pv = fb.reg(pt)
        fb.op('EnumField', dst=pv, value=tg, construct=ci, field=0)
        fb.op('JNull', reg=pv, offset=out)
        if nm == 'EEntity':
            fb.op('Mov', dst=z, src=b.call('ent.Entity.get_zone', pv))
        elif nm == 'EZone':
            fb.op('Mov', dst=z, src=pv)
        else:
            (x_i, x_t), (y_i, y_t) = _vidx(cx, pt, 'x'), _vidx(cx, pt, 'y')
            px, py = fb.reg(x_t), fb.reg(y_t)
            fb.op('Field', dst=px, obj=pv, field=x_i)
            fb.op('Field', dst=py, obj=pv, field=y_i)
            gs = fb.reg(cx.t('$Game'))
            fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
            world = b.field(b.field(gs, 'inst'), 'world')
            fb.op('JNull', reg=world, offset=out)
            fb.op('Mov', dst=z, src=b.call('world.World.getZoneAt', world, px, py))
        fb.op('JAlways', offset=test)
        fb.label(nx)
    fb.op('JAlways', offset=out)
    fb.label(test)
    fb.op('JNull', reg=z, offset=out)
    _no_worm_zone(fb, b, cx, z, out)
    fb.op('JAlways', offset=held)
    fb.label(out)


def build_wormheld(cx, rally=True, zone=True):
    """aimod_wormheld(army) -> true while worm-flee moved it less than WORM_HOLD s ago (map `wfled`) and a sandworm
    (State.worms) is within WORM_NEAR of it: it waits on the rock instead of being re-ordered over the sand. Never
    holds for P_RALLY rallying (holding rallying armies blocked Resupply for 3,500+ s with 0 worms present; `rally`
    kept as a legacy parameter for caller compatibility). Never in a zone the worm can't strike (_no_worm_zone).
    zone=False (aimod_wormnear): in a protected zone too, for micro's our-hold, which then holds only a command whose
    target lies in a zone the worm can strike (worm_dest_open)."""
    fb = FB(cx, [cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ok, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    st = _state(fb, b, cx)
    q = fb.reg(cx.t('f64'))
    # in a zone the worm can't strike (thumper-protected neighbour, main-base zone): nothing to wait for (Fremen
    # stood 60+ s at the edge of Aeg-wahad's Decoy Thumper region, out of Resupply / Defense)
    if zone:
        _no_worm_zone(fb, b, cx, b.call('ent.Entity.get_zone', 0), 'end')
    wv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfled'), fb.dyn(0))
    fb.op('JNull', reg=wv, offset='end')
    fb.op('SafeCast', dst=q, src=wv)
    fb.op('Sub', dst=q, a=b.field(st, 'time'), b=q)
    fb.op('JSGt', a=q, b=b.const('f64', WORM_HOLD), offset='end')
    # Critically low-supply losing-supply armies (< WORM_SUP_CRIT, no Supply Drop) are released once off sand or not
    # actively worm-targeted so whold/wormonly never freeze them on deep sand until 0 supply starvation death.
    _worm_starving(fb, b, cx, 0, 'w_st')
    fb.op('JAlways', offset='w_chk')
    fb.label('w_st')
    wsa = b.as_a(0, 'ent.Army', 'end')
    fb.op('JFalse', cond=b.call('ent.Unit.isWormTarget', wsa), offset='end')
    fb.op('JFalse', cond=b.call('ent.Entity.isOnSand', 0), offset='end')
    fb.label('w_chk')
    # Active worm-escape episode still on sand: keep held even if isWormTarget flickers or worm briefly submerges
    # (bounded by WORM_HOLD, no-worm zone, and _worm_starving checks above).
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wepi'), fb.dyn(0)), offset='w_chk_s')
    fb.op('JFalse', cond=b.call('ent.Entity.isOnSand', 0), offset='w_chk_s')
    fb.op('Bool', dst=ok, value=True)
    fb.op('JAlways', offset='end')
    fb.label('w_chk_s')
    # Post-wsafe rock linger hold so bkcamp does not yank a fleeing unit straight back onto an active worm.
    wsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wsafe'), fb.dyn(0))
    fb.op('JNull', reg=wsv, offset='w_chk2')
    fb.op('SafeCast', dst=q, src=wsv)
    fb.op('Sub', dst=q, a=b.field(st, 'time'), b=q)
    fb.op('JSLt', a=q, b=b.const('f64', 0), offset='w_chk2')
    fb.op('JSGte', a=q, b=b.const('f64', WORM_LINGER_T), offset='w_chk2')
    fb.op('Bool', dst=ok, value=True)
    fb.op('JAlways', offset='end')
    fb.label('w_chk2')
    worms = b.field(st, 'worms')
    fb.op('JNull', reg=worms, offset='end')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    we = fb.reg(cx.t('ent.Entity'))
    b.loop_head('w')
    fb.op('JSGte', a=k, b=b.field(worms, 'length'), offset='end')
    fb.op('Mov', dst=we, src=b.cast(b.call('hl.types.ArrayObj.getDyn', worms, k), 'ent.Sandworm'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=we, offset='w')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', 0, we), b=b.const('f64', WORM_NEAR), offset='w')
    fb.op('Bool', dst=ok, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=ok)
    return fb.build()


def log_worm_kill(cx, helpers, new_ids):
    """Every army a sandworm eats is logged (`weaten`: o owner, a army, fled = s since worm-flee moved it, -1 never):
    the single Army.playDeathWorm call in Sandworm.tryAttack is wrapped (log in a trap, then the original)."""
    fn = cx.fn('ent.Sandworm.tryAttack')
    pdw = cx.fn('ent.Army.playDeathWorm')
    sites = [op for op in fn.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == pdw.findex.value]
    if len(sites) != 1:
        raise ValueError(f'worm-kill log: expected 1 Army.playDeathWorm call in tryAttack, found {len(sites)}')
    ft = cx.code.types[pdw.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=pdw.type.value)
    b = B(fb)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fl = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=fl, src=b.const('f64', -1))
    wf = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfled'), fb.dyn(0))
    fb.op('JNull', reg=wf, offset='nf')
    fb.op('SafeCast', dst=fl, src=wf)
    fb.op('Sub', dst=fl, a=b.field(_state(fb, b, cx), 'time'), b=fl)
    fb.label('nf')
    # the episode it died in (map `wepi`): Moves so far, -1 none; the record ends with it
    nm, wep = fb.reg(cx.t('f64')), fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=nm, src=b.const('f64', -1))
    epi = _global_map(fb, b, cx, 'wepi')
    fb.op('Mov', dst=wep, src=b.call('haxe.ds.ObjectMap.get', epi, fb.dyn(0)))
    fb.op('JNull', reg=wep, offset='ne')
    fb.op('DynGet', dst=nm, obj=wep, field=cx.s('n'))
    b.call('haxe.ds.ObjectMap.remove', epi, fb.dyn(0))
    fb.label('ne')
    own = b.call('ent.Entity.get_owner', 0)
    _log_ev(fb, b, cx, helpers, 'weaten', [('o', fb.get(own, 'kind')), ('a', 0), ('fled', fl), ('moves', nm)])
    fb.label('end')
    fb.end_try(guard)
    res = fb.reg(ft.ret.value)
    fb.op(f'Call{len(ft.args)}', dst=res, fun=pdw.findex.value, **{f'arg{i}': i for i in range(len(ft.args))})
    fb.op('Ret', ret=res)
    w = fb.build()
    sites[0].df['fun'].value = w
    new_ids.add(w)
    return {'worm:kill-log': 1}
