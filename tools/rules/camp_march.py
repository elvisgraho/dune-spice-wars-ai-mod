"""March membership, campaign target base binding, and campaign reach read/write helpers.

Split from `rules/bkstate.py` by domain (re-exported there for backwards compatibility).
Preserves `RULE_LOG_GROUP = 'bkstate'` so emitted HL functions (`build_hl_march_member`,
`build_hl_camp_base`) keep identical trap/log identities."""
from rules.common import B, FB, _clear_maps, _global_map, _log_ev, _uid, ensure_global_map as _gmap_id
from rules.victory_state import PLAN_LEVEL, V_TGT
from rules.camp_home import build_home_defending
from rules.camp_state import (
    CAMP_BASE, CAMP_GEN, GO, MARCH_BASE, MARCH_GO, MARCH_OUT, PHASE,
    REACH, REACH_BASE, REACH_FRESH, REACH_GEN, REACH_S, REACH_T, REACH_ZERO_S,
    REBIND_RESET, tgt_kind,
)

RULE_LOG_GROUP = 'bkstate'


def build_hl_march_member(cx):
    """aimod_march_member(army: ent.Entity, be: ent.Entity, fac: ent.Faction, flags: i32) -> bool.
    flags bit 1: check recorded base == be; bit 2: check army owner == fac."""
    fb = FB(cx, [cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('ent.Faction'), cx.t('i32')], cx.t('bool'))
    b = B(fb)
    res = b.var_bool(False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='no')
    get_fn = cx.fn('haxe.ds.ObjectMap.get').findex.value
    rm_fn = cx.fn('haxe.ds.ObjectMap.remove').findex.value
    own_fn = cx.fn('ent.Entity.get_owner').findex.value
    mp = fb.reg(cx.t('haxe.ds.ObjectMap'))
    ad = fb.dyn(0)
    gv, mb, dv = (fb.reg(cx.t('dyn')) for _ in range(3))
    g_mg, g_mb = _gmap_id(cx, MARCH_GO), _gmap_id(cx, MARCH_BASE)
    fb.op('GetGlobal', dst=mp, **{'global': g_mg})
    fb.op('JNull', reg=mp, offset='no')
    fb.op('Call2', dst=gv, fun=get_fn, arg0=mp, arg1=ad)
    fb.op('JNull', reg=gv, offset='no')
    fb.op('GetGlobal', dst=mp, **{'global': g_mb})
    fb.op('JNull', reg=mp, offset='no')
    fb.op('Call2', dst=mb, fun=get_fn, arg0=mp, arg1=ad)
    fb.op('JNull', reg=mb, offset='no')
    mbs = fb.reg(cx.t('ent.Structure'))
    mbe = fb.reg(cx.t('ent.Entity'))
    b1 = fb.reg(cx.t('bool'))
    fb.op('SafeCast', dst=mbs, src=mb)
    fb.op('Mov', dst=mbe, src=mbs)
    fb.op('Call1', dst=b1, fun=cx.fn('ent.Entity.isDead').findex.value, arg0=mbe)
    fb.op('JTrue', cond=b1, offset='no')
    fb.op('Call1', dst=b1, fun=cx.fn('ent.Structure.get_isActiveMainBase').findex.value, arg0=mbs)
    fb.op('JFalse', cond=b1, offset='no')
    fl = fb.reg(cx.t('i32'))
    z0 = b.const('i32', 0)
    fb.op('And', dst=fl, a=3, b=b.const('i32', 1))
    fb.op('JEq', a=fl, b=z0, offset='sk_be')
    fb.op('JNotEq', a=mb, b=fb.dyn(1), offset='no')
    fb.label('sk_be')
    own = fb.reg(cx.t('ent.Faction'))
    pi = fb.reg(cx.t('i32'))
    c2 = b.const('i32', 2)
    fb.op('Call1', dst=own, fun=own_fn, arg0=0)
    fb.op('And', dst=fl, a=3, b=c2)
    fb.op('JEq', a=fl, b=z0, offset='sk_fac')
    fb.op('JNotEq', a=own, b=2, offset='no')
    fb.label('sk_fac')
    fb.op('JNull', reg=own, offset='chk_go')
    od = fb.dyn(own)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, PLAN_LEVEL)})
    fb.op('JNull', reg=mp, offset='chk_cb')
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=od)
    fb.op('JNull', reg=dv, offset='chk_cb')
    fb.op('SafeCast', dst=pi, src=dv)
    fb.op('JSLt', a=pi, b=c2, offset='inv')
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, V_TGT)})
    fb.op('JNull', reg=mp, offset='inv')
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=od)
    fb.op('JNull', reg=dv, offset='inv')
    f1, f2 = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    fb.op('SafeCast', dst=f1, src=dv)
    fb.op('Call1', dst=f2, fun=own_fn, arg0=mbe)
    fb.op('JNull', reg=f2, offset='inv')
    fb.op('JNotEq', a=f1, b=f2, offset='inv')
    fb.label('chk_cb')
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, CAMP_BASE)})
    fb.op('JNull', reg=mp, offset='chk_go')
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=od)
    fb.op('JNull', reg=dv, offset='chk_go')
    fb.op('JNotEq', a=dv, b=mb, offset='inv')
    fb.label('chk_go')
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, GO)})
    fb.op('JNull', reg=mp, offset='no')
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=mb)
    fb.op('JNull', reg=dv, offset='no')
    gq, cq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gq, src=gv)
    fb.op('SafeCast', dst=cq, src=dv)
    fb.op('JNotEq', a=gq, b=cq, offset='no')
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, PHASE)})
    fb.op('JNull', reg=mp, offset='no')
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=mb)
    fb.op('JNull', reg=dv, offset='no')
    fb.op('SafeCast', dst=pi, src=dv)
    fb.op('JNotEq', a=pi, b=c2, offset='no')
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='no')
    fb.label('inv')
    fb.op('GetGlobal', dst=mp, **{'global': g_mg})
    fb.op('Call2', dst=b1, fun=rm_fn, arg0=mp, arg1=ad)
    fb.op('GetGlobal', dst=mp, **{'global': g_mb})
    fb.op('Call2', dst=b1, fun=rm_fn, arg0=mp, arg1=ad)
    fb.label('no')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    return fb.build()


