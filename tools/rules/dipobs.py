"""Diplomacy observer (docs/AI-POLICY.md, docs/LOG-CONTRACT.md "Diplomacy rows"): one bounded row per
diplomatic transition, whoever causes it (the vanilla AI, our rules, a player). It reads and logs; no decision reads
a row, a map or a register it writes, and every wrapper returns the original's result untouched, except the two that own
the funding decision (below).

Funding the leader (docs/AI-POLICY.md "Trade funding", `_leader_gate`): a faction whose victory response (`vobj`)
is intervene, disrupt or deny on a leader (`vtgt`, or the State's nearest finish `bkn` within `SOON_FEED_D` days), or
that trails a late racer (`>= LATE_KEEP * LATE_HEG` hegemony), does not send (`sendTrade` wrapper: the original is not
called, the result is `CannotProposeToFaction("leader")`, vanilla's doTrade ignores it; the construct has one String
parameter, and a MakeEnum with another argument count crashes the JIT at load) and does not accept (`confirmTrade`
wrapper: the vanilla refusal `refuseTrade` replaces the confirm) any resource deal giving that leader a tradable
resource (`FEED_RES`: Spice, Influence, Solari, Intel, Plascrete, Water) or an economic/diplomatic agreement
(`FEED_AGREEMENTS`), unless what we get is Spice while a tax is due within `LEAD_TAX_D` days and our stock is under its
cost. Peace / safety treaties (`ImproveRelations`, `ForcePeace`, `AssassinationTreaty`; rules/peace.py) are never looked
at. Row `dlead` (after the `dsend` / `dans` row of the same call) says what was fed, the route, our response, the verdict
and whether the deficit exception applied.

The engine's transaction methods are the only places every path goes through, so each is wrapped at all its direct
call sites (vanilla's, ours, the UI's), the original called outside any trap:

- `TradeManager.sendTrade(trade, style)`  -> `dsend`  the offer left the sender's side (r = EReason of the send; Success
  = sent, anything else = the draft was refused locally and nothing was sent).
  A send whose either side lists a treaty also logs `dchk` right after its `dsend` (`_chk_facts`, read before the original
  runs, nothing written): the item count per side, the sender's / receiver's unlock mask over the agreements and the pact,
  the resources each may trade with the other, whether the sender's `activeTrade` is the trade sent and whether the manager
  is the sender's. They name which `implSendTrade` check refused (docs/REVERSING.md "Send refusals"); tools/tradeledger.py
  reads them.
- `TradeManager.confirmTrade(from)` / `refuseTrade(from)` -> `dans` (act confirm | refuse) the receiver answered the
  request `from` sent. The terms are read from the pending request before the call (it is gone after). An expired
  offer is `refuse` with exp = 1: `TradeManager.regularUpdate` calls refuseTrade itself once now - trade.time >=
  HTrade.getTradeDuration (a ForcePeace request is confirmed at once by proposeTrade instead). r TradeExpired: no
  request was pending.
  A confirm that fails (r not Success: Invalid for an agent that is no longer the sender's capture, MissingResources) leaves
  the request pending and vanilla would confirm it again every tick, so the wrapper calls refuseTrade(from) right after
  its row and logs a second `dans` act refuse `why` confirm (`fr` the failed r); the caller still gets the confirm's result.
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
- `State.setDiplomaticStatus(f1, f2, k, ..)` -> `dstat` the status of a pair changed, whoever caused it: this is the engine's
  one writer (it sets f1's side to k and f2's side to the associated state, so one call is one change of the pair; callers:
  `Faction.changeDiplomaticStatus`, which `declareWar`, `startTreaty`, `implInlineDeclareWar` and treason
  (`Faction.onHostileAction`) call, `HEffect.fireEffect`, and the console's status command). `f` is f1 (the faction the
  call names first), `to` f2, `st0` / `st1` f1's status with f2 before / after; a call that changed nothing (st0 == st1:
  same status, an ally pair or an undiscovered one return early) logs no row, so a pair is one row per change. The
  caller is not named (no stack walk): read it from the rows around it (`dwar` = declared, `dtrt` = a treaty,
  a `dstat` st1 War with neither = treason or an effect, the `unrouted war` count of `_live_consistency`).

Common fields. `f` / `to` (or `from`): the directed pair, the acting faction first (sender; receiver for dans;
instigator for dwar; faction1 / faction2 for dtrt, dtend). `r`: EReason index (tools/ereason.json; 1 Success).
`ot`: the offer id, trade.time (game s, set by proposeTrade; the same value on the dsend and the dans of one offer; null
before it is sent). `stl`: ProposeStyle (Normal | ForcePeace). `sres` / `rres`: Std.string of what the sender gives /
asks (resource {res, qty} lists, cut at 240 chars), `sw` / `rw`: their weights as stored on the trade (what the receiver's
value judgement compares: sw < rw is the weight refusal), `sag` / `rag`: the agent counts, `stre` / `rtre`: the treaty ids on
each side (a bilateral treaty is on both sides: TradeManager.addTreaty pushes it onto the other side too unless
HDiplomacy.isTreatyOneWay, so one pact counts twice in `peace` nt). `st0` / `st1`: the acting faction's diplomatic
status with the other (Faction.getSelfDiplomaticStatus String: War, ...) before / after the call. `gr` / `gt`: the
acting faction's capture goal (map `goalfx`: revision, target id), null
when it has none (the base-kill level is not logged: private plan state). `cost` (dsend): Std.string(getProposeCost): the Influence a ForcePeace costs, [] for Normal; `tc` (dsend): Std.string of `HDiplomacy.getTreatyCosts("ImproveRelations", sender, receiver)`, the pact's own cost the engine adds on top of `cost` when the offer carries a pact (read for every send). `age`:
game s the request waited. Not logged: a settlement row of the resources that moved (settlement is escrow, so
the terms of a `dans` confirm with r 1 are the transfer: docs/REVERSING.md "Settlement is instant and escrowed"), the
cause of a treaty that no trade made (a `dtrt` with no `dans` confirm after it at that game second: council
resolution, see the `cnr` rows) and the orders a treaty cancels (`stop` / `treaty` rows at the same game second).

Every wrapper first reads its facts in one trap, calls the original, then logs in a second trap: a fact that throws
leaves its field null, never the original's call changed."""
from rules.common import *  # noqa: F401,F403
from rules.vgate import vanilla_gate
from rules.bkstate import V_RESP, V_TGT, ROUTE_NAME, DAY, T_ANS, T_ANSF, SOON, SOON_D, LATE_HEG, LATE_KEEP
from rules.wrappers import _call_orig, _false, _nul, _shell, _zero

