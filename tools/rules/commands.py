"""Shared AI command emitters. Log the originating rule, even when it delegates the send."""
from rules.common import *  # noqa: F401,F403
from rules.travel import SHUTTLE_MAXD, SHUTTLE_MIN, _airfield_gap, _airfield_range, _airfields

SHUTTLE_GUARD_D = 160  # u: path detours can trigger Shuttle (>= 250u walk) at ~239u straight-line (M1 Runtar x50)

RULE_LOG_GROUP = 'worm'  # preserve legacy fallback IDs for command helpers

# Unified per-army command lease priorities (higher wins; strictly above LEASE_VANILLA blocks vanilla micro).
LEASE_EMERG = 100     # worm / opzone / rotate / rsguard
LEASE_WITHDRAW = 80   # flee / resupply / ship_survival
LEASE_FOCUS = 60      # focus / strike
LEASE_MISSION = 50    # bkcamp_raze / spos / occhold / deployunits
LEASE_STAGING = 30    # rally / gather / stage / ship_escort
LEASE_VANILLA = 20    # vanilla micro baseline

OWN_SHIP_SURV = 1
OWN_SHIP_ESCORT = 2
OWN_DEPLOY = 3
OWN_RAZE = 4
OWN_FOCUS = 5
OWN_EBULLY = 6
PREPARATION = 2  # AIOrder.phase: 0 Paused, 1 Waiting/Planning (async fillMoveSteps in flight -> never unlink), 2 Preparation


def build_cmd_lease(cx, new_ids=None):
    """Cached standalone HL fn: `aimod_cmd_lease(army: ent.Army, owner: i32, prio: i32, ttl: f64) -> bool`.
    Flat ObjectMaps `'cl_own'`, `'cl_pri'`, `'cl_exp'`. Returns False (caller MUST skip issuing command) when a
    higher-priority lease from another owner is still active (`exp > now && cur_pri > prio && cur_own != owner`);
    otherwise stamps `(owner, prio, now + ttl)` and returns True."""
    fid = cx.__dict__.get('_cmd_lease_fid')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    fb = FB(cx, [cx.t('ent.Army'), cx.t('i32'), cx.t('i32'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    ad = fb.dyn(0)
    now = b.field(_state(fb, b, cx), 'time')
    cl_own = _global_map(fb, b, cx, 'cl_own')
    cl_pri = _global_map(fb, b, cx, 'cl_pri')
    cl_exp = _global_map(fb, b, cx, 'cl_exp')
    ev = b.call('haxe.ds.ObjectMap.get', cl_exp, ad)
    fb.op('JNull', reg=ev, offset='stamp')
    exp = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=exp, src=ev)
    fb.op('JSLte', a=exp, b=now, offset='stamp')
    pv = b.call('haxe.ds.ObjectMap.get', cl_pri, ad)
    fb.op('JNull', reg=pv, offset='stamp')
    cur_pri = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=cur_pri, src=pv)
    fb.op('JSLte', a=cur_pri, b=2, offset='stamp')
    ov = b.call('haxe.ds.ObjectMap.get', cl_own, ad)
    fb.op('JNull', reg=ov, offset='stamp')
    cur_own = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=cur_own, src=ov)
    fb.op('JEq', a=cur_own, b=1, offset='stamp')
    fb.op('JAlways', offset='done')
    fb.label('stamp')
    b.call('haxe.ds.ObjectMap.set', cl_own, ad, fb.dyn(1))
    b.call('haxe.ds.ObjectMap.set', cl_pri, ad, fb.dyn(2))
    nexp = fb.reg(cx.t('f64'))
    fb.op('Add', dst=nexp, a=now, b=3)
    b.call('haxe.ds.ObjectMap.set', cl_exp, ad, fb.dyn(nexp))
    fb.op('Bool', dst=out, value=True)
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    fid = fb.build()
    cx.__dict__['_cmd_lease_fid'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def build_cmd_lease_held(cx, new_ids=None):
    """Cached standalone HL fn: `aimod_cmd_lease_held(army: ent.Army, min_prio: i32) -> bool`.
    O(1) read-only check: True iff `cl_exp[army] > game.time && cl_pri[army] >= min_prio`."""
    fid = cx.__dict__.get('_cmd_lheld_fid')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    fb = FB(cx, [cx.t('ent.Army'), cx.t('i32')], cx.t('bool'))
    b = B(fb)
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    ad = fb.dyn(0)
    ev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'cl_exp'), ad)
    fb.op('JNull', reg=ev, offset='done')
    exp = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=exp, src=ev)
    fb.op('JSLte', a=exp, b=b.field(_state(fb, b, cx), 'time'), offset='done')
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'cl_pri'), ad)
    fb.op('JNull', reg=pv, offset='done')
    cur_pri = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=cur_pri, src=pv)
    fb.op('JSLt', a=cur_pri, b=1, offset='done')
    fb.op('Bool', dst=out, value=True)
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    fid = fb.build()
    cx.__dict__['_cmd_lheld_fid'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def cmd_lease(fb, b, cx, army, owner, prio, ttl, denied_lbl=None, new_ids=None):
    """Acquire/refresh command lease on `army`; jump to `denied_lbl` if refused by a higher-priority owner."""
    ok = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=ok, fun=build_cmd_lease(cx, new_ids), arg0=army,
          arg1=b.const('i32', owner), arg2=b.const('i32', prio), arg3=b.const('f64', float(ttl)))
    if denied_lbl is not None:
        fb.op('JFalse', cond=ok, offset=denied_lbl)
    return ok


def cmd_lease_held(fb, b, cx, army, min_prio, held_lbl, new_ids=None):
    """Jump to `held_lbl` when `army` holds an active command lease with priority >= `min_prio`."""
    held = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=held, fun=build_cmd_lease_held(cx, new_ids), arg0=army, arg1=b.const('i32', min_prio))
    fb.op('JTrue', cond=held, offset=held_lbl)


