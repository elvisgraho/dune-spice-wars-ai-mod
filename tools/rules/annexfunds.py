"""Authority available to an Annex after higher priority reservations."""
from rules.budget import AUTH_ANNEX, AUTH_NON_DENIAL_ANNEX, emit_auth_avail
from rules.common import DEN_AUTH_CAP, RES_AUTHORITY, _uid


def annex_funds(fb, b, cx, fac, *, denial=False):
    """Spendable Authority after priority-3, base deployment, and optional denial/chain holds, plus nonnegative daily income."""
    zero = b.const('f64', 0)
    u = _uid('aso')
    prod = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSGte', a=prod, b=zero, offset=u)
    fb.op('Mov', dst=prod, src=zero)
    fb.label(u)
    avail = emit_auth_avail(fb, b, cx, fac, AUTH_NON_DENIAL_ANNEX if denial else AUTH_ANNEX)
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
