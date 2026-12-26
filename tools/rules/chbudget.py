"""CHOAM purchases and denial estimates, priced for the buyer. Never use private reserves in a rival's ETA."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks, reserve
from rules.chstake import WIN_FRAC, bonus_shortfall, null_arg
from rules.solcarry import emit_kit_reserve


def available_cash(fb, b, cx, st, fac, t, sol):
    """Return free Solari, engine reservations and the kit allowance before mode-specific spending floors."""
    free, sres, building, kit = (fb.reg(cx.t('f64')) for _ in range(4))
    zero, ready, done = b.const('f64', 0), _uid('chrs'), _uid('chfr')
    fb.op('Mov', dst=sres, src=zero)
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset=ready)
    rm = b.field(ctl, 'resourceManager')
    fb.op('JNull', reg=rm, offset=ready)
    fb.op('Mov', dst=sres, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, fb.string('Solari'),
                                     b.const('i32', -1)))
    fb.label(ready)
    reserve.held(fb, b, cx, fac, 'Solari', building)
    emit_kit_reserve(fb, b, cx, fac, t, kit, state=st)
    fb.op('Sub', dst=free, a=sol, b=sres)
    fb.op('Sub', dst=free, a=free, b=building)
    fb.op('Sub', dst=free, a=free, b=kit)
    fb.op('JSGte', a=free, b=zero, offset=done)
    fb.op('Mov', dst=free, src=zero)
    fb.label(done)
    return free, sres, kit


def block_cost(fb, b, cx, shares, total, quote):
    """Projected multi-lot cost including market impact at the *buyer's* quote."""
    cost = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=cost, a=shares, b=total)
    fb.op('Mul', dst=cost, a=cost, b=_ratio(fb, b, CH_IMPACT))
    fb.op('Add', dst=cost, a=cost, b=b.const('f64', 1))
    fb.op('Mul', dst=cost, a=cost, b=quote)
    fb.op('Mul', dst=cost, a=cost, b=shares)
    return cost


def require_economy(fb, b, cx, st, skip):
    """The all-routes fallback used for target selection cannot enable an actual Economy victory."""
    raw = fb.reg(cx.t('i32'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.ROUTES_RAW), st, skip, dst=raw, typ='i32')
    fb.op('And', dst=raw, a=raw, b=b.const('i32', 2))
    fb.op('JEq', a=raw, b=b.const('i32', 0), offset=skip)


def require_funded_block(fb, b, cx, st, fac, rival, t, skip):
    """Victory's full-block cash test. This is a budget estimate, not a guarantee of market supply."""
    require_economy(fb, b, cx, st, skip)
    shares, total, budget = (fb.reg(cx.t('f64')) for _ in range(3))
    _map_val(fb, b, cx, _global_map(fb, b, cx, CH_BLOCK), rival, skip, dst=shares)
    market = b.field(st, 'choamMarket')
    fb.op('JNull', reg=market, offset=skip)
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', market), offset=skip)
    fb.op('ToSFloat', dst=total, src=b.field(market, 'totalShares'))
    zero = b.const('f64', 0)
    fb.op('JSLte', a=total, b=zero, offset=skip)
    quote = b.call('logic.state.ChoamMarket.getShareBuyPrice', market, fac)
    fb.op('JSLte', a=quote, b=zero, offset=skip)
    fb.op('JSGt', a=quote, b=b.const('f64', CH_BLOCK_PX), offset=skip)
    cost = block_cost(fb, b, cx, shares, total, quote)
    sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    free, _, _kit = available_cash(fb, b, cx, st, fac, t, sol)
    fb.op('Sub', dst=budget, a=free, b=b.const('f64', CH_KEEP_SOL))
    net = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    check = _uid('chbc')
    fb.op('JSGte', a=net, b=zero, offset=check)
    deficit = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=deficit, a=net, b=b.const('f64', CH_KEEP_D))
    fb.op('Add', dst=budget, a=budget, b=deficit)
    fb.label(check)
    fb.op('JSGt', a=cost, b=budget, offset=skip)


def winning_lot(fb, b, cx, st, market, fac, shares, total, quote, stock):
    """Return the exact executable majority lot, or zero. Only this lot can spend through reserves."""
    qty, count = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    done = _uid('chwin')
    fb.op('Mov', dst=qty, src=b.const('i32', 0))
    need = bonus_shortfall(fb, b, cx, shares, total, *WIN_FRAC)
    fb.op('JSLte', a=need, b=b.const('f64', 0), offset=done)
    cost = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=cost, a=need, b=quote)
    fb.op('JSGt', a=cost, b=stock, offset=done)
    fb.op('ToInt', dst=count, src=need)
    fb.op('JSGt', a=count, b=b.field(market, 'openShares'), offset=done)
    require_economy(fb, b, cx, st, done)
    fb.op('JTrue', cond=b.call('logic.state.State.hasGameEnded', st), offset=done)
    # checkVictory reads the live constant. A data mod can move the line away from WIN_FRAC.
    const = fb.reg(cx.t('$Const'))
    fb.op('GetGlobal', dst=const, **{'global': cx.global_of('$Const')})
    cache = b.cast(b.field(const, 'valueCache'), 'hl.types.ArrayBytes_Float')
    fb.op('JNull', reg=cache, offset=done)
    threshold = b.call('hl.types.ArrayBytes_Float.getDyn', cache, b.const('i32', const_index('Game_Victory_Economy_ChoamShare')))
    fb.op('JNull', reg=threshold, offset=done)
    fb.op('JNotEq', a=b.cast(threshold, 'f64'), b=_ratio(fb, b, 0.5), offset=done)
    check = 'logic.state.ChoamMarket.checkBuyShares'
    reason = b.call(check, market, count, fac, null_arg(fb, cx, check, 3))
    code = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=code, value=reason)
    fb.op('JNotEq', a=code, b=b.const('i32', 1), offset=done)
    fb.op('Mov', dst=qty, src=count)
    fb.label(done)
    return qty
