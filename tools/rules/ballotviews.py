"""Open-ballot readers shared by the council observer (rules/council.py), the per-council assessment row `cnasm` and the
`allocateBallot` executor (rules/ballotreq.py): the choice of a resolution as text, faction or first matching offered
option, the votes every holder put on a choice (nothing is written), and the assessment itself. Split from council.py (the 1,300-line rule limit)."""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403
from rules.hegvalue import RES_HEGEMONY
from rules.wrappers import _nul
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


def build_hl_same_choice(cx):
    """aimod_same_choice(x: EResolutionChoice, y: EResolutionChoice) -> bool."""
    ct = cx.t('EResolutionChoice')
    i32 = cx.t('i32')
    fb = FB(cx, [ct, ct], cx.t('bool'))
    b = B(fb)
    res = b.var_bool(False)
    g = fb.try_()
    fb.op('JEq', a=0, b=1, offset='yes')
    fb.op('JNull', reg=0, offset='no')
    fb.op('JNull', reg=1, offset='no')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    mb = cx.code.types[ct].definition
    names = [k.name.resolve(cx.code) for k in mb.constructs]
    fi, si = names.index('RCFaction'), names.index('RCSupport')
    ix, iy = fb.reg(i32), fb.reg(i32)
    fb.op('EnumIndex', dst=ix, value=0)
    fb.op('EnumIndex', dst=iy, value=1)
    fb.op('JNotEq', a=ix, b=iy, offset='no')
    fb.op('JNotEq', a=ix, b=zi, offset='nxt')
    fx, fy = (fb.reg(mb.constructs[fi].params[0].value) for _ in range(2))
    fb.op('EnumField', dst=fx, value=0, construct=fi, field=0)
    fb.op('EnumField', dst=fy, value=1, construct=fi, field=0)
    fb.op('JEq', a=fx, b=fy, offset='yes')
    fb.op('JAlways', offset='no')
    fb.label('nxt')
    fb.op('JNotEq', a=ix, b=one, offset='no')
    bx, by = (fb.reg(mb.constructs[si].params[0].value) for _ in range(2))
    fb.op('EnumField', dst=bx, value=0, construct=si, field=0)
    fb.op('EnumField', dst=by, value=1, construct=si, field=0)
    fb.op('JTrue', cond=bx, offset='t1')
    fb.op('JTrue', cond=by, offset='no')
    fb.op('JAlways', offset='yes')
    fb.label('t1')
    fb.op('JFalse', cond=by, offset='no')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('no')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    return fb.build()


def _same_choice(fb, b, cx, x, y, no):
    """Fall through when EResolutionChoice registers `x` and `y` are the same choice, else jump to `no`."""
    ok = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=ok, fun=cx.emit_once('hl_same_choice', build_hl_same_choice), arg0=x, arg1=y)
    fb.op('JFalse', cond=ok, offset=no)


def build_hl_tally_one(cx):
    """aimod_tally_one(det: ArrayObj, choice: EResolutionChoice) -> i32: sum voteCount matching choice."""
    i32 = cx.t('i32')
    fb = FB(cx, [cx.t('hl.types.ArrayObj'), cx.t('EResolutionChoice')], i32)
    b = B(fb)
    acc = b.var_i32(0)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    fb.op('JNull', reg=1, offset='done')
    n = b.field(0, 'length')
    k, cnt = b.var_i32(0), fb.reg(i32)
    same_fn = cx.emit_once('hl_same_choice', build_hl_same_choice)
    ok = fb.reg(cx.t('bool'))
    b.loop_head('lp')
    fb.op('JSGte', a=k, b=n, offset='done')
    e = b.call('hl.types.ArrayObj.getDyn', 0, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=e, offset='lp')
    o, c = fb.get(e, 'voteOption'), fb.get(e, 'voteCount')
    fb.op('JNull', reg=o, offset='lp')
    fb.op('JNull', reg=c, offset='lp')
    fb.op('SafeCast', dst=cnt, src=c)
    oc = b.cast(o, 'EResolutionChoice')
    fb.op('Call2', dst=ok, fun=same_fn, arg0=oc, arg1=1)
    fb.op('JFalse', cond=ok, offset='lp')
    fb.op('Add', dst=acc, a=acc, b=cnt)
    fb.op('JAlways', offset='lp')
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=acc)
    return fb.build()


