"""A truce bought for a trade partner: a faction whose Spice tax has no partner behind it proposes a Non-aggression Pact to the
Spice-rich faction it is at war with (AI-POLICY "Trade pact"; GENERAL "Conflict / Truce").

Conflict is the default between factions (GENERAL), and the trade rule (rules/trade.py `aimod_ttick`) skips every faction at war
with us and the leader our victory response targets. A faction that nobody makes peace with therefore has no partner and its tax
has no safety net: killplan 20261218-125938 Fremen (no Landsraad seat, so no Standing pact, rules/standpact.py; no plan level, so
no coalition truce, rules/bkill.py) was at war with Harkonnen, Smugglers and the leader Atreides until the first coalition pact at
g6101; its tax need opened at g5980 (22 s before the due date), `tdec` act none why nopartner, and the tax was missed by 44
(`taxat` stk 591, cost 635) while Harkonnen / Atreides / Smugglers stood 122 / 109 / 159 above their own. The trade offer
followed the pact (`tsend` g6240), 260 s too late. The statuses are in the `dstat` rows (Fremen War -> Peace with Harkonnen
g6101.0, Smugglers g6111.1; no row before).

`aimod_tpact(mil, dt)` is a PROPOSER (rules/pairs.py: `aimod_pdec` decides, prices and sends; kind PK_TRADE, after the coalition,
break and force acts, before the Standing pact). Every TP_T s, for an AI of ours within TP_LEAD s of its tax whose Spice at the
tax is short of the stored-Spice buffer (`cost` x TP_BUF against the stock and TR_HARVEST of the harvest to come: the trade rule's
conservative case, with the buffer vanilla itself keeps), it adds up what the partners it can already trade with can spare (the
rivals not at war with it and not the leader: their Spice above their own tax x TR_SHARE, what `aimod_ttick` reads). When that
pool covers the shortfall nothing is proposed. Otherwise it picks, among the at-war factions, the one with the most Spice above
its own tax that is none of: the leader our victory response targets (`aimod_pstance` 1: never a truce), a faction we hold a
siege on (`psh`) or that besieges our structure (`pbs`), one we hold a war decision on (`pactkeep.war_intent`: dmz, guard,
base-kill proposals and their wake records: the campaign), one our own offer waits on (`pto`); and not while a rally of ours
stands (`rly`). A coalition member (stance 2) is allowed: a pact with it is the coalition's own truce and ends no war on the
leader. It proposes only when the pick's share plus the pool covers the shortfall and its price fits above the council
Influence reserve. The dispatcher adds the reserve to the engine's price again before it sends (`pdec` act wait why `quote`),
and the pair's wake record (PeaceGracePeriod: a pact is not proposable within 10 days of the conflict start) keeps it from
retrying. Not built here: trade at war (the engine's `checkStartTrade` has no war test, REVERSING "Send refusals"; whether an
AI accepts a Spice offer while at war is untested, so `aimod_ttick` keeps its war skip). Fails safe: in a trap."""
from rules.common import *  # noqa: F401,F403
from rules.ballotviews import _faction_list
from rules.councilobj import inf_reserve
from rules.pairs import _pair_map, _pact_quote, propose, PK_TRADE, ST_LEADER
from rules.pactkeep import war_intent
from rules.taxreading import emit_tax_reading
from rules.vgate import vanilla_gate