def in_order_type(fb, b, cx, fac, army, order_type, yes_lbl):
    """Jump to `yes_lbl` when `army`'s highest-priority live order for `fac` has `AIOrderType` index `order_type`."""
    done = _uid('iot')
    ord_r, oix = fb.reg(cx.t('logic.ai.AIOrder')), fb.reg(cx.t('i32'))
    _order_of(fb, b, cx, fac, army, ord_r, done)
    ot = b.field(ord_r, 'type')
    fb.op('JNull', reg=ot, offset=done)
    fb.op('EnumIndex', dst=oix, value=ot)
    fb.op('JEq', a=oix, b=b.const('i32', order_type), offset=yes_lbl)
    fb.label(done)


def _dact_log(fb, b, cx, who, kind, fac, result, tgt=None, point=None, order=None, why=None, to=None):
    """Log `dact` (a, k, tgt / tx ty, f, src = the building rule) for a command one of our rules sends;
    in its own trap, never throws into the caller. A command refused before it was sent carries `why` (treason) and
    `to` (the faction `tgt` belongs to for the engine: `_treason_target`); its `result` is Invalid."""
    helpers = getattr(cx, 'helpers', None)
    if helpers is None:
        return
    from inject import _trap_src
    g = fb.try_()
    fields = [('a', who), ('k', kind), ('src', _trap_src()), ('result', result)]
    if tgt is not None:
        fields.append(('tgt', tgt))
    if point is not None:
        px, py, sx, sy = point
        fields += [('requestedX', px), ('requestedY', py), ('tx', sx), ('ty', sy)]
    if order is not None:
        fields += [('oid', fb.get(order, '__uid')), ('ph', fb.get(order, 'phase'))]
    if why is not None:
        fields.append(('why', why))
    if to is not None:
        fields.append(('to', fb.get(to, 'kind')))
    fields.append(('f', fb.get(fac, 'kind')))  # a null faction throws here: this row is skipped (the trap)
    _log_ev(fb, b, cx, helpers, 'dact', fields)
    fb.end_try(g)


def _if_rejected(fb, b, cx, res, done):
    """Jump to done unless doAction returned an explicit Success."""
    names = [c.name.resolve(cx.code) for c in cx.code.types[fb.regs[res]].definition.constructs]
    idx = fb.reg(cx.t('i32'))
    fb.op('JNull', reg=res, offset=done)
    fb.op('EnumIndex', dst=idx, value=res)
    fb.op('JNotEq', a=idx, b=b.const('i32', names.index('Success')), offset=done)


def _get_snap_pt_fn(cx):
    """Cached standalone HL fn: `(pg: PathGrid, px: f64, py: f64, fx: f64, fy: f64) -> PointImpl | null`.
    Returns null when already walkable, within 1.0u of `(fx, fy)` (halt-jitter guard), or snap fails; else a walkable
    PointImpl pulled back from `(px, py)` toward `(fx, fy)` via `firstValidFromDirection`, falling back to
    `firstValidPathPoint` only when the ray returns null."""
    fid = cx.__dict__.get('_aimod_snap_pt')
    if fid is not None:
        return fid
    gc = cx.fn('world.PathGrid.getCollide')
    gca = [a.value for a in cx.code.types[gc.type.value].definition.args]
    fvd = cx.fn('world.PathGrid.firstValidFromDirection')
    fvda = [a.value for a in cx.code.types[fvd.type.value].definition.args]
    fv = cx.fn('world.PathGrid.firstValidPathPoint')
    fva = [a.value for a in cx.code.types[fv.type.value].definition.args]
    t_pt = gca[1]
    x_i = cx.field(t_pt, 'x')
    y_i = cx.field(t_pt, 'y')
    fb = FB(cx, [gca[0], cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('f64')], t_pt)
    b = B(fb)
    out = fb.reg(t_pt)
    fb.op('Null', dst=out)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    dx, dy, d2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dx, a=1, b=3)
    fb.op('Sub', dst=dy, a=2, b=4)
    fb.op('Mul', dst=d2, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=d2, a=d2, b=dy)
    fb.op('JSLt', a=d2, b=b.const('f64', 1), offset='done')
    q = fb.reg(t_pt)
    fb.op('New', dst=q)
    fb.op('SetField', obj=q, field=x_i, src=1)
    fb.op('SetField', obj=q, field=y_i, src=2)
    nref = fb.reg(gca[2])
    fb.op('Null', dst=nref)
    blk = fb.reg(cx.code.types[gc.type.value].definition.ret.value)
    fb.op('Call3', dst=blk, fun=gc.findex.value, arg0=0, arg1=q, arg2=nref)
    fb.op('JFalse', cond=blk, offset='done')
    frm = fb.reg(t_pt)
    fb.op('New', dst=frm)
    fb.op('SetField', obj=frm, field=x_i, src=3)
    fb.op('SetField', obj=frm, field=y_i, src=4)
    out_null = fb.reg(fvda[3])
    fb.op('Null', dst=out_null)
    # firstValidFromDirection(pg, dirToPt=frm, fromPt=q, out=null) walks Bresenham from blocked q toward walkable frm
    np_ = fb.reg(t_pt)
    fb.op('Call4', dst=np_, fun=fvd.findex.value, arg0=0, arg1=frm, arg2=q, arg3=out_null)
    fb.op('JNull', reg=np_, offset='fb_fv')
    fb.op('Mov', dst=out, src=np_)
    fb.op('JAlways', offset='done')
    fb.label('fb_fv')
    nref2 = fb.reg(fva[2])
    fb.op('Null', dst=nref2)
    fb.op('Call3', dst=np_, fun=fv.findex.value, arg0=0, arg1=q, arg2=nref2)
    fb.op('JNull', reg=np_, offset='done')
    fb.op('Mov', dst=out, src=np_)
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    fid = fb.build()
    cx.__dict__['_aimod_snap_pt'] = fid
    return fid


