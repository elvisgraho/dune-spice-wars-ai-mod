"""Order keep (dead units): vanilla checkOrderTerminations (closure f40838) removes an order's dead units with
AIOrder.removeUnits, which cancels the whole order before Action when one of them isn't a timed temporary unit (no
DisbandOnTimerEnd in its data traits). Harkonnen's 12-army Liberate of Marrekh (12:12) was cancelled that way in
Regroup at 12:49 with no visible death (CP and army count don't show one either): one unit read dead and the attack
was scrapped.

Wrapper around that removeUnits call: every removed unit with life 0 logs `odead` (f, a, tgt = the order's target,
hp, ph, n = order armies before; `mod log` counts them per order as deaths; a unit removed alive, an expiring
Discovery / Landsraad / Assassin temporary, is no death: in the 31 logs of 2026-12-15/16, 61 of 177 temporary and 111 of 1447 other `odead` rows had hp > 0). For
our Military order before Action of at least KEEP_MIN armies losing at most 1 / KEEP_SHARE of them, the units are taken out the way removeUnits
does it (units.remove, unitPaths.remove, removeAbilitiesOfUnit) without the cancel; logs `okeep` (f, n left, ph).
A Defense / Resupply / Patrol order before Action of two or more armies with at least one left keeps the rest the same
way (any size; its last army ends it as vanilla does; prevents 1 starving death from batch-cancelling a whole Resupply).
The rest of the plan re-judges the smaller force (siege-engage needs ENTER at the target, stage gathers first).
Other orders, Action, or nothing left: vanilla removeUnits. Fails safe: vanilla call on any error.

Take keep: AIOrder.removeUnit (an army taken by a new order: AIOrders.addOrder / removeUnitFromOrders) cancels the
whole order before Action the same way. Harkonnen's 14-army Annex of Kargah (Regroup, 82:55) was scrapped when
vanilla's Defense of Tabha took one army. Wrapper on those two calls: our Military order of at least KEEP_MIN armies
before Action keeps the rest (units.remove, unitPaths.remove, removeAbilitiesOfUnit, no cancel) while it still holds
>= (1 - 1 / KEEP_SHARE) of its armies when first trimmed (map `tk0`: order -> that count); logs `tkeep` (f, a, n
left, ph). Smaller orders, a deeper cut, Action: vanilla removeUnit. A Defense / Resupply / Patrol order before Action
of two or more armies keeps the rest the same way (any size; its last army ends it as vanilla does; same `tkeep` row).

Siege keep (lone besieger): the same closure cancels a Military ArmySiege / ArmyFight order on a structure in any
phase when the structure is under siege and none of its besiegers is ours (AIOrders.hx:906: someone else's siege).
The first of our armies to arrive starts the siege alone; when it dies the list holds no unit of ours and the whole
order is scrapped while the rest walk in (Fremen's 14-army Dismantle of a renegade base, 43:48, live balance 5.8:
Action 45:32, its F_Ship killed 45:33, cancelled). Wrapper on that one cancel call: no occupier, no live besieger of
another faction, and the order still has a live unit -> no cancel (vanilla's Action re-sends doAction(ArmySiege) to
its idle armies and a new besieger starts), for at most BKEEP_T s per episode (map `bkeep`: first skip; `bkeepz`: last skip, a gap > BKEEP_GAP starts a new
episode), then vanilla's cancel. Logs `bkeep` (f, tgt, n units, ph) once per order per 10 s."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.commands import _take_army, _unlink_army
from rules.vgate import gate_site, vanilla_gate
from rules.tasks import _pay_row, _release_owner
from rules.opsbrain.slots import _assassination
from rules.defaf import build_defaf_fix
from rules.strand import (_get_resup_healing_fn, _inv_resup_getunits_wrapper, _shuttle_unsafe_fn,
                          build_inv_resup_add, build_shuttle_hold)

MILITARY_T = 1     # AIOrderType Military
PREPARATION = 2    # AIOrder.phase: 0 Paused, 1 Waiting/Planning (async pathfinders in flight -> never unlink), 2 Preparation, 3 Regroup, 4 Engage, 5 Action
ENGAGE = 4
KEEP_MIN = 4       # order-keep: only orders of at least this many armies ...
KEEP_SHARE = 4     # ... losing at most 1 / this of them (a 3-army Annex down to 2 is re-sized by vanilla's relaunch)
BKEEP_T = 30       # s: siege keep: a target whose last besieger of ours died keeps the order this long for a new one
BKEEP_GAP = 5      # s: ... a skip this long after the previous one starts a new episode (a besieger of ours held it between)


def _closure(cx):
    """checkOrderTerminations' closure (f40838 in hlboot): the only function calling AIOrder.removeUnits and
    Unit.isDead."""
    rid = cx.fn('logic.ai.AIOrder.removeUnits').findex.value
    isdead = cx.fn('ent.Entity.isDead').findex.value
    hits = []
    for f in cx.code.functions:
        calls = {op.df['fun'].value for op in f.ops if op.op.startswith('Call') and op.df.get('fun') is not None}
        if rid in calls and isdead in calls:
            hits.append(f)
    if len(hits) != 1:
        raise ValueError(f'order closure: expected 1 function calling removeUnits and isDead, found {len(hits)}')
    return hits[0]


def _order_stop_check(cx, funs):
    """Predicate matching a Call2 to any `(AIOrder, ActionEndReason) -> Void` function in `funs` (the installer's
    current findex -> Function map; earlier installers can add wrappers with the same signature). Signature alone
    cannot tell a Cancel from a Success / Fail stop."""
    order_t, void_t = cx.t('logic.ai.AIOrder'), cx.t('void')

    def is_stop(op):
        g = funs.get(op.df['fun'].value) if op.op == 'Call2' else None
        if g is None:
            return False
        d = cx.code.types[g.type.value].definition
        return [a.value for a in d.args][:1] == [order_t] and len(d.args) == 2 and d.ret.value == void_t \
            and cx.code.types[d.args[1].value].definition.name.resolve(cx.code) == 'ent.ActionEndReason'

    return is_stop


def build_siege_keep(cx, helpers, new_ids):
    """Wrap the cancel call after the closure's besieger test (see module doc). Locator: the first Field read of
    SiegeComponent.isUnderSiege, the InstanceClosure after it (the besieger predicate), then the next Call2 of the
    order-cancel helper (AIOrder, ActionEndReason) -> Void."""
    f = _closure(cx)
    st = cx.t('ent.comp.SiegeComponent')
    fi = cx.field(st, 'isUnderSiege')
    void_t = cx.t('void')
    ops = f.ops
    k0 = next(i for i, op in enumerate(ops) if op.op == 'Field' and f.regs[op.df['obj'].value].value == st
              and op.df['field'].value == fi)
    k1 = next(i for i in range(k0, len(ops)) if ops[i].op == 'InstanceClosure')
    funs = {g.findex.value: g for g in cx.code.functions}
    is_cancel = _order_stop_check(cx, funs)
    k2 = next(i for i in range(k1, len(ops)) if is_cancel(ops[i]))
    site = ops[k2]
    fid = site.df['fun'].value
    fn = funs[fid]
    fargs = [a.value for a in cx.code.types[fn.type.value].definition.args]
    # the besieger test sits between the isUnderSiege read and this cancel: no other cancel in between
    if any(is_cancel(ops[i]) for i in range(k0, k2)):
        raise ValueError('siege-keep: unexpected cancel between isUnderSiege and the besieger test')
    fb = FB(cx, fargs, void_t, fun_type=fn.type.value)
    b = B(fb)
    void = fb.reg(void_t)
    keep = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=keep, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='orig')
    fac = b.call('logic.ai.AIOrder.get_faction', 0)
    fb.op('JNull', reg=fac, offset='orig')
    te = b.call('logic.ai.AIOrder.getTarget', 0)
    fb.op('JNull', reg=te, offset='orig')
    s_ = b.as_a(te, 'ent.Structure', 'orig')
    sg = b.field(s_, 'siege')
    fb.op('JNull', reg=sg, offset='orig')
    fb.op('JNotNull', reg=b.field(sg, 'occupier'), offset='orig')  # occupied by another: a real loss
    bs = b.field(sg, 'besiegers')
    i, nu = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('JNull', reg=bs, offset='bsd')
    ba = b.cast(b.field(bs, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ba, offset='bsd')
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('bsl')
    fb.op('JSGte', a=i, b=b.field(ba, 'length'), offset='bsd')
    be = b.cast(b.call('hl.types.ArrayObj.getDyn', ba, i), 'ent.Entity')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=be, offset='bsl')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', be), offset='bsl')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', be), b=fac, offset='orig')  # another faction besieges it
    fb.op('JAlways', offset='bsl')
    fb.label('bsd')
    # a live unit of the order left to start a new siege (ground-only on non-main-base occupation sieges)
    ou = b.field(0, 'units')
    fb.op('JNull', reg=ou, offset='orig')
    occ_req = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=occ_req, value=False)
    fb.op('JNull', reg=fb.get(0, 'siegeAction'), offset='occ_d')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s_), offset='occ_d')
    fb.op('Bool', dst=occ_req, value=True)
    fb.label('occ_d')
    fb.op('Mov', dst=nu, src=b.const('i32', 0))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('oul')
    fb.op('JSGte', a=i, b=b.field(ou, 'length'), offset='oud')
    ud = b.call('hl.types.ArrayObj.getDyn', ou, i)
    fb.op('Incr', dst=i)
    ue = b.as_a(ud, 'ent.Unit', 'oul')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ue), offset='oul')
    fb.op('JFalse', cond=occ_req, offset='ou_inc')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', ue), offset='oul')
    fb.label('ou_inc')
    fb.op('Incr', dst=nu)
    fb.op('JAlways', offset='oul')
    fb.label('oud')
    fb.op('JSLte', a=nu, b=b.const('i32', 0), offset='orig')
    # time bound: BKEEP_T from the first skip of this order
    mp, ml = _global_map(fb, b, cx, 'bkeep'), _global_map(fb, b, cx, 'bkeepz')
    now, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    od = fb.dyn(0)
    # a new episode (last skip > BKEEP_GAP s ago: a besieger of ours took over in between) gets a fresh BKEEP_T
    lv = b.call('haxe.ds.ObjectMap.get', ml, od)
    b.call('haxe.ds.ObjectMap.set', ml, od, fb.dyn(now))
    fb.op('JNull', reg=lv, offset='fresh')
    fb.op('SafeCast', dst=q, src=lv)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', BKEEP_GAP), offset='fresh')
    fv = b.call('haxe.ds.ObjectMap.get', mp, od)
    fb.op('JNotNull', reg=fv, offset='old')
    fb.label('fresh')
    b.call('haxe.ds.ObjectMap.set', mp, od, fb.dyn(now))
    fb.op('JAlways', offset='go')
    fb.label('old')
    fb.op('SafeCast', dst=q, src=fv)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', BKEEP_T), offset='orig')
    fb.label('go')
    fb.op('Bool', dst=keep, value=True)
    _throttle(fb, b, cx, 'bkeepl', 0, 10, 'orig')
    _log_ev(fb, b, cx, helpers, 'bkeep', [('f', fb.get(fac, 'kind')), ('tgt', te), ('n', fb.dyn(nu)),
                                          ('ph', fb.dyn(b.field(0, 'phase')))])
    fb.label('orig')
    fb.end_try(guard)
    fb.op('JTrue', cond=keep, offset='ret')
    fb.op('Call2', dst=void, fun=fid, arg0=0, arg1=1)
    fb.label('ret')
    fb.op('Ret', ret=void)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('orders', 'controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'siege-keep': 1}


def build_term_cancel(cx, helpers, new_ids):
    """Diagnostic (no decision): every cancel call of checkOrderTerminations' closure on a Military siege order logs
    `tcan` before it runs: f, oid, sa, ph, n (units), tgt, w (the cancel's place among ALL (AIOrder, ActionEndReason)
    calls of the closure, Success / Fail ones too, so a Cancel never has w 0, 2 or 4; live rows 2026-12-17: 1 Shuttle
    refusal, 3 no units left, 5 target owner at Peace, 6 target can't be attacked, 7 besieged by another),
    cba / usg / pc = Entity.canBeAttacked(us), SiegeComponent.isUnderSiege, State.areAtPeace(us, owner) read then.
    Why: Liberates died in Waiting 0.5 s after launch with `stop src <none>`, `wfail` silent on 2 of 6, and no cause
    could be told from the rows (`sfc` pc was 0 on all). Runs before siege-keep, which wraps the last cancel."""
    f = _closure(cx)
    void_t = cx.t('void')
    funs = {g.findex.value: g for g in cx.code.functions}
    is_cancel = _order_stop_check(cx, funs)
    sites = [op for op in f.ops if is_cancel(op)]
    made = {}
    for w_i, op in enumerate(sites):
        fid = op.df['fun'].value
        if (fid, w_i) in made:
            continue
        fn = funs[fid]
        fargs = [a.value for a in cx.code.types[fn.type.value].definition.args]
        fb = FB(cx, fargs, void_t, fun_type=fn.type.value)
        b = B(fb)
        void = fb.reg(void_t)
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='orig')
        ix = fb.reg(cx.t('i32'))
        fb.op('JNull', reg=1, offset='orig')
        fb.op('EnumIndex', dst=ix, value=1)
        fb.op('JNotEq', a=ix, b=b.const('i32', CANCEL), offset='orig')
        sa = b.cast(fb.get(0, 'siegeAction'), 'String')
        fb.op('JNull', reg=sa, offset='orig')
        fac = b.call('logic.ai.AIOrder.get_faction', 0)
        fb.op('JNull', reg=fac, offset='orig')
        te = b.call('logic.ai.AIOrder.getTarget', 0)
        fb.op('JNull', reg=te, offset='orig')
        wv, cba, usg, pc = (fb.reg(cx.t('i32')) for _ in range(4))
        fb.op('Mov', dst=wv, src=b.const('i32', w_i))
        for r_ in (cba, usg, pc):
            fb.op('Mov', dst=r_, src=b.const('i32', 0))
        fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', te, fac), offset='tc1')
        fb.op('Mov', dst=cba, src=b.const('i32', 1))
        fb.label('tc1')
        s_ = b.as_a(te, 'ent.Structure', 'tc3')
        sg = b.field(s_, 'siege')
        fb.op('JNull', reg=sg, offset='tc3')
        fb.op('JFalse', cond=b.field(sg, 'isUnderSiege'), offset='tc2')
        fb.op('Mov', dst=usg, src=b.const('i32', 1))
        fb.label('tc2')
        fb.label('tc3')
        own = b.call('ent.Entity.get_owner', te)
        fb.op('JNull', reg=own, offset='tc4')
        fb.op('JFalse', cond=b.call('logic.state.State.areAtPeace', _state(fb, b, cx), fac, own), offset='tc4')
        fb.op('Mov', dst=pc, src=b.const('i32', 1))
        fb.label('tc4')
        _log_ev(fb, b, cx, helpers, 'tcan', [('f', fb.get(fac, 'kind')), ('oid', fb.get(0, '__uid')), ('sa', sa),
                                             ('ph', fb.dyn(b.field(0, 'phase'))), ('tgt', te), ('w', fb.dyn(wv)),
                                             ('cba', fb.dyn(cba)), ('usg', fb.dyn(usg)), ('pc', fb.dyn(pc))])
        fb.label('orig')
        fb.end_try(guard)
        fb.op('Call2', dst=void, fun=fid, arg0=0, arg1=1)
        fb.op('Ret', ret=void)
        w = fb.build()
        new_ids.add(w)
        op.df['fun'].value = w
        made[(fid, w_i)] = w
    return {'term-cancel': len(sites), **_build_steal_cancel(cx, helpers, new_ids)}


def _build_steal_cancel(cx, helpers, new_ids):
    """Steal keep + diagnostic: the other `stop src <none>` cancel of a Military siege order (kept for a large order, see the end). addOrder's completion
    closure (f41113 in hlboot, f41060 in hlbootdx: found by shape, see below)
    on Success of a NEW order (a Defense taking armies, planning done ~0.3 s after its `order` row) cancels every other
    order before Action that still holds one of that order's units (`var6.stop(Cancel)`, no caller name, no `tcan`:
    tcan wraps checkOrderTerminations' closure only). Hal-Al'fir g1961.8 (105315, Harkonnen Annex of 4 left after a
    `tkeep`) and g1817.6 (9 armies, `tkeep` 0.29 s before) were this: a prio-10 Defense order created 0.25-0.29 s
    earlier took the first shared army (take-keep kept the order), the next one stayed in both orders, planning
    finished and the cancel followed. Logs `ocan` before that cancel: f, oid, sa, ph, n (units), tgt, by = the newest
    other order sharing a unit with it (the completing one, -1 none found), bt (its AIOrderType index), bp (priority),
    bn (its units), sh (units shared with it). Locator: the cancel calls of that closure whose order is not its
    completed order (arg 1)."""
    order_t, void_t = cx.t('logic.ai.AIOrder'), cx.t('void')
    funs = {g.findex.value: g for g in cx.code.functions}
    is_cancel = _order_stop_check(cx, funs)
    # by shape, not by the calls earlier installers redirect (removeUnits, declareWar): (ctx, AIOrder, reason) -> Void
    # with two cancels of its own order (reg 1) and one of another order
    hits = []
    for f in cx.code.functions:
        d = cx.code.types[f.type.value].definition
        if len(d.args) != 3 or d.ret.value != void_t or d.args[1].value != order_t:
            continue
        cs = [op for op in f.ops if is_cancel(op)]
        if sum(1 for op in cs if op.df['arg0'].value == 1) == 2 and sum(1 for op in cs if op.df['arg0'].value != 1) == 1:
            hits.append(f)
    if len(hits) != 1:
        raise ValueError(f'steal-cancel: expected 1 completion closure (3 args, 2 own + 1 other cancel), found {len(hits)}')
    sites = [op for op in hits[0].ops if is_cancel(op) and op.df['arg0'].value != 1]
    if len(sites) != 1:
        raise ValueError(f'steal-cancel: expected 1 cancel of another order in the completion closure, found {len(sites)}')
    fid = sites[0].df['fun'].value
    fn = funs[fid]
    fb = FB(cx, [a.value for a in cx.code.types[fn.type.value].definition.args], void_t, fun_type=fn.type.value)
    b = B(fb)
    void = fb.reg(void_t)
    kept = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=kept, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='orig')
    fb.op('JNull', reg=1, offset='orig')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=1)
    fb.op('JNotEq', a=ix, b=b.const('i32', CANCEL), offset='orig')
    fb.op('EnumIndex', dst=ix, value=b.field(0, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY_T), offset='orig')
    sa = b.cast(fb.get(0, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset='orig')
    fac = b.call('logic.ai.AIOrder.get_faction', 0)
    fb.op('JNull', reg=fac, offset='orig')
    te = b.call('logic.ai.AIOrder.getTarget', 0)
    fb.op('JNull', reg=te, offset='orig')
    u0 = b.field(0, 'units')
    fb.op('JNull', reg=u0, offset='orig')
    ords = b.field(b.field(b.field(fac, 'aiController'), 'aiOrders'), 'orders')
    byid, bt, bp, bn, sh = (fb.reg(cx.t('i32')) for _ in range(5))
    sord = fb.reg(order_t)  # the sharing order (`by`), for the keep below
    fb.op('Null', dst=sord)
    for r_ in (byid, bt, bp, bn, sh):
        fb.op('Mov', dst=r_, src=b.const('i32', -1))
    fb.op('Mov', dst=sh, src=b.const('i32', 0))
    fb.op('JNull', reg=ords, offset='sc_log')
    k, j, c = (fb.reg(cx.t('i32')) for _ in range(3))
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head('sc_lo')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='sc_log')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', 'sc_lo')
    fb.op('JEq', a=o, b=0, offset='sc_lo')
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset='sc_lo')
    fb.op('Mov', dst=c, src=b.const('i32', 0))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('sc_lj')
    fb.op('JSGte', a=j, b=b.field(u0, 'length'), offset='sc_cnt')
    uj = b.call('hl.types.ArrayObj.getDyn', u0, j)
    fb.op('Incr', dst=j)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ou, uj), offset='sc_lj')
    fb.op('Incr', dst=c)
    fb.op('JAlways', offset='sc_lj')
    fb.label('sc_cnt')
    fb.op('JSLte', a=c, b=b.const('i32', 0), offset='sc_lo')  # shares none: the next older order
    fb.op('Mov', dst=sh, src=c)
    fb.op('Mov', dst=sord, src=o)
    fb.op('Mov', dst=byid, src=b.cast(fb.get(o, '__uid'), 'i32'))
    fb.op('EnumIndex', dst=bt, value=b.field(o, 'type'))
    fb.op('Mov', dst=bp, src=b.field(o, 'priority'))
    fb.op('Mov', dst=bn, src=b.field(ou, 'length'))
    fb.label('sc_log')
    _log_ev(fb, b, cx, helpers, 'ocan', [('f', fb.get(fac, 'kind')), ('oid', fb.get(0, '__uid')), ('sa', sa),
                                         ('ph', fb.dyn(b.field(0, 'phase'))), ('n', fb.dyn(b.field(u0, 'length'))),
                                         ('tgt', te), ('by', fb.dyn(byid)), ('bt', fb.dyn(bt)), ('bp', fb.dyn(bp)),
                                         ('bn', fb.dyn(bn)), ('sh', fb.dyn(sh))])
    vanilla_gate(fb, b, fac, 'orig')  # rules/vgate.py: vanilla cancels as usual after the `ocan` observer row
    # keep (as take-keep above, the other path of the same cancel): a siege of at least KEEP_MIN armies before Action that loses
    # at most 1 / KEEP_SHARE of them to the completing order gives up the shared armies and goes on, instead of the whole order
    # cancelled for one shared army (match 140258: Harkonnen's 13-army Annex of Tuoin walked 83 s, `ocan` sh 1 by a Defense of 4)
    fb.op('JSLt', a=byid, b=b.const('i32', 0), offset='orig')
    scph = b.field(0, 'phase')
    fb.op('JSLt', a=scph, b=b.const('i32', PREPARATION), offset='orig')  # ph < 2 (Planning/Paused): async pathfinders still hold pre-unlink units
    fb.op('JSGte', a=scph, b=b.const('i32', ACTION), offset='orig')
    kn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kn, src=b.field(u0, 'length'))
    fb.op('JSLt', a=kn, b=b.const('i32', KEEP_MIN), offset='orig')
    kq, kr = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Sub', dst=kq, a=kn, b=sh)
    fb.op('Mul', dst=kq, a=kq, b=b.const('i32', KEEP_SHARE))
    fb.op('Mul', dst=kr, a=kn, b=b.const('i32', KEEP_SHARE - 1))
    fb.op('JSLt', a=kq, b=kr, offset='orig')
    sou = b.field(sord, 'units')
    fb.op('JNull', reg=sou, offset='orig')
    b.loop_head('sc_k')  # backwards: the removal shifts the tail
    fb.op('JSLte', a=kn, b=b.const('i32', 0), offset='sc_kd')
    fb.op('Sub', dst=kn, a=kn, b=b.const('i32', 1))
    ku = b.cast(b.call('hl.types.ArrayObj.getDyn', u0, kn), 'ent.Unit')
    fb.op('JNull', reg=ku, offset='sc_k')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', sou, fb.dyn(ku)), offset='sc_k')
    _unlink_army(fb, b, cx, 0, ku)
    fb.op('JAlways', offset='sc_k')
    fb.label('sc_kd')
    fb.op('Bool', dst=kept, value=True)
    fb.label('orig')
    fb.end_try(guard)
    fb.op('JTrue', cond=kept, offset='sc_ret')
    fb.op('Call2', dst=void, fun=fid, arg0=0, arg1=1)
    fb.label('sc_ret')
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    for op in sites:
        op.df['fun'].value = w
    return {'steal-cancel': len(sites)}


def build_order_keep(cx, helpers, new_ids):
    """Redirect the removeUnits call in checkOrderTerminations' closure (f40838 in hlboot: found as the only function
    calling it alongside Unit.isDead and the Shuttle ability check) to the wrapper (see module doc)."""
    ru = cx.fn('logic.ai.AIOrder.removeUnits')
    rid = ru.findex.value
    rft = cx.code.types[ru.type.value].definition
    isdead = cx.fn('ent.Entity.isDead').findex.value
    sites = []
    for f in cx.code.functions:
        ops = f.ops
        calls = {op.df['fun'].value for op in ops if op.op.startswith('Call') and op.df.get('fun') is not None}
        if rid in calls and isdead in calls:
            sites += [op for op in ops if op.op.startswith('Call') and op.df.get('fun') is not None
                      and op.df['fun'].value == rid]
    if len(sites) != 1:
        raise ValueError(f'order-keep: expected 1 removeUnits call next to isDead, found {len(sites)}')
    fb = FB(cx, [a.value for a in rft.args], rft.ret.value, fun_type=ru.type.value)
    b = B(fb)
    res = fb.reg(rft.ret.value)
    kept = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=kept, value=False)
    ue = fb.reg(cx.t('ent.Entity'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='orig')
    fb.op('JNull', reg=1, offset='orig')
    rn = b.field(1, 'length')
    fb.op('JSLte', a=rn, b=b.const('i32', 0), offset='orig')
    ou = b.field(0, 'units')
    fb.op('JNull', reg=ou, offset='orig')
    n0 = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n0, src=b.field(ou, 'length'))
    ph = b.field(0, 'phase')
    # log every removed unit; count those still in the order
    i, inn = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    fb.op('Mov', dst=inn, src=b.const('i32', 0))
    b.loop_head('lg')
    fb.op('JSGte', a=i, b=rn, offset='lgd')
    u = b.cast(b.call('hl.types.ArrayObj.getDyn', 1, i), 'ent.Unit')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=u, offset='lg')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ou, fb.dyn(u)), offset='lg')
    fb.op('Incr', dst=inn)
    fb.op('Mov', dst=ue, src=u)
    fb.op('JSGt', a=b.call('ent.Entity.get_lifeRatio', ue), b=b.const('f64', 0), offset='lg')  # expired temporary: alive, no `odead`
    # killer: the first opponent in the victim's combatInfos (what Entity.killedBy walks), if not yet cleared
    kil = fb.reg(cx.t('ent.Entity'))
    nci = fb.reg(cx.t('i32'))
    fb.op('Null', dst=kil)
    fb.op('Mov', dst=nci, src=b.const('i32', 0))
    cis = b.field(ue, 'combatInfos')
    fb.op('JNull', reg=cis, offset='odk')
    fb.op('Mov', dst=nci, src=b.field(cis, 'length'))
    fb.op('JSLte', a=nci, b=b.const('i32', 0), offset='odk')
    ci0 = b.call('hl.types.ArrayObj.getDyn', cis, b.const('i32', 0))
    fb.op('Mov', dst=kil, src=b.cast(fb.get(ci0, 'opponent'), 'ent.Entity'))
    fb.label('odk')
    # distance to the owner's nearest active main base (1 << 30: none)
    own = b.call('ent.Entity.get_owner', ue)
    odb = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=odb, src=b.const('f64', 1 << 30))
    fb.op('JNull', reg=own, offset='odbd')
    fb.op('Mov', dst=odb, src=_base_dist(fb, b, ue, own))
    fb.label('odbd')
    # life before the death: the retreat wrapper's last sample of this army (map `alr`, heal/retreat.py); -1 = none
    lrv = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=lrv, src=b.const('f64', -1))
    lrm = _global_map(fb, b, cx, 'alr')
    lrg = b.call('haxe.ds.ObjectMap.get', lrm, fb.dyn(ue))
    fb.op('JNull', reg=lrg, offset='odlr')
    fb.op('SafeCast', dst=lrv, src=lrg)
    b.call('haxe.ds.ObjectMap.remove', lrm, fb.dyn(ue))
    fb.label('odlr')
    _log_ev(fb, b, cx, helpers, 'odead', [('f', fb.get(b.call('ent.Entity.get_owner', ue), 'kind')), ('a', ue),
                                          ('tgt', b.cast(fb.dyn(b.call('logic.ai.AIOrder.getTarget', 0)), 'ent.Entity')),
                                          ('hp%', b.call('ent.Entity.get_lifeRatio', ue)), ('lr%', lrv), ('ph', fb.dyn(ph)),
                                          ('n', fb.dyn(n0)), ('oid', fb.get(0, '__uid')), ('kl', kil),
                                          ('ci', fb.dyn(nci)), ('db', fb.dyn(odb))])
    fb.op('JAlways', offset='lg')
    fb.label('lgd')
    # keep: our Military or Defense/Resupply/Patrol order after Planning and before Action with armies left
    fb.op('JSLt', a=ph, b=b.const('i32', PREPARATION), offset='orig')  # ph < 2 (Planning/Paused): async pathfinders still hold pre-unlink units
    fb.op('JSGte', a=ph, b=b.const('i32', ACTION), offset='orig')
    left = fb.reg(cx.t('i32'))
    fb.op('Sub', dst=left, a=n0, b=inn)
    fb.op('JSLte', a=left, b=b.const('i32', 0), offset='orig')
    fb.op('JSLte', a=inn, b=b.const('i32', 0), offset='orig')  # nothing of ours to remove: vanilla (no-op)
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=b.field(0, 'type'))
    for oty in (DEFENSE, RESUPPLY, PATROL):
        fb.op('JEq', a=ix, b=b.const('i32', oty), offset='ok_lite')
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY_T), offset='orig')
    fb.op('JSLt', a=n0, b=b.const('i32', KEEP_MIN), offset='orig')
    q = fb.reg(cx.t('i32'))
    fb.op('Mul', dst=q, a=inn, b=b.const('i32', KEEP_SHARE))
    fb.op('JSGt', a=q, b=n0, offset='orig')
    fb.op('JAlways', offset='ok_rm')
    fb.label('ok_lite')
    fb.op('JSLt', a=n0, b=b.const('i32', 2), offset='orig')
    fb.label('ok_rm')
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('rm')
    fb.op('JSGte', a=i, b=rn, offset='rmd')
    u2 = b.cast(b.call('hl.types.ArrayObj.getDyn', 1, i), 'ent.Unit')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=u2, offset='rm')
    _unlink_army(fb, b, cx, 0, u2)
    fb.op('JAlways', offset='rm')
    fb.label('rmd')
    fb.op('Bool', dst=kept, value=True)
    _log_ev(fb, b, cx, helpers, 'okeep', [('f', fb.get(b.call('ent.Entity.get_owner', ue), 'kind')), ('n', fb.dyn(left)),
                                          ('ph', fb.dyn(ph))])
    fb.label('orig')
    fb.end_try(guard)
    fb.op('JFalse', cond=kept, offset='van')
    fb.op('Bool', dst=res, value=True)
    fb.op('Ret', ret=res)
    fb.label('van')
    fb.op('Call2', dst=res, fun=rid, arg0=0, arg1=1)
    fb.op('Ret', ret=res)
    w = fb.build()
    gate_site(cx, sites[0], w, new_ids, 0, ('orders', 'controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'order-keep': 1}


def build_take_keep(cx, helpers, new_ids):
    """Redirect AIOrder.removeUnit in AIOrders.addOrder and AIOrders.removeUnitFromOrders (see module doc)."""
    ru = cx.fn('logic.ai.AIOrder.removeUnit')
    rid = ru.findex.value
    rft = cx.code.types[ru.type.value].definition
    sites = []
    for caller in ('logic.ai.AIOrders.addOrder', 'logic.ai.AIOrders.removeUnitFromOrders'):
        hit = [op for op in cx.fn(caller).ops if op.op.startswith('Call') and op.df.get('fun') is not None
               and op.df['fun'].value == rid]
        if len(hit) != 1:
            raise ValueError(f'take-keep: expected 1 removeUnit call in {caller}, found {len(hit)}')
        sites += hit
    fb = FB(cx, [a.value for a in rft.args], rft.ret.value, fun_type=ru.type.value)
    b = B(fb)
    res = fb.reg(rft.ret.value)
    kept, pulled = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=kept, value=False)
    fb.op('Bool', dst=pulled, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='orig')
    fb.op('JNull', reg=1, offset='orig')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=b.field(0, 'type'))
    # a Defense / Resupply / Patrol order that loses one of several armies to another order (vanilla addOrder's steal scan
    # takes the first contained unit per order) keeps the rest: removeUnit would cancel it before Action and send its other
    # armies back to idle (Resupply(1,1) retreats, Defense, Patrol: 85 such cancels in match 151125). The last army ends it
    for oty in (DEFENSE, RESUPPLY, PATROL):
        fb.op('JEq', a=ix, b=b.const('i32', oty), offset='lite')
    fb.op('JAlways', offset='milq')
    fb.label('lite')
    lph = b.field(0, 'phase')
    fb.op('JSLt', a=lph, b=b.const('i32', PREPARATION), offset='orig')  # ph < 2 (Planning/Paused): async pathfinders still hold pre-unlink units
    fb.op('JSGte', a=lph, b=b.const('i32', ACTION), offset='orig')
    lou = b.field(0, 'units')
    fb.op('JNull', reg=lou, offset='orig')
    fb.op('JSLt', a=b.field(lou, 'length'), b=b.const('i32', 2), offset='orig')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', lou, fb.dyn(1)), offset='orig')
    _unlink_army(fb, b, cx, 0, 1)
    fb.op('Bool', dst=kept, value=True)
    lue = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=lue, src=1)
    _log_ev(fb, b, cx, helpers, 'tkeep', [('f', fb.get(b.call('ent.Entity.get_owner', lue), 'kind')), ('a', lue),
                                          ('n', fb.dyn(b.field(lou, 'length'))), ('ph', fb.dyn(lph))])
    fb.op('JAlways', offset='orig')
    fb.label('milq')
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY_T), offset='orig')
    ph = b.field(0, 'phase')
    fb.op('JSLt', a=ph, b=b.const('i32', PREPARATION), offset='orig')  # ph < 2 (Planning/Paused): async pathfinders still hold pre-unlink units
    fb.op('JSGte', a=ph, b=b.const('i32', ACTION), offset='orig')
    ou = b.field(0, 'units')
    fb.op('JNull', reg=ou, offset='orig')
    n0 = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n0, src=b.field(ou, 'length'))
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ou, fb.dyn(1)), offset='orig')
    tt = b.field(0, 'targetType')
    fb.op('JNull', reg=tt, offset='pl_no')
    fb.op('EnumIndex', dst=ix, value=tt)
    fb.op('JNotEq', a=ix, b=b.const('i32', T_STRUCT), offset='pl_no')
    fb.op('Bool', dst=pulled, value=True)  # a siege before Action losing one of its armies to another order
    fb.label('pl_no')
    # the size when first trimmed (map tk0): never below (1 - 1/KEEP_SHARE) of it, never below KEEP_MIN - 1
    mp = _global_map(fb, b, cx, 'tk0')
    od = fb.dyn(0)
    base = fb.reg(cx.t('i32'))
    bv = b.call('haxe.ds.ObjectMap.get', mp, od)
    fb.op('JNotNull', reg=bv, offset='hasb')
    fb.op('JSLt', a=n0, b=b.const('i32', KEEP_MIN), offset='orig')
    fb.op('Mov', dst=base, src=n0)
    b.call('haxe.ds.ObjectMap.set', mp, od, fb.dyn(base))
    fb.op('JAlways', offset='cut')
    fb.label('hasb')
    fb.op('SafeCast', dst=base, src=bv)
    fb.label('cut')
    left = fb.reg(cx.t('i32'))
    fb.op('Sub', dst=left, a=n0, b=b.const('i32', 1))
    fb.op('JSLt', a=left, b=b.const('i32', KEEP_MIN - 1), offset='orig')
    q, r = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mul', dst=q, a=left, b=b.const('i32', KEEP_SHARE))  # left / base >= (KEEP_SHARE - 1) / KEEP_SHARE
    fb.op('Mul', dst=r, a=base, b=b.const('i32', KEEP_SHARE - 1))
    fb.op('JSLt', a=q, b=r, offset='orig')
    _unlink_army(fb, b, cx, 0, 1)
    fb.op('Bool', dst=kept, value=True)
    ue = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ue, src=1)
    _log_ev(fb, b, cx, helpers, 'tkeep', [('f', fb.get(b.call('ent.Entity.get_owner', ue), 'kind')), ('a', ue), ('n', fb.dyn(left)),
                                          ('ph', fb.dyn(ph))])
    fb.label('orig')
    fb.end_try(guard)
    fb.op('JFalse', cond=kept, offset='van')
    fb.op('Bool', dst=res, value=True)
    fb.op('Ret', ret=res)
    fb.label('van')
    # not kept: vanilla cancels the siege. Busy elsewhere (map `tkc` faction -> now): no new siege target for
    # TK_BLOCK (rules/annex.py); Harkonnen relaunched Annexes of Marlat / Tabwahad 12 x in 13 min, each cancelled within
    # 2-40 s when a Defense took one of its 2-9 armies (match 2026-10-24 04:24)
    g2 = fb.try_()
    fb.op('JFalse', cond=pulled, offset='pl_end')
    pfac = b.field(b.field(b.field(0, 'orders'), 'controller'), 'owner')
    fb.op('JNull', reg=pfac, offset='pl_end')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'tkc'), fb.dyn(pfac), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.label('pl_end')
    fb.end_try(g2)
    fb.op('Call2', dst=res, fun=rid, arg0=0, arg1=1)
    fb.op('Ret', ret=res)
    w = fb.build()
    for op in sites:
        gate_site(cx, op, w, new_ids, 0, ('orders', 'controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'take-keep': len(sites), **_build_inv_protect(cx, helpers, new_ids),
            **build_defaf_fix(cx, helpers, new_ids), **build_shuttle_hold(cx, helpers, new_ids)}


def _inv_enum(cx):
    """Constructor index of `logic.ai.AIOrderType.Investigate` (resolved by name across boots)."""
    for t in cx.code.types:
        try:
            d = t.definition
            if d.name.resolve(cx.code) == 'logic.ai.AIOrderType' and getattr(d, 'constructs', None):
                return [c.name.resolve(cx.code) for c in d.constructs].index('Investigate')
        except (AttributeError, ValueError, IndexError):
            continue
    raise ValueError('inv-protect: logic.ai.AIOrderType.Investigate not found')


def _own_mb_under_siege(fb, b, cx, fac, yes):
    """Jump to `yes` only when one of `fac`'s active main bases is literally under siege
    (`siege.isUnderSiege == True`, never mere `sgnear` proximity)."""
    u = _uid('mbsg')
    mbs = b.field(fac, 'mainBases')
    k, seen = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=seen, src=b.const('i32', 0))
    fb.op('JNull', reg=mbs, offset=u + 'f')
    b.loop_head(u + 'l')
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=u + 'f')
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ms, offset=u + 'l')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms), offset=u + 'l')
    fb.op('Incr', dst=seen)
    sg = b.field(ms, 'siege')
    fb.op('JNull', reg=sg, offset=u + 'l')
    fb.op('JTrue', cond=b.field(sg, 'isUnderSiege'), offset=yes)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'f')
    fb.op('JSGt', a=seen, b=b.const('i32', 0), offset=u + 'n')
    mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb, offset=u + 'n')
    sg2 = b.field(mb, 'siege')
    fb.op('JNull', reg=sg2, offset=u + 'n')
    fb.op('JTrue', cond=b.field(sg2, 'isUnderSiege'), offset=yes)
    fb.label(u + 'n')


def _inv_protect_wrapper(cx, helpers, ft, fun_type, inner, tag, inv_i):
    """Wrap an `AIUnits.getUnits` call site so living units currently executing a protected `Investigate` order
    (`phase >= ENGAGE` or an assassination against `fac` is detected) cannot be stolen by Defense (including Main Base /
    `sgnear` prio-10 picks), Military, Discovery, or Patrol — unless `tag == 'defense'` at priority >= 10 AND our own
    Main Base is literally under siege (`siege.isUnderSiege`). Leaves `AIOrder.stop` (`build_inv_recover`,
    `checkOrderTerminations`) untouched."""
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=fun_type)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Call2', dst=res, fun=inner, arg0=0, arg1=1)  # inner (pick-life / vanilla) first, outside any trap
    guard = fb.try_()
    zi, one = b.const('i32', 0), b.const('i32', 1)
    fb.op('JNull', reg=res, offset='end')
    fb.op('JSLte', a=b.field(res, 'length'), b=zi, offset='end')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='end')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    aio = b.field(ctrl, 'aiOrders')
    fb.op('JNull', reg=aio, offset='end')
    ords = b.field(aio, 'orders')
    fb.op('JNull', reg=ords, offset='end')
    if tag == 'defense':
        prio = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=prio, src=zi)
        pv, _ = _vfield(fb, b, 1, 'priority')
        if fb.regs[pv] == cx.t('i32'):
            fb.op('Mov', dst=prio, src=pv)
        else:  # Null<Int>
            fb.op('JNull', reg=pv, offset='ip_pd')
            fb.op('SafeCast', dst=prio, src=fb.dyn(pv))
            fb.label('ip_pd')
        fb.op('JSLt', a=prio, b=b.const('i32', 10), offset='ip_go')
        _own_mb_under_siege(fb, b, cx, fac, 'end')
        fb.label('ip_go')
    k, j, ix, nu, iph = (fb.reg(cx.t('i32')) for _ in range(5))
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head('ip_o')
    fb.op('JSLte', a=k, b=zi, offset='end')
    fb.op('Sub', dst=k, a=k, b=one)
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', 'ip_o')
    ot = b.field(o, 'type')
    fb.op('JNull', reg=ot, offset='ip_o')
    fb.op('EnumIndex', dst=ix, value=ot)
    fb.op('JNotEq', a=ix, b=b.const('i32', inv_i), offset='ip_o')
    fb.op('Mov', dst=iph, src=b.field(o, 'phase'))
    fb.op('JSGte', a=iph, b=b.const('i32', ENGAGE), offset='ip_p')
    _assassination(fb, b, fac, 'ip_o')
    fb.label('ip_p')
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset='ip_o')
    fb.op('Mov', dst=nu, src=b.field(ou, 'length'))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('ip_u')
    fb.op('JSGte', a=j, b=nu, offset='ip_o')
    u = b.as_a(b.call('hl.types.ArrayObj.getDyn', ou, j), 'ent.Entity', 'ip_un')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', u), offset='ip_un')
    ud = fb.dyn(u)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', res, ud), offset='ip_un')
    b.call('hl.types.ArrayObj.remove', res, ud)
    _throttle(fb, b, cx, 'invprot', u, 10, 'ip_un')
    _log_ev(fb, b, cx, helpers, 'invprot', [('f', fb.get(fac, 'kind')), ('a', u),
                                           ('src', tag), ('ph', fb.dyn(iph))])
    fb.label('ip_un')
    fb.op('Incr', dst=j)
    fb.op('JAlways', offset='ip_u')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def _build_inv_protect(cx, helpers, new_ids):
    """Protect active `Investigate` units at every combat/world `AIUnits.getUnits` site (stacks cleanly on `pick-life`,
    gated via `gate_site` so `VANILLA_FACTIONS` keep vanilla's calls), and guard `Resupply` units from `Investigate`."""
    gu = cx.fn('logic.ai.AIUnits.getUnits')
    inv_i = _inv_enum(cx)
    rh_fn = _get_resup_healing_fn(cx, new_ids)
    ftypes = {f.findex.value: f.type.value for f in cx.code.functions}
    ft = cx.code.types[gu.type.value].definition
    n = 0
    wrappers = {}
    for caller, want, tag in (('logic.ai.AIMilitary.checkStructures', 1, 'defense'),
                              ('logic.ai.AIMilitary.tryArmyAction', 1, 'siege'),
                              ('logic.ai.AIController.checkWorldEvents', 2, 'discovery'),
                              ('logic.ai.AIMilitary.checkPatrols', 1, 'patrol')):
        sites = [op for op in cx.fn(caller).ops if op.op.startswith('Call') and op.df.get('fun') is not None
                 and ftypes.get(op.df['fun'].value) == gu.type.value]
        if len(sites) != want:
            raise ValueError(f'inv-protect: expected {want} getUnits calls in {caller}, found {len(sites)}')
        for op in sites:
            key = (op.df['fun'].value, tag)
            if key not in wrappers:
                wrappers[key] = _inv_protect_wrapper(cx, helpers, ft, gu.type.value, op.df['fun'].value, tag, inv_i)
                new_ids.add(wrappers[key])
            gate_site(cx, op, wrappers[key], new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
            n += 1
    inv_sites = [op for op in cx.fn('logic.ai.Spying.checkInvestigateVillages').ops
                 if op.op.startswith('Call') and op.df.get('fun') is not None
                 and ftypes.get(op.df['fun'].value) == gu.type.value]
    for op in inv_sites:
        w = _inv_resup_getunits_wrapper(cx, helpers, ft, gu.type.value, op.df['fun'].value, rh_fn)
        new_ids.add(w)
        gate_site(cx, op, w, new_ids, 0, ('controller', 'owner'))
        n += 1
    return {'inv-protect': n}


def build_term_probe(cx, helpers, new_ids):
    """Diagnostics for orders cancelled right after start (`stop src <none>`, Preparation, 0.04-1 s: Fremen's 14-army
    hunts on Atreides' stack at Gunbu, every 40 s from 45:50). checkOrderTerminations' closure cancels on a removed
    Group target or on a refused `Shuttle` path step (checkUseAbilityOn Invalid / BlockedBy); this wraps its
    checkUseAbilityOn calls and logs `oterm` (ab, r) when the result isn't Success, at most once per 2 s per
    AbilityManager. A cancel with no `oterm` row at that time = the Group branch."""
    cu = cx.fn('logic.faction.AbilityManager.checkUseAbilityOn')
    cid = cu.findex.value
    cft = cx.code.types[cu.type.value].definition
    ru = cx.fn('logic.ai.AIOrder.removeUnits').findex.value
    isdead = cx.fn('ent.Entity.isDead').findex.value
    sites = []
    for f in cx.code.functions:
        calls = [op for op in f.ops if op.op.startswith('Call') and op.df.get('fun') is not None]
        ids = {op.df['fun'].value for op in calls}
        if ru in ids and isdead in ids:
            sites += [op for op in calls if op.df['fun'].value == cid]
    if not sites:
        raise ValueError('term-probe: no checkUseAbilityOn call next to removeUnits / isDead')
    args = [a.value for a in cft.args]
    fb = FB(cx, args, cft.ret.value, fun_type=cu.type.value)
    b = B(fb)
    res = fb.reg(cft.ret.value)
    fb.op('CallN', dst=res, fun=cid, args=list(range(len(args))))  # vanilla first, outside the trap
    names = [c.name.resolve(cx.code) for c in cx.code.types[cft.ret.value].definition.constructs]
    idx = fb.reg(cx.t('i32'))
    guard = fb.try_()
    fb.op('EnumIndex', dst=idx, value=res)
    fb.op('JEq', a=idx, b=b.const('i32', names.index('Success')), offset='done')
    _throttle(fb, b, cx, 'oterm', 0, 2, 'skeep')
    _log_ev(fb, b, cx, helpers, 'oterm', [('ab', fb.dyn(1)), ('r', fb.dyn(res))])
    fb.label('skeep')
    # shuttle keep: the closure cancels the whole order when one army's Shuttle step is refused Invalid / BlockedBy
    # (Harkonnen's 12-army Annex of Qaf-fir, in Action at 2.1:1, cancelled at 10:33 for one straggler's ornithopter):
    # that army's step becomes a Walk step (vanilla's own fallback for a refused Shuttle in Regroup) and the check
    # reads Success. Logs `skeep` (a, r)
    fb.op('JEq', a=idx, b=b.const('i32', names.index('Invalid')), offset='sk1')
    fb.op('JNotEq', a=idx, b=b.const('i32', names.index('BlockedBy')), offset='done')
    fb.label('sk1')
    fb.op('JNull', reg=1, offset='done')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('Shuttle'))), b=b.const('i32', 0), offset='done')
    srcd = fb.get(2, 'src')
    fb.op('JNull', reg=srcd, offset='done')
    dt = b.cast(srcd, 'DisplayTarget')
    fb.op('JNull', reg=dt, offset='done')
    dix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=dix, value=dt)
    fb.op('JNotEq', a=dix, b=b.const('i32', 3), offset='done')  # DisplayTarget Unit(u) (deploy.UNIT_TGT)
    su = fb.reg(cx.t('ent.Unit'))
    fb.op('EnumField', dst=su, value=dt, construct=3, field=0)
    fb.op('JNull', reg=su, offset='done')
    sue = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=sue, src=su)
    sfac = b.call('ent.Entity.get_owner', sue)
    fb.op('JNull', reg=sfac, offset='done')
    vanilla_gate(fb, b, sfac, 'done')  # a vanilla faction keeps vanilla's refused step (no Walk, no Success)
    so = fb.reg(cx.t('logic.ai.AIOrder'))
    _order_of(fb, b, cx, sfac, sue, so, 'done')
    from rules.stage import _virtual, _vidx
    path_t = _virtual(cx, 'logic.ai.AIOrders.checkRegroupOrder', ['current', 'steps'])
    step_t = _virtual(cx, 'logic.ai.AIOrders.checkRegroupOrder', ['from', 'mode', 'sync', 'to'])
    cur_i, cur_t = _vidx(cx, path_t, 'current')
    steps_i, steps_t = _vidx(cx, path_t, 'steps')
    mode_i, mode_t = _vidx(cx, step_t, 'mode')
    to_i, pt_t = _vidx(cx, step_t, 'to')
    x_i, _ = _vidx(cx, pt_t, 'x')
    y_i, _ = _vidx(cx, pt_t, 'y')
    sh_unsafe = _shuttle_unsafe_fn(cx, helpers, new_ids)
    ups = b.field(so, 'unitPaths')
    fb.op('JNull', reg=ups, offset='done')
    pv = b.call('haxe.ds.ObjectMap.get', ups, fb.dyn(su))
    fb.op('JNull', reg=pv, offset='done')
    path, step, steps = fb.reg(path_t), fb.reg(step_t), fb.reg(steps_t)
    ci, cur = fb.reg(cur_t), fb.reg(cx.t('i32'))
    fb.op('ToVirtual', dst=path, src=pv)
    fb.op('Field', dst=steps, obj=path, field=steps_i)
    fb.op('JNull', reg=steps, offset='done')
    fb.op('Field', dst=ci, obj=path, field=cur_i)
    fb.op('Mov', dst=cur, src=ci)
    fb.op('JSGte', a=cur, b=b.field(steps, 'length'), offset='done')
    sv = b.call('hl.types.ArrayObj.getDyn', steps, cur)
    fb.op('JNull', reg=sv, offset='done')
    fb.op('ToVirtual', dst=step, src=sv)
    # Non-shuttleable units (e.g. C_LazaTiger, C_Frigate): never downgrade to a hostile/long-distance (>450u) or
    # Patrol/Discovery foot walk, and never pull a deployed mobile Airfield (`C_Frigate_Deployed` or fresh `shpaf`
    # lock) into a Walk move (auto-undeploy loop); remove the unit from the order instead so remaining armies proceed.
    from rules.shipbrain import SHIP_AF_LOCK_MAP, SHIP_RET_TTL
    sa = b.as_a(su, 'ent.Army', 'sk_w')
    fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', su), offset='sk_drop')
    sk_age = fb.reg(cx.t('f64'))
    sk_now = b.field(_state(fb, b, cx), 'time')
    _age(fb, b, cx, _global_map(fb, b, cx, SHIP_AF_LOCK_MAP), sa, sk_now, 'sk_chk_to', dst=sk_age)
    fb.op('JSLt', a=sk_age, b=b.const('f64', SHIP_RET_TTL), offset='sk_drop')
    fb.label('sk_chk_to')
    sto = fb.reg(pt_t)
    fb.op('Field', dst=sto, obj=step, field=to_i)
    fb.op('JNull', reg=sto, offset='sk_w')
    stx, sty = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Field', dst=stx, obj=sto, field=x_i)
    fb.op('Field', dst=sty, obj=sto, field=y_i)
    sbad = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=sbad, fun=sh_unsafe, args=[sfac, sa, so, stx, sty])
    fb.op('JFalse', cond=sbad, offset='sk_w')
    fb.label('sk_drop')
    fb.op('JSLt', a=b.field(so, 'phase'), b=b.const('i32', PREPARATION), offset='done')
    _take_army(fb, b, cx, so, sa)
    _throttle(fb, b, cx, 'shdropl', sa, 10, 'skok')
    _log_ev(fb, b, cx, helpers, 'shdrop', [('f', fb.get(sfac, 'kind')), ('a', sue), ('r', fb.dyn(res))])
    fb.op('JAlways', offset='skok')
    fb.label('sk_w')
    walk = fb.reg(mode_t)
    fb.op('MakeEnum', dst=walk, construct=0, args=[])
    fb.op('SetField', obj=step, field=mode_i, src=walk)
    _throttle(fb, b, cx, 'skeep', sue, 10, 'skok')
    _log_ev(fb, b, cx, helpers, 'skeep', [('f', fb.get(sfac, 'kind')), ('a', sue), ('r', fb.dyn(res))])
    fb.label('skok')
    fb.op('MakeEnum', dst=res, construct=names.index('Success'), args=[])
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    for op in sites:
        op.df['fun'].value = w
    new_ids.add(w)
    return {'term-probe': len(sites)}


