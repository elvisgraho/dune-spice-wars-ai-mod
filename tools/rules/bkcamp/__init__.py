"""Base-kill campaign (stage 3; docs/AI-POLICY.md): `build_bk_campaign` emits one
bytecode function per pass from its prologue entries (capmode, vstrike) and section emitters (one module each, in pass
order): numbers, cfhold, phase, member, muster, go, raze (sharing context via `rules.common._take`/`_give`). Campaign
state: rules/bkstate.py; shared thresholds: rules/thresholds.py; the base-kill plan (threat picture, leader, levels):
rules/bkill.py."""
from types import SimpleNamespace

from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target, _rallying
from rules import bkstate as bks
from rules.commands import _move_to, _moving_to_point, _patrol_to
from rules.micro import skip_withdrawing, skip_focus
from rules.travel import require_walk_budget
from rules.warready import WR_CODE_UNITS, emit_war_ready_eta
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.bkcamp.numbers import _emit_numbers
from rules.bkcamp.cfhold import _emit_cfhold
from rules.bkcamp.capmode import _emit_capmode, release_raided_foothold
from rules.bkcamp.vstrike import _emit_vstrike
from rules.bkcamp.phase import _emit_phase
from rules.bkcamp.member import _emit_member, _make_member_helpers
from rules.bkcamp.muster import _emit_muster
from rules.bkcamp.go import _emit_go, _skip_bk_excluded
from rules.bkcamp.raze import _emit_raze

BC_STAGE_MIN = 90    # staging structure: ours, at least this far from the leader's base (out of its guns, range 80;
                     # a foothold at 150-250 counts) ...
BC_STAGE_MAX = 4000  # ... at most this far (the whole map: user 2026-10-25, match 59: Harkonnen had none within 1000 of
                     # Arrakeen, never mustered and its armies never counted in M; the campaign held off all match)
BC_TRACE = ('act', 'go', 'go_new', 'gad', 'go_raze', 'go_ef', 'gap', 'gzd', 'go_nr', 'go_r', 'go_dr',
            'drd', 'mu_st')  # `bcpass`: the last of these a pass reached
BC_PASS_T = 10       # s: one `bcpass` row per faction this often


def _emit_r74_evict(cx, helpers, arg_types):
    """UnitsInEnemyTerritory (r=74) active withdrawal helper (own HL fn, 0 extra regs in `_emit_npstage` / `build_bk_campaign`).
    Args: `(fac, ow, stg, my, mlen)` -> void. Moves every living non-harvester army of `fac` standing in a zone owned by
    `ow` to the nearest safe own structure or discovered neutral non-deep-desert village (fallback `stg`), undeploying first
    when `canUndeploy` is true, so `r=74` clears promptly instead of waiting indefinitely."""
    fb = FB(cx, arg_types, cx.t('void'))
    b = B(fb)
    fac, ow, stg, my, mlen = 0, 1, 2, 3, 4
    void = fb.reg(cx.t('void'))
    fb.op('JNull', reg=fac, offset='r74_d')
    fb.op('JNull', reg=ow, offset='r74_d')
    fb.op('JNull', reg=my, offset='r74_d')
    st = _state(fb, b, cx)
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    vils = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=vils)
    fb.op('JNull', reg=st, offset='r74_nv')
    fb.op('Mov', dst=vils, src=b.field(st, 'villages'))
    fb.label('r74_nv')
    tu_fn = cx.fn('ent.Unit.tryUndeploy')
    ua, uo = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    ur = fb.reg(cx.code.types[tu_fn.type.value].definition.args[1].value)
    fb.op('Bool', dst=ua, value=False)
    fb.op('Ref', dst=ur, src=ua)
    k, si = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    bd, sd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    ae, rtgt, ce = (fb.reg(cx.t('ent.Entity')) for _ in range(3))
    a = _army_loop(fb, b, my, mlen, k, 'r74_l', 'r74_d')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='r74_l')
    az = b.call('ent.Entity.get_zone', a)
    fb.op('JNull', reg=az, offset='r74_l')
    fb.op('JNotEq', a=b.field(az, 'owner'), b=ow, offset='r74_l')
    _skip_striking(fb, b, cx, helpers, a, 'r74_l')
    skip_withdrawing(fb, b, cx, a, b.field(st, 'time'), 'r74_l')
    _throttle(fb, b, cx, 'npwev', a, 15, 'r74_l')
    fb.op('JFalse', cond=b.call('ent.Unit.canUndeploy', a), offset='r74_mv')
    fb.op('Call2', dst=uo, fun=tu_fn.findex.value, arg0=a, arg1=ur)
    fb.op('JAlways', offset='r74_l')
    fb.label('r74_mv')
    fb.op('Mov', dst=ae, src=a)
    fb.op('Mov', dst=rtgt, src=stg)
    fb.op('Mov', dst=bd, src=b.const('f64', 1 << 29))
    fb.op('JNull', reg=stg, offset='r74_os')
    fb.op('Mov', dst=bd, src=b.call('ent.Entity.getDistTo', ae, stg))
    fb.label('r74_os')
    fb.op('JNull', reg=ss, offset='r74_vs')
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    b.loop_head('r74_ol')
    fb.op('JSGte', a=si, b=b.field(ss, 'length'), offset='r74_vs')
    cs = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, si), 'ent.Structure')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=cs, offset='r74_ol')
    fb.op('Mov', dst=ce, src=cs)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ce), offset='r74_ol')
    cz = b.call('ent.Entity.get_zone', ce)
    fb.op('JNull', reg=cz, offset='r74_ol')
    fb.op('JEq', a=b.field(cz, 'owner'), b=ow, offset='r74_ol')
    fb.op('Mov', dst=sd, src=b.call('ent.Entity.getDistTo', ae, ce))
    fb.op('JSGte', a=sd, b=bd, offset='r74_ol')
    fb.op('Mov', dst=bd, src=sd)
    fb.op('Mov', dst=rtgt, src=ce)
    fb.op('JAlways', offset='r74_ol')
    fb.label('r74_vs')
    fb.op('JNull', reg=vils, offset='r74_go')
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    b.loop_head('r74_vl')
    fb.op('JSGte', a=si, b=b.field(vils, 'length'), offset='r74_go')
    cv = b.cast(b.call('hl.types.ArrayObj.getDyn', vils, si), 'ent.Structure')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=cv, offset='r74_vl')
    fb.op('Mov', dst=ce, src=cv)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ce), offset='r74_vl')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', ce), offset='r74_vl')
    vz = b.call('ent.Entity.get_zone', ce)
    fb.op('JNull', reg=vz, offset='r74_vl')
    fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', vz, fb.dyn(fac)), offset='r74_vl')
    fb.op('JTrue', cond=b.call('ent.Zone.isDeepDesert', vz), offset='r74_vl')
    fb.op('Mov', dst=sd, src=b.call('ent.Entity.getDistTo', ae, ce))
    fb.op('JSGte', a=sd, b=bd, offset='r74_vl')
    fb.op('Mov', dst=bd, src=sd)
    fb.op('Mov', dst=rtgt, src=ce)
    fb.op('JAlways', offset='r74_vl')
    fb.label('r74_go')
    fb.op('JNull', reg=rtgt, offset='r74_l')
    _moving_to_point(fb, b, cx, a, b.field(rtgt, 'posx'), b.field(rtgt, 'posy'), ROT_HOME_R, 'r74_l')
    _move_to(fb, b, cx, a, b.field(rtgt, 'posx'), b.field(rtgt, 'posy'), fac)
    fb.op('JAlways', offset='r74_l')
    fb.label('r74_d')
    fb.op('Ret', ret=void)
    return fb.build()


