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
from rules.commands import _if_rejected, _patrol_precheck, _patrol_to
from rules.bkcamp.capkeep import nearest_nodrain_struct, owned_member, siege_ours
from rules.bkcamp.footdiag import emit_pack_decision
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.hegfinish import ANNEX_DAYS, OCCUPY_DAYS
from rules.supply import sdrop_active
from rules.travel import RLEN_HOPS
from rules.vheg import heg_emerg_tier, vic_emerg_tier
from rules.world import _is_assassin

BC_VIL_ARR = 30 * SUP_DRAIN_S + SUP_RESERVE  # supply an army must still hold on reaching a village it will besiege: ~30 s of drain (the
                                             # militia fight until the occupation range is entered, where the drain stops: `isInHostileZone` false in `isInOccupationRange`)
                                             # + the reserve (50 + 17 = 67). Not BC_DEP_SUP x max: that share is for the base fight, with no drain stop
BC_VIL_ARR_NEUT = 15 * SUP_DRAIN_S + SUP_RESERVE  # neutral stepping-stone arrival floor (~15s militia fight + reserve = 41.67)
BC_VIL_ARR_K = 0.35      # low-Water cap on arrival floor as a share of max supply (at ms = 80 -> 28.0; neutral capped at 41.67)
BC_VIL_EMERG_D = 15.0    # days: enemy victory ETA on any enabled route (REAL_ETA / CH_FINISH) that relaxes floor to SUP_RESERVE
BC_VIL_EMERG_DRY = 10.0  # bounded dry-walk margin (+10 supply = <= 20% HP loss, >= 80% arrival HP) in from_land emergency
FF_EMERG_K = 1.15        # Victory/Hegemony Emergency Tier 1 foothold/stepping-stone power multiplier (down from 1.50)
FF_DESP_K = 0.85         # Victory/Hegemony Emergency Tier 2 foothold/stepping-stone power multiplier (down from 1.50)
FF_SHUTTLE_GAIN = 120.0  # forward airfield/Main Base hub must save at least this much distance to target over walking
FF_GO_SUP_MIN = 0.55     # minimum supply ratio to dispatch a unit into a hostile-zone `footgo` attack
FF_TRICKLE_IN = 60.0     # armies already within this of a contested foothold stay in the fight (not pulled back)
FF_TRICKLE_RV_K = 1.2    # coherent stack multiplier over local threat required to override an active `rvlatch`
FF_TRICKLE_GP_MAX = 240.0  # BC_FF_GATHER_D (180) + 60: beyond this, ff_gather_point fell back to a distant home village
BC_BAIT_MAX_LB = 280.0   # max off-land leg `leg_d` eligible for Supply Drop reach credit (blocks >280u deep marches)
DEN_CHOAM_ETA = 60.0     # days floor for DEN_SAVE_FRAC when leader threat route is CHOAM (held at 0-4d by block buys)
DEN_FALLBACK_AU = 150.0  # fallback Authority reserve when nc == 0 transiently with supply-blocked candidates (`nl > 0`)
OL_BFS_MAX = 64          # safety cap on contiguous `_nodrain_zone` BFS queue pops in `_emit_offland_rlen`
P0_STAGE_MAP = 'p0stg'   # army -> State.time when Phase-0 forward shuttle staged/kept it at hub (blocks checkPatrols only)
P0_STAGE_TTL = 45.0      # s: fresh window during which checkPatrols leaves Phase-0 forward-staged armies at hub
P0_STAGE_NEAR = 180.0    # u: armies already within this of forward hub during Phase-0 staging refresh p0stg


def foothold_supply(fb, b, cx, helpers, fac, my, mlen, ffms, ffdrop, zero):
    # Keep the best unaided supply and the best eligible Supply Drop recipient separate.
    ffmj = fb.reg(cx.t('i32'))
    ffma = _army_loop(fb, b, my, mlen, ffmj, 'ffm', 'ffmd')
    fb.op('JNotNull', reg=b.field(ffma, 'harvestComponent'), offset='ffm')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', ffma), offset='ffm')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', ffma), offset='ffm')
    _is_assassin(fb, b, cx, ffma, 'ffm')
    max_sup = b.call('ent.Army.get_maxSupply', ffma)
    fb.op('JSGte', a=ffms, b=max_sup, offset='ffm_drop')
    fb.op('Mov', dst=ffms, src=max_sup)
    fb.label('ffm_drop')
    fb.op('JSGte', a=ffdrop, b=max_sup, offset='ffm')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', ffma), offset='ffm')
    fb.op('Mov', dst=ffdrop, src=max_sup)
    fb.op('JAlways', offset='ffm')
    fb.label('ffmd')
    # One inventory and price check per scan, shared by every candidate.
    ffcan = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ffcan, value=False)
    fb.op('JSLte', a=ffdrop, b=zero, offset='ffm_budget')
    fb.op('Call2', dst=ffcan, fun=helpers['drop_budget'], arg0=fac, arg1=ffcan)
    fb.label('ffm_budget')
    return ffcan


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


