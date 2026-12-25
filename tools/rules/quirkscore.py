"""Universal village quirk-first placement & realized-synergy scoring (`rules/quirkscore.py`).

Outlined from `rules/quirks.py` / `rules/econ.py` into two standalone cached HL helpers (`helpers['_vqmask']` and
`helpers['_qscore']`, registered in `new_ids`, own `fb.try_()`) called via `Call1`/`CallN` from `build_econ_score`,
so adding comprehensive universal quirk/region/synergy scoring adds 0 bytes to `build_econ_score`'s 9-deep
`CHAIN_BUDGET` while shrinking `build_econ_score`'s own frame.
"""
from rules import bkstate as bks
from rules.build import _nan_f
from rules.common import *  # noqa: F401,F403
from rules.quirks import (
    COR_CONS2_BONUS, COR_CONS3_BONUS, DBROK_SOL_PER_BLD, ECON_QUIRKS, GLASS_SOL_PER_FAC,
    INV_BONUS_HI, INV_BONUS_LO, INV_SOL_NET_MIN, INV_SOL_STOCK_MIN, MERCH_SOL_PER_BLD,
    PC_CONS_NET_CAP, PC_CONS_STOCK_CAP, PROC_PLANT_BONUS, PROP_AUTH_NET_MIN, PROP_BONUS,
    PROP_MAX_BUILT, PROP_OCC_MIN, PROP_VILLAGES_MIN, Q_3DOM, Q_CONT, Q_DBROK, Q_DMIN,
    Q_GLASS, Q_HANDY, Q_HW, Q_IND, Q_ING, Q_MERCH, Q_PLUND, Q_SCHOL, Q_SCI, Q_SEC, Q_SNET,
    Q_VERS, Q_WELL, Q_WTRAD, Q_YOUTH, QUIRK_BITS, THREE_DOM_BONUS,
    _emit_cor_double_stack, _emit_early_silo_bonus, _emit_fusion_plant_bonus,
    _emit_maint_sol_boost, _emit_mil_base_bonus, _emit_rh_ramp, _emit_water_margin_boost,
    get_mb_adj_hops,
)

# Building property bitmask (derived once from CDB at build time)
BF_HW = 1 << 0          # high-output producer boosted by HardWorkers
BF_SCHOL = 1 << 1       # Scholarly targets (ResearchHub, CraftsWorkshop, DataCenter, ListeningPost)
BF_HANDY_HI = 1 << 2    # MajorBuilding or Plascrete cost >= 300 (GoodHandymen +25)
BF_HANDY_LO = 1 << 3    # 150 <= Plascrete cost < 300 (GoodHandymen +10)
BF_WAT_UPK = 1 << 4     # Water upkeep > 0 (R_MoonDewVale +12)
BF_SOL_HI = 1 << 5      # Solari upkeep >= 16 (R_ShieldWall +15, R_SandFall +18)
BF_WAT_BLD = 1 << 6     # Water producer (DewCollector, WindTrap, WaterExtractor -> R_CrescentRidge +25)
BF_MAJOR = 1 << 7       # MajorBuilding with Solari upkeep > 0 (TImperialTaxes +20)
BF_SCI = 1 << 8         # ResearchHub
BF_SEC = 1 << 9         # DataCenter
BF_IND = 1 << 10        # PlascreteFactory
BF_YOUTH = 1 << 11      # RecruitmentOffice
BF_DEW = 1 << 12        # DewCollector
BF_WT = 1 << 13         # WindTrap
BF_WX = 1 << 14         # WaterExtractor
BF_PROC = 1 << 15       # ProcessingPlant
BF_INV = 1 << 16        # InvestmentOffice
BF_PROP = 1 << 17       # PropagandaOffice
BF_MILB = 1 << 18       # MilitaryBase
BF_MAINT = 1 << 19      # MaintenanceCenter
BF_SILO = 1 << 20       # SpiceSilos

# Region & imperial-tax trait bitmask (`rflags`)
RF_IMPTAX = 1 << 0
RF_MOONDEW = 1 << 1
RF_SHIELDWALL = 1 << 2
RF_SANDFALL = 1 << 3
RF_CRESCENT = 1 << 4

HARDWORK_KINDS = frozenset({
    'Refinery', 'ProcessingPlant', 'WaterExtractor', 'ResearchHub',
    'PlascreteFactory', 'RecruitmentOffice', 'DewCollector', 'WindTrap',
})
SCHOLARLY_KINDS = frozenset({'ResearchHub', 'CraftsWorkshop', 'DataCenter', 'ListeningPost'})
WATER_BLD_KINDS = frozenset({'DewCollector', 'WindTrap', 'WaterExtractor'})

# Steering weights (all quirk weights scale by actual `stacks` computed from village traits + InvestmentOffices)
DOM_FLOOR = 12.0          # minimum per-stack steering for Merchants / DataBrokers / Plunderers / DesertMiners
DOM_SOL_BASE = 10.0       # added to 3 * rv_sol (maxed with DOM_FLOOR) so quirk villages beat generic fillers
DOM_PC_BASE = 9.0         # added to rv_pc (maxed with DOM_FLOOR) for DesertMiners
SNET_PER_STACK = 14.0     # StrongNetwork: +1 Intel/d per Statecraft building per stack
THREE_DOM_PROG = 12.0     # 2nd-domain progress nudge (ndom == 1 & cnt == 0) on all 4 3-domain quirks (x stacks)
VERS_SPICE_EXTRA = 15.0   # extra Versatile 3rd-domain completion bonus on Spice zones (x stacks)
WTRAD_WX_MULT = 25.0      # WaterTraders on WaterExtractor: +25 * stacks * rv_sol
WTRAD_WT_MULT = 2.0       # WaterTraders on WindTrap: +2 * wind * stacks * rv_sol
HW_PER_STACK = 10.0       # HardWorkers bonus on high-output producers (x stacks)
ING_PER_STACK = 14.0      # IngeniousMind bonus on Economy buildings (x stacks)
SCHOL_PER_STACK = 14.0    # Scholarly bonus on ResearchHub / CraftsWorkshop / DataCenter / ListeningPost (x stacks)
SPEC_PER_STACK = 22.0     # Scientists / SecretHolders / Industrious / YouthfullEargerness (+1 limit & +20%) (x stacks)
HANDY_HI_BONUS = 25.0     # GoodHandymen (-40% cost) on MajorBuilding / Refinery / WaterExtractor
HANDY_LO_BONUS = 10.0     # GoodHandymen (-40% cost) on 150-PC buildings
MOONDEW_BONUS = 12.0      # R_MoonDewVale (0 Water upkeep) on Water-upkeep buildings
SHIELDWALL_BONUS = 15.0   # R_ShieldWall (-50% upkeep) on >=16-Solari/Major buildings
SANDFALL_BONUS = 18.0     # R_SandFall (+0.06 Knowledge per Solari upkeep) on high-Solari-upkeep buildings
CRESCENT_BONUS = 25.0     # R_CrescentRidge (+100% Water prod) on Water buildings
IMPTAX_BONUS = 20.0       # Corrino TImperialTaxes (-30% Major upkeep) on Major buildings / SpacingGuildBranch
INV_WELL_WAT_MAX = 18.0   # net Water/day below which WellDiggers InvestmentOffice gets extra water urgency boost
INV_WELL_WAT_BONUS = 20.0 # extra InvestmentOffice boost on WellDiggers when net Water < 18
GLASS_MIN_FCT = 2.0       # getUpgradeFactor threshold letting 1 GlassSculptors factory qualify InvestmentOffice

