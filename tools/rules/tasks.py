"""Task claims (docs/AI-POLICY.md): every army belongs to at most one task, by priority.

Before this, each rule that took armies had its own lock map (`rallied`, `rlock`, `keepord`, `take-keep`, worm
hold) to keep the others off, and what one lock didn't name, another rule took (vanilla's siege pick taking a
contest's or a capture's army, a rally walk pulled into a Defense). Claims are one shared answer:
- maps `tkp` army -> priority, `tkt` army -> when claimed; a claim older than CLAIM_TTL s has lapsed;
- `aimod_claim(a, prio)` (the owner is not an argument): a lapsed / absent / lower claim is replaced, returns true; a higher live claim
  stays, false. A rule that moves an army without an order claims it (the rally gather);
- `aimod_held(a, prio)`: a live claim above prio holds the army: pickers skip it;
- the refresher (`aimod_tasks`, tick chain, every TASK_T s per faction) re-claims every army of our orders by what
  the order is (never lowering a live higher claim): main-base Defense 100, (the base-kill direct raze 90, claimed by
  rules/bkill.py), contest hunt 80 (map `hcon`), a capture in Action / SendAssassin 70,
  (rally gather 65, claimed by rally.py), Defense 60, a siege / raid walking 50, chase hunt 40, Resupply 30, Patrol / Discovery 10. Orders keep their armies claimed
  while they run; an army whose order ended keeps the claim at most CLAIM_TTL. The first sight of each Military /
  Defense order also writes its decision record (rules/value.py `tval`: value at stake, armies' value, forecast).
Consumers: vanilla's mission picks (pick-life wrappers: a siege pick asks SIEGE_P, a Defense DEFENSE_P, a main-base
Defense MAINBASE_P, a world event DISC_P) and aimod_free (hunts, raids, strand: FREE_P) drop armies held above
their own priority. Logs `claimx` (a, held prio, asked prio, src) when a pick drops an army, per army per 30 s.
Replaced: `keepord`, `rallied` (armyclaims._rallying). Kept by design: `rlock` (post-retreat cooldown), `take-keep` (share limit)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target, _camp_phase_fresh, _claimed
from rules import bkstate as bks
from rules.commands import _move_to, _moving_to_point, _take_army
from rules.leave import occ_keeper
from rules.micro import flee_owned, skip_withdrawing
from rules.occhold import OCC_SAFE_SKIP_D, emit_occ_recenter_sweep, emit_safe_pos
from rules.value import _task_record
from rules.state_registry import SIEGE_CLAIM

def build_held(cx):
    """aimod_held(a, prio) -> bool (see module doc)."""
    fb = FB(cx, [cx.t('ent.Army'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    r = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=r, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _claimed(fb, b, cx, 0, 1, t, 'held', 'chk_occ')
    fb.label('chk_occ')
    # occhold-pinned guard(s) on an active non-main-base occupation are held against any ask below P_MAINBASE
    fb.op('JSGte', a=1, b=b.const('f64', P_MAINBASE), offset='end')
    occ_keeper(fb, b, cx, 0, 'end')
    fb.label('held')
    fb.op('Bool', dst=r, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    return fb.build()


def _release_owner(fb, b, cx, helpers, a, why, prio):
    """End army a's mission ownership explicitly (a preemption or a reassignment releases
    the previous owner): remove map `bccap` a, log `ownrel` (f, a, mission, why, prio = the claim replacing it).
    Nothing when a has no owner. The log has its own trap: the claim that called this already stands."""
    u = _uid('own')
    owners = _global_map(fb, b, cx, bks.CAPTURE_TARGET)
    mission = _map_val(fb, b, cx, owners, a, u, typ='ent.Entity')
    b.call('haxe.ds.ObjectMap.remove', owners, fb.dyn(a))
    g = fb.try_()
    _log_ev(fb, b, cx, helpers, 'ownrel', [('f', fb.get(b.call('ent.Entity.get_owner', a), 'kind')), ('a', a),
                                           ('mission', mission), ('why', why), ('prio', prio)])
    fb.end_try(g)
    fb.label(u)


def build_claim(cx, helpers):
    """aimod_claim(a, prio) -> bool (see module doc). Taking a claim ends a mission's ownership of the army
    (`_release_owner` why claim): only a higher ask, or anyone after the owner's claim lapsed, gets here."""
    fb = FB(cx, [cx.t('ent.Army'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    r = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=r, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _claimed(fb, b, cx, 0, 1, t, 'end', 'take')
    fb.label('take')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, SIEGE_CLAIM), fb.dyn(0))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'tkp'), fb.dyn(0), fb.dyn(1))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'tkt'), fb.dyn(0), fb.dyn(t))
    fb.op('Bool', dst=r, value=True)
    _release_owner(fb, b, cx, helpers, 0, 'claim', 1)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    return fb.build()


