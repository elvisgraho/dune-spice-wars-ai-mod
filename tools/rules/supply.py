"""Unified supply & survival single-truth HL helpers (Wave 2A / Step 50).

Exports three cached standalone HL helpers (compiled once per boot image on `cx.__dict__`):
- `build_nodrain_dist(cx)`: `aimod_nodrain_dist(fac: ent.Faction, ent: ent.Entity) -> f64`
  Distance to `fac`'s nearest living (`!isDead`), non-covert (`!InfiltrationCell`, `!UWHeadquarters`) structure on a
  no-drain zone (own zone + `cacheData.alliedZones` + Corrino `ATB_TRUCE_NODRAIN` 456, matching `bkcamp/shared.py`'s
  `build_ndland`), returning `0.0` immediately when `ent` already stands inside a no-drain zone (or `2^30` if none).
- `build_drop_state(cx)`: `aimod_drop_state(fac: ent.Faction, a: ent.Army, allow_prep: bool) -> i32`
  Enum state: `DROP_ST_ACTIVE` (3) active friendly `bks.DROP_ZONES[a.zone] > now`; `DROP_ST_HELD` (2) fresh ready
  `bks.DROP_HELD`/`bks.DROP_CAMP` covering `a` (`DROP_LOCK`, within `BK_BAL_R` of live Phase 1-3 campaign base, or
  active Phase-2 `STRIKE` participant); `DROP_ST_PREP` (1) if `allow_prep` and fresh `bks.DROP_PREP[fac]`; else
  `DROP_ST_NONE` (0).
- `build_is_doomed(cx)`: `aimod_is_doomed(fac: ent.Faction, a: ent.Army) -> bool`
  True when a supply-using unit (`maxSupply > 0`) without an active zone Supply Drop (`drop_state < DROP_ST_ACTIVE`)
  is off no-drain land (`0 < nodrain_dist < 2^29`), cannot pay the walk home (`sup < nodrain_dist * SUP_WALK`), and
  its dry walk stretch reaches `(nodrain_dist * SUP_WALK - sup) / SUP_WALK >= DRY_DEATH_D * lifeRatio`.
"""
from rules.common import *  # noqa: F401,F403
from rules.common import _dist2, _fac_map, _global_map, _ratio, _uid
from rules.armyclaims import _bk_target
from rules import bkstate as bks

DROP_ST_NONE = 0
DROP_ST_PREP = 1
DROP_ST_HELD = 2
DROP_ST_ACTIVE = 3

ATB_TRUCE_NODRAIN = 456  # Army_Supply_NoDrain_TruceRegion (Corrino Imperial Command): no drain in Peace partner's zone
SUP_FLOOR_MIN = 20.0     # minimum absolute supply floor off-land (emergency floor below sdrop's trigger)
SUP_FLOOR_MARGIN = 18.0  # safety margin above straight-line return-walk cost (nodrain_dist * SUP_WALK)
WORM_SUP_CAP = 0.50      # maxSupply share cap on distance-scaled rock-hold release floor


def _safe_state(fb, b, cx, no):
    """Return `$Game.inst.state` register, jumping to `no` if `$Game` / `inst` / `state` is null."""
    gw = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gw, **{'global': cx.global_of('$Game')})
    fb.op('JNull', reg=gw, offset=no)
    gi = b.field(gw, 'inst')
    fb.op('JNull', reg=gi, offset=no)
    st = b.field(gi, 'state')
    fb.op('JNull', reg=st, offset=no)
    return st


