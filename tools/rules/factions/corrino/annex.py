"""Corrino Annex valuation & bkden helpers (1-hop Main Base ring, dual-base overlap, 2x quirks, quadratic cost ROI).

Corrino pays Outpost_DistanceCost_MRatio = 3 (+200% Authority distance surcharge) while every 1-hop village around
Main Base #1 or #2 receives +10 Solari/d, +3 Water, -10% build cost, -30% wonder upkeep, +1 building slot, and +100%
(2x) ALL village quirk effects (ImperialTaxes + Megalopolis + ImperialAdministration; stacking 2x on dual-base overlap).
"""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403
from rules.common import _ratio, _uid

CORRINO_ADJ_W = 1.65        # post-cost factor for getDistanceToPlayerBase == 1 (1 active Main Base)
CORRINO_ADJ2_W = 2.2        # post-cost factor for dual-base overlap (>= 2 active Main Bases bordering z)
CORRINO_B2_ADJ_W = 2.6      # post-cost factor for 1-hop Main Base ring once nb_bases >= 2 (sweep Base #2 ring)
CORRINO_B2_ADJ2_W = 3.2     # post-cost factor for dual-base overlap once nb_bases >= 2
CORRINO_ADJ1_FLAT = 50.0    # pre-cost flat bonus for 1 adjacent active Main Base (Solari/Water/cost/upkeep/+1 slot)
CORRINO_ADJ2_FLAT = 100.0   # pre-cost flat bonus for dual-base overlap (buffs stack 2x natively)
CORRINO_B2_RING_FLAT = 120.0  # extra pre-cost flat bonus on 1-hop ring once Base #2 lands (nb_bases >= 2)
CORRINO_B2_NEU_FLAT = 80.0  # extra pre-cost flat bonus for neutral / freshly-liberated 1-hop Base #2 ring villages
CORRINO_RING_WAIT_K = 2.0   # aswap hold: wait for a Corrino 1-hop ring t1 over a non-1-hop pick while c1 <= this * c2
ANNEX_GEO_WAIT_K = 2.5      # aswap hold: wait for a needed 1st GeothermalEnergy t1 over a plain pick while c1 <= this * c2
CORRINO_QUIRK_ANY = 20.0    # per reconned villageTrait on Corrino 1-hop (ImperialAdministration 2x ALL quirks; 2x dual)
CORRINO_QUIRK_SOL_ADD = 10.0  # extra kicker per Solari/Econ quirk on Corrino 1-hop (2x dual)
ANNEX_QUIRK_BASE = 12       # per Solari/Econ quirk for non-Corrino or non-1-hop villages
SOL_QUIRK_IDS = ('Merchants', 'DataBrokers', 'SupplyChains', 'WaterTraders', 'GlassSculptors',
                 'IngeniousMind', 'HardWorkers', 'Versatile', 'DesertMiners', 'WellDiggers')


def _has_fac_trait(fb, b, cx, obj, fac, tid, yes):
    """Jump to `yes` when `obj` has trait `tid` for `fac` (TraitsManager.has arg4=forFaction, FoW-safe)."""
    tm = b.call('ent.Object.get_traits', obj)
    no = _uid('hfn')
    fb.op('JNull', reg=tm, offset=no)
    hf = cx.fn('logic.TraitsManager.has')
    ha = [a.value for a in cx.code.types[hf.type.value].definition.args]
    assert ha[4] == cx.t('ent.Faction'), f'TraitsManager.has arg4 mismatch: {ha[4]}'
    regs = [tm, fb.string(tid)] + [fac if k == 4 else fb.reg(ha[k]) for k in range(2, len(ha))]
    for k in range(2, len(ha)):
        if k != 4:
            fb.op('Null', dst=regs[k])
    hr = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=hr, fun=hf.findex.value, args=regs)
    fb.op('JTrue', cond=hr, offset=yes)
    fb.label(no)