def build_empty_resupply(cx, helpers, new_ids):
    """empty-resupply: the fight retreat in unitMicroManagement drops armies without safe regen or already in a
    Resupply order, then calls addOrder(Resupply(1,1), units) even with none left, every tick the retreat holds
    (REVERSING "Fight retreat order spam": 1194 of 2052 Resupply orders in match 2026-10-04 19:14 had n 0). The call
    goes through a wrapper returning null for an empty list (the result is unused; forceFlee is set from its own
    copy of the units); otherwise the original call."""
    add = cx.fn('logic.ai.AIOrders.addOrder')
    ids = {add.findex.value, helpers.get('addOrder', add.findex.value)}
    sites = [op for op in cx.fn('logic.ai.AIUnits.unitMicroManagement').ops
             if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value in ids]
    if len(sites) != 1:
        raise ValueError(f'empty-resupply: expected 1 addOrder call in unitMicroManagement, found {len(sites)}')
    at = cx.code.types[add.type.value].definition
    fb = FB(cx, [a.value for a in at.args], at.ret.value, fun_type=add.type.value)
    b = B(fb)
    res = fb.reg(at.ret.value)
    fb.op('Null', dst=res)
    zi, one = b.const('i32', 0), b.const('i32', 1)
    i = fb.reg(cx.t('i32'))
    mode = fb.reg(cx.t('i32'))  # 1 = vanilla's call (the start value, so also on an error), 0 = nothing, 2 = release only
    fb.op('Mov', dst=mode, src=one)
    guard = fb.try_()  # our decision, its logs and the busy scan; the call itself stays outside
    fb.op('JNull', reg=3, offset='skip')
    fb.op('JSLte', a=b.field(3, 'length'), b=zi, offset='skip')
    # full: every army at full life and supply, so Resupply(1,1) ends Success in Waiting and the retreat re-asks
    # next tick (Harkonnen -> Kultah x157 every 0.15 s after `disengage` at Larfir, match 2026-10-05 04:38)
    fb.op('Mov', dst=i, src=b.field(3, 'length'))
    full = _ratio(fb, b, 1)
    b.loop_head('fl')
    fb.op('JSLte', a=i, b=zi, offset='full')
    fb.op('Sub', dst=i, a=i, b=one)
    a = b.as_a(b.call('hl.types.ArrayObj.getDyn', 3, i), 'ent.Army', 'go')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=full, offset='go')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', a), offset='fl')
    fb.op('JSLt', a=b.call('ent.Army.get_supply', a), b=b.call('ent.Army.get_maxSupply', a), offset='go')
    fb.op('JAlways', offset='fl')
    fb.label('full')
    _throttle(fb, b, cx, 'rsfull', 0, 30, 'skip')
    _log_ev(fb, b, cx, helpers, 'rsfull', [('a', a), ('n', b.field(3, 'length'))])
    fb.op('JAlways', offset='skip')
    fb.label('go')
    # no slot beside the target (common._slot_test_units: vanilla's slot search for these armies finds fewer free cells
    # than armies): the Resupply would die in Waiting with InvalidMoveSlots at once, every ~0.5 s (Fremen -> neutral
    # Sand-mara x24 in 12 s, 37:55-38:06, match 2026-12-16 12:26). The army still flees by micro (forceFlee is set from
    # the retreat's own structure list), so no order is the only change: it leaves its capture as the real retreat does
    rte = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=rte, src=4)
    fb.op('JNull', reg=rte, offset='rd_ok')
    rns = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rns, value=False)
    _slot_test_units(fb, b, cx, 3, rte, rns, 0)  # reg 0 = the addOrder wrapper's AIOrders
    fb.op('JTrue', cond=rns, offset='rd_dead')
    fb.op('JAlways', offset='rd_ok')
    fb.label('rd_dead')
    rdn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rdn, src=b.field(3, 'length'))
    _throttle(fb, b, cx, 'rsnoslot', rte, 30, 'rd_rel')
    _log_ev(fb, b, cx, helpers, 'rsnoslot', [('s', rte), ('n', rdn)])
    fb.label('rd_rel')
    fb.op('JAlways', offset='rd_m')
    fb.label('rd_ok')
    # busy: addOrder returns null when one of the units sits in an order of priority >= p (after taking units out
    # of lower ones): the retreat re-asks every tick and only the ai-log `order` row is written (Harkonnen -> Haltar
    # x90 in one minute, match 2026-10-05 05:22). Skipped when no unit is in a lower order, so nothing changes
    busy, low = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=busy, value=False)
    fb.op('Bool', dst=low, value=False)
    ords = b.field(0, 'orders')
    fb.op('JNull', reg=ords, offset='call')
    k, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head('bo')
    fb.op('JSLte', a=k, b=zi, offset='bdone')
    fb.op('Sub', dst=k, a=k, b=one)
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', 'bo')
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset='bo')
    fb.op('Mov', dst=j, src=b.field(3, 'length'))
    b.loop_head('bu')
    fb.op('JSLte', a=j, b=zi, offset='bo')
    fb.op('Sub', dst=j, a=j, b=one)
    bu = b.call('hl.types.ArrayObj.getDyn', 3, j)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ou, bu), offset='bu')
    fb.op('JSLt', a=b.field(o, 'priority'), b=2, offset='blow')
    fb.op('Bool', dst=busy, value=True)
    fb.op('JAlways', offset='bo')
    fb.label('blow')
    fb.op('Bool', dst=low, value=True)
    fb.op('JAlways', offset='bo')
    fb.label('bdone')
    fb.op('JTrue', cond=low, offset='call')
    fb.op('JFalse', cond=busy, offset='call')
    _throttle(fb, b, cx, 'rsbusy', 0, 30, 'skip')
    _log_ev(fb, b, cx, helpers, 'rsbusy', [('n', b.field(3, 'length'))])
    fb.label('skip')
    fb.op('Mov', dst=mode, src=zi)
    fb.op('JAlways', offset='tdone')
    fb.label('rd_m')
    fb.op('Mov', dst=mode, src=b.const('i32', 2))
    fb.op('JAlways', offset='tdone')
    fb.label('call')
    fb.label('tdone')
    fb.end_try(guard)
    fb.op('JSLte', a=mode, b=zi, offset='end')
    fb.op('JSGt', a=mode, b=one, offset='rd_rel2')
    fb.op('CallN', dst=res, fun=sites[0].df['fun'].value, args=list(range(len(at.args))))
    # the retreat is a safety decision: a capture member in it leaves its capture explicitly (`ownrel` why retreat),
    # so the muster stops sending it back into the lost fight
    fb.op('JNull', reg=res, offset='end')
    fb.label('rd_rel2')  # a dead target's retreat (no order) still leaves its capture
    rg = fb.try_()
    fb.op('Mov', dst=i, src=b.field(3, 'length'))
    b.loop_head('ro')
    fb.op('JSLte', a=i, b=zi, offset='ro_d')
    fb.op('Sub', dst=i, a=i, b=one)
    ra = b.as_a(b.call('hl.types.ArrayObj.getDyn', 3, i), 'ent.Army', 'ro')
    _release_owner(fb, b, cx, helpers, ra, 'retreat', b.const('f64', P_HEAL))
    fb.op('JAlways', offset='ro')
    fb.label('ro_d')
    fb.end_try(rg)
    fb.label('end')
    fb.op('Ret', ret=res)
    w = fb.build()
    gate_site(cx, sites[0], w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'empty-resupply': 1}


