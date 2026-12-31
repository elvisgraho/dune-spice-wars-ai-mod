"""Healing destination safety, distance penalties and retreat gathering points."""
from rules.common import *  # noqa: F401,F403
from rules.vgate import gate_site, vanilla_gate

CROSS_PENALTY = 1 << 24  # path-crossed clean (h == 0) refuge: >> max map d^2 + DETOUR^2 (~8e6), << PENALTY (1 << 28)
GUN_CROSS_R = 140        # static-gun retreat hazard radius (u) around enemy Main Bases & armed defensive buildings
GUN_PREFILTER_R = 170    # village-center prefilter radius (GUN_CROSS_R + 30u max building offset)


def _build_struct_armed_cross(cx):
    """aimod_heal_armed_cross(owner, c, ax, ay, sx, sy) -> bool: True when the retreat segment `(ax, ay) -> (sx, sy)`
    passes within `GUN_CROSS_R` (140u) of enemy structure `c`'s active static guns:
    - active enemy Main Base (`get_isMainBase` and `get_isActiveMainBase`), OR
    - reconned (`isReconnedFaction`), non-guest, unoccupied enemy structure with any working, combat-ready, powered
      (`get_power > 0`), ranged (`get_attackRange > 0`) `BaseBuilding` (e.g. `MissileBattery`, armed `NeuralNode`).
    Uses `_crosses` so retreating away from a gun (`dot <= 0`) never triggers. Cached per image."""
    fid = cx.__dict__.get('_heal_struct_armed_cross')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure'), cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('f64')],
            cx.t('bool'))
    b = B(fb)
    owner, c, ax, ay, sx, sy = 0, 1, 2, 3, 4, 5
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=owner, offset='end')
    fb.op('JNull', reg=c, offset='end')
    ce = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ce, src=c)
    px, py = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=px, src=b.field(ce, 'posx'))
    fb.op('Mov', dst=py, src=b.field(ce, 'posy'))
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', c), offset='nmb')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', c), offset='end')
    _crosses(fb, b, cx, ax, ay, sx, sy, px, py, GUN_CROSS_R, 'hit')
    fb.op('JAlways', offset='end')
    fb.label('nmb')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', c, owner), offset='end')
    gz = b.call('ent.Entity.get_zone', ce)
    fb.op('JNull', reg=gz, offset='gzok')
    co = b.call('ent.Entity.get_owner', ce)
    fb.op('JNull', reg=co, offset='gzok')
    fb.op('JNotEq', a=b.field(gz, 'owner'), b=co, offset='end')
    fb.label('gzok')
    sg = b.field(c, 'siege')
    fb.op('JNull', reg=sg, offset='sgok')
    fb.op('JNotNull', reg=b.field(sg, 'occupier'), offset='end')
    fb.label('sgok')
    _crosses(fb, b, cx, ax, ay, sx, sy, px, py, GUN_PREFILTER_R, 'bchk')
    fb.op('JAlways', offset='end')
    fb.label('bchk')
    bp = b.field(c, 'buildings')
    fb.op('JNull', reg=bp, offset='end')
    barr = b.cast(b.field(bp, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=barr, offset='end')
    zero = b.const('f64', 0)
    bi, bn = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=bn, src=b.field(barr, 'length'))
    fb.op('Mov', dst=bi, src=b.const('i32', 0))
    b.loop_head('bl')
    fb.op('JSGte', a=bi, b=bn, offset='end')
    bd = b.cast(b.call('hl.types.ArrayObj.getDyn', barr, bi), 'ent.BaseBuilding')
    fb.op('Incr', dst=bi)
    fb.op('JNull', reg=bd, offset='bl')
    fb.op('JSLte', a=b.call('ent.Entity.get_power', bd), b=zero, offset='bl')
    fb.op('JFalse', cond=b.call('ent.Entity.canFight', bd), offset='bl')
    fb.op('JFalse', cond=b.call('ent.BaseBuilding.get_isWorking', bd), offset='bl')
    fb.op('JSLte', a=b.call('ent.Entity.get_attackRange', bd), b=zero, offset='bl')
    fb.op('Mov', dst=px, src=b.field(bd, 'posx'))
    fb.op('Mov', dst=py, src=b.field(bd, 'posy'))
    _crosses(fb, b, cx, ax, ay, sx, sy, px, py, GUN_CROSS_R, 'hit')
    fb.op('JAlways', offset='bl')
    fb.label('hit')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_heal_struct_armed_cross'] = fid
    return fid


