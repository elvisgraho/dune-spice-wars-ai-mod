"""Fight-micro flee ownership, arrival recognition, map cleanup, and `_flee_cleanup_guard` (re-exported by `rules/micro.py`)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site

RULE_LOG_GROUP = 'micro'  # preserve trap identity for _flee_cleanup_guard

FLEE_OWN_MAX = 30  # s: an army on an accepted Flee Move gets no Attack from another fight until it reaches the point
FLEE_ARRIVE_R = 8.0  # ... within this of it (was 20; 21-57u kite Flee & capl steps expired mid-walk)
FLEE_STRUCT_MATCH_R = 6.0  # u: flee target within this of a friendly structure center = retreating to that structure
FLEE_MAIN_ARRIVE_R = 30.0  # u: arrival radius floor around a friendly main base (unwalkable ~20u footprint)
FLEE_VILL_ARRIVE_R = 18.0  # u: arrival radius floor around a friendly village / other structure
FLEE_STOP_ARRIVE_R = 45.0  # u: stopped army (not moving, no action) within this of flee point has arrived


def record_flee(fb, b, cx, army, px, py, t):
    """Publish a successful retreat to every combat and movement owner."""
    for key, value in (('fmx', px), ('fmy', py), ('fmsent', t), ('fmt', t)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, key), fb.dyn(army), fb.dyn(value))


def _clear_flee_maps(fb, b, cx, army):
    """Clear our flee-move ownership/throttle maps for `army`."""
    ad = fb.dyn(army)
    for key in ('fmt', 'fmx', 'fmy', 'fmsent'):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, key), ad)


def _flee_struct_arrived(fb, b, cx, fac, army, px, py, arrived):
    """Jump to `arrived` when `(px, py)` matches a friendly structure of `fac` (within FLEE_STRUCT_MATCH_R of its
    center) and `army` stands within `max(get_radius(st) + FLEE_ARRIVE_R, FLEE_MAIN_ARRIVE_R / FLEE_VILL_ARRIVE_R)`."""
    u = _uid('fsa')
    fb.op('JNull', reg=fac, offset=u + 'd')
    structs = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset=u + 'd')
    slen = b.field(structs, 'length')
    si = b.const('i32', 0)
    dx, dy, d2, rad, floor_r = (fb.reg(cx.t('f64')) for _ in range(5))
    ste = fb.reg(cx.t('ent.Entity'))
    match2 = b.const('f64', FLEE_STRUCT_MATCH_R * FLEE_STRUCT_MATCH_R)
    b.loop_head(u + 'l')
    fb.op('JSGte', a=si, b=slen, offset=u + 'd')
    sv = b.call('hl.types.ArrayObj.getDyn', structs, si)
    fb.op('Incr', dst=si)
    st = b.as_a(sv, 'ent.Structure', u + 'l')
    fb.op('Mov', dst=ste, src=st)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ste), offset=u + 'l')
    fb.op('Sub', dst=dx, a=px, b=b.field(st, 'posx'))
    fb.op('Sub', dst=dy, a=py, b=b.field(st, 'posy'))
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=d2, a=dx, b=dy)
    fb.op('JSGt', a=d2, b=match2, offset=u + 'l')
    fb.op('Add', dst=rad, a=b.call('ent.Entity.get_radius', ste), b=b.const('f64', FLEE_ARRIVE_R))
    fb.op('Mov', dst=floor_r, src=b.const('f64', FLEE_VILL_ARRIVE_R))
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', st), offset=u + 'f')
    fb.op('Mov', dst=floor_r, src=b.const('f64', FLEE_MAIN_ARRIVE_R))
    fb.label(u + 'f')
    fb.op('JSGte', a=rad, b=floor_r, offset=u + 'c')
    fb.op('Mov', dst=rad, src=floor_r)
    fb.label(u + 'c')
    fb.op('Sub', dst=dx, a=b.field(army, 'posx'), b=b.field(st, 'posx'))
    fb.op('Sub', dst=dy, a=b.field(army, 'posy'), b=b.field(st, 'posy'))
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=d2, a=dx, b=dy)
    fb.op('Mul', dst=rad, a=rad, b=rad)
    fb.op('JSLte', a=d2, b=rad, offset=arrived)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')


def _build_hl_flee_arrived(cx):
    """Cached HL helper: (ent: ent.Entity, px: f64, py: f64, check_struct: bool) -> bool.
    True when `ent` stopped (not moving and no active action) within FLEE_STOP_ARRIVE_R of `(px, py)`,
    or (when `check_struct` is True) stands within the friendly structure footprint arrival ring at `(px, py)`."""
    fb = FB(cx, [cx.t('ent.Entity'), cx.t('f64'), cx.t('f64'), cx.t('bool')], cx.t('bool'))
    b = B(fb)
    res = b.var_bool(False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    d2, tmp = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _dist2(fb, b, 0, 1, 2, d2, tmp)
    fb.op('JSGt', a=d2, b=b.const('f64', FLEE_STOP_ARRIVE_R * FLEE_STOP_ARRIVE_R), offset='chk_st')
    u = b.as_a(0, 'ent.Unit', 'chk_st')
    fb.op('JTrue', cond=b.call('ent.Unit.isMoving', u), offset='chk_st')
    fb.op('JNotNull', reg=b.call('ent.Entity.getActionDesc', 0), offset='chk_st')
    fb.op('JAlways', offset='yes')
    fb.label('chk_st')
    fb.op('JFalse', cond=3, offset='end')
    fac = b.call('ent.Entity.get_owner', 0)
    _flee_struct_arrived(fb, b, cx, fac, 0, 1, 2, 'yes')
    fb.op('JAlways', offset='end')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    return fb.build()


def flee_owned(fb, b, cx, army, t, no, keys=('fmt', 'fmx', 'fmy')):
    """Fall through when `army` (ent.Army) is on an accepted Flee Move (maps `fmt` / `fmx` / `fmy`, at most FLEE_OWN_MAX s
    old) to a point it hasn't reached (FLEE_ARRIVE_R, stopped within FLEE_STOP_ARRIVE_R, or friendly structure footprint);
    jump to `no` otherwise. `t` = state time. The one test of "micro's fight retreat owns this army" for every other order
    giver (attack-resend, the en-route strike): the Flee site is not called while the army already walks to its point, so
    the Move's age alone is no owner. `keys`: another owner's maps (time, x, y): the capture leash (spos.py) uses
    `clt` / `clx` / `cly` the same way."""
    active = _global_map(fb, b, cx, keys[0])
    ffv = b.call('haxe.ds.ObjectMap.get', active, fb.dyn(army))
    fb.op('JNull', reg=ffv, offset=no)
    done, walking = _uid('flee_done'), _uid('flee_walking')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=ffv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', FLEE_OWN_MAX), offset=done)
    ffx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, keys[1]), fb.dyn(army))
    ffy = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, keys[2]), fb.dyn(army))
    fb.op('JNull', reg=ffx, offset=no)
    fb.op('JNull', reg=ffy, offset=no)
    fx, fy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=fx, src=ffx)
    fb.op('SafeCast', dst=fy, src=ffy)
    _dist2(fb, b, army, fx, fy, q, fb.reg(cx.t('f64')))
    fb.op('JSLt', a=q, b=b.const('f64', FLEE_ARRIVE_R * FLEE_ARRIVE_R), offset=done)
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=army)
    arr = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=arr, fun=cx.emit_once('hl_flee_arrived', _build_hl_flee_arrived),
          arg0=ae, arg1=fx, arg2=fy, arg3=b.var_bool(keys[0] == 'fmt'))
    fb.op('JFalse', cond=arr, offset=walking)
    # Once reached, walking away to fight must not reactivate this retreat.
    fb.label(done)
    ad = fb.dyn(army)
    for k_ in keys:
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, k_), ad)
    fb.op('JAlways', offset=no)
    fb.label(walking)
    return fx, fy


def _other_flee(fb, b, cx, army, t, px, py, other):
    """Fight-local arrivals and order changes must leave another fight's accepted retreat intact."""
    free = _uid('flee_free')
    fx, fy = flee_owned(fb, b, cx, army, t, free)
    fb.op('JNotEq', a=fx, b=px, offset=other)
    fb.op('JNotEq', a=fy, b=py, offset=other)
    fb.label(free)


