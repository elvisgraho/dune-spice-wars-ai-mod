"""The Influence plan of one council cycle: what a faction may spend NOW without being short at the next council
(docs/AI-POLICY.md "Influence plan"; split from rules/councilinv.py, the one floor its readers share).

A faction's Influence is capped (`getMaxResStock`) and its income keeps coming at the cap, so a stock that income refills
before the council is worth nothing held (c563968, a normal start: Atreides sat at its 650 cap from council 10, its income
lost, while the surplus floor of 0.75 x cap kept 487 of it back and only 163 was ever spendable). The floor therefore reads
the income to the next council against the cap: the bank the faction means to bring to the council is CN_SURPLUS_KEEP x
its cap, the income to the council (the net Influence rate `getCachedResNetProd`, a per-day figure, x the days left) refills
part of it, and only the rest has to be held back now:

    floor = max(reserve + PANNEX_INF, CN_SURPLUS_KEEP x cap - income to the council)

`reserve` is `inf_reserve` (the council objective, the war chest, the break chest). A faction at its cap with a day's income
a quarter of the cap has a floor near zero a few days before the council; one that has just spent has its full floor. Readers:
the surplus charter buy / Governor bid (rules/councilinv.py) and the Standing pact (rules/standpact.py): both spend only
above this floor, so a ballot, a charter click and a pact are paid from the one plan.

Sinks of the spare, by owner (125938, Atreides at its 650 cap g5743-g7486; GENERAL "Influence uses", REVERSING "Influence
spenders"). Ours: the charter / Governor investment (`councilinv`, lead included), the Standing pact (`standpact`; a leader's
coalition is not a partner), council ballots (`council`: `cut` / `topup` / `lost` / `zero`), the Annex price (PANNEX_INF in the
floor). Vanilla's: resolution actions (20), a cancel of a resolution that targets us (100), Landsraad soldiers, treaty upkeep.
With every charter the faction can use held and the Governor shut by Standing (450) or by a lost charter, none of ours has a
price, so the spare idles; it is not a floor error."""
from rules.common import *  # noqa: F401,F403

LM = 'logic.state.LandsraadManager.'


def emit_council_income(fb, b, cx, x, lm, dst):
    """f64 register `dst` = the Influence faction `x` earns until the next council: its net Influence rate (per game day,
    0 when negative) x the days left in the Landsraad's current state (CN_DAY_S s a day). 0 inside a council (the clock is
    paused) and without a Landsraad manager."""
    f64 = cx.t('f64')
    zero = b.const('f64', 0)
    done = _uid('ipid')
    days = fb.reg(f64)
    fb.op('Mov', dst=dst, src=zero)
    fb.op('JNull', reg=lm, offset=done)
    fb.op('JTrue', cond=b.call(LM + 'isInCouncil', lm), offset=done)
    net = fb.reg(f64)
    fb.op('Mov', dst=net, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', RES_INFLUENCE)))
    fb.op('JSLte', a=net, b=zero, offset=done)
    fb.op('SDiv', dst=days, a=b.call(LM + 'getRemainingStateTime', lm), b=b.const('f64', CN_DAY_S))
    fb.op('Mul', dst=dst, a=net, b=days)
    fb.label(done)


def emit_inf_floor(fb, b, cx, x, lm, cap, reserve, income, dst):
    """f64 register `dst` = the Influence stock faction `x` keeps back at this moment (module doc): the larger of `reserve`
    (+ PANNEX_INF for Atreides ONLY) and CN_SURPLUS_KEEP x `cap` less the income to the council. `income` (f64 register)
    receives `emit_council_income`; `cap` and `reserve` are f64 registers the caller holds."""
    ok, no_pa = _uid('ipfk'), _uid('ippa')
    pr = fb.reg(cx.t('f64'))
    emit_council_income(fb, b, cx, x, lm, income)
    fb.op('Mul', dst=dst, a=cap, b=b.const('f64', CN_SURPLUS_KEEP))
    fb.op('Sub', dst=dst, a=dst, b=income)
    fb.op('Mov', dst=pr, src=reserve)
    fk = fb.get(x, 'kind')
    fb.op('JNull', reg=fk, offset=no_pa)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fk, 'String'), fb.dyn(fb.string('Atreides'))),
          b=b.const('i32', 0), offset=no_pa)
    fb.op('Add', dst=pr, a=pr, b=b.const('f64', PANNEX_INF))
    fb.label(no_pa)
    fb.op('JSGte', a=dst, b=pr, offset=ok)
    fb.op('Mov', dst=dst, src=pr)
    fb.label(ok)


