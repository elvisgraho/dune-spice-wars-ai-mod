"""World-event trips: `discovery-gate` (no lone trip into superior at-war armies or past the supply budget) and its
abort of a running trip once hostiles reaching it outmatch it."""
from rules.commands import _order_change
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site


def _slot_test(fb, b, cx, u, tgt, noslot):
    """Sets `noslot` when vanilla's own slot search for a trip of army `u` to `tgt` comes up empty: the point on the army's
    side of the event at radius + 5 (AIOrders.getPosNextToTarget), then AIOrders.findPositions(pos, null, n, 0, null)
    with n = the order's armies (fillMoveSteps; an empty first slot ends the order at once with InvalidMoveSlots).
    An order has `u` only (the gate looks at the first army), n = 1. A null result is the no-slot case (PathGrid.findPositions
    f10011 returns null when it found fewer than `count` positions; fillMoveSteps tests exactly that null). Before this
    it read null as "fail open" and so never refused: Fremen's CrashedHarvester trip was cancelled in Waiting 24 times."""
    fp = cx.fn('logic.ai.AIOrders.findPositions')
    fpa = [a.value for a in cx.code.types[fp.type.value].definition.args]  # this, around, radius, count, flags, margin
    f64 = cx.t('f64')
    zero = b.const('f64', 0)
    dx, dy, dd, k, rad, px, py = (fb.reg(f64) for _ in range(7))
    fb.op('Sub', dst=dx, a=b.field(tgt, 'posx'), b=b.field(u, 'posx'))
    fb.op('Sub', dst=dy, a=b.field(tgt, 'posy'), b=b.field(u, 'posy'))
    fb.op('Mul', dst=dd, a=dx, b=dx)
    fb.op('Mul', dst=k, a=dy, b=dy)
    fb.op('Add', dst=dd, a=dd, b=k)
    fb.op('Mov', dst=k, src=zero)
    fb.op('JSLte', a=dd, b=b.const('f64', 1), offset='sl_k')  # same spot: vanilla's dir is 0, the point is the event's
    fb.op('Mov', dst=dd, src=b.call('hxd.$Math.sqrt', dd))
    fb.op('Add', dst=rad, a=b.call('ent.Entity.get_radius', tgt), b=b.const('f64', 5))
    fb.op('SDiv', dst=k, a=rad, b=dd)
    fb.label('sl_k')
    fb.op('Mul', dst=px, a=dx, b=k)
    fb.op('Sub', dst=px, a=b.field(tgt, 'posx'), b=px)
    fb.op('Mul', dst=py, a=dy, b=k)
    fb.op('Sub', dst=py, a=b.field(tgt, 'posy'), b=py)
    pt = fb.reg(fpa[1])
    fb.op('New', dst=pt)
    names = [f.name.resolve(cx.code) for f in cx.code.types[fpa[1]].definition.fields]
    fb.op('SetField', obj=pt, field=names.index('x'), src=px)
    fb.op('SetField', obj=pt, field=names.index('y'), src=py)
    nref, nmargin = fb.reg(fpa[2]), fb.reg(fpa[5])
    fb.op('Null', dst=nref)
    fb.op('Null', dst=nmargin)
    slots = fb.reg(cx.code.types[fp.type.value].definition.ret.value)
    fb.op('CallN', dst=slots, fun=fp.findex.value, args=[0, pt, nref, b.const('i32', 1), b.const('i32', 0), nmargin])
    fb.op('JNotNull', reg=slots, offset='sl_end')  # PathGrid.findPositions returns null unless it found all `count` positions
    fb.op('Bool', dst=noslot, value=True)
    fb.label('sl_end')


