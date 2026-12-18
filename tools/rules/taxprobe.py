"""Spice tax probe (docs/LOG-CONTRACT.md `taxat` / `taxpre`; progress.md killplan 071904: Fremen's third Imperial tax missed with
597 Spice against a cost of 532 read at g1990-2010, `tpay ok 0`; the same at g2250 in 020953 / 223125 Fremen and 023737 Smugglers).
Observation only, nothing it reads is changed.

`build_tax_settle` wraps the one call `Contracts.nextContract` makes to `Contract.nextContract` (the moment the engine settles
the contract: `hasResource(Spice, getCurrentContractCost())`, paid or `doUnpaidEffects`). It reads the contract's numbers just
before the original call and logs `taxat` after it, with the pay history's last entry read back (`ok` 1 paid, 0 unpaid, -1
unread). The original runs exactly once with its arguments whatever the reads do. The game-start call (no contract passed yet)
is not logged.

`tax_pre_row` is the periodic part, called from the trade tick (rules/trade.py `build_trade_tick`): the same numbers as `taxpre`
once per tax at the first pass inside TAXPRE_FAR s of the due time (`w` 0) and once at the first inside TAXPRE_NEAR s (`w` 1; the
pass is every TR_T s, so this is the last one before the tax). Together they say whether the cost or the stock moved late."""
from rules.common import *  # noqa: F401,F403
from rules.army import _one_site
from rules.vgate import gate_site

TAXPRE_FAR = 130     # s before the tax: the first of the two `taxpre` reads (the last `tneed` of killplan 071904 was g2010, 240 s out)
TAXPRE_NEAR = 12     # s before the tax: the second (the trade pass is every TR_T 10 s, so one pass lands inside it)
TAXPRE_KEY = ('taxprf', 'taxprn')   # throttle maps (one row per tax and faction per window)
TAXPRE_GAP = 400     # s: a window's row is not repeated inside it (a tax is 750 s apart)
TAXSTEP_MAP = 'tspl'  # faction -> the Spice stock at the last trade pass (`spstep`)
TAXSTEP_MIN = 10     # Spice: a fall under this between two passes is no row (TR_UNIT: the smallest lump the trade rule moves)


def _atb(fb, b, cx, ent, attr):
    """f64 register = ent.getAtbVal(attr) (a multiplier product: 1 with no holder)."""
    gav = cx.fn('ent.Object.getAtbVal')
    gat = [a.value for a in cx.code.types[gav.type.value].definition.args]
    gobj, gref, gfac = fb.reg(gat[0]), fb.reg(gat[2]), fb.reg(gat[3])
    fb.op('Mov', dst=gobj, src=ent)
    fb.op('Null', dst=gref)
    fb.op('Null', dst=gfac)
    v = fb.reg(cx.t('f64'))
    fb.op('Call4', dst=v, fun=gav.findex.value, arg0=gobj, arg1=b.const('i32', attr), arg2=gref, arg3=gfac)
    return v


def _slots(fb, b, cx, ct):
    """`_read`'s output registers for contract register `ct`, set to 0 / null here: a caller that logs after a branch skipping
    the read (build_tax_settle's row after the original call) reads them on every path."""
    def ret(name):
        return cx.code.types[cx.fn(name).type.value].definition.ret.value
    cm_t = ret('ent.Faction.get_contractManager')
    out = []
    for t in (ret('ent.Faction.getCurrentContractCost'), ret('logic.faction.Contract.getTotalCost'),
              ret('ent.Faction.getResource'), cx.t('i32'), cx.t('f64'), cx.t('f64'),
              ret('logic.faction.Contract.getCostMultiplier'), ret('logic.faction.Contract.getBaseAmount'),
              cx.field_type(fb.regs[ct], 'currentProdTax'), cx.field_type(cm_t, 'passedContracts')):
        r = fb.reg(t)
        if t in (cx.t('f64'), cx.t('i32')):
            fb.op('Mov', dst=r, src=b.const('f64' if t == cx.t('f64') else 'i32', 0))
        else:
            fb.op('Null', dst=r)
        out.append(r)
    return out


