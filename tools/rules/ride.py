"""Worm rides (Fremen thumpers), offensive use (user: Fremen ride to reach farther and to stop
enemy captures in time, thumpers reserved as soon as a ride is planned).

Vanilla (REVERSING "Worm riding"): `addOrder` picks the worm plan (`fillWormAttackSteps`) only for ArmyFight /
ArmySiege orders of >= 4 armies with a thumper, by a priority rule (Raze always, Annex far or owned, Liberate / Pillage
/ sietch strikes never; Defense with an enemy at the structure; our hunts, prio 5, always); the worm plan has no
supply check. `checkRegroupOrder` calls `WormRiding.requestRide` every tick once every waiting army sits at its sync
Worm step, ignores the result and never times out (no thumper left, another ride of ours, combat at the thumper:
the order waits in Regroup for good). Fremen armies were in transit 5 times in 33 matches.

- `wplan` (the two plan calls in addOrder -> wrappers): for a faction with thumpers (hasAccessToRes Thumper) our
  gate decides instead of vanilla, for Military orders on a structure (every siege action: Annex, Liberate, Pillage
  and raids, Raze, sietch / renegade strikes), our contest hunts (map `wcon` set by hunt around its addOrder; a
  chase never rides: a moving prey isn't where the worm lands) and Defense orders: worm when the trip (order armies'
  centroid -> order position) is >= RIDE_MIN and a thumper is free (stock - claims >= 1), any order size; else walk.
  A Pillage of a neutral village always walks (why npil, user: a thumper on militia loot is wasted).
  The last free thumper only for a trip >= RIDE_FAR, a contest or a Defense; shorter trips ride while RIDE_SPARE are
  free (3 at start, none back before 5k hegemony: 3 short early Annex rides spent them all by 6 min).
  A worm plan claims a thumper at once (map `wres` order -> time): it counts against the stock while the order is in
  Waiting .. Regroup, at most RIDE_CLAIM_T, until its ride is granted (the stock drops then) or falls back. The
  order's own gates (sizing, supply budget of the walking legs, threat) decided whether it goes at all; the ride
  only changes how it gets there; after a refused ride plan (map `wbadf`) the faction walks for RIDE_BAD_T (why bad).
  Log `wplan` (worm, why near / stock / bad / spare / chase / grp, d, n, stock, cl, van = vanilla's
  choice). Other factions and order kinds: vanilla's choice.
  The worm plan runs with our completion closure (InstanceClosure over a dynobj {ao, o, d}): a failure runs the
  walk plan for the order with its own completion d (log `wstall` why plan, r = EReason); Success -> d.
  The engine accepts a worm plan only when the flood from the target's landing point (cost <= getMaxTravelDist, in the
  faction grid's costs: sand +0.25, a zone not ours +1, deep desert not ours +3 per unit) reaches sand of our own zones
  and fits one slot per army there (REVERSING "Worm ride thumper slots"); `common._ride_reach` runs the first half
  (two PathGrid.findNearest queries, verdict per target for RIDE_REACH_T in map `wrch`): the plan gate walks (why
  reach) and the supply filters (`_ride_leg` with the target) credit no ride for a target the engine would refuse.
  `_ride_slots` replays the rest of the plan's queries (landing toward the centroid, flood into a private marker buffer,
  thumper point, findPositions for n armies): a refusal InvalidThumperSlots walks (why slots) and sets map `wslot` target -> now:
  `_ride_reach` then refuses the target for RIDE_SLOT_T, so the supply filters stop crediting the ride the gate just refused.
- `wride` (the requestRide call in checkRegroupOrder -> wrapper with the order as an extra argument): Success
  releases the claim (log `wride`: d, stock left) and the order asks no more (map `wdone`: vanilla re-asks every
  tick until the riders land; an army still on its Worm step after RIDE_PICKUP_T walks: landed outside the step's arrival tolerance (vanilla would
  call a second ride: second thumper) or not picked up; log `wstall` why off; within RIDE_LAND_R of the landing point at once: why land). A ride whose foot path (PathGrid.getCost
  from -> to, at least the straight hop) is shorter than RIDE_HOP isn't asked for: the armies walk it (why short, foot). A refusal (log `wreq` why, once per order per 5 s) repeated for
  RIDE_STALL_T (refusals more than RIDE_GAP apart restart the clock) turns the waiting armies' Worm steps into Walk
  steps (vanilla's own fallback for a refused Shuttle step): they walk to the landing point and on (log `wstall`).
- `aimod_ride` tick (every RIDE_CHECK s per faction with thumpers): map `wfree` faction -> now while a thumper is
  free, read like the free Supply Drop's `sdfree`: + RIDE_ZONES military target reach (rules/strat.py), the trip
  supply filter / raid budget / out-of-reach memory judge only the walking legs (common._ride_leg / _ride_free),
  contest arrival times use the ride (hunt.support._late). Log `tstk` (stock, claims) every RIDE_LOG_T s. The same pass
  walks orders still holding Worm steps without a granted ride, past Regroup or RIDE_STUCK_T into Regroup (vanilla
  asks only in Regroup, once every army sits at its sync step: they would wait for good; log `wstall` why engage).
In traps: vanilla's plan / walk on any error."""
from crashlink.core import Opcode, Reg
from crashlink.opcodes import opcodes

from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site, gated
from rules.stage import _virtual, _vidx
from inject import _fun_type

RIDE_CLAIM_T = 180  # s: a worm plan's thumper claim lapses after this (its order still waiting: the stall fallback walks it)
RIDE_PICKUP_T = 15  # s: after a granted ride, an order army still at its Worm step (landed off its landing point, or not picked up) walks the rest
RIDE_LAND_R = 60    # ... at once when it stands within this of the landing point (it rode: every ride of the first match
                    # touched down outside vanilla's arrival tolerance and idled until RIDE_PICKUP_T)
RIDE_BAD_T = 300    # s: after a refused ride plan the faction publishes no free ride (wfree) and plans walks this long
                    # (120 s let 10 refusals through in one match, each followed by a walk dead on supply)
RIDE_STUCK_T = 150  # s: a worm plan still in Regroup this long after its claim without a ride request walks (_engage_walk)
RIDE_HOP = 200      # a requested ride replacing less foot path than this isn't asked for: the armies walk it (Qartiel:
                    # 27 ridden; Mar-rekh: 123 ridden after a 17 s walk to the thumper, slower than walking; ~33 s on foot
                    # vs ~16 s by worm incl. pickup at 200)


def _stock(fb, b, cx, fac):
    """f64 = fac's Thumper stock."""
    return b.call('ent.Faction.getResource', fac, b.const('i32', RIDE_RES))


def _claims(fb, b, cx, fac, t):
    """i32 = fac's live orders holding a thumper claim (map `wres` within RIDE_CLAIM_T, phase <= REGROUP)."""
    n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    u = _uid('wcl')
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset=u + 'd')
    aio = b.field(ctl, 'aiOrders')
    fb.op('JNull', reg=aio, offset=u + 'd')
    ords = b.field(aio, 'orders')
    fb.op('JNull', reg=ords, offset=u + 'd')
    wres = _global_map(fb, b, cx, 'wres')
    k = fb.reg(cx.t('i32'))
    q = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head(u)
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset=u + 'd')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', u)
    rv = b.call('haxe.ds.ObjectMap.get', wres, fb.dyn(o))
    fb.op('JNull', reg=rv, offset=u)
    fb.op('JSGt', a=b.field(o, 'phase'), b=b.const('i32', REGROUP), offset=u)
    fb.op('SafeCast', dst=q, src=rv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', RIDE_CLAIM_T), offset=u)
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset=u)
    fb.label(u + 'd')
    return n


