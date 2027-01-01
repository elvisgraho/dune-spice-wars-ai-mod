"""The first-line stake path (docs/AI-POLICY.md "CHOAM stake": the path to the line). Called by `rules/choam.py` `_stake_buy`.

The Prime Investor bonus starts strictly above the first CHOAM level line (CH_LINE_1 of the total)
(data `CMarket_Bonus_Thresholds`; docs/REVERSING.md "CHOAM market"). So a stake is worth buying only when the whole path to
the line gets paid. Match 20261218-112940 (c563968): Harkonnen bought lots of 5 whenever Solari were free (10 -> 45 shares by
g1432, 100 at g4962) while the total grew 1000 -> 1364 (generation, CH_GEN_D a day), so the line ran from 100 to 136 shares
ahead of it, the war chest closed the purse from g4917 and 4.5k Solari bought no bonus. A lot was priced alone; the path
never was.

Each pass of a stake-mode faction under its first line (not Corrino: its buff is per 1%, not per line) prices the whole
shortfall to the line (`c0`) and buys on only while it is paid: the free Solari less the war's own Solari and the kept floor
(`F`), plus the net income over the run itself (a run of `kb` shares takes CH_COOLDOWN_D x kb / total days: the same-direction
cooldown is 25 days per whole market, whatever the lot). Else nothing is bought and nothing is sold (why `path`). The run's
average share price combines the two engine terms from decompiled `ChoamMarket.implInlineBuyShares` and `computeSharesPrice`
(f@14253): multiplicative transaction + Minor Houses ratio rise `qb x (1 + CH_RUN_MUL x kf)` plus the additive pool-drain drift
`(CH_RUN_ADD / total) x kf` (`CMarket_Share_Price_NullAugment 3000 / totalShares` x volatility over the run). Overturns
08da5e4's pure exponential `CH_RUN_IMPACT = 10` fit (match 20261218-125938 g1528-1558, where `qb` was still climbing toward
`getTargetPrice` even with 0 purchases: in 20261219-102441 with 0 buys `qb` rose 28.3 -> 49.6, and `exp(10 x kf)` overpriced
Harkonnen's 10% run at g6737 by +42%, 11846 vs 8354 actual, blocking all 90 Harkonnen passes even at 11676 free Solari;
20261218-182515 Atreides' live 100-share run paid 5650 = 1.22x initial quote).

Built after match 20261218-125938 (689d0d3), which refuted the earlier design (c5681f4: sell a stranded stake): Harkonnen bought
310 shares for 15846 Solari and sold 315 for 10336, 63 runs of 8 lots up and 8 down. Every sale was q -5, our lot, never
vanilla's 1 share: vanilla's `checkCHOAMShares` (buy and sale) is skipped for every AI of ours (rules/siegespend.py, cb3e6cf), and
`chtx` called every sale `ai` because "a sale is never ours". The run started on income over CH_NONE days (74 days at 28 a day),
the quote outran the model, the test failed after 40 shares and the sale paid 0.8 / 1.4 of the quote (43% gone) to start the run
over. Held shares cost nothing (no upkeep, no dividend, the pool they left stays out), a sale always costs the spread, so a faction
holds what it bought and never sells; it starts only a run that the Solari in hand and the income of the run itself pay."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.solcarry import solari_carry

CH_RUN_MUL = 1.0       # multiplicative average rise per unit of kb / total (transaction impact 0.75 + Minor Houses ratio shift)
CH_RUN_ADD = 150000    # additive pool-drain drift scale divided by totalShares per unit of kb / total (CMarket_Share_Price_NullAugment 3000 x BuyFactor 1.4 x 10 ticks/d x 12.5 d x ~0.29 vol)
CH_COOLDOWN_D = 25     # days: the same-direction cooldown of the whole market (CMarket_Transaction_Same_Cooldown, docs/REVERSING.md "Cooldown")
CH_CORRINO_STAKE_NET = 120.0   # min Solari net/day for Corrino's per-1% `stake` exemption at normal prices (outside active L2 camp)
CH_CORRINO_CHEAP_PX = 120.0    # max share quote `qb` for Corrino's early cheap-CHOAM buying (per-1% buff + market price defense)
CH_CORRINO_CHEAP_NET = 30.0    # min Solari net/day floor for cheap-CHOAM exemption (CH_STAKE_FLOOR / reserve.held / sres guard Solari)
CH_CORRINO_CHEAP_K = 0.5       # Solari/day per share quote (0.5 * qb => 5-share lot <= 10 days of net income)
CH_CORRINO_CAMP_SURPLUS = 3500.0  # min (free - wr) Solari to exempt Corrino unconditionally (ignores 1-day sol_net dips and campaigns)
CH_CORRINO_CAMP_NET = 50.0        # min Solari net/day (with positive structural carry) for Corrino incremental buys during active L2 camp
CH_CORRINO_CAMP_FLOOR = 600.0     # extra liquidity cushion above wr + CH_BUY_LOT * qb for Corrino incremental buys during active L2 camp
CH_CORRINO_WAR_CAP_SH = 0.10      # share ratio (10% = 1000 bp) capping Corrino's war-time (PLAN_LEVEL >= 1) stake buying
CH_CORRINO_WAR_OVF_SOL = 5000.0   # Solari stock override allowing Corrino above 10% during PLAN_LEVEL >= 1 (with full army)
CH_CORRINO_WAR_OVF_CPF = 2.0      # max free CP required alongside CH_CORRINO_WAR_OVF_SOL to buy > 10% during war
CH_BLOCK_CRIT_PX = 2500.0         # emergency ceiling for a short deadline or a funded share threat
CH_BLOCK_CRIT_SH = 0.45           # rival CHOAM share ratio triggering CH_BLOCK_CRIT_PX (when sh_emerg holds)
CH_BLOCK_CRIT_D = 5.0             # rival finish horizon triggering CH_BLOCK_CRIT_PX
CH_BLOCK_EMERG_MAX_D = 25.0       # days: max rival chfin for share-ratio (>= 38%/45%) emergency when open pool is far below ldn
CH_BLOCK_OPEN_MARGIN = 40.0       # shares (2 * CH_LOT): open + margin >= ldn keeps share-ratio emergency active even if chfin > 25d
CH_STAKE_CHEAP_PX = 80.0          # max share quote `qb` exempting any CH_STAKE faction (`tgt > 0`) from `path_check`
CH_BLOCK_EARLY_SH = 0.22          # rival CHOAM share ratio for early `block` entry against a confirmed CHOAM-route leader
CH_BLOCK_EARLY_D = 45.0           # rival finish horizon for early `block` entry against a confirmed CHOAM-route leader
CH_BLOCK_EARLY_SOL = 800.0        # min `free` Solari for early `block` entry against a confirmed CHOAM-route leader


def pinned_frac(v):
    """Exact `(num, den)` integer pair for a pinned threshold ratio `v` (e.g. 0.1 -> (1, 10), 0.3 -> (3, 10), 0.5 -> (1, 2))."""
    fr = Fraction(v).limit_denominator(1000)
    if abs(float(fr) - v) > 1e-12:
        raise ValueError(f'CHOAM threshold {v!r} is not a pinned small fraction')
    return fr.numerator, fr.denominator


LINE_1_FRAC = pinned_frac(CH_LINE_1)
WIN_FRAC = pinned_frac(0.5)


def bonus_thresholds():
    """Pinned `(ratio, (num, den))` pairs from `CMarket_Bonus_Thresholds` in `work/data.original.cdb` (ascending)."""
    row = next(r for r in game_rows('constant') if r.get('id') == 'CMarket_Bonus_Thresholds')
    vals = tuple((float(e['val']), pinned_frac(float(e['val']))) for e in row['values'])
    if vals[0][1] != LINE_1_FRAC:
        raise ValueError(f'CH_LINE_1 {CH_LINE_1!r} disagrees with CMarket_Bonus_Thresholds[0] {vals[0][0]!r}')
    return vals


def bonus_min(fb, b, cx, tot, num, den):
    """f64 register: minimum integer shares required to strictly exceed `num / den` of `tot`: `floor(tot * num / den) + 1`.
    Matches `ChoamMarket.updateFactionBonuses` (`thresholds[i] < getFactionSharesRatio(p)`, strict; equality yields 0 stacks).
    Uses integer numerator/denominator in f64 + `ToInt` + `ToSFloat` (exact for whole totals, and compatible with both
    HashLink and `campaign_probe`'s float `SDiv`)."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    prod, qi, out = fb.reg(f64), fb.reg(i32), fb.reg(f64)
    if num == 1:
        fb.op('Mov', dst=prod, src=tot)
    else:
        fb.op('Mul', dst=prod, a=tot, b=b.const('f64', num))
    fb.op('SDiv', dst=prod, a=prod, b=b.const('f64', den))
    fb.op('ToInt', dst=qi, src=prod)
    fb.op('ToSFloat', dst=out, src=qi)
    fb.op('Add', dst=out, a=out, b=b.const('f64', 1))
    return out


def bonus_shortfall(fb, b, cx, s, tot, num, den):
    """f64 register: shares still needed to strictly exceed `num / den` of `tot` (`bonus_min - s`).
    The single completion predicate: `<= 0` means the strict threshold is satisfied; `> 0` means more shares are needed."""
    need = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=need, a=bonus_min(fb, b, cx, tot, num, den), b=s)
    return need


