"""Base siege spending (docs/AI-POLICY.md "Base siege spending"): while a faction's own main base is besieged
(`bkstate.own_base_siege`: the base in a fight and below full life, or a base-kill campaign live on it), the Solari goes to
what restores fighting power first. Vanilla's CHOAM share purchase is a discretionary spend of the whole Solari stock above its
goal, one 20-lot every 20-100 s (REVERSING "CHOAM market"): in killplan 211827 it took Atreides' 26k Solari down to 500 at g900-1140
and 5 more lots (1.7-3.4k each) at g1472-2267 while Arrakeen was razed (g1530-2316) with the army pinned at its 40 CP cap.

- siege-choam: the `checkCHOAMShares` call in `AIController.regularUpdate` is wrapped. While the faction's own base is
  besieged the call is skipped (vanilla's own timer `nextCHOAMBuyTime` stays where it was, so the next due time buys at once when
  the siege is over). Nothing else is held: our own stake purchase (rules/choam.py `_stake_buy`, why `defend`), the economic
  buildings (rules/econ.py `econ-score`, why `defend`) and the development that raises the CP cap (rules/research.py owner
  `defend`) are the other three parts of the same rule. Logs `sphold` (f) once per faction per SPHOLD_LOG_T s."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.army import _one_site
from rules.vgate import gate_site

SPHOLD_LOG_T = 30    # s: `sphold` log throttle per faction (a diagnostic pace, not a decision number)


def build_siege_choam(cx, helpers, new_ids):
    """siege-choam wrapper (see module doc) on the checkCHOAMShares call in AIController.regularUpdate."""
    fid = cx.fn('logic.ai.AIController.checkCHOAMShares').findex.value
    site = _one_site(cx, 'logic.ai.AIController.regularUpdate', 'logic.ai.AIController.checkCHOAMShares')
    fb = FB(cx, [cx.t('logic.ai.AIController')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    held = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=held, value=False)
    guard = fb.try_()
    fac = b.cast(b.field(0, 'owner'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='e')
    bks.own_base_siege(fb, b, cx, fac, 'y')
    fb.op('JAlways', offset='e')
    fb.label('y')
    fb.op('Bool', dst=held, value=True)
    _throttle(fb, b, cx, 'sphold', fac, SPHOLD_LOG_T, 'e')
    _log_ev(fb, b, cx, helpers, 'sphold', [('f', fb.get(fac, 'kind'))])
    fb.label('e')
    fb.end_try(guard)
    fb.op('JTrue', cond=held, offset='r')
    fb.op('Call1', dst=void, fun=fid, arg0=0)
    fb.label('r')
    fb.op('Ret', ret=void)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('owner',))  # rules/vgate.py
    new_ids.add(w)
    return {'siege-choam': 1}
