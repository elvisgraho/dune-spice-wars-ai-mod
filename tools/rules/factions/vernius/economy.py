"""Vernius economy helpers (Bolig districts, FuelCell comfort threshold, Main_NeuralCore / Main_SpiceLaboratory)."""
from rules.building_policy import (
    emit_count_village_kind, emit_dfuel_active, emit_is_kind, emit_res_net, emit_res_prod,
)
from rules.common import RES_FUEL, RES_KNOWLEDGE, _uid
from rules.factions.common import has_councillor, is_faction

BOLIG_DIST_PROG_BONUS = 12.0    # extra pure-district progression weight when advancing a partial 3-slot district
BOLIG_DIST_FINISH_BONUS = 25.0  # extra pure-district completion weight when completing an L2/L3 district

VERNIUS_FC_ADD = 15             # +15 FuelCell comfort threshold for Vernius's all-mechanical army (FC_LOW 35, FC_NEED 45)
VERNIUS_FC_GROSS_FLOOR = 20     # matches quirks.FC_GROSS_TARGET (avoid double-counting critical FCF boost)
VERNIUS_FUSION_FC = 30          # free FuelCell below which Vernius prioritizes Main_FusionPlant (+MAINB_FUSION_BONUS)
VERNIUS_NEURAL_CORE_HI = 75.0   # Main_NeuralCore boost when FuelCell < 35 or Knowledge < 25 (+1 FC & +2% Kn / NeuralNode)
VERNIUS_NEURAL_CORE_BASE = 40.0 # Main_NeuralCore baseline boost once unlocked
VERNIUS_NC_FC_MAX = 35.0        # free FuelCell threshold for high Main_NeuralCore priority
VERNIUS_NC_KN_MAX = 25.0        # net Knowledge/day threshold for high Main_NeuralCore priority
VERNIUS_SPICE_LAB_HI = 65.0     # Main_SpiceLaboratory boost when exploiting Spice (+2 Kn/field, -2 FC V_Harvester)
VERNIUS_SPICE_LAB_BASE = 30.0   # Main_SpiceLaboratory baseline boost once unlocked
VERNIUS_SL_SPP_MIN = 15.0       # min gross Spice/day for high Main_SpiceLaboratory priority
_RES_SPICE = 0                  # resource sheet index of Spice