def _get_snap_army_fn(cx):
    """Cached standalone HL fn: `(army: MobileEntity, px: f64, py: f64) -> PointImpl | null`.
    Skips flyers (`collisionMask != 158`, e.g. 128) and halt moves (`dist < 1.0`), snapping blocked ground points back
    toward the army's own position."""
    fid = cx.__dict__.get('_aimod_snap_army')
    if fid is not None:
        return fid
    snap_pt = _get_snap_pt_fn(cx)
    t_pt = cx.t('h2d.col.PointImpl')
    fb = FB(cx, [cx.t('ent.MobileEntity'), cx.t('f64'), cx.t('f64')], t_pt)
    b = B(fb)
    out = fb.reg(t_pt)
    fb.op('Null', dst=out)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    mask = b.call('ent.MobileEntity.get_collisionMask', 0)
    fb.op('JNotEq', a=mask, b=b.const('i32', 158), offset='done')  # flyers (128): never snap off ground obstacles
    pg = b.call('ent.MobileEntity.get_pathGrid', 0)
    fb.op('JNull', reg=pg, offset='done')
    fb.op('CallN', dst=out, fun=snap_pt, args=[pg, 1, 2, b.field(0, 'posx'), b.field(0, 'posy')])
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    fid = fb.build()
    cx.__dict__['_aimod_snap_army'] = fid
    return fid


def _get_world_collide_fn(cx):
    """Cached standalone HL fn: `(world: WorldBase, px: f64, py: f64) -> bool` (ground mask 158, default radius 0)."""
    fid = cx.__dict__.get('_aimod_wcollide')
    if fid is not None:
        return fid
    gc = cx.fn('world.WorldBase.getCollide')
    gca = [a.value for a in cx.code.types[gc.type.value].definition.args]
    t_pt = gca[1]
    x_i = cx.field(t_pt, 'x')
    y_i = cx.field(t_pt, 'y')
    fb = FB(cx, [gca[0], cx.t('f64'), cx.t('f64')], cx.t('bool'))
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    q = fb.reg(t_pt)
    fb.op('New', dst=q)
    fb.op('SetField', obj=q, field=x_i, src=1)
    fb.op('SetField', obj=q, field=y_i, src=2)
    nref = fb.reg(gca[2])
    fb.op('Null', dst=nref)
    fb.op('Call3', dst=out, fun=gc.findex.value, arg0=0, arg1=q, arg2=nref)
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    fid = fb.build()
    cx.__dict__['_aimod_wcollide'] = fid
    return fid


def _get_safe_pos_fn(cx):
    """Cached standalone HL fn: `(ent: Entity, fx: f64, fy: f64) -> PointImpl | null` via `Entity.getSafePosition`."""
    fid = cx.__dict__.get('_aimod_safepos')
    if fid is not None:
        return fid
    sp = cx.fn('ent.Entity.getSafePosition')
    spa = [a.value for a in cx.code.types[sp.type.value].definition.args]
    t_pt = spa[1]
    x_i = cx.field(t_pt, 'x')
    y_i = cx.field(t_pt, 'y')
    fb = FB(cx, [spa[0], cx.t('f64'), cx.t('f64')], t_pt)
    out = fb.reg(t_pt)
    fb.op('Null', dst=out)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    q = fb.reg(t_pt)
    fb.op('New', dst=q)
    fb.op('SetField', obj=q, field=x_i, src=1)
    fb.op('SetField', obj=q, field=y_i, src=2)
    n2, n3 = fb.reg(spa[2]), fb.reg(spa[3])
    fb.op('Null', dst=n2)
    fb.op('Null', dst=n3)
    fb.op('Call4', dst=out, fun=sp.findex.value, arg0=0, arg1=q, arg2=n2, arg3=n3)
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    fid = fb.build()
    cx.__dict__['_aimod_safepos'] = fid
    return fid


def _snap_point(fb, b, cx, pg, px, py, from_x, from_y, sx, sy):
    """Snap `(px, py)` onto a walkable cell along the ray toward `(from_x, from_y)` into `(sx, sy)` (may alias `px, py`)."""
    t_pt = cx.t('h2d.col.PointImpl')
    if sx != px:
        fb.op('Mov', dst=sx, src=px)
    if sy != py:
        fb.op('Mov', dst=sy, src=py)
    np_ = fb.reg(t_pt)
    fb.op('CallN', dst=np_, fun=_get_snap_pt_fn(cx), args=[pg, px, py, from_x, from_y])
    done = _uid('snp')
    fb.op('JNull', reg=np_, offset=done)
    fb.op('Field', dst=sx, obj=np_, field=cx.field(t_pt, 'x'))
    fb.op('Field', dst=sy, obj=np_, field=cx.field(t_pt, 'y'))
    fb.label(done)


def _snap_for_army(fb, b, cx, army, px, py, sx, sy):
    """Snap `(px, py)` for `army` into `(sx, sy)` (skips flyers and halt moves < 1.0u; may alias `px, py`)."""
    t_pt = cx.t('h2d.col.PointImpl')
    if sx != px:
        fb.op('Mov', dst=sx, src=px)
    if sy != py:
        fb.op('Mov', dst=sy, src=py)
    np_ = fb.reg(t_pt)
    fb.op('Call3', dst=np_, fun=_get_snap_army_fn(cx), arg0=army, arg1=px, arg2=py)
    done = _uid('sna')
    fb.op('JNull', reg=np_, offset=done)
    fb.op('Field', dst=sx, obj=np_, field=cx.field(t_pt, 'x'))
    fb.op('Field', dst=sy, obj=np_, field=cx.field(t_pt, 'y'))
    fb.label(done)


def _world_collide(fb, b, cx, world, px, py, dst=None):
    """Bool register: `WorldBase.getCollide(world, (px, py), null)` (true = blocked for ground mask 158)."""
    out = fb.reg(cx.t('bool')) if dst is None else dst
    fb.op('Call3', dst=out, fun=_get_world_collide_fn(cx), arg0=world, arg1=px, arg2=py)
    return out


