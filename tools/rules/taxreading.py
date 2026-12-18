"""The one reading of the Spice tax reserve (docs/AI-POLICY.md "Spice reserve"): every emitted Spice sink reads the next tax
through `emit_tax_reading`, so the reserve is the same number for the trade gap (`aimod_tgap`, rules/trade.py: incoming offers,
the executor, the goods pass) and the quest hold (rules/questhold.py).

The tax is due at `Contracts.getNextContractDate`, but `Contract.nextContract` runs a pass later: killplan 20261218-100309,
all twelve taxes were paid 0.3-1.4 s after the date (`taxpre` rem + g against `taxat` g). A reading that drops the tax once
`date - time <= 0` (the old `JSLte rem 0 -> no tax` of 7e54758 / 9b469fd) shows no reserve for exactly the seconds in which
the stock is taken: Fremen's Contraband Supply quest (`CSW_*`, 100 Spice) completed at g1500.2-1500.9, `taxat` stk 305
against cost 365, `ImperialTaxPaid` missed. Until the contract is paid the tax is still owed, so a date in the past is a tax
due now: time left 0 (no harvest to come), `late` the seconds past the date. After the payment the date moves to the next
period."""
from rules.common import *  # noqa: F401,F403
from rules.bkstate import DAY


def emit_tax_reading(fb, b, cx, fac, skip):
    """Emit the tax reading of faction register `fac`; jump to label `skip` when it owes no tax (no contract manager, cost <= 0).
    Returns the f64 registers (cost, rem, late, stock, prod): the tax `getCurrentContractCost`, seconds to the due date (0 once
    due), seconds past it, the Spice stock, the NET Spice rate per second (`getCachedResNetProd`, never below 0)."""
    cost, rem, late, stock, prod = (fb.reg(cx.t('f64')) for _ in range(5))
    zero = b.const('f64', 0)
    cm = b.call('ent.Faction.get_contractManager', fac)
    fb.op('JNull', reg=cm, offset=skip)
    fb.op('Mov', dst=cost, src=b.call('ent.Faction.getCurrentContractCost', fac))
    fb.op('JSLte', a=cost, b=zero, offset=skip)
    fb.op('Sub', dst=rem, a=b.call('logic.faction.Contracts.getNextContractDate', cm), b=b.field(_state(fb, b, cx), 'time'))
    fb.op('Mov', dst=late, src=zero)
    ok = _uid('trd')
    fb.op('JSGt', a=rem, b=zero, offset=ok)
    fb.op('Sub', dst=late, a=zero, b=rem)  # due and not yet paid: still owed
    fb.op('Mov', dst=rem, src=zero)
    fb.label(ok)
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', 0)))
    fb.op('SDiv', dst=prod, a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', 0)), b=b.const('f64', DAY))
    pok = _uid('trp')
    fb.op('JSGte', a=prod, b=zero, offset=pok)
    fb.op('Mov', dst=prod, src=zero)
    fb.label(pok)
    return cost, rem, late, stock, prod
