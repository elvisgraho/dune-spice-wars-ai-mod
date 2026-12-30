"""Fremen Annex valuation helpers (Ramallo Spice-harvester bonus, Shimoom Water-quirk bonus)."""
from rules.common import _uid
from rules.factions.common import jump_unless_councillor

RAMALLO_SPICE_ADD = 20.0        # RamalloPassive: +3 Intel & +0.5 Authority per deployed F_Harvester
SHIMOOM_WATER_QUIRK_ADD = 18.0  # ShimoomPassive: -4% Solari upkeep & +4 Plascrete per >=12-Water village (+1 Water/slot)
SHIMOOM_WATER_QUIRKS = ('WellDiggers', 'WaterTraders')


def emit_fremen_annex_bonus(fb, b, cx, fac, s2, hs, sc):
    """Pre-cost Fremen councillor Annex bonuses: Ramallo (+Spice fields) and Shimoom (+reconned Water quirks)."""
    ram_d, shm_d, shm_l = _uid('rmd'), _uid('shd'), _uid('shl')
    fb.op('JFalse', cond=hs, offset=ram_d)
    jump_unless_councillor(fb, b, cx, fac, 'ramallo', ram_d)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', RAMALLO_SPICE_ADD))
    fb.label(ram_d)
    jump_unless_councillor(fb, b, cx, fac, 'shimoom', shm_d)
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', s2, fac), offset=shm_d)
    vta = b.cast(fb.get(s2, 'villageTraits', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=vta, offset=shm_d)
    idx = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=idx, src=b.const('i32', 0))
    b.loop_head(shm_l)
    fb.op('JSGte', a=idx, b=b.field(vta, 'length'), offset=shm_d)
    qel = b.call('hl.types.ArrayObj.getDyn', vta, idx)
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=qel, offset=shm_l)
    qstr = b.cast(qel, 'String')
    for qid in SHIMOOM_WATER_QUIRKS:
        nx = _uid('shq')
        fb.op('JNotEq', a=b.call('String.__compare', qstr, fb.dyn(fb.string(qid))), b=b.const('i32', 0), offset=nx)
        fb.op('Add', dst=sc, a=sc, b=b.const('f64', SHIMOOM_WATER_QUIRK_ADD))
        fb.op('JAlways', offset=shm_l)
        fb.label(nx)
    fb.op('JAlways', offset=shm_l)
    fb.label(shm_d)
