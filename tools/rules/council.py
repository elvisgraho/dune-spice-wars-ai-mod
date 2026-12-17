"""Landsraad council observer and the per-faction Governor finish estimate (docs/AI-POLICY.md, political
half: the observation, the per-faction objective, the Influence reserve, one charter-investment click per pass and the
ballot wrapper of `Politics.placeVotes` (`_objective`, `build_council_vote`; docs/AI-POLICY.md "Council steering", rows
`cnobj` / `cnact`, maps CN_OBJ / CN_RESERVE, reader `inf_reserve`); docs/REVERSING.md "Landsraad council" has the engine
trace behind every number here).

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
  investment score), ch (the charter chosen for the next council), cs (the best score among the other eligible charters), nx% (days to the next council, 0 in one), gov, grem%,
  n (councils held).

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
from rules.dipobs import _shell, _call_orig, _nul
from rules.vgate import vanilla_gate

CLOSE = 'logic.state.LandsraadManager.closeVotes'
PLACE = 'logic.ai.Politics.placeVotes'
LM = 'logic.state.LandsraadManager.'
RM = 'logic.state.ResolutionManager.'
CR = 'logic.state.CouncilResolution.'
HRES = '$HResolutions.'


def inf_reserve(fb, b, cx, fac, dst):
    """f64 register `dst` = the Influence faction `fac` must keep for its council objective (CN_RESERVE) or for the war
    on the leader its plan names (WAR_RESERVE, the larger of the two), 0 when it has none. The one reader other Influence
    spenders call: they add it to their own floor (docs/AI-POLICY.md council, war chest)."""
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    done = _uid('cnrs')
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_RESERVE), fac, done, dst=dst)
    fb.label(done)
    # the war chest (WAR_RESERVE): the quote of the war on the leader our plan names, until it is declared. The larger of
    # the two holds: the same stock pays for either.
    war, wdone = fb.reg(cx.t('f64')), _uid('cnrw')
    _map_val(fb, b, cx, _global_map(fb, b, cx, WAR_RESERVE), fac, wdone, dst=war)
    fb.op('JSLte', a=war, b=dst, offset=wdone)
    fb.op('Mov', dst=dst, src=war)
    fb.label(wdone)
    return dst


def _pair_map(fb, b, cx, name, fac):
    """ObjectMap key -> value for faction `fac` under global map `name` (created when missing). Lives here because
    rules/pairs.py imports this module (and re-exports it for dmz / strat / peace)."""
    outer = _global_map(fb, b, cx, name)
    got = b.call('haxe.ds.ObjectMap.get', outer, fb.dyn(fac))
    inner = fb.reg(cx.t('haxe.ds.ObjectMap'))
    have, done = _uid('pmh'), _uid('pmd')
    fb.op('JNotNull', reg=got, offset=have)
    fb.op('New', dst=inner)
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value, arg0=inner)
    b.call('haxe.ds.ObjectMap.set', outer, fb.dyn(fac), fb.dyn(inner))
    fb.op('JAlways', offset=done)
    fb.label(have)
    fb.op('Mov', dst=inner, src=b.cast(got, 'haxe.ds.ObjectMap'))
    fb.label(done)
    return inner


def _mstr(fb, b, m, key, dst, missing):
    """dst (String register) = map `m`[key]; jump to `missing` when absent."""
    v = b.call('haxe.ds.ObjectMap.get', m, fb.dyn(key))
    fb.op('JNull', reg=v, offset=missing)
    fb.op('Mov', dst=dst, src=b.cast(v, 'String'))


def _ne(fb, b, s, lit, skip):
    """Jump to `skip` unless String register `s` equals the literal `lit`."""
    fb.op('JNotEq', a=b.call('String.__compare', s, fb.dyn(fb.string(lit))), b=b.const('i32', 0), offset=skip)


def _objective(fb, b, cx, helpers, x, hold, el, sc, rdy, nx, lm, gk, cs, facs, nf):
    """Faction register `x`'s council objective, its Influence reserve and the charter investment (docs/AI-POLICY.md
    council paragraph), emitted in the estimate pass after the faction's `cnest` row. Only an AI of ours (a human buys by
    hand, a VANILLA_FACTIONS faction keeps vanilla) has one. From victory.py's response (`vobj`, `vtgt`) and the route
    map `bkrt`: deny on a leader whose route is the Governor -> `deny`; deny on a CHOAM-route leader while our own CHOAM
    share is under CN_DIL_OWN and our route is not CHOAM -> `dilute` (the CHOAMDilution vote); lead / accelerate with our own route the Governor
    -> `hold` (we sit on the charter) or `pursue` (eligible, not yet governor); also with no leader (response `none`) while
    our own best route is the Governor and we are eligible. Publishes CN_OBJ / CN_RESERVE (absent when
    none), a `cnobj` row on a change, and while `pursue` and the charter is not the next council's one investment click per
    pass (`LandsraadManager.investOnCharter`, the call a human's click makes; the engine refuses it in a council, near the
    opening, without Influence, ineligible: its EReason is the row's `res`). The slot goes to the highest eligible
    score (`chooseNextCharter`), so the target is max(minimum, cs + 1), cs = the best score among the other charters
    (`cs`, read by the estimate pass; it only grows at a council's end, so it is fixed for the wait). The clicks to
    the target cost CN_INV_COST each: when the Influence stock does not pay them all, the charter cannot make the
    agenda and the Influence is held (no click, no click or vote reserve; `cnobj` obj `pursue/wait`), re-read every
    pass. A tie is not modelled (target cs + 1: one extra click at worst).

    The reserve (CN_RESERVE, row `rsv`) is sized by the contest: the usable votes (`getFactionSpendableVotes`, the engine's
    own floor(vote income + Influence)) of the side we must beat, less our own vote income, plus the clicks the charter still
    needs, never above our stock. The side: `deny` / `dilute` -> the leader the response is about (one faction); `pursue` /
    `hold` -> the SUM of the factions publicly at war with us, all the others while we are the State's public leader
    (public facts only: another faction's own objective `cnobj` is its private plan and is never read; they are not known to
    vote one choice together, so this is the worst case of the open opposition, not a forecast of who denies). `build_council_vote` enforces it on vanilla's ballot."""
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    zero, onef = b.const('f64', 0), b.const('f64', 1)
    objm, resm, olast = (_global_map(fb, b, cx, n) for n in (CN_OBJ, CN_RESERVE, 'cnol'))
    vobj, vtgt, bkrt = (_global_map(fb, b, cx, n) for n in (bks.V_RESP, bks.V_TGT, bks.ROUTE_NAME))
    clear, own, setd, okr, pch, noinv, perok, skipi, pubd, logit, norow, idone, tgok, afok, tagd = (
        _uid(p) for p in ('cnoc', 'cnow', 'cnos', 'cnok', 'cnop', 'cnoi', 'cnoe', 'cnoj', 'cnou', 'cnoa', 'cnob', 'cnod',
                          'cnog', 'cnof', 'cnot'))
    obj, rs, xr, tag = fb.reg(string), fb.reg(string), fb.reg(string), fb.reg(string)
    rsv, rem, per, cv, tgt, inf0, inf1 = (fb.reg(f64) for _ in range(7))
    afd = fb.reg(i32)
    fb.op('Mov', dst=afd, src=one)
    tgf = _nul(fb, cx.t('ent.Faction'))  # the leader we deny (set on the deny / dilute path only)
    fb.op('Mov', dst=tag, src=fb.string('none'))
    for r64 in (tgt, rem, per, cv, inf0, inf1):  # every register is written on every path before it is read
        fb.op('Mov', dst=r64, src=zero)
    er, sc2 = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=er, src=zi)
    fb.op('Mov', dst=sc2, src=zi)
    fb.op('Mov', dst=obj, src=fb.string('none'))
    fb.op('Mov', dst=rs, src=fb.string('none'))
    fb.op('Mov', dst=rsv, src=zero)
    fb.op('JNull', reg=b.field(x, 'aiController'), offset=clear)
    vanilla_gate(fb, b, x, clear)
    _mstr(fb, b, vobj, x, rs, clear)
    _mstr(fb, b, bkrt, x, xr, clear)
    _ne(fb, b, rs, 'deny', own)
    # deny: the leader the response is about must itself be on the Governor route, and not us
    tv = b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(x))
    fb.op('JNull', reg=tv, offset=clear)
    tg = b.cast(tv, 'ent.Faction')
    fb.op('JEq', a=tg, b=x, offset=clear)
    fb.op('Mov', dst=tgf, src=tg)
    lrt = fb.reg(string)
    _mstr(fb, b, bkrt, tg, lrt, clear)
    _ne(fb, b, lrt, 'gov', 'cnodc')
    fb.op('Mov', dst=obj, src=fb.string('deny'))
    fb.op('JAlways', offset=setd)
    # a CHOAM leader: the CHOAMDilution resolution takes 20% of every player's own shares (REVERSING "CHOAM market"), so
    # only a faction with a small stake that is not on the CHOAM route itself votes it (objective `dilute`)
    fb.label('cnodc')
    _ne(fb, b, lrt, 'choam', clear)
    _ne(fb, b, xr, 'choam', 'cnodk')
    fb.op('JAlways', offset=clear)
    fb.label('cnodk')
    dst_ = _state(fb, b, cx)
    fb.op('JNull', reg=dst_, offset=clear)
    dmk = b.field(dst_, 'choamMarket')
    fb.op('JNull', reg=dmk, offset=clear)
    fb.op('JSGte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', dmk, x), b=_ratio(fb, b, CN_DIL_OWN),
          offset=clear)
    fb.op('Mov', dst=obj, src=fb.string('dilute'))
    fb.op('JAlways', offset=setd)
    fb.label(own)
    _ne(fb, b, xr, 'gov', clear)
    for lit in ('lead', 'none'):  # `none`: no leader yet, the faction's own best route is the Governor (its own opportunity)
        fb.op('JEq', a=b.call('String.__compare', rs, fb.dyn(fb.string(lit))), b=zi, offset=okr)
    _ne(fb, b, rs, 'accelerate', clear)
    fb.label(okr)
    fb.op('JSLt', a=hold, b=one, offset=pch)
    fb.op('Mov', dst=obj, src=fb.string('hold'))
    fb.op('JAlways', offset=setd)
    fb.label(pch)
    fb.op('JSLt', a=el, b=one, offset=clear)
    fb.op('Mov', dst=obj, src=fb.string('pursue'))
    fb.label(setd)
    # ---- the reserve: the usable votes of the side we must beat, less our own vote income, plus the clicks the charter needs
    opp, ut = fb.reg(f64), fb.reg(f64)
    oi = fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=opp, src=zero)
    fb.op('Mov', dst=oi, src=zi)
    nulu = _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)
    # pursue / hold: the opposition is read from public facts, never from another faction's own objective (`cnobj` is that
    # faction's private plan): the factions publicly at war with us, and every other faction while we are the public
    # leader (the State-wide `bkl`, one reading for all: the faction the race is about is the one the others deny)
    stp = _state(fb, b, cx)
    isl = fb.reg(i32)
    fb.op('Mov', dst=isl, src=zi)
    fb.op('JNull', reg=stp, offset='cnyd')
    lcn = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(stp)), 'ent.Faction')
    fb.op('JNotEq', a=lcn, b=x, offset='cnyl0')
    fb.op('Mov', dst=isl, src=one)
    fb.label('cnyl0')
    b.loop_head('cnyl')
    fb.op('JSGte', a=oi, b=nf, offset='cnyd')
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, oi), 'ent.Faction'))
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=y, offset='cnyl')
    fb.op('JEq', a=y, b=x, offset='cnyl')
    fb.op('JNull', reg=tgf, offset='cnyo')
    fb.op('JNotEq', a=y, b=tgf, offset='cnyl')
    fb.op('JAlways', offset='cnyu')
    fb.label('cnyo')
    fb.op('JNotEq', a=isl, b=zi, offset='cnyu')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', stp, x, y), offset='cnyl')
    fb.label('cnyu')
    fb.op('ToSFloat', dst=ut, src=b.call(LM + 'getFactionSpendableVotes', lm, y, nulu))
    fb.op('Add', dst=opp, a=opp, b=ut)
    fb.op('JAlways', offset='cnyl')
    fb.label('cnyd')
    fb.op('Sub', dst=rsv, a=opp, b=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', CN_RES_VOTE)))
    fb.op('JSGte', a=rsv, b=zero, offset=noinv)
    fb.op('Mov', dst=rsv, src=zero)
    fb.label(noinv)
    _ne(fb, b, obj, 'pursue', skipi)
    fb.op('JSGte', a=rdy, b=one, offset=skipi)
    fb.op('Mov', dst=tgt, src=b.const('f64', CN_CHARTER_MIN))  # the score to reach: beat the best other charter
    fb.op('ToSFloat', dst=rem, src=cs)
    fb.op('Add', dst=rem, a=rem, b=onef)
    fb.op('JSLte', a=rem, b=tgt, offset=tgok)
    fb.op('Mov', dst=tgt, src=rem)
    fb.label(tgok)
    fb.op('ToSFloat', dst=rem, src=sc)
    fb.op('Sub', dst=rem, a=tgt, b=rem)
    fb.op('JSLte', a=rem, b=zero, offset=skipi)
    fb.op('Mov', dst=per, src=nx)  # a click scores ceil(days left): clicks = ceil(rem / per), at least one day
    fb.op('JSGte', a=per, b=onef, offset=perok)
    fb.op('Mov', dst=per, src=onef)
    fb.label(perok)
    fb.op('Add', dst=rem, a=rem, b=per)
    fb.op('Sub', dst=rem, a=rem, b=onef)
    fb.op('SDiv', dst=rem, a=rem, b=per)
    fb.op('ToSFloat', dst=cv, src=b.to_int(rem))
    fb.op('Mul', dst=cv, a=cv, b=b.const('f64', CN_INV_COST))
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('JSGte', a=inf0, b=cv, offset=afok)
    fb.op('Mov', dst=afd, src=zi)  # the stock does not pay the clicks: the charter cannot make the agenda, hold the Influence
    fb.op('Mov', dst=rsv, src=zero)
    fb.op('JAlways', offset=skipi)
    fb.label(afok)
    fb.op('Add', dst=rsv, a=rsv, b=cv)
    fb.label(skipi)
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('JSLte', a=rsv, b=inf0, offset='cnrc')  # never reserve more than the stock
    fb.op('Mov', dst=rsv, src=inf0)
    fb.label('cnrc')
    fb.op('Mov', dst=tag, src=obj)  # the row's objective: pursue without the Influence for it is `pursue/wait`
    fb.op('JNotEq', a=afd, b=zi, offset=tagd)
    fb.op('Mov', dst=tag, src=fb.string('pursue/wait'))
    fb.label(tagd)
    b.call('haxe.ds.ObjectMap.set', objm, fb.dyn(x), fb.dyn(obj))
    b.call('haxe.ds.ObjectMap.set', resm, fb.dyn(x), fb.dyn(rsv))
    fb.op('JAlways', offset=pubd)
    fb.label(clear)
    b.call('haxe.ds.ObjectMap.remove', objm, fb.dyn(x))
    b.call('haxe.ds.ObjectMap.remove', resm, fb.dyn(x))
    fb.label(pubd)
    # ---- a row when the objective changed (first sighting included)
    v = b.call('haxe.ds.ObjectMap.get', olast, fb.dyn(x))
    last = fb.reg(string)
    fb.op('JNull', reg=v, offset=logit)
    fb.op('Mov', dst=last, src=b.cast(v, 'String'))
    fb.op('JEq', a=b.call('String.__compare', last, fb.dyn(tag)), b=zi, offset=norow)
    fb.label(logit)
    b.call('haxe.ds.ObjectMap.set', olast, fb.dyn(x), fb.dyn(tag))
    _log_ev(fb, b, cx, helpers, 'cnobj',
            [('f', fb.get(x, 'kind')), ('obj', tag), ('rs', rs), ('rsv', rsv), ('sc', sc), ('cs', cs), ('tg', tgt),
             ('rdy', rdy), ('el', el), ('hold', hold)])
    fb.label(norow)
    # ---- the investment click
    _ne(fb, b, obj, 'pursue', idone)
    fb.op('JSGte', a=rdy, b=one, offset=idone)
    fb.op('JSLt', a=afd, b=one, offset=idone)  # the stock does not pay the clicks to the target: held
    fb.op('JTrue', cond=b.call(LM + 'isInCouncil', lm), offset=idone)
    fb.op('JFalse', cond=b.call(LM + 'canInvestOnCharter', lm, x, gk), offset=idone)
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('EnumIndex', dst=er, value=b.call(LM + 'investOnCharter', lm, x, gk))
    fb.op('Mov', dst=inf1, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=sc2, src=b.call(LM + 'getCharterPriority', lm, gk))
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(x, 'kind')), ('act', 'invest'), ('r', gk), ('n', sc2), ('want', b.to_int(tgt)),
             ('inf', inf0), ('inf2', inf1), ('obj', obj), ('cs', cs), ('tg', tgt), ('res', er)])
    fb.label(idone)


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
    # and cs, the best invested score among the OTHER available charters the engine could choose instead
    # (`chooseNextCharter`: the highest score of the eligible ones; a charter below the minimum is not chosen, so cs
    # below it only means "none")
    row = _nul(fb, dyn)
    cs = fb.reg(i32)
    fb.op('Mov', dst=cs, src=zi)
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
    fb.op('JSLte', a=ps, b=cs, offset='cn_av')
    fb.op('Mov', dst=cs, src=ps)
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
             ('ch', chosen), ('cs', cs), ('nx%', nx), ('gov', gkind), ('grem%', grem), ('n', cn)])
    fb.label('cn_nl')
    b.call('haxe.ds.ObjectMap.set', cnll, fb.dyn(x), fb.dyn(lim))
    _objective(fb, b, cx, helpers, x, hold, el, sc, rdy, nx, lm, gk, cs, facs, nf)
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