def emit_count_active_bases(fb, b, cx, fac, is_cor):
    """i32 register: count of active Main Bases in `fac.mainBases` when `is_cor` is True (else 0)."""
    cnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    done, lp = _uid('nbd'), _uid('nbl')
    fb.op('JFalse', cond=is_cor, offset=done)
    mbs = b.field(fac, 'mainBases')
    fb.op('JNull', reg=mbs, offset=done)
    idx = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=idx, src=b.const('i32', 0))
    b.loop_head(lp)
    fb.op('JSGte', a=idx, b=b.field(mbs, 'length'), offset=done)
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, idx), 'ent.Structure')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=mb, offset=lp)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset=lp)
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset=lp)
    fb.label(done)
    return cnt


def emit_need_geo(fb, b, cx, fac, geo_want, mine, mn, j, te, zi, min_structs):
    """bool register: True when `geo_want`, `mn >= min_structs`, and `fac` owns 0 GeothermalEnergy villages."""
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    done, lp, found = _uid('ngd'), _uid('ngl'), _uid('ngf')
    fb.op('JFalse', cond=geo_want, offset=done)
    fb.op('JSLt', a=mn, b=b.const('i32', min_structs), offset=done)
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=mn, offset=found)
    t = b.cast(b.call('hl.types.ArrayObj.getDyn', mine, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=t, offset=lp)
    fb.op('Mov', dst=te, src=t)
    tz = b.call('ent.Entity.get_zone', te)
    fb.op('JNull', reg=tz, offset=lp)
    fb.op('JNotEq', a=b.field(tz, 'owner'), b=fac, offset=lp)
    _has_fac_trait(fb, b, cx, tz, fac, 'GeothermalEnergy', done)
    fb.op('JAlways', offset=lp)
    fb.label(found)
    fb.op('Bool', dst=out, value=True)
    fb.label(done)
    return out


def emit_is_corrino(fb, b, cx, fac):
    """bool register = True when `fac.kind` is 'Corrino'."""
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    done = _uid('icor')
    kd = b.field(fac, 'kind')
    fb.op('JNull', reg=kd, offset=done)
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('Corrino'))), b=b.const('i32', 0), offset=done)
    fb.op('Bool', dst=out, value=True)
    fb.label(done)
    return out


def build_quirk_map(fb, b, cx, one_f):
    """StringMap populated with Solari/Econ village quirk ids (`SOL_QUIRK_IDS`)."""
    qmap, qmv = fb.reg(cx.t('haxe.ds.StringMap')), fb.reg(cx.t('void'))
    fb.op('New', dst=qmap)
    fb.op('Call1', dst=qmv, fun=cx.fn('haxe.ds.$StringMap.__constructor__').findex.value, arg0=qmap)
    qset, qone = cx.fn('haxe.ds.StringMap.set').findex.value, fb.dyn(one_f)
    for qid in SOL_QUIRK_IDS:
        fb.op('Call3', dst=qmv, fun=qset, arg0=qmap, arg1=fb.string(qid), arg2=qone)
    return qmap


