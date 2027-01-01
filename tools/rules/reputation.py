"""Observable reputation, cooperation, timed silent pivots, and anti-sucker defense (Step 31b Pillar 1).
100% public / own-faction observable (never reads `combatobs.cdmg` or another AI's private `bkv`/`vtgt`).
Auto-swept maps: `rep_sc` (f64 [-100,+100]), `rep_brk`, `rep_wact` (sym), `rep_piv` (`_pair_map`),
`rep_vown`, `rep_vsig` (`_global_map` on villages)."""
from rules.common import *  # noqa: F401,F403
from rules.armyclaims import _bk_target, _bk_target2
from rules import bkstate as bks
from rules.council.obj import _pair_map
from rules.council.smart import FACTION_MALUSES, GLOBAL_BONUSES
from rules.dmz import DMZ_INVALID, DMZ_OBS_FRESH
from rules.pairs import propose, PK_BKWAR, PK_DMZ
from rules.paircost import _war_funds_payable
from rules.warready import build_war_ready
from rules.vgate import vanilla_gate

REP_T, REP_WACT_TTL, REP_DECAY, REP_PIV_TTL, REP_LOG_T, REP_VOTE_MIN = 10, 120.0, 0.995, 60.0, 60.0, 30
REP_SC, REP_BRK, REP_WACT, REP_PIV, REP_VOWN, REP_VSIG = 'rep_sc', 'rep_brk', 'rep_wact', 'rep_piv', 'rep_vown', 'rep_vsig'
PIV_NONE, PIV_CONCEAL, PIV_STRIKE = 0, 1, 2
TRUST_TRUCE, TRUST_PACT, TRUST_CONSOL, TRUST_PARTNER = 0, 1, 2, 3
COOP_ETA_D, COOP_LEAD_ETA_D, COOP_LEAD_GAP_D, COOP_CH_MAX, COOP_SC_MIN, COOP_BRK_TTL = 75.0, 45.0, 20.0, 0.25, -15.0, 300.0
PIV_ETA_D, PIV_MIN_ARMIES, PIV_FPOW_K, PIV_BASE_HP, PIV_STAND_MIN = 75.0, 4, 1.45, 0.35, 280.0
PIV_MIN_EP, PIV_TREATY_K, PIV_TREATY_DMZN = 50000.0, 1.65, 2
PIV_TREATIES = ('TradeAgreement', 'ResearchAgreement', 'PoliticalAgreement')
RWA_GRACE_T = 120.0  # s: fresh areAtWar grace window so newly declared allies aren't immediately rejected
BSTG_MIN_N, BSTG_PW_K, BSTG_R = 3, 0.35, 300.0  # border-staging warning: >=3 visible combat armies (>=35% my_pw) within 300u
CR, HRES = 'logic.state.CouncilResolution.', '$HResolutions.'


def _cached_fn(cx, key, arg_ts, ret_t, body, *, init=None, pair_guard=True, need_st=True):
    fid = cx.__dict__.get(key)
    if fid is not None:
        return fid
    rt = cx.t(ret_t) if isinstance(ret_t, str) else ret_t
    fb = FB(cx, [cx.t(t) if isinstance(t, str) else t for t in arg_ts], rt)
    b = B(fb)
    res = fb.reg(rt)
    if init is not None:
        fb.op('Bool', dst=res, value=init) if isinstance(init, bool) else fb.op('Mov', dst=res, src=b.const(ret_t, init))
    guard = fb.try_()
    if pair_guard:
        _jnull(fb, 'end', 0, 1)
        fb.op('JEq', a=0, b=1, offset='end')
    st = _state(fb, b, cx) if need_st else None
    if st is not None:
        fb.op('JNull', reg=st, offset='end')
    body(fb, b, res, st)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    cx.__dict__[key] = fid = fb.build()
    return fid


def _jnull(fb, lbl, *regs):
    for r_ in regs:
        fb.op('JNull', reg=r_, offset=lbl)


def _mset(fb, b, m, k, v=None):
    b.call('haxe.ds.ObjectMap.remove', m, fb.dyn(k)) if v is None else b.call('haxe.ds.ObjectMap.set', m, fb.dyn(k), fb.dyn(v))


def _mget_fac(fb, b, mp, key, dst):
    u = _uid('rmf')
    fb.op('Null', dst=dst)
    v = b.call('haxe.ds.ObjectMap.get', mp, fb.dyn(key))
    fb.op('JNull', reg=v, offset=u)
    fb.op('Mov', dst=dst, src=b.as_a(v, 'ent.Faction', u))
    fb.label(u)


def _f64_or(fb, b, cx, mp, key, default, dst):
    u = _uid('rfo')
    fb.op('Mov', dst=dst, src=b.const('f64', default))
    _map_val(fb, b, cx, mp, key, u, dst=dst)
    fb.label(u)


def _clamp(fb, b, reg, lo=None, hi=None):
    for bound, op in ((hi, 'JSLte'), (lo, 'JSGte')):
        if bound is not None:
            u = _uid('rcl')
            fb.op(op, a=reg, b=b.const('f64', bound), offset=u)
            fb.op('Mov', dst=reg, src=b.const('f64', bound))
            fb.label(u)


def _siege_fac(fb, b, s, dst):
    u = _uid('rsg')
    fb.op('Null', dst=dst)
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset=u)
    fb.op('Mov', dst=dst, src=b.field(sg, 'besiegingFaction'))
    fb.op('JNotNull', reg=dst, offset=u)
    fb.op('Mov', dst=dst, src=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg))
    fb.label(u)


def _stamp_wact(fb, b, cx, a, c, t):
    u = _uid('rwa')
    _jnull(fb, u, a, c)
    fb.op('JEq', a=a, b=c, offset=u)
    _jnull(fb, u, b.call('ent.Faction.get_mainBase', a), b.call('ent.Faction.get_mainBase', c))
    for x_, y_ in ((a, c), (c, a)):
        _mset(fb, b, _pair_map(fb, b, cx, REP_WACT, x_), y_, t)
    fb.label(u)


def _arr_begin(fb, b, cx, arr, idx_r, lp, end):
    fb.op('Mov', dst=idx_r, src=b.const('i32', 0))
    b.loop_head(lp)
    fb.op('JSGte', a=idx_r, b=b.field(arr, 'length'), offset=end)


def _fl_begin(fb, b, cx, facs, idx_r, x_r, lp, end, nx, skips=(), alive=True):
    _arr_begin(fb, b, cx, facs, idx_r, lp, end)
    fb.op('Mov', dst=x_r, src=b.as_a(b.call('hl.types.ArrayObj.getDyn', facs, idx_r), 'ent.Faction', nx))
    for s_ in skips:
        fb.op('JEq', a=x_r, b=s_, offset=nx)
    if alive:
        fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x_r), offset=nx)


def _fl_end(fb, idx_r, lp, nx):
    fb.label(nx)
    fb.op('Incr', dst=idx_r)
    fb.op('JAlways', offset=lp)


def _has_active_treaty(fb, b, cx, st, a, c, dst):
    u, dm = _uid('rht'), b.field(st, 'diplomacy')
    fb.op('Bool', dst=dst, value=False)
    fb.op('JNull', reg=dm, offset=u + 'dn')
    for tnm in PIV_TREATIES:
        fb.op('JTrue', cond=b.call('logic.state.DiplomacyManager.hasTreatyWith', dm, fb.string(tnm), a, c), offset=u + 'y')
    fb.op('JAlways', offset=u + 'dn')
    fb.label(u + 'y')
    fb.op('Bool', dst=dst, value=True)
    fb.label(u + 'dn')


