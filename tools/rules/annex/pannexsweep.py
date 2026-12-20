"""Peaceful Annexation sweep (docs/AI-POLICY.md "Peaceful Annexation where no army reaches"): every neutral village of the state that
vanilla's Annex list does not carry is offered to the ability on every Annex scan pass, the pick or not.

Why (match 20261218-125938, Atreides, Authority above the ability's price for g5080-5450 and g7200-7500, Influence 550-650): the
ability was asked about a village only by (a) siege.py step 4 after the gauge's pick ended without an order, (b) annex/pannexreach.py
for a candidate of vanilla's own list that no army reaches (the drop, and the capture focus), (c) vanilla's checkPeacefulAnnexation
(a `getSiegeableVillages` list as well). All three start from vanilla's list or its pick, which keeps only villages within the
supply reach of our land with no Devastated trait and gives the gauge a fire only when its own Annex is payable. A neutral village
outside that list had no way in: Authority stood at 200-330 for ~370 g (Mim-kus: no `acand` row of ours until its Peaceful Annexation
at g5476, which came as the pick), and the leader's finish forecast (`vheg` `u2` / `u3` Gur-nun / Nunin, `pk` 0, `c1` 1-3 d for 57
rows) named villages the ability was never asked about. The ability needs no army and no supply, so the list's reach filter says
nothing about it.

What: after the candidate pass (annex/scoring.py), for a faction that holds the ability, every state village with no owner that vanilla's
candidate array does not carry goes through `emit_pannex_reach` (the same tests as the drop: `_pannex_ok` with `noreach` = 50 Influence floor
over the council reserve and no village count, no order of ours on it, the engine's own `checkUseAbilityOn`, then `useAbilityOn`).
A village in the array is left to the gauge, the focus and the drop (armies first: they annex a neutral village for less Authority and
no Influence). One village per pass. A refusal is logged as `pannex` (`r` = the failed test or the engine's refusal: Devastated,
occupied, MissingResources), once per village per 60 s, so a neutral village the ability cannot take says why.
"""
from rules.common import *  # noqa: F401,F403
from rules.common import _log_ev, _state, _throttle, _uid
from rules.annex.pannexreach import emit_pannex_reach
from rules.pannexpolicy import _pannex_holder


def emit_pannex_sweep(fb, b, cx, helpers):
    """Emitted in the Annex scoring wrapper after the candidate pass (faction = reg 1, siege action kind = reg 2, reg 0 = vanilla's
    candidate array, never edited: the wrapper's drops act on the score map). Falls through to the label after it."""
    done, lp, inl = _uid('sws'), _uid('swl'), _uid('swi')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=done)
    fb.op('JNull', reg=b.call('ent.Faction.get_abilities', 1), offset=done)
    _pannex_holder(fb, b, cx, 1, done)  # a faction without the ability is never swept
    pvl = b.field(_state(fb, b, cx), 'villages')
    fb.op('JNull', reg=pvl, offset=done)
    used = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=used, value=False)
    pw = fb.reg(cx.t('String'))
    fb.op('Null', dst=pw)
    pi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pi, src=b.const('i32', 0))
    se = fb.reg(cx.t('ent.Entity'))
    none = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=none)
    b.loop_head(lp)
    fb.op('JTrue', cond=used, offset=done)
    fb.op('JSGte', a=pi, b=b.field(pvl, 'length'), offset=done)
    fb.op('Mov', dst=se, src=b.cast(b.call('hl.types.ArrayObj.getDyn', pvl, pi), 'ent.Entity'))
    fb.op('Incr', dst=pi)
    fb.op('JNull', reg=se, offset=lp)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', se), offset=lp)
    # vanilla's list carries it: the gauge, the focus and the drop judge it (a village the wrapper dropped for a block / retry stays theirs)
    pj, plen = fb.reg(cx.t('i32')), b.field(0, 'length')
    fb.op('Mov', dst=pj, src=b.const('i32', 0))
    b.loop_head(inl)
    fb.op('JSGte', a=pj, b=plen, offset=inl + 'd')
    fb.op('JEq', a=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, pj), 'ent.Entity'), b=se, offset=lp)
    fb.op('Incr', dst=pj)
    fb.op('JAlways', offset=inl)
    fb.label(inl + 'd')
    fb.op('Null', dst=pw)
    emit_pannex_reach(fb, b, cx, helpers, se, used, pw)
    fb.op('JNull', reg=pw, offset=lp)
    fb.op('JTrue', cond=used, offset=lp)
    _throttle(fb, b, cx, 'pswrow', se, 60, lp)
    inf = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=inf, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=1, arg1=b.const('i32', RES_INFLUENCE))
    _log_ev(fb, b, cx, helpers, 'pannex', [('f', fb.get(1, 'kind')), ('tgt', se), ('inf', inf), ('r', fb.dyn(pw)), ('for', none)])
    fb.op('JAlways', offset=lp)
    fb.label(done)
