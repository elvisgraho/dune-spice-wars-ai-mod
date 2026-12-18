"""Surplus Influence into a charter the faction can win and use (split from rules/councilobj.py; docs/AI-POLICY.md "Charter
slot for the surplus"; REVERSING "Which charter is chosen"; govlead 065454: all four factions sat at their Influence cap nearly
all game, `cnact` held no invest click).

A charter reaches a council only through Influence invested on it in the Landsraad before the council (user rule): the slot
goes to the eligible charter with the highest invested score (at least CN_CHARTER_MIN), and without a click only the random
per-council scores raise a charter (~6 councils with no click at all). What a charter is worth, by data (resolution /
trait rows): CouncilSpeaker one resolution reroll per council, CouncilEye 2 council agents, WaterSellerUnion 2 Solari per
positive Water, LandsraadRepresentative +100 Influence cap and no treaty cost, every one the first election's 2000 Solari +
20 Standing and the Governor's prerequisite (`Me_HasCharterCount` >= 1); CouncilJudge only trains Landsraad soldiers, which
no rule of ours uses, so it is not bought.

`emit_surplus_invest` (estimate pass, `_objective`, every pass): a faction of ours with no council objective of its own (obj
`none` / `watch`: `pursue`, `hold`, `deny`, `dilute` have their own Influence plan) buys the best charter it is eligible for
(`ResolutionManager.isEligible`, the engine's own test: Standing, XP, water, agents, and the Atreides 10k rule) with the
Influence ABOVE what its plans reserve: floor = max(`inf_reserve` (council, war chest, break chest) + PANNEX_INF (the
Peaceful Annexation's price), CN_SURPLUS_KEEP x the Influence cap), so a bank under 75% of its cap spends nothing and the
clicks never take what a plan needs. Not bought when: the Governor charter is eligible with a score of CN_CHARTER_MIN or
more (that race belongs to `pursue` / `deny`, rules/councilobj.py, rules/councilsteer.py); a charter is already the next
council's and the faction is eligible for it (the slot is useful as it is); a rival eligible for the charter has usable
votes that our usable votes after the clicks do not beat by the tie-breaker + 1 (the charter would go to the rival, the
leader included: never feed it); the clicks to the target (the best other eligible charter's score + 1, at least
CN_CHARTER_MIN) cost more than the surplus. The ballot is vanilla's with the usual `lost` / `cut` / `topup` trims. Row
`cnact` act `surp`."""
from rules.common import *  # noqa: F401,F403
from rules.ballotviews import _null_arg
from rules.dipobs import _nul
from rules.councilsteer import CN_TIE_VOTES
from rules.vgate import vanilla_gate

LM = 'logic.state.LandsraadManager.'
RM = 'logic.state.ResolutionManager.'