def build_trade_pact(cx, helpers, stance):
    """aimod_tpact(mil, dt): the trade pact proposer (module doc). Fails safe: in a trap."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    f64, i32 = cx.t('f64'), cx.t('i32')
    zero = b.const('f64', 0)
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=b.field(fac, 'aiController'), offset='end')  # a human trades by hand
    vanilla_gate(fb, b, fac, 'end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    t = fb.reg(f64)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _tick(fb, b, cx, t, TP_T, 'end')
    # a rally of ours: the at-war power around our structure is who we fight
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(fac)), offset='end')
    # the shortfall: the tax x the stored-Spice buffer against the stock and the conservative harvest to the due date
    cost, rem, _late, stock, prod = emit_tax_reading(fb, b, cx, fac, 'end')
    fb.op('JSGt', a=rem, b=b.const('f64', TP_LEAD), offset='end')
    gap = fb.reg(f64)
    fb.op('Mul', dst=gap, a=cost, b=b.const('f64', TP_BUF))
    fb.op('Sub', dst=gap, a=gap, b=stock)
    short = fb.reg(f64)
    fb.op('Mul', dst=short, a=prod, b=rem)
    fb.op('Mul', dst=short, a=short, b=b.const('f64', TR_HARVEST))
    fb.op('Sub', dst=gap, a=gap, b=short)
    fb.op('JSLte', a=gap, b=zero, offset='end')  # the stock and the harvest cover the tax and its buffer
    inf, rs, q = (fb.reg(f64) for _ in range(3))
    fb.op('Mov', dst=inf, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    inf_reserve(fb, b, cx, fac, rs)
    tm = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm, offset='end')
    facs, nf = _faction_list(fb, b, st, 'end')
    psh, pbs, pto = (_pair_map(fb, b, cx, n, fac) for n in ('psh', 'pbs', 'pto'))
    bx = fb.reg(cx.t('ent.Faction'))
    x = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=bx)
    pool, bsp, sx = (fb.reg(f64) for _ in range(3))
    fb.op('Mov', dst=pool, src=zero)
    fb.op('Mov', dst=bsp, src=zero)
    i, stc = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('tpl')
    fb.op('JSGte', a=i, b=nf, offset='tpd')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='tpl')
    fb.op('JEq', a=x, b=fac, offset='tpl')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='tpl')  # eliminated
    fb.op('Call2', dst=stc, fun=stance, arg0=fac, arg1=x)  # also rewrites the siege record `psh`
    fb.op('JEq', a=stc, b=b.const('i32', ST_LEADER), offset='tpl')  # never a truce with the leader, never its Spice
    fb.op('Sub', dst=sx, a=b.call('ent.Faction.getResource', x, b.const('i32', 0)), b=b.call('ent.Faction.getCurrentContractCost', x))
    fb.op('JSLte', a=sx, b=zero, offset='tpl')  # nothing above its own tax
    fb.op('Mul', dst=sx, a=sx, b=b.const('f64', TR_SHARE))
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset='tpw')
    fb.op('Add', dst=pool, a=pool, b=sx)  # a partner the trade rule can already ask
    fb.op('JAlways', offset='tpl')
    fb.label('tpw')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', psh, fb.dyn(x)), offset='tpl')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', pbs, fb.dyn(x)), offset='tpl')
    war_intent(fb, b, cx, fac, x, 'tpwi', t)
    fb.op('JAlways', offset='tpl')
    fb.label('tpwi')
    _age(fb, b, cx, pto, x, t, 'tpto', dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', PD_HOLD), offset='tpl')  # our own offer still waits for its answer
    fb.label('tpto')
    fb.op('JSLte', a=sx, b=bsp, offset='tpl')  # the Spice-richest
    fb.op('Sub', dst=q, a=inf, b=_pact_quote(fb, b, cx, tm, fac, x, False))
    fb.op('JSLt', a=q, b=rs, offset='tpl')  # the price does not fit above the council reserve
    fb.op('Mov', dst=bx, src=x)
    fb.op('Mov', dst=bsp, src=sx)
    fb.op('JAlways', offset='tpl')
    fb.label('tpd')
    fb.op('JNull', reg=bx, offset='end')
    fb.op('Add', dst=q, a=pool, b=bsp)
    fb.op('JSLt', a=q, b=gap, offset='end')  # all of them together cannot cover it: the Influence buys nothing
    fb.op('JSGte', a=pool, b=gap, offset='end')  # the partners we can already ask cover it
    propose(fb, b, cx, fac, bx, PK_TRADE, t)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
