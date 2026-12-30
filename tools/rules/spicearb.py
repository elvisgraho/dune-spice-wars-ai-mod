"""Smart Spice rate arbitrage and stockpiling (`rules/spicearb.py`), called from `rules/trade.py` `build_spice_hold`.

Engine facts (`data.original.cdb`, `docs/REVERSING.md` "Spice exchange"):
- `Contracts.tradeRatio` (0.0..1.0) is the share of daily raw Spice production KEPT in silos (`0.0` = sell 100%, `1.0` = keep 100%).
- `Main_ChoamBranch` grants `+0.8` flat Solari/Spice ONLY while `SpiceReport.getRate() >= 2.2` and raises Spice cap `3000 -> 6000`.
- `Contracts.getIncoming(Solari) = (1 - effectiveTradeRatio) * getCachedResProd(Spice) * Contracts.getOutValue()`.
- `Contracts.regularUpdate` updates `effectiveTradeRatio` without calling `Faction.updateResource`, so raw `snx` is
  EMA-smoothed (`sparb_snx`, `alpha = 0.25`) and frozen while `|tradeRatio - effectiveTradeRatio| > 0.005` or
  `st.time - sparb_ts < 5.0` s.

Hard Invariant #1: NEVER set `tradeRatio < tax_min` (preserves `build_spice_hold`'s Guild Tax safety floor).
In the final TR_LATE seconds, a solvent faction aims to bank two extra trade units before a harvest interruption.

Regime classification:
- `debuffed = (eff_rate < base_rate - 0.4)` (catches `Res_ControlledMarkets` -1.0 and `Traitor` x0.5).
- HIGH (`!debuffed` and `base_rate >= 2.2`): urgent cashout at peak rate / Branch jackpot (`target_tr = tax_min`).
- LOW (`debuffed` or (`has_branch` and `base_rate < 2.2`) or (`!has_branch` and `base_rate < 2.0`)): stockpile using the
  EMA-smoothed `sol_net_ex` balance with continuous `min_net` ramp (`+60 -> +40` over `free_sol` `800..1800`, keeping a
  positive floor so normal Spice/harvester dips don't drive `sol_net < 0`), cap-approach
  taper, continuous weak-Solari bleed cap (`sol` `900..1700` x `snx` `0..-15`), continuous `m='liq'` release across
  `stock` and `eff_sol = min(sol, free_sol + 400)`, and continuous excess-hoard cap (`stock` `max(1.35*cost, 1800)` ->
  `min(max(1.75*cost, 2700), ceil)`, `sol` `2000..3000`, down to `0.25` regardless of `br < 1.80`); when `has_branch`
  and `!debuffed` and `2.0 <= base_rate < 2.2` and `stock >= max(1.5 * cost, 1400)` or `stock >= 0.75 * ceil`, cap
  `target_tr <= max(tax_min, 0.25)` (`m='mid'`).
- NEUTRAL (`!has_branch`, `2.0 <= base_rate < 2.2`, `!debuffed`): cash out (`tax_min`) once `stock >= max(cost * 1.15, 300)`,
  else hold `max(min(tr, safe_tr), tax_min)` so stale high ratios cannot bleed below `min_net`.

Solari emergency & cap-overflow overrides force cashout (`target_tr = tax_min`) in LOW/NEUTRAL:
- `stock >= stock_ceil` (urgent `cap`), OR latched Schmitt-trigger `emg` (`sparb_emg`: enter on `sol < 600` or
  `free_sol < 1000` with `dbres`/`kit_rsv`/`own_base_siege`/`cp_free >= 12 && sol < 1200`; stay latched until
  `sol >= 1350` AND (`free_sol >= 1400` or no reserve/siege/CP trigger)).
- Non-floor `target_tr` is quantized to 5% (`0.05`) increments; non-urgent moves require `|diff| >= 0.08` and
  `ARB_MOVE_CD = 15.0` s (`sparb_ts`). Urgent bypass (`0.02` eps, no cooldown): `hi`, `emg` entry, `cap`, and
  Hard Invariant #1 (`tr < tfloor - 0.01`).

Row `sparb` (throttled 60 s per faction): `(f, m, br, er, brn, tr, want, flr, spi, ceil, sol, snx)`."""
from rules import bkstate as bks
from rules import reserve
from rules.chbudget import require_economy
from rules.common import FB, RES_CP, RES_SOLARI, B, _global_map, _log_ev, _map_val, _throttle
from rules.solcarry import KIT_SOL_PAD, emit_kit_reserve
from rules.thresholds import CH_FINISH, CH_NONE, TR_LATE, TR_T, TR_UNIT