def _otgt(fb, b, cx, o):
    """ent.Entity = o's target when it is a structure (logged), else null."""
    tg = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=tg)
    u = _uid('otg')
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset=u)
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=tt)
    fb.op('JNotEq', a=ix, b=b.const('i32', T_STRUCT), offset=u)
    fb.op('Mov', dst=tg, src=b.call('logic.ai.AIOrder.getTarget', o))
    fb.label(u)
    return tg


def _build_wmark(cx):
    """(Bytes, cell, o, done) -> Bool: the engine's flood filter (f@41185, `validWormCells.set(cell, 1)`, never accepts) on
    a buffer of ours, so `_ride_slots` can re-run the plan's flood without touching the order's own `validWormCells`."""
    fb = FB(cx, [cx.t('haxe.io.Bytes'), cx.t('i32'), cx.t('f64'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    b.call('haxe.io.Bytes.set', 0, 1, b.const('i32', 1))
    r = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=r, value=False)
    fb.op('Ret', ret=r)
    return fb.build()


def _build_wcell(cx):
    """(Bytes, cell, o, done) -> Bool: the thumper-point filter (f@41187): a cell the flood marked."""
    fb = FB(cx, [cx.t('haxe.io.Bytes'), cx.t('i32'), cx.t('f64'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    r = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=r, value=True)
    fb.op('JNotEq', a=b.call('haxe.io.Bytes.get', 0, 1), b=b.const('i32', 0), offset='ok')
    fb.op('Bool', dst=r, value=False)
    fb.label('ok')
    fb.op('Ret', ret=r)
    return fb.build()


def _ride_slots(fb, b, cx, marks, cells, ao, o, fac, ux, uy, n, units, no):
    """Jump to `no` when the engine's worm plan for order o would end InvalidThumperSlots (or find no landing / thumper
    point): the plan's own queries on the faction's PathGrid, in its order (REVERSING "Worm ride thumper slots"):
    landing point (from the order's position toward the armies' centroid (ux, uy), weight 0.2, walk 128, stop 190,
    flag 16), a flood from it within getMaxTravelDist that marks every reached cell (our buffer, filter `marks`),
    thumper point (from the centroid toward the landing, weight 0.4, walk 142, stop 190, only marked cells: `cells`),
    then findPositions(thumper point, WormRiding_Embark_Radius, n armies, 1.5 x the first army's radius, margin 0,
    maxCost 100, flags 1 | 16 | 4096). Any error or missing grid: no verdict (the ride stays planned)."""
    u = _uid('rsl')
    refuse = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=refuse, value=False)
    g = fb.try_()
    pg = b.field(fac, 'pathGrid')
    fb.op('JNull', reg=pg, offset=u + 'e')
    pp = b.call('logic.ai.AIOrder.getPosPoint', o)
    fb.op('JNull', reg=pp, offset=u + 'e')
    wr = b.call('ent.Faction.get_wormRiding', fac)
    fb.op('JNull', reg=wr, offset=u + 'e')
    vc = b.field(ao, 'validWormCells')  # only its length: the buffer to mark is ours
    fb.op('JNull', reg=vc, offset=u + 'e')
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset=u + 'e')
    fn = cx.fn('world.PathGrid.findNearest')
    pt_t = cx.code.types[fn.type.value].definition.ret.value
    f64 = cx.t('f64')
    # the order's position and the armies' centroid as fresh points (the engine copies them too)
    pos, start = fb.reg(pt_t), fb.reg(pt_t)
    fb.op('New', dst=pos)
    fb.op('SetField', obj=pos, field=cx.field(pt_t, 'x'), src=b.field(pp, 'x'))
    fb.op('SetField', obj=pos, field=cx.field(pt_t, 'y'), src=b.field(pp, 'y'))
    fb.op('New', dst=start)
    fb.op('SetField', obj=start, field=cx.field(pt_t, 'x'), src=ux)
    fb.op('SetField', obj=start, field=cx.field(pt_t, 'y'), src=uy)
    q1 = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=q1)
    b.put(q1, 'from', pos)
    b.put(q1, 'to', start)
    b.put(q1, 'toWeight', b.const('f64', 0.2))
    b.put(q1, 'walkCollision', b.const('i32', 128))
    b.put(q1, 'stopCollision', b.const('i32', 158 | 32))
    b.put(q1, 'gameFlags', b.const('i32', 16))
    land = b.call('world.PathGrid.findNearest', pg, fb.dyn(q1))
    fb.op('JNull', reg=land, offset=u + 'x')  # no landing point: the plan fails
    # the flood: every cell reached within the worm range is marked, none accepted
    buf = b.call('haxe.io.$Bytes.alloc', b.field(vc, 'length'))
    clo_t = _fun_type(cx.code, [cx.t('i32'), f64, f64], cx.t('bool'))
    clo = fb.reg(clo_t)
    fb.op('InstanceClosure', dst=clo, fun=marks, obj=buf)
    q2 = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=q2)
    b.put(q2, 'from', land)
    b.put(q2, 'walkCollision', b.const('i32', 222 | 32))
    b.put(q2, 'maxCost', b.call('logic.faction.WormRiding.getMaxTravelDist', wr))
    b.put(q2, 'filter', clo)
    # the engine floods on the WORLD's PathGrid (AIOrders.worldFindNearest: `get_game().world.pathGrid`), not the faction's:
    # its cell costs carry no sand / outside-territory surcharge, so the flood (maxCost = getMaxTravelDist) runs ~2-4 x farther
    # and the marked cell nearest the armies lies on its far rim, off our land. The replay flooded the faction's grid (the
    # REVERSING text said so), marked a smaller area, put the thumper point deep on our side and passed Rab-mur's slots that
    # the engine refused (InvalidThumperSlots x3, choamcouncil 233212). The two other queries use the faction's grid (`findNearest`)
    gmw = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gmw, **{'global': cx.global_of('$Game')})
    wpg = b.field(b.field(b.field(gmw, 'inst'), 'world'), 'pathGrid')
    fb.op('JNull', reg=wpg, offset=u + 'e')  # no verdict
    b.call('world.PathGrid.findNearest', wpg, fb.dyn(q2))
    # the thumper point: the marked cell nearest the armies
    clo2 = fb.reg(clo_t)
    fb.op('InstanceClosure', dst=clo2, fun=cells, obj=buf)
    q3 = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=q3)
    b.put(q3, 'from', start)
    b.put(q3, 'to', land)
    b.put(q3, 'toWeight', b.const('f64', 0.4))
    b.put(q3, 'walkCollision', b.const('i32', 158 ^ 16))
    b.put(q3, 'stopCollision', b.const('i32', 158 | 32))
    b.put(q3, 'filter', clo2)
    thumper = b.call('world.PathGrid.findNearest', pg, fb.dyn(q3))
    fb.op('JNull', reg=thumper, offset=u + 'x')
    # the slots: n cells of our own sand within the embark radius of it
    a0 = b.cast(b.call('hl.types.ArrayObj.getDyn', units, b.const('i32', 0)), 'ent.Unit')
    fb.op('JNull', reg=a0, offset=u + 'e')
    a0e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=a0e, src=a0)
    space = fb.reg(f64)
    fb.op('Mul', dst=space, a=b.call('ent.Entity.get_radius', a0e), b=b.const('f64', RIDE_SLOT_SPACE))
    slots = b.call('world.PathGrid.findPositions', pg, thumper, fb.dyn(b.const('f64', RIDE_EMBARK_R)), n, space,
                   b.const('f64', 0), b.const('f64', RIDE_SLOT_COST), b.const('i32', 1 | 16 | 4096))
    fb.op('JNotNull', reg=slots, offset=u + 'e')
    fb.label(u + 'x')
    fb.op('Bool', dst=refuse, value=True)
    fb.label(u + 'e')
    fb.end_try(g)
    fb.op('JTrue', cond=refuse, offset=no)


