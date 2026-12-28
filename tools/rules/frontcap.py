"""Unified front-capacity war budget and secondary-front peace consolidation (Step 31b Pillar 3).

Provides three standalone cached HL helpers so every war-opening path (`pairs.py`, `dmz.py`, `vproact.py`,
`reputation.py`) shares one FoW-safe power/front budget without inflating caller stack frames:
- `build_spare_pw(cx, helpers)` -> `aimod_spare_pw(fac) -> f64`: `mp - max(home_need, war_epw * 0.85)` where
  distant cold wars (`d_land > FRONT_R` and `!aimod_war_active`) discount enemy `fpow` x0.50.
- `build_front_budget(cx, helpers)` -> `aimod_front_budget(fac, victim, urgency) -> i32`:
  returns `FC_ALLOW (1)` or denial `<= 0` for `FC_URG_VOL (0)`, `FC_URG_SEC (1)`, `FC_URG_PRIM (2)`.
- `build_front_peace(cx, helpers, stance)` -> `aimod_front_peace(mil, dt) -> void`:
  proposes `PK_CONSOL` to the best secondary at-war enemy when `active_wars >= 2` without overwhelming 2-front power.
- `build_consol_buf(cx)` -> `aimod_consol_buf(fac) -> f64`:
  shared Influence buffer (`FC_CONSOL_CAMP_BUF` while `PLAN_LEVEL[fac] >= 1`, else `FC_CONSOL_INF_BUF`) for both
  `frontcap.py` and `pairs.py` (`PK_CONSOL`).
"""
from rules.common import *  # noqa: F401,F403
from rules.armyclaims import _bk_target, _bk_target2
from rules import bkstate as bks
from rules.councilobj import inf_reserve
from rules.pairs import _pair_map, _pact_quote, propose, PK_CONSOL, ST_LEADER
from rules.vgate import vanilla_gate

FC_URG_VOL = 0
FC_URG_SEC = 1
FC_URG_PRIM = 2

FC_ALLOW = 1
FC_DENY_CRISIS = -1
FC_DENY_POWER = -2
FC_DENY_FRONTS = -3
FC_DENY_REACH = -4

FC_T = 10
FC_COLD_DISC = 0.50       # distant cold war enemy power discount
FC_WAR_W = 0.85           # committed war-power reserve factor in spare_pw
FC_VOL_FREMEN_K = 0.75    # active_wars == 0 spare_pw / ep floor for Fremen
FC_VOL_BASE_K = 0.85      # active_wars == 0 spare_pw / ep floor for Great Houses
FC_VOL_REACH = 900.0      # active_wars == 0 voluntary reach ceiling (FRONT_R * 1.5)
FC_SEC_ETA_D = 45.0       # active_wars == 1 urgent V_TGT2 finish horizon (days)
FC_SEC_SPARE_K = 1.10     # active_wars == 1 FC_URG_SEC spare_pw / ep floor
FC_VOL2_SPARE_K = 1.60    # active_wars == 1 voluntary overmatch spare_pw / ep floor
FC_VOL2_TOT_K = 1.35      # active_wars == 1 voluntary overmatch mp / (war_epw + ep) floor
FC_CRISIS_ETA_D = 15.0    # active_wars >= 2 imminent close crisis finish horizon (days)
FC_CRISIS_SPARE_K = 0.85  # active_wars >= 2 imminent close crisis spare_pw / ep floor
FC_COLD2_ETA_D = 25.0     # active_wars == 2 urgent V_TGT2 finish horizon (days) when >= 1 existing war is cold
FC_COLD2_OVER_K = 2.0     # active_wars == 2 cold-war V_TGT2 overmatch floor (mp >= ep * 2.0)
FC_OVER_WAR_K = 1.50      # overwhelming 2-front power threshold (mp >= war_epw * 1.50)
FC_OVER_SPARE_K = 0.25    # ... and spare_pw >= mp * 0.25
FC_CONSOL_INF_BUF = 30.0  # Influence buffer kept above inf_reserve when proposing PK_CONSOL
FC_CONSOL_CAMP_BUF = 10.0  # ... relaxed during active leader campaign (PLAN_LEVEL >= 1) to close secondary wars
FC_CONSOL_RIV_ETA = 40.0   # days: bkrv secondary enemy with REAL_ETA > 40d (or absent) is not an imminent threat
FC_LOG_T = 30


