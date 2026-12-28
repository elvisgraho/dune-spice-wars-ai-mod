"""Annex pick power drop (docs/AI-POLICY.md "Annex pick"): an enemy village our power cannot take now does not stay the pick while a
village we can take stays in the list.

Why (match 20261218-125938, Fremen g5032-6849, Authority at the 500 cap the whole time, 19 armies, 13-19 of them free): the
Annex scoring puts an enemy village first (Lardah, Tab-Al'nit, O-waz, Sadram: `ascore` s 310-800 against 56-103 for the payable
neutral Za-Al'esek / Tuoin, cost 190 / 171), vanilla's gauge fire draws it, the launch gate (rules/siege.py 1d: the forecast ratio
against SIEGE_FC_ENTER) refuses it (`sfc` fc 30-57 % of the bar's 100 %: ours 330-470k, theirs 0.6-1.3M), the gauge decays and
~26 g later the same village is drawn again. 40 refusals, 2 neutral launches. The unaffordable swap (annex/pick.py) never saw it:
the village WAS affordable, it was too strong. Vanilla keeps no memory of a refusal and scores nothing by what we can take.

What: before focus, goal weighting, and the valuation's top-3 swap, every candidate that is an enemy village (owner not us, not a main base) and whose
forecast ratio at the launch gate (`siege.emit_fc_ratio` / `emit_fc_bar`: the same two numbers the gate reads, joint press
included) is under the gate's bar leaves the map, when at least one other candidate stays (a neutral village, a main base, an enemy
village that passes, the pressed village, an external capture goal with `rev > 0`). With every candidate too strong the map stays as it is: the gate
refuses and the gauge decays as before, there is nothing better to pick. Taking leader territory stays preferred: a leader village
that passes the bar keeps its score (the 3x foothold, the leader weights), and it is re-read on every fire, so it is back in the
pick the pass our power covers it, with no timer and no memory (the reading is the gate's own). A base is never judged (the base
kill has its own gates); the pressed village and external steering goals (`goalfx.rev > 0`) stand, while autonomous `rev == 0`
`afocus` is NEVER exempt so an unlaunchable enemy village is dropped before focus & valuation. A village another faction we see besieges or occupies counts as too weak (the gate
refuses it, `space` why besieged: vanilla cancels a siege order on it).

A neutral village is judged the same way, at the same launch bar (the gate does not judge neutrals; join.py's step 4 refuses the force it
sizes below that bar): without it the pick kept a neutral village the launch refused or the keep cancelled on arrival (Harkonnen 140258:
Tuoin x7 at Authority 500 while Tab-Al'nit / Sablat / O-waz were payable). The keep's SIEGE_KEEP_BAR is the bar a running siege stays at,
not a launch's (164535: neutral launches at 0.75-0.9 lost armies).

Map `apw` (village -> the pass time it was weak): written in the first loop, read in the second, which removes the entries equal to
the pass time. Log `apower` (f, n dropped, ok = candidates that stay, tgt / fc% / bar of the last one dropped, kfc% = the best ratio among the judged ones that stay) per 30 s per
faction."""
from rules.common import *  # noqa: F401,F403
from rules.common import _annex_cost, _global_map, _log_ev, _state, _throttle, _uid
from rules.goals import _capture_focus
from rules.siegeforecast import (
    NEUTRAL_FC_T, emit_besieged, emit_fc_bar, emit_fc_ratio, emit_near_main_base, siege_window,
)


