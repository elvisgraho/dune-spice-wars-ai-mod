"""Smart Spice rate arbitrage and stockpiling (`rules/spicearb.py`), called from `rules/trade.py` `build_spice_hold`.

Engine facts (`data.original.cdb`, `docs/REVERSING.md` "Spice exchange"):
- `Contracts.tradeRatio` (0.0..1.0) is the share of daily raw Spice production KEPT in silos (`0.0` = sell 100%, `1.0` = keep 100%).
- `Main_ChoamBranch` grants `+0.8` flat Solari/Spice ONLY while `SpiceReport.getRate() >= 2.2` and raises Spice cap `3000 -> 6000`.
- `Contracts.getIncoming(Solari) = (1 - effectiveTradeRatio) * getCachedResProd(Spice) * Contracts.getOutValue()`.

Hard Invariant #1: NEVER set `tradeRatio < tax_min` (preserves `build_spice_hold`'s Guild Tax safety floor).

Regime classification:
- `debuffed = (eff_rate < base_rate - 0.4)` (catches `Res_ControlledMarkets` -1.0 and `Traitor` x0.5).
- HIGH (`!debuffed` and `base_rate >= 2.2`): cash out at peak rate / Branch jackpot (`target_tr = tax_min`).
- LOW (`debuffed` or (`has_branch` and `base_rate < 2.2`) or (`!has_branch` and `base_rate < 2.0`)): stockpile using the
  fixed-point `sol_net_ex` balance with cap-approach taper; when `has_branch` and `!debuffed` and `2.0 <= base_rate < 2.2`
  and `stock >= max(1.5 * cost, 1400)` or `stock >= 0.75 * ceil`, cap `target_tr <= max(tax_min, 0.25)` (`m='mid'`) so
  excess daily Spice sells at 2.0-2.1 instead of hoarding indefinitely.
- NEUTRAL (`!has_branch`, `2.0 <= base_rate < 2.2`, `!debuffed`): cash out (`tax_min`) once `stock >= max(cost * 1.15, 300)`,
  else hold `max(tr, tax_min)`.

Solari emergency & cap-overflow overrides force cashout (`target_tr = tax_min`) in LOW/NEUTRAL:
- `sol < 600`, OR `stock >= stock_ceil`, OR `free_sol < 1000` while actively saving/fighting (`dbres` active, `emit_kit_reserve > 0`,
  `own_base_siege`, or `cp_free >= 12` with `sol < 1200`).

Row `sparb` (throttled 60 s per faction): `(f, m, br, er, brn, tr, want, flr, spi, ceil, sol, snx)`."""
from rules import bkstate as bks
from rules import reserve
from rules.common import FB, RES_CP, RES_SOLARI, B, _global_map, _log_ev, _throttle
from rules.solcarry import KIT_SOL_PAD, emit_kit_reserve