def _tally(fb, b, cx, det, c1, c2, acc1, acc2):
    """Add one holder's ballot `det` (the ArrayObj of `{voteOption, voteCount}` of `CouncilResolution.votes`, null = none)
    to the i32 registers: the votes on choice `c1` to `acc1`, on choice `c2` to `acc2`."""
    fn = cx.emit_once('hl_tally_one', build_hl_tally_one)
    n1 = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=n1, fun=fn, arg0=det, arg1=c1)
    fb.op('Add', dst=acc1, a=acc1, b=n1)
    skip = _uid('cvts')
    fb.op('JNull', reg=c2, offset=skip)
    n2 = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=n2, fun=fn, arg0=det, arg1=c2)
    fb.op('Add', dst=acc2, a=acc2, b=n2)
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


def _pick_choice(fb, b, cx, tr, mode, fkd, dst):
    """`dst` (EResolutionChoice, null on entry) = the first possible choice of resolution `tr` that fits `mode`: `yes` /
    `no` (RCSupport true / false), `self` (RCFaction of the faction whose kind is the dyn String register `fkd`) or
    `other` (the first RCFaction of a faction whose kind is not `fkd`)."""
    i32 = cx.t('i32')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    names = [k.name.resolve(cx.code) for k in mb.constructs]
    fi, si = names.index('RCFaction'), names.index('RCSupport')
    done, lp = _uid('cnpd'), _uid('cnpl')
    arr = b.cast(fb.get(tr, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=done)
    n = b.field(arr, 'length')
    i = fb.reg(i32)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=done)
    e = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'EResolutionChoice')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lp)
    ix = fb.reg(i32)
    fb.op('EnumIndex', dst=ix, value=e)
    if mode in ('self', 'other'):
        fb.op('JNotEq', a=ix, b=zi, offset=lp)
        te = fb.reg(mb.constructs[fi].params[0].value)
        fb.op('EnumField', dst=te, value=e, construct=fi, field=0)
        fb.op('JNull', reg=te, offset=lp)
        fb.op('JNotEq' if mode == 'self' else 'JEq',
              a=b.call('String.__compare', b.cast(fb.get(te, 'kind'), 'String'), fkd), b=zi, offset=lp)
    else:
        fb.op('JNotEq', a=ix, b=one, offset=lp)
        tb = fb.reg(mb.constructs[si].params[0].value)
        fb.op('EnumField', dst=tb, value=e, construct=si, field=0)
        fb.op('JFalse' if mode == 'yes' else 'JTrue', cond=tb, offset=lp)
    fb.op('Mov', dst=dst, src=e)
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
    ldc = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.LEADER), fb.dyn(st)), 'ent.Faction')
    stock, rv = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    from rules.council.obj import inf_reserve  # council imports this module: late, not at the top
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


CG_OWN = 16           # one war of our own to keep (`aimod_cgwar == +1`) costs this much
CG_END = 6            # one war of our own we genuinely want ended (`aimod_cgwar == -1`) credits this much (asymmetric: never cancels a kept war or active coalition assault)
CG_CO_BASE = 1        # war between two others on a racer or `tgt` with no active base-kill campaign
CG_CO_BK = 4          # coalition war on `tgt` while our base-kill plan is active (`PLAN_LEVEL >= 2` or `PHASE` in {1, 2})
CG_CO_MUSTER = 12     # coalition member actively mustering (`PHASE == 1`, fresh `M_POST > 0` on `be`)
CG_CO_ASSAULT = 24    # coalition member actively assaulting (`PHASE == 2` with fresh `KS_WAVE`/`GO_PW` on `be`, or besieging `be` / a racer's main base)
CG_CONTENDER_PEN = 15       # score penalty on non-self victory contenders so DiplomaticCongresses never gifts them free peace
CG_CONTENDER_ETA = 35.0     # days: REAL_ETA horizon flagging a non-self candidate as a racing contender
CG_CONTENDER_HEG = 24000.0  # Hegemony floor flagging a non-self candidate as a racing contender


