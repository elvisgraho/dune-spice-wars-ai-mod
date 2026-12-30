"""Deep-desert ring test (aimod_ddclean / aimod_ddhold), split out of rules/siege.py (rule-size limit)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers

RULE_LOG_GROUP = 'ddclean'


def build_ddclean(cx, strict=False, threat=None):
    """aimod_ddclean(fac, zone) -> true when fac can gain deep deserts by surrounding them (attribute DD_ATB, or kind
    Fremen before it) and the zone borders an unowned deep desert that is an uncontested ring in progress: one of its
    neighbours is already ours, no other faction's main-base zone borders it, and every neighbour with a village
    still missing (the zone itself excluded) is neutral and farther than DD_BASE_R from other factions' main bases,
    within supply reach (common._unreach) and without an at-war stack at it (aimod_threat within LOCAL, when built
    with threat): an unfavourable ring is dropped, not pursued at all costs (user).
    Used by raid / the pillage press (never pillage such a village: Devastated, cost doubled).
    strict=True: aimod_ddhold, the Annex hold's test: the attribute itself (before it a ring yields nothing) and at
    most DD_HOLD_MISS villages missing besides the zone (a far-off ring doesn't freeze every other Annex)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Zone')], cx.t('bool'))
    b = B(fb)
    ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ok, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    zi = b.const('i32', 0)
    gobj = fb.reg(cx.code.types[cx.fn('ent.Object.hasAttribute').type.value].definition.args[0].value)
    fb.op('Mov', dst=gobj, src=0)
    has = cx.fn('ent.Object.hasAttribute')
    hat = [a.value for a in cx.code.types[has.type.value].definition.args]
    href, hfac = fb.reg(hat[2]), fb.reg(hat[3])
    fb.op('Null', dst=href)
    fb.op('Null', dst=hfac)
    hres = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=hres, fun=has.findex.value, arg0=gobj, arg1=b.const('i32', DD_ATB), arg2=href, arg3=hfac)
    fb.op('JTrue', cond=hres, offset='cap')
    if strict:
        fb.op('JAlways', offset='end')
    kd = b.field(0, 'kind')
    fb.op('JNull', reg=kd, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('Fremen'))), b=zi, offset='end')
    fb.label('cap')
    hmb = cx.fn('ent.Zone.hasMainBase')
    hnull = fb.reg(cx.code.types[hmb.type.value].definition.args[1].value)
    fb.op('Null', dst=hnull)
    hm, ours = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    facs = b.cast(fb.get(_state(fb, b, cx), 'factions', 'array'), 'hl.types.ArrayObj')
    br = b.const('f64', DD_BASE_R)
    k1, k2, k3, k4 = (fb.reg(cx.t('i32')) for _ in range(4))
    zn = b.field(1, 'neighbors')
    fb.op('JNull', reg=zn, offset='end')
    fb.op('Mov', dst=k1, src=zi)
    b.loop_head('d')
    fb.op('JSGte', a=k1, b=b.field(zn, 'length'), offset='end')
    dz = b.cast(b.call('hl.types.ArrayObj.getDyn', zn, k1), 'ent.Zone')
    fb.op('Incr', dst=k1)
    fb.op('JNull', reg=dz, offset='d')
    fb.op('JFalse', cond=b.call('ent.Zone.isDeepDesert', dz), offset='d')
    fb.op('JEq', a=b.field(dz, 'owner'), b=0, offset='d')
    fb.op('Bool', dst=ours, value=False)
    nmiss = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nmiss, src=zi)
    dn = b.field(dz, 'neighbors')
    fb.op('JNull', reg=dn, offset='d')
    fb.op('Mov', dst=k2, src=zi)
    b.loop_head('e')
    fb.op('JSGte', a=k2, b=b.field(dn, 'length'), offset='ed')
    mz = b.cast(b.call('hl.types.ArrayObj.getDyn', dn, k2), 'ent.Zone')
    fb.op('Incr', dst=k2)
    fb.op('JNull', reg=mz, offset='e')
    fb.op('JEq', a=mz, b=1, offset='e')  # the zone itself
    mo = b.field(mz, 'owner')
    fb.op('JNotEq', a=mo, b=0, offset='nm')
    fb.op('Bool', dst=ours, value=True)
    fb.op('JAlways', offset='e')
    fb.label('nm')
    fb.op('Call2', dst=hm, fun=hmb.findex.value, arg0=mz, arg1=hnull)
    fb.op('JTrue', cond=hm, offset='d')  # another faction's main base borders it: never ours
    mv = b.call('ent.Zone.getVillage', mz)
    fb.op('JNull', reg=mv, offset='e')  # no village: not counted by updateOwner
    fb.op('JNotNull', reg=mo, offset='d')  # another faction holds a missing neighbour: contested
    # not favourable: a missing neighbour out of supply reach (our last order on it died in Waiting) or with an at-war
    # stack at / heading to it -> no ring in progress there (the hold releases, raids may take it)
    mvu = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=mvu, src=mv)
    _unreach(fb, b, cx, mvu, b.field(_state(fb, b, cx), 'time'), 'd', 0)
    if threat is not None:
        thq = fb.reg(cx.t('f64'))
        fb.op('Call3', dst=thq, fun=threat, arg0=0, arg1=mvu, arg2=b.const('f64', LOCAL))
        fb.op('JSGt', a=thq, b=b.const('f64', 0), offset='d')
    fb.op('JNull', reg=facs, offset='miss')
    mve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=mve, src=mv)
    fb.op('Mov', dst=k3, src=zi)
    b.loop_head('f')
    fb.op('JSGte', a=k3, b=b.field(facs, 'length'), offset='miss')
    of = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k3), 'ent.Faction')
    fb.op('Incr', dst=k3)
    fb.op('JNull', reg=of, offset='f')
    fb.op('JEq', a=of, b=0, offset='f')
    mbs = b.field(of, 'mainBases')
    fb.op('JNull', reg=mbs, offset='f')
    fb.op('Mov', dst=k4, src=zi)
    b.loop_head('g')
    fb.op('JSGte', a=k4, b=b.field(mbs, 'length'), offset='f')
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k4), 'ent.Entity')
    fb.op('Incr', dst=k4)
    fb.op('JNull', reg=mb, offset='g')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', mve, mb), b=br, offset='d')  # near an enemy base: contested
    fb.op('JAlways', offset='g')
    fb.label('miss')  # a neutral missing village, clear of enemy bases
    fb.op('Incr', dst=nmiss)
    fb.op('JAlways', offset='e')
    fb.label('ed')
    fb.op('JFalse', cond=ours, offset='d')  # ring not started from our land
    if strict:
        fb.op('JSGt', a=nmiss, b=b.const('i32', DD_HOLD_MISS), offset='d')
    fb.op('Bool', dst=ok, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=ok)
    return fb.build()
