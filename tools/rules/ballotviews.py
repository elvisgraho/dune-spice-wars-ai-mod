"""Open-ballot readers shared by the council observer (rules/council.py), the per-council assessment row `cnasm` and the
`allocateBallot` executor (rules/ballotreq.py): the choice of a resolution as text or faction, the votes every holder put on a
choice (nothing is written), and the assessment itself. Split from council.py (the 1,300-line rule limit)."""
from rules.common import *  # noqa: F401,F403
from rules.dipobs import _nul
from rules.racewar import emit_racer

LM = 'logic.state.LandsraadManager.'
CR = 'logic.state.CouncilResolution.'


def _faction_list(fb, b, st, end):
    """(array, length) of the state's factions; jump to `end` when there is none."""
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=end)
    return facs, b.field(facs, 'length')


def _null_arg(fb, cx, fn_name, index):
    """A null register of argument `index`'s type of game function `fn_name` (Null<Bool>: the callee reads it as absent)."""
    f = cx.fn(fn_name)
    r = fb.reg(cx.code.types[f.type.value].definition.args[index].value)
    fb.op('Null', dst=r)
    return r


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


def _open_votes(fb, b, cx, r, facs, nf, e, acc, minors=True):
    """i32 register `acc` = the votes of every holder (each faction and, unless `minors` is False, the minor houses) on
    choice register `e` of resolution register `r`, read from the open ballot (`votes`, readable live: docs/REVERSING.md
    "Vote timing and the open ballot"); nothing is written."""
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
    if not minors:
        return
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


