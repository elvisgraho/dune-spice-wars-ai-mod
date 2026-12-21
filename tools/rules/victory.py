"""Victory decision (docs/AI-POLICY.md "Victory planner"; rules/bkill.py observes, this file decides).

`build_victory_tick` runs in the tick chain right after `aimod_bkill` (the observation) and before `aimod_bkprop` (the
diplomatic proposals), every BK_T s per faction. It is the one owner of the faction's victory response, its target, its
reason and the actions it still needs. Nothing else sets a level: the military level every consumer reads (map `bkv`,
armyclaims._bk_target) is the projection of the response, written here and only here:

    intervene -> 2 (assault: the base kill that finishes before the leader's win; rules/bkcamp)
    disrupt   -> 1 (war on the leader, its villages are the targets; a hegemony leader whose win a kill cannot beat, or a
                    CHOAM leader whose finish is limited by Solari (`chlim` money): devastated villages cut its income)
    accelerate, lead, deny, none -> 0

What it reads (rules/bkill.py, shared per State): the consensus leader (map `bkl`), every faction's padded ETA for ratios
(`bke`), its real days to the nearest enabled finish (`bkd`, a deadline: not padded) and that route (`bkrt`: heg / choam /
gov / none), the routes the game enables (`bken`) and the nearest real finish with no consensus leader needed (`bkn`,
`bkns`).

The response, from the leader's ETA `el` and ours `es` (padded days, the ratio) and the leader's real finish `elr`:
- lead        we are the leader and no other faction races us (map `bkrv` empty): our own route. No military level. With a rival (the
              other racer, rules/bkill.py) the leader decides about it like any member about the leader: the response below, target the rival.
- accelerate  es <= el x SELF_RACE x LVL_ENTER to start (a clear lead), kept while es <= el x SELF_RACE (x LVL_HYST until the review):
              we race, we do not join a coalition. The one
              edge: the old bkill race edge (1.25) and the old vplan accelerate edge (x1.1) disagreed, so a leader at 10
              days and us at 12 logged `deny` at level 0 while a fresh base was open; the two are one function now.
- intervene   the base kill ends before the leader's real finish (below), level 2; against a HEGEMONY leader also while the campaign's next
              strike can land before that finish (`press`, `kl` days; a strike takes damage that stays, a whole kill is not asked of one try).
- disrupt     the kill cannot finish in time and the leader wins by hegemony: cut its economy (pillage / liberate its
              villages: a village is the map size's ControlledRegions amount (800 Small / 600 Medium / 430 Large, read by the engine's own HegemonyData.getValue), a special +1000, GENERAL sources), level 1.
- deny        the same for a governor leader (the counter is the council ballot: rules/council.py "Council steering" votes
              it from this response, and a CHOAM leader's CHOAMDilution too) and for a CHOAM leader whose finish is not
              limited by money (pool / cd: buying cannot dilute it, no rule counters it). Level 0, no war. The row's `gap` is
              `-` while council.py holds a deny objective (map `cnobj`), `vote` when it does not, the CHOAM limit otherwise,
              so a missing counter is visible instead of looking handled.
- none        no leader.
The days a kill needs depend on the campaign's state (`need`, row field `kd`; lr = the leader's main base life ratio):
The kill days `raw` = the damage days left + assembly: damage days = (lr + VP_EXTRA per further active main base of the leader,
a Corrino has up to 2) x VP_FULL_D (a whole base at the measured campaign pace, constants below); assembly VP_ASM_D unless the
campaign already runs. One wave is not a pace: while the campaign has taken less than VP_OBS_MIN of the base's life, the prior stays and
only the idle days since the first damage (less what the damage is worth at the prior pace) are added, so a re-muster that does not
come still rejects but one wave's 7% is not extrapolated. Once VP_OBS_MIN is taken off, the observed pace replaces the prior (slower
or faster): the life ratio taken off (`VK_LS` - now) over the days since the first damage (`VK_T1`), so every re-muster and walk
between waves counts and the days since the last wave grow while a re-muster idles; the muster before the first wave is not in it
and the days right after the first wave are about 0, but they grow with the idle re-muster, so a second wave that does not come in time
is evidence and rejects (several waves are normal; a fast cycle keeps going). The anchor outlives a switch to `disrupt` on the same
leader and its clock stands still while the faction is not on `intervene` (the rejected days are kept, so only a change of the leader's
real finish or of the base's life relaunches it, over the VP_SAFE margin).
- fresh   no campaign runs and the base is whole (lr > VP_DAMAGED): raw x VP_SAFE.
- finish  the base is damaged (lr <= VP_DAMAGED): the same formula (the remaining hp only through lr), label only.
- run     our response already is intervene on this leader: (raw without assembly) x VP_KEEP, below the start edge, so
          deadline jitter does not downgrade and relaunch it.
          Until a strike is committed (no damage taken) the pre-strike days are the campaign's own: Phase-0 attrition or Phase-3 regroup
          keeps full prior VP_ASM_D; Phase-1 muster counts elapsed time from actual Phase-1 entry (`PHASE_T`) floored by remaining muster
          progress + remaining travel (`VP_ASM_MIN_D..VP_ASM_D`); Phase-2 go (`arr`) uses fresh `GO_DUE - t` clamped >= 0, else remaining walk.
- floor   a running intervene dropped on its days (`rej kill`) leaves its `raw` as `VK_FLOOR`: the fresh estimate of the same leader is no shorter, so a
          prior assembly cannot relaunch what the stack's real walk just priced out (the 10 s level flip of killplan 091121).
- press   (hegemony leader, the whole kill does not fit) `lnd` = the days until the campaign's next strike can land: a fresh start VP_ASM_D (no
          less than VK_FLOORL, the rejected plan's), a muster / walk its pre-strike days (`asm` / `arr`), after a strike the go's due or the
          re-arm VP_REARM_D; times the same factor as the kill (SAFE fresh, KEEP running). It fits while that is within `elr`.
- 1v1     only 1 living rival faction remains (with a live active Main Base) and it is the target (`cur != fac`): killing its Main Base is an
          instant Supremacy victory, so `intervene` (level 2) never rejects into `disrupt`/`deny` or diverts Phase-1 muster via `PRESS_CUT`.
It compares against `elr`, the real days (the +1 day of `bke` is for ratios only). `raw` is stored per faction (`VK_RAW`) for
rules/research.py's deadline.

Persistence (rules/bkstate.py V_*): per faction the incumbent response (`vobj`) with its target (`vtgt`), the fallback it
would take when this one lapses (`vfb`), the next review time (`vrev`) and what it still needs (`vneed`). A response
change, a new target or a due review re-arms the review (VR_REVIEW s, VR_REVIEW_NEAR s while the leader's finish is
imminent); the accelerate hysteresis holds until it. A different leader starts a fresh decision. No base identity is
stored: the campaign target is the leader's main base through `bkl`.

Rows: `bkill` act level (f, lvl, tgt, why = the response, eta_l, eta_s, need, fb) when the response changes, and `vplan`
(f, lead, plan, rl, rs, el, es, kd, hp%, mode, rej, why, lvl; elr real finish, en route mask, need, gap, fb, imm 1 when
the leader's finish is within IMMINENT_D, rev next review, soon / sd the nearest finish with or without a leader, sr / lim
its route and the limit rules/choam.py or rules/council.py publish for it; kr the raw kill days) every
VPLAN_LOG s. `plan` and `why` are both the response. The campaign pace is read from the 20 archived campaigns that hit a base (comment at
VP_BASE_HP): a whole base is about 96 days from the first damage, so a fresh whole kill needs a finish past (96 + 11) x 1.25 days and a
hegemony leader's nearer finish is answered by the pressure test (the next strike lands in time), not by dropping the base. Fails safe: in the trap."""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules import bkstate as bks
from rules.bkstate import BK_T, DAY, ETA_MAX, IMMINENT_D
from rules.cfire import CF_TRAIT
from rules.thresholds import CONTEST_SPD, KILL_DAYS_DIV, VP_LIVE_MIN, VP_REARM_S, VP_YIELD_MIN
from rules.vproact import (  # noqa: F401  re-exported for callers & unit tests
    PROACTIVE_KEEP, PROACTIVE_MIN_STRUCTS, PROACTIVE_STALL_HP, PROACTIVE_STALL_T, PROACTIVE_START,
    _emit_vdec_diag, _own_combat_count, _proactive_target,
)

VPLAN_LOG = 60    # s between `vplan` rows per faction
SELF_RACE = 1.0   # our own ETA at most this x the leader's: we race, we don't join. 1.0: a faction that finishes AFTER the leader
#                   loses the race unless the leader is stopped, so it joins (killplan 0a798807: Harkonnen, 5.8k behind, read
#                   es 108 against the leader's 103 at g1560, took `accelerate`, sent the leader a peace offer that Atreides
#                   confirmed at g1638, and raced again at g1960-2160; every accelerate row of its had es > el)
LVL_HYST = 1.3    # the race edge holds while accelerate is the incumbent: up to SELF_RACE x this
LVL_ENTER = 0.8   # a faction that is NOT racing starts only with a clear lead: es <= el x SELF_RACE x this. A guess: the finish
#                   forecast reads a climb of jumps with a spread far over 20%, and a near-equal pair is a coin toss that the
#                   coalition should not bet a member on (killplan 20261218-000633: Fremen es 135 vs el 138 at g1730, 81 vs 83 at
#                   g2680 took `accelerate`, level 0, out of the base window of both; the leader's finish then halved after a capture
#                   and it went back to `intervene`). Narrows the entry of 5ce9cc5 (accelerate only when no later than the leader);
#                   its hold edge (SELF_RACE, LVL_HYST) is unchanged
# The days a base kill takes (docs/AI-POLICY.md "Victory planner"): VP_ASM_D (assembly + travel) + the base's life / the pace a campaign
# really takes it off. Evidence (work/logs, `bcp` rows `life` of the campaign base, every archived match with a base hit, 20 campaigns;
# the first damage to the last, `tools` one-off script, recorded in progress.md): 733 % of a base taken over 704 game days = 1.04 % a
# day, 96 days a whole base, failed campaigns and the four kills (211827 26 d, 030945 31 d, 221611 96 % in 52 d, 173548 71 % in 28 d)
# together. Damage is permanent (no regen outside the Landsraad window, REVERSING "Base death"): strikes add up. A joint strike takes
# 100-330 hp/s while it hits (211827 ring 590 k: 40000 -> 13778 in 325 s; 030945 three members: 34840 -> 0 in 175 s), the pace is the
# cycles between strikes (the re-muster, VP_REARM_S), not the hit. The old prior, 23 hp/s x 11 % duty = 527 days (f268f14), was read
# from three matches in which no base fell and replaced the flat 35 days that the kills match (26-31 days); it priced every fresh kill
# past any hegemony finish of a normal match (elr 54 against 672)
VP_BASE_HP = 40000   # a main base's hp (REVERSING "Base death"); a Corrino base has 30000: VP_EXTRA of one
VP_EXTRA = 0.75      # an additional active main base of the leader (Corrino has up to 2): its hp as a share of VP_BASE_HP
VP_PACE = 0.0104     # life ratio of a base a campaign takes off per game day, counted from its first damage (the 20 campaigns above)
VP_ASM_D = 11 / KILL_DAYS_DIV  # days from the decision to the first strike: median of 11 / 6 / 10 / 40 / 41 (the five first strikes of the 3 matches); the test lever divides it too (else a fresh kd stays >= 11 x VP_SAFE)
VP_ASM_MIN_D = 2 / KILL_DAYS_DIV  # days: minimum remaining travel / approach floor while still assembling in Phase 1 (never collapses to 0 against an undamaged base)
VP_DUE_STALE_S = 120  # s: matches BC_KS_GATHER_MAX; a Phase-2 GO_DUE older than this with no strike / damage falls back to remaining walk
VP_FULL_D = 1 / VP_PACE / KILL_DAYS_DIV  # days of one whole base (96; a scenario's test lever divides it)
VP_REARM_D = VP_REARM_S / DAY  # days from the end of a strike to the next one's first damage (the campaign's own timetable: 19)
VP_CLOSE = 0.55      # a leader's base at or below this life ratio is a kill close to done: it outranks switching to a new consensus leader
                     # while the remaining kill (prior pace x VP_KEEP) still ends before that leader's real finish (finishes a half-dead
                     # main base like 48%-HP Carthag instead of abandoning it for a free truce); docs/AI-POLICY.md "Campaign target" (kill close)