ARB_LOG_T = 60            # s: `sparb` log throttle per faction
ARB_MIN_SPD = 1.0         # raw Spice/day below which arbitrage skips
ARB_MAX_FALLBACK = 3000.0 # fallback Spice stock cap when getMaxResStock returns null / <= 0
ARB_HIGH_RATE = 2.2       # SpiceReport.getRate() threshold for HIGH cashout & Main_ChoamBranch bonus
ARB_LOW_RATE_NOBRN = 2.0  # SpiceReport.getRate() threshold below which non-Branch factions stockpile
ARB_DEBUFF_GAP = 0.4      # eff_rate < base_rate - this marks a rate debuff (ControlledMarkets / Traitor)
ARB_NEUTRAL_MULT = 1.15   # NEUTRAL cashout threshold multiplier on next tax cost
ARB_NEUTRAL_FLOOR = 300.0 # NEUTRAL cashout minimum stock floor
ARB_SOL_HARD = 600.0      # hard Solari emergency entry floor -> force cashout to tax_min
ARB_SOL_EMG_EXIT = 1350.0 # Solari floor required to exit latched emergency (750-Solari hysteresis)
ARB_FREE_SOL_EMG = 1000.0 # free Solari emergency entry floor when saving/fighting/rebuilding
ARB_FREE_SOL_EMG_EXIT = 1400.0  # free Solari floor to exit latched emergency when reserve/siege active
ARB_CP_FREE_EMG = 12.0    # free CP threshold for army-rebuild cashout (paired with ARB_CP_SOL_EMG)
ARB_CP_SOL_EMG = 1200.0   # Solari cap below which free CP >= ARB_CP_FREE_EMG triggers emergency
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
ARB_FREE_NET_LO = 800.0   # free_sol <= this -> target +60 Solari/day net while stockpiling
ARB_FREE_NET_HI = 1800.0  # free_sol >= this -> target +40 Solari/day net (linear ramp between LO and HI)
ARB_MIN_NET_LOW = 60.0    # Solari/day net floor at free_sol <= ARB_FREE_NET_LO
ARB_MIN_NET_HIGH = 40.0   # Solari/day net safety floor at free_sol >= ARB_FREE_NET_HI (never targets <= 0)
ARB_LIQ_STK_LO_MULT = 1.15    # stock activation ramp start multiplier on tax cost (w_stk = 0)
ARB_LIQ_STK_LO_FLOOR = 500.0  # stock activation ramp start floor (w_stk = 0)
ARB_LIQ_STK_HI_MULT = 1.60    # stock activation ramp full multiplier on tax cost (w_stk = 1)
ARB_LIQ_STK_HI_FLOOR = 1100.0 # stock activation ramp full floor (w_stk = 1)
ARB_LIQ_SOL_LO = 1000.0   # eff_sol <= this -> sol_cap = 0.15
ARB_LIQ_SOL_HI = 2400.0   # eff_sol >= this -> sol_cap = 1.00
ARB_LIQ_RSV_PAD = 400.0   # eff_sol = min(sol, free_sol + 400) so active reserves tighten smoothly
ARB_LIQ_TR_LO = 0.15      # minimum sol_cap at eff_sol <= ARB_LIQ_SOL_LO
ARB_LIQ_BAD_RATE = 1.80   # base_rate below which bad-rate floor applies
ARB_LIQ_BAD_SOL_LO = 1000.0   # sol where bad-rate floor starts ramping from ARB_LIQ_TR_LO
ARB_LIQ_BAD_SOL = 1200.0  # sol at/above which bad-rate sol_cap floor reaches ARB_LIQ_BAD_TR
ARB_LIQ_BAD_TR = 0.45     # minimum sol_cap at br < 1.80 and sol >= 1200
ARB_WEAK_SOL_LO = 900.0   # sol <= this -> full weak-Solari bleeding cap (ARB_WEAK_TR_MIN)
ARB_WEAK_SOL_HI = 1700.0  # sol >= this -> no weak-Solari bleeding cap (continuous ramp LO..HI)
ARB_WEAK_SNX_FULL = 15.0  # ex-Spice Solari bleed (-snx >= this) -> full weight on weak-Solari cap (0 at snx >= 0)
ARB_WEAK_TR_MIN = 0.30    # minimum keep cap when sol <= 900 and snx <= -15 (prevents emg <-> lo bounce)
ARB_HOARD_LO_MULT = 1.35  # excess-hoard ramp start multiplier on tax cost (w_h = 0)
ARB_HOARD_LO_FLOOR = 1800.0   # minimum Spice stock floor for excess-hoard ramp start
ARB_HOARD_HI_MULT = 1.75  # excess-hoard ramp full multiplier on tax cost (w_h = 1, clamped <= ceil)
ARB_HOARD_HI_FLOOR = 2700.0   # minimum Spice stock floor for full excess-hoard cap
ARB_HOARD_SOL_LO = 2000.0 # sol <= this -> full excess-hoard cap weight (w_hsol = 1)
ARB_HOARD_SOL_HI = 3000.0 # sol >= this -> no excess-hoard cap (w_hsol = 0, continuous ramp LO..HI)
ARB_HOARD_TR_MIN = 0.25   # max keep ratio at full excess hoard & sol <= 2000 (regardless of br < 1.80)
ARB_RECALL_SOL = 400.0    # Solari stock below which harvester-recall tfloor cap can engage
ARB_RECALL_NET_TRIG = -50.0   # projected Solari/day at tfloor below which tfloor is capped (prevents recall bankruptcy)
ARB_RECALL_NET_FLOOR = -25.0  # target Solari/day floor held when capping tfloor during transient harvester recalls
ARB_RECALL_REM_D = 3.0    # min days remaining before Guild Tax deadline to allow recall tfloor cap (preserves tax!)
ARB_TAPER_DAYS = 2.0      # days of raw Spice production over which stockpiling tapers into stock_ceil
ARB_QUANT_STEPS = 20.0    # 5% quantization grid (1/20) for non-floor target_tr (floored so sell share rounds up)
ARB_QUANT_EPS = 1e-9      # float tolerance so exact 5% multiples do not floor down a step
ARB_EPS = 0.08            # minimum |target_tr - tr| change for non-urgent modes (lo/liq/mid/nu/deb)
ARB_URGENT_EPS = 0.02     # minimum |target_tr - tr| change for urgent transitions (hi/cap/emg entry)
ARB_FLOOR_TOL = 0.01      # Hard Invariant #1 urgent breach tolerance: tr < tfloor - 0.01
ARB_MOVE_CD = 15.0        # s: per-faction write cooldown for non-urgent slider moves
ARB_SNX_ALPHA = 0.25      # EMA smoothing weight for ex-Spice Solari net
ARB_TR_SETTLE_EPS = 0.005 # freeze snx EMA while |tradeRatio - effectiveTradeRatio| > this
ARB_SNX_FREEZE_T = 5.0    # s: freeze snx EMA for 5s after any slider write
ARB_EMG_MAP = 'sparb_emg' # global ObjectMap: faction -> 1.0 while latched in Solari emergency
ARB_SNX_MAP = 'sparb_snx' # global ObjectMap: faction -> EMA-smoothed ex-Spice Solari net
ARB_TS_MAP = 'sparb_ts'   # global ObjectMap: faction -> st.time of last setTradeRatio write
DBRES_MAP = 'dbres'       # global ObjectMap: faction -> 1.0 while DeployMainBase reserve is active
ARB_CHM_ALERT_D = 30.0    # days: rival CH_FINISH triggering CHOAM-race Spice liquidation (`m='chm'`)
ARB_CHM_ALERT_SH = 0.35   # rival CHOAM share ratio triggering CHOAM-race Spice liquidation (`m='chm'`)
ARB_CHM_CRISIS_SH = 0.45  # rival CHOAM share ratio (with ARB_CHM_CRISIS_D) waiving Guild Tax floor (`tfloor = 0`)
ARB_CHM_CRISIS_D = 10.0   # days: rival CH_FINISH (with ARB_CHM_CRISIS_SH) waiving Guild Tax floor (`tfloor = 0`)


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