def bonus_line_index(fb, b, cx, tgt):
    """i32 register: 1-based index into `bonus_thresholds()` when `tgt` matches a pinned bonus threshold, else 0."""
    idx_r = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=idx_r, src=b.const('i32', 0))
    end = _uid('chie')
    for idx, (val, _frac) in enumerate(bonus_thresholds(), 1):
        nx = _uid('chin')
        fb.op('JNotEq', a=tgt, b=_ratio(fb, b, val), offset=nx)
        fb.op('Mov', dst=idx_r, src=b.const('i32', idx))
        fb.op('JAlways', offset=end)
        fb.label(nx)
    fb.label(end)
    return idx_r


def bonus_shortfall_for(fb, b, cx, s, tot, bline):
    """f64 register: exact shortfall `bonus_min - s` for 1-based bonus line register `bline` (from `bonus_line_index`);
    0 when `bline` matches no pinned bonus line."""
    out = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=out, src=b.const('f64', 0))
    end = _uid('chse')
    for idx, (_val, (num, den)) in enumerate(bonus_thresholds(), 1):
        nx = _uid('chsn')
        fb.op('JNotEq', a=bline, b=b.const('i32', idx), offset=nx)
        fb.op('Mov', dst=out, src=bonus_shortfall(fb, b, cx, s, tot, num, den))
        fb.op('JAlways', offset=end)
        fb.label(nx)
    fb.label(end)
    return out