SEND, CONFIRM, REFUSE = 'logic.TradeManager.sendTrade', 'logic.TradeManager.confirmTrade', \
    'logic.TradeManager.refuseTrade'
CANCEL = 'logic.TradeManager.cancelTrade'
BREAK = 'logic.state.DiplomacyManager.breakTreaty'
STAT = 'logic.state.State.setDiplomaticStatus'
WAR, START, END = 'logic.state.DiplomacyManager.declareWar', 'logic.state.DiplomacyManager.startTreaty', \
    'logic.state.DiplomacyManager.endTreaty'
# Funding the leader (docs/AI-POLICY.md "Trade funding"): any tradable resource or economic/diplomatic agreement we give
# a gated leader or late racer is refused unless what we get closes our own Spice tax shortage (`dfc`).
FEED_RES = ('Spice', 'Influence', 'Solari', 'Intel', 'Plascrete', 'Water')
FEED_AGREEMENTS = ('TradeAgreement', 'ResearchAgreement', 'PoliticalAgreement')
LEAD_RESP = ('intervene', 'disrupt', 'deny')  # our responses that target a leader (map `vobj`; lead / accelerate / none do not)
LEAD_REFUSE = 'CannotProposeToFaction'        # the EReason a refused send returns (vanilla's doTrade ignores it)
SOON_FEED_D = 40                              # days: the State's nearest finish this near is a leader we do not fund (not measured; Fremen sat at 26-30 for the four sales of killplan 070433)
LEAD_TAX_D = 10                               # days before our Spice contract that count as a dated shortage
# Send-refusal facts (`dchk`, docs/LOG-CONTRACT.md): masks over fixed names, bit i = the i-th name below
CHK_TREATIES = ('ResearchAgreement', 'TradeAgreement', 'PoliticalAgreement', 'ImproveRelations')
CHK_RES = ('Spice', 'Solari', 'Plascrete', 'Intel', 'Influence', 'Water')
CHK_KEYS = ('ic', 'ir', 'uks', 'ukr', 'tds', 'tdr', 'ad', 'mo')
TERMS = ('sres', 'rres', 'sag', 'rag', 'stre', 'rtre', 'sw', 'rw')  # the term fields of a trade, in row order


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
    return {k: _nul(fb, dyn) for k in (*TERMS, 'gr', 'gt')}


def _context(fb, b, cx, hold, fac):
    """hold gr / gt = faction fac's capture goal revision / target (read-only: map
    rules/goals.py keeps; null when it has none). The base-kill level `bkv` is a plan's private state and is not logged here."""
    no = _uid('dcx')
    fb.op('JNull', reg=fac, offset=no)
    rec = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'goalfx'), fb.dyn(fac))
    fb.op('Mov', dst=hold['gr'], src=fb.get(rec, 'rev'))
    fb.op('Mov', dst=hold['gt'], src=fb.get(rec, 'tgt'))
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


def _make_reason(fb, cx, fn, name, dst, *args):
    """Build EReason construct `name` (the enum `fn` returns) into `dst`. The argument count and register types must match
    the construct's parameters: HashLink's JIT compiles the whole module at load, and a MakeEnum with the wrong count
    crashes D4X.exe there (bcheck rule `MakeEnum`)."""
    f = cx.fn(fn)
    et = cx.code.types[f.type.value].definition.ret.value
    cons = cx.code.types[et].definition.constructs
    k = [c.name.resolve(cx.code) for c in cons].index(name)
    want = [p.value for p in cons[k].params]
    got = [fb.regs[a] for a in args]
    if got != want:
        raise ValueError(f'dipobs: EReason {name} takes types {want}, got {got}')
    fb.op('MakeEnum', dst=dst, construct=k, args=list(args))