def _find_border_vil(fb, b, cx, st, helpers, fac, peer, dst_v):
    """Prefer a funded, locally supported border action, then the shortest walk from our land."""
    u, vils = _uid('fbv'), b.field(st, 'villages')
    fb.op('Null', dst=dst_v)
    fb.op('JNull', reg=vils, offset=u + 'dn')
    vi = fb.reg(cx.t('i32'))
    rank, best = fb.reg(cx.t('i32')), b.var_i32(DMZ_INVALID)
    bd, d = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    ve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=bd, src=b.const('f64', 1e9))
    _arr_begin(fb, b, cx, vils, vi, u + 'lp', u + 'dn')
    v = b.as_a(b.call('hl.types.ArrayObj.getDyn', vils, vi), 'ent.Structure', u + 'nx')
    fb.op('Mov', dst=ve, src=v)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=peer, offset=u + 'nx')
    fb.op('Call3', dst=rank, fun=helpers['dmz_site'], arg0=fac, arg1=peer, arg2=v)
    fb.op('JEq', a=rank, b=b.const('i32', DMZ_INVALID), offset=u + 'nx')
    fb.op('JSLt', a=rank, b=best, offset=u + 'nx')
    fb.op('Call2', dst=d, fun=helpers['land'], arg0=fac, arg1=ve)
    fb.op('JSGt', a=rank, b=best, offset=u + 'pick')
    fb.op('JSGte', a=d, b=bd, offset=u + 'nx')
    fb.label(u + 'pick')
    fb.op('Mov', dst=best, src=rank)
    fb.op('Mov', dst=bd, src=d)
    fb.op('Mov', dst=dst_v, src=v)
    _fl_end(fb, vi, u + 'lp', u + 'nx')
    fb.label(u + 'dn')


def _emit_path_a(fb, b, cx, st, fac, peer, dst_urg, dst_is_bk=None):
    from rules.frontcap import FC_URG_VOL, FC_URG_SEC, FC_URG_PRIM
    u = _uid('rpa')
    fb.op('Mov', dst=dst_urg, src=b.const('i32', FC_URG_VOL))
    if dst_is_bk is not None:
        fb.op('Bool', dst=dst_is_bk, value=False)
    for fn, urg_v, nxt in ((_bk_target, FC_URG_PRIM, u + 't2'), (_bk_target2, FC_URG_SEC, u + 'bl')):
        fb.op('JNotEq', a=fn(fb, b, cx, fac, nxt), b=peer, offset=nxt)
        fb.op('Mov', dst=dst_urg, src=b.const('i32', urg_v))
        if dst_is_bk is not None:
            fb.op('Bool', dst=dst_is_bk, value=True)
        fb.op('JAlways', offset=u + 'dn')
        fb.label(nxt)
    blv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.LEADER), fb.dyn(st))
    fb.op('JNull', reg=blv, offset=u + 'et')
    fb.op('JNotEq', a=b.as_a(blv, 'ent.Faction', u + 'et'), b=peer, offset=u + 'et')
    fb.op('Mov', dst=dst_urg, src=b.const('i32', FC_URG_SEC))
    fb.op('JAlways', offset=u + 'dn')
    fb.label(u + 'et')
    et = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), peer, u + 'dn', dst=et)
    fb.op('JSGt', a=et, b=b.const('f64', PIV_ETA_D), offset=u + 'dn')
    fb.op('Mov', dst=dst_urg, src=b.const('i32', FC_URG_SEC))
    fb.label(u + 'dn')


def _emit_pivot_guards(fb, b, cx, helpers, st, fail):
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, 0, 1), offset=fail)
    if 'rpban' in helpers:
        ban = fb.reg(cx.t('bool'))
        fb.op('Call2', dst=ban, fun=helpers['rpban'], arg0=0, arg1=1)
        fb.op('JTrue', cond=ban, offset=fail)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(0)), offset=fail)


def _emit_war_hp_scan(fb, b, cx, st, fail, *, wact_fn=None, out_hot=None):
    u, facs = _uid('rwh'), b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=fail)
    fi_, xf = fb.reg(cx.t('i32')), fb.reg(cx.t('ent.Faction'))
    wa = fb.reg(cx.t('bool')) if wact_fn is not None else None
    if out_hot is not None:
        fb.op('Bool', dst=out_hot, value=False)
    _fl_begin(fb, b, cx, facs, fi_, xf, u + 'l', u + 'd', u + 'n', skips=(0,))
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, xf), offset=u + 'h')
    fb.op('JSGt', a=b.call('ent.Entity.get_lifeRatio', b.call('ent.Faction.get_mainBase', xf)),
          b=_ratio(fb, b, PIV_BASE_HP), offset=fail)
    fb.label(u + 'h')
    if wact_fn is not None and out_hot is not None:
        fb.op('JEq', a=xf, b=1, offset=u + 'n')
        fb.op('Call2', dst=wa, fun=wact_fn, arg0=1, arg1=xf)
        fb.op('JFalse', cond=wa, offset=u + 'n')
        fb.op('Bool', dst=out_hot, value=True)
    _fl_end(fb, fi_, u + 'l', u + 'n')
    fb.label(u + 'd')


def build_rep_delta(cx):
    """aimod_rep_delta(fac, peer, delta: f64, mark_brk: bool) -> void."""
    def body(fb, b, _res, st):
        scm, sc = _pair_map(fb, b, cx, REP_SC, 0), fb.reg(cx.t('f64'))
        _f64_or(fb, b, cx, scm, 1, 0, sc)
        fb.op('Add', dst=sc, a=sc, b=2)
        _clamp(fb, b, sc, -100, 100)
        _mset(fb, b, scm, 1, sc)
        fb.op('JFalse', cond=3, offset='end')
        _mset(fb, b, _pair_map(fb, b, cx, REP_BRK, 0), 1, b.field(st, 'time'))
    return _cached_fn(cx, '_rep_delta_fid', ['ent.Faction', 'ent.Faction', 'f64', 'bool'], 'void', body)


def build_rep_war(cx):
    """aimod_rep_war(instigator, victim, had_treaty: bool) -> void."""
    delta_fn = build_rep_delta(cx)
    def body(fb, b, void, _st):
        d, bt = fb.reg(cx.t('f64')), fb.reg(cx.t('bool'))
        fb.op('Mov', dst=d, src=b.const('f64', -35))
        fb.op('JFalse', cond=2, offset='go')
        fb.op('Mov', dst=d, src=b.const('f64', -50))
        fb.label('go')
        fb.op('Bool', dst=bt, value=True)
        fb.op('Call4', dst=void, fun=delta_fn, arg0=1, arg1=0, arg2=d, arg3=bt)
        _mset(fb, b, _pair_map(fb, b, cx, REP_PIV, 0), 1)
    return _cached_fn(cx, '_rep_war_fid', ['ent.Faction', 'ent.Faction', 'bool'], 'void', body, need_st=False)


