"""Base-kill campaign section: Phase-0 village-strike stack preservation and static-gun corridor hazard guards.

Standalone cached HL helpers (0 extra loop registers in `build_bk_campaign`, own traps) wired into `bkcamp/vstrike.py`:
- `emit_vs_l2_spare`: refreshes `SPARE_ARMY` before a Phase-1 `press` `spq==0` `vs_l2` handoff.
- `emit_p0_stack_preserve`: in Phase 0 (`att`), when a staging foothold already exists (`dist(stg, be) <= BC_FOOT_NEAR`)
  and our reachable stack is already near `pot_bar` (`REACH >= VS_P0_PM_K = 0.70`) — or total coalition/own army power
  is `>= VS_P0_P_K = 0.85 * pot_bar` while units are healing/refilling (not supply-blocked by `gfar`) — hold off
  non-essential `vs_l2` village dives so the stack heals/assembles cleanly and crosses `pot_bar` into Phase 1 (`muster`).
- `emit_corridor_hazard_skip` / `emit_corridor_hazard_pen`: general data-driven static-defense corridor hazard check.
  Tests whether marching from our nearest no-drain structure to target village `tgt` passes within `VS_GUN_HAZARD_R`
  (145u) of any at-war enemy active Main Base (or `tgt` itself lies within 145u of one) OR any reconned, non-guest,
  unoccupied enemy structure with an active armed defensive building (`BaseBuilding` with `get_power > 0`, `canFight`,
  `get_isWorking`, `get_attackRange > 0`, e.g. `MissileBattery`, armed `NeuralNode`, or any armed turret)."""
from rules import bkstate as bks
from rules.bkcamp.capkeep import nearest_nodrain_struct
from rules.bkcamp.shared import BC_FOOT_NEAR
from rules.common import *

VS_P0_PM_K = 0.70            # hold Phase-0 vs_l2 when foothold exists and Pm >= 0.70 * pot_bar (REACH >= 0.70)
VS_P0_P_K = 0.85             # ... or total army power P >= 0.85 * pot_bar while units heal/refill (not gfar-blocked)
VS_P0_GFAR_MAX = 0.20        # max gfar / po share to count total army as base-reachable during healing dips
VS_P0_POT_FALLBACK_K = 1.65  # fallback BC_POT multiplier when Pm == 0 (cannot recover exact pot_bar = pm / rq)
VS_P0_FLOOR_FALLBACK = 650000.0  # fallback BC_SOLO_GUN_BASE when Pm == 0
VS_GUN_HAZARD_R = 145.0      # gun corridor hazard radius (u) around enemy Main Bases & armed defensive buildings
VS_GUN_PREFILTER_R = 175.0   # village-center prefilter radius (VS_GUN_HAZARD_R + 30u max building offset)
VS_HAZARD_PEN = 50000.0      # score penalty in `_emit_vstrike` for killbox-corridor strike villages
VS_RANK_HAZARD_PEN = 100.0   # score penalty in `vs_rank` for killbox-corridor fallback villages


def emit_vs_l2_spare(cx):
    """Standalone HL helper `(my, mlen, t) -> void`: refreshes `SPARE_ARMY` before a Phase-1 `press` `spq==0` `vs_l2`
    handoff so armies stay usable by `strat`/`raid` if the village strike pass ends without claiming them."""
    fid = cx.__dict__.get('_vsl2_sp')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('hl.types.ArrayObj'), cx.t('i32'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    my, mlen, t = 0, 1, 2
    void = fb.reg(cx.t('void'))
    fb.op('JNull', reg=my, offset='end')
    spm, td, k = _global_map(fb, b, cx, bks.SPARE_ARMY), fb.dyn(t), fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, my, mlen, k, 'l', 'end')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='l')
    b.call('haxe.ds.ObjectMap.set', spm, fb.dyn(a), td)
    fb.op('JAlways', offset='l')
    fb.label('end')
    fb.op('Ret', ret=void)
    fid = fb.build()
    cx.__dict__['_vsl2_sp'] = fid
    return fid