def _nodrain_zone(fb, b, cx, fac, z, no):
    """Jump to `no` unless zone `z` is no-drain ground for faction `fac` (own zone, team `alliedZones`, or Peace
    partner's zone under Corrino `ATB_TRUCE_NODRAIN` 456); falls through when it is."""
    u = _uid('snz')
    zo = b.field(z, 'owner')
    fb.op('JEq', a=zo, b=fac, offset=u + 'y')
    fb.op('JNull', reg=zo, offset=u + 'a')
    st = _safe_state(fb, b, cx, u + 'a')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtPeace', st, fac, zo), offset=u + 'a')
    has = cx.fn('ent.Object.hasAttribute')
    ht = [a_.value for a_ in cx.code.types[has.type.value].definition.args]
    hobj, href, hfac = fb.reg(ht[0]), fb.reg(ht[2]), fb.reg(ht[3])
    fb.op('Mov', dst=hobj, src=fac)
    fb.op('Null', dst=href)
    fb.op('Null', dst=hfac)
    hres = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=hres, fun=has.findex.value, arg0=hobj, arg1=b.const('i32', ATB_TRUCE_NODRAIN), arg2=href, arg3=hfac)
    fb.op('JTrue', cond=hres, offset=u + 'y')
    fb.label(u + 'a')
    cd = b.field(fac, 'cacheData')
    fb.op('JNull', reg=cd, offset=no)
    az = b.cast(b.field(cd, 'alliedZones'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=az, offset=no)
    zi = b.field(z, 'id')
    fb.op('JSLt', a=zi, b=b.const('i32', 0), offset=no)
    fb.op('JSGte', a=zi, b=b.field(az, 'length'), offset=no)
    fb.op('JNull', reg=b.call('hl.types.ArrayObj.getDyn', az, zi), offset=no)
    fb.label(u + 'y')


def build_nodrain_dist(cx):
    """aimod_nodrain_dist(fac: ent.Faction, ent: ent.Entity) -> f64: `0.0` when `ent` stands inside a no-drain zone of
    `fac`, else distance to `fac`'s nearest living non-covert structure on a no-drain zone (`2^30` if none). Cached."""
    fid = cx.__dict__.get('_sup_nodrain_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity')], cx.t('f64'))
    b = B(fb)
    best = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best, src=b.const('f64', 1 << 30))
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    ez = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=ez, offset='scan')
    _nodrain_zone(fb, b, cx, 0, ez, 'scan')
    fb.op('Mov', dst=best, src=b.const('f64', 0))
    fb.op('JAlways', offset='end')
    fb.label('scan')
    structs = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset='end')
    n = b.field(structs, 'length')
    i, i0 = fb.reg(cx.t('i32')), b.const('i32', 0)
    fb.op('Mov', dst=i, src=i0)
    ick, uwk = fb.dyn(fb.string('InfiltrationCell')), fb.dyn(fb.string('UWHeadquarters'))
    s = fb.reg(cx.t('ent.Entity'))
    b.loop_head('loop')
    fb.op('JSGte', a=i, b=n, offset='end')
    raw_s = b.call('hl.types.ArrayObj.getDyn', structs, i)
    fb.op('Incr', dst=i)
    st_s = b.as_a(raw_s, 'ent.Structure', 'loop')
    sk = b.field(st_s, 'kind')
    fb.op('JNull', reg=sk, offset='nk')
    fb.op('JEq', a=b.call('String.__compare', sk, ick), b=i0, offset='loop')
    fb.op('JEq', a=b.call('String.__compare', sk, uwk), b=i0, offset='loop')
    fb.label('nk')
    fb.op('Mov', dst=s, src=st_s)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', s), offset='loop')
    z = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=z, offset='loop')
    _nodrain_zone(fb, b, cx, 0, z, 'loop')
    d = b.call('ent.Entity.getDistTo', 1, s)
    fb.op('JSGte', a=d, b=best, offset='loop')
    fb.op('Mov', dst=best, src=d)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=best)
    fid = fb.build()
    cx.__dict__['_sup_nodrain_fid'] = fid
    return fid