def _read(fb, b, cx, fac, ct, cm, out=None):
    """Registers filled from the contract `ct` of faction `fac` (contract manager `cm`): the fields of both rows, moved into
    `out` (`_slots`, same order) when given. Call inside a try block: a failed read skips what follows it (the caller logs
    only after the last read)."""
    zi = b.const('i32', 0)
    has = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=has, src=zi)
    cost = b.call('ent.Faction.getCurrentContractCost', fac)
    stock = b.call('ent.Faction.getResource', fac, zi)
    tot = b.call('logic.faction.Contract.getTotalCost', ct)
    base = b.call('logic.faction.Contract.getBaseAmount', ct)
    mult = b.call('logic.faction.Contract.getCostMultiplier', ct)
    ptax = b.field(ct, 'currentProdTax')
    passed = b.field(cm, 'passedContracts')
    a879, a880 = _atb(fb, b, cx, fac, 879), _atb(fb, b, cx, fac, 880)
    hs, he = _uid('txhs'), _uid('txhe')
    fb.op('JTrue', cond=b.call('ent.Faction.hasResource', fac, zi, cost), offset=hs)  # the call Contract.nextContract makes
    fb.op('JAlways', offset=he)
    fb.label(hs)
    fb.op('Mov', dst=has, src=b.const('i32', 1))
    fb.label(he)
    fields = [('cost', cost), ('tot', tot), ('stk', stock), ('has', has), ('b879%', a879), ('b880%', a880), ('mul%', mult),
              ('base', base), ('ptax', ptax), ('pc', passed)]
    if out is None:
        return fields
    for (_, r), o in zip(fields, out):
        fb.op('Mov', dst=o, src=r)
    return [(k, o) for (k, _), o in zip(fields, out)]


def tax_pre_row(fb, b, cx, helpers, fac, cm, rem):
    """The periodic `taxpre` rows (module doc): `rem` = s to the next contract date (f64 register), `fac` the faction, `cm` its
    contract manager (non-null). Called inside the trade tick, which already holds its own try block; this opens its own."""
    g = fb.try_()
    end = _uid('txpe')
    ct = b.field(cm, 'contract')
    fb.op('JNull', reg=ct, offset=end)
    fb.op('JSLte', a=rem, b=b.const('f64', 0), offset=end)
    for w, (key, span) in enumerate(zip(TAXPRE_KEY, (TAXPRE_FAR, TAXPRE_NEAR))):
        nxt = _uid('txpn')
        fb.op('JSGt', a=rem, b=b.const('f64', span), offset=nxt)
        _throttle(fb, b, cx, key, fac, TAXPRE_GAP, nxt)
        fields = _read(fb, b, cx, fac, ct, cm)
        wr = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=wr, src=b.const('i32', w))
        _log_ev(fb, b, cx, helpers, 'taxpre', [('f', fb.get(fac, 'kind')), ('w', wr), ('rem', rem)] + fields)
        fb.label(nxt)
    fb.label(end)
    fb.end_try(g)


def spice_step_row(fb, b, cx, helpers, fac, rem):
    """Row `spstep` (docs/LOG-CONTRACT.md): the Spice stock fell by more than TAXSTEP_MIN between two trade passes with the tax
    still ahead and inside TR_IN_WIN. Net production is never negative and the exchange sells the flow before it reaches the
    stock, so a fall is a lump sink; killplan 20261218-125938 Fremen lost ~98 Spice at g5973-5979 (snap 681 at g5970, `spxout`
    stk 591 at g5979.7, no `tsend` / `tin` / `qhold` row in between) and missed the g6003 tax by 44; no row named the sink.
    `rem` = s to the contract date (f64 register). Called inside the trade tick; opens its own try."""
    g = fb.try_()
    new = _uid('spsn')
    stock = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', 0)))
    mp = _global_map(fb, b, cx, TAXSTEP_MAP)
    was, d = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=was, src=stock)
    _map_val(fb, b, cx, mp, fac, new, dst=was)
    fb.op('Sub', dst=d, a=was, b=stock)
    fb.op('JSLte', a=d, b=b.const('f64', TAXSTEP_MIN), offset=new)
    fb.op('JSLte', a=rem, b=b.const('f64', 0), offset=new)
    fb.op('JSGt', a=rem, b=b.const('f64', TR_IN_WIN), offset=new)
    _log_ev(fb, b, cx, helpers, 'spstep', [('f', fb.get(fac, 'kind')), ('was', was), ('now', stock), ('d', d), ('rem', rem),
                                           ('cost', b.call('ent.Faction.getCurrentContractCost', fac))])
    fb.label(new)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(fac), fb.dyn(stock))
    fb.end_try(g)