def null_arg(fb, cx, fn_name, index):
    """A null register of argument `index`'s type of game function `fn_name` (a Ref the callee reads as absent: the
    default sign / blockInstant, as vanilla's own callers pass it)."""
    f = cx.fn(fn_name)
    r = fb.reg(cx.code.types[f.type.value].definition.args[index].value)
    fb.op('Null', dst=r)
    return r


def run_cost(fb, b, cx, kb, tot, qb, pool):
    """(kf, avg, c0) f64 registers for buying `kb` shares from quote `qb` at total `tot`:
    A single available lot settles at qb with no time to earn income before payment.
    For multiple lots, kf = kb / tot and avg includes market impact and pool drift.
    Shared by line 1 (`line_cost` / `path_check` / `hoard_target`) and the line 2 (10% -> 30%) block test."""
    f64 = cx.t('f64')
    kf, mul, add, avg, c0 = (fb.reg(f64) for _ in range(5))
    project, price = _uid('chproject'), _uid('chprice')
    fb.op('JSGt', a=kb, b=b.const('f64', CH_BUY_LOT), offset=project)
    fb.op('JSGt', a=kb, b=pool, offset=project)
    fb.op('Mov', dst=kf, src=b.const('f64', 0))
    fb.op('Mov', dst=avg, src=qb)
    fb.op('JAlways', offset=price)
    fb.label(project)
    fb.op('SDiv', dst=kf, a=kb, b=tot)
    fb.op('Mul', dst=mul, a=kf, b=_ratio(fb, b, CH_RUN_MUL))
    fb.op('Add', dst=mul, a=mul, b=b.const('f64', 1))
    fb.op('Mul', dst=avg, a=qb, b=mul)
    fb.op('SDiv', dst=add, a=b.const('f64', CH_RUN_ADD), b=tot)
    fb.op('Mul', dst=add, a=add, b=kf)
    fb.op('Add', dst=avg, a=avg, b=add)
    fb.label(price)
    fb.op('Mul', dst=c0, a=avg, b=kb)
    return kf, avg, c0


