"""Canonical Strategic Frame (Arch Step 4): single cached source of truth for victory targets, contenders,
urgency tiers, and campaign-stall state across all military, diplomacy, and trade consumers.

Every helper is emitted once per bytecode image via `cx.emit_once` as a trap-guarded, null-safe, 100% FoW-safe
HashLink function reading only public game state (`State`, `ChoamMarket`, `ResolutionManager`, scoreboard resources,
public `bkl`/`bkcand`/`REAL_ETA`/`CH_FINISH`/`CN_FINISH`/`ROUTES_RAW`) and `fac`'s own strategic maps:
- `hl_is_vtarget(fac, peer) -> bool`: True iff `PLAN_LEVEL[fac] >= 1` and (`peer == V_TGT[fac]` or `peer == V_TGT2[fac]`).
- `hl_is_contender(fac, peer, mode) -> bool`: canonical bitmask contender predicate consolidating `contender.py`,
  `peace.py`, `standpact.py`, and `dipobs.py` (`CONT_CONSOL`, `CONT_PEACE`, `CONT_STANDPACT`, `CONT_TRADE`).
- `hl_threat_tier(fac, peer) -> i32`: canonical urgency ladder (`0` normal, `1` alert/contender, `2` urgent/crisis)
  uniting `vheg.py`'s `vic_emerg_tier` with CHOAM/Gov/Heg emergency consumers.
- `hl_camp_stalled(fac, ld) -> bool`: canonical Phase-0 / Phase-1 campaign stall check shared by `pairs.py`
  (`_phase0_stall_bypass`) and `strat.py` (press followthrough on stalled-bypass wars)."""
from rules.common import (
    B, CH_FINISH, CN_FINISH, FB, _age, _global_map, _map_val, _ratio, _state, _uid,
)
from rules import bkstate as bks

# ---- Contender predicate bitmask flags (`hl_is_contender`)
CF_CAND = 1          # pending leader (`bkcand`) or consensus leader (`bkl`) when timed victories enabled
CF_ETA = 2           # credible win finish `REAL_ETA[peer] <= CONT_ETA_D` (75d)
CF_HEG_AHEAD = 4     # Hegemony enabled & `peer_heg >= 18k` & `peer_heg > my_heg`
CF_HEG_20K = 8       # Hegemony enabled & `peer_heg >= 20k`
CF_HEG_LATE = 16     # Hegemony enabled & `t >= 3000` & `peer_heg >= my_heg + 1000` & `peer_heg >= top_heg`
CF_CHOAM_FIN = 32    # Economy enabled & `CH_FINISH[peer] <= CONT_CHOAM_D` (80d)
CF_CHOAM_SH = 64     # Economy enabled & `choamMarket.getFactionSharesRatio(peer) >= CONT_CHOAM_SH` (0.20)
CF_GOV = 128         # Political enabled & (sitting Governor OR `CN_FINISH[peer] <= CONT_GOV_D` 80d)

# ---- Canonical mode presets
CONT_CONSOL = CF_CAND | CF_ETA | CF_HEG_AHEAD | CF_HEG_20K | CF_HEG_LATE | CF_CHOAM_FIN | CF_CHOAM_SH | CF_GOV
CONT_PEACE = CF_CAND | CF_ETA | CF_HEG_AHEAD | CF_HEG_LATE | CF_CHOAM_FIN | CF_GOV
CONT_STANDPACT = CF_CAND | CF_ETA | CF_HEG_AHEAD | CF_HEG_20K | CF_HEG_LATE | CF_CHOAM_FIN | CF_CHOAM_SH | CF_GOV
CONT_TRADE = CF_HEG_AHEAD | CF_HEG_LATE | CF_CHOAM_FIN | CF_CHOAM_SH | CF_GOV

# ---- Shared contender & urgency thresholds
CONT_ETA_D = 75.0       # days: credible win contender finish horizon
CONT_CHOAM_D = 80.0     # days: CHOAM contender finish horizon
CONT_CHOAM_SH = 0.20    # CHOAM share ratio floor (20% of 50% win)
CONT_GOV_D = 80.0       # days: Political Governor contender finish horizon
CONT_HEG_T = 3000.0     # s: late-game Hegemony-leader start time
CONT_HEG_LEAD = 1000.0  # Hegemony lead over us (combined with top rival)