def build_rep_treaty(cx):
    """aimod_rep_treaty(f1, f2, kind: String) -> void."""
    delta_fn = build_rep_delta(cx)
    def body(fb, b, void, st):
        bkl, other = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
        _mget_fac(fb, b, _global_map(fb, b, cx, bks.LEADER), st, bkl)
        fb.op('JNull', reg=bkl, offset='end')
        fb.op('Mov', dst=other, src=1)
        fb.op('JEq', a=0, b=bkl, offset='sc')
        fb.op('JNotEq', a=1, b=bkl, offset='end')
        fb.op('Mov', dst=other, src=0)
        fb.label('sc')
        facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=facs, offset='end')
        i, x, bf = fb.reg(cx.t('i32')), fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('bool'))
        fb.op('Bool', dst=bf, value=False)
        _fl_begin(fb, b, cx, facs, i, x, 'lp', 'end', 'nx', skips=(bkl, other))
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, x, bkl), offset='nx')
        fb.op('Call4', dst=void, fun=delta_fn, arg0=x, arg1=other, arg2=b.const('f64', -15), arg3=bf)
        _fl_end(fb, i, 'lp', 'nx')
    return _cached_fn(cx, '_rep_treaty_fid', ['ent.Faction', 'ent.Faction', 'String'], 'void', body)


def build_rep_council(cx):
    """aimod_rep_council(st, lr, facs2) -> void: council vote reputation updates (voteCount >= 30)."""
    delta_fn = build_rep_delta(cx)
    lr_t = cx.code.types[cx.fn('logic.state.LandsraadManager.getLastCouncilResolutions').type.value].definition.ret.value
    def body(fb, b, void, _st):
        i32, zi, one, bf = cx.t('i32'), b.const('i32', 0), b.const('i32', 1), fb.reg(cx.t('bool'))
        _jnull(fb, 'end', 0, 1, 2)
        fb.op('Bool', dst=bf, value=False)
        bkl = fb.reg(cx.t('ent.Faction'))
        _mget_fac(fb, b, _global_map(fb, b, cx, bks.LEADER), 0, bkl)
        mb = cx.code.types[cx.t('EResolutionChoice')].definition
        fi = [c.name.resolve(cx.code) for c in mb.constructs].index('RCFaction')
        ri, xi, di, yi, kind_c, vc, eix = (fb.reg(i32) for _ in range(7))
        r, x, y = fb.reg(cx.t('logic.state.CouncilResolution')), fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
        tgt = fb.reg(mb.constructs[fi].params[0].value)
        _arr_begin(fb, b, cx, 1, ri, 'rl', 'end')
        fb.op('Mov', dst=r, src=b.as_a(b.call('hl.types.ArrayObj.getDyn', 1, ri), 'logic.state.CouncilResolution', 'rnx'))
        kd = b.cast(fb.get(r, 'kind'), 'String')
        fb.op('JNull', reg=kd, offset='rnx')
        fb.op('Mov', dst=kind_c, src=b.const('i32', 2))
        fb.op('JTrue', cond=b.call(HRES + 'isCharter', kd), offset='rok')
        for kv, names in ((2, GLOBAL_BONUSES), (1, FACTION_MALUSES)):
            fb.op('Mov', dst=kind_c, src=b.const('i32', kv))
            for nm in names:
                fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(nm))), b=zi, offset='rok')
        fb.op('JAlways', offset='rnx')
        fb.label('rok')
        _fl_begin(fb, b, cx, 2, xi, x, 'xl', 'rnx', 'xnx')
        det = b.call(CR + 'getPlayerVoteDetails', r, x)
        fb.op('JNull', reg=det, offset='xnx')
        _arr_begin(fb, b, cx, det, di, 'dl', 'xnx')
        de = b.call('hl.types.ArrayObj.getDyn', det, di)
        fb.op('Incr', dst=di)
        fb.op('JNull', reg=de, offset='dl')
        vcd, ocd = fb.get(de, 'voteCount'), fb.get(de, 'voteOption')
        _jnull(fb, 'dl', vcd, ocd)
        fb.op('SafeCast', dst=vc, src=vcd)
        fb.op('JSLt', a=vc, b=b.const('i32', REP_VOTE_MIN), offset='dl')
        ec = b.cast(ocd, 'EResolutionChoice')
        fb.op('EnumIndex', dst=eix, value=ec)
        fb.op('JNotEq', a=eix, b=b.const('i32', fi), offset='dl')
        fb.op('EnumField', dst=tgt, value=ec, construct=fi, field=0)
        fb.op('JNull', reg=tgt, offset='dl')
        fb.op('JEq', a=tgt, b=x, offset='dl')
        fb.op('JNotEq', a=kind_c, b=one, offset='bon')
        fb.op('Call4', dst=void, fun=delta_fn, arg0=tgt, arg1=x, arg2=b.const('f64', -18), arg3=bf)
        fb.op('JAlways', offset='dl')
        fb.label('bon')
        fb.op('Call4', dst=void, fun=delta_fn, arg0=tgt, arg1=x, arg2=b.const('f64', 18), arg3=bf)
        fb.op('JNull', reg=bkl, offset='dl')
        fb.op('JNotEq', a=tgt, b=bkl, offset='dl')
        _fl_begin(fb, b, cx, 2, yi, y, 'yl', 'dl', 'ynx', skips=(x, bkl))
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', 0, y, bkl), offset='ynx')
        fb.op('Call4', dst=void, fun=delta_fn, arg0=y, arg1=x, arg2=b.const('f64', -12), arg3=bf)
        for idx_, l_, n_ in ((yi, 'yl', 'ynx'), (xi, 'xl', 'xnx'), (ri, 'rl', 'rnx')):
            _fl_end(fb, idx_, l_, n_)
    return _cached_fn(cx, '_rep_council_fid', ['logic.state.State', lr_t, 'hl.types.ArrayObj'], 'void', body,
                      pair_guard=False, need_st=False)


def build_war_active(cx):
    """aimod_war_active(a, b) -> bool: `t - rep_wact[a][b] <= 120s` (both living)."""
    def body(fb, b, res, st):
        _jnull(fb, 'end', b.call('ent.Faction.get_mainBase', 0), b.call('ent.Faction.get_mainBase', 1))
        age = fb.reg(cx.t('f64'))
        _age(fb, b, cx, _pair_map(fb, b, cx, REP_WACT, 0), 1, b.field(st, 'time'), 'end', dst=age)
        fb.op('JSLt', a=age, b=b.const('f64', 0), offset='end')
        fb.op('JSGt', a=age, b=b.const('f64', REP_WACT_TTL), offset='end')
        fb.op('Bool', dst=res, value=True)
    return _cached_fn(cx, '_rep_war_active_fid', ['ent.Faction', 'ent.Faction'], 'bool', body, init=False)