def _emit_snx_ema(fb, b, cx, fac, cm, now, raw_spd, eff_rate, zero, one):
    """Compute Solari cash, current `tradeRatio`, max Spice->Solari/day, EMA-smoothed `sol_net_ex` (`sparb_snx`),
    `sparb_ts` map, and elapsed seconds `dt` since last write. Freezes EMA while `|tradeRatio - effectiveTradeRatio|
    > 0.005` or `dt < 5.0` s so stale `getCachedResNetProd(Solari)` after slider moves cannot poison `snx`."""
    f64 = cx.t('f64')
    sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    sol_net = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    cur_tr, eff_tr, spi_sol_max, sell_sh, raw_snx, sol_net_ex, dt, last_ts, tr_gap, delta = (fb.reg(f64) for _ in range(10))
    fb.op('Mov', dst=cur_tr, src=b.field(cm, 'tradeRatio'))
    fb.op('Mov', dst=eff_tr, src=b.field(cm, 'effectiveTradeRatio'))
    fb.op('Mul', dst=spi_sol_max, a=raw_spd, b=eff_rate)
    fb.op('Sub', dst=sell_sh, a=one, b=eff_tr)
    fb.op('Mul', dst=raw_snx, a=sell_sh, b=spi_sol_max)
    fb.op('Sub', dst=raw_snx, a=sol_net, b=raw_snx)
    ts_map = _global_map(fb, b, cx, ARB_TS_MAP)
    fb.op('Mov', dst=dt, src=b.const('f64', 1000000))
    ts_v = b.call('haxe.ds.ObjectMap.get', ts_map, fb.dyn(fac))
    fb.op('JNull', reg=ts_v, offset='snx_ts_ok')
    fb.op('SafeCast', dst=last_ts, src=ts_v)
    fb.op('Sub', dst=dt, a=now, b=last_ts)
    fb.op('JSGte', a=dt, b=zero, offset='snx_ts_ok')
    fb.op('Mov', dst=dt, src=b.const('f64', 1000000))
    fb.label('snx_ts_ok')
    snx_map = _global_map(fb, b, cx, ARB_SNX_MAP)
    snx_v = b.call('haxe.ds.ObjectMap.get', snx_map, fb.dyn(fac))
    fb.op('JNotNull', reg=snx_v, offset='snx_has')
    fb.op('Mov', dst=sol_net_ex, src=raw_snx)
    b.call('haxe.ds.ObjectMap.set', snx_map, fb.dyn(fac), fb.dyn(sol_net_ex))
    fb.op('JAlways', offset='snx_done')
    fb.label('snx_has')
    fb.op('SafeCast', dst=sol_net_ex, src=snx_v)
    fb.op('JSLt', a=dt, b=b.const('f64', ARB_SNX_FREEZE_T), offset='snx_done')
    fb.op('Sub', dst=tr_gap, a=cur_tr, b=eff_tr)
    fb.op('JSGte', a=tr_gap, b=zero, offset='snx_gap_p')
    fb.op('Sub', dst=tr_gap, a=zero, b=tr_gap)
    fb.label('snx_gap_p')
    fb.op('JSGt', a=tr_gap, b=b.const('f64', ARB_TR_SETTLE_EPS), offset='snx_done')
    fb.op('Sub', dst=delta, a=raw_snx, b=sol_net_ex)
    fb.op('Mul', dst=delta, a=delta, b=b.const('f64', ARB_SNX_ALPHA))
    fb.op('Add', dst=sol_net_ex, a=sol_net_ex, b=delta)
    b.call('haxe.ds.ObjectMap.set', snx_map, fb.dyn(fac), fb.dyn(sol_net_ex))
    fb.label('snx_done')
    return sol, sol_net, cur_tr, spi_sol_max, raw_snx, sol_net_ex, ts_map, dt


def _emit_recall_floor_cap(fb, b, cx, rem, sol, raw_snx, spi_sol_max, tfloor, zero, one):
    """Harvester-recall Solari cushion: when `sol < 400`, tax is not imminent (`rem > 3d`), and holding `tfloor`
    would leave `sol_net < -50/d`, cap `tfloor` so enough Spice is sold to hold `sol_net >= -25/d` (clamped >= 0).
    Uses fixed-point `raw_snx` so lowering `tradeRatio` does not oscillate back to `tfloor` on the next tick."""
    f64 = cx.t('f64')
    snet_flr, rcap = fb.reg(f64), fb.reg(f64)
    fb.op('JSGte', a=sol, b=b.const('f64', ARB_RECALL_SOL), offset='rc_ok')
    fb.op('JSLte', a=spi_sol_max, b=zero, offset='rc_ok')
    fb.op('JSLte', a=rem, b=b.const('f64', ARB_RECALL_REM_D * bks.DAY), offset='rc_ok')
    fb.op('Sub', dst=snet_flr, a=one, b=tfloor)
    fb.op('Mul', dst=snet_flr, a=snet_flr, b=spi_sol_max)
    fb.op('Add', dst=snet_flr, a=raw_snx, b=snet_flr)
    fb.op('JSGte', a=snet_flr, b=b.const('f64', ARB_RECALL_NET_TRIG), offset='rc_ok')
    fb.op('Sub', dst=rcap, a=b.const('f64', ARB_RECALL_NET_FLOOR), b=raw_snx)
    fb.op('SDiv', dst=rcap, a=rcap, b=spi_sol_max)
    fb.op('Sub', dst=rcap, a=one, b=rcap)
    fb.op('JSGte', a=rcap, b=zero, offset='rc_lo')
    fb.op('Mov', dst=rcap, src=zero)
    fb.label('rc_lo')
    fb.op('JSGte', a=rcap, b=tfloor, offset='rc_ok')
    fb.op('Mov', dst=tfloor, src=rcap)
    fb.label('rc_ok')


