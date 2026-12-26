"""300IQ Ship & Frigate AI across all 7 factions (strictly scoped to `ent.Unit.isShip || ent.Unit.isFrigate`).

Exports for Wave 2 (`behave.py` & `micro.py`):
- `build_ship_tick(cx, helpers, new_ids)` -> `(AIMilitary, dt) -> void` tick entry for `AIMilitary.regularUpdate` chain
- `build_ship_ability_gate(cx, helpers, new_ids)` -> wraps `AIOrder.useAbilities` `canUseAbilityOn` (composing over `deploy.py`)
- `ship_micro_block(fb, b, cx, army, now, skip_lbl)` -> inline micro guard protecting deployed `C_Frigate_Deployed` & fleeing ships
"""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.armyclaims import _bk_target
from rules.commands import _take_army
from rules.vgate import gate_site, vanilla_gate

# ---- Ship & Frigate tuning constants (owned here; Wave 2 does not touch thresholds.py)
SHIP_FRIG_FLEE = 0.50       # Frigate base disengage HP ratio
SHIP_FRIG_FLEE_HOT = 0.58   # Frigate disengage HP ratio near enemy MainBase or >= 2 hostile ranged/AA attackers
SHIP_LIGHT_FLEE = 0.42      # Light ship base disengage HP ratio
SHIP_LIGHT_FLEE_HOT = 0.50  # Light ship disengage HP ratio near enemy MainBase, C_Frigate, or F_Special_2
SHIP_REJOIN = 0.80          # Hysteresis rejoin HP ratio (clear shpret once >= this)
SHIP_MB_STANDOFF = 95.0     # Enemy MainBase standoff radius for AA-only C_Frigate & unscreened non-cloaked ships
SHIP_AA_BUFFER = 90.0       # Safe AA buffer / threat radius
SHIP_AF_MIN_D = 160.0       # Min distance from nearest existing own Airfield/MainBase to deploy forward Cronos Airfield
SHIP_AF_DEPLOY_HP = 0.70    # Min HP ratio to stay deployed / deploy C_Frigate_Deployed
SHIP_AF_THREAT_R = 65.0     # Unscreened ground threat radius around C_Frigate_Deployed
SHIP_AF_AIR_R = 110.0       # Clear-air radius required before deploying C_Frigate as mobile Airfield
SHIP_AF_MOVE_D = 260.0      # Max distance from active war front before undeploying C_Frigate_Deployed to reposition
SHIP_RET_TTL = 12.0         # Freshness TTL (s) for shpaf / shpret micro & Resupply protection locks
SHIP_AF_LOCK_MAP = 'shpaf'  # army -> last game time C_Frigate_Deployed is actively locked as forward mobile Airfield
SHIP_RET_LOCK_MAP = 'shpret'  # army -> last game time ship/frigate is actively disengaging / healing
SHIP_SONG_MAP = 'shpsng'    # army -> last game time Ecaz E_Frigate switched song (8s hysteresis)
SHIP_TICK_T = 2.0           # Per-faction tick throttle (s)
SHIP_UNIT_TGT = 3           # DisplayTarget construct index 3 = Unit(ent.Unit)

SHIP_GATED_ABILITIES = (
    'EFrigate_Lullaby',
    'EFrigate_WarAnthem',
    'DecimationProtocols',
    'ToxicPurge',
    'VFrigate_SpaceFolding',
    'Disembark',
    'CFrigateDeploy',
)


def _cached_fn(cx, key, new_ids, builder):
    """Build or fetch a cached standalone HL helper function on `cx` and register it in `new_ids`."""
    fid = cx.__dict__.get(key)
    if fid is None:
        fid = builder()
        cx.__dict__[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _is_ship_or_frigate(fb, b, u, yes_lbl):
    """Jump to `yes_lbl` when unit/army `u` is a ship or frigate (`ent.Unit.isShip || ent.Unit.isFrigate`)."""
    fb.op('JTrue', cond=b.call('ent.Unit.isShip', u), offset=yes_lbl)
    fb.op('JTrue', cond=b.call('ent.Unit.isFrigate', u), offset=yes_lbl)


def _skip_non_ship(fb, b, u, skip_lbl):
    """Jump to `skip_lbl` unless unit/army `u` is a ship or frigate (`isShip || isFrigate`)."""
    ok = _uid('shpok')
    _is_ship_or_frigate(fb, b, u, ok)
    fb.op('JAlways', offset=skip_lbl)
    fb.label(ok)


def _kind_eq(fb, b, cx, obj, kind_str, yes_lbl):
    """Jump to `yes_lbl` when `obj.kind == kind_str` (null-safe)."""
    no = _uid('kneq')
    kd = b.field(obj, 'kind')
    fb.op('JNull', reg=kd, offset=no)
    fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(kind_str))), b=b.const('i32', 0), offset=yes_lbl)
    fb.label(no)


