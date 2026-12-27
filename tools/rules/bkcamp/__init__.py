"""Base-kill campaign (stage 3; docs/AI-POLICY.md): `build_bk_campaign` emits one
bytecode function per pass from its prologue entries (capmode, vstrike) and section emitters (one module each, in pass
order): numbers, cfhold, phase, member, muster, go, raze (sharing context via `rules.common._take`/`_give`). Campaign
state: rules/bkstate.py; shared thresholds: rules/thresholds.py; the base-kill plan (threat picture, leader, levels):
rules/bkill.py."""
from types import SimpleNamespace

from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target, _rallying
from rules import bkstate as bks
from rules.commands import _move_to, _moving_to_point
from rules.micro import skip_withdrawing, skip_focus
from rules.warready import WR_CODE_UNITS, emit_war_ready_eta
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.bkcamp.numbers import _emit_numbers
from rules.bkcamp.cfhold import _emit_cfhold
from rules.bkcamp.capmode import _emit_capmode
from rules.bkcamp.vstrike import _emit_vstrike
from rules.bkcamp.phase import _emit_phase
from rules.bkcamp.member import _emit_member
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
    k2 = fb.reg(cx.t('i32'))
    x2 = _army_loop(fb, b, my, mlen, k2, u + 'rl', u + 'ev')
    bks.march_release(fb, b, cx, helpers, x2, 'release', 'peace')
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
        add = cx.fn('logic.ai.AIOrders.addOrder')
        at = [x_.value for x_ in cx.code.types[add.type.value].definition.args]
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
        fb.op('JAlways', offset=u + 'mv')
        fb.label(u + 'pat')
        fb.op('Bool', dst=mns, value=False)
        _slot_test(fb, b, cx, b.field(x, 'posx'), b.field(x, 'posy'), stg, mns, b.field(ctrl, 'aiOrders'))
        fb.op('JTrue', cond=mns, offset=u + 'mv')
        parr = _new_array(fb, b, cx)
        b.call('hl.types.ArrayObj.push', parr, fb.dyn(x))
        pk = fb.reg(cx.t('logic.ai.AIOrderType'))
        fb.op('MakeEnum', dst=pk, construct=PATROL, args=[stg])
        pnul = []
        for n_ in (6, 7, 8, 9, 10):
            r_ = fb.reg(at[n_])
            fb.op('Null', dst=r_)
            pnul.append(r_)
        pres = fb.reg(cx.t('logic.ai.AIOrder'))
        fb.op('CallN', dst=pres, fun=helpers.get('addOrder', add.findex.value),
              args=[b.field(ctrl, 'aiOrders'), pk, b.const('i32', 0), parr, stg, fb.string('Move')] + pnul)
        fb.op('JAlways', offset=u + 'l')
        fb.label(u + 'mv')
        _move_to(fb, b, cx, x, b.field(stg, 'posx'), b.field(stg, 'posy'), fac)
    else:
        _throttle(fb, b, cx, 'bcnm', x, BC_MOVE_T, u + 'l')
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


