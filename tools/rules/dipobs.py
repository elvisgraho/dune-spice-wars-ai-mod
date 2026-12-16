"""Diplomacy observer (docs/STRATEGIC-PLANS.md step 1, docs/LOG-CONTRACT.md "Diplomacy rows"): one bounded row per
diplomatic transition, whoever causes it (the vanilla AI, our rules, a player). It reads and logs; no decision reads
a row, a map or a register it writes, and every wrapper returns the original's result untouched.

The engine's transaction methods are the only places every path goes through, so each is wrapped at all its direct
call sites (vanilla's, ours, the UI's), the original called outside any trap:

- `TradeManager.sendTrade(trade, style)`  -> `dsend`  the offer left the sender's side (r = EReason of the send; Success
  = sent, anything else = the draft was refused locally and nothing was sent).
- `TradeManager.confirmTrade(from)` / `refuseTrade(from)` -> `dans` (act confirm | refuse) the receiver answered the
  request `from` sent. The terms are read from the pending request before the call (it is gone after). An expired
  offer is `refuse` with exp = 1: `TradeManager.regularUpdate` calls refuseTrade itself once now - trade.time >=
  HTrade.getTradeDuration (a ForcePeace request is confirmed at once by proposeTrade instead). r TradeExpired: no
  request was pending.
- `TradeManager.cancelTrade(from)` -> `dans` act cancel: the request `from` sent was removed without an answer
  (callers: `SpyManager.stealAgent` through `cancelAgentTrade`, and the network rpc; the engine's implCancelTrade
  only removes the request and refunds nothing).
- `DiplomacyManager.declareWar(instigator, victim)` -> `dwar`.
- `DiplomacyManager.breakTreaty(k, f, with)` -> `dbrk` the attempt to cancel treaty k (callers: the UI's TreatyInput,
  the network rpc, and `State.setDiplomaticStatus` for each treaty between the pair that has flag 1<<4 when their
  status changes; never the AI's own decisions). Its effect is the `dtend` row that follows.
- `DiplomacyManager.startTreaty(k, f1, f2)` -> `dtrt` the treaty exists now (the settled effect, separate from the
  engine result of the confirm that caused it; re = 1: it was already active and only its start time was renewed).
- `DiplomacyManager.endTreaty(t, ..)` -> `dtend` (k, the parties, the treaty's age).

Common fields. `f` / `to` (or `from`): the directed pair, the acting faction first (sender; receiver for dans;
instigator for dwar; faction1 / faction2 for dtrt, dtend). `r`: EReason index (tools/ereason.json; 1 Success).
`ot`: the offer id, trade.time (game s, set by proposeTrade; the same value on the dsend and the dans of one offer; null
before it is sent). `stl`: ProposeStyle (Normal | ForcePeace). `sres` / `rres`: Std.string of what the sender gives /
asks (resource {res, qty} lists, cut at 240 chars), `sw` / `rw`: their weights as stored on the trade (what the receiver's
value judgement compares: sw < rw is the weight refusal), `sag` / `rag`: the agent counts, `stre` / `rtre`: the treaty ids on
each side (a bilateral treaty is on both sides: TradeManager.addTreaty pushes it onto the other side too unless
HDiplomacy.isTreatyOneWay, so one pact counts twice in `peace` nt). `st0` / `st1`: the acting faction's diplomatic
status with the other (Faction.getSelfDiplomaticStatus String: War, ...) before / after the call. `gr` / `gt`: the
acting faction's capture goal (maps `goalfx`: revision, target id) and `bk` its base-kill level (map `bkv`), null
when it has none. `cost` (dsend): Std.string(getProposeCost): the Influence a ForcePeace costs, [] for Normal. `age`:
game s the request waited. Not logged: a settlement row of the resources that moved (settlement is escrow, so
the terms of a `dans` confirm with r 1 are the transfer: docs/REVERSING.md "Settlement is instant and escrowed"), the
cause of a treaty that no trade made (a `dtrt` with no `dans` confirm after it at that game second: council
resolution, see the `cnr` rows) and the orders a treaty cancels (`stop` / `treaty` rows at the same game second).

Every wrapper first reads its facts in one trap, calls the original, then logs in a second trap: a fact that throws
leaves its field null, never the original's call changed."""
from rules.common import *  # noqa: F401,F403