def build_drop_state(cx):
    """aimod_drop_state(fac: ent.Faction, a: ent.Army, allow_prep: bool) -> i32: returns DROP_ST_ACTIVE (3),
    DROP_ST_HELD (2), DROP_ST_PREP (1), or DROP_ST_NONE (0). Cached on `cx.__dict__['_sup_dropst_fid']`."""
    fid = cx.__dict__.get('_sup_dropst_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('bool')], cx.t('i32'))
    b = B(fb)
    res = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=res, src=b.const('i32', DROP_ST_NONE))
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    st = _safe_state(fb, b, cx, 'end')
    now, ts = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(st, 'time'))
    fb.op('Mov', dst=ts, src=b.const('f64', 0))
    fb.op('JNull', reg=1, offset='chk_prep')
    # 3 (DROP_ST_ACTIVE): active friendly DROP_ZONES[a.zone] > now
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=1)
    z = b.call('ent.Entity.get_zone', ae)
    fb.op('JNull', reg=z, offset='chk_held')
    dv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, bks.DROP_ZONES, 0), fb.dyn(z))
    fb.op('JNull', reg=dv, offset='chk_held')
    fb.op('SafeCast', dst=ts, src=dv)
    fb.op('JSLte', a=ts, b=now, offset='chk_held')
    fb.op('Mov', dst=res, src=b.const('i32', DROP_ST_ACTIVE))
    fb.op('JAlways', offset='end')
    # 2 (DROP_ST_HELD): fresh ready DROP_HELD / DROP_CAMP covering `a`
    fb.label('chk_held')
    hv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_HELD), fb.dyn(0))
    fb.op('JNull', reg=hv, offset='chk_camp')
    fb.op('SafeCast', dst=ts, src=hv)
    fb.op('Sub', dst=ts, a=now, b=ts)
    fb.op('JSLte', a=ts, b=b.const('f64', SD_FRESH), offset='chk_cov')
    fb.label('chk_camp')
    cv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_CAMP), fb.dyn(0))
    fb.op('JNull', reg=cv, offset='chk_prep')
    fb.op('SafeCast', dst=ts, src=cv)
    fb.op('Sub', dst=ts, a=now, b=ts)
    fb.op('JSGt', a=ts, b=b.const('f64', SD_FRESH), offset='chk_prep')
    fb.label('chk_cov')
    # 2a. Locked order covering `a`
    lkv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_LOCK), fb.dyn(0))
    fb.op('JNull', reg=lkv, offset='chk_bk')
    lko = b.as_a(lkv, 'logic.ai.AIOrder', 'chk_bk')
    lku = b.field(lko, 'units')
    fb.op('JNull', reg=lku, offset='chk_bk')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', lku, fb.dyn(1)), offset='ret_held')
    # 2b. Live Phase 1-3 campaign base: within BK_BAL_R or active Phase-2 STRIKE participant
    fb.label('chk_bk')
    ld = _bk_target(fb, b, cx, 0, 'chk_prep')
    be = bks.camp_base(fb, b, cx, 0, ld, 'chk_prep')
    fb.op('JNull', reg=be, offset='chk_prep')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', be), offset='chk_prep')
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(be))
    fb.op('JNull', reg=pv, offset='chk_prep')
    ph = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ph, src=pv)
    fb.op('JSLt', a=ph, b=b.const('i32', 1), offset='chk_prep')
    fb.op('JSGt', a=ph, b=b.const('i32', 3), offset='chk_prep')
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SEEN), fb.dyn(be))
    fb.op('JNull', reg=sv, offset='chk_prep')
    fb.op('SafeCast', dst=ts, src=sv)
    fb.op('Sub', dst=ts, a=now, b=ts)
    fb.op('JSGt', a=ts, b=b.const('f64', BK_LIVE_T), offset='chk_prep')
    dx, dy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _dist2(fb, b, be, b.field(1, 'posx'), b.field(1, 'posy'), dx, dy)
    fb.op('JSLte', a=dx, b=b.const('f64', BK_BAL_R * BK_BAL_R), offset='ret_held')
    fb.op('JNotEq', a=ph, b=b.const('i32', 2), offset='chk_prep')
    gov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO), fb.dyn(be))
    fb.op('JNull', reg=gov, offset='chk_prep')
    skv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be))
    fb.op('JNull', reg=skv, offset='chk_prep')
    go_t, sk_t = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=go_t, src=gov)
    fb.op('SafeCast', dst=sk_t, src=skv)
    fb.op('JSLt', a=sk_t, b=go_t, offset='chk_prep')
    bks.march_member(fb, b, cx, 1, 'ret_held', 'chk_snt', be=be, fac=0)
    fb.label('chk_snt')
    sntv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SENT), fb.dyn(1))
    fb.op('JNull', reg=sntv, offset='chk_prep')
    fb.op('SafeCast', dst=ts, src=sntv)
    fb.op('Sub', dst=ts, a=now, b=ts)
    fb.op('JSLte', a=ts, b=b.const('f64', DR_HOLD_T), offset='ret_held')
    fb.op('JAlways', offset='chk_prep')
    fb.label('ret_held')
    fb.op('Mov', dst=res, src=b.const('i32', DROP_ST_HELD))
    fb.op('JAlways', offset='end')
    # 1 (DROP_ST_PREP): allow_prep and fresh DROP_PREP[fac]
    fb.label('chk_prep')
    fb.op('JFalse', cond=2, offset='end')
    prv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_PREP), fb.dyn(0))
    fb.op('JNull', reg=prv, offset='end')
    fb.op('SafeCast', dst=ts, src=prv)
    fb.op('Sub', dst=ts, a=now, b=ts)
    fb.op('JSGt', a=ts, b=b.const('f64', SD_FRESH), offset='end')
    fb.op('Mov', dst=res, src=b.const('i32', DROP_ST_PREP))
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_sup_dropst_fid'] = fid
    return fid