def line_cost(fb, b, cx, s, tot, qb, pool, skip):
    """(kb, kf, c0) f64 registers: the shares still short of strictly exceeding the first line (kb = `bonus_shortfall`),
    cooldown fraction (kf) and the whole path to the line via `run_cost` (c0, Solari).
    Jumps to `skip` when the stake strictly exceeds the first line (`kb <= 0`)."""
    kb = bonus_shortfall(fb, b, cx, s, tot, *LINE_1_FRAC)
    fb.op('JSLte', a=kb, b=b.const('f64', 0), offset=skip)  # strictly past the line: held
    kf, _, c0 = run_cost(fb, b, cx, kb, tot, qb, pool)
    return kb, kf, c0


def hoard_target(fb, b, cx, mode, tgt, s, tot, qb, pool, free, wr, done):
    """Emitted in `_stake_buy` after the war's Solari (`wr`) is known, before the stake line. A kind with no CH_STAKE entry (tgt 0, plain
    stake mode) takes the first line as its target only while the whole path to it costs at most CH_HOARD_SHARE of the idle Solari
    (free less the war's and the kept floor): the stock is then idle, not the faction's plan. Every pass tests the same ratio, which
    stays true while the run goes on (a lot lowers the path and the stock by the same Solari), so a run is not stranded between the
    lines. Else tgt stays 0 and the faction buys nothing (jump `done`)."""
    f64 = cx.t('f64')
    zero = b.const('f64', 0)
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=b.const('i32', 0), offset=done)
    fb.op('JSGt', a=tgt, b=zero, offset=done)
    idle = fb.reg(f64)
    fb.op('Sub', dst=idle, a=free, b=wr)
    fb.op('Sub', dst=idle, a=idle, b=b.const('f64', CH_KEEP_SOL))
    fb.op('JSLte', a=idle, b=zero, offset=done)
    _, _, c0 = line_cost(fb, b, cx, s, tot, qb, pool, done)
    fb.op('Mul', dst=idle, a=idle, b=b.const('f64', CH_HOARD_SHARE))
    fb.op('JSGt', a=c0, b=idle, offset=done)
    fb.op('Mov', dst=tgt, src=_ratio(fb, b, CH_LINE_1))


def active_l2_camp(fb, b, cx, st, x):
    """bool register: True iff `x` is actively campaigning in a live level-2 base-kill — `PLAN_LEVEL[x] >= 2`,
    live `V_TGT[x] != x`, `State.areAtWar(st, x, tgt)` is true (not stalled in `nowar`), and `PHASE[camp_base] >= 1`
    (not idle in Phase 0 / absent). Computed once per `_stake_buy` pass so HL frame size stays compact."""
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    done = _uid('chac')
    bks.plan_level_below(fb, b, cx, x, 2, done)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(x))
    fb.op('JNull', reg=tv, offset=done)
    ld = b.cast(tv, 'ent.Faction')
    fb.op('JEq', a=ld, b=x, offset=done)
    if st is not None:
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, x, ld), offset=done)
    be = bks.camp_base(fb, b, cx, x, ld, done)
    ph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(be))
    fb.op('JNull', reg=ph, offset=done)
    phi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=phi, src=ph)
    fb.op('JSLt', a=phi, b=b.const('i32', 1), offset=done)
    fb.op('Bool', dst=out, value=True)
    fb.label(done)
    return out