def _safe_pos(fb, b, cx, ent, fx, fy, sx, sy, fallback=None):
    """Write `Entity.getSafePosition(ent, (fx, fy), null, null)` into `(sx, sy)`; jump to `fallback` (or keep) if null."""
    t_pt = cx.t('h2d.col.PointImpl')
    sp = fb.reg(t_pt)
    fb.op('Call3', dst=sp, fun=_get_safe_pos_fn(cx), arg0=ent, arg1=fx, arg2=fy)
    skip = fallback or _uid('spf')
    fb.op('JNull', reg=sp, offset=skip)
    fb.op('Field', dst=sx, obj=sp, field=cx.field(t_pt, 'x'))
    fb.op('Field', dst=sy, obj=sp, field=cx.field(t_pt, 'y'))
    if fallback is None:
        fb.label(skip)


def _moving_to_point(fb, b, cx, army, px, py, tolerance, keep):
    """Keep a live walk to the request or the walkable point _move_to would send."""
    send = _uid('move_send')
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', army), offset=send)
    end = b.call('ent.MobileEntity.getCurrentPathEnd', army)
    fb.op('JNull', reg=end, offset=send)
    ex, ey = b.field(end, 'x'), b.field(end, 'y')
    dx, dy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    radius2 = b.const('f64', tolerance ** 2)

    def match(x, y):
        fb.op('Sub', dst=dx, a=ex, b=x)
        fb.op('Sub', dst=dy, a=ey, b=y)
        fb.op('Mul', dst=dx, a=dx, b=dx)
        fb.op('Mul', dst=dy, a=dy, b=dy)
        fb.op('Add', dst=dx, a=dx, b=dy)
        fb.op('JSLte', a=dx, b=radius2, offset=keep)

    match(px, py)
    if hasattr(cx, 'add_fn'):
        snapped = fb.reg(cx.t('h2d.col.PointImpl'))
        fb.op('Call3', dst=snapped, fun=_get_snap_army_fn(cx), arg0=army, arg1=px, arg2=py)
        fb.op('JNull', reg=snapped, offset=send)
        match(b.field(snapped, 'x'), b.field(snapped, 'y'))
    fb.label(send)


def _patrol_under_attack(fb, b, cx, target, under_attack):
    """Jump to `under_attack` when `target` is a Structure with `siege.isUnderAttack()`:
    vanilla AIOrders.checkOrderTerminations cancels Patrol(s) in Waiting immediately."""
    ok = _uid('pua')
    st = b.as_a(target, 'ent.Structure', ok)
    sg = b.field(st, 'siege')
    fb.op('JNull', reg=sg, offset=ok)
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.isUnderAttack', sg), offset=under_attack)
    fb.label(ok)


def _build_hl_shuttle_invalid(cx):
    """Standalone HL fn: `(fac: ent.Faction, u: ent.Unit) -> bool`.
    True when `fac` uses Airfield Shuttles (not in `AF_NONE`) and `AbilityManager.checkUseAbilityOn('Shuttle',
    {src: DisplayTarget.Unit(u)}, Ref(True), null)` returns `EReason.Invalid` (e.g. `C_LazaTiger`, aerial/deployed
    units that cannot use Shuttle at all). `Ref(True)` skips `noUseReasonOn` (point/AirfieldRange) so only
    `checkDisplayable` eligibility can return `Invalid`."""
    cu = cx.fn('logic.faction.AbilityManager.checkUseAbilityOn')
    cu_ft = cx.code.types[cu.type.value].definition
    cu_args = [a.value for a in cu_ft.args]
    vargs_t, ref_t, opts_t = cu_args[2], cu_args[3], cu_args[4]
    ret_t = cu_ft.ret.value
    inv_i = [c.name.resolve(cx.code) for c in cx.code.types[ret_t].definition.constructs].index('Invalid')
    unit_tgt = [c.name.resolve(cx.code) for c in cx.code.types[cx.t('DisplayTarget')].definition.constructs].index('Unit')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Unit')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    fb.op('JNull', reg=1, offset='done')
    fkd = b.field(0, 'kind')
    fb.op('JNull', reg=fkd, offset='done')
    for nm in AF_NONE:
        fb.op('JEq', a=b.call('String.__compare', fkd, fb.dyn(fb.string(nm))), b=b.const('i32', 0), offset='done')
    abm = b.call('ent.Faction.get_abilities', 0)
    fb.op('JNull', reg=abm, offset='done')
    dt = fb.reg(cx.t('DisplayTarget'))
    fb.op('MakeEnum', dst=dt, construct=unit_tgt, args=[1])
    d = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=d)
    fb.op('DynSet', obj=d, field=cx.s('src'), src=dt)
    vargs = fb.reg(vargs_t)
    fb.op('ToVirtual', dst=vargs, src=d)
    t_true = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_true, value=True)
    ref_true = fb.reg(ref_t)
    fb.op('Ref', dst=ref_true, src=t_true)
    n4 = fb.reg(opts_t)
    fb.op('Null', dst=n4)
    er = fb.reg(ret_t)
    fb.op('CallN', dst=er, fun=cu.findex.value, args=[abm, fb.string('Shuttle'), vargs, ref_true, n4])
    fb.op('JNull', reg=er, offset='done')
    eix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=eix, value=er)
    fb.op('JNotEq', a=eix, b=b.const('i32', inv_i), offset='done')
    fb.op('Bool', dst=res, value=True)
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    return fb.build()


def _shuttle_invalid(fb, b, cx, fac, unit, invalid_lbl):
    """Jump to `invalid_lbl` when `unit` of `fac` cannot use the `Shuttle` ability (`EReason.Invalid`)."""
    bad = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=bad, fun=cx.emit_once('hl_shuttle_invalid', _build_hl_shuttle_invalid), arg0=fac, arg1=unit)
    fb.op('JTrue', cond=bad, offset=invalid_lbl)


