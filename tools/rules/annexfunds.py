"""Authority available to an Annex after higher priority reservations."""
from rules.common import DEN_AUTH_CAP, RES_AUTHORITY, _global_map, _uid
from rules.deploybase import DEPLOY_AU_FOLLOW, DEPLOY_RES_MAP


def annex_funds(fb, b, cx, fac):
    """Spendable Authority after priority-3 and base deployment holds, and nonnegative income per day."""
    zero = b.const('f64', 0)
    u = _uid('aso')
    prod = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSGte', a=prod, b=zero, offset=u)
    fb.op('Mov', dst=prod, src=zero)
    fb.label(u)
    avail = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=avail, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    rv = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rv, src=zero)
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset=u + 'nr')
    rm = b.field(ctl, 'resourceManager')
    fb.op('JNull', reg=rm, offset=u + 'nr')
    fb.op('Mov', dst=rv, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, fb.string('Authority'),
                                    b.const('i32', 3)))
    fb.op('JSLte', a=rv, b=zero, offset=u + 'nr')
    fb.op('Sub', dst=avail, a=avail, b=rv)
    fb.label(u + 'nr')
    # Active DeployMainBase save (`dbres`) protects DEPLOY_AU_FOLLOW (230 = 100 drop + 130 1-hop follow-up) Authority:
    # deduct any uncovered portion beyond `rv` so `annex_now` returns False and allows far neutral Pillage while saving.
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, DEPLOY_RES_MAP), fb.dyn(fac)),
          offset=u + 'nd')
    dep_au = b.const('f64', DEPLOY_AU_FOLLOW)
    fb.op('JSGte', a=rv, b=dep_au, offset=u + 'nd')
    rem_dep = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rem_dep, src=dep_au)
    fb.op('JSLte', a=rv, b=zero, offset=u + 'dr')
    fb.op('Sub', dst=rem_dep, a=dep_au, b=rv)
    fb.label(u + 'dr')
    fb.op('Sub', dst=avail, a=avail, b=rem_dep)
    fb.label(u + 'nd')
    return avail, prod


def annex_wait_days(fb, b, cx, fac, cost):
    """Return spendable Authority and days to fund this positive cost. 999 means no foreseeable funding."""
    avail, prod = annex_funds(fb, b, cx, fac)
    days, short = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    done, unknown = _uid('awd'), _uid('awu')
    zero = b.const('f64', 0)
    fb.op('Mov', dst=days, src=zero)
    fb.op('Sub', dst=short, a=cost, b=avail)
    fb.op('JSLte', a=short, b=zero, offset=done)
    fb.op('JSLte', a=prod, b=zero, offset=unknown)
    fb.op('JSGt', a=cost, b=b.const('f64', DEN_AUTH_CAP), offset=unknown)
    fb.op('SDiv', dst=days, a=short, b=prod)
    fb.op('JSLte', a=days, b=b.const('f64', 999), offset=done)
    fb.label(unknown)
    fb.op('Mov', dst=days, src=b.const('f64', 999))
    fb.label(done)
    return avail, days
