"""The first-line stake path (docs/AI-POLICY.md "CHOAM stake": the path to the line). Called by `rules/choam.py` `_stake_buy`.

Shares below the first CHOAM level line (CH_LINE_1 of the total) return nothing: the Prime Investor bonus starts at the line
(data `CMarket_Bonus_Thresholds`; docs/REVERSING.md "CHOAM market"). So a stake is worth buying only when the whole path to
the line gets paid. Match 20261218-112940 (c563968): Harkonnen bought lots of 5 whenever Solari were free (10 -> 45 shares by
g1432, 100 at g4962) while the total grew 1000 -> 1364 (generation, CH_GEN_D a day), so the line ran from 100 to 136 shares
ahead of it, the war chest closed the purse from g4917 and 4.5k Solari bought no bonus. A lot was priced alone; the path
never was.

Each pass of a stake-mode faction under its first line (not Corrino: its buff is per 1%, not per line) prices the whole
shortfall to the line (`c0`) and buys on only while it is paid: the free Solari less the war's own Solari and the kept floor
(`F`), plus the net income over the run itself (a run of `kb` shares takes CH_COOLDOWN_D x kb / total days: the same-direction
cooldown is 25 days per whole market, whatever the lot). Else nothing is bought and nothing is sold (why `path`). The price of the
block is the quote times the average of exp(CH_RUN_IMPACT x kb / total) over the run: buying drains the pool and the quote
follows the pool, not the engine's 1.5 / total per share (match 20261218-125938: 40 shares took the quote from 25 to 35 and it
went on to 43 with no purchase, a 1.5 / total model said +6%).

Built after match 20261218-125938 (689d0d3), which refuted the earlier design (c5681f4: sell a stranded stake): Harkonnen bought
310 shares for 15846 Solari and sold 315 for 10336, 63 runs of 8 lots up and 8 down. Every sale was q -5, our lot, never
vanilla's 1 share: vanilla's `checkCHOAMShares` (buy and sale) is skipped for every AI of ours (rules/siegespend.py, cb3e6cf), and
`chtx` called every sale `ai` because "a sale is never ours". The run started on income over CH_NONE days (74 days at 28 a day),
the quote outran the model, the test failed after 40 shares and the sale paid 0.8 / 1.4 of the quote (43% gone) to start the run
over. Held shares cost nothing (no upkeep, no dividend, the pool they left stays out), a sale always costs the spread, so a faction
holds what it bought and never sells; it starts only a run that the Solari in hand and the income of the run itself pay."""
from rules.common import *  # noqa: F401,F403
from rules.solcarry import solari_carry

CH_RUN_IMPACT = 10     # quote growth per unit of kb / total: ln(3473 / 2497) / (35 / 1058) = 10 (match 20261218-125938, g1528-1558, open 236 -> 191)
CH_COOLDOWN_D = 25     # days: the same-direction cooldown of the whole market (CMarket_Transaction_Same_Cooldown, docs/REVERSING.md "Cooldown")


def null_arg(fb, cx, fn_name, index):
    """A null register of argument `index`'s type of game function `fn_name` (a Ref the callee reads as absent: the
    default sign / blockInstant, as vanilla's own callers pass it)."""
    f = cx.fn(fn_name)
    r = fb.reg(cx.code.types[f.type.value].definition.args[index].value)
    fb.op('Null', dst=r)
    return r


def line_cost(fb, b, cx, s, tot, qb, skip):
    """(kb, kf, c0) f64 registers: the shares still short of the first line (kb), kb / total (kf) and the whole path to the line at
    the quote `qb` x the mean of exp(x) over the run (c0, Solari). Jumps to `skip` when the stake stands at or past the line."""
    f64 = cx.t('f64')
    line, kb, kf, xv, avg, c0 = (fb.reg(f64) for _ in range(6))
    fb.op('Mul', dst=line, a=_ratio(fb, b, CH_LINE_1), b=tot)
    fb.op('Sub', dst=kb, a=line, b=s)
    fb.op('JSLte', a=kb, b=b.const('f64', 0), offset=skip)  # at the line: only dilution to rebuy, the lot logic decides
    # the whole path: the quote times the mean of exp(x) over the run, x = CH_RUN_IMPACT x kb / total (1 + x/2 + x^2/6 + x^3/24)
    fb.op('SDiv', dst=kf, a=kb, b=tot)
    fb.op('Mul', dst=xv, a=kf, b=b.const('f64', CH_RUN_IMPACT))
    fb.op('Mul', dst=avg, a=xv, b=b.const('f64', 1 / 24))
    fb.op('Add', dst=avg, a=avg, b=b.const('f64', 1 / 6))
    fb.op('Mul', dst=avg, a=avg, b=xv)
    fb.op('Add', dst=avg, a=avg, b=b.const('f64', 0.5))
    fb.op('Mul', dst=avg, a=avg, b=xv)
    fb.op('Add', dst=avg, a=avg, b=b.const('f64', 1))
    fb.op('Mul', dst=avg, a=avg, b=qb)
    fb.op('Mul', dst=c0, a=avg, b=kb)
    return kb, kf, c0


def hoard_target(fb, b, cx, kind, mode, tgt, s, tot, qb, free, wr, done):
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
    _, _, c0 = line_cost(fb, b, cx, s, tot, qb, done)
    fb.op('Mul', dst=idle, a=idle, b=b.const('f64', CH_HOARD_SHARE))
    fb.op('JSGt', a=c0, b=idle, offset=done)
    fb.op('Mov', dst=tgt, src=_ratio(fb, b, CH_LINE_1))


def path_check(fb, b, cx, x, kind, mode, tgt, s, tot, qb, free, wr, why, note):
    """Emitted inside `_stake_buy` before the lot is priced. Falls through when the faction buys on (not in plain stake mode,
    a Corrino, at or past the first line, or the whole path to the line is paid). Else sets `why` (`path`) and jumps to `note`:
    nothing is bought, nothing is sold."""
    f64 = cx.t('f64')
    skip, lf = _uid('chps'), _uid('chpf')
    zero, zi = b.const('f64', 0), b.const('i32', 0)
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=skip)
    fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Corrino'))), b=zi, offset=skip)
    fb.op('JSLte', a=tgt, b=zero, offset=skip)
    f, inc = fb.reg(f64), fb.reg(f64)
    kb, kf, c0 = line_cost(fb, b, cx, s, tot, qb, skip)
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
    Two places stamp: with `s` / `tot` given, shares at or past the first line (`s` >= CH_LINE_1 x `tot`: the stake is held, whatever
    the plan is now); without them, a pass with a target whose stake path is paid (after `path_check`). An unfunded plan, a besieged
    base and a kind with no target stamp nothing, so the stamp lapses CH_PLAN_TTL s after the last pass that held or funded a stake."""
    skip = _uid('chpk')
    if s is not None:
        line = fb.reg(cx.t('f64'))
        fb.op('Mul', dst=line, a=_ratio(fb, b, CH_LINE_1), b=tot)
        fb.op('JSLt', a=s, b=line, offset=skip)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, CH_PLAN), fb.dyn(x), fb.dyn(t))
    fb.label(skip)