def _pick_diplomatic_congresses(fb, b, cx, tr, fkd, lkd, ldf, st, dst, shr):
    """`dst` (EResolutionChoice, null on entry) = the Diplomatic Congresses choice to back: an RCFaction of resolution `tr`
    whose faction is neither ours (kind = the dyn String register `fkd`) nor the leader's (`lkd`, faction register `ldf`)
    and NOT at war with the leader (State `st`, public: every voter who reads this list picks the same candidate). The
    resolution's effect `Faction_ForceTruce` (HEffect.fireEffect, fired on the winner only) starts ImproveRelations between
    the winner and EVERY player it is not at peace with, and no one can refuse it (docs/REVERSING.md "Diplomatic
    Congresses"), so a candidate at war with the leader would end that war: a coalition member is never picked. When
    every candidate is at war with the leader the pick stays null and the caller abstains (zeroes our ballot on it); the
    leader is no alternative (its win would end every coalition war on it). A rival's plan level is its own private
    decision and is never read to pick. i32 register `shr` = 1 when a candidate was picked, else 0."""
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    names = [k.name.resolve(cx.code) for k in mb.constructs]
    fi = names.index('RCFaction')
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    lp, fin, ret, pick = _uid('cgl'), _uid('cgf'), _uid('cgr'), _uid('cgp')
    fb.op('Mov', dst=shr, src=zi)
    arr = b.cast(fb.get(tr, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=ret)
    n = b.field(arr, 'length')
    i = fb.reg(i32)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=fin)
    e = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'EResolutionChoice')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lp)
    ix = fb.reg(i32)
    fb.op('EnumIndex', dst=ix, value=e)
    fb.op('JNotEq', a=ix, b=zi, offset=lp)
    te = fb.reg(mb.constructs[fi].params[0].value)
    fb.op('EnumField', dst=te, value=e, construct=fi, field=0)
    fb.op('JNull', reg=te, offset=lp)
    tk = b.cast(fb.get(te, 'kind'), 'String')
    fb.op('JEq', a=b.call('String.__compare', tk, fkd), b=zi, offset=lp)
    fb.op('JEq', a=b.call('String.__compare', tk, lkd), b=zi, offset=lp)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, te, ldf), offset=lp)  # at war with the leader: its forced truce ends our war
    fb.label(pick)
    fb.op('Mov', dst=shr, src=b.const('i32', 1))
    fb.op('Mov', dst=dst, src=e)
    fb.op('JAlways', offset=ret)
    fb.label(fin)
    fb.label(ret)