def _build_hl_shuttle_interdicted(cx):
    """Standalone HL fn: `(fac: ent.Faction, ae: ent.Entity, te: ent.Entity) -> bool`.
    True when `fac` uses Airfield Shuttles (not in `AF_NONE`), has >= 2 live owned airfields, the nearest
    departure airfield (`af_from` to `ae`) and landing airfield (`af_to` to `te`) within `SHUTTLE_MAXD` are
    distinct (`af_from != af_to`), and either airfield's zone carries `TInterdictionZone` (vanilla `AIOrders`
    would plan a `Shuttle` through it and cancel `Patrol` in `Waiting` with `BlockedBy([ETrait(TInterdictionZone)])`)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    fb.op('JNull', reg=1, offset='done')
    fb.op('JNull', reg=2, offset='done')
    fkd = b.field(0, 'kind')
    fb.op('JNull', reg=fkd, offset='done')
    for nm in AF_NONE:
        fb.op('JEq', a=b.call('String.__compare', fkd, fb.dyn(fb.string(nm))), b=b.const('i32', 0), offset='done')
    afs = _airfields(fb, b, cx, 0, 'done')
    fb.op('JSLt', a=b.field(afs, 'length'), b=b.const('i32', 2), offset='done')
    big = b.const('f64', SHUTTLE_MAXD)
    ga, gt = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ga, src=big)
    fb.op('Mov', dst=gt, src=big)
    af_from, af_to = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=af_from)
    fb.op('Null', dst=af_to)
    i = b.var_i32(0)
    b.loop_head('loop')
    fb.op('JSGte', a=i, b=b.field(afs, 'length'), offset='chk')
    e = b.as_a(b.call('hl.types.ArrayObj.getDyn', afs, i), 'ent.Entity', 'next')
    rng = _airfield_range(fb, b, cx, 0, e, 'next', public=True)
    for origin, gap, endpoint, tag in ((1, ga, af_from, 'f'), (2, gt, af_to, 't')):
        walk = _airfield_gap(fb, b, cx, b.call('ent.Entity.getDistTo', origin, e), rng)
        fb.op('JSGte', a=walk, b=gap, offset='skip_' + tag)
        fb.op('Mov', dst=gap, src=walk)
        fb.op('Mov', dst=endpoint, src=e)
        fb.label('skip_' + tag)
    fb.label('next')
    fb.op('Incr', dst=i)
    fb.op('JAlways', offset='loop')
    fb.label('chk')
    fb.op('JNull', reg=af_from, offset='done')
    fb.op('JNull', reg=af_to, offset='done')
    fb.op('JEq', a=af_from, b=af_to, offset='done')
    for endpoint, tag in ((af_from, 'zf'), (af_to, 'zt')):
        ez = b.call('ent.Entity.get_zone', endpoint)
        fb.op('JNull', reg=ez, offset=tag)
        _has_trait(fb, b, cx, ez, 'TInterdictionZone', 'hit')
        fb.label(tag)
    fb.op('JAlways', offset='done')
    fb.label('hit')
    fb.op('Bool', dst=res, value=True)
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    return fb.build()


def _shuttle_interdicted(fb, b, cx, fac, ae, te, blocked_lbl):
    """Jump to `blocked_lbl` when `fac`'s nearest Shuttle departure or landing airfield zone has `TInterdictionZone`."""
    bad = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=bad, fun=cx.emit_once('hl_shuttle_interdicted', _build_hl_shuttle_interdicted),
          arg0=fac, arg1=ae, arg2=te)
    fb.op('JTrue', cond=bad, offset=blocked_lbl)


def _patrol_precheck(fb, b, cx, orders, army, target, rejected, check_siege=True, check_slot=False):
    """Reject before stripping/addOrder when vanilla Patrol(target) would immediately fail or finish:
    1) target.siege.isUnderAttack() -> cancelled in Waiting by checkOrderTerminations;
    2) target.isInSupplyRange(army) -> finishes immediately with Success (re-issue loop);
    3) dist >= SHUTTLE_GUARD_D and (cross-zone or shuttle-airfield TInterdictionZone, or unit cannot use Shuttle);
    4) check_slot and _slot_test fails -> cancelled in Waiting with InvalidMoveSlots."""
    u = _uid('pp')
    if check_siege:
        _patrol_under_attack(fb, b, cx, target, rejected)
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=army)
    te = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=te, src=target)
    st = b.as_a(te, 'ent.Structure', u + 'ns')
    fb.op('JTrue', cond=b.call('ent.Structure.isInSupplyRange', st, ae), offset=rejected)
    fb.label(u + 'ns')
    fb.op('JSLt', a=b.call('ent.Entity.getDistTo', ae, te), b=b.const('f64', SHUTTLE_GUARD_D), offset=u + 'izd')
    tz = b.call('ent.Entity.get_zone', te)
    uz = b.call('ent.Entity.get_zone', ae)
    fb.op('JEq', a=uz, b=tz, offset=u + 'izs')
    fb.op('JNull', reg=tz, offset=u + 'uz')
    _has_trait(fb, b, cx, tz, 'TInterdictionZone', rejected)
    fb.label(u + 'uz')
    fb.op('JNull', reg=uz, offset=u + 'izs')
    _has_trait(fb, b, cx, uz, 'TInterdictionZone', rejected)
    fb.label(u + 'izs')
    pfac = b.call('ent.Entity.get_owner', ae)
    _shuttle_interdicted(fb, b, cx, pfac, ae, te, rejected)
    pu = b.as_a(ae, 'ent.Unit', u + 'izd')
    _shuttle_invalid(fb, b, cx, pfac, pu, rejected)
    fb.label(u + 'izd')
    if check_slot:
        ns = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=ns, value=False)
        _slot_test(fb, b, cx, b.field(ae, 'posx'), b.field(ae, 'posy'), te, ns, orders)
        fb.op('JTrue', cond=ns, offset=rejected)