def build_real_war_ally(cx, new_ids=None):
    """aimod_real_war_ally(fac, peer) -> bool (100% FoW-safe, cached on `cx.__dict__['_rep_rwa_fid']`):
    True when `peer` is publicly at war with `bkl` / `_bk_target(fac)` AND has fresh observable war activity:
    1) `rep_wact[peer][thr]` fresh within `REP_WACT_TTL` (120s), OR
    2) `areAtWar` is fresh `< RWA_GRACE_T` (120s) grace window (`lastDeclareWarTime`), OR
    3) `peer` is publicly sieging `thr`'s structures OR fog-visibly (`Entity.isVisibleForFaction`) fighting/occupying
       against `thr` (armies or structures)."""
    wact_fn = build_war_active(cx)
    def body(fb, b, res, st):
        i32, f64 = cx.t('i32'), cx.t('f64')
        fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', 1), offset='end')
        thr = fb.reg(cx.t('ent.Faction'))
        _mget_fac(fb, b, _global_map(fb, b, cx, bks.LEADER), st, thr)
        fb.op('Mov', dst=thr, src=_bk_target(fb, b, cx, 0, 'ht'))
        fb.label('ht')
        fb.op('JNull', reg=thr, offset='end')
        fb.op('JEq', a=thr, b=0, offset='end')
        fb.op('JEq', a=thr, b=1, offset='end')
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 1, thr), offset='end')
        wa = fb.reg(cx.t('bool'))
        fb.op('Call2', dst=wa, fun=wact_fn, arg0=1, arg1=thr)
        fb.op('JTrue', cond=wa, offset='yes')
        # Fresh war declaration grace window (< 120s) so newly declared allies aren't rejected before first contact
        rd = b.call('logic.state.State.getRelationshipData', st, 1, thr)
        fb.op('JNull', reg=rd, offset='chk_sg')
        wt = b.field(rd, 'lastDeclareWarTime')
        fb.op('JNull', reg=wt, offset='chk_sg')
        wage = fb.reg(f64)
        fb.op('Sub', dst=wage, a=b.field(st, 'time'), b=b.cast(wt, 'f64'))
        fb.op('JSLt', a=wage, b=b.const('f64', 0), offset='chk_sg')
        fb.op('JSLt', a=wage, b=b.const('f64', RWA_GRACE_T), offset='yes')
        # Public siege on `thr`'s living structures by `peer`
        fb.label('chk_sg')
        tst = b.cast(fb.get(thr, 'structures', 'array'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=tst, offset='chk_pa')
        si = fb.reg(i32)
        sf = fb.reg(cx.t('ent.Faction'))
        se = fb.reg(cx.t('ent.Entity'))
        _arr_begin(fb, b, cx, tst, si, 'slp', 'chk_pa')
        s = b.as_a(b.call('hl.types.ArrayObj.getDyn', tst, si), 'ent.Structure', 'snx')
        fb.op('Mov', dst=se, src=s)
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='snx')
        _siege_fac(fb, b, s, sf)
        fb.op('JEq', a=sf, b=1, offset='yes')
        _fl_end(fb, si, 'slp', 'snx')
        # Fog-visible combat armies of `peer` fighting/occupying `thr`
        fb.label('chk_pa')
        ai = fb.reg(i32)
        ae = fb.reg(cx.t('ent.Entity'))
        parr, plen = _my_armies(fb, b, 1, 'chk_ta')
        pa = _army_loop(fb, b, parr, plen, ai, 'plp', 'chk_ta')
        fb.op('JNotNull', reg=b.field(pa, 'harvestComponent'), offset='plp')
        fb.op('Mov', dst=ae, src=pa)
        fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ae, 0), offset='plp')
        pocc = b.field(pa, 'occupiedStructure')
        fb.op('JNull', reg=pocc, offset='pft')
        fb.op('Mov', dst=se, src=pocc)
        fb.op('JEq', a=b.call('ent.Entity.get_owner', se), b=thr, offset='yes')
        fb.label('pft')
        ft = b.call('ent.Entity.getFightingTarget', ae)
        fb.op('JNull', reg=ft, offset='pfz')
        fb.op('JEq', a=b.call('ent.Entity.get_owner', ft), b=thr, offset='yes')
        fb.label('pfz')
        fb.op('JFalse', cond=b.call('ent.Entity.isFighting', ae), offset='plp')
        pz = b.call('ent.Entity.get_zone', ae)
        fb.op('JNull', reg=pz, offset='plp')
        fb.op('JEq', a=b.field(pz, 'owner'), b=thr, offset='yes')
        fb.op('JAlways', offset='plp')
        # Fog-visible combat armies of `thr` fighting/occupying `peer`
        fb.label('chk_ta')
        tarr, tlen = _my_armies(fb, b, thr, 'end')
        ta = _army_loop(fb, b, tarr, tlen, ai, 'tlp', 'end')
        fb.op('JNotNull', reg=b.field(ta, 'harvestComponent'), offset='tlp')
        fb.op('Mov', dst=ae, src=ta)
        fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ae, 0), offset='tlp')
        tocc = b.field(ta, 'occupiedStructure')
        fb.op('JNull', reg=tocc, offset='tft')
        fb.op('Mov', dst=se, src=tocc)
        fb.op('JEq', a=b.call('ent.Entity.get_owner', se), b=1, offset='yes')
        fb.label('tft')
        ft2 = b.call('ent.Entity.getFightingTarget', ae)
        fb.op('JNull', reg=ft2, offset='tfz')
        fb.op('JEq', a=b.call('ent.Entity.get_owner', ft2), b=1, offset='yes')
        fb.label('tfz')
        fb.op('JFalse', cond=b.call('ent.Entity.isFighting', ae), offset='tlp')
        tz = b.call('ent.Entity.get_zone', ae)
        fb.op('JNull', reg=tz, offset='tlp')
        fb.op('JEq', a=b.field(tz, 'owner'), b=1, offset='yes')
        fb.op('JAlways', offset='tlp')
        fb.label('yes')
        fb.op('Bool', dst=res, value=True)
    fid = _cached_fn(cx, '_rep_rwa_fid', ['ent.Faction', 'ent.Faction'], 'bool', body, init=False)
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def build_border_staged(cx, new_ids=None):
    """aimod_border_staged(fac, peer) -> bool (100% FoW-safe, cached on `cx.__dict__['_rep_bstg_fid']`):
    Scans fog-visible (`Entity.isVisibleForFaction`) combat armies of `peer` (works for both peace/truce and at-war
    peers). Returns True when `peer` has `>= BSTG_MIN_N` (3) visible combat armies totaling `>= BSTG_PW_K` (0.35) of
    `fac`'s own combat power parked within `BSTG_R` (300u) of `fac`'s owned territory structures while NOT fighting,
    occupying, or positioned near any third faction that `peer` is at war with."""
    h = getattr(cx, 'helpers', None) or {}
    pw_fn, fpow_fn = h.get('pw'), h.get('fpow')
    def body(fb, b, res, st):
        i32, f64 = cx.t('i32'), cx.t('f64')
        fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', 1), offset='end')
        msts = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=msts, offset='end')
        parr, plen = _my_armies(fb, b, 1, 'end')
        facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
        ai, si, fi_, tsi, tai, cnt = (fb.reg(i32) for _ in range(6))
        spw, apw, my_pw, req = (fb.reg(f64) for _ in range(4))
        ae, mse, tse, tae = (fb.reg(cx.t('ent.Entity')) for _ in range(4))
        au = fb.reg(cx.t('ent.Unit'))
        tf = fb.reg(cx.t('ent.Faction'))
        fb.op('Mov', dst=cnt, src=b.const('i32', 0))
        fb.op('Mov', dst=spw, src=b.const('f64', 0))
        pa = _army_loop(fb, b, parr, plen, ai, 'plp', 'pdn')
        fb.op('JNotNull', reg=b.field(pa, 'harvestComponent'), offset='plp')
        fb.op('Mov', dst=ae, src=pa)
        fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ae, 0), offset='plp')
        # Must be within BSTG_R (300u) of a living owned-territory structure of `fac` (excludes covert cells/HQs)
        _arr_begin(fb, b, cx, msts, si, 'msl', 'plp')
        ms = b.as_a(b.call('hl.types.ArrayObj.getDyn', msts, si), 'ent.Structure', 'msnx')
        fb.op('Mov', dst=mse, src=ms)
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', mse), offset='msnx')
        fb.op('JNotEq', a=b.call('ent.Entity.get_owner', mse), b=0, offset='msnx')
        mz = b.call('ent.Entity.get_zone', mse)
        fb.op('JNull', reg=mz, offset='msnx')
        fb.op('JNotEq', a=b.field(mz, 'owner'), b=0, offset='msnx')
        fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ae, mse), b=b.const('f64', BSTG_R), offset='near_ok')
        _fl_end(fb, si, 'msl', 'msnx')
        fb.label('near_ok')
        # Exclude armies actively fighting or occupying a non-`fac` target (third faction, neutrals, raiders)
        ft = b.call('ent.Entity.getFightingTarget', ae)
        fb.op('JNull', reg=ft, offset='chk_occ')
        fto = b.call('ent.Entity.get_owner', ft)
        fb.op('JNull', reg=fto, offset='plp')
        fb.op('JNotEq', a=fto, b=0, offset='plp')
        fb.label('chk_occ')
        pocc = b.field(pa, 'occupiedStructure')
        fb.op('JNull', reg=pocc, offset='chk_3rd')
        fb.op('Mov', dst=tse, src=pocc)
        poo = b.call('ent.Entity.get_owner', tse)
        fb.op('JNull', reg=poo, offset='plp')
        fb.op('JNotEq', a=poo, b=0, offset='plp')
        # Exclude armies standing in or within BSTG_R (300u) of a 3rd faction's structures/visible armies that `peer` fights
        fb.label('chk_3rd')
        fb.op('JNull', reg=facs, offset='count_it')
        pz = b.call('ent.Entity.get_zone', ae)
        _fl_begin(fb, b, cx, facs, fi_, tf, 'tfl', 'count_it', 'tfn', skips=(0, 1))
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 1, tf), offset='tfn')
        fb.op('JNull', reg=pz, offset='tf_st')
        fb.op('JEq', a=b.field(pz, 'owner'), b=tf, offset='plp')
        fb.label('tf_st')
        tsts = b.cast(fb.get(tf, 'structures', 'array'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=tsts, offset='tf_ar')
        _arr_begin(fb, b, cx, tsts, tsi, 'tsl', 'tf_ar')
        ts = b.as_a(b.call('hl.types.ArrayObj.getDyn', tsts, tsi), 'ent.Structure', 'tsnx')
        fb.op('Mov', dst=tse, src=ts)
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', tse), offset='tsnx')
        tsz = b.call('ent.Entity.get_zone', tse)
        fb.op('JNull', reg=tsz, offset='tsnx')
        fb.op('JNotEq', a=b.field(tsz, 'owner'), b=tf, offset='tsnx')
        fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ae, tse), b=b.const('f64', BSTG_R), offset='plp')
        _fl_end(fb, tsi, 'tsl', 'tsnx')
        fb.label('tf_ar')
        tarr, tlen = _my_armies(fb, b, tf, 'tfn')
        ta = _army_loop(fb, b, tarr, tlen, tai, 'tal', 'tfn')
        fb.op('JNotNull', reg=b.field(ta, 'harvestComponent'), offset='tal')
        fb.op('Mov', dst=tae, src=ta)
        fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', tae, 0), offset='tal')
        fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ae, tae), b=b.const('f64', BSTG_R), offset='plp')
        fb.op('JAlways', offset='tal')
        _fl_end(fb, fi_, 'tfl', 'tfn')
        fb.label('count_it')
        fb.op('Incr', dst=cnt)
        fb.op('Mov', dst=au, src=pa)
        if pw_fn is not None:
            fb.op('Call1', dst=apw, fun=pw_fn, arg0=au)
        else:
            fb.op('Mov', dst=apw, src=b.call('$HPowerScore.singlePowerScore', b.call('$HCombatStats.unitCombatStats', au)))
        fb.op('Add', dst=spw, a=spw, b=apw)
        fb.op('JAlways', offset='plp')
        fb.label('pdn')
        fb.op('JSLt', a=cnt, b=b.const('i32', BSTG_MIN_N), offset='end')
        if fpow_fn is not None:
            fb.op('Call2', dst=my_pw, fun=fpow_fn, arg0=0, arg1=0)
        else:
            fb.op('Mov', dst=my_pw, src=b.const('f64', 0))
            marr, mlen = _my_armies(fb, b, 0, 'pw_dn')
            ma = _army_loop(fb, b, marr, mlen, ai, 'mal', 'pw_dn')
            fb.op('JNotNull', reg=b.field(ma, 'harvestComponent'), offset='mal')
            fb.op('Mov', dst=au, src=ma)
            fb.op('Mov', dst=apw, src=b.call('$HPowerScore.singlePowerScore', b.call('$HCombatStats.unitCombatStats', au)))
            fb.op('Add', dst=my_pw, a=my_pw, b=apw)
            fb.op('JAlways', offset='mal')
            fb.label('pw_dn')
        fb.op('Mul', dst=req, a=my_pw, b=_ratio(fb, b, BSTG_PW_K))
        fb.op('JSLt', a=spw, b=req, offset='end')
        fb.op('Bool', dst=res, value=True)
    fid = _cached_fn(cx, '_rep_bstg_fid', ['ent.Faction', 'ent.Faction'], 'bool', body, init=False)
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def build_coop_ally(cx):
    """aimod_coop_ally(fac, peer) -> bool: trusted, non-winning peer aligned against #1 threat."""
    wact_fn = build_war_active(cx)
    def body(fb, b, res, st):
        fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', 1), offset='end')
        for mn, kr in ((bks.V_TGT, 0), (bks.V_TGT2, 0), (bks.LEADER, st), ('bkcand', st)):
            sk = _uid('cak')
            mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mn), fb.dyn(kr))
            fb.op('JNull', reg=mv, offset=sk)
            fb.op('JEq', a=b.as_a(mv, 'ent.Faction', sk), b=1, offset='end')
            fb.label(sk)
        thr, wa = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('bool'))
        _mget_fac(fb, b, _global_map(fb, b, cx, bks.LEADER), st, thr)
        fb.op('Mov', dst=thr, src=_bk_target(fb, b, cx, 0, 'ht'))
        fb.label('ht')
        fb.op('JNull', reg=thr, offset='end')
        fb.op('JEq', a=thr, b=0, offset='end')
        fb.op('JEq', a=thr, b=1, offset='end')
        q, lq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        etam = _global_map(fb, b, cx, bks.REAL_ETA)
        _f64_or(fb, b, cx, etam, 1, 999, q)
        fb.op('JSGt', a=q, b=b.const('f64', COOP_ETA_D), offset='eok')
        _f64_or(fb, b, cx, etam, thr, 999, lq)
        fb.op('JSGt', a=lq, b=b.const('f64', COOP_LEAD_ETA_D), offset='end')
        fb.op('Add', dst=lq, a=lq, b=b.const('f64', COOP_LEAD_GAP_D))
        fb.op('JSLt', a=q, b=lq, offset='end')
        fb.label('eok')
        mkt = b.field(st, 'choamMarket')
        fb.op('JNull', reg=mkt, offset='cok')
        fb.op('JSGte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, 1), b=_ratio(fb, b, COOP_CH_MAX), offset='end')
        fb.label('cok')
        _f64_or(fb, b, cx, _pair_map(fb, b, cx, REP_SC, 0), 1, 0, q)
        fb.op('JSLt', a=q, b=b.const('f64', COOP_SC_MIN), offset='end')
        _age(fb, b, cx, _pair_map(fb, b, cx, REP_BRK, 0), 1, b.field(st, 'time'), 'bok', dst=q)
        fb.op('JSLte', a=q, b=b.const('f64', COOP_BRK_TTL), offset='end')
        fb.label('bok')
        fb.op('Call2', dst=wa, fun=wact_fn, arg0=1, arg1=thr)
        fb.op('JTrue', cond=wa, offset='yes')
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 1, thr), offset='end')
        fb.label('yes')
        fb.op('Bool', dst=res, value=True)
    return _cached_fn(cx, '_rep_coop_ally_fid', ['ent.Faction', 'ent.Faction'], 'bool', body, init=False)


