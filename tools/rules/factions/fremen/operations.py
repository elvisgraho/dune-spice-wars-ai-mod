"""Fremen combat and distraction mission casting (Hiding Tracks, Awaken the People)."""
from rules.common import ATTR_OPBLOCK, RETREAT, _new_array, _ratio

RULE_LOG_GROUP = 'opsbrain'
AWAKE_HOPS = 2  # Awaken the People: on a village of the target's owner at least this many zones from our target


def escape_fight(ops, lst, zone, retreat_val, mpow, hpow, miss, cast):
    """Cast Hiding Tracks (MSandCloak) to break off a fight our retreat check is leaving."""
    fb, b = ops.fb, ops.b
    fb.op('JSGt', a=retreat_val, b=_ratio(fb, b, RETREAT), offset=miss)
    mhe = ops.held(lst, 'MSandCloak', miss)
    ops.cast('MSandCloak', mhe, 'escape', miss, zone=zone, extra=[('B%', retreat_val), ('M', mpow), ('H', hpow)])
    fb.op('JAlways', offset=cast)


def field_fight(ops, lst, zone, extra, miss, cast):
    """Cast Hiding Tracks (MSandCloak) to support a live field fight."""
    mh = ops.held(lst, 'MSandCloak', miss)
    ops.cast('MSandCloak', mh, 'fight', miss, zone=zone, extra=extra)
    ops.fb.op('JAlways', offset=cast)


def distract_siege(ops, lst, zone, target_struct, target_ent, target_owner, miss, cast):
    """Cast Awaken the People (MAwakePeople) from Regroup on another reconned village of the target's owner.

    A revolt cancels our own Liberate. Protect other active sieges too, then try
    reconned villages at least AWAKE_HOPS away in order of increasing distance.
    """
    fb, b, cx, fac = ops.fb, ops.b, ops.cx, ops.fac
    maw = ops.held(lst, 'MAwakePeople', miss)
    ops.active('MAwakePeople', miss)
    tried = _new_array(fb, b, cx)
    attempt = b.var_i32()
    b.loop_head('fr_pick')
    sdist = b.call('ent.Zone.calcDistanceFrom', zone)
    fb.op('JNull', reg=sdist, offset=miss)
    osts = b.cast(fb.get(target_owner, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=osts, offset=miss)
    av = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=av)
    abd, adz, ai_, azid = (fb.reg(cx.t('i32')) for _ in range(4))
    fb.op('Mov', dst=abd, src=b.const('i32', 999))
    fb.op('Mov', dst=ai_, src=b.const('i32', 0))
    b.loop_head('fr_awl')
    fb.op('JSGte', a=ai_, b=b.field(osts, 'length'), offset='fr_awd')
    vv = b.cast(b.call('hl.types.ArrayObj.getDyn', osts, ai_), 'ent.Structure')
    fb.op('Incr', dst=ai_)
    fb.op('JNull', reg=vv, offset='fr_awl')
    fb.op('JEq', a=vv, b=target_struct, offset='fr_awl')
    fb.op('JFalse', cond=b.call('ent.Structure.isVillage', vv), offset='fr_awl')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', vv, fac), offset='fr_awl')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', vv), offset='fr_awl')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', tried, fb.dyn(vv)), offset='fr_awl')
    siege = b.field(vv, 'siege')
    fb.op('JNull', reg=siege, offset='fr_free')
    fb.op('JEq', a=b.field(siege, 'besiegingFaction'), b=fac, offset='fr_awl')
    fb.op('JEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', siege), b=fac, offset='fr_awl')
    fb.label('fr_free')
    fb.op('JTrue', cond=b.call('ent.Structure.isRebelling', vv), offset='fr_awl')  # opfail AlreadyRebelling
    vve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=vve, src=vv)
    vz2 = b.call('ent.Entity.get_zone', vve)
    fb.op('JNull', reg=vz2, offset='fr_awl')
    fb.op('JNotEq', a=b.field(vz2, 'owner'), b=target_owner, offset='fr_awl')  # its own village (not a guest HQ)
    fb.op('Mov', dst=azid, src=b.field(vz2, 'id'))
    fb.op('JSGte', a=azid, b=b.field(sdist, 'length'), offset='fr_awl')
    fb.op('JSLt', a=azid, b=b.const('i32', 0), offset='fr_awl')
    fb.op('SafeCast', dst=adz, src=b.call('hl.types.ArrayBytes_Int.getDyn', sdist, azid))
    fb.op('JSLt', a=adz, b=b.const('i32', AWAKE_HOPS), offset='fr_awl')
    fb.op('JSGte', a=adz, b=abd, offset='fr_awl')
    ops.attr(vz2, ATTR_OPBLOCK, 'fr_awl')
    fb.op('Mov', dst=abd, src=adz)
    fb.op('Mov', dst=av, src=vv)
    fb.op('JAlways', offset='fr_awl')
    fb.label('fr_awd')
    fb.op('JNull', reg=av, offset=miss)
    b.call('hl.types.ArrayObj.push', tried, fb.dyn(av))
    fb.op('Incr', dst=attempt)
    ops.cast('MAwakePeople', maw, 'distract', 'fr_pick', struct=av,
             extra=[('tgt', target_ent), ('hops', fb.dyn(abd)), ('attempt', fb.dyn(attempt))])
    fb.op('JAlways', offset=cast)