def emit_corrino_pre_cost(fb, b, cx, fac, z, s2, se, is_cor, cor_dual, nb_bases, hz2, sc, qmap, qadd, k1, j, te, zi):
    """Pre-cost Corrino 1-hop / dual-base detection, unconditional flat ring buff, Base #2 1-hop ring sweep,
    and FoW-safe villageTraits quirks.

    Sets `cor_dual` (bool). When `is_cor` and `hz2 == 1`, adds `CORRINO_ADJ1_FLAT` (+50) or `CORRINO_ADJ2_FLAT` (+100),
    plus once Base #2 lands (`nb_bases >= 2`) adds `CORRINO_B2_RING_FLAT` (+120) and `CORRINO_B2_NEU_FLAT` (+80) for
    neutral / freshly-liberated 1-hop ring villages; credits EVERY reconned `villageTrait` (+20/+40) plus an extra
    Solari/Econ kicker (+10/+20). Other candidates keep `+ANNEX_QUIRK_BASE` (+12) per reconned Solari/Econ quirk.
    """
    cd_l, cd_flat, cd_f2, cd_b2, cd_d = _uid('cdl'), _uid('cdf'), _uid('cd2'), _uid('cdb'), _uid('cdd')
    fb.op('Bool', dst=cor_dual, value=False)
    fb.op('JFalse', cond=is_cor, offset=cd_d)
    fb.op('JNotEq', a=hz2, b=b.const('i32', 1), offset=cd_d)
    mbs_c, nb_c = b.field(fac, 'mainBases'), b.field(z, 'neighbors')
    for r_ in (mbs_c, nb_c):
        fb.op('JNull', reg=r_, offset=cd_flat)
    fb.op('JSLt', a=b.field(mbs_c, 'length'), b=b.const('i32', 2), offset=cd_flat)
    for r_ in (k1, j):
        fb.op('Mov', dst=r_, src=zi)
    b.loop_head(cd_l)
    fb.op('JSGte', a=j, b=b.field(mbs_c, 'length'), offset=cd_flat)
    mbc = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs_c, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=mbc, offset=cd_l)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mbc), offset=cd_l)
    fb.op('Mov', dst=te, src=mbc)
    mbz = b.call('ent.Entity.get_zone', te)
    fb.op('JNull', reg=mbz, offset=cd_l)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', nb_c, fb.dyn(mbz)), offset=cd_l)
    fb.op('Incr', dst=k1)
    fb.op('JSLt', a=k1, b=b.const('i32', 2), offset=cd_l)
    fb.op('Bool', dst=cor_dual, value=True)
    fb.label(cd_flat)
    fb.op('JTrue', cond=cor_dual, offset=cd_f2)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', CORRINO_ADJ1_FLAT))
    fb.op('JAlways', offset=cd_b2)
    fb.label(cd_f2)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', CORRINO_ADJ2_FLAT))
    fb.label(cd_b2)
    fb.op('JSLt', a=nb_bases, b=b.const('i32', 2), offset=cd_d)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', se), offset=cd_d)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', CORRINO_B2_RING_FLAT + CORRINO_B2_NEU_FLAT))
    fb.label(cd_d)
    # Reconned village quirks (FoW-safe via isReconnedFaction): Corrino 1-hop doubles ALL quirks + Solari kicker
    qk_r, qk_l, qk_d = _uid('qkr'), _uid('qkl'), _uid('qkd')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', s2, fac), offset=qk_d)
    vta = b.cast(fb.get(s2, 'villageTraits', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=vta, offset=qk_d)
    qany = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=qany, src=b.const('f64', 0))
    fb.op('Mov', dst=qadd, src=b.const('f64', ANNEX_QUIRK_BASE))
    fb.op('JFalse', cond=is_cor, offset=qk_r)
    fb.op('JNotEq', a=hz2, b=b.const('i32', 1), offset=qk_r)
    fb.op('Mov', dst=qany, src=b.const('f64', CORRINO_QUIRK_ANY))
    fb.op('Mov', dst=qadd, src=b.const('f64', CORRINO_QUIRK_SOL_ADD))
    fb.op('JFalse', cond=cor_dual, offset=qk_r)
    fb.op('Mov', dst=qany, src=b.const('f64', 2 * CORRINO_QUIRK_ANY))
    fb.op('Mov', dst=qadd, src=b.const('f64', 2 * CORRINO_QUIRK_SOL_ADD))
    fb.label(qk_r)
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(qk_l)
    fb.op('JSGte', a=j, b=b.field(vta, 'length'), offset=qk_d)
    qel = b.call('hl.types.ArrayObj.getDyn', vta, j)
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=qel, offset=qk_l)
    fb.op('Add', dst=sc, a=sc, b=qany)
    fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', qmap, b.cast(qel, 'String')), offset=qk_l)
    fb.op('Add', dst=sc, a=sc, b=qadd)
    fb.op('JAlways', offset=qk_l)
    fb.label(qk_d)


