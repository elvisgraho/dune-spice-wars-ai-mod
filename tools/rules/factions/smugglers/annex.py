"""Smugglers Annex valuation helpers (Stakkanov non-adjacent-region bonus & special-region cap)."""
from rules.common import _uid
from rules.factions.common import jump_if_councillor
from rules.factions.profiles import ANNEX_ISOLATED_COUNCILLORS, ANNEX_SPECIAL_CAP
from rules.thresholds import OPER_ADD, OPER_LOSS


def emit_stakkanov_setup(fb, b, cx, fac):
    """bool reg: True when `fac` holds any `ANNEX_ISOLATED_COUNCILLORS` councillor (e.g. Stakkanov)."""
    oper = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=oper, value=False)
    yes, done = _uid('sopy'), _uid('sopd')
    for key in ANNEX_ISOLATED_COUNCILLORS:
        jump_if_councillor(fb, b, cx, fac, key, yes)
    fb.op('JAlways', offset=done)
    fb.label(yes)
    fb.op('Bool', dst=oper, value=True)
    fb.label(done)
    return oper


def emit_smugglers_special_cap(fb, b, cx, kd, spb, zi):
    """Cap special-region Annex bonus `spb` for factions listed in `ANNEX_SPECIAL_CAP`."""
    cap = ANNEX_SPECIAL_CAP.get('Smugglers')
    if cap is None:
        return
    done = _uid('smcap')
    fb.op('JNull', reg=kd, offset=done)
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('Smugglers'))), b=zi, offset=done)
    fb.op('JSLte', a=spb, b=b.const('f64', cap), offset=done)
    fb.op('Mov', dst=spb, src=b.const('f64', cap))
    fb.label(done)


def emit_stakkanov_bonus(fb, b, cx, fac, z, sc, oper, hmb, hnull, zi):
    """Stakkanov (`oper`): isolated or main-base-adjacent + `OPER_ADD`; breaking an isolated village - `OPER_LOSS`."""
    done, onl, oiso, on2, obrk_l = (_uid(p) for p in ('sop', 'sonl', 'soiso', 'son2', 'sobrk'))
    oc, ocd, omb_l, oyes, obk = (_uid(p) for p in ('soc', 'socd', 'somb', 'soyes', 'sobk'))
    fb.op('JFalse', cond=oper, offset=done)
    onb = b.field(z, 'neighbors')
    fb.op('JNull', reg=onb, offset=done)
    ok1, ok2 = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    obrk = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=obrk, value=False)
    fb.op('Mov', dst=ok1, src=zi)
    b.loop_head(onl)
    fb.op('JSGte', a=ok1, b=b.field(onb, 'length'), offset=oiso)
    oz = b.cast(b.call('hl.types.ArrayObj.getDyn', onb, ok1), 'ent.Zone')
    fb.op('Incr', dst=ok1)
    fb.op('JNull', reg=oz, offset=onl)
    fb.op('JNotEq', a=b.field(oz, 'owner'), b=fac, offset=onl)
    # a region of ours next to the candidate: not isolated; is that region's village isolated now?
    fb.op('JNull', reg=b.call('ent.Zone.getVillage', oz), offset=onl)
    onb2 = b.field(oz, 'neighbors')
    fb.op('JNull', reg=onb2, offset=onl)
    fb.op('Mov', dst=ok2, src=zi)
    b.loop_head(on2)
    fb.op('JSGte', a=ok2, b=b.field(onb2, 'length'), offset=obrk_l)
    oz2 = b.cast(b.call('hl.types.ArrayObj.getDyn', onb2, ok2), 'ent.Zone')
    fb.op('Incr', dst=ok2)
    fb.op('JNull', reg=oz2, offset=on2)
    fb.op('JEq', a=b.field(oz2, 'owner'), b=fac, offset=onl)  # not isolated: no bonus to lose there
    fb.op('JAlways', offset=on2)
    fb.label(obrk_l)
    fb.op('Bool', dst=obrk, value=True)
    fb.op('JAlways', offset=onl)
    fb.label(oiso)
    # isolated or main-base-adjacent: scan all neighbours so array order cannot matter
    fb.op('JTrue', cond=obrk, offset=obk)
    saw_mb, saw_own_vil, omb = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=saw_mb, value=False)
    fb.op('Bool', dst=saw_own_vil, value=False)
    fb.op('Mov', dst=ok1, src=zi)
    b.loop_head(oc)
    fb.op('JSGte', a=ok1, b=b.field(onb, 'length'), offset=ocd)
    oz3 = b.cast(b.call('hl.types.ArrayObj.getDyn', onb, ok1), 'ent.Zone')
    fb.op('Incr', dst=ok1)
    fb.op('JNull', reg=oz3, offset=oc)
    fb.op('JNotEq', a=b.field(oz3, 'owner'), b=fac, offset=oc)
    fb.op('Call2', dst=omb, fun=hmb.findex.value, arg0=oz3, arg1=hnull)
    fb.op('JTrue', cond=omb, offset=omb_l)
    fb.op('Bool', dst=saw_own_vil, value=True)
    fb.op('JAlways', offset=oc)
    fb.label(omb_l)
    fb.op('Bool', dst=saw_mb, value=True)
    fb.op('JAlways', offset=oc)
    fb.label(ocd)
    fb.op('JTrue', cond=saw_mb, offset=oyes)
    fb.op('JTrue', cond=saw_own_vil, offset=done)
    fb.label(oyes)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', OPER_ADD))
    fb.op('JAlways', offset=done)
    fb.label(obk)
    fb.op('Sub', dst=sc, a=sc, b=b.const('f64', OPER_LOSS))
    fb.label(done)


def hook_setup(ctx):
    """Annex valuation hook (`setup` stage): detect isolated-village councillor (Stakkanov)."""
    ctx.oper = emit_stakkanov_setup(ctx.fb, ctx.b, ctx.cx, ctx.fac)


def hook_special_cap(ctx):
    """Annex valuation hook (`special_cap` stage): cap special-region Annex bonus for Smugglers."""
    emit_smugglers_special_cap(ctx.fb, ctx.b, ctx.cx, ctx.kd, ctx.spb, ctx.zi)


def hook_post_topology(ctx):
    """Annex valuation hook (`post_topology` stage): Stakkanov non-adjacent-region bonus."""
    emit_stakkanov_bonus(ctx.fb, ctx.b, ctx.cx, ctx.fac, ctx.z, ctx.sc, ctx.oper, ctx.hmb, ctx.hnull, ctx.zi)
