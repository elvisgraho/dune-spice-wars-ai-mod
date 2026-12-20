"""Ordinary village Defense vs marching Annex diversion check (docs/AI-IMPROVEMENT-PLAN.md §5).

At `_defense_extras` in `rules/heal/picks.py`, before vanilla `pickUnits` can strip units from an incumbent order,
`aimod_defdiv` handles **only** a real overlap between an ordinary village Defense (non-main-base, not `allIn`,
not rally-committed, faction siege/occupation, not pillage) and a pre-Action marching Annex order (`MILITARY`,
`1 <= phase < ACTION`, `T_STRUCT`, `siegeAction == 'Annex'`, target != threatened village).

Shared maps (all auto-swept by `rules/sweep.py` when the AIOrder key empties):
- `ddvc`: owner `rules/heal/defdiv.py`, key `logic.ai.AIOrder`, value `dynobj {v, t, act, n_ord, th, detach}`.
  Valid for `DEFDIV_TTL` s while village, order unit count, and enemy threat (within ±25%) are unchanged; membership
  of any detached army is rechecked on every pass before filtering `cand`. Removed when the order is non-qualifying
  (`phase >= ACTION` or empty) or by `rules/sweep.py`.
- `ddvl`: owner `rules/heal/defdiv.py`, key `logic.ai.AIOrder`, throttle stamp (`DEFDIV_LOG_T` s) for `defdiv` rows.

No armies are claimed here (`tasks.py` and `orders.py` stay the sole claim owners; this only filters `cand` before
vanilla `pickUnits`, so a rejected/withdrawn Defense leaves zero stale claims). Emergency holds (`_emerg_held`) and
protected base-kill marchers (`bkstate.march_member`) are never touched. `board.py` stays observational.
"""
from rules import bkstate as bks
from rules.armyclaims import _bk_target, _emerg_held
from rules.common import *  # noqa: F401,F403
from rules.forecast import FC_MAX_R
from rules.orders import KEEP_MIN, KEEP_SHARE
from rules.siegeforecast import SIEGE_FC_ENTER

DEFDIV_MAP = 'ddvc'
DEFDIV_LOG = 'ddvl'
DEFDIV_TTL = 5        # s: reuse a conflict decision while village, order size, and threat stay stable
DEFDIV_LOG_T = 10     # s: `defdiv` row throttle per order
DEFDIV_TH_LO = 0.75   # material threat change band (lower)
DEFDIV_TH_HI = 1.25   # material threat change band (upper)
DEFDIV_MAX_DEF_T = CAP_DAYS_OWNED * CAP_DAY  # 180 s cap for slow/stalled occupation deadline
DEFDIV_MAX_ATK_T = FC_MAX_R // CONTEST_SPD   # 150 s cap matching forecast reach

ACT_KEEP = 0    # remove all overlapping armies from cand (keep marching Annex intact)
ACT_DETACH = 1  # remove overlap \ detach from cand (smallest viable safe detachment)
ACT_RECALL = 2  # leave overlap in cand (recall via vanilla pickUnits / addOrder)


def _read_fc(fb, b, cx, fac, ours_t, theirs, missing):
    """Read `fco_t[fac]` (timely strength, late units excluded) and `fct[fac]` after `aimod_forecast`."""
    _map_val(fb, b, cx, _global_map(fb, b, cx, 'fco_t'), fac, missing, dst=ours_t, typ='f64')
    _map_val(fb, b, cx, _global_map(fb, b, cx, 'fct'), fac, missing, dst=theirs, typ='f64')


def _emit_remove_overlap(fb, b, cx, cand, overlap, keep_arr, idx, tmp):
    """Remove every army in `overlap` from `cand` except those in `keep_arr` (when non-null)."""
    lp = _uid('ddrm')
    dn = _uid('ddrd')
    fb.op('Mov', dst=idx, src=b.field(overlap, 'length'))
    b.loop_head(lp)
    fb.op('JSLte', a=idx, b=b.const('i32', 0), offset=dn)
    fb.op('Sub', dst=idx, a=idx, b=b.const('i32', 1))
    fb.op('Mov', dst=tmp, src=b.call('hl.types.ArrayObj.getDyn', overlap, idx))
    fb.op('JNull', reg=tmp, offset=lp)
    if keep_arr is not None:
        fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', keep_arr, tmp), offset=lp)
    b.call('hl.types.ArrayObj.remove', cand, tmp)
    fb.op('JAlways', offset=lp)
    fb.label(dn)


