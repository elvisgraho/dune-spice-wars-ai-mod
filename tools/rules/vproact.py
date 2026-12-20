"""Proactive 1-by-1 base-kill targeting (extracted from rules/victory.py, EARLY-PRESSURE Stage 3A).

Runs when a faction has no real victory deadline (Domination-only, no consensus leader, or leading with no rival):
- Preserves a half-dead sticky incumbent (`lifeRatio <= vp_close`) and counters any detected assassin immediately.
- Validates `P_POST` / `PM_POST` / `GF_POST` against the incumbent's bound base (`P_POST_B`), freshness
  (`P_POST_T <= BC_D_FRESH`), inactive campaign phase (`PHASE < 1`), and absence of recent `GO`/`STRIKE`
  (`< PROACTIVE_STALL_T`), and recognizes active village siege progress (`spv[fac]` owned by `ot` with
  `siege.besiegingFaction == fac`) before declaring a stall.
- On stall, records a `V_STALL_SKIP` cooldown (`PROACTIVE_STALL_T - 5` s to absorb tick jitter) for `ot` and re-picks
  across all legal enemies (not locked to strictly closer bases), releasing cleanly to `none`/`lead` when no legal
  replacement exists.
- On a fresh pick (`stall == False`), avoids locking onto a guaranteed-`gfar` far target (`act_ok == 0`,
  `bdist > FRONT_R`) when a closer living non-self enemy exists (e.g. on a short Peace grace period).
- Ranks legal candidates by actionability first (living non-main-base village within `FRONT_R`), then main-base
  distance (`_base_dist` with `get_mainBase` fallback), then lowest fog-visible `fpow`."""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules import bkstate as bks
from rules.pairs import _reasons

PROACTIVE_START = 10      # living combat armies (non-militia, non-harvester) to launch a proactive 1-by-1 base kill
PROACTIVE_KEEP = 5        # ... to keep an already-active proactive base kill on a living target across battle losses
PROACTIVE_MIN_STRUCTS = 7 # minimum owned structures to launch a fresh proactive base kill (null-safe if absent)
PROACTIVE_STALL_HP = 0.95 # sticky proactive target still above this life ratio can trigger the gfar stall breaker
PROACTIVE_STALL_T = 300   # s on an undamaged sticky proactive target with fresh P > 0 and Pm <= 0 before stall-skip


def _own_combat_count(fb, b, cx, fac):
    """i32 register: count of `fac`'s living non-militia, non-harvester combat armies (transported included so worm/shuttle
    transit does not flicker readiness; null/missing `armies` returns 0 cleanly)."""
    cnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    done, lp = _uid('occ'), _uid('ocl')
    arr, alen = _my_armies(fb, b, fac, done)
    i = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, arr, alen, i, lp, done, transported=True)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=lp)
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset=lp)
    fb.label(done)
    return cnt


