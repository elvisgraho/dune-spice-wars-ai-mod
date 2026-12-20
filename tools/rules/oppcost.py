"""20-day incremental opportunity-cost valuation and race-delta check (EARLY-PRESSURE.md Stage 3B).

Action-specific gains for `PM_PILLAGE` (2d), `PM_LIBERATE` (6d + live Fremen/Atreides bonuses) and
`PM_ANNEX` (6d hold + denial - live Authority cost) priced with `econ._res_value` (no `VAL_ENEMY = 2`
or `VAL_MB = 1e6`). Survivability-aware replacement risk restores full `maxLife` cost for wounded
veterans; baseline deduction never double-charges; separate race-delta check via `bks.REAL_ETA`,
`bks.SOON`, `bks.SOON_D`. Zero side effects: no `joint_post`, `sfail`, orders, or `PathGrid`."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.econ import BANK_W, _res_value, value_table
from rules.game_data import game_rows
from rules.need import emit_need
from rules.pressmode import PM_ANNEX, PM_LIBERATE, PM_PILLAGE
from rules.value import VAL_AIW_DAY, VAL_DAYS, VAL_PW_K, VAL_SPICE_DAY, VAL_VILLAGE_DAY, VAL_WIND

AUTH_BASE_VAL, AUTH_TARGET, AUTH_BANK = 12.0, 8, 100
PILLAGE_LOOT_D, PILLAGE_BASE_LOOT, PILLAGE_DENY_W = 3.0, 150.0, 0.25
LIB_DENY_W, ANNEX_DENY_W = 0.70, 0.65
JAMIS_AUTH, FREEDOM_SOL = 70.0, 500.0
RACE_HIT_CAP, RACE_HIT_PIL = 6.0, 2.0
RACE_FLIP_BONUS, RACE_VETO = 5000.0, -1000000000.0


def _clamp(fb, reg, lo=None, hi=None):
    """Clamp f64 `reg` in place to `[lo, hi]` (each an optional f64 reg)."""
    u = _uid('clp')
    if lo is not None:
        fb.op('JSGte', a=reg, b=lo, offset=u + 'l')
        fb.op('Mov', dst=reg, src=lo)
        fb.label(u + 'l')
    if hi is not None:
        fb.op('JSLte', a=reg, b=hi, offset=u + 'h')
        fb.op('Mov', dst=reg, src=hi)
        fb.label(u + 'h')


def _daily_output(fb, b, cx, v, rv, daily):
    """Emit `daily` (f64 reg) = 1-day Solari-eq output of village `v` using precomputed `rv` map."""
    tab = value_table()
    f, q, zero = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), b.const('f64', 0)
    fb.op('Mov', dst=daily, src=zero)
    up = b.field(v, 'upgrades')
    fb.op('JNull', reg=up, offset='oc_sum')
    gk = cx.fn('logic.Upgrades.getKind')
    gkt = [a.value for a in cx.code.types[gk.type.value].definition.args]
    gkn = [fb.reg(t_) for t_ in gkt[2:]]
    for r_ in gkn:
        fb.op('Null', dst=r_)
    ku = fb.reg(cx.code.types[gk.type.value].definition.ret.value)
    for kind, (prod, upk) in tab.items():
        nxt, ks = _uid('ocb'), fb.string(kind)
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[up, ks] + gkn)
        fb.op('JNull', reg=ku, offset=nxt)
        fb.op('Mov', dst=f, src=b.call('logic.Upgrades.getUpgradeFactor', up, ks))
        for ri, amt, wind in prod:
            fb.op('Mul', dst=q, a=rv[ri], b=_ratio(fb, b, amt * (VAL_WIND if wind else 1)))
            fb.op('Mul', dst=q, a=q, b=f)
            fb.op('Add', dst=daily, a=daily, b=q)
        for ri, qty in upk:
            fb.op('Mul', dst=q, a=rv[ri], b=_ratio(fb, b, qty))
            fb.op('Sub', dst=daily, a=daily, b=q)
        fb.label(nxt)
    fb.label('oc_sum')
    _clamp(fb, daily, lo=zero)
    fb.op('Add', dst=daily, a=daily, b=b.const('f64', VAL_VILLAGE_DAY))
    vz = b.call('ent.Entity.get_zone', v)
    fb.op('JNull', reg=vz, offset='oc_zd')
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', vz), offset='oc_nsp')
    fb.op('Add', dst=daily, a=daily, b=b.const('f64', VAL_SPICE_DAY))
    fb.label('oc_nsp')
    aw = fb.get(vz, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=aw, offset='oc_zd')
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=aw)
    fb.op('JSLte', a=awf, b=zero, offset='oc_zd')
    fb.op('Mul', dst=awf, a=awf, b=b.const('f64', VAL_AIW_DAY))
    fb.op('Add', dst=daily, a=daily, b=awf)
    fb.label('oc_zd')


def _army_health_factors(fb, b, cx, fac, wound_k, miss_share):
    """Compute `wound_k` (mean 1 / clamp(lifeRatio, 0.25, 1.0), capped at 2.5: restores full maxLife cost
    of wounded veterans) and `miss_share` (mean missing life share, capped at 0.5 for Atreides heal credit)."""
    f64 = cx.t('f64')
    zero, one = b.const('f64', 0), b.const('f64', 1)
    fb.op('Mov', dst=wound_k, src=one)
    fb.op('Mov', dst=miss_share, src=zero)
    arr, alen = _my_armies(fb, b, fac, 'ah_done')
    i, cnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    inv_sum, miss_sum, lr, q = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=inv_sum, src=zero)
    fb.op('Mov', dst=miss_sum, src=zero)
    floor_lr = _ratio(fb, b, 0.25)
    a = _army_loop(fb, b, arr, alen, i, 'ah_l', 'ah_end')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='ah_l')
    fb.op('JSLte', a=b.call('ent.Entity.get_maxLife', a), b=zero, offset='ah_l')
    fb.op('Mov', dst=lr, src=b.call('ent.Entity.get_lifeRatio', a))
    _clamp(fb, lr, lo=floor_lr, hi=one)
    fb.op('SDiv', dst=q, a=one, b=lr)
    fb.op('Add', dst=inv_sum, a=inv_sum, b=q)
    fb.op('Sub', dst=q, a=one, b=lr)
    fb.op('Add', dst=miss_sum, a=miss_sum, b=q)
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset='ah_l')
    fb.label('ah_end')
    fb.op('JSLte', a=cnt, b=b.const('i32', 0), offset='ah_done')
    fb.op('ToSFloat', dst=q, src=cnt)
    fb.op('SDiv', dst=wound_k, a=inv_sum, b=q)
    _clamp(fb, wound_k, hi=_ratio(fb, b, 2.5))
    fb.op('SDiv', dst=miss_share, a=miss_sum, b=q)
    _clamp(fb, miss_share, hi=_ratio(fb, b, 0.5))
    fb.label('ah_done')


def build_oppcost(cx, helpers):
    """aimod_oppcost(fac, v, vo, mode_i32, own_pw, their_pw, base_val, delay_d, auth_conflict) -> f64:
    20-day incremental net value (Solari-eq) with survivability-aware replacement risk, non-double-charged
    baseline deduction and separate race-delta veto/bonus."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure'), cx.t('ent.Faction'), i32,
                 f64, f64, f64, f64, cx.t('bool')], f64)
    b = B(fb)
    res, zero, one = fb.reg(f64), b.const('f64', 0), b.const('f64', 1)
    fb.op('Mov', dst=res, src=zero)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', 1), offset='end')
    fb.op('JSLte', a=3, b=b.const('i32', 0), offset='end')

    ridx = {r['id']: idx for idx, r in enumerate(game_rows('resource', False))}
    ri_sol, ri_mp, ri_au, ri_st = ridx['Solari'], ridx['Manpower'], ridx['Authority'], ridx['Standing']
    tab = value_table()
    used = sorted({ri for prod, upk in tab.values() for ri, *_ in prod + upk} | {ri_sol, ri_mp})
    rv = {}
    for ri in used:
        rv[ri] = fb.reg(f64)
        _res_value(fb, b, cx, 0, ri, rv[ri])

    au_need, rv_au = fb.reg(f64), fb.reg(f64)
    emit_need(fb, b, cx, 0, ri_au, 'Authority', AUTH_TARGET, AUTH_BANK, None, BANK_W, au_need)
    fb.op('Add', dst=rv_au, a=au_need, b=one)
    _clamp(fb, rv_au, lo=zero)
    fb.op('Mul', dst=rv_au, a=rv_au, b=b.const('f64', AUTH_BASE_VAL))

    daily, wound_k, miss_share = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    _daily_output(fb, b, cx, 1, rv, daily)
    _army_health_factors(fb, b, cx, 0, wound_k, miss_share)

    # Survivability-aware replacement cost (scaled by wound_k so wounded veterans are priced at full maxLife)
    full_cost, loss_frac, repl_risk, q, mp_sc = (fb.reg(f64) for _ in range(5))
    fb.op('SDiv', dst=mp_sc, a=rv[ri_mp], b=b.const('f64', 12))
    _clamp(fb, mp_sc, lo=_ratio(fb, b, 0.5))
    fb.op('Mov', dst=full_cost, src=zero)
    fb.op('JSLte', a=4, b=zero, offset='fc_ok')
    fb.op('Mul', dst=full_cost, a=4, b=wound_k)
    fb.op('Mul', dst=full_cost, a=full_cost, b=b.const('f64', VAL_PW_K))
    fb.op('SDiv', dst=full_cost, a=full_cost, b=b.const('f64', 1000))
    fb.op('Mul', dst=full_cost, a=full_cost, b=mp_sc)
    fb.label('fc_ok')

    fb.op('Mov', dst=loss_frac, src=one)
    fb.op('JSLte', a=4, b=zero, offset='lf_ok')
    fb.op('Mov', dst=loss_frac, src=_ratio(fb, b, 0.05))
    fb.op('JSLte', a=5, b=zero, offset='lf_ok')
    fb.op('SDiv', dst=q, a=5, b=4)
    fb.op('Mul', dst=q, a=q, b=q)
    fb.op('Mul', dst=loss_frac, a=q, b=_ratio(fb, b, 0.45))
    _clamp(fb, loss_frac, lo=_ratio(fb, b, 0.05), hi=_ratio(fb, b, 0.95))
    fb.label('lf_ok')
    fb.op('Mul', dst=q, a=wound_k, b=_ratio(fb, b, 0.5))
    fb.op('Add', dst=q, a=q, b=_ratio(fb, b, 0.5))
    _clamp(fb, q, hi=_ratio(fb, b, 1.5))
    fb.op('Mul', dst=repl_risk, a=full_cost, b=loss_frac)
    fb.op('Mul', dst=repl_risk, a=repl_risk, b=q)

    # Bounded AtreidesOfficers heal credit (applied only after success against lower Standing)
    dvl = b.call('ent.Faction.get_developments', 0)
    heal_cred = fb.reg(f64)
    fb.op('Mov', dst=heal_cred, src=zero)
    fb.op('JNull', reg=2, offset='no_heal')
    fb.op('JNull', reg=dvl, offset='no_heal')
    fb.op('JFalse', cond=b.call('logic.faction.Developments.has', dvl, fb.string('AtreidesOfficers')), offset='no_heal')
    fb.op('JSLte', a=b.call('ent.Faction.getResource', 0, b.const('i32', ri_st)),
          b=b.call('ent.Faction.getResource', 2, b.const('i32', ri_st)), offset='no_heal')
    fb.op('Sub', dst=q, a=one, b=loss_frac)
    fb.op('Mul', dst=heal_cred, a=full_cost, b=miss_share)
    fb.op('Mul', dst=heal_cred, a=heal_cred, b=q)
    fb.label('no_heal')

    # Action-specific 20-day gain
    gain = fb.reg(f64)
    fb.op('Mov', dst=gain, src=zero)
    fb.op('JNotEq', a=3, b=b.const('i32', PM_PILLAGE), offset='m_lib')
    fb.op('Mul', dst=gain, a=daily, b=_ratio(fb, b, PILLAGE_LOOT_D))
    fb.op('Mul', dst=q, a=rv[ri_sol], b=b.const('f64', PILLAGE_BASE_LOOT))
    fb.op('Add', dst=gain, a=gain, b=q)
    fb.op('JNull', reg=2, offset='pil_sub')
    fb.op('Mul', dst=q, a=daily, b=_ratio(fb, b, (VAL_DAYS - 2.0) * PILLAGE_DENY_W))
    fb.op('Add', dst=gain, a=gain, b=q)
    fb.label('pil_sub')
    fb.op('Sub', dst=gain, a=gain, b=repl_risk)
    fb.op('JAlways', offset='base_ded')

    fb.label('m_lib')
    fb.op('JNotEq', a=3, b=b.const('i32', PM_LIBERATE), offset='m_anx')
    fb.op('JNull', reg=2, offset='lib_sub')
    fb.op('Mul', dst=gain, a=daily, b=_ratio(fb, b, (VAL_DAYS - 6.0) * LIB_DENY_W))
    fobj = fb.reg(cx.t('ent.Object'))
    fb.op('Mov', dst=fobj, src=0)
    _has_trait(fb, b, cx, fobj, 'JamisPassive', 'has_jamis')
    fb.op('JAlways', offset='no_jamis')
    fb.label('has_jamis')
    fb.op('Mul', dst=q, a=rv_au, b=b.const('f64', JAMIS_AUTH))
    fb.op('Add', dst=gain, a=gain, b=q)
    fb.label('no_jamis')
    fb.op('JNull', reg=dvl, offset='no_stf')
    fb.op('JFalse', cond=b.call('logic.faction.Developments.has', dvl, fb.string('SpreadingTheFaith')), offset='no_stf')
    fb.op('Mul', dst=q, a=rv[ri_sol], b=b.const('f64', FREEDOM_SOL))
    fb.op('Add', dst=gain, a=gain, b=q)
    fb.label('no_stf')
    fb.op('Add', dst=gain, a=gain, b=heal_cred)
    fb.label('lib_sub')
    fb.op('Sub', dst=gain, a=gain, b=repl_risk)
    fb.op('JAlways', offset='base_ded')

    fb.label('m_anx')
    fb.op('JNotEq', a=3, b=b.const('i32', PM_ANNEX), offset='end')
    fb.op('Mul', dst=gain, a=daily, b=b.const('f64', VAL_DAYS - 6))
    fb.op('JNull', reg=2, offset='anx_cost')
    fb.op('Mul', dst=q, a=daily, b=_ratio(fb, b, (VAL_DAYS - 6.0) * ANNEX_DENY_W))
    fb.op('Add', dst=gain, a=gain, b=q)
    fb.op('Add', dst=gain, a=gain, b=heal_cred)
    fb.label('anx_cost')
    fb.op('Mul', dst=q, a=_annex_cost(fb, b, cx, 1, 0, 'Annex'), b=rv_au)
    fb.op('Sub', dst=gain, a=gain, b=q)
    fb.op('Sub', dst=gain, a=gain, b=repl_risk)

    # Displaced baseline deduction (never double-charged)
    fb.label('base_ded')
    fb.op('JSLte', a=6, b=zero, offset='race_chk')
    fb.op('JFalse', cond=8, offset='base_prop')
    fb.op('Sub', dst=gain, a=gain, b=6)
    fb.op('JAlways', offset='race_chk')
    fb.label('base_prop')
    fb.op('SDiv', dst=q, a=7, b=b.const('f64', VAL_DAYS))
    _clamp(fb, q, lo=zero, hi=one)
    fb.op('Mul', dst=q, a=q, b=6)
    fb.op('Sub', dst=gain, a=gain, b=q)

    # Separate race-delta check (bks.REAL_ETA, bks.SOON, bks.SOON_D)
    fb.label('race_chk')
    fb.op('Mov', dst=res, src=gain)
    eta_max, eta_m = b.const('f64', bks.ETA_MAX), _global_map(fb, b, cx, bks.REAL_ETA)
    our_fin = _map_val(fb, b, cx, eta_m, 0, 'end')
    fb.op('JSLte', a=our_fin, b=zero, offset='end')
    fb.op('JSGte', a=our_fin, b=eta_max, offset='end')
    st = _state(fb, b, cx)
    soon_f = b.as_a(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SOON), fb.dyn(st)), 'ent.Faction', 'end')
    soon_d = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.SOON_D), st, 'end')
    fb.op('JSLte', a=soon_d, b=zero, offset='end')
    fb.op('JSGte', a=soon_d, b=eta_max, offset='end')

    # Track both earliest rival (rival_f, rival_d) and second-earliest rival (rival2_d) across all live rivals
    rival_f, rival_d, rival2_d = fb.reg(cx.t('ent.Faction')), fb.reg(f64), fb.reg(f64)
    fb.op('Null', dst=rival_f)
    fb.op('Mov', dst=rival_d, src=eta_max)
    fb.op('Mov', dst=rival2_d, src=eta_max)
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='rv_fb')
    fi, fn, xd = fb.reg(i32), b.field(facs, 'length'), fb.reg(f64)
    xe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=fi, src=b.const('i32', 0))
    b.loop_head('rf_l')
    fb.op('JSGte', a=fi, b=fn, offset='rv_have')
    xf = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction')
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=xf, offset='rf_l')
    fb.op('JEq', a=xf, b=0, offset='rf_l')
    fb.op('Mov', dst=xe, src=xf)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', xe), offset='rf_l')
    _map_val(fb, b, cx, eta_m, xf, 'rf_l', dst=xd)
    fb.op('JSLte', a=xd, b=zero, offset='rf_l')
    fb.op('JSGte', a=xd, b=eta_max, offset='rf_l')
    fb.op('JSGte', a=xd, b=rival_d, offset='rf_2')
    fb.op('Mov', dst=rival2_d, src=rival_d)
    fb.op('Mov', dst=rival_d, src=xd)
    fb.op('Mov', dst=rival_f, src=xf)
    fb.op('JAlways', offset='rf_l')
    fb.label('rf_2')
    fb.op('JSGte', a=xd, b=rival2_d, offset='rf_l')
    fb.op('Mov', dst=rival2_d, src=xd)
    fb.op('JAlways', offset='rf_l')

    fb.label('rv_fb')
    fb.op('JEq', a=soon_f, b=0, offset='end')
    fb.op('Mov', dst=rival_f, src=soon_f)
    fb.op('Mov', dst=rival_d, src=soon_d)

    fb.label('rv_have')
    fb.op('JNull', reg=rival_f, offset='end')
    fb.op('JSGte', a=rival_d, b=eta_max, offset='end')
    # Recalculate earliest victory across ALL factions after the proposed action:
    # rival_post = min(rival_d + hit_d, rival2_d) when attacking rival_f, else rival_d
    our_post, rival_post = fb.reg(f64), fb.reg(f64)
    fb.op('Add', dst=our_post, a=our_fin, b=7)
    fb.op('Mov', dst=rival_post, src=rival_d)
    fb.op('JNull', reg=2, offset='rp_ok')
    fb.op('JNotEq', a=2, b=rival_f, offset='rp_ok')
    hit_d = fb.reg(f64)
    fb.op('Mov', dst=hit_d, src=b.const('f64', RACE_HIT_CAP))
    fb.op('JNotEq', a=3, b=b.const('i32', PM_PILLAGE), offset='rh_ok')
    fb.op('Mov', dst=hit_d, src=b.const('f64', RACE_HIT_PIL))
    fb.label('rh_ok')
    fb.op('Add', dst=rival_post, a=rival_d, b=hit_d)
    fb.op('JSGte', a=rival2_d, b=eta_max, offset='rp_ok')
    fb.op('JSLte', a=rival_post, b=rival2_d, offset='rp_ok')
    fb.op('Mov', dst=rival_post, src=rival2_d)
    fb.label('rp_ok')
    fb.op('JSGte', a=our_fin, b=rival_d, offset='rc_flip')
    fb.op('JSLt', a=our_post, b=rival_post, offset='end')
    fb.op('Mov', dst=res, src=b.const('f64', RACE_VETO))
    fb.op('JAlways', offset='end')

    fb.label('rc_flip')
    fb.op('JSLte', a=rival_post, b=our_post, offset='end')
    fb.op('Add', dst=res, a=res, b=b.const('f64', RACE_FLIP_BONUS))

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()