ARB_LOG_T = 60            # s: `sparb` log throttle per faction
ARB_MIN_SPD = 1.0         # raw Spice/day below which arbitrage skips
ARB_MAX_FALLBACK = 3000.0 # fallback Spice stock cap when getMaxResStock returns null / <= 0
ARB_HIGH_RATE = 2.2       # SpiceReport.getRate() threshold for HIGH cashout & Main_ChoamBranch bonus
ARB_LOW_RATE_NOBRN = 2.0  # SpiceReport.getRate() threshold below which non-Branch factions stockpile
ARB_DEBUFF_GAP = 0.4      # eff_rate < base_rate - this marks a rate debuff (ControlledMarkets / Traitor)
ARB_NEUTRAL_MULT = 1.15   # NEUTRAL cashout threshold multiplier on next tax cost
ARB_NEUTRAL_FLOOR = 300.0 # NEUTRAL cashout minimum stock floor
ARB_SOL_HARD = 600.0      # hard Solari emergency floor -> force cashout to tax_min
ARB_FREE_SOL_EMG = 1000.0 # free Solari emergency floor when saving/fighting/rebuilding
ARB_CP_FREE_EMG = 12.0    # free CP threshold for army-rebuild cashout (paired with ARB_CP_SOL_EMG)
ARB_CP_SOL_EMG = 1200.0   # Solari cap below which free CP >= ARB_CP_FREE_EMG forces cashout
ARB_CEIL_CAP_RATIO = 0.85   # fraction of max_spice used as stockpile ceiling
ARB_CEIL_BRN_MULT = 1.9     # tax-cost multiplier for stockpile ceiling with Main_ChoamBranch (~2x tax buffer)
ARB_CEIL_BASE_MULT = 2.5    # tax-cost multiplier for stockpile ceiling without Main_ChoamBranch
ARB_BRN_MID_RATE = 2.0      # rate floor for Main_ChoamBranch mid-band excess cashout (2.0 <= base_rate < 2.2)
ARB_BRN_MID_TAX_MULT = 1.5  # tax-cost multiplier for Branch mid-band excess cashout threshold
ARB_BRN_MID_FLOOR = 1400.0  # minimum Spice stock floor for Branch mid-band excess cashout
ARB_BRN_MID_CEIL_FRAC = 0.75  # fraction of stock_ceil triggering Branch mid-band excess cashout
ARB_BRN_MID_TR = 0.25       # max keep ratio during Branch mid-band excess cashout (sell >=75% of daily Spice)
ARB_CEIL_FLOOR = 1200.0   # minimum tax-based stockpile ceiling when cost > 0
ARB_CEIL_NOTAX_RATIO = 0.5   # fraction of max_spice ceiling when cost <= 0
ARB_CEIL_NOTAX_FLOOR = 1000.0  # absolute ceiling cap when cost <= 0
ARB_FREE_HIGH = 1500.0    # free_sol >= this -> target 0 Solari/day net while stockpiling
ARB_FREE_MID = 1000.0     # free_sol in [1000, 1500) -> target +20 Solari/day net; below -> +40
ARB_MIN_NET_HIGH = 0.0    # Solari/day net floor when free_sol >= ARB_FREE_HIGH
ARB_MIN_NET_MID = 20.0    # Solari/day net floor when ARB_FREE_MID <= free_sol < ARB_FREE_HIGH
ARB_MIN_NET_LOW = 40.0    # Solari/day net floor when free_sol < ARB_FREE_MID
ARB_LIQ_TAX_MULT = 1.15   # safe Spice reserve multiplier on next Guild Tax before Solari-liquidity release
ARB_LIQ_STOCK_FLOOR = 500.0  # minimum Spice stock floor before Solari-liquidity release
ARB_LIQ_SURP_MULT = 1.5   # large-surplus Spice multiplier on tax cost (stronger cash release when Solari < MID)
ARB_LIQ_SURP_FLOOR = 1000.0  # minimum Spice stock floor for large-surplus cash release
ARB_LIQ_SOL_LOW = 1200.0  # Solari treasury at/below which surplus Spice sells aggressively (keep <= ARB_LIQ_TR_LOW)
ARB_LIQ_SOL_MID = 2200.0  # Solari treasury below which surplus Spice ramps liquidity release smoothly
ARB_LIQ_NET_WEAK = 60.0   # ex-Spice Solari net/day below which surplus Spice sells to keep economy liquid
ARB_LIQ_TR_LOW = 0.15     # max keep ratio under strong cash pressure (sell >= 85% of daily Spice)
ARB_LIQ_TR_WEAK = 0.35    # max keep ratio when free_sol < ARB_FREE_HIGH or sol_net_ex < ARB_LIQ_NET_WEAK
ARB_LIQ_TR_MID = 0.50     # max keep ratio at upper edge of Solari liquidity ramp (sol -> ARB_LIQ_SOL_MID)
ARB_TAPER_DAYS = 2.0      # days of raw Spice production over which stockpiling tapers into stock_ceil
ARB_EPS = 0.02            # minimum |target_tr - tr| change before calling setTradeRatio
DBRES_MAP = 'dbres'       # global ObjectMap: faction -> 1.0 while DeployMainBase reserve is active


