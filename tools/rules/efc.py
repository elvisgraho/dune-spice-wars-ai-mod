"""Economic forecast row `econ` (one per faction per EF_T s, emitted in the cp-overflow wrapper of rules/army.py).

One forecast per faction of what the stocks can carry: for Solari, Manpower, Plascrete, FuelCell, Authority and
Influence the stock, the net rate per game day and the cover in game days (stock / -net while the net is negative,
EF_COVER_MAX otherwise). Also where Harkonnen's Oppression stands: `nv` villages, `vo` under the +100% effect
(TOppression), `ve` carrying the aftermath (TOppression_Ended: -20% local production, a daily rebellion chance), so a
match shows how much of the faction sits in burst or aftermath next to its Solari / Manpower rate (the other factions
log 0).

Solari expenses (audit 2026-12-16, docs/REVERSING.md "Solari spenders"). The net rate already holds upkeep (it is the
game's cached production minus consumption). The one-off spends are of two kinds. PLANNED: the vanilla AI reserves
what it intends to pay (buildings, units, abilities such as DeployMainBase, orders: `AIController.reserveResources`),
and `ResourceManager.getReservedResources("Solari", -1)` reads their sum (a reservation with a timer counts in
proportion to its age). That is `sres`; `sfr` = stock - sres is the Solari the AI has not spoken for (negative:
overcommitted) and `dsolf` the cover of `sfr` at the net rate. `sres` is 0 for a human. UNPLANNED, so no forecast
exists: CHOAM share buys (`AIController.checkCHOAMShares` pays 20 x quote whenever its goals show a surplus; the
`choam` row reports the quote), gear changes (500 each, rules/doctrine.py), operation casts (200 / 500 each, rules/opsbrain),
Cell Search / Assassination purchases (rules/opsbrain/buying.py only drops other candidates: nothing is reserved),
trades and treaty gifts (500 / 100), nukes (5000) and sietch restores: each is decided from the stock at the moment
it is paid, with no commitment earlier to read. Expansion and Annex costs are Authority / Influence (the Annex
reserve is the `ares` row), not Solari."""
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


def _reserved(fb, b, cx, fac, dst):
    """f64 register `dst` = the Solari the vanilla AI of faction `fac` has reserved (0 for a human or no reservation)."""
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    skip = _uid('efr')
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset=skip)
    rm = b.field(ctl, 'resourceManager')
    fb.op('JNull', reg=rm, offset=skip)
    fb.op('Mov', dst=dst, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, fb.string('Solari'),
                                     b.const('i32', -1)))
    fb.label(skip)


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
    sol_stock = sol_net = None
    for key, ri in EF_RES:
        stock, net, cov = (fb.reg(cx.t('f64')) for _ in range(3))
        fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', ri)))
        fb.op('Mov', dst=net, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', ri)))
        kv += [(key, stock), (key + 'n', net)]
        _cover(fb, b, cx, stock, net, cov)
        kv.append(('d' + key, cov))
        if ri == RES_SOLARI:
            sol_stock, sol_net = stock, net
    sres, sfr, dsf = (fb.reg(cx.t('f64')) for _ in range(3))
    _reserved(fb, b, cx, fac, sres)
    fb.op('Sub', dst=sfr, a=sol_stock, b=sres)
    _cover(fb, b, cx, sfr, sol_net, dsf)
    kv += [('sres', sres), ('sfr', sfr), ('dsolf', dsf)]
    nv, vo, ve = (fb.reg(cx.t('i32')) for _ in range(3))
    _oppression(fb, b, cx, fac, nv, vo, ve)
    kv += [('nv', nv), ('vo', vo), ('ve', ve)]
    _log_ev(fb, b, cx, helpers, 'econ', kv)
    fb.label(end)
