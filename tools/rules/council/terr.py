"""Territory Contest ballot of a faction with no council objective (split from rules/council.py, the 1,300-line limit;
docs/AI-POLICY.md "Territory Contest ballot"; docs/REVERSING.md "Territory Contest"; killplan 20261218-091121 never listed it,
pivot4 `223125` g1800 paid it).

Data: `TerritoryContest` (yes / no, nature 2, 20 days, listed while `Game_CouncilsPassed` is below 2; vanilla `yesMeTypes`
Expansion, `noOtherTypes` Statecraft, `avoidTypes` Economy and Military) gives trait `Res_TerritoryContest`
(`THegemony_BaseGain_Flat` 500) to EVERY faction, whoever voted: at the start of the next council each faction gets 500 Hegemony per
special region it controls (`hadd` src TerritoryContest, v% 150000 for 3 regions, 50000 for 1, 0 for none: pivot4 `223125` g1800).
A special region is a zone of `Faction.zones` whose `Zone.getSpecialHegemonyProduction` (attribute 1319, the `R_*` region traits) is
above 0: the count `Faction.updateResource` makes for the `SpecialRegions` source. The bonus is therefore symmetric in rule and
asymmetric in count: a yes lifts every faction by its own count, a no lifts none. Vanilla's ballot looks at the AI type only.

`emit_terr_ballot` (called from `build_council_vote` first for a faction with no council objective, before the Diplomatic Congresses
and Imperial Propaganda branches; it falls through to them): `diff` = our count less the reference's, the reference being the public
leader (map `bkl`) or, when we are the leader or none is named, the other faction with the most special regions. A faction behind the
reference gains on it with a yes, a faction ahead of it loses ground to the chaser; so diff > 0 backs yes and diff < 0 backs no, worth
|diff| x TERR_HEG x TERR_VOTES_PER_HEG votes at most; diff 0: vanilla's ballot stands. Our vanilla ballot is replaced (a faction
that backs no must not pay for yes). The ballot is the cheapest sufficient one: the opposition's open ballot (every holder, minor
houses included) + what the factions still to commit whose OWN public diff has the other sign may still cast (`getFactionVotesLeft`)
+ 1, less the votes already on our side, rounded up to CN_VOTE_STEP; covered inside the free votes + the Influence above the reserve
`inf_reserve`, the votes `getFactionVotesLeft` still takes and the worth, else only the free votes are cast (nothing is paid).
Row `cnact` act `terr`: `ch` yes / no, `me` / `rf` the region counts of us and the reference, `dg` diff, `ld` the opposition's open
votes, `sd` ours, `rc` the reach still to come, `gp` the margin, `cap` the worth in votes, `lim` what we may pay, `want` the votes
set, `res` 1 when they stand. Only public facts: zone ownership, the open ballot, commit status, the public leader. Own trap: a
failure here never costs the other ballots."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
RULE_LOG_GROUP = 'councilterr'
from rules.ballotviews import _faction_list, _open_votes, _null_arg, _pick_choice
from rules.wrappers import _nul

LM = 'logic.state.LandsraadManager.'
CR = 'logic.state.CouncilResolution.'


def _count(fb, b, cx, x, dst):
    """i32 `dst` = the special regions of faction `x`: its zones with `Zone.getSpecialHegemonyProduction` above 0."""
    zi = b.const('i32', 0)
    done, lp = _uid('tcd'), _uid('tcl')
    fb.op('Mov', dst=dst, src=zi)
    zs = b.cast(fb.get(x, 'zones', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=zs, offset=done)
    n = b.field(zs, 'length')
    i = fb.reg(cx.t('i32'))
    z = fb.reg(cx.t('ent.Zone'))
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=done)
    fb.op('Mov', dst=z, src=b.cast(b.call('hl.types.ArrayObj.getDyn', zs, i), 'ent.Zone'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=z, offset=lp)
    fb.op('JSLte', a=b.call('ent.Zone.getSpecialHegemonyProduction', z), b=b.const('f64', 0), offset=lp)
    fb.op('Incr', dst=dst)
    fb.op('JAlways', offset=lp)
    fb.label(done)


def _score(fb, b, cx, x, lead, facs, nf, cnt, ref, diff):
    """`cnt` = the special regions of faction `x`, `ref` those of its reference (the public leader `lead`, or when `x` is the leader
    or none is named the other living faction with the most), `diff` = cnt - ref (i32 registers)."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    own, have, lp = _uid('tso'), _uid('tsh'), _uid('tsl')
    _count(fb, b, cx, x, cnt)
    fb.op('JNull', reg=lead, offset=own)
    fb.op('JEq', a=lead, b=x, offset=own)
    _count(fb, b, cx, lead, ref)
    fb.op('JAlways', offset=have)
    fb.label(own)
    fb.op('Mov', dst=ref, src=zi)
    y = fb.reg(cx.t('ent.Faction'))
    ny, iy = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=iy, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=iy, b=nf, offset=have)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JNull', reg=y, offset=lp)
    fb.op('JEq', a=y, b=x, offset=lp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=lp)   # eliminated: no region
    _count(fb, b, cx, y, ny)
    fb.op('JSLte', a=ny, b=ref, offset=lp)
    fb.op('Mov', dst=ref, src=ny)
    fb.op('JAlways', offset=lp)
    fb.label(have)
    fb.op('Sub', dst=diff, a=cnt, b=ref)