def _patrol_to(fb, b, cx, helpers, orders, army, target, rejected, check_siege=True, check_slot=False,
               prechecked=False):
    """Issue a single-army Patrol. Rejects before addOrder on vanilla Patrol preconditions
    (siege, isInSupplyRange, TInterdictionZone, optional slot test), or if fillMoveSteps cancels it."""
    if not prechecked:
        _patrol_precheck(fb, b, cx, orders, army, target, rejected, check_siege=check_siege, check_slot=check_slot)
    add = cx.fn('logic.ai.AIOrders.addOrder')
    params = cx.code.types[add.type.value].definition.args
    units = _new_array(fb, b, cx)
    b.call('hl.types.ArrayObj.push', units, fb.dyn(army))
    kind = fb.reg(cx.t('logic.ai.AIOrderType'))
    fb.op('MakeEnum', dst=kind, construct=PATROL, args=[target])
    nulls = [fb.reg(arg.value) for arg in params[6:]]
    for r in nulls:
        fb.op('Null', dst=r)
    order = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('CallN', dst=order, fun=helpers.get('addOrder', add.findex.value),
          args=[orders, kind, b.const('i32', 0), units, target, fb.string('Move'), *nulls])
    fb.op('JNull', reg=order, offset=rejected)
    assigned = b.field(order, 'units')
    fb.op('JNull', reg=assigned, offset=rejected)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', assigned, fb.dyn(army)), offset=rejected)


def _approaching_attack(fb, b, cx, army, kind, target, keep):
    """Jump to keep only while the matching attack is actively following its own target.

    getFightingTarget is null during EGoingToTarget. Follow alone can also be a Move,
    and an interrupted attack can still have an action record while the army is stopped.
    """
    send = _uid('attack_send')
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', army), offset=send)
    fb.op('JFalse', cond=b.call('ent.MobileEntity.isFollowing', army, target), offset=send)
    fb.op('JFalse', cond=b.call('ent.Entity.isInAction', army, kind), offset=send)
    cls = fb.reg(cx.t('ent.$Entity'))
    fb.op('GetGlobal', dst=cls, **{'global': cx.global_of('ent.$Entity')})
    fb.op('JEq', a=b.call('ent.Entity.getActionTarget', army, cls), b=target, offset=keep)
    fb.label(send)


def _clear_attack_cache(fb, b, cx, army):
    """A successful replacement invalidates the previous micro lock and focus resend window."""
    for key in ('amt', 'amg', 'fgsn'):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, key), fb.dyn(army))


def _move_to(fb, b, cx, army, px, py, fac, *, order=None, rejected=None, sent_point=None):
    """army.doAction("Move", {actionTarget: EWorldPosition({x: px, y: py})}, fac) (vanilla checkHarvestingTeams'
    call shape, with a point). Returns the result enum. Only successful moves hold micro.
    For ground units (`collisionMask == 158`) with target >= 1.0u away, a blocked cell (`PathGrid.getCollide`) is
    pulled back toward the army (`firstValidFromDirection`, fallback `firstValidPathPoint`); flyers and halt moves
    keep the point as given. On success, optional output registers sent_point receive the snapped destination."""
    da = cx.fn('ent.Entity.doAction')
    da_args = [a.value for a in cx.code.types[da.type.value].definition.args]
    t_arg = da_args[2]
    t_tgt = cx.code.types[t_arg].definition.fields[0].type.value
    cons = cx.code.types[t_tgt].definition.constructs
    wp = [c.name.resolve(cx.code) for c in cons].index('EWorldPosition')
    t_pt = cons[wp].params[0].value
    pt_fields = [f.name.resolve(cx.code) for f in cx.code.types[t_pt].definition.fields]
    sx, sy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    if hasattr(cx, 'add_fn'):
        _snap_for_army(fb, b, cx, army, px, py, sx, sy)
    else:
        fb.op('Mov', dst=sx, src=px)
        fb.op('Mov', dst=sy, src=py)
    pt = fb.reg(t_pt)
    fb.op('New', dst=pt)
    fb.op('SetField', obj=pt, field=pt_fields.index('x'), src=sx)
    fb.op('SetField', obj=pt, field=pt_fields.index('y'), src=sy)
    tg = fb.reg(t_tgt)
    fb.op('MakeEnum', dst=tg, construct=wp, args=[pt])
    arg = fb.reg(t_arg)
    fb.op('New', dst=arg)
    fb.op('SetField', obj=arg, field=0, src=tg)
    who = fb.reg(da_args[0])
    fb.op('Mov', dst=who, src=army)
    res = fb.reg(cx.code.types[da.type.value].definition.ret.value)
    fb.op('Call4', dst=res, fun=da.findex.value, arg0=who, arg1=fb.string('Move'), arg2=arg, arg3=fac)
    _dact_log(fb, b, cx, who, 'Move', fac, res, point=(px, py, sx, sy), order=order)
    failed = rejected or _uid('move_failed')
    _if_rejected(fb, b, cx, res, failed)
    if sent_point is not None:
        fb.op('Mov', dst=sent_point[0], src=sx)
        fb.op('Mov', dst=sent_point[1], src=sy)
    # our Move owns the army for a moment: vanilla's fight micro waits rules.micro.OUR_HOLD_T s (map `ourmv`)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'ourmv'), fb.dyn(who), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    _clear_attack_cache(fb, b, cx, who)
    if rejected is None:
        fb.label(failed)
    return res


HOSTILE_ACTIONS = ('ArmyFight', 'ArmySiege', 'ArmySiegeSietch')  # the doAction kinds that start combat or a siege
TREASON_LOG_T = 10  # s: one refusal row per key (army / faction) this often