def _emit_faction_dist(fb, b, cx, land_fn, fac, target_f, dst, out_anchor=None):
    """dst (f64) = min distance from any living structure of `target_f` on `target_f`'s zone (or its mainBase)
    to `fac`'s land (`aimod_land`), or 1e9 when none exists. Writes closest entity to `out_anchor` when given."""
    u = _uid('fcd')
    fb.op('Mov', dst=dst, src=b.const('f64', 1 << 30))
    if out_anchor is not None:
        fb.op('Null', dst=out_anchor)
    fb.op('JNull', reg=target_f, offset=u + 'end')
    d = fb.reg(cx.t('f64'))
    se = fb.reg(cx.t('ent.Entity'))
    mb = b.call('ent.Faction.get_mainBase', target_f)
    fb.op('JNull', reg=mb, offset=u + 'st')
    fb.op('Mov', dst=se, src=mb)
    fb.op('Call2', dst=dst, fun=land_fn, arg0=fac, arg1=se)
    if out_anchor is not None:
        fb.op('Mov', dst=out_anchor, src=se)
    fb.label(u + 'st')
    sts = b.cast(fb.get(target_f, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=u + 'end')
    si = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    b.loop_head(u + 'lp')
    fb.op('JSGte', a=si, b=b.field(sts, 'length'), offset=u + 'end')
    s = b.as_a(b.call('hl.types.ArrayObj.getDyn', sts, si), 'ent.Structure', u + 'nx')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', s), offset=u + 'nx')
    sz = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=sz, offset=u + 'nx')
    fb.op('JNotEq', a=b.field(sz, 'owner'), b=target_f, offset=u + 'nx')
    fb.op('Mov', dst=se, src=s)
    fb.op('Call2', dst=d, fun=land_fn, arg0=fac, arg1=se)
    fb.op('JSGte', a=d, b=dst, offset=u + 'nx')
    fb.op('Mov', dst=dst, src=d)
    if out_anchor is not None:
        fb.op('Mov', dst=out_anchor, src=se)
    fb.label(u + 'nx')
    fb.op('Incr', dst=si)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'end')


