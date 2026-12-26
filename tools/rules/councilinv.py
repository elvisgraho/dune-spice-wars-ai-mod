"""Surplus Influence into a charter the faction can win and use (split from rules/councilobj.py; docs/AI-POLICY.md "Charter
slot for the surplus"; REVERSING "Which charter is chosen"; govlead 065454: all four factions sat at their Influence cap nearly
all game, `cnact` held no invest click).

A charter reaches a council only through Influence invested on it in the Landsraad before the council (user rule): the slot
goes to the eligible charter with the highest invested score (at least CN_CHARTER_MIN), and without a click only the random
per-council scores raise a charter (~6 councils with no click at all). What a charter is worth, by data (resolution /
trait rows): CouncilSpeaker one resolution reroll per council, CouncilEye 2 council agents, WaterSellerUnion 2 Solari per
positive Water, (LandsraadRepresentative +100 Influence cap and no treaty cost: never available while the Political victory is on, `ResolutionManager.isCharterAvailable`, so never a candidate), every one the first election's 2000 Solari +
20 Standing and the Governor's prerequisite (`Me_HasCharterCount` >= 1); CouncilJudge only trains Landsraad soldiers, which
no rule of ours uses, so it is not bought.

`emit_surplus_invest` (estimate pass, `_objective`, every pass): a faction of ours with no council objective of its own (obj
`none` / `watch`: `pursue`, `hold`, `deny`, `dilute` have their own Influence plan) invests the Influence ABOVE the plan's
floor (rules/infplan.py: max(`inf_reserve` + PANNEX_INF, CN_SURPLUS_KEEP x the Influence cap less the income to the next
council)) in the best charter it is eligible for (`ResolutionManager.isEligible`, the engine's own test: Standing, XP, water,
agents, and the Atreides 10k rule). The floor reads the income against the cap (the bank it means to bring to the council is
CN_SURPLUS_KEEP x cap; the income refills part of it), so a faction at its cap always has its income to spend; it was a flat
0.75 x cap (9220c71), which left Atreides 163 spendable at a 650 cap for five councils of c563968 (ballots trimmed to the
margin, nothing else to buy). Target, in this order:
1. The GOVERNOR's charter when the faction is eligible for it (Standing 450 and a charter held, data `eligibilityConds`) and
   does not hold it: the user's rule, "if you want gov or some charter role, you need to spend influence voting on it in the
   landsraat before the council starts so it gets picked". The score to reach is the best other charter's + 1 (at least
   CN_CHARTER_MIN). The surplus path used to leave the Governor to `pursue` / `deny` (route `gov` only), so a faction that
   was eligible for it with 650 Influence on a `hold`-less route (c563968 Atreides from g6013) never clicked it. The ballot is
   then vanilla's (own candidacy, interest 4) and a win makes it the sitting governor, `hold`.
2. Otherwise one other charter it is eligible for (CouncilSpeaker, CouncilEye, WaterSellerUnion; CouncilJudge only trains
   Landsraad soldiers, not bought), in this ORDER: the Speaker first, whatever the scores (its one reroll per council,
   `rules/councilspk.py`, is the only defence of a charter holder against `LossOfRights`, which revokes every active charter
   and passed in 16 of 18 appearances, REVERSING "LossOfRights interest"); then, with a charter already held, an EXTRA charter
   (Eye, WaterSellerUnion) only when the Speaker is held. The extra one is worth 2000 Solari + 20 Standing once (the kind's
   first election, `isFirstElectionAvailable`) and its effect (Eye 2 agents, WaterSellerUnion 2 Solari per net Water), about
   200 Influence of clicks and the ballot; without the Speaker it opens `LossOfRights` (it needs `Game_ActiveCharters` >= 2:
   one held charter alone cannot list it, two of ours can) and a 3-AI No of 1000+ against our 500-750 revokes the first
   charter too, the prerequisite of the Governor. The first charter has no such exposure and is any (the best score). Row
   `nosurp` why `expo` when only extras were left.
The target carries a lead: the best other score + 1 + the score the other seats can still add before the lock
(`infplan.emit_charter_reach`, the sum of one click a pass per faction at the falling yield). 125938: Atreides' Governor
(61) and CouncilJudge (51) ran a duel g7215-g7486, the rival's score +17 a pass (30 -> 196), ours bought back to +1 once a pass
(15 `surp` rows of 10, 640 Influence idle at the cap), and the lock goes to the last click; the lead ends it at the first
purchase and only the stock above the floor pays it.
Not bought when: the Governor charter is eligible for another faction with a banked score of CN_CHARTER_MIN or more and not
for us (that race belongs to `deny`, rules/councilobj.py, rules/councilsteer.py); the target is already the next council's
(for a non-Governor charter only when we are eligible for it and out-voted by no rival); a rival eligible for the charter has
usable votes that our usable votes after the clicks do not beat by the tie-breaker + 1 (the charter would go to the rival, the
leader included: never feed it); the clicks to the target cost more than the surplus. Row `cnact` act `surp`.

When nothing is bought, `emit_surplus_invest` logs why (`cnact` act `nosurp`, once per faction, council and reason; `ic` the
income to the council, `flr` the floor): `why` obj (a plan of its own holds the Influence: `obj`), keep (the stock does not
clear the floor `flr`), elig (no charter it passes `isEligible` for: `sd` its Standing, `ne` how many it is eligible for), gov
(the Governor race is `deny`'s), chosen (the chosen charter is ours to win), top / inc / cost (the target is met, no
increment, the clicks cost more than `sp`), expo (only an extra charter, with no Speaker held, was left), rival (the opposition `orv` beats our votes `us` after the clicks), refused (the
engine took no click).

Opposition (`emit_charter_opposition`): the best usable votes AT THE BALLOT (`emit_ballot_votes`: today's plus the income to
the council, at the cap; ours the same) among the other factions eligible for the charter; with none (a sole candidate, the
engine offers a No) CN_NO_SHARE (0.78) of the ineligible AIs' ballot votes, the share `placeVotes` puts on the No against the
agenda's other two resolutions (see the function: bb600b8 counted the field's whole votes, 26502f2 none, de8827a a third;
140258 c11 placed 720 against our 691). The price the
rival test charges is the clicks to the target AND its lead (22 clicks, 210 Influence at 140258 c11, not the base 10). A
chosen CouncilJudge is no use, so it does not make the slot "useful as it is" (140258 c10: 420 s idle at the cap). Outbid a rival's slot: the chosen charter is also not "useful as
it is" when we are eligible for it and a richer rival is eligible too (`chlose`): the clicks then go onto
another charter we can win, never onto the chosen one. Our candidacy on a bought charter is kept out of the war-chest trim of
`build_council_vote` (`emit_skip_own_charter`): `cut` / `topup` / `lost` judge it.

Who cannot buy (engine, data): Fremen has `neverAccessToRes` Standing and CouncilVote (no Standing, no vote income, no
Landsraad seat), so its only charter is the Governor's (Fremen-only conditions: 20% of the regions, every active sietch allied,
76% of the sietches not Devastated, no prerequisite charter); its Influence bank (cap 1200 + 50 per allied sietch) is the vote
of that route and its No votes against sole candidates, and its overflow has no charter sink. Standing for the others comes from
the Embassy (+10 / council), Propaganda Cell (+1), Intelligence Network (+10 on a won resolution), a Non-aggression Pact (+4 per
council each), ImperialAudit (+30, a Landsraad seat is needed) and CrashedShip rewards, none bought with Influence directly; a Non-aggression Pact's price is Influence, so the spare Influence of a faction under the Standing its next charter asks buys one (rules/standpact.py: 250 for CouncilSpeaker / Judge / Eye /
WaterSellerUnion, 350 LandsraadRepresentative, 450 the Governor; the Standing cap is 500). Standing grew +8 to +26 a council in c563968 (Harkonnen 212 -> 294, Smugglers 200 -> 298 over ten
councils, Atreides 210 -> 469 with its Embassy), so the Governor's 450 is a late-game door for the others and the pact's +4 a council each is a small part of it"""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.ballotviews import _null_arg, _choice_faction, _faction_list, _open_votes, _pick_choice, _same_choice
from rules.wrappers import _nul
from rules.councilsteer import CN_TIE_VOTES, _turn_of, _answer, _first_choice
from rules.councilpledge import emit_pledge_skip, emit_pledge_cap_clamp
from rules.infplan import emit_charter_reach, emit_council_income
from rules.vgate import vanilla_gate

