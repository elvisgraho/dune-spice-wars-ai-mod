"""Imperial Propaganda ballot of an Authority-bound faction (split from rules/council.py, the 1,300-line limit; docs/AI-POLICY.md
"Imperial Propaganda ballot"; GENERAL "Authority sources and sinks"; killplan 20261218-091121, Atreides won g3946 at 7-10 Authority a
day).

Data: `ImperialPropaganda` (type 2, nature 2, target 0: a faction vote, 20 days, listed in the first 7 councils: `Game_CouncilsPassed`
below 7) gives its winner trait `Res_ImperialPropaganda`, +30% Authority production (`TRes_Prod_ARatio` 0.3, 600 s). It is the only
resolution that raises Authority (`ImperialAudit` gives Standing; `WaterRegulation` costs 1 Authority per village); no Solari /
Influence / Manpower converts into Authority otherwise. Vanilla's ballot (`yesMeTypes` lists every AI type) spends what its
assessment says and the faction was out-voted at g600 (Atreides 110 votes with Influence 66 against Smugglers 194; the Smugglers got
`aup` x1.3 for g600-1200).

`emit_prop_ballot` (called from `build_council_vote` for a faction with no council objective, in the place of the Diplomatic Congresses
branch when that resolution is not on the agenda): when `annexstamp.auth_bound` holds (a fresh Annex reserve above the Authority stock) and
`ImperialPropaganda` is on the agenda, the faction backs its own candidacy against the best other candidate (the open ballot on it +
what its faction may still cast), through the same sizing as the Diplomatic Congresses ballot (cheapest sufficient vote within the
free votes and the Influence above the reserves; not coverable: nothing is spent, `fl keep`). What it is worth: the extra Authority
`ex` = 0.3 x net Authority per day x 20 days (about 43 at 7.2 a day, the Annex brought forward by 6 days of income); the price, the
rival's reach + 1 votes, may not exceed `ex` x PROP_VOTES_PER_AUTH, else vanilla's ballot stands. Rows: `cnact` act `prop` (`px` the
Authority gained, `pg` the Annex cost gap, `pr` the price in votes, `cap` the most worth paying) then the ballot's `vote` row with obj
`propaganda`. Not here: Diplomatic Congresses, Governor and charter ballots (their own objectives)."""
from rules.common import *  # noqa: F401,F403
RULE_LOG_GROUP = 'councilprop'
from rules.annexstamp import auth_bound
from rules.ballotviews import _faction_list, _open_votes, _null_arg, _pick_choice
from rules.council.terr import emit_terr_ballot  # noqa: F401  (re-exported: build_council_vote calls it next to emit_prop_ballot)
from rules.council.lead import emit_lead_ballot

LM = 'logic.state.LandsraadManager.'
CR = 'logic.state.CouncilResolution.'


def emit_lost_then_lead(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, skip):
    """`cv_trim`'s first `lost` drop (rules/councilsteer.py), then the leader ballot (rules/councillead.py) with the votes the surplus
    `cut` and the drop freed (vanilla places the whole bank first, so earlier it has no room); jumps to `skip` unless `obj` is `none`."""
    from rules.council.steer import emit_lost_drop   # councilsteer reads council: late
    after = _uid('cllt')
    emit_lost_drop(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, after)
    fb.label(after)
    emit_lead_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, skip)


def emit_trim_smart(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, rsv, skip1, skip2, tr, end):
    """Reclaim paid Influence on Tier-0 / low-ROI ballots before `emit_surplus_cut` (`cv_trim`)."""
    from rules.council.smart import emit_tier0_reclaim
    from rules.council.steer import emit_surplus_cut
    emit_tier0_reclaim(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr)
    emit_surplus_cut(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, rsv, skip1, skip2, end)


def emit_cap_smart(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr):
    """Post-guard `cv_cap` pass: deflect self-targeted faction maluses, reclaim remaining Tier-0 paid votes, then
    reallocate unused standing `CouncilVote`s at guaranteed 0 extra Influence."""
    from rules.council.smart import emit_faction_malus_defense, emit_free_vote_reallocate, emit_tier0_reclaim
    emit_faction_malus_defense(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr)
    emit_tier0_reclaim(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr)
    emit_free_vote_reallocate(fb, b, cx, helpers, fac, st, lm, arr, np_, obj)