def _siege_mark(fb, b, cx, fac, o, t):
    """Base assault: a Military order of fac at Regroup or later on a main base, or with siegeAction Raze, marks map
    `dsiege` fac -> now: the army doctrine's Siege mode (rules/doctrine.py: unit mix and gear for structures)."""
    u = _uid('sm')
    fb.op('JSLt', a=b.field(o, 'phase'), b=b.const('i32', REGROUP), offset=u)
    sa = b.cast(fb.get(o, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset=u + 'mb')
    fb.op('JEq', a=b.call('String.__compare', sa, fb.dyn(fb.string('Raze'))), b=b.const('i32', 0), offset=u + 'y')
    fb.label(u + 'mb')
    st = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', u)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', st), offset=u)
    fb.label(u + 'y')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.SIEGE_MARK), fb.dyn(fac), fb.dyn(t))
    fb.label(u)


def _siege_memory(fb, b, cx, helpers, fac, o, t, units):
    """A Military order on a structure in Action: map `sxa` order -> every army seen in it (an array); once SX_MIN or
    more were seen and at least half of them are dead, its target is marked lost for fac (`_fac_map` `sxf` target ->
    time, once per order: map `sxd`) once the survivors also read a battle forecast below SX_FC there (over SX_FC_T),
    log `sxfail` (f, s, n0 seen, n dead). Deaths only: armies leaving alive (our
    `release` of spare occupiers) don't count. Harkonnen took 4 runs each at Atreides' Waldah and Admara, every one
    beaten in Action (14 armies down to 3), match 2026-10-24 02:10: rules/annex.py drops a lost target for SX_MEM."""
    u = _uid('sx')
    sxa = _global_map(fb, b, cx, 'sxa')
    seen = fb.reg(cx.t('hl.types.ArrayObj'))
    sv = b.call('haxe.ds.ObjectMap.get', sxa, fb.dyn(o))
    fb.op('JNull', reg=sv, offset=u + 'new')
    fb.op('Mov', dst=seen, src=b.cast(sv, 'hl.types.ArrayObj'))
    fb.op('JAlways', offset=u + 'have')
    fb.label(u + 'new')
    fb.op('Mov', dst=seen, src=_new_array(fb, b, cx))
    b.call('haxe.ds.ObjectMap.set', sxa, fb.dyn(o), fb.dyn(seen))
    fb.label(u + 'have')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(u + 'a')
    fb.op('JSGte', a=i, b=b.field(units, 'length'), offset=u + 'ad')
    av = b.call('hl.types.ArrayObj.getDyn', units, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=av, offset=u + 'a')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', seen, av), offset=u + 'a')
    b.call('hl.types.ArrayObj.push', seen, av)
    fb.op('JAlways', offset=u + 'a')
    fb.label(u + 'ad')
    n0, nd = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n0, src=b.field(seen, 'length'))
    fb.op('JSLt', a=n0, b=b.const('i32', SX_MIN), offset=u + 'd')
    fb.op('Mov', dst=nd, src=b.const('i32', 0))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(u + 'k')
    fb.op('JSGte', a=i, b=n0, offset=u + 'kd')
    ke = b.cast(b.call('hl.types.ArrayObj.getDyn', seen, i), 'ent.Entity')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=ke, offset=u + 'k')
    fb.op('JFalse', cond=b.call('ent.Entity.isDead', ke), offset=u + 'k')
    fb.op('Incr', dst=nd)
    fb.op('JAlways', offset=u + 'k')
    fb.label(u + 'kd')
    h = fb.reg(cx.t('i32'))
    fb.op('Mul', dst=h, a=nd, b=b.const('i32', 2))
    fb.op('JSLt', a=h, b=n0, offset=u + 'd')
    # ... and the survivors lose it: the battle forecast at the target with the order's armies now < SX_FC (review: 2 of
    # 4 dead in a Pillage that then succeeded marked the target lost for SX_MEM); a won fight is judged again next pass
    tg0 = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=tg0, src=b.call('logic.ai.AIOrder.getTarget', o))
    fb.op('JNull', reg=tg0, offset=u + 'd')
    sfc = fb.reg(cx.t('f64'))
    sfa = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sfa, value=True)
    fb.op('CallN', dst=sfc, fun=helpers['forecast'], args=[fac, tg0, b.const('f64', SX_FC_T), sfa, units])
    fb.op('JSGte', a=sfc, b=_ratio(fb, b, SX_FC), offset=u + 'd')
    sxd = _global_map(fb, b, cx, 'sxd')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', sxd, fb.dyn(o)), offset=u + 'd')
    b.call('haxe.ds.ObjectMap.set', sxd, fb.dyn(o), fb.dyn(t))
    tg = b.call('logic.ai.AIOrder.getTarget', o)
    fb.op('JNull', reg=tg, offset=u + 'd')
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'sxf', fac), fb.dyn(tg), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'sxfail', [('f', fb.get(fac, 'kind')), ('s', b.cast(fb.dyn(tg), 'ent.Entity')),
                                           ('n0', fb.dyn(n0)), ('n', fb.dyn(nd))])
    fb.label(u + 'd')