def _emit_offland_rlen(cx, helpers):
    """Standalone HL helper: `(fac, src, tgt, full_leg) -> f64`. Computes the true off-land supply-draining route
    distance from `src` to `tgt` along `aimod_route` (summing only legs where either endpoint zone is not a
    `_nodrain_zone`), and when `src` stands on a `_nodrain_zone` contiguously connected via `_nodrain_zone` neighbors
    to `fac`'s nearest living non-covert no-drain structure (`anch`) to `tgt`, caps the result at `rlen(anch, tgt, 0)`.
    Disconnected Base #1 islands (Match #36) fail the contiguous BFS and still pay the full off-land distance."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('f64')], cx.t('f64'))
    b = B(fb)
    fac, src, tgt, full_leg = 0, 1, 2, 3
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=full_leg)
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=src, offset='end')
    fb.op('JNull', reg=tgt, offset='end')
    cur = fb.reg(cx.t('ent.Zone'))
    tz = fb.reg(cx.t('ent.Zone'))
    hop = fb.reg(cx.t('ent.Zone'))
    fb.op('Mov', dst=cur, src=b.call('ent.Entity.get_zone', src))
    fb.op('JNull', reg=cur, offset='end')
    fb.op('Mov', dst=tz, src=b.call('ent.Entity.get_zone', tgt))
    fb.op('JNull', reg=tz, offset='end')
    cur_nd = fb.reg(cx.t('bool'))
    hop_nd = fb.reg(cx.t('bool'))
    src_nd = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=cur_nd, value=False)
    _nodrain_zone(fb, b, cx, fac, cur, 'ol_s0')
    fb.op('Bool', dst=cur_nd, value=True)
    fb.label('ol_s0')
    fb.op('Mov', dst=src_nd, src=cur_nd)
    run, px, py, dx, dy = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=px, src=b.field(src, 'posx'))
    fb.op('Mov', dst=py, src=b.field(src, 'posy'))
    fb.op('Mov', dst=run, src=b.const('f64', 0))
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('ol_h')
    fb.op('JSGte', a=k, b=b.const('i32', RLEN_HOPS), offset='ol_fin')
    fb.op('Incr', dst=k)
    fb.op('JEq', a=cur, b=tz, offset='ol_fin')
    fb.op('Call2', dst=hop, fun=helpers['route'], arg0=cur, arg1=tz)
    fb.op('JNull', reg=hop, offset='ol_bfs')
    fb.op('JEq', a=hop, b=tz, offset='ol_fin')
    hc = b.call('ent.Zone.getCenter', hop)
    fb.op('JNull', reg=hc, offset='ol_bfs')
    fb.op('Bool', dst=hop_nd, value=False)
    _nodrain_zone(fb, b, cx, fac, hop, 'ol_h0')
    fb.op('Bool', dst=hop_nd, value=True)
    fb.label('ol_h0')
    fb.op('JFalse', cond=cur_nd, offset='ol_add')
    fb.op('JTrue', cond=hop_nd, offset='ol_adv')
    fb.label('ol_add')
    fb.op('Sub', dst=dx, a=b.field(hc, 'x'), b=px)
    fb.op('Sub', dst=dy, a=b.field(hc, 'y'), b=py)
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('Add', dst=run, a=run, b=b.call('hxd.$Math.sqrt', dx))
    fb.label('ol_adv')
    fb.op('Mov', dst=px, src=b.field(hc, 'x'))
    fb.op('Mov', dst=py, src=b.field(hc, 'y'))
    fb.op('Mov', dst=cur, src=hop)
    fb.op('Mov', dst=cur_nd, src=hop_nd)
    fb.op('JAlways', offset='ol_h')
    fb.label('ol_fin')
    fb.op('Bool', dst=hop_nd, value=False)
    _nodrain_zone(fb, b, cx, fac, tz, 'ol_t0')
    fb.op('Bool', dst=hop_nd, value=True)
    fb.label('ol_t0')
    fb.op('JFalse', cond=cur_nd, offset='ol_fadd')
    fb.op('JTrue', cond=hop_nd, offset='ol_fcap')
    fb.label('ol_fadd')
    fb.op('Sub', dst=dx, a=b.field(tgt, 'posx'), b=px)
    fb.op('Sub', dst=dy, a=b.field(tgt, 'posy'), b=py)
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('Add', dst=run, a=run, b=b.call('hxd.$Math.sqrt', dx))
    fb.label('ol_fcap')
    fb.op('JSGte', a=run, b=res, offset='ol_bfs')
    fb.op('Mov', dst=res, src=run)
    # Contiguous no-drain territory BFS: if `src` is on a `_nodrain_zone` connected via `_nodrain_zone` neighbors to
    # `fac`'s nearest living non-covert no-drain structure (`anch`) to `tgt`, cap off-land leg at `rlen(anch, tgt, 0)`.
    fb.label('ol_bfs')
    fb.op('JFalse', cond=src_nd, offset='end')
    structs = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset='end')
    sn = b.field(structs, 'length')
    si, i0 = fb.reg(cx.t('i32')), b.const('i32', 0)
    fb.op('Mov', dst=si, src=i0)
    ick, uwk = fb.dyn(fb.string('InfiltrationCell')), fb.dyn(fb.string('UWHeadquarters'))
    anch, se = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=anch)
    bd, sd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bd, src=b.const('f64', 1 << 30))
    b.loop_head('ol_sl')
    fb.op('JSGte', a=si, b=sn, offset='ol_sd')
    st_s = b.cast(b.call('hl.types.ArrayObj.getDyn', structs, si), 'ent.Structure')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=st_s, offset='ol_sl')
    sk = b.field(st_s, 'kind')
    fb.op('JNull', reg=sk, offset='ol_snk')
    fb.op('JEq', a=b.call('String.__compare', sk, ick), b=i0, offset='ol_sl')
    fb.op('JEq', a=b.call('String.__compare', sk, uwk), b=i0, offset='ol_sl')
    fb.label('ol_snk')
    fb.op('Mov', dst=se, src=st_s)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='ol_sl')
    sz = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=sz, offset='ol_sl')
    _nodrain_zone(fb, b, cx, fac, sz, 'ol_sl')
    fb.op('Mov', dst=sd, src=b.call('ent.Entity.getDistTo', se, tgt))
    fb.op('JSGte', a=sd, b=bd, offset='ol_sl')
    fb.op('Mov', dst=bd, src=sd)
    fb.op('Mov', dst=anch, src=se)
    fb.op('JAlways', offset='ol_sl')
    fb.label('ol_sd')
    fb.op('JNull', reg=anch, offset='end')
    az = b.call('ent.Entity.get_zone', anch)
    fb.op('JNull', reg=az, offset='end')
    sz0 = b.call('ent.Entity.get_zone', src)
    fb.op('JNull', reg=sz0, offset='end')
    fb.op('JEq', a=sz0, b=az, offset='ol_conn')
    v_void = fb.reg(cx.t('void'))
    seen = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('New', dst=seen)
    fb.op('Call1', dst=v_void, fun=cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value, arg0=seen)
    q = _new_array(fb, b, cx)
    b.call('hl.types.ArrayObj.push', q, fb.dyn(sz0))
    b.call('haxe.ds.ObjectMap.set', seen, fb.dyn(sz0), fb.dyn(sz0))
    qi, ni = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    qz, nb = fb.reg(cx.t('ent.Zone')), fb.reg(cx.t('ent.Zone'))
    fb.op('Mov', dst=qi, src=i0)
    b.loop_head('ol_bq')
    fb.op('JSGte', a=qi, b=b.const('i32', OL_BFS_MAX), offset='end')
    fb.op('JSGte', a=qi, b=b.field(q, 'length'), offset='end')
    fb.op('Mov', dst=qz, src=b.cast(b.call('hl.types.ArrayObj.getDyn', q, qi), 'ent.Zone'))
    fb.op('Incr', dst=qi)
    fb.op('JNull', reg=qz, offset='ol_bq')
    nbs = b.field(qz, 'neighbors')
    fb.op('JNull', reg=nbs, offset='ol_bq')
    fb.op('Mov', dst=ni, src=i0)
    b.loop_head('ol_bn')
    fb.op('JSGte', a=ni, b=b.field(nbs, 'length'), offset='ol_bq')
    fb.op('Mov', dst=nb, src=b.cast(b.call('hl.types.ArrayObj.getDyn', nbs, ni), 'ent.Zone'))
    fb.op('Incr', dst=ni)
    fb.op('JNull', reg=nb, offset='ol_bn')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', seen, fb.dyn(nb)), offset='ol_bn')
    _nodrain_zone(fb, b, cx, fac, nb, 'ol_bn')
    fb.op('JEq', a=nb, b=az, offset='ol_conn')
    b.call('haxe.ds.ObjectMap.set', seen, fb.dyn(nb), fb.dyn(qz))
    b.call('hl.types.ArrayObj.push', q, fb.dyn(nb))
    fb.op('JAlways', offset='ol_bn')
    fb.label('ol_conn')
    aleg = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=aleg, fun=helpers['rlen'], arg0=anch, arg1=tgt, arg2=b.const('f64', 0))
    fb.op('JSGte', a=aleg, b=res, offset='end')
    fb.op('Mov', dst=res, src=aleg)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def _get_offland_rlen(cx, helpers, new_ids=None):
    fid = helpers.get('_vleg_ol')
    if fid is None:
        fid = _emit_offland_rlen(cx, helpers)
        helpers['_vleg_ol'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_vleg_shuttle(cx, helpers, hub_fn, new_ids=None):
    """Standalone HL helper: `(fac, src, tgt, sup, flr) -> bool`. True when `src` can shuttle to a forward owned
    airfield `hub` (`_emit_ff_hub`) and still walk `hub -> tgt` with at least `flr` supply left."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('f64'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    fac, src, tgt, sup, flr = range(5)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    hub = fb.reg(cx.t('ent.Entity'))
    # Dispatch always walks inside direct siege range. A flight cannot cover this leg.
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', src, tgt), b=b.const('f64', BC_DR_AT), offset='vs_d')
    fb.op('CallN', dst=hub, fun=hub_fn, args=[fac, src, tgt, b.const('f64', FF_SHUTTLE_GAIN)])
    fb.op('JNull', reg=hub, offset='vs_d')
    leg = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=leg, fun=helpers['rlen'], arg0=hub, arg1=tgt, arg2=b.const('f64', 0))
    if 'route' in helpers:
        ol_fn = _get_offland_rlen(cx, helpers, new_ids)
        fb.op('Call4', dst=leg, fun=ol_fn, arg0=fac, arg1=hub, arg2=tgt, arg3=leg)
    else:
        lnd, sdl = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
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


