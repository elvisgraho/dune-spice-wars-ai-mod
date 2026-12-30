"""Unified Resource Reserve Ledger (Arch Step 3): single source of truth for Solari, Influence, Authority, and Intel.

Every ledger is emitted once per bytecode image via `cx.emit_once` as a trap-guarded, null-safe, FoW-safe HashLink
helper function so callers pay only a single `Call1`/`Call2` instead of duplicating inline reserve logic and frame
registers.

1. **Solari (`aimod_sol_reserve` / `aimod_sol_free`)**:
   - Deduplicates vanilla `ResourceManager` `sres` against `reserve.held(fac, 'Solari')` (`rvc`):
     `dedup = sres_total + max(0, rvc_held - sres_bldg)` where `sres_bldg` sums `ERRBuilding` /
     `ERRStructureBuilding` Solari reservations (using the engine's exact `qty * count * ramp` formula).
     Waiting `Main_*` / `SpacingGuildBranch` buildings are never double-subtracted while `DeployMainBase`
     (`ERRAbility`, 3000 Solari), `ERRManual`, `ERRUnit`, and `ERROrder` holds are always preserved in full.
   - Explicit bitmask flags let each spender tier compose exactly the reserves it must respect:
     `SOL_DEDUP_BUILD`, `SOL_KIT` (`bckrs` + `KIT_SOL_PAD`), `SOL_CELL` (`CELL_SEARCH_BUF`), `SOL_ASN` (active
     ready assassination launch Solari).

2. **Influence (`aimod_inf_reserve` / `aimod_inf_avail`)**:
   - Canonical combination of `CN_RESERVE`, `WAR_RESERVE`, and `BREAK_RESERVE`: when both effective `CN_RESERVE > 0`
     and `WAR_RESERVE > 0` (and `inf_cap > 0`), combines them additively as `min(cn_eff + war, 0.85 * inf_cap)` before
     taking `max(..., BREAK_RESERVE)`.
   - Optional flags: `INF_CREDIT` (credit `income_to_council` against `CN_RESERVE`), `INF_CYCLE_CREDIT` (credit one
     cycle's income during open council when `obj == 'none'`), `INF_PANNEX` (`+ PANNEX_INF` for Atreides ONLY),
     `INF_WAR_FLOOR` (`max(..., TG_INF_WAR_FLOOR)` when `PLAN_LEVEL >= 1` or at war), `INF_WAR_ACTIVE` (gate
     `WAR_RESERVE` on active `PLAN_LEVEL >= 1` + `V_TGT`).

3. **Authority (`aimod_auth_avail`)**:
   - Spendable Authority after vanilla priority holds (`AUTH_PRIO3` or `AUTH_PRIO1`), uncovered `DEPLOY_AU_FOLLOW`
     (`AUTH_DBRES` when `dbres` is active), and optional fresh `max(denial_need, chain_need)` (`AUTH_DENIAL`) for
     non-denial / non-foothold spenders.

4. **Intel (`aimod_intel_reserve` / `aimod_intel_avail`)**:
   - Canonical Intel reserve covering `KIT_KEEP` (`bckk`), Atreides `CF_INTEL` (500 when `MCeaseFire` is not
     started/held), and active assassination Intel (active `isAssassinating()` recruit/floor reserve OR idle
     `ASN_TARGET` unpaid `target_budget.intel`)."""
from rules.common import (
    B, BREAK_RESERVE, CN_CYCLE_DAYS, CN_DAY_S, CN_RESERVE, FB, PANNEX_INF, RES_AUTHORITY, RES_INFLUENCE, RES_INTEL,
    RES_SOLARI, WAR_RESERVE, _global_map, _map_val, _ratio, _state, _uid, game_rows,
)
from rules import bkstate as bks, reserve

# ---- Canonical reserve constants (re-exported by legacy modules for compatibility)
KIT_SOL_MAP = 'bckrs'      # faction -> Solari quote reserved for MDefenseSabotage (posted by opsbrain/buying.py)
KIT_SOL_T_MAP = 'bckrt'    # faction -> State.time when KIT_SOL_MAP was posted
KIT_SOL_W_MAP = 'bckrw'    # faction -> State.time when Phase-1 kitwait is actively waiting on MDefenseSabotage
KIT_SOL_TGT_MAP = 'bckrf'  # faction -> target ent.Faction bound to KIT_SOL_MAP (invalidates on target change/peace/death)
KIT_SOL_TTL = 60           # s: freshness TTL for KIT_SOL_* posts
KIT_SOL_PAD = 20           # Solari buffer above MDefenseSabotage quote (500 + 20 = 520)

CELL_SEARCH_SOL = 200.0    # Solari cost of CellSearch (data.effective.cdb)
CELL_SEARCH_BUF = 220.0    # Solari floor (200 + 20 buffer) reserved for CellSearch during a detected assassination

CN_WAR_CAP_SHARE = 0.85    # cap share ceiling when combining CN_RESERVE + WAR_RESERVE
TG_INF_WAR_FLOOR = 100.0   # wartime Influence floor layered on top of canonical reserve in tradegoods

CF_INTEL = next(q['qty'] for r in game_rows('mission') if r['id'] == 'MCeaseFire' for q in r['cost']
                if q['res'] == 'Intel')