def emit_terr_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, skip):
    """Emitted in `build_council_vote` where an objective-less faction's ballots begin: jumps to `skip` unless `obj` is `none`, else
    sets or clears our ballot on `TerritoryContest` (module doc) and falls through; every failure or nothing at stake falls
    through too, with vanilla's ballot untouched."""
    from rules.council.obj import _ne, inf_reserve   # council imports this module: late
    from rules.council.pledge import emit_pledge_skip
    from rules.council.steer import _first_choice
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    step = b.const('f64', CN_VOTE_STEP)
    _ne(fb, b, obj, 'none', skip)
    done = _uid('tcz')
    g = fb.try_()
    crt = cx.t('logic.state.CouncilResolution')
    r, tr = fb.reg(crt), fb.reg(crt)
    fb.op('Null', dst=tr)
    j = fb.reg(i32)
    fb.op('Mov', dst=j, src=zi)
    lp = _uid('tcr')
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=np_, offset=done)
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fb.get(r, 'kind'), 'String'), fb.dyn(fb.string('TerritoryContest'))),
          b=zi, offset=lp)
    fb.op('Mov', dst=tr, src=r)
    facs, nf = _faction_list(fb, b, st, done)
    lead = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=lead, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.LEADER), fb.dyn(st)), 'ent.Faction'))
    myc, refc, diff = (fb.reg(i32) for _ in range(3))
    _score(fb, b, cx, fac, lead, facs, nf, myc, refc, diff)
    nz_diff = _uid('tcd0')
    fb.op('JNotEq', a=diff, b=zi, offset=nz_diff)
    # diff == 0: nothing to gain vs reference; reclaim any paid votes (pi -> 0) instead of leaving vanilla's paid ballot
    emit_pledge_skip(fb, b, cx, fac, lm, tr, done)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    pi0, mn0, fr0, cv0, kp0 = (fb.reg(i32) for _ in range(5))
    fb.op('Mov', dst=pi0, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('JSLte', a=pi0, b=zi, offset=done)
    fb.op('Mov', dst=mn0, src=b.call(CR + 'getPlayerVotes', tr, fac))
    fb.op('Mov', dst=fr0, src=b.call(CR + 'getFreeVotes', tr, fac))
    fb.op('JSLte', a=mn0, b=fr0, offset=done)
    mc0 = fb.reg(cx.t('EResolutionChoice'))
    _first_choice(fb, b, tr, fac, zi, mc0, done)
    fb.op('Add', dst=cv0, a=pi0, b=b.const('i32', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=cv0, a=cv0, b=b.const('i32', CN_VOTE_STEP))
    fb.op('Mul', dst=cv0, a=cv0, b=b.const('i32', CN_VOTE_STEP))
    fb.op('Sub', dst=kp0, a=mn0, b=cv0)
    k0f = _uid('tcf0')
    fb.op('JSGte', a=kp0, b=fr0, offset=k0f)
    fb.op('Mov', dst=kp0, src=fr0)
    fb.label(k0f)
    fb.op('JSGte', a=kp0, b=mn0, offset=done)
    stk0 = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))
    b.call('logic.ai.Politics.setVotes', 0, tr, mc0, kp0)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 't0cut'), ('r', 'TerritoryContest'), ('n', mn0), ('want', kp0),
             ('inf', stk0), ('inf2', b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp)), ('obj', obj), ('res', one)])
    fb.op('JAlways', offset=done)
    fb.label(nz_diff)
    ch, opp = _nul(fb, cx.t('EResolutionChoice')), _nul(fb, cx.t('EResolutionChoice'))
    fkd = fb.dyn(fb.string(''))   # unused by the yes / no picks
    sd = fb.reg(cx.t('String'))
    ad = fb.reg(i32)
    lno, go = _uid('tcn'), _uid('tcg')
    fb.op('JSLt', a=diff, b=zi, offset=lno)
    _pick_choice(fb, b, cx, tr, 'yes', fkd, ch)
    _pick_choice(fb, b, cx, tr, 'no', fkd, opp)
    fb.op('Mov', dst=sd, src=fb.string('yes'))
    fb.op('Mov', dst=ad, src=diff)
    fb.op('JAlways', offset=go)
    fb.label(lno)
    _pick_choice(fb, b, cx, tr, 'no', fkd, ch)
    _pick_choice(fb, b, cx, tr, 'yes', fkd, opp)
    fb.op('Mov', dst=sd, src=fb.string('no'))
    fb.op('Sub', dst=ad, a=zi, b=diff)
    fb.label(go)
    fb.op('JNull', reg=ch, offset=done)
    fb.op('JNull', reg=opp, offset=done)
    # our vanilla ballot is replaced by ours (setVotes replaces the whole ballot of the resolution): the tally below is the others'
    nz = _uid('tcq')
    fb.op('JSLte', a=b.call(CR + 'getPlayerVotes', tr, fac), b=zi, offset=nz)
    b.call('logic.ai.Politics.setVotes', 0, tr, ch, zi)
    fb.label(nz)
    # the opposition: the open ballot on the other choice, the factions still to commit whose own diff has the other sign
    mine, theirs, reach = (fb.reg(i32) for _ in range(3))
    _open_votes(fb, b, cx, tr, facs, nf, ch, mine)
    _open_votes(fb, b, cx, tr, facs, nf, opp, theirs)
    fb.op('Mov', dst=reach, src=zi)
    y = fb.reg(cx.t('ent.Faction'))
    iy, cy, ry, dy = (fb.reg(i32) for _ in range(4))
    fb.op('Mov', dst=iy, src=zi)
    ly = _uid('tcy')
    b.loop_head(ly)
    lyd = _uid('tcm')
    fb.op('JSGte', a=iy, b=nf, offset=lyd)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JNull', reg=y, offset=ly)
    fb.op('JEq', a=y, b=fac, offset=ly)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=ly)
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, y), offset=ly)   # placed: already on the open ballot
    _score(fb, b, cx, y, lead, facs, nf, cy, ry, dy)
    lyn, lya = _uid('tcj'), _uid('tcv')
    fb.op('JSLt', a=diff, b=zi, offset=lyn)
    fb.op('JSGte', a=dy, b=zi, offset=ly)   # we back yes: the others who lose ground by it back no
    fb.op('JAlways', offset=lya)
    fb.label(lyn)
    fb.op('JSLte', a=dy, b=zi, offset=ly)   # we back no: the others who gain on their reference back yes
    fb.label(lya)
    fb.op('Add', dst=reach, a=reach, b=b.call(LM + 'getFactionVotesLeft', lm, tr, y, _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.op('JAlways', offset=ly)
    fb.label(lyd)
    gap, gapr = fb.reg(i32), fb.reg(i32)
    fb.op('Add', dst=gap, a=theirs, b=reach)
    fb.op('Add', dst=gap, a=gap, b=one)
    fb.op('Sub', dst=gap, a=gap, b=mine)
    q = fb.reg(f64)
    fb.op('Mov', dst=gapr, src=zi)
    gz = _uid('tcw')
    fb.op('JSLte', a=gap, b=zi, offset=gz)
    fb.op('ToSFloat', dst=q, src=gap)
    fb.op('Add', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=q, a=q, b=step)
    fb.op('Mul', dst=gapr, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
    fb.label(gz)
    # what we may pay: the free votes + the Influence above the reserves; what it is worth: the Hegemony gap in votes
    lv, fl, lim, capi, want = (fb.reg(i32) for _ in range(5))
    fb.op('Mov', dst=lv, src=b.call(LM + 'getFactionVotesLeft', lm, tr, fac, _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.op('Mov', dst=fl, src=b.call(CR + 'getFreeVotes', tr, fac))
    rvq, av, cf = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    inf_reserve(fb, b, cx, fac, rvq)
    fb.op('Sub', dst=av, a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)), b=rvq)
    az = _uid('tca')
    fb.op('JSGte', a=av, b=b.const('f64', 0), offset=az)
    fb.op('Mov', dst=av, src=b.const('f64', 0))
    fb.label(az)
    fb.op('Add', dst=lim, a=b.to_int(av), b=fl)
    fb.op('ToSFloat', dst=cf, src=ad)
    fb.op('Mul', dst=cf, a=cf, b=b.const('f64', TERR_HEG * TERR_VOTES_PER_HEG))
    fb.op('Mov', dst=capi, src=b.to_int(cf))
    # the free votes only (they cost nothing), unless the whole margin is covered, worth it and takeable
    fb.op('ToSFloat', dst=q, src=fl)
    fb.op('SDiv', dst=q, a=q, b=step)
    fb.op('Mul', dst=want, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
    wz = _uid('tcb')
    fb.op('JSLte', a=want, b=lv, offset=wz)
    fb.op('Mov', dst=want, src=zi)
    fb.label(wz)
    keep = _uid('tck')
    fb.op('JSLte', a=gapr, b=zi, offset=keep)
    fb.op('JSGt', a=gapr, b=lim, offset=keep)
    fb.op('JSGt', a=gapr, b=capi, offset=keep)
    fb.op('JSGt', a=gapr, b=lv, offset=keep)
    fb.op('Mov', dst=want, src=gapr)
    fb.label(keep)
    sk = _uid('tcs')
    fb.op('JSLte', a=want, b=zi, offset=sk)
    b.call('logic.ai.Politics.setVotes', 0, tr, ch, want)
    fb.label(sk)
    now = fb.reg(i32)
    ok = fb.reg(i32)
    fb.op('Mov', dst=now, src=b.call(CR + 'getPlayerVotes', tr, fac))
    fb.op('Mov', dst=ok, src=zi)
    lok = _uid('tco')
    fb.op('JSLt', a=now, b=want, offset=lok)
    fb.op('Mov', dst=ok, src=one)
    fb.label(lok)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'terr'), ('r', 'TerritoryContest'), ('ch', sd), ('me', myc), ('rf', refc),
             ('dg', diff), ('ld', theirs), ('sd', mine), ('rc', reach), ('gp', gap), ('cap', capi), ('lim', lim),
             ('want', want), ('obj', 'territory'), ('res', ok)])
    fb.label(done)
    fb.end_try(g)

