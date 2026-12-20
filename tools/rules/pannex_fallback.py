"""Peaceful Annexation fallback of the siege launch gate (siege.py step 4; AI-POLICY "Peaceful Annexation where no army
reaches"). Split out of siege.py (size limit): the emitted code is unchanged."""
from rules.common import *  # noqa: F401,F403
from rules.bkstate import denial_need as bks_denial_need
from rules.annex.eligibility import emit_peace_block
from rules.pannexpolicy import _pannex_call, _pannex_holder, _pannex_ok


def emit_pannex_fallback(fb, b, cx, helpers, blocked, why, tgt, void):
    """Emitted in the launch wrapper `build_spacing` (this function's registers: 0 AIMilitary, 1 siege action kind, 2 the
    target) after the original launch. Returns (pdone, pwhy): pdone true = the ability was used (the caller returns),
    pwhy = why the ability was not used on the pick (rows `nolaunch` / `space`, field `pa`).
    """
    # 4. peaceful annex fallback (Atreides' PeacefullyAnnex ability): an Annex whose army launch above created no order
    # on the target (NoAvailableArmy / NotEnoughArmies / ArmyNotStrongEnough: Atreides' affordable Annexes ended
    # NoAvailableArmy x25 / stuck x21 while its armies held the Nundad standoff), or that was refused above, is done by
    # the ability when it can be used and `_pannex_ok` passes (>= PANNEX_MIN_VILLAGES villages, Influence >=
    # PANNEX_INF, village >= PANNEX_HOPS zones from our main base). It takes the pick when that is a neutral village
    # that passes, else the passing neutral village nearest our main base (killplan 052625: Atreides sat at 29.3k for
    # 1000 game s: the pick was Fremen's Tab-lab, which the ability cannot take; its only neutral pick, Qal-ur, ended
    # NotEnoughArmies three times, was dropped as `stuck` and never launched again, so nothing asked the ability
    # about any other village). Armies first: they annex for free, and peaceful-first spent the opening's scarce
    # Influence while armies idled; a pick that has an order of ours ends it. Not while the refusal is `auth` (a
    # pending Annex owes the Authority). Vanilla's own peaceful check (ResourceManager) rarely fires. Log `pannex`;
    # the refusal reason of the pick is the `pa` field of the `nolaunch` / `space` rows. The gauge gets Success after
    # vanilla's failure result (Annex has no onFailure blocks); the Ret comes after the trap (a jump out of it leaves
    # it installed).
    from rules.capcontest import _forecast_capture  # lazy: capcontest star-imports the chain that imports siege
    pdone = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=pdone, value=False)
    pwhy, cwhy = fb.reg(cx.t('String')), fb.reg(cx.t('String'))  # why the ability was not used on the pick / on a village
    fb.op('Null', dst=pwhy)
    fb.op('Null', dst=cwhy)
    gpa = fb.try_()
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='pa_no')
    pfac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=pfac, offset='pa_no')
    fb.op('JFalse', cond=blocked, offset='pa_nb')
    fb.op('JNotEq', a=b.call('String.__compare', why, fb.dyn(fb.string('auth'))), b=b.const('i32', 0), offset='pa_nb')
    fb.op('Mov', dst=pwhy, src=fb.string('auth'))
    fb.op('JAlways', offset='pa_no')
    fb.label('pa_nb')
    pse, pte = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=pse, src=tgt)
    fb.op('Mov', dst=pte, src=tgt)
    pinf = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=pinf, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=pfac, arg1=b.const('i32', RES_INFLUENCE))
    pords = b.field(b.field(b.field(0, 'controller'), 'aiOrders'), 'orders')
    fb.op('JNull', reg=pords, offset='pa_no')
    pk, pix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pk, src=b.field(pords, 'length'))
    b.loop_head('pa_o')
    fb.op('JSLte', a=pk, b=b.const('i32', 0), offset='pa_free')
    fb.op('Sub', dst=pk, a=pk, b=b.const('i32', 1))
    po = b.as_a(b.call('hl.types.ArrayObj.getDyn', pords, pk), 'logic.ai.AIOrder', 'pa_o')
    ptt = b.field(po, 'targetType')
    fb.op('JNull', reg=ptt, offset='pa_o')
    fb.op('EnumIndex', dst=pix, value=ptt)
    fb.op('JNotEq', a=pix, b=b.const('i32', T_STRUCT), offset='pa_o')
    fb.op('JEq', a=b.call('logic.ai.AIOrder.getTarget', po), b=pse, offset='pa_no')  # the armies went
    fb.op('JAlways', offset='pa_o')
    fb.label('pa_free')
    pabm = b.call('ent.Faction.get_abilities', pfac)
    fb.op('JNull', reg=pabm, offset='pa_no')
    _pannex_holder(fb, b, cx, pfac, 'pa_no')  # a faction without the ability is never asked (pa stays null, not `Invalid`)
    # candidates: the pick (pi -1), then every village of the state; one passing neutral village per pass, the pick at
    # once, else the one nearest our main base
    pbest, pcv = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=pbest)
    pbd, pdd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pbd, src=b.const('f64', 1 << 31))
    fb.op('Mov', dst=pdd, src=pbd)  # the pick reads no distance (it passes at once); set for the bcheck path
    pi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pi, src=b.const('i32', -1))
    pfc = fb.reg(cx.t('bool'))  # this candidate is a PUBLIC forecast capture of the leader of our plan (capcontest.public_slot_uid)
    fb.op('Bool', dst=pfc, value=False)
    pvl = b.field(_state(fb, b, cx), 'villages')
    fb.op('JNull', reg=pvl, offset='pa_no')
    b.loop_head('pa_loop')
    fb.op('Null', dst=cwhy)
    fb.op('Bool', dst=pfc, value=False)
    fb.op('JSGte', a=pi, b=b.const('i32', 0), offset='pa_vi')
    fb.op('Mov', dst=pse, src=tgt)
    fb.op('JAlways', offset='pa_cand')
    fb.label('pa_vi')
    fb.op('JSGte', a=pi, b=b.field(pvl, 'length'), offset='pa_pick')
    fb.op('Mov', dst=pcv, src=b.cast(b.call('hl.types.ArrayObj.getDyn', pvl, pi), 'ent.Entity'))
    fb.op('JNull', reg=pcv, offset='pa_next')
    fb.op('JEq', a=pcv, b=pte, offset='pa_next')  # the pick was the first candidate
    fb.op('Mov', dst=pse, src=pcv)
    fb.label('pa_cand')
    emit_peace_block(fb, b, cx, pse, 'pa_next', reason=cwhy, check_owner=True)  # neutral and unblocked before ranking / budget / engine call
    # a neutral village in the public slots of the leader of our plan (level >= 1) goes first: the ability takes no army, so it
    # draws none off the base kill, and a village that falls to our capture is not the leader's (killplan 082449: Rabnah / Za-iel
    # +1800 each went to the leader's own Peaceful Annex, 700+ from every member's land). Not nearer-first, the pick or not
    from rules.armyclaims import _bk_target  # lazy: armyclaims imports bkstate
    pld = _bk_target(fb, b, cx, pfac, 'pa_nfc')
    _forecast_capture(fb, b, cx, pld, pse, 'pa_nfc')
    fb.op('Bool', dst=pfc, value=True)
    fb.label('pa_nfc')
    fb.op('JTrue', cond=pfc, offset='pa_pok')
    fb.op('JSLt', a=pi, b=b.const('i32', 0), offset='pa_pok')
    fb.op('Mov', dst=pdd, src=_base_dist(fb, b, pse, pfac))
    fb.op('JSGte', a=pdd, b=pbd, offset='pa_next')  # a nearer one already passed
    fb.label('pa_pok')
    _pannex_ok(fb, b, cx, pfac, pse, 'pa_next', cwhy)  # villages, Influence, not next to our main base
    fb.op('Mov', dst=cwhy, src=fb.string('ord'))
    pck = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pck, src=b.field(pords, 'length'))
    b.loop_head('pa_co')
    fb.op('JSLte', a=pck, b=b.const('i32', 0), offset='pa_cf')
    fb.op('Sub', dst=pck, a=pck, b=b.const('i32', 1))
    pco = b.as_a(b.call('hl.types.ArrayObj.getDyn', pords, pck), 'logic.ai.AIOrder', 'pa_co')
    pct = b.field(pco, 'targetType')
    fb.op('JNull', reg=pct, offset='pa_co')
    fb.op('EnumIndex', dst=pix, value=pct)
    fb.op('JNotEq', a=pix, b=b.const('i32', T_STRUCT), offset='pa_co')
    fb.op('JEq', a=b.call('logic.ai.AIOrder.getTarget', pco), b=pse, offset='pa_next')  # armies are on it
    fb.op('JAlways', offset='pa_co')
    fb.label('pa_cf')
    pst = b.as_a(pse, 'ent.Structure', 'pa_next')
    fb.op('JNull', reg=pst, offset='pa_next')
    # a forecast capture is bought only from Authority above the foothold's reading (a fresh denial reading, `bkden`): the base attack
    # keeps its Authority; no reading, nothing held. The engine's own test below refuses a village already occupied (the leader's
    # Annex running) or devastated
    fb.op('JFalse', cond=pfc, offset='pa_dn')
    pdn = bks_denial_need(fb, b, cx, pfac, 'pa_dn')
    pau = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pau, src=b.call('ent.Faction.getResource', pfac, b.const('i32', RES_AUTHORITY)))
    fb.op('Sub', dst=pau, a=pau, b=_annex_cost(fb, b, cx, pst, pfac))
    fb.op('Mov', dst=cwhy, src=fb.string('den'))
    fb.op('JSLt', a=pau, b=pdn, offset='pa_next')
    fb.label('pa_dn')
    pres0 = _pannex_call(fb, b, cx, pabm, pst)  # EReason: Success or the refusal
    fb.op('Mov', dst=cwhy, src=fb.string('null'))
    fb.op('JNull', reg=pres0, offset='pa_next')
    pri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=pri, value=pres0)
    fb.op('Mov', dst=cwhy, src=b.call('$Std.string', fb.dyn(pres0)))
    fb.op('JNotEq', a=pri, b=b.const('i32', 1), offset='pa_next')
    fb.op('Mov', dst=pbest, src=pse)  # passes
    fb.op('JTrue', cond=pfc, offset='pa_use')  # a forecast capture: at once
    fb.op('JSLt', a=pi, b=b.const('i32', 0), offset='pa_use')  # the pick: at once
    fb.op('Mov', dst=pbd, src=pdd)
    fb.label('pa_next')
    # a forecast capture the ability could not take: one `pannex` row per village per 60 s, `r` = why (vil / inf / zone / hop / den /
    # ord, or the engine's refusal: occupied by the leader's Annex, Devastated)
    fb.op('JFalse', cond=pfc, offset='pa_nfl')
    _throttle(fb, b, cx, 'pfcrow', pse, 60, 'pa_nfl')
    _log_ev(fb, b, cx, helpers, 'pannex', [('f', fb.get(pfac, 'kind')), ('tgt', pse), ('inf', pinf), ('r', fb.dyn(cwhy)),
                                           ('for', pte)])
    fb.label('pa_nfl')
    fb.op('JSGte', a=pi, b=b.const('i32', 0), offset='pa_nx')
    fb.op('Mov', dst=pwhy, src=cwhy)  # the pick's own verdict (rows `nolaunch` / `space`, field `pa`)
    fb.label('pa_nx')
    fb.op('Incr', dst=pi)
    fb.op('JAlways', offset='pa_loop')
    fb.label('pa_pick')
    fb.op('JNull', reg=pbest, offset='pa_no')
    fb.label('pa_use')
    fb.op('Mov', dst=pse, src=pbest)
    pst2 = b.as_a(pse, 'ent.Structure', 'pa_no')
    fb.op('JNull', reg=pst2, offset='pa_no')
    pres = _pannex_call(fb, b, cx, pabm, pst2, True)
    _log_ev(fb, b, cx, helpers, 'pannex', [('f', fb.get(pfac, 'kind')), ('tgt', pse), ('inf', pinf), ('r', fb.dyn(pres)),
                                           ('for', pte)])
    pend = cx.fn('logic.ai.AIMilitary.onActionEnd')
    prt = cx.code.types[pend.type.value].definition.args[2].value
    prn = [c.name.resolve(cx.code) for c in cx.code.types[prt].definition.constructs]
    preason = fb.reg(prt)
    fb.op('MakeEnum', dst=preason, construct=prn.index('Success'), args=[])  # the gauge is satisfied (x0)
    pgk = b.call('logic.ai.AIMilitary.getMilitaryGaugeKindFromSiegeActionKind', 0, 1)
    fb.op('Call4', dst=void, fun=pend.findex.value, arg0=0, arg1=pgk, arg2=preason, arg3=3)
    fb.op('Bool', dst=pdone, value=True)
    fb.label('pa_no')
    fb.end_try(gpa)
    return pdone, pwhy
