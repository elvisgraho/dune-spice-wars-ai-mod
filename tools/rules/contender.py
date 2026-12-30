"""Unified contender & truce veto predicate (Step 51 Wave 3A).

Exports one cached standalone HL helper `build_contender_veto(cx)` (`aimod_contender_veto(fac, peer, mode) -> bool`,
cached on `cx.__dict__['_cont_veto_fid']`) shared across:
- `CONT_TRUCE = 0` (`rules/bkill.py` `PK_TRUCE`),
- `CONT_CONSOL = 1` (`rules/frontcap.py` `PK_CONSOL`),
- `CONT_INCOMING = 2` (`rules/peace.py` incoming at-war truce gate).

100% FoW-safe: reads only public scoreboard/victory state (`bkcand`, `REAL_ETA`, `RIVAL`, Hegemony, game time) and
`fac`'s own target-cooldown / own-army combat state (`PREV_TGT`, `bktg`, `V_STALL_SKIP`, own armies fighting or
occupying within `CONT_FIGHT_R` of `peer`'s living structures).
"""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.councilobj import _pair_map

CONT_TRUCE = 0
CONT_CONSOL = 1
CONT_INCOMING = 2

CONT_ETA_D = 75.0       # days: credible win contender finish horizon (= TRUCE_CONTENDER_D)
CONT_RIV_ETA_D = 40.0   # days: distant bkrv exemption floor during active campaign in CONT_CONSOL (= FC_CONSOL_RIV_ETA)
CONT_PREV_T = 600.0     # s: recent target cooldown for PREV_TGT / bktg / V_STALL_SKIP (= TRUCE_PREV_TGT_T)
CONT_HEG_T = 3000.0     # s: late-game Hegemony-leader veto start time (= TRUCE_HEG_T / PEACE_HEG_T)
CONT_HEG_LEAD = 1000.0  # Hegemony lead over us (combined with top rival) blocking truce (= TRUCE_HEG_LEAD)
CONT_FIGHT_R = 250.0    # units: own army fighting/occupying within this of peer's living structure (= TRUCE_VILL_R)
CRISIS_ETA_D = 15.0     # days: imminent leader finish horizon for crisis-coalition truce override
CRISIS_GAP_D = 5.0      # days: minimum REAL_ETA lead the leader must have over peer for crisis-coalition override


def emit_crisis_coalition_ok(fb, b, cx, fac, peer, yes, no=None, st=None):
    """Jump to `yes` when `fac` is in a non-voluntary `PLAN_LEVEL >= 2` crisis against `cur = V_TGT`
    (`REAL_ETA[cur] <= CRISIS_ETA_D`) and `peer` is a strictly-behind co-belligerent (`peer != cur`, `peer != bkl`,
    `areAtWar(peer, cur)`, `REAL_ETA[peer] >= REAL_ETA[cur] + CRISIS_GAP_D`). Jumps to `no` if given, else falls through."""
    u = _uid('cco')
    out_no = no if no is not None else u + 'no'
    f64 = cx.t('f64')
    fb.op('JNull', reg=fac, offset=out_no)
    fb.op('JNull', reg=peer, offset=out_no)
    fb.op('JEq', a=fac, b=peer, offset=out_no)
    bks.plan_level_below(fb, b, cx, fac, 2, out_no)
    bks.plan_voluntary(fb, b, cx, fac, u + 'nv')
    fb.op('JAlways', offset=out_no)
    fb.label(u + 'nv')
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=tv, offset=out_no)
    cur = b.as_a(tv, 'ent.Faction', out_no)
    fb.op('JEq', a=peer, b=cur, offset=out_no)
    st_r = st if st is not None else _state(fb, b, cx)
    fb.op('JNull', reg=st_r, offset=out_no)
    bklv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(st_r))
    fb.op('JNull', reg=bklv, offset=u + 'nb')
    fb.op('JEq', a=b.as_a(bklv, 'ent.Faction', u + 'nb'), b=peer, offset=out_no)
    fb.label(u + 'nb')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st_r, peer, cur), offset=out_no)
    ceta, peta, lim = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    cev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(cur))
    fb.op('JNull', reg=cev, offset=out_no)
    fb.op('SafeCast', dst=ceta, src=cev)
    fb.op('JSGt', a=ceta, b=b.const('f64', CRISIS_ETA_D), offset=out_no)
    pev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(peer))
    fb.op('JNull', reg=pev, offset=yes)
    fb.op('SafeCast', dst=peta, src=pev)
    fb.op('Add', dst=lim, a=ceta, b=b.const('f64', CRISIS_GAP_D))
    fb.op('JSLt', a=peta, b=lim, offset=out_no)
    fb.op('JAlways', offset=yes)
    if no is None:
        fb.label(out_no)


