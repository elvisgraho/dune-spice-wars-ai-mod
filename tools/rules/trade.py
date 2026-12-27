"""Autonomous trade (docs/AUTONOMOUS-DIPLOMACY.md section 2, docs/AI-POLICY.md "Trade"): a faction short of Spice before its
tax finds the gap, buys what it needs and checks it paid. No sidecar, goal file or provider is read.

**Need** (`aimod_tgap(fac, dSpice, harvest) -> gap`): stock + dSpice + harvest x (Spice per day / DAY x seconds to the tax)
against `Faction.getCurrentContractCost` (the cost vanilla's own guard reads); gap > 0 is a shortfall. Confirmed inflows are
the stock itself (an offer not yet accepted adds nothing, and the sender's escrow has already left the stock, so it is never
subtracted again). The conservative case takes TR_HARVEST of the harvest, the credible case all of it. The tick publishes
the conservative gap as a small expiring record (map `tneed`: amt, dl, cq, own, t; dead after TR_TTL) while the tax is within
TR_WINDOW. A gap only the conservative case shows waits for TR_LATE (the no-deal plan: the harvest may close it).

**Offer** (`aimod_ttick`, chain entry): every living faction is a candidate except itself, an at-war faction a siege or a war decision of ours holds (the engine trades at war: REVERSING "Trade at war"), the leader our
victory response targets (stance), a pair with an open offer of the pair dispatcher (`pto`), our own offer within TR_RETRY, a
pair the engine refuses (`checkStartTrade`) and a partner whose Spice above its own tax cannot cover the ask. The partner's
Spice and tax are what the trade window shows (a public fact); no other mod AI's maps are read. Acceptance is estimated apart
from value: the prior is vanilla's weight rule (the draft is checked with the engine's `recalcWeights`), divided by 1 + the
refusals this pair gave us (`trf`; since the goods pass: the pair's own history over an AI / human prior, `_accept`). The partner with the largest acceptance-weighted surplus wins. We give the resource with
the lowest opportunity cost: the largest stock over its keep (TR_KEEP_*), above the council Influence reserve for Influence,
sized to the ask by the vanilla unit weights x a premium learned from the engine's own weights (`tpm`). The concession is
bounded by TR_PEN_W (what a missed tax costs). A partner that cannot cover the credible gap alone is asked for its share when all partners together can; an offer that settled at the send frees its pair at once (no TR_RETRY wait), so the next tick asks for the rest. Nothing is sent when no partner or give fits (`tdec` why).

**Executor** (`aimod_texec(fac, x, give, gq, ask, aq, treaty, wmin, askIdx, give2, gq2) -> code`; a treaty-only offer has no give and ask): the one path to the engine
(`checkStartTrade`, `startTrade`, `addResource`, `addTreaty`, `sendTrade`); the tick and any later caller (adviser exact
request) send through it. Per faction one attempt at a time (`tbusy`, marked before the engine call: a reply can arrive inside
the send). Rejects a duplicate, a non-finite or non-positive quantity, a resource the engine does not list as tradable for
that direction, a treaty the sender has not unlocked, and an unsent draft of someone else (time 0 with items); builds only
then; counts the items per side after construction (`HTrade.getItemCount`, the engine-expanded terms: addTreaty mirrors and may
add ImproveRelations; Trading_MaxConcurrentItems); checks the weights (wmin > 0); resets only the draft it just started when the
send is not made; reads whether the offer settled at the send (a pending one is followed by the tick). Code: >= 0 the EReason
index (Success sent), -1 bad arguments, -2 busy, -3 foreign draft, -4 no draft, -5 item count, -6 weights, -7 not tradable,
-8 treaty not unlocked. Row `tsend` for every attempt past the argument check.

**Incoming** (`aimod_tin`, wraps `tradeRequestReceived` between the peace gate and vanilla): a mod faction reads the exact
bundle with roles reversed: the Spice we would pay and receive against the same gap (`aimod_tgap`), the Influence we would pay
against the council reserve. A deal that deepens a shortfall within TR_IN_WIN of the tax, or takes Influence below the reserve,
is refused through the engine (`refuseTrade`); anything else, any treaty bundle (peace.py's) and every vanilla faction go to the
vanilla judgement unchanged. Row `tin` on a refusal.

**Verification**: the contract's pay history grows by one entry per tax; the tick writes `tpay` (ok, entries) when it does.

The goods pass (needs other than the tax, the Spice sale, agreements), the adviser request and the retirement of vanilla's initiation are in rules/tradegoods.py.

Rows (docs/LOG-CONTRACT.md): `tneed` `tcand` `tdec` `tsend` `tsettle` `tpay` `tin` `tlink`. Fails safe: each section in a trap."""
from rules.common import *  # noqa: F401,F403
from rules.game_data import game_rows
from rules.vgate import vanilla_gate, gate_site
from rules.army import _one_site
from rules.taxprobe import tax_pre_row, spice_step_row
from rules.taxreading import emit_tax_reading
from rules.annexstamp import auth_bound
from rules.pairs import _pair_map, _reasons, _skip_trade_draft, invalid_reason, ST_LEADER
from rules.councilobj import inf_reserve
from rules import reserve
from rules.pactkeep import war_intent
from rules.bkstate import (DAY, FOOT_ANNEX, T_NEED, T_REM, T_COST, T_STOCK, T_PROD, T_BUSY, T_OT, T_SETTLE, T_BASE, T_PEER, T_ASK, T_ROW, KIT_KEEP,
                           T_WRATIO, T_PREM, T_TRIES, T_TAXKEY, T_ATT, T_REFUSED, T_LOGGED, T_DKEY, T_CAND, T_PAYN, T_SETTLED,
                           T_CTR, T_CTRO, T_FIN, T_ANS, T_ANSF, V_TGT, denial_need, plan_did)
from rules.tradepledge import (emit_texec_after_send, emit_texec_before_send, emit_trade_preapprove,
                               emit_trade_resv_by_idx, emit_trade_resv_incoming)

NONE = -1000000000  # tgap's answer when there is no tax to project
C_BAD, C_BUSY, C_DRAFT, C_NODRAFT, C_ITEMS, C_WEIGHT, C_TRADABLE, C_UNLOCK = -1, -2, -3, -4, -5, -6, -7, -8
TR_IN_AGR_AUP = 4.0  # min net Authority/day to accept non-leader Trade/Political Agreement while auth_bound
GIVES = ('Solari', 'Plascrete', 'Intel', 'Influence')
KEEPS = {'Solari': TR_KEEP_SOLARI, 'Plascrete': TR_KEEP_PLASCRETE, 'Intel': TR_KEEP_INTEL, 'Influence': TR_KEEP_INFLUENCE}


def _max_items():
    return int(next(r['value'] for r in game_rows('constant') if r['id'] == 'Trading_MaxConcurrentItems'))


def _f(fb, cx):
    return fb.reg(cx.t('f64'))


def _i(fb, cx):
    return fb.reg(cx.t('i32'))


def _nul(fb, t):
    r = fb.reg(t)
    fb.op('Null', dst=r)
    return r


def _mset(fb, b, m, key, val):
    b.call('haxe.ds.ObjectMap.set', m, fb.dyn(key), fb.dyn(val))


def kit_extra(fb, b, cx, fac, dst):
    """dst (f64) = the Intel keep a give adds to KEEPS['Intel']: the kit preparer's Defense Breaches quote (map KIT_KEEP, posted
    by opsbrain/buying.py while its kit reserve stands) above the plain keep, else 0. Intel under the quote is the base kill's."""
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    u = _uid('kxe')
    q = _map_val(fb, b, cx, _global_map(fb, b, cx, KIT_KEEP), fac, u)
    fb.op('Sub', dst=dst, a=q, b=b.const('f64', KEEPS['Intel']))
    fb.op('JSGt', a=dst, b=b.const('f64', 0), offset=u)
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    fb.label(u)


def _ceil_unit(fb, b, cx, x, dst):
    """dst (f64) = ceil(x / TR_UNIT) x TR_UNIT for x > 0."""
    q = _f(fb, cx)
    fb.op('SDiv', dst=q, a=x, b=b.const('f64', TR_UNIT))
    fb.op('Add', dst=q, a=q, b=_ratio(fb, b, 0.999))
    fb.op('ToSFloat', dst=dst, src=b.to_int(q))
    fb.op('Mul', dst=dst, a=dst, b=b.const('f64', TR_UNIT))


def _bump(fb, b, cx, m, key, amt):
    """map `m`[key] (f64, 0 when absent) += amt."""
    v, u = _f(fb, cx), _uid('bmp')
    fb.op('Mov', dst=v, src=b.const('f64', 0))
    _map_val(fb, b, cx, m, key, u, dst=v)
    fb.label(u)
    fb.op('Add', dst=v, a=v, b=b.const('f64', amt))
    _mset(fb, b, m, key, v)


def _accept(fb, b, cx, fac, x, dst):
    """dst (f64) = the acceptance estimate of an offer of `fac` to `x`, apart from its value: (accepted + prior x N) / (accepted
    + refused + N) over this pair's own history (maps tsc / trf). The prior: a vanilla or mod AI accepts an offer that pays at
    least what it takes (REVERSING incoming acceptance), a human 1 in 2. Refusals count in full for an immediate answer and half
    for a pending one (an expired request is weak evidence); a local validation failure counts for nothing."""
    s_, r_, p0, u1, u2, u3 = _f(fb, cx), _f(fb, cx), _f(fb, cx), _uid('acs'), _uid('acr'), _uid('acp')
    fb.op('Mov', dst=s_, src=b.const('f64', 0))
    fb.op('Mov', dst=r_, src=b.const('f64', 0))
    _map_val(fb, b, cx, _pair_map(fb, b, cx, T_SETTLED, fac), x, u1, dst=s_)
    fb.label(u1)
    _map_val(fb, b, cx, _pair_map(fb, b, cx, T_REFUSED, fac), x, u2, dst=r_)
    fb.label(u2)
    fb.op('Mov', dst=p0, src=b.const('f64', 0.5))
    fb.op('JFalse', cond=b.field(x, 'isAI'), offset=u3)
    fb.op('Mov', dst=p0, src=b.const('f64', 1))
    fb.label(u3)
    n = b.const('f64', TR_ACC_N)
    fb.op('Mul', dst=p0, a=p0, b=n)
    fb.op('Add', dst=p0, a=p0, b=s_)
    fb.op('Add', dst=r_, a=r_, b=s_)
    fb.op('Add', dst=r_, a=r_, b=n)
    fb.op('SDiv', dst=dst, a=p0, b=r_)