def block_price_ceil(fb, b, cx, market, ldr, lsh, dl, bpx, tot, emerg_sh, emerg_d):
    """(bceil, ldn, crit_now, sh_emerg) for CHOAM `block` leader `ldr`:
    - `ldn`: leader's exact remaining shares needed to strictly pass 50% (`bonus_shortfall(..., *WIN_FRAC)`).
    - Beyond the critical deadline, both flags require the leader to be able to fund its
      shortfall within CH_BLOCK_CRIT_D days at its own quote.
    - `crit_now`: the leader is within CH_LOT of the open pool.
    - `sh_emerg`: the leader is within CH_BLOCK_OPEN_MARGIN of the pool or CH_BLOCK_EMERG_MAX_D days.
    - `bceil` (f64): `CH_BLOCK_PX` (600) normally; `CH_BID_PX` (1000) when `dl <= emerg_d` or (`sh_emerg` and
      `lsh >= emerg_sh`); `CH_BLOCK_CRIT_PX` (2500) when `dl <= 5d` or (`sh_emerg` and `lsh >= 0.45`);
      `max(CH_BLOCK_CRIT_PX, bpx)` when `crit_now` is True so share price never aborts a last-click save."""
    f64 = cx.t('f64')
    bceil = fb.reg(f64)
    crit_now, sh_emerg = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Mov', dst=bceil, src=b.const('f64', CH_BLOCK_PX))
    fb.op('Bool', dst=crit_now, value=False)
    fb.op('Bool', dst=sh_emerg, value=False)
    ldn = bonus_shortfall(fb, b, cx, b.call('ent.Faction.getResource', ldr, b.const('i32', RES_SHARE)), tot, *WIN_FRAC)
    em_l, cr_l, cr_c, se_y, se_d, dn_l = (_uid(n) for n in ('chbpe', 'chbpc', 'chbpk', 'chbps', 'chbpo', 'chbpd'))
    # A large open pool can coexist with a cash-starved leader for many days. Use the
    # same public cash and smoothed income snapshot as the contest forecast, priced
    # as a single winning purchase. Live wins and cooldown denials bypass this path.
    ready = _uid('chfunded')
    fb.op('JSLte', a=ldn, b=b.const('f64', 0), offset=se_d)
    fb.op('JSLte', a=dl, b=b.const('f64', CH_BLOCK_CRIT_D), offset=ready)
    cash_sh = _map_val(fb, b, cx, _global_map(fb, b, cx, CH_CAP_CASH), ldr, se_d)
    rate_sh = _map_val(fb, b, cx, _global_map(fb, b, cx, CH_CAP_RATE), ldr, se_d)
    capacity = fb.reg(f64)
    fb.op('Mul', dst=capacity, a=rate_sh, b=b.const('f64', CH_BLOCK_CRIT_D))
    fb.op('Add', dst=capacity, a=capacity, b=cash_sh)
    fb.op('JSLt', a=capacity, b=ldn, offset=se_d)
    fb.label(ready)
    opn, opn_pad = fb.reg(f64), fb.reg(f64)
    fb.op('ToSFloat', dst=opn, src=b.field(market, 'openShares'))
    fb.op('Add', dst=opn_pad, a=opn, b=b.const('f64', CH_LOT))
    fb.op('JSGt', a=ldn, b=opn_pad, offset=cr_c)
    fb.op('Bool', dst=crit_now, value=True)
    fb.op('Bool', dst=sh_emerg, value=True)
    fb.op('Mov', dst=bceil, src=b.const('f64', CH_BLOCK_CRIT_PX))
    fb.op('JSLte', a=bpx, b=bceil, offset=dn_l)
    fb.op('Mov', dst=bceil, src=bpx)
    fb.op('JAlways', offset=dn_l)
    fb.label(cr_c)
    fb.op('JSLte', a=dl, b=b.const('f64', CH_BLOCK_EMERG_MAX_D), offset=se_y)
    fb.op('Add', dst=opn_pad, a=opn, b=b.const('f64', CH_BLOCK_OPEN_MARGIN))
    fb.op('JSGt', a=ldn, b=opn_pad, offset=se_d)
    fb.label(se_y)
    fb.op('Bool', dst=sh_emerg, value=True)
    fb.label(se_d)
    fb.op('JSLte', a=dl, b=b.const('f64', CH_BLOCK_CRIT_D), offset=cr_l)
    fb.op('JFalse', cond=sh_emerg, offset=em_l + 'd')
    fb.op('JSGte', a=lsh, b=_ratio(fb, b, CH_BLOCK_CRIT_SH), offset=cr_l)
    fb.op('JSGte', a=lsh, b=_ratio(fb, b, emerg_sh), offset=em_l)
    fb.label(em_l + 'd')
    fb.op('JSGt', a=dl, b=b.const('f64', emerg_d), offset=dn_l)
    fb.label(em_l)
    fb.op('Mov', dst=bceil, src=b.const('f64', CH_BID_PX))
    fb.op('JAlways', offset=dn_l)
    fb.label(cr_l)
    fb.op('Mov', dst=bceil, src=b.const('f64', CH_BLOCK_CRIT_PX))
    fb.label(dn_l)
    return bceil, ldn, crit_now, sh_emerg