def _pay_row(fb, b, cx, helpers, o, why, once=False):
    """Log `apay` for Military order o (a register of type AIOrder) when its faction is running the order's own
    occupation action, i.e. the capture's cost is already paid (engine: `implStartOccupationAction` -> `useResources` at
    the occupation's start; no row marked that second before). Fields: f, s the target, sa the siege action, why (`paid`
    the first pass that sees it, once per order via map `apd`; `retreat` the fight retreat's stop of the order; `drain`
    drain.py's cancel), pr% the occupation's progress, ref the Authority the action would refund (its `sunkCost`; a stop
    that ends the occupation with no army of ours in range refunds it whole: `endOccupation` -> `stopOccupationAction`
    cancel), au the faction's Authority stock now, n the order's armies. Nothing is logged for an unpaid order. Own trap."""
    u = _uid('ap')
    g = fb.try_()
    fb.op('JNull', reg=o, offset=u + 'e')
    fac = b.field(b.field(o, 'orders'), 'controller')
    fb.op('JNull', reg=fac, offset=u + 'e')
    fac = b.field(fac, 'owner')
    fb.op('JNull', reg=fac, offset=u + 'e')
    tg = b.call('logic.ai.AIOrder.getTarget', o)
    st = b.as_a(tg, 'ent.Structure', u + 'e')
    fb.op('JNull', reg=st, offset=u + 'e')
    sg = b.field(st, 'siege')
    action = b.cast(fb.get(o, 'siegeAction'), 'String')
    fb.op('JNull', reg=action, offset=u + 'e')
    oa = _occupation_matches(fb, b, fac, sg, action, u + 'e')
    if once:
        _throttle(fb, b, cx, 'apd', o, 100000, u + 'e')
    ref, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ref, src=b.const('f64', 0))
    arr = b.field(oa, 'sunkCost')
    fb.op('JNull', reg=arr, offset=u + 'sd')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(u + 'sl')
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=u + 'sd')
    ent = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ent, offset=u + 'sl')
    rs = b.cast(fb.get(ent, 'res'), 'String')
    fb.op('JNull', reg=rs, offset=u + 'sl')
    fb.op('JNotEq', a=b.call('String.__compare', rs, fb.dyn(fb.string('Authority'))), b=b.const('i32', 0),
          offset=u + 'sl')
    qd = fb.get(ent, 'qty')
    fb.op('JNull', reg=qd, offset=u + 'sl')
    fb.op('SafeCast', dst=q, src=qd)
    fb.op('Add', dst=ref, a=ref, b=q)
    fb.op('JAlways', offset=u + 'sl')
    fb.label(u + 'sd')
    _log_ev(fb, b, cx, helpers, 'apay', [
        ('f', fb.get(fac, 'kind')), ('oid', fb.get(o, '__uid')), ('s', st), ('sa', fb.get(o, 'siegeAction')), ('why', why),
        ('pr%', b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg)), ('ref', ref),
        ('au', b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))),
        ('n', fb.dyn(b.field(b.field(o, 'units'), 'length')))])
    fb.label(u + 'e')
    fb.end_try(g)


SHUTTLE_ARR_R = 150  # matches bkcamp BC_STAGE_AT: active forward Patrol shuttles are protected until within this of hub