def _build_seg_armed_cross(cx):
    """aimod_heal_seg_armed_cross(owner, s, ax, ay, sx, sy) -> bool: True when `(ax, ay) -> (sx, sy)` crosses any
    at-war enemy active Main Base or reconned armed structure (other than `s`) within `GUN_CROSS_R` (140u).
    Used by fight-retreat (`Warzone`) healing closures where `build_unsafe` has `self == null`. Cached per image."""
    fid = cx.__dict__.get('_heal_seg_armed_cross')
    if fid is not None:
        return fid
    one = _build_struct_armed_cross(cx)
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('f64')],
            cx.t('bool'))
    b = B(fb)
    owner, s, ax, ay, sx, sy = 0, 1, 2, 3, 4, 5
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=owner, offset='end')
    st = _state(fb, b, cx)
    xfs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=xfs, offset='end')
    xfi, xfn, xsi, xsn = (fb.reg(cx.t('i32')) for _ in range(4))
    xf = fb.reg(cx.t('ent.Faction'))
    ce = fb.reg(cx.t('ent.Entity'))
    hit = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=xfn, src=b.field(xfs, 'length'))
    fb.op('Mov', dst=xfi, src=b.const('i32', 0))
    b.loop_head('fl')
    fb.op('JSGte', a=xfi, b=xfn, offset='end')
    fb.op('Mov', dst=xf, src=b.cast(b.call('hl.types.ArrayObj.getDyn', xfs, xfi), 'ent.Faction'))
    fb.op('Incr', dst=xfi)
    fb.op('JNull', reg=xf, offset='fl')
    fb.op('JEq', a=xf, b=owner, offset='fl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, owner, xf), offset='fl')
    xss = b.cast(fb.get(xf, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=xss, offset='fl')
    fb.op('Mov', dst=xsn, src=b.field(xss, 'length'))
    fb.op('Mov', dst=xsi, src=b.const('i32', 0))
    b.loop_head('sl')
    fb.op('JSGte', a=xsi, b=xsn, offset='fl')
    c = b.cast(b.call('hl.types.ArrayObj.getDyn', xss, xsi), 'ent.Structure')
    fb.op('Incr', dst=xsi)
    fb.op('JNull', reg=c, offset='sl')
    fb.op('Mov', dst=ce, src=c)
    fb.op('JEq', a=ce, b=s, offset='sl')
    fb.op('CallN', dst=hit, fun=one, args=[owner, c, ax, ay, sx, sy])
    fb.op('JFalse', cond=hit, offset='sl')
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='end')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_heal_seg_armed_cross'] = fid
    return fid


def _pass_cached_f64(fb, b, cx, pass_on, map_name, owner, key_ent, dst, compute_fn):
    """Read or fill f64 register `dst` in the micro-pass cache `map_name` (owner -> key_ent -> f64) when `pass_on` is
    true; otherwise run `compute_fn(dst)` uncached. Keeps `inner` definitely assigned on every path."""
    u = _uid('upc')
    miss, done = u + 'm', u + 'd'
    inner = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('Null', dst=inner)
    fb.op('JFalse', cond=pass_on, offset=miss)
    fb.op('Mov', dst=inner, src=_fac_map(fb, b, cx, map_name, owner))
    cv = b.call('haxe.ds.ObjectMap.get', inner, fb.dyn(key_ent))
    fb.op('JNull', reg=cv, offset=miss)
    fb.op('SafeCast', dst=dst, src=cv)
    fb.op('JAlways', offset=done)
    fb.label(miss)
    compute_fn(dst)
    fb.op('JNull', reg=inner, offset=done)
    b.call('haxe.ds.ObjectMap.set', inner, fb.dyn(key_ent), fb.dyn(dst))
    fb.label(done)


def build_unsafe(cx, threat, own, pw, terrain):
    """aimod_unsafe(s, self, sticky, fac) -> judged for s's owner, else fac, else self's owner (an ownerless allied
    sietch: Fremen kept retreating to Karlon in Atreides land, into the fight there, rated safe as owner-less);
    0 safe & uncrossed, 1 contested & uncrossed: threat(owner, s) > own(owner, s, without self) *
    (sticky ? STICKY : 1), 2 path-crossed ONLY with clean destination (h <= 0): self's straight walk to s crosses a
    besieged own structure, at-war enemy Main Base (90u gun circle when within CROSS_R, CROSS_R beyond), at-war village
    with threat >= RALLY_MIN_H, or rally danger structure, while s itself has zero hostiles (clean fallback when all
    uncrossed refuges are blocked), 3 truly unsafe: threat > (own + power of self) * OVERWHELM, within RALLY_MIN of
    the owner's running rally's danger structure, or path-crossed with hostiles at s (h > 0).
    Single-pass cache (owned and cleared on entry & exit by `_micro_owner`): when `umf[state]` is set and `umt[state]`
    equals `state.time`, reuses `threat(owner, s, SAFE_R)` (`uht`), `threat(owner, ce, LOCAL)` (`uhtl`), and
    `own(owner, s, SAFE_R, null)` (`uho`, only when `self == null` or `getDistTo(self, s) > SAFE_R`) per `(owner, ent)`.
    Self exclusion (when `self` is within `SAFE_R`), route crossings, `sticky`, and rally danger stay candidate-specific."""
    fb = FB(cx, [cx.t('ent.Structure'), cx.t('ent.Army'), cx.t('bool'), cx.t('ent.Faction')], cx.t('i32'))
    b = B(fb)
    from rules import cost  # lazy: rules.cost imports the log helpers of rules.common
    t0 = cost.start(fb, cx)
    res = fb.reg(cx.t('i32'))
    fb.op('Int', dst=res, ptr=cx.code.add_i32(0).value)
    fb.op('JNull', reg=0, offset='end')
    owner = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=owner, src=b.call('ent.Entity.get_owner', 0))
    fb.op('JNotNull', reg=owner, offset='ownok')
    fb.op('Mov', dst=owner, src=3)
    fb.op('JNotNull', reg=owner, offset='ownok')
    fb.op('JNull', reg=1, offset='end')
    fb.op('Mov', dst=owner, src=b.call('ent.Entity.get_owner', 1))
    fb.op('JNull', reg=owner, offset='end')
    fb.label('ownok')
    st = _state(fb, b, cx)
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(st, 'time'))
    # Active micro-pass check: cache is valid only while `_micro_owner` holds `umf[st]` at this exact `state.time`.
    pass_on = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=pass_on, value=False)
    pm_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'umf'), fb.dyn(st))
    fb.op('JNull', reg=pm_, offset='pchk')
    pt_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'umt'), fb.dyn(st))
    fb.op('JNull', reg=pt_, offset='pchk')
    ptf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ptf, src=pt_)
    fb.op('JNotEq', a=ptf, b=now, offset='pchk')
    fb.op('Bool', dst=pass_on, value=True)
    fb.label('pchk')
    s = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=s, src=0)
    # rally running: structures next to the danger are off limits
    rd = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(owner))
    fb.op('JNull', reg=rd, offset='norly')
    rq = fb.reg(cx.t('f64'))
    rt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rlyt'), fb.dyn(owner))
    fb.op('JNull', reg=rt, offset='norly')
    fb.op('SafeCast', dst=rq, src=rt)
    fb.op('Sub', dst=rq, a=now, b=rq)
    fb.op('JSGt', a=rq, b=b.const('f64', RALLY_HOLD), offset='norly')
    re_ = b.cast(rd, 'ent.Entity')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', s, re_), b=b.const('f64', RALLY_MIN), offset='norly')
    fb.op('Int', dst=res, ptr=cx.code.add_i32(3).value)
    fb.op('JAlways', offset='end')
    fb.label('norly')
    # the walk there passes our structure under at-war siege, or the rally's danger structure: through the enemy
    # (Fremen liberating Tsimlat: Harkonnen's strand sent 4 armies from Tabiel past them to Had-Al'riyah, rated safe
    # by the threat around it alone); not when self already stands within CROSS_R of it (in that fight)
    crossed = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=crossed, value=False)
    cguard = fb.try_()  # inside vanilla's heal sort: an exception here must not escape (flag, no jump out)
    fb.op('JNull', reg=1, offset='nocross')
    sx, sy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    ax, ay = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    px, py = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sx, src=b.field(s, 'posx'))
    fb.op('Mov', dst=sy, src=b.field(s, 'posy'))
    fb.op('Mov', dst=ax, src=b.field(1, 'posx'))
    fb.op('Mov', dst=ay, src=b.field(1, 'posy'))
    cr, ch, loc_r = b.const('f64', CROSS_R), b.const('f64', RALLY_MIN_H), b.const('f64', LOCAL)
    ce = fb.reg(cx.t('ent.Entity'))
    cq = fb.reg(cx.t('f64'))
    cbf = fb.reg(cx.t('ent.Faction'))
    crs = b.cast(fb.get(owner, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=crs, offset='crly')
    ci, cn = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cn, src=b.field(crs, 'length'))
    fb.op('Mov', dst=ci, src=b.const('i32', 0))
    b.loop_head('cl')
    fb.op('JSGte', a=ci, b=cn, offset='crly')
    c = b.cast(b.call('hl.types.ArrayObj.getDyn', crs, ci), 'ent.Structure')
    fb.op('Incr', dst=ci)
    fb.op('JNull', reg=c, offset='cl')
    # an active siege (SiegeComponent is on every village: besieger or occupier set) by a faction at war with us;
    # cheap tests first: geometry (_crosses) before threat(owner, ce, LOCAL), matching loop 2
    csg = b.field(c, 'siege')
    fb.op('JNull', reg=csg, offset='cl')
    fb.op('Mov', dst=cbf, src=b.field(csg, 'besiegingFaction'))
    fb.op('JNotNull', reg=cbf, offset='cbf')
    fb.op('Mov', dst=cbf, src=b.call('ent.comp.SiegeComponent.getOccupierFaction', csg))
    fb.op('JNull', reg=cbf, offset='cl')
    fb.label('cbf')
    fb.op('JEq', a=cbf, b=owner, offset='cl')
    fb.op('Mov', dst=ce, src=c)
    fb.op('JEq', a=ce, b=s, offset='cl')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', 1, ce), b=cr, offset='cl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, owner, cbf), offset='cl')
    fb.op('Mov', dst=px, src=b.field(ce, 'posx'))
    fb.op('Mov', dst=py, src=b.field(ce, 'posy'))
    _crosses(fb, b, cx, ax, ay, sx, sy, px, py, CROSS_R, 'clh')
    fb.op('JAlways', offset='cl')
    fb.label('clh')
    _pass_cached_f64(fb, b, cx, pass_on, 'uhtl', owner, ce, cq,
                     lambda d: fb.op('Call3', dst=d, fun=threat, arg0=owner, arg1=ce, arg2=loc_r))
    fb.op('JSLt', a=cq, b=ch, offset='cl')
    fb.op('JAlways', offset='cross')
    fb.label('crly')
    # ... or an enemy village with real power around it (an at-war faction's structure with a siege component, threat within LOCAL
    # >= RALLY_MIN_H: its militia, turrets and the armies at it): the walk to a supply point past it is a gauntlet whatever the
    # supply point itself reads (killplan 20261217-203635: Fremen's starving stack at 620,886 took the nearest sietch, Arslulah
    # 833,713, 47 from Ulval, over Arn-Al'nit 411 away on a clear line; both read contested). Not one self already stands within
    # CROSS_R of (that fight is the retreat logic's), nor s itself
    xfs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=xfs, offset='xvd')
    xfi, xfn, xsi, xsn = (fb.reg(cx.t('i32')) for _ in range(4))
    xf = fb.reg(cx.t('ent.Faction'))
    is_mb, arm_hit = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    armed_cross = _build_struct_armed_cross(cx)
    fb.op('Mov', dst=xfn, src=b.field(xfs, 'length'))
    fb.op('Mov', dst=xfi, src=b.const('i32', 0))
    b.loop_head('xvf')
    fb.op('JSGte', a=xfi, b=xfn, offset='xvd')
    fb.op('Mov', dst=xf, src=b.cast(b.call('hl.types.ArrayObj.getDyn', xfs, xfi), 'ent.Faction'))
    fb.op('Incr', dst=xfi)
    fb.op('JNull', reg=xf, offset='xvf')
    fb.op('JEq', a=xf, b=owner, offset='xvf')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, owner, xf), offset='xvf')
    xss = b.cast(fb.get(xf, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=xss, offset='xvf')
    fb.op('Mov', dst=xsn, src=b.field(xss, 'length'))
    fb.op('Mov', dst=xsi, src=b.const('i32', 0))
    b.loop_head('xvs')
    fb.op('JSGte', a=xsi, b=xsn, offset='xvf')
    c = b.cast(b.call('hl.types.ArrayObj.getDyn', xss, xsi), 'ent.Structure')
    fb.op('Incr', dst=xsi)
    fb.op('JNull', reg=c, offset='xvs')
    fb.op('Mov', dst=ce, src=c)
    fb.op('JEq', a=ce, b=s, offset='xvs')
    # Static-gun corridor check (active enemy Main Base OR reconned armed defensive structure like MissileBattery /
    # armed NeuralNode): runs at ALL distances (including dist(self, ce) <= CROSS_R) because `_crosses` only fires when
    # the retreat path passes within GUN_CROSS_R (140u) toward/past the gun, never when retreating directly away.
    fb.op('CallN', dst=arm_hit, fun=armed_cross, args=[owner, c, ax, ay, sx, sy])
    fb.op('JTrue', cond=arm_hit, offset='cross')
    fb.op('Mov', dst=is_mb, src=b.call('ent.Structure.get_isMainBase', c))
    fb.op('JTrue', cond=is_mb, offset='xvs')
    fb.op('JNull', reg=b.field(c, 'siege'), offset='xvs')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', 1, ce), b=cr, offset='xvs')
    fb.op('Mov', dst=px, src=b.field(ce, 'posx'))
    fb.op('Mov', dst=py, src=b.field(ce, 'posy'))
    _crosses(fb, b, cx, ax, ay, sx, sy, px, py, CROSS_R, 'xvh')
    fb.op('JAlways', offset='xvs')
    fb.label('xvh')
    _pass_cached_f64(fb, b, cx, pass_on, 'uhtl', owner, ce, cq,
                     lambda d: fb.op('Call3', dst=d, fun=threat, arg0=owner, arg1=ce, arg2=loc_r))
    fb.op('JSLt', a=cq, b=ch, offset='xvs')
    fb.op('JAlways', offset='cross')
    fb.label('xvd')
    rd2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(owner))
    fb.op('JNull', reg=rd2, offset='nocross')
    fb.op('Mov', dst=ce, src=b.cast(rd2, 'ent.Entity'))
    fb.op('JNull', reg=ce, offset='nocross')
    fb.op('JEq', a=ce, b=s, offset='nocross')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', 1, ce), b=cr, offset='nocross')
    fb.op('Mov', dst=px, src=b.field(ce, 'posx'))
    fb.op('Mov', dst=py, src=b.field(ce, 'posy'))
    _crosses(fb, b, cx, ax, ay, sx, sy, px, py, CROSS_R, 'cross')
    fb.op('JAlways', offset='nocross')
    fb.label('cross')
    fb.op('Bool', dst=crossed, value=True)
    fb.label('nocross')
    fb.end_try(cguard)
    rng = b.const('f64', SAFE_R)
    h, m = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _pass_cached_f64(fb, b, cx, pass_on, 'uht', owner, s, h,
                     lambda d: fb.op('Call3', dst=d, fun=threat, arg0=owner, arg1=s, arg2=rng))
    fb.op('JFalse', cond=crossed, offset='ncr')
    # Path crossed an enemy/siege/rally: securely defended refuges (h <= 0 or h <= m -> 2) stay strictly ahead of
    # contested/hostile-occupied refuges (h > m -> 3), so a defended friendly village isn't beaten by a far sietch.
    fb.op('Int', dst=res, ptr=cx.code.add_i32(2).value)
    fb.label('ncr')
    # m = own * terrain * (sticky ? STICKY : 1) >= 0, so h <= 0 is always safe (res is 0, or 2 if crossed): skip own/terrain/pw
    fb.op('JSLte', a=h, b=b.const('f64', 0), offset='end')
    # When self is null or beyond SAFE_R of s, own(owner, s, SAFE_R, self) == own(owner, s, SAFE_R, null) bit-for-bit;
    # when self stands within SAFE_R, keep the exact uncached self-excluded call.
    fb.op('JNull', reg=1, offset='own_sh')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', 1, s), b=rng, offset='own_sh')
    fb.op('CallN', dst=m, fun=own, args=[owner, s, rng, 1])
    fb.op('JAlways', offset='own_ok')
    fb.label('own_sh')
    nul_a = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=nul_a)
    _pass_cached_f64(fb, b, cx, pass_on, 'uho', owner, s, m,
                     lambda d: fb.op('CallN', dst=d, fun=own, args=[owner, s, rng, nul_a]))
    fb.label('own_ok')
    tf = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=tf, fun=terrain, arg0=owner, arg1=b.call('ent.Entity.get_zone', s))
    fb.op('Mul', dst=m, a=m, b=tf)  # defending our own village: we heal and resupply there
    m2, p = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=m2, src=m)
    fb.op('JNull', reg=1, offset='noself')
    fb.op('Call1', dst=p, fun=pw, arg0=1)
    fb.op('Mul', dst=p, a=p, b=tf)
    fb.op('Add', dst=m2, a=m2, b=p)
    fb.label('noself')
    fb.op('Mul', dst=m2, a=m2, b=_ratio(fb, b, OVERWHELM))
    fb.op('JFalse', cond=2, offset='cmp')
    fb.op('Mul', dst=m, a=m, b=_ratio(fb, b, STICKY))
    fb.label('cmp')
    fb.op('JSLte', a=h, b=m, offset='end')
    # the owner's active main base: never merely contested, its guns fight with us (only overwhelming counts):
    # Fremen's retreat from Grim-po skipped Tabr 236 away as contested and fled 320 to Sabnun
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', 0), offset='nmb')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', 0), b=owner, offset='nmb')
    fb.op('JSLte', a=h, b=m2, offset='end')
    fb.label('nmb')
    fb.op('JTrue', cond=crossed, offset='cr_bad')
    fb.op('Int', dst=res, ptr=cx.code.add_i32(1).value)
    fb.op('JSLte', a=h, b=m2, offset='end')
    fb.label('cr_bad')
    fb.op('Int', dst=res, ptr=cx.code.add_i32(3).value)
    fb.label('end')
    cost.stop(fb, b, cx, 'hook.unsafe', t0)
    fb.op('Ret', ret=res)
    return fb.build()



