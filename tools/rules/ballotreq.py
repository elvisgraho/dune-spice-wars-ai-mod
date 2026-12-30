"""The `allocateBallot` request executor (docs/AUTONOMOUS-DIPLOMACY.md section 4, rules/goals.py "Requests"): the council
owner's one-shot exact ballot. Emitted inside the `Politics.placeVotes` wrapper of rules/council.py, after vanilla placed its
ballot and before our own objective logic, so a valid delegated request takes precedence over the ordinary ballot of that
faction for the phase and a request that cannot run leaves the local ballot untouched (the adviser never blocks local play).

Action (goalspec.ACTION keys): `council` the number of the council that closes (the `n` of the `cnf` / `cnasm` rows, 1 = the
first), `resolution` its kind on the agenda, `choice` a faction kind or yes / no (`_choice_text`), `votes` the FINAL number of
votes on that choice (a replacement of the live ballot on the resolution, never an addition: asking twice is the same
ballot), `maxInfluence` the most the whole ballot may cost (`getFactionPlacedInfluence` after the change, what `closeVotes`
pays). Other resolutions' ballots are never changed: the votes the engine still takes (`getFactionVotesLeft`) bound `votes`.

Taken once (`request_take`: the phase moves to `attempt` before anything changes); refused with a precise `why`, stage
`blocked`, for: `council` (not the council in its Votes phase), `resolution` / `choice` (not on the agenda), `votes` /
`cap` (not a count / a cap), `room` (more than the engine takes), `cost` (the ballot would cost more than `maxInfluence`: the
live ballot is restored from the snapshot), stage `failed` why `engine` when the engine did not take the votes. Success:
`sent` then `settled` (cost = the placed Influence; the count itself and the result are reviewed apart: `cnr` / `cnv`), a
`cnact` row act `request`. A request that is not for a faction in the vote, or arrives after the phase, waits (`admitted`)
until the next Votes phase or lapses `expired` (nothing was done)."""
from rules.common import *  # noqa: F401,F403
from rules.ballotviews import _choice_text, _null_arg
from rules.council.pledge import emit_pledge_conflict
from rules.wrappers import _nul
from rules.goals import request_take, request_report, _if_type, T_INT

KIND = 'allocateBallot'
LM = 'logic.state.LandsraadManager.'
CR = 'logic.state.CouncilResolution.'


def _int_arg(fb, b, cx, act, name, dst, bad):
    """i32 register `dst` = the integer field `name` of the parsed action (dyn `act`); jump to `bad` when absent or not an
    integer."""
    v = _nul(fb, cx.t('dyn'))
    _if_type(fb, b, fb.get(act, name), (T_INT,), v)
    fb.op('JNull', reg=v, offset=bad)
    fb.op('SafeCast', dst=dst, src=v)