def _has_res(fb, b, cx, text, name, nd):
    """i32 register: position of resource `name` in a trade list's Std.string text (`{qty : 5, res : Spice}`), -1 when
    absent. A list holds only entries of qty > 0 (TradeManager.addResource)."""
    return b.call('String.indexOf', text, fb.string(f'res : {name}}}'), nd)


def _leader_gate(fb, b, cx, us, they, trd, give, get, deny, fed, rt, rsp, dfc):
    """Decide whether the deal `trd` between faction `us` (the one deciding) and `they` funds a leader our victory
    response targets or a late racer we trail (docs/AI-POLICY.md "Trade funding"). `give` / `get` name the trade side
    that leaves / reaches us ('sendRes' / 'receiveRes' on a send, the reverse on an answer). Sets `fed` (Dyn: the
    resource or agreement, null = the deal does not fund the leader), `rt` (the leader's route, when known), `rsp` (our
    response), `dfc` (true: what we get closes our own Spice shortage, the deal stands) and `deny` (true: refuse).
    Fail-open: any null or throw leaves `deny` false. Run it in its own trap. Peace / safety treaties
    (`ImproveRelations`, `ForcePeace`, `AssassinationTreaty`; rules/peace.py) are not looked at; a vanilla faction, a
    human and a non-leader / non-racer partner neither."""
    end, found, nod = _uid('ldx'), _uid('ldf'), _uid('ldn')
    nd = _nul(fb, cx.t('dyn'))
    zero = b.const('i32', 0)
    for r_ in (us, they):
        fb.op('JNull', reg=r_, offset=end)
    fb.op('JEq', a=us, b=they, offset=end)
    vanilla_gate(fb, b, us, end)
    # the leader is the one we deal with: the one our response targets, or the State-wide nearest finish (`bkn`, the faction
    # every other rule reads as the race's leader) once it is within SOON_FEED_D days (killplan 070433: our plan named Atreides
    # until g4030 while Fremen, `soon` from g3310 at 26-30 days, bought four Influence offers and won)
    # ... or a RACER by state (`they` is late: >= LATE_KEEP x LATE_HEG hegemony, public, and ahead of us): whatever our single
    # target or response is, we trail it and do not fund it (killplan 153731: Smugglers' target was Fremen, so Atreides, the
    # other racer, bought 200 Influence of them; Harkonnen and Fremen sold it more, it won by Hegemony at g6751)
    # the response check comes last for the target / nearest-finish candidates: one whose response is not intervene / disrupt /
    # deny (accelerate included) is not a reason to end, it falls to the racer-by-state test (killplan 164535: Fremen's target was
    # Atreides at response accelerate, `tv == they` skipped the state test, and it sold Atreides 50 Influence at g6020 while
    # trailing 22646 to 24711)
    tv, sooner, tgt_ok, heg_chk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_TGT), fb.dyn(us)), _uid('lds'), \
        _uid('ldo'), _uid('ldh')
    rac, race_hit = _false(fb, cx), _uid('ldq')
    fb.op('JNull', reg=tv, offset=sooner)
    fb.op('JEq', a=b.cast(tv, 'ent.Faction'), b=they, offset=tgt_ok)
    fb.label(sooner)
    stt = _state(fb, b, cx)
    fb.op('JNull', reg=stt, offset=heg_chk)
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, SOON), fb.dyn(stt))
    fb.op('JNull', reg=sv, offset=heg_chk)
    fb.op('JNotEq', a=b.cast(sv, 'ent.Faction'), b=they, offset=heg_chk)
    dv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, SOON_D), fb.dyn(stt))
    fb.op('JNull', reg=dv, offset=heg_chk)
    sdd = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sdd, src=dv)
    fb.op('JSGt', a=sdd, b=b.const('f64', SOON_FEED_D), offset=heg_chk)
    fb.label(tgt_ok)
    ov, hit = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_RESP), fb.dyn(us)), _uid('ldr')
    fb.op('JNull', reg=ov, offset=heg_chk)
    resp = b.cast(ov, 'String')
    for nm in LEAD_RESP:
        fb.op('JEq', a=b.call('String.__compare', resp, fb.dyn(fb.string(nm))), b=zero, offset=hit)
    fb.op('JAlways', offset=heg_chk)
    fb.label(hit)
    fb.op('Mov', dst=rsp, src=fb.dyn(resp))
    fb.op('JAlways', offset=race_hit)
    fb.label(heg_chk)
    theirs = b.call('ent.Faction.getResource', they, b.const('i32', 7))
    fb.op('JSLt', a=theirs, b=b.const('f64', LATE_HEG * LATE_KEEP), offset=end)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', us, b.const('i32', 7)), b=theirs, offset=end)
    fb.op('Bool', dst=rac, value=True)
    fb.label(race_hit)
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, ROUTE_NAME), fb.dyn(they))
    rnone, rgot = _uid('ldz'), _uid('ldw')
    fb.op('JNull', reg=rv, offset=rnone)
    fb.op('Mov', dst=rt, src=fb.dyn(b.cast(rv, 'String')))
    fb.op('JAlways', offset=rgot)
    fb.label(rnone)
    fb.op('JFalse', cond=rac, offset=rgot)
    fb.op('Mov', dst=rt, src=fb.dyn(fb.string('heg')))
    fb.label(rgot)
    # Treaties: peace / safety / mixed treaty bundles stay with rules/peace.py and vanilla; pure economic / diplomatic
    # agreements (Trade / Research / Political) with a gated leader or late racer are refused here.
    k = fb.reg(cx.t('i32'))
    has_t = _false(fb, cx)
    agr_fed = _nul(fb, cx.t('String'))
    for side in ('sendRes', 'receiveRes'):
        tl, skip = fb.get(trd, side, 'treaties', 'length'), _uid('ldt')
        fb.op('JNull', reg=tl, offset=skip)
        fb.op('SafeCast', dst=k, src=tl)
        fb.op('JSLte', a=k, b=zero, offset=skip)
        fb.op('Bool', dst=has_t, value=True)
        tx = b.call('$Std.string', fb.get(trd, side, 'treaties'))
        fb.op('JNull', reg=tx, offset=end)
        aok = _uid('lda')
        for anm in FEED_AGREEMENTS:
            anx = _uid('ldm')
            fb.op('JNotEq', a=b.call('String.__compare', tx, fb.dyn(fb.string(f'[{anm}]'))), b=zero, offset=anx)
            fb.op('Mov', dst=agr_fed, src=fb.string(anm))
            fb.op('JAlways', offset=aok)
            fb.label(anx)
        fb.op('JAlways', offset=end)
        fb.label(aok)
        fb.label(skip)
    noagr = _uid('ldna')
    fb.op('JFalse', cond=has_t, offset=noagr)
    fb.op('Mov', dst=fed, src=fb.dyn(agr_fed))
    fb.op('JAlways', offset=found)
    fb.label(noagr)
    gt = b.call('$Std.string', fb.get(trd, give, 'list'))
    fb.op('JNull', reg=gt, offset=end)
    for res in FEED_RES:  # any tradable resource we give a gated leader or late racer (matches 125941 / 120413: Intel & Plascrete)
        nx = _uid('ldp')
        fb.op('JSLt', a=_has_res(fb, b, cx, gt, res, nd), b=zero, offset=nx)
        fb.op('Mov', dst=fed, src=fb.dyn(fb.string(res)))
        fb.op('JAlways', offset=found)
        fb.label(nx)
    fb.op('JAlways', offset=end)
    fb.label(found)
    # what we get closes our own deficit: Spice while a tax falls due within LEAD_TAX_D days and the stock is under its cost
    # (the shortage vanilla's own contract guard reads; no other resource has a dated shortage in any row we read)
    sx = b.call('$Std.string', fb.get(trd, get, 'list'))
    fb.op('JNull', reg=sx, offset=nod)
    fb.op('JSLt', a=_has_res(fb, b, cx, sx, 'Spice', nd), b=zero, offset=nod)
    cm = b.call('ent.Faction.get_contractManager', us)
    fb.op('JNull', reg=cm, offset=nod)
    rem = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=rem, a=b.call('logic.faction.Contracts.getNextContractDate', cm), b=b.field(_state(fb, b, cx), 'time'))
    fb.op('JSGt', a=rem, b=b.const('f64', LEAD_TAX_D * DAY), offset=nod)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', us, b.const('i32', 0)),
          b=b.call('ent.Faction.getCurrentContractCost', us), offset=nod)
    fb.op('Bool', dst=dfc, value=True)
    fb.op('JAlways', offset=end)
    fb.label(nod)
    fb.op('Bool', dst=deny, value=True)
    fb.label(end)


