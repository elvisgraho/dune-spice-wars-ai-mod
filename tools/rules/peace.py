"""Peace gate (AI-POLICY §3b, part 1): don't sell a winning siege for a peace treaty.

Vanilla accepts an offer from F by trade value alone (AIController.tradeRequestReceived; only desiredStatus 2 refuses
ImproveRelations), and every new Breakable treaty cancels each order targeting either party
(AIOrders.onEvent(OnNewTreaty)); at peace the siege can't go on anyway. So an enemy that is losing a village to our
Annex / Pillage can buy it back with a cheap offer mid-capture, and since `raid` pillages at-war owners' villages,
the victim is exactly the faction that offers.

Gate (wraps the single call site of tradeRequestReceived: the ai-log tracer when it traces it, else
AIController.callActionFunction): an offer whose sender is at war with us and that carries at least one treaty
(a pure resource trade creates none and cancels nothing) gets the pair's stance (rules/pairs.py `aimod_pstance`, the
reading the pair decision acts on too): the leader our victory response targets is refused; a coalition member's offer
is confirmed (confirmTrade, vanilla's value judgement skipped) only when it is exactly the intended pact: one
ImproveRelations on each side (a bilateral treaty is on both sides: TradeManager.addTreaty pushes it onto the other
side unless HDiplomacy.isTreatyOneWay, so the one pact counts `nt` 2) and no resources or agents either way; any other
bundle, third treaty or kind takes the path below, so vanilla's value judgement and its upkeep-trait refusal apply.
Protect our direct occupations and Military orders in Engage or Action against the sender. Only a siege by that
sender on our own territory can justify a defensive exception. Mark the response consumed before confirm / refuse
so an error inside it never replays vanilla. Treaties are counted on both sides of the deal (sendRes and receiveRes; rows dsend / dans / dtrt,
rules/dipobs.py, give the terms). Logs `peace` act=refuse with the sender, the protected target (`tgt`) and the held order's siege action and phase (`sa`, `ph`), or why
leader, and act=accept why coalition. The leader's own offer is confirmed too (`why peel`) when it is exactly the pact, we hold no
siege on it, another faction is still publicly at war with it and its real finish is farther than PEEL_ETA days and it is below LATE_HEG x LATE_KEEP hegemony
(AI-POLICY "Own base under a coalition"): the besieged leader's way to peel a member off a coalition that is not committed to the kill.
"""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.factions.hooks import (
    emit_dmz_power_ratio, emit_has_force_peace_councillor, emit_has_truce_power_councillor,
)
from rules.vgate import vanilla_gate
from rules.bkstate import (CAMP_BASE, REAL_ETA, ETA_MAX, LEADER, V_TGT, V_TGT2, plan_level_below, raw_routes)
from rules.pairs import (_pair_map, _plan_hold, _reasons, invalid_reason, propose, _pact_quote,
                         ST_LEADER, ST_PARTNER, PK_FORCE, PK_BREAK, ENGAGE)
from rules.dmz import DMZ_OBS_FRESH
from rules.earlybully import emit_bully_tgt
from rules.contender import CONT_CONSOL, CONT_INCOMING, build_contender_veto, emit_crisis_coalition_ok
from rules.peacepledge import emit_peace_preapproved
from rules.reputation import build_border_staged, build_real_war_ally
from rules.stratframe import CF_CHOAM_SH, emit_is_contender

PEACE_CHOAM_MIN = 0.20  # sender CHOAM share ratio (>= 20%) triggering CHOAM-racer peace refusal (Economy enabled)
PEACE_CHOAM_D = 80.0    # days: sender CHOAM finish ETA <= this triggers CHOAM-racer peace refusal (= ETA_Q / PEEL_ETA)
PEACE_GOV_D = 80.0      # days: sender Governor finish ETA <= this triggers Political-racer peace refusal (= ETA_Q)
PEACE_HEG_T = 3000.0    # s: past this game time, refuse voluntary truce from Hegemony leader leading us by >= PEACE_HEG_LEAD
PEACE_HEG_LEAD = 1000.0 # Hegemony lead over us (combined with top rival Hegemony) refusing voluntary truce
BREAK_EXIST_HP = 0.95   # MainBase lifeRatio below which a last-base siege counts as losing HP (existential PK_BREAK)
LETHAL_BASE_HP = 0.60   # MainBase lifeRatio below which a leader/racer siege may bypass peace refusal (no 1-unit pokes)
COAL_FIN_CHOAM = 0.35   # CHOAM share ratio at/above which a coalition partner counts as an imminent solo finisher
COAL_FIN_ETA_D = 15.0   # days: REAL_ETA at/below which a coalition partner counts as an imminent solo finisher


def _main_base_siege_counts(fb, b, cx, fac, state, out_tot, out_unb, out_dmg):
    """Count living MainBases owned by `fac`: `out_tot` (i32), `out_unb` (i32, unbesieged by at-war enemies),
    and `out_dmg` (bool, True if any besieged living MainBase has `lifeRatio < BREAK_EXIST_HP`)."""
    u = _uid('mbc')
    zi = b.const('i32', 0)
    fb.op('Mov', dst=out_tot, src=zi)
    fb.op('Mov', dst=out_unb, src=zi)
    fb.op('Bool', dst=out_dmg, value=False)
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=u + 'dn')
    k, se = fb.reg(cx.t('i32')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(u + 'lp')
    fb.op('JSGte', a=k, b=b.field(sts, 'length'), offset=u + 'dn')
    raw = b.call('hl.types.ArrayObj.getDyn', sts, k)
    fb.op('Incr', dst=k)
    s = b.as_a(raw, 'ent.Structure', u + 'lp')
    fb.op('Mov', dst=se, src=s)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset=u + 'lp')
    z = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=z, offset=u + 'lp')
    fb.op('JNotEq', a=b.field(z, 'owner'), b=fac, offset=u + 'lp')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', s), offset=u + 'lp')
    fb.op('Incr', dst=out_tot)
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset=u + 'sf')
    bf = b.field(sg, 'besiegingFaction')
    fb.op('JNull', reg=bf, offset=u + 'sf')
    fb.op('JEq', a=bf, b=fac, offset=u + 'sf')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, bf), offset=u + 'sf')
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', se), b=_ratio(fb, b, BREAK_EXIST_HP), offset=u + 'lp')
    fb.op('Bool', dst=out_dmg, value=True)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'sf')
    fb.op('Incr', dst=out_unb)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'dn')


def _lethal_base_siege(fb, b, cx, fac, sender, yes):
    """Jump to `yes` only when `sender` is besieging our Main Base (`pbs[sender]` is a MainBase) AND its
    `lifeRatio < LETHAL_BASE_HP` (0.60). A frontier village poke or a light scratch on the Main Base must never
    bypass leader/racer peace refusal."""
    u = _uid('lbs')
    pbsv = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'pbs', fac), fb.dyn(sender))
    fb.op('JNull', reg=pbsv, offset=u + 'no')
    s = b.cast(pbsv, 'ent.Structure')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', s), offset=u + 'no')
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=s)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', se), b=_ratio(fb, b, LETHAL_BASE_HP), offset=yes)
    fb.label(u + 'no')


