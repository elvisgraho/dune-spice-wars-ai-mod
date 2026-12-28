"""CHOAM purchases and denial estimates, priced for the buyer. Never use private reserves in a rival's ETA."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks, reserve
from rules.chstake import CH_BLOCK_CRIT_D, CH_BLOCK_CRIT_SH, WIN_FRAC, bonus_shortfall, null_arg
from rules.solcarry import emit_kit_reserve

CH_BLOCK_BYPASS_SH = 0.44  # rival CHOAM share ratio bypassing stuck sres/building reserves in `block` mode
CH_BLOCK_BYPASS_D = 10.0   # days: rival finish horizon bypassing stuck sres/building reserves in `block` mode
CH_BLOCK_BIG_LOT = 10     # incremental block during a rival sprint or price crash
CH_BLOCK_BIG_SH = 0.32    # minimum rival share ratio for a sprint
CH_BLOCK_BIG_PX = 200.0   # maximum crash quote
CH_BLOCK_BIG_OPEN = 20.0  # minimum crash supply
CH_BLOCK_DRIBBLE_KEEP = 150.0  # operating cash when only one share can be bought


def emergency_block_cash(fb, b, cx, crit_now, lsh, dl, sol, free, quote, pool):
    """Return `(b_free, b_emerg, b_keep)` for CHOAM `block` mode:
    - When `crit_now` is True or rival is in imminent emergency win range (`lsh >= 0.44` or `dl <= 10d`), `b_emerg`
      is True and `b_free = max(free, sol)` (bypassing stuck engine `sres`/building reserves).
    - When `crit_now` is True (`ldn <= open + CH_LOT`) OR `lsh >= CH_BLOCK_CRIT_SH` (0.45) OR `dl <= CH_BLOCK_CRIT_D`
      (5d), release the last 150 Solari only if the pool and buyer can cover two shares.
      An immediate denial bypasses this helper. Other blocks keep CH_KEEP_SOL."""
    u = _uid('cheb')
    f64 = cx.t('f64')
    b_free, b_keep = fb.reg(f64), fb.reg(f64)
    b_emerg = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=b_free, src=free)
    fb.op('Mov', dst=b_keep, src=b.const('f64', CH_KEEP_SOL))
    fb.op('Bool', dst=b_emerg, value=False)
    fb.op('JTrue', cond=crit_now, offset=u + 'c')
    fb.op('JSGte', a=lsh, b=_ratio(fb, b, CH_BLOCK_CRIT_SH), offset=u + 'c')
    fb.op('JSLte', a=dl, b=b.const('f64', CH_BLOCK_CRIT_D), offset=u + 'c')
    fb.op('JSGte', a=lsh, b=_ratio(fb, b, CH_BLOCK_BYPASS_SH), offset=u + 'y')
    fb.op('JSGt', a=dl, b=b.const('f64', CH_BLOCK_BYPASS_D), offset=u + 'd')
    fb.op('JAlways', offset=u + 'y')
    fb.label(u + 'c')
    fb.op('Mov', dst=b_keep, src=b.const('f64', 0))
    fb.op('JSLt', a=pool, b=b.const('f64', 2), offset=u + 'single')
    # The market applies the buyer's developments and faction discounts to the whole lot.
    px2 = fb.reg(f64)
    fb.op('Add', dst=px2, a=quote, b=quote)
    fb.op('JSGte', a=sol, b=px2, offset=u + 'y')
    fb.label(u + 'single')
    fb.op('Mov', dst=b_keep, src=b.const('f64', CH_BLOCK_DRIBBLE_KEEP))
    fb.label(u + 'y')
    fb.op('Bool', dst=b_emerg, value=True)
    fb.op('JSLte', a=sol, b=b_free, offset=u + 'd')
    fb.op('Mov', dst=b_free, src=sol)
    fb.label(u + 'd')
    return b_free, b_emerg, b_keep


def protect_war_cash(fb, b, cx, sol, free, floor, keep):
    """Keep the wartime minimum after settlement. Cash already held counts toward that minimum."""
    extra = fb.reg(cx.t('f64'))
    done = _uid('chfloor')
    fb.op('Sub', dst=extra, a=sol, b=free)
    fb.op('Sub', dst=extra, a=floor, b=extra)
    fb.op('JSLte', a=extra, b=keep, offset=done)
    fb.op('Mov', dst=keep, src=extra)
    fb.label(done)


def rival_closing(fb, b, cx, st, fac, days):
    """Reserve discretionary cash if a rival is about to win by Hegemony or Governor.

    Use the public nearest finish, even before a leader switch confirms. Keep our own
    imminent Economy race open. The caller still checks every legal win and denial.
    """
    u = _uid('chclose')
    closing = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=closing, value=False)
    horizon = b.const('f64', bks.IMMINENT_D)
    eta = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.SOON_D), st, u)
    fb.op('JSGt', a=eta, b=horizon, offset=u)
    soon = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.SOON), st, u, typ='ent.Faction')
    fb.op('JEq', a=soon, b=fac, offset=u)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', soon), offset=u)
    route = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.ROUTE_NAME), soon, u, typ='String')
    zero = b.const('i32', 0)
    fb.op('JEq', a=b.call('String.__compare', route, fb.dyn(fb.string('heg'))), b=zero, offset=u + 'race')
    fb.op('JNotEq', a=b.call('String.__compare', route, fb.dyn(fb.string('gov'))), b=zero, offset=u)
    fb.label(u + 'race')
    fb.op('JSGt', a=days, b=horizon, offset=u + 'hold')
    require_economy(fb, b, cx, st, u + 'hold')
    fb.op('JAlways', offset=u)
    fb.label(u + 'hold')
    fb.op('Bool', dst=closing, value=True)
    fb.label(u)
    return closing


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


def winning_lot(fb, b, cx, st, market, fac, need):
    """Return the executable majority lot or zero. checkBuyShares includes the buyer's price and cash."""
    qty, count = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    done = _uid('chwin')
    fb.op('Mov', dst=qty, src=b.const('i32', 0))
    fb.op('JSLte', a=need, b=b.const('f64', 0), offset=done)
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