def build_noslot_resupply(cx, helpers, new_ids):
    """noslot-resupply: checkUnits sends each army needing supply / life to healingStructures[0] by the safe-heal key;
    a target with no free cell beside it for these armies (common._slot_test_units) can still win when every candidate
    carries a penalty, and its Resupply dies in Waiting with InvalidMoveSlots again (Harkonnen -> neutral sietch
    Aynrekh x40 cancels in Waiting, 16:28-18:29, match 2026-10-05 05:48). The checkUnits addOrder call goes through a
    wrapper returning null for such a target (the army waits for the next check); log `rsnoslot` (s, n) once per
    structure per 30 s. Our check and log sit in a trap: on error vanilla's call runs."""
    add = cx.fn('logic.ai.AIOrders.addOrder')
    ids = {add.findex.value, helpers.get('addOrder', add.findex.value)}
    sites = [op for op in cx.fn('logic.ai.AIUnits.checkUnits').ops
             if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value in ids]
    if len(sites) != 1:
        raise ValueError(f'noslot-resupply: expected 1 addOrder call in checkUnits, found {len(sites)}')
    at = cx.code.types[add.type.value].definition
    fb = FB(cx, [a.value for a in at.args], at.ret.value, fun_type=add.type.value)
    b = B(fb)
    res = fb.reg(at.ret.value)
    fb.op('Null', dst=res)
    dead = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=dead, value=False)
    te = fb.reg(cx.t('ent.Entity'))
    guard = fb.try_()  # our check and log: an error leaves `dead` false, so vanilla's addOrder runs
    fb.op('Mov', dst=te, src=4)
    fb.op('JNull', reg=te, offset='tend')
    fb.op('JNull', reg=3, offset='tend')
    nsl = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=nsl, value=False)
    _slot_test_units(fb, b, cx, 3, te, nsl, 0)  # reg 0 = the addOrder wrapper's AIOrders
    fb.op('JTrue', cond=nsl, offset='dead')
    fb.op('JAlways', offset='tend')
    fb.label('dead')
    fb.op('Bool', dst=dead, value=True)
    _throttle(fb, b, cx, 'rsnoslot', te, 30, 'tend')
    n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    fb.op('JNull', reg=3, offset='lg')
    fb.op('Mov', dst=n, src=b.field(3, 'length'))
    fb.label('lg')
    _log_ev(fb, b, cx, helpers, 'rsnoslot', [('s', te), ('n', n)])
    fb.label('tend')
    fb.end_try(guard)
    fb.op('JTrue', cond=dead, offset='end')
    fb.op('CallN', dst=res, fun=sites[0].df['fun'].value, args=list(range(len(at.args))))
    fb.label('end')
    fb.op('Ret', ret=res)
    w = fb.build()
    gate_site(cx, sites[0], w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'noslot-resupply': 1, **build_inv_resup_add(cx, helpers, new_ids, _inv_enum(cx))}