def _diplomatic_owner(fb, b, cx, tgt):
    """Register: the faction the engine holds answerable for a hostile act on entity `tgt` (`Entity.get_diplomaticOwner`,
    the one `Faction.attackerImplications` / `onHostileAction` read), null for none. A structure: its owner, but a neutral
    sietch (SietchNeutral / Ancient / Accursed) belongs to the Fremen player; an army: its owner, a militia army its
    village's diplomatic owner, a Marauder raider none. `tgt` of another kind (or null): null. Structure and Army
    overrides are called by class (no virtual call is emitted anywhere in the rules)."""
    ow = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=ow)
    nst, done = _uid('dos'), _uid('dod')
    st = b.as_a(tgt, 'ent.Structure', nst)
    fb.op('Mov', dst=ow, src=b.call('ent.Structure.get_diplomaticOwner', st))
    fb.op('JAlways', offset=done)
    fb.label(nst)
    ar = b.as_a(tgt, 'ent.Army', done)
    fb.op('Mov', dst=ow, src=b.call('ent.Army.get_diplomaticOwner', ar))
    fb.label(done)
    return ow


def _treason_target(fb, b, cx, fac, tgt, refuse):
    """Jump to `refuse` when a hostile order of `fac` on entity `tgt` would be treason; fall through otherwise. Returns the
    register of the target's diplomatic owner (set on the jump path: the owner to log). Treason: every hostile action kind
    (data `hostileAction`: *_Attack, *_Kill, Outpost_* , Sietch_Pillage, Unit_*) lists only status War, so
    `HDiplomacy.canTakeHostileAction` is false for any other status (Peace, Tribute, Alliance) and
    `Faction.onHostileAction` then sets War with Betrayal effects (REVERSING "Treason"). Nobody in the order path
    checks it (`Entity.doAction` does not; the HUD does). Allowed: no diplomatic owner (neutral village, Marauders, ownerless
    militia), our own, or a faction at war with us."""
    ow = _diplomatic_owner(fb, b, cx, tgt)
    ok = _uid('tzok')
    fb.op('JNull', reg=fac, offset=ok)
    fb.op('JNull', reg=ow, offset=ok)
    fb.op('JEq', a=ow, b=fac, offset=ok)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), fac, ow), offset=refuse)
    fb.label(ok)
    return ow


def _action_entity(fb, b, cx, opt_t, opt, no):
    """Register: the entity of a doAction options object (`{actionTarget: EEntity(e)}`; `opt_t` its type); a jump to `no`
    when it has none (null options, another target kind, null entity)."""
    et_t = cx.code.types[opt_t].definition.fields[0].type.value
    et = cx.code.types[et_t].definition
    ei = [c.name.resolve(cx.code) for c in et.constructs].index('EEntity')
    fb.op('JNull', reg=opt, offset=no)
    tg = fb.reg(et_t)
    fb.op('Field', dst=tg, obj=opt, field=0)
    fb.op('JNull', reg=tg, offset=no)
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=tg)
    fb.op('JNotEq', a=ix, b=b.const('i32', ei), offset=no)
    te = fb.reg(et.constructs[ei].params[0].value)
    fb.op('EnumField', dst=te, value=tg, construct=ei, field=0)
    fb.op('JNull', reg=te, offset=no)
    return te


def _treason_log(fb, b, cx, helpers, fac, ent, ow, src, key):
    """Log `dtru` (f, a = the target, to = its diplomatic owner, src = the refusing site) once per `key` per TREASON_LOG_T s.
    Inside the caller's trap."""
    skip = _uid('tzl')
    _throttle(fb, b, cx, 'dtrz', key, TREASON_LOG_T, skip)
    _log_ev(fb, b, cx, helpers, 'dtru', [('f', fb.get(fac, 'kind')), ('a', ent), ('to', fb.get(ow, 'kind')), ('src', src)])
    fb.label(skip)


def _do_on(fb, b, cx, unit, action, target, fac):
    """unit.doAction(action, {actionTarget: EEntity(target)}, fac) (vanilla checkHarvestingTeams' MoveAndDeploy
    shape). Returns the engine result enum. A hostile action (HOSTILE_ACTIONS) on a target whose diplomatic owner is a
    faction we are not at war with is not sent (`_treason_target`): the result is Invalid and `dact` logs it with `why`
    treason (once per army per TREASON_LOG_T s). Every hostile order our rules send goes through here."""
    da = cx.fn('ent.Entity.doAction')
    da_args = [a.value for a in cx.code.types[da.type.value].definition.args]
    t_arg = da_args[2]
    t_tgt = cx.code.types[t_arg].definition.fields[0].type.value
    cons = cx.code.types[t_tgt].definition.constructs
    ee = [c.name.resolve(cx.code) for c in cons].index('EEntity')
    te = fb.reg(cons[ee].params[0].value)
    fb.op('Mov', dst=te, src=target)
    tg = fb.reg(t_tgt)
    fb.op('MakeEnum', dst=tg, construct=ee, args=[te])
    arg = fb.reg(t_arg)
    fb.op('New', dst=arg)
    fb.op('SetField', obj=arg, field=0, src=tg)
    who = fb.reg(da_args[0])
    fb.op('Mov', dst=who, src=unit)
    res = fb.reg(cx.code.types[da.type.value].definition.ret.value)
    bad = ow = None
    if action in HOSTILE_ACTIONS:
        bad = _uid('tzbad')
        ow = _treason_target(fb, b, cx, fac, te, bad)
    fb.op('Call4', dst=res, fun=da.findex.value, arg0=who, arg1=fb.string(action), arg2=arg, arg3=fac)
    _dact_log(fb, b, cx, who, action, fac, res, tgt=te)
    if bad is not None:
        from rules.pairs import invalid_reason
        done, nolog = _uid('tzdone'), _uid('tznolog')
        # A direct attack can supersede micro's last pick without an intervening Move.
        # Focus records its own new target after this returns.
        _if_rejected(fb, b, cx, res, done)
        _clear_attack_cache(fb, b, cx, who)
        fb.op('JAlways', offset=done)
        fb.label(bad)
        invalid_reason(fb, cx, res)
        _throttle(fb, b, cx, 'dtzd', who, TREASON_LOG_T, nolog)
        _dact_log(fb, b, cx, who, action, fac, res, tgt=te, why='treason', to=ow)
        fb.label(nolog)
        fb.label(done)
    return res


