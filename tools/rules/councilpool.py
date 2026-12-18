"""The pursuer's Governor ballot size, split from rules/council.py (the 1,300-line rule limit; docs/AI-POLICY.md "Council steering",
"Pursue ballot"). `emit_pursue_ask`: the pursue ballot runs on the FIRST placeVotes call of a council (`build_council_vote`: a
later call, `again`, jumps to `cv_trim` and only trims; marker CN_VOTED), when the deniers have usually placed nothing, so it is
sized against the opposition's reach, not the open votes: the best other choice's votes now + what every faction that has not
committed may still cast (`_pending`, the reading `lost` / `cut` / `topup` use: CN_TENT_MARGIN for a faction with a placed
ballot, `getFactionVotesLeft` for one without) + the tie-breaker + CN_PURSUE_MARGIN. What the stock holds above that stays for
the next council's hold (govlead 012646: 1250 of 1250 paid, 210 left, LossOfRights lost 343-335, ~300 s short of a win)."""
from rules.common import *  # noqa: F401,F403
from rules.ballotviews import _faction_list, _open_votes, _same_choice, _null_arg
from rules.councilsteer import _pending

LM = 'logic.state.LandsraadManager.'
CR = 'logic.state.CouncilResolution.'
CN_TIE = 9  # Landsraad_MinorHouses_MaxTieBreaker_Votes (the same number as councilsteer.CN_TIE_VOTES)


def emit_pursue_ask(fb, b, cx, fac, st, lm, tr, ch, want, isd, szf, end):
    """Lowers i32 register `want` (every vote the engine still takes) to the reach of the opposition on resolution `tr`
    (our choice `ch`) in vote steps: best other choice's open votes (every holder) + `_pending` + CN_TIE_VOTES +
    CN_PURSUE_MARGIN + 1. Sets `isd` (replaces vanilla's ballot even by fewer votes) and `szf` to 1 (`fl size`) when it
    lowered `want`. A reach above every vote we can take cannot be beaten, whatever the paid votes (the opposition may pool
    more than our whole stock): the ballot is the free votes only, `szf` 2 (`fl reach`), and the Influence stays for the next
    council. Never below the free votes. Falls through otherwise; jumps to `end` without a faction list or choices."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    step = b.const('f64', CN_VOTE_STEP)
    facs, nf = _faction_list(fb, b, st, end)
    c = fb.reg(cx.t('EResolutionChoice'))
    k, best, cv, ask, free, pnd = (fb.reg(i32) for _ in range(6))
    q = fb.reg(f64)
    nl3 = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    lp, cd, diff, nlo, fin, ok = (_uid(p) for p in ('pupl', 'pupd', 'pupf', 'pupa', 'pupe', 'pupo'))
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
    # the reach: what every faction that has not committed may still put on any one choice (ours excluded: `fac`)
    fb.op('Mov', dst=ask, src=best)
    _pending(fb, b, cx, lm, facs, nf, fac, tr, nl3, ask, pnd)
    fb.op('Add', dst=ask, a=ask, b=b.const('i32', CN_TIE + CN_PURSUE_MARGIN + 1))
    fb.op('ToSFloat', dst=q, src=ask)
    fb.op('Add', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=q, a=q, b=step)
    fb.op('Mul', dst=ask, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
    fb.op('Mov', dst=free, src=b.call(CR + 'getFreeVotes', tr, fac))
    fb.op('JSLte', a=ask, b=want, offset=ok)
    fb.op('Mov', dst=ask, src=free)  # beyond every vote we can take: keep the Influence
    fb.op('Mov', dst=szf, src=b.const('i32', 2))
    fb.label(ok)
    fb.op('JSGte', a=ask, b=free, offset=nlo)  # a ballot is never below the free votes
    fb.op('Mov', dst=ask, src=free)
    fb.label(nlo)
    fb.op('JSGte', a=ask, b=want, offset=fin)  # nothing to lower
    fb.op('Mov', dst=want, src=ask)
    fb.op('Mov', dst=isd, src=one)
    fb.op('JNotEq', a=szf, b=zi, offset=fin)
    fb.op('Mov', dst=szf, src=one)
    fb.label(fin)
