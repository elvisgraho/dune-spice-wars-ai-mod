"""Faction votes against the Hegemony leader, paid from idle Influence (split from rules/council.py, the 1,300-line limit;
docs/AI-POLICY.md "Leader ballot"; docs/strategy/GENERAL.md "Landsraad"; match 144005, d11fa3c).

Data (sheet `resolution`, `trait`, REVERSING "Landsraad council"): a faction vote (`RCFaction` choices) applies its trait to the
winner only (`ResolutionManager.apply(kind, target)`); nature 0 (Malus) hurts that winner (vanilla's own cancel and its
`LandsraadImmunity` pick read it so), nature 2 helps it. Nothing in a resolution, a charter or a resolution action touches the
Spice tax or Spice income (`contract` `ImperialTax` reads only `duty`; the one `Contract_CostReduction` source, trait
`Quest_Landsraad_ReductionTax`, sits on a quest with `props.disabled`), and nothing cuts a faction's Hegemony directly: the
Hegemony gain of the leader is the village capture (+800 a village, paid from Authority) and the tax (+1000). What a ballot can
reach is the Authority, the economy and the base of the leader:
  Malus, the leader as target: `ArchitecturalSurveys` (main base and Missile Batteries take x1.5 damage and have half power:
  the coalition's base kill), `VehicleRegulation` (army power x0.8), `SaleIncentive` (-20 Solari per CHOAM share at the next
  council, no CHOAM bonus), `ControlledMarkets` (CHOAM Solari rate -1).
  Bonus, the leader denied: `ImperialPropaganda` (+30% Authority production, the only Authority source: the Annex price of
  +800 Hegemony), `InfrastructureValidations` (building and village slot cost x0.5), `TaxNegociations` (Solari upkeep x0.5: the
  name is misleading, it is no Spice tax), `CHOAMNegotiations` (+300 Solari per village), `TroopInventories` (pillage gain x2),
  `MilitaryService` (Manpower cost x0.5), `SpacingGuildRessources` (main base +10 armor and regeneration, listed only for a
  faction whose main base is damaged).
Vanilla's ballot is blind to this (`Politics.getInterestLevel`, decompiled 2026-12-18: on a faction vote the only interest above
the default is 2, for our own candidacy when the AI type is in `yesMeTypes` and the resolution is not Malus, and for another
candidate whose `noOtherTypes` holds our type and whose war status is not the default), so the three trailers of 144005 cast
0-20 votes a council on them while their Influence sat at the 200-300 cap and the leader took none of the Malus ones.

`emit_lead_ballot` (called from `councilprop.emit_lost_then_lead`, in `cv_trim` right after the surplus `cut` and the first `lost`
drop): a faction with no council objective runs every agenda resolution of the two lists above that has a candidate to back. Targets
are the racers: the public leader (map `bkl`) and its rival (map `bkrv`, the other racer), never ourselves (a racer aims at the
other one). Malus: it backs the candidacy of the racer with the most Hegemony, against the best other candidate's open votes
(nobody defends the target: a faction's interest in its own candidacy on a Malus vote is the default). Bonus: it backs its OWN
candidacy, against the open votes on either racer's candidacy plus the `getFactionVotesLeft` of each racer that has not
committed (a racer backs itself at interest 2). The ballot is the cheapest sufficient one (opposition + 1 less the votes already on
our choice, rounded up to CN_VOTE_STEP), cast only when the whole margin is within the free votes + the Influence above the idle
line and the votes `getFactionVotesLeft` still takes; otherwise only the free votes (they cost nothing) are set. There is no
worth cap: Influence above the idle line has no other price (the surplus buy, the Standing pact and the charters are all
refused or paid first). The idle line is the larger of `inf_reserve` and CN_SURPLUS_KEEP x cap less the income of a whole council
cycle (CN_CYCLE_DAYS x the net Influence rate): the stock a faction refills before the next council anyway.

Why it runs in `cv_trim` and not first (match 153731, Built (180) ran first and every row said `want` 0): vanilla's `placeVotes`
spends the whole bank over the agenda before our code runs (Atreides g5401: 590 of 592 votes on CouncilEye), and
`getFactionVotesLeft` = spendable votes - every vote placed on any resolution + free votes left, so `lv` was ~0 and the ballot
could not be set. The surplus `cut` (CouncilEye 590 -> 209) and the `lost` drop give those votes back; the leader ballot takes them
after. Our vanilla ballot on that resolution is replaced. Several trailers pool without a message: each reads the votes already
on the open ballot. Row `cnact` act `lead` (`r`, `ch` malus / bonus, `tg` the faction backed, `ld` opposition open votes, `sd` ours,
`rc` reach to come, `gp` margin, `gr` margin in steps, `lv` votes we may still place, `fl` free votes, `lim` what we may pay, `want`
votes set, `res` 1 when they stand, `pool` what the other uncommitted factions on our side can add above their public idle line).
Only public facts. Own trap: a failure here never costs the other ballots.

Refined after match 20261218-164535 (Atreides the public leader from g4220; refines 7662e59 / 031182d, no flip-flop of their targets,
lists or idle line): (1) the target's reach is its whole spendable bank less its votes on the resolution while it has not committed
(`councilden.emit_defence`), on a Malus vote too: 164535 showed the racer defending itself (Atreides placed 100 -> 110 on Fremen, `lead`
rows g5401) and `getFactionVotesLeft` is ~0 after vanilla placed the bank (`lv` 0-2), so 3-5 vote margins (115 v 110 SaleIncentive,
100 v 97 VehicleRegulation) were won against a leader that held 267-284 payable. (2) Several trailers pool: a ballot is cast when the
margin is within what we may pay + what the other uncommitted factions can add above their public idle line
(`councilden.emit_pool_room`), as much as we may pay, never above the margin; otherwise nothing (before: the margin had to fit one
faction's `lim`, so a pool never formed). (3) The Influence our other ballots already pay (`getFactionPlacedInfluence`) is off the
line. (4) Passes over the agenda by stake: the charter denial first, the Malus / Bonus votes that change the match next, the Malus
that costs Solari only (`LEAD_MALUS_CHOAM`: SaleIncentive -20 Solari per share, ControlledMarkets rate -1) last and only against a
target with CHOAM shares, so a -200 Solari Malus cannot take the Influence a charter or a base Malus needed. (5) `LEAD_DENY`: on
CouncilJudge / CouncilEye / WaterSellerUnion the public leader, sole candidate (the engine then offers the No, REVERSING "No bloc"),
not yet Governor-eligible (no `cnfin` entry; the eligible one is the `deny` objective's) gets the No from a faction with no ballot
left there (`lost` dropped it behind the leader's tentative 583 that it cut to 93 afterwards; a ballot `lost` kept stands as it is):
each charter's first election is +20 Standing and 2000 Solari toward the Governor's 450, and the first one is the prerequisite.
Row `ch` `deny`."""
from rules.common import *  # noqa: F401,F403
from rules.ballotviews import _faction_list, _open_votes, _null_arg, _pick_choice, _tally
from rules.wrappers import _nul
from rules.councilden import emit_defence, emit_pool_room
from rules.hegvalue import RES_HEGEMONY