def emit_bolig_district_bonus(fb, b, cx, fac, nxt_d, d_cap, res):
    """When `fac` has Bolig, add +BOLIG_DIST_FINISH_BONUS on district completion (`nxt_d >= d_cap`) or
    +BOLIG_DIST_PROG_BONUS when advancing a partial district (`nxt_d < d_cap`)."""
    u = _uid('bol')
    fin, done = u + 'f', u + 'd'
    is_bol = fb.reg(cx.t('bool'))
    has_councillor(fb, b, cx, fac, 'bolig', is_bol)
    fb.op('JFalse', cond=is_bol, offset=done)
    fb.op('JSGte', a=nxt_d, b=d_cap, offset=fin)
    fb.op('Add', dst=res, a=res, b=b.const('f64', BOLIG_DIST_PROG_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(fin)
    fb.op('Add', dst=res, a=res, b=b.const('f64', BOLIG_DIST_FINISH_BONUS))
    fb.label(done)


def emit_vernius_fcf_bonus(fb, b, cx, fac, res, fc_low, fc_low_bonus, fc_need, fc_bonus):
    """Extend `FuelCellFactory` comfort thresholds by `+VERNIUS_FC_ADD` (`FC_LOW + 15`, `FC_NEED + 15`) for Vernius's
    all-mechanical army without double-counting `quirks.emit_fcf_bonus`."""
    u = _uid('vfcf')
    done, mid, hi = u + 'd', u + 'm', u + 'h'
    is_faction(fb, b, cx, fac, 'Vernius', done)
    emit_dfuel_active(fb, b, cx, fac, miss_lbl=done)
    # Already got FC_CRIT_BONUS (fcc < 20) or full fc_low_bonus (fcn < fc_low) in emit_fcf_bonus
    fb.op('JSLt', a=emit_res_prod(fb, b, fac, RES_FUEL), b=b.const('f64', VERNIUS_FC_GROSS_FLOOR), offset=done)
    fcn = emit_res_net(fb, b, fac, RES_FUEL)
    fb.op('JSLt', a=fcn, b=b.const('f64', fc_low), offset=done)
    v_low = fc_low + VERNIUS_FC_ADD
    v_need = fc_need + VERNIUS_FC_ADD
    fb.op('JSGte', a=fcn, b=b.const('f64', v_need), offset=done)
    fb.op('JSGte', a=fcn, b=b.const('f64', v_low), offset=hi)
    # fc_low <= fcn < v_low: raise total bonus to fc_low_bonus
    fb.op('JSGte', a=fcn, b=b.const('f64', fc_need), offset=mid)
    # fc_low <= fcn < fc_need: emit_fcf_bonus added fc_bonus; top up the delta
    fb.op('Add', dst=res, a=res, b=b.const('f64', fc_low_bonus - fc_bonus))
    fb.op('JAlways', offset=done)
    fb.label(mid)
    # fc_need <= fcn < v_low: emit_fcf_bonus added 0; add full fc_low_bonus
    fb.op('Add', dst=res, a=res, b=b.const('f64', fc_low_bonus))
    fb.op('JAlways', offset=done)
    fb.label(hi)
    # v_low <= fcn < v_need: emit_fcf_bonus added 0; add fc_bonus
    fb.op('Add', dst=res, a=res, b=b.const('f64', fc_bonus))
    fb.label(done)


def emit_vernius_main_bonus(fb, b, cx, fac, ks, res, fusion_fc, fusion_bonus):
    """Prioritize Vernius's signature Main Base FuelCell/Knowledge buildings (`Main_NeuralCore`,
    `Main_SpiceLaboratory`) and extend `Main_FusionPlant` priority up to `VERNIUS_FUSION_FC`."""
    u = _uid('vmb')
    done, chk_sl, chk_fp, nc_hi, sl_hi = u + 'd', u + 's', u + 'f', u + 'nh', u + 'sh'
    is_faction(fb, b, cx, fac, 'Vernius', done)
    # 1. Main_NeuralCore (+1 FuelCell & +2% Knowledge per connected NeuralNode)
    emit_is_kind(fb, b, ks, 'Main_NeuralCore', chk_sl)
    fb.op('JSLt', a=emit_res_net(fb, b, fac, RES_FUEL), b=b.const('f64', VERNIUS_NC_FC_MAX), offset=nc_hi)
    fb.op('JSLt', a=emit_res_net(fb, b, fac, RES_KNOWLEDGE), b=b.const('f64', VERNIUS_NC_KN_MAX), offset=nc_hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_NEURAL_CORE_BASE))
    fb.op('JAlways', offset=done)
    fb.label(nc_hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_NEURAL_CORE_HI))
    fb.op('JAlways', offset=done)
    # 2. Main_SpiceLaboratory (+2 Knowledge per Spice field, -2 FC upkeep per V_Harvester)
    fb.label(chk_sl)
    emit_is_kind(fb, b, ks, 'Main_SpiceLaboratory', chk_fp)
    fb.op('JSGte', a=emit_res_prod(fb, b, fac, _RES_SPICE), b=b.const('f64', VERNIUS_SL_SPP_MIN), offset=sl_hi)
    emit_count_village_kind(fb, b, cx, fac, fb.string('Refinery'), stop_at=1, ok_lbl=sl_hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_SPICE_LAB_BASE))
    fb.op('JAlways', offset=done)
    fb.label(sl_hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_SPICE_LAB_HI))
    fb.op('JAlways', offset=done)
    # 3. Main_FusionPlant extended Vernius comfort window (fusion_fc <= fcn < VERNIUS_FUSION_FC)
    fb.label(chk_fp)
    emit_is_kind(fb, b, ks, 'Main_FusionPlant', done)
    emit_dfuel_active(fb, b, cx, fac, miss_lbl=done)
    fcn = emit_res_net(fb, b, fac, RES_FUEL)
    fb.op('JSLt', a=fcn, b=b.const('f64', fusion_fc), offset=done)
    fb.op('JSGte', a=fcn, b=b.const('f64', VERNIUS_FUSION_FC), offset=done)
    fb.op('Add', dst=res, a=res, b=b.const('f64', fusion_bonus))
    fb.label(done)
