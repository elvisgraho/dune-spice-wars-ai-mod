"""Influence at the cap buys Standing: a Non-aggression Pact for a faction no charter admits (AI-POLICY "Standing pact";
GENERAL "Treaties"; rules/councilinv.py module doc).

The surplus charter buy (`emit_surplus_invest`) has nothing to buy while a faction's Standing is under the 250 every
non-Governor charter asks (data `eligibilityConds`), and Standing is not sold for Influence: killplan 77bcb093, Smugglers sat
at its 200 cap g2400-g3240 with Standing 224 / 237. A Non-aggression Pact (`ImproveRelations`) gives +4 Standing per council
while it stands and its price is Influence (150, decayed by the war's age to a floor), so the Influence above the floor the
surplus path keeps is spent there, and the charter buy fires when the Standing reaches 250.

`aimod_spact(mil, dt)` is a PROPOSER (rules/pairs.py: `aimod_pdec` decides, prices and sends; kind PK_STAND, lowest priority,
so no war proposal is forgone). Every SP_T s, for an AI of ours with a Landsraad seat (Fremen has none and no Standing) whose
Standing is under SP_GOAL and whose Influence is above the floor (the larger of the council / war / break reserve +
PANNEX_INF and CN_SURPLUS_KEEP x the cap, the same floor `emit_surplus_invest` keeps), it picks the cheapest `_pact_quote`
among the at-war factions that are none of: a FP_SKIP faction (treaties broken at no Landsraad cost), the leader our victory
response targets or a coalition member (`aimod_pstance` != none: their own pact producers), a faction we hold a siege on
(`psh`; a pact breaks it) or that besieges our structure (`pbs`: the break's case), one we hold a war decision on
(`pactkeep.war_intent`: dmz, guard, base-kill proposals and their wake records), one our own offer waits on (`pto`); and not
while a rally of ours stands (`rly`: a danger on our land, the at-war power around it is who we fight). It stops buying
once SP_MAX peace partners are held (a truce ends our wars on that pair), when the price does not fit above the floor, and
when Standing reaches SP_GOAL. It keeps the floor in map `spfl` for the dispatcher, which sends only when Influence covers the
quote plus that floor. Only the Influence above the floor is spent, so council ballots and charter clicks come first.
Not built here: selling the overflow for Solari (no pact partner, no buyer: partners exclude at-war factions; a Solari need
already takes Influence above the reserve as a give, rules/tradegoods.py `_pick_give`)."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.ballotviews import _faction_list
from rules.councilobj import inf_reserve
from rules.factions.common import has_councillor
from rules.govlane import gov_lane
from rules.infplan import emit_inf_floor
from rules.pairs import _pair_map, _pact_quote, propose, PK_STAND, SP_FLOOR
from rules.pactkeep import war_intent
from rules.vgate import vanilla_gate

SP_GOV_GOAL = 450        # Standing target when `gov_lane == 1` (Dune Governorship eligibility requirement)
SP_SKIP_CH_D = 80.0      # days: hard-skip Standing pact when candidate's CH_FINISH <= this (Economy victory enabled)
SP_SKIP_CH_SH = 0.20     # CHOAM share ratio: hard-skip Standing pact when candidate holds >= 20% (Economy victory enabled)
SP_SKIP_HEG_T = 3000.0   # s: past this game time, hard-skip any candidate leading us by >= SP_SKIP_HEG_LEAD Hegemony
SP_SKIP_HEG_LEAD = 1000.0  # Hegemony lead over us past SP_SKIP_HEG_T blocking voluntary Standing pact
SP_SKIP_ETA_D = 60.0     # days: hard-skip Standing pact when candidate's REAL_ETA <= this (any live victory contender)


def build_stand_pact(cx, helpers, stance):
    """aimod_spact(mil, dt): the Standing pact proposer (module doc). Fails safe: in a trap."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    f64, i32 = cx.t('f64'), cx.t('i32')
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=b.field(fac, 'aiController'), offset='end')  # a human buys by hand
    vanilla_gate(fb, b, fac, 'end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    t = fb.reg(f64)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _tick(fb, b, cx, t, SP_T, 'end')
    flm = _global_map(fb, b, cx, SP_FLOOR)
    b.call('haxe.ds.ObjectMap.remove', flm, fb.dyn(fac))  # rewritten below while the proposal holds
    fb.op('JFalse', cond=b.call('ent.Faction.hasAccessToLandsraad', fac), offset='end')
    # Zum Garon (+15% Army Power per Truce) values Truces for combat power even above SP_GOAL.
    garon = fb.reg(cx.t('bool'))
    has_councillor(fb, b, cx, fac, 'garon', garon)
    fb.op('JTrue', cond=garon, offset='sp_st_ok')
    sp_goal = fb.reg(f64)
    fb.op('Mov', dst=sp_goal, src=b.const('f64', SP_GOAL))
    gl = fb.reg(i32)
    gov_lane(fb, b, cx, helpers, fac, gl)
    fb.op('JEq', a=gl, b=b.const('i32', 0), offset='sp_gl_ok')
    fb.op('Mov', dst=sp_goal, src=b.const('f64', SP_GOV_GOAL))
    fb.label('sp_gl_ok')
    fb.op('JSGte', a=b.call('ent.Faction.getResource', fac, b.const('i32', CN_RES_STANDING)), b=sp_goal,
          offset='end')
    fb.label('sp_st_ok')
    # a rally of ours: the at-war power around our structure is who we fight
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(fac)), offset='end')
    # the floor: the Influence plan's (rules/infplan.py): reserves + the Annex price, or the keep share of the cap less the income
    # to the next council
    inf, cap, cv, fl, rs, q, cq, bq, icm = (fb.reg(f64) for _ in range(9))
    fb.op('Mov', dst=inf, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=cap, src=inf)
    mxi = b.call('ent.Faction.getMaxResStock', fac, fb.string('Influence'))
    fb.op('JNull', reg=mxi, offset='spnc')
    fb.op('SafeCast', dst=cv, src=mxi)
    fb.op('JSLte', a=cv, b=inf, offset='spnc')
    fb.op('Mov', dst=cap, src=cv)
    fb.label('spnc')
    inf_reserve(fb, b, cx, fac, rs)
    emit_inf_floor(fb, b, cx, fac, b.field(st, 'landsraad'), cap, rs, icm, fl)
    fb.op('JSLte', a=inf, b=fl, offset='end')  # nothing above the floor
    tm = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm, offset='end')
    facs, nf = _faction_list(fb, b, st, 'end')
    psh, pbs, pto = (_pair_map(fb, b, cx, n, fac) for n in ('psh', 'pbs', 'pto'))
    # Enabled victory routes (`ROUTES_RAW`, default 7 when absent) and public contender maps/limits (FoW-safe).
    rraw, rbit = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=rraw, src=b.const('i32', 7))
    rrv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), fb.dyn(st))
    fb.op('JNull', reg=rrv, offset='sp_rr')
    fb.op('SafeCast', dst=rraw, src=rrv)
    fb.label('sp_rr')
    fb.op('And', dst=rbit, a=rraw, b=b.const('i32', 2))
    mkt = b.field(st, 'choamMarket')
    chfinm = _global_map(fb, b, cx, CH_FINISH)
    etam = _global_map(fb, b, cx, bks.REAL_ETA)
    c_chsh = _ratio(fb, b, SP_SKIP_CH_SH)
    my_heg_lim = fb.reg(f64)
    fb.op('Add', dst=my_heg_lim, a=b.call('ent.Faction.getResource', fac, b.const('i32', 7)),
          b=b.const('f64', SP_SKIP_HEG_LEAD))
    bkl_f = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=bkl_f, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(st)), 'ent.Faction'))
    bkc_f = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=bkc_f, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkcand'), fb.dyn(st)), 'ent.Faction'))
    bx = fb.reg(cx.t('ent.Faction'))
    x = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=bx)
    fb.op('Mov', dst=bq, src=b.const('f64', 0))
    bcoop, xcoop = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=bcoop, value=False)
    i, np_, stc = (fb.reg(i32) for _ in range(3))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    fb.op('Mov', dst=np_, src=b.const('i32', 0))
    b.loop_head('spl')
    fb.op('JSGte', a=i, b=nf, offset='spd')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='spl')
    fb.op('JEq', a=x, b=fac, offset='spl')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='spl')  # eliminated
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset='spw')
    fb.op('Incr', dst=np_)  # a peace partner already
    fb.op('JAlways', offset='spl')
    fb.label('spw')
    for name in FP_SKIP:
        fb.op('JEq', a=b.call('String.__compare', b.field(x, 'kind'), fb.dyn(fb.string(name))), b=b.const('i32', 0),
              offset='spl')
    fb.op('Call2', dst=stc, fun=stance, arg0=fac, arg1=x)  # also rewrites the siege record `psh`
    fb.op('JNotEq', a=stc, b=b.const('i32', 0), offset='spl')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', psh, fb.dyn(x)), offset='spl')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', pbs, fb.dyn(x)), offset='spl')
    war_intent(fb, b, cx, fac, x, 'spwi', t)
    fb.op('JAlways', offset='spl')
    fb.label('spwi')
    _age(fb, b, cx, pto, x, t, 'spto', dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', PD_HOLD), offset='spl')  # our own offer still waits for its answer
    fb.label('spto')
    # Never trade away war capability against a live victory contender just for +4 Landsraad Standing
    # (mirrors peace.py:258-290 and bkill.py:861-904).
    fb.op('JEq', a=x, b=bkl_f, offset='spl')
    fb.op('JEq', a=x, b=bkc_f, offset='spl')
    fb.op('JEq', a=rbit, b=b.const('i32', 0), offset='sp_ch_ok')
    _map_val(fb, b, cx, chfinm, x, 'sp_chsh', dst=q)
    fb.op('JSLte', a=q, b=b.const('f64', SP_SKIP_CH_D), offset='spl')
    fb.label('sp_chsh')
    fb.op('JNull', reg=mkt, offset='sp_ch_ok')
    fb.op('Mov', dst=q, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, x))
    fb.op('JSGte', a=q, b=c_chsh, offset='spl')
    fb.label('sp_ch_ok')
    fb.op('Mov', dst=q, src=b.call('ent.Faction.getResource', x, b.const('i32', 7)))
    fb.op('JSGte', a=q, b=b.const('f64', bks.LATE_HEG), offset='spl')
    fb.op('JSLt', a=t, b=b.const('f64', SP_SKIP_HEG_T), offset='sp_heg_ok')
    fb.op('JSGte', a=q, b=my_heg_lim, offset='spl')
    fb.label('sp_heg_ok')
    _map_val(fb, b, cx, etam, x, 'sp_eta_ok', dst=q)
    fb.op('JSLte', a=q, b=b.const('f64', SP_SKIP_ETA_D), offset='spl')
    fb.label('sp_eta_ok')
    if 'trust_ok' in helpers:
        stok = fb.reg(cx.t('bool'))
        fb.op('Call3', dst=stok, fun=helpers['trust_ok'], arg0=fac, arg1=x, arg2=b.const('i32', 1))
        fb.op('JFalse', cond=stok, offset='spl')
    if 'pivot_state' in helpers:
        spiv = fb.reg(i32)
        fb.op('Call2', dst=spiv, fun=helpers['pivot_state'], arg0=fac, arg1=x)
        fb.op('JEq', a=spiv, b=b.const('i32', 1), offset='spl')
    fb.op('Mov', dst=cq, src=_pact_quote(fb, b, cx, tm, fac, x, False))
    fb.op('Bool', dst=xcoop, value=False)
    if 'coop_ally' in helpers:
        fb.op('Call2', dst=xcoop, fun=helpers['coop_ally'], arg0=fac, arg1=x)
    fb.op('JNull', reg=bx, offset='sptk')
    fb.op('JFalse', cond=xcoop, offset='sp_nc')
    fb.op('JFalse', cond=bcoop, offset='sptk')
    fb.op('JSGte', a=cq, b=bq, offset='spl')
    fb.op('JAlways', offset='sptk')
    fb.label('sp_nc')
    fb.op('JTrue', cond=bcoop, offset='spl')
    fb.op('JSGte', a=cq, b=bq, offset='spl')  # the cheapest quote
    fb.label('sptk')
    fb.op('Mov', dst=bx, src=x)
    fb.op('Mov', dst=bcoop, src=xcoop)
    fb.op('Mov', dst=bq, src=cq)
    fb.op('JAlways', offset='spl')
    fb.label('spd')
    fb.op('JNull', reg=bx, offset='end')
    sp_cap = fb.reg(i32)
    fb.op('Mov', dst=sp_cap, src=b.const('i32', SP_MAX))
    fb.op('JFalse', cond=garon, offset='sp_cap_ok')
    fb.op('Mov', dst=sp_cap, src=b.const('i32', SP_MAX + 1))
    fb.label('sp_cap_ok')
    fb.op('JSGte', a=np_, b=sp_cap, offset='end')
    fb.op('Sub', dst=q, a=inf, b=bq)
    fb.op('JSLt', a=q, b=fl, offset='end')  # the price does not fit above the floor
    b.call('haxe.ds.ObjectMap.set', flm, fb.dyn(fac), fb.dyn(fl))
    propose(fb, b, cx, fac, bx, PK_STAND, t)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
