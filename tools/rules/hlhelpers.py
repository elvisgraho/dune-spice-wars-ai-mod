"""Cached shared HashLink helper functions (`cx.emit_once`) and compact register-reusing emitters."""
from rules.common import B, FB, _state, _uid, ensure_global_map


def build_hl_fac_map(cx):
    """aimod_fac_map(top: ObjectMap, fac: dyn) -> ObjectMap: return top[fac], creating & storing an empty ObjectMap if absent."""
    om_t = cx.t('haxe.ds.ObjectMap')
    fb = FB(cx, [om_t, cx.t('dyn')], om_t)
    b = B(fb)
    r = fb.reg(om_t)
    fb.op('Null', dst=r)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    cur = b.call('haxe.ds.ObjectMap.get', 0, 1)
    fb.op('JNull', reg=cur, offset='mk')
    fb.op('Mov', dst=r, src=b.cast(cur, 'haxe.ds.ObjectMap'))
    fb.op('JAlways', offset='done')
    fb.label('mk')
    fb.op('New', dst=r)
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value, arg0=r)
    b.call('haxe.ds.ObjectMap.set', 0, 1, fb.dyn(r))
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=r)
    return fb.build()


def build_hl_throttle_ok(cx):
    """aimod_throttle_ok(mp: ObjectMap, key: dyn, period: f64) -> bool: True (and stamps State.time) if ready, else False."""
    fb = FB(cx, [cx.t('haxe.ds.ObjectMap'), cx.t('dyn'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    out = b.var_bool(False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    now = b.field(_state(fb, b, cx), 'time')
    last = b.call('haxe.ds.ObjectMap.get', 0, 1)
    fb.op('JNull', reg=last, offset='go')
    lf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=lf, src=last)
    fb.op('Sub', dst=lf, a=now, b=lf)
    fb.op('JSLt', a=lf, b=2, offset='done')
    fb.label('go')
    b.call('haxe.ds.ObjectMap.set', 0, 1, fb.dyn(now))
    fb.op('Bool', dst=out, value=True)
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    return fb.build()


def build_hl_annex_cost(cx):
    """aimod_annex_cost(st: ent.Structure, fac: ent.Faction, action: String) -> f64: sum of cost entries' qty (0 if none)."""
    oc = cx.fn('ent.comp.SiegeComponent.getOccupationActionCost')
    ft = cx.code.types[oc.type.value].definition
    fb = FB(cx, [cx.t('ent.Structure'), cx.t('ent.Faction'), cx.t('String')], cx.t('f64'))
    b = B(fb)
    dst, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    sg = b.field(0, 'siege')
    fb.op('JNull', reg=sg, offset='done')
    onull = fb.reg(ft.args[2].value)
    fb.op('Null', dst=onull)
    arr = fb.reg(ft.ret.value)
    fb.op('Call4', dst=arr, fun=oc.findex.value, arg0=sg, arg1=2, arg2=onull, arg3=1)
    fb.op('JNull', reg=arr, offset='done')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('lp')
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset='done')
    qd = fb.get(b.call('hl.types.ArrayObj.getDyn', arr, k), 'qty')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=qd, offset='lp')
    fb.op('SafeCast', dst=q, src=qd)
    fb.op('Add', dst=dst, a=dst, b=q)
    fb.op('JAlways', offset='lp')
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=dst)
    return fb.build()


def build_hl_has_trait(cx):
    """aimod_has_trait(obj: ent.Object, tid: String) -> bool: True when obj carries trait tid (TraitsManager.has)."""
    fb = FB(cx, [cx.t('ent.Object'), cx.t('String')], cx.t('bool'))
    b = B(fb)
    res = b.var_bool(False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    tm = b.call('ent.Object.get_traits', 0)
    fb.op('JNull', reg=tm, offset='done')
    hf = cx.fn('logic.TraitsManager.has')
    ha = [a.value for a in cx.code.types[hf.type.value].definition.args]
    regs = [tm, 1]
    for k in range(2, len(ha)):
        r = fb.reg(ha[k])
        fb.op('Null', dst=r)
        regs.append(r)
    fb.op('CallN', dst=res, fun=hf.findex.value, args=regs)
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    return fb.build()


def _clear_maps(fb, cx, df, names, regs=None):
    """Remove key `df` (dyn) from each global ObjectMap in `names`, reusing 2 registers (`mp`, `rm`)."""
    om_t = cx.t('haxe.ds.ObjectMap')
    mp, rm = regs if regs is not None else (fb.reg(om_t), fb.reg(cx.t('bool')))
    rm_fn = cx.fn('haxe.ds.ObjectMap.remove').findex.value
    for name in names:
        sk = _uid('crm')
        fb.op('GetGlobal', dst=mp, **{'global': ensure_global_map(cx, name)})
        fb.op('JNull', reg=mp, offset=sk)
        fb.op('Call2', dst=rm, fun=rm_fn, arg0=mp, arg1=df)
        fb.label(sk)
    return mp, rm


def _str_eq_any(fb, cx, s_reg, kinds, hit_lbl, i0, regs=None):
    """Jump to `hit_lbl` when String register `s_reg` matches any literal in `kinds`, reusing 5 scratch registers."""
    if regs is None:
        regs = (fb.reg(cx.t('bytes')), fb.reg(cx.t('i32')), fb.reg(cx.t('String')),
                fb.reg(cx.t('dyn')), fb.reg(cx.t('i32')))
    sb, sn, sr, sd, sc = regs
    alloc_fn = cx.fn('$String.__alloc__').findex.value
    cmp_fn = cx.fn('String.__compare').findex.value
    for k_ in kinds:
        fb.op('String', dst=sb, ptr=cx.s(k_))
        fb.op('Int', dst=sn, ptr=cx.code.add_i32(len(k_.encode('utf-16-le')) // 2).value)
        fb.op('Call2', dst=sr, fun=alloc_fn, arg0=sb, arg1=sn)
        fb.op('Mov', dst=sd, src=sr)
        fb.op('Call2', dst=sc, fun=cmp_fn, arg0=s_reg, arg1=sd)
        fb.op('JEq', a=sc, b=i0, offset=hit_lbl)
    return regs