def build_trust_ok(cx, helpers):
    """aimod_trust_ok(fac, peer, mode: i32) -> bool: modes 0=TRUCE, 1=PACT, 2=CONSOL, 3=PARTNER."""
    wact_fn = build_war_active(cx)
    def body(fb, b, res, st):
        sc, brk, sp = (fb.reg(cx.t('f64')) for _ in range(3))
        _f64_or(fb, b, cx, _pair_map(fb, b, cx, REP_SC, 0), 1, 0, sc)
        fb.op('Mov', dst=brk, src=b.const('f64', 1e9))
        _age(fb, b, cx, _pair_map(fb, b, cx, REP_BRK, 0), 1, b.field(st, 'time'), 'bk0', dst=brk)
        fb.label('bk0')
        for m_, lb in ((TRUST_PACT, 'mp'), (TRUST_CONSOL, 'mc'), (TRUST_PARTNER, 'mt')):
            fb.op('JEq', a=2, b=b.const('i32', m_), offset=lb)
        fb.op('JSLte', a=brk, b=b.const('f64', 900), offset='trc')
        fb.op('JSGt', a=sc, b=b.const('f64', -30), offset='end')
        fb.label('trc')
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'pbs', 0), fb.dyn(1)), offset='end')
        fb.op('JAlways', offset='chk_sp')
        fb.label('mp')
        fb.op('JSLte', a=sc, b=b.const('f64', -20), offset='no')
        fb.op('JSLte', a=brk, b=b.const('f64', 900), offset='no')
        fb.op('JAlways', offset='end')
        fb.label('mc')
        fb.op('JSGt', a=brk, b=b.const('f64', 300), offset='end')
        fb.label('chk_sp')
        if 'spare_pw' in helpers:
            fb.op('Call1', dst=sp, fun=helpers['spare_pw'], arg0=0)
            fb.op('JSLt', a=sp, b=b.const('f64', 0), offset='end')
        fb.op('JAlways', offset='no')
        fb.label('mt')
        fb.op('JSGt', a=brk, b=b.const('f64', 300), offset='end')
        bkt, wa = _bk_target(fb, b, cx, 0, 'no'), fb.reg(cx.t('bool'))
        fb.op('Call2', dst=wa, fun=wact_fn, arg0=1, arg1=bkt)
        fb.op('JTrue', cond=wa, offset='end')
        fb.label('no')
        fb.op('Bool', dst=res, value=False)
    return _cached_fn(cx, '_rep_trust_ok_fid', ['ent.Faction', 'ent.Faction', 'i32'], 'bool', body, init=True)


