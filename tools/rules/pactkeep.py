"""A pact is not paid for with a faction we mean to fight as soon as the engine lets us (AI-POLICY "Pacts we keep").

`war_intent(fb, b, cx, fac, x, no)`: the one reading of "fac holds a war decision on x", from fac's own pair maps only
(rules/pairs.py: another faction's plans are never read). A war the dispatcher (`aimod_pdec`) cannot declare yet is the
engine's own refusal with a wake time (`pw0`, the WAR class: PeaceGracePeriod = the legal window, 10 days = 300 s after a
truce; MissingResources / army waits shorter), so the pair carries its war decision as that record until the war is
declared (record cleared) or the producers stop asking (nothing refreshes it). Intent:

- a war proposal (dmz, pguard, base-kill war: `pp1` / `pp2` / `pp3`) no older than PD_TTL: the producers' own write (the
  dispatcher consumes it every PD_T s, so this alone is seen only part of the time), or
- the WAR wake record is not past its time by more than PD_TTL: the war waits for a window the engine named and the proposals
  that made it have not lapsed.

What it protects: a Trade / Political / Research Agreement costs 10 Authority at the send (treaty `costs`) and, for every
active treaty, 10 % of the Authority production of both parties (`TreatyUpkeep`), and its Solari / Influence gain accrues over
its whole life. `getTreatyCosts` is an Influence quote for ImproveRelations only: the `tc` field of `dsend` is that
quote for every send and is never charged to an agreement. A war ends every treaty of the pair (`setDiplomaticStatus` War), so
an agreement made while the war's date is already known (the wake time is that date) is a price with no life: the sender pays
the send cost and both pay upkeep until the war. Never taken: the offer (goods pass), the acceptance (`aimod_tin`).
The wars stay as the pair decision has them; only the contradiction is refused.
"""
from rules.common import *  # noqa: F401,F403
from rules.pairs import _pair_map, PK_DMZ, PK_GUARD, PK_BKWAR, WAR

WAR_KINDS = (PK_DMZ, PK_GUARD, PK_BKWAR)


def war_intent(fb, b, cx, fac, x, no, t=None):
    """Fall through when `fac` holds a war decision on `x` (module doc); jump to `no` when it does not. `t`: f64 register
    with the game time (read from the state when None). An active peace commitment suppresses war intent and drops stale
    war proposals / wake records so expiry never replays an old war."""
    if t is None:
        t = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    from rules.peacepledge import _clear_war_records, emit_peace_hold_jump
    ph_hit, ph_done = _uid('pwh'), _uid('pwd')
    emit_peace_hold_jump(fb, b, cx, fac, x, t, ph_hit)
    fb.op('JAlways', offset=ph_done)
    fb.label(ph_hit)
    _clear_war_records(fb, b, cx, fac, x)
    fb.op('JAlways', offset=no)
    fb.label(ph_done)
    q = fb.reg(cx.t('f64'))
    yes = _uid('wiy')
    for k in WAR_KINDS:
        miss = _uid('wim')
        _age(fb, b, cx, _pair_map(fb, b, cx, f'pp{k}', fac), x, t, miss, dst=q)
        fb.op('JSGt', a=q, b=b.const('f64', PD_TTL), offset=miss)
        fb.op('JAlways', offset=yes)
        fb.label(miss)
    _map_val(fb, b, cx, _pair_map(fb, b, cx, f'pw{WAR}', fac), x, no, dst=q)
    fb.op('Add', dst=q, a=q, b=b.const('f64', PD_TTL))
    fb.op('JSGte', a=t, b=q, offset=no)
    fb.label(yes)
