"""Hegemony weight of a village: what taking it from the Hegemony leader costs the leader's race.

aimod_vheg(v) -> f64 = HEG_SPEC_W if v lies in a special region (its region's props.aiWeight >= 20, as victory.py and
annex/valuation.py read it: the +1000 `SpecialRegions` level) + HEG_CRAFT_W per working Crafts Workshop in it (building kind
`CraftsWorkshop`, `Structure.buildings`, `BaseBuilding.get_isWorking`: the passive 8 / day source `THegemony_BaseGain_Flat`, which
accumulates for the building's owner while it works; an Annex or Liberate of the village ends it for the old owner). A
Pillage does NOT end it (REVERSING "How Hegemony is gained"), so only the capture actions are worth more here.
Readers (the existing rankings, no picker of its own): strat's leader-village press pick (distance / (1 + HEG_PREF x weight)),
the village-reach steer's stepping stones (annex/scoring.py), and the `bkpress` / `strat` / `raid` rows' `hw`.
Fails safe: 0 in a trap (a village nothing is known of is a plain village)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers

CRAFTS = 'CraftsWorkshop'   # the passive-Hegemony building (rules/research.py PASSIVE_BUILDING)


def build_vheg(cx):
    """aimod_vheg(v: Structure) -> f64 (see module doc)."""
    fb = FB(cx, [cx.t('ent.Structure')], cx.t('f64'))
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=b.const('f64', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    # a special region: the +1000 level
    z = b.call('ent.Entity.get_zone', 0)
    fb.op('JNull', reg=z, offset='bld')
    awd = fb.get(z, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=awd, offset='bld')
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=awd)
    fb.op('JSLt', a=awf, b=b.const('f64', 20), offset='bld')
    fb.op('Add', dst=res, a=res, b=_ratio(fb, b, HEG_SPEC_W))
    fb.label('bld')
    bp = b.field(0, 'buildings')
    fb.op('JNull', reg=bp, offset='end')
    arr = b.cast(b.field(bp, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset='end')
    an = b.field(arr, 'length')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('kl')
    fb.op('JSGte', a=k, b=an, offset='end')
    bd = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, k), 'ent.BaseBuilding')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=bd, offset='kl')
    kd = b.field(bd, 'kind')
    fb.op('JNull', reg=kd, offset='kl')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(CRAFTS))), b=b.const('i32', 0), offset='kl')
    fb.op('JFalse', cond=b.call('ent.BaseBuilding.get_isWorking', bd), offset='kl')
    fb.op('Add', dst=res, a=res, b=_ratio(fb, b, HEG_CRAFT_W))
    fb.op('JAlways', offset='kl')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_stake(cx, vheg):
    """aimod_stake(v: Structure) -> f64 in [DEF_STAKE_FLOOR, 1]: the factor every defense bar of v is multiplied by,
    1 / (1 + DEF_STAKE_K x aimod_vheg(v)) (a plain village 1: unchanged; a special-region village 0.5). User: defense
    must be in proportion to what losing the village costs; Aldalus (special region, 1800 Hegemony) was conceded at
    0.88 of the besieger's side. Fails safe: 1 in a trap."""
    fb = FB(cx, [cx.t('ent.Structure')], cx.t('f64'))
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=b.const('f64', 1))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    w = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=w, fun=vheg, arg0=0)
    fb.op('Mul', dst=w, a=w, b=_ratio(fb, b, DEF_STAKE_K))
    fb.op('Add', dst=w, a=w, b=b.const('f64', 1))
    fb.op('SDiv', dst=res, a=b.const('f64', 1), b=w)
    fb.op('JSGte', a=res, b=_ratio(fb, b, DEF_STAKE_FLOOR), offset='end')
    fb.op('Mov', dst=res, src=_ratio(fb, b, DEF_STAKE_FLOOR))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()