VP_STRIKE_HOLD_D = 45.0         # days: minimum real finish `elr` of a new consensus leader to keep a Phase-2 pre-strike (`go`/`arr`)
                                # base assault on the incumbent target instead of aborting mid-approach
VP_ACTIVE_STRIKE_HOLD_D = 20.0  # days: real finish `elr` must strictly exceed this to hold an active committed `STRIKE`
                                # (`CAMP_BASE[fac]` alive, owned by incumbent, `PHASE == 2`, `STRIKE != null`) mid-siege (<= 20d = emergency)
VK_RAW = 'vkdy'      # faction -> the kill days it needs now, without the safety / keep factors (rules/research.py reads it)
VK_T0 = 'vkt0'       # faction -> game time its intervene started on this leader (the observed progress is measured from here)
VK_L0 = 'vkl0'       # faction -> the leader's main base life ratio at that time
VK_T1 = 'vkt1'       # faction -> game time its intervene first saw the base lower than at VK_L0 (the observed pace counts from here)
VK_TP = 'vktp'       # faction -> time of its last pass here (VK_T1 moves forward by the gap while the response is not intervene)
VK_LS = 'vkls'       # faction -> the base's life ratio before that damage (VK_L0 then); both outlive a switch to disrupt on the same leader
VK_FLOOR = 'vkfl'    # faction -> the kill days (`raw`) its running intervene was REJECTED on (a plan dropped for time): the fresh estimate of the same
#                      leader is no shorter until the plan runs again. Without it the fresh prior (assembly VP_ASM_D) read the kill as fitting the pass
#                      after a rejection that had priced the stack's real walk (`arr`): killplan 20261218-091121 Harkonnen, `bkill` level 1 <-> 2 every
#                      10 s (g3250-3360: fresh kd 3 fits, the go on its walk reads kd 10 against elr 6, reject, disrupt, fresh kd 3 again), the campaign
#                      paused and fell back to phase 1 each time. Cleared when the response is intervene again or the incumbent is none (another leader)
VK_FLOORL = 'vkfll'  # faction -> the days to the next strike (`lnd`) its running intervene was REJECTED on (the pressure test's floor, as VK_FLOOR is the kill's)
VK_EJ = 'vkej'       # faction -> the leader's real finish (days) its last rejected kill read; with VK_ET (the time) and VK_EH (the leader's hegemony then) it bounds
#                      the next fresh reading: the finish only comes nearer unless the leader lost hegemony (the block before "intervene"). Kept while the kill stays
#                      rejected, cleared with VK_FLOOR
VK_ET = 'vket'
VK_EH = 'vkeh'
VK_SC = 'vksc'       # faction -> commit time of the latest strike on the campaign base it saw (map `bcsk`)
VK_SH = 'vksh'       # faction -> the base's life ratio at that commit
VK_SL = 'vksl'       # faction -> the lowest life ratio seen since it (SH - SL: what that strike took)
VK_SE = 'vkse'       # faction -> the last time that strike was still taking the base's life (its end once the phase leaves 2)
VP_SAFE = 1.25   # a kill that starts must end before the leader's win with this margin
VP_OBS_MIN = 0.25  # life ratio the campaign must have taken off before the observed pace replaces the prior: under it the damage is one wave or
#                    two, a wave's damage per cycle that no clock can tell from a pace. A guess; the waves of killplan 040226 took 10-15% each
VP_KEEP = 0.8    # a running campaign continues while the remaining kill x this still fits (hysteresis below VP_SAFE)
VP_DAMAGED = 0.7  # leader main base life ratio at or below this: a finish of a damaged base, not a fresh campaign
VR_REVIEW = 120   # s: the next review of a response
VR_REVIEW_NEAR = 30  # s: ... while the leader's finish is imminent
RESPONSES = ('none', 'lead', 'accelerate', 'intervene', 'disrupt', 'deny')
LEVEL = {'intervene': 2, 'disrupt': 1}  # the one projection to the military level; every other response is 0


def _ne(fb, b, s, lit, skip):
    """Jump to `skip` unless String register `s` equals the literal `lit`."""
    fb.op('JNotEq', a=b.call('String.__compare', s, fb.dyn(fb.string(lit))), b=b.const('i32', 0), offset=skip)


def _when(fb, b, s, lit, sets):
    """If String register `s` equals `lit`: set each (String register, literal) of `sets`."""
    skip = _uid('vwh')
    _ne(fb, b, s, lit, skip)
    for r_, text in sets:
        fb.op('Mov', dst=r_, src=fb.string(text))
    fb.label(skip)


def _map_str(fb, b, m, key, dst, missing):
    """dst (String register) = map `m`[key]; jump to `missing` when absent."""
    v = b.call('haxe.ds.ObjectMap.get', m, fb.dyn(key))
    fb.op('JNull', reg=v, offset=missing)
    fb.op('Mov', dst=dst, src=b.cast(v, 'String'))


def _emit_travel_d(fb, b, cx, fac, cbe, dst):
    """dst (f64) = remaining walk days from staging (or own main base) to `cbe`, clamped to [VP_ASM_MIN_D, VP_ASM_D]."""
    u = _uid('vtr')
    fb.op('Mov', dst=dst, src=_ratio(fb, b, VP_ASM_MIN_D))
    fb.op('JNull', reg=cbe, offset=u + 'd')
    fb.op('JNull', reg=fac, offset=u + 'd')
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=se)
    stv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STAGING), fb.dyn(fac))
    fb.op('JNull', reg=stv, offset=u + 'mb')
    fb.op('Mov', dst=se, src=b.cast(stv, 'ent.Entity'))
    fb.op('JAlways', offset=u + 'go')
    fb.label(u + 'mb')
    mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb, offset=u + 'd')
    fb.op('Mov', dst=se, src=mb)
    fb.label(u + 'go')
    fb.op('JNull', reg=se, offset=u + 'd')
    dd_ = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dd_, src=b.call('ent.Entity.getDistTo', se, cbe))
    fb.op('JSLte', a=dd_, b=b.const('f64', 0), offset=u + 'd')
    fb.op('SDiv', dst=dd_, a=dd_, b=b.const('f64', float(CONTEST_SPD * DAY * KILL_DAYS_DIV)))
    fb.op('JSLt', a=dd_, b=_ratio(fb, b, VP_ASM_MIN_D), offset=u + 'd')
    fb.op('Mov', dst=dst, src=dd_)
    fb.op('JSLte', a=dst, b=_ratio(fb, b, VP_ASM_D), offset=u + 'd')
    fb.op('Mov', dst=dst, src=_ratio(fb, b, VP_ASM_D))
    fb.label(u + 'd')