def _choice_text(fb, b, cx, e, dst):
    """String register `dst` = what EResolutionChoice register `e` backs: the faction's kind (RCFaction), `yes` / `no`
    (RCSupport), `?` for anything else. The choice's own constructor is read, nothing else."""
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    names = [k.name.resolve(cx.code) for k in mb.constructs]
    fi, si = names.index('RCFaction'), names.index('RCSupport')
    zi = b.const('i32', 0)
    sup, done = _uid('cxs'), _uid('cxd')
    ix = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=dst, src=fb.string('?'))
    fb.op('EnumIndex', dst=ix, value=e)
    fb.op('JNotEq', a=ix, b=zi, offset=sup)
    te = fb.reg(mb.constructs[fi].params[0].value)
    fb.op('EnumField', dst=te, value=e, construct=fi, field=0)
    fb.op('JNull', reg=te, offset=done)
    fb.op('Mov', dst=dst, src=b.cast(fb.get(te, 'kind'), 'String'))
    fb.op('JAlways', offset=done)
    fb.label(sup)
    fb.op('JNotEq', a=ix, b=b.const('i32', 1), offset=done)
    tb = fb.reg(mb.constructs[si].params[0].value)
    fb.op('EnumField', dst=tb, value=e, construct=si, field=0)
    fb.op('Mov', dst=dst, src=fb.string('no'))
    fb.op('JFalse', cond=tb, offset=done)
    fb.op('Mov', dst=dst, src=fb.string('yes'))
    fb.label(done)


