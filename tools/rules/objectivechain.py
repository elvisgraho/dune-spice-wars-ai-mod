"""Short, local handoff between successful village occupations. No supply is granted here."""
from crashlink.core import Opcode, Reg, fIndex
from rules.common import (
    ACTION, B, CHECK, FB, MILITARY, P_CAPTURE, P_SIEGE, RAID_ARRIVE, RAID_GAP, RAID_LIFE, RALLY_NONE_R, START, SUP_U,
    VSUP_PATH, _age, _annex_cost, _army_loop, _fac_map, _global_map, _log_ev, _map_val, _ratio, _state, _tick, _uid, _vfield,
)
from rules.state_registry import CHAIN_SOURCE, CHAIN_TRIGGER, PCHAIN, PCHAIN_FAC, PCHAIN_WAKE, SIEGE_CLAIM
from rules.vgate import vanilla_gate

PCHAIN_T = 12             # seconds available for a follow-up
PCHAIN_SUP = 0.45         # share for holding in the field, trip budgets still apply
CHAIN_REACH = 300         # adjacent village, 1-hop desert walk on foot
CHAIN_SPREAD = 32         # a group around one village, a few army spacings


def _village_action(fb, b, cx, order, skip):
    kind = b.field(order, 'type')
    fb.op('JNull', reg=kind, offset=skip)
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=kind)
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset=skip)
    sa = b.cast(fb.get(order, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset=skip)
    yes = _uid('vact')
    for action in ('Pillage', 'Liberate', 'Annex'):
        fb.op('JEq', a=b.call('String.__compare', sa, fb.dyn(fb.string(action))), b=b.const('i32', 0), offset=yes)
    fb.op('JAlways', offset=skip)
    fb.label(yes)
    return sa


def emit_pchain_stamp(fb, b, cx, helpers, order, done):
    """Called before stop(Success) empties units. Supply can change during settlement, read it at use."""
    fb.op('JNotEq', a=b.field(order, 'phase'), b=b.const('i32', ACTION), offset=done)
    sa = _village_action(fb, b, cx, order, done)
    fac = b.call('logic.ai.AIOrder.get_faction', order)
    fb.op('JNull', reg=fac, offset=done)
    units = b.field(order, 'units')
    fb.op('JNull', reg=units, offset=done)
    now = b.field(_state(fb, b, cx), 'time')
    stamps = _global_map(fb, b, cx, PCHAIN)
    source = _global_map(fb, b, cx, SIEGE_CLAIM)
    oid = fb.get(order, '__uid')
    count, i = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    zero = b.const('i32', 0)
    fb.op('Mov', dst=count, src=zero)
    a = _army_loop(fb, b, units, b.field(units, 'length'), i, 'pcs', 'pc_stamped')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', a), b=fac, offset='pcs')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='pcs')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, RAID_LIFE), offset='pcs')
    b.call('haxe.ds.ObjectMap.set', stamps, fb.dyn(a), fb.dyn(now))
    fb.op('Incr', dst=count)
    # P_CAPTURE is shared with other tasks. Only retire this order's own last write.
    fb.op('JNull', reg=oid, offset='pcs')
    trace = fb.try_()
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, CHAIN_SOURCE, fac), fb.dyn(a), oid)
    fb.end_try(trace)
    prev = _map_val(fb, b, cx, source, a, 'pcs', typ='i32')
    fb.op('JNotEq', a=prev, b=b.cast(oid, 'i32'), offset='pcs')
    b.call('haxe.ds.ObjectMap.remove', source, fb.dyn(a))
    tkp = _global_map(fb, b, cx, 'tkp')
    pr = _map_val(fb, b, cx, tkp, a, 'pcs')
    fb.op('JEq', a=pr, b=b.const('f64', P_CAPTURE), offset='pc_release')
    fb.op('JNotEq', a=pr, b=b.const('f64', P_SIEGE), offset='pcs')
    fb.label('pc_release')
    b.call('haxe.ds.ObjectMap.remove', tkp, fb.dyn(a))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'tkt'), fb.dyn(a))
    fb.op('JAlways', offset='pcs')
    fb.label('pc_stamped')
    fb.op('JSLte', a=count, b=zero, offset=done)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, PCHAIN_FAC), fb.dyn(fac), fb.dyn(now))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, PCHAIN_WAKE), fb.dyn(fac))
    trigger = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=trigger)
    b.put(trigger, 'oid', oid)
    b.put(trigger, 'at', now)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, CHAIN_TRIGGER), fb.dyn(fac), fb.dyn(trigger))
    _log_ev(fb, b, cx, helpers, 'chain', [('f', fb.get(fac, 'kind')), ('oid', oid), ('sa', sa), ('n', count)])


