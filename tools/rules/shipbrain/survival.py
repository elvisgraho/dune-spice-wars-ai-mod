"""Per-ship & per-frigate survival, early disengage, hysteresis healing, and MainBase standoff logic."""
from rules.commands import LEASE_WITHDRAW, OWN_SHIP_SURV, _move_to, _moving_to_point, cmd_lease
from rules.common import *
from rules.shipbrain import (
    SHIP_AF_DEPLOY_HP,
    SHIP_AF_LOCK_MAP,
    SHIP_AF_THREAT_R,
    SHIP_FRIG_FLEE,
    SHIP_FRIG_FLEE_HOT,
    SHIP_LIGHT_FLEE,
    SHIP_LIGHT_FLEE_HOT,
    SHIP_MB_STANDOFF,
    SHIP_REJOIN,
    SHIP_RET_LOCK_MAP,
    _get_strip_orders_fn,
    _kind_eq,
    _skip_non_ship,
    _try_undeploy_ship,
)

SHIP_HOT_MB_R = 85.0        # Enemy MainBase danger radius raising disengage HP threshold
SHIP_HOT_AA_R = 85.0        # Hostile ranged/AA attacker count radius for Frigates
SHIP_HOT_CFRIG_R = 55.0     # Enemy C_Frigate anti-air danger radius for light ships
SHIP_HOT_TURRET_R = 85.0    # Enemy F_Special_2 anti-air turret danger radius for light ships
SHIP_SAFE_THREAT_R = 110.0  # Clear-threat distance around retreat destination (triggers free self-regen)
SHIP_BACKOFF_D = 112.0      # Target standoff distance from enemy MainBase when stepping back (> 105u)
SHIP_GROUND_SCREEN_R = 85.0  # Friendly ground-screen check radius around enemy MainBase
SHP_RDST_MAP = 'shprdst'    # army -> cached safe retreat ent.Structure while disengaging
SHP_AFCD_MAP = 'shpafcd'    # army -> game time C_Frigate_Deployed was last undeployed (25s redeploy cooldown)
SHIP_AF_UNDEP_CD = 25.0     # s: minimum cooldown before re-deploying / marching to deploy C_Frigate


def _build_enemy_mb_near(cx, new_ids):
    """Cached standalone HL helper: `(fac: ent.Faction, u: ent.Entity, radius: f64) -> ent.Structure`.
    Returns nearest live active MainBase of any faction at war with `fac` within `radius` of `u`, else null."""
    fid = cx.__dict__.get('_ship_enemy_mb_near')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')], cx.t('ent.Structure'))
    b = B(fb)
    best = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=best)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    st = _state(fb, b, cx)
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    i, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    zi = b.const('i32', 0)
    best_d = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best_d, src=2)
    d = fb.reg(cx.t('f64'))
    mbe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('floop')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='end')
    of = b.as_a(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction', 'fnext')
    fb.op('JEq', a=of, b=0, offset='fnext')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, of), offset='fnext')
    mbs = b.field(of, 'mainBases')
    fb.op('JNull', reg=mbs, offset='fnext')
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('mloop')
    fb.op('JSGte', a=j, b=b.field(mbs, 'length'), offset='fnext')
    mb = b.as_a(b.call('hl.types.ArrayObj.getDyn', mbs, j), 'ent.Structure', 'mnext')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset='mnext')
    fb.op('Mov', dst=mbe, src=mb)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', mbe), offset='mnext')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', 1, mbe))
    fb.op('JSGt', a=d, b=best_d, offset='mnext')
    fb.op('Mov', dst=best_d, src=d)
    fb.op('Mov', dst=best, src=mb)
    fb.label('mnext')
    fb.op('Incr', dst=j)
    fb.op('JAlways', offset='mloop')
    fb.label('fnext')
    fb.op('Incr', dst=i)
    fb.op('JAlways', offset='floop')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=best)
    fid = fb.build()
    cx.__dict__['_ship_enemy_mb_near'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _build_ground_screen(cx, new_ids):
    """Cached standalone HL helper: `(fac: ent.Faction, center: ent.Entity, radius: f64) -> i32`.
    Counts live friendly non-militia, non-harvester, non-flying armies within `radius` of `center`."""
    fid = cx.__dict__.get('_ship_ground_screen')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')], cx.t('i32'))
    b = B(fb)
    cnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    arr, alen = _my_armies(fb, b, 0, 'end')
    i = fb.reg(cx.t('i32'))
    ae = fb.reg(cx.t('ent.Entity'))
    a = _army_loop(fb, b, arr, alen, i, 'loop', 'end')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='loop')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='loop')
    fb.op('Mov', dst=ae, src=a)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ae, 1), b=2, offset='loop')
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=cnt)
    fid = fb.build()
    cx.__dict__['_ship_ground_screen'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _build_hot_threat(cx, helpers, new_ids):
    """Cached standalone HL helper: `(fac: ent.Faction, u: ent.Army, is_frig: bool) -> bool`.
    True when `u` faces elevated AA/MainBase burst danger:
    - Both: within 85u of an at-war enemy MainBase.
    - Frigate: threat(85u) > 0 AND >= 2 visible at-war armies within 85u that can attack `u`.
    - Light ship: within 55u of visible at-war C_Frigate(_Deployed) or 85u of visible at-war F_Special_2."""
    fid = cx.__dict__.get('_ship_hot_threat')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    emb_fn = _build_enemy_mb_near(cx, new_ids)
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('bool')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    ue = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ue, src=1)
    mb = fb.reg(cx.t('ent.Structure'))
    fb.op('Call3', dst=mb, fun=emb_fn, arg0=0, arg1=ue, arg2=b.const('f64', SHIP_HOT_MB_R))
    fb.op('JNotNull', reg=mb, offset='yes')
    st = _state(fb, b, cx)
    armies = b.field(st, 'armies')
    fb.op('JNull', reg=armies, offset='end')
    alen = b.field(armies, 'length')
    i = fb.reg(cx.t('i32'))
    ee = fb.reg(cx.t('ent.Entity'))
    fb.op('JFalse', cond=2, offset='light')
    # Frigate: threat(85u) > 0 and >= 2 hostile ranged/AA attackers that canAttack(u)
    th = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=th, fun=helpers['threat'], arg0=0, arg1=ue, arg2=b.const('f64', SHIP_HOT_AA_R))
    fb.op('JSLte', a=th, b=b.const('f64', 0), offset='end')
    cnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    r_aa = b.const('f64', SHIP_HOT_AA_R)
    two = b.const('i32', 2)
    x = _army_loop(fb, b, armies, alen, i, 'flp', 'end')
    o = b.call('ent.Entity.get_owner', x)
    fb.op('JNull', reg=o, offset='flp')
    fb.op('JEq', a=o, b=0, offset='flp')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, o), offset='flp')
    fb.op('Mov', dst=ee, src=x)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ee, 0), offset='flp')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ee, ue), b=r_aa, offset='flp')
    atk = b.field(x, 'attacks')
    fb.op('JNull', reg=atk, offset='flp')
    fb.op('JFalse', cond=b.call('ent.comp.AttackComponent.canAttack', atk, ue), offset='flp')
    fb.op('Incr', dst=cnt)
    fb.op('JSLt', a=cnt, b=two, offset='flp')
    fb.op('JAlways', offset='yes')
    # Light ship: C_Frigate within 55u or F_Special_2 within 85u
    fb.label('light')
    r_cf = b.const('f64', SHIP_HOT_CFRIG_R)
    r_fs = b.const('f64', SHIP_HOT_TURRET_R)
    d = fb.reg(cx.t('f64'))
    x2 = _army_loop(fb, b, armies, alen, i, 'llp', 'end')
    o2 = b.call('ent.Entity.get_owner', x2)
    fb.op('JNull', reg=o2, offset='llp')
    fb.op('JEq', a=o2, b=0, offset='llp')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, o2), offset='llp')
    fb.op('Mov', dst=ee, src=x2)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ee, 0), offset='llp')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', ee, ue))
    fb.op('JSGt', a=d, b=r_fs, offset='llp')
    _kind_eq(fb, b, cx, x2, 'F_Special_2', 'yes')
    fb.op('JSGt', a=d, b=r_cf, offset='llp')
    _kind_eq(fb, b, cx, x2, 'C_Frigate', 'yes')
    _kind_eq(fb, b, cx, x2, 'C_Frigate_Deployed', 'yes')
    fb.op('JAlways', offset='llp')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_ship_hot_threat'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _build_safe_retreat_pt(cx, helpers, new_ids):
    """Cached standalone HL helper: `(fac: ent.Faction, u: ent.Army, out_pt: PointImpl) -> bool`.
    Finds nearest safe own structure (`threat(110u) <= 0`) so ships/frigates pull out to safe own ground
    (>= 110u from enemies, triggering free self-regen on C_Frigate / HeavyArmor_Altar F_Frigate and repair at bases).
    Reuses cached `shprdst[ae]` while alive, owned by `fac`, and still safe (`threat <= 0`), preventing oscillation.
    Falls back to nearest active MainBase if every structure currently has nearby enemies."""
    fid = cx.__dict__.get('_ship_safe_retreat_pt')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    pt_t = cx.t('h2d.col.PointImpl')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), pt_t], cx.t('bool'))
    b = B(fb)
    ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ok, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    ue = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ue, src=1)
    rdst_map = _global_map(fb, b, cx, SHP_RDST_MAP)
    best = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=best)
    d, th = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    r_safe = b.const('f64', SHIP_SAFE_THREAT_R)
    zero = b.const('f64', 0)
    se = fb.reg(cx.t('ent.Entity'))

    # Sticky retreat destination: reuse cached safe own structure while alive, owned, and clear of threat
    cv = b.call('haxe.ds.ObjectMap.get', rdst_map, fb.dyn(ue))
    fb.op('JNull', reg=cv, offset='scan')
    cs = b.as_a(cv, 'ent.Structure', 'scan')
    fb.op('Mov', dst=se, src=cs)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='scan')
    co = b.call('ent.Entity.get_owner', se)
    fb.op('JNull', reg=co, offset='scan')
    fb.op('JNotEq', a=co, b=0, offset='scan')
    fb.op('Call3', dst=th, fun=helpers['threat'], arg0=0, arg1=se, arg2=r_safe)
    fb.op('JSGt', a=th, b=zero, offset='scan')
    fb.op('Mov', dst=best, src=cs)
    fb.op('JAlways', offset='write_pt')

    fb.label('scan')
    structs = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset='fb_mb')
    slen = b.field(structs, 'length')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    best_d = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best_d, src=b.const('f64', 1 << 30))
    b.loop_head('sloop')
    fb.op('JSGte', a=i, b=slen, offset='sfin')
    s = b.as_a(b.call('hl.types.ArrayObj.getDyn', structs, i), 'ent.Structure', 'snext')
    fb.op('Mov', dst=se, src=s)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='snext')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', se), b=0, offset='snext')
    fb.op('Call3', dst=th, fun=helpers['threat'], arg0=0, arg1=se, arg2=r_safe)
    fb.op('JSGt', a=th, b=zero, offset='snext')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', ue, se))
    fb.op('JSGte', a=d, b=best_d, offset='snext')
    fb.op('Mov', dst=best_d, src=d)
    fb.op('Mov', dst=best, src=s)
    fb.label('snext')
    fb.op('Incr', dst=i)
    fb.op('JAlways', offset='sloop')
    fb.label('sfin')
    fb.op('JNotNull', reg=best, offset='write')
    fb.label('fb_mb')
    fb.op('Mov', dst=best, src=b.call('ent.Faction.get_mainBase', 0))
    fb.op('JNull', reg=best, offset='end')
    fb.label('write')
    b.call('haxe.ds.ObjectMap.set', rdst_map, fb.dyn(ue), fb.dyn(best))
    fb.label('write_pt')
    fb.op('SetField', obj=2, field=cx.field(pt_t, 'x'), src=b.field(best, 'posx'))
    fb.op('SetField', obj=2, field=cx.field(pt_t, 'y'), src=b.field(best, 'posy'))
    fb.op('Bool', dst=ok, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=ok)
    fid = fb.build()
    cx.__dict__['_ship_safe_retreat_pt'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _build_standoff_pt(cx, new_ids):
    """Cached standalone HL helper: `(fac: ent.Faction, u: ent.Army, mb: ent.Structure, out_pt: PointImpl) -> bool`.
    Computes a standoff point at distance `SHIP_BACKOFF_D` (112u) from enemy MainBase `mb` along the vector from
    `mb` through `u` (falling back to the vector from `mb` toward `fac`'s own MainBase if `u` overlaps `mb`)."""
    fid = cx.__dict__.get('_ship_standoff_pt')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    pt_t = cx.t('h2d.col.PointImpl')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('ent.Structure'), pt_t], cx.t('bool'))
    b = B(fb)
    ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ok, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    fb.op('JNull', reg=3, offset='end')
    f64 = cx.t('f64')
    mx, my = b.field(2, 'posx'), b.field(2, 'posy')
    dx, dy, d2, dd, px, py = (fb.reg(f64) for _ in range(6))
    fb.op('Sub', dst=dx, a=b.field(1, 'posx'), b=mx)
    fb.op('Sub', dst=dy, a=b.field(1, 'posy'), b=my)
    fb.op('Mul', dst=d2, a=dx, b=dx)
    fb.op('Mul', dst=dd, a=dy, b=dy)
    fb.op('Add', dst=d2, a=d2, b=dd)
    fb.op('JSGt', a=d2, b=b.const('f64', 1.0), offset='norm')
    omb = b.call('ent.Faction.get_mainBase', 0)
    fb.op('JNull', reg=omb, offset='end')
    fb.op('Sub', dst=dx, a=b.field(omb, 'posx'), b=mx)
    fb.op('Sub', dst=dy, a=b.field(omb, 'posy'), b=my)
    fb.op('Mul', dst=d2, a=dx, b=dx)
    fb.op('Mul', dst=dd, a=dy, b=dy)
    fb.op('Add', dst=d2, a=d2, b=dd)
    fb.op('JSLte', a=d2, b=b.const('f64', 1.0), offset='end')
    fb.label('norm')
    fb.op('Mov', dst=dd, src=b.call('hxd.$Math.sqrt', d2))
    fb.op('SDiv', dst=dx, a=dx, b=dd)
    fb.op('SDiv', dst=dy, a=dy, b=dd)
    dist = b.const('f64', SHIP_BACKOFF_D)
    fb.op('Mul', dst=px, a=dx, b=dist)
    fb.op('Add', dst=px, a=mx, b=px)
    fb.op('Mul', dst=py, a=dy, b=dist)
    fb.op('Add', dst=py, a=my, b=py)
    fb.op('SetField', obj=3, field=cx.field(pt_t, 'x'), src=px)
    fb.op('SetField', obj=3, field=cx.field(pt_t, 'y'), src=py)
    fb.op('Bool', dst=ok, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=ok)
    fid = fb.build()
    cx.__dict__['_ship_standoff_pt'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def build_ship_survival(cx, helpers, new_ids):
    """Build cached `(fac: ent.Faction, t: f64) -> void` ship & frigate survival pass."""
    fid = cx.__dict__.get('_shipbrain_survival')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    emb_fn = _build_enemy_mb_near(cx, new_ids)
    gscr_fn = _build_ground_screen(cx, new_ids)
    hot_fn = _build_hot_threat(cx, helpers, new_ids)
    safe_fn = _build_safe_retreat_pt(cx, helpers, new_ids)
    soff_fn = _build_standoff_pt(cx, new_ids)
    strip_fn = _get_strip_orders_fn(cx, new_ids)

    fb = FB(cx, [cx.t('ent.Faction'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    arr, alen = _my_armies(fb, b, 0, 'end')
    ret_map = _global_map(fb, b, cx, SHIP_RET_LOCK_MAP)
    af_map = _global_map(fb, b, cx, SHIP_AF_LOCK_MAP)
    rdst_map = _global_map(fb, b, cx, SHP_RDST_MAP)
    afcd_map = _global_map(fb, b, cx, SHP_AFCD_MAP)
    pt_t = cx.t('h2d.col.PointImpl')
    pt = fb.reg(pt_t)
    fb.op('New', dst=pt)
    i = fb.reg(cx.t('i32'))
    ae = fb.reg(cx.t('ent.Entity'))
    f64 = cx.t('f64')
    hp, thr, th = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    is_f, hot, ok = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    why = fb.reg(cx.t('String'))
    fb.op('Mov', dst=why, src=fb.string('lowhp'))
    r_rejoin = _ratio(fb, b, SHIP_REJOIN)
    r_af_hp = _ratio(fb, b, SHIP_AF_DEPLOY_HP)
    r_ff = _ratio(fb, b, SHIP_FRIG_FLEE)
    r_ffh = _ratio(fb, b, SHIP_FRIG_FLEE_HOT)
    r_lf = _ratio(fb, b, SHIP_LIGHT_FLEE)
    r_lfh = _ratio(fb, b, SHIP_LIGHT_FLEE_HOT)
    r_af_th = b.const('f64', SHIP_AF_THREAT_R)
    r_mb = b.const('f64', SHIP_MB_STANDOFF)
    r_gscr = b.const('f64', SHIP_GROUND_SCREEN_R)
    zero = b.const('f64', 0)
    zi = b.const('i32', 0)
    mb = fb.reg(cx.t('ent.Structure'))
    gs = fb.reg(cx.t('i32'))
    mbe = fb.reg(cx.t('ent.Entity'))

    a = _army_loop(fb, b, arr, alen, i, 'loop', 'end')
    _skip_non_ship(fb, b, a, 'loop')
    fb.op('Mov', dst=ae, src=a)
    fb.op('Mov', dst=hp, src=b.call('ent.Entity.get_lifeRatio', ae))
    fb.op('Mov', dst=is_f, src=b.call('ent.Unit.isFrigate', a))

    # ---- A. Hysteresis check on active disengage (`shpret`)
    rv = b.call('haxe.ds.ObjectMap.get', ret_map, fb.dyn(a))
    fb.op('JNull', reg=rv, offset='chk_dep')
    fb.op('JSLt', a=hp, b=r_rejoin, offset='ret_hold')
    b.call('haxe.ds.ObjectMap.remove', ret_map, fb.dyn(a))
    b.call('haxe.ds.ObjectMap.remove', rdst_map, fb.dyn(ae))
    fb.op('JAlways', offset='chk_dep')
    fb.label('ret_hold')
    b.call('haxe.ds.ObjectMap.set', ret_map, fb.dyn(a), fb.dyn(1))
    fb.op('Call2', dst=void, fun=strip_fn, arg0=0, arg1=a)
    # Leaving weapon range doesn't mean the ship made it to repairs. Retry interrupted flights.
    _throttle(fb, b, cx, 'shpretmv', a, 4, 'loop')
    fb.op('Call3', dst=ok, fun=safe_fn, arg0=0, arg1=a, arg2=pt)
    fb.op('JFalse', cond=ok, offset='loop')
    home_x, home_y = b.field(pt, 'x'), b.field(pt, 'y')
    d2 = fb.reg(f64)
    _dist2(fb, b, a, home_x, home_y, d2, fb.reg(f64))
    fb.op('JSLte', a=d2, b=b.const('f64', ROT_HOME_R ** 2), offset='loop')
    _moving_to_point(fb, b, cx, a, home_x, home_y, ROT_HOME_R, 'loop')
    cmd_lease(fb, b, cx, a, OWN_SHIP_SURV, LEASE_WITHDRAW, 8.0, 'loop', new_ids)
    _move_to(fb, b, cx, a, home_x, home_y, 0)
    fb.op('JAlways', offset='loop')

    # ---- B. Deployed C_Frigate_Deployed emergency undeploy
    fb.label('chk_dep')
    fb.op('JFalse', cond=b.call('ent.Unit.isDeployed', a), offset='chk_flee')
    fb.op('JSLt', a=hp, b=r_af_hp, offset='dep_und')
    fb.op('Call3', dst=th, fun=helpers['threat'], arg0=0, arg1=ae, arg2=r_af_th)
    fb.op('JSLte', a=th, b=zero, offset='loop')
    fb.op('Call3', dst=gs, fun=gscr_fn, arg0=0, arg1=ae, arg2=r_af_th)
    fb.op('JSGt', a=gs, b=zi, offset='loop')
    fb.label('dep_und')
    fb.op('Mov', dst=ok, src=_try_undeploy_ship(fb, b, cx, a))
    fb.op('JFalse', cond=ok, offset='loop')
    b.call('haxe.ds.ObjectMap.remove', af_map, fb.dyn(a))
    b.call('haxe.ds.ObjectMap.set', afcd_map, fb.dyn(ae), fb.dyn(1))
    _throttle(fb, b, cx, 'shpaflog', a, 6, 'dep_chkf')
    _log_ev(fb, b, cx, helpers, 'shipaf', [('f', fb.get(0, 'kind')), ('u', ae), ('act', 'undeploy'), ('why', 'danger')])
    fb.label('dep_chkf')
    fb.op('JSLt', a=hp, b=r_ffh, offset='chk_flee')
    fb.op('JAlways', offset='loop')

    # ---- C. Early Disengage Trigger
    fb.label('chk_flee')
    fb.op('Call3', dst=hot, fun=hot_fn, arg0=0, arg1=a, arg2=is_f)
    fb.op('JFalse', cond=is_f, offset='flee_l')
    fb.op('Mov', dst=thr, src=r_ff)
    fb.op('JFalse', cond=hot, offset='flee_cmp')
    fb.op('Mov', dst=thr, src=r_ffh)
    fb.op('JAlways', offset='flee_cmp')
    fb.label('flee_l')
    fb.op('Mov', dst=thr, src=r_lf)
    fb.op('JFalse', cond=hot, offset='flee_cmp')
    fb.op('Mov', dst=thr, src=r_lfh)
    fb.label('flee_cmp')
    fb.op('JSGte', a=hp, b=thr, offset='chk_mb')
    b.call('haxe.ds.ObjectMap.set', ret_map, fb.dyn(a), fb.dyn(1))
    b.call('haxe.ds.ObjectMap.remove', rdst_map, fb.dyn(ae))
    fb.op('Call2', dst=void, fun=strip_fn, arg0=0, arg1=a)
    fb.op('Call3', dst=ok, fun=safe_fn, arg0=0, arg1=a, arg2=pt)
    fb.op('JFalse', cond=ok, offset='flee_log')
    cmd_lease(fb, b, cx, a, OWN_SHIP_SURV, LEASE_WITHDRAW, 8.0, 'flee_log', new_ids)
    _move_to(fb, b, cx, a, b.field(pt, 'x'), b.field(pt, 'y'), 0)
    fb.label('flee_log')
    fb.op('Mov', dst=why, src=fb.string('lowhp'))
    fb.op('JFalse', cond=hot, offset='flee_lg2')
    fb.op('Mov', dst=why, src=fb.string('hot'))
    fb.label('flee_lg2')
    _throttle(fb, b, cx, 'shpretlg', a, 10, 'loop')
    _log_ev(fb, b, cx, helpers, 'shipret', [('f', fb.get(0, 'kind')), ('u', ae), ('hp%', hp), ('why', why)])
    fb.op('JAlways', offset='loop')

    # ---- D. Anti-Solo-Rush & MainBase Standoff
    fb.label('chk_mb')
    fb.op('Call3', dst=mb, fun=emb_fn, arg0=0, arg1=ae, arg2=r_mb)
    fb.op('JNull', reg=mb, offset='loop')
    fb.op('Mov', dst=why, src=fb.string('mb_aa'))
    _kind_eq(fb, b, cx, a, 'C_Frigate', 'mb_back')
    # Non-cloaked ships/frigates (!S_Ship && !V_Ship) hold outside 95u if 0 friendly ground units within 85u of MB
    _kind_eq(fb, b, cx, a, 'S_Ship', 'loop')
    _kind_eq(fb, b, cx, a, 'V_Ship', 'loop')
    fb.op('Mov', dst=mbe, src=mb)
    fb.op('Call3', dst=gs, fun=gscr_fn, arg0=0, arg1=mbe, arg2=r_gscr)
    fb.op('JSGt', a=gs, b=zi, offset='loop')
    fb.op('Mov', dst=why, src=fb.string('mb_solo'))
    fb.label('mb_back')
    b.call('haxe.ds.ObjectMap.set', ret_map, fb.dyn(a), fb.dyn(1))
    fb.op('Call2', dst=void, fun=strip_fn, arg0=0, arg1=a)
    _throttle(fb, b, cx, 'shpmbmv', a, 3, 'loop')
    fb.op('Call4', dst=ok, fun=soff_fn, arg0=0, arg1=a, arg2=mb, arg3=pt)
    fb.op('JFalse', cond=ok, offset='loop')
    _moving_to_point(fb, b, cx, a, b.field(pt, 'x'), b.field(pt, 'y'), 8, 'loop')
    cmd_lease(fb, b, cx, a, OWN_SHIP_SURV, LEASE_WITHDRAW, 8.0, 'loop', new_ids)
    _move_to(fb, b, cx, a, b.field(pt, 'x'), b.field(pt, 'y'), 0, rejected='loop')
    _throttle(fb, b, cx, 'shpmblg', a, 15, 'loop')
    _log_ev(fb, b, cx, helpers, 'shipret', [('f', fb.get(0, 'kind')), ('u', ae), ('hp%', hp), ('why', why)])
    fb.op('JAlways', offset='loop')

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    cx.__dict__['_shipbrain_survival'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid
