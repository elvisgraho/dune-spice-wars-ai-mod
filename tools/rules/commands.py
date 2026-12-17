"""Shared AI command emitters. Log the originating rule, even when it delegates the send."""
from rules.common import *  # noqa: F401,F403

RULE_LOG_GROUP = 'worm'  # preserve legacy fallback IDs for command helpers

DACT = None  # behave.install sets the helpers while rules build: our doAction sends log `dact` (src = the rule)


def _dact_log(fb, b, cx, who, kind, fac, result, tgt=None, point=None, order=None, why=None, to=None):
    """Log `dact` (a, k, tgt / tx ty, f, src = the building rule) for a command one of our rules sends;
    in its own trap, never throws into the caller. A command refused before it was sent carries `why` (treason) and
    `to` (the faction `tgt` belongs to for the engine: `_treason_target`); its `result` is Invalid."""
    if DACT is None:
        return
    from inject import _trap_src
    g = fb.try_()
    fields = [('a', who), ('k', kind), ('src', _trap_src()), ('result', result)]
    if tgt is not None:
        fields.append(('tgt', tgt))
    if point is not None:
        px, py, sx, sy = point
        fields += [('requestedX', px), ('requestedY', py), ('tx', sx), ('ty', sy)]
    if order is not None:
        fields += [('oid', fb.get(order, '__uid')), ('ph', fb.get(order, 'phase'))]
    if why is not None:
        fields.append(('why', why))
    if to is not None:
        fields.append(('to', fb.get(to, 'kind')))
    fields.append(('f', fb.get(fac, 'kind')))  # a null faction throws here: this row is skipped (the trap)
    _log_ev(fb, b, cx, DACT, 'dact', fields)
    fb.end_try(g)


def _if_rejected(fb, b, cx, res, done):
    """Jump to done unless doAction returned an explicit Success."""
    names = [c.name.resolve(cx.code) for c in cx.code.types[fb.regs[res]].definition.constructs]
    idx = fb.reg(cx.t('i32'))
    fb.op('JNull', reg=res, offset=done)
    fb.op('EnumIndex', dst=idx, value=res)
    fb.op('JNotEq', a=idx, b=b.const('i32', names.index('Success')), offset=done)


