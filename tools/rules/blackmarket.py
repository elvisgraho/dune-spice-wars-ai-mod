"""Black market Spice for the tax (AI-POLICY "Spice tax", docs/REVERSING.md "Black market"): a faction whose published Spice need
(`rules/trade.py` map `tneed`, the conservative gap to the tax) the Spice markets cannot close buys the Spice of a
`SmugglerBlackMarket` world event with Solari.

**Engine path** (code evidence, `AIController.checkWorldEvents` f@8253): the event's action `Buy some Spice` has action type 0 (data
`structure` SmugglerBlackMarket `props.worldEvent.actions[0]`: cost 300 Solari, reward 150 Spice, `requireZoneOrNeighborOwner`, empty
`aiWeights`). Vanilla runs a type-0 action with no army: `we.worldEvent.startOrContinueAction(owner, action.type, null)` (`WorldEventComponent`
f@9370: `implStartOrContinueAction` picks the first action of that type that `checkStartActionByIndex` passes; the checks are unlocked, no
investigation running, the reward fits, no cooldown, the zone or a neighbour is ours (attribute 915 lifts it), `hasResources(cost)`; its
`Do` closure pays the cost and the reward at once). Vanilla never reaches it for this event: `HScoring.worldEvents` scores from `aiWeights`
and the list is empty. The Discovery gate (`rules/disc.py`) is not on this path: no army, no `addOrder`.

**Rule** (`aimod_bmarket(mil, dt)`, chain entry, every BM_T s): the tax record of the trade tick (`tneed`: amt the conservative gap, t its
time) exists, is newer than our last purchase (the gap is re-read after the Spice arrived), and the markets that pass the engine's own check
(`canStartOrContinueAction`: zone or neighbour owned, Solari in stock, not on cooldown) are enough to close it (ceil(amt / Spice per buy)),
and the Solari carry (`solcarry.solari_carry`: net a day + stock / NEED_DAYS, as `uhqgate.py`) still covers the whole price spread over
NEED_DAYS and the stock covers the price. Then one market is bought (`startOrContinueAction`); the trade tick publishes the smaller
gap and the next pass buys the next. A gap the markets reachable cannot close buys nothing: a missed tax takes the whole stock, so a
part-purchase is Solari for nothing. Row `bmkt` (docs/LOG-CONTRACT.md). Fails safe: nothing on error."""
from rules.common import *  # noqa: F401,F403
from rules.game_data import game_rows
from rules.need import NEED_DAYS
from rules.pairs import _reasons
from rules.solcarry import solari_carry
from rules.uhq import _is_kind
from rules.bkstate import T_NEED

KIND = 'SmugglerBlackMarket'
BUY = 0            # the world event action type of "Buy some Spice" (data `structure` worldEvent.actions[].type: 0 = a priced instant action)
BM_T = 10          # s between passes (the trade tick's own period is of that order)
BM_LOG_T = 30      # s: row throttle per faction for the passes that buy nothing
BM_LAST = 'bmbuy'  # faction -> game time of our last purchase


def _offer():
    """(Spice per buy, Solari per buy) of the market's priced action, read from the data."""
    row = next(r for r in game_rows('structure') if r['id'] == KIND)
    act = next(a for a in row['props']['worldEvent']['actions'] if a['type'] == BUY)
    spice = [x for x in act['reward']['res'] if x['res'] == 'Spice']
    cost = [x for x in act['props']['cost'] if x['res'] == 'Solari']
    if len(spice) != 1 or len(cost) != 1 or len(act['reward']['res']) != 1 or len(act['props']['cost']) != 1:
        raise ValueError(f'{KIND} action {BUY}: expected one Spice reward and one Solari cost')
    return float(spice[0]['maxQty']), float(cost[0]['qty'])


