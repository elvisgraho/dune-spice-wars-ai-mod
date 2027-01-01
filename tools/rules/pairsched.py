"""Two-pass global-priority pair diplomacy dispatchers (Arch Step 4; extracted from `rules/pairs.py`).

Emits two compact, trap-guarded HashLink executors called by `pairs.build_pair_decide` in Pass 2 across ALL
living non-self peers in strict global priority order:

    PK_PLEDGE > PK_BKWAR(V_TGT) > PK_BREAK > PK_TRUCE > PK_FORCE > PK_BKWAR(V_TGT2) >
    PK_CONSOL > PK_GUARD > PK_DMZ > PK_STAND

Each executor re-reads live `Influence` and `State.areAtWar` at dispatch time so lower-priority proposals on
earlier faction indices can never drain Influence ahead of `PK_BKWAR` or capital-saving `PK_BREAK`/`PK_FORCE`."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.budget import (
    AUTH_NON_DENIAL_ANNEX, AUTH_NON_DENIAL_LIB, INF_WAR, emit_auth_avail, emit_inf_reserve,
)
from rules.commands import _move_to
from rules.council.obj import _pair_map
from rules.paircost import (
    _add_qty, _pact_quote, _skip_trade_draft, _war_funds_payable, _war_wake_ok,
)

RULE_LOG_GROUP = 'pairs'  # preserve diagnostic identity across file split


def _rec_i32(fb, cx, rec, name):
    r = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=r, src=fb.get(rec, name))
    return r


def _rec_f64(fb, cx, rec, name):
    r = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=r, src=fb.get(rec, name))
    return r


def _rec_bool(fb, cx, rec, name):
    r = fb.reg(cx.t('bool'))
    fb.op('SafeCast', dst=r, src=fb.get(rec, name))
    return r


def _emit_pk_name(fb, b, cx, k_reg, names_map):
    """String register = PK_NAME[k_reg]."""
    out = fb.reg(cx.t('String'))
    fb.op('Mov', dst=out, src=fb.string('none'))
    done = _uid('pkn')
    for kv, nm in names_map.items():
        nx = _uid('pkx')
        fb.op('JNotEq', a=k_reg, b=b.const('i32', kv), offset=nx)
        fb.op('Mov', dst=out, src=fb.string(nm))
        fb.op('JAlways', offset=done)
        fb.label(nx)
    fb.label(done)
    return out


def _emit_pdec_row(fb, b, cx, helpers, fac, x, act, why, ri, stc, live, lost, n, cap, oa, sv, hv, mp, ep, inf, rsv, vd, rec):
    """Emit one `pdec` row and mark `rec.rowed = 1`."""
    b.put(rec, 'rowed', b.const('i32', 1))
    _log_ev(fb, b, cx, helpers, 'pdec', [('f', fb.get(fac, 'kind')), ('to', fb.get(x, 'kind')), ('act', act),
                                         ('why', why), ('r', ri), ('st', stc), ('live', live), ('lost', lost),
                                         ('n', n), ('cap', cap), ('oa', oa), ('s', sv), ('hold', hv),
                                         ('M', mp), ('E', ep), ('inf', inf), ('res', rsv), ('vd', vd)])


def build_pair_exec_war(cx, helpers, wake, succ):
    """aimod_pexec_war(mil, st, fac, rec, k, t, mp, rsv, vd) -> bool.
    Dispatches one war proposal (`PK_BKWAR`, `PK_GUARD`, `PK_DMZ`) for peer snapshot `rec`, re-reading live
    `State.areAtWar` and `Influence` at dispatch time. Sets `rec.acted = k` and returns True when `declareWar` runs."""
    from rules.pairs import (
        PD_EVICT_T, PK_BKWAR, PK_DMZ, PK_GUARD, PK_NAME, ST_LEADER, ST_PARTNER, WAR,
        _armies_hold, _bought_hold, _phase0_stall_bypass, _plan_hold, _rpblk_row,
    )
    from rules.armyclaims import _bk_target
    from rules.dmz import DMZ_INVALID, DMZ_WAIT_AUTH, _visible_claimant
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('logic.state.State'), cx.t('ent.Faction'),
                 cx.t('dyn'), i32, f64, f64, f64, i32], cx.t('bool'))
    b = B(fb)
    _mil, st, fac, rec, k, t, mp, rsv, vd = 0, 1, 2, 3, 4, 5, 6, 7, 8
    done_b = b.var_bool(False)
    guard = fb.try_()
    dm = b.field(st, 'diplomacy')
    fb.op('JNull', reg=dm, offset='end')
    x = b.cast(fb.get(rec, 'x'), 'ent.Faction')
    fb.op('JNull', reg=x, offset='end')
    zero = b.const('i32', 0)
    f0 = b.const('f64', 0)
    # Live checks at dispatch time
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset='end')
    offer = _rec_bool(fb, cx, rec, 'offer')
    fb.op('JTrue', cond=offer, offset='end')
    stc = _rec_i32(fb, cx, rec, 'stc')
    fb.op('JEq', a=stc, b=b.const('i32', ST_PARTNER), offset='end')
    live = _rec_i32(fb, cx, rec, 'live')
    n = _rec_i32(fb, cx, rec, 'n')
    cap = _rec_i32(fb, cx, rec, 'cap')
    oa = _rec_f64(fb, cx, rec, 'oa')
    ep = _rec_f64(fb, cx, rec, 'ep')
    hv = b.cast(fb.get(rec, 'hv'), 'ent.Structure')
    inf = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))
    q = fb.reg(f64)
    ri = b.var_i32(-1)
    lost = fb.reg(i32)
    fb.op('Mov', dst=lost, src=live)
    pk_nm = _emit_pk_name(fb, b, cx, k, {PK_BKWAR: PK_NAME[PK_BKWAR], PK_GUARD: PK_NAME[PK_GUARD], PK_DMZ: PK_NAME[PK_DMZ]})
    # Load proposal site structure `sv` for site-carrying kinds (PK_DMZ, PK_GUARD)
    sv = b.var_null('ent.Structure')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_DMZ), offset='sv_g')
    sv_d = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, f'pps{PK_DMZ}', fac), fb.dyn(x))
    fb.op('SafeCast', dst=sv, src=sv_d)
    fb.op('JAlways', offset='sv_dn')
    fb.label('sv_g')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_GUARD), offset='sv_dn')
    sv_g = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, f'pps{PK_GUARD}', fac), fb.dyn(x))
    fb.op('SafeCast', dst=sv, src=sv_g)
    fb.label('sv_dn')

    pw0 = _pair_map(fb, b, cx, f'pw{WAR}', fac)
    pf0 = _pair_map(fb, b, cx, f'pf{WAR}', fac)
    pa0 = _pair_map(fb, b, cx, 'pa0', fac)
    lgm = _pair_map(fb, b, cx, 'pdl', fac)
    pbk = _pair_map(fb, b, cx, 'pbk', fac)

    def wait_row(why_lit):
        go = _uid('wlg')
        _age(fb, b, cx, lgm, x, t, go, dst=q)
        fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset='end')
        fb.label(go)
        b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
        _emit_pdec_row(fb, b, cx, helpers, fac, x, 'wait', why_lit, ri, stc, live, live, n, cap, oa, sv, hv, mp, ep, inf, rsv, vd, rec)
        fb.op('JAlways', offset='end')

    # 1. Roleplay ban (ahead of plan / bought / reserve / wake / engine checks)
    ban = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=ban, fun=helpers['rpban'], arg0=fac, arg1=x)
    fb.op('JFalse', cond=ban, offset='rp_free')
    b.put(rec, 'rowed', b.const('i32', 1))
    rpl = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('Mov', dst=rpl, src=_pair_map(fb, b, cx, f'rpl{PK_DMZ}', fac))
    fb.op('JNotEq', a=k, b=b.const('i32', PK_GUARD), offset='rpl_b')
    fb.op('Mov', dst=rpl, src=_pair_map(fb, b, cx, f'rpl{PK_GUARD}', fac))
    fb.label('rpl_b')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_BKWAR), offset='rpl_g')
    fb.op('Mov', dst=rpl, src=_pair_map(fb, b, cx, f'rpl{PK_BKWAR}', fac))
    fb.label('rpl_g')
    _age(fb, b, cx, rpl, x, t, 'rp_log', dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset='end')
    fb.label('rp_log')
    b.call('haxe.ds.ObjectMap.set', rpl, fb.dyn(x), fb.dyn(t))
    _rpblk_row(fb, b, cx, helpers, fac, x, pk_nm, sv, mp, ep, stc, live, inf)
    fb.op('JAlways', offset='end')
    fb.label('rp_free')

    # 2. Kind-specific gates: PK_BKWAR vs PK_GUARD / PK_DMZ
    fb.op('JNotEq', a=k, b=b.const('i32', PK_BKWAR), offset='non_bk')
    fb.op('JNotEq', a=stc, b=b.const('i32', ST_LEADER), offset='end')
    b2t1 = _bk_target(fb, b, cx, fac, 'gates_ok')
    fb.op('JEq', a=x, b=b2t1, offset='gates_ok')
    _phase0_stall_bypass(fb, b, cx, fac, b2t1, x, t, mp, ep, 'gates_ok', helpers=helpers, st=st)
    if 'front_budget' in helpers:
        fc1 = fb.reg(i32)
        fb.op('Call3', dst=fc1, fun=helpers['front_budget'], arg0=fac, arg1=x, arg2=b.const('i32', 1))
        fb.op('JSGt', a=fc1, b=zero, offset='gates_ok')
        wait_row('front')
    fb.op('JAlways', offset='gates_ok')

    fb.label('non_bk')
    if 'pivot_state' in helpers:
        pv = fb.reg(i32)
        fb.op('Call2', dst=pv, fun=helpers['pivot_state'], arg0=fac, arg1=x)
        fb.op('JEq', a=pv, b=b.const('i32', 1), offset='end')
    # plan_wait
    _plan_hold(fb, b, cx, fac, x, 'w_plan', t=t, mp=mp, ep=ep, helpers=helpers, st=st)
    fb.op('JAlways', offset='ok_plan')
    fb.label('w_plan')
    wait_row('plan')
    fb.label('ok_plan')
    # bought_wait
    _bought_hold(fb, b, cx, pbk, fac, x, 'w_bought')
    fb.op('JAlways', offset='ok_bought')
    fb.label('w_bought')
    wait_row('bought')
    fb.label('ok_bought')
    # reserve_wait
    fb.op('JSLte', a=rsv, b=f0, offset='ok_rsv')
    _war_funds_payable(fb, b, cx, fac, x, inf, unpayable='w_rsv', invalid='w_rsv', rsv=rsv)
    fb.op('JAlways', offset='ok_rsv')
    fb.label('w_rsv')
    wait_row('reserve')
    fb.label('ok_rsv')
    # DMZ proposals may outlive their target, its occupier or the troops staged there.
    fb.op('JNotEq', a=k, b=b.const('i32', PK_DMZ), offset='guard_aff')
    site = fb.reg(i32)
    fb.op('Call3', dst=site, fun=helpers['dmz_site'], arg0=fac, arg1=x, arg2=sv)
    fb.op('JEq', a=site, b=b.const('i32', DMZ_INVALID), offset='end')
    fb.op('JEq', a=site, b=b.const('i32', DMZ_WAIT_AUTH), offset='w_aff')
    fb.op('JAlways', offset='ok_aff')
    fb.label('guard_aff')
    fb.op('JNull', reg=sv, offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', sv), offset='end')
    fb.op('JNotEq', a=_visible_claimant(fb, b, cx, fac, sv, 'end'), b=x, offset='end')
    owner = b.call('ent.Entity.get_owner', sv)
    fb.op('JNull', reg=owner, offset='aff_neut')
    fb.op('JNotEq', a=owner, b=x, offset='end')
    need_l = _annex_cost(fb, b, cx, sv, fac, 'Liberate')
    fb.op('JSLte', a=need_l, b=f0, offset='ok_aff')
    fb.op('JSLte', a=need_l, b=emit_auth_avail(fb, b, cx, fac, AUTH_NON_DENIAL_LIB), offset='ok_aff')
    fb.op('JAlways', offset='w_aff')
    fb.label('aff_neut')
    need_a = _annex_cost(fb, b, cx, sv, fac, 'Annex')
    fb.op('JSLte', a=need_a, b=f0, offset='ok_aff')
    fb.op('JSLte', a=need_a, b=emit_auth_avail(fb, b, cx, fac, AUTH_NON_DENIAL_ANNEX), offset='ok_aff')
    fb.label('w_aff')
    wait_row('afford')
    fb.label('ok_aff')
    # front_wait(0)
    if 'front_budget' in helpers:
        fc0 = fb.reg(i32)
        fb.op('Call3', dst=fc0, fun=helpers['front_budget'], arg0=fac, arg1=x, arg2=zero)
        fb.op('JSGt', a=fc0, b=zero, offset='gates_ok')
        wait_row('front')

    # 3. Wake + UnitsInEnemyTerritory eviction
    fb.label('gates_ok')
    _war_wake_ok(fb, b, cx, fac, x, t, inf, pw0, pf0, 'end', q=q)
    _armies_hold(fb, b, cx, pa0, fac, x, 'arm_evict')
    fb.op('JAlways', offset='arm_free')
    fb.label('arm_evict')
    b.call('haxe.ds.ObjectMap.set', pw0, fb.dyn(x), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', pa0, fb.dyn(x), fb.dyn(t))
    mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb, offset='arm_wrow')
    mbz = b.call('ent.Entity.get_zone', mb)
    fb.op('JNull', reg=mbz, offset='arm_wrow')
    fb.op('JEq', a=b.field(mbz, 'owner'), b=x, offset='arm_wrow')
    arr, alen = _my_armies(fb, b, fac, 'arm_wrow')
    ek = fb.reg(i32)
    ea = _army_loop(fb, b, arr, alen, ek, 'ev_l', 'arm_wrow')
    fb.op('JNotNull', reg=b.field(ea, 'harvestComponent'), offset='ev_l')
    ez = b.call('ent.Entity.get_zone', ea)
    fb.op('JNull', reg=ez, offset='ev_l')
    fb.op('JNotEq', a=b.field(ez, 'owner'), b=x, offset='ev_l')
    _throttle(fb, b, cx, 'pwev', ea, PD_EVICT_T, 'ev_l')
    _move_to(fb, b, cx, ea, b.field(mb, 'posx'), b.field(mb, 'posy'), fac)
    fb.op('JAlways', offset='ev_l')
    fb.label('arm_wrow')
    wait_row('armies')

    # 4. Authoritative engine checkDeclareWar + declareWar
    fb.label('arm_free')
    ck = b.call('logic.state.DiplomacyManager.checkDeclareWar', dm, fac, x)
    fb.op('JNull', reg=ck, offset='end')
    fb.op('EnumIndex', dst=ri, value=ck)
    fb.op('JEq', a=ri, b=b.const('i32', succ), offset='do_war')
    fb.op('Call4', dst=fb.reg(cx.t('void')), fun=wake, arg0=fac, arg1=x, arg2=b.const('i32', WAR), arg3=ri)
    _emit_pdec_row(fb, b, cx, helpers, fac, x, 'blocked', pk_nm, ri, stc, live, live, n, cap, oa, sv, hv, mp, ep, inf, rsv, vd, rec)
    fb.op('JAlways', offset='end')

    fb.label('do_war')
    rr = b.call('logic.state.DiplomacyManager.declareWar', dm, fac, x)
    fb.op('Mov', dst=ri, src=b.const('i32', -1))
    fb.op('JNull', reg=rr, offset='w_nr')
    fb.op('EnumIndex', dst=ri, value=rr)
    fb.label('w_nr')
    fb.op('JNotEq', a=ri, b=b.const('i32', succ), offset='w_fail')
    for wm_ in (pw0, pf0, pa0):
        b.call('haxe.ds.ObjectMap.remove', wm_, fb.dyn(x))
    b.call('haxe.ds.ObjectMap.remove', _pair_map(fb, b, cx, 'rep_piv', fac), fb.dyn(x))
    # Clear WAR_RESERVE immediately when primary V_TGT war succeeds so lower-priority truces in this same pass see live budget.
    fb.op('JNotEq', a=k, b=b.const('i32', PK_BKWAR), offset='w_log')
    prim = _rec_i32(fb, cx, rec, 'prim')
    fb.op('JEq', a=prim, b=zero, offset='w_log')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, WAR_RESERVE), fb.dyn(fac))
    fb.op('JAlways', offset='w_log')
    fb.label('w_fail')
    fb.op('Call4', dst=fb.reg(cx.t('void')), fun=wake, arg0=fac, arg1=x, arg2=b.const('i32', WAR), arg3=ri)
    fb.label('w_log')
    b.put(rec, 'acted', k)
    fb.op('Bool', dst=done_b, value=True)
    # Producer-format action row
    fb.op('JNotEq', a=k, b=b.const('i32', PK_DMZ), offset='ar_g')
    _log_ev(fb, b, cx, helpers, 'dmz', [('f', fb.get(fac, 'kind')), ('act', 'war'), ('vs', fb.get(x, 'kind')),
                                        ('n', n), ('cap', cap), ('r', ri), ('M', mp), ('E', ep)])
    fb.op('JAlways', offset='ar_dn')
    fb.label('ar_g')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_GUARD), offset='ar_b')
    _log_ev(fb, b, cx, helpers, 'pguard', [('f', fb.get(fac, 'kind')), ('act', 'war'), ('vs', fb.get(x, 'kind')),
                                           ('s', sv), ('r', ri), ('M', mp), ('E', ep)])
    fb.op('JAlways', offset='ar_dn')
    fb.label('ar_b')
    _log_ev(fb, b, cx, helpers, 'bkill', [('f', fb.get(fac, 'kind')), ('act', 'war'), ('tgt', fb.get(x, 'kind')),
                                          ('r', fb.dyn(ri))])
    fb.label('ar_dn')
    # lost = live - (1 << (k - 1))
    bit = fb.reg(i32)
    sh = fb.reg(i32)
    fb.op('Sub', dst=sh, a=k, b=b.const('i32', 1))
    fb.op('Shl', dst=bit, a=b.const('i32', 1), b=sh)
    fb.op('Sub', dst=lost, a=live, b=bit)
    _emit_pdec_row(fb, b, cx, helpers, fac, x, 'war', pk_nm, ri, stc, live, lost, n, cap, oa, sv, hv, mp, ep, inf, rsv, vd, rec)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=done_b)
    fid = fb.build()
    cx._emitted_ids.add(fid)
    return fid


def build_pair_exec_pact(cx, helpers, wake, succ, style_t, snames):
    """aimod_pexec_pact(mil, st, fac, rec, k, t, mp, rsv, vd) -> bool.
    Dispatches one pact/force proposal (`PK_PLEDGE`, `PK_BREAK`, `PK_FORCE`, `PK_TRUCE`, `PK_CONSOL`, `PK_STAND`)
    for peer snapshot `rec`, re-reading live `State.areAtWar` and `Influence` at dispatch time."""
    from rules.contender import emit_crisis_coalition_ok
    from rules.frontcap import build_consol_buf
    from rules.pairs import (
        FORCE, PK_BREAK, PK_CONSOL, PK_FORCE, PK_NAME, PK_PLEDGE, PK_STAND, PK_TRUCE,
        SP_FLOOR, ST_LEADER, ST_NONE, ST_PARTNER, TRUCE,
    )
    from rules.peace import _main_base_siege_counts
    from rules.peacepledge import emit_peace_mark_offered
    f64, i32 = cx.t('f64'), cx.t('i32')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('logic.state.State'), cx.t('ent.Faction'),
                 cx.t('dyn'), i32, f64, f64, f64, i32], cx.t('bool'))
    b = B(fb)
    _mil, st, fac, rec, k, t, mp, rsv, vd = 0, 1, 2, 3, 4, 5, 6, 7, 8
    done_b = b.var_bool(False)
    guard = fb.try_()
    tm = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm, offset='end')
    x = b.cast(fb.get(rec, 'x'), 'ent.Faction')
    fb.op('JNull', reg=x, offset='end')
    zero = b.const('i32', 0)
    f0 = b.const('f64', 0)
    # Live war & Influence checks at dispatch time
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset='end')
    stc = _rec_i32(fb, cx, rec, 'stc')
    live = _rec_i32(fb, cx, rec, 'live')
    n = _rec_i32(fb, cx, rec, 'n')
    cap = _rec_i32(fb, cx, rec, 'cap')
    oa = _rec_f64(fb, cx, rec, 'oa')
    ep = _rec_f64(fb, cx, rec, 'ep')
    hv = b.cast(fb.get(rec, 'hv'), 'ent.Structure')
    pcmd_c = fb.get(rec, 'pcmd')
    inf = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))
    break_peer = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, BREAK_TARGET), fb.dyn(fac))
    q = fb.reg(f64)
    ri = b.var_i32(-1)
    tri = fb.reg(i32)
    lost = fb.reg(i32)
    fb.op('Mov', dst=lost, src=live)
    pk_nm = _emit_pk_name(fb, b, cx, k, {
        PK_PLEDGE: PK_NAME[PK_PLEDGE], PK_BREAK: PK_NAME[PK_BREAK], PK_FORCE: PK_NAME[PK_FORCE],
        PK_TRUCE: PK_NAME[PK_TRUCE], PK_CONSOL: PK_NAME[PK_CONSOL], PK_STAND: PK_NAME[PK_STAND],
    })
    sv = b.var_null('ent.Structure')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_FORCE), offset='sv_dn')
    sv_f = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, f'pps{PK_FORCE}', fac), fb.dyn(x))
    fb.op('SafeCast', dst=sv, src=sv_f)
    fb.label('sv_dn')

    cls = b.var_i32(TRUCE)
    style = fb.reg(style_t)
    fb.op('MakeEnum', dst=style, construct=snames.index('Normal'), args=[])
    fb.op('JNotEq', a=k, b=b.const('i32', PK_FORCE), offset='cls_ok')
    fb.op('Mov', dst=cls, src=b.const('i32', FORCE))
    fb.op('MakeEnum', dst=style, construct=snames.index('ForcePeace'), args=[])
    fb.label('cls_ok')

    pwk_t, pfn_t = _pair_map(fb, b, cx, f'pw{TRUCE}', fac), _pair_map(fb, b, cx, f'pf{TRUCE}', fac)
    pwk_f, pfn_f = _pair_map(fb, b, cx, f'pw{FORCE}', fac), _pair_map(fb, b, cx, f'pf{FORCE}', fac)
    pwk_m = fb.reg(cx.t('haxe.ds.ObjectMap'))
    pfn_m = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('Mov', dst=pwk_m, src=pwk_t)
    fb.op('Mov', dst=pfn_m, src=pfn_t)
    fb.op('JNotEq', a=k, b=b.const('i32', PK_FORCE), offset='pm_ok')
    fb.op('Mov', dst=pwk_m, src=pwk_f)
    fb.op('Mov', dst=pfn_m, src=pfn_f)
    fb.label('pm_ok')
    pto, lgm, pbk = (_pair_map(fb, b, cx, nm, fac) for nm in ('pto', 'pdl', 'pbk'))
    fpb = _global_map(fb, b, cx, 'fpeace')

    def wait_row(why_lit):
        go = _uid('plg')
        _age(fb, b, cx, lgm, x, t, go, dst=q)
        fb.op('JSLt', a=q, b=b.const('f64', PD_LOG), offset='end')
        fb.label(go)
        b.call('haxe.ds.ObjectMap.set', lgm, fb.dyn(x), fb.dyn(t))
        _emit_pdec_row(fb, b, cx, helpers, fac, x, 'wait', why_lit, ri, stc, live, live, n, cap, oa, sv, hv, mp, ep, inf, rsv, vd, rec)
        fb.op('JAlways', offset='end')

    # 1. Held-siege & competing capital-break guards for routine pacts (PK_TRUCE, PK_STAND, PK_CONSOL)
    fb.op('JEq', a=k, b=b.const('i32', PK_TRUCE), offset='chk_rout')
    fb.op('JEq', a=k, b=b.const('i32', PK_STAND), offset='chk_rout')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_CONSOL), offset='chk_kind')
    fb.label('chk_rout')
    fb.op('JNotNull', reg=hv, offset='end')
    fb.op('JEq', a=break_peer, b=fb.dyn(x), offset='end')

    # 2. Kind-specific stance & leader eligibility
    fb.label('chk_kind')
    fb.op('JEq', a=k, b=b.const('i32', PK_PLEDGE), offset='elig_ok')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_TRUCE), offset='ck_std')
    bks.plan_voluntary(fb, b, cx, fac, 'tr_nv')
    fb.op('JAlways', offset='end')
    fb.label('tr_nv')
    fb.op('JEq', a=stc, b=b.const('i32', ST_PARTNER), offset='elig_ok')
    fb.op('JNotEq', a=stc, b=b.const('i32', ST_LEADER), offset='tr_nl')
    emit_crisis_coalition_ok(fb, b, cx, fac, x, 'elig_ok', 'end', st=st)
    fb.label('tr_nl')
    bks.plan_level_below(fb, b, cx, fac, 2, 'end')
    fb.op('JAlways', offset='elig_ok')

    fb.label('ck_std')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_STAND), offset='ck_oth')
    fb.op('JNotEq', a=stc, b=b.const('i32', ST_NONE), offset='end')
    fb.op('JAlways', offset='elig_ok')

    fb.label('ck_oth')  # PK_BREAK, PK_FORCE, PK_CONSOL
    fb.op('JEq', a=stc, b=b.const('i32', ST_LEADER), offset='end')
    for mname in (bks.LEADER, 'bkcand'):
        sk_ = _uid('bkm')
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mname), fb.dyn(st))
        fb.op('JNull', reg=mv, offset=sk_)
        fb.op('JEq', a=b.as_a(mv, 'ent.Faction', sk_), b=x, offset='oth_lhit')
        fb.label(sk_)
    fb.op('JAlways', offset='elig_ok')
    fb.label('oth_lhit')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_BREAK), offset='end')
    btot, bunb, bdmg = fb.reg(i32), fb.reg(i32), fb.reg(cx.t('bool'))
    _main_base_siege_counts(fb, b, cx, fac, st, btot, bunb, bdmg)
    fb.op('JSLte', a=btot, b=zero, offset='end')
    fb.op('JSGt', a=bunb, b=zero, offset='end')
    fb.op('JTrue', cond=bdmg, offset='elig_ok')
    if 'spare_pw' in helpers:
        bsp = fb.reg(f64)
        fb.op('Call1', dst=bsp, fun=helpers['spare_pw'], arg0=fac)
        fb.op('JSLt', a=bsp, b=f0, offset='elig_ok')
    fb.op('JAlways', offset='end')

    # 3. Wake check (TRUCE or FORCE class)
    fb.label('elig_ok')
    _map_val(fb, b, cx, pwk_m, x, 'wk_f', dst=q)
    fb.op('JSLt', a=t, b=q, offset='end')
    fb.label('wk_f')
    _map_val(fb, b, cx, pfn_m, x, 'wk_ok', dst=q)
    fb.op('JSLt', a=inf, b=q, offset='end')
    fb.label('wk_ok')

    # 4. Pending incoming request check (all non-FORCE pacts)
    fb.op('JEq', a=k, b=b.const('i32', PK_FORCE), offset='force_chk')
    reqs = b.cast(fb.get(tm, 'tradeRequests', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=reqs, offset='quote_chk')
    ik = b.var_i32(0)
    b.loop_head('inl')
    fb.op('JSGte', a=ik, b=b.field(reqs, 'length'), offset='quote_chk')
    rq = b.call('hl.types.ArrayObj.getDyn', reqs, ik)
    fb.op('Incr', dst=ik)
    fb.op('JNull', reg=rq, offset='inl')
    fb.op('JNotEq', a=b.cast(fb.get(rq, 'sendRes', 'object'), 'ent.Object'), b=x, offset='inl')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_PLEDGE), offset='end')
    for pside in ('sendRes', 'receiveRes'):
        ptx = b.call('$Std.string', fb.get(rq, pside, 'treaties'))
        fb.op('JNull', reg=ptx, offset='inl')
        fb.op('JNotEq', a=b.call('String.__compare', ptx, fb.dyn(fb.string('[ImproveRelations]'))),
              b=zero, offset='inl')
    fb.op('JAlways', offset='end')

    # 4b. ForcePeace pacing & village-vs-capital guard
    fb.label('force_chk')
    fb.op('JNotEq', a=break_peer, b=fb.dyn(x), offset='f_pace')
    fb.op('JNotNull', reg=sv, offset='end')
    fb.label('f_pace')
    _age(fb, b, cx, fpb, fac, t, 'quote_chk', dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', FP_RETRY), offset='end')

    # 5. Live engine quote + kind-specific Influence reserves / floors / cap
    fb.label('quote_chk')
    pquote = _pact_quote(fb, b, cx, tm, fac, x, False)
    fb.op('JNotEq', a=k, b=b.const('i32', PK_FORCE), offset='q_brk')
    pn = b.var_null('ent.Player')
    _add_qty(fb, b, cx, pquote, b.call('logic.TradeManager.getForceTreatyRes', tm, pn, fb.string('ImproveRelations')))
    fb.label('q_brk')
    fb.op('JEq', a=k, b=b.const('i32', PK_TRUCE), offset='q_br_chk')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_FORCE), offset='q_tr')
    fb.label('q_br_chk')
    fb.op('JNull', reg=break_peer, offset='q_tr')
    fb.op('JEq', a=break_peer, b=fb.dyn(x), offset='q_tr')
    br_r = fb.reg(f64)
    _map_val(fb, b, cx, _global_map(fb, b, cx, BREAK_RESERVE), fac, 'q_tr', dst=br_r)
    fb.op('Add', dst=pquote, a=pquote, b=br_r)
    fb.label('q_tr')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_TRUCE), offset='q_con')
    wr_tr = emit_inf_reserve(fb, b, cx, fac, mode=INF_WAR)
    fb.op('Add', dst=pquote, a=pquote, b=wr_tr)
    fb.label('q_con')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_CONSOL), offset='q_plg')
    cbuf = fb.reg(f64)
    fb.op('Call1', dst=cbuf, fun=build_consol_buf(cx), arg0=fac)
    fb.op('Add', dst=pquote, a=pquote, b=rsv)
    fb.op('Add', dst=pquote, a=pquote, b=cbuf)
    fb.label('q_plg')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_PLEDGE), offset='q_std')
    pc_ci, pc_cf = fb.reg(i32), fb.reg(f64)
    fb.op('DynGet', dst=pc_ci, obj=pcmd_c, field=cx.s('maxInf'))
    fb.op('ToSFloat', dst=pc_cf, src=pc_ci)
    fb.op('JSLte', a=pquote, b=pc_cf, offset='q_std')
    wait_row('cap')
    fb.label('q_std')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_STAND), offset='q_cmp')
    sfl = fb.reg(f64)
    _map_val(fb, b, cx, _global_map(fb, b, cx, SP_FLOOR), fac, 'end', dst=sfl)
    fb.op('Add', dst=pquote, a=pquote, b=sfl)
    fb.label('q_cmp')
    fb.op('JSGte', a=inf, b=pquote, offset='q_ok')
    wait_row('quote')

    # 6. Shared trade-draft guard + engine checkStartTrade / startTrade / sendTrade
    fb.label('q_ok')
    tb_ = _age(fb, b, cx, _global_map(fb, b, cx, bks.T_BUSY), fac, t, 'tb_ok')
    fb.op('JSLt', a=tb_, b=b.const('f64', TR_BUSY), offset='end')
    fb.label('tb_ok')
    xo = fb.reg(cx.t('ent.Object'))
    fb.op('Mov', dst=xo, src=x)
    fb.op('EnumIndex', dst=tri, value=b.call('logic.TradeManager.checkStartTrade', tm, xo))
    fb.op('JEq', a=tri, b=b.const('i32', succ), offset='pck')
    fb.op('Mov', dst=ri, src=tri)
    fb.op('Call4', dst=fb.reg(cx.t('void')), fun=wake, arg0=fac, arg1=x, arg2=cls, arg3=ri)
    _emit_pdec_row(fb, b, cx, helpers, fac, x, 'blocked', pk_nm, ri, stc, live, live, n, cap, oa, sv, hv, mp, ep, inf, rsv, vd, rec)
    fb.op('JAlways', offset='end')
    fb.label('pck')
    _skip_trade_draft(fb, b, cx, tm, 'end')
    b.call('logic.TradeManager.startTrade', tm, xo)
    trade = b.field(tm, 'activeTrade')
    fb.op('JNull', reg=trade, offset='end')
    b.call('logic.TradeManager.addTreaty', tm, fb.string('ImproveRelations'), fac)
    fb.op('EnumIndex', dst=ri, value=b.call('logic.TradeManager.sendTrade', tm, trade, style))
    fb.op('JEq', a=ri, b=b.const('i32', succ), offset='psn')
    b.call('logic.TradeManager.resetTrade', tm, trade)
    fb.op('Call4', dst=fb.reg(cx.t('void')), fun=wake, arg0=fac, arg1=x, arg2=cls, arg3=ri)
    fb.op('JAlways', offset='pdn')
    fb.label('psn')
    b.call('haxe.ds.ObjectMap.set', pto, fb.dyn(x), fb.dyn(t))
    fa = fb.reg(f64)
    fb.op('Add', dst=fa, a=t, b=b.const('f64', PD_HOLD))
    b.call('haxe.ds.ObjectMap.set', pwk_m, fb.dyn(x), fb.dyn(fa))
    b.call('haxe.ds.ObjectMap.remove', pfn_m, fb.dyn(x))
    fb.op('JNotEq', a=k, b=b.const('i32', PK_FORCE), offset='ps_plg')
    b.call('haxe.ds.ObjectMap.set', fpb, fb.dyn(fac), fb.dyn(t))
    fb.op('JNull', reg=sv, offset='pdn')
    b.call('haxe.ds.ObjectMap.set', pbk, fb.dyn(x), fb.dyn(sv))
    fb.op('JAlways', offset='pdn')
    fb.label('ps_plg')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_PLEDGE), offset='pdn')
    emit_peace_mark_offered(fb, b, cx, helpers, fac, x, pcmd_c, t, pquote)
    fb.label('pdn')
    b.put(rec, 'acted', k)
    fb.op('Bool', dst=done_b, value=True)
    # Producer-format action rows
    fb.op('JNotEq', a=k, b=b.const('i32', PK_TRUCE), offset='pa_f')
    _log_ev(fb, b, cx, helpers, 'bkill', [('f', fb.get(fac, 'kind')), ('act', 'truce'), ('to', fb.get(x, 'kind')),
                                          ('r', fb.dyn(ri))])
    fb.op('JAlways', offset='pa_dn')
    fb.label('pa_f')
    fb.op('JNotEq', a=k, b=b.const('i32', PK_FORCE), offset='pa_dn')
    _log_ev(fb, b, cx, helpers, 'fpeace', [('f', fb.get(fac, 'kind')), ('to', fb.get(x, 'kind')), ('s', sv), ('r', ri)])
    fb.label('pa_dn')
    act_s = fb.reg(cx.t('String'))
    fb.op('Mov', dst=act_s, src=fb.string('truce'))
    fb.op('JNotEq', a=k, b=b.const('i32', PK_FORCE), offset='pa_as')
    fb.op('Mov', dst=act_s, src=fb.string('force'))
    fb.label('pa_as')
    bit = fb.reg(i32)
    sh = fb.reg(i32)
    fb.op('Sub', dst=sh, a=k, b=b.const('i32', 1))
    fb.op('Shl', dst=bit, a=b.const('i32', 1), b=sh)
    fb.op('Sub', dst=lost, a=live, b=bit)
    _emit_pdec_row(fb, b, cx, helpers, fac, x, act_s, pk_nm, ri, stc, live, lost, n, cap, oa, sv, hv, mp, ep, inf, rsv, vd, rec)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=done_b)
    fid = fb.build()
    cx._emitted_ids.add(fid)
    return fid