ASN_ACTIVE_INTEL = 150.0     # Intel floor while an active assassination is detected or has <= 2 cells
ASN_SOL_INTEL_READY = 0.75   # protect ASN launch Solari only once Intel >= 75% of launch Intel quote

# ---- Solari flag bits
SOL_DEDUP_BUILD = 1        # deduplicated vanilla sres + reserve.held('Solari') (always keeps DeployMainBase full)
SOL_KIT = 2                # validated MDefenseSabotage kit Solari (bckrs + KIT_SOL_PAD)
SOL_CELL = 4               # CellSearch buffer (220) when assassination detected & CellSearch not present
SOL_ASN = 8                # active ASN_TARGET launch Solari when cell planted, staffing ready & Intel >= 75% quote

SOL_CARRY_TIER = SOL_DEDUP_BUILD | SOL_KIT | SOL_CELL
SOL_ASN_BUY = SOL_DEDUP_BUILD | SOL_KIT | SOL_CELL
SOL_DISCRETIONARY = SOL_DEDUP_BUILD | SOL_KIT | SOL_CELL | SOL_ASN

# ---- Influence mode bits
INF_OBJ = 1                # include CN_RESERVE (additive with WAR_RESERVE up to 0.85 * cap)
INF_WAR = 2                # include WAR_RESERVE
INF_BREAK = 4              # include BREAK_RESERVE (outer max)
INF_CREDIT = 8             # credit income_to_council against CN_RESERVE
INF_PANNEX = 16            # add PANNEX_INF (50) for Atreides ONLY
INF_WAR_FLOOR = 32         # enforce max(..., TG_INF_WAR_FLOOR) when PLAN_LEVEL >= 1 or at war
INF_WAR_ACTIVE = 64        # count WAR_RESERVE only when PLAN_LEVEL >= 1 and V_TGT != null
INF_CYCLE_CREDIT = 128     # credit one council cycle's positive net Influence against CN_RESERVE (open-council obj=='none')

INF_STD = INF_OBJ | INF_WAR | INF_BREAK
INF_CHESTS = INF_WAR | INF_BREAK
INF_SURPLUS = INF_OBJ | INF_CREDIT | INF_WAR | INF_BREAK | INF_PANNEX
INF_TRADE_GIVE = INF_STD | INF_WAR_FLOOR

# ---- Authority flag bits
AUTH_PRIO3 = 1             # deduct vanilla ResourceManager.getReservedResources('Authority', 3)
AUTH_PRIO1 = 2             # deduct vanilla ResourceManager.getReservedResources('Authority', 1)
AUTH_DBRES = 4             # deduct uncovered DEPLOY_AU_FOLLOW (230) when dbres is active
AUTH_DENIAL = 8            # deduct fresh max(denial_need, chain_need)

AUTH_ANNEX = AUTH_PRIO3 | AUTH_DBRES
AUTH_NON_DENIAL_ANNEX = AUTH_PRIO3 | AUTH_DBRES | AUTH_DENIAL
AUTH_NON_DENIAL_LIB = AUTH_PRIO1 | AUTH_DBRES | AUTH_DENIAL

_LM = 'logic.state.LandsraadManager.'


def clear_kit_reserve(fb, b, cx, fac):
    """Invalidate `fac`'s MDefenseSabotage Solari reserve posts (`bckrs`, `bckrt`, `bckrw`, `bckrf`)."""
    fk = fb.dyn(fac)
    for name in (KIT_SOL_MAP, KIT_SOL_T_MAP, KIT_SOL_W_MAP, KIT_SOL_TGT_MAP):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, name), fk)


def emit_kit_reserve(fb, b, cx, fac, now, dst_f64, *, pad=KIT_SOL_PAD, missing=None, state=None):
    """Load `fac`'s fresh, valid MDefenseSabotage Solari reserve (`bckrs` + `pad`, within `KIT_SOL_TTL` of `bckrt`)
    into f64 register `dst_f64` (always initialized to 0.0), invalidating stale or obsolete entries."""
    from rules.opsbrain.designate import land_level
    from rules.opsbrain.missions import mission_present
    f64 = cx.t('f64')
    zero = b.const('f64', 0)
    u = _uid('kr')
    miss = missing if missing is not None else u + 'end'
    inv = u + 'inv'
    fb.op('Mov', dst=dst_f64, src=zero)
    fk = fb.dyn(fac)
    krsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, KIT_SOL_MAP), fk)
    fb.op('JNull', reg=krsv, offset=miss)
    krtv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, KIT_SOL_T_MAP), fk)
    fb.op('JNull', reg=krtv, offset=inv)
    kage, kval = fb.reg(f64), fb.reg(f64)
    fb.op('SafeCast', dst=kage, src=krtv)
    fb.op('Sub', dst=kage, a=now, b=kage)
    fb.op('JSLt', a=kage, b=zero, offset=inv)
    fb.op('JSGt', a=kage, b=b.const('f64', KIT_SOL_TTL), offset=inv)
    fb.op('SafeCast', dst=kval, src=krsv)
    fb.op('JSLte', a=kval, b=zero, offset=inv)
    kmm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=kmm, offset=u + 'll')
    mission_present(fb, b, cx, kmm, 'MDefenseSabotage', inv)
    fb.label(u + 'll')
    fb.op('JSLt', a=land_level(fb, b, cx, fac), b=b.const('i32', 1), offset=inv)
    ktv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, KIT_SOL_TGT_MAP), fk)
    fb.op('JNull', reg=ktv, offset=u + 'ok')
    ktf = b.as_a(ktv, 'ent.Faction', inv)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', ktf), offset=inv)
    kvt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fk)
    fb.op('JNull', reg=kvt, offset=u + 'pc')
    fb.op('JNotEq', a=b.as_a(kvt, 'ent.Faction', u + 'pc'), b=ktf, offset=inv)
    fb.label(u + 'pc')
    if state is not None:
        fb.op('JTrue', cond=b.call('logic.state.State.areAtPeace', state, fac, ktf), offset=inv)
    fb.label(u + 'ok')
    if pad:
        fb.op('Add', dst=dst_f64, a=kval, b=b.const('f64', float(pad)))
    else:
        fb.op('Mov', dst=dst_f64, src=kval)
    fb.op('JAlways', offset=u + 'end')
    fb.label(inv)
    clear_kit_reserve(fb, b, cx, fac)
    if missing is not None:
        fb.op('JAlways', offset=miss)
    fb.label(u + 'end')