def build_tax_settle(cx, helpers, new_ids):
    """tax-settle: wrapper of `Contract.nextContract(isGameStart)` at its one call site in `Contracts.nextContract` (module doc)."""
    site = _one_site(cx, 'logic.faction.Contracts.nextContract', 'logic.faction.Contract.nextContract')
    of = cx.fn('logic.faction.Contract.nextContract')
    args = [a.value for a in cx.code.types[of.type.value].definition.args]
    fb = FB(cx, args, cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zi = b.const('i32', 0)
    ok, n = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ok, src=b.const('i32', -1))
    fb.op('Mov', dst=n, src=zi)
    logged = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=logged, src=zi)
    slots = _slots(fb, b, cx, 0)
    fac = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=fac)
    # ---- before the call: the numbers the engine is about to read
    g = fb.try_()
    fb.op('Mov', dst=fac, src=b.cast(b.field(0, 'owner'), 'ent.Faction'))
    fb.op('JNull', reg=fac, offset='pre_end')
    cm = b.call('ent.Faction.get_contractManager', fac)
    fb.op('JNull', reg=cm, offset='pre_end')
    fb.op('JSLte', a=b.field(cm, 'passedContracts'), b=zi, offset='pre_end')  # the game-start call: no contract passed yet
    fields = _read(fb, b, cx, fac, 0, cm, slots)
    fb.op('Mov', dst=logged, src=b.const('i32', 1))
    fb.label('pre_end')
    fb.end_try(g)
    # ---- the original, once, with its arguments
    fb.op('Call2', dst=void, fun=site.df['fun'].value, arg0=0, arg1=1)
    # ---- after: the pay history's last entry (the engine appends true / false), then the row
    g2 = fb.try_()
    fb.op('JEq', a=logged, b=zi, offset='post_end')
    cm2 = b.call('ent.Faction.get_contractManager', fac)
    fb.op('JNull', reg=cm2, offset='post_end')
    arr = fb.get(cm2, 'contract', 'payHistory', 'array')
    ln = fb.get(cm2, 'contract', 'payHistory', 'array', 'length')
    fb.op('JNull', reg=ln, offset='post_end')
    fb.op('SafeCast', dst=n, src=ln)
    nulldyn = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nulldyn)
    s = b.call('$Std.string', arr)
    lt = b.call('String.lastIndexOf', s, fb.string('true'), nulldyn)
    lf = b.call('String.lastIndexOf', s, fb.string('false'), nulldyn)
    fb.op('Mov', dst=ok, src=b.const('i32', 0))
    fb.op('JSLte', a=lt, b=lf, offset='post_row')
    fb.op('Mov', dst=ok, src=b.const('i32', 1))
    fb.label('post_row')
    _log_ev(fb, b, cx, helpers, 'taxat', [('f', fb.get(fac, 'kind')), ('k', b.field(0, 'kind')), ('ok', ok), ('n', n)] + fields)
    fb.label('post_end')
    fb.end_try(g2)
    fb.label('r')
    fb.op('Ret', ret=void)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('owner',))  # rules/vgate.py
    new_ids.add(w)
    return {'tax-settle': 1}
