"""Vernius signature espionage operation casting (Ambient Connection, Empirical Data, Hidden Backdoor)."""
from rules import bkstate as bks
from rules.armyclaims import _bk_target
from rules.common import ATTR_NOFIGHT, ATTR_OPBLOCK, _army_loop, _global_map, _my_armies, _uid

RULE_LOG_GROUP = 'opsbrain'
AMBIENT_MIN_MECH = 2   # min allied mechanical units fighting in an off-node zone for MAmbientConnection
EMPIRICAL_MIN_UNITS = 6  # min visible fighting units (any faction) in a zone for MEmpiricalData
BACKDOOR_MIN_MECH = 2  # min visible at-war hostile mechanical units fighting in a zone for MHiddenBackdoor


def _skip_if_on_grid(ops, zone, skip):
    """Jump to `skip` when `zone` is on or adjacent to Vernius's Nodal Network (units there are already Tethered)."""
    fb, b = ops.fb, ops.b
    fb.op('JTrue', cond=b.call('ent.Zone.isOnNeuralGrid', zone), offset=skip)
    ng = b.call('ent.Faction.get_neuralGrid', ops.fac)
    ng_ok = _uid('vng')
    fb.op('JNull', reg=ng, offset=ng_ok)
    fb.op('JTrue', cond=b.call('logic.faction.NeuralGrid.hasConnectedZoneNearby', ng, zone), offset=skip)
    fb.label(ng_ok)


def _count_own_mech(ops, armies, zone, *, near=None, rad=None, require_fighting=False):
    """i32 register: count of live non-harvester Vernius mechanical units in `zone` (and within `rad` of `near`)."""
    fb, b, cx = ops.fb, ops.b, ops.cx
    u = _uid('vom')
    cnt = b.var_i32(0)
    fb.op('JNull', reg=armies, offset=u + 'd')
    a = _army_loop(fb, b, armies, b.field(armies, 'length'), fb.reg(cx.t('i32')), u, u + 'd')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', a), b=ops.fac, offset=u)
    fb.op('JFalse', cond=b.call('ent.Unit.isMechanical', a), offset=u)
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', a), b=zone, offset=u)
    if near is not None and rad is not None:
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, near), b=b.const('f64', rad), offset=u)
    if require_fighting:
        fb.op('JFalse', cond=b.call('ent.Entity.isFighting', a), offset=u)
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset=u)
    fb.label(u + 'd')
    return cnt


def _count_hostile_mech(ops, state, armies, zone, *, near=None, rad=None, require_fighting=False):
    """i32 register: count of visible at-war hostile mechanical non-harvester units in `zone`."""
    fb, b, cx = ops.fb, ops.b, ops.cx
    u = _uid('vhm')
    cnt = b.var_i32(0)
    fb.op('JNull', reg=armies, offset=u + 'd')
    a = _army_loop(fb, b, armies, b.field(armies, 'length'), fb.reg(cx.t('i32')), u, u + 'd')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u)
    fb.op('JFalse', cond=b.call('ent.Unit.isMechanical', a), offset=u)
    owner = b.call('ent.Entity.get_owner', a)
    fb.op('JNull', reg=owner, offset=u)
    fb.op('JEq', a=owner, b=ops.fac, offset=u)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, ops.fac, owner), offset=u)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', a, ops.fac), offset=u)
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', a), b=zone, offset=u)
    if near is not None and rad is not None:
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, near), b=b.const('f64', rad), offset=u)
    if require_fighting:
        fb.op('JFalse', cond=b.call('ent.Entity.isFighting', a), offset=u)
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset=u)
    fb.label(u + 'd')
    return cnt