_ECON_QUIRK_BITS = tuple(bit_v for tid_nm, bit_v in QUIRK_BITS if tid_nm in ECON_QUIRKS)

_KIND_BIT = {
    'ResearchHub': BF_SCI,
    'DataCenter': BF_SEC,
    'PlascreteFactory': BF_IND,
    'RecruitmentOffice': BF_YOUTH,
    'DewCollector': BF_DEW,
    'WindTrap': BF_WT,
    'WaterExtractor': BF_WX,
    'ProcessingPlant': BF_PROC,
    'InvestmentOffice': BF_INV,
    'PropagandaOffice': BF_PROP,
    'MilitaryBase': BF_MILB,
    'MaintenanceCenter': BF_MAINT,
    'SpiceSilos': BF_SILO,
}


def village_building_meta():
    """CDB-derived `{building_id: (dom_code, bflags)}` for all buildable village buildings."""
    dom_map = {'Economy': 1, 'Statecraft': 2, 'Military': 3}
    out = {}
    for row in game_rows('building', False):
        bid = row.get('id') or ''
        dom = row.get('domain')
        cat = ((row.get('props') or {}).get('tip') or {}).get('cat')
        if (dom not in dom_map or cat not in ('Buildings', 'MajorBuilding')
                or bid.startswith(('Main_', 'MB', 'SI')) or bid == 'NuclearSilo'):
            continue
        st0 = (row.get('states') or [{}])[0]
        pc_cost = sum(float(c.get('qty') or 0) for c in (st0.get('cost') or []) if c.get('res') == 'Plascrete')
        sol_upk = sum(float(u.get('qty') or 0) for u in (st0.get('upkeep') or []) if u.get('res') == 'Solari')
        wat_upk = sum(float(u.get('qty') or 0) for u in (st0.get('upkeep') or []) if u.get('res') == 'Water')
        bf = _KIND_BIT.get(bid, 0)
        if bid in HARDWORK_KINDS:
            bf |= BF_HW
        if bid in SCHOLARLY_KINDS:
            bf |= BF_SCHOL
        if cat == 'MajorBuilding' or pc_cost >= 300:
            bf |= BF_HANDY_HI
        elif pc_cost >= 150:
            bf |= BF_HANDY_LO
        if wat_upk > 0:
            bf |= BF_WAT_UPK
        if sol_upk >= 16:
            bf |= BF_SOL_HI
        if bid in WATER_BLD_KINDS:
            bf |= BF_WAT_BLD
        if cat == 'MajorBuilding' and sol_upk > 0:
            bf |= BF_MAJOR
        out[bid] = (dom_map[dom], bf)
    return out


def get_village_qmask_helper(cx, helpers, new_ids):
    """Return cached HL helper `(ent.Structure) -> i32` returning the `QUIRK_BITS` bitmask for `s.villageTraits`."""
    fid = helpers.get('_vqmask')
    if fid is not None:
        return fid
    i32 = cx.t('i32')
    fb = FB(cx, [cx.t('ent.Structure')], i32)
    b = B(fb)
    zi = b.const('i32', 0)
    res = fb.reg(i32)
    fb.op('Mov', dst=res, src=zi)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    vt = b.field(0, 'villageTraits')
    fb.op('JNull', reg=vt, offset='done')
    arr = b.cast(b.field(vt, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset='done')
    idx = fb.reg(i32)
    fb.op('Mov', dst=idx, src=zi)
    vlen = b.field(arr, 'length')
    b.loop_head('lp')
    fb.op('JSGte', a=idx, b=vlen, offset='done')
    tid = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, idx), 'String')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=tid, offset='lp')
    for tid_nm, bit_v in QUIRK_BITS:
        nx = _uid('qm')
        fb.op('JNotEq', a=b.call('String.__compare', tid, fb.dyn(fb.string(tid_nm))), b=zi, offset=nx)
        fb.op('Or', dst=res, a=res, b=b.const('i32', bit_v))
        fb.op('JAlways', offset='lp')
        fb.label(nx)
    fb.op('JAlways', offset='lp')
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_vqmask'] = fid
    return fid


def _emit_has_trait_fast(fb, cx, tm, hf, tm_nulls, hr, tid_nm, yes_lbl):
    """Jump to `yes_lbl` when `TraitsManager` reg `tm` (non-null) carries `tid_nm` (reuses `tm_nulls` and `hr`)."""
    fb.op('CallN', dst=hr, fun=hf.findex.value, args=[tm, fb.string(tid_nm)] + tm_nulls)
    fb.op('JTrue', cond=hr, offset=yes_lbl)