def _move_to(fb, b, cx, army, px, py, fac, *, order=None, rejected=None):
    """army.doAction("Move", {actionTarget: EWorldPosition({x: px, y: py})}, fac) (vanilla checkHarvestingTeams'
    call shape, with a point). Returns the result enum. Only successful moves hold micro.
    A point the army's path grid blocks (a cliff, a
    crater, a rock: PathGrid.getCollide) is moved to the nearest walkable one (PathGrid.firstValidPathPoint; user:
    Atreides clicked the side of a hill all match); on any error the point as given."""
    da = cx.fn('ent.Entity.doAction')
    da_args = [a.value for a in cx.code.types[da.type.value].definition.args]
    t_arg = da_args[2]
    t_tgt = cx.code.types[t_arg].definition.fields[0].type.value
    cons = cx.code.types[t_tgt].definition.constructs
    wp = [c.name.resolve(cx.code) for c in cons].index('EWorldPosition')
    t_pt = cons[wp].params[0].value
    pt_fields = [f.name.resolve(cx.code) for f in cx.code.types[t_pt].definition.fields]
    sx, sy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sx, src=px)
    fb.op('Mov', dst=sy, src=py)
    snap = _uid('snap')
    g = fb.try_()
    pg = b.call('ent.MobileEntity.get_pathGrid', army)
    fb.op('JNull', reg=pg, offset=snap)
    gc = cx.fn('world.PathGrid.getCollide')
    gca = [a.value for a in cx.code.types[gc.type.value].definition.args]
    q = fb.reg(gca[1])
    fb.op('New', dst=q)
    q_fields = [f.name.resolve(cx.code) for f in cx.code.types[gca[1]].definition.fields]
    fb.op('SetField', obj=q, field=q_fields.index('x'), src=px)
    fb.op('SetField', obj=q, field=q_fields.index('y'), src=py)
    nref = fb.reg(gca[2])
    fb.op('Null', dst=nref)
    blk = fb.reg(cx.code.types[gc.type.value].definition.ret.value)
    fb.op('Call3', dst=blk, fun=gc.findex.value, arg0=pg, arg1=q, arg2=nref)
    fb.op('JFalse', cond=blk, offset=snap)
    fv = cx.fn('world.PathGrid.firstValidPathPoint')
    fva = [a.value for a in cx.code.types[fv.type.value].definition.args]
    nref2 = fb.reg(fva[2])
    fb.op('Null', dst=nref2)
    np_ = fb.reg(cx.code.types[fv.type.value].definition.ret.value)
    fb.op('Call3', dst=np_, fun=fv.findex.value, arg0=pg, arg1=q, arg2=nref2)
    fb.op('JNull', reg=np_, offset=snap)
    fb.op('Mov', dst=sx, src=b.field(np_, 'x'))
    fb.op('Mov', dst=sy, src=b.field(np_, 'y'))
    fb.label(snap)
    fb.end_try(g)
    pt = fb.reg(t_pt)
    fb.op('New', dst=pt)
    fb.op('SetField', obj=pt, field=pt_fields.index('x'), src=sx)
    fb.op('SetField', obj=pt, field=pt_fields.index('y'), src=sy)
    tg = fb.reg(t_tgt)
    fb.op('MakeEnum', dst=tg, construct=wp, args=[pt])
    arg = fb.reg(t_arg)
    fb.op('New', dst=arg)
    fb.op('SetField', obj=arg, field=0, src=tg)
    who = fb.reg(da_args[0])
    fb.op('Mov', dst=who, src=army)
    res = fb.reg(cx.code.types[da.type.value].definition.ret.value)
    fb.op('Call4', dst=res, fun=da.findex.value, arg0=who, arg1=fb.string('Move'), arg2=arg, arg3=fac)
    _dact_log(fb, b, cx, who, 'Move', fac, res, point=(px, py, sx, sy), order=order)
    failed = rejected or _uid('move_failed')
    _if_rejected(fb, b, cx, res, failed)
    # our Move owns the army for a moment: vanilla's fight micro waits rules.micro.OUR_HOLD_T s (map `ourmv`)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'ourmv'), fb.dyn(who), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    if rejected is None:
        fb.label(failed)
    return res


HOSTILE_ACTIONS = ('ArmyFight', 'ArmySiege', 'ArmySiegeSietch')  # the doAction kinds that start combat or a siege
TREASON_LOG_T = 10  # s: one refusal row per key (army / faction) this often


def _diplomatic_owner(fb, b, cx, tgt):
    """Register: the faction the engine holds answerable for a hostile act on entity `tgt` (`Entity.get_diplomaticOwner`,
    the one `Faction.attackerImplications` / `onHostileAction` read), null for none. A structure: its owner, but a neutral
    sietch (SietchNeutral / Ancient / Accursed) belongs to the Fremen player; an army: its owner, a militia army its
    village's diplomatic owner, a Marauder raider none. `tgt` of another kind (or null): null. Structure and Army
    overrides are called by class (no virtual call is emitted anywhere in the rules)."""
    ow = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=ow)
    nst, done = _uid('dos'), _uid('dod')
    st = b.as_a(tgt, 'ent.Structure', nst)
    fb.op('Mov', dst=ow, src=b.call('ent.Structure.get_diplomaticOwner', st))
    fb.op('JAlways', offset=done)
    fb.label(nst)
    ar = b.as_a(tgt, 'ent.Army', done)
    fb.op('Mov', dst=ow, src=b.call('ent.Army.get_diplomaticOwner', ar))
    fb.label(done)
    return ow


