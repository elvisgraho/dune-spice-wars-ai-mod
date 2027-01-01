"""CHOAM purchases and denial estimates, priced for the buyer. Never use private reserves in a rival's ETA."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.budget import SOL_DEDUP_BUILD, SOL_DISCRETIONARY, SOL_KIT, emit_solari_free, emit_solari_reserved
from rules.chstake import CH_BLOCK_CRIT_D, CH_BLOCK_CRIT_SH, WIN_FRAC, bonus_shortfall, null_arg

CH_BLOCK_BYPASS_SH = 0.38  # rival CHOAM share ratio bypassing stuck sres/building reserves in `block` mode
CH_BLOCK_BYPASS_D = 18.0   # days: rival finish horizon bypassing stuck sres/building reserves in `block` mode
CH_BLOCK_BIG_LOT = 10     # incremental block during a rival sprint or price crash
CH_BLOCK_BIG_SH = 0.32    # minimum rival share ratio for a sprint
CH_BLOCK_BIG_PX = 200.0   # maximum crash quote
CH_BLOCK_BIG_OPEN = 20.0  # minimum crash supply
CH_BLOCK_KIT_KEEP = 500.0  # Solari kept for MDefenseSabotage kit during non-critical L2 base-kill `block`
CH_BLOCK_SINGLE_KEEP = 150.0  # operating cash after an incremental one-share block
CH_STAKE_CPF = 8       # max free CP for voluntary `stake` buying (fill army before dumping Solari into shares)
CH_STAKE_FLOOR = 1000  # minimum after a voluntary stake before income adjustments
CH_ARMY_SURPLUS = 2000  # extra Solari cushion above the war reserve, uncovered refill, operating floor and lot
CH_ARMY_CHEAP_PX = 100  # max share price `px` exempt from `why=army` (don't skip cheap early shares; CH_STAKE_FLOOR still guards Solari)
CH_ARMY_MP_LOW = 40     # Manpower stock below which infantry recruitment is MP-bottlenecked
CH_ARMY_MP_FREE = 900   # min (free - wr) Solari (when net > 0) to bypass `why=army` while MP-bottlenecked (mp < CH_ARMY_MP_LOW)
CH_ASN_SELL_SOL = 300.0   # Solari threshold below which an assassinated faction sells an emergency CHOAM lot
CH_ASN_SELL_TGT = 350.0   # target Solari after emergency counter-assassination share sale (CellSearch 200 + cushion)
CH_ASN_SELL_MIN = 5       # minimum emergency sale lot (clamped to held shares)
CH_ASN_SELL_MAX = 20      # maximum emergency sale lot
CH_ASN_SELL_PX_MIN = 10.0 # floor on sell price divisor
CH_SELL_BLOCK_SH = 0.28   # rival CHOAM share ratio blocking emergency share sales (unless Solari < 0 and sol_net < 0)
CH_SELL_BLOCK_D = 45.0    # days: rival CH_FINISH horizon blocking emergency share sales (unless Solari < 0 and sol_net < 0)


def check_army_budget(fb, b, cx, x, mode, net, surplus, refill_held, price, lot_cost, why, note):
    """Check a voluntary stake against the army refill still missing from the war reserve."""
    f64, zero, zi = cx.t('f64'), b.const('f64', 0), b.const('i32', 0)
    cp_ok = _uid('chcp')
    fb.op('JNotEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('stake'))), b=zi, offset=cp_ok)
    cpf, cpc = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=cpf, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', RES_CP)))
    fb.op('JSLte', a=cpf, b=b.const('f64', CH_STAKE_CPF), offset=cp_ok)
    fb.op('JSLte', a=price, b=b.const('f64', CH_ARMY_CHEAP_PX), offset=cp_ok)
    cp_mp = _uid('chcm')
    fb.op('JSLte', a=net, b=zero, offset=cp_mp)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', x, b.const('i32', DEN_RES_MP)),
          b=b.const('f64', CH_ARMY_MP_LOW), offset=cp_mp)
    fb.op('JSGte', a=surplus, b=b.const('f64', CH_ARMY_MP_FREE), offset=cp_ok)
    fb.label(cp_mp)
    fb.op('Mul', dst=cpc, a=cpf, b=b.const('f64', CH_WAR_CP_SOL))
    fb.op('Sub', dst=cpc, a=cpc, b=refill_held)
    fb.op('JSGte', a=cpc, b=zero, offset=cp_ok + 'floor')
    fb.op('Mov', dst=cpc, src=zero)
    fb.label(cp_ok + 'floor')
    fb.op('Add', dst=cpc, a=cpc, b=b.const('f64', CH_STAKE_FLOOR + CH_ARMY_SURPLUS))
    fb.op('Add', dst=cpc, a=cpc, b=lot_cost)
    fb.op('JSGte', a=surplus, b=cpc, offset=cp_ok)
    fb.op('Mov', dst=why, src=fb.string('army'))
    fb.op('JAlways', offset=note)
    fb.label(cp_ok)


def emergency_block_cash(fb, b, cx, crit_now, lsh, dl, sol, free, fac=None, sh_emerg=None):
    """Return `(b_free, b_emerg, b_keep)` for CHOAM `block` mode:
    - When `crit_now` is True, `dl <= CH_BLOCK_BYPASS_D` (18d), or (`sh_emerg` is True and `lsh >= 0.38`),
      `b_emerg` is True and `b_free = max(free, sol)` (bypassing stuck engine `sres`/building reserves).
    - When `crit_now` is True, `dl <= CH_BLOCK_CRIT_D` (5d), or (`sh_emerg` is True
      and `lsh >= CH_BLOCK_CRIT_SH` (0.45)), release the reserve. The buyer checks the
      one-share operating floor after sizing the lot. Exact denials bypass this helper.
    - Otherwise, protect `CH_BLOCK_KIT_KEEP` (500 Solari for `MDefenseSabotage`) during L2 base-kill campaigns
      (`PLAN_LEVEL >= 2`), else `CH_KEEP_SOL`."""
    u = _uid('cheb')
    f64 = cx.t('f64')
    b_free, b_keep = fb.reg(f64), fb.reg(f64)
    b_emerg = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=b_free, src=free)
    fb.op('Mov', dst=b_keep, src=b.const('f64', CH_KEEP_SOL))
    fb.op('Bool', dst=b_emerg, value=False)
    fb.op('JTrue', cond=crit_now, offset=u + 'c')
    fb.op('JSLte', a=dl, b=b.const('f64', CH_BLOCK_CRIT_D), offset=u + 'c')
    if sh_emerg is not None:
        fb.op('JFalse', cond=sh_emerg, offset=u + 'nc')
    fb.op('JSGte', a=lsh, b=_ratio(fb, b, CH_BLOCK_CRIT_SH), offset=u + 'c')
    if sh_emerg is not None:
        fb.label(u + 'nc')
    if fac is not None:
        bks.plan_level_below(fb, b, cx, fac, 2, u + 'nk')
        fb.op('Mov', dst=b_keep, src=b.const('f64', CH_BLOCK_KIT_KEEP))
        fb.label(u + 'nk')
    fb.op('JSLte', a=dl, b=b.const('f64', CH_BLOCK_BYPASS_D), offset=u + 'y')
    if sh_emerg is not None:
        fb.op('JFalse', cond=sh_emerg, offset=u + 'd')
    fb.op('JSLt', a=lsh, b=_ratio(fb, b, CH_BLOCK_BYPASS_SH), offset=u + 'd')
    fb.op('JAlways', offset=u + 'y')
    fb.label(u + 'c')
    fb.op('Mov', dst=b_keep, src=b.const('f64', 0))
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
    Economy race open only if it can finish by that deadline. The caller still checks every legal win and denial.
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
    fb.op('JSGt', a=days, b=eta, offset=u + 'hold')
    require_economy(fb, b, cx, st, u + 'hold')
    fb.op('JAlways', offset=u)
    fb.label(u + 'hold')
    fb.op('Bool', dst=closing, value=True)
    fb.label(u)
    return closing


def public_sol_net(fb, b, cx, fac, t, dst):
    """Update and load `dst` (f64) = public CH_NET_EMA_D-day EMA of `getCachedResNetProd(fac, RES_SOLARI)`.
    Reads only public cached production and `state.time` (no `sres`, `reserve.held`, or `solema`: sec4 safe).
    Initializes to instant net on first sight so single-pass checks match instant rate."""
    f64 = cx.t('f64')
    inst, ema, age, al, dn = (fb.reg(f64) for _ in range(5))
    u = _uid('chne')
    emap, tmap = _global_map(fb, b, cx, CH_NET_EMA), _global_map(fb, b, cx, CH_NET_T)
    fb.op('Mov', dst=inst, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)))
    fb.op('Mov', dst=ema, src=inst)
    ev = b.call('haxe.ds.ObjectMap.get', emap, fb.dyn(fac))
    fb.op('JNull', reg=ev, offset=u + 's')
    fb.op('SafeCast', dst=ema, src=ev)
    _age(fb, b, cx, tmap, fac, t, u + 's', dst=age)
    fb.op('SDiv', dst=al, a=age, b=b.const('f64', CH_NET_EMA_D * CH_DAY_S))
    fb.op('JSLt', a=al, b=b.const('f64', 1), offset=u + 'a')
    fb.op('Mov', dst=al, src=b.const('f64', 1))
    fb.label(u + 'a')
    fb.op('JSGte', a=al, b=b.const('f64', 0), offset=u + 'b')
    fb.op('Mov', dst=al, src=b.const('f64', 0))
    fb.label(u + 'b')
    fb.op('Sub', dst=dn, a=inst, b=ema)
    fb.op('Mul', dst=dn, a=dn, b=al)
    fb.op('Add', dst=ema, a=ema, b=dn)
    fb.label(u + 's')
    b.call('haxe.ds.ObjectMap.set', emap, fb.dyn(fac), fb.dyn(ema))
    b.call('haxe.ds.ObjectMap.set', tmap, fb.dyn(fac), fb.dyn(t))
    fb.op('Mov', dst=dst, src=ema)


def available_cash(fb, b, cx, st, fac, t, sol):
    """Return free Solari (deduplicated sres+building, kit, CellSearch, ASN), deduplicated building/engine reserve, and kit allowance."""
    free = emit_solari_free(fb, b, cx, fac, SOL_DISCRETIONARY)
    sres = emit_solari_reserved(fb, b, cx, fac, SOL_DEDUP_BUILD)
    kit = emit_solari_reserved(fb, b, cx, fac, SOL_KIT)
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


def majority_window(fb, b, cx, st, market, fac, need):
    """Return (executable quantity, days until a funded cooldown expires before our next review).

    Both are zero for an ordinary forecast. Only an engine-approved purchase sets the quantity.
    """
    from rules.pairs import _reasons
    reasons = _reasons(cx)
    qty, count = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    wait, unlock, cost, funds = (fb.reg(cx.t('f64')) for _ in range(4))
    done = _uid('chwin')
    zero = b.const('f64', 0)
    fb.op('Mov', dst=qty, src=b.const('i32', 0))
    fb.op('Mov', dst=wait, src=zero)
    fb.op('JSLte', a=need, b=zero, offset=done)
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
    fb.op('JNotEq', a=code, b=b.const('i32', reasons.index('Success')), offset=done + 'cd')
    fb.op('Mov', dst=qty, src=count)
    fb.op('JAlways', offset=done)
    fb.label(done + 'cd')
    # Cooldown is checked after sanctions and supply, but BEFORE funds. Never count future income.
    fb.op('JNotEq', a=code, b=b.const('i32', reasons.index('CHOAMCooldown')), offset=done)
    timer = 'logic.state.ChoamMarket.getTimeToNextTransaction'
    seconds = b.call(timer, market, fac, null_arg(fb, cx, timer, 2))
    fb.op('JSLte', a=seconds, b=zero, offset=done)
    fb.op('JSGt', a=seconds, b=b.const('f64', CH_T), offset=done)
    report = b.field(st, 'spiceReport')
    fb.op('JNull', reg=report, offset=done)
    fb.op('Add', dst=unlock, a=b.field(st, 'time'), b=seconds)
    fb.op('JSGte', a=unlock, b=b.call('logic.state.SpiceReport.getNextReportDate', report), offset=done)
    quote = b.call('logic.state.ChoamMarket.getShareBuyPrice', market, fac)
    fb.op('JSLte', a=quote, b=zero, offset=done)
    fb.op('Mul', dst=cost, a=quote, b=need)
    fb.op('Mov', dst=funds, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)))
    days, loss = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=days, a=seconds, b=b.const('f64', CH_DAY_S))
    net = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    fb.op('JSGte', a=net, b=zero, offset=done + 'cash')
    fb.op('Mul', dst=loss, a=net, b=days)
    fb.op('Add', dst=funds, a=funds, b=loss)
    fb.label(done + 'cash')
    fb.op('JSLt', a=funds, b=cost, offset=done)
    fb.op('Mov', dst=wait, src=days)
    fb.label(done)
    return qty, wait


def update_immediate_block(fb, b, cx, st, market, rival, total, deny, soon, free, quote, net):
    """Keep the largest live denial and the largest fully affordable preemption separately."""
    shares = b.call('ent.Faction.getResource', rival, b.const('i32', RES_SHARE))
    need = bonus_shortfall(fb, b, cx, shares, total, *WIN_FRAC)
    win, wait = majority_window(fb, b, cx, st, market, rival, need)
    done = _uid('chdeny')
    zero = b.const('f64', 0)
    fb.op('JNotEq', a=win, b=b.const('i32', 0), offset=done + 'take')
    fb.op('JSLte', a=wait, b=zero, offset=done)
    fb.label(done + 'take')
    # Buying leaves totalShares unchanged. Leave at most need - 1 shares open.
    take = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=take, src=b.field(market, 'openShares'))
    fb.op('Sub', dst=take, a=take, b=need)
    fb.op('Add', dst=take, a=take, b=b.const('f64', 1))
    fb.op('JSGt', a=wait, b=zero, offset=done + 'soon')
    fb.op('JSLte', a=take, b=deny, offset=done)
    fb.op('Mov', dst=deny, src=take)
    fb.op('JAlways', offset=done)
    fb.label(done + 'soon')
    fb.op('JSLte', a=take, b=soon, offset=done)
    fb.op('JSLte', a=quote, b=zero, offset=done)
    cost, deficit = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mul', dst=cost, a=take, b=quote)
    fb.op('Add', dst=cost, a=cost, b=b.const('f64', CH_KEEP_SOL))
    fb.op('JSGte', a=net, b=zero, offset=done + 'test')
    fb.op('Mul', dst=deficit, a=net, b=b.const('f64', CH_KEEP_D))
    fb.op('Sub', dst=cost, a=cost, b=deficit)
    fb.label(done + 'test')
    fb.op('JSGt', a=cost, b=free, offset=done)
    fb.op('Mov', dst=soon, src=take)
    fb.label(done)


def purchase_lot(fb, b, cx, mode, pool, quote, leader_share, strict_cap, want, win, deny):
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
    fb.op('JSGte', a=leader_share, b=_ratio(fb, b, CH_BLOCK_BIG_SH), offset=u + 'big')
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


def sale_only(fb, b, cx, fac, sol, shares, cooldown, can5, done):
    """Skip a restricted buyer unless an emergency sale still needs its own engine check."""
    from rules.opsbrain.slots import _assassination
    from rules.pairs import _reasons

    u = _uid('chsell')
    restricted = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=restricted, value=False)
    fb.op('JSGt', a=cooldown, b=b.const('f64', 0), offset=u + 'blocked')
    # Only quantity-independent refusals apply to every lot. A smaller purchase
    # can still be legal when the five-share probe fails on cash or supply.
    reasons = _reasons(cx)
    for reason in ('BlockedBy', 'BuySharesBlockedByLandsraad'):
        fb.op('JEq', a=can5, b=b.const('i32', reasons.index(reason)), offset=u + 'blocked')
    fb.op('JAlways', offset=u + 'ready')
    fb.label(u + 'blocked')
    fb.op('JSGte', a=sol, b=b.const('f64', CH_ASN_SELL_SOL), offset=done)
    fb.op('JSLte', a=shares, b=b.const('f64', 0), offset=done)
    _assassination(fb, b, fac, done)
    fb.op('Bool', dst=restricted, value=True)
    fb.label(u + 'ready')
    return restricted


def emit_assassin_sell(fb, b, cx, st, fac, mkt, facs, sol, net, t, mode, win, minem, done_lbl):
    """Emergency CHOAM share sale when `fac` has a detected incoming assassination and `sol < CH_ASN_SELL_SOL`.

    Never dumps shares when `win != 0`, or when in active CHOAM `block` mode or any living rival is a live CHOAM
    threat (`ratio >= CH_SELL_BLOCK_SH` or `CH_FINISH <= CH_SELL_BLOCK_D`), unless in genuine Solari bankruptcy
    emergency (`sol < 0` and `net < 0`). Sells `min(sh, clamp(ceil((350 - sol) / max(10, sell_px)), 5, 20))` shares
    via `checkSellShares` + `sellShares`, stamps `CH_MINE[fac] = t`, and jumps to `done_lbl` on a settled sale.
    """
    from rules.opsbrain.slots import _assassination
    from rules.pairs import _reasons
    u = _uid('chasl')
    skip = u + 'sk'
    f64, i32 = cx.t('f64'), cx.t('i32')
    zero, zi = b.const('f64', 0), b.const('i32', 0)
    fb.op('JSGte', a=sol, b=b.const('f64', CH_ASN_SELL_SOL), offset=skip)
    fb.op('JNotEq', a=win, b=zi, offset=skip)
    _assassination(fb, b, fac, skip)
    fb.op('JTrue', cond=b.call('logic.state.State.hasGameEnded', st), offset=skip)
    fb.op('JSLt', a=sol, b=zero, offset=u + 'bk')
    fb.op('JAlways', offset=u + 'gr')
    fb.label(u + 'bk')
    fb.op('JSLt', a=net, b=zero, offset=u + 'ok')
    fb.label(u + 'gr')
    fb.op('JEq', a=b.call('String.__compare', mode, fb.dyn(fb.string('block'))), b=zi, offset=skip)
    require_economy(fb, b, cx, st, u + 'ok')
    finm = _global_map(fb, b, cx, CH_FINISH)
    c_sh, c_d = _ratio(fb, b, CH_SELL_BLOCK_SH), b.const('f64', CH_SELL_BLOCK_D)
    ri, cdl = fb.reg(i32), fb.reg(f64)
    fb.op('Mov', dst=ri, src=zi)
    b.loop_head(u + 'rl')
    fb.op('JSGte', a=ri, b=b.field(facs, 'length'), offset=u + 'ok')
    rc = b.as_a(b.call('hl.types.ArrayObj.getDyn', facs, ri), 'ent.Faction', u + 'rx')
    fb.op('JEq', a=rc, b=fac, offset=u + 'rx')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', rc), offset=u + 'rx')
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', mkt, rc), offset=u + 'rx')
    fb.op('JSGte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, rc), b=c_sh, offset=skip)
    _map_val(fb, b, cx, finm, rc, u + 'rx', dst=cdl)
    fb.op('JSLte', a=cdl, b=c_d, offset=skip)
    fb.label(u + 'rx')
    fb.op('Incr', dst=ri)
    fb.op('JAlways', offset=u + 'rl')
    fb.label(u + 'ok')
    sh = b.call('logic.state.ChoamMarket.getFactionShares', mkt, fac)
    fb.op('JSLte', a=sh, b=zi, offset=skip)
    px = b.call('logic.state.ChoamMarket.getShareSellPrice', mkt, fac)
    fb.op('JSLte', a=px, b=zero, offset=skip)  # also guards Portfolio Scrutiny (sell price == 0)
    denom, raw, qf = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=denom, src=px)
    fb.op('JSGte', a=denom, b=b.const('f64', CH_ASN_SELL_PX_MIN), offset=u + 'px')
    fb.op('Mov', dst=denom, src=b.const('f64', CH_ASN_SELL_PX_MIN))
    fb.label(u + 'px')
    fb.op('Sub', dst=raw, a=b.const('f64', CH_ASN_SELL_TGT), b=sol)
    fb.op('SDiv', dst=raw, a=raw, b=denom)
    qi = fb.reg(i32)
    fb.op('ToInt', dst=qi, src=raw)
    fb.op('ToSFloat', dst=qf, src=qi)
    fb.op('JSLte', a=raw, b=qf, offset=u + 'cl')
    fb.op('Incr', dst=qi)
    fb.label(u + 'cl')
    fb.op('JSGte', a=qi, b=b.const('i32', CH_ASN_SELL_MIN), offset=u + 'lo')
    fb.op('Mov', dst=qi, src=b.const('i32', CH_ASN_SELL_MIN))
    fb.label(u + 'lo')
    fb.op('JSLte', a=qi, b=b.const('i32', CH_ASN_SELL_MAX), offset=u + 'hi')
    fb.op('Mov', dst=qi, src=b.const('i32', CH_ASN_SELL_MAX))
    fb.label(u + 'hi')
    fb.op('JSLte', a=qi, b=sh, offset=u + 'sh')
    fb.op('Mov', dst=qi, src=sh)
    fb.label(u + 'sh')
    ok_idx = b.const('i32', _reasons(cx).index('Success'))
    chk = 'logic.state.ChoamMarket.checkSellShares'
    code = fb.reg(i32)
    fb.op('EnumIndex', dst=code, value=b.call(chk, mkt, qi, fac, null_arg(fb, cx, chk, 3)))
    fb.op('JNotEq', a=code, b=ok_idx, offset=skip)
    sell = 'logic.state.ChoamMarket.sellShares'
    fb.op('EnumIndex', dst=code, value=b.call(sell, mkt, qi, fac, null_arg(fb, cx, sell, 3)))
    fb.op('JNotEq', a=code, b=ok_idx, offset=skip)
    b.call('haxe.ds.ObjectMap.set', minem, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset=done_lbl)
    fb.label(skip)
