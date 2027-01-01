"""Vernius economy helpers (Bolig districts, FuelCell comfort threshold, Main_NeuralCore / Main_SpiceLaboratory)."""
from rules.building_policy import (
    emit_count_village_kind, emit_get_kind, emit_is_kind, emit_res_net, emit_res_prod,
)
from rules.common import RES_FUEL, RES_KNOWLEDGE, _uid
from rules.factions.common import has_councillor, is_faction

BOLIG_DIST_PROG_BONUS = 12.0    # extra pure-district progression weight when advancing a partial 3-slot district
BOLIG_DIST_FINISH_BONUS = 25.0  # extra pure-district completion weight when completing an L2/L3 district

VERNIUS_FC_ADD = 15             # +15 FuelCell comfort threshold for Vernius's all-mechanical army (FC_LOW 35, FC_NEED 45)
VERNIUS_FC_GROSS_FLOOR = 20     # matches quirks.FC_GROSS_TARGET (avoid double-counting critical FCF boost)
VERNIUS_FCF_CRIT = 8.0          # free FuelCell below which Vernius gets critical village FuelCellFactory boost
VERNIUS_FCF_LOW = 15.0          # free FuelCell below which Vernius gets strong village FuelCellFactory boost
VERNIUS_FCF_CRIT_BONUS = 80.0   # extra village FuelCellFactory boost at fc < 8 (beats Main_* reservations)
VERNIUS_FCF_LOW_BONUS = 45.0    # extra village FuelCellFactory boost at 8 <= fc < 15
VERNIUS_FC_CRIT = 10.0          # free FuelCell at/below which Vernius treats FuelCell Main Base buildings as critical
VERNIUS_FC_LOW = 25.0           # free FuelCell below which Vernius strongly prioritizes Main_FusionPlant & Main_NeuralCore
VERNIUS_FUSION_FC = 30          # free FuelCell below which Vernius prioritizes Main_FusionPlant (+MAINB_FUSION_BONUS)
VERNIUS_FUSION_CRIT_ADD = 50.0  # extra Main_FusionPlant boost when fc <= 10 (atop MAINB_FUSION_BONUS + FC_FUSION_CRIT_BONUS)
VERNIUS_FUSION_LOW_BONUS = 65.0 # total Main_FusionPlant FuelCell bonus when 10 < fc < 25
VERNIUS_NEURAL_CORE_CRIT = 135.0  # Main_NeuralCore boost when fc <= 10 (45 + 135 = 180: beats Vats/SpiceLab/Research/Intel)
VERNIUS_NEURAL_CORE_LOW = 115.0   # Main_NeuralCore boost when 10 < fc < 25 (45 + 115 = 160: beats SpiceLab/Research/Intel)
VERNIUS_NEURAL_CORE_HI = 95.0     # Main_NeuralCore boost when 25 <= fc < 35 or Knowledge < 45 (+1 FC & +2% Kn / NeuralNode)
VERNIUS_NEURAL_CORE_BASE = 55.0   # Main_NeuralCore baseline boost once unlocked
VERNIUS_NC_FC_MAX = 35.0        # free FuelCell threshold for high Main_NeuralCore priority
VERNIUS_NC_KN_MAX = 45.0        # net Knowledge/day threshold for high Main_NeuralCore / Main_SpiceLaboratory priority
VERNIUS_KN_TARGET = 48.0        # Vernius Knowledge target net/day in econ value model & Main_ResearchCenter scaling
VERNIUS_RC_KN_FLOOR = 20.0      # matches mainrank.MAINB_RESEARCH_KN_MAX (start top-up above universal 20-Kn cap)
VERNIUS_RC_ADD = 60.0           # restores full Main_ResearchCenter priority (+90 vs +30 base) while 20 <= kn < 48
VERNIUS_SPICE_LAB_HI = 65.0     # Main_SpiceLaboratory boost when exploiting Spice or kn < 45 (+2 Kn/field, -2 FC V_Harvester)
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