def field_fight(ops, lst, state, zone, ours, enemies, extra, miss, cast, *, bk_live=None, bk_zone=None):
    """Cast Vernius field-battle ops in a contested warzone:
      1. MHiddenBackdoor when >= 2 visible at-war hostile mechanical units are fighting in `zone`.
      2. MAmbientConnection when >= 2 allied mechanical units fight off the Nodal Network in `zone`."""
    fb, b = ops.fb, ops.b
    u = _uid('vff')
    ops.attr(zone, ATTR_NOFIGHT, miss)
    # 1) MHiddenBackdoor: hijack enemy mechanical units in this combat zone
    mhb = ops.held(lst, 'MHiddenBackdoor', u + 'amb')
    ops.active('MHiddenBackdoor', u + 'amb')
    ops.ztrait(zone, 'THiddenBackdoor', u + 'amb')
    if bk_live is not None:
        fb.op('JFalse', cond=bk_live, offset=u + 'hb_ok')
        if bk_zone is not None:
            fb.op('JNull', reg=bk_zone, offset=u + 'amb')
            fb.op('JNotEq', a=zone, b=bk_zone, offset=u + 'amb')
        else:
            fb.op('JAlways', offset=u + 'amb')
        fb.label(u + 'hb_ok')
    nhm = _count_hostile_mech(ops, state, enemies, zone, require_fighting=True)
    fb.op('JSLt', a=nhm, b=b.const('i32', BACKDOOR_MIN_MECH), offset=u + 'amb')
    ops.cast('MHiddenBackdoor', mhb, 'fight', u + 'amb', zone=zone, extra=extra + [('hm', fb.dyn(nhm))])
    fb.op('JAlways', offset=cast)

    # 2) MAmbientConnection (100 Intel): keep off-node Vernius mechanical units Tethered during combat
    fb.label(u + 'amb')
    mac = ops.held(lst, 'MAmbientConnection', miss)
    ops.active('MAmbientConnection', miss)
    ops.ztrait(zone, 'AmbientConnection', miss)
    ops.ztrait(zone, 'AmbientConnection_NotFake', miss)
    _skip_if_on_grid(ops, zone, miss)
    nom = _count_own_mech(ops, ours, zone)
    fb.op('JSLt', a=nom, b=b.const('i32', AMBIENT_MIN_MECH), offset=miss)
    ops.cast('MAmbientConnection', mac, 'fight', miss, zone=zone, extra=extra + [('om', fb.dyn(nom))])
    fb.op('JAlways', offset=cast)


def base_defense(ops, lst, state, casted):
    """Defend an owned active Main Base with MHiddenBackdoor when >= 2 visible at-war hostile mechanical
    units are fighting within BASEDEF_R of the base."""
    from rules.opsbrain.fieldops import BASEDEF_R

    fb, b, cx, fac = ops.fb, ops.b, ops.cx, ops.fac
    u = _uid('vbd')
    fb.op('JTrue', cond=casted, offset=u + 'end')
    mhb = ops.held(lst, 'MHiddenBackdoor', u + 'end')
    ops.active('MHiddenBackdoor', u + 'end')
    ours = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ours, offset=u + 'end')
    sarr = b.field(state, 'armies')
    fb.op('JNull', reg=sarr, offset=u + 'end')
    si = b.var_i32(0)
    se = fb.reg(cx.t('ent.Entity'))
    b.loop_head(u + 's')
    fb.op('JSGte', a=si, b=b.field(ours, 'length'), offset=u + 'end')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', ours, si), 'ent.Structure')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=s, offset=u + 's')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', s), offset=u + 's')
    fb.op('Mov', dst=se, src=s)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset=u + 's')
    zone = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=zone, offset=u + 's')
    ops.attr(zone, ATTR_OPBLOCK, u + 's')
    ops.attr(zone, ATTR_NOFIGHT, u + 's')
    ops.ztrait(zone, 'THiddenBackdoor', u + 's')
    nhm = _count_hostile_mech(ops, state, sarr, zone, near=se, rad=BASEDEF_R, require_fighting=True)
    fb.op('JSLt', a=nhm, b=b.const('i32', BACKDOOR_MIN_MECH), offset=u + 's')
    ops.cast('MHiddenBackdoor', mhb, 'basedef', u + 's', zone=zone, extra=[('s', se), ('hm', fb.dyn(nhm))])
    fb.op('Bool', dst=casted, value=True)
    fb.label(u + 'end')