def _corrino_war_capped(fb, b, cx, x, capped):
    """Jump to `capped` when Corrino (verified by caller) is in war/disrupt (`PLAN_LEVEL >= 1`) against a non-CHOAM
    target, already holds `> CH_CORRINO_WAR_CAP_SH` (10% / 1000 bp) CHOAM shares, and does NOT have both
    `Solari >= 5000` and `cp_free <= 2` (exempts CHOAM-route targets matching `choam.py`; keeps cheap early <=10% buff
    accumulation; stops pouring 35k Solari into 10%->30% during non-CHOAM wars)."""
    ok = _uid('chcw')
    bks.plan_level_below(fb, b, cx, x, 1, ok)
    wl_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(x))
    ncho = _uid('chcwc')
    fb.op('JNull', reg=wl_v, offset=ncho)
    wrt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_NAME), wl_v)
    fb.op('JNull', reg=wrt, offset=ncho)
    fb.op('JEq', a=b.call('String.__compare', b.cast(wrt, 'String'), fb.dyn(fb.string('choam'))),
          b=b.const('i32', 0), offset=ok)
    fb.label(ncho)
    mkt = b.field(_state(fb, b, cx), 'choamMarket')
    fb.op('JNull', reg=mkt, offset=ok)
    shr = b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, x)
    fb.op('JSLte', a=shr, b=_ratio(fb, b, CH_CORRINO_WAR_CAP_SH), offset=ok)
    fb.op('JSLt', a=b.call('ent.Faction.getResource', x, b.const('i32', RES_SOLARI)),
          b=b.const('f64', CH_CORRINO_WAR_OVF_SOL), offset=capped)
    fb.op('JSGt', a=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', RES_CP)),
          b=b.const('f64', CH_CORRINO_WAR_OVF_CPF), offset=capped)
    fb.label(ok)