def _lead_state(fb, cx):
    """(deny, dfc, fed, rt, rsp) registers for `_leader_gate`, all written."""
    return (_false(fb, cx), _false(fb, cx), *(_nul(fb, cx.t('dyn')) for _ in range(3)))


def _log_lead(fb, b, cx, helpers, act, us, they, st, ot):
    """`dlead` row when the deal funded the leader (`fed` set): the verdict (dn 1 = refused), what it fed, the leader's
    route, our response and dfc (1 = allowed: it closes our own Spice shortage)."""
    deny, dfc, fed, rt, rsp = st
    skip = _uid('dlx')
    fb.op('JNull', reg=fed, offset=skip)
    _log_ev(fb, b, cx, helpers, 'dlead', [('f', fb.get(us, 'kind')), ('to', fb.get(they, 'kind')), ('act', act), ('dn', deny),
                                          ('fed', fed), ('rt', rt), ('rsp', rsp), ('dfc', dfc), ('ot', ot)])
    fb.label(skip)


def _chk_items(fb, b, cx, side, dst):
    """dst (Dyn) = HTrade.getItemCount of side `side` of the trade (register 1), the count implSendTrade compares with
    constant 236; left null when the side is null."""
    skip = _uid('cki')
    r = fb.get(1, side)
    fb.op('JNull', reg=r, offset=skip)
    fb.op('Mov', dst=dst, src=fb.dyn(b.call('$HTrade.getItemCount', r)))
    fb.label(skip)