def _emit_base_siege(fb, b, cx, target_fac, attacker_fac, yes):
    """Jump to `yes` when `attacker_fac` is publicly besieging `target_fac`'s main base; else fall through."""
    no = _uid('bsg')
    rmb = b.call('ent.Faction.get_mainBase', target_fac)
    fb.op('JNull', reg=rmb, offset=no)
    rsg = b.field(rmb, 'siege')
    fb.op('JNull', reg=rsg, offset=no)
    fb.op('JEq', a=b.field(rsg, 'besiegingFaction'), b=attacker_fac, offset=yes)
    fb.label(no)


def _emit_active_assault(fb, b, cx, be, bs, bph, mem, tnow, yes):
    """Jump to `yes` when coalition member `mem` is actively assaulting our target base `be` (`bs` as ent.Structure,
    `bph` = `PHASE[be]`): either publicly besieging `bs`, or in Phase 2 (`bph == 2`) with a fresh `KS_WAVE > 0` or
    `GO_PW > 0` post bound to `be` (`same_base`). Reads only public siege state and shared coalition campaign posts."""
    f64 = cx.t('f64')
    nsg, nkw, no = _uid('caa'), _uid('cak'), _uid('can')
    fb.op('JNull', reg=bs, offset=nsg)
    sg = b.field(bs, 'siege')
    fb.op('JNull', reg=sg, offset=nsg)
    fb.op('JEq', a=b.field(sg, 'besiegingFaction'), b=mem, offset=yes)
    fb.label(nsg)
    fb.op('JNull', reg=be, offset=no)
    fb.op('JNotEq', a=bph, b=b.const('i32', 2), offset=no)
    bks.same_base(fb, b, cx, fb.dyn(mem), be, no)
    age, val = fb.reg(f64), fb.reg(f64)
    _age(fb, b, cx, _global_map(fb, b, cx, bks.KS_WAVE_T), mem, tnow, nkw, dst=age)
    fb.op('JSGt', a=age, b=b.const('f64', bks.PREP_FRESH), offset=nkw)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.KS_WAVE), mem, nkw, dst=val)
    fb.op('JSGt', a=val, b=b.const('f64', 0), offset=yes)
    fb.label(nkw)
    _age(fb, b, cx, _global_map(fb, b, cx, bks.GO_PW_T), mem, tnow, no, dst=age)
    fb.op('JSGt', a=age, b=b.const('f64', bks.PREP_FRESH), offset=no)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.GO_PW), mem, no, dst=val)
    fb.op('JSGt', a=val, b=b.const('f64', 0), offset=yes)
    fb.label(no)


def _emit_active_muster(fb, b, cx, be, bph, mem, tnow, yes):
    """Jump to `yes` when `bph == 1` (muster) and coalition member `mem` has a fresh `M_POST > 0` for `be`."""
    f64 = cx.t('f64')
    no = _uid('cam')
    fb.op('JNull', reg=be, offset=no)
    fb.op('JNotEq', a=bph, b=b.const('i32', 1), offset=no)
    mb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.M_POST_B), fb.dyn(mem))
    fb.op('JNotEq', a=mb, b=fb.dyn(be), offset=no)
    age, val = fb.reg(f64), fb.reg(f64)
    _age(fb, b, cx, _global_map(fb, b, cx, bks.M_POST_T), mem, tnow, no, dst=age)
    fb.op('JSGt', a=age, b=b.const('f64', bks.PREP_FRESH), offset=no)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.M_POST), mem, no, dst=val)
    fb.op('JSGt', a=val, b=b.const('f64', 0), offset=yes)
    fb.label(no)


def _cg_score(fb, b, cx, helpers, st, facs, nf, fac, tgt, te, sc):
    """i32 register `sc` = what a win of faction register `te` does to faction `fac` in the Diplomatic Congresses vote: the
    winner is forced into ImproveRelations with every player it is not at peace with (`Faction_ForceTruce`, docs/REVERSING.md
    "Diplomatic Congresses result"), so every war of `te` ends, nobody can refuse. Per war of `te` (the pair, other side x):
    - a war of ours (`te` or `x` is `fac`) is valued by `aimod_cgwar`: +1 kept war costs `CG_OWN` (or `CG_CO_ASSAULT` if we
      ourselves are actively assaulting `tgt`'s base `be`, keeping all assaulters symmetric), -1 genuinely unwanted war adds
      `CG_END`, 0 ephemeral/neutral war adds nothing;
    - a war between two others on our `tgt` costs `CG_CO_BASE` (1), rising to `CG_CO_BK` (4) while our base-kill plan or
      Phase 1/2 campaign is active, `CG_CO_MUSTER` (12) for an actively mustering member, and `CG_CO_ASSAULT` (24) for an
      active Phase 2 assaulter or besieger of `be` (outweighing `CG_END`, preventing coalition self-sabotage);
    - any other war between two others with a racer (rules/racewar.py) costs `CG_CO_BASE` (or `CG_CO_ASSAULT` when a racer's
      main base is publicly besieged by the other side); any other war is nothing. Higher is better."""
    i32, f64 = cx.t('i32'), cx.t('f64')
    zi = b.const('i32', 0)
    tnow = fb.reg(f64)
    fb.op('Mov', dst=tnow, src=b.field(st, 'time'))
    blv = fb.reg(i32)  # our own plan level (`PLAN_LEVEL[fac]`), 0 if absent
    fb.op('Mov', dst=blv, src=zi)
    lvv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    lvd = _uid('cgl')
    fb.op('JNull', reg=lvv, offset=lvd)
    fb.op('SafeCast', dst=blv, src=lvv)
    fb.label(lvd)
    be = fb.reg(cx.t('ent.Entity'))
    bs = fb.reg(cx.t('ent.Structure'))
    bph = fb.reg(i32)
    fb.op('Null', dst=be)
    fb.op('Null', dst=bs)
    fb.op('Mov', dst=bph, src=b.const('i32', -1))
    nbe, nph = _uid('cgb'), _uid('cgp')
    fb.op('JNull', reg=tgt, offset=nbe)
    be_ = bks.camp_base(fb, b, cx, fac, tgt, nbe)
    fb.op('Mov', dst=be, src=be_)
    phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(be))
    fb.op('JNull', reg=phv, offset=nph)
    fb.op('SafeCast', dst=bph, src=phv)
    fb.label(nph)
    bs_ = b.as_a(be, 'ent.Structure', nbe)
    fb.op('Mov', dst=bs, src=bs_)
    fb.label(nbe)

    lp, dn, ox, ot, av, oend, oas = (_uid(p) for p in ('cgsl', 'cgsd', 'cgsx', 'cgst', 'cgsa', 'cgse', 'cgso'))
    ct1, ct2, ctb, ctm, cta, ctw = (_uid(p) for p in ('cg1', 'cg2', 'cgbk', 'cgms', 'cgas', 'cgwt'))
    rcr, rca, subp = (_uid(p) for p in ('cgr', 'cgra', 'cgsp'))
    ix, v, pen = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    x = fb.reg(cx.t('ent.Faction'))
    oth = fb.reg(cx.t('ent.Faction'))
    mem = fb.reg(cx.t('ent.Faction'))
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
    # War between two others: check coalition war on our `tgt` first, then racer war.
    fb.op('JNull', reg=tgt, offset=ctw)
    fb.op('JEq', a=te, b=tgt, offset=ct1)
    fb.op('JEq', a=x, b=tgt, offset=ct2)
    fb.op('JAlways', offset=ctw)
    fb.label(ct1)
    fb.op('Mov', dst=mem, src=x)
    fb.op('JAlways', offset=ctb)
    fb.label(ct2)
    fb.op('Mov', dst=mem, src=te)
    fb.label(ctb)
    fb.op('Mov', dst=pen, src=b.const('i32', CG_CO_BASE))
    fb.op('JSGte', a=blv, b=b.const('i32', 2), offset=ctm)
    fb.op('JEq', a=bph, b=b.const('i32', 1), offset=ctm)
    fb.op('JNotEq', a=bph, b=b.const('i32', 2), offset=cta)
    fb.label(ctm)
    fb.op('Mov', dst=pen, src=b.const('i32', CG_CO_BK))
    fb.label(cta)
    _emit_active_muster(fb, b, cx, be, bph, mem, tnow, rca + 'm')
    fb.op('JAlways', offset=rca + 'a')
    fb.label(rca + 'm')
    fb.op('Mov', dst=pen, src=b.const('i32', CG_CO_MUSTER))
    fb.label(rca + 'a')
    _emit_active_assault(fb, b, cx, be, bs, bph, mem, tnow, rca)
    fb.op('JAlways', offset=subp)
    # Not a war on `tgt`: check if either side is a racer (rules/racewar.py).
    fb.label(ctw)
    emit_racer(fb, b, cx, st, te, rcr)
    emit_racer(fb, b, cx, st, x, rcr)
    fb.op('JAlways', offset=lp)
    fb.label(rcr)
    fb.op('Mov', dst=pen, src=b.const('i32', CG_CO_BASE))
    _emit_base_siege(fb, b, cx, te, x, rca)
    _emit_base_siege(fb, b, cx, x, te, rca)
    fb.op('JAlways', offset=subp)
    fb.label(rca)
    fb.op('Mov', dst=pen, src=b.const('i32', CG_CO_ASSAULT))
    fb.label(subp)
    fb.op('Sub', dst=sc, a=sc, b=pen)
    fb.op('JAlways', offset=lp)
    # Our own war (`te == fac` or `x == fac`):
    fb.label(ox)
    fb.op('Mov', dst=oth, src=x)
    fb.op('JAlways', offset=av)
    fb.label(ot)
    fb.op('Mov', dst=oth, src=te)
    fb.label(av)
    fb.op('Call2', dst=v, fun=helpers['cgwar'], arg0=fac, arg1=oth)
    fb.op('JEq', a=v, b=zi, offset=lp)
    fb.op('JSLt', a=v, b=zi, offset=oend)
    fb.op('Mov', dst=pen, src=b.const('i32', CG_OWN))
    fb.op('JNull', reg=tgt, offset=subp)
    fb.op('JNotEq', a=oth, b=tgt, offset=subp)
    _emit_active_assault(fb, b, cx, be, bs, bph, fac, tnow, oas)
    fb.op('JAlways', offset=subp)
    fb.label(oas)
    fb.op('Mov', dst=pen, src=b.const('i32', CG_CO_ASSAULT))
    fb.op('JAlways', offset=subp)
    fb.label(oend)
    fb.op('Add', dst=sc, a=sc, b=b.const('i32', CG_END))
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
    t2 = _nul(fb, cx.t('ent.Faction'))
    t2v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT2), fb.dyn(fac))
    nt2 = _uid('cjt2')
    fb.op('JNull', reg=t2v, offset=nt2)
    fb.op('Mov', dst=t2, src=b.cast(t2v, 'ent.Faction'))
    fb.label(nt2)
    rv_s = _nul(fb, cx.t('ent.Faction'))
    rvsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.RIVAL), fb.dyn(st))
    nrv = _uid('cjrv')
    fb.op('JNull', reg=rvsv, offset=nrv)
    fb.op('Mov', dst=rv_s, src=b.cast(rvsv, 'ent.Faction'))
    fb.label(nrv)
    m_eta = _global_map(fb, b, cx, bks.REAL_ETA)
    sb, bv, rr, i, acc, sc, ix = (fb.reg(i32) for _ in range(7))
    bp, pwc, c_eta = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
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
        # Never gift DiplomaticCongresses (free peace/truce) to a racing victory contender
        cn_p, cn_d = _uid('cgcp'), _uid('cgcd')
        fb.op('JEq', a=te, b=fac, offset=cn_d)
        fb.op('JNull', reg=t2, offset=cn_p + 'r')
        fb.op('JEq', a=te, b=t2, offset=cn_p)
        fb.label(cn_p + 'r')
        fb.op('JNull', reg=rv_s, offset=cn_p + 'e')
        fb.op('JEq', a=te, b=rv_s, offset=cn_p)
        fb.label(cn_p + 'e')
        _map_val(fb, b, cx, m_eta, te, cn_p + 'h', dst=c_eta)
        fb.op('JSLte', a=c_eta, b=b.const('f64', CG_CONTENDER_ETA), offset=cn_p)
        fb.label(cn_p + 'h')
        fb.op('JSLt', a=b.call('ent.Faction.getResource', te, b.const('i32', 7)),
              b=b.const('f64', CG_CONTENDER_HEG), offset=cn_d)
        fb.label(cn_p)
        fb.op('Sub', dst=sc, a=sc, b=b.const('i32', CG_CONTENDER_PEN))
        fb.label(cn_d)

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


