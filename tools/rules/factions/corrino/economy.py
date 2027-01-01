"""Corrino-specific village economy scoring: PropagandaOffice, AdministrativeConsolidation, and 2x stacking.

Extracted from `rules/quirks.py` and `rules/quirkscore.py` so Corrino's village economy rules and
Princess Irulan's global +1 building duplicate limit live under `rules/factions/corrino/`.
"""
from rules import bkstate as bks
from rules.building_policy import emit_if_kind, emit_is_in_set, emit_is_kind
from rules.common import RES_AUTHORITY, RES_PLASCRETE, RES_SOLARI, _uid
from rules.factions.common import jump_if_councillor

PROP_AUTH_NET_MIN = 6.0   # min net Authority/day before Corrino builds PropagandaOffice (-1 Auth/day upkeep; post-build >= 5.0/day)
PROP_VILLAGES_MIN = 8     # min owned villages before Corrino builds PropagandaOffice (preserve Authority during expansion)
PROP_MAX_BUILT = 2        # empire-wide cap on PropagandaOffice (caps permanent Authority drain at -2.0/day)
PROP_OCC_MIN = 3          # min occupied building slots on a qualifying high-output village for PropagandaOffice
PROP_BONUS = 35           # PropagandaOffice score boost on qualifying Corrino villages
PROP_PEN = 250.0          # fallback PropagandaOffice score penalty when called without a hard-veto `nan_lbl`
COR_CONS2_BONUS = 18      # Corrino AdministrativeConsolidation synergy at domainCount == 2 (Economy / Statecraft)
COR_CONS3_BONUS = 34      # Corrino AdministrativeConsolidation synergy at domainCount == 3 (completes 4-same -20% upkeep)
COR_DUP_BONUS = (         # Corrino 1-hop (or any village with Irulan) 2x stacking bonuses on high-ROI buildings
    ('SpiceSilos', 30),
    ('InvestmentOffice', 32),
    ('ResearchHub', 22),
    ('Marketplace', 28),
    ('CraftsWorkshop', 25),
)
RH_MAX_COR_1HOP = 2       # max ResearchHubs per village (matches Corrino 1-hop 2x passive; stops 3x/4x slot spam)
PC_CONS_STOCK_CAP = 900   # Plascrete stock at or above which Corrino consolidation bonuses skip PlascreteFactory
PC_CONS_NET_CAP = 75      # net Plascrete/day at or above which Corrino consolidation bonuses skip PlascreteFactory


def emit_prop_office(fb, b, cx, s, fac, k, z, res, is_cor, village_meta,
                     gkc, nref, tmp_i, veto_lbl, cont_lbl, done_lbl):
    """Realized-output `PropagandaOffice` gate (Corrino-only, -1.0 Auth/d permanent upkeep):
    Requires auth_net >= 6, villages >= 8, built < 2, no DENY/CHAIN reserve, empty > 0, occ >= 3, AND real high output:
    Spice+Refinery, Special+CraftsWorkshop, PreciousMetals+ProcessingPlant, or two working
    Economy / Statecraft producers (including duplicate Research Hubs)."""
    from rules.econ import value_table  # econ imports the quirk scorer

    producer_kinds = sorted(bid for bid, (prod, _) in value_table().items()
                            if bid in village_meta and village_meta[bid][0] in (1, 2)
                            and any(qty > 0 for _, qty, _ in prod))
    i32 = cx.t('i32')
    zi, i2 = b.const('i32', 0), b.const('i32', 2)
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
    # getKindCount includes pending upgrades. They consume the office cap above,
    # but only working buildings provide output for this site's multiplier.
    buildings = b.field(s, 'buildings')
    fb.op('JNull', reg=buildings, offset=veto_lbl)
    arr = b.cast(b.field(buildings, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=veto_lbl)
    idx, producers = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=idx, src=zi)
    fb.op('Mov', dst=producers, src=zi)
    loop = u + 'site'
    b.loop_head(loop)
    fb.op('JSGte', a=idx, b=b.field(arr, 'length'), offset=veto_lbl)
    building = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, idx), 'ent.BaseBuilding')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=building, offset=loop)
    fb.op('JFalse', cond=b.call('ent.BaseBuilding.get_isWorking', building), offset=loop)
    kind = b.field(building, 'kind')
    fb.op('JNull', reg=kind, offset=loop)
    fb.op('JNull', reg=z, offset=u + 'count')
    emit_if_kind(fb, b, kind, 'Refinery', u + 'spice')
    emit_if_kind(fb, b, kind, 'CraftsWorkshop', u + 'special')
    emit_is_kind(fb, b, kind, 'ProcessingPlant', u + 'count')
    fb.op('JTrue', cond=b.call('ent.Zone.hasNaturalResourceOptimizedWithBuilding', z, kind), offset=pok)
    fb.label(u + 'count')
    emit_is_in_set(fb, b, kind, producer_kinds, u + 'prod')
    fb.op('JAlways', offset=loop)
    fb.label(u + 'prod')
    fb.op('Incr', dst=producers)
    fb.op('JSGte', a=producers, b=i2, offset=pok)
    fb.op('JAlways', offset=loop)
    fb.label(u + 'spice')
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', z), offset=pok)
    fb.op('JAlways', offset=loop)
    fb.label(u + 'special')
    paw = fb.get(z, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=paw, offset=loop)
    pawf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=pawf, src=paw)
    fb.op('JSGte', a=pawf, b=b.const('f64', 20), offset=pok)
    fb.op('JAlways', offset=loop)
    fb.label(pok)
    fb.op('Add', dst=res, a=res, b=b.const('f64', PROP_BONUS))
    fb.op('JAlways', offset=cont_lbl)