def _build_p0_stack_preserve(cx):
    """aimod_vs_p0_pres(fac, t, pm, dd, rq) -> bool: True when Phase-0 `vs_l2` should hold off village dives so a
    foothold-staged stack near `pot_bar` (`rq >= 0.70`, or `total_P >= 0.85 * pot_bar` while healing/refilling) can
    assemble cleanly and cross `pot_bar` into Phase 1 (`muster`). Cached per image."""
    fid = cx.__dict__.get('_vs_p0_pres')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    fac, t, pm, dd, rq = 0, 1, 2, 3, 4
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    fac_d = fb.dyn(fac)
    zero = b.const('f64', 0)
    cbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAMP_BASE), fac_d)
    fb.op('JNull', reg=cbv, offset='end')
    cbe = b.cast(cbv, 'ent.Entity')
    stv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STAGING), fac_d)
    fb.op('JNull', reg=stv, offset='end')
    stg = b.cast(stv, 'ent.Entity')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', stg, cbe), b=b.const('f64', float(BC_FOOT_NEAR)), offset='end')
    # (a) Reachable power already >= 70% of pot_bar (`rq = Pm / pot_bar`)
    fb.op('JSGte', a=rq, b=_ratio(fb, b, VS_P0_PM_K), offset='yes')
    # (b) Total army power already >= 85% of pot_bar while units heal/refill (and not gfar supply-blocked)
    pb_m, pt_m, po_m = (_global_map(fb, b, cx, n) for n in (bks.P_POST_B, bks.P_POST_T, bks.P_POST))
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', pb_m, fac_d), b=fb.dyn(cbe), offset='end')
    age, po, gfar, tot_p, pbar, q = (fb.reg(cx.t('f64')) for _ in range(6))
    _age(fb, b, cx, pt_m, fac_d, t, 'end', dst=age)
    fb.op('JSLt', a=age, b=zero, offset='end')
    fb.op('JSGt', a=age, b=b.const('f64', bks.BC_D_FRESH), offset='end')
    _map_val(fb, b, cx, po_m, fac_d, 'end', dst=po)
    fb.op('JSLte', a=po, b=zero, offset='end')
    fb.op('Mov', dst=gfar, src=zero)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.GF_POST), fac_d, 'gfd', dst=gfar)
    fb.label('gfd')
    fb.op('Mul', dst=q, a=po, b=_ratio(fb, b, VS_P0_GFAR_MAX))
    fb.op('JSGt', a=gfar, b=q, offset='end')
    # Sum coalition fresh P_POST bound to the exact same `cbe`
    fb.op('Mov', dst=tot_p, src=po)
    st = _state(fb, b, cx)
    ld = b.call('ent.Entity.get_owner', cbe)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset='pd')
    fb.op('JNull', reg=ld, offset='pd')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('pl')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset='pd')
    g = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JEq', a=g, b=fac, offset='pl')
    bks.live_attacker(fb, b, st, g, ld, 'pl')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, g), offset='pl')
    g_d = fb.dyn(g)
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', pb_m, g_d), b=fb.dyn(cbe), offset='pl')
    _age(fb, b, cx, pt_m, g_d, t, 'pl', dst=age)
    fb.op('JSLt', a=age, b=zero, offset='pl')
    fb.op('JSGt', a=age, b=b.const('f64', bks.BC_D_FRESH), offset='pl')
    _map_val(fb, b, cx, po_m, g_d, 'pl', dst=q)
    fb.op('JSLte', a=q, b=zero, offset='pl')
    fb.op('Add', dst=tot_p, a=tot_p, b=q)
    fb.op('JAlways', offset='pl')
    fb.label('pd')
    # Recover exact `pot_bar = pm / rq` when `rq > 0 && pm > 0`, else conservative upper-bound fallback from `dd`
    fb.op('JSLte', a=rq, b=zero, offset='fb_bar')
    fb.op('JSLte', a=pm, b=zero, offset='fb_bar')
    fb.op('SDiv', dst=pbar, a=pm, b=rq)
    fb.op('JAlways', offset='chk')
    fb.label('fb_bar')
    fb.op('Mov', dst=q, src=zero)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.DG_OWN), fac_d, 'dgd', dst=q)
    fb.label('dgd')
    fb.op('Sub', dst=pbar, a=dd, b=q)
    fb.op('JSGte', a=pbar, b=zero, offset='dap')
    fb.op('Mov', dst=pbar, src=zero)
    fb.label('dap')
    fb.op('Mul', dst=pbar, a=pbar, b=_ratio(fb, b, VS_P0_POT_FALLBACK_K))
    fb.op('Mov', dst=q, src=b.call('ent.Entity.get_lifeRatio', cbe))
    fb.op('Mul', dst=q, a=q, b=_ratio(fb, b, 0.5))
    fb.op('Add', dst=q, a=q, b=_ratio(fb, b, 0.5))
    fb.op('Mul', dst=q, a=q, b=b.const('f64', VS_P0_FLOOR_FALLBACK))
    fb.op('JSGte', a=pbar, b=q, offset='chk')
    fb.op('Mov', dst=pbar, src=q)
    fb.label('chk')
    fb.op('JSLte', a=pbar, b=zero, offset='end')
    fb.op('Mul', dst=q, a=pbar, b=_ratio(fb, b, VS_P0_P_K))
    fb.op('JSLt', a=tot_p, b=q, offset='end')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_vs_p0_pres'] = fid
    return fid