def _treason_target(fb, b, cx, fac, tgt, refuse):
    """Jump to `refuse` when a hostile order of `fac` on entity `tgt` would be treason; fall through otherwise. Returns the
    register of the target's diplomatic owner (set on the jump path: the owner to log). Treason: every hostile action kind
    (data `hostileAction`: *_Attack, *_Kill, Outpost_* , Sietch_Pillage, Unit_*) lists only status War, so
    `HDiplomacy.canTakeHostileAction` is false for any other status (Peace, Tribute, Alliance) and
    `Faction.onHostileAction` then sets War with Betrayal effects (REVERSING "Treason"). Nobody in the order path
    checks it (`Entity.doAction` does not; the HUD does). Allowed: no diplomatic owner (neutral village, Marauders, ownerless
    militia), our own, or a faction at war with us."""
    ow = _diplomatic_owner(fb, b, cx, tgt)
    ok = _uid('tzok')
    fb.op('JNull', reg=fac, offset=ok)
    fb.op('JNull', reg=ow, offset=ok)
    fb.op('JEq', a=ow, b=fac, offset=ok)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), fac, ow), offset=refuse)
    fb.label(ok)
    return ow


def _action_entity(fb, b, cx, opt_t, opt, no):
    """Register: the entity of a doAction options object (`{actionTarget: EEntity(e)}`; `opt_t` its type); a jump to `no`
    when it has none (null options, another target kind, null entity)."""
    et_t = cx.code.types[opt_t].definition.fields[0].type.value
    et = cx.code.types[et_t].definition
    ei = [c.name.resolve(cx.code) for c in et.constructs].index('EEntity')
    fb.op('JNull', reg=opt, offset=no)
    tg = fb.reg(et_t)
    fb.op('Field', dst=tg, obj=opt, field=0)
    fb.op('JNull', reg=tg, offset=no)
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=tg)
    fb.op('JNotEq', a=ix, b=b.const('i32', ei), offset=no)
    te = fb.reg(et.constructs[ei].params[0].value)
    fb.op('EnumField', dst=te, value=tg, construct=ei, field=0)
    fb.op('JNull', reg=te, offset=no)
    return te


def _treason_log(fb, b, cx, helpers, fac, ent, ow, src, key):
    """Log `dtru` (f, a = the target, to = its diplomatic owner, src = the refusing site) once per `key` per TREASON_LOG_T s.
    Inside the caller's trap."""
    skip = _uid('tzl')
    _throttle(fb, b, cx, 'dtrz', key, TREASON_LOG_T, skip)
    _log_ev(fb, b, cx, helpers, 'dtru', [('f', fb.get(fac, 'kind')), ('a', ent), ('to', fb.get(ow, 'kind')), ('src', src)])
    fb.label(skip)


def _do_on(fb, b, cx, unit, action, target, fac):
    """unit.doAction(action, {actionTarget: EEntity(target)}, fac) (vanilla checkHarvestingTeams' MoveAndDeploy
    shape). Returns the engine result enum. A hostile action (HOSTILE_ACTIONS) on a target whose diplomatic owner is a
    faction we are not at war with is not sent (`_treason_target`): the result is Invalid and `dact` logs it with `why`
    treason (once per army per TREASON_LOG_T s). Every hostile order our rules send goes through here."""
    da = cx.fn('ent.Entity.doAction')
    da_args = [a.value for a in cx.code.types[da.type.value].definition.args]
    t_arg = da_args[2]
    t_tgt = cx.code.types[t_arg].definition.fields[0].type.value
    cons = cx.code.types[t_tgt].definition.constructs
    ee = [c.name.resolve(cx.code) for c in cons].index('EEntity')
    te = fb.reg(cons[ee].params[0].value)
    fb.op('Mov', dst=te, src=target)
    tg = fb.reg(t_tgt)
    fb.op('MakeEnum', dst=tg, construct=ee, args=[te])
    arg = fb.reg(t_arg)
    fb.op('New', dst=arg)
    fb.op('SetField', obj=arg, field=0, src=tg)
    who = fb.reg(da_args[0])
    fb.op('Mov', dst=who, src=unit)
    res = fb.reg(cx.code.types[da.type.value].definition.ret.value)
    bad = ow = None
    if action in HOSTILE_ACTIONS:
        bad = _uid('tzbad')
        ow = _treason_target(fb, b, cx, fac, te, bad)
    fb.op('Call4', dst=res, fun=da.findex.value, arg0=who, arg1=fb.string(action), arg2=arg, arg3=fac)
    _dact_log(fb, b, cx, who, action, fac, res, tgt=te)
    if bad is not None:
        from rules.pairs import invalid_reason
        done, nolog = _uid('tzdone'), _uid('tznolog')
        fb.op('JAlways', offset=done)
        fb.label(bad)
        invalid_reason(fb, cx, res)
        _throttle(fb, b, cx, 'dtzd', who, TREASON_LOG_T, nolog)
        _dact_log(fb, b, cx, who, action, fac, res, tgt=te, why='treason', to=ow)
        fb.label(nolog)
        fb.label(done)
    return res


