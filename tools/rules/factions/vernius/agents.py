"""Vernius agent-target helpers (Tessia Vernius: -1 required Infiltration level for spying missions)."""
from rules.common import _uid
from rules.factions.common import jump_unless_councillor

TESSIA_INFIL_RED = 1  # TessiaPassive: Mission_Infiltration_RequiredLevelReduction_Flat = 1


def mission_staffing(fb, b, cx, fac, base_reg, *, keep_producer=True):
    """Adjust an i32 requirement for Tessia. A production goal keeps at least one staffed post.

    FB register indices are Python ints too. Callers must materialize constants with b.const.
    """
    out = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=out, src=base_reg)
    done = _uid('tes')
    fb.op('JSLte', a=out, b=b.const('i32', int(keep_producer)), offset=done)
    jump_unless_councillor(fb, b, cx, fac, 'tessia', done)
    fb.op('Sub', dst=out, a=out, b=b.const('i32', TESSIA_INFIL_RED))
    fb.label(done)
    return out