def emit_p0_stack_preserve(fb, cx, helpers, fac, t, pm, dd, rq, skip_lbl, *, new_ids=None):
    """Jump to `skip_lbl` when Phase-0 `vs_l2` should hold off village dives to let a foothold-staged stack reach Phase 1."""
    fid = _build_p0_stack_preserve(cx)
    if new_ids is not None:
        new_ids.add(fid)
    hit = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=hit, fun=fid, args=[fac, t, pm, dd, rq])
    fb.op('JTrue', cond=hit, offset=skip_lbl)


def _build_corridor_hazard(cx):
    """aimod_vs_cor_haz(fac, tgt) -> bool: True when marching from `fac`'s nearest no-drain structure to `tgt` passes
    within `VS_GUN_HAZARD_R` (145u) of an at-war enemy active Main Base (or `tgt` sits within 145u of one) OR any
    reconned, non-guest, unoccupied enemy structure with an active armed turret building (`get_power > 0`, `canFight`,
    `get_isWorking`, `get_attackRange > 0`). Returns False if `fac` already besieges/occupies `tgt`. Cached per image."""
    fid = cx.__dict__.get('_vs_cor_haz')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    fac, tgt = 0, 1
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=tgt, offset='end')
    # Never flag a village we already besiege or occupy
    ts = b.as_a(tgt, 'ent.Structure', 'nosg')
    tsg = b.field(ts, 'siege')
    fb.op('JNull', reg=tsg, offset='nosg')
    fb.op('JEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', tsg), b=fac, offset='end')
    fb.op('JEq', a=b.field(tsg, 'besiegingFaction'), b=fac, offset='end')
    fb.label('nosg')
    # Anchor = nearest no-drain structure to `tgt`, fallback STAGING[fac], fallback mainBase
    fb_ent = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=fb_ent)
    stv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STAGING), fb.dyn(fac))
    fb.op('JNull', reg=stv, offset='n_st')
    fb.op('Mov', dst=fb_ent, src=b.cast(stv, 'ent.Entity'))
    fb.label('n_st')
    anc = fb.reg(cx.t('ent.Entity'))
    nearest_nodrain_struct(fb, b, cx, fac, tgt, fb_ent, anc)
    fb.op('JNotNull', reg=anc, offset='anc_ok')
    mb0 = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb0, offset='end')
    fb.op('Mov', dst=anc, src=mb0)
    fb.label('anc_ok')
    ax, ay, sx, sy, px, py = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Mov', dst=ax, src=b.field(anc, 'posx'))
    fb.op('Mov', dst=ay, src=b.field(anc, 'posy'))
    fb.op('Mov', dst=sx, src=b.field(tgt, 'posx'))
    fb.op('Mov', dst=sy, src=b.field(tgt, 'posy'))
    zero = b.const('f64', 0)
    haz_r = b.const('f64', VS_GUN_HAZARD_R)
    st = _state(fb, b, cx)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset='end')
    fi, fn, si, sn, bi, bn = (fb.reg(cx.t('i32')) for _ in range(6))
    xf = fb.reg(cx.t('ent.Faction'))
    ce = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=fn, src=b.field(fs, 'length'))
    fb.op('Mov', dst=fi, src=b.const('i32', 0))
    b.loop_head('fl')
    fb.op('JSGte', a=fi, b=fn, offset='end')
    fb.op('Mov', dst=xf, src=b.cast(b.call('hl.types.ArrayObj.getDyn', fs, fi), 'ent.Faction'))
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=xf, offset='fl')
    fb.op('JEq', a=xf, b=fac, offset='fl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, xf), offset='fl')
    sts = b.cast(fb.get(xf, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset='fl')
    fb.op('Mov', dst=sn, src=b.field(sts, 'length'))
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    b.loop_head('sl')
    fb.op('JSGte', a=si, b=sn, offset='fl')
    cs = b.cast(b.call('hl.types.ArrayObj.getDyn', sts, si), 'ent.Structure')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=cs, offset='sl')
    fb.op('Mov', dst=ce, src=cs)
    fb.op('JEq', a=ce, b=tgt, offset='sl')
    fb.op('Mov', dst=px, src=b.field(ce, 'posx'))
    fb.op('Mov', dst=py, src=b.field(ce, 'posy'))
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', cs), offset='nmb')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', cs), offset='sl')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', tgt, ce), b=haz_r, offset='hit')
    _crosses(fb, b, cx, ax, ay, sx, sy, px, py, VS_GUN_HAZARD_R, 'hit')
    fb.op('JAlways', offset='sl')
    fb.label('nmb')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', cs, fac), offset='sl')
    gz = b.call('ent.Entity.get_zone', ce)
    fb.op('JNull', reg=gz, offset='gzok')
    fb.op('JNotEq', a=b.field(gz, 'owner'), b=xf, offset='sl')
    fb.label('gzok')
    csg = b.field(cs, 'siege')
    fb.op('JNull', reg=csg, offset='sgok')
    fb.op('JNotNull', reg=b.field(csg, 'occupier'), offset='sl')
    fb.label('sgok')
    _crosses(fb, b, cx, ax, ay, sx, sy, px, py, VS_GUN_PREFILTER_R, 'bchk')
    fb.op('JAlways', offset='sl')
    fb.label('bchk')
    bp = b.field(cs, 'buildings')
    fb.op('JNull', reg=bp, offset='sl')
    barr = b.cast(b.field(bp, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=barr, offset='sl')
    fb.op('Mov', dst=bn, src=b.field(barr, 'length'))
    fb.op('Mov', dst=bi, src=b.const('i32', 0))
    b.loop_head('bl')
    fb.op('JSGte', a=bi, b=bn, offset='sl')
    bd = b.cast(b.call('hl.types.ArrayObj.getDyn', barr, bi), 'ent.BaseBuilding')
    fb.op('Incr', dst=bi)
    fb.op('JNull', reg=bd, offset='bl')
    fb.op('JSLte', a=b.call('ent.Entity.get_power', bd), b=zero, offset='bl')
    fb.op('JFalse', cond=b.call('ent.Entity.canFight', bd), offset='bl')
    fb.op('JFalse', cond=b.call('ent.BaseBuilding.get_isWorking', bd), offset='bl')
    fb.op('JSLte', a=b.call('ent.Entity.get_attackRange', bd), b=zero, offset='bl')
    fb.op('Mov', dst=px, src=b.field(bd, 'posx'))
    fb.op('Mov', dst=py, src=b.field(bd, 'posy'))
    _crosses(fb, b, cx, ax, ay, sx, sy, px, py, VS_GUN_HAZARD_R, 'hit')
    fb.op('JAlways', offset='bl')
    fb.label('hit')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_vs_cor_haz'] = fid
    return fid


def emit_corridor_hazard_skip(fb, cx, helpers, fac, tgt, hit_lbl, *, new_ids=None, tmp=None):
    """Jump to `hit_lbl` when marching to `tgt` crosses an enemy Main Base or armed-structure gun corridor."""
    fid = _build_corridor_hazard(cx)
    if new_ids is not None:
        new_ids.add(fid)
    hit = fb.reg(cx.t('bool')) if tmp is None else tmp
    fb.op('Call2', dst=hit, fun=fid, arg0=fac, arg1=tgt)
    fb.op('JTrue', cond=hit, offset=hit_lbl)


def emit_corridor_hazard_pen(fb, b, cx, helpers, fac, tgt, key_reg, pen, *, new_ids=None, tmp=None):
    """Add `pen` to `key_reg` (f64) when marching to `tgt` crosses an enemy Main Base or armed-structure gun corridor."""
    u = _uid('vhp')
    fid = _build_corridor_hazard(cx)
    if new_ids is not None:
        new_ids.add(fid)
    hit = fb.reg(cx.t('bool')) if tmp is None else tmp
    fb.op('Call2', dst=hit, fun=fid, arg0=fac, arg1=tgt)
    fb.op('JFalse', cond=hit, offset=u + 'd')
    fb.op('Add', dst=key_reg, a=key_reg, b=b.const('f64', float(pen)))
    fb.label(u + 'd')


def publish_departures(fb, b, cx, st, fac, village, t, roster, longest, shift_max):
    """Freeze departure times for the exact packs that met the launch bar together.
    Later gather tests can change VS_DLY without moving an already agreed departure."""
    u = _uid('vsdep')
    owner = b.call('ent.Entity.get_owner', village)
    fb.op('JNull', reg=owner, offset=u + 'done')
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, bks.VS_GO, owner), fb.dyn(village), fb.dyn(t))
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset=u + 'done')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(u)
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset=u + 'done')
    member = b.call('hl.types.ArrayObj.getDyn', fs, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=member, offset=u)
    due = _map_val(fb, b, cx, roster, member, u)
    fb.op('Sub', dst=due, a=longest, b=due)
    fb.op('JSLte', a=due, b=b.const('f64', shift_max), offset=u + 'due')
    fb.op('Mov', dst=due, src=b.const('f64', shift_max))
    fb.label(u + 'due')
    fb.op('Add', dst=due, a=t, b=due)
    for key, value in zip(bks.VS_JOIN, (village, owner, fac, due)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, key), member, fb.dyn(value))
    fb.op('JAlways', offset=u)
    fb.label(u + 'done')