def _retreat_clear(fb, b, cx, d, heal_log):
    """Fight retreat (warzone key closure, arg 1 = a healing structure): a structure within RETREAT_CLEAR of the
    warzone centroid is inside the fight, + PENALTY (any farther one wins; all inside: the nearest still does); a main
    base never (its guns).
    Smugglers retreated from Tsimrekh to Annarekh, 75 from the fight: the retreat fired every 5 s for a minute
    while they stood there at balance 0.25 -> 0 and lost half their army (296k -> 154k). Logs heal act `infight`."""
    done = _uid('rc')
    # a main base is exempt: its guns fight with us (leaving it would abandon the base to a fight at its walls)
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', 1), offset=done)
    c = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=c, offset=done)
    dx, dy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dx, a=b.field(1, 'posx'), b=b.field(c, 'x'))
    fb.op('Sub', dst=dy, a=b.field(1, 'posy'), b=b.field(c, 'y'))
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('JSGte', a=dx, b=b.const('f64', RETREAT_CLEAR * RETREAT_CLEAR), offset=done)
    fb.op('Add', dst=d, a=d, b=b.const('f64', PENALTY))
    heal_log('infight', None, None)
    fb.label(done)



def _retreat_side(fb, b, cx, d):
    """Fight retreat on our land (the warzone centroid's zone is the structure owner's): a healing structure on the
    enemy's side of the fight (dot(s - c, e - c) > 0, e = centroid of warzone.getEnemies) gets + DETOUR^2: the
    retreat goes back into our land, not into the pursuers' path (Fremen retreated to Qartsan, where Atreides were
    heading). Off our land nothing changes: home stays the goal even with the enemy in between."""
    done = _uid('rs')
    so = b.call('ent.Entity.get_owner', 1)
    fb.op('JNull', reg=so, offset=done)
    c = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=c, offset=done)
    cxr, cyr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cxr, src=b.field(c, 'x'))
    fb.op('Mov', dst=cyr, src=b.field(c, 'y'))
    gs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    world = b.field(b.field(gs, 'inst'), 'world')
    fb.op('JNull', reg=world, offset=done)
    z = b.call('world.World.getZoneAt', world, cxr, cyr)
    fb.op('JNull', reg=z, offset=done)
    fb.op('JNotEq', a=b.field(z, 'owner'), b=so, offset=done)
    gen = cx.fn('logic.state.Warzone.getEnemies')
    gargs = [a.value for a in cx.code.types[gen.type.value].definition.args]
    n1, n2 = fb.reg(gargs[2]), fb.reg(gargs[3])
    fb.op('Null', dst=n1)
    fb.op('Null', dst=n2)
    fac = fb.reg(gargs[1])
    fb.op('Mov', dst=fac, src=so)
    en = b.call('logic.state.Warzone.getEnemies', 0, fac, n1, n2)
    fb.op('JNull', reg=en, offset=done)
    k, cnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    ex, ey, q, w = (fb.reg(cx.t('f64')) for _ in range(4))
    for r in (ex, ey):
        fb.op('Mov', dst=r, src=b.const('f64', 0))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    head, edone = _uid('rse'), _uid('rsd')
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(en, 'length'), offset=edone)
    e = b.cast(b.call('hl.types.ArrayObj.getDyn', en, k), 'ent.Entity')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=e, offset=head)
    fb.op('Add', dst=ex, a=ex, b=b.field(e, 'posx'))
    fb.op('Add', dst=ey, a=ey, b=b.field(e, 'posy'))
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset=head)
    fb.label(edone)
    fb.op('JSLte', a=cnt, b=b.const('i32', 0), offset=done)
    fb.op('ToSFloat', dst=w, src=cnt)
    fb.op('SDiv', dst=ex, a=ex, b=w)
    fb.op('SDiv', dst=ey, a=ey, b=w)
    fb.op('Sub', dst=ex, a=ex, b=cxr)
    fb.op('Sub', dst=ey, a=ey, b=cyr)
    fb.op('Sub', dst=q, a=b.field(1, 'posx'), b=cxr)
    fb.op('Mul', dst=q, a=q, b=ex)
    fb.op('Sub', dst=w, a=b.field(1, 'posy'), b=cyr)
    fb.op('Mul', dst=w, a=w, b=ey)
    fb.op('Add', dst=q, a=q, b=w)
    fb.op('JSLte', a=q, b=b.const('f64', 0), offset=done)
    fb.op('Add', dst=d, a=d, b=b.const('f64', DETOUR * DETOUR))
    fb.label(done)