def build_stop_stamps(cx, helpers, new_ids):
    """Stop stamps: every AIOrder.stop call -> wrapper. A Defense stopped with Cancel in Waiting (phase 1: vanilla's walk
    check, e.g. the supply estimate, refused it at once) stamps its armies in map `dwf` (army -> now; the retreat lock
    keeps them out of Defense picks for DWF_T s). Resupply / Patrol cancels are no longer counted: a destination with
    no free cell beside it is skipped before the order is sent (common._slot_test_units). In a trap; the original stop
    always runs."""
    orig = cx.fn('logic.ai.AIOrder.stop')
    args = [a.value for a in cx.code.types[orig.type.value].definition.args]
    ret = cx.code.types[orig.type.value].definition.ret.value
    fb = FB(cx, args, ret, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ret)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='orig')
    fb.op('JNull', reg=1, offset='orig')
    ri, ti = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=1)
    fb.op('JNotEq', a=ri, b=b.const('i32', CANCEL), offset='orig')
    fb.op('JNotEq', a=b.field(0, 'phase'), b=b.const('i32', 1), offset='orig')
    fb.op('EnumIndex', dst=ti, value=b.field(0, 'type'))
    fb.op('JNotEq', a=ti, b=b.const('i32', DEFENSE), offset='orig')
    # the armies are stamped in map `dwf` (army -> now); the retreat lock keeps them out of Defense picks for DWF_T s
    # (Fremen 47:01 / Atreides 52:33, match 2026-10-04 20:00: re-picked and cancelled every ~0.5 s)
    dwu = b.field(0, 'units')
    fb.op('JNull', reg=dwu, offset='orig')
    dwm = _global_map(fb, b, cx, 'dwf')
    dwt = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dwt, src=b.field(_state(fb, b, cx), 'time'))
    dwi = fb.reg(cx.t('i32'))
    dwa = _army_loop(fb, b, dwu, b.field(dwu, 'length'), dwi, 'dwl', 'orig')
    b.call('haxe.ds.ObjectMap.set', dwm, fb.dyn(dwa), fb.dyn(dwt))
    fb.op('JAlways', offset='dwl')
    fb.label('orig')
    fb.end_try(g)
    fb.op('Call2', dst=res, fun=orig.findex.value, arg0=0, arg1=1)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    # retreat stamp: unitMicroManagement's stop calls are its fight retreat (cancel the fight's related orders): every
    # army of the cancelled order goes into map `fled` (army -> now) before the stop; the retreat lock (heal.py) keeps
    # them out of Defense picks. Vanilla gives Resupply only to safe-regen armies and force-flees the rest (no order;
    # their Flee micro came too late for the lock: Smugglers' 15-army Defense vs Fremen re-picked every 2 s with 11-13
    # armies, 42:03-42:58, match 2026-10-04 21:00)
    def stamp_wrapper(callee):
        fb = FB(cx, args, ret, fun_type=orig.type.value)
        b = B(fb)
        res2 = fb.reg(ret)
        g2 = fb.try_()
        fb.op('JNull', reg=0, offset='rs_go')
        ru = b.field(0, 'units')
        fb.op('JNull', reg=ru, offset='rs_go')
        rnow = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=rnow, src=b.field(_state(fb, b, cx), 'time'))
        rmap = _global_map(fb, b, cx, 'fled')
        ri2 = fb.reg(cx.t('i32'))
        ra = _army_loop(fb, b, ru, b.field(ru, 'length'), ri2, 'rs_l', 'rs_go')
        b.call('haxe.ds.ObjectMap.set', rmap, fb.dyn(ra), fb.dyn(rnow))
        fb.op('JAlways', offset='rs_l')
        fb.label('rs_go')
        fb.end_try(g2)
        # siege memory (rules/tasks.py): a capture of ours (Military order on a structure, in Action) the fight retreat
        # ends marks its target lost like half its armies dead (Atreides pillaged Fremen's Qafrekh 5 x, each retreat in
        # Action with most armies alive, match 2026-10-24 05:08): `sxfail` why retreat
        g3 = fb.try_()
        fb.op('JNull', reg=0, offset='sxr_end')
        sxi = fb.reg(cx.t('i32'))
        fb.op('EnumIndex', dst=sxi, value=b.field(0, 'type'))
        fb.op('JNotEq', a=sxi, b=b.const('i32', MILITARY_T), offset='sxr_end')
        fb.op('JSLt', a=b.field(0, 'phase'), b=b.const('i32', ACTION), offset='sxr_end')
        stt = b.field(0, 'targetType')
        fb.op('JNull', reg=stt, offset='sxr_end')
        fb.op('EnumIndex', dst=sxi, value=stt)
        fb.op('JNotEq', a=sxi, b=b.const('i32', T_STRUCT), offset='sxr_end')
        sxf_ = b.field(b.field(b.field(0, 'orders'), 'controller'), 'owner')
        fb.op('JNull', reg=sxf_, offset='sxr_end')
        sxt_ = b.call('logic.ai.AIOrder.getTarget', 0)
        fb.op('JNull', reg=sxt_, offset='sxr_end')
        b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'sxf', sxf_), fb.dyn(sxt_),
               fb.dyn(b.field(_state(fb, b, cx), 'time')))
        _log_ev(fb, b, cx, helpers, 'sxfail', [('f', fb.get(sxf_, 'kind')), ('s', b.cast(fb.dyn(sxt_), 'ent.Entity')),
                                               ('why', 'retreat'), ('n', fb.dyn(b.field(b.field(0, 'units'), 'length')))])
        fb.label('sxr_end')
        fb.end_try(g3)
        _pay_row(fb, b, cx, helpers, 0, 'retreat')  # a paid capture the fight retreat stops (`apay`)
        fb.op('Call2', dst=res2, fun=callee, arg0=0, arg1=1)  # what the site called (the ai-log wrapper when traced)
        fb.op('Ret', ret=res2)
        return fb.build()
    umm = cx.fn('logic.ai.AIUnits.unitMicroManagement')
    ftypes = {f.findex.value: f.type.value for f in cx.code.functions}
    stamps = {}
    nret = 0
    for op in umm.ops:  # direct, or through the ai-log per-caller wrapper (same signature)
        if (op.op.startswith('Call') and op.df.get('fun') is not None
                and ftypes.get(op.df['fun'].value) == orig.type.value):
            callee = op.df['fun'].value
            if callee not in stamps:
                stamps[callee] = stamp_wrapper(callee)
                new_ids.add(stamps[callee])
            gate_site(cx, op, stamps[callee], new_ids, 0, ('orders', 'controller', 'owner'))  # rules/vgate.py
            nret += 1
    if not nret:
        raise ValueError('retreat-stamp: no AIOrder.stop call in unitMicroManagement')
    nred = 0
    ours = set(new_ids) - helpers.get('log_ids', set())  # our rules' own stops (rsguard, dstop, raid aborts, ...) are no evidence against a target
    for f in cx.code.functions:
        if f.findex.value == w or f.findex.value in stamps.values() or f.findex.value in ours:
            continue
        for op in f.ops:
            if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == orig.findex.value:
                gate_site(cx, op, w, new_ids, 0, ('orders', 'controller', 'owner'))  # rules/vgate.py
                nred += 1
    if nred == 0:
        raise ValueError('stop-stamp: no AIOrder.stop call sites')
    return {'dwf-stamp': nred, 'retreat-stamp': nret}