def _ctr_store(fb, b, cx, fac, sender, trade, t):
    """A refused incoming offer: the sender becomes a counter-proposal candidate (maps tcr time, tco the refused offer's id)."""
    _mset(fb, b, _pair_map(fb, b, cx, T_CTR, fac), sender, t)
    b.call('haxe.ds.ObjectMap.set', _pair_map(fb, b, cx, T_CTRO, fac), fb.dyn(sender), fb.dyn(fb.get(trade, 'time')))


def _ctr_link(fb, b, cx, helpers, fac, x, t):
    """After our offer to `x` was sent: when we refused an offer of x within TR_CTR_TTL, log `tlink` (the refused offer's id
    `old` and ours `new`, the two ids of one negotiation) and close the candidate."""
    cm, no = _pair_map(fb, b, cx, T_CTR, fac), _uid('ctl')
    a_ = _age(fb, b, cx, cm, x, t, no)
    fb.op('JSGt', a=a_, b=b.const('f64', TR_CTR_TTL), offset=no)
    old = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, T_CTRO, fac), fb.dyn(x))
    new = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, T_OT), fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'tlink', [('f', fb.get(fac, 'kind')), ('to', fb.get(x, 'kind')), ('old', old), ('new', new), ('vd', plan_did(fb, b, cx, fac))])
    b.call('haxe.ds.ObjectMap.remove', cm, fb.dyn(x))
    fb.label(no)


def war_trade_skip(fb, b, cx, st, fac, x, psh, pbs, t, skip):
    """Jump to `skip` when `x` is at war with `fac` AND a war the campaign holds: a siege either way (maps `psh` / `pbs`) or a war
    decision of ours (`pactkeep.war_intent`: dmz, guard, base-kill proposals and their wake records). Falls through otherwise: a
    faction at war with us is a trade partner like any other (the engine trades at war, REVERSING "Trade at war")."""
    ok = _uid('wtk')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset=ok)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', psh, fb.dyn(x)), offset=skip)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', pbs, fb.dyn(x)), offset=skip)
    war_intent(fb, b, cx, fac, x, ok, t)
    fb.op('JAlways', offset=skip)
    fb.label(ok)


def build_trade_gap(cx):
    """aimod_tgap(fac, dSpice, harvest) -> f64: tax cost - (stock + dSpice + harvest x production x time to the tax); NONE
    without a tax. The production is the NET Spice rate (`getCachedResNetProd`, what the stock really does per day), not the
    raw one (`getCachedResProd`, before consumption; choamcouncil 20261217-233212: Harkonnen's
    stock sat flat at 309-353 from g2040 to the g2251 tax while the raw rate projected ~3.8 / s). Sets maps trem / tcst / tstk / tprd for `fac` (module doc)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('f64'), cx.t('f64')], cx.t('f64'))
    b = B(fb)
    res = _f(fb, cx)
    fb.op('Mov', dst=res, src=b.const('f64', NONE))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    cost, rem, _late, stock, prod = emit_tax_reading(fb, b, cx, 0, 'end')  # rules/taxreading.py: a tax past its date is due now
    x = _f(fb, cx)
    fb.op('Mul', dst=x, a=prod, b=rem)
    fb.op('Mul', dst=x, a=x, b=2)
    fb.op('Add', dst=x, a=x, b=stock)
    fb.op('Add', dst=x, a=x, b=1)
    fb.op('Sub', dst=res, a=cost, b=x)
    for name, v in ((T_REM, rem), (T_COST, cost), (T_STOCK, stock), (T_PROD, prod)):
        _mset(fb, b, _global_map(fb, b, cx, name), 0, v)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_trade_give(cx):
    """aimod_tgive(fac, resIdx, unitWeight, keep, extraKeep, needWeight) -> f64: the units of resource resIdx (a multiple of
    TR_UNIT) worth needWeight, or -1 when stock - keep - extraKeep cannot cover them."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('i32'), cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('f64')], cx.t('f64'))
    b = B(fb)
    res = _f(fb, cx)
    fb.op('Mov', dst=res, src=b.const('f64', -1))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JSLte', a=2, b=b.const('f64', 0), offset='end')
    units, q = _f(fb, cx), _f(fb, cx)
    fb.op('SDiv', dst=q, a=5, b=2)
    _ceil_unit(fb, b, cx, q, units)
    av = _f(fb, cx)
    fb.op('Sub', dst=av, a=b.call('ent.Faction.getResource', 0, 1), b=3)
    fb.op('Sub', dst=av, a=av, b=4)
    trv = _f(fb, cx)
    emit_trade_resv_by_idx(fb, b, cx, 0, 1, trv)
    fb.op('Sub', dst=av, a=av, b=trv)
    fb.op('JSLt', a=av, b=units, offset='end')
    fb.op('Mov', dst=res, src=units)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def _listed(fb, b, cx, sender, other, name, no):
    """Jump to `no` unless resource id `name` (String register) is in Faction.getTradableResources(sender, other), the list
    implSendTrade matches every resource of that side against."""
    lp = _uid('tls')
    arr = b.call('ent.Faction.getTradableResources', sender, other)
    fb.op('JNull', reg=arr, offset=no)
    n, i = b.field(arr, 'length'), b.const('i32', 0)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=no)
    e = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lp)
    idr = fb.get(e, 'id')
    fb.op('JNull', reg=idr, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', b.call('$Std.string', idr), name), b=b.const('i32', 0), offset=lp)


def _unlocked(fb, b, cx, fac, name, no):
    """Jump to `no` unless faction `fac` has unlocked treaty `name` (Entity.hasUnlocked(ETTreaty(name)): implSendTrade's
    check on the sender)."""
    ent = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ent, src=fac)
    et = cx.code.types[cx.fn('ent.Entity.hasUnlocked').type.value].definition.args[1].value
    cons = cx.code.types[et].definition.constructs
    k = [c.name.resolve(cx.code) for c in cons].index('ETTreaty')
    if [p.value for p in cons[k].params] != [cx.t('String')]:
        raise ValueError('trade: ETTreaty takes one String')
    kind = fb.reg(et)
    fb.op('MakeEnum', dst=kind, construct=k, args=[name])
    fb.op('JFalse', cond=b.call('ent.Entity.hasUnlocked', ent, kind), offset=no)


