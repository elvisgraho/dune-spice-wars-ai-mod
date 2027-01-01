"""Vernius economy helpers (Bolig districts, FuelCell comfort threshold, Main_NeuralCore / Main_SpiceLaboratory)."""
from rules.building_policy import (
    emit_check_add_idx, emit_count_village_kind, emit_is_in_set, emit_is_kind, emit_res_net, emit_res_prod,
)
from rules.common import B, FB, RES_FUEL, RES_KNOWLEDGE, _log_ev, _uid
from rules.factions.common import has_councillor, is_faction
from rules.vgate import vanilla_gate

# Delay these ordinary investments by one day to connect the village. Keep defense,
# water, Authority, wonders, special requests and unfamiliar buildings on their own priorities.
NODE_BEFORE = ('RecruitmentOffice', 'PlascreteFactory', 'ResearchHub', 'Marketplace',
               'FuelCellFactory', 'ProcessingPlant', 'DataCenter', 'MonitoringStation',
               'ListeningPost', 'SpiceSilos', 'MaintenanceCenter')

BOLIG_DIST_PROG_BONUS = 12.0    # extra pure-district progression weight when advancing a partial 3-slot district
BOLIG_DIST_FINISH_BONUS = 25.0  # extra pure-district completion weight when completing an L2/L3 district

VERNIUS_FC_ADD = 15             # +15 FuelCell comfort threshold for Vernius's all-mechanical army (FC_LOW 35, FC_NEED 45)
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


def prioritize_node(cx, helpers, site, new_ids):
    """Keep the weighted village choice, but connect it before ordinary production.

    Only an actual key in the final score map can win. This respects pending
    requests, global duplicate removal, siege, reservations and stall bans.
    Never synthesize a replacement pair or change the map used for demolition.
    """
    orig = cx.fn('lib.$Extensions_pickMapWeight_logic_ai_AIStructureBuilding.pickMapWeight')
    if site.df['fun'].value != orig.findex.value:
        raise ValueError('node-first: unexpected checkBuildings draw')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    pick = fb.reg(ft.ret.value)
    fb.op('CallN', dst=pick, fun=orig.findex.value, args=list(range(len(args))))
    guard = fb.try_()
    fb.op('JNull', reg=pick, offset='done')
    s = b.cast(fb.get(pick, 's'), 'ent.Structure')
    fb.op('JNull', reg=s, offset='done')
    fac = b.call('ent.Entity.get_owner', s)
    fb.op('JNull', reg=fac, offset='done')
    is_faction(fb, b, cx, fac, 'Vernius', 'done')
    vanilla_gate(fb, b, fac, 'done')
    fb.op('JFalse', cond=b.call('ent.Structure.isVillage', s), offset='done')
    kind = b.cast(fb.get(pick, 'k'), 'String')
    fb.op('JNull', reg=kind, offset='done')
    emit_is_in_set(fb, b, kind, NODE_BEFORE, 'check')
    fb.op('JAlways', offset='done')
    fb.label('check')
    up = b.field(s, 'upgrades')
    fb.op('JNull', reg=up, offset='done')
    slots = b.call('ent.Structure.getEmptyOutpostSlots', s)
    fb.op('JSLte', a=slots, b=b.const('i32', 0), offset='done')
    # Geothermal sites are scarce. Preserve a factory that needs the last slot.
    emit_is_kind(fb, b, kind, 'FuelCellFactory', 'node')
    fb.op('JEq', a=slots, b=b.const('i32', 1), offset='done')
    fb.label('node')
    node = fb.string('NeuralNode')
    # Same district and default options as checkBuildings. This includes actual
    # affordability, network topology and pending construction at the chosen site.
    reason, names = emit_check_add_idx(fb, b, cx, up, node, district=-1)
    fb.op('JNotEq', a=reason, b=b.const('i32', names.index('Success')), offset='done')
    keys_fn = next(f for f in cx.code.natives if f.name.resolve(cx.code) == 'hokeys' and f.lib.resolve(cx.code) == 'std')
    keys = fb.reg(cx.code.types[keys_fn.type.value].definition.ret.value)
    fb.op('Call1', dst=keys, fun=keys_fn.findex.value, arg0=b.field(0, 'h'))
    fb.op('JNull', reg=keys, offset='done')
    n, i, pair = fb.reg(cx.t('i32')), b.var_i32(), fb.reg(cx.t('dyn'))
    fb.op('ArraySize', dst=n, array=keys)
    b.loop_head('scan')
    fb.op('JSGte', a=i, b=n, offset='done')
    fb.op('GetArray', dst=pair, array=keys, index=i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=pair, offset='scan')
    fb.op('JNotEq', a=b.cast(fb.get(pair, 's'), 'ent.Structure'), b=s, offset='scan')
    key = b.cast(fb.get(pair, 'k'), 'String')
    fb.op('JNull', reg=key, offset='scan')
    emit_is_kind(fb, b, key, 'NeuralNode', 'scan')
    fb.op('Mov' if ft.ret.value == cx.t('dyn') else 'SafeCast', dst=pick, src=pair)
    _log_ev(fb, b, cx, helpers, 'nodefirst', [('f', fb.get(fac, 'kind')), ('s', s), ('deferred', kind),
                                             ('slots', fb.dyn(slots))])
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=pick)
    site.df['fun'].value = fb.build()
    new_ids.add(site.df['fun'].value)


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


def emit_vernius_fcf_bonus(fb, b, cx, fac, res, free):
    """Extra crisis weight on top of the shared factory tiers. Node order is
    decided separately, only when a node can actually start at the drawn site."""
    done, low = _uid('vfcd'), _uid('vfcl')
    is_faction(fb, b, cx, fac, 'Vernius', done)
    fb.op('JSGte', a=free, b=b.const('f64', VERNIUS_FCF_LOW), offset=done)
    fb.op('JSGte', a=free, b=b.const('f64', VERNIUS_FCF_CRIT), offset=low)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_FCF_CRIT_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(low)
    fb.op('Add', dst=res, a=res, b=b.const('f64', VERNIUS_FCF_LOW_BONUS))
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
