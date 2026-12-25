"""Base-kill campaign helper: foothold / stepping-stone village walk gate (`_village_leg`, split out of muster.py).

Separates short foothold village legs from long base-kill marches (`_arrive_gate`):
- Uses `helpers['rlen']` (zone-route length without `rlenw`'s `RLEN_WORM_D = 95.24` base-kill worm hold): live `footsg`
  across 172353 / 171421 / 174920 proved stacks arrive at 1-hop villages (147-215 units) with 95-100% max supply; charging
  95.24 units on top of `BC_VIL_ARR` (66.67) blocked adjacent neutral stepping stones (`Zay-dak` 147, `Za-iel` 165, `Lardah` 147)
  at `ms = 140-185` (`footx why=4 nc=0 nl>0` for 103 rows in 172353).
- In the candidate scan (`from_land=True`), starts from `nearest_nodrain_struct(fac, tgt, x)` — the exact own no-drain
  structure where `ff_gather_point` gathers the pack — rather than `stg` (nearest to `be`).
- Credits a ready unlocked Supply Drop (`DROP_FREE`, fresh within `SD_FRESH`, or active `DROP_ZONES` on `tgt`'s zone) for
  non-mechanical armies, lowering the arrival floor from `BC_VIL_ARR` (66.67) to `SUP_RESERVE` (16.67), matching
  `aimod_raidsup` while `sdrop.py` protects and casts that drop on `FOOT_ANNEX` if the fight runs low."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkcamp.capkeep import nearest_nodrain_struct
from rules.bkcamp.shared import *  # noqa: F401,F403

BC_VIL_ARR = 30 * SUP_DRAIN_S + SUP_RESERVE  # supply an army must still hold on reaching a village it will besiege: ~30 s of drain (the
                                             # militia fight until the occupation range is entered, where the drain stops: `isInHostileZone` false in `isInOccupationRange`)
                                             # + the reserve (50 + 17 = 67). Not BC_DEP_SUP x max: that share is for the base fight, with no drain stop
FF_SHUTTLE_GAIN = 120.0  # forward airfield/Main Base hub must save at least this much distance to target over walking
FF_GO_SUP_MIN = 0.55     # minimum supply ratio to dispatch a unit into a hostile-zone `footgo` attack
P0_STAGE_MAP = 'p0stg'   # army -> State.time when Phase-0 forward shuttle staged/kept it at hub (blocks checkPatrols only)
P0_STAGE_TTL = 45.0      # s: fresh window during which checkPatrols leaves Phase-0 forward-staged armies at hub
P0_STAGE_NEAR = 180.0    # u: armies already within this of forward hub during Phase-0 staging refresh p0stg


def _emit_ff_hub(cx, helpers):
    """Standalone HL helper (0 regs in build_bk_campaign): `(fac, x, tgt, min_gain) -> ent.Entity`.
    Returns our nearest living owned airfield `Structure` (Main Base or Village with finished Airfield) to `tgt` that
    saves > `min_gain` over `dist(x, tgt)`, is at least `SHUTTLE_MIN` from `x`, and beats walking via `aimod_eta`
    (with `>= 2` live airfields and `Solari >= SHUTTLE_SOLARI`); null for flyers or when no shuttle helps."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('f64')], cx.t('ent.Entity'))
    b = B(fb)
    fac, x, tgt, gain = 0, 1, 2, 3
    hub = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=hub)
    fb.op('JNull', reg=fac, offset='fh_d')
    fb.op('JNull', reg=x, offset='fh_d')
    fb.op('JNull', reg=tgt, offset='fh_d')
    xa = b.as_a(x, 'ent.Army', 'fh_nf')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', xa), offset='fh_d')
    fb.label('fh_nf')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', SHUTTLE_SOLARI), offset='fh_d')
    best = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=best, a=b.call('ent.Entity.getDistTo', x, tgt), b=gain)
    fb.op('JSLte', a=best, b=b.const('f64', 0), offset='fh_d')
    ga_ = cx.fn('ent.Faction.getAirfields')
    gnul = fb.reg(cx.code.types[ga_.type.value].definition.args[1].value)
    fb.op('Null', dst=gnul)
    afs0 = fb.reg(cx.code.types[ga_.type.value].definition.ret.value)
    fb.op('Call2', dst=afs0, fun=ga_.findex.value, arg0=fac, arg1=gnul)
    fb.op('JNull', reg=afs0, offset='fh_d')
    afs = b.call('hl.types.ArrayObj.copy', b.cast(fb.dyn(afs0), 'hl.types.ArrayObj'))
    fb.op('JSLt', a=b.field(afs, 'length'), b=b.const('i32', 2), offset='fh_d')
    i, live = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    dt, dx, et, wk = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    fb.op('Mov', dst=live, src=b.const('i32', 0))
    b.loop_head('fh_l')
    fb.op('JSGte', a=i, b=b.field(afs, 'length'), offset='fh_ld')
    raw = b.call('hl.types.ArrayObj.getDyn', afs, i)
    fb.op('Incr', dst=i)
    afe = b.as_a(raw, 'ent.Entity', 'fh_l')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', afe), offset='fh_l')
    fb.op('Incr', dst=live)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', afe), b=fac, offset='fh_l')
    afs_ = b.as_a(afe, 'ent.Structure', 'fh_l')
    fb.op('JSLte', a=b.call('ent.Structure.getAirfieldRange', afs_), b=b.const('f64', 0), offset='fh_l')
    fb.op('Mov', dst=dt, src=b.call('ent.Entity.getDistTo', afe, tgt))
    fb.op('JSGte', a=dt, b=best, offset='fh_l')
    fb.op('Mov', dst=dx, src=b.call('ent.Entity.getDistTo', x, afe))
    fb.op('JSLt', a=dx, b=b.const('f64', SHUTTLE_MIN), offset='fh_l')
    fb.op('Call3', dst=et, fun=helpers['eta'], arg0=fac, arg1=x, arg2=afe)
    fb.op('SDiv', dst=wk, a=dx, b=b.const('f64', CONTEST_SPD))
    fb.op('Sub', dst=wk, a=wk, b=b.const('f64', 1))
    fb.op('JSGte', a=et, b=wk, offset='fh_l')
    fb.op('Mov', dst=best, src=dt)
    fb.op('Mov', dst=hub, src=afe)
    fb.op('JAlways', offset='fh_l')
    fb.label('fh_ld')
    fb.op('JSGte', a=live, b=b.const('i32', 2), offset='fh_d')
    fb.op('Null', dst=hub)
    fb.label('fh_d')
    fb.op('Ret', ret=hub)
    return fb.build()