def _emit_issue_patrol(fb, b, cx, helpers, a, hub, orders, ctrl, done, rejected):
    """Keep the live Patrol or try to replace a stale one. Failed flights must leave walking available."""
    u = _uid('isp')
    _throttle(fb, b, cx, 'bcpat', a, BC_MOVE_T, rejected)
    pold = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('Null', dst=pold)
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
    fb.op('Mov', dst=pold, src=po)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'no')
    aio = b.field(ctrl, 'aiOrders')
    fb.op('JNull', reg=aio, offset=rejected)
    _patrol_precheck(fb, b, cx, aio, a, hub, rejected, check_siege=True, check_slot=True)
    fb.op('JNull', reg=pold, offset=u + 'go')
    _take_army(fb, b, cx, pold, a)
    fb.label(u + 'go')
    _patrol_to(fb, b, cx, helpers, aio, a, hub, rejected, prechecked=True)


def _get_af_step(cx, helpers, arg_types, new_ids=None):
    key = ('_af_step', tuple(arg_types))
    fid = helpers.get(key)
    if fid is None:
        fid = _emit_airfield_step(cx, helpers, arg_types)
        helpers[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_ff_shuttle(cx, helpers, arg_types, new_ids=None):
    """True while taking a forward shuttle or waiting for one because the ground route is too costly."""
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
    fb.op('JEq', a=st_r, b=b.const('i32', 1), offset='ffs_ok')
    fb.op('JEq', a=st_r, b=b.const('i32', 0), offset='ffs_walk')
    _emit_issue_patrol(fb, b, cx, helpers, a, hub, orders, ctrl, 'ffs_ok', 'ffs_walk')
    fb.op('JAlways', offset='ffs_ok')
    fb.label('ffs_walk')
    # The original reach check may have relied on this flight. Reprice the walk from the army itself.
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', a), b=b.const('f64', 0), offset='ffs_d')
    _village_leg(fb, b, cx, helpers, fac, ae, tgt, b.call('ent.Army.get_supply', a), 'ffs_ok',
                 army=a, allow_shuttle=False, new_ids=new_ids)
    fb.op('JAlways', offset='ffs_d')
    fb.label('ffs_ok')
    fb.op('Bool', dst=ret, value=True)
    fb.label('ffs_d')
    fb.op('Ret', ret=ret)
    return fb.build()


def _ff_shuttle_dispatch(fb, b, cx, helpers, fac, x, tgt, mufly, orders, ctrl, done, *, new_ids=None, tmp=None):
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
        fid = _emit_ff_shuttle(cx, helpers, [fb.regs[r] for r in args], new_ids)
        helpers[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    r = fb.reg(cx.t('bool')) if tmp is None else tmp
    fb.op('CallN', dst=r, fun=fid, args=args)
    fb.op('JTrue', cond=r, offset=done)
    fb.label(u)


def _emit_p0_shuttle(cx, helpers, free, arg_types, new_ids=None):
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
    _is_assassin(fb, b, cx, x, 'p0s_l')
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
    fb.op('JNotEq', a=st_r, b=b.const('i32', 2), offset='p0s_mark')
    _emit_issue_patrol(fb, b, cx, helpers, x, hub, orders, ctrl, 'p0s_mark', 'p0s_l')
    fb.label('p0s_mark')
    b.call('haxe.ds.ObjectMap.set', p0m, fb.dyn(x), fb.dyn(t))
    fb.op('JAlways', offset='p0s_l')
    fb.label('p0s_d')
    fb.op('Ret', ret=void)
    return fb.build()


def _p0_shuttle_sweep(fb, cx, helpers, free, fac, stg, be, my, mlen, orders, ctrl, lo, cpm, vs2, *, new_ids=None, void=None):
    """Call `_emit_p0_shuttle` (cached in `helpers`) from Phase-0 `att` exit in `muster.py` (0 extra regs)."""
    if 'eta' not in helpers:
        return
    args = [fac, stg, be, my, mlen, orders, ctrl, lo, cpm, vs2]
    key = ('_p0_shuttle', tuple(fb.regs[r] for r in args))
    fid = helpers.get(key)
    if fid is None:
        fid = _emit_p0_shuttle(cx, helpers, free, [fb.regs[r] for r in args], new_ids)
        helpers[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    dst = fb.reg(cx.t('void')) if void is None else void
    fb.op('CallN', dst=dst, fun=fid, args=args)


def emit_deny_fallback(fb, b, cx, fac, ffdn, ffdn0, ffnl2, zero, ok_lbl, no_lbl):
    """Preserve `DENY` on transient `why=4, nc=0` (e.g. brief Water/supply dip): reuse persisted `FOOT_COST` if
    valid (<= `DEN_AUTH_CAP`), else hold `DEN_FALLBACK_AU` when supply-blocked stepping stones exist (`ffnl2 > 0`)."""
    u = _uid('dnf')
    fc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=fc, src=zero)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.FOOT_COST), fac, u + 'nl', dst=fc)
    fb.op('JSLte', a=fc, b=zero, offset=u + 'nl')
    fb.op('JSGt', a=fc, b=b.const('f64', DEN_AUTH_CAP), offset=u + 'nl')
    fb.op('Mov', dst=ffdn, src=fc)
    fb.op('Mov', dst=ffdn0, src=fc)
    fb.op('JAlways', offset=ok_lbl)
    fb.label(u + 'nl')
    fb.op('JSLte', a=ffnl2, b=zero, offset=no_lbl)
    fb.op('Mov', dst=ffdn, src=b.const('f64', DEN_FALLBACK_AU))
    fb.op('Mov', dst=ffdn0, src=b.const('f64', DEN_FALLBACK_AU))
    fb.op('JAlways', offset=ok_lbl)


def _is_choam_leader(fb, b, cx, ld, yes_lbl):
    """Jump to `yes_lbl` when `ld`'s primary threat route (`bks.ROUTE_NAME[ld]`) is `'choam'`."""
    u = _uid('chl')
    fb.op('JNull', reg=ld, offset=u + 'n')
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_NAME), fb.dyn(ld))
    fb.op('JNull', reg=rv, offset=u + 'n')
    rs = b.cast(rv, 'String')
    fb.op('JNull', reg=rs, offset=u + 'n')
    fb.op('JEq', a=b.call('String.__compare', rs, fb.dyn(fb.string('choam'))), b=b.const('i32', 0), offset=yes_lbl)
    fb.label(u + 'n')


