"""Vernius agent-target helpers (Tessia Vernius: -1 required Infiltration level for spying missions)."""
from rules.common import _uid
from rules.factions.common import jump_unless_councillor

TESSIA_INFIL_RED = 1  # TessiaPassive: Mission_Infiltration_RequiredLevelReduction_Flat = 1


def emit_tessia_agent_target(fb, b, cx, fac, base):
    """Return i32 reg: `max(1, base - TESSIA_INFIL_RED)` when `fac` has Tessia, else `base` (int or i32 reg)."""
    out = fb.reg(cx.t('i32'))
    if isinstance(base, int):
        fb.op('Mov', dst=out, src=b.const('i32', base))
        if base <= 1:
            return out
        done = _uid('tes')
        jump_unless_councillor(fb, b, cx, fac, 'tessia', done)
        fb.op('Mov', dst=out, src=b.const('i32', max(1, base - TESSIA_INFIL_RED)))
        fb.label(done)
        return out
    fb.op('Mov', dst=out, src=base)
    done = _uid('tes')
    jump_unless_councillor(fb, b, cx, fac, 'tessia', done)
    fb.op('JSLte', a=out, b=b.const('i32', 1), offset=done)
    fb.op('Sub', dst=out, a=out, b=b.const('i32', TESSIA_INFIL_RED))
    fb.op('JSGte', a=out, b=b.const('i32', 1), offset=done)
    fb.op('Mov', dst=out, src=b.const('i32', 1))
    fb.label(done)
    return out