def _emit_has_branch(fb, b, cx, fac, zi, one_i):
    """i32 register = 1 if any active main base of `fac` (`fac.mainBases`, fallback `get_mainBase`) has `Main_ChoamBranch`."""
    i32 = cx.t('i32')
    has_brn, seen, mi, cnt = (fb.reg(i32) for _ in range(4))
    fb.op('Mov', dst=has_brn, src=zi)
    fb.op('Mov', dst=seen, src=zi)
    gkc = cx.fn('logic.Upgrades.getKindCount')
    nref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=nref)
    mbs = b.field(fac, 'mainBases')
    fb.op('JNull', reg=mbs, offset='brn_fb')
    fb.op('Mov', dst=mi, src=zi)
    b.loop_head('brn_lp')
    fb.op('JSGte', a=mi, b=b.field(mbs, 'length'), offset='brn_fb')
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, mi), 'ent.Structure')
    fb.op('Incr', dst=mi)
    fb.op('JNull', reg=ms, offset='brn_lp')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms), offset='brn_lp')
    fb.op('Incr', dst=seen)
    mup = b.field(ms, 'upgrades')
    fb.op('JNull', reg=mup, offset='brn_lp')
    fb.op('Call3', dst=cnt, fun=gkc.findex.value, arg0=mup, arg1=fb.string('Main_ChoamBranch'), arg2=nref)
    fb.op('JSLte', a=cnt, b=zi, offset='brn_lp')
    fb.op('Mov', dst=has_brn, src=one_i)
    fb.op('JAlways', offset='brn_done')
    fb.label('brn_fb')
    fb.op('JSGt', a=seen, b=zi, offset='brn_done')
    mb0 = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb0, offset='brn_done')
    mup0 = b.field(mb0, 'upgrades')
    fb.op('JNull', reg=mup0, offset='brn_done')
    fb.op('Call3', dst=cnt, fun=gkc.findex.value, arg0=mup0, arg1=fb.string('Main_ChoamBranch'), arg2=nref)
    fb.op('JSLte', a=cnt, b=zi, offset='brn_done')
    fb.op('Mov', dst=has_brn, src=one_i)
    fb.label('brn_done')
    return has_brn


def _emit_stock_ceil(fb, b, cx, fac, cost, has_brn, zero, zi):
    """f64 register = Spice stockpile ceiling from `getMaxResStock(fac, 'Spice')` (fallback 3000) and `cost` / `has_brn`."""
    f64 = cx.t('f64')
    max_spi, mxs_v, ceil, c_cap, c_tax, cmult = (fb.reg(f64) for _ in range(6))
    fb.op('Mov', dst=max_spi, src=b.const('f64', ARB_MAX_FALLBACK))
    mxs = b.call('ent.Faction.getMaxResStock', fac, fb.string('Spice'))
    fb.op('JNull', reg=mxs, offset='mxs_ok')
    fb.op('SafeCast', dst=mxs_v, src=mxs)
    fb.op('JSLte', a=mxs_v, b=zero, offset='mxs_ok')
    fb.op('Mov', dst=max_spi, src=mxs_v)
    fb.label('mxs_ok')
    fb.op('JSGt', a=cost, b=zero, offset='ceil_tx')
    fb.op('Mul', dst=ceil, a=max_spi, b=b.const('f64', ARB_CEIL_NOTAX_RATIO))
    fb.op('JSLte', a=ceil, b=b.const('f64', ARB_CEIL_NOTAX_FLOOR), offset='ceil_ok')
    fb.op('Mov', dst=ceil, src=b.const('f64', ARB_CEIL_NOTAX_FLOOR))
    fb.op('JAlways', offset='ceil_ok')
    fb.label('ceil_tx')
    fb.op('Mul', dst=c_cap, a=max_spi, b=b.const('f64', ARB_CEIL_CAP_RATIO))
    fb.op('Mov', dst=cmult, src=b.const('f64', ARB_CEIL_BASE_MULT))
    fb.op('JEq', a=has_brn, b=zi, offset='cm_ok')
    fb.op('Mov', dst=cmult, src=b.const('f64', ARB_CEIL_BRN_MULT))
    fb.label('cm_ok')
    fb.op('Mul', dst=c_tax, a=cost, b=cmult)
    fb.op('JSGte', a=c_tax, b=b.const('f64', ARB_CEIL_FLOOR), offset='ct_ok')
    fb.op('Mov', dst=c_tax, src=b.const('f64', ARB_CEIL_FLOOR))
    fb.label('ct_ok')
    fb.op('Mov', dst=ceil, src=c_cap)
    fb.op('JSLte', a=c_cap, b=c_tax, offset='ceil_ok')
    fb.op('Mov', dst=ceil, src=c_tax)
    fb.label('ceil_ok')
    return ceil


