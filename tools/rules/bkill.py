"""Base-kill plan: the threat picture and the diplomatic proposals. Three emitted functions run in the tick chain in this
order, every BK_T s per faction, and share their state through global maps (rules/bkstate.py):

1. `build_bkill_tick` (`aimod_bkill`) OBSERVES. It decides nothing about the faction. Threat table, the same for every
   AI (public numbers): per alive faction X its win ETA in game days (DAY s each) on each ENABLED route
   (`Game.isVictoryAvailable`; with none enabled, as in the testbed where victories are blocked so a match never ends,
   all three read as on, or no leader would ever form there; mask in map `bken`):
   - hegemony: rules/hegfinish.py `emit_heg_finish` (the cached net production + the spice taxes, the next three as steps and
     every report after them as a rate + the neutral captures that land in time; log `vheg`), map `bkdh`. No observed-rate
     window: a total that gains in jumps (villages, taxes) has no rate to read off its past (killplan 0a798807: a window
     rate of 216 / day at a flat 21.4k, el 32 -> 103 when the jump left the window). A faction with no payable tax and no
     passive production has no hegemony finish (999, route none) and is the leader by position only (LEAD_HEG);
   - CHOAM rules/choam.py `chfin` for every faction that has an estimate, map `bkdc`;
   - Governor: rules/council.py `cnfin` (holder countdown, next election or charter hold), map `bkdg`;
   Each faction keeps its real days to the nearest enabled finish (`bkd`, clamped at 0, the deadline) and its route
   (`bkrt`); the padded ETA for ratios `bke` is the minimum of the old leader inputs (CHOAM only from a clear top holder:
   CHOAM_MIN, or CHOAM_EARLY_MIN with finish <= CHOAM_EARLY_D, while nobody else is at CHOAM_RIVAL) + 1 day (several factions past the win line, possible in a testbed match
   that never ends, read as a tie, not one leader). The two never mix: ratios use `bke`, deadlines `bkd`. Late gate: anyone
   at >= LATE_HEG hegemony, a governor, a CHOAM threat or a real finish within IMMINENT_D days. Log `bthreat` (f, h, r,
   c%, gov days or -1, eta; d real days, rt route) per X per THREAT_LOG s. The nearest real finish with or without a
   consensus leader (maps `bkn` / `bkns`) is what a close race with no leader shows.
   Leader (shared, keyed by the State: maps `bkl` leader, `bkcand` / `bkct` candidate since; leader detection is the
   coalition's and does not choose a response): with none, the best ETA qualifies when late, <= ETA_Q (not for the
   hegemony top at >= LATE_HEG: its position, not its days, makes it a threat) and <= LEAD_RATIO x the next best; a sitting leader stays while late and <= ETA_Q x KEEP_K, unless another's ETA <= SWITCH_RATIO x its own.
   A sitting hegemony leader that another faction has overtaken (the top, >= LATE_HEG, more hegemony, real finish no later) is
   replaced by that faction after the same hold; the position band keeps it only while it is the top or the top's finish is later.
   A hegemony contender whose real finish is strictly the nearest, at any distance, and <= NEAR_RATIO x the sitting hegemony leader's, replaces it
   after NEAR_HOLD s of holding that (the top is not always the first to 30k; killplans 070433, 20261218-182515). The hold, not a
   distance cap, keeps a jumpy estimate out (an Annex step, a tax): any pass where the contender is not the strictly nearest by the ratio restarts it.
   A changed candidate must hold LEAD_CONFIRM s before it becomes the leader (log `bkill` act leader). An IMMINENT finish
   (real days <= IMMINENT_D, the strictly nearest) is examined here: it qualifies without the clear-holder / ratio gate
   and confirms on the next pass. A tie of imminent finishes crowns nobody.
   A clear LATE hegemony lead (the top faction >= LATE_HEG and >= LEAD_HEG ahead of the second, kept down to LEAD_KEEP x) is
   the third qualifier, whatever the ETAs say (GENERAL "Leader containment": ~3-4k ahead).
   A RACE (the top and the second faction both >= LATE_HEG): the top is the leader at any lead (RACE_LEAD), so a tie of ETAs no longer
   leaves 20k-30k without a response (killplan 140258); the other racer is the leader's RIVAL (map `bkrv`, `bkill act rival` /
   `rival_off`; within the contender band LEAD_HEG x LEAD_KEEP to enter, x RIVAL_KEEP to keep), and rules/victory.py makes the rival the target of the leader's own decision.
2. `rules/victory.py` `build_victory_tick` DECIDES: the one owner of the response, target, reason, needs and the level
   (map `bkv`: 0 none, 1 disrupt, 2 intervene, a projection of the response). Rows `bkill` act level and `vplan`.
3. `build_bkill_propose` (`aimod_bkprop`) PROPOSES (stage 2, level >= 1, so disrupt or intervene; a `deny` label alone
   never gets here): war on the leader and a Normal Non-aggression Pact to each coalition member (or human) we are at
   war with, as proposals only; `aimod_pdec` (rules/pairs.py) decides per pair, checks legality, waits out refusals and
   acts (`pdec` rows; the `peace` gate accepts a member's offer: `peace` act accept why coalition). Readers of the level
   (armyclaims._bk_target): strat_levers lists the leader's villages in vanilla's siege scans, the target scores drop other
   at-war owners' villages (partner up), the press picks only the leader's villages (also when it is stronger), the
   peace gate refuses the leader's offers and leaves coalition members' to its exact-pact check.
Fails safe: each in a trap."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkstate import (BK_T, DAY, ETA_MAX, IMMINENT_D, H_WIN, LATE_HEG, LATE_KEEP, LEAD_HEG, LEAD_KEEP, OVERTAKE_K,  # noqa: F401
                           RACE_LEAD, RIVAL, RIVAL_KEEP, heg_contender)
from rules.armyclaims import _bk_target2
from rules.contender import CONT_TRUCE, build_contender_veto, emit_crisis_coalition_ok
from rules.pairs import propose, _war_cost, _pact_quote, _reasons, _pair_map, PK_BKWAR, PK_TRUCE
from rules.reputation import build_border_staged, build_real_war_ally
from rules.choam import choam_finish
from rules.council.obj import gov_finish
from rules.hegfinish import emit_heg_finish

# H_WIN, LATE_HEG, LATE_KEEP, LEAD_HEG, LEAD_KEEP, OVERTAKE_K: rules/bkstate.py (the stance and the truce read the same band)
CHOAM_MIN = 0.38       # user: one faction above ~38% CHOAM ... (the coalition's clear top holder)
CHOAM_EARLY_MIN = 0.25  # early CHOAM threat: uncontested top holder at >= 25% with finish <= CHOAM_EARLY_D days (poor holders stay CH_NONE=99)
CHOAM_EARLY_D = 80.0   # days: finish horizon for early CHOAM threat detection (matches ETA_Q=80; catches booming 25..37% runaways early)
CHOAM_RIVAL = 0.25     # ... while nobody else is close (blocking rival threshold)
ETA_Q = 80         # days: a leader's ETA at most this
LEAD_RATIO = 0.7   # a new leader's ETA <= this x the next best (crabs: a close race forms no coalition)
SWITCH_RATIO = 0.6  # another faction replaces the sitting leader only at <= this x its ETA
NEAR_RATIO = 0.75  # a hegemony contender strictly the nearest real finish at <= this x the sitting leader's real days replaces it (the leader keeps it
#                    from 1/this x: a 0.75..1.33 band, no flip-flop). Killplan 070433: Fremen 25.3k, 27-31 d vs the sitting Atreides 25.8k,
#                    35-44 d from g3500, no switch to g4030. Killplan 20261218-182515 (refines 675967c, which capped it at NEAR_D = 45 d):
#                    Atreides 74 vs Fremen 105 d (0.70) at g4720, 62 vs 98 at g4970, held and growing from real captures and taxes; the
#                    cap kept Fremen the leader to g5470 (SWITCH_RATIO 0.6) and 27 of Atreides' last 74 days went unpressed. The far-days
#                    swap that 231522 (73 vs 97 d, inflated by our own Annex) guarded against is kept out by NEAR_HOLD, not by distance
NEAR_HOLD = 180    # s (6 days) a nearer-finish candidate must hold its ratio (twice LEAD_CONFIRM) before it is crowned; a pass that breaks it restarts the hold
LEAD_CONFIRM = 90  # s a new candidate must hold
KEEP_K = 1.25      # a sitting leader is kept up to ETA_Q x this (crowned at <= ETA_Q; review: the rate steps every
                   # a rate step, an ETA around ETA_Q dropped and re-crowned the leader, war / truce each time)
THREAT_LOG = 60    # s
TRUCE_SIEGE_R = 150.0  # units: proximity to x's Main Base counting as an active siege (skip coalition PK_TRUCE)
TRUCE_SIEGE_N = 3      # living combat armies of ours within TRUCE_SIEGE_R of x's Main Base -> skip PK_TRUCE
TRUCE_CLOSE_D = 20.0      # days: skip PK_TRUCE when rival's finish is within this of leader's (PLAN-CONSISTENCY §2A)
TRUCE_CONTENDER_D = 75.0  # days: skip PK_TRUCE when rival's earliest enabled finish is <= this (credible win contender)
TRUCE_HEG_T = 3000.0      # s: past this game time, never offer voluntary PK_TRUCE to Hegemony leader leading us by >= TRUCE_HEG_LEAD
TRUCE_HEG_LEAD = 1000.0   # Hegemony lead over us (combined with top rival Hegemony) blocking voluntary PK_TRUCE
TRUCE_VILL_R = 250.0      # units: own army fighting/occupying within this distance of x's village -> skip voluntary PK_TRUCE
TRUCE_PREV_TGT_T = 600.0  # s: skip voluntary PK_TRUCE to a faction that was recently our bkill / stall-skipped target
RIVAL_ETA_D = 45.0        # days: live non-leader contender (REAL_ETA or CH_FINISH <= this) recognized as RIVAL (`bkrv`)
RIVAL_ETA_KEEP = 55.0     # days: hysteresis keep horizon for an incumbent non-Hegemony RIVAL
RIVAL_ETA_GAP = 6.0       # days: finite REAL_ETA advantage required to override raw-Hegemony `hl2` (or incumbent `rvo`)
RIVAL_CHOAM_SH = 0.25     # CHOAM share ratio: live CHOAM contender recognized as RIVAL when Economy victory is enabled
RIVAL_CHOAM_KEEP = 0.22   # CHOAM share ratio: hysteresis keep floor for an incumbent CHOAM RIVAL
R2_WAR_REACH_R = 500.0    # units: max nearest-structure distance to open a 3rd-front / treaty-breaking PK_BKWAR on V_TGT2
R2_WAR_CLOSE_R = 350.0    # units: bordering distance allowing a 3rd-front PK_BKWAR on V_TGT2 outside imminent crisis
R2_WAR_CRISIS_D = 8.0     # days: imminent V_TGT2 finish ETA allowing a 3rd-front war when reachable (<= R2_WAR_REACH_R)
R2_WAR_OWN_HEG = 27500.0  # own Hegemony sprint floor: when already at war (>= 1), don't break peace on distant V_TGT2
LATE_SPRINT_D = 15.0      # days: endgame sprint horizon tightening OVERTAKE_K and capping NEAR_HOLD to LEAD_CONFIRM
LATE_SPRINT_HEG = 27000.0 # Hegemony: endgame sprint floor tightening OVERTAKE_K when strictly faster in REAL_ETA


def _routes_enabled(fb, b, cx):
    """(heg, choam, gov) bool registers, the post-fallback i32 bit mask (1 / 2 / 4, `ROUTES_ON`), and the raw
    pre-fallback i32 bit mask (0..7, `ROUTES_RAW`) of the routes the game enables (`Game.isVictoryAvailable(EndReason)`:
    config.gameplay blockedVictories / victories; no config = all on). None enabled still reads as all on in `ROUTES_ON`
    (testbed: victories blocked, the boosted late / raze scenarios still need a leader) while `ROUTES_RAW` records 0."""
    eh, ec, eg = (fb.reg(cx.t('bool')) for _ in range(3))
    for r_ in (eh, ec, eg):
        fb.op('Bool', dst=r_, value=True)
    raw_mask = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=raw_mask, src=b.const('i32', 7))
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    gi = b.field(gm, 'inst')
    ok = _uid('rtok')
    fb.op('JNull', reg=gi, offset=ok)
    et = cx.code.types[cx.fn('Game.isVictoryAvailable').type.value].definition.args[1].value
    # the game's own constructor objects (`blockedVictories` is compared by reference): a MakeEnum is another object, never
    # blocked, so every route read as enabled (live 2026-12-17 closerace: `en` 7 with only Hegemony allowed)
    glob = getattr(cx, 'endreason_globals', None)
    if glob is None:
        from boot import enum_singletons
        glob = cx.endreason_globals = enum_singletons(cx.code, 'logic.state.EndReason')[1]
    er = fb.reg(et)
    fb.op('Mov', dst=raw_mask, src=b.const('i32', 0))
    for r_, nm, bit in ((eh, 'Hegemony', 1), (ec, 'Economy', 2), (eg, 'Political', 4)):
        fb.op('GetGlobal', dst=er, **{'global': glob[nm]})
        fb.op('Mov', dst=r_, src=b.call('Game.isVictoryAvailable', gi, er))
        skip_r = _uid('rtr')
        fb.op('JFalse', cond=r_, offset=skip_r)
        fb.op('Add', dst=raw_mask, a=raw_mask, b=b.const('i32', bit))
        fb.label(skip_r)
    for r_ in (eh, ec, eg):
        fb.op('JTrue', cond=r_, offset=ok)
    for r_ in (eh, ec, eg):
        fb.op('Bool', dst=r_, value=True)
    fb.label(ok)
    mask = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=mask, src=b.const('i32', 0))
    for r_, bit in ((eh, 1), (ec, 2), (eg, 4)):
        skip = _uid('rtm')
        fb.op('JFalse', cond=r_, offset=skip)
        fb.op('Add', dst=mask, a=mask, b=b.const('i32', bit))
        fb.label(skip)
    return eh, ec, eg, mask, raw_mask


def build_bkill_tick(cx, helpers):
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    from rules import cost  # lazy: rules.cost imports the log helpers of rules.common
    _tick(fb, b, cx, t, BK_T, 'end')
    cost.count(fb, b, cx, 'pass.bkill')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    zero = b.const('f64', 0)
    i = fb.reg(cx.t('i32'))
    x = fb.reg(cx.t('ent.Faction'))
    # pass 1: CHOAM ratios (the two largest) and the governor
    market = b.field(st, 'choamMarket')
    cm1, cm2, c = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=cm1, src=zero)
    fb.op('Mov', dst=cm2, src=zero)
    bkc = _global_map(fb, b, cx, 'bkc')
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('p1')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='p1d')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='p1')
    fb.op('Mov', dst=c, src=zero)
    fb.op('JNull', reg=market, offset='p1s')
    fb.op('Mov', dst=c, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', market, x))
    fb.label('p1s')
    b.call('haxe.ds.ObjectMap.set', bkc, fb.dyn(x), fb.dyn(c))
    fb.op('JSLte', a=c, b=cm2, offset='p1')
    fb.op('JSLte', a=c, b=cm1, offset='p1b')
    fb.op('Mov', dst=cm2, src=cm1)
    fb.op('Mov', dst=cm1, src=c)
    fb.op('JAlways', offset='p1')
    fb.label('p1b')
    fb.op('Mov', dst=cm2, src=c)
    fb.op('JAlways', offset='p1')
    fb.label('p1d')
    gov = fb.reg(cx.t('ent.Faction'))
    grem = fb.reg(cx.t('f64'))
    fb.op('Null', dst=gov)
    fb.op('Mov', dst=grem, src=b.const('f64', -1))
    res = b.field(st, 'resolutions')
    fb.op('JNull', reg=res, offset='nogov')
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    ginst = b.field(gm, 'inst')
    fb.op('JNull', reg=ginst, offset='nogov')
    fb.op('Mov', dst=gov, src=b.call('logic.state.ResolutionManager.getCharterOwner', res,
                                     b.call('Game.getGovernorKind', ginst)))
    gr = b.call('logic.state.ResolutionManager.getGovernorRemainingTime', res)
    fb.op('JNull', reg=gr, offset='nogov')
    fb.op('SafeCast', dst=grem, src=fb.dyn(gr))
    fb.label('nogov')
    eh, ec, eg, rmask, rraw = _routes_enabled(fb, b, cx)
    # pass 2: ETA per faction on each enabled route, the best two (padded, for ratios) and the best two real finishes
    late = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=late, value=False)
    fb.op('JNull', reg=gov, offset='ng')
    fb.op('JFalse', cond=eg, offset='ng')
    fb.op('Bool', dst=late, value=True)
    fb.label('ng')
    h, r, prod, eta, rd, q, d, v2 = (fb.reg(cx.t('f64')) for _ in range(8))
    rr = fb.reg(cx.t('String'))  # the route of rd (map bkrt, read by rules/victory.py)
    best, best2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    bi1, bi2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # the two nearest REAL finishes, a consensus leader or not
    lead1, leadi = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    hl1 = fb.reg(cx.t('ent.Faction'))  # the faction with the most hegemony, and the two highest values (LEAD_HEG)
    hl2 = fb.reg(cx.t('ent.Faction'))  # the faction with the second most (the rival of a race, below `lv`)
    hb1, hb2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Null', dst=hl1)
    fb.op('Null', dst=hl2)
    fb.op('Mov', dst=hb1, src=b.const('f64', 0))
    fb.op('Mov', dst=hb2, src=b.const('f64', 0))
    fb.op('Null', dst=lead1)
    fb.op('Null', dst=leadi)
    fb.op('Mov', dst=best, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=best2, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=bi1, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=bi2, src=b.const('f64', ETA_MAX))
    bke = _global_map(fb, b, cx, bks.PLAN_ETA)
    own_map = _global_map(fb, b, cx, bks.OWN_ETA)
    own = fb.reg(cx.t('f64'))
    bkd, bkrt = (_global_map(fb, b, cx, n) for n in (bks.REAL_ETA, bks.ROUTE_NAME))
    bkdh, bkdc, bkdg = (_global_map(fb, b, cx, n) for n in (bks.ROUTE_HEG, bks.ROUTE_CHOAM, bks.ROUTE_GOV))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('p2')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='p2d')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='p2')
    # an eliminated faction (`State.losePlayer`: its main bases, structures and units are gone, it stays in `State.factions`):
    # it is no contender and keeps no finish, route or ETA of its own: the stale reading would keep it the leader's days
    fb.op('JNotNull', reg=b.call('ent.Faction.get_mainBase', x), offset='p2l')
    for m_ in (bke, bkd, bkrt, bkdh, bkdc, bkdg, own_map):
        b.call('haxe.ds.ObjectMap.remove', m_, fb.dyn(x))
    fb.op('JAlways', offset='p2')
    fb.label('p2l')
    fb.op('Mov', dst=h, src=b.call('ent.Faction.getResource', x, b.const('i32', 7)))
    fb.op('JFalse', cond=eh, offset='hh_d')  # no positional fallback on a disabled route
    fb.op('JSGte', a=hb2, b=h, offset='hh_d')
    fb.op('JSGte', a=hb1, b=h, offset='hh_2')
    fb.op('Mov', dst=hb2, src=hb1)
    fb.op('Mov', dst=hl2, src=hl1)
    fb.op('Mov', dst=hb1, src=h)
    fb.op('Mov', dst=hl1, src=x)
    fb.op('JAlways', offset='hh_d')
    fb.label('hh_2')
    fb.op('Mov', dst=hb2, src=h)
    fb.op('Mov', dst=hl2, src=x)
    fb.label('hh_d')
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', 7)))
    # r: the cached passive production per day (logged `bthreat` r). Not an observed rate: a Hegemony total that gains in jumps
    # (villages, taxes) has no rate to read off its past; the finish is rules/hegfinish.py's structural estimate
    fb.op('Mov', dst=r, src=prod)
    fb.op('Mov', dst=eta, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=own, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rd, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rr, src=fb.string('none'))
    for m_ in (bkdh, bkdc, bkdg):  # a route that stops being plausible leaves no stale finish
        b.call('haxe.ds.ObjectMap.remove', m_, fb.dyn(x))
    # hegemony: the real days, then the padded ETA
    fb.op('JFalse', cond=eh, offset='he_d')
    fb.op('JSLt', a=h, b=b.const('f64', LATE_HEG), offset='nlate')
    fb.op('Bool', dst=late, value=True)
    fb.label('nlate')
    # rules/hegfinish.py: passive production + the next payable spice taxes + the captures that land in time (-1: failed)
    fb.op('Mov', dst=q, src=b.const('f64', -1))
    cost.count(fb, b, cx, 'heg.fac')
    emit_heg_finish(fb, b, cx, helpers, x, st, t, h, prod, q, H_WIN, own)
    # the estimate fails (-1) or finds no finish in ETA_MAX days (no payable tax and no passive production: nothing recurs): the
    # faction has no hegemony finish here; the leader's own days, if it is the leader, come from the position below (hv_far)
    fb.op('JSLt', a=q, b=zero, offset='he_d')
    fb.op('JSLt', a=q, b=b.const('f64', ETA_MAX), offset='he_q')
    fb.op('JAlways', offset='he_d')
    fb.label('he_q')
    fb.op('Mov', dst=d, src=q)
    fb.op('JSGte', a=d, b=zero, offset='he_pos')
    fb.op('Mov', dst=d, src=zero)
    fb.label('he_pos')
    b.call('haxe.ds.ObjectMap.set', bkdh, fb.dyn(x), fb.dyn(d))
    fb.op('JSGte', a=d, b=rd, offset='he_r')
    fb.op('Mov', dst=rd, src=d)
    fb.op('Mov', dst=rr, src=fb.string('heg'))
    fb.label('he_r')
    fb.op('JSGte', a=q, b=eta, offset='he_d')
    fb.op('Mov', dst=eta, src=q)
    fb.label('he_d')
    # CHOAM: the real days of every plausible holder, the padded ETA only for the clear top holder
    fb.op('SafeCast', dst=c, src=b.call('haxe.ds.ObjectMap.get', bkc, fb.dyn(x)))
    fb.op('JFalse', cond=ec, offset='ce_d')
    choam_finish(fb, b, cx, x, d, 'ce_d')  # rules/choam.py: its plausible days (absent: no CHOAM route for it)
    fb.op('JSLt', a=d, b=b.const('f64', CH_NONE), offset='ce_k')
    b.call('haxe.ds.ObjectMap.remove', bkdc, fb.dyn(x))  # no finish in sight (or held off by the other holders): no CHOAM route
    fb.op('JAlways', offset='ce_d')
    fb.label('ce_k')
    fb.op('JSGte', a=d, b=zero, offset='ce_pos')
    fb.op('Mov', dst=d, src=zero)
    fb.label('ce_pos')
    b.call('haxe.ds.ObjectMap.set', bkdc, fb.dyn(x), fb.dyn(d))
    fb.op('JSGte', a=d, b=rd, offset='ce_r')
    fb.op('Mov', dst=rd, src=d)
    fb.op('Mov', dst=rr, src=fb.string('choam'))
    fb.label('ce_r')
    fb.op('JSGte', a=c, b=_ratio(fb, b, CHOAM_MIN), offset='ce_hi')
    fb.op('JSLt', a=c, b=_ratio(fb, b, CHOAM_EARLY_MIN), offset='ce_d')
    fb.op('JSGt', a=d, b=b.const('f64', CHOAM_EARLY_D), offset='ce_d')
    fb.op('JSGte', a=cm2, b=_ratio(fb, b, CHOAM_RIVAL), offset='ce_d')
    fb.label('ce_hi')
    fb.op('JSLt', a=c, b=cm1, offset='ce_d')
    fb.op('Bool', dst=late, value=True)
    # The private race uses the same clear-holder gate. A paid Annex can change which route wins.
    fb.op('JSGte', a=d, b=own, offset='ce_plan')
    fb.op('Mov', dst=own, src=d)
    fb.label('ce_plan')
    fb.op('JSGte', a=d, b=eta, offset='ce_d')
    fb.op('Mov', dst=eta, src=d)
    fb.label('ce_d')
    # Governor: rules/council.py's days to its earliest win (holder countdown, next election or charter hold)
    fb.op('JFalse', cond=eg, offset='ge_d')
    gov_finish(fb, b, cx, x, q, 'ge_d')
    fb.op('JSGte', a=q, b=zero, offset='ge_pos')
    fb.op('Mov', dst=q, src=zero)
    fb.label('ge_pos')
    b.call('haxe.ds.ObjectMap.set', bkdg, fb.dyn(x), fb.dyn(q))
    fb.op('JSGt', a=q, b=b.const('f64', ETA_Q), offset='ge_nl')
    fb.op('Bool', dst=late, value=True)  # an eligible Governor candidate (cnfin) within ETA_Q days is a threat the others see
    fb.label('ge_nl')
    fb.op('JSGte', a=q, b=rd, offset='ge_r')
    fb.op('Mov', dst=rd, src=q)
    fb.op('Mov', dst=rr, src=fb.string('gov'))
    fb.label('ge_r')
    fb.op('JSGte', a=q, b=own, offset='ge_plan')
    fb.op('Mov', dst=own, src=q)
    fb.label('ge_plan')
    fb.op('JSGte', a=q, b=eta, offset='ge_d')
    fb.op('Mov', dst=eta, src=q)
    fb.label('ge_d')
    b.call('haxe.ds.ObjectMap.set', own_map, fb.dyn(x), fb.dyn(own))
    b.call('haxe.ds.ObjectMap.set', bkd, fb.dyn(x), fb.dyn(rd))
    b.call('haxe.ds.ObjectMap.set', bkrt, fb.dyn(x), fb.dyn(rr))
    fb.op('JSGt', a=rd, b=b.const('f64', IMMINENT_D), offset='ni_d')
    fb.op('Bool', dst=late, value=True)  # a finish this near is late whatever the clear-holder gate says
    fb.label('ni_d')
    # past the win line (a testbed match doesn't end at 30k: everyone reached 40k) the ETA would go negative and the
    # LEAD_RATIO test would crown one of several tied factions: clamp at 0, + 1 day, so a tie stays a tie (no leader)
    fb.op('JSGte', a=eta, b=zero, offset='eta_pos')
    fb.op('Mov', dst=eta, src=zero)
    fb.label('eta_pos')
    fb.op('Add', dst=eta, a=eta, b=b.const('f64', 1))
    b.call('haxe.ds.ObjectMap.set', bke, fb.dyn(x), fb.dyn(eta))
    # best two (padded)
    fb.op('JSGte', a=eta, b=best2, offset='bt_d')
    fb.op('JSGte', a=eta, b=best, offset='bt_2')
    fb.op('Mov', dst=best2, src=best)
    fb.op('Mov', dst=best, src=eta)
    fb.op('Mov', dst=lead1, src=x)
    fb.op('JAlways', offset='bt_d')
    fb.label('bt_2')
    fb.op('Mov', dst=best2, src=eta)
    fb.label('bt_d')
    # best two (real finishes: the nearest contender on any enabled route)
    fb.op('JSGte', a=rd, b=bi2, offset='bi_d')
    fb.op('JSGte', a=rd, b=bi1, offset='bi_2')
    fb.op('Mov', dst=bi2, src=bi1)
    fb.op('Mov', dst=bi1, src=rd)
    fb.op('Mov', dst=leadi, src=x)
    fb.op('JAlways', offset='bi_d')
    fb.label('bi_2')
    fb.op('Mov', dst=bi2, src=rd)
    fb.label('bi_d')
    # threat row
    _throttle(fb, b, cx, 'bthreatl', x, THREAT_LOG, 'p2')
    gd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gd, src=b.const('f64', -1))
    fb.op('JNotEq', a=x, b=gov, offset='tl_g')
    fb.op('SDiv', dst=gd, a=grem, b=b.const('f64', DAY))
    fb.label('tl_g')
    fb.op('JNotEq', a=rraw, b=b.const('i32', 0), offset='tl_log')
    fb.op('Mov', dst=eta, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rd, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rr, src=fb.string('none'))
    fb.label('tl_log')
    _log_ev(fb, b, cx, helpers, 'bthreat', [('f', fb.get(x, 'kind')), ('h', h), ('r', r), ('c%', c), ('gov', gd),
                                            ('eta', eta), ('d', rd), ('rt', fb.dyn(rr))])
    fb.op('JAlways', offset='p2')
    fb.label('p2d')
    # leader, shared (keyed by the State)
    sk = fb.dyn(st)
    bkl, bkcand, bkct = (_global_map(fb, b, cx, n) for n in (bks.LEADER, 'bkcand', 'bkct'))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.ROUTES_ON), sk, fb.dyn(rmask))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.ROUTES_RAW), sk, fb.dyn(rraw))
    fb.op('JEq', a=rraw, b=b.const('i32', 0), offset='sn_clr')
    fb.op('JNull', reg=leadi, offset='sn_clr')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.SOON), sk, fb.dyn(leadi))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.SOON_D), sk, fb.dyn(bi1))
    fb.op('JAlways', offset='sn_d')
    fb.label('sn_clr')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.SOON), sk)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.SOON_D), sk)
    fb.label('sn_d')
    cur, cand = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=cand)
    nfc = fb.reg(cx.t('bool'))  # the candidate is the nearer-finish one (NEAR_HOLD, below)
    fb.op('Bool', dst=nfc, value=False)
    fb.op('Mov', dst=cur, src=b.cast(b.call('haxe.ds.ObjectMap.get', bkl, sk), 'ent.Faction'))
    # the sitting leader was eliminated (its base was the kill): there is no leader to keep and nothing to confirm a replacement
    # against, so the seat is empty at once (the victory decision reads none: level 0, no target) and the next leader is
    # chosen below by the same rules as at the start of a match, from the factions still standing
    fb.op('JNull', reg=cur, offset='lg_d')
    fb.op('JNotNull', reg=b.call('ent.Faction.get_mainBase', cur), offset='lg_d')
    _log_ev(fb, b, cx, helpers, 'bkill', [('f', fb.get(fac, 'kind')), ('act', 'gone'), ('tgt', fb.get(cur, 'kind'))])
    b.call('haxe.ds.ObjectMap.remove', bkl, sk)
    fb.op('Null', dst=cur)
    fb.label('lg_d')
    # a sitting hegemony leader stays late down to LATE_KEEP x LATE_HEG while it still holds the top (the coalition's own cuts of its
    # villages must not end the plan: killplan 20261217-151125, Atreides 18.8-19.6k from g1080, plan level 0 until g1600)
    fb.op('JFalse', cond=eh, offset='lk_d')
    fb.op('JNull', reg=cur, offset='lk_d')
    fb.op('JNotEq', a=hl1, b=cur, offset='lk_d')
    fb.op('JSLt', a=hb1, b=b.const('f64', LATE_HEG * LATE_KEEP), offset='lk_d')
    fb.op('Bool', dst=late, value=True)
    fb.label('lk_d')
    fb.op('JFalse', cond=late, offset='cand_d')
    fb.op('JNull', reg=cur, offset='c_new')
    ecv = b.call('haxe.ds.ObjectMap.get', bke, fb.dyn(cur))
    fb.op('JNull', reg=ecv, offset='c_new')  # no finish reading for it
    ecur = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ecur, src=ecv)
    # an imminent finish that is not the sitting leader's is examined first
    fb.op('JEq', a=leadi, b=cur, offset='s_keep')
    fb.op('JSGte', a=bi1, b=bi2, offset='s_keep')
    fb.op('JSGt', a=bi1, b=b.const('f64', IMMINENT_D), offset='s_keep')
    fb.op('JAlways', offset='c_imm')
    fb.label('s_keep')
    # a sitting leader that still holds the late hegemony top (within LEAD_HEG x LEAD_KEEP of the top faction) is kept whatever
    # any ETA says: hegemony is a position, the finish estimates of a faction that gains in jumps are not (killplan
    # 0a798807: the window rate of Fremen, 2k behind, read 39 days against Atreides' 101 at g1740, the leader was dropped
    # for Fremen and Atreides' pact got peace from the whole coalition until g2130; Atreides won at g3601)
    fb.op('JFalse', cond=eh, offset='s_eta')
    fb.op('JNull', reg=hl1, offset='s_eta')
    fb.op('Mov', dst=v2, src=b.call('ent.Faction.getResource', cur, b.const('i32', 7)))
    fb.op('JSLt', a=v2, b=b.const('f64', LATE_HEG * LATE_KEEP), offset='s_eta')
    # overtaken: another faction holds the late hegemony top with more hegemony AND a real finish no later than the sitting
    # leader's: it is the leader candidate (LEAD_CONFIRM s hold below). The position band below only keeps a leader that is
    # still the top or whose rival is not yet nearer to the win (killplan 20261217-173548: Fremen passed Atreides at g4680,
    # real finishes tied 17 / 17 -> 13 / 13 -> 9 / 9, the band kept Atreides to g5120 and the members fed and attacked the wrong
    # faction; Fremen won at g5250)
    fb.op('JEq', a=hl1, b=cur, offset='ot_k')
    fb.op('JSLt', a=hb1, b=b.const('f64', LATE_HEG), offset='ot_k')
    fb.op('JSLte', a=hb1, b=v2, offset='ot_k')
    otr, otc = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    otv = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(hl1))
    fb.op('JNull', reg=otv, offset='ot_k')
    fb.op('SafeCast', dst=otr, src=otv)
    otv = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(cur))
    fb.op('JNull', reg=otv, offset='ot_k')
    fb.op('SafeCast', dst=otc, src=otv)
    fb.op('JSGt', a=otr, b=otc, offset='ot_k')
    # ... and by a clear margin, scaled by its distance to the win line (OVERTAKE_K): a few hundred of lead 7k from 30k is a race the
    # next tax or Annex swaps back, and every swap drops the campaign, truces the old leader and wars the members (killplan
    # 20261217-231522: Fremen 23.7k vs Atreides 23.4k, finish 73 vs 97 d inflated by our own Annex of Birnin, crowned g3070,
    # Atreides again g3510); in the endgame sprint (<= 15d or >= 27k Heg) a strictly faster REAL_ETA overtakes on any raw lead
    fb.op('Sub', dst=q, a=hb1, b=v2)
    fb.op('Sub', dst=d, a=b.const('f64', H_WIN), b=hb1)
    fb.op('Mul', dst=d, a=d, b=_ratio(fb, b, OVERTAKE_K))
    fb.op('JSGte', a=q, b=d, offset='ot_ok')
    fb.op('JSGte', a=otr, b=otc, offset='ot_k')
    fb.op('JSLte', a=otr, b=b.const('f64', LATE_SPRINT_D), offset='ot_ok')
    fb.op('JSLt', a=hb1, b=b.const('f64', LATE_SPRINT_HEG), offset='ot_k')
    fb.label('ot_ok')
    fb.op('Mov', dst=cand, src=hl1)
    fb.op('JAlways', offset='cand_d')
    fb.label('ot_k')
    # nearer finish: the hegemony top is not always the one that wins first (taxes and captures land on the lower faction): a
    # contender of the leader (heg_contender band) whose hegemony finish is its nearest, strictly the nearest real finish of all,
    # at any distance and <= NEAR_RATIO x the leader's real days becomes the candidate (NEAR_HOLD hold below, hysteresis once held)
    fb.op('JNull', reg=leadi, offset='nf_d')
    fb.op('JEq', a=leadi, b=cur, offset='nf_d')
    fb.op('JSGte', a=bi1, b=bi2, offset='nf_d')
    heg_contender(fb, b, cx, leadi, cur, 'nf_c')
    fb.op('JAlways', offset='nf_d')
    fb.label('nf_c')
    nfv = b.call('haxe.ds.ObjectMap.get', bkdh, fb.dyn(leadi))
    fb.op('JNull', reg=nfv, offset='nf_d')
    fb.op('SafeCast', dst=otr, src=nfv)
    fb.op('JSGt', a=otr, b=bi1, offset='nf_d')
    nfv = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(cur))
    fb.op('JNull', reg=nfv, offset='nf_d')
    fb.op('SafeCast', dst=otc, src=nfv)
    fb.op('JSGte', a=otr, b=otc, offset='nf_d')
    # Hysteresis on hold: once bkcand already holds leadi with an active bkct, don't wipe confirmation on 1-day ratio jitter
    nfcv = b.call('haxe.ds.ObjectMap.get', bkcand, sk)
    fb.op('JNull', reg=nfcv, offset='nf_rat')
    fb.op('JNotEq', a=b.cast(nfcv, 'ent.Faction'), b=leadi, offset='nf_rat')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', bkct, sk), offset='nf_ok')
    fb.label('nf_rat')
    fb.op('Mul', dst=otc, a=otc, b=_ratio(fb, b, NEAR_RATIO))
    fb.op('JSGt', a=otr, b=otc, offset='nf_d')
    fb.label('nf_ok')
    fb.op('Mov', dst=cand, src=leadi)
    fb.op('Bool', dst=nfc, value=True)
    fb.op('JAlways', offset='cand_d')
    fb.label('nf_d')
    # Non-Hegemony rival switch: never let a sitting Hegemony position band block a strictly faster CHOAM/Gov
    # finisher (e.g. Smugglers sitting at sd=8..32d CHOAM while a Hegemony leader holds LEAD_HEG x LEAD_KEEP).
    fb.op('JNull', reg=leadi, offset='nh_d')
    fb.op('JEq', a=leadi, b=cur, offset='nh_d')
    fb.op('JSGte', a=bi1, b=bi2, offset='nh_d')
    fb.op('JSGt', a=bi1, b=b.const('f64', ETA_Q), offset='nh_d')
    nhrt = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(leadi))
    fb.op('JNull', reg=nhrt, offset='nh_d')
    nhrs = b.cast(nhrt, 'String')
    fb.op('JEq', a=b.call('String.__compare', nhrs, fb.dyn(fb.string('heg'))), b=b.const('i32', 0), offset='nh_d')
    fb.op('JEq', a=b.call('String.__compare', nhrs, fb.dyn(fb.string('none'))), b=b.const('i32', 0), offset='nh_d')
    fb.op('JNotEq', a=b.call('String.__compare', nhrs, fb.dyn(fb.string('choam'))), b=b.const('i32', 0), offset='nh_gov')
    nhcv = b.call('haxe.ds.ObjectMap.get', bkc, fb.dyn(leadi))
    fb.op('JNull', reg=nhcv, offset='nh_d')
    fb.op('SafeCast', dst=q, src=nhcv)
    fb.op('JSLt', a=q, b=_ratio(fb, b, CHOAM_EARLY_MIN), offset='nh_d')
    fb.op('JAlways', offset='nh_choam')
    fb.label('nh_gov')
    fb.op('JNotEq', a=b.call('String.__compare', nhrs, fb.dyn(fb.string('gov'))), b=b.const('i32', 0), offset='nh_choam')
    nhlv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CN_LIMIT), fb.dyn(leadi))
    fb.op('JNull', reg=nhlv, offset='nh_choam')
    fb.op('JEq', a=b.call('String.__compare', b.cast(nhlv, 'String'), fb.dyn(fb.string('charter'))),
          b=b.const('i32', 0), offset='nh_d')
    fb.label('nh_choam')
    nh_cur = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=nh_cur, src=b.const('f64', ETA_MAX))
    nhdv = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(cur))
    fb.op('JNull', reg=nhdv, offset='nh_cmp')
    fb.op('SafeCast', dst=nh_cur, src=nhdv)
    fb.label('nh_cmp')
    fb.op('Mul', dst=nh_cur, a=nh_cur, b=_ratio(fb, b, SWITCH_RATIO))
    fb.op('JSGt', a=bi1, b=nh_cur, offset='nh_d')
    fb.op('Mov', dst=cand, src=leadi)
    fb.op('JAlways', offset='cand_d')
    fb.label('nh_d')
    fb.op('Sub', dst=q, a=hb1, b=v2)
    fb.op('JSGte', a=q, b=b.const('f64', LEAD_HEG * LEAD_KEEP), offset='s_eta')
    fb.op('Mov', dst=cand, src=cur)
    fb.op('JAlways', offset='cand_d')
    fb.label('s_eta')
    # If a sitting CHOAM/Gov leader was crowned via its real finish (e.g. contested CHOAM where `bke` stayed 999),
    # use its real finish (+1 padding) when tighter than `ecur` so it does not drop and ping-pong back to Hegemony.
    sert = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(cur))
    fb.op('JNull', reg=sert, offset='se_ok')
    sers = b.cast(sert, 'String')
    fb.op('JEq', a=b.call('String.__compare', sers, fb.dyn(fb.string('heg'))), b=b.const('i32', 0), offset='se_ok')
    fb.op('JEq', a=b.call('String.__compare', sers, fb.dyn(fb.string('none'))), b=b.const('i32', 0), offset='se_ok')
    fb.op('JNotEq', a=b.call('String.__compare', sers, fb.dyn(fb.string('choam'))), b=b.const('i32', 0), offset='se_rd')
    secv = b.call('haxe.ds.ObjectMap.get', bkc, fb.dyn(cur))
    fb.op('JNull', reg=secv, offset='se_ok')
    fb.op('SafeCast', dst=q, src=secv)
    fb.op('JSLt', a=q, b=_ratio(fb, b, CHOAM_EARLY_MIN), offset='se_ok')
    fb.label('se_rd')
    sedv = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(cur))
    fb.op('JNull', reg=sedv, offset='se_ok')
    fb.op('SafeCast', dst=q, src=sedv)
    fb.op('Add', dst=q, a=q, b=b.const('f64', 1))
    fb.op('JSGte', a=q, b=ecur, offset='se_ok')
    fb.op('Mov', dst=ecur, src=q)
    fb.label('se_ok')
    # a sitting leader on the other routes: kept while <= ETA_Q, unless another faction is clearly ahead
    fb.op('JSGt', a=ecur, b=b.const('f64', int(ETA_Q * KEEP_K)), offset='c_imm')
    fb.op('Mov', dst=cand, src=cur)
    # Non-Hegemony sitting leader (or fallen Hegemony leader): allow a strictly faster real-finish challenger to
    # overtake immediately in the endgame sprint (<= LATE_SPRINT_D or >= LATE_SPRINT_HEG) or via NEAR_RATIO (0.75)
    # with NEAR_HOLD hysteresis, instead of forcing SWITCH_RATIO = 0.60 on a stalled CHOAM/Gov leader.
    fb.op('JNull', reg=leadi, offset='se_chk')
    fb.op('JEq', a=leadi, b=cur, offset='se_chk')
    fb.op('JSGte', a=bi1, b=bi2, offset='se_chk')
    se_cdv = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(cur))
    fb.op('JNull', reg=se_cdv, offset='se_chk')
    se_cd = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=se_cd, src=se_cdv)
    fb.op('JSGte', a=bi1, b=se_cd, offset='se_chk')
    se_lrt = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(leadi))
    fb.op('JNull', reg=se_lrt, offset='se_ng')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(se_lrt, 'String'), fb.dyn(fb.string('gov'))),
          b=b.const('i32', 0), offset='se_ng')
    se_llv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CN_LIMIT), fb.dyn(leadi))
    fb.op('JNull', reg=se_llv, offset='se_ng')
    fb.op('JEq', a=b.call('String.__compare', b.cast(se_llv, 'String'), fb.dyn(fb.string('charter'))),
          b=b.const('i32', 0), offset='se_chk')
    fb.label('se_ng')
    fb.op('JSLte', a=bi1, b=b.const('f64', LATE_SPRINT_D), offset='se_sp')
    fb.op('JFalse', cond=eh, offset='se_nr')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', leadi, b.const('i32', 7)),
          b=b.const('f64', LATE_SPRINT_HEG), offset='se_nr')
    fb.label('se_sp')
    fb.op('Mov', dst=cand, src=leadi)
    fb.op('JAlways', offset='cand_d')
    fb.label('se_nr')
    se_cv = b.call('haxe.ds.ObjectMap.get', bkcand, sk)
    fb.op('JNull', reg=se_cv, offset='se_rat')
    fb.op('JNotEq', a=b.cast(se_cv, 'ent.Faction'), b=leadi, offset='se_rat')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', bkct, sk), offset='se_nf')
    fb.label('se_rat')
    fb.op('Mul', dst=q, a=se_cd, b=_ratio(fb, b, NEAR_RATIO))
    fb.op('JSGt', a=bi1, b=q, offset='se_chk')
    fb.label('se_nf')
    fb.op('Mov', dst=cand, src=leadi)
    fb.op('Bool', dst=nfc, value=True)
    fb.op('JAlways', offset='cand_d')
    fb.label('se_chk')
    fb.op('JEq', a=lead1, b=cur, offset='cand_d')
    fb.op('Mul', dst=q, a=ecur, b=_ratio(fb, b, SWITCH_RATIO))
    fb.op('JSGt', a=best, b=q, offset='cand_d')
    sgrt = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(lead1))
    fb.op('JNull', reg=sgrt, offset='se_sw')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(sgrt, 'String'), fb.dyn(fb.string('gov'))),
          b=b.const('i32', 0), offset='se_sw')
    sglv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CN_LIMIT), fb.dyn(lead1))
    fb.op('JNull', reg=sglv, offset='se_sw')
    fb.op('JEq', a=b.call('String.__compare', b.cast(sglv, 'String'), fb.dyn(fb.string('charter'))),
          b=b.const('i32', 0), offset='cand_d')
    fb.label('se_sw')
    fb.op('Mov', dst=cand, src=lead1)
    fb.op('JAlways', offset='cand_d')
    fb.label('c_new')
    fb.op('JNull', reg=lead1, offset='c_imm')
    # ETA_Q bounds the days of a threat that is not yet in position. The late hegemony top (>= LATE_HEG) is in position: its days
    # (10k to go at the production + taxes, 150+ days) are no reason to wait, the LEAD_RATIO test against the next finish decides
    # (killplan 134810 / 125641: Atreides at 20.1k / 20.6k from g~800, eta 161 vs 259 = 0.62, named g2110 / g1870 only when the
    # days fell to ETA_Q)
    fb.op('JFalse', cond=eh, offset='cn_q')
    fb.op('JNotEq', a=lead1, b=hl1, offset='cn_q')
    fb.op('JSLt', a=hb1, b=b.const('f64', LATE_HEG), offset='cn_q')
    fb.op('JAlways', offset='cn_r')
    fb.label('cn_q')
    fb.op('JSGt', a=best, b=b.const('f64', ETA_Q), offset='c_imm')
    fb.label('cn_r')
    fb.op('Mul', dst=q, a=best2, b=_ratio(fb, b, LEAD_RATIO))
    fb.op('JSGt', a=best, b=q, offset='c_imm')
    fb.op('Mov', dst=cand, src=lead1)
    fb.op('JAlways', offset='cand_d')
    fb.label('c_imm')
    fb.op('JNull', reg=leadi, offset='c_run')
    fb.op('JSGte', a=bi1, b=bi2, offset='c_run')  # a tie crowns nobody
    fb.op('JSGt', a=bi1, b=b.const('f64', IMMINENT_D), offset='c_run')
    fb.op('Mov', dst=cand, src=leadi)
    fb.op('JAlways', offset='cand_d')
    # nobody qualified by ETA or imminence: a clear late hegemony lead is the leader (LEAD_HEG; the sitting holder keeps it down to LEAD_KEEP x)
    fb.label('c_run')
    fb.op('JNull', reg=hl1, offset='cand_d')
    fb.op('Mov', dst=q, src=b.const('f64', LEAD_HEG))
    fb.op('Mov', dst=v2, src=b.const('f64', LATE_HEG))
    fb.op('JNotEq', a=hl1, b=cur, offset='cr_g')
    fb.op('Mov', dst=q, src=b.const('f64', LEAD_HEG * LEAD_KEEP))
    fb.op('Mov', dst=v2, src=b.const('f64', LATE_HEG * LATE_KEEP))
    fb.label('cr_g')
    fb.op('JSLt', a=hb1, b=v2, offset='cand_d')
    # a RACE: the second faction is late too (v2 is the band's own edge, the sitting holder's lower one): both are within reach of the 30k
    # that ends the game, so the top is the leader at any lead (RACE_LEAD) and the others act against it now; waiting for LEAD_HEG or an
    # ETA gap left 58 game days of 20k-30k with no response (killplan 140258). A tie still crowns nobody; the sitting leader is kept down
    # to LEAD_HEG x LEAD_KEEP and replaced only by the overtake rule above, so a close race does not swap leaders on every tax
    fb.op('JSLt', a=hb2, b=v2, offset='cr_n')
    fb.op('Mov', dst=q, src=b.const('f64', RACE_LEAD))
    fb.label('cr_n')
    fb.op('Sub', dst=d, a=hb1, b=hb2)
    fb.op('JSLt', a=d, b=q, offset='cand_d')
    fb.op('Mov', dst=cand, src=hl1)
    fb.label('cand_d')
    # confirmation: a changed candidate holds LEAD_CONFIRM s (a nearer-finish one NEAR_HOLD s) before it replaces the leader (an imminent one: the next pass)
    pcv = b.call('haxe.ds.ObjectMap.get', bkcand, sk)
    pc = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=pc, src=b.cast(pcv, 'ent.Faction'))
    fb.op('JEq', a=pc, b=cand, offset='cf_same')
    fb.op('JNull', reg=pcv, offset='cf_set')
    fb.label('cf_set')
    fb.op('JNull', reg=cand, offset='cf_clr')
    b.call('haxe.ds.ObjectMap.set', bkcand, sk, fb.dyn(cand))
    fb.op('JAlways', offset='cf_t')
    fb.label('cf_clr')
    b.call('haxe.ds.ObjectMap.remove', bkcand, sk)
    fb.label('cf_t')
    b.call('haxe.ds.ObjectMap.set', bkct, sk, fb.dyn(t))
    fb.op('JAlways', offset='lv')
    fb.label('cf_same')
    fb.op('JEq', a=cand, b=cur, offset='lv')
    ctv = b.call('haxe.ds.ObjectMap.get', bkct, sk)
    fb.op('JNull', reg=ctv, offset='lv')
    fb.op('SafeCast', dst=q, src=ctv)
    fb.op('Sub', dst=q, a=t, b=q)
    wcf = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=wcf, src=b.const('f64', LEAD_CONFIRM))
    fb.op('JFalse', cond=nfc, offset='cf_nh')
    fb.op('JSLte', a=bi1, b=b.const('f64', LATE_SPRINT_D), offset='cf_nh')
    fb.op('Mov', dst=wcf, src=b.const('f64', NEAR_HOLD))
    fb.label('cf_nh')
    fb.op('JNotEq', a=cand, b=leadi, offset='cf_w')
    fb.op('JSGte', a=bi1, b=bi2, offset='cf_w')
    fb.op('JSGt', a=bi1, b=b.const('f64', IMMINENT_D), offset='cf_w')
    fb.op('Mov', dst=wcf, src=zero)
    fb.label('cf_w')
    # ... and never longer than the candidate's own runway to the imminence window: a candidate whose real finish is X s from
    # IMMINENT_D days is crowned at the latest then (the imminent rule above), so a hold past that only spends the runway
    # (killplan 20261217-223720: crowned grant + 92 s with a real finish ~190 s out, so disrupt had ~150 s to mobilize)
    fb.op('JNull', reg=cand, offset='cf_n')
    dcv = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(cand))
    fb.op('JNull', reg=dcv, offset='cf_n')
    dcr = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=dcr, src=dcv)
    fb.op('Sub', dst=dcr, a=dcr, b=b.const('f64', IMMINENT_D))
    fb.op('Mul', dst=dcr, a=dcr, b=b.const('f64', DAY))
    fb.op('JSGte', a=dcr, b=wcf, offset='cf_n')
    fb.op('Mov', dst=wcf, src=dcr)  # <= 0: the next pass crowns it
    fb.label('cf_n')
    fb.op('JSLt', a=q, b=wcf, offset='lv')
    fb.op('JNull', reg=cand, offset='ld_clr')
    b.call('haxe.ds.ObjectMap.set', bkl, sk, fb.dyn(cand))
    fb.op('JAlways', offset='ld_log')
    fb.label('ld_clr')
    b.call('haxe.ds.ObjectMap.remove', bkl, sk)
    fb.label('ld_log')
    fb.op('Mov', dst=cur, src=cand)
    _log_ev(fb, b, cx, helpers, 'bkill', [('f', fb.get(fac, 'kind')), ('act', 'leader'), ('tgt', fb.get(cand, 'kind')),
                                          ('eta_l', best), ('eta_2', best2), ('real', bi1), ('real_2', bi2)])
    fb.label('lv')
    # the leader's RIVAL (map `bkrv`): the other racer. In a race (the leader and the next hegemony faction both late, the second less
    # than LEAD_HEG x LEAD_KEEP = 1750 behind — matching `heg_contender`, refining 032d7c4's 3500/4900 after normal matches
    # 20261219-125941 (min gap 2145) and 20261219-120413 (gap 3485) falsely flagged coalition partner Fremen as rival and triggered
    # backstab `vtg2` wars while real two-racer matches 20261218-153731 (gap 328 -> -2666) and 20261218-140258 (gap 400..1600) sit well
    # inside 1750) the leader's own response is against that faction, as every other faction's is against the leader. Hysteresis on both
    # edges (LATE_KEEP, RIVAL_KEEP on the contender band: 1750 enter, 2450 keep) prevents tax/village flips between race war and `lead`
    bkrv = _global_map(fb, b, cx, RIVAL)
    rvf, rvo = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    rvh, rvq, rvg = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=rvo, src=b.cast(b.call('haxe.ds.ObjectMap.get', bkrv, sk), 'ent.Faction'))
    fb.op('Null', dst=rvf)
    fb.op('JNull', reg=cur, offset='rv_d')
    fb.op('JFalse', cond=eh, offset='rv_nh')
    fb.op('Mov', dst=rvf, src=hl1)
    fb.op('Mov', dst=rvh, src=hb1)
    fb.op('JNotEq', a=hl1, b=cur, offset='rv_c')
    fb.op('Mov', dst=rvf, src=hl2)
    fb.op('Mov', dst=rvh, src=hb2)
    fb.label('rv_c')
    fb.op('JNull', reg=rvf, offset='rv_nh')
    rvc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rvc, src=b.call('ent.Faction.getResource', cur, b.const('i32', 7)))
    fb.op('JSLt', a=rvc, b=b.const('f64', LATE_HEG * LATE_KEEP), offset='rv_n')
    fb.op('Mov', dst=rvq, src=b.const('f64', LATE_HEG))
    fb.op('Mov', dst=rvg, src=b.const('f64', LEAD_HEG * LEAD_KEEP))
    fb.op('JEq', a=rvo, b=rvf, offset='rv_k')
    fb.op('JNull', reg=rvo, offset='rv_t')
    fb.op('JEq', a=rvo, b=cur, offset='rv_t')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', rvo), offset='rv_t')
    fb.op('Mov', dst=rvq, src=b.call('ent.Faction.getResource', rvo, b.const('i32', 7)))
    fb.op('JSLt', a=rvq, b=b.const('f64', LATE_HEG * LATE_KEEP), offset='rv_tr')
    fb.op('Sub', dst=rvq, a=rvc, b=rvq)
    fb.op('JSGte', a=rvq, b=b.const('f64', LEAD_HEG * LEAD_KEEP * RIVAL_KEEP), offset='rv_tr')
    fb.label('rv_k')
    fb.op('Mov', dst=rvq, src=b.const('f64', LATE_HEG * LATE_KEEP))
    fb.op('Mov', dst=rvg, src=b.const('f64', LEAD_HEG * LEAD_KEEP * RIVAL_KEEP))
    fb.op('JAlways', offset='rv_t')
    fb.label('rv_tr')
    fb.op('Mov', dst=rvq, src=b.const('f64', LATE_HEG))
    fb.label('rv_t')
    fb.op('JSLt', a=rvh, b=rvq, offset='rv_n')
    fb.op('Sub', dst=rvq, a=rvc, b=rvh)
    fb.op('JSGte', a=rvq, b=rvg, offset='rv_n')
    fb.op('JAlways', offset='rv_nh')
    fb.label('rv_n')
    fb.op('Null', dst=rvf)
    fb.label('rv_nh')
    # Live non-Hegemony / multi-route rival (CHOAM / Gov / fast REAL_ETA): never drop a live contender (REAL_ETA <= 45d,
    # CH_FINISH <= 45d, or >= 25% CHOAM with an active path / >= 38% CHOAM) when another faction holds the Hegemony lead.
    # During a Hegemony race (`rv_has_heg`), compare finite REAL_ETA across all alive non-leader factions against raw-Heg
    # `hl2` so a materially faster contender (>= RIVAL_ETA_GAP faster, or incumbent `rvo` still strictly faster than `hl2`)
    # is never dropped when a slower faction nudges ahead in raw Hegemony (Match #57 g=6340: Atreides 65d vs Harkonnen 80d).
    rv_bd, rv_bs, rv_xd, rv_xch, rv_xsh, rv_el, rv_sl = (fb.reg(cx.t('f64')) for _ in range(7))
    rv_hd, rv_fd, rv_fs, rv_od, rv_tmp = (fb.reg(cx.t('f64')) for _ in range(5))
    rv_i = fb.reg(cx.t('i32'))
    rv_x, rv_ff = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    rv_has_heg = fb.reg(cx.t('bool'))
    rv_chf = _global_map(fb, b, cx, CH_FINISH)
    c_rsh, c_rshk, c_cmin = (_ratio(fb, b, v_) for v_ in (RIVAL_CHOAM_SH, RIVAL_CHOAM_KEEP, CHOAM_MIN))
    fb.op('Mov', dst=rv_bd, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rv_bs, src=zero)
    fb.op('Mov', dst=rv_hd, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rv_fd, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rv_fs, src=zero)
    fb.op('Mov', dst=rv_od, src=b.const('f64', ETA_MAX))
    fb.op('Null', dst=rv_ff)
    fb.op('Bool', dst=rv_has_heg, value=False)
    fb.op('JNull', reg=rvf, offset='rv_nh_s')
    fb.op('Bool', dst=rv_has_heg, value=True)
    _map_val(fb, b, cx, bkd, rvf, 'rv_nh_s', dst=rv_bd)
    fb.op('Mov', dst=rv_hd, src=rv_bd)
    fb.label('rv_nh_s')
    fb.op('Mov', dst=rv_i, src=b.const('i32', 0))
    b.loop_head('rv_nh_l')
    fb.op('JSGte', a=rv_i, b=b.field(facs, 'length'), offset='rv_nh_done')
    fb.op('Mov', dst=rv_x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, rv_i), 'ent.Faction'))
    fb.op('Incr', dst=rv_i)
    fb.op('JNull', reg=rv_x, offset='rv_nh_l')
    fb.op('JEq', a=rv_x, b=cur, offset='rv_nh_l')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', rv_x), offset='rv_nh_l')
    fb.op('Mov', dst=rv_xd, src=b.const('f64', ETA_MAX))
    _map_val(fb, b, cx, bkd, rv_x, 'rv_nh_e', dst=rv_xd)
    fb.label('rv_nh_e')
    fb.op('Mov', dst=rv_xch, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rv_xsh, src=zero)
    fb.op('JFalse', cond=ec, offset='rv_nh_c')
    _map_val(fb, b, cx, rv_chf, rv_x, 'rv_nh_cf', dst=rv_xch)
    fb.label('rv_nh_cf')
    _map_val(fb, b, cx, bkc, rv_x, 'rv_nh_c', dst=rv_xsh)
    fb.label('rv_nh_c')
    fb.op('JSGte', a=rv_xch, b=b.const('f64', CH_NONE), offset='rv_nh_m')
    fb.op('JSGte', a=rv_xch, b=rv_xd, offset='rv_nh_m')
    fb.op('Mov', dst=rv_xd, src=rv_xch)
    fb.label('rv_nh_m')
    fb.op('JFalse', cond=rv_has_heg, offset='rv_nh_q')
    fb.op('JNotEq', a=rv_x, b=rvf, offset='rv_nh_ho')
    fb.op('Mov', dst=rv_hd, src=rv_xd)
    fb.label('rv_nh_ho')
    fb.op('JNotEq', a=rv_x, b=rvo, offset='rv_nh_hf')
    fb.op('Mov', dst=rv_od, src=rv_xd)
    fb.label('rv_nh_hf')
    fb.op('JSGte', a=rv_xd, b=b.const('f64', ETA_MAX), offset='rv_nh_l')
    fb.op('JNull', reg=rv_ff, offset='rv_nh_ht')
    fb.op('JSLt', a=rv_xd, b=rv_fd, offset='rv_nh_ht')
    fb.op('JSGt', a=rv_xd, b=rv_fd, offset='rv_nh_l')
    fb.op('JSLte', a=rv_xsh, b=rv_fs, offset='rv_nh_l')
    fb.label('rv_nh_ht')
    fb.op('Mov', dst=rv_ff, src=rv_x)
    fb.op('Mov', dst=rv_fd, src=rv_xd)
    fb.op('Mov', dst=rv_fs, src=rv_xsh)
    fb.op('JAlways', offset='rv_nh_l')
    fb.label('rv_nh_q')
    fb.op('Mov', dst=rv_el, src=b.const('f64', RIVAL_ETA_D))
    fb.op('Mov', dst=rv_sl, src=c_rsh)
    fb.op('JNotEq', a=rv_x, b=rvo, offset='rv_nh_t')
    fb.op('Mov', dst=rv_el, src=b.const('f64', RIVAL_ETA_KEEP))
    fb.op('Mov', dst=rv_sl, src=c_rshk)
    fb.label('rv_nh_t')
    fb.op('JSLte', a=rv_xd, b=rv_el, offset='rv_nh_ok')
    fb.op('JFalse', cond=ec, offset='rv_nh_l')
    fb.op('JSLt', a=rv_xsh, b=rv_sl, offset='rv_nh_l')
    fb.op('JSLt', a=rv_xch, b=b.const('f64', CH_NONE), offset='rv_nh_ok')
    fb.op('JSLt', a=rv_xsh, b=c_cmin, offset='rv_nh_l')
    fb.label('rv_nh_ok')
    fb.op('JNull', reg=rvf, offset='rv_nh_tk')
    fb.op('JSLt', a=rv_xd, b=rv_bd, offset='rv_nh_tk')
    fb.op('JSGt', a=rv_xd, b=rv_bd, offset='rv_nh_l')
    fb.op('JSLte', a=rv_xsh, b=rv_bs, offset='rv_nh_l')
    fb.label('rv_nh_tk')
    fb.op('Mov', dst=rvf, src=rv_x)
    fb.op('Mov', dst=rv_bd, src=rv_xd)
    fb.op('Mov', dst=rv_bs, src=rv_xsh)
    fb.op('JAlways', offset='rv_nh_l')
    fb.label('rv_nh_done')
    fb.op('JFalse', cond=rv_has_heg, offset='rv_d')
    fb.op('JNull', reg=rv_ff, offset='rv_d')
    fb.op('JEq', a=rv_ff, b=rvf, offset='rv_d')
    fb.op('JSGte', a=rv_fd, b=rv_hd, offset='rv_d')
    fb.op('JNotEq', a=rv_ff, b=rvo, offset='rv_nh_sw')
    fb.op('Mov', dst=rvf, src=rv_ff)
    fb.op('JAlways', offset='rv_d')
    fb.label('rv_nh_sw')
    fb.op('Add', dst=rv_tmp, a=rv_fd, b=b.const('f64', RIVAL_ETA_GAP))
    fb.op('JSGt', a=rv_tmp, b=rv_hd, offset='rv_nh_ko')
    fb.op('JNull', reg=rvo, offset='rv_nh_tf')
    fb.op('JEq', a=rvo, b=cur, offset='rv_nh_tf')
    fb.op('JEq', a=rvo, b=rvf, offset='rv_nh_tf')
    fb.op('JSGte', a=rv_od, b=rv_hd, offset='rv_nh_tf')
    fb.op('JSLte', a=rv_tmp, b=rv_od, offset='rv_nh_tf')
    fb.op('Mov', dst=rvf, src=rvo)
    fb.op('JAlways', offset='rv_d')
    fb.label('rv_nh_tf')
    fb.op('Mov', dst=rvf, src=rv_ff)
    fb.op('JAlways', offset='rv_d')
    fb.label('rv_nh_ko')
    fb.op('JNull', reg=rvo, offset='rv_d')
    fb.op('JEq', a=rvo, b=cur, offset='rv_d')
    fb.op('JEq', a=rvo, b=rvf, offset='rv_d')
    fb.op('JSGte', a=rv_od, b=rv_hd, offset='rv_d')
    fb.op('Mov', dst=rvf, src=rvo)
    fb.label('rv_d')
    fb.op('JEq', a=rvf, b=rvo, offset='rv_w')
    fb.op('JNull', reg=rvf, offset='rv_x')
    b.call('haxe.ds.ObjectMap.set', bkrv, sk, fb.dyn(rvf))
    _log_ev(fb, b, cx, helpers, 'bkill', [('f', fb.get(fac, 'kind')), ('act', 'rival'), ('tgt', fb.get(rvf, 'kind'))])
    fb.op('JAlways', offset='rv_w')
    fb.label('rv_x')
    b.call('haxe.ds.ObjectMap.remove', bkrv, sk)
    _log_ev(fb, b, cx, helpers, 'bkill', [('f', fb.get(fac, 'kind')), ('act', 'rival_off'), ('tgt', fb.get(rvo, 'kind'))])
    fb.label('rv_w')
    # the leader that holds the late hegemony top (>= LATE_HEG, within LEAD_HEG x LEAD_KEEP of the top faction: the same band that
    # keeps it) is a hegemony threat by definition: route `heg` even while its heg days are unknown (no finish, no rate yet), else
    # its nearest finish reads choam d 99 and the response is deny (killplan 0a798807 g1560-1700: Atreides 22.4k, 1.9k ahead,
    # `rl choam`). Not while another route's real finish is within ETA_Q days: that one is a threat of its own.
    # Days: the finish estimate (`bkdh`), else ETA_MAX (no rate fallback: caf21e9).
    fb.op('JNull', reg=cur, offset='hv_d')
    fb.op('JFalse', cond=eh, offset='hv_d')
    hc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hc, src=b.call('ent.Faction.getResource', cur, b.const('i32', 7)))
    fb.op('JSLt', a=hc, b=b.const('f64', LATE_HEG * LATE_KEEP), offset='hv_d')
    fb.op('Sub', dst=d, a=hb1, b=hc)
    fb.op('JSGte', a=d, b=b.const('f64', LEAD_HEG * LEAD_KEEP), offset='hv_d')
    rtv = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(cur))
    fb.op('JNull', reg=rtv, offset='hv_go')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(rtv, 'String'), fb.dyn(fb.string('heg'))), b=b.const('i32', 0),
          offset='hv_go')
    fb.op('JAlways', offset='hv_d')
    fb.label('hv_go')
    rdv2 = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(cur))
    fb.op('JNull', reg=rdv2, offset='hv_far')
    fb.op('SafeCast', dst=d, src=rdv2)
    fb.op('JSLte', a=d, b=b.const('f64', ETA_Q), offset='hv_d')
    fb.label('hv_far')
    fb.op('Mov', dst=d, src=b.const('f64', ETA_MAX))
    dhv = b.call('haxe.ds.ObjectMap.get', bkdh, fb.dyn(cur))
    fb.op('JNull', reg=dhv, offset='hv_put')
    fb.op('SafeCast', dst=d, src=dhv)
    fb.op('JAlways', offset='hv_put')
    fb.label('hv_put')
    b.call('haxe.ds.ObjectMap.set', bkd, fb.dyn(cur), fb.dyn(d))
    b.call('haxe.ds.ObjectMap.set', bkrt, fb.dyn(cur), fb.dyn(fb.string('heg')))
    fb.op('Add', dst=q, a=d, b=b.const('f64', 1))
    b.call('haxe.ds.ObjectMap.set', bke, fb.dyn(cur), fb.dyn(q))
    fb.label('hv_d')
    # Domination-only (no timed victory enabled: ROUTES_RAW == 0): keep leader-selection heuristics above separate from
    # actual enabled victory deadlines. Publish ETA_MAX to PLAN_ETA (`bke`) and REAL_ETA (`bkd`), 'none' to ROUTE_NAME
    # (`bkrt`), and remove disabled per-route finishes (`bkdh`, `bkdc`, `bkdg`) so downstream urgency (`urg`, `solo_flr`,
    # `kit_gate`, research, peace, capcontest) is never falsely triggered by a disabled victory.
    fb.op('JNotEq', a=rraw, b=b.const('i32', 0), offset='end')
    fb.op('Mov', dst=d, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rr, src=fb.string('none'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('dom_c')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='end')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='dom_c')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='dom_c')
    xd_ = fb.dyn(x)
    b.call('haxe.ds.ObjectMap.set', bke, xd_, fb.dyn(d))
    b.call('haxe.ds.ObjectMap.set', own_map, xd_, fb.dyn(d))
    b.call('haxe.ds.ObjectMap.set', bkd, xd_, fb.dyn(d))
    b.call('haxe.ds.ObjectMap.set', bkrt, xd_, fb.dyn(rr))
    for m_ in (bkdh, bkdc, bkdg):
        b.call('haxe.ds.ObjectMap.remove', m_, xd_)
    fb.op('JAlways', offset='dom_c')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def build_bkill_propose(cx, helpers):
    """Stage 2, the diplomatic PROPOSALS of a faction whose level is >= 1 (map `bkv`, set by rules/victory.py only). It
    makes no engine call: it writes `PK_BKWAR` (war on the leader, while not at war with it: a truce with a new leader
    breaks that way) and `PK_TRUCE` (to every other alive faction at war with us that isn't the leader and is publicly at war with the leader too
    (never its own plan level: a private decision) or human: a coalition member, partner up means truce; between two AIs both propose and both may
    send, the one with the Influence gets it through) into the pair maps of rules/pairs.py. `aimod_pdec` reads them,
    checks the engine's legality (checkDeclareWar, checkStartTrade, the wake records), re-reads the stance and acts."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _tick(fb, b, cx, t, BK_T, 'end')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    x = fb.reg(cx.t('ent.Faction'))
    wrm = _global_map(fb, b, cx, WAR_RESERVE)
    b.call('haxe.ds.ObjectMap.remove', wrm, fb.dyn(fac))  # rewritten below while the plan still needs the war
    bkv = _global_map(fb, b, cx, bks.PLAN_LEVEL)
    lvv = b.call('haxe.ds.ObjectMap.get', bkv, fb.dyn(fac))
    fb.op('JNull', reg=lvv, offset='end')
    lvl = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=lvl, src=lvv)
    cur = fb.reg(cx.t('ent.Faction'))
    # the faction's own decision's target (victory.py `vtgt`, level >= 1): the consensus leader except while a close kill on the
    # previous target outranks the switch (victory.py VP_CLOSE), when the war and the truces stay with that target
    fb.op('Mov', dst=cur, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac)),
                                     'ent.Faction'))
    # disrupt / intervene: not at war with the leader yet
    fb.op('JSLt', a=lvl, b=b.const('i32', 1), offset='end')
    fb.op('JNull', reg=cur, offset='end')
    fb.op('JEq', a=cur, b=fac, offset='end')
    bktgm = _pair_map(fb, b, cx, 'bktg', fac)
    b.call('haxe.ds.ObjectMap.set', bktgm, fb.dyn(cur), fb.dyn(t))
    atw = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=atw, src=b.call('logic.state.State.areAtWar', st, fac, cur))
    # Leader war (`PK_BKWAR` on `cur` and second racer `vtg2`) takes strict priority over third-party coalition truces:
    # never suppress `PK_BKWAR` on a pending truce quote `tq`, and never inflate `WAR_RESERVE` with `tq` (Match #30: a
    # 150-Inf Harkonnen truce quote suppressed `PK_BKWAR` on 28%->34% CHOAM leader Atreides for 736s and froze councils).
    # `WAR_RESERVE` holds ONLY the live `_war_cost(fac, cur)` when not yet at war with `cur` and `checkDeclareWar`
    # returns Success or MissingResources.
    r2 = _bk_target2(fb, b, cx, fac, 'warb')
    fb.op('JEq', a=r2, b=cur, offset='warb')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, r2), offset='warb')
    # Gate 3-front unreachable / own-Hegemony-sprint treaty-breaking PK_BKWAR on second racer `r2` (Match #53 g=9500, 10520):
    # Count living enemies already at war (`r2_wc`). If `r2_wc >= 2`, never open a 3rd front unless `r2` is actually
    # reachable (`<= R2_WAR_REACH_R`, and beyond `R2_WAR_CLOSE_R` only on an imminent `<= R2_WAR_CRISIS_D` crisis).
    # Also when we are within ~1-2 captures of Hegemony win (`heg >= R2_WAR_OWN_HEG`) and already at war (`r2_wc >= 1`),
    # do not break active peace/treaties (`areAtPeace`) on a distant `r2` (`> R2_WAR_REACH_R`).
    r2_wc = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=r2_wc, src=b.const('i32', 0))
    r2_i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=r2_i, src=b.const('i32', 0))
    b.loop_head('r2_wl')
    fb.op('JSGte', a=r2_i, b=b.field(facs, 'length'), offset='r2_wd')
    r2_f = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, r2_i), 'ent.Faction')
    fb.op('Incr', dst=r2_i)
    fb.op('JNull', reg=r2_f, offset='r2_wl')
    fb.op('JEq', a=r2_f, b=fac, offset='r2_wl')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', r2_f), offset='r2_wl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, r2_f), offset='r2_wl')
    fb.op('Incr', dst=r2_wc)
    fb.op('JAlways', offset='r2_wl')
    fb.label('r2_wd')
    r2_eta = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=r2_eta, src=b.const('f64', ETA_MAX))
    fb.op('JSLt', a=r2_wc, b=b.const('i32', 1), offset='r2_go')
    # Already at war (`r2_wc >= 1`): do not open a new front on second racer `r2` (whether Neutral or at Peace;
    # line 971 already guarantees `!areAtWar(fac, r2)`) while `r2` is actively fighting our primary leader `cur`,
    # unless `r2` is genuinely imminent (`REAL_ETA` or `ROUTE_CHOAM` <= `R2_WAR_CRISIS_D`).
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, r2, cur), offset='r2_p_ok')
    r2_ev0 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(r2))
    fb.op('JNull', reg=r2_ev0, offset='r2_pch')
    fb.op('SafeCast', dst=r2_eta, src=r2_ev0)
    fb.op('JSLte', a=r2_eta, b=b.const('f64', R2_WAR_CRISIS_D), offset='r2_p_ok')
    fb.label('r2_pch')
    r2_ch0 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_CHOAM), fb.dyn(r2))
    fb.op('JNull', reg=r2_ch0, offset='warb')
    fb.op('SafeCast', dst=r2_eta, src=r2_ch0)
    fb.op('JSGt', a=r2_eta, b=b.const('f64', R2_WAR_CRISIS_D), offset='warb')
    fb.label('r2_p_ok')
    fb.op('JSGte', a=r2_wc, b=b.const('i32', 2), offset='r2_chk')
    r2_heg = fb.reg(cx.t('i32'))
    fb.op('And', dst=r2_heg, a=bks.raw_routes(fb, b, cx, st), b=b.const('i32', 1))
    fb.op('JEq', a=r2_heg, b=b.const('i32', 0), offset='r2_go')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', 7)),
          b=b.const('f64', R2_WAR_OWN_HEG), offset='r2_go')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtPeace', st, fac, r2), offset='r2_go')
    fb.label('r2_chk')
    r2_md = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=r2_md, src=b.const('f64', 1 << 30))
    r2_ms = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    r2_ts = b.cast(fb.get(r2, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=r2_ms, offset='r2_dd')
    fb.op('JNull', reg=r2_ts, offset='r2_dd')
    r2_e1, r2_e2 = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    r2_j, r2_k = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    r2_d = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=r2_j, src=b.const('i32', 0))
    b.loop_head('r2_dl1')
    fb.op('JSGte', a=r2_j, b=b.field(r2_ms, 'length'), offset='r2_dd')
    r2_s1 = b.cast(b.call('hl.types.ArrayObj.getDyn', r2_ms, r2_j), 'ent.Structure')
    fb.op('Incr', dst=r2_j)
    fb.op('JNull', reg=r2_s1, offset='r2_dl1')
    fb.op('Mov', dst=r2_e1, src=r2_s1)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', r2_e1), offset='r2_dl1')
    fb.op('Mov', dst=r2_k, src=b.const('i32', 0))
    b.loop_head('r2_dl2')
    fb.op('JSGte', a=r2_k, b=b.field(r2_ts, 'length'), offset='r2_dl1')
    r2_s2 = b.cast(b.call('hl.types.ArrayObj.getDyn', r2_ts, r2_k), 'ent.Structure')
    fb.op('Incr', dst=r2_k)
    fb.op('JNull', reg=r2_s2, offset='r2_dl2')
    fb.op('Mov', dst=r2_e2, src=r2_s2)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', r2_e2), offset='r2_dl2')
    fb.op('Mov', dst=r2_d, src=b.call('ent.Entity.getDistTo', r2_e1, r2_e2))
    fb.op('JSGte', a=r2_d, b=r2_md, offset='r2_dl2')
    fb.op('Mov', dst=r2_md, src=r2_d)
    fb.op('JAlways', offset='r2_dl2')
    fb.label('r2_dd')
    fb.op('JSGt', a=r2_md, b=b.const('f64', R2_WAR_REACH_R), offset='warb')
    fb.op('JSLt', a=r2_wc, b=b.const('i32', 2), offset='r2_go')
    fb.op('JSLte', a=r2_md, b=b.const('f64', R2_WAR_CLOSE_R), offset='r2_go')
    r2_ev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(r2))
    fb.op('JNull', reg=r2_ev, offset='warb')
    r2_eta = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=r2_eta, src=r2_ev)
    fb.op('JSGt', a=r2_eta, b=b.const('f64', R2_WAR_CRISIS_D), offset='warb')
    fb.label('r2_go')
    propose(fb, b, cx, fac, r2, PK_BKWAR, t)
    fb.label('warb')
    wq = fb.reg(cx.t('f64'))
    wq_ok = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=wq, src=b.const('f64', 0))
    fb.op('Bool', dst=wq_ok, value=True)
    fb.op('JTrue', cond=atw, offset='truce')
    fb.op('Mov', dst=wq, src=_war_cost(fb, b, cx, fac, cur, valid=wq_ok))
    rnames = _reasons(cx)
    ck = b.call('logic.state.DiplomacyManager.checkDeclareWar', b.field(st, 'diplomacy'), fac, cur)
    ckn = _uid('ckn')
    fb.op('JNull', reg=ck, offset=ckn)
    cki = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=cki, value=ck)
    nwr = _uid('nwr')
    fb.op('JFalse', cond=wq_ok, offset=ckn)
    fb.op('JSLte', a=wq, b=b.const('f64', 0), offset=ckn)
    fb.op('JEq', a=cki, b=b.const('i32', rnames.index('Success')), offset=nwr)
    fb.op('JNotEq', a=cki, b=b.const('i32', rnames.index('MissingResources')), offset=ckn)
    fb.label(nwr)
    b.call('haxe.ds.ObjectMap.set', wrm, fb.dyn(fac), fb.dyn(wq))
    fb.label(ckn)
    propose(fb, b, cx, fac, cur, PK_BKWAR, t)
    # Coalition truce (user: partner up means truce, broken when the plan turns on them): every other alive faction at
    # war with us that is not `cur` / `V_TGT2` / `bkl` / `bkcand` / a close win contender, is publicly at war with `cur`
    # too (or human, or a non-threat side war at lvl >= 2), has none of our living combat armies inside its territory,
    # and never spends Influence below live `_war_cost(fac, cur)` while at peace with `cur`.
    fb.label('truce')
    # Voluntary proactive pick: no forced coalition truces with third parties (EARLY-PRESSURE Stage 3A).
    bks.plan_voluntary(fb, b, cx, fac, 'bk_rtr')
    fb.op('JAlways', offset='end')
    fb.label('bk_rtr')
    rem_inf, pq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rem_inf, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    fb.op('JTrue', cond=atw, offset='tr_bud')
    fb.op('JFalse', cond=wq_ok, offset='tr_bud')
    fb.op('Sub', dst=rem_inf, a=rem_inf, b=wq)
    fb.label('tr_bud')
    xd, cd_, cclose = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # x's real finish, leader's, leader + close margin
    fb.op('Mov', dst=cd_, src=b.const('f64', ETA_MAX))
    rc2 = fb.reg(cx.t('ent.Faction'))  # our second racer (null: none), no truce partner
    fb.op('Mov', dst=rc2, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT2), fb.dyn(fac)), 'ent.Faction'))
    bkl_f = fb.reg(cx.t('ent.Faction'))  # State consensus leader (null: none), never a truce partner
    fb.op('Mov', dst=bkl_f, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.LEADER), fb.dyn(st)), 'ent.Faction'))
    cdv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(cur))
    fb.op('JNull', reg=cdv, offset='tr_l')
    fb.op('SafeCast', dst=cd_, src=cdv)
    fb.label('tr_l')
    fb.op('Add', dst=cclose, a=cd_, b=b.const('f64', TRUCE_CLOSE_D))
    cont_veto = build_contender_veto(cx)
    rwa_fn = build_real_war_ally(cx)
    bstg_fn = build_border_staged(cx)
    cveto = fb.reg(cx.t('bool'))
    cc_ok = fb.reg(cx.t('bool'))
    tr_b = fb.reg(cx.t('bool'))
    pshm = _pair_map(fb, b, cx, 'psh', fac)
    ti = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ti, src=b.const('i32', 0))
    b.loop_head('tr')
    fb.op('JSGte', a=ti, b=b.field(facs, 'length'), offset='end')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, ti), 'ent.Faction'))
    fb.op('Incr', dst=ti)
    fb.op('JNull', reg=x, offset='tr')
    fb.op('JEq', a=x, b=fac, offset='tr')
    fb.op('JEq', a=x, b=cur, offset='tr')
    fb.op('JEq', a=x, b=bkl_f, offset='tr')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='tr')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset='tr')
    # Crisis-coalition override: when `cur` finishes in <= 15d and `x` is a strictly-behind co-belligerent
    # (`real_war_ally` & `!border_staged`), allow PK_TRUCE even if `x == V_TGT2` or `heg_contender` / within 20d.
    fb.op('Bool', dst=cc_ok, value=False)
    emit_crisis_coalition_ok(fb, b, cx, fac, x, 'tr_ccy', 'tr_ccd', st=st)
    fb.label('tr_ccy')
    fb.op('Call2', dst=tr_b, fun=rwa_fn, arg0=fac, arg1=x)
    fb.op('JFalse', cond=tr_b, offset='tr_ccd')
    fb.op('Call2', dst=tr_b, fun=bstg_fn, arg0=fac, arg1=x)
    fb.op('JTrue', cond=tr_b, offset='tr_ccd')
    fb.op('Bool', dst=cc_ok, value=True)
    fb.label('tr_ccd')
    fb.op('JTrue', cond=cc_ok, offset='tr_cv')
    fb.op('JEq', a=x, b=rc2, offset='tr')  # the second racer is a war target too, never a truce partner
    # never a truce with a hegemony contender of the leader (late, within the leader's own band: bkstate `heg_contender`): the other
    # half of the race gets no free time from our denial (killplan 20261217-231522 g3070: Smugglers and Harkonnen truced Atreides,
    # 23.4k against the new leader's 23.7k, the faction their siege was holding back)
    heg_contender(fb, b, cx, x, cur, 'tr')
    fb.label('tr_cv')
    # Unified contender / recent-target / active-battle veto (`rules/contender.py`, mode=CONT_TRUCE): blocks `bkcand`,
    # `REAL_ETA <= 75d`, `heg >= 18k & > my_heg`, late-game Hegemony leader, `PREV_TGT`/`bktg`/`V_STALL_SKIP <= 600s`,
    # and own armies occupying `x`'s structures or fighting within 250u of `x`'s structures.
    fb.op('Call3', dst=cveto, fun=cont_veto, arg0=fac, arg1=x, arg2=b.const('i32', CONT_TRUCE))
    fb.op('JTrue', cond=cveto, offset='tr')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', pshm, fb.dyn(x)), offset='tr')
    fb.op('JTrue', cond=cc_ok, offset='tr_ok')
    # Also skip PK_TRUCE when `x`'s earliest enabled finish is within TRUCE_CLOSE_D (20d) of the leader's finish (`cd_`).
    xdv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(x))
    fb.op('JNull', reg=xdv, offset='tr_ok')
    fb.op('SafeCast', dst=xd, src=xdv)
    fb.op('JSGte', a=xd, b=b.const('f64', ETA_MAX), offset='tr_ok')  # absent deadline is never a close finish
    fb.op('JSLte', a=xd, b=cclose, offset='tr')
    fb.label('tr_ok')
    fb.op('JFalse', cond=b.call('ent.Faction.get_isAIPlayer', x), offset='tr_go')  # a human decides itself
    # a public fact, never another AI's plan level (`bkv`, its private decision): `x` is publicly at war with the leader
    # we name too (a shared enemy now), the same reading as the stance (rules/pairs.py `aimod_pstance`)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, x, cur), offset='tr_go')
    # Active base-kill campaign (lvl >= 2): end non-threat side wars immediately instead of fighting a two-front war
    # while waiting for `x` (e.g. a vanilla AI) to declare war on `cur`.
    fb.op('JSLt', a=lvl, b=b.const('i32', 2), offset='tr')
    fb.label('tr_go')
    # Never propose a coalition truce to a faction whose Main Base we are actively striking (STRIKE != null with
    # PHASE == 2 or CAMP_BASE[fac] == xbe), physically sieging (>= TRUCE_SIEGE_N combat armies within TRUCE_SIEGE_R),
    # or while ANY of our own living non-harvester armies stands inside `x`'s territory (FoW-safe: reads only our own
    # armies' zone owner; prevents instant self-broken truces and 150-Inf quote spikes like Match #30 g3390).
    xbe = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=xbe)
    xbe_r = bks.camp_base(fb, b, cx, fac, x, 'tr_nr')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', xbe_r), offset='tr_nr')
    fb.op('Mov', dst=xbe, src=xbe_r)
    xsk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(xbe))
    fb.op('JNull', reg=xsk, offset='tr_nr')
    xcb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAMP_BASE), fb.dyn(fac))
    fb.op('JNull', reg=xcb, offset='tr_ph')
    fb.op('JEq', a=b.cast(xcb, 'ent.Entity'), b=xbe, offset='tr')
    fb.label('tr_ph')
    xph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(xbe))
    fb.op('JNull', reg=xph, offset='tr_nr')
    xpi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=xpi, src=xph)
    fb.op('JEq', a=xpi, b=b.const('i32', 2), offset='tr')
    fb.label('tr_nr')
    narr, nlen = _my_armies(fb, b, fac, 'tr_pr')
    ni = fb.reg(cx.t('i32'))
    ncnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ncnt, src=b.const('i32', 0))
    nae = fb.reg(cx.t('ent.Entity'))
    na = _army_loop(fb, b, narr, nlen, ni, 'tr_al', 'tr_pr', transported=False)
    fb.op('JNotNull', reg=b.field(na, 'harvestComponent'), offset='tr_al')
    fb.op('Mov', dst=nae, src=na)
    nz = b.call('ent.Entity.get_zone', na)
    fb.op('JNull', reg=nz, offset='tr_nd')
    fb.op('JEq', a=b.field(nz, 'owner'), b=x, offset='tr')
    fb.label('tr_nd')
    fb.op('JNull', reg=xbe, offset='tr_al')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', nae, xbe), b=b.const('f64', TRUCE_SIEGE_R), offset='tr_al')
    fb.op('Incr', dst=ncnt)
    fb.op('JSGte', a=ncnt, b=b.const('i32', TRUCE_SIEGE_N), offset='tr')
    fb.op('JAlways', offset='tr_al')
    fb.label('tr_pr')
    # When at peace with `cur`, a coalition truce must never spend Influence below live `_war_cost(fac, cur)` (tracked
    # across multiple partners in `rem_inf` so even two truces in one pass cannot drain below `wq`).
    fb.op('JTrue', cond=atw, offset='tr_send')
    fb.op('Mov', dst=pq, src=_pact_quote(fb, b, cx, None, fac, x, False))
    fb.op('JSLte', a=pq, b=b.const('f64', 0), offset='tr_send')  # free pact (0 Inf) never drains war funds
    fb.op('JFalse', cond=wq_ok, offset='tr')  # unreadable war quote on `cur`: do not spend Influence on a truce
    fb.op('JSGt', a=pq, b=rem_inf, offset='tr')
    fb.op('Sub', dst=rem_inf, a=rem_inf, b=pq)
    fb.label('tr_send')
    propose(fb, b, cx, fac, x, PK_TRUCE, t)
    fb.op('JAlways', offset='tr')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


# ---- stage 3, the campaign: rules/bkcamp/ -------------------------------------------
