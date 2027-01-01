"""Smugglers Annex valuation helpers (Stakkanov non-adjacent-region bonus & special-region cap)."""
from rules.common import _has_trait, _uid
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
    """Price each owned village that would lose Stakkanov's active isolation bonus."""
    u = _uid('sop')
    loop, done = u + 'loop', u + 'done'
    losses = b.var_i32()
    fb.op('JFalse', cond=oper, offset=done)
    neighbors = b.field(z, 'neighbors')
    fb.op('JNull', reg=neighbors, offset=done)
    adjacent, near_base = b.var_bool(), b.var_bool()
    has_base = fb.reg(cx.t('bool'))
    i = b.var_i32()
    b.loop_head(loop)
    fb.op('JSGte', a=i, b=b.field(neighbors, 'length'), offset=u + 'score')
    other = b.cast(b.call('hl.types.ArrayObj.getDyn', neighbors, i), 'ent.Zone')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=other, offset=loop)
    fb.op('JNotEq', a=b.field(other, 'owner'), b=fac, offset=loop)
    fb.op('Bool', dst=adjacent, value=True)
    fb.op('Call2', dst=has_base, fun=hmb.findex.value, arg0=other, arg1=hnull)
    fb.op('JFalse', cond=has_base, offset=u + 'village')
    fb.op('Bool', dst=near_base, value=True)
    fb.label(u + 'village')
    village = b.call('ent.Zone.getVillage', other)
    fb.op('JNull', reg=village, offset=loop)
    _has_trait(fb, b, cx, village, 'OperativePassive_Bonus', u + 'loss')
    fb.op('JAlways', offset=loop)
    fb.label(u + 'loss')
    fb.op('Incr', dst=losses)
    fb.op('Sub', dst=sc, a=sc, b=b.const('f64', OPER_LOSS))
    fb.op('JAlways', offset=loop)
    fb.label(u + 'score')
    # Preserve the main-base preference only when no existing bonus is lost.
    fb.op('JSGt', a=losses, b=zi, offset=done)
    fb.op('JTrue', cond=near_base, offset=u + 'add')
    fb.op('JTrue', cond=adjacent, offset=done)
    fb.label(u + 'add')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', OPER_ADD))
    fb.label(done)
    return losses


def hook_setup(ctx):
    """Annex valuation hook (`setup` stage): detect isolated-village councillor (Stakkanov)."""
    ctx.oper = emit_stakkanov_setup(ctx.fb, ctx.b, ctx.cx, ctx.fac)


def hook_special_cap(ctx):
    """Annex valuation hook (`special_cap` stage): cap special-region Annex bonus for Smugglers."""
    emit_smugglers_special_cap(ctx.fb, ctx.b, ctx.cx, ctx.kd, ctx.spb, ctx.zi)


def hook_post_topology(ctx):
    """Annex valuation hook (`post_topology` stage): Stakkanov non-adjacent-region bonus."""
    ctx.isolation_losses = emit_stakkanov_bonus(ctx.fb, ctx.b, ctx.cx, ctx.fac, ctx.z, ctx.sc, ctx.oper,
                                               ctx.hmb, ctx.hnull, ctx.zi)