def update_immediate_block(fb, b, cx, st, market, rival, total, deny):
    """Keep enough shares to deny every legal one-transaction win in the current pool."""
    shares = b.call('ent.Faction.getResource', rival, b.const('i32', RES_SHARE))
    need = bonus_shortfall(fb, b, cx, shares, total, *WIN_FRAC)
    win = winning_lot(fb, b, cx, st, market, rival, need)
    done = _uid('chdeny')
    fb.op('JEq', a=win, b=b.const('i32', 0), offset=done)
    # Buying leaves totalShares unchanged. Leave at most need - 1 shares open.
    take = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=take, src=b.field(market, 'openShares'))
    fb.op('Sub', dst=take, a=take, b=need)
    fb.op('Add', dst=take, a=take, b=b.const('f64', 1))
    fb.op('JSLte', a=take, b=deny, offset=done)
    fb.op('Mov', dst=deny, src=take)
    fb.label(done)


def purchase_lot(fb, b, cx, mode, pool, quote, max_rsh, strict_cap, want, win, deny):
    """Choose one lot before the buyer's budget check. Only a live win or denial overrides ordinary caps."""
    u = _uid('chlot')
    qty = fb.reg(cx.t('f64'))
    zi = b.const('i32', 0)
    fb.op('ToSFloat', dst=qty, src=win)
    fb.op('JNotEq', a=win, b=zi, offset=u + 'done')
    fb.op('Mov', dst=qty, src=deny)
    fb.op('JSGt', a=deny, b=b.const('f64', 0), offset=u + 'done')
    fb.op('Mov', dst=qty, src=b.const('f64', CH_BUY_LOT))
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('block'))), b=zi, offset=u + 'cap')
    fb.op('JSGte', a=max_rsh, b=_ratio(fb, b, CH_BLOCK_BIG_SH), offset=u + 'big')
    fb.op('JSGt', a=quote, b=b.const('f64', CH_BLOCK_BIG_PX), offset=u + 'cap')
    fb.op('JSLt', a=pool, b=b.const('f64', CH_BLOCK_BIG_OPEN), offset=u + 'cap')
    fb.label(u + 'big')
    fb.op('Mov', dst=qty, src=b.const('f64', CH_BLOCK_BIG_LOT))
    fb.label(u + 'cap')
    fb.op('JSLte', a=qty, b=pool, offset=u + 'strict')
    fb.op('Mov', dst=qty, src=pool)
    fb.label(u + 'strict')
    fb.op('JEq', a=strict_cap, b=zi, offset=u + 'done')
    fb.op('JSLte', a=qty, b=want, offset=u + 'done')
    fb.op('Mov', dst=qty, src=want)
    fb.label(u + 'done')
    return qty