def emit_corrino_cost_roi(fb, b, is_cor, hz2, hs, exempt, nsp, is_geo, need_geo, sc, c, cmin):
    """Apply an extra * cmin / c for Corrino (total cost factor (cmin / c)^2) to suppress far 2-hop
    pickWeight leaks, EXCEPT on 1-hop Main Base ring villages (hz2 == 1), Spice #1/#2 (non-SPICE_ANY
    with nsp < 2), or a needed 1st GeothermalEnergy village (need_geo)."""
    sk, sp_chk, g_chk = _uid('croi'), _uid('crsp'), _uid('crge')
    fb.op('JFalse', cond=is_cor, offset=sk)
    fb.op('JEq', a=hz2, b=b.const('i32', 1), offset=sk)
    fb.op('JFalse', cond=hs, offset=sp_chk)
    fb.op('JTrue', cond=exempt, offset=sp_chk)
    fb.op('JSLt', a=nsp, b=b.const('i32', 2), offset=sk)
    fb.label(sp_chk)
    fb.op('JFalse', cond=is_geo, offset=g_chk)
    fb.op('JTrue', cond=need_geo, offset=sk)
    fb.label(g_chk)
    fb.op('Mul', dst=sc, a=sc, b=cmin)
    fb.op('SDiv', dst=sc, a=sc, b=c)
    fb.label(sk)


def emit_corrino_post_cost(fb, b, is_cor, cor_dual, nb_bases, hz2, se, sc):
    """Post-cost Corrino 1-hop Main Base ring multiplier: 1.65x / 2.2x before Base #2 (and for enemy-owned 1-hop
    villages, which already get HOME_RECLAIM_W), raised to 2.6x / 3.2x once nb_bases >= 2 for neutral 1-hop villages."""
    c2, b2, b2d, cd, std = _uid('cor2'), _uid('cob2'), _uid('cobd'), _uid('cord'), _uid('cost')
    fb.op('JFalse', cond=is_cor, offset=cd)
    fb.op('JNotEq', a=hz2, b=b.const('i32', 1), offset=cd)
    fb.op('JSLt', a=nb_bases, b=b.const('i32', 2), offset=std)
    fb.op('JNull', reg=b.call('ent.Entity.get_owner', se), offset=b2)
    fb.label(std)
    fb.op('JTrue', cond=cor_dual, offset=c2)
    fb.op('Mul', dst=sc, a=sc, b=_ratio(fb, b, CORRINO_ADJ_W))
    fb.op('JAlways', offset=cd)
    fb.label(c2)
    fb.op('Mul', dst=sc, a=sc, b=_ratio(fb, b, CORRINO_ADJ2_W))
    fb.op('JAlways', offset=cd)
    fb.label(b2)
    fb.op('JTrue', cond=cor_dual, offset=b2d)
    fb.op('Mul', dst=sc, a=sc, b=_ratio(fb, b, CORRINO_B2_ADJ_W))
    fb.op('JAlways', offset=cd)
    fb.label(b2d)
    fb.op('Mul', dst=sc, a=sc, b=_ratio(fb, b, CORRINO_B2_ADJ2_W))
    fb.label(cd)


