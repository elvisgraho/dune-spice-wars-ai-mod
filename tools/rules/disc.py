"""World-event trips: `discovery-gate` (no lone trip into superior at-war armies or past the supply budget) and its
abort of a running trip once hostiles reaching it outmatch it."""
from rules.commands import _order_change
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site
from rules.world import build_threat

DISC_THREAT_R = 160.0   # consistent threat radius for Discovery launch gate & abort (instead of LOCAL 250)
DISC_THREAT_H = 15.0    # s: consistent arrival horizon with arrive=True (instead of DISC_HORIZON 40s / 514u)
DISC_ACT_R = 120.0      # close threat radius for Phase 5 (Action) on own/allied territory
DISC_ACT_H = 10.0       # s: close ETA horizon (arrive=True) for Phase 5 (Action) on own/allied territory
DISC_OPEN_MIN_ARMIES = 3  # while 0 villages are owned, require >=3 live combat armies before peeling one onto a POI


def _disc_threat(cx, pw, horizon_s, new_ids=None):
    """Build or fetch the cached arrive=True threat helper for Discovery at `horizon_s`."""
    key = f'_disc_threat_{horizon_s}'
    fid = cx.__dict__.get(key)
    if fid is None:
        fid = build_threat(cx, pw, horizon_s, arrive=True)
        cx.__dict__[key] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def build_discovery(cx, helpers, threat, pw, terrain, land, supok, new_ids):
    """Discovery gate on the single addOrder call in AIController.checkWorldEvents. Vanilla sends its nearest idle
    army, alone, to a world event (ruins, black market, ...) up to one zone into anyone's land, with no threat check:
    lone armies wandered next to a rival's army blob and got picked off or dragged into sieges from there. Refused
    when the army has less than ENTER x the at-war threat at the event (aimod_threat within DISC_THREAT_R /
    DISC_THREAT_H with arrive=True, / terrain there), and for DISC_RETRY s after build_disc_abort gave the event up
    (map `dfail`), and for DISC_RELAUNCH s after a launch on the same event (map `dlaunch`: a re-pick means the trip
    ended at once; Fremen re-launched one on AbandonnedFremenCamp every 1.5-7 s for a minute, cancelled in Waiting each
    time).
    Also refused when the round trip doesn't fit the army's supply budget (aimod_supok(army, 2 x aimod_land(event))):
    vanilla picks events anywhere; Smugglers sent lone armies 1000-1160 from their land (CrashedShuttle, Hiereg,
    CrashedShip) every 1-2 min, each turned back by supply in Fremen land (log `dl` = the event's distance to our land).
    And when the supply left on arrival (supply - SUP_U x dl, as a share of max) is under DISC_SUPPLY_FLOOR: vanilla's
    Discovery termination cancels at that share whatever else holds. Refusal rows carry `sr` (supply share now, x100) and `ar`
    (on arrival, 0 before the check); each launch the gate lets through logs `disc` act=launch (tgt, army, sr).
    Refusal = no order (the result is unused; vanilla still stamps lastResolvedWorldEventTime and retries later).
    Also refused when vanilla's slot search beside the event finds nothing (`common._slot_test`: such an order is cancelled in
    Waiting with InvalidMoveSlots inside the addOrder call; the relic east of its army did that every DISC_RELAUNCH s):
    logs `disc` act=noslot (tgt, army; once per 30 s per event), no dlaunch stamp. DISC_RELAUNCH stays for the trips
    that end at once for other reasons (vanilla's Discovery termination cancels at supply < 50% of max).
    Logs `disc` (refusals only). Original call otherwise or on any error."""
    dthreat = _disc_threat(cx, pw, DISC_THREAT_H, new_ids)
    _disc_threat(cx, pw, DISC_ACT_H, new_ids)  # pre-build and register for build_disc_abort
    add = cx.fn('logic.ai.AIOrders.addOrder')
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
    # Opening Village #1 protection: while 0 villages are owned, do not let Discovery peel half of a 1-2 unit
    # opening army off Village #1 annexation (Match #60: 3 POI launches caused a 264 s Village #1 deadlock).
    vils = b.call('ent.Faction.getVillages', fac)
    fb.op('JNull', reg=vils, offset='dopen_ok')
    fb.op('JSGte', a=b.field(vils, 'length'), b=b.const('i32', 1), offset='dopen_ok')
    oarr, olen = _my_armies(fb, b, fac, 'dopen_ok')
    oi, ocnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ocnt, src=b.const('i32', 0))
    oa = _army_loop(fb, b, oarr, olen, oi, 'dopen_l', 'dopen_c')
    fb.op('JNotNull', reg=b.field(oa, 'harvestComponent'), offset='dopen_l')
    fb.op('Incr', dst=ocnt)
    fb.op('JAlways', offset='dopen_l')
    fb.label('dopen_c')
    fb.op('JSGte', a=ocnt, b=b.const('i32', DISC_OPEN_MIN_ARMIES), offset='dopen_ok')
    fb.op('Bool', dst=blocked, value=True)
    fb.op('JAlways', offset='done')
    fb.label('dopen_ok')
    fb.op('Call3', dst=h, fun=dthreat, arg0=fac, arg1=tgt, arg2=b.const('f64', DISC_THREAT_R))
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
    _slot_test(fb, b, cx, b.field(u, 'posx'), b.field(u, 'posy'), tgt, noslot, 0)  # reg 0 = the addOrder wrapper's AIOrders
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
    at the event / terrain there, using the same consistent threat measure as the launch gate (DISC_THREAT_R 160u,
    DISC_THREAT_H 15s, arrive=True). A Phase 5 (Action) investigation on own or allied territory is NEVER aborted
    unless an enemy army is actually closing within DISC_ACT_R (120u, eta <= DISC_ACT_H 10s, arrive=True) and H > M.
    The event goes into `dfail` (the gate refuses it for DISC_RETRY s: no launch / abort loop). The army is then in no
    order: `strand` patrols it home on its next pass, the fight retreat handles a contact. Logs `disc` act=abort. In a
    trap: nothing on error."""
    dthreat = _disc_threat(cx, pw, DISC_THREAT_H)
    dthreat_act = _disc_threat(cx, pw, DISC_ACT_H)
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = b.field(st, 'time')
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
    z = b.call('ent.Entity.get_zone', ve)
    # Phase 5 (Action) on own/allied territory: only abort if an enemy army closes within 120u (eta <= 10s) and H > M
    fb.op('JNotEq', a=b.field(o, 'phase'), b=b.const('i32', ACTION), offset='norm_chk')
    fb.op('JNull', reg=z, offset='norm_chk')
    zown = b.field(z, 'owner')
    fb.op('JNull', reg=zown, offset='norm_chk')
    fb.op('JEq', a=zown, b=fac, offset='act_safe')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtPeace', st, fac, zown), offset='norm_chk')
    fb.label('act_safe')
    fb.op('Call3', dst=h, fun=dthreat_act, arg0=fac, arg1=ve, arg2=b.const('f64', DISC_ACT_R))
    fb.op('JSLte', a=h, b=m, offset='ord')
    fb.op('Call2', dst=tf, fun=terrain, arg0=fac, arg1=z)
    fb.op('JAlways', offset='do_abort')
    fb.label('norm_chk')
    fb.op('Call3', dst=h, fun=dthreat, arg0=fac, arg1=ve, arg2=b.const('f64', DISC_THREAT_R))
    fb.op('JSLte', a=h, b=zero, offset='ord')
    fb.op('Call2', dst=tf, fun=terrain, arg0=fac, arg1=z)
    fb.op('Mul', dst=q, a=h, b=enter)
    fb.op('SDiv', dst=q, a=q, b=tf)
    fb.op('JSGte', a=m, b=q, offset='ord')
    fb.label('do_abort')
    _order_change(fb, b, cx, o, 'stop', cancel)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'dfail'), fb.dyn(ve), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'disc', [('f', fb.get(fac, 'kind')), ('act', 'abort'), ('tgt', ve), ('H', h),
                                         ('M', m), ('tf%', tf), ('n', un)])
    fb.op('JAlways', offset='ord')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
