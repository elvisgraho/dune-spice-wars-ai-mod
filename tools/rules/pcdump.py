"""Late Plascrete factories out of full villages (aimod_pcdump), split out of rules/econ.py (rule-size limit)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.econ import PC_BUILD, PC_DUMP, PC_DUMP_T
from rules.isai import emit_midgame_grace

PC_DUMP_FULL = 2500     # late-game full-village dump without net-rate requirement
PC_DUMP_NET = 45        # net Plascrete/day at or above which PC_DUMP triggers
PC_DUMP_SOLN = 40       # net Solari/day below which PlascreteFactory is demolished even on open-slot villages
PC_DUMP_HARD = 1500     # Plascrete stock at which non-quirk open-slot dump fires (with net >= 80 or soln < 40)
PC_DUMP_QUIRK_HARD = 2000  # Plascrete stock (with net >= 80) at which GlassSculptors/Industrious/Minerals can fallback-dump
PC_DUMP_HARD_NET = 80   # net Plascrete/day threshold for hard Plascrete dump (allows open-slot & fallback quirk dump)
PC_DUMP_QUIRK_FCT = 2.0 # min getUpgradeFactor for true Plascrete resource/region quirk (Minerals=2.0, R_MountIdaho=3.0)


def _emit_has_pc_quirk(fb, b, cx, st, has_q, has_ind):
    """Set `has_q = True` if `st.villageTraits.array` contains `'GlassSculptors'` or `'Industrious'`,
    and `has_ind = True` if it contains `'Industrious'`."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    u = _uid('pcg')
    done, lp, chk_i = u + 'd', u + 'l', u + 'i'
    fb.op('Bool', dst=has_q, value=False)
    fb.op('Bool', dst=has_ind, value=False)
    vt = b.field(st, 'villageTraits')
    fb.op('JNull', reg=vt, offset=done)
    arr = b.cast(b.field(vt, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=done)
    idx = fb.reg(i32)
    fb.op('Mov', dst=idx, src=zi)
    vlen = b.field(arr, 'length')
    b.loop_head(lp)
    fb.op('JSGte', a=idx, b=vlen, offset=done)
    tid = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, idx), 'String')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=tid, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', tid, fb.dyn(fb.string('GlassSculptors'))), b=zi, offset=chk_i)
    fb.op('Bool', dst=has_q, value=True)
    fb.op('JAlways', offset=lp)
    fb.label(chk_i)
    fb.op('JNotEq', a=b.call('String.__compare', tid, fb.dyn(fb.string('Industrious'))), b=zi, offset=lp)
    fb.op('Bool', dst=has_q, value=True)
    fb.op('Bool', dst=has_ind, value=True)
    fb.op('JAlways', offset=lp)
    fb.label(done)