def _bit_skip(fb, b, cx, flags_r, mask, skip_lbl):
    tmp = fb.reg(cx.t('i32'))
    fb.op('And', dst=tmp, a=flags_r, b=b.const('i32', mask))
    fb.op('JEq', a=tmp, b=b.const('i32', 0), offset=skip_lbl)


# ==============================================================================
# 1. SOLARI LEDGER
# ==============================================================================

def build_hl_sol_reserve(cx):
    """aimod_sol_reserve(fac: ent.Faction, flags: i32) -> f64: canonical Solari reserve for `fac` under `flags`."""
    from rules.opsbrain.asnbudget import setup as asn_setup, target_budget
    from rules.opsbrain.asnrace import _get_cell_count_fn
    from rules.opsbrain.missions import mission_present
    from rules.opsbrain.slots import _assassination
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction'), i32], f64)
    b = B(fb)
    zi = b.const('i32', 0)
    zero, one = b.const('f64', 0), b.const('f64', 1)
    total = fb.reg(f64)
    fb.op('Mov', dst=total, src=zero)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    st = _state(fb, b, cx)
    now = fb.reg(f64)
    fb.op('Mov', dst=now, src=zero)
    fb.op('JNull', reg=st, offset='no_st')
    fb.op('Mov', dst=now, src=b.field(st, 'time'))
    fb.label('no_st')

    # ---- Bit 1: Deduplicated vanilla sres + reserve.held('Solari')
    _bit_skip(fb, b, cx, 1, SOL_DEDUP_BUILD, 'sk_dedup')
    sres_tot, sres_bldg, rvc_held, extra_h = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=sres_tot, src=zero)
    fb.op('Mov', dst=sres_bldg, src=zero)
    ctl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctl, offset='dd_rvc')
    rm = b.field(ctl, 'resourceManager')
    fb.op('JNull', reg=rm, offset='dd_rvc')
    sol_s = fb.string('Solari')
    fb.op('Mov', dst=sres_tot, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, sol_s, b.const('i32', -1)))
    fb.op('JSGte', a=sres_tot, b=zero, offset='dd_spos')
    fb.op('Mov', dst=sres_tot, src=zero)
    fb.label('dd_spos')
    fb.op('JSLte', a=sres_tot, b=zero, offset='dd_rvc')
    arr = b.field(rm, 'newReservedResources')
    fb.op('JNull', reg=arr, offset='dd_rvc')
    alen = b.field(arr, 'length')
    err_t = cx.t('logic.ai.EReservedResourceSource')
    cons = [c_.name.resolve(cx.code) for c_ in cx.code.types[err_t].definition.constructs]
    err_b_idx = cons.index('ERRBuilding')
    err_sb_idx = cons.index('ERRStructureBuilding')
    idx, prio, cnt, eidx = (fb.reg(i32) for _ in range(4))
    fb.op('Mov', dst=idx, src=zi)
    src_e = fb.reg(err_t)
    res_s = fb.reg(cx.t('String'))
    tmr_d = fb.reg(cx.t('dyn'))
    qty, eff, cnt_f, req_t, tmr_f, ramp = (fb.reg(f64) for _ in range(6))
    b.loop_head('dd_lp')
    fb.op('JSGte', a=idx, b=alen, offset='dd_lpd')
    it = b.call('hl.types.ArrayObj.getDyn', arr, idx)
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=it, offset='dd_lp')
    fb.op('DynGet', dst=res_s, obj=it, field=cx.s('res'))
    fb.op('JNull', reg=res_s, offset='dd_lp')
    fb.op('JNotEq', a=b.call('String.__compare', res_s, fb.dyn(sol_s)), b=zi, offset='dd_lp')
    fb.op('DynGet', dst=prio, obj=it, field=cx.s('priority'))
    fb.op('JSLt', a=prio, b=zi, offset='dd_lp')
    fb.op('DynGet', dst=src_e, obj=it, field=cx.s('src'))
    fb.op('JNull', reg=src_e, offset='dd_lp')
    fb.op('EnumIndex', dst=eidx, value=src_e)
    fb.op('JEq', a=eidx, b=b.const('i32', err_b_idx), offset='dd_hit')
    fb.op('JNotEq', a=eidx, b=b.const('i32', err_sb_idx), offset='dd_lp')
    fb.label('dd_hit')
    fb.op('DynGet', dst=qty, obj=it, field=cx.s('qty'))
    fb.op('DynGet', dst=cnt, obj=it, field=cx.s('count'))
    fb.op('ToSFloat', dst=cnt_f, src=cnt)
    fb.op('Mul', dst=eff, a=qty, b=cnt_f)
    fb.op('JSLte', a=eff, b=zero, offset='dd_lp')
    fb.op('DynGet', dst=tmr_d, obj=it, field=cx.s('timer'))
    fb.op('JNull', reg=tmr_d, offset='dd_add')
    fb.op('SafeCast', dst=tmr_f, src=tmr_d)
    fb.op('JSLte', a=tmr_f, b=zero, offset='dd_add')
    fb.op('DynGet', dst=req_t, obj=it, field=cx.s('requestTime'))
    fb.op('Sub', dst=ramp, a=now, b=req_t)
    fb.op('SDiv', dst=ramp, a=ramp, b=tmr_f)
    fb.op('JSGte', a=ramp, b=zero, offset='dd_r0')
    fb.op('Mov', dst=ramp, src=zero)
    fb.label('dd_r0')
    fb.op('JSLte', a=ramp, b=one, offset='dd_r1')
    fb.op('Mov', dst=ramp, src=one)
    fb.label('dd_r1')
    fb.op('Mul', dst=eff, a=eff, b=ramp)
    fb.label('dd_add')
    fb.op('Add', dst=sres_bldg, a=sres_bldg, b=eff)
    fb.op('JAlways', offset='dd_lp')
    fb.label('dd_lpd')
    fb.op('JSLte', a=sres_bldg, b=sres_tot, offset='dd_rvc')
    fb.op('Mov', dst=sres_bldg, src=sres_tot)
    fb.label('dd_rvc')
    reserve.held(fb, b, cx, 0, 'Solari', rvc_held)
    fb.op('JSGte', a=rvc_held, b=zero, offset='dd_hpos')
    fb.op('Mov', dst=rvc_held, src=zero)
    fb.label('dd_hpos')
    fb.op('Add', dst=total, a=total, b=sres_tot)
    fb.op('Sub', dst=extra_h, a=rvc_held, b=sres_bldg)
    fb.op('JSLte', a=extra_h, b=zero, offset='sk_dedup')
    fb.op('Add', dst=total, a=total, b=extra_h)
    fb.label('sk_dedup')

    # ---- Bit 2: Kit Solari reserve (bckrs + KIT_SOL_PAD)
    _bit_skip(fb, b, cx, 1, SOL_KIT, 'sk_kit')
    kit_r = fb.reg(f64)
    emit_kit_reserve(fb, b, cx, 0, now, kit_r, pad=KIT_SOL_PAD, state=st)
    fb.op('Add', dst=total, a=total, b=kit_r)
    fb.label('sk_kit')

    # ---- Bit 4: CellSearch Solari buffer (220) during detected assassination without CellSearch present
    _bit_skip(fb, b, cx, 1, SOL_CELL, 'sk_cell')
    _assassination(fb, b, 0, 'sk_cell')
    cmm = b.call('ent.Faction.get_missionManager', 0)
    fb.op('JNull', reg=cmm, offset='sk_cell')
    mission_present(fb, b, cx, cmm, 'CellSearch', 'sk_cell')
    fb.op('Add', dst=total, a=total, b=b.const('f64', CELL_SEARCH_BUF))
    fb.label('sk_cell')

    # ---- Bit 8: Ready assassination launch Solari reserve (ASN_TARGET, !isAssassinating, cell >= 1, slots >= staff, Intel >= 75% launch_i)
    _bit_skip(fb, b, cx, 1, SOL_ASN, 'sk_asn')
    aspm = b.call('ent.Faction.get_spyManager', 0)
    fb.op('JNull', reg=aspm, offset='sk_asn')
    fb.op('JTrue', cond=b.call('logic.faction.SpyManager.isAssassinating', aspm), offset='sk_asn')
    atgt = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(0)), 'ent.Faction')
    fb.op('JNull', reg=atgt, offset='sk_asn')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', atgt), offset='sk_asn')
    aplan = asn_setup(fb, b, cx, 0)
    fb.op('JNull', reg=aplan.mm, offset='sk_asn')
    fb.op('JNull', reg=aplan.spm, offset='sk_asn')
    acells = fb.reg(i32)
    fb.op('Call2', dst=acells, fun=_get_cell_count_fn(cx, cx._emitted_ids), arg0=0, arg1=atgt)
    fb.op('JSLt', a=acells, b=b.const('i32', 1), offset='sk_asn')
    abud = target_budget(fb, b, cx, aplan, atgt, acells)
    fb.op('JTrue', cond=abud.paid, offset='sk_asn')
    fb.op('JSLt', a=abud.slots, b=aplan.staff, offset='sk_asn')
    fb.op('JSLte', a=abud.solari, b=zero, offset='sk_asn')
    aint_req = fb.reg(f64)
    fb.op('Mul', dst=aint_req, a=abud.intel, b=_ratio(fb, b, ASN_SOL_INTEL_READY))
    fb.op('JSLt', a=b.call('ent.Faction.getResource', 0, b.const('i32', RES_INTEL)), b=aint_req, offset='sk_asn')
    fb.op('Add', dst=total, a=total, b=abud.solari)
    fb.label('sk_asn')

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=total)
    return fb.build()