def emit_priority_holds(fb, b, cx, fac, is_cor, exempt, nsp, need_geo, t1, pick, gdb, gnull, cost_of, zero, c2, stand):
    """Hold a Corrino 1-hop Main Base ring `t1` over a non-1-hop `pick` (c1 <= CORRINO_RING_WAIT_K * c2),
    or a needed 1st GeothermalEnergy `t1` over a non-Geothermal `pick` (c1 <= ANNEX_GEO_WAIT_K * c2),
    while earning Authority. Never blocks an affordable Spice #1/#2 `pick` (non-SPICE_ANY & nsp < 2)."""
    sk, p_ok, chk_geo, do_cmp = _uid('phk'), _uid('php'), _uid('phg'), _uid('phc')
    fb.op('JSLte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)), b=zero, offset=sk)
    zt1 = b.call('ent.Entity.get_zone', t1)
    fb.op('JNull', reg=zt1, offset=sk)
    zpk = b.call('ent.Entity.get_zone', pick)
    fb.op('JNull', reg=zpk, offset=sk)
    fb.op('JTrue', cond=exempt, offset=p_ok)
    fb.op('JSGte', a=nsp, b=b.const('i32', 2), offset=p_ok)
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', zpk), offset=sk)
    fb.label(p_ok)
    k_mul = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k_mul, src=zero)
    h1, h2 = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=h1, src=b.const('i32', 99))
    fb.op('Mov', dst=h2, src=b.const('i32', 99))
    # Rule 1: Corrino 1-hop Main Base ring t1 over non-1-hop pick (never blocks another 1-hop or needed 1st Geothermal)
    fb.op('JFalse', cond=is_cor, offset=chk_geo)
    fb.op('Call3', dst=h1, fun=gdb.findex.value, arg0=zt1, arg1=fac, arg2=gnull)
    fb.op('JNotEq', a=h1, b=b.const('i32', 1), offset=chk_geo)
    fb.op('Call3', dst=h2, fun=gdb.findex.value, arg0=zpk, arg1=fac, arg2=gnull)
    fb.op('JEq', a=h2, b=b.const('i32', 1), offset=sk)
    fb.op('JFalse', cond=need_geo, offset=chk_geo + 'r')
    _has_fac_trait(fb, b, cx, zpk, fac, 'GeothermalEnergy', sk)
    fb.label(chk_geo + 'r')
    fb.op('Mov', dst=k_mul, src=_ratio(fb, b, CORRINO_RING_WAIT_K))
    fb.op('JAlways', offset=do_cmp)
    # Rule 2: Needed 1st GeothermalEnergy t1 over non-Geothermal pick (never blocks a Corrino 1-hop ring pick)
    fb.label(chk_geo)
    fb.op('JFalse', cond=need_geo, offset=sk)
    _has_fac_trait(fb, b, cx, zt1, fac, 'GeothermalEnergy', chk_geo + 'y')
    fb.op('JAlways', offset=sk)
    fb.label(chk_geo + 'y')
    _has_fac_trait(fb, b, cx, zpk, fac, 'GeothermalEnergy', sk)
    fb.op('JFalse', cond=is_cor, offset=chk_geo + 'c')
    fb.op('Call3', dst=h2, fun=gdb.findex.value, arg0=zpk, arg1=fac, arg2=gnull)
    fb.op('JEq', a=h2, b=b.const('i32', 1), offset=sk)
    fb.label(chk_geo + 'c')
    fb.op('Mov', dst=k_mul, src=_ratio(fb, b, ANNEX_GEO_WAIT_K))
    fb.label(do_cmp)
    c1 = fb.reg(cx.t('f64'))
    cost_of(b.cast(fb.dyn(t1), 'ent.Structure'), c1)
    fb.op('JSLte', a=c1, b=zero, offset=sk)
    cost_of(b.cast(fb.dyn(pick), 'ent.Structure'), c2)
    fb.op('JSLte', a=c2, b=zero, offset=sk)
    fb.op('Mul', dst=c2, a=c2, b=k_mul)
    fb.op('JSLte', a=c1, b=c2, offset=stand)
    fb.label(sk)