def _chk_unlock(fb, b, cx, fac, dst):
    """dst (Dyn) = mask of CHK_TREATIES that faction `fac` has unlocked (Entity.hasUnlocked(ETTreaty(id)), the check
    implSendTrade makes on the sender); left null when fac is null."""
    no = _uid('cku')
    fb.op('JNull', reg=fac, offset=no)
    ent = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ent, src=fac)
    et = cx.code.types[cx.fn('ent.Entity.hasUnlocked').type.value].definition.args[1].value
    cons = cx.code.types[et].definition.constructs
    k = [c.name.resolve(cx.code) for c in cons].index('ETTreaty')
    if [p.value for p in cons[k].params] != [cx.t('String')]:
        raise ValueError('dipobs: ETTreaty takes one String')
    m = _const_i32(fb, cx, 0)
    for i, nm in enumerate(CHK_TREATIES):
        skip = _uid('ckv')
        kind = fb.reg(et)
        fb.op('MakeEnum', dst=kind, construct=k, args=[fb.string(nm)])
        fb.op('JFalse', cond=b.call('ent.Entity.hasUnlocked', ent, kind), offset=skip)
        fb.op('Add', dst=m, a=m, b=_const_i32(fb, cx, 1 << i))
        fb.label(skip)
    fb.op('Mov', dst=dst, src=fb.dyn(m))
    fb.label(no)


def _chk_tradable(fb, b, cx, fac, other, dst):
    """dst (Dyn) = mask of CHK_RES that `fac` may trade with `other` (the ids in Faction.getTradableResources, which
    implSendTrade matches every listed resource against: a miss is Invalid); left null when either is null. The result
    array is the faction's scratch array, scanned at once."""
    no, lp = _uid('ckt'), _uid('ckl')
    for r_ in (fac, other):
        fb.op('JNull', reg=r_, offset=no)
    arr = b.call('ent.Faction.getTradableResources', fac, other)
    fb.op('JNull', reg=arr, offset=no)
    n = b.field(arr, 'length')
    m = _const_i32(fb, cx, 0)
    i = _const_i32(fb, cx, 0)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset='%s_e' % lp)
    e = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lp)
    idr = fb.get(e, 'id')
    fb.op('JNull', reg=idr, offset=lp)
    s = b.call('$Std.string', idr)
    for j, nm in enumerate(CHK_RES):
        nx = _uid('ckn')
        fb.op('JNotEq', a=b.call('String.__compare', s, fb.dyn(fb.string(nm))), b=b.const('i32', 0), offset=nx)
        fb.op('Add', dst=m, a=m, b=_const_i32(fb, cx, 1 << j))
        fb.op('JAlways', offset=lp)
        fb.label(nx)
    fb.op('JAlways', offset=lp)
    fb.label('%s_e' % lp)
    fb.op('Mov', dst=dst, src=fb.dyn(m))
    fb.label(no)


def _chk_facts(fb, b, cx, sf, rf, ck, ht):
    """Facts behind a local refusal of a send that carries a treaty (row `dchk`; run in its own trap, before the
    original). ht (bool) = either side lists a treaty (the row is logged only then); ck[ic / ir] = item count per side,
    uks / ukr = treaties the sender / receiver has unlocked, tds / tdr = resources the sender / receiver may trade with
    the other, ad = the sender's active draft (reg 0 `activeTrade`) is this trade's own object: -1 none, 0 another
    draft, 1 this one (compared by the identity of the sender's give list), mo = 1 when the TradeManager (reg 0) belongs
    to the sending faction. Nothing here writes game state."""
    end = _uid('ckx')
    zero = b.const('i32', 0)
    k = fb.reg(cx.t('i32'))
    for side in ('sendRes', 'receiveRes'):
        tl, skip = fb.get(1, side, 'treaties', 'length'), _uid('ckh')
        fb.op('JNull', reg=tl, offset=skip)
        fb.op('SafeCast', dst=k, src=tl)
        fb.op('JSLte', a=k, b=zero, offset=skip)
        fb.op('Bool', dst=ht, value=True)
        fb.label(skip)
    fb.op('JFalse', cond=ht, offset=end)
    _chk_items(fb, b, cx, 'sendRes', ck['ic'])
    _chk_items(fb, b, cx, 'receiveRes', ck['ir'])
    _chk_unlock(fb, b, cx, sf, ck['uks'])
    _chk_unlock(fb, b, cx, rf, ck['ukr'])
    _chk_tradable(fb, b, cx, sf, rf, ck['tds'])
    _chk_tradable(fb, b, cx, rf, sf, ck['tdr'])
    ad = _const_i32(fb, cx, -1)
    act, nad = fb.get(0, 'activeTrade'), _uid('cka')
    fb.op('JNull', reg=act, offset=nad)
    fb.op('Mov', dst=ad, src=zero)
    mine, own = fb.get(1, 'sendRes', 'list'), fb.get(act, 'sendRes', 'list')
    fb.op('JNull', reg=mine, offset=nad)
    fb.op('JNull', reg=own, offset=nad)
    fb.op('JNotEq', a=b.cast(mine, 'hl.types.ArrayObj'), b=b.cast(own, 'hl.types.ArrayObj'), offset=nad)
    fb.op('Mov', dst=ad, src=_const_i32(fb, cx, 1))
    fb.label(nad)
    fb.op('Mov', dst=ck['ad'], src=fb.dyn(ad))
    mo, nmo = _const_i32(fb, cx, 0), _uid('ckm')
    ow = _faction(fb, b, fb.get(0, 'owner'))
    fb.op('JNull', reg=ow, offset=nmo)
    fb.op('JNotEq', a=ow, b=sf, offset=nmo)
    fb.op('Mov', dst=mo, src=_const_i32(fb, cx, 1))
    fb.label(nmo)
    fb.op('Mov', dst=ck['mo'], src=fb.dyn(mo))
    fb.label(end)