def _later_free(fb, b, cx, lm, r, fac, skip, facs, nf, on, acc):
    """Adds to i32 register `acc` (the rival's reach `ldr`), when i32 register `on` is not 0, the free votes
    (`CouncilResolution.getFreeVotes`, a cost-free ballot on any choice: a candidate of a Diplomatic Congresses ballot may vote for another candidate) that the factions still to commit can put on resolution
    register `r`, beyond what they already placed on it: every faction but `fac` and the faction register `skip` (null ok;
    counted whole by its caller) that has not committed (`hasCommited`). Whatever choice they take, the ballot sized
    against the rival must cover these (govlead 054923: the backed candidate's 10 free votes made 801 v 799); read-only."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    lp, dn = _uid('lfl'), _uid('lfd')
    iy, fr = fb.reg(i32), fb.reg(i32)
    fb.op('JEq', a=on, b=zi, offset=dn)
    y = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=iy, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=iy, b=nf, offset=dn)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JNull', reg=y, offset=lp)
    fb.op('JEq', a=y, b=fac, offset=lp)
    fb.op('JEq', a=y, b=skip, offset=lp)
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, y), offset=lp)
    fb.op('Mov', dst=fr, src=b.call(CR + 'getFreeVotes', r, y))
    fb.op('Sub', dst=fr, a=fr, b=b.call(CR + 'getPlayerVotes', r, y))
    fb.op('JSLte', a=fr, b=zi, offset=lp)
    fb.op('Add', dst=acc, a=acc, b=fr)
    fb.op('JAlways', offset=lp)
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
    from rules.councilobj import inf_reserve  # council imports this module: late, not at the top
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


CG_OWN = 16  # one war of our own (aimod_cgwar) outweighs any number of coalition wars on our target (lexicographic: <= 15 players)


def _cg_score(fb, b, cx, helpers, st, facs, nf, fac, tgt, te, sc):
    """i32 register `sc` = what a win of faction register `te` does to faction `fac` in the Diplomatic Congresses vote: the
    winner is forced into ImproveRelations with every player it is not at peace with (`Faction_ForceTruce`, docs/REVERSING.md
    "Diplomatic Congresses result"), so every war of `te` ends, nobody can refuse. Per war of `te` (the pair, other side x):
    a war of ours (te or x is `fac`) is valued by `aimod_cgwar` (+1 a war worth keeping, -1 one we want ended: the score
    moves by -CG_OWN or +CG_OWN); a war between two others costs 1 when one of them is a racer (rules/racewar.py: the public
    leader or the late Hegemony band: the pressure on the race ends, whoever the voter is) or the faction register `tgt` (the
    plan's target, null with none); any other war is nothing to us. Every voter outside the war reads the same public numbers,
    so the leader's opponents score the candidates alike and pile on one (the tie-break below), not on the candidate each own
    war favours. Higher is better."""
    i32 = cx.t('i32')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    lp, dn, ox, ot, av, co = (_uid(p) for p in ('cgsl', 'cgsd', 'cgsx', 'cgst', 'cgsa', 'cgsc'))
    ix, v = fb.reg(i32), fb.reg(i32)
    x = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=sc, src=zi)
    fb.op('Mov', dst=ix, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=ix, b=nf, offset=dn)
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, ix), 'ent.Faction'))
    fb.op('Incr', dst=ix)
    fb.op('JNull', reg=x, offset=lp)
    fb.op('JEq', a=x, b=te, offset=lp)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, te, x), offset=lp)
    fb.op('JEq', a=te, b=fac, offset=ox)
    fb.op('JEq', a=x, b=fac, offset=ot)
    emit_racer(fb, b, cx, st, te, co)
    emit_racer(fb, b, cx, st, x, co)
    fb.op('JNull', reg=tgt, offset=lp)
    fb.op('JEq', a=te, b=tgt, offset=co)
    fb.op('JNotEq', a=x, b=tgt, offset=lp)
    fb.label(co)
    fb.op('Sub', dst=sc, a=sc, b=one)
    fb.op('JAlways', offset=lp)
    fb.label(ox)
    fb.op('Call2', dst=v, fun=helpers['cgwar'], arg0=fac, arg1=x)
    fb.op('JAlways', offset=av)
    fb.label(ot)
    fb.op('Call2', dst=v, fun=helpers['cgwar'], arg0=fac, arg1=te)
    fb.label(av)
    fb.op('Mul', dst=v, a=v, b=b.const('i32', CG_OWN))
    fb.op('Sub', dst=sc, a=sc, b=v)
    fb.op('JAlways', offset=lp)
    fb.label(dn)


def _judge_congress(fb, b, cx, helpers, tr, fac, st, lm, ch, rvf, rvc, scb, scr):
    """The Diplomatic Congresses vote of faction `fac` (resolution `tr`, a faction vote), judged from what each candidate's win
    would do to it (`_cg_score`), with or without a named leader (the plan's target only adds the coalition wars on it to
    the score). Our own ballot on `tr` must be zeroed by the caller first (the tally is the others' votes).
    `ch` (EResolutionChoice, null on entry) = the best candidate for us: the highest score, the most open-ballot votes
    among equals (every holder, minor houses included; the first in the list on a tie, so voters who score alike pile on
    one candidate). `rvf` / `rvc` (faction / choice, null on entry) = the rival the ballot must be sized against: among the
    candidates that score strictly worse, the one that can reach the most votes (the open ballot on it + what its faction
    may still cast while it has not committed; ours are never counted); null when no worse candidate can reach a vote
    (nothing is at stake: every winner is the same to us, or the worse ones are out of reach), and then no vote is cast.
    i32 `scb` / `scr` = the scores of `ch` / `rvc`. `ch` stays null with no RCFaction candidate. Nothing private is read: the
    wars are public (State.areAtWar), the votes are the open ballot, the plan is our own."""
    from rules.armyclaims import _bk_target
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    names = [k.name.resolve(cx.code) for k in mb.constructs]
    fi = names.index('RCFaction')
    ret, nt = _uid('cjr'), _uid('cjt')
    arr = b.cast(fb.get(tr, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=ret)
    facs, nf = _faction_list(fb, b, st, ret)
    n = b.field(arr, 'length')
    tgt = _nul(fb, cx.t('ent.Faction'))
    ld = _bk_target(fb, b, cx, fac, nt)
    fb.op('Mov', dst=tgt, src=ld)
    fb.label(nt)
    sb, bv, rr, i, acc, sc, ix = (fb.reg(i32) for _ in range(7))
    bp, pwc = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bp, src=b.const('f64', 0))
    fb.op('Mov', dst=sb, src=b.const('i32', -(1 << 20)))
    fb.op('Mov', dst=bv, src=b.const('i32', -1))
    fb.op('Mov', dst=scb, src=zi)
    fb.op('Mov', dst=scr, src=zi)
    fb.op('Mov', dst=rr, src=zi)
    e = fb.reg(cx.t('EResolutionChoice'))
    te = fb.reg(mb.constructs[fi].params[0].value)

    def candidate(lp):
        """Next RCFaction candidate of `tr` into `e` / `te` (a jump to `lp` for any other), then its score in `sc`."""
        fb.op('Mov', dst=e, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'EResolutionChoice'))
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=e, offset=lp)
        fb.op('EnumIndex', dst=ix, value=e)
        fb.op('JNotEq', a=ix, b=zi, offset=lp)
        fb.op('EnumField', dst=te, value=e, construct=fi, field=0)
        fb.op('JNull', reg=te, offset=lp)
        _cg_score(fb, b, cx, helpers, st, facs, nf, fac, tgt, te, sc)

    # pass 1: the best candidate for us
    lp, fin, take = _uid('cja'), _uid('cjf'), _uid('cjk')
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=fin)
    candidate(lp)
    fb.op('JSLt', a=sc, b=sb, offset=lp)
    # equal score: the factions' votes already on it (the minor houses' scatter would break a tie at random: the first
    # voter's pick is what the others pile on), else the weaker army pays the least (its war presses the leader least)
    _open_votes(fb, b, cx, tr, facs, nf, e, acc, minors=False)
    fb.op('Call2', dst=pwc, fun=helpers['fpow'], arg0=te, arg1=fac)
    fb.op('JSGt', a=sc, b=sb, offset=take)
    fb.op('JSGt', a=acc, b=bv, offset=take)
    fb.op('JSLt', a=acc, b=bv, offset=lp)
    fb.op('JSGte', a=pwc, b=bp, offset=lp)
    fb.label(take)
    fb.op('Mov', dst=bp, src=pwc)
    fb.op('Mov', dst=sb, src=sc)
    fb.op('Mov', dst=bv, src=acc)
    fb.op('Mov', dst=ch, src=e)
    fb.op('Mov', dst=scb, src=sc)
    fb.op('JAlways', offset=lp)
    fb.label(fin)
    fb.op('JNull', reg=ch, offset=ret)
    # pass 2: the rival, the worse candidate that can still reach the most votes
    lp2, fin2, nc = _uid('cjb'), _uid('cjg'), _uid('cjc')
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(lp2)
    fb.op('JSGte', a=i, b=n, offset=fin2)
    candidate(lp2)
    fb.op('JSGte', a=sc, b=sb, offset=lp2)
    _open_votes(fb, b, cx, tr, facs, nf, e, acc)
    fb.op('JEq', a=te, b=fac, offset=nc)  # our own votes to come are ours to place
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, te), offset=nc)
    fb.op('Add', dst=acc, a=acc, b=b.call(LM + 'getFactionVotesLeft', lm, tr, te,
                                          _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)))
    fb.label(nc)
    fb.op('JSLte', a=acc, b=rr, offset=lp2)
    fb.op('Mov', dst=rr, src=acc)
    fb.op('Mov', dst=rvf, src=te)
    fb.op('Mov', dst=rvc, src=e)
    fb.op('Mov', dst=scr, src=sc)
    fb.op('JAlways', offset=lp2)
    fb.label(fin2)
    fb.label(ret)