def build_hl_sol_free(cx):
    """aimod_sol_free(fac: ent.Faction, flags: i32) -> f64: max(0.0, Solari stock - aimod_sol_reserve(fac, flags))."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction'), i32], f64)
    b = B(fb)
    zero = b.const('f64', 0)
    free, rsv = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=free, src=zero)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('Call2', dst=rsv, fun=cx.emit_once('hl_sol_reserve', build_hl_sol_reserve), arg0=0, arg1=1)
    fb.op('Sub', dst=free, a=b.call('ent.Faction.getResource', 0, b.const('i32', RES_SOLARI)), b=rsv)
    fb.op('JSGte', a=free, b=zero, offset='end')
    fb.op('Mov', dst=free, src=zero)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=free)
    return fb.build()


def emit_solari_reserved(fb, b, cx, fac, flags=SOL_DISCRETIONARY, dst=None):
    """f64 register = canonical Solari reserve for `fac` under bitmask `flags` (int literal or i32 reg)."""
    out = fb.reg(cx.t('f64')) if dst is None else dst
    fl = b.const('i32', flags) if isinstance(flags, int) else flags
    fb.op('Call2', dst=out, fun=cx.emit_once('hl_sol_reserve', build_hl_sol_reserve), arg0=fac, arg1=fl)
    return out


def emit_solari_free(fb, b, cx, fac, flags=SOL_DISCRETIONARY, dst=None):
    """f64 register = max(0.0, Solari stock - canonical reserve) for `fac` under bitmask `flags`."""
    out = fb.reg(cx.t('f64')) if dst is None else dst
    fl = b.const('i32', flags) if isinstance(flags, int) else flags
    fb.op('Call2', dst=out, fun=cx.emit_once('hl_sol_free', build_hl_sol_free), arg0=fac, arg1=fl)
    return out


# ==============================================================================
# 2. INFLUENCE LEDGER
# ==============================================================================

def build_hl_inf_reserve(cx):
    """aimod_inf_reserve(fac: ent.Faction, mode: i32) -> f64: canonical Influence reserve for `fac` under `mode`."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction'), i32], f64)
    b = B(fb)
    zi = b.const('i32', 0)
    zero = b.const('f64', 0)
    res, cn, war, brk, icm, cap = (fb.reg(f64) for _ in range(6))
    for r_ in (res, cn, war, brk, icm):
        fb.op('Mov', dst=r_, src=zero)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    st = _state(fb, b, cx)

    # ---- CN_RESERVE (optionally credited by income_to_council or one full cycle's income)
    _bit_skip(fb, b, cx, 1, INF_OBJ, 'sk_cn')
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_RESERVE), 0, 'sk_cn', dst=cn)
    fb.op('JSLte', a=cn, b=zero, offset='cn_z')
    _bit_skip(fb, b, cx, 1, INF_CREDIT, 'cn_cyc')
    fb.op('JNull', reg=st, offset='cn_cyc')
    lm = b.field(st, 'landsraad')
    fb.op('JNull', reg=lm, offset='cn_cyc')
    fb.op('JTrue', cond=b.call(_LM + 'isInCouncil', lm), offset='cn_cyc')
    net_i = b.call('ent.Faction.getCachedResNetProd', 0, b.const('i32', RES_INFLUENCE))
    fb.op('JSLte', a=net_i, b=zero, offset='cn_cyc')
    fb.op('SDiv', dst=icm, a=b.call(_LM + 'getRemainingStateTime', lm), b=b.const('f64', CN_DAY_S))
    fb.op('Mul', dst=icm, a=net_i, b=icm)
    fb.op('Sub', dst=cn, a=cn, b=icm)
    fb.label('cn_cyc')
    _bit_skip(fb, b, cx, 1, INF_CYCLE_CREDIT, 'cn_pos')
    net_c = b.call('ent.Faction.getCachedResNetProd', 0, b.const('i32', RES_INFLUENCE))
    fb.op('JSLte', a=net_c, b=zero, offset='cn_pos')
    fb.op('Mul', dst=icm, a=net_c, b=b.const('f64', CN_CYCLE_DAYS))
    fb.op('Sub', dst=cn, a=cn, b=icm)
    fb.label('cn_pos')
    fb.op('JSGte', a=cn, b=zero, offset='sk_cn')
    fb.label('cn_z')
    fb.op('Mov', dst=cn, src=zero)
    fb.label('sk_cn')

    # ---- WAR_RESERVE (optionally gated on active PLAN_LEVEL >= 1 and V_TGT != null)
    _bit_skip(fb, b, cx, 1, INF_WAR, 'sk_war')
    _bit_skip(fb, b, cx, 1, INF_WAR_ACTIVE, 'war_rd')
    bks.plan_level_below(fb, b, cx, 0, 1, 'sk_war')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(0)), offset='sk_war')
    fb.label('war_rd')
    _map_val(fb, b, cx, _global_map(fb, b, cx, WAR_RESERVE), 0, 'sk_war', dst=war)
    fb.op('JSGte', a=war, b=zero, offset='sk_war')
    fb.op('Mov', dst=war, src=zero)
    fb.label('sk_war')

    # ---- Combine cn and war: additive min(cn + war, 0.85 * cap) when both > 0 and cap > 0, else max(cn, war)
    fb.op('Mov', dst=res, src=cn)
    fb.op('JSLte', a=war, b=zero, offset='comb_dn')
    fb.op('JSLte', a=cn, b=zero, offset='comb_max')
    mxi = b.call('ent.Faction.getMaxResStock', 0, fb.string('Influence'))
    fb.op('JNull', reg=mxi, offset='comb_max')
    fb.op('SafeCast', dst=cap, src=mxi)
    fb.op('JSLte', a=cap, b=zero, offset='comb_max')
    fb.op('Mul', dst=cap, a=cap, b=_ratio(fb, b, CN_WAR_CAP_SHARE))
    fb.op('Add', dst=res, a=cn, b=war)
    fb.op('JSLte', a=res, b=cap, offset='comb_dn')
    fb.op('Mov', dst=res, src=cap)
    fb.op('JAlways', offset='comb_dn')
    fb.label('comb_max')
    fb.op('JSLte', a=war, b=res, offset='comb_dn')
    fb.op('Mov', dst=res, src=war)
    fb.label('comb_dn')

    # ---- BREAK_RESERVE (outer max)
    _bit_skip(fb, b, cx, 1, INF_BREAK, 'sk_brk')
    _map_val(fb, b, cx, _global_map(fb, b, cx, BREAK_RESERVE), 0, 'sk_brk', dst=brk)
    fb.op('JSLte', a=brk, b=res, offset='sk_brk')
    fb.op('Mov', dst=res, src=brk)
    fb.label('sk_brk')

    # ---- Atreides-only PANNEX_INF (50)
    _bit_skip(fb, b, cx, 1, INF_PANNEX, 'sk_pa')
    fk = fb.get(0, 'kind')
    fb.op('JNull', reg=fk, offset='sk_pa')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fk, 'String'), fb.dyn(fb.string('Atreides'))), b=zi, offset='sk_pa')
    fb.op('Add', dst=res, a=res, b=b.const('f64', PANNEX_INF))
    fb.label('sk_pa')

    # ---- Wartime Influence floor (TG_INF_WAR_FLOOR = 100 when PLAN_LEVEL >= 1 or at war with any living faction)
    _bit_skip(fb, b, cx, 1, INF_WAR_FLOOR, 'sk_wfl')
    bks.plan_level_below(fb, b, cx, 0, 1, 'wfl_chk')
    fb.op('JAlways', offset='wfl_set')
    fb.label('wfl_chk')
    fb.op('JNull', reg=st, offset='sk_wfl')
    wfs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=wfs, offset='sk_wfl')
    wi = fb.reg(i32)
    wx = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=wi, src=zi)
    b.loop_head('wfl_lp')
    fb.op('JSGte', a=wi, b=b.field(wfs, 'length'), offset='sk_wfl')
    fb.op('Mov', dst=wx, src=b.cast(b.call('hl.types.ArrayObj.getDyn', wfs, wi), 'ent.Faction'))
    fb.op('Incr', dst=wi)
    fb.op('JNull', reg=wx, offset='wfl_lp')
    fb.op('JEq', a=wx, b=0, offset='wfl_lp')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', wx), offset='wfl_lp')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, 0, wx), offset='wfl_set')
    fb.op('JAlways', offset='wfl_lp')
    fb.label('wfl_set')
    fb.op('JSGte', a=res, b=b.const('f64', TG_INF_WAR_FLOOR), offset='sk_wfl')
    fb.op('Mov', dst=res, src=b.const('f64', TG_INF_WAR_FLOOR))
    fb.label('sk_wfl')

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_hl_inf_avail(cx):
    """aimod_inf_avail(fac: ent.Faction, mode: i32) -> f64: max(0.0, Influence stock - aimod_inf_reserve(fac, mode))."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction'), i32], f64)
    b = B(fb)
    zero = b.const('f64', 0)
    avail, rsv = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=avail, src=zero)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('Call2', dst=rsv, fun=cx.emit_once('hl_inf_reserve', build_hl_inf_reserve), arg0=0, arg1=1)
    fb.op('Sub', dst=avail, a=b.call('ent.Faction.getResource', 0, b.const('i32', RES_INFLUENCE)), b=rsv)
    fb.op('JSGte', a=avail, b=zero, offset='end')
    fb.op('Mov', dst=avail, src=zero)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=avail)
    return fb.build()


def emit_inf_reserve(fb, b, cx, fac, dst=None, mode=INF_STD):
    """f64 register = canonical Influence reserve for `fac` under `mode` (int literal or i32 reg)."""
    out = fb.reg(cx.t('f64')) if dst is None else dst
    md = b.const('i32', mode) if isinstance(mode, int) else mode
    fb.op('Call2', dst=out, fun=cx.emit_once('hl_inf_reserve', build_hl_inf_reserve), arg0=fac, arg1=md)
    return out


def emit_inf_avail(fb, b, cx, fac, dst=None, mode=INF_STD):
    """f64 register = max(0.0, Influence stock - canonical reserve) for `fac` under `mode`."""
    out = fb.reg(cx.t('f64')) if dst is None else dst
    md = b.const('i32', mode) if isinstance(mode, int) else mode
    fb.op('Call2', dst=out, fun=cx.emit_once('hl_inf_avail', build_hl_inf_avail), arg0=fac, arg1=md)
    return out


# ==============================================================================
# 3. AUTHORITY LEDGER
# ==============================================================================

def build_hl_auth_avail(cx):
    """aimod_auth_avail(fac: ent.Faction, flags: i32) -> f64: spendable Authority after selected holds."""
    from rules.deploybase import DEPLOY_AU_FOLLOW, DEPLOY_RES_MAP
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction'), i32], f64)
    b = B(fb)
    zero = b.const('f64', 0)
    avail, rv, dn, cn = (fb.reg(f64) for _ in range(4))
    for r_ in (avail, rv, dn, cn):
        fb.op('Mov', dst=r_, src=zero)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('Mov', dst=avail, src=b.call('ent.Faction.getResource', 0, b.const('i32', RES_AUTHORITY)))

    # ---- Vanilla ResourceManager priority hold (prio 1 for Liberate, prio 3 for Annex)
    ctl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctl, offset='nr')
    rm = b.field(ctl, 'resourceManager')
    fb.op('JNull', reg=rm, offset='nr')
    prio = fb.reg(i32)
    fb.op('Mov', dst=prio, src=b.const('i32', -1))
    _bit_skip(fb, b, cx, 1, AUTH_PRIO1, 'chk_p3')
    fb.op('Mov', dst=prio, src=b.const('i32', 1))
    fb.op('JAlways', offset='do_rv')
    fb.label('chk_p3')
    _bit_skip(fb, b, cx, 1, AUTH_PRIO3, 'nr')
    fb.op('Mov', dst=prio, src=b.const('i32', 3))
    fb.label('do_rv')
    fb.op('Mov', dst=rv, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, fb.string('Authority'), prio))
    fb.op('JSLte', a=rv, b=zero, offset='nr')
    fb.op('Sub', dst=avail, a=avail, b=rv)
    fb.label('nr')

    # ---- Uncovered DeployMainBase follow-up hold (DEPLOY_AU_FOLLOW = 230) when dbres is active
    _bit_skip(fb, b, cx, 1, AUTH_DBRES, 'nd')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, DEPLOY_RES_MAP), fb.dyn(0)), offset='nd')
    dep_au = b.const('f64', DEPLOY_AU_FOLLOW)
    fb.op('JSGte', a=rv, b=dep_au, offset='nd')
    rem_dep = fb.reg(f64)
    fb.op('Mov', dst=rem_dep, src=dep_au)
    fb.op('JSLte', a=rv, b=zero, offset='dr')
    fb.op('Sub', dst=rem_dep, a=dep_au, b=rv)
    fb.label('dr')
    fb.op('Sub', dst=avail, a=avail, b=rem_dep)
    fb.label('nd')

    # ---- Active base-kill denial / chain Authority hold (max(denial_need, chain_need) within DEN_FRESH)
    _bit_skip(fb, b, cx, 1, AUTH_DENIAL, 'end')
    dn_r = bks.denial_need(fb, b, cx, 0, 'dn_sk')
    fb.op('JSLte', a=dn_r, b=zero, offset='dn_sk')
    fb.op('Mov', dst=dn, src=dn_r)
    fb.label('dn_sk')
    cn_r = bks.chain_need(fb, b, cx, 0, 'cn_sk')
    fb.op('JSLte', a=cn_r, b=dn, offset='cn_sk')
    fb.op('Mov', dst=dn, src=cn_r)
    fb.label('cn_sk')
    fb.op('JSLte', a=dn, b=zero, offset='end')
    fb.op('Sub', dst=avail, a=avail, b=dn)

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=avail)
    return fb.build()


def emit_auth_avail(fb, b, cx, fac, flags=AUTH_ANNEX, dst=None):
    """f64 register = spendable Authority for `fac` under bitmask `flags` (int literal or i32 reg)."""
    out = fb.reg(cx.t('f64')) if dst is None else dst
    fl = b.const('i32', flags) if isinstance(flags, int) else flags
    fb.op('Call2', dst=out, fun=cx.emit_once('hl_auth_avail', build_hl_auth_avail), arg0=fac, arg1=fl)
    return out


# ==============================================================================
# 4. INTEL LEDGER
# ==============================================================================

def build_hl_intel_reserve(cx):
    """aimod_intel_reserve(fac: ent.Faction) -> f64: canonical Intel reserve covering KIT_KEEP (bckk), Atreides
    CF_INTEL (500 when MCeaseFire is unheld), and active assassination Intel (active run or idle ASN_TARGET)."""
    from rules.opsbrain.asnbudget import recruit_intel, setup as asn_setup, target_budget
    from rules.opsbrain.asnrace import _emit_asn_eta, _get_cell_count_fn
    from rules.opsbrain.missions import mission_present
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction')], f64)
    b = B(fb)
    zi = b.const('i32', 0)
    zero = b.const('f64', 0)
    res, q = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=res, src=zero)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')

    # ---- 1. Published KIT_KEEP (`bckk`: MDefenseSabotage / BK_SAVE_OPS / Cease Fire / active assassination post)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.KIT_KEEP), 0, 'no_kk', dst=q)
    fb.op('JSLte', a=q, b=res, offset='no_kk')
    fb.op('Mov', dst=res, src=q)
    fb.label('no_kk')

    # ---- 2. Atreides Cease Fire reserve (500 Intel when MCeaseFire is neither started nor completed)
    fk = fb.get(0, 'kind')
    fb.op('JNull', reg=fk, offset='no_cf')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fk, 'String'), fb.dyn(fb.string('Atreides'))), b=zi, offset='no_cf')
    cmm = b.call('ent.Faction.get_missionManager', 0)
    fb.op('JNull', reg=cmm, offset='no_cf')
    mission_present(fb, b, cx, cmm, 'MCeaseFire', 'no_cf')
    fb.op('JSGte', a=res, b=b.const('f64', CF_INTEL), offset='no_cf')
    fb.op('Mov', dst=res, src=b.const('f64', CF_INTEL))
    fb.label('no_cf')

    # ---- 3. Active assassination Intel reserve (running assassination OR idle ASN_TARGET unpaid launch/cells)
    spm = b.call('ent.Faction.get_spyManager', 0)
    fb.op('JNull', reg=spm, offset='end')
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinating', spm), offset='asn_idle')
    # Active assassination: recruit price for missing Assassin + ASN_ACTIVE_INTEL when detected or <= 2 cells
    fb.op('Mov', dst=q, src=zero)
    rp = recruit_intel(fb, b, cx, 0, 'aur_act')
    fb.op('Mov', dst=q, src=rp)
    fb.label('aur_act')
    aic = b.call('logic.faction.SpyManager.getAssassinationInfiltrationCellCount', spm)
    fb.op('JSLte', a=aic, b=b.const('i32', 2), offset='aur_flr')
    atg = b.call('logic.faction.SpyManager.getAssassinationTarget', spm)
    fb.op('JNull', reg=atg, offset='aur_chk')
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinatingTargetDetected', spm, atg), offset='aur_chk')
    fb.label('aur_flr')
    fb.op('JSGte', a=q, b=b.const('f64', ASN_ACTIVE_INTEL), offset='aur_chk')
    fb.op('Mov', dst=q, src=b.const('f64', ASN_ACTIVE_INTEL))
    fb.label('aur_chk')
    fb.op('JSLte', a=q, b=res, offset='end')
    fb.op('Mov', dst=res, src=q)
    fb.op('JAlways', offset='end')

    fb.label('asn_idle')
    ab = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(0)), 'ent.Faction')
    fb.op('JNull', reg=ab, offset='end')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', ab), offset='end')
    aplan = asn_setup(fb, b, cx, 0)
    fb.op('JNull', reg=aplan.mm, offset='end')
    fb.op('JNull', reg=aplan.spm, offset='end')
    acells = fb.reg(i32)
    fb.op('Call2', dst=acells, fun=_get_cell_count_fn(cx, cx._emitted_ids), arg0=0, arg1=ab)
    abud = target_budget(fb, b, cx, aplan, ab, acells)
    fb.op('JTrue', cond=abud.paid, offset='end')
    # Match opsbrain/buying.py: reserve idle ASN_TARGET Intel only when launch-ready (cells >= 1 && slots >= staff)
    # OR the target has a finite finish horizon (abd < ETA_MAX), so a long-term 0-cell ASN_TARGET never blocks trades.
    fb.op('JSLt', a=acells, b=b.const('i32', 1), offset='asn_eta')
    fb.op('JSGte', a=abud.slots, b=aplan.staff, offset='asn_go')
    fb.label('asn_eta')
    ast = _state(fb, b, cx)
    abd = fb.reg(f64)
    _emit_asn_eta(fb, b, cx, ast, ab, abd)
    fb.op('JSGte', a=abd, b=b.const('f64', bks.ETA_MAX), offset='end')
    fb.label('asn_go')
    fb.op('JSLte', a=abud.intel, b=res, offset='end')
    fb.op('Mov', dst=res, src=abud.intel)

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_hl_intel_avail(cx):
    """aimod_intel_avail(fac: ent.Faction) -> f64: max(0.0, Intel stock - aimod_intel_reserve(fac))."""
    f64 = cx.t('f64')
    fb = FB(cx, [cx.t('ent.Faction')], f64)
    b = B(fb)
    zero = b.const('f64', 0)
    avail, rsv = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=avail, src=zero)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('Call1', dst=rsv, fun=cx.emit_once('hl_intel_reserve', build_hl_intel_reserve), arg0=0)
    fb.op('Sub', dst=avail, a=b.call('ent.Faction.getResource', 0, b.const('i32', RES_INTEL)), b=rsv)
    fb.op('JSGte', a=avail, b=zero, offset='end')
    fb.op('Mov', dst=avail, src=zero)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=avail)
    return fb.build()


def emit_intel_reserve(fb, b, cx, fac, dst=None):
    """f64 register = canonical Intel reserve for `fac`."""
    out = fb.reg(cx.t('f64')) if dst is None else dst
    fb.op('Call1', dst=out, fun=cx.emit_once('hl_intel_reserve', build_hl_intel_reserve), arg0=fac)
    return out


def emit_intel_avail(fb, b, cx, fac, dst=None):
    """f64 register = max(0.0, Intel stock - canonical Intel reserve) for `fac`."""
    out = fb.reg(cx.t('f64')) if dst is None else dst
    fb.op('Call1', dst=out, fun=cx.emit_once('hl_intel_avail', build_hl_intel_avail), arg0=fac)
    return out
