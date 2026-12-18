"""The pursuer's Governor ballot size, split from rules/council.py (the 1,300-line rule limit; docs/AI-POLICY.md "Council steering",
"Pursue ballot"). `emit_pursue_ask`: a `pursue` ballot on the Governor vote asks for the open opposition + the tie-breaker +
CN_PURSUE_MARGIN instead of every vote the engine takes, and never pays more than CN_PURSUE_PAY of the stock, so the Influence
that defends the tenure at the next council stays (govlead 012646: 1250 of 1250 against ~150 real opposition, then 210 at the
next council and the tenure lost 343-335, ~300 s short of a Political win)."""
from rules.common import *  # noqa: F401,F403
from rules.ballotviews import _faction_list, _open_votes, _same_choice

CR = 'logic.state.CouncilResolution.'
CN_TIE = 9  # Landsraad_MinorHouses_MaxTieBreaker_Votes (the same number as councilsteer.CN_TIE_VOTES)


def emit_pursue_ask(fb, b, cx, fac, st, tr, ch, want, isd, szf, end):
    """Lowers i32 register `want` (every vote the engine still takes) to the ballot a `pursue` ballot on resolution `tr`
    (choice `ch`) asks for: the best other choice's votes on the open ballot now (every holder, minor houses included) +
    CN_TIE_VOTES + CN_PURSUE_MARGIN, in vote steps; never below the free votes, never above the free votes + CN_PURSUE_PAY of
    the stock (the votes beyond the free ones cost 1 Influence each). Sets `isd` (the ballot replaces vanilla's even by
    fewer votes) and `szf` (the `cnact vote` row says `fl size`) to 1 when it lowered `want`; falls through otherwise.
    Jumps to `end` when the state has no faction list or the resolution no choices."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    step = b.const('f64', CN_VOTE_STEP)
    facs, nf = _faction_list(fb, b, st, end)
    c = fb.reg(cx.t('EResolutionChoice'))
    k, best, cv, ask, free, lim = (fb.reg(i32) for _ in range(6))
    q, stk = fb.reg(f64), fb.reg(f64)
    lp, cd, diff, nlo, nhi, fin = (_uid(p) for p in ('pupl', 'pupd', 'pupf', 'pupa', 'pupb', 'pupe'))
    ca = b.cast(fb.get(tr, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset=end)
    fb.op('Mov', dst=best, src=zi)
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=k, b=b.field(ca, 'length'), offset=cd)
    fb.op('Mov', dst=c, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, k), 'EResolutionChoice'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset=lp)
    _same_choice(fb, b, cx, c, ch, diff)
    fb.op('JAlways', offset=lp)  # our own choice
    fb.label(diff)
    _open_votes(fb, b, cx, tr, facs, nf, c, cv)
    fb.op('JSLte', a=cv, b=best, offset=lp)
    fb.op('Mov', dst=best, src=cv)
    fb.op('JAlways', offset=lp)
    fb.label(cd)
    # the ask: the opposition + the tie-breaker + the margin, in vote steps (rounded up)
    fb.op('Add', dst=ask, a=best, b=b.const('i32', CN_TIE + CN_PURSUE_MARGIN + 1))
    fb.op('ToSFloat', dst=q, src=ask)
    fb.op('Add', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=q, a=q, b=step)
    fb.op('Mul', dst=ask, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
    # the most it may pay: the free votes + CN_PURSUE_PAY of the stock (rounded down to a step)
    fb.op('Mov', dst=free, src=b.call(CR + 'getFreeVotes', tr, fac))
    fb.op('Mov', dst=stk, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    fb.op('Mul', dst=q, a=stk, b=b.const('f64', CN_PURSUE_PAY))
    fb.op('SDiv', dst=q, a=q, b=step)
    fb.op('Mul', dst=lim, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
    fb.op('Add', dst=lim, a=lim, b=free)
    fb.op('JSLte', a=ask, b=lim, offset=nhi)
    fb.op('Mov', dst=ask, src=lim)
    fb.label(nhi)
    fb.op('JSGte', a=ask, b=free, offset=nlo)  # a ballot is never below the free votes
    fb.op('Mov', dst=ask, src=free)
    fb.label(nlo)
    fb.op('JSGte', a=ask, b=want, offset=fin)  # nothing to lower
    fb.op('Mov', dst=want, src=ask)
    fb.op('Mov', dst=isd, src=one)
    fb.op('Mov', dst=szf, src=one)
    fb.label(fin)