def corrino_stake_exempt(fb, b, cx, x, kind, sol_net, exempt, free=None, wr=None, qb=None, active_l2=None):
    """Jump to `exempt` when `x` is Corrino, NOT war-capped above 10% (`PLAN_LEVEL >= 1` vs non-CHOAM target &
    shares > 10% unless `Solari >= 5000` and `cp_free <= 2`), and EITHER:
    (1) holding genuine idle cash surplus (`free - wr >= CH_CORRINO_CAMP_SURPLUS`, ignoring 1-day `sol_net` dips and campaigns), OR
    (2) during an active L2 campaign (`active_l2` true), earning sustained positive income (`sol_net >= CH_CORRINO_CAMP_NET`
        and positive `solari_carry`) with `free - wr >= CH_BUY_LOT * qb + CH_CORRINO_CAMP_FLOOR` (bounded incremental buy
        toward Corrino's next 1% benefit while `wr`, `why=defend`, `why=army`, and `CH_STAKE_FLOOR` guard war/kit/defense), OR
    (3) NOT in an active level-2 base-kill campaign (`active_l2` false) AND EITHER:
        (a) earning strong Solari net (`sol_net >= CH_CORRINO_STAKE_NET`), OR
        (b) share quote is cheap (`qb <= CH_CORRINO_CHEAP_PX`) and `sol_net >= max(CH_CORRINO_CHEAP_NET, CH_CORRINO_CHEAP_K * qb)`.
    Otherwise fall through so Corrino obeys the standard stake-line and `path_check` funding gates."""
    no = _uid('chce')
    fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Corrino'))), b=b.const('i32', 0), offset=no)
    _corrino_war_capped(fb, b, cx, x, no)
    sur = None
    if free is not None:
        sur = fb.reg(cx.t('f64'))
        if wr is not None:
            fb.op('Sub', dst=sur, a=free, b=wr)
        else:
            fb.op('Mov', dst=sur, src=free)
        fb.op('JSGte', a=sur, b=b.const('f64', CH_CORRINO_CAMP_SURPLUS), offset=exempt)
    if sol_net is None:
        sol_net = b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', RES_SOLARI))
    cnet, _, _ = solari_carry(fb, b, cx, x)
    eff_net = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=eff_net, src=sol_net)
    ce_m = _uid('chcm')
    fb.op('JSLte', a=cnet, b=eff_net, offset=ce_m)
    fb.op('Mov', dst=eff_net, src=cnet)
    fb.label(ce_m)
    if active_l2 is not None:
        l2_no = _uid('chcl2')
        fb.op('JFalse', cond=active_l2, offset=l2_no)
        if sur is not None and qb is not None:
            fb.op('JSLt', a=eff_net, b=b.const('f64', CH_CORRINO_CAMP_NET), offset=no)
            fb.op('JSLte', a=cnet, b=b.const('f64', 0), offset=no)
            need_l = fb.reg(cx.t('f64'))
            fb.op('Mul', dst=need_l, a=qb, b=b.const('f64', CH_BUY_LOT))
            fb.op('Add', dst=need_l, a=need_l, b=b.const('f64', CH_CORRINO_CAMP_FLOOR))
            fb.op('JSGte', a=sur, b=need_l, offset=exempt)
        fb.op('JAlways', offset=no)
        fb.label(l2_no)
    else:
        chk = _uid('chcl')
        bks.plan_level_below(fb, b, cx, x, 2, chk)
        fb.op('JAlways', offset=no)
        fb.label(chk)
    fb.op('JSGte', a=eff_net, b=b.const('f64', CH_CORRINO_STAKE_NET), offset=exempt)
    if qb is not None:
        fb.op('JSGt', a=qb, b=b.const('f64', CH_CORRINO_CHEAP_PX), offset=no)
        req = fb.reg(cx.t('f64'))
        fb.op('Mul', dst=req, a=qb, b=_ratio(fb, b, CH_CORRINO_CHEAP_K))
        cmin = b.const('f64', CH_CORRINO_CHEAP_NET)
        fl = _uid('chcf')
        fb.op('JSGte', a=req, b=cmin, offset=fl)
        fb.op('Mov', dst=req, src=cmin)
        fb.label(fl)
        fb.op('JSGte', a=eff_net, b=req, offset=exempt)
    fb.label(no)