def emit_vernius_kn_value(fb, b, cx, fac, ri, base, dst, done_lbl):
    """For Vernius, compute Knowledge resource value against `VERNIUS_KN_TARGET` (48/day) instead of the
    universal 20/day cap (10k Hegemony +0.2%/Kn to all 9 resources, Tethered +0.5%/Kn, SpiceEnlightenment).
    Non-Vernius factions fall through untouched."""
    u = _uid('vkn')
    miss, hi, lo, nz = u + 'm', u + 'h', u + 'l', u + 'z'
    is_faction(fb, b, cx, fac, 'Vernius', miss)
    net = emit_res_net(fb, b, fac, ri)
    tgt = b.const('f64', VERNIUS_KN_TARGET)
    need = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=need, a=tgt, b=net)
    fb.op('SDiv', dst=need, a=need, b=tgt)
    fb.op('JSLte', a=need, b=b.const('f64', 1), offset=hi)
    fb.op('Mov', dst=need, src=b.const('f64', 1))
    fb.label(hi)
    fb.op('JSGte', a=need, b=b.const('f64', -1), offset=lo)
    fb.op('Mov', dst=need, src=b.const('f64', -1))
    fb.label(lo)
    fb.op('Add', dst=dst, a=need, b=b.const('f64', 1))
    fb.op('JSGte', a=dst, b=b.const('f64', 0), offset=nz)
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    fb.label(nz)
    fb.op('Mul', dst=dst, a=dst, b=b.const('f64', base))
    fb.op('JAlways', offset=done_lbl)
    fb.label(miss)