def _emit_war_load(fb, b, cx, st, fac, fpow_fn, home_fn, land_fn, war_act_fn, out_nw, out_wepw, out_mp, out_spare,
                   out_cold=None):
    """Compute `(active_wars, war_epw, mp, spare_pw)` for `fac` using 100% FoW-safe public reads.
    Distant cold wars (`d_land > FRONT_R` and `!aimod_war_active`) discount enemy `fpow` by `FC_COLD_DISC`.
    When `out_cold` (i32 reg) is given, also counts existing wars where `!aimod_war_active(fac, xf)`."""
    u = _uid('fcl')
    f64, i32 = cx.t('f64'), cx.t('i32')
    zero = b.const('f64', 0)
    fb.op('Mov', dst=out_nw, src=b.const('i32', 0))
    if out_cold is not None:
        fb.op('Mov', dst=out_cold, src=b.const('i32', 0))
    fb.op('Mov', dst=out_wepw, src=zero)
    fb.op('Call2', dst=out_mp, fun=fpow_fn, arg0=fac, arg1=fac)
    hneed = fb.reg(f64)
    fb.op('Call2', dst=hneed, fun=home_fn, arg0=fac, arg1=b.const('f64', HOME_R))
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=u + 'calc')
    xi = fb.reg(i32)
    xf = fb.reg(cx.t('ent.Faction'))
    xpw, xd = fb.reg(f64), fb.reg(f64)
    wa = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=xi, src=b.const('i32', 0))
    b.loop_head(u + 'lp')
    fb.op('JSGte', a=xi, b=b.field(facs, 'length'), offset=u + 'calc')
    fb.op('Mov', dst=xf, src=b.as_a(b.call('hl.types.ArrayObj.getDyn', facs, xi), 'ent.Faction', u + 'nx'))
    fb.op('JEq', a=xf, b=fac, offset=u + 'nx')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', xf), offset=u + 'nx')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, xf), offset=u + 'nx')
    fb.op('Incr', dst=out_nw)
    fb.op('Call2', dst=xpw, fun=fpow_fn, arg0=xf, arg1=fac)
    _emit_faction_dist(fb, b, cx, land_fn, fac, xf, xd)
    if out_cold is not None:
        fb.op('Call2', dst=wa, fun=war_act_fn, arg0=fac, arg1=xf)
        fb.op('JTrue', cond=wa, offset=u + 'add')
        fb.op('Incr', dst=out_cold)
        fb.op('JSLte', a=xd, b=b.const('f64', FRONT_R), offset=u + 'add')
        fb.op('Mul', dst=xpw, a=xpw, b=_ratio(fb, b, FC_COLD_DISC))
    else:
        fb.op('JSLte', a=xd, b=b.const('f64', FRONT_R), offset=u + 'add')
        fb.op('Call2', dst=wa, fun=war_act_fn, arg0=fac, arg1=xf)
        fb.op('JTrue', cond=wa, offset=u + 'add')
        fb.op('Mul', dst=xpw, a=xpw, b=_ratio(fb, b, FC_COLD_DISC))
    fb.label(u + 'add')
    fb.op('Add', dst=out_wepw, a=out_wepw, b=xpw)
    fb.label(u + 'nx')
    fb.op('Incr', dst=xi)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'calc')
    wneed = fb.reg(f64)
    fb.op('Mul', dst=wneed, a=out_wepw, b=_ratio(fb, b, FC_WAR_W))
    fb.op('JSLte', a=hneed, b=wneed, offset=u + 'sp')
    fb.op('Mov', dst=wneed, src=hneed)
    fb.label(u + 'sp')
    fb.op('Sub', dst=out_spare, a=out_mp, b=wneed)