def _emit_max_safe(fb, b, cx, o, n_ord, dst):
    """Pre-Action detach limit under `rules/orders.py` (`KEEP_MIN`, `KEEP_SHARE`, map `tk0`)."""
    base, min_k, q, tmp = (fb.reg(cx.t('i32')) for _ in range(4))
    u = _uid('ddms')
    fb.op('Mov', dst=dst, src=b.const('i32', 0))
    bv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tk0'), fb.dyn(o))
    fb.op('JNotNull', reg=bv, offset=u + 'has')
    fb.op('JSLt', a=n_ord, b=b.const('i32', KEEP_MIN), offset=u + 'end')
    fb.op('Mov', dst=base, src=n_ord)
    fb.op('JAlways', offset=u + 'calc')
    fb.label(u + 'has')
    fb.op('SafeCast', dst=base, src=bv)
    fb.op('JSLt', a=base, b=b.const('i32', KEEP_MIN), offset=u + 'end')
    fb.label(u + 'calc')
    fb.op('Mul', dst=q, a=base, b=b.const('i32', KEEP_SHARE - 1))
    fb.op('Add', dst=q, a=q, b=b.const('i32', KEEP_SHARE - 1))
    fb.op('SDiv', dst=min_k, a=q, b=b.const('i32', KEEP_SHARE))
    fb.op('Mov', dst=tmp, src=b.const('i32', KEEP_MIN - 1))
    fb.op('JSGte', a=min_k, b=tmp, offset=u + 'ok')
    fb.op('Mov', dst=min_k, src=tmp)
    fb.label(u + 'ok')
    fb.op('Sub', dst=dst, a=n_ord, b=min_k)
    fb.op('JSGte', a=dst, b=b.const('i32', 0), offset=u + 'end')
    fb.op('Mov', dst=dst, src=b.const('i32', 0))
    fb.label(u + 'end')


def _emit_defdiv_log(fb, b, cx, helpers, fac, village, o, tgt, ph, act_s, why_s,
                     td, n_ov, n_d, n_o, max_safe, nm, def_t, th_v, atk_r, atk_th, v_loss, v_gain, unc):
    skip = _uid('ddls')
    _throttle(fb, b, cx, DEFDIV_LOG, o, DEFDIV_LOG_T, skip)
    _log_ev(fb, b, cx, helpers, 'defdiv', [
        ('f', fb.get(fac, 'kind')),
        ('s', village),
        ('oid', fb.get(o, '__uid')),
        ('tgt', tgt),
        ('ph', ph),
        ('act', act_s),
        ('why', why_s),
        ('td', td),
        ('n_ov', n_ov),
        ('n_d', n_d),
        ('n_o', n_o),
        ('ms', max_safe),
        ('nm', nm),
        ('dt', def_t),
        ('th', th_v),
        ('at', atk_r),
        ('ath', atk_th),
        ('vl', v_loss),
        ('vg', v_gain),
        ('unc', unc),
    ])
    fb.label(skip)


