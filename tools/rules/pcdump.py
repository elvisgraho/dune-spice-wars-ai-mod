"""Late Plascrete factories out of full villages (aimod_pcdump), split out of rules/econ.py (rule-size limit)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.econ import PC_BUILD, PC_DUMP, PC_DUMP_T

PC_DUMP_FULL = 2500   # late-game full-village dump without net-rate requirement
PC_DUMP_NET = 45      # net Plascrete/day at or above which PC_DUMP triggers
PC_DUMP_SOLN = 40     # net Solari/day below which PlascreteFactory is demolished even on open-slot villages


def build_pcdump(cx, helpers):
    """aimod_pcdump(mil, dt), tick chain, every PC_DUMP_T s per faction: plascrete stock >= PC_DUMP ->
    (a) when pcn >= PC_DUMP_NET and soln < PC_DUMP_SOLN, demolish the first non-quirk PlascreteFactory even on a
    village with open slots (stops -20 Sol/day bleed); (b) else when pcn >= PC_DUMP_NET or pc >= PC_DUMP_FULL,
    demolish the first non-quirk PC_BUILD on a full village (no empty outpost slot). Log `pcdump` (s, k, pc)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _tick(fb, b, cx, t, PC_DUMP_T, 'end')
    pc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pc, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_PLASCRETE)))
    fb.op('JSLt', a=pc, b=b.const('f64', PC_DUMP), offset='end')
    pcn, soln = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pcn, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_PLASCRETE)))
    fb.op('Mov', dst=soln, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)))
    bleed = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=bleed, value=False)
    fb.op('JSLt', a=pcn, b=b.const('f64', PC_DUMP_NET), offset='chk_full')
    fb.op('JSGte', a=soln, b=b.const('f64', PC_DUMP_SOLN), offset='chk_go')
    fb.op('Bool', dst=bleed, value=True)
    fb.op('JAlways', offset='chk_go')
    fb.label('chk_full')
    fb.op('JSLt', a=pc, b=b.const('f64', PC_DUMP_FULL), offset='end')
    fb.label('chk_go')
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset='end')
    gk = cx.fn('logic.Upgrades.getKind')
    gkt = [a.value for a in cx.code.types[gk.type.value].definition.args]
    gkn = []
    for t_ in gkt[2:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        gkn.append(r_)
    ku = fb.reg(cx.code.types[gk.type.value].definition.ret.value)
    rm = cx.fn('logic.Upgrades.removeUpgrade')
    rmt = [a.value for a in cx.code.types[rm.type.value].definition.args]
    rmret = cx.code.types[rm.type.value].definition.ret.value
    inst = fb.reg(rmt[2])
    fb.op('Null', dst=inst)
    rr = fb.reg(rmret)
    uid = fb.reg(cx.t('i32'))
    se = fb.reg(cx.t('ent.Entity'))
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('s')
    fb.op('JSGte', a=i, b=b.field(ss, 'length'), offset='end')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=st, offset='s')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', st), offset='s')
    empty = b.call('ent.Structure.getEmptyOutpostSlots', st)
    fb.op('JTrue', cond=bleed, offset='s_up')
    fb.op('JSGt', a=empty, b=b.const('i32', 0), offset='s')
    fb.label('s_up')
    up = b.field(st, 'upgrades')
    fb.op('JNull', reg=up, offset='s')
    for k in PC_BUILD:
        nxt = _uid('pk')
        if k != 'PlascreteFactory':
            fb.op('JSGt', a=empty, b=b.const('i32', 0), offset=nxt)  # open-slot bleed dump only targets Solari-upkeep PlascreteFactory
        ks = fb.string(k)
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[up, ks] + gkn)
        fb.op('JNull', reg=ku, offset=nxt)
        fb.op('JSGt', a=b.call('logic.Upgrades.getUpgradeFactor', up, ks), b=b.const('f64', 1), offset=nxt)
        fb.op('SafeCast', dst=uid, src=fb.get(ku, 'uid'))
        fb.op('CallN', dst=rr, fun=rm.findex.value, args=[up, uid, inst])
        fb.op('Mov', dst=se, src=st)
        _log_ev(fb, b, cx, helpers, 'pcdump', [('f', fb.get(fac, 'kind')), ('s', se), ('k', ks), ('pc', pc)])
        fb.op('JAlways', offset='end')  # one per pass
        fb.label(nxt)
    fb.op('JAlways', offset='s')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