def _emit_inv_office(fb, b, cx, s, fac, up, z, qmask, res, is_cor, hops, stacks, n_econ,
                     icnt, cnt_eco, cnt_st, cnt_mil, ndom, gkc, nref, tmp_i, tmp_b, veto_lbl, cont_lbl, done_lbl):
    """Realized-synergy `InvestmentOffice` gate & bonus:
    - Immediate-value quirks (`WellDiggers` w/ extra boost when Water < 18, `Contacts`, `HardWorkers`/`IngeniousMind`
      on Spice w/ Refinery, `PreciousMetals` w/ ProcessingPlant, `WaterTraders` w/ WaterExtractor) qualify immediately;
    - Building-dependent quirks require `>= 2` matching buildings (or completed 3-domain / completing 3rd domain on
      1st `InvestmentOffice`) for 1st `InvestmentOffice`, and `>= 3` for 2nd Corrino `InvestmentOffice`.
    Unrealized picks jump to `veto_lbl` (`NaN`), stopping dead slot-#1 `InvestmentOffice`s."""
    i32 = cx.t('i32')
    zi, i1, i2, i3 = (b.const('i32', v) for v in (0, 1, 2, 3))
    u = _uid('qio')
    qual, sol_ok, hi, lo = u + 'q', u + 's', u + 'hi', u + 'lo'
    fb.op('JSLte', a=n_econ, b=zi, offset=veto_lbl)
    req_m = fb.reg(i32)
    fb.op('Mov', dst=req_m, src=i2)
    fb.op('JSLte', a=icnt, b=zi, offset=u + 'rm')
    fb.op('Mov', dst=req_m, src=i3)
    fb.label(u + 'rm')
    # 1. Immediate-value quirks
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_WELL | Q_CONT))
    fb.op('JNotEq', a=tmp_i, b=zi, offset=qual)
    # HardWorkers / IngeniousMind on Spice w/ built Refinery
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_HW | Q_ING))
    fb.op('JEq', a=tmp_i, b=zi, offset=u + 'pm')
    fb.op('JNull', reg=z, offset=u + 'pm')
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', z), offset=u + 'pm')
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string('Refinery'), arg2=nref)
    fb.op('JSGte', a=tmp_i, b=i1, offset=qual)
    # PreciousMetals w/ built ProcessingPlant
    fb.label(u + 'pm')
    fb.op('JNull', reg=z, offset=u + 'wx')
    fb.op('JFalse', cond=b.call('ent.Zone.hasNaturalResourceOptimizedWithBuilding', z, fb.string('ProcessingPlant')),
          offset=u + 'wx')
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string('ProcessingPlant'), arg2=nref)
    fb.op('JSGte', a=tmp_i, b=i1, offset=qual)
    # WaterTraders w/ WaterExtractor (+25 Sol/d immediately)
    fb.label(u + 'wx')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_WTRAD))
    fb.op('JEq', a=tmp_i, b=zi, offset=u + 'd3')
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string('WaterExtractor'), arg2=nref)
    fb.op('JSGte', a=tmp_i, b=i1, offset=qual)
    # 2. Building-dependent quirks (>= req_m matching buildings, or 3-domain completion)
    fb.label(u + 'd3')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_3DOM))
    fb.op('JEq', a=tmp_i, b=zi, offset=u + 'ec')
    fb.op('JSGte', a=ndom, b=i3, offset=qual)
    fb.op('JNotEq', a=icnt, b=zi, offset=u + 'ec')
    fb.op('JNotEq', a=ndom, b=i2, offset=u + 'ec')
    fb.op('JEq', a=cnt_st, b=zi, offset=qual)
    fb.label(u + 'ec')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_MERCH | Q_DMIN | Q_ING))
    fb.op('JEq', a=tmp_i, b=zi, offset=u + 'st')
    fb.op('JSGte', a=cnt_eco, b=req_m, offset=qual)
    fb.label(u + 'st')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_DBROK | Q_SNET | Q_SCHOL))
    fb.op('JEq', a=tmp_i, b=zi, offset=u + 'ml')
    fb.op('JSGte', a=cnt_st, b=req_m, offset=qual)
    fb.label(u + 'ml')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_PLUND))
    fb.op('JEq', a=tmp_i, b=zi, offset=u + 'wt')
    fb.op('JSGte', a=cnt_mil, b=req_m, offset=qual)
    fb.label(u + 'wt')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_WTRAD))
    fb.op('JEq', a=tmp_i, b=zi, offset=u + 'gl')
    wsum = fb.reg(i32)
    fb.op('Call3', dst=wsum, fun=gkc.findex.value, arg0=up, arg1=fb.string('DewCollector'), arg2=nref)
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string('WindTrap'), arg2=nref)
    fb.op('Add', dst=wsum, a=wsum, b=tmp_i)
    fb.op('JSGte', a=wsum, b=req_m, offset=qual)
    fb.label(u + 'gl')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_GLASS | Q_IND))
    fb.op('JEq', a=tmp_i, b=zi, offset=u + 'sc')
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string('PlascreteFactory'), arg2=nref)
    fb.op('JSGte', a=tmp_i, b=req_m, offset=qual)
    fb.op('JNotEq', a=icnt, b=zi, offset=u + 'sc')
    fb.op('JSLt', a=tmp_i, b=i1, offset=u + 'sc')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_GLASS))
    fb.op('JEq', a=tmp_i, b=zi, offset=u + 'sc')
    fb.op('JSGte', a=b.call('logic.Upgrades.getUpgradeFactor', up, fb.string('PlascreteFactory')),
          b=b.const('f64', GLASS_MIN_FCT), offset=qual)
    fb.label(u + 'sc')
    for qb_v, bkind_nm in ((Q_SCI, 'ResearchHub'), (Q_SEC, 'DataCenter'), (Q_YOUTH, 'RecruitmentOffice')):
        nx_q = _uid('qis')
        fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', qb_v))
        fb.op('JEq', a=tmp_i, b=zi, offset=nx_q)
        fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string(bkind_nm), arg2=nref)
        fb.op('JSGte', a=tmp_i, b=req_m, offset=qual)
        fb.label(nx_q)
    # HardWorkers (non-Spice): qualifies once >= req_m buildings stand in the village
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_HW))
    fb.op('JEq', a=tmp_i, b=zi, offset=veto_lbl)
    gos = cx.fn('ent.Structure.getOccupiedOutpostSlots')
    gnul = fb.reg(cx.code.types[gos.type.value].definition.args[1].value)
    fb.op('Null', dst=gnul)
    fb.op('Call2', dst=tmp_i, fun=gos.findex.value, arg0=s, arg1=gnul)
    fb.op('JSGte', a=tmp_i, b=req_m, offset=qual)
    fb.op('JAlways', offset=veto_lbl)

    # Qualified: check Solari floor, then award INV_BONUS_LO/HI + WellDiggers low-Water boost
    fb.label(qual)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', INV_SOL_NET_MIN), offset=sol_ok)
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', INV_SOL_STOCK_MIN), offset=done_lbl)
    fb.label(sol_ok)
    fb.op('JSGte', a=n_econ, b=i2, offset=hi)
    fb.op('JSGte', a=stacks, b=b.const('f64', 2), offset=hi)
    fb.op('JFalse', cond=is_cor, offset=lo)
    fb.op('JEq', a=hops, b=i1, offset=hi)
    fb.label(lo)
    fb.op('Add', dst=res, a=res, b=b.const('f64', INV_BONUS_LO))
    fb.op('JAlways', offset=u + 'wb')
    fb.label(hi)
    fb.op('Add', dst=res, a=res, b=b.const('f64', INV_BONUS_HI))
    fb.label(u + 'wb')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_WELL))
    fb.op('JEq', a=tmp_i, b=zi, offset=cont_lbl)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER)),
          b=b.const('f64', INV_WELL_WAT_MAX), offset=cont_lbl)
    fb.op('Add', dst=res, a=res, b=b.const('f64', INV_WELL_WAT_BONUS))
    fb.op('JAlways', offset=cont_lbl)
    del tmp_b


