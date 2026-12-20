"""Vanilla offers give at most their own intended quantity (docs/AI-POLICY.md, docs/AI-POLICY.md).

`Trading.doTrade` (every AI-generated offer: saving, intention, dump) fills what the AI gives in this loop, per proposed
resource r:

    qty       = faction.getResource(r)                                 stock
    finalQty  = min(ceil(requestedWeight / unitWeight), ceil(qty x tradeValuePercent))   (I32)
                Spice within valueCache[285] days of the next contract: min(finalQty, ceil(stock - contract cost))
    if valueCache[272] < finalQty: tradeManager.addResource(r.id, qty, faction)

so the gate reads `finalQty` and the call passes `qty`, the WHOLE stock: the first offered resource exceeds the ask by
orders of magnitude and ends the loop (143 accepted offers in the 30 newest logs of 2026-12-16 took a giver's stock to
<= 10 %; Atreides gave 24129 Solari for ~43 Spice, 1366 Spice 78 s before the tax). The ask loop above it passes its
own finalQty correctly. This rule rewrites the one `qty` argument of the offer-side `addResource` call to the float
the gate already compared (`ToSFloat finalQty`, still live in its register at the call): one register in one op, no
new function, no jump moved; only AI-generated offers go through this loop. Raises when the site is not exactly the one
read on the bytecode (two addResource calls; the second's amount comes from `getResource` and a `ToSFloat` of an I32
feeds the `JNotLt` just before it)."""
from rules.common import *  # noqa: F401,F403

DO_TRADE, ADD, GET = 'logic.ai.Trading.doTrade', 'logic.TradeManager.addResource', 'ent.Faction.getResource'
LOOK = 8  # ops before the call in which the gate's ToSFloat sits (the read bytecode: 5)


def cap_site(f, add, get, i32, f64):
    """(index of the offer-side addResource call, register of finalQty as F64) in function f, or ValueError."""
    sites = [i for i, o in enumerate(f.ops) if o.op == 'Call4' and o.df['fun'].value == add]
    if len(sites) != 2:
        raise ValueError(f'offer-cap: expected 2 addResource calls in doTrade, found {len(sites)}')
    i = sites[1]  # the ask loop is first, the offer loop second
    stock = f.ops[i].df['arg2'].value
    src = [j for j in range(i - 1, -1, -1) if f.ops[j].df.get('dst') is not None and f.ops[j].df['dst'].value == stock]
    if not src or f.ops[src[0]].op != 'Call2' or f.ops[src[0]].df['fun'].value != get:
        raise ValueError('offer-cap: the offered quantity is not a getResource result')
    for j in range(i - 1, i - 1 - LOOK, -1):
        o = f.ops[j]
        if o.op == 'ToSFloat' and f.regs[o.df['src'].value].value == i32 and f.regs[o.df['dst'].value].value == f64:
            fin = o.df['dst'].value
            gate = f.ops[j + 1]
            if gate.op != 'JNotLt' or gate.df['b'].value != fin:
                raise ValueError('offer-cap: finalQty is not what the gate compares')
            if any(f.ops[k].df.get('dst') is not None and f.ops[k].df['dst'].value == fin for k in range(j + 1, i)):
                raise ValueError('offer-cap: finalQty register is overwritten before the call')
            return i, fin
    raise ValueError('offer-cap: no ToSFloat of an I32 finalQty before the offer-side addResource call')


def build_offer_cap(cx):
    if VANILLA_FACTIONS:  # modded factions never call doTrade (tradegoods._no_start); keep doTrade pure vanilla for VANILLA_FACTIONS
        return {'offer-cap': 0}
    f = cx.fn(DO_TRADE)
    i, fin = cap_site(f, cx.fn(ADD).findex.value, cx.fn(GET).findex.value, cx.t('i32'), cx.t('f64'))
    f.ops[i].df['arg2'].value = fin
    return {'offer-cap': 1}