def march_member(fb, b, cx, army, yes, no, be=None, fac=None):
    """Jump to `yes` when `army` is a protected marcher, else to `no` (docs/AI-POLICY.md "March membership")."""
    ok = fb.reg(cx.t('bool'))
    be_r = be if be is not None else b.var_null('ent.Entity')
    fac_r = fac if fac is not None else b.var_null('ent.Faction')
    flags = (1 if be is not None else 0) | (2 if fac is not None else 0)
    fb.op('Call4', dst=ok, fun=cx.emit_once('hl_march_member', build_hl_march_member),
          arg0=army, arg1=be_r, arg2=fac_r, arg3=b.const('i32', flags))
    fb.op('JTrue', cond=ok, offset=yes)
    fb.op('JAlways', offset=no)


def march_admit(fb, b, cx, helpers, army, fac, be):
    """Admit `army` to faction `fac`'s march on base `be` in the base's current go: the accepted departure (go.py's approach
    Move, raze.py's wave sends) or an explicit admission of an army already standing in the strike. Idempotent (a member of this
    base and go is only renewed, no row); a new row `bcmem` act admit (f, a, tgt, go) per army and go. Nothing without a go.
    The record the army lost in this go (MARCH_OUT) is gated by the caller (shared `_march_admit`) and cleared here."""
    u = _uid('mad')
    cur = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, GO), fb.dyn(be))
    fb.op('JNull', reg=cur, offset=u + 'd')
    gq, oq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gq, src=cur)
    mg, mbm = _global_map(fb, b, cx, MARCH_GO), _global_map(fb, b, cx, MARCH_BASE)
    ov = b.call('haxe.ds.ObjectMap.get', mg, fb.dyn(army))
    fb.op('JNull', reg=ov, offset=u + 'n')
    ob = b.call('haxe.ds.ObjectMap.get', mbm, fb.dyn(army))
    fb.op('JNull', reg=ob, offset=u + 'n')
    fb.op('JNotEq', a=ob, b=fb.dyn(be), offset=u + 'n')
    fb.op('SafeCast', dst=oq, src=ov)
    fb.op('JEq', a=oq, b=gq, offset=u + 'd')
    fb.label(u + 'n')
    b.call('haxe.ds.ObjectMap.set', mg, fb.dyn(army), fb.dyn(gq))
    b.call('haxe.ds.ObjectMap.set', mbm, fb.dyn(army), fb.dyn(be))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, MARCH_OUT), fb.dyn(army))
    g = fb.try_()
    _log_ev(fb, b, cx, helpers, 'bcmem', [('f', fb.get(fac, 'kind')), ('a', army), ('tf', tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('go', gq), ('act', 'admit'), ('why', 'dispatch')])
    fb.end_try(g)
    fb.label(u + 'd')


def march_release(fb, b, cx, helpers, army, act, why):
    """End `army`'s membership (nothing when it has none) and remember the go it lost it in (MARCH_OUT: the rejoin gate). `act`:
    'release' when the campaign ends it (the go is over, the target invalid, peace) or 'loss' when another owner took the army
    (a worm flee, a rotation / emergency hold, the fight retreat, a higher claim, a dying or starving army, a refused send);
    `why` the reason. Each is a str or a String register. One row `bcmem` (f, a, tgt = the base it marched on, go, act, why)."""
    u = _uid('mrl')
    mg, mbm = _global_map(fb, b, cx, MARCH_GO), _global_map(fb, b, cx, MARCH_BASE)
    gv = b.call('haxe.ds.ObjectMap.get', mg, fb.dyn(army))
    fb.op('JNull', reg=gv, offset=u + 'd')
    mb = b.call('haxe.ds.ObjectMap.get', mbm, fb.dyn(army))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, MARCH_OUT), fb.dyn(army), gv)
    b.call('haxe.ds.ObjectMap.remove', mg, fb.dyn(army))
    b.call('haxe.ds.ObjectMap.remove', mbm, fb.dyn(army))
    g = fb.try_()
    gq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gq, src=gv)
    be = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=be, src=b.cast(mb, 'ent.Entity'))
    _log_ev(fb, b, cx, helpers, 'bcmem', [('f', fb.get(b.call('ent.Entity.get_owner', army), 'kind')), ('a', army),
                                          ('tf', tgt_kind(fb, b, cx, be)), ('tgt', be), ('go', gq), ('act', act), ('why', why)])
    fb.end_try(g)
    fb.label(u + 'd')


