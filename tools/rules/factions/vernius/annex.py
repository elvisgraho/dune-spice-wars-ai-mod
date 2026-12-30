"""Vernius Annex valuation helpers (Bronso single-neighbor chain-shaping bonus)."""
from rules.common import _uid
from rules.factions.common import jump_unless_councillor

BRONSO_CHAIN_ADD = 18.0  # Annex bonus when z borders exactly 1 own zone (-20% Authority + NeuralNode Airfield chain)


def emit_bronso_bonus(fb, b, cx, fac, z, sc):
    """Bronso Vernius: reward single-neighbor chain-shaping (`own_adj == 1`) with `+BRONSO_CHAIN_ADD`."""
    done, lp, chk = _uid('brd'), _uid('brl'), _uid('brc')
    jump_unless_councillor(fb, b, cx, fac, 'bronso', done)
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset=done)
    idx, own_adj = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=idx, src=b.const('i32', 0))
    fb.op('Mov', dst=own_adj, src=b.const('i32', 0))
    b.loop_head(lp)
    fb.op('JSGte', a=idx, b=b.field(nb, 'length'), offset=chk)
    oz = b.cast(b.call('hl.types.ArrayObj.getDyn', nb, idx), 'ent.Zone')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=oz, offset=lp)
    fb.op('JNotEq', a=b.field(oz, 'owner'), b=fac, offset=lp)
    fb.op('Incr', dst=own_adj)
    fb.op('JAlways', offset=lp)
    fb.label(chk)
    fb.op('JNotEq', a=own_adj, b=b.const('i32', 1), offset=done)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', BRONSO_CHAIN_ADD))
    fb.label(done)


def hook_post_topology(ctx):
    """Annex valuation hook (`post_topology` stage): Bronso single-neighbor chain bonus."""
    emit_bronso_bonus(ctx.fb, ctx.b, ctx.cx, ctx.fac, ctx.z, ctx.sc)