def emit_vernius_fcf_bonus(fb, b, cx, fac, res, fc_low, fc_low_bonus, fc_need, fc_bonus, s=None):
    """Vernius `FuelCellFactory` crisis & comfort scoring:
    - Keeps `NeuralNode` first on newly annexed connectable villages (`!isOnNeuralGrid(s)` with no `NeuralNode` yet).
    - Adds strong FuelCell-crisis boosts at `fc < 8` (`+VERNIUS_FCF_CRIT_BONUS`) and `8 <= fc < 15`
      (`+VERNIUS_FCF_LOW_BONUS`) regardless of `dfuel` init timing.
    - Extends comfort thresholds by `+VERNIUS_FC_ADD` (`FC_LOW + 15`, `FC_NEED + 15`) without double-counting."""
    u = _uid('vfcf')
    done, ok_s, crit, low, mid, hi = u + 'd', u + 'o', u + 'c', u + 'l', u + 'm', u + 'h'
    is_faction(fb, b, cx, fac, 'Vernius', done)
    if s is not None:
        fb.op('JTrue', cond=b.call('ent.Structure.isOnNeuralGrid', s), offset=ok_s)
        up = b.field(s, 'upgrades')
        fb.op('JNull', reg=up, offset=ok_s)
        fb.op('JNotNull', reg=emit_get_kind(fb, cx, up, fb.string('NeuralNode')), offset=ok_s)
        ng = b.call('ent.Faction.get_neuralGrid', fac)
        fb.op('JNull', reg=ng, offset=ok_s)
        fb.op('JFalse', cond=b.call('logic.faction.NeuralGrid.isEnabled', ng), offset=ok_s)
        se = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=se, src=s)
        z = b.call('ent.Entity.get_zone', se)
        fb.op('JNull', reg=z, offset=ok_s)
        cnt = b.call('logic.faction.NeuralGrid.getAdjacentNeuralNodeCount', ng, z)
        inprog = b.call('logic.faction.NeuralGrid.getInProgressNeuralNodeNearby', ng, z)
        tot = fb.reg(cx.t('i32'))
        fb.op('Add', dst=tot, a=cnt, b=inprog)
        i1 = b.const('i32', 1)
        fb.op('JEq', a=tot, b=i1, offset=done)
        fb.op('JSGt', a=tot, b=i1, offset=ok_s)
        fb.op('JNotNull', reg=b.call('logic.faction.NeuralGrid.findFirstConnectableProxy', ng, z), offset=done)
        fb.label(ok_s)
    fcn = emit_res_net(fb, b, fac, RES_FUEL)
    fb.op('JSLt', a=fcn, b=b.const('f64', VERNIUS_FCF_CRIT), offset=crit)
    fb.op('JSLt', a=fcn, b=b.const('f64', VERNIUS_FCF_LOW), offset=low)
    # Comfort window: avoid double-counting emit_fcf_bonus when fcc < 20 or fcn < fc_low
    fb.op('JSLt', a=emit_res_prod(fb, b, fac, RES_FUEL), b=b.const('f64', VERNIUS_FC_GROSS_FLOOR), offset=done)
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
    fb.label(crit)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_FCF_CRIT_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(low)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_FCF_LOW_BONUS))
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
    `Main_SpiceLaboratory`, `Main_ResearchCenter`) and escalate `Main_FusionPlant` across FuelCell tiers."""
    u = _uid('vmb')
    done, chk_sl, chk_fp, chk_rc = u + 'd', u + 's', u + 'f', u + 'r'
    nc_crit, nc_low, nc_hi, sl_hi = u + 'nc', u + 'nl', u + 'nh', u + 'sh'
    fp_crit, fp_mid, fp_low, fp_hi = u + 'fc', u + 'fm', u + 'fl', u + 'fh'
    is_faction(fb, b, cx, fac, 'Vernius', done)
    # 1. Main_NeuralCore (+1 FuelCell & +2% Knowledge per connected NeuralNode)
    emit_is_kind(fb, b, ks, 'Main_NeuralCore', chk_sl)
    nc_fc = emit_res_net(fb, b, fac, RES_FUEL)
    fb.op('JSLte', a=nc_fc, b=b.const('f64', VERNIUS_FC_CRIT), offset=nc_crit)
    fb.op('JSLt', a=nc_fc, b=b.const('f64', VERNIUS_FC_LOW), offset=nc_low)
    fb.op('JSLt', a=nc_fc, b=b.const('f64', VERNIUS_NC_FC_MAX), offset=nc_hi)
    fb.op('JSLt', a=emit_res_net(fb, b, fac, RES_KNOWLEDGE), b=b.const('f64', VERNIUS_NC_KN_MAX), offset=nc_hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_NEURAL_CORE_BASE))
    fb.op('JAlways', offset=done)
    fb.label(nc_crit)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_NEURAL_CORE_CRIT))
    fb.op('JAlways', offset=done)
    fb.label(nc_low)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_NEURAL_CORE_LOW))
    fb.op('JAlways', offset=done)
    fb.label(nc_hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_NEURAL_CORE_HI))
    fb.op('JAlways', offset=done)
    # 2. Main_SpiceLaboratory (+2 Knowledge per Spice field, -2 FC upkeep per V_Harvester)
    fb.label(chk_sl)
    emit_is_kind(fb, b, ks, 'Main_SpiceLaboratory', chk_fp)
    fb.op('JSGte', a=emit_res_prod(fb, b, fac, _RES_SPICE), b=b.const('f64', VERNIUS_SL_SPP_MIN), offset=sl_hi)
    fb.op('JSLt', a=emit_res_net(fb, b, fac, RES_KNOWLEDGE), b=b.const('f64', VERNIUS_NC_KN_MAX), offset=sl_hi)
    emit_count_village_kind(fb, b, cx, fac, fb.string('Refinery'), stop_at=1, ok_lbl=sl_hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_SPICE_LAB_BASE))
    fb.op('JAlways', offset=done)
    fb.label(sl_hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_SPICE_LAB_HI))
    fb.op('JAlways', offset=done)
    # 3. Main_FusionPlant: critical push (fcn <= 10), strong low-FC push (10 < fcn < 25), comfort window (25 <= fcn < 30)
    fb.label(chk_fp)
    emit_is_kind(fb, b, ks, 'Main_FusionPlant', chk_rc)
    fcn = emit_res_net(fb, b, fac, RES_FUEL)
    fb.op('JSGte', a=fcn, b=b.const('f64', VERNIUS_FUSION_FC), offset=done)
    fb.op('JSLte', a=fcn, b=b.const('f64', VERNIUS_FC_CRIT), offset=fp_crit)
    fb.op('JSLt', a=fcn, b=b.const('f64', fusion_fc), offset=fp_mid)
    fb.op('JSLt', a=fcn, b=b.const('f64', VERNIUS_FC_LOW), offset=fp_low)
    fb.label(fp_hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', fusion_bonus))
    fb.op('JAlways', offset=done)
    fb.label(fp_low)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_FUSION_LOW_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(fp_mid)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_FUSION_LOW_BONUS - fusion_bonus))
    fb.op('JAlways', offset=done)
    fb.label(fp_crit)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_FUSION_CRIT_ADD))
    fb.op('JAlways', offset=done)
    # 4. Main_ResearchCenter: restore full priority (+60 top-up) while 20 <= kn < VERNIUS_KN_TARGET (48)
    fb.label(chk_rc)
    emit_is_kind(fb, b, ks, 'Main_ResearchCenter', done)
    rkn = emit_res_net(fb, b, fac, RES_KNOWLEDGE)
    fb.op('JSLt', a=rkn, b=b.const('f64', VERNIUS_RC_KN_FLOOR), offset=done)
    fb.op('JSGte', a=rkn, b=b.const('f64', VERNIUS_KN_TARGET), offset=done)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_RC_ADD))
    fb.label(done)
