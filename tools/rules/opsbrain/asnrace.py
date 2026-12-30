"""Assassination of a racer to 30k Hegemony (AI-POLICY "Assassination of a racer").

Engine facts (decompiled, killplan 153731): `Spying.checkAssassinationTarget` runs only for a Statecraft AI (> 5 agents) and
picks its target by `HScoring.factions`; the `Assassination` / `InfiltrationCells` candidates exist for ANY AI type once
`Spying.assassinationTarget` equals the mission's target (filter closure f41384), and the rest is vanilla's: cells (100
Intel, Faction level 1), the start (500 Intel + 1000 Solari, Faction level 3 on the target + level 1 in each other category),
assassins walking to the cells, progress (`updateAssassinations`: over `Assassination_Score_Required` the target is out of the
match, `State.losePlayer(target, Assassinated)`). Vanilla's `assassination needs no war` holds (REVERSING "Assassination
against us": `build_order_nowar`). So the decision is the target: a faction whose victory decision (`vtgt`, else `vtg2`)
names a racer to 30k, or the nearest real finish of the whole table (State map `bkn`, the ETA leader the AI already forecasts),
that can still be assassinated before it finishes takes it as `assassinationTarget` early, whatever its AI type, and agent steering
(agents.py), the purchase scores (loadouts.py) and the Intel bank (buying.py) follow from the map ASN_TARGET: a plan, not a late gate.
Kilplan 164535: the racer was named at fin 61 days and the assassination needs ~48, with 40-390 Intel in stock, so it never started.

See asnbudget.py for the target-specific deadline forecast shared with buying.py.
Running assassinations use the best possible rate for cancellation decisions."""
import weakref

from rules import bkstate as bks
from rules.common import (
    B, FB, RES_INTEL, RES_SOLARI, SD_WANT_T, _global_map, _log_ev, _map_val, _ratio, _state, _throttle, _uid,
)
from rules.councilobj import _pair_map
from rules.opsbrain.asnbudget import (
    ASN_RATE_K, emit_deescalation_active, emit_need, forecast, other_requirements, target_budget,
)
from rules.opsbrain.designate import KIT_DUE_T
from rules.opsbrain.missions import jump_if_paid, mission_present
from rules.supply import build_nodrain_dist
from rules.vgate import vanilla_gate_path

ASN_VAL_T = 'asnvt'    # faction -> f64 game time when checkAssassinationTarget / asnrace last validated an idle target
ASN_VAL_TGT = 'asnvf'  # faction -> ent.Faction target validated at ASN_VAL_T (cleared while isAssassinating)
ASN_VAL_TTL = 20.0     # s: max age of ASN_VAL_T before buying.py waits for a fresh validation pass
_ASN_BUY_CACHE = {}
_CELL_CNT_CACHE = {}
_ALLY_VETO_CACHE = {}


ASN_KEEP_HYST = 8.0         # days: retention hysteresis for an existing ASN_TARGET with 1 planted InfiltrationCell
ASN_KEEP_HYST_2C = 14.0     # days: widened retention hysteresis for >= 2 planted InfiltrationCells (Match #57 P0-2b)
ASN_MIN_AGENTS = 5          # entry agent floor to set ASN_TARGET and start InfiltrationCells while agents 6-7 recruit
ASN_CHOAM_SHARE_MIN = 0.45  # CHOAM share ratio at which CHOAM ETA is treated as a hard deadline alongside Hegemony/Gov
ASN_CHOAM_LEAD_SH = 0.28    # lowered CHOAM-ETA admission for consensus leader (`bkl`) or confirmed `choam`-route rival
ASN_CHOAM_NEAR_SH = 0.40    # ... or >= 40% shares when CHOAM ETA is truly imminent (<= ASN_CHOAM_NEAR_D days)
ASN_CHOAM_NEAR_D = 15.0     # days: imminent CHOAM finish window paired with ASN_CHOAM_NEAR_SH
ASN_SOL_MIN = 1400.0        # min Solari stock to purchase a fresh `Assassination` (unless imminent <= ASN_SOL_DESP_D)
ASN_SOL_MIN_UNR = 900.0     # relaxed min Solari stock when primary `bkl` is deep-desert unreachable in Phase 0
ASN_SOL_FREE_MIN = 1200.0   # min unreserved Solari (`sol - sres`) to purchase a fresh `Assassination` (protects Base #2 / builds)
ASN_SOL_FREE_MIN_UNR = 700.0  # relaxed min unreserved Solari (`sol - sres`) under deep-desert unreachable pivot
ASN_UNR_DIST = 450.0        # units: `aimod_nodrain_dist(fac, bkl_base) > 450` in Phase 0 triggers deep-desert pivot
ASN_SOL_NET_MIN = 15.0      # min Solari net/day to purchase a fresh `Assassination` (unless imminent <= ASN_SOL_DESP_D)
ASN_SOL_DESP_D = 25.0       # days: imminent win threat waiving Solari sustainability guard (desperation justified)
ASN_CHOAM_VETO_SH = 0.28    # living rival CHOAM share blocking new non-leader Assassinations (anti-self-own)
ASN_CHOAM_VETO_D = 45.0     # days: living rival ROUTE_CHOAM horizon blocking new non-leader Assassinations
ASN_ALLY_ETA_D = 45.0       # days: Peace trading ally with finish ETA <= 45d overrides non-leader ally protection
ASN_ALLY_REP_MIN = 30.0     # rep_sc[fac][tgt] floor protecting a Peace ally even without an active Trade/Political pact
ASN_KIT_CONFLICT_INTEL = 650.0  # Intel ceiling below which an actively demanded MDefenseSabotage suppresses fresh ASN_TARGET
ASN_SKIP_BASE_HP = 0.50     # active PLAN_LEVEL >= 2 base-kill target lifeRatio below which fresh Assassination is skipped (Match #59 P0-3)
ASN_SKIP_BASE_HP_P2 = 0.70  # ... or below 70% HP once bcamp on that SAME target is actively assaulting (PHASE >= 2)
ASN_LEAD_MARGIN_D = 10.0    # days: skip launching a new 0-cell offensive Assassination when own REAL_ETA (`es`) beats target by > 10 d
ASN_LEAD_MARGIN_1C_D = 30.0 # days: widened self-ahead margin with 1 planted InfiltrationCell (sunk-cost stickiness)
ASN_LEAD_MARGIN_2C_D = 50.0 # days: widened self-ahead margin with >= 2 planted InfiltrationCells (still aborts if es < need)
ASN_CELL_ETA_BONUS = 20.0   # days: fresh-selection ETA credit per planted InfiltrationCell (capped at 3 cells = 60 d)


def _get_cell_count_fn(cx, new_ids=None):
    """Cached standalone HL helper `(fac, tgt) -> i32`: count zones of `tgt` carrying an InfiltrationCell of `fac`."""
    key = id(cx.code)
    entry = _CELL_CNT_CACHE.get(key)
    if entry is not None and entry[0]() is cx.code:
        return entry[1]
    i32, ft_f = cx.t('i32'), cx.t('ent.Faction')
    fb = FB(cx, [ft_f, ft_f], i32)
    b = B(fb)
    zi = b.const('i32', 0)
    cnt = fb.reg(i32)
    fb.op('Mov', dst=cnt, src=zi)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    za = b.cast(fb.get(1, 'zones', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=za, offset='end')
    z_i = fb.reg(i32)
    fb.op('Mov', dst=z_i, src=zi)
    b.loop_head('zl')
    fb.op('JSGte', a=z_i, b=b.field(za, 'length'), offset='end')
    z = b.as_a(b.call('hl.types.ArrayObj.getDyn', za, z_i), 'ent.Zone', 'zn')
    fb.op('JFalse', cond=b.call('ent.Zone.hasInfiltrationCell', z, 0), offset='zn')
    fb.op('Incr', dst=cnt)
    fb.label('zn')
    fb.op('Incr', dst=z_i)
    fb.op('JAlways', offset='zl')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=cnt)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    _CELL_CNT_CACHE[key] = (weakref.ref(cx.code), fid)
    return fid


def _emit_under_asn(fb, b, fac, yes_lbl):
    """Jump to `yes_lbl` when a detected enemy assassination against `fac` is active (`stateData.assassinationDetected` non-empty)."""
    u = _uid('aua')
    sd = b.field(fac, 'stateData')
    fb.op('JNull', reg=sd, offset=u)
    ad = b.field(sd, 'assassinationDetected')
    fb.op('JNull', reg=ad, offset=u)
    arr = b.cast(b.field(ad, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=u)
    fb.op('JSGt', a=b.field(arr, 'length'), b=b.const('i32', 0), offset=yes_lbl)
    fb.label(u)


def _emit_self_ahead(fb, b, cx, es, is_accel, tgt_eta, ahead_lbl, cells=None, need=None):
    """Jump to `ahead_lbl` when our own finite finish ETA (`es`) already comfortably beats `tgt_eta`:
    - 0 cells (`cells is None` or `cells <= 0`): `es + ASN_LEAD_MARGIN_D < tgt_eta`, or `V_RESP == 'accelerate'` with `es < tgt_eta`.
    - >= 1 planted cell: `es < need` (we finish before the assassination can complete) OR `es + margin < tgt_eta`
      (`ASN_LEAD_MARGIN_1C_D` for 1 cell, `ASN_LEAD_MARGIN_2C_D` for >= 2 cells); ignores transient `is_accel`."""
    u = _uid('asa')
    fb.op('JSLte', a=es, b=b.const('f64', 0), offset=u)
    fb.op('JSGte', a=es, b=b.const('f64', bks.ETA_MAX), offset=u)
    es_m = fb.reg(cx.t('f64'))
    if cells is None:
        fb.op('Add', dst=es_m, a=es, b=b.const('f64', ASN_LEAD_MARGIN_D))
        fb.op('JSLt', a=es_m, b=tgt_eta, offset=ahead_lbl)
        fb.op('JFalse', cond=is_accel, offset=u)
        fb.op('JSLt', a=es, b=tgt_eta, offset=ahead_lbl)
    else:
        u0, um = u + 'z', u + 'm'
        fb.op('JSLte', a=cells, b=b.const('i32', 0), offset=u0)
        if need is not None:
            fb.op('JSLt', a=es, b=need, offset=ahead_lbl)
        fb.op('Mov', dst=es_m, src=b.const('f64', ASN_LEAD_MARGIN_1C_D))
        fb.op('JSLt', a=cells, b=b.const('i32', 2), offset=um)
        fb.op('Mov', dst=es_m, src=b.const('f64', ASN_LEAD_MARGIN_2C_D))
        fb.label(um)
        fb.op('Add', dst=es_m, a=es, b=es_m)
        fb.op('JSLt', a=es_m, b=tgt_eta, offset=ahead_lbl)
        fb.op('JAlways', offset=u)
        fb.label(u0)
        fb.op('Add', dst=es_m, a=es, b=b.const('f64', ASN_LEAD_MARGIN_D))
        fb.op('JSLt', a=es_m, b=tgt_eta, offset=ahead_lbl)
        fb.op('JFalse', cond=is_accel, offset=u)
        fb.op('JSLt', a=es, b=tgt_eta, offset=ahead_lbl)
    fb.label(u)


def _emit_read_self_race(fb, b, cx, fac):
    """Read `(es, is_accel)`: own `REAL_ETA` (`ETA_MAX` when absent) and whether `V_RESP == 'accelerate'`."""
    es = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=es, src=b.const('f64', bks.ETA_MAX))
    ne = _uid('asr_ne')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), fac, ne, dst=es)
    fb.label(ne)
    is_accel = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=is_accel, value=False)
    u = _uid('asr_a')
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_RESP), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=u)
    rs = b.as_a(rv, 'String', u)
    fb.op('JNotEq', a=b.call('String.__compare', rs, fb.dyn(fb.string('accelerate'))), b=b.const('i32', 0), offset=u)
    fb.op('Bool', dst=is_accel, value=True)
    fb.label(u)
    return es, is_accel


def _emit_asn_eta(fb, b, cx, st, fac_r, dst):
    """f64 register `dst` = credible days to finish for target `fac_r` (ETA_MAX when none). Uses ROUTE_HEG and
    ROUTE_GOV directly; admits live ROUTE_CHOAM when no other finish exists, at >= 45% shares, at >= 28% shares
    when `fac_r` is the consensus leader (`bkl`) or on `ROUTE_NAME == 'choam'`, or at >= 40% within 15d."""
    f64 = cx.t('f64')
    u = _uid('aeta')
    fb.op('Mov', dst=dst, src=b.const('f64', bks.ETA_MAX))
    val = fb.reg(f64)
    for mp in (bks.ROUTE_HEG, bks.ROUTE_GOV):
        sk = _uid('aetm')
        ev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mp), fb.dyn(fac_r))
        fb.op('JNull', reg=ev, offset=sk)
        fb.op('SafeCast', dst=val, src=ev)
        fb.op('JSGte', a=val, b=dst, offset=sk)
        fb.op('Mov', dst=dst, src=val)
        fb.label(sk)
    cv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_CHOAM), fb.dyn(fac_r))
    fb.op('JNull', reg=cv, offset=u + 'd')
    fb.op('SafeCast', dst=val, src=cv)
    fb.op('JSGte', a=val, b=dst, offset=u + 'd')
    fb.op('JSGte', a=dst, b=b.const('f64', bks.ETA_MAX), offset=u + 'set')  # CHOAM-only / no other finish route
    fb.op('JNull', reg=st, offset=u + 'd')
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=u + 'd')
    sh = b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, fac_r)
    fb.op('JSGte', a=sh, b=_ratio(fb, b, ASN_CHOAM_SHARE_MIN), offset=u + 'set')
    fb.op('JSLt', a=sh, b=_ratio(fb, b, ASN_CHOAM_LEAD_SH), offset=u + 'd')
    bkl_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(st))
    fb.op('JNull', reg=bkl_v, offset=u + 'rt')
    fb.op('JEq', a=b.cast(bkl_v, 'ent.Faction'), b=fac_r, offset=u + 'set')
    fb.label(u + 'rt')
    rt_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_NAME), fb.dyn(fac_r))
    fb.op('JNull', reg=rt_v, offset=u + 'nr')
    fb.op('JEq', a=b.call('String.__compare', b.cast(rt_v, 'String'), fb.dyn(fb.string('choam'))),
          b=b.const('i32', 0), offset=u + 'set')
    fb.label(u + 'nr')
    fb.op('JSLt', a=sh, b=_ratio(fb, b, ASN_CHOAM_NEAR_SH), offset=u + 'd')
    fb.op('JSGt', a=val, b=b.const('f64', ASN_CHOAM_NEAR_D), offset=u + 'd')
    fb.label(u + 'set')
    fb.op('Mov', dst=dst, src=val)
    fb.label(u + 'd')


def _emit_choam_nonleader_veto(fb, b, cx, fac, st, tgt, veto_lbl):
    """Jump to `veto_lbl` when `tgt` is a non-leader (`tgt != bkl[st]` and `tgt != V_TGT[fac]`) while Economy victory
    is enabled and another living rival threatens CHOAM victory (`share >= 0.28` or `ROUTE_CHOAM <= 45d`) — killing a
    3rd party crashes CHOAM prices into the leader's lap and removes a potential ally."""
    u = _uid('acnv')
    zi = b.const('i32', 0)
    fb.op('JNull', reg=st, offset=u + 'ok')
    fb.op('JNull', reg=tgt, offset=u + 'ok')
    bkl_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(st))
    fb.op('JNull', reg=bkl_v, offset=u + 'vt')
    fb.op('JEq', a=b.cast(bkl_v, 'ent.Faction'), b=tgt, offset=u + 'ok')
    fb.label(u + 'vt')
    vt_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=vt_v, offset=u + 'rr')
    fb.op('JEq', a=b.cast(vt_v, 'ent.Faction'), b=tgt, offset=u + 'ok')
    fb.label(u + 'rr')
    rr_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), fb.dyn(st))
    fb.op('JNull', reg=rr_v, offset=u + 'mk')
    rr_i = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=rr_i, src=rr_v)
    fb.op('And', dst=rr_i, a=rr_i, b=b.const('i32', 2))
    fb.op('JEq', a=rr_i, b=zi, offset=u + 'ok')
    fb.label(u + 'mk')
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=u + 'ok')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset=u + 'ok')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=u + 'ok')
    rcm = _global_map(fb, b, cx, bks.ROUTE_CHOAM)
    rsh_min = _ratio(fb, b, ASN_CHOAM_VETO_SH)
    rd_max = b.const('f64', ASN_CHOAM_VETO_D)
    ri = fb.reg(cx.t('i32'))
    rd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ri, src=zi)
    b.loop_head(u + 'lp')
    fb.op('JSGte', a=ri, b=b.field(facs, 'length'), offset=u + 'ok')
    rf = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, ri), 'ent.Faction')
    fb.op('Incr', dst=ri)
    fb.op('JNull', reg=rf, offset=u + 'lp')
    fb.op('JEq', a=rf, b=fac, offset=u + 'lp')
    fb.op('JEq', a=rf, b=tgt, offset=u + 'lp')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', rf), offset=u + 'lp')
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', mkt, rf), offset=u + 'rc')
    fb.op('JSGte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, rf),
          b=rsh_min, offset=veto_lbl)
    fb.label(u + 'rc')
    _map_val(fb, b, cx, rcm, rf, u + 'lp', dst=rd)
    fb.op('JSLte', a=rd, b=rd_max, offset=veto_lbl)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'ok')


def _get_ally_veto_fn(cx, new_ids=None):
    """Cached standalone HL helper `(fac, st, tgt, eta) -> bool`: True when `tgt` is a non-leader
    (`tgt != bkl[st]` and `tgt != V_TGT[fac]`), not close to winning (`eta > ASN_ALLY_ETA_D`), at Peace with `fac`
    (`State.areAtPeace`), AND either holds an active `TradeAgreement` / `PoliticalAgreement` with `fac` or has
    observable reputation `rep_sc[fac][tgt] >= ASN_ALLY_REP_MIN`."""
    key = id(cx.code)
    entry = _ALLY_VETO_CACHE.get(key)
    if entry is not None and entry[0]() is cx.code:
        if new_ids is not None:
            new_ids.add(entry[1])
        return entry[1]
    ft_f = cx.t('ent.Faction')
    fb = FB(cx, [ft_f, cx.t('logic.state.State'), ft_f, cx.t('f64')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    fb.op('JEq', a=0, b=2, offset='end')
    fb.op('JSLte', a=3, b=b.const('f64', ASN_ALLY_ETA_D), offset='end')
    bkl_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(1))
    fb.op('JNull', reg=bkl_v, offset='chk_vt')
    fb.op('JEq', a=b.cast(bkl_v, 'ent.Faction'), b=2, offset='end')
    fb.label('chk_vt')
    vt_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(0))
    fb.op('JNull', reg=vt_v, offset='chk_pc')
    fb.op('JEq', a=b.cast(vt_v, 'ent.Faction'), b=2, offset='end')
    fb.label('chk_pc')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtPeace', 1, 0, 2), offset='end')
    dm = b.field(1, 'diplomacy')
    fb.op('JNull', reg=dm, offset='chk_rep')
    fb.op('JTrue', cond=b.call('logic.state.DiplomacyManager.hasTreatyWith', dm, fb.string('TradeAgreement'), 0, 2),
          offset='veto')
    fb.op('JTrue', cond=b.call('logic.state.DiplomacyManager.hasTreatyWith', dm, fb.string('PoliticalAgreement'), 0, 2),
          offset='veto')
    fb.label('chk_rep')
    rsc = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _pair_map(fb, b, cx, 'rep_sc', 0), 2, 'end', dst=rsc)
    fb.op('JSLt', a=rsc, b=b.const('f64', ASN_ALLY_REP_MIN), offset='end')
    fb.label('veto')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    _ALLY_VETO_CACHE[key] = (weakref.ref(cx.code), fid)
    return fid


def _emit_ally_nonleader_veto(fb, b, cx, fac, st, tgt, eta, veto_lbl, *, new_ids=None):
    """Jump to `veto_lbl` when `tgt` is a protected non-leader Peace trading/reputation ally (`eta > 45d`)."""
    v = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=v, fun=_get_ally_veto_fn(cx, new_ids), arg0=fac, arg1=st, arg2=tgt, arg3=eta)
    fb.op('JTrue', cond=v, offset=veto_lbl)