def _same_choice(fb, b, cx, x, y, no):
    """Fall through when EResolutionChoice registers `x` and `y` are the same choice, else jump to `no`: the same object,
    or the same constructor with the same parameter (RCFaction the same faction, RCSupport the same flag), the compare the
    engine's own vote map makes (`EnumValueMap.compare`)."""
    i32 = cx.t('i32')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    names = [k.name.resolve(cx.code) for k in mb.constructs]
    fi, si = names.index('RCFaction'), names.index('RCSupport')
    same, nxt, t1 = _uid('cvsa'), _uid('cvsb'), _uid('cvsc')
    fb.op('JEq', a=x, b=y, offset=same)
    ix, iy = fb.reg(i32), fb.reg(i32)
    fb.op('EnumIndex', dst=ix, value=x)
    fb.op('EnumIndex', dst=iy, value=y)
    fb.op('JNotEq', a=ix, b=iy, offset=no)
    fb.op('JNotEq', a=ix, b=zi, offset=nxt)
    fx, fy = (fb.reg(mb.constructs[fi].params[0].value) for _ in range(2))
    fb.op('EnumField', dst=fx, value=x, construct=fi, field=0)
    fb.op('EnumField', dst=fy, value=y, construct=fi, field=0)
    fb.op('JEq', a=fx, b=fy, offset=same)
    fb.op('JAlways', offset=no)
    fb.label(nxt)
    fb.op('JNotEq', a=ix, b=one, offset=no)
    bx, by = (fb.reg(mb.constructs[si].params[0].value) for _ in range(2))
    fb.op('EnumField', dst=bx, value=x, construct=si, field=0)
    fb.op('EnumField', dst=by, value=y, construct=si, field=0)
    fb.op('JTrue', cond=bx, offset=t1)
    fb.op('JTrue', cond=by, offset=no)
    fb.op('JAlways', offset=same)
    fb.label(t1)
    fb.op('JFalse', cond=by, offset=no)
    fb.label(same)