def build_black_market(cx, helpers, new_ids):
    """aimod_bmarket(mil, dt): see module doc."""
    spice_q, sol_q = _offer()
    succ = _reasons(cx).index('Success')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = b.field(st, 'time')
    _tick(fb, b, cx, t, BM_T, 'end')
    zero, one = b.const('f64', 0), b.const('f64', 1)
    rec = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, T_NEED), fb.dyn(fac))
    fb.op('JNull', reg=rec, offset='end')
    amt, rt, last = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('SafeCast', dst=amt, src=fb.get(rec, 'amt'))
    fb.op('SafeCast', dst=rt, src=fb.get(rec, 't'))
    fb.op('JSLte', a=amt, b=zero, offset='end')
    # the record must be newer than our last purchase: the gap is read again after the Spice arrived
    lm = _global_map(fb, b, cx, BM_LAST)
    lv = b.call('haxe.ds.ObjectMap.get', lm, fb.dyn(fac))
    fb.op('Mov', dst=last, src=b.const('f64', -1))
    fb.op('JNull', reg=lv, offset='nolast')
    fb.op('SafeCast', dst=last, src=lv)
    fb.label('nolast')
    fb.op('JSLte', a=rt, b=last, offset='end')
    # markets the engine lets us buy from now
    need, qi = fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    fb.op('SDiv', dst=need, a=amt, b=b.const('f64', spice_q))
    fb.op('Mov', dst=qi, src=b.to_int(need))
    nf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=nf, src=qi)
    fb.op('JSGte', a=nf, b=need, offset='ceil')
    fb.op('Add', dst=nf, a=nf, b=one)
    fb.label('ceil')
    arr = b.cast(fb.get(b.field(st, 'worldEventManager'), 'worldEvents', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset='end')
    alen = b.field(arr, 'length')
    kind = fb.dyn(fb.string(KIND))
    inv = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=inv)
    n, i = fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=zero)
    fb.op('Int', dst=i, ptr=b.code.add_i32(0).value)
    pick = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=pick)
    head = _uid('bml')
    b.loop_head(head)
    fb.op('JSGte', a=i, b=alen, offset='scanned')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=head)
    _is_kind(fb, b, s, kind, head)
    comp = b.field(s, 'worldEvent')
    fb.op('JNull', reg=comp, offset=head)
    fb.op('JFalse', cond=b.call('ent.comp.WorldEventComponent.canStartOrContinueAction', comp, fac, b.const('i32', BUY), inv), offset=head)
    fb.op('Add', dst=n, a=n, b=one)
    fb.op('JNotNull', reg=pick, offset=head)
    fb.op('Mov', dst=pick, src=s)
    fb.op('JAlways', offset=head)
    fb.label('scanned')
    fb.op('JSLte', a=n, b=zero, offset='end')  # no market within reach: nothing to say
    act = fb.reg(cx.t('String'))
    rs = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rs, src=b.const('i32', -1))
    fb.op('Mov', dst=act, src=fb.string('short'))
    fb.op('JSLt', a=n, b=nf, offset='row')  # the markets in reach cannot close the gap: no part-purchase
    net, sol, _ = solari_carry(fb, b, cx, fac)
    price = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=price, a=nf, b=b.const('f64', sol_q))
    after = fb.reg(cx.t('f64'))
    # Emergency Imperial Spice Tax rescue overrides DeployMainBase (3000 Solari), ASN, and non-emergency holds:
    # check raw stock and unreserved carry `net + (sol - price) / NEED_DAYS >= 0`.
    fb.op('Sub', dst=after, a=sol, b=price)
    fb.op('SDiv', dst=after, a=after, b=b.const('f64', NEED_DAYS))
    fb.op('Add', dst=after, a=after, b=net)
    fb.op('Mov', dst=act, src=fb.string('poor'))
    fb.op('JSLt', a=after, b=zero, offset='row')  # the carry cannot pay it
    fb.op('JSLt', a=sol, b=price, offset='row')   # the stock cannot pay the whole purchase
    ret = b.call('ent.comp.WorldEventComponent.startOrContinueAction', b.field(pick, 'worldEvent'), fac, b.const('i32', BUY), inv)
    fb.op('EnumIndex', dst=rs, value=ret)
    fb.op('Mov', dst=act, src=fb.string('fail'))
    fb.op('JNotEq', a=rs, b=b.const('i32', succ), offset='row')
    fb.op('Mov', dst=act, src=fb.string('buy'))
    b.call('haxe.ds.ObjectMap.set', lm, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset='log')
    fb.label('row')
    _throttle(fb, b, cx, 'bmlog', fac, BM_LOG_T, 'end')
    fb.label('log')
    _log_ev(fb, b, cx, helpers, 'bmkt', [('f', fb.get(fac, 'kind')), ('act', act), ('amt', amt), ('mk', n), ('need', nf),
                                         ('sol', b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))), ('rs', rs)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    return w