def fix_shuttle_null(cx):
    """Vanilla null fix in checkOrderTerminations' closure (f41152 in hlboot): its Shuttle-step loop runs over the
    order's unitPaths keys but reads the army as units[idx] (null once idx >= units.length) and looks that up in
    unitPaths, which answered a path for it: `NullCheck a` before `a.hasTransitRequest()` then threw every update
    (Smugglers, match 2026-10-23 23:38: 33147 Null access from 50:00, when the Landsraad resolution's soldiers left
    two of their orders; the throw also stopped every later order of theirs from terminating). In place, same size:
    `NullCheck a` -> `JNull a -> <the loop's continue label>` (where the in-transit test continues)."""
    from crashlink.core import Opcode
    from crashlink.opcodes import opcodes
    htr = cx.fn('ent.Entity.hasTransitRequest').findex.value
    hits = []
    for g in cx.code.functions:
        ops = g.ops
        for i in range(len(ops) - 5):
            a, n, c = ops[i], ops[i + 1], ops[i + 5]
            if (a.op == 'NullCheck' and n.op == 'Call1' and n.df['fun'].value == htr
                    and n.df['arg0'].value == a.df['reg'].value and c.op == 'JAlways' and c.df['offset'].value < 0):
                tgt = i + 5 + 1 + c.df['offset'].value
                if ops[tgt].op == 'Label':
                    hits.append((g, i, tgt))
    if len(hits) != 1:
        raise ValueError(f'shuttle-null: expected 1 NullCheck before hasTransitRequest in a loop, found {len(hits)}')
    g, i, tgt = hits[0]
    j = Opcode('JNull', {})
    for fld, typ in opcodes['JNull'].items():
        j.df[fld] = Opcode.TYPE_MAP[typ]()
    j.df['reg'].value = g.ops[i].df['reg'].value
    j.df['offset'].value = tgt - (i + 1)
    g.ops[i] = j
    return {'shuttle-null': f'f{g.findex.value} op{i} NullCheck -> JNull {tgt - i - 1}'}