def _emit_late_reserve(fb, b, cx, rem, cost, stock, pd, sol, ceil, tfloor, zero, one):
    """Keep enough of the next trade interval's harvest to cover a small late stock drop.

    The caller already ruled out unreachable taxes and idle harvesters. Only the slider
    uses this margin, so it never prompts a trade or counts against actual tax cover.
    """
    fb.op('JSLte', a=rem, b=zero, offset='late_done')
    fb.op('JSGt', a=rem, b=b.const('f64', TR_LATE), offset='late_done')
    fb.op('JSLte', a=cost, b=zero, offset='late_done')
    fb.op('JSGte', a=stock, b=ceil, offset='late_done')
    gap, harvest, pad = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pad, src=b.const('f64', 2 * TR_UNIT))
    fb.op('JSGte', a=sol, b=b.const('f64', ARB_SOL_HARD), offset='late_pad_ok')
    # Even below ARB_SOL_HARD, keep a 5-Spice anti-drift cushion so sub-1 Spice drift or a late recall cannot miss tax
    fb.op('Mov', dst=pad, src=b.const('f64', 5.0))
    fb.label('late_pad_ok')
    fb.op('Add', dst=gap, a=cost, b=pad)
    fb.op('Sub', dst=gap, a=gap, b=stock)
    fb.op('JSLte', a=gap, b=zero, offset='late_done')
    fb.op('Mov', dst=harvest, src=b.const('f64', TR_T))
    fb.op('JSGte', a=rem, b=harvest, offset='late_interval')
    fb.op('Mov', dst=harvest, src=rem)
    fb.label('late_interval')
    fb.op('Mul', dst=harvest, a=pd, b=harvest)
    fb.op('SDiv', dst=gap, a=gap, b=harvest)
    fb.op('JSLte', a=gap, b=tfloor, offset='late_done')
    fb.op('Mov', dst=tfloor, src=one)
    fb.op('JSGte', a=gap, b=one, offset='late_done')
    fb.op('Mov', dst=tfloor, src=gap)
    fb.label('late_done')


def _emit_choam_race(fb, b, cx, fac, st, rem, tfloor, zero, zi, one_i):
    """Scan living rivals' `CH_FINISH` and `choamMarket.getFactionSharesRatio` (when Economy victory is enabled and
    market is open): returns i32 `chm_alert` (1 when any rival has `eta <= 30d` or `sh >= 35%`), and waives `tfloor`
    to `0.0` on existential CHOAM crisis (`eta < rem / DAY`, or `sh >= 45%` and `eta <= 10d`)."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    chm_alert, chm_crisis, ci = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    rem_d, csh, cdl = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    cand = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=chm_alert, src=zi)
    fb.op('Mov', dst=chm_crisis, src=zi)
    fb.op('Mov', dst=ci, src=zi)
    fb.op('Null', dst=cand)
    fb.op('Mov', dst=csh, src=zero)
    fb.op('Mov', dst=cdl, src=b.const('f64', CH_NONE))
    fb.op('SDiv', dst=rem_d, a=rem, b=b.const('f64', bks.DAY))
    require_economy(fb, b, cx, st, 'chm_done')
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset='chm_done')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset='chm_done')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='chm_done')
    finm = _global_map(fb, b, cx, CH_FINISH)
    b.loop_head('chm_lp')
    fb.op('JSGte', a=ci, b=b.field(facs, 'length'), offset='chm_done')
    fb.op('Mov', dst=cand, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, ci), 'ent.Faction'))
    fb.op('Incr', dst=ci)
    fb.op('JNull', reg=cand, offset='chm_lp')
    fb.op('JEq', a=cand, b=fac, offset='chm_lp')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', cand), offset='chm_lp')
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', mkt, cand), offset='chm_lp')
    fb.op('Mov', dst=csh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, cand))
    fb.op('Mov', dst=cdl, src=b.const('f64', CH_NONE))
    _map_val(fb, b, cx, finm, cand, 'chm_noeta', dst=cdl)
    fb.label('chm_noeta')
    fb.op('JSLte', a=cdl, b=b.const('f64', ARB_CHM_ALERT_D), offset='chm_al')
    fb.op('JSLt', a=csh, b=b.const('f64', ARB_CHM_ALERT_SH), offset='chm_cr')
    fb.label('chm_al')
    fb.op('Mov', dst=chm_alert, src=one_i)
    fb.label('chm_cr')
    fb.op('JSLt', a=cdl, b=rem_d, offset='chm_setc')
    fb.op('JSLt', a=csh, b=b.const('f64', ARB_CHM_CRISIS_SH), offset='chm_lp')
    fb.op('JSGt', a=cdl, b=b.const('f64', ARB_CHM_CRISIS_D), offset='chm_lp')
    fb.label('chm_setc')
    fb.op('Mov', dst=chm_crisis, src=one_i)
    fb.op('Mov', dst=chm_alert, src=one_i)
    fb.op('JAlways', offset='chm_lp')
    fb.label('chm_done')
    fb.op('JEq', a=chm_crisis, b=zi, offset='chm_end')
    fb.op('Mov', dst=tfloor, src=zero)
    fb.label('chm_end')
    return chm_alert


def _emit_emg_check(fb, b, cx, fac, sol, free_sol, kit_rsv, mode, urgent, zero, one, zi, one_i, apply_lbl):
    """Latched Schmitt-trigger Solari emergency (`sparb_emg`): enter on `sol < 600` or (`free_sol < 1000` with
    reserve/siege/CP trigger); stay latched until `sol >= 1350` AND (`free_sol >= 1400` or no reserve/siege trigger).
    Sets `mode = 'emg'`, marks `urgent = 1` on fresh entry only, and jumps to `apply_lbl` when active."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    emg_map = _global_map(fb, b, cx, ARB_EMG_MAP)
    was_emg = fb.reg(i32)
    sol_thr, fsol_thr = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=was_emg, src=zi)
    fb.op('Mov', dst=sol_thr, src=b.const('f64', ARB_SOL_HARD))
    fb.op('Mov', dst=fsol_thr, src=b.const('f64', ARB_FREE_SOL_EMG))
    emg_v = b.call('haxe.ds.ObjectMap.get', emg_map, fb.dyn(fac))
    fb.op('JNull', reg=emg_v, offset='emg_thr_ok')
    fb.op('Mov', dst=was_emg, src=one_i)
    fb.op('Mov', dst=sol_thr, src=b.const('f64', ARB_SOL_EMG_EXIT))
    fb.op('Mov', dst=fsol_thr, src=b.const('f64', ARB_FREE_SOL_EMG_EXIT))
    fb.label('emg_thr_ok')
    fb.op('JSLt', a=sol, b=sol_thr, offset='do_emg')
    fb.op('JSGte', a=free_sol, b=fsol_thr, offset='emg_clear')
    dbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, DBRES_MAP), fb.dyn(fac))
    fb.op('JNotNull', reg=dbv, offset='do_emg')
    fb.op('JSGt', a=kit_rsv, b=zero, offset='do_emg')
    fb.op('JSGte', a=sol, b=b.const('f64', ARB_CP_SOL_EMG), offset='emg_chk_sg')
    cp_free = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_CP))
    fb.op('JSGte', a=cp_free, b=b.const('f64', ARB_CP_FREE_EMG), offset='do_emg')
    fb.label('emg_chk_sg')
    bks.own_base_siege(fb, b, cx, fac, 'do_emg')
    fb.label('emg_clear')
    fb.op('JEq', a=was_emg, b=zi, offset='not_emg')
    b.call('haxe.ds.ObjectMap.remove', emg_map, fb.dyn(fac))
    fb.op('JAlways', offset='not_emg')
    fb.label('do_emg')
    fb.op('Mov', dst=mode, src=fb.string('emg'))
    fb.op('JNotEq', a=was_emg, b=zi, offset=apply_lbl)
    b.call('haxe.ds.ObjectMap.set', emg_map, fb.dyn(fac), fb.dyn(one))
    fb.op('Mov', dst=urgent, src=one_i)
    fb.op('JAlways', offset=apply_lbl)
    fb.label('not_emg')