def _kind_ne(fb, b, cx, obj, kind_str, no_lbl):
    """Jump to `no_lbl` unless `obj.kind == kind_str` (null-safe)."""
    kd = b.field(obj, 'kind')
    fb.op('JNull', reg=kd, offset=no_lbl)
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(kind_str))), b=b.const('i32', 0), offset=no_lbl)


def _hostile_army_loop(fb, b, st, fac, armies, alen, i, name, done, xe):
    """Loop head yielding visible at-war hostile armies `x` (also copied into `xe: ent.Entity`)."""
    x = _army_loop(fb, b, armies, alen, i, name, done)
    o = b.call('ent.Entity.get_owner', x)
    fb.op('JNull', reg=o, offset=name)
    fb.op('JEq', a=o, b=fac, offset=name)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, o), offset=name)
    fb.op('Mov', dst=xe, src=x)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', xe, fac), offset=name)
    return x


def _get_use_ab_fn(cx, with_point=False, new_ids=None):
    """Cached standalone HL helper:
    - `with_point=False`: `(abm: AbilityManager, u: ent.Unit, ab_id: String) -> bool`
    - `with_point=True`:  `(abm: AbilityManager, u: ent.Unit, ab_id: String, px: f64, py: f64) -> bool`
    Builds `{src: DisplayTarget.Unit(u)[, point: PointImpl(px, py)]}`, checks `canUseAbilityOn`, and if True calls
    `useAbilityOn` and returns True. Exact virtual layout matching `AIOrder.useAbilities`."""
    key = '_shipbrain_use_ab_pt' if with_point else '_shipbrain_use_ab'

    def _build():
        cu = cx.fn('logic.faction.AbilityManager.canUseAbilityOn')
        ua = cx.fn('logic.faction.AbilityManager.useAbilityOn')
        cu_ft = cx.code.types[cu.type.value].definition
        cu_args = [a.value for a in cu_ft.args]
        vargs_t, ref_t, opts_t = cu_args[2], cu_args[3], cu_args[4]
        ua_ret_t = cx.code.types[ua.type.value].definition.ret.value
        sig = [cu_args[0], cx.t('ent.Unit'), cx.t('String')]
        if with_point:
            sig += [cx.t('f64'), cx.t('f64')]
        fb = FB(cx, sig, cx.t('bool'))
        res = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=res, value=False)
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        fb.op('JNull', reg=1, offset='end')
        fb.op('JNull', reg=2, offset='end')
        dt = fb.reg(cx.t('DisplayTarget'))
        fb.op('MakeEnum', dst=dt, construct=SHIP_UNIT_TGT, args=[1])
        d = fb.reg(cx.t('dynobj'))
        fb.op('New', dst=d)
        fb.op('DynSet', obj=d, field=cx.s('src'), src=dt)
        if with_point:
            pt_t = cx.t('h2d.col.PointImpl')
            pt = fb.reg(pt_t)
            fb.op('New', dst=pt)
            fb.op('SetField', obj=pt, field=cx.field(pt_t, 'x'), src=3)
            fb.op('SetField', obj=pt, field=cx.field(pt_t, 'y'), src=4)
            vfields = cx.code.types[vargs_t].definition.fields
            pt_virt_t = next(f.type.value for f in vfields if f.name.resolve(cx.code) == 'point')
            ptv = fb.reg(pt_virt_t)
            fb.op('ToVirtual', dst=ptv, src=pt)
            fb.op('DynSet', obj=d, field=cx.s('point'), src=ptv)
        vargs = fb.reg(vargs_t)
        fb.op('ToVirtual', dst=vargs, src=d)
        n3, n4 = fb.reg(ref_t), fb.reg(opts_t)
        fb.op('Null', dst=n3)
        fb.op('Null', dst=n4)
        can = fb.reg(cx.t('bool'))
        fb.op('CallN', dst=can, fun=cu.findex.value, args=[0, 2, vargs, n3, n4])
        fb.op('JFalse', cond=can, offset='end')
        er = fb.reg(ua_ret_t)
        fb.op('CallN', dst=er, fun=ua.findex.value, args=[0, 2, vargs, n3, n4])
        fb.op('Bool', dst=res, value=True)
        fb.label('end')
        fb.end_try(guard)
        fb.op('Ret', ret=res)
        return fb.build()

    return _cached_fn(cx, key, new_ids, _build)