def _emit_prop_office(fb, b, cx, s, fac, up, k, z, res, is_cor, icnt, cnt_eco, cnt_st,
                      gkc, nref, tmp_i, veto_lbl, cont_lbl, done_lbl):
    """Realized-output `PropagandaOffice` gate (Corrino-only, -1.0 Auth/d permanent upkeep):
    Requires auth_net >= 6, villages >= 8, built < 2, no DENY/CHAIN reserve, empty > 0, occ >= 3, AND real high output:
    Spice+Refinery, Special+CraftsWorkshop, PreciousMetals+ProcessingPlant, >= 2 ResearchHub, or >= 2 real Eco/State
    producers (excluding MonitoringStation, InvestmentOffice, MaintenanceCenter)."""
    i32 = cx.t('i32')
    zi, i1, i2 = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2)
    u = _uid('qpo')
    pok = u + 'ok'
    fb.op('JFalse', cond=is_cor, offset=done_lbl)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)),
          b=b.const('f64', PROP_AUTH_NET_MIN), offset=veto_lbl)
    pvs = b.call('ent.Faction.getVillages', fac)
    fb.op('JNull', reg=pvs, offset=veto_lbl)
    pvlen = b.field(pvs, 'length')
    fb.op('JSLt', a=pvlen, b=b.const('i32', PROP_VILLAGES_MIN), offset=veto_lbl)
    pcnt, pi = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=pcnt, src=zi)
    fb.op('Mov', dst=pi, src=zi)
    b.loop_head(u + 'pl')
    fb.op('JSGte', a=pi, b=pvlen, offset=u + 'pld')
    pst = b.cast(b.call('hl.types.ArrayObj.getDyn', pvs, pi), 'ent.Structure')
    fb.op('Incr', dst=pi)
    fb.op('JNull', reg=pst, offset=u + 'pl')
    pup = b.field(pst, 'upgrades')
    fb.op('JNull', reg=pup, offset=u + 'pl')
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=pup, arg1=k, arg2=nref)
    fb.op('Add', dst=pcnt, a=pcnt, b=tmp_i)
    fb.op('JAlways', offset=u + 'pl')
    fb.label(u + 'pld')
    fb.op('JSGte', a=pcnt, b=b.const('i32', PROP_MAX_BUILT), offset=veto_lbl)
    bks.denial_need(fb, b, cx, fac, u + 'nd')
    fb.op('JAlways', offset=veto_lbl)
    fb.label(u + 'nd')
    bks.chain_need(fb, b, cx, fac, u + 'nc')
    fb.op('JAlways', offset=veto_lbl)
    fb.label(u + 'nc')
    fb.op('JSLte', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=zi, offset=veto_lbl)
    gos = cx.fn('ent.Structure.getOccupiedOutpostSlots')
    gnul = fb.reg(cx.code.types[gos.type.value].definition.args[1].value)
    fb.op('Null', dst=gnul)
    fb.op('Call2', dst=tmp_i, fun=gos.findex.value, arg0=s, arg1=gnul)
    fb.op('JSLt', a=tmp_i, b=b.const('i32', PROP_OCC_MIN), offset=veto_lbl)
    # 1. Spice + built Refinery
    fb.op('JNull', reg=z, offset=u + 'rh')
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', z), offset=u + 'sp')
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string('Refinery'), arg2=nref)
    fb.op('JSGte', a=tmp_i, b=i1, offset=pok)
    # 2. Special Region (aiWeight >= 20) + built CraftsWorkshop
    fb.label(u + 'sp')
    paw = fb.get(z, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=paw, offset=u + 'pm')
    pawf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=pawf, src=paw)
    fb.op('JSLt', a=pawf, b=b.const('f64', 20), offset=u + 'pm')
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string('CraftsWorkshop'), arg2=nref)
    fb.op('JSGte', a=tmp_i, b=i1, offset=pok)
    # 3. PreciousMetals + built ProcessingPlant
    fb.label(u + 'pm')
    fb.op('JFalse', cond=b.call('ent.Zone.hasNaturalResourceOptimizedWithBuilding', z, fb.string('ProcessingPlant')),
          offset=u + 'rh')
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string('ProcessingPlant'), arg2=nref)
    fb.op('JSGte', a=tmp_i, b=i1, offset=pok)
    # 4. >= 2 ResearchHub
    fb.label(u + 'rh')
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string('ResearchHub'), arg2=nref)
    fb.op('JSGte', a=tmp_i, b=i2, offset=pok)
    # 5. >= 2 real Economy / Statecraft producers (excluding zero-output MonitoringStation / InvestmentOffice / MaintenanceCenter)
    prod_n = fb.reg(i32)
    fb.op('Add', dst=prod_n, a=cnt_eco, b=cnt_st)
    fb.op('Sub', dst=prod_n, a=prod_n, b=icnt)
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string('MonitoringStation'), arg2=nref)
    fb.op('Sub', dst=prod_n, a=prod_n, b=tmp_i)
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=fb.string('MaintenanceCenter'), arg2=nref)
    fb.op('Sub', dst=prod_n, a=prod_n, b=tmp_i)
    fb.op('JSGte', a=prod_n, b=i2, offset=pok)
    fb.op('JAlways', offset=veto_lbl)
    fb.label(pok)
    fb.op('Add', dst=res, a=res, b=b.const('f64', PROP_BONUS))
    fb.op('JAlways', offset=cont_lbl)


