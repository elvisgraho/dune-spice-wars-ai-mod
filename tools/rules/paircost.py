"""Pair cost quotes, war-funds predicates, wake helpers, and shared trade draft guard (re-exported by `rules/pairs.py`)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers

RULE_LOG_GROUP = 'pairs'  # preserve diagnostic identity across file split

PD_WAR_RETRY = PD_OTHER  # s: bounded retry for a WAR MissingResources refusal with an unreadable quote or apparent funds


def _war_quote(fb, b, cx, fac, victim):
    """(cost: f64, valid: bool) registers for `HDiplomacy.getWarDeclaringCosts(fac, victim)` (base x (1 + attributes) x
    truces held; empty array = free declaration, e.g. tribute subject or attr 1176). Carries validity separately:
    `valid` is True with `cost >= 0` for a readable array (including empty -> 0.0), and False with `cost = -1.0` when
    the array is null, an entry is null or missing `qty`, or any `qty` is negative."""
    dst, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    valid = fb.reg(cx.t('bool'))
    bad, done, head = _uid('wcb'), _uid('wcd'), _uid('wcl')
    fb.op('Mov', dst=dst, src=b.const('f64', -1))
    fb.op('Bool', dst=valid, value=False)
    fb.op('JNull', reg=fac, offset=done)
    fb.op('JNull', reg=victim, offset=done)
    arr = b.call('$HDiplomacy.getWarDeclaringCosts', fac, victim)
    fb.op('JNull', reg=arr, offset=done)
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    fb.op('Bool', dst=valid, value=True)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=done)
    el = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=el, offset=bad)
    qd = fb.get(el, 'qty')
    fb.op('JNull', reg=qd, offset=bad)
    fb.op('SafeCast', dst=q, src=qd)
    fb.op('JSLt', a=q, b=b.const('f64', 0), offset=bad)
    fb.op('Add', dst=dst, a=dst, b=q)
    fb.op('JAlways', offset=head)
    fb.label(bad)
    fb.op('Mov', dst=dst, src=b.const('f64', -1))
    fb.op('Bool', dst=valid, value=False)
    fb.label(done)
    return dst, valid


def _war_cost(fb, b, cx, fac, victim, valid=None):
    """f64 register: the Influence `HDiplomacy.getWarDeclaringCosts(fac, victim)` quotes for a war declaration
    (0.0 for a valid empty/free quote, -1.0 when unreadable/null). Writes `valid` (bool register) when given."""
    cost, ok = _war_quote(fb, b, cx, fac, victim)
    if valid is not None:
        fb.op('Mov', dst=valid, src=ok)
    return cost


def _war_funds_payable(fb, b, cx, fac, victim, inf, unpayable, invalid, rsv=None):
    """Shared WAR-only funds predicate: evaluates live `_war_quote(fac, victim)` against Influence `inf` (plus positive
    `rsv` when given). Jumps to `invalid` on an unreadable quote, `unpayable` when `inf < required`, and falls through
    when payable (including a valid free quote). Returns the `cost` f64 register (valid on fallthrough / `unpayable`)."""
    cost, valid = _war_quote(fb, b, cx, fac, victim)
    fb.op('JFalse', cond=valid, offset=invalid)
    if rsv is None:
        fb.op('JSLt', a=inf, b=cost, offset=unpayable)
    else:
        req = fb.reg(cx.t('f64'))
        nr = _uid('wfn')
        fb.op('Mov', dst=req, src=cost)
        fb.op('JSLte', a=rsv, b=b.const('f64', 0), offset=nr)
        fb.op('Add', dst=req, a=req, b=rsv)
        fb.label(nr)
        fb.op('JSLt', a=inf, b=req, offset=unpayable)
    return cost


def _war_wake_ok(fb, b, cx, fac, victim, t, inf, pw0, pf0, skip, q=None):
    """Shared WAR wake check (used by `wake_ok` and `_war_ask`): honours `pw0` (grace / status / bounded retry), and on
    a known funds refusal (`pf0` present) requotes `_war_funds_payable` live so a price drop or < PD_FUNDS gain wakes
    immediately, with a bounded `PD_WAR_RETRY` retry if the live quote becomes unreadable."""
    if q is None:
        q = fb.reg(cx.t('f64'))
    wt = fb.reg(cx.t('f64'))
    no_wt, no_fn, bad_q, short = _uid('wwn'), _uid('wwf'), _uid('wwb'), _uid('wws')
    fb.op('Mov', dst=wt, src=b.const('f64', -1))
    _map_val(fb, b, cx, pw0, victim, no_wt, dst=wt)
    fb.op('JSLt', a=t, b=wt, offset=skip)
    fb.label(no_wt)
    _map_val(fb, b, cx, pf0, victim, no_fn, dst=q)
    _war_funds_payable(fb, b, cx, fac, victim, inf, unpayable=short, invalid=bad_q)
    fb.op('JAlways', offset=no_fn)
    fb.label(short)
    b.call('haxe.ds.ObjectMap.set', pw0, fb.dyn(victim), fb.dyn(t))
    fb.op('JAlways', offset=skip)
    fb.label(bad_q)
    fb.op('JSLt', a=wt, b=b.const('f64', 0), offset=no_fn)
    fb.op('Add', dst=q, a=wt, b=b.const('f64', PD_WAR_RETRY))
    fb.op('JSLt', a=t, b=q, offset=skip)
    fb.label(no_fn)


def _add_qty(fb, b, cx, dst, arr):
    """dst (f64 register) += the sum of the `qty` entries of arr (an Array<{res, qty}>, null = none)."""
    done, head = _uid('aqd'), _uid('aql')
    fb.op('JNull', reg=arr, offset=done)
    k, q = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=done)
    qd = fb.get(b.call('hl.types.ArrayObj.getDyn', arr, k), 'qty')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=qd, offset=head)
    fb.op('SafeCast', dst=q, src=qd)
    fb.op('Add', dst=dst, a=dst, b=q)
    fb.op('JAlways', offset=head)
    fb.label(done)


def _skip_trade_draft(fb, b, cx, tm, busy):
    """TradeManager has one shared draft. Preserve unsent items on either side of it."""
    free, check = _uid('draft_free'), _uid('draft_check')
    cur = b.field(tm, 'activeTrade')
    fb.op('JNull', reg=cur, offset=free)
    stamp = fb.get(cur, 'time')
    fb.op('JNull', reg=stamp, offset=check)
    sent = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sent, src=stamp)
    fb.op('JSGt', a=sent, b=b.const('f64', 0), offset=free)
    fb.label(check)
    for side in ('sendRes', 'receiveRes'):
        items = b.call('$HTrade.getItemCount', fb.get(cur, side))
        fb.op('JSGt', a=items, b=b.const('i32', 0), offset=busy)
    fb.label(free)


def _pact_quote(fb, b, cx, tm, fac, x, forced):
    """f64 register: the Influence the engine will take for a Non-aggression Pact offer of fac to x, as
    `implInlineSendTrade` totals it (docs/REVERSING.md "Send refusals"): `HDiplomacy.getTreatyCosts("ImproveRelations",
    fac, x)` (the data cost 150 decayed by the war's age to a floor, times the attribute factors) plus, for a ForcePeace,
    `getProposeCost` = `TradeManager.getForceTreatyRes(_, "ImproveRelations")` (the data `forceCost`, 100; the player
    argument is never read). The offer's own resource list is empty. `dsend` `cost` shows only the force part."""
    dst = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    _add_qty(fb, b, cx, dst, b.call('$HDiplomacy.getTreatyCosts', fb.string('ImproveRelations'), fac, x))
    if forced:
        pn = fb.reg(cx.t('ent.Player'))
        fb.op('Null', dst=pn)
        _add_qty(fb, b, cx, dst, b.call('logic.TradeManager.getForceTreatyRes', tm, pn, fb.string('ImproveRelations')))
    return dst
