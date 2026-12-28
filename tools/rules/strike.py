"""En-route strike (AI-POLICY §4 re-decide on contact): our siege armies on the march fight an at-war army that comes
within their reach, like a turret, when the local balance is at least even; then they march on.

The failure: Smugglers' Liberate of Pel-ur (8 armies, ~357k, Engage 45:40-47:29) walked past two Harkonnen units
(Discovery_Marauder 40k + Discovery_Sniper 23k) at 10-125 for 20 s and nobody fired: vanilla micro only acts on
existing warzones and an army walking under a Move never starts one; hunts take free armies only (taking one army
from an order before Action cancels the whole order).

Tick (every STRIKE_T s per faction), pass 1b: every order (Waiting .. Regroup), any type: an army that joined it since the last tick, or in Regroup isFighting, gets its stall clock set to now
(checkRegroupOrder cancels a stalled march; a fight is no jam). Pass 2: our Military orders on a structure in Regroup / Engage. An order army not
striking: the nearest visible army of a faction at war with us (neutral raiders / militia ignored: they may be on
their way to someone else) within STRIKE_R (turret range + a little) and no farther from the order's target than our army (+ STRIKE_R / 2: on
the way, not a chase) starts a strike when the order's armies within STRIKE_JOIN_R (2 x STRIKE_R: the ones that can reach it; user, per army) of it
>= STRIKE_RATIO x (aimod_threat(fac, it, LOCAL) + enemy cover there). Only armed targets (aimod_pw > 0, no
harvester: Harkonnen sent 14 of 15 Annex armies at a Fremen harvester with Fremen armies near it). Count only eligible
reinforcements and armies committed to this enemy. New joiners fill the gap to STRIKE_TO nearest first.
Each gets doAction("ArmyFight", EEntity(it)) without leaving the order (maps `strk`
army -> last refresh, `strt` -> target, `strs` -> start time, `strx` / `stry` -> start position, `strd` -> initial gap). Only accepted
attacks count. A refusal rests that army for STRIKE_REST_T and lets the next nearest army try.
Pass 1 re-judges every striking army of ours (map `stro` army -> its order), also one whose order ended: it ends
(log `strike` act end, why) when it left its order or the order ended / reached Action (`order`: no endless
chase; an occupier is spos's capture leash's), the target died, boarded transport or left the war (`done`),
STRIKE_MAX s passed while not fighting (`time`: a fight under way is vanilla micro's), the army is
past STRIKE_LEASH from its start or the target beyond STRIKE_JOIN_R (`ran`: both limits allow the initial
approach distance), or the balance there fell below STRIKE_END_K x STRIKE_RATIO (`weak`; start at STRIKE_RATIO:
hysteresis). Ending stops only the original attack (Move to its own position: idle, so vanilla
re-sends the march at once), except a `done` / `time` / `weak` end of an army still fighting: that fight stays
vanilla micro's (its fight retreat judges it) and the march resumes after it. A refused retry releases the strike
without a stop. Group focus runs first and takes over an assigned fighter or siege hold without a stop or retry.
A fight retreat, emergency move or worm flee blocks both retries and stops, even on `ran`. The
flee's Move to rock stands (Fremen 2677 was sent back onto the sand after 4 flees in 13 s and eaten). While a strike is fresh (aimod_striking: refreshed within 2 x STRIKE_T) vanilla's march calls
(the doAction of checkRegroupOrder / checkEngageOrder) and our gather / stage / desert-step / spos moves skip the
army; an
army knocked off its target meanwhile is sent at it again. Logs `strike` act start (a, e, M, H, d, n) and end."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _emerg_held, _bk_target
from rules.vgate import gate_site
from rules import bkstate as bks
from rules.commands import _move_to, _do_on, _if_rejected, _approaching_attack, _clear_attack_cache
from rules.deployunits import deploy_move_owned
from rules.micro import skip_focus, skip_withdrawing
from rules.worm import worm_free_log
from rules.leave import divert_log
from rules.focus import focus_pref


STRIKE_BC_T = 20  # s: an army the base-kill campaign claimed this recently marches with the campaign (pass 3)
STRIKE_CAMP_TO = 100  # pass 3 (the campaign's marchers): join until this x the target's side (in effect all of them) ...
STRIKE_CAMP_R = 300   # ... within this of the target (the column: BC_COH 150 deep, plus the walk in)
STRIKE_REST_T = 6  # s: an army whose strike ended isn't picked for another one this soon


def strike_fresh(fb, b, cx, army, ok, end):
    """Set bool `ok` and fall through when army's strike was refreshed within 2 x STRIKE_T (map `strk`); jump to `end`
    otherwise."""
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'strk'), fb.dyn(army))
    fb.op('JNull', reg=v, offset=end)
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=v)
    fb.op('Sub', dst=q, a=b.field(_state(fb, b, cx), 'time'), b=q)
    fb.op('JSGt', a=q, b=b.const('f64', 2 * STRIKE_T), offset=end)
    fb.op('Bool', dst=ok, value=True)


def build_striking(cx):
    """aimod_striking(a) -> bool: army a's strike was refreshed within 2 x STRIKE_T (map `strk`); also an army held by a
    deployment move or emergency owner (base-kill rotation, operation-zone exit)."""
    fb = FB(cx, [cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ok, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    deploy_move_owned(fb, b, cx, 0, b.field(_state(fb, b, cx), 'time'), 'deploy')
    strike_fresh(fb, b, cx, 0, ok, 'rot')
    fb.op('JAlways', offset='end')
    fb.label('deploy')
    fb.op('Bool', dst=ok, value=True)
    fb.op('JAlways', offset='end')
    fb.label('rot')
    _emerg_held(fb, b, cx, 0, ok, 'end')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=ok)
    return fb.build()


def strike_skip(cx, new_ids, striking, wormheld, helpers):
    """The doAction call of checkRegroupOrder and of checkEngageOrder (one each) -> wrapper: null (nothing done) for
    an assigned fighter, a withdrawing army or one waiting on rock after a worm flee (aimod_wormonly: a siege army keeps its order before
    Action, and vanilla's march would walk it straight back onto the sand while the worm is near); the original call
    otherwise. Safe in Regroup: its stall cancel (no path progress for AI_Army_StuckTime 5 s, more than
    AI_Army_StuckCancelDistance 20 left) only applies while `u.movementMode != null` (a unit trying to move); a held
    army stands idle. The `worm` flag per site stays for tuning.

    Regroup site (`rearm`): the march it (re)starts restarts the stall clock. Vanilla writes
    `lastSufficientPathMovementTime` only in MobileEntity.regUpdateMovement when the unit has moved, never when a
    march starts, so an army that stood or fought mid-step for more than StuckTime (a micro fight, a strike, a held
    army released) and is sent on again looks stalled to the next test and cancels the whole order (Liberate through
    enemy land: 14 of 115 Regroups jammed, Annex 15 of 1374, 213 logs; Atreides' 10-army Liberate of Alifras
    cancelled 0.12 s after Regroup began, its hero still chasing a Fremen sneak). The clock is set to now after the
    accepted call: a march that really makes no progress still cancels, StuckTime later."""
    da = cx.fn('ent.Entity.doAction')
    ft = cx.code.types[da.type.value].definition

    def wrapper(worm, rearm, site):
        fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=da.type.value)
        b = B(fb)
        res = fb.reg(ft.ret.value)
        st = fb.reg(cx.t('bool'))
        e = fb.reg(cx.t('ent.Entity'))
        fb.op('Bool', dst=st, value=False)  # an error in the check leaves it false: vanilla's doAction runs
        guard = fb.try_()
        fb.op('Mov', dst=e, src=0)
        fb.op('Call1', dst=st, fun=striking, arg0=e)
        if worm:
            fb.op('JTrue', cond=st, offset='held')
            fb.op('Call1', dst=st, fun=wormheld, arg0=e)
        fb.op('JTrue', cond=st, offset='held')
        army = b.as_a(e, 'ent.Army', 'held')
        now = b.field(_state(fb, b, cx), 'time')
        skip_withdrawing(fb, b, cx, army, now, 'owned')
        skip_focus(fb, b, cx, army, now, 'owned')
        fb.op('JAlways', offset='held')
        fb.label('owned')
        fb.op('Bool', dst=st, value=True)
        fb.label('held')
        fb.end_try(guard)
        fb.op('JFalse', cond=st, offset='go')
        fb.label('skip')
        fb.op('Null', dst=res)  # Null<Bool>: nothing done (both callers ignore the result)
        fb.op('Ret', ret=res)
        fb.label('go')
        if worm:  # a march let through within WORM_HOLD s of a worm flee: `wfree` src regroup / engage says which one
            g1 = fb.try_()
            worm_free_log(fb, b, cx, helpers, 0, site, 'wfreem')
            fb.end_try(g1)
        fb.op('Call4', dst=res, fun=da.findex.value, arg0=0, arg1=1, arg2=2, arg3=3)
        g2 = fb.try_()
        _if_rejected(fb, b, cx, res, 'rearm_end')
        _clear_attack_cache(fb, b, cx, 0)
        if rearm:
            mob = b.as_a(0, 'ent.MobileEntity', 'rearm_end')
            fb.op('SetField', obj=mob, field=cx.field(fb.regs[mob], 'lastSufficientPathMovementTime'),
                  src=b.field(_state(fb, b, cx), 'time'))
        fb.label('rearm_end')
        fb.end_try(g2)
        fb.op('Ret', ret=res)
        w = fb.build()
        new_ids.add(w)
        return w

    for name, worm, rearm, site in (('logic.ai.AIOrders.checkRegroupOrder', True, True, 'regroup'),
                                    ('logic.ai.AIOrders.checkEngageOrder', True, False, 'engage')):
        fn = cx.fn(name)
        sites = [op for op in fn.ops if op.op.startswith('Call') and op.df.get('fun') is not None
                 and op.df['fun'].value == da.findex.value]
        if len(sites) != 1:
            raise ValueError(f'strike: expected 1 doAction call in {name}, found {len(sites)}')
        gate_site(cx, sites[0], wrapper(worm, rearm, site), new_ids, 0, ('@owner',))  # rules/vgate.py
    return {'strike-skip': 1}


def build_strike(cx, helpers, pw, threat, cover, striking):
    """aimod_strike(mil, dt) (see module doc)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    t = b.field(state, 'time')
    _tick(fb, b, cx, t, STRIKE_T, 'end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    armies = b.field(state, 'armies')
    fb.op('JNull', reg=armies, offset='end')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')
    strk, strt, strs, stro = (_global_map(fb, b, cx, n) for n in ('strk', 'strt', 'strs', 'stro'))
    strx, stry = _global_map(fb, b, cx, 'strx'), _global_map(fb, b, cx, 'stry')
    strd = _global_map(fb, b, cx, 'strd')
    zi = b.const('i32', 0)
    zero = b.const('f64', 0)
    i, j, k, idx, n = (fb.reg(cx.t('i32')) for _ in range(5))
    d, dn, m, h, q, sx, sy = (fb.reg(cx.t('f64')) for _ in range(7))
    st, mv = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    e, ae, ee = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    units = fb.reg(cx.t('hl.types.ArrayObj'))
    un = fb.reg(cx.t('i32'))
    why = fb.reg(cx.t('String'))
    ne = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=ne)
    na = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=na)
    rd = fb.reg(cx.t('ent.Entity'))  # pass 1: the running strike's destination (its order's target, or the campaign's base)
    lv = fb.reg(cx.t('i32'))  # the aimod_leave verdict of the last test
    dvt = fb.reg(cx.t('ent.Entity'))  # the enemy of the strike being ended (read before its maps are cleared)
    t_false = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_false, value=False)
    local = b.const('f64', LOCAL)
    jr = b.const('f64', STRIKE_JOIN_R)
    # base-kill campaign marchers (rules/bkill.py, user 2026-10-24: armies can't walk and shoot; the march has no order,
    # so passing enemies were ignored): our armies the campaign claimed within STRIKE_BC_T (`bcmc`) form one group whose
    # target is the faction's campaign base (`camp`, `cbase`; bkstate.camp_base); a strike of theirs is marked in `strc`
    camp = _new_array(fb, b, cx)
    cbase = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=cbase)
    cstrike = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=cstrike, value=False)
    from rules.bkcamp.shared import BC_ARR_RING  # (shared imports micro, as this module does)
    cbl = _bk_target(fb, b, cx, fac, 'camp_d')
    cbb = bks.camp_base(fb, b, cx, fac, cbl, 'camp_d')  # the exact base this faction's campaign is bound to
    fb.op('Mov', dst=cbase, src=cbb)
    # Whether cbase's current go has committed its strike (`bks.STRIKE >= bks.GO`).
    csv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(cbase))
    fb.op('JNull', reg=csv, offset='cst_d')
    cgob = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO), fb.dyn(cbase))
    fb.op('JNull', reg=cgob, offset='cst_d')
    csq, cgbq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=csq, src=csv)
    fb.op('SafeCast', dst=cgbq, src=cgob)
    fb.op('JSLt', a=csq, b=cgbq, offset='cst_d')
    fb.op('Bool', dst=cstrike, value=True)
    fb.label('cst_d')
    # Active Phase-2 march_member armies marching to the rally ring (pre-commit) or en route (> BC_DR_AT)
    # must NOT be hijacked by build_strike onto stray passing ships/snipers (Match #12 Bug #1: Atr W1/W2).
    fb.op('JFalse', cond=cstrike, offset='camp_d')
    bcmc = _global_map(fb, b, cx, bks.CLAIMED)
    ck = fb.reg(cx.t('i32'))
    cq = fb.reg(cx.t('f64'))
    ca = _army_loop(fb, b, my_armies, mlen, ck, 'cg', 'camp_d')
    fb.op('JNotNull', reg=b.field(ca, 'harvestComponent'), offset='cg')
    cmv = b.call('haxe.ds.ObjectMap.get', bcmc, fb.dyn(ca))
    fb.op('JNull', reg=cmv, offset='cg')
    fb.op('SafeCast', dst=cq, src=cmv)
    fb.op('Sub', dst=cq, a=t, b=cq)
    fb.op('JSGt', a=cq, b=b.const('f64', STRIKE_BC_T), offset='cg')
    # ... and only a protected marcher of this go (`bks.march_member`, admitted at its departure): an army the campaign claimed on its
    # own ground and holds until the stack's departure (go.py `gdep`) is no marcher yet.
    bks.march_member(fb, b, cx, ca, 'cg_mm', 'cg', be=cbase)
    fb.label('cg_mm')
    # Never hijack en-route marchers outside BC_DR_AT onto stray passing enemies (leave self-defense to vanilla/proximity).
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ca, cbase), b=b.const('f64', BC_DR_AT), offset='cg')
    # the siege owns a wave member of this go within BC_DR_AT of the base (the raze's ArmySiege and micro's fight at the base:
    # COMBAT-PUSH 2): the en-route strike never recruits it, and a strike it was in ends (`siege`, pass 1)
    cgv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_TIME), fb.dyn(fac))
    fb.op('JNull', reg=cgv, offset='cg_ns')
    fb.op('SafeCast', dst=cq, src=cgv)
    cwl = bks.wave_left(fb, b, cx, ca, 'cg_ns')
    fb.op('JSLt', a=cwl, b=cq, offset='cg_ns')
    fb.op('JAlways', offset='cg')
    fb.label('cg_ns')
    b.call('hl.types.ArrayObj.push', camp, fb.dyn(ca))
    fb.op('JAlways', offset='cg')
    fb.label('camp_d')
    strc = _global_map(fb, b, cx, 'strc')
    last_end = _global_map(fb, b, cx, 'strend')
    assigned = _global_map(fb, b, cx, 'fgs')
    focus_target = _global_map(fb, b, cx, 'fgt')
    siege_hold = _global_map(fb, b, cx, 'fgm')

    def focus_owns(army, skip):
        """Only this pass's decisions win. Unassigned marchers can still intercept a blocker."""
        for stamps in (assigned, siege_hold):
            missing = _uid('strike_free')
            age = _age(fb, b, cx, stamps, army, t, missing)
            fb.op('JEq', a=age, b=zero, offset=skip)
            fb.label(missing)

    def in_reach(candidate, preferred, loop):
        # A nearer eligible enemy seen first must not hide an in-range group target.
        fb.op('JSGt', a=d, b=b.const('f64', STRIKE_R), offset=loop)
        fb.op('JEq', a=fb.dyn(candidate), b=preferred, offset=loop + '_check')
        fb.op('JSGt', a=d, b=dn, offset=loop)
        fb.label(loop + '_check')

    def balance(tgt, route, lbl, *, campaign=False, running=None):
        """Judge contact and build the dispatch list from the same per-army decisions.

        A running strike passes its binding (null for an order). A campaign can bring its
        whole column once the nearby force alone passes the local strength check.
        """
        ready = _new_array(fb, b, cx) if running is None else None
        committed = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=committed, src=zero)
        fb.op('Mov', dst=m, src=zero)
        y = _army_loop(fb, b, units, un, k, lbl, lbl + 'd')
        gap = b.call('ent.Entity.getDistTo', y, tgt)
        fb.op('JSGt', a=gap, b=b.const('f64', STRIKE_CAMP_R) if campaign else jr, offset=lbl)
        fb.op('JNotNull', reg=b.field(y, 'harvestComponent'), offset=lbl)
        fb.op('JFalse', cond=b.call('ent.Unit.hasControl', y), offset=lbl)
        if not campaign:
            if running is not None:
                fb.op('JNotNull', reg=running, offset=lbl + '_free')
            bks.march_member(fb, b, cx, y, lbl, lbl + '_free')
            fb.label(lbl + '_free')
        held_age = _age(fb, b, cx, siege_hold, y, t, lbl + '_mobile')
        fb.op('JEq', a=held_age, b=zero, offset=lbl)
        fb.label(lbl + '_mobile')
        held = fb.reg(cx.t('bool'))
        fb.op('Call1', dst=held, fun=helpers['wormonly'], arg0=y)
        fb.op('JTrue', cond=held, offset=lbl)
        _emerg_held(fb, b, cx, y, held, lbl + '_deploy')
        fb.op('JAlways', offset=lbl)
        fb.label(lbl + '_deploy')
        deploy_move_owned(fb, b, cx, y, t, lbl)
        skip_withdrawing(fb, b, cx, y, t, lbl)
        # A nearby fighter on another target is unavailable even when it could hit this one.
        fighting = b.call('ent.Entity.getFightingTarget', y)
        fb.op('JNull', reg=fighting, offset=lbl + '_check')
        fb.op('JNotEq', a=fighting, b=tgt, offset=lbl)
        fb.label(lbl + '_check')
        verdict = fb.reg(cx.t('i32'))
        fb.op('Call3', dst=verdict, fun=helpers['leave'], arg0=y, arg1=tgt, arg2=route)
        fb.op('JSLt', a=verdict, b=zi, offset=lbl)
        fb.op('Call1', dst=q, fun=pw, arg0=y)
        fb.op('JSLte', a=q, b=zero, offset=lbl)
        # Focus can take over from a strike earlier in this same tick. Only its new target counts.
        focus_age = _age(fb, b, cx, assigned, y, t, lbl + '_strike')
        fb.op('JNotEq', a=focus_age, b=zero, offset=lbl + '_strike')
        fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', focus_target, fb.dyn(y)), b=fb.dyn(tgt), offset=lbl)
        fb.op('JAlways', offset=lbl + '_committed')
        fb.label(lbl + '_strike')
        age = _age(fb, b, cx, strk, y, t, lbl + '_idle')
        fb.op('JSGt', a=age, b=b.const('f64', 2 * STRIKE_T), offset=lbl + '_idle')
        fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', strt, fb.dyn(y)), b=fb.dyn(tgt), offset=lbl)
        fb.op('JAlways', offset=lbl + '_committed')
        fb.label(lbl + '_idle')
        fb.op('JNotNull', reg=fighting, offset=lbl + '_committed')
        fb.op('JTrue', cond=b.call('ent.Entity.isFighting', y), offset=lbl)
        rest_age = _age(fb, b, cx, last_end, y, t, lbl + '_join')
        fb.op('JSLt', a=rest_age, b=b.const('f64', STRIKE_REST_T), offset=lbl)
        fb.label(lbl + '_join')
        if ready is not None:
            b.call('hl.types.ArrayObj.push', ready, fb.dyn(y))
        fb.op('JAlways', offset=lbl + '_power')
        fb.label(lbl + '_committed')
        fb.op('Add', dst=committed, a=committed, b=q)
        fb.label(lbl + '_power')
        if campaign:
            fb.op('JSGt', a=gap, b=jr, offset=lbl)
        fb.op('Add', dst=m, a=m, b=q)
        fb.op('JAlways', offset=lbl)
        fb.label(lbl + 'd')
        fb.op('Call3', dst=h, fun=threat, arg0=fac, arg1=tgt, arg2=local)
        fb.op('CallN', dst=q, fun=cover, args=[fac, tgt, ne, t_false, na])
        fb.op('Add', dst=h, a=h, b=q)
        fb.op('Mul', dst=h, a=h, b=_ratio(fb, b, STRIKE_RATIO))
        return ready, committed

    def marching(lbl_no):
        """Fall through when order o is one of our Military orders on a structure in Regroup / Engage."""
        fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
        fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset=lbl_no)
        tt = b.field(o, 'targetType')
        fb.op('JNull', reg=tt, offset=lbl_no)
        fb.op('EnumIndex', dst=idx, value=tt)
        fb.op('JNotEq', a=idx, b=b.const('i32', T_STRUCT), offset=lbl_no)
        ph = b.field(o, 'phase')
        fb.op('JSLt', a=ph, b=b.const('i32', REGROUP), offset=lbl_no)
        fb.op('JSGt', a=ph, b=b.const('i32', REGROUP + 1), offset=lbl_no)

    # ---- pass 1: every striking army of ours is re-judged (also one whose order ended meanwhile: no endless chase)
    a = _army_loop(fb, b, my_armies, mlen, j, 'r', 'rdone')
    fb.op('Mov', dst=ae, src=a)
    fb.op('Null', dst=rd)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', strk, fb.dyn(a)), offset='r')
    # Both re-attacking and stopping at our current position would overwrite a retreat or emergency move.
    leave_move = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=leave_move, fun=helpers['wormonly'], arg0=ae)
    fb.op('JTrue', cond=leave_move, offset='r_check')
    _emerg_held(fb, b, cx, a, leave_move, 'r_flee')
    fb.op('JAlways', offset='r_check')
    fb.label('r_flee')
    deploy_move_owned(fb, b, cx, a, t, 'r_keep')
    skip_withdrawing(fb, b, cx, a, t, 'r_keep')
    fb.op('JAlways', offset='r_check')
    fb.label('r_keep')
    fb.op('Bool', dst=leave_move, value=True)
    fb.label('r_check')
    fb.op('Bool', dst=mv, value=False)
    fb.op('Mov', dst=why, src=fb.string('order'))
    bound = b.call('haxe.ds.ObjectMap.get', strc, fb.dyn(a))
    focus_owns(a, 'handoff')
    fb.op('JNull', reg=bound, offset='r_ord')
    # A recent claim can outlive a campaign change. The strike belongs to the original base.
    fb.op('JNotEq', a=b.cast(bound, 'ent.Entity'), b=cbase, offset='stop')
    fb.op('Mov', dst=why, src=fb.string('owner'))  # left the campaign's group (a lapsed claim, or the siege took it)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', camp, fb.dyn(a)), offset='stop')
    fb.op('Mov', dst=rd, src=cbase)
    fb.op('Mov', dst=units, src=camp)
    fb.op('Mov', dst=un, src=b.field(camp, 'length'))
    fb.op('JAlways', offset='r_chk')
    fb.label('r_ord')
    # An active Phase-2 march_member belongs to the base-kill march, never an order strike.
    bks.march_member(fb, b, cx, a, 'stop', 'r_nm')
    fb.label('r_nm')
    # its order: still ours, still has it, and still marching: in Action the occupier belongs to spos's capture leash
    # (Atreides 55119 at Ur-Al'gah: strike's ArmyFight at a running trooper and the leash's Move back alternated every
    # 5 s for 14 s, ended by `time`, match 2026-12-16 15:26)
    fb.op('Mov', dst=o, src=b.cast(b.call('haxe.ds.ObjectMap.get', stro, fb.dyn(a)), 'logic.ai.AIOrder'))
    fb.op('JNull', reg=o, offset='stop')
    fb.op('Mov', dst=rd, src=b.call('logic.ai.AIOrder.getTarget', o))
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', orders, fb.dyn(o)), offset='stop')
    fb.op('Mov', dst=units, src=b.field(o, 'units'))
    fb.op('JNull', reg=units, offset='stop')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', units, fb.dyn(a)), offset='stop')
    fb.op('JSGte', a=b.field(o, 'phase'), b=b.const('i32', ACTION), offset='stop')
    fb.op('Mov', dst=un, src=b.field(units, 'length'))
    fb.label('r_chk')
    fb.op('Mov', dst=why, src=fb.string('done'))
    tv = b.call('haxe.ds.ObjectMap.get', strt, fb.dyn(a))
    fb.op('JNull', reg=tv, offset='stop')
    fb.op('Mov', dst=e, src=b.cast(tv, 'ent.Army'))
    fb.op('JNull', reg=e, offset='stop')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', e), offset='stop')
    fb.op('JTrue', cond=b.call('ent.Entity.isTransported', e), offset='stop')
    eo = b.call('ent.Entity.get_owner', e)
    fb.op('JNull', reg=eo, offset='stop')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, eo), offset='stop')
    fb.op('Mov', dst=why, src=fb.string('ran'))  # fog: out of sight is gone for us
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', e, fac), offset='stop')
    # time: only while not in the fight itself (a fight under way is vanilla micro's, its retreat judges it)
    fb.op('Mov', dst=why, src=fb.string('time'))
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='ntime')
    fb.op('SafeCast', dst=q, src=b.call('haxe.ds.ObjectMap.get', strs, fb.dyn(a)))
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', STRIKE_MAX), offset='stop')
    fb.label('ntime')
    # A rear joiner may start 180 away (campaign: 300). Reaching a stationary enemy is not a chase.
    # Allow at most the initial gap when it exceeds either limit. Never renew it on a retry.
    fb.op('Mov', dst=why, src=fb.string('ran'))
    fb.op('Bool', dst=mv, value=True)  # a chase is broken off even mid-fight
    initial = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=initial, src=b.call('haxe.ds.ObjectMap.get', strd, fb.dyn(a)))
    fb.op('SafeCast', dst=sx, src=b.call('haxe.ds.ObjectMap.get', strx, fb.dyn(a)))
    fb.op('SafeCast', dst=sy, src=b.call('haxe.ds.ObjectMap.get', stry, fb.dyn(a)))
    fb.op('Sub', dst=sx, a=b.field(a, 'posx'), b=sx)
    fb.op('Sub', dst=sy, a=b.field(a, 'posy'), b=sy)
    fb.op('Mul', dst=sx, a=sx, b=sx)
    fb.op('Mul', dst=sy, a=sy, b=sy)
    fb.op('Add', dst=sx, a=sx, b=sy)
    fb.op('JSLte', a=sx, b=b.const('f64', STRIKE_LEASH * STRIKE_LEASH), offset='r_gap')
    fb.op('Mul', dst=sy, a=initial, b=initial)
    fb.op('JSGt', a=sx, b=sy, offset='stop')
    fb.label('r_gap')
    fb.op('Mov', dst=ee, src=e)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', ae, ee))
    fb.op('JSLte', a=d, b=jr, offset='r_near')
    fb.op('JSGt', a=d, b=initial, offset='stop')
    fb.label('r_near')
    # Pre-commit campaign strike: break off if the target retreated into the base's ring / gun approach zone.
    fb.op('JNull', reg=bound, offset='r_pc')
    fb.op('JTrue', cond=cstrike, offset='r_pc')
    fb.op('JSGte', a=b.call('ent.Entity.getDistTo', ee, cbase), b=b.const('f64', BC_ARR_RING), offset='r_pc')
    fb.op('Mov', dst=why, src=fb.string('route'))
    fb.op('Bool', dst=mv, value=True)
    fb.op('JAlways', offset='stop')
    fb.label('r_pc')
    # the route (COMBAT-PUSH 2, rules/leave.py): the same decision that let it start: the enemy ran back past the army or
    # off the next leg, or the walk back would miss the go's window: released at once (stopped to the march unless a flee /
    # emergency move holds it), no waiting for STRIKE_MAX
    fb.op('Mov', dst=why, src=fb.string('route'))
    fb.op('Call3', dst=lv, fun=helpers['leave'], arg0=ae, arg1=ee, arg2=rd)
    fb.op('JSGte', a=lv, b=b.const('i32', 0), offset='r_rok')
    fb.op('Bool', dst=mv, value=True)
    fb.op('JAlways', offset='stop')
    fb.label('r_rok')
    fb.op('Bool', dst=mv, value=False)
    fb.op('Mov', dst=why, src=fb.string('weak'))
    balance(ee, rd, 'kb', running=bound)
    # hysteresis: a running strike ends below STRIKE_END_K x the start test (start and end at the same 1.0 flipped
    # every 2-4 s at 666k vs 630-660k: Fremen's 11 armies re-sent 6 times in 25 s, match 2026-10-05 02:50)
    fb.op('Mul', dst=h, a=h, b=_ratio(fb, b, STRIKE_END_K))
    fb.op('JSLt', a=m, b=h, offset='stop')
    # Keep the strike listed while micro retreats. The end tests still apply.
    fb.op('JTrue', cond=leave_move, offset='refresh')
    fb.op('JEq', a=b.call('ent.Entity.getFightingTarget', ae), b=ee, offset='refresh')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='refresh')
    _approaching_attack(fb, b, cx, a, fb.string('ArmyFight'), ee, 'refresh')
    result = _do_on(fb, b, cx, ae, 'ArmyFight', ee, fac)
    _if_rejected(fb, b, cx, result, 'refused')
    fb.label('refresh')
    b.call('haxe.ds.ObjectMap.set', strk, fb.dyn(a), fb.dyn(t))
    fb.op('JAlways', offset='r')
    fb.label('refused')
    fb.op('Mov', dst=why, src=fb.string('refused'))
    fb.op('JAlways', offset='keep_move')
    fb.label('handoff')
    fb.op('Mov', dst=why, src=fb.string('focus'))
    fb.label('keep_move')
    fb.op('Bool', dst=leave_move, value=True)
    fb.label('stop')
    # a campaign strike (pass 3: `strc` army -> the campaign base): no order re-sends its march, so the campaign's
    # move throttles for it are cleared (its next pass, <= BC_T s, sends it on) and it isn't stopped unless it ran
    # (match 72: the whole-column strikes ended every 2-20 s and each end froze the column up to BC_MOVE_T 20 s)
    scamp = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=scamp, value=False)
    fb.op('Mov', dst=dvt, src=b.cast(b.call('haxe.ds.ObjectMap.get', strt, fb.dyn(a)), 'ent.Entity'))
    fb.op('JNull', reg=bound, offset='sc_n')
    fb.op('Bool', dst=scamp, value=True)
    for thr_ in ('bcdm', 'bcmv', 'bcap', 'bcdr_t', 'bcdsb'):  # rules/bkcamp: the raze / muster / approach move and siege re-send throttles
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, thr_), fb.dyn(a))
    fb.label('sc_n')
    for mp in (strk, strt, strs, stro, strx, stry, strd, strc):
        b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(a))
    b.call('haxe.ds.ObjectMap.set', last_end, fb.dyn(a), fb.dyn(t))  # rests STRIKE_REST_T
    # stop it (idle: vanilla re-sends the march, or gives it new work) unless it is fighting and wasn't leashed: then
    # the fight is vanilla micro's (other enemies there, or the fight retreat), and the march resumes when it ends
    fb.op('JTrue', cond=mv, offset='smv')
    fb.op('JTrue', cond=scamp, offset='slog')  # a campaign marcher: the campaign sends it on
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='slog')
    fb.label('smv')
    fb.op('JTrue', cond=leave_move, offset='slog')
    # Order changes, deaths and route failures can arrive after another controller took over.
    fb.op('JNull', reg=dvt, offset='slog')
    fb.op('JFalse', cond=b.call('ent.Entity.isInAction', ae, fb.string('ArmyFight')), offset='slog')
    cls = fb.reg(cx.t('ent.$Entity'))
    fb.op('GetGlobal', dst=cls, **{'global': cx.global_of('ent.$Entity')})
    fb.op('JNotEq', a=b.call('ent.Entity.getActionTarget', ae, cls), b=dvt, offset='slog')
    _move_to(fb, b, cx, a, b.field(a, 'posx'), b.field(a, 'posy'), fac)
    fb.label('slog')
    _log_ev(fb, b, cx, helpers, 'strike', [('f', fb.get(fac, 'kind')), ('act', 'end'), ('why', why), ('a', a)])
    divert_log(fb, b, cx, helpers, fac, a, 'end', 'strike', dvt, why=why)  # the army is released toward its objective
    fb.op('JAlways', offset='r')
    fb.label('rdone')

    def dispatch(ready, committed, owner_map, owner, count, lbl, *, campaign=False):
        """Fill only the remaining gap, including after another scout picked this target."""
        need, total, nearest = (fb.reg(cx.t('f64')) for _ in range(3))
        factor = STRIKE_CAMP_TO if campaign else STRIKE_TO
        fb.op('Mul', dst=need, a=h, b=_ratio(fb, b, factor))
        fb.op('Sub', dst=need, a=need, b=committed)
        fb.op('Mov', dst=total, src=zero)
        fb.op('Mov', dst=count, src=zi)
        army, entity = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('ent.Entity'))
        retry, refused, accepted = lbl + '_next', lbl + '_refused', lbl + '_accepted'
        fb.label(retry)
        fb.op('JSGte', a=total, b=need, offset=lbl + '_done')
        fb.op('Null', dst=army)
        fb.op('Mov', dst=nearest, src=b.const('f64', STRIKE_CAMP_R) if campaign else jr)
        candidate = _army_loop(fb, b, ready, b.field(ready, 'length'), k, lbl, lbl + '_pick')
        gap = b.call('ent.Entity.getDistTo', candidate, ee)
        fb.op('JSGt', a=gap, b=nearest, offset=lbl)
        fb.op('Mov', dst=nearest, src=gap)
        fb.op('Mov', dst=army, src=candidate)
        fb.op('JAlways', offset=lbl)
        fb.label(lbl + '_pick')
        fb.op('JNull', reg=army, offset=lbl + '_done')
        # Remove from the local list before issuing the command. A refusal tries the next army.
        b.call('hl.types.ArrayObj.remove', ready, fb.dyn(army))
        fb.op('Mov', dst=entity, src=army)
        _approaching_attack(fb, b, cx, army, fb.string('ArmyFight'), ee, accepted)
        result = _do_on(fb, b, cx, entity, 'ArmyFight', ee, fac)
        _if_rejected(fb, b, cx, result, refused)
        fb.label(accepted)
        for mp, value in ((strt, e), (strs, t), (owner_map, owner), (strx, b.field(army, 'posx')),
                          (stry, b.field(army, 'posy')), (strd, b.call('ent.Entity.getDistTo', entity, ee)), (strk, t)):
            b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(army), fb.dyn(value))
        fb.op('Call1', dst=q, fun=pw, arg0=army)
        fb.op('Add', dst=total, a=total, b=q)
        fb.op('Incr', dst=count)
        fb.op('JAlways', offset=retry)
        fb.label(refused)
        b.call('haxe.ds.ObjectMap.set', last_end, fb.dyn(army), fb.dyn(t))
        # A refusal can invalidate the start check. Still reinforce a fight already under way.
        fb.op('JSGt', a=nearest, b=jr, offset=retry)
        fb.op('Call1', dst=q, fun=pw, arg0=army)
        fb.op('Sub', dst=m, a=m, b=q)
        fb.op('JSGt', a=count, b=zi, offset=retry)
        fb.op('JSGt', a=committed, b=zero, offset=retry)
        fb.op('JSLt', a=m, b=h, offset=lbl + '_done')
        fb.op('JAlways', offset=retry)
        fb.label(lbl + '_done')
        return total

    # ---- pass 1b: stall clock of every order army (`lastSufficientPathMovementTime`, see strike_skip). checkRegroupOrder
    # cancels the whole order 5 s after ANY of its armies stops making path progress while it has a move target, and the clock
    # is per army, written only when the unit moves: (a) an army that joins an order carries a clock from long before it
    # (Atreides' Defense orders 62918 / 63101 of govlead 050737: cancelled 3 s after their Regroup began, the 11 armies still in
    # the Fremen fight that made the clock stale, then dragged out of it); (b) an order army held in a fight (micro's attack, a
    # strike, a Defense at the base) makes no path progress (Fremen's Liberates of Atreides villages 2050 / 2510 / 2940: 9, 82
    # and 8 s after launch). So the clock reads from the join: map `rgo` army -> the order it last saw, set to now when the
    # army appears in an order (phase Waiting .. Regroup) it was not in at the last tick, and in Regroup set to now every tick
    # while the army isFighting. A fight is not a jam and a new task starts a new clock: the cancel only fires on a march
    # that stalls outside a fight, 5 s after it began. dc91311 did the fight part for a Military order on a structure only,
    # 7236007 for every Regroup order's fighting armies; the join part is new (an army not fighting at the tick still
    # tripped on its clock from before the order).
    rgo = _global_map(fb, b, cx, 'rgo')
    po = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('Mov', dst=i, src=b.field(orders, 'length'))
    b.loop_head('sco')
    fb.op('JSLte', a=i, b=zi, offset='scend')
    fb.op('Sub', dst=i, a=i, b=b.const('i32', 1))
    fb.op('Mov', dst=o, src=b.cast(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder'))
    fb.op('JNull', reg=o, offset='sco')
    fb.op('JSLt', a=b.field(o, 'phase'), b=b.const('i32', 1), offset='sco')
    fb.op('JSGt', a=b.field(o, 'phase'), b=b.const('i32', REGROUP), offset='sco')
    fb.op('Mov', dst=units, src=b.field(o, 'units'))
    fb.op('JNull', reg=units, offset='sco')
    fb.op('Mov', dst=un, src=b.field(units, 'length'))
    sa = _army_loop(fb, b, units, un, j, 'scu', 'sco')
    fb.op('JNotNull', reg=b.field(sa, 'harvestComponent'), offset='scu')
    fb.op('Mov', dst=ae, src=sa)
    fb.op('Mov', dst=po, src=b.cast(b.call('haxe.ds.ObjectMap.get', rgo, fb.dyn(sa)), 'logic.ai.AIOrder'))
    fb.op('JNotEq', a=po, b=o, offset='scjoin')
    fb.op('JSLt', a=b.field(o, 'phase'), b=b.const('i32', REGROUP), offset='scu')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', ae), offset='scu')
    fb.op('JAlways', offset='scset')
    fb.label('scjoin')
    b.call('haxe.ds.ObjectMap.set', rgo, fb.dyn(sa), fb.dyn(o))
    fb.label('scset')
    gst = fb.try_()
    mob = b.as_a(ae, 'ent.MobileEntity', 'scue')
    fb.op('SetField', obj=mob, field=cx.field(fb.regs[mob], 'lastSufficientPathMovementTime'), src=t)
    fb.label('scue')
    fb.end_try(gst)
    fb.op('JAlways', offset='scu')
    fb.label('scend')

    # ---- pass 2: order armies on the march, not striking: the nearest visible at-war army within STRIKE_R
    fb.op('Mov', dst=i, src=b.field(orders, 'length'))
    b.loop_head('o')
    fb.op('JSLte', a=i, b=zi, offset='cpass')
    fb.op('Sub', dst=i, a=i, b=b.const('i32', 1))
    fb.op('Mov', dst=o, src=b.cast(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder'))
    fb.op('JNull', reg=o, offset='o')
    marching('o')
    fb.op('Mov', dst=units, src=b.field(o, 'units'))
    fb.op('JNull', reg=units, offset='o')
    fb.op('Mov', dst=un, src=b.field(units, 'length'))
    otg = b.call('logic.ai.AIOrder.getTarget', o)
    fb.op('JNull', reg=otg, offset='o')
    preferred = focus_pref(fb, b, cx, fac, otg, t)
    a2 = _army_loop(fb, b, units, un, j, 'u', 'o')
    fb.op('JNotNull', reg=b.field(a2, 'harvestComponent'), offset='u')
    bks.march_member(fb, b, cx, a2, 'u', 'u_nm')  # never hijack active Phase-2 marchers onto en-route enemies
    fb.label('u_nm')
    focus_owns(a2, 'u')
    fb.op('Mov', dst=ae, src=a2)
    fb.op('Call1', dst=st, fun=striking, arg0=ae)
    fb.op('JTrue', cond=st, offset='u')
    fb.op('Null', dst=e)
    fb.op('Mov', dst=dn, src=b.const('f64', STRIKE_R))
    # the order's target: whether the enemy is worth leaving the route for is aimod_leave's (rules/leave.py): on the next leg
    # or shooting from where it stands; one off to the side or behind is a chase (Fremen's 14-army Annex of Harrekh
    # 13:18-14:55: strike after strike on Harkonnen armies falling back to Carthag drew the stack ~250 east under its main
    # base and 12 armies died; the old test let an enemy STRIKE_R / 2 farther from the target than the army through)
    x = _army_loop(fb, b, armies, b.field(armies, 'length'), n, 'x', 'xd')
    xo = b.call('ent.Entity.get_owner', x)
    fb.op('JNull', reg=xo, offset='x')  # neutral raiders: maybe on their way to someone else
    fb.op('JEq', a=xo, b=fac, offset='x')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', x, ae))
    in_reach(x, preferred, 'x')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, xo), offset='x')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', x, fac), offset='x')
    fb.op('Call3', dst=lv, fun=helpers['leave'], arg0=ae, arg1=x, arg2=otg)
    fb.op('JSLt', a=lv, b=zi, offset='x')  # not worth leaving the route: a chase
    # armed armies only: a harvester (or anything powerless) can't hurt the march; Harkonnen's 15-army Annex of
    # Ulrekh sent 14 armies at a Fremen harvester because Fremen armies stood within LOCAL of it (H 275k)
    fb.op('JNotNull', reg=b.field(x, 'harvestComponent'), offset='x')
    fb.op('Call1', dst=q, fun=pw, arg0=x)
    fb.op('JSLte', a=q, b=zero, offset='x')
    fb.op('Mov', dst=dn, src=d)
    fb.op('Mov', dst=e, src=x)
    fb.op('JEq', a=fb.dyn(x), b=preferred, offset='xd')
    fb.op('JAlways', offset='x')
    fb.label('xd')
    fb.op('JNull', reg=e, offset='u')
    fb.op('Mov', dst=ee, src=e)
    ready, committed = balance(ee, otg, 'sb')
    fb.op('JSLte', a=h, b=zero, offset='u')
    fb.op('JSLt', a=m, b=h, offset='u')
    dispatch(ready, committed, stro, o, n, 'g')
    fb.op('JSLte', a=n, b=zi, offset='u')  # nobody new sent (all already striking): no row
    nf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=nf, src=n)
    _log_ev(fb, b, cx, helpers, 'strike', [('f', fb.get(fac, 'kind')), ('act', 'start'), ('a', a2), ('en', e),
                                           ('M', m), ('H', h), ('d', dn), ('n', nf)])
    fb.op('Call3', dst=lv, fun=helpers['leave'], arg0=a2, arg1=e, arg2=otg)
    divert_log(fb, b, cx, helpers, fac, a2, 'start', 'strike', e, code=lv)
    fb.op('JAlways', offset='u')

    # ---- pass 3: the campaign's marchers (no order): the same test with the leader's base as their target
    fb.label('cpass')
    fb.op('JNull', reg=cbase, offset='end')
    cun = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cun, src=b.field(camp, 'length'))
    fb.op('JSLte', a=cun, b=zi, offset='end')
    fb.op('Mov', dst=units, src=camp)
    fb.op('Mov', dst=un, src=cun)
    camp_preferred = focus_pref(fb, b, cx, fac, cbase, t)
    cj = fb.reg(cx.t('i32'))
    a3 = _army_loop(fb, b, camp, cun, cj, 'cu', 'end')
    focus_owns(a3, 'cu')
    fb.op('Mov', dst=ae, src=a3)
    fb.op('Call1', dst=st, fun=striking, arg0=ae)
    fb.op('JTrue', cond=st, offset='cu')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='cu')
    fb.op('Null', dst=e)
    fb.op('Mov', dst=dn, src=b.const('f64', STRIKE_R))
    cn = fb.reg(cx.t('i32'))
    cx_ = _army_loop(fb, b, armies, b.field(armies, 'length'), cn, 'cx', 'cxd')
    cxo = b.call('ent.Entity.get_owner', cx_)
    fb.op('JNull', reg=cxo, offset='cx')
    fb.op('JEq', a=cxo, b=fac, offset='cx')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', cx_, ae))
    in_reach(cx_, camp_preferred, 'cx')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, cxo), offset='cx')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', cx_, fac), offset='cx')
    # Pre-commit: never divert en-route marchers into defenders inside the base's ring / gun approach zone.
    fb.op('JTrue', cond=cstrike, offset='cx_pc')
    fb.op('JSLt', a=b.call('ent.Entity.getDistTo', cx_, cbase), b=b.const('f64', BC_ARR_RING), offset='cx')
    fb.label('cx_pc')
    fb.op('Call3', dst=lv, fun=helpers['leave'], arg0=ae, arg1=cx_, arg2=cbase)
    fb.op('JSLt', a=lv, b=zi, offset='cx')  # not worth leaving the route (the tail's scout does not pull the front back)
    fb.op('JNotNull', reg=b.field(cx_, 'harvestComponent'), offset='cx')
    fb.op('Call1', dst=q, fun=pw, arg0=cx_)
    fb.op('JSLte', a=q, b=zero, offset='cx')
    fb.op('Mov', dst=dn, src=d)
    fb.op('Mov', dst=e, src=cx_)
    fb.op('JEq', a=fb.dyn(cx_), b=camp_preferred, offset='cxd')
    fb.op('JAlways', offset='cx')
    fb.label('cxd')
    fb.op('JNull', reg=e, offset='cu')
    fb.op('Mov', dst=ee, src=e)
    camp_ready, camp_committed = balance(ee, cbase, 'csb', campaign=True)
    fb.op('JSLte', a=h, b=zero, offset='cu')
    fb.op('JSLt', a=m, b=h, offset='cu')
    cnn = fb.reg(cx.t('i32'))
    csent = dispatch(camp_ready, camp_committed, strc, cbase, cnn, 'cgl', campaign=True)
    fb.op('JSLte', a=cnn, b=zi, offset='cu')
    cnf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=cnf, src=cnn)
    _log_ev(fb, b, cx, helpers, 'strike', [('f', fb.get(fac, 'kind')), ('act', 'start'), ('why', 'camp'), ('a', a3),
                                           ('en', e), ('M', m), ('H', h), ('d', dn), ('n', cnf), ('Mc', csent)])
    fb.op('Call3', dst=lv, fun=helpers['leave'], arg0=a3, arg1=e, arg2=cbase)
    divert_log(fb, b, cx, helpers, fac, a3, 'start', 'strike', e, code=lv)
    fb.op('JAlways', offset='cu')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
