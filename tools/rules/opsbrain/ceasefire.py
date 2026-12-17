"""Atreides Cease Fire (MCeaseFire, zone attribute NoFight 626, 90 s; REVERSING "Cease Fire"): two casts on our own land.
2) a village of ours being captured (an occupation, never a Pillage) with no relief that wins: `opcf` judges it (20 s per village).
2b) our own main base razed: its life ratio under OPS_CFB_LIFE, an enemy force of at least RALLY_MIN_H near it and the battle
forecast there below OPS_CF_HOPE. The base's zone then takes no damage and no army or gun fights in it for the 90 s, the
time for the defenders to walk in or be re-recruited. Row `opcast` op MCeaseFire why defend (village) / base (main base).
"""
from rules.common import *  # noqa: F401,F403


def _ceasefire(fb, b, cx, helpers, o_, lst, fac, state, threat, local, nul_arr, casted, is_kind, k, s, se, z, hpow,
               atb_nofight, atb_opblock, fc_t):
    """Emit sections 2 / 2b of the ops tick: sets `casted` on a cast (the caller jumps to its end on it)."""
    # ---- 2 ceasefire (Atreides): our village being captured, no relief that wins
    g = fb.try_()
    is_kind('Atreides', 'c_end')
    mc = o_.held(lst, 'MCeaseFire', 'c_end')
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset='c_end')
    fb.op('Mov', dst=k, src=b.field(sts, 'length'))
    b.loop_head('c_s')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='c_end')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    fb.op('Mov', dst=s, src=b.cast(b.call('hl.types.ArrayObj.getDyn', sts, k), 'ent.Structure'))
    fb.op('JNull', reg=s, offset='c_s')
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset='c_s')
    bf = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=bf, src=b.field(sg, 'besiegingFaction'))
    fb.op('JNotNull', reg=bf, offset='c_bf')
    fb.op('Mov', dst=bf, src=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg))
    fb.op('JNull', reg=bf, offset='c_s')
    fb.label('c_bf')
    fb.op('JEq', a=bf, b=fac, offset='c_s')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, bf), offset='c_s')
    # only an occupation under way, never a Pillage (user): the militia fight and a pillage aren't worth it; and
    # delayed to OPS_CF_MIN progress (user): the attacker commits and spends first (both casts of match 2026-10-04
    # 14:2x went out at progress 0)
    cak = b.call('ent.comp.SiegeComponent.getOccupationActionKind', sg)
    fb.op('JNull', reg=cak, offset='c_s')
    fb.op('JEq', a=b.call('String.__compare', cak, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset='c_s')
    pr = b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg)
    fb.op('JSLt', a=pr, b=_ratio(fb, b, OPS_CF_MIN), offset='c_s')
    fb.op('JSGte', a=pr, b=_ratio(fb, b, OPS_LATE), offset='c_s')
    fb.op('Mov', dst=se, src=s)
    fb.op('Mov', dst=z, src=b.call('ent.Entity.get_zone', se))
    fb.op('JNull', reg=z, offset='c_s')
    o_.attr(z, atb_nofight, 'c_s')
    o_.attr(z, atb_opblock, 'c_s')
    fb.op('Call3', dst=hpow, fun=threat, arg0=fac, arg1=se, arg2=local)
    # can we hold it: the battle forecast (the shared measure, rules/forecast.py; was aimod_own within RALLY_R +
    # our cover vs aimod_threat within LOCAL)
    ofc = fb.reg(cx.t('f64'))
    ofa = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ofa, value=False)
    fb.op('CallN', dst=ofc, fun=helpers['forecast'], args=[fac, se, b.const('f64', fc_t), ofa, nul_arr])
    # `opcf` (20 s per village): a capture of ours the trigger judged (why no Cease Fire)
    _throttle(fb, b, cx, 'opcf', se, 20, 'c_nl')
    _log_ev(fb, b, cx, helpers, 'opcf', [('f', fb.get(fac, 'kind')), ('s', se), ('pr%', pr), ('fc%', ofc),
                                         ('H', hpow)])
    fb.label('c_nl')
    fb.op('JSLt', a=hpow, b=b.const('f64', RALLY_MIN_H), offset='c_s')
    fb.op('JSGte', a=ofc, b=_ratio(fb, b, OPS_CF_HOPE), offset='c_s')
    o_.cast('MCeaseFire', mc, 'defend', 'c_s', zone=z, extra=[('s', se), ('fc%', ofc), ('H', hpow), ('pr%', pr)])
    fb.op('Bool', dst=casted, value=True)
    fb.label('c_end')
    fb.end_try(g)
    fb.op('JTrue', cond=casted, offset='end')

    # ---- 2b ceasefire on our own main base: razed (its life under OPS_CFB_LIFE, an enemy force of at least RALLY_MIN_H
    # near it) and the battle forecast at the base says we do not hold it. NoFight on the base's zone makes the base
    # unattackable and stops every army and gun there for OPS_DUR (REVERSING "Cease Fire"): the defenders walk in or
    # are re-recruited meanwhile. A base at full life is never cast on (the life bar), nor one nobody is hitting (hpow)
    g = fb.try_()
    is_kind('Atreides', 'cb_end')
    mc = o_.held(lst, 'MCeaseFire', 'cb_end')
    mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb, offset='cb_end')
    fb.op('Mov', dst=se, src=mb)
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', se), b=_ratio(fb, b, OPS_CFB_LIFE), offset='cb_end')
    fb.op('Mov', dst=z, src=b.call('ent.Entity.get_zone', se))
    fb.op('JNull', reg=z, offset='cb_end')
    o_.attr(z, atb_nofight, 'cb_end')
    o_.attr(z, atb_opblock, 'cb_end')
    fb.op('Call3', dst=hpow, fun=threat, arg0=fac, arg1=se, arg2=local)
    fb.op('JSLt', a=hpow, b=b.const('f64', RALLY_MIN_H), offset='cb_end')
    ofc = fb.reg(cx.t('f64'))
    ofa = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ofa, value=False)
    fb.op('CallN', dst=ofc, fun=helpers['forecast'], args=[fac, se, b.const('f64', fc_t), ofa, nul_arr])
    fb.op('JSGte', a=ofc, b=_ratio(fb, b, OPS_CF_HOPE), offset='cb_end')
    o_.cast('MCeaseFire', mc, 'base', 'cb_end', zone=z, extra=[('s', se), ('fc%', ofc), ('H', hpow)])
    fb.op('Bool', dst=casted, value=True)
    fb.label('cb_end')
    fb.end_try(g)
    fb.op('JTrue', cond=casted, offset='end')