def reserved_power(fb, b, cx, member, village, owner, t, dst, late, fresh, done):
    """A reserved pack can sustain its partners' advance, but cannot open a second launch.
    Use its current gather count once, in place of arrived and dispatched power."""
    u = _uid('vsres')
    if late is not None:
        fb.op('JFalse', cond=late, offset=u)
    target = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_JOIN[0]), member)
    fb.op('JNotEq', a=target, b=fb.dyn(village), offset=u)
    if late is None:
        fb.op('JAlways', offset=done)
    else:
        posted = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_JOIN[1]), member)
        fb.op('JNotEq', a=posted, b=fb.dyn(owner), offset=u)
        elapsed = _age(fb, b, cx, _global_map(fb, b, cx, bks.VS_JOIN[3]), member, t, u)
        fb.op('JSGt', a=elapsed, b=fresh, offset=u)
        power, site, stamp = (_global_map(fb, b, cx, key) for key in bks.VS_GATH)
        fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', site, member), b=fb.dyn(village), offset=u)
        age = _age(fb, b, cx, stamp, member, t, u)
        fb.op('JSLt', a=age, b=b.const('f64', 0), offset=u)
        fb.op('JSGt', a=age, b=fresh, offset=u)
        ready = _map_val(fb, b, cx, power, member, u)
        fb.op('JSLte', a=ready, b=b.const('f64', 0), offset=u)
        fb.op('Add', dst=dst, a=dst, b=ready)
        fb.op('JAlways', offset=done)
    fb.label(u)