def _emit_npstage(cx, helpers, free, arg_types, new_ids=None):
    """Peace-staging helper emitted as its own HashLink function (called from `build_bk_campaign` inside its existing trap).
    Args: `(fac, be, stg, t, ctrl)` with the caller's exact register types; returns void. Keep this name non-`build_*` so
    `inject._trap_src()` stays attributed to `bkcamp.build_bk_campaign` (command `dact.src` and trap diagnostics).

    A member at peace with the target while its plan still holds level 2 (forced peace, grace, funding wait, or block): no
    numbers, no phase, no go. Uses the shared pair-owner readiness read (`rules/warready.py`: live status, grace, wake,
    policy holds, live `_war_quote`, due obligations, and concurrent Influence saving) against `BC_NP_BACK` (the time an
    army needs for a capture trip and the walk back to staging):
    - known wait above `BC_NP_BACK` or indefinite `WR_FORBIDDEN` block (standing prohibition, nonpositive income with deficit,
      or units in enemy territory -> release): the campaign lets the armies go. Their claims are not renewed (they lapse in
      CLAIM_TTL s), a protected marcher's membership ends (`bcmem` act release why peace: it would hold P_RAZE indefinitely)
      and the campaign stamp is dropped, so Annex picks, neutral captures and the rest of strat can use them (killplan
      20261218-005819: Smugglers' 9 armies stood at staging for the whole 300 s peace; `090834`: Corrino held armies 440 s on
      an unaffordable war after grace ended). Log `bcamp` act `nrel` (tgt the base, n released this pass, na all armies, left
      s of the shared wait / `WR_INDEF_WAIT` on indefinite blocks), once per 30 s.
    - ready or finite wait within `BC_NP_BACK` (recall): the armies that are mustered at the staging structure (or on their
      way there with our live claim) stay claimed there, and a free army outside BC_STAGE_AT walks to it (plain Move, every
      BC_MOVE_T s, after the refill floors and the strike skips; one in a strike, a waiting worm or an order of its own is
      left to vanilla), so the planned stack arrives together at staging when the war returns. Log `bcamp` act `nowar` (tgt
      the base, s the staging, n the armies held), once per 30 s.
    - `WR_UNKNOWN` (missing / unreadable data): retain a short safety margin (hold already-staged armies, no far recall)
      while keeping the live war check authoritative. The claims lapse CLAIM_TTL s after the plan or the pass stops."""
    fb = FB(cx, arg_types, cx.t('void'))
    b = B(fb)
    fac, be, stg, t, ctrl = 0, 1, 2, 3, 4
    void = fb.reg(cx.t('void'))
    u = 'npst_'  # fixed labels: emitted once, and the smoke test starts at `npst_s`
    fb.label(u + 's')
    n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    rel, rc = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rel, value=False)
    fb.op('Bool', dst=rc, value=False)
    left = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=left, src=b.const('f64', 0))
    wrc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=wrc, src=b.const('f64', 0))
    na = fb.reg(cx.t('i32'))  # the member's army count for `nrel`, set on every path (`mlen` only after the null tests)
    fb.op('Mov', dst=na, src=b.const('i32', 0))
    fb.op('JNull', reg=stg, offset=u + 'e')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset=u + 'e')
    my, mlen = _my_armies(fb, b, fac, u + 'e')
    fb.op('Mov', dst=na, src=mlen)
    bcmc = _global_map(fb, b, cx, bks.CLAIMED)
    # shared war-readiness wait against the walk back; unknown / missing data: hold staged (short safety margin), never recall
    ow = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=ow)
    fb.op('JNull', reg=be, offset=u + 'nl')
    fb.op('Mov', dst=ow, src=b.call('ent.Entity.get_owner', be))
    fb.op('JNull', reg=ow, offset=u + 'nl')
    emit_war_ready_eta(fb, b, cx, fac, ow, t, left, dst_code=wrc, unknown_lbl=u + 'nl', forbidden_lbl=u + 'fr')
    fb.op('Bool', dst=rc, value=True)
    fb.op('JSLte', a=left, b=b.const('f64', BC_NP_BACK), offset=u + 'nl')
    fb.label(u + 'fr')
    fb.op('Bool', dst=rc, value=False)
    fb.op('Bool', dst=rel, value=True)
    fb.label(u + 'nl')
    fb.op('JFalse', cond=rel, offset=u + 'h')
    capm = _global_map(fb, b, cx, bks.CAPTURE_TARGET)
    k2 = fb.reg(cx.t('i32'))
    x2 = _army_loop(fb, b, my, mlen, k2, u + 'rl', u + 'ev')
    bks.march_release(fb, b, cx, helpers, x2, 'release', 'peace')
    b.call('haxe.ds.ObjectMap.remove', capm, fb.dyn(x2))
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', bcmc, fb.dyn(x2)), offset=u + 'rl')
    b.call('haxe.ds.ObjectMap.remove', bcmc, fb.dyn(x2))
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset=u + 'rl')
    fb.label(u + 'ev')
    fb.op('JNotEq', a=wrc, b=b.const('f64', WR_CODE_UNITS), offset=u + 'e')
    r74_fn = _emit_r74_evict(cx, helpers, [fb.regs[r_] for r_ in (fac, ow, stg, my, mlen)])
    if new_ids is not None:
        new_ids.add(r74_fn)
    fb.op('CallN', dst=void, fun=r74_fn, args=[fac, ow, stg, my, mlen])
    fb.op('JAlways', offset=u + 'e')
    fb.label(u + 'h')
    k = fb.reg(cx.t('i32'))
    ok = fb.reg(cx.t('bool'))
    far = fb.reg(cx.t('bool'))
    ocq, d = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    if 'eta' in helpers:
        muv = fb.reg(cx.t('ent.Entity'))
        muhq, muap = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        snj, muix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
        mns = fb.reg(cx.t('bool'))
    x = _army_loop(fb, b, my, mlen, k, u + 'l', u + 'e')
    fb.op('Bool', dst=far, value=False)
    fb.op('JNotNull', reg=b.field(x, 'harvestComponent'), offset=u + 'l')
    ctx = SimpleNamespace(fb=fb, cx=cx, helpers=helpers, new_ids=new_ids, be=be, t=t)
    _skip_bk_excluded(ctx, x, u + 'l')
    skip_withdrawing(fb, b, cx, x, t, u + 'l')
    skip_focus(fb, b, cx, x, t, u + 'l')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', x), offset=u + 'l')
    fb.op('Call2', dst=ok, fun=free, arg0=x, arg1=orders)
    fb.op('JTrue', cond=ok, offset=u + 'f')
    _age(fb, b, cx, bcmc, x, t, u + 'l', dst=ocq)
    fb.op('JSGt', a=ocq, b=b.const('f64', CLAIM_TTL), offset=u + 'l')
    _rallying(fb, b, cx, x, t, u + 'o', u + 'l')
    fb.label(u + 'f')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', x, stg))
    fb.op('JSLte', a=d, b=b.const('f64', BC_STAGE_AT), offset=u + 'o')
    fb.op('JFalse', cond=rc, offset=u + 'l')  # outside the staging: walked in only in the recall window
    fb.op('Bool', dst=far, value=True)
    fb.label(u + 'o')
    _refill_gate(fb, b, cx, x, u + 'l', u + 'rg')
    _skip_striking(fb, b, cx, helpers, x, u + 'l')
    _claim_member(fb, b, cx, helpers, bcmc, x, t, u + 'l')
    fb.op('Incr', dst=n)
    fb.op('JFalse', cond=far, offset=u + 'l')
    if 'eta' in helpers:
        # Airfield shuttle staging (matching muster.py `mu_st`): preserve active Patrol(stg), step into nearest own
        # Airfield circle when shuttle beats walking (e.g. Base #1 -> forward Base #2), and issue Patrol(stg) for shuttle lift
        _mu_stg_shuttle(fb, b, cx, helpers, fac, x, stg, orders, ctrl, muv, muhq, muap, snj, muix,
                        u + 'l', u + 'pat', u + 'rt', new_ids=new_ids)
        fb.op('JAlways', offset=u + 'walk')
        fb.label(u + 'pat')
        fb.op('Bool', dst=mns, value=False)
        _slot_test(fb, b, cx, b.field(x, 'posx'), b.field(x, 'posy'), stg, mns, b.field(ctrl, 'aiOrders'))
        fb.op('JTrue', cond=mns, offset=u + 'mv')
        _patrol_to(fb, b, cx, helpers, b.field(ctrl, 'aiOrders'), x, stg, u + 'mv')
        fb.op('JAlways', offset=u + 'l')
        fb.label(u + 'mv')
        require_walk_budget(fb, b, cx, helpers, x, stg, u + 'l')
        fb.label(u + 'walk')
    else:
        _throttle(fb, b, cx, 'bcnm', x, BC_MOVE_T, u + 'l')
    _moving_to_point(fb, b, cx, x, b.field(stg, 'posx'), b.field(stg, 'posy'), 8, u + 'l')
    _move_to(fb, b, cx, x, b.field(stg, 'posx'), b.field(stg, 'posy'), fac)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'e')
    fb.op('JTrue', cond=rel, offset=u + 'r')
    _throttle(fb, b, cx, 'bcnw', fac, 30, u + 'd')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'nowar'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('s', stg), ('n', fb.dyn(n))])
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'r')
    _throttle(fb, b, cx, 'bcnr', fac, 30, u + 'd')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'nrel'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('n', fb.dyn(n)), ('na', fb.dyn(na)), ('left', left)])
    fb.label(u + 'd')
    fb.op('Ret', ret=void)
    fid = fb.build()
    return fid


