"""The Influence plan of one council cycle: what a faction may spend NOW without being short at the next council
(docs/AI-POLICY.md "Influence plan"; split from rules/councilinv.py, the one floor its readers share).

A faction's Influence is capped (`getMaxResStock`) and its income keeps coming at the cap, so a stock that income refills
before the council is worth nothing held (c563968, a normal start: Atreides sat at its 650 cap from council 10, its income
lost, while the surplus floor of 0.75 x cap kept 487 of it back and only 163 was ever spendable). The floor therefore reads
the income to the next council against the cap: the bank the faction means to bring to the council is CN_SURPLUS_KEEP x
its cap, the income to the council (the net Influence rate `getCachedResNetProd`, a per-day figure, x the days left) refills
part of it, and only the rest has to be held back now:

    floor = max(reserve + PANNEX_INF, CN_SURPLUS_KEEP x cap - income to the council)

`reserve` is `inf_reserve` (the council objective, the war chest, the break chest). A faction at its cap with a day's income
a quarter of the cap has a floor near zero a few days before the council; one that has just spent has its full floor. Readers:
the surplus charter buy / Governor bid (rules/councilinv.py) and the Standing pact (rules/standpact.py): both spend only
above this floor, so a ballot, a charter click and a pact are paid from the one plan."""
from rules.common import *  # noqa: F401,F403

LM = 'logic.state.LandsraadManager.'


def emit_council_income(fb, b, cx, x, lm, dst):
    """f64 register `dst` = the Influence faction `x` earns until the next council: its net Influence rate (per game day,
    0 when negative) x the days left in the Landsraad's current state (CN_DAY_S s a day). 0 inside a council (the clock is
    paused) and without a Landsraad manager."""
    f64 = cx.t('f64')
    zero = b.const('f64', 0)
    done = _uid('ipid')
    days = fb.reg(f64)
    fb.op('Mov', dst=dst, src=zero)
    fb.op('JNull', reg=lm, offset=done)
    fb.op('JTrue', cond=b.call(LM + 'isInCouncil', lm), offset=done)
    net = fb.reg(f64)
    fb.op('Mov', dst=net, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', RES_INFLUENCE)))
    fb.op('JSLte', a=net, b=zero, offset=done)
    fb.op('SDiv', dst=days, a=b.call(LM + 'getRemainingStateTime', lm), b=b.const('f64', CN_DAY_S))
    fb.op('Mul', dst=dst, a=net, b=days)
    fb.label(done)


def emit_inf_floor(fb, b, cx, x, lm, cap, reserve, income, dst):
    """f64 register `dst` = the Influence stock faction `x` keeps back at this moment (module doc): the larger of `reserve`
    + PANNEX_INF and CN_SURPLUS_KEEP x `cap` less the income to the council. `income` (f64 register) receives
    `emit_council_income`; `cap` and `reserve` are f64 registers the caller holds."""
    ok = _uid('ipfk')
    pr = fb.reg(cx.t('f64'))
    emit_council_income(fb, b, cx, x, lm, income)
    fb.op('Mul', dst=dst, a=cap, b=b.const('f64', CN_SURPLUS_KEEP))
    fb.op('Sub', dst=dst, a=dst, b=income)
    fb.op('Add', dst=pr, a=reserve, b=b.const('f64', PANNEX_INF))
    fb.op('JSGte', a=dst, b=pr, offset=ok)
    fb.op('Mov', dst=dst, src=pr)
    fb.label(ok)
