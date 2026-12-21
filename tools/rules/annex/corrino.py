"""Corrino Annex valuation & bkden helpers (1-hop Main Base ring, dual-base overlap, 2x quirks, quadratic cost ROI).

Corrino pays Outpost_DistanceCost_MRatio = 3 (+200% Authority distance surcharge) while every 1-hop village around
Main Base #1 or #2 receives +10 Solari/d, +3 Water, -10% build cost, -30% wonder upkeep, +1 building slot, and +100%
(2x) ALL village quirk effects (ImperialTaxes + Megalopolis + ImperialAdministration; stacking 2x on dual-base overlap).
"""
from rules.common import *  # noqa: F401,F403
from rules.common import _ratio, _uid

CORRINO_ADJ_W = 1.65        # post-cost factor for getDistanceToPlayerBase == 1 (1 active Main Base)
CORRINO_ADJ2_W = 2.2        # post-cost factor for dual-base overlap (>= 2 active Main Bases bordering z)
CORRINO_ADJ1_FLAT = 50.0    # pre-cost flat bonus for 1 adjacent active Main Base (Solari/Water/cost/upkeep/+1 slot)
CORRINO_ADJ2_FLAT = 100.0   # pre-cost flat bonus for dual-base overlap (buffs stack 2x natively)
CORRINO_QUIRK_ANY = 20.0    # per reconned villageTrait on Corrino 1-hop (ImperialAdministration 2x ALL quirks; 2x dual)
CORRINO_QUIRK_SOL_ADD = 10.0  # extra kicker per Solari/Econ quirk on Corrino 1-hop (2x dual)
ANNEX_QUIRK_BASE = 12       # per Solari/Econ quirk for non-Corrino or non-1-hop villages
SOL_QUIRK_IDS = ('Merchants', 'DataBrokers', 'SupplyChains', 'WaterTraders', 'GlassSculptors',
                 'IngeniousMind', 'HardWorkers', 'Versatile', 'DesertMiners', 'WellDiggers')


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


def emit_corrino_pre_cost(fb, b, cx, fac, z, s2, is_cor, cor_dual, hz2, sc, qmap, qadd, k1, j, te, zi):
    """Pre-cost Corrino 1-hop / dual-base detection, unconditional flat ring buff, and FoW-safe villageTraits quirks.

    Sets `cor_dual` (bool). When `is_cor` and `hz2 == 1`, adds `CORRINO_ADJ1_FLAT` (+50) or `CORRINO_ADJ2_FLAT` (+100)
    and credits EVERY reconned `villageTrait` (+20/+40) plus an extra Solari/Econ kicker (+10/+20). Other candidates
    keep the base `+ANNEX_QUIRK_BASE` (+12) per reconned Solari/Econ quirk.
    """
    cd_l, cd_flat, cd_f2, cd_d = _uid('cdl'), _uid('cdf'), _uid('cd2'), _uid('cdd')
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
    fb.op('JAlways', offset=cd_d)
    fb.label(cd_f2)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', CORRINO_ADJ2_FLAT))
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


def emit_corrino_cost_roi(fb, is_cor, sc, c, cmin):
    """Apply an extra * cmin / c for Corrino (total cost factor (cmin / c)^2) to suppress far 2-hop pickWeight leaks."""
    sk = _uid('croi')
    fb.op('JFalse', cond=is_cor, offset=sk)
    fb.op('Mul', dst=sc, a=sc, b=cmin)
    fb.op('SDiv', dst=sc, a=sc, b=c)
    fb.label(sk)


def emit_corrino_post_cost(fb, b, is_cor, cor_dual, hz2, sc):
    """Post-cost Corrino 1-hop Main Base ring multiplier: 1.65x (1 base) or 2.2x (dual-base overlap)."""
    c2, cd = _uid('cor2'), _uid('cord')
    fb.op('JFalse', cond=is_cor, offset=cd)
    fb.op('JNotEq', a=hz2, b=b.const('i32', 1), offset=cd)
    fb.op('JTrue', cond=cor_dual, offset=c2)
    fb.op('Mul', dst=sc, a=sc, b=_ratio(fb, b, CORRINO_ADJ_W))
    fb.op('JAlways', offset=cd)
    fb.label(c2)
    fb.op('Mul', dst=sc, a=sc, b=_ratio(fb, b, CORRINO_ADJ2_W))
    fb.label(cd)


def emit_bkden_exempt(fb, b, cx, fac, dne, dnmbs, dnmb, dnme, dnbi, dncor, gdb, gnull, keep_lbl):
    """Jump to `keep_lbl` when `dne` is within BUNKER_R of any active Main Base in `dnmbs` (fallback `dnmb`),
    or is a Corrino 1-hop Main Base ring village (getDistanceToPlayerBase == 1)."""
    fb_mb, mbl, chk_c1, done = _uid('dnfb'), _uid('dnml'), _uid('dnc1'), _uid('dned')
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
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', dne, dnme), b=b.const('f64', BUNKER_R), offset=keep_lbl)
    fb.op('JAlways', offset=mbl)
    fb.label(fb_mb)
    fb.op('JNull', reg=dnmb, offset=chk_c1)
    fb.op('Mov', dst=dnme, src=dnmb)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', dne, dnme), b=b.const('f64', BUNKER_R), offset=keep_lbl)
    fb.label(chk_c1)
    fb.op('JFalse', cond=dncor, offset=done)
    dnz = b.call('ent.Entity.get_zone', dne)
    fb.op('JNull', reg=dnz, offset=done)
    dnhp = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=dnhp, fun=gdb.findex.value, arg0=dnz, arg1=fac, arg2=gnull)
    fb.op('JEq', a=dnhp, b=b.const('i32', 1), offset=keep_lbl)
    fb.label(done)