def _emit_npstage_call(fb, cx, helpers, fac, be, stg, t, ctrl, free, new_ids=None, *, void=None):
    """Emit the peace-staging helper function, register it in `new_ids`, and emit the parent call inside
    `build_bk_campaign`'s trap. Non-`build_*` helper names preserve `bkcamp.build_bk_campaign` source attribution."""
    npstage = _emit_npstage(cx, helpers, free, [fb.regs[r] for r in (fac, be, stg, t, ctrl)], new_ids=new_ids)
    if new_ids is not None:
        new_ids.add(npstage)
    dst = fb.reg(cx.t('void')) if void is None else void
    fb.op('CallN', dst=dst, fun=npstage, args=[fac, be, stg, t, ctrl])
    return npstage


def _bag_get(fb, b, cx, bag, key, typ):
    """Unpack field `key` from `bag` (dynobj) into a register of HL type `typ`."""
    dst = fb.reg(cx.t(typ))
    fb.op('SafeCast', dst=dst, src=fb.get(bag, key))
    return dst


def _attach_trace(fb, b):
    """Wrap `fb.label` to record the last reached `BC_TRACE` label index into a local `step` i32 register."""
    step = b.var_i32(0)
    raw_label = fb.label

    def _traced(name):
        raw_label(name)
        if name in BC_TRACE:
            fb.op('Mov', dst=step, src=b.const('i32', BC_TRACE.index(name) + 1))

    fb.label = _traced
    return step, raw_label