def emit_deny_eta_guard(fb, b, cx, ld, ffv, dnd, no_lbl):
    """Do not drop `DENY` for `eta < DEN_MIN_D` when `ld` is a CHOAM leader (whose ETA sits at 0-4d while `block`
    buys hold them off; floors `dnd` at `DEN_CHOAM_ETA` for `DEN_SAVE_FRAC`) or when `footcap` already committed
    to `ffv` (locks `DENY` immediately on commit)."""
    u = _uid('deg')
    _is_choam_leader(fb, b, cx, ld, u + 'ch')
    fb.op('JNotNull', reg=ffv, offset=u + 'fv')
    fb.op('JSLt', a=dnd, b=b.const('f64', DEN_MIN_D), offset=no_lbl)
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'ch')
    fb.op('JSGte', a=dnd, b=b.const('f64', DEN_CHOAM_ETA), offset=u + 'd')
    fb.op('Mov', dst=dnd, src=b.const('f64', DEN_CHOAM_ETA))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'fv')
    fb.op('JSGte', a=dnd, b=b.const('f64', DEN_MIN_D), offset=u + 'd')
    fb.op('Mov', dst=dnd, src=b.const('f64', DEN_MIN_D))
    fb.label(u + 'd')


def emit_chain_eta_guard(fb, b, cx, ld, cre, no_lbl):
    """Do not drop `CHAIN` for `eta < DEN_MIN_D` when `ld` is a CHOAM leader."""
    u = _uid('ceg')
    _is_choam_leader(fb, b, cx, ld, u + 'd')
    fb.op('JSLt', a=cre, b=b.const('f64', DEN_MIN_D), offset=no_lbl)
    fb.label(u + 'd')


def denial_detour_days(fb, b, cx, ld, lo, cpm, vsm):
    """Days left for a stepping stone before occupying a Hegemony leader's village.
    Read once per denial scan, including the level-1 fallback with no shared target.
    Ordinary expansion and base campaigns have their own reasons to take a foothold."""
    u = _uid('vdd')
    days = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=days, src=b.const('f64', bks.ETA_MAX))
    fb.op('JTrue', cond=vsm, offset=u + 'read')
    fb.op('JFalse', cond=lo, offset=u + 'done')
    fb.op('JTrue', cond=cpm, offset=u + 'done')
    fb.label(u + 'read')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.ROUTE_HEG), ld, u + 'done', dst=days)
    fb.op('Sub', dst=days, a=days, b=_ratio(fb, b, OCCUPY_DAYS))
    fb.label(u + 'done')
    return days


def skip_late_detour(fb, b, cx, fac, ld, days, village, owner, t, skip):
    """Even with zero travel, both occupations must fit. Preserve an actual departure,
    not a candidate that only renewed its claim while gathering."""
    u = _uid('vdt')
    fb.op('JSGte', a=days, b=_ratio(fb, b, OCCUPY_DAYS), offset=u + 'done')
    fb.op('JEq', a=owner, b=ld, offset=u + 'done')
    fb.op('JNotNull', reg=owner, offset=u + 'late')
    fb.op('JSGte', a=days, b=_ratio(fb, b, ANNEX_DAYS), offset=u + 'done')
    fb.label(u + 'late')
    age = bks.foot_go_age(fb, b, cx, fac, village, t, skip)
    fb.op('JSGt', a=age, b=b.const('f64', BC_FF_GO_T), offset=skip)
    fb.label(u + 'done')


def emit_foot_idle_active(fb, b, cx, fac, ffv, t, clear_lbl):
    """Jump to `clear_lbl` (removing `FOOT_IDLE`) when committed `ffv` has a fresh `FOOT_GO` launch so a stale
    pre-launch `FOOT_IDLE` stamp cannot let vanilla Annex spend committed foothold Authority mid-march."""
    u = _uid('fia')
    age = bks.foot_go_age(fb, b, cx, fac, ffv, t, u + 'n')
    fb.op('JSLte', a=age, b=b.const('f64', BC_FF_GO_T), offset=clear_lbl)
    fb.label(u + 'n')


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


