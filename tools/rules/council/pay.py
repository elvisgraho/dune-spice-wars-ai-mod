"""What a council count charges, split from rules/council.py (the 1,300-line rule limit). Row `cnpay` (docs/LOG-CONTRACT.md):
per faction with a main base, once per count, from the numbers around `LandsraadManager.closeVotes`: `inf` / `au` the
Influence / Authority stock just before the original ran, `pi` what the engine charges (`getFactionPlacedInfluence`, the cast
votes beyond the vote income), `inf2` / `au2` the stocks right after it. `inf - inf2 - pi` far from 0
means the Influence left through something else than the ballots (pivot4 C6, Atreides: `pi` 0 and a 144 drop at the count,
Authority 500 -> 66 in the same 30 s: not the count). The before values wait in the maps CNPAY_INF / CNPAY_AU / CNPAY_PI."""
from rules.common import *  # noqa: F401,F403
RULE_LOG_GROUP = 'councilpay'
from rules.ballotviews import _faction_list

CNPAY_INF, CNPAY_AU, CNPAY_PI = 'cnpyi', 'cnpya', 'cnpyp'


def emit_inf_cap(fb, b, cx, x):
    """f64 register = faction `x`'s Influence stock cap (`getMaxResStock`; 0 when the engine gives none): the `cnf` row's `cap`.
    A trim (`cut` / `topup` / `lost`) returns Influence that is worth something only under the cap: at it the income is lost
    (125938 Atreides sat at 650 of 650 g5743-7486), and `cnf` had no cap field to check that against."""
    cap, nc = fb.reg(cx.t('f64')), _uid('cnpcp')
    fb.op('Mov', dst=cap, src=b.const('f64', 0))
    mxi = b.call('ent.Faction.getMaxResStock', x, fb.string('Influence'))
    fb.op('JNull', reg=mxi, offset=nc)
    fb.op('SafeCast', dst=cap, src=mxi)
    fb.label(nc)
    return cap


def emit_pay_before(fb, b, cx, x, inf, pi):
    """Remember faction `x`'s Influence (f64 `inf`), Authority and the engine's charge (i32 `pi`) before the count."""
    f64 = cx.t('f64')
    pf = fb.reg(f64)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, CNPAY_INF), fb.dyn(x), fb.dyn(inf))
    au = b.call('ent.Faction.getResource', x, b.const('i32', RES_AUTHORITY))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, CNPAY_AU), fb.dyn(x), fb.dyn(au))
    fb.op('ToSFloat', dst=pf, src=pi)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, CNPAY_PI), fb.dyn(x), fb.dyn(pf))


def emit_pay_after(fb, b, cx, helpers, n):
    """One `cnpay` row per faction whose before values are in the maps (after the original `closeVotes`)."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi = b.const('i32', 0)
    g = fb.try_()
    end, lp = _uid('cnpe'), _uid('cnpl')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset=end)
    facs, nf = _faction_list(fb, b, st, end)
    mi, ma, mp = (_global_map(fb, b, cx, nm) for nm in (CNPAY_INF, CNPAY_AU, CNPAY_PI))
    i = fb.reg(i32)
    x = fb.reg(cx.t('ent.Faction'))
    inf0, au0, pi0 = (fb.reg(f64) for _ in range(3))
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=nf, offset=end)
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset=lp)
    _map_val(fb, b, cx, mi, x, lp, dst=inf0)
    _map_val(fb, b, cx, ma, x, lp, dst=au0)
    _map_val(fb, b, cx, mp, x, lp, dst=pi0)
    b.call('haxe.ds.ObjectMap.remove', mi, fb.dyn(x))
    _log_ev(fb, b, cx, helpers, 'cnpay',
            [('f', fb.get(x, 'kind')), ('n', n), ('inf', inf0), ('pi', pi0), ('inf2', b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE))),
             ('au', au0), ('au2', b.call('ent.Faction.getResource', x, b.const('i32', RES_AUTHORITY)))])
    fb.op('JAlways', offset=lp)
    fb.label(end)
    fb.end_try(g)