def build_power_drop(cx, helpers, new_ids):
    """aimod_pdrop(structures, faction, k, scores) -> void for rules/annex/scoring.py (see module doc): Annex only (kind = arg 2),
    drops the candidates of list reg 0 that the launch gate would refuse for power while another one stays."""
    orig = cx.fn('logic.ai.$HScoring.structures')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, [args[0], args[1], args[2], ft.ret.value], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    res = 3
    fac = 1
    done = 'end'
    guard = fb.try_()
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=done)
    for r_ in (0, 1, 3):
        fb.op('JNull', reg=r_, offset=done)
    n = b.field(0, 'length')
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    apw = _global_map(fb, b, cx, 'apw')
    prs = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spv'), fb.dyn(fac))  # the director's pressed village stands
    fxu = fb.reg(cx.t('i32'))  # external capture goal's village uid (rev > 0; -1: none): stands; autonomous rev==0 afocus is NOT exempt
    fb.op('Mov', dst=fxu, src=b.const('i32', -1))
    nfx = _uid('pwf')
    _fx, fxt, fxrev = _capture_focus(fb, b, cx, fac, nfx)
    fb.op('JSLte', a=fxrev, b=b.const('i32', 0), offset=nfx)
    fb.op('Mov', dst=fxu, src=fxt)
    fb.label(nfx)
    i, strong, weak = (fb.reg(cx.t('i32')) for _ in range(3))
    for r_ in (i, strong, weak):
        fb.op('Mov', dst=r_, src=b.const('i32', 0))
    se = fb.reg(cx.t('ent.Entity'))
    fct, fcr, fcbar, fco, fcth = (fb.reg(cx.t('f64')) for _ in range(5))
    lastr, lastb, sc = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    last = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=last)
    fb.op('Mov', dst=lastr, src=b.const('f64', 0))   # set on every path: the row reads them after the weak count, which bcheck cannot tie to the write
    fb.op('Mov', dst=lastb, src=b.const('f64', 0))
    fb.op('Mov', dst=fct, src=b.const('f64', siege_window('Annex')))
    fpt, bestk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # the pool's time limit; the best forecast ratio among the judged candidates that stay
    fb.op('Mov', dst=bestk, src=b.const('f64', 0))
    head, st_, p2, nbs, wk = _uid('pwh'), _uid('pws'), _uid('pw2'), _uid('pwb'), _uid('pwk')
    b.loop_head(head)
    fb.op('JSGte', a=i, b=n, offset=p2)
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=head)
    fb.op('Mov', dst=se, src=s)
    sv = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(se))
    fb.op('JNull', reg=sv, offset=head)  # not scored: no candidate
    fb.op('SafeCast', dst=sc, src=sv)
    fb.op('JSLte', a=sc, b=b.const('f64', 0), offset=head)  # scored 0 or less: vanilla never draws it, it keeps nothing
    fb.op('JEq', a=fb.dyn(se), b=prs, offset=st_)
    fb.op('JEq', a=b.cast(fb.get(se, '__uid'), 'i32'), b=fxu, offset=st_)
    ow = b.call('ent.Entity.get_owner', se)
    # a NEUTRAL village is judged too, at the launch bar (emit_fc_bar, as join.py's step 4 refuses it): a siege the keep
    # cancels on arrival, or a launch below the bar that loses its armies (match 164535; match 20261218-140258: Harkonnen's 7 Annexes of Tuoin at 500 Authority, `sinc` fc 43-61, Smugglers' at fc 65;
    # the launch gate does not judge neutrals) must not stay the pick while another village is payable
    fb.op('Mov', dst=fct, src=b.const('f64', siege_window('Annex')))
    fb.op('Mov', dst=fpt, src=fct)
    fb.op('JNull', reg=ow, offset='pw_neu')
    fb.op('JEq', a=ow, b=fac, offset=st_)
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset=st_)  # the base kill has its own gates
    # besieged by another faction we see: the gate refuses it (`space` why besieged, vanilla cancels the order): weak, whatever the power
    emit_besieged(fb, b, cx, fac, s, nbs)
    fb.op('Mov', dst=fcr, src=b.const('f64', 0))
    fb.op('Mov', dst=fcbar, src=b.const('f64', 0))
    fb.op('JAlways', offset=wk)
    fb.label(nbs)
    emit_fc_bar(fb, b, cx, fac, None, fcbar)
    fb.op('JAlways', offset='pw_fc')
    fb.label('pw_neu')
    # Never drop a 0-Authority neutral village within 1-hop / SIEGE_BORDER_R (230u) of an active own Main Base
    pw_nf = _uid('pwnf')
    fb.op('JNull', reg=b.field(s, 'siege'), offset=pw_nf)
    pw_ac = _annex_cost(fb, b, cx, s, fac)
    fb.op('JSGt', a=pw_ac, b=b.const('f64', 0), offset=pw_nf)
    emit_near_main_base(fb, b, cx, fac, se, st_)
    fb.label(pw_nf)
    emit_fc_bar(fb, b, cx, fac, None, fcbar)
    fb.op('Mov', dst=fct, src=b.const('f64', NEUTRAL_FC_T))  # the launch's window (siege-join JOIN_FC_T), not the enemy Annex's 180 s
    # our side: every army the launch can field, at any distance (siege-join step 2a tops up from the supply-checked idle list with no radius;
    # the pool's eta <= window read refused neutrals the launch would field); the forecast counts a given pool in full
    fb.op('Mov', dst=fpt, src=b.const('f64', 1 << 30))
    fb.label('pw_fc')
    emit_fc_ratio(fb, b, cx, helpers, fac, se, fct, fcr, fco, fcth, st_, pool_t=fpt)  # no reading: it stays
    fb.op('JSGte', a=fcr, b=fcbar, offset='pw_kj')
    fb.label(wk)
    b.call('haxe.ds.ObjectMap.set', apw, fb.dyn(se), fb.dyn(now))
    fb.op('Incr', dst=weak)
    fb.op('Mov', dst=last, src=se)
    fb.op('Mov', dst=lastr, src=fcr)
    fb.op('Mov', dst=lastb, src=fcbar)
    fb.op('JAlways', offset=head)
    fb.label('pw_kj')  # judged and kept: the best ratio among them (the row's `kfc%`)
    fb.op('JSLte', a=fcr, b=bestk, offset=st_)
    fb.op('Mov', dst=bestk, src=fcr)
    fb.label(st_)
    fb.op('Incr', dst=strong)
    fb.op('JAlways', offset=head)
    fb.label(p2)
    fb.op('JSLte', a=weak, b=b.const('i32', 0), offset=done)
    fb.op('JSLte', a=strong, b=b.const('i32', 0), offset=done)  # all too strong: nothing better to pick, the gate decays as before
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    h2, nx = _uid('pwg'), _uid('pwn')
    b.loop_head(h2)
    fb.op('JSGte', a=i, b=n, offset=nx)
    e2 = b.call('hl.types.ArrayObj.getDyn', 0, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e2, offset=h2)
    wv = b.call('haxe.ds.ObjectMap.get', apw, e2)
    fb.op('JNull', reg=wv, offset=h2)
    wt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=wt, src=wv)
    fb.op('JSLt', a=wt, b=now, offset=h2)  # weak in an earlier pass: judged again only when this pass reads it weak
    b.call('haxe.ds.ObjectMap.remove', res, e2)
    fb.op('JAlways', offset=h2)
    fb.label(nx)
    _throttle(fb, b, cx, 'apower', fac, 30, done)
    _log_ev(fb, b, cx, helpers, 'apower', [('f', fb.get(fac, 'kind')), ('n', fb.dyn(weak)), ('ok', fb.dyn(strong)),
                                           ('tgt', last), ('fc%', lastr), ('bar', lastb), ('kfc%', bestk)])
    fb.label(done)
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid
