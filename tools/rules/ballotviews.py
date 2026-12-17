"""Open-ballot readers shared by the council observer (rules/council.py), the per-council assessment row `cnasm` and the
`allocateBallot` executor (rules/ballotreq.py): the choice of a resolution as text or faction, the votes every holder put on a
choice (nothing is written), and the assessment itself. Split from council.py (the 1,300-line rule limit)."""
from rules.common import *  # noqa: F401,F403
from rules.dipobs import _nul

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


def _open_votes(fb, b, cx, r, facs, nf, e, acc):
    """i32 register `acc` = the votes of every holder (each faction and the minor houses) on choice register `e` of
    resolution register `r`, read from the open ballot (`votes`, readable live: docs/REVERSING.md "Vote timing and the
    open ballot"); nothing is written."""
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
    from rules.council import inf_reserve  # council imports this module: late, not at the top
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


def _pick_sacrifice(fb, b, cx, tr, lkd, st, dst):
    """`dst` (EResolutionChoice, null on entry) = the Diplomatic Congresses choice to back when every candidate outside the
    leader is at war with it. Any winner is forced into peace with the factions it is at war with (`Faction_ForceTruce`,
    docs/REVERSING.md "Diplomatic Congresses result"): the leader winning ends EVERY war on it, a member winning ends that
    member's war only (live 20261217-151125 g3001: the ballot abstained, the leader won with 132 votes against 40 and all
    three members were forced to peace, the base campaign lost ~310 s). So the least loss is one member (any RCFaction
    choice but the leader's, our own included) carrying the ballot: the one with the most votes on it now (open ballot,
    every holder; our own ballot on this resolution is zeroed by the caller first), the first in the list on a tie. Every
    voter reads the same list and the same public votes, so the members pile on one candidate and the next voter sees the
    margin already covered. Nothing private is read. Null `dst` when the leader is the only RCFaction candidate."""
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    names = [k.name.resolve(cx.code) for k in mb.constructs]
    fi = names.index('RCFaction')
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    lp, fin, ret = _uid('sal'), _uid('saf'), _uid('sar')
    arr = b.cast(fb.get(tr, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=ret)
    facs, nf = _faction_list(fb, b, st, ret)
    n = b.field(arr, 'length')
    i, best, acc = (fb.reg(i32) for _ in range(3))
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=best, src=b.const('i32', -1))
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=fin)
    e = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'EResolutionChoice')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lp)
    ix = fb.reg(i32)
    fb.op('EnumIndex', dst=ix, value=e)
    fb.op('JNotEq', a=ix, b=zi, offset=lp)
    te = fb.reg(mb.constructs[fi].params[0].value)
    fb.op('EnumField', dst=te, value=e, construct=fi, field=0)
    fb.op('JNull', reg=te, offset=lp)
    fb.op('JEq', a=b.call('String.__compare', b.cast(fb.get(te, 'kind'), 'String'), lkd), b=zi, offset=lp)
    _open_votes(fb, b, cx, tr, facs, nf, e, acc)
    fb.op('JSLte', a=acc, b=best, offset=lp)  # strictly more: the first of equals stays
    fb.op('Mov', dst=best, src=acc)
    fb.op('Mov', dst=dst, src=e)
    fb.op('JAlways', offset=lp)
    fb.label(fin)
    fb.label(ret)