def build_discovery(cx, helpers, threat, pw, terrain, land, supok, new_ids):
    """Discovery gate on the single addOrder call in AIController.checkWorldEvents. Vanilla sends its nearest idle
    army, alone, to a world event (ruins, black market, ...) up to one zone into anyone's land, with no threat check:
    lone armies wandered next to a rival's army blob and got picked off or dragged into sieges from there. Refused
    when the army has less than ENTER x the at-war threat at the event (aimod_threat within LOCAL, / terrain there),
    and for DISC_RETRY s after build_disc_abort gave the event up (map `dfail`), and for DISC_RELAUNCH s after a
    launch on the same event (map `dlaunch`: a re-pick means the trip ended at once; Fremen re-launched one on
    AbandonnedFremenCamp every 1.5-7 s for a minute, cancelled in Waiting each time).
    Also refused when the round trip doesn't fit the army's supply budget (aimod_supok(army, 2 x aimod_land(event))):
    vanilla picks events anywhere; Smugglers sent lone armies 1000-1160 from their land (CrashedShuttle, Hiereg,
    CrashedShip) every 1-2 min, each turned back by supply in Fremen land (log `dl` = the event's distance to our land).
    And when the supply left on arrival (supply - SUP_U x dl, as a share of max) is under DISC_SUPPLY_FLOOR: vanilla's
    Discovery termination cancels at that share whatever else holds. Refusal rows carry `sr` (supply share now, x100) and `ar`
    (on arrival, 0 before the check); each launch the gate lets through logs `disc` act=launch (tgt, army, sr).
    Refusal = no order (the result is unused; vanilla still stamps lastResolvedWorldEventTime and retries later).
    Also refused when vanilla's slot search beside the event finds nothing (`_slot_test`: such an order is cancelled in
    Waiting with InvalidMoveSlots inside the addOrder call; the relic east of its army did that every DISC_RELAUNCH s):
    logs `disc` act=noslot (tgt, army; once per 30 s per event), no dlaunch stamp. DISC_RELAUNCH stays for the trips
    that end at once for other reasons (vanilla's Discovery termination cancels at supply < 50% of max).
    Logs `disc` (refusals only). Original call otherwise or on any error."""
    add =cx.fn('logic.ai.AIOrders.addOrder')
    orig = helpers.get('addOrder', add.findex.value)  # the logging wrapper when installed (same signature)
    ft = cx.code.types[add.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=add.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    blocked = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=blocked, value=False)
    noslot = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=noslot, value=False)
    h, m, tf, dl, sr, ar = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Mov', dst=dl, src=b.const('f64', 0))
    fb.op('Mov', dst=tf, src=b.const('f64', 0))  # logged on every refusal, set by the threat check only
    fb.op('Mov', dst=h, src=b.const('f64', 0))
    fb.op('Mov', dst=m, src=b.const('f64', 0))
    fb.op('Mov', dst=sr, src=b.const('f64', 0))  # the army's supply share / its share on arrival: logged on every row
    fb.op('Mov', dst=ar, src=b.const('f64', 0))
    uu = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=uu)  # the army, once read (the launch row below)
    tgt = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=tgt, src=4)  # set on every path (bcheck unassigned: the dlaunch write below reads it)
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='done')
    fb.op('JNull', reg=3, offset='done')
    fb.op('JNull', reg=4, offset='done')
    fb.op('Mov', dst=tgt, src=4)
    fb.op('JSLte', a=b.field(3, 'length'), b=b.const('i32', 0), offset='done')
    u = b.as_a(b.call('hl.types.ArrayObj.getDyn', 3, b.const('i32', 0)), 'ent.Unit', 'done')
    fb.op('Mov', dst=uu, src=u)
    fb.op('Call3', dst=h, fun=threat, arg0=fac, arg1=tgt, arg2=b.const('f64', LOCAL))
    fb.op('Mov', dst=m, src=b.const('f64', 0))
    # given up recently (hostiles came): refused, logged with M 0
    m0 = fb.reg(cx.t('f64'))
    df = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dfail'), fb.dyn(tgt))
    fb.op('JNull', reg=df, offset='dfresh')
    fb.op('SafeCast', dst=m0, src=df)
    fb.op('Sub', dst=m0, a=b.field(_state(fb, b, cx), 'time'), b=m0)
    fb.op('JSGte', a=m0, b=b.const('f64', DISC_RETRY), offset='dfresh')
    fb.op('Bool', dst=blocked, value=True)
    fb.op('JAlways', offset='done')
    fb.label('dfresh')
    # launched on this event less than DISC_RELAUNCH s ago: its trip ended at once (vanilla re-picks it every tick)
    dlv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dlaunch'), fb.dyn(tgt))  # not `dl` (the f64 below)
    fb.op('JNull', reg=dlv, offset='dlok')
    fb.op('SafeCast', dst=m0, src=dlv)
    fb.op('Sub', dst=m0, a=b.field(_state(fb, b, cx), 'time'), b=m0)
    fb.op('JSGte', a=m0, b=b.const('f64', DISC_RELAUNCH), offset='dlok')
    fb.op('Bool', dst=blocked, value=True)
    fb.op('JAlways', offset='done')
    fb.label('dlok')
    # too far for the army's supply: out and back from our land (supply drains off our zones only)
    fb.op('Call2', dst=dl, fun=land, arg0=fac, arg1=tgt)
    ua = b.as_a(u, 'ent.Army', 'dsup')
    fb.op('Add', dst=m0, a=dl, b=dl)
    sok = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=sok, fun=supok, arg0=ua, arg1=m0, arg2=b.const('f64', 1))
    fb.op('JTrue', cond=sok, offset='sfloor')
    fb.op('Bool', dst=blocked, value=True)
    fb.op('JAlways', offset='done')
    # vanilla's Discovery termination cancels at supply < DISC_SUPPLY_FLOOR x max: the share left on arrival (the supply
    # drains SUP_U per unit off our zones, `dl` out) must stay above it
    fb.label('sfloor')
    ms = b.call('ent.Army.get_maxSupply', ua)
    fb.op('JSLte', a=ms, b=b.const('f64', 0), offset='dsup')
    sup = b.call('ent.Army.get_supply', ua)
    fb.op('SDiv', dst=sr, a=sup, b=ms)
    fb.op('Mul', dst=ar, a=dl, b=_ratio(fb, b, SUP_U))
    fb.op('Sub', dst=ar, a=sup, b=ar)
    fb.op('SDiv', dst=ar, a=ar, b=ms)
    fb.op('JSGte', a=ar, b=_ratio(fb, b, DISC_SUPPLY_FLOOR), offset='dsup')
    fb.op('Bool', dst=blocked, value=True)
    fb.op('JAlways', offset='done')
    fb.label('dsup')
    fb.op('Mov', dst=dl, src=b.const('f64', 0))  # logged dl > 0 only for a FAR refusal
    _slot_test(fb, b, cx, u, tgt, noslot)
    fb.op('JTrue', cond=noslot, offset='done')
    fb.op('JSLte', a=h, b=b.const('f64', 0), offset='done')
    fb.op('Call1', dst=m, fun=pw, arg0=u)
    fb.op('Call2', dst=tf, fun=terrain, arg0=fac, arg1=b.call('ent.Entity.get_zone', tgt))
    need = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=need, a=h, b=_ratio(fb, b, ENTER))
    fb.op('SDiv', dst=need, a=need, b=tf)
    fb.op('JSGte', a=m, b=need, offset='done')
    fb.op('Bool', dst=blocked, value=True)
    fb.label('done')
    fb.end_try(guard)
    fb.op('JTrue', cond=noslot, offset='noslot')
    fb.op('JTrue', cond=blocked, offset='block')
    g3 = fb.try_()
    fb.op('JNull', reg=4, offset='nodl')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'dlaunch'), fb.dyn(tgt), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.op('JNull', reg=uu, offset='nodl')
    _log_ev(fb, b, cx, helpers, 'disc', [('f', fb.get(b.field(b.field(0, 'controller'), 'owner'), 'kind')),
                                         ('act', 'launch'), ('tgt', tgt), ('army', uu), ('sr%', sr)])
    fb.label('nodl')
    fb.end_try(g3)
    fb.op('CallN', dst=res, fun=orig, args=list(range(len(args))))
    fb.op('Ret', ret=res)
    fb.label('block')
    guard2 = fb.try_()
    owner = b.field(b.field(0, 'controller'), 'owner')
    ue = uu  # the army read above (null on a path before it)
    _throttle(fb, b, cx, 'discx', tgt, 30, 'dnolog')  # re-asked every 1-2 s for the same event: once per 30 s
    _log_ev(fb, b, cx, helpers, 'disc', [('f', fb.get(owner, 'kind')), ('tgt', tgt), ('army', ue), ('H', h),
                                         ('M', m), ('tf%', tf), ('dl', dl), ('sr%', sr), ('ar%', ar)])
    fb.label('dnolog')
    fb.end_try(guard2)
    fb.op('Null', dst=res)
    fb.op('Ret', ret=res)
    fb.label('noslot')  # no free slot beside the event on the army's side: vanilla's fillMoveSteps would cancel it in Waiting
    guard4 = fb.try_()
    owner4 = b.field(b.field(0, 'controller'), 'owner')
    ue = uu
    _throttle(fb, b, cx, 'discns', tgt, 30, 'nsnolog')  # re-asked every 1-2 s: logged once per 30 s per event
    _log_ev(fb, b, cx, helpers, 'disc', [('f', fb.get(owner4, 'kind')), ('act', 'noslot'), ('tgt', tgt), ('army', ue)])
    fb.label('nsnolog')
    fb.end_try(guard4)
    fb.op('Null', dst=res)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    caller = cx.fn('logic.ai.AIController.checkWorldEvents')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig]
    if len(sites) != 1:
        raise ValueError(f'discovery-gate: expected 1 addOrder call in checkWorldEvents, found {len(sites)}')
    gate_site(cx, sites[0], w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    return 1


def build_disc_abort(cx, helpers, pw, threat_far, terrain):
    """aimod_discabort(mil, dt), every CHECK s: retreat from a world event. A running Discovery order of ours (a lone
    army walking to or investigating an event) is cancelled when its armies have less than ENTER x the hostile power
    at the event / terrain there, counting movers that can arrive within DISC_HORIZON (aimod_threat with that
    horizon; the launch gate looks HORIZON ahead). Vanilla never re-checks: a Harkonnen H_Soldier kept investigating a
    relic while 8 Smugglers armies walked 290 units straight at it and only left in contact (1v8, dead). The event
    goes into `dfail` (the gate refuses it for DISC_RETRY s: no launch / abort loop). The army is then in no order:
    `strand` patrols it home on its next pass (an idle army on hostile / neutral land), the fight retreat handles a
    contact. Logs `disc` act=abort. In a trap: nothing on error."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = b.field(_state(fb, b, cx), 'time')
    _tick(fb, b, cx, t, CHECK, 'end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    zi, one, zero = b.const('i32', 0), b.const('i32', 1), b.const('f64', 0)
    enter = _ratio(fb, b, ENTER)
    i, j, idx = (fb.reg(cx.t('i32')) for _ in range(3))
    h, m, p, q, tf = (fb.reg(cx.t('f64')) for _ in range(5))
    ve = fb.reg(cx.t('ent.Entity'))
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    fb.op('Mov', dst=i, src=b.field(orders, 'length'))
    b.loop_head('ord')  # backwards: stop() removes the order from the list
    fb.op('JSLte', a=i, b=zi, offset='end')
    fb.op('Sub', dst=i, a=i, b=one)
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder', 'ord')
    fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
    fb.op('JNotEq', a=idx, b=b.const('i32', DISCOVERY), offset='ord')
    fb.op('Mov', dst=ve, src=b.cast(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Entity'))
    fb.op('JNull', reg=ve, offset='ord')
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='ord')
    un = b.field(units, 'length')
    fb.op('Mov', dst=m, src=zero)
    u = _army_loop(fb, b, units, un, j, 'u', 'udone')
    fb.op('Call1', dst=p, fun=pw, arg0=u)
    fb.op('Add', dst=m, a=m, b=p)
    fb.op('JAlways', offset='u')
    fb.label('udone')
    fb.op('JSLte', a=m, b=zero, offset='ord')
    fb.op('Call3', dst=h, fun=threat_far, arg0=fac, arg1=ve, arg2=b.const('f64', LOCAL))
    fb.op('JSLte', a=h, b=zero, offset='ord')
    fb.op('Call2', dst=tf, fun=terrain, arg0=fac, arg1=b.call('ent.Entity.get_zone', ve))
    fb.op('Mul', dst=q, a=h, b=enter)
    fb.op('SDiv', dst=q, a=q, b=tf)
    fb.op('JSGte', a=m, b=q, offset='ord')
    _order_change(fb, b, cx, o, 'stop', cancel)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'dfail'), fb.dyn(ve), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'disc', [('f', fb.get(fac, 'kind')), ('act', 'abort'), ('tgt', ve), ('H', h),
                                         ('M', m), ('tf%', tf), ('n', un)])
    fb.op('JAlways', offset='ord')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