def _ship_use_ability(fb, b, cx, abm, u, ab_id, pt_xy=None, new_ids=None):
    """Emit a call to the cached ability helper for unit/army `u` and ability `ab_id` (str or String reg).
    Optional `pt_xy=(px, py)` passes target world coordinates (for `VFrigate_SpaceFolding`). Returns `bool` reg."""
    unit = fb.reg(cx.t('ent.Unit'))
    fb.op('Mov', dst=unit, src=u)
    ab_s = fb.string(ab_id) if isinstance(ab_id, str) else ab_id
    out = fb.reg(cx.t('bool'))
    if pt_xy is None:
        fn = _get_use_ab_fn(cx, with_point=False, new_ids=new_ids)
        fb.op('Call3', dst=out, fun=fn, arg0=abm, arg1=unit, arg2=ab_s)
    else:
        fn = _get_use_ab_fn(cx, with_point=True, new_ids=new_ids)
        fb.op('CallN', dst=out, fun=fn, args=[abm, unit, ab_s, pt_xy[0], pt_xy[1]])
    return out


def _try_undeploy_ship(fb, b, cx, u):
    """Call `ent.Unit.tryUndeploy(u, ref(false))` -> bool reg."""
    tu = cx.fn('ent.Unit.tryUndeploy')
    ref_t = cx.code.types[tu.type.value].definition.args[1].value
    auto, ref, ok = fb.reg(cx.t('bool')), fb.reg(ref_t), fb.reg(cx.t('bool'))
    unit = fb.reg(cx.t('ent.Unit'))
    fb.op('Mov', dst=unit, src=u)
    fb.op('Bool', dst=auto, value=False)
    fb.op('Ref', dst=ref, src=auto)
    fb.op('Call2', dst=ok, fun=tu.findex.value, arg0=unit, arg1=ref)
    return ok


def _get_strip_orders_fn(cx, new_ids=None):
    """Cached standalone HL helper: `(fac: ent.Faction, a: ent.Army) -> void`.
    Strips army `a` from active Military/Defense orders (leaving Resupply orders intact) via `_take_army`."""
    def _build():
        fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army')], cx.t('void'))
        b = B(fb)
        void = fb.reg(cx.t('void'))
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        fb.op('JNull', reg=1, offset='end')
        ctrl = b.field(0, 'aiController')
        fb.op('JNull', reg=ctrl, offset='end')
        aio = b.field(ctrl, 'aiOrders')
        fb.op('JNull', reg=aio, offset='end')
        ords = b.field(aio, 'orders')
        fb.op('JNull', reg=ords, offset='end')
        k, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
        zi, one = b.const('i32', 0), b.const('i32', 1)
        mil_i, def_i = b.const('i32', MILITARY), b.const('i32', DEFENSE)
        fb.op('Mov', dst=k, src=b.field(ords, 'length'))
        b.loop_head('loop')
        fb.op('JSLte', a=k, b=zi, offset='end')
        fb.op('Sub', dst=k, a=k, b=one)
        o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', 'loop')
        ou = b.field(o, 'units')
        fb.op('JNull', reg=ou, offset='loop')
        fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ou, fb.dyn(1)), offset='loop')
        ot = b.field(o, 'type')
        fb.op('JNull', reg=ot, offset='loop')
        fb.op('EnumIndex', dst=ix, value=ot)
        fb.op('JEq', a=ix, b=mil_i, offset='take')
        fb.op('JNotEq', a=ix, b=def_i, offset='loop')
        fb.label('take')
        _take_army(fb, b, cx, o, 1)
        fb.op('JAlways', offset='loop')
        fb.label('end')
        fb.end_try(guard)
        fb.op('Ret', ret=void)
        return fb.build()

    return _cached_fn(cx, '_shipbrain_strip_orders', new_ids, _build)