def build_pcdump(cx, helpers):
    """aimod_pcdump(mil, dt), tick chain, every PC_DUMP_T s per faction: plascrete stock >= PC_DUMP ->
    (a) when `bleed` (pcn >= PC_DUMP_NET and soln < PC_DUMP_SOLN) or `hard` (pc >= PC_DUMP_HARD and
    (pcn >= PC_DUMP_HARD_NET or soln < PC_DUMP_SOLN)), demolish PlascreteFactory even on open-slot villages;
    (b) else when pcn >= PC_DUMP_NET or pc >= PC_DUMP_FULL, demolish PC_BUILD on a full village.
    Protects only single-copy true Plascrete quirk factories (`GlassSculptors` or `fct >= 2.0` Minerals/MountIdaho),
    never Corrino 1-hop / Industrious / IngeniousMind (`fct < 2.0`) or duplicate factories (`count >= 2`), and under
    `hard` falls back to demolishing a protected quirk factory if no unprotected candidate exists. Log `pcdump`."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _tick(fb, b, cx, t, PC_DUMP_T, 'end')
    emit_midgame_grace(fb, b, cx, fac, t, 'end')
    pc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pc, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_PLASCRETE)))
    fb.op('JSLt', a=pc, b=b.const('f64', PC_DUMP), offset='end')
    pcn, soln = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pcn, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_PLASCRETE)))
    fb.op('Mov', dst=soln, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)))
    bleed, hard, qhard = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=bleed, value=False)
    fb.op('Bool', dst=hard, value=False)
    fb.op('Bool', dst=qhard, value=False)
    fb.op('JSLt', a=pcn, b=b.const('f64', PC_DUMP_NET), offset='chk_hard')
    fb.op('JSGte', a=soln, b=b.const('f64', PC_DUMP_SOLN), offset='chk_hard')
    fb.op('Bool', dst=bleed, value=True)
    fb.label('chk_hard')
    fb.op('JSLt', a=pc, b=b.const('f64', PC_DUMP_HARD), offset='chk_gate')
    fb.op('JSGte', a=pcn, b=b.const('f64', PC_DUMP_HARD_NET), offset='set_hard')
    fb.op('JSGte', a=soln, b=b.const('f64', PC_DUMP_SOLN), offset='chk_gate')
    fb.label('set_hard')
    fb.op('Bool', dst=hard, value=True)
    fb.op('JSLt', a=pc, b=b.const('f64', PC_DUMP_QUIRK_HARD), offset='chk_gate')
    fb.op('JSLt', a=pcn, b=b.const('f64', PC_DUMP_HARD_NET), offset='chk_gate')
    fb.op('Bool', dst=qhard, value=True)
    fb.label('chk_gate')
    fb.op('JTrue', cond=bleed, offset='chk_go')
    fb.op('JTrue', cond=hard, offset='chk_go')
    fb.op('JSGte', a=pcn, b=b.const('f64', PC_DUMP_NET), offset='chk_go')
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
    gkc = cx.fn('logic.Upgrades.getKindCount')
    gkc_nref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=gkc_nref)
    kcnt = fb.reg(cx.t('i32'))
    has_g, has_ind = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    rm = cx.fn('logic.Upgrades.removeUpgrade')
    rmt = [a.value for a in cx.code.types[rm.type.value].definition.args]
    rmret = cx.code.types[rm.type.value].definition.ret.value
    inst = fb.reg(rmt[2])
    fb.op('Null', dst=inst)
    rr = fb.reg(rmret)
    uid = fb.reg(cx.t('i32'))
    se = fb.reg(cx.t('ent.Entity'))
    fb_up = fb.reg(rmt[0])
    fb_st = fb.reg(cx.t('ent.Structure'))
    fb_ks = fb.reg(cx.t('String'))
    fb_uid = fb.reg(cx.t('i32'))
    fb.op('Null', dst=fb_up)
    fb.op('Null', dst=fb_st)
    fb.op('Null', dst=fb_ks)
    fb.op('Mov', dst=fb_uid, src=b.const('i32', 0))
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('s')
    fb.op('JSGte', a=i, b=b.field(ss, 'length'), offset='after_loop')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=st, offset='s')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', st), offset='s')
    empty = b.call('ent.Structure.getEmptyOutpostSlots', st)
    fb.op('JTrue', cond=bleed, offset='s_up')
    fb.op('JTrue', cond=hard, offset='s_up')
    fb.op('JSGt', a=empty, b=b.const('i32', 0), offset='s')
    fb.label('s_up')
    up = b.field(st, 'upgrades')
    fb.op('JNull', reg=up, offset='s')
    for k in PC_BUILD:
        nxt, demo, prot = _uid('pk'), _uid('pd'), _uid('pp')
        if k != 'PlascreteFactory':
            fb.op('JSGt', a=empty, b=b.const('i32', 0), offset=nxt)  # open-slot bleed/hard dump only targets Solari-upkeep PlascreteFactory
        ks = fb.string(k)
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[up, ks] + gkn)
        fb.op('JNull', reg=ku, offset=nxt)
        fb.op('Call3', dst=kcnt, fun=gkc.findex.value, arg0=up, arg1=ks, arg2=gkc_nref)
        _emit_has_pc_quirk(fb, b, cx, st, has_g, has_ind)
        fb.op('JSGte', a=kcnt, b=b.const('i32', 3), offset=demo)  # 3+ factories: always demolish first
        fb.op('JSLt', a=kcnt, b=b.const('i32', 2), offset=nxt + 'q')
        fb.op('JTrue', cond=has_ind, offset=prot)  # Industrious grants +1 limit: protect 2nd factory until qhard
        fb.op('JAlways', offset=demo)
        fb.label(nxt + 'q')
        fb.op('JSGte', a=b.call('logic.Upgrades.getUpgradeFactor', up, ks), b=b.const('f64', PC_DUMP_QUIRK_FCT), offset=prot)
        fb.op('JTrue', cond=has_g, offset=prot)
        fb.op('JAlways', offset=demo)
        fb.label(prot)
        fb.op('JFalse', cond=qhard, offset=nxt)
        fb.op('JNotNull', reg=fb_up, offset=nxt)
        fb.op('Mov', dst=fb_up, src=up)
        fb.op('Mov', dst=fb_st, src=st)
        fb.op('Mov', dst=fb_ks, src=ks)
        fb.op('SafeCast', dst=fb_uid, src=fb.get(ku, 'uid'))
        fb.op('JAlways', offset=nxt)
        fb.label(demo)
        fb.op('SafeCast', dst=uid, src=fb.get(ku, 'uid'))
        fb.op('CallN', dst=rr, fun=rm.findex.value, args=[up, uid, inst])
        fb.op('Mov', dst=se, src=st)
        _log_ev(fb, b, cx, helpers, 'pcdump', [('f', fb.get(fac, 'kind')), ('s', se), ('k', ks), ('pc', pc)])
        fb.op('JAlways', offset='end')  # one per pass
        fb.label(nxt)
    fb.op('JAlways', offset='s')
    fb.label('after_loop')
    fb.op('JNull', reg=fb_up, offset='end')
    fb.op('CallN', dst=rr, fun=rm.findex.value, args=[fb_up, fb_uid, inst])
    fb.op('Mov', dst=se, src=fb_st)
    _log_ev(fb, b, cx, helpers, 'pcdump', [('f', fb.get(fac, 'kind')), ('s', se), ('k', fb_ks), ('pc', pc)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