def scheduled_departure(fb, b, cx, st, fac, village, t, vsm, be, gathered, go, held, wait, send, missing, fresh):
    """A signed-up pack waits for its own departure, then consumes the invitation once.
    Ordinary captures and latecomers must pass their own gather check."""
    u = _uid('vsjoin')
    fb.op('JFalse', cond=vsm, offset=missing)
    fb.op('JNotEq', a=village, b=be, offset=missing)
    target, owner, lead, due = (_global_map(fb, b, cx, key) for key in bks.VS_JOIN)
    df = fb.dyn(fac)
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', target, df), b=fb.dyn(village), offset=missing)
    fb.op('JSLte', a=gathered, b=b.const('f64', 0), offset=u + 'cancel')
    vo = b.call('ent.Entity.get_owner', village)
    fb.op('JNull', reg=vo, offset=u + 'cancel')
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', owner, df), b=fb.dyn(vo), offset=u + 'cancel')
    initiator = b.cast(b.call('haxe.ds.ObjectMap.get', lead, df), 'ent.Faction')
    fb.op('JNull', reg=initiator, offset=u + 'cancel')
    bks.live_attacker(fb, b, st, initiator, vo, u + 'cancel')
    fb.op('JEq', a=fac, b=initiator, offset=u + 'time')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, initiator), offset=u + 'cancel')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, vo), offset=u + 'cancel')
    # VS_MEM can stay live while the initiator pursues a different foothold.
    # Require either its reservation or an actual departure for this village.
    lead_key = fb.dyn(initiator)
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', target, lead_key), b=fb.dyn(village), offset=u + 'left')
    fb.op('JEq', a=b.call('haxe.ds.ObjectMap.get', owner, lead_key), b=fb.dyn(vo), offset=u + 'mem')
    fb.label(u + 'left')
    launch_age = bks.foot_go_age(fb, b, cx, initiator, village, t, u + 'cancel')
    fb.op('JSGt', a=launch_age, b=b.const('f64', BC_FF_GO_T), offset=u + 'cancel')
    fb.label(u + 'mem')
    mem, stamp = (_global_map(fb, b, cx, key) for key in bks.VS_MEM)
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', mem, lead_key), b=fb.dyn(village), offset=u + 'cancel')
    age = _age(fb, b, cx, stamp, initiator, t, u + 'cancel')
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=u + 'cancel')
    fb.op('JSGt', a=age, b=b.const('f64', fresh), offset=u + 'cancel')
    fb.label(u + 'time')
    elapsed = _age(fb, b, cx, due, fac, t, u + 'cancel')
    fb.op('JSGt', a=elapsed, b=b.const('f64', fresh), offset=u + 'cancel')
    fb.op('JSGte', a=elapsed, b=b.const('f64', 0), offset=u + 'send')
    # Refresh the reserved count while waiting. The original post already names this village.
    for key, value in ((bks.VS_GATH[0], gathered), (bks.VS_GATH[2], t)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, key), df, fb.dyn(value))
    fb.op('Bool', dst=go, value=False)
    fb.op('Bool', dst=held, value=True)
    fb.op('JAlways', offset=wait)
    fb.label(u + 'send')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.VS_GATH[2]), df)
    b.call('haxe.ds.ObjectMap.remove', target, df)
    fb.op('JAlways', offset=send)
    fb.label(u + 'cancel')
    b.call('haxe.ds.ObjectMap.remove', target, df)
    fb.op('JAlways', offset=missing)