def build_trade_exec(cx, helpers):
    """aimod_texec (module doc). Arguments: 0 fac, 1 x, 2 give id, 3 give qty, 4 ask id, 5 ask qty, 6 treaty id (null: none),
    7 minimum send / receive weight (0: unchecked), 8 the ask resource row (settlement read), 9 second give id (null: none),
    10 its qty. A resource side is both ids or neither (then a treaty is required: a treaty-only offer)."""
    names = _reasons(cx)
    succ, pend = names.index('Success'), names.index('AlreadyPendingTrade')
    sendt = cx.fn('logic.TradeManager.sendTrade')
    style_t = cx.code.types[sendt.type.value].definition.args[2].value
    normal_k = [c.name.resolve(cx.code) for c in cx.code.types[style_t].definition.constructs].index('Normal')
    mx = _max_items()
    args = [cx.t('ent.Faction'), cx.t('ent.Faction'), cx.t('String'), cx.t('f64'), cx.t('String'), cx.t('f64'),
            cx.t('String'), cx.t('f64'), cx.t('i32'), cx.t('String'), cx.t('f64')]
    fb = FB(cx, args, cx.t('i32'))
    b = B(fb)
    res = _i(fb, cx)
    fb.op('Mov', dst=res, src=b.const('i32', C_BAD))
    sw, rw, a0, dl = _f(fb, cx), _f(fb, cx), _f(fb, cx), _f(fb, cx)
    for r_ in (sw, rw, a0, dl):
        fb.op('Mov', dst=r_, src=b.const('f64', 0))
    stl = fb.reg(cx.t('String'))
    fb.op('Mov', dst=stl, src=fb.string('-'))
    otd = _nul(fb, cx.t('dyn'))
    xo = fb.reg(cx.t('ent.Object'))
    zero = b.const('f64', 0)
    t = _f(fb, cx)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JEq', a=0, b=1, offset='end')
    fb.op('JNull', reg=2, offset='nr0')  # a resource side is both ids or neither; neither needs a treaty
    fb.op('JNull', reg=4, offset='end')
    for q in (3, 5):  # NaN is not equal to itself; infinity and absurd sizes are cut by the ceiling
        fb.op('JNotEq', a=q, b=q, offset='end')
        fb.op('JSLte', a=q, b=zero, offset='end')
        fb.op('JSGt', a=q, b=b.const('f64', 1000000000), offset='end')
    fb.op('JEq', a=b.call('String.__compare', 2, 4), b=b.const('i32', 0), offset='end')
    fb.op('JNull', reg=9, offset='argok')  # the second give: a third resource, valid like the first
    fb.op('JNotEq', a=10, b=10, offset='end')
    fb.op('JSLte', a=10, b=zero, offset='end')
    fb.op('JSGt', a=10, b=b.const('f64', 1000000000), offset='end')
    fb.op('JEq', a=b.call('String.__compare', 9, 2), b=b.const('i32', 0), offset='end')
    fb.op('JEq', a=b.call('String.__compare', 9, 4), b=b.const('i32', 0), offset='end')
    fb.op('JAlways', offset='argok')
    fb.label('nr0')
    fb.op('JNotNull', reg=4, offset='end')
    fb.op('JNotNull', reg=9, offset='end')
    fb.op('JNull', reg=6, offset='end')
    fb.label('argok')
    tm = b.field(0, 'tradeManager')
    fb.op('JNull', reg=tm, offset='end')
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    busy = _global_map(fb, b, cx, T_BUSY)
    ag = _age(fb, b, cx, busy, 0, t, 'free')
    fb.op('JSGte', a=ag, b=b.const('f64', TR_BUSY), offset='free')
    fb.op('Mov', dst=res, src=b.const('i32', C_BUSY))
    fb.op('JAlways', offset='end')
    fb.label('free')
    _mset(fb, b, busy, 0, t)  # marked BEFORE the first engine call that changes anything
    fb.op('Mov', dst=res, src=b.const('i32', C_TRADABLE))
    fb.op('JNull', reg=2, offset='tlst')
    _listed(fb, b, cx, 0, 1, 2, 'fin')
    _listed(fb, b, cx, 1, 0, 4, 'fin')
    fb.op('JNull', reg=9, offset='tlst')
    _listed(fb, b, cx, 0, 1, 9, 'fin')
    fb.label('tlst')
    fb.op('Mov', dst=res, src=b.const('i32', C_UNLOCK))
    fb.op('JNull', reg=6, offset='tok')
    _unlocked(fb, b, cx, 0, 6, 'fin')
    fb.label('tok')
    fb.op('Mov', dst=xo, src=1)
    ri = _i(fb, cx)
    fb.op('EnumIndex', dst=ri, value=b.call('logic.TradeManager.checkStartTrade', tm, xo))
    fb.op('JEq', a=ri, b=b.const('i32', succ), offset='cok')
    fb.op('Mov', dst=res, src=ri)
    fb.op('JAlways', offset='fin')
    fb.label('cok')
    # a draft of someone else: unsent (time 0 / null) with items. A sent one keeps its time; an empty one is free.
    fb.op('Mov', dst=res, src=b.const('i32', C_DRAFT))
    _skip_trade_draft(fb, b, cx, tm, 'fin')
    fb.op('Mov', dst=a0, src=b.call('ent.Faction.getResource', 0, 8))
    b.call('logic.TradeManager.startTrade', tm, xo)
    trade = b.field(tm, 'activeTrade')
    fb.op('Mov', dst=res, src=b.const('i32', C_NODRAFT))
    fb.op('JNull', reg=trade, offset='fin')
    # from here the draft is ours: every unsent exit resets it ('rst')
    fb.op('JNull', reg=2, offset='rdone')
    b.call('logic.TradeManager.addResource', tm, 2, 3, 0)
    b.call('logic.TradeManager.addResource', tm, 4, 5, 1)
    fb.op('JNull', reg=9, offset='rdone')
    b.call('logic.TradeManager.addResource', tm, 9, 10, 0)
    fb.label('rdone')
    fb.op('JNull', reg=6, offset='tdone')
    b.call('logic.TradeManager.addTreaty', tm, 6, 0)
    fb.label('tdone')
    fb.op('Mov', dst=res, src=b.const('i32', C_ITEMS))
    n1 = b.call('$HTrade.getItemCount', fb.get(trade, 'sendRes'))
    n2 = b.call('$HTrade.getItemCount', fb.get(trade, 'receiveRes'))
    for n in (n1, n2):
        fb.op('JSGt', a=n, b=b.const('i32', mx), offset='rst')
        fb.op('JSLt', a=n, b=b.const('i32', 1), offset='rst')
    b.call('logic.TradeManager.recalcWeights', tm, trade)
    swd, rwd = fb.get(trade, 'sendRes', 'weight'), fb.get(trade, 'receiveRes', 'weight')
    fb.op('JNull', reg=swd, offset='rst')
    fb.op('JNull', reg=rwd, offset='rst')
    fb.op('SafeCast', dst=sw, src=swd)
    fb.op('SafeCast', dst=rw, src=rwd)
    fb.op('JSLte', a=sw, b=zero, offset='wdone')
    wr = _f(fb, cx)
    fb.op('SDiv', dst=wr, a=rw, b=sw)
    _mset(fb, b, _global_map(fb, b, cx, T_WRATIO), 0, wr)
    fb.label('wdone')
    fb.op('Mov', dst=res, src=b.const('i32', C_WEIGHT))
    fb.op('JSLte', a=7, b=zero, offset='wok')
    need = _f(fb, cx)
    fb.op('Mul', dst=need, a=rw, b=7)
    fb.op('JSLt', a=sw, b=need, offset='rst')
    fb.label('wok')
    emit_texec_before_send(fb, b, cx, 0, 1, trade, res, 'rst')
    style = fb.reg(style_t)
    fb.op('MakeEnum', dst=style, construct=normal_k, args=[])
    fb.op('EnumIndex', dst=ri, value=b.call('logic.TradeManager.sendTrade', tm, trade, style))
    fb.op('Mov', dst=res, src=ri)
    emit_texec_after_send(fb, b, cx, 0, 1, trade, ri, succ, 'delsent')
    fb.op('JNotEq', a=ri, b=b.const('i32', succ), offset='rst')
    fb.op('Mov', dst=otd, src=fb.get(trade, 'time'))
    _mset(fb, b, _global_map(fb, b, cx, T_OT), 0, otd)
    # settlement at the send: a reply can arrive inside it (a mod or vanilla AI answers at once), a human's waits
    fb.op('EnumIndex', dst=ri, value=b.call('logic.TradeManager.checkStartTrade', tm, xo))
    fb.op('JEq', a=ri, b=b.const('i32', pend), offset='spend')
    fb.op('JNotNull', reg=4, offset='tres')
    fb.op('Mov', dst=stl, src=fb.string('treaty'))  # a treaty-only offer: no stock to read; the engine's answer is the row's `r`
    fb.op('JAlways', offset='sdone')
    fb.label('tres')
    fb.op('Sub', dst=dl, a=b.call('ent.Faction.getResource', 0, 8), b=a0)  # the ask stock gained
    thr = _f(fb, cx)
    fb.op('Mul', dst=thr, a=5, b=_ratio(fb, b, 0.9))
    fb.op('JSGte', a=dl, b=thr, offset='sset')
    fb.op('Mov', dst=stl, src=fb.string('refused'))
    ref = _pair_map(fb, b, cx, T_REFUSED, 0)
    cnt = _f(fb, cx)
    fb.op('Mov', dst=cnt, src=b.const('f64', 0))
    _map_val(fb, b, cx, ref, 1, 'rnew', dst=cnt)
    fb.label('rnew')
    fb.op('Add', dst=cnt, a=cnt, b=b.const('f64', 1))
    _mset(fb, b, ref, 1, cnt)
    fb.op('JAlways', offset='sdone')
    fb.label('sset')
    _bump(fb, b, cx, _pair_map(fb, b, cx, T_SETTLED, 0), 1, 1.0)
    fb.op('Mov', dst=stl, src=fb.string('settled'))
    fb.op('JAlways', offset='sdone')
    fb.label('spend')
    fb.op('JNull', reg=4, offset='sdone')
    fb.op('Mov', dst=stl, src=fb.string('pending'))
    for name in (T_ANS, T_ANSF):  # an answer of an earlier offer is not this one's
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, name), fb.dyn(0))
    _mset(fb, b, _global_map(fb, b, cx, T_BASE), 0, a0)
    _mset(fb, b, _global_map(fb, b, cx, T_PEER), 0, 1)
    _mset(fb, b, _global_map(fb, b, cx, T_ASK), 0, 5)
    _mset(fb, b, _global_map(fb, b, cx, T_ROW), 0, 8)
    fb.label('sdone')
    _mset(fb, b, _global_map(fb, b, cx, T_SETTLE), 0, stl)
    fb.op('JAlways', offset='fin')
    fb.label('delsent')
    fb.op('Mov', dst=otd, src=fb.get(trade, 'time'))
    fb.op('JAlways', offset='fin')
    fb.label('rst')  # an unsent exit with our draft: reset it (the engine's own, emptied; never another's)
    b.call('logic.TradeManager.resetTrade', tm, trade)
    fb.label('fin')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, T_BUSY), fb.dyn(0))
    fb.label('end')
    fb.end_try(guard)
    g2 = fb.try_()
    fb.op('JEq', a=res, b=b.const('i32', C_BAD), offset='lend')
    fb.op('JNull', reg=0, offset='lend')
    _log_ev(fb, b, cx, helpers, 'tsend', [('f', fb.get(0, 'kind')), ('to', fb.get(1, 'kind')), ('r', res), ('gv', 2), ('gq', 3),
                                          ('aq', 5), ('ot', otd), ('sw', sw), ('rw', rw), ('stl', stl),
                                          ('vd', plan_did(fb, b, cx, 0))])
    fb.label('lend')
    fb.end_try(g2)
    fb.op('Ret', ret=res)
    return fb.build()


def _sum_res(fb, b, cx, lst, name, dst):
    """dst (f64) += the qty of every entry of the trade list `lst` (ArrayObj register, may be null) whose res is `name`."""
    lp, done = _uid('tsl'), _uid('tsd')
    fb.op('JNull', reg=lst, offset=done)
    n, i = b.field(lst, 'length'), b.const('i32', 0)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=done)
    e = b.call('hl.types.ArrayObj.getDyn', lst, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lp)
    r = fb.get(e, 'res')
    q = fb.get(e, 'qty')
    fb.op('JNull', reg=r, offset=lp)
    fb.op('JNull', reg=q, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(r, 'String'), fb.dyn(fb.string(name))), b=b.const('i32', 0), offset=lp)
    qf = _f(fb, cx)
    fb.op('SafeCast', dst=qf, src=q)
    fb.op('Add', dst=dst, a=dst, b=qf)
    fb.op('JAlways', offset=lp)
    fb.label(done)


def _has_attr(fb, b, cx, ent, attr, dst):
    """dst (bool register) = Entity.hasAttribute(attr) on `ent`."""
    ha = cx.fn('ent.Object.hasAttribute')
    hat = [a.value for a in cx.code.types[ha.type.value].definition.args]
    n2, n3, fo = fb.reg(hat[2]), fb.reg(hat[3]), fb.reg(hat[0])
    fb.op('Null', dst=n2)
    fb.op('Null', dst=n3)
    fb.op('Mov', dst=fo, src=ent)
    fb.op('Call4', dst=dst, fun=ha.findex.value, arg0=fo, arg1=b.const('i32', attr), arg2=n2, arg3=n3)


def atb_zero(fb, b, cx, ent, attr, zero):
    """Jump to `zero` when `ent.getAtbVal(attr)` (a multiplier product, 1 with no holder) is 0 or below."""
    gav = cx.fn('ent.Object.getAtbVal')
    gat = [a.value for a in cx.code.types[gav.type.value].definition.args]
    gobj, gref, gfac = fb.reg(gat[0]), fb.reg(gat[2]), fb.reg(gat[3])
    fb.op('Mov', dst=gobj, src=ent)
    fb.op('Null', dst=gref)
    fb.op('Null', dst=gfac)
    v = fb.reg(cx.t('f64'))
    fb.op('Call4', dst=v, fun=gav.findex.value, arg0=gobj, arg1=b.const('i32', attr), arg2=gref, arg3=gfac)
    fb.op('JSLte', a=v, b=b.const('f64', 0), offset=zero)


