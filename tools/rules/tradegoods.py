"""Autonomous trade, the goods pass and the adviser's exact request (docs/AUTONOMOUS-DIPLOMACY.md section 2; rules/trade.py has the
need, the executor `aimod_texec` and the Spice-tax offer these share).

**Goods pass** (`aimod_tgood`, chain entry after the tick, every TR_GT s per faction; idle while the Spice tax holds a published
need (`tneed` map) or an offer is pending). One need at a time, the first short of: Influence below the published council reserve
(`inf_reserve`: council objective / war chest), then Solari, Plascrete, Intel below the faction's own goal band
(`ResourceManager.compareGoals` stockGoal < 0, a TR_NEED_GOAL lump). It publishes the record (map `tnds`: res, amt, dl 0, cq, own
`council` / `goal`, alt `wait` / `sell`; `tneed` act set when the resource changes, clear when it ends) and logs the decision as a
`tdec` variant with res / own. No-deal alternatives: `wait` (a goal is not dated: the next pass looks again, a refusal costs the
pair TR_RETRY), `sell` (Spice stock above TR_SELL_AT of the store's maximum is wasted by the cap: the part above the larger of 0.75
of the cap and TR_SELL_KEEP x the next tax is offered for the need, else for Solari), `none` rows `nopartner` `nogive` `dear`
(the concession exceeds TR_GOOD_W; a `tquote` row carries the full terms for an adviser's exact request). Authority is not a
tradable resource (the engine lists none for it): an Authority need can only be met by production, so it is never an ask. A
resource need is bought with the give of the lowest opportunity cost (Manpower is not tradable: data flag InitiallyTradable is unset and no Trade_TRes_Allow row names it, so it is never a give; a rich Solari stock asks the larger lump TR_NEED_RICH) (one resource, or two halves when one cannot cover it: the
executor's second give). With no need and no sale an agreement is offered alone (a treaty-only bundle, the same item on both
sides): the treaty whose `linkedResource` (data: Political Influence, Trade Solari; Research Knowledge has no prodGoals, so it is never sought: REVERSING "compareGoals on a resource with no goals") has its production under
the faction's goal band, unlocked for us, not active with the partner, Authority above TR_AUTH_MIN, no capture waiting on
Authority (`denial_need`) and not Authority-bound (`annexstamp.auth_bound`: a fresh Annex reserve above the Authority stock). Partner: every living faction except an at-war one, the leader our plan targets, a pair with an open
offer of the pair dispatcher or one tried within TR_RETRY, a pair the engine refuses; score = the partner's stock above the
floor we assume (TR_KEEP_*) x the acceptance estimate x 2 when we refused its offer within TR_CTR_TTL.

**Acceptance** (`_accept`, rules/trade.py): (accepted + prior x TR_ACC_N) / (accepted + refused + TR_ACC_N) over the pair's own
history (maps `tsc`, `trf`), prior 1 for an AI partner (the vanilla weight rule: it accepts what pays at least what it takes) and
0.5 for a human; a pending offer's silence counts half a refusal, a local validation failure nothing.

**Counter-offers** (`_ctr_store`, `_ctr_link`): an incoming offer we refuse through the engine (`tin`) makes its sender a candidate
for TR_CTR_TTL (maps `tcr`, `tco`); our fresh proposal to it (any pass) logs `tlink` (old = the refused offer's id, new = ours).
We never edit the other party's request.

**Adviser request** (`aimod_treq`, `proposeTrade`): `request_take` (goals.py), then shape (give <= 2, ask <= 1, treaties <= 1, the
terms exactly as written: no repricing), `maxAttempts` 1, a living counterpart that is not us, at war with us or the leader our plan
names, our Spice tax and Influence reserve kept, and the executor with no weight floor (the exact terms win over our preferences;
the engine and the partner still decide). Reports `sent` (link = the offer id, cost = what we give), `settled` / `refused` when the
send answered, or later from the tick's pending follow-up (map `tfn`); a refusal of the draft is `failed` / `blocked` with the
executor's reason. A treaty-only or pending-to-the-end offer stays `sent` until the request lapses.

**Vanilla's initiation** (`_no_start`): `Trading.checkSavingTrade / checkIntentionTrade / checkDumpTrade` (the only callers of
`doTrade`, called from `regularUpdate`) do nothing for a mod faction; a VANILLA_FACTIONS one reaches vanilla through the gate.
Saving (buy what we are short of), dump (sell a surplus) and the agreement choice are the goods pass; `requestTrade` (the forced
action) only shortens a delay nothing reads now.

Rows (docs/LOG-CONTRACT.md): `tneed` (variant res / own), `tdec` (variant res / own), `tquote`, `tlink`; the request's `greq`. Fails
safe: each section in a trap."""
from rules.common import *  # noqa: F401,F403
from rules.annexstamp import auth_bound
from rules.pairs import _pair_map, _reasons, ST_LEADER
from rules.councilobj import inf_reserve
from rules import reserve
from rules.pactkeep import war_intent
from rules.bkstate import (KIT_NEED, T_NEED, T_OT, T_SETTLE, T_ATT, T_PREM, T_WRATIO, T_NEEDS, T_CTR, T_GDKEY, T_FIN, T_NEEDAT,
                           V_RESP, V_TGT, SOON, SOON_D, LATE_HEG, LATE_KEEP, denial_need, plan_did)
from rules.dipobs import LEAD_RESP, SOON_FEED_D
from rules.trade import (war_trade_skip, C_BAD, C_BUSY, C_DRAFT, C_ITEMS, C_NODRAFT, C_TRADABLE, C_UNLOCK, C_WEIGHT, GIVES, KEEPS, _accept, _add,
                         _ceil_unit, _ctr_link, _f, _i, _mset, _nul, _unlocked, kit_extra, upkeep_free, atb_zero)
from rules.tradepledge import emit_trade_resv_res

AUTH_ROW = 6   # resource sheet row Authority (a treaty's proposal cost: 10)
RES_HEGEMONY = 7  # resource sheet row Hegemony (public scoreboard)
TREATY_FOR = (('Influence', 'PoliticalAgreement'), ('Solari', 'TradeAgreement'))  # treaty `linkedResource`
NEED_RES = ('Influence', 'Solari', 'Plascrete', 'Intel')
PC_SELL_MIN = 600.0   # Plascrete stock above which surplus may be sold to non-war partners
PC_SELL_KEEP = 450.0  # Plascrete stock retained when liquidating surplus (pc - 450)
PC_SELL_PROD = 35.0   # minimum net Plascrete production/day required to liquidate surplus
SELL_MIN_W = 300.0    # minimum deal receive-weight for non-Influence/non-kit goods deals (= 150 Solari-eq)
SELL_INF_HEAD = 70.0  # Influence headroom above inf_reserve required to liquidate surplus resources
LEAD_HEG_BAN = 10000.0  # #1 Hegemony rival threshold (>= 10k & ahead of us) blocked in goods pass
LEAD_CHOAM_BAN = 0.20   # #1 CHOAM rival share threshold (>= 20% & ahead of us) blocked in goods pass