THREAT_HEG1 = 26000.0      # Tier 1 Hegemony floor
THREAT_HEG2 = 28000.0      # Tier 2 Hegemony floor
THREAT_HEG_ETA1 = 18.0     # Tier 1 Hegemony REAL_ETA (days)
THREAT_HEG_ETA2 = 10.0     # Tier 2 Hegemony REAL_ETA (days)
THREAT_VIC_D1 = 15.0       # Tier 1 any-route REAL_ETA (days)
THREAT_VIC_D2 = 10.0       # Tier 2 any-route REAL_ETA (days)
THREAT_CH_D1 = 25.0        # Tier 1 CHOAM CH_FINISH (days)
THREAT_CH_D2 = 12.0        # Tier 2 CHOAM CH_FINISH (days)
THREAT_CH_SH1 = 0.38       # Tier 1 CHOAM share ratio
THREAT_CH_SH2 = 0.44       # Tier 2 CHOAM share ratio
THREAT_GOV_D1 = 20.0       # Tier 1 Political CN_FINISH (days)
THREAT_GOV_D2 = 10.0       # Tier 2 Political CN_FINISH (days)

CAMP_STALL_S = 300.0       # s: Phase-0 / Phase-1 campaign stall age (matches pairs.PW_STALL_S)


def _bit_skip(fb, b, cx, mode_r, mask, skip_lbl):
    tmp = fb.reg(cx.t('i32'))
    fb.op('And', dst=tmp, a=mode_r, b=b.const('i32', mask))
    fb.op('JEq', a=tmp, b=b.const('i32', 0), offset=skip_lbl)


def _eff_routes(fb, b, cx, st, dst_rm):
    """dst_rm (i32) = enabled timed-victory bitmask: ROUTES_RAW when present, else ROUTES_ON, else 7."""
    u = _uid('sfr')
    fb.op('Mov', dst=dst_rm, src=b.const('i32', 7))
    rrv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), fb.dyn(st))
    fb.op('JNull', reg=rrv, offset=u + 'ron')
    fb.op('SafeCast', dst=dst_rm, src=rrv)
    fb.op('JAlways', offset=u + 'dn')
    fb.label(u + 'ron')
    rov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_ON), fb.dyn(st))
    fb.op('JNull', reg=rov, offset=u + 'dn')
    fb.op('SafeCast', dst=dst_rm, src=rov)
    fb.label(u + 'dn')


# ==============================================================================
# 1. hl_is_vtarget(fac, peer) -> bool
# ==============================================================================

def build_hl_is_vtarget(cx):
    """aimod_is_vtarget(fac: ent.Faction, peer: ent.Faction) -> bool:
    True iff `PLAN_LEVEL[fac] >= 1` and (`peer == V_TGT[fac]` or `peer == V_TGT2[fac]`)."""
    ft_f = cx.t('ent.Faction')
    fb = FB(cx, [ft_f, ft_f], cx.t('bool'))
    b = B(fb)
    res = b.var_bool(False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JEq', a=0, b=1, offset='end')
    bks.plan_level_below(fb, b, cx, 0, 1, 'end')
    fd = fb.dyn(0)
    t1 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fd)
    fb.op('JNull', reg=t1, offset='chk2')
    fb.op('JEq', a=b.as_a(t1, 'ent.Faction', 'chk2'), b=1, offset='yes')
    fb.label('chk2')
    t2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT2), fd)
    fb.op('JNull', reg=t2, offset='end')
    fb.op('JNotEq', a=b.as_a(t2, 'ent.Faction', 'end'), b=1, offset='end')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def emit_is_vtarget(fb, b, cx, fac, peer, *, yes=None, no=None, dst=None):
    """Call cached `hl_is_vtarget(fac, peer) -> bool`; optionally branch on `yes`/`no`."""
    out = fb.reg(cx.t('bool')) if dst is None else dst
    fb.op('Call2', dst=out, fun=cx.emit_once('hl_is_vtarget', build_hl_is_vtarget), arg0=fac, arg1=peer)
    if yes is not None:
        fb.op('JTrue', cond=out, offset=yes)
    if no is not None:
        fb.op('JFalse', cond=out, offset=no)
    return out