def emit_prop_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, tr, ch, rvf, rvc, cng, shr, obj):
    """Emitted where `build_council_vote` lands when no Diplomatic Congresses vote is on the agenda (label `cv_pp`): jumps to `cv_trim`
    (vanilla's ballot stands) unless it fills resolution register `tr`, choice `ch`, the rival `rvf` / `rvc` and sets `cng` 1, `shr` 1,
    `obj` `propaganda`, then jumps to `cv_go` (the sized ballot). `arr` / `np_`: the agenda; `lm` the Landsraad manager."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb.label('cv_pp')
    zi, one = b.const('i32', 0), b.const('i32', 1)   # b.const writes where it is called: after the label every path to cv_pp passes
    auth_bound(fb, b, cx, fac, 'cv_trim')
    ex, gap, cap, pf = (fb.reg(f64) for _ in range(4))
    fb.op('Mul', dst=ex, a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)),
          b=b.const('f64', PROP_AUTH_RATIO * PROP_DAYS))   # getCachedResNetProd is per day
    fb.op('JSLte', a=ex, b=b.const('f64', 0), offset='cv_trim')
    fb.op('SafeCast', dst=gap, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acmin'), fb.dyn(fac)))
    fb.op('Sub', dst=gap, a=gap, b=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('Mul', dst=cap, a=ex, b=b.const('f64', PROP_VOTES_PER_AUTH))
    crt = cx.t('logic.state.CouncilResolution')
    r = fb.reg(crt)
    j = fb.reg(i32)
    fb.op('Mov', dst=j, src=zi)
    lp = _uid('ppl')
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=np_, offset='cv_trim')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fb.get(r, 'kind'), 'String'), fb.dyn(fb.string('ImperialPropaganda'))),
          b=zi, offset=lp)
    fb.op('Mov', dst=tr, src=r)
    fb.op('Null', dst=ch)
    _pick_choice(fb, b, cx, tr, 'self', fb.dyn(b.cast(fb.get(fac, 'kind'), 'String')), ch)
    fb.op('JNull', reg=ch, offset='cv_ppx')
    # the rival: the other candidate that can reach the most votes (the open ballot on it + what its faction may still cast)
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    fi = [k.name.resolve(cx.code) for k in mb.constructs].index('RCFaction')
    ca = b.cast(fb.get(tr, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset='cv_ppx')
    facs, nf = _faction_list(fb, b, st, 'cv_ppx')
    n = b.field(ca, 'length')
    e = fb.reg(cx.t('EResolutionChoice'))
    te = fb.reg(mb.constructs[fi].params[0].value)
    ix, i, acc, rr = (fb.reg(i32) for _ in range(4))
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=rr, src=zi)
    lq, nc = _uid('ppc'), _uid('ppn')
    b.loop_head(lq)
    fb.op('JSGte', a=i, b=n, offset=nc)
    fb.op('Mov', dst=e, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, i), 'EResolutionChoice'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lq)
    fb.op('EnumIndex', dst=ix, value=e)
    fb.op('JNotEq', a=ix, b=zi, offset=lq)
    fb.op('EnumField', dst=te, value=e, construct=fi, field=0)
    fb.op('JNull', reg=te, offset=lq)
    fb.op('JEq', a=te, b=fac, offset=lq)   # our own candidacy is not a rival
    _open_votes(fb, b, cx, tr, facs, nf, e, acc)
    skp = _uid('pps')
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, te), offset=skp)
    fb.op('Add', dst=acc, a=acc, b=b.call(LM + 'getFactionVotesLeft', lm, tr, te, _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.label(skp)
    fb.op('JSLte', a=acc, b=rr, offset=lq)
    fb.op('Mov', dst=rr, src=acc)
    fb.op('Mov', dst=rvf, src=te)
    fb.op('Mov', dst=rvc, src=e)
    fb.op('JAlways', offset=lq)
    fb.label(nc)
    fb.op('JNull', reg=rvc, offset='cv_ppx')   # no other candidate: nothing at stake
    fb.op('Add', dst=rr, a=rr, b=one)
    fb.op('ToSFloat', dst=pf, src=rr)
    fb.op('JSGt', a=pf, b=cap, offset='cv_ppx')   # dearer than the Authority is worth: vanilla's ballot stands
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'prop'), ('r', 'ImperialPropaganda'), ('px', ex), ('pg', gap), ('pr', rr),
             ('cap', cap), ('obj', 'propaganda'), ('res', one)])
    # our own vanilla ballot on it is zeroed first (the tally the sizing reads is the others'), as for Diplomatic Congresses
    fb.op('JSLte', a=b.call(CR + 'getPlayerVotes', tr, fac), b=zi, offset='cv_ppz')
    b.call('logic.ai.Politics.setVotes', 0, tr, b.cast(b.call('hl.types.ArrayObj.getDyn', ca, zi), 'EResolutionChoice'), zi)
    fb.label('cv_ppz')
    fb.op('Mov', dst=cng, src=one)
    fb.op('Mov', dst=shr, src=one)
    fb.op('Mov', dst=obj, src=fb.string('propaganda'))
    fb.op('JAlways', offset='cv_go')
    fb.label('cv_ppx')   # nothing to back: the objective's resolution stays unset (vanilla's ballot stands)
    fb.op('Null', dst=tr)
    fb.op('Null', dst=ch)
    fb.op('Null', dst=rvc)
    fb.op('Null', dst=rvf)
    fb.op('JAlways', offset='cv_trim')