def build_defdiv(cx, helpers):
    """aimod_defdiv(fac, village, cand, orders, all_in) -> void (modifies `cand` in place)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure'), cx.t('hl.types.ArrayObj'),
                 cx.t('hl.types.ArrayObj'), cx.t('bool')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()

    fac, village, cand, orders, all_in = 0, 1, 2, 3, 4
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=village, offset='end')
    fb.op('JNull', reg=cand, offset='end')
    fb.op('JNull', reg=orders, offset='end')
    fb.op('JSLte', a=b.field(cand, 'length'), b=b.const('i32', 0), offset='end')
    # Preserve imminent main-base Defense and explicit all-in Defense (e.g. rally commits).
    fb.op('JTrue', cond=all_in, offset='end')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', village), offset='end')

    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    # Preserve explicit rally commits (`rlyc` within RALLY_COOL).
    rly_age = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, 'rlyc'), village, now, 'dd_nrly', dst=rly_age)
    fb.op('JSLte', a=rly_age, b=b.const('f64', RALLY_COOL), offset='end')
    fb.label('dd_nrly')

    # Real village capture / takeover only (minor raids, pillage, rebels-only stay on existing rules).
    sg = b.field(village, 'siege')
    fb.op('JNull', reg=sg, offset='end')
    _pillaging(fb, b, cx, village, 'end')
    fb.op('JNotNull', reg=b.field(sg, 'besiegingFaction'), offset='dd_real')
    fb.op('JNotNull', reg=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), offset='dd_real')
    fb.op('JAlways', offset='end')
    fb.label('dd_real')

    # Shared scratch / constants initialized before loops (definite assignment).
    f64_t, i32_t, bool_t = cx.t('f64'), cx.t('i32'), cx.t('bool')
    ent_t, st_t, arr_t, dyn_t = cx.t('ent.Entity'), cx.t('ent.Structure'), cx.t('hl.types.ArrayObj'), cx.t('dyn')
    zero_f = b.const('f64', 0)
    zero_i = b.const('i32', 0)
    t_false = fb.reg(bool_t)
    t_true = fb.reg(bool_t)
    fb.op('Bool', dst=t_false, value=False)
    fb.op('Bool', dst=t_true, value=True)
    ve = fb.reg(ent_t)
    fb.op('Mov', dst=ve, src=village)
    annex_s = fb.string('Annex')
    cache_map = _global_map(fb, b, cx, DEFDIV_MAP)

    # Latest useful arrival at threatened village from actual occupation or expected loss.
    unc = fb.reg(bool_t)
    fb.op('Bool', dst=unc, value=False)
    td = fb.reg(f64_t)
    fb.op('Mov', dst=td, src=b.const('f64', DEF_FC_T))
    lrem, _ = _cap_rem(fb, b, cx, village, now, 'dd_tdu', unknown='dd_tdu')
    fb.op('JSLte', a=lrem, b=zero_f, offset='dd_tdu')
    fb.op('Mov', dst=td, src=lrem)
    fb.op('JSLte', a=td, b=b.const('f64', DEFDIV_MAX_DEF_T), offset='dd_tdok')
    fb.op('Mov', dst=td, src=b.const('f64', DEFDIV_MAX_DEF_T))
    fb.op('JAlways', offset='dd_tdok')
    fb.label('dd_tdu')
    fb.op('Bool', dst=unc, value=True)
    fb.op('Mov', dst=td, src=b.const('f64', DEF_FC_T))
    fb.label('dd_tdok')

    stake = fb.reg(f64_t)
    fb.op('Mov', dst=stake, src=b.const('f64', 1))
    fb.op('Call1', dst=stake, fun=helpers['stake'], arg0=village)

    # Registers used inside the order loop.
    oi, ui, di, ci, gi, vi = (fb.reg(i32_t) for _ in range(6))
    ix, ph, n_ord, n_ov, n_d, max_safe, bi = (fb.reg(i32_t) for _ in range(7))
    act_code, c_act, c_nord = (fb.reg(i32_t) for _ in range(3))
    c_t, c_th, th_v, need_def, nm_t, all_t, det_t = (fb.reg(f64_t) for _ in range(7))
    atk_full, atk_rem, atk_th, qf, bp, max_eta, cap_len, t_atk = (fb.reg(f64_t) for _ in range(8))
    v_loss, v_gain, vh, d_vt, d_wt = (fb.reg(f64_t) for _ in range(5))
    fc_tmp = fb.reg(f64_t)
    has_transit, em_ok, sup_anchor = fb.reg(bool_t), fb.reg(bool_t), fb.reg(bool_t)
    tmp_d = fb.reg(dyn_t)
    ao = fb.reg(cx.t('logic.ai.AIOrder'))
    tgt_e = fb.reg(ent_t)
    tgt_s = fb.reg(st_t)
    c_v = fb.reg(st_t)
    c_det = fb.reg(arr_t)
    act_s = fb.reg(cx.t('String'))
    why_s = fb.reg(cx.t('String'))
    for r_ in (th_v, need_def, nm_t, all_t, det_t, atk_full, atk_rem, atk_th, v_loss, v_gain, max_eta, t_atk):
        fb.op('Mov', dst=r_, src=zero_f)
    for r_ in (n_ord, n_ov, n_d, max_safe, act_code, ph):
        fb.op('Mov', dst=r_, src=zero_i)
    fb.op('Mov', dst=act_s, src=fb.string('keep'))
    fb.op('Mov', dst=why_s, src=fb.string('uncert'))

    fb.op('Mov', dst=oi, src=b.field(orders, 'length'))
    b.loop_head('dd_ol')
    fb.op('JSLte', a=oi, b=zero_i, offset='end')
    fb.op('Sub', dst=oi, a=oi, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, oi), 'logic.ai.AIOrder', 'dd_ol')
    fb.op('EnumIndex', dst=ix, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset='dd_ol')
    fb.op('Mov', dst=ph, src=b.field(o, 'phase'))
    fb.op('JSLt', a=ph, b=b.const('i32', 1), offset='dd_ol')
    fb.op('JSGte', a=ph, b=b.const('i32', ACTION), offset='dd_drop')
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset='dd_ol')
    fb.op('EnumIndex', dst=ix, value=tt)
    fb.op('JNotEq', a=ix, b=b.const('i32', T_STRUCT), offset='dd_ol')
    sa = b.cast(fb.get(o, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset='dd_ol')
    fb.op('JNotEq', a=b.call('String.__compare', sa, fb.dyn(annex_s)), b=zero_i, offset='dd_ol')
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset='dd_drop')
    fb.op('Mov', dst=n_ord, src=b.field(ou, 'length'))
    fb.op('JSLte', a=n_ord, b=zero_i, offset='dd_drop')
    fb.op('Mov', dst=tgt_e, src=b.call('logic.ai.AIOrder.getTarget', o))
    fb.op('JNull', reg=tgt_e, offset='dd_ol')
    tgt_s = b.as_a(tgt_e, 'ent.Structure', 'dd_ol')
    fb.op('JEq', a=tgt_s, b=village, offset='dd_ol')

    # Real overlap: armies shared by `o.units` and `cand`, excluding emergency-held and protected base-kill marchers.
    overlap = _new_array(fb, b, cx)
    fb.op('Mov', dst=ui, src=n_ord)
    b.loop_head('dd_ovl')
    fb.op('JSLte', a=ui, b=zero_i, offset='dd_ovd')
    fb.op('Sub', dst=ui, a=ui, b=b.const('i32', 1))
    oa = b.as_a(b.call('hl.types.ArrayObj.getDyn', ou, ui), 'ent.Army', 'dd_ovl')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', oa), offset='dd_ovl')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', cand, fb.dyn(oa)), offset='dd_ovl')
    fb.op('Bool', dst=em_ok, value=False)
    _emerg_held(fb, b, cx, oa, em_ok, 'dd_nem')
    fb.op('JAlways', offset='dd_ovl')
    fb.label('dd_nem')
    bks.march_member(fb, b, cx, oa, 'dd_ovl', 'dd_okov')
    fb.label('dd_okov')
    b.call('hl.types.ArrayObj.push', overlap, fb.dyn(oa))
    fb.op('JAlways', offset='dd_ovl')
    fb.label('dd_ovd')
    fb.op('Mov', dst=n_ov, src=b.field(overlap, 'length'))
    fb.op('JSLte', a=n_ov, b=zero_i, offset='dd_ol')

    # Deduplicated non-march defenders: free responders in `cand` + reinforcements already on Defense orders to `village`.
    non_march = _new_array(fb, b, cx)
    fb.op('Bool', dst=has_transit, value=False)
    fb.op('Mov', dst=ci, src=b.field(cand, 'length'))
    b.loop_head('dd_nml')
    fb.op('JSLte', a=ci, b=zero_i, offset='dd_nmd')
    fb.op('Sub', dst=ci, a=ci, b=b.const('i32', 1))
    ca = b.as_a(b.call('hl.types.ArrayObj.getDyn', cand, ci), 'ent.Army', 'dd_nml')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ca), offset='dd_nml')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', ou, fb.dyn(ca)), offset='dd_nml')
    _order_of(fb, b, cx, fac, ca, ao, 'dd_nmadd')
    fb.op('EnumIndex', dst=ix, value=b.field(ao, 'type'))
    fb.op('JEq', a=ix, b=b.const('i32', MILITARY), offset='dd_nml')
    fb.op('JNotEq', a=ix, b=b.const('i32', DEFENSE), offset='dd_nmadd')
    dtg = fb.reg(ent_t)
    fb.op('EnumField', dst=dtg, value=b.field(ao, 'type'), construct=DEFENSE, field=0)
    fb.op('JNotEq', a=dtg, b=ve, offset='dd_nml')
    fb.label('dd_nmadd')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', non_march, fb.dyn(ca)), offset='dd_nml')
    b.call('hl.types.ArrayObj.push', non_march, fb.dyn(ca))
    fb.op('JAlways', offset='dd_nml')
    fb.label('dd_nmd')

    # Add armies already in Defense orders targeting `village` (deduped; flag transported transit).
    fb.op('Mov', dst=di, src=b.field(orders, 'length'))
    b.loop_head('dd_dol')
    fb.op('JSLte', a=di, b=zero_i, offset='dd_dod')
    fb.op('Sub', dst=di, a=di, b=b.const('i32', 1))
    do_ = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, di), 'logic.ai.AIOrder', 'dd_dol')
    fb.op('EnumIndex', dst=ix, value=b.field(do_, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', DEFENSE), offset='dd_dol')
    dtg2 = fb.reg(ent_t)
    fb.op('EnumField', dst=dtg2, value=b.field(do_, 'type'), construct=DEFENSE, field=0)
    fb.op('JNotEq', a=dtg2, b=ve, offset='dd_dol')
    dou = b.field(do_, 'units')
    fb.op('JNull', reg=dou, offset='dd_dol')
    fb.op('Mov', dst=ui, src=b.field(dou, 'length'))
    b.loop_head('dd_dul')
    fb.op('JSLte', a=ui, b=zero_i, offset='dd_dol')
    fb.op('Sub', dst=ui, a=ui, b=b.const('i32', 1))
    da = b.as_a(b.call('hl.types.ArrayObj.getDyn', dou, ui), 'ent.Army', 'dd_dul')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', da), offset='dd_dul')
    fb.op('JFalse', cond=b.call('ent.Entity.isTransported', da), offset='dd_dnt')
    fb.op('Bool', dst=has_transit, value=True)
    fb.op('JAlways', offset='dd_dul')
    fb.label('dd_dnt')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', non_march, fb.dyn(da)), offset='dd_dul')
    b.call('hl.types.ArrayObj.push', non_march, fb.dyn(da))
    fb.op('JAlways', offset='dd_dul')
    fb.label('dd_dod')

    # Timely defense power without the marching Annex (`nm_t`) and enemy threat at `village` (`th_v`).
    fb.op('Mov', dst=nm_t, src=zero_f)
    fb.op('Mov', dst=th_v, src=zero_f)
    fb.op('CallN', dst=fc_tmp, fun=helpers['forecast'], args=[fac, ve, td, t_false, non_march])
    _read_fc(fb, b, cx, fac, nm_t, th_v, 'dd_fc_unc')
    fb.op('JSLte', a=th_v, b=zero_f, offset='dd_fc_unc')
    fb.op('JAlways', offset='dd_fc_ok')
    fb.label('dd_fc_unc')
    # Uncertain threat (fog / unseen / unreadable): retain current viable march.
    _emit_remove_overlap(fb, b, cx, cand, overlap, None, ci, tmp_d)
    fb.op('Mov', dst=n_d, src=zero_i)
    fb.op('Mov', dst=det_t, src=nm_t)
    fb.op('Mov', dst=atk_rem, src=zero_f)
    fb.op('Mov', dst=atk_th, src=zero_f)
    fb.op('Mov', dst=v_loss, src=zero_f)
    fb.op('Mov', dst=v_gain, src=zero_f)
    fb.op('Mov', dst=max_safe, src=zero_i)
    _emit_defdiv_log(fb, b, cx, helpers, fac, village, o, tgt_s, ph, 'keep', 'uncert',
                     td, n_ov, n_d, n_ord, max_safe, nm_t, det_t, th_v, atk_rem, atk_th, v_loss, v_gain, t_true)
    fb.op('JAlways', offset='dd_ol')

    fb.label('dd_fc_ok')
    fb.op('Mul', dst=need_def, a=th_v, b=_ratio(fb, b, DEF_GATE))
    fb.op('Mul', dst=need_def, a=need_def, b=stake)

    # Check cached conflict decision (compute once per conflict, recheck membership every pass).
    cv = b.call('haxe.ds.ObjectMap.get', cache_map, fb.dyn(o))
    fb.op('JNull', reg=cv, offset='dd_comp')
    crec = fb.reg(cx.t('dynobj'))
    fb.op('SafeCast', dst=crec, src=cv)
    fb.op('JNull', reg=crec, offset='dd_comp')
    fb.op('DynGet', dst=tmp_d, obj=crec, field=cx.s('v'))
    fb.op('SafeCast', dst=c_v, src=tmp_d)
    fb.op('JNotEq', a=c_v, b=village, offset='dd_comp')
    fb.op('DynGet', dst=c_t, obj=crec, field=cx.s('t'))
    fb.op('Sub', dst=qf, a=now, b=c_t)
    fb.op('JSGt', a=qf, b=b.const('f64', DEFDIV_TTL), offset='dd_comp')
    fb.op('DynGet', dst=c_nord, obj=crec, field=cx.s('n_ord'))
    fb.op('JNotEq', a=c_nord, b=n_ord, offset='dd_comp')
    fb.op('DynGet', dst=c_th, obj=crec, field=cx.s('th'))
    fb.op('Mul', dst=qf, a=c_th, b=_ratio(fb, b, DEFDIV_TH_LO))
    fb.op('JSLt', a=th_v, b=qf, offset='dd_comp')
    fb.op('Mul', dst=qf, a=c_th, b=_ratio(fb, b, DEFDIV_TH_HI))
    fb.op('JSGt', a=th_v, b=qf, offset='dd_comp')
    fb.op('DynGet', dst=c_act, obj=crec, field=cx.s('act'))
    fb.op('JEq', a=c_act, b=b.const('i32', ACT_RECALL), offset='dd_ol')
    fb.op('JNotEq', a=c_act, b=b.const('i32', ACT_DETACH), offset='dd_ckp')
    fb.op('DynGet', dst=tmp_d, obj=crec, field=cx.s('detach'))
    fb.op('SafeCast', dst=c_det, src=tmp_d)
    fb.op('JNull', reg=c_det, offset='dd_comp')
    fb.op('JSLte', a=b.field(c_det, 'length'), b=zero_i, offset='dd_comp')
    # Recheck every cached detached army is still live, in `o.units`, in `cand`, and unprotected.
    fb.op('Mov', dst=ci, src=b.field(c_det, 'length'))
    b.loop_head('dd_cvl')
    fb.op('JSLte', a=ci, b=zero_i, offset='dd_cvok')
    fb.op('Sub', dst=ci, a=ci, b=b.const('i32', 1))
    cva = b.as_a(b.call('hl.types.ArrayObj.getDyn', c_det, ci), 'ent.Army', 'dd_comp')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', cva), offset='dd_comp')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', overlap, fb.dyn(cva)), offset='dd_comp')
    fb.op('JAlways', offset='dd_cvl')
    fb.label('dd_cvok')
    _emit_remove_overlap(fb, b, cx, cand, overlap, c_det, ci, tmp_d)
    fb.op('JAlways', offset='dd_ol')
    fb.label('dd_ckp')
    _emit_remove_overlap(fb, b, cx, cand, overlap, None, ci, tmp_d)
    fb.op('JAlways', offset='dd_ol')

    # Fresh decision computation.
    fb.label('dd_comp')
    _emit_max_safe(fb, b, cx, o, n_ord, max_safe)
    detach = _new_array(fb, b, cx)
    fb.op('Mov', dst=n_d, src=zero_i)
    fb.op('Mov', dst=det_t, src=nm_t)
    fb.op('Mov', dst=atk_full, src=zero_f)
    fb.op('Mov', dst=atk_rem, src=zero_f)
    fb.op('Mov', dst=atk_th, src=zero_f)
    fb.op('Mov', dst=v_loss, src=zero_f)
    fb.op('Mov', dst=v_gain, src=zero_f)

    # Case A: cover + free responders + en-route reinforcements already suffice.
    fb.op('JSGte', a=nm_t, b=need_def, offset='dd_keep_cover')

    # Case B: exclude late / in-transit overlapping marchers; check if timely overlap can save village.
    timely_ov = _new_array(fb, b, cx)
    all_def = b.call('hl.types.ArrayObj.copy', non_march)
    fb.op('JNull', reg=all_def, offset='dd_ol')
    fb.op('Mov', dst=ui, src=n_ov)
    b.loop_head('dd_tol')
    fb.op('JSLte', a=ui, b=zero_i, offset='dd_tod')
    fb.op('Sub', dst=ui, a=ui, b=b.const('i32', 1))
    ta = b.as_a(b.call('hl.types.ArrayObj.getDyn', overlap, ui), 'ent.Army', 'dd_tol')
    fb.op('JTrue', cond=b.call('ent.Entity.isTransported', ta), offset='dd_tol')
    ta_e = fb.reg(ent_t)
    fb.op('Mov', dst=ta_e, src=ta)
    fb.op('Call3', dst=qf, fun=helpers['eta'], arg0=fac, arg1=ta_e, arg2=ve)
    fb.op('JSGt', a=qf, b=td, offset='dd_tol')
    b.call('hl.types.ArrayObj.push', timely_ov, fb.dyn(ta))
    b.call('hl.types.ArrayObj.push', all_def, fb.dyn(ta))
    fb.op('JAlways', offset='dd_tol')
    fb.label('dd_tod')
    fb.op('JSLte', a=b.field(timely_ov, 'length'), b=zero_i, offset='dd_keep_late')

    fb.op('Mov', dst=all_t, src=zero_f)
    fb.op('CallN', dst=fc_tmp, fun=helpers['forecast'], args=[fac, ve, td, t_false, all_def])
    _read_fc(fb, b, cx, fac, all_t, qf, 'dd_keep_unwin')
    fb.op('Mov', dst=det_t, src=all_t)
    fb.op('JSGte', a=all_t, b=need_def, offset='dd_try_det')
    fb.op('JTrue', cond=has_transit, offset='dd_keep_transit')
    fb.op('JAlways', offset='dd_keep_unwin')

    # Case C: greedy smallest viable detachment from `timely_ov` (strongest `aimod_aval` first).
    fb.label('dd_try_det')
    rem_ov = b.call('hl.types.ArrayObj.copy', timely_ov)
    fb.op('JNull', reg=rem_ov, offset='dd_ol')
    work_def = b.call('hl.types.ArrayObj.copy', non_march)
    fb.op('JNull', reg=work_def, offset='dd_ol')
    b.loop_head('dd_gl')
    fb.op('JSLte', a=b.field(rem_ov, 'length'), b=zero_i, offset='dd_gd')
    fb.op('Mov', dst=bi, src=b.const('i32', -1))
    fb.op('Mov', dst=bp, src=b.const('f64', -1))
    fb.op('Mov', dst=gi, src=b.field(rem_ov, 'length'))
    b.loop_head('dd_gs')
    fb.op('JSLte', a=gi, b=zero_i, offset='dd_gsd')
    fb.op('Sub', dst=gi, a=gi, b=b.const('i32', 1))
    ga = b.as_a(b.call('hl.types.ArrayObj.getDyn', rem_ov, gi), 'ent.Army', 'dd_gs')
    fb.op('Call1', dst=qf, fun=helpers['aval'], arg0=ga)
    fb.op('JSLte', a=qf, b=bp, offset='dd_gs')
    fb.op('Mov', dst=bp, src=qf)
    fb.op('Mov', dst=bi, src=gi)
    fb.op('JAlways', offset='dd_gs')
    fb.label('dd_gsd')
    fb.op('JSLt', a=bi, b=zero_i, offset='dd_gd')
    ba = b.as_a(b.call('hl.types.ArrayObj.getDyn', rem_ov, bi), 'ent.Army', 'dd_gd')
    b.call('hl.types.ArrayObj.splice', rem_ov, bi, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', detach, fb.dyn(ba))
    b.call('hl.types.ArrayObj.push', work_def, fb.dyn(ba))
    fb.op('CallN', dst=fc_tmp, fun=helpers['forecast'], args=[fac, ve, td, t_false, work_def])
    _read_fc(fb, b, cx, fac, det_t, qf, 'dd_gl')
    fb.op('JSGte', a=det_t, b=need_def, offset='dd_gd')
    fb.op('JAlways', offset='dd_gl')
    fb.label('dd_gd')
    fb.op('Mov', dst=n_d, src=b.field(detach, 'length'))

    # Remaining attack force `keep_atk = o.units \ detach` and attack horizon `t_atk`.
    keep_atk = _new_array(fb, b, cx)
    fb.op('Mov', dst=max_eta, src=zero_f)
    fb.op('Mov', dst=ui, src=n_ord)
    b.loop_head('dd_kal')
    fb.op('JSLte', a=ui, b=zero_i, offset='dd_kad')
    fb.op('Sub', dst=ui, a=ui, b=b.const('i32', 1))
    ka = b.as_a(b.call('hl.types.ArrayObj.getDyn', ou, ui), 'ent.Army', 'dd_kal')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ka), offset='dd_kal')
    ka_e = fb.reg(ent_t)
    fb.op('Mov', dst=ka_e, src=ka)
    fb.op('Call3', dst=qf, fun=helpers['eta'], arg0=fac, arg1=ka_e, arg2=tgt_e)
    fb.op('JSLte', a=qf, b=max_eta, offset='dd_kme')
    fb.op('Mov', dst=max_eta, src=qf)
    fb.label('dd_kme')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', detach, fb.dyn(ka)), offset='dd_kal')
    b.call('hl.types.ArrayObj.push', keep_atk, fb.dyn(ka))
    fb.op('JAlways', offset='dd_kal')
    fb.label('dd_kad')
    fb.op('JSLte', a=max_eta, b=b.const('f64', 120), offset='dd_keta')
    fb.op('Mov', dst=max_eta, src=b.const('f64', 120))
    fb.label('dd_keta')
    fb.op('Mov', dst=cap_len, src=b.const('f64', CAP_DAYS_OWNED * CAP_DAY))
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', tgt_e), offset='dd_kcl')
    fb.op('Mov', dst=cap_len, src=b.const('f64', CAP_DAYS_NEUTRAL * CAP_DAY))
    fb.label('dd_kcl')
    fb.op('Add', dst=t_atk, a=max_eta, b=cap_len)
    fb.op('JSGte', a=t_atk, b=b.const('f64', DEF_FC_T), offset='dd_ktlo')
    fb.op('Mov', dst=t_atk, src=b.const('f64', DEF_FC_T))
    fb.label('dd_ktlo')
    fb.op('JSLte', a=t_atk, b=b.const('f64', DEFDIV_MAX_ATK_T), offset='dd_kthi')
    fb.op('Mov', dst=t_atk, src=b.const('f64', DEFDIV_MAX_ATK_T))
    fb.label('dd_kthi')

    # Full Annex forecast and remaining Annex forecast (timely strength `fco_t`).
    fb.op('CallN', dst=fc_tmp, fun=helpers['forecast'], args=[fac, tgt_e, t_atk, t_true, ou])
    _read_fc(fb, b, cx, fac, atk_full, atk_th, 'dd_atk_nd')
    fb.label('dd_atk_nd')
    fb.op('CallN', dst=fc_tmp, fun=helpers['forecast'], args=[fac, tgt_e, t_atk, t_true, keep_atk])
    _read_fc(fb, b, cx, fac, atk_rem, qf, 'dd_atr_nd')
    fb.label('dd_atr_nd')

    # Both objectives kept if detach is pre-Action safe (`orders.py`) and remaining Annex still clears SIEGE_FC_ENTER.
    fb.op('JSLte', a=n_d, b=zero_i, offset='dd_cmp')
    fb.op('JSGt', a=n_d, b=max_safe, offset='dd_cmp')
    fb.op('JSLte', a=b.field(keep_atk, 'length'), b=zero_i, offset='dd_cmp')
    fb.op('Mul', dst=qf, a=atk_th, b=_ratio(fb, b, SIEGE_FC_ENTER))
    fb.op('JSGte', a=atk_rem, b=qf, offset='dd_do_detach')

    # Case D: both objectives cannot be kept — compare avoidable loss vs remaining Annex value.
    fb.label('dd_cmp')
    fb.op('JTrue', cond=unc, offset='dd_keep_uncert')
    fb.op('JTrue', cond=has_transit, offset='dd_keep_transit')
    fb.op('Call2', dst=v_loss, fun=helpers['sval'], arg0=fac, arg1=village)
    fb.op('Call1', dst=vh, fun=helpers['vheg'], arg0=village)
    fb.op('Add', dst=vh, a=b.const('f64', 1), b=vh)
    fb.op('Mul', dst=v_loss, a=v_loss, b=vh)
    # Check if `village` is the nearest owned supply anchor to `tgt` within HOME_R.
    fb.op('Bool', dst=sup_anchor, value=False)
    fb.op('Mov', dst=d_vt, src=b.call('ent.Entity.getDistTo', ve, tgt_e))
    fb.op('JSGt', a=d_vt, b=b.const('f64', HOME_R), offset='dd_nsup')
    fb.op('Bool', dst=sup_anchor, value=True)
    vls = b.field(_state(fb, b, cx), 'villages')
    fb.op('JNull', reg=vls, offset='dd_supd')
    fb.op('Mov', dst=vi, src=b.field(vls, 'length'))
    b.loop_head('dd_svl')
    fb.op('JSLte', a=vi, b=zero_i, offset='dd_supd')
    fb.op('Sub', dst=vi, a=vi, b=b.const('i32', 1))
    ws = b.as_a(b.call('hl.types.ArrayObj.getDyn', vls, vi), 'ent.Structure', 'dd_svl')
    fb.op('JEq', a=ws, b=village, offset='dd_svl')
    we = fb.reg(ent_t)
    fb.op('Mov', dst=we, src=ws)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', we), b=fac, offset='dd_svl')
    fb.op('Mov', dst=d_wt, src=b.call('ent.Entity.getDistTo', we, tgt_e))
    fb.op('JSGte', a=d_wt, b=d_vt, offset='dd_svl')
    fb.op('Bool', dst=sup_anchor, value=False)
    fb.label('dd_supd')
    fb.op('JFalse', cond=sup_anchor, offset='dd_nsup')
    fb.op('Mul', dst=v_loss, a=v_loss, b=b.const('f64', 2))
    fb.label('dd_nsup')

    # Remaining Annex value (0 if the full attack itself is already below DEF_GATE).
    fb.op('Mul', dst=qf, a=atk_th, b=_ratio(fb, b, DEF_GATE))
    fb.op('JSLt', a=atk_full, b=qf, offset='dd_do_recall_val')
    fb.op('Call2', dst=v_gain, fun=helpers['sval'], arg0=fac, arg1=tgt_s)
    tow = b.call('ent.Entity.get_owner', tgt_e)
    bkt = _bk_target(fb, b, cx, fac, 'dd_nobkt')
    fb.op('JNotEq', a=tow, b=bkt, offset='dd_nobkt')
    fb.op('Call1', dst=vh, fun=helpers['vheg'], arg0=tgt_s)
    fb.op('Add', dst=vh, a=b.const('f64', 1), b=vh)
    fb.op('Mul', dst=v_gain, a=v_gain, b=vh)
    fb.label('dd_nobkt')
    fb.op('JSGt', a=v_loss, b=v_gain, offset='dd_do_recall_val')
    fb.op('JAlways', offset='dd_keep_val')

    # Commit outcomes.
    fb.label('dd_keep_cover')
    fb.op('Mov', dst=act_code, src=b.const('i32', ACT_KEEP))
    fb.op('Mov', dst=act_s, src=fb.string('keep'))
    fb.op('Mov', dst=why_s, src=fb.string('cover'))
    fb.op('JAlways', offset='dd_store_keep')

    fb.label('dd_keep_late')
    fb.op('Mov', dst=act_code, src=b.const('i32', ACT_KEEP))
    fb.op('Mov', dst=act_s, src=fb.string('keep'))
    fb.op('Mov', dst=why_s, src=fb.string('late'))
    fb.op('JAlways', offset='dd_store_keep')

    fb.label('dd_keep_unwin')
    fb.op('Mov', dst=act_code, src=b.const('i32', ACT_KEEP))
    fb.op('Mov', dst=act_s, src=fb.string('keep'))
    fb.op('Mov', dst=why_s, src=fb.string('unwin'))
    fb.op('JAlways', offset='dd_store_keep')

    fb.label('dd_keep_transit')
    fb.op('Mov', dst=act_code, src=b.const('i32', ACT_KEEP))
    fb.op('Mov', dst=act_s, src=fb.string('keep'))
    fb.op('Mov', dst=why_s, src=fb.string('transit'))
    fb.op('JAlways', offset='dd_store_keep')

    fb.label('dd_keep_uncert')
    fb.op('Mov', dst=act_code, src=b.const('i32', ACT_KEEP))
    fb.op('Mov', dst=act_s, src=fb.string('keep'))
    fb.op('Mov', dst=why_s, src=fb.string('uncert'))
    fb.op('JAlways', offset='dd_store_keep')

    fb.label('dd_keep_val')
    fb.op('Mov', dst=act_code, src=b.const('i32', ACT_KEEP))
    fb.op('Mov', dst=act_s, src=fb.string('keep'))
    fb.op('Mov', dst=why_s, src=fb.string('val_atk'))
    fb.label('dd_store_keep')
    _emit_remove_overlap(fb, b, cx, cand, overlap, None, ci, tmp_d)
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    b.put(rec, 'v', village)
    b.put(rec, 't', now)
    b.put(rec, 'act', act_code)
    b.put(rec, 'n_ord', n_ord)
    b.put(rec, 'th', th_v)
    b.put(rec, 'detach', _new_array(fb, b, cx))
    b.call('haxe.ds.ObjectMap.set', cache_map, fb.dyn(o), fb.dyn(rec))
    _emit_defdiv_log(fb, b, cx, helpers, fac, village, o, tgt_s, ph, act_s, why_s,
                     td, n_ov, n_d, n_ord, max_safe, nm_t, det_t, th_v, atk_rem, atk_th, v_loss, v_gain, unc)
    fb.op('JAlways', offset='dd_ol')

    fb.label('dd_do_detach')
    fb.op('Mov', dst=act_code, src=b.const('i32', ACT_DETACH))
    fb.op('Mov', dst=act_s, src=fb.string('detach'))
    fb.op('Mov', dst=why_s, src=fb.string('detach'))
    _emit_remove_overlap(fb, b, cx, cand, overlap, detach, ci, tmp_d)
    rec2 = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec2)
    b.put(rec2, 'v', village)
    b.put(rec2, 't', now)
    b.put(rec2, 'act', act_code)
    b.put(rec2, 'n_ord', n_ord)
    b.put(rec2, 'th', th_v)
    b.put(rec2, 'detach', detach)
    b.call('haxe.ds.ObjectMap.set', cache_map, fb.dyn(o), fb.dyn(rec2))
    _emit_defdiv_log(fb, b, cx, helpers, fac, village, o, tgt_s, ph, act_s, why_s,
                     td, n_ov, n_d, n_ord, max_safe, nm_t, det_t, th_v, atk_rem, atk_th, v_loss, v_gain, unc)
    fb.op('JAlways', offset='dd_ol')

    fb.label('dd_do_recall_val')
    fb.op('Mov', dst=act_code, src=b.const('i32', ACT_RECALL))
    fb.op('Mov', dst=act_s, src=fb.string('recall'))
    fb.op('Mov', dst=why_s, src=fb.string('val_def'))
    rec3 = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec3)
    b.put(rec3, 'v', village)
    b.put(rec3, 't', now)
    b.put(rec3, 'act', act_code)
    b.put(rec3, 'n_ord', n_ord)
    b.put(rec3, 'th', th_v)
    b.put(rec3, 'detach', _new_array(fb, b, cx))
    b.call('haxe.ds.ObjectMap.set', cache_map, fb.dyn(o), fb.dyn(rec3))
    _emit_defdiv_log(fb, b, cx, helpers, fac, village, o, tgt_s, ph, act_s, why_s,
                     td, n_ov, n_d, n_ord, max_safe, nm_t, det_t, th_v, atk_rem, atk_th, v_loss, v_gain, unc)
    fb.op('JAlways', offset='dd_ol')

    fb.label('dd_drop')
    b.call('haxe.ds.ObjectMap.remove', cache_map, fb.dyn(o))
    fb.op('JAlways', offset='dd_ol')

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