# ==============================================================================
# 2. hl_is_contender(fac, peer, mode) -> bool
# ==============================================================================

def build_hl_is_contender(cx):
    """aimod_is_contender(fac: ent.Faction, peer: ent.Faction, mode: i32) -> bool:
    Single canonical FoW-safe contender predicate controlled by `CF_*` bitmask `mode`."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    ft_f = cx.t('ent.Faction')
    fb = FB(cx, [ft_f, ft_f, i32], cx.t('bool'))
    b = B(fb)
    res = b.var_bool(False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JEq', a=0, b=1, offset='end')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', 1), offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    zi = b.const('i32', 0)
    routes = bks.raw_routes(fb, b, cx, st)
    fb.op('JEq', a=routes, b=zi, offset='end')  # Domination-only has no timed-victory contenders
    val = fb.reg(f64)
    rbit = fb.reg(i32)

    # Bit 1: consensus leader (`bkl`) or pending candidate (`bkcand`)
    _bit_skip(fb, b, cx, 2, CF_CAND, 'sk_cand')
    for mname in (bks.LEADER, 'bkcand'):
        nx = _uid('scc')
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mname), fb.dyn(st))
        fb.op('JNull', reg=mv, offset=nx)
        fb.op('JEq', a=b.as_a(mv, 'ent.Faction', nx), b=1, offset='yes')
        fb.label(nx)
    fb.label('sk_cand')

    # Bit 2: credible finish ETA (`REAL_ETA <= 75d`)
    _bit_skip(fb, b, cx, 2, CF_ETA, 'sk_eta')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), 1, 'sk_eta', dst=val)
    fb.op('JSLte', a=val, b=b.const('f64', CONT_ETA_D), offset='yes')
    fb.label('sk_eta')

    # Bits 4/8/16: Hegemony contenders (Hegemony route enabled: bit 1)
    _bit_skip(fb, b, cx, 2, CF_HEG_AHEAD | CF_HEG_20K | CF_HEG_LATE, 'sk_heg')
    fb.op('And', dst=rbit, a=routes, b=b.const('i32', 1))
    fb.op('JEq', a=rbit, b=zi, offset='sk_heg')
    xh, my_h = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=xh, src=b.call('ent.Faction.getResource', 1, b.const('i32', 7)))
    fb.op('Mov', dst=my_h, src=b.call('ent.Faction.getResource', 0, b.const('i32', 7)))
    _bit_skip(fb, b, cx, 2, CF_HEG_20K, 'sk_h20')
    fb.op('JSGte', a=xh, b=b.const('f64', bks.LATE_HEG), offset='yes')
    fb.label('sk_h20')
    _bit_skip(fb, b, cx, 2, CF_HEG_AHEAD, 'sk_h18')
    fb.op('JSLt', a=xh, b=b.const('f64', bks.LATE_HEG * bks.LATE_KEEP), offset='sk_h18')
    fb.op('JSGt', a=xh, b=my_h, offset='yes')
    fb.label('sk_h18')
    _bit_skip(fb, b, cx, 2, CF_HEG_LATE, 'sk_heg')
    fb.op('JSLt', a=b.field(st, 'time'), b=b.const('f64', CONT_HEG_T), offset='sk_heg')
    lim, top_h, yh = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('Add', dst=lim, a=my_h, b=b.const('f64', CONT_HEG_LEAD))
    fb.op('JSLt', a=xh, b=lim, offset='sk_heg')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='sk_heg')
    fb.op('Mov', dst=top_h, src=b.const('f64', -1))
    hi = b.var_i32(0)
    b.loop_head('hl_lp')
    fb.op('JSGte', a=hi, b=b.field(facs, 'length'), offset='hl_dn')
    hy = b.as_a(b.call('hl.types.ArrayObj.getDyn', facs, hi), 'ent.Faction', 'hl_nx')
    fb.op('JEq', a=hy, b=0, offset='hl_nx')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', hy), offset='hl_nx')
    fb.op('Mov', dst=yh, src=b.call('ent.Faction.getResource', hy, b.const('i32', 7)))
    fb.op('JSLte', a=yh, b=top_h, offset='hl_nx')
    fb.op('Mov', dst=top_h, src=yh)
    fb.label('hl_nx')
    fb.op('Incr', dst=hi)
    fb.op('JAlways', offset='hl_lp')
    fb.label('hl_dn')
    fb.op('JSGte', a=xh, b=top_h, offset='yes')
    fb.label('sk_heg')

    # Bits 32/64: CHOAM contenders (Economy route enabled: bit 2)
    _bit_skip(fb, b, cx, 2, CF_CHOAM_FIN | CF_CHOAM_SH, 'sk_ch')
    fb.op('And', dst=rbit, a=routes, b=b.const('i32', 2))
    fb.op('JEq', a=rbit, b=zi, offset='sk_ch')
    _bit_skip(fb, b, cx, 2, CF_CHOAM_FIN, 'sk_chf')
    _map_val(fb, b, cx, _global_map(fb, b, cx, CH_FINISH), 1, 'sk_chf', dst=val)
    fb.op('JSLte', a=val, b=b.const('f64', CONT_CHOAM_D), offset='yes')
    fb.label('sk_chf')
    _bit_skip(fb, b, cx, 2, CF_CHOAM_SH, 'sk_ch')
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset='sk_ch')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset='sk_ch')
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', mkt, 1), offset='sk_ch')
    fb.op('Mov', dst=val, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, 1))
    fb.op('JSGte', a=val, b=_ratio(fb, b, CONT_CHOAM_SH), offset='yes')
    fb.label('sk_ch')

    # Bit 128: Political contender (Political route enabled: bit 4) — sitting Governor or CN_FINISH <= 80d
    _bit_skip(fb, b, cx, 2, CF_GOV, 'end')
    fb.op('And', dst=rbit, a=routes, b=b.const('i32', 4))
    fb.op('JEq', a=rbit, b=zi, offset='end')
    rmgr = b.field(st, 'resolutions')
    fb.op('JNull', reg=rmgr, offset='chk_gfin')
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    gi = b.field(gm, 'inst')
    fb.op('JNull', reg=gi, offset='chk_gfin')
    fb.op('JEq', a=b.call('logic.state.ResolutionManager.getCharterOwner', rmgr,
                          b.call('Game.getGovernorKind', gi)), b=1, offset='yes')
    fb.label('chk_gfin')
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_FINISH), 1, 'end', dst=val)
    fb.op('JSLte', a=val, b=b.const('f64', CONT_GOV_D), offset='yes')
    fb.op('JAlways', offset='end')

    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def emit_is_contender(fb, b, cx, fac, peer, mode, *, yes=None, no=None, dst=None):
    """Call cached `hl_is_contender(fac, peer, mode) -> bool`; optionally branch on `yes`/`no`."""
    out = fb.reg(cx.t('bool')) if dst is None else dst
    mr = b.const('i32', mode) if isinstance(mode, int) else mode
    fb.op('Call3', dst=out, fun=cx.emit_once('hl_is_contender', build_hl_is_contender), arg0=fac, arg1=peer, arg2=mr)
    if yes is not None:
        fb.op('JTrue', cond=out, offset=yes)
    if no is not None:
        fb.op('JFalse', cond=out, offset=no)
    return out


# ==============================================================================
# 3. hl_threat_tier(fac, peer) -> i32 (0 normal, 1 alert/urgent, 2 desperate/crisis)
# ==============================================================================

def build_hl_threat_tier(cx):
    """aimod_threat_tier(fac: ent.Faction, peer: ent.Faction) -> i32:
    Canonical public-state urgency ladder uniting Hegemony, any-route REAL_ETA, CHOAM, and Political threats:
    - 2 (urgent/crisis): Heg >= 28k or Heg REAL_ETA <= 10d, any REAL_ETA <= 10d, CHOAM CH_FINISH <= 12d or >= 44%,
      or Political CN_FINISH <= 10d.
    - 1 (alert/contender): Heg >= 26k or Heg REAL_ETA <= 18d, any REAL_ETA <= 15d, CHOAM CH_FINISH <= 25d or >= 38%,
      or Political sitting Governor / CN_FINISH <= 20d.
    - 0 (normal): none of the above."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    ft_f = cx.t('ent.Faction')
    fb = FB(cx, [ft_f, ft_f], i32)
    b = B(fb)
    i0, i1, i2 = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2)
    f0 = b.const('f64', 0)
    tier = b.var_i32(0)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JEq', a=0, b=1, offset='end')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', 1), offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    rm, rbit = fb.reg(i32), fb.reg(i32)
    _eff_routes(fb, b, cx, st, rm)
    fb.op('JEq', a=rm, b=i0, offset='end')
    val = fb.reg(f64)
    pd = fb.dyn(1)

    # 1. Hegemony route (bit 1)
    fb.op('And', dst=rbit, a=rm, b=i1)
    fb.op('JEq', a=rbit, b=i0, offset='chk_any')
    fb.op('Mov', dst=val, src=b.call('ent.Faction.getResource', 1, b.const('i32', 7)))
    fb.op('JSGte', a=val, b=b.const('f64', THREAT_HEG2), offset='set2')
    fb.op('JSLt', a=val, b=b.const('f64', THREAT_HEG1), offset='chk_he')
    fb.op('Mov', dst=tier, src=i1)
    fb.label('chk_he')
    rtv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_NAME), pd)
    fb.op('JNull', reg=rtv, offset='he_go')
    rts = b.cast(rtv, 'String')
    fb.op('JNull', reg=rts, offset='he_go')
    fb.op('JNotEq', a=b.call('String.__compare', rts, fb.dyn(fb.string('heg'))), b=i0, offset='chk_any')
    fb.label('he_go')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), 1, 'chk_any', dst=val)
    fb.op('JSLt', a=val, b=f0, offset='chk_any')
    fb.op('JSLte', a=val, b=b.const('f64', THREAT_HEG_ETA2), offset='set2')
    fb.op('JSGt', a=val, b=b.const('f64', THREAT_HEG_ETA1), offset='chk_any')
    fb.op('Mov', dst=tier, src=i1)

    # 2. Any enabled route REAL_ETA
    fb.label('chk_any')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), 1, 'chk_ch', dst=val)
    fb.op('JSLt', a=val, b=f0, offset='chk_ch')
    fb.op('JSLte', a=val, b=b.const('f64', THREAT_VIC_D2), offset='set2')
    fb.op('JSGt', a=val, b=b.const('f64', THREAT_VIC_D1), offset='chk_ch')
    fb.op('Mov', dst=tier, src=i1)

    # 3. Economy / CHOAM route (bit 2)
    fb.label('chk_ch')
    fb.op('And', dst=rbit, a=rm, b=i2)
    fb.op('JEq', a=rbit, b=i0, offset='chk_gov')
    _map_val(fb, b, cx, _global_map(fb, b, cx, CH_FINISH), 1, 'chk_chs', dst=val)
    fb.op('JSLt', a=val, b=f0, offset='chk_chs')
    fb.op('JSLte', a=val, b=b.const('f64', THREAT_CH_D2), offset='set2')
    fb.op('JSGt', a=val, b=b.const('f64', THREAT_CH_D1), offset='chk_chs')
    fb.op('Mov', dst=tier, src=i1)
    fb.label('chk_chs')
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset='chk_gov')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset='chk_gov')
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', mkt, 1), offset='chk_gov')
    fb.op('Mov', dst=val, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, 1))
    fb.op('JSGte', a=val, b=_ratio(fb, b, THREAT_CH_SH2), offset='set2')
    fb.op('JSLt', a=val, b=_ratio(fb, b, THREAT_CH_SH1), offset='chk_gov')
    fb.op('Mov', dst=tier, src=i1)

    # 4. Political / Governor route (bit 4)
    fb.label('chk_gov')
    fb.op('And', dst=rbit, a=rm, b=b.const('i32', 4))
    fb.op('JEq', a=rbit, b=i0, offset='end')
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_FINISH), 1, 'chk_gsit', dst=val)
    fb.op('JSLt', a=val, b=f0, offset='chk_gsit')
    fb.op('JSLte', a=val, b=b.const('f64', THREAT_GOV_D2), offset='set2')
    fb.op('JSGt', a=val, b=b.const('f64', THREAT_GOV_D1), offset='chk_gsit')
    fb.op('Mov', dst=tier, src=i1)
    fb.label('chk_gsit')
    fb.op('JSGte', a=tier, b=i1, offset='end')
    rmgr = b.field(st, 'resolutions')
    fb.op('JNull', reg=rmgr, offset='end')
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    gi = b.field(gm, 'inst')
    fb.op('JNull', reg=gi, offset='end')
    fb.op('JNotEq', a=b.call('logic.state.ResolutionManager.getCharterOwner', rmgr,
                             b.call('Game.getGovernorKind', gi)), b=1, offset='end')
    fb.op('Mov', dst=tier, src=i1)
    fb.op('JAlways', offset='end')

    fb.label('set2')
    fb.op('Mov', dst=tier, src=i2)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=tier)
    return fb.build()