def _emit_village_leg(cx, helpers, from_land, has_army, has_walker, new_ids=None, *, allow_shuttle=True):
    """Standalone HL helper for `_village_leg` (non-`build_*`, saves ~6 inline copies / ~3.5 KB of stack frame in
    `build_bk_campaign`). Args: `(fac, x, tgt, sup[, drop_ms, drop_ok][, army][, walker]) -> bool`."""
    arg_t = [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('f64')]
    if from_land:
        arg_t.extend((cx.t('f64'), cx.t('bool')))
    if has_army:
        arg_t.append(cx.t('ent.Army'))
    if has_walker:
        arg_t.append(cx.t('bool'))
    fb = FB(cx, arg_t, cx.t('bool'))
    b = B(fb)
    fac, x, tgt, sup = 0, 1, 2, 3
    if from_land:
        drop_ms, drop_ok = 4, 5
    idx = 6 if from_land else 4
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
    if 'route' in helpers:
        ol_fn = _get_offland_rlen(cx, helpers, new_ids)
        fb.op('Call4', dst=leg, fun=ol_fn, arg0=fac, arg1=src, arg2=tgt, arg3=leg)
    else:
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
    # Proportional low-Water cap: flr = max(SUP_RESERVE, min(flr_base, BC_VIL_ARR_K * ms)), where flr_base is
    # BC_VIL_ARR_NEUT (41.67) for neutral stepping stones (militia clears in ~10-15s) and BC_VIL_ARR (66.67) otherwise.
    he_o = b.call('ent.Entity.get_owner', tgt)
    fb.op('Mov', dst=flr, src=_ratio(fb, b, BC_VIL_ARR))
    fb.op('JNotNull', reg=he_o, offset='vl_own')
    fb.op('Mov', dst=flr, src=_ratio(fb, b, BC_VIL_ARR_NEUT))
    fb.label('vl_own')
    flr_c = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=flr_c, src=sup)
    if army is not None:
        ms_a = b.call('ent.Army.get_maxSupply', army)
        fb.op('JSLte', a=ms_a, b=b.const('f64', 0), offset='vl_ms')
        fb.op('Mov', dst=flr_c, src=ms_a)
        fb.label('vl_ms')
    fb.op('Mul', dst=flr_c, a=flr_c, b=_ratio(fb, b, BC_VIL_ARR_K))
    fb.op('JSLte', a=flr_c, b=_ratio(fb, b, SUP_RESERVE), offset='vl_fls')
    fb.op('JSGte', a=flr_c, b=flr, offset='vl_fld')
    fb.op('Mov', dst=flr, src=flr_c)
    fb.op('JAlways', offset='vl_fld')
    fb.label('vl_fls')
    fb.op('Mov', dst=flr, src=_ratio(fb, b, SUP_RESERVE))
    fb.label('vl_fld')
    # Victory Emergency relaxation: lower arrival floor to SUP_RESERVE (16.67) — and in `from_land=True`, credit a
    # bounded dry-walk margin (+BC_VIL_EMERG_DRY = +10 supply, <= 20% HP loss) — when the target's owner (or V_TGT[fac]
    # for neutral stepping stones) is in Hegemony Emergency Tier 2 (>= 28k Heg / <= 10d) OR within BC_VIL_EMERG_D (15d)
    # of winning on ANY enabled route (REAL_ETA <= 15d, or CH_FINISH <= 15d when CHOAM victory is enabled).
    he_f = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=he_f, src=he_o)
    fb.op('JNotNull', reg=he_f, offset='vl_hef')
    he_tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=he_tv, offset='vl_nhe')
    fb.op('SafeCast', dst=he_f, src=he_tv)
    fb.op('JNull', reg=he_f, offset='vl_nhe')
    fb.label('vl_hef')
    he_st = _state(fb, b, cx)
    he_t = fb.reg(cx.t('i32'))
    heg_emerg_tier(fb, cx, helpers, he_st, fac, he_f, he_t, new_ids=new_ids)
    fb.op('JSGte', a=he_t, b=b.const('i32', 2), offset='vl_emg')
    fb.op('JNull', reg=he_st, offset='vl_nhe')
    fb.op('JEq', a=fac, b=he_f, offset='vl_nhe')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', he_f), offset='vl_nhe')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', he_st, fac, he_f), offset='vl_nhe')
    he_od = fb.dyn(he_f)
    he_eta = fb.reg(cx.t('f64'))
    f_ed, f_z0 = b.const('f64', float(BC_VIL_EMERG_D)), b.const('f64', 0)
    he_rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), he_od)
    fb.op('JNull', reg=he_rv, offset='vl_chc')
    fb.op('SafeCast', dst=he_eta, src=he_rv)
    fb.op('JSLt', a=he_eta, b=f_z0, offset='vl_chc')
    fb.op('JSLte', a=he_eta, b=f_ed, offset='vl_emg')
    fb.label('vl_chc')
    he_rm = fb.reg(cx.t('i32'))
    he_rr = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), fb.dyn(he_st))
    fb.op('JNull', reg=he_rr, offset='vl_ron')
    fb.op('SafeCast', dst=he_rm, src=he_rr)
    fb.op('And', dst=he_rm, a=he_rm, b=b.const('i32', 2))
    fb.op('JEq', a=he_rm, b=b.const('i32', 0), offset='vl_nhe')
    fb.op('JAlways', offset='vl_chf')
    fb.label('vl_ron')
    he_ro = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_ON), fb.dyn(he_st))
    fb.op('JNull', reg=he_ro, offset='vl_chf')
    fb.op('SafeCast', dst=he_rm, src=he_ro)
    fb.op('And', dst=he_rm, a=he_rm, b=b.const('i32', 2))
    fb.op('JEq', a=he_rm, b=b.const('i32', 0), offset='vl_nhe')
    fb.label('vl_chf')
    he_cv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CH_FINISH), he_od)
    fb.op('JNull', reg=he_cv, offset='vl_nhe')
    fb.op('SafeCast', dst=he_eta, src=he_cv)
    fb.op('JSLt', a=he_eta, b=f_z0, offset='vl_nhe')
    fb.op('JSGt', a=he_eta, b=f_ed, offset='vl_nhe')
    fb.label('vl_emg')
    fb.op('Mov', dst=flr, src=_ratio(fb, b, SUP_RESERVE))
    if from_land:
        fb.op('Add', dst=leg, a=leg, b=b.const('f64', BC_VIL_EMERG_DRY))
    fb.label('vl_nhe')
    if from_land:
        # Try the longest unaided walk first. A smaller infantry reserve plus a drop may still reach.
        fb.op('JSGte', a=leg, b=flr, offset='vl_ok')
        fb.op('JSLte', a=drop_ms, b=b.const('f64', 0), offset='vl_end')
    # Credit Supply Drop (`SD_DROP_BONUS` up to `BC_BAIT_MAX_LB` 280u off-land, floor `SUP_RESERVE`) for ALL
    # non-mechanical stepping-stone / foothold / bait legs when a drop is free/held/camp/prepping/active (or
    # covered by the campaign's operation budget during `from_land` candidate scans).
    if army is not None:
        fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', army), offset='vl_nd')
    _foot_drop_credit(fb, b, cx, fac, tgt, 'vl_dc')
    _drop_credit(fb, b, cx, fac, tgt, 'vl_dc', prep=True)
    if from_land:
        fb.op('JTrue', cond=drop_ok, offset='vl_dc')
    fb.op('JAlways', offset='vl_nd')
    fb.label('vl_dc')
    if from_land:
        fb.op('Sub', dst=leg, a=leg, b=sup)
        fb.op('Add', dst=leg, a=leg, b=drop_ms)
    fb.op('Mov', dst=flr, src=_ratio(fb, b, SUP_RESERVE))
    fb.op('JSGt', a=leg_d, b=b.const('f64', BC_BAIT_MAX_LB), offset='vl_nd')
    fb.op('Add', dst=leg, a=leg, b=b.const('f64', SD_DROP_BONUS))
    fb.label('vl_nd')
    fb.op('JSGte', a=leg, b=flr, offset='vl_ok')
    if allow_shuttle and not from_land and 'eta' in helpers:
        vs_fid = helpers.get('_vleg_sh')
        if vs_fid is None:
            vs_fid = _emit_vleg_shuttle(cx, helpers, _get_ff_hub(cx, helpers, new_ids), new_ids=new_ids)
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