def upkeep_free(fb, b, cx, x, y, free):
    """Jump to `free` when faction `x` pays no `TreatyUpkeep` on a treaty with `y` (null register: any partner; only what `x` alone
    guarantees counts). The engine's rule (`DiplomacyManager.startTreaty`, f@14769, for each side f1 with partner f2): the trait is not
    applied when f2 has Treaty_OtherFaction_NoUpkeep or Treaty_BothFaction_NoUpkeep, or f1 has Treaty_BothFaction_NoUpkeep. Lady
    Jessica's passive is the only holder (data): an Atreides treaty is free of upkeep for both parties, but its 10 Authority at
    the send stays (`getTreatyCosts` reads no such attribute)."""
    atb_zero(fb, b, cx, x, ATTR_TREATY_UPKEEP_M, free)  # the Landsraad Representative charter: upkeep x 0, whoever the partner
    h = fb.reg(cx.t('bool'))
    _has_attr(fb, b, cx, x, ATTR_TREATY_BOTH_NOUPKEEP, h)
    fb.op('JTrue', cond=h, offset=free)
    if y is None:
        return
    for attr in (ATTR_TREATY_OTHER_NOUPKEEP, ATTR_TREATY_BOTH_NOUPKEEP):
        _has_attr(fb, b, cx, y, attr, h)
        fb.op('JTrue', cond=h, offset=free)