def emit_bkden_exempt(fb, b, cx, fac, dne, dnmbs, dnmb, dnme, dnbi, dncor, gdb, gnull, keep_lbl, dnco=None):
    """Jump to `keep_lbl` when `dne` is within BUNKER_R of any active Main Base in `dnmbs` (fallback `dnmb`),
    is a Corrino 1-hop Main Base ring village (getDistanceToPlayerBase == 1), or is a neutral Spice village
    while a non-SPICE_ANY faction owns < 2 Spice villages.

    During an active denial save (`bks.denial_need > 0`, `au < need`, `FOOT_IDLE[fac] == null`), bunker and
    Corrino 1-hop exemptions only hold when either `au - cost >= need` or `dne` is strictly closer to `V_TGT`'s
    campaign base than our closest active Main Base (preventing dead-backline 1-hop villages from cannibalizing
    foothold Authority). Spice < 2 remains exempt."""
    fb_mb, mbl, chk_c1 = _uid('dnfb'), _uid('dnml'), _uid('dnc1')
    ring_hit, rm_fb, rm_lp, rm_cmp = _uid('dnrh'), _uid('dnrf'), _uid('dnrl'), _uid('dnrc')
    chk_sp, done = _uid('dnsp'), _uid('dned')
    fb.op('JNull', reg=dnmbs, offset=fb_mb)
    fb.op('JSLte', a=b.field(dnmbs, 'length'), b=b.const('i32', 0), offset=fb_mb)
    fb.op('Mov', dst=dnbi, src=b.const('i32', 0))
    b.loop_head(mbl)
    fb.op('JSGte', a=dnbi, b=b.field(dnmbs, 'length'), offset=chk_c1)
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', dnmbs, dnbi), 'ent.Structure')
    fb.op('Incr', dst=dnbi)
    fb.op('JNull', reg=mb, offset=mbl)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset=mbl)
    fb.op('Mov', dst=dnme, src=mb)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', dne, dnme), b=b.const('f64', BUNKER_R), offset=ring_hit)
    fb.op('JAlways', offset=mbl)
    fb.label(fb_mb)
    fb.op('JNull', reg=dnmb, offset=chk_c1)
    fb.op('Mov', dst=dnme, src=dnmb)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', dne, dnme), b=b.const('f64', BUNKER_R), offset=ring_hit)
    fb.label(chk_c1)
    fb.op('JFalse', cond=dncor, offset=chk_sp)
    dnz1 = b.call('ent.Entity.get_zone', dne)
    fb.op('JNull', reg=dnz1, offset=chk_sp)
    dnhp = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=dnhp, fun=gdb.findex.value, arg0=dnz1, arg1=fac, arg2=gnull)
    fb.op('JNotEq', a=dnhp, b=b.const('i32', 1), offset=chk_sp)
    fb.label(ring_hit)
    dn_need = bks.denial_need(fb, b, cx, fac, keep_lbl)
    fb.op('JSLte', a=dn_need, b=b.const('f64', 0), offset=keep_lbl)
    dn_au = b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))
    fb.op('JSGte', a=dn_au, b=dn_need, offset=keep_lbl)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_IDLE), fb.dyn(fac)),
          offset=keep_lbl)
    cost_r = dnco if dnco is not None else _annex_cost(fb, b, cx, b.cast(dne, 'ent.Structure'), fac)
    dn_rem = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dn_rem, a=dn_au, b=cost_r)
    fb.op('JSGte', a=dn_rem, b=dn_need, offset=keep_lbl)
    vt_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=vt_v, offset=keep_lbl)
    vt_f = b.as_a(vt_v, 'ent.Faction', keep_lbl)
    tgt_mb = bks.camp_base(fb, b, cx, fac, vt_f, keep_lbl)
    min_md = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=min_md, src=b.const('f64', 1 << 30))
    fb.op('JNull', reg=dnmbs, offset=rm_fb)
    fb.op('JSLte', a=b.field(dnmbs, 'length'), b=b.const('i32', 0), offset=rm_fb)
    fb.op('Mov', dst=dnbi, src=b.const('i32', 0))
    b.loop_head(rm_lp)
    fb.op('JSGte', a=dnbi, b=b.field(dnmbs, 'length'), offset=rm_fb)
    rmb = b.cast(b.call('hl.types.ArrayObj.getDyn', dnmbs, dnbi), 'ent.Structure')
    fb.op('Incr', dst=dnbi)
    fb.op('JNull', reg=rmb, offset=rm_lp)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', rmb), offset=rm_lp)
    fb.op('Mov', dst=dnme, src=rmb)
    rmd = b.call('ent.Entity.getDistTo', dnme, tgt_mb)
    fb.op('JSGte', a=rmd, b=min_md, offset=rm_lp)
    fb.op('Mov', dst=min_md, src=rmd)
    fb.op('JAlways', offset=rm_lp)
    fb.label(rm_fb)
    fb.op('JSLt', a=min_md, b=b.const('f64', 1 << 29), offset=rm_cmp)
    fb.op('JNull', reg=dnmb, offset=chk_sp)
    fb.op('Mov', dst=dnme, src=dnmb)
    fb.op('Mov', dst=min_md, src=b.call('ent.Entity.getDistTo', dnme, tgt_mb))
    fb.label(rm_cmp)
    fb.op('JSLt', a=b.call('ent.Entity.getDistTo', dne, tgt_mb), b=min_md, offset=keep_lbl)
    fb.label(chk_sp)
    dnz = b.call('ent.Entity.get_zone', dne)
    fb.op('JNull', reg=dnz, offset=done)
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', dnz), offset=done)
    dnk = b.field(fac, 'kind')
    fb.op('JNull', reg=dnk, offset=chk_sp + 'k')
    for nm in SPICE_ANY:
        fb.op('JEq', a=b.call('String.__compare', dnk, fb.dyn(fb.string(nm))), b=b.const('i32', 0), offset=done)
    fb.label(chk_sp + 'k')
    nsd = fb.get(fac, 'cacheData', 'numSpiceVillages')
    fb.op('JNull', reg=nsd, offset=done)
    dnsp = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=dnsp, src=nsd)
    fb.op('JSLt', a=dnsp, b=b.const('i32', 2), offset=keep_lbl)
    fb.label(done)