def get_quirk_score_helper(cx, helpers, new_ids):
    """Return cached HL helper
    `(ent.Structure, ent.Faction, logic.Upgrades, String, ent.Zone, i32, f64, f64, f64) -> f64`
    applying universal quirk/region/synergy scoring (returning `NaN` on hard vetoes)."""
    fid = helpers.get('_qscore')
    if fid is not None:
        return fid
    mb_adj_fn = get_mb_adj_hops(cx, helpers, new_ids)
    i32, f64, b_t = cx.t('i32'), cx.t('f64'), cx.t('bool')
    fb = FB(cx, [cx.t('ent.Structure'), cx.t('ent.Faction'), cx.t('logic.Upgrades'),
                 cx.t('String'), cx.t('ent.Zone'), i32, f64, f64, f64], f64)
    b = B(fb)
    s, fac, up, k, z, qmask, res_in, rv_sol, rv_pc = 0, 1, 2, 3, 4, 5, 6, 7, 8
    zi, i1, i2, i3 = (b.const('i32', v) for v in (0, 1, 2, 3))
    res = fb.reg(f64)
    fb.op('Mov', dst=res, src=res_in)  # fail-safe outside try_()
    guard = fb.try_()
    fb.op('JNull', reg=s, offset='done')
    fb.op('JNull', reg=fac, offset='done')
    fb.op('JNull', reg=up, offset='done')
    fb.op('JNull', reg=k, offset='done')

    _emit_fusion_plant_bonus(fb, b, cx, fac, k, res)
    sk = b.field(s, 'kind')
    fb.op('JNull', reg=sk, offset='done')
    for vk_nm in ('Village', 'VillageFortified'):
        fb.op('JEq', a=b.call('String.__compare', sk, fb.dyn(fb.string(vk_nm))), b=zi, offset='is_vil')
    fb.op('JAlways', offset='done')
    fb.label('is_vil')

    # Single dispatch over CDB buildable village buildings -> (dom_c, bflags)
    dom_c, bflags = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=dom_c, src=zi)
    fb.op('Mov', dst=bflags, src=zi)
    vmeta = village_building_meta()
    for bid_nm in sorted(vmeta):
        d_val, bf_val = vmeta[bid_nm]
        nx_b = _uid('qbm')
        fb.op('JNotEq', a=b.call('String.__compare', k, fb.dyn(fb.string(bid_nm))), b=zi, offset=nx_b)
        fb.op('Mov', dst=dom_c, src=b.const('i32', d_val))
        fb.op('Mov', dst=bflags, src=b.const('i32', bf_val))
        fb.op('JAlways', offset='bmatched')
        fb.label(nx_b)
    fb.op('JAlways', offset='done')
    fb.label('bmatched')

    # Shared scratch registers
    tmp_i, tmp_f, tmp_b = fb.reg(i32), fb.reg(f64), fb.reg(b_t)
    is_cor = fb.reg(b_t)
    fb.op('Bool', dst=is_cor, value=False)
    fk = fb.get(fac, 'kind')
    fb.op('JNull', reg=fk, offset='ncor')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fk, 'String'), fb.dyn(fb.string('Corrino'))),
          b=zi, offset='ncor')
    fb.op('Bool', dst=is_cor, value=True)
    fb.label('ncor')

    hops = fb.reg(i32)
    fb.op('Mov', dst=hops, src=b.const('i32', -1))
    fb.op('JNull', reg=z, offset='nhops')
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    fb.op('Call3', dst=hops, fun=gdb.findex.value, arg0=z, arg1=fac, arg2=gnull)
    fb.label('nhops')
    fb.op('Call3', dst=hops, fun=mb_adj_fn, arg0=fac, arg1=z, arg2=hops)

    gkc = cx.fn('logic.Upgrades.getKindCount')
    nref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=nref)
    icnt = fb.reg(i32)
    fb.op('Call3', dst=icnt, fun=gkc.findex.value, arg0=up, arg1=fb.string('InvestmentOffice'), arg2=nref)

    # Accurate universal `stacks` from actual village traits + InvestmentOffice count, plus region/tax `rflags`
    stacks = fb.reg(f64)
    rflags = fb.reg(i32)
    fb.op('Mov', dst=stacks, src=b.const('f64', 1))
    fb.op('Mov', dst=rflags, src=zi)
    fb.op('JSLte', a=icnt, b=zi, offset='st_tr')
    fb.op('ToSFloat', dst=tmp_f, src=icnt)
    fb.op('Add', dst=stacks, a=stacks, b=tmp_f)
    fb.label('st_tr')
    hf = cx.fn('logic.TraitsManager.has')
    ha = [a.value for a in cx.code.types[hf.type.value].definition.args]
    tm_nulls = []
    for _ in range(2, len(ha)):
        nr_ = fb.reg(ha[2 + len(tm_nulls)])
        fb.op('Null', dst=nr_)
        tm_nulls.append(nr_)
    stm = b.call('ent.Object.get_traits', s)
    fb.op('JNull', reg=stm, offset='z_tr')
    for st_nm, st_add in (('TImperialAdministration_Neighbour', 1), ('Ecaz_Sanctuary_Neighbors', 1),
                          ('THeirOfArrakis_Village', 2)):
        hit_s, skp_s = _uid('sth'), _uid('sts')
        _emit_has_trait_fast(fb, cx, stm, hf, tm_nulls, tmp_b, st_nm, hit_s)
        fb.op('JAlways', offset=skp_s)
        fb.label(hit_s)
        fb.op('Add', dst=stacks, a=stacks, b=b.const('f64', st_add))
        fb.label(skp_s)
    _emit_has_trait_fast(fb, cx, stm, hf, tm_nulls, tmp_b, 'TImperialTaxes', 'hit_itax')
    fb.op('JAlways', offset='z_tr')
    fb.label('hit_itax')
    fb.op('Or', dst=rflags, a=rflags, b=b.const('i32', RF_IMPTAX))
    fb.label('z_tr')
    fb.op('JNull', reg=z, offset='tr_done')
    ztm = b.call('ent.Object.get_traits', z)
    fb.op('JNull', reg=ztm, offset='tr_done')
    for rt_nm, rf_bit in (('R_MoonDewVale', RF_MOONDEW), ('R_ShieldWall', RF_SHIELDWALL),
                          ('R_SandFall', RF_SANDFALL), ('R_CrescentRidge', RF_CRESCENT)):
        hit_r, skp_r = _uid('rth'), _uid('rts')
        _emit_has_trait_fast(fb, cx, ztm, hf, tm_nulls, tmp_b, rt_nm, hit_r)
        fb.op('JAlways', offset=skp_r)
        fb.label(hit_r)
        fb.op('Or', dst=rflags, a=rflags, b=b.const('i32', rf_bit))
        fb.label(skp_r)
    fb.label('tr_done')

    # Count `n_econ`, domain counts `cnt_eco`/`cnt_st`/`cnt_mil`, `ndom`, and `cnt` for `dom_c`
    n_econ = fb.reg(i32)
    fb.op('Mov', dst=n_econ, src=zi)
    for eb_v in _ECON_QUIRK_BITS:
        nx_e = _uid('qne')
        fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', eb_v))
        fb.op('JEq', a=tmp_i, b=zi, offset=nx_e)
        fb.op('Incr', dst=n_econ)
        fb.label(nx_e)
    dc = cx.fn('logic.Upgrades.domainCount')
    dc_nstr = fb.reg(cx.t('String'))
    dc_ndist = fb.reg(cx.code.types[dc.type.value].definition.args[3].value)
    fb.op('Null', dst=dc_nstr)
    fb.op('Null', dst=dc_ndist)
    cnt_eco, cnt_st, cnt_mil, ndom, cnt = (fb.reg(i32) for _ in range(5))
    fb.op('Call4', dst=cnt_eco, fun=dc.findex.value, arg0=up, arg1=fb.string('Economy'), arg2=dc_nstr, arg3=dc_ndist)
    fb.op('Call4', dst=cnt_st, fun=dc.findex.value, arg0=up, arg1=fb.string('Statecraft'), arg2=dc_nstr, arg3=dc_ndist)
    fb.op('Call4', dst=cnt_mil, fun=dc.findex.value, arg0=up, arg1=fb.string('Military'), arg2=dc_nstr, arg3=dc_ndist)
    fb.op('Mov', dst=ndom, src=zi)
    for dreg in (cnt_eco, cnt_st, cnt_mil):
        sk_d = _uid('qnd')
        fb.op('JSLte', a=dreg, b=zi, offset=sk_d)
        fb.op('Incr', dst=ndom)
        fb.label(sk_d)
    fb.op('Mov', dst=cnt, src=cnt_eco)
    fb.op('JEq', a=dom_c, b=i1, offset='cnt_ok')
    fb.op('Mov', dst=cnt, src=cnt_st)
    fb.op('JEq', a=dom_c, b=i2, offset='cnt_ok')
    fb.op('Mov', dst=cnt, src=cnt_mil)
    fb.label('cnt_ok')

    # P2: Realized-synergy InvestmentOffice & PropagandaOffice
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_INV))
    fb.op('JEq', a=tmp_i, b=zi, offset='chk_prop')
    _emit_inv_office(fb, b, cx, s, fac, up, z, qmask, res, is_cor, hops, stacks, n_econ,
                     icnt, cnt_eco, cnt_st, cnt_mil, ndom, gkc, nref, tmp_i, tmp_b, 'veto_nan', 'quirk_main', 'done')
    fb.label('chk_prop')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_PROP))
    fb.op('JEq', a=tmp_i, b=zi, offset='b_spec')
    _emit_prop_office(fb, b, cx, s, fac, up, k, z, res, is_cor, icnt, cnt_eco, cnt_st,
                      gkc, nref, tmp_i, 'veto_nan', 'quirk_main', 'done')

    # Existing building-specific boosts (gated by bflags so only matching kind runs)
    fb.label('b_spec')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_DEW | BF_WT))
    fb.op('JEq', a=tmp_i, b=zi, offset='bs_proc')
    _emit_water_margin_boost(fb, b, cx, s, fac, k, z, res, hops)
    fb.label('bs_proc')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_PROC))
    fb.op('JEq', a=tmp_i, b=zi, offset='bs_rh')
    fb.op('Add', dst=res, a=res, b=b.const('f64', PROC_PLANT_BONUS))
    fb.label('bs_rh')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_SCI))
    fb.op('JEq', a=tmp_i, b=zi, offset='bs_mb')
    fb.op('Bool', dst=tmp_b, value=False)
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_SCI))
    fb.op('JEq', a=tmp_i, b=zi, offset='rh_go')
    fb.op('Bool', dst=tmp_b, value=True)
    fb.label('rh_go')
    _emit_rh_ramp(fb, b, cx, fac, up, k, res, is_cor, hops, gkc, nref, nan_lbl='veto_nan', has_sci=tmp_b)
    fb.label('bs_mb')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_MILB))
    fb.op('JEq', a=tmp_i, b=zi, offset='bs_mt')
    _emit_mil_base_bonus(fb, b, cx, s, fac, up, k, res, gkc, nref)
    fb.label('bs_mt')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_MAINT))
    fb.op('JEq', a=tmp_i, b=zi, offset='bs_sl')
    _emit_maint_sol_boost(fb, b, cx, fac, k, res)
    fb.label('bs_sl')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_SILO))
    fb.op('JEq', a=tmp_i, b=zi, offset='quirk_main')
    _emit_early_silo_bonus(fb, b, cx, s, fac, up, k, z, res, gkc, nref)

    # P1: Universal Quirk-First Placement Engine
    fb.label('quirk_main')
    # 1. Conversion quirks: WaterTraders (DewCollector 1x wind, WindTrap 2x wind, WaterExtractor +25) & GlassSculptors
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_WTRAD))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_glass')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_WX))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_wtw')
    fb.op('Mul', dst=tmp_f, a=stacks, b=b.const('f64', WTRAD_WX_MULT))
    fb.op('Mul', dst=tmp_f, a=tmp_f, b=rv_sol)
    fb.op('Add', dst=res, a=res, b=tmp_f)
    fb.op('JAlways', offset='q_glass')
    fb.label('q_wtw')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_DEW | BF_WT))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_glass')
    fb.op('JNull', reg=z, offset='q_glass')
    wf = b.field(z, 'windForce')
    fb.op('ToSFloat' if fb.regs[wf] != f64 else 'Mov', dst=tmp_f, src=wf)
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_WT))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_wtm')
    fb.op('Mul', dst=tmp_f, a=tmp_f, b=b.const('f64', WTRAD_WT_MULT))
    fb.label('q_wtm')
    fb.op('Mul', dst=tmp_f, a=tmp_f, b=stacks)
    fb.op('Mul', dst=tmp_f, a=tmp_f, b=rv_sol)
    fb.op('Add', dst=res, a=res, b=tmp_f)

    fb.label('q_glass')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_GLASS))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_amps')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_IND))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_amps')
    fb.op('Mul', dst=tmp_f, a=stacks, b=b.const('f64', GLASS_SOL_PER_FAC))
    fb.op('Mul', dst=tmp_f, a=tmp_f, b=b.call('logic.Upgrades.getUpgradeFactor', up, k))
    fb.op('Mul', dst=tmp_f, a=tmp_f, b=rv_sol)
    fb.op('Add', dst=res, a=res, b=tmp_f)

    # 2. Building-amplifier & +1-limit specialist quirks (scaled by `stacks`)
    fb.label('q_amps')
    for q_bit, bf_bit, w_val in (
        (Q_HW, BF_HW, HW_PER_STACK),
        (Q_SCHOL, BF_SCHOL, SCHOL_PER_STACK),
        (Q_SCI, BF_SCI, SPEC_PER_STACK),
        (Q_SEC, BF_SEC, SPEC_PER_STACK),
        (Q_IND, BF_IND, SPEC_PER_STACK),
        (Q_YOUTH, BF_YOUTH, SPEC_PER_STACK),
    ):
        nx_a = _uid('qam')
        fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', q_bit))
        fb.op('JEq', a=tmp_i, b=zi, offset=nx_a)
        fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', bf_bit))
        fb.op('JEq', a=tmp_i, b=zi, offset=nx_a)
        fb.op('Mul', dst=tmp_f, a=stacks, b=b.const('f64', w_val))
        fb.op('Add', dst=res, a=res, b=tmp_f)
        fb.label(nx_a)
    # IngeniousMind -> +14 * stacks to all Economy buildings
    fb.op('JNotEq', a=dom_c, b=i1, offset='q_dom')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_ING))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_dom')
    fb.op('Mul', dst=tmp_f, a=stacks, b=b.const('f64', ING_PER_STACK))
    fb.op('Add', dst=res, a=res, b=tmp_f)

    # 3. Domain flat quirks (>= +12 * stacks): Merchants, DesertMiners, DataBrokers, StrongNetwork, Plunderers
    fb.label('q_dom')
    fb.op('JNotEq', a=dom_c, b=i1, offset='qd_st')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_MERCH))
    fb.op('JEq', a=tmp_i, b=zi, offset='qd_dm')
    fb.op('Mul', dst=tmp_f, a=rv_sol, b=b.const('f64', MERCH_SOL_PER_BLD))
    fb.op('Add', dst=tmp_f, a=tmp_f, b=b.const('f64', DOM_SOL_BASE))
    fb.op('JSGte', a=tmp_f, b=b.const('f64', DOM_FLOOR), offset='qd_m1')
    fb.op('Mov', dst=tmp_f, src=b.const('f64', DOM_FLOOR))
    fb.label('qd_m1')
    fb.op('Mul', dst=tmp_f, a=tmp_f, b=stacks)
    fb.op('Add', dst=res, a=res, b=tmp_f)
    fb.label('qd_dm')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_DMIN))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_cost')
    fb.op('Add', dst=tmp_f, a=rv_pc, b=b.const('f64', DOM_PC_BASE))
    fb.op('JSGte', a=tmp_f, b=b.const('f64', DOM_FLOOR), offset='qd_d1')
    fb.op('Mov', dst=tmp_f, src=b.const('f64', DOM_FLOOR))
    fb.label('qd_d1')
    fb.op('Mul', dst=tmp_f, a=tmp_f, b=stacks)
    fb.op('Add', dst=res, a=res, b=tmp_f)
    fb.op('JAlways', offset='q_cost')

    fb.label('qd_st')
    fb.op('JNotEq', a=dom_c, b=i2, offset='qd_ml')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_DBROK))
    fb.op('JEq', a=tmp_i, b=zi, offset='qd_sn')
    fb.op('Mul', dst=tmp_f, a=rv_sol, b=b.const('f64', DBROK_SOL_PER_BLD))
    fb.op('Add', dst=tmp_f, a=tmp_f, b=b.const('f64', DOM_SOL_BASE))
    fb.op('JSGte', a=tmp_f, b=b.const('f64', DOM_FLOOR), offset='qd_b1')
    fb.op('Mov', dst=tmp_f, src=b.const('f64', DOM_FLOOR))
    fb.label('qd_b1')
    fb.op('Mul', dst=tmp_f, a=tmp_f, b=stacks)
    fb.op('Add', dst=res, a=res, b=tmp_f)
    fb.label('qd_sn')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_SNET))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_cost')
    fb.op('Mul', dst=tmp_f, a=stacks, b=b.const('f64', SNET_PER_STACK))
    fb.op('Add', dst=res, a=res, b=tmp_f)
    fb.op('JAlways', offset='q_cost')

    fb.label('qd_ml')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_PLUND))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_cost')
    fb.op('Mul', dst=tmp_f, a=rv_sol, b=b.const('f64', MERCH_SOL_PER_BLD))
    fb.op('Add', dst=tmp_f, a=tmp_f, b=b.const('f64', DOM_SOL_BASE))
    fb.op('JSGte', a=tmp_f, b=b.const('f64', DOM_FLOOR), offset='qd_p1')
    fb.op('Mov', dst=tmp_f, src=b.const('f64', DOM_FLOOR))
    fb.label('qd_p1')
    fb.op('Mul', dst=tmp_f, a=tmp_f, b=stacks)
    fb.op('Add', dst=res, a=res, b=tmp_f)

    # 4. Cost, Special Region & Corrino TImperialTaxes quirks
    fb.label('q_cost')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_HANDY))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_reg')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_HANDY_HI))
    fb.op('JEq', a=tmp_i, b=zi, offset='qh_lo')
    fb.op('Add', dst=res, a=res, b=b.const('f64', HANDY_HI_BONUS))
    fb.op('JAlways', offset='q_reg')
    fb.label('qh_lo')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_HANDY_LO))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_reg')
    fb.op('Add', dst=res, a=res, b=b.const('f64', HANDY_LO_BONUS))

    fb.label('q_reg')
    for rf_bit, bf_bit, r_val in (
        (RF_MOONDEW, BF_WAT_UPK, MOONDEW_BONUS),
        (RF_SHIELDWALL, BF_SOL_HI, SHIELDWALL_BONUS),
        (RF_SANDFALL, BF_SOL_HI, SANDFALL_BONUS),
        (RF_CRESCENT, BF_WAT_BLD, CRESCENT_BONUS),
        (RF_IMPTAX, BF_MAJOR, IMPTAX_BONUS),
    ):
        nx_r = _uid('qrg')
        fb.op('And', dst=tmp_i, a=rflags, b=b.const('i32', rf_bit))
        fb.op('JEq', a=tmp_i, b=zi, offset=nx_r)
        fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', bf_bit))
        fb.op('JEq', a=tmp_i, b=zi, offset=nx_r)
        fb.op('Add', dst=res, a=res, b=b.const('f64', r_val))
        fb.label(nx_r)

    # 5. All 4 3-domain quirks (SupplyChains, Versatile, IntersectingData, FussyPeople):
    #    +25 * stacks on 3rd-domain completion (+15 * stacks extra on Versatile + Spice), +12 * stacks on 2nd-domain progress
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_3DOM))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_cor')
    fb.op('JNotEq', a=cnt, b=zi, offset='q_cor')
    fb.op('JEq', a=ndom, b=i2, offset='q3_comp')
    fb.op('JNotEq', a=ndom, b=i1, offset='q_cor')
    fb.op('Mul', dst=tmp_f, a=stacks, b=b.const('f64', THREE_DOM_PROG))
    fb.op('Add', dst=res, a=res, b=tmp_f)
    fb.op('JAlways', offset='q_cor')
    fb.label('q3_comp')
    fb.op('Mul', dst=tmp_f, a=stacks, b=b.const('f64', THREE_DOM_BONUS))
    fb.op('Add', dst=res, a=res, b=tmp_f)
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_VERS))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_cor')
    fb.op('JNull', reg=z, offset='q_cor')
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', z), offset='q_cor')
    fb.op('Mul', dst=tmp_f, a=stacks, b=b.const('f64', VERS_SPICE_EXTRA))
    fb.op('Add', dst=res, a=res, b=tmp_f)

    # 6. P2 Corrino 4-same-domain AdministrativeConsolidation (+18 at cnt==2, +34 at cnt==3)
    #    Skipped when conflicting with an uncompleted 3-domain quirk (`has_3dom & ndom < 3`) or capped PlascreteFactory
    fb.label('q_cor')
    fb.op('JFalse', cond=is_cor, offset='q_dup')
    fb.op('JEq', a=dom_c, b=i3, offset='q_dup')
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', Q_3DOM))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_cpc')
    fb.op('JSLt', a=ndom, b=i3, offset='q_dup')
    fb.label('q_cpc')
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', BF_IND))
    fb.op('JEq', a=tmp_i, b=zi, offset='q_cok')
    fb.op('JSGte', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_PLASCRETE)),
          b=b.const('f64', PC_CONS_STOCK_CAP), offset='done')
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_PLASCRETE)),
          b=b.const('f64', PC_CONS_NET_CAP), offset='done')
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=k, arg2=nref)
    fb.op('JSGte', a=tmp_i, b=i1, offset='done')
    fb.label('q_cok')
    fb.op('JEq', a=cnt, b=i2, offset='q_c2')
    fb.op('JEq', a=cnt, b=i3, offset='q_c3')
    fb.op('JAlways', offset='q_dup')
    fb.label('q_c2')
    fb.op('Add', dst=res, a=res, b=b.const('f64', COR_CONS2_BONUS))
    fb.op('JAlways', offset='q_dup')
    fb.label('q_c3')
    fb.op('Add', dst=res, a=res, b=b.const('f64', COR_CONS3_BONUS))

    # 7. Corrino 1-hop 2x stacking of high-ROI buildings (InvestmentOffice already passed realized-synergy above)
    fb.label('q_dup')
    _emit_cor_double_stack(fb, b, cx, fac, s, up, k, res, is_cor, hops, gkc, nref)
    fb.op('JAlways', offset='done')

    fb.label('veto_nan')
    fb.op('Mov', dst=res, src=_nan_f(fb, b, cx))
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_qscore'] = fid
    return fid
