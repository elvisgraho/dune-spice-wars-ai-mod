"""Atreides Annex valuation helpers (Young Paul Sietch priority)."""
from rules.common import _uid
from rules.factions.common import jump_unless_councillor

ANNEX_SIETCH_PAUL = 20.0  # extra pre-cost Annex bonus for Sietch regions with Young Paul (+2 Auth/day per allied Sietch)


def emit_paul_sietch_bonus(fb, b, cx, fac, sc):
    """Young Paul: add `+ANNEX_SIETCH_PAUL` to `sc` inside the sietch-present branch (`Zone.getSietch(z) != null`)."""
    done = _uid('psp')
    jump_unless_councillor(fb, b, cx, fac, 'paul', done)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', ANNEX_SIETCH_PAUL))
    fb.label(done)


def hook_sietch(ctx):
    """Annex valuation hook (`sietch` stage): Young Paul Sietch priority."""
    emit_paul_sietch_bonus(ctx.fb, ctx.b, ctx.cx, ctx.fac, ctx.sc)