def _fresh(fb, b, cx, key, obj, now, skip):
    age = _age(fb, b, cx, _global_map(fb, b, cx, key), obj, now, skip)
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=skip)
    fb.op('JSGte', a=age, b=b.const('f64', PCHAIN_T), offset=skip)


def _ready(fb, b, cx, army, now, skip, *, near=None):
    _fresh(fb, b, cx, PCHAIN, army, now, skip)
    if near is not None:
        fb.op('Bool', dst=near, value=True)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', army), b=_ratio(fb, b, RAID_LIFE), offset=skip)
    ok = _uid('pcsupply')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', army), offset=ok)
    ms = b.call('ent.Army.get_maxSupply', army)
    floor = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=floor, a=ms, b=_ratio(fb, b, PCHAIN_SUP))
    fb.op('JSLt', a=b.call('ent.Army.get_supply', army), b=floor, offset=skip)
    fb.label(ok)


def emit_pchain_hold(fb, b, cx, army, now, hold_lbl):
    skip = _uid('pch')
    _ready(fb, b, cx, army, now, skip)
    fb.op('JAlways', offset=hold_lbl)
    fb.label(skip)


def chain_tick(fb, b, cx, fac, t, lastmap, end):
    """Normal starts keep their full pool. Extra checks during a handoff get only returning winners."""
    from rules.strat import _press_why

    fast = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fast, value=False)
    _tick(fb, b, cx, t, START, 'pc_check')
    age = _age(fb, b, cx, lastmap, fac, t, 'gapok')
    fb.op('JSGte', a=age, b=b.const('f64', RAID_GAP), offset='gapok')
    _press_why(fb, b, cx, fac, 'gap')
    fb.label('pc_check')
    _tick(fb, b, cx, t, CHECK, end)
    _fresh(fb, b, cx, PCHAIN_FAC, fac, t, end)
    fb.op('Bool', dst=fast, value=True)
    fb.label('gapok')
    return fast


def raid_candidates(fb, b, cx, helpers, fac, fast, cands, press, mode):
    """Append Liberate-only candidates. Ordinary scans only add an explicit liberation press."""
    from rules.pressmode import PM_LIBERATE

    pillages = b.field(cands, 'length')
    done, loop = _uid('pcdone'), _uid('pclib')
    scan = _uid('pcscan')
    fb.op('JTrue', cond=fast, offset=scan)
    fb.op('JNull', reg=press, offset=done)
    fb.op('JNotEq', a=mode, b=b.const('i32', PM_LIBERATE), offset=done)
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', cands, press), offset=done)
    fb.label(scan)
    listed = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Call1', dst=listed, fun=helpers['liblist'], arg0=fac)
    fb.op('JNull', reg=listed, offset=done)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(loop)
    fb.op('JSGte', a=i, b=b.field(listed, 'length'), offset=done)
    v = b.call('hl.types.ArrayObj.getDyn', listed, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=v, offset=loop)
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', cands, v), offset=loop)
    fb.op('JEq', a=v, b=press, offset=loop + 'press')
    fb.op('JFalse', cond=fast, offset=loop)
    fb.op('JAlways', offset=loop + 'take')
    fb.label(loop + 'press')
    fb.op('JNotEq', a=mode, b=b.const('i32', PM_LIBERATE), offset=loop)
    fb.label(loop + 'take')
    b.call('hl.types.ArrayObj.push', cands, v)
    fb.op('JAlways', offset=loop)
    fb.label(done)
    return pillages, b.field(cands, 'length')


def chain_direct(fb, b, cx, army, dist, yes):
    """Jump to `yes` when a fresh chain survivor within CHAIN_REACH will walk directly without a home rally."""
    no = _uid('pcdir')
    fb.op('JSGte', a=dist, b=b.const('f64', CHAIN_REACH), offset=no)
    _ready(fb, b, cx, army, b.field(_state(fb, b, cx), 'time'), no)
    fb.op('JAlways', offset=yes)
    fb.label(no)


def chain_note(fb, cond, dst):
    """Set `dst = True` when `cond` is True."""
    no = _uid('pcnote')
    fb.op('JFalse', cond=cond, offset=no)
    fb.op('Bool', dst=dst, value=True)
    fb.label(no)


def chain_require(fb, fast, flag, skip):
    """Jump to `skip` when `fast` is active and `flag` was never set by an actual chain survivor."""
    ok = _uid('pcreq')
    fb.op('JFalse', cond=fast, offset=ok)
    fb.op('JFalse', cond=flag, offset=skip)
    fb.label(ok)