def path_check(fb, b, cx, x, kind, mode, tgt, s, tot, qb, pool, free, wr, why, note, sol_net=None, active_l2=None):
    """Emitted inside `_stake_buy` before the lot is priced. Falls through when the faction buys on (not in plain stake mode,
    an exempt Corrino, strictly past the first line, or the whole path to the line is paid).
    Else sets `why` (`war` for war-capped Corrino >10%, or `path`) and jumps to `note`: nothing is bought, nothing is sold."""
    f64 = cx.t('f64')
    skip, lf, cwc, cwh = _uid('chps'), _uid('chpf'), _uid('chwc'), _uid('chwh')
    zero, zi = b.const('f64', 0), b.const('i32', 0)
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=skip)
    fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Corrino'))), b=zi, offset=cwc)
    _corrino_war_capped(fb, b, cx, x, cwh)
    fb.op('JAlways', offset=cwc)
    fb.label(cwh)
    fb.op('Mov', dst=why, src=fb.string('war'))
    fb.op('JAlways', offset=note)
    fb.label(cwc)
    corrino_stake_exempt(fb, b, cx, x, kind, sol_net, skip, free=free, wr=wr, qb=qb, active_l2=active_l2)
    fb.op('JSLte', a=tgt, b=zero, offset=skip)
    # Early cheap-share buying: any CH_STAKE faction (`tgt > 0`) with positive net income and liquidity for a lot + floor
    # buys cheap shares (`qb <= CH_STAKE_CHEAP_PX`) instead of sitting at `why=path` while rivals sweep the open market.
    cpx_no = _uid('chcpx')
    fb.op('JSGt', a=qb, b=b.const('f64', CH_STAKE_CHEAP_PX), offset=cpx_no)
    sn = sol_net if sol_net is not None else b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', RES_SOLARI))
    fb.op('JSLte', a=sn, b=zero, offset=cpx_no)
    sur_c, need_c = fb.reg(f64), fb.reg(f64)
    fb.op('Sub', dst=sur_c, a=free, b=wr)
    fb.op('Mul', dst=need_c, a=qb, b=b.const('f64', CH_BUY_LOT))
    fb.op('Add', dst=need_c, a=need_c, b=b.const('f64', CH_KEEP_SOL))
    fb.op('JSGte', a=sur_c, b=need_c, offset=skip)
    fb.label(cpx_no)
    f, inc = fb.reg(f64), fb.reg(f64)
    kb, kf, c0 = line_cost(fb, b, cx, s, tot, qb, pool, skip)
    net, _, _ = solari_carry(fb, b, cx, x)   # the structural net (rules/solcarry.py): a one-day trough does not stop a run, a spike does not start one
    # what funds it: the free Solari less the war's own and the kept floor, plus the income of the run's own days
    fb.op('Sub', dst=f, a=free, b=wr)
    fb.op('Sub', dst=f, a=f, b=b.const('f64', CH_KEEP_SOL))
    fb.op('JSGte', a=f, b=zero, offset=lf)
    fb.op('Mov', dst=f, src=zero)
    fb.label(lf)
    nn = _uid('chpn')
    fb.op('JSLte', a=net, b=zero, offset=nn)
    fb.op('Mul', dst=inc, a=kf, b=b.const('f64', CH_COOLDOWN_D))
    fb.op('Mul', dst=inc, a=inc, b=net)
    fb.op('Add', dst=f, a=f, b=inc)
    fb.label(nn)
    fb.op('JSLte', a=c0, b=f, offset=skip)  # paid: buy on
    fb.op('Mov', dst=why, src=fb.string('path'))
    fb.op('JAlways', offset=note)
    fb.label(skip)


def plan_stamp(fb, b, cx, x, t, s=None, tot=None):
    """Emitted in `_stake_buy`: map CH_PLAN[faction] = game time `t`, the research steer's stake-plan reading (rules/research.py
    `_choam_cut` / `_choam_request`: CHOAM Support and CHOAM Integration are worth Knowledge only to a faction that holds shares).
    Two places stamp: with `s` / `tot` given, shares strictly past the first line (`bonus_shortfall` <= 0, i.e. the Prime Investor
    bonus is active; equality earns 0 stacks); without them, a pass with a target whose stake path is paid (after `path_check`).
    An unfunded plan, a besieged base and a kind with no target stamp nothing, so the stamp lapses CH_PLAN_TTL s after the last
    pass that held or funded a stake."""
    skip = _uid('chpk')
    if s is not None:
        kb = bonus_shortfall(fb, b, cx, s, tot, *LINE_1_FRAC)
        fb.op('JSGt', a=kb, b=b.const('f64', 0), offset=skip)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, CH_PLAN), fb.dyn(x), fb.dyn(t))
    fb.label(skip)