def _get_ff_hub(cx, helpers, new_ids=None):
    fid = helpers.get('_ff_hub')
    if fid is None:
        fid = _emit_ff_hub(cx, helpers)
        helpers['_ff_hub'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_vleg_shuttle(cx, helpers, hub_fn):
    """Standalone HL helper: `(fac, src, tgt, sup, flr) -> bool`. True when `src` can shuttle to a forward owned
    airfield `hub` (`_emit_ff_hub`) and still walk `hub -> tgt` with at least `flr` supply left."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('f64'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    fac, src, tgt, sup, flr = range(5)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    hub = fb.reg(cx.t('ent.Entity'))
    fb.op('CallN', dst=hub, fun=hub_fn, args=[fac, src, tgt, b.const('f64', FF_SHUTTLE_GAIN)])
    fb.op('JNull', reg=hub, offset='vs_d')
    leg, lnd, sdl = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Call3', dst=leg, fun=helpers['rlen'], arg0=hub, arg1=tgt, arg2=b.const('f64', 0))
    fb.op('Call2', dst=lnd, fun=helpers['ndland'], arg0=fac, arg1=tgt)
    fb.op('Add', dst=sdl, a=lnd, b=b.const('f64', BC_STAGE_AT))
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', hub, tgt), b=sdl, offset='vs_l')
    fb.op('Mul', dst=lnd, a=lnd, b=_detour(fb, b, cx, hub, tgt, leg))
    fb.op('JSLte', a=leg, b=lnd, offset='vs_l')
    fb.op('Mov', dst=leg, src=lnd)
    fb.label('vs_l')
    fb.op('Mul', dst=leg, a=leg, b=_ratio(fb, b, SUP_U))
    fb.op('Sub', dst=leg, a=sup, b=leg)
    fb.op('JSLt', a=leg, b=flr, offset='vs_d')
    fb.op('Bool', dst=res, value=True)
    fb.label('vs_d')
    fb.op('Ret', ret=res)
    return fb.build()


def _emit_issue_patrol(fb, b, cx, helpers, add, at, a, hub, orders, ctrl, done):
    """Throttle `bcmv`, strip any stale non-`hub` `Patrol` holding `a`, and issue `Patrol(hub)` via `addOrder`."""
    u = _uid('isp')
    _throttle(fb, b, cx, 'bcmv', a, BC_MOVE_T, done)
    fb.op('JNull', reg=orders, offset=u + 'no')
    k, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    ad = fb.dyn(a)
    fb.op('Mov', dst=k, src=b.field(orders, 'length'))
    b.loop_head(u + 'l')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset=u + 'no')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    fb.op('JSGte', a=k, b=b.field(orders, 'length'), offset=u + 'l')
    po = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder', u + 'l')
    pou = b.field(po, 'units')
    fb.op('JNull', reg=pou, offset=u + 'l')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', pou, ad), offset=u + 'l')
    fb.op('EnumIndex', dst=ix, value=b.field(po, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', PATROL), offset=u + 'l')
    fb.op('JEq', a=b.call('logic.ai.AIOrder.getTarget', po), b=hub, offset=done)
    _take_army(fb, b, cx, po, a)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'no')
    aio = b.field(ctrl, 'aiOrders')
    fb.op('JNull', reg=aio, offset=done)
    parr = _new_array(fb, b, cx)
    b.call('hl.types.ArrayObj.push', parr, fb.dyn(a))
    pk = fb.reg(cx.t('logic.ai.AIOrderType'))
    fb.op('MakeEnum', dst=pk, construct=PATROL, args=[hub])
    pnul = []
    for n_ in (6, 7, 8, 9, 10):
        r_ = fb.reg(at[n_])
        fb.op('Null', dst=r_)
        pnul.append(r_)
    pres = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('CallN', dst=pres, fun=helpers.get('addOrder', add.findex.value),
          args=[aio, pk, b.const('i32', 0), parr, hub, fb.string('Move')] + pnul)


def _get_af_step(cx, helpers, arg_types, new_ids=None):
    key = ('_af_step', tuple(arg_types))
    fid = helpers.get(key)
    if fid is None:
        fid = _emit_airfield_step(cx, helpers, arg_types)
        helpers[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_ff_shuttle(cx, helpers, add, at, arg_types, new_ids=None):
    """Standalone HL helper: `(fac, a, tgt, orders, ctrl) -> bool`. True when `a` is already in an active forward
    shuttle `Patrol` toward `tgt`, or was stepped into an airfield circle / issued `Patrol(hub)` toward `tgt`."""
    fb = FB(cx, arg_types, cx.t('bool'))
    b = B(fb)
    fac, a, tgt, orders, ctrl = range(5)
    ret = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ret, value=False)
    fb.op('JNull', reg=fac, offset='ffs_d')
    fb.op('JNull', reg=a, offset='ffs_d')
    fb.op('JNull', reg=tgt, offset='ffs_d')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='ffs_d')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=a)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ae, tgt), b=b.const('f64', BC_DR_AT), offset='ffs_d')
    # Preserve an already-running forward shuttle Patrol (even once in-transit dist drops below SHUTTLE_MIN).
    fb.op('JNull', reg=orders, offset='ffs_h')
    stgv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STAGING), fb.dyn(fac))
    k, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    dt = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dt, src=b.call('ent.Entity.getDistTo', ae, tgt))
    ad = fb.dyn(a)
    fb.op('Mov', dst=k, src=b.field(orders, 'length'))
    b.loop_head('ffs_ol')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='ffs_h')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    po = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder', 'ffs_ol')
    pou = b.field(po, 'units')
    fb.op('JNull', reg=pou, offset='ffs_ol')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', pou, ad), offset='ffs_ol')
    fb.op('EnumIndex', dst=ix, value=b.field(po, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', PATROL), offset='ffs_ol')
    pt = b.call('logic.ai.AIOrder.getTarget', po)
    fb.op('JNull', reg=pt, offset='ffs_ol')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', pt), offset='ffs_ol')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ae, pt), b=b.const('f64', BC_STAGE_AT), offset='ffs_ol')
    fb.op('JSGte', a=b.call('ent.Entity.getDistTo', pt, tgt), b=dt, offset='ffs_ol')
    fb.op('JEq', a=fb.dyn(pt), b=stgv, offset='ffs_ok')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', pt), b=fac, offset='ffs_ol')
    pts = b.as_a(pt, 'ent.Structure', 'ffs_ol')
    fb.op('JSGt', a=b.call('ent.Structure.getAirfieldRange', pts), b=b.const('f64', 0), offset='ffs_ok')
    fb.op('JAlways', offset='ffs_ol')
    fb.label('ffs_h')
    hub = fb.reg(cx.t('ent.Entity'))
    fb.op('CallN', dst=hub, fun=_get_ff_hub(cx, helpers, new_ids), args=[fac, ae, tgt, b.const('f64', FF_SHUTTLE_GAIN)])
    fb.op('JNull', reg=hub, offset='ffs_d')
    af_fn = _get_af_step(cx, helpers, [arg_types[0], arg_types[1], cx.t('ent.Entity'), arg_types[3], arg_types[4]], new_ids)
    st_r = fb.reg(cx.t('i32'))
    fb.op('CallN', dst=st_r, fun=af_fn, args=[fac, a, hub, orders, ctrl])
    fb.op('JNotEq', a=st_r, b=b.const('i32', 2), offset='ffs_ok')  # 1=stepped/in-Patrol/throttled, 0=wait slot (no foot-walk across gap)
    _emit_issue_patrol(fb, b, cx, helpers, add, at, a, hub, orders, ctrl, 'ffs_ok')
    fb.label('ffs_ok')
    fb.op('Bool', dst=ret, value=True)
    fb.label('ffs_d')
    fb.op('Ret', ret=ret)
    return fb.build()


def _ff_shuttle_dispatch(fb, b, cx, helpers, add, at, fac, x, tgt, mufly, orders, ctrl, done, *, new_ids=None, tmp=None):
    """If `x` should shuttle via an owned forward Airfield/Main Base toward `tgt` (or is already in a forward shuttle),
    handle it and jump to `done`; otherwise fall through to normal foot-walk. Adds 0 registers when `tmp` is passed."""
    if 'eta' not in helpers:
        return
    u = _uid('ffsd')
    fb.op('JTrue', cond=mufly, offset=u)
    args = [fac, x, tgt, orders, ctrl]
    key = ('_ff_shuttle', tuple(fb.regs[r] for r in args))
    fid = helpers.get(key)
    if fid is None:
        fid = _emit_ff_shuttle(cx, helpers, add, at, [fb.regs[r] for r in args], new_ids)
        helpers[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    r = fb.reg(cx.t('bool')) if tmp is None else tmp
    fb.op('CallN', dst=r, fun=fid, args=args)
    fb.op('JTrue', cond=r, offset=done)
    fb.label(u)


def _emit_p0_shuttle(cx, helpers, add, at, free, arg_types, new_ids=None):
    """Phase-0 (att, ffv==null, fsv==null) idle Base #1 -> forward airfield/Base #2 shuttle regrouping (0 regs in
    build_bk_campaign). Leaves expansion/defense/resupply/occupied armies untouched (`free`, `_refill_gate`, no P_RALLY),
    and stamps `P0_STAGE_MAP` (`p0stg`) so vanilla `checkPatrols` never pulls staged armies back East."""
    fb = FB(cx, arg_types, cx.t('void'))
    b = B(fb)
    fac, stg, be, my, mlen, orders, ctrl, lo, cpm, vs2 = range(10)
    void = fb.reg(cx.t('void'))
    fb.op('JTrue', cond=lo, offset='p0s_d')
    fb.op('JTrue', cond=cpm, offset='p0s_d')
    fb.op('JTrue', cond=vs2, offset='p0s_d')
    fb.op('JNull', reg=fac, offset='p0s_d')
    fb.op('JNull', reg=stg, offset='p0s_d')
    fb.op('JNull', reg=be, offset='p0s_d')
    fb.op('JNull', reg=my, offset='p0s_d')
    fb.op('JNull', reg=orders, offset='p0s_d')
    fb.op('JNull', reg=ctrl, offset='p0s_d')
    t = fb.reg(cx.t('f64'))
    _safe_time(fb, b, cx, t, 'p0s_d')
    ga_ = cx.fn('ent.Faction.getAirfields')
    gnul = fb.reg(cx.code.types[ga_.type.value].definition.args[1].value)
    fb.op('Null', dst=gnul)
    afs0 = fb.reg(cx.code.types[ga_.type.value].definition.ret.value)
    fb.op('Call2', dst=afs0, fun=ga_.findex.value, arg0=fac, arg1=gnul)
    fb.op('JNull', reg=afs0, offset='p0s_d')
    afs = b.call('hl.types.ArrayObj.copy', b.cast(fb.dyn(afs0), 'hl.types.ArrayObj'))
    fb.op('JSLt', a=b.field(afs, 'length'), b=b.const('i32', 2), offset='p0s_d')
    # Identify our forward-most living owned airfield (`fhub`) toward `be` and verify it genuinely leads another
    # owned airfield by > FF_SHUTTLE_GAIN (prevents suppressing checkPatrols when no forward hub exists).
    ai, live = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    ad, min_d, max_d = (fb.reg(cx.t('f64')) for _ in range(3))
    fhub = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ai, src=b.const('i32', 0))
    fb.op('Mov', dst=live, src=b.const('i32', 0))
    fb.op('Mov', dst=min_d, src=b.const('f64', 1 << 30))
    fb.op('Mov', dst=max_d, src=b.const('f64', 0))
    fb.op('Null', dst=fhub)
    b.loop_head('p0s_al')
    fb.op('JSGte', a=ai, b=b.field(afs, 'length'), offset='p0s_ad')
    afraw = b.call('hl.types.ArrayObj.getDyn', afs, ai)
    fb.op('Incr', dst=ai)
    afe = b.as_a(afraw, 'ent.Entity', 'p0s_al')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', afe), offset='p0s_al')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', afe), b=fac, offset='p0s_al')
    afs_ = b.as_a(afe, 'ent.Structure', 'p0s_al')
    fb.op('JSLte', a=b.call('ent.Structure.getAirfieldRange', afs_), b=b.const('f64', 0), offset='p0s_al')
    fb.op('Incr', dst=live)
    fb.op('Mov', dst=ad, src=b.call('ent.Entity.getDistTo', afe, be))
    fb.op('JSLte', a=ad, b=max_d, offset='p0s_amx')
    fb.op('Mov', dst=max_d, src=ad)
    fb.label('p0s_amx')
    fb.op('JSGte', a=ad, b=min_d, offset='p0s_al')
    fb.op('Mov', dst=min_d, src=ad)
    fb.op('Mov', dst=fhub, src=afe)
    fb.op('JAlways', offset='p0s_al')
    fb.label('p0s_ad')
    fb.op('JSLt', a=live, b=b.const('i32', 2), offset='p0s_d')
    fb.op('JNull', reg=fhub, offset='p0s_d')
    fb.op('Sub', dst=ad, a=max_d, b=min_d)
    fb.op('JSLte', a=ad, b=b.const('f64', FF_SHUTTLE_GAIN), offset='p0s_d')
    can_sh = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=can_sh, value=False)
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', SHUTTLE_SOLARI), offset='p0s_cs')
    fb.op('Bool', dst=can_sh, value=True)
    fb.label('p0s_cs')
    p0m = _global_map(fb, b, cx, P0_STAGE_MAP)
    hub_fn = _get_ff_hub(cx, helpers, new_ids)
    af_fn = _get_af_step(cx, helpers, [arg_types[0], cx.t('ent.Army'), cx.t('ent.Entity'), arg_types[5], arg_types[6]], new_ids)
    k = fb.reg(cx.t('i32'))
    ok, st_r = fb.reg(cx.t('bool')), fb.reg(cx.t('i32'))
    xe, hub = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    x = _army_loop(fb, b, my, mlen, k, 'p0s_l', 'p0s_d')
    fb.op('JNotNull', reg=b.field(x, 'harvestComponent'), offset='p0s_l')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', x), offset='p0s_l')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', x), offset='p0s_l')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', x), offset='p0s_l')
    fb.op('Mov', dst=xe, src=x)
    # Already stationed near forward hub: keep `p0stg` fresh (even during brief Solari dips or heal) so vanilla
    # `checkPatrols` never shuttles forward-staged armies back East to Base #1.
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', xe, fhub), b=b.const('f64', P0_STAGE_NEAR), offset='p0s_sh')
    b.call('haxe.ds.ObjectMap.set', p0m, fb.dyn(x), fb.dyn(t))
    fb.op('JAlways', offset='p0s_l')
    fb.label('p0s_sh')
    fb.op('JFalse', cond=can_sh, offset='p0s_l')
    fb.op('Call2', dst=ok, fun=free, arg0=x, arg1=orders)
    fb.op('JFalse', cond=ok, offset='p0s_l')
    _refill_gate(fb, b, cx, x, 'p0s_l', 'p0s_rg')
    _skip_striking(fb, b, cx, helpers, x, 'p0s_l')
    fb.op('Call1', dst=ok, fun=helpers['occhold'], arg0=x)
    fb.op('JTrue', cond=ok, offset='p0s_l')
    fb.op('CallN', dst=hub, fun=hub_fn, args=[fac, xe, be, b.const('f64', FF_SHUTTLE_GAIN)])
    fb.op('JNull', reg=hub, offset='p0s_l')
    fb.op('CallN', dst=st_r, fun=af_fn, args=[fac, x, hub, orders, ctrl])
    fb.op('JSLte', a=st_r, b=b.const('i32', 0), offset='p0s_l')
    b.call('haxe.ds.ObjectMap.set', p0m, fb.dyn(x), fb.dyn(t))
    fb.op('JNotEq', a=st_r, b=b.const('i32', 2), offset='p0s_l')
    _emit_issue_patrol(fb, b, cx, helpers, add, at, x, hub, orders, ctrl, 'p0s_l')
    fb.op('JAlways', offset='p0s_l')
    fb.label('p0s_d')
    fb.op('Ret', ret=void)
    return fb.build()


def _p0_shuttle_sweep(fb, cx, helpers, add, at, free, fac, stg, be, my, mlen, orders, ctrl, lo, cpm, vs2, *, new_ids=None, void=None):
    """Call `_emit_p0_shuttle` (cached in `helpers`) from Phase-0 `att` exit in `muster.py` (0 extra regs)."""
    if 'eta' not in helpers:
        return
    args = [fac, stg, be, my, mlen, orders, ctrl, lo, cpm, vs2]
    key = ('_p0_shuttle', tuple(fb.regs[r] for r in args))
    fid = helpers.get(key)
    if fid is None:
        fid = _emit_p0_shuttle(cx, helpers, add, at, free, [fb.regs[r] for r in args], new_ids)
        helpers[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    dst = fb.reg(cx.t('void')) if void is None else void
    fb.op('CallN', dst=dst, fun=fid, args=args)


def _foot_drop_credit(fb, b, cx, fac, tgt, yes, army=None):
    """Jump to `yes` when a free Supply Drop (`DROP_FREE`, fresh within `SD_FRESH`) or an active drop on `tgt`'s zone
    (`DROP_ZONES`) covers the militia fight at `tgt`; falls through otherwise (and for mechanical armies)."""
    u = _uid('fdc')
    if army is not None:
        fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', army), offset=u + 'n')
    t, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _safe_time(fb, b, cx, t, u + 'n')
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_FREE), fb.dyn(fac))
    fb.op('JNull', reg=v, offset=u + 'z')
    fb.op('SafeCast', dst=q, src=v)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLte', a=q, b=b.const('f64', SD_FRESH), offset=yes)
    fb.label(u + 'z')
    z = b.call('ent.Entity.get_zone', tgt)
    fb.op('JNull', reg=z, offset=u + 'n')
    zv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, bks.DROP_ZONES, fac), fb.dyn(z))
    fb.op('JNull', reg=zv, offset=u + 'n')
    fb.op('SafeCast', dst=q, src=zv)
    fb.op('JSGt', a=q, b=t, offset=yes)
    fb.label(u + 'n')


def _emit_village_leg(cx, helpers, from_land, has_army, has_walker, new_ids=None):
    """Standalone HL helper for `_village_leg` (non-`build_*`, saves ~6 inline copies / ~3.5 KB of stack frame in
    `build_bk_campaign`). Args: `(fac, x, tgt, sup[, army][, walker]) -> bool` (True = pass, False = short)."""
    arg_t = [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('f64')]
    if has_army:
        arg_t.append(cx.t('ent.Army'))
    if has_walker:
        arg_t.append(cx.t('bool'))
    fb = FB(cx, arg_t, cx.t('bool'))
    b = B(fb)
    fac, x, tgt, sup = 0, 1, 2, 3
    idx = 4
    army = idx if has_army else None
    if has_army:
        idx += 1
    walker = idx if has_walker else None
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    leg, lnd, flr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    if from_land:
        stx = fb.reg(cx.t('ent.Entity'))
        nearest_nodrain_struct(fb, b, cx, fac, tgt, x, stx)
        src = stx
    else:
        src = x
    fb.op('Call3', dst=leg, fun=helpers['rlen'], arg0=src, arg1=tgt, arg2=b.const('f64', 0))
    fb.op('Call2', dst=lnd, fun=helpers['ndland'], arg0=fac, arg1=src)
    fw, bk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=fw, src=leg)
    fb.op('Mov', dst=bk, src=lnd)
    fb.op('JSGt', a=lnd, b=b.const('f64', BC_STAGE_AT), offset='vl_l')
    fb.op('Call2', dst=lnd, fun=helpers['ndland'], arg0=fac, arg1=tgt)
    fb.op('Add', dst=flr, a=lnd, b=b.const('f64', BC_STAGE_AT))
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', src, tgt), b=flr, offset='vl_l')
    fb.op('Mul', dst=lnd, a=lnd, b=_detour(fb, b, cx, src, tgt, leg))
    fb.op('JSLte', a=leg, b=lnd, offset='vl_l')
    fb.op('Mov', dst=leg, src=lnd)
    fb.label('vl_l')
    leg_d = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=leg_d, src=leg)
    fb.op('Mul', dst=leg, a=leg, b=_ratio(fb, b, SUP_U))
    fb.op('Sub', dst=leg, a=sup, b=leg)
    fb.op('Mov', dst=flr, src=_ratio(fb, b, BC_VIL_ARR))
    _foot_drop_credit(fb, b, cx, fac, tgt, 'vl_dc', army=army)
    # When Army-First baiting (`bcsbt[fac]`) is active, credit campaign Supply Drop (`_drop_credit` + `SD_DROP_BONUS`)
    # matching `_arrive_gate` so ms=110 doesn't lock out a ~243u bait march when our faction holds a Supply Drop.
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsbt'), fb.dyn(fac)), offset='vl_nd')
    if army is not None:
        fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', army), offset='vl_nd')
    _drop_credit(fb, b, cx, fac, tgt, 'vl_sb', prep=from_land)
    fb.op('JAlways', offset='vl_nd')
    fb.label('vl_dc')
    fb.op('Mov', dst=flr, src=_ratio(fb, b, SUP_RESERVE))
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsbt'), fb.dyn(fac)), offset='vl_nd')
    fb.label('vl_sb')
    fb.op('Mov', dst=flr, src=_ratio(fb, b, SUP_RESERVE))
    fb.op('JSGt', a=leg_d, b=b.const('f64', BC_DROP_MAX_LB), offset='vl_nd')
    fb.op('Add', dst=leg, a=leg, b=b.const('f64', SD_DROP_BONUS))
    fb.label('vl_nd')
    fb.op('JSGte', a=leg, b=flr, offset='vl_ok')
    if not from_land and 'eta' in helpers:
        vs_fid = helpers.get('_vleg_sh')
        if vs_fid is None:
            vs_fid = _emit_vleg_shuttle(cx, helpers, _get_ff_hub(cx, helpers, new_ids))
            helpers['_vleg_sh'] = vs_fid
        if new_ids is not None:
            new_ids.add(vs_fid)
        vs_ok = fb.reg(cx.t('bool'))
        fb.op('CallN', dst=vs_ok, fun=vs_fid, args=[fac, src, tgt, sup, flr])
        fb.op('JTrue', cond=vs_ok, offset='vl_ok')
    if walker is None:
        fb.op('JAlways', offset='vl_end')
    else:
        fb.op('JFalse', cond=walker, offset='vl_end')
        fb.op('JSLte', a=bk, b=b.const('f64', BC_STAGE_AT), offset='vl_end')
        fb.op('JSGt', a=fw, b=bk, offset='vl_end')
    fb.label('vl_ok')
    fb.op('Bool', dst=res, value=True)
    fb.label('vl_end')
    fb.op('Ret', ret=res)
    return fb.build()


def _village_leg(fb, b, cx, helpers, fac, x, tgt, sup, short, walker=None, *, from_land=False, army=None, new_ids=None, tmp=None):
    """Jump to `short` when the walk of `x` (Entity: army, or staging structure for the pick) to village `tgt` leaves it
    under its arrival floor (`BC_VIL_ARR`, or `SUP_RESERVE` with `_foot_drop_credit`) of supply `sup` (f64); falls through
    otherwise. Emitted via cached standalone HL helper `_emit_village_leg` (0 extra regs in caller when `tmp` is passed)."""
    key = ('_vleg_fn', bool(from_land), army is not None, walker is not None)
    fid = helpers.get(key)
    if fid is None:
        fid = _emit_village_leg(cx, helpers, bool(from_land), army is not None, walker is not None, new_ids=new_ids)
        helpers[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    args = [fac, x, tgt, sup]
    if army is not None:
        args.append(army)
    if walker is not None:
        args.append(walker)
    r = fb.reg(cx.t('bool')) if tmp is None else tmp
    if len(args) == 4:
        fb.op('Call4', dst=r, fun=fid, arg0=args[0], arg1=args[1], arg2=args[2], arg3=args[3])
    else:
        fb.op('CallN', dst=r, fun=fid, args=args)
    fb.op('JFalse', cond=r, offset=short)


def _emit_footgo_sup_guard(cx):
    """Standalone HL helper: `(fac, x, ffv) -> bool`, True when `x` should be skipped from hostile-zone `footgo` on
    `ffv` due to `supplyRatio < FF_GO_SUP_MIN` (0.55)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    fac, x, ffv = 0, 1, 2
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=x, offset='end')
    fb.op('JNull', reg=ffv, offset='end')
    ocs = b.field(x, 'occupiedStructure')
    fb.op('JNull', reg=ocs, offset='chk_z')
    oce = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=oce, src=ocs)
    fb.op('JEq', a=oce, b=ffv, offset='end')
    fb.label('chk_z')
    vz = b.call('ent.Entity.get_zone', ffv)
    fb.op('JNull', reg=vz, offset='chk_s')
    _nodrain_zone(fb, b, cx, fac, vz, 'chk_s')
    fb.op('JAlways', offset='end')
    fb.label('chk_s')
    q = _supply_share(fb, b, cx, x, 'end')
    fb.op('JSGte', a=q, b=_ratio(fb, b, FF_GO_SUP_MIN), offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def footgo_sup_guard(fb, b, cx, fac, x, ffv, ffgo, skip, *, helpers=None, new_ids=None, tmp=None):
    """Jump to `skip` when dispatching `x` into a hostile-zone `footgo` attack on `ffv` with `supplyRatio < FF_GO_SUP_MIN`
    (0.55). Delegates to cached standalone HL helper `_emit_footgo_sup_guard` (0 regs in caller when `tmp` is passed)."""
    u = _uid('fgs')
    fb.op('JNull', reg=ffv, offset=u + 'ok')
    if ffgo is not None:
        fb.op('JFalse', cond=ffgo, offset=u + 'ok')
    if helpers is not None:
        fid = helpers.get('_fg_sup')
        if fid is None:
            fid = _emit_footgo_sup_guard(cx)
            helpers['_fg_sup'] = fid
    else:
        fid = cx.__dict__.get('_fg_sup_fid')
        if fid is None:
            fid = _emit_footgo_sup_guard(cx)
            cx.__dict__['_fg_sup_fid'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    r = fb.reg(cx.t('bool')) if tmp is None else tmp
    fb.op('Call3', dst=r, fun=fid, arg0=fac, arg1=x, arg2=ffv)
    fb.op('JTrue', cond=r, offset=skip)
    fb.label(u + 'ok')