def build_bk_campaign(cx, helpers, pw, free, new_ids=None):
    """aimod_bkcamp(mil, dt): the base-kill campaign (stage 3, first slice). Every BC_T s per
    faction at level 2 (assault) against its target L (its own victory decision) with the base B it is bound to (map `bcb`):
    (A level-1 (disrupt) member runs only the attrition capture of the muster part: `lo`, aimed at the coalition's one village strike target of the
    leader, vstrike.py `vsm`, else at the base's foothold chain. A level-2 member in phase 0 with no chain village re-enters the pass once as that
    village striker: `vs2`, vstrike.py `vs_l2`.)
    - the numbers (every member computes the same ones, so all reach the same phase without messaging): D = the
      battle forecast's their side at B (BC_FC_T: its guns, L's armies that can be there; common._fc_theirs; shared:
      the trimmed mean of the members' fresh readings), P = the power of every member's armies (members: level >= 2 against
      the same L, bound to the same B, at war with L, not with us), M = the part within BC_MUSTER_R of B or no farther from B than the member's
      staging structure (map `bcsg`, posted by each member) + BC_STAGE_AT + 50;
    - the phase, one per base (maps `bcp` phase, `bcpt` since, `bccs` since when the change's condition holds,
      `bcgo` go time): 0 attrition (level-1 tools bleed L: presses, joint attacks) -> 1 muster at P >= BC_POT x D;
      1 -> 2 go at max(Pm, M) >= BC_KILL x Da with M >= BC_GO_NEAR x Da (the go time is recorded); urgent (the leader's ETA <= BC_URG_ETA days) or late (its hegemony >= BC_LATE_H): BC_POT_URG,
      BC_KILL_URG instead; after BC_MUSTER_MAX s of muster: go at M >= BC_EVEN x D;
      1 -> 0 when max(Pm, M) < the go bar (BC_KILL x Da; the entry bar when lower: urgent) after BC_COMMIT: the muster holds its armies only while the go can still come from them;
      the entry / go / exit bars scale by sqrt(base life ratio) (a struck base needs fewer armies); 2 -> 2 re-arm (spent strike, lost wave with kit / urgency) only at the go's own force test, else 2 -> 1 (`p_rearm`);
      2 -> 3 regroup when the strike's trade reads bad (_emit_trade) or after BC_GO_MAX s (one try); 3 -> 1 after BC_REGROUP s. A change needs its condition for BC_HOLD s;
    - this member's part (no movement code of its own, 7c): muster / regroup: each free army (aimod_free) farther than
      BC_STAGE_AT from our staging structure (ours on a no-drain zone, nearest B, BC_STAGE_MIN..BC_STAGE_MAX from it) gets a Patrol order
      there, at most every BC_MOVE_T s; every free army is claimed P_RALLY each pass (on its way or there); go: no
      orders. Every member's stack (its free armies, claimed P_RALLY, formed on its own ground at its staging) leaves
      at its departure time, the go's planned arrival less its own walk (map `bcget` / `bcgdu`, log act approach: `walk`,
      `left`, `wait`), so the members' stacks reach the ring point (BC_KS_RING from B) together, and keeps marching to it:
      no rendezvous, no wait on enemy land. A member whose armies cannot walk to B at all extends its ground (foothold /
      stepping-stone Annex, act gofoot) and joins late. The ring commits the strike (map `bcsk`) when the stack is due and
      holds the floor with nothing arriving (`arrive`), earlier on the mass bars, else at the plateau / timeout; then raze B
      directly (bkcamp/raze.py: ArmySiege on B, then the occupation Raze; map `bcl`
      faction -> the time it direct-razed; tasks.py marks the siege: doctrine Siege mode).
    Logs `bcamp` act phase (from, to, D, M, P, hp) on a change; act muster (n sent, s staging) per 30 s; act strike /
    direct / raze. Fails safe: in a trap.
    Emitted as one function by the section emitters below the prologue, in order: _emit_numbers, _emit_cfhold, _emit_phase,
    _emit_member, _emit_muster, _emit_go, _emit_raze. They share the context `c` (this function's locals): each takes
    the names it reads from earlier sections (`_take`) and hands on the ones later sections read (`_give`)."""
    if 'ndland' not in helpers:  # behave.py builds it first for strat `_launch_ready`: one emitted function
        helpers['ndland'] = build_ndland(cx)  # the arrival projection's land (shared `_arrive_gate`; its zone test is the staging pick's)
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    # per-pass trace (`bcpass`, every BC_PASS_T s per faction): the last BC_TRACE label this pass went through, so an
    # early exit shows where it left (7 matches went by with every direct-raze pass ending at one check, invisible)
    step = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=step, src=b.const('i32', 0))
    tfac = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=tfac)
    _label = fb.label

    def _traced(name):
        _label(name)  # the Label op first (a backward jump must land on it), then the marker
        if name in BC_TRACE:
            fb.op('Mov', dst=step, src=b.const('i32', BC_TRACE.index(name) + 1))
    fb.label = _traced
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _tick(fb, b, cx, t, BC_T, 'end')
    fb.op('Mov', dst=tfac, src=fac)  # a real pass: traced
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset='end')
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    # the registers both entries set: the plan's (below) and capture mode's (capmode.py); `cpm` = capture mode (muster.py reads it)
    lo = fb.reg(cx.t('bool'))
    cpm = fb.reg(cx.t('bool'))
    npc = fb.reg(cx.t('bool'))
    vsm = fb.reg(cx.t('bool'))  # the coalition village strike (vstrike.py): `be` is the leader's village every member goes for
    vs2 = fb.reg(cx.t('bool'))  # the second run of a pass: a level-2 member in phase 0 with no chain village re-enters as a village striker (vstrike.py `vs_l2`)
    ld = fb.reg(cx.t('ent.Faction'))
    be = fb.reg(cx.t('ent.Entity'))
    fb.op('Bool', dst=vs2, value=False)
    fb.op('Bool', dst=lo, value=False)
    fb.op('Bool', dst=cpm, value=False)
    fb.op('Bool', dst=npc, value=False)
    fb.op('Bool', dst=vsm, value=False)
    fb.op('Null', dst=ld)
    fb.op('Null', dst=be)
    # level 0 (lead / accelerate / deny / none: no plan): capture mode, the attrition capture toward an at-war faction's village when
    # the free stack idles (rules/bkcamp/capmode.py); it sets ld / be / lo / cpm / npc and jumps to `be_d`, or ends the pass
    fb.op('JSGte', a=li, b=b.const('i32', 1), offset='lv_pl')
    _emit_capmode(fb, b, cx, helpers, fac, st, t, ctrl, free, ld, be, lo, cpm, npc, 'be_d', 'end')
    fb.label('lv_pl')
    # level 1 (disrupt: the kill is rejected, no base strike runs): the coalition takes the leader's best village together (rules/bkcamp/vstrike.py);
    # it sets ld / be / lo / cpm / npc / vsm and jumps to `be_d`, or falls through to the plan's own attrition capture below
    fb.op('JNotEq', a=li, b=b.const('i32', 1), offset='lv_vs')
    _emit_vstrike(fb, b, cx, helpers, fac, st, t, ld, be, lo, cpm, npc, vsm, 'be_d', 'lv_vs')
    fb.label('lv_vs')
    fb.op('JTrue', cond=vs2, offset='end')  # the second run found no strike village: the first run (the base's) already ran the pass
    # a level-1 (disrupt) member runs the attrition part only (its own foothold / step capture, muster.py): the plan fell from
    # intervene to disrupt and 12 armies plus 382 Authority sat idle g3130-4076 (killplan 070433, Harkonnen: no capture path at level 1)
    fb.op('JSGte', a=li, b=b.const('i32', 2), offset='lv_ok')
    fb.op('Bool', dst=lo, value=True)
    fb.label('lv_ok')
    ldn = _bk_target(fb, b, cx, fac, 'end')  # this faction's own target (its victory decision), never a State-wide leader
    fb.op('Mov', dst=ld, src=ldn)
    # Plan membership can precede a successful declaration. Never take armies for a peaceful target.
    # A member out of war with the target (a forced peace and its grace period: Diplomatic Congress winner, PeaceGracePeriod)
    # is no member of the numbers (bkcamp/numbers.py leaves its armies out of P / M, no pass of it reaches the ring, its `bcgp` post
    # goes stale in 2 x BC_T s); `_emit_npstage` releases its armies while the peace lasts longer than BC_NP_BACK and keeps / recalls them
    # at the staging structure for the moment the war returns (pairs.py re-declares when the grace ends; killplan 134810: Harkonnen's pass ended at `nowar`, its
    # claims lapsed, its armies went to vanilla's picks and walked in one to three at a time 300 s later)
    fb.op('Bool', dst=npc, value=False)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, ld), offset='nw_ok')
    fb.op('Bool', dst=npc, value=True)
    fb.label('nw_ok')
    # the exact base this campaign is about (map `bcb`, kept while it is one of ld's active main bases; a Corrino base that
    # fell moves the campaign to the next one under a new generation `cg`), bound before any member reads it; a member at peace
    # only reads it (no binding, no generation: it is no campaign member while the peace lasts)
    fb.op('JTrue', cond=npc, offset='be_np')
    be_w = bks.camp_base(fb, b, cx, fac, ld, 'end', bind=True)
    fb.op('Mov', dst=be, src=be_w)
    fb.op('JAlways', offset='be_d')
    fb.label('be_np')
    be_n = bks.camp_base(fb, b, cx, fac, ld, 'end')
    fb.op('Mov', dst=be, src=be_n)
    fb.label('be_d')
    zero = b.const('f64', 0)
    # our staging structure (ours, nearest the base, BC_STAGE_MIN..BC_STAGE_MAX from it), posted for every member's
    # muster count (map `bcsg` faction -> structure: armies at a member's staging point are mustered)
    stg = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=stg)
    sbd, sd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sbd, src=b.const('f64', BC_STAGE_MAX))
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset='sgd')
    si = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=si, src=b.const('i32', 0))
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
    # never stage in the target's territory or on an InfiltrationCell (with ImperialCommand, _nodrain_zone is true in
    # a Peace target's zone, so staging onto an InfiltrationCell there locks UnitsInEnemyTerritory and blocks declareWar)
    fb.op('JEq', a=b.field(sz, 'owner'), b=ld, offset='sg')
    s2k = b.field(st2, 'kind')
    fb.op('JNull', reg=s2k, offset='sg_nk')
    fb.op('JEq', a=b.call('String.__compare', s2k, ick), b=b.const('i32', 0), offset='sg')
    fb.label('sg_nk')
    _nodrain_zone(fb, b, cx, fac, sz, 'sg')  # our land or a zone the game gives us no drain on (a team ally's)
    fb.op('Mov', dst=sd, src=b.call('ent.Entity.getDistTo', s2, be))
    fb.op('JSLt', a=sd, b=b.const('f64', BC_STAGE_MIN), offset='sg')
    fb.op('JSGte', a=sd, b=sbd, offset='sg')
    fb.op('Mov', dst=sbd, src=sd)
    fb.op('Mov', dst=stg, src=s2)
    fb.op('JAlways', offset='sg')
    fb.label('sgd')
    bcsg = _global_map(fb, b, cx, bks.STAGING)
    fb.op('JTrue', cond=vs2, offset='sg_ok')  # the second run's staging is the village's: the base's post (the first run) stands
    fb.op('JNull', reg=stg, offset='sg_rm')
    b.call('haxe.ds.ObjectMap.set', bcsg, fb.dyn(fac), fb.dyn(stg))
    fb.op('JAlways', offset='sg_ok')
    fb.label('sg_rm')
    b.call('haxe.ds.ObjectMap.remove', bcsg, fb.dyn(fac))
    fb.label('sg_ok')
    fb.op('JFalse', cond=npc, offset='np_war')
    fb.op('JTrue', cond=lo, offset='end')  # a disrupt member at peace has no staging to keep
    npstage = _emit_npstage_call(fb, cx, helpers, fac, be, stg, t, ctrl, free, new_ids, void=void)
    fb.op('JAlways', offset='end')
    fb.label('np_war')
    c = SimpleNamespace(**locals())  # the context the per-section emitters share (their locals)
    fb.op('JTrue', cond=lo, offset='lo_in')
    _emit_numbers(c)
    _emit_cfhold(c)
    _emit_phase(c)
    fb.op('JAlways', offset='lo_j')
    # level 1: no numbers, no phase (the shared per-base state is the members' own): attrition, so the member part runs only the
    # capture (it reads these)
    fb.label('lo_in')
    fb.op('Mov', dst=c.ph, src=b.const('i32', 0))
    fb.op('Bool', dst=c.cfh, value=False)
    fb.op('Bool', dst=c.relo, value=False)
    fb.op('Mov', dst=c.relq, src=zero)
    fb.op('Bool', dst=c.spo, value=False)
    fb.op('Mov', dst=c.spq, src=zero)
    # every other register the skipped sections hand on (_give), so no later read is unassigned on this path
    for r in (c.dd, c.dg, c.gm, c.mm_, c.mn, c.pm, c.pmo, c.pp, c.q, c.kpot, c.kkill):
        fb.op('Mov', dst=r, src=zero)
    fb.op('Mov', dst=c.dk, src=b.const('i32', 0))
    fb.op('Mov', dst=c.sarr, src=b.field(st, 'armies'))
    fb.op('Mov', dst=c.bcgo, src=_global_map(fb, b, cx, bks.GO))
    fb.label('lo_j')
    _emit_member(c)
    _emit_muster(c)
    _emit_go(c)
    _emit_raze(c)
    fb.label('end')
    fb.end_try(guard)
    fb.label = _label
    gtr = fb.try_()
    fb.op('JNull', reg=tfac, offset='tr_d')
    _throttle(fb, b, cx, 'bcpass', tfac, BC_PASS_T, 'tr_d')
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