def _goal(fb, b, cx, rm, cg, cgt, name, which):
    """i32 register: ret.<which> ('stockGoal' | 'prodGoal') of ResourceManager.compareGoals(name): -1 below the goal band, 0
    inside, >= 1 above (REVERSING "Goal scale")."""
    ret = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=ret)
    b.put(ret, 'stockGoal', b.const('i32', 0))
    b.put(ret, 'prodGoal', b.const('i32', 0))
    rd = fb.dyn(ret)
    rv = fb.reg(cgt[7])  # the `ret` parameter is a Virtual[prodGoal, stockGoal]: a bare dynobj there faults at the callee's SetField
    fb.op('ToVirtual', dst=rv, src=ret)
    nulls = [_nul(fb, tt) for tt in cgt[2:7]]
    ri = _i(fb, cx)
    fb.op('CallN', dst=ri, fun=cg.findex.value, args=[rm, fb.string(name), *nulls, rv])
    out = _i(fb, cx)
    fb.op('SafeCast', dst=out, src=fb.get(rd, which))
    return out


def _sol_reserved(fb, b, cx, fac, dst):
    """dst (f64) = non-negative Solari reserved in vanilla's ResourceManager (e.g. DeployMainBase sres=3000), else 0."""
    zero = b.const('f64', 0)
    fb.op('Mov', dst=dst, src=zero)
    skip = _uid('tsr')
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset=skip)
    rm = b.field(ctl, 'resourceManager')
    fb.op('JNull', reg=rm, offset=skip)
    fb.op('Mov', dst=dst, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, fb.string('Solari'),
                                     b.const('i32', -1)))
    fb.op('JSGte', a=dst, b=zero, offset=skip)
    fb.op('Mov', dst=dst, src=zero)
    fb.label(skip)


def _pick_give(fb, b, cx, fac, give, ex, needw, rsv, sres, gnm, gq):
    """gnm (String, null when none) / gq (f64) = the give of GIVES with the largest stock over its keep that covers `needw`
    (aimod_tgive), skipping the resource names in the String registers `ex` (null entries ignored). `sres` (f64) is
    vanilla's ResourceManager Solari reservation (e.g. DeployMainBase), excluded from outgoing Solari gives."""
    zero = b.const('f64', 0)
    fb.op('Null', dst=gnm)
    fb.op('Mov', dst=gq, src=zero)
    gbest, gu, sc, stk = _f(fb, cx), _f(fb, cx), _f(fb, cx), _f(fb, cx)
    fb.op('Mov', dst=gbest, src=zero)
    kx = _f(fb, cx)
    kit_extra(fb, b, cx, fac, kx)  # the kit preparer's Intel under its Defense Breaches quote is not a give
    for res_ in GIVES:
        nx = _uid('pgn')
        for e in ex:
            sk = _uid('pgs')
            fb.op('JNull', reg=e, offset=sk)
            fb.op('JEq', a=b.call('String.__compare', e, fb.string(res_)), b=b.const('i32', 0), offset=nx)
            fb.label(sk)
        extra = rsv if res_ == 'Influence' else (kx if res_ == 'Intel' else zero)
        if res_ in ('Solari', 'Plascrete'):   # what a waiting building pick holds (rules/reserve.py) is not a give
            extra = _f(fb, cx)
            reserve.held(fb, b, cx, fac, res_, extra)
            if res_ == 'Solari':              # vanilla ResourceManager reservations (e.g. DeployMainBase sres=3000) are not a give
                fb.op('Add', dst=extra, a=extra, b=sres)
        fb.op('CallN', dst=gu, fun=give, args=[fac, b.const('i32', TR_RES[res_]), b.const('f64', TR_WEIGHT[res_]),
                                               b.const('f64', KEEPS[res_]), extra, needw])
        fb.op('JSLt', a=gu, b=zero, offset=nx)
        fb.op('Mov', dst=stk, src=b.call('ent.Faction.getResource', fac, b.const('i32', TR_RES[res_])))
        if res_ == 'Solari':
            fb.op('Sub', dst=stk, a=stk, b=sres)
            nsc = _uid('pgsc')
            fb.op('JSGte', a=stk, b=zero, offset=nsc)
            fb.op('Mov', dst=stk, src=zero)
            fb.label(nsc)
        fb.op('SDiv', dst=sc, a=stk, b=b.const('f64', KEEPS[res_]))
        fb.op('JSLte', a=sc, b=gbest, offset=nx)
        fb.op('Mov', dst=gbest, src=sc)
        fb.op('Mov', dst=gq, src=gu)
        fb.op('Mov', dst=gnm, src=fb.string(res_))
        fb.label(nx)