def build_peace_gate(cx, helpers, stance, new_ids):
    """Redirect the call site of AIController.tradeRequestReceived to the gate (see module doc)."""
    orig = cx.fn('logic.ai.AIController.tradeRequestReceived')
    tid = orig.findex.value
    args = [a.value for a in cx.code.types[orig.type.value].definition.args]
    ret_t = cx.code.types[orig.type.value].definition.ret.value
    fb = FB(cx, args, ret_t, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ret_t)
    # A confirm/refusal may throw after changing the trade. Never replay it or return an unset EReason.
    invalid_reason(fb, cx, res)
    done = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=done, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    vanilla_gate(fb, b, fac, 'end')  # rules/vgate.py: a vanilla faction takes every offer by trade value
    # the offer: Type.enumParameters(alert.fkind)[0] = {sendRes: {object, treaties}, ...}
    params = b.call('$Type.enumParameters', b.field(1, 'fkind'))
    fb.op('JNull', reg=params, offset='end')
    fb.op('JSLte', a=b.call('hl.types.ArrayDyn.get_length', params), b=b.const('i32', 0), offset='end')
    trade = b.call('hl.types.ArrayDyn.getDyn', params, b.const('i32', 0))
    fb.op('JNull', reg=trade, offset='end')
    # treaties on either side of the deal (what F gives or asks for): any new treaty cancels our orders on F
    n, k, nm = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Int', dst=n, ptr=cx.code.add_i32(0).value)
    fb.op('Int', dst=nm, ptr=cx.code.add_i32(0).value)
    for side in ('sendRes', 'receiveRes'):
        tl = fb.get(trade, side, 'treaties', 'length')
        skip, nbig = _uid('tl'), _uid('tm')
        fb.op('JNull', reg=tl, offset=skip)
        fb.op('SafeCast', dst=k, src=tl)
        fb.op('Add', dst=n, a=n, b=k)
        fb.op('JSLte', a=k, b=nm, offset=nbig)
        fb.op('Mov', dst=nm, src=k)  # `nm`, the row's `nt`: a bilateral treaty sits on both sides and counts once (the larger side)
        fb.label(nbig)
        fb.label(skip)
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='end')
    # a Guarantee of Safety (`AssassinationTreaty`: ends an assassination attempt, no war status, not a Breakable pact: it
    # cancels no order) is neither a truce nor a siege sale: an offer with no other treaty is not this gate's, vanilla judges it
    gnot = _uid('gnp')
    for side in ('sendRes', 'receiveRes'):
        gx = b.call('$Std.string', fb.get(trade, side, 'treaties'))
        fb.op('JNull', reg=gx, offset=gnot)
        gok = _uid('gok')
        fb.op('JEq', a=b.call('String.__compare', gx, fb.dyn(fb.string('[]'))), b=b.const('i32', 0), offset=gok)
        fb.op('JNotEq', a=b.call('String.__compare', gx, fb.dyn(fb.string('[AssassinationTreaty]'))),
              b=b.const('i32', 0), offset=gnot)
        fb.label(gok)
    fb.op('JAlways', offset='end')
    fb.label(gnot)
    so = fb.get(trade, 'sendRes', 'object')
    fb.op('JNull', reg=so, offset='end')
    fb.op('JFalse', cond=b.call('hl.BaseType.check', _faction_class(fb, cx), so), offset='end')
    sender = b.cast(so, 'ent.Faction')
    fb.op('JEq', a=sender, b=fac, offset='end')
    state = _state(fb, b, cx)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, sender), offset='peace_chk')

    def exact_pact(nogo):
        """Fall through only when the offer is exactly the intended pact: one ImproveRelations per side (a bilateral pact
        sits on both) and nothing else (no resources, no agents either way); else jump to `nogo`."""
        for side in ('sendRes', 'receiveRes'):
            tx = b.call('$Std.string', fb.get(trade, side, 'treaties'))
            fb.op('JNull', reg=tx, offset=nogo)
            fb.op('JNotEq', a=b.call('String.__compare', tx, fb.dyn(fb.string('[ImproveRelations]'))),
                  b=b.const('i32', 0), offset=nogo)
            for fld in ('list', 'agents'):
                nx = _uid('rq')
                rl = fb.get(trade, side, fld, 'length')
                fb.op('JNull', reg=rl, offset=nx)
                rk = fb.reg(cx.t('i32'))
                fb.op('SafeCast', dst=rk, src=rl)
                fb.op('JSGt', a=rk, b=b.const('i32', 0), offset=nogo)
                fb.label(nx)

    def confirm(why):
        """Answer the offer with confirmTrade (vanilla's value judgement skipped), consumed first, and log `peace` accept."""
        tm1 = b.field(fac, 'tradeManager')
        fb.op('JNull', reg=tm1, offset='end')
        so1 = fb.reg(cx.t('ent.Object'))
        fb.op('Mov', dst=so1, src=sender)
        fb.op('Bool', dst=done, value=True)  # consumed BEFORE the possibly mutating call: a trap inside it never replays vanilla
        fb.op('Mov', dst=res, src=b.call('logic.TradeManager.confirmTrade', tm1, so1))
        _log_ev(fb, b, cx, helpers, 'peace', [('f', fb.get(fac, 'kind')), ('act', 'accept'), ('from', fb.get(sender, 'kind')),
                                              ('why', why), ('nt', nm)])
        fb.op('JAlways', offset='end')

    # Delegated `seekTruce` preapproval (rules/peacepledge.py): honor an exact bilateral Normal ImproveRelations pact
    # (no extra items/treaties) AHEAD of leader, coalition, racer, and siege heuristics, and activate protection
    # immediately on confirm before another decision can undo it.
    emit_peace_preapproved(fb, b, cx, fac, sender, state, 'no_pre')
    pstl = fb.get(trade, 'style')
    fb.op('JNull', reg=pstl, offset='pre_stl_ok')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('Normal'), fb.dyn(b.call('$Std.string', pstl))),
          b=b.const('i32', 0), offset='no_pre')
    fb.label('pre_stl_ok')
    exact_pact('no_pre')
    tm_p = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm_p, offset='end')
    so_p = fb.reg(cx.t('ent.Object'))
    fb.op('Mov', dst=so_p, src=sender)
    fb.op('Bool', dst=done, value=True)
    fb.op('Mov', dst=res, src=b.call('logic.TradeManager.confirmTrade', tm_p, so_p))
    if 'peace_activate' in helpers:
        psucc = _reasons(cx).index('Success')
        pri = fb.reg(cx.t('i32'))
        fb.op('JNull', reg=res, offset='pre_chk_aw')
        fb.op('EnumIndex', dst=pri, value=res)
        fb.op('JEq', a=pri, b=b.const('i32', psucc), offset='pre_act')
        fb.label('pre_chk_aw')
        fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', state, fac, sender), offset='pre_log')
        fb.label('pre_act')
        fb.op('Call3', dst=fb.reg(cx.t('void')), fun=helpers['peace_activate'], arg0=fac, arg1=sender, arg2=state)
        fb.label('pre_log')
    _log_ev(fb, b, cx, helpers, 'peace', [('f', fb.get(fac, 'kind')), ('act', 'accept'), ('from', fb.get(sender, 'kind')),
                                          ('why', 'pledge'), ('nt', nm)])
    fb.op('JAlways', offset='end')
    fb.label('no_pre')

    # the pair's stance (rules/pairs.py `aimod_pstance`, the same reading the pair decision acts on): the leader our
    # victory response targets gets its offers refused, a coalition member's pact is accepted (partner up means truce)
    # when it is exactly that pact, anything else gets the siege protection below and vanilla's value judgement
    stc = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=stc, fun=stance, arg0=fac, arg1=sender)
    cc_ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=cc_ok, value=False)
    emit_crisis_coalition_ok(fb, b, cx, fac, sender, 'cc_yes', 'cc_done', st=state)
    fb.label('cc_yes')
    fb.op('Bool', dst=cc_ok, value=True)
    fb.label('cc_done')
    vt_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_TGT), fb.dyn(fac))
    bstg_fn = build_border_staged(cx, new_ids=new_ids)
    # Real coalition-partner fast path: when we have an active `V_TGT` (`PLAN_LEVEL >= 1`, at war with `V_TGT`) and
    # `sender != V_TGT` / `bkl` is NOT an imminent solo finisher (`REAL_ETA > 15d`, `CHOAM < 35%`) — OR when `V_TGT`
    # itself is an imminent threat (`REAL_ETA[V_TGT] <= 15d`) strictly closer to winning than `sender`
    # (`REAL_ETA[V_TGT] < REAL_ETA[sender]`), so strong non-leaders can truce to stop the #1 leader instead of fighting
    # each other — accept a bare Normal `ImproveRelations` truce from a trusted, non-border-staged, real-war ally
    # (`build_real_war_ally`) on whom we hold no siege (`psh == null`).
    fb.op('JNull', reg=vt_v, offset='no_coal')
    vt_f = b.as_a(vt_v, 'ent.Faction', 'no_coal')
    fb.op('JEq', a=vt_f, b=sender, offset='no_coal')
    plan_level_below(fb, b, cx, fac, 1, 'no_coal')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, vt_f), offset='no_coal')
    cbkl = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, LEADER), fb.dyn(state))
    fb.op('JNull', reg=cbkl, offset='cp_nbkl')
    fb.op('JEq', a=b.as_a(cbkl, 'ent.Faction', 'cp_nbkl'), b=sender, offset='no_coal')
    fb.label('cp_nbkl')
    ceta, veta = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ceta, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=veta, src=b.const('f64', ETA_MAX))
    _map_val(fb, b, cx, _global_map(fb, b, cx, REAL_ETA), sender, 'cp_s_miss', dst=ceta)
    fb.label('cp_s_miss')
    _map_val(fb, b, cx, _global_map(fb, b, cx, REAL_ETA), vt_f, 'cp_v_miss', dst=veta)
    fb.label('cp_v_miss')
    # When the active primary leader is an imminent threat (<= COAL_FIN_ETA_D) and strictly closer to winning than
    # `sender` (veta < ceta), bypass the solo-finisher ETA/CHOAM blocks so non-leaders can coalesce against #1.
    fb.op('JSGt', a=veta, b=b.const('f64', COAL_FIN_ETA_D), offset='cp_fin_chk')
    fb.op('JSLt', a=veta, b=ceta, offset='cp_ch_ok')
    fb.label('cp_fin_chk')
    fb.op('JSLte', a=ceta, b=b.const('f64', COAL_FIN_ETA_D), offset='no_coal')
    croutes = raw_routes(fb, b, cx, state)
    crbit = fb.reg(cx.t('i32'))
    fb.op('And', dst=crbit, a=croutes, b=b.const('i32', 2))
    fb.op('JEq', a=crbit, b=b.const('i32', 0), offset='cp_ch_ok')
    cmkt = b.field(state, 'choamMarket')
    fb.op('JNull', reg=cmkt, offset='cp_ch_ok')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', cmkt), offset='cp_ch_ok')
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', cmkt, sender), offset='cp_ch_ok')
    fb.op('JSGte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', cmkt, sender),
          b=_ratio(fb, b, COAL_FIN_CHOAM), offset='no_coal')
    fb.label('cp_ch_ok')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'psh', fac), fb.dyn(sender)),
          offset='no_coal')
    if 'trust_ok' in helpers:
        ctok = fb.reg(cx.t('bool'))
        fb.op('Call3', dst=ctok, fun=helpers['trust_ok'], arg0=fac, arg1=sender, arg2=b.const('i32', 3))
        fb.op('JFalse', cond=ctok, offset='no_coal')
    crwa = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=crwa, fun=build_real_war_ally(cx, new_ids=new_ids), arg0=fac, arg1=sender)
    fb.op('JFalse', cond=crwa, offset='no_coal')
    cbstg = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=cbstg, fun=bstg_fn, arg0=fac, arg1=sender)
    fb.op('JTrue', cond=cbstg, offset='no_coal')
    cstl = fb.get(trade, 'style')
    fb.op('JNull', reg=cstl, offset='cp_st_ok')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('Normal'), fb.dyn(b.call('$Std.string', cstl))),
          b=b.const('i32', 0), offset='no_coal')
    fb.label('cp_st_ok')
    exact_pact('no_coal')
    confirm('coalition')
    fb.label('no_coal')
    fb.op('JNotEq', a=stc, b=b.const('i32', ST_LEADER), offset='not_leader')
    fb.op('JTrue', cond=cc_ok, offset='not_leader')
    # Defensive exception for our active war target (`ST_LEADER`): ONLY a lethal siege on our own MAIN BASE
    # (`lifeRatio < LETHAL_BASE_HP`) delegates to vanilla (peace may save our capital). A frontier village poke or
    # light scratch must never let our active war target buy peace — nor may a leader peel us off for free.
    _lethal_base_siege(fb, b, cx, fac, sender, 'end')
    tm0 = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm0, offset='end')
    fb.op('Bool', dst=done, value=True)  # consumed BEFORE the possibly mutating call: a trap inside it never replays vanilla
    fb.op('Mov', dst=res, src=b.call('logic.TradeManager.refuseTrade', tm0, sender))
    _log_ev(fb, b, cx, helpers, 'peace', [('f', fb.get(fac, 'kind')), ('act', 'refuse'), ('from', fb.get(sender, 'kind')),
                                          ('why', 'leader'), ('nt', nm)])
    fb.op('JAlways', offset='end')
    fb.label('not_leader')
    # Active target (`V_TGT`) + unified contender / recent-target / active-battle veto (`contender.py` delegating to
    # `stratframe.hl_is_contender`, mode=CONT_INCOMING): blocks `bkl`, `bkcand`, Political sitting Governor /
    # `CN_FINISH <= 80d`, CHOAM `CH_FINISH <= 80d`, `REAL_ETA <= 75d`, `heg >= 18k & > my_heg`, late-game Hegemony
    # leader, `PREV_TGT`/`bktg`/`V_STALL_SKIP <= 600s`, and active `isFighting`/occupying within 250u (with `cc_ok`
    # crisis-coalition bypass for route checks; refused unless `sender` besieges us -> `pbs`).
    cveto = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=cveto, value=False)
    fb.op('JNull', reg=vt_v, offset='rc_vtd')
    fb.op('JEq', a=b.cast(vt_v, 'ent.Faction'), b=sender, offset='racer_hit')
    fb.label('rc_vtd')
    cb_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CAMP_BASE), fb.dyn(fac))
    fb.op('JNull', reg=cb_v, offset='rc_cbd')
    cb_e = b.as_a(cb_v, 'ent.Entity', 'rc_cbd')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', cb_e), offset='rc_cbd')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', cb_e), b=sender, offset='racer_hit')
    fb.label('rc_cbd')
    fb.op('Call3', dst=cveto, fun=build_contender_veto(cx, new_ids=new_ids), arg0=fac, arg1=sender,
          arg2=b.const('i32', CONT_INCOMING))
    fb.op('JTrue', cond=cveto, offset='racer_hit')
    fb.op('JTrue', cond=cc_ok, offset='cc_part')
    fb.op('JNotEq', a=stc, b=b.const('i32', ST_PARTNER), offset='siege')
    fb.label('cc_part')
    # Never auto-confirm a coalition truce while holding an active Military siege order (`psh`) on sender.
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'psh', fac), fb.dyn(sender)), offset='siege')
    if 'trust_ok' in helpers:
        ptok = fb.reg(cx.t('bool'))
        fb.op('Call3', dst=ptok, fun=helpers['trust_ok'], arg0=fac, arg1=sender, arg2=b.const('i32', 3))
        fb.op('JFalse', cond=ptok, offset='siege')
    # Anti-deception: require observable active war against `bkl` (or <120s fresh war grace) AND no border staging
    # before auto-confirming a bare coalition pact.
    prwa = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=prwa, fun=build_real_war_ally(cx, new_ids=new_ids), arg0=fac, arg1=sender)
    fb.op('JFalse', cond=prwa, offset='siege')
    pbstg = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=pbstg, fun=bstg_fn, arg0=fac, arg1=sender)
    fb.op('JTrue', cond=pbstg, offset='siege')
    # exactly the intended pact on both sides, nothing else; a bundle, a third treaty or another kind gets the general
    # evaluation: vanilla's value judgement and its upkeep-trait refusal (review: confirmTrade paid any demand bundled
    # with the truce, and the shortcut skipped the upkeep refusal)
    exact_pact('siege')
    confirm('coalition')
    fb.label('siege')
    # a racer's truce (state, not the plan's single target): refuses unless the sender is executing a lethal siege on
    # our Main Base (`lifeRatio < LETHAL_BASE_HP`) when the sender is a CHOAM holder at >= 20% (`CF_CHOAM_SH`, Economy
    # enabled). Checked after ST_PARTNER so a non-finishing coalition partner holding a standing CHOAM bonus stake can
    # still truce, while ordinary offers from >= 20% CHOAM holders are refused before they lock a 300s PeaceGracePeriod.
    _lethal_base_siege(fb, b, cx, fac, sender, 'sgp')
    emit_is_contender(fb, b, cx, fac, sender, CF_CHOAM_SH, yes='racer_ref')
    fb.op('JAlways', offset='sgp')
    fb.label('racer_hit')
    _lethal_base_siege(fb, b, cx, fac, sender, 'sgp')
    fb.label('racer_ref')
    tm2 = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm2, offset='end')
    fb.op('Bool', dst=done, value=True)
    fb.op('Mov', dst=res, src=b.call('logic.TradeManager.refuseTrade', tm2, sender))
    _log_ev(fb, b, cx, helpers, 'peace', [('f', fb.get(fac, 'kind')), ('act', 'refuse'), ('from', fb.get(sender, 'kind')),
                                          ('why', 'racer'), ('nt', nm)])
    fb.op('JAlways', offset='end')
    fb.label('sgp')
    # Protect direct occupations and Engage/Action orders unless peace with this sender relieves our own siege.
    hv = b.cast(b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'psh', fac), fb.dyn(sender)), 'ent.Structure')
    fb.op('JNull', reg=hv, offset='trust_chk')
    # the held order (row fields sa / ph): the Military order on hv in Engage / Action that aimod_pstance found (a
    # structure may carry several; the first one). Its own trap: a failed read leaves them null / -1, never the refusal.
    sa, ph = fb.reg(cx.t('dyn')), fb.reg(cx.t('i32'))
    fb.op('Null', dst=sa)
    fb.op('Mov', dst=ph, src=b.const('i32', -1))
    gk = fb.try_()
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset='pk_end')
    orders = b.field(b.field(ctl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='pk_end')
    on = b.field(orders, 'length')
    oi, ox = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Int', dst=oi, ptr=cx.code.add_i32(0).value)
    b.loop_head('pk_lp')
    fb.op('JSGte', a=oi, b=on, offset='pk_end')
    o = b.cast(b.call('hl.types.ArrayObj.getDyn', orders, oi), 'logic.ai.AIOrder')
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=o, offset='pk_lp')
    fb.op('EnumIndex', dst=ox, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ox, b=b.const('i32', MILITARY), offset='pk_lp')
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset='pk_lp')
    fb.op('EnumIndex', dst=ox, value=tt)
    fb.op('JNotEq', a=ox, b=b.const('i32', T_STRUCT), offset='pk_lp')
    os_ = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', 'pk_lp')
    fb.op('JNotEq', a=os_, b=hv, offset='pk_lp')
    oph = b.field(o, 'phase')
    fb.op('JSLt', a=oph, b=b.const('i32', ENGAGE), offset='pk_lp')
    fb.op('JSGt', a=oph, b=b.const('i32', ACTION), offset='pk_lp')
    fb.op('Mov', dst=ph, src=oph)
    fb.op('Mov', dst=sa, src=fb.get(o, 'siegeAction'))
    fb.label('pk_end')
    fb.end_try(gk)
    # refuse the way vanilla does
    tm = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm, offset='end')
    fb.op('Bool', dst=done, value=True)  # consumed BEFORE the possibly mutating call: a trap inside it never replays vanilla
    fb.op('Mov', dst=res, src=b.call('logic.TradeManager.refuseTrade', tm, sender))
    _log_ev(fb, b, cx, helpers, 'peace', [('f', fb.get(fac, 'kind')), ('act', 'refuse'), ('from', fb.get(sender, 'kind')),
                                          ('tgt', hv), ('sa', sa), ('ph', ph), ('nt', nm)])
    fb.op('JAlways', offset='end')
    # Anti-sucker defense: refuse bare incoming Normal truce from an untrusted / recent betrayer unless `pbs` or `spare_pw < 0`.
    fb.label('trust_chk')
    if 'trust_ok' in helpers:
        tstl = fb.get(trade, 'style')
        fb.op('JNull', reg=tstl, offset='tr_st_ok')
        fb.op('JNotEq', a=b.call('String.__compare', fb.string('Normal'), fb.dyn(b.call('$Std.string', tstl))),
              b=b.const('i32', 0), offset='dmz_chk')
        fb.label('tr_st_ok')
        exact_pact('dmz_chk')
        ttok = fb.reg(cx.t('bool'))
        fb.op('Call3', dst=ttok, fun=helpers['trust_ok'], arg0=fac, arg1=sender, arg2=b.const('i32', 0))
        fb.op('JTrue', cond=ttok, offset='peel_chk')
        tmu = b.field(fac, 'tradeManager')
        fb.op('JNull', reg=tmu, offset='end')
        fb.op('Bool', dst=done, value=True)
        fb.op('Mov', dst=res, src=b.call('logic.TradeManager.refuseTrade', tmu, sender))
        _log_ev(fb, b, cx, helpers, 'peace', [('f', fb.get(fac, 'kind')), ('act', 'refuse'), ('from', fb.get(sender, 'kind')),
                                              ('why', 'untrusted'), ('nt', nm)])
        fb.op('JAlways', offset='end')
    # Non-leader third-party peel: while fighting an active leader (`V_TGT` != null and != sender), accept a clean
    # bare Normal ImproveRelations truce from a trusted, non-contender, non-border-staged third party when we hold
    # no siege on them (`psh` already checked at `sgp`) so we can drop distracting side-wars without ever letting a
    # leader or contender peel us off for free.
    fb.label('peel_chk')
    fb.op('JNull', reg=vt_v, offset='dmz_chk')
    fb.op('JEq', a=b.cast(vt_v, 'ent.Faction'), b=sender, offset='dmz_chk')
    fb.op('JTrue', cond=cveto, offset='dmz_chk')
    fb.op('JEq', a=stc, b=b.const('i32', ST_LEADER), offset='dmz_chk')
    emit_is_contender(fb, b, cx, fac, sender, CF_CHOAM_SH, yes='dmz_chk')
    p3stl = fb.get(trade, 'style')
    fb.op('JNull', reg=p3stl, offset='p3_st_ok')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('Normal'), fb.dyn(b.call('$Std.string', p3stl))),
          b=b.const('i32', 0), offset='dmz_chk')
    fb.label('p3_st_ok')
    exact_pact('dmz_chk')
    p3bstg = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=p3bstg, fun=bstg_fn, arg0=fac, arg1=sender)
    fb.op('JTrue', cond=p3bstg, offset='dmz_chk')
    confirm('peel')
    # DMZ border-conflict guard (PLAN-CONSISTENCY §1D): before delegating an ordinary voluntary incoming
    # ImproveRelations offer (pure or mixed bundle) to vanilla, refuse when fresh DMZ observations show an active
    # border trigger with viable force and no emergency need for peace (prevents accepting peace then slamming into
    # PeaceGracePeriod 1-3 s later). Preserves pledges, coalition partners, emergency peace, forced styles & human control.
    fb.label('dmz_chk')
    fb.op('JEq', a=stc, b=b.const('i32', ST_PARTNER), offset='end')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'pbs', fac), fb.dyn(sender)), offset='end')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, BREAK_RESERVE), fb.dyn(fac)), offset='end')
    dstl = fb.get(trade, 'style')
    fb.op('JNull', reg=dstl, offset='dmz_st_ok')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('Normal'), fb.dyn(b.call('$Std.string', dstl))),
          b=b.const('i32', 0), offset='end')
    fb.label('dmz_st_ok')
    blt = emit_bully_tgt(fb, b, cx, fac)
    fb.op('JNotEq', a=sender, b=blt, offset='dmz_nbul')
    tmb = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tmb, offset='end')
    fb.op('Bool', dst=done, value=True)
    fb.op('Mov', dst=res, src=b.call('logic.TradeManager.refuseTrade', tmb, sender))
    _log_ev(fb, b, cx, helpers, 'peace', [('f', fb.get(fac, 'kind')), ('act', 'refuse'), ('from', fb.get(sender, 'kind')),
                                          ('why', 'bully'), ('nt', nm)])
    fb.op('JAlways', offset='end')
    fb.label('dmz_nbul')
    dage = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _pair_map(fb, b, cx, 'dmzo', fac), sender, b.field(state, 'time'), 'end', dst=dage)
    fb.op('JSLt', a=dage, b=b.const('f64', 0), offset='end')
    fb.op('JSGt', a=dage, b=b.const('f64', DMZ_OBS_FRESH), offset='end')
    has_ir = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=has_ir, value=False)
    nd_ir = fb.reg(cx.code.types[cx.fn('String.indexOf').type.value].definition.args[2].value)
    fb.op('Null', dst=nd_ir)
    for side in ('sendRes', 'receiveRes'):
        ixs = _uid('dir')
        itx = b.call('$Std.string', fb.get(trade, side, 'treaties'))
        fb.op('JNull', reg=itx, offset=ixs)
        fb.op('JSLt', a=b.call('String.indexOf', itx, fb.string('ImproveRelations'), nd_ir),
              b=b.const('i32', 0), offset=ixs)
        fb.op('Bool', dst=has_ir, value=True)
        fb.label(ixs)
    fb.op('JFalse', cond=has_ir, offset='end')
    dn, dc, de = (fb.reg(cx.t('i32')) for _ in range(3))
    for mname, dst_r in (('dmzn', dn), ('dmzc', dc), ('dmze', de)):
        ms = _uid('dms')
        fb.op('Mov', dst=dst_r, src=b.const('i32', 0))
        mv = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, mname, fac), fb.dyn(sender))
        fb.op('JNull', reg=mv, offset=ms)
        fb.op('SafeCast', dst=dst_r, src=mv)
        fb.label(ms)
    fb.op('JSGte', a=dn, b=b.const('i32', DMZ_PEACE), offset='dmz_trig')
    # Truce-power councillors (e.g. Zum Garon: +15% Army Power per Truce): accept voluntary Truce on minor DMZ friction (dn < DMZ_PEACE).
    dgaron = fb.reg(cx.t('bool'))
    emit_has_truce_power_councillor(fb, b, cx, fac, dgaron)
    fb.op('JTrue', cond=dgaron, offset='end')
    fb.op('JSGt', a=de, b=b.const('i32', 0), offset='dmz_trig')
    fb.op('JSLt', a=dn, b=b.const('i32', DMZ_PEACE - 1), offset='end')
    fb.op('JSLte', a=dc, b=b.const('i32', 0), offset='end')
    fb.label('dmz_trig')
    dvv = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'dmzvia', fac), fb.dyn(sender))
    fb.op('JNull', reg=dvv, offset='end')
    dvi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=dvi, src=dvv)
    fb.op('JSLte', a=dvi, b=b.const('i32', 0), offset='end')
    _plan_hold(fb, b, cx, fac, sender, 'end')
    spv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spost'), fb.dyn(fac))
    fb.op('JNull', reg=spv, offset='dmz_nrec')
    spi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=spi, src=spv)
    fb.op('JEq', a=spi, b=b.const('i32', RECOVER_POST), offset='end')
    fb.label('dmz_nrec')
    if 'fpow' in helpers:
        dmp, dep, dbq = (fb.reg(cx.t('f64')) for _ in range(3))
        fb.op('Call2', dst=dmp, fun=helpers['fpow'], arg0=fac, arg1=fac)
        fb.op('JSLt', a=dmp, b=b.const('f64', RALLY_MIN_H), offset='end')
        fb.op('Call2', dst=dep, fun=helpers['fpow'], arg0=sender, arg1=fac)
        fb.op('JSLte', a=dep, b=b.const('f64', 0), offset='end')
        emit_dmz_power_ratio(fb, b, cx, fac, dbq, DMZ_B, DMZ_B_FREMEN)
        fb.op('Mul', dst=dbq, a=dbq, b=dep)
        fb.op('JSLt', a=dmp, b=dbq, offset='end')
    tm3 = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm3, offset='end')
    fb.op('Bool', dst=done, value=True)
    fb.op('Mov', dst=res, src=b.call('logic.TradeManager.refuseTrade', tm3, sender))
    _log_ev(fb, b, cx, helpers, 'peace', [('f', fb.get(fac, 'kind')), ('act', 'refuse'), ('from', fb.get(sender, 'kind')),
                                          ('why', 'dmz'), ('nt', nm)])
    fb.op('JAlways', offset='end')
    # Peace-state threat guard (P1-2): when at peace (`areAtWar == false`) and a voluntary Normal incoming offer carries
    # a binding diplomatic treaty (pure resource deals and AssassinationTreaty-only offers already exited above), refuse
    # when `sender` is already our flagged primary/secondary threat (`V_TGT`, `V_TGT2`, or consensus leader `bkl` while
    # `PLAN_LEVEL >= 1`) instead of accepting agreements we will break on war declaration minutes later.
    fb.label('peace_chk')
    pstl2 = fb.get(trade, 'style')
    fb.op('JNull', reg=pstl2, offset='pt_st_ok')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('Normal'), fb.dyn(b.call('$Std.string', pstl2))),
          b=b.const('i32', 0), offset='end')
    fb.label('pt_st_ok')
    if 'pivot_state' in helpers:
        pvst = fb.reg(cx.t('i32'))
        fb.op('Call2', dst=pvst, fun=helpers['pivot_state'], arg0=fac, arg1=sender)
        fb.op('JNotEq', a=pvst, b=b.const('i32', 1), offset='pt_npiv')
        tmpv = b.field(fac, 'tradeManager')
        fb.op('JNull', reg=tmpv, offset='end')
        fb.op('Bool', dst=done, value=True)
        fb.op('Mov', dst=res, src=b.call('logic.TradeManager.refuseTrade', tmpv, sender))
        _log_ev(fb, b, cx, helpers, 'peace', [('f', fb.get(fac, 'kind')), ('act', 'refuse'), ('from', fb.get(sender, 'kind')),
                                              ('why', 'pivot'), ('nt', nm)])
        fb.op('JAlways', offset='end')
        fb.label('pt_npiv')
    fb.op('JEq', a=sender, b=emit_bully_tgt(fb, b, cx, fac), offset='peace_ref')
    for mname, key_r in ((V_TGT, fac), (V_TGT2, fac)):
        sk_ = _uid('ptk')
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mname), fb.dyn(key_r))
        fb.op('JNull', reg=mv, offset=sk_)
        fb.op('JEq', a=b.cast(mv, 'ent.Faction'), b=sender, offset='peace_ref')
        fb.label(sk_)
    plan_level_below(fb, b, cx, fac, 1, 'end')
    blv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, LEADER), fb.dyn(state))
    fb.op('JNull', reg=blv, offset='end')
    fb.op('JNotEq', a=b.cast(blv, 'ent.Faction'), b=sender, offset='end')
    fb.label('peace_ref')
    tm4 = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm4, offset='end')
    fb.op('Bool', dst=done, value=True)
    fb.op('Mov', dst=res, src=b.call('logic.TradeManager.refuseTrade', tm4, sender))
    _log_ev(fb, b, cx, helpers, 'peace', [('f', fb.get(fac, 'kind')), ('act', 'refuse'), ('from', fb.get(sender, 'kind')),
                                          ('why', 'threat'), ('nt', nm)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('JTrue', cond=done, offset='ret')
    fb.op('Call2', dst=res, fun=tid, arg0=0, arg1=1)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    # the one call site, wherever it is (the ai-log tracer wraps callActionFunction's call when traced)
    sites = [(f, op) for f in cx.code.functions if f.findex.value != w for op in f.ops
             if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == tid]
    if len(sites) != 1:
        raise ValueError(f'peace-gate: expected 1 tradeRequestReceived call site, found {len(sites)}')
    sites[0][1].df['fun'].value = w
    return {'peace-gate': 1}


def build_treaty_scope(cx, helpers, new_ids):
    """Treaty scope (vanilla bug fix): AIOrders.onEvent(OnNewTreaty(tk, f1, f2)) cancels every order of ours whose
    targetFaction is f1 or f2 without checking that we are a party, and when we are one it also cancels our own
    Resupply / Patrol orders (targetFaction = us). Atreides' Liberate of Smugglers' Tsimrekh, in Action at en -59%,
    was cancelled by a Harkonnen-Smugglers treaty (25:58). The wrapper (installed through AIOrders' proto entry:
    onEvent has no direct call sites) passes a treaty we are not party to nowhere, and narrows one we are party to
    to the other side: OnNewTreaty(tk, other, other). Other events and any error go to vanilla unchanged.
    Logs `treaty` (f, act skip | narrow, a / b the parties)."""
    orig = cx.fn('logic.ai.AIOrders.onEvent')
    oid = orig.findex.value
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    ev_t = cx.code.types[args[1]].definition
    names = [c.name.resolve(cx.code) for c in ev_t.constructs]
    new_treaty = names.index('OnNewTreaty')
    ptypes = [p.value for p in ev_t.constructs[new_treaty].params]
    if len(ptypes) != 3 or ptypes[1] != cx.t('ent.Faction') or ptypes[2] != cx.t('ent.Faction'):
        raise ValueError('treaty-scope: OnNewTreaty(String, Faction, Faction) expected')
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    void = fb.reg(ft.ret.value)
    ev = fb.reg(args[1])
    fb.op('Mov', dst=ev, src=1)
    skip = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    idx = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=idx, value=1)
    fb.op('JNotEq', a=idx, b=b.const('i32', new_treaty), offset='end')
    tk, f1, f2 = fb.reg(ptypes[0]), fb.reg(ptypes[1]), fb.reg(ptypes[2])
    for n, r in enumerate((tk, f1, f2)):
        fb.op('EnumField', dst=r, value=1, construct=new_treaty, field=n)
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    vanilla_gate(fb, b, fac, 'end')  # rules/vgate.py: a vanilla faction keeps vanilla's treaty cancel
    other = fb.reg(cx.t('ent.Faction'))
    fb.op('JEq', a=fac, b=f1, offset='p1')
    fb.op('JEq', a=fac, b=f2, offset='p2')
    fb.op('Bool', dst=skip, value=True)
    _log_ev(fb, b, cx, helpers, 'treaty', [('f', fb.get(fac, 'kind')), ('act', 'skip'), ('a', fb.get(f1, 'kind')),
                                           ('b', fb.get(f2, 'kind'))])
    fb.op('JAlways', offset='end')
    fb.label('p1')
    fb.op('Mov', dst=other, src=f2)
    fb.op('JAlways', offset='narrow')
    fb.label('p2')
    fb.op('Mov', dst=other, src=f1)
    fb.label('narrow')
    fb.op('JNull', reg=other, offset='end')
    fb.op('MakeEnum', dst=ev, construct=new_treaty, args=[tk, other, other])
    _log_ev(fb, b, cx, helpers, 'treaty', [('f', fb.get(fac, 'kind')), ('act', 'narrow'), ('a', fb.get(other, 'kind'))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('JTrue', cond=skip, offset='ret')
    fb.op('Call2', dst=void, fun=oid, arg0=0, arg1=ev)
    fb.label('ret')
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    protos = [p for p in cx.code.types[cx.t('logic.ai.AIOrders')].definition.protos
              if p.name.resolve(cx.code) == 'onEvent']
    if len(protos) != 1 or protos[0].findex.value != oid:
        raise ValueError('treaty-scope: AIOrders proto onEvent not found')
    protos[0].findex.value = w
    return {'treaty-scope': 1}


def _faction_class(fb, cx):
    """The ent.Faction class object (global ent.$Faction), as vanilla passes it to hl.BaseType.check."""
    r = fb.reg(cx.t('ent.$Faction'))
    fb.op('GetGlobal', dst=r, **{'global': cx.global_of('ent.$Faction')})
    return r


def build_force_peace(cx, helpers, stance):
    """aimod_fpeace(mil, dt): the PROPOSER of the defense by peace. Every START s it writes proposals only
    (rules/pairs.py; `aimod_pdec` decides, legality, price and wake records included) for two cases, both over our own
    structures that an at-war faction besieges (`structure.siege.besiegingFaction`), never for a FP_SKIP faction (Fremen
    break treaties at no Landsraad cost, the Influence is wasted):
    - a village we gave up (map `dhl`: aimod_defend judged it hopeless < 30 s ago, or `rlygu`: the rally conceded it <
      RALLY_COOL ago): PK_FORCE, only for a faction that can impose a Non-aggression Pact (attribute Allow_PeaceForce:
      Atreides, Lady Jessica), with the structure (`pps5`). A main base is never hopeless there (`aimod_defend`), so this
      alone never helped a besieged base: killplan 211827, Atreides' Arrakeen razed g1530-2316 with no offer sent;
    - our MAIN BASE (the coalition break, AI-POLICY "Own base under a coalition"): of the factions besieging it, the one
      with the cheapest pact quote (`pairs._pact_quote`, a gap under 1 Influence is a tie) and, on a tie, the farthest
      real finish (map `bkd`: least likely to win itself) gets PK_BREAK, a Normal pact offer. A force-capable faction
      whose Normal offer to it went unanswered for PD_HOLD s (map `pto`) gets PK_FORCE instead (unrefusable, the quote
      plus the 100 Influence force cost); while that Normal offer is young it proposes nothing. The price of the
      proposal is kept in BREAK_RESERVE (removed and rewritten each pass) so the council ballot, the Annex floor and
      trades leave it (council.inf_reserve). The besieger is the engine's public siege record: the trigger needs no
      private read of a coalition member.
    It sends nothing: `aimod_pdec` does (checkStartTrade, startTrade, addTreaty, sendTrade with ProposeStyle Normal or
    ForcePeace: vanilla charges the Influence force cost, checks the attribute and the war grace period, and confirms a
    forced one at once (`proposeTrade`); the treaty is Breakable, so both sides' orders on each other end
    (treaty-scope)), one forced send per FP_RETRY s per faction, a refused one reset and waited out by its reason
    (WarGracePeriod: the remaining window). The price is NOT only the 100 Influence force cost: `implSendTrade` adds
    `HDiplomacy.getTreatyCosts("ImproveRelations")` for the pact itself (150 decayed by the war's age to a floor of 30,
    times attribute factors), so `aimod_pdec` sends only when Influence covers both (`pairs._pact_quote`, `pdec` act wait
    why `quote` otherwise; killplan 134810: 105-114 Influence against a real price above 130, four refusals). The vanilla
    AI never forces treaties (its `nextPossibleForceTreaty` is never read) and its own offer initiation is retired for mod
    factions. Fails safe: in a trap."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(state, 'time'))
    _tick(fb, b, cx, t, START, 'end')
    rsv = _global_map(fb, b, cx, BREAK_RESERVE)
    peer = _global_map(fb, b, cx, BREAK_TARGET)
    b.call('haxe.ds.ObjectMap.remove', peer, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', rsv, fb.dyn(fac))  # rewritten below while the main base is besieged
    has = fb.reg(cx.t('bool'))
    emit_has_force_peace_councillor(fb, b, cx, fac, has)
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset='end')
    # Step 62A: count living MainBases owned by `fac` (total, unbesieged, and whether any besieged one is losing HP).
    # Only trigger PK_BREAK / BREAK_RESERVE when ALL living MainBases are under siege; against `bkl` / `bkcand` or a
    # `CONT_CONSOL`-vetoed contender, require genuine existential siege (all bases besieged AND losing HP or spare_pw < 0).
    mb_total, mb_unbes = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    mb_dmg, exist_siege = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    _main_base_siege_counts(fb, b, cx, fac, state, mb_total, mb_unbes, mb_dmg)
    fb.op('Bool', dst=exist_siege, value=False)
    fb.op('JSLte', a=mb_total, b=b.const('i32', 0), offset='ex_dn')
    fb.op('JSGt', a=mb_unbes, b=b.const('i32', 0), offset='ex_dn')
    fb.op('JTrue', cond=mb_dmg, offset='ex_yes')
    if 'spare_pw' in helpers:
        spw = fb.reg(cx.t('f64'))
        fb.op('Call1', dst=spw, fun=helpers['spare_pw'], arg0=fac)
        fb.op('JSLt', a=spw, b=b.const('f64', 0), offset='ex_yes')
    fb.op('JAlways', offset='ex_dn')
    fb.label('ex_yes')
    fb.op('Bool', dst=exist_siege, value=True)
    fb.label('ex_dn')
    k = fb.reg(cx.t('i32'))
    q = fb.reg(cx.t('f64'))
    s = fb.reg(cx.t('ent.Structure'))
    se = fb.reg(cx.t('ent.Entity'))
    bf = fb.reg(cx.t('ent.Faction'))
    bx = fb.reg(cx.t('ent.Faction'))  # the break's pick: cheapest attacker of the main base
    bq, bd, cq, cd = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Null', dst=bx)
    fb.op('Mov', dst=bq, src=b.const('f64', 0))
    fb.op('Mov', dst=bd, src=b.const('f64', 0))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('sl')
    fb.op('JSGte', a=k, b=b.field(sts, 'length'), offset='brk')
    fb.op('Mov', dst=s, src=b.cast(b.call('hl.types.ArrayObj.getDyn', sts, k), 'ent.Structure'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=s, offset='sl')
    fb.op('Mov', dst=se, src=s)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='sl')
    z = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=z, offset='sl')
    fb.op('JNotEq', a=b.field(z, 'owner'), b=fac, offset='sl')
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset='sl')
    fb.op('Mov', dst=bf, src=b.field(sg, 'besiegingFaction'))
    fb.op('JNull', reg=bf, offset='sl')
    fb.op('JEq', a=bf, b=fac, offset='sl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, bf), offset='sl')
    for name in FP_SKIP:
        fb.op('JEq', a=b.call('String.__compare', b.field(bf, 'kind'), fb.dyn(fb.string(name))),
              b=b.const('i32', 0), offset='sl')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', s), offset='vil')
    # Never trigger PK_BREAK / BREAK_RESERVE over a secondary forward MainBase when another living MainBase is safe.
    fb.op('JSGt', a=mb_unbes, b=b.const('i32', 0), offset='sl')
    # The dispatcher forbids offers to the plan's target. Don't reserve Influence for an impossible
    # offer or let that attacker crowd out a second eligible besieger.
    stance_id = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=stance_id, fun=stance, arg0=fac, arg1=bf)
    fb.op('JEq', a=stance_id, b=b.const('i32', ST_LEADER), offset='sl')
    # Also block PK_BREAK against active leader (`bkl` / `bkcand`) or any `CONT_CONSOL`-vetoed contender unless our
    # last/only living MainBase is genuinely under existential siege.
    fb.op('JTrue', cond=exist_siege, offset='brk_ok')
    for mname in (LEADER, 'bkcand'):
        sk_ = _uid('bkl')
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mname), fb.dyn(state))
        fb.op('JNull', reg=mv, offset=sk_)
        fb.op('JEq', a=b.as_a(mv, 'ent.Faction', sk_), b=bf, offset='sl')
        fb.label(sk_)
    cv_hit = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=cv_hit, fun=build_contender_veto(cx), arg0=fac, arg1=bf, arg2=b.const('i32', CONT_CONSOL))
    fb.op('JTrue', cond=cv_hit, offset='sl')
    fb.label('brk_ok')
    # the main base: score the attacker, cheapest quote first (a gap under 1 Influence is a tie), then the farthest finish
    fb.op('Mov', dst=cq, src=_pact_quote(fb, b, cx, fac, fac, bf, False))
    fb.op('Mov', dst=cd, src=b.const('f64', ETA_MAX))
    miss = _uid('bkd')
    _map_val(fb, b, cx, _global_map(fb, b, cx, REAL_ETA), bf, miss, dst=cd)
    fb.label(miss)
    fb.op('JNull', reg=bx, offset='take')
    gap = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=gap, a=bq, b=b.const('f64', 1))
    fb.op('JSLt', a=cq, b=gap, offset='take')
    fb.op('Add', dst=gap, a=bq, b=b.const('f64', 1))
    fb.op('JSGt', a=cq, b=gap, offset='sl')
    fb.op('JSLte', a=cd, b=bd, offset='sl')
    fb.label('take')
    fb.op('Mov', dst=bx, src=bf)
    fb.op('Mov', dst=bq, src=cq)
    fb.op('Mov', dst=bd, src=cd)
    fb.op('JAlways', offset='sl')
    fb.label('vil')
    fb.op('JFalse', cond=has, offset='sl')
    for mname, lim in (('dhl', 30), ('rlygu', RALLY_COOL)):
        nx = _uid('fpn')
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mname), fb.dyn(s))
        fb.op('JNull', reg=mv, offset=nx)
        fb.op('SafeCast', dst=q, src=mv)
        fb.op('Sub', dst=q, a=t, b=q)
        fb.op('JSLt', a=q, b=b.const('f64', lim), offset='lost')
        fb.label(nx)
    fb.op('JAlways', offset='sl')
    fb.label('lost')
    propose(fb, b, cx, fac, bf, PK_FORCE, t, village=s)
    fb.op('JAlways', offset='sl')
    # the break: the price kept back, the proposal for the pick (a young Normal offer of ours is waited out)
    fb.label('brk')
    fb.op('JNull', reg=bx, offset='end')
    tm = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm, offset='end')
    price = fb.reg(cx.t('f64'))
    fb.op('JFalse', cond=has, offset='brn')
    fb.op('Mov', dst=price, src=_pact_quote(fb, b, cx, tm, fac, bx, True))
    fb.op('JAlways', offset='brs')
    fb.label('brn')
    fb.op('Mov', dst=price, src=_pact_quote(fb, b, cx, tm, fac, bx, False))
    fb.label('brs')
    b.call('haxe.ds.ObjectMap.set', rsv, fb.dyn(fac), fb.dyn(price))
    b.call('haxe.ds.ObjectMap.set', peer, fb.dyn(fac), fb.dyn(bx))
    fb.op('JFalse', cond=has, offset='brp')
    _age(fb, b, cx, _pair_map(fb, b, cx, 'pto', fac), bx, t, 'brp', dst=q)  # no offer of ours yet: Normal first
    fb.op('JSLt', a=q, b=b.const('f64', PD_HOLD), offset='end')  # our Normal offer is still waiting for its answer
    propose(fb, b, cx, fac, bx, PK_FORCE, t)  # unanswered or refused: the unrefusable one
    fb.op('JAlways', offset='end')
    fb.label('brp')
    propose(fb, b, cx, fac, bx, PK_BREAK, t)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def _enum_index(cx, t, name):
    names = [c.name.resolve(cx.code) for c in cx.code.types[t].definition.constructs]
    if name not in names:
        raise ValueError(f'force-peace: enum construct {name} not found')
    return names.index(name)