def skip_withdrawing(fb, b, cx, army, t, skip):
    """A fight retreat or an occupier returning to its village owns the walk until arrival."""
    for keys in (('fmt', 'fmx', 'fmy'), ('clt', 'clx', 'cly')):
        free = _uid('walk_free')
        flee_owned(fb, b, cx, army, t, free, keys)
        fb.op('JAlways', offset=skip)
        fb.label(free)


def _flee_cleanup_guard(cx, helpers, new_ids, um):
    """Wrap unitMicroManagement's `AIUnits.refreshEntities(this, cf)` call to break vanilla's warzone Flee arrival
    deadlock and stale-Flee combat oscillation (Match #51 Had-Al'po):
    1. Structure-footprint arrival: vanilla only clears `Flee(pt, [])` when `dist²(army, pt) <= 9.0` (impossible on
       a Main Base / Village center) or stationary for > 5s. When an army in warzone `Flee(pt, [])` (`opponents` empty;
       ranged kiting with `opponents.length > 0` preserved) stands within `max(get_radius(st) + FLEE_ARRIVE_R, floor)`
       of the friendly structure at `pt`, clear `fmt/fmx/fmy/fmsent` and transition `cf.micro[army]` to `Idle`.
    2. Stale Flee on new combat order: when an army in warzone `Flee(pt, [])` was stamped by `hunt` (`flclr >= lmc`)
       or now belongs to a `MILITARY`/`DEFENSE` order different from `floid[army]`, clear `fmt/fmx/fmy/fmsent` and
       transition `cf.micro[army]` to `Idle` via `AIUnits.changeArmyMicro`."""
    re = cx.fn('logic.ai.AIUnits.refreshEntities')
    re_id = re.findex.value
    sites = [op for op in um.ops if op.op == 'Call2' and op.df.get('fun') is not None and op.df['fun'].value == re_id]
    if len(sites) != 1:
        raise ValueError(f'flee-cleanup: expected 1 refreshEntities call in unitMicroManagement, found {len(sites)}')
    cam = cx.fn('logic.ai.AIUnits.changeArmyMicro')
    tid = helpers.get('changeArmyMicro', cam.findex.value)
    cam_ft = cx.code.types[cam.type.value].definition
    beh_t = cam_ft.args[3].value
    mb = cx.code.types[beh_t].definition
    names = [c.name.resolve(cx.code) for c in mb.constructs]
    idle_i, flee_i = names.index('Idle'), names.index('Flee')
    fpt_t = mb.constructs[flee_i].params[0].value
    fopp_t = mb.constructs[flee_i].params[1].value
    re_ft = cx.code.types[re.type.value].definition
    args = [a.value for a in re_ft.args]  # AIUnits, cf
    fb = FB(cx, args, re_ft.ret.value, fun_type=re.type.value)
    b = B(fb)
    res = fb.reg(re_ft.ret.value)
    fb.op('Call2', dst=res, fun=re_id, arg0=0, arg1=1)  # vanilla refreshEntities first
    g = fb.try_()
    fb.op('JNull', reg=0, offset='fc_end')
    fb.op('JNull', reg=1, offset='fc_end')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='fc_end')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='fc_end')
    armies = b.cast(fb.get(1, 'armies'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=armies, offset='fc_end')
    mm = b.cast(fb.get(1, 'micro'), 'haxe.ds.ObjectMap')
    fb.op('JNull', reg=mm, offset='fc_end')
    lmcm = b.cast(fb.get(1, 'lastMicroChangeTime'), 'haxe.ds.ObjectMap')
    flclr = _global_map(fb, b, cx, 'flclr')
    floid = _global_map(fb, b, cx, 'floid')
    idle_beh = fb.reg(beh_t)
    fb.op('MakeEnum', dst=idle_beh, construct=idle_i, args=[])
    cam_r = fb.reg(cam_ft.ret.value)
    alen = b.field(armies, 'length')
    fi = b.const('i32', 0)
    ae = fb.reg(cx.t('ent.Entity'))
    beh = fb.reg(beh_t)
    bix, oix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fpt = fb.reg(fpt_t)
    fopp = fb.reg(fopp_t)
    clt, lmc, sq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    cur_ord = fb.reg(cx.t('logic.ai.AIOrder'))
    zero = b.const('f64', 0)
    hp_min, sup_min = _ratio(fb, b, LIFE_CRIT), _ratio(fb, b, DR_HOLD_SUP)
    now = b.field(_state(fb, b, cx), 'time')
    wz_latched = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=wz_latched, value=False)
    wz_ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=wz_ok, value=False)
    wzrt, wzage = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=wzrt, src=zero)
    fb.op('Mov', dst=wzage, src=zero)
    wz = fb.get(1, 'warzone')
    fb.op('JNull', reg=wz, offset='fc_wzd')
    rla = _age(fb, b, cx, _fac_map(fb, b, cx, 'rlatch', fac), wz, now, 'fc_rlok')
    fb.op('JSLt', a=rla, b=b.const('f64', RETREAT_LATCH_T), offset='fc_wzl')
    fb.label('fc_rlok')
    rva = _age(fb, b, cx, _fac_map(fb, b, cx, 'rvlatch', fac), wz, now, 'fc_rvok')
    fb.op('JSLt', a=rva, b=b.const('f64', RETREAT_LATCH_T), offset='fc_wzl')
    fb.label('fc_rvok')
    wzv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'wzrec', fac), fb.dyn(wz))
    fb.op('JNull', reg=wzv, offset='fc_wzd')
    fb.op('SafeCast', dst=wzrt, src=wzv)
    fb.op('Sub', dst=wzage, a=now, b=wzrt)
    fb.op('Bool', dst=wz_ok, value=True)
    fb.op('JAlways', offset='fc_wzd')
    fb.label('fc_wzl')
    fb.op('Bool', dst=wz_latched, value=True)
    fb.label('fc_wzd')
    b.loop_head('fc_l')
    fb.op('JSGte', a=fi, b=alen, offset='fc_end')
    av = b.call('hl.types.ArrayObj.getDyn', armies, fi)
    fb.op('Incr', dst=fi)
    army = b.as_a(av, 'ent.Army', 'fc_l')
    fb.op('Mov', dst=ae, src=army)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ae), offset='fc_l')
    mv = b.call('haxe.ds.ObjectMap.get', mm, fb.dyn(army))
    fb.op('JNull', reg=mv, offset='fc_l')
    fb.op('SafeCast', dst=beh, src=mv)
    fb.op('EnumIndex', dst=bix, value=beh)
    fb.op('JNotEq', a=bix, b=b.const('i32', flee_i), offset='fc_l')
    # Preserve ranged kiting (opponents.length > 0); only clean warzone Flee (opponents empty)
    fb.op('EnumField', dst=fopp, value=beh, construct=flee_i, field=1)
    fb.op('JNull', reg=fopp, offset='fc_f0')
    fb.op('JSGt', a=b.field(fopp, 'length'), b=b.const('i32', 0), offset='fc_l')
    fb.label('fc_f0')
    # 1. Structure-footprint Flee arrival (skip while warzone retreat latch is active to avoid 18u ring oscillation)
    fb.op('EnumField', dst=fpt, value=beh, construct=flee_i, field=0)
    fb.op('JNull', reg=fpt, offset='fc_c2')
    fb.op('JTrue', cond=wz_latched, offset='fc_c2')
    _flee_struct_arrived(fb, b, cx, fac, army, b.field(fpt, 'x'), b.field(fpt, 'y'), 'fc_clr')
    # 2. Load lastMicroChangeTime[army] once (0 if absent) for `flclr` and `wzrec`
    fb.label('fc_c2')
    fb.op('Mov', dst=lmc, src=zero)
    fb.op('JNull', reg=lmcm, offset='fc_lmc')
    lmv = b.call('haxe.ds.ObjectMap.get', lmcm, fb.dyn(army))
    fb.op('JNull', reg=lmv, offset='fc_lmc')
    fb.op('SafeCast', dst=lmc, src=lmv)
    fb.label('fc_lmc')
    # 2a. Explicit clear stamp (`flclr`) from new hunt contest/chase creation
    clv = b.call('haxe.ds.ObjectMap.get', flclr, fb.dyn(army))
    fb.op('JNull', reg=clv, offset='fc_wzr')
    fb.op('SafeCast', dst=clt, src=clv)
    fb.op('JSGte', a=clt, b=lmc, offset='fc_clr')
    # 2b. Warzone balance recovered (`wzrec[wz]` fresh and neither latch active): clear healthy non-starving Flee
    fb.label('fc_wzr')
    fb.op('JFalse', cond=wz_ok, offset='fc_ord')
    fb.op('JSLt', a=wzrt, b=lmc, offset='fc_ord')
    fb.op('JSGt', a=wzage, b=b.const('f64', 5), offset='fc_ord')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ae), b=hp_min, offset='fc_ord')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', army), offset='fc_clr')
    _supply_share(fb, b, cx, army, 'fc_clr', q=sq)
    fb.op('JSGte', a=sq, b=sup_min, offset='fc_clr')
    # 2c. New MILITARY / DEFENSE combat order differing from the order active when Flee started (`floid`)
    fb.label('fc_ord')
    _order_of(fb, b, cx, fac, army, cur_ord, 'fc_l')
    ot = b.field(cur_ord, 'type')
    fb.op('JNull', reg=ot, offset='fc_l')
    fb.op('EnumIndex', dst=oix, value=ot)
    fb.op('JEq', a=oix, b=b.const('i32', MILITARY), offset='fc_oc')
    fb.op('JNotEq', a=oix, b=b.const('i32', DEFENSE), offset='fc_l')
    fb.label('fc_oc')
    prev_ord = b.call('haxe.ds.ObjectMap.get', floid, fb.dyn(army))
    fb.op('JNull', reg=prev_ord, offset='fc_clr')
    fb.op('JEq', a=prev_ord, b=fb.dyn(cur_ord), offset='fc_l')
    fb.label('fc_clr')
    fb.op('JNull', reg=fpt, offset='fc_idle')
    _other_flee(fb, b, cx, army, now, b.field(fpt, 'x'), b.field(fpt, 'y'), 'fc_idle')
    _clear_flee_maps(fb, b, cx, army)
    b.call('haxe.ds.ObjectMap.remove', floid, fb.dyn(army))
    fb.label('fc_idle')
    fb.op('Call4', dst=cam_r, fun=tid, arg0=0, arg1=1, arg2=army, arg3=idle_beh)
    fb.op('JAlways', offset='fc_l')
    fb.label('fc_end')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    gate_site(cx, sites[0], w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    return 1
