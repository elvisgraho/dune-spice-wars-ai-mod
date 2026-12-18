"""Landsraad council observer and the per-faction Governor finish estimate (docs/AI-POLICY.md, political
half: the observation, the per-faction objective, the Influence reserve, one charter-investment click per pass and the
ballot wrapper of `Politics.placeVotes` (`_objective`, `build_council_vote`; docs/AI-POLICY.md "Council steering", rows
`cnobj` / `cnact`, maps CN_OBJ / CN_RESERVE, reader `inf_reserve`); docs/REVERSING.md "Landsraad council" has the engine
trace behind every number here). The Influence discipline (reserve for a publicly eligible rival, lost ballots dropped,
the charter outbid of a deny) is emitted by rules/councilsteer.py.

Rows (docs/LOG-CONTRACT.md "Council rows"; nothing reads them):

- `cnf` (one per living faction, written by the wrapper of `LandsraadManager.closeVotes` BEFORE the original runs, i.e.
  before the Influence is paid and the ballots counted): n (the council that closes, 1 = the first), inf (Influence
  stock), cv% (net rate of resource CouncilVote, x100: the vote income), us (`getFactionSpendableVotes`: the engine's
  own usable votes = floor(cv + inf), the conversion is read from the engine and never assumed), pl
  (`getFactionTotalPlacedVotes`: votes cast over all resolutions, free ones included), pi (`getFactionPlacedInfluence`:
  the Influence `closeVotes` will pay), cm (confirmed), acc (`hasAccessToLandsraad`: a seat; Fremen have none), sd
  (Standing, the Governor's non-Fremen prerequisite is 450).
- `cnr` (one per resolution of the council, after the original ran): n, r (kind), nc (choices that got a vote entry), v0 /
  v1 (total votes of the first and second choice of `compiledVotes`; v0 > 0 means the choice was applied), wi / wk (the
  winning choice: wi 0 = a faction and wk its kind, wi 1 = yes / no and wk true / false), own (the faction that holds
  the resolution's application now: for a charter its owner), gov / grem% (the Governor charter holder and its remaining
  days x100, -100 / null when nobody holds it).
- `cnv` (one per resolution and faction that cast votes): n, r, f, v (votes cast), fr (free votes on it), w (it voted for
  the winning choice). Votes beyond the free ones are what the Influence paid.
- `cnest` (per living faction, on a change of its limit, the first sighting, every CN_BEAT s or once per council when it opens within CN_SOON_S s): f, why (seed / chg /
  beat / soon), lim, d% (days x100 to its earliest Governor win; 0 when none), el (eligible now), hold, sc (the Governor charter's
  investment score), ch (the charter chosen for the next council), cs (the best score among the other eligible charters), nx% (days to the next council, 0 in one), gov, grem%,
  n (councils held), inf (Influence stock), us (usable votes) and rv (the Influence its council objective keeps back, CN_RESERVE: the previous pass's value).

- `cnasm` (once per our AI faction and open council, before its own ballot changes anything, one per agenda resolution; rules/ballotviews.py `_assess`): the leading choice and what that outcome changes, with the stocks the owner weighs (docs/LOG-CONTRACT.md).

The estimate (maps CN_FINISH / CN_LIMIT, one pass per CN_T s, one for all factions) is the faction's CAPABILITY, not
its intent. A sitting governor: the engine's own remaining time (`getGovernorRemainingTime`). Another faction that is
eligible now (`ResolutionManager.isEligible`: the data row's conditions per faction; standing, owning a charter, and for
the Fremen regions and sietches): days to the next council + the tenure (CN_GOV_DAYS, CN_GOV_DAYS_KANLY in Kanly). That
is a lower bound: it assumes the Governor charter is the next council's and the faction wins its vote. lim says whether
the charter is already set (`next`: the engine chose it; another charter with a higher score takes the slot) or not (`charter`). Not eligible (`inel`) or
the Political victory off / Conquest (`off`: the charter is not available): no entry. Not modelled: when an ineligible
faction becomes eligible, the vote itself (read `cnf` / `cnv` of earlier councils), a LossOfRights proposal.

Readers (rules/victory.py, rules/bkill.py): ObjectMap CN_FINISH ('cnfin'): faction -> f64 days; CN_LIMIT ('cnlim'):
faction -> String. `gov_finish` loads one. Fails safe: each in a trap, the original called outside any trap."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.ballotreq import emit_allocate_ballot
from rules.ballotviews import _assess, _choice_faction, _faction_list, _choice_text, _null_arg, _same_choice, _tally, _judge_congress, _later_free  # noqa: F401
from rules.dipobs import _shell, _call_orig, _nul
from rules.councilsteer import emit_lost_drop, emit_shed, emit_surplus_cut
from rules.councilpool import emit_pursue_ask, emit_cg_share
from rules.councilprop import emit_prop_ballot, emit_terr_ballot, emit_lost_then_lead
from rules.councilpay import emit_pay_before, emit_pay_after, emit_inf_cap
from rules.vgate import vanilla_gate
from rules.councilobj import inf_reserve, _pair_map, _ne, _objective, _governor_kind, emit_skip_own_charter, LM

CLOSE = 'logic.state.LandsraadManager.closeVotes'
PLACE = 'logic.ai.Politics.placeVotes'
COMMIT = 'logic.state.LandsraadManager.commitAction'
RM = 'logic.state.ResolutionManager.'
CR = 'logic.state.CouncilResolution.'
HRES = '$HResolutions.'


def build_council_tick(cx, helpers):
    """(AIMilitary, dt) -> void, in the tick chain before the victory rules: publish CN_FINISH / CN_LIMIT, write `cnest`."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    f64, i32, string, dyn = cx.t('f64'), cx.t('i32'), cx.t('String'), cx.t('dyn')
    guard = fb.try_()
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    lm = b.field(st, 'landsraad')
    fb.op('JNull', reg=lm, offset='end')
    res = b.field(st, 'resolutions')
    fb.op('JNull', reg=res, offset='end')
    _throttle(fb, b, cx, 'cntk', lm, CN_T, 'end')
    t = fb.reg(f64)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    ginst, gk = _governor_kind(fb, b, cx, 'end')
    zero, day = b.const('f64', 0), b.const('f64', CN_DAY_S)
    zi, one = b.const('i32', 0), b.const('i32', 1)
    # the tenure in days: 30, 25 in Kanly
    dur = fb.reg(f64)
    fb.op('Mov', dst=dur, src=b.const('f64', CN_GOV_DAYS))
    fb.op('JNotEq', a=b.call('String.__compare', b.call('Game.get_gameType', ginst), fb.dyn(fb.string('Kanly'))),
          b=zi, offset='cn_dur')
    fb.op('Mov', dst=dur, src=b.const('f64', CN_GOV_DAYS_KANLY))
    fb.label('cn_dur')
    # the Governor charter's data row, among the charters the game offers (absent: the victory is off / Conquest)
    # and cs, the best invested score among the OTHER available charters the engine could choose instead
    # (`chooseNextCharter`: the highest score of the eligible ones; a charter below the minimum is not chosen, so cs
    # below it only means "none")
    row = _nul(fb, dyn)
    cs = fb.reg(i32)
    fb.op('Mov', dst=cs, src=zi)
    csk = _nul(fb, string)  # the id of that best other charter (the first eligible one while all score 0): the deny outbid's target
    av = b.call(RM + 'getAvailableCharters', res)
    fb.op('JNull', reg=av, offset='cn_nrow')
    i, n = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=n, src=b.field(av, 'length'))
    b.loop_head('cn_av')
    fb.op('JSGte', a=i, b=n, offset='cn_nrow')
    e = b.call('hl.types.ArrayObj.getDyn', av, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset='cn_av')
    eid = fb.get(e, 'id')
    fb.op('JNull', reg=eid, offset='cn_av')
    fb.op('JEq', a=b.call('String.__compare', gk, eid), b=zi, offset='cn_gv')
    fb.op('JFalse', cond=b.call(LM + 'isCharterEligible', lm, e), offset='cn_av')
    ps = b.call(LM + 'getCharterPriority', lm, b.cast(eid, 'String'))
    fb.op('JNull', reg=csk, offset='cn_ck')
    fb.op('JSLte', a=ps, b=cs, offset='cn_av')
    fb.label('cn_ck')
    fb.op('Mov', dst=cs, src=ps)
    fb.op('Mov', dst=csk, src=b.cast(eid, 'String'))
    fb.op('JAlways', offset='cn_av')
    fb.label('cn_gv')
    fb.op('Mov', dst=row, src=e)
    fb.op('JAlways', offset='cn_av')
    fb.label('cn_nrow')
    # days to the next council (0 while one is open: the clock is paused)
    nx = fb.reg(f64)
    fb.op('Mov', dst=nx, src=zero)
    fb.op('JTrue', cond=b.call(LM + 'isInCouncil', lm), offset='cn_nx')
    fb.op('SDiv', dst=nx, a=b.call(LM + 'getRemainingStateTime', lm), b=day)
    fb.label('cn_nx')
    # the sitting governor and its engine countdown
    gov = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=gov, src=b.call(RM + 'getCharterOwner', res, gk))
    grem = fb.reg(f64)
    fb.op('Mov', dst=grem, src=b.const('f64', -1))
    gr = b.call(RM + 'getGovernorRemainingTime', res)
    fb.op('JNull', reg=gr, offset='cn_ngr')
    fb.op('SafeCast', dst=grem, src=fb.dyn(gr))
    fb.label('cn_ngr')
    # is the Governor charter the next council's: the engine chose it (`chooseNextCharter` runs on every score change and
    # takes the highest eligible score of at least the minimum; a score of 50 does not make it the one while another
    # charter's is higher)
    sc = fb.reg(i32)
    fb.op('Mov', dst=sc, src=b.call(LM + 'getCharterPriority', lm, gk))
    chosen = fb.get(lm, 'data', 'choosenCharter')
    rdy = fb.reg(i32)
    fb.op('Mov', dst=rdy, src=zi)
    fb.op('JNull', reg=chosen, offset='cn_nch')
    fb.op('JNotEq', a=b.call('String.__compare', gk, chosen), b=zi, offset='cn_nch')
    fb.op('Mov', dst=rdy, src=one)
    fb.label('cn_nch')
    cn = b.call(LM + 'get_currentCouncilNumber', lm)
    gkind = fb.get(gov, 'kind')
    facs, nf = _faction_list(fb, b, st, 'end')
    fin, limm, cnll, cnlt, cnsn = (_global_map(fb, b, cx, nm) for nm in (CN_FINISH, CN_LIMIT, 'cnll', 'cnlt', 'cnsn'))
    snn = fb.reg(i32)
    s_hold, s_next, s_charter = fb.string('hold'), fb.string('next'), fb.string('charter')
    s_inel, s_off = fb.string('inel'), fb.string('off')
    x = fb.reg(cx.t('ent.Faction'))
    d, age = fb.reg(f64), fb.reg(f64)
    el, hold = fb.reg(i32), fb.reg(i32)
    lim, why, last = fb.reg(string), fb.reg(string), fb.reg(string)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('cn_l')
    fb.op('JSGte', a=i, b=nf, offset='end')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='cn_l')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='cn_l')  # eliminated: no estimate, no row
    fb.op('Mov', dst=d, src=zero)
    fb.op('Mov', dst=el, src=zi)
    fb.op('Mov', dst=hold, src=zi)
    fb.op('JNotEq', a=x, b=gov, offset='cn_nh')
    # the sitting governor: the engine's own remaining time
    fb.op('Mov', dst=hold, src=one)
    fb.op('Mov', dst=el, src=one)
    fb.op('Mov', dst=lim, src=s_hold)
    fb.op('Mov', dst=d, src=dur)
    fb.op('JSLt', a=grem, b=zero, offset='cn_set')
    fb.op('SDiv', dst=d, a=grem, b=day)
    fb.op('JAlways', offset='cn_set')
    fb.label('cn_nh')
    fb.op('Mov', dst=lim, src=s_off)
    fb.op('JNull', reg=row, offset='cn_none')
    fb.op('Mov', dst=lim, src=s_inel)
    fb.op('JFalse', cond=b.call(RM + 'isEligible', res, x, row), offset='cn_none')
    fb.op('Mov', dst=el, src=one)
    fb.op('Add', dst=d, a=nx, b=dur)
    fb.op('Mov', dst=lim, src=s_charter)
    fb.op('JSLt', a=rdy, b=one, offset='cn_set')
    fb.op('Mov', dst=lim, src=s_next)
    fb.label('cn_set')
    b.call('haxe.ds.ObjectMap.set', fin, fb.dyn(x), fb.dyn(d))
    fb.op('JAlways', offset='cn_lim')
    fb.label('cn_none')
    b.call('haxe.ds.ObjectMap.remove', fin, fb.dyn(x))
    fb.label('cn_lim')
    b.call('haxe.ds.ObjectMap.set', limm, fb.dyn(x), fb.dyn(lim))
    # row: why it is written now (none: it is not)
    fb.op('Mov', dst=why, src=fb.string('none'))
    v = b.call('haxe.ds.ObjectMap.get', cnll, fb.dyn(x))
    fb.op('JNull', reg=v, offset='cn_seed')
    fb.op('Mov', dst=last, src=b.cast(v, 'String'))
    fb.op('JEq', a=b.call('String.__compare', lim, fb.dyn(last)), b=zi, offset='cn_same')
    fb.op('Mov', dst=why, src=fb.string('chg'))
    fb.op('JAlways', offset='cn_dec')
    fb.label('cn_same')
    # `soon`: once per council, when it opens within CN_SOON_S s (the adviser's window for an exact ballot, rules/ballotreq.py)
    fb.op('JSLte', a=nx, b=zero, offset='cn_nsn')
    fb.op('Mul', dst=age, a=nx, b=day)
    fb.op('JSGt', a=age, b=b.const('f64', CN_SOON_S), offset='cn_nsn')
    snv = b.call('haxe.ds.ObjectMap.get', cnsn, fb.dyn(x))
    fb.op('JNull', reg=snv, offset='cn_sns')
    fb.op('SafeCast', dst=snn, src=snv)
    fb.op('JEq', a=snn, b=cn, offset='cn_nsn')
    fb.label('cn_sns')
    b.call('haxe.ds.ObjectMap.set', cnsn, fb.dyn(x), fb.dyn(cn))
    fb.op('Mov', dst=why, src=fb.string('soon'))
    fb.op('JAlways', offset='cn_dec')
    fb.label('cn_nsn')
    _age(fb, b, cx, cnlt, x, t, 'cn_seed', dst=age)
    fb.op('JSLt', a=age, b=b.const('f64', CN_BEAT), offset='cn_nl')
    fb.op('Mov', dst=why, src=fb.string('beat'))
    fb.op('JAlways', offset='cn_dec')
    fb.label('cn_seed')
    fb.op('Mov', dst=why, src=fb.string('seed'))
    fb.label('cn_dec')
    b.call('haxe.ds.ObjectMap.set', cnlt, fb.dyn(x), fb.dyn(t))
    # what the faction can put on the next council's ballot (the adviser's ballot menu, steer/menus.py): its Influence, its
    # usable votes (the engine's own floor(vote income + Influence)) and the Influence its objective keeps back (CN_RESERVE)
    stk, ust, rsvq = fb.reg(f64), fb.reg(i32), fb.reg(f64)
    fb.op('Mov', dst=stk, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=ust, src=b.call(LM + 'getFactionSpendableVotes', lm, x, _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)))
    inf_reserve(fb, b, cx, x, rsvq)
    _log_ev(fb, b, cx, helpers, 'cnest',
            [('f', fb.get(x, 'kind')), ('why', why), ('lim', lim), ('d%', d), ('el', el), ('hold', hold), ('sc', sc),
             ('ch', chosen), ('cs', cs), ('nx%', nx), ('gov', gkind), ('grem%', grem), ('n', cn), ('inf', stk),
             ('us', ust), ('rv', rsvq)])
    fb.label('cn_nl')
    b.call('haxe.ds.ObjectMap.set', cnll, fb.dyn(x), fb.dyn(lim))
    _objective(fb, b, cx, helpers, x, hold, el, sc, rdy, nx, lm, gk, cs, csk, facs, nf)
    fb.op('JAlways', offset='cn_l')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def build_council_close(cx, helpers, new_ids):
    """Wrapper of LandsraadManager.closeVotes(): `cnf` rows before the original, `cnr` / `cnv` rows after it (module doc).
    The original runs outside any trap; every read is in a trap of its own."""
    tid, args, ret_t, fb, b = _shell(cx, CLOSE)
    f64, i32, dyn = cx.t('f64'), cx.t('i32'), cx.t('dyn')
    res = fb.reg(ret_t)
    zi, one = b.const('i32', 0), b.const('i32', 1)
    n = fb.reg(i32)
    fb.op('Mov', dst=n, src=zi)
    # ---- before: every living faction's Influence, usable votes and cast votes
    g = fb.try_()
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='cc_pe')
    fb.op('Add', dst=n, a=b.call(LM + 'get_currentCouncilNumber', 0), b=one)
    facs, nf = _faction_list(fb, b, st, 'cc_pe')
    nul_inf = _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)
    nul_pi = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    i = fb.reg(i32)
    x = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('cc_f')
    fb.op('JSGte', a=i, b=nf, offset='cc_pe')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='cc_f')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='cc_f')
    inf = b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE))
    cv = b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', CN_RES_VOTE))
    sd = b.call('ent.Faction.getResource', x, b.const('i32', CN_RES_STANDING))
    us = b.call(LM + 'getFactionSpendableVotes', 0, x, nul_inf)
    pl = b.call(LM + 'getFactionTotalPlacedVotes', 0, x)
    pi = b.call(LM + 'getFactionPlacedInfluence', 0, x, nul_pi)
    cap = emit_inf_cap(fb, b, cx, x)  # the Influence stock cap: what is left of a stock at it is lost income (rules/councilpay.py)
    _log_ev(fb, b, cx, helpers, 'cnf',
            [('f', fb.get(x, 'kind')), ('n', n), ('inf', inf), ('cv%', cv), ('us', us), ('pl', pl), ('pi', pi),
             ('cm', b.call(LM + 'hasCommited', 0, x)), ('acc', b.call('ent.Faction.hasAccessToLandsraad', x)), ('sd', sd),
             ('cap', cap)])
    emit_pay_before(fb, b, cx, x, inf, pi)
    fb.op('JAlways', offset='cc_f')
    fb.label('cc_pe')
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
    emit_pay_after(fb, b, cx, helpers, n)  # `cnpay`: what the count charged (rules/councilpay.py)
    # ---- after: the compiled votes of the council's resolutions (lastCouncilResolutions; the proposals are cleared)
    g2 = fb.try_()
    st2 = _state(fb, b, cx)
    fb.op('JNull', reg=st2, offset='cc_end')
    resm = b.field(st2, 'resolutions')
    fb.op('JNull', reg=resm, offset='cc_end')
    ginst, gk = _governor_kind(fb, b, cx, 'cc_end')
    lr = b.call(LM + 'getLastCouncilResolutions', 0)
    fb.op('JNull', reg=lr, offset='cc_end')
    facs2, nf2 = _faction_list(fb, b, st2, 'cc_end')
    nr = b.field(lr, 'length')
    # the Governor charter holder after the count and its remaining days
    gov = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=gov, src=b.call(RM + 'getCharterOwner', resm, gk))
    gkind = fb.get(gov, 'kind')
    grem = fb.reg(f64)
    fb.op('Mov', dst=grem, src=b.const('f64', -1))
    gr = b.call(RM + 'getGovernorRemainingTime', resm)
    fb.op('JNull', reg=gr, offset='cc_ngr')
    fb.op('SafeCast', dst=grem, src=fb.dyn(gr))
    fb.label('cc_ngr')
    enum_t = cx.t('EResolutionChoice')
    mb = cx.code.types[enum_t].definition
    names = [k.name.resolve(cx.code) for k in mb.constructs]
    fi, si = names.index('RCFaction'), names.index('RCSupport')
    j, k = fb.reg(i32), fb.reg(i32)
    r = fb.reg(cx.t('logic.state.CouncilResolution'))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('cc_r')
    fb.op('JSGte', a=j, b=nr, offset='cc_end')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', lr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset='cc_r')
    kind = fb.get(r, 'kind')
    nc, v0, v1, wi = fb.reg(i32), fb.reg(i32), fb.reg(i32), fb.reg(i32)
    wk = _nul(fb, dyn)
    for reg in (nc, v0, v1):
        fb.op('Mov', dst=reg, src=zi)
    fb.op('Mov', dst=wi, src=b.const('i32', -1))
    cva = b.cast(fb.get(r, 'compiledVotes', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=cva, offset='cc_nc')
    fb.op('Mov', dst=nc, src=b.field(cva, 'length'))
    fb.op('JSLte', a=nc, b=zi, offset='cc_nc')
    e0 = b.call('hl.types.ArrayObj.getDyn', cva, zi)
    fb.op('Mov', dst=v0, src=b.call(HRES + 'getVoteTotal', e0))
    # the winning choice: a faction (its kind) or yes / no, in a trap of its own
    gw = fb.try_()
    ch = fb.get(e0, 'choice')
    fb.op('JNull', reg=ch, offset='cc_wx')
    ec = b.cast(ch, 'EResolutionChoice')
    fb.op('EnumIndex', dst=wi, value=ec)
    fb.op('JNotEq', a=wi, b=zi, offset='cc_ws')
    te = fb.reg(mb.constructs[fi].params[0].value)
    fb.op('EnumField', dst=te, value=ec, construct=fi, field=0)
    fb.op('Mov', dst=wk, src=fb.get(te, 'kind'))
    fb.op('JAlways', offset='cc_wx')
    fb.label('cc_ws')
    fb.op('JNotEq', a=wi, b=one, offset='cc_wx')
    tb = fb.reg(mb.constructs[si].params[0].value)
    fb.op('EnumField', dst=tb, value=ec, construct=si, field=0)
    fb.op('Mov', dst=wk, src=fb.dyn(fb.string('no')))
    fb.op('JFalse', cond=tb, offset='cc_wx')
    fb.op('Mov', dst=wk, src=fb.dyn(fb.string('yes')))
    fb.label('cc_wx')
    fb.end_try(gw)
    fb.op('JSLte', a=nc, b=one, offset='cc_nc')
    e1 = b.call('hl.types.ArrayObj.getDyn', cva, one)
    fb.op('Mov', dst=v1, src=b.call(HRES + 'getVoteTotal', e1))
    fb.label('cc_nc')
    own = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=own)
    fb.op('JNull', reg=kind, offset='cc_now')
    fb.op('Mov', dst=own, src=b.call(RM + 'getCharterOwner', resm, b.cast(kind, 'String')))
    fb.label('cc_now')
    _log_ev(fb, b, cx, helpers, 'cnr',
            [('n', n), ('r', kind), ('nc', nc), ('v0', v0), ('v1', v1), ('wi', wi), ('wk', wk),
             ('own', fb.get(own, 'kind')), ('gov', gkind), ('grem%', grem)])
    fb.op('Mov', dst=k, src=zi)
    b.loop_head('cc_v')
    fb.op('JSGte', a=k, b=nf2, offset='cc_r')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs2, k), 'ent.Faction'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=x, offset='cc_v')
    vv = b.call('logic.state.CouncilResolution.getPlayerVotes', r, x)
    fb.op('JSLte', a=vv, b=zi, offset='cc_v')
    fr = b.call('logic.state.CouncilResolution.getFreeVotes', r, x)
    w = b.call(HRES + 'isResolutionWinner', r, x)
    _log_ev(fb, b, cx, helpers, 'cnv', [('n', n), ('r', kind), ('f', fb.get(x, 'kind')), ('v', vv), ('fr', fr), ('w', w)])
    fb.op('JAlways', offset='cc_v')
    fb.label('cc_end')
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w_ = fb.build()
    new_ids.add(w_)
    return tid, w_


