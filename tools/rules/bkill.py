"""Base-kill plan: the threat picture and the diplomatic proposals. Three emitted functions run in the tick chain in this
order, every BK_T s per faction, and share their state through global maps (rules/bkstate.py):

1. `build_bkill_tick` (`aimod_bkill`) OBSERVES. It decides nothing about the faction. Threat table, the same for every
   AI (public numbers): per alive faction X its win ETA in game days (DAY s each) on each ENABLED route
   (`Game.isVictoryAvailable`; with none enabled, as in the testbed where victories are blocked so a match never ends,
   all three read as on, or no leader would ever form there; mask in map `bken`):
   - hegemony: rules/victory.py `emit_heg_finish` (the cached net production + the next payable spice taxes + the neutral
     captures that land in time; log `vheg`); only when it fails, (H_WIN - h) / rate, rate = hegemony gained per day over a sliding window from RATE_START, 1-2 x RATE_WIN (map `bkh0` / `bkt0` / `bkh1` / `bkt1` / `bkr`; the cached
     net production until a window closes, at least that: spice taxes are steps), map `bkdh`;
   - CHOAM rules/choam.py `chfin` for every faction that has an estimate, map `bkdc`;
   - Governor: rules/council.py `cnfin` (holder countdown, next election or charter hold), map `bkdg`;
   Each faction keeps its real days to the nearest enabled finish (`bkd`, clamped at 0, the deadline) and its route
   (`bkrt`); the padded ETA for ratios `bke` is the minimum of the old leader inputs (CHOAM only from a clear top holder:
   CHOAM_MIN while nobody else is at CHOAM_RIVAL) + 1 day (several factions past the win line, possible in a testbed match
   that never ends, read as a tie, not one leader). The two never mix: ratios use `bke`, deadlines `bkd`. Late gate: anyone
   at >= LATE_HEG hegemony, a governor, a CHOAM threat or a real finish within IMMINENT_D days. Log `bthreat` (f, h, r,
   c%, gov days or -1, eta; d real days, rt route) per X per THREAT_LOG s. The nearest real finish with or without a
   consensus leader (maps `bkn` / `bkns`) is what a close race with no leader shows.
   Leader (shared, keyed by the State: maps `bkl` leader, `bkcand` / `bkct` candidate since; leader detection is the
   coalition's and does not choose a response): with none, the best ETA qualifies when late, <= ETA_Q and <= LEAD_RATIO x
   the next best; a sitting leader stays while late and <= ETA_Q x KEEP_K, unless another's ETA <= SWITCH_RATIO x its own.
   A changed candidate must hold LEAD_CONFIRM s before it becomes the leader (log `bkill` act leader). An IMMINENT finish
   (real days <= IMMINENT_D, the strictly nearest) is examined here: it qualifies without the clear-holder / ratio gate
   and confirms on the next pass. A tie of imminent finishes crowns nobody.
   A clear LATE hegemony lead (the top faction >= LATE_HEG and >= LEAD_HEG ahead of the second, kept down to LEAD_KEEP x) is
   the third qualifier, whatever the ETAs say (GENERAL "Leader containment": ~3-4k ahead). A hegemony finish that
   the estimate cannot find (999: passive rate ~0, a faction that gains in jumps) falls back to the observed rate, as it does on failure.
2. `rules/victory.py` `build_victory_tick` DECIDES: the one owner of the response, target, reason, needs and the level
   (map `bkv`: 0 none, 1 disrupt, 2 intervene, a projection of the response). Rows `bkill` act level and `vplan`.
3. `build_bkill_propose` (`aimod_bkprop`) PROPOSES (stage 2, level >= 1, so disrupt or intervene; a `deny` label alone
   never gets here): war on the leader and a Normal Non-aggression Pact to each coalition member (or human) we are at
   war with, as proposals only; `aimod_pdec` (rules/pairs.py) decides per pair, checks legality, waits out refusals and
   acts (`pdec` rows; the `peace` gate accepts a member's offer: `peace` act accept why coalition). Readers of the level
   (common._bk_target): strat_levers lists the leader's villages in vanilla's siege scans, the target scores drop other
   at-war owners' villages (partner up), the press picks only the leader's villages (also when it is stronger), the
   peace gate refuses the leader's offers and leaves coalition members' to its exact-pact check.
Fails safe: each in a trap."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkstate import BK_T, DAY, ETA_MAX, IMMINENT_D
from rules.pairs import propose, _war_cost, PK_BKWAR, PK_TRUCE
from rules.choam import choam_finish
from rules.council import gov_finish
from rules.victory import emit_heg_finish, VH_PERIOD

H_WIN = 30000      # const Game_Victory_HegemonyScore
LATE_HEG = 20000   # const 9 (near victory): nobody is a threat before someone reaches it (or a governor / CHOAM threat)
RATE_WIN = VH_PERIOD * DAY  # s: the hegemony rate window's rotation (one spice report period, 750 s): its span is 1-2 x this, always a tax cycle
RATE_START = 2500  # hegemony from which the rate window starts (the opening's land grab, 0 -> 14k in 300 s, is no rate)
CHOAM_MIN = 0.38   # user: one faction above ~38% CHOAM ... (the coalition's clear top holder)
CHOAM_RIVAL = 0.30  # ... while nobody else is close
ETA_Q = 80         # days: a leader's ETA at most this
LEAD_RATIO = 0.7   # a new leader's ETA <= this x the next best (crabs: a close race forms no coalition)
SWITCH_RATIO = 0.6  # another faction replaces the sitting leader only at <= this x its ETA
LEAD_CONFIRM = 90  # s a new candidate must hold
LEAD_HEG = 3500    # GENERAL "Leader containment": whoever leads hegemony by ~3-4k is attacked by the others. A late (>= LATE_HEG)
#                    hegemony lead this big over the next faction makes its holder the leader whatever the ETA says (the ETA of a
#                    leader that gains in jumps, villages and taxes, reads far too long: killplan g870-1960, Atreides 4-5k ahead
#                    with no finish estimate, 30k at g3130)
LEAD_KEEP = 0.7    # the sitting leader keeps that role down to this x LEAD_HEG (no drop and re-crown at the edge)
KEEP_K = 1.25      # a sitting leader is kept up to ETA_Q x this (crowned at <= ETA_Q; review: the rate steps every
                   # RATE_WIN, an ETA around ETA_Q dropped and re-crowned the leader, war / truce each time)
THREAT_LOG = 60    # s


def _routes_enabled(fb, b, cx):
    """(heg, choam, gov) bool registers and the i32 bit mask (1 / 2 / 4) of the routes the game enables
    (`Game.isVictoryAvailable(EndReason)`: config.gameplay blockedVictories / victories; no config = all on). None
    enabled reads as all on (testbed: victories blocked, the boosted late / raze scenarios still need a leader)."""
    eh, ec, eg = (fb.reg(cx.t('bool')) for _ in range(3))
    for r_ in (eh, ec, eg):
        fb.op('Bool', dst=r_, value=True)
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
    for r_, nm in ((eh, 'Hegemony'), (ec, 'Economy'), (eg, 'Political')):
        fb.op('GetGlobal', dst=er, **{'global': glob[nm]})
        fb.op('Mov', dst=r_, src=b.call('Game.isVictoryAvailable', gi, er))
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
    return eh, ec, eg, mask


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
    _tick(fb, b, cx, t, BK_T, 'end')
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
    eh, ec, eg, rmask = _routes_enabled(fb, b, cx)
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
    hb1, hb2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Null', dst=hl1)
    fb.op('Mov', dst=hb1, src=b.const('f64', 0))
    fb.op('Mov', dst=hb2, src=b.const('f64', 0))
    fb.op('Null', dst=lead1)
    fb.op('Null', dst=leadi)
    fb.op('Mov', dst=best, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=best2, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=bi1, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=bi2, src=b.const('f64', ETA_MAX))
    bkh0, bkt0, bkr, bke = (_global_map(fb, b, cx, n) for n in ('bkh0', 'bkt0', 'bkr', bks.PLAN_ETA))
    bkh1, bkt1 = (_global_map(fb, b, cx, n) for n in ('bkh1', 'bkt1'))
    bkd, bkrt = (_global_map(fb, b, cx, n) for n in (bks.REAL_ETA, bks.ROUTE_NAME))
    bkdh, bkdc, bkdg = (_global_map(fb, b, cx, n) for n in (bks.ROUTE_HEG, bks.ROUTE_CHOAM, bks.ROUTE_GOV))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('p2')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset='p2d')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='p2')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='p2')  # eliminated / no base
    fb.op('Mov', dst=h, src=b.call('ent.Faction.getResource', x, b.const('i32', 7)))
    fb.op('JSGte', a=hb2, b=h, offset='hh_d')
    fb.op('JSGte', a=hb1, b=h, offset='hh_2')
    fb.op('Mov', dst=hb2, src=hb1)
    fb.op('Mov', dst=hb1, src=h)
    fb.op('Mov', dst=hl1, src=x)
    fb.op('JAlways', offset='hh_d')
    fb.label('hh_2')
    fb.op('Mov', dst=hb2, src=h)
    fb.label('hh_d')
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', 7)))
    # hegemony rate per day (map bkr), at least the cached production. The window starts at RATE_START (the opening's land grab
    # is no rate) and slides in two baselines (old bkh0 / bkt0, mid bkh1 / bkt1, rotated every RATE_WIN): its span is RATE_WIN to
    # twice that, so it always holds a spice tax cycle (VH_PERIOD days); taxes and captures land in jumps a short window misses
    fb.op('Mov', dst=r, src=prod)
    fb.op('JSLt', a=h, b=b.const('f64', RATE_START), offset='rw_old')
    _age(fb, b, cx, bkt0, x, t, 'rw_first', dst=d)
    _age(fb, b, cx, bkt1, x, t, 'rw_nomid', dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', RATE_WIN), offset='rw_rate')
    fb.op('SafeCast', dst=v2, src=b.call('haxe.ds.ObjectMap.get', bkh1, fb.dyn(x)))
    b.call('haxe.ds.ObjectMap.set', bkh0, fb.dyn(x), fb.dyn(v2))
    fb.op('SafeCast', dst=v2, src=b.call('haxe.ds.ObjectMap.get', bkt1, fb.dyn(x)))
    b.call('haxe.ds.ObjectMap.set', bkt0, fb.dyn(x), fb.dyn(v2))
    b.call('haxe.ds.ObjectMap.set', bkh1, fb.dyn(x), fb.dyn(h))
    b.call('haxe.ds.ObjectMap.set', bkt1, fb.dyn(x), fb.dyn(t))
    fb.op('Mov', dst=d, src=q)  # the age of the new old baseline
    fb.op('JAlways', offset='rw_rate')
    fb.label('rw_nomid')
    fb.op('JSLt', a=d, b=b.const('f64', RATE_WIN), offset='rw_old')
    b.call('haxe.ds.ObjectMap.set', bkh1, fb.dyn(x), fb.dyn(h))
    b.call('haxe.ds.ObjectMap.set', bkt1, fb.dyn(x), fb.dyn(t))
    fb.op('JAlways', offset='rw_rate')
    fb.label('rw_first')
    b.call('haxe.ds.ObjectMap.set', bkh0, fb.dyn(x), fb.dyn(h))
    b.call('haxe.ds.ObjectMap.set', bkt0, fb.dyn(x), fb.dyn(t))
    fb.op('JAlways', offset='rw_old')
    fb.label('rw_rate')
    fb.op('JSLt', a=d, b=b.const('f64', RATE_WIN), offset='rw_old')
    fb.op('SafeCast', dst=q, src=b.call('haxe.ds.ObjectMap.get', bkh0, fb.dyn(x)))
    fb.op('Sub', dst=q, a=h, b=q)
    fb.op('SDiv', dst=d, a=d, b=b.const('f64', DAY))
    fb.op('SDiv', dst=q, a=q, b=d)
    b.call('haxe.ds.ObjectMap.set', bkr, fb.dyn(x), fb.dyn(q))
    fb.label('rw_old')
    rv = b.call('haxe.ds.ObjectMap.get', bkr, fb.dyn(x))
    fb.op('JNull', reg=rv, offset='rw_d')
    fb.op('SafeCast', dst=q, src=rv)
    fb.op('JSLte', a=q, b=r, offset='rw_d')
    fb.op('Mov', dst=r, src=q)
    fb.label('rw_d')
    fb.op('Mov', dst=eta, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rd, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rr, src=fb.string('none'))
    for m_ in (bkdh, bkdc, bkdg):  # a route that stops being plausible leaves no stale finish
        b.call('haxe.ds.ObjectMap.remove', m_, fb.dyn(x))
    # hegemony: the real days, then the padded ETA
    fb.op('JFalse', cond=eh, offset='he_d')
    fb.op('JSLt', a=h, b=b.const('f64', LATE_HEG), offset='nlate')
    fb.op('Bool', dst=late, value=True)
    fb.label('nlate')
    # rules/victory.py: passive production + the next payable spice taxes + the captures that land in time (-1: failed)
    fb.op('Mov', dst=q, src=b.const('f64', -1))
    emit_heg_finish(fb, b, cx, helpers, x, st, t, h, prod, q, H_WIN)
    # the estimate fails (-1) or finds no finish in ETA_MAX days (a passive rate near 0 and too few taxes / captures counted: a
    # faction that gains in jumps): the observed rate decides, not 'no finish' (killplan: 999 until g1910 at 21-23k)
    fb.op('JSLt', a=q, b=zero, offset='he_fb')
    fb.op('JSLt', a=q, b=b.const('f64', ETA_MAX), offset='he_q')
    fb.label('he_fb')
    fb.op('JSLte', a=r, b=b.const('f64', 1), offset='he_d')  # fallback: the observed rate
    fb.op('Sub', dst=q, a=b.const('f64', H_WIN), b=h)
    fb.op('SDiv', dst=q, a=q, b=r)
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
    fb.op('JSGte', a=d, b=zero, offset='ce_pos')
    fb.op('Mov', dst=d, src=zero)
    fb.label('ce_pos')
    b.call('haxe.ds.ObjectMap.set', bkdc, fb.dyn(x), fb.dyn(d))
    fb.op('JSGte', a=d, b=rd, offset='ce_r')
    fb.op('Mov', dst=rd, src=d)
    fb.op('Mov', dst=rr, src=fb.string('choam'))
    fb.label('ce_r')
    fb.op('JSLt', a=c, b=_ratio(fb, b, CHOAM_MIN), offset='ce_d')
    fb.op('JSLt', a=c, b=cm1, offset='ce_d')
    fb.op('JSGte', a=cm2, b=_ratio(fb, b, CHOAM_RIVAL), offset='ce_d')
    fb.op('Bool', dst=late, value=True)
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
    fb.op('JSGte', a=q, b=eta, offset='ge_d')
    fb.op('Mov', dst=eta, src=q)
    fb.label('ge_d')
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
    _log_ev(fb, b, cx, helpers, 'bthreat', [('f', fb.get(x, 'kind')), ('h', h), ('r', r), ('c%', c), ('gov', gd),
                                            ('eta', eta), ('d', rd), ('rt', fb.dyn(rr))])
    fb.op('JAlways', offset='p2')
    fb.label('p2d')
    # leader, shared (keyed by the State)
    sk = fb.dyn(st)
    bkl, bkcand, bkct = (_global_map(fb, b, cx, n) for n in ('bkl', 'bkcand', 'bkct'))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.ROUTES_ON), sk, fb.dyn(rmask))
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
    fb.op('Mov', dst=cur, src=b.cast(b.call('haxe.ds.ObjectMap.get', bkl, sk), 'ent.Faction'))
    fb.op('JFalse', cond=late, offset='cand_d')
    fb.op('JNull', reg=cur, offset='c_new')
    ecv = b.call('haxe.ds.ObjectMap.get', bke, fb.dyn(cur))
    fb.op('JNull', reg=ecv, offset='c_new')  # the leader is gone (eliminated)
    ecur = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ecur, src=ecv)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', cur), offset='c_new')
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
    fb.op('JSLt', a=v2, b=b.const('f64', LATE_HEG), offset='s_eta')
    fb.op('Sub', dst=q, a=hb1, b=v2)
    fb.op('JSGte', a=q, b=b.const('f64', LEAD_HEG * LEAD_KEEP), offset='s_eta')
    fb.op('Mov', dst=cand, src=cur)
    fb.op('JAlways', offset='cand_d')
    fb.label('s_eta')
    # a sitting leader on the other routes: kept while <= ETA_Q, unless another faction is clearly ahead
    fb.op('JSGt', a=ecur, b=b.const('f64', int(ETA_Q * KEEP_K)), offset='c_imm')
    fb.op('Mov', dst=cand, src=cur)
    fb.op('JEq', a=lead1, b=cur, offset='cand_d')
    fb.op('Mul', dst=q, a=ecur, b=_ratio(fb, b, SWITCH_RATIO))
    fb.op('JSGt', a=best, b=q, offset='cand_d')
    fb.op('Mov', dst=cand, src=lead1)
    fb.op('JAlways', offset='cand_d')
    fb.label('c_new')
    fb.op('JNull', reg=lead1, offset='c_imm')
    fb.op('JSGt', a=best, b=b.const('f64', ETA_Q), offset='c_imm')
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
    fb.op('JNotEq', a=hl1, b=cur, offset='cr_g')
    fb.op('Mov', dst=q, src=b.const('f64', LEAD_HEG * LEAD_KEEP))
    fb.label('cr_g')
    fb.op('JSLt', a=hb1, b=b.const('f64', LATE_HEG), offset='cand_d')
    fb.op('Sub', dst=d, a=hb1, b=hb2)
    fb.op('JSLt', a=d, b=q, offset='cand_d')
    fb.op('Mov', dst=cand, src=hl1)
    fb.label('cand_d')
    # confirmation: a changed candidate holds LEAD_CONFIRM s before it replaces the leader (an imminent one: the next pass)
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
    fb.op('JNotEq', a=cand, b=leadi, offset='cf_w')
    fb.op('JSGte', a=bi1, b=bi2, offset='cf_w')
    fb.op('JSGt', a=bi1, b=b.const('f64', IMMINENT_D), offset='cf_w')
    fb.op('Mov', dst=wcf, src=zero)
    fb.label('cf_w')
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
    # the leader that holds the late hegemony top (>= LATE_HEG, within LEAD_HEG x LEAD_KEEP of the top faction: the same band that
    # keeps it) is a hegemony threat by definition: route `heg` even while its heg days are unknown (no finish, no rate yet), else
    # its nearest finish reads choam d 99 and the response is deny (killplan 0a798807 g1560-1700: Atreides 22.4k, 1.9k ahead,
    # `rl choam`). Not while another route's real finish is within ETA_Q days: that one is a threat of its own.
    # Days: the finish estimate, else (H_WIN - h) / max(production, observed rate), else ETA_MAX.
    fb.op('JNull', reg=cur, offset='hv_d')
    fb.op('JFalse', cond=eh, offset='hv_d')
    hc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hc, src=b.call('ent.Faction.getResource', cur, b.const('i32', 7)))
    fb.op('JSLt', a=hc, b=b.const('f64', LATE_HEG), offset='hv_d')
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
    fb.op('JNull', reg=dhv, offset='hv_est')
    fb.op('SafeCast', dst=d, src=dhv)
    fb.op('JAlways', offset='hv_put')
    fb.label('hv_est')
    fb.op('Mov', dst=q, src=b.call('ent.Faction.getCachedResNetProd', cur, b.const('i32', 7)))
    rov = b.call('haxe.ds.ObjectMap.get', bkr, fb.dyn(cur))
    fb.op('JNull', reg=rov, offset='hv_np')
    fb.op('SafeCast', dst=v2, src=rov)
    fb.op('JSLte', a=v2, b=q, offset='hv_np')
    fb.op('Mov', dst=q, src=v2)
    fb.label('hv_np')
    fb.op('JSLte', a=q, b=b.const('f64', 1), offset='hv_put')
    fb.op('Sub', dst=d, a=b.const('f64', H_WIN), b=hc)
    fb.op('SDiv', dst=d, a=d, b=q)
    fb.op('JSGte', a=d, b=zero, offset='hv_pos')
    fb.op('Mov', dst=d, src=zero)
    fb.label('hv_pos')
    fb.op('JSLt', a=d, b=b.const('f64', ETA_MAX), offset='hv_put')
    fb.op('Mov', dst=d, src=b.const('f64', ETA_MAX))
    fb.label('hv_put')
    b.call('haxe.ds.ObjectMap.set', bkd, fb.dyn(cur), fb.dyn(d))
    b.call('haxe.ds.ObjectMap.set', bkrt, fb.dyn(cur), fb.dyn(fb.string('heg')))
    fb.op('Add', dst=q, a=d, b=b.const('f64', 1))
    b.call('haxe.ds.ObjectMap.set', bke, fb.dyn(cur), fb.dyn(q))
    fb.label('hv_d')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def build_bkill_propose(cx, helpers):
    """Stage 2, the diplomatic PROPOSALS of a faction whose level is >= 1 (map `bkv`, set by rules/victory.py only). It
    makes no engine call: it writes `PK_BKWAR` (war on the leader, while not at war with it: a truce with a new leader
    breaks that way) and `PK_TRUCE` (to every other alive faction at war with us that isn't the leader and is in the plan
    too (level >= 1) or human: a coalition member, partner up means truce; between two AIs both propose and both may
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
    fb.op('Mov', dst=cur, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(st)),
                                     'ent.Faction'))
    # disrupt / intervene: not at war with the leader yet
    fb.op('JSLt', a=lvl, b=b.const('i32', 1), offset='end')
    fb.op('JNull', reg=cur, offset='end')
    fb.op('JEq', a=cur, b=fac, offset='end')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, cur), offset='truce')
    # the war chest: the engine's quote of this war, kept out of every Influence spender's reach until it is declared
    # (rules/council.py `inf_reserve`; killplan 71cad88c: Harkonnen's 20-49 Influence vs a ~52 quote, 30 of it paid at
    # each council, no war on Atreides for 1240 s of the plan)
    wq = _war_cost(fb, b, cx, fac, cur)
    nwr = _uid('nwr')
    fb.op('JSLte', a=wq, b=b.const('f64', 0), offset=nwr)
    b.call('haxe.ds.ObjectMap.set', wrm, fb.dyn(fac), fb.dyn(wq))
    fb.label(nwr)
    propose(fb, b, cx, fac, cur, PK_BKWAR, t)
    # coalition truce (user: partner up means truce, broken when the plan turns on them: the war proposal above
    # declares war on a new leader): every other alive faction at war with us that isn't the leader and is in the plan
    # too (level >= 1) or human
    fb.label('truce')
    ti = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ti, src=b.const('i32', 0))
    b.loop_head('tr')
    fb.op('JSGte', a=ti, b=b.field(facs, 'length'), offset='end')
    fb.op('Mov', dst=x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, ti), 'ent.Faction'))
    fb.op('Incr', dst=ti)
    fb.op('JNull', reg=x, offset='tr')
    fb.op('JEq', a=x, b=fac, offset='tr')
    fb.op('JEq', a=x, b=cur, offset='tr')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='tr')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset='tr')
    fb.op('JFalse', cond=b.call('ent.Faction.get_isAIPlayer', x), offset='tr_go')  # a human decides itself
    xl = b.call('haxe.ds.ObjectMap.get', bkv, fb.dyn(x))
    fb.op('JNull', reg=xl, offset='tr')
    xli = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=xli, src=xl)
    fb.op('JSLt', a=xli, b=b.const('i32', 1), offset='tr')
    fb.label('tr_go')
    propose(fb, b, cx, fac, x, PK_TRUCE, t)
    fb.op('JAlways', offset='tr')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


# ---- stage 3, the campaign: rules/bkcamp/ -------------------------------------------