SEND, CONFIRM, REFUSE = 'logic.TradeManager.sendTrade', 'logic.TradeManager.confirmTrade', \
    'logic.TradeManager.refuseTrade'
CANCEL = 'logic.TradeManager.cancelTrade'
BREAK = 'logic.state.DiplomacyManager.breakTreaty'
WAR, START, END = 'logic.state.DiplomacyManager.declareWar', 'logic.state.DiplomacyManager.startTreaty', \
    'logic.state.DiplomacyManager.endTreaty'
TERMS = ('sres', 'rres', 'sag', 'rag', 'stre', 'rtre', 'sw', 'rw')  # the term fields of a trade, in row order


def _shell(cx, name):
    """(original id, its arg types, its return type, FB, B) of a wrapper with the original's exact signature."""
    orig = cx.fn(name)
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    return orig.findex.value, args, ft.ret.value, fb, B(fb)


def _call_orig(fb, res, tid, n):
    """res = original(arg0 .. arg n-1), outside any trap: its result and its throws are the caller's."""
    if n <= 4:
        fb.op(f'Call{n}', dst=res, fun=tid, **{f'arg{i}': i for i in range(n)})
    else:
        fb.op('CallN', dst=res, fun=tid, args=list(range(n)))


def _nul(fb, t):
    r = fb.reg(t)
    fb.op('Null', dst=r)
    return r


def _false(fb, cx):
    r = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=r, value=False)
    return r


def _zero(fb, b, cx, t='f64'):
    r = fb.reg(cx.t(t))
    fb.op('Mov', dst=r, src=b.const(t, 0))
    return r


def _faction(fb, b, src):
    """The ent.Faction in `src` (any register), null when it is null or another class (never throws)."""
    no = _uid('dof')
    f = b.as_a(src, 'ent.Faction', no)
    fb.label(no)
    return f


def _status(fb, b, cx, dst, f1, f2):
    """dst (String) = f1's diplomatic status with f2; left null when either is null or they are the same faction
    (vanilla logs an error for a faction asked about itself)."""
    no = _uid('dos')
    fb.op('JNull', reg=f1, offset=no)
    fb.op('JNull', reg=f2, offset=no)
    fb.op('JEq', a=f1, b=f2, offset=no)
    gf = cx.fn('ent.Faction.getSelfDiplomaticStatus')
    ref = fb.reg(cx.code.types[gf.type.value].definition.args[2].value)
    fb.op('Null', dst=ref)
    fb.op('Call3', dst=dst, fun=gf.findex.value, arg0=f1, arg1=f2, arg2=ref)
    fb.label(no)


def _text(fb, helpers, r):
    """Dyn: Std.string(r) cut at 240 chars (helpers['str']); null stays null."""
    out = fb.reg(fb.cx.t('dyn'))
    fb.op('Call1', dst=out, fun=helpers['str'], arg0=fb.dyn(r))
    return out


def _terms(fb, helpers, hold, trd):
    """hold[TERMS] = the terms of trade `trd` (Dyn; null leaves them null)."""
    for side, (res, ag, tre, w) in (('sendRes', ('sres', 'sag', 'stre', 'sw')), ('receiveRes', ('rres', 'rag', 'rtre', 'rw'))):
        fb.op('Mov', dst=hold[w], src=fb.get(trd, side, 'weight'))
        fb.op('Mov', dst=hold[res], src=_text(fb, helpers, fb.get(trd, side, 'list')))
        fb.op('Mov', dst=hold[ag], src=fb.get(trd, side, 'agents', 'length'))
        fb.op('Mov', dst=hold[tre], src=_text(fb, helpers, fb.get(trd, side, 'treaties')))


def _holders(fb, cx):
    dyn = cx.t('dyn')
    return {k: _nul(fb, dyn) for k in (*TERMS, 'gr', 'gt', 'bk')}