def _village_leg(fb, b, cx, helpers, fac, x, tgt, sup, short, walker=None, *, from_land=False, drop_ms=None, drop_ok=None, army=None,
                 new_ids=None, tmp=None, allow_shuttle=True):
    """Jump to `short` when the walk of `x` (Entity: army, or staging structure for the pick) to village `tgt` leaves it
    under its arrival floor (`BC_VIL_ARR`, or `SUP_RESERVE` with `_foot_drop_credit`) of supply `sup` (f64); falls through
    otherwise. Emitted via cached standalone HL helper `_emit_village_leg` (0 extra regs in caller when `tmp` is passed)."""
    key = ('_vleg_fn', bool(from_land), army is not None, walker is not None, allow_shuttle)
    fid = helpers.get(key)
    if fid is None:
        fid = _emit_village_leg(cx, helpers, bool(from_land), army is not None, walker is not None,
                                new_ids=new_ids, allow_shuttle=allow_shuttle)
        helpers[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    args = [fac, x, tgt, sup]
    if from_land:
        if drop_ms is None or drop_ok is None:
            raise ValueError('Foothold projection needs recipient supply and drop budget')
        args.extend((drop_ms, drop_ok))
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


def _build_ff_bar_k(cx, helpers, base_k, solo_k, *, new_ids=None):
    """aimod_ff_bark(st, fac, ld, tgt) -> f64: foothold/stepping-stone power multiplier:
    `base_k` (1.50) normally, `solo_k` (1.15) when `bcsol[fac]` is set, lowered to `FF_EMERG_K` (1.15) in
    Victory/Hegemony Emergency Tier 1 and `FF_DESP_K` (0.85) in Tier 2 (checking `ld` and `tgt`'s owner)."""
    fb = FB(cx, [cx.t('logic.state.State'), cx.t('ent.Faction'), cx.t('ent.Faction'), cx.t('ent.Entity')], cx.t('f64'))
    b = B(fb)
    st, fac, ld, tgt = 0, 1, 2, 3
    k = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=_ratio(fb, b, base_k))
    fb.op('JNull', reg=fac, offset='end')
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsol'), fb.dyn(fac))
    fb.op('JNull', reg=sv, offset='em')
    sb = fb.reg(cx.t('bool'))
    fb.op('SafeCast', dst=sb, src=sv)
    fb.op('JFalse', cond=sb, offset='em')
    fb.op('Mov', dst=k, src=_ratio(fb, b, solo_k))
    fb.label('em')
    tier = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=tier, src=b.const('i32', 0))
    fb.op('JNull', reg=ld, offset='ow')
    vic_emerg_tier(fb, cx, helpers, st, fac, ld, tier, new_ids=new_ids)
    fb.label('ow')
    fb.op('JNull', reg=tgt, offset='ap')
    ow = b.call('ent.Entity.get_owner', tgt)
    fb.op('JNull', reg=ow, offset='ap')
    fb.op('JEq', a=ow, b=ld, offset='ap')
    t2 = fb.reg(cx.t('i32'))
    vic_emerg_tier(fb, cx, helpers, st, fac, ow, t2, new_ids=new_ids)
    fb.op('JSLte', a=t2, b=tier, offset='ap')
    fb.op('Mov', dst=tier, src=t2)
    fb.label('ap')
    fb.op('JSLte', a=tier, b=b.const('i32', 0), offset='end')
    ek = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ek, src=_ratio(fb, b, FF_EMERG_K))
    fb.op('JSLt', a=tier, b=b.const('i32', 2), offset='cl')
    fb.op('Mov', dst=ek, src=_ratio(fb, b, FF_DESP_K))
    fb.label('cl')
    fb.op('JSLte', a=k, b=ek, offset='end')
    fb.op('Mov', dst=k, src=ek)
    fb.label('end')
    fb.op('Ret', ret=k)
    return fb.build()


def ff_bar_k(fb, b, cx, helpers, st, fac, ld, tgt, dst, *, base_k=1.5, solo_k=1.15, new_ids=None):
    """Set `dst` (`f64` reg) to the foothold/stepping-stone power multiplier (1.50 coalition / 1.15 solo,
    relaxed to 1.15 Tier 1 / 0.85 Tier 2 in Victory/Hegemony Emergency)."""
    key = ('_ff_bark', base_k, solo_k)
    if key not in helpers:
        helpers[key] = _build_ff_bar_k(cx, helpers, base_k, solo_k, new_ids=new_ids)
    if new_ids is not None:
        new_ids.add(helpers[key])
    fb.op('Call4', dst=dst, fun=helpers[key], arg0=st, arg1=fac, arg2=ld, arg3=tgt)


FF_REFILL, FF_WOUNDED, FF_READY = range(3)


def _build_capture_readiness(cx, helpers, new_ids):
    """Apply the same departure, survival and remaining walk checks to every capture estimate and claim."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('ent.Entity'), cx.t('f64'), cx.t('ent.Entity')], cx.t('i32'))
    b = B(fb)
    fac, army, village, now, backing = range(5)
    state = b.var_i32(FF_REFILL)
    walking = b.var_bool(False)
    guard = fb.try_()
    fb.op('JNull', reg=village, offset='end')
    fb.op('JEq', a=b.field(army, 'occupiedStructure'), b=village, offset='ready')
    # Gathering also stamps CAPTURE_TARGET. Require actual departure or contact with this village.
    owned_member(fb, b, cx, army, village, 'member')
    fb.op('JAlways', offset='departure')
    fb.label('member')
    zone = b.call('ent.Entity.get_zone', army)
    fb.op('JNull', reg=zone, offset='departure')
    _nodrain_zone(fb, b, cx, fac, zone, 'offland')
    fb.op('JAlways', offset='departure')
    fb.label('offland')
    # A partner holds the siege. Only a member already assigned to that village is an escort.
    fb.op('JEq', a=village, b=backing, offset='march')
    siege_ours(fb, b, cx, fac, village, 'march')
    age = bks.foot_go_age(fb, b, cx, fac, village, now, 'departure')
    fb.op('JSGt', a=age, b=b.const('f64', BC_FF_GO_T), offset='departure')
    fb.label('march')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', army), b=_ratio(fb, b, LIFE_CRIT), offset='wounded')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', army), offset='viable')
    share = _supply_share(fb, b, cx, army, 'viable')
    fb.op('JSGte', a=share, b=_ratio(fb, b, DR_HOLD_SUP), offset='viable')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', army), offset='end')
    sdrop_active(fb, b, cx, fac, army, 'viable', 'end')
    fb.label('viable')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', army, village), b=b.const('f64', BC_DR_AT), offset='ready')
    fb.op('Bool', dst=walking, value=True)
    fb.op('JAlways', offset='leg')
    fb.label('departure')
    vz = b.call('ent.Entity.get_zone', village)
    fb.op('JNull', reg=vz, offset='check')
    _nodrain_zone(fb, b, cx, fac, vz, 'check')
    fb.op('JAlways', offset='leg')
    fb.label('check')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', army), offset='leg')
    supply = _supply_share(fb, b, cx, army, 'leg')
    fb.op('JSLt', a=supply, b=_ratio(fb, b, FF_GO_SUP_MIN), offset='end')
    fb.label('leg')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', army), b=_ratio(fb, b, BC_DEP_LIFE), offset='wounded')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', army), b=b.const('f64', 0), offset='ready')
    _village_leg(fb, b, cx, helpers, fac, army, village, b.call('ent.Army.get_supply', army), 'end',
                 walker=walking, army=army, new_ids=new_ids)
    fb.label('ready')
    fb.op('Mov', dst=state, src=b.const('i32', FF_READY))
    fb.op('JAlways', offset='end')
    fb.label('wounded')
    fb.op('Mov', dst=state, src=b.const('i32', FF_WOUNDED))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=state)
    return fb.build()


def require_capture_readiness(c, army, village, refill, *, wounded=None, backing=None):
    """Reject the same troops before counting power, opening the launch or reserving a place."""
    fid = c.cx.emit_once('capture_readiness', lambda cx: _build_capture_readiness(cx, c.helpers, c.new_ids), c.new_ids)
    state = c.fb.reg(c.cx.t('i32'))
    escort = c.b.var_null('ent.Entity') if backing is None else backing
    c.fb.op('CallN', dst=state, fun=fid, args=[c.fac, army, village, c.t, escort])
    if wounded is not None:
        c.fb.op('JEq', a=state, b=c.b.const('i32', FF_WOUNDED), offset=wounded)
    c.fb.op('JNotEq', a=state, b=c.b.const('i32', FF_READY), offset=refill)


FF_ADVANCE, FF_REGROUP, FF_FORCED = range(3)


def _emit_ff_trickle_hold(cx, helpers):
    """Assess one launched pack after claims. A forced retreat overrides even a distant gathering point."""
    from rules.bkcamp.vstrike import require_inbound_walk, vs_credit

    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('f64'), cx.t('bool'),
                 cx.t('hl.types.ArrayObj'), cx.t('ent.Entity')], cx.t('i32'))
    b = B(fb)
    fac, ffv, gpx, gpy, joint, held, objective = range(7)
    res = b.var_i32(FF_ADVANCE)
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=ffv, offset='end')
    vo = b.call('ent.Entity.get_owner', ffv)
    fb.op('JNull', reg=vo, offset='end')
    fb.op('JEq', a=vo, b=fac, offset='end')
    th = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=th, fun=helpers['threat'], arg0=fac, arg1=ffv, arg2=b.const('f64', LOCAL))
    fb.op('JSLte', a=th, b=b.const('f64', 0), offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    t = b.field(st, 'time')
    arm = b.field(st, 'armies')
    fb.op('JNull', reg=arm, offset='end')
    fled_m = _global_map(fb, b, cx, 'fled')
    members = _global_map(fb, b, cx, bks.CLAIMED)
    support = b.var_f64(0)
    enroute = b.var_f64(0)
    pw_at, pw_rdy = b.var_f64(0), b.var_f64(0)
    ap, d2, dtmp = (fb.reg(cx.t('f64')) for _ in range(3))
    k = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, arm, b.field(arm, 'length'), k, 'th_al', 'th_ad')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='th_al')
    ao = b.call('ent.Entity.get_owner', a)
    fb.op('JNull', reg=ao, offset='th_al')
    fb.op('JEq', a=ao, b=fac, offset='th_mine')
    # A third party only helps if we see it fighting the village owner here.
    fb.op('JEq', a=ao, b=vo, offset='th_al')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', a, fac), offset='th_al')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, ffv), b=b.const('f64', BC_AT_RING), offset='th_al')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, ao), offset='th_al')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, ao, vo), offset='th_al')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', a), offset='th_al')
    target = b.call('ent.Entity.getFightingTarget', a)
    fb.op('JNull', reg=target, offset='th_al')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', target, fac), offset='th_al')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', target), b=vo, offset='th_al')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, LIFE_CRIT), offset='th_al')
    fb.op('Call1', dst=ap, fun=helpers['pw'], arg0=a)
    fb.op('Add', dst=support, a=support, b=ap)
    fb.op('JAlways', offset='th_al')
    fb.label('th_mine')
    require_capture_member(fb, b, cx, members, held, a, ffv, t, 'th_al')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, LIFE_CRIT), offset='th_al')
    _age(fb, b, cx, fled_m, a, t, 'th_nf', dst=dtmp)
    fb.op('JSLt', a=dtmp, b=b.const('f64', RLOCK_FLEE_T), offset='th_al')
    fb.label('th_nf')
    fb.op('Mov', dst=dtmp, src=b.call('ent.Entity.getDistTo', a, ffv))
    fb.op('JSGt', a=dtmp, b=b.const('f64', BC_AT_RING), offset='th_gp')
    fb.op('Call1', dst=ap, fun=helpers['pw'], arg0=a)
    fb.op('Add', dst=pw_at, a=pw_at, b=ap)
    fb.op('Add', dst=pw_rdy, a=pw_rdy, b=ap)
    fb.op('JAlways', offset='th_al')
    fb.label('th_gp')
    # Active advancing capture member within BC_DR_AT of ffv counts in pw_rdy even when ff_gather_point fell back far.
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', a), offset='th_al')
    fb.op('JSLte', a=dtmp, b=b.const('f64', BC_DR_AT), offset='th_add')
    _dist2(fb, b, a, gpx, gpy, d2, dtmp)
    fb.op('JSLte', a=d2, b=b.const('f64', BC_AT_RING ** 2), offset='th_add')
    # A distant home rally can leave a gap between the two circles (Od-ron, 20270101-012216).
    require_inbound_walk(fb, b, cx, a, ffv, 'th_al')
    fb.op('Call1', dst=ap, fun=helpers['pw'], arg0=a)
    fb.op('Add', dst=enroute, a=enroute, b=ap)
    fb.op('JAlways', offset='th_al')
    fb.label('th_add')
    fb.op('Call1', dst=ap, fun=helpers['pw'], arg0=a)
    fb.op('Add', dst=pw_rdy, a=pw_rdy, b=ap)
    fb.op('JAlways', offset='th_al')
    fb.label('th_ad')
    fb.op('Add', dst=pw_rdy, a=pw_rdy, b=enroute)
    # Scan live warzones within LOCAL of `ffv` for active forced (`rlatch`) or vanilla (`rvlatch`) retreat latches.
    has_rl, has_rv = b.var_bool(False), b.var_bool(False)
    wzs = b.field(st, 'warzones')
    fb.op('JNull', reg=wzs, offset='th_wd')
    wzp = b.field(wzs, 'warzones')
    fb.op('JNull', reg=wzp, offset='th_wd')
    wza = b.cast(b.field(wzp, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=wza, offset='th_wd')
    rlm = _fac_map(fb, b, cx, 'rlatch', fac)
    rvm = _fac_map(fb, b, cx, 'rvlatch', fac)
    fx, fy = b.field(ffv, 'posx'), b.field(ffv, 'posy')
    wi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=wi, src=b.const('i32', 0))
    b.loop_head('th_wl')
    fb.op('JSGte', a=wi, b=b.field(wza, 'length'), offset='th_wd')
    wraw = b.call('hl.types.ArrayObj.getDyn', wza, wi)
    fb.op('Incr', dst=wi)
    wz = b.as_a(wraw, 'logic.state.Warzone', 'th_wl')
    wc = b.call('logic.state.Warzone.get_centroid', wz)
    fb.op('JNull', reg=wc, offset='th_wl')
    fb.op('Sub', dst=d2, a=b.field(wc, 'x'), b=fx)
    fb.op('Mul', dst=d2, a=d2, b=d2)
    fb.op('Sub', dst=dtmp, a=b.field(wc, 'y'), b=fy)
    fb.op('Mul', dst=dtmp, a=dtmp, b=dtmp)
    fb.op('Add', dst=d2, a=d2, b=dtmp)
    fb.op('JSGt', a=d2, b=b.const('f64', LOCAL * LOCAL), offset='th_wl')
    rlv = b.call('haxe.ds.ObjectMap.get', rlm, fb.dyn(wz))
    fb.op('JNull', reg=rlv, offset='th_rv')
    fb.op('SafeCast', dst=dtmp, src=rlv)
    fb.op('Sub', dst=dtmp, a=t, b=dtmp)
    fb.op('JSGte', a=dtmp, b=b.const('f64', RETREAT_LATCH_T), offset='th_rv')
    fb.op('Bool', dst=has_rl, value=True)
    fb.label('th_rv')
    rvv = b.call('haxe.ds.ObjectMap.get', rvm, fb.dyn(wz))
    fb.op('JNull', reg=rvv, offset='th_wl')
    fb.op('SafeCast', dst=dtmp, src=rvv)
    fb.op('Sub', dst=dtmp, a=t, b=dtmp)
    fb.op('JSGte', a=dtmp, b=b.const('f64', RETREAT_LATCH_T), offset='th_wl')
    fb.op('Bool', dst=has_rv, value=True)
    fb.op('JAlways', offset='th_wl')
    fb.label('th_wd')
    # Keep the original power readings separate from the totals tested at each gate.
    reported, need = b.var_f64(-1), b.var_f64(-1)
    tested = b.var_f64(-1)
    why = fb.reg(cx.t('String'))
    fb.op('Mov', dst=why, src=fb.string('forced'))
    fb.op('JFalse', cond=has_rl, offset='th_nrl')
    fb.op('Mov', dst=res, src=b.const('i32', FF_FORCED))
    fb.op('JAlways', offset='th_log')
    fb.label('th_nrl')
    fb.op('Mov', dst=why, src=fb.string('local'))
    fb.op('Mov', dst=need, src=th)
    fb.op('Add', dst=tested, a=pw_at, b=support)
    fb.op('JSGte', a=tested, b=need, offset='th_log')
    # Partners can be en route or waiting for their scheduled departure. Count their
    # reports only for this joint attack and never add them on top of the same visible troops.
    fb.op('Add', dst=tested, a=pw_rdy, b=support)
    fb.op('JFalse', cond=joint, offset='th_support')
    vs_credit(fb, b, cx, st, t, fac, ffv, bks.VS_ARR, reported, late=(joint, bks.VS_ARR, bks.VS_SENT))
    fb.op('JSLte', a=reported, b=support, offset='th_support')
    fb.op('Add', dst=tested, a=pw_rdy, b=reported)
    fb.label('th_support')
    fb.op('JFalse', cond=has_rv, offset='th_nrv')
    fb.op('Mul', dst=need, a=th, b=_ratio(fb, b, FF_TRICKLE_RV_K))
    fb.label('th_nrv')
    fb.op('Mov', dst=why, src=fb.string('ready'))
    fb.op('JSGte', a=tested, b=need, offset='th_log')
    fb.op('Mov', dst=why, src=fb.string('short'))
    fb.op('Mov', dst=res, src=b.const('i32', FF_REGROUP))
    fb.label('th_log')
    advancing = b.var_bool(False)
    fb.op('JNotEq', a=res, b=b.const('i32', FF_ADVANCE), offset='th_outcome')
    fb.op('Bool', dst=advancing, value=True)
    fb.label('th_outcome')
    emit_pack_decision(fb, b, cx, helpers, fac, objective, ffv, advancing, why, pw_at, pw_rdy, enroute,
                       support, reported, th, tested, need)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def dispatch_capture(c, pending, held, ffv, ffgo, gpx, gpy, fgz):
    """Order the claimed walkers from one shared assessment. Record holds and rejected orders."""
    fb, b, cx, fac, n = c.fb, c.b, c.cx, c.fac, c.n
    fb.op('JNull', reg=pending, offset='pack_done')
    fb.op('JSLte', a=b.field(pending, 'length'), b=b.const('i32', 0), offset='pack_done')
    decision = b.var_i32(FF_ADVANCE)
    gd2, d2, tmp = b.var_f64(0), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('JFalse', cond=ffgo, offset='pack_start')
    fid = cx.emit_once('ff_trickle', lambda ctx: _emit_ff_trickle_hold(ctx, c.helpers))
    joint = b.var_bool(False)
    fb.op('JFalse', cond=c.vsm, offset='pack_judge')
    fb.op('JNotEq', a=ffv, b=c.be, offset='pack_judge')
    fb.op('Bool', dst=joint, value=True)
    fb.label('pack_judge')
    fb.op('CallN', dst=decision, fun=fid, args=[fac, ffv, gpx, gpy, joint, held, c.be])
    fb.op('JEq', a=decision, b=b.const('i32', FF_ADVANCE), offset='pack_start')
    _dist2(fb, b, ffv, gpx, gpy, gd2, tmp)
    fb.label('pack_start')
    x = _army_loop(fb, b, pending, b.field(pending, 'length'), fb.reg(cx.t('i32')), 'pack', 'pack_done')
    dist = b.call('ent.Entity.getDistTo', x, ffv)
    flying = b.call('ent.Unit.isFlying', x)
    fb.op('JFalse', cond=ffgo, offset='pack_wait')
    fb.op('JEq', a=decision, b=b.const('i32', FF_ADVANCE), offset='mu_ffl')
    fb.op('JTrue', cond=flying, offset='mu_ffl')
    fb.op('JSLte', a=dist, b=b.const('f64', FF_TRICKLE_IN), offset='mu_ffl')
    fb.op('JEq', a=b.field(x, 'occupiedStructure'), b=ffv, offset='mu_ffl')
    # Avoid pulling an advancing army back to a distant fallback unless a forced retreat is active.
    fb.op('JEq', a=decision, b=b.const('i32', FF_FORCED), offset='pack_hold')
    fb.op('JSLte', a=gd2, b=b.const('f64', FF_TRICKLE_GP_MAX ** 2), offset='pack_hold')
    fb.op('JSLte', a=dist, b=b.const('f64', BC_DR_AT), offset='mu_ffl')
    zone = b.call('ent.Entity.get_zone', x)
    fb.op('JNull', reg=zone, offset='mu_ffl')
    _nodrain_zone(fb, b, cx, fac, zone, 'mu_ffl')
    fb.label('pack_hold')
    b.call('hl.types.ArrayObj.push', held, fb.dyn(x))
    fb.op('JAlways', offset='mu_ffp')
    fb.label('pack_wait')
    fb.op('JSLte', a=dist, b=b.const('f64', BC_AT_RING), offset='mu_ffh')
    fb.label('mu_ffp')
    _dist2(fb, b, x, gpx, gpy, d2, tmp)
    fb.op('JSLte', a=d2, b=b.const('f64', BC_AT_RING ** 2), offset='mu_ffh')
    _throttle(fb, b, cx, 'bcmv', x, BC_MOVE_T, 'mu_ffh')
    c._route_move(x, None, 'mu_ffgd', 'pack', tzone=fgz, tx=gpx, ty=gpy)
    fb.label('mu_ffgd')
    _march_move(c, x, gpx, gpy, 'pack')
    fb.label('mu_ffh')
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='pack')
    fb.label('mu_ffl')
    # ArmySiege walks ground troops in. Flyers can only approach.
    fb.op('JFalse', cond=flying, offset='mu_ffg')
    fb.op('JSLte', a=dist, b=b.const('f64', BC_AT_RING), offset='pack')
    fb.op('JAlways', offset='mu_ffw')
    fb.label('mu_ffg')
    fb.op('JSGt', a=dist, b=b.const('f64', BC_DR_AT), offset='mu_ffw')
    fb.op('JNull', reg=b.call('ent.Entity.getActionDesc', x), offset='mu_ffi')
    _throttle(fb, b, cx, 'bcffb', x, BC_DR_BUSY_T, 'pack')
    fb.label('mu_ffi')
    _throttle(fb, b, cx, 'bcffs', x, BC_DR_T, 'pack')
    siege = _do_on(fb, b, cx, x, 'ArmySiege', ffv, fac)
    _if_rejected(fb, b, cx, siege, 'pack_rejected')
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='pack')
    fb.label('mu_ffw')
    _throttle(fb, b, cx, 'bcmv', x, BC_MOVE_T, 'pack')
    c._route_move(x, ffv, 'mu_ffd', 'pack', fail='pack_rejected')
    fb.label('mu_ffd')
    _march_move(c, x, b.field(ffv, 'posx'), b.field(ffv, 'posy'), 'pack_rejected')
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='pack')
    fb.label('pack_rejected')
    b.call('hl.types.ArrayObj.push', held, fb.dyn(x))
    fb.op('JAlways', offset='pack')
    fb.label('pack_done')