LM = 'logic.state.LandsraadManager.'
RM = 'logic.state.ResolutionManager.'
CR = 'logic.state.CouncilResolution.'
CN_DIL_RIVAL = 0.18       # rival CHOAM share ratio (>= 18%) that triggers live CHOAMDilution Yes voting
CN_DIL_MAX_OWN = 0.20     # never push CHOAMDilution Yes when we hold >= 20% CHOAM shares (win sprint)
CN_DIL_TGT_OWN = 0.15     # max own share ratio to dilute a V_TGT CHOAM-route leader still below CN_DIL_RIVAL
CN_SURP_MIN_KEEP = 65.0      # minimum tactical Influence floor kept when investing/contesting non-objective ballots
CN_SURP_STOCK_KEEP = 0.40    # share of current Influence stock kept as tactical reserve (instead of 0.75 * max_cap)
CN_CHARTER_MIN_KEEP = 25.0   # relaxed tactical floor for high-ROI charters when WAR_RESERVE == 0 and obj == 'none'
CN_CHARTER_STOCK_KEEP = 0.20 # relaxed stock keep share for high-ROI charters when WAR_RESERVE == 0 and obj == 'none'
CN_CHARTER_ADD_MAX = 160.0   # base max extra Influence to win a high-ROI charter (scaled up dynamically near cap)
CN_CHARTER_CAP_KEEP = 80.0   # Influence reserve kept by dynamic charter cap when stock < CN_CHARTER_HI_INF
CN_CHARTER_HI_INF = 220.0    # Influence stock threshold using tighter CN_CHARTER_HI_KEEP for high-ROI charters
CN_CHARTER_HI_KEEP = 60.0    # ... keep buffer when stock >= CN_CHARTER_HI_INF (e.g. 285 -> up to 225 Inf)
CN_SURP_OVF_INF = 260.0      # high surplus Influence floor: bypass conservative rival ceiling & relax charter keep
CN_SURP_OVF_SHARE = 0.65     # competitive ballot share against rival's 100%-of-cap ceiling when stock >= CN_SURP_OVF_INF
CN_ROI_ADD_MAX = 90.0        # base max extra Influence to win a high-ROI bonus resolution
CN_ROI_OVF_KEEP = 180.0      # Influence reserve kept when scaling ROI bonus budget at stock >= CN_SURP_OVF_INF
CN_ROI_CHARTERS = ('CouncilSpeaker', 'CouncilEye', 'WaterSellerUnion', 'CouncilJudge')
CN_ROI_BONUSES = ('TaxNegociations', 'ImperialIntelligence', 'ImperialPropaganda', 'InfrastructureValidations', 'MilitaryService')
CN_NEG_RAMP_SH = 0.08     # leading rival's CHOAM share ratio (>= 8%) that triggers elevated CHOAMNegotiations contest
CN_NEG_THREAT_SH = 0.18   # leading rival's CHOAM share ratio (>= 18%) that triggers high-budget CHOAMNegotiations contest
CN_NEG_ADD_BASE = 50.0    # max extra Influence to win CHOAMNegotiations (+300 Solari/village) when no rival ramps CHOAM
CN_NEG_ADD_RAMP = 90.0    # ... when leading rival holds >= CN_NEG_RAMP_SH CHOAM shares or obj is `dilute`
CN_NEG_ADD_THREAT = 160.0 # ... when leading rival holds >= CN_NEG_THREAT_SH CHOAM shares
CN_AGENDA_SLOTS = 3  # Landsraad_Resolutions_Propositions_Count: the resolutions of one council (the chosen charter is slot 1)
# `Politics.placeVotes` (f@8484, decompiled): the votes an AI places on a choice = its spendable votes x coeff / sum of the coeffs of
# the choices it keeps, coeff = `AI_Landsraad_VoteCoeff_BaseValues`[interest] (Interesting 1, Important 3, Essential 5; Default 0) +
# Math.random() (mean 0.5). No percentage cap: `AI_Landsraad_VotesPercentage` is not read by the function; it places the whole bank.
CN_NO_COEFF = 3.5  # the No on a sole candidate (interest 3, Important): 3 + the mean random 0.5
CN_FILL_COEFF = 0.5  # one of the council's other resolutions at the default interest 1 (base 0): the mean random 0.5
# the No's share of an ineligible AI's bank on an agenda with no LossOfRights: 3.5 / (3.5 + 2 x 0.5) = 0.78 (140258 c11: Smugglers
# 250 of 450, Fremen 220 of 300, Harkonnen 250 of 367 = 0.55-0.73, one interest-2 pick or rounding to 10 below it). A LossOfRights
# Yes at interest 3 halves it, at 4 (another faction governs) takes all of it: the price is the upper read.
CN_NO_SHARE = CN_NO_COEFF / (CN_NO_COEFF + (CN_AGENDA_SLOTS - 1) * CN_FILL_COEFF)