def _context(fb, b, cx, hold, fac):
    """hold gr / gt / bk = faction fac's capture goal revision / target and base-kill level (read-only: maps
    rules/goals.py and rules/bkill.py keep; null when it has none)."""
    no = _uid('dcx')
    fb.op('JNull', reg=fac, offset=no)
    rec = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'goalfx'), fb.dyn(fac))
    fb.op('Mov', dst=hold['gr'], src=fb.get(rec, 'rev'))
    fb.op('Mov', dst=hold['gt'], src=fb.get(rec, 'tgt'))
    fb.op('Mov', dst=hold['bk'], src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkv'), fb.dyn(fac)))
    fb.label(no)


def _result(fb, cx, res):
    """i32 = EReason index of res (-1 when null)."""
    ri = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ri, src=_const_i32(fb, cx, -1))
    no = _uid('dor')
    fb.op('JNull', reg=res, offset=no)
    fb.op('EnumIndex', dst=ri, value=res)
    fb.label(no)
    return ri


def _const_i32(fb, cx, v):
    r = fb.reg(cx.t('i32'))
    fb.op('Int', dst=r, ptr=cx.code.add_i32(v).value)
    return r


def build_dip_send(cx, helpers, new_ids):
    """Wrapper of TradeManager.sendTrade(trade, style) -> `dsend` (module doc)."""
    tid, args, ret_t, fb, b = _shell(cx, SEND)
    sf, rf = _nul(fb, cx.t('ent.Faction')), _nul(fb, cx.t('ent.Faction'))
    st0, st1 = _nul(fb, cx.t('String')), _nul(fb, cx.t('String'))
    hold = _holders(fb, cx)
    cost = _nul(fb, cx.t('dyn'))
    res = fb.reg(ret_t)
    g = fb.try_()
    fb.op('Mov', dst=sf, src=_faction(fb, b, fb.get(1, 'sendRes', 'object')))
    fb.op('Mov', dst=rf, src=_faction(fb, b, fb.get(1, 'receiveRes', 'object')))
    _status(fb, b, cx, st0, sf, rf)
    _terms(fb, helpers, hold, 1)
    _context(fb, b, cx, hold, sf)
    fb.op('JNull', reg=2, offset='ds_nc')
    fb.op('Mov', dst=cost, src=_text(fb, helpers, b.call('logic.TradeManager.getProposeCost', 0, 1, 2)))
    fb.label('ds_nc')
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
    g2 = fb.try_()
    _status(fb, b, cx, st1, sf, rf)
    ri = _result(fb, cx, res)
    _log_ev(fb, b, cx, helpers, 'dsend', [('f', fb.get(sf, 'kind')), ('to', fb.get(rf, 'kind')), ('r', ri),
                                          ('stl', 2), ('ot', fb.get(1, 'time')),
                                          *((k, hold[k]) for k in TERMS), ('cost', cost), ('st0', st0), ('st1', st1),
                                          ('gr', hold['gr']), ('gt', hold['gt']), ('bk', hold['bk'])])
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_dip_answer(cx, helpers, new_ids, act):
    """Wrapper of TradeManager.confirmTrade / refuseTrade / cancelTrade(from) -> `dans` act confirm | refuse | cancel
    (module doc); a cancel has no exp."""
    tid, args, ret_t, fb, b = _shell(cx, {'confirm': CONFIRM, 'refuse': REFUSE, 'cancel': CANCEL}[act])
    af, sf = _nul(fb, cx.t('ent.Faction')), _nul(fb, cx.t('ent.Faction'))  # the receiver (us), the sender (from)
    st0, st1 = _nul(fb, cx.t('String')), _nul(fb, cx.t('String'))
    hold = _holders(fb, cx)
    trd, ot, stl = _nul(fb, cx.t('dyn')), _nul(fb, cx.t('dyn')), _nul(fb, cx.t('dyn'))
    age, exp = _zero(fb, b, cx), _false(fb, cx)
    res = fb.reg(ret_t)
    g = fb.try_()
    own = b.cast(fb.get(0, 'owner'), 'ent.Object')
    fb.op('Mov', dst=af, src=_faction(fb, b, own))
    fb.op('Mov', dst=sf, src=_faction(fb, b, 1))
    _status(fb, b, cx, st0, af, sf)
    _context(fb, b, cx, hold, af)
    # the pending request: this.tradeRequests.array, the entry sent by `from` to us (as implConfirmTrade finds it)
    arr = b.cast(fb.get(0, 'tradeRequests', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset='da_none')
    n = b.field(arr, 'length')
    i = _const_i32(fb, cx, 0)
    b.loop_head('da_lp')
    fb.op('JSGte', a=i, b=n, offset='da_none')
    e = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset='da_lp')
    fb.op('JNotEq', a=b.cast(fb.get(e, 'sendRes', 'object'), 'ent.Object'), b=1, offset='da_lp')
    fb.op('JNotEq', a=b.cast(fb.get(e, 'receiveRes', 'object'), 'ent.Object'), b=own, offset='da_lp')
    fb.op('Mov', dst=trd, src=e)
    fb.label('da_none')
    fb.op('JNull', reg=trd, offset='da_end')
    _terms(fb, helpers, hold, trd)
    fb.op('Mov', dst=ot, src=fb.get(trd, 'time'))
    fb.op('Mov', dst=stl, src=fb.get(trd, 'style'))
    fb.op('JNull', reg=ot, offset='da_end')
    t0 = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=t0, src=ot)
    fb.op('Sub', dst=age, a=b.field(_state(fb, b, cx), 'time'), b=t0)
    if act != 'cancel':  # expired: the age reached the duration regularUpdate answers it at (a cancel is no answer)
        dur = b.call('_Time.$Time_Impl_.fromDays', b.call('$HTrade.getTradeDuration', trd))
        fb.op('JSLt', a=age, b=dur, offset='da_end')
        fb.op('Bool', dst=exp, value=True)
    fb.label('da_end')
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
    g2 = fb.try_()
    _status(fb, b, cx, st1, af, sf)
    ri = _result(fb, cx, res)
    _log_ev(fb, b, cx, helpers, 'dans', [('f', fb.get(af, 'kind')), ('from', fb.get(sf, 'kind')), ('act', act),
                                         ('r', ri), ('stl', stl), ('ot', ot), ('age%', age), ('exp', exp),
                                         *((k, hold[k]) for k in TERMS), ('st0', st0), ('st1', st1),
                                         ('gr', hold['gr']), ('gt', hold['gt']), ('bk', hold['bk'])])
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_dip_break(cx, helpers, new_ids):
    """Wrapper of DiplomacyManager.breakTreaty(k, f, with) -> `dbrk` (module doc)."""
    tid, args, ret_t, fb, b = _shell(cx, BREAK)
    st0, st1 = _nul(fb, cx.t('String')), _nul(fb, cx.t('String'))
    res = fb.reg(ret_t)
    g = fb.try_()
    _status(fb, b, cx, st0, 2, 3)
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
    g2 = fb.try_()
    _status(fb, b, cx, st1, 2, 3)
    ri = _result(fb, cx, res)
    _log_ev(fb, b, cx, helpers, 'dbrk', [('f', fb.get(2, 'kind')), ('to', fb.get(3, 'kind')), ('k', 1), ('r', ri),
                                         ('st0', st0), ('st1', st1)])
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_dip_war(cx, helpers, new_ids):
    """Wrapper of DiplomacyManager.declareWar(instigator, victim) -> `dwar` (module doc)."""
    tid, args, ret_t, fb, b = _shell(cx, WAR)
    st0, st1 = _nul(fb, cx.t('String')), _nul(fb, cx.t('String'))
    hold = _holders(fb, cx)
    res = fb.reg(ret_t)
    g = fb.try_()
    _status(fb, b, cx, st0, 1, 2)
    _context(fb, b, cx, hold, 1)
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
    g2 = fb.try_()
    _status(fb, b, cx, st1, 1, 2)
    ri = _result(fb, cx, res)
    _log_ev(fb, b, cx, helpers, 'dwar', [('f', fb.get(1, 'kind')), ('to', fb.get(2, 'kind')), ('r', ri), ('st0', st0),
                                         ('st1', st1), ('gr', hold['gr']), ('gt', hold['gt']), ('bk', hold['bk'])])
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_dip_treaty(cx, helpers, new_ids):
    """Wrapper of DiplomacyManager.startTreaty(k, f1, f2) -> `dtrt` (module doc)."""
    tid, args, ret_t, fb, b = _shell(cx, START)
    st0, st1 = _nul(fb, cx.t('String')), _nul(fb, cx.t('String'))
    re = _false(fb, cx)
    res = fb.reg(ret_t)
    g = fb.try_()
    _status(fb, b, cx, st0, 2, 3)
    fb.op('Mov', dst=re, src=b.call('logic.state.DiplomacyManager.hasTreatyWith', 0, 1, 2, 3))
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
    g2 = fb.try_()
    _status(fb, b, cx, st1, 2, 3)
    _log_ev(fb, b, cx, helpers, 'dtrt', [('f', fb.get(2, 'kind')), ('to', fb.get(3, 'kind')), ('k', 1), ('re', re),
                                         ('st0', st0), ('st1', st1)])
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_dip_end(cx, helpers, new_ids):
    """Wrapper of DiplomacyManager.endTreaty(t, alertSender, alertReceiver) -> `dtend` (module doc)."""
    tid, args, ret_t, fb, b = _shell(cx, END)
    k, a, c = _nul(fb, cx.t('dyn')), _nul(fb, cx.t('dyn')), _nul(fb, cx.t('dyn'))
    age = _zero(fb, b, cx)
    res = fb.reg(ret_t)
    g = fb.try_()
    fb.op('Mov', dst=k, src=fb.get(1, 'kind'))
    fb.op('Mov', dst=a, src=fb.get(1, 'faction1', 'kind'))
    fb.op('Mov', dst=c, src=fb.get(1, 'faction2', 'kind'))
    st = fb.get(1, 'startTime')
    fb.op('JNull', reg=st, offset='de_end')
    t0 = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=t0, src=st)
    fb.op('Sub', dst=age, a=b.field(_state(fb, b, cx), 'time'), b=t0)
    fb.label('de_end')
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
    g2 = fb.try_()
    _log_ev(fb, b, cx, helpers, 'dtend', [('f', a), ('to', c), ('k', k), ('age%', age)])
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_dip_observer(cx, helpers, new_ids):
    """Build the eight wrappers and point every direct call site of each original at its wrapper (module doc). Built
    last (like wind-fallback), so our own rules' calls (peace gate, fpeace, dmz, pguard, bkill) are observed too."""
    # cancel first: the campaign probe keeps the last build_dip_answer frame, which the tests read as refuse
    pairs = [build_dip_send(cx, helpers, new_ids), build_dip_answer(cx, helpers, new_ids, 'cancel'),
             build_dip_answer(cx, helpers, new_ids, 'confirm'), build_dip_answer(cx, helpers, new_ids, 'refuse'),
             build_dip_war(cx, helpers, new_ids), build_dip_break(cx, helpers, new_ids),
             build_dip_treaty(cx, helpers, new_ids), build_dip_end(cx, helpers, new_ids)]
    wrap = dict(pairs)
    mine = set(wrap.values())
    n = dict.fromkeys(wrap, 0)
    for f in cx.code.functions:
        if f.findex.value in mine:
            continue
        for op in f.ops:
            fn = op.df.get('fun')
            if fn is None or not op.op.startswith('Call') or op.op in ('CallClosure', 'CallMethod', 'CallThis'):
                continue
            if fn.value in wrap:
                n[fn.value] += 1
                fn.value = wrap[fn.value]
    names = {cx.fn(nm).findex.value: nm for nm in (SEND, CONFIRM, REFUSE, CANCEL, WAR, BREAK, START, END)}
    for core in (SEND, CONFIRM, REFUSE):
        if not n[cx.fn(core).findex.value]:
            raise ValueError(f'dip-observer: no direct call site of {core}')
    return {'dip-observer': sum(n.values()), **{f'dip:{names[t].rsplit(".", 1)[1]}': c for t, c in n.items()}}
