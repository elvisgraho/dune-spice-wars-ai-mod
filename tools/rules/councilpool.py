"""The pursuer's Governor ballot size, split from rules/council.py (the 1,300-line rule limit; docs/AI-POLICY.md "Council steering",
"Pursue ballot"). `emit_pursue_ask`: the pursue ballot runs on the FIRST placeVotes call of a council (`build_council_vote`: a
later call, `again`, jumps to `cv_trim` and only trims; marker CN_VOTED), when the deniers have usually placed nothing, so it is
sized against the opposition's reach, not the open votes: the best other choice's votes now + what the factions publicly at war
with us that have not committed may still cast (the deny pool's public test, no private `cnobj`: CN_TENT_MARGIN for one whose
ballot already ran this council, `getFactionVotesLeft` for one that has not; a neutral bank is not opposition) + the
tie-breaker + CN_PURSUE_MARGIN. A reach above every vote we can take waits (`fl wait`): only the free votes, the bank stays for a council it can win and for
the owned charters' renewals (govlead 033747: the all-in 1270 lost by 3 against ~3700 in the other banks, 33 Influence
left, the CouncilSpeaker renewal lost at C2, `inel` to the end; overturns 32a46aa's all-in, made on govlead 012646 when the
deniers could not pool: 1523-219 won against a stock that was only potential, `cvs_fre` pools it now). What the stock holds
above the ask stays for the next council's hold (012646: 1250 of 1250 paid, 210 left, LossOfRights lost 343-335)."""
from rules.common import *  # noqa: F401,F403
from rules.ballotviews import _faction_list, _open_votes, _same_choice, _null_arg

LM = 'logic.state.LandsraadManager.'
CR = 'logic.state.CouncilResolution.'
CN_TIE = 9  # Landsraad_MinorHouses_MaxTieBreaker_Votes (the same number as councilsteer.CN_TIE_VOTES)


def emit_pursue_ask(fb, b, cx, fac, st, lm, tr, ch, want, isd, szf, end):
    """Lowers i32 register `want` (every vote the engine still takes) to the reach of the opposition on resolution `tr`
    (our choice `ch`) in vote steps: best other choice's open votes (every holder) + what the factions publicly at war with us
    that have not committed may still cast + CN_TIE_VOTES + CN_PURSUE_MARGIN + 1. Sets `isd` (replaces vanilla's ballot even by
    fewer votes) and `szf` to 1 (`fl size`) when it lowered `want`. A reach above `want` (cannot be won this council) lowers it to
    the free votes (`szf` 2, `fl wait`): the pooled deniers answer a placed ballot, so an all-in is paid and lost. Never below
    the free votes.
    Falls through otherwise; jumps to `end` without a faction list or choices."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    step = b.const('f64', CN_VOTE_STEP)
    facs, nf = _faction_list(fb, b, st, end)
    c = fb.reg(cx.t('EResolutionChoice'))
    k, best, cv, ask, free, pnd = (fb.reg(i32) for _ in range(6))
    q = fb.reg(f64)
    nwc, pv, left = fb.reg(f64), fb.reg(f64), fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    iy = fb.reg(i32)
    nl3 = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    lp, cd, diff, nlo, fin, ok, yl, yd, yk, yr = (_uid(p) for p in ('pupl', 'pupd', 'pupf', 'pupa', 'pupe', 'pupo', 'pupy', 'pupz', 'pupk', 'pupr'))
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
    # the reach: the best other choice + what the factions publicly at war with us that have not committed may still cast
    fb.op('Mov', dst=ask, src=best)
    fb.op('ToSFloat', dst=nwc, src=b.call(LM + 'get_currentCouncilNumber', lm))
    fb.op('Mov', dst=iy, src=zi)
    b.loop_head(yl)
    fb.op('JSGte', a=iy, b=nf, offset=yd)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JNull', reg=y, offset=yl)
    fb.op('JEq', a=y, b=fac, offset=yl)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=yl)
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, y), offset=yl)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, y, fac), offset=yl)
    fb.op('Mov', dst=left, src=b.call(LM + 'getFactionVotesLeft', lm, tr, y, nl3))
    fb.op('Mov', dst=pnd, src=zi)  # 1: its ballot already ran this council (final but for CN_TENT_MARGIN)
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_VOTED), y, yr, dst=pv)
    fb.op('JSLt', a=pv, b=nwc, offset=yr)
    fb.op('JSLte', a=left, b=b.const('i32', CN_TENT_MARGIN), offset=yr)
    fb.op('Mov', dst=left, src=b.const('i32', CN_TENT_MARGIN))
    fb.label(yr)
    fb.op('Add', dst=ask, a=ask, b=left)
    fb.op('JAlways', offset=yl)
    fb.label(yd)
    fb.op('Add', dst=ask, a=ask, b=b.const('i32', CN_TIE + CN_PURSUE_MARGIN + 1))
    fb.op('ToSFloat', dst=q, src=ask)
    fb.op('Add', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=q, a=q, b=step)
    fb.op('Mul', dst=ask, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
    fb.op('Mov', dst=free, src=b.call(CR + 'getFreeVotes', tr, fac))
    fb.op('JSLte', a=ask, b=want, offset=ok)
    # beyond every vote we can take: this council cannot be won, so the bank waits for the next one (only the free votes,
    # which cost nothing): the deniers pool and answer a placed ballot (govlead 033747), the stock is paid win or lose
    fb.op('Mov', dst=szf, src=b.const('i32', 2))
    fb.op('JSLte', a=want, b=free, offset=fin)
    fb.op('Mov', dst=want, src=free)
    fb.op('Mov', dst=isd, src=one)
    fb.op('JAlways', offset=fin)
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