def emit_surplus_invest(fb, b, cx, helpers, x, lm, obj, gk, facs, nf, floor):
    """Faction register `x`, estimate pass: the surplus charter purchase described in the module doc. `obj` is the objective
    tag (String register), `gk` the Governor charter's id, `floor` an f64 register holding `inf_reserve` of `x` (the caller
    reads it: this module cannot import rules/councilobj.py)."""
    f64, i32, string, dyn = cx.t('f64'), cx.t('i32'), cx.t('String'), cx.t('dyn')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    done, objok, loop, aft, t2, t3, isgov, nxt, govok, chok, othok = (
        _uid(p) for p in ('cvsd', 'cvso', 'cvsl', 'cvsa', 'cvs2', 'cvs3', 'cvsg', 'cvsn', 'cvsv', 'cvsc', 'cvsh'))
    # every register the exit row reads is written before the first jump to `done`; `lg` is the exit stage (0: nothing to say)
    lg, cnum, ne = (fb.reg(i32) for _ in range(3))
    fl, sp, cost, stock, cv, orv, us, sd, icm = (fb.reg(f64) for _ in range(9))
    kscore, tgt = fb.reg(i32), fb.reg(i32)
    why = fb.reg(string)
    for r in (lg, ne, tgt):
        fb.op('Mov', dst=r, src=zi)
    for r in (fl, sp, cost, stock, cv, orv, us, sd, icm):
        fb.op('Mov', dst=r, src=b.const('f64', 0))
    fb.op('Mov', dst=kscore, src=b.const('i32', -1))
    fb.op('Mov', dst=why, src=fb.string('none'))

    def mark(code, reason):
        fb.op('Mov', dst=lg, src=b.const('i32', code))
        fb.op('Mov', dst=why, src=fb.string(reason))
    # ---- who: an AI of ours (a human buys by hand, a VANILLA_FACTIONS faction keeps vanilla) with no objective of its own
    fb.op('JNull', reg=b.field(x, 'aiController'), offset=done)
    vanilla_gate(fb, b, x, done)
    mark(1, 'obj')  # a plan of its own (`pursue`, `hold`, `deny`) holds the Influence; `dilute` spends only surplus above `floor`
    fb.op('JEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('none'))), b=zi, offset=objok)
    fb.op('JEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('dilute'))), b=zi, offset=objok)
    fb.op('JNotEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('watch'))), b=zi, offset=done)
    fb.label(objok)
    mark(0, 'none')
    fb.op('JTrue', cond=b.call(LM + 'isInCouncil', lm), offset=done)
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset=done)
    res = b.field(st, 'resolutions')
    fb.op('JNull', reg=res, offset=done)
    # ---- the surplus: stock above max(max(0, CN_RESERVE - icm), WAR_RESERVE, BREAK_RESERVE) [+ PANNEX_INF for Atreides]
    # and tactical floor max(CN_SURP_MIN_KEEP, 40% stock); crediting `icm` against next-council `CN_RESERVE` prevents
    # passive `watch` reserves from climbing to the 400 cap and overflowing Influence while keeping immediate chests intact
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    emit_council_income(fb, b, cx, x, lm, icm)
    zf_s = b.const('f64', 0)
    fb.op('Mov', dst=fl, src=zf_s)
    cn_sk, cn_ok, wr_sk, bk_sk = (_uid(p) for p in ('cvcn', 'cvck', 'cvwr', 'cvbk'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_RESERVE), x, cn_sk, dst=fl)
    fb.op('Sub', dst=fl, a=fl, b=icm)
    fb.op('JSGte', a=fl, b=zf_s, offset=cn_ok)
    fb.op('Mov', dst=fl, src=zf_s)
    fb.label(cn_ok)
    fb.label(cn_sk)
    _map_val(fb, b, cx, _global_map(fb, b, cx, WAR_RESERVE), x, wr_sk, dst=cv)
    fb.op('JSLte', a=cv, b=fl, offset=wr_sk)
    fb.op('Mov', dst=fl, src=cv)
    fb.label(wr_sk)
    _map_val(fb, b, cx, _global_map(fb, b, cx, BREAK_RESERVE), x, bk_sk, dst=cv)
    fb.op('JSLte', a=cv, b=fl, offset=bk_sk)
    fb.op('Mov', dst=fl, src=cv)
    fb.label(bk_sk)
    no_pa, tfl_min, tfl_ok = _uid('cvpa'), _uid('cvtm'), _uid('cvfk')
    fk_s = fb.get(x, 'kind')
    fb.op('JNull', reg=fk_s, offset=no_pa)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fk_s, 'String'), fb.dyn(fb.string('Atreides'))), b=zi, offset=no_pa)
    fb.op('Add', dst=fl, a=fl, b=b.const('f64', PANNEX_INF))
    fb.label(no_pa)
    fb.op('Mul', dst=cv, a=stock, b=b.const('f64', CN_SURP_STOCK_KEEP))
    fb.op('JSGte', a=cv, b=b.const('f64', CN_SURP_MIN_KEEP), offset=tfl_min)
    fb.op('Mov', dst=cv, src=b.const('f64', CN_SURP_MIN_KEEP))
    fb.label(tfl_min)
    fb.op('JSGte', a=fl, b=cv, offset=tfl_ok)
    fb.op('Mov', dst=fl, src=cv)
    fb.label(tfl_ok)
    fb.op('Sub', dst=sp, a=stock, b=fl)
    mark(3, 'keep')  # the stock does not clear the tactical reserve floor
    fb.op('JSLt', a=sp, b=b.const('f64', CN_INV_COST), offset=done)
    mark(0, 'none')
    # ---- the charters: top two scores of the engine's eligible ones (the slot goes to the highest), the Governor's, the best
    # one this faction is eligible for and can use (kid, kscore, krow), whether the chosen one is already one of those
    av = b.call(RM + 'getAvailableCharters', res)
    fb.op('JNull', reg=av, offset=done)
    i, n, ps, mx1, mx2, gsc, gel, chel, gxel = (fb.reg(i32) for _ in range(9))
    id1, kid = _nul(fb, string), _nul(fb, string)
    krow, gkrow = _nul(fb, dyn), _nul(fb, dyn)
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=n, src=b.field(av, 'length'))
    fb.op('Mov', dst=mx1, src=b.const('i32', -1))
    fb.op('Mov', dst=mx2, src=b.const('i32', -1))
    fb.op('Mov', dst=kscore, src=b.const('i32', -1))
    fb.op('Mov', dst=gsc, src=zi)
    fb.op('Mov', dst=gel, src=zi)
    fb.op('Mov', dst=gxel, src=zi)
    fb.op('Mov', dst=chel, src=zi)
    # the charters this faction holds and whether the Speaker is one of them (the order of purchase, see the module doc)
    held, hspk, kspk, xsk, hj = (fb.reg(i32) for _ in range(5))
    for r in (held, hspk, kspk, xsk, hj):
        fb.op('Mov', dst=r, src=zi)
    hl, hd = _uid('cvhl'), _uid('cvhd')
    b.loop_head(hl)
    fb.op('JSGte', a=hj, b=n, offset=hd)
    he = b.call('hl.types.ArrayObj.getDyn', av, hj)
    fb.op('Incr', dst=hj)
    fb.op('JNull', reg=he, offset=hl)
    hid = fb.get(he, 'id')
    fb.op('JNull', reg=hid, offset=hl)
    fb.op('JNotEq', a=b.call(RM + 'getCharterOwner', res, b.cast(hid, 'String')), b=x, offset=hl)
    fb.op('Incr', dst=held)
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('CouncilSpeaker'), b.cast(hid, 'String')), b=zi, offset=hl)
    fb.op('Mov', dst=hspk, src=one)
    fb.op('JAlways', offset=hl)
    fb.label(hd)
    chosen = fb.get(lm, 'data', 'choosenCharter')
    # the chosen charter is one this faction is eligible for but a rival out-votes it: the slot feeds the rival (chlose 1), so
    # it is not "useful as it is" and not a charter to buy (same opposition as the target's, emit_charter_opposition)
    chlose, pj, pco, pus = fb.reg(i32), fb.reg(i32), fb.reg(f64), fb.reg(f64)
    crow = _nul(fb, dyn)
    pre, pred = _uid('cvsp'), _uid('cvsy')
    fb.op('Mov', dst=chlose, src=zi)
    fb.op('Mov', dst=pj, src=zi)
    fb.op('JNull', reg=chosen, offset=pred)
    fb.op('JEq', a=b.call('String.__compare', gk, chosen), b=zi, offset=pred)  # the Governor: pursue / deny
    b.loop_head(pre)
    fb.op('JSGte', a=pj, b=n, offset=pred)
    pe = b.call('hl.types.ArrayObj.getDyn', av, pj)
    fb.op('Incr', dst=pj)
    fb.op('JNull', reg=pe, offset=pre)
    pid = fb.get(pe, 'id')
    fb.op('JNull', reg=pid, offset=pre)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(pid, 'String'), chosen), b=zi, offset=pre)
    fb.op('Mov', dst=crow, src=pe)
    fb.op('JFalse', cond=b.call(RM + 'isEligible', res, x, pe), offset=pred)
    emit_charter_opposition(fb, b, cx, lm, res, x, facs, nf, crow, pco)
    emit_ballot_votes(fb, b, cx, lm, x, pus)
    fb.op('Add', dst=pco, a=pco, b=b.const('f64', CN_TIE_VOTES + 1))
    fb.op('JSGte', a=pus, b=pco, offset=pred)
    ch_lset = _uid('cvcl')
    fb.op('JSLt', a=stock, b=b.const('f64', CN_SURP_OVF_INF), offset=ch_lset)
    fb.op('Mul', dst=cv, a=pco, b=b.const('f64', CN_SURP_OVF_SHARE))
    fb.op('JSGte', a=pus, b=cv, offset=pred)
    fb.label(ch_lset)
    fb.op('Mov', dst=chlose, src=one)
    fb.label(pred)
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
    fb.op('Incr', dst=ne)  # a charter this faction passes the engine's eligibility test for
    fb.op('JNull', reg=chosen, offset=nxt)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(eid, 'String'), chosen), b=zi, offset=nxt)
    # a chosen CouncilJudge is no charter of use (never bought, line below): it must not make the slot "useful as it is" and
    # block every other buy (140258 c10: Atreides idled at its cap 420 s while the slot went to a random Judge)
    fb.op('JEq', a=b.call('String.__compare', fb.string('CouncilJudge'), eid), b=zi, offset=nxt)
    fb.op('Mov', dst=chel, src=one)  # the chosen charter is one this faction is eligible for
    fb.label(nxt)
    nk = _uid('cvsj')
    fb.op('JEq', a=chlose, b=zi, offset=nk)
    fb.op('JEq', a=b.call('String.__compare', b.cast(eid, 'String'), chosen), b=zi, offset=loop)  # the rival's slot is not ours to buy
    fb.label(nk)
    fb.op('JEq', a=b.call('String.__compare', fb.string('CouncilJudge'), eid), b=zi, offset=loop)  # no use for Landsraad soldiers
    fb.op('JEq', a=b.call(RM + 'getCharterOwner', res, b.cast(eid, 'String')), b=x, offset=loop)  # it already holds it
    # the order: the Speaker first (its reroll guards LossOfRights for every charter bought after it); any other charter is an
    # EXTRA one when we already hold a charter, and it is bought only with the Speaker held (module doc)
    spk, kok, ktake = _uid('cvsk0'), _uid('cvsk1'), _uid('cvsk2')
    fb.op('JEq', a=b.call('String.__compare', fb.string('CouncilSpeaker'), eid), b=zi, offset=spk)
    fb.op('JNotEq', a=kspk, b=zi, offset=loop)  # the Speaker is already the pick
    fb.op('JEq', a=held, b=zi, offset=kok)  # the first charter: any
    fb.op('JNotEq', a=hspk, b=zi, offset=kok)
    fb.op('Mov', dst=xsk, src=one)  # an extra charter with no Speaker held: left (LossOfRights would revoke every one)
    fb.op('JAlways', offset=loop)
    fb.label(kok)
    fb.op('JSLte', a=ps, b=kscore, offset=loop)
    fb.op('JAlways', offset=ktake)
    fb.label(spk)
    fb.op('Mov', dst=kspk, src=one)
    fb.label(ktake)
    fb.op('Mov', dst=kscore, src=ps)
    fb.op('Mov', dst=kid, src=b.cast(eid, 'String'))
    fb.op('Mov', dst=krow, src=e)
    fb.op('JAlways', offset=loop)
    fb.label(isgov)
    fb.op('Mov', dst=gel, src=one)
    fb.op('Mov', dst=gsc, src=ps)
    # the Governor charter is one this faction can bid for itself (the surplus pays its investment, `emit_surplus_invest` doc)
    fb.op('JFalse', cond=b.call(RM + 'isEligible', res, x, e), offset=loop)
    fb.op('JEq', a=b.call(RM + 'getCharterOwner', res, b.cast(eid, 'String')), b=x, offset=loop)  # it holds it: `hold`
    fb.op('Mov', dst=gxel, src=one)
    fb.op('Mov', dst=gkrow, src=e)
    fb.op('JAlways', offset=loop)
    fb.label(aft)
    mark(5, 'elig')  # no charter this faction passes `isEligible` for (Standing, XP, water, agents) and can use
    xok = _uid('cvsx0')
    fb.op('JEq', a=xsk, b=zi, offset=xok)
    mark(13, 'expo')  # one it passes for was left: an extra charter with no Speaker held
    fb.label(xok)
    # eligible for the Governor's own charter: it is the bid, the one the user's rule is about (the investment before the
    # council); the slot is not "useful as it is" unless it already is the Governor's
    gnb, gset = _uid('cvsx'), _uid('cvse')
    fb.op('JEq', a=gxel, b=zi, offset=gnb)
    mark(7, 'chosen')
    fb.op('JNull', reg=chosen, offset=gset)
    fb.op('JNotEq', a=b.call('String.__compare', gk, chosen), b=zi, offset=gset)
    fb.op('JAlways', offset=done)  # the Governor charter is already the next council's
    fb.label(gset)
    fb.op('Mov', dst=kid, src=gk)
    fb.op('Mov', dst=kscore, src=gsc)
    fb.op('Mov', dst=krow, src=gkrow)
    fb.op('JAlways', offset=chok)
    fb.label(gnb)
    fb.op('JNull', reg=kid, offset=done)  # nothing this faction can use
    mark(6, 'gov')
    # the Governor race belongs to pursue / deny; a charter the faction is eligible for is already the next one's
    fb.op('JEq', a=gel, b=zi, offset=govok)
    fb.op('JSLt', a=gsc, b=b.const('i32', CN_CHARTER_MIN), offset=govok)
    fb.op('JAlways', offset=done)
    fb.label(govok)
    mark(7, 'chosen')
    fb.op('JNull', reg=chosen, offset=chok)
    fb.op('JEq', a=chel, b=zi, offset=chok)
    fb.op('JEq', a=chlose, b=zi, offset=done)  # ours and ours to win: the slot is useful as it is
    fb.label(chok)
    # ---- the target: the best OTHER eligible charter's score + 1, at least the minimum
    oth, inc = (fb.reg(i32) for _ in range(2))
    mark(8, 'top')
    fb.op('Mov', dst=oth, src=mx1)
    fb.op('JNotEq', a=b.call('String.__compare', kid, id1), b=zi, offset=othok)
    fb.op('Mov', dst=oth, src=mx2)
    fb.label(othok)
    fb.op('Add', dst=tgt, a=oth, b=one)
    tmin = _uid('cvst')
    fb.op('JSGte', a=tgt, b=b.const('i32', CN_CHARTER_MIN), offset=tmin)
    fb.op('Mov', dst=tgt, src=b.const('i32', CN_CHARTER_MIN))
    fb.label(tmin)
    # the lead: the score the other seats can still add before the lock (`emit_charter_reach`) on top of the best other score + 1,
    # so the duel of a rival's click a pass is over at the first purchase (125938: Governor 61 v Judge 51 at g7215, Judge 196 at
    # g7486, one click a pass at +1 while 640 Influence idled at the cap); only the stock above the floor pays it (the click loop
    # stops there)
    rch = fb.reg(f64)
    emit_charter_reach(fb, b, cx, x, lm, facs, nf, rch)
    tgl, need, lneed = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    fb.op('Add', dst=tgl, a=tgt, b=b.to_int(rch))
    fb.op('Sub', dst=lneed, a=tgl, b=kscore)  # the clicks the loop below makes: to the target AND its lead
    fb.op('JSLte', a=lneed, b=zi, offset=done)  # already the highest, the lead included
    fb.op('Sub', dst=need, a=tgt, b=kscore)  # the clicks the affordability test judges: the base target's (the lead is paid as far as the stock above the floor goes)
    nneed = _uid('cvsn0')
    fb.op('JSGt', a=need, b=zi, offset=nneed)
    fb.op('Mov', dst=need, src=zi)
    fb.label(nneed)
    mark(9, 'inc')
    fb.op('Mov', dst=inc, src=b.call(LM + 'getInvestmentIncrement', lm, x))
    fb.op('JSLte', a=inc, b=zi, offset=done)
    mark(10, 'cost')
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
    # what the rival test charges: the clicks to the target AND its lead (the loop makes them, 140258: 22 clicks / 210 Influence
    # for a base cost of 10), as far as the stock above the floor pays
    fb.op('ToSFloat', dst=fn, src=lneed)
    fb.op('Add', dst=fn, a=fn, b=fi)
    fb.op('Sub', dst=fn, a=fn, b=b.const('f64', 1))
    fb.op('SDiv', dst=fn, a=fn, b=fi)
    fb.op('ToSFloat', dst=cost, src=b.to_int(fn))
    fb.op('Mul', dst=cost, a=cost, b=b.const('f64', CN_INV_COST))
    paid = _uid('cvsl0')
    fb.op('JSLte', a=cost, b=sp, offset=paid)
    fb.op('Mov', dst=cost, src=sp)
    fb.label(paid)
    # ---- the rivals: nobody may out-vote us (the leader included: it must not be fed), judged at the BALLOT (our usable votes
    # and theirs after the income to the council, each at its cap), not at this click: see emit_charter_opposition
    mark(11, 'rival')
    emit_charter_opposition(fb, b, cx, lm, res, x, facs, nf, krow, orv)
    emit_ballot_votes(fb, b, cx, lm, x, us)
    fb.op('Sub', dst=us, a=us, b=cost)
    fb.op('Add', dst=orv, a=orv, b=b.const('f64', CN_TIE_VOTES + 1))
    # When sitting on high surplus Influence (`stock >= CN_SURP_OVF_INF`, 260+) on a non-Governor charter (`kid != gk`),
    # `orv` is the rival's theoretical 100%-of-cap ceiling (rarely spent on one non-Gov charter); allow spending surplus
    # above `fl` whenever our post-click ballot votes remain competitive (`us >= orv * CN_SURP_OVF_SHARE`, Match #53).
    rv_ok = _uid('cvro')
    fb.op('JSGte', a=us, b=orv, offset=rv_ok)
    fb.op('JSLt', a=stock, b=b.const('f64', CN_SURP_OVF_INF), offset=done)
    fb.op('JEq', a=b.call('String.__compare', gk, kid), b=zi, offset=done)
    fb.op('Mul', dst=cv, a=orv, b=b.const('f64', CN_SURP_OVF_SHARE))
    fb.op('JSLt', a=us, b=cv, offset=done)
    fb.label(rv_ok)
    # ---- the plan is live (the target is set, the surplus pays its clicks and the contest is not lost): posted for rules/mainrank.py
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, CN_PLAN), fb.dyn(x), fb.dyn(b.field(st, 'time')))
    # ---- the clicks, in one pass (the yield falls a day's worth with every pass): stop at the target and its lead, when the
    # engine refuses, when nothing was paid or when the stock would fall under the floor
    mark(12, 'refused')  # cleared by the first click's row
    fb.op('Mov', dst=tgt, src=tgl)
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
    mark(0, 'none')
    fb.op('JSGte', a=inf1, b=inf0, offset=done)  # nothing was paid: the engine refused
    fb.op('JAlways', offset=clk)
    fb.label(done)
    # ---- why nothing was bought: one `cnact` row per faction, council and stage (Built 48 logged nothing: no row said whether
    # the stock, a plan, Standing, the slot, the price or the rivals stopped it)
    fin, newk, old = _uid('cvsz'), _uid('cvsw'), fb.reg(i32)
    fb.op('JEq', a=lg, b=zi, offset=fin)
    fb.op('Mov', dst=cnum, src=b.call(LM + 'get_currentCouncilNumber', lm))
    key = fb.reg(i32)
    fb.op('Mul', dst=key, a=cnum, b=b.const('i32', 32))
    fb.op('Add', dst=key, a=key, b=lg)
    skm = _global_map(fb, b, cx, 'cnsk')
    pv = b.call('haxe.ds.ObjectMap.get', skm, fb.dyn(x))
    fb.op('JNull', reg=pv, offset=newk)
    fb.op('SafeCast', dst=old, src=pv)
    fb.op('JEq', a=old, b=key, offset=fin)
    fb.label(newk)
    b.call('haxe.ds.ObjectMap.set', skm, fb.dyn(x), fb.dyn(key))
    fb.op('Mov', dst=sd, src=b.call('ent.Faction.getResource', x, b.const('i32', CN_RES_STANDING)))
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(x, 'kind')), ('act', 'nosurp'), ('why', why), ('n', cnum), ('inf', stock), ('flr', fl), ('sp', sp),
             ('sd', sd), ('ic', icm), ('ne', ne), ('ks', kscore), ('tg', tgt), ('cost', cost), ('orv', orv), ('us', us), ('obj', obj)])
    fb.label(fin)