def _gather_point(fb, b, cx, jf, d, d0, lvl, is_army):
    """One place to fall back to (heal key, arg 1 = a healing structure): while jf's rally runs, its rally point
    (map `rlyp`) for an army / a fight within RALLY_R of the rally's D; else the structure jf's last fight retreat committed to (map `rgp`, set by _retreat_commit) within
    RG_T s, for a fight / an army within LOCAL of that fight's centroid (`rgx` / `rgy`). It wins (key 0) unless
    overwhelming (lvl 2), fled from (army at it in contact), in the fight or on the enemy's side (any penalty but the
    contested detour on the original key d0): each
    army otherwise picked its own nearest safe structure (Fremen at Grim-po: two fled 320 to Sabnun, the rest
    elsewhere) and the force couldn't regroup."""
    done, hit = _uid('gp'), _uid('gph')
    fb.op('JNull', reg=jf, offset=done)
    fb.op('JSGt', a=lvl, b=b.const('i32', 2), offset=done)
    # only the contested detour (lvl 1) or path-crossed clean penalty (lvl 2) may have been added
    # (no flee / overwhelming / in-fight / enemy-side / guest / noslot penalty)
    lim = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=lim, src=d0)
    gl, gl2 = _uid('gpl'), _uid('gpl2')
    fb.op('JSLt', a=lvl, b=b.const('i32', 1), offset=gl)
    fb.op('JSGt', a=lvl, b=b.const('i32', 1), offset=gl2)
    fb.op('Add', dst=lim, a=lim, b=b.const('f64', DETOUR * DETOUR))
    fb.op('JAlways', offset=gl)
    fb.label(gl2)
    fb.op('Add', dst=lim, a=lim, b=b.const('f64', CROSS_PENALTY))
    fb.label(gl)
    fb.op('JSGt', a=d, b=lim, offset=done)
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=1)
    q, px, py = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    # where the asking army / the fight is
    if is_army:
        fb.op('Mov', dst=px, src=b.field(0, 'posx'))
        fb.op('Mov', dst=py, src=b.field(0, 'posy'))
    else:
        c = b.call('logic.state.Warzone.get_centroid', 0)
        fb.op('JNull', reg=c, offset=done)
        fb.op('Mov', dst=px, src=b.field(c, 'x'))
        fb.op('Mov', dst=py, src=b.field(c, 'y'))
    rly = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(jf))
    nor = _uid('gpn')
    fb.op('JNull', reg=rly, offset=nor)
    # a rally runs: its point, for armies / fights in its reach (RALLY_R of D; a fight at another front keeps its
    # own choice)
    rde = b.cast(rly, 'ent.Entity')
    fb.op('JNull', reg=rde, offset=nor)
    dx, dy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dx, a=px, b=b.field(rde, 'posx'))
    fb.op('Sub', dst=dy, a=py, b=b.field(rde, 'posy'))
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('JSGt', a=dx, b=b.const('f64', RALLY_R * RALLY_R), offset=nor)
    fb.op('JEq', a=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rlyp'), fb.dyn(jf)), b=fb.dyn(se),
          offset=hit)
    fb.op('JAlways', offset=done)  # in the rally's reach: only its point
    fb.label(nor)
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rgp'), fb.dyn(jf)), b=fb.dyn(se),
          offset=done)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rgpt'), fb.dyn(jf))
    fb.op('JNull', reg=tv, offset=done)
    fb.op('SafeCast', dst=q, src=tv)
    fb.op('Sub', dst=q, a=b.field(_state(fb, b, cx), 'time'), b=q)
    fb.op('JSGt', a=q, b=b.const('f64', RG_T), offset=done)
    for v, nm in ((px, 'rgx'), (py, 'rgy')):
        gv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, nm), fb.dyn(jf))
        fb.op('JNull', reg=gv, offset=done)
        fb.op('SafeCast', dst=q, src=gv)
        fb.op('Sub', dst=v, a=v, b=q)
        fb.op('Mul', dst=v, a=v, b=v)
    fb.op('Add', dst=px, a=px, b=py)
    fb.op('JSGt', a=px, b=b.const('f64', LOCAL * LOCAL), offset=done)
    fb.label(hit)
    gh2 = _uid('gph2')
    fb.op('JEq', a=lvl, b=b.const('i32', 2), offset=gh2)
    fb.op('Mov', dst=d, src=b.const('f64', 0))
    fb.op('JAlways', offset=done)
    fb.label(gh2)
    fb.op('Mov', dst=d, src=b.const('f64', CROSS_PENALTY))
    fb.label(done)



