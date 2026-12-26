"""Defending airfield bypass fix for vanilla AIOrders.fillAttackSteps (Match #48).

In vanilla `logic.ai.AIOrders.fillAttackSteps` (coroutine state machine behind its two InstanceClosures), a `Defense(s)`
order on an attacked village `s` that has a standing working Airfield:
  1. Sets `query.excludeZone = s.get_zone().id` (banning `s`'s entire own zone).
  2. Checks `ent.Entity.isInAirfieldRange(s)` -> `true`.
  3. Sets `query.gameFlags = 1 | 4 | 4096` (requires an owned Airfield tile, bit 4) and `query.maxCost = 0.0`.
  4. Calls `logic.ai.AIOrders.findNearest(this, query, cb, co)` -> because `s`'s Airfield sits inside the excluded zone,
     the flood skips `s`'s own airfield circle and runs 300u+ across the map to the Main Base's airfield circle!

Wrapper on that exact `AIOrders.findNearest` call site (`gate_site` on `(controller, owner)` so `VANILLA_FACTIONS` stay
untouched): when `query.gameFlags & 4 != 0` and `query.excludeZone` is set (`>= 0`) to a zone owned by `this.controller.owner`
that contains a live owned structure with a standing working Airfield, clear `query.excludeZone = null` before invoking
vanilla `AIOrders.findNearest`. Fails safe to untouched vanilla on any null or error; 100% FoW-safe (reads only our own
zone, structures, and buildings).
"""
from rules.common import *  # noqa: F401,F403
from rules.vgate import gate_site

AF_FLAG = 4  # PathGrid gameFlags bit: InAirfieldRange


def _struct_has_working_af(fb, b, cx, s, fac, yes, no, include_struct=False):
    """Jump to `yes` when structure `s` has a standing working Airfield usable by `fac`, else jump to `no`.

    Checking `ent.Entity.canUseAirfield(s, fac)` directly on a village calls `ent.Structure.hasAirfield`, which only
    checks `bb.getAirfieldRange() > 0` without checking `bb.get_isWorking()`. Calling `canUseAirfield` on each
    `ent.BaseBuilding` in `s.buildings` invokes `ent.BaseBuilding.getAirfieldNoUseReason`, which checks both the parent
    structure's airfield usability and `bb.get_isWorking()`.
    """
    u = _uid('waf')
    z0 = b.const('f64', 0)
    if include_struct:
        fb.op('JSLte', a=b.call('ent.Structure.getAirfieldRange', s), b=z0, offset=u + 'b')
        se = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=se, src=s)
        fb.op('JTrue', cond=b.call('ent.Entity.canUseAirfield', se, fac), offset=yes)
        fb.label(u + 'b')
    blds = b.field(s, 'buildings')
    fb.op('JNull', reg=blds, offset=no)
    barr = b.cast(b.field(blds, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=barr, offset=no)
    bi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=bi, src=b.const('i32', 0))
    blen = b.field(barr, 'length')
    b.loop_head(u + 'l')
    fb.op('JSGte', a=bi, b=blen, offset=no)
    braw = b.call('hl.types.ArrayObj.getDyn', barr, bi)
    fb.op('Incr', dst=bi)
    bb = b.as_a(braw, 'ent.BaseBuilding', u + 'l')
    fb.op('JSLte', a=b.call('ent.BaseBuilding.getAirfieldRange', bb), b=z0, offset=u + 'l')
    bbe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=bbe, src=bb)
    fb.op('JTrue', cond=b.call('ent.Entity.canUseAirfield', bbe, fac), offset=yes)
    fb.op('JAlways', offset=u + 'l')