def build_trade_goods(cx, helpers, stance, gap, give, execf):
    """aimod_tgood(mil, dt): the needs the Spice tax is not (module doc "Goods pass"): publish them, then one offer per pass."""
    names = _reasons(cx)
    succ = names.index('Success')
    cg = cx.fn('logic.ai.ResourceManager.compareGoals')
    cgt = [a.value for a in cx.code.types[cg.type.value].definition.args]
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zero, one = b.const('f64', 0), b.const('f64', 1)
    t, nmiss, nw, sellq, wsp, wsell, prem, keepr, aq0, askq, q = (_f(fb, cx) for _ in range(11))
    nres, nown, ncq, tname, lbl, sellnm = (fb.reg(cx.t('String')) for _ in range(6))
    nrow = _i(fb, cx)
    for r_ in (nmiss, nw, sellq):
        fb.op('Mov', dst=r_, src=zero)
    fb.op('Mov', dst=wsell, src=one)
    fb.op('Mov', dst=nrow, src=b.const('i32', 0))
    for r_ in (nres, tname):
        fb.op('Null', dst=r_)
    for r_ in (nown, ncq):
        fb.op('Mov', dst=r_, src=fb.string('-'))
    fb.op('Mov', dst=sellnm, src=fb.string('Spice'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _tick(fb, b, cx, t, TR_GT, 'end')
    tm = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm, offset='end')
    nm = _global_map(fb, b, cx, T_NEEDS)
    # the Spice tax owns its moment (its record lives while the tax is inside TR_WINDOW); a pending offer waits for its answer
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, T_NEED), fb.dyn(fac)), offset='end')
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, T_SETTLE), fb.dyn(fac))
    fb.op('JNull', reg=sv, offset='nopend')
    fb.op('JEq', a=b.call('String.__compare', b.cast(sv, 'String'), fb.dyn(fb.string('pending'))), b=b.const('i32', 0), offset='end')
    fb.label('nopend')
    rm = b.field(b.field(0, 'controller'), 'resourceManager')
    fb.op('JNull', reg=rm, offset='end')
    rsv, sres = _f(fb, cx), _f(fb, cx)
    inf_reserve(fb, b, cx, fac, rsv)
    _sol_reserved(fb, b, cx, fac, sres)
    # ---- needs: the first of NEED_RES (a published reserve, then the faction's own goals) that is short and not offered for within
    # TR_RETRY. The engine allows one send after another (one draft slot per trade manager, one open offer per target), so each short
    # need gets its offer in turn, one per pass; the stock the next read sees is after the escrow of the last.
    narec = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=narec, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, T_NEEDAT), fb.dyn(fac)))
    fb.op('JNotNull', reg=narec, offset='nar')
    nrr = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=nrr)
    _mset(fb, b, _global_map(fb, b, cx, T_NEEDAT), fac, nrr)
    fb.op('Mov', dst=narec, src=fb.dyn(nrr))
    fb.label('nar')
    held = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=held, value=False)
    for R in ('Influence', 'Kit') + NEED_RES[1:]:
        nx = _uid('gnx')
        m = _f(fb, cx)
        if R == 'Kit':
            # the kit preparer's Intel gap to the Defense Breaches quote (opsbrain/buying.py, map bckn): the Intel need of the
            # base kill, ahead of the goal needs; asked as Intel (the offered / retry marks below are Intel's)
            kg = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, KIT_NEED), fb.dyn(fac))
            fb.op('JNull', reg=kg, offset=nx)
            fb.op('SafeCast', dst=m, src=kg)
            fb.op('JSLte', a=m, b=zero, offset=nx)
            own, cq = 'kit', 'saving'
            R = 'Intel'
        elif R == 'Influence':
            fb.op('Sub', dst=m, a=rsv, b=b.call('ent.Faction.getResource', fac, b.const('i32', TR_RES[R])))
            fb.op('JSLte', a=m, b=zero, offset=nx)
            own, cq = 'council', 'ballot'
        else:
            sg = _goal(fb, b, cx, rm, cg, cgt, R, 'stockGoal')
            fb.op('JSGte', a=sg, b=b.const('i32', 0), offset=nx)
            fb.op('Mov', dst=m, src=b.const('f64', TR_NEED_GOAL[R]))
            if R in TR_NEED_RICH:  # idle Solari (over what a waiting pick or ResourceManager holds) buys the larger lump: the lack is the stock, not the money
                rs, rh = _f(fb, cx), _f(fb, cx)
                reserve.held(fb, b, cx, fac, 'Solari', rh)
                fb.op('Sub', dst=rs, a=b.call('ent.Faction.getResource', fac, b.const('i32', TR_RES['Solari'])), b=rh)
                fb.op('Sub', dst=rs, a=rs, b=sres)
                nrich = _uid('gnrich')
                fb.op('JSLt', a=rs, b=b.const('f64', TR_RICH_SOL), offset=nrich)
                fb.op('Mov', dst=m, src=b.const('f64', TR_NEED_RICH[R]))
                fb.label(nrich)
            own, cq = 'goal', 'saving'
        lastv, nrc = fb.get(narec, R), _uid('gnr')
        fb.op('JNull', reg=lastv, offset=nrc)
        lastf = _f(fb, cx)
        fb.op('SafeCast', dst=lastf, src=lastv)
        fb.op('Sub', dst=lastf, a=t, b=lastf)
        fb.op('JSGte', a=lastf, b=b.const('f64', TR_RETRY), offset=nrc)
        fb.op('Bool', dst=held, value=True)  # short, but offered for lately: the next need is looked at
        fb.op('JAlways', offset=nx)
        fb.label(nrc)
        fb.op('Mov', dst=nres, src=fb.string(R))
        fb.op('Mov', dst=nrow, src=b.const('i32', TR_RES[R]))
        fb.op('Mov', dst=nw, src=b.const('f64', TR_WEIGHT[R]))
        fb.op('Mov', dst=nmiss, src=m)
        fb.op('Mov', dst=nown, src=fb.string(own))
        fb.op('Mov', dst=ncq, src=fb.string(cq))
        fb.op('JAlways', offset='nfound')
        fb.label(nx)
    fb.label('nfound')
    # ---- surplus sale Influence headroom: keep inf_reserve + SELL_INF_HEAD unless buying Influence
    fb.op('JNull', reg=nres, offset='shead_chk')
    fb.op('JEq', a=b.call('String.__compare', nres, fb.string('Influence')), b=b.const('i32', 0), offset='shead_ok')
    fb.label('shead_chk')
    fb.op('Sub', dst=q, a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)), b=rsv)
    fb.op('JSLt', a=q, b=b.const('f64', SELL_INF_HEAD), offset='nopcsell')
    fb.label('shead_ok')
    # ---- the sale: Spice above the store's cap fraction is wasted by the cap, and beyond the next tax it buys the need
    sp, sprsv = _f(fb, cx), _f(fb, cx)
    fb.op('Mov', dst=sp, src=b.call('ent.Faction.getResource', fac, b.const('i32', 0)))
    emit_trade_resv_res(fb, b, cx, fac, 'Spice', sprsv)
    fb.op('Sub', dst=sp, a=sp, b=sprsv)
    mxd = b.call('ent.Faction.getMaxResStock', fac, fb.string('Spice'))
    fb.op('JNull', reg=mxd, offset='nosell')
    mx, flo, ko = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    fb.op('SafeCast', dst=mx, src=mxd)
    fb.op('JSLte', a=mx, b=zero, offset='nosell')
    fb.op('SDiv', dst=q, a=sp, b=mx)
    fb.op('JSLt', a=q, b=b.const('f64', TR_SELL_AT), offset='nosell')
    fb.op('Mul', dst=flo, a=mx, b=b.const('f64', 0.75))
    fb.op('Mul', dst=ko, a=b.call('ent.Faction.getCurrentContractCost', fac), b=b.const('f64', TR_SELL_KEEP))
    fb.op('JSGte', a=flo, b=ko, offset='sfl')
    fb.op('Mov', dst=flo, src=ko)
    fb.label('sfl')
    fb.op('Sub', dst=sellq, a=sp, b=flo)
    fb.op('JSGte', a=sellq, b=b.const('f64', TR_UNIT * 2), offset='sunit')
    fb.op('Mov', dst=sellq, src=zero)
    fb.op('JAlways', offset='nosell')
    fb.label('sunit')
    fb.op('SDiv', dst=q, a=sellq, b=b.const('f64', TR_UNIT))
    fb.op('ToSFloat', dst=sellq, src=b.to_int(q))
    fb.op('Mul', dst=sellq, a=sellq, b=b.const('f64', TR_UNIT))
    fb.label('nosell')
    # ---- surplus Plascrete sale: when pc > 600 and pcn >= 35 (and no Spice sale / not asking for Plascrete),
    # offer pc - 450 to non-war partners for Solari (e.g. Base #2 saving) or Intel (when KIT_NEED > 0)
    fb.op('JSGt', a=sellq, b=zero, offset='nopcsell')
    fb.op('JNull', reg=nres, offset='pc_chk')
    fb.op('JEq', a=b.call('String.__compare', nres, fb.string('Plascrete')), b=b.const('i32', 0), offset='nopcsell')
    fb.label('pc_chk')
    pc_, pcr_, pcn_ = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    fb.op('Mov', dst=pc_, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_PLASCRETE)))
    emit_trade_resv_res(fb, b, cx, fac, 'Plascrete', pcr_)
    fb.op('Sub', dst=pc_, a=pc_, b=pcr_)
    reserve.held(fb, b, cx, fac, 'Plascrete', pcr_)
    fb.op('Sub', dst=pc_, a=pc_, b=pcr_)
    fb.op('JSLte', a=pc_, b=b.const('f64', PC_SELL_MIN), offset='nopcsell')
    fb.op('Mov', dst=pcn_, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_PLASCRETE)))
    fb.op('JSLt', a=pcn_, b=b.const('f64', PC_SELL_PROD), offset='nopcsell')
    fb.op('Sub', dst=sellq, a=pc_, b=b.const('f64', PC_SELL_KEEP))
    fb.op('JSGte', a=sellq, b=b.const('f64', TR_UNIT * 2), offset='pcunit')
    fb.op('Mov', dst=sellq, src=zero)
    fb.op('JAlways', offset='nopcsell')
    fb.label('pcunit')
    fb.op('SDiv', dst=q, a=sellq, b=b.const('f64', TR_UNIT))
    fb.op('ToSFloat', dst=sellq, src=b.to_int(q))
    fb.op('Mul', dst=sellq, a=sellq, b=b.const('f64', TR_UNIT))
    fb.op('Mov', dst=sellnm, src=fb.string('Plascrete'))
    fb.label('nopcsell')
    fb.op('JNotNull', reg=nres, offset='nheld')  # every short need was offered for lately and nothing is for sale: wait
    fb.op('JFalse', cond=held, offset='nheld')
    fb.op('JSLte', a=sellq, b=zero, offset='end')
    fb.label('nheld')
    # ---- the published record: one per faction, refreshed every pass, logged when its resource changes, cleared when it ends
    nlast = b.call('haxe.ds.ObjectMap.get', nm, fb.dyn(fac))
    fb.op('JNotNull', reg=nres, offset='npub')
    fb.op('JNull', reg=nlast, offset='tdet')  # no need and none published
    b.call('haxe.ds.ObjectMap.remove', nm, fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'tneed', [('f', fb.get(fac, 'kind')), ('act', 'clear'), ('res', '-'), ('own', '-'), ('amt', zero),
                                          ('cq', '-'), ('alt', '-'), ('vd', plan_did(fb, b, cx, fac))])
    fb.op('JAlways', offset='tdet')
    fb.label('npub')
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    alt = fb.reg(cx.t('String'))
    fb.op('Mov', dst=alt, src=fb.string('wait'))  # the no-deal plan of a goods need: delay, the goal is not dated
    fb.op('JSLte', a=sellq, b=zero, offset='nalt')
    fb.op('Mov', dst=alt, src=fb.string('sell'))
    fb.label('nalt')
    b.put(rec, 'res', nres)
    b.put(rec, 'amt', nmiss)
    b.put(rec, 'dl', zero)
    b.put(rec, 'cq', ncq)
    b.put(rec, 'own', nown)
    b.put(rec, 'alt', alt)
    b.put(rec, 't', t)
    chg = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=chg, value=True)
    fb.op('JNull', reg=nlast, offset='nchg')
    fb.op('Bool', dst=chg, value=False)
    old = fb.get(nlast, 'res')
    fb.op('JNull', reg=old, offset='nchg')
    fb.op('JEq', a=b.call('String.__compare', b.cast(old, 'String'), nres), b=b.const('i32', 0), offset='nchg2')
    fb.label('nchg')
    fb.op('Bool', dst=chg, value=True)
    fb.label('nchg2')
    _mset(fb, b, nm, fac, rec)
    fb.op('JFalse', cond=chg, offset='tdet')
    _log_ev(fb, b, cx, helpers, 'tneed', [('f', fb.get(fac, 'kind')), ('act', 'set'), ('res', nres), ('own', nown), ('amt', nmiss),
                                          ('cq', ncq), ('alt', alt), ('vd', plan_did(fb, b, cx, fac))])
    fb.label('tdet')
    # ---- nothing to buy or sell: an agreement whose linked resource's production is under its goal
    fb.op('JNotNull', reg=nres, offset='rmode')
    fb.op('JSGt', a=sellq, b=zero, offset='rmode')
    for L, tr in TREATY_FOR:
        nx = _uid('gtn')
        pg = _goal(fb, b, cx, rm, cg, cgt, L, 'prodGoal')
        fb.op('JSGte', a=pg, b=b.const('i32', 0), offset=nx)
        trs = fb.string(tr)
        _unlocked(fb, b, cx, fac, trs, nx)
        nfl = _uid('gtf')
        atb_zero(fb, b, cx, fac, ATTR_TREATY_COST_M, nfl)  # the charter's send cost is 0 (getTreatyCosts factor): no Authority to keep
        fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', AUTH_ROW)), b=b.const('f64', TR_AUTH_MIN), offset=nx)
        fb.label(nfl)
        nod = _uid('gtd')
        denial_need(fb, b, cx, fac, nod)  # a capture bound by Authority: the 10 + upkeep is not spent on an agreement
        fb.op('JAlways', offset=nx)
        fb.label(nod)
        nab = _uid('gta')
        upkeep_free(fb, b, cx, fac, None, nab)  # our own Jessica: no upkeep on any treaty of ours, only the 10 at the send (TR_AUTH_MIN above)
        auth_bound(fb, b, cx, fac, nab)  # Authority-bound (a fresh Annex reserve above the stock): the upkeep slows that Annex
        fb.op('JAlways', offset=nx)
        fb.label(nab)
        fb.op('Mov', dst=tname, src=trs)
        fb.op('Mov', dst=nown, src=fb.string('income'))
        fb.op('JAlways', offset='tfound')
        fb.label(nx)
    fb.op('JAlways', offset='end')
    fb.label('tfound')
    fb.label('rmode')
    # ---- the resource side: what we ask, and the unit weights
    askrow = _i(fb, cx)
    fb.op('Mov', dst=askrow, src=nrow)
    fb.op('JNotNull', reg=tname, offset='nsolari')
    fb.op('JNotNull', reg=nres, offset='nsolari')
    fb.op('Mov', dst=nres, src=fb.string('Solari'))  # a sale with no need asks for Solari
    fb.op('Mov', dst=askrow, src=b.const('i32', TR_RES['Solari']))
    fb.op('Mov', dst=nw, src=b.const('f64', TR_WEIGHT['Solari']))
    fb.label('nsolari')
    fb.op('Mov', dst=lbl, src=tname)
    fb.op('JNull', reg=tname, offset='lres')
    fb.op('JAlways', offset='lset')
    fb.label('lres')
    fb.op('Mov', dst=lbl, src=nres)
    fb.label('lset')
    fb.op('Mov', dst=keepr, src=b.const('f64', TR_KEEP_SOLARI))
    for R in NEED_RES:
        nx = _uid('gkp')
        fb.op('JNull', reg=nres, offset=nx)
        fb.op('JNotEq', a=b.call('String.__compare', nres, fb.string(R)), b=b.const('i32', 0), offset=nx)
        fb.op('Mov', dst=keepr, src=b.const('f64', KEEPS[R]))
        fb.label(nx)
    sr = b.field(st, 'spiceReport')
    fb.op('Mov', dst=wsp, src=one)
    fb.op('JNull', reg=sr, offset='gws')
    fb.op('Mul', dst=wsp, a=b.call('logic.state.SpiceReport.getRate', sr), b=_ratio(fb, b, 1.5))
    fb.op('Add', dst=wsp, a=wsp, b=one)
    fb.label('gws')
    fb.op('Mov', dst=wsell, src=wsp)
    fb.op('JNotEq', a=b.call('String.__compare', sellnm, fb.string('Plascrete')), b=b.const('i32', 0), offset='gwsp')
    fb.op('Mov', dst=wsell, src=b.const('f64', TR_WEIGHT['Plascrete']))
    fb.label('gwsp')
    fb.op('Mov', dst=prem, src=_ratio(fb, b, TR_PREM))
    _map_val(fb, b, cx, _global_map(fb, b, cx, T_PREM), fac, 'gpm', dst=prem)
    fb.label('gpm')
    gdm = _global_map(fb, b, cx, T_GDKEY)

    def decide(code, act, why, to=None, ask=None):
        """One `tdec` row per change of (code, resource) for the faction (variant with res / own)."""
        skip, nw_ = _uid('gdx'), _uid('gdn')
        key = _f(fb, cx)
        fb.op('ToSFloat', dst=key, src=nrow)
        fb.op('Mul', dst=key, a=key, b=b.const('f64', 100))
        fb.op('Add', dst=key, a=key, b=b.const('f64', code))
        old_ = b.call('haxe.ds.ObjectMap.get', gdm, fb.dyn(fac))
        fb.op('JNull', reg=old_, offset=nw_)
        of = _f(fb, cx)
        fb.op('SafeCast', dst=of, src=old_)
        fb.op('Sub', dst=of, a=of, b=key)
        fb.op('JSGt', a=of, b=_ratio(fb, b, 0.5), offset=nw_)
        fb.op('JSLt', a=of, b=_ratio(fb, b, -0.5), offset=nw_)
        fb.op('JAlways', offset=skip)
        fb.label(nw_)
        _mset(fb, b, gdm, fac, key)
        _log_ev(fb, b, cx, helpers, 'tdec', [('f', fb.get(fac, 'kind')), ('act', act), ('why', why),
                                             ('to', fb.get(to, 'kind') if to is not None else fb.dyn(fb.string('-'))),
                                             ('res', lbl), ('own', nown), ('amt', nmiss), ('ask', ask if ask is not None else zero),
                                             ('vd', plan_did(fb, b, cx, fac))])
        fb.label(skip)

    # ---- partners
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    pto, att = _pair_map(fb, b, cx, 'pto', fac), _pair_map(fb, b, cx, T_ATT, fac)
    cmap = _pair_map(fb, b, cx, T_CTR, fac)
    dm = b.field(st, 'diplomacy')
    bx = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=bx)
    best, bcap, cap, sc, acc = (_f(fb, cx) for _ in range(5))
    fb.op('Mov', dst=best, src=zero)
    fb.op('Mov', dst=bcap, src=zero)
    x = fb.reg(cx.t('ent.Faction'))
    xo = fb.reg(cx.t('ent.Object'))
    i, ri, stc = _i(fb, cx), _i(fb, cx), _i(fb, cx)
    # ---- public scoreboard leader ban: skip #1 Hegemony (>= 10k & ahead of us) and #1 CHOAM (>= 20% & ahead of us)
    heg_ban, choam_ban = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=heg_ban)
    fb.op('Null', dst=choam_ban)
    max_heg, max_ch, own_heg = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    fb.op('Mov', dst=max_heg, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_HEGEMONY)))
    fb.op('Mov', dst=own_heg, src=max_heg)
    fb.op('Mov', dst=max_ch, src=zero)
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset='lb_nm')
    fb.op('Mov', dst=max_ch, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, fac))
    fb.label('lb_nm')
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('lbl')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='lbe')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='lbl')
    fb.op('JEq', a=x, b=fac, offset='lbl')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='lbl')
    fb.op('Mov', dst=q, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_HEGEMONY)))
    fb.op('JSLte', a=q, b=max_heg, offset='lb_ch')
    fb.op('Mov', dst=max_heg, src=q)
    fb.op('Mov', dst=heg_ban, src=x)
    fb.label('lb_ch')
    fb.op('JNull', reg=mkt, offset='lbl')
    fb.op('Mov', dst=q, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, x))
    fb.op('JSLte', a=q, b=max_ch, offset='lbl')
    fb.op('Mov', dst=max_ch, src=q)
    fb.op('Mov', dst=choam_ban, src=x)
    fb.op('JAlways', offset='lbl')
    fb.label('lbe')
    fb.op('JSGte', a=max_heg, b=b.const('f64', LEAD_HEG_BAN), offset='lb_h1')
    fb.op('Null', dst=heg_ban)
    fb.label('lb_h1')
    fb.op('JSGte', a=max_ch, b=_ratio(fb, b, LEAD_CHOAM_BAN), offset='lb_c1')
    fb.op('Null', dst=choam_ban)
    fb.label('lb_c1')
    # ---- mirror dipobs.py `_leader_gate` (`dlead`): pre-exclude V_TGT and SOON (<= SOON_FEED_D) when V_RESP is in LEAD_RESP
    dlead_tgt, dlead_soon = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=dlead_tgt)
    fb.op('Null', dst=dlead_soon)
    ov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_RESP), fb.dyn(fac))
    fb.op('JNull', reg=ov, offset='dl_done')
    resp = b.cast(ov, 'String')
    for nm in LEAD_RESP:
        fb.op('JEq', a=b.call('String.__compare', resp, fb.string(nm)), b=b.const('i32', 0), offset='dl_hit')
    fb.op('JAlways', offset='dl_done')
    fb.label('dl_hit')
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=tv, offset='dl_sn')
    fb.op('Mov', dst=dlead_tgt, src=b.cast(tv, 'ent.Faction'))
    fb.label('dl_sn')
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, SOON), fb.dyn(st))
    fb.op('JNull', reg=sv, offset='dl_done')
    dv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, SOON_D), fb.dyn(st))
    fb.op('JNull', reg=dv, offset='dl_done')
    fb.op('SafeCast', dst=q, src=dv)
    fb.op('JSGt', a=q, b=b.const('f64', SOON_FEED_D), offset='dl_done')
    fb.op('Mov', dst=dlead_soon, src=b.cast(sv, 'ent.Faction'))
    fb.label('dl_done')
    chk_min = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=chk_min, value=False)
    fb.op('JNotNull', reg=tname, offset='cm_done')
    fb.op('JEq', a=b.call('String.__compare', nres, fb.string('Influence')), b=b.const('i32', 0), offset='cm_done')
    fb.op('JEq', a=b.call('String.__compare', nown, fb.string('kit')), b=b.const('i32', 0), offset='cm_done')
    fb.op('Bool', dst=chk_min, value=True)
    fb.label('cm_done')
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    gpsh, gpbs = _pair_map(fb, b, cx, 'psh', fac), _pair_map(fb, b, cx, 'pbs', fac)
    wskip = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=wskip, value=False)
    b.loop_head('gpl')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='gpe')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='gpl')
    fb.op('JEq', a=x, b=fac, offset='gpl')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='gpl')
    fb.op('Call2', dst=stc, fun=stance, arg0=fac, arg1=x)  # also rewrites the siege record `psh`
    fb.op('JEq', a=stc, b=b.const('i32', ST_LEADER), offset='gpl')
    fb.op('JEq', a=x, b=heg_ban, offset='gpl')
    fb.op('JEq', a=x, b=choam_ban, offset='gpl')
    fb.op('JEq', a=x, b=dlead_tgt, offset='gpl')
    fb.op('JEq', a=x, b=dlead_soon, offset='gpl')
    # mirror dipobs.py `_leader_gate` late-racer exclusion: skip any rival >= LATE_HEG * LATE_KEEP ahead of us
    fb.op('Mov', dst=q, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_HEGEMONY)))
    dl_ok = _uid('gdl')
    fb.op('JSLt', a=q, b=b.const('f64', LATE_HEG * LATE_KEEP), offset=dl_ok)
    fb.op('JSGt', a=q, b=own_heg, offset='gpl')
    fb.label(dl_ok)
    war_trade_skip(fb, b, cx, st, fac, x, gpsh, gpbs, t, 'gpl')  # at war is no skip (REVERSING "Trade at war"); a siege or a war decision is
    # surplus Plascrete liquidation: non-war partners only
    fb.op('JSLte', a=sellq, b=zero, offset='gp_nw')
    fb.op('JNotEq', a=b.call('String.__compare', sellnm, fb.string('Plascrete')), b=b.const('i32', 0), offset='gp_nw')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset='gpl')
    fb.label('gp_nw')
    pa, pb_, pc = _uid('gpa'), _uid('gpb'), _uid('gpc')
    a_ = _age(fb, b, cx, pto, x, t, pa, dst=q)
    fb.op('JSLte', a=a_, b=b.const('f64', PD_HOLD), offset='gpl')
    fb.label(pa)
    _age(fb, b, cx, att, x, t, pb_, dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', TR_RETRY), offset='gpl')
    fb.label(pb_)
    fb.op('Mov', dst=xo, src=x)
    fb.op('EnumIndex', dst=ri, value=b.call('logic.TradeManager.checkStartTrade', tm, xo))
    fb.op('JNotEq', a=ri, b=b.const('i32', succ), offset='gpl')
    fb.op('JNotNull', reg=tname, offset='gptr')
    fb.op('Sub', dst=cap, a=b.call('ent.Faction.getResource', x, askrow), b=keepr)  # the partner's stock above our guess of its floor
    fb.op('JSLte', a=cap, b=zero, offset='gpl')
    fb.op('JFalse', cond=chk_min, offset='gpsc')
    fb.op('Mul', dst=q, a=cap, b=b.const('f64', TR_SHARE))
    fb.op('Mul', dst=q, a=q, b=nw)
    fb.op('JSLt', a=q, b=b.const('f64', SELL_MIN_W), offset='gpl')
    fb.op('JAlways', offset='gpsc')
    fb.label('gptr')
    fb.op('JTrue', cond=b.call('logic.state.DiplomacyManager.hasTreatyWith', dm, tname, fac, x), offset='gpl')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset='gpl')  # an Agreement needs a Truce (GENERAL: Trade Agreement); resources do not
    gwi = _uid('gwi')
    war_intent(fb, b, cx, fac, x, gwi, t)  # rules/pactkeep.py: no agreement with a faction we mean to fight (tdec why war)
    fb.op('Bool', dst=wskip, value=True)
    fb.op('JAlways', offset='gpl')
    fb.label(gwi)
    fb.op('Mov', dst=cap, src=one)
    fb.label('gpsc')
    _accept(fb, b, cx, fac, x, acc)
    fb.op('Mul', dst=sc, a=cap, b=acc)
    _age(fb, b, cx, cmap, x, t, pc, dst=q)  # we refused its offer lately: a fresh proposal to it comes first
    fb.op('JSGt', a=q, b=b.const('f64', TR_CTR_TTL), offset=pc)
    fb.op('Mul', dst=sc, a=sc, b=b.const('f64', 2))
    fb.label(pc)
    fb.op('JSLte', a=sc, b=best, offset='gpl')
    fb.op('Mov', dst=best, src=sc)
    fb.op('Mov', dst=bx, src=x)
    fb.op('Mov', dst=bcap, src=cap)
    fb.op('JAlways', offset='gpl')
    fb.label('gpe')
    fb.op('JNotNull', reg=bx, offset='hasp')
    gnw = _uid('gnw')
    fb.op('JFalse', cond=wskip, offset=gnw)
    decide(6, 'none', 'war')  # every candidate agreement partner is one we mean to fight
    fb.op('JAlways', offset='end')
    fb.label(gnw)
    decide(1, 'none', 'nopartner')
    fb.op('JAlways', offset='end')
    fb.label('hasp')
    gnm, gnm2 = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    gq, gq2 = _f(fb, cx), _f(fb, cx)
    fb.op('Mov', dst=gq, src=zero)
    fb.op('Mov', dst=askq, src=zero)
    fb.op('Null', dst=gnm)
    fb.op('Null', dst=gnm2)
    fb.op('Mov', dst=gq2, src=zero)
    fb.op('JNotNull', reg=tname, offset='tsend')  # a treaty-only offer has no sizes
    # ---- the ask: the need (or what the sale is worth), up to a share of what the partner can spare
    sw_ = _f(fb, cx)
    fb.op('Mul', dst=sw_, a=nw, b=prem)
    fb.op('Mov', dst=aq0, src=nmiss)
    fb.op('JSLte', a=sellq, b=zero, offset='aq0ok')
    fb.op('Mul', dst=q, a=sellq, b=wsell)  # selling: what the surplus (Spice or Plascrete) is worth in the ask resource
    fb.op('SDiv', dst=q, a=q, b=sw_)
    fb.op('JSLte', a=nmiss, b=zero, offset='aqs')  # no need: the sale's worth; a smaller need: the need
    fb.op('JSLt', a=nmiss, b=q, offset='aq0ok')
    fb.label('aqs')
    fb.op('Mov', dst=aq0, src=q)
    fb.label('aq0ok')
    _ceil_unit(fb, b, cx, aq0, askq)
    fb.op('Mul', dst=q, a=bcap, b=b.const('f64', TR_SHARE))
    fb.op('JSLte', a=askq, b=q, offset='askok')
    fb.op('SDiv', dst=askq, a=q, b=b.const('f64', TR_UNIT))
    fb.op('ToSFloat', dst=askq, src=b.to_int(askq))
    fb.op('Mul', dst=askq, a=askq, b=b.const('f64', TR_UNIT))
    fb.label('askok')
    fb.op('JSLt', a=askq, b=b.const('f64', TR_UNIT), offset='ask_small')
    fb.op('JFalse', cond=chk_min, offset='askok2')
    fb.op('Mul', dst=q, a=askq, b=nw)
    fb.op('JSGte', a=q, b=b.const('f64', SELL_MIN_W), offset='askok2')
    fb.label('ask_small')
    decide(2, 'none', 'nopartner', bx, askq)
    fb.op('JAlways', offset='end')
    fb.label('askok2')
    # ---- what we give: the sale's Spice, else the resources over their keeps (one, or two when one cannot cover it)
    needw = _f(fb, cx)
    fb.op('Mul', dst=needw, a=askq, b=sw_)
    fb.op('JSLte', a=sellq, b=zero, offset='gbuy')
    fb.op('SDiv', dst=gq, a=needw, b=wsell)  # sold surplus (Spice or Plascrete) for the ask, at most the sale
    _ceil_unit(fb, b, cx, gq, gq)
    fb.op('JSLte', a=gq, b=sellq, offset='gsel')
    fb.op('Mov', dst=gq, src=sellq)
    fb.label('gsel')
    fb.op('Mov', dst=gnm, src=sellnm)
    fb.op('JAlways', offset='gdone')
    fb.label('gbuy')
    _pick_give(fb, b, cx, fac, give, [nres], needw, rsv, sres, gnm, gq)
    fb.op('JNotNull', reg=gnm, offset='gdone')
    half = _f(fb, cx)
    fb.op('Mul', dst=half, a=needw, b=b.const('f64', 0.5))
    _pick_give(fb, b, cx, fac, give, [nres], half, rsv, sres, gnm, gq)
    fb.op('JNull', reg=gnm, offset='nogive')
    _pick_give(fb, b, cx, fac, give, [nres, gnm], half, rsv, sres, gnm2, gq2)
    fb.op('JNotNull', reg=gnm2, offset='gdone')
    fb.label('nogive')
    decide(3, 'none', 'nogive', bx, askq)
    fb.op('JAlways', offset='end')
    fb.label('gdone')
    # ---- the concession is bounded by what the need is worth; an exact request of the adviser may go past it (`tquote`)
    fb.op('JSLte', a=sellq, b=zero, offset='bnd')
    fb.op('JAlways', offset='tsend')
    fb.label('bnd')
    fb.op('JSLte', a=needw, b=b.const('f64', TR_GOOD_W), offset='tsend')
    _log_ev(fb, b, cx, helpers, 'tquote', [('f', fb.get(fac, 'kind')), ('to', fb.get(bx, 'kind')), ('gv', gnm), ('gq', gq),
                                           ('gv2', gnm2), ('gq2', gq2), ('av', nres), ('aq', askq), ('qid', t), ('until', _add(fb, b, cx, t, TR_QUOTE_TTL)), ('vd', plan_did(fb, b, cx, fac))])
    decide(4, 'none', 'dear', bx, askq)
    fb.op('JAlways', offset='end')
    fb.label('tsend')
    # ---- send through the one executor; the pair is marked before the engine call
    _mset(fb, b, att, bx, t)
    code = _i(fb, cx)
    treaty_only = fb.reg(cx.t('String'))
    fb.op('Null', dst=treaty_only)
    fb.op('JNull', reg=tname, offset='xres')
    fb.op('CallN', dst=code, fun=execf, args=[fac, bx, treaty_only, zero, treaty_only, zero, tname, one, b.const('i32', 0), treaty_only, zero])
    fb.op('JAlways', offset='xdone')
    fb.label('xres')
    fb.op('CallN', dst=code, fun=execf, args=[fac, bx, gnm, gq, nres, askq, treaty_only, one, askrow, gnm2, gq2])
    fb.label('xdone')
    decide(5, 'offer', 'need', bx, askq)
    fb.op('JSLt', a=code, b=b.const('i32', 0), offset='nomark')  # an attempt the engine saw puts its need on the wait
    for R in NEED_RES:
        nx = _uid('gmk')
        fb.op('JNull', reg=nres, offset=nx)
        fb.op('JNotEq', a=b.call('String.__compare', nres, fb.string(R)), b=b.const('i32', 0), offset=nx)
        b.put(narec, R, t)
        fb.label(nx)
    fb.label('nomark')
    fb.op('JNotEq', a=code, b=b.const('i32', succ), offset='gfail')
    _ctr_link(fb, b, cx, helpers, fac, bx, t)
    fb.op('JAlways', offset='end')
    fb.label('gfail')
    # an attempt that never reached the partner (busy, someone else's draft, bad arguments) is not this pair's refusal
    for c_ in (C_BAD, C_BUSY, C_DRAFT):
        fb.op('JNotEq', a=code, b=b.const('i32', c_), offset=f'gfk{-c_}')
        b.call('haxe.ds.ObjectMap.remove', att, fb.dyn(bx))
        fb.op('JAlways', offset='end')
        fb.label(f'gfk{-c_}')
    fb.op('JNotEq', a=code, b=b.const('i32', C_WEIGHT), offset='end')
    wr = _f(fb, cx)
    fb.op('Mov', dst=wr, src=one)
    _map_val(fb, b, cx, _global_map(fb, b, cx, T_WRATIO), fac, 'gwr', dst=wr)
    fb.label('gwr')
    fb.op('Mul', dst=prem, a=prem, b=wr)
    fb.op('Mul', dst=prem, a=prem, b=_ratio(fb, b, 1.03))
    fb.op('JSLte', a=prem, b=b.const('f64', TR_PREM_MAX), offset='gpmok')
    fb.op('Mov', dst=prem, src=b.const('f64', TR_PREM_MAX))
    fb.label('gpmok')
    _mset(fb, b, _global_map(fb, b, cx, T_PREM), fac, prem)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def build_trade_request(cx, helpers, stance, gap, give, execf):
    """aimod_treq(mil, dt): the adviser's exact `proposeTrade` request (module doc "Request"): take it once, check it against the
    live game, send it through the executor, report each stage (`greq`)."""
    from rules.goals import request_report, request_take
    names = _reasons(cx)
    succ = names.index('Success')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zero, one = b.const('f64', 0), b.const('f64', 1)
    zi = b.const('i32', 0)
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = b.field(st, 'time')
    # ---- an offer that was pending (a human partner) and ended: report how
    rec0 = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=rec0, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'goalrq'), fb.dyn(fac)))
    fb.op('JNull', reg=rec0, offset='take')
    ph0 = fb.reg(cx.t('String'))
    fb.op('DynGet', dst=ph0, obj=rec0, field=cx.s('ph'))
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('sent'), ph0), b=zi, offset='take')
    a0 = fb.get(rec0, 'act')
    fb.op('JNull', reg=a0, offset='take')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('proposeTrade'), fb.get(a0, 'kind')), b=zi, offset='take')
    fin = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, T_FIN), fb.dyn(fac))
    fb.op('JNull', reg=fin, offset='take')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fin, 'String'), fb.dyn(fb.string('settled'))), b=zi, offset='fref')
    request_report(fb, b, cx, helpers, fac, rec0, 'settled')
    fb.op('JAlways', offset='fdn')
    fb.label('fref')
    request_report(fb, b, cx, helpers, fac, rec0, 'refused')
    fb.label('fdn')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, T_FIN), fb.dyn(fac))
    fb.label('take')
    rec, act = request_take(fb, b, cx, helpers, fac, 'proposeTrade', 'end')

    def stop(stage, why):
        request_report(fb, b, cx, helpers, fac, rec, stage, why=why)
        fb.op('JAlways', offset='end')

    gv1, gv2, av, tr, tos = (fb.reg(cx.t('String')) for _ in range(5))
    gq1, gq2, aq = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    for r_ in (gv1, gv2, av, tr, tos):  # `tos` is read after the parse trap on a path that skipped its write
        fb.op('Null', dst=r_)
    for r_ in (gq1, gq2, aq):
        fb.op('Mov', dst=r_, src=zero)
    ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ok, value=False)
    g2 = fb.try_()  # a shape the parse cannot read (a number where a list belongs) throws here
    fb.op('Mov', dst=tos, src=b.cast(fb.get(act, 'to'), 'String'))
    fb.op('JNull', reg=tos, offset='pend')
    for key, cap_, vs, qs in (('give', 2, (gv1, gv2), (gq1, gq2)), ('ask', 1, (av,), (aq,))):
        none_ = _uid('rqn')
        arr = fb.reg(cx.t('hl.types.ArrayDyn'))
        raw = fb.get(act, key)
        fb.op('JNull', reg=raw, offset=none_)
        fb.op('Mov', dst=arr, src=b.cast(raw, 'hl.types.ArrayDyn'))
        n = b.call('hl.types.ArrayDyn.get_length', arr)
        fb.op('JSGt', a=n, b=b.const('i32', cap_), offset='pend')
        for k in range(cap_):
            skip = _uid('rqk')
            fb.op('JSLte', a=n, b=b.const('i32', k), offset=skip)
            e = b.call('hl.types.ArrayDyn.getDyn', arr, b.const('i32', k))
            fb.op('JNull', reg=e, offset='pend')
            rs, qt = fb.get(e, 'res'), fb.get(e, 'qty')
            fb.op('JNull', reg=rs, offset='pend')
            fb.op('JNull', reg=qt, offset='pend')
            fb.op('Mov', dst=vs[k], src=b.cast(rs, 'String'))
            fb.op('SafeCast', dst=qs[k], src=qt)
            fb.label(skip)
        fb.label(none_)
    trl = fb.get(act, 'treaties')
    fb.op('JNull', reg=trl, offset='trn')
    tarr = fb.reg(cx.t('hl.types.ArrayDyn'))
    fb.op('Mov', dst=tarr, src=b.cast(trl, 'hl.types.ArrayDyn'))
    tn = b.call('hl.types.ArrayDyn.get_length', tarr)
    fb.op('JSGt', a=tn, b=b.const('i32', 1), offset='pend')
    fb.op('JSLte', a=tn, b=zi, offset='trn')
    te = b.call('hl.types.ArrayDyn.getDyn', tarr, zi)
    fb.op('JNull', reg=te, offset='pend')
    fb.op('Mov', dst=tr, src=b.cast(te, 'String'))
    fb.label('trn')
    fb.op('Bool', dst=ok, value=True)
    fb.label('pend')
    fb.end_try(g2)
    fb.op('JTrue', cond=ok, offset='parsed')
    stop('failed', 'shape')
    fb.label('parsed')
    # one attempt only: the request names how many it allows
    mxa = fb.get(act, 'maxAttempts')
    fb.op('JNull', reg=mxa, offset='mxok')
    mxi = _i(fb, cx)
    fb.op('SafeCast', dst=mxi, src=mxa)
    fb.op('JEq', a=mxi, b=b.const('i32', 1), offset='mxok')
    stop('blocked', 'attempts')
    fb.label('mxok')
    # the counterpart: a living faction of that kind, never us, not at war, not the leader our plan names
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    x = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=x)
    i, stc = _i(fb, cx), _i(fb, cx)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('rpl')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='rpe')
    c = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=c, offset='rpl')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fb.get(c, 'kind'), 'String'), tos), b=zi, offset='rpl')
    fb.op('Mov', dst=x, src=c)
    fb.label('rpe')
    fb.op('JNull', reg=x, offset='nopeer')
    fb.op('JNotEq', a=x, b=fac, offset='peerok')
    fb.label('nopeer')
    stop('blocked', 'target')
    fb.label('peerok')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='nopeer')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset='nowar')
    stop('blocked', 'war')
    fb.label('nowar')
    fb.op('Call2', dst=stc, fun=stance, arg0=fac, arg1=x)
    fb.op('JNotEq', a=stc, b=b.const('i32', ST_LEADER), offset='nolead')
    stop('blocked', 'leader')  # a deal that funds the leader our plan opposes is not made
    fb.label('nolead')
    # reserves: the Spice tax (the same gap the tick reads), the council Influence, and ResourceManager Solari (DeployMainBase)
    rsv, sres = _f(fb, cx), _f(fb, cx)
    inf_reserve(fb, b, cx, fac, rsv)
    _sol_reserved(fb, b, cx, fac, sres)
    for k, (gv, gq) in enumerate(((gv1, gq1), (gv2, gq2))):
        sk = _uid('rqs')
        fb.op('JNull', reg=gv, offset=sk)
        nsp = _uid('rqp')
        fb.op('JNotEq', a=b.call('String.__compare', gv, fb.string('Spice')), b=zi, offset=nsp)
        gx, neg = _f(fb, cx), _f(fb, cx)
        fb.op('Sub', dst=neg, a=zero, b=gq)
        fb.op('Call3', dst=gx, fun=gap, arg0=fac, arg1=neg, arg2=one)
        fb.op('JSLte', a=gx, b=zero, offset=sk)
        stop('blocked', 'reserve')
        fb.label(nsp)
        nin = _uid('rqi')
        fb.op('JNotEq', a=b.call('String.__compare', gv, fb.string('Influence')), b=zi, offset=nin)
        left = _f(fb, cx)
        fb.op('Sub', dst=left, a=b.call('ent.Faction.getResource', fac, b.const('i32', TR_RES['Influence'])), b=gq)
        fb.op('JSGte', a=left, b=rsv, offset=sk)
        stop('blocked', 'reserve')
        fb.label(nin)
        nsol = _uid('rqso')
        fb.op('JNotEq', a=b.call('String.__compare', gv, fb.string('Solari')), b=zi, offset=nsol)
        fb.op('JSLte', a=sres, b=zero, offset=sk)
        sleft = _f(fb, cx)
        fb.op('Sub', dst=sleft, a=b.call('ent.Faction.getResource', fac, b.const('i32', TR_RES['Solari'])), b=gq)
        fb.op('JSGte', a=sleft, b=sres, offset=sk)
        stop('blocked', 'reserve')
        fb.label(nsol)
        fb.label(sk)
    # ---- send: the pair is marked, the executor is the only path
    askrow = _i(fb, cx)
    fb.op('Mov', dst=askrow, src=zi)
    for R, row in TR_RES.items():
        nx = _uid('rqa')
        fb.op('JNull', reg=av, offset=nx)
        fb.op('JNotEq', a=b.call('String.__compare', av, fb.string(R)), b=zi, offset=nx)
        fb.op('Mov', dst=askrow, src=b.const('i32', row))
        fb.label(nx)
    _mset(fb, b, _pair_map(fb, b, cx, T_ATT, fac), x, t)
    code = _i(fb, cx)
    fb.op('CallN', dst=code, fun=execf, args=[fac, x, gv1, gq1, av, aq, tr, zero, askrow, gv2, gq2])
    fb.op('JNotEq', a=code, b=b.const('i32', succ), offset='rqfail')
    otd = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, T_OT), fb.dyn(fac))
    lk = _i(fb, cx)
    fb.op('Mov', dst=lk, src=zi)
    fb.op('JNull', reg=otd, offset='nolk')
    otf = _f(fb, cx)
    fb.op('SafeCast', dst=otf, src=otd)
    fb.op('Mov', dst=lk, src=b.to_int(otf))
    fb.label('nolk')
    request_report(fb, b, cx, helpers, fac, rec, 'sent', link=lk, cost=gq1)
    stl = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, T_SETTLE), fb.dyn(fac))
    fb.op('JNull', reg=stl, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(stl, 'String'), fb.dyn(fb.string('settled'))), b=zi, offset='rqnst')
    request_report(fb, b, cx, helpers, fac, rec, 'settled', link=lk, cost=gq1)
    fb.op('JAlways', offset='end')
    fb.label('rqnst')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(stl, 'String'), fb.dyn(fb.string('refused'))), b=zi, offset='end')
    request_report(fb, b, cx, helpers, fac, rec, 'refused', link=lk)  # pending (a human) or a treaty: the tick reports its end
    fb.op('JAlways', offset='end')
    fb.label('rqfail')
    for c_, stage, why in ((C_BUSY, 'blocked', 'busy'), (C_DRAFT, 'blocked', 'draft'), (C_TRADABLE, 'blocked', 'tradable'),
                           (C_UNLOCK, 'blocked', 'unlock'), (C_BAD, 'failed', 'terms'), (C_NODRAFT, 'failed', 'draft'),
                           (C_ITEMS, 'failed', 'items'), (C_WEIGHT, 'failed', 'weights')):
        nx = _uid('rqf')
        fb.op('JNotEq', a=code, b=b.const('i32', c_), offset=nx)
        stop(stage, why)
        fb.label(nx)
    stop('failed', 'engine')  # the engine's own refusal of the draft (an EReason of the item limits, a cost, a relationship)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def _no_start(cx, name, new_ids):
    """Redirect the one call of `name` (a Trading check, a method of no other arguments) in Trading.regularUpdate to a function that
    does nothing for a mod faction (a VANILLA_FACTIONS one still reaches vanilla through the gate)."""
    from rules.common import _redirect
    orig = cx.fn(name)
    args = [a.value for a in cx.code.types[orig.type.value].definition.args]
    fb = FB(cx, args, cx.code.types[orig.type.value].definition.ret.value, fun_type=orig.type.value)
    fb.op('Ret', ret=fb.reg(cx.t('void')))
    w = fb.build()
    new_ids.add(w)
    _redirect(cx, name, ['logic.ai.Trading.regularUpdate'], w, new_ids, arg=0, path=('@ai',))
    return w
