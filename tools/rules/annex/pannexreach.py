"""Peaceful Annexation for an Annex candidate no army reaches (annex/scoring.py `areach` drop; AI-POLICY "Peaceful
Annexation where no army reaches"). Runs for every candidate no army reaches on a pass after a failed launch (the drop), and
on any pass for the faction's capture focus alone (nothing is dropped then). Split out of scoring.py (size limit): the emitted code is unchanged."""
from rules.common import *  # noqa: F401,F403
from rules.annex.eligibility import emit_peace_block
from rules.pannexpolicy import _pannex_call, _pannex_holder, _pannex_ok


def emit_pannex_reach(fb, b, cx, helpers, rke, rkused, rkpw):
    """Emitted at the drop of Entity register `rke` (a candidate no army reaches) by the scoring wrapper (faction = reg 1,
    siege action kind = reg 2): a neutral Annex candidate gets the Peaceful Annexation (one per pass: `rkused`; `rkpw`
    = the refusal, row `areach` field `pa`). Falls through to the label after it; the caller removes the candidate."""
    # a NEUTRAL Annex candidate no army reaches is what the Peaceful Annexation is for (Atreides, no army needed): one
    # per pass, when the ability is usable and `_pannex_ok` passes (killplan 052625: Qal-ur / Aldalus / Yanit were
    # dropped here for 1000 game s while Atreides held 29.3k with Authority 300-500 and Influence 200-490; the
    # siege.py fallback only ever asked the ability about the gauge's pick). Logs `pannex` (the same row as that fallback)
    rkn = _uid('rkp')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=rkn + 'x')
    fb.op('JTrue', cond=rkused, offset=rkn + 'x')
    gpr = fb.try_()
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', rke), offset=rkn)
    rkab = b.call('ent.Faction.get_abilities', 1)
    fb.op('JNull', reg=rkab, offset=rkn)
    _pannex_holder(fb, b, cx, 1, rkn)  # only a faction with the ability is asked: the others log no `pa` (not `Invalid`)
    emit_peace_block(fb, b, cx, rke, rkn, reason=rkpw, check_owner=False)  # owner checked above; skip _pannex_ok/checkUseAbilityOn on blocked targets
    _pannex_ok(fb, b, cx, 1, rke, rkn, rkpw, noreach=True)  # sets rkpw (row `areach`, field `pa`) to the failed test
    fb.op('Mov', dst=rkpw, src=fb.string('ord'))
    rkst = b.as_a(rke, 'ent.Structure', rkn)
    fb.op('JNull', reg=rkst, offset=rkn)
    rkords = b.field(b.field(b.field(1, 'aiController'), 'aiOrders'), 'orders')
    fb.op('JNull', reg=rkords, offset=rkn)
    rkq, rkx = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rkq, src=b.field(rkords, 'length'))
    b.loop_head(rkn + 'o')
    fb.op('JSLte', a=rkq, b=b.const('i32', 0), offset=rkn + 'f')
    fb.op('Sub', dst=rkq, a=rkq, b=b.const('i32', 1))
    rko = b.as_a(b.call('hl.types.ArrayObj.getDyn', rkords, rkq), 'logic.ai.AIOrder', rkn + 'o')
    rkt = b.field(rko, 'targetType')
    fb.op('JNull', reg=rkt, offset=rkn + 'o')
    fb.op('EnumIndex', dst=rkx, value=rkt)
    fb.op('JNotEq', a=rkx, b=b.const('i32', T_STRUCT), offset=rkn + 'o')
    fb.op('JEq', a=b.call('logic.ai.AIOrder.getTarget', rko), b=rke, offset=rkn)  # armies are on it
    fb.op('JAlways', offset=rkn + 'o')
    fb.label(rkn + 'f')
    rkc = _pannex_call(fb, b, cx, rkab, rkst)
    fb.op('Mov', dst=rkpw, src=fb.string('null'))
    fb.op('JNull', reg=rkc, offset=rkn)
    rkci = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=rkci, value=rkc)
    fb.op('Mov', dst=rkpw, src=b.call('$Std.string', fb.dyn(rkc)))  # the engine's refusal (EReason) or Success
    fb.op('JNotEq', a=rkci, b=b.const('i32', 1), offset=rkn)  # not Success
    rkinf = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=rkinf, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=1,
          arg1=b.const('i32', RES_INFLUENCE))
    rkr = _pannex_call(fb, b, cx, rkab, rkst, True)
    rknone = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=rknone)
    _log_ev(fb, b, cx, helpers, 'pannex', [('f', fb.get(1, 'kind')), ('tgt', rke), ('inf', rkinf), ('r', fb.dyn(rkr)),
                                           ('for', rknone)])
    fb.op('Bool', dst=rkused, value=True)
    fb.label(rkn)
    fb.end_try(gpr)
    fb.label(rkn + 'x')