def build_is_doomed(cx):
    """aimod_is_doomed(fac: ent.Faction, a: ent.Army) -> bool: True when a supply-using unit without an active zone
    Supply Drop is off no-drain land (`0 < nodrain_dist < 2^29`), short of `nodrain_dist * SUP_WALK`, and its dry walk
    home is `>= DRY_DEATH_D * lifeRatio`. Cached on `cx.__dict__['_sup_doomed_fid']`."""
    fid = cx.__dict__.get('_sup_doomed_fid')
    if fid is not None:
        return fid
    nd_fn = build_nodrain_dist(cx)
    ds_fn = build_drop_state(cx)
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', 1), b=b.const('f64', 0), offset='end')
    ap, dst_st = fb.reg(cx.t('bool')), fb.reg(cx.t('i32'))
    fb.op('Bool', dst=ap, value=False)
    fb.op('Call3', dst=dst_st, fun=ds_fn, arg0=0, arg1=1, arg2=ap)
    fb.op('JSGte', a=dst_st, b=b.const('i32', DROP_ST_ACTIVE), offset='end')
    ent = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ent, src=1)
    d, walk, need, sup, dry, dlim = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Call2', dst=d, fun=nd_fn, arg0=0, arg1=ent)
    fb.op('JSLte', a=d, b=b.const('f64', 0), offset='end')
    fb.op('JSGte', a=d, b=b.const('f64', 1 << 29), offset='end')
    fb.op('Mov', dst=walk, src=_ratio(fb, b, SUP_WALK))
    fb.op('Mul', dst=need, a=d, b=walk)
    fb.op('Mov', dst=sup, src=b.call('ent.Army.get_supply', 1))
    fb.op('JSGte', a=sup, b=need, offset='end')
    fb.op('Sub', dst=dry, a=need, b=sup)
    fb.op('SDiv', dst=dry, a=dry, b=walk)
    fb.op('Mul', dst=dlim, a=b.call('ent.Entity.get_lifeRatio', 1), b=b.const('f64', DRY_DEATH_D))
    fb.op('JSLt', a=dry, b=dlim, offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_sup_doomed_fid'] = fid
    return fid


def sdrop_active(fb, b, cx, fac, a, yes, no):
    """Jump to `yes` when `fac` (or `a`'s owner when `fac is None`) has an active friendly Supply Drop
    (`DROP_ST_ACTIVE`) on `a`'s zone, else jump to `no`."""
    if fac is None:
        fac = b.call('ent.Entity.get_owner', a)
        fb.op('JNull', reg=fac, offset=no)
    ap, ds = fb.reg(cx.t('bool')), fb.reg(cx.t('i32'))
    fb.op('Bool', dst=ap, value=False)
    fb.op('Call3', dst=ds, fun=build_drop_state(cx), arg0=fac, arg1=a, arg2=ap)
    fb.op('JSGte', a=ds, b=b.const('i32', DROP_ST_ACTIVE), offset=yes)
    fb.op('JAlways', offset=no)


def build_worm_starving(cx):
    """aimod_worm_starving(a: ent.Army) -> bool: True when non-mech supply-using `a` is not gaining supply, has no
    active friendly Supply Drop (`DROP_ST_ACTIVE`), is off no-drain land (`nodrain_dist > 0`), and holds supply below
    `min(max(SUP_FLOOR_MIN, nodrain_dist * SUP_WALK + SUP_FLOOR_MARGIN), WORM_SUP_CAP * maxSupply)`. Cached."""
    fid = cx.__dict__.get('_sup_wstarve_fid')
    if fid is not None:
        return fid
    nd_fn, ds_fn = build_nodrain_dist(cx), build_drop_state(cx)
    fb = FB(cx, [cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', 0), offset='end')
    fb.op('JTrue', cond=b.call('ent.Army.isGainingSupply', 0), offset='end')
    ms = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ms, src=b.call('ent.Army.get_maxSupply', 0))
    fb.op('JSLte', a=ms, b=b.const('f64', 0), offset='end')
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=0)
    sf = b.call('ent.Entity.get_owner', se)
    fb.op('JNull', reg=sf, offset='end')
    ap, dst_st = fb.reg(cx.t('bool')), fb.reg(cx.t('i32'))
    fb.op('Bool', dst=ap, value=False)
    fb.op('Call3', dst=dst_st, fun=ds_fn, arg0=sf, arg1=0, arg2=ap)
    fb.op('JSGte', a=dst_st, b=b.const('i32', DROP_ST_ACTIVE), offset='end')
    d, fl, cap = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Call2', dst=d, fun=nd_fn, arg0=sf, arg1=se)
    fb.op('JSLte', a=d, b=b.const('f64', 0), offset='end')
    fb.op('Mul', dst=fl, a=d, b=_ratio(fb, b, SUP_WALK))
    fb.op('Add', dst=fl, a=fl, b=b.const('f64', SUP_FLOOR_MARGIN))
    fb.op('JSGte', a=fl, b=b.const('f64', SUP_FLOOR_MIN), offset='fl_ok')
    fb.op('Mov', dst=fl, src=b.const('f64', SUP_FLOOR_MIN))
    fb.label('fl_ok')
    fb.op('Mul', dst=cap, a=ms, b=_ratio(fb, b, WORM_SUP_CAP))
    fb.op('JSLte', a=fl, b=cap, offset='cap_ok')
    fb.op('Mov', dst=fl, src=cap)
    fb.label('cap_ok')
    fb.op('JSGte', a=b.call('ent.Army.get_supply', 0), b=fl, offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_sup_wstarve_fid'] = fid
    return fid