def emit_charter_reach(fb, b, cx, x, lm, facs, nf, dst):
    """f64 register `dst` = the score the other factions with a Landsraad seat can still add to a charter before the
    investment deadline (125938: Atreides' Governor charter ran a duel with CouncilJudge, whose score rose 17 a pass from 30 to
    196 while ours was bought back to the best other score + 1 once a pass; the lock goes to whoever clicks last). A click scores
    `getInvestmentIncrement` = `s` x ceil(days left) and the engine takes none within a day of the opening, so each pass (one game
    day, one click per faction) is worth one day less: a faction with Influence for `c` = min(passes, floor(stock / CN_INV_COST))
    clicks adds s x (c x m - c (c - 1) / 2), m = ceil(days), passes = m - 1 (the same sum as `councilsteer.emit_reach`, which counts
    deniers only). Every other seat counts: the clicker of a rival charter is not known, and the sum is small (about 5 clicks'
    worth for three factions at 10 passes) against the spare the floor frees. 0 with no pass left (inside a council the clock is
    paused, `nx` = 0)."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    m, sy, pp, c, t, sf = (fb.reg(f64) for _ in range(6))
    oi = fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    lp, dn, within = (_uid(p) for p in ('icrl', 'icrd', 'icrw'))
    fb.op('Mov', dst=dst, src=zero)
    fb.op('JNull', reg=lm, offset=dn)
    fb.op('JTrue', cond=b.call(LM + 'isInCouncil', lm), offset=dn)
    fb.op('SDiv', dst=m, a=b.call(LM + 'getRemainingStateTime', lm), b=b.const('f64', CN_DAY_S))
    fb.op('Add', dst=m, a=m, b=b.const('f64', 0.9997))
    fb.op('ToSFloat', dst=m, src=b.to_int(m))  # ceil(days left): the engine takes ceil(days - 0.0002)
    fb.op('JSLt', a=m, b=b.const('f64', 2), offset=dn)  # no pass with more than a day left
    fb.op('Sub', dst=pp, a=m, b=b.const('f64', 1))
    fb.op('Mov', dst=oi, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=oi, b=nf, offset=dn)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, oi), 'ent.Faction'))
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=y, offset=lp)
    fb.op('JEq', a=y, b=x, offset=lp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=lp)  # eliminated: clicks nothing
    fb.op('JFalse', cond=b.call('ent.Faction.hasAccessToLandsraad', y), offset=lp)  # no seat, no charter click
    fb.op('ToSFloat', dst=sy, src=b.call(LM + 'getInvestmentIncrement', lm, y))
    fb.op('SDiv', dst=sy, a=sy, b=m)
    fb.op('SDiv', dst=c, a=b.call('ent.Faction.getResource', y, b.const('i32', RES_INFLUENCE)), b=b.const('f64', CN_INV_COST))
    fb.op('ToSFloat', dst=c, src=b.to_int(c))
    fb.op('JSLte', a=c, b=pp, offset=within)
    fb.op('Mov', dst=c, src=pp)
    fb.label(within)
    fb.op('Mul', dst=t, a=c, b=m)
    fb.op('Sub', dst=sf, a=c, b=b.const('f64', 1))
    fb.op('Mul', dst=sf, a=sf, b=c)
    fb.op('SDiv', dst=sf, a=sf, b=b.const('f64', 2))
    fb.op('Sub', dst=t, a=t, b=sf)
    fb.op('Mul', dst=t, a=t, b=sy)
    fb.op('Add', dst=dst, a=dst, b=t)
    fb.op('JAlways', offset=lp)
    fb.label(dn)