def emit_allocate_ballot(fb, b, cx, helpers, fac, lm, arr, np_):
    """Emit the executor for faction register `fac` on the agenda `arr` (ArrayObj of CouncilResolution, `np_` its length) and
    return the i32 register that is 1 when the request was applied (the caller then ends the wrapper: nothing else may change
    that ballot) and 0 otherwise (no request, or one that could not run: local play continues)."""
    i32, f64, string = cx.t('i32'), cx.t('f64'), cx.t('String')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    okf = fb.reg(i32)
    fb.op('Mov', dst=okf, src=zi)
    skip, endl = _uid('abk'), _uid('abe')
    rec, act = request_take(fb, b, cx, helpers, fac, KIND, skip)
    g = fb.try_()

    def blocked(why, label):
        fb.label(label)
        request_report(fb, b, cx, helpers, fac, rec, 'blocked', why=why)
        fb.op('JAlways', offset=endl)

    bc, bcf, br, bh, bv, bm, bo, bt, bk = (_uid(p) for p in ('abc', 'abf', 'abr', 'abh', 'abv', 'abm', 'abo', 'abt', 'abk'))
    # the council: the one whose Votes phase this is
    cn, ci = fb.reg(i32), fb.reg(i32)
    fb.op('Add', dst=cn, a=b.call(LM + 'get_currentCouncilNumber', lm), b=one)
    _int_arg(fb, b, cx, act, 'council', ci, bc)
    fb.op('JNotEq', a=ci, b=cn, offset=bc)
    emit_pledge_conflict(fb, b, cx, fac, cn, bcf)  # active v4 pledge for (fac, cn) takes precedence
    # the resolution on the agenda
    wr = fb.get(act, 'resolution')
    fb.op('JNull', reg=wr, offset=br)
    crt = 'logic.state.CouncilResolution'
    r = fb.reg(cx.t(crt))
    j = fb.reg(i32)
    fb.op('Mov', dst=j, src=zi)
    lp = _uid('abl')
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=np_, offset=br)
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), crt))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fb.get(r, 'kind'), 'String'), wr), b=zi, offset=lp)
    # the choice among the resolution's possible choices
    wc = fb.get(act, 'choice')
    fb.op('JNull', reg=wc, offset=bh)
    ca = b.cast(fb.get(r, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset=bh)
    ch = _nul(fb, cx.t('EResolutionChoice'))
    k = fb.reg(i32)
    fb.op('Mov', dst=k, src=zi)
    kl, kd = _uid('abj'), _uid('abd')
    txt = fb.reg(string)
    b.loop_head(kl)
    fb.op('JSGte', a=k, b=b.field(ca, 'length'), offset=kd)
    e = b.cast(b.call('hl.types.ArrayObj.getDyn', ca, k), 'EResolutionChoice')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=e, offset=kl)
    _choice_text(fb, b, cx, e, txt)
    fb.op('JNotEq', a=b.call('String.__compare', txt, wc), b=zi, offset=kl)
    fb.op('Mov', dst=ch, src=e)
    fb.label(kd)
    fb.op('JNull', reg=ch, offset=bh)
    # the final count and the cap, both integers; the count within what the engine still takes on this resolution
    vo, mi = fb.reg(i32), fb.reg(i32)
    _int_arg(fb, b, cx, act, 'votes', vo, bv)
    fb.op('JSLt', a=vo, b=zi, offset=bv)
    _int_arg(fb, b, cx, act, 'maxInfluence', mi, bm)
    fb.op('JSLt', a=mi, b=zi, offset=bm)
    have, left, cap = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=have, src=b.call(CR + 'getPlayerVotes', r, fac))
    fb.op('Mov', dst=left, src=b.call(LM + 'getFactionVotesLeft', lm, r, fac,
                                      _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.op('Add', dst=cap, a=have, b=left)
    fb.op('JSGt', a=vo, b=cap, offset=bo)
    # snapshot, apply, read back
    snap = b.call(CR + 'getPlayerVoteDetails', r, fac)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    request_report(fb, b, cx, helpers, fac, rec, 'sent', eng='ballot set')
    b.call('logic.ai.Politics.setVotes', 0, r, ch, vo)
    now, pi1 = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=now, src=b.call(CR + 'getPlayerVotes', r, fac))
    fb.op('Mov', dst=pi1, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    okc = _uid('abg')
    fb.op('JEq', a=now, b=vo, offset=okc)
    request_report(fb, b, cx, helpers, fac, rec, 'failed', why='engine')
    fb.op('JAlways', offset=endl)
    fb.label(okc)
    fb.op('JSLte', a=pi1, b=mi, offset=bk)
    # over the cap: the live ballot is restored (the snapshot array is the one the map held before the replacement)
    vh = cx.t('logic.state.VoteHolder')
    vnames = [x.name.resolve(cx.code) for x in cx.code.types[vh].definition.constructs]
    key = fb.reg(vh)
    fb.op('MakeEnum', dst=key, construct=vnames.index('EPlayer'), args=[fac])
    nosn = _uid('abz')
    fb.op('JNull', reg=snap, offset=nosn)
    b.call(CR + 'setVotes', r, key, snap)
    fb.op('JAlways', offset=bt)
    fb.label(nosn)
    b.call('logic.ai.Politics.setVotes', 0, r, ch, zi)
    fb.label(bt)
    request_report(fb, b, cx, helpers, fac, rec, 'blocked', why='cost')
    fb.op('JAlways', offset=endl)
    fb.label(bk)
    pf = fb.reg(f64)
    fb.op('ToSFloat', dst=pf, src=pi1)
    request_report(fb, b, cx, helpers, fac, rec, 'settled', link=cn, cost=pf)
    cht = fb.reg(string)
    _choice_text(fb, b, cx, ch, cht)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'request'), ('r', b.cast(fb.get(r, 'kind'), 'String')), ('n', now),
             ('want', vo), ('cap', cap), ('inf2', pi1), ('obj', 'request'), ('res', one), ('ch', cht)])
    fb.op('Mov', dst=okf, src=one)
    fb.op('JAlways', offset=endl)
    blocked('council', bc)
    blocked('conflict', bcf)
    blocked('resolution', br)
    blocked('choice', bh)
    blocked('votes', bv)
    blocked('cap', bm)
    blocked('room', bo)
    fb.label(endl)
    fb.end_try(g)
    fb.label(skip)
    return okf

