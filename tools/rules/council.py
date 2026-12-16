"""Landsraad council observer and the per-faction Governor finish estimate (docs/STRATEGIC-PLANS.md step 7, political
half: observation only, no vote, no investment; docs/REVERSING.md "Landsraad council" has the engine trace behind every
number here).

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
- `cnest` (per living faction, on a change of its limit, the first sighting or every CN_BEAT s): f, why (seed / chg /
  beat), lim, d% (days x100 to its earliest Governor win; 0 when none), el (eligible now), hold, sc (the Governor charter's
  investment score), ch (the charter chosen for the next council), nx% (days to the next council, 0 in one), gov, grem%,
  n (councils held).

The estimate (maps CN_FINISH / CN_LIMIT, one pass per CN_T s, one for all factions) is the faction's CAPABILITY, not
its intent. A sitting governor: the engine's own remaining time (`getGovernorRemainingTime`). Another faction that is
eligible now (`ResolutionManager.isEligible`: the data row's conditions per faction; standing, owning a charter, and for
the Fremen regions and sietches): days to the next council + the tenure (CN_GOV_DAYS, CN_GOV_DAYS_KANLY in Kanly). That
is a lower bound: it assumes the Governor charter is the next council's and the faction wins its vote. lim says whether
the charter is already set (`next`: chosen, or invested >= CN_CHARTER_MIN) or not (`charter`). Not eligible (`inel`) or
the Political victory off / Conquest (`off`: the charter is not available): no entry. Not modelled: when an ineligible
faction becomes eligible, the vote itself (read `cnf` / `cnv` of earlier councils), a LossOfRights proposal.

Readers (rules/victory.py, rules/bkill.py): ObjectMap CN_FINISH ('cnfin'): faction -> f64 days; CN_LIMIT ('cnlim'):
faction -> String. `gov_finish` loads one. Fails safe: each in a trap, the original called outside any trap."""
from rules.common import *  # noqa: F401,F403
from rules.dipobs import _shell, _call_orig, _nul

CLOSE = 'logic.state.LandsraadManager.closeVotes'
LM = 'logic.state.LandsraadManager.'
RM = 'logic.state.ResolutionManager.'
HRES = '$HResolutions.'


def gov_finish(fb, b, cx, fac, dst, missing):
    """f64 register `dst` = faction `fac`'s days to its earliest Governor win (CN_FINISH); jump to `missing` when the
    estimate is absent (not eligible, victory off, no main base, this pass not run yet)."""
    return _map_val(fb, b, cx, _global_map(fb, b, cx, CN_FINISH), fac, missing, dst=dst)


def _null_arg(fb, cx, fn_name, index):
    """A null register of argument `index`'s type of game function `fn_name` (Null<Bool>: the callee reads it as absent)."""
    f = cx.fn(fn_name)
    r = fb.reg(cx.code.types[f.type.value].definition.args[index].value)
    fb.op('Null', dst=r)
    return r


def _faction_list(fb, b, st, end):
    """(array, length) of the state's factions; jump to `end` when there is none."""
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=end)
    return facs, b.field(facs, 'length')


def _governor_kind(fb, b, cx, end):
    """(ginst, gk): the Game instance and the Governor charter's id String (`Game.getGovernorKind`); jump to `end`
    when the game is not up."""
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    ginst = b.field(gm, 'inst')
    fb.op('JNull', reg=ginst, offset=end)
    return ginst, b.call('Game.getGovernorKind', ginst)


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
    row = _nul(fb, dyn)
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
    fb.op('JNotEq', a=b.call('String.__compare', gk, eid), b=zi, offset='cn_av')
    fb.op('Mov', dst=row, src=e)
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
    # is the Governor charter the next council's: chosen, or invested to the minimum
    sc = fb.reg(i32)
    fb.op('Mov', dst=sc, src=b.call(LM + 'getCharterPriority', lm, gk))
    chosen = fb.get(lm, 'data', 'choosenCharter')
    rdy = fb.reg(i32)
    fb.op('Mov', dst=rdy, src=zi)
    fb.op('JNull', reg=chosen, offset='cn_nch')
    fb.op('JNotEq', a=b.call('String.__compare', gk, chosen), b=zi, offset='cn_nch')
    fb.op('Mov', dst=rdy, src=one)
    fb.label('cn_nch')
    fb.op('JSGte', a=rdy, b=one, offset='cn_rdy')
    fb.op('JSLt', a=sc, b=b.const('i32', CN_CHARTER_MIN), offset='cn_rdy')
    fb.op('Mov', dst=rdy, src=one)
    fb.label('cn_rdy')
    cn = b.call(LM + 'get_currentCouncilNumber', lm)
    gkind = fb.get(gov, 'kind')
    facs, nf = _faction_list(fb, b, st, 'end')
    fin, limm, cnll, cnlt = (_global_map(fb, b, cx, nm) for nm in (CN_FINISH, CN_LIMIT, 'cnll', 'cnlt'))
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
    _age(fb, b, cx, cnlt, x, t, 'cn_seed', dst=age)
    fb.op('JSLt', a=age, b=b.const('f64', CN_BEAT), offset='cn_nl')
    fb.op('Mov', dst=why, src=fb.string('beat'))
    fb.op('JAlways', offset='cn_dec')
    fb.label('cn_seed')
    fb.op('Mov', dst=why, src=fb.string('seed'))
    fb.label('cn_dec')
    b.call('haxe.ds.ObjectMap.set', cnlt, fb.dyn(x), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'cnest',
            [('f', fb.get(x, 'kind')), ('why', why), ('lim', lim), ('d%', d), ('el', el), ('hold', hold), ('sc', sc),
             ('ch', chosen), ('nx%', nx), ('gov', gkind), ('grem%', grem), ('n', cn)])
    fb.label('cn_nl')
    b.call('haxe.ds.ObjectMap.set', cnll, fb.dyn(x), fb.dyn(lim))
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
    cm = b.call(LM + 'hasCommited', 0, x)
    acc = b.call('ent.Faction.hasAccessToLandsraad', x)
    _log_ev(fb, b, cx, helpers, 'cnf',
            [('f', fb.get(x, 'kind')), ('n', n), ('inf', inf), ('cv%', cv), ('us', us), ('pl', pl), ('pi', pi),
             ('cm', cm), ('acc', acc), ('sd', sd)])
    fb.op('JAlways', offset='cc_f')
    fb.label('cc_pe')
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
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


def build_council_observer(cx, helpers, new_ids):
    """Build the closeVotes wrapper and point every direct call site of the original at it (module doc). Built last, with
    the other observers, so our own rules' calls would be seen too."""
    tid, w = build_council_close(cx, helpers, new_ids)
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
        raise ValueError(f'council-observer: no direct call site of {CLOSE}')
    return {'council-observer': n}
