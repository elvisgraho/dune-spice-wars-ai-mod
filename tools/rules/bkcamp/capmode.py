"""Base-kill campaign section: capture mode, the village-to-village campaign of a faction that has no plan (level 0).

Why (govlead 065454 / killplan 061533, 2026-12-18; user 2026-12-17 "gathering and waiting on enemy territory is usually
inefficient, most players have big stacks and just plow through, annexing or pushing base", "if the AI did nothing between 20 and
30k it clearly screwed up"): once the neutral villages were gone every faction left 40-66 % of its army time with no order, with
12-19 armies at the CP cap and Authority banked (Fremen, the leader, at the 500 cap for 44 days). The only code that walks a stack
to an enemy village and captures on the way, the muster's foothold / stepping-stone capture (`muster.py`: one pack, no waiting on
enemy ground, each capture is our land and a resupply stop), ran only for a plan member (level >= 1: `lead` / `accelerate` / `deny`
are level 0, rules/victory.py), whose reference point is the leader's main base.

What: a level-0 member whose free stack has stood idle (`CAP_ARMIES` free armies for `CAP_IDLE_T` s, or a capture of ours already
runs) and that is not on `deny` (a governor / CHOAM leader's counter is the council, no war) runs the SAME attrition capture as a
level-1 member, with a village as the reference point instead of the base: `ld` = the owner of the target village V, `be` = V,
`lo` (attrition only: no numbers, no phase, no go, no strike) and `cpm` (capture mode) set. muster.py then picks, per candidate, the
village within BC_FOOT_NEAR of V (V itself included: no base guns to stay out of, `cpm` skips FF_MIN) or any step nearer V
nearer V than our staging, inside the stack's supply reach (`_village_leg`: (max supply - BC_VIL_ARR) / SUP_U), affordable, past the
power test (free power >= BC_FF_K x (the at-war armies near it, at least the owner's armies in reach (aimod_owner_pw), + BC_FF_MIL)), and captures it as one pack (`footgo`, ArmySiege +
Annex). V's owner's villages rank before a third party's (BC_THIRD_KEY), the Supply Drop locks to the capture (`sdrop` reads
`bcfan`), and the next pass picks the next V: each capture extends our land, so the chain walks on.

V: the village of an at-war faction (not deep desert, attackable, not a main base's weight class: bases keep their own gates) that our
power can take now, with the smallest distance to our no-drain land (`aimod_ndland`), x CAP_LEAD_K for the consensus leader's (map
`bkl`: denial). Prefer a payable Annex or a free leader Liberate. An unaffordable village can still guide a stepping-stone
capture when no direct target qualifies, but cannot lock out a payable alternative. "Can take now" is the launch
gate's own reading (`siege.emit_fc_bar` / `emit_fc_ratio`: the forecast ratio against SIEGE_FC_ENTER, the same two numbers the Annex
pick's power drop reads), judged on a candidate only when it would beat the best so far and on the kept V every pass: no timer, no
memory (Fremen 125938 held Sadram, then Lardah, 600 s each with `run` false, 15-18 free armies and `footx` why 5: V was the nearest
village by distance only, ours 330-470k against theirs 0.6-1.3M; Built (135) kept those armies free, this keeps the mode from naming
the village). It is kept (map `bccv`) until it is ours, ownerless, at peace, unattackable, under the gate's bar, or CAP_STALE_T s old
with no capture of ours running (then the next best, the old one skipped once: a V that fails for another reason than power, the
walk's supply reach or a foothold that never starts). Nothing here touches a plan member, the base campaign's maps (`bcb`,
phase, go, strike), the denial / chain / reach readings (muster.py skips them under `cpm`), the base push (a plan level >= 1 never
enters this section) or neutral Annexes (vanilla keeps first call: only armies that stood free for CAP_IDLE_T s are taken, and the
muster claims them only for a capture that passed its Authority, reach and power tests).

Log `bcamp` act `cmode` (f, vd, tf, tgt V, n free armies, run 1 = a capture of ours runs), once per CAP_LOG_T s per faction."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.bkcamp.capkeep import nearest_nodrain_struct
from rules.join import _is_assassin
from rules.siegeforecast import emit_fc_bar, emit_fc_ratio, siege_window

CAP_ARMIES = 4       # free armies that make a stack (the CP cap is 12-19 armies; one big stack, not a pair)
CAP_IDLE_T = 120     # s the free stack stood idle before capture mode starts (vanilla's own launches take armies first)
CAP_STALE_T = 600    # s a target village holds with no capture of ours running before the next best replaces it
CAP_REPRICE_T = 30   # s between full alternative scans while only an indirect target is available
CAP_LEAD_K = 0.6     # the consensus leader's village counts this x its distance (denial; a guess)
CAP_LOG_T = 30       # s between `cmode` rows per faction
CAP_RUN_ABORT = 0.60   # abort an active capture when forecast ratio (committed + local + nearby free vs enemy) falls below this
CAP_KEEP_MIN_K = 0.65  # muster `siege_ours` abort floor: raw max(ffp, own_local) / live_threat below this drops the doomed foothold
CAP_REINF_R = 450      # radius of nearby free reinforcements counted when evaluating whether a running capture is viable
CAP_WIN_ETA = 35.0     # days: suppress level-0 `lead` cmode when our own non-military finish ETA is already this near
CAP_BEHIND_K = 1.15    # solo bait behind-base filter: reject when d(anc, be) < d(anc, ffc) and d(anc, be) + d(be, ffc) <= d(anc, ffc) * this
CAP_BEHIND_OWN = 120000  # ... unless we already hold >= this friendly power within LOCAL of ffc


def _clear_foothold(fb, b, cx, fac, tgt, ffbv=None, ffbt=None):
    """Drop `fac`'s active foothold claim and capmode village lock on `tgt` so surviving units retreat instead of feeding."""
    u = _uid('cfh')
    dfac = fb.dyn(fac)
    fb.op('JNull', reg=tgt, offset=u + 'd')
    dtgt = fb.dyn(tgt)
    # The power scan also checks secondary sieges. Losing one must not cancel a different
    # capture or erase a partner's village claim. Our departure is independent of the last claimant.
    launch = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_GO_V), dfac)
    fb.op('JNotEq', a=launch, b=dtgt, offset=u + 'active')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.FOOT_GO), dfac)
    fb.label(u + 'active')
    active = _global_map(fb, b, cx, bks.FOOT_ANNEX)
    held = b.call('haxe.ds.ObjectMap.get', active, dfac)
    fb.op('JNull', reg=held, offset=u + 'claim')
    fb.op('JNotEq', a=b.cast(held, 'ent.Entity'), b=tgt, offset=u + 'claim')
    b.call('haxe.ds.ObjectMap.remove', active, dfac)
    # A stepping stone can be lost while the campaign still has a different, viable objective.
    reference = _global_map(fb, b, cx, bks.CAP_VIL)
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', reference, dfac), b=dtgt, offset=u + 'claim')
    b.call('haxe.ds.ObjectMap.remove', reference, dfac)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.CAP_VIL_T), dfac)
    fb.label(u + 'claim')
    claims = ffbv if ffbv is not None else _global_map(fb, b, cx, bks.FOOT_CLAIM)
    owner = b.call('haxe.ds.ObjectMap.get', claims, dtgt)
    fb.op('JNull', reg=owner, offset=u + 'd')
    fb.op('JNotEq', a=b.cast(owner, 'ent.Faction'), b=fac, offset=u + 'd')
    b.call('haxe.ds.ObjectMap.remove', claims, dtgt)
    b.call('haxe.ds.ObjectMap.remove', ffbt if ffbt is not None else _global_map(fb, b, cx, bks.FOOT_CLAIM_T), dtgt)
    fb.label(u + 'd')