def build_trade_incoming(cx, helpers, gap, new_ids):
    """Wrapper of AIController.tradeRequestReceived for mod factions (module doc, Incoming); redirects the callers that
    exist when it is built (the peace gate's fall-through, or the engine's own call site)."""
    orig = cx.fn('logic.ai.AIController.tradeRequestReceived')
    tid = orig.findex.value
    args = [a.value for a in cx.code.types[orig.type.value].definition.args]
    ret_t = cx.code.types[orig.type.value].definition.ret.value
    fb = FB(cx, args, ret_t, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ret_t)
    invalid_reason(fb, cx, res)
    done = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=done, value=False)
    zero = b.const('f64', 0)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    vanilla_gate(fb, b, fac, 'end')
    params = b.call('$Type.enumParameters', b.field(1, 'fkind'))
    fb.op('JNull', reg=params, offset='end')
    fb.op('JSLte', a=b.call('hl.types.ArrayDyn.get_length', params), b=b.const('i32', 0), offset='end')
    trade = b.call('hl.types.ArrayDyn.getDyn', params, b.const('i32', 0))
    fb.op('JNull', reg=trade, offset='end')
    so = fb.get(trade, 'sendRes', 'object')
    fb.op('JNull', reg=so, offset='end')
    fb.op('JFalse', cond=b.call('hl.BaseType.check', _faction_class_of(fb, cx), so), offset='end')
    sender = b.cast(so, 'ent.Faction')
    fb.op('JEq', a=sender, b=fac, offset='end')
    emit_trade_preapprove(fb, b, cx, helpers, fac, sender, trade, res, done, 'end')
    k = _i(fb, cx)
    # an Agreement (Trade / Research / Political) bundle is read below against our war decision on its sender
    agr, ndy, atx = fb.reg(cx.t('bool')), _nul(fb, cx.t('dyn')), _uid('tag')
    fb.op('Bool', dst=agr, value=False)
    for side in ('sendRes', 'receiveRes'):
        ax, askip = b.call('$Std.string', fb.get(trade, side, 'treaties')), _uid('tas')
        fb.op('JNull', reg=ax, offset=askip)
        fb.op('JSLt', a=b.call('String.indexOf', ax, fb.string('Agreement'), ndy), b=b.const('i32', 0), offset=askip)
        fb.op('Bool', dst=agr, value=True)
        fb.label(askip)
    fb.op('JTrue', cond=agr, offset=atx)
    for side in ('sendRes', 'receiveRes'):  # any other treaty bundle is peace.py's and vanilla's
        tl, skip = fb.get(trade, side, 'treaties', 'length'), _uid('tit')
        fb.op('JNull', reg=tl, offset=skip)
        fb.op('SafeCast', dst=k, src=tl)
        fb.op('JSGt', a=k, b=b.const('i32', 0), offset='end')
        fb.label(skip)
    fb.label(atx)
    get_l = b.cast(fb.get(trade, 'sendRes', 'list'), 'hl.types.ArrayObj')
    pay_l = b.cast(fb.get(trade, 'receiveRes', 'list'), 'hl.types.ArrayObj')
    gs, ps, pi = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    for r_ in (gs, ps, pi):
        fb.op('Mov', dst=r_, src=zero)
    _sum_res(fb, b, cx, get_l, 'Spice', gs)
    _sum_res(fb, b, cx, pay_l, 'Spice', ps)
    _sum_res(fb, b, cx, pay_l, 'Influence', pi)
    why = fb.reg(cx.t('String'))
    fb.op('Mov', dst=why, src=fb.string('-'))
    gb, ga, d = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    h = _ratio(fb, b, TR_HARVEST)
    fb.op('Call3', dst=gb, fun=gap, arg0=fac, arg1=zero, arg2=h)
    fb.op('Sub', dst=d, a=gs, b=ps)
    fb.op('Call3', dst=ga, fun=gap, arg0=fac, arg1=d, arg2=h)
    rem = _f(fb, cx)
    fb.op('Mov', dst=rem, src=zero)
    _map_val(fb, b, cx, _global_map(fb, b, cx, T_REM), fac, 'nrem', dst=rem)
    fb.label('nrem')
    # an Agreement offered by a faction we mean to fight: the pact would end with that war (rules/pactkeep.py), so it is refused
    nag = _uid('tnag')
    fb.op('JFalse', cond=agr, offset=nag)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), fac, sender), offset='end')
    nwi = _uid('tnw')
    war_intent(fb, b, cx, fac, sender, nwi)
    fb.op('Mov', dst=why, src=fb.string('war'))
    fb.op('JAlways', offset='act')
    fb.label(nwi)
    if 'trust_ok' in helpers:
        fb.op('Mov', dst=why, src=fb.string('untrusted'))
        fb.op('Call3', dst=agr, fun=helpers['trust_ok'], arg0=fac, arg1=sender, arg2=b.const('i32', 1))
        fb.op('JFalse', cond=agr, offset='act')
    # an Agreement while Authority-bound (auth_bound): relax for non-leader Trade/Political Agreement when Authority net
    # comfortably covers upkeep (`>= TR_IN_AGR_AUP`) and no campaign foothold (`FOOT_ANNEX` / active `DENY`) waits on it
    upkeep_free(fb, b, cx, fac, sender, 'end')
    auth_bound(fb, b, cx, fac, 'end')
    ar_ref, ar_ok = _uid('tarr'), _uid('taro')
    for side in ('sendRes', 'receiveRes'):
        txs = b.call('$Std.string', fb.get(trade, side, 'treaties'))
        fb.op('JNull', reg=txs, offset=ar_ref + side[0])
        fb.op('JSGte', a=b.call('String.indexOf', txs, fb.string('TradeAgreement'), ndy), b=b.const('i32', 0), offset=ar_ok)
        fb.op('JSGte', a=b.call('String.indexOf', txs, fb.string('PoliticalAgreement'), ndy), b=b.const('i32', 0), offset=ar_ok)
        fb.label(ar_ref + side[0])
    fb.op('JAlways', offset=ar_ref)
    fb.label(ar_ok)
    st_i = _state(fb, b, cx)
    for mp_nm, key_r in ((V_TGT, fac), ('bkl', st_i)):
        lsk = _uid('tarl')
        lv_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mp_nm), fb.dyn(key_r))
        fb.op('JNull', reg=lv_, offset=lsk)
        fb.op('JEq', a=b.cast(lv_, 'ent.Faction'), b=sender, offset=ar_ref)
        fb.label(lsk)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)),
          b=b.const('f64', TR_IN_AGR_AUP), offset=ar_ref)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, FOOT_ANNEX), fb.dyn(fac)), offset=ar_ref)
    denial_need(fb, b, cx, fac, 'end')
    fb.label(ar_ref)
    fb.op('Mov', dst=why, src=fb.string('auth'))
    fb.op('JAlways', offset='act')
    fb.label(nag)
    # a deal that deepens (or opens) a shortfall within the window, by more than the slack
    fb.op('JSGt', a=rem, b=b.const('f64', TR_IN_WIN), offset='inf')  # (a tax due now reads rem 0: still owed, taxreading.py)
    fb.op('JSLte', a=ga, b=zero, offset='inf')
    lim = _f(fb, cx)
    fb.op('Add', dst=lim, a=gb, b=b.const('f64', TR_IN_EPS))
    fb.op('JSLte', a=ga, b=lim, offset='inf')
    fb.op('Mov', dst=why, src=fb.string('tax'))
    fb.op('JAlways', offset='act')
    fb.label('inf')  # Influence below the council reserve (it pays the ballot)
    # Solari / Plascrete a waiting pick holds (rules/reserve.py ledger `rvc`): a request pays only from stock - held, as our own gives do
    for hres in ('Solari', 'Plascrete'):
        nhd = _uid('thd')
        hq, hv, hs = _f(fb, cx), _f(fb, cx), _f(fb, cx)
        fb.op('Mov', dst=hq, src=zero)
        _sum_res(fb, b, cx, pay_l, hres, hq)
        fb.op('JSLte', a=hq, b=zero, offset=nhd)
        reserve.held(fb, b, cx, fac, hres, hv)
        fb.op('JSLte', a=hv, b=zero, offset=nhd)
        fb.op('Sub', dst=hs, a=b.call('ent.Faction.getResource', fac, b.const('i32', TR_RES[hres])), b=hq)
        fb.op('JSGte', a=hs, b=hv, offset=nhd)
        fb.op('Mov', dst=why, src=fb.string('held'))
        fb.op('JAlways', offset='act')
        fb.label(nhd)
    emit_trade_resv_incoming(fb, b, cx, fac, pay_l, why, 'act')
    fb.op('JSLte', a=pi, b=zero, offset='end')
    stock, rsv = _f(fb, cx), _f(fb, cx)
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    inf_reserve(fb, b, cx, fac, rsv)
    fb.op('Sub', dst=stock, a=stock, b=pi)
    fb.op('JSGte', a=stock, b=rsv, offset='end')
    fb.op('Mov', dst=why, src=fb.string('reserve'))
    fb.label('act')
    tm = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm, offset='end')
    fb.op('Bool', dst=done, value=True)  # consumed BEFORE the mutating call: a trap inside it never replays vanilla
    fb.op('Mov', dst=res, src=b.call('logic.TradeManager.refuseTrade', tm, sender))
    _ctr_store(fb, b, cx, fac, sender, trade, b.field(_state(fb, b, cx), 'time'))
    _log_ev(fb, b, cx, helpers, 'tin', [('f', fb.get(fac, 'kind')), ('from', fb.get(sender, 'kind')), ('act', 'refuse'),
                                        ('why', why), ('gb', gb), ('ga', ga), ('rem', rem), ('ps', ps), ('pi', pi),
                                        ('ot', fb.get(trade, 'time')), ('vd', plan_did(fb, b, cx, fac))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('JTrue', cond=done, offset='ret')
    fb.op('Call2', dst=res, fun=tid, arg0=0, arg1=1)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    sites = [(f, op) for f in cx.code.functions if f.findex.value != w for op in f.ops
             if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == tid]
    if not sites:
        raise ValueError('trade-incoming: no tradeRequestReceived call site to redirect')
    for _, op in sites:
        op.df['fun'].value = w
    return w


def _faction_class_of(fb, cx):
    r = fb.reg(cx.t('ent.$Faction'))
    fb.op('GetGlobal', dst=r, **{'global': cx.global_of('ent.$Faction')})
    return r


def build_trade_tick(cx, helpers, stance, gap, give, execf):
    """aimod_ttick(mil, dt): need, decision, offer, follow-up and payment check (module doc)."""
    names = _reasons(cx)
    succ, pend = names.index('Success'), names.index('AlreadyPendingTrade')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zero, one = b.const('f64', 0), b.const('f64', 1)
    t, rem, gk, gc, nd, key = (_f(fb, cx) for _ in range(6))
    ask, askf, cap, best, bsur, wsp, prem, tries = (_f(fb, cx) for _ in range(8))
    cwar, clead, chold, cref, csur = (_f(fb, cx) for _ in range(5))  # why `nopartner`: partners skipped at war / as leader / by an open or recent offer / by the engine / without Spice above their tax
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _tick(fb, b, cx, t, TR_T, 'end')
    tm = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm, offset='end')
    cm = b.call('ent.Faction.get_contractManager', fac)
    fb.op('JNull', reg=cm, offset='end')
    nulldyn = _nul(fb, cx.t('dyn'))
    # ---- the `taxpre` rows (rules/taxprobe.py): the tax's numbers 130 s and one pass before it falls due
    trem = _f(fb, cx)
    fb.op('Sub', dst=trem, a=b.call('logic.faction.Contracts.getNextContractDate', cm), b=t)
    tax_pre_row(fb, b, cx, helpers, fac, cm, trem)
    spice_step_row(fb, b, cx, helpers, fac, trem)
    # ---- paid on time: the pay history grew by one entry
    g1 = fb.try_()
    arr = fb.get(cm, 'contract', 'payHistory', 'array')
    n = fb.get(cm, 'contract', 'payHistory', 'array', 'length')
    fb.op('JNull', reg=n, offset='nopay')
    ni = _i(fb, cx)
    fb.op('SafeCast', dst=ni, src=n)
    phm = _global_map(fb, b, cx, T_PAYN)
    oi = _i(fb, cx)
    _map_val(fb, b, cx, phm, fac, 'pfirst', dst=oi)
    fb.op('JSLte', a=ni, b=oi, offset='nopay')
    s = b.call('$Std.string', arr)
    lt = b.call('String.lastIndexOf', s, fb.string('true'), nulldyn)
    lf = b.call('String.lastIndexOf', s, fb.string('false'), nulldyn)
    okv = _i(fb, cx)
    fb.op('Mov', dst=okv, src=b.const('i32', 0))
    fb.op('JSLte', a=lt, b=lf, offset='pnot')
    fb.op('Mov', dst=okv, src=b.const('i32', 1))
    fb.label('pnot')
    trs = _f(fb, cx)
    fb.op('Mov', dst=trs, src=zero)
    _map_val(fb, b, cx, _global_map(fb, b, cx, T_TRIES), fac, 'ptr', dst=trs)
    fb.label('ptr')
    _log_ev(fb, b, cx, helpers, 'tpay', [('f', fb.get(fac, 'kind')), ('ok', okv), ('n', ni), ('sent', trs), ('vd', plan_did(fb, b, cx, fac))])
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, T_TRIES), fb.dyn(fac))
    fb.label('pfirst')
    _mset(fb, b, phm, fac, ni)
    fb.label('nopay')
    fb.end_try(g1)
    # ---- an offer still waiting for its answer (a human partner): nothing new until it ends
    sm = _global_map(fb, b, cx, T_SETTLE)
    sv = b.call('haxe.ds.ObjectMap.get', sm, fb.dyn(fac))
    fb.op('JNull', reg=sv, offset='nofol')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(sv, 'String'), fb.dyn(fb.string('pending'))), b=b.const('i32', 0), offset='nofol')
    px = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, T_PEER), fb.dyn(fac)), 'ent.Faction')
    fb.op('JNull', reg=px, offset='fdrop')
    xo0 = fb.reg(cx.t('ent.Object'))
    fb.op('Mov', dst=xo0, src=px)
    fi = _i(fb, cx)
    fb.op('EnumIndex', dst=fi, value=b.call('logic.TradeManager.checkStartTrade', tm, xo0))
    fb.op('JEq', a=fi, b=b.const('i32', pend), offset='end')
    base, aq0, dlt = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    fb.op('Mov', dst=base, src=zero)
    fb.op('Mov', dst=aq0, src=zero)
    _map_val(fb, b, cx, _global_map(fb, b, cx, T_BASE), fac, 'fb0', dst=base)
    fb.label('fb0')
    _map_val(fb, b, cx, _global_map(fb, b, cx, T_ASK), fac, 'fq0', dst=aq0)
    fb.label('fq0')
    # the ask resource's row as of the send (T_ROW; the goods pass asks Intel / Solari / Plascrete, not only Spice: killplan 043714
    # read the Spice stock against an Intel base, so three accepted kit offers settled as `refused`)
    arow = _i(fb, cx)
    fb.op('Mov', dst=arow, src=b.const('i32', 0))
    _map_val(fb, b, cx, _global_map(fb, b, cx, T_ROW), fac, 'fr0', dst=arow)
    fb.label('fr0')
    fb.op('Sub', dst=dlt, a=b.call('ent.Faction.getResource', fac, arow), b=base)
    # the receiver's answer to our offer, posted by the `dans` wrapper (rules/dipobs.py build_dip_answer: T_ANS 'accepted' /
    # 'declined' + T_ANSF the receiver, keyed by the sender, cleared at the send). killplan 070433: reading the engine's own
    # `TradeAccepted` alert off the sender's AlertsManager (b821c34) gave `src` 0 on all 12 rows, accepted offers included, so the
    # answer is taken at the call that gave it. A stock delta reads whatever else spent the resource in the window (killplan
    # 052625: three accepted kit offers settled as `refused`, d 31 / -24 / -405 once the kit cast), so it only decides when no
    # answer was posted (`src` 0 in the row)
    ans = _i(fb, cx)
    fb.op('Mov', dst=ans, src=b.const('i32', 0))
    am, afm = _global_map(fb, b, cx, T_ANS), _global_map(fb, b, cx, T_ANSF)
    av = b.call('haxe.ds.ObjectMap.get', am, fb.dyn(fac))
    afv = b.call('haxe.ds.ObjectMap.get', afm, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', am, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', afm, fb.dyn(fac))
    fb.op('JNull', reg=av, offset='alend')
    fb.op('JNull', reg=afv, offset='alend')
    fb.op('JNotEq', a=b.cast(afv, 'ent.Faction'), b=px, offset='alend')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(av, 'String'), fb.dyn(fb.string('accepted'))), b=b.const('i32', 0), offset='aln1')
    fb.op('Mov', dst=ans, src=b.const('i32', 1))
    fb.op('JAlways', offset='alend')
    fb.label('aln1')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(av, 'String'), fb.dyn(fb.string('declined'))), b=b.const('i32', 0), offset='alend')
    fb.op('Mov', dst=ans, src=b.const('i32', 2))
    fb.label('alend')
    fr = fb.reg(cx.t('String'))
    fb.op('Mov', dst=fr, src=fb.string('settled'))
    fb.op('Mul', dst=aq0, a=aq0, b=_ratio(fb, b, 0.9))
    fb.op('JEq', a=ans, b=b.const('i32', 1), offset='fok')
    fb.op('JEq', a=ans, b=b.const('i32', 2), offset='fno')
    fb.op('JSGte', a=dlt, b=aq0, offset='fok')
    fb.label('fno')
    fb.op('Mov', dst=fr, src=fb.string('refused'))
    rm = _pair_map(fb, b, cx, T_REFUSED, fac)
    rc = _f(fb, cx)
    fb.op('Mov', dst=rc, src=zero)
    _map_val(fb, b, cx, rm, px, 'rc0', dst=rc)
    fb.label('rc0')
    fb.op('Add', dst=rc, a=rc, b=b.const('f64', 0.5))  # a pending offer's silence is weak evidence
    _mset(fb, b, rm, px, rc)
    fb.op('JAlways', offset='fset')
    fb.label('fok')
    _bump(fb, b, cx, _pair_map(fb, b, cx, T_SETTLED, fac), px, 1.0)
    fb.label('fset')
    _log_ev(fb, b, cx, helpers, 'tsettle', [('f', fb.get(fac, 'kind')), ('to', fb.get(px, 'kind')), ('r', fr), ('d', dlt), ('src', ans), ('vd', plan_did(fb, b, cx, fac))])
    _mset(fb, b, _global_map(fb, b, cx, T_FIN), fac, fr)
    fb.label('fdrop')
    b.call('haxe.ds.ObjectMap.remove', sm, fb.dyn(fac))
    fb.label('nofol')
    # ---- the need
    fb.op('Call3', dst=gk, fun=gap, arg0=fac, arg1=zero, arg2=_ratio(fb, b, TR_HARVEST))
    fb.op('Call3', dst=gc, fun=gap, arg0=fac, arg1=zero, arg2=one)
    fb.op('Mov', dst=rem, src=zero)
    _map_val(fb, b, cx, _global_map(fb, b, cx, T_REM), fac, 'nr0', dst=rem)
    fb.label('nr0')
    fb.op('Add', dst=nd, a=t, b=rem)
    nm = _global_map(fb, b, cx, T_NEED)
    fb.op('JSLte', a=gk, b=zero, offset='clear')
    fb.op('JSGt', a=rem, b=b.const('f64', TR_WINDOW), offset='clear')
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    b.put(rec, 'amt', gk)
    b.put(rec, 'dl', nd)
    b.put(rec, 'cq', fb.string('tax'))
    b.put(rec, 'own', fb.string('trade'))
    b.put(rec, 't', t)
    _mset(fb, b, nm, fac, rec)
    lm = _global_map(fb, b, cx, T_LOGGED)
    lg = _f(fb, cx)
    fb.op('Mov', dst=lg, src=b.const('f64', -1000))
    _map_val(fb, b, cx, lm, fac, 'lg0', dst=lg)
    fb.label('lg0')
    fb.op('Sub', dst=lg, a=nd, b=lg)
    fb.op('JSGt', a=lg, b=b.const('f64', TR_T * 2), offset='nlog')
    fb.op('JSLt', a=lg, b=b.const('f64', -TR_T * 2), offset='nlog')
    fb.op('JAlways', offset='needok')
    fb.label('nlog')
    _mset(fb, b, lm, fac, nd)
    _log_ev(fb, b, cx, helpers, 'tneed', [('f', fb.get(fac, 'kind')), ('act', 'set'), ('amt', gk), ('gc', gc),
                                          ('rem', rem), ('stk', b.call('ent.Faction.getResource', fac, b.const('i32', 0))),
                                          ('cost', b.call('ent.Faction.getCurrentContractCost', fac)), ('vd', plan_did(fb, b, cx, fac))])
    fb.op('JAlways', offset='needok')
    fb.label('clear')
    had = b.call('haxe.ds.ObjectMap.get', nm, fb.dyn(fac))
    fb.op('JNull', reg=had, offset='end')
    b.call('haxe.ds.ObjectMap.remove', nm, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, T_LOGGED), fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'tneed', [('f', fb.get(fac, 'kind')), ('act', 'clear'), ('amt', gk), ('gc', gc), ('rem', rem),
                                          ('stk', b.call('ent.Faction.getResource', fac, b.const('i32', 0))),
                                          ('cost', b.call('ent.Faction.getCurrentContractCost', fac)), ('vd', plan_did(fb, b, cx, fac))])
    fb.op('JAlways', offset='end')
    fb.label('needok')
    fb.op('JSLt', a=rem, b=b.const('f64', TR_MINREM), offset='end')

    def decide(code, act, why, to=None):
        """One `tdec` row per change of (tax, code) for the faction."""
        skip = _uid('tdx')
        dm = _global_map(fb, b, cx, T_DKEY)
        fb.op('Mul', dst=key, a=nd, b=b.const('f64', 100))
        fb.op('Add', dst=key, a=key, b=b.const('f64', code))
        old = b.call('haxe.ds.ObjectMap.get', dm, fb.dyn(fac))
        nw = _uid('tdn')
        fb.op('JNull', reg=old, offset=nw)
        of = _f(fb, cx)
        fb.op('SafeCast', dst=of, src=old)
        fb.op('Sub', dst=of, a=of, b=key)
        fb.op('JSGt', a=of, b=_ratio(fb, b, 0.5), offset=nw)
        fb.op('JSLt', a=of, b=_ratio(fb, b, -0.5), offset=nw)
        fb.op('JAlways', offset=skip)
        fb.label(nw)
        _mset(fb, b, dm, fac, key)
        _log_ev(fb, b, cx, helpers, 'tdec', [('f', fb.get(fac, 'kind')), ('act', act), ('why', why),
                                             ('to', fb.get(to, 'kind') if to is not None else fb.dyn(fb.string('-'))),
                                             ('amt', gk), ('gc', gc), ('rem', rem), ('ask', ask), ('nw', cwar), ('nl', clead),
                                             ('nh', chold), ('nr', cref), ('ns', csur), ('vd', plan_did(fb, b, cx, fac))])
        fb.label(skip)

    fb.op('Mov', dst=ask, src=zero)
    for r_ in (cwar, clead, chold, cref, csur):
        fb.op('Mov', dst=r_, src=zero)
    fb.op('JSGt', a=gc, b=zero, offset='certain')
    fb.op('JSLte', a=rem, b=b.const('f64', TR_LATE), offset='certain')
    decide(1, 'none', 'wait')  # the credible harvest covers it and the tax is not close: the no-deal plan
    fb.op('JAlways', offset='end')
    fb.label('certain')
    # the tax these offers belong to
    tcm = _global_map(fb, b, cx, T_TRIES)
    kd = _global_map(fb, b, cx, T_TAXKEY)
    fb.op('Mov', dst=tries, src=zero)
    old = b.call('haxe.ds.ObjectMap.get', kd, fb.dyn(fac))
    fb.op('JNull', reg=old, offset='knew')
    ok_ = _f(fb, cx)
    fb.op('SafeCast', dst=ok_, src=old)
    fb.op('Sub', dst=ok_, a=nd, b=ok_)
    fb.op('JSGt', a=ok_, b=b.const('f64', TR_T * 2), offset='knew')
    fb.op('JSLt', a=ok_, b=b.const('f64', -TR_T * 2), offset='knew')
    _map_val(fb, b, cx, tcm, fac, 'kt0', dst=tries)
    fb.label('kt0')
    fb.op('JAlways', offset='kdone')
    fb.label('knew')
    _mset(fb, b, kd, fac, nd)
    b.call('haxe.ds.ObjectMap.remove', tcm, fb.dyn(fac))
    fb.label('kdone')
    fb.op('JSLt', a=tries, b=b.const('f64', TR_TRIES), offset='triesok')
    decide(2, 'none', 'tries')
    fb.op('JAlways', offset='end')
    fb.label('triesok')
    _ceil_unit(fb, b, cx, _add(fb, b, cx, gk, TR_MARGIN), askf)
    ask2 = _f(fb, cx)
    fb.op('Mov', dst=ask2, src=b.const('f64', TR_UNIT))
    fb.op('JSLte', a=gc, b=zero, offset='a2')
    _ceil_unit(fb, b, cx, _add(fb, b, cx, gc, TR_MARGIN), ask2)
    fb.label('a2')
    # ---- partners
    emit = fb.reg(cx.t('bool'))
    cl = _global_map(fb, b, cx, T_CAND)
    fb.op('Bool', dst=emit, value=True)
    cv = b.call('haxe.ds.ObjectMap.get', cl, fb.dyn(fac))
    fb.op('JNull', reg=cv, offset='cl0')
    cf = _f(fb, cx)
    fb.op('SafeCast', dst=cf, src=cv)
    fb.op('Sub', dst=cf, a=nd, b=cf)
    fb.op('JSGt', a=cf, b=b.const('f64', TR_T * 2), offset='cl0')
    fb.op('JSLt', a=cf, b=b.const('f64', -TR_T * 2), offset='cl0')
    fb.op('Bool', dst=emit, value=False)
    fb.label('cl0')
    _mset(fb, b, cl, fac, nd)
    bx = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=bx)
    fb.op('Mov', dst=best, src=zero)
    fb.op('Mov', dst=bsur, src=zero)
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    pto = _pair_map(fb, b, cx, 'pto', fac)
    att = _pair_map(fb, b, cx, T_ATT, fac)
    psh, pbs = _pair_map(fb, b, cx, 'psh', fac), _pair_map(fb, b, cx, 'pbs', fac)
    x = fb.reg(cx.t('ent.Faction'))
    xo = fb.reg(cx.t('ent.Object'))
    i, ri, stc = _i(fb, cx), _i(fb, cx), _i(fb, cx)
    sp, cp, sur, q, acc, sc, rc2 = (_f(fb, cx) for _ in range(7))
    ptot = _f(fb, cx)  # what every eligible partner can spare together (a share of each one's Spice above its own tax)
    fb.op('Mov', dst=ptot, src=zero)
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('tpl')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='tpe')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='tpl')
    fb.op('JEq', a=x, b=fac, offset='tpl')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='tpl')
    fb.op('Call2', dst=stc, fun=stance, arg0=fac, arg1=x)  # also rewrites the siege record `psh`
    nlead = _uid('tpd')
    fb.op('JNotEq', a=stc, b=b.const('i32', ST_LEADER), offset=nlead)
    fb.op('Add', dst=clead, a=clead, b=one)
    fb.op('JAlways', offset='tpl')
    fb.label(nlead)
    # at war is no skip (the engine trades at war: REVERSING "Trade at war"); a war the campaign or a siege holds is
    wsk = _uid('tpk')
    war_trade_skip(fb, b, cx, st, fac, x, psh, pbs, t, wsk)
    nwar = _uid('tpw')
    fb.op('JAlways', offset=nwar)
    fb.label(wsk)
    fb.op('Add', dst=cwar, a=cwar, b=one)
    fb.op('JAlways', offset='tpl')
    fb.label(nwar)
    _age_skip = _uid('tpa')
    a_ = _age(fb, b, cx, pto, x, t, _age_skip, dst=q)
    nho = _uid('tph')
    fb.op('JSGt', a=a_, b=b.const('f64', PD_HOLD), offset=nho)
    fb.op('Add', dst=chold, a=chold, b=one)
    fb.op('JAlways', offset='tpl')
    fb.label(nho)
    fb.label(_age_skip)
    a2_ = _uid('tpb')
    _age(fb, b, cx, att, x, t, a2_, dst=q)
    nrt = _uid('tpr')
    fb.op('JSGte', a=q, b=b.const('f64', TR_RETRY), offset=nrt)
    fb.op('Add', dst=chold, a=chold, b=one)
    fb.op('JAlways', offset='tpl')
    fb.label(nrt)
    fb.label(a2_)
    fb.op('Mov', dst=xo, src=x)
    fb.op('EnumIndex', dst=ri, value=b.call('logic.TradeManager.checkStartTrade', tm, xo))
    nrf = _uid('tpf')
    fb.op('JEq', a=ri, b=b.const('i32', succ), offset=nrf)
    fb.op('Add', dst=cref, a=cref, b=one)
    fb.op('JAlways', offset='tpl')
    fb.label(nrf)
    fb.op('Mov', dst=sp, src=b.call('ent.Faction.getResource', x, b.const('i32', 0)))
    fb.op('Mov', dst=cp, src=b.call('ent.Faction.getCurrentContractCost', x))
    fb.op('Sub', dst=sur, a=sp, b=cp)
    nsu = _uid('tps')
    fb.op('JSGt', a=sur, b=zero, offset=nsu)
    fb.op('Add', dst=csur, a=csur, b=one)
    fb.op('JAlways', offset='tpl')
    fb.label(nsu)
    _accept(fb, b, cx, fac, x, acc)  # the pair's own history over the vanilla-weight prior (module doc)
    fb.op('Mul', dst=sc, a=sur, b=acc)
    fb.op('Mul', dst=q, a=sur, b=_ratio(fb, b, TR_SHARE))
    fb.op('Add', dst=ptot, a=ptot, b=q)
    nl = _uid('tpn')
    fb.op('JFalse', cond=emit, offset=nl)
    _log_ev(fb, b, cx, helpers, 'tcand', [('f', fb.get(fac, 'kind')), ('to', fb.get(x, 'kind')), ('sp', sp), ('cp', cp),
                                          ('acc%', acc), ('ask', askf), ('vd', plan_did(fb, b, cx, fac))])
    fb.label(nl)
    fb.op('JSLte', a=sc, b=best, offset='tpl')
    fb.op('Mov', dst=best, src=sc)
    fb.op('Mov', dst=bx, src=x)
    fb.op('Mul', dst=bsur, a=sur, b=_ratio(fb, b, TR_SHARE))
    fb.op('JAlways', offset='tpl')
    fb.label('tpe')
    fb.op('JNotNull', reg=bx, offset='hasp')
    decide(3, 'none', 'nopartner')
    fb.op('JAlways', offset='end')
    fb.label('hasp')
    # ask = what the best partner can spare, up to the gap; it must still cover the credible gap
    fb.op('Mov', dst=ask, src=askf)
    fb.op('JSLte', a=ask, b=bsur, offset='asz')
    fb.op('SDiv', dst=q, a=bsur, b=b.const('f64', TR_UNIT))
    fb.op('ToSFloat', dst=ask, src=b.to_int(q))
    fb.op('Mul', dst=ask, a=ask, b=b.const('f64', TR_UNIT))
    fb.label('asz')
    fb.op('JSGte', a=ask, b=ask2, offset='askok')
    fb.op('JSGte', a=ask, b=b.const('f64', TR_UNIT), offset='askpart')  # one partner cannot cover the credible gap: a part
    decide(3, 'none', 'nopartner', bx)
    fb.op('JAlways', offset='end')
    fb.label('askpart')
    fb.op('JSGte', a=ptot, b=ask2, offset='askok')  # ... is sent when all partners together can (the next tick asks the next)
    decide(3, 'none', 'nopartner', bx)
    fb.op('JAlways', offset='end')
    fb.label('askok')
    # ---- what we give
    sr = b.field(st, 'spiceReport')
    fb.op('Mov', dst=wsp, src=one)
    fb.op('JNull', reg=sr, offset='wsp0')
    fb.op('Mul', dst=wsp, a=b.call('logic.state.SpiceReport.getRate', sr), b=_ratio(fb, b, 1.5))
    fb.op('Add', dst=wsp, a=wsp, b=one)
    fb.label('wsp0')
    fb.op('Mov', dst=prem, src=_ratio(fb, b, TR_PREM))
    _map_val(fb, b, cx, _global_map(fb, b, cx, T_PREM), fac, 'pm0', dst=prem)
    fb.label('pm0')
    needw = _f(fb, cx)
    fb.op('Mul', dst=needw, a=ask, b=wsp)
    fb.op('Mul', dst=needw, a=needw, b=prem)
    fb.op('JSLte', a=needw, b=b.const('f64', TR_PEN_W), offset='bound')
    decide(4, 'none', 'dear', bx)  # the concession exceeds what a missed tax costs
    fb.op('JAlways', offset='end')
    fb.label('bound')
    rsv = _f(fb, cx)
    inf_reserve(fb, b, cx, fac, rsv)
    gnm = fb.reg(cx.t('String'))
    fb.op('Null', dst=gnm)
    gq, gbest, gu = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    fb.op('Mov', dst=gbest, src=zero)
    fb.op('Mov', dst=gq, src=zero)
    kx = _f(fb, cx)
    kit_extra(fb, b, cx, fac, kx)
    for res_ in GIVES:
        nx = _uid('tgn')
        extra = rsv if res_ == 'Influence' else (kx if res_ == 'Intel' else zero)
        if res_ in ('Solari', 'Plascrete'):   # what a waiting building pick holds (rules/reserve.py) is not a give
            extra = _f(fb, cx)
            reserve.held(fb, b, cx, fac, res_, extra)
        gargs = [fac, b.const('i32', TR_RES[res_]), b.const('f64', TR_WEIGHT[res_]), b.const('f64', KEEPS[res_]), extra, needw]
        fb.op('CallN', dst=gu, fun=give, args=gargs)
        fb.op('JSLt', a=gu, b=zero, offset=nx)
        fb.op('SDiv', dst=sc, a=b.call('ent.Faction.getResource', fac, b.const('i32', TR_RES[res_])),
              b=b.const('f64', KEEPS[res_]))
        fb.op('JSLte', a=sc, b=gbest, offset=nx)  # the largest stock over its keep: the lowest opportunity cost
        fb.op('Mov', dst=gbest, src=sc)
        fb.op('Mov', dst=gq, src=gu)
        fb.op('Mov', dst=gnm, src=fb.string(res_))
        fb.label(nx)
    fb.op('JNotNull', reg=gnm, offset='gok')
    decide(5, 'none', 'nogive', bx)
    fb.op('JAlways', offset='end')
    fb.label('gok')
    # ---- send: the attempt is marked before the engine call and rolled back when the offer was never made
    _mset(fb, b, att, bx, t)
    fb.op('Add', dst=tries, a=tries, b=one)
    _mset(fb, b, tcm, fac, tries)
    for name in (T_OT, T_SETTLE):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, name), fb.dyn(fac))
    code = _i(fb, cx)
    fb.op('CallN', dst=code, fun=execf, args=[fac, bx, gnm, gq, fb.string('Spice'), ask, nulldyn_str(fb, cx), one,
                                               b.const('i32', 0), nulldyn_str(fb, cx), zero])
    decide(6, 'offer', 'tax', bx)
    fb.op('JNotEq', a=code, b=b.const('i32', succ), offset='nsent')
    _ctr_link(fb, b, cx, helpers, fac, bx, t)
    # a deal that settled at the send is not an attempt to wait out: the partner may be asked again for the rest of the gap
    stl = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, T_SETTLE), fb.dyn(fac))
    fb.op('JNull', reg=stl, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(stl, 'String'), fb.dyn(fb.string('settled'))), b=b.const('i32', 0), offset='end')
    b.call('haxe.ds.ObjectMap.remove', att, fb.dyn(bx))
    fb.op('JAlways', offset='end')
    fb.label('nsent')
    b.call('haxe.ds.ObjectMap.remove', att, fb.dyn(bx))
    fb.op('Sub', dst=tries, a=tries, b=one)
    _mset(fb, b, tcm, fac, tries)
    fb.op('JNotEq', a=code, b=b.const('i32', C_WEIGHT), offset='end')
    wr = _f(fb, cx)
    fb.op('Mov', dst=wr, src=one)
    _map_val(fb, b, cx, _global_map(fb, b, cx, T_WRATIO), fac, 'wr0', dst=wr)
    fb.label('wr0')
    fb.op('Mul', dst=prem, a=prem, b=wr)
    fb.op('Mul', dst=prem, a=prem, b=_ratio(fb, b, 1.03))
    fb.op('JSLte', a=prem, b=b.const('f64', TR_PREM_MAX), offset='pmok')
    fb.op('Mov', dst=prem, src=b.const('f64', TR_PREM_MAX))
    fb.label('pmok')
    _mset(fb, b, _global_map(fb, b, cx, T_PREM), fac, prem)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def nulldyn_str(fb, cx):
    r = fb.reg(cx.t('String'))
    fb.op('Null', dst=r)
    return r