def build_contender_veto(cx, new_ids=None):
    """aimod_contender_veto(fac: ent.Faction, peer: ent.Faction, mode: i32) -> bool.
    Cached once per image on `cx.__dict__['_cont_veto_fid']`. Returns True when signing/proposing a truce with `peer`
    must be vetoed because `peer` is a pending leader candidate (`bkcand`), a win contender (`REAL_ETA <= 75d`, or
    non-exempt `bkrv` in `CONT_CONSOL`), a late Hegemony contender (`>= 18k & > my_heg`, or `>= 20k` in `CONT_CONSOL`),
    the late-game Hegemony leader (`t >= 3000 & peer_heg >= my_heg + 1000 & peer_heg >= top_heg`), a recent target
    (`PREV_TGT` / `bktg` / `V_STALL_SKIP <= 600s`), or actively engaged by our own combat armies (occupying `peer`'s
    structure or fighting/occupying within `250u` of `peer`'s living structures)."""
    fid = cx.__dict__.get('_cont_veto_fid')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    f64, i32 = cx.t('f64'), cx.t('i32')
    ft_f = cx.t('ent.Faction')
    fb = FB(cx, [ft_f, ft_f, i32], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JEq', a=0, b=1, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    t = fb.reg(f64)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    zi = b.const('i32', 0)
    zero = b.const('f64', 0)

    # 1. Pending consensus leader candidate (`bkcand[st] == peer`)
    routes = bks.raw_routes(fb, b, cx, st)
    fb.op('JEq', a=routes, b=zi, offset='chk_rec')  # the all-on fallback has no real contenders
    bcv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkcand'), fb.dyn(st))
    fb.op('JNull', reg=bcv, offset='no_bkc')
    fb.op('JEq', a=b.as_a(bcv, 'ent.Faction', 'no_bkc'), b=1, offset='veto')
    fb.label('no_bkc')

    # Crisis-coalition override (`CONT_TRUCE` & `CONT_INCOMING`): bypass contender vetoes #2-#4 while keeping
    # `bkcand` (#1), recent-target (#5), and active-battle/occupation (#6).
    fb.op('JEq', a=2, b=b.const('i32', CONT_CONSOL), offset='no_cc')
    emit_crisis_coalition_ok(fb, b, cx, 0, 1, 'chk_rec', st=st)
    fb.label('no_cc')

    # 2. Credible win contender (`REAL_ETA[peer] <= 75d`) + `CONT_CONSOL` `bkrv` rule
    xd = fb.reg(f64)
    fb.op('Mov', dst=xd, src=b.const('f64', bks.ETA_MAX))
    xdv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(1))
    fb.op('JNull', reg=xdv, offset='no_eta')
    fb.op('SafeCast', dst=xd, src=xdv)
    fb.op('JSLte', a=xd, b=b.const('f64', CONT_ETA_D), offset='veto')
    fb.label('no_eta')
    fb.op('JNotEq', a=2, b=b.const('i32', CONT_CONSOL), offset='no_rv')
    rvv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.RIVAL), fb.dyn(st))
    fb.op('JNull', reg=rvv, offset='no_rv')
    fb.op('JNotEq', a=b.as_a(rvv, 'ent.Faction', 'no_rv'), b=1, offset='no_rv')
    # During active leader campaign (`PLAN_LEVEL >= 1`), allow trucing a distant `bkrv` (`REAL_ETA > 40d`)
    plv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(0))
    fb.op('JNull', reg=plv, offset='veto')
    pli = fb.reg(i32)
    fb.op('SafeCast', dst=pli, src=plv)
    fb.op('JSLt', a=pli, b=b.const('i32', 1), offset='veto')
    fb.op('JSLte', a=xd, b=b.const('f64', CONT_RIV_ETA_D), offset='veto')
    fb.label('no_rv')

    # 3. Late Hegemony contender (`>= 18k & > my_heg`; `CONT_CONSOL` also vetoes any `>= 20k`)
    heg = fb.reg(i32)
    fb.op('And', dst=heg, a=routes, b=b.const('i32', 1))
    fb.op('JEq', a=heg, b=zi, offset='chk_rec')
    xh, my_heg = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=xh, src=b.call('ent.Faction.getResource', 1, b.const('i32', 7)))
    fb.op('Mov', dst=my_heg, src=b.call('ent.Faction.getResource', 0, b.const('i32', 7)))
    fb.op('JNotEq', a=2, b=b.const('i32', CONT_CONSOL), offset='chk_h18')
    fb.op('JSGte', a=xh, b=b.const('f64', bks.LATE_HEG), offset='veto')
    fb.label('chk_h18')
    fb.op('JSLt', a=xh, b=b.const('f64', bks.LATE_HEG * bks.LATE_KEEP), offset='chk_hl')
    fb.op('JSGt', a=xh, b=my_heg, offset='veto')

    # 4. Late-game Hegemony leader (`t >= 3000 & peer_heg >= my_heg + 1000 & peer_heg >= top_heg`)
    fb.label('chk_hl')
    fb.op('JSLt', a=t, b=b.const('f64', CONT_HEG_T), offset='chk_rec')
    lim, top_h, yh = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('Add', dst=lim, a=my_heg, b=b.const('f64', CONT_HEG_LEAD))
    fb.op('JSLt', a=xh, b=lim, offset='chk_rec')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='chk_rec')
    fb.op('Mov', dst=top_h, src=b.const('f64', -1))
    hi = fb.reg(i32)
    fb.op('Mov', dst=hi, src=zi)
    b.loop_head('hl_lp')
    fb.op('JSGte', a=hi, b=b.field(facs, 'length'), offset='hl_dn')
    hy = b.as_a(b.call('hl.types.ArrayObj.getDyn', facs, hi), 'ent.Faction', 'hl_nx')
    fb.op('JEq', a=hy, b=0, offset='hl_nx')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', hy), offset='hl_nx')
    fb.op('Mov', dst=yh, src=b.call('ent.Faction.getResource', hy, b.const('i32', 7)))
    fb.op('JSLte', a=yh, b=top_h, offset='hl_nx')
    fb.op('Mov', dst=top_h, src=yh)
    fb.label('hl_nx')
    fb.op('Incr', dst=hi)
    fb.op('JAlways', offset='hl_lp')
    fb.label('hl_dn')
    fb.op('JSGte', a=xh, b=top_h, offset='veto')

    # 5. Recent target cooldown (`PREV_TGT`, `bktg`, `V_STALL_SKIP <= 600s`)
    fb.label('chk_rec')
    age = fb.reg(f64)
    pfv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PREV_TGT), fb.dyn(0))
    fb.op('JNull', reg=pfv, offset='no_pf')
    fb.op('JNotEq', a=b.as_a(pfv, 'ent.Faction', 'no_pf'), b=1, offset='no_pf')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.PREV_T), 0, t, 'no_pf', dst=age)
    fb.op('JSLt', a=age, b=zero, offset='no_pf')
    fb.op('JSLte', a=age, b=b.const('f64', CONT_PREV_T), offset='veto')
    fb.label('no_pf')
    _age(fb, b, cx, _pair_map(fb, b, cx, 'bktg', 0), 1, t, 'no_bt', dst=age)
    fb.op('JSLt', a=age, b=zero, offset='no_bt')
    fb.op('JSLte', a=age, b=b.const('f64', CONT_PREV_T), offset='veto')
    fb.label('no_bt')
    _age(fb, b, cx, _fac_map(fb, b, cx, bks.V_STALL_SKIP, 0), 1, t, 'no_vs', dst=age)
    fb.op('JSLt', a=age, b=zero, offset='no_vs')
    fb.op('JSLte', a=age, b=b.const('f64', CONT_PREV_T), offset='veto')
    fb.label('no_vs')

    # 6. Active battle / occupation near `peer`'s structures (`isFighting` or occupying within 250u)
    xst = b.cast(fb.get(1, 'structures', 'array'), 'hl.types.ArrayObj')
    narr, nlen = _my_armies(fb, b, 0, 'end')
    ni, vi = fb.reg(i32), fb.reg(i32)
    nae, xse = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    na = _army_loop(fb, b, narr, nlen, ni, 'al', 'end', transported=False)
    fb.op('JNotNull', reg=b.field(na, 'harvestComponent'), offset='al')
    fb.op('Mov', dst=nae, src=na)
    nocc = b.field(na, 'occupiedStructure')
    fb.op('JNull', reg=nocc, offset='fck')
    fb.op('Mov', dst=xse, src=nocc)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', xse), b=1, offset='veto')
    fb.op('JAlways', offset='vchk')
    fb.label('fck')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', nae), offset='al')
    fb.label('vchk')
    fb.op('JNull', reg=xst, offset='al')
    fb.op('Mov', dst=vi, src=zi)
    b.loop_head('vl')
    fb.op('JSGte', a=vi, b=b.field(xst, 'length'), offset='al')
    xs = b.as_a(b.call('hl.types.ArrayObj.getDyn', xst, vi), 'ent.Structure', 'vnx')
    fb.op('Mov', dst=xse, src=xs)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', xse), offset='vnx')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', nae, xse), b=b.const('f64', CONT_FIGHT_R), offset='veto')
    fb.label('vnx')
    fb.op('Incr', dst=vi)
    fb.op('JAlways', offset='vl')

    fb.label('veto')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_cont_veto_fid'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid
