"""Corrino MInterdictionZone operation targeting and base-kill casting.

Strictly filters target villages to reconned enemy villages that actually hold an Airfield
(preferred) or Refinery, eliminating EReason 285 `NeedAirfieldOrRefinery` opfails.
"""
from rules import bkstate as bks
from rules.armyclaims import _bk_target
from rules.common import _global_map, _uid

RULE_LOG_GROUP = 'opsbrain'
FIELD_IZ_R = 500.0  # MInterdictionZone field-battle / siege search radius for enemy Airfield / Refinery


def _pick_iz_village(fb, b, cx, o_, fac, target_fac, ref_ent, max_d, opblock, none):
    """Find `target_fac`'s best reconned village holding an Airfield (preferred) or Refinery (EReason 285
    `NeedAirfieldOrRefinery` guard), nearest to `ref_ent` (within `max_d` if > 0), with no opblock or existing
    TInterdictionZone. Returns `ent.Structure` reg, or jumps to `none`."""
    u = _uid('izv')
    sts = b.cast(fb.get(target_fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=none)
    iv = fb.reg(cx.t('ent.Structure'))
    vve = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=iv)
    bd, vk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bd, src=b.const('f64', 1 << 20))
    ii = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ii, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=ii, b=b.field(sts, 'length'), offset=u + 'd')
    vv = b.cast(b.call('hl.types.ArrayObj.getDyn', sts, ii), 'ent.Structure')
    fb.op('Incr', dst=ii)
    fb.op('JNull', reg=vv, offset=u + 'l')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', vv), offset=u + 'l')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', vv, fac), offset=u + 'l')
    fb.op('Mov', dst=vve, src=vv)
    vz = b.call('ent.Entity.get_zone', vve)
    fb.op('JNull', reg=vz, offset=u + 'l')
    fb.op('JNotEq', a=b.field(vz, 'owner'), b=target_fac, offset=u + 'l')
    # HAbility.noUseReasonOn checks the zone's main structure. A named Airfield
    # upgrade alone does not establish that the building provides airfield range.
    fb.op('JNotEq', a=b.call('ent.Zone.getMainStructure', vz), b=vv, offset=u + 'l')
    o_.attr(vz, opblock, u + 'l')
    o_.ztrait(vz, 'TInterdictionZone', u + 'l')
    fb.op('Mov', dst=vk, src=b.call('ent.Entity.getDistTo', vve, ref_ent))
    if max_d > 0:
        fb.op('JSGt', a=vk, b=b.const('f64', max_d), offset=u + 'l')
    fb.op('JFalse', cond=b.call('ent.Structure.hasAirfield', vv), offset=u + 'rf')
    fb.op('Sub', dst=vk, a=vk, b=b.const('f64', 10000))  # Airfield strongly preferred over Refinery
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'rf')
    fb.op('JNull', reg=b.call('ent.Structure.get_refinery', vv), offset=u + 'l')
    fb.label(u + 'ok')
    fb.op('JSGte', a=vk, b=bd, offset=u + 'l')
    fb.op('Mov', dst=bd, src=vk)
    fb.op('Mov', dst=iv, src=vv)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')
    fb.op('JNull', reg=iv, offset=none)
    return iv


def _bk_corrino_ops(fb, b, cx, o_, lst, fac, t, state, opblock):
    """Corrino base-kill op during locked-in live strike: MInterdictionZone on leader's nearest reconned Airfield
    (or Refinery) village, blocking Shuttle reinforcements without triggering NeedAirfieldOrRefinery."""
    # opsbrain/fieldops re-exports this module during package initialization.
    from rules.opsbrain.fieldops import BREACH_R, _bk_cd, _bk_live_go, _bk_wave_arrival

    g = fb.try_()
    kl = _bk_target(fb, b, cx, fac, 'co_end')
    kbe = bks.camp_base(fb, b, cx, fac, kl, 'co_end')
    miz = o_.held(lst, 'MInterdictionZone', 'co_end')
    ct = fb.reg(cx.t('f64'))
    _bk_live_go(fb, b, cx, kbe, t, ct, 'co_end')
    bciz = _global_map(fb, b, cx, 'bciz')
    _bk_cd(fb, b, bciz, kbe, t, ct, 'co_end', 'co_izg')
    _bk_wave_arrival(fb, b, cx, state, kl, kbe, 'co_a', 'co_end', 'co_end', march_ok=True, rad=BREACH_R)
    iv = _pick_iz_village(fb, b, cx, o_, fac, kl, kbe, 0, opblock, 'co_end')
    o_.cast('MInterdictionZone', miz, 'basekill', 'co_end', struct=iv, extra=[('tgt', kbe)])
    b.call('haxe.ds.ObjectMap.set', bciz, fb.dyn(kbe), fb.dyn(t))
    fb.label('co_end')
    fb.end_try(g)