def build_pivot_state(cx, helpers):
    """aimod_pivot_state(fac, peer) -> i32 (`PIV_NONE=0`, `PIV_CONCEAL=1`, `PIV_STRIKE=2`)."""
    from rules.frontcap import FC_URG_VOL, _emit_faction_dist
    wready_fn = build_war_ready(cx)
    def body(fb, b, res, st):
        f64, i32 = cx.t('f64'), cx.t('i32')
        fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', 1), offset='end')
        _emit_pivot_guards(fb, b, cx, helpers, st, 'end')
        age, wr = fb.reg(f64), fb.reg(f64)
        _age(fb, b, cx, _pair_map(fb, b, cx, REP_PIV, 0), 1, b.field(st, 'time'), 'end', dst=age)
        fb.op('JSLt', a=age, b=b.const('f64', 0), offset='end')
        fb.op('JSGt', a=age, b=b.const('f64', REP_PIV_TTL), offset='end')
        fb.op('Mov', dst=res, src=b.const('i32', PIV_CONCEAL))
        fb.op('Call2', dst=wr, fun=wready_fn, arg0=0, arg1=1)
        fb.op('JNotEq', a=wr, b=b.const('f64', 0), offset='end')
        urg = fb.reg(i32)
        _emit_path_a(fb, b, cx, st, 0, 1, urg)
        fb.op('JSGt', a=urg, b=b.const('i32', FC_URG_VOL), offset='aok')
        _emit_war_hp_scan(fb, b, cx, st, 'end')
        fb.label('aok')
        anchor, se, bd = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity')), fb.reg(f64)
        _emit_faction_dist(fb, b, cx, helpers['land'], 0, 1, bd, out_anchor=anchor)
        fb.op('JNull', reg=anchor, offset='end')
        arr, alen = _my_armies(fb, b, 0, 'end')
        ai, cnt = fb.reg(i32), fb.reg(i32)
        fb.op('Mov', dst=cnt, src=b.const('i32', 0))
        ma = _army_loop(fb, b, arr, alen, ai, 'arl', 'ard')
        fb.op('JNotNull', reg=b.field(ma, 'harvestComponent'), offset='arl')
        fb.op('Mov', dst=se, src=ma)
        fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', se), b=_ratio(fb, b, RAID_LIFE), offset='arl')
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', se, anchor), b=b.const('f64', FRONT_R), offset='arl')
        fb.op('Incr', dst=cnt)
        fb.op('JSLt', a=cnt, b=b.const('i32', PIV_MIN_ARMIES), offset='arl')
        fb.label('ard')
        fb.op('JSLt', a=cnt, b=b.const('i32', PIV_MIN_ARMIES), offset='end')
        if 'front_budget' in helpers:
            fbud = fb.reg(i32)
            fb.op('Call3', dst=fbud, fun=helpers['front_budget'], arg0=0, arg1=1, arg2=urg)
            fb.op('JSLte', a=fbud, b=b.const('i32', 0), offset='end')
        fb.op('Mov', dst=res, src=b.const('i32', PIV_STRIKE))
    return _cached_fn(cx, '_rep_pivot_state_fid', ['ent.Faction', 'ent.Faction'], 'i32', body, init=PIV_NONE)


