"""Base-kill campaign: the go's basis (`aimod_gobasis`, emitted once like `build_agate`; phase.py `_emit_gobasis` calls it).

Built (87) started the go on Mc, the members' mustered power read in one pass, and nothing in phase 2 read it again: killplan 20261218-100309
go 1 started at Mc 1.13M and 15 s later Fremen's 11 armies read `gfar` (`mflux` g1620.167), so one member marched (525k) into the defenders. Until
an army of the go has been sent, the go's basis is the power its members can send NOW (`bcgp`, posted each go pass from the armies that pass the
reach test and the supply filter), read every pass against the same bar that started it."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.bkcamp.shared import BC_T

GO_PW_B = 'bcgpb'    # faction -> base B that GO_PW / GO_PW_T / GO_PW_NOW / GO_PW_ARR / GO_PW_SUP / GO_ETA were posted for
GO_APPR_B = 'bcapb'  # faction -> base B that GO_APPR was stamped for
GOBASIS_HYST = 0.90  # hysteresis on kill_bar: absorbs +-5-10% Da jitter across the 5-10s pre-departure sync window while catching real dropouts
BC_GOBASIS_WIN = 4 * BC_T  # s: initial pre-departure sync window (2*BC_T post wait + BC_GOHOLD + margin = 20 s); gobasis never aborts past it


def build_gobasis(cx, helpers):
    """aimod_gobasis(be, fac, bar, log) -> the sum of the fresh `bcgp` posts of the factions bound to `be` in this go; -1 when no reading stands
    (no go, a member has sent armies in this go, an active member holds `FOOT_ANNEX`, elapsed `now - gt > BC_GOBASIS_WIN`, `bcsmc[fac] >= bar`,
    no fresh post since the go time, or an active level-2 at-war member has not posted yet inside the first 2 * BC_T s).
    `log`: one `gomc` row per member (its Mc post `mo`, its gfar power, its go power, the post's age, whether it sent): the reading of what the go started on."""
    fb = FB(cx, [cx.t('ent.Entity'), cx.t('ent.Faction'), cx.t('f64'), cx.t('bool')], cx.t('f64'))
    b = B(fb)
    be, fac, bar, lg = 0, 1, 2, 3
    res, gt, q, tq, sm, now = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Mov', dst=res, src=b.const('f64', -1))
    gv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO), fb.dyn(be))
    fb.op('Mov', dst=gt, src=b.const('f64', 0))
    fb.op('JNull', reg=gv, offset='gb_g0')
    fb.op('SafeCast', dst=gt, src=gv)
    fb.label('gb_g0')
    st = _state(fb, b, cx)
    fb.op('Mov', dst=now, src=b.field(st, 'time'))
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset='end')
    ow = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=ow, src=b.call('ent.Entity.get_owner', be))
    lv_m = _global_map(fb, b, cx, bks.PLAN_LEVEL)
    fan_m = _global_map(fb, b, cx, bks.FOOT_ANNEX)
    fb.op('Mov', dst=sm, src=b.const('f64', 0))
    nfr, k, li = (fb.reg(cx.t('i32')) for _ in range(3))
    fb.op('Mov', dst=nfr, src=b.const('i32', 0))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    sent, anys, miss, fresh, fhold = (fb.reg(cx.t('bool')) for _ in range(5))
    fb.op('Bool', dst=anys, value=False)
    fb.op('Bool', dst=miss, value=False)
    fb.op('Bool', dst=fhold, value=False)
    b.loop_head('gb_l')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset='gb_d')
    fx = b.call('hl.types.ArrayObj.getDyn', fs, k)
    fb.op('Incr', dst=k)
    bks.same_base(fb, b, cx, fx, be, 'gb_l')
    ft = b.cast(fx, 'ent.Faction')
    fb.op('Bool', dst=sent, value=False)
    fb.op('Bool', dst=fresh, value=False)
    fb.op('Mov', dst=tq, src=b.const('f64', -1))  # the post's age (-1: none fresh for this base/go)
    # no go has started on `be` yet (gt == 0, e.g. first-go `gomc` before `bcgo[be] = t`): ignore prior-base GO_APPR / GO_PW / FOOT_ANNEX
    fb.op('JSLte', a=gt, b=b.const('f64', 0), offset='gb_ms')
    # active foothold capture (`FOOT_ANNEX[fx]`): member intentionally pauses departure in go.py (`mu_start`)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', fan_m, fx), offset='gb_nfa')
    fb.op('JNull', reg=ow, offset='gb_nfa')
    fb.op('JNull', reg=ft, offset='gb_nfa')
    lfa = b.call('haxe.ds.ObjectMap.get', lv_m, fx)
    fb.op('JNull', reg=lfa, offset='gb_nfa')
    fb.op('SafeCast', dst=li, src=lfa)
    fb.op('JSLt', a=li, b=b.const('i32', 2), offset='gb_nfa')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, ft, ow), offset='gb_nfa')
    fb.op('Bool', dst=fhold, value=True)
    fb.label('gb_nfa')
    apb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, GO_APPR_B), fx)
    fb.op('JNull', reg=apb, offset='gb_apb')
    fb.op('JNotEq', a=apb, b=fb.dyn(be), offset='gb_ns')
    fb.label('gb_apb')
    av = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_APPR), fx)
    fb.op('JNull', reg=av, offset='gb_ns')
    fb.op('SafeCast', dst=q, src=av)
    fb.op('JSLt', a=q, b=gt, offset='gb_ns')
    fb.op('Bool', dst=sent, value=True)
    fb.op('Bool', dst=anys, value=True)
    fb.label('gb_ns')
    gpb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, GO_PW_B), fx)
    fb.op('JNull', reg=gpb, offset='gb_gpb')
    fb.op('JNotEq', a=gpb, b=fb.dyn(be), offset='gb_ms')
    fb.label('gb_gpb')
    pt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_PW_T), fx)
    fb.op('JNull', reg=pt, offset='gb_ms')
    fb.op('SafeCast', dst=q, src=pt)
    fb.op('JSLt', a=q, b=gt, offset='gb_ms')
    fb.op('Sub', dst=tq, a=now, b=q)
    fb.op('JSLte', a=tq, b=b.const('f64', 2 * BC_T + 1), offset='gb_fr')  # stale post (member left phase 2 / peace)
    fb.op('Mov', dst=tq, src=b.const('f64', -1))
    fb.op('JAlways', offset='gb_ms')
    fb.label('gb_fr')
    fb.op('Bool', dst=fresh, value=True)
    fb.op('Incr', dst=nfr)
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_PW), fx)
    fb.op('JNull', reg=pv, offset='gb_lg')
    fb.op('SafeCast', dst=q, src=pv)
    fb.op('Add', dst=sm, a=sm, b=q)
    fb.op('JAlways', offset='gb_lg')
    fb.label('gb_ms')  # not freshly posted in this go: check whether it is an active phase-2 member still due to post
    fb.op('JNull', reg=ow, offset='gb_lg')
    fb.op('JNull', reg=ft, offset='gb_lg')
    lv = b.call('haxe.ds.ObjectMap.get', lv_m, fx)
    fb.op('JNull', reg=lv, offset='gb_lg')
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JSLt', a=li, b=b.const('i32', 2), offset='gb_lg')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, ft, ow), offset='gb_lg')
    fb.op('Bool', dst=miss, value=True)
    fb.label('gb_lg')
    fb.op('JFalse', cond=lg, offset='gb_nl')
    mo, gf, pw = (fb.reg(cx.t('f64')) for _ in range(3))
    for dst in (mo, gf, pw):
        fb.op('Mov', dst=dst, src=b.const('f64', 0))
    ppb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.P_POST_B), fx)
    fb.op('JNull', reg=ppb, offset='gb_pb')
    fb.op('JNotEq', a=ppb, b=fb.dyn(be), offset='gb_pbd')
    fb.label('gb_pb')
    for dst, name in ((mo, bks.MO_POST), (gf, bks.GF_POST)):
        v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name), fx)
        fb.op('JNull', reg=v, offset='gb_s' + name)
        fb.op('SafeCast', dst=dst, src=v)
        fb.label('gb_s' + name)
    fb.label('gb_pbd')
    fb.op('JFalse', cond=fresh, offset='gb_spw')
    vpw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_PW), fx)
    fb.op('JNull', reg=vpw, offset='gb_spw')
    fb.op('SafeCast', dst=pw, src=vpw)
    fb.label('gb_spw')
    _log_ev(fb, b, cx, helpers, 'gomc', [('f', fb.get(ft, 'kind')), ('tgt', be), ('mo', mo), ('gfar', gf), ('gp', pw), ('age', tq), ('sent', sent)])
    fb.label('gb_nl')
    fb.op('JAlways', offset='gb_l')
    fb.label('gb_d')
    fb.op('JTrue', cond=anys, offset='end')  # an army of the go has been sent: no reading (the march is judged by `kfbad` / the ring)
    fb.op('JTrue', cond=fhold, offset='end')  # an active member holds `FOOT_ANNEX`: foothold capture intentionally pauses departure
    fb.op('JNull', reg=fac, offset='gb_f0')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', fan_m, fb.dyn(fac)), offset='end')  # caller holds `FOOT_ANNEX` directly
    fb.label('gb_f0')
    fb.op('JSLte', a=nfr, b=b.const('i32', 0), offset='end')
    fb.op('Sub', dst=q, a=now, b=gt)
    fb.op('JSGt', a=q, b=b.const('f64', BC_GOBASIS_WIN), offset='end')  # past initial pre-departure sync window: never abort late (e.g. post-foothold)
    fb.op('JFalse', cond=miss, offset='gb_mc')
    fb.op('JSLt', a=q, b=b.const('f64', 2 * BC_T), offset='end')  # wait up to 2 passes for every active member to post before judging the go
    fb.label('gb_mc')
    # refillable campaign pool `Mc` (`bcsmc[fac]`, posted by phase.py this pass): if Mc still clears `bar`, units are merely
    # refilling / finishing occupation on friendly ground rather than lost to death / busy / gfar — never abort
    fb.op('JNull', reg=fac, offset='gb_ret')
    fb.op('JSLte', a=bar, b=b.const('f64', 0), offset='gb_ret')
    mcv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsmc'), fb.dyn(fac))
    fb.op('JNull', reg=mcv, offset='gb_ret')
    fb.op('SafeCast', dst=q, src=mcv)
    fb.op('JSGte', a=q, b=bar, offset='end')
    fb.label('gb_ret')
    fb.op('Mov', dst=res, src=sm)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def _emit_gobasis(fb, b, cx, helpers, fac, be, t, nph, kill_bar):
    """phase.py, phase 2: while no army of the go has been sent, a go that started on Mc (map `bcgmc` 1; not the anvil, not the BC_MUSTER_MAX
    fallback, not a re-arm) must keep GOBASIS_HYST x the bar it started on (`kill_bar`, unified with solo floor) in the members' sendable power
    (`aimod_gobasis`). Skipped while an active member holds `FOOT_ANNEX`, past `BC_GOBASIS_WIN` (20 s initial pre-departure sync window), or while
    `bcsmc[fac]` still clears `bar` (units refilling / finishing occupation). Under it the go is not launched as a drip: the phase returns to the
    muster (2 -> 1, held BC_GOHOLD s in `p_cond` so it decides before go.py's 2*BC_T+1 departure window; nothing failed, so no regroup wait) where
    the members' armies keep converting (Annex launches, foothold) until the power is there. Armies marching are never read here (the helper returns
    -1): a dip on the march is `kfbad`'s and the ring's.
    Row `kgohold` (gp = the sendable power, bar = kill_bar * GOBASIS_HYST). Falls through otherwise."""
    gm = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_MC), fb.dyn(be))
    fb.op('JNull', reg=gm, offset='gh_ok')
    gmi, lgf = fb.reg(cx.t('i32')), fb.reg(cx.t('bool'))
    fb.op('SafeCast', dst=gmi, src=gm)
    fb.op('JSLt', a=gmi, b=b.const('i32', 1), offset='gh_ok')
    fb.op('Bool', dst=lgf, value=False)
    gp, bar = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mul', dst=bar, a=kill_bar, b=_ratio(fb, b, GOBASIS_HYST))
    fb.op('Call4', dst=gp, fun=helpers['gobasis'], arg0=be, arg1=fac, arg2=bar, arg3=lgf)
    fb.op('JSLt', a=gp, b=b.const('f64', 0), offset='gh_ok')
    fb.op('JSGte', a=gp, b=bar, offset='gh_ok')
    _throttle(fb, b, cx, 'kgohold', fac, 30, 'gh_nl')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kgohold'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('gp', gp), ('bar', bar)])
    fb.label('gh_nl')
    fb.op('Mov', dst=nph, src=b.const('i32', 1))
    fb.op('JAlways', offset='p_cond')
    fb.label('gh_ok')


def _emit_gomc_row(fb, b, cx, helpers, be):
    """phase.py, the pass that starts a go from the muster: one `gomc` row per member (see `build_gobasis`)."""
    r, lgt, nf = fb.reg(cx.t('f64')), fb.reg(cx.t('bool')), fb.reg(cx.t('ent.Faction'))
    fb.op('Bool', dst=lgt, value=True)
    fb.op('Null', dst=nf)
    fb.op('Call4', dst=r, fun=helpers['gobasis'], arg0=be, arg1=nf, arg2=b.const('f64', 0), arg3=lgt)