def build_dip_send(cx, helpers, new_ids):
    """Wrapper of TradeManager.sendTrade(trade, style) -> `dsend` (module doc)."""
    from rules.tradepledge import emit_dip_send_auth
    tid, args, ret_t, fb, b = _shell(cx, SEND)
    sf, rf = _nul(fb, cx.t('ent.Faction')), _nul(fb, cx.t('ent.Faction'))
    st0, st1 = _nul(fb, cx.t('String')), _nul(fb, cx.t('String'))
    hold = _holders(fb, cx)
    cost, tcost = _nul(fb, cx.t('dyn')), _nul(fb, cx.t('dyn'))
    res = fb.reg(ret_t)
    g = fb.try_()
    fb.op('Mov', dst=sf, src=_faction(fb, b, fb.get(1, 'sendRes', 'object')))
    fb.op('Mov', dst=rf, src=_faction(fb, b, fb.get(1, 'receiveRes', 'object')))
    _status(fb, b, cx, st0, sf, rf)
    _terms(fb, helpers, hold, 1)
    _context(fb, b, cx, hold, sf)
    fb.op('JNull', reg=2, offset='ds_nc')
    fb.op('Mov', dst=cost, src=_text(fb, helpers, b.call('logic.TradeManager.getProposeCost', 0, 1, 2)))
    # the pact's own treaty cost, charged on top of the force cost when the offer carries a Non-aggression Pact (the engine
    # adds it to the total, rules/pairs.py `_pact_quote`): the Influence a review needs to read the whole price
    fb.op('JNull', reg=sf, offset='ds_nc')
    fb.op('JNull', reg=rf, offset='ds_nc')
    fb.op('Mov', dst=tcost, src=_text(fb, helpers, b.call('$HDiplomacy.getTreatyCosts', fb.string('ImproveRelations'), sf, rf)))
    fb.label('ds_nc')
    fb.end_try(g)
    ck = {k: _nul(fb, cx.t('dyn')) for k in CHK_KEYS}  # `dchk` facts, read before the original (module doc)
    ht = _false(fb, cx)
    g5 = fb.try_()
    _chk_facts(fb, b, cx, sf, rf, ck, ht)
    fb.end_try(g5)
    lead = _lead_state(fb, cx)  # the offer would fund the leader our response targets: not sent (module doc)
    g3 = fb.try_()
    _leader_gate(fb, b, cx, sf, rf, 1, 'sendRes', 'receiveRes', lead[0], lead[2], lead[3], lead[4], lead[1])
    emit_dip_send_auth(fb, b, cx, sf, rf, 1, lead[0])
    fb.end_try(g3)
    fb.op('JFalse', cond=lead[0], offset='ds_orig')
    _make_reason(fb, cx, SEND, LEAD_REFUSE, res, fb.string('leader'))  # CannotProposeToFaction(String)
    fb.op('JAlways', offset='ds_log')
    fb.label('ds_orig')
    _call_orig(fb, res, tid, len(args))
    fb.label('ds_log')
    g2 = fb.try_()
    _status(fb, b, cx, st1, sf, rf)
    ri = _result(fb, cx, res)
    _log_ev(fb, b, cx, helpers, 'dsend', [('f', fb.get(sf, 'kind')), ('to', fb.get(rf, 'kind')), ('r', ri),
                                          ('stl', 2), ('ot', fb.get(1, 'time')),
                                          *((k, hold[k]) for k in TERMS), ('cost', cost), ('tc', tcost), ('st0', st0), ('st1', st1),
                                          ('gr', hold['gr']), ('gt', hold['gt'])])
    _log_lead(fb, b, cx, helpers, 'send', sf, rf, lead, fb.get(1, 'time'))
    fb.op('JFalse', cond=ht, offset='ds_nochk')  # a send that carries a treaty: why a local refusal could happen
    _log_ev(fb, b, cx, helpers, 'dchk', [('f', fb.get(sf, 'kind')), ('to', fb.get(rf, 'kind')), ('r', ri),
                                         ('ot', fb.get(1, 'time')), *((k, ck[k], 'int') for k in CHK_KEYS)])
    fb.label('ds_nochk')
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_dip_answer(cx, helpers, new_ids, act):
    """Wrapper of TradeManager.confirmTrade / refuseTrade / cancelTrade(from) -> `dans` act confirm | refuse | cancel
    (module doc); a cancel has no exp."""
    from rules.tradepledge import emit_dip_answer_auth, emit_dip_answer_rcpt
    tid, args, ret_t, fb, b = _shell(cx, {'confirm': CONFIRM, 'refuse': REFUSE, 'cancel': CANCEL}[act])
    af, sf = _nul(fb, cx.t('ent.Faction')), _nul(fb, cx.t('ent.Faction'))  # the receiver (us), the sender (from)
    st0, st1 = _nul(fb, cx.t('String')), _nul(fb, cx.t('String'))
    hold = _holders(fb, cx)
    trd, ot, stl = _nul(fb, cx.t('dyn')), _nul(fb, cx.t('dyn')), _nul(fb, cx.t('dyn'))
    age, exp = _zero(fb, b, cx), _false(fb, cx)
    res = fb.reg(ret_t)
    res2 = _nul(fb, ret_t)  # the refusal of a failed confirm (below)
    nofr, one = _const_i32(fb, cx, -1), _const_i32(fb, cx, 1)  # fr of an ordinary row; EReason Success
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

    def log(row_act, why, rr, fr):  # the `dans` row (+ `dlead`) of the answer that was given (rr its result)
        g2 = fb.try_()
        _status(fb, b, cx, st1, af, sf)
        ri = _result(fb, cx, rr)
        _log_ev(fb, b, cx, helpers, 'dans', [('f', fb.get(af, 'kind')), ('from', fb.get(sf, 'kind')), ('act', row_act),
                                             ('why', why), ('fr', fr),
                                             ('r', ri), ('stl', stl), ('ot', ot), ('age%', age), ('exp', exp),
                                             *((k, hold[k]) for k in TERMS), ('st0', st0), ('st1', st1),
                                             ('gr', hold['gr']), ('gt', hold['gt'])])
        if act == 'confirm' and why != 'confirm':
            _log_lead(fb, b, cx, helpers, 'answer', af, sf, lead, ot)
        skip = _uid('dpa')
        emit_dip_answer_rcpt(fb, b, cx, sf, af, trd, ot, row_act, why, ri, one, exp, skip)
        if row_act != 'cancel':  # post the answer for the sender's `tsettle` (rules/trade.py): a confirm that did not settle posts nothing
            if row_act == 'confirm':
                fb.op('JNotEq', a=ri, b=one, offset=skip)
            fb.op('JNull', reg=sf, offset=skip)
            fb.op('JNull', reg=af, offset=skip)
            b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, T_ANS), fb.dyn(sf),
                   fb.dyn(fb.string('accepted' if row_act == 'confirm' else 'declined')))
            b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, T_ANSF), fb.dyn(sf), fb.dyn(af))
            if row_act == 'confirm' and 'rep_delta' in helpers:
                rsk = _uid('rtrd')
                fb.op('JNull', reg=stl, offset=rsk + 'go')
                fb.op('JEq', a=b.call('String.__compare', fb.string('ForcePeace'), fb.dyn(b.call('$Std.string', stl))),
                      b=b.const('i32', 0), offset=rsk)
                fb.label(rsk + 'go')
                rbf = _false(fb, cx)
                rv = fb.reg(cx.t('void'))
                fb.op('Call4', dst=rv, fun=helpers['rep_delta'], arg0=af, arg1=sf, arg2=b.const('f64', 10), arg3=rbf)
                fb.op('Call4', dst=rv, fun=helpers['rep_delta'], arg0=sf, arg1=af, arg2=b.const('f64', 10), arg3=rbf)
                fb.label(rsk)
        fb.label(skip)
        fb.end_try(g2)

    if act == 'confirm':  # an acceptance that would fund the leader our response targets is the vanilla refusal instead
        lead = _lead_state(fb, cx)
        g3 = fb.try_()
        fb.op('JNull', reg=trd, offset='da_nolead')
        _leader_gate(fb, b, cx, af, sf, trd, 'receiveRes', 'sendRes', lead[0], lead[2], lead[3], lead[4], lead[1])
        emit_dip_answer_auth(fb, b, cx, af, sf, trd, lead[0])
        fb.label('da_nolead')
        fb.end_try(g3)
        fb.op('JFalse', cond=lead[0], offset='da_orig')
        fb.op('Mov', dst=res, src=b.call('logic.TradeManager.refuseTrade', 0, 1))
        log('refuse', 'lead', res, nofr)
        fb.op('JAlways', offset='ret')
        fb.label('da_orig')
    _call_orig(fb, res, tid, len(args))
    log(act, 'orig', res, nofr)
    if act == 'confirm':
        # a confirm the engine could not settle (Invalid: an agent no longer captured; MissingResources) leaves the
        # request pending, so vanilla confirms it again every tick until it expires and the sender's escrow stays
        # held: refuse it now (vanilla's refusal, refund included). The confirm's own result stays the caller's.
        fb.op('JNull', reg=trd, offset='ret')
        rc = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=rc, src=one)  # a failed read leaves Success: no refusal
        g4 = fb.try_()
        if VANILLA_FACTIONS:
            fb.op('JNull', reg=af, offset='dc_chk')
            vanilla_gate(fb, b, af, 'dc_end')  # rules/vgate.py: vanilla leaves failed confirm as-is (rc stays one -> no refuse/log)
            fb.label('dc_chk')
        fb.op('Mov', dst=rc, src=_result(fb, cx, res))
        fb.op('JEq', a=rc, b=one, offset='dc_end')
        fb.op('Mov', dst=res2, src=b.call('logic.TradeManager.refuseTrade', 0, 1))
        fb.label('dc_end')
        fb.end_try(g4)
        fb.op('JEq', a=rc, b=one, offset='ret')
        log('refuse', 'confirm', res2, rc)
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
    if 'rep_delta' in helpers:
        rbs = _uid('rbrk')
        fb.op('JNotEq', a=ri, b=_const_i32(fb, cx, 1), offset=rbs)
        rbt = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=rbt, value=True)
        fb.op('Call4', dst=fb.reg(cx.t('void')), fun=helpers['rep_delta'], arg0=3, arg1=2, arg2=b.const('f64', -20), arg3=rbt)
        fb.label(rbs)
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
    had_t = _false(fb, cx)
    res = fb.reg(ret_t)
    g = fb.try_()
    _status(fb, b, cx, st0, 1, 2)
    _context(fb, b, cx, hold, 1)
    for tnm in ('ImproveRelations', 'TradeAgreement', 'PoliticalAgreement', 'ResearchAgreement'):
        tsk = _uid('wht')
        fb.op('JFalse', cond=b.call('logic.state.DiplomacyManager.hasTreatyWith', 0, fb.string(tnm), 1, 2), offset=tsk)
        fb.op('Bool', dst=had_t, value=True)
        fb.label(tsk)
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
    g2 = fb.try_()
    _status(fb, b, cx, st1, 1, 2)
    ri = _result(fb, cx, res)
    _log_ev(fb, b, cx, helpers, 'dwar', [('f', fb.get(1, 'kind')), ('to', fb.get(2, 'kind')), ('r', ri), ('st0', st0),
                                         ('st1', st1), ('gr', hold['gr']), ('gt', hold['gt'])])
    if 'rep_war' in helpers:
        rws = _uid('rwar')
        fb.op('JNotEq', a=ri, b=_const_i32(fb, cx, 1), offset=rws)
        fb.op('Call3', dst=fb.reg(cx.t('void')), fun=helpers['rep_war'], arg0=1, arg1=2, arg2=had_t)
        fb.label(rws)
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
    if 'rep_treaty' in helpers:
        rts = _uid('rtrt')
        fb.op('JTrue', cond=re, offset=rts)
        fb.op('Call3', dst=fb.reg(cx.t('void')), fun=helpers['rep_treaty'], arg0=2, arg1=3, arg2=1)
        fb.label(rts)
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


def build_dip_stat(cx, helpers, new_ids):
    """Wrapper of State.setDiplomaticStatus(f1, f2, k, ..) -> `dstat`, one row per actual change of f1's status with f2
    (module doc). Registers 1 / 2 are f1 / f2 (0 is the State)."""
    tid, args, ret_t, fb, b = _shell(cx, STAT)
    st0, st1 = _nul(fb, cx.t('String')), _nul(fb, cx.t('String'))
    res = fb.reg(ret_t)
    g = fb.try_()
    _status(fb, b, cx, st0, 1, 2)
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
    g2 = fb.try_()
    _status(fb, b, cx, st1, 1, 2)
    fb.op('JNull', reg=st1, offset='dt_end')
    fb.op('JNull', reg=st0, offset='dt_log')
    fb.op('JEq', a=b.call('String.__compare', st0, fb.dyn(st1)), b=b.const('i32', 0), offset='dt_end')  # unchanged
    fb.label('dt_log')
    _log_ev(fb, b, cx, helpers, 'dstat', [('f', fb.get(1, 'kind')), ('to', fb.get(2, 'kind')), ('st0', st0), ('st1', st1)])
    fb.label('dt_end')
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_dip_observer(cx, helpers, new_ids):
    """Build the nine wrappers and point every direct call site of each original at its wrapper (module doc). Built
    last (like wind-fallback), so our own rules' calls (peace gate, fpeace, dmz, pguard, bkill) are observed too."""
    # confirm last: the campaign probe keeps the last build_dip_answer frame, which the tests read as confirm (the gate)
    pairs = [build_dip_send(cx, helpers, new_ids), build_dip_answer(cx, helpers, new_ids, 'cancel'),
             build_dip_answer(cx, helpers, new_ids, 'refuse'), build_dip_answer(cx, helpers, new_ids, 'confirm'),
             build_dip_war(cx, helpers, new_ids), build_dip_break(cx, helpers, new_ids),
             build_dip_treaty(cx, helpers, new_ids), build_dip_end(cx, helpers, new_ids), build_dip_stat(cx, helpers, new_ids)]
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
    names = {cx.fn(nm).findex.value: nm for nm in (SEND, CONFIRM, REFUSE, CANCEL, WAR, BREAK, START, END, STAT)}
    for core in (SEND, CONFIRM, REFUSE):
        if not n[cx.fn(core).findex.value]:
            raise ValueError(f'dip-observer: no direct call site of {core}')
    return {'dip-observer': sum(n.values()), **{f'dip:{names[t].rsplit(".", 1)[1]}': c for t, c in n.items()}}