def emit_ballot_votes(fb, b, cx, lm, y, dst):
    """f64 register `dst` = the usable votes (`getFactionSpendableVotes`) faction `y` will have at the council's ballot: today's
    plus the Influence its income refills until then (`infplan.emit_council_income`), at most up to its Influence cap
    (`getMaxResStock`; no cap read: the whole income). The click and the ballot are up to a council apart (140258: Smugglers
    judged Atreides at 307 / 215 votes, dipped by its own spending, and lost the ballot 485 v 31). The income is the net rate
    now; what `y` spends on the way (charters, pacts, other ballots) is not known."""
    f64 = cx.t('f64')
    zero = b.const('f64', 0)
    inc, room, cv = (fb.reg(f64) for _ in range(3))
    addi, ok = _uid('cvbi'), _uid('cvbk')
    fb.op('ToSFloat', dst=dst, src=b.call(LM + 'getFactionSpendableVotes', lm, y, _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)))
    emit_council_income(fb, b, cx, y, lm, inc)
    fb.op('JSLte', a=inc, b=zero, offset=ok)
    mxi = b.call('ent.Faction.getMaxResStock', y, fb.string('Influence'))
    fb.op('JNull', reg=mxi, offset=addi)
    fb.op('SafeCast', dst=cv, src=mxi)
    fb.op('Sub', dst=room, a=cv, b=b.call('ent.Faction.getResource', y, b.const('i32', RES_INFLUENCE)))
    fb.op('JSLte', a=room, b=zero, offset=ok)
    fb.op('JSLte', a=inc, b=room, offset=addi)
    fb.op('Mov', dst=inc, src=room)
    fb.label(addi)
    fb.op('Add', dst=dst, a=dst, b=inc)
    fb.label(ok)