def _pick_choice(fb, b, cx, tr, mode, fkd, dst):
    """`dst` (EResolutionChoice, null on entry) = the first possible choice of resolution `tr` that fits `mode`: `yes` /
    `no` (RCSupport true / false), `self` (RCFaction of the faction whose kind is the dyn String register `fkd`) or
    `other` (the first RCFaction of a faction whose kind is not `fkd`)."""
    i32 = cx.t('i32')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    names = [k.name.resolve(cx.code) for k in mb.constructs]
    fi, si = names.index('RCFaction'), names.index('RCSupport')
    done, lp = _uid('cnpd'), _uid('cnpl')
    arr = b.cast(fb.get(tr, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=done)
    n = b.field(arr, 'length')
    i = fb.reg(i32)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=done)
    e = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'EResolutionChoice')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lp)
    ix = fb.reg(i32)
    fb.op('EnumIndex', dst=ix, value=e)
    if mode in ('self', 'other'):
        fb.op('JNotEq', a=ix, b=zi, offset=lp)
        te = fb.reg(mb.constructs[fi].params[0].value)
        fb.op('EnumField', dst=te, value=e, construct=fi, field=0)
        fb.op('JNull', reg=te, offset=lp)
        fb.op('JNotEq' if mode == 'self' else 'JEq',
              a=b.call('String.__compare', b.cast(fb.get(te, 'kind'), 'String'), fkd), b=zi, offset=lp)
    else:
        fb.op('JNotEq', a=ix, b=one, offset=lp)
        tb = fb.reg(mb.constructs[si].params[0].value)
        fb.op('EnumField', dst=tb, value=e, construct=si, field=0)
        fb.op('JFalse' if mode == 'yes' else 'JTrue', cond=tb, offset=lp)
    fb.op('Mov', dst=dst, src=e)
    fb.label(done)


