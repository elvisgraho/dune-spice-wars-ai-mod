"""Base siege spending (docs/AI-POLICY.md "Base siege spending"): while a faction's own main base is besieged
(`bkstate.own_base_siege`: the base in a fight and below full life, or a base-kill campaign live on it), the Solari goes to
what restores fighting power first. Vanilla's CHOAM share purchase is a discretionary spend of the whole Solari stock above its
goal, one 20-lot every 20-100 s (REVERSING "CHOAM market"; siege case): in killplan 211827 it took Atreides' 26k Solari down to 500 at g900-1140
and 5 more lots (1.7-3.4k each) at g1472-2267 while Arrakeen was razed (g1530-2316) with the army pinned at its 40 CP cap.

- siege-choam: the `checkCHOAMShares` call in `AIController.regularUpdate` is wrapped and, for every AI of ours (a human
  and a VANILLA_FACTIONS faction never reach the wrapper: rules/vgate.py), skipped always: our own stake purchase
  (rules/choam.py `_stake_buy`: a level line, the route / bid, the block) is the one CHOAM buyer (docs/AI-POLICY.md
  "CHOAM stake": vanilla's surplus 20-lots paid nothing between the lines, climbed the quote past our own price ceiling and
  shrank the pool; govlead 065454 / killplan 061533). The skip is not only for a siege: while the base is besieged the same
  rule holds `_stake_buy` too (why `defend`). Vanilla's timer `nextCHOAMBuyTime` is never touched, and its sale of 1 share on a
  Solari deficit goes with the call (a sale returns 0.8 / 1.4 of the price paid). The other parts of the siege rule: the economic
  buildings (rules/econ.py `econ-score`, why `defend`) and the development that raises the CP cap (rules/research.py owner
  `defend`). Logs `sphold` (f) once per faction per SPHOLD_LOG_T s."""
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
    fb.op('Bool', dst=held, value=True)  # every AI of ours: the call is skipped (module doc); only a siege is logged
    bks.own_base_siege(fb, b, cx, fac, 'y')
    fb.op('JAlways', offset='e')
    fb.label('y')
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