def chain_filter(fb, b, cx, fast, a, dist, t, skip, *, near=None, fit=None, is_chain=None):
    """During `pchain_fast`, accept fresh PCHAIN survivors within CHAIN_REACH or co-located idle allies within
    RALLY_NONE_R (vanilla won't rally them home). `near`/`fit`/`is_chain` only trigger for actual survivors."""
    normal, ally = _uid('pcnormal'), _uid('pcally')
    if is_chain is not None:
        fb.op('Bool', dst=is_chain, value=False)
    fb.op('JFalse', cond=fast, offset=normal)
    fb.op('JSGt', a=dist, b=b.const('f64', CHAIN_REACH), offset=skip)
    _ready(fb, b, cx, a, t, ally, near=near)
    if is_chain is not None:
        fb.op('Bool', dst=is_chain, value=True)
    if fit is not None:
        fb.op('Bool', dst=fit, value=True)
    fb.op('JAlways', offset=normal)
    fb.label(ally)
    fb.op('JSGt', a=dist, b=b.const('f64', RALLY_NONE_R), offset=skip)
    fb.label(normal)


def chain_walk(fb, b, cx, a, target, trip, cost, priced):
    """For a winner still in the field within CHAIN_REACH, replace `cost` with the direct desert-adjusted village
    walk instead of keeping the inflated home-rally cost."""
    fallback = _uid('pcwalk')
    direct = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=direct, value=False)
    guard = fb.try_()
    _ready(fb, b, cx, a, b.field(_state(fb, b, cx), 'time'), fallback)
    fb.op('JSGte', a=b.call('ent.Entity.getDistTo', a, target), b=b.const('f64', CHAIN_REACH), offset=fallback)
    village = b.as_a(fb.dyn(target), 'ent.Structure', fallback)
    fb.op('JFalse', cond=b.call('ent.Structure.isVillage', village), offset=fallback)
    walk = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=walk, fun=trip, arg0=a, arg1=target)
    fb.op('Mul', dst=walk, a=walk, b=_ratio(fb, b, SUP_U * VSUP_PATH))
    fb.op('Mov', dst=cost, src=walk)
    fb.op('Bool', dst=direct, value=True)
    fb.label(fallback)
    fb.end_try(guard)
    fb.op('JTrue', cond=direct, offset=priced)


def _annex_ready(fb, b, cx, helpers, fac, a, target, now, skip):
    """A nearby neutral Annex provides safe land only after we win. Carry the walk and a militia fight."""
    _ready(fb, b, cx, a, now, skip)
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset=skip)
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', a), offset=skip)
    dist = b.call('ent.Entity.getDistTo', a, target)
    fb.op('JSGt', a=dist, b=b.const('f64', CHAIN_REACH), offset=skip)
    ok = _uid('pcsup')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', a), offset=ok)
    need = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=need, fun=helpers['trip'], arg0=a, arg1=target)
    fb.op('Mul', dst=need, a=need, b=_ratio(fb, b, SUP_U))
    fb.op('Add', dst=need, a=need, b=_ratio(fb, b, RAID_ARRIVE))
    fb.op('JSLt', a=b.call('ent.Army.get_supply', a), b=need, offset=skip)
    reachable = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=reachable, fun=helpers['vsupd'], arg0=fac, arg1=a, arg2=target)
    fb.op('JFalse', cond=reachable, offset=skip)
    fb.label(ok)


def chain_annex_pool(fb, b, cx, helpers, fac, aiu, kind, target, idle):
    """Extend both the forecast and the actual pick before their claim filters. Keep the original query intact."""
    done, loop = _uid('pcdone'), _uid('pcarmy')
    guard = fb.try_()
    fb.op('JNull', reg=kind, offset=done)
    fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=done)
    now = b.field(_state(fb, b, cx), 'time')
    _fresh(fb, b, cx, PCHAIN_FAC, fac, now, done)
    fb.op('JNull', reg=target, offset=done)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', target), offset=done)
    query = b.call('$HAI.getDefaultUnitQueryArgs', kind)
    old, index = _vfield(fb, b, query, 'minSupply')
    floor = fb.reg(fb.regs[old])
    fb.op('ToDyn', dst=floor, src=_ratio(fb, b, PCHAIN_SUP))
    fb.op('SetField', obj=query, field=index, src=floor)
    pool = b.call('logic.ai.AIUnits.getUnits', aiu, query)
    fb.op('JNull', reg=pool, offset=done)
    a = _army_loop(fb, b, pool, b.field(pool, 'length'), fb.reg(cx.t('i32')), loop, done)
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', idle, fb.dyn(a)), offset=loop)
    _annex_ready(fb, b, cx, helpers, fac, a, target, now, loop)
    b.call('hl.types.ArrayObj.push', idle, fb.dyn(a))
    fb.op('JAlways', offset=loop)
    fb.label(done)
    fb.end_try(guard)


