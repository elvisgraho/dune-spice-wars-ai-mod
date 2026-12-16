"""Economic forecast row `econ` (one per faction per EF_T s, emitted in the cp-overflow wrapper of rules/army.py).

One forecast per faction of what the stocks can carry: for Solari, Manpower, Plascrete, FuelCell, Authority and
Influence the stock, the net rate per game day and the cover in game days (stock / -net while the net is negative,
EF_COVER_MAX otherwise). Also where Harkonnen's Oppression stands: `nv` villages, `vo` under the +100% effect
(TOppression), `ve` carrying the aftermath (TOppression_Ended: -20% local production, a daily rebellion chance), so a
match shows how much of the faction sits in burst or aftermath next to its Solari / Manpower rate (the other factions
log 0). Expansion and operation costs are not forecast here (the Annex reserve is the `ares` row)."""
from rules.common import *  # noqa: F401,F403

EF_T = 30            # s: row pace per faction
EF_COVER_MAX = 99    # game days: cover reported when the net rate is not negative
# (key, resource index): the resource sheet of the game (rules/army.py CP_RES 13, MP_RES 3 ...)
EF_RES = (('sol', 1), ('mp', 3), ('pc', 2), ('fc', 4), ('au', 6), ('inf', 10))


def _cover(fb, b, cx, stock, net, dst):
    u = _uid('efc')
    fb.op('Mov', dst=dst, src=b.const('f64', EF_COVER_MAX))
    fb.op('JSGte', a=net, b=b.const('f64', 0), offset=u)
    n = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=n, a=b.const('f64', 0), b=net)
    fb.op('SDiv', dst=dst, a=stock, b=n)
    fb.op('JSLte', a=dst, b=b.const('f64', EF_COVER_MAX), offset=u)
    fb.op('Mov', dst=dst, src=b.const('f64', EF_COVER_MAX))
    fb.label(u)


def _oppression(fb, b, cx, fac, nv, vo, ve):
    """nv / vo / ve (i32 registers) = villages of fac, with trait TOppression, with trait TOppression_Ended."""
    vs = b.call('ent.Faction.getVillages', fac)
    fb.op('Mov', dst=nv, src=b.field(vs, 'length'))
    fb.op('Mov', dst=vo, src=b.const('i32', 0))
    fb.op('Mov', dst=ve, src=b.const('i32', 0))
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    loop, done, yo, chk, ye = (_uid('efv') for _ in range(5))
    b.loop_head(loop)
    fb.op('JSGte', a=i, b=nv, offset=done)
    v = b.cast(b.call('hl.types.ArrayObj.getDyn', vs, i), 'ent.Entity')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=v, offset=loop)
    _has_trait(fb, b, cx, v, 'TOppression', yo)
    fb.op('JAlways', offset=chk)
    fb.label(yo)
    fb.op('Incr', dst=vo)
    fb.label(chk)
    _has_trait(fb, b, cx, v, 'TOppression_Ended', ye)
    fb.op('JAlways', offset=loop)
    fb.label(ye)
    fb.op('Incr', dst=ve)
    fb.op('JAlways', offset=loop)
    fb.label(done)


def econ_row(fb, b, cx, helpers, fac):
    """Log `econ` for faction register fac (an ent.Faction): f, cpf (free CP), then per resource its stock, net rate
    and cover days; then the Oppression counts nv / vo / ve."""
    end = _uid('efend')
    _throttle(fb, b, cx, 'econt', fac, EF_T, end)
    cpf = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cpf, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', 13)))
    kv = [('f', fb.get(fac, 'kind')), ('cpf', cpf)]
    for key, ri in EF_RES:
        stock, net, cov = (fb.reg(cx.t('f64')) for _ in range(3))
        fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', ri)))
        fb.op('Mov', dst=net, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', ri)))
        kv += [(key, stock), (key + 'n', net)]
        _cover(fb, b, cx, stock, net, cov)
        kv.append(('d' + key, cov))
    nv, vo, ve = (fb.reg(cx.t('i32')) for _ in range(3))
    _oppression(fb, b, cx, fac, nv, vo, ve)
    kv += [('nv', nv), ('vo', vo), ('ve', ve)]
    _log_ev(fb, b, cx, helpers, 'econ', kv)
    fb.label(end)