def build_pivot_update(cx, helpers):
    """aimod_pivot_update(fac, peer) -> i32: 0=unarmed, 1=conceal, 2=strike(PK_BKWAR), 3=strike(PK_DMZ)."""
    from rules.frontcap import FC_URG_VOL
    wact_fn, coop_fn, piv_fn = build_war_active(cx), build_coop_ally(cx), build_pivot_state(cx, helpers)
    def body(fb, b, res, st):
        f64, i32 = cx.t('f64'), cx.t('i32')
        pivm, pmb = _pair_map(fb, b, cx, REP_PIV, 0), b.call('ent.Faction.get_mainBase', 1)
        fb.op('JNull', reg=pmb, offset='dis')
        _emit_pivot_guards(fb, b, cx, helpers, st, 'dis')
        if 'threat' in helpers and 'forecast' in helpers:
            bks.own_base_siege(fb, b, cx, 0, 'dis')
        ca, hot = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
        fb.op('Call2', dst=ca, fun=coop_fn, arg0=0, arg1=1)
        fb.op('JTrue', cond=ca, offset='dis')
        urg, is_bk = fb.reg(i32), fb.reg(cx.t('bool'))
        _emit_path_a(fb, b, cx, st, 0, 1, urg, dst_is_bk=is_bk)
        fb.op('JSGt', a=urg, b=b.const('i32', FC_URG_VOL), offset='arm')
        # Path B (weak-flank pivot):
        # 1. Never self-sabotage while leading/accelerating or at >= 18k Hegemony.
        fb.op('JSGte', a=b.call('ent.Faction.getResource', 0, b.const('i32', 7)),
              b=b.const('f64', bks.LATE_HEG * bks.LATE_KEEP), offset='dis')
        vr = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_RESP), fb.dyn(0))
        fb.op('JNull', reg=vr, offset='vr_ok')
        vrs = b.as_a(vr, 'String', 'vr_ok')
        for rnm in ('lead', 'accelerate'):
            fb.op('JEq', a=b.call('String.__compare', vrs, fb.dyn(fb.string(rnm))), b=b.const('i32', 0), offset='dis')
        fb.label('vr_ok')
        # 2. Suppress Path B against any non-leader while a consensus #1 leader `bkl` exists;
        #    also never arm against a peer actively fighting our `V_TGT`.
        bkl_r = fb.reg(cx.t('ent.Faction'))
        _mget_fac(fb, b, _global_map(fb, b, cx, bks.LEADER), st, bkl_r)
        fb.op('JNull', reg=bkl_r, offset='nbkl')
        fb.op('JEq', a=bkl_r, b=0, offset='nbkl')
        fb.op('JEq', a=bkl_r, b=1, offset='nbkl')
        fb.op('JAlways', offset='dis')
        fb.label('nbkl')
        vtg_r = fb.reg(cx.t('ent.Faction'))
        fb.op('Mov', dst=vtg_r, src=_bk_target(fb, b, cx, 0, 'nvtg'))
        fb.op('JNull', reg=vtg_r, offset='nvtg')
        fb.op('JEq', a=vtg_r, b=0, offset='nvtg')
        fb.op('JEq', a=vtg_r, b=1, offset='nvtg')
        fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, 1, vtg_r), offset='dis')
        fb.op('Call2', dst=ca, fun=wact_fn, arg0=1, arg1=vtg_r)
        fb.op('JTrue', cond=ca, offset='dis')
        fb.label('nvtg')
        fb.op('JFalse', cond=b.call('ent.Faction.hasAccessToLandsraad', 0), offset='sok')
        fb.op('JSLt', a=b.call('ent.Faction.getResource', 0, b.const('i32', CN_RES_STANDING)), b=b.const('f64', PIV_STAND_MIN), offset='dis')
        fb.label('sok')
        _war_funds_payable(fb, b, cx, 0, 1, b.call('ent.Faction.getResource', 0, b.const('i32', RES_INFLUENCE)), unpayable='dis', invalid='dis')
        _emit_war_hp_scan(fb, b, cx, st, 'dis', wact_fn=wact_fn, out_hot=hot)
        # 3. Require at least 1 border village (`dmzn >= 1`, or `>= PIV_TREATY_DMZN` when breaking an active treaty).
        min_dn = fb.reg(i32)
        htrt = fb.reg(cx.t('bool'))
        age = _age(fb, b, cx, _pair_map(fb, b, cx, 'dmzo', 0), 1, b.field(st, 'time'), 'dis')
        fb.op('JSLt', a=age, b=b.const('f64', 0), offset='dis')
        fb.op('JSGt', a=age, b=b.const('f64', DMZ_OBS_FRESH), offset='dis')
        dmzn = _map_val(fb, b, cx, _pair_map(fb, b, cx, 'dmzn', 0), 1, 'dis', typ='i32')
        _has_active_treaty(fb, b, cx, st, 0, 1, htrt)
        fb.op('Mov', dst=min_dn, src=b.const('i32', 1))
        fb.op('JFalse', cond=htrt, offset='dchk')
        fb.op('Mov', dst=min_dn, src=b.const('i32', PIV_TREATY_DMZN))
        fb.label('dchk')
        fb.op('JSLt', a=dmzn, b=min_dn, offset='dis')
        # 4. Require visible/known enemy force (`ep >= PIV_MIN_EP`) so FoW-zero `ep == 0` never passes;
        #    active treaty requires `PIV_TREATY_K` (1.65) and is not bypassed by `hot`.
        mp, ep, req = (fb.reg(f64) for _ in range(3))
        fb.op('Call2', dst=mp, fun=helpers['fpow'], arg0=0, arg1=0)
        fb.op('JSLt', a=mp, b=b.const('f64', RALLY_MIN_H), offset='dis')
        fb.op('Call2', dst=ep, fun=helpers['fpow'], arg0=1, arg1=0)
        fb.op('JSLt', a=ep, b=b.const('f64', PIV_MIN_EP), offset='dis')
        # A distracted rival relaxes the normal margin to parity. Never waive evidence or treaty protection.
        fb.op('Mov', dst=req, src=ep)
        fb.op('JTrue', cond=htrt, offset='ep_treaty')
        fb.op('JTrue', cond=hot, offset='ep_cmp')
        fb.op('Mul', dst=req, a=ep, b=_ratio(fb, b, PIV_FPOW_K))
        fb.op('JAlways', offset='ep_cmp')
        fb.label('ep_treaty')
        fb.op('Mul', dst=req, a=ep, b=_ratio(fb, b, PIV_TREATY_K))
        fb.label('ep_cmp')
        fb.op('JSLt', a=mp, b=req, offset='dis')
        fb.label('arm')
        _mset(fb, b, pivm, 1, b.field(st, 'time'))
        ps = fb.reg(i32)
        fb.op('Call2', dst=ps, fun=piv_fn, arg0=0, arg1=1)
        fb.op('Mov', dst=res, src=ps)
        fb.op('JNotEq', a=ps, b=b.const('i32', PIV_STRIKE), offset='end')
        fb.op('JTrue', cond=is_bk, offset='end')
        fb.op('Mov', dst=res, src=b.const('i32', 3))
        fb.op('JAlways', offset='end')
        fb.label('dis')
        _mset(fb, b, pivm, 1)
    return _cached_fn(cx, '_rep_pivot_upd_fid', ['ent.Faction', 'ent.Faction'], 'i32', body, init=0)


