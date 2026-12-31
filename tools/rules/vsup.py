"""Vanilla siege supply check split out of rules/world.py (size limit): `aimod_vsupc` (the shared check, pricing the
engine's own path, `_vsup_walk`) and `aimod_vsup` (an army's walk to a target through it). Code moved verbatim."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.travel import shuttle_leg
from rules import bkstate as bks
from rules.world import _vreach
from rules.objectivechain import chain_direct, chain_walk


def _nul_args(fb, cx, name, first):
    """Typed Null registers for the arguments of fn `name` from index `first` on."""
    ft = cx.code.types[cx.fn(name).type.value].definition.args
    out = []
    for t_ in ft[first:]:
        r_ = fb.reg(t_.value)
        fb.op('Null', dst=r_)
        out.append(r_)
    return out


def _vsup_walk(fb, b, cx, a, leg, s, cost):
    """cost (f64 reg, holds the straight estimate) = what vanilla's AIOrders.estimateSupplyCost prices for army a walking
    `leg` map units to the entity s, when that can be read (else cost is left alone). The engine's own computation
    (REVERSING "Vanilla's supply cost"): the faction's PathGrid path (`PathGrid.getFullPath` without onDone runs
    synchronously: the same A* and cell costs) walked segment by segment, each in the zone under its midpoint: |sum
    getSupplyChanges(a, zone) / VSUP_DAY x length / getSpeed(a, zone)|, 0 in a zone a's owner holds, with a's cell set
    to the zone for both reads (the engine's closures f@41256 / f@41257 do the same swap). The path runs from our
    nearest land (findNearest, gameFlags 1: where the order rallies) to s, once per (faction, target) per VSUP_WALK_T
    (per-faction map `vwk` via `_fac_map`: coalesced zone runs and lengths from the target end; inner maps are swept by
    `rules/sweep.py` for dead entities, and entries also invalidate when `fac.structures.array.length` changes); a leg
    shorter than the path (a ride credited, a short walk) prices that stretch at the target end, leg x the path's length
    ratio long."""
    u = _uid('vwk')
    f64 = cx.t('f64')
    g = fb.try_()
    fb.op('JNull', reg=s, offset=u + 'e')
    fb.op('JSLte', a=leg, b=b.const('f64', 0), offset=u + 'e')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=a)
    fac = b.call('ent.Entity.get_owner', ae)
    fb.op('JNull', reg=fac, offset=u + 'e')
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    wd = b.field(b.field(gm, 'inst'), 'world')
    fb.op('JNull', reg=wd, offset=u + 'e')
    now, t0, age, rho, lim, acc, l, rate, spd, straight, total = (fb.reg(f64) for _ in range(11))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    sn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=sn, src=b.const('i32', -1))
    sa = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sa, offset=u + 'sn')
    fb.op('Mov', dst=sn, src=b.field(sa, 'length'))
    fb.label(u + 'sn')
    mp = _fac_map(fb, b, cx, 'vwk', fac)
    rec = b.call('haxe.ds.ObjectMap.get', mp, fb.dyn(s))
    fb.op('JNull', reg=rec, offset=u + 'b')
    snv = fb.get(rec, 'sn')
    fb.op('JNull', reg=snv, offset=u + 'b')
    sni = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=sni, src=snv)
    fb.op('JNotEq', a=sni, b=sn, offset=u + 'b')
    tv = fb.get(rec, 't')
    fb.op('JNull', reg=tv, offset=u + 'b')
    fb.op('SafeCast', dst=t0, src=tv)
    fb.op('Sub', dst=age, a=now, b=t0)
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=u + 'b')
    fb.op('JSGt', a=age, b=b.const('f64', VSUP_WALK_T), offset=u + 'b')
    fb.op('JAlways', offset=u + 'u')
    # the path from our nearest land to s, as zone runs from the target end
    fb.label(u + 'b')
    pg = b.field(fac, 'pathGrid')
    fb.op('JNull', reg=pg, offset=u + 'e')
    fn = cx.fn('world.PathGrid.findNearest')
    pt_t = cx.code.types[fn.type.value].definition.ret.value
    p1 = fb.reg(pt_t)
    fb.op('New', dst=p1)
    fb.op('SetField', obj=p1, field=cx.field(pt_t, 'x'), src=b.field(s, 'posx'))
    fb.op('SetField', obj=p1, field=cx.field(pt_t, 'y'), src=b.field(s, 'posy'))
    q1 = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=q1)
    b.put(q1, 'from', p1)
    b.put(q1, 'walkCollision', b.const('i32', 222 | 32))
    b.put(q1, 'gameFlags', b.const('i32', 1))
    lp = b.call('world.PathGrid.findNearest', pg, fb.dyn(q1))  # our own land nearest the target
    fb.op('JNull', reg=lp, offset=u + 'e')
    gt = cx.code.types[cx.fn('world.PathGrid.getFullPath').type.value].definition.args
    tpt = fb.reg(gt[2].value)
    fb.op('New', dst=tpt)
    fb.op('SetField', obj=tpt, field=cx.field(gt[2].value, 'x'), src=b.field(s, 'posx'))
    fb.op('SetField', obj=tpt, field=cx.field(gt[2].value, 'y'), src=b.field(s, 'posy'))
    mref, cref = fb.reg(gt[3].value), fb.reg(gt[4].value)
    fb.op('Ref', dst=mref, src=b.const('i32', 158 ^ 16))  # AIOrders.getFullPath's walk mask
    fb.op('Ref', dst=cref, src=b.const('f64', 0))
    nf = _nul_args(fb, cx, 'world.PathGrid.getFullPath', 5)  # no filter, no onDone: synchronous
    path = b.call('world.PathGrid.getFullPath', pg, lp, tpt, mref, cref, nf[0], nf[1])
    fb.op('JNull', reg=path, offset=u + 'e')
    n, i = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.field(path, 'length'))
    fb.op('JSLt', a=n, b=b.const('i32', 2), offset=u + 'e')
    zs, ls = _new_array(fb, b, cx), _new_array(fb, b, cx)
    fb.op('Mov', dst=total, src=b.const('f64', 0))
    fb.op('Mov', dst=i, src=n)
    fb.op('Decr', dst=i)
    half = _ratio(fb, b, 0.5)
    ax, ay, bx, by, mx, my, runl = (fb.reg(f64) for _ in range(7))
    zt = cx.t('ent.Zone')
    curz = fb.reg(zt)
    fb.op('Null', dst=curz)
    fb.op('Mov', dst=runl, src=b.const('f64', 0))
    b.loop_head(u + 'p')
    fb.op('JSLte', a=i, b=b.const('i32', 0), offset=u + 'pd')
    pb, pa = fb.reg(gt[2].value), fb.reg(gt[2].value)
    fb.op('SafeCast', dst=pb, src=b.call('hl.types.ArrayObj.getDyn', path, i))
    fb.op('Decr', dst=i)
    fb.op('SafeCast', dst=pa, src=b.call('hl.types.ArrayObj.getDyn', path, i))
    fb.op('JNull', reg=pa, offset=u + 'p')
    fb.op('JNull', reg=pb, offset=u + 'p')
    fb.op('Mov', dst=ax, src=b.field(pa, 'x'))
    fb.op('Mov', dst=ay, src=b.field(pa, 'y'))
    fb.op('Mov', dst=bx, src=b.field(pb, 'x'))
    fb.op('Mov', dst=by, src=b.field(pb, 'y'))
    fb.op('Add', dst=mx, a=ax, b=bx)
    fb.op('Mul', dst=mx, a=mx, b=half)
    fb.op('Add', dst=my, a=ay, b=by)
    fb.op('Mul', dst=my, a=my, b=half)
    fb.op('Sub', dst=ax, a=bx, b=ax)
    fb.op('Sub', dst=ay, a=by, b=ay)
    fb.op('Mul', dst=ax, a=ax, b=ax)
    fb.op('Mul', dst=ay, a=ay, b=ay)
    fb.op('Add', dst=ax, a=ax, b=ay)
    fb.op('Mov', dst=l, src=b.call('hxd.$Math.sqrt', ax))
    fb.op('Add', dst=total, a=total, b=l)
    pz = b.call('world.World.getZoneAt', wd, mx, my)
    fb.op('JNull', reg=pz, offset=u + 'p')
    fb.op('JNotEq', a=pz, b=curz, offset=u + 'pz')
    fb.op('Add', dst=runl, a=runl, b=l)
    fb.op('JAlways', offset=u + 'p')
    fb.label(u + 'pz')
    fb.op('JNull', reg=curz, offset=u + 'ps')
    b.call('hl.types.ArrayObj.push', zs, fb.dyn(curz))
    b.call('hl.types.ArrayObj.push', ls, fb.dyn(runl))
    fb.label(u + 'ps')
    fb.op('Mov', dst=curz, src=pz)
    fb.op('Mov', dst=runl, src=l)
    fb.op('JAlways', offset=u + 'p')
    fb.label(u + 'pd')
    fb.op('JNull', reg=curz, offset=u + 'pf')
    b.call('hl.types.ArrayObj.push', zs, fb.dyn(curz))
    b.call('hl.types.ArrayObj.push', ls, fb.dyn(runl))
    fb.label(u + 'pf')
    fb.op('Sub', dst=ax, a=b.field(p1, 'x'), b=b.field(tpt, 'x'))
    fb.op('Sub', dst=ay, a=b.field(p1, 'y'), b=b.field(tpt, 'y'))
    fb.op('Mul', dst=ax, a=ax, b=ax)
    fb.op('Mul', dst=ay, a=ay, b=ay)
    fb.op('Add', dst=ax, a=ax, b=ay)
    fb.op('Mov', dst=straight, src=b.call('hxd.$Math.sqrt', ax))
    fb.op('Mov', dst=rho, src=b.const('f64', 1))
    fb.op('JSLte', a=straight, b=b.const('f64', 1), offset=u + 'rr')
    fb.op('SDiv', dst=rho, a=total, b=straight)
    fb.op('JSGte', a=rho, b=b.const('f64', 1), offset=u + 'rr')
    fb.op('Mov', dst=rho, src=b.const('f64', 1))
    fb.label(u + 'rr')
    nr = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=nr)
    b.put(nr, 't', now)
    b.put(nr, 'sn', sn)
    b.put(nr, 'rho', rho)
    b.put(nr, 'zs', zs)
    b.put(nr, 'ls', ls)
    fb.op('Mov', dst=rec, src=fb.dyn(nr))
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(s), fb.dyn(nr))
    # price the leg's stretch at the target end
    fb.label(u + 'u')
    fb.op('SafeCast', dst=rho, src=fb.get(rec, 'rho'))
    zs2 = b.cast(fb.get(rec, 'zs'), 'hl.types.ArrayObj')
    ls2 = b.cast(fb.get(rec, 'ls'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=zs2, offset=u + 'e')
    fb.op('JNull', reg=ls2, offset=u + 'e')
    fb.op('Mul', dst=lim, a=leg, b=rho)
    fb.op('Mov', dst=acc, src=b.const('f64', 0))
    k, m = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=m, src=b.field(zs2, 'length'))
    lastz, z = fb.reg(zt), fb.reg(zt)
    fb.op('Null', dst=lastz)
    fb.op('Mov', dst=rate, src=b.const('f64', 0))
    fb.op('Mov', dst=spd, src=b.const('f64', 1))
    cell_t = cx.t('ent.ZoneCell')
    prev, c0 = fb.reg(cell_t), fb.reg(cell_t)
    ct = cx.code.types[cx.fn('ent.Object.clearSelfAtbCache').type.value].definition.args
    cb = fb.reg(cx.t('bool'))
    cref2 = fb.reg(ct[1].value)
    gs_n = _nul_args(fb, cx, 'ent.Army.getSupplyChanges', 1)
    sp_n = _nul_args(fb, cx, 'ent.Unit.getSpeed', 1)
    b.loop_head(u + 'l')
    fb.op('JSGte', a=k, b=m, offset=u + 'ld')
    fb.op('JSLte', a=lim, b=b.const('f64', 0), offset=u + 'ld')
    zd = b.call('hl.types.ArrayObj.getDyn', zs2, k)
    ld = b.call('hl.types.ArrayObj.getDyn', ls2, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=zd, offset=u + 'l')
    fb.op('JNull', reg=ld, offset=u + 'l')
    fb.op('SafeCast', dst=l, src=ld)
    fb.op('SafeCast', dst=z, src=zd)
    fb.op('JSLt', a=l, b=lim, offset=u + 'f')
    fb.op('Mov', dst=l, src=lim)
    fb.label(u + 'f')
    fb.op('Sub', dst=lim, a=lim, b=l)
    fb.op('JEq', a=z, b=lastz, offset=u + 'h')
    fb.op('Mov', dst=lastz, src=z)
    fb.op('Mov', dst=rate, src=b.const('f64', 0))
    fb.op('Mov', dst=spd, src=b.const('f64', 1))
    fb.op('JEq', a=b.field(z, 'owner'), b=fac, offset=u + 'h')  # our zone: no drain
    cells = b.field(z, 'cells')
    fb.op('JNull', reg=cells, offset=u + 'h')
    fb.op('JSLte', a=b.field(cells, 'length'), b=b.const('i32', 0), offset=u + 'h')
    fb.op('SafeCast', dst=c0, src=b.call('hl.types.ArrayObj.getDyn', cells, b.const('i32', 0)))
    fb.op('JNull', reg=c0, offset=u + 'h')
    fb.op('Mov', dst=prev, src=b.field(a, 'cell'))
    fb.op('Bool', dst=cb, value=True)  # set before the try: the restore below reads it on the trap path too
    sw = fb.try_()  # the army's cell is put back below whatever the reads do
    fb.op('SetField', obj=a, field=cx.field(fb.regs[a], 'cell'), src=c0)
    fb.op('Ref', dst=cref2, src=cb)
    b.call('ent.Object.clearSelfAtbCache', a, cref2)
    fb.op('Mov', dst=rate, src=b.call('ent.Army.getSupplyChanges', a, gs_n[0], gs_n[1]))
    fb.op('Ref', dst=cref2, src=cb)
    b.call('ent.Object.clearSelfAtbCache', a, cref2)
    fb.op('Mov', dst=spd, src=b.call('ent.Unit.getSpeed', a, sp_n[0]))
    fb.end_try(sw)
    fb.op('SetField', obj=a, field=cx.field(fb.regs[a], 'cell'), src=prev)
    fb.op('Ref', dst=cref2, src=cb)
    b.call('ent.Object.clearSelfAtbCache', a, cref2)
    fb.label(u + 'h')
    fb.op('JSLte', a=spd, b=b.const('f64', 0), offset=u + 'l')
    fb.op('Mul', dst=l, a=l, b=rate)
    fb.op('SDiv', dst=l, a=l, b=spd)
    fb.op('Add', dst=acc, a=acc, b=l)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'ld')
    fb.op('SDiv', dst=acc, a=acc, b=b.const('f64', VSUP_DAY))
    fb.op('JSGte', a=acc, b=b.const('f64', 0), offset=u + 'w')
    fb.op('Neg', dst=acc, src=acc)  # the engine flips a negative total (a supply change is a loss)
    fb.label(u + 'w')
    fb.op('Mov', dst=cost, src=acc)
    fb.label(u + 'e')
    fb.end_try(g)


def build_vsup_core(cx, land, trip):
    """aimod_vsupc(a, leg) -> true when army a walking a leg `leg` long off our land passes vanilla's siege supply check
    (AIOrders.hx:1943: InsufficientSupply in Waiting when the path cost > SD_VAN_K x the lowest order army's supply).
    One measure for every siege launcher (raid `aimod_raidsup`, siege-join's candidate and add filters via
    `aimod_vsup`): cost = leg x SUP_U x VSUP_PATH (vanilla prices the real path, longer than the straight line: 3 of 7
    InsufficientSupply cancels in match 20261216-190930 passed the straight estimate). A free Supply Drop
    (map `sdfree`, non-mech army) lifts the cap to supply - SUP_RESERVE only when `lift` is true: rules/sdrop.py
    `sdrop-trip` lifts the engine's read only for a target beyond vanilla's reach (`_vreach`, the same test), so for a
    near target the engine prices the plain cap whatever drop we hold (Fremen / Smugglers raids died in Waiting at
    ld 212-437 with a free drop credited, 2026-12-17). True for armies without supply."""
    fb = FB(cx, [cx.t('ent.Army'), cx.t('f64'), cx.t('bool'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=True)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', 0), b=b.const('f64', 0), offset='end')
    cost, cap, q = (fb.reg(cx.t('f64')) for _ in range(3))
    ae0 = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae0, src=0)
    fb.op('Mul', dst=cost, a=1, b=_ratio(fb, b, SUP_U * VSUP_PATH))  # the estimate where the path can't be read
    _vsup_walk(fb, b, cx, 0, 1, 3, cost)
    # the army's own walk to the rally point (engine: fillArmySteps prices army -> rally slot first, then rally -> target;
    # f@41229 / f@41255): an army farther than RALLY_NONE_R from the target rallies on our land, and what it walks to get
    # there outside our zones drains too. Priced at the straight rate from its distance to our land (the path walk above
    # starts at the rally point). Smugglers' Aldalus Liberate, 9 armies 148-233 out, died InsufficientSupply 1.5 s
    # after launch at supply 128 (killplan 070433)
    fb.op('JNull', reg=3, offset='vrx')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ae0, 3), b=b.const('f64', RALLY_NONE_R), offset='vrx')
    own0 = b.call('ent.Entity.get_owner', ae0)
    fb.op('JNull', reg=own0, offset='vrx')
    az0 = b.call('ent.Entity.get_zone', ae0)
    fb.op('JNull', reg=az0, offset='vr_add')
    fb.op('JEq', a=b.field(az0, 'owner'), b=own0, offset='vrx')  # own territory does not drain supply crossing to rally
    fb.label('vr_add')
    chain_walk(fb, b, cx, 0, 3, trip, cost, 'vrx')
    fb.op('Call2', dst=q, fun=land, arg0=own0, arg1=ae0)
    fb.op('Mul', dst=q, a=q, b=_ratio(fb, b, SUP_U * VSUP_PATH))
    fb.op('Add', dst=cost, a=cost, b=q)
    fb.label('vrx')
    fb.op('Mul', dst=cap, a=b.call('ent.Army.get_supply', 0), b=_ratio(fb, b, SD_VAN_K))
    fb.op('JFalse', cond=2, offset='vc')  # the engine reads no drop for this target
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', 0), offset='vc')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=0)
    own = b.call('ent.Entity.get_owner', ae)
    fb.op('JNull', reg=own, offset='vc')
    seen = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_FREE), fb.dyn(own))
    fb.op('JNull', reg=seen, offset='vc')
    fb.op('SafeCast', dst=q, src=seen)
    fb.op('Sub', dst=q, a=b.field(_state(fb, b, cx), 'time'), b=q)
    fb.op('JSGt', a=q, b=b.const('f64', SD_FRESH), offset='vc')
    fb.op('Sub', dst=q, a=b.call('ent.Army.get_supply', 0), b=_ratio(fb, b, SUP_RESERVE))
    fb.op('JSLte', a=q, b=cap, offset='vc')
    fb.op('Mov', dst=cap, src=q)
    fb.label('vc')
    # the last priced cost / cap per army (maps `vsq` / `vsk`): ride.py's `wfail` row logs them for the cancelled order's
    # lowest-supply army, so the next InsufficientSupply shows how far our pricing sat from the engine's
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'vsq'), fb.dyn(ae0), fb.dyn(cost))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'vsk'), fb.dyn(ae0), fb.dyn(cap))
    fb.op('JSLte', a=cost, b=cap, offset='end')
    fb.op('Bool', dst=res, value=False)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def build_vsup(cx, land, trip, vcore, lifted=False):
    """aimod_vsup(fac, a, s) -> army a's walk to the entity s passes vanilla's siege supply check (aimod_vsupc): the leg
    is the straight distance, at most the army's distance to our land + the target's (only the leg off our land
    drains), less a worm ride's leg when rules/ride.py would ride it, x the deep-desert factor aimod_trip / straight;
    with no ride and the army farther than RALLY_NONE_R from the target, at least the target's distance to our land
    (the order rallies on our land: vanilla prices the walk from there). A free drop counts only for a target beyond
    vanilla's reach (`_vreach`): the PLAIN verdict for a near target, which `sdrop-trip` asks to decide whether the
    order needs the drop. `lifted` (aimod_vsupd, behave.py builds it first: the probe keeps the last build's frame):
    a free drop counts for any target, what the engine reads once `sdrop-trip` lifts a near order that fails the
    plain check; the siege launch's filters (siege-join, `areach`) ask this one."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=True)
    for r_ in (0, 1, 2):
        fb.op('JNull', reg=r_, offset='end')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=1)
    dd, leg, l1, l2, k = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=dd, src=b.call('ent.Entity.getDistTo', ae, 2))
    fb.op('Mov', dst=leg, src=dd)
    fb.op('Call2', dst=l1, fun=land, arg0=0, arg1=ae)
    fb.op('Call2', dst=l2, fun=land, arg0=0, arg1=2)
    fb.op('Add', dst=l1, a=l1, b=l2)
    fb.op('JSGte', a=l1, b=leg, offset='vl')
    fb.op('Mov', dst=leg, src=l1)
    fb.label('vl')
    lg0, rid = fb.reg(cx.t('f64')), fb.reg(cx.t('bool'))
    fb.op('Mov', dst=lg0, src=leg)
    _ride_leg(fb, b, cx, 0, b.field(_state(fb, b, cx), 'time'), leg, s=2)  # s: no ride credit where the engine refuses the plan
    fb.op('Bool', dst=rid, value=False)
    fb.op('JSGte', a=leg, b=lg0, offset='vrd')
    fb.op('Bool', dst=rid, value=True)  # a ride credited: the walk plan is only its fallback
    fb.label('vrd')
    if lifted:
        sh = fb.reg(cx.t('bool'))
        shuttle_leg(fb, b, cx, 0, ae, 2, dd, leg, sh)
        fb.op('JTrue', cond=sh, offset='vrl')  # Shuttle flies over deep desert: price the post-landing leg directly
    fb.op('JSLte', a=dd, b=b.const('f64', 1), offset='vk')
    fb.op('Call2', dst=k, fun=trip, arg0=1, arg1=2)
    fb.op('SDiv', dst=k, a=k, b=dd)
    fb.op('Mul', dst=leg, a=leg, b=k)
    fb.label('vk')
    fb.op('JTrue', cond=rid, offset='vrl')
    fb.op('JSLte', a=dd, b=b.const('f64', RALLY_NONE_R), offset='vrl')
    chain_direct(fb, b, cx, 1, dd, 'vrl')  # fresh PCHAIN survivor within CHAIN_REACH walks directly
    fb.op('JSGte', a=leg, b=l2, offset='vrl')
    fb.op('Mov', dst=leg, src=l2)  # rallies on our land: the walk is priced from there
    fb.label('vrl')
    lift = fb.reg(cx.t('bool'))
    if lifted:
        fb.op('Bool', dst=lift, value=True)  # vcore credits the drop only while a free one was seen (sdfree) and the army is not mechanical
    else:
        _vreach(fb, b, cx, 0, 2, lift)
    fb.op('Call4', dst=res, fun=vcore, arg0=1, arg1=leg, arg2=lift, arg3=2)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()