def build_spice_arb(cx, helpers):
    """Standalone HL helper `aimod_sparb(fac, cm, st, cost, stock, pd, tax_min, tr) -> bool`.
    Returns True when it owns/handled the Spice ratio (including deadband no-op), False when abstaining (caller falls
    back to vanilla `checkSpiceExchange`). Kept separate so `build_spice_hold` stays small on registers/stack budget."""
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    args = [cx.t('ent.Faction'), cx.t('logic.faction.Contracts'), cx.t('logic.state.State'), f64, f64, f64, f64, f64]
    fb = FB(cx, args, cx.t('bool'))
    b = B(fb)
    handled = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=handled, value=False)
    zero, one = b.const('f64', 0), b.const('f64', 1)
    zi, one_i = b.const('i32', 0), b.const('i32', 1)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    # ---- raw Spice/day & clamped Guild Tax floor (Hard Invariant #1)
    raw_spd, tfloor = fb.reg(f64), fb.reg(f64)
    fb.op('Mul', dst=raw_spd, a=5, b=b.const('f64', bks.DAY))
    fb.op('JSLte', a=raw_spd, b=b.const('f64', ARB_MIN_SPD), offset='end')
    fb.op('Mov', dst=tfloor, src=6)
    fb.op('JSGte', a=tfloor, b=zero, offset='tf_lo')
    fb.op('Mov', dst=tfloor, src=zero)
    fb.label('tf_lo')
    fb.op('JSLte', a=tfloor, b=one, offset='tf_hi')
    fb.op('Mov', dst=tfloor, src=one)
    fb.label('tf_hi')
    # ---- live exchange rates & debuff detection
    sr = b.field(2, 'spiceReport')
    fb.op('JNull', reg=sr, offset='end')
    base_rate = b.call('logic.state.SpiceReport.getRate', sr)
    fb.op('JSLte', a=base_rate, b=zero, offset='end')
    eff_rate, deb_thr = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=eff_rate, src=b.call('logic.faction.Contracts.getOutValue', 1))
    fb.op('JSGt', a=eff_rate, b=zero, offset='ef_ok')
    fb.op('Mov', dst=eff_rate, src=base_rate)
    fb.label('ef_ok')
    debuffed = fb.reg(i32)
    fb.op('Mov', dst=debuffed, src=zi)
    fb.op('Sub', dst=deb_thr, a=base_rate, b=b.const('f64', ARB_DEBUFF_GAP))
    fb.op('JSGte', a=eff_rate, b=deb_thr, offset='deb_ok')
    fb.op('Mov', dst=debuffed, src=one_i)
    fb.label('deb_ok')
    # ---- CHOAM Branch presence & stockpile ceiling
    has_brn = _emit_has_branch(fb, b, cx, 0, zi, one_i)
    ceil = _emit_stock_ceil(fb, b, cx, 0, 3, has_brn, zero, zi)
    # ---- Solari cash, reserves, free Solari, and fixed-point ex-Spice Solari net
    # `getCachedResNetProd(Solari)` reads `Contracts.effectiveTradeRatio` (not `tradeRatio`), so always subtract
    # `(1 - effectiveTradeRatio) * raw_spd * eff_rate` to avoid stale-cache period-2 oscillation after a ratio change.
    sol = b.call('ent.Faction.getResource', 0, b.const('i32', RES_SOLARI))
    sol_net = b.call('ent.Faction.getCachedResNetProd', 0, b.const('i32', RES_SOLARI))
    eff_tr, spi_sol_max, sell_sh, sol_net_ex = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=eff_tr, src=b.field(1, 'effectiveTradeRatio'))
    fb.op('Mul', dst=spi_sol_max, a=raw_spd, b=eff_rate)
    fb.op('Sub', dst=sell_sh, a=one, b=eff_tr)
    fb.op('Mul', dst=sol_net_ex, a=sell_sh, b=spi_sol_max)
    fb.op('Sub', dst=sol_net_ex, a=sol_net, b=sol_net_ex)
    sres, hsol, kit_rsv, free_sol = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=sres, src=zero)
    ctl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctl, offset='sres_ok')
    rm = b.field(ctl, 'resourceManager')
    fb.op('JNull', reg=rm, offset='sres_ok')
    fb.op('Mov', dst=sres, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, fb.string('Solari'), b.const('i32', -1)))
    fb.label('sres_ok')
    reserve.held(fb, b, cx, 0, 'Solari', hsol)
    emit_kit_reserve(fb, b, cx, 0, b.field(2, 'time'), kit_rsv, pad=KIT_SOL_PAD, state=2)
    fb.op('Sub', dst=free_sol, a=sol, b=sres)
    fb.op('Sub', dst=free_sol, a=free_sol, b=hsol)
    fb.op('Sub', dst=free_sol, a=free_sol, b=kit_rsv)
    fb.op('JSGte', a=free_sol, b=zero, offset='fsol_ok')
    fb.op('Mov', dst=free_sol, src=zero)
    fb.label('fsol_ok')
    # ---- regime decision: HIGH -> Cap -> Solari Emergency -> LOW / NEUTRAL
    target_tr = fb.reg(f64)
    mode = fb.reg(string)
    fb.op('Mov', dst=target_tr, src=tfloor)
    fb.op('Mov', dst=mode, src=fb.string('hi'))
    fb.op('JNotEq', a=debuffed, b=zi, offset='not_hi')
    fb.op('JSGte', a=base_rate, b=b.const('f64', ARB_HIGH_RATE), offset='apply')
    fb.label('not_hi')
    # Cap-overflow override -> force cashout
    fb.op('JSLt', a=4, b=ceil, offset='not_cap')
    fb.op('Mov', dst=mode, src=fb.string('cap'))
    fb.op('JAlways', offset='apply')
    fb.label('not_cap')
    # Solari emergency override -> force cashout
    fb.op('JSLt', a=sol, b=b.const('f64', ARB_SOL_HARD), offset='do_emg')
    fb.op('JSGte', a=free_sol, b=b.const('f64', ARB_FREE_SOL_EMG), offset='not_emg')
    dbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, DBRES_MAP), fb.dyn(0))
    fb.op('JNotNull', reg=dbv, offset='do_emg')
    fb.op('JSGt', a=kit_rsv, b=zero, offset='do_emg')
    fb.op('JSGte', a=sol, b=b.const('f64', ARB_CP_SOL_EMG), offset='chk_sg')
    cp_free = b.call('ent.Faction.getCachedResNetProd', 0, b.const('i32', RES_CP))
    fb.op('JSGte', a=cp_free, b=b.const('f64', ARB_CP_FREE_EMG), offset='do_emg')
    fb.label('chk_sg')
    bks.own_base_siege(fb, b, cx, 0, 'do_emg')
    fb.op('JAlways', offset='not_emg')
    fb.label('do_emg')
    fb.op('Mov', dst=mode, src=fb.string('emg'))
    fb.op('JAlways', offset='apply')
    fb.label('not_emg')
    # Classify LOW vs NEUTRAL vs Branch mid-band (`debuffed == 1` or `base_rate < 2.2` holds here)
    brn_mid_f = fb.reg(i32)
    fb.op('Mov', dst=brn_mid_f, src=zi)
    fb.op('JEq', a=debuffed, b=zi, offset='chk_brn_lo')
    fb.op('Mov', dst=mode, src=fb.string('deb'))
    fb.op('JAlways', offset='do_low')
    fb.label('chk_brn_lo')
    fb.op('JNotEq', a=has_brn, b=zi, offset='chk_brn_mid')
    fb.op('JSLt', a=base_rate, b=b.const('f64', ARB_LOW_RATE_NOBRN), offset='set_lo')
    # NEUTRAL (!has_branch, 2.0 <= base_rate < 2.2, !debuffed)
    fb.op('Mov', dst=mode, src=fb.string('nu'))
    nthr = fb.reg(f64)
    fb.op('Mul', dst=nthr, a=3, b=b.const('f64', ARB_NEUTRAL_MULT))
    fb.op('JSGte', a=nthr, b=b.const('f64', ARB_NEUTRAL_FLOOR), offset='nu_t')
    fb.op('Mov', dst=nthr, src=b.const('f64', ARB_NEUTRAL_FLOOR))
    fb.label('nu_t')
    fb.op('JSGte', a=4, b=nthr, offset='apply')  # target_tr already tfloor
    fb.op('Mov', dst=target_tr, src=7)
    fb.op('JSGte', a=target_tr, b=tfloor, offset='apply')
    fb.op('Mov', dst=target_tr, src=tfloor)
    fb.op('JAlways', offset='apply')
    # Branch mid-band excess cashout (has_branch, 2.0 <= base_rate < 2.2, !debuffed, stock >= mid threshold)
    fb.label('chk_brn_mid')
    fb.op('JSLt', a=base_rate, b=b.const('f64', ARB_BRN_MID_RATE), offset='set_lo')
    mthr, cthr = fb.reg(f64), fb.reg(f64)
    fb.op('Mul', dst=mthr, a=3, b=b.const('f64', ARB_BRN_MID_TAX_MULT))
    fb.op('JSGte', a=mthr, b=b.const('f64', ARB_BRN_MID_FLOOR), offset='bm_f')
    fb.op('Mov', dst=mthr, src=b.const('f64', ARB_BRN_MID_FLOOR))
    fb.label('bm_f')
    fb.op('JSGte', a=4, b=mthr, offset='set_mid')
    fb.op('Mul', dst=cthr, a=ceil, b=b.const('f64', ARB_BRN_MID_CEIL_FRAC))
    fb.op('JSLt', a=4, b=cthr, offset='set_lo')
    fb.label('set_mid')
    fb.op('Mov', dst=brn_mid_f, src=one_i)
    fb.op('Mov', dst=mode, src=fb.string('mid'))
    fb.op('JAlways', offset='do_low')
    # LOW-rate fixed-point sol_net_ex stockpiler + cap-approach taper
    fb.label('set_lo')
    fb.op('Mov', dst=mode, src=fb.string('lo'))
    fb.label('do_low')
    min_net, sell_need, arb_tr, room, win, taper = (fb.reg(f64) for _ in range(6))
    fb.op('Mov', dst=min_net, src=b.const('f64', ARB_MIN_NET_HIGH))
    fb.op('JSGte', a=free_sol, b=b.const('f64', ARB_FREE_HIGH), offset='mn_ok')
    fb.op('Mov', dst=min_net, src=b.const('f64', ARB_MIN_NET_MID))
    fb.op('JSGte', a=free_sol, b=b.const('f64', ARB_FREE_MID), offset='mn_ok')
    fb.op('Mov', dst=min_net, src=b.const('f64', ARB_MIN_NET_LOW))
    fb.label('mn_ok')
    fb.op('Sub', dst=sell_need, a=min_net, b=sol_net_ex)
    fb.op('JSGt', a=sell_need, b=zero, offset='sn_pos')
    fb.op('Mov', dst=sell_need, src=zero)
    fb.op('JAlways', offset='sn_ok')
    fb.label('sn_pos')
    fb.op('SDiv', dst=sell_need, a=sell_need, b=spi_sol_max)
    fb.label('sn_ok')
    fb.op('Sub', dst=arb_tr, a=one, b=sell_need)
    fb.op('JSLte', a=arb_tr, b=one, offset='at_hi')
    fb.op('Mov', dst=arb_tr, src=one)
    fb.label('at_hi')
    fb.op('JSGte', a=arb_tr, b=tfloor, offset='at_lo')
    fb.op('Mov', dst=arb_tr, src=tfloor)
    fb.label('at_lo')
    fb.op('Sub', dst=room, a=ceil, b=4)
    fb.op('JSGt', a=room, b=zero, offset='tp_pos')
    fb.op('Mov', dst=arb_tr, src=tfloor)
    fb.op('JAlways', offset='tp_ok')
    fb.label('tp_pos')
    fb.op('Mul', dst=win, a=b.const('f64', ARB_TAPER_DAYS), b=raw_spd)
    fb.op('JSGte', a=room, b=win, offset='tp_ok')
    fb.op('SDiv', dst=taper, a=room, b=win)
    fb.op('JSGte', a=taper, b=tfloor, offset='tp_fl')
    fb.op('Mov', dst=taper, src=tfloor)
    fb.label('tp_fl')
    fb.op('JSLte', a=arb_tr, b=taper, offset='tp_ok')
    fb.op('Mov', dst=arb_tr, src=taper)
    fb.label('tp_ok')
    fb.op('JEq', a=brn_mid_f, b=zi, offset='bm_ok')
    mid_cap = fb.reg(f64)
    fb.op('Mov', dst=mid_cap, src=b.const('f64', ARB_BRN_MID_TR))
    fb.op('JSGte', a=mid_cap, b=tfloor, offset='bm_fl')
    fb.op('Mov', dst=mid_cap, src=tfloor)
    fb.label('bm_fl')
    fb.op('JSLte', a=arb_tr, b=mid_cap, offset='bm_ok')
    fb.op('Mov', dst=arb_tr, src=mid_cap)
    fb.label('bm_ok')
    # Solari-liquidity / cash-pressure release (non-debuffed LOW/MID): once silos hold safe tax reserve + buffer,
    # cap keep ratio smoothly when Solari treasury is low, free_sol < 1500, or ex-Spice net is weak (never below tfloor).
    fb.op('JNotEq', a=debuffed, b=zi, offset='liq_ok')
    lq_rsv, lq_sur, lq_cap, lq_t = (fb.reg(f64) for _ in range(4))
    fb.op('Mul', dst=lq_rsv, a=3, b=b.const('f64', ARB_LIQ_TAX_MULT))
    fb.op('JSGte', a=lq_rsv, b=b.const('f64', ARB_LIQ_STOCK_FLOOR), offset='lq_rf')
    fb.op('Mov', dst=lq_rsv, src=b.const('f64', ARB_LIQ_STOCK_FLOOR))
    fb.label('lq_rf')
    fb.op('JSLt', a=4, b=lq_rsv, offset='liq_ok')
    fb.op('Mov', dst=lq_cap, src=one)
    fb.op('JSGte', a=sol, b=b.const('f64', ARB_LIQ_SOL_MID), offset='lq_sol_d')
    fb.op('Sub', dst=lq_t, a=sol, b=b.const('f64', ARB_LIQ_SOL_LOW))
    fb.op('JSGte', a=lq_t, b=zero, offset='lq_t0')
    fb.op('Mov', dst=lq_t, src=zero)
    fb.label('lq_t0')
    fb.op('SDiv', dst=lq_t, a=lq_t, b=b.const('f64', ARB_LIQ_SOL_MID - ARB_LIQ_SOL_LOW))
    fb.op('JSLte', a=lq_t, b=one, offset='lq_t1')
    fb.op('Mov', dst=lq_t, src=one)
    fb.label('lq_t1')
    fb.op('Mul', dst=lq_cap, a=lq_t, b=b.const('f64', ARB_LIQ_TR_MID - ARB_LIQ_TR_LOW))
    fb.op('Add', dst=lq_cap, a=lq_cap, b=b.const('f64', ARB_LIQ_TR_LOW))
    fb.op('Mul', dst=lq_sur, a=3, b=b.const('f64', ARB_LIQ_SURP_MULT))
    fb.op('JSGte', a=lq_sur, b=b.const('f64', ARB_LIQ_SURP_FLOOR), offset='lq_sf')
    fb.op('Mov', dst=lq_sur, src=b.const('f64', ARB_LIQ_SURP_FLOOR))
    fb.label('lq_sf')
    fb.op('JSLt', a=4, b=lq_sur, offset='lq_sol_d')
    fb.op('JSLte', a=lq_cap, b=b.const('f64', ARB_LIQ_TR_LOW), offset='lq_sol_d')
    fb.op('Mov', dst=lq_cap, src=b.const('f64', ARB_LIQ_TR_LOW))
    fb.label('lq_sol_d')
    fb.op('JSLt', a=free_sol, b=b.const('f64', ARB_FREE_HIGH), offset='lq_wk')
    fb.op('JSGte', a=sol_net_ex, b=b.const('f64', ARB_LIQ_NET_WEAK), offset='lq_app')
    fb.label('lq_wk')
    fb.op('JSLte', a=lq_cap, b=b.const('f64', ARB_LIQ_TR_WEAK), offset='lq_app')
    fb.op('Mov', dst=lq_cap, src=b.const('f64', ARB_LIQ_TR_WEAK))
    fb.label('lq_app')
    fb.op('JSGte', a=lq_cap, b=one, offset='liq_ok')
    fb.op('JSGte', a=lq_cap, b=tfloor, offset='lq_fl')
    fb.op('Mov', dst=lq_cap, src=tfloor)
    fb.label('lq_fl')
    fb.op('JSLte', a=arb_tr, b=lq_cap, offset='liq_ok')
    fb.op('Mov', dst=arb_tr, src=lq_cap)
    fb.op('Mov', dst=mode, src=fb.string('liq'))
    fb.label('liq_ok')
    fb.op('Mov', dst=target_tr, src=arb_tr)
    # ---- final Hard Invariant #1 clamp, deadband check, apply & throttled `sparb` log
    fb.label('apply')
    fb.op('Bool', dst=handled, value=True)
    fb.op('JSGte', a=target_tr, b=tfloor, offset='ap_lo')
    fb.op('Mov', dst=target_tr, src=tfloor)
    fb.label('ap_lo')
    fb.op('JSLte', a=target_tr, b=one, offset='ap_hi')
    fb.op('Mov', dst=target_tr, src=one)
    fb.label('ap_hi')
    diff = fb.reg(f64)
    fb.op('Sub', dst=diff, a=target_tr, b=7)
    fb.op('JSGte', a=diff, b=zero, offset='ap_abs')
    fb.op('Sub', dst=diff, a=zero, b=diff)
    fb.label('ap_abs')
    fb.op('JSLt', a=diff, b=b.const('f64', ARB_EPS), offset='end')
    b.call('logic.faction.Contracts.setTradeRatio', 1, target_tr)
    _throttle(fb, b, cx, 'sparb', 0, ARB_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'sparb', [
        ('f', fb.get(0, 'kind')), ('m', mode), ('br%', base_rate), ('er%', eff_rate),
        ('brn', has_brn), ('tr%', 7), ('want%', target_tr), ('flr%', tfloor),
        ('spi', 4), ('ceil', ceil), ('sol', sol), ('snx', sol_net_ex),
    ])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=handled)
    return fb.build()


def emit_spice_arb(fb, b, cx, helpers, fac, cm, st, cost, stock, pd, tax_min, tr, done_lbl, new_ids=None):
    """Call cached `aimod_sparb` for `fac`; jump to `done_lbl` when it handled the ratio (else fall through)."""
    fid = helpers.get('sparb')
    if fid is None:
        fid = build_spice_arb(cx, helpers)
        helpers['sparb'] = fid
        if new_ids is not None:
            new_ids.add(fid)
    ok = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=ok, fun=fid, args=[fac, cm, st, cost, stock, pd, tax_min, tr])
    if done_lbl is not None:
        fb.op('JTrue', cond=ok, offset=done_lbl)