def _proactive_target(fb, b, cx, helpers, fac, st, vtgt, vdid, t, dst, no, vp_close=0.55):
    """Select a proactive 1-by-1 base-kill target into `dst` (ent.Faction) and fall through; jump to `no` when `fac`
    lacks military readiness or has no legal replacement.
    1. Sticky incumbent check (`bkv >= 2` on a living `vtgt != fac` with `get_mainBase != null`, down to `PROACTIVE_KEEP`
       combat armies): if the incumbent base is already heavily damaged (`lifeRatio <= vp_close`), finish the kill.
    2. Active-assassination counter-target override: if `fac.stateData.assassinationDetected[0]` is a living enemy
       (`!= fac`, `get_mainBase != null`), target it immediately.
    3. Sticky incumbent hold & validated stall breaker: keep sticky incumbent `ot` while alive unless its base is still
       near full HP (`lifeRatio > PROACTIVE_STALL_HP`), we have been on `ot` for at least `PROACTIVE_STALL_T` s, no
       active village siege against `ot` is underway (`spv[fac]`), and a fresh (`<= BC_D_FRESH`) base-bound
       (`P_POST_B == ot_be`) reading reports `P_POST > 0` and `PM_POST <= 0`. On stall, stamp `V_STALL_SKIP[fac][ot] = t`
       and search legal alternatives (at `PROACTIVE_KEEP`, no maturity gate), releasing cleanly (`no`) if none exist.
    4. Otherwise require `PROACTIVE_START` combat armies and `fac.structures.array.length >= PROACTIVE_MIN_STRUCTS`
       (null-safe if `structures` absent), then pick the best legal, non-stall-skipped living enemy ranked by
       `(act_ok DESC, dist ASC, fpow ASC)`."""
    u = _uid('pro')
    own_mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=own_mb, offset=no)
    cnt = _own_combat_count(fb, b, cx, fac)
    fb.op('JSLt', a=cnt, b=b.const('i32', PROACTIVE_KEEP), offset=no)
    ot = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=ot)
    ot_mb = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=ot_mb)
    ot_lr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ot_lr, src=b.const('f64', 1))
    stall = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=stall, value=False)
    own_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=own_e, src=own_mb)
    xe = fb.reg(cx.t('ent.Entity'))
    bks.plan_level_below(fb, b, cx, fac, 2, u + 'asn')
    otv = b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac))
    fb.op('JNull', reg=otv, offset=u + 'asn')
    ot0 = b.cast(otv, 'ent.Faction')
    fb.op('JEq', a=ot0, b=fac, offset=u + 'asn')
    ot_mb0 = b.call('ent.Faction.get_mainBase', ot0)
    fb.op('JNull', reg=ot_mb0, offset=u + 'asn')
    fb.op('Mov', dst=ot, src=ot0)
    fb.op('Mov', dst=ot_mb, src=ot_mb0)
    fb.op('Mov', dst=ot_lr, src=b.call('ent.Entity.get_lifeRatio', ot_mb))
    fb.op('JSGt', a=ot_lr, b=_ratio(fb, b, vp_close), offset=u + 'asn')
    fb.op('Mov', dst=dst, src=ot)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'asn')
    det = b.cast(fb.get(fac, 'stateData', 'assassinationDetected', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=det, offset=u + 'stk')
    fb.op('JSLte', a=b.field(det, 'length'), b=b.const('i32', 0), offset=u + 'stk')
    att = b.cast(b.call('hl.types.ArrayObj.getDyn', det, b.const('i32', 0)), 'ent.Faction')
    fb.op('JNull', reg=att, offset=u + 'stk')
    fb.op('JEq', a=att, b=fac, offset=u + 'stk')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', att), offset=u + 'stk')
    fb.op('Mov', dst=dst, src=att)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'stk')
    fb.op('JNull', reg=ot, offset=u + 'new')
    fb.op('JSLte', a=ot_lr, b=_ratio(fb, b, PROACTIVE_STALL_HP), offset=u + 'keep')
    did_i = fb.reg(cx.t('i32'))
    _map_val(fb, b, cx, vdid, fac, u + 'keep', dst=did_i, typ='i32')
    age = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=age, src=did_i)
    fb.op('Sub', dst=age, a=t, b=age)
    fb.op('JSLt', a=age, b=b.const('f64', PROACTIVE_STALL_T), offset=u + 'keep')
    # Active village siege/occupation against `ot` is real progress: keep incumbent.
    spv_raw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spv'), fb.dyn(fac))
    fb.op('JNull', reg=spv_raw, offset=u + 'nvs')
    pvs = b.cast(spv_raw, 'ent.Structure')
    fb.op('JNull', reg=pvs, offset=u + 'nvs')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', pvs), b=ot, offset=u + 'nvs')
    psg = b.field(pvs, 'siege')
    fb.op('JNull', reg=psg, offset=u + 'nvs')
    fb.op('JEq', a=b.field(psg, 'besiegingFaction'), b=fac, offset=u + 'keep')
    fb.label(u + 'nvs')
    # Active campaign phase (1=muster, 2=go/strike, 3=regroup) or recent go/strike (< PROACTIVE_STALL_T) is NOT stalled.
    ot_be = bks.camp_base(fb, b, cx, fac, ot, u + 'keep')
    phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(ot_be))
    fb.op('JNull', reg=phv, offset=u + 'nph')
    phi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=phi, src=phv)
    fb.op('JSGte', a=phi, b=b.const('i32', 1), offset=u + 'keep')
    fb.label(u + 'nph')
    go_age = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, bks.GO), ot_be, t, u + 'ngo', dst=go_age)
    fb.op('JSLt', a=go_age, b=b.const('f64', PROACTIVE_STALL_T), offset=u + 'keep')
    fb.label(u + 'ngo')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.STRIKE), ot_be, t, u + 'nstr', dst=go_age)
    fb.op('JSLt', a=go_age, b=b.const('f64', PROACTIVE_STALL_T), offset=u + 'keep')
    fb.label(u + 'nstr')
    # Validate that P_POST / PM_POST belong to `ot`'s campaign base and are fresh (<= BC_D_FRESH).
    ppb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.P_POST_B), fb.dyn(fac))
    fb.op('JNotEq', a=ppb, b=fb.dyn(ot_be), offset=u + 'keep')
    ppt = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, bks.P_POST_T), fac, t, u + 'keep', dst=ppt)
    fb.op('JSGt', a=ppt, b=b.const('f64', bks.BC_D_FRESH), offset=u + 'keep')
    pv = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.P_POST), fac, u + 'keep', dst=pv)
    fb.op('JSLte', a=pv, b=b.const('f64', 0), offset=u + 'keep')
    pmv = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PM_POST), fac, u + 'keep', dst=pmv)
    fb.op('JSGt', a=pmv, b=b.const('f64', 0), offset=u + 'keep')
    # Confirm gfar caused Pm == 0: explicit GF_POST <= 0 (always written with P_POST in live games) means transient
    # busy/flee/heal/resupply rather than gfar -> keep incumbent (absent/null falls through for minimal fixtures).
    gfv = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.GF_POST), fac, u + 'ngf', dst=gfv)
    fb.op('JSLte', a=gfv, b=b.const('f64', 0), offset=u + 'keep')
    fb.label(u + 'ngf')
    fb.op('Bool', dst=stall, value=True)
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, bks.V_STALL_SKIP, fac), fb.dyn(ot), fb.dyn(t))
    fb.op('JAlways', offset=u + 'pick')
    fb.label(u + 'keep')
    fb.op('Mov', dst=dst, src=ot)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'new')
    fb.op('JSLt', a=cnt, b=b.const('i32', PROACTIVE_START), offset=no)
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=u + 'pick')
    fb.op('JSLt', a=b.field(sts, 'length'), b=b.const('i32', PROACTIVE_MIN_STRUCTS), offset=no)
    fb.label(u + 'pick')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=no)
    skm = _fac_map(fb, b, cx, bks.V_STALL_SKIP, fac)
    own_sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    rnames = _reasons(cx)
    ok_suc = b.const('i32', rnames.index('Success'))
    ok_res = b.const('i32', rnames.index('MissingResources'))
    dip = b.field(st, 'diplomacy')
    front_r = b.const('f64', FRONT_R)
    best = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=best)
    bpw, bdist = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bpw, src=b.const('f64', 0))
    fb.op('Mov', dst=bdist, src=b.const('f64', 0))
    bact, act_ok, cki = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=bact, src=b.const('i32', 0))
    i, vi, mi = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    xf = fb.reg(cx.t('ent.Faction'))
    pw, dist, skt, vd, min_dist = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=min_dist, src=b.const('f64', 1 << 30))
    ve, me = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(u + 'lp')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset=u + 'ld')
    fb.op('Mov', dst=xf, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=xf, offset=u + 'lp')
    fb.op('JEq', a=xf, b=fac, offset=u + 'lp')
    fb.op('JFalse', cond=stall, offset=u + 'not')
    fb.op('JEq', a=xf, b=ot, offset=u + 'lp')
    fb.label(u + 'not')
    # Stall-skip cooldown (`V_STALL_SKIP[fac][xf]`, PROACTIVE_STALL_T - 5 s to absorb tick jitter).
    _age(fb, b, cx, skm, xf, t, u + 'nsk', dst=skt)
    fb.op('JSLt', a=skt, b=b.const('f64', PROACTIVE_STALL_T - 5), offset=u + 'lp')
    fb.label(u + 'nsk')
    xmb = b.call('ent.Faction.get_mainBase', xf)
    fb.op('JNull', reg=xmb, offset=u + 'lp')
    # Compute base distance for every living non-self enemy before legality so `min_dist` sees Peace-grace neighbors.
    fb.op('Mov', dst=dist, src=_base_dist(fb, b, xmb, fac))
    fb.op('JSLt', a=dist, b=b.const('f64', 1 << 29), offset=u + 'bd')
    fb.op('Mov', dst=xe, src=xmb)
    fb.op('Mov', dst=dist, src=b.call('ent.Entity.getDistTo', own_e, xe))
    fb.label(u + 'bd')
    fb.op('JSGte', a=dist, b=min_dist, offset=u + 'nmd')
    fb.op('Mov', dst=min_dist, src=dist)
    fb.label(u + 'nmd')
    # Legality: already at war, or checkDeclareWar in {Success, MissingResources} (null-safe when diplomacy absent).
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, xf), offset=u + 'leg')
    fb.op('JNull', reg=dip, offset=u + 'leg')
    ck = b.call('logic.state.DiplomacyManager.checkDeclareWar', dip, fac, xf)
    fb.op('JNull', reg=ck, offset=u + 'leg')
    fb.op('EnumIndex', dst=cki, value=ck)
    fb.op('JEq', a=cki, b=ok_suc, offset=u + 'leg')
    fb.op('JNotEq', a=cki, b=ok_res, offset=u + 'lp')
    fb.label(u + 'leg')
    # Actionability (`act_ok`): 1 if `xf` holds a living non-main-base village within FRONT_R of our base/land, else 0.
    fb.op('Mov', dst=act_ok, src=b.const('i32', 0))
    xst = b.cast(fb.get(xf, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=xst, offset=u + 'actd')
    fb.op('Mov', dst=vi, src=b.const('i32', 0))
    b.loop_head(u + 'vl')
    fb.op('JSGte', a=vi, b=b.field(xst, 'length'), offset=u + 'actd')
    vs = b.cast(b.call('hl.types.ArrayObj.getDyn', xst, vi), 'ent.Structure')
    fb.op('Incr', dst=vi)
    fb.op('JNull', reg=vs, offset=u + 'vl')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', vs), offset=u + 'vl')
    fb.op('Mov', dst=ve, src=vs)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ve), offset=u + 'vl')
    vz = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=vz, offset=u + 'vzo')
    fb.op('JNotEq', a=b.field(vz, 'owner'), b=xf, offset=u + 'vl')
    fb.label(u + 'vzo')
    fb.op('Mov', dst=vd, src=_base_dist(fb, b, vs, fac))
    fb.op('JSLt', a=vd, b=b.const('f64', 1 << 29), offset=u + 'vbd')
    fb.op('Mov', dst=vd, src=b.call('ent.Entity.getDistTo', own_e, ve))
    fb.label(u + 'vbd')
    fb.op('JSLte', a=vd, b=front_r, offset=u + 'act1')
    fb.op('JNull', reg=own_sts, offset=u + 'vl')
    fb.op('Mov', dst=mi, src=b.const('i32', 0))
    b.loop_head(u + 'ml')
    fb.op('JSGte', a=mi, b=b.field(own_sts, 'length'), offset=u + 'vl')
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', own_sts, mi), 'ent.Structure')
    fb.op('Incr', dst=mi)
    fb.op('JNull', reg=ms, offset=u + 'ml')
    fb.op('Mov', dst=me, src=ms)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', me), offset=u + 'ml')
    mz = b.call('ent.Entity.get_zone', me)
    fb.op('JNull', reg=mz, offset=u + 'ml')
    fb.op('JNotEq', a=b.field(mz, 'owner'), b=fac, offset=u + 'ml')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ve, me), b=front_r, offset=u + 'act1')
    fb.op('JAlways', offset=u + 'ml')
    fb.label(u + 'act1')
    fb.op('Mov', dst=act_ok, src=b.const('i32', 1))
    fb.label(u + 'actd')
    fb.op('Call2', dst=pw, fun=helpers['fpow'], arg0=xf, arg1=fac)
    fb.op('JNull', reg=best, offset=u + 'take')
    fb.op('JSLt', a=act_ok, b=bact, offset=u + 'lp')
    fb.op('JSGt', a=act_ok, b=bact, offset=u + 'take')
    fb.op('JSGt', a=dist, b=bdist, offset=u + 'lp')
    fb.op('JSLt', a=dist, b=bdist, offset=u + 'take')
    fb.op('JSGte', a=pw, b=bpw, offset=u + 'lp')
    fb.label(u + 'take')
    fb.op('Mov', dst=best, src=xf)
    fb.op('Mov', dst=bact, src=act_ok)
    fb.op('Mov', dst=bpw, src=pw)
    fb.op('Mov', dst=bdist, src=dist)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'ld')
    fb.op('JNull', reg=best, offset=no)
    # Fresh pick: don't lock onto a guaranteed-gfar far target (`bact == 0`, `bdist > FRONT_R`) when a closer living
    # enemy exists (e.g. on a short Peace grace period).
    fb.op('JTrue', cond=stall, offset=u + 'use')
    fb.op('JNotEq', a=bact, b=b.const('i32', 0), offset=u + 'use')
    fb.op('JSLte', a=bdist, b=front_r, offset=u + 'use')
    fb.op('JSLt', a=min_dist, b=bdist, offset=no)
    fb.label(u + 'use')
    fb.op('Mov', dst=dst, src=best)
    fb.label(u + 'ok')