def base_assault(ops, lst, state):
    """Support a live Phase-2 base assault with MAmbientConnection (off-node) and MHiddenBackdoor (vs mech defenders)."""
    from rules.opsbrain.fieldops import BREACH_R, _bk_cd, _bk_live_go

    fb, b, cx, fac, t = ops.fb, ops.b, ops.cx, ops.fac, ops.t
    u = _uid('vba')
    g = fb.try_()
    leader = _bk_target(fb, b, cx, fac, u + 'end')
    base = bks.camp_base(fb, b, cx, fac, leader, u + 'end')
    elapsed = b.var_f64(0)
    _bk_live_go(fb, b, cx, base, t, elapsed, u + 'end')
    zone = b.call('ent.Entity.get_zone', base)
    fb.op('JNull', reg=zone, offset=u + 'end')
    ops.attr(zone, ATTR_OPBLOCK, u + 'end')
    ops.attr(zone, ATTR_NOFIGHT, u + 'end')
    sarr = b.field(state, 'armies')
    fb.op('JNull', reg=sarr, offset=u + 'end')

    # 1) MAmbientConnection on off-node base assault when >= 2 Vernius mechanical units are at the base
    mac = ops.held(lst, 'MAmbientConnection', u + 'hb')
    ops.active('MAmbientConnection', u + 'hb')
    ops.ztrait(zone, 'AmbientConnection', u + 'hb')
    ops.ztrait(zone, 'AmbientConnection_NotFake', u + 'hb')
    _skip_if_on_grid(ops, zone, u + 'hb')
    bcac = _global_map(fb, b, cx, 'bcac')
    _bk_cd(fb, b, bcac, base, t, elapsed, u + 'hb', u + 'acg')
    nom = _count_own_mech(ops, sarr, zone, near=base, rad=BREACH_R)
    fb.op('JSLt', a=nom, b=b.const('i32', AMBIENT_MIN_MECH), offset=u + 'hb')
    ops.cast('MAmbientConnection', mac, 'basekill', u + 'hb', zone=zone, extra=[('om', fb.dyn(nom))])
    b.call('haxe.ds.ObjectMap.set', bcac, fb.dyn(base), fb.dyn(t))
    fb.op('JAlways', offset=u + 'end')

    # 2) MHiddenBackdoor when >= 2 visible at-war hostile mechanical units defend the base zone
    fb.label(u + 'hb')
    mhb = ops.held(lst, 'MHiddenBackdoor', u + 'end')
    ops.active('MHiddenBackdoor', u + 'end')
    ops.ztrait(zone, 'THiddenBackdoor', u + 'end')
    bchb = _global_map(fb, b, cx, 'bchb')
    _bk_cd(fb, b, bchb, base, t, elapsed, u + 'end', u + 'hbg')
    nhm = _count_hostile_mech(ops, state, sarr, zone, require_fighting=True)
    fb.op('JSLt', a=nhm, b=b.const('i32', BACKDOOR_MIN_MECH), offset=u + 'end')
    ops.cast('MHiddenBackdoor', mhb, 'basekill', u + 'end', zone=zone, extra=[('hm', fb.dyn(nhm))])
    b.call('haxe.ds.ObjectMap.set', bchb, fb.dyn(base), fb.dyn(t))
    fb.label(u + 'end')
    fb.end_try(g)