def _build_nearest_hostile_air(cx, new_ids):
    """Cached standalone HL helper: `(fac: ent.Faction, center: ent.Entity, radius: f64) -> ent.Army`.
    Returns nearest visible at-war flying army within `radius` of `center`, else null."""
    def _build():
        fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')], cx.t('ent.Army'))
        b = B(fb)
        best = fb.reg(cx.t('ent.Army'))
        fb.op('Null', dst=best)
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        fb.op('JNull', reg=1, offset='end')
        st = _state(fb, b, cx)
        armies = b.field(st, 'armies')
        fb.op('JNull', reg=armies, offset='end')
        i = fb.reg(cx.t('i32'))
        best_d, d = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Mov', dst=best_d, src=2)
        xe = fb.reg(cx.t('ent.Entity'))
        x = _hostile_army_loop(fb, b, st, 0, armies, b.field(armies, 'length'), i, 'loop', 'end', xe)
        fb.op('JFalse', cond=b.call('ent.Unit.isFlying', x), offset='loop')
        fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', xe, 1))
        fb.op('JSGt', a=d, b=best_d, offset='loop')
        fb.op('Mov', dst=best_d, src=d)
        fb.op('Mov', dst=best, src=x)
        fb.op('JAlways', offset='loop')
        fb.label('end')
        fb.end_try(guard)
        fb.op('Ret', ret=best)
        return fb.build()

    return _cached_fn(cx, '_ship_nearest_air', new_ids, _build)


def _build_find_front(cx, new_ids):
    """Cached standalone HL helper: `(fac: ent.Faction) -> ent.Entity`.
    Returns live `bkcamp` target base if active, else target entity/structure of an active Military/Defense order."""
    def _build():
        fb = FB(cx, [cx.t('ent.Faction')], cx.t('ent.Entity'))
        b = B(fb)
        out = fb.reg(cx.t('ent.Entity'))
        fb.op('Null', dst=out)
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        ld = _bk_target(fb, b, cx, 0, 'try_ord')
        be = bks.camp_base(fb, b, cx, 0, ld, 'try_ord')
        fb.op('JNull', reg=be, offset='try_ord')
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', be), offset='try_ord')
        fb.op('Mov', dst=out, src=be)
        fb.op('JAlways', offset='end')
        fb.label('try_ord')
        ctrl = b.field(0, 'aiController')
        fb.op('JNull', reg=ctrl, offset='end')
        aio = b.field(ctrl, 'aiOrders')
        fb.op('JNull', reg=aio, offset='end')
        ords = b.field(aio, 'orders')
        fb.op('JNull', reg=ords, offset='end')
        k, ix, tx = (fb.reg(cx.t('i32')) for _ in range(3))
        zi, one = b.const('i32', 0), b.const('i32', 1)
        mil_i, def_i = b.const('i32', MILITARY), b.const('i32', DEFENSE)
        st_r = fb.reg(cx.t('ent.Structure'))
        en_r = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=k, src=b.field(ords, 'length'))
        b.loop_head('olp')
        fb.op('JSLte', a=k, b=zi, offset='end')
        fb.op('Sub', dst=k, a=k, b=one)
        o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', 'olp')
        ot = b.field(o, 'type')
        fb.op('JNull', reg=ot, offset='olp')
        fb.op('EnumIndex', dst=ix, value=ot)
        fb.op('JEq', a=ix, b=mil_i, offset='chk_tt')
        fb.op('JNotEq', a=ix, b=def_i, offset='olp')
        # Defense(ent.Entity): construct 2 param 0 is ent.Entity
        fb.op('EnumField', dst=en_r, value=ot, construct=DEFENSE, field=0)
        fb.op('JNull', reg=en_r, offset='chk_tt')
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', en_r), offset='olp')
        fb.op('Mov', dst=out, src=en_r)
        fb.op('JAlways', offset='end')
        # Military() has 0 params; read AIOrder.targetType (0=Entity(ent.Entity), 5=Structure(ent.Structure))
        fb.label('chk_tt')
        tt = b.field(o, 'targetType')
        fb.op('JNull', reg=tt, offset='olp')
        fb.op('EnumIndex', dst=tx, value=tt)
        fb.op('JEq', a=tx, b=b.const('i32', 5), offset='tt_st')
        fb.op('JNotEq', a=tx, b=zi, offset='olp')
        fb.op('EnumField', dst=en_r, value=tt, construct=0, field=0)
        fb.op('JNull', reg=en_r, offset='olp')
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', en_r), offset='olp')
        fb.op('Mov', dst=out, src=en_r)
        fb.op('JAlways', offset='end')
        fb.label('tt_st')
        fb.op('EnumField', dst=st_r, value=tt, construct=5, field=0)
        fb.op('JNull', reg=st_r, offset='olp')
        fb.op('Mov', dst=en_r, src=st_r)
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', en_r), offset='olp')
        fb.op('Mov', dst=out, src=en_r)
        fb.label('end')
        fb.end_try(guard)
        fb.op('Ret', ret=out)
        return fb.build()

    return _cached_fn(cx, '_ship_find_front', new_ids, _build)