def _get_charter_ally_fn(cx, helpers, new_ids=None):
    """Build (or reuse) cached HL helper `(st, fac, r, excl1, excl2) -> EResolutionChoice` stored in
    `helpers['charter_ally']`: picks the best non-excluded living `RCFaction` candidate on Charter `r` to deny a
    stronger rival (Tier 2: `areAtPeace` and Hegemony < top rival; Tier 1: `!areAtWar`; Tier 0: other; ties broken by
    higher open votes on `r` then lower Hegemony). Fail-safe `try_()` returning `null`."""
    fid = helpers.get('charter_ally')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    f64, i32 = cx.t('f64'), cx.t('i32')
    ft, ect = cx.t('ent.Faction'), cx.t('EResolutionChoice')
    fb = FB(cx, [cx.t('logic.state.State'), ft, cx.t('logic.state.CouncilResolution'), ft, ft], ect)
    b = B(fb)
    zi, one, two = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2)
    zf = b.const('f64', 0)
    heg_c = b.const('i32', RES_HEGEMONY)
    mb = cx.code.types[ect].definition
    fi = [k.name.resolve(cx.code) for k in mb.constructs].index('RCFaction')
    fi_c = b.const('i32', fi)
    res = _nul(fb, ect)
    g = fb.try_()
    for arg_i in (0, 1, 2):
        fb.op('JNull', reg=arg_i, offset='end')
    facs, nf = _faction_list(fb, b, 0, 'end')
    ca = b.cast(fb.get(2, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset='end')
    n = b.field(ca, 'length')
    bkl = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.LEADER), fb.dyn(0)), 'ent.Faction')
    bkrv = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.RIVAL), fb.dyn(0)), 'ent.Faction')
    vt1 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(1)), 'ent.Faction')
    vt2 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT2), fb.dyn(1)), 'ent.Faction')
    excl_all = (3, 4, bkl, bkrv, vt1, vt2)
    i, ix, tier, ov, best_tier, best_votes = (fb.reg(i32) for _ in range(6))
    top_heg, max_heg, che, best_heg = (fb.reg(f64) for _ in range(4))
    e = _nul(fb, ect)
    cand = _nul(fb, mb.constructs[fi].params[0].value)
    fb.op('Mov', dst=top_heg, src=b.const('f64', -1))
    fb.op('Mov', dst=max_heg, src=b.const('f64', -1))
    fb.op('Mov', dst=che, src=zf)
    fb.op('Mov', dst=best_heg, src=b.const('f64', 1000000000))
    fb.op('Mov', dst=best_tier, src=b.const('i32', -1))
    fb.op('Mov', dst=best_votes, src=b.const('i32', -1))
    fb.op('Mov', dst=tier, src=zi)
    fb.op('Mov', dst=ov, src=zi)
    fb.op('Mov', dst=ix, src=zi)
    # Pass 1: max Hegemony among rival/excluded candidates on `r` (fallback: max among all living non-`fac` candidates)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('p1_lp')
    fb.op('JSGte', a=i, b=n, offset='p1_dn')
    fb.op('Mov', dst=e, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, i), 'EResolutionChoice'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset='p1_lp')
    fb.op('EnumIndex', dst=ix, value=e)
    fb.op('JNotEq', a=ix, b=fi_c, offset='p1_lp')
    fb.op('EnumField', dst=cand, value=e, construct=fi, field=0)
    fb.op('JNull', reg=cand, offset='p1_lp')
    fb.op('JEq', a=cand, b=1, offset='p1_lp')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', cand), offset='p1_lp')
    fb.op('Mov', dst=che, src=b.call('ent.Faction.getResource', cand, heg_c))
    fb.op('JSLte', a=che, b=max_heg, offset='p1_rv')
    fb.op('Mov', dst=max_heg, src=che)
    fb.label('p1_rv')
    for rx in excl_all:
        fb.op('JEq', a=cand, b=rx, offset='p1_hit')
    fb.op('JAlways', offset='p1_lp')
    fb.label('p1_hit')
    fb.op('JSLte', a=che, b=top_heg, offset='p1_lp')
    fb.op('Mov', dst=top_heg, src=che)
    fb.op('JAlways', offset='p1_lp')
    fb.label('p1_dn')
    fb.op('JSGte', a=top_heg, b=zf, offset='p2_st')
    fb.op('Mov', dst=top_heg, src=max_heg)
    # Pass 2: pick highest-tier non-excluded living candidate (open votes desc, Hegemony asc)
    fb.label('p2_st')
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('p2_lp')
    fb.op('JSGte', a=i, b=n, offset='end')
    fb.op('Mov', dst=e, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, i), 'EResolutionChoice'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset='p2_lp')
    fb.op('EnumIndex', dst=ix, value=e)
    fb.op('JNotEq', a=ix, b=fi_c, offset='p2_lp')
    fb.op('EnumField', dst=cand, value=e, construct=fi, field=0)
    fb.op('JNull', reg=cand, offset='p2_lp')
    fb.op('JEq', a=cand, b=1, offset='p2_lp')
    for rx in excl_all:
        fb.op('JEq', a=cand, b=rx, offset='p2_lp')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', cand), offset='p2_lp')
    fb.op('Mov', dst=che, src=b.call('ent.Faction.getResource', cand, heg_c))
    fb.op('Mov', dst=tier, src=zi)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtPeace', 0, 1, cand), offset='p2_t1')
    fb.op('JSGte', a=che, b=top_heg, offset='p2_t1')
    fb.op('Mov', dst=tier, src=two)
    fb.op('JAlways', offset='p2_sc')
    fb.label('p2_t1')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', 0, 1, cand), offset='p2_sc')
    fb.op('Mov', dst=tier, src=one)
    fb.label('p2_sc')
    _open_votes(fb, b, cx, 2, facs, nf, e, ov)
    fb.op('JSGt', a=tier, b=best_tier, offset='p2_tk')
    fb.op('JSLt', a=tier, b=best_tier, offset='p2_lp')
    fb.op('JSGt', a=ov, b=best_votes, offset='p2_tk')
    fb.op('JSLt', a=ov, b=best_votes, offset='p2_lp')
    fb.op('JSGte', a=che, b=best_heg, offset='p2_lp')
    fb.label('p2_tk')
    fb.op('Mov', dst=best_tier, src=tier)
    fb.op('Mov', dst=best_votes, src=ov)
    fb.op('Mov', dst=best_heg, src=che)
    fb.op('Mov', dst=res, src=e)
    fb.op('JAlways', offset='p2_lp')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    fid = fb.build()
    helpers['charter_ally'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def emit_pick_charter_ally(fb, b, cx, helpers, st, fac, r, excl1, excl2, dst_ch, new_ids=None):
    """`dst_ch` (EResolutionChoice) = best non-excluded living charter ally on resolution `r` (Tier 2: truce partner
    weaker in Hegemony than top rival; Tier 1: not at war; Tier 0: other; ties by open votes desc then Hegemony asc);
    null when none qualifies. Backed by cached HL helper `helpers['charter_ally']`."""
    fid = _get_charter_ally_fn(cx, helpers, new_ids=new_ids)
    e1 = excl1 if excl1 is not None else _nul(fb, cx.t('ent.Faction'))
    e2 = excl2 if excl2 is not None else _nul(fb, cx.t('ent.Faction'))
    fb.op('CallN', dst=dst_ch, fun=fid, args=[st, fac, r, e1, e2])