def hook_setup(ctx):
    """Annex valuation hook (`setup` stage): Corrino identity, dual-base flag, active base count, and quirk map."""
    ctx.is_cor = emit_is_corrino(ctx.fb, ctx.b, ctx.cx, ctx.fac)
    ctx.cor_dual = ctx.fb.reg(ctx.cx.t('bool'))
    ctx.fb.op('Bool', dst=ctx.cor_dual, value=False)
    ctx.nb_bases = emit_count_active_bases(ctx.fb, ctx.b, ctx.cx, ctx.fac, ctx.is_cor)
    ctx.qmap = build_quirk_map(ctx.fb, ctx.b, ctx.cx, ctx.one_f)
    ctx.qadd = ctx.fb.reg(ctx.cx.t('f64'))
    ctx.fb.op('Mov', dst=ctx.qadd, src=ctx.zero)


def hook_hop_cap_skip(ctx):
    """Annex valuation hook (`hop_cap_skip` stage): Corrino never refunds vanilla's distance penalty."""
    ctx.fb.op('JTrue', cond=ctx.is_cor, offset=ctx.hop_cap_end)


def hook_floor_rescue(ctx):
    """Annex valuation hook (`floor_rescue` stage): rescue negative-score 1-hop Main Base ring villages."""
    skip = _uid('cfl')
    ctx.fb.op('JFalse', cond=ctx.is_cor, offset=skip)
    ctx.fb.op('JEq', a=ctx.hz2, b=ctx.b.const('i32', 1), offset=ctx.floor_pos_lbl)
    ctx.fb.label(skip)


def hook_pre_cost(ctx):
    """Annex valuation hook (`pre_cost` stage): Corrino 1-hop/dual-base ring flat buffs + FoW-safe village quirks."""
    emit_corrino_pre_cost(ctx.fb, ctx.b, ctx.cx, ctx.fac, ctx.z, ctx.s2, ctx.se, ctx.is_cor, ctx.cor_dual,
                          ctx.nb_bases, ctx.hz2, ctx.sc, ctx.qmap, ctx.qadd, ctx.k1, ctx.j, ctx.te, ctx.zi)


def hook_cost_roi(ctx):
    """Annex valuation hook (`cost_roi` stage): Corrino quadratic `(cmin / c)^2` suppression of far 2-hop picks."""
    emit_corrino_cost_roi(ctx.fb, ctx.b, ctx.is_cor, ctx.hz2, ctx.hs, ctx.exempt, ctx.nsp, ctx.is_geo,
                          ctx.need_geo, ctx.sc, ctx.c, ctx.cmin)


def hook_post_cost(ctx):
    """Annex valuation hook (`post_cost` stage): Corrino 1-hop / dual-base post-cost multipliers."""
    emit_corrino_post_cost(ctx.fb, ctx.b, ctx.is_cor, ctx.cor_dual, ctx.nb_bases, ctx.hz2, ctx.se, ctx.sc)


def hook_priority_holds(ctx):
    """Annex valuation hook (`priority_holds` stage): Corrino 1-hop ring & needed 1st GeothermalEnergy swap holds."""
    emit_priority_holds(ctx.fb, ctx.b, ctx.cx, ctx.fac, ctx.is_cor, ctx.exempt, ctx.nsp, ctx.need_geo,
                        ctx.t1, ctx.pick, ctx.gdb, ctx.gnull, ctx.cost_of, ctx.zero, ctx.sc2c, ctx.stand_lbl)