def _add(fb, b, cx, x, c):
    r = fb.reg(cx.t('f64'))
    fb.op('Add', dst=r, a=x, b=b.const('f64', c))
    return r


def build_trade(cx, helpers, stance, new_ids):
    """Build the trade sections; returns the chain entries [tick, goods pass, adviser request] (rules/behave.py). Order: after the
    peace gate (the incoming wrapper sits between it and vanilla) and before the diplomacy observer (it wraps our sendTrade /
    refuseTrade call sites). Registers the `proposeTrade` request executor (helpers['request_executors'], read by build_goals)."""
    from rules.tradegoods import _no_start, build_trade_goods, build_trade_request  # it imports this module's helpers
    gap = build_trade_gap(cx)
    helpers['tgap'] = gap
    give = build_trade_give(cx)
    execf = build_trade_exec(cx, helpers)
    helpers['texec'] = execf  # the one entry for complete terms (module doc): rules/trade.py `aimod_texec`
    build_trade_incoming(cx, helpers, gap, new_ids)
    tick = build_trade_tick(cx, helpers, stance, gap, give, execf)
    goods = build_trade_goods(cx, helpers, stance, gap, give, execf)
    treq = build_trade_request(cx, helpers, stance, gap, give, execf)
    helpers['request_executors'] = tuple(helpers.get('request_executors', ())) + ('proposeTrade',)
    for name in ('checkSavingTrade', 'checkIntentionTrade', 'checkDumpTrade'):  # vanilla's initiation: the goods pass and the tick own it
        _no_start(cx, 'logic.ai.Trading.' + name, new_ids)
    new_ids.update({gap, give, execf, tick, goods, treq})
    return [treq, tick, goods]