def build_victory_tick(cx, helpers):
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
    sk = fb.dyn(st)
    bke, bkd, bkrt, bkl, bkv = (_global_map(fb, b, cx, n) for n in (bks.PLAN_ETA, bks.REAL_ETA, bks.ROUTE_NAME, 'bkl',
                                                                     bks.PLAN_LEVEL))
    vobj, vtgt, vfb, vrev, vneed = (_global_map(fb, b, cx, n) for n in (bks.V_RESP, bks.V_TGT, bks.V_FALL, bks.V_REV,
                                                                         bks.V_NEED))
    vdid = _global_map(fb, b, cx, bks.V_DID)
    t1m, lsm, tpm = (_global_map(fb, b, cx, n) for n in (VK_T1, VK_LS, VK_TP))
    # the observed-pace clock (VK_T1) stands still while this faction is not on `intervene`: the stored response of the previous pass
    # is not intervene -> the gap since that pass (VK_TP) moves the anchor forward. A rejected kill keeps the days it was rejected on
    # until the picture changes (the leader's real finish, or the base's life), so it cannot relaunch from a growing idle time
    ov0 = b.call('haxe.ds.ObjectMap.get', vobj, fb.dyn(fac))
    fb.op('JNull', reg=ov0, offset='v_tsd')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(ov0, 'String'), fb.dyn(fb.string('intervene'))), b=b.const('i32', 0),
          offset='v_adv')
    # an intervene at PEACE with its target (a truce the leader forced, Diplomatic Congresses `Faction_ForceTruce`: no strike is
    # possible, docs/REVERSING.md) is idle by no fault of the campaign: its clock stands still too, else the peace's days count as
    # a pace collapse (killplan 052625: kd 8 -> 17 -> 29 at a base that stayed at 73%, elr 14: `rej kill`, disrupt, no wave 2)
    ptg = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=ptg, src=b.cast(b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac)), 'ent.Faction'))
    fb.op('JNull', reg=ptg, offset='v_tsd')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, ptg), offset='v_tsd')
    fb.label('v_adv')
    t1v, tpv = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, t1m, fac, 'v_tsd', dst=t1v)
    _map_val(fb, b, cx, tpm, fac, 'v_tsd', dst=tpv)
    fb.op('Sub', dst=tpv, a=t, b=tpv)
    fb.op('Add', dst=t1v, a=t1v, b=tpv)
    b.call('haxe.ds.ObjectMap.set', t1m, fb.dyn(fac), fb.dyn(t1v))
    fb.label('v_tsd')
    # ---- the numbers (padded ETAs for the ratio, the leader's real finish for the deadline)
    cur = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=cur, src=b.cast(b.call('haxe.ds.ObjectMap.get', bkl, sk), 'ent.Faction'))
    # the leader of a RACE (rules/bkill.py map `bkrv`: the other racer, late and within LEAD_HEG of it) decides about that rival the way
    # every other faction decides about the leader (accelerate when clearly ahead, else the kill / disrupt): the racers act against each
    # other, a leader that only builds leaves the other racer's finish alone. No rival: it is `lead`, as before
    fb.op('JNotEq', a=cur, b=fac, offset='v_nrv')
    rvv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.RIVAL), sk)
    fb.op('JNull', reg=rvv, offset='v_nrv')
    fb.op('Mov', dst=cur, src=b.cast(rvv, 'ent.Faction'))
    fb.label('v_nrv')
    # Domination-only mode: `ROUTES_RAW` (`bkenr`, written by rules/bkill.py before its all-on fallback) is explicitly 0
    # (absent in standalone victory unit tests -> dom_only = False).
    dom_only = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=dom_only, value=False)
    rrawv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), sk)
    fb.op('JNull', reg=rrawv, offset='v_ndom')
    rrawi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=rrawi, src=rrawv)
    fb.op('JNotEq', a=rrawi, b=b.const('i32', 0), offset='v_ndom')
    fb.op('Bool', dst=dom_only, value=True)
    fb.label('v_ndom')
    el, es, elr, lr, need, q = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Mov', dst=el, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=es, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=elr, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=lr, src=_ratio(fb, b, 1))
    fb.op('Mov', dst=need, src=_ratio(fb, b, (VP_FULL_D + VP_ASM_D) * VP_SAFE))
    raw, dd, xs, ob = (fb.reg(cx.t('f64')) for _ in range(4))  # the kill days (raw: before the factors), their damage part, scratch
    fb.op('Mov', dst=raw, src=b.const('f64', 0))
    lnd = fb.reg(cx.t('f64'))  # days until the campaign's next strike can land (the pressure test below; 0: not read)
    fb.op('Mov', dst=lnd, src=b.const('f64', 0))
    dtr = fb.reg(cx.t('f64'))  # days since the first damage when the observed pace is in use, else 0 (the kill's idle slack below)
    fb.op('Mov', dst=dtr, src=b.const('f64', 0))
    resp, rl, rs, rj, mode, nd, fbk, gap, cl = (fb.reg(cx.t('String')) for _ in range(9))
    for r_, s_ in ((resp, 'none'), (rl, 'none'), (rs, 'none'), (rj, '-'), (mode, '-'), (nd, '-'), (fbk, '-'), (gap, '-'),
                   (cl, '-')):
        fb.op('Mov', dst=r_, src=fb.string(s_))
    imm = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=imm, src=b.const('i32', 0))
    rcr = fb.reg(cx.t('f64'))  # logged `rch`: the campaign's posted reach (-1: not read)
    fb.op('Mov', dst=rcr, src=b.const('f64', -1))
    proact = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=proact, value=False)
    br = fb.reg(cx.t('String'))
    fb.op('Mov', dst=br, src=fb.string('-'))
    lcnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=lcnt, src=b.const('i32', -1))
    cad = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cad, src=b.const('f64', -1))
    cbd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cbd, src=b.const('f64', -1))
    fb.op('JTrue', cond=dom_only, offset='v_pro_dom')
    fb.op('JNull', reg=cur, offset='v_pro_try')
    ev = b.call('haxe.ds.ObjectMap.get', bke, fb.dyn(cur))
    fb.op('JNull', reg=ev, offset='v_noldr')  # the leader is gone
    fb.op('SafeCast', dst=el, src=ev)
    esv = b.call('haxe.ds.ObjectMap.get', bke, fb.dyn(fac))
    fb.op('JNull', reg=esv, offset='v_es')
    fb.op('SafeCast', dst=es, src=esv)
    fb.label('v_es')
    rdv = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(cur))
    fb.op('JNull', reg=rdv, offset='v_rd')
    fb.op('SafeCast', dst=elr, src=rdv)
    fb.op('JSGte', a=elr, b=b.const('f64', 0), offset='v_rd')
    fb.op('Mov', dst=elr, src=b.const('f64', 0))
    fb.label('v_rd')
    _map_str(fb, b, bkrt, cur, rl, 'v_rl')
    fb.label('v_rl')
    _map_str(fb, b, bkrt, fac, rs, 'v_rs')
    fb.label('v_rs')
    fb.op('JSGt', a=elr, b=b.const('f64', IMMINENT_D), offset='v_nim')
    fb.op('Mov', dst=imm, src=b.const('i32', 1))
    fb.label('v_nim')
    fb.op('JAlways', offset='v_lead')
    fb.label('v_noldr')
    fb.label('v_pro_dom')
    fb.op('Null', dst=cur)
    fb.label('v_pro_try')
    # Proactive 1-by-1 base kill (Domination-only, no consensus leader yet, or we are leading with no rival):
    # if we lack readiness, jump to `v_set` preserving `cur`/`resp` (`none` or `lead`); else commit `cur = pt`, `proact = True`.
    pt = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=pt)
    _proactive_target(fb, b, cx, helpers, fac, st, vtgt, vdid, t, pt, 'v_set', vp_close=VP_CLOSE,
                      out_br=br, out_cnt=lcnt, out_ad=cad, out_bd=cbd)
    fb.op('Mov', dst=cur, src=pt)
    fb.op('Mov', dst=el, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=elr, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=rl, src=fb.string('none'))
    fb.op('Mov', dst=imm, src=b.const('i32', 0))
    fb.op('Bool', dst=proact, value=True)
    fb.op('JAlways', offset='v_inc')
    fb.label('v_lead')
    fb.op('Mov', dst=resp, src=fb.string('lead'))
    fb.op('JEq', a=cur, b=fac, offset='v_pro_try')
    fb.op('Mov', dst=br, src=fb.string('urg'))
    fb.label('v_inc')
    # ---- the incumbent: its response, held until its review, only against the same leader
    inc = fb.reg(cx.t('String'))
    fb.op('Mov', dst=inc, src=fb.string('none'))
    ivv = b.call('haxe.ds.ObjectMap.get', vobj, fb.dyn(fac))
    fb.op('JNull', reg=ivv, offset='v_ind')
    itv = b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac))
    fb.op('JNull', reg=itv, offset='v_ind')
    fb.op('JNotEq', a=b.cast(itv, 'ent.Faction'), b=cur, offset='v_ind')
    fb.op('Mov', dst=inc, src=b.cast(ivv, 'String'))
    fb.label('v_ind')
    _ne(fb, b, inc, 'none', 'v_nfl')  # no incumbent on this leader: a rejection of another leader's plan is not this one's
    for m_ in (VK_FLOOR, VK_FLOORL, VK_EJ, VK_ET, VK_EH):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, m_), fb.dyn(fac))
    fb.label('v_nfl')
    held = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=held, value=False)
    rvv = b.call('haxe.ds.ObjectMap.get', vrev, fb.dyn(fac))
    fb.op('JNull', reg=rvv, offset='v_hd')
    fb.op('SafeCast', dst=q, src=rvv)
    fb.op('JSGte', a=t, b=q, offset='v_hd')
    fb.op('Bool', dst=held, value=True)
    fb.label('v_hd')
    fb.op('JTrue', cond=proact, offset='v_nrace')
    # ---- accelerate: the one race edge, widened while it is the incumbent
    rq = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rq, src=_ratio(fb, b, SELF_RACE * LVL_ENTER))  # not the incumbent: a clear lead starts the race
    _ne(fb, b, inc, 'accelerate', 'v_rq')
    fb.op('Mov', dst=rq, src=_ratio(fb, b, SELF_RACE))  # the incumbent keeps it down to an equal finish
    fb.op('JFalse', cond=held, offset='v_rq')
    fb.op('Mov', dst=rq, src=_ratio(fb, b, SELF_RACE * LVL_HYST))
    fb.label('v_rq')
    fb.op('Mul', dst=q, a=el, b=rq)
    # our own finish unknown (ETA_MAX: no estimate): there is no race to run, whatever the leader's days read (an unknown
    # leader finish too made es <= 1.25 x el and the whole coalition 'accelerate' instead of containing a clear leader)
    fb.op('JSGte', a=es, b=b.const('f64', ETA_MAX), offset='v_nrace')
    fb.op('JSGt', a=es, b=q, offset='v_nrace')
    fb.op('Mov', dst=resp, src=fb.string('accelerate'))
    fb.op('Mov', dst=br, src=fb.string('race'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_nrace')
    # ---- kill close outranks switching (docs/AI-POLICY.md "Campaign target"): our incumbent intervene is on another faction than the
    # leader the consensus names now, its base is at or below VP_CLOSE life, we are still at war with it and the rest of the kill (prior
    # pace x VP_KEEP) ends before the leader's real finish: finish it. `cur` becomes that target for the kill test below; el / elr / rl stay
    # the consensus leader's (the deadline the kill must beat). Rejected there: `cur` goes back to the leader (restored at v_rej)
    ldr = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=ldr, src=cur)
    clo = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=clo, value=False)
    ph2h = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ph2h, value=False)
    ovr = b.call('haxe.ds.ObjectMap.get', vobj, fb.dyn(fac))
    fb.op('JNull', reg=ovr, offset='v_nc')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(ovr, 'String'), fb.dyn(fb.string('intervene'))), b=b.const('i32', 0),
          offset='v_nc')
    otg2 = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=otg2, src=b.cast(b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac)), 'ent.Faction'))
    fb.op('JNull', reg=otg2, offset='v_nc')
    fb.op('JEq', a=otg2, b=cur, offset='v_nc')
    fb.op('JEq', a=otg2, b=fac, offset='v_nc')
    obe2 = bks.camp_base(fb, b, cx, fac, otg2, 'v_nc')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, otg2), offset='v_nc')
    fb.op('Mov', dst=q, src=b.call('ent.Entity.get_lifeRatio', obe2))
    fb.op('JSGt', a=q, b=_ratio(fb, b, VP_CLOSE), offset='v_ph2')
    fb.op('Mul', dst=q, a=q, b=_ratio(fb, b, VP_FULL_D * VP_KEEP))
    fb.op('JSLte', a=q, b=elr, offset='v_keep')
    fb.label('v_ph2')
    # active Phase-2 assault (strictly PHASE == 2, never Phase 3 regroup):
    # - pre-strike approach (`go`/`arr`, STRIKE null): hold while new consensus leader has >= VP_STRIKE_HOLD_D days left
    # - committed active `STRIKE` (`CAMP_BASE[fac]` alive, owned by `otg2`, `PHASE == 2`, `STRIKE != null`): hold while
    #   new consensus leader still has > VP_ACTIVE_STRIKE_HOLD_D days left (<= 20d = true emergency)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', obe2), offset='v_nc')
    ob2_own = b.call('ent.Entity.get_owner', obe2)
    fb.op('JNull', reg=ob2_own, offset='v_ph2_o')
    fb.op('JNotEq', a=ob2_own, b=otg2, offset='v_nc')
    fb.label('v_ph2_o')
    ph2v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(obe2))
    fb.op('JNull', reg=ph2v, offset='v_nc')
    ph2i = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ph2i, src=ph2v)
    fb.op('JNotEq', a=ph2i, b=b.const('i32', 2), offset='v_nc')
    fb.op('JSGte', a=elr, b=b.const('f64', VP_STRIKE_HOLD_D), offset='v_ph2_ok')
    fb.op('JSLte', a=elr, b=b.const('f64', VP_ACTIVE_STRIKE_HOLD_D), offset='v_nc')
    cb2v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAMP_BASE), fb.dyn(fac))
    fb.op('JNull', reg=cb2v, offset='v_nc')
    fb.op('JNotEq', a=b.cast(cb2v, 'ent.Entity'), b=obe2, offset='v_nc')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(obe2)), offset='v_nc')
    fb.label('v_ph2_ok')
    fb.op('Bool', dst=ph2h, value=True)
    fb.label('v_keep')
    fb.op('Mov', dst=cur, src=otg2)
    fb.op('Bool', dst=clo, value=True)
    fb.op('Mov', dst=inc, src=fb.string('intervene'))
    fb.op('Mov', dst=br, src=fb.string('close'))
    fb.op('JFalse', cond=ph2h, offset='v_nc')
    fb.op('Mov', dst=br, src=fb.string('ph2'))
    fb.label('v_nc')
    # ---- a rejected kill's finish bounds a later reading (VK_EJ): between two passes the leader's real finish only comes nearer unless it
    # LOST hegemony (a village taken, its capture undone), so a reading above the aged rejected one is the forecast's slot churn, not news
    # (killplan 100309 g2670-2830: `elr` 12 rejected a kill of 13 days, the next pass read 32 and relaunched an assembly that the next read, 16,
    # dropped again; the leader's real finish was 12 days at g2710, 8.6 at g2830, `fin` 13 -> 31 -> 16 with no capture between). A running
    # intervene reads the raw finish (its own VP_KEEP edge is the hysteresis); only a fresh start is held to the bound
    fb.op('JTrue', cond=proact, offset='v_efn')
    _ne(fb, b, inc, 'intervene', 'v_ef')
    fb.op('JAlways', offset='v_efn')
    fb.label('v_ef')
    efj, eft, efh = (fb.reg(cx.t('f64')) for _ in range(3))
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_EJ), fac, 'v_efn', dst=efj)
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_ET), fac, 'v_efn', dst=eft)
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_EH), fac, 'v_efn', dst=efh)
    fb.op('Mov', dst=q, src=b.call('ent.Faction.getResource', ldr, b.const('i32', 7)))
    fb.op('JSLt', a=q, b=efh, offset='v_efn')  # the leader lost hegemony since: a fresh reading
    fb.op('Sub', dst=eft, a=t, b=eft)
    fb.op('SDiv', dst=eft, a=eft, b=b.const('f64', DAY))
    fb.op('Sub', dst=efj, a=efj, b=eft)  # the rejected finish, aged by the days since
    # If the old rejected deadline already passed (`efj <= 0`) and the leader STILL has not won, clear VK_EJ
    # instead of poisoning `elr` negative and permanently locking out `intervene`.
    fb.op('JSGt', a=efj, b=b.const('f64', 0), offset='v_efok')
    for m_ in (VK_EJ, VK_ET, VK_EH):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, m_), fb.dyn(fac))
    fb.op('JAlways', offset='v_efn')
    fb.label('v_efok')
    fb.op('JSGte', a=efj, b=elr, offset='v_efn')
    fb.op('Mov', dst=elr, src=efj)
    fb.label('v_efn')
    # ---- intervene: the kill days still needed against the leader's real finish
    be = bks.camp_base(fb, b, cx, fac, cur, 'v_lr')  # the base our campaign is bound to (a Corrino base that is not its first)
    fb.op('Mov', dst=lr, src=b.call('ent.Entity.get_lifeRatio', be))
    fb.label('v_lr')
    # ---- the strike's pace (docs/AI-POLICY.md "Victory planner", strike pace). A strike committed on the base (map `bcsk`, phase 2) is the
    # campaign's own try: its abort / spent / bad-trade rules end it into a regroup, and until then the response is not re-priced by
    # a cadence (killplan 082449: at g2500, 45 s into the first joint strike that took the base 36102 -> 30188 at 150-290 hp/s, the
    # observed pace since the first damage (35 days of 1070 s, two weak tries and their muster) replaced the prior at the 0.25 mark:
    # `kd` 29 -> 73 against `elr` 41, `rej kill`, `disrupt`, level 1, every member `release go` in the fight). The live pace
    # (the life taken since the commit over the days since) prices the rest of the kill; before VP_LIVE_MIN is taken, or while a
    # Cease Fire stands on the base's zone (bkcamp/cfhold.py: the go's clocks stand, its members pivot to a village), the plan holds
    # (`nrj`). Between strikes the strikes still needed at the last one's yield (base life / what it took), each its span plus the
    # campaign's own re-arm time (VP_REARM_S), plus the days the re-arm is overdue, stand in for the whole-history pace when faster: the
    # older tries were piecemeal. The samples are this faction's own, per leader (dropped with the first-damage anchor)
    liv, nrj = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=liv, value=False)
    fb.op('Bool', dst=nrj, value=False)
    lvd, ddb = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # the live pace's damage days / the last strike's re-arm pace (-1: none)
    fb.op('Mov', dst=lvd, src=b.const('f64', -1))
    fb.op('Mov', dst=ddb, src=b.const('f64', -1))
    fb.op('JNull', reg=be, offset='v_nlv')
    otvb = b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac))
    fb.op('JNull', reg=otvb, offset='v_nlv')
    fb.op('JNotEq', a=b.cast(otvb, 'ent.Faction'), b=cur, offset='v_nlv')  # the stored decision is about this leader
    scm, shm, slm, sem = (_global_map(fb, b, cx, n) for n in (VK_SC, VK_SH, VK_SL, VK_SE))  # before the jump to v_nlg, which reads them
    skv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be))
    fb.op('JNull', reg=skv, offset='v_nlg')  # no strike committed on it now (a new go clears it): between strikes
    skt, h0, sc_, yl, cyv = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('SafeCast', dst=skt, src=skv)
    fb.op('Mov', dst=h0, src=lr)
    h0v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KS_HP0), fb.dyn(be))
    fb.op('JNull', reg=h0v, offset='v_h0')
    fb.op('SafeCast', dst=h0, src=h0v)
    fb.label('v_h0')
    scv = b.call('haxe.ds.ObjectMap.get', scm, fb.dyn(fac))
    fb.op('JNull', reg=scv, offset='v_nsk0')
    fb.op('SafeCast', dst=sc_, src=scv)
    fb.op('JSLt', a=sc_, b=skt, offset='v_nsk0')
    fb.op('JSGt', a=sc_, b=skt, offset='v_nsk0')
    _map_val(fb, b, cx, slm, fac, 'v_skd', dst=yl)  # the same strike: the lowest life it has taken the base to
    fb.op('JSGte', a=lr, b=yl, offset='v_skd')
    b.call('haxe.ds.ObjectMap.set', slm, fb.dyn(fac), fb.dyn(lr))
    fb.op('JAlways', offset='v_skd')
    fb.label('v_nsk0')  # a new strike (or the first seen): its samples start here
    b.call('haxe.ds.ObjectMap.set', scm, fb.dyn(fac), fb.dyn(skt))
    b.call('haxe.ds.ObjectMap.set', sem, fb.dyn(fac), fb.dyn(skt))
    b.call('haxe.ds.ObjectMap.set', shm, fb.dyn(fac), fb.dyn(h0))
    b.call('haxe.ds.ObjectMap.set', slm, fb.dyn(fac), fb.dyn(lr))
    fb.label('v_skd')
    # the strike is on: phase 2 of the campaign's base
    phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(be))
    fb.op('JNull', reg=phv, offset='v_nlg')
    phi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=phi, src=phv)
    fb.op('JNotEq', a=phi, b=b.const('i32', 2), offset='v_nlg')
    fb.op('Bool', dst=liv, value=True)
    fb.op('Bool', dst=nrj, value=True)
    zlv = b.call('ent.Entity.get_zone', be)
    fb.op('JNull', reg=zlv, offset='v_nzc')
    _has_trait(fb, b, cx, zlv, CF_TRAIT, 'v_nlv')  # a Cease Fire on the zone: the base cannot be hit, no pace to read
    fb.label('v_nzc')
    fb.op('Sub', dst=yl, a=h0, b=lr)  # the life this strike has taken
    fb.op('JSLt', a=yl, b=b.const('f64', VP_LIVE_MIN), offset='v_nlv')
    fb.op('Sub', dst=cyv, a=t, b=skt)
    fb.op('SDiv', dst=cyv, a=cyv, b=b.const('f64', DAY))
    fb.op('JSLte', a=cyv, b=b.const('f64', 0), offset='v_nlv')
    fb.op('Mul', dst=lvd, a=lr, b=cyv)
    fb.op('SDiv', dst=lvd, a=lvd, b=yl)  # the base's days left at this strike's pace
    b.call('haxe.ds.ObjectMap.set', sem, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset='v_nlv')
    fb.label('v_nlg')
    # between strikes: the strikes still needed at the last one's yield, each a try's span plus the campaign's own re-arm (regroup, muster,
    # approach: VP_REARM_S); a re-arm that takes longer than that adds the days it is overdue
    _map_val(fb, b, cx, shm, fac, 'v_nlv', dst=yl)
    _map_val(fb, b, cx, slm, fac, 'v_nlv', dst=h0)
    fb.op('Sub', dst=yl, a=yl, b=h0)  # what the last strike took
    fb.op('JSLt', a=yl, b=b.const('f64', VP_YIELD_MIN), offset='v_nlv')
    _map_val(fb, b, cx, scm, fac, 'v_nlv', dst=sc_)
    _map_val(fb, b, cx, sem, fac, 'v_nlv', dst=cyv)
    fb.op('Sub', dst=sc_, a=cyv, b=sc_)  # its span, s
    fb.op('Add', dst=sc_, a=sc_, b=b.const('f64', VP_REARM_S))
    fb.op('Mul', dst=ddb, a=lr, b=sc_)
    fb.op('SDiv', dst=ddb, a=ddb, b=yl)
    fb.op('SDiv', dst=ddb, a=ddb, b=b.const('f64', DAY))
    fb.op('Sub', dst=cyv, a=t, b=cyv)
    fb.op('Sub', dst=cyv, a=cyv, b=b.const('f64', VP_REARM_S))
    fb.op('JSLte', a=cyv, b=b.const('f64', 0), offset='v_nlv')
    fb.op('SDiv', dst=cyv, a=cyv, b=b.const('f64', DAY))
    fb.op('Add', dst=ddb, a=ddb, b=cyv)  # the days the re-arm is overdue
    fb.label('v_nlv')
    # the damage days left of the main base at the prior rate; once this leader's base has been hit (anchor VK_T1 / VK_LS: the time of the
    # campaign's first damage and the life ratio before it) the observed pace REPLACES the prior, slower or faster: the life ratio taken
    # off since then over the days since the first damage, which counts every re-muster and walk between waves (killplan 040226: waves
    # took 10-15% each, 12-16 days apart for 2000 g; the prior stayed `kd` 1-2 against `elr` 57, held `intervene` to el 1). The muster before
    # the first damage is not in it (a several-wave kill is normal: right after the first wave the days are about 0; they grow while a
    # re-muster idles, so a wave that does not come in time rejects). Kept across a switch to `disrupt` on the same leader with a clock
    # that stands still (top of the pass), so the shrunk prior does not relaunch a campaign that was seen not to fit; a healed base drops it
    fb.op('Mul', dst=dd, a=lr, b=_ratio(fb, b, VP_FULL_D))
    fb.op('Mov', dst=xs, src=b.const('f64', 0))
    fb.op('Mov', dst=ob, src=b.const('f64', 0))
    idl = fb.reg(cx.t('bool'))  # the damage so far is one wave (under VP_OBS_MIN): the prior plus the idle days is in use
    fb.op('Bool', dst=idl, value=False)
    otv0 = b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac))
    fb.op('JNull', reg=otv0, offset='v_nobs')
    fb.op('JNotEq', a=b.cast(otv0, 'ent.Faction'), b=cur, offset='v_nobs')  # the anchor is this leader's
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_T1), fac, 'v_nobs', xs)
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_LS), fac, 'v_nobs', ob)
    fb.op('Sub', dst=ob, a=ob, b=lr)  # the life ratio taken off since the first damage began
    fb.op('JSLt', a=ob, b=_ratio(fb, b, 0.01), offset='v_nobs')
    fb.op('Sub', dst=xs, a=t, b=xs)
    fb.op('SDiv', dst=xs, a=xs, b=b.const('f64', DAY))  # days since the first damage (a cycle in progress counts)
    # less than VP_OBS_MIN taken off is one wave, not a pace (killplan 070433: the one wave took 7% in 4 days, `kd` 70 against `elr` 33 at
    # 6 days, `rej kill`, the muster paused 1100 g): the prior stays, plus the days the campaign has idled since the damage began (the days
    # since the first damage less what the damage taken is worth at the prior pace), so a second wave that does not come still rejects
    fb.op('JSGte', a=ob, b=_ratio(fb, b, VP_OBS_MIN), offset='v_obsp')
    fb.op('Mul', dst=ob, a=ob, b=_ratio(fb, b, VP_FULL_D))
    fb.op('Sub', dst=xs, a=xs, b=ob)
    fb.op('Bool', dst=idl, value=True)
    fb.op('JSLte', a=xs, b=b.const('f64', 0), offset='v_nobs')
    fb.op('Add', dst=dd, a=dd, b=xs)
    fb.op('JAlways', offset='v_nobs')
    fb.label('v_obsp')
    fb.op('Bool', dst=idl, value=False)
    fb.op('Mov', dst=dtr, src=xs)
    fb.op('Mul', dst=xs, a=xs, b=lr)
    fb.op('SDiv', dst=xs, a=xs, b=ob)  # the main base's days left at that pace
    fb.op('Mov', dst=dd, src=xs)
    fb.label('v_nobs')
    # the strike's pace (block above): the live strike's replaces the damage days; between strikes the last cycle's does when it is faster
    fb.op('JSLt', a=lvd, b=b.const('f64', 0), offset='v_nlo')
    fb.op('Mov', dst=dd, src=lvd)
    fb.op('JAlways', offset='v_lo2')
    fb.label('v_nlo')
    fb.op('JSLt', a=ddb, b=b.const('f64', 0), offset='v_lo3')
    fb.op('JSGte', a=ddb, b=dd, offset='v_lo3')
    fb.op('Mov', dst=dd, src=ddb)
    fb.label('v_lo2')
    fb.op('Bool', dst=idl, value=False)  # the idle slack below is the old pace's; the overdue days are in the estimate already
    fb.op('Mov', dst=dtr, src=b.const('f64', 0))
    fb.label('v_lo3')
    # every further active main base of the leader (Corrino has up to 2) is another VP_EXTRA base to kill
    fb.op('Mov', dst=xs, src=b.const('f64', 0))
    mbs = b.field(cur, 'mainBases')
    fb.op('JNull', reg=mbs, offset='v_xd')
    xk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=xk, src=b.const('i32', 0))
    b.loop_head('v_xl')
    fb.op('JSGte', a=xk, b=b.field(mbs, 'length'), offset='v_xe')
    xm = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, xk), 'ent.Structure')
    fb.op('Incr', dst=xk)
    fb.op('JNull', reg=xm, offset='v_xl')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', xm), offset='v_xl')
    fb.op('Add', dst=xs, a=xs, b=_ratio(fb, b, VP_EXTRA * VP_FULL_D))
    fb.op('JAlways', offset='v_xl')
    fb.label('v_xe')
    fb.op('Sub', dst=xs, a=xs, b=_ratio(fb, b, VP_EXTRA * VP_FULL_D))  # the base the life ratio already counts
    fb.op('JSGte', a=xs, b=b.const('f64', 0), offset='v_xd')
    fb.op('Mov', dst=xs, src=b.const('f64', 0))
    fb.label('v_xd')
    fb.op('Add', dst=dd, a=dd, b=xs)
    _ne(fb, b, inc, 'intervene', 'v_nrun')
    # the assembly is behind a running campaign only once it left attrition (rules/bkcamp phase >= 1 on its bound base: a muster
    # formed). In attrition (phase 0, or no phase yet) nothing has assembled or arrived: killplan 120610 held `run` for 1700 s with
    # every campaign sample in phase 0 (Pm / Da 0.27 against the entry bar 1.65), the assembly days never counted again
    cbe = bks.camp_base(fb, b, cx, fac, cur, 'v_nrun')
    # the days before the first strike are the campaign's own, not the prior's, until a strike is committed or the base has lost life:
    # - Phase 0 (attrition) or Phase 3 (regroup): assembly has not started / restarted -> full prior VP_ASM_D.
    # - Phase 1 (muster): elapsed assembly is measured from actual Phase-1 entry `bks.PHASE_T[cbe]` (never decision start `VK_T0`,
    #   which includes earlier Phase-0 attrition), floored by remaining muster progress (`MO_POST / PM_POST`) + remaining travel
    #   (`STAGING` / `mainBase` -> `cbe`, >= VP_ASM_MIN_D) so a stalled muster against an undamaged base never predicts 0 days.
    # - Phase 2 (go/strike): fresh `GO_DUE[cbe] - t` clamped >= 0 (within VP_DUE_STALE_S past due), else remaining walk (`trv`).
    pex, pdu, trv = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    pfl = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=pfl, value=False)
    fb.op('Mov', dst=pex, src=b.const('f64', 0))
    fb.op('Mov', dst=pdu, src=b.const('f64', 0))
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VK_T0), fb.dyn(fac)), offset='v_pnf')
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_L0), fac, 'v_pnf', dst=pdu)
    fb.op('Sub', dst=pdu, a=pdu, b=lr)  # the life ratio taken off since it began
    fb.op('JSGt', a=pdu, b=_ratio(fb, b, 0.01), offset='v_pnf')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(cbe)), offset='v_pnf')
    fb.op('Bool', dst=pfl, value=True)  # no strike yet, no damage: the pre-strike days still count
    fb.label('v_pnf')
    cph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cbe))
    fb.op('JNull', reg=cph, offset='v_att')
    cpi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=cpi, src=cph)
    fb.op('JEq', a=cpi, b=b.const('i32', 0), offset='v_att')
    fb.op('Mov', dst=mode, src=fb.string('run'))
    fb.op('Mov', dst=raw, src=dd)  # assembled already
    fb.op('JTrue', cond=pfl, offset='v_pfl')
    # after a strike (or damage): the next one lands at the stack's due when in Phase 2 with a due (a re-arm in place, overdue counted again),
    # else after the campaign's own re-arm
    fb.op('Mov', dst=lnd, src=_ratio(fb, b, VP_REARM_D))
    fb.op('JNotEq', a=cpi, b=b.const('i32', 2), offset='v_run')
    dvr = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_DUE), fb.dyn(cbe))
    fb.op('JNull', reg=dvr, offset='v_run')
    fb.op('SafeCast', dst=lnd, src=dvr)
    fb.op('Sub', dst=lnd, a=lnd, b=t)
    fb.op('SDiv', dst=lnd, a=lnd, b=b.const('f64', DAY))
    fb.op('JSGte', a=lnd, b=b.const('f64', 0), offset='v_run')
    fb.op('Sub', dst=lnd, a=b.const('f64', 0), b=lnd)
    fb.op('JAlways', offset='v_run')
    fb.label('v_pfl')
    # Phase 2 (go/strike): use fresh GO_DUE - t (clamped >= 0); stale GO_DUE in Phase 1/3 is ignored.
    fb.op('JNotEq', a=cpi, b=b.const('i32', 2), offset='v_nodue')
    dvv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_DUE), fb.dyn(cbe))
    fb.op('JNull', reg=dvv, offset='v_nodue')
    fb.op('SafeCast', dst=pdu, src=dvv)
    fb.op('Sub', dst=pdu, a=pdu, b=t)
    fb.op('JSLt', a=pdu, b=b.const('f64', float(-VP_DUE_STALE_S)), offset='v_nodue')
    fb.op('SDiv', dst=pdu, a=pdu, b=b.const('f64', DAY))
    fb.op('Mov', dst=mode, src=fb.string('arr'))
    fb.op('JSGte', a=pdu, b=b.const('f64', 0), offset='v_pab2')
    fb.op('Mov', dst=pdu, src=b.const('f64', 0))
    fb.op('JAlways', offset='v_pab2')
    fb.label('v_nodue')
    fb.op('JEq', a=cpi, b=b.const('i32', 1), offset='v_p12')
    fb.op('JNotEq', a=cpi, b=b.const('i32', 2), offset='v_att')  # Phase 3 regroup with no due: restarts as full assembly
    fb.label('v_p12')
    _emit_travel_d(fb, b, cx, fac, cbe, trv)
    fb.op('JNotEq', a=cpi, b=b.const('i32', 2), offset='v_p1')
    # Phase 2 with no/stale GO_DUE: remaining walk from staging (or own main base) to target base
    fb.op('Mov', dst=pdu, src=trv)
    fb.op('Mov', dst=mode, src=fb.string('arr'))
    fb.op('JAlways', offset='v_pab2')
    fb.label('v_p1')
    # Phase 1 (muster): elapsed assembly from actual Phase-1 entry `PHASE_T[cbe]` (absent -> 0 elapsed, full VP_ASM_D)
    fb.op('Mov', dst=pex, src=b.const('f64', 0))
    ptv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE_T), fb.dyn(cbe))
    fb.op('JNull', reg=ptv, offset='v_ptd')
    fb.op('SafeCast', dst=pex, src=ptv)
    fb.op('Sub', dst=pex, a=t, b=pex)
    fb.op('SDiv', dst=pex, a=pex, b=b.const('f64', DAY))
    fb.op('JSGte', a=pex, b=b.const('f64', 0), offset='v_ptd')
    fb.op('Mov', dst=pex, src=b.const('f64', 0))
    fb.label('v_ptd')
    # Actual muster progress floor: add unmustered share (1 - clamp(MO_POST / PM_POST, 0, 1)) of (VP_ASM_D - trv) onto trv
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.P_POST_B), fb.dyn(fac)), b=fb.dyn(cbe), offset='v_mpd')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.P_POST_T), fac, t, 'v_mpd', dst=xs)
    fb.op('JSGt', a=xs, b=b.const('f64', bks.BC_D_FRESH), offset='v_mpd')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PM_POST), fac, 'v_mpd', dst=xs)
    fb.op('JSLte', a=xs, b=b.const('f64', 0), offset='v_mpd')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.MO_POST), fac, 'v_mpd', dst=ob)
    fb.op('SDiv', dst=ob, a=ob, b=xs)
    fb.op('JSGte', a=ob, b=b.const('f64', 0), offset='v_mp0')
    fb.op('Mov', dst=ob, src=b.const('f64', 0))
    fb.label('v_mp0')
    fb.op('JSGte', a=ob, b=_ratio(fb, b, 1), offset='v_mpd')
    fb.op('Sub', dst=ob, a=_ratio(fb, b, 1), b=ob)
    fb.op('Sub', dst=xs, a=_ratio(fb, b, VP_ASM_D), b=trv)
    fb.op('JSLte', a=xs, b=b.const('f64', 0), offset='v_mpd')
    fb.op('Mul', dst=xs, a=xs, b=ob)
    fb.op('Add', dst=trv, a=trv, b=xs)
    fb.label('v_mpd')
    fb.op('Sub', dst=pdu, a=_ratio(fb, b, VP_ASM_D), b=pex)
    fb.op('Mov', dst=mode, src=fb.string('asm'))
    fb.op('JSGte', a=pdu, b=trv, offset='v_pab2')
    fb.op('Mov', dst=pdu, src=trv)
    fb.label('v_pab2')
    fb.op('Add', dst=raw, a=dd, b=pdu)
    fb.op('Mov', dst=lnd, src=pdu)
    fb.label('v_run')
    fb.op('Mul', dst=need, a=raw, b=_ratio(fb, b, VP_KEEP))
    fb.op('JAlways', offset='v_need')
    fb.label('v_att')  # held, still assembling (Phase 0 attrition or regroup without due): keep prior VP_ASM_D (never inflate `lnd` / poison VK_FLOORL with elapsed days `pex`, matching Phase-1 `v_nodue`)
    fb.op('Mov', dst=pdu, src=_ratio(fb, b, VP_ASM_D))
    fb.op('Add', dst=raw, a=dd, b=pdu)
    fb.op('Mov', dst=lnd, src=pdu)
    fb.op('Mul', dst=need, a=raw, b=_ratio(fb, b, VP_KEEP))
    fb.op('Mov', dst=mode, src=fb.string('asm'))
    fb.op('JAlways', offset='v_need')
    fb.label('v_nrun')
    fb.op('Add', dst=raw, a=dd, b=_ratio(fb, b, VP_ASM_D))  # a campaign that starts assembles first
    flr = fb.reg(cx.t('f64'))  # ... and is no shorter than the plan of this leader that was rejected on its days (VK_FLOOR)
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_FLOOR), fac, 'v_nfr', dst=flr)
    fb.op('JSGte', a=raw, b=flr, offset='v_nfr')
    fb.op('Mov', dst=raw, src=flr)
    fb.label('v_nfr')
    fb.op('Mov', dst=lnd, src=_ratio(fb, b, VP_ASM_D))  # the first strike lands after the assembly, no sooner than the rejected plan's did
    flrl = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_FLOORL), fac, 'v_nfl2', dst=flrl)
    fb.op('JSGte', a=lnd, b=flrl, offset='v_nfl2')
    fb.op('Mov', dst=lnd, src=flrl)
    fb.label('v_nfl2')
    fb.op('Mul', dst=need, a=raw, b=_ratio(fb, b, VP_SAFE))
    fb.op('Mov', dst=mode, src=fb.string('fresh'))
    fb.op('JSGt', a=lr, b=_ratio(fb, b, VP_DAMAGED), offset='v_need')
    fb.op('Mov', dst=mode, src=fb.string('finish'))
    fb.label('v_need')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_RAW), fb.dyn(fac), fb.dyn(raw))
    fb.op('JFalse', cond=clo, offset='v_ncm')
    fb.op('Mov', dst=mode, src=fb.string('close'))
    fb.label('v_ncm')
    fb.op('JFalse', cond=liv, offset='v_nlm')
    fb.op('Mov', dst=mode, src=fb.string('strike'))  # priced from the strike's own pace
    fb.label('v_nlm')
    # ---- the campaign's reach (map `bcrr`, posted by rules/bkcamp/phase.py), information only: a fresh post under 1 (the entry bar is not
    # met by the reachable power) marks the kill forecast unreliable (`ru` 1 on `vplan`; `rch` is the read, -1 none). It never changes
    # the response or the level: the attrition campaign at level 2 is what takes the leader's villages while its base is out of reach
    rtv2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REACH_T), fb.dyn(fac))
    fb.op('JNull', reg=rtv2, offset='v_rcd')
    fb.op('SafeCast', dst=xs, src=rtv2)
    fb.op('Sub', dst=xs, a=t, b=xs)
    fb.op('JSGt', a=xs, b=b.const('f64', bks.REACH_FRESH), offset='v_rcd')
    rrv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REACH), fb.dyn(fac))
    fb.op('JNull', reg=rrv, offset='v_rcd')
    fb.op('SafeCast', dst=rcr, src=rrv)
    fb.label('v_rcd')
    fb.op('JFalse', cond=proact, offset='v_nfpro')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac))
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_nfpro')
    fb.op('JSGt', a=need, b=elr, offset='v_prs')
    # the kill fits now; how long can the campaign idle before it stops fitting (map KILL_FIT, read by bkcamp/phase.py `kit_gate`)? Idle
    # days move both sides: the leader's finish `elr` falls one day per day, and with the observed pace `need` grows in proportion to the
    # days since the first damage (need / dtr per day); on the prior or the assembly count it stands. Killplan 043714: the kit wait of
    # 215 s after wave 1 (kd 15 -> 29 against elr 38 -> 31) ran the plan into `rej kill` before the kit (still 90 s away) came
    fb.op('Sub', dst=xs, a=elr, b=need)
    fb.op('JFalse', cond=idl, offset='v_idn')
    fb.op('Mov', dst=dtr, src=raw)  # the idle days grow `raw` one for one: need / raw is its growth per day (the same formula below)
    fb.label('v_idn')
    fb.op('JSLte', a=dtr, b=b.const('f64', 0), offset='v_kfn')
    fb.op('SDiv', dst=ob, a=need, b=dtr)
    fb.op('Add', dst=ob, a=ob, b=_ratio(fb, b, 1))
    fb.op('SDiv', dst=xs, a=xs, b=ob)
    fb.label('v_kfn')
    fb.op('Mul', dst=xs, a=xs, b=b.const('f64', DAY))
    fb.op('Add', dst=xs, a=xs, b=t)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac), fb.dyn(xs))
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_prs')
    # ---- 1v1 endgame guard: when exactly 1 living rival faction remains (with a live active Main Base) and it is `cur`
    # (`cur != fac`), killing its Main Base is an instant Supremacy victory — never reject `intervene (lvl 2)` via
    # `rej kill` into `disrupt (lvl 1)` or `deny (lvl 0)` (nor divert Phase-1 muster via `PRESS_CUT`). Multi-enemy
    # (`aliv >= 2`) falls through untouched to `v_prs_m`.
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='v_prs_m')
    aliv = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=aliv, src=b.const('i32', 0))
    sole = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=sole)
    fi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fi, src=b.const('i32', 0))
    xf = fb.reg(cx.t('ent.Faction'))
    xme = fb.reg(cx.t('ent.Entity'))
    b.loop_head('v_1vl')
    fb.op('JSGte', a=fi, b=b.field(facs, 'length'), offset='v_1vd')
    fb.op('Mov', dst=xf, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction'))
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=xf, offset='v_1vl')
    fb.op('JEq', a=xf, b=fac, offset='v_1vl')
    xmb = b.call('ent.Faction.get_mainBase', xf)
    fb.op('JNull', reg=xmb, offset='v_1vl')
    fb.op('Mov', dst=xme, src=xmb)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', xme), offset='v_1vl')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', xmb), offset='v_1vl')
    fb.op('Incr', dst=aliv)
    fb.op('Mov', dst=sole, src=xf)
    fb.op('JSGt', a=aliv, b=b.const('i32', 1), offset='v_prs_m')
    fb.op('JAlways', offset='v_1vl')
    fb.label('v_1vd')
    fb.op('JNotEq', a=aliv, b=b.const('i32', 1), offset='v_prs_m')
    fb.op('JNotEq', a=sole, b=cur, offset='v_prs_m')
    fb.op('Mul', dst=xs, a=elr, b=b.const('f64', DAY))
    fb.op('Add', dst=xs, a=xs, b=t)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac), fb.dyn(xs))
    fb.op('JTrue', cond=liv, offset='v_1vm')
    fb.op('Mov', dst=mode, src=fb.string('1v1'))
    fb.label('v_1vm')
    fb.op('Mov', dst=br, src=fb.string('1v1'))
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_prs_m')
    # ---- the whole kill does not fit a hegemony leader's finish: the campaign still stands while its NEXT strike can land before that
    # finish (the same factor on the days: need / raw x lnd). A strike is not the kill: the damage stays (no regen outside the Landsraad
    # window, REVERSING "Base death"), strikes add up (a campaign takes a base in ~96 days, four of twenty did it in 26-52; `VP_PACE`), and the
    # leader must answer the base. Without it the price of a whole base (never under 100 days in a normal match) forbade every base attack
    # (normal 20261218-112940: Atreides named leader at g5270, elr 54 -> 0, `kd` 672, `rej kill`, no campaign in 1600 s). The leader's
    # villages are still taken: the level-2 campaign in attrition is what denies them (rules/bkcamp, annex/scoring.py). A finish nearer than the
    # next strike lands is what `disrupt` is for: all armies on the villages
    pcnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pcnt, src=b.const('i32', 0))
    _ne(fb, b, rl, 'heg', 'v_prs_nh')
    fb.op('JAlways', offset='v_prs_go')
    fb.label('v_prs_nh')
    # Non-hegemony leader (CHOAM / Governor): launch/keep base-kill `press` while we field a combat army (`PROACTIVE_KEEP`).
    fb.op('Mov', dst=pcnt, src=_own_combat_count(fb, b, cx, fac))
    fb.op('JSLt', a=pcnt, b=b.const('i32', PROACTIVE_KEEP), offset='v_rjt')
    fb.label('v_prs_go')
    fb.op('JSLte', a=raw, b=b.const('f64', 0), offset='v_rjt')
    fb.op('SDiv', dst=xs, a=need, b=raw)
    fb.op('Mul', dst=xs, a=xs, b=lnd)  # the days the next strike needs, with the plan's own factor
    fb.op('JSGt', a=xs, b=elr, offset='v_rjt')
    fb.op('Sub', dst=xs, a=elr, b=xs)
    fb.op('Mul', dst=xs, a=xs, b=b.const('f64', DAY))
    fb.op('Add', dst=xs, a=xs, b=t)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac), fb.dyn(xs))  # the kit wait ends when the next strike would not land
    fb.op('JTrue', cond=clo, offset='v_prm')
    fb.op('JTrue', cond=liv, offset='v_prm')
    fb.op('Mov', dst=mode, src=fb.string('press'))
    fb.label('v_prm')
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_rjt')
    # a strike on the base (or its Cease Fire, or one that has taken nothing yet) is not rejected by a cadence: the incumbent holds until
    # the strike's own end (spent / abort / bad trade: a regroup), then the plan is priced again, from the last cycle's pace
    fb.op('JTrue', cond=ph2h, offset='v_rjh')
    fb.op('JFalse', cond=nrj, offset='v_rej')
    fb.label('v_rjh')
    _ne(fb, b, inc, 'intervene', 'v_rej')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac), fb.dyn(t))  # no idle slack to give the kit wait
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_rej')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_EJ), fb.dyn(fac), fb.dyn(elr))  # the finish this rejection read (VK_EJ above)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_ET), fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_EH), fb.dyn(fac),
           fb.dyn(b.call('ent.Faction.getResource', ldr, b.const('i32', 7))))
    _ne(fb, b, inc, 'intervene', 'v_rjf')  # the running plan is dropped on these days: the fresh estimate keeps them
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_FLOOR), fb.dyn(fac), fb.dyn(raw))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_FLOORL), fb.dyn(fac), fb.dyn(lnd))
    fb.label('v_rjf')
    fb.op('Mov', dst=rj, src=fb.string('kill'))
    fb.label('v_rej2')
    fb.op('JFalse', cond=clo, offset='v_nrs')  # a close kill that does not fit: the plan is about the consensus leader again
    fb.op('Mov', dst=cur, src=ldr)
    fb.op('Bool', dst=clo, value=False)
    fb.op('Mov', dst=br, src=fb.string('urg'))
    fb.label('v_nrs')
    _ne(fb, b, rl, 'heg', 'v_nhg')
    fb.op('Mov', dst=resp, src=fb.string('disrupt'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_nhg')
    # Non-hegemony real threat (`choam` / `gov`): when we field a combat army (`pcnt >= PROACTIVE_KEEP`), killing its
    # Main Base (`intervene`, lvl=2) is the ONLY hard counter — never disarm into `deny (lvl=0)`!
    fb.op('JSLt', a=pcnt, b=b.const('i32', PROACTIVE_KEEP), offset='v_nhg_lo')
    _ne(fb, b, rl, 'choam', 'v_nhg_gv')
    fb.op('JAlways', offset='v_nhg_iv')
    fb.label('v_nhg_gv')
    _ne(fb, b, rl, 'gov', 'v_nhg_lo')
    fb.label('v_nhg_iv')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac), fb.dyn(t))
    fb.op('Mov', dst=mode, src=fb.string('press'))
    fb.op('Mov', dst=rj, src=fb.string('-'))
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_nhg_lo')
    # a CHOAM leader whose finish is limited by Solari: the war on its villages (devastated: -50% production) is the one
    # counter that acts on that limit (a buy cannot dilute it; shares do not move with a war). Another limit: deny.
    _ne(fb, b, rl, 'choam', 'v_deny')
    _map_str(fb, b, _global_map(fb, b, cx, CH_LIMIT), cur, cl, 'v_cl')
    fb.label('v_cl')
    _ne(fb, b, cl, 'money', 'v_deny')
    # the block by buying (rules/choam.py chblc: what the shares the other holders still need cost) stops the win without a war when
    # our own Solari pays all of it; a war is for a leader we cannot out-buy
    cbk, sbk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, CH_BLOCK_COST), cur, 'v_war', dst=cbk)
    fb.op('Mov', dst=sbk, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)))
    fb.op('JSGt', a=cbk, b=sbk, offset='v_war')
    fb.op('JAlways', offset='v_deny')
    fb.label('v_war')
    fb.op('Mov', dst=resp, src=fb.string('disrupt'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_deny')
    fb.op('Mov', dst=resp, src=fb.string('deny'))
    # ---- the response sets the level (the one projection), the needs and the fallback
    fb.label('v_set')
    pro_i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pro_i, src=b.const('i32', 0))
    vpro = _global_map(fb, b, cx, bks.V_PROACT)
    b.call('haxe.ds.ObjectMap.remove', vpro, fb.dyn(fac))
    fb.op('JFalse', cond=proact, offset='v_prn')
    _ne(fb, b, resp, 'intervene', 'v_prn')
    fb.op('Mov', dst=pro_i, src=b.const('i32', 1))
    b.call('haxe.ds.ObjectMap.set', vpro, fb.dyn(fac), fb.dyn(pro_i))
    fb.label('v_prn')
    # the whole kill does not fit a hegemony leader's finish and no strike is out (`press`): the base strike is damage, the finish is cut by
    # the leader's villages, so the campaign's armies it has not sent to the ring once its own due passed are released to them (bkstate
    # `press_late`; killplan 20261218-140258: three members held a go that never struck for 400 g while Atreides won by Hegemony, `lnd` the
    # fresh 11 d against `kd` 77-85 d). The base attack itself is unchanged: only what it will not bring in time is freed. One post, every pass
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.PRESS_CUT), fb.dyn(fac))
    _ne(fb, b, resp, 'intervene', 'v_pcn')
    _ne(fb, b, mode, 'press', 'v_pcn')
    _ne(fb, b, rl, 'heg', 'v_pcn')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.PRESS_CUT), fb.dyn(fac), fb.dyn(t))
    fb.label('v_pcn')
    _ne(fb, b, resp, 'intervene', 'v_kfx')  # the idle slack belongs to a kill that fits: any other response drops it
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VK_FLOOR), fb.dyn(fac))  # the plan runs again: no floor
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VK_FLOORL), fb.dyn(fac))
    for m_ in (VK_EJ, VK_ET, VK_EH):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, m_), fb.dyn(fac))
    fb.op('JAlways', offset='v_kfk')
    fb.label('v_kfx')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac))
    _ne(fb, b, rj, 'kill', 'v_kfr')  # the floor lives while the kill stays rejected (disrupt, or deny for another route's leader); any other pass forgets it
    fb.op('JAlways', offset='v_kfs')
    fb.label('v_kfr')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VK_FLOOR), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VK_FLOORL), fb.dyn(fac))
    for m_ in (VK_EJ, VK_ET, VK_EH):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, m_), fb.dyn(fac))
    fb.label('v_kfs')
    fb.label('v_kfk')
    lvl = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=lvl, src=b.const('i32', 0))
    for name, n in LEVEL.items():
        skip = _uid('vlv')
        _ne(fb, b, resp, name, skip)
        fb.op('Mov', dst=lvl, src=b.const('i32', n))
        fb.label(skip)
    # Remembered front lifecycle (CORRINO-FRONT #4): urgent non-proactive military plans clear it; inactive ticks revalidate it.
    fb.op('JTrue', cond=proact, offset='v_pfd')
    fb.op('JSLt', a=lvl, b=b.const('i32', 1), offset='v_pfv')
    bks.clear_prev_front(fb, b, cx, fac)
    fb.op('JAlways', offset='v_pfd')
    fb.label('v_pfv')
    _ne(fb, b, br, 'drop', 'v_pfv2')
    fb.op('JAlways', offset='v_pfd')
    fb.label('v_pfv2')
    bks.revalidate_prev_front(fb, b, cx, st, fac, t)
    fb.label('v_pfd')
    _when(fb, b, resp, 'lead', [(nd, 'route')])
    _when(fb, b, resp, 'accelerate', [(nd, 'route'), (fbk, 'deny')])
    _when(fb, b, resp, 'intervene', [(nd, 'kit'), (fbk, 'deny')])
    _when(fb, b, resp, 'disrupt', [(nd, 'villages'), (fbk, 'deny')])
    _when(fb, b, resp, 'deny', [(nd, 'vote'), (fbk, 'none')])
    skip = _uid('vwh')  # the fallback of a race / kill against a hegemony leader is the village pressure
    _ne(fb, b, fbk, 'deny', skip)
    _ne(fb, b, resp, 'disrupt', 'v_fbh')
    fb.op('JAlways', offset=skip)
    fb.label('v_fbh')
    _ne(fb, b, rl, 'heg', skip)
    fb.op('Mov', dst=fbk, src=fb.string('disrupt'))
    fb.label(skip)
    skip = _uid('vwh')  # a CHOAM leader's disrupt has no deny fallback: nothing else acts on its Solari
    _ne(fb, b, resp, 'disrupt', skip)
    _ne(fb, b, rl, 'choam', skip)
    fb.op('Mov', dst=fbk, src=fb.string('none'))
    fb.label(skip)
    # a denial's gap: the Governor's counter is council.py's ballot (gap '-' while map `cnobj` says deny, else `vote`); a
    # CHOAM leader's finish not limited by money has no counter (buying cannot dilute it): the gap is its limit (pool / cd)
    skip = _uid('vwh')
    _ne(fb, b, resp, 'deny', skip)
    _ne(fb, b, rl, 'choam', 'v_gv')
    fb.op('Mov', dst=nd, src=fb.string('market'))
    fb.op('Mov', dst=gap, src=fb.string('market'))
    cbg = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, CH_BLOCK_COST), cur, 'v_gb', dst=cbg)
    fb.op('JSGt', a=cbg, b=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)), offset='v_gb')
    fb.op('Mov', dst=gap, src=fb.string('-'))  # a block we can pay (chblc within our Solari) acts on it
    fb.op('JAlways', offset=skip)
    fb.label('v_gb')
    _map_str(fb, b, _global_map(fb, b, cx, CH_LIMIT), cur, gap, skip)
    fb.op('JAlways', offset=skip)
    fb.label('v_gv')
    fb.op('Mov', dst=gap, src=nd)
    cov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CN_OBJ), fb.dyn(fac))
    fb.op('JNull', reg=cov, offset=skip)
    _ne(fb, b, b.cast(cov, 'String'), 'deny', skip)
    fb.op('Mov', dst=gap, src=fb.string('-'))
    fb.label(skip)
    # ---- persist: the response always, the target and the review when something changed
    fb.op('Mov', dst=q, src=_ratio(fb, b, 0))
    tg = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=tg, src=cur)
    fb.op('JNotEq', a=cur, b=fac, offset='v_tg')
    fb.op('Null', dst=tg)
    fb.label('v_tg')
    rch = fb.reg(cx.t('bool'))
    chg = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rch, value=True)
    ov = b.call('haxe.ds.ObjectMap.get', vobj, fb.dyn(fac))
    fb.op('JNull', reg=ov, offset='v_rd2')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(ov, 'String'), fb.dyn(resp)), b=b.const('i32', 0), offset='v_rd2')
    fb.op('Bool', dst=rch, value=False)
    fb.label('v_rd2')
    fb.op('Bool', dst=chg, value=True)
    ndc = fb.reg(cx.t('bool'))  # a new decision (the id changes): the response or the target differs from the stored one
    trg = fb.reg(cx.t('String'))
    fb.op('Bool', dst=ndc, value=True)
    fb.op('Mov', dst=trg, src=fb.string('resp'))
    otg = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=otg, src=b.cast(b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac)), 'ent.Faction'))
    fb.op('JTrue', cond=rch, offset='v_cd')
    fb.op('JEq', a=otg, b=tg, offset='v_stg')
    fb.op('Mov', dst=trg, src=fb.string('tgt'))
    fb.op('JAlways', offset='v_cd')
    fb.label('v_stg')
    fb.op('Bool', dst=ndc, value=False)
    fb.op('Mov', dst=trg, src=fb.string('rev'))
    rv2 = b.call('haxe.ds.ObjectMap.get', vrev, fb.dyn(fac))
    fb.op('JNull', reg=rv2, offset='v_cd')
    fb.op('SafeCast', dst=q, src=rv2)
    fb.op('JSGte', a=t, b=q, offset='v_cd')
    fb.op('Bool', dst=chg, value=False)
    fb.label('v_cd')
    # the progress anchor: when this intervene on this leader began and the base's life ratio then (the run estimate's own rate);
    # any other response, a different leader or a first pass starts over
    _ne(fb, b, resp, 'intervene', 'v_ac')
    oiv = b.call('haxe.ds.ObjectMap.get', vobj, fb.dyn(fac))
    fb.op('JNull', reg=oiv, offset='v_as')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(oiv, 'String'), fb.dyn(fb.string('intervene'))),
          b=b.const('i32', 0), offset='v_as')
    oit = b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac))
    fb.op('JNull', reg=oit, offset='v_as')
    fb.op('JNotEq', a=b.cast(oit, 'ent.Faction'), b=cur, offset='v_as')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VK_T0), fb.dyn(fac)), offset='v_as')
    fb.op('JAlways', offset='v_ad')
    fb.label('v_as')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_T0), fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_L0), fb.dyn(fac), fb.dyn(lr))
    fb.op('JAlways', offset='v_ad')
    fb.label('v_ac')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VK_T0), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VK_L0), fb.dyn(fac))
    fb.label('v_ad')
    # the first-damage anchor (VK_T1 / VK_LS, read by the kill estimate): set the first pass an intervene on this leader sees its base
    # lower than at the intervene's start; it outlives a switch to another response on the same leader (the stored target still is
    # this one here: it is rewritten below) and goes with a different leader or a healed base
    ot3 = b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac))
    fb.op('JNull', reg=ot3, offset='v_t1x')
    fb.op('JNotEq', a=b.cast(ot3, 'ent.Faction'), b=cur, offset='v_t1x')
    ls3 = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, lsm, fac, 'v_t1n', dst=ls3)
    fb.op('Sub', dst=ls3, a=ls3, b=lr)
    fb.op('JSGte', a=ls3, b=_ratio(fb, b, 0.01), offset='v_t1n')
    fb.label('v_t1x')
    b.call('haxe.ds.ObjectMap.remove', t1m, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', lsm, fb.dyn(fac))
    for mp_ in (VK_SC, VK_SH, VK_SL, VK_SE):  # the strike samples go with the anchor (a different leader, a healed base)
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, mp_), fb.dyn(fac))
    fb.label('v_t1n')
    _ne(fb, b, resp, 'intervene', 'v_t1d')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', t1m, fb.dyn(fac)), offset='v_t1d')
    l03 = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_L0), fac, 'v_t1d', dst=l03)
    fb.op('Sub', dst=ls3, a=l03, b=lr)
    fb.op('JSLt', a=ls3, b=_ratio(fb, b, 0.01), offset='v_t1d')
    b.call('haxe.ds.ObjectMap.set', t1m, fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', lsm, fb.dyn(fac), fb.dyn(l03))
    fb.label('v_t1d')
    b.call('haxe.ds.ObjectMap.set', tpm, fb.dyn(fac), fb.dyn(t))  # the pass time the clock above measures its gap from
    # the decision id: the game second this (response, target) began, kept while it holds; the previous response for the row
    pv = fb.reg(cx.t('String'))
    fb.op('Mov', dst=pv, src=fb.string('-'))
    _map_str(fb, b, vobj, fac, pv, 'v_pv')
    fb.label('v_pv')
    did = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=did, src=b.const('i32', 0))
    _map_val(fb, b, cx, vdid, fac, 'v_dd', dst=did, typ='i32')
    fb.label('v_dd')
    fb.op('JFalse', cond=ndc, offset='v_dn')
    fb.op('Mov', dst=did, src=b.to_int(t))
    b.call('haxe.ds.ObjectMap.set', vdid, fb.dyn(fac), fb.dyn(did))
    fb.label('v_dn')
    b.call('haxe.ds.ObjectMap.set', vobj, fb.dyn(fac), fb.dyn(resp))
    b.call('haxe.ds.ObjectMap.set', vneed, fb.dyn(fac), fb.dyn(nd))
    b.call('haxe.ds.ObjectMap.set', vfb, fb.dyn(fac), fb.dyn(fbk))
    b.call('haxe.ds.ObjectMap.set', bkv, fb.dyn(fac), fb.dyn(lvl))
    fb.op('JNull', reg=tg, offset='v_tgx')
    b.call('haxe.ds.ObjectMap.set', vtgt, fb.dyn(fac), fb.dyn(tg))
    fb.op('JAlways', offset='v_tgd')
    fb.label('v_tgx')
    b.call('haxe.ds.ObjectMap.remove', vtgt, fb.dyn(fac))
    fb.label('v_tgd')
    # the SECOND racer (map `vtg2`, docs/AI-POLICY.md "Two racers"): a faction at level >= 1 whose target is one of the two racers (the
    # consensus leader `bkl`, its rival `bkrv`) also fights the other one: war, no truce, its villages denied (rules/bkill.py propose,
    # pairs.py stance, raidlaunch.py). Never the base campaign: that stays on `vtgt` (a base falls to nobody on one try, and a campaign
    # split over two bases takes neither). State, not a faction list: the racer that is not us and not our target.
    # Coalition-partner guard (refining 3f037f0 on matches 20261219-125941 g5340 and 20261219-120413 g7300): when `c2` is the rival
    # (`bkrv`) AND is publicly at war with our primary target `tg` (actively fighting #1 alongside us), do not backstab it while it
    # still strictly trails `tg` in Hegemony AND finishes strictly slower than `tg` (or has no finite finish) AND is not urgently
    # finishing (<= BK_URG_ETA). Still activates `vtg2` immediately when `c2` is at peace with `tg` (free-riding), catches/overtakes
    # `tg` in Hegemony (e.g. killplan 20261218-153731 g4730-6200), finishes at least as fast as `tg`, or enters <= BK_URG_ETA
    vt2 = _global_map(fb, b, cx, bks.V_TGT2)
    b.call('haxe.ds.ObjectMap.remove', vt2, fb.dyn(fac))
    v2r = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), sk)
    fb.op('JNull', reg=v2r, offset='v_t2r')
    v2i = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=v2i, src=v2r)
    fb.op('JEq', a=v2i, b=b.const('i32', 0), offset='v_t2d')
    fb.label('v_t2r')
    fb.op('JNull', reg=tg, offset='v_t2d')
    fb.op('JSLt', a=lvl, b=b.const('i32', 1), offset='v_t2d')
    c2 = fb.reg(cx.t('ent.Faction'))
    h2a, h2b = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    for mp_ in ('bkl', bks.RIVAL):
        nx_ = _uid('vt2n')
        fb.op('Mov', dst=c2, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mp_), sk), 'ent.Faction'))
        fb.op('JNull', reg=c2, offset=nx_)
        fb.op('JEq', a=c2, b=fac, offset=nx_)
        fb.op('JEq', a=c2, b=tg, offset=nx_)
        if mp_ == bks.RIVAL:
            ok_ = _uid('vt2k')
            fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, c2, tg), offset=ok_)
            fb.op('Mov', dst=h2a, src=b.call('ent.Faction.getResource', c2, b.const('i32', 7)))
            fb.op('Mov', dst=h2b, src=b.call('ent.Faction.getResource', tg, b.const('i32', 7)))
            fb.op('JSGte', a=h2a, b=h2b, offset=ok_)
            dv2 = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(c2))
            fb.op('JNull', reg=dv2, offset=nx_)
            fb.op('SafeCast', dst=h2a, src=dv2)
            fb.op('JSGte', a=h2a, b=b.const('f64', ETA_MAX), offset=nx_)
            fb.op('JSLte', a=h2a, b=b.const('f64', BK_URG_ETA), offset=ok_)
            dv1 = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(tg))
            fb.op('JNull', reg=dv1, offset=ok_)
            fb.op('SafeCast', dst=h2b, src=dv1)
            fb.op('JSLte', a=h2a, b=h2b, offset=ok_)
            fb.op('JAlways', offset=nx_)
            fb.label(ok_)
        b.call('haxe.ds.ObjectMap.set', vt2, fb.dyn(fac), fb.dyn(c2))
        fb.op('JAlways', offset='v_t2d')
        fb.label(nx_)
    fb.label('v_t2d')
    rev = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rev, src=q)  # the stored review time when nothing changed (q read it above)
    fb.op('JFalse', cond=chg, offset='v_rv')
    fb.op('Add', dst=rev, a=t, b=b.const('f64', VR_REVIEW))
    fb.op('JSGt', a=elr, b=b.const('f64', IMMINENT_D), offset='v_rs2')
    fb.op('Add', dst=rev, a=t, b=b.const('f64', VR_REVIEW_NEAR))
    fb.label('v_rs2')
    b.call('haxe.ds.ObjectMap.set', vrev, fb.dyn(fac), fb.dyn(rev))
    fb.label('v_rv')
    fb.op('JFalse', cond=rch, offset='v_nolvl')
    _log_ev(fb, b, cx, helpers, 'bkill', [('f', fb.get(fac, 'kind')), ('act', 'level'), ('lvl', fb.dyn(lvl)),
                                          ('why', fb.dyn(resp)), ('tgt', fb.get(cur, 'kind')), ('eta_l', el),
                                          ('eta_s', es), ('need', fb.dyn(nd)), ('fb', fb.dyn(fbk)), ('did', did)])
    fb.label('v_nolvl')
    # ---- the decision record (docs/STRATEGY-FEEDBACK.md section 5), once per new (response, target); only values the pass
    # already holds. alt = the fallback the policy names (it names no other alternative and never evaluates waiting);
    # iv = the one alternative the chain tests: intervene was `chosen`, evaluated and rejected (`rej`, the kill does not fit the
    # leader's finish) or `never` evaluated (an earlier edge decided: lead / none / accelerate); bind = the constraint that
    # decided; est = the expected effect the policy computes (kd days against the deadline elr), `none` when it has none
    # (disrupt / deny / lead: no estimate of the effect exists, that absence is the finding).
    fb.op('JFalse', cond=ndc, offset='v_nodec')
    ist, bnd, est = (fb.reg(cx.t('String')) for _ in range(3))
    fb.op('Mov', dst=ist, src=fb.string('never'))
    fb.op('Mov', dst=bnd, src=fb.string('-'))
    fb.op('Mov', dst=est, src=fb.string('none'))
    _when(fb, b, rj, 'kill', [(ist, 'rej'), (bnd, 'kill')])
    _when(fb, b, resp, 'intervene', [(ist, 'chosen'), (bnd, 'finish'), (est, 'kill')])
    _when(fb, b, resp, 'accelerate', [(bnd, 'race'), (est, 'race')])
    ob_e, tb_e, pa_age, pf_e = _emit_vdec_diag(fb, b, cx, fac, t, otg, tg, lcnt, cad, cbd)
    _log_ev(fb, b, cx, helpers, 'vdec', [('f', fb.get(fac, 'kind')), ('did', did), ('trg', fb.dyn(trg)),
                                         ('prev', fb.dyn(pv)), ('why', fb.dyn(resp)), ('lvl', fb.dyn(lvl)),
                                         ('tgt', fb.get(cur, 'kind')), ('otgt', fb.get(otg, 'kind')),
                                         ('ob', ob_e), ('tb', tb_e), ('br', br), ('cnt', lcnt),
                                         ('ad', cad), ('bd', cbd), ('pa', pa_age), ('pf', fb.get(pf_e, 'kind')),
                                         ('rl', fb.dyn(rl)), ('rs', fb.dyn(rs)),
                                         ('alt', fb.dyn(fbk)), ('iv', fb.dyn(ist)), ('bind', fb.dyn(bnd)),
                                         ('gap', fb.dyn(gap)), ('est', fb.dyn(est)), ('need', fb.dyn(nd)),
                                         ('el', el), ('es', es), ('kd', need), ('elr', elr), ('rev', rev),
                                         ('pro', fb.dyn(pro_i))])
    fb.label('v_nodec')
    # ---- the plan row, after the level is stored
    _throttle(fb, b, cx, 'vplanl', fac, VPLAN_LOG, 'v_end')
    en = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=en, src=b.const('i32', 7))
    env = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_ON), sk)
    fb.op('JNull', reg=env, offset='v_en')
    fb.op('SafeCast', dst=en, src=env)
    fb.label('v_en')
    soon = fb.reg(cx.t('ent.Faction'))
    sd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=soon, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SOON), sk),
                                      'ent.Faction'))
    fb.op('Mov', dst=sd, src=b.const('f64', ETA_MAX))
    sdv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SOON_D), sk)
    fb.op('JNull', reg=sdv, offset='v_sd')
    fb.op('SafeCast', dst=sd, src=sdv)
    fb.label('v_sd')
    # which route the nearest rival is on and what limits it (rules/choam.py `chlim`, rules/council.py `cnlim`)
    lim, sr = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    fb.op('Mov', dst=lim, src=fb.string('-'))
    fb.op('Mov', dst=sr, src=fb.string('none'))
    fb.op('JNull', reg=soon, offset='v_lim')
    _map_str(fb, b, bkrt, soon, sr, 'v_sr')
    fb.label('v_sr')
    for route, mp in (('choam', CH_LIMIT), ('gov', CN_LIMIT)):
        skip = _uid('vlm')
        _ne(fb, b, sr, route, skip)
        _map_str(fb, b, _global_map(fb, b, cx, mp), soon, lim, skip)
        fb.label(skip)
    fb.label('v_lim')
    rue = fb.reg(cx.t('i32'))  # the kill forecast is unreliable: a fresh reach post under 1
    fb.op('Mov', dst=rue, src=b.const('i32', 0))
    fb.op('JSLt', a=rcr, b=b.const('f64', 0), offset='v_ru')
    fb.op('JSGte', a=rcr, b=_ratio(fb, b, 1), offset='v_ru')
    fb.op('Mov', dst=rue, src=b.const('i32', 1))
    fb.label('v_ru')
    row = [('f', fb.get(fac, 'kind')), ('plan', fb.dyn(resp)), ('rl', fb.dyn(rl)), ('rs', fb.dyn(rs)), ('el', el),
           ('es', es), ('kd', need), ('hp%', lr), ('mode', fb.dyn(mode)), ('rej', fb.dyn(rj)),
           ('why', fb.dyn(resp)), ('lvl', fb.dyn(lvl)), ('elr', elr), ('en', fb.dyn(en)), ('need', fb.dyn(nd)),
           ('gap', fb.dyn(gap)), ('fb', fb.dyn(fbk)), ('imm', fb.dyn(imm)), ('rev', rev), ('soon', fb.get(soon, 'kind')),
           ('sd', sd), ('sr', fb.dyn(sr)), ('lim', fb.dyn(lim)), ('kr', raw), ('kl', lnd), ('rch', rcr), ('ru', fb.dyn(rue)), ('did', did), ('pro', fb.dyn(pro_i))]
    fb.op('JNull', reg=cur, offset='v_nolead')
    _log_ev(fb, b, cx, helpers, 'vplan', row[:1] + [('lead', fb.get(cur, 'kind'))] + row[1:])
    fb.op('JAlways', offset='v_end')
    fb.label('v_nolead')
    _log_ev(fb, b, cx, helpers, 'vplan', row)
    fb.label('v_end')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
