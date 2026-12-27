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

Persistence (rules/bkstate.py V_*): per faction the incumbent response (`vobj`), military target (`vtgt`), second target
(`vtg2`), and next review time (`vrev`); `need`/`fb` stay logged for compatibility without redundant `ObjectMap` stores.
External threat attribution (`thr`, `trl`, `tdl`) is captured before held-target substitution and tracked per faction for
sparse `vtrn` transition rows under a preserved `did`. A response change, a new target or a due review re-arms the review
(VR_REVIEW s, VR_REVIEW_NEAR s while the threat finish is imminent); the accelerate hysteresis holds until it.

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
from rules.chbudget import require_funded_block
from rules.thresholds import KILL_DAYS_DIV, VP_LIVE_MIN, VP_REARM_S, VP_YIELD_MIN
from rules.vplan_eval import (  # noqa: F401  re-exported for callers & unit tests
    NH_INTERVENE_ENTER, NH_INTERVENE_HOLD, VK_EH, VK_EJ, VK_EJ_MAPS, VK_EO, VK_ER, VK_ET, VK_GOV_JUMP_D,
    VT_PRO, VT_RT, VT_THR, _emit_travel_d, _map_str, _ne, _when, clear_ej, emit_ej_bound, emit_ej_record,
    emit_nh_intervene_ok, emit_obs_deadline, emit_tgt2_and_trn,
)
from rules.vproact import (  # noqa: F401  re-exported for callers & unit tests
    PROACTIVE_DMG_HOLD_HP, PROACTIVE_KEEP, PROACTIVE_KEEP_DMG, PROACTIVE_MIN_STRUCTS, PROACTIVE_STALL_HP,
    PROACTIVE_STALL_T, PROACTIVE_START, _emit_vdec_diag, _own_combat_count, _proactive_target,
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
VP_RACE_IMMINENT_D = 25.0       # days: own ETA `es` must be <= this before `accelerate` can interrupt an active Phase-1/2 campaign on `cur`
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
VK_UNR_B = 'vkub'    # faction -> base entity last rejected from `mode=press` for sustained Phase-0 zero reach (`rcr == 0`)
VK_UNR_T = 'vkut'    # faction -> game time of that unreachable `press` rejection (cooldown `VP_PRESS_UNREACH_CD`)
VP_PRESS_UNREACH_T = 30.0    # s: continuous Phase-0 zero-reach (`REACH_S`) before `mode=press` drops to `disrupt`
VP_PRESS_UNREACH_CD = 300.0  # s: cooldown before re-probing `mode=press` on the same undamaged unreachable base
# VK_EJ / VK_ET / VK_EH / VK_EO / VK_ER are defined in rules/vplan_eval.py (keyed by opponent + route)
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
    vobj, vtgt, vrev = (_global_map(fb, b, cx, n) for n in (bks.V_RESP, bks.V_TGT, bks.V_REV))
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
    # External threat attribution (captured after leader/rival selection and before held-target substitution;
    # cleared for self-only, voluntary, and domination-only plans) + next-result kind at the choosing branch.
    thr = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=thr)
    trl, nrk = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    fb.op('Mov', dst=trl, src=fb.string('none'))
    fb.op('Mov', dst=nrk, src=fb.string('-'))
    tdl = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tdl, src=b.const('f64', ETA_MAX))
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
    emit_obs_deadline(fb, b, cx, st, rl, t, elr)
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
    fb.op('Mov', dst=thr, src=cur)
    fb.op('Mov', dst=trl, src=rl)
    fb.op('Mov', dst=tdl, src=elr)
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
    for m_ in (VK_FLOOR, VK_FLOORL):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, m_), fb.dyn(fac))
    clear_ej(fb, b, cx, fac)
    fb.label('v_nfl')
    held = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=held, value=False)
    rvv = b.call('haxe.ds.ObjectMap.get', vrev, fb.dyn(fac))
    fb.op('JNull', reg=rvv, offset='v_hd')
    fb.op('SafeCast', dst=q, src=rvv)
    fb.op('JSGte', a=t, b=q, offset='v_hd')
    fb.op('Bool', dst=held, value=True)
    fb.label('v_hd')
    # ---- incumbent campaign preservation (VP_CLOSE <= 0.55 or active Phase-1/2 campaign) BEFORE `accelerate`:
    # protects an active base kill (same target or another target) against 1-tick ETA jitter (`br='race'`) and
    # target-switching; active same-target Phase-1 muster and pre-strike Phase-2 approach (`otg2 == cur`, bound
    # `CAMP_BASE == obe2`) suppress `accelerate` unless our own finish is imminent (`es <= VP_RACE_IMMINENT_D`).
    ldr = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=ldr, src=cur)
    clo = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=clo, value=False)
    ph2h = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ph2h, value=False)
    ph1h = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ph1h, value=False)
    no_race = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=no_race, value=False)
    ovr = b.call('haxe.ds.ObjectMap.get', vobj, fb.dyn(fac))
    fb.op('JNull', reg=ovr, offset='v_nc')
    _ne(fb, b, b.cast(ovr, 'String'), 'intervene', 'v_nc')
    otg2 = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=otg2, src=b.cast(b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac)), 'ent.Faction'))
    fb.op('JNull', reg=otg2, offset='v_nc')
    fb.op('JEq', a=otg2, b=fac, offset='v_nc')
    obe2 = bks.camp_base(fb, b, cx, fac, otg2, 'v_nc')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, otg2), offset='v_nc')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', obe2), offset='v_nc')
    fb.op('Mov', dst=q, src=b.call('ent.Entity.get_lifeRatio', obe2))
    fb.op('JSGt', a=q, b=_ratio(fb, b, VP_CLOSE), offset='v_ph2')
    fb.op('Mul', dst=q, a=q, b=_ratio(fb, b, VP_FULL_D * VP_KEEP))
    fb.op('JSLte', a=q, b=elr, offset='v_keep_nr')
    fb.label('v_ph2')
    ob2_own = b.call('ent.Entity.get_owner', obe2)
    fb.op('JNull', reg=ob2_own, offset='v_ph2_o')
    fb.op('JNotEq', a=ob2_own, b=otg2, offset='v_nc')
    fb.label('v_ph2_o')
    ph2v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(obe2))
    fb.op('JNull', reg=ph2v, offset='v_nc')
    ph2i = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ph2i, src=ph2v)
    fb.op('JEq', a=ph2i, b=b.const('i32', 2), offset='v_ph2_go')
    fb.op('JNotEq', a=ph2i, b=b.const('i32', 1), offset='v_nc')
    # Active Phase-1 muster (`CAMP_BASE == obe2`, fresh `PM_POST > 0` for `obe2`): on the same target (`otg2 == cur`)
    # suppress non-imminent `accelerate` jitter (`v_nr_chk`); on a different target (`otg2 != cur`) hold against
    # unscheduled `rl == 'gov'` (`CN_LIMIT == 'charter'`, `elr > VP_ACTIVE_STRIKE_HOLD_D`) or a farther non-imminent leader.
    cb1v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAMP_BASE), fb.dyn(fac))
    fb.op('JNull', reg=cb1v, offset='v_nc')
    fb.op('JNotEq', a=b.cast(cb1v, 'ent.Entity'), b=obe2, offset='v_nc')
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.P_POST_B), fb.dyn(fac)),
          b=fb.dyn(obe2), offset='v_nc')
    p1q = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, bks.P_POST_T), fac, t, 'v_nc', dst=p1q)
    fb.op('JSGt', a=p1q, b=b.const('f64', bks.BC_D_FRESH), offset='v_nc')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PM_POST), fac, 'v_nc', dst=p1q)
    fb.op('JSLte', a=p1q, b=b.const('f64', 0), offset='v_nc')
    fb.op('JEq', a=otg2, b=cur, offset='v_nr_chk')
    _ne(fb, b, rl, 'gov', 'v_ph1_d')
    fb.op('JSLte', a=elr, b=b.const('f64', VP_ACTIVE_STRIKE_HOLD_D), offset='v_nc')
    p1l = fb.reg(cx.t('String'))
    _map_str(fb, b, _global_map(fb, b, cx, CN_LIMIT), ldr, p1l, 'v_ph1_d')
    _ne(fb, b, p1l, 'charter', 'v_ph1_d')
    fb.op('JAlways', offset='v_ph1_ok')
    fb.label('v_ph1_d')
    fb.op('JSLt', a=elr, b=b.const('f64', VP_STRIKE_HOLD_D), offset='v_nc')
    p1m = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=p1m, offset='v_nc')
    p1c = b.call('ent.Faction.get_mainBase', cur)
    fb.op('JNull', reg=p1c, offset='v_nc')
    p1me, p1ce = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=p1me, src=p1m)
    fb.op('Mov', dst=p1ce, src=p1c)
    fb.op('JSGte', a=b.call('ent.Entity.getDistTo', p1me, obe2),
          b=b.call('ent.Entity.getDistTo', p1me, p1ce), offset='v_nc')
    fb.label('v_ph1_ok')
    fb.op('Bool', dst=ph2h, value=True)
    fb.op('Bool', dst=ph1h, value=True)
    fb.op('JAlways', offset='v_keep')
    fb.label('v_ph2_go')
    cb2v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAMP_BASE), fb.dyn(fac))
    fb.op('JNull', reg=cb2v, offset='v_ph2_pre')
    fb.op('JNotEq', a=b.cast(cb2v, 'ent.Entity'), b=obe2, offset='v_ph2_pre')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(obe2)), offset='v_ph2_own_pre')
    fb.op('JEq', a=otg2, b=cur, offset='v_nr_only')
    fb.op('JSLte', a=elr, b=b.const('f64', VP_ACTIVE_STRIKE_HOLD_D), offset='v_nc')
    fb.op('Bool', dst=ph2h, value=True)
    fb.op('JAlways', offset='v_keep_nr')
    fb.label('v_ph2_own_pre')
    fb.op('JEq', a=otg2, b=cur, offset='v_nr_chk')
    fb.label('v_ph2_pre')
    fb.op('JEq', a=otg2, b=cur, offset='v_nc')
    fb.op('JSLt', a=elr, b=b.const('f64', VP_STRIKE_HOLD_D), offset='v_nc')
    fb.op('Bool', dst=ph2h, value=True)
    fb.op('JAlways', offset='v_keep')
    fb.label('v_keep_nr')
    fb.op('Bool', dst=no_race, value=True)
    fb.op('JEq', a=otg2, b=cur, offset='v_nc')
    fb.label('v_keep')
    fb.op('Mov', dst=cur, src=otg2)
    fb.op('Bool', dst=clo, value=True)
    fb.op('Mov', dst=inc, src=fb.string('intervene'))
    fb.op('Mov', dst=br, src=fb.string('close'))
    fb.op('JFalse', cond=ph2h, offset='v_nc')
    fb.op('Mov', dst=br, src=fb.string('ph2'))
    fb.op('JFalse', cond=ph1h, offset='v_nc')
    fb.op('Mov', dst=br, src=fb.string('ph1'))
    fb.op('JAlways', offset='v_nc')
    fb.label('v_nr_chk')
    fb.op('JSLte', a=es, b=b.const('f64', VP_RACE_IMMINENT_D), offset='v_nc')
    fb.label('v_nr_only')
    fb.op('Bool', dst=no_race, value=True)
    fb.label('v_nc')
    fb.op('JTrue', cond=proact, offset='v_nrace')
    fb.op('JTrue', cond=no_race, offset='v_nrace')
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
    fb.op('Mov', dst=cur, src=ldr)
    fb.op('Mov', dst=resp, src=fb.string('accelerate'))
    fb.op('Mov', dst=br, src=fb.string('race'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_nrace')
    # ---- a rejected kill's finish bounds a later reading (VK_EJ), keyed by `(ldr, rl)` (rules/vplan_eval.py):
    # same-route Hegemony churn stays bounded until the leader loses Hegemony, while any opponent or route change
    # (e.g. heg -> choam / gov) clears the stale rejection immediately so it never blocks an urgent CHOAM/Political response.
    fb.op('JTrue', cond=proact, offset='v_efn')
    _ne(fb, b, inc, 'intervene', 'v_ef')
    fb.op('JAlways', offset='v_efn')
    fb.label('v_ef')
    emit_ej_bound(fb, b, cx, st, fac, ldr, rl, t, elr, 'v_efn')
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
    # else after the remaining campaign re-arm from PHASE_T[cbe] (floored at VP_ASM_MIN_D), and never past the whole remaining kill `raw`
    fb.op('Mov', dst=lnd, src=_ratio(fb, b, VP_REARM_D))
    fb.op('JNotEq', a=cpi, b=b.const('i32', 2), offset='v_rarm')
    dvr = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_DUE), fb.dyn(cbe))
    fb.op('JNull', reg=dvr, offset='v_rarm')
    fb.op('SafeCast', dst=lnd, src=dvr)
    fb.op('Sub', dst=lnd, a=lnd, b=t)
    fb.op('SDiv', dst=lnd, a=lnd, b=b.const('f64', DAY))
    fb.op('JSGte', a=lnd, b=b.const('f64', 0), offset='v_lndc')
    fb.op('Sub', dst=lnd, a=b.const('f64', 0), b=lnd)
    fb.op('JAlways', offset='v_lndc')
    fb.label('v_rarm')
    ptv2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE_T), fb.dyn(cbe))
    fb.op('JNull', reg=ptv2, offset='v_lndc')
    fb.op('SafeCast', dst=pex, src=ptv2)
    fb.op('Sub', dst=pex, a=t, b=pex)
    fb.op('SDiv', dst=pex, a=pex, b=b.const('f64', DAY))
    fb.op('JSLte', a=pex, b=b.const('f64', 0), offset='v_lndc')
    fb.op('Sub', dst=lnd, a=lnd, b=pex)
    fb.op('JSGte', a=lnd, b=_ratio(fb, b, VP_ASM_MIN_D), offset='v_lndc')
    fb.op('Mov', dst=lnd, src=_ratio(fb, b, VP_ASM_MIN_D))
    fb.label('v_lndc')
    fb.op('JSLte', a=lnd, b=raw, offset='v_run')
    fb.op('Mov', dst=lnd, src=raw)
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
    _emit_travel_d(fb, b, cx, fac, cbe, trv, VP_ASM_MIN_D, VP_ASM_D)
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
    # ---- validated campaign reach (bks.read_reach: freshness + exact bound base + CAMP_GEN; no post / stale / rebound = unknown -1)
    bks.read_reach(fb, b, cx, fac, be, t, 'v_rcd', dst=rcr)
    fb.label('v_rcd')
    fb.op('JFalse', cond=proact, offset='v_nfpro')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac))
    fb.op('Mov', dst=nrk, src=fb.string('vol'))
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
    fb.op('Mov', dst=nrk, src=fb.string('kill'))
    fb.op('JFalse', cond=clo, offset='v_fkd')
    fb.op('Mov', dst=nrk, src=fb.string('hold'))
    fb.label('v_fkd')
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
    fb.op('Mov', dst=nrk, src=fb.string('sole'))
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_prs_m')
    # ---- the whole kill does not fit: check next-strike `press` (hegemony always; CHOAM/Governor via single `nh_ok`
    # readiness + incumbent continuity check in rules/vplan_eval.py, avoiding 4/5/4/5 -> lvl 1/2/1/2 churn).
    pcnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pcnt, src=b.const('i32', 0))
    nh_ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=nh_ok, value=False)
    _ne(fb, b, rl, 'heg', 'v_prs_nh')
    fb.op('JAlways', offset='v_prs_go')
    fb.label('v_prs_nh')
    # Skip forcing level-2 `intervene` on `rl == 'gov'` when Governor charter is not scheduled (`CN_LIMIT == 'charter'`)
    # and `elr > VP_ACTIVE_STRIKE_HOLD_D`, UNLESS `ldr` also has an active CHOAM or Hegemony threat (no gov<->choam churn).
    _ne(fb, b, rl, 'gov', 'v_prs_nh2')
    fb.op('JSLte', a=elr, b=b.const('f64', VP_ACTIVE_STRIKE_HOLD_D), offset='v_prs_nh2')
    gcl = fb.reg(cx.t('String'))
    _map_str(fb, b, _global_map(fb, b, cx, CN_LIMIT), ldr, gcl, 'v_prs_nh2')
    _ne(fb, b, gcl, 'charter', 'v_prs_nh2')
    fb.op('Add', dst=ob, a=elr, b=b.const('f64', 20.0))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.ROUTE_CHOAM), ldr, 'v_gchk_sh', dst=xs)
    fb.op('JSGte', a=xs, b=b.const('f64', 900.0), offset='v_gchk_sh')
    fb.op('JSLte', a=xs, b=ob, offset='v_prs_nh2')
    fb.label('v_gchk_sh')
    fb.op('JNull', reg=rrawv, offset='v_gchk_cm')
    gbit = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=gbit, src=rrawv)
    fb.op('And', dst=gbit, a=gbit, b=b.const('i32', 2))
    fb.op('JEq', a=gbit, b=b.const('i32', 0), offset='v_gchk_heg')
    fb.label('v_gchk_cm')
    gmkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=gmkt, offset='v_gchk_heg')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', gmkt), offset='v_gchk_heg')
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', gmkt, ldr), offset='v_gchk_heg')
    fb.op('JSGte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', gmkt, ldr),
          b=_ratio(fb, b, 0.28), offset='v_prs_nh2')
    fb.label('v_gchk_heg')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.ROUTE_HEG), ldr, 'v_rjt', dst=xs)
    fb.op('JSGte', a=xs, b=b.const('f64', 900.0), offset='v_rjt')
    fb.op('JSLte', a=xs, b=ob, offset='v_prs_nh2')
    fb.op('JAlways', offset='v_rjt')
    fb.label('v_prs_nh2')
    emit_nh_intervene_ok(fb, b, cx, fac, cur, rl, inc, lr, vtgt, pcnt, nh_ok)
    fb.op('JFalse', cond=nh_ok, offset='v_rjt')
    fb.label('v_prs_go')
    fb.op('JSLte', a=raw, b=b.const('f64', 0), offset='v_rjt')
    fb.op('SDiv', dst=xs, a=need, b=raw)
    fb.op('Mul', dst=xs, a=xs, b=lnd)  # the days the next strike needs, with the plan's own factor
    fb.op('JSGt', a=xs, b=elr, offset='v_rjt')
    # Hegemony `press` reach gate: do not lock in level-2 `intervene` with 0 reachable power (`rcr == 0`, `Pm == 0`)
    # in Phase 0; drop to `disrupt` (lvl 1) after `VP_PRESS_UNREACH_T` with cooldown `VP_PRESS_UNREACH_CD` on the
    # same undamaged base (breaks immediately on damage <= VP_DAMAGED, positive reach, or target/base change).
    _ne(fb, b, rl, 'heg', 'v_prs_rok')
    fb.op('JTrue', cond=clo, offset='v_prs_rok')
    fb.op('JTrue', cond=liv, offset='v_prs_rok')
    fb.op('JNull', reg=be, offset='v_prs_rok')
    unrb, unrt = _global_map(fb, b, cx, VK_UNR_B), _global_map(fb, b, cx, VK_UNR_T)
    fb.op('JSLt', a=rcr, b=b.const('f64', 0), offset='v_prs_unk')
    fb.op('JSGt', a=rcr, b=b.const('f64', 0), offset='v_prs_clr')
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.P_POST_B), fb.dyn(fac)),
          b=fb.dyn(be), offset='v_prs_rs')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.P_POST_T), fac, t, 'v_prs_rs', dst=ob)
    fb.op('JSGt', a=ob, b=b.const('f64', bks.BC_D_FRESH), offset='v_prs_rs')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PM_POST), fac, 'v_prs_rs', dst=ob)
    fb.op('JSGt', a=ob, b=b.const('f64', 0), offset='v_prs_clr')
    fb.label('v_prs_rs')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.REACH_S), fac, t, 'v_prs_rok', dst=ob)
    fb.op('JSLt', a=ob, b=b.const('f64', VP_PRESS_UNREACH_T), offset='v_prs_rok')
    b.call('haxe.ds.ObjectMap.set', unrb, fb.dyn(fac), fb.dyn(be))
    b.call('haxe.ds.ObjectMap.set', unrt, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset='v_rjt')
    fb.label('v_prs_unk')
    fb.op('JSLte', a=lr, b=_ratio(fb, b, VP_DAMAGED), offset='v_prs_clr')
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', unrb, fb.dyn(fac)), b=fb.dyn(be), offset='v_prs_clr')
    _age(fb, b, cx, unrt, fac, t, 'v_prs_clr', dst=ob)
    fb.op('JSLt', a=ob, b=b.const('f64', 0), offset='v_prs_clr')
    fb.op('JSLt', a=ob, b=b.const('f64', VP_PRESS_UNREACH_CD), offset='v_rjt')
    fb.label('v_prs_clr')
    b.call('haxe.ds.ObjectMap.remove', unrb, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', unrt, fb.dyn(fac))
    fb.label('v_prs_rok')
    fb.op('Sub', dst=xs, a=elr, b=xs)
    fb.op('Mul', dst=xs, a=xs, b=b.const('f64', DAY))
    fb.op('Add', dst=xs, a=xs, b=t)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac), fb.dyn(xs))  # the kit wait ends when the next strike would not land
    fb.op('Mov', dst=nrk, src=fb.string('hold'))
    fb.op('JTrue', cond=clo, offset='v_prm')
    fb.op('JTrue', cond=liv, offset='v_prm')
    fb.op('Mov', dst=mode, src=fb.string('press'))
    fb.op('Mov', dst=nrk, src=fb.string('press'))
    fb.label('v_prm')
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_rjt')
    # a strike on the base (or its Cease Fire, or one that has taken nothing yet) is not rejected by a cadence: the incumbent holds until
    # the strike's own end (spent / abort / bad trade: a regroup), then the plan is priced again, from the last cycle's pace
    fb.op('JTrue', cond=ph2h, offset='v_rjh')
    fb.op('JFalse', cond=nrj, offset='v_rjl')
    fb.label('v_rjh')
    _ne(fb, b, inc, 'intervene', 'v_rjl')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac), fb.dyn(t))  # no idle slack to give the kit wait
    fb.op('Mov', dst=nrk, src=fb.string('hold'))
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_rjl')
    # Preserved 96729d5 last-chance CHOAM/Governor action when already targeting the deadline rival (`not clo`) and `nh_ok`.
    fb.op('JTrue', cond=clo, offset='v_rej')
    fb.op('JTrue', cond=nh_ok, offset='v_nhg_iv')
    fb.label('v_rej')
    emit_ej_record(fb, b, cx, st, fac, ldr, rl, t, elr)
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
    fb.op('Mov', dst=rcr, src=b.const('f64', -1))
    fb.op('JSGte', a=pcnt, b=b.const('i32', NH_INTERVENE_ENTER), offset='v_nrs')
    fb.op('Bool', dst=nh_ok, value=False)
    fb.label('v_nrs')
    _ne(fb, b, rl, 'heg', 'v_nhg')
    fb.op('Mov', dst=resp, src=fb.string('disrupt'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_nhg')
    fb.op('JFalse', cond=nh_ok, offset='v_nhg_lo')
    fb.label('v_nhg_iv')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac), fb.dyn(t))
    fb.op('Mov', dst=mode, src=fb.string('press'))
    fb.op('Mov', dst=rj, src=fb.string('-'))
    fb.op('Mov', dst=nrk, src=fb.string('late'))
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_nhg_lo')
    # a CHOAM leader whose finish is limited by Solari: the war on its villages (devastated: -50% production) is the one
    # counter that acts on that limit (a buy cannot dilute it; shares do not move with a war). Another limit: deny.
    _ne(fb, b, rl, 'choam', 'v_deny')
    _map_str(fb, b, _global_map(fb, b, cx, CH_LIMIT), cur, cl, 'v_cl')
    fb.label('v_cl')
    _ne(fb, b, cl, 'money', 'v_deny')
    # A full block must fit our own quote and uncommitted cash.
    require_funded_block(fb, b, cx, st, fac, cur, t, 'v_war')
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
    clear_ej(fb, b, cx, fac)
    fb.op('JAlways', offset='v_kfk')
    fb.label('v_kfx')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.KILL_FIT), fb.dyn(fac))
    _ne(fb, b, rj, 'kill', 'v_kfr')  # the floor lives while the kill stays rejected (disrupt, or deny for another route's leader); any other pass forgets it
    fb.op('JAlways', offset='v_kfs')
    fb.label('v_kfr')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VK_FLOOR), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VK_FLOORL), fb.dyn(fac))
    clear_ej(fb, b, cx, fac)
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
    require_funded_block(fb, b, cx, st, fac, cur, t, 'v_gb')
    fb.op('Mov', dst=gap, src=fb.string('-'))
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
    b.call('haxe.ds.ObjectMap.set', bkv, fb.dyn(fac), fb.dyn(lvl))
    fb.op('JNull', reg=tg, offset='v_tgx')
    b.call('haxe.ds.ObjectMap.set', vtgt, fb.dyn(fac), fb.dyn(tg))
    fb.op('JAlways', offset='v_tgd')
    fb.label('v_tgx')
    b.call('haxe.ds.ObjectMap.remove', vtgt, fb.dyn(fac))
    fb.label('v_tgd')
    # Second target `V_TGT2` (with explicit add/clear reason `t2r`) + sparse `vtrn` transition under preserved `did`.
    nt2, t2r = emit_tgt2_and_trn(fb, b, cx, helpers, st, sk, fac, tg, cur, thr, trl, tdl, resp, lvl, pro_i, ndc, did,
                                 nrk, bkd)
    rev = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rev, src=q)  # the stored review time when nothing changed (q read it above)
    fb.op('JFalse', cond=chg, offset='v_rv')
    fb.op('Add', dst=rev, a=t, b=b.const('f64', VR_REVIEW))
    fb.op('JSGt', a=tdl, b=b.const('f64', IMMINENT_D), offset='v_rs2')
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
                                         ('thr', fb.get(thr, 'kind')), ('trl', fb.dyn(trl)), ('tdl', tdl),
                                         ('t2', fb.get(nt2, 'kind')), ('t2r', fb.dyn(t2r)), ('res', fb.dyn(nrk)),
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
           ('sd', sd), ('sr', fb.dyn(sr)), ('lim', fb.dyn(lim)), ('kr', raw), ('kl', lnd), ('rch', rcr), ('ru', fb.dyn(rue)),
           ('did', did), ('pro', fb.dyn(pro_i)), ('thr', fb.get(thr, 'kind')), ('trl', fb.dyn(trl)), ('tdl', tdl),
           ('t2', fb.get(nt2, 'kind')), ('t2r', fb.dyn(t2r)), ('res', fb.dyn(nrk))]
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