def _tally(fb, b, cx, det, c1, c2, acc1, acc2):
    """Add one holder's ballot `det` (the ArrayObj of `{voteOption, voteCount}` of `CouncilResolution.votes`, null = none)
    to the i32 registers: the votes on choice `c1` to `acc1`, on choice `c2` to `acc2`."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    skip, lp, n1, n2 = _uid('cvtd'), _uid('cvtl'), _uid('cvtn'), _uid('cvtm')
    fb.op('JNull', reg=det, offset=skip)
    n = b.field(det, 'length')
    k, cnt = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=k, b=n, offset=skip)
    e = b.call('hl.types.ArrayObj.getDyn', det, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=e, offset=lp)
    o, c = fb.get(e, 'voteOption'), fb.get(e, 'voteCount')
    fb.op('JNull', reg=o, offset=lp)
    fb.op('JNull', reg=c, offset=lp)
    fb.op('SafeCast', dst=cnt, src=c)
    oc = b.cast(o, 'EResolutionChoice')
    _same_choice(fb, b, cx, oc, c1, n1)
    fb.op('Add', dst=acc1, a=acc1, b=cnt)
    fb.label(n1)
    fb.op('JNull', reg=c2, offset=lp)
    _same_choice(fb, b, cx, oc, c2, n2)
    fb.op('Add', dst=acc2, a=acc2, b=cnt)
    fb.label(n2)
    fb.op('JAlways', offset=lp)
    fb.label(skip)


def _choice_faction(fb, b, cx, e, dst):
    """Faction register `dst` (null on entry) = the faction of the RCFaction choice register `e`; stays null for a yes / no
    choice."""
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    names = [k.name.resolve(cx.code) for k in mb.constructs]
    fi = names.index('RCFaction')
    done = _uid('cfd')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=e)
    fb.op('JNotEq', a=ix, b=b.const('i32', 0), offset=done)
    te = fb.reg(mb.constructs[fi].params[0].value)
    fb.op('EnumField', dst=te, value=e, construct=fi, field=0)
    fb.op('Mov', dst=dst, src=te)
    fb.label(done)


def _open_votes(fb, b, cx, r, facs, nf, e, acc):
    """i32 register `acc` = the votes of every holder (each faction and the minor houses) on choice register `e` of
    resolution register `r`, read from the open ballot (`votes`, readable live: docs/REVERSING.md "Vote timing and the
    open ballot"); nothing is written."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    sink = fb.reg(i32)
    fb.op('Mov', dst=acc, src=zi)
    fb.op('Mov', dst=sink, src=zi)
    c2 = _nul(fb, cx.t('EResolutionChoice'))
    lp, mn, dn = _uid('ovl'), _uid('ovm'), _uid('ovd')
    iy = fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=iy, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=iy, b=nf, offset=mn)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JNull', reg=y, offset=lp)
    _tally(fb, b, cx, b.call(CR + 'getPlayerVoteDetails', r, y), e, c2, acc, sink)
    fb.op('JAlways', offset=lp)
    fb.label(mn)
    vh = cx.t('logic.state.VoteHolder')
    vnames = [k.name.resolve(cx.code) for k in cx.code.types[vh].definition.constructs]
    vts = b.field(r, 'votes')
    fb.op('JNull', reg=vts, offset=dn)
    vmap = b.field(vts, 'map')
    fb.op('JNull', reg=vmap, offset=dn)
    key = fb.reg(vh)
    fb.op('MakeEnum', dst=key, construct=vnames.index('EFaction'), args=[fb.string('MinorHouses')])
    mdet = b.cast(b.call('haxe.ds.BalancedTree.get', b.cast(vmap, 'haxe.ds.EnumValueMap'), fb.dyn(key)),
                  'hl.types.ArrayObj')
    _tally(fb, b, cx, mdet, e, c2, acc, sink)
    fb.label(dn)