def _find_defaf_site(cx):
    """Locate the Defense(s) airfield `AIOrders.findNearest` Call4 inside `fillAttackSteps`'s coroutine state machine."""
    fas = cx.fn('logic.ai.AIOrders.fillAttackSteps')
    fac_fids = [op.df['fun'].value for op in fas.ops if op.op == 'InstanceClosure']
    if len(fac_fids) != 1:
        raise ValueError(f'defaf: expected 1 InstanceClosure in fillAttackSteps, found {len(fac_fids)}')
    f_fac = cx.code.fn(fac_fids[0])
    co_fids = [op.df['fun'].value for op in f_fac.ops if op.op == 'InstanceClosure']
    if len(co_fids) != 1:
        raise ValueError(f'defaf: expected 1 InstanceClosure in fillAttackSteps factory, found {len(co_fids)}')
    f_co = cx.code.fn(co_fids[0])
    fn_orig = cx.fn('logic.ai.AIOrders.findNearest')
    fn_id = fn_orig.findex.value
    iafr_id = cx.fn('ent.Entity.isInAirfieldRange').findex.value
    q_t = cx.code.types[fn_orig.type.value].definition.args[1].value
    ez_fi = cx.field(q_t, 'excludeZone')
    gf_fi = cx.field(q_t, 'gameFlags')
    ops = f_co.ops
    hits = []
    for i, op in enumerate(ops):
        if op.op != 'Call4' or op.df['fun'].value != fn_id:
            continue
        win_start = max(0, i - 150)
        ez_i = next(
            (k for k in range(win_start, i)
             if ops[k].op == 'SetField' and f_co.regs[ops[k].df['obj'].value].value == q_t
             and ops[k].df['field'].value == ez_fi),
            None,
        )
        if ez_i is None:
            continue
        af_i = next(
            (k for k in range(ez_i + 1, i)
             if ops[k].op == 'Call1' and ops[k].df['fun'].value == iafr_id),
            None,
        )
        if af_i is None:
            continue
        gf_i = next(
            (k for k in range(af_i + 1, i)
             if ops[k].op == 'SetField' and f_co.regs[ops[k].df['obj'].value].value == q_t
             and ops[k].df['field'].value == gf_fi),
            None,
        )
        if gf_i is not None:
            hits.append(op)
    if len(hits) != 1:
        raise ValueError(f'defaf: expected 1 Defense airfield findNearest site in fillAttackSteps, found {len(hits)}')
    return hits[0]


def build_defaf_fix(cx, helpers, new_ids):
    """Wrap fillAttackSteps's Defense airfield `AIOrders.findNearest` call to drop `excludeZone` on our own AF zone."""
    site = _find_defaf_site(cx)
    orig = cx.fn('logic.ai.AIOrders.findNearest')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    ret = ft.ret.value
    q_t = args[1]
    fb = FB(cx, args, ret, fun_type=orig.type.value)
    b = B(fb)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='orig')
    fb.op('JNull', reg=1, offset='orig')
    gf = b.field(1, 'gameFlags')
    fb.op('JNull', reg=gf, offset='orig')
    gfi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=gfi, src=gf)
    bit = fb.reg(cx.t('i32'))
    fb.op('And', dst=bit, a=gfi, b=b.const('i32', AF_FLAG))
    fb.op('JEq', a=bit, b=b.const('i32', 0), offset='orig')
    ez = b.field(1, 'excludeZone')
    fb.op('JNull', reg=ez, offset='orig')
    ezi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ezi, src=ez)
    fb.op('JSLt', a=ezi, b=b.const('i32', 0), offset='orig')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='orig')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='orig')
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    inst = b.field(gm, 'inst')
    fb.op('JNull', reg=inst, offset='orig')
    wld = b.field(inst, 'world')
    fb.op('JNull', reg=wld, offset='orig')
    z = b.call('world.World.getZoneByID', wld, ezi)
    fb.op('JNull', reg=z, offset='orig')
    fb.op('JNotEq', a=b.field(z, 'owner'), b=fac, offset='orig')
    zst = b.field(z, 'structures')
    fb.op('JNull', reg=zst, offset='orig')
    sarr = b.cast(b.field(zst, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sarr, offset='orig')
    si = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    slen = b.field(sarr, 'length')
    sv = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=sv)
    b.loop_head('sl')
    fb.op('JSGte', a=si, b=slen, offset='orig')
    sraw = b.call('hl.types.ArrayObj.getDyn', sarr, si)
    fb.op('Incr', dst=si)
    st = b.as_a(sraw, 'ent.Structure', 'sl')
    fb.op('Mov', dst=sv, src=st)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', sv), offset='sl')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', sv), b=fac, offset='sl')
    _struct_has_working_af(fb, b, cx, st, fac, 'hit', 'sl', include_struct=True)
    fb.label('hit')
    nul_ez = fb.reg(cx.field_type(q_t, 'excludeZone'))
    fb.op('Null', dst=nul_ez)
    fb.op('SetField', obj=1, field=cx.field(q_t, 'excludeZone'), src=nul_ez)
    _throttle(fb, b, cx, 'defaf', sv, 10, 'orig')
    _log_ev(fb, b, cx, helpers, 'defaf', [('f', fb.get(fac, 'kind')), ('s', sv), ('z', ezi)])
    fb.label('orig')
    fb.end_try(guard)
    res = fb.reg(ret)
    fb.op('Call4', dst=res, fun=orig.findex.value, arg0=0, arg1=1, arg2=2, arg3=3)
    fb.op('Ret', ret=res)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'defaf-fix': 1}