def chain_annex(fb, b, cx, helpers, fac, t, ax, scores, okc, armies, orders, raidable, end):
    """Give the real Annex planner first refusal once if its best neutral is funded and a winner can reach it."""
    from rules.annex.pick import wake_gauge
    from rules.annexfunds import annex_funds

    done, loop = _uid('pcax'), _uid('pcground')
    fb.op('JNull', reg=ax, offset=done)
    _fresh(fb, b, cx, PCHAIN_FAC, fac, t, done)
    wake = _global_map(fb, b, cx, PCHAIN_WAKE)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', wake, fb.dyn(fac)), offset=done)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', okc, fb.dyn(ax)), offset=done)
    score = _map_val(fb, b, cx, scores, ax, done)
    fb.op('JSLte', a=score, b=b.const('f64', 0), offset=done)
    cost = _annex_cost(fb, b, cx, b.cast(fb.dyn(ax), 'ent.Structure'), fac)
    avail, _ = annex_funds(fb, b, cx, fac)
    fb.op('JSGt', a=cost, b=avail, offset=done)
    a = _army_loop(fb, b, armies, b.field(armies, 'length'), fb.reg(cx.t('i32')), loop, done)
    _annex_ready(fb, b, cx, helpers, fac, a, ax, t, loop)
    free = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=free, fun=raidable, arg0=a, arg1=orders)
    fb.op('JFalse', cond=free, offset=loop)
    b.call('haxe.ds.ObjectMap.set', wake, fb.dyn(fac), fb.dyn(t))
    wake_gauge(fb, b, cx, helpers, fac, b.field(okc, 'length'), chain_target=ax)
    fb.op('JAlways', offset=end)
    fb.label(done)


def _rally_limit(cx, ctx, order_field, limit):
    """Replace only the squared threshold. The engine still measures spread and range and plans the path."""
    f64 = cx.t('f64')
    fb = FB(cx, [ctx, f64, f64], f64)
    b = B(fb)
    res = fb.reg(f64)
    fb.op('Mul', dst=res, a=1, b=2)
    guard = fb.try_()
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('EnumField', dst=o, value=0, construct=0, field=order_field)
    fb.op('JNull', reg=o, offset='end')
    fac = b.call('logic.ai.AIOrder.get_faction', o)
    fb.op('JNull', reg=fac, offset='end')
    vanilla_gate(fb, b, fac, 'end')
    _village_action(fb, b, cx, o, 'end')
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='end')
    now = b.field(_state(fb, b, cx), 'time')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.field(units, 'length'))
    zero = b.const('i32', 0)
    fb.op('JSLte', a=i, b=zero, offset='end')
    b.loop_head('unit')
    fb.op('Decr', dst=i)
    a = b.as_a(b.call('hl.types.ArrayObj.getDyn', units, i), 'ent.Army', 'end')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', a), b=fac, offset='end')
    _ready(fb, b, cx, a, now, 'end')
    fb.op('JSGt', a=i, b=zero, offset='unit')
    fb.op('Mov', dst=res, src=b.const('f64', limit * limit))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def patch_chain_rally(cx, new_ids):
    """Locate fillAttackSteps by its two squared Const reads and captured AIOrder on either boot."""
    limits = {1083: CHAIN_SPREAD, 1084: CHAIN_REACH}
    matches = []
    for fn in cx.code.functions:
        if len(fn.ops) < 1000 or len(cx.code.types[fn.type.value].definition.args) != 1:
            continue
        ctx = fn.regs[0].value
        ct = cx.code.types[ctx].definition
        if not hasattr(ct, 'constructs') or len(ct.constructs) != 1:
            continue
        fields = [i for i, p in enumerate(ct.constructs[0].params) if p.value == cx.t('logic.ai.AIOrder')]
        if len(fields) != 1:
            continue
        sites = []
        for i, op in enumerate(fn.ops[:-24]):
            if op.op != 'Int' or fn.ops[i+1].op != 'Int':
                continue
            key = cx.code.ints[op.df['ptr'].value].value
            if key not in limits or cx.code.ints[fn.ops[i+1].df['ptr'].value].value != key:
                continue
            mul = fn.ops[i+24]
            if mul.op == 'Mul' and all(fn.ops[i+j].op == 'GetMem' for j in (12, 23)):
                sites.append((i+24, key))
        if [key for _, key in sites] == list(limits):
            matches.append((fn, ctx, fields[0], sites))
    if len(matches) != 1:
        raise ValueError(f'chain-rally: expected one fillAttackSteps closure, found {len(matches)}')
    fn, ctx, field, sites = matches[0]
    for i, key in sites:
        d = fn.ops[i].df
        fid = _rally_limit(cx, ctx, field, limits[key])
        new_ids.add(fid)
        fn.ops[i] = Opcode('Call3', {'dst': d['dst'], 'fun': fIndex(fid), 'arg0': Reg(0), 'arg1': d['a'], 'arg2': d['b']})
    return len(sites)