def release_raided_foothold(fb, b, cx, helpers, fac):
    """Reopen selection before a cached capture or departure can commit more armies to contesting a raid."""
    village = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.FOOT_ANNEX), fac, 'raid_clear', typ='ent.Structure')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', village), offset='raid_clear')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', village), b=fac, offset='raid_clear')
    _skip_raider_occupation(fb, b, fac, village, 'raid_release')
    fb.op('JAlways', offset='raid_clear')
    fb.label('raid_release')
    _clear_foothold(fb, b, cx, fac, village)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)),
                                          ('act', 'footraid'), ('tf', bks.tgt_kind(fb, b, cx, village)), ('tgt', village)])
    fb.label('raid_clear')


def mark_enemy_occupation(fb, b, cx, fac, village):
    """Track only an accepted Annex or Liberate, never an approach or a rejected order."""
    done = _uid('occ_mark')
    owner = b.call('ent.Entity.get_owner', village)
    fb.op('JNull', reg=owner, offset=done)
    fb.op('JEq', a=owner, b=fac, offset=done)
    for key, value in zip(bks.FOOT_OCC, (village, owner)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, key), fb.dyn(fac), fb.dyn(value))
    fb.label(done)


def _build_lost_occupation(cx, helpers):
    """Reopen selection once when our occupation and siege both end with the enemy still in possession."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('f64')], cx.t('ent.Entity'))
    b = B(fb)
    fac, t = 0, 1
    result = b.var_null('ent.Entity')
    target, owner = (_global_map(fb, b, cx, key) for key in bks.FOOT_OCC)
    df = fb.dyn(fac)
    village = _map_val(fb, b, cx, target, fac, 'end', typ='ent.Entity')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', village), offset='forget')
    previous = _map_val(fb, b, cx, owner, fac, 'forget', typ='ent.Faction')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', village), b=previous, offset='forget')
    sg = b.field(b.as_a(village, 'ent.Structure', 'forget'), 'siege')
    fb.op('JNull', reg=sg, offset='forget')
    fb.op('JEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset='end')
    fb.op('JEq', a=b.field(sg, 'besiegingFaction'), b=fac, offset='end')
    # Invalidate even a still-fresh departure. Only a current claim warrants changing the next pick.
    active = bks.active_foothold(fb, b, cx, fac, t, 'release')
    fb.op('JNotEq', a=active, b=village, offset='release')
    fb.op('Mov', dst=result, src=village)
    fb.label('release')
    _clear_foothold(fb, b, cx, fac, village)
    fb.label('forget')
    for m in (target, owner):
        b.call('haxe.ds.ObjectMap.remove', m, df)
    fb.op('JNull', reg=result, offset='end')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)),
                                          ('act', 'footlost'), ('tf', bks.tgt_kind(fb, b, cx, result)), ('tgt', result)])
    fb.label('end')
    fb.op('Ret', ret=result)
    return fb.build()


def lost_occupation(c):
    fid = c.cx.emit_once('lost_occupation', lambda cx: _build_lost_occupation(cx, c.helpers), c.new_ids)
    lost = c.fb.reg(c.cx.t('ent.Entity'))
    c.fb.op('Call2', dst=lost, fun=fid, arg0=c.fac, arg1=c.t)
    return lost


def _cap_run_abort(fb, b, cx, helpers, fac, fae, ctrl, free, fcr_out, th_out, abort_lbl):
    """Jump to `abort_lbl` when an active `bcfan` foothold `fae` faces live local enemy threat and our committed + local +
    nearby-free force falls below `CAP_RUN_ABORT` in battle forecast (Match #50 Annadak meatgrinder); falls through otherwise."""
    if 'threat' not in helpers or 'forecast' not in helpers:
        return
    u = _uid('cra')
    zero = b.const('f64', 0)
    fb.op('JNull', reg=fae, offset=u + 'ok')
    fb.op('Call3', dst=th_out, fun=helpers['threat'], arg0=fac, arg1=fae, arg2=b.const('f64', LOCAL))
    fb.op('JSLte', a=th_out, b=zero, offset=u + 'ok')  # uncontested capture never aborts
    cpa = _new_array(fb, b, cx)
    ords = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=ords)
    aio = b.field(ctrl, 'aiOrders')
    fb.op('JNull', reg=aio, offset=u + 'no')
    fb.op('Mov', dst=ords, src=b.field(aio, 'orders'))
    fb.label(u + 'no')
    my, mlen = _my_armies(fb, b, fac, u + 'ad')
    ctm = _global_map(fb, b, cx, bks.CAPTURE_TARGET)
    j, ok = fb.reg(cx.t('i32')), fb.reg(cx.t('bool'))
    d, lr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    ae = fb.reg(cx.t('ent.Entity'))
    f_crit, f_dep = _ratio(fb, b, LIFE_CRIT), _ratio(fb, b, BC_DEP_LIFE)
    f_at, f_reinf = b.const('f64', BC_DR_AT), b.const('f64', CAP_REINF_R)
    a = _army_loop(fb, b, my, mlen, j, u + 'al', u + 'ad')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u + 'al')
    fb.op('Mov', dst=lr, src=b.call('ent.Entity.get_lifeRatio', a))
    fb.op('JSLt', a=lr, b=f_crit, offset=u + 'al')
    ctv = b.call('haxe.ds.ObjectMap.get', ctm, fb.dyn(a))
    fb.op('JNull', reg=ctv, offset=u + 'nc')
    fb.op('SafeCast', dst=ae, src=ctv)
    fb.op('JEq', a=ae, b=fae, offset=u + 'add')
    fb.label(u + 'nc')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', a, fae))
    fb.op('JSLte', a=d, b=f_at, offset=u + 'add')
    fb.op('JSGt', a=d, b=f_reinf, offset=u + 'al')
    fb.op('JSLt', a=lr, b=f_dep, offset=u + 'al')
    fb.op('JNull', reg=ords, offset=u + 'al')
    fb.op('Call2', dst=ok, fun=free, arg0=a, arg1=ords)
    fb.op('JFalse', cond=ok, offset=u + 'al')
    fb.label(u + 'add')
    b.call('hl.types.ArrayObj.push', cpa, fb.dyn(a))
    fb.op('JAlways', offset=u + 'al')
    fb.label(u + 'ad')
    t_true = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_true, value=True)
    fb.op('CallN', dst=fcr_out, fun=helpers['forecast'],
          args=[fac, fae, b.const('f64', siege_window('Annex')), t_true, cpa])
    fb.op('JSLt', a=fcr_out, b=_ratio(fb, b, CAP_RUN_ABORT), offset=abort_lbl)
    fb.label(u + 'ok')