def emit_threat_tier(fb, b, cx, fac, peer, out_tier):
    """Set `out_tier` (`i32` reg) via cached `hl_threat_tier(fac, peer) -> i32`."""
    fb.op('Call2', dst=out_tier, fun=cx.emit_once('hl_threat_tier', build_hl_threat_tier), arg0=fac, arg1=peer)


# ==============================================================================
# 4. hl_camp_stalled(fac, ld) -> bool
# ==============================================================================

def build_hl_camp_stalled(cx):
    """aimod_camp_stalled(fac: ent.Faction, ld: ent.Faction) -> bool:
    True when `fac`'s primary campaign on `ld` is stalled in Phase 0 or Phase 1 muster (without an imminent
    kit-only wait) for >= `CAMP_STALL_S` (300s). Shared by `pairs._phase0_stall_bypass` and `strat.py`."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    ft_f = cx.t('ent.Faction')
    fb = FB(cx, [ft_f, ft_f], cx.t('bool'))
    b = B(fb)
    res = b.var_bool(False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    t = b.field(st, 'time')
    be = bks.camp_base(fb, b, cx, 0, 1, 'pt_fb')
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(be))
    fb.op('JNull', reg=pv, offset='pt_fb')
    pi = fb.reg(i32)
    fb.op('SafeCast', dst=pi, src=pv)
    pt = fb.reg(f64)
    fb.op('JNotEq', a=pi, b=b.const('i32', 0), offset='p1_chk')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.PHASE_T), be, t, 'pt_fb', dst=pt)
    fb.op('JSGte', a=pt, b=b.const('f64', CAMP_STALL_S), offset='yes')
    fb.op('JAlways', offset='end')
    fb.label('p1_chk')
    fb.op('JNotEq', a=pi, b=b.const('i32', 1), offset='end')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.PHASE_T), be, t, 'pt_fb', dst=pt)
    fb.op('JSLt', a=pt, b=b.const('f64', CAMP_STALL_S), offset='end')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PRESS_CUT), fb.dyn(0)), offset='yes')
    ka = fb.reg(f64)
    _age(fb, b, cx, _global_map(fb, b, cx, bks.KIT_WANT), be, t, 'yes', dst=ka)
    fb.op('JSGt', a=ka, b=b.const('f64', bks.PREP_FRESH), offset='yes')
    fb.op('JAlways', offset='end')
    fb.label('pt_fb')
    vd_ = bks.plan_did(fb, b, cx, 0)
    fb.op('JSLte', a=vd_, b=b.const('i32', 0), offset='end')
    vdf = fb.reg(f64)
    fb.op('ToSFloat', dst=vdf, src=vd_)
    fb.op('Sub', dst=vdf, a=t, b=vdf)
    fb.op('JSLt', a=vdf, b=b.const('f64', CAMP_STALL_S), offset='end')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def emit_camp_stalled(fb, b, cx, fac, ld, *, yes=None, no=None, dst=None):
    """Call cached `hl_camp_stalled(fac, ld) -> bool`; optionally branch on `yes`/`no`."""
    out = fb.reg(cx.t('bool')) if dst is None else dst
    fb.op('Call2', dst=out, fun=cx.emit_once('hl_camp_stalled', build_hl_camp_stalled), arg0=fac, arg1=ld)
    if yes is not None:
        fb.op('JTrue', cond=out, offset=yes)
    if no is not None:
        fb.op('JFalse', cond=out, offset=no)
    return out