def build_spice_hold(cx, helpers, new_ids):
    """spice-hold: vanilla `ResourceManager.checkSpiceExchange` (called from `checkResources`) sets the contract's trade ratio,
    the share of the raw Spice production KEPT as Spice (`Contracts.getOutcoming` = (1 - effectiveTradeRatio) x raw production is
    sold at the Spice report's rate for Solari). With the rate interesting (it always is: Const 1216 / 1217) and the stock short
    of `cost x storedSpiceMultiplier` (1.1 / 1.15) it sets the ratio to `missing / (raw production x time left)`, and to 0 once
    `raw production x time left < missing`: everything is sold and the tax is given up. That test counts the 10-15 % buffer,
    so it flips to "cannot meet" while the tax itself is still within reach of production plus a small trade (choamcouncil
    20261217-233212, Harkonnen: `tneed` g2050 stk 309 cost 723 rem 200 raw 1.93 / s, gap 28 credible; the ratio went to 0, the
    stock sat at 309-353 to the g2251 tax, which `Contract.nextContract` then took whole, `tpay ok 0`). After vanilla's call the
    ratio is raised to what vanilla's own target needs, `(cost x storedSpiceMultiplier - stock) / (production x time left)`
    (at least the tax's own gap), capped at 1: the buffer is the margin that was a share of the gap (SPX_MARGIN, da2e76b; killplan
    20261218-082449, Harkonnen g2234: gap 10 left a 10 % margin of 1 Spice, the tax missed by 1: `taxat` cost 584 stock 583),
    which shrinks with the gap to nothing at the moment the estimate matters. When production alone cannot reach the buffer the
    ratio is 1 (all kept; the tax is the reason to hold, the Solari of the last seconds' sale is not). It applies only
    while production plus what the partners can credibly spare (their Spice above their own tax x TR_SHARE, rivals not held in a war: a faction at war with us is a partner unless a siege or a war decision of ours holds it,
    the trade rule's own reading) plus the black market (up to SPX_BUYS purchases the Solari stock pays now, `rules/blackmarket.py`: the
    market sells Spice for Solari, so the stock the miss would take whole is no longer unbuyable; 140258 Fremen g6002-6752: production
    26 a day x 25 days = 644 against cost 656, stock 2, `spxout` cov 179 / need 653 at the window, vanilla's ratio 0 sold every Spice
    of the flow for 750 s, the black market then saw a gap of 653 it could not close and bought nothing; the gap was 12) covers the
    tax gap, else vanilla's ratio stands (a tax nothing can reach is no reason to keep Spice the engine then takes whole). The tax itself is fixed for the period (`Contract.nextContract` sets `currentProdTax` from
    the harvest of the period just ended, so the cost read now is the cost at the due time; it grows from tax to tax, not
    inside one: killplan 20261218-082449 `taxpre` w 0 / w 1 / `taxat` read the same cost). After enforcing the Guild Tax
    floor `tax_min` (`0` when `stock >= cost`, else `want` clamped to `[0, 1]`), delegates surplus ratio steering to
    `rules/spicearb.py` `emit_spice_arb` (rate-aware cashout vs stockpiling, never below `tax_min`). Row `spxhold` (f, tr%, want%, need, buf, rem, pd, pool)
    when it raises, once per
    SPX_LOG_T s. When production plus the pool cannot reach the tax (vanilla's ratio stands: the miss takes the whole stock, so
    keeping part of it buys nothing and its sale is worth Solari) and the tax is inside TR_WINDOW, row `spxout` (f, need, cov
    = production to the tax plus the pool, pool, rem, pd, stk, cost) says so."""
    from rules.blackmarket import _offer  # here: the black market module is a sibling rule, not an import of this one
    from rules.opsbrain.slots import _assassination
    from rules.spicearb import ARB_MIN_SPD, emit_spice_arb
    spice_q, sol_q = _offer()
    site = _one_site(cx, 'logic.ai.ResourceManager.checkResources', 'logic.ai.ResourceManager.checkSpiceExchange')
    fb = FB(cx, [cx.t('logic.ai.ResourceManager')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    zero, one = b.const('f64', 0), b.const('f64', 1)
    fac = b.cast(b.field(b.field(0, 'controller'), 'owner'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='van_raw')
    cm = b.call('ent.Faction.get_contractManager', fac)
    fb.op('JNull', reg=cm, offset='van_raw')
    # Assassination survival: when an assassination against us is detected and Solari < 250 (cannot cover CellSearch 200
    # + investigator), force tradeRatio = 0 (sell 100% of Spice for Solari) and skip Spice-tax hold so debt cannot freeze us.
    _assassination(fb, b, fac, 'no_asn')
    asol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    fb.op('JSGte', a=asol, b=b.const('f64', 250), offset='no_asn')
    b.call('logic.faction.Contracts.setTradeRatio', cm, zero)
    fb.op('JAlways', offset='end')
    fb.label('no_asn')
    need, rem, pd, want, tr, cov, pool, buf, bm = (_f(fb, cx) for _ in range(9))
    cost = b.call('ent.Faction.getCurrentContractCost', fac)
    stock = b.call('ent.Faction.getResource', fac, b.const('i32', 0))
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='van_raw')
    fb.op('SDiv', dst=pd, a=b.call('ent.Faction.getCachedResProd', fac, b.const('i32', 0)), b=b.const('f64', DAY))
    fb.op('Sub', dst=rem, a=b.call('logic.faction.Contracts.getNextContractDate', cm), b=b.field(st, 'time'))
    fb.op('JSGt', a=pd, b=b.const('f64', ARB_MIN_SPD / DAY), offset='pd_ok')
    fb.op('JSGt', a=rem, b=b.const('f64', TR_WINDOW), offset='end')  # recall/zero prod outside tax window: preserve tradeRatio
    fb.label('pd_ok')
    fb.op('Mov', dst=tr, src=b.field(cm, 'tradeRatio'))
    fb.op('Sub', dst=need, a=cost, b=stock)
    fb.op('JSLte', a=need, b=zero, offset='surplus')  # stock covers tax: tax_min = 0 -> smart Spice arbitrage
    fb.op('Mul', dst=buf, a=cost, b=b.field(0, 'storedSpiceMultiplier'))  # vanilla's own target: the tax x its stored-Spice buffer
    fb.op('Sub', dst=buf, a=buf, b=stock)
    fb.op('JSGte', a=buf, b=need, offset='bufok')
    fb.op('Mov', dst=buf, src=need)
    fb.label('bufok')
    fb.op('JSLte', a=rem, b=zero, offset='end')  # tax settling this frame: preserve tradeRatio across reset
    fb.op('Mul', dst=cov, a=pd, b=rem)  # what production brings before the tax
    # ---- what the partners can spare: their Spice above their own tax, TR_SHARE of it, rivals not at war with us
    fb.op('Mov', dst=pool, src=zero)
    ht = _f(fb, cx)
    fb.op('Mov', dst=ht, src=b.field(st, 'time'))
    hpsh, hpbs = _pair_map(fb, b, cx, 'psh', fac), _pair_map(fb, b, cx, 'pbs', fac)
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='van_raw')
    x = fb.reg(cx.t('ent.Faction'))
    i, sur = _i(fb, cx), _f(fb, cx)
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('spl')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='spe')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='spl')
    fb.op('JEq', a=x, b=fac, offset='spl')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='spl')
    war_trade_skip(fb, b, cx, st, fac, x, hpsh, hpbs, ht, 'spl')
    fb.op('Sub', dst=sur, a=b.call('ent.Faction.getResource', x, b.const('i32', 0)), b=b.call('ent.Faction.getCurrentContractCost', x))
    fb.op('JSLte', a=sur, b=zero, offset='spl')
    fb.op('Mul', dst=sur, a=sur, b=_ratio(fb, b, TR_SHARE))
    fb.op('Add', dst=pool, a=pool, b=sur)
    fb.op('JAlways', offset='spl')
    fb.label('spe')
    # ---- the share production needs; all of it only when production plus the partners can close the gap
    fb.op('Add', dst=cov, a=cov, b=pool)
    # ---- Spice the black market sells for Solari (rules/blackmarket.py, one purchase = spice_q for sol_q): up to SPX_BUYS purchases the
    # Solari stock pays now count as reach, so a tax production + pool miss by a few purchases keeps the whole flow (140258 Fremen g6002:
    # stock 2, cost 656, production to the tax 594, vanilla sold all of it, 3.7k Solari idle)
    fb.op('Mov', dst=bm, src=zero)
    sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    fb.op('JSLt', a=sol, b=b.const('f64', sol_q), offset='bmd')
    fb.op('Mov', dst=bm, src=b.const('f64', spice_q))
    fb.op('JSLt', a=sol, b=b.const('f64', sol_q * SPX_BUYS), offset='bmd')
    fb.op('Mov', dst=bm, src=b.const('f64', spice_q * SPX_BUYS))
    fb.label('bmd')
    fb.op('Add', dst=cov, a=cov, b=bm)
    fb.op('JSLt', a=cov, b=need, offset='out')  # out of reach: vanilla's ratio stands (row `spxout` names why)
    fb.op('Mov', dst=want, src=one)
    fb.op('JSLte', a=pd, b=zero, offset='wset')
    fb.op('Mov', dst=want, src=buf)
    fb.op('SDiv', dst=want, a=want, b=pd)
    fb.op('SDiv', dst=want, a=want, b=rem)
    fb.op('JSGte', a=want, b=zero, offset='wlo')
    fb.op('Mov', dst=want, src=zero)
    fb.label('wlo')
    fb.op('JSLte', a=want, b=one, offset='wset')
    fb.op('Mov', dst=want, src=one)
    fb.label('wset')
    fb.op('JAlways', offset='arb')
    fb.label('surplus')
    for zr in (want, buf, pool, bm):
        fb.op('Mov', dst=zr, src=zero)
    fb.label('arb')
    emit_spice_arb(fb, b, cx, helpers, fac, cm, st, cost, stock, pd, want, tr, 'end', new_ids=new_ids)
    # `aimod_sparb` abstained: preserve tradeRatio on idle/recalled harvesters (no vanilla 0%/100% snap); else run vanilla + `want` floor.
    fb.op('JSLte', a=pd, b=b.const('f64', ARB_MIN_SPD / DAY), offset='end')
    fb.op('Call1', dst=void, fun=site.df['fun'].value, arg0=0)
    fb.op('JSLte', a=want, b=zero, offset='end')
    fb.op('Mov', dst=tr, src=b.field(cm, 'tradeRatio'))
    fb.op('JSGte', a=tr, b=want, offset='end')
    b.call('logic.faction.Contracts.setTradeRatio', cm, want)
    _throttle(fb, b, cx, 'spxhold', fac, SPX_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'spxhold', [('f', fb.get(fac, 'kind')), ('tr%', tr), ('want%', want), ('need', need), ('buf', buf),
                                            ('rem', rem), ('pd', pd), ('pool', pool), ('bm', bm)])
    fb.op('JAlways', offset='end')
    fb.label('van_raw')
    fb.op('Call1', dst=void, fun=site.df['fun'].value, arg0=0)
    fb.op('JAlways', offset='end')
    fb.label('out')  # killplan 20261218-112940 Smugglers g4240-4500: need 197, production 0, pool 0 -> no row said why vanilla's ratio stood
    fb.op('Call1', dst=void, fun=site.df['fun'].value, arg0=0)
    fb.op('JSGte', a=rem, b=b.const('f64', TR_WINDOW), offset='end')  # only inside the trade window: the tax is near and still short
    _throttle(fb, b, cx, 'spxout', fac, SPX_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'spxout', [('f', fb.get(fac, 'kind')), ('need', need), ('cov', cov), ('pool', pool), ('bm', bm), ('rem', rem),
                                           ('pd', pd), ('stk', stock), ('cost', cost)])
    fb.label('end')
    fb.end_try(guard)
    fb.label('r')
    fb.op('Ret', ret=void)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'spice-hold': 1}