def _observe_capture(fb, b, cx, helpers, fac, a, o, pr, t, targets, kind, yielded, def_tgt=None):
    """Compare the campaign's accepted objective to every live order holding its member (`kind` = the order type).
    Only a Military Annex of the same village executes the capture. Never change a claim here. A member in a Patrol /
    Discovery order (the order predates the claim: the muster claims every free army, a Patrol one too) — EXCEPT an
    active forward Patrol shuttle targeting `bks.STAGING[fac]` or an owned living Airfield/Main Base while the army is
    still > SHUTTLE_ARR_R away and the hub is strictly closer to `target` — or a distant non-main-base Defense order
    (not P_MAINBASE, farther than LOCAL from the defended village and closer to the capture target than to that village)
    is taken out of it so only the campaign commands it; yielding jumps to `cap_done` so a resolved conflict logs
    `capyield` without also logging `capconflict`."""
    guard = fb.try_()
    fb.label('cap_check')
    target = _map_val(fb, b, cx, targets, a, 'cap_done', typ='ent.Entity')
    age = _age(fb, b, cx, _global_map(fb, b, cx, bks.CLAIMED), a, t, 'cap_done')
    fb.op('JSGt', a=age, b=b.const('f64', CLAIM_TTL), offset='cap_done')
    active = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.FOOT_ANNEX), fac, 'cap_done', typ='ent.Entity')
    fb.op('JNotEq', a=active, b=target, offset='cap_done')
    owner = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.FOOT_CLAIM), target, 'cap_done', typ='ent.Faction')
    fb.op('JNotEq', a=owner, b=fac, offset='cap_done')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', target), b=fac, offset='cap_done')
    order_target = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=order_target)
    fb.op('JNotEq', a=kind, b=b.const('i32', MILITARY), offset='cap_other')  # getTarget reads a Military target
    fb.op('Mov', dst=order_target, src=b.cast(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Entity'))
    fb.op('JNotEq', a=order_target, b=target, offset='cap_other')
    action = b.cast(fb.get(o, 'siegeAction'), 'String')
    fb.op('JNull', reg=action, offset='cap_other')
    fb.op('JEq', a=b.call('String.__compare', action, fb.dyn(fb.string('Annex'))),
          b=b.const('i32', 0), offset='cap_done')
    fb.op('JEq', a=b.call('String.__compare', action, fb.dyn(fb.string('Liberate'))),
          b=b.const('i32', 0), offset='cap_done')
    fb.label('cap_other')
    yu = _uid('cy')
    investigate = _order_type_index(cx, 'Investigate')
    fb.op('JEq', a=kind, b=b.const('i32', DISCOVERY), offset=yu + 'y')
    fb.op('JEq', a=kind, b=b.const('i32', investigate), offset=yu + 'y')
    fb.op('JEq', a=kind, b=b.const('i32', RESUPPLY), offset='cap_done')
    fb.op('JNotEq', a=kind, b=b.const('i32', PATROL), offset=yu + 'np')
    ptgt = b.call('logic.ai.AIOrder.getTarget', o)
    fb.op('JNull', reg=ptgt, offset=yu + 'y')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ptgt), offset=yu + 'y')
    pae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=pae, src=a)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', pae, ptgt), b=b.const('f64', SHUTTLE_ARR_R), offset=yu + 'y')
    fb.op('JSGte', a=b.call('ent.Entity.getDistTo', ptgt, target), b=b.call('ent.Entity.getDistTo', pae, target), offset=yu + 'y')
    stgv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STAGING), fb.dyn(fac))
    fb.op('JEq', a=fb.dyn(ptgt), b=stgv, offset='cap_done')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ptgt), b=fac, offset=yu + 'y')
    pts = b.as_a(ptgt, 'ent.Structure', yu + 'y')
    fb.op('JSGt', a=b.call('ent.Structure.getAirfieldRange', pts), b=b.const('f64', 0), offset='cap_done')
    fb.op('JAlways', offset=yu + 'y')
    fb.label(yu + 'np')
    # Pre-occupation neutral Annex competing with FOOT_ANNEX yields; occhold-pinned guard yields Military T_GROUP
    fb.op('JNotEq', a=kind, b=b.const('i32', MILITARY), offset=yu + 'nm')
    fb.op('JNull', reg=order_target, offset=yu + 'tg')
    fb.op('JEq', a=order_target, b=target, offset=yu + 'tg')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', order_target), offset=yu + 'tg')
    fb.op('JSLt', a=b.field(o, 'phase'), b=b.const('i32', ACTION), offset=yu + 'y')
    fb.label(yu + 'tg')
    mtt = b.field(o, 'targetType')
    fb.op('JNull', reg=mtt, offset=yu + 'nm')
    mti = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=mti, value=mtt)
    fb.op('JNotEq', a=mti, b=b.const('i32', T_GROUP), offset=yu + 'nm')
    occ_keeper(fb, b, cx, a, yu + 'nm')
    fb.op('JAlways', offset=yu + 'y')
    fb.label(yu + 'nm')
    # Distant non-main-base village Defense must not hijack an army committed to an active campaign capture
    # (match 194701: Za-Al'esek capture armies 7-25 from target pulled by Defense prio=10 655 away; 190130:
    # Hal-Al'fir armies pulled 530 away). Main-base Defense (P_MAINBASE) and close-by village Defense
    # (within LOCAL, or closer to the defended village than to the capture target) keep the army, EXCEPT that an
    # occhold-pinned occupation guard yields when the defended target is healthy (lifeRatio >= 0.85) and other
    # armies are already handling the defense (o.units.length > 1), so ownrel does not strip CAPTURE_TARGET.
    if def_tgt is not None:
        fb.op('JNotEq', a=kind, b=b.const('i32', DEFENSE), offset=yu + 'n')
        fb.op('JNull', reg=def_tgt, offset=yu + 'n')
        fb.op('Mov', dst=order_target, src=def_tgt)
        occ_keeper(fb, b, cx, a, yu + 'dk')
        fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', def_tgt), b=_ratio(fb, b, 0.85), offset=yu + 'dk')
        dou = b.field(o, 'units')
        fb.op('JNull', reg=dou, offset=yu + 'dk')
        fb.op('JSGt', a=b.field(dou, 'length'), b=b.const('i32', 1), offset=yu + 'y')
        fb.label(yu + 'dk')
        fb.op('JSGte', a=pr, b=b.const('f64', P_MAINBASE), offset='cap_done')
        ddef, dcap = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        ae = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ae, src=a)
        fb.op('Mov', dst=ddef, src=b.call('ent.Entity.getDistTo', ae, def_tgt))
        fb.op('JSLte', a=ddef, b=b.const('f64', LOCAL), offset='cap_done')
        fb.op('Mov', dst=dcap, src=b.call('ent.Entity.getDistTo', ae, target))
        fb.op('JSGte', a=dcap, b=ddef, offset='cap_done')
    else:
        fb.op('JAlways', offset=yu + 'n')
    fb.label(yu + 'y')
    _take_army(fb, b, cx, o, a)
    fb.op('Bool', dst=yielded, value=True)
    # one `capyield` row per army per 30 s: the Patrol / Discovery / distant village Defense order (ot) it was taken out of;
    # jump to `cap_done` so a yielded conflict does not also log `capconflict`
    _throttle(fb, b, cx, 'capyield', a, 30, 'cap_done')
    _log_ev(fb, b, cx, helpers, 'capyield', [
        ('f', fb.get(fac, 'kind')), ('a', a), ('mission', target), ('ot', kind), ('oid', fb.get(o, '__uid'))])
    fb.op('JAlways', offset='cap_done')
    fb.label(yu + 'n')
    _throttle(fb, b, cx, 'capwarn', a, CLAIM_TTL, 'cap_done')
    _log_ev(fb, b, cx, helpers, 'capconflict', [
        ('f', fb.get(fac, 'kind')), ('a', a), ('mission', target), ('tgt', order_target),
        ('oid', fb.get(o, '__uid')), ('ot', kind), ('ph', b.field(o, 'phase')), ('sa', fb.get(o, 'siegeAction')),
        ('age', age), ('orderPriority', pr)])
    fb.label('cap_done')
    fb.end_try(guard)