def _get_asn_buy_ok_fn(cx, new_ids=None):
    """Cached standalone HL helper `(fac, st, tf) -> i32` (1 = OK to offer `Assassination`, 0 = drop).
    Rejects `Assassination` purchase when:
    1. `Deescalation` is active (launching `Assassination` returns `Invalid` for the full 600 s cycle).
    2. `ASN_VAL_T[fac]` is missing/stale (> `ASN_VAL_TTL`) or `ASN_VAL_TGT[fac] != tf` (prevents the post-cancel
       re-buy race before `checkAssassinationTarget` / `asnrace` re-validates after an assassination ends).
    3. `ASN_TARGET[fac]` is set (racer rule owns the target) and either `ASN_TARGET[fac] != tf` or live
       `need > eta (+ ASN_KEEP_HYST when >= 1 InfiltrationCell placed on tf)`."""
    key = id(cx.code)
    entry = _ASN_BUY_CACHE.get(key)
    if entry is not None and entry[0]() is cx.code:
        return entry[1]
    i32, f64 = cx.t('i32'), cx.t('f64')
    ft_f = cx.t('ent.Faction')
    fb = FB(cx, [ft_f, cx.t('logic.state.State'), ft_f], i32)
    b = B(fb)
    zi, one = b.const('i32', 0), b.const('i32', 1)
    res = fb.reg(i32)
    fb.op('Mov', dst=res, src=zi)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    emit_deescalation_active(fb, b, cx, 1, 'end')
    _emit_under_asn(fb, b, 0, 'end')
    # P0-3 (Match #59) / P1-1 (Match #64): block buying a fresh Assassination on our active PLAN_LEVEL >= 2
    # base-kill target once its active base is below ASN_SKIP_BASE_HP (50%) or in PHASE >= 2 below 70%.
    bks.plan_level_below(fb, b, cx, 0, 2, 'bk_ok')
    bk_vt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(0))
    fb.op('JNull', reg=bk_vt, offset='bk_ok')
    fb.op('JNotEq', a=b.as_a(bk_vt, 'ent.Faction', 'bk_ok'), b=2, offset='bk_ok')
    bk_be = bks.camp_base(fb, b, cx, 0, 2, 'bk_ok')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', bk_be), offset='bk_ok')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', b.as_a(bk_be, 'ent.Structure', 'bk_ok')),
          offset='bk_ok')
    bk_lr = b.call('ent.Entity.get_lifeRatio', bk_be)
    fb.op('JSLt', a=bk_lr, b=b.const('f64', ASN_SKIP_BASE_HP), offset='end')
    fb.op('JSGte', a=bk_lr, b=b.const('f64', ASN_SKIP_BASE_HP_P2), offset='bk_ok')
    bk_pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(bk_be))
    fb.op('JNull', reg=bk_pv, offset='bk_ok')
    bk_pi = fb.reg(i32)
    fb.op('SafeCast', dst=bk_pi, src=bk_pv)
    fb.op('JSGte', a=bk_pi, b=b.const('i32', 2), offset='end')
    fb.label('bk_ok')
    _emit_choam_nonleader_veto(fb, b, cx, 0, 1, 2, 'end')
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, ASN_VAL_T), fb.dyn(0))
    fb.op('JNull', reg=tv, offset='end')
    fv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, ASN_VAL_TGT), fb.dyn(0))
    fb.op('JNull', reg=fv, offset='end')
    fb.op('JNotEq', a=b.cast(fv, 'ent.Faction'), b=2, offset='end')
    age = fb.reg(f64)
    fb.op('SafeCast', dst=age, src=tv)
    fb.op('Sub', dst=age, a=b.field(1, 'time'), b=age)
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset='end')
    fb.op('JSGt', a=age, b=b.const('f64', ASN_VAL_TTL), offset='end')
    own = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(0))
    fb.op('JNull', reg=own, offset='chk_live')
    fb.op('JNotEq', a=b.cast(own, 'ent.Faction'), b=2, offset='end')
    fb.label('chk_live')
    eta, need = fb.reg(f64), fb.reg(f64)
    _emit_asn_eta(fb, b, cx, 1, 2, eta)
    _emit_ally_nonleader_veto(fb, b, cx, 0, 1, 2, eta, 'end', new_ids=new_ids)
    fb.op('JSLt', a=eta, b=b.const('f64', bks.ETA_MAX), offset='has_eta')
    fb.op('JNull', reg=own, offset='chk_sol')  # vanilla Statecraft AI target with no finite finish deadline
    fb.op('JAlways', offset='end')
    fb.label('has_eta')
    z_cnt = fb.reg(i32)
    fb.op('Call2', dst=z_cnt, fun=_get_cell_count_fn(cx, new_ids), arg0=0, arg1=2)
    plan = forecast(fb, b, cx, 0, 1)
    fb.op('JNull', reg=plan.spm, offset='end')
    emit_need(fb, b, cx, plan, target_budget(fb, b, cx, plan, 2, z_cnt), need)
    es_b, acc_b = _emit_read_self_race(fb, b, cx, 0)
    _emit_self_ahead(fb, b, cx, es_b, acc_b, eta, 'end', cells=z_cnt, need=need)
    limit = fb.reg(f64)
    fb.op('Mov', dst=limit, src=eta)
    fb.op('JSLte', a=z_cnt, b=zi, offset='chk_eta')
    fb.op('JSLt', a=z_cnt, b=b.const('i32', 2), offset='has_c1')
    fb.op('Add', dst=limit, a=eta, b=b.const('f64', ASN_KEEP_HYST_2C))
    fb.op('JAlways', offset='chk_eta')
    fb.label('has_c1')
    fb.op('Add', dst=limit, a=eta, b=b.const('f64', ASN_KEEP_HYST))
    fb.label('chk_eta')
    fb.op('JSGt', a=need, b=limit, offset='end')
    # Solari sustainability guard: launching a fresh Assassination costs 1000 Solari + upkeep; require healthy Solari
    # stock, unreserved cash (`sol - sres`), & net income unless target is an imminent <= 25d win threat (desperation).
    # Deep-desert unreachable pivot: when targeting an unreachable primary `bkl` (`VK_UNR_B[fac] == bkl_base`, OR
    # `aimod_nodrain_dist(fac, bkl_base) > 450.0` while `PHASE[bkl_base] == 0`), relax `ASN_SOL_MIN` to 900 and
    # `sol - sres` floor to 700 so the AI pivots earlier when cross-map base-kill is stalled in Phase 0.
    fb.label('chk_sol')
    fb.op('JSLte', a=eta, b=b.const('f64', ASN_SOL_DESP_D), offset='ok')
    sol_min, sfree_min = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=sol_min, src=b.const('f64', ASN_SOL_MIN))
    fb.op('Mov', dst=sfree_min, src=b.const('f64', ASN_SOL_FREE_MIN))
    bkl_f = fb.reg(ft_f)
    fb.op('Null', dst=bkl_f)
    bkl_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(1))
    fb.op('JNull', reg=bkl_v, offset='unr_vt')
    fb.op('Mov', dst=bkl_f, src=b.as_a(bkl_v, 'ent.Faction', 'unr_vt'))
    fb.op('JNotEq', a=bkl_f, b=0, offset='unr_chk')
    fb.label('unr_vt')
    vt_v2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(0))
    fb.op('JNull', reg=vt_v2, offset='unr_done')
    fb.op('Mov', dst=bkl_f, src=b.as_a(vt_v2, 'ent.Faction', 'unr_done'))
    fb.label('unr_chk')
    fb.op('JNull', reg=bkl_f, offset='unr_done')
    fb.op('JNotEq', a=bkl_f, b=2, offset='unr_done')
    bkl_be = bks.camp_base(fb, b, cx, 0, bkl_f, 'unr_done')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', bkl_be), offset='unr_done')
    from rules.victory import VK_UNR_B
    unr_bv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VK_UNR_B), fb.dyn(0))
    fb.op('JNull', reg=unr_bv, offset='unr_ph')
    fb.op('JEq', a=b.as_a(unr_bv, 'ent.Entity', 'unr_ph'), b=bkl_be, offset='unr_hit')
    fb.label('unr_ph')
    unr_pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(bkl_be))
    fb.op('JNull', reg=unr_pv, offset='unr_nd')
    unr_pi = fb.reg(i32)
    fb.op('SafeCast', dst=unr_pi, src=unr_pv)
    fb.op('JNotEq', a=unr_pi, b=zi, offset='unr_done')
    fb.label('unr_nd')
    nd_fid = build_nodrain_dist(cx)
    if new_ids is not None:
        new_ids.add(nd_fid)
    nd_d = fb.reg(f64)
    fb.op('Call2', dst=nd_d, fun=nd_fid, arg0=0, arg1=bkl_be)
    fb.op('JSLte', a=nd_d, b=b.const('f64', ASN_UNR_DIST), offset='unr_done')
    fb.label('unr_hit')
    fb.op('Mov', dst=sol_min, src=b.const('f64', ASN_SOL_MIN_UNR))
    fb.op('Mov', dst=sfree_min, src=b.const('f64', ASN_SOL_FREE_MIN_UNR))
    fb.label('unr_done')
    sol, sres, sfree = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=sol, src=b.call('ent.Faction.getResource', 0, b.const('i32', RES_SOLARI)))
    fb.op('JSLt', a=sol, b=sol_min, offset='end')
    fb.op('Mov', dst=sres, src=b.const('f64', 0))
    ctl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctl, offset='sres_ok')
    rm = b.field(ctl, 'resourceManager')
    fb.op('JNull', reg=rm, offset='sres_ok')
    fb.op('Mov', dst=sres, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, fb.string('Solari'),
                                     b.const('i32', -1)))
    fb.label('sres_ok')
    fb.op('Sub', dst=sfree, a=sol, b=sres)
    fb.op('JSLt', a=sfree, b=sfree_min, offset='end')
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', 0, b.const('i32', RES_SOLARI)),
          b=b.const('f64', ASN_SOL_NET_MIN), offset='end')
    fb.label('ok')
    fb.op('Mov', dst=res, src=one)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    _ASN_BUY_CACHE[key] = (weakref.ref(cx.code), fid)
    return fid


def emit_asn_buy_ok(fb, b, cx, new_ids, fac, st, tf, bad_lbl):
    """Fall through when `Assassination` targeting `tf` is currently legal & freshly validated to buy; else jump to
    `bad_lbl` (delegates to cached HL helper)."""
    fid = _get_asn_buy_ok_fn(cx, new_ids)
    ok = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=ok, fun=fid, arg0=fac, arg1=st, arg2=tf)
    fb.op('JEq', a=ok, b=b.const('i32', 0), offset=bad_lbl)