def build_hl_camp_base(cx):
    """aimod_camp_base(fac: ent.Faction, ld: ent.Faction, bind: bool) -> ent.Entity | null."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction'), cx.t('bool')], cx.t('ent.Entity'))
    b = B(fb)
    be = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=be)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='d')
    fb.op('JNull', reg=1, offset='d')
    cbm = _global_map(fb, b, cx, CAMP_BASE)
    ov = b.call('haxe.ds.ObjectMap.get', cbm, fb.dyn(0))
    fb.op('JNull', reg=ov, offset='f')
    cand = b.cast(ov, 'ent.Entity')
    mbs = b.field(1, 'mainBases')
    fb.op('JNull', reg=mbs, offset='f')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('l')
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset='f')
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ms, offset='l')
    me = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=me, src=ms)
    fb.op('JNotEq', a=me, b=cand, offset='l')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms), offset='l')
    fb.op('Mov', dst=be, src=cand)
    fb.op('JAlways', offset='d')
    fb.label('f')
    mb = b.call('ent.Faction.get_mainBase', 1)
    fb.op('JNull', reg=mb, offset='d')
    fb.op('Mov', dst=be, src=mb)
    fb.op('JFalse', cond=2, offset='d')
    ov2 = b.call('haxe.ds.ObjectMap.get', cbm, fb.dyn(0))
    fb.op('JNull', reg=ov2, offset='n')
    fb.op('JEq', a=ov2, b=fb.dyn(be), offset='d')
    fb.label('n')
    b.call('haxe.ds.ObjectMap.set', cbm, fb.dyn(0), fb.dyn(be))
    gen = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gen, src=b.const('f64', 0))
    gm = _global_map(fb, b, cx, CAMP_GEN)
    gv = b.call('haxe.ds.ObjectMap.get', gm, fb.dyn(0))
    fb.op('JNull', reg=gv, offset='g')
    fb.op('SafeCast', dst=gen, src=gv)
    fb.label('g')
    fb.op('Add', dst=gen, a=gen, b=b.const('f64', 1))
    b.call('haxe.ds.ObjectMap.set', gm, fb.dyn(0), fb.dyn(gen))
    _clear_maps(fb, cx, fb.dyn(0), REBIND_RESET)
    fb.label('d')
    fb.end_try(g)
    fb.op('Ret', ret=be)
    return fb.build()


def camp_base(fb, b, cx, fac, ld, no, bind=False):
    """The exact base faction `fac`'s campaign against leader `ld` is about, in an Entity register; jump to `no` when
    `ld` has no main base. `bind` writes the binding and resets wave state on a base change."""
    be = fb.reg(cx.t('ent.Entity'))
    fb.op('Call3', dst=be, fun=cx.emit_once('hl_camp_base', build_hl_camp_base),
          arg0=fac, arg1=ld, arg2=b.var_bool(bind))
    fb.op('JNull', reg=be, offset=no)
    return be


def reach_valid(fb, b, cx, fac, be, t, unknown, max_age=REACH_FRESH):
    """Fall through when faction `fac` has a fresh campaign reach post (`REACH_T` within `max_age` s) matching both
    exact bound base `be` (`CAMP_BASE == be` and `REACH_BASE == be`, non-null) and current campaign generation
    (`REACH_GEN == CAMP_GEN`, both present); jump to `unknown` otherwise (missing, stale, unbound, or different
    base/generation — no post means unknown)."""
    fb.op('JNull', reg=be, offset=unknown)
    fac_d, be_d = fb.dyn(fac), fb.dyn(be)
    get_fn = cx.fn('haxe.ds.ObjectMap.get').findex.value
    mp = fb.reg(cx.t('haxe.ds.ObjectMap'))
    dv = fb.reg(cx.t('dyn'))
    q1, q2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, REACH_T)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('SafeCast', dst=q1, src=dv)
    fb.op('Sub', dst=q1, a=t, b=q1)
    fb.op('JSLt', a=q1, b=b.const('f64', 0), offset=unknown)
    fb.op('JSGt', a=q1, b=b.const('f64', max_age), offset=unknown)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, CAMP_BASE)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('JNotEq', a=dv, b=be_d, offset=unknown)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, REACH_BASE)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('JNotEq', a=dv, b=be_d, offset=unknown)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, CAMP_GEN)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('SafeCast', dst=q1, src=dv)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, REACH_GEN)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('SafeCast', dst=q2, src=dv)
    fb.op('JNotEq', a=q2, b=q1, offset=unknown)


def read_reach(fb, b, cx, fac, be, t, unknown, dst=None, max_age=REACH_FRESH):
    """Read faction `fac`'s validated campaign reach (`REACH`, f64) for exact base `be` at time `t` into `dst`
    (or a new f64 register). Validates freshness (`REACH_T` within `max_age` s), exact bound/posted base
    (`CAMP_BASE == be` and `REACH_BASE == be`), and current generation (`REACH_GEN == CAMP_GEN`); jumps to `unknown`
    without modifying `dst` when absent, stale, unbound, or mismatched (no post means unknown)."""
    reach_valid(fb, b, cx, fac, be, t, unknown, max_age=max_age)
    r = dst if dst is not None else fb.reg(cx.t('f64'))
    mp = fb.reg(cx.t('haxe.ds.ObjectMap'))
    dv = fb.reg(cx.t('dyn'))
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, REACH)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=cx.fn('haxe.ds.ObjectMap.get').findex.value, arg0=mp, arg1=fb.dyn(fac))
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('SafeCast', dst=r, src=dv)
    return r


def write_reach(fb, b, cx, fac, be, t, ph, reach_val):
    """Post faction `fac`'s campaign reach `reach_val` (f64) for bound base `be` at time `t` and phase `ph` (i32),
    stamping `REACH`, `REACH_T`, `REACH_BASE = be`, and `REACH_GEN = CAMP_GEN[fac]`. Maintains `REACH_S` (start of
    continuous attrition shortfall under 1) and `REACH_ZERO_S` (start of continuous true zero-reach `<= 0` in phase 0
    while not actively defending home via `rly` / live `Defense` orders); cleared on any gap, base/gen change, phase != 0,
    or positive reach. Skips posting when `be` is null or `CAMP_GEN[fac]` is absent (unbound)."""
    u = _uid('wrc')
    fb.op('JNull', reg=be, offset=u + 'd')
    fac_d, be_d, t_d = fb.dyn(fac), fb.dyn(be), fb.dyn(t)
    get_fn = cx.fn('haxe.ds.ObjectMap.get').findex.value
    rm_fn = cx.fn('haxe.ds.ObjectMap.remove').findex.value
    mp = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, CAMP_GEN)})
    fb.op('JNull', reg=mp, offset=u + 'd')
    gen_d = fb.reg(cx.t('dyn'))
    fb.op('Call2', dst=gen_d, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=gen_d, offset=u + 'd')
    rrs = _global_map(fb, b, cx, REACH_S)
    rrz = _global_map(fb, b, cx, REACH_ZERO_S)
    rm_ok = fb.reg(cx.t('bool'))
    # Keep REACH_S / REACH_ZERO_S only when the previous post is fresh and for this exact bound (be, gen)
    reach_valid(fb, b, cx, fac_d, be_d, t, u + 'gp')
    fb.op('JAlways', offset=u + 'gk')
    fb.label(u + 'gp')
    fb.op('Call2', dst=rm_ok, fun=rm_fn, arg0=rrs, arg1=fac_d)
    fb.op('Call2', dst=rm_ok, fun=rm_fn, arg0=rrz, arg1=fac_d)
    fb.label(u + 'gk')
    for name, val_d in ((REACH, fb.dyn(reach_val)), (REACH_T, t_d), (REACH_BASE, be_d), (REACH_GEN, gen_d)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, name), fac_d, val_d)
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset=u + 'clr')
    fb.op('JSGte', a=reach_val, b=b.const('f64', 1), offset=u + 'clr')
    sv = fb.reg(cx.t('dyn'))
    fb.op('Call2', dst=sv, fun=get_fn, arg0=rrs, arg1=fac_d)
    fb.op('JNotNull', reg=sv, offset=u + 'zchk')
    b.call('haxe.ds.ObjectMap.set', rrs, fac_d, t_d)
    fb.op('JAlways', offset=u + 'zchk')
    fb.label(u + 'clr')
    fb.op('Call2', dst=rm_ok, fun=rm_fn, arg0=rrs, arg1=fac_d)
    fb.label(u + 'zchk')
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset=u + 'zclr')
    fb.op('JSGt', a=reach_val, b=b.const('f64', 0), offset=u + 'zclr')
    hdef = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=hdef, fun=build_home_defending(cx), arg0=b.cast(fac_d, 'ent.Faction'))
    fb.op('JTrue', cond=hdef, offset=u + 'zclr')
    zv = fb.reg(cx.t('dyn'))
    fb.op('Call2', dst=zv, fun=get_fn, arg0=rrz, arg1=fac_d)
    fb.op('JNotNull', reg=zv, offset=u + 'd')
    b.call('haxe.ds.ObjectMap.set', rrz, fac_d, t_d)
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'zclr')
    fb.op('Call2', dst=rm_ok, fun=rm_fn, arg0=rrz, arg1=fac_d)
    fb.label(u + 'd')