def _retreat_commit(fb, b, cx, d, jf):
    """Fight retreat (warzone key closure, arg 0 = the Warzone, arg 1 = a healing structure, d = its key): the
    structure the retreat picks first is kept HEAL_COMMIT s (key 0: it wins the sort), then re-chosen. Vanilla
    re-issues the retreat Resupply every tick and the keys move with the threat, so the target flipped every few
    s (Fremen: Ur-Al'nun / Qartsan / Arkdad, armies turned back and forth and 2 died at Qartsan). Rounds: all calls
    of one tick share state.time; the min-key structure of a round (maps hcb / hck / hcr) is committed at the next
    round if that one follows within 1 s (maps hcs / hct)."""
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    wz = fb.dyn(0)
    hcs, hct, hcb, hck, hcr = (_global_map(fb, b, cx, nm) for nm in ('hcs', 'hct', 'hcb', 'hck', 'hcr'))
    q, r = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=1)
    done, track, newr, keep = _uid('rc'), _uid('rct'), _uid('rcn'), _uid('rck')
    # an active commit: the committed structure wins
    ct = b.call('haxe.ds.ObjectMap.get', hct, wz)
    fb.op('JNull', reg=ct, offset=track)
    fb.op('SafeCast', dst=q, src=ct)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', HEAL_COMMIT), offset=track)
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', hcs, wz), b=fb.dyn(se), offset=done)
    fb.op('Mov', dst=d, src=b.const('f64', 0))
    fb.op('JAlways', offset=done)
    # no commit: track this round's best; a new round commits the previous one's best (if it was the last tick)
    fb.label(track)
    rv = b.call('haxe.ds.ObjectMap.get', hcr, wz)
    fb.op('JNull', reg=rv, offset=newr)
    fb.op('SafeCast', dst=r, src=rv)
    fb.op('JEq', a=r, b=now, offset=keep)
    fb.op('Sub', dst=q, a=now, b=r)
    fb.op('JSGt', a=q, b=b.const('f64', 1), offset=newr)
    pb = b.call('haxe.ds.ObjectMap.get', hcb, wz)
    fb.op('JNull', reg=pb, offset=newr)
    b.call('haxe.ds.ObjectMap.set', hcs, wz, pb)
    b.call('haxe.ds.ObjectMap.set', hct, wz, fb.dyn(now))
    b.call('haxe.ds.ObjectMap.remove', hcr, wz)
    # the faction's fall-back point for this area (_gather_point): other retreats / heal trips nearby join it
    rgd = _uid('rgd')
    fb.op('JNull', reg=jf, offset=rgd)
    gc = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=gc, offset=rgd)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rgp'), fb.dyn(jf), pb)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rgpt'), fb.dyn(jf), fb.dyn(now))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rgx'), fb.dyn(jf), fb.dyn(b.field(gc, 'x')))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rgy'), fb.dyn(jf), fb.dyn(b.field(gc, 'y')))
    fb.label(rgd)
    fb.op('JNotEq', a=pb, b=fb.dyn(se), offset=done)
    fb.op('Mov', dst=d, src=b.const('f64', 0))
    fb.op('JAlways', offset=done)
    fb.label(newr)
    b.call('haxe.ds.ObjectMap.set', hcr, wz, fb.dyn(now))
    b.call('haxe.ds.ObjectMap.set', hcb, wz, fb.dyn(se))
    b.call('haxe.ds.ObjectMap.set', hck, wz, fb.dyn(d))
    fb.op('JAlways', offset=done)
    fb.label(keep)
    kv = b.call('haxe.ds.ObjectMap.get', hck, wz)
    fb.op('JNull', reg=kv, offset=newr)
    fb.op('SafeCast', dst=q, src=kv)
    fb.op('JSGte', a=d, b=q, offset=done)
    b.call('haxe.ds.ObjectMap.set', hcb, wz, fb.dyn(se))
    b.call('haxe.ds.ObjectMap.set', hck, wz, fb.dyn(d))
    fb.label(done)