def emit_race(fb, b, cx, helpers, sp, f, race, eta, need, done):
    """Inside `checkAssassinationTarget`'s wrapper after vanilla ran: register `sp` is the Spying, `f` its faction. Sets
    `race` (i32, 1 = the target is ours by this rule), `eta` / `need` (f64, days: the racer's earliest enabled finish, the
    assassination) for the `opatg` row; jumps to `done` when nothing is to be changed. Candidates in order: the decision's
    racer (`vtgt`, skipped when voluntary), the second (`vtg2`), the ETA leader of the table (State map `bkn`)."""
    vanilla_gate_path(fb, b, sp, ('f',), done)  # rules/vgate.py: a vanilla faction keeps vanilla's target
    spm = b.call('ent.Faction.get_spyManager', f)
    fb.op('JNull', reg=spm, offset=done)
    asn = _global_map(fb, b, cx, bks.ASN_TARGET)
    blk = _global_map(fb, b, cx, bks.ASN_BLOCK)
    vt_mp = _global_map(fb, b, cx, ASN_VAL_T)
    vf_mp = _global_map(fb, b, cx, ASN_VAL_TGT)
    own = b.cast(b.call('haxe.ds.ObjectMap.get', asn, fb.dyn(f)), 'ent.Faction')
    cur = b.field(sp, 'assassinationTarget')
    st = _state(fb, b, cx)

    def _clear_val():
        b.call('haxe.ds.ObjectMap.remove', vt_mp, fb.dyn(f))
        b.call('haxe.ds.ObjectMap.remove', vf_mp, fb.dyn(f))

    def _stamp_val(tgt_r):
        u_sv = _uid('asv')
        fb.op('JNull', reg=st, offset=u_sv + 'c')
        fb.op('JNull', reg=tgt_r, offset=u_sv + 'c')
        b.call('haxe.ds.ObjectMap.set', vt_mp, fb.dyn(f), fb.dyn(b.field(st, 'time')))
        b.call('haxe.ds.ObjectMap.set', vf_mp, fb.dyn(f), fb.dyn(tgt_r))
        fb.op('JAlways', offset=u_sv + 'd')
        fb.label(u_sv + 'c')
        _clear_val()
        fb.label(u_sv + 'd')

    idle = _uid('aridle')
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinating', spm), offset=idle)
    # While an assassination runs, invalidate any prior idle validation stamp so a cancel never triggers an instant
    # stale re-buy before checkAssassinationTarget / asnrace re-validates on the next idle tick.
    _clear_val()
    # a running one is never retargeted. Ours stops only when a finite credible finish threatens it and it cannot
    # finish before the racer does even at its best rate (`ASN_RATE_K` of the cap per day at factor 1, 3 agents)
    fb.op('JNull', reg=own, offset=done)
    fb.op('JNotEq', a=cur, b=own, offset=done)
    _emit_asn_eta(fb, b, cx, st, own, eta)
    fb.op('JSGte', a=eta, b=b.const('f64', bks.ETA_MAX), offset=done)
    fac_ = b.call('logic.faction.SpyManager.getAssassinationFactor', spm)
    left = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=left, a=b.const('f64', 1), b=b.call('logic.faction.SpyManager.getAssassinationPercent', spm, own))
    fb.op('Mul', dst=need, a=b.const('f64', ASN_RATE_K), b=eta)  # the share of the cap the best rate still adds before the racer finishes
    fb.op('JSGte', a=need, b=left, offset=done)
    b.call('logic.faction.SpyManager.doCancelAssassination', spm, own)
    b.call('haxe.ds.ObjectMap.set', blk, fb.dyn(f), fb.dyn(own))
    b.call('haxe.ds.ObjectMap.remove', asn, fb.dyn(f))
    v0 = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v0, fun=cx.fn('logic.ai.Spying.rerollAgentAssignments').findex.value, arg0=sp)  # the agents go back to the loadout
    _throttle(fb, b, cx, 'asnstop', f, 30, done)
    _log_ev(fb, b, cx, helpers, 'asnstop', [('f', fb.get(f, 'kind')), ('to', fb.get(own, 'kind')), ('fac', fac_),
                                            ('left', left), ('eta', eta)])
    fb.op('JAlways', offset=done)
    fb.label(idle)
    want = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=want)
    cand = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=cand)
    why = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=why, src=b.const('i32', 0))
    fb.op('Mov', dst=race, src=b.const('i32', 0))
    nag = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nag, src=b.const('i32', 0))
    has_asn = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=has_asn, value=False)
    under_asn = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=under_asn, value=False)
    ua_hit, ua_d = _uid('arua'), _uid('aruad')
    _emit_under_asn(fb, b, f, ua_hit)
    fb.op('JAlways', offset=ua_d)
    fb.label(ua_hit)
    fb.op('Bool', dst=under_asn, value=True)
    fb.label(ua_d)
    bk_dmg_tgt = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=bk_dmg_tgt)
    no_want = _uid('arnw')
    # domination-only mode (`ROUTES_RAW == 0`) has no race deadline: never pick a racer target
    rrawv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), fb.dyn(st))
    rraw_ok = _uid('arrr')
    fb.op('JNull', reg=rrawv, offset=rraw_ok)
    rrawi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=rrawi, src=rrawv)
    fb.op('JEq', a=rrawi, b=b.const('i32', 0), offset=no_want)
    fb.label(rraw_ok)
    raw_t1 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(f)), 'ent.Faction')
    # P0-3 (Match #59) / P1-1 (Match #64): if `raw_t1` (`V_TGT[f]`) is our active PLAN_LEVEL >= 2 base-kill target
    # whose active base is alive below ASN_SKIP_BASE_HP (50%) or actively assaulted (PHASE >= 2) below 70% HP,
    # skip it for idle pre-start retention (!has_asn) and fresh selection.
    bkd_d, bkd_hit = _uid('arbkd'), _uid('arbkh')
    fb.op('JNull', reg=raw_t1, offset=bkd_d)
    bks.plan_level_below(fb, b, cx, f, 2, bkd_d)
    bkd_be = bks.camp_base(fb, b, cx, f, raw_t1, bkd_d)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', bkd_be), offset=bkd_d)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', b.as_a(bkd_be, 'ent.Structure', bkd_d)),
          offset=bkd_d)
    bkd_lr = b.call('ent.Entity.get_lifeRatio', bkd_be)
    fb.op('JSLt', a=bkd_lr, b=b.const('f64', ASN_SKIP_BASE_HP), offset=bkd_hit)
    fb.op('JSGte', a=bkd_lr, b=b.const('f64', ASN_SKIP_BASE_HP_P2), offset=bkd_d)
    bkd_pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(bkd_be))
    fb.op('JNull', reg=bkd_pv, offset=bkd_d)
    bkd_pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=bkd_pi, src=bkd_pv)
    fb.op('JSLt', a=bkd_pi, b=b.const('i32', 2), offset=bkd_d)
    fb.label(bkd_hit)
    fb.op('Mov', dst=bk_dmg_tgt, src=raw_t1)
    fb.label(bkd_d)
    t1 = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=t1, src=raw_t1)
    t1_ok = _uid('art1')
    bks.plan_voluntary(fb, b, cx, f, t1_ok)  # voluntary neighbor must not hijack espionage; t2/t3 still evaluate real racers
    fb.op('Null', dst=t1)
    fb.label(t1_ok)
    t2 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT2), fb.dyn(f)), 'ent.Faction')
    t3 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SOON), fb.dyn(st)), 'ent.Faction')
    sd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sd, src=b.const('f64', bks.ETA_MAX))
    sd_ok = _uid('arsd')
    fb.op('JNull', reg=t3, offset=sd_ok)
    _emit_asn_eta(fb, b, cx, st, t3, sd)
    fb.label(sd_ok)
    # Fastest credible living enemy contender (`t4`) and highest-invested planted-cell rival (`t5`, >= 1 cell,
    # ties broken by lowest ETA) across `st.factions`, computed whenever any of (t1, t2, t3, own) names a non-self
    # target. Ensures a slower 3rd-place target isn't picked ahead of a much faster threat, while existing planted
    # cells remain eligible even if their owner momentarily drops out of (t1, t2, t3, t4) (Match #64 P1-1).
    cell_fn = _get_cell_count_fn(cx)
    t4 = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=t4)
    t4_d = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t4_d, src=b.const('f64', bks.ETA_MAX))
    t5 = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=t5)
    t5_best_c = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=t5_best_c, src=b.const('i32', 0))
    t5_d = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t5_d, src=b.const('f64', bks.ETA_MAX))
    t4_go, t4_dn, t4_l, t4_nx = _uid('art4g'), _uid('art4d'), _uid('art4l'), _uid('art4n')
    for ref_t in (t1, t2, t3, own):
        t4_ck = _uid('art4c')
        fb.op('JNull', reg=ref_t, offset=t4_ck)
        fb.op('JNotEq', a=ref_t, b=f, offset=t4_go)
        fb.label(t4_ck)
    fb.op('JAlways', offset=t4_dn)
    fb.label(t4_go)
    t4_fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=t4_fs, offset=t4_dn)
    t4_i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=t4_i, src=b.const('i32', 0))
    t4_e = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t4_e, src=b.const('f64', bks.ETA_MAX))
    t5_c = fb.reg(cx.t('i32'))
    b.loop_head(t4_l)
    fb.op('JSGte', a=t4_i, b=b.field(t4_fs, 'length'), offset=t4_dn)
    t4_f = b.cast(b.call('hl.types.ArrayObj.getDyn', t4_fs, t4_i), 'ent.Faction')
    fb.op('Incr', dst=t4_i)
    fb.op('JNull', reg=t4_f, offset=t4_l)
    fb.op('JEq', a=t4_f, b=f, offset=t4_l)
    fb.op('JEq', a=t4_f, b=bk_dmg_tgt, offset=t4_l)
    t4_mb = b.call('ent.Faction.get_mainBase', t4_f)
    fb.op('JNull', reg=t4_mb, offset=t4_l)
    t4_mbe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=t4_mbe, src=t4_mb)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', t4_mbe), offset=t4_l)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', t4_mb), offset=t4_l)
    _emit_asn_eta(fb, b, cx, st, t4_f, t4_e)
    fb.op('JSGte', a=t4_e, b=t4_d, offset=t4_nx)
    fb.op('Mov', dst=t4_d, src=t4_e)
    fb.op('Mov', dst=t4, src=t4_f)
    fb.label(t4_nx)
    t5_nx, t5_set = _uid('art5n'), _uid('art5s')
    fb.op('JSGte', a=t4_e, b=b.const('f64', bks.ETA_MAX), offset=t5_nx)
    fb.op('Call2', dst=t5_c, fun=cell_fn, arg0=f, arg1=t4_f)
    fb.op('JSLt', a=t5_c, b=b.const('i32', 1), offset=t5_nx)
    fb.op('JSGt', a=t5_c, b=t5_best_c, offset=t5_set)
    fb.op('JSLt', a=t5_c, b=t5_best_c, offset=t5_nx)
    fb.op('JSGte', a=t4_e, b=t5_d, offset=t5_nx)
    fb.label(t5_set)
    fb.op('Mov', dst=t5_best_c, src=t5_c)
    fb.op('Mov', dst=t5_d, src=t4_e)
    fb.op('Mov', dst=t5, src=t4_f)
    fb.label(t5_nx)
    fb.op('JAlways', offset=t4_l)
    fb.label(t4_dn)
    # a stopped racer stays blocked while any candidate still names it
    bv = b.cast(b.call('haxe.ds.ObjectMap.get', blk, fb.dyn(f)), 'ent.Faction')
    nb = _uid('arnb')
    fb.op('JNull', reg=bv, offset=nb)
    for t in (t1, t2, t3, t4, t5):
        fb.op('JEq', a=bv, b=t, offset=nb)
    b.call('haxe.ds.ObjectMap.remove', blk, fb.dyn(f))
    fb.label(nb)
    fb.op('Mov', dst=nag, src=b.call('logic.faction.SpyManager.getCurrentAgentsNb', spm))
    es, is_accel = _emit_read_self_race(fb, b, cx, f)
    plan = forecast(fb, b, cx, f, st)
    mm = plan.mm
    no_own = _uid('arno')
    own_cells, own_slots = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=own_cells, src=b.const('i32', 0))
    fb.op('Mov', dst=own_slots, src=b.const('i32', 0))
    fb.op('JNull', reg=own, offset=no_own)
    fb.op('Call2', dst=own_cells, fun=cell_fn, arg0=f, arg1=own)
    own_budget = target_budget(fb, b, cx, plan, own, own_cells)
    fb.op('Mov', dst=own_slots, src=own_budget.slots)
    fb.op('Mov', dst=has_asn, src=own_budget.paid)
    emit_need(fb, b, cx, plan, own_budget, need)
    fb.label(no_own)
    # our own pick stays while the table still names it (hysteresis: a changing ETA leader must not move the agents),
    # its credible finish ETA covers need, another rival isn't finishing sooner, and >= ASN_MIN_AGENTS are staffed (or Assassination is held)
    keep = _uid('arkeep')
    fb.op('JTrue', cond=under_asn, offset=keep)
    fb.op('JNull', reg=own, offset=keep)
    fb.op('JNotEq', a=cur, b=own, offset=keep)
    kh_bk = _uid('arkbk')
    fb.op('JTrue', cond=has_asn, offset=kh_bk)
    fb.op('JEq', a=own, b=bk_dmg_tgt, offset=keep)
    _emit_choam_nonleader_veto(fb, b, cx, f, st, own, keep)
    fb.label(kh_bk)
    _emit_asn_eta(fb, b, cx, st, own, eta)
    fb.op('JSGte', a=eta, b=b.const('f64', bks.ETA_MAX), offset=keep)
    kh_al = _uid('arkal')
    fb.op('JTrue', cond=has_asn, offset=kh_al)
    _emit_ally_nonleader_veto(fb, b, cx, f, st, own, eta, keep)
    fb.label(kh_al)
    fb.op('JSLt', a=eta, b=need, offset=keep)
    kh_ag = _uid('arkha')
    fb.op('JTrue', cond=has_asn, offset=kh_ag)
    _emit_self_ahead(fb, b, cx, es, is_accel, eta, keep, cells=own_cells, need=need)
    fb.op('JSLt', a=nag, b=b.const('i32', ASN_MIN_AGENTS), offset=keep)
    fb.label(kh_ag)
    for r_f, r_d in ((t3, sd), (t4, t4_d)):
        kh_sf = _uid('arksf')
        fb.op('JNull', reg=r_f, offset=kh_sf)
        fb.op('JEq', a=r_f, b=f, offset=kh_sf)
        fb.op('JEq', a=r_f, b=own, offset=kh_sf)
        fb.op('JEq', a=r_f, b=bk_dmg_tgt, offset=kh_sf)
        fb.op('JSLt', a=r_d, b=need, offset=keep)
        fb.label(kh_sf)
    keep_ok = _uid('arkok')
    for t in (t1, t2, t3, t4):
        fb.op('JEq', a=own, b=t, offset=keep_ok)
    fb.op('JAlways', offset=keep)
    fb.label(keep_ok)
    _stamp_val(own)
    fb.op('JAlways', offset=done)
    fb.label(keep)
    # verify all non-IFaction infiltration categories have enough slots for Assassination once before the candidate loop
    gaf = cx.fn('$HSpying.getAssignmentFromInfiltration')
    gaf_a = [a_.value for a_ in cx.code.types[gaf.type.value].definition.args]
    gaf_r = cx.code.types[gaf.type.value].definition.ret.value
    tn = fb.reg(gaf_a[1])
    fb.op('Null', dst=tn)
    asg = fb.reg(gaf_r)
    other_ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=other_ok, value=True)
    os_bad, os_end = _uid('aros'), _uid('aroe')
    for cat, req_lvl in other_requirements(fb, b, cx, f):
        fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string(cat), arg1=tn)
        fb.op('JSLt', a=b.call('logic.faction.SpyManager.getNbSlots', spm, asg),
              b=req_lvl, offset=os_bad)
    fb.op('JAlways', offset=os_end)
    fb.label(os_bad)
    fb.op('Bool', dst=other_ok, value=False)
    fb.label(os_end)
    # live assault drop/kit conflict: don't start a fresh ASN_TARGET / reroll while sdwant or KIT_WANT lacks its op
    conflict = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=conflict, value=False)
    cf_kw, cf_hit, cf_d = _uid('arck'), _uid('arch'), _uid('arcf')
    now = b.field(st, 'time')
    swv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sdwant'), fb.dyn(f))
    fb.op('JNull', reg=swv, offset=cf_kw)
    swq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=swq, src=swv)
    fb.op('Sub', dst=swq, a=now, b=swq)
    fb.op('JSGt', a=swq, b=b.const('f64', SD_WANT_T), offset=cf_kw)
    fb.op('JNull', reg=mm, offset=cf_hit)
    mission_present(fb, b, cx, mm, 'MSupplyDrop', cf_kw)
    fb.op('JAlways', offset=cf_hit)
    fb.label(cf_kw)
    # live base-kill conflict: suppress initiating a brand-new ASN_TARGET while PLAN_LEVEL >= 2, we are
    # at war with `raw_t1`, Intel < ASN_KIT_CONFLICT_INTEL, the campaign on `camp_base` actively demands
    # MDefenseSabotage (PHASE >= 1 or fresh KIT_WANT within KIT_DUE_T), and neither we nor a war partner
    # already hold MDefenseSabotage (KIT_BREACH). Idle Phase-0 campaigns never deadlock assassinations.
    bks.plan_level_below(fb, b, cx, f, 2, cf_d)
    fb.op('JNull', reg=raw_t1, offset=cf_d)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, f, raw_t1), offset=cf_d)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', f, b.const('i32', RES_INTEL)),
          b=b.const('f64', ASN_KIT_CONFLICT_INTEL), offset=cf_d)
    be = bks.camp_base(fb, b, cx, f, raw_t1, cf_d)
    cf_dem, cf_kwc = _uid('arcd'), _uid('arckw')
    phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(be))
    fb.op('JNull', reg=phv, offset=cf_kwc)
    phi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=phi, src=phv)
    fb.op('JSGte', a=phi, b=b.const('i32', 1), offset=cf_dem)
    fb.label(cf_kwc)
    kwv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KIT_WANT), fb.dyn(be))
    fb.op('JNull', reg=kwv, offset=cf_d)
    kwq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=kwq, src=kwv)
    fb.op('Sub', dst=kwq, a=now, b=kwq)
    fb.op('JSGt', a=kwq, b=b.const('f64', KIT_DUE_T), offset=cf_d)
    fb.label(cf_dem)
    fb.op('JNull', reg=mm, offset=cf_hit)
    mission_present(fb, b, cx, mm, 'MDefenseSabotage', cf_d)
    kb_fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=kb_fs, offset=cf_hit)
    kb_mp = _global_map(fb, b, cx, bks.KIT_BREACH)
    kb_q = fb.reg(cx.t('f64'))
    kb_i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kb_i, src=b.const('i32', 0))
    kb_l = _uid('arkl')
    b.loop_head(kb_l)
    fb.op('JSGte', a=kb_i, b=b.field(kb_fs, 'length'), offset=cf_hit)
    kb_f = b.cast(b.call('hl.types.ArrayObj.getDyn', kb_fs, kb_i), 'ent.Faction')
    fb.op('Incr', dst=kb_i)
    fb.op('JNull', reg=kb_f, offset=kb_l)
    fb.op('JEq', a=kb_f, b=raw_t1, offset=kb_l)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, kb_f, raw_t1), offset=kb_l)
    kb_v = b.call('haxe.ds.ObjectMap.get', kb_mp, fb.dyn(kb_f))
    fb.op('JNull', reg=kb_v, offset=kb_l)
    fb.op('SafeCast', dst=kb_q, src=kb_v)
    fb.op('Sub', dst=kb_q, a=now, b=kb_q)
    fb.op('JSLte', a=kb_q, b=b.const('f64', bks.PREP_FRESH), offset=cf_d)
    fb.op('JAlways', offset=kb_l)
    fb.label(cf_hit)
    fb.op('Bool', dst=conflict, value=True)
    fb.label(cf_d)
    sk = _uid('ars')
    # Cell-backed retention hysteresis (Match #57 P0-2b, Match #64 P1-1): when `own = ASN_TARGET[f]` is already set,
    # alive, eligible, and we already have >= 1 InfiltrationCell on `own`'s zones, keep `own` whenever
    # `need <= eta + hyst` (`ASN_KEEP_HYST_2C = 14.0` d for >= 2 cells, `ASN_KEEP_HYST = 8.0` d for 1 cell) with
    # widened cell-aware self-ahead margins (`ASN_LEAD_MARGIN_1C_D` / `ASN_LEAD_MARGIN_2C_D`) and WITHOUT dropping
    # for soft `why=7` (`conflict`) — finishing sunk-cost cells instead of churning rivals every 150-500 s.
    kh_end, kh_ag2, kh_h1 = _uid('arkhe'), _uid('arkha2'), _uid('arkh1')
    fb.op('JTrue', cond=under_asn, offset=kh_end)
    fb.op('JNull', reg=own, offset=kh_end)
    fb.op('JEq', a=own, b=f, offset=kh_end)
    fb.op('JEq', a=own, b=bv, offset=kh_end)
    kh_bk2 = _uid('arkbk2')
    fb.op('JTrue', cond=has_asn, offset=kh_bk2)
    fb.op('JEq', a=own, b=bk_dmg_tgt, offset=kh_end)
    _emit_choam_nonleader_veto(fb, b, cx, f, st, own, kh_end)
    fb.label(kh_bk2)
    fb.op('JFalse', cond=other_ok, offset=kh_end)
    own_mb = b.call('ent.Faction.get_mainBase', own)
    fb.op('JNull', reg=own_mb, offset=kh_end)
    own_mbe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=own_mbe, src=own_mb)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', own_mbe), offset=kh_end)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', own_mb), offset=kh_end)
    fb.op('JTrue', cond=has_asn, offset=kh_ag2)
    fb.op('JSLt', a=nag, b=b.const('i32', ASN_MIN_AGENTS), offset=kh_end)
    fb.label(kh_ag2)
    fb.op('JSLt', a=own_slots, b=b.const('i32', 1), offset=kh_end)
    fb.op('JSLt', a=own_cells, b=b.const('i32', 1), offset=kh_end)
    _emit_asn_eta(fb, b, cx, st, own, eta)
    fb.op('JSGte', a=eta, b=b.const('f64', bks.ETA_MAX), offset=kh_end)
    kh_sa = _uid('arksa')
    fb.op('JTrue', cond=has_asn, offset=kh_sa)
    _emit_ally_nonleader_veto(fb, b, cx, f, st, own, eta, kh_end)
    _emit_self_ahead(fb, b, cx, es, is_accel, eta, kh_end, cells=own_cells, need=need)
    fb.label(kh_sa)
    kh_hyst = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=kh_hyst, src=b.const('f64', ASN_KEEP_HYST))
    fb.op('JSLt', a=own_cells, b=b.const('i32', 2), offset=kh_h1)
    fb.op('Mov', dst=kh_hyst, src=b.const('f64', ASN_KEEP_HYST_2C))
    fb.label(kh_h1)
    eta_h = fb.reg(cx.t('f64'))
    fb.op('Add', dst=eta_h, a=eta, b=kh_hyst)
    fb.op('JSGt', a=need, b=eta_h, offset=kh_end)
    for r_f, r_d in ((t3, sd), (t4, t4_d)):
        kh_sf2 = _uid('arksf2')
        fb.op('JNull', reg=r_f, offset=kh_sf2)
        fb.op('JEq', a=r_f, b=f, offset=kh_sf2)
        fb.op('JEq', a=r_f, b=own, offset=kh_sf2)
        fb.op('JEq', a=r_f, b=bk_dmg_tgt, offset=kh_sf2)
        sd_h = fb.reg(cx.t('f64'))
        fb.op('Add', dst=sd_h, a=r_d, b=kh_hyst)
        fb.op('JSGt', a=need, b=sd_h, offset=kh_end)
        fb.label(kh_sf2)
    fb.op('Mov', dst=want, src=own)
    fb.op('JAlways', offset=sk)
    fb.label(kh_end)
    # Fresh target selection: prefer the lowest effective ETA `c_eta - min(cells, 3) * ASN_CELL_ETA_BONUS` across
    # (t1, t2, t3, t4, t5) so sunk-cost planted cells strongly favor finishing an existing target while a much
    # faster threat (> 60 d ahead) still wins (Match #57 P0-2b, Match #64 P1-1).
    best_score = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best_score, src=b.const('f64', bks.ETA_MAX))
    c_eta = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=c_eta, src=b.const('f64', bks.ETA_MAX))
    c_score = fb.reg(cx.t('f64'))
    c_bonus = fb.reg(cx.t('f64'))
    c_cells = fb.reg(cx.t('i32'))
    c_cc = fb.reg(cx.t('i32'))
    t_mbe = fb.reg(cx.t('ent.Entity'))
    c_need = fb.reg(cx.t('f64'))
    targets = (t1, t2, t3, t4, t5)
    for index, t in enumerate(targets):
        nx = _uid('arn')
        fb.op('JNull', reg=t, offset=nx)
        fb.op('JEq', a=t, b=f, offset=nx)
        for earlier in targets[:index]:
            fb.op('JEq', a=t, b=earlier, offset=nx)
        t_mb = b.call('ent.Faction.get_mainBase', t)
        fb.op('JNull', reg=t_mb, offset=nx)
        fb.op('Mov', dst=t_mbe, src=t_mb)
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', t_mbe), offset=nx)
        fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', t_mb), offset=nx)
        _emit_asn_eta(fb, b, cx, st, t, c_eta)
        fb.op('Call2', dst=c_cells, fun=cell_fn, arg0=f, arg1=t)
        fb.op('Mov', dst=c_cc, src=c_cells)
        cc_ok = _uid('arcc')
        fb.op('JSLte', a=c_cc, b=b.const('i32', 3), offset=cc_ok)
        fb.op('Mov', dst=c_cc, src=b.const('i32', 3))
        fb.label(cc_ok)
        fb.op('ToSFloat', dst=c_bonus, src=c_cc)
        fb.op('Mul', dst=c_bonus, a=c_bonus, b=b.const('f64', ASN_CELL_ETA_BONUS))
        fb.op('Sub', dst=c_score, a=c_eta, b=c_bonus)
        nw_chk = _uid('arnw')
        fb.op('JNull', reg=want, offset=nw_chk)
        fb.op('JSGte', a=c_score, b=best_score, offset=nx)
        fb.label(nw_chk)
        budget = target_budget(fb, b, cx, plan, t, c_cells)
        emit_need(fb, b, cx, plan, budget, c_need)

        def _skip_why(code, cond_emit, _t=t, _nx=nx):
            sw_h, sw_d = _uid('arswh'), _uid('arswd')
            cond_emit(sw_h)
            fb.op('JAlways', offset=sw_d)
            fb.label(sw_h)
            fb.op('JNotNull', reg=want, offset=_nx)
            fb.op('JNotNull', reg=cand, offset=_nx)
            fb.op('Mov', dst=cand, src=_t)
            fb.op('Mov', dst=eta, src=c_eta)
            fb.op('Mov', dst=need, src=c_need)
            fb.op('Mov', dst=why, src=b.const('i32', code))
            fb.op('JAlways', offset=_nx)
            fb.label(sw_d)

        _skip_why(9, lambda lbl: fb.op('JTrue', cond=under_asn, offset=lbl))
        _skip_why(4, lambda lbl, _t=t: fb.op('JEq', a=_t, b=bv, offset=lbl))
        _skip_why(8, lambda lbl, _t=t: fb.op('JEq', a=_t, b=bk_dmg_tgt, offset=lbl))
        cnv_ok = _uid('arcnv')
        fb.op('JTrue', cond=budget.paid, offset=cnv_ok)
        _skip_why(11, lambda lbl, _t=t: _emit_choam_nonleader_veto(fb, b, cx, f, st, _t, lbl))
        _skip_why(12, lambda lbl, _t=t: _emit_ally_nonleader_veto(fb, b, cx, f, st, _t, c_eta, lbl))
        fb.label(cnv_ok)
        _skip_why(1, lambda lbl: fb.op('JSGte', a=c_eta, b=b.const('f64', bks.ETA_MAX), offset=lbl))
        _skip_why(10, lambda lbl: _emit_self_ahead(fb, b, cx, es, is_accel, c_eta, lbl, cells=c_cells, need=c_need))
        _skip_why(2, lambda lbl: fb.op('JSLt', a=c_eta, b=c_need, offset=lbl))
        for r_f, r_d in ((t3, sd), (t4, t4_d)):
            sf_ok = _uid('arsf')
            fb.op('JNull', reg=r_f, offset=sf_ok)
            fb.op('JEq', a=r_f, b=f, offset=sf_ok)
            fb.op('JEq', a=r_f, b=t, offset=sf_ok)
            fb.op('JEq', a=r_f, b=bk_dmg_tgt, offset=sf_ok)
            _skip_why(6, lambda lbl, _rd=r_d: fb.op('JSLt', a=_rd, b=c_need, offset=lbl))
            fb.label(sf_ok)
        ag_ok = _uid('arag')
        fb.op('JTrue', cond=budget.paid, offset=ag_ok)
        _skip_why(3, lambda lbl: fb.op('JSLt', a=nag, b=b.const('i32', ASN_MIN_AGENTS), offset=lbl))
        fb.label(ag_ok)
        _skip_why(5, lambda lbl: fb.op('JFalse', cond=other_ok, offset=lbl))
        _skip_why(5, lambda lbl: fb.op('JSLt', a=budget.slots, b=b.const('i32', 1), offset=lbl))
        cf_skip_ok = _uid('arcfs')
        fb.op('JTrue', cond=budget.paid, offset=cf_skip_ok)
        fb.op('JSGte', a=c_cells, b=b.const('i32', 2), offset=cf_skip_ok)
        _skip_why(7, lambda lbl: fb.op('JTrue', cond=conflict, offset=lbl))
        fb.label(cf_skip_ok)
        fb.op('Mov', dst=why, src=b.const('i32', 0))
        fb.op('Mov', dst=want, src=t)
        fb.op('Mov', dst=best_score, src=c_score)
        fb.op('Mov', dst=eta, src=c_eta)
        fb.op('Mov', dst=need, src=c_need)
        fb.label(nx)
    fb.op('JNotNull', reg=want, offset=sk)
    fb.label(no_want)
    # Report the first rejected candidate's own ETA and required days once per minute.
    nl = _uid('arnl')
    fb.op('JNull', reg=cand, offset=nl)
    _throttle(fb, b, cx, 'asnskip', f, 60, nl)
    _log_ev(fb, b, cx, helpers, 'asnskip', [('f', fb.get(f, 'kind')), ('to', fb.get(cand, 'kind')), ('why', fb.dyn(why)),
                                            ('eta', eta), ('need', need), ('ag', fb.dyn(nag)),
                                            ('intel', b.call('ent.Faction.getResource', f, b.const('i32', RES_INTEL)))])
    fb.label(nl)
    # no racer to take: drop the target this rule took (an own pick that ended up not a racer, before its start)
    nw_van = _uid('arnv')
    fb.op('JNull', reg=own, offset=nw_van)
    b.call('haxe.ds.ObjectMap.remove', asn, fb.dyn(f))
    fb.op('JNotEq', a=cur, b=own, offset=nw_van)
    nul = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=nul)
    fb.op('SetField', obj=sp, field=cx.field(fb.regs[sp], 'assassinationTarget'), src=nul)
    _clear_val()
    fb.op('JAlways', offset=done)
    fb.label(nw_van)
    nw_st, nw_clr = _uid('arnst'), _uid('arncl')
    fb.op('JNull', reg=cur, offset=nw_st)
    jump_if_paid(fb, b, b.call('ent.Faction.get_missionManager', f), cur, 'Assassination', nw_st)
    fb.op('JEq', a=cur, b=bk_dmg_tgt, offset=nw_clr)
    _emit_choam_nonleader_veto(fb, b, cx, f, st, cur, nw_clr)
    nw_eta = fb.reg(cx.t('f64'))
    _emit_asn_eta(fb, b, cx, st, cur, nw_eta)
    _emit_ally_nonleader_veto(fb, b, cx, f, st, cur, nw_eta, nw_clr)
    fb.op('JAlways', offset=nw_st)
    fb.label(nw_clr)
    nul2 = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=nul2)
    fb.op('SetField', obj=sp, field=cx.field(fb.regs[sp], 'assassinationTarget'), src=nul2)
    _clear_val()
    fb.op('JAlways', offset=done)
    fb.label(nw_st)
    nw_ua = _uid('arnua')
    fb.op('JFalse', cond=under_asn, offset=nw_ua)
    _clear_val()
    fb.op('JAlways', offset=done)
    fb.label(nw_ua)
    _stamp_val(cur)  # vanilla Statecraft AI's own target (if non-null) was just validated this tick; clears if null
    fb.op('JAlways', offset=done)
    fb.label(sk)
    _stamp_val(want)
    sk_ad = _uid('arskad')
    fb.op('JEq', a=own, b=want, offset=sk_ad)
    b.call('haxe.ds.ObjectMap.set', asn, fb.dyn(f), fb.dyn(want))
    fb.label(sk_ad)
    fb.op('JEq', a=cur, b=want, offset=done)
    fb.op('SetField', obj=sp, field=cx.field(fb.regs[sp], 'assassinationTarget'), src=want)
    fb.op('Mov', dst=race, src=b.const('i32', 1))
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=cx.fn('logic.ai.Spying.rerollAgentAssignments').findex.value, arg0=sp)  # as vanilla does on a pick