def _emit_liq_cap(fb, b, cx, cost, stock, base_rate, sol, free_sol, debuffed, tfloor, arb_tr, mode, zero, one, zi):
    """Continuous Solari-liquidity release (`m='liq'`): smoothly blends `sol_cap` (0.15 at `eff_sol <= 1000` -> 1.00 at
    `eff_sol >= 2400`, with bad-rate floor >= 0.45 at `br < 1.80` & `sol >= 1200`) by stock activation weight `w_stk`
    (0 at `stock <= max(1.15*cost, 500)` -> 1 at `stock >= max(1.60*cost, 1100)`), respecting Hard Invariant #1."""
    f64 = cx.t('f64')
    fb.op('JNotEq', a=debuffed, b=zi, offset='liq_ok')
    stk_lo, stk_hi, stk_span, w_stk, eff_sol, t_sol, sol_cap, bad_flr, lq_cap = (fb.reg(f64) for _ in range(9))
    fb.op('Mul', dst=stk_lo, a=cost, b=b.const('f64', ARB_LIQ_STK_LO_MULT))
    fb.op('JSGte', a=stk_lo, b=b.const('f64', ARB_LIQ_STK_LO_FLOOR), offset='lq_slo')
    fb.op('Mov', dst=stk_lo, src=b.const('f64', ARB_LIQ_STK_LO_FLOOR))
    fb.label('lq_slo')
    fb.op('JSLte', a=stock, b=stk_lo, offset='liq_ok')
    fb.op('Mul', dst=stk_hi, a=cost, b=b.const('f64', ARB_LIQ_STK_HI_MULT))
    fb.op('JSGte', a=stk_hi, b=b.const('f64', ARB_LIQ_STK_HI_FLOOR), offset='lq_shi')
    fb.op('Mov', dst=stk_hi, src=b.const('f64', ARB_LIQ_STK_HI_FLOOR))
    fb.label('lq_shi')
    fb.op('Sub', dst=stk_span, a=stk_hi, b=stk_lo)
    fb.op('JSLte', a=stk_span, b=zero, offset='liq_ok')
    fb.op('Sub', dst=w_stk, a=stock, b=stk_lo)
    fb.op('SDiv', dst=w_stk, a=w_stk, b=stk_span)
    fb.op('JSLte', a=w_stk, b=one, offset='lq_ws1')
    fb.op('Mov', dst=w_stk, src=one)
    fb.label('lq_ws1')
    # eff_sol = min(sol, free_sol + 400.0) so active reserves tighten smoothly with zero discontinuity
    fb.op('Add', dst=eff_sol, a=free_sol, b=b.const('f64', ARB_LIQ_RSV_PAD))
    fb.op('JSLte', a=eff_sol, b=sol, offset='lq_es')
    fb.op('Mov', dst=eff_sol, src=sol)
    fb.label('lq_es')
    fb.op('Sub', dst=t_sol, a=eff_sol, b=b.const('f64', ARB_LIQ_SOL_LO))
    fb.op('JSGte', a=t_sol, b=zero, offset='lq_ts0')
    fb.op('Mov', dst=t_sol, src=zero)
    fb.label('lq_ts0')
    fb.op('SDiv', dst=t_sol, a=t_sol, b=b.const('f64', ARB_LIQ_SOL_HI - ARB_LIQ_SOL_LO))
    fb.op('JSLte', a=t_sol, b=one, offset='lq_ts1')
    fb.op('Mov', dst=t_sol, src=one)
    fb.label('lq_ts1')
    fb.op('Mul', dst=sol_cap, a=t_sol, b=b.const('f64', 1.0 - ARB_LIQ_TR_LO))
    fb.op('Add', dst=sol_cap, a=sol_cap, b=b.const('f64', ARB_LIQ_TR_LO))
    # Very bad rates (br < 1.80): ramp sol_cap floor continuously 0.15@1000 -> 0.45@1200+ so we don't dump 85% at 1.5
    fb.op('JSGte', a=base_rate, b=b.const('f64', ARB_LIQ_BAD_RATE), offset='lq_bd_ok')
    fb.op('Sub', dst=bad_flr, a=sol, b=b.const('f64', ARB_LIQ_BAD_SOL_LO))
    fb.op('JSGte', a=bad_flr, b=zero, offset='lq_bd0')
    fb.op('Mov', dst=bad_flr, src=zero)
    fb.label('lq_bd0')
    fb.op('SDiv', dst=bad_flr, a=bad_flr, b=b.const('f64', ARB_LIQ_BAD_SOL - ARB_LIQ_BAD_SOL_LO))
    fb.op('JSLte', a=bad_flr, b=one, offset='lq_bd1')
    fb.op('Mov', dst=bad_flr, src=one)
    fb.label('lq_bd1')
    fb.op('Mul', dst=bad_flr, a=bad_flr, b=b.const('f64', ARB_LIQ_BAD_TR - ARB_LIQ_TR_LO))
    fb.op('Add', dst=bad_flr, a=bad_flr, b=b.const('f64', ARB_LIQ_TR_LO))
    fb.op('JSGte', a=sol_cap, b=bad_flr, offset='lq_bd_ok')
    fb.op('Mov', dst=sol_cap, src=bad_flr)
    fb.label('lq_bd_ok')
    # Blend: lq_cap = 1.0 - w_stk * (1.0 - sol_cap)
    fb.op('Sub', dst=lq_cap, a=one, b=sol_cap)
    fb.op('Mul', dst=lq_cap, a=w_stk, b=lq_cap)
    fb.op('Sub', dst=lq_cap, a=one, b=lq_cap)
    fb.op('JSGte', a=lq_cap, b=one, offset='liq_ok')
    fb.op('JSGte', a=lq_cap, b=tfloor, offset='lq_fl')
    fb.op('Mov', dst=lq_cap, src=tfloor)
    fb.label('lq_fl')
    fb.op('JSLte', a=arb_tr, b=lq_cap, offset='liq_ok')
    fb.op('Mov', dst=arb_tr, src=lq_cap)
    fb.op('Mov', dst=mode, src=fb.string('liq'))
    fb.label('liq_ok')


