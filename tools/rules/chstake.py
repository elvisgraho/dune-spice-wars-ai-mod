"""The first-line stake path (docs/AI-POLICY.md "CHOAM stake": the path to the line). Called by `rules/choam.py` `_stake_buy`.

Shares below the first CHOAM level line (CH_LINE_1 of the total) return nothing: the Prime Investor bonus starts at the line
(data `CMarket_Bonus_Thresholds`; docs/REVERSING.md "CHOAM market"). So a stake is worth buying only when the whole path to
the line gets paid. Match 20261218-112940 (c563968): Harkonnen bought lots of 5 whenever Solari were free (10 -> 45 shares by
g1432, 100 at g4962) while the total grew 1000 -> 1364 (generation, CH_GEN_D a day), so the line ran from 100 to 136 shares
ahead of it, the war chest closed the purse from g4917 and 4.5k Solari bought no bonus. A lot was priced alone; the path
never was.

Each pass of a stake-mode faction under its first line (not Corrino: its buff is per 1%, not per line) prices the whole
shortfall at the current quote and price impact (`c0`) against what it can fund: the free Solari less the war's own Solari and the
kept floor (`F`), then the income left after the line's own drift (the line moves CH_GEN_D x line shares a day, each at the
quote: `c1`). It buys on while `c0 <= F` or the income catches the drift within CH_NONE days (`(c0 - F) / (net - c1)`).
When it cannot finish, the stake is either funded later or sold, whichever is worth more: shares held below the line return
nothing, so they are sold (`sellShares`, the call vanilla's checkCHOAMShares makes; one lot a pass, the cooldown paces it)
when what is still missing costs more than they pay (`c0 > shares x sell price`); a stake that is only a little short of
the line is held and waits for the money (why `path`). Selling lowers the proceeds and raises the cost, so the choice never
reverses itself. The bonus has no Solari price here: it only decides through the finish."""
from rules.common import *  # noqa: F401,F403


def null_arg(fb, cx, fn_name, index):
    """A null register of argument `index`'s type of game function `fn_name` (a Ref the callee reads as absent: the
    default sign / blockInstant, as vanilla's own callers pass it)."""
    f = cx.fn(fn_name)
    r = fb.reg(cx.code.types[f.type.value].definition.args[index].value)
    fb.op('Null', dst=r)
    return r


def path_check(fb, b, cx, market, x, kind, mode, tgt, s, tot, qb, free, net, wr, why, nlog, minem, t, note):
    """Emitted inside `_stake_buy` before the lot is priced. Falls through when the faction buys on (not in plain stake mode,
    a Corrino, at or past the first line, or the path to the line is paid). Else sets `why` (`path` held / `sold` / `refused`)
    and `nlog` (shares sold) and jumps to `note`."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    skip, lf, ln, ll = _uid('chps'), _uid('chpf'), _uid('chpn'), _uid('chpl')
    zero, one, zi = b.const('f64', 0), b.const('f64', 1), b.const('i32', 0)
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=skip)
    fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Corrino'))), b=zi, offset=skip)
    fb.op('JSLte', a=tgt, b=zero, offset=skip)
    line, kb, p, c0, f, c1, nn, dy, qs, pay, lot = (fb.reg(f64) for _ in range(11))
    fb.op('Mul', dst=line, a=_ratio(fb, b, CH_LINE_1), b=tot)
    fb.op('Sub', dst=kb, a=line, b=s)
    fb.op('JSLte', a=kb, b=zero, offset=skip)  # at the line: only dilution to rebuy, the lot logic decides
    # the whole path at the current quote with the price impact of the whole block
    fb.op('SDiv', dst=p, a=kb, b=tot)
    fb.op('Mul', dst=p, a=p, b=_ratio(fb, b, CH_IMPACT))
    fb.op('Add', dst=p, a=p, b=one)
    fb.op('Mul', dst=p, a=p, b=qb)
    fb.op('Mul', dst=c0, a=p, b=kb)
    # what funds it: the free Solari less the war's own and the kept floor
    fb.op('Sub', dst=f, a=free, b=wr)
    fb.op('Sub', dst=f, a=f, b=b.const('f64', CH_KEEP_SOL))
    fb.op('JSGte', a=f, b=zero, offset=lf)
    fb.op('Mov', dst=f, src=zero)
    fb.label(lf)
    fb.op('JSLte', a=c0, b=f, offset=skip)  # paid now
    # income against the line's drift: generation moves it CH_GEN_D x line shares a day, each at the quote
    fb.op('Mul', dst=c1, a=line, b=_ratio(fb, b, CH_GEN_D))
    fb.op('Mul', dst=c1, a=c1, b=p)
    fb.op('Sub', dst=nn, a=net, b=c1)
    fb.op('JSLte', a=nn, b=zero, offset=ln)
    fb.op('Sub', dst=dy, a=c0, b=f)
    fb.op('SDiv', dst=dy, a=dy, b=nn)
    fb.op('JSLt', a=dy, b=b.const('f64', CH_NONE), offset=skip)  # the income pays it in time: keep buying
    fb.label(ln)
    # it cannot finish. Sell when what is missing costs more than the shares pay, else hold and wait for the money
    fb.op('Mov', dst=qs, src=b.call('logic.state.ChoamMarket.getShareSellPrice', market, x))
    fb.op('Mul', dst=pay, a=qs, b=s)
    fb.op('Mov', dst=why, src=fb.string('path'))
    fb.op('JSGte', a=pay, b=c0, offset=note)
    fb.op('JSLte', a=s, b=zero, offset=note)
    fb.op('Mov', dst=lot, src=b.const('f64', CH_BUY_LOT))
    fb.op('JSLte', a=lot, b=s, offset=ll)
    fb.op('Mov', dst=lot, src=s)
    fb.label(ll)
    li, ri = fb.reg(i32), fb.reg(i32)
    fb.op('ToInt', dst=li, src=lot)
    fb.op('EnumIndex', dst=ri, value=b.call('logic.state.ChoamMarket.sellShares', market, li, x,
                                            null_arg(fb, cx, 'logic.state.ChoamMarket.sellShares', 3)))
    fb.op('Mov', dst=why, src=fb.string('refused'))
    fb.op('JNotEq', a=ri, b=b.const('i32', 1), offset=note)
    fb.op('Mov', dst=why, src=fb.string('sold'))
    fb.op('Mov', dst=nlog, src=lot)
    b.call('haxe.ds.ObjectMap.set', minem, fb.dyn(x), fb.dyn(t))  # this tick's settlement record is ours (`chtx` src mod)
    fb.op('JAlways', offset=note)
    fb.label(skip)
