"""Office of Order scoring for villages with enough income to sustain its upkeep."""
from rules.common import DEN_RES_MP, RES_SOLARI, RES_WATER, _uid
from rules.econ_util import _call_nulls

OFFICE = 'OppressionHeadquarter'
OO_MIN_MP_NET, OO_MIN_WAT_NET, OO_FIRST_W = 6.0, 4.0, 50.0  # Office of Order net floors & 1st-copy boost


def score_office(fb, b, cx, fac, zone, ks, res, weight, *, skip, add, log):
    """First copy gets its own boost. Further copies get double weight on Spice and special regions."""
    repeat, ordinary, prime = _uid('of2'), _uid('ofsol'), _uid('ofbig')
    fb.op('JNull', reg=zone, offset=skip)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', DEN_RES_MP)), b=b.const('f64', OO_MIN_MP_NET), offset=skip)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER)), b=b.const('f64', OO_MIN_WAT_NET), offset=skip)
    fb.op('JNotEq', a=_call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [fac, ks]), b=b.const('i32', 0), offset=repeat)
    fb.op('Add', dst=res, a=res, b=b.const('f64', OO_FIRST_W))
    fb.op('JAlways', offset=log)
    fb.label(repeat)
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', zone), offset=prime)
    oaw = fb.get(zone, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=oaw, offset=ordinary)
    oawf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=oawf, src=oaw)
    fb.op('JSGte', a=oawf, b=b.const('f64', 20), offset=prime)
    fb.label(ordinary)
    fb.op('JSLte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)), b=b.const('f64', 0), offset=skip)
    fb.op('JAlways', offset=add)
    fb.label(prime)
    fb.op('Add', dst=res, a=res, b=b.const('f64', weight))