def _emit_weak_sol_cap(fb, b, cx, sol, sol_net_ex, debuffed, tfloor, arb_tr, zero, one, zi):
    """Continuous weak-Solari bleeding cap: when `!debuffed`, `sol < 1700`, and EMA `sol_net_ex < 0`, smoothly ramps
    max keep ratio from `1.0` down to `0.30` (at `sol <= 900` & `snx <= -15`), strictly `>= tfloor`. Stops `m='lo'`
    from snapping to 80–90% right after exiting `emg` when high late-game Spice output makes `+40`/d `min_net` tiny."""
    f64 = cx.t('f64')
    fb.op('JNotEq', a=debuffed, b=zi, offset='ws_ok')
    fb.op('JSGte', a=sol, b=b.const('f64', ARB_WEAK_SOL_HI), offset='ws_ok')
    fb.op('JSGte', a=sol_net_ex, b=zero, offset='ws_ok')
    w_sol, w_neg, weak_cap = (fb.reg(f64) for _ in range(3))
    fb.op('Sub', dst=w_sol, a=b.const('f64', ARB_WEAK_SOL_HI), b=sol)
    fb.op('SDiv', dst=w_sol, a=w_sol, b=b.const('f64', ARB_WEAK_SOL_HI - ARB_WEAK_SOL_LO))
    fb.op('JSLte', a=w_sol, b=one, offset='ws_s1')
    fb.op('Mov', dst=w_sol, src=one)
    fb.label('ws_s1')
    fb.op('Sub', dst=w_neg, a=zero, b=sol_net_ex)
    fb.op('SDiv', dst=w_neg, a=w_neg, b=b.const('f64', ARB_WEAK_SNX_FULL))
    fb.op('JSLte', a=w_neg, b=one, offset='ws_n1')
    fb.op('Mov', dst=w_neg, src=one)
    fb.label('ws_n1')
    fb.op('Mul', dst=weak_cap, a=w_sol, b=w_neg)
    fb.op('Mul', dst=weak_cap, a=weak_cap, b=b.const('f64', 1.0 - ARB_WEAK_TR_MIN))
    fb.op('Sub', dst=weak_cap, a=one, b=weak_cap)
    fb.op('JSGte', a=weak_cap, b=tfloor, offset='ws_fl')
    fb.op('Mov', dst=weak_cap, src=tfloor)
    fb.label('ws_fl')
    fb.op('JSLte', a=arb_tr, b=weak_cap, offset='ws_ok')
    fb.op('Mov', dst=arb_tr, src=weak_cap)
    fb.label('ws_ok')


def _emit_hoard_cap(fb, b, cx, cost, stock, ceil, sol, debuffed, tfloor, arb_tr, mode, zero, one, zi):
    """Continuous excess-hoard cap (overrides `br < 1.80` floor): when `!debuffed`, `sol < 3000`, and `stock` exceeds
    `max(1.35 * cost, 1800)`, smoothly ramps max keep ratio from `1.0` down to `0.25` by `min(max(1.75 * cost, 2700),
    ceil)` (weighted `1 -> 0` over `sol` `2000..3000`), strictly `>= tfloor`, preventing multi-tax unmonetized hoarding."""
    f64 = cx.t('f64')
    fb.op('JNotEq', a=debuffed, b=zi, offset='hd_ok')
    fb.op('JSGte', a=sol, b=b.const('f64', ARB_HOARD_SOL_HI), offset='hd_ok')
    h_lo, h_hi, h_span, w_h, w_hsol, h_cap = (fb.reg(f64) for _ in range(6))
    fb.op('Mul', dst=h_lo, a=cost, b=b.const('f64', ARB_HOARD_LO_MULT))
    fb.op('JSGte', a=h_lo, b=b.const('f64', ARB_HOARD_LO_FLOOR), offset='hd_lo')
    fb.op('Mov', dst=h_lo, src=b.const('f64', ARB_HOARD_LO_FLOOR))
    fb.label('hd_lo')
    fb.op('JSLte', a=stock, b=h_lo, offset='hd_ok')
    fb.op('Mul', dst=h_hi, a=cost, b=b.const('f64', ARB_HOARD_HI_MULT))
    fb.op('JSGte', a=h_hi, b=b.const('f64', ARB_HOARD_HI_FLOOR), offset='hd_hi')
    fb.op('Mov', dst=h_hi, src=b.const('f64', ARB_HOARD_HI_FLOOR))
    fb.label('hd_hi')
    fb.op('JSLte', a=h_hi, b=ceil, offset='hd_cl')
    fb.op('Mov', dst=h_hi, src=ceil)
    fb.label('hd_cl')
    fb.op('Sub', dst=h_span, a=h_hi, b=h_lo)
    fb.op('JSLte', a=h_span, b=zero, offset='hd_ok')
    fb.op('Sub', dst=w_h, a=stock, b=h_lo)
    fb.op('SDiv', dst=w_h, a=w_h, b=h_span)
    fb.op('JSLte', a=w_h, b=one, offset='hd_w1')
    fb.op('Mov', dst=w_h, src=one)
    fb.label('hd_w1')
    fb.op('Sub', dst=w_hsol, a=b.const('f64', ARB_HOARD_SOL_HI), b=sol)
    fb.op('SDiv', dst=w_hsol, a=w_hsol, b=b.const('f64', ARB_HOARD_SOL_HI - ARB_HOARD_SOL_LO))
    fb.op('JSLte', a=w_hsol, b=one, offset='hd_s1')
    fb.op('Mov', dst=w_hsol, src=one)
    fb.label('hd_s1')
    fb.op('Mul', dst=h_cap, a=w_h, b=w_hsol)
    fb.op('Mul', dst=h_cap, a=h_cap, b=b.const('f64', 1.0 - ARB_HOARD_TR_MIN))
    fb.op('Sub', dst=h_cap, a=one, b=h_cap)
    fb.op('JSGte', a=h_cap, b=tfloor, offset='hd_fl')
    fb.op('Mov', dst=h_cap, src=tfloor)
    fb.label('hd_fl')
    fb.op('JSLte', a=arb_tr, b=h_cap, offset='hd_ok')
    fb.op('Mov', dst=arb_tr, src=h_cap)
    fb.op('Mov', dst=mode, src=fb.string('liq'))
    fb.label('hd_ok')