def build_council_vote(cx, helpers, new_ids):
    """Wrapper of `Politics.placeVotes` (the vanilla AI's ballot, once per Votes phase before it commits): vanilla places its
    ballot first, then a faction with a council objective (map CN_OBJ, written by the estimate pass) puts every usable vote
    on one choice through `Politics.setVotes`, the call vanilla's own placeVotes makes (it checks the ballot against
    `getFactionVotesLeft`; `closeVotes` pays the Influence). A `deny` ballot is sized to the margin, not to the stock:
    the deniers vote one after the other (each faction's placeVotes + commit is one call) and `CouncilResolution.votes` is
    readable live (`getPlayerVoteDetails` per faction, the `EFaction("MinorHouses")` key for the minor houses), so the
    faction asks for (the votes on the leader's choice now + the leader's `getFactionVotesLeft` while it has not
    committed + 1) - the votes already on our choice, rounded up to CN_VOTE_STEP, never above every vote the engine
    still takes; it pays that margin itself (no share is assumed paid by another faction: only votes already on our
    choice count, the next voter sees them and asks the rest). Rival votes on any
    other choice are not counted (deniers on different candidates each size alone, as before). deny: LossOfRights yes while another faction governs, else the
    Governor charter's `no` choice (or our own candidacy, else another candidate than the leader when the leader is on the ballot); dilute: CHOAMDilution yes; hold: LossOfRights no; pursue: our own candidacy on the Governor
    charter. The votes vanilla spread over the other resolutions are zeroed first (only where above the free votes), else
    the ballot would have no room. No resolution or choice of the objective on the agenda: vanilla's ballot stands.
    Row `cnact` act vote."""
    tid, args, ret_t, fb, b = _shell(cx, PLACE)
    f64, i32 = cx.t('f64'), cx.t('i32')
    res = fb.reg(ret_t)
    zi, one = b.const('i32', 0), b.const('i32', 1)
    # the commit is held back until the end of the phase (`build_council_commit`), so the engine calls this wrapper every AI
    # update until then: the first call of a council is the whole logic (vanilla's ballot, the objective's, the first trim);
    # a later one only re-reads the open ballot (`lost` / `cut` / `topup`, from `cv_trim`) and does not re-place vanilla's
    # ballot, which would restore what the trims removed. CN_VOTED marks the council a faction already ran the first call for.
    again = fb.reg(i32)
    fb.op('Mov', dst=again, src=zi)
    ga = fb.try_()
    fb.op('JNull', reg=0, offset='cv_ae')
    fa = b.as_a(b.call('logic.ai.AIModule.get_aiOwner', 0), 'ent.Faction', 'cv_ae')
    fb.op('JNull', reg=fa, offset='cv_ae')
    sa = _state(fb, b, cx)
    fb.op('JNull', reg=sa, offset='cv_ae')
    la = b.field(sa, 'landsraad')
    fb.op('JNull', reg=la, offset='cv_ae')
    nowc, prev = fb.reg(f64), fb.reg(f64)
    fb.op('ToSFloat', dst=nowc, src=b.call(LM + 'get_currentCouncilNumber', la))
    vmap = _global_map(fb, b, cx, CN_VOTED)
    _map_val(fb, b, cx, vmap, fa, 'cv_as', dst=prev)
    fb.op('JSLt', a=prev, b=nowc, offset='cv_as')
    fb.op('Mov', dst=again, src=one)
    fb.op('JAlways', offset='cv_ae')
    fb.label('cv_as')
    b.call('haxe.ds.ObjectMap.set', vmap, fb.dyn(fa), fb.dyn(nowc))
    fb.label('cv_ae')
    fb.end_try(ga)
    fb.op('JNotEq', a=again, b=zi, offset='cv_re')
    _call_orig(fb, res, tid, len(args))
    fb.label('cv_re')
    g = fb.try_()
    fb.op('JNull', reg=0, offset='cv_end')
    fac = b.as_a(b.call('logic.ai.AIModule.get_aiOwner', 0), 'ent.Faction', 'cv_end')  # null on the jump path
    fb.op('JNull', reg=fac, offset='cv_end')
    vanilla_gate(fb, b, fac, 'cv_end')
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CN_OBJ), fb.dyn(fac))
    obj = fb.reg(cx.t('String'))
    fb.op('Mov', dst=obj, src=fb.string('none'))
    fb.op('JNull', reg=v, offset='cv_noobj')
    fb.op('Mov', dst=obj, src=b.cast(v, 'String'))
    fb.op('JAlways', offset='cv_hasobj')
    # no objective: vanilla's ballot stands unless the war chest (WAR_RESERVE) needs the Influence it pays (`cv_trim`) or
    # a Diplomatic Congresses vote is on the agenda while our plan has a war on a leader (`cv_cg`)
    fb.label('cv_noobj')
    fb.label('cv_hasobj')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='cv_end')
    lm = b.field(st, 'landsraad')
    fb.op('JNull', reg=lm, offset='cv_end')
    resm = b.field(st, 'resolutions')
    fb.op('JNull', reg=resm, offset='cv_end')
    ginst, gk = _governor_kind(fb, b, cx, 'cv_end')
    gov = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=gov, src=b.call(RM + 'getCharterOwner', resm, gk))
    arr = b.cast(fb.get(lm, 'data', 'resolutionProposals', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset='cv_end')
    np_ = b.field(arr, 'length')
    fb.op('JNotEq', a=again, b=zi, offset='cv_sk')
    _assess(fb, b, cx, helpers, fac, st, lm, arr, np_, gov)
    # a delegated exact ballot (adviser request `allocateBallot`, rules/ballotreq.py) replaces our own logic for the phase
    fb.op('JNotEq', a=emit_allocate_ballot(fb, b, cx, helpers, fac, lm, arr, np_), b=zi, offset='cv_end')
    fb.label('cv_sk')
    # the agenda's two resolutions of interest
    crt = cx.t('logic.state.CouncilResolution')
    lor, gv, tr, r, dil, cg = (fb.reg(crt) for _ in range(6))
    for reg in (lor, gv, tr, dil, cg):
        fb.op('Null', dst=reg)
    cng = fb.reg(i32)  # 1: the ballot is the Diplomatic Congresses one (no council objective, a war plan on a leader)
    fb.op('Mov', dst=cng, src=zi)
    pl = fb.reg(i32)  # Diplomatic Congresses: the votes others at war with the leader may still cast; logged, never counted
    fb.op('Mov', dst=pl, src=zi)
    shr = fb.reg(i32)  # Diplomatic Congresses (`ag`): 1 the best candidate backed against a worse rival, 2 the same with every candidate costing us a war, 3 nothing at stake (no worse rival can reach a vote)
    fb.op('Mov', dst=shr, src=zi)
    rvf, rvc = _nul(fb, cx.t('ent.Faction')), _nul(fb, cx.t('EResolutionChoice'))  # Diplomatic Congresses: the worse candidate the ballot is sized against (`_judge_congress`)
    scb, scr = fb.reg(i32), fb.reg(i32)  # ... the scores of the candidate backed / of that rival (`cgs` / `cgr`)
    fb.op('Mov', dst=scb, src=zi)
    fb.op('Mov', dst=scr, src=zi)
    j = fb.reg(i32)
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('cv_f')
    fb.op('JSGte', a=j, b=np_, offset='cv_fd')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset='cv_f')
    kd = b.cast(fb.get(r, 'kind'), 'String')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('LossOfRights'))), b=zi, offset='cv_nl')
    fb.op('Mov', dst=lor, src=r)
    fb.op('JAlways', offset='cv_f')
    fb.label('cv_nl')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('CHOAMDilution'))), b=zi, offset='cv_nd')
    fb.op('Mov', dst=dil, src=r)
    fb.op('JAlways', offset='cv_f')
    fb.label('cv_nd')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('DiplomaticCongresses'))), b=zi, offset='cv_ng')
    fb.op('Mov', dst=cg, src=r)
    fb.op('JAlways', offset='cv_f')
    fb.label('cv_ng')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(gk)), b=zi, offset='cv_f')
    fb.op('Mov', dst=gv, src=r)
    fb.op('JAlways', offset='cv_f')
    fb.label('cv_fd')
    fb.op('JNotEq', a=again, b=zi, offset='cv_ag')
    # the target resolution and choice by objective
    ch = _nul(fb, cx.t('EResolutionChoice'))
    fkd = fb.dyn(b.cast(fb.get(fac, 'kind'), 'String'))
    _ne(fb, b, obj, 'dilute', 'cv_deny')
    fb.op('JNull', reg=dil, offset='cv_trim')
    fb.op('Mov', dst=tr, src=dil)
    _pick_choice(fb, b, cx, tr, 'yes', fkd, ch)
    fb.op('JAlways', offset='cv_go')
    fb.label('cv_deny')
    _ne(fb, b, obj, 'deny', 'cv_hold')
    fb.op('JNull', reg=lor, offset='cv_dgv')
    fb.op('JNull', reg=gov, offset='cv_dgv')
    fb.op('JEq', a=gov, b=fac, offset='cv_dgv')
    fb.op('Mov', dst=tr, src=lor)
    _pick_choice(fb, b, cx, tr, 'yes', fkd, ch)
    fb.op('JAlways', offset='cv_go')
    fb.label('cv_dgv')
    fb.op('JNull', reg=gv, offset='cv_trim')
    fb.op('Mov', dst=tr, src=gv)
    _pick_choice(fb, b, cx, tr, 'no', fkd, ch)
    fb.op('JNotNull', reg=ch, offset='cv_go')
    _pick_choice(fb, b, cx, tr, 'self', fkd, ch)
    fb.op('JNotNull', reg=ch, offset='cv_go')
    # a faction vote with several candidates has no `no` choice (REVERSING "Candidates and votes"): the Governor cannot be
    # refused, only given to another candidate. The leader must be on the ballot, else nothing to deny.
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=tv, offset='cv_trim')
    tkd = fb.dyn(b.cast(fb.get(b.cast(tv, 'ent.Faction'), 'kind'), 'String'))
    tch = _nul(fb, cx.t('EResolutionChoice'))
    _pick_choice(fb, b, cx, tr, 'self', tkd, tch)
    fb.op('JNull', reg=tch, offset='cv_trim')
    _pick_choice(fb, b, cx, tr, 'other', tkd, ch)
    fb.op('JAlways', offset='cv_go')
    fb.label('cv_hold')
    _ne(fb, b, obj, 'hold', 'cv_pur')
    fb.op('JNull', reg=lor, offset='cv_trim')
    fb.op('Mov', dst=tr, src=lor)
    _pick_choice(fb, b, cx, tr, 'no', fkd, ch)
    fb.op('JAlways', offset='cv_go')
    fb.label('cv_pur')
    _ne(fb, b, obj, 'pursue', 'cv_cg')  # `none`: the Diplomatic Congresses ballot or the war chest's trim (an objective is one of the four)
    fb.op('JNull', reg=gv, offset='cv_trim')
    fb.op('Mov', dst=tr, src=gv)
    _pick_choice(fb, b, cx, tr, 'self', fkd, ch)
    fb.op('JAlways', offset='cv_go')
    # Diplomatic Congresses (faction vote; its winner is forced into peace with every player it is not at peace with, which
    # ends that winner's wars): a faction with no council objective judges what each candidate's win does to its own wars and
    # its plan (`_judge_congress`, rules/ballotviews.py), with or without a named leader, and backs the best candidate only
    # against a worse rival that can reach votes; the ballot is sized against that rival below (nothing at stake: no vote)
    fb.label('cv_cg')
    emit_terr_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, 'cv_trim')  # Territory Contest first (jumps to cv_trim unless obj is none)
    fb.op('JNull', reg=cg, offset='cv_pp')  # no Diplomatic Congresses vote: an Authority-bound faction's Imperial Propaganda ballot (rules/councilprop.py)
    # our own ballot on it (vanilla's, which may back a candidate that ends our war) is zeroed first: the tally is the others'
    cgz = fb.reg(i32)
    fb.op('Mov', dst=cgz, src=b.call(CR + 'getPlayerVotes', cg, fac))
    fb.op('JSLte', a=cgz, b=zi, offset='cv_cgs')
    cgc = b.cast(fb.get(cg, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=cgc, offset='cv_cgs')
    fb.op('JSLte', a=b.field(cgc, 'length'), b=zi, offset='cv_cgs')
    cgc0 = b.cast(b.call('hl.types.ArrayObj.getDyn', cgc, zi), 'EResolutionChoice')
    fb.op('JNull', reg=cgc0, offset='cv_cgs')
    b.call('logic.ai.Politics.setVotes', 0, cg, cgc0, zi)
    fb.label('cv_cgs')
    _judge_congress(fb, b, cx, helpers, cg, fac, st, lm, ch, rvf, rvc, scb, scr)
    fb.op('JNull', reg=ch, offset='cv_abs')  # no faction candidate at all: our ballot on it is removed
    fb.op('Mov', dst=shr, src=b.const('i32', 3))
    fb.op('JNull', reg=rvc, offset='cv_cgp')
    fb.op('Mov', dst=shr, src=one)
    fb.op('JSGte', a=scb, b=zi, offset='cv_cgp')
    fb.op('Mov', dst=shr, src=b.const('i32', 2))
    fb.label('cv_cgp')
    fb.op('Mov', dst=tr, src=cg)
    fb.op('Mov', dst=cng, src=one)
    fb.op('Mov', dst=obj, src=fb.string('diplomatic_congresses'))
    fb.op('JAlways', offset='cv_go')  # the first call goes on to the ballot (the block below is a later call's only)
    emit_prop_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, tr, ch, rvf, rvc, cng, shr, obj)
    # a later call of the council (`again`) re-reads the open ballot only; `tr` is the objective's resolution it placed in the
    # first call (the same pick as above), so the trim below can leave that ballot alone
    fb.label('cv_ag')
    _ne(fb, b, obj, 'dilute', 'cv_ag1')
    fb.op('Mov', dst=tr, src=dil)
    fb.op('JAlways', offset='cv_trim')
    fb.label('cv_ag1')
    _ne(fb, b, obj, 'deny', 'cv_ag2')
    fb.op('Mov', dst=tr, src=gv)
    fb.op('JNull', reg=lor, offset='cv_trim')
    fb.op('JNull', reg=gov, offset='cv_trim')
    fb.op('JEq', a=gov, b=fac, offset='cv_trim')
    fb.op('Mov', dst=tr, src=lor)
    fb.op('JAlways', offset='cv_trim')
    fb.label('cv_ag2')
    _ne(fb, b, obj, 'hold', 'cv_ag3')
    fb.op('Mov', dst=tr, src=lor)
    fb.op('JAlways', offset='cv_trim')
    fb.label('cv_ag3')
    _ne(fb, b, obj, 'pursue', 'cv_trim')
    fb.op('Mov', dst=tr, src=gv)
    fb.op('JAlways', offset='cv_trim')
    fb.label('cv_go')
    fb.op('JNull', reg=ch, offset='cv_trim')
    fb.op('JNull', reg=tr, offset='cv_trim')
    # room: the other resolutions' paid votes stay unless the ballot needs the room (`emit_shed`, below); `oth` is what zeroing
    # them all would free (6137e0c zeroed them all first; pivot4 C6 dropped a winning CHOAMNegotiations ballot for nothing)
    oth = fb.reg(i32)
    fb.op('Mov', dst=oth, src=zi)
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('cv_z')
    fb.op('JSGte', a=j, b=np_, offset='cv_zd')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset='cv_z')
    fb.op('JEq', a=r, b=tr, offset='cv_z')
    fb.op('Add', dst=oth, a=oth, b=b.call(CR + 'getSpentPlayerVotes', r, fac))
    fb.op('JAlways', offset='cv_z')
    fb.label('cv_zd')
    # the ballot: every vote the engine will still take, in steps of CN_VOTE_STEP
    cur = fb.reg(i32)
    fb.op('Mov', dst=cur, src=b.call(CR + 'getPlayerVotes', tr, fac))
    tot = fb.reg(i32)
    fb.op('Add', dst=tot, a=cur, b=b.call(LM + 'getFactionVotesLeft', lm, tr, fac,
                                          _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.op('Add', dst=tot, a=tot, b=oth)
    step = b.const('f64', CN_VOTE_STEP)
    q = fb.reg(f64)
    fb.op('ToSFloat', dst=q, src=tot)
    fb.op('SDiv', dst=q, a=q, b=step)
    want = fb.reg(i32)
    fb.op('Mul', dst=want, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
    # deny: the side pays the margin once. `want` (every vote the engine still takes) is the cap; the ask is the votes the
    # leader can still reach (its choice's votes on the open ballot now + what it may still cast) + 1 less what the
    # others already put on our choice (`votes` is readable live, minor houses included). The deniers' ballots come one
    # after the other (placeVotes + commit in one call per faction), so the next sees the ones before it.
    isd, dside, lside, ldr, van, ndn, fre = (fb.reg(i32) for _ in range(7))
    for reg in (isd, dside, lside, ldr, van, ndn, fre):  # fre: 1 when a deny ballot that cannot be covered casts only the free votes
        fb.op('Mov', dst=reg, src=zi)
    sk = fb.string('')  # the factions whose observed votes sit on our choice, the row's `sk`
    sep = fb.string(',')
    abn, dfn = fb.reg(i32), fb.reg(i32)  # apparent allies (publicly at war with the leader) that voted elsewhere / that did before
    fb.op('Mov', dst=abn, src=zi)
    fb.op('Mov', dst=dfn, src=zi)
    abk = fb.reg(cx.t('String'))  # their kinds, the row's `ak`
    fb.op('Mov', dst=abk, src=fb.string(''))
    pf, szf = fb.reg(i32), fb.reg(i32)  # pf: 1 when a deny ballot that no one covers alone pays its share of the pool (`fl pool`); szf: 1 when a pursue ballot was sized to the opposition's reach (`fl size`), 2 when the reach is beyond every vote we can take (`fl wait`: only the free votes)
    fb.op('Mov', dst=pf, src=zi)
    shd = fb.reg(i32)  # the votes of a pooled deny share beyond what the other deniers' caps cannot carry (their coverage is public)
    fb.op('Mov', dst=shd, src=zi)
    fb.op('Mov', dst=szf, src=zi)
    fb.op('JNotEq', a=cng, b=zi, offset='cvs_dn')
    _ne(fb, b, obj, 'deny', 'cvs_pu')
    fb.op('JAlways', offset='cvs_dn')
    # pursue: the ballot asks for the opposition's reach + a margin, the rest of the stock stays (rules/councilpool.py)
    fb.label('cvs_pu')
    _ne(fb, b, obj, 'pursue', 'cvs_end')
    emit_pursue_ask(fb, b, cx, fac, st, lm, tr, ch, want, isd, szf, 'cvs_end')
    fb.op('JAlways', offset='cvs_end')
    fb.label('cvs_dn')
    fb.op('Mov', dst=isd, src=one)
    lch = _nul(fb, cx.t('EResolutionChoice'))
    ldf = _nul(fb, cx.t('ent.Faction'))
    # Diplomatic Congresses: the rival is the worse candidate `_judge_congress` found (its choice and faction stand where the
    # leader's do for a deny ballot); none that can reach a vote: nothing is at stake, no vote (the ballot is cleared below)
    fb.op('JEq', a=cng, b=zi, offset='cvs_nr')
    fb.op('JNull', reg=rvc, offset='cvs_rn')
    fb.op('Mov', dst=ldf, src=rvf)
    fb.op('Mov', dst=lch, src=rvc)
    fb.op('JAlways', offset='cvs_lok')
    fb.label('cvs_rn')
    fb.op('Mov', dst=want, src=zi)
    fb.op('JAlways', offset='cvs_end')
    fb.label('cvs_nr')
    tv2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=tv2, offset='cvs_l0')
    fb.op('Mov', dst=ldf, src=b.cast(tv2, 'ent.Faction'))
    fb.label('cvs_l0')
    fb.op('JNotNull', reg=ldf, offset='cvs_l1')
    fb.op('Mov', dst=ldf, src=gov)
    fb.label('cvs_l1')
    fb.op('JEq', a=tr, b=lor, offset='cvs_lno')
    fb.op('JNull', reg=ldf, offset='cvs_end')
    _pick_choice(fb, b, cx, tr, 'self', fb.dyn(b.cast(fb.get(ldf, 'kind'), 'String')), lch)
    fb.op('JAlways', offset='cvs_lgo')
    fb.label('cvs_lno')
    _pick_choice(fb, b, cx, tr, 'no', fkd, lch)
    fb.label('cvs_lgo')
    fb.op('JNotNull', reg=lch, offset='cvs_lok')  # not on the ballot: nothing to measure (a Diplomatic Congresses ballot then asks none)
    fb.op('JEq', a=cng, b=zi, offset='cvs_end')
    fb.op('Mov', dst=want, src=zi)
    fb.op('JAlways', offset='cvs_end')
    fb.label('cvs_lok')
    facs2, nf2 = _faction_list(fb, b, st, 'cvs_end')
    iy = fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=iy, src=zi)
    b.loop_head('cvs_y')
    fb.op('JSGte', a=iy, b=nf2, offset='cvs_ym')
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs2, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JNull', reg=y, offset='cvs_y')
    fb.op('JEq', a=y, b=fac, offset='cvs_y')
    d0 = fb.reg(i32)
    fb.op('Mov', dst=d0, src=dside)
    _tally(fb, b, cx, b.call(CR + 'getPlayerVoteDetails', tr, y), ch, lch, dside, lside)
    fb.op('JSLte', a=dside, b=d0, offset='cvs_yn')  # votes of y landed on our choice: y is a named supporter
    fb.op('Mov', dst=sk, src=b.call('$String.__add__', sk, b.cast(fb.get(y, 'kind'), 'String')))
    fb.op('Mov', dst=sk, src=b.call('$String.__add__', sk, sep))
    fb.op('JAlways', offset='cvs_y')
    # observed conduct (ours to read only, pair map CN_CONDUCT `cncd`: faction -> time): a faction publicly at war with the
    # leader that has already voted and put nothing on our choice (it abstained, or backed the leader or a rival). Sparse: one
    # entry per such voter, rewritten at each of our ballots
    fb.label('cvs_yn')
    fb.op('JNull', reg=ldf, offset='cvs_y')
    fb.op('JFalse', cond=b.call(LM + 'hasCommited', lm, y), offset='cvs_y')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, y, ldf), offset='cvs_y')
    fb.op('Incr', dst=abn)
    fb.op('Mov', dst=abk, src=b.call('$String.__add__', abk, b.cast(fb.get(y, 'kind'), 'String')))
    fb.op('Mov', dst=abk, src=b.call('$String.__add__', abk, sep))
    tcd = fb.reg(f64)
    fb.op('Mov', dst=tcd, src=b.field(st, 'time'))
    b.call('haxe.ds.ObjectMap.set', _pair_map(fb, b, cx, CN_CONDUCT, fac), fb.dyn(y), fb.dyn(tcd))
    fb.op('JAlways', offset='cvs_y')
    fb.label('cvs_ym')
    # the minor houses' ballot (`votes.map` key EFaction("MinorHouses"), placed when the Votes phase opens)
    vh = cx.t('logic.state.VoteHolder')
    vnames = [k.name.resolve(cx.code) for k in cx.code.types[vh].definition.constructs]
    vts = b.field(tr, 'votes')
    fb.op('JNull', reg=vts, offset='cvs_ld')
    vmap = b.field(vts, 'map')
    fb.op('JNull', reg=vmap, offset='cvs_ld')
    key = fb.reg(vh)
    fb.op('MakeEnum', dst=key, construct=vnames.index('EFaction'), args=[fb.string('MinorHouses')])
    mdet = b.cast(b.call('haxe.ds.BalancedTree.get', b.cast(vmap, 'haxe.ds.EnumValueMap'), fb.dyn(key)),
                  'hl.types.ArrayObj')
    d0m = fb.reg(i32)
    fb.op('Mov', dst=d0m, src=dside)
    _tally(fb, b, cx, mdet, ch, lch, dside, lside)
    fb.op('JSLte', a=dside, b=d0m, offset='cvs_ld')
    fb.op('Mov', dst=sk, src=b.call('$String.__add__', sk, fb.string('MinorHouses,')))
    fb.label('cvs_ld')
    # what the leader may still cast on its choice: nothing once it committed
    fb.op('JNull', reg=ldf, offset='cvs_ln')
    fb.op('JEq', a=ldf, b=fac, offset='cvs_ln')  # a Diplomatic Congresses rival that is us: our votes to come are ours to place
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, ldf), offset='cvs_ln')
    fb.op('Mov', dst=ldr, src=b.call(LM + 'getFactionVotesLeft', lm, tr, ldf,
                                     _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    # a leader whose ballot is placed on this resolution is read like any placed ballot (`_pending`): it is on the open
    # tally (`lside`) and may still move CN_TENT_MARGIN, not all it could cast (0152d5b did this for `lost` / `cut` / `topup`)
    fb.op('JSLte', a=b.call(CR + 'getPlayerVotes', tr, ldf), b=zi, offset='cvs_ln')
    fb.op('JSLte', a=ldr, b=b.const('i32', CN_TENT_MARGIN), offset='cvs_ln')
    fb.op('Mov', dst=ldr, src=b.const('i32', CN_TENT_MARGIN))
    fb.label('cvs_ln')
    ldp = fb.reg(i32)  # the rival's own votes to come, before the later free votes join (the pool below reads it)
    fb.op('Mov', dst=ldp, src=ldr)
    _later_free(fb, b, cx, lm, tr, fac, ldf, facs2, nf2, cng, ldr)  # Diplomatic Congresses: the free votes of every faction still to commit (a candidate may vote for another)
    need = fb.reg(i32)
    fb.op('Add', dst=need, a=lside, b=ldr)
    fb.op('Add', dst=need, a=need, b=one)
    fb.op('Sub', dst=need, a=need, b=dside)
    fb.op('JSGt', a=need, b=zi, offset='cvs_ask')
    fb.op('Mov', dst=want, src=zi)
    fb.op('JAlways', offset='cvs_end')
    fb.label('cvs_ask')
    # the factions that have not voted yet (not committed, not the leader): the ones publicly at war with the leader may
    # add votes where they decide (logged, `pl` / `nd`, never counted: another faction's objective is its private plan, so
    # no share of the margin is assumed to be paid by it; the next voter sees the votes that landed and pays the rest).
    # The others may still put what they can cast (`getFactionVotesLeft`) on the leader's choice: `van`, covered by this ballot.
    cdm = _pair_map(fb, b, cx, CN_CONDUCT, fac)
    tnow, cage = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=tnow, src=b.field(st, 'time'))
    nwc, pv = fb.reg(f64), fb.reg(f64)  # the council number; the council a faction's full logic last ran for (CN_VOTED)
    fb.op('ToSFloat', dst=nwc, src=b.call(LM + 'get_currentCouncilNumber', lm))
    iz = fb.reg(i32)
    z = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=iz, src=zi)
    b.loop_head('cvs_z')
    fb.op('JSGte', a=iz, b=nf2, offset='cvs_zm')
    fb.op('Mov', dst=z, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs2, iz), 'ent.Faction'))
    fb.op('Incr', dst=iz)
    fb.op('JNull', reg=z, offset='cvs_z')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', z), offset='cvs_z')  # eliminated: keeps its Influence, casts no vote
    fb.op('JEq', a=z, b=fac, offset='cvs_z')
    fb.op('JEq', a=z, b=ldf, offset='cvs_z')
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, z), offset='cvs_z')
    fb.op('JEq', a=cng, b=zi, offset='cvs_zn')
    # Diplomatic Congresses: the factions at war with the rival that have not run their ballot yet join the same public pool as a
    # deny ballot's (`pl` / `nd`; their votes are never counted as covering, `emit_cg_share` only splits what none covers alone)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, z, ldf), offset='cvs_z')
    fb.op('JAlways', offset='cvs_zp')
    fb.label('cvs_zn')
    fb.op('JNull', reg=ldf, offset='cvs_zv')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, z, ldf), offset='cvs_zv')
    fb.label('cvs_zp')
    # the pool (`pl` / `nd`): the factions publicly at war with the leader that have not run their ballot logic this council
    # (a ballot already placed is final and sits on the open tally) and are not an apparent ally that voted elsewhere lately
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_VOTED), z, 'cvs_zo', dst=pv)
    fb.op('JSGte', a=pv, b=nwc, offset='cvs_z')
    fb.label('cvs_zo')
    _age(fb, b, cx, cdm, z, tnow, 'cvs_zq', dst=cage)
    fb.op('JSGte', a=cage, b=b.const('f64', CN_DEF_TTL), offset='cvs_zq')
    fb.op('Incr', dst=dfn)
    fb.op('JAlways', offset='cvs_z')
    fb.label('cvs_zq')
    fb.op('Add', dst=pl, a=pl, b=b.call(LM + 'getFactionVotesLeft', lm, tr, z,
                                        _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.op('Incr', dst=ndn)
    fb.op('JAlways', offset='cvs_z')
    fb.label('cvs_zv')
    fb.op('Add', dst=van, a=van, b=b.call(LM + 'getFactionVotesLeft', lm, tr, z,
                                          _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.op('JAlways', offset='cvs_z')
    fb.label('cvs_zm')
    # Diplomatic Congresses: the margin is covered by our own votes plus the votes already on our choice (`dside`, in `need`);
    # not coverable so, we spend nothing (the Influence stays for the war chest). A partner's votes still to come are not
    # counted: where they go is its own decision (`pl` only logs them), and the votes a partner has cast on our choice
    # already are
    fb.op('JEq', a=cng, b=zi, offset='cvs_zs')
    # what it may spend: the free votes plus the Influence above its reserves (1 Influence a vote beyond the free ones); a
    # besieged main base keeps no pact money here (BREAK_RESERVE: peace by this vote beats one pact, REVERSING)
    rvq, lmf = fb.reg(f64), fb.reg(f64)
    inf_reserve(fb, b, cx, fac, rvq)
    _map_val(fb, b, cx, _global_map(fb, b, cx, BREAK_RESERVE), fac, 'cvs_nb', dst=lmf)
    fb.op('Mov', dst=rvq, src=b.const('f64', 0))
    fb.label('cvs_nb')
    fb.op('Sub', dst=lmf, a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)), b=rvq)
    fb.op('JSGte', a=lmf, b=b.const('f64', 0), offset='cvs_np')
    fb.op('Mov', dst=lmf, src=b.const('f64', 0))
    fb.label('cvs_np')
    lim = fb.reg(i32)
    fb.op('Add', dst=lim, a=b.to_int(lmf), b=b.call(CR + 'getFreeVotes', tr, fac))
    fb.op('JSLte', a=want, b=lim, offset='cvs_nl')
    fb.op('Mov', dst=want, src=lim)
    fb.label('cvs_nl')
    fb.op('JSGt', a=need, b=want, offset='cvs_zx')
    fb.op('JAlways', offset='cvs_nsh')
    fb.label('cvs_zx')
    # a rival that has not placed its ballot may still cast its whole stock (`ldr`, 1600 in govlead 065454 g4803): no pool share
    # is paid against that. A partner it counts on may back another candidate (Fremen backed Smugglers, who backed Fremen),
    # and the last voter, who sees the placed votes, decides: killplan 052625's pool faced a rival whose 343 votes were placed
    fb.op('JSLte', a=ldp, b=b.const('i32', CN_TENT_MARGIN), offset='cvs_zk')
    fb.op('Mov', dst=want, src=zi)
    fb.op('JAlways', offset='cvs_end')
    fb.label('cvs_zk')
    emit_cg_share(fb, b, cx, need, want, pl, ndn, step, pf, 'cvs_end')  # not coverable alone: the pool's equal share, else none
    fb.label('cvs_zs')  # deny: the whole margin (no cost is shared with a faction whose votes are not on our choice yet)
    fb.label('cvs_nsh')
    nq = fb.reg(f64)
    w2 = fb.reg(i32)
    fb.op('ToSFloat', dst=nq, src=need)
    fb.op('Add', dst=nq, a=nq, b=b.const('f64', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=nq, a=nq, b=step)
    fb.op('Mul', dst=w2, a=b.to_int(nq), b=b.const('i32', CN_VOTE_STEP))
    fb.op('JEq', a=cng, b=zi, offset='cvs_wr')  # Diplomatic Congresses: the margin is within `want`; rounding up never asks more than it
    fb.op('JSLte', a=w2, b=want, offset='cvs_wr')
    fb.op('Mov', dst=w2, src=want)
    fb.label('cvs_wr')
    fb.op('JSLte', a=w2, b=want, offset='cvs_cov')  # (equal: the ask is every vote there is, also coverable for a Diplomatic Congresses ballot)
    fb.op('JEq', a=cng, b=zi, offset='cvs_fre')
    fb.op('Mov', dst=want, src=zi)  # a lost Diplomatic Congresses ballot keeps the Influence (the war chest)
    fb.op('JAlways', offset='cvs_end')
    # deny, margin not coverable by our votes plus the ones already on our choice: only the votes that cost no Influence (the
    # vote income, `getFactionPlacedInfluence` charges the cast votes beyond it) go on our choice, so the next denier sees
    # them and pays only what is still uncovered when it votes (docs/AI-POLICY.md; pivot4 council 8: the first voter paid
    # 190 of 190 Influence for a margin its own votes could not cover, the later ones' income votes alone would have)
    fb.label('cvs_fre')
    fq, fpc = fb.reg(f64), fb.reg(f64)
    fw, sfq, sfl2 = (fb.reg(i32) for _ in range(3))
    fb.op('Mov', dst=fw, src=zi)
    fb.op('Mov', dst=fq, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CN_RES_VOTE)))
    fb.op('JSLte', a=fq, b=b.const('f64', 0), offset='cvs_frz')
    fb.op('SDiv', dst=fq, a=fq, b=step)
    fb.op('Mul', dst=fw, a=b.to_int(fq), b=b.const('i32', CN_VOTE_STEP))
    fb.op('JSLte', a=fw, b=want, offset='cvs_frz')
    fb.op('Mov', dst=fw, src=want)  # never above every vote the engine still takes
    fb.label('cvs_frz')
    capw = fb.reg(i32)  # the votes this faction may cast (`want` before the free-only fallback)
    fb.op('Mov', dst=capw, src=want)
    fb.op('Mov', dst=want, src=fw)
    fb.op('Mov', dst=fre, src=one)
    # pooled: the factions publicly at war with the leader that have not run yet (`pl`, `nd`) can together cover what none
    # covers alone (govlead 012646 council 1: caps 1300 / 1244 / 1200 against ~1455, each cast free votes and assumed the
    # next paid; pooled 3744). Each pays an equal share of the margin left (`w2`: this faction's own and every one still to
    # come, `nd` + 1), at least what the others' caps cannot carry (`w2` less the pool) and at least the free votes; the
    # next denier sees these votes on the open ballot and pays the rest, so the last one covers what is left. Not pooled
    # (the caps together fall short): the free-only fallback above, which pivot4 C8 needed (6214920)
    fb.op('JSLte', a=ndn, b=zi, offset='cvs_end')
    fb.op('Add', dst=sfq, a=capw, b=pl)
    fb.op('JSLt', a=sfq, b=w2, offset='cvs_end')
    fb.op('ToSFloat', dst=fq, src=w2)
    fb.op('ToSFloat', dst=fpc, src=ndn)
    fb.op('Add', dst=fpc, a=fpc, b=b.const('f64', 1))
    fb.op('SDiv', dst=fq, a=fq, b=fpc)
    fb.op('SDiv', dst=fq, a=fq, b=step)
    fb.op('Add', dst=fq, a=fq, b=b.const('f64', 0.9999))
    fb.op('Mul', dst=sfq, a=b.to_int(fq), b=b.const('i32', CN_VOTE_STEP))  # the equal share
    fb.op('Sub', dst=sfl2, a=w2, b=pl)
    fb.op('JSLte', a=sfl2, b=zi, offset='cvs_ps')
    fb.op('ToSFloat', dst=fq, src=sfl2)
    fb.op('Add', dst=fq, a=fq, b=b.const('f64', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=fq, a=fq, b=step)
    fb.op('Mul', dst=sfl2, a=b.to_int(fq), b=b.const('i32', CN_VOTE_STEP))  # what the others cannot carry
    fb.op('JSLte', a=sfl2, b=sfq, offset='cvs_ps')
    fb.op('Mov', dst=sfq, src=sfl2)
    fb.label('cvs_ps')
    fb.op('JSLte', a=sfq, b=capw, offset='cvs_pc')
    fb.op('Mov', dst=sfq, src=capw)
    fb.label('cvs_pc')
    fb.op('JSLte', a=sfq, b=fw, offset='cvs_end')  # never below the free votes
    fb.op('Mov', dst=want, src=sfq)
    fb.op('Mov', dst=shd, src=sfq)  # the share the others could carry: sfq less what they cannot (`sfl2` above, when > 0)
    fb.op('JSLte', a=sfl2, b=zi, offset='cvs_sh')
    fb.op('Sub', dst=shd, a=sfq, b=sfl2)
    fb.op('JSGte', a=shd, b=zi, offset='cvs_sh')
    fb.op('Mov', dst=shd, src=zi)
    fb.label('cvs_sh')
    fb.op('Mov', dst=fre, src=zi)
    fb.op('Mov', dst=pf, src=one)
    fb.op('JAlways', offset='cvs_end')
    fb.label('cvs_cov')
    # it also covers the votes the factions that have not committed (and are not publicly at war with the leader) may
    # still cast on the leader's choice, when the stock affords it
    fb.op('JSLte', a=van, b=zi, offset='cvs_fin')
    w3 = fb.reg(i32)
    fb.op('Add', dst=w3, a=need, b=van)
    fb.op('ToSFloat', dst=nq, src=w3)
    fb.op('Add', dst=nq, a=nq, b=b.const('f64', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=nq, a=nq, b=step)
    fb.op('Mul', dst=w3, a=b.to_int(nq), b=b.const('i32', CN_VOTE_STEP))
    fb.op('JSGte', a=w3, b=want, offset='cvs_fin')
    fb.op('Mov', dst=w2, src=w3)
    fb.label('cvs_fin')
    fb.op('Mov', dst=want, src=w2)
    fb.label('cvs_end')
    fb.op('JNotEq', a=isd, b=zi, offset='cvs_set')  # deny replaces vanilla's ballot on the resolution, even by fewer votes
    fb.op('JSLte', a=want, b=cur, offset='cv_end')
    fb.label('cvs_set')
    exr = fb.reg(i32)
    fb.op('Sub', dst=exr, a=want, b=cur)
    fb.op('JSLte', a=exr, b=zi, offset='cvs_ro')
    lgl = fb.reg(i32)  # the room only a leading ballot can give: what the ballot needs beyond the pooled share
    fb.op('Sub', dst=lgl, a=exr, b=shd)
    fb.op('JSGt', a=lgl, b=zi, offset='cvs_lg')
    fb.op('Mov', dst=lgl, src=zi)
    fb.label('cvs_lg')
    emit_shed(fb, b, cx, helpers, fac, st, lm, arr, np_, tr, obj, False, exr, lgl)  # room for the ballot
    # setVotes is refused when the room is short (REVERSING "Vote and invest path"): the pooled share beyond the mandatory
    # part is only what the losing ballots' room carries, the deniers after us see it and pay the rest
    rmq = fb.reg(f64)
    rmw = fb.reg(i32)
    fb.op('Add', dst=rmw, a=cur, b=b.call(LM + 'getFactionVotesLeft', lm, tr, fac, _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.op('JSLte', a=want, b=rmw, offset='cvs_ro')
    fb.op('ToSFloat', dst=rmq, src=rmw)
    fb.op('SDiv', dst=rmq, a=rmq, b=step)
    fb.op('Mul', dst=want, a=b.to_int(rmq), b=b.const('i32', CN_VOTE_STEP))
    fb.label('cvs_ro')
    inf0 = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))
    b.call('logic.ai.Politics.setVotes', 0, tr, ch, want)
    # the other paid ballots kept must fit what the stock can pay beyond the reserve: a ballot we could not cover (`fre`)
    # leaves the objective's reserve unused this council, so only the war / break chests count
    sfl, sfa = fb.reg(f64), fb.reg(f64)
    fb.op('JSLte', a=want, b=zi, offset='cvs_rw')  # nothing to fund (the deniers' public ballots cover it): the objective's reserve is unused
    fb.op('JEq', a=fre, b=zi, offset='cvs_rf')
    fb.label('cvs_rw')
    inf_reserve(fb, b, cx, fac, sfl, False)
    fb.op('JAlways', offset='cvs_ra')
    fb.label('cvs_rf')
    inf_reserve(fb, b, cx, fac, sfl)
    fb.label('cvs_ra')
    fb.op('Sub', dst=sfa, a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)), b=sfl)
    emit_shed(fb, b, cx, helpers, fac, st, lm, arr, np_, tr, obj, True, sfa, shd)
    now = b.call(CR + 'getPlayerVotes', tr, fac)
    pi = b.call(LM + 'getFactionPlacedInfluence', lm, fac, _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2))
    ok = fb.reg(i32)
    fb.op('Mov', dst=ok, src=zi)
    fb.op('JSLt', a=now, b=want, offset='cv_log')
    fb.op('Mov', dst=ok, src=one)
    fb.label('cv_log')
    ldt = fb.reg(i32)
    fb.op('Add', dst=ldt, a=lside, b=ldr)
    # the ballot's own choice (ch: the candidate's kind, or yes / no), the supporters whose votes were on it when we voted
    # (sk, observed, the only support counted), whether the pick came from the public first pass (ag), and the fallback
    # when the ballot is not coverable (fl keep: no Influence spent, kept for the war chest)
    chs, fls = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    _choice_text(fb, b, cx, ch, chs)
    fb.op('Mov', dst=fls, src=fb.string('-'))
    flk = _uid('cvfl')
    fb.op('JEq', a=cng, b=zi, offset=flk)
    fb.op('JSGt', a=want, b=zi, offset=flk)
    fb.op('Mov', dst=fls, src=fb.string('keep'))
    fb.op('JNotNull', reg=rvc, offset=flk)
    fb.op('Mov', dst=fls, src=fb.string('none'))  # no rival can reach a vote: nothing at stake
    fb.label(flk)
    flf = _uid('cvff')
    fb.op('JEq', a=fre, b=zi, offset=flf)
    fb.op('Mov', dst=fls, src=fb.string('free'))
    fb.label(flf)
    flp = _uid('cvfp')
    fb.op('JEq', a=pf, b=zi, offset=flp)
    fb.op('Mov', dst=fls, src=fb.string('pool'))
    fb.label(flp)
    flz = _uid('cvfz')
    fb.op('JEq', a=szf, b=zi, offset=flz)
    fb.op('Mov', dst=fls, src=fb.string('size'))
    fb.op('JNotEq', a=szf, b=b.const('i32', 2), offset=flz)
    fb.op('Mov', dst=fls, src=fb.string('wait'))
    fb.label(flz)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'vote'), ('r', b.cast(fb.get(tr, 'kind'), 'String')), ('n', now),
             ('want', want), ('cap', tot), ('ld', ldt), ('sd', dside), ('nd', ndn), ('va', van), ('pl', pl), ('inf', inf0),
             ('inf2', pi), ('obj', obj), ('res', ok), ('ch', chs), ('sk', sk), ('ag', shr), ('fl', fls), ('cgs', scb), ('cgr', scr), ('ab', abn), ('ak', abk), ('df', dfn),
             ('vd', bks.plan_did(fb, b, cx, fac))])
    fb.op('JAlways', offset='cv_end')
    # Diplomatic Congresses with no candidate at all outside the leader (the member pick found none): our ballot on it is
    # removed, the paid and the free votes alike (vanilla's own ballot, placed before this wrapper, may have backed the leader)
    fb.label('cv_abs')
    ab0 = fb.reg(i32)
    fb.op('Mov', dst=ab0, src=b.call(CR + 'getPlayerVotes', cg, fac))
    fb.op('JSLte', a=ab0, b=zi, offset='cv_trim')
    cab = b.cast(fb.get(cg, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=cab, offset='cv_trim')
    fb.op('JSLte', a=b.field(cab, 'length'), b=zi, offset='cv_trim')
    cab0 = b.cast(b.call('hl.types.ArrayObj.getDyn', cab, zi), 'EResolutionChoice')
    fb.op('JNull', reg=cab0, offset='cv_trim')
    b.call('logic.ai.Politics.setVotes', 0, cg, cab0, zi)
    ab1 = fb.reg(i32)
    fb.op('Mov', dst=ab1, src=b.call(CR + 'getPlayerVotes', cg, fac))
    ab2 = fb.reg(i32)
    fb.op('Mov', dst=ab2, src=zi)
    fb.op('JSGt', a=ab1, b=zi, offset='cv_abl')
    fb.op('Mov', dst=ab2, src=one)
    fb.label('cv_abl')
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'abstain'), ('r', 'DiplomaticCongresses'), ('n', ab0), ('want', zi),
             ('obj', 'diplomatic_congresses'), ('res', ab2), ('fl', 'abstain')])
    # the objective's resolution is not on the agenda: vanilla's ballot stands, but the Influence it pays must leave the
    # reserve (CN_RESERVE, the contest-sized stock the objective needs at its next council) in the stock. The reserve is for
    # the objective's NEXT council, so this council's ballots are cut only as far as the paid part needs, in agenda order: a
    # ballot's choice is readable (`getPlayerVoteDetails`) and `setVotes` replaces it, so it is scaled down by the votes the
    # excess Influence buys (the paid part is the cast votes beyond the vote income, `getFactionPlacedInfluence`), never
    # below the votes the vote income covers (they cost nothing). Never touched: the objective's own resolution `tr`
    # (sized by the rules in the first call, set again for a later call at `cv_ag`) and a charter we own (a refresh).
    # Overturns the whole-ballot drop (1b1d2ad "cannot be scaled down": the choice IS readable, REVERSING "Vote timing"), made
    # harmful by 0152d5b, which runs it again on every later call of the council (C1 govlead 023737: the 1020 on CouncilSpeaker, the Governor
    # prerequisite, went to 0 though 100 income votes alone beat the minor houses' 26; C7 / C9: the deny ballot sized in the
    # first call vanished in the second).
    fb.label('cv_trim')
    zf = b.const('f64', 0)
    rv = fb.reg(f64)
    inf_reserve(fb, b, cx, fac, rv)
    # the ballots that win by more than the opposition can still add are cut to the margin (`cut`), the ones that fall short
    # of it by an affordable step are raised once no faction can answer (`topup`), then the ones the open ballot decides
    # against whatever is left to add are removed (`lost`), and again after a `trim`, whose remainder may be hopeless
    # (govlead 050737 C6: 200 votes, 100 paid, lost)
    emit_surplus_cut(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, rv, gv, cg, 'cv_ts')
    fb.label('cv_ts')
    emit_lost_then_lead(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, 'cv_tl')   # `lost`, then the leader ballot (rules/councillead.py)
    fb.label('cv_tl')
    fb.op('JSLte', a=rv, b=zf, offset='cv_end')
    allow, pif = fb.reg(f64), fb.reg(f64)
    stock = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))
    fb.op('Sub', dst=allow, a=stock, b=rv)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    pi0 = fb.reg(i32)
    fb.op('Mov', dst=pi0, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('ToSFloat', dst=pif, src=pi0)
    fb.op('JSLte', a=pif, b=allow, offset='cv_end')
    # a besieged main base (BREAK_RESERVE, rules/peace.py) keeps the vanilla Diplomatic Congresses ballot: the winner's forced
    # truce ends every war it is in at once (docs/REVERSING.md "Diplomatic Congresses"), the better use of the stock than the pact
    bkx, bkf = fb.reg(i32), fb.reg(f64)
    fb.op('Mov', dst=bkx, src=zi)
    _map_val(fb, b, cx, _global_map(fb, b, cx, BREAK_RESERVE), fac, 'cv_nb', dst=bkf)
    fb.op('Mov', dst=bkx, src=one)
    fb.label('cv_nb')
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('cv_t')
    fb.op('JSGte', a=j, b=np_, offset='cv_td')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset='cv_t')
    fb.op('JEq', a=r, b=tr, offset='cv_t')  # the objective's own ballot, sized by the rules
    fb.op('JEq', a=bkx, b=zi, offset='cv_ns')
    fb.op('JEq', a=r, b=cg, offset='cv_t')
    fb.label('cv_ns')
    fb.op('JEq', a=b.call(RM + 'getCharterOwner', resm, b.cast(fb.get(r, 'kind'), 'String')), b=fac, offset='cv_t')  # our own charter
    emit_skip_own_charter(fb, b, cx, r, fac, gk, 'cv_t')  # a charter candidacy we paid the investment for (surp): `cut` / `topup` / `lost` judge it
    tmn, tfr, tkp = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=tmn, src=b.call(CR + 'getPlayerVotes', r, fac))
    fb.op('Mov', dst=tfr, src=b.call(CR + 'getFreeVotes', r, fac))
    fb.op('JSLte', a=tmn, b=tfr, offset='cv_t')
    tdt = b.call(CR + 'getPlayerVoteDetails', r, fac)
    fb.op('JNull', reg=tdt, offset='cv_t')
    fb.op('JSLte', a=b.field(tdt, 'length'), b=zi, offset='cv_t')
    te0 = b.call('hl.types.ArrayObj.getDyn', tdt, zi)
    fb.op('JNull', reg=te0, offset='cv_t')
    to0 = fb.get(te0, 'voteOption')
    fb.op('JNull', reg=to0, offset='cv_t')
    tmc = fb.reg(cx.t('EResolutionChoice'))
    fb.op('Mov', dst=tmc, src=b.cast(to0, 'EResolutionChoice'))
    # votes to shed = the Influence over the allowance / the Influence one paid vote costs (the engine's own charge over the
    # cast votes beyond the income), up to a step; the ballot keeps at least its free votes
    tpl, tin, tun, tsh = (fb.reg(f64) for _ in range(4))
    fb.op('ToSFloat', dst=pif, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('JSLte', a=pif, b=allow, offset='cv_td')
    fb.op('ToSFloat', dst=tpl, src=b.call(LM + 'getFactionTotalPlacedVotes', lm, fac))
    fb.op('Mov', dst=tin, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CN_RES_VOTE)))
    fb.op('Sub', dst=tpl, a=tpl, b=tin)
    fb.op('JSLte', a=tpl, b=zf, offset='cv_td')
    fb.op('JSLte', a=pif, b=zf, offset='cv_td')
    fb.op('SDiv', dst=tun, a=pif, b=tpl)
    fb.op('Sub', dst=tsh, a=pif, b=allow)
    fb.op('SDiv', dst=tsh, a=tsh, b=tun)
    fb.op('Add', dst=tsh, a=tsh, b=b.const('f64', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=tsh, a=tsh, b=b.const('f64', CN_VOTE_STEP))
    fb.op('Mul', dst=tkp, a=b.to_int(tsh), b=b.const('i32', CN_VOTE_STEP))
    fb.op('Sub', dst=tkp, a=tmn, b=tkp)
    fb.op('JSGte', a=tkp, b=tfr, offset='cv_tk')
    fb.op('Mov', dst=tkp, src=tfr)
    fb.label('cv_tk')
    fb.op('JSGte', a=tkp, b=tmn, offset='cv_t')
    b.call('logic.ai.Politics.setVotes', 0, r, tmc, tkp)
    fb.op('ToSFloat', dst=pif, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('JSGt', a=pif, b=allow, offset='cv_t')
    fb.label('cv_td')
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'trim'), ('r', 'none'), ('n', b.to_int(pif)), ('want', b.to_int(rv)),
             ('inf', stock), ('inf2', pi0), ('obj', obj), ('res', one)])
    emit_lost_drop(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, 'cv_end')
    fb.label('cv_end')
    fb.end_try(g)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_council_commit(cx, helpers, new_ids):
    """Wrapper of `LandsraadManager.commitAction(f, phaseKind)`: an AI faction's commit of the Votes phase is held back until
    every AI faction that can still commit has placed its ballot this council, so the ballot stays open to the revisions of
    `build_council_vote` while the others place theirs (docs/REVERSING.md "Vote timing and the open ballot": vanilla placed the
    ballot and committed it in the same call, so the first voter never saw the others; `implSetVotes` refuses a committed
    faction). Held back = the original is called with an empty phase string, which `implInlineCommitAction` answers `Invalid`
    without touching anything (a human's commit, a vanilla faction's and every other phase pass through). Once all have
    placed (marker CN_VOTED = this council's number, set by our placeVotes wrapper at a faction's first call), one faction
    commits per turn, the first that has not in the state's faction list read from index (council number mod faction count)
    on, so the faction that commits first, blind to the later ballots, changes every council (govlead 023737: Harkonnen
    was the blind first mover at councils 2-4 and paid 230 and 850 Influence for ballots Fremen, always last, then beat
    at the minimal margin; a ballot is paid at the close win or lose, so the blind first mover carries the loss). The
    others wait for the engine's next AI update.
    No clock is read: `LandsraadState.isEnded` ends the Votes phase on the clock only in a timed (multiplayer) council
    (`checkEndTime`), and the phase's council time (300 s at the fast config) is not advanced the way game time is, so a
    release on the time left froze the first council of killplan 02:45 (build 5ef16ad). The release here needs only each
    AI faction's own placeVotes call, which the engine makes in the same closure as its commit (`checkAction("Votes")`:
    `placeVotes` then `commitAction`, every AI update while it has not committed). Row `cnact` act `commit` (`n` the AI
    factions that could still commit, `cap` 0)."""
    tid, args, ret_t, fb, b = _shell(cx, COMMIT)
    f64, i32 = cx.t('f64'), cx.t('i32')
    res = fb.reg(ret_t)
    zi = b.const('i32', 0)
    g = fb.try_()
    fb.op('JNull', reg=1, offset='cm_end')
    fb.op('JNull', reg=2, offset='cm_end')
    vanilla_gate(fb, b, 1, 'cm_end')
    fb.op('JFalse', cond=b.field(1, 'isAI'), offset='cm_end')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Votes'))), b=zi, offset='cm_end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='cm_end')
    facs, nf = _faction_list(fb, b, st, 'cm_end')
    n, iy, unr, start, dd, bd = (fb.reg(i32) for _ in range(6))
    nwc, pv = fb.reg(f64), fb.reg(f64)
    y, lead = fb.reg(cx.t('ent.Faction')), _nul(fb, cx.t('ent.Faction'))
    one = b.const('i32', 1)
    fb.op('Mov', dst=start, src=b.call(LM + 'get_currentCouncilNumber', 0))
    fb.op('JSLte', a=nf, b=zi, offset='cm_sd')  # an empty list: no turn to place (and no endless loop below)
    b.loop_head('cm_sl')  # start = council number mod faction count
    fb.op('JSLt', a=start, b=nf, offset='cm_sd')
    fb.op('Sub', dst=start, a=start, b=nf)
    fb.op('JAlways', offset='cm_sl')
    fb.label('cm_sd')
    fb.op('Mov', dst=bd, src=zi)
    fb.op('Mov', dst=n, src=zi)
    fb.op('Mov', dst=unr, src=zi)
    fb.op('Mov', dst=iy, src=zi)
    fb.op('ToSFloat', dst=nwc, src=b.call(LM + 'get_currentCouncilNumber', 0))
    vmg = _global_map(fb, b, cx, CN_VOTED)
    b.loop_head('cm_l')
    fb.op('JSGte', a=iy, b=nf, offset='cm_ld')
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JNull', reg=y, offset='cm_l')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset='cm_l')
    fb.op('JFalse', cond=b.field(y, 'isAI'), offset='cm_l')
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', 0, y), offset='cm_l')
    fb.op('JFalse', cond=b.call(LM + 'hasAction', 0, y), offset='cm_l')
    fb.op('Incr', dst=n)
    _map_val(fb, b, cx, vmg, y, 'cm_nr', dst=pv)
    fb.op('JSGte', a=pv, b=nwc, offset='cm_ra')
    fb.label('cm_nr')
    fb.op('Incr', dst=unr)  # its ballot is not placed yet this council
    fb.label('cm_ra')
    fb.op('Sub', dst=dd, a=iy, b=start)  # the distance of its list index (iy - 1) from the start, cyclic
    fb.op('Sub', dst=dd, a=dd, b=one)
    fb.op('JSGte', a=dd, b=zi, offset='cm_dp')
    fb.op('Add', dst=dd, a=dd, b=nf)
    fb.label('cm_dp')
    fb.op('JNull', reg=lead, offset='cm_set')
    fb.op('JSGte', a=dd, b=bd, offset='cm_l')
    fb.label('cm_set')
    fb.op('Mov', dst=lead, src=y)
    fb.op('Mov', dst=bd, src=dd)
    fb.op('JAlways', offset='cm_l')
    fb.label('cm_ld')
    fb.op('JSGt', a=unr, b=zi, offset='cm_hold')  # an AI faction has not placed its ballot yet
    fb.op('JEq', a=lead, b=1, offset='cm_log')  # our turn
    fb.label('cm_hold')
    fb.op('Mov', dst=2, src=fb.string(''))
    fb.op('JAlways', offset='cm_end')
    fb.label('cm_log')
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(1, 'kind')), ('act', 'commit'), ('r', 'Votes'), ('n', n), ('cap', zi),
             ('obj', 'none'), ('res', b.const('i32', 1))])
    fb.label('cm_end')
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def _redirect(cx, tid, w, what):
    """Point every direct call of function `tid` (except inside the wrapper `w`) at `w`; the count, or a ValueError."""
    n = 0
    for f in cx.code.functions:
        if f.findex.value == w:
            continue
        for op in f.ops:
            fn = op.df.get('fun')
            if fn is None or not op.op.startswith('Call') or op.op in ('CallClosure', 'CallMethod', 'CallThis'):
                continue
            if fn.value == tid:
                n += 1
                fn.value = w
    if not n:
        raise ValueError(f'council-observer: no direct call site of {what}')
    return n


def build_council_observer(cx, helpers, new_ids):
    """Build the closeVotes wrapper and point every direct call site of the original at it (module doc), and the
    placeVotes wrapper (the objective's ballot). Built last, with the other observers, so our own rules' calls would
    be seen too."""
    tid, w = build_council_close(cx, helpers, new_ids)
    n = _redirect(cx, tid, w, CLOSE)
    tid, w = build_council_vote(cx, helpers, new_ids)
    votes = _redirect(cx, tid, w, PLACE)
    tid, w = build_council_commit(cx, helpers, new_ids)
    return {'council-observer': n, 'council-votes': votes, 'council-commit': _redirect(cx, tid, w, COMMIT)}