def _emit_behind_base_skip(cx, helpers):
    """Standalone HL helper `(fac, stg, be, ffc) -> bool` (own try/catch, 0 extra regs in `build_bk_campaign`):
    returns True when candidate `ffc` lies behind enemy base `be` as seen from our nearest no-drain structure to `ffc`
    (`nearest_nodrain_struct(fac, ffc, stg)`): `d(anc, be) < d(anc, ffc)` and `d(anc, be) + d(be, ffc) <= d(anc, ffc) *
    CAP_BEHIND_K`, unless we already besiege/occupy `ffc` or hold `own(fac, ffc, LOCAL) >= CAP_BEHIND_OWN`."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    fac, stg, be, ffc = 0, 1, 2, 3
    skip = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=be, offset='end')
    fb.op('JNull', reg=ffc, offset='end')
    fs = b.as_a(ffc, 'ent.Structure', 'bbs_ns')
    sg = b.field(fs, 'siege')
    fb.op('JNull', reg=sg, offset='bbs_ns')
    fb.op('JEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset='end')
    fb.op('JEq', a=b.field(sg, 'besiegingFaction'), b=fac, offset='end')
    fb.label('bbs_ns')
    anc = fb.reg(cx.t('ent.Entity'))
    nearest_nodrain_struct(fb, b, cx, fac, ffc, stg, anc)
    fb.op('JNull', reg=anc, offset='end')
    dsb, dsf, dbf, lim = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=dsb, src=b.call('ent.Entity.getDistTo', anc, be))
    fb.op('Mov', dst=dsf, src=b.call('ent.Entity.getDistTo', anc, ffc))
    fb.op('JSGte', a=dsb, b=dsf, offset='end')
    fb.op('Mov', dst=dbf, src=b.call('ent.Entity.getDistTo', be, ffc))
    fb.op('Add', dst=dsb, a=dsb, b=dbf)
    fb.op('Mul', dst=lim, a=dsf, b=_ratio(fb, b, CAP_BEHIND_K))
    fb.op('JSGt', a=dsb, b=lim, offset='end')
    if 'own' in helpers:
        owp = fb.reg(cx.t('f64'))
        no_a = fb.reg(cx.t('ent.Army'))
        fb.op('Null', dst=no_a)
        fb.op('Call4', dst=owp, fun=helpers['own'], arg0=fac, arg1=ffc, arg2=b.const('f64', LOCAL), arg3=no_a)
        fb.op('JSGte', a=owp, b=b.const('f64', CAP_BEHIND_OWN), offset='end')
    fb.op('Bool', dst=skip, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=skip)
    return fb.build()


def emit_behind_base_skip(fb, cx, helpers, fac, stg, be, ffc, skip_lbl, *, new_ids=None, tmp=None):
    """Call cached `_emit_behind_base_skip` (0 extra regs in caller with `tmp`); jump to `skip_lbl` when `ffc` lies
    behind `be` from our nearest no-drain structure without strong local friendly presence."""
    key = '_behind_base_skip'
    if key not in helpers:
        helpers[key] = _emit_behind_base_skip(cx, helpers)
    if new_ids is not None:
        new_ids.add(helpers[key])
    r = fb.reg(cx.t('bool')) if tmp is None else tmp
    fb.op('Call4', dst=r, fun=helpers[key], arg0=fac, arg1=stg, arg2=be, arg3=ffc)
    fb.op('JTrue', cond=r, offset=skip_lbl)


def _emit_foothold_keep(cx, helpers):
    """Standalone HL helper `(fac, ffv, ffp) -> bool` (own try/catch, 0 extra regs in `build_bk_campaign`):
    keeps `ffv` through minor power dips below `BC_FF_K` when EITHER (a) `fac` holds the siege/occupation of `ffv`
    (`besiegingFaction == fac` or `occupier == fac`), OR (b) `FOOT_ANNEX[fac] == ffv`, our departure for `ffv` is fresh
    (`0 <= age <= BC_FF_GO_T`), and `fac` has a live committed non-harvester capture unit (`CAPTURE_TARGET[a] == ffv`,
    `lifeRatio >= LIFE_CRIT`) within `BC_DR_AT` of `ffv` (launch hysteresis before `besiegingFaction` sets).
    Applies the meatgrinder circuit-breaker: keeps when `live_threat <= 0` or `max(ffp, own(fac, ffv, LOCAL)) >=
    CAP_KEEP_MIN_K * live_threat`; otherwise clears foothold (`_clear_foothold`) and returns False."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    fac, ffv, ffp = 0, 1, 2
    keep = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=keep, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=ffv, offset='end')
    fs = b.as_a(ffv, 'ent.Structure', 'fhk_go')
    sg = b.field(fs, 'siege')
    fb.op('JNull', reg=sg, offset='fhk_go')
    fb.op('JEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset='fhk_us')
    fb.op('JEq', a=b.field(sg, 'besiegingFaction'), b=fac, offset='fhk_us')
    fb.label('fhk_go')
    fav = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(fac))
    fb.op('JNull', reg=fav, offset='end')
    fae = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=fae, src=fav)
    fb.op('JNotEq', a=fae, b=ffv, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    fga = bks.foot_go_age(fb, b, cx, fac, ffv, b.field(st, 'time'), 'end')
    fb.op('JSGt', a=fga, b=b.const('f64', BC_FF_GO_T), offset='end')
    my, mlen = _my_armies(fb, b, fac, 'end')
    ctm = _global_map(fb, b, cx, bks.CAPTURE_TARGET)
    j = fb.reg(cx.t('i32'))
    f_crit, f_at = _ratio(fb, b, LIFE_CRIT), b.const('f64', BC_DR_AT)
    a = _army_loop(fb, b, my, mlen, j, 'fhk_al', 'end')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='fhk_al')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=f_crit, offset='fhk_al')
    ctv = b.call('haxe.ds.ObjectMap.get', ctm, fb.dyn(a))
    fb.op('JNull', reg=ctv, offset='fhk_al')
    fb.op('SafeCast', dst=fae, src=ctv)
    fb.op('JNotEq', a=fae, b=ffv, offset='fhk_al')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, ffv), b=f_at, offset='fhk_al')
    fb.label('fhk_us')
    if 'threat' not in helpers or 'own' not in helpers:
        fb.op('Bool', dst=keep, value=True)
        fb.op('JAlways', offset='end')
    else:
        lt, owp, bp = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Call3', dst=lt, fun=helpers['threat'], arg0=fac, arg1=ffv, arg2=b.const('f64', LOCAL))
        fb.op('JSLte', a=lt, b=b.const('f64', 0), offset='fhk_ok')  # uncontested always stays
        no_a = fb.reg(cx.t('ent.Army'))
        fb.op('Null', dst=no_a)
        fb.op('Call4', dst=owp, fun=helpers['own'], arg0=fac, arg1=ffv, arg2=b.const('f64', LOCAL), arg3=no_a)
        fb.op('Mov', dst=bp, src=ffp)
        fb.op('JSGte', a=bp, b=owp, offset='fhk_mx')
        fb.op('Mov', dst=bp, src=owp)
        fb.label('fhk_mx')
        fb.op('Mul', dst=lt, a=lt, b=_ratio(fb, b, CAP_KEEP_MIN_K))
        fb.op('JSGte', a=bp, b=lt, offset='fhk_ok')
        _clear_foothold(fb, b, cx, fac, ffv)
        fb.op('JAlways', offset='end')
        fb.label('fhk_ok')
        fb.op('Bool', dst=keep, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=keep)
    return fb.build()