def build_spare_pw(cx, helpers):
    """aimod_spare_pw(fac: ent.Faction) -> f64: `mp - max(home_need, war_epw * 0.85)`.
    Cached once per image (`cx.__dict__['_fc_spare_pw_fid']`)."""
    fid = cx.__dict__.get('_fc_spare_pw_fid')
    if fid is not None:
        return fid
    from rules.reputation import build_war_active
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction')], f64)
    b = B(fb)
    res = fb.reg(f64)
    fb.op('Mov', dst=res, src=b.const('f64', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    nw = fb.reg(i32)
    wepw, mp = fb.reg(f64), fb.reg(f64)
    _emit_war_load(fb, b, cx, st, 0, helpers['fpow'], helpers['home'], helpers['land'],
                   build_war_active(cx), nw, wepw, mp, res)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_fc_spare_pw_fid'] = fid
    return fid


def build_front_budget(cx, helpers):
    """aimod_front_budget(fac: ent.Faction, victim: ent.Faction, urgency: i32) -> i32.
    Returns `FC_ALLOW (1)` or denial `<= 0` (`FC_DENY_*`). Cached on `cx.__dict__['_fc_budget_fid']`."""
    fid = cx.__dict__.get('_fc_budget_fid')
    if fid is not None:
        return fid
    from rules.reputation import build_war_active
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction'), i32], i32)
    b = B(fb)
    res = fb.reg(i32)
    fb.op('Mov', dst=res, src=b.const('i32', FC_ALLOW))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='deny_zero')
    fb.op('JNull', reg=1, offset='deny_zero')
    fb.op('JEq', a=0, b=1, offset='deny_zero')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    # Always allow continuing an existing war or primary base-kill urgency
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, 0, 1), offset='end')
    fb.op('JSGte', a=2, b=b.const('i32', FC_URG_PRIM), offset='end')
    # Deny during home defense rally or own main-base siege
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(0)), offset='deny_crisis')
    if 'threat' in helpers and 'forecast' in helpers:
        bks.own_base_siege(fb, b, cx, 0, 'deny_crisis')
    nw, ncold = fb.reg(i32), fb.reg(i32)
    wepw, mp, spare, ep, dland, req, eta = (fb.reg(f64) for _ in range(7))
    _emit_war_load(fb, b, cx, st, 0, helpers['fpow'], helpers['home'], helpers['land'],
                   build_war_active(cx), nw, wepw, mp, spare, out_cold=ncold)
    fb.op('Call2', dst=ep, fun=helpers['fpow'], arg0=1, arg1=0)
    _emit_faction_dist(fb, b, cx, helpers['land'], 0, 1, dland)
    fb.op('JSLt', a=mp, b=b.const('f64', RALLY_MIN_H), offset='deny_pow')
    fb.op('JSGt', a=nw, b=b.const('i32', 0), offset='nw_pos')
    # ---- active_wars == 0
    k0 = fb.reg(f64)
    fb.op('Mov', dst=k0, src=_ratio(fb, b, FC_VOL_BASE_K))
    fb.op('JTrue', cond=b.call('ent.Faction.hasAccessToLandsraad', 0), offset='nw0_k')
    fb.op('Mov', dst=k0, src=_ratio(fb, b, FC_VOL_FREMEN_K))
    fb.label('nw0_k')
    fb.op('Mul', dst=req, a=ep, b=k0)
    fb.op('JSLt', a=spare, b=req, offset='deny_pow')
    fb.op('JNotEq', a=2, b=b.const('i32', FC_URG_VOL), offset='end')
    fb.op('JSLte', a=dland, b=b.const('f64', FC_VOL_REACH), offset='end')
    # Allow bordering neighbor even if structures are spread
    dv = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'dmz', 0), fb.dyn(1))
    fb.op('JNull', reg=dv, offset='deny_reach')
    di = fb.reg(i32)
    fb.op('SafeCast', dst=di, src=dv)
    fb.op('JSGt', a=di, b=b.const('i32', 0), offset='end')
    fb.op('JAlways', offset='deny_reach')
    # ---- active_wars >= 1
    fb.label('nw_pos')
    fb.op('JSGte', a=nw, b=b.const('i32', 2), offset='nw_two')
    # ---- active_wars == 1
    fb.op('JEq', a=2, b=b.const('i32', FC_URG_SEC), offset='nw1_sec')
    # Voluntary 2nd front: genuine overmatch + close reach
    fb.op('JSGt', a=dland, b=b.const('f64', FRONT_R), offset='deny_reach')
    fb.op('Mul', dst=req, a=ep, b=_ratio(fb, b, FC_VOL2_SPARE_K))
    fb.op('JSLt', a=spare, b=req, offset='deny_pow')
    fb.op('Add', dst=req, a=wepw, b=ep)
    fb.op('Mul', dst=req, a=req, b=_ratio(fb, b, FC_VOL2_TOT_K))
    fb.op('JSLt', a=mp, b=req, offset='deny_pow')
    fb.op('JAlways', offset='end')
    fb.label('nw1_sec')
    # Secondary threat (`V_TGT2`): urgent finish <= 45d, reach <= FRONT_R, spare_pw >= ep * 1.10
    fb.op('JSGt', a=dland, b=b.const('f64', FRONT_R), offset='deny_reach')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), 1, 'deny_pow', dst=eta)
    fb.op('JSGt', a=eta, b=b.const('f64', FC_SEC_ETA_D), offset='deny_pow')
    fb.op('Mul', dst=req, a=ep, b=_ratio(fb, b, FC_SEC_SPARE_K))
    fb.op('JSLt', a=spare, b=req, offset='deny_pow')
    fb.op('JAlways', offset='end')
    # ---- active_wars >= 2
    fb.label('nw_two')
    fb.op('JNotEq', a=2, b=b.const('i32', FC_URG_SEC), offset='deny_fronts')
    fb.op('JSGt', a=dland, b=b.const('f64', FRONT_R), offset='deny_fronts')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), 1, 'deny_fronts', dst=eta)
    fb.op('JSGt', a=eta, b=b.const('f64', FC_CRISIS_ETA_D), offset='nw2_cold')
    fb.op('Mul', dst=req, a=ep, b=_ratio(fb, b, FC_CRISIS_SPARE_K))
    fb.op('JSGte', a=spare, b=req, offset='end')
    fb.label('nw2_cold')
    # Also allow urgent V_TGT2 at active_wars == 2 when >= 1 existing war is cold/inactive and we overmatch victim
    fb.op('JNotEq', a=nw, b=b.const('i32', 2), offset='deny_fronts')
    fb.op('JSLte', a=ncold, b=b.const('i32', 0), offset='deny_fronts')
    fb.op('JSGt', a=eta, b=b.const('f64', FC_COLD2_ETA_D), offset='deny_fronts')
    fb.op('JSLt', a=spare, b=ep, offset='deny_fronts')
    fb.op('Mul', dst=req, a=ep, b=_ratio(fb, b, FC_COLD2_OVER_K))
    fb.op('JSLt', a=mp, b=req, offset='deny_fronts')
    fb.op('JAlways', offset='end')
    fb.label('deny_zero')
    fb.op('Mov', dst=res, src=b.const('i32', 0))
    fb.op('JAlways', offset='end')
    fb.label('deny_crisis')
    fb.op('Mov', dst=res, src=b.const('i32', FC_DENY_CRISIS))
    fb.op('JAlways', offset='end')
    fb.label('deny_pow')
    fb.op('Mov', dst=res, src=b.const('i32', FC_DENY_POWER))
    fb.op('JAlways', offset='end')
    fb.label('deny_fronts')
    fb.op('Mov', dst=res, src=b.const('i32', FC_DENY_FRONTS))
    fb.op('JAlways', offset='end')
    fb.label('deny_reach')
    fb.op('Mov', dst=res, src=b.const('i32', FC_DENY_REACH))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_fc_budget_fid'] = fid
    return fid