def _build_decide(cx, helpers, marks, cells):
    """aimod_wplan(aiOrders, o, van) -> Bool: worm plan for o (see module doc); van = vanilla's choice."""
    fb = FB(cx, [cx.t('logic.ai.AIOrders'), cx.t('logic.ai.AIOrder'), cx.t('bool')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=res, src=2)
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    fac = b.call('logic.ai.AIModule.get_aiOwner', 0)
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JFalse', cond=b.call('ent.Faction.hasAccessToRes', fac, b.const('i32', RIDE_RES)), offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    why = fb.reg(cx.t('String'))
    d, q, cx_, cy_ = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=d, src=b.const('f64', 0))
    n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    stk = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=stk, src=b.const('f64', 0))
    cl = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cl, src=b.const('i32', 0))
    ix = fb.reg(cx.t('i32'))
    # contest flag (hunt): read once, cleared here too (a trap in hunt's addOrder must not leave it set)
    wcon = _global_map(fb, b, cx, 'wcon')
    wc = b.call('haxe.ds.ObjectMap.get', wcon, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', wcon, fb.dyn(fac))
    fb.op('EnumIndex', dst=ix, value=b.field(1, 'type'))
    fb.op('JEq', a=ix, b=b.const('i32', DEFENSE), offset='go')
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset='end')  # other kinds: vanilla (never ArmyFight / ArmySiege)
    tt = b.field(1, 'targetType')
    fb.op('JNull', reg=tt, offset='end')
    fb.op('EnumIndex', dst=ix, value=tt)
    fb.op('JNotEq', a=ix, b=b.const('i32', T_STRUCT), offset='nst')
    # a Pillage of a neutral village walks (user: a thumper spent on loot from a militia village is wasted; rides are
    # for reach against enemies and contests)
    fb.op('Mov', dst=why, src=fb.string('npil'))
    psa = b.cast(fb.get(1, 'siegeAction'), 'String')
    fb.op('JNull', reg=psa, offset='go')
    # a Raze of a main base walks (the base-kill campaign gathers it 250-330 out: match 36, Fremen's 18-army ride Raze
    # arrived strung out, the first armies fought at raw 0.03 and the retreat cancelled it while winning 5.6 : 1)
    fb.op('JNotEq', a=b.call('String.__compare', psa, fb.dyn(fb.string('Raze'))), b=b.const('i32', 0), offset='nrz')
    fb.op('Mov', dst=why, src=fb.string('raze'))
    rst = b.as_a(b.call('logic.ai.AIOrder.getTarget', 1), 'ent.Structure', 'go')
    # any main base (a second one, Corrino's, is no village): the engine's own flag, not get_mainBase(owner)
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', rst), offset='walk')
    fb.op('JAlways', offset='go')
    fb.label('nrz')
    fb.op('Mov', dst=why, src=fb.string('npil'))
    fb.op('JNotEq', a=b.call('String.__compare', psa, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset='go')
    pst = b.as_a(b.call('logic.ai.AIOrder.getTarget', 1), 'ent.Structure', 'go')
    pse = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=pse, src=pst)
    fb.op('JNull', reg=b.call('ent.Entity.get_owner', pse), offset='walk')
    fb.op('JAlways', offset='go')
    fb.label('nst')
    fb.op('Mov', dst=why, src=fb.string('grp'))
    fb.op('JNotEq', a=ix, b=b.const('i32', T_GROUP), offset='walk')
    fb.op('Mov', dst=why, src=fb.string('chase'))
    fb.op('JNull', reg=wc, offset='walk')  # a chase (or a vanilla group fight): walk
    fb.label('go')
    # trip: the order armies' centroid -> the order's position (a structure, or the attackers' group centroid)
    units = b.field(1, 'units')
    fb.op('JNull', reg=units, offset='end')
    fb.op('Mov', dst=cx_, src=b.const('f64', 0))
    fb.op('Mov', dst=cy_, src=b.const('f64', 0))
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('cu')
    fb.op('JSGte', a=i, b=b.field(units, 'length'), offset='cud')
    u = b.cast(b.call('hl.types.ArrayObj.getDyn', units, i), 'ent.Unit')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=u, offset='cu')
    fb.op('Add', dst=cx_, a=cx_, b=b.field(u, 'posx'))
    fb.op('Add', dst=cy_, a=cy_, b=b.field(u, 'posy'))
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='cu')
    fb.label('cud')
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='end')
    fb.op('ToSFloat', dst=q, src=n)
    fb.op('SDiv', dst=cx_, a=cx_, b=q)
    fb.op('SDiv', dst=cy_, a=cy_, b=q)
    pp = b.call('logic.ai.AIOrder.getPosPoint', 1)
    fb.op('JNull', reg=pp, offset='end')
    fb.op('Sub', dst=d, a=b.field(pp, 'x'), b=cx_)
    fb.op('Sub', dst=q, a=b.field(pp, 'y'), b=cy_)
    fb.op('Mul', dst=d, a=d, b=d)
    fb.op('Mul', dst=q, a=q, b=q)
    fb.op('Add', dst=d, a=d, b=q)
    fb.op('Mov', dst=d, src=b.call('hxd.$Math.sqrt', d))
    fb.op('Mov', dst=stk, src=_stock(fb, b, cx, fac))
    fb.op('Mov', dst=cl, src=_claims(fb, b, cx, fac, t))
    fb.op('Mov', dst=why, src=fb.string('near'))
    fb.op('JSLt', a=d, b=b.const('f64', RIDE_MIN), offset='walk')
    # a thumper free: stock minus the thumpers other worm plans have claimed
    fb.op('Mov', dst=why, src=fb.string('stock'))
    fb.op('ToSFloat', dst=q, src=cl)
    fb.op('Sub', dst=q, a=stk, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', 1), offset='walk')
    # a ride plan refused within RIDE_BAD_T (map `wbadf`): walk (the refusal depends on where the armies gather; Fremen
    # kept planning worms after refusals: 11 InvalidThumperSlots, 8 Annexes dead at launch, match 2026-10-24 02:10)
    fb.op('Mov', dst=why, src=fb.string('bad'))
    wbf = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wbadf'), fb.dyn(fac))
    fb.op('JNull', reg=wbf, offset='wbok')
    wbq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=wbq, src=wbf)
    fb.op('Sub', dst=wbq, a=t, b=wbq)
    fb.op('JSLt', a=wbq, b=b.const('f64', RIDE_BAD_T), offset='walk')
    fb.label('wbok')
    # the engine's thumper slots exist only on sand of our own zones within the worm range of the target (REVERSING
    # "Worm ride thumper slots"): a structure target the flood from it can't reach our land from walks (common._ride_reach;
    # the same verdict the supply filters read). Group targets (contests, chases) have no structure: no verdict.
    fb.op('Mov', dst=why, src=fb.string('reach'))
    _ride_reach(fb, b, cx, fac, _otgt(fb, b, cx, 1), 'walk')
    # the engine's thumper slots for these armies (n cells of our sand around the thumper point): a ride the plan would
    # refuse InvalidThumperSlots walks from the start (the order's own gates priced the walk, not a refused ride)
    fb.op('Mov', dst=why, src=fb.string('slots'))
    _ride_slots(fb, b, cx, marks, cells, 0, 1, fac, cx_, cy_, n, units, 'noslot')
    fb.op('Mov', dst=why, src=fb.string('stock'))
    # the last free thumper only for reach or time (thumpers don't come back before 5k hegemony: 3 short early
    # Annex rides spent the whole stock by 6 min): a far trip (>= RIDE_FAR), a contest or a Defense; a shorter
    # trip rides only while RIDE_SPARE are free
    fb.op('JSGte', a=d, b=b.const('f64', RIDE_FAR), offset='ride')
    fb.op('JNotNull', reg=wc, offset='ride')
    fb.op('EnumIndex', dst=ix, value=b.field(1, 'type'))
    fb.op('JEq', a=ix, b=b.const('i32', DEFENSE), offset='ride')
    fb.op('Mov', dst=why, src=fb.string('spare'))
    fb.op('JSLt', a=q, b=b.const('f64', RIDE_SPARE), offset='walk')
    fb.label('ride')
    fb.op('Bool', dst=res, value=True)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'wres'), fb.dyn(1), fb.dyn(t))  # claimed now
    fb.op('Mov', dst=why, src=fb.string('ride'))
    fb.op('JAlways', offset='log')
    # a slot refusal: the supply filters (common._ride_reach reads map `wslot`) credit no ride to this target for RIDE_SLOT_T
    fb.label('noslot')
    wst = _otgt(fb, b, cx, 1)
    fb.op('JNull', reg=wst, offset='walk')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'wslot'), fb.dyn(wst), fb.dyn(t))
    fb.label('walk')
    fb.op('Bool', dst=res, value=False)
    fb.label('log')
    _log_ev(fb, b, cx, helpers, 'wplan', [('f', fb.get(fac, 'kind')), ('worm', res), ('why', why),
                                          ('tgt', _otgt(fb, b, cx, 1)), ('act', fb.get(1, 'action')),
                                          ('sa', fb.get(1, 'siegeAction')), ('d', d), ('n', n), ('stock', stk),
                                          ('cl', cl), ('van', 2)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_wplan(cx, helpers, new_ids):
    """Redirect addOrder's fillWormAttackSteps / fillAttackSteps calls (one each) through the gate (module doc)."""
    add = cx.fn('logic.ai.AIOrders.addOrder')
    worm = cx.fn('logic.ai.AIOrders.fillWormAttackSteps')
    walk = cx.fn('logic.ai.AIOrders.fillAttackSteps')
    marks, cells = _build_wmark(cx), _build_wcell(cx)
    new_ids.update((marks, cells))
    decide = _build_decide(cx, helpers, marks, cells)
    new_ids.add(decide)
    # the worm plan's completion: any failure (no thumper / rally point or slots: vanilla falls back to walking only on
    # InvalidThumperSlots, else the order is cancelled in Waiting: Fremen's Annex of Alno died 7 times, Defenses were
    # re-created every few s) -> the walk plan with the order's own completion; Success -> that completion
    done_t = [a.value for a in cx.code.types[worm.type.value].definition.args][2]
    er_t = cx.code.types[done_t].definition.args[0].value
    ctx_t = cx.t('dynobj')
    # the walk plan's completion (diagnostic): a failure logs `wfail` (f, tgt, r = EReason) and calls the order's own
    # completion. fillAttackSteps fails with InvalidRallyPoint / InvalidRallySlots (one slot per army near the rally
    # point) / Invalid / InsufficientSupply; Fremen's campaign Razes died in Waiting within 1 s unexplained (match 31)
    fb = FB(cx, [ctx_t, er_t], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    d = fb.reg(done_t)
    fb.op('DynGet', dst=d, obj=0, field=cx.s('d'))
    g = fb.try_()
    ix = fb.reg(cx.t('i32'))
    fb.op('JNull', reg=1, offset='wl_no')
    fb.op('EnumIndex', dst=ix, value=1)
    fb.op('JEq', a=ix, b=b.const('i32', 1), offset='wl_no')
    ao = fb.reg(cx.t('logic.ai.AIOrders'))
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('DynGet', dst=ao, obj=0, field=cx.s('ao'))
    fb.op('DynGet', dst=o, obj=0, field=cx.s('o'))
    fb.op('JNull', reg=ao, offset='wl_no')
    fb.op('JNull', reg=o, offset='wl_no')
    fac = b.call('logic.ai.AIModule.get_aiOwner', ao)
    # the order's armies: n, the lowest supply share (min%) and the farthest from the target (far): vanilla prices the
    # lowest-supply army's own path (match 33: Fremen's 10-army Raze InsufficientSupply with every army at full supply)
    wn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=wn, src=b.const('i32', 0))
    wmin, wfar, wq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    wlo = fb.reg(cx.t('ent.Entity'))  # that army (its priced cost / cap, maps `vsq` / `vsk`, rules/vsup.py)
    fb.op('Null', dst=wlo)
    wsup = fb.reg(cx.t('f64'))  # the lowest absolute supply (what vanilla's check prices: cost > SD_VAN_K x it)
    fb.op('Mov', dst=wsup, src=b.const('f64', 99999))
    fb.op('Mov', dst=wmin, src=b.const('f64', 9))
    fb.op('Mov', dst=wfar, src=b.const('f64', 0))
    wtg = b.cast(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Entity')
    wu = b.field(o, 'units')
    fb.op('JNull', reg=wu, offset='wu_d')
    wk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=wk, src=b.const('i32', 0))
    b.loop_head('wu')
    fb.op('JSGte', a=wk, b=b.field(wu, 'length'), offset='wu_d')
    wa = b.cast(b.call('hl.types.ArrayObj.getDyn', wu, wk), 'ent.Army')
    fb.op('Incr', dst=wk)
    fb.op('JNull', reg=wa, offset='wu')
    fb.op('Incr', dst=wn)
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', wa), b=b.const('f64', 0), offset='wu_s')
    fb.op('Mov', dst=wq, src=b.call('ent.Army.get_supply', wa))
    fb.op('JSGte', a=wq, b=wsup, offset='wu_sp')
    fb.op('Mov', dst=wsup, src=wq)
    fb.op('Mov', dst=wlo, src=wa)
    fb.label('wu_sp')
    fb.op('SDiv', dst=wq, a=b.call('ent.Army.get_supply', wa), b=b.call('ent.Army.get_maxSupply', wa))
    fb.op('JSGte', a=wq, b=wmin, offset='wu_s')
    fb.op('Mov', dst=wmin, src=wq)
    fb.label('wu_s')
    fb.op('JNull', reg=wtg, offset='wu')
    wae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=wae, src=wa)
    fb.op('Mov', dst=wq, src=b.call('ent.Entity.getDistTo', wae, wtg))
    fb.op('JSLte', a=wq, b=wfar, offset='wu')
    fb.op('Mov', dst=wfar, src=wq)
    fb.op('JAlways', offset='wu')
    fb.label('wu_d')
    wld = fb.reg(cx.t('f64'))  # the target's distance to our land: the part of the trip vanilla prices as hostile
    fb.op('Mov', dst=wld, src=b.const('f64', 0))
    fb.op('JNull', reg=wtg, offset='wld_n')
    fb.op('Call2', dst=wld, fun=helpers['land'], arg0=fac, arg1=wtg)
    fb.label('wld_n')
    wcst, wcap = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=wcst, src=b.const('f64', 0))
    fb.op('Mov', dst=wcap, src=b.const('f64', 0))
    fb.op('JNull', reg=wlo, offset='wc_n')
    wcv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'vsq'), fb.dyn(wlo))
    fb.op('JNull', reg=wcv, offset='wc_n')
    fb.op('SafeCast', dst=wcst, src=wcv)
    wcv2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'vsk'), fb.dyn(wlo))
    fb.op('JNull', reg=wcv2, offset='wc_n')
    fb.op('SafeCast', dst=wcap, src=wcv2)
    fb.label('wc_n')
    _log_ev(fb, b, cx, helpers, 'wfail', [('f', fb.get(fac, 'kind')), ('tgt', _otgt(fb, b, cx, o)), ('r', 1),
                                          ('n', fb.dyn(wn)), ('min%', wmin), ('far', wfar), ('sup', wsup),
                                          ('cst', wcst), ('cap', wcap), ('ld', wld), ('oid', fb.get(o, '__uid')),
                                          ('sa', b.cast(fb.get(o, 'siegeAction'), 'String'))])
    fb.label('wl_no')
    fb.end_try(g)
    fb.op('JNull', reg=d, offset='out')
    fb.op('CallClosure', dst=void, fun=d, args=[1])
    fb.label('out')
    fb.op('Ret', ret=void)
    wlog = fb.build()
    new_ids.add(wlog)
    fb = FB(cx, [ctx_t, er_t], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    d = fb.reg(done_t)
    fb.op('DynGet', dst=d, obj=0, field=cx.s('d'))
    ix = fb.reg(cx.t('i32'))
    fb.op('JNull', reg=1, offset='pass')
    fb.op('EnumIndex', dst=ix, value=1)
    fb.op('JEq', a=ix, b=b.const('i32', 1), offset='pass')  # EReason Success
    fell = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fell, value=False)
    g = fb.try_()
    ao = fb.reg(cx.t('logic.ai.AIOrders'))
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('DynGet', dst=ao, obj=0, field=cx.s('ao'))
    fb.op('DynGet', dst=o, obj=0, field=cx.s('o'))
    fb.op('JNull', reg=ao, offset='fb_no')
    fb.op('JNull', reg=o, offset='fb_no')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'wres'), fb.dyn(o))  # no ride: the claim ends
    fac = b.call('logic.ai.AIModule.get_aiOwner', ao)
    _log_ev(fb, b, cx, helpers, 'wstall', [('f', fb.get(fac, 'kind')), ('tgt', _otgt(fb, b, cx, o)), ('why', 'plan'),
                                           ('r', 1)])
    # remember the target (map `wbad` target -> now): a ride there can't be planned from where our armies gather, the
    # supply waiver for a free thumper (common._unreach) no longer applies to it (Fremen's Annex of Ashfir across the
    # desert: InvalidThumperSlots, the walk failed the supply check, match 2026-10-04 22:0x)
    wbt = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Entity', 'wb_no')
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'wbad', fac), fb.dyn(wbt),
           fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.label('wb_no')
    # and the faction (map `wbadf` -> now): no free ride is published for RIDE_BAD_T (the refusal depends on where our
    # armies gather, not on the target: 15 InvalidThumperSlots in one match, each a far launch dead in 1 s)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'wbadf'), fb.dyn(fac),
           fb.dyn(b.field(_state(fb, b, cx), 'time')))
    # and no ride is predicted from this second on: the supply filters (common._ride_leg) read `wfree` and kept
    # discounting the ride up to RIDE_CHECK + RIDE_FRESH s after the refusal, so Fremen launched armies the walk plan
    # (why bad) then priced as a plain walk: InsufficientSupply in Waiting (30 of ~83 siege cancels, 2026-12-17 matches)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'wfree'), fb.dyn(fac))
    wlc = fb.reg(done_t)
    fb.op('InstanceClosure', dst=wlc, fun=wlog, obj=0)  # same ctx {ao, o, d}
    r2 = fb.reg(cx.code.types[walk.type.value].definition.ret.value)
    fb.op('Call3', dst=r2, fun=walk.findex.value, arg0=ao, arg1=o, arg2=wlc)
    fb.op('Bool', dst=fell, value=True)
    fb.label('fb_no')
    fb.end_try(g)
    fb.op('JTrue', cond=fell, offset='out')  # the walk plan completes the order through d
    fb.label('pass')
    fb.op('JNull', reg=d, offset='out')
    fb.op('CallClosure', dst=void, fun=d, args=[1])
    fb.label('out')
    fb.op('Ret', ret=void)
    wdone = fb.build()
    new_ids.add(wdone)
    wrappers = {}
    for orig, van in ((worm, True), (walk, False)):
        ft = cx.code.types[orig.type.value].definition
        args = [a.value for a in ft.args]
        fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
        b = B(fb)
        out = fb.reg(ft.ret.value)
        fb.op('Null', dst=out)
        clo = fb.reg(done_t)
        fb.op('Null', dst=clo)
        via_worm = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=via_worm, value=False)
        g = fb.try_()  # our plan choice and closures; an error (clo stays null) runs vanilla's own call
        vb = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=vb, value=van)
        w = fb.reg(cx.t('bool'))
        fb.op('Call3', dst=w, fun=decide, arg0=0, arg1=1, arg2=vb)  # traps inside: vanilla's choice on any error
        fb.op('JFalse', cond=w, offset='walk')
        ctx = fb.reg(ctx_t)
        fb.op('New', dst=ctx)
        for k, r in (('ao', 0), ('o', 1), ('d', 2)):
            fb.op('DynSet', obj=ctx, field=cx.s(k), src=fb.dyn(r))
        fb.op('InstanceClosure', dst=clo, fun=wdone, obj=ctx)  # failure -> walk plan (above)
        fb.op('Bool', dst=via_worm, value=True)
        fb.op('JAlways', offset='built')
        fb.label('walk')
        wctx = fb.reg(ctx_t)
        fb.op('New', dst=wctx)
        for k, r in (('ao', 0), ('o', 1), ('d', 2)):
            fb.op('DynSet', obj=wctx, field=cx.s(k), src=fb.dyn(r))
        fb.op('InstanceClosure', dst=clo, fun=wlog, obj=wctx)  # failure reason logged (wlog above)
        fb.label('built')
        fb.end_try(g)
        fb.op('JNull', reg=clo, offset='vanilla')
        fb.op('JFalse', cond=via_worm, offset='dowalk')
        r1 = fb.reg(cx.code.types[worm.type.value].definition.ret.value)
        fb.op('Call3', dst=r1, fun=worm.findex.value, arg0=0, arg1=1, arg2=clo)
        if van:
            fb.op('Mov', dst=out, src=r1)
        fb.op('Ret', ret=out)
        fb.label('dowalk')
        r2 = fb.reg(cx.code.types[walk.type.value].definition.ret.value)
        fb.op('Call3', dst=r2, fun=walk.findex.value, arg0=0, arg1=1, arg2=clo)
        if not van:
            fb.op('Mov', dst=out, src=r2)
        fb.op('Ret', ret=out)  # addOrder never reads the coroutine instance
        fb.label('vanilla')
        rv = fb.reg(ft.ret.value)
        fb.op('Call3', dst=rv, fun=orig.findex.value, arg0=0, arg1=1, arg2=2)
        if van:
            fb.op('Mov', dst=out, src=rv)
        fb.op('Ret', ret=out)
        wrappers[orig.findex.value] = fb.build()
        new_ids.add(wrappers[orig.findex.value])
    n = 0
    for fid, w in wrappers.items():
        sites = [op for op in add.ops if op.op.startswith('Call') and op.df.get('fun') is not None
                 and op.df['fun'].value == fid]
        if len(sites) != 1:
            raise ValueError(f'wplan: expected 1 call of f{fid} in addOrder, found {len(sites)}')
        gate_site(cx, sites[0], w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
        n += 1
    return {'wplan': n}


def build_wride(cx, helpers, new_ids):
    """The requestRide call in checkRegroupOrder -> wrapper(wormRiding, from, to, checkPath, order) (module doc)."""
    reg_fn = cx.fn('logic.ai.AIOrders.checkRegroupOrder')
    rr = cx.fn('logic.faction.WormRiding.requestRide')
    order_t = cx.t('logic.ai.AIOrder')
    if reg_fn.regs[1].value != order_t:
        raise ValueError('wride: checkRegroupOrder arg 1 is not the AIOrder')
    if any(op.df.get('dst') is not None and op.df['dst'].value == 1 for op in reg_fn.ops):
        raise ValueError('wride: checkRegroupOrder overwrites its order register')
    sites = [k for k, op in enumerate(reg_fn.ops) if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == rr.findex.value]
    if len(sites) != 1 or reg_fn.ops[sites[0]].op != 'Call4':
        raise ValueError(f'wride: expected 1 Call4 requestRide in checkRegroupOrder, found {len(sites)}')
    ft = cx.code.types[rr.type.value].definition
    rargs = [a.value for a in ft.args]
    ret_t = ft.ret.value
    path_t = _virtual(cx, 'logic.ai.AIOrders.checkRegroupOrder', ['current', 'steps'])
    step_t = _virtual(cx, 'logic.ai.AIOrders.checkRegroupOrder', ['from', 'mode', 'sync', 'to'])
    cur_i, cur_t = _vidx(cx, path_t, 'current')
    steps_i, steps_t = _vidx(cx, path_t, 'steps')
    mode_i, mode_t = _vidx(cx, step_t, 'mode')
    to_i, pt_t = _vidx(cx, step_t, 'to')
    x_i, x_t = _vidx(cx, pt_t, 'x')
    y_i, y_t = _vidx(cx, pt_t, 'y')
    names = [c.name.resolve(cx.code) for c in cx.code.types[mode_t].definition.constructs]
    if names[:3] != ['Walk', 'Shuttle', 'Worm']:
        raise ValueError(f'wride: AITransportMode {names}')

    fb = FB(cx, rargs + [order_t], ret_t)
    b = B(fb)
    o = len(rargs)
    res = fb.reg(ret_t)
    fb.op('Null', dst=res)
    walk = fb.reg(mode_t)
    fb.op('MakeEnum', dst=walk, construct=0, args=[])
    path, step = fb.reg(path_t), fb.reg(step_t)
    steps = fb.reg(steps_t)
    ci = fb.reg(cur_t)
    cur = fb.reg(cx.t('i32'))
    mode = fb.reg(mode_t)
    nf = fb.reg(cx.t('i32'))
    ix = fb.reg(cx.t('i32'))
    pto = fb.reg(pt_t)
    px, py = fb.reg(x_t), fb.reg(y_t)
    lx, ly = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))

    def flip(tag, landed=False):
        """Every order army not in transit whose current step is a Worm step gets a Walk step (vanilla's fallback for
        a refused Shuttle step: its Walk branch moves it to the landing point, then on to its attack slot). nf = count.
        landed=True: only armies within RIDE_LAND_R of that step's landing point (they rode and touched down outside
        vanilla's arrival tolerance: the step would never complete)."""
        fb.op('Mov', dst=nf, src=b.const('i32', 0))
        ups = b.field(o, 'unitPaths')
        fb.op('JNull', reg=ups, offset=tag + 'd')
        units = b.field(o, 'units')
        fb.op('JNull', reg=units, offset=tag + 'd')
        i = fb.reg(cx.t('i32'))
        a = _army_loop(fb, b, units, b.field(units, 'length'), i, tag, tag + 'd')  # riders (in transit) are skipped
        pv = b.call('haxe.ds.ObjectMap.get', ups, fb.dyn(a))
        fb.op('JNull', reg=pv, offset=tag)
        fb.op('ToVirtual', dst=path, src=pv)
        fb.op('Field', dst=steps, obj=path, field=steps_i)
        fb.op('JNull', reg=steps, offset=tag)
        fb.op('Field', dst=ci, obj=path, field=cur_i)
        fb.op('Mov', dst=cur, src=ci)
        fb.op('JSGte', a=cur, b=b.field(steps, 'length'), offset=tag)
        sv = b.call('hl.types.ArrayObj.getDyn', steps, cur)
        fb.op('JNull', reg=sv, offset=tag)
        fb.op('ToVirtual', dst=step, src=sv)
        fb.op('Field', dst=mode, obj=step, field=mode_i)
        fb.op('JNull', reg=mode, offset=tag)
        fb.op('EnumIndex', dst=ix, value=mode)
        fb.op('JNotEq', a=ix, b=b.const('i32', 2), offset=tag)
        if landed:
            fb.op('Field', dst=pto, obj=step, field=to_i)
            fb.op('JNull', reg=pto, offset=tag)
            fb.op('Field', dst=px, obj=pto, field=x_i)
            fb.op('Field', dst=py, obj=pto, field=y_i)
            fb.op('Sub', dst=lx, a=b.field(a, 'posx'), b=px)
            fb.op('Sub', dst=ly, a=b.field(a, 'posy'), b=py)
            fb.op('Mul', dst=lx, a=lx, b=lx)
            fb.op('Mul', dst=ly, a=ly, b=ly)
            fb.op('Add', dst=lx, a=lx, b=ly)
            fb.op('JSGt', a=lx, b=b.const('f64', RIDE_LAND_R * RIDE_LAND_R), offset=tag)
        fb.op('SetField', obj=step, field=mode_i, src=walk)
        fb.op('Incr', dst=nf)
        fb.op('JAlways', offset=tag)
        fb.label(tag + 'd')

    # this order's ride was already granted (map `wdone` order -> time): vanilla re-asks every tick until the riders
    # land (they count as not arrived); no second thumper for it. After RIDE_PICKUP_T an army still waiting at its
    # Worm step (landed outside the step's arrival tolerance: vanilla would ask a second ride; or not picked up) walks
    # A ride of less than RIDE_HOP (the worm plan's thumper point lies next to its landing point when no sand is
    # near the armies: Fremen rode 27 to Qartiel) costs a thumper for nothing: the armies walk it (flag `short`)
    skip, late, short = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip, value=False)
    fb.op('Bool', dst=late, value=False)
    fb.op('Bool', dst=short, value=False)
    hd, hq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hd, src=b.const('f64', 0))
    g0 = fb.try_()
    fb.op('JNull', reg=o, offset='pre')
    dv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wdone'), fb.dyn(o))
    fb.op('JNull', reg=dv, offset='hop')
    fb.op('Bool', dst=skip, value=True)
    dq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=dq, src=dv)
    fb.op('Sub', dst=dq, a=b.field(_state(fb, b, cx), 'time'), b=dq)
    fb.op('JSLt', a=dq, b=b.const('f64', RIDE_PICKUP_T), offset='pre')
    fb.op('Bool', dst=late, value=True)
    fb.op('JAlways', offset='pre')
    fb.label('hop')
    fb.op('JNull', reg=1, offset='pre')
    fb.op('JNull', reg=2, offset='pre')
    h4 = [fb.reg(cx.t('f64')) for _ in range(4)]
    for dst, src, k in ((h4[0], 1, 'x'), (h4[1], 1, 'y'), (h4[2], 2, 'x'), (h4[3], 2, 'y')):
        fb.op('DynGet', dst=dst, obj=src, field=cx.s(k))
    fb.op('Sub', dst=hd, a=h4[2], b=h4[0])
    fb.op('Sub', dst=hq, a=h4[3], b=h4[1])
    fb.op('Mul', dst=hd, a=hd, b=hd)
    fb.op('Mul', dst=hq, a=hq, b=hq)
    fb.op('Add', dst=hd, a=hd, b=hq)
    fb.op('Mov', dst=hd, src=b.call('hxd.$Math.sqrt', hd))
    fb.op('Mov', dst=hq, src=hd)
    fb.op('JSLt', a=hd, b=b.const('f64', RIDE_HOP), offset='hshort')
    # the foot path the ride replaces (user: judge the walk saved, not the worm's trip; Fremen walked 17 s to the
    # thumper and rode 123 to Mar-rekh: 41 s against ~35 s on foot): PathGrid.getCost(from, to) (A*, default ground
    # mask, synchronous without a callback), at least the straight hop; once per order (map `whop` order -> 1 ok)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'whop'), fb.dyn(o)), offset='pre')
    pg = b.call('logic.ai.AIOrders.get_pathGrid', b.field(o, 'orders'))
    fb.op('JNull', reg=pg, offset='pre')
    gct = cx.fn('world.PathGrid.getCost')
    gca = [x.value for x in cx.code.types[gct.type.value].definition.args]
    pa, pb_ = fb.reg(gca[1]), fb.reg(gca[2])
    for p_, xr, yr in ((pa, h4[0], h4[1]), (pb_, h4[2], h4[3])):
        fb.op('New', dst=p_)
        fb.op('SetField', obj=p_, field=cx.field(gca[1], 'x'), src=xr)
        fb.op('SetField', obj=p_, field=cx.field(gca[1], 'y'), src=yr)
    nulls = []
    for tix in gca[3:]:
        r_ = fb.reg(tix)
        fb.op('Null', dst=r_)
        nulls.append(r_)
    fc = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=fc, fun=gct.findex.value, args=[pg, pa, pb_] + nulls)
    fb.op('Mov', dst=hq, src=fc)
    fb.op('JSGte', a=hq, b=hd, offset='hfoot')
    fb.op('Mov', dst=hq, src=hd)
    fb.label('hfoot')
    fb.op('JSLt', a=hq, b=b.const('f64', RIDE_HOP), offset='hshort')  # an unreachable hop (infinite cost) rides
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'whop'), fb.dyn(o), fb.dyn(fc))
    fb.op('JAlways', offset='pre')
    fb.label('hshort')
    fb.op('Bool', dst=short, value=True)
    fb.label('pre')
    fb.end_try(g0)
    fb.op('JTrue', cond=short, offset='shortp')
    fb.op('JFalse', cond=skip, offset='ask')
    g1 = fb.try_()
    ofac = b.field(b.field(b.field(o, 'orders'), 'controller'), 'owner')
    fb.op('JTrue', cond=late, offset='lfall')
    # riders that touched down within RIDE_LAND_R of the landing point: walk the rest now
    flip('ll', landed=True)
    fb.op('JSLte', a=nf, b=b.const('i32', 0), offset='lfn')
    _log_ev(fb, b, cx, helpers, 'wstall', [('f', fb.get(ofac, 'kind')), ('tgt', _otgt(fb, b, cx, o)), ('why', 'land'),
                                           ('n', nf)])
    fb.op('JAlways', offset='lfn')
    fb.label('lfall')
    flip('lf')
    fb.op('JSLte', a=nf, b=b.const('i32', 0), offset='lfn')
    _log_ev(fb, b, cx, helpers, 'wstall', [('f', fb.get(ofac, 'kind')), ('tgt', _otgt(fb, b, cx, o)), ('why', 'off'),
                                           ('n', nf)])
    fb.label('lfn')
    fb.end_try(g1)
    fb.label('ret')
    fb.op('Ret', ret=res)
    fb.label('shortp')
    g2 = fb.try_()
    flip('sh')
    for m in ('wres', 'wst', 'wsl'):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, m), fb.dyn(o))
    sfac = b.field(b.field(b.field(o, 'orders'), 'controller'), 'owner')
    _log_ev(fb, b, cx, helpers, 'wstall', [('f', fb.get(sfac, 'kind')), ('tgt', _otgt(fb, b, cx, o)), ('why', 'short'),
                                           ('n', nf), ('d', hd), ('foot', hq)])
    fb.end_try(g2)
    fb.op('Ret', ret=res)
    fb.label('ask')
    fb.op('Call4', dst=res, fun=rr.findex.value, arg0=0, arg1=1, arg2=2, arg3=3)  # vanilla, outside any trap
    guard = fb.try_()
    fb.op('JNull', reg=o, offset='end')
    fb.op('JNull', reg=res, offset='end')
    ords = b.field(o, 'orders')
    fb.op('JNull', reg=ords, offset='end')
    fac = b.field(b.field(ords, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    wres, wst, wsl = (_global_map(fb, b, cx, m) for m in ('wres', 'wst', 'wsl'))
    fb.op('EnumIndex', dst=ix, value=res)
    # trip length (log)
    d, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=d, src=b.const('f64', 0))
    fx, fy, tx, ty = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('JNull', reg=1, offset='nod')
    fb.op('JNull', reg=2, offset='nod')
    for dst, src, k in ((fx, 1, 'x'), (fy, 1, 'y'), (tx, 2, 'x'), (ty, 2, 'y')):
        fb.op('DynGet', dst=dst, obj=src, field=cx.s(k))
    fb.op('Sub', dst=d, a=tx, b=fx)
    fb.op('Sub', dst=q, a=ty, b=fy)
    fb.op('Mul', dst=d, a=d, b=d)
    fb.op('Mul', dst=q, a=q, b=q)
    fb.op('Add', dst=d, a=d, b=q)
    fb.op('Mov', dst=d, src=b.call('hxd.$Math.sqrt', d))
    fb.label('nod')
    fb.op('JNotEq', a=ix, b=b.const('i32', 1), offset='refused')  # EReason Success = 1 (canRequestRide)
    # granted: the thumper is spent (the stock dropped), the claim ends
    b.call('haxe.ds.ObjectMap.remove', wres, fb.dyn(o))
    b.call('haxe.ds.ObjectMap.remove', wst, fb.dyn(o))
    b.call('haxe.ds.ObjectMap.remove', wsl, fb.dyn(o))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'wdone'), fb.dyn(o), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'wride', [('f', fb.get(fac, 'kind')), ('tgt', _otgt(fb, b, cx, o)),
                                          ('act', fb.get(o, 'action')), ('d', d), ('n', b.field(b.field(o, 'units'), 'length')),
                                          ('stock', _stock(fb, b, cx, fac))])
    fb.op('JAlways', offset='end')
    fb.label('refused')
    # stall clock: first refusal of this waiting spell (map `wst`), restarted after a gap > RIDE_GAP (map `wsl` = last)
    lv = b.call('haxe.ds.ObjectMap.get', wsl, fb.dyn(o))
    fb.op('JNull', reg=lv, offset='first')
    fb.op('SafeCast', dst=q, src=lv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', RIDE_GAP), offset='first')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', wst, fb.dyn(o)), offset='first')
    fb.op('JAlways', offset='have')
    fb.label('first')
    b.call('haxe.ds.ObjectMap.set', wst, fb.dyn(o), fb.dyn(t))
    fb.label('have')
    b.call('haxe.ds.ObjectMap.set', wsl, fb.dyn(o), fb.dyn(t))
    st = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=st, src=b.call('haxe.ds.ObjectMap.get', wst, fb.dyn(o)))
    fb.op('Sub', dst=st, a=t, b=st)
    fb.op('JSGte', a=st, b=b.const('f64', RIDE_STALL_T), offset='stall')
    _throttle(fb, b, cx, 'wreqlog', o, 5, 'end')
    _log_ev(fb, b, cx, helpers, 'wreq', [('f', fb.get(fac, 'kind')), ('tgt', _otgt(fb, b, cx, o)), ('why', res),
                                         ('w', st), ('d', d), ('stock', _stock(fb, b, cx, fac))])
    fb.op('JAlways', offset='end')
    # stalled: the waiting armies' Worm steps become Walk steps (vanilla's fallback for a refused Shuttle step):
    # vanilla's Walk branch moves them to the landing point, then on to their attack slots
    fb.label('stall')
    flip('su')
    b.call('haxe.ds.ObjectMap.remove', wres, fb.dyn(o))
    b.call('haxe.ds.ObjectMap.remove', wst, fb.dyn(o))
    b.call('haxe.ds.ObjectMap.remove', wsl, fb.dyn(o))
    _log_ev(fb, b, cx, helpers, 'wstall', [('f', fb.get(fac, 'kind')), ('tgt', _otgt(fb, b, cx, o)), ('why', res),
                                           ('w', st), ('n', nf), ('d', d), ('stock', _stock(fb, b, cx, fac))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    # the call gains the order argument: Call4 -> CallN
    k = sites[0]
    old = reg_fn.ops[k]
    new = Opcode('CallN', {})
    for field, typ in opcodes['CallN'].items():
        new.df[field] = Opcode.TYPE_MAP[typ]()
    new.df['dst'].value = old.df['dst'].value
    new.df['fun'].value = gated(cx, old.df['fun'].value, w, new_ids, 4, ('orders', 'controller', 'owner'))  # rules/vgate.py
    new.df['args'].value = [Reg(old.df[f'arg{j}'].value) for j in range(4)] + [Reg(1)]
    reg_fn.ops[k] = new
    return {'wride': 1}


def build_ride_tick(cx, helpers):
    """aimod_ride(mil, dt): every RIDE_CHECK s, for a faction with thumpers: map `wfree` faction -> now while a thumper
    is free (stock - claims >= 1) and no ride plan was refused within RIDE_BAD_T (map `wbadf`), else removed; `tstk` row every RIDE_LOG_T s."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _tick(fb, b, cx, t, RIDE_CHECK, 'end')
    fb.op('JFalse', cond=b.call('ent.Faction.hasAccessToRes', fac, b.const('i32', RIDE_RES)), offset='end')
    stk = _stock(fb, b, cx, fac)
    cl = _claims(fb, b, cx, fac, t)
    q = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=q, src=cl)
    fb.op('Sub', dst=q, a=stk, b=q)
    wfree = _global_map(fb, b, cx, 'wfree')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'wfreen'), fb.dyn(fac), fb.dyn(q))  # free count (_ride_leg)
    fb.op('JSLt', a=q, b=b.const('f64', 1), offset='none')
    bfv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wbadf'), fb.dyn(fac))  # a ride plan refused lately
    fb.op('JNull', reg=bfv, offset='bfok')
    bfq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=bfq, src=bfv)
    fb.op('Sub', dst=bfq, a=t, b=bfq)
    fb.op('JSLt', a=bfq, b=b.const('f64', RIDE_BAD_T), offset='none')
    fb.label('bfok')
    b.call('haxe.ds.ObjectMap.set', wfree, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset='log')
    fb.label('none')
    b.call('haxe.ds.ObjectMap.remove', wfree, fb.dyn(fac))
    fb.label('log')
    _engage_walk(fb, b, cx, helpers, fac)
    _throttle(fb, b, cx, 'tstk_log', fac, RIDE_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'tstk', [('f', fb.get(fac, 'kind')), ('n', stk), ('cl', cl)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def _engage_walk(fb, b, cx, helpers, fac):
    """An order of fac whose ride was never granted (no `wdone`) with armies on a Worm step, past Regroup (vanilla asks
    for rides only in checkRegroupOrder) or in Regroup with its worm plan claimed RIDE_STUCK_T ago (vanilla asks only
    once every army sits at its sync step): they would wait for good. Fremen's 9-army Liberate of Hulesek stood 800 s
    in Regroup without a single ride request (match 2026-10-24 01:03). Their Worm steps become Walk steps (the stall
    fallback's flip); the thumper claim ends. Logs `wstall` why engage (n)."""
    path_t = _virtual(cx, 'logic.ai.AIOrders.checkRegroupOrder', ['current', 'steps'])
    step_t = _virtual(cx, 'logic.ai.AIOrders.checkRegroupOrder', ['from', 'mode', 'sync', 'to'])
    cur_i, cur_t = _vidx(cx, path_t, 'current')
    steps_i, steps_t = _vidx(cx, path_t, 'steps')
    mode_i, mode_t = _vidx(cx, step_t, 'mode')
    walk = fb.reg(mode_t)
    fb.op('MakeEnum', dst=walk, construct=0, args=[])
    path, step, steps = fb.reg(path_t), fb.reg(step_t), fb.reg(steps_t)
    ci, mode = fb.reg(cur_t), fb.reg(mode_t)
    cur, ix, nf, k, j = (fb.reg(cx.t('i32')) for _ in range(5))
    orders = b.field(b.field(b.field(fac, 'aiController'), 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='ew_d')
    wdone = _global_map(fb, b, cx, 'wdone')
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('ew_o')
    fb.op('JSGte', a=k, b=b.field(orders, 'length'), offset='ew_d')
    o = b.cast(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=o, offset='ew_o')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', wdone, fb.dyn(o)), offset='ew_o')
    fb.op('JSGt', a=b.field(o, 'phase'), b=b.const('i32', REGROUP), offset='ew_go')
    fb.op('JSLt', a=b.field(o, 'phase'), b=b.const('i32', REGROUP), offset='ew_o')
    # in Regroup: only a worm plan claimed (map `wres`) RIDE_STUCK_T ago (vanilla asks once every army sits at its sync
    # step; one that never gets there keeps the order waiting without a request, so no stall clock runs)
    wrv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wres'), fb.dyn(o))
    fb.op('JNull', reg=wrv, offset='ew_o')
    wq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=wq, src=wrv)
    fb.op('Sub', dst=wq, a=b.field(_state(fb, b, cx), 'time'), b=wq)
    fb.op('JSLt', a=wq, b=b.const('f64', RIDE_STUCK_T), offset='ew_o')
    fb.label('ew_go')
    ups = b.field(o, 'unitPaths')
    fb.op('JNull', reg=ups, offset='ew_o')
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='ew_o')
    fb.op('Mov', dst=nf, src=b.const('i32', 0))
    a = _army_loop(fb, b, units, b.field(units, 'length'), j, 'ew_u', 'ew_ud')  # riders (in transit) are skipped
    pv = b.call('haxe.ds.ObjectMap.get', ups, fb.dyn(a))
    fb.op('JNull', reg=pv, offset='ew_u')
    fb.op('ToVirtual', dst=path, src=pv)
    fb.op('Field', dst=steps, obj=path, field=steps_i)
    fb.op('JNull', reg=steps, offset='ew_u')
    fb.op('Field', dst=ci, obj=path, field=cur_i)
    fb.op('Mov', dst=cur, src=ci)
    fb.op('JSGte', a=cur, b=b.field(steps, 'length'), offset='ew_u')
    sv = b.call('hl.types.ArrayObj.getDyn', steps, cur)
    fb.op('JNull', reg=sv, offset='ew_u')
    fb.op('ToVirtual', dst=step, src=sv)
    fb.op('Field', dst=mode, obj=step, field=mode_i)
    fb.op('JNull', reg=mode, offset='ew_u')
    fb.op('EnumIndex', dst=ix, value=mode)
    fb.op('JNotEq', a=ix, b=b.const('i32', 2), offset='ew_u')  # Worm
    fb.op('SetField', obj=step, field=mode_i, src=walk)
    fb.op('Incr', dst=nf)
    fb.op('JAlways', offset='ew_u')
    fb.label('ew_ud')
    fb.op('JSLte', a=nf, b=b.const('i32', 0), offset='ew_o')
    for m in ('wres', 'wst', 'wsl'):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, m), fb.dyn(o))
    _log_ev(fb, b, cx, helpers, 'wstall', [('f', fb.get(fac, 'kind')), ('tgt', _otgt(fb, b, cx, o)), ('why', 'engage'),
                                           ('n', nf)])
    fb.op('JAlways', offset='ew_o')
    fb.label('ew_d')