def emit_charter_opposition(fb, b, cx, lm, res, x, facs, nf, krow, dst):
    """f64 register `dst` = the usable votes at the ballot (`emit_ballot_votes`) a ballot of faction `x` on the charter row
    `krow` must beat. With a rival eligible for the charter: the best of them (the leader included), and no No (two candidates
    offer none). With NO rival eligible, `x` is the sole candidate and the engine offers `RCSupport(false)`: every ineligible
    AI backs it at interest 3 (`Politics.getInterestLevel`, REVERSING "No bloc on a sole candidate"), so `dst` = the No bloc
    estimate: the sum of the ineligible factions' ballot votes x CN_NO_SHARE, the engine's own placement
    (`Politics.checkVotingResolutions` keeps only the highest interest tier of the agenda, one choice per resolution, and
    `placeVotes` spreads the WHOLE spendable bank over the kept choices by coefficient: base[interest] + random; the AI
    vote rate is not read there). With the No the only interest-3 choice and the council's other two resolutions at the
    default interest 1 it takes 3.5 / 4.5 of the bank; a LossOfRights Yes (interest 3 or 4) takes half or all of it, an
    interest-2 pick a little. The agenda is not built when we buy (`CouncilOpening`), so the price is the no-LossOfRights
    read. Refines de8827a (Built (152): a third, CN_AGENDA_SLOTS, fitted FINAL No tallies, which our own `lost` drop and a
    LossOfRights on the agenda had already cut: 140258 c11 placed 250 + 220 + 250 = 720 against our 691 and fell to 166 only
    when we dropped; c563968 42 / 103 / 6 against 289 / 326 / 315). Counting the whole ceiling (bb600b8, undone by
    26502f2) blocked every purchase, not counting it at all (26502f2, 479224c) bought a Speaker slot that the ballot then
    lost. Not counted: a rival's allies, a human's choices, the minor houses'
    votes (up to the tie-breaker margin the caller adds)."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    ut, bank = fb.reg(f64), fb.reg(f64)
    oi, nel = fb.reg(i32), fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    rl, rd, el, no = (_uid(p) for p in ('cvor', 'cvod', 'cvoe', 'cvon'))
    fb.op('Mov', dst=dst, src=zero)
    fb.op('Mov', dst=bank, src=zero)
    fb.op('Mov', dst=oi, src=zi)
    fb.op('Mov', dst=nel, src=zi)
    b.loop_head(rl)
    fb.op('JSGte', a=oi, b=nf, offset=rd)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, oi), 'ent.Faction'))
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=y, offset=rl)
    fb.op('JEq', a=y, b=x, offset=rl)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=rl)  # eliminated: casts nothing
    emit_ballot_votes(fb, b, cx, lm, y, ut)
    fb.op('JTrue', cond=b.call(RM + 'isEligible', res, y, krow), offset=el)
    fb.op('Add', dst=bank, a=bank, b=ut)  # ineligible: its bank is the No bloc's ceiling
    fb.op('JAlways', offset=rl)
    fb.label(el)
    fb.op('Incr', dst=nel)
    fb.op('JSLte', a=ut, b=dst, offset=rl)
    fb.op('Mov', dst=dst, src=ut)
    fb.op('JAlways', offset=rl)
    fb.label(rd)
    fb.op('JNotEq', a=nel, b=zi, offset=no)  # a rival candidate: no No on the ballot
    fb.op('Mul', dst=dst, a=bank, b=b.const('f64', CN_NO_SHARE))
    fb.label(no)


def emit_skip_own_charter(fb, b, cx, r, fac, gk, skip):
    """Jump to `skip` when resolution register `r` is a charter other than the Governor's (String register `gk`) on which
    faction `fac`'s ballot backs `fac` itself (a candidacy it paid its charter investment for: `surp`, rules/councilinv.py).
    The war-chest trim of `build_council_vote` must not shed it: the margin-sized `cut` / `topup` and the `lost` drop judge
    that ballot, a trimmed one loses the charter and wastes both payments (investment and votes)."""
    zi = b.const('i32', 0)
    no = _uid('cvkn')
    kind = b.cast(fb.get(r, 'kind'), 'String')
    fb.op('JFalse', cond=b.call('$HResolutions.isCharter', kind), offset=no)
    fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(gk)), b=zi, offset=no)
    det = b.call(CR + 'getPlayerVoteDetails', r, fac)
    fb.op('JNull', reg=det, offset=no)
    fb.op('JSLte', a=b.field(det, 'length'), b=zi, offset=no)
    e0 = b.call('hl.types.ArrayObj.getDyn', det, zi)
    fb.op('JNull', reg=e0, offset=no)
    o0 = fb.get(e0, 'voteOption')
    fb.op('JNull', reg=o0, offset=no)
    cf = _nul(fb, cx.t('ent.Faction'))
    _choice_faction(fb, b, cx, b.cast(o0, 'EResolutionChoice'), cf)
    fb.op('JEq', a=cf, b=fac, offset=skip)
    fb.label(no)


def _emit_dilute_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr=None):
    """Vote `CHOAMDilution` Yes live at `cv_cap` whenever `CHOAMDilution` is actually on the current council agenda,
    `tr != r` (not already voted via `obj == 'dilute'`), our route is not CHOAM, our share < CN_DIL_OWN, and either a
    CHOAM-route target in `V_TGT` (`deny`/`intervene`/`disrupt`) or a living rival holds >= CN_DIL_RIVAL shares > ours.
    Respects pledges, `BREAK_RESERVE`, and active `WAR_RESERVE`. Row `cnact` act `dilute`."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    zi, one, zf = b.const('i32', 0), b.const('i32', 1), b.const('f64', 0)
    end = _uid('cde')
    g = fb.try_()
    vanilla_gate(fb, b, fac, end)
    r = fb.reg(crt)
    j = fb.reg(i32)
    lp, fnd = _uid('cdl'), _uid('cdf')
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=np_, offset=end)
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset=lp)
    fb.op('JEq', a=b.call('String.__compare', b.cast(fb.get(r, 'kind'), 'String'),
                          fb.dyn(fb.string('CHOAMDilution'))), b=zi, offset=fnd)
    fb.op('JAlways', offset=lp)
    fb.label(fnd)
    if tr is not None:
        fb.op('JEq', a=r, b=tr, offset=end)
    emit_pledge_skip(fb, b, cx, fac, lm, r, end)
    # Eligibility: own route != 'choam', own share < CN_DIL_MAX_OWN (20%), not CHOAM leader (a living rival
    # holds strictly more shares than us), and either a living rival >= CN_DIL_RIVAL (18%) > ours OR (own < 15%
    # and a CHOAM-route target in `V_TGT` (`deny`/`intervene`/`disrupt`) holds > ours).
    bkrt = _global_map(fb, b, cx, bks.ROUTE_NAME)
    rv_own = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(fac))
    rt_ok = _uid('cdrt')
    fb.op('JNull', reg=rv_own, offset=rt_ok)
    fb.op('JEq', a=b.call('String.__compare', b.cast(rv_own, 'String'), fb.dyn(fb.string('choam'))), b=zi, offset=end)
    fb.label(rt_ok)
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=end)
    osh = fb.reg(f64)
    fb.op('Mov', dst=osh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, fac))
    fb.op('JSGte', a=osh, b=_ratio(fb, b, CN_DIL_MAX_OWN), offset=end)
    facs, nf = _faction_list(fb, b, st, end)
    di = fb.reg(i32)
    dy = fb.reg(cx.t('ent.Faction'))
    rsh, max_rsh = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=max_rsh, src=zf)
    fb.op('Mov', dst=di, src=zi)
    slp, sdn = _uid('cdsl'), _uid('cdsd')
    b.loop_head(slp)
    fb.op('JSGte', a=di, b=nf, offset=sdn)
    fb.op('Mov', dst=dy, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, di), 'ent.Faction'))
    fb.op('Incr', dst=di)
    fb.op('JNull', reg=dy, offset=slp)
    fb.op('JEq', a=dy, b=fac, offset=slp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', dy), offset=slp)
    fb.op('Mov', dst=rsh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, dy))
    fb.op('JSLte', a=rsh, b=max_rsh, offset=slp)
    fb.op('Mov', dst=max_rsh, src=rsh)
    fb.op('JAlways', offset=slp)
    fb.label(sdn)
    fb.op('JSLte', a=max_rsh, b=osh, offset=end)  # never push CHOAMDilution Yes when we are the CHOAM leader
    qual = _uid('cdq')
    fb.op('JSGte', a=max_rsh, b=_ratio(fb, b, CN_DIL_RIVAL), offset=qual)
    fb.op('JSGte', a=osh, b=_ratio(fb, b, CN_DIL_TGT_OWN), offset=end)
    rsv_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_RESP), fb.dyn(fac))
    tv_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=rsv_v, offset=end)
    fb.op('JNull', reg=tv_v, offset=end)
    rs_s = b.cast(rsv_v, 'String')
    rs_hit = _uid('cdrh')
    for lit in ('deny', 'intervene', 'disrupt'):
        fb.op('JEq', a=b.call('String.__compare', rs_s, fb.dyn(fb.string(lit))), b=zi, offset=rs_hit)
    fb.op('JAlways', offset=end)
    fb.label(rs_hit)
    tg_f = b.cast(tv_v, 'ent.Faction')
    fb.op('JEq', a=tg_f, b=fac, offset=end)
    tgr = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(tg_f))
    fb.op('JNull', reg=tgr, offset=end)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(tgr, 'String'), fb.dyn(fb.string('choam'))), b=zi, offset=end)
    fb.op('JSLte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, tg_f), b=osh, offset=end)
    fb.label(qual)
    yes_ch, no_ch, prev_ch = _nul(fb, ect), _nul(fb, ect), _nul(fb, ect)
    fkd = fb.dyn(b.cast(fb.get(fac, 'kind'), 'String'))
    _pick_choice(fb, b, cx, r, 'yes', fkd, yes_ch)
    fb.op('JNull', reg=yes_ch, offset=end)
    _pick_choice(fb, b, cx, r, 'no', fkd, no_ch)
    ours, opp, prev_mine, mine_yes, cv = (fb.reg(i32) for _ in range(5))
    _open_votes(fb, b, cx, r, facs, nf, yes_ch, ours)
    fb.op('Mov', dst=opp, src=zi)
    nno = _uid('cdnn')
    fb.op('JNull', reg=no_ch, offset=nno)
    _open_votes(fb, b, cx, r, facs, nf, no_ch, opp)
    fb.label(nno)
    fb.op('Mov', dst=prev_mine, src=b.call(CR + 'getPlayerVotes', r, fac))
    fb.op('Mov', dst=mine_yes, src=zi)
    fb.op('Mov', dst=prev_ch, src=yes_ch)
    ckp = _uid('cdcp')
    fb.op('JSLte', a=prev_mine, b=zi, offset=ckp)
    _first_choice(fb, b, r, fac, zi, prev_ch, ckp)
    _same_choice(fb, b, cx, prev_ch, yes_ch, ckp)
    fb.op('Mov', dst=mine_yes, src=prev_mine)
    fb.label(ckp)
    ans, start, fd, opp_min, opp_safe, base = (fb.reg(i32) for _ in range(6))
    _turn_of(fb, b, cx, lm, facs, nf, fac, start, fd)
    _answer(fb, b, cx, lm, facs, nf, fac, r, yes_ch, ans, start, fd)
    fb.op('Add', dst=opp_min, a=opp, b=ans)
    fb.op('Add', dst=opp_safe, a=opp_min, b=b.const('i32', CN_TIE_VOTES))
    fb.op('JSGt', a=ours, b=opp_safe, offset=end)
    fb.op('Sub', dst=base, a=ours, b=mine_yes)
    want_s, want_m, want_o, want, free, avail = (fb.reg(i32) for _ in range(6))
    fb.op('Mov', dst=free, src=b.call(CR + 'getFreeVotes', r, fac))
    q, stock, rsv, pb, lim_inf = (fb.reg(f64) for _ in range(5))

    def _dstep(opp_r, dst_r):
        fb.op('Sub', dst=cv, a=opp_r, b=base)
        fb.op('Incr', dst=cv)
        fb.op('Mov', dst=dst_r, src=free)
        nz = _uid('cdsz')
        fb.op('JSLte', a=cv, b=zi, offset=nz)
        fb.op('ToSFloat', dst=q, src=cv)
        fb.op('Add', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP - 1))
        fb.op('SDiv', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP))
        fb.op('Mul', dst=cv, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
        fb.op('JSLte', a=cv, b=free, offset=nz)
        fb.op('Mov', dst=dst_r, src=cv)
        fb.label(nz)

    _dstep(opp_safe, want_s)
    fb.op('JSLte', a=want_s, b=mine_yes, offset=end)
    _dstep(opp_min, want_m)
    _dstep(opp, want_o)
    fb.op('Mov', dst=rsv, src=zf)
    nbk, nwr, cwr = _uid('cdbk'), _uid('cdwr'), _uid('cdcw')
    _map_val(fb, b, cx, _global_map(fb, b, cx, BREAK_RESERVE), fac, nbk, dst=q)
    fb.op('JSLte', a=q, b=rsv, offset=nbk)
    fb.op('Mov', dst=rsv, src=q)
    fb.label(nbk)
    _map_val(fb, b, cx, _global_map(fb, b, cx, WAR_RESERVE), fac, nwr, dst=q)
    bks.plan_level_below(fb, b, cx, fac, 1, cwr)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac)), offset=cwr)
    fb.op('JSLte', a=q, b=rsv, offset=nwr)
    fb.op('Mov', dst=rsv, src=q)
    fb.label(cwr)
    fb.label(nwr)
    nl3 = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    fb.op('ToSFloat', dst=pb, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('Sub', dst=lim_inf, a=stock, b=rsv)
    lpb = _uid('cdlp')
    fb.op('JSGte', a=lim_inf, b=pb, offset=lpb)
    fb.op('Mov', dst=lim_inf, src=pb)
    fb.label(lpb)
    emit_pledge_cap_clamp(fb, b, cx, fac, lm, lim_inf)
    fb.op('Add', dst=avail, a=prev_mine, b=b.call(LM + 'getFactionVotesLeft', lm, r, fac, nl3))
    # Shed non-charter, non-critical ballots only when needed for CHOAMDilution room AND affordable within lim_inf
    pick_w, sh_go, no_fb = _uid('cdpw'), _uid('cdsg'), _uid('cdfb')
    fb.op('JSLte', a=want_s, b=avail, offset=pick_w)
    r2 = fb.reg(crt)
    c2 = _nul(fb, ect)
    m2, sj, oth, avail_inf, sh_goal, fr2 = (fb.reg(i32) for _ in range(6))
    fb.op('Mov', dst=avail_inf, src=avail)
    fb.op('Sub', dst=q, a=stock, b=lim_inf)
    fb.op('JSLte', a=q, b=zf, offset=no_fb)
    fb.op('Sub', dst=avail_inf, a=avail_inf, b=b.to_int(q))
    fb.label(no_fb)

    def _dscan(do_shed):
        slp2, sdn2 = _uid('cds2'), _uid('cdd2')
        if not do_shed:
            fb.op('Mov', dst=oth, src=zi)
        fb.op('Mov', dst=sj, src=zi)
        b.loop_head(slp2)
        if do_shed:
            fb.op('Add', dst=avail, a=prev_mine, b=b.call(LM + 'getFactionVotesLeft', lm, r, fac, nl3))
            fb.op('JSGte', a=avail, b=sh_goal, offset=sdn2)
        fb.op('JSGte', a=sj, b=np_, offset=sdn2)
        fb.op('Mov', dst=r2, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, sj), 'logic.state.CouncilResolution'))
        fb.op('Incr', dst=sj)
        fb.op('JNull', reg=r2, offset=slp2)
        fb.op('JEq', a=r2, b=r, offset=slp2)
        if tr is not None:
            fb.op('JEq', a=r2, b=tr, offset=slp2)
        emit_pledge_skip(fb, b, cx, fac, lm, r2, slp2)
        kd2 = b.cast(fb.get(r2, 'kind'), 'String')
        fb.op('JTrue', cond=b.call('$HResolutions.isCharter', kd2), offset=slp2)
        for keep_k in ('SaleIncentive', 'LossOfRights', 'WaterRegulation', 'SpacingGuildRessources'):
            fb.op('JEq', a=b.call('String.__compare', kd2, fb.dyn(fb.string(keep_k))), b=zi, offset=slp2)
        fb.op('Mov', dst=m2, src=b.call(CR + 'getPlayerVotes', r2, fac))
        fb.op('Mov', dst=fr2, src=b.call(CR + 'getFreeVotes', r2, fac))
        fb.op('JSLte', a=m2, b=fr2, offset=slp2)
        if do_shed:
            _first_choice(fb, b, r2, fac, zi, c2, slp2)
            fb.op('Sub', dst=cv, a=sh_goal, b=avail)
            fb.op('Add', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP - 1))
            fb.op('SDiv', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
            fb.op('Mul', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
            fb.op('Sub', dst=cv, a=m2, b=cv)
            dfr = _uid('cdfr')
            fb.op('JSGte', a=cv, b=fr2, offset=dfr)
            fb.op('Mov', dst=cv, src=fr2)
            fb.label(dfr)
            fb.op('JSGte', a=cv, b=m2, offset=slp2)
            b.call('logic.ai.Politics.setVotes', 0, r2, c2, cv)
            _log_ev(fb, b, cx, helpers, 'cnact',
                    [('f', fb.get(fac, 'kind')), ('act', 'zero'), ('r', kd2), ('n', m2), ('inf', stock),
                     ('obj', 'dilute'), ('fl', 'dilute'), ('res', one)])
        else:
            fb.op('Sub', dst=cv, a=m2, b=fr2)
            fb.op('Add', dst=oth, a=oth, b=cv)
        fb.op('JAlways', offset=slp2)
        fb.label(sdn2)

    _dscan(False)
    fb.op('JSLte', a=oth, b=zi, offset=pick_w)
    fb.op('Add', dst=cv, a=avail, b=oth)
    fb.op('Add', dst=m2, a=avail_inf, b=oth)
    chk_m, chk_o = _uid('cdcm'), _uid('cdco')
    fb.op('Mov', dst=sh_goal, src=want_s)
    fb.op('JSLt', a=cv, b=want_s, offset=chk_m)
    fb.op('JSGte', a=m2, b=want_s, offset=sh_go)
    fb.label(chk_m)
    fb.op('JSGte', a=avail, b=want_m, offset=pick_w)
    fb.op('JSLte', a=want_m, b=mine_yes, offset=pick_w)
    fb.op('Mov', dst=sh_goal, src=want_m)
    fb.op('JSLt', a=cv, b=want_m, offset=chk_o)
    fb.op('JSGte', a=m2, b=want_m, offset=sh_go)
    fb.label(chk_o)
    fb.op('JSGte', a=avail, b=want_o, offset=pick_w)
    fb.op('JSLte', a=want_o, b=mine_yes, offset=pick_w)
    fb.op('JSLt', a=cv, b=want_o, offset=pick_w)
    fb.op('JSLt', a=m2, b=want_o, offset=pick_w)
    fb.op('Mov', dst=sh_goal, src=want_o)
    fb.label(sh_go)
    _dscan(True)
    fb.label(pick_w)
    # Try want_s -> want_m -> want_o (at least beat open No votes so coalition voters can combine); else rollback
    st_i = fb.reg(i32)
    fb.op('Mov', dst=st_i, src=zi)
    fb.op('Mov', dst=want, src=want_s)
    try_l, ok_l, nxt_l, rb_l = _uid('cdt'), _uid('cdo'), _uid('cdn'), _uid('cdr')
    b.loop_head(try_l)
    fb.op('JSLte', a=want, b=mine_yes, offset=nxt_l)
    fb.op('JSGt', a=want, b=avail, offset=nxt_l)
    b.call('logic.ai.Politics.setVotes', 0, r, yes_ch, want)
    fb.op('Mov', dst=cv, src=b.call(CR + 'getPlayerVotes', r, fac))
    fb.op('JSLt', a=cv, b=want, offset=nxt_l)
    fb.op('ToSFloat', dst=q, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('JSLte', a=q, b=lim_inf, offset=ok_l)
    fb.label(nxt_l)
    fb.op('Incr', dst=st_i)
    fb.op('JNotEq', a=st_i, b=one, offset=nxt_l + '2')
    fb.op('Mov', dst=want, src=want_m)
    fb.op('JAlways', offset=try_l)
    fb.label(nxt_l + '2')
    fb.op('JNotEq', a=st_i, b=b.const('i32', 2), offset=rb_l)
    fb.op('Mov', dst=want, src=want_o)
    fb.op('JAlways', offset=try_l)
    fb.label(rb_l)
    b.call('logic.ai.Politics.setVotes', 0, r, prev_ch, prev_mine)
    fb.op('JAlways', offset=end)
    fb.label(ok_l)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'dilute'), ('r', 'CHOAMDilution'), ('n', mine_yes), ('want', want),
             ('cap', opp), ('ld', opp_safe), ('sd', base), ('lv', avail), ('inf', stock),
             ('inf2', b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp)), ('obj', 'dilute'),
             ('ch', 'yes'), ('res', one)])
    fb.label(end)
    fb.end_try(g)