def _order_type_index(cx, name):
    """Constructor index of `logic.ai.AIOrderType.<name>` (resolved from HL bytecode)."""
    names = [c.name.resolve(cx.code) for c in cx.code.types[cx.t('logic.ai.AIOrderType')].definition.constructs]
    if name not in names:
        raise ValueError(f'tasks: logic.ai.AIOrderType.{name} not found')
    return names.index(name)


def _p2_skip_occ(fb, b, cx, fac, occ, skip):
    """Jump to `skip` when `occ` is a non-`FOOT_ANNEX[fac]`, non-`Annex` occupation (e.g. Liberate/Pillage)."""
    u = _uid('p2o')
    fb.op('JNull', reg=occ, offset=u + 'd')
    fav = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(fac))
    fb.op('JNull', reg=fav, offset=u + 'nf')
    fb.op('JEq', a=occ, b=b.cast(fav, 'ent.Structure'), offset=u + 'd')
    fb.label(u + 'nf')
    sg = b.field(occ, 'siege')
    fb.op('JNull', reg=sg, offset=u + 'd')
    oak = b.call('ent.comp.SiegeComponent.getOccupationActionKind', sg)
    fb.op('JNull', reg=oak, offset=u + 'd')
    fb.op('JNotEq', a=b.call('String.__compare', oak, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=skip)
    fb.label(u + 'd')


def build_tasks_tick(cx, helpers, new_ids=None):
    """aimod_tasks(mil, dt): the refresher (see module doc)."""
    send_assassin = _order_type_index(cx, 'SendAssassin')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _tick(fb, b, cx, t, TASK_T, 'end')
    rec_map = _global_map(fb, b, cx, 'ocrec')
    p2_act = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=p2_act, value=False)
    p2_bl = _bk_target(fb, b, cx, fac, 'p2_d')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, p2_bl), offset='p2_d')
    p2_be = bks.camp_base(fb, b, cx, fac, p2_bl, 'p2_d')
    bks.plan_level_below(fb, b, cx, fac, 2, 'p2_d')
    _camp_phase_fresh(fb, b, cx, fac, p2_be, t, 'p2_d')
    p2_pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(p2_be))
    fb.op('JNull', reg=p2_pv, offset='p2_d')
    p2_pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=p2_pi, src=p2_pv)
    fb.op('JNotEq', a=p2_pi, b=b.const('i32', 2), offset='p2_d')
    fb.op('Bool', dst=p2_act, value=True)
    fb.label('p2_d')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='occ_post')
    tkp, tkt = _global_map(fb, b, cx, 'tkp'), _global_map(fb, b, cx, 'tkt')
    conmap = _global_map(fb, b, cx, 'hcon')
    targets = _global_map(fb, b, cx, bks.CAPTURE_TARGET)
    spd_ref_t = cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value
    spd_noref = fb.reg(spd_ref_t)
    fb.op('Null', dst=spd_noref)
    k, ix, j = (fb.reg(cx.t('i32')) for _ in range(3))
    pr = fb.reg(cx.t('f64'))
    de = fb.reg(cx.t('ent.Entity'))
    cyd = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('o')
    fb.op('JSGte', a=k, b=b.field(orders, 'length'), offset='occ_post')
    o = b.cast(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=o, offset='o')
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='o')
    ot = b.field(o, 'type')
    fb.op('EnumIndex', dst=ix, value=ot)
    fb.op('Mov', dst=pr, src=b.const('f64', P_IDLE))
    fb.op('Null', dst=de)
    fb.op('JEq', a=ix, b=b.const('i32', MILITARY), offset='mil')
    fb.op('JEq', a=ix, b=b.const('i32', DEFENSE), offset='dfn')
    fb.op('JEq', a=ix, b=b.const('i32', send_assassin), offset='asn')
    fb.op('JNotEq', a=ix, b=b.const('i32', RESUPPLY), offset='set')
    fb.op('Mov', dst=pr, src=b.const('f64', P_HEAL))
    fb.op('JAlways', offset='set')
    fb.label('asn')
    fb.op('Mov', dst=pr, src=b.const('f64', P_CAPTURE))
    fb.op('JAlways', offset='set')
    fb.label('dfn')
    fb.op('Mov', dst=pr, src=b.const('f64', P_DEFENSE))
    fb.op('EnumField', dst=de, value=ot, construct=DEFENSE, field=0)
    _task_record(fb, b, cx, helpers, fac, o, t, units, 'defense', False, target=de)
    fb.op('JNull', reg=de, offset='set')
    ds = b.as_a(de, 'ent.Structure', 'set')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', ds), offset='set')
    fb.op('Mov', dst=pr, src=b.const('f64', P_MAINBASE))
    fb.op('JAlways', offset='set')
    fb.label('mil')
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset='set')
    fb.op('EnumIndex', dst=ix, value=tt)
    fb.op('JNotEq', a=ix, b=b.const('i32', T_GROUP), offset='struct')
    fb.op('Mov', dst=pr, src=b.const('f64', P_CHASE))
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'hgrd'), fb.dyn(o)), offset='guard')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FIGHT_ORDER), fb.dyn(o)), offset='guard')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', conmap, fb.dyn(o)), offset='chase')
    _task_record(fb, b, cx, helpers, fac, o, t, units, 'contest', False)
    fb.op('Mov', dst=pr, src=b.const('f64', P_CONTEST))
    fb.op('JAlways', offset='set')
    fb.label('chase')
    _task_record(fb, b, cx, helpers, fac, o, t, units, 'chase', True)
    fb.op('JAlways', offset='set')
    fb.label('guard')  # a capture guard (rules/hunt.py `hgrd`): the capture's own rank of claim
    _task_record(fb, b, cx, helpers, fac, o, t, units, 'guard', True)
    fb.op('Mov', dst=pr, src=b.const('f64', P_CONTEST))
    fb.op('JAlways', offset='set')
    fb.label('struct')
    _siege_mark(fb, b, cx, fac, o, t)
    _task_record(fb, b, cx, helpers, fac, o, t, units, b.field(o, 'siegeAction'), True)
    fb.op('Mov', dst=pr, src=b.const('f64', P_SIEGE))
    fb.op('JSLt', a=b.field(o, 'phase'), b=b.const('i32', ACTION), offset='set')
    fb.op('Mov', dst=pr, src=b.const('f64', P_CAPTURE))
    _siege_memory(fb, b, cx, helpers, fac, o, t, units)
    _pay_row(fb, b, cx, helpers, o, 'paid', once=True)  # the capture's cost is paid once an occupation action runs
    fb.label('set')
    fb.op('Mov', dst=j, src=b.field(units, 'length'))
    b.loop_head('u')
    fb.op('JSLte', a=j, b=b.const('i32', 0), offset='o')
    fb.op('Sub', dst=j, a=j, b=b.const('i32', 1))
    fb.op('JSGte', a=j, b=b.field(units, 'length'), offset='u')
    a = b.as_a(b.call('hl.types.ArrayObj.getDyn', units, j), 'ent.Army', 'u')
    fb.op('JTrue', cond=b.field(a, 'isMilitia'), offset='u')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', a), offset='u')
    fb.op('EnumIndex', dst=ix, value=ot)
    fb.op('Bool', dst=cyd, value=False)
    _observe_capture(fb, b, cx, helpers, fac, a, o, pr, t, targets, ix, cyd, def_tgt=de)
    fb.op('JTrue', cond=cyd, offset='u')  # removed from `units` (or order stopped on last unit): continue backwards over remaining members
    # Multi-guard occupation protection outside active FOOT_ANNEX (e.g., vanilla paid Annex or lapsed CLAIMED): never let
    # Patrol (prio=0), Discovery, non-emergency Resupply, Military ArmyFight (T_GROUP), or a healthy-target Defense
    # (lifeRatio >= 0.85, units.length > 1) keep ANY `occhold`-pinned guard or strip its CAPTURE_TARGET via ownrel.
    fb.op('JEq', a=ix, b=b.const('i32', PATROL), offset='ok_chk')
    fb.op('JEq', a=ix, b=b.const('i32', DISCOVERY), offset='ok_chk')
    fb.op('JEq', a=ix, b=b.const('i32', RESUPPLY), offset='ok_rs')
    fb.op('JEq', a=ix, b=b.const('i32', DEFENSE), offset='ok_df')
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset='ok_no')
    ott = b.field(o, 'targetType')
    fb.op('JNull', reg=ott, offset='ok_no')
    oti = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=oti, value=ott)
    fb.op('JNotEq', a=oti, b=b.const('i32', T_GROUP), offset='ok_no')
    fb.op('JAlways', offset='ok_chk')
    fb.label('ok_rs')
    # Never strip a fight-retreat Resupply while `fled` / `dwf` / `fmt` is fresh
    rs_age = fb.reg(cx.t('f64'))
    for mname, lim, nxt_lbl in (('fled', RLOCK_FLEE_T, 'ok_rs1'), ('dwf', DWF_T, 'ok_rs2')):
        rsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mname), fb.dyn(a))
        fb.op('JNull', reg=rsv, offset=nxt_lbl)
        fb.op('SafeCast', dst=rs_age, src=rsv)
        fb.op('Sub', dst=rs_age, a=t, b=rs_age)
        fb.op('JSLt', a=rs_age, b=b.const('f64', lim), offset='ok_no')
        fb.label(nxt_lbl)
    flee_owned(fb, b, cx, a, t, 'ok_chk')
    fb.op('JAlways', offset='ok_no')
    fb.label('ok_df')
    fb.op('JNull', reg=de, offset='ok_no')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', de), b=_ratio(fb, b, 0.85), offset='ok_no')
    fb.op('JSLte', a=b.field(units, 'length'), b=b.const('i32', 1), offset='ok_no')
    fb.label('ok_chk')
    fb.op('JFalse', cond=p2_act, offset='ok_p2d')
    _p2_skip_occ(fb, b, cx, fac, b.field(a, 'occupiedStructure'), 'ok_no')
    fb.label('ok_p2d')
    if 'occhold' in helpers:
        ocq = fb.reg(cx.t('bool'))
        fb.op('Call1', dst=ocq, fun=helpers['occhold'], arg0=a)
        fb.op('JFalse', cond=ocq, offset='ok_no')
    else:
        occ_keeper(fb, b, cx, a, 'ok_no')
    fb.label('ok_yd')
    _take_army(fb, b, cx, o, a)
    # Redirect a walk-away, preserving active retreats and a guard already returning to the village.
    skip_withdrawing(fb, b, cx, a, t, 'u')
    ok_ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ok_ae, src=a)
    if 'wormonly' in helpers:
        whq = fb.reg(cx.t('bool'))
        fb.op('Call1', dst=whq, fun=helpers['wormonly'], arg0=ok_ae)
        fb.op('JTrue', cond=whq, offset='u')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', a), offset='u')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', a), offset='u')
    fb.op('JSLte', a=b.call('ent.Unit.getSpeed', a, spd_noref), b=b.const('f64', 0), offset='u')
    ok_oc = b.field(a, 'occupiedStructure')
    fb.op('JNull', reg=ok_oc, offset='u')
    ok_oce = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ok_oce, src=ok_oc)
    ok_sx, ok_sy = emit_safe_pos(fb, b, cx, ok_oce, ok_ae)
    _moving_to_point(fb, b, cx, a, ok_sx, ok_sy, OCC_SAFE_SKIP_D, 'u')
    _move_to(fb, b, cx, a, ok_sx, ok_sy, fac, rejected='u')
    b.call('haxe.ds.ObjectMap.set', rec_map, fb.dyn(a), fb.dyn(t))
    fb.op('JAlways', offset='u')
    fb.label('ok_no')
    # A live Resupply or kept Defense order owns the army now: release CAPTURE_TARGET even if a prior
    # higher claim (P_SIEGE / P_RALLY / P_CAPTURE) keeps `_claimed` from reaching `uset`.
    fb.op('JEq', a=ix, b=b.const('i32', RESUPPLY), offset='ok_rel')
    fb.op('JNotEq', a=ix, b=b.const('i32', DEFENSE), offset='ok_cl')
    fb.op('JNull', reg=de, offset='ok_cl')
    fb.label('ok_rel')
    _release_owner(fb, b, cx, helpers, a, 'order', pr)
    fb.label('ok_cl')
    # a live higher claim stays (its owner refreshes it, else it lapses): the rally's gather walk rides a Patrol order
    _claimed(fb, b, cx, a, pr, t, 'u', 'uset')
    fb.label('uset')
    # A successful village order may release only the claim it actually wrote.
    source = _global_map(fb, b, cx, SIEGE_CLAIM)
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset='unsiege')
    fb.op('JEq', a=pr, b=b.const('f64', P_SIEGE), offset='siege_src')
    fb.op('JNotEq', a=pr, b=b.const('f64', P_CAPTURE), offset='unsiege')
    fb.label('siege_src')
    b.call('haxe.ds.ObjectMap.set', source, fb.dyn(a), fb.get(o, '__uid'))
    fb.op('JAlways', offset='write_claim')
    fb.label('unsiege')
    b.call('haxe.ds.ObjectMap.remove', source, fb.dyn(a))
    fb.label('write_claim')
    b.call('haxe.ds.ObjectMap.set', tkp, fb.dyn(a), fb.dyn(pr))
    b.call('haxe.ds.ObjectMap.set', tkt, fb.dyn(a), fb.dyn(t))
    _release_owner(fb, b, cx, helpers, a, 'order', pr)  # an order above the owner's claim (or after its lapse) took it
    fb.op('JAlways', offset='u')
    fb.label('occ_post')
    fb.op('JFalse', cond=p2_act, offset='occ_sw')
    p2_my, p2_mlen = _my_armies(fb, b, fac, 'occ_sw')
    p2_i = fb.reg(cx.t('i32'))
    p2_a = _army_loop(fb, b, p2_my, p2_mlen, p2_i, 'p2_lp', 'occ_sw')
    _p2_skip_occ(fb, b, cx, fac, b.field(p2_a, 'occupiedStructure'), 'p2_sk')
    fb.op('JAlways', offset='p2_lp')
    fb.label('p2_sk')
    b.call('haxe.ds.ObjectMap.set', rec_map, fb.dyn(p2_a), fb.dyn(t))
    fb.op('JAlways', offset='p2_lp')
    fb.label('occ_sw')
    emit_occ_recenter_sweep(fb, cx, helpers, fac, st, new_ids=new_ids, void=void)
    from rules.bkcamp.capkeep import emit_rescue_decay_occ
    emit_rescue_decay_occ(fb, cx, helpers, fac, st, new_ids=new_ids, void=void)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