def _build_own_af_dist(cx, new_ids):
    """Cached standalone HL helper: `(fac: ent.Faction, target: ent.Entity) -> f64`.
    Returns distance from `target` to nearest live owned Airfield or active MainBase, or `-1.0` if `fac` has none."""
    def _build():
        fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity')], cx.t('f64'))
        b = B(fb)
        out = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=out, src=b.const('f64', -1.0))
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        fb.op('JNull', reg=1, offset='end')
        structs = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=structs, offset='end')
        slen = b.field(structs, 'length')
        i = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=i, src=b.const('i32', 0))
        best_d, d = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Mov', dst=best_d, src=b.const('f64', 1 << 30))
        found = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=found, value=False)
        se = fb.reg(cx.t('ent.Entity'))
        b.loop_head('slp')
        fb.op('JSGte', a=i, b=slen, offset='sfin')
        s = b.as_a(b.call('hl.types.ArrayObj.getDyn', structs, i), 'ent.Structure', 'snxt')
        fb.op('Mov', dst=se, src=s)
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='snxt')
        fb.op('JTrue', cond=b.call('ent.Structure.get_isActiveMainBase', s), offset='is_af')
        fb.op('JFalse', cond=b.call('ent.Structure.hasAirfield', s), offset='snxt')
        fb.label('is_af')
        fb.op('Bool', dst=found, value=True)
        fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', se, 1))
        fb.op('JSGte', a=d, b=best_d, offset='snxt')
        fb.op('Mov', dst=best_d, src=d)
        fb.label('snxt')
        fb.op('Incr', dst=i)
        fb.op('JAlways', offset='slp')
        fb.label('sfin')
        fb.op('JFalse', cond=found, offset='end')
        fb.op('Mov', dst=out, src=best_d)
        fb.label('end')
        fb.end_try(guard)
        fb.op('Ret', ret=out)
        return fb.build()

    return _cached_fn(cx, '_ship_own_af_dist', new_ids, _build)


def build_ship_ability_gate(cx, helpers, new_ids):
    """Wrap `AIOrder.useAbilities`'s `canUseAbilityOn` call site (composing cleanly on top of `deploy.py:build_aa_gate`
    or raw vanilla) to return `False` for `SHIP_GATED_ABILITIES`, making `shipbrain` the single authoritative owner."""
    orig = cx.fn('logic.faction.AbilityManager.canUseAbilityOn')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 5 or ft.ret.value != cx.t('bool') or args[1] != cx.t('String'):
        raise ValueError('ship-ability-gate: canUseAbilityOn(mgr, id, args, ?, ?) -> Bool expected')
    caller = cx.fn('logic.ai.AIOrder.useAbilities')
    ftypes = {f.findex.value: f.type.value for f in cx.code.functions}
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and ftypes.get(op.df['fun'].value) == orig.type.value]
    if len(sites) != 1:
        raise ValueError(f'ship-ability-gate: expected 1 canUseAbilityOn call in useAbilities, found {len(sites)}')
    site = sites[0]
    inner = site.df['fun'].value
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=res, fun=inner, args=[0, 1, 2, 3, 4])  # compose over existing wrapper/vanilla outside trap
    guard = fb.try_()
    fb.op('JFalse', cond=res, offset='end')
    fb.op('JNull', reg=1, offset='end')
    zi = b.const('i32', 0)
    for ab_name in SHIP_GATED_ABILITIES:
        fb.op('JEq', a=b.call('String.__compare', 1, fb.dyn(fb.string(ab_name))), b=zi, offset='block')
    fb.op('JAlways', offset='end')
    fb.label('block')
    fb.op('Bool', dst=res, value=False)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    gate_site(cx, site, w, new_ids, 0, ('owner',))
    return {'ship-ability-gate': 1}


def ship_micro_block(fb, b, cx, army, now, skip_lbl):
    """Callable from `micro.py`: jump to `skip_lbl` if `army` (ent.Entity or ent.Army) is a ship or frigate AND
    either `shpaf[army]` is fresh (protects deployed `C_Frigate_Deployed` from Move/Reposition auto-undeploy) OR
    `shpret[army]` is fresh (protects active emergency ship disengage)."""
    done = _uid('smbd')
    fb.op('JNull', reg=army, offset=done)
    a = army if fb.regs[army] == cx.t('ent.Army') else b.as_a(army, 'ent.Army', done)
    _skip_non_ship(fb, b, a, done)
    ttl = b.const('f64', SHIP_RET_TTL)
    age = fb.reg(cx.t('f64'))
    for mname in (SHIP_AF_LOCK_MAP, SHIP_RET_LOCK_MAP):
        nxt = _uid('smbn')
        _age(fb, b, cx, _global_map(fb, b, cx, mname), a, now, nxt, dst=age)
        fb.op('JSLt', a=age, b=ttl, offset=skip_lbl)
        fb.label(nxt)
    fb.label(done)


def build_ship_tick(cx, helpers, new_ids):
    """Build `aimod_shipbrain(mil: AIMilitary, dt: f64) -> void` for the `AIMilitary.regularUpdate` chain.
    Throttled every `SHIP_TICK_T` (2.0s) per faction; guards `VANILLA_FACTIONS` and wraps all work in `try_()`."""
    from rules.shipbrain.survival import build_ship_survival
    from rules.shipbrain.abilities import build_ship_abilities
    from rules.shipbrain.altar import build_ship_altar

    fn_surv = build_ship_survival(cx, helpers, new_ids)
    fn_ab = build_ship_abilities(cx, helpers, new_ids)
    fn_altar = build_ship_altar(cx, helpers, new_ids)

    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='end')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    vanilla_gate(fb, b, fac, 'end')
    t = b.field(_state(fb, b, cx), 'time')
    _tick(fb, b, cx, t, SHIP_TICK_T, 'end')
    fb.op('Call2', dst=void, fun=fn_surv, arg0=fac, arg1=t)
    fb.op('Call2', dst=void, fun=fn_ab, arg0=fac, arg1=t)
    fb.op('Call2', dst=void, fun=fn_altar, arg0=fac, arg1=t)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid


__all__ = [
    'SHIP_FRIG_FLEE', 'SHIP_FRIG_FLEE_HOT', 'SHIP_LIGHT_FLEE', 'SHIP_LIGHT_FLEE_HOT',
    'SHIP_REJOIN', 'SHIP_MB_STANDOFF', 'SHIP_AA_BUFFER',
    'SHIP_AF_MIN_D', 'SHIP_AF_DEPLOY_HP', 'SHIP_AF_THREAT_R', 'SHIP_AF_AIR_R', 'SHIP_AF_MOVE_D',
    'SHIP_RET_TTL', 'SHIP_AF_LOCK_MAP', 'SHIP_RET_LOCK_MAP', 'SHIP_SONG_MAP', 'SHIP_TICK_T',
    'SHIP_UNIT_TGT', 'SHIP_GATED_ABILITIES',
    '_cached_fn', '_is_ship_or_frigate', '_skip_non_ship', '_kind_eq', '_kind_ne',
    '_hostile_army_loop', '_ship_use_ability', '_try_undeploy_ship', '_get_strip_orders_fn',
    '_build_nearest_hostile_air', '_build_find_front', '_build_own_af_dist',
    'build_ship_tick', 'build_ship_ability_gate', 'ship_micro_block',
]