LM = 'logic.state.LandsraadManager.'
CR = 'logic.state.CouncilResolution.'

# faction votes whose trait hurts / helps the winner and moves the leader's Authority, economy or base (module doc; data `resolution`)
LEAD_MALUS = ('ArchitecturalSurveys', 'VehicleRegulation')
# a Malus that costs the target Solari only (-20 per CHOAM share at the next council; CHOAM rate -1): the last pass, after every other
# ballot has had the Influence above the idle line, and only against a target that holds CHOAM shares (164535 c9: SaleIncentive,
# -200 Solari of ~12k idle, took 60 Influence from the Smugglers)
LEAD_MALUS_CHOAM = ('SaleIncentive', 'ControlledMarkets')
# a charter the public leader is a candidate for: deny it via No (when sole candidate), our own candidacy (when eligible),
# or the leading non-racer candidate (when >= 2 candidates exist and we are ineligible); the first pass of the ballot
LEAD_DENY = ('CouncilSpeaker', 'CouncilJudge', 'CouncilEye', 'WaterSellerUnion')
LEAD_BONUS = ('ImperialPropaganda', 'InfrastructureValidations', 'TaxNegociations', 'CHOAMNegotiations', 'TroopInventories',
              'MilitaryService', 'SpacingGuildRessources')