def _assess(fb, b, cx, helpers, fac, st, lm, arr, np_, gov):
    """Row `cnasm`: faction `fac`'s assessment of the open council, one row per resolution on the agenda, written before
    its own ballot changes anything (observation only, nothing reads it). It names what the outcome that leads the open
    ballot changes, from public facts: n (the council), r (kind), nc (choices), ld (the leading choice: a faction's kind,
    yes / no, `none` while nothing is cast), lv / sv (votes on the leading / second choice now, every holder), my (our votes
    on the resolution), xus (the leading faction is us), xl (it is the public leader, map `bkl`), xw (its wars: how many
    factions it is publicly at war with, every one of them ended by a Diplomatic Congresses win, `Faction_ForceTruce`), wl
    (it is at war with the public leader), gov (the Governor charter's holder), ldr (the public leader), and the three stocks
    the owner compares: inf (Influence), rv (the council reserve, `rsv`), pi (the Influence the ballot placed pays at the
    close), us (usable votes). Own trap: a failure here never costs the ballot."""
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    g = fb.try_()
    endl = _uid('casz')
    facs, nf = _faction_list(fb, b, st, endl)
    n, my, nc, lv, sv, vv, k = (fb.reg(i32) for _ in range(7))
    xus, xl, xw, wl, jj, iy = (fb.reg(i32) for _ in range(6))
    fb.op('Add', dst=n, a=b.call(LM + 'get_currentCouncilNumber', lm), b=one)
    ldc = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(st)), 'ent.Faction')
    stock, rv = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    inf_reserve(fb, b, cx, fac, rv)
    pi, us = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=pi, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac,
                                    _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)))
    fb.op('Mov', dst=us, src=b.call(LM + 'getFactionSpendableVotes', lm, fac,
                                    _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)))
    r = fb.reg(cx.t('logic.state.CouncilResolution'))
    lc = fb.reg(cx.t('EResolutionChoice'))
    xf = fb.reg(cx.t('ent.Faction'))
    y = fb.reg(cx.t('ent.Faction'))
    ldt = fb.reg(string)
    fb.op('Mov', dst=jj, src=zi)
    rl, rd = _uid('casr'), _uid('casd')
    b.loop_head(rl)
    fb.op('JSGte', a=jj, b=np_, offset=rd)
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, jj), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=jj)
    fb.op('JNull', reg=r, offset=rl)
    casn = _uid('casn')
    ca = b.cast(fb.get(r, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('Mov', dst=nc, src=zi)
    fb.op('JNull', reg=ca, offset=casn)
    fb.op('Mov', dst=nc, src=b.field(ca, 'length'))
    fb.label(casn)
    fb.op('Mov', dst=lv, src=zi)
    fb.op('Mov', dst=sv, src=zi)
    fb.op('Null', dst=lc)
    fb.op('Mov', dst=k, src=zi)
    kl, kb, kd = _uid('cask'), _uid('casb'), _uid('casx')
    b.loop_head(kl)
    fb.op('JSGte', a=k, b=nc, offset=kd)
    e = b.cast(b.call('hl.types.ArrayObj.getDyn', ca, k), 'EResolutionChoice')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=e, offset=kl)
    _open_votes(fb, b, cx, r, facs, nf, e, vv)
    fb.op('JSGt', a=vv, b=lv, offset=kb)
    fb.op('JSLte', a=vv, b=sv, offset=kl)
    fb.op('Mov', dst=sv, src=vv)
    fb.op('JAlways', offset=kl)
    fb.label(kb)
    fb.op('Mov', dst=sv, src=lv)
    fb.op('Mov', dst=lv, src=vv)
    fb.op('Mov', dst=lc, src=e)
    fb.op('JAlways', offset=kl)
    fb.label(kd)
    fb.op('Mov', dst=ldt, src=fb.string('none'))
    fb.op('Null', dst=xf)
    nl = _uid('casl')
    fb.op('JSLte', a=lv, b=zi, offset=nl)  # nothing cast: no leading choice
    fb.op('JNull', reg=lc, offset=nl)
    _choice_text(fb, b, cx, lc, ldt)
    _choice_faction(fb, b, cx, lc, xf)
    fb.label(nl)
    for reg in (xus, xl, xw, wl):
        fb.op('Mov', dst=reg, src=zi)
    nf0, n1, n2, wd = (_uid(p) for p in ('casf', 'cas1', 'cas2', 'casw'))
    fb.op('JNull', reg=xf, offset=nf0)
    fb.op('JNotEq', a=xf, b=fac, offset=n1)
    fb.op('Mov', dst=xus, src=one)
    fb.label(n1)
    fb.op('JNull', reg=ldc, offset=n2)
    fb.op('JNotEq', a=xf, b=ldc, offset=n2)
    fb.op('Mov', dst=xl, src=one)
    fb.label(n2)
    fb.op('Mov', dst=iy, src=zi)
    b.loop_head(wd)
    fb.op('JSGte', a=iy, b=nf, offset=nf0)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JNull', reg=y, offset=wd)
    fb.op('JEq', a=y, b=xf, offset=wd)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, xf, y), offset=wd)
    fb.op('Incr', dst=xw)
    fb.op('JNotEq', a=y, b=ldc, offset=wd)
    fb.op('Mov', dst=wl, src=one)
    fb.op('JAlways', offset=wd)
    fb.label(nf0)
    fb.op('Mov', dst=my, src=b.call(CR + 'getPlayerVotes', r, fac))
    _log_ev(fb, b, cx, helpers, 'cnasm',
            [('f', fb.get(fac, 'kind')), ('n', n), ('r', b.cast(fb.get(r, 'kind'), 'String')), ('nc', nc), ('ld', ldt),
             ('lv', lv), ('sv', sv), ('my', my), ('xus', xus), ('xl', xl), ('xw', xw), ('wl', wl),
             ('gov', fb.get(gov, 'kind')), ('ldr', fb.get(ldc, 'kind')), ('inf', stock), ('rv', rv), ('pi', pi),
             ('us', us)])
    fb.op('JAlways', offset=rl)
    fb.label(rd)
    fb.label(endl)
    fb.end_try(g)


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
    _call_orig(fb, res, tid, len(args))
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
    _assess(fb, b, cx, helpers, fac, st, lm, arr, np_, gov)
    # the agenda's two resolutions of interest
    crt = cx.t('logic.state.CouncilResolution')
    lor, gv, tr, r, dil, cg = (fb.reg(crt) for _ in range(6))
    for reg in (lor, gv, tr, dil, cg):
        fb.op('Null', dst=reg)
    cng = fb.reg(i32)  # 1: the ballot is the Diplomatic Congresses one (no council objective, a war plan on a leader)
    fb.op('Mov', dst=cng, src=zi)
    pl = fb.reg(i32)  # Diplomatic Congresses: the votes others at war with the leader may still cast; logged, never counted
    fb.op('Mov', dst=pl, src=zi)
    shr = fb.reg(i32)  # Diplomatic Congresses: 1 when the pick came from the public first pass (_pick_diplomatic_congresses)
    fb.op('Mov', dst=shr, src=zi)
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
    # Diplomatic Congresses (faction vote; the winner gets a forced truce with every player it is not at peace with, which
    # ends the wars our plan paid for): a faction whose plan has a war on a leader (`_bk_target`, level >= 1) and no council
    # objective backs a candidate that is neither itself nor the leader; the ballot is sized like the deny ballot below
    fb.label('cv_cg')
    _ne(fb, b, obj, 'none', 'cv_trim')
    fb.op('JNull', reg=cg, offset='cv_trim')
    cld = _bk_target(fb, b, cx, fac, 'cv_trim')
    _pick_diplomatic_congresses(fb, b, cx, cg, fkd, fb.dyn(b.cast(fb.get(cld, 'kind'), 'String')), cld, st, ch, shr)
    fb.op('JNull', reg=ch, offset='cv_abs')  # every candidate is at war with the leader: abstain (zero our ballot on it)
    fb.op('Mov', dst=tr, src=cg)
    fb.op('Mov', dst=cng, src=one)
    fb.op('Mov', dst=obj, src=fb.string('diplomatic_congresses'))
    fb.label('cv_go')
    fb.op('JNull', reg=ch, offset='cv_trim')
    fb.op('JNull', reg=tr, offset='cv_trim')
    # room: zero the paid votes vanilla put on the other resolutions
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('cv_z')
    fb.op('JSGte', a=j, b=np_, offset='cv_zd')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset='cv_z')
    fb.op('JEq', a=r, b=tr, offset='cv_z')
    fb.op('JSLte', a=b.call(CR + 'getPlayerVotes', r, fac), b=b.call(CR + 'getFreeVotes', r, fac), offset='cv_z')
    ca = b.cast(fb.get(r, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset='cv_z')
    fb.op('JSLte', a=b.field(ca, 'length'), b=zi, offset='cv_z')
    c0 = b.cast(b.call('hl.types.ArrayObj.getDyn', ca, zi), 'EResolutionChoice')
    fb.op('JNull', reg=c0, offset='cv_z')
    b.call('logic.ai.Politics.setVotes', 0, r, c0, zi)
    fb.op('JAlways', offset='cv_z')
    fb.label('cv_zd')
    # the ballot: every vote the engine will still take, in steps of CN_VOTE_STEP
    cur = fb.reg(i32)
    fb.op('Mov', dst=cur, src=b.call(CR + 'getPlayerVotes', tr, fac))
    tot = fb.reg(i32)
    fb.op('Add', dst=tot, a=cur, b=b.call(LM + 'getFactionVotesLeft', lm, tr, fac,
                                          _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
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
    isd, dside, lside, ldr, van, ndn = (fb.reg(i32) for _ in range(6))
    for reg in (isd, dside, lside, ldr, van, ndn):
        fb.op('Mov', dst=reg, src=zi)
    sk = fb.string('')  # the factions whose observed votes sit on our choice, the row's `sk`
    sep = fb.string(',')
    abn, dfn = fb.reg(i32), fb.reg(i32)  # apparent allies (publicly at war with the leader) that voted elsewhere / that did before
    fb.op('Mov', dst=abn, src=zi)
    fb.op('Mov', dst=dfn, src=zi)
    abk = fb.reg(cx.t('String'))  # their kinds, the row's `ak`
    fb.op('Mov', dst=abk, src=fb.string(''))
    fb.op('JNotEq', a=cng, b=zi, offset='cvs_dn')
    _ne(fb, b, obj, 'deny', 'cvs_end')
    fb.label('cvs_dn')
    fb.op('Mov', dst=isd, src=one)
    lch = _nul(fb, cx.t('EResolutionChoice'))
    ldf = _nul(fb, cx.t('ent.Faction'))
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
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, ldf), offset='cvs_ln')
    fb.op('Mov', dst=ldr, src=b.call(LM + 'getFactionVotesLeft', lm, tr, ldf,
                                     _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.label('cvs_ln')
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
    iz = fb.reg(i32)
    z = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=iz, src=zi)
    b.loop_head('cvs_z')
    fb.op('JSGte', a=iz, b=nf2, offset='cvs_zm')
    fb.op('Mov', dst=z, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs2, iz), 'ent.Faction'))
    fb.op('Incr', dst=iz)
    fb.op('JNull', reg=z, offset='cvs_z')
    fb.op('JEq', a=z, b=fac, offset='cvs_z')
    fb.op('JEq', a=z, b=ldf, offset='cvs_z')
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, z), offset='cvs_z')
    fb.op('JEq', a=cng, b=zi, offset='cvs_zn')
    # Diplomatic Congresses: the factions at war with the leader (public) that have not voted may add their votes, but where
    # they will put them is theirs to decide: those votes are only the logged `pl` (assumed, unconfirmed), never counted. A
    # partner's votes count when they are on our choice (`dside`, read from the open ballot above)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, z, ldf), offset='cvs_z')
    # an apparent ally that voted elsewhere at one of our recent ballots (conduct record, CN_DEF_TTL s): its votes to come are
    # not even plausible support (`df` counts it; the margin never counted them)
    _age(fb, b, cx, cdm, z, tnow, 'cvs_zk', dst=cage)
    fb.op('JSGte', a=cage, b=b.const('f64', CN_DEF_TTL), offset='cvs_zk')
    fb.op('Incr', dst=dfn)
    fb.op('JAlways', offset='cvs_z')
    fb.label('cvs_zk')
    fb.op('Add', dst=pl, a=pl, b=b.call(LM + 'getFactionVotesLeft', lm, tr, z,
                                        _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.op('JAlways', offset='cvs_z')
    fb.label('cvs_zn')
    fb.op('JNull', reg=ldf, offset='cvs_zv')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, z, ldf), offset='cvs_zv')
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
    fb.op('JSGt', a=need, b=want, offset='cvs_zx')
    fb.op('JAlways', offset='cvs_nsh')
    fb.label('cvs_zx')
    fb.op('Mov', dst=want, src=zi)
    fb.op('JAlways', offset='cvs_end')
    fb.label('cvs_zs')  # deny: the whole margin (no cost is shared with a faction whose votes are not on our choice yet)
    fb.label('cvs_nsh')
    nq = fb.reg(f64)
    w2 = fb.reg(i32)
    fb.op('ToSFloat', dst=nq, src=need)
    fb.op('Add', dst=nq, a=nq, b=b.const('f64', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=nq, a=nq, b=step)
    fb.op('Mul', dst=w2, a=b.to_int(nq), b=b.const('i32', CN_VOTE_STEP))
    fb.op('JSLte', a=w2, b=want, offset='cvs_cov')  # (equal: the ask is every vote there is, also coverable for a Congress)
    fb.op('JEq', a=cng, b=zi, offset='cvs_end')  # the margin is not coverable: every vote there is (deny) ...
    fb.op('Mov', dst=want, src=zi)  # ... but a lost Diplomatic Congresses ballot keeps the Influence (the war chest)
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
    inf0 = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))
    b.call('logic.ai.Politics.setVotes', 0, tr, ch, want)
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
    fb.label(flk)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'vote'), ('r', b.cast(fb.get(tr, 'kind'), 'String')), ('n', now),
             ('want', want), ('cap', tot), ('ld', ldt), ('sd', dside), ('nd', ndn), ('va', van), ('pl', pl), ('inf', inf0),
             ('inf2', pi), ('obj', obj), ('res', ok), ('ch', chs), ('sk', sk), ('ag', shr), ('fl', fls), ('ab', abn), ('ak', abk), ('df', dfn),
             ('vd', bks.plan_did(fb, b, cx, fac))])
    fb.op('JAlways', offset='cv_end')
    # Diplomatic Congresses with no candidate outside the war on the leader: any winner is forced into peace with the
    # leader and ends the war our plan paid for (killplan 134810, g3001: Harkonnen), so our ballot on it is removed, the
    # paid and the free votes alike (vanilla's own ballot, placed before this wrapper, may have backed a member)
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
    # reserve (CN_RESERVE, the contest-sized stock the objective needs at its next council) in the stock. Whole ballots of
    # vanilla's are dropped, in agenda order, until the paid part fits: the engine's `setVotes` replaces a ballot and the
    # choice voted is not readable, so a ballot cannot be scaled down.
    fb.label('cv_trim')
    zf = b.const('f64', 0)
    rv = fb.reg(f64)
    inf_reserve(fb, b, cx, fac, rv)
    fb.op('JSLte', a=rv, b=zf, offset='cv_end')
    allow, pif = fb.reg(f64), fb.reg(f64)
    stock = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))
    fb.op('Sub', dst=allow, a=stock, b=rv)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    pi0 = fb.reg(i32)
    fb.op('Mov', dst=pi0, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('ToSFloat', dst=pif, src=pi0)
    fb.op('JSLte', a=pif, b=allow, offset='cv_end')
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('cv_t')
    fb.op('JSGte', a=j, b=np_, offset='cv_td')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset='cv_t')
    fb.op('JSLte', a=b.call(CR + 'getPlayerVotes', r, fac), b=b.call(CR + 'getFreeVotes', r, fac), offset='cv_t')
    ca2 = b.cast(fb.get(r, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca2, offset='cv_t')
    fb.op('JSLte', a=b.field(ca2, 'length'), b=zi, offset='cv_t')
    c1 = b.cast(b.call('hl.types.ArrayObj.getDyn', ca2, zi), 'EResolutionChoice')
    fb.op('JNull', reg=c1, offset='cv_t')
    b.call('logic.ai.Politics.setVotes', 0, r, c1, zi)
    fb.op('ToSFloat', dst=pif, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('JSGt', a=pif, b=allow, offset='cv_t')
    fb.label('cv_td')
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'trim'), ('r', 'none'), ('n', b.to_int(pif)), ('want', b.to_int(rv)),
             ('inf', stock), ('inf2', pi0), ('obj', obj), ('res', one)])
    fb.label('cv_end')
    fb.end_try(g)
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
    return {'council-observer': n, 'council-votes': _redirect(cx, tid, w, PLACE)}