def build_consol_buf(cx):
    """aimod_consol_buf(fac: ent.Faction) -> f64: `FC_CONSOL_CAMP_BUF` (10.0) when `PLAN_LEVEL[fac] >= 1`,
    else `FC_CONSOL_INF_BUF` (30.0). Cached once per image (`cx.__dict__['_fc_consol_buf_fid']`)."""
    fid = cx.__dict__.get('_fc_consol_buf_fid')
    if fid is not None:
        return fid
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction')], f64)
    b = B(fb)
    res = fb.reg(f64)
    fb.op('Mov', dst=res, src=b.const('f64', FC_CONSOL_INF_BUF))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    plv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(0))
    fb.op('JNull', reg=plv, offset='end')
    pli = fb.reg(i32)
    fb.op('SafeCast', dst=pli, src=plv)
    fb.op('JSLt', a=pli, b=b.const('i32', 1), offset='end')
    fb.op('Mov', dst=res, src=b.const('f64', FC_CONSOL_CAMP_BUF))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_fc_consol_buf_fid'] = fid
    return fid


def build_front_peace(cx, helpers, stance):
    """aimod_front_peace(mil, dt): when `active_wars >= 2` without overwhelming 2-front power, propose `PK_CONSOL`
    to the best secondary at-war enemy (preferring `aimod_coop_ally`, then cheapest `_pact_quote`), keeping
    `inf_reserve + aimod_consol_buf(fac)` and skipping primary/secondary targets, `bkl`, active sieges, units in their territory,
    untrusted peers, or contenders/recent targets (`bkrv`, `bkcand`, `REAL_ETA <= TRUCE_CONTENDER_D`,
    `heg >= LATE_HEG` or `>= LATE_HEG * LATE_KEEP` while ahead, recent `PREV_TGT`/`bktg`/`V_STALL_SKIP` within
    `TRUCE_PREV_TGT_T` — bypassed only in survival emergency `spare_pw < 0` with own base under siege).
    Logs throttled `fpce` (`f`, `to`, `prim`, `nw`, `q`)."""
    from rules.bkill import TRUCE_CONTENDER_D, TRUCE_PREV_TGT_T
    from rules.reputation import TRUST_CONSOL, build_war_active
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), f64], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=b.field(fac, 'aiController'), offset='end')
    vanilla_gate(fb, b, fac, 'end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    t = fb.reg(f64)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _tick(fb, b, cx, t, FC_T, 'end')
    tm = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm, offset='end')
    nw = fb.reg(i32)
    wepw, mp, spare, ov_w, ov_s = (fb.reg(f64) for _ in range(5))
    _emit_war_load(fb, b, cx, st, fac, helpers['fpow'], helpers['home'], helpers['land'],
                   build_war_active(cx), nw, wepw, mp, spare)
    fb.op('JSLt', a=nw, b=b.const('i32', 2), offset='end')
    # Skip consolidation when we hold overwhelming 2-front power
    fb.op('Mul', dst=ov_w, a=wepw, b=_ratio(fb, b, FC_OVER_WAR_K))
    fb.op('JSLt', a=mp, b=ov_w, offset='need_consol')
    fb.op('Mul', dst=ov_s, a=mp, b=_ratio(fb, b, FC_OVER_SPARE_K))
    fb.op('JSGte', a=spare, b=ov_s, offset='end')
    fb.label('need_consol')
    camp_act = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=camp_act, value=False)
    plv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=plv, offset='pl_done')
    pli = fb.reg(i32)
    fb.op('SafeCast', dst=pli, src=plv)
    fb.op('JSLt', a=pli, b=b.const('i32', 1), offset='pl_done')
    fb.op('Bool', dst=camp_act, value=True)
    fb.label('pl_done')
    inf, rsv, avail, inf_buf = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=inf, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    inf_reserve(fb, b, cx, fac, rsv)
    fb.op('Call1', dst=inf_buf, fun=build_consol_buf(cx), arg0=fac)
    fb.op('Sub', dst=avail, a=inf, b=rsv)
    fb.op('Sub', dst=avail, a=avail, b=inf_buf)
    fb.op('JSLte', a=avail, b=b.const('f64', 0), offset='end')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    prim = fb.reg(cx.t('ent.Faction'))
    sec = fb.reg(cx.t('ent.Faction'))
    bkl = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=prim)
    fb.op('Null', dst=sec)
    fb.op('Null', dst=bkl)
    p1 = _bk_target(fb, b, cx, fac, 'no_p1')
    fb.op('Mov', dst=prim, src=p1)
    fb.label('no_p1')
    p2 = _bk_target2(fb, b, cx, fac, 'no_p2')
    fb.op('Mov', dst=sec, src=p2)
    fb.label('no_p2')
    blv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(st))
    fb.op('JNull', reg=blv, offset='no_bkl')
    fb.op('Mov', dst=bkl, src=b.as_a(blv, 'ent.Faction', 'no_bkl'))
    fb.label('no_bkl')
    bkrv = fb.reg(cx.t('ent.Faction'))
    bkc = fb.reg(cx.t('ent.Faction'))
    prev_f = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=bkrv)
    fb.op('Null', dst=bkc)
    fb.op('Null', dst=prev_f)
    rvv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.RIVAL), fb.dyn(st))
    fb.op('JNull', reg=rvv, offset='no_bkrv')
    fb.op('Mov', dst=bkrv, src=b.as_a(rvv, 'ent.Faction', 'no_bkrv'))
    fb.label('no_bkrv')
    bcv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkcand'), fb.dyn(st))
    fb.op('JNull', reg=bcv, offset='no_bkc')
    fb.op('Mov', dst=bkc, src=b.as_a(bcv, 'ent.Faction', 'no_bkc'))
    fb.label('no_bkc')
    pfv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PREV_TGT), fb.dyn(fac))
    fb.op('JNull', reg=pfv, offset='no_prevf')
    fb.op('Mov', dst=prev_f, src=b.as_a(pfv, 'ent.Faction', 'no_prevf'))
    fb.label('no_prevf')
    emerg = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=emerg, value=False)
    if 'threat' in helpers and 'forecast' in helpers:
        fb.op('JSGte', a=spare, b=b.const('f64', 0), offset='em_done')
        bks.own_base_siege(fb, b, cx, fac, 'em_yes')
        fb.op('JAlways', offset='em_done')
        fb.label('em_yes')
        fb.op('Bool', dst=emerg, value=True)
        fb.label('em_done')
    my_heg, xd, xh = (fb.reg(f64) for _ in range(3))
    fb.op('Mov', dst=my_heg, src=b.call('ent.Faction.getResource', fac, b.const('i32', 7)))
    retam = _global_map(fb, b, cx, bks.REAL_ETA)
    prev_tm = _global_map(fb, b, cx, bks.PREV_T)
    bktgm = _pair_map(fb, b, cx, 'bktg', fac)
    vstm = _fac_map(fb, b, cx, bks.V_STALL_SKIP, fac)
    psh, pto = _pair_map(fb, b, cx, 'psh', fac), _pair_map(fb, b, cx, 'pto', fac)
    bx = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=bx)
    bcoop, xcoop, tok = (fb.reg(cx.t('bool')) for _ in range(3))
    fb.op('Bool', dst=bcoop, value=False)
    bq, cq, age = (fb.reg(f64) for _ in range(3))
    fb.op('Mov', dst=bq, src=b.const('f64', 0))
    xi, ai, stc = (fb.reg(i32) for _ in range(3))
    x = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=xi, src=b.const('i32', 0))
    b.loop_head('fl')
    fb.op('JSGte', a=xi, b=b.field(facs, 'length'), offset='fd')
    fb.op('Mov', dst=x, src=b.as_a(b.call('hl.types.ArrayObj.getDyn', facs, xi), 'ent.Faction', 'fnx'))
    fb.op('JEq', a=x, b=fac, offset='fnx')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='fnx')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset='fnx')
    fb.op('JEq', a=x, b=prim, offset='fnx')
    fb.op('JEq', a=x, b=sec, offset='fnx')
    fb.op('JEq', a=x, b=bkl, offset='fnx')
    fb.op('Call2', dst=stc, fun=stance, arg0=fac, arg1=x)
    fb.op('JEq', a=stc, b=b.const('i32', ST_LEADER), offset='fnx')
    # Voluntary-truce contender & recent-target guards (ported from bkill.py PK_TRUCE; bypassed only in survival emergency)
    fb.op('JTrue', cond=emerg, offset='em_ok')
    fb.op('Mov', dst=xd, src=b.const('f64', bks.ETA_MAX))
    xdv = b.call('haxe.ds.ObjectMap.get', retam, fb.dyn(x))
    fb.op('JNull', reg=xdv, offset='fp_neta')
    fb.op('SafeCast', dst=xd, src=xdv)
    fb.op('JSLte', a=xd, b=b.const('f64', TRUCE_CONTENDER_D), offset='fnx')
    fb.label('fp_neta')
    # During an active leader campaign (`camp_act`), allow trucing a distant `bkrv` (`REAL_ETA > 40d`);
    # `TRUCE_CONTENDER_D` above and `LATE_HEG` below keep actual imminent-threat vetoes intact.
    fb.op('JNotEq', a=x, b=bkrv, offset='fp_nrv')
    fb.op('JFalse', cond=camp_act, offset='fnx')
    fb.op('JSLte', a=xd, b=b.const('f64', FC_CONSOL_RIV_ETA), offset='fnx')
    fb.label('fp_nrv')
    fb.op('JEq', a=x, b=bkc, offset='fnx')
    fb.op('Mov', dst=xh, src=b.call('ent.Faction.getResource', x, b.const('i32', 7)))
    fb.op('JSGte', a=xh, b=b.const('f64', bks.LATE_HEG), offset='fnx')
    fb.op('JSLt', a=xh, b=b.const('f64', bks.LATE_HEG * bks.LATE_KEEP), offset='fp_hegok')
    fb.op('JSGt', a=xh, b=my_heg, offset='fnx')
    fb.label('fp_hegok')
    fb.op('JNull', reg=prev_f, offset='fp_npf')
    fb.op('JNotEq', a=x, b=prev_f, offset='fp_npf')
    _age(fb, b, cx, prev_tm, fac, t, 'fp_npf', dst=age)
    fb.op('JSLte', a=age, b=b.const('f64', TRUCE_PREV_TGT_T), offset='fnx')
    fb.label('fp_npf')
    _age(fb, b, cx, bktgm, x, t, 'fp_nbt', dst=age)
    fb.op('JSLte', a=age, b=b.const('f64', TRUCE_PREV_TGT_T), offset='fnx')
    fb.label('fp_nbt')
    _age(fb, b, cx, vstm, x, t, 'fp_nvs', dst=age)
    fb.op('JSLte', a=age, b=b.const('f64', TRUCE_PREV_TGT_T), offset='fnx')
    fb.label('fp_nvs')
    fb.label('em_ok')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', psh, fb.dyn(x)), offset='fnx')
    _age(fb, b, cx, pto, x, t, 'pto_ok', dst=age)
    fb.op('JSLt', a=age, b=b.const('f64', PD_HOLD), offset='fnx')
    fb.label('pto_ok')
    # Skip if any of our living combat armies is inside x's territory
    marr, mlen = _my_armies(fb, b, fac, 'arm_ok')
    ma = _army_loop(fb, b, marr, mlen, ai, 'al', 'arm_ok')
    fb.op('JNotNull', reg=b.field(ma, 'harvestComponent'), offset='al')
    mz = b.call('ent.Entity.get_zone', ma)
    fb.op('JNull', reg=mz, offset='al')
    fb.op('JEq', a=b.field(mz, 'owner'), b=x, offset='fnx')
    fb.op('JAlways', offset='al')
    fb.label('arm_ok')
    if 'trust_ok' in helpers:
        fb.op('Call3', dst=tok, fun=helpers['trust_ok'], arg0=fac, arg1=x, arg2=b.const('i32', TRUST_CONSOL))
        fb.op('JFalse', cond=tok, offset='fnx')
    fb.op('Mov', dst=cq, src=_pact_quote(fb, b, cx, tm, fac, x, False))
    fb.op('JSGt', a=cq, b=avail, offset='fnx')
    fb.op('Bool', dst=xcoop, value=False)
    if 'coop_ally' in helpers:
        fb.op('Call2', dst=xcoop, fun=helpers['coop_ally'], arg0=fac, arg1=x)
    fb.op('JNull', reg=bx, offset='take')
    fb.op('JFalse', cond=xcoop, offset='chk_nc')
    fb.op('JFalse', cond=bcoop, offset='take')
    fb.op('JSGte', a=cq, b=bq, offset='fnx')
    fb.op('JAlways', offset='take')
    fb.label('chk_nc')
    fb.op('JTrue', cond=bcoop, offset='fnx')
    fb.op('JSGte', a=cq, b=bq, offset='fnx')
    fb.label('take')
    fb.op('Mov', dst=bx, src=x)
    fb.op('Mov', dst=bcoop, src=xcoop)
    fb.op('Mov', dst=bq, src=cq)
    fb.label('fnx')
    fb.op('Incr', dst=xi)
    fb.op('JAlways', offset='fl')
    fb.label('fd')
    fb.op('JNull', reg=bx, offset='end')
    propose(fb, b, cx, fac, bx, PK_CONSOL, t)
    _throttle(fb, b, cx, 'fpcel', fac, FC_LOG_T, 'end')
    prims = fb.reg(cx.t('String'))
    fb.op('Mov', dst=prims, src=fb.string('-'))
    fb.op('JNull', reg=prim, offset='log_go')
    fb.op('Mov', dst=prims, src=b.call('$Std.string', fb.get(prim, 'kind')))
    fb.label('log_go')
    _log_ev(fb, b, cx, helpers, 'fpce', [('f', fb.get(fac, 'kind')), ('to', fb.get(bx, 'kind')),
                                         ('prim', prims), ('nw', nw), ('q', bq)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