def _flush_trace(fb, b, bag, step):
    """Write non-zero local `step` into `bag.step`."""
    sk = _uid('trf')
    fb.op('JSLte', a=step, b=b.const('i32', 0), offset=sk)
    b.put(bag, 'step', step)
    fb.label(sk)


def _emit_capmode_fn(cx, helpers, free, new_ids=None):
    """Sibling HL fn for `_emit_capmode`: `(mil, st, t, bag) -> bool` (True = village picked into `bag`)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('logic.state.State'), cx.t('f64'), cx.t('dynobj')], cx.t('bool'))
    b = B(fb)
    st, t, bag = 1, 2, 3
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    res = b.var_bool(False)
    ld, be = b.var_null('ent.Faction'), b.var_null('ent.Entity')
    lo, cpm, npc = b.var_bool(False), b.var_bool(False), b.var_bool(False)
    _emit_capmode(fb, b, cx, helpers, fac, st, t, ctrl, free, ld, be, lo, cpm, npc, 'hit', 'miss')
    fb.label('hit')
    for k_, r_ in (('ld', ld), ('be', be), ('lo', lo), ('cpm', cpm), ('npc', npc)):
        b.put(bag, k_, r_)
    fb.op('Bool', dst=res, value=True)
    fb.label('miss')
    fb.op('Ret', ret=res)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_vstrike_fn(cx, helpers, new_ids=None):
    """Sibling HL fn for `_emit_vstrike`: `(mil, st, t, bag) -> bool` (True = strike village picked into `bag`)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('logic.state.State'), cx.t('f64'), cx.t('dynobj')], cx.t('bool'))
    b = B(fb)
    st, t, bag = 1, 2, 3
    fac = b.field(b.field(0, 'controller'), 'owner')
    res = b.var_bool(False)
    ld, be = b.var_null('ent.Faction'), b.var_null('ent.Entity')
    lo, cpm, npc, vsm = b.var_bool(False), b.var_bool(False), b.var_bool(False), b.var_bool(False)
    _emit_vstrike(fb, b, cx, helpers, fac, st, t, ld, be, lo, cpm, npc, vsm, 'hit', 'miss')
    fb.label('hit')
    for k_, r_ in (('ld', ld), ('be', be), ('lo', lo), ('cpm', cpm), ('npc', npc), ('vsm', vsm)):
        b.put(bag, k_, r_)
    fb.op('Bool', dst=res, value=True)
    fb.label('miss')
    fb.op('Ret', ret=res)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_numbers_fn(cx, helpers, pw, free, new_ids=None):
    """Sibling HL fn for `_emit_numbers`: `(mil, st, t, ld, be, bcsg, bag) -> bool` (False = early exit `'end'`)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('logic.state.State'), cx.t('f64'), cx.t('ent.Faction'),
                 cx.t('ent.Entity'), cx.t('haxe.ds.ObjectMap'), cx.t('dynobj')], cx.t('bool'))
    b = B(fb)
    st, t, ld, be, bcsg, bag = 1, 2, 3, 4, 5, 6
    fac = b.field(b.field(0, 'controller'), 'owner')
    zero = b.const('f64', 0)
    res = b.var_bool(False)
    c = SimpleNamespace(fb=fb, b=b, cx=cx, helpers=helpers, pw=pw, free=free, new_ids=new_ids,
                        fac=fac, st=st, t=t, ld=ld, be=be, bcsg=bcsg, zero=zero)
    _emit_numbers(c)
    for k_ in ('dd', 'dg', 'gm', 'mc', 'mm_', 'mn', 'pm', 'pmo', 'po', 'pp'):
        b.put(bag, k_, getattr(c, k_))
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_phase_fn(cx, helpers, new_ids=None):
    """Sibling HL fn for `_emit_cfhold` + `_emit_phase`: `(mil, st, t, ld, be, stg, bag) -> void`."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('logic.state.State'), cx.t('f64'), cx.t('ent.Faction'),
                 cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('dynobj')], cx.t('void'))
    b = B(fb)
    st, t, ld, be, stg, bag = 1, 2, 3, 4, 5, 6
    fac = b.field(b.field(0, 'controller'), 'owner')
    zero = b.const('f64', 0)
    void = fb.reg(cx.t('void'))
    vals = {k_: _bag_get(fb, b, cx, bag, k_, 'f64') for k_ in ('dd', 'dg', 'mc', 'mm_', 'mn', 'pm', 'pmo', 'po', 'pp')}
    c = SimpleNamespace(fb=fb, b=b, cx=cx, helpers=helpers, new_ids=new_ids,
                        fac=fac, st=st, t=t, ld=ld, be=be, stg=stg, zero=zero, q=fb.reg(cx.t('f64')), **vals)
    _emit_cfhold(c)
    _emit_phase(c)
    fb.label('act')
    for k_ in ('cfh', 'ph', 'relo', 'relq', 'spo', 'spq', 'kpot', 'kkill', 'pot_bar', 'kill_bar', 'paired'):
        b.put(bag, k_, getattr(c, k_))
    fb.op('Ret', ret=void)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_member_fn(cx, helpers, new_ids=None):
    """Sibling HL fn for `_emit_member`: `(mil, st, t, ld, be, lo, bag) -> bool` (False = `'end'`)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('logic.state.State'), cx.t('f64'), cx.t('ent.Faction'),
                 cx.t('ent.Entity'), cx.t('bool'), cx.t('dynobj')], cx.t('bool'))
    b = B(fb)
    st, t, ld, be, lo, bag = 1, 2, 3, 4, 5, 6
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    zero = b.const('f64', 0)
    res = b.var_bool(False)
    step, raw_label = _attach_trace(fb, b)
    vals = {k_: _bag_get(fb, b, cx, bag, k_, 'f64') for k_ in ('dd', 'dg', 'kkill', 'kpot', 'mm_', 'mn', 'pm', 'pp', 'pot_bar', 'kill_bar')}
    vals['paired'] = _bag_get(fb, b, cx, bag, 'paired', 'bool')
    ph = _bag_get(fb, b, cx, bag, 'ph', 'i32')
    c = SimpleNamespace(fb=fb, b=b, cx=cx, helpers=helpers, new_ids=new_ids,
                        fac=fac, st=st, t=t, ld=ld, be=be, ctrl=ctrl, lo=lo, ph=ph, zero=zero, **vals)
    _emit_member(c)
    for k_ in ('orders', 'my', 'mlen'):
        b.put(bag, k_, getattr(c, k_))
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.label = raw_label
    _flush_trace(fb, b, bag, step)
    fb.op('Ret', ret=res)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_muster_fn(cx, helpers, pw, free, new_ids=None):
    """Sibling HL fn for `_emit_muster`: `(mil, st, t, ld, be, stg, bag) -> i32` (0=done, 1=vs_l2 rerun)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('logic.state.State'), cx.t('f64'), cx.t('ent.Faction'),
                 cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('dynobj')], cx.t('i32'))
    b = B(fb)
    st, t, ld, be, stg, bag = 1, 2, 3, 4, 5, 6
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    zero = b.const('f64', 0)
    void = fb.reg(cx.t('void'))
    res = b.var_i32(0)
    step, raw_label = _attach_trace(fb, b)
    orders = _bag_get(fb, b, cx, bag, 'orders', 'hl.types.ArrayObj')
    my = _bag_get(fb, b, cx, bag, 'my', 'hl.types.ArrayObj')
    mlen = _bag_get(fb, b, cx, bag, 'mlen', 'i32')
    ph = _bag_get(fb, b, cx, bag, 'ph', 'i32')
    lo, cpm, vsm, vs2, cfh, relo, spo = (_bag_get(fb, b, cx, bag, k_, 'bool')
                                         for k_ in ('lo', 'cpm', 'vsm', 'vs2', 'cfh', 'relo', 'spo'))
    dd, dg, mm_, pm, pmo, relq, spq, kill_bar = (_bag_get(fb, b, cx, bag, k_, 'f64')
                                                 for k_ in ('dd', 'dg', 'mm_', 'pm', 'pmo', 'relq', 'spq', 'kill_bar'))
    bcmc = _global_map(fb, b, cx, bks.CLAIMED)
    j, ok, n = fb.reg(cx.t('i32')), fb.reg(cx.t('bool')), b.var_i32(0)
    ffcap, ffneed, ffsp = b.var_f64(0.0), b.var_f64(0.0), b.var_f64(0.0)
    att = b.var_bool(False)
    fb.op('JTrue', cond=cfh, offset='att_d')
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset='att_d')
    fb.op('Bool', dst=att, value=True)
    fb.label('att_d')
    c = SimpleNamespace(fb=fb, b=b, cx=cx, helpers=helpers, pw=pw, free=free, new_ids=new_ids, void=void,
                        fac=fac, st=st, t=t, ld=ld, be=be, stg=stg, ctrl=ctrl, zero=zero,
                        orders=orders, my=my, mlen=mlen, ph=ph, lo=lo, cpm=cpm, vsm=vsm, vs2=vs2, cfh=cfh,
                        relo=relo, relq=relq, spo=spo, spq=spq, dd=dd, dg=dg, mm_=mm_, pm=pm, pmo=pmo, kill_bar=kill_bar,
                        bcmc=bcmc, j=j, ok=ok, n=n, ffcap=ffcap, ffneed=ffneed, ffsp=ffsp, att=att)
    c._ours_claimed, c._route_move = _make_member_helpers(c)
    _emit_muster(c)
    fb.label('vsx_s')
    fb.op('Mov', dst=res, src=b.const('i32', 1))
    fb.label('end')
    fb.label = raw_label
    _flush_trace(fb, b, bag, step)
    fb.op('Ret', ret=res)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_go_fn(cx, helpers, pw, free, new_ids=None):
    """Sibling HL fn for `_emit_go`: `(mil, st, t, ld, be, stg, bag) -> i32` (0=end, 1=muster, 2=raze)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('logic.state.State'), cx.t('f64'), cx.t('ent.Faction'),
                 cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('dynobj')], cx.t('i32'))
    b = B(fb)
    st, t, ld, be, stg, bag = 1, 2, 3, 4, 5, 6
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    zero = b.const('f64', 0)
    void = fb.reg(cx.t('void'))
    res = b.var_i32(0)
    step, raw_label = _attach_trace(fb, b)
    orders = _bag_get(fb, b, cx, bag, 'orders', 'hl.types.ArrayObj')
    my = _bag_get(fb, b, cx, bag, 'my', 'hl.types.ArrayObj')
    mlen = _bag_get(fb, b, cx, bag, 'mlen', 'i32')
    vsm = _bag_get(fb, b, cx, bag, 'vsm', 'bool')
    dd, dg, gm, mm_, mn = (_bag_get(fb, b, cx, bag, k_, 'f64') for k_ in ('dd', 'dg', 'gm', 'mm_', 'mn'))
    bcgo = _global_map(fb, b, cx, bks.GO)
    bcmc = _global_map(fb, b, cx, bks.CLAIMED)
    j, ok, n, q = fb.reg(cx.t('i32')), fb.reg(cx.t('bool')), b.var_i32(0), fb.reg(cx.t('f64'))
    c = SimpleNamespace(fb=fb, b=b, cx=cx, helpers=helpers, pw=pw, free=free, new_ids=new_ids, void=void,
                        fac=fac, st=st, t=t, ld=ld, be=be, stg=stg, ctrl=ctrl, zero=zero,
                        orders=orders, my=my, mlen=mlen, vsm=vsm, dd=dd, dg=dg, gm=gm, mm_=mm_, mn=mn, q=q,
                        bcgo=bcgo, bcmc=bcmc, j=j, ok=ok, n=n)
    c._ours_claimed, c._route_move = _make_member_helpers(c)
    _emit_go(c)
    fb.label('go_dr')
    for k_ in ('apok', 'apx', 'apy', 'apz', 'garr', 'gt', 'gprs', 'gsup', 'ghold'):
        b.put(bag, k_, getattr(c, k_))
    fb.op('Mov', dst=res, src=b.const('i32', 2))
    fb.op('JAlways', offset='end')
    fb.label('mu_start')
    fb.op('Mov', dst=res, src=b.const('i32', 1))
    fb.label('end')
    fb.label = raw_label
    _flush_trace(fb, b, bag, step)
    fb.op('Ret', ret=res)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _emit_raze_fn(cx, helpers, pw, new_ids=None):
    """Sibling HL fn for `_emit_raze`: `(mil, st, t, ld, be, stg, bag) -> void`."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('logic.state.State'), cx.t('f64'), cx.t('ent.Faction'),
                 cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('dynobj')], cx.t('void'))
    b = B(fb)
    st, t, ld, be, stg, bag = 1, 2, 3, 4, 5, 6
    fac = b.field(b.field(0, 'controller'), 'owner')
    zero = b.const('f64', 0)
    void = fb.reg(cx.t('void'))
    step, raw_label = _attach_trace(fb, b)
    apok = _bag_get(fb, b, cx, bag, 'apok', 'bool')
    apx, apy, gt, gprs, gsup, ghold, dd, mm_ = (_bag_get(fb, b, cx, bag, k_, 'f64')
                                                for k_ in ('apx', 'apy', 'gt', 'gprs', 'gsup', 'ghold', 'dd', 'mm_'))
    apz = _bag_get(fb, b, cx, bag, 'apz', 'ent.Zone')
    garr = _bag_get(fb, b, cx, bag, 'garr', 'hl.types.ArrayObj')
    orders = _bag_get(fb, b, cx, bag, 'orders', 'hl.types.ArrayObj')
    bcl = _global_map(fb, b, cx, bks.LAUNCH)
    bcmc = _global_map(fb, b, cx, bks.CLAIMED)
    n = b.var_i32(0)
    c = SimpleNamespace(fb=fb, b=b, cx=cx, helpers=helpers, pw=pw, new_ids=new_ids,
                        fac=fac, st=st, t=t, ld=ld, be=be, stg=stg, zero=zero,
                        apok=apok, apx=apx, apy=apy, apz=apz, bcl=bcl, bcmc=bcmc, garr=garr,
                        gt=gt, gprs=gprs, gsup=gsup, ghold=ghold, dd=dd, mm_=mm_, n=n, orders=orders)
    _, c._route_move = _make_member_helpers(c)
    _emit_raze(c)
    fb.label('end')
    fb.label = raw_label
    _flush_trace(fb, b, bag, step)
    fb.op('Ret', ret=void)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def build_bk_campaign(cx, helpers, pw, free, new_ids=None):
    """aimod_bkcamp(mil, dt): the base-kill campaign (stage 3). Thin orchestrator dispatching sibling HL section
    functions (capmode, vstrike, numbers, phase+cfhold, member, muster, go, raze) via a per-pass `dynobj` bag."""
    if 'ndland' not in helpers:  # behave.py builds it first for strat `_launch_ready`: one emitted function
        helpers['ndland'] = build_ndland(cx)  # the arrival projection's land (shared `_arrive_gate`; its zone test is the staging pick's)
    capmode_fn = _emit_capmode_fn(cx, helpers, free, new_ids)
    vstrike_fn = _emit_vstrike_fn(cx, helpers, new_ids)
    numbers_fn = _emit_numbers_fn(cx, helpers, pw, free, new_ids)
    phase_fn = _emit_phase_fn(cx, helpers, new_ids)
    member_fn = _emit_member_fn(cx, helpers, new_ids)
    muster_fn = _emit_muster_fn(cx, helpers, pw, free, new_ids)
    go_fn = _emit_go_fn(cx, helpers, pw, free, new_ids)
    raze_fn = _emit_raze_fn(cx, helpers, pw, new_ids)
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    # per-pass trace (`bcpass`, every BC_PASS_T s per faction): the last BC_TRACE label this pass went through
    bag = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=bag)
    b.put(bag, 'step', b.const('i32', 0))
    tfac = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=tfac)
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _tick(fb, b, cx, t, BC_T, 'end')
    fb.op('Mov', dst=tfac, src=fac)  # a real pass: traced
    release_raided_foothold(fb, b, cx, helpers, fac)
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset='end')
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    lo, cpm, npc, vsm, vs2 = (b.var_bool(False) for _ in range(5))
    ld, be = b.var_null('ent.Faction'), b.var_null('ent.Entity')
    ok_s = fb.reg(cx.t('bool'))
    fb.op('JSGte', a=li, b=b.const('i32', 1), offset='lv_pl')
    fb.op('Call4', dst=ok_s, fun=capmode_fn, arg0=0, arg1=st, arg2=t, arg3=bag)
    fb.op('JFalse', cond=ok_s, offset='end')
    fb.op('Mov', dst=ld, src=_bag_get(fb, b, cx, bag, 'ld', 'ent.Faction'))
    fb.op('Mov', dst=be, src=_bag_get(fb, b, cx, bag, 'be', 'ent.Entity'))
    fb.op('Mov', dst=lo, src=_bag_get(fb, b, cx, bag, 'lo', 'bool'))
    fb.op('Mov', dst=cpm, src=_bag_get(fb, b, cx, bag, 'cpm', 'bool'))
    fb.op('Mov', dst=npc, src=_bag_get(fb, b, cx, bag, 'npc', 'bool'))
    fb.op('JAlways', offset='be_d')
    fb.label('lv_pl')
    fb.op('JNotEq', a=li, b=b.const('i32', 1), offset='lv_vs')
    fb.label('vs_run')
    fb.op('Call4', dst=ok_s, fun=vstrike_fn, arg0=0, arg1=st, arg2=t, arg3=bag)
    fb.op('JFalse', cond=ok_s, offset='lv_vs')
    fb.op('Mov', dst=ld, src=_bag_get(fb, b, cx, bag, 'ld', 'ent.Faction'))
    fb.op('Mov', dst=be, src=_bag_get(fb, b, cx, bag, 'be', 'ent.Entity'))
    fb.op('Mov', dst=lo, src=_bag_get(fb, b, cx, bag, 'lo', 'bool'))
    fb.op('Mov', dst=cpm, src=_bag_get(fb, b, cx, bag, 'cpm', 'bool'))
    fb.op('Mov', dst=npc, src=_bag_get(fb, b, cx, bag, 'npc', 'bool'))
    fb.op('Mov', dst=vsm, src=_bag_get(fb, b, cx, bag, 'vsm', 'bool'))
    fb.op('JAlways', offset='be_d')
    fb.label('lv_vs')
    fb.op('JTrue', cond=vs2, offset='end')
    fb.op('JSGte', a=li, b=b.const('i32', 2), offset='lv_ok')
    fb.op('Bool', dst=lo, value=True)
    fb.label('lv_ok')
    ldn = _bk_target(fb, b, cx, fac, 'end')
    fb.op('Mov', dst=ld, src=ldn)
    fb.op('Bool', dst=npc, value=False)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, ld), offset='nw_ok')
    fb.op('Bool', dst=npc, value=True)
    fb.label('nw_ok')
    fb.op('JTrue', cond=npc, offset='be_np')
    be_w = bks.camp_base(fb, b, cx, fac, ld, 'end', bind=True)
    fb.op('Mov', dst=be, src=be_w)
    fb.op('JAlways', offset='be_d')
    fb.label('be_np')
    be_n = bks.camp_base(fb, b, cx, fac, ld, 'end')
    fb.op('Mov', dst=be, src=be_n)
    fb.label('be_d')
    zero = b.const('f64', 0)
    stg = b.var_null('ent.Entity')
    sbd, sd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sbd, src=b.const('f64', BC_STAGE_MAX))
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset='sgd')
    si = b.var_i32(0)
    ick = fb.dyn(fb.string('InfiltrationCell'))
    b.loop_head('sg')
    fb.op('JSGte', a=si, b=b.field(ss, 'length'), offset='sgd')
    st2 = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, si), 'ent.Structure')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=st2, offset='sg')
    s2 = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=s2, src=st2)
    sz = b.call('ent.Entity.get_zone', s2)
    fb.op('JNull', reg=sz, offset='sg')
    fb.op('JEq', a=b.field(sz, 'owner'), b=ld, offset='sg')
    s2k = b.field(st2, 'kind')
    fb.op('JNull', reg=s2k, offset='sg_nk')
    fb.op('JEq', a=b.call('String.__compare', s2k, ick), b=b.const('i32', 0), offset='sg')
    fb.label('sg_nk')
    _nodrain_zone(fb, b, cx, fac, sz, 'sg')
    fb.op('Mov', dst=sd, src=b.call('ent.Entity.getDistTo', s2, be))
    fb.op('JSLt', a=sd, b=b.const('f64', BC_STAGE_MIN), offset='sg')
    fb.op('JSGte', a=sd, b=sbd, offset='sg')
    fb.op('Mov', dst=sbd, src=sd)
    fb.op('Mov', dst=stg, src=s2)
    fb.op('JAlways', offset='sg')
    fb.label('sgd')
    bcsg = _global_map(fb, b, cx, bks.STAGING)
    fb.op('JTrue', cond=vs2, offset='sg_ok')
    fb.op('JNull', reg=stg, offset='sg_rm')
    b.call('haxe.ds.ObjectMap.set', bcsg, fb.dyn(fac), fb.dyn(stg))
    fb.op('JAlways', offset='sg_ok')
    fb.label('sg_rm')
    b.call('haxe.ds.ObjectMap.remove', bcsg, fb.dyn(fac))
    fb.label('sg_ok')
    fb.op('JFalse', cond=npc, offset='np_war')
    fb.op('JTrue', cond=lo, offset='end')
    _emit_npstage_call(fb, cx, helpers, fac, be, stg, t, ctrl, free, new_ids, void=void)
    fb.op('JAlways', offset='end')
    fb.label('np_war')
    fb.op('JTrue', cond=lo, offset='lo_in')
    fb.op('CallN', dst=ok_s, fun=numbers_fn, args=[0, st, t, ld, be, bcsg, bag])
    fb.op('JFalse', cond=ok_s, offset='end')
    fb.op('CallN', dst=void, fun=phase_fn, args=[0, st, t, ld, be, stg, bag])
    fb.op('JAlways', offset='lo_j')
    fb.label('lo_in')
    b.put(bag, 'ph', b.const('i32', 0))
    bf = b.var_bool(False)
    for k_ in ('cfh', 'relo', 'spo', 'paired'):
        b.put(bag, k_, bf)
    for k_ in ('dd', 'dg', 'gm', 'mc', 'mm_', 'mn', 'pm', 'pmo', 'po', 'pp', 'relq', 'spq', 'kpot', 'kkill', 'pot_bar', 'kill_bar'):
        b.put(bag, k_, zero)
    fb.label('lo_j')
    for k_, r_ in (('lo', lo), ('cpm', cpm), ('vsm', vsm), ('vs2', vs2)):
        b.put(bag, k_, r_)
    fb.op('CallN', dst=ok_s, fun=member_fn, args=[0, st, t, ld, be, lo, bag])
    fb.op('JFalse', cond=ok_s, offset='end')
    cfh = _bag_get(fb, b, cx, bag, 'cfh', 'bool')
    ph = _bag_get(fb, b, cx, bag, 'ph', 'i32')
    mret = fb.reg(cx.t('i32'))
    fb.op('JTrue', cond=cfh, offset='run_muster')
    fb.op('JNotEq', a=ph, b=b.const('i32', 2), offset='run_muster')
    fb.op('CallN', dst=mret, fun=go_fn, args=[0, st, t, ld, be, stg, bag])
    fb.op('JEq', a=mret, b=b.const('i32', 1), offset='run_muster')
    fb.op('JNotEq', a=mret, b=b.const('i32', 2), offset='end')
    fb.op('CallN', dst=void, fun=raze_fn, args=[0, st, t, ld, be, stg, bag])
    fb.op('JAlways', offset='end')
    fb.label('run_muster')
    fb.op('CallN', dst=mret, fun=muster_fn, args=[0, st, t, ld, be, stg, bag])
    fb.op('JNotEq', a=mret, b=b.const('i32', 1), offset='end')
    fb.op('Bool', dst=vs2, value=True)
    fb.op('JAlways', offset='vs_run')
    fb.label('end')
    fb.end_try(guard)
    gtr = fb.try_()
    fb.op('JNull', reg=tfac, offset='tr_d')
    _throttle(fb, b, cx, 'bcpass', tfac, BC_PASS_T, 'tr_d')
    step = _bag_get(fb, b, cx, bag, 'step', 'i32')
    stn = fb.reg(cx.t('String'))
    fb.op('Mov', dst=stn, src=fb.string('pass'))
    for k_, name_ in enumerate(BC_TRACE):
        u_ = f'tr{k_}'
        fb.op('JNotEq', a=step, b=b.const('i32', k_ + 1), offset=u_)
        fb.op('Mov', dst=stn, src=fb.string(name_))
        fb.label(u_)
    _log_ev(fb, b, cx, helpers, 'bcpass', [('f', fb.get(tfac, 'kind')), ('last', stn)])
    fb.label('tr_d')
    fb.end_try(gtr)
    fb.op('Ret', ret=void)
    return fb.build()