def _micro_owner(cx, new_ids):
    """Both AIUnits.unitMicroManagement call sites (onReady, regularUpdate) -> wrapper: map `umf` (State -> the
    faction whose micro runs) and single-pass threat/own cache for `build_unsafe` set around the call.
    Cache ownership:
    - writer/owner: `_micro_owner` (entry + exit) and `build_unsafe` (read/fill only while active)
    - maps: `umf` (State -> Faction), `umt` (State -> f64 `state.time`), `uht` (owner -> Entity -> threat SAFE_R),
      `uhtl` (owner -> Entity -> threat LOCAL), `uho` (owner -> Entity -> own SAFE_R without exclusion)
    - perspective: outer key is `owner` (per-faction fog/war/own); never shared across factions
    - validity: strictly one `AIUnits.unitMicroManagement` pass at one `state.time`
    - release: `ObjectMap.clear` on `uht`/`uhtl`/`uho` and `remove` on `umf`/`umt` on both entry and exit (zero entries
      retained between passes; registered in GLOBALS for sweep.py)."""
    orig = cx.fn('logic.ai.AIUnits.unitMicroManagement')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    g = fb.try_()
    st = _state(fb, b, cx)
    for nm in ('uht', 'uhtl', 'uho'):
        b.call('haxe.ds.ObjectMap.clear', _global_map(fb, b, cx, nm))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'umf'), fb.dyn(st),
           fb.dyn(b.call('logic.ai.AIModule.get_aiOwner', 0)))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'umt'), fb.dyn(st),
           fb.dyn(b.field(st, 'time')))
    fb.end_try(g)
    r = fb.reg(ft.ret.value)
    fb.op('CallN', dst=r, fun=orig.findex.value, args=list(range(len(args))))
    g2 = fb.try_()
    st2 = _state(fb, b, cx)
    for nm in ('uht', 'uhtl', 'uho'):
        b.call('haxe.ds.ObjectMap.clear', _global_map(fb, b, cx, nm))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'umf'), fb.dyn(st2))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'umt'), fb.dyn(st2))
    fb.end_try(g2)
    fb.op('Ret', ret=r)
    w = fb.build()
    new_ids.add(w)
    return _redirect(cx, 'logic.ai.AIUnits.unitMicroManagement',
                     ['logic.ai.AIUnits.onReady', 'logic.ai.AIUnits.regularUpdate'], w, new_ids, 0, ('controller', 'owner'))



def safe_heal(cx, unsafe, new_ids, threat_now, own, pw, threat, helpers):
    """Redirect the healing-structure sort closures to wrappers: key + PENALTY if the structure is unsafe."""
    report = {'micro-owner': _micro_owner(cx, new_ids)}
    army_t = cx.t('ent.Army')
    for caller, n_expect in (('logic.ai.AIUnits.checkUnits', 1), ('logic.ai.AIUnits.unitMicroManagement', 2)):
        f = cx.fn(caller)
        refs = []
        for op in f.ops:
            if op.op != 'InstanceClosure':
                continue
            tgt = next(g for g in cx.code.functions if g.findex.value == op.df['fun'].value)
            ft = cx.code.types[tgt.type.value].definition
            args = [a.value for a in ft.args]
            # (ctx, ent.Structure) -> F64 = a healing-structure distance key; ctx = the army, or the warzone
            if len(args) == 2 and args[1] == cx.t('ent.Structure') and ft.ret.value == cx.t('f64'):
                refs.append((op, tgt, args))
        if len(refs) != n_expect:
            raise ValueError(f'safe-heal: expected {n_expect} structure-key closures in {caller}, found {len(refs)}')
        for op, tgt, args in refs:
            fb = FB(cx, args, cx.t('f64'), fun_type=tgt.type.value)
            b = B(fb)
            d = fb.reg(cx.t('f64'))
            fb.op('Call2', dst=d, fun=tgt.findex.value, arg0=0, arg1=1)  # original key, outside any trap
            d0 = fb.reg(cx.t('f64'))
            fb.op('Mov', dst=d0, src=d)

            jf_box = [None]  # the judging faction register, set below before any heal_log call

            def heal_log(act, h, m, fb=fb, b=b, is_army=args[0] == army_t):
                # `heal` {act stay|flee|detour|avoid, s, a, h, m, d}: once per structure per 3 s (the sort calls
                # this key many times); detour/avoid: h/m = threat / own (+ asking army) within SAFE_R
                done = _uid('hl')
                g2 = fb.try_()
                _throttle(fb, b, cx, 'heal', 1, 3, done)
                so = jf_box[0]
                fb.op('JNull', reg=so, offset=done)
                se2 = fb.reg(cx.t('ent.Entity'))
                fb.op('Mov', dst=se2, src=1)
                if h is None:
                    h, m = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
                    rr = b.const('f64', SAFE_R)
                    fb.op('Call3', dst=h, fun=threat, arg0=so, arg1=se2, arg2=rr)
                    fb.op('CallN', dst=m, fun=own, args=[so, se2, rr, 0 if is_army else me])
                fields = [('f', fb.get(so, 'kind')), ('act', act), ('s', se2), ('h', h), ('m', m)]
                if is_army:
                    fields += [('a', 0), ('d', b.call('ent.Entity.getDistTo', 0, 1))]
                _log_ev(fb, b, cx, helpers, 'heal', fields)
                fb.label(done)
                fb.end_try(g2)
            guard = fb.try_()
            if args[0] == cx.t('logic.state.Warzone') and VANILLA_FACTIONS:
                # retreating faction from _micro_owner (`umf[state]`): null means _micro_owner was gated off (vanilla)
                # or absent -> return vanilla `d` (never fail open on null or gate on candidate structure's owner)
                vmo = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'umf'), fb.dyn(_state(fb, b, cx)))
                fb.op('JNull', reg=vmo, offset='sh_van')
                vanilla_gate(fb, b, b.cast(vmo, 'ent.Faction'), 'sh_van')
            me = fb.reg(army_t)
            fb.op('Null', dst=me)
            # judging faction: the structure's owner; an ownerless one (allied sietch) for the asking side: the army's
            # owner, or (fight retreat) the first army owner in the warzone that the structure can supply
            jf = fb.reg(cx.t('ent.Faction'))
            fb.op('Mov', dst=jf, src=b.call('ent.Entity.get_owner', 1))
            jfok = _uid('jf')
            fb.op('JNotNull', reg=jf, offset=jfok)
            if args[0] == army_t:
                fb.op('Mov', dst=jf, src=b.call('ent.Entity.get_owner', 0))
            elif args[0] == cx.t('logic.state.Warzone'):
                # the fight-retreat key runs inside AIUnits.unitMicroManagement of the retreating faction (map `umf`,
                # set by _micro_owner); a warzone member's owner could be the enemy (Karlon supplies its zone's owner)
                mo = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'umf'), fb.dyn(_state(fb, b, cx)))
                fb.op('JNull', reg=mo, offset=jfok)
                fb.op('Mov', dst=jf, src=b.cast(mo, 'ent.Faction'))
            fb.label(jfok)
            jf_box[0] = jf
            # guest structure: stands in another faction's zone (Smugglers' UWHeadquarters at an enemy village's
            # centre; Headquarter.canSupply heals only units touching it, a village its whole zone): any real
            # healing structure wins (Smugglers sent 401-550 into Harkonnen's Arnkhelon / Walha at war, 50:09)
            gst = _uid('gst')
            so_ = b.call('ent.Entity.get_owner', 1)
            fb.op('JNull', reg=so_, offset=gst)
            sz = b.call('ent.Entity.get_zone', 1)
            fb.op('JNull', reg=sz, offset=gst)
            fb.op('JEq', a=b.field(sz, 'owner'), b=so_, offset=gst)
            fb.op('Add', dst=d, a=d, b=b.const('f64', PENALTY))
            heal_log('guest', None, None)
            fb.label(gst)
            # no free cell beside the structure for this army (common._slot_test, from its own position): a Move to it
            # is cancelled in Waiting with InvalidMoveSlots. Only the army-asking key knows an army (the fight-retreat
            # one has none: rules/orders.py empty-resupply tests the retreat's armies when the order is sent)
            if args[0] == army_t:
                hdk = _uid('hdk')
                hse = fb.reg(cx.t('ent.Entity'))
                fb.op('Mov', dst=hse, src=1)
                hns = fb.reg(cx.t('bool'))
                fb.op('Bool', dst=hns, value=False)
                # findPositions needs an AIOrders (this.get_aiOwner().pathGrid), not the army: the owner's own
                sfac = b.call('ent.Entity.get_owner', 0)
                fb.op('JNull', reg=sfac, offset=hdk)
                sctl = b.field(sfac, 'aiController')  # null for a human player
                fb.op('JNull', reg=sctl, offset=hdk)
                saio = b.field(sctl, 'aiOrders')
                fb.op('JNull', reg=saio, offset=hdk)
                _slot_test(fb, b, cx, b.field(0, 'posx'), b.field(0, 'posy'), hse, hns, saio)
                fb.op('JFalse', cond=hns, offset=hdk)
                fb.op('Add', dst=d, a=d, b=b.const('f64', PENALTY))
                heal_log('noslot', None, None)
                fb.label(hdk)
            sticky = fb.reg(cx.t('bool'))
            fb.op('Bool', dst=sticky, value=False)
            lvl = fb.reg(cx.t('i32'))
            fb.op('Int', dst=lvl, ptr=cx.code.add_i32(0).value)
            if args[0] == army_t:
                fb.op('Mov', dst=me, src=0)
                mfac = b.call('ent.Entity.get_owner', me)
                o = fb.reg(cx.t('logic.ai.AIOrder'))
                _order_of(fb, b, cx, mfac, me, o, 'ask')  # its live order (Unit.aiOrder is never maintained)
                idx = fb.reg(cx.t('i32'))
                fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
                fb.op('JNotEq', a=idx, b=b.const('i32', RESUPPLY), offset='ask')
                s = fb.reg(cx.t('ent.Entity'))
                fb.op('Mov', dst=s, src=1)
                fb.op('JNotEq', a=b.call('logic.ai.AIOrder.getTarget', o), b=s, offset='ask')
                fb.op('Bool', dst=sticky, value=True)
            fb.label('ask')
            if args[0] == army_t:
                # at home: an army already at this structure stays and heals there; it leaves only when hostiles
                # are in contact range or FLEE_ETA away AND overwhelm it (last resort), not because some are around
                fb.op('JSGt', a=b.call('ent.Entity.getDistTo', 0, 1), b=b.const('f64', AT_HOME_R), offset='away')
                sown = jf
                fb.op('JNull', reg=sown, offset='ok')
                se = fb.reg(cx.t('ent.Entity'))
                fb.op('Mov', dst=se, src=1)
                near_r = b.const('f64', FLEE_R)
                hn, mn_, pn = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
                fb.op('Call3', dst=hn, fun=threat_now, arg0=sown, arg1=se, arg2=near_r)
                fb.op('CallN', dst=mn_, fun=own, args=[sown, se, near_r, 0])
                fb.op('Call1', dst=pn, fun=pw, arg0=0)
                fb.op('Add', dst=mn_, a=mn_, b=pn)
                # in a fight there it heals nothing: it stays only while we hold the place (x terrain), the
                # fight retreat's question; the OVERWHELM margin is for resting next to idle hostiles
                # (Smugglers at Annarekh stayed vs 287k with 192k, fight balance 0.14 -> 0, lost half the army)
                # ... and for INFIGHT_T s after such a flee (map `infl` army -> time): out of contact on the way
                # out it would read the OVERWHELM margin again, turn back and be engaged again
                fx = fb.reg(cx.t('f64'))
                infl = _global_map(fb, b, cx, 'infl')
                inf = fb.reg(cx.t('bool'))
                fb.op('Mov', dst=inf, src=b.call('ent.Entity.isFighting', 0))
                fb.op('Mov', dst=fx, src=_ratio(fb, b, OWN_T))
                fxl, fxs = _uid('fx'), _uid('fxs')
                fb.op('JTrue', cond=inf, offset=fxl)
                iv = b.call('haxe.ds.ObjectMap.get', infl, fb.dyn(0))
                fb.op('JNull', reg=iv, offset=fxs)
                iq = fb.reg(cx.t('f64'))
                fb.op('SafeCast', dst=iq, src=iv)
                fb.op('Sub', dst=iq, a=b.field(_state(fb, b, cx), 'time'), b=iq)
                fb.op('JSLt', a=iq, b=b.const('f64', INFIGHT_T), offset=fxl)
                fb.label(fxs)
                fb.op('Mov', dst=fx, src=_ratio(fb, b, OVERWHELM * OWN_T))
                fb.label(fxl)
                fb.op('Mul', dst=mn_, a=mn_, b=fx)
                fb.op('JSLte', a=hn, b=mn_, offset='stay')
                fxn = _uid('fxn')
                fb.op('JFalse', cond=inf, offset=fxn)
                b.call('haxe.ds.ObjectMap.set', infl, fb.dyn(0), fb.dyn(b.field(_state(fb, b, cx), 'time')))
                fb.label(fxn)
                fb.op('Add', dst=d, a=d, b=b.const('f64', PENALTY))
                heal_log('flee', hn, mn_)
                fb.op('JAlways', offset='ok')
                fb.label('stay')  # log only when hostiles are actually close
                fb.op('JSLte', a=hn, b=b.const('f64', 0), offset='ok')
                heal_log('stay', hn, mn_)
                fb.op('JAlways', offset='ok')
                fb.label('away')
            fb.op('Call4', dst=lvl, fun=unsafe, arg0=1, arg1=me, arg2=sticky, arg3=jf)
            if args[0] == cx.t('logic.state.Warzone'):
                # Fight-retreat (`Warzone`) calls `unsafe` with `me == null`, so check `(centroid -> s)` against enemy
                # Main Bases & armed defensive structures here (clean -> lvl 2 CROSS_PENALTY, contested -> lvl 3 PENALTY).
                wzc = _uid('wzc')
                seg_arm = _build_seg_armed_cross(cx)
                new_ids.add(_build_struct_armed_cross(cx))
                new_ids.add(seg_arm)
                fb.op('JSGte', a=lvl, b=b.const('i32', 2), offset=wzc + 'd')
                fb.op('JNull', reg=jf, offset=wzc + 'd')
                wc = b.call('logic.state.Warzone.get_centroid', 0)
                fb.op('JNull', reg=wc, offset=wzc + 'd')
                wse = fb.reg(cx.t('ent.Entity'))
                fb.op('Mov', dst=wse, src=1)
                wzh = fb.reg(cx.t('bool'))
                fb.op('CallN', dst=wzh, fun=seg_arm,
                      args=[jf, wse, b.field(wc, 'x'), b.field(wc, 'y'), b.field(wse, 'posx'), b.field(wse, 'posy')])
                fb.op('JFalse', cond=wzh, offset=wzc + 'd')
                fb.op('JSGt', a=lvl, b=b.const('i32', 0), offset=wzc + '3')
                fb.op('Int', dst=lvl, ptr=cx.code.add_i32(2).value)
                fb.op('JAlways', offset=wzc + 'd')
                fb.label(wzc + '3')
                fb.op('Int', dst=lvl, ptr=cx.code.add_i32(3).value)
                fb.label(wzc + 'd')
            fb.op('JSLte', a=lvl, b=b.const('i32', 0), offset='ok')
            fb.op('JSGt', a=lvl, b=b.const('i32', 1), offset='sh_hi')
            fb.op('Add', dst=d, a=d, b=b.const('f64', DETOUR * DETOUR))  # contested: worth a detour, not a trek
            heal_log('detour', None, None)
            fb.op('JAlways', offset='ok')
            fb.label('sh_hi')
            fb.op('JSGt', a=lvl, b=b.const('i32', 2), offset='hard')
            fb.op('Add', dst=d, a=d, b=b.const('f64', CROSS_PENALTY))  # path-crossed clean (h == 0): fallback over hostile avoid
            heal_log('cross', None, None)
            fb.op('JAlways', offset='ok')
            fb.label('hard')
            fb.op('Add', dst=d, a=d, b=b.const('f64', PENALTY))
            heal_log('avoid', None, None)
            fb.label('ok')
            if args[0] == cx.t('logic.state.Warzone'):
                _retreat_clear(fb, b, cx, d, heal_log)
                _retreat_side(fb, b, cx, d)
            _gather_point(fb, b, cx, jf, d, d0, lvl, args[0] == army_t)
            if args[0] == cx.t('logic.state.Warzone'):
                _retreat_commit(fb, b, cx, d, jf)
                if VANILLA_FACTIONS:
                    fb.label('sh_van')
            fb.end_try(guard)
            fb.op('Ret', ret=d)
            w = fb.build()
            if args[0] == cx.t('logic.state.Warzone'):
                op.df['fun'].value = w  # gated inside `w` on retreating faction (`umf`), not structure owner
            else:
                gate_site(cx, op, w, new_ids, 0, ('@owner',))  # rules/vgate.py
            new_ids.add(w)
        report[f'safe-heal:{caller.split(".")[-1]}'] = len(refs)
    return report