def build_spice_arb(cx, helpers):
    """Standalone HL helper `aimod_sparb(fac, cm, st, cost, stock, pd, tax_min, rem) -> bool`.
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
    # ---- Solari cash, reserves, free Solari, and EMA-smoothed ex-Spice Solari net
    now = fb.reg(f64)
    fb.op('Mov', dst=now, src=b.field(2, 'time'))
    sol, sol_net, cur_tr, spi_sol_max, raw_snx, sol_net_ex, ts_map, dt = _emit_snx_ema(fb, b, cx, 0, 1, now, raw_spd, eff_rate, zero, one)
    _emit_recall_floor_cap(fb, b, cx, 7, sol, raw_snx, spi_sol_max, tfloor, zero, one)
    _emit_late_reserve(fb, b, cx, 7, 3, 4, 5, sol, ceil, tfloor, zero, one)
    chm_alert = _emit_choam_race(fb, b, cx, 0, 2, 7, tfloor, zero, zi, one_i)
    sres, hsol, kit_rsv, free_sol = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=sres, src=zero)
    ctl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctl, offset='sres_ok')
    rm = b.field(ctl, 'resourceManager')
    fb.op('JNull', reg=rm, offset='sres_ok')
    fb.op('Mov', dst=sres, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, fb.string('Solari'), b.const('i32', -1)))
    fb.label('sres_ok')
    reserve.held(fb, b, cx, 0, 'Solari', hsol)
    emit_kit_reserve(fb, b, cx, 0, now, kit_rsv, pad=KIT_SOL_PAD, state=2)
    fb.op('Sub', dst=free_sol, a=sol, b=sres)
    fb.op('Sub', dst=free_sol, a=free_sol, b=hsol)
    fb.op('Sub', dst=free_sol, a=free_sol, b=kit_rsv)
    fb.op('JSGte', a=free_sol, b=zero, offset='fsol_ok')
    fb.op('Mov', dst=free_sol, src=zero)
    fb.label('fsol_ok')
    # ---- regime decision: HIGH -> Cap -> Latched Solari Emergency -> LOW / NEUTRAL
    target_tr = fb.reg(f64)
    mode = fb.reg(string)
    urgent = fb.reg(i32)
    fb.op('Mov', dst=target_tr, src=tfloor)
    fb.op('Mov', dst=mode, src=fb.string('hi'))
    fb.op('Mov', dst=urgent, src=zi)
    fb.op('JNotEq', a=debuffed, b=zi, offset='not_hi')
    fb.op('JSLt', a=base_rate, b=b.const('f64', ARB_HIGH_RATE), offset='not_hi')
    fb.op('Mov', dst=urgent, src=one_i)
    fb.op('JAlways', offset='apply')
    fb.label('not_hi')
    # CHOAM race alert / crisis -> urgent cashout to tfloor (0.0 on existential crisis)
    fb.op('JEq', a=chm_alert, b=zi, offset='not_chm')
    fb.op('Mov', dst=mode, src=fb.string('chm'))
    fb.op('Mov', dst=urgent, src=one_i)
    fb.op('JAlways', offset='apply')
    fb.label('not_chm')
    # Cap-overflow override -> urgent cashout
    fb.op('JSLt', a=4, b=ceil, offset='not_cap')
    fb.op('Mov', dst=mode, src=fb.string('cap'))
    fb.op('Mov', dst=urgent, src=one_i)
    fb.op('JAlways', offset='apply')
    fb.label('not_cap')
    # Latched Solari emergency Schmitt trigger -> force cashout (urgent on fresh entry)
    _emit_emg_check(fb, b, cx, 0, sol, free_sol, kit_rsv, mode, urgent, zero, one, zi, one_i, 'apply')
    # Continuous min_net safety floor (+60 at free_sol <= 800 -> +40 at free_sol >= 1800) & solvency keep ceiling
    min_net, sell_need, safe_tr = (fb.reg(f64) for _ in range(3))
    fb.op('Sub', dst=min_net, a=b.const('f64', ARB_FREE_NET_HI), b=free_sol)
    fb.op('JSGte', a=min_net, b=zero, offset='mn_lo')
    fb.op('Mov', dst=min_net, src=zero)
    fb.label('mn_lo')
    fb.op('SDiv', dst=min_net, a=min_net, b=b.const('f64', ARB_FREE_NET_HI - ARB_FREE_NET_LO))
    fb.op('JSLte', a=min_net, b=one, offset='mn_hi')
    fb.op('Mov', dst=min_net, src=one)
    fb.label('mn_hi')
    fb.op('Mul', dst=min_net, a=min_net, b=b.const('f64', ARB_MIN_NET_LOW - ARB_MIN_NET_HIGH))
    fb.op('Add', dst=min_net, a=min_net, b=b.const('f64', ARB_MIN_NET_HIGH))
    fb.op('Sub', dst=sell_need, a=min_net, b=sol_net_ex)
    fb.op('JSGt', a=sell_need, b=zero, offset='sn_pos')
    fb.op('Mov', dst=sell_need, src=zero)
    fb.op('JAlways', offset='sn_ok')
    fb.label('sn_pos')
    fb.op('SDiv', dst=sell_need, a=sell_need, b=spi_sol_max)
    fb.label('sn_ok')
    fb.op('Sub', dst=safe_tr, a=one, b=sell_need)
    fb.op('JSLte', a=safe_tr, b=one, offset='at_hi')
    fb.op('Mov', dst=safe_tr, src=one)
    fb.label('at_hi')
    fb.op('JSGte', a=safe_tr, b=tfloor, offset='at_lo')
    fb.op('Mov', dst=safe_tr, src=tfloor)
    fb.label('at_lo')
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
    fb.op('Mov', dst=target_tr, src=cur_tr)
    fb.op('JSLte', a=target_tr, b=safe_tr, offset='nu_sf')
    fb.op('Mov', dst=target_tr, src=safe_tr)
    fb.label('nu_sf')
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
    arb_tr, room, win, taper = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=arb_tr, src=safe_tr)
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
    _emit_weak_sol_cap(fb, b, cx, sol, sol_net_ex, debuffed, tfloor, arb_tr, zero, one, zi)
    _emit_liq_cap(fb, b, cx, 3, 4, base_rate, sol, free_sol, debuffed, tfloor, arb_tr, mode, zero, one, zi)
    _emit_hoard_cap(fb, b, cx, 3, 4, ceil, sol, debuffed, tfloor, arb_tr, mode, zero, one, zi)
    fb.op('Mov', dst=target_tr, src=arb_tr)
    # ---- final Hard Invariant #1 clamp, 5% quantization (non-floor), deadband/cooldown & throttled `sparb` log
    fb.label('apply')
    fb.op('Bool', dst=handled, value=True)
    fb.op('JSGte', a=target_tr, b=tfloor, offset='ap_lo')
    fb.op('Mov', dst=target_tr, src=tfloor)
    fb.label('ap_lo')
    fb.op('JSLte', a=target_tr, b=one, offset='ap_hi')
    fb.op('Mov', dst=target_tr, src=one)
    fb.label('ap_hi')
    fb.op('JSLte', a=target_tr, b=tfloor, offset='ap_qok')
    q_f, q_i = fb.reg(f64), fb.reg(i32)
    fb.op('Mul', dst=q_f, a=target_tr, b=b.const('f64', ARB_QUANT_STEPS))
    fb.op('Add', dst=q_f, a=q_f, b=b.const('f64', ARB_QUANT_EPS))
    fb.op('ToInt', dst=q_i, src=q_f)
    fb.op('ToSFloat', dst=q_f, src=q_i)
    fb.op('SDiv', dst=target_tr, a=q_f, b=b.const('f64', ARB_QUANT_STEPS))
    fb.op('JSGte', a=target_tr, b=tfloor, offset='ap_qlo')
    fb.op('Mov', dst=target_tr, src=tfloor)
    fb.label('ap_qlo')
    fb.op('JSLte', a=target_tr, b=one, offset='ap_qok')
    fb.op('Mov', dst=target_tr, src=one)
    fb.label('ap_qok')
    diff, flr_chk = fb.reg(f64), fb.reg(f64)
    fb.op('Sub', dst=diff, a=target_tr, b=cur_tr)
    fb.op('JSGte', a=diff, b=zero, offset='ap_abs')
    fb.op('Sub', dst=diff, a=zero, b=diff)
    fb.label('ap_abs')
    # Hard Invariant #1 urgent breach (cur_tr < tfloor - 0.01): bypass cooldown & deadband
    fb.op('Sub', dst=flr_chk, a=tfloor, b=b.const('f64', ARB_FLOOR_TOL))
    fb.op('JSLt', a=cur_tr, b=flr_chk, offset='ap_wr')
    # Urgent transition (hi / cap / emg entry): bypass cooldown, use 0.02 eps
    fb.op('JEq', a=urgent, b=zi, offset='ap_nonu')
    fb.op('JSLt', a=diff, b=b.const('f64', ARB_URGENT_EPS), offset='end')
    fb.op('JAlways', offset='ap_wr')
    # Non-urgent modes: if live sol_net < 0 and lowering keep ratio (selling more), allow 2% eps / 5s rescue
    fb.label('ap_nonu')
    fb.op('JSGte', a=sol_net, b=zero, offset='ap_std')
    fb.op('JSGte', a=target_tr, b=cur_tr, offset='ap_std')
    fb.op('JSLt', a=diff, b=b.const('f64', ARB_URGENT_EPS), offset='end')
    fb.op('JSLt', a=dt, b=b.const('f64', ARB_SNX_FREEZE_T), offset='end')
    fb.op('JAlways', offset='ap_wr')
    fb.label('ap_std')
    fb.op('JSLt', a=diff, b=b.const('f64', ARB_EPS), offset='end')
    fb.op('JSLt', a=dt, b=b.const('f64', ARB_MOVE_CD), offset='end')
    fb.label('ap_wr')
    b.call('logic.faction.Contracts.setTradeRatio', 1, target_tr)
    b.call('haxe.ds.ObjectMap.set', ts_map, fb.dyn(0), fb.dyn(now))
    _throttle(fb, b, cx, 'sparb', 0, ARB_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'sparb', [
        ('f', fb.get(0, 'kind')), ('m', mode), ('br%', base_rate), ('er%', eff_rate),
        ('brn', has_brn), ('tr%', cur_tr), ('want%', target_tr), ('flr%', tfloor),
        ('spi', 4), ('ceil', ceil), ('sol', sol), ('snx', sol_net_ex),
    ])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=handled)
    return fb.build()


def emit_spice_arb(fb, b, cx, helpers, fac, cm, st, cost, stock, pd, tax_min, rem, done_lbl, new_ids=None):
    """Call cached `aimod_sparb` for `fac`; jump to `done_lbl` when it handled the ratio (else fall through)."""
    fid = helpers.get('sparb')
    if fid is None:
        fid = build_spice_arb(cx, helpers)
        helpers['sparb'] = fid
        if new_ids is not None:
            new_ids.add(fid)
    ok = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=ok, fun=fid, args=[fac, cm, st, cost, stock, pd, tax_min, rem])
    if done_lbl is not None:
        fb.op('JTrue', cond=ok, offset=done_lbl)