def emit_foothold_keep(fb, b, cx, helpers, fac, ffv, ffp, ffh, ffbv, ffbt, keep, *, new_ids=None, tmp=None):
    """Muster foothold `siege_ours` + active `FOOT_GO` hold with meatgrinder circuit-breaker (cached standalone HL helper;
    0 extra regs in caller with `tmp`). Jumps to `keep` to retain `ffv`, or clears foothold and falls through if overwhelmed."""
    key = '_foothold_keep'
    if key not in helpers:
        helpers[key] = _emit_foothold_keep(cx, helpers)
    if new_ids is not None:
        new_ids.add(helpers[key])
    r = fb.reg(cx.t('bool')) if tmp is None else tmp
    fb.op('Call3', dst=r, fun=helpers[key], arg0=fac, arg1=ffv, arg2=ffp)
    fb.op('JTrue', cond=r, offset=keep)


def _cap_power(fb, b, cx, helpers, fac, s, se, weak):
    """Reject unavailable villages and those below the Annex launch bar. A forecast without sides is inconclusive."""
    ok = _uid('cpo')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset=weak)
    siege = b.field(s, 'siege')
    fb.op('JNull', reg=siege, offset=weak)
    for holder in (b.field(siege, 'besiegingFaction'), b.call('ent.comp.SiegeComponent.getOccupierFaction', siege)):
        clear = _uid('cap_clear')
        fb.op('JNull', reg=holder, offset=clear)
        fb.op('JNotEq', a=holder, b=fac, offset=weak)
        fb.label(clear)
    fct, fcr, fcbar, fco, fcth = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=fct, src=b.const('f64', siege_window('Annex')))
    emit_fc_bar(fb, b, cx, fac, None, fcbar)
    emit_fc_ratio(fb, b, cx, helpers, fac, se, fct, fcr, fco, fcth, ok)
    fb.op('JSLt', a=fcr, b=fcbar, offset=weak)
    fb.label(ok)