def build_hl_dstop_log(cx):
    """aimod_dstop_log(order: AIOrder, kind: String, src: String) -> void."""
    fb = FB(cx, [cx.t('logic.ai.AIOrder'), cx.t('String'), cx.t('String')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    g = fb.try_()
    ot = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ot, value=b.field(0, 'type'))
    fields = [('k', 1), ('src', 2), ('oid', fb.get(0, '__uid')), ('ph', fb.get(0, 'phase')),
              ('ot', ot), ('n', b.field(b.field(0, 'units'), 'length')),
              ('f', fb.get(0, 'orders', 'controller', 'owner', 'kind'))]
    _log_ev(fb, b, cx, cx.helpers, 'dstop', fields)
    fb.end_try(g)
    fb.op('Ret', ret=void)
    return fb.build()


def build_hl_dstop_log_a(cx):
    """aimod_dstop_log_a(order: AIOrder, kind: String, src: String, army: dyn) -> void."""
    fb = FB(cx, [cx.t('logic.ai.AIOrder'), cx.t('String'), cx.t('String'), cx.t('dyn')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    g = fb.try_()
    ot = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ot, value=b.field(0, 'type'))
    who = fb.reg(cx.t('dyn'))
    fb.op('Call1', dst=who, fun=cx.helpers['ent'], arg0=3)
    fields = [('k', 1), ('src', 2), ('oid', fb.get(0, '__uid')), ('ph', fb.get(0, 'phase')),
              ('ot', ot), ('n', b.field(b.field(0, 'units'), 'length')), ('a', who),
              ('f', fb.get(0, 'orders', 'controller', 'owner', 'kind'))]
    _log_ev(fb, b, cx, cx.helpers, 'dstop', fields)
    fb.end_try(g)
    fb.op('Ret', ret=void)
    return fb.build()


def _dstop_log(fb, b, cx, order, kind, army=None):
    """Log `dstop` (k, src = the building rule, oid, ph, ot, n, a for a taken army, f): the
    engine's own `stop` row names no caller for our rules (277 of 414 in match 2026-12-15 were `<none>`). Own trap."""
    helpers = getattr(cx, 'helpers', None)
    if helpers is None:
        return
    from inject import _trap_src
    v = fb.reg(cx.t('void'))
    k_r = fb.string(kind) if isinstance(kind, str) else kind
    s_r = fb.string(_trap_src())
    if army is None:
        fb.op('Call3', dst=v, fun=cx.emit_once('hl_dstop_log', build_hl_dstop_log), arg0=order, arg1=k_r, arg2=s_r)
    else:
        fb.op('Call4', dst=v, fun=cx.emit_once('hl_dstop_log_a', build_hl_dstop_log_a),
              arg0=order, arg1=k_r, arg2=s_r, arg3=fb.dyn(army))


def _order_change(fb, b, cx, order, kind, *args):
    """Stop an AI order (`kind` 'stop', args = the reason enum register), logging `dstop` first. Taking one army out
    of an order is `_take_army`."""
    _dstop_log(fb, b, cx, order, kind)
    return b.call(f'logic.ai.AIOrder.{kind}', order, *args)


def _unlink_army(fb, b, cx, order, army):
    """AIOrder.removeUnit without its cancel (REVERSING "AIOrder.removeUnit"): the army leaves `units`, `unitPaths`
    and the order's abilities together. Both containers must shrink as one: checkRegroupOrder counts arrivals over
    the paths and compares with `units.length`, and the termination closure walks `units[i]` for every `unitPaths`
    key; a path left behind never arrives, an army left without one reads a null path. Cooldowns and noMoveAbilities
    keep their entries, as in vanilla (refreshAbilities rebuilds the ability list from `units`)."""
    b.call('hl.types.ArrayObj.remove', b.field(order, 'units'), fb.dyn(army))
    paths, skip = b.field(order, 'unitPaths'), _uid('ulp')
    fb.op('JNull', reg=paths, offset=skip)
    b.call('haxe.ds.ObjectMap.remove', paths, fb.dyn(army))
    fb.label(skip)
    b.call('logic.ai.AIOrder.removeAbilitiesOfUnit', order, army)


def _take_army(fb, b, cx, order, army, *, preserve_action=False):
    """Take one army out of `order` in any phase; the others keep it. vanilla removeUnit cancels the whole order
    before Action (phase < 5), so every one-army extraction goes through here. The order's last army ends it
    (stop, Cancel), as every caller did by hand; an army not in the order is left alone. Logs `dstop` k removeUnit."""
    _dstop_log(fb, b, cx, order, 'removeUnit', army)
    last, done = _uid('tk_last'), _uid('tk_done')
    fb.op('JSLte', a=b.field(b.field(order, 'units'), 'length'), b=b.const('i32', 1), offset=last)
    fb.op('JSLt', a=b.field(order, 'phase'), b=b.const('i32', PREPARATION), offset=last)  # ph < 2 (Waiting/Planning): async fillMoveSteps holds pre-unlink units
    _unlink_army(fb, b, cx, order, army)
    fb.op('JAlways', offset=done)
    fb.label(last)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', b.field(order, 'units'), fb.dyn(army)), offset=done)
    if preserve_action:
        # stop(Cancel) ends the current action of every remaining member, including a newly accepted Move.
        _unlink_army(fb, b, cx, order, army)
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    b.call('logic.ai.AIOrder.stop', order, cancel)
    fb.label(done)


def _withdraw_home(fb, b, cx, order, army, home, fac, now, rejected):
    """Keep the original order until the Move succeeds, then protect the walk from fight micro."""
    _move_to(fb, b, cx, army, b.field(home, 'posx'), b.field(home, 'posy'), fac, rejected=rejected)
    _take_army(fb, b, cx, order, army, preserve_action=True)
    for key, value in (('rsghome', home), ('rsgrt', now)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, key), fb.dyn(army), fb.dyn(value))