def _dstop_log(fb, b, cx, order, kind, army=None):
    """Log `dstop` (k, src = the building rule, oid, ph, ot, n, a for a taken army, f): the
    engine's own `stop` row names no caller for our rules (277 of 414 in match 2026-12-15 were `<none>`). Own trap."""
    if DACT is None:
        return
    from inject import _trap_src
    g = fb.try_()
    ot = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ot, value=b.field(order, 'type'))
    fields = [('k', kind), ('src', _trap_src()), ('oid', fb.get(order, '__uid')), ('ph', fb.get(order, 'phase')),
              ('ot', ot), ('n', b.field(b.field(order, 'units'), 'length'))]
    if army is not None:
        who = fb.reg(cx.t('dyn'))
        fb.op('Call1', dst=who, fun=DACT['ent'], arg0=fb.dyn(army))
        fields.append(('a', who))
    fields.append(('f', fb.get(order, 'orders', 'controller', 'owner', 'kind')))
    _log_ev(fb, b, cx, DACT, 'dstop', fields)
    fb.end_try(g)


def _order_change(fb, b, cx, order, kind, *args):
    """Stop an AI order (`kind` 'stop', args = the reason enum register), logging `dstop` first. Taking one army out
    of an order is `_take_army`."""
    _dstop_log(fb, b, cx, order, kind)
    return b.call(f'logic.ai.AIOrder.{kind}', order, *args)


def _unlink_army(fb, b, cx, order, army):
    """AIOrder.removeUnit without its cancel (REVERSING "AIOrder.removeUnit"): the army leaves `units`, `unitPaths`
    and the order's abilities together. Both containers must shrink as one: checkRegroupOrder counts arrivals over
    the paths and compares with `units.length`, and the termination closure walks `units[i]` for every `unitPaths`
    key; a path left behind never arrives, an army left without one reads a null path. Cooldowns and noMoveAbilities
    keep their entries, as in vanilla (refreshAbilities rebuilds the ability list from `units`)."""
    b.call('hl.types.ArrayObj.remove', b.field(order, 'units'), fb.dyn(army))
    paths, skip = b.field(order, 'unitPaths'), _uid('ulp')
    fb.op('JNull', reg=paths, offset=skip)
    b.call('haxe.ds.ObjectMap.remove', paths, fb.dyn(army))
    fb.label(skip)
    b.call('logic.ai.AIOrder.removeAbilitiesOfUnit', order, army)


def _take_army(fb, b, cx, order, army):
    """Take one army out of `order` in any phase; the others keep it. vanilla removeUnit cancels the whole order
    before Action (phase < 5), so every one-army extraction goes through here. The order's last army ends it
    (stop, Cancel), as every caller did by hand; an army not in the order is left alone. Logs `dstop` k removeUnit."""
    _dstop_log(fb, b, cx, order, 'removeUnit', army)
    last, done = _uid('tk_last'), _uid('tk_done')
    fb.op('JSLte', a=b.field(b.field(order, 'units'), 'length'), b=b.const('i32', 1), offset=last)
    _unlink_army(fb, b, cx, order, army)
    fb.op('JAlways', offset=done)
    fb.label(last)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', b.field(order, 'units'), fb.dyn(army)), offset=done)
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    b.call('logic.ai.AIOrder.stop', order, cancel)
    fb.label(done)