def _emit_capmode(fb, b, cx, helpers, fac, st, t, ctrl, free, ld, be, lo, cpm, npc, done, no):
    """Level-0 pass of `build_bk_campaign`: sets `ld` (Faction), `be` (Entity), `lo`, `cpm` and `npc` and jumps to `done` (the
    campaign's own base binding is skipped), or jumps to `no` (this pass has no capture mode). Fixed labels `cmd_*` (emitted once;
    the smoke test starts at `cmd_s`)."""
    u = 'cmd_'
    fb.label(u + 's')
    # 1. Level-0 responses that avoid offensive village-hopping: `deny` (council/market counter), `accelerate` (racing
    #    our own victory route after dropping PLAN_LEVEL to 0, Match #51 Hul-riyah), and `lead` when winning on a
    #    non-Hegemony route (CHOAM/Governor) or within CAP_WIN_ETA days. Clear stale CAP_* state on exit.
    ov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_RESP), fb.dyn(fac))
    fb.op('JNull', reg=ov, offset=u + 'r')
    vr = fb.reg(cx.t('String'))
    fb.op('Mov', dst=vr, src=b.cast(ov, 'String'))
    fb.op('JEq', a=b.call('String.__compare', vr, fb.dyn(fb.string('deny'))), b=b.const('i32', 0), offset=u + 'off')
    fb.op('JEq', a=b.call('String.__compare', vr, fb.dyn(fb.string('accelerate'))), b=b.const('i32', 0), offset=u + 'off')
    fb.op('JNotEq', a=b.call('String.__compare', vr, fb.dyn(fb.string('lead'))), b=b.const('i32', 0), offset=u + 'r')
    rtv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_NAME), fb.dyn(fac))
    fb.op('JNull', reg=rtv, offset=u + 'le')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(rtv, 'String'), fb.dyn(fb.string('heg'))), b=b.const('i32', 0), offset=u + 'off')
    fb.label(u + 'le')
    ceta = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), fac, u + 'r', dst=ceta)
    fb.op('JSGt', a=ceta, b=b.const('f64', CAP_WIN_ETA), offset=u + 'r')
    fb.label(u + 'off')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.CAP_VIL), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.CAP_VIL_T), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.CAP_IDLE), fb.dyn(fac))
    fb.op('JAlways', offset=no)
    fb.label(u + 'r')
    # 2. the opening keeps vanilla's first captures
    fb.op('JSLt', a=b.field(b.call('ent.Faction.getVillages', fac), 'length'), b=b.const('i32', EARLY_VILLAGES), offset=no)
    # 3. a capture of ours runs (map `bcfan` village, not ours yet, our claim on it fresh within FF_CLAIM_T: the muster's own test
    # `ocap`): capture mode holds, whatever the free count — unless live local enemy threat overwhelms our committed + nearby force
    run = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=run, value=False)
    afcr, ath = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=afcr, src=b.const('f64', 0))
    fb.op('Mov', dst=ath, src=b.const('f64', 0))
    fae = bks.active_foothold(fb, b, cx, fac, t, u + 'ni')
    _cap_run_abort(fb, b, cx, helpers, fac, fae, ctrl, free, afcr, ath, u + 'ab')
    fb.op('Bool', dst=run, value=True)
    fb.op('JAlways', offset=u + 'ni')
    fb.label(u + 'ab')
    _clear_foothold(fb, b, cx, fac, fae)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.CAP_IDLE), fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'cmabort'),
                                          ('tf', bks.tgt_kind(fb, b, cx, fae)), ('tgt', fae), ('fc%', afcr), ('th', ath)])
    fb.op('JAlways', offset=no)
    fb.label(u + 'ni')
    # 4. the free stack has stood idle CAP_IDLE_T s (the clock restarts whenever fewer than CAP_ARMIES armies are free)
    nf = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nf, src=b.const('i32', 0))
    fb.op('JTrue', cond=run, offset=u + 'tg')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset=no)
    my, mlen = _my_armies(fb, b, fac, no)
    j = fb.reg(cx.t('i32'))
    ok = fb.reg(cx.t('bool'))
    a = _army_loop(fb, b, my, mlen, j, u + 'al', u + 'ad')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u + 'al')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset=u + 'al')
    _is_assassin(fb, b, cx, a, u + 'al')
    fb.op('Call2', dst=ok, fun=free, arg0=a, arg1=orders)
    fb.op('JFalse', cond=ok, offset=u + 'al')
    fb.op('Incr', dst=nf)
    fb.op('JAlways', offset=u + 'al')
    fb.label(u + 'ad')
    cim = _global_map(fb, b, cx, bks.CAP_IDLE)
    fb.op('JSGte', a=nf, b=b.const('i32', CAP_ARMIES), offset=u + 'iv')
    b.call('haxe.ds.ObjectMap.remove', cim, fb.dyn(fac))
    fb.op('JAlways', offset=no)
    fb.label(u + 'iv')
    iage = _age(fb, b, cx, cim, fac, t, u + 'is')
    fb.op('JSLt', a=iage, b=b.const('f64', CAP_IDLE_T), offset=no)
    fb.op('JAlways', offset=u + 'tg')
    fb.label(u + 'is')  # first pass with a free stack: the clock starts
    b.call('haxe.ds.ObjectMap.set', cim, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset=no)
    # 5. the target village: the kept one while it still holds, else the best of the at-war factions' villages
    fb.label(u + 'tg')
    cvm, ctm = _global_map(fb, b, cx, bks.CAP_VIL), _global_map(fb, b, cx, bks.CAP_VIL_T)
    lead = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.LEADER), fb.dyn(st)), 'ent.Faction')
    au = _annex_authority(fb, b, ctrl)
    cur, skip, ce = (fb.reg(cx.t('ent.Entity')) for _ in range(3))
    fb.op('Null', dst=cur)
    fb.op('Null', dst=skip)
    cv = b.call('haxe.ds.ObjectMap.get', cvm, fb.dyn(fac))
    fb.op('JNull', reg=cv, offset=u + 'pk')
    fb.op('SafeCast', dst=cur, src=cv)
    fb.op('JNull', reg=cur, offset=u + 'pk')
    cow = b.call('ent.Entity.get_owner', cur)
    fb.op('JNull', reg=cow, offset=u + 'inv')
    fb.op('JEq', a=cow, b=fac, offset=u + 'inv')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, cow), offset=u + 'inv')
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', cur, fac), offset=u + 'inv')
    cst = b.as_a(cur, 'ent.Structure', u + 'inv')
    _skip_raider_occupation(fb, b, fac, cst, u + 'inv')
    fb.op('JTrue', cond=run, offset=u + 'use')  # a capture of ours runs: its armies are in the siege, the reading would call V weak
    _cap_power(fb, b, cx, helpers, fac, cst, cur, u + 'inv')  # under the gate's bar now: V is no target, the pick below judges the rest
    cage = _age(fb, b, cx, ctm, fac, t, u + 'pk')
    fb.op('JSLt', a=cage, b=b.const('f64', CAP_STALE_T), offset=u + 'price')
    fb.op('Mov', dst=skip, src=cur)  # held CAP_STALE_T s with no capture: the next best, this one skipped
    # If there is no replacement, skip for one pass, not forever.
    b.call('haxe.ds.ObjectMap.remove', cvm, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', ctm, fb.dyn(fac))
    fb.op('JAlways', offset=u + 'pk')
    fb.label(u + 'price')
    fb.op('JEq', a=cow, b=lead, offset=u + 'use')
    fb.op('JSLte', a=_annex_cost(fb, b, cx, cst, fac), b=au, offset=u + 'use')
    _throttle(fb, b, cx, 'bccprice', fac, CAP_REPRICE_T, u + 'use')
    fb.op('JAlways', offset=u + 'scan')
    fb.label(u + 'inv')
    fb.label(u + 'pk')
    fb.op('Null', dst=cur)
    fb.label(u + 'scan')
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=no)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    bkey, key = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bkey, src=b.const('f64', 1 << 20))
    best = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=best)
    fallback = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fallback, value=True)
    b.loop_head(u + 'vl')
    fb.op('JSGte', a=k, b=b.field(vl, 'length'), offset=u + 'vd')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=s, offset=u + 'vl')
    fb.op('Mov', dst=ce, src=s)
    vo = b.call('ent.Entity.get_owner', ce)
    fb.op('JNull', reg=vo, offset=u + 'vl')
    fb.op('JEq', a=vo, b=fac, offset=u + 'vl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, vo), offset=u + 'vl')
    fb.op('JEq', a=ce, b=skip, offset=u + 'vl')
    vz = b.call('ent.Entity.get_zone', ce)
    fb.op('JNull', reg=vz, offset=u + 'vl')
    fb.op('JTrue', cond=b.call('ent.Zone.isDeepDesert', vz), offset=u + 'vl')
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', ce, fac), offset=u + 'vl')
    fb.op('Call2', dst=key, fun=helpers['ndland'], arg0=fac, arg1=ce)
    # A leader village has the same zero-Authority fallback as muster. Only compare
    # distances inside one affordability class, and forecast only potential winners.
    indirect = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=indirect, value=False)
    fb.op('JNotEq', a=vo, b=lead, offset=u + 'nl')
    fb.op('Mul', dst=key, a=key, b=_ratio(fb, b, CAP_LEAD_K))
    fb.op('JAlways', offset=u + 'direct')
    fb.label(u + 'nl')
    fb.op('JTrue', cond=fallback, offset=u + 'quote')
    fb.op('JSGte', a=key, b=bkey, offset=u + 'vl')
    fb.label(u + 'quote')
    fb.op('JSLte', a=_annex_cost(fb, b, cx, s, fac), b=au, offset=u + 'direct')
    fb.op('JNotNull', reg=cur, offset=u + 'vl')  # reprice only to replace a viable fallback with a direct capture
    fb.op('JFalse', cond=fallback, offset=u + 'vl')
    fb.op('Bool', dst=indirect, value=True)
    fb.op('JAlways', offset=u + 'dist')
    fb.label(u + 'direct')
    fb.op('JTrue', cond=fallback, offset=u + 'power')
    fb.label(u + 'dist')
    fb.op('JSGte', a=key, b=bkey, offset=u + 'vl')
    fb.label(u + 'power')
    _skip_raider_occupation(fb, b, fac, s, u + 'vl')
    _cap_power(fb, b, cx, helpers, fac, s, ce, u + 'vl')  # only a candidate that would be the pick is judged
    fb.op('Mov', dst=fallback, src=indirect)
    fb.op('Mov', dst=bkey, src=key)
    fb.op('Mov', dst=best, src=ce)
    fb.op('JAlways', offset=u + 'vl')
    fb.label(u + 'vd')
    fb.op('JNotNull', reg=best, offset=u + 'set')
    fb.op('JNull', reg=cur, offset=no)
    fb.op('JAlways', offset=u + 'use')  # retain the indirect target's original stale clock
    fb.label(u + 'set')
    fb.op('Mov', dst=cur, src=best)
    b.call('haxe.ds.ObjectMap.set', cvm, fb.dyn(fac), fb.dyn(cur))
    b.call('haxe.ds.ObjectMap.set', ctm, fb.dyn(fac), fb.dyn(t))
    # 6. the capture's reference point: V, its owner, attrition only, no base binding, never at peace (V's owner is at war)
    fb.label(u + 'use')
    fb.op('Mov', dst=be, src=cur)
    fb.op('Mov', dst=ld, src=b.call('ent.Entity.get_owner', cur))
    fb.op('Bool', dst=lo, value=True)
    fb.op('Bool', dst=cpm, value=True)
    fb.op('Bool', dst=npc, value=False)
    _throttle(fb, b, cx, 'bccml', fac, CAP_LOG_T, u + 'lg')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'cmode'),
                                          ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('n', fb.dyn(nf)), ('run', run)])
    fb.label(u + 'lg')
    fb.op('JAlways', offset=done)