def emit_cor_consolidation(fb, b, cx, fac, up, k, qmask, bflags, res, is_cor, dom_c, ndom, cnt,
                           gkc, nref, tmp_i, q_3dom, bf_ind, done_lbl, next_lbl):
    """Corrino 4-same-domain AdministrativeConsolidation (+18 at cnt==2, +34 at cnt==3).
    Skipped when conflicting with an uncompleted 3-domain quirk (`has_3dom & ndom < 3`) or capped PlascreteFactory."""
    zi, i1, i2, i3 = (b.const('i32', v) for v in (0, 1, 2, 3))
    u = _uid('cco')
    cpc, cok, c2, c3 = u + 'pc', u + 'ok', u + '2', u + '3'
    fb.op('JFalse', cond=is_cor, offset=next_lbl)
    fb.op('JEq', a=dom_c, b=i3, offset=next_lbl)
    fb.op('And', dst=tmp_i, a=qmask, b=b.const('i32', q_3dom))
    fb.op('JEq', a=tmp_i, b=zi, offset=cpc)
    fb.op('JSLt', a=ndom, b=i3, offset=next_lbl)
    fb.label(cpc)
    fb.op('And', dst=tmp_i, a=bflags, b=b.const('i32', bf_ind))
    fb.op('JEq', a=tmp_i, b=zi, offset=cok)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_PLASCRETE)),
          b=b.const('f64', PC_CONS_STOCK_CAP), offset=done_lbl)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_PLASCRETE)),
          b=b.const('f64', PC_CONS_NET_CAP), offset=done_lbl)
    fb.op('Call3', dst=tmp_i, fun=gkc.findex.value, arg0=up, arg1=k, arg2=nref)
    fb.op('JSGte', a=tmp_i, b=i1, offset=done_lbl)
    fb.label(cok)
    fb.op('JEq', a=cnt, b=i2, offset=c2)
    fb.op('JEq', a=cnt, b=i3, offset=c3)
    fb.op('JAlways', offset=next_lbl)
    fb.label(c2)
    fb.op('Add', dst=res, a=res, b=b.const('f64', COR_CONS2_BONUS))
    fb.op('JAlways', offset=next_lbl)
    fb.label(c3)
    fb.op('Add', dst=res, a=res, b=b.const('f64', COR_CONS3_BONUS))


def emit_cor_double_stack(fb, b, cx, fac, s, up, k, res, is_cor, hops, gkc, nref):
    """Reward Corrino 2x stacking of high-ROI buildings (`COR_DUP_BONUS`) on 1-hop Main-Base-adjacent villages
    (or any village when Princess Irulan is active) when an empty slot exists and the village already holds
    exactly 1 copy of `k` (gating `ResearchHub` dupes on `sol_net >= RH_THIRD_SOL_MIN` or `_emit_sol_stock_bypass`
    once >= 2 `ResearchHub`s exist empire-wide)."""
    from rules.quirks import RH_THIRD_CNT, RH_THIRD_SOL_MIN, _emit_fac_upg_cnt, _emit_sol_stock_bypass

    i32 = cx.t('i32')
    zi, i1 = b.const('i32', 0), b.const('i32', 1)
    u = _uid('cds')
    done, hok = u + 'd', u + 'h'
    fb.op('JFalse', cond=is_cor, offset=done)
    fb.op('JEq', a=hops, b=i1, offset=hok)
    jump_if_councillor(fb, b, cx, fac, 'irulan', hok)
    fb.op('JAlways', offset=done)
    fb.label(hok)
    fb.op('JSLte', a=b.call('ent.Structure.getEmptyOutpostSlots', s), b=zi, offset=done)
    kcnt = fb.reg(i32)
    fb.op('Call3', dst=kcnt, fun=gkc.findex.value, arg0=up, arg1=k, arg2=nref)
    fb.op('JNotEq', a=kcnt, b=i1, offset=done)
    for bid, bonus in COR_DUP_BONUS:
        nx = _uid('cdx')
        fb.op('JNotEq', a=b.call('String.__compare', k, fb.dyn(fb.string(bid))), b=zi, offset=nx)
        if bid == 'ResearchHub':
            fcnt = _emit_fac_upg_cnt(fb, cx, fac, k)
            r_ok = _uid('cdr')
            fb.op('JSLt', a=fcnt, b=b.const('i32', RH_THIRD_CNT), offset=r_ok)
            fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)),
                  b=b.const('f64', RH_THIRD_SOL_MIN), offset=r_ok)
            _emit_sol_stock_bypass(fb, b, cx, fac, r_ok)
            fb.op('JAlways', offset=done)
            fb.label(r_ok)
        fb.op('Add', dst=res, a=res, b=b.const('f64', bonus))
        fb.op('JAlways', offset=done)
        fb.label(nx)
    fb.label(done)
