"""Office of Order scoring for villages with enough income to sustain its upkeep."""
from rules.common import DEN_RES_MP, RES_SOLARI, RES_WATER, _uid
from rules.econ_util import _call_nulls

OFFICE = 'OppressionHeadquarter'
OO_MIN_MP_NET, OO_MIN_WAT_NET, OO_FIRST_W = 6.0, 4.0, 50.0  # Office of Order net floors & 1st-copy boost


def check_office_budget(fb, b, fac, ks, why, reject):
    """Apply the upkeep floors before either a free-slot pick or a replacement."""
    done = _uid('oob')
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(OFFICE))), b=b.const('i32', 0), offset=done)
    fb.op('Mov', dst=why, src=fb.string('office'))
    for resource, floor in ((DEN_RES_MP, OO_MIN_MP_NET), (RES_WATER, OO_MIN_WAT_NET)):
        income = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', resource))
        fb.op('JSLt', a=income, b=b.const('f64', floor), offset=reject)
    fb.label(done)


def score_office(fb, b, cx, fac, zone, ks, res, weight, *, skip, log):
    """Favor Spice and special regions even for the first Office."""
    repeat, ordinary, prime, site = (_uid('oos') for _ in range(4))
    fb.op('JNull', reg=zone, offset=skip)
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', zone), offset=prime)
    oaw = fb.get(zone, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=oaw, offset=ordinary)
    oawf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=oawf, src=oaw)
    fb.op('JSGte', a=oawf, b=b.const('f64', 20), offset=prime)
    fb.label(ordinary)
    income = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    fb.op('JSLte', a=income, b=b.const('f64', 0), offset=skip)
    fb.op('JAlways', offset=site)
    fb.label(prime)
    fb.op('Add', dst=res, a=res, b=b.const('f64', weight))
    fb.label(site)
    count = _call_nulls(fb, cx, 'ent.Faction.getUpgradeFactionCount', [fac, ks])
    fb.op('JNotEq', a=count, b=b.const('i32', 0), offset=repeat)
    fb.op('Add', dst=res, a=res, b=b.const('f64', OO_FIRST_W))
    fb.op('JAlways', offset=log)
    fb.label(repeat)
    fb.op('Add', dst=res, a=res, b=b.const('f64', weight))
    fb.op('JAlways', offset=log)