def empirical_scan(ops, lst, state, world, casted):
    """Cast MEmpiricalData on any active combat zone with >= 6 visible fighting units (any faction) for Knowledge."""
    fb, b, cx, fac = ops.fb, ops.b, ops.cx, ops.fac
    u = _uid('ved')
    g = fb.try_()
    fb.op('JTrue', cond=casted, offset=u + 'end')
    med = ops.held(lst, 'MEmpiricalData', u + 'end')
    ops.active('MEmpiricalData', u + 'end')
    fb.op('JNull', reg=world, offset=u + 'end')
    wza = b.cast(b.field(b.field(b.field(state, 'warzones'), 'warzones'), 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=wza, offset=u + 'end')
    sarr = b.field(state, 'armies')
    fb.op('JNull', reg=sarr, offset=u + 'end')
    wi = b.var_i32(0)
    nf = b.var_i32(0)
    aj = fb.reg(cx.t('i32'))
    b.loop_head(u + 'w')
    fb.op('JSGte', a=wi, b=b.field(wza, 'length'), offset=u + 'end')
    wz = b.cast(b.call('hl.types.ArrayObj.getDyn', wza, wi), 'logic.state.Warzone')
    fb.op('Incr', dst=wi)
    fb.op('JNull', reg=wz, offset=u + 'w')
    c = b.call('logic.state.Warzone.get_centroid', wz)
    fb.op('JNull', reg=c, offset=u + 'w')
    zone = b.call('world.World.getZoneAt', world, b.field(c, 'x'), b.field(c, 'y'))
    fb.op('JNull', reg=zone, offset=u + 'w')
    ops.attr(zone, ATTR_OPBLOCK, u + 'w')
    ops.attr(zone, ATTR_NOFIGHT, u + 'w')
    ops.ztrait(zone, 'TEmpiricalData', u + 'w')
    ops.ztrait(zone, 'TEmpiricalData_Fake', u + 'w')
    fb.op('Mov', dst=nf, src=b.const('i32', 0))
    a = _army_loop(fb, b, sarr, b.field(sarr, 'length'), aj, u + 'a', u + 'ad')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u + 'a')
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', a), b=zone, offset=u + 'a')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', a), offset=u + 'a')
    owner = b.call('ent.Entity.get_owner', a)
    fb.op('JEq', a=owner, b=fac, offset=u + 'cnt')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', a, fac), offset=u + 'a')
    fb.label(u + 'cnt')
    fb.op('Incr', dst=nf)
    fb.op('JAlways', offset=u + 'a')
    fb.label(u + 'ad')
    fb.op('JSLt', a=nf, b=b.const('i32', EMPIRICAL_MIN_UNITS), offset=u + 'w')
    ops.cast('MEmpiricalData', med, 'empirical', u + 'w', zone=zone, extra=[('nf', fb.dyn(nf))])
    fb.op('Bool', dst=casted, value=True)
    fb.label(u + 'end')
    fb.end_try(g)
    _ambient_scan(ops, lst, casted)


def _ambient_scan(ops, lst, casted):
    """Fallback cast for cheap 100-Intel MAmbientConnection on any off-node zone where >= 2 Vernius
    mechanical units are actively fighting (covers outnumbered fights, cross-border warzones where the
    warzone centroid lands in another zone, and off-node village sieges)."""
    fb, b, cx, fac = ops.fb, ops.b, ops.cx, ops.fac
    u = _uid('vas')
    g = fb.try_()
    fb.op('JTrue', cond=casted, offset=u + 'end')
    mac = ops.held(lst, 'MAmbientConnection', u + 'end')
    ops.active('MAmbientConnection', u + 'end')
    my, mlen = _my_armies(fb, b, fac, u + 'end')
    a = _army_loop(fb, b, my, mlen, fb.reg(cx.t('i32')), u + 'a', u + 'end')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u + 'a')
    fb.op('JFalse', cond=b.call('ent.Unit.isMechanical', a), offset=u + 'a')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', a), offset=u + 'a')
    zone = b.call('ent.Entity.get_zone', a)
    fb.op('JNull', reg=zone, offset=u + 'a')
    ops.attr(zone, ATTR_OPBLOCK, u + 'a')
    ops.attr(zone, ATTR_NOFIGHT, u + 'a')
    ops.ztrait(zone, 'AmbientConnection', u + 'a')
    ops.ztrait(zone, 'AmbientConnection_NotFake', u + 'a')
    _skip_if_on_grid(ops, zone, u + 'a')
    nom = _count_own_mech(ops, my, zone, require_fighting=True)
    fb.op('JSLt', a=nom, b=b.const('i32', AMBIENT_MIN_MECH), offset=u + 'a')
    ops.cast('MAmbientConnection', mac, 'ambient', u + 'a', zone=zone, extra=[('om', fb.dyn(nom))])
    fb.op('Bool', dst=casted, value=True)
    fb.label(u + 'end')
    fb.end_try(g)