def emit_choam_neg_contest(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr=None):
    """At `cv_cap`: (1) vote `CHOAMDilution` Yes live when on the agenda and dilution applies (`_emit_dilute_ballot`),
    and (2) actively contest `CHOAMNegotiations` and high-ROI charters/resolutions (`CouncilSpeaker`, `CouncilEye`,
    `WaterSellerUnion`, `TaxNegociations`, `ImperialIntelligence`, `ImperialPropaganda`, `InfrastructureValidations`)
    when we are an eligible candidate and can beat the open opposition within our tactical reserve floor
    (max(BREAK_RESERVE, active WAR_RESERVE, active CN_RESERVE, max(65, 40% stock)) for ROI bonuses, relaxed to
    max(25, 20% stock) for high-ROI charters when WAR_RESERVE == 0 and obj == 'none'). Row `cnact` act `cneg` / `roi`."""
    _emit_dilute_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr)
    f64, i32 = cx.t('f64'), cx.t('i32')
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    zi, one, two, zf = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2), b.const('f64', 0)
    end = _uid('cne')
    g = fb.try_()
    vanilla_gate(fb, b, fac, end)
    facs, nf = _faction_list(fb, b, st, end)
    mb = cx.code.types[ect].definition
    fi = [cn.name.resolve(cx.code) for cn in mb.constructs].index('RCFaction')
    te = fb.reg(mb.constructs[fi].params[0].value)
    nl3 = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    r = fb.reg(crt)
    kd = fb.reg(cx.t('String'))
    act_s = fb.reg(cx.t('String'))
    j, tier, sj = (fb.reg(i32) for _ in range(3))
    my_ch, prev_ch, c, c2 = (_nul(fb, ect) for _ in range(4))
    ours, best_v, cv, prev_mine, mine_self, k = (fb.reg(i32) for _ in range(6))
    ans, start, fd, opp_min, opp_safe, base = (fb.reg(i32) for _ in range(6))
    want_s, want_m, want, free, avail = (fb.reg(i32) for _ in range(5))
    m2, o2, b2, sk, has_wr, oth, avail_inf, sh_goal, fr2 = (fb.reg(i32) for _ in range(9))
    q, stock, rsv, pb, lim_inf, max_add, bsh, over = (fb.reg(f64) for _ in range(8))
    best_f = _nul(fb, cx.t('ent.Faction'))
    r2 = fb.reg(crt)
    lp = _uid('cnl')
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=np_, offset=end)
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset=lp)
    if tr is not None:
        fb.op('JEq', a=r, b=tr, offset=lp)
    fb.op('Mov', dst=kd, src=b.cast(fb.get(r, 'kind'), 'String'))
    fb.op('JNull', reg=kd, offset=lp)
    hit_k = _uid('cnhk')
    fb.op('Mov', dst=tier, src=zi)
    fb.op('Mov', dst=act_s, src=fb.string('cneg'))
    fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('CHOAMNegotiations'))), b=zi, offset=hit_k)
    fb.op('Mov', dst=tier, src=one)
    fb.op('Mov', dst=act_s, src=fb.string('roi'))
    for ck in CN_ROI_CHARTERS:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(ck))), b=zi, offset=hit_k)
    fb.op('Mov', dst=tier, src=two)
    for bk in CN_ROI_BONUSES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(bk))), b=zi, offset=hit_k)
    fb.op('JAlways', offset=lp)
    fb.label(hit_k)
    emit_pledge_skip(fb, b, cx, fac, lm, r, lp)
    fb.op('Null', dst=my_ch)
    _pick_choice(fb, b, cx, r, 'self', fb.dyn(b.cast(fb.get(fac, 'kind'), 'String')), my_ch)
    fb.op('JNull', reg=my_ch, offset=lp)
    _open_votes(fb, b, cx, r, facs, nf, my_ch, ours)
    fb.op('Mov', dst=prev_mine, src=b.call(CR + 'getPlayerVotes', r, fac))
    fb.op('Mov', dst=mine_self, src=zi)
    fb.op('Mov', dst=prev_ch, src=my_ch)
    chk_op = _uid('cno')
    fb.op('JSLte', a=prev_mine, b=zi, offset=chk_op)
    _first_choice(fb, b, r, fac, zi, prev_ch, chk_op)
    _same_choice(fb, b, cx, prev_ch, my_ch, chk_op)
    fb.op('Mov', dst=mine_self, src=prev_mine)
    fb.label(chk_op)
    ca = b.cast(fb.get(r, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset=lp)
    fb.op('Null', dst=best_f)
    fb.op('Mov', dst=best_v, src=zi)
    fb.op('Mov', dst=k, src=zi)
    cl, cd, df_c, nf_c = _uid('cncl'), _uid('cncd'), _uid('cndc'), _uid('cnnf')
    b.loop_head(cl)
    fb.op('JSGte', a=k, b=b.field(ca, 'length'), offset=cd)
    fb.op('Mov', dst=c, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, k), 'EResolutionChoice'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset=cl)
    _same_choice(fb, b, cx, c, my_ch, df_c)
    fb.op('JAlways', offset=cl)
    fb.label(df_c)
    _open_votes(fb, b, cx, r, facs, nf, c, cv)
    fb.op('JSLte', a=cv, b=best_v, offset=cl)
    fb.op('Mov', dst=best_v, src=cv)
    fb.op('Null', dst=best_f)
    fb.op('EnumIndex', dst=cv, value=c)
    fb.op('JNotEq', a=cv, b=zi, offset=nf_c)
    fb.op('EnumField', dst=te, value=c, construct=fi, field=0)
    fb.op('Mov', dst=best_f, src=te)
    fb.label(nf_c)
    fb.op('JAlways', offset=cl)
    fb.label(cd)
    fb.op('JSLte', a=best_v, b=zi, offset=lp)  # uncontested: no extra votes needed
    _turn_of(fb, b, cx, lm, facs, nf, fac, start, fd)
    _answer(fb, b, cx, lm, facs, nf, fac, r, my_ch, ans, start, fd)
    fb.op('Add', dst=opp_min, a=best_v, b=ans)
    fb.op('Add', dst=opp_safe, a=opp_min, b=b.const('i32', CN_TIE_VOTES))
    fb.op('JSGt', a=ours, b=opp_safe, offset=lp)  # already winning safely
    fb.op('Sub', dst=base, a=ours, b=mine_self)
    fb.op('Mov', dst=free, src=b.call(CR + 'getFreeVotes', r, fac))

    def _step_up(opp_r, dst_r):
        fb.op('Sub', dst=cv, a=opp_r, b=base)
        fb.op('Incr', dst=cv)
        fb.op('Mov', dst=dst_r, src=free)
        nz = _uid('cnsz')
        fb.op('JSLte', a=cv, b=zi, offset=nz)
        fb.op('ToSFloat', dst=q, src=cv)
        fb.op('Add', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP - 1))
        fb.op('SDiv', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP))
        fb.op('Mul', dst=cv, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
        fb.op('JSLte', a=cv, b=free, offset=nz)
        fb.op('Mov', dst=dst_r, src=cv)
        fb.label(nz)

    _step_up(opp_safe, want_s)
    fb.op('JSLte', a=want_s, b=mine_self, offset=lp)
    _step_up(opp_min, want_m)
    # Influence budget by tier: CHOAMNegotiations scaled by rival CHOAM share; charters dynamically scaled with stock
    # (`max(160, stock - 80)` or `stock - 60` at `stock >= 220`); ROI bonuses 90 (or `stock - 180` at `stock >= 260`).
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    bdone, t1b, t2b = _uid('cnbd'), _uid('cnt1'), _uid('cnt2')
    fb.op('JEq', a=tier, b=one, offset=t1b)
    fb.op('JEq', a=tier, b=two, offset=t2b)
    fb.op('Mov', dst=bsh, src=zf)
    fb.op('Mov', dst=max_add, src=b.const('f64', CN_NEG_ADD_BASE))
    mkt = b.field(st, 'choamMarket')
    nmkt = _uid('cnmk')
    fb.op('JNull', reg=mkt, offset=nmkt)
    fb.op('JNull', reg=best_f, offset=nmkt)
    fb.op('Mov', dst=bsh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, best_f))
    fb.label(nmkt)
    rmp, thr = _uid('cnrm'), _uid('cnth')
    fb.op('JSGte', a=bsh, b=_ratio(fb, b, CN_NEG_THREAT_SH), offset=thr)
    fb.op('JSGte', a=bsh, b=_ratio(fb, b, CN_NEG_RAMP_SH), offset=rmp)
    fb.op('JNotEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('dilute'))), b=zi, offset=bdone)
    fb.label(rmp)
    fb.op('Mov', dst=max_add, src=b.const('f64', CN_NEG_ADD_RAMP))
    fb.op('JAlways', offset=bdone)
    fb.label(thr)
    fb.op('Mov', dst=max_add, src=b.const('f64', CN_NEG_ADD_THREAT))
    fb.op('JAlways', offset=bdone)
    fb.label(t1b)
    fb.op('Mov', dst=max_add, src=b.const('f64', CN_CHARTER_ADD_MAX))
    t1_hi, t1_sub, t1_ok = _uid('cnt1h'), _uid('cnt1s'), _uid('cnt1o')
    fb.op('JSGte', a=stock, b=b.const('f64', CN_CHARTER_HI_INF), offset=t1_hi)
    fb.op('Sub', dst=q, a=stock, b=b.const('f64', CN_CHARTER_CAP_KEEP))
    fb.op('JAlways', offset=t1_sub)
    fb.label(t1_hi)
    fb.op('Sub', dst=q, a=stock, b=b.const('f64', CN_CHARTER_HI_KEEP))
    fb.label(t1_sub)
    fb.op('JSLte', a=q, b=max_add, offset=t1_ok)
    fb.op('Mov', dst=max_add, src=q)
    fb.label(t1_ok)
    fb.op('JAlways', offset=bdone)
    fb.label(t2b)
    fb.op('Mov', dst=max_add, src=b.const('f64', CN_ROI_ADD_MAX))
    t2_ok = _uid('cnt2o')
    fb.op('JSLt', a=stock, b=b.const('f64', CN_SURP_OVF_INF), offset=t2_ok)
    fb.op('Sub', dst=q, a=stock, b=b.const('f64', CN_ROI_OVF_KEEP))
    fb.op('JSLte', a=q, b=max_add, offset=t2_ok)
    fb.op('Mov', dst=max_add, src=q)
    fb.label(t2_ok)
    fb.label(bdone)
    # Reserve floor: always honor BREAK_RESERVE, active WAR_RESERVE, and CN_RESERVE; for ROI tiers also keep tactical floor
    fb.op('Mov', dst=rsv, src=zf)
    nbk, nwr, cwr, ncn, nrfl = (_uid(p) for p in ('cnbk', 'cnwr', 'cncw', 'cncn', 'cnrf'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, BREAK_RESERVE), fac, nbk, dst=q)
    fb.op('JSLte', a=q, b=rsv, offset=nbk)
    fb.op('Mov', dst=rsv, src=q)
    fb.label(nbk)
    fb.op('Mov', dst=has_wr, src=zi)
    _map_val(fb, b, cx, _global_map(fb, b, cx, WAR_RESERVE), fac, nwr, dst=q)
    bks.plan_level_below(fb, b, cx, fac, 1, cwr)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac)), offset=cwr)
    fb.op('JSLte', a=q, b=zf, offset=cwr)
    fb.op('Mov', dst=has_wr, src=one)
    fb.op('JSLte', a=q, b=rsv, offset=nwr)
    fb.op('Mov', dst=rsv, src=q)
    fb.label(cwr)
    fb.label(nwr)
    if tr is not None:
        dlsk = _uid('cnds')
        fb.op('JNotEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('dilute'))), b=zi, offset=dlsk)
        fb.op('JNull', reg=tr, offset=ncn)
        fb.label(dlsk)
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_RESERVE), fac, ncn, dst=q)
    # When obj == 'none', CN_RESERVE is only a passive watch reserve for a future council: credit one cycle's Influence income
    cn_dc = _uid('cndc')
    fb.op('JNotEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('none'))), b=zi, offset=cn_dc)
    fb.op('Mov', dst=bsh, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_INFLUENCE)))
    fb.op('JSLte', a=bsh, b=zf, offset=cn_dc)
    fb.op('Mul', dst=bsh, a=bsh, b=b.const('f64', CN_CYCLE_DAYS))
    fb.op('Sub', dst=q, a=q, b=bsh)
    fb.label(cn_dc)
    fb.op('JSLte', a=q, b=rsv, offset=ncn)
    fb.op('Mov', dst=rsv, src=q)
    fb.label(ncn)
    fb.op('JEq', a=tier, b=zi, offset=nrfl)
    nrf_std, nrf_rel, nrf_chk = _uid('cnrs'), _uid('cnrr'), _uid('cnrc')
    fb.op('JNotEq', a=tier, b=one, offset=nrf_std)
    fb.op('JNotEq', a=has_wr, b=zi, offset=nrf_std)
    fb.op('JEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('none'))), b=zi, offset=nrf_rel)
    fb.op('JSLt', a=stock, b=b.const('f64', CN_SURP_OVF_INF), offset=nrf_std)
    fb.label(nrf_rel)
    fb.op('Mul', dst=q, a=stock, b=b.const('f64', CN_CHARTER_STOCK_KEEP))
    fb.op('JSGte', a=q, b=b.const('f64', CN_CHARTER_MIN_KEEP), offset=nrf_chk)
    fb.op('Mov', dst=q, src=b.const('f64', CN_CHARTER_MIN_KEEP))
    fb.op('JAlways', offset=nrf_chk)
    fb.label(nrf_std)
    fb.op('Mul', dst=q, a=stock, b=b.const('f64', CN_SURP_STOCK_KEEP))
    fb.op('JSGte', a=q, b=b.const('f64', CN_SURP_MIN_KEEP), offset=nrf_chk)
    fb.op('Mov', dst=q, src=b.const('f64', CN_SURP_MIN_KEEP))
    fb.label(nrf_chk)
    fb.op('JSLte', a=q, b=rsv, offset=nrfl)
    fb.op('Mov', dst=rsv, src=q)
    fb.label(nrfl)
    fb.op('ToSFloat', dst=pb, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('Sub', dst=lim_inf, a=stock, b=rsv)
    lpb, lwc = _uid('cnlp'), _uid('cnlw')
    fb.op('JSGte', a=lim_inf, b=pb, offset=lpb)
    fb.op('Mov', dst=lim_inf, src=pb)  # free standing votes (0 extra Influence) are always allowed
    fb.label(lpb)
    fb.op('Add', dst=q, a=pb, b=max_add)
    fb.op('JSLte', a=lim_inf, b=q, offset=lwc)
    fb.op('Mov', dst=lim_inf, src=q)
    fb.label(lwc)
    emit_pledge_cap_clamp(fb, b, cx, fac, lm, lim_inf)
    fb.op('Add', dst=avail, a=prev_mine, b=b.call(LM + 'getFactionVotesLeft', lm, r, fac, nl3))
    # Shed non-charter, non-critical ballots that are non-leading OR pure surplus (o2 - m2 > b2 + CN_TIE_VOTES)
    # when needed for vote room (`want_s > avail`) or Influence cap (`q > lim_inf`), trimming only the needed excess
    # and never pre-shedding for room when the target cannot fit within `lim_inf` even after shedding
    def _scan_shed(do_shed, mode=None):
        slp, sdn = _uid('cnsl'), _uid('cnsd')
        if not do_shed:
            fb.op('Mov', dst=oth, src=zi)
        fb.op('Mov', dst=sj, src=zi)
        b.loop_head(slp)
        if mode == 'room':
            fb.op('Add', dst=avail, a=prev_mine, b=b.call(LM + 'getFactionVotesLeft', lm, r, fac, nl3))
            fb.op('JSGte', a=avail, b=sh_goal, offset=sdn)
        elif mode == 'inf':
            fb.op('ToSFloat', dst=q, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
            fb.op('JSLte', a=q, b=lim_inf, offset=sdn)
            fb.op('JSLte', a=q, b=zf, offset=sdn)
        fb.op('JSGte', a=sj, b=np_, offset=sdn)
        fb.op('Mov', dst=r2, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, sj), 'logic.state.CouncilResolution'))
        fb.op('Incr', dst=sj)
        fb.op('JNull', reg=r2, offset=slp)
        fb.op('JEq', a=r2, b=r, offset=slp)
        if tr is not None:
            fb.op('JEq', a=r2, b=tr, offset=slp)
        emit_pledge_skip(fb, b, cx, fac, lm, r2, slp)
        kd2 = b.cast(fb.get(r2, 'kind'), 'String')
        fb.op('JTrue', cond=b.call('$HResolutions.isCharter', kd2), offset=slp)
        for keep_k in ('SaleIncentive', 'CHOAMDilution', 'LossOfRights', 'WaterRegulation', 'SpacingGuildRessources'):
            fb.op('JEq', a=b.call('String.__compare', kd2, fb.dyn(fb.string(keep_k))), b=zi, offset=slp)
        fb.op('Mov', dst=m2, src=b.call(CR + 'getPlayerVotes', r2, fac))
        fb.op('Mov', dst=fr2, src=b.call(CR + 'getFreeVotes', r2, fac))
        fb.op('JSLte', a=m2, b=fr2, offset=slp)
        _first_choice(fb, b, r2, fac, zi, c2, slp)
        kl2, kd2l, df2, sh_do, t0_chk = _uid('cnk2'), _uid('cnd2'), _uid('cnf2'), _uid('cnsh'), _uid('cnt0')
        from rules.councilsmart import emit_is_tier0
        emit_is_tier0(fb, b, cx, r2, tr, fac, sh_do, t0_chk)
        fb.label(t0_chk)
        _open_votes(fb, b, cx, r2, facs, nf, c2, o2)
        ca2 = b.cast(fb.get(r2, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=ca2, offset=slp)
        fb.op('Mov', dst=b2, src=zi)
        fb.op('Mov', dst=sk, src=zi)
        b.loop_head(kl2)
        fb.op('JSGte', a=sk, b=b.field(ca2, 'length'), offset=kd2l)
        fb.op('Mov', dst=c, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca2, sk), 'EResolutionChoice'))
        fb.op('Incr', dst=sk)
        fb.op('JNull', reg=c, offset=kl2)
        _same_choice(fb, b, cx, c, c2, df2)
        fb.op('JAlways', offset=kl2)
        fb.label(df2)
        _open_votes(fb, b, cx, r2, facs, nf, c, cv)
        fb.op('JSLte', a=cv, b=b2, offset=kl2)
        fb.op('Mov', dst=b2, src=cv)
        fb.op('JAlways', offset=kl2)
        fb.label(kd2l)
        fb.op('JSLte', a=o2, b=b2, offset=sh_do)  # non-leading: sheddable
        fb.op('Sub', dst=cv, a=o2, b=m2)
        fb.op('Add', dst=b2, a=b2, b=b.const('i32', CN_TIE_VOTES))
        fb.op('JSLte', a=cv, b=b2, offset=slp)    # leading and needs our votes: spare
        fb.label(sh_do)
        if do_shed:
            if mode == 'room':
                fb.op('Sub', dst=cv, a=sh_goal, b=avail)
                fb.op('Add', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP - 1))
                fb.op('SDiv', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
                fb.op('Mul', dst=cv, a=cv, b=b.const('i32', CN_VOTE_STEP))
            else:
                fb.op('Sub', dst=over, a=q, b=lim_inf)
                fb.op('Add', dst=over, a=over, b=b.const('f64', CN_VOTE_STEP - 0.0001))
                fb.op('SDiv', dst=over, a=over, b=b.const('f64', CN_VOTE_STEP))
                fb.op('Mul', dst=cv, a=b.to_int(over), b=b.const('i32', CN_VOTE_STEP))
            fb.op('Sub', dst=cv, a=m2, b=cv)
            sh_fr = _uid('cnfr')
            fb.op('JSGte', a=cv, b=fr2, offset=sh_fr)
            fb.op('Mov', dst=cv, src=fr2)
            fb.label(sh_fr)
            fb.op('JSGte', a=cv, b=m2, offset=slp)
            b.call('logic.ai.Politics.setVotes', 0, r2, c2, cv)
            _log_ev(fb, b, cx, helpers, 'cnact',
                    [('f', fb.get(fac, 'kind')), ('act', 'zero'), ('r', kd2), ('n', m2), ('inf', stock), ('obj', obj),
                     ('fl', act_s), ('res', one)])
        else:
            fb.op('Sub', dst=cv, a=m2, b=fr2)
            fb.op('Add', dst=oth, a=oth, b=cv)
        fb.op('JAlways', offset=slp)
        fb.label(sdn)

    pick_w, sh_rm, no_fb, chk_m = _uid('cnpw'), _uid('cnrm'), _uid('cnfb0'), _uid('cncm')
    fb.op('JSLte', a=want_s, b=avail, offset=pick_w)
    fb.op('Mov', dst=avail_inf, src=avail)
    fb.op('Sub', dst=q, a=stock, b=lim_inf)
    fb.op('JSLte', a=q, b=zf, offset=no_fb)
    fb.op('Sub', dst=avail_inf, a=avail_inf, b=b.to_int(q))
    fb.label(no_fb)
    _scan_shed(False)
    fb.op('JSLte', a=oth, b=zi, offset=pick_w)
    fb.op('Add', dst=cv, a=avail, b=oth)
    fb.op('Add', dst=m2, a=avail_inf, b=oth)
    fb.op('Mov', dst=sh_goal, src=want_s)
    fb.op('JSLt', a=cv, b=want_s, offset=chk_m)
    fb.op('JSGte', a=m2, b=want_s, offset=sh_rm)
    fb.label(chk_m)
    fb.op('JSGte', a=avail, b=want_m, offset=pick_w)  # already cover want_m and shedding cannot reach want_s
    fb.op('JSLte', a=want_m, b=mine_self, offset=pick_w)
    fb.op('JSLt', a=cv, b=want_m, offset=pick_w)      # unaffordable even after shedding: spare other ballots
    fb.op('JSLt', a=m2, b=want_m, offset=pick_w)      # over lim_inf even after shedding: spare other ballots
    fb.op('Mov', dst=sh_goal, src=want_m)
    fb.label(sh_rm)
    _scan_shed(True, 'room')
    fb.label(pick_w)
    try_s, ok_s, rb_s = _uid('cnts'), _uid('cnok'), _uid('cnrb')
    fb.op('Mov', dst=want, src=want_s)
    fb.op('JSLte', a=want_s, b=avail, offset=try_s)
    fb.op('JSLte', a=want_m, b=mine_self, offset=lp)
    fb.op('JSGt', a=want_m, b=avail, offset=lp)
    fb.op('Mov', dst=want, src=want_m)
    b.loop_head(try_s)
    b.call('logic.ai.Politics.setVotes', 0, r, my_ch, want)
    fb.op('Mov', dst=cv, src=b.call(CR + 'getPlayerVotes', r, fac))
    set_ok, fallback = _uid('cnso'), _uid('cnfb')
    fb.op('JSGte', a=cv, b=want, offset=set_ok)
    fb.op('JAlways', offset=fallback)
    fb.label(set_ok)
    fb.op('ToSFloat', dst=q, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('JSLte', a=q, b=lim_inf, offset=ok_s)
    # Over Influence cap: reclaim non-leading / pure-surplus non-charter ballots if they can close the gap
    _scan_shed(False)
    fb.op('JSLte', a=oth, b=zi, offset=fallback)
    fb.op('Sub', dst=over, a=q, b=lim_inf)
    fb.op('ToSFloat', dst=bsh, src=oth)
    fb.op('JSGt', a=over, b=bsh, offset=fallback)
    _scan_shed(True, 'inf')
    fb.op('JSLte', a=q, b=lim_inf, offset=ok_s)
    fb.label(fallback)
    fb.op('JSLte', a=want, b=want_m, offset=rb_s)
    fb.op('JSLte', a=want_m, b=mine_self, offset=rb_s)
    fb.op('JSGt', a=want_m, b=avail, offset=rb_s)
    fb.op('Mov', dst=want, src=want_m)
    fb.op('JAlways', offset=try_s)
    fb.label(rb_s)
    b.call('logic.ai.Politics.setVotes', 0, r, prev_ch, prev_mine)
    fb.op('JAlways', offset=lp)
    fb.label(ok_s)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', act_s), ('r', kd), ('n', mine_self), ('want', want),
             ('cap', best_v), ('ld', opp_safe), ('sd', base), ('lv', avail), ('inf', stock),
             ('inf2', b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp)), ('obj', obj),
             ('ch', fb.get(fac, 'kind')), ('res', one)])
    fb.op('JAlways', offset=lp)
    fb.label(end)
    fb.end_try(g)