def emit_surplus_invest(fb, b, cx, helpers, x, lm, obj, gk, facs, nf, floor):
    """Faction register `x`, estimate pass: the surplus charter purchase described in the module doc. `obj` is the objective
    tag (String register), `gk` the Governor charter's id, `floor` an f64 register holding `inf_reserve` of `x` (the caller
    reads it: this module cannot import rules/councilobj.py)."""
    f64, i32, string, dyn = cx.t('f64'), cx.t('i32'), cx.t('String'), cx.t('dyn')
    zi, zero, one = b.const('i32', 0), b.const('f64', 0), b.const('i32', 1)
    done, objok, loop, aft, t2, t3, isgov, nxt, govok, chok, othok = (
        _uid(p) for p in ('cvsd', 'cvso', 'cvsl', 'cvsa', 'cvs2', 'cvs3', 'cvsg', 'cvsn', 'cvsv', 'cvsc', 'cvsh'))
    # ---- who: an AI of ours (a human buys by hand, a VANILLA_FACTIONS faction keeps vanilla) with no objective of its own
    fb.op('JNull', reg=b.field(x, 'aiController'), offset=done)
    vanilla_gate(fb, b, x, done)
    fb.op('JEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('none'))), b=zi, offset=objok)
    fb.op('JNotEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('watch'))), b=zi, offset=done)
    fb.label(objok)
    fb.op('JTrue', cond=b.call(LM + 'isInCouncil', lm), offset=done)
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset=done)
    res = b.field(st, 'resolutions')
    fb.op('JNull', reg=res, offset=done)
    # ---- the surplus: the stock above the floor (plans' reserves + the Annexation price, or the ballot bank of CN_SURPLUS_KEEP of the cap)
    stock, cap, fl, sp, cost, cv = (fb.reg(f64) for _ in range(6))
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=cap, src=stock)
    nocap = _uid('cvsk')
    mxi = b.call('ent.Faction.getMaxResStock', x, fb.string('Influence'))
    fb.op('JNull', reg=mxi, offset=nocap)
    fb.op('SafeCast', dst=cv, src=mxi)
    fb.op('JSLte', a=cv, b=stock, offset=nocap)
    fb.op('Mov', dst=cap, src=cv)
    fb.label(nocap)
    fb.op('Mul', dst=fl, a=cap, b=b.const('f64', CN_SURPLUS_KEEP))
    fb.op('Add', dst=cost, a=floor, b=b.const('f64', PANNEX_INF))
    keepok = _uid('cvsb')
    fb.op('JSGte', a=fl, b=cost, offset=keepok)
    fb.op('Mov', dst=fl, src=cost)
    fb.label(keepok)
    fb.op('Sub', dst=sp, a=stock, b=fl)
    fb.op('JSLt', a=sp, b=b.const('f64', CN_INV_COST), offset=done)
    # ---- the charters: top two scores of the engine's eligible ones (the slot goes to the highest), the Governor's, the best
    # one this faction is eligible for and can use (kid, kscore, krow), whether the chosen one is already one of those
    av = b.call(RM + 'getAvailableCharters', res)
    fb.op('JNull', reg=av, offset=done)
    i, n, ps, mx1, mx2, kscore, gsc, gel, chel = (fb.reg(i32) for _ in range(9))
    id1, kid = _nul(fb, string), _nul(fb, string)
    krow = _nul(fb, dyn)
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=n, src=b.field(av, 'length'))
    fb.op('Mov', dst=mx1, src=b.const('i32', -1))
    fb.op('Mov', dst=mx2, src=b.const('i32', -1))
    fb.op('Mov', dst=kscore, src=b.const('i32', -1))
    fb.op('Mov', dst=gsc, src=zi)
    fb.op('Mov', dst=gel, src=zi)
    fb.op('Mov', dst=chel, src=zi)
    chosen = fb.get(lm, 'data', 'choosenCharter')
    b.loop_head(loop)
    fb.op('JSGte', a=i, b=n, offset=aft)
    e = b.call('hl.types.ArrayObj.getDyn', av, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=loop)
    eid = fb.get(e, 'id')
    fb.op('JNull', reg=eid, offset=loop)
    fb.op('JFalse', cond=b.call(LM + 'isCharterEligible', lm, e), offset=loop)
    fb.op('Mov', dst=ps, src=b.call(LM + 'getCharterPriority', lm, b.cast(eid, 'String')))
    fb.op('JSLte', a=ps, b=mx1, offset=t2)  # a new highest score: the old one is the second
    fb.op('Mov', dst=mx2, src=mx1)
    fb.op('Mov', dst=mx1, src=ps)
    fb.op('Mov', dst=id1, src=b.cast(eid, 'String'))
    fb.op('JAlways', offset=t3)
    fb.label(t2)
    fb.op('JSLte', a=ps, b=mx2, offset=t3)
    fb.op('Mov', dst=mx2, src=ps)
    fb.label(t3)
    fb.op('JEq', a=b.call('String.__compare', gk, eid), b=zi, offset=isgov)
    fb.op('JFalse', cond=b.call(RM + 'isEligible', res, x, e), offset=loop)
    fb.op('JNull', reg=chosen, offset=nxt)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(eid, 'String'), chosen), b=zi, offset=nxt)
    fb.op('Mov', dst=chel, src=one)  # the chosen charter is one this faction is eligible for
    fb.label(nxt)
    fb.op('JEq', a=b.call('String.__compare', fb.string('CouncilJudge'), eid), b=zi, offset=loop)  # no use for Landsraad soldiers
    fb.op('JEq', a=b.call(RM + 'getCharterOwner', res, b.cast(eid, 'String')), b=x, offset=loop)  # it already holds it
    fb.op('JSLte', a=ps, b=kscore, offset=loop)
    fb.op('Mov', dst=kscore, src=ps)
    fb.op('Mov', dst=kid, src=b.cast(eid, 'String'))
    fb.op('Mov', dst=krow, src=e)
    fb.op('JAlways', offset=loop)
    fb.label(isgov)
    fb.op('Mov', dst=gel, src=one)
    fb.op('Mov', dst=gsc, src=ps)
    fb.op('JAlways', offset=loop)
    fb.label(aft)
    fb.op('JNull', reg=kid, offset=done)  # nothing this faction can use
    # the Governor race belongs to pursue / deny; a charter the faction is eligible for is already the next one's
    fb.op('JEq', a=gel, b=zi, offset=govok)
    fb.op('JSLt', a=gsc, b=b.const('i32', CN_CHARTER_MIN), offset=govok)
    fb.op('JAlways', offset=done)
    fb.label(govok)
    fb.op('JNull', reg=chosen, offset=chok)
    fb.op('JNotEq', a=chel, b=zi, offset=done)
    fb.label(chok)
    # ---- the target: the best OTHER eligible charter's score + 1, at least the minimum
    oth, tgt, need, inc = (fb.reg(i32) for _ in range(4))
    fb.op('Mov', dst=oth, src=mx1)
    fb.op('JNotEq', a=b.call('String.__compare', kid, id1), b=zi, offset=othok)
    fb.op('Mov', dst=oth, src=mx2)
    fb.label(othok)
    fb.op('Add', dst=tgt, a=oth, b=one)
    tmin = _uid('cvst')
    fb.op('JSGte', a=tgt, b=b.const('i32', CN_CHARTER_MIN), offset=tmin)
    fb.op('Mov', dst=tgt, src=b.const('i32', CN_CHARTER_MIN))
    fb.label(tmin)
    fb.op('Sub', dst=need, a=tgt, b=kscore)
    fb.op('JSLte', a=need, b=zi, offset=done)  # already the highest
    fb.op('Mov', dst=inc, src=b.call(LM + 'getInvestmentIncrement', lm, x))
    fb.op('JSLte', a=inc, b=zi, offset=done)
    # the clicks to the target (a click scores `inc`; ceil) and their price against the surplus
    fn, fi = fb.reg(f64), fb.reg(f64)
    fb.op('ToSFloat', dst=fn, src=need)
    fb.op('ToSFloat', dst=fi, src=inc)
    fb.op('Add', dst=fn, a=fn, b=fi)
    fb.op('Sub', dst=fn, a=fn, b=b.const('f64', 1))
    fb.op('SDiv', dst=fn, a=fn, b=fi)
    fb.op('ToSFloat', dst=cost, src=b.to_int(fn))
    fb.op('Mul', dst=cost, a=cost, b=b.const('f64', CN_INV_COST))
    fb.op('JSLt', a=sp, b=cost, offset=done)
    # ---- the rivals: no faction eligible for this charter may out-vote us (the leader included: it must not be fed)
    nulu = _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)
    orv, ut, us = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    oi = fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    rl, rd = _uid('cvsr'), _uid('cvse')
    fb.op('Mov', dst=orv, src=zero)
    fb.op('Mov', dst=oi, src=zi)
    b.loop_head(rl)
    fb.op('JSGte', a=oi, b=nf, offset=rd)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, oi), 'ent.Faction'))
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=y, offset=rl)
    fb.op('JEq', a=y, b=x, offset=rl)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=rl)  # eliminated: casts nothing
    fb.op('JFalse', cond=b.call(RM + 'isEligible', res, y, krow), offset=rl)
    fb.op('ToSFloat', dst=ut, src=b.call(LM + 'getFactionSpendableVotes', lm, y, nulu))
    fb.op('JSLte', a=ut, b=orv, offset=rl)
    fb.op('Mov', dst=orv, src=ut)
    fb.op('JAlways', offset=rl)
    fb.label(rd)
    fb.op('ToSFloat', dst=us, src=b.call(LM + 'getFactionSpendableVotes', lm, x, nulu))
    fb.op('Sub', dst=us, a=us, b=cost)
    fb.op('Add', dst=orv, a=orv, b=b.const('f64', CN_TIE_VOTES + 1))
    fb.op('JSLt', a=us, b=orv, offset=done)
    # ---- the clicks, in one pass (the yield falls a day's worth with every pass): stop at the target, when the engine refuses,
    # when nothing was paid or when the stock would fall under the floor
    inf0, inf1 = fb.reg(f64), fb.reg(f64)
    er, sc2 = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=er, src=zi)
    clk = _uid('cvsq')
    b.loop_head(clk)
    fb.op('Mov', dst=sc2, src=b.call(LM + 'getCharterPriority', lm, kid))
    fb.op('JSGte', a=sc2, b=tgt, offset=done)
    fb.op('JFalse', cond=b.call(LM + 'canInvestOnCharter', lm, x, kid), offset=done)
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('Sub', dst=cv, a=inf0, b=b.const('f64', CN_INV_COST))
    fb.op('JSLt', a=cv, b=fl, offset=done)
    fb.op('EnumIndex', dst=er, value=b.call(LM + 'investOnCharter', lm, x, kid))
    fb.op('Mov', dst=inf1, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=sc2, src=b.call(LM + 'getCharterPriority', lm, kid))
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(x, 'kind')), ('act', 'surp'), ('r', kid), ('n', sc2), ('want', tgt), ('inf', inf0),
             ('inf2', inf1), ('obj', obj), ('cs', oth), ('tg', cost), ('res', er)])
    fb.op('JSGte', a=inf1, b=inf0, offset=done)  # nothing was paid: the engine refused
    fb.op('JAlways', offset=clk)
    fb.label(done)
