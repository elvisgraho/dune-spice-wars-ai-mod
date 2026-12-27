"""CHOAM market observer and the per-faction finish estimate (docs/AI-POLICY.md; docs/REVERSING.md "CHOAM
market" has the engine trace behind every number here) and the one purchase verb, `_stake_buy` (below: row `chbuy`).

One pass per CH_T game seconds (one for all factions, whichever AIMilitary controller ticks first), only while the
market is open. For each living faction it reads the share count and its ratio (`getFactionSharesRatio` = resource 46
/ `totalShares`, so the open pool and the Minor Houses sit in the denominator), the legal quote (`getShareBuyPrice`
= `sharePrice` x 1.4 x the faction's buy ratio, one price for the whole lot), the buy cooldown left
(`getTimeToNextTransaction`), the refusal reason a CH_LOT-share buy would get now (`checkBuyShares`, side-effect free),
Solari stock / net rate / the vanilla AI's reserved Solari, and estimates when this faction could hold more than half.

Row `choam` (f, why, sh, bp, tot, open, mh, qb, qs, cd, can, sol, sres, soln, need, eta, lim): written when a faction's
shares change (why buy / sell), the total changes (gen: a share generation at a spice report, or a defeat), the
refusal reason changes (chk), the faction is first seen (seed), or CH_BEAT s passed (beat). `bp` is the ratio in
basis points, `qb` / `qs` the buy / sell quote per share x 100, `cd` the buy cooldown left in game seconds, `can` the
`EReason` index of the CH_LOT buy check (tools/ereason.json; 1 = Success), `sres` the Solari the vanilla AI has
reserved (0 for a human), `need` the shares still to buy, `eta` the estimate in days (CH_NONE = none in sight), `lim`
what bounds it. `can` is the refusal reason of a CH_LOT (20) buy, the lot vanilla tries; `can5` the same check for the standard small lot
(CH_BUY_LOT, the pool when it holds fewer; a refusal of 20 says nothing about 5). Realized changes since the faction's previous pass:
`dsh` shares, `dtot` total, `dopn` pool, `dsol` Solari, `dk` their kind (buy / sale / dil = CHOAMDilution: shares and total both down /
tot = only the total moved / none); a Portfolio Scrutiny council trait shows as can / can5 BlockedBy (EReason 8) and `qs` 0 (a sale
then pays Hegemony, not Solari: `dsol` stays 0). Row `chtx` (see `_txn_rows`): one per settled transaction from the engine's own
record, with the lot, price and source (mod / ai / human). The `call` rows of `buyShares` / `sellShares` (testbed/ailog.json) cannot
carry this: vanilla's checkCHOAMShares reaches them through virtual dispatch (no direct call site, `trace` skips them).

The estimate is the faction's CAPABILITY, not its intent (vanilla's AI buys 20 shares only from a Solari surplus and
never aims at 50%): days = max of three limits for the shares k still needed to pass 0.5 x the diluted total:
  money  cost(k) = k x quote x (1 + CH_IMPACT x k / total) against Solari stock + public smoothed net rate (`chne`,
         CH_NET_EMA_D-day EMA of `getCachedResNetProd`, no private reserves or `solema`) x days (published `chfin`;
         when the holder already holds >= CH_GROW_BP shares, linear money-limit days are divided by the bounded economy
         growth factor min(CH_GROW_CAP, 1 + CH_GROW_HALF x dm_lin) to counter late-game income scaling and EMA lag;
         private reservations `sres` and `reserve.held` apply to the buyer's budget and full-block test);
  cd     buy cooldown left + k x CH_SAME_CD_D / total (the same-direction cooldown is 25 days x qty / total);
  pool   shares beyond `openShares`: when `openShares >= CH_LOT`, up to `minorHousesShares` release from Minor Houses +
         share generation at `(CH_MH_RELEASE_D + CH_GEN_D) x total` per day (decompiled `ChoamMarket.minorHousesSales`
         f@14266), any remainder beyond `openShares + minorHousesShares` at `CH_GEN_D x total` per day; when
         `openShares < CH_LOT` (cannot fill a single 20-share vanilla lot now), generation rate `CH_GEN_D x total` only.
Two passes (the total grows by CH_GEN_D per day). The competition (maps chcap / chtake, limit `held`): active rival buyers
(holders with >= CH_RIVAL_MIN of the total, uniform across AIs and humans) bounded by their cash + public smoothed income over
this faction's own finish horizon `d` days, their buy cooldown over `d` days, and market supply. A rival who sells Solari to a contender, a Landsraad freeze, a
`CMarket_ShareBuy_Block` or a lost market are not modelled: read `can` for the live refusal. Economic victory being
disabled is the reader's test (rules/bkill.py `_routes_enabled`).

Readers (rules/victory.py, rules/bkill.py): ObjectMap CH_FINISH ('chfin'): faction -> f64 days; CH_LIMIT ('chlim'):
faction -> String. Absent while the market is closed or the faction has no main base. `choam_finish` loads one."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.chbudget import available_cash, block_cost, emergency_block_cash, require_economy, winning_lot
from rules.opsbrain.asnrace import ASN_START_INTEL, ASN_START_SOLARI, mission_present
from rules.opsbrain.designate import KIT_DUE_T
from rules.solcarry import solari_carry
from rules.vgate import vanilla_gate
from rules.chstake import (
    CH_BLOCK_EARLY_D, CH_BLOCK_EARLY_SH, CH_BLOCK_EARLY_SOL, CH_COOLDOWN_D, LINE_1_FRAC, WIN_FRAC,
    active_l2_camp, block_price_ceil, bonus_line_index, bonus_shortfall, bonus_shortfall_for, corrino_stake_exempt,
    hoard_target, null_arg as _null_arg, path_check, plan_stamp, run_cost,
)

CH_WAR_CP_MIN = 10.0   # min CP replacement buffer in war reserve (prices max(cp_free, 10) * 20 instead of full CP cap)
CH_ASN_SOL_INTEL = ASN_START_INTEL * 0.7  # Intel threshold (350) before reserving ASN_START_SOLARI in `wr`

CH_STAKE_CPF = 8       # max free CP for voluntary `stake` buying (fill army before dumping Solari into shares)
CH_STAKE_FLOOR = 1000  # base min (sol - sres - lot_cost) kept after voluntary `stake` buy at soln <= 0 (prevents draining into solgate)
CH_STAKE_FLOOR_MIN = 400.0   # lower clamp of income-scaled voluntary `stake` Solari floor (reached at soln >= +300/d)
CH_STAKE_FLOOR_SLOPE = 2.0   # Solari floor reduction per +1/d positive net Solari income (`soln`)
CH_ARMY_SURPLUS = 2000  # extra Solari cushion above full CP refill + wr + CH_STAKE_FLOOR + lot to bypass Manpower-stalled `why=army`
CH_ARMY_CHEAP_PX = 100  # max share price `px` exempt from `why=army` (don't skip cheap early shares; CH_STAKE_FLOOR still guards Solari)
CH_ARMY_MP_LOW = 40     # Manpower stock below which infantry recruitment is MP-bottlenecked
CH_ARMY_MP_FREE = 900   # min (free - wr) Solari (when net > 0) to bypass `why=army` while MP-bottlenecked (mp < CH_ARMY_MP_LOW)
CH_STAKE_RAMP_SOL = 400      # min (free - wr) Solari where voluntary `stake` price ceiling begins ramping above CH_STAKE_PX
CH_STAKE_FREE_SOL = 1500     # min `free` Solari (when `net > 0`) that also ramps `ceil` in mid-late markets even while `wr > 0`
CH_STAKE_FREE_BASE = 700     # baseline subtracted from `free` for the free-Solari ramp (`free=1500 -> ceil=400`, `free=2300 -> 600`)
CH_STAKE_RAMP = 0.25         # Solari/share added to CH_STAKE_PX per Solari above ramp threshold (`sur=1200 -> 400`, `sur=1600 -> 500`)
CH_STAKE_CLEAR_SOL = 4000    # min (free - wr) Solari at which voluntary `stake` price ceiling clears to CH_STAKE_MAX_PX
CH_STAKE_MAX_PX = 1000       # upper clamp of continuous voluntary `stake` price ceiling
CH_STAKE_PREKILL_CEIL = 350.0  # voluntary `stake` ceiling cap when L2 base-kill target is wounded & holds >= 15% CHOAM
CH_STAKE_PREKILL_HP = 0.65   # L2 base-kill target mainBase lifeRatio below which pre-kill share-flood hold engages
CH_STAKE_PREKILL_SH = 0.15   # L2 base-kill target CHOAM share ratio (>= 15%) for pre-kill share-flood hold
CH_STAKE_SURPLUS_SOL = 3500  # min (free - wr) Solari for late-game cash-flooded line-2 (30%) stepping
CH_STAKE_MEGA_SOL = 12000    # min (free - wr) Solari for Corrino mega-hoard (> 30% -> 50% step)
CH_LINE_2 = 0.30       # second CHOAM bonus threshold (CMarket_Bonus_2: +15% army power, +200 max Influence)
CH_BLOCK_D = 55.0      # days: max chfin of any living CHOAM rival to enter incremental `block` mode
CH_BLOCK_FEAS = 0.35   # min fraction of the full block at the buyer quote that free + max(0, net) * dl must fund to enter `block`
CH_BLOCK_WARCHEST = 4000  # Solari: free warchest bypassing CH_BLOCK_FEAS against an active CHOAM leader (also needs >= CH_BLOCK_MIN_LOTS)
CH_BLOCK_IMMINENT_D = 25  # days: leader finish horizon below which bcap >= leader's actual shares-to-50% cost also enters `block`
CH_BLOCK_EMERG_SH = 0.38  # rival CHOAM share ratio triggering emergency `block` without warchest/full-block gate
CH_BLOCK_EMERG_D = 15.0   # days: rival finish horizon triggering emergency `block` whenever `open > 0` and 1+ share fits above CH_KEEP_SOL
CH_BLOCK_MIN_LOTS = 2     # min full CH_BUY_LOT lots affordable immediately in `free` for warchest / imminent `block` bypasses
CH_BLOCK_WAR_BP = 2000  # basis points (20%): own CHOAM share below which low-net emergency `block` requires war Solari & CP floors
CH_BLOCK_WAR_SOL = 2500  # Solari: min cash for incremental `block` during PLAN_LEVEL >= 1 war/rebuild when CP is empty and no CHOAM emergency
CH_BLOCK_EMERG_SOL = 900.0     # Solari: lowered war `block` floor when any rival is in CHOAM emergency (>= 35% shares or ETA <= 25d)
CH_BLOCK_FULLCP_SOL = 1100.0   # Solari: lowered war `block` floor when army CP is already nearly full (cp_free <= 6)
CH_BLOCK_FULLCP_FREE = 6.0     # max free CP to treat army as nearly full for CH_BLOCK_FULLCP_SOL
CH_BLOCK_EMERG_WAR_SH = 0.35   # max rival CHOAM share ratio triggering CH_BLOCK_EMERG_SOL
CH_BLOCK_EMERG_WAR_D = 25.0    # days: rival CH_FINISH or REAL_ETA <= 25d triggering CH_BLOCK_EMERG_SOL
CH_BLOCK_BIG_LOT = 10          # larger `block` lot cap against a CHOAM sprint (>= 32% rival) or crash trough (px <= 200, open >= 20)
CH_BLOCK_BIG_SH = 0.32         # max rival CHOAM share ratio allowing CH_BLOCK_BIG_LOT in `block` mode
CH_BLOCK_BIG_PX = 200.0        # max share quote `px` for crash-trough CH_BLOCK_BIG_LOT in `block` mode
CH_BLOCK_BIG_OPEN = 20.0       # min openShares for crash-trough CH_BLOCK_BIG_LOT in `block` mode
CH_BLOCK_CP_UTIL = 0.85  # min CP utilization (cp_used / cp_cap) before war/rebuild or low-net emergency `block` buys shares
CH_BLOCK_EMERG_NET = 400.0  # Solari/day: below this net (with bp < CH_BLOCK_WAR_BP), emergency `block` requires Solari & CP floors
CH_GROW_BP = 2500      # basis points (25%): share threshold above which money-limited dm accounts for Solari economy growth
CH_GROW_HALF = 0.009   # per day (0.5 x 1.8%/day): average-rate slope over multi-decade buy horizons (counters EMA lag + scaling)
CH_GROW_CAP = 1.50     # max effective-rate multiplier on money-limited dm (bounded so stalled/poor holders still hit CH_NONE)


def choam_finish(fb, b, cx, fac, dst, missing):
    """f64 register `dst` = faction `fac`'s plausible days to a CHOAM majority (CH_FINISH); jump to `missing` when the
    estimate is absent (market closed, no main base, this pass not run yet)."""
    return _map_val(fb, b, cx, _global_map(fb, b, cx, CH_FINISH), fac, missing, dst=dst)


def _pub_sol_net(fb, b, cx, fac, t, dst):
    """Update and load `dst` (f64) = public CH_NET_EMA_D-day EMA of `getCachedResNetProd(fac, RES_SOLARI)`.
    Reads only public cached production and `state.time` (no `sres`, `reserve.held`, or `solema`: sec4 safe).
    Initializes to instant net on first sight so single-pass checks match instant rate."""
    f64 = cx.t('f64')
    inst, ema, age, al, dn = (fb.reg(f64) for _ in range(5))
    u = _uid('chne')
    emap, tmap = _global_map(fb, b, cx, CH_NET_EMA), _global_map(fb, b, cx, CH_NET_T)
    fb.op('Mov', dst=inst, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)))
    fb.op('Mov', dst=ema, src=inst)
    ev = b.call('haxe.ds.ObjectMap.get', emap, fb.dyn(fac))
    fb.op('JNull', reg=ev, offset=u + 's')
    fb.op('SafeCast', dst=ema, src=ev)
    _age(fb, b, cx, tmap, fac, t, u + 's', dst=age)
    fb.op('SDiv', dst=al, a=age, b=b.const('f64', CH_NET_EMA_D * CH_DAY_S))
    fb.op('JSLt', a=al, b=b.const('f64', 1), offset=u + 'a')
    fb.op('Mov', dst=al, src=b.const('f64', 1))
    fb.label(u + 'a')
    fb.op('JSGte', a=al, b=b.const('f64', 0), offset=u + 'b')
    fb.op('Mov', dst=al, src=b.const('f64', 0))
    fb.label(u + 'b')
    fb.op('Sub', dst=dn, a=inst, b=ema)
    fb.op('Mul', dst=dn, a=dn, b=al)
    fb.op('Add', dst=ema, a=ema, b=dn)
    fb.label(u + 's')
    b.call('haxe.ds.ObjectMap.set', emap, fb.dyn(fac), fb.dyn(ema))
    b.call('haxe.ds.ObjectMap.set', tmap, fb.dyn(fac), fb.dyn(t))
    fb.op('Mov', dst=dst, src=ema)


def _stake_buy(fb, b, cx, helpers, st, market, facs, x, t, s, bp, tot, qb, sol, sres, net, free, d, bck_held):
    """The one purchase verb (docs/AI-POLICY.md "CHOAM stake"), emitted in the pass for faction register `x`: when the
    faction is an AI of ours (not a human, not in VANILLA_FACTIONS) with a stake target `tgt` (CH_STAKE by kind, raised
    to CH_ROUTE_STAKE while map bkrt says its nearest finish is CHOAM) and still short of it (bonus-mode lines and the
    economic-victory bid use the strict engine threshold `floor(total * num / den) + 1`, so equality is not complete and a
    shortfall smaller than a lot still buys; route 45%, block and Corrino keep the lot-sized shortfall), buy up to
    CH_BUY_LOT shares through `ChoamMarket.buyShares(n, f, null)`, the call vanilla's checkCHOAMShares makes (same
    EReason gate, same settlement). Budget: the lot's live quote + CH_KEEP_SOL + CH_KEEP_D days of a
    deficit must fit in `free` (stock minus vanilla's reserved Solari and the Solari a waiting building pick holds: `reserve.held`). Dilution needs no code: the deficit is measured
    against the current total on every pass. Rows `chbuy` for a purchase and, throttled, for a pass that did not buy.

    Mode (row `m`): `stake` CH_STAKE, ceiling CH_STAKE_PX (Harkonnen / Smugglers: the first level line CH_LINE_1, bought only while the whole
    path to it is paid (rules/chstake.py: else nothing is bought or sold, why `path`), and the CH_STAKE line only while the whole block to it is open,
    cheap and paid with the war's Solari kept, see "the stake line" below); `route` (bkrt choam) CH_ROUTE_STAKE, ceiling CH_ROUTE_PX; `bid`
    when the route is choam and this pass's own finish estimate `d` is within CH_BID_D days (CH_BID_HYST x that while the
    map CH_BID latch holds): target 0.5, bought while shares <= half of the total (strictly more wins), ceiling
    CH_BID_PX, no deficit-days reserve. An engine-approved immediate Economy win buys the exact majority in one
    transaction even above the ordinary lot size or through reserves. Otherwise the live quote must fit the ceiling and
    the purchase budget. A block depletes the pool without diluting the rival. Only a successful buy spends Solari, so a
    blocked or dear market costs nothing. A besieged own base (`bkstate.own_base_siege`) holds the plain `stake` mode (why `defend`): the
    Solari goes to fighting power first; Base #2 Solari is reserved via `sres` (subtracted from `free`), so `sres` is the single source
    of truth; route / bid / block are the way to end the match and keep buying."""
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    nb = _uid('chnb')
    zero, one, zi = b.const('f64', 0), b.const('f64', 1), b.const('i32', 0)
    lot_f = b.const('f64', CH_BUY_LOT)
    c_route = _ratio(fb, b, CH_ROUTE_STAKE)
    c_ksol, c_kd, bpk = b.const('f64', CH_KEEP_SOL), b.const('f64', CH_KEEP_D), b.const('f64', 10000)
    c_bd, c_bh = b.const('f64', CH_BID_D), _ratio(fb, b, CH_BID_HYST)
    c_spx, c_rpx, c_bpx = (b.const('f64', v) for v in (CH_STAKE_PX, CH_ROUTE_PX, CH_BID_PX))
    stakes = [(name, _ratio(fb, b, v)) for name, v in CH_STAKE]
    hitm, bidm = _global_map(fb, b, cx, CH_HIT), _global_map(fb, b, cx, CH_BID)
    bkrt = _global_map(fb, b, cx, bks.ROUTE_NAME)
    minem = _global_map(fb, b, cx, CH_MINE)
    fb.op('JNull', reg=b.field(x, 'aiController'), offset=nb)  # a human buys by hand
    fb.op('JFalse', cond=b.field(x, 'isAI'), offset=nb)
    vanilla_gate(fb, b, x, nb)
    win = winning_lot(fb, b, cx, st, market, x, s, tot, qb, sol)
    act_l2 = active_l2_camp(fb, b, cx, st, x)  # True only when PLAN_LEVEL >= 2, at war with V_TGT, and PHASE >= 1
    # ---- the target share of the total
    tgt, rt = fb.reg(f64), fb.reg(string)
    fb.op('Mov', dst=tgt, src=zero)
    bid, ceil, mode = fb.reg(i32), fb.reg(f64), fb.reg(string)
    fb.op('Mov', dst=bid, src=zi)
    fb.op('Mov', dst=ceil, src=c_spx)
    fb.op('Mov', dst=mode, src=fb.string('stake'))
    kind = b.field(x, 'kind')
    for name, val in stakes:
        nx = _uid('chk')
        fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(name))), b=zi, offset=nx)
        fb.op('Mov', dst=tgt, src=val)
        fb.label(nx)
    nr, ordinary = _uid('chr'), _uid('chord')
    fb.op('JEq', a=win, b=zi, offset=ordinary)
    fb.op('Mov', dst=bid, src=b.const('i32', 1))
    fb.op('Mov', dst=mode, src=fb.string('bid'))
    fb.op('Mov', dst=tgt, src=_ratio(fb, b, 0.5))
    fb.op('Mov', dst=ceil, src=qb)
    fb.op('JAlways', offset=nr)
    fb.label(ordinary)
    # a route / bid is a CHOAM-suited kind's own plan (a kind with a stake). Any other kind takes it only while nobody else is a
    # buyer (map chtake 0: the pool is open to it alone), so the faction's route choice (bkdc) and its buying agree
    tk0 = fb.reg(f64)
    fb.op('JSGt', a=tgt, b=zero, offset='chsk')
    _map_val(fb, b, cx, _global_map(fb, b, cx, CH_TAKE), x, nr, dst=tk0)  # not a suited kind: only with no other buyer
    fb.op('JSGt', a=tk0, b=zero, offset=nr)
    fb.label('chsk')
    v = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(x))
    fb.op('JNull', reg=v, offset=nr)
    fb.op('Mov', dst=rt, src=b.cast(v, 'String'))
    fb.op('JNotEq', a=b.call('String.__compare', rt, fb.dyn(fb.string('choam'))), b=zi, offset=nr)
    fb.op('Mov', dst=ceil, src=c_rpx)
    fb.op('Mov', dst=mode, src=fb.string('route'))
    # the bid: this faction's own finish estimate `d` is within the horizon (wider while the latch holds)
    hz, nbid, nl = fb.reg(f64), _uid('chnbid'), _uid('chnl')
    fb.op('Mov', dst=hz, src=c_bd)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', bidm, fb.dyn(x)), offset=nl)
    fb.op('Mul', dst=hz, a=hz, b=c_bh)
    fb.label(nl)
    fb.op('JSGte', a=d, b=hz, offset=nbid)
    b.call('haxe.ds.ObjectMap.set', bidm, fb.dyn(x), fb.dyn(one))
    fb.op('Mov', dst=bid, src=b.const('i32', 1))
    fb.op('Mov', dst=mode, src=fb.string('bid'))
    fb.op('Mov', dst=ceil, src=c_bpx)
    fb.op('Mov', dst=tgt, src=_ratio(fb, b, 0.5))
    fb.op('JAlways', offset=nr)
    fb.label(nbid)
    b.call('haxe.ds.ObjectMap.remove', bidm, fb.dyn(x))
    fb.op('JSGte', a=tgt, b=c_route, offset=nr)
    fb.op('Mov', dst=tgt, src=c_route)
    fb.label(nr)
    # ---- the block: scan all living rivals for the imminent CHOAM leader (lowest chfin <= CH_BLOCK_D with live
    # bks.ROUTE_CHOAM — so disabled Economic victory never triggers — and unheld chblk > 0), regardless of V_TGT[x] or
    # bkrt[rival]. Buying incrementally removes shares from the pool the leader can only draw from, gated per lot by
    # CH_BLOCK_PX and the normal lot budget. Victory compares the full block instead.
    nbk = _uid('chnbk')
    max_rsh, cash, ksol = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    blk_em = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=max_rsh, src=zero)
    fb.op('Mov', dst=cash, src=free)
    fb.op('Mov', dst=ksol, src=c_ksol)
    fb.op('Bool', dst=blk_em, value=False)
    fb.op('JNotEq', a=bid, b=zi, offset=nbk)
    require_economy(fb, b, cx, st, nbk)
    ldr, cand = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    dl, cdl, bkn, cbkn = (fb.reg(f64) for _ in range(4))
    bpx = qb  # single-lot settlement is at the current quote
    bi = fb.reg(i32)
    lsh, csh = fb.reg(f64), fb.reg(f64)
    fb.op('Null', dst=ldr)
    fb.op('Mov', dst=dl, src=b.const('f64', CH_NONE))
    fb.op('Mov', dst=bkn, src=zero)
    fb.op('Mov', dst=lsh, src=zero)
    bkdc = _global_map(fb, b, cx, bks.ROUTE_CHOAM)
    finm = _global_map(fb, b, cx, CH_FINISH)
    blkm = _global_map(fb, b, cx, CH_BLOCK)
    c_bkd, c_emsh = b.const('f64', CH_BLOCK_D), _ratio(fb, b, CH_BLOCK_EMERG_SH)
    c_ersh = _ratio(fb, b, CH_BLOCK_EARLY_SH)
    bkl_h, bkl_d = _uid('chblh'), _uid('chbld')
    fb.op('Mov', dst=bi, src=zi)
    b.loop_head(bkl_h)
    fb.op('JSGte', a=bi, b=b.field(facs, 'length'), offset=bkl_d)
    fb.op('Mov', dst=cand, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, bi), 'ent.Faction'))
    fb.op('Incr', dst=bi)
    fb.op('JNull', reg=cand, offset=bkl_h)
    fb.op('JEq', a=cand, b=x, offset=bkl_h)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', cand), offset=bkl_h)
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', market, cand), offset=bkl_h)
    fb.op('Mov', dst=csh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', market, cand))
    bkl_mx = _uid('chbmx')
    fb.op('JSLte', a=csh, b=max_rsh, offset=bkl_mx)
    fb.op('Mov', dst=max_rsh, src=csh)
    fb.label(bkl_mx)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', bkdc, fb.dyn(cand)), offset=bkl_h)
    _map_val(fb, b, cx, finm, cand, bkl_h, dst=cdl)
    bkl_ok = _uid('chbko')
    fb.op('JSLte', a=cdl, b=c_bkd, offset=bkl_ok)
    fb.op('JSGte', a=csh, b=c_emsh, offset=bkl_ok)
    fb.op('JSLt', a=csh, b=c_ersh, offset=bkl_h)
    crt_v = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(cand))
    fb.op('JNull', reg=crt_v, offset=bkl_h)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(crt_v, 'String'), fb.dyn(fb.string('choam'))), b=zi, offset=bkl_h)
    fb.label(bkl_ok)
    _map_val(fb, b, cx, blkm, cand, bkl_h, dst=cbkn)
    fb.op('JSLte', a=cbkn, b=zero, offset=bkl_h)
    fb.op('JSGte', a=cdl, b=dl, offset=bkl_h)
    fb.op('Mov', dst=lsh, src=csh)  # emergency status belongs to this same deadline rival
    fb.op('Mov', dst=ldr, src=cand)
    fb.op('Mov', dst=dl, src=cdl)
    fb.op('Mov', dst=bkn, src=cbkn)
    fb.op('JAlways', offset=bkl_h)
    fb.label(bkl_d)
    fb.op('JNull', reg=ldr, offset=nbk)
    bceil, ldn, crit_now = block_price_ceil(fb, b, cx, market, ldr, lsh, dl, bpx, tot, CH_BLOCK_EMERG_SH, CH_BLOCK_EMERG_D)
    fb.op('JSGt', a=bpx, b=bceil, offset=nbk)
    bfree, b_em, b_ksol = emergency_block_cash(fb, b, cx, crit_now, lsh, dl, sol, free)
    # Army CP utilization for war/rebuild and low-net emergency `block` guards (cp_used = cp_cap - cp_free vs 0.85 * cp_cap).
    b_cp_cap, b_cp_free, b_cp_used, b_cp_bar = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=b_cp_cap, src=b.call('ent.Faction.getCachedResProd', x, b.const('i32', RES_CP)))
    fb.op('Mov', dst=b_cp_free, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', RES_CP)))
    fb.op('Sub', dst=b_cp_used, a=b_cp_cap, b=b_cp_free)
    fb.op('Mul', dst=b_cp_bar, a=b_cp_cap, b=_ratio(fb, b, CH_BLOCK_CP_UTIL))
    # Dynamic war Solari floor `b_war_sol` for PLAN_LEVEL >= 1 and low-net emergency `block`:
    # - Rival CHOAM emergency (`max_rsh >= 0.35`, or `dl` / `REAL_ETA[ldr] <= 25d`): CH_BLOCK_EMERG_SOL (900)
    # - Else army CP nearly full (`b_cp_free <= 6`): CH_BLOCK_FULLCP_SOL (1100)
    # - Else (empty CP > 6 and no CHOAM emergency): CH_BLOCK_WAR_SOL (2500)
    b_war_sol, b_reta = fb.reg(f64), fb.reg(f64)
    bws_em, bws_cp, bws_d = _uid('chbwse'), _uid('chbwsc'), _uid('chbwsd')
    fb.op('Mov', dst=b_war_sol, src=b.const('f64', CH_BLOCK_WAR_SOL))
    fb.op('JSGte', a=max_rsh, b=_ratio(fb, b, CH_BLOCK_EMERG_WAR_SH), offset=bws_em)
    fb.op('JSLte', a=dl, b=b.const('f64', CH_BLOCK_EMERG_WAR_D), offset=bws_em)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), ldr, bws_cp, dst=b_reta)
    fb.op('JSGt', a=b_reta, b=b.const('f64', CH_BLOCK_EMERG_WAR_D), offset=bws_cp)
    fb.label(bws_em)
    fb.op('Mov', dst=b_war_sol, src=b.const('f64', CH_BLOCK_EMERG_SOL))
    fb.op('JAlways', offset=bws_d)
    fb.label(bws_cp)
    fb.op('JSGt', a=b_cp_free, b=b.const('f64', CH_BLOCK_FULLCP_FREE), offset=bws_d)
    fb.op('Mov', dst=b_war_sol, src=b.const('f64', CH_BLOCK_FULLCP_SOL))
    fb.label(bws_d)
    # Feasibility gate: skip `block` mode unless (1) free cash + positive net income over `dl` days funds >= CH_BLOCK_FEAS
    # (35%) of 99-day block cost, OR (2) emergency denial (rival >= CH_BLOCK_EMERG_SH 38% OR dl <= CH_BLOCK_EMERG_D 15d,
    # `openShares > 0`, and `free` affords >= 1 share above CH_KEEP_SOL + deficit days; gated by Solari >= b_war_sol and CP >= 85%
    # when own share < 20% and sol_net < 400), OR (3) warchest immediate denial
    # (`free >= CH_BLOCK_WARCHEST` and >= CH_BLOCK_MIN_LOTS full lots), OR (4) imminent leader (`dl < CH_BLOCK_IMMINENT_D`),
    # >= CH_BLOCK_MIN_LOTS full lots in `free`, and `bcap` covers the leader's actual remaining shares-to-50% cost.
    bcap, binc, bml, ldc = (fb.reg(f64) for _ in range(4))
    bf_ok, bf_nn = _uid('chbf'), _uid('chbn')
    blc = block_cost(fb, b, cx, bkn, tot, qb)
    fb.op('JSLte', a=blc, b=zero, offset=bf_ok)
    fb.op('Mov', dst=bcap, src=bfree)
    fb.op('JSLte', a=net, b=zero, offset=bf_nn)
    fb.op('JSLte', a=dl, b=zero, offset=bf_nn)
    fb.op('Mul', dst=binc, a=net, b=dl)
    fb.op('Add', dst=bcap, a=bcap, b=binc)
    fb.label(bf_nn)
    fb.op('Mul', dst=blc, a=blc, b=_ratio(fb, b, CH_BLOCK_FEAS))
    fb.op('JSGte', a=bcap, b=blc, offset=bf_ok)
    bf_em, bf_em_ec, bf_em_chk, bf_em_no = _uid('chbe'), _uid('chbee'), _uid('chbec'), _uid('chben')
    fb.op('JTrue', cond=b_em, offset=bf_em_ec)  # imminent/crit rival win: bypass stuck sres & war/CP floor
    fb.op('JSGte', a=lsh, b=c_emsh, offset=bf_em)
    fb.op('JSGt', a=dl, b=b.const('f64', CH_BLOCK_EMERG_D), offset=bf_em_no)
    fb.label(bf_em)
    # Cap emergency 1-share dribbles when far behind (< 20% shares) and modest income (< 400/d):
    # only spend if Solari >= b_war_sol AND army is filled (>= 85% CP cap).
    fb.op('JSGte', a=bp, b=b.const('f64', CH_BLOCK_WAR_BP), offset=bf_em_ec)
    fb.op('JSGte', a=net, b=b.const('f64', CH_BLOCK_EMERG_NET), offset=bf_em_ec)
    fb.op('JSLt', a=sol, b=b_war_sol, offset=bf_em_no)
    fb.op('JSLt', a=b_cp_used, b=b_cp_bar, offset=bf_em_no)
    fb.label(bf_em_ec)
    fb.op('ToSFloat', dst=bml, src=b.field(market, 'openShares'))
    fb.op('JSLt', a=bml, b=one, offset=bf_em_no)
    fb.op('Add', dst=bml, a=bpx, b=b_ksol)
    fb.op('JTrue', cond=b_em, offset=bf_em_chk)
    fb.op('JSGte', a=net, b=zero, offset=bf_em_chk)
    fb.op('Sub', dst=ldc, a=zero, b=net)
    fb.op('Mul', dst=ldc, a=ldc, b=c_kd)
    fb.op('Add', dst=bml, a=bml, b=ldc)
    fb.label(bf_em_chk)
    fb.op('JSGte', a=bfree, b=bml, offset=bf_ok)
    fb.label(bf_em_no)
    # Earlier `block` against confirmed CHOAM-route leaders (`bkrt == 'choam'`): engage at >= 28% or <= 45d while
    # prices are still <= CH_BLOCK_PX, economy is positive with >= CH_BLOCK_EARLY_SOL free, and army CP is healthy.
    bf_er_ok, bf_er_no = _uid('chbero'), _uid('chbern')
    lrt_v = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(ldr))
    fb.op('JNull', reg=lrt_v, offset=bf_er_no)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(lrt_v, 'String'), fb.dyn(fb.string('choam'))), b=zi, offset=bf_er_no)
    fb.op('JSGt', a=bpx, b=b.const('f64', CH_BLOCK_PX), offset=bf_er_no)
    fb.op('JSGte', a=lsh, b=c_ersh, offset=bf_er_ok)
    fb.op('JSGt', a=dl, b=b.const('f64', CH_BLOCK_EARLY_D), offset=bf_er_no)
    fb.label(bf_er_ok)
    fb.op('JSLte', a=net, b=zero, offset=bf_er_no)
    fb.op('JSLt', a=free, b=b.const('f64', CH_BLOCK_EARLY_SOL), offset=bf_er_no)
    fb.op('JSLt', a=b_cp_used, b=b_cp_bar, offset=bf_er_no)
    fb.op('ToSFloat', dst=bml, src=b.field(market, 'openShares'))
    fb.op('JSLt', a=bml, b=one, offset=bf_er_no)
    fb.op('Mul', dst=bml, a=bpx, b=lot_f)
    fb.op('Add', dst=bml, a=bml, b=c_ksol)
    fb.op('JSGte', a=free, b=bml, offset=bf_ok)
    fb.label(bf_er_no)
    fb.op('Mul', dst=bml, a=bpx, b=b.const('f64', CH_BLOCK_MIN_LOTS * CH_BUY_LOT))
    fb.op('JSLt', a=free, b=bml, offset=nbk)
    fb.op('JSGte', a=free, b=b.const('f64', CH_BLOCK_WARCHEST), offset=bf_ok)
    fb.op('JSGte', a=dl, b=b.const('f64', CH_BLOCK_IMMINENT_D), offset=nbk)
    fb.op('JSLte', a=ldn, b=zero, offset=nbk)
    fb.op('Mov', dst=ldc, src=block_cost(fb, b, cx, ldn, tot, qb))
    fb.op('JSLt', a=bcap, b=ldc, offset=nbk)
    fb.label(bf_ok)
    # Any active military plan (`PLAN_LEVEL >= 1`): guard Solari/CP unless rival is in imminent/crit emergency (`b_em`).
    bkw_ok = _uid('chbkw')
    fb.op('JTrue', cond=b_em, offset=bkw_ok)
    bks.plan_level_below(fb, b, cx, x, 1, bkw_ok)
    fb.op('JSLt', a=sol, b=b_war_sol, offset=nbk)
    fb.op('JSLt', a=b_cp_used, b=b_cp_bar, offset=nbk)
    fb.label(bkw_ok)
    fb.op('JSGte', a=bkn, b=lot_f, offset='chbkl')
    fb.op('Mov', dst=bkn, src=lot_f)  # less than a lot short: one lot is the least a purchase can be
    fb.label('chbkl')
    fb.op('Add', dst=bkn, a=bkn, b=b.const('f64', 0.01))  # guard float rounding when bkn == lot_f
    fb.op('Add', dst=bkn, a=bkn, b=s)
    fb.op('SDiv', dst=bkn, a=bkn, b=tot)  # the stake that holds the block
    bkt = _uid('chbkt')
    fb.op('JSLte', a=bkn, b=tgt, offset=bkt)
    fb.op('Mov', dst=tgt, src=bkn)
    fb.label(bkt)
    fb.op('Mov', dst=ceil, src=bceil)
    fb.op('Mov', dst=mode, src=fb.string('block'))
    fb.op('Mov', dst=cash, src=bfree)
    fb.op('Mov', dst=blk_em, src=b_em)
    fb.op('Mov', dst=ksol, src=b_ksol)
    fb.label(nbk)
    # ---- the war's own Solari first (plain stake only; why `war`): the kit, the command-point refill and the deficit carried to the
    # target leader's finish, plus Assassination start Solari when ASN_TARGET is pending. A CHOAM leader (blocking it is the
    # purchase's purpose) and every other mode (`block`, `bid`, `route`) keep the whole budget
    wr, nwr, wasn = fb.reg(f64), _uid('chwr'), _uid('chas')
    fb.op('Mov', dst=wr, src=zero)
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=nwr)
    bks.plan_level_below(fb, b, cx, x, 1, wasn)
    wl = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(x)), 'ent.Faction')
    fb.op('JNull', reg=wl, offset=wasn)
    wrt, wnc = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(wl)), _uid('chwn')
    fb.op('JNull', reg=wrt, offset=wnc)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(wrt, 'String'), fb.dyn(fb.string('choam'))), b=zi, offset=wnc)
    fb.op('JAlways', offset=wasn)
    fb.label(wnc)
    # voluntary campaign still in idle Phase 0 (PHASE == 0 or null): waive CH_WAR_CP_SOL (CH_STAKE_FLOOR still protects
    # army/Base #2 Solari) and skip CH_WAR_KIT_SOL unless KIT_WANT is fresh
    vol_p0 = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=vol_p0, value=False)
    vp_d, vp_ph = _uid('chvp'), _uid('chvph')
    wbe = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=wbe)
    bks.plan_voluntary(fb, b, cx, x, vp_d)
    fb.op('Mov', dst=wbe, src=bks.camp_base(fb, b, cx, x, wl, vp_ph))
    wph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(wbe))
    fb.op('JNull', reg=wph, offset=vp_ph)
    wphi = fb.reg(i32)
    fb.op('SafeCast', dst=wphi, src=wph)
    fb.op('JSGte', a=wphi, b=b.const('i32', 1), offset=vp_d)
    fb.label(vp_ph)
    fb.op('Bool', dst=vol_p0, value=True)
    fb.label(vp_d)
    nkit, akit = _uid('chwk'), _uid('chwa')
    bks.plan_level_below(fb, b, cx, x, 2, nkit)  # Defense Breaches kit only for level-2 base-kill (`intervene`), not level-1 `disrupt`
    fb.op('JFalse', cond=vol_p0, offset=akit)
    fb.op('JNull', reg=wbe, offset=nkit)
    wkv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KIT_WANT), fb.dyn(wbe))
    fb.op('JNull', reg=wkv, offset=nkit)
    wkt = fb.reg(f64)
    fb.op('SafeCast', dst=wkt, src=wkv)
    fb.op('Sub', dst=wkt, a=t, b=wkt)
    fb.op('JSGt', a=wkt, b=b.const('f64', KIT_DUE_T), offset=nkit)
    fb.label(akit)
    # Count only the uncovered share of CH_WAR_KIT_SOL above `bck_held` (already subtracted from `free`) so a fresh
    # Defense Sabotage quote (`bckrs + pad`) and `CH_WAR_KIT_SOL` never double-count the same operation; when `bckrs`
    # is absent (`bck_held == 0`), the full CH_WAR_KIT_SOL fallback / follow-up allowance is preserved.
    wrem = fb.reg(f64)
    fb.op('Sub', dst=wrem, a=b.const('f64', CH_WAR_KIT_SOL), b=bck_held)
    fb.op('JSLte', a=wrem, b=zero, offset=nkit)
    fb.op('Mov', dst=wr, src=wrem)
    fb.label(nkit)
    wcp = fb.reg(f64)
    fb.op('Mov', dst=wcp, src=zero)
    ncp, ncp_f = _uid('chwcp'), _uid('chwcf')
    fb.op('JTrue', cond=vol_p0, offset=ncp)
    fb.op('Mov', dst=wcp, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', RES_CP)))
    fb.op('JSGte', a=wcp, b=b.const('f64', CH_WAR_CP_MIN), offset=ncp_f)
    fb.op('Mov', dst=wcp, src=b.const('f64', CH_WAR_CP_MIN))
    fb.label(ncp_f)
    fb.op('Mul', dst=wcp, a=wcp, b=b.const('f64', CH_WAR_CP_SOL))
    fb.op('Add', dst=wr, a=wr, b=wcp)
    fb.label(ncp)
    wd, wdn = fb.reg(f64), _uid('chwd')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), wl, wdn, dst=wd)  # days to the leader's finish (absent: none)
    fb.op('JSGte', a=wd, b=b.const('f64', bks.ETA_MAX), offset=wdn)
    wnet, _, _ = solari_carry(fb, b, cx, x, persist=True)  # sustained deficit only: 1-day Oppression troughs do not inflate war reserve
    fb.op('JSGte', a=wnet, b=zero, offset=wdn)
    fb.op('Sub', dst=wcp, a=zero, b=wnet)
    fb.op('Mul', dst=wcp, a=wcp, b=wd)
    fb.op('Add', dst=wr, a=wr, b=wcp)
    fb.label(wdn)
    fb.label(wasn)
    # assassination start Solari (stake mode only): reserve ASN_START_SOLARI only once Intel is close to starting (>= 350)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(x)), offset=nwr)
    fb.op('JSLt', a=b.call('ent.Faction.getResource', x, b.const('i32', RES_INTEL)),
          b=b.const('f64', CH_ASN_SOL_INTEL), offset=nwr)
    wspm = b.call('ent.Faction.get_spyManager', x)
    wsp_n = _uid('chws')
    fb.op('JNull', reg=wspm, offset=wsp_n)
    fb.op('JTrue', cond=b.call('logic.faction.SpyManager.isAssassinating', wspm), offset=nwr)
    fb.label(wsp_n)
    wmm = b.call('ent.Faction.get_missionManager', x)
    wmm_n = _uid('chwm')
    fb.op('JNull', reg=wmm, offset=wmm_n)
    mission_present(fb, b, cx, wmm, 'Assassination', nwr)
    fb.label(wmm_n)
    fb.op('Add', dst=wr, a=wr, b=b.const('f64', ASN_START_SOLARI))
    fb.label(nwr)
    # Pre-kill share-flood hold (voluntary `stake` only, never `block`/`route`/`bid`/`win`):
    # if our active PLAN_LEVEL >= 2 base-kill target `V_TGT` has a wounded living mainBase (`lifeRatio < 0.65`) and
    # holds >= 15% CHOAM shares, cap `ceil` at CH_STAKE_PREKILL_CEIL (350) and skip the `sur >= 5 * px` price-gate
    # bypass so we hold Solari for the imminent post-kill share-price crash instead of buying at peak prices.
    prekill = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=prekill, value=False)
    pk_d = _uid('chpkd')
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=pk_d)
    bks.plan_level_below(fb, b, cx, x, 2, pk_d)
    pk_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(x))
    fb.op('JNull', reg=pk_v, offset=pk_d)
    pk_t = b.cast(pk_v, 'ent.Faction')
    fb.op('JEq', a=pk_t, b=x, offset=pk_d)
    pk_mb = b.call('ent.Faction.get_mainBase', pk_t)
    fb.op('JNull', reg=pk_mb, offset=pk_d)
    pk_me = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=pk_me, src=pk_mb)
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', pk_me), b=_ratio(fb, b, CH_STAKE_PREKILL_HP), offset=pk_d)
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', market, pk_t), offset=pk_d)
    fb.op('JSLt', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', market, pk_t),
          b=_ratio(fb, b, CH_STAKE_PREKILL_SH), offset=pk_d)
    fb.op('Bool', dst=prekill, value=True)
    fb.label(pk_d)
    # Continuous voluntary `stake` price ceiling from idle cash (`sur = free - wr`, plus `free` floor when `free >= CH_STAKE_FREE_SOL`):
    # when `net > 0` and `sur >= CH_STAKE_CLEAR_SOL` (4000), lift `ceil` to `smax` (`CH_STAKE_MAX_PX` 1000, or
    # `CH_STAKE_PREKILL_CEIL` 350 when `prekill`); otherwise ramp smoothly above `CH_STAKE_PX` (200) once
    # `sur > CH_STAKE_RAMP_SOL` (400) or `free >= CH_STAKE_FREE_SOL` (1500) so mid-late markets (px 300-450) never
    # freeze `ceil` at 200 while `cost <= free` and `CH_STAKE_FLOOR` still guard `wr` / `CH_KEEP_SOL`.
    # Both the CH_LINE_2 block check (`kp > ceil`) and the buy-time gate (`px <= ceil`) read `ceil`.
    sur = fb.reg(f64)
    fb.op('Sub', dst=sur, a=free, b=wr)
    sc_ok, sc_cap, sc_ramp, sc_fr, sc_pk = _uid('chsc'), _uid('chscc'), _uid('chscr'), _uid('chscf'), _uid('chscp')
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=sc_ok)
    fb.op('JSLte', a=net, b=zero, offset=sc_ok)
    smax = fb.reg(f64)
    fb.op('Mov', dst=smax, src=b.const('f64', CH_STAKE_MAX_PX))
    fb.op('JFalse', cond=prekill, offset=sc_pk)
    fb.op('Mov', dst=smax, src=b.const('f64', CH_STAKE_PREKILL_CEIL))
    fb.label(sc_pk)
    fb.op('JSLt', a=sur, b=b.const('f64', CH_STAKE_CLEAR_SOL), offset=sc_ramp)
    fb.op('Mov', dst=ceil, src=smax)
    fb.op('JAlways', offset=sc_ok)
    fb.label(sc_ramp)
    sp = fb.reg(f64)
    fb.op('Sub', dst=sp, a=sur, b=b.const('f64', CH_STAKE_RAMP_SOL))
    fb.op('JSLt', a=free, b=b.const('f64', CH_STAKE_FREE_SOL), offset=sc_fr)
    sf = fb.reg(f64)
    fb.op('Sub', dst=sf, a=free, b=b.const('f64', CH_STAKE_FREE_BASE))
    fb.op('JSLte', a=sf, b=sp, offset=sc_fr)
    fb.op('Mov', dst=sp, src=sf)
    fb.label(sc_fr)
    fb.op('JSLte', a=sp, b=zero, offset=sc_ok)
    fb.op('Mul', dst=sp, a=sp, b=_ratio(fb, b, CH_STAKE_RAMP))
    fb.op('Add', dst=ceil, a=c_spx, b=sp)
    fb.op('JSLte', a=ceil, b=smax, offset=sc_cap)
    fb.op('Mov', dst=ceil, src=smax)
    fb.label(sc_cap)
    fb.label(sc_ok)
    # ---- the stake line (mode stake, not Corrino): shares between the level lines return nothing (CMarket_Bonus_1 at 10%: Mercenaries,
    # +2 Influence; the 15% army power is Bonus_2 at 30%). Below the first line the target is that line; past it the target stays the
    # second line only while the whole block to it is within reachable market supply (`openShares + minorHousesShares`; targetOpen <= 200
    # is always below a 20% block, and Minor Houses release as price rises), averages under `ceil` and either fits free Solari + run
    # income or is funded from genuine idle surplus (`sur >= CH_STAKE_SURPLUS_SOL` and `net > 0`), else the first line is held (dilution
    # rebought). Corrino's buff is per 1%: no line while exempt.
    hd = _uid('chhd')
    hoard_target(fb, b, cx, kind, mode, tgt, s, tot, qb, free, wr, hd)  # a kind with no stake takes the first line from idle Solari only
    fb.label(hd)
    plan_stamp(fb, b, cx, x, t, s, tot)   # shares strictly past the first line: a held bonus stake (the research steer values CHOAM Support)
    bline, strict_cap = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=bline, src=zi)
    fb.op('Mov', dst=strict_cap, src=zi)
    nln, hold, cex = _uid('chnln'), _uid('chhold'), _uid('chcx')
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=nln)
    corrino_stake_exempt(fb, b, cx, x, kind, net, cex, free=free, wr=wr, qb=qb, active_l2=act_l2)
    c_l1 = _ratio(fb, b, CH_LINE_1)
    kb1 = bonus_shortfall(fb, b, cx, s, tot, *LINE_1_FRAC)
    # A non-CH_STAKE faction (tgt <= 0) already past line 1 with massive idle surplus (`sur >= CH_STAKE_SURPLUS_SOL`, `net > 0`)
    # may step toward line 2 (30%: +15% army power, +200 max Influence), gated by the same supply and `ceil` checks below.
    tpos = _uid('chtp')
    fb.op('JSGt', a=tgt, b=zero, offset=tpos)
    fb.op('JSGt', a=kb1, b=zero, offset=nln)  # no stake in CH_STAKE and still under line 1: leave alone
    fb.op('JSLt', a=sur, b=b.const('f64', CH_STAKE_SURPLUS_SOL), offset=nln)
    fb.op('JSLte', a=net, b=zero, offset=nln)
    fb.op('Mov', dst=tgt, src=_ratio(fb, b, CH_LINE_2))
    fb.label(tpos)
    fb.op('JSGt', a=kb1, b=zero, offset=hold)  # strictly under the first line: that is the target
    fb.op('Mov', dst=bline, src=bonus_line_index(fb, b, cx, tgt))
    fb.op('JEq', a=bline, b=zi, offset=nln)  # non-pinned tgt (not a bonus line): leave alone
    fb.op('JEq', a=bline, b=b.const('i32', 1), offset=nln)  # already targeting line 1: no second-line block test
    kb = bonus_shortfall_for(fb, b, cx, s, tot, bline)
    fb.op('JSLte', a=kb, b=zero, offset=nln)  # strictly past the second line: maintenance against dilution
    kpo, kmh, kbud, kinc = (fb.reg(f64) for _ in range(4))
    fb.op('ToSFloat', dst=kpo, src=b.field(market, 'openShares'))
    fb.op('ToSFloat', dst=kmh, src=b.field(market, 'minorHousesShares'))
    fb.op('Add', dst=kpo, a=kpo, b=kmh)
    fb.op('JSGt', a=kb, b=kpo, offset=hold)
    kkf, kp, kc = run_cost(fb, b, cx, kb, tot, qb)  # engine-derived average price and total cost of the block
    fb.op('JSGt', a=kp, b=ceil, offset=hold)
    # Cash-flooded factions (`sur >= CH_STAKE_SURPLUS_SOL` and `net > 0`) step toward line 2 from idle surplus instead of
    # clamping to 10% for lacking the full lump sum in hand; once `sur` drops below the surplus floor they pause cleanly.
    s2_ls = _uid('chs2')
    fb.op('JSLt', a=sur, b=b.const('f64', CH_STAKE_SURPLUS_SOL), offset=s2_ls)
    fb.op('JSGt', a=net, b=zero, offset=nln)
    fb.label(s2_ls)
    knet, _, _ = solari_carry(fb, b, cx, x)  # conservative structural net over the run's cooldown days
    fb.op('Mov', dst=kbud, src=free)
    kn = _uid('chkn')
    fb.op('JSLte', a=knet, b=zero, offset=kn)
    fb.op('Mul', dst=kinc, a=kkf, b=b.const('f64', CH_COOLDOWN_D))
    fb.op('Mul', dst=kinc, a=kinc, b=knet)
    fb.op('Add', dst=kbud, a=kbud, b=kinc)
    fb.label(kn)
    fb.op('Add', dst=kc, a=kc, b=wr)  # the war's Solari and the kept floor come before a stake, as in the lot's budget
    fb.op('Add', dst=kc, a=kc, b=c_ksol)
    fb.op('JSLte', a=kc, b=kbud, offset=nln)
    fb.label(hold)
    fb.op('Mov', dst=tgt, src=c_l1)
    fb.op('Mov', dst=bline, src=b.const('i32', 1))
    fb.op('JAlways', offset=nln)
    fb.label(cex)
    # Corrino (exempt, per-1% buff): when flooded with mega idle surplus (`sur >= CH_STAKE_MEGA_SOL`),
    # lift the 30% CH_STAKE cap so it keeps stepping toward strict > 50% Economy win while shares are open.
    fb.op('JSLt', a=sur, b=b.const('f64', CH_STAKE_MEGA_SOL), offset=nln)
    fb.op('Mov', dst=tgt, src=_ratio(fb, b, 0.5))
    fb.op('Mov', dst=strict_cap, src=b.const('i32', 1))
    fb.label(nln)
    fb.op('JSLte', a=tgt, b=zero, offset=nb)
    # ---- shares short of it: bonus-mode lines and the economic-victory bid (plus mega-hoard Corrino) share the strict
    # completion predicate (`bonus_shortfall` = floor(total * num / den) + 1 - s, complete iff <= 0); route (45%), block
    # and sub-mega Corrino (per-percent) are distinct motives and keep the lot-sized shortfall.
    want = fb.reg(f64)
    wc_b, wc_win, wc_w, wc_d, wc_ns, hit, short = (_uid(n) for n in ('chwb', 'chwi', 'chww', 'chwd', 'chns', 'chht', 'chs'))
    fb.op('JEq', a=bline, b=zi, offset=wc_b)
    fb.op('Mov', dst=want, src=bonus_shortfall_for(fb, b, cx, s, tot, bline))
    fb.op('Mov', dst=strict_cap, src=b.const('i32', 1))
    fb.op('JAlways', offset=wc_d)
    fb.label(wc_b)
    fb.op('JNotEq', a=bid, b=zi, offset=wc_win)
    fb.op('JEq', a=strict_cap, b=zi, offset=wc_w)
    fb.label(wc_win)
    fb.op('Mov', dst=want, src=bonus_shortfall(fb, b, cx, s, tot, *WIN_FRAC))
    fb.op('Mov', dst=strict_cap, src=b.const('i32', 1))
    fb.op('JAlways', offset=wc_d)
    fb.label(wc_w)
    fb.op('Mul', dst=want, a=tgt, b=tot)
    fb.op('Sub', dst=want, a=want, b=s)
    fb.label(wc_d)
    fb.op('JEq', a=strict_cap, b=zi, offset=wc_ns)
    fb.op('JSGt', a=want, b=zero, offset=short)
    fb.op('JAlways', offset=hit)
    fb.label(wc_ns)
    fb.op('JSGte', a=want, b=lot_f, offset=short)
    fb.label(hit)
    b.call('haxe.ds.ObjectMap.set', hitm, fb.dyn(x), fb.dyn(one))
    fb.op('JAlways', offset=nb)
    fb.label(short)
    why = fb.reg(string)
    fb.op('Mov', dst=why, src=fb.string('build'))
    hv = b.call('haxe.ds.ObjectMap.get', hitm, fb.dyn(x))
    nh = _uid('chh')
    fb.op('JNull', reg=hv, offset=nh)
    fb.op('Mov', dst=why, src=fb.string('keep'))
    fb.label(nh)
    # ---- the lot: CH_BUY_LOT, or the whole pool when it holds fewer (`implInlineBuyShares` takes any amount; a fixed 5-lot was
    # refused NotEnoughSharesToBuy while 1-4 shares were open, so a bid could never take the last ones). Read now: an earlier
    # faction of this pass may have bought
    po, lv, lot_cap, li = fb.reg(f64), fb.reg(f64), fb.reg(f64), fb.reg(i32)
    fb.op('ToSFloat', dst=po, src=b.field(market, 'openShares'))
    fb.op('Mov', dst=lot_cap, src=lot_f)
    # In `block` mode against a CHOAM sprint (`max_rsh >= 32%`) or post-kill crash trough (`qb <= 200` and `open >= 20`),
    # allow up to 10-share lots (`implInlineBuyShares` accepts any integer amount; `bds` below downsizes to `min(10, affordable)`).
    bg_set, bg_d = _uid('chbgs'), _uid('chbgd')
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('block'))), b=zi, offset=bg_d)
    fb.op('JSGte', a=max_rsh, b=_ratio(fb, b, CH_BLOCK_BIG_SH), offset=bg_set)
    fb.op('JSGt', a=qb, b=b.const('f64', CH_BLOCK_BIG_PX), offset=bg_d)
    fb.op('JSLt', a=po, b=b.const('f64', CH_BLOCK_BIG_OPEN), offset=bg_d)
    fb.label(bg_set)
    fb.op('Mov', dst=lot_cap, src=b.const('f64', CH_BLOCK_BIG_LOT))
    fb.label(bg_d)
    fb.op('Mov', dst=lv, src=po)
    lk = _uid('chlk')
    fb.op('JSLte', a=po, b=lot_cap, offset=lk)
    fb.op('Mov', dst=lv, src=lot_cap)
    fb.label(lk)
    # strict-threshold modes (bonus and bid): cap the lot to the exact shortfall so we price and buy only what crosses the line
    lmw = _uid('chlmw')
    fb.op('JEq', a=strict_cap, b=zi, offset=lmw)
    fb.op('JSLt', a=want, b=one, offset=lmw)
    fb.op('JSLte', a=lv, b=want, offset=lmw)
    fb.op('Mov', dst=lv, src=want)
    fb.label(lmw)
    normal_lot = _uid('chnorm')
    fb.op('JEq', a=win, b=zi, offset=normal_lot)
    fb.op('ToSFloat', dst=lv, src=win)  # a legal winning purchase need not wait for several small lots
    fb.op('Mov', dst=why, src=fb.string('win'))
    fb.label(normal_lot)
    fb.op('ToInt', dst=li, src=lv)
    # ---- the budget
    cost, lcost, keep, q = (fb.reg(f64) for _ in range(4))
    px = qb  # implInlineBuyShares applies price impact only AFTER charging the entire lot
    fb.op('Mul', dst=lcost, a=lv, b=px)
    fb.op('Mov', dst=cost, src=lcost)
    fb.op('Mov', dst=keep, src=zero)
    nk = _uid('chd')
    fb.op('JNotEq', a=bid, b=zi, offset=nk)  # the bid keeps no deficit days: the win ends the match
    fb.op('JTrue', cond=blk_em, offset=nk)   # emergency block keeps CH_KEEP_SOL only (no deficit-day veto)
    fb.op('JSGte', a=net, b=zero, offset=nk)
    fb.op('Sub', dst=keep, a=zero, b=net)
    fb.op('Mul', dst=keep, a=keep, b=c_kd)
    fb.label(nk)
    fb.op('Add', dst=keep, a=keep, b=ksol)
    fb.op('Add', dst=keep, a=keep, b=wr)  # the war's Solari (`wr`, read before the stake line)
    fb.op('Add', dst=cost, a=cost, b=keep)
    # In `block` mode, downsize to the largest integer lot (1..lv-1) fitting in `cash - keep` (`cash` bypasses stuck sres on `blk_em`).
    bds = _uid('chbds')
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('block'))), b=zi, offset=bds)
    fb.op('JSLte', a=cost, b=cash, offset=bds)
    fb.op('JSLte', a=lv, b=one, offset=bds)
    fb.op('JSLte', a=px, b=zero, offset=bds)
    fb.op('Sub', dst=q, a=cash, b=keep)
    fb.op('JSLt', a=q, b=px, offset=bds)
    fb.op('SDiv', dst=q, a=q, b=px)
    fb.op('ToInt', dst=li, src=q)
    fb.op('ToSFloat', dst=lv, src=li)
    fb.op('Mul', dst=lcost, a=lv, b=px)
    fb.op('Add', dst=cost, a=lcost, b=keep)
    fb.label(bds)
    ri, nlog = fb.reg(i32), fb.reg(f64)
    note, buy, ok, lg = _uid('chn'), _uid('chy'), _uid('chok'), _uid('chlg')
    fb.op('Mov', dst=ri, src=zi)
    fb.op('Mov', dst=nlog, src=zero)
    fb.op('JNotEq', a=win, b=zi, offset=buy)  # the engine approved this exact winning lot
    # a besieged base or active detected enemy assassination spends on defense / CellSearch first: plain `stake` waits
    # (why `defend`, nothing spent); `route` / `bid` / `block` are the faction's way to end/save the match and stay
    sg = _uid('chsg')
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=sg)
    bks.own_base_siege(fb, b, cx, x, sg + 'y')
    asd = b.field(x, 'stateData')
    fb.op('JNull', reg=asd, offset=sg)
    ada = b.field(asd, 'assassinationDetected')
    fb.op('JNull', reg=ada, offset=sg)
    ad_arr = b.cast(b.field(ada, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ad_arr, offset=sg)
    fb.op('JSGt', a=b.field(ad_arr, 'length'), b=zi, offset=sg + 'y')
    fb.op('JAlways', offset=sg)
    fb.label(sg + 'y')
    fb.op('Mov', dst=why, src=fb.string('defend'))
    fb.op('JAlways', offset=note)
    fb.label(sg)
    # voluntary `stake` only: fill the army first (pause when free CP > CH_STAKE_CPF), except for cheap early shares
    # (`px <= CH_ARMY_CHEAP_PX`), MP-bottlenecked Solari hoards (`mp < CH_ARMY_MP_LOW`, `net > 0`, `sur >= CH_ARMY_MP_FREE`),
    # or when free Solari already covers full missing-CP refill + war reserve + kept floor + lot + CH_ARMY_SURPLUS;
    # never blocks block / route / bid
    cp_ok = _uid('chcp')
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=cp_ok)
    cpf, cpc = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=cpf, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', RES_CP)))
    fb.op('JSLte', a=cpf, b=b.const('f64', CH_STAKE_CPF), offset=cp_ok)
    fb.op('JSLte', a=px, b=b.const('f64', CH_ARMY_CHEAP_PX), offset=cp_ok)
    cp_mp = _uid('chcm')
    fb.op('JSLte', a=net, b=zero, offset=cp_mp)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', x, b.const('i32', DEN_RES_MP)),
          b=b.const('f64', CH_ARMY_MP_LOW), offset=cp_mp)
    fb.op('JSGte', a=sur, b=b.const('f64', CH_ARMY_MP_FREE), offset=cp_ok)
    fb.label(cp_mp)
    fb.op('Mul', dst=cpc, a=cpf, b=b.const('f64', CH_WAR_CP_SOL))
    fb.op('Add', dst=cpc, a=cpc, b=wr)
    fb.op('Add', dst=cpc, a=cpc, b=b.const('f64', CH_STAKE_FLOOR + CH_ARMY_SURPLUS))
    fb.op('Add', dst=cpc, a=cpc, b=lcost)
    fb.op('JSGte', a=free, b=cpc, offset=cp_ok)
    fb.op('Mov', dst=why, src=fb.string('army'))
    fb.op('JAlways', offset=note)
    fb.label(cp_ok)
    path_check(fb, b, cx, x, kind, mode, tgt, s, tot, qb, free, wr, why, note, sol_net=net, active_l2=act_l2)
    plan_stamp(fb, b, cx, x, t)   # the path is paid (or a route / bid / block): a funded stake plan
    pool_ok, px_ok, stk_ok = _uid('chpo'), _uid('chpx'), _uid('chst')
    fb.op('JSGte', a=lv, b=one, offset=pool_ok)  # an empty pool: nothing to buy, nothing called
    fb.op('Mov', dst=why, src=fb.string('pool'))
    fb.op('JAlways', offset=note)
    fb.label(pool_ok)
    fb.op('JSLte', a=px, b=ceil, offset=px_ok)  # value: a lot dearer than the objective's ceiling is not bought, nothing spent
    px_no = _uid('chpxn')
    fb.op('JTrue', cond=prekill, offset=px_no)
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=px_no)
    fb.op('JSLte', a=net, b=zero, offset=px_no)
    fb.op('JSGt', a=px, b=b.const('f64', CH_STAKE_MAX_PX), offset=px_no)
    fb.op('Mul', dst=q, a=px, b=lot_f)  # reuse spent `q` reg: surplus >= 5 * px clears voluntary stake price gate
    fb.op('JSGte', a=sur, b=q, offset=px_ok)
    fb.label(px_no)
    fb.op('Mov', dst=why, src=fb.string('price'))
    fb.op('JAlways', offset=note)
    fb.label(px_ok)
    fb.op('JSLte', a=cost, b=cash, offset=stk_ok)
    fb.op('Mov', dst=why, src=fb.string('budget'))
    wrc = fb.reg(f64)
    fb.op('Sub', dst=wrc, a=cost, b=wr)
    fb.op('JSGt', a=wrc, b=cash, offset=note)  # short even without the war's share: plain budget
    fb.op('Mov', dst=why, src=fb.string('war'))  # affordable but for the war's Solari
    fb.op('JAlways', offset=note)
    fb.label(stk_ok)
    # voluntary `stake` only: keep sol - sres - lot_cost >= max(400, CH_STAKE_FLOOR - 2 * max(0, net))
    # so low/negative-income economies keep 1000 Solari buffer while strong net income (+300/d -> 400) buys smoothly
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=buy)
    srem, sflr, sdec = (fb.reg(f64) for _ in range(3))
    fb.op('Mov', dst=sflr, src=b.const('f64', CH_STAKE_FLOOR))
    sfl_ok = _uid('chsf')
    fb.op('JSLte', a=net, b=zero, offset=sfl_ok)
    fb.op('Mul', dst=sdec, a=net, b=b.const('f64', CH_STAKE_FLOOR_SLOPE))
    fb.op('Sub', dst=sflr, a=sflr, b=sdec)
    fb.op('JSGte', a=sflr, b=b.const('f64', CH_STAKE_FLOOR_MIN), offset=sfl_ok)
    fb.op('Mov', dst=sflr, src=b.const('f64', CH_STAKE_FLOOR_MIN))
    fb.label(sfl_ok)
    fb.op('Sub', dst=srem, a=sol, b=sres)
    fb.op('Sub', dst=srem, a=srem, b=lcost)
    fb.op('JSGte', a=srem, b=sflr, offset=buy)
    fb.op('Mov', dst=why, src=fb.string('budget'))
    fb.op('JAlways', offset=note)
    fb.label(buy)
    fb.op('EnumIndex', dst=ri, value=b.call('logic.state.ChoamMarket.buyShares', market, li, x,
                                            _null_arg(fb, cx, 'logic.state.ChoamMarket.buyShares', 3)))
    fb.op('JEq', a=ri, b=b.const('i32', 1), offset=ok)
    fb.op('Mov', dst=why, src=fb.string('refused'))
    fb.op('JAlways', offset=note)
    fb.label(ok)
    # ---- bought: what it cost and where the stake stands
    s1, sol1, bp1 = (fb.reg(f64) for _ in range(3))
    fb.op('Mov', dst=s1, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_SHARE)))
    fb.op('Mov', dst=sol1, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_SOLARI)))
    fb.op('Sub', dst=cost, a=sol, b=sol1)
    fb.op('Mul', dst=bp1, a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', market, x), b=bpk)
    fb.op('Mov', dst=nlog, src=lv)
    b.call('haxe.ds.ObjectMap.set', minem, fb.dyn(x), fb.dyn(t))  # the settlement record of this tick is ours (`chtx` src mod)
    fb.op('JAlways', offset=lg)
    fb.label(note)
    # ---- not bought (budget / refused): one row per CH_REFUSE_LOG s
    _throttle(fb, b, cx, CH_REFUSED, x, CH_REFUSE_LOG, nb)
    fb.op('Mov', dst=cost, src=zero)
    fb.op('Mov', dst=s1, src=s)
    fb.op('Mov', dst=bp1, src=bp)
    fb.label(lg)
    _log_ev(fb, b, cx, helpers, 'chbuy',
            [('f', fb.get(x, 'kind')), ('why', why), ('m', mode), ('px', px), ('ceil', ceil), ('eta', d), ('n', nlog), ('cost', cost), ('sh', s), ('sh1', s1), ('bp', bp),
             ('bp1', bp1), ('tgt%', tgt), ('can', ri), ('tot', tot), ('open', po), ('free', free), ('war', wr),
             ('vd', bks.plan_did(fb, b, cx, x))])
    fb.label(nb)


def _txn_rows(fb, b, cx, helpers, market, x):
    """Row `chtx` for every settlement record of faction register `x` not yet written (the engine's own record,
    `ChoamMarket.transactionHistories[holder]`: time, price, signed qty, written by `implInlineBuyShares` / `implInlineSellShares`
    when the purchase or sale succeeds, whoever calls it: our `_stake_buy`, vanilla's checkCHOAMShares through virtual dispatch
    (which `trace` cannot wrap), the market window). Read-only: no call to the market, no decision re-run, no random draw.
    Fields: f, src (`mod` = a buy at the game time of our own purchase, map CH_MINE; `ai` = the faction's vanilla logic or its
    auto-transaction; `human`), q signed lot, px% settled price per share (x100), cost = q x px, tt the record's game time. A
    record of an unknown source is `ai`, not a guess about which vanilla routine. The cursor map CH_TXN holds how many records
    were written."""
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    done, fin, head, nm, nc, hs, pos, skp = (_uid(n) for n in ('chxd', 'chxf', 'chxh', 'chxm', 'chxc', 'chxa', 'chxp', 'chxs'))
    zero, half = b.const('f64', 0), b.const('f64', 0.5)
    hist = b.field(market, 'transactionHistories')
    fb.op('JNull', reg=hist, offset=done)
    arr = b.cast(b.call('haxe.ds.BalancedTree.get', hist, fb.dyn(b.call('logic.state.ChoamMarket.getHolder', market, x))),
                 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=done)
    n = b.field(arr, 'length')
    txm, minem = _global_map(fb, b, cx, CH_TXN), _global_map(fb, b, cx, CH_MINE)
    cur = fb.reg(i32)
    fb.op('Mov', dst=cur, src=b.const('i32', 0))
    v = b.call('haxe.ds.ObjectMap.get', txm, fb.dyn(x))
    fb.op('JNull', reg=v, offset=nc)
    fb.op('SafeCast', dst=cur, src=v)
    fb.label(nc)
    fb.op('JSLte', a=cur, b=n, offset=head)
    fb.op('Mov', dst=cur, src=n)  # the record list shrank: start again from its end
    b.loop_head(head)
    fb.op('JSGte', a=cur, b=n, offset=fin)
    rec = b.call('hl.types.ArrayObj.getDyn', arr, cur)
    fb.op('Incr', dst=cur)
    fb.op('JNull', reg=rec, offset=head)
    qd = fb.get(rec, 'qty')
    fb.op('JNull', reg=qd, offset=head)
    q, pr, tm, mt, dd, cost = (fb.reg(f64) for _ in range(6))
    fb.op('SafeCast', dst=q, src=qd)
    fb.op('Mov', dst=pr, src=zero)
    v = fb.get(rec, 'price')
    fb.op('JNull', reg=v, offset=skp)
    fb.op('SafeCast', dst=pr, src=v)
    fb.label(skp)
    skt = _uid('chxt')
    fb.op('Mov', dst=tm, src=zero)
    v = fb.get(rec, 'time')
    fb.op('JNull', reg=v, offset=skt)
    fb.op('SafeCast', dst=tm, src=v)
    fb.label(skt)
    src = fb.reg(string)
    fb.op('Mov', dst=src, src=fb.string('ai'))
    fb.op('JNotNull', reg=b.field(x, 'aiController'), offset=hs)
    fb.op('Mov', dst=src, src=fb.string('human'))
    fb.label(hs)
    fb.op('JSLte', a=q, b=zero, offset=nm)  # a sale is never ours
    v = b.call('haxe.ds.ObjectMap.get', minem, fb.dyn(x))
    fb.op('JNull', reg=v, offset=nm)
    fb.op('SafeCast', dst=mt, src=v)
    fb.op('Sub', dst=dd, a=tm, b=mt)
    fb.op('JSGte', a=dd, b=zero, offset=pos)
    fb.op('Sub', dst=dd, a=zero, b=dd)
    fb.label(pos)
    fb.op('JSGte', a=dd, b=half, offset=nm)
    fb.op('Mov', dst=src, src=fb.string('mod'))
    fb.label(nm)
    fb.op('Mul', dst=cost, a=q, b=pr)
    _log_ev(fb, b, cx, helpers, 'chtx', [('f', fb.get(x, 'kind')), ('src', src), ('q', q), ('px%', pr), ('cost', cost), ('tt', tm)])
    fb.op('JAlways', offset=head)
    fb.label(fin)
    b.call('haxe.ds.ObjectMap.set', txm, fb.dyn(x), fb.dyn(n))
    fb.label(done)


def build_choam_tick(cx, helpers):
    """(AIMilitary, dt) -> void, in the tick chain before the victory rules: observe the market, publish CH_FINISH."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    guard = fb.try_()
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    market = b.field(st, 'choamMarket')
    fb.op('JNull', reg=market, offset='end')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', market), offset='end')
    _throttle(fb, b, cx, 'chtk', market, CH_T, 'end')
    t = fb.reg(f64)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    zero, one, none = b.const('f64', 0), b.const('f64', 1), b.const('f64', CH_NONE)
    half, bpk = _ratio(fb, b, 0.5), b.const('f64', 10000)
    c_gen, c_imp = _ratio(fb, b, CH_GEN_D), _ratio(fb, b, CH_IMPACT)
    c_mh_gen = _ratio(fb, b, CH_MH_RELEASE_D + CH_GEN_D)
    c_same, c_day = b.const('f64', CH_SAME_CD_D), b.const('f64', CH_DAY_S)
    c_gbp = b.const('f64', CH_GROW_BP)
    c_ghalf, c_gcap = _ratio(fb, b, CH_GROW_HALF), _ratio(fb, b, CH_GROW_CAP)
    s_money, s_cd, s_pool = fb.string('money'), fb.string('cd'), fb.string('pool')
    s_now, s_win = fb.string('now'), fb.string('win')
    tot, opn, mh = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('ToSFloat', dst=tot, src=b.field(market, 'totalShares'))
    fb.op('ToSFloat', dst=opn, src=b.field(market, 'openShares'))
    fb.op('ToSFloat', dst=mh, src=b.field(market, 'minorHousesShares'))
    fb.op('JSLte', a=tot, b=zero, offset='end')
    lot = b.const('i32', CH_LOT)
    lot_f = b.const('f64', CH_LOT)
    chsh, chtt, chrs, chlr, fin, limm = (_global_map(fb, b, cx, n) for n in
                                         ('chsh', 'chtt', 'chrs', 'chlr', CH_FINISH, CH_LIMIT))
    i = fb.reg(i32)
    x = fb.reg(cx.t('ent.Faction'))
    s, bp, qb, qs, cd, sol, net, pnet, kf, d = (fb.reg(f64) for _ in range(10))
    can, can5, cc = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    lim, why = fb.reg(string), fb.reg(string)
    chop, chsl = _global_map(fb, b, cx, CH_LAST_OPEN), _global_map(fb, b, cx, CH_LAST_SOL)
    s_held = fb.string('held')
    blkm = _global_map(fb, b, cx, CH_BLOCK)
    # shares held by every shareholder (a player that is no shareholder / has no main base is not counted)
    sall, sum_ccap, sum_rcap, n_buy = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=sall, src=zero)
    fb.op('Mov', dst=sum_ccap, src=zero)
    fb.op('Mov', dst=sum_rcap, src=zero)
    fb.op('Mov', dst=n_buy, src=zero)
    sy, soly, nety, qy, ccap, rcap, cp, rtot = (fb.reg(f64) for _ in range(8))
    fb.op('Mul', dst=rtot, a=_ratio(fb, b, CH_RIVAL_MIN), b=tot)
    capm, capcm, caprm, takem = (_global_map(fb, b, cx, n) for n in (CH_CAP, CH_CAP_CASH, CH_CAP_RATE, CH_TAKE))
    netm = _global_map(fb, b, cx, CH_NET_EMA)
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('cs_l')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='cs_d')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='cs_l')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='cs_l')
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', market, x), offset='cs_l')
    fb.op('Mov', dst=sy, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_SHARE)))
    fb.op('Add', dst=sall, a=sall, b=sy)
    _pub_sol_net(fb, b, cx, x, t, nety)  # public 10-day EMA of Solari net production (sec4 safe)
    # active buyer: only a holder already holding >= CH_RIVAL_MIN (10%) of total shares (uniform across AIs and humans).
    # Splits capacity into cash-in-shares (`chcc`) and daily smoothed rate-in-shares (`chcr`) so pass 2 evaluates rival take
    # over each contender's own finish horizon `d` days (bounded by cooldown and supply), not 99 days of instant spikes.
    fb.op('Mov', dst=ccap, src=zero)
    fb.op('Mov', dst=rcap, src=zero)
    fb.op('Mov', dst=cp, src=zero)
    fb.op('JSLt', a=sy, b=rtot, offset='cs_s')
    fb.op('Mov', dst=qy, src=b.call('logic.state.ChoamMarket.getShareBuyPrice', market, x))
    fb.op('JSLte', a=qy, b=zero, offset='cs_s')
    fb.op('Mov', dst=soly, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_SOLARI)))
    fb.op('JSGte', a=soly, b=zero, offset='cs_sp')
    fb.op('Mov', dst=soly, src=zero)
    fb.label('cs_sp')
    fb.op('SDiv', dst=ccap, a=soly, b=qy)
    fb.op('JSGte', a=nety, b=zero, offset='cs_n')
    fb.op('Mov', dst=nety, src=zero)
    fb.label('cs_n')
    fb.op('SDiv', dst=rcap, a=nety, b=qy)
    fb.op('Mul', dst=cp, a=rcap, b=none)
    fb.op('Add', dst=cp, a=cp, b=ccap)
    fb.op('Add', dst=n_buy, a=n_buy, b=one)
    fb.label('cs_s')
    b.call('haxe.ds.ObjectMap.set', capm, fb.dyn(x), fb.dyn(cp))
    b.call('haxe.ds.ObjectMap.set', capcm, fb.dyn(x), fb.dyn(ccap))
    b.call('haxe.ds.ObjectMap.set', caprm, fb.dyn(x), fb.dyn(rcap))
    fb.op('Add', dst=sum_ccap, a=sum_ccap, b=ccap)
    fb.op('Add', dst=sum_rcap, a=sum_rcap, b=rcap)
    fb.op('JAlways', offset='cs_l')
    fb.label('cs_d')
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('ch_l')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='end')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='ch_l')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='ch_l')  # eliminated: no estimate, no row
    # a faction that is no shareholder (not in startPlayers) has no transaction history: the cooldown read would throw
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', market, x), offset='ch_l')
    fb.op('ToSFloat', dst=opn, src=b.field(market, 'openShares'))  # fresh: an earlier faction of this pass may have bought
    fb.op('Mov', dst=s, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_SHARE)))
    fb.op('Mul', dst=bp, a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', market, x), b=bpk)
    fb.op('Mov', dst=qb, src=b.call('logic.state.ChoamMarket.getShareBuyPrice', market, x))
    fb.op('Mov', dst=qs, src=b.call('logic.state.ChoamMarket.getShareSellPrice', market, x))
    fb.op('Mov', dst=cd, src=b.call('logic.state.ChoamMarket.getTimeToNextTransaction', market, x,
                                    _null_arg(fb, cx, 'logic.state.ChoamMarket.getTimeToNextTransaction', 2)))
    fb.op('EnumIndex', dst=can, value=b.call('logic.state.ChoamMarket.checkBuyShares', market, lot, x,
                                             _null_arg(fb, cx, 'logic.state.ChoamMarket.checkBuyShares', 3)))
    # the same refusal check for the lot WE buy (CH_BUY_LOT, or the pool when it holds fewer; at least 1 so an empty pool reads
    # NotEnoughSharesToBuy): `can` is the 20-lot vanilla tries, and a refusal of 20 says nothing about 5
    l5, l5i = fb.reg(f64), fb.reg(i32)
    k5 = _uid('chk5')
    fb.op('Mov', dst=l5, src=b.const('f64', CH_BUY_LOT))
    fb.op('JSGte', a=opn, b=l5, offset=k5)
    fb.op('Mov', dst=l5, src=opn)
    fb.label(k5)
    k6 = _uid('chk6')
    fb.op('JSGte', a=l5, b=one, offset=k6)
    fb.op('Mov', dst=l5, src=one)
    fb.label(k6)
    fb.op('ToInt', dst=l5i, src=l5)
    fb.op('EnumIndex', dst=can5, value=b.call('logic.state.ChoamMarket.checkBuyShares', market, l5i, x,
                                              _null_arg(fb, cx, 'logic.state.ChoamMarket.checkBuyShares', 3)))
    fb.op('Mul', dst=cc, a=can, b=b.const('i32', CH_CHECK_MUL))
    fb.op('Add', dst=cc, a=cc, b=can5)
    fb.op('Mov', dst=sol, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_SOLARI)))
    fb.op('Mov', dst=net, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', RES_SOLARI)))
    fb.op('Mov', dst=pnet, src=net)
    _map_val(fb, b, cx, netm, x, 'ch_np', dst=pnet)  # public smoothed Solari net from pass 1 (sec4 safe)
    fb.label('ch_np')
    free, sres, bck_held = available_cash(fb, b, cx, st, x, t, sol)

    def need(days):
        """f64 register: shares to buy to hold more than half of the total after `days` of generation."""
        k = fb.reg(f64)
        fb.op('Mul', dst=k, a=days, b=c_gen)
        fb.op('Add', dst=k, a=k, b=one)
        fb.op('Mul', dst=k, a=k, b=tot)
        return bonus_shortfall(fb, b, cx, s, k, *WIN_FRAC)

    def limits(k, cash, rate):
        """d / lim = the largest of the money, cooldown and pool limits for k shares, each capped at CH_NONE."""
        dm, dc, dp, q, cost, rem, mhr = (fb.reg(f64) for _ in range(7))
        u1, u1g, u1c, u2, u3, u3m, u3g, u4, u5, u6 = (_uid('chu') for _ in range(10))
        fb.op('SDiv', dst=q, a=k, b=tot)
        fb.op('Mul', dst=q, a=q, b=c_imp)
        fb.op('Add', dst=q, a=q, b=one)
        fb.op('Mul', dst=cost, a=k, b=qb)
        fb.op('Mul', dst=cost, a=cost, b=q)
        fb.op('Mov', dst=dm, src=zero)
        fb.op('JSLte', a=cost, b=cash, offset=u1)
        fb.op('Mov', dst=dm, src=none)
        fb.op('JSLte', a=rate, b=zero, offset=u1)
        fb.op('Sub', dst=dm, a=cost, b=cash)
        fb.op('SDiv', dst=dm, a=dm, b=rate)
        # Account for late-game Solari economy growth and 10-day EMA lag once holding >= CH_GROW_BP (25%):
        # dm_adj = dm / min(CH_GROW_CAP, 1 + CH_GROW_HALF * dm); short horizons stay ~linear and poor holders still hit CH_NONE.
        fb.op('JSLt', a=bp, b=c_gbp, offset=u1g)
        fb.op('Mul', dst=q, a=dm, b=c_ghalf)
        fb.op('Add', dst=q, a=q, b=one)
        fb.op('JSLte', a=q, b=c_gcap, offset=u1c)
        fb.op('Mov', dst=q, src=c_gcap)
        fb.label(u1c)
        fb.op('SDiv', dst=dm, a=dm, b=q)
        fb.label(u1g)
        fb.op('JSLte', a=dm, b=none, offset=u1)
        fb.op('Mov', dst=dm, src=none)
        fb.label(u1)
        fb.op('SDiv', dst=dc, a=cd, b=c_day)
        fb.op('Mul', dst=q, a=k, b=c_same)
        fb.op('SDiv', dst=q, a=q, b=tot)
        fb.op('Add', dst=dc, a=dc, b=q)
        fb.op('JSLte', a=dc, b=none, offset=u2)
        fb.op('Mov', dst=dc, src=none)
        fb.label(u2)
        fb.op('Mov', dst=dp, src=zero)
        fb.op('JSLte', a=k, b=opn, offset=u3)
        fb.op('Sub', dst=rem, a=k, b=opn)
        # When openShares < CH_LOT (20), vanilla cannot buy a 20-share lot to trigger Minor Houses sales;
        # pace pool-wait days using generation rate CH_GEN_D instead of CH_MH_RELEASE_D + CH_GEN_D.
        fb.op('JSLt', a=opn, b=lot_f, offset=u3g)
        fb.op('Mul', dst=mhr, a=tot, b=c_mh_gen)  # Minor Houses release + share generation per day
        fb.op('JSGt', a=rem, b=mh, offset=u3m)
        fb.op('SDiv', dst=dp, a=rem, b=mhr)
        fb.op('JAlways', offset=u3 + 'c')
        fb.label(u3m)
        fb.op('SDiv', dst=dp, a=mh, b=mhr)
        fb.op('Sub', dst=rem, a=rem, b=mh)
        fb.label(u3g)
        fb.op('Mul', dst=q, a=tot, b=c_gen)
        fb.op('SDiv', dst=rem, a=rem, b=q)
        fb.op('Add', dst=dp, a=dp, b=rem)
        fb.label(u3 + 'c')
        fb.op('JSLte', a=dp, b=none, offset=u3)
        fb.op('Mov', dst=dp, src=none)
        fb.label(u3)
        fb.op('Mov', dst=d, src=dm)
        fb.op('Mov', dst=lim, src=s_money)
        fb.op('JSGte', a=d, b=dc, offset=u4)
        fb.op('Mov', dst=d, src=dc)
        fb.op('Mov', dst=lim, src=s_cd)
        fb.label(u4)
        fb.op('JSGte', a=d, b=dp, offset=u5)
        fb.op('Mov', dst=d, src=dp)
        fb.op('Mov', dst=lim, src=s_pool)
        fb.label(u5)
        fb.op('JSGt', a=d, b=zero, offset=u6)
        fb.op('Mov', dst=lim, src=s_now)
        fb.label(u6)

    fb.op('Mov', dst=d, src=zero)
    fb.op('Mov', dst=lim, src=s_win)
    k0 = need(zero)
    fb.op('Mov', dst=kf, src=k0)
    fb.op('JSLte', a=k0, b=zero, offset='ch_set')  # already above half: the game's own check ends the match
    # competition: a share held by another player never comes back to the pool (no steal; a sale is the holder's choice), so
    # x's reach is the total minus what the others hold. bk = the shares the others must still add together for it to stay
    # under half of the total after CH_NONE days of generation; none left to add: held (no finish, nobody can win by it)
    th, bk = fb.reg(f64), fb.reg(f64)
    fb.op('Mul', dst=th, a=c_gen, b=none)
    fb.op('Add', dst=th, a=th, b=one)
    fb.op('Mul', dst=th, a=th, b=tot)
    fb.op('Mul', dst=th, a=th, b=half)
    fb.op('Sub', dst=bk, a=th, b=sall)
    fb.op('Add', dst=bk, a=bk, b=s)
    b.call('haxe.ds.ObjectMap.remove', takem, fb.dyn(x))
    fb.op('JSLte', a=bk, b=zero, offset='ch_hd')  # the others already hold >= half of the 99-day diluted total
    limits(k0, sol, pnet)  # published chfin/chlim must not leak private reserved Solari (`sres`, `reserve.held`, `solema`)
    k1 = need(d)  # the total grew while the first estimate ran
    fb.op('Mov', dst=kf, src=k1)
    limits(k1, sol, pnet)
    # the contest for the pool over x's own finish horizon `d` days: other active buyers (holding >= CH_RIVAL_MIN) can take
    # at most the lesser of their cash + smoothed income over `d` days (at the climbed price `tq`), their combined buy
    # cooldown over `d` days (`obuy x d / CH_SAME_CD_D x tot`), and the market supply over `d` days (`c_gen x d x tot + opn + mh`)
    tk, tr, tq, tz, obuy, tcd = (fb.reg(f64) for _ in range(6))
    fb.op('Mov', dst=tk, src=zero)
    fb.op('Mov', dst=tr, src=zero)
    v = b.call('haxe.ds.ObjectMap.get', capcm, fb.dyn(x))
    fb.op('JNull', reg=v, offset='ch_nc1')
    fb.op('SafeCast', dst=tk, src=v)
    fb.label('ch_nc1')
    v = b.call('haxe.ds.ObjectMap.get', caprm, fb.dyn(x))
    fb.op('JNull', reg=v, offset='ch_nc2')
    fb.op('SafeCast', dst=tr, src=v)
    fb.label('ch_nc2')
    fb.op('Sub', dst=tk, a=sum_ccap, b=tk)
    fb.op('Sub', dst=tr, a=sum_rcap, b=tr)
    fb.op('Mul', dst=tr, a=tr, b=d)
    fb.op('Add', dst=tk, a=tk, b=tr)
    fb.op('JSGte', a=tk, b=zero, offset='ch_t0')
    fb.op('Mov', dst=tk, src=zero)
    fb.label('ch_t0')
    fb.op('SDiv', dst=tq, a=k0, b=tot)
    fb.op('Mul', dst=tq, a=tq, b=c_imp)
    fb.op('Add', dst=tq, a=tq, b=one)
    fb.op('SDiv', dst=tk, a=tk, b=tq)
    fb.op('Mov', dst=obuy, src=n_buy)
    fb.op('JSLt', a=s, b=rtot, offset='ch_ob')
    fb.op('JSLte', a=qb, b=zero, offset='ch_ob')
    fb.op('Sub', dst=obuy, a=obuy, b=one)
    fb.label('ch_ob')
    fb.op('SDiv', dst=tcd, a=d, b=c_same)
    fb.op('Mul', dst=tcd, a=tcd, b=tot)
    fb.op('Mul', dst=tcd, a=tcd, b=obuy)
    fb.op('JSLte', a=tk, b=tcd, offset='ch_tc')
    fb.op('Mov', dst=tk, src=tcd)
    fb.label('ch_tc')
    fb.op('Mul', dst=tz, a=c_gen, b=d)
    fb.op('Mul', dst=tz, a=tz, b=tot)
    fb.op('Add', dst=tz, a=tz, b=opn)
    fb.op('Add', dst=tz, a=tz, b=mh)
    fb.op('JSLte', a=tk, b=tz, offset='ch_tk')
    fb.op('Mov', dst=tk, src=tz)
    fb.label('ch_tk')
    b.call('haxe.ds.ObjectMap.set', takem, fb.dyn(x), fb.dyn(tk))
    fb.op('Mul', dst=tz, a=c_gen, b=d)
    fb.op('Add', dst=tz, a=tz, b=one)
    fb.op('Mul', dst=tz, a=tz, b=tot)
    fb.op('Mul', dst=tz, a=tz, b=half)
    fb.op('Sub', dst=tz, a=tz, b=sall)
    fb.op('Add', dst=tz, a=tz, b=s)
    fb.op('Sub', dst=tz, a=tz, b=tk)
    fb.op('JSGt', a=tz, b=zero, offset='ch_nb')  # th(d) - (others' holdings + what active rivals can take in d days) > 0: unheld
    fb.label('ch_hd')
    fb.op('Mov', dst=d, src=none)
    fb.op('Mov', dst=lim, src=s_held)
    b.call('haxe.ds.ObjectMap.remove', blkm, fb.dyn(x))
    fb.op('JAlways', offset='ch_set')
    fb.label('ch_nb')
    b.call('haxe.ds.ObjectMap.set', blkm, fb.dyn(x), fb.dyn(bk))
    fb.label('ch_set')
    b.call('haxe.ds.ObjectMap.set', fin, fb.dyn(x), fb.dyn(d))
    b.call('haxe.ds.ObjectMap.set', limm, fb.dyn(x), fb.dyn(lim))
    # what changed since this faction's previous pass (0 at its first sight): shares, total, pool, Solari, and the kind of change
    # (`dk`): buy / sale (shares up / down, the total unchanged) / dil (shares AND the total down: CHOAMDilution, which retracts a
    # holder's shares and removes them from the pool) / tot (only the total moved: a generation or a defeat)
    dsh, dtt, dop, dsl, pv = (fb.reg(f64) for _ in range(5))
    dk = fb.reg(string)
    for r in (dsh, dtt, dop, dsl):
        fb.op('Mov', dst=r, src=zero)
    dend, dk1, dk2, dkd = _uid('chde'), _uid('chd1'), _uid('chd2'), _uid('chdk')
    for mp, cur, dst in ((chsh, s, dsh), (chtt, tot, dtt), (chop, opn, dop), (chsl, sol, dsl)):
        v = b.call('haxe.ds.ObjectMap.get', mp, fb.dyn(x))
        fb.op('JNull', reg=v, offset=dend)
        fb.op('SafeCast', dst=pv, src=v)
        fb.op('Sub', dst=dst, a=cur, b=pv)
    fb.label(dend)
    fb.op('Mov', dst=dk, src=fb.string('none'))
    fb.op('JSLte', a=dsh, b=zero, offset=dk1)
    fb.op('Mov', dst=dk, src=fb.string('buy'))
    fb.op('JAlways', offset=dkd)
    fb.label(dk1)
    fb.op('JSGte', a=dsh, b=zero, offset=dk2)
    fb.op('Mov', dst=dk, src=fb.string('sale'))
    fb.op('JSGte', a=dtt, b=zero, offset=dkd)
    fb.op('Mov', dst=dk, src=fb.string('dil'))
    fb.op('JAlways', offset=dkd)
    fb.label(dk2)
    fb.op('JEq', a=dtt, b=zero, offset=dkd)
    fb.op('Mov', dst=dk, src=fb.string('tot'))
    fb.label(dkd)
    # transition: why this faction's row is written now (none: it is not)
    fb.op('Mov', dst=why, src=fb.string('none'))
    ls, lt, age = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    lr = fb.reg(i32)
    v = b.call('haxe.ds.ObjectMap.get', chsh, fb.dyn(x))
    fb.op('JNull', reg=v, offset='ch_seed')
    fb.op('SafeCast', dst=ls, src=v)
    fb.op('JSLte', a=s, b=ls, offset='ch_n1')
    fb.op('Mov', dst=why, src=fb.string('buy'))
    fb.op('JAlways', offset='ch_dec')
    fb.label('ch_n1')
    fb.op('JSGte', a=s, b=ls, offset='ch_n2')
    fb.op('Mov', dst=why, src=fb.string('sell'))
    fb.op('JAlways', offset='ch_dec')
    fb.label('ch_n2')
    v = b.call('haxe.ds.ObjectMap.get', chtt, fb.dyn(x))
    fb.op('JNull', reg=v, offset='ch_seed')
    fb.op('SafeCast', dst=lt, src=v)
    fb.op('JEq', a=tot, b=lt, offset='ch_n3')
    fb.op('Mov', dst=why, src=fb.string('gen'))
    fb.op('JAlways', offset='ch_dec')
    fb.label('ch_n3')
    v = b.call('haxe.ds.ObjectMap.get', chrs, fb.dyn(x))
    fb.op('JNull', reg=v, offset='ch_seed')
    fb.op('SafeCast', dst=lr, src=v)
    fb.op('JEq', a=cc, b=lr, offset='ch_n4')
    fb.op('Mov', dst=why, src=fb.string('chk'))
    fb.op('JAlways', offset='ch_dec')
    fb.label('ch_n4')
    _age(fb, b, cx, chlr, x, t, 'ch_seed', dst=age)
    fb.op('JSLt', a=age, b=b.const('f64', CH_BEAT), offset='ch_nl')
    fb.op('Mov', dst=why, src=fb.string('beat'))
    fb.op('JAlways', offset='ch_dec')
    fb.label('ch_seed')
    fb.op('Mov', dst=why, src=fb.string('seed'))
    fb.label('ch_dec')
    b.call('haxe.ds.ObjectMap.set', chlr, fb.dyn(x), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'choam',
            [('f', fb.get(x, 'kind')), ('why', why), ('sh', s), ('bp', bp), ('tot', tot), ('open', opn), ('mh', mh),
             ('qb%', qb), ('qs%', qs), ('cd', cd), ('can', can), ('can5', can5), ('sol', sol), ('sres', sres), ('soln', net),
             ('need', kf), ('eta', d), ('lim', lim), ('dk', dk), ('dsh', dsh), ('dtot', dtt), ('dopn', dop), ('dsol', dsl)])
    fb.label('ch_nl')
    b.call('haxe.ds.ObjectMap.set', chsh, fb.dyn(x), fb.dyn(s))
    b.call('haxe.ds.ObjectMap.set', chtt, fb.dyn(x), fb.dyn(tot))
    b.call('haxe.ds.ObjectMap.set', chrs, fb.dyn(x), fb.dyn(cc))
    b.call('haxe.ds.ObjectMap.set', chop, fb.dyn(x), fb.dyn(opn))
    b.call('haxe.ds.ObjectMap.set', chsl, fb.dyn(x), fb.dyn(sol))
    _stake_buy(fb, b, cx, helpers, st, market, facs, x, t, s, bp, tot, qb, sol, sres, net, free, d, bck_held)  # after the stores: the next pass logs `buy`
    _txn_rows(fb, b, cx, helpers, market, x)  # a winning buy has no next tick to collect its receipt
    fb.op('JTrue', cond=b.call('logic.state.State.hasGameEnded', st), offset='end')
    fb.op('JAlways', offset='ch_l')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