LEAD_IDLE_INF = 200.0      # idle Influence stock threshold to unlock surplus spending on LEAD_DENY / LEAD_BONUS
LEAD_SURPLUS_FLOOR = 100.0 # Influence floor kept when WAR_RESERVE == 0 and stock >= LEAD_IDLE_INF (for LEAD_DENY / LEAD_BONUS)
CN_OVERKILL_MARGIN = 50    # excess standing votes above safe winning `keep` trimmed even when placed Influence == 0


def emit_surplus_clamp(fb, b, cx, lm, fac, r, pnd, mine, keep, dl, nulp, skip_lbl):
    """Clamp a surplus cut (`keep < mine`) in `councilsteer.emit_surplus_cut`: preserve small standing-vote cushions
    when `placedInfluence == 0`, EXCEPT trim overkill standing votes cleanly down to `keep` (which already covers
    `best + pending + tie + margin`) whenever `pnd == 0`, `r` is Tier-0 (e.g. `ControlledMarkets = no`), or
    `mine - keep >= CN_OVERKILL_MARGIN` (freeing standing votes for contested `LEAD_MALUS` / `LEAD_BONUS` ballots)."""
    from rules.councilsmart import emit_is_tier0
    u = _uid('scmp')
    zi = b.const('i32', 0)
    fb.op('JSLte', a=pnd, b=zi, offset=u + 'ok')
    fb.op('Sub', dst=dl, a=mine, b=keep)
    fb.op('JSGte', a=dl, b=b.const('i32', CN_OVERKILL_MARGIN), offset=u + 'ok')
    emit_is_tier0(fb, b, cx, r, None, fac, u + 'ok', u + 'pi')
    fb.label(u + 'pi')
    fb.op('Mov', dst=dl, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('JSLte', a=dl, b=zi, offset=skip_lbl)
    fb.op('Add', dst=dl, a=dl, b=b.const('i32', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=dl, a=dl, b=b.const('i32', CN_VOTE_STEP))
    fb.op('Mul', dst=dl, a=dl, b=b.const('i32', CN_VOTE_STEP))
    fb.op('Sub', dst=dl, a=mine, b=dl)
    fb.op('JSLte', a=dl, b=keep, offset=u + 'ok')
    fb.op('Mov', dst=keep, src=dl)
    fb.label(u + 'ok')
    fb.op('JSGte', a=keep, b=mine, offset=skip_lbl)


def emit_lead_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, skip):
    """Emitted in `build_council_vote` where an objective-less faction's ballots begin: jumps to `skip` unless `obj` is `none`,
    else sets (or leaves) our ballot on each listed faction vote (module doc) and falls through; every failure or nothing at
    stake falls through too, with vanilla's ballot untouched (or, once decided, replaced)."""
    from rules.councilobj import inf_reserve, _ne   # council imports this module's caller: late
    from rules.councilpay import emit_inf_cap
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, one, two = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2)
    npass = b.const('i32', 3)   # passes over the agenda: the charter denial, the real Malus / Bonus votes, the CHOAM Malus ones
    step = b.const('f64', CN_VOTE_STEP)
    _ne(fb, b, obj, 'none', skip)
    done, nxt = _uid('cld'), _uid('clr')
    g = fb.try_()
    lead = fb.reg(cx.t('ent.Faction'))
    rival = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=lead, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(st)), 'ent.Faction'))
    fb.op('Mov', dst=rival, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkrv'), fb.dyn(st)), 'ent.Faction'))
    # the racers: the public leader and its rival (a race: both are the targets); a racer's target is the other one, never itself,
    # an eliminated one is none
    for x in (lead, rival):
        nx, ok = _uid('clt'), _uid('cle')
        fb.op('JNull', reg=x, offset=ok)
        fb.op('JEq', a=x, b=fac, offset=nx)
        fb.op('JNotNull', reg=b.call('ent.Faction.get_mainBase', x), offset=ok)
        fb.label(nx)
        fb.op('Null', dst=x)
        fb.label(ok)
    nl = _uid('cll')
    fb.op('JNotNull', reg=lead, offset=nl)
    fb.op('Mov', dst=lead, src=rival)   # no leader left: the rival is the target
    fb.op('Null', dst=rival)
    fb.label(nl)
    fb.op('JNull', reg=lead, offset=done)   # no racer to aim at
    facs, nf = _faction_list(fb, b, st, done)
    crt = cx.t('logic.state.CouncilResolution')
    tr = fb.reg(crt)
    kd = fb.reg(cx.t('String'))
    isb, isd, ps = (fb.reg(i32) for _ in range(3))
    j = fb.reg(i32)
    fb.op('Mov', dst=j, src=zi)
    fb.op('Mov', dst=ps, src=zi)
    cont = _uid('clq')
    b.loop_head(nxt)
    fb.op('JSLt', a=j, b=np_, offset=cont)
    fb.op('Incr', dst=ps)   # the agenda again for the next pass: what an earlier pass staked is already off the Influence line
    fb.op('Mov', dst=j, src=zi)
    fb.op('JSGte', a=ps, b=npass, offset=done)
    fb.op('JAlways', offset=nxt)
    fb.label(cont)
    fb.op('Mov', dst=tr, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=tr, offset=nxt)
    fb.op('Mov', dst=kd, src=b.cast(fb.get(tr, 'kind'), 'String'))
    body = _uid('clb')
    # which list the kind is in: `isb` 0 Malus (back the leader), 1 Bonus (back us) and a charter denial (`isd` 1: the No); the
    # list's pass number: a kind is judged only in its own pass
    for names, val, dn, pn in ((LEAD_DENY, one, one, zi), (LEAD_MALUS, zi, zi, one), (LEAD_BONUS, one, zi, one),
                               (LEAD_MALUS_CHOAM, zi, zi, two)):
        for name in names:
            nm = _uid('cln')
            fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(name))), b=zi, offset=nm)
            fb.op('JNotEq', a=ps, b=pn, offset=nxt)
            fb.op('Mov', dst=isb, src=val)
            fb.op('Mov', dst=isd, src=dn)
            fb.op('JAlways', offset=body)
            fb.label(nm)
    fb.op('JAlways', offset=nxt)   # not a leader-ballot resolution
    fb.label(body)
    # the faction we back: the leader on a Malus vote, ourselves on a Bonus vote
    xf = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=xf, src=lead)
    kbn, kmx = _uid('clk'), _uid('clm')
    fb.op('JEq', a=isb, b=zi, offset=kmx)
    fb.op('Mov', dst=xf, src=fac)
    fb.op('JAlways', offset=kbn)
    fb.label(kmx)   # Malus: the racer with the most Hegemony takes it
    fb.op('JNull', reg=rival, offset=kbn)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', lead, b.const('i32', RES_HEGEMONY)),
          b=b.call('ent.Faction.getResource', rival, b.const('i32', RES_HEGEMONY)), offset=kbn)
    fb.op('Mov', dst=xf, src=rival)
    fb.label(kbn)
    # the CHOAM Malus (last pass) costs Solari only: no stake against a target without CHOAM shares
    okc = _uid('clh')
    fb.op('JNotEq', a=ps, b=two, offset=okc)
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=nxt)
    fb.op('JSLte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, xf), b=b.const('f64', 0), offset=nxt)
    fb.label(okc)
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    fi = [k.name.resolve(cx.code) for k in mb.constructs].index('RCFaction')
    ch = _nul(fb, cx.t('EResolutionChoice'))
    dnn, picked = _uid('cld'), _uid('clu')
    fb.op('JEq', a=isd, b=zi, offset=dnn)
    # the charter denial: the leader is a candidate, and we have no paid winning ballot kept there (`lost` keeps winning
    # paid ballots; free-only votes `<= fl` or 0 may still be topped up). Choice priority: No (sole candidate), ourselves
    # (when we are eligible), or the leading non-racer candidate (when >= 2 candidates exist and we are ineligible).
    chl = _nul(fb, cx.t('EResolutionChoice'))
    _pick_choice(fb, b, cx, tr, 'self', fb.dyn(b.cast(fb.get(lead, 'kind'), 'String')), chl)
    fb.op('JNull', reg=chl, offset=nxt)
    fb.op('JSGt', a=b.call(CR + 'getPlayerVotes', tr, fac), b=b.call(CR + 'getFreeVotes', tr, fac), offset=nxt)
    _pick_choice(fb, b, cx, tr, 'no', fb.dyn(b.cast(fb.get(fac, 'kind'), 'String')), ch)
    fb.op('JNotNull', reg=ch, offset=picked)
    _pick_choice(fb, b, cx, tr, 'self', fb.dyn(b.cast(fb.get(fac, 'kind'), 'String')), ch)
    fb.op('JNotNull', reg=ch, offset=picked)
    ca0 = b.cast(fb.get(tr, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca0, offset=picked)
    n0 = b.field(ca0, 'length')
    e0 = fb.reg(cx.t('EResolutionChoice'))
    te0 = fb.reg(mb.constructs[fi].params[0].value)
    ix0, i0, bv0, av0 = (fb.reg(i32) for _ in range(4))
    fb.op('Mov', dst=i0, src=zi)
    fb.op('Mov', dst=bv0, src=b.const('i32', -1))
    dlq = _uid('cldl')
    b.loop_head(dlq)
    fb.op('JSGte', a=i0, b=n0, offset=picked)
    fb.op('Mov', dst=e0, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca0, i0), 'EResolutionChoice'))
    fb.op('Incr', dst=i0)
    fb.op('JNull', reg=e0, offset=dlq)
    fb.op('EnumIndex', dst=ix0, value=e0)
    fb.op('JNotEq', a=ix0, b=b.const('i32', fi), offset=dlq)
    fb.op('EnumField', dst=te0, value=e0, construct=fi, field=0)
    fb.op('JNull', reg=te0, offset=dlq)
    fb.op('JEq', a=te0, b=lead, offset=dlq)
    fb.op('JEq', a=te0, b=rival, offset=dlq)
    _open_votes(fb, b, cx, tr, facs, nf, e0, av0)
    fb.op('JSLte', a=av0, b=bv0, offset=dlq)
    fb.op('Mov', dst=bv0, src=av0)
    fb.op('Mov', dst=ch, src=e0)
    fb.op('Mov', dst=xf, src=te0)
    fb.op('JAlways', offset=dlq)
    fb.label(dnn)
    _pick_choice(fb, b, cx, tr, 'self', fb.dyn(b.cast(fb.get(xf, 'kind'), 'String')), ch)
    fb.label(picked)
    fb.op('JNull', reg=ch, offset=nxt)   # not a candidate (immune, or the faction is not in the vote), or no No offered
    # do NOT zero our existing ballot before knowing whether we will place want > 0 or reclaim paid Influence:
    # exclude our own current ballot on `tr` from `mine` / `theirs` via `_tally` so pooled free standing CouncilVotes
    # preserved by `councilsteer` stay intact whenever `want == 0` and placed Influence is 0
    prev, own_v, sink = (fb.reg(i32) for _ in range(3))
    fb.op('Mov', dst=prev, src=b.call(CR + 'getPlayerVotes', tr, fac))
    pdet = b.call(CR + 'getPlayerVoteDetails', tr, fac)
    nul_c = _nul(fb, cx.t('EResolutionChoice'))
    mine, theirs, reach, acc = (fb.reg(i32) for _ in range(4))
    _open_votes(fb, b, cx, tr, facs, nf, ch, mine)
    fb.op('Mov', dst=own_v, src=zi)
    fb.op('Mov', dst=sink, src=zi)
    _tally(fb, b, cx, pdet, ch, nul_c, own_v, sink)
    fb.op('Sub', dst=mine, a=mine, b=own_v)
    # the opposition: the best other candidate's open votes (Bonus: the leader's alone)
    ca = b.cast(fb.get(tr, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('Mov', dst=theirs, src=zi)
    fb.op('JNull', reg=ca, offset=nxt)
    n = b.field(ca, 'length')
    e = fb.reg(cx.t('EResolutionChoice'))
    te = fb.reg(mb.constructs[fi].params[0].value)
    ix, i = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=i, src=zi)
    lq, nc = _uid('clc'), _uid('cln')
    b.loop_head(lq)
    fb.op('JSGte', a=i, b=n, offset=nc)
    fb.op('Mov', dst=e, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, i), 'EResolutionChoice'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lq)
    fb.op('EnumIndex', dst=ix, value=e)
    fb.op('JNotEq', a=ix, b=zi, offset=lq)
    fb.op('EnumField', dst=te, value=e, construct=fi, field=0)
    fb.op('JNull', reg=te, offset=lq)
    fb.op('JEq', a=te, b=xf, offset=lq)   # the choice we back is not its own opposition
    anyc, anyb = _uid('cla'), _uid('clq')
    fb.op('JEq', a=isb, b=zi, offset=anyc)
    fb.op('JEq', a=te, b=lead, offset=anyb)
    fb.op('JNull', reg=rival, offset=lq)
    fb.op('JNotEq', a=te, b=rival, offset=lq)   # Bonus: only a racer's candidacy is what we answer
    fb.label(anyb)
    fb.label(anyc)
    _open_votes(fb, b, cx, tr, facs, nf, e, acc)
    fb.op('Mov', dst=own_v, src=zi)
    fb.op('Mov', dst=sink, src=zi)
    _tally(fb, b, cx, pdet, e, nul_c, own_v, sink)
    fb.op('Sub', dst=acc, a=acc, b=own_v)
    fb.op('JSLte', a=acc, b=theirs, offset=lq)
    fb.op('Mov', dst=theirs, src=acc)
    fb.op('JAlways', offset=lq)
    fb.label(nc)
    # the leader's votes still to come: it backs its own candidacy on a Bonus vote (nobody defends the target of a Malus one)
    fb.op('Mov', dst=reach, src=zi)
    rzb, rzd = _uid('clz'), _uid('clv')
    fb.op('JNotEq', a=isb, b=zi, offset=rzb)
    emit_defence(fb, b, cx, lm, tr, xf, reach)   # Malus: the target backs another candidate with what it can still pay (module doc)
    fb.op('JAlways', offset=rzd)
    fb.label(rzb)
    emit_defence(fb, b, cx, lm, tr, lead, reach)   # a committed faction is already on the open ballot
    fb.op('JNotEq', a=isd, b=zi, offset=rzd)
    fb.op('JNull', reg=rival, offset=rzd)
    emit_defence(fb, b, cx, lm, tr, rival, reach)
    fb.label(rzd)
    gap, gapr = fb.reg(i32), fb.reg(i32)
    fb.op('Add', dst=gap, a=theirs, b=reach)
    fb.op('Add', dst=gap, a=gap, b=one)
    fb.op('Sub', dst=gap, a=gap, b=mine)
    q = fb.reg(f64)
    fb.op('Mov', dst=gapr, src=zi)
    gz = _uid('clg')
    fb.op('JSLte', a=gap, b=zi, offset=gz)
    fb.op('ToSFloat', dst=q, src=gap)
    fb.op('Add', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=q, a=q, b=step)
    fb.op('Mul', dst=gapr, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
    fb.label(gz)
    # what we may pay: the free votes + the Influence above the idle line (the objective's reserve, or the keep share of the cap
    # less a whole cycle's income)
    lv, fl, lim, want = (fb.reg(i32) for _ in range(4))
    fb.op('Mov', dst=lv, src=b.call(LM + 'getFactionVotesLeft', lm, tr, fac, _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.op('Add', dst=lv, a=lv, b=prev)
    fb.op('Mov', dst=fl, src=b.call(CR + 'getFreeVotes', tr, fac))
    rvq, av, line, net, plf = (fb.reg(f64) for _ in range(5))
    plc, pool, tot, w2 = (fb.reg(i32) for _ in range(4))
    nonf, paid_tr, pi_oth, pool_tr, cut, kv = (fb.reg(i32) for _ in range(6))
    inf_reserve(fb, b, cx, fac, rvq)
    cap = emit_inf_cap(fb, b, cx, fac)
    fb.op('Mov', dst=net, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_INFLUENCE)))   # per game day
    nn = _uid('cly')
    fb.op('JSGte', a=net, b=b.const('f64', 0), offset=nn)
    fb.op('Mov', dst=net, src=b.const('f64', 0))
    fb.label(nn)
    fb.op('Mul', dst=net, a=net, b=b.const('f64', CN_CYCLE_DAYS))
    fb.op('Mul', dst=line, a=cap, b=b.const('f64', CN_SURPLUS_KEEP))
    fb.op('Sub', dst=line, a=line, b=net)
    ln = _uid('cll')
    fb.op('JSGte', a=line, b=rvq, offset=ln)
    fb.op('Mov', dst=line, src=rvq)
    fb.label(ln)
    inf_s, wchk = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=inf_s, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    # Unblock idle Influence (Match #41 Corrino: inf=283..400, WAR_RESERVE==0, nosurp why=expo): when contesting/denying
    # LEAD_DENY or LEAD_BONUS (`isb != 0`) with WAR_RESERVE == 0 and stock >= LEAD_IDLE_INF (200), lower the idle line to
    # max(rvq, LEAD_SURPLUS_FLOOR (100)) so surplus above 100 contests charters instead of sitting capped at 400.
    wsk, sfl_d, sfl_r = _uid('clwr'), _uid('clsf'), _uid('clsr')
    fb.op('JEq', a=isb, b=zi, offset=sfl_d)
    fb.op('JSLt', a=inf_s, b=b.const('f64', LEAD_IDLE_INF), offset=sfl_d)
    fb.op('Mov', dst=wchk, src=b.const('f64', 0))
    _map_val(fb, b, cx, _global_map(fb, b, cx, WAR_RESERVE), fac, wsk, dst=wchk)
    fb.label(wsk)
    fb.op('JSGt', a=wchk, b=b.const('f64', 0), offset=sfl_d)
    fb.op('JSLte', a=line, b=b.const('f64', LEAD_SURPLUS_FLOOR), offset=sfl_d)
    fb.op('Mov', dst=line, src=b.const('f64', LEAD_SURPLUS_FLOOR))
    fb.op('JSGte', a=line, b=rvq, offset=sfl_r)
    fb.op('Mov', dst=line, src=rvq)
    fb.label(sfl_r)
    fb.label(sfl_d)
    fb.op('Sub', dst=av, a=inf_s, b=line)
    # what our other ballots already pay is not above the line any more (exclude the Influence `prev` on `tr` itself
    # pays, and credit any pooled free standing CouncilVotes already on `tr` that replacing `tr` reuses)
    fb.op('Mov', dst=plc, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)))
    nf_z, pt_z = _uid('clnf'), _uid('clpt')
    fb.op('Sub', dst=nonf, a=prev, b=fl)
    fb.op('JSGte', a=nonf, b=zi, offset=nf_z)
    fb.op('Mov', dst=nonf, src=zi)
    fb.label(nf_z)
    fb.op('Mov', dst=paid_tr, src=nonf)
    fb.op('JSLte', a=paid_tr, b=plc, offset=pt_z)
    fb.op('Mov', dst=paid_tr, src=plc)
    fb.label(pt_z)
    fb.op('Sub', dst=pi_oth, a=plc, b=paid_tr)
    fb.op('Sub', dst=pool_tr, a=nonf, b=paid_tr)
    fb.op('ToSFloat', dst=plf, src=pi_oth)
    fb.op('Sub', dst=av, a=av, b=plf)
    az = _uid('cla')
    fb.op('JSGte', a=av, b=b.const('f64', 0), offset=az)
    fb.op('Mov', dst=av, src=b.const('f64', 0))
    fb.label(az)
    fb.op('Add', dst=lim, a=b.to_int(av), b=fl)
    fb.op('Add', dst=lim, a=lim, b=pool_tr)
    # Also credit unused free standing CouncilVotes (`max(0, floor(CN_RES_VOTE) - totalPlacedVotes)`) freed by
    # earlier `t0cut` / `cut` / `lost` trims: 0 Influence cost and disjoint from `pool_tr` (already placed on `tr`).
    un_s = fb.reg(i32)
    fb.op('Sub', dst=un_s, a=b.to_int(b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CN_RES_VOTE))),
          b=b.call(LM + 'getFactionTotalPlacedVotes', lm, fac))
    un_z = _uid('clun')
    fb.op('JSLte', a=un_s, b=zi, offset=un_z)
    fb.op('Add', dst=lim, a=lim, b=un_s)
    fb.label(un_z)
    # the factions on our side that have not committed finish what one ballot cannot cover (module doc of rules/councilden.py): the
    # target and, on a Bonus vote or a denial, the racers are not on it
    e1, e2 = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=e1, src=xf)
    fb.op('Null', dst=e2)
    pk = _uid('clj')
    fb.op('JEq', a=isb, b=zi, offset=pk)
    fb.op('Mov', dst=e1, src=lead)
    fb.op('JNotEq', a=isd, b=zi, offset=pk)
    fb.op('Mov', dst=e2, src=rival)
    fb.label(pk)
    emit_pool_room(fb, b, cx, lm, facs, nf, fac, tr, e1, e2, pool)
    # the free votes only (they cost nothing), unless the whole margin is covered, takeable and within what it is worth
    fb.op('ToSFloat', dst=q, src=fl)
    fb.op('SDiv', dst=q, a=q, b=step)
    fb.op('Mul', dst=want, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
    wz = _uid('clw')
    fb.op('JSLte', a=want, b=lv, offset=wz)
    fb.op('Mov', dst=want, src=zi)
    fb.label(wz)
    keep, wk = _uid('clp'), _uid('clk')
    fb.op('JSLte', a=gapr, b=zi, offset=keep)
    fb.op('Add', dst=tot, a=lim, b=pool)
    fb.op('JSGt', a=gapr, b=tot, offset=keep)   # not covered even with what the others can still add: nothing is spent
    fb.op('Mov', dst=w2, src=lim)   # our share: what we may pay, within what we may still place, never above the margin
    fb.op('JSLte', a=w2, b=lv, offset=wk)
    fb.op('Mov', dst=w2, src=lv)
    fb.label(wk)
    wk2 = _uid('clk')
    fb.op('JSLte', a=w2, b=gapr, offset=wk2)
    fb.op('Mov', dst=w2, src=gapr)
    fb.label(wk2)
    fb.op('ToSFloat', dst=q, src=w2)
    fb.op('SDiv', dst=q, a=q, b=step)
    fb.op('Mul', dst=w2, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
    fb.op('JSLte', a=w2, b=want, offset=keep)
    fb.op('Mov', dst=want, src=w2)
    fb.label(keep)
    sk, do_set, reduce_p, kv_fl, kv_w, kv_z = (_uid(p) for p in ('cls', 'clset', 'clred', 'clkvf', 'clkvw', 'clkvz'))
    # Whenever reducing an existing ballot (`prev > want`, regardless of whether `gapr` was met), preserve pooled free
    # standing CouncilVotes: skip if `plc <= 0` (0 Influence placed), else clamp to `max(0, want, fl, prev - ceil10(plc))`
    # and skip if the clamped value is still `>= prev`.
    fb.op('JSGt', a=prev, b=want, offset=reduce_p)
    fb.op('JSLte', a=want, b=zi, offset=sk)
    fb.label(do_set)
    b.call('logic.ai.Politics.setVotes', 0, tr, ch, want)
    fb.op('JAlways', offset=sk)
    fb.label(reduce_p)
    fb.op('JSLte', a=plc, b=zi, offset=sk)
    fb.op('Add', dst=cut, a=plc, b=b.const('i32', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=cut, a=cut, b=b.const('i32', CN_VOTE_STEP))
    fb.op('Mul', dst=cut, a=cut, b=b.const('i32', CN_VOTE_STEP))
    fb.op('Sub', dst=kv, a=prev, b=cut)
    fb.op('JSGte', a=kv, b=fl, offset=kv_fl)
    fb.op('Mov', dst=kv, src=fl)
    fb.label(kv_fl)
    fb.op('JSGte', a=kv, b=want, offset=kv_w)
    fb.op('Mov', dst=kv, src=want)
    fb.label(kv_w)
    fb.op('JSGte', a=kv, b=zi, offset=kv_z)
    fb.op('Mov', dst=kv, src=zi)
    fb.label(kv_z)
    fb.op('JSGte', a=kv, b=prev, offset=sk)
    fb.op('Mov', dst=want, src=kv)
    fb.op('JAlways', offset=do_set)
    fb.label(sk)
    now, ok = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=now, src=b.call(CR + 'getPlayerVotes', tr, fac))
    fb.op('Mov', dst=ok, src=zi)
    lok = _uid('clo')
    fb.op('JSLt', a=now, b=want, offset=lok)
    fb.op('Mov', dst=ok, src=one)
    fb.label(lok)
    nat = fb.reg(cx.t('String'))
    fb.op('Mov', dst=nat, src=fb.string('malus'))
    lnat = _uid('clx')
    fb.op('JEq', a=isb, b=zi, offset=lnat)
    fb.op('Mov', dst=nat, src=fb.string('bonus'))
    fb.op('JEq', a=isd, b=zi, offset=lnat)
    fb.op('Mov', dst=nat, src=fb.string('deny'))
    fb.label(lnat)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'lead'), ('r', kd), ('ch', nat), ('tg', fb.get(xf, 'kind')), ('ld', theirs), ('sd', mine),
             ('rc', reach), ('gp', gap), ('gr', gapr), ('lv', lv), ('fl', fl), ('lim', lim), ('pool', pool), ('want', want),
             ('obj', 'leader'), ('res', ok)])
    fb.op('JAlways', offset=nxt)
    fb.label(done)
    fb.end_try(g)