def build_rep_tick(cx, helpers):
    """aimod_rep_tick(mil, dt): 10s tick for public map scan, assassinations, decay, shared war credit, and pivots."""
    delta_fn, wact_fn, pupd_fn = build_rep_delta(cx), build_war_active(cx), build_pivot_update(cx, helpers)
    helpers['pivot_update'] = pupd_fn
    def body(fb, b, void, st):
        f64, i32, zi = cx.t('f64'), cx.t('i32'), b.const('i32', 0)
        fac = b.field(b.field(0, 'controller'), 'owner')
        fb.op('JNull', reg=fac, offset='end')
        t = fb.reg(f64)
        fb.op('Mov', dst=t, src=b.field(st, 'time'))
        _tick(fb, b, cx, t, REP_T, 'end')
        facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=facs, offset='end')
        bf = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=bf, value=False)
        _throttle(fb, b, cx, 'rep_gsc', st, REP_T - 1, 'own')
        bkl = fb.reg(cx.t('ent.Faction'))
        _mget_fac(fb, b, _global_map(fb, b, cx, bks.LEADER), st, bkl)
        vownm, vsigm, vils = _global_map(fb, b, cx, REP_VOWN), _global_map(fb, b, cx, REP_VSIG), b.field(st, 'villages')
        fb.op('JNull', reg=vils, offset='gmbs')
        vi, yi = fb.reg(i32), fb.reg(i32)
        cown, csig, pown, psig, att, yf = (fb.reg(cx.t('ent.Faction')) for _ in range(6))
        _arr_begin(fb, b, cx, vils, vi, 'vl', 'gmbs')
        v = b.as_a(b.call('hl.types.ArrayObj.getDyn', vils, vi), 'ent.Structure', 'vnx')
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', v), offset='vnx')
        fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', v), offset='vnx')
        fb.op('Mov', dst=cown, src=b.call('ent.Entity.get_owner', v))
        _siege_fac(fb, b, v, csig)
        _stamp_wact(fb, b, cx, cown, csig, t)
        _mget_fac(fb, b, vownm, v, pown)
        _mget_fac(fb, b, vsigm, v, psig)
        fb.op('JNull', reg=pown, offset='gup')
        fb.op('JEq', a=pown, b=cown, offset='gup')
        fb.op('Mov', dst=att, src=psig)
        fb.op('JNull', reg=csig, offset='gcw')
        fb.op('JEq', a=csig, b=pown, offset='gcw')
        fb.op('Mov', dst=att, src=csig)
        fb.label('gcw')
        fb.op('JNull', reg=cown, offset='gat')
        fb.op('Mov', dst=att, src=cown)
        fb.label('gat')
        fb.op('JNull', reg=att, offset='gup')
        fb.op('JEq', a=att, b=pown, offset='gup')
        _stamp_wact(fb, b, cx, pown, att, t)
        fb.op('Call4', dst=void, fun=delta_fn, arg0=pown, arg1=att, arg2=b.const('f64', -20), arg3=bf)
        fb.op('JNull', reg=bkl, offset='gup')
        fb.op('JNotEq', a=pown, b=bkl, offset='gup')
        _fl_begin(fb, b, cx, facs, yi, yf, 'gyl', 'gup', 'gyn', skips=(bkl, att))
        fb.op('Call4', dst=void, fun=delta_fn, arg0=yf, arg1=att, arg2=b.const('f64', 12), arg3=bf)
        _fl_end(fb, yi, 'gyl', 'gyn')
        fb.label('gup')
        for mp_, val_ in ((vownm, cown), (vsigm, csig)):
            dn_ = _uid('gdn')
            _mset(fb, b, mp_, v)
            fb.op('JNull', reg=val_, offset=dn_)
            _mset(fb, b, mp_, v, val_)
            fb.label(dn_)
        _fl_end(fb, vi, 'vl', 'vnx')
        fb.label('gmbs')
        fi_, mi, xf, ms = fb.reg(i32), fb.reg(i32), fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
        _fl_begin(fb, b, cx, facs, fi_, xf, 'mfl', 'own', 'mfn', alive=False)
        mbs = b.field(xf, 'mainBases')
        fb.op('JNull', reg=mbs, offset='mfn')
        _arr_begin(fb, b, cx, mbs, mi, 'mml', 'mfn')
        mb = b.as_a(b.call('hl.types.ArrayObj.getDyn', mbs, mi), 'ent.Structure', 'mmn')
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', mb), offset='mmn')
        _siege_fac(fb, b, mb, ms)
        _stamp_wact(fb, b, cx, xf, ms, t)
        for idx_, l_, n_ in ((mi, 'mml', 'mmn'), (fi_, 'mfl', 'mfn')):
            _fl_end(fb, idx_, l_, n_)
        fb.label('own')
        vanilla_gate(fb, b, fac, 'end')
        scm, brkm, lgm = (_pair_map(fb, b, cx, n, fac) for n in (REP_SC, REP_BRK, 'rep_l'))
        det = b.cast(fb.get(fac, 'stateData', 'assassinationDetected', 'array'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=det, offset='adn')
        ai, af, asc = fb.reg(i32), fb.reg(cx.t('ent.Faction')), fb.reg(f64)
        _fl_begin(fb, b, cx, det, ai, af, 'asl', 'adn', 'asn', skips=(fac,), alive=False)
        _f64_or(fb, b, cx, scm, af, 0, asc)
        _clamp(fb, b, asc, hi=-60)
        _mset(fb, b, scm, af, asc)
        _mset(fb, b, brkm, af, t)
        _fl_end(fb, ai, 'asl', 'asn')
        fb.label('adn')
        bkt = fb.reg(cx.t('ent.Faction'))
        fb.op('Null', dst=bkt)
        fb.op('Mov', dst=bkt, src=_bk_target(fb, b, cx, fac, 'nbk'))
        fb.label('nbk')
        pi, pv, wai = (fb.reg(i32) for _ in range(3))
        pf, sc, age, wa = fb.reg(cx.t('ent.Faction')), fb.reg(f64), fb.reg(f64), fb.reg(cx.t('bool'))
        sv = fb.reg(cx.t('ent.Structure'))
        _fl_begin(fb, b, cx, facs, pi, pf, 'pl', 'end', 'pnx', skips=(fac,))
        _f64_or(fb, b, cx, scm, pf, 0, sc)
        fb.op('Mul', dst=sc, a=sc, b=_ratio(fb, b, REP_DECAY))
        fb.op('Mov', dst=wai, src=zi)
        fb.op('JNull', reg=bkt, offset='nsh')
        fb.op('JEq', a=pf, b=bkt, offset='nsh')
        fb.op('Call2', dst=wa, fun=wact_fn, arg0=pf, arg1=bkt)
        fb.op('JFalse', cond=wa, offset='nsh')
        fb.op('Mov', dst=wai, src=b.const('i32', 1))
        fb.op('JSGte', a=sc, b=b.const('f64', 60), offset='nsh')
        fb.op('Add', dst=sc, a=sc, b=b.const('f64', 2))
        _clamp(fb, b, sc, hi=60)
        fb.label('nsh')
        _mset(fb, b, scm, pf, sc)
        fb.op('Call2', dst=pv, fun=pupd_fn, arg0=fac, arg1=pf)
        fb.op('JNotEq', a=pv, b=b.const('i32', 2), offset='cp3')
        propose(fb, b, cx, fac, pf, PK_BKWAR, t)
        fb.op('JAlways', offset='rlg')
        fb.label('cp3')
        fb.op('JNotEq', a=pv, b=b.const('i32', 3), offset='cpl')
        _find_border_vil(fb, b, cx, st, helpers, fac, pf, sv)
        fb.op('JNull', reg=sv, offset='cpl')
        propose(fb, b, cx, fac, pf, PK_DMZ, t, village=sv)
        fb.op('JAlways', offset='rlg')
        fb.label('cpl')
        fb.op('JSLte', a=pv, b=zi, offset='pnx')
        _age(fb, b, cx, lgm, pf, t, 'rlg', dst=age)
        fb.op('JSLt', a=age, b=b.const('f64', REP_LOG_T), offset='pnx')
        fb.label('rlg')
        _mset(fb, b, lgm, pf, t)
        _log_ev(fb, b, cx, helpers, 'rep', [('f', fb.get(fac, 'kind')), ('to', fb.get(pf, 'kind')),
                                            ('sc', sc), ('piv', pv), ('wa', wai)])
        _fl_end(fb, pi, 'pl', 'pnx')
    return _cached_fn(cx, '_rep_tick_fid', ['logic.ai.AIMilitary', 'f64'], 'void', body, pair_guard=False)
