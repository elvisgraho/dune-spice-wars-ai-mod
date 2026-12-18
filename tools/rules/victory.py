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
- lead        we are the leader: our own route. No military level.
- accelerate  es <= el x SELF_RACE x LVL_ENTER to start (a clear lead), kept while es <= el x SELF_RACE (x LVL_HYST until the review):
              we race, we do not join a coalition. The one
              edge: the old bkill race edge (1.25) and the old vplan accelerate edge (x1.1) disagreed, so a leader at 10
              days and us at 12 logged `deny` at level 0 while a fresh base was open; the two are one function now.
- intervene   the base kill ends before the leader's real finish (below), level 2.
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
campaign already runs. A running campaign's own progress (life ratio taken off since its intervene began, once it ran VP_OBS_D
days, `VK_T0` / `VK_L0`) replaces the prior for the main base when it is faster. Healing is not read (seen once in 3 matches).
- fresh   no campaign runs and the base is whole (lr > VP_DAMAGED): raw x VP_SAFE.
- finish  the base is damaged (lr <= VP_DAMAGED): the same formula (the remaining hp only through lr), label only.
- run     our response already is intervene on this leader: (raw without assembly) x VP_KEEP, below the start edge, so
          deadline jitter does not downgrade and relaunch it.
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
VPLAN_LOG s. `plan` and `why` are both the response. The campaign pace constants are read from three finished matches, none of
which killed a base (comment at VP_BASE_HP): a whole base is about 527 days of a go at its measured pace, so a fresh intervene
needs a leader finish far past the hegemony / CHOAM / governor finishes seen so far until the campaign is faster. Fails safe: in the trap."""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules import bkstate as bks
from rules.bkstate import BK_T, DAY, ETA_MAX, IMMINENT_D
from rules.thresholds import KILL_DAYS_DIV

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
# The days a base kill takes (docs/AI-POLICY.md "Victory planner"): VP_ASM_D (assembly + travel) + the base hp / the hp a campaign
# really takes off per day. Sources: matches 20261216-141526 / -152618 / -175800 (`bcamp bcp` rows: `life` of the campaign base,
# `n80`; `kstrike` / `kitend` rows bound each faction's go; no base died in any of them, healing seen once, +54 hp/s from d240 in
# 175800 after 26 days without damage). hp/s WHILE the base loses hp: 23 / 24 / 12 (the best, 175800: 14671 hp in 21.3 days of
# dropping); duty = days the base loses hp / days from the first strike to the last go's end: 11% / 5% / 1% (189 / 123 / 135
# days). The old 35 days read 152618's one 66 s window (38 hp/s) as if it never paused.
VP_BASE_HP = 40000   # a main base's hp (REVERSING "Base death"); a Corrino base has 30000: VP_EXTRA of one
VP_EXTRA = 0.75      # an additional active main base of the leader (Corrino has up to 2): its hp as a share of VP_BASE_HP
VP_HPS = 23          # hp/s a go takes off while it hits (175800's go windows)
VP_DUTY = 0.11       # the share of a go's days it hits (175800); a go pauses to regroup, refill and wait for the kit
VP_ASM_D = 11 / KILL_DAYS_DIV  # days from the decision to the first strike: median of 11 / 6 / 10 / 40 / 41 (the five first strikes of the 3 matches); the test lever divides it too (else a fresh kd stays >= 11 x VP_SAFE)
VP_OBS_D = 10        # days a running campaign must have run before its own measured rate may replace the prior
VP_FULL_D = VP_BASE_HP / (VP_HPS * DAY * VP_DUTY) / KILL_DAYS_DIV  # days of one whole base (527; a scenario's test lever divides it)
VP_CLOSE = 0.25      # a leader's base at or below this life ratio is a kill close to done: it outranks switching to a new consensus leader
                     # while the remaining kill (prior pace x VP_KEEP) still ends before that leader's real finish. A guess: no archive base fell
                     # under 0.66, so it has never fired; docs/AI-POLICY.md "Campaign target" (kill close)
VK_RAW = 'vkdy'      # faction -> the kill days it needs now, without the safety / keep factors (rules/research.py reads it)
VK_T0 = 'vkt0'       # faction -> game time its intervene started on this leader (the observed progress is measured from here)
VK_L0 = 'vkl0'       # faction -> the leader's main base life ratio at that time
VP_SAFE = 1.25   # a kill that starts must end before the leader's win with this margin
VP_KEEP = 0.8     # a running campaign continues while the remaining kill x this still fits (hysteresis below VP_SAFE)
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
    # ---- the numbers (padded ETAs for the ratio, the leader's real finish for the deadline)
    cur = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=cur, src=b.cast(b.call('haxe.ds.ObjectMap.get', bkl, sk), 'ent.Faction'))
    el, es, elr, lr, need, q = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Mov', dst=el, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=es, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=elr, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=lr, src=_ratio(fb, b, 1))
    fb.op('Mov', dst=need, src=_ratio(fb, b, (VP_FULL_D + VP_ASM_D) * VP_SAFE))
    raw, dd, xs, ob = (fb.reg(cx.t('f64')) for _ in range(4))  # the kill days (raw: before the factors), their damage part, scratch
    fb.op('Mov', dst=raw, src=b.const('f64', 0))
    resp, rl, rs, rj, mode, nd, fbk, gap, cl = (fb.reg(cx.t('String')) for _ in range(9))
    for r_, s_ in ((resp, 'none'), (rl, 'none'), (rs, 'none'), (rj, '-'), (mode, '-'), (nd, '-'), (fbk, '-'), (gap, '-'),
                   (cl, '-')):
        fb.op('Mov', dst=r_, src=fb.string(s_))
    imm = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=imm, src=b.const('i32', 0))
    rcr = fb.reg(cx.t('f64'))  # logged `rch`: the campaign's posted reach (-1: not read)
    fb.op('Mov', dst=rcr, src=b.const('f64', -1))
    fb.op('JNull', reg=cur, offset='v_set')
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
    fb.op('Null', dst=cur)
    fb.op('JAlways', offset='v_set')
    fb.label('v_lead')
    fb.op('Mov', dst=resp, src=fb.string('lead'))
    fb.op('JEq', a=cur, b=fac, offset='v_set')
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
    held = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=held, value=False)
    rvv = b.call('haxe.ds.ObjectMap.get', vrev, fb.dyn(fac))
    fb.op('JNull', reg=rvv, offset='v_hd')
    fb.op('SafeCast', dst=q, src=rvv)
    fb.op('JSGte', a=t, b=q, offset='v_hd')
    fb.op('Bool', dst=held, value=True)
    fb.label('v_hd')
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
    ovr = b.call('haxe.ds.ObjectMap.get', vobj, fb.dyn(fac))
    fb.op('JNull', reg=ovr, offset='v_nc')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(ovr, 'String'), fb.dyn(fb.string('intervene'))), b=b.const('i32', 0),
          offset='v_nc')
    otg2 = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=otg2, src=b.cast(b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac)), 'ent.Faction'))
    fb.op('JNull', reg=otg2, offset='v_nc')
    fb.op('JEq', a=otg2, b=cur, offset='v_nc')
    fb.op('JEq', a=otg2, b=fac, offset='v_nc')
    obe2 = b.call('ent.Faction.get_mainBase', otg2)
    fb.op('JNull', reg=obe2, offset='v_nc')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, otg2), offset='v_nc')
    fb.op('Mov', dst=q, src=b.call('ent.Entity.get_lifeRatio', obe2))
    fb.op('JSGt', a=q, b=_ratio(fb, b, VP_CLOSE), offset='v_nc')
    fb.op('Mul', dst=q, a=q, b=_ratio(fb, b, VP_FULL_D * VP_KEEP))
    fb.op('JSGt', a=q, b=elr, offset='v_nc')
    fb.op('Mov', dst=cur, src=otg2)
    fb.op('Bool', dst=clo, value=True)
    fb.op('Mov', dst=inc, src=fb.string('intervene'))
    fb.label('v_nc')
    # ---- intervene: the kill days still needed against the leader's real finish
    be = bks.camp_base(fb, b, cx, fac, cur, 'v_lr')  # the base our campaign is bound to (a Corrino base that is not its first)
    fb.op('Mov', dst=lr, src=b.call('ent.Entity.get_lifeRatio', be))
    fb.label('v_lr')
    # the damage days left of the main base at the prior rate; a running campaign's own progress since it started (life ratio
    # lost per day) replaces it when it is faster than the prior
    fb.op('Mul', dst=dd, a=lr, b=_ratio(fb, b, VP_FULL_D))
    _ne(fb, b, inc, 'intervene', 'v_nobs')
    fb.op('Mov', dst=xs, src=b.const('f64', 0))
    fb.op('Mov', dst=ob, src=b.const('f64', 0))
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_T0), fac, 'v_nobs', xs)
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_L0), fac, 'v_nobs', ob)
    fb.op('Sub', dst=xs, a=t, b=xs)
    fb.op('SDiv', dst=xs, a=xs, b=b.const('f64', DAY))  # days it has run
    fb.op('JSLt', a=xs, b=b.const('f64', VP_OBS_D), offset='v_nobs')
    fb.op('Sub', dst=ob, a=ob, b=lr)  # the life ratio it took off
    fb.op('JSLt', a=ob, b=_ratio(fb, b, 0.01), offset='v_nobs')
    fb.op('Mul', dst=xs, a=xs, b=lr)
    fb.op('SDiv', dst=xs, a=xs, b=ob)  # the main base's days left at that pace
    fb.op('JSGte', a=xs, b=dd, offset='v_nobs')
    fb.op('Mov', dst=dd, src=xs)
    fb.label('v_nobs')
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
    cph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cbe))
    fb.op('JNull', reg=cph, offset='v_att')
    cpi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=cpi, src=cph)
    fb.op('JEq', a=cpi, b=b.const('i32', 0), offset='v_att')
    fb.op('Mov', dst=mode, src=fb.string('run'))
    fb.op('Mov', dst=raw, src=dd)  # assembled already
    fb.op('Mul', dst=need, a=dd, b=_ratio(fb, b, VP_KEEP))
    fb.op('JAlways', offset='v_need')
    fb.label('v_att')  # held, still assembling: the keep factor stays (no relaunch on jitter), the assembly days count
    fb.op('Add', dst=raw, a=dd, b=_ratio(fb, b, VP_ASM_D))
    fb.op('Mul', dst=need, a=raw, b=_ratio(fb, b, VP_KEEP))
    fb.op('Mov', dst=mode, src=fb.string('asm'))
    fb.op('JAlways', offset='v_need')
    fb.label('v_nrun')
    fb.op('Add', dst=raw, a=dd, b=_ratio(fb, b, VP_ASM_D))  # a campaign that starts assembles first
    fb.op('Mul', dst=need, a=raw, b=_ratio(fb, b, VP_SAFE))
    fb.op('Mov', dst=mode, src=fb.string('fresh'))
    fb.op('JSGt', a=lr, b=_ratio(fb, b, VP_DAMAGED), offset='v_need')
    fb.op('Mov', dst=mode, src=fb.string('finish'))
    fb.label('v_need')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_RAW), fb.dyn(fac), fb.dyn(raw))
    fb.op('JFalse', cond=clo, offset='v_ncm')
    fb.op('Mov', dst=mode, src=fb.string('close'))
    fb.label('v_ncm')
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
    fb.op('JSGt', a=need, b=elr, offset='v_rej')
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_rej')
    fb.op('Mov', dst=rj, src=fb.string('kill'))
    fb.label('v_rej2')
    fb.op('JFalse', cond=clo, offset='v_nrs')  # a close kill that does not fit: the plan is about the consensus leader again
    fb.op('Mov', dst=cur, src=ldr)
    fb.op('Bool', dst=clo, value=False)
    fb.label('v_nrs')
    _ne(fb, b, rl, 'heg', 'v_nhg')
    fb.op('Mov', dst=resp, src=fb.string('disrupt'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_nhg')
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
    lvl = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=lvl, src=b.const('i32', 0))
    for name, n in LEVEL.items():
        skip = _uid('vlv')
        _ne(fb, b, resp, name, skip)
        fb.op('Mov', dst=lvl, src=b.const('i32', n))
        fb.label(skip)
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
    fb.op('JTrue', cond=rch, offset='v_cd')
    otg = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=otg, src=b.cast(b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac)), 'ent.Faction'))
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
    _log_ev(fb, b, cx, helpers, 'vdec', [('f', fb.get(fac, 'kind')), ('did', did), ('trg', fb.dyn(trg)),
                                         ('prev', fb.dyn(pv)), ('why', fb.dyn(resp)), ('lvl', fb.dyn(lvl)),
                                         ('tgt', fb.get(cur, 'kind')), ('rl', fb.dyn(rl)), ('rs', fb.dyn(rs)),
                                         ('alt', fb.dyn(fbk)), ('iv', fb.dyn(ist)), ('bind', fb.dyn(bnd)),
                                         ('gap', fb.dyn(gap)), ('est', fb.dyn(est)), ('need', fb.dyn(nd)),
                                         ('el', el), ('es', es), ('kd', need), ('elr', elr), ('rev', rev)])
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
           ('sd', sd), ('sr', fb.dyn(sr)), ('lim', fb.dyn(lim)), ('kr', raw), ('rch', rcr), ('ru', fb.dyn(rue)), ('did', did)]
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


# ---- the Hegemony finish: passive rate + the next payable spice taxes + the captures that can land in time ----------
def _heg_data():
    """(hegemony per village, per tax paid, days between spice reports) from this build's data; GENERAL's figures if the
    rows are unreadable (medium map village 600, `ImperialTaxPaid` 1000, `CCT_Spice_Report_Frequency` 25). The village and tax
    here are only the FALLBACK of `_heg_val`: the amount depends on the match's map size (`ControlledRegions`: Small 800 /
    Medium 600 / Large 430 / ..., and the engine's own fallback `amount[0]` = 800 for a map type the list lacks: the testbed's
    `AllFactions`, killplan 125641 read w1 600 where every village landed +800), so the running match's own value is read."""
    try:
        rows = {r['id']: r for r in game_rows('hegemony')}
        vil = next(a['val'] for a in rows['ControlledRegions']['amount'] if a.get('mapType') == 'Medium')
        tax = rows['ImperialTaxPaid']['amount'][0]['val']
        per = next(r['value'] for r in game_rows('constant') if r['id'] == 'CCT_Spice_Report_Frequency')
        return int(vil), int(tax), int(per)
    except (KeyError, StopIteration, IndexError, TypeError):
        return 600, 1000, 25


VH_VILLAGE, VH_TAX, VH_PERIOD = _heg_data()


def _heg_val(fb, b, cx, x, key, fallback):
    """f64 register = faction `x`'s hegemony amount for source `key` as the engine reads it (`HegemonyData.getValue`: the amount
    row of the running map size, then the faction's modifiers); `fallback` when the data is unreachable or reads 0."""
    out = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=out, src=b.const('f64', fallback))
    ok = _uid('vhq')
    hd = b.call('ent.Faction.get_hegemonyData', x)
    fb.op('JNull', reg=hd, offset=ok)
    nd = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nd)
    v = b.call('ent.HegemonyData.getValue', hd, fb.string(key), nd)
    fb.op('JSLte', a=v, b=b.const('f64', 0), offset=ok)
    fb.op('Mov', dst=out, src=v)
    fb.label(ok)
    return out
VH_T = 30          # s between capture scans per faction (the heavy part; the estimate itself runs every pass)
VH_N = 3           # captures kept: the nearest neutral or enemy villages to the main base, in that order
VH_TAXES = 3       # spice taxes projected (one per report, the next payable one and the two after it)
ANNEX_DAYS = 1.5   # GENERAL "Siege actions": a neutral village's Annex siege (units in the circle)
OCCUPY_DAYS = 6    # ... an enemy village's (GENERAL "Siege actions" table: Annex 1.5 days neutral / 6 days enemy)
VH_SPECIAL = 1000  # hegemony of a special region on top of the village's own (GENERAL "Hegemony sources"); a village
#                    counts as special like rules/annex/valuation.py does: its region's props.aiWeight >= 20
VH_ITER = 18       # bisection steps over [0, ETA_MAX] days: 999 / 2^18 days
VH_BIG = 1000000  # days: no such tax / capture
VH_LOG = 60        # s between `vheg` rows per faction
VH_CAPS = ('vhc1', 'vhc2', 'vhc3')  # faction -> game time its k-th capture lands (absent: none); written by the scan
VH_UIDS = ('vhu1', 'vhu2', 'vhu3')   # faction -> `__uid` (i32) of that k-th village; written by the scan
VH_STAT = ('vhs1', 'vhs2', 'vhs3')   # faction -> the k-th capture's verdict (absent: none): 1 counted and saves days, 2 dropped
#                                      (lands after the finish), 3 counted without a saving; rewritten every pass; read by annex/focus.py
VH_VALS = ('vhw1', 'vhw2', 'vhw3')   # faction -> hegemony the k-th capture adds (village, + VH_SPECIAL in a special region)
VH_LIVE = ('vhl1', 'vhl2', 'vhl3')   # faction -> 1 when the k-th capture has a live Annex behind it (an order of the faction in
#                                      Preparation..Action on that village, or its own Annex occupation running there); absent: a guess
VH_GUESS_LAG = 6   # days (a capture that does not close the gap; VH_GUESS_LAG_WIN below when it does) a capture nobody is executing lands later in the PUBLISHED finish (`fin`; the slot's landing / verdict that
#                    annex/focus.py reads stay the unlagged model). It is not near: the faction must still pick it, gather and walk.
#                    Measured on killplan 20261217-223720 (choamcouncil): 8 Annex orders from g811 to g1452 over 4 factions = one per
#                    faction per ~320 s (10.7 days); Atreides had no Annex order for 190 s of a "5 days" capture (c2 5 -> 3, `pick`
#                    cand 0). Half that gap, the expected wait for an order that is coming; an order's own walk and siege are in the model
VH_GUESS_LAG_WIN = 3  # ... when that capture alone closes the gap to the win: the faction is pushing it. Same match: Fremen, 1158 short with
#                       Authority 173 over the ~150 cost, ordered Rab-mur 73 s = 2.4 days after the +19000 grant (g1378 -> g1451); 3 days
VH_ORDER_GAP = 10.7  # days between one faction's Annex orders (same measurement as VH_GUESS_LAG: 8 orders over 4 factions in 641 s of
#                      killplan 20261217-223720; Atreides' five villages g2761-3693 of killplan 20261218-000633 came every 10.4 days).
#                      Past the listed capture slots the faction goes on taking one village (the map's village amount) per this; the
#                      public guesses are spaced by it (one order per gap, not three villages landing together)
VH_FREE = 'vhfr'   # faction -> number of villages not its own and not a main base (the captures that can still be taken); the tail stops with them
VH_COST = 'vhcs'   # faction (+ 'p' public) -> the dearest Annex cost (engine `getOccupationActionCost`, its faction modifiers in) among its slots
VH_DUE = 'vhdue'   # faction -> ObjectMap village -> earliest game time its capture was forecast to land (the overdue clock)
VH_TAXT = 'vhtx'   # faction -> game time of its next payable spice tax (absent: none is payable); read by annex/focus.py


def _tail_start(fb, b, cx, caps):
    """f64 register = the latest landing day among the present capture slots `caps` (absent: ETA_MAX or more); VH_BIG when none is
    present (no village left to take: no continuing captures)."""
    ts = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ts, src=b.const('f64', -1))
    for r_ in caps:
        skip = _uid('vhts')
        fb.op('JSGte', a=r_, b=b.const('f64', ETA_MAX), offset=skip)
        fb.op('JSLte', a=r_, b=ts, offset=skip)
        fb.op('Mov', dst=ts, src=r_)
        fb.label(skip)
    ok = _uid('vhto')
    fb.op('JSGte', a=ts, b=b.const('f64', 0), offset=ok)
    fb.op('Mov', dst=ts, src=b.const('f64', VH_BIG))
    fb.label(ok)
    return ts


def _tail(fb, b, cx, x, caps, vv, sfx):
    """(start, rate, cap) f64 registers of the captures past the slots `caps` of faction `x` (picture `sfx`): from the last slot's
    landing on, villages of `vv` Hegemony at the SLOWER of two rates: one per VH_ORDER_GAP days (the pace of a faction's
    orders) and what its Authority pays for, aprod / the dearest slot's Annex cost (the engine's own cost with the faction's
    modifiers: Smugglers' +50% per village, Atreides' +10%, Local Dialect, Outpost Logistics; an Annex is how every faction takes a
    village, a Fremen Liberate aside; the Authority STOCK was spent by the slots' own waits, so it counts once). cap = the villages
    left (not ours, not a main base) beyond the slots x vv: the tail ends when none remain."""
    ts = _tail_start(fb, b, cx, caps)
    rate, cst, ap, cap, q = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('SDiv', dst=rate, a=vv, b=b.const('f64', VH_ORDER_GAP))
    fb.op('Mov', dst=cst, src=b.const('f64', 0))
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_COST + sfx), fb.dyn(x))
    nc = _uid('vtc')
    fb.op('JNull', reg=v, offset=nc)
    fb.op('SafeCast', dst=cst, src=v)
    fb.label(nc)
    fb.op('JSLte', a=cst, b=b.const('f64', 0), offset=nc + 'e')  # no cost read: the order gap alone
    fb.op('Mov', dst=ap, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', 6)))
    fb.op('Mul', dst=ap, a=ap, b=vv)
    fb.op('SDiv', dst=ap, a=ap, b=cst)  # Hegemony per day the Authority income buys
    fb.op('JSGte', a=ap, b=rate, offset=nc + 'e')
    fb.op('Mov', dst=rate, src=ap)
    fb.label(nc + 'e')
    fb.op('Mov', dst=cap, src=b.const('f64', 0))
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_FREE + sfx), fb.dyn(x))
    nf = _uid('vtf')
    fb.op('JNull', reg=v, offset=nf)
    fb.op('SafeCast', dst=cap, src=v)
    for r_ in caps:
        sk = _uid('vts')
        fb.op('JSGte', a=r_, b=b.const('f64', ETA_MAX), offset=sk)
        fb.op('Sub', dst=cap, a=cap, b=b.const('f64', 1))
        fb.label(sk)
    fb.op('JSGte', a=cap, b=b.const('f64', 0), offset=nf)
    fb.op('Mov', dst=cap, src=b.const('f64', 0))
    fb.label(nf)
    fb.op('Mul', dst=cap, a=cap, b=vv)
    return ts, rate, cap


def _bisect(fb, b, cx, h, pr, taxes, caps, amts, win, out, tax, tail=None):
    """out = the smallest days d in [0, ETA_MAX] with h + pr x d + the taxes and captures landed by d >= win (ETA_MAX when
    none): bisection, the sum is non-decreasing in d. taxes / caps: f64 registers of days (VH_BIG: absent); amts: per
    capture the f64 register of its hegemony (0 counts none); tax: the f64 register of one tax's hegemony; tail: None or
    (start, rate, cap) f64 registers (`_tail`): past the listed captures the faction goes on taking villages, `rate` Hegemony per
    day from day `start` on, at most `cap` in all (like the spice taxes past the listed three)."""
    lo, hi, mid, tot, trate = (fb.reg(cx.t('f64')) for _ in range(5))
    it = fb.reg(cx.t('i32'))
    fb.op('SDiv', dst=trate, a=tax, b=b.const('f64', VH_PERIOD))  # a tax per report as a rate
    fb.op('Mov', dst=lo, src=b.const('f64', 0))
    fb.op('Mov', dst=hi, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=it, src=b.const('i32', 0))
    head, below, nxt = _uid('vhb'), _uid('vhl'), _uid('vhn')
    b.loop_head(head)
    fb.op('Add', dst=mid, a=lo, b=hi)
    fb.op('Mul', dst=mid, a=mid, b=_ratio(fb, b, 0.5))
    fb.op('Mul', dst=tot, a=pr, b=mid)
    fb.op('Add', dst=tot, a=tot, b=h)
    for r_, am in [(r, tax) for r in taxes] + list(zip(caps, amts)):
        skip = _uid('vhs')
        fb.op('JSGt', a=r_, b=mid, offset=skip)
        fb.op('Add', dst=tot, a=tot, b=am)
        fb.label(skip)
    # the reports go on every VH_PERIOD days past the listed taxes: from the last listed one on, the tax is a rate (a short list
    # made every finish > VH_TAXES x VH_PERIOD days read as none, and the caller fell back to a window rate of the land grabs)
    tl, tk = _uid('vhtl'), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=tk, a=mid, b=taxes[-1])
    fb.op('JSLte', a=tk, b=b.const('f64', 0), offset=tl)  # (an absent tax is VH_BIG days: never reached)
    fb.op('Mul', dst=tk, a=tk, b=trate)
    fb.op('Add', dst=tot, a=tot, b=tk)
    fb.label(tl)
    if tail is not None:
        tc, tcl = fb.reg(cx.t('f64')), _uid('vhcl')
        fb.op('Sub', dst=tc, a=mid, b=tail[0])
        fb.op('JSLte', a=tc, b=b.const('f64', 0), offset=tcl)
        fb.op('Mul', dst=tc, a=tc, b=tail[1])
        tcc = _uid('vhcc')
        fb.op('JSLte', a=tc, b=tail[2], offset=tcc)
        fb.op('Mov', dst=tc, src=tail[2])
        fb.label(tcc)
        fb.op('Add', dst=tot, a=tot, b=tc)
        fb.label(tcl)
    fb.op('JSLt', a=tot, b=b.const('f64', win), offset=below)
    fb.op('Mov', dst=hi, src=mid)
    fb.op('JAlways', offset=nxt)
    fb.label(below)
    fb.op('Mov', dst=lo, src=mid)
    fb.label(nxt)
    fb.op('Incr', dst=it)
    fb.op('JSLt', a=it, b=b.const('i32', VH_ITER), offset=head)
    fb.op('Mov', dst=out, src=hi)


def _live_annex(fb, b, cx, helpers, x, st, picked, lbest, lbd, orders=True):
    """lbest (ent.Structure register) = the village of a capture x is EXECUTING that lands soonest and is not in `picked` (null:
    none); lbd (f64) = its days from now (10**9: none). Two readings of what a player sees on the map, never a plan map:
    - x's own Military orders in Preparation .. Action with `siegeAction` "Annex" on a structure not x's (a human has no
      `aiController`): days = the slowest order unit's walk (`aimod_eta`, none in Action) + (1 - `getOccupationActionProgress`)
      x the siege days (ANNEX_DAYS neutral / OCCUPY_DAYS owned, GENERAL "Siege actions");
    - any village whose `SiegeComponent.getOccupierFaction` is x with occupation action kind "Annex" running (its progress is
      replicated component state; for a rival it is seen only with vision of the village: the finish is one global value, so
      it is read here without that gate, as the order is).
    A capture nobody orders and nobody occupies is not live: the caller's nearest-village guess."""
    fb.op('Null', dst=lbest)
    fb.op('Mov', dst=lbd, src=b.const('f64', 10 ** 9))
    sp, done = _uid('vlsp'), _uid('vld')
    sd, p, rem, arr, d = (fb.reg(cx.t('f64')) for _ in range(5))
    ve, ae = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    ph, k, ix, j = (fb.reg(cx.t('i32')) for _ in range(4))
    annex = fb.dyn(fb.string('Annex'))

    def land(s, sg, units, nxt):
        """days for village s (siege sg) into rem; keep it as lbest when nearer than lbd; then jump to nxt. units: the order's
        units array (walk counted while the order is not yet in Action), None for an occupation already running"""
        fb.op('Mov', dst=ve, src=s)
        fb.op('JEq', a=b.call('ent.Entity.get_owner', ve), b=x, offset=nxt)
        for ex in picked:
            fb.op('JEq', a=s, b=ex, offset=nxt)
        occ = _uid('vlo')
        fb.op('Mov', dst=sd, src=_ratio(fb, b, ANNEX_DAYS))
        fb.op('JNull', reg=b.call('ent.Entity.get_owner', ve), offset=occ)
        fb.op('Mov', dst=sd, src=_ratio(fb, b, OCCUPY_DAYS))
        fb.label(occ)
        fb.op('Mov', dst=p, src=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg))
        fb.op('Sub', dst=rem, a=b.const('f64', 1), b=p)
        fb.op('Mul', dst=rem, a=rem, b=sd)
        fb.op('Mov', dst=arr, src=b.const('f64', 0))
        if units is not None:
            nowalk, wl, wd = _uid('vlnw'), _uid('vlw'), _uid('vlwd')
            fb.op('JEq', a=ph, b=b.const('i32', ACTION), offset=nowalk)
            a = _army_loop(fb, b, units, b.field(units, 'length'), j, wl, wd)
            fb.op('Mov', dst=ae, src=a)
            fb.op('Call3', dst=d, fun=helpers['eta'], arg0=x, arg1=ae, arg2=ve)
            fb.op('SDiv', dst=d, a=d, b=b.const('f64', DAY))
            fb.op('JSLte', a=d, b=arr, offset=wl)
            fb.op('Mov', dst=arr, src=d)
            fb.op('JAlways', offset=wl)
            fb.label(wd)
            fb.label(nowalk)
        fb.op('Add', dst=rem, a=rem, b=arr)
        fb.op('JSGte', a=rem, b=lbd, offset=nxt)
        fb.op('Mov', dst=lbd, src=rem)
        fb.op('Mov', dst=lbest, src=s)
        fb.op('JAlways', offset=nxt)

    ctl = b.field(x, 'aiController')  # null for a human player
    if not orders:
        fb.op('JAlways', offset=sp)  # the public picture reads no order
    fb.op('JNull', reg=ctl, offset=sp)
    aio = b.field(ctl, 'aiOrders')
    fb.op('JNull', reg=aio, offset=sp)
    ords = b.field(aio, 'orders')
    fb.op('JNull', reg=ords, offset=sp)
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    lo = _uid('vlo')
    b.loop_head(lo)
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset=sp)
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', lo)
    fb.op('EnumIndex', dst=ix, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset=lo)
    fb.op('Mov', dst=ph, src=b.field(o, 'phase'))
    fb.op('JSLt', a=ph, b=b.const('i32', 2), offset=lo)  # Paused / Waiting: nobody is executing it
    fb.op('JSGt', a=ph, b=b.const('i32', ACTION), offset=lo)  # Retreat: it is over
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset=lo)
    fb.op('EnumIndex', dst=ix, value=tt)
    fb.op('JNotEq', a=ix, b=b.const('i32', T_STRUCT), offset=lo)
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset=lo)
    fb.op('JSLte', a=b.field(units, 'length'), b=b.const('i32', 0), offset=lo)
    sa = b.cast(fb.get(o, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset=lo)
    fb.op('JNotEq', a=b.call('String.__compare', sa, annex), b=b.const('i32', 0), offset=lo)
    s = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', lo)
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset=lo)
    land(s, sg, units, lo)
    # an Annex occupation of x's running on a village: any faction, orders or not
    fb.label(sp)
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=done)
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    vlp = _uid('vlp')
    b.loop_head(vlp)
    fb.op('JSGte', a=j, b=b.field(vl, 'length'), offset=done)
    w = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=w, offset=vlp)
    wg = b.field(w, 'siege')
    fb.op('JNull', reg=wg, offset=vlp)
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', wg), b=x, offset=vlp)
    kd = b.call('ent.comp.SiegeComponent.getOccupationActionKind', wg)
    fb.op('JNull', reg=kd, offset=vlp)
    fb.op('JNotEq', a=b.call('String.__compare', kd, annex), b=b.const('i32', 0), offset=vlp)
    land(w, wg, None, vlp)
    fb.label(done)


def _scan_captures(fb, b, cx, helpers, x, st, t, skip, vv, pub=False):
    """The VH_N neutral or enemy villages (not ours) that land soonest for x (each pick the soonest of the rest; was: nearest to the main base): for each the days until it is ours = max(the nearest army's
    arrival (aimod_eta, walking or by airfield), the Authority wait for the cumulative Annex cost of it and the ones
    before it) + the siege (ANNEX_DAYS neutral, OCCUPY_DAYS enemy). Writes the landing game time into map VH_CAPS[k], its hegemony into VH_VALS[k] (removed when there is no such village).
    The chosen force is checked here, not through the army-array forecast (which counts every supplied unit)."""
    sfx = 'p' if pub else ''  # pub: the PUBLIC picture (no own orders), separate maps; the default one is x's own picture
    me = fb.reg(cx.t('ent.Entity'))
    mb = b.call('ent.Faction.get_mainBase', x)
    fb.op('JNull', reg=mb, offset=skip)
    fb.op('Mov', dst=me, src=mb)
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=skip)
    stock, aprod, cum, bd, d, cost, tmin, days = (fb.reg(cx.t('f64')) for _ in range(8))
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', x, b.const('i32', 6)))
    fb.op('Mov', dst=aprod, src=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', 6)))
    ok = _uid('vha')
    fb.op('JSGte', a=aprod, b=_ratio(fb, b, 0.01), offset=ok)
    fb.op('Mov', dst=aprod, src=_ratio(fb, b, 0.01))
    fb.label(ok)
    fb.op('Mov', dst=cum, src=b.const('f64', 0))
    j, i2 = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    we, ae, ve = (fb.reg(cx.t('ent.Entity')) for _ in range(3))
    picked = []
    due = _fac_map(fb, b, cx, VH_DUE + sfx, x)  # village -> the earliest landing game time forecast for x (the overdue clock below)
    # the villages still to take (not ours, not a main base): the continuing captures past the slots stop when none remain
    nfree, cmax = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=nfree, src=b.const('f64', 0))
    fb.op('Mov', dst=cmax, src=b.const('f64', 0))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    fl, fd = _uid('vhfl'), _uid('vhfd')
    b.loop_head(fl)
    fb.op('JSGte', a=j, b=b.field(vl, 'length'), offset=fd)
    fw = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=fw, offset=fl)
    fb.op('Mov', dst=we, src=fw)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', we), b=x, offset=fl)
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', fw), offset=fl)
    fb.op('Add', dst=nfree, a=nfree, b=b.const('f64', 1))
    fb.op('JAlways', offset=fl)
    fb.label(fd)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_FREE + sfx), fb.dyn(x), fb.dyn(nfree))
    for k, name in enumerate(VH_CAPS):
        name = name + sfx
        best = fb.reg(cx.t('ent.Structure'))
        fb.op('Null', dst=best)
        fb.op('Mov', dst=bd, src=b.const('f64', 10 ** 9))
        fb.op('Mov', dst=j, src=b.const('i32', 0))
        lp, sdone, none, adone, have, mine = (_uid(p) for p in ('vhj', 'vhd', 'vhx', 'vhz', 'vhh', 'vhmi'))
        b.loop_head(lp)
        fb.op('JSGte', a=j, b=b.field(vl, 'length'), offset=sdone)
        w = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, j), 'ent.Structure')
        fb.op('Incr', dst=j)
        fb.op('JNull', reg=w, offset=lp)
        fb.op('Mov', dst=we, src=w)
        fb.op('JEq', a=b.call('ent.Entity.get_owner', we), b=x, offset=mine)  # neutral and enemy villages, not our own
        fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', w), offset=lp)
        for ex in picked:
            fb.op('JEq', a=w, b=ex, offset=lp)
        # the candidate with the soonest landing, not the nearest to the main base (that missed Rab-mur: a cheap neutral village 384
        # from the army that Fremen took in 3.8 days while the three nearest were costly enemy villages, c 38 / 19 / 37): days =
        # max(the nearest army's straight walk, the Authority wait for its own cost on top of the picks before it) + the siege.
        # The public picture has no Authority term: a rival's stock is shown only with intel (information AuthorityStock), so the
        # guess assumes it is not binding and the lag below carries the decision time
        vnoa, vh2, nm_, ok2, occ2 = (_uid(p_) for p_ in ('vhna', 'vhn2', 'vhnm', 'vhok', 'vhoc'))
        fb.op('Mov', dst=d, src=b.const('f64', 10 ** 9))
        arr_, alen_ = _my_armies(fb, b, x, vnoa)
        ap_ = _army_loop(fb, b, arr_, alen_, i2, nm_, vnoa)
        fb.op('Mov', dst=ae, src=ap_)
        fb.op('Mov', dst=days, src=b.call('ent.Entity.getDistTo', ae, we))
        fb.op('JSGte', a=days, b=d, offset=nm_)
        fb.op('Mov', dst=d, src=days)
        fb.op('JAlways', offset=nm_)
        fb.label(vnoa)
        fb.op('JSLt', a=d, b=b.const('f64', 10 ** 8), offset=vh2)
        fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', me, we))  # no army: from the main base
        fb.label(vh2)
        fb.op('SDiv', dst=d, a=d, b=b.const('f64', CONTEST_SPD * DAY))
        if not pub:
            fb.op('Mov', dst=cost, src=_annex_cost(fb, b, cx, w, x))
            fb.op('Add', dst=cost, a=cost, b=cum)
            fb.op('Sub', dst=cost, a=cost, b=stock)
            fb.op('SDiv', dst=cost, a=cost, b=aprod)
            fb.op('JSGte', a=d, b=cost, offset=ok2)
            fb.op('Mov', dst=d, src=cost)
            fb.label(ok2)
        fb.op('Mov', dst=days, src=_ratio(fb, b, ANNEX_DAYS))
        fb.op('JNull', reg=b.call('ent.Entity.get_owner', we), offset=occ2)
        fb.op('Mov', dst=days, src=_ratio(fb, b, OCCUPY_DAYS))
        fb.label(occ2)
        fb.op('Add', dst=d, a=d, b=days)
        fb.op('JSGte', a=d, b=bd, offset=lp)
        fb.op('Mov', dst=bd, src=d)
        fb.op('Mov', dst=best, src=w)
        fb.op('JAlways', offset=lp)
        fb.label(mine)  # ours: the capture landed, its overdue clock ends (a village lost again starts a new one)
        b.call('haxe.ds.ObjectMap.remove', due, fb.dyn(we))
        fb.op('JAlways', offset=lp)
        fb.label(sdone)
        # a capture x is executing (a live Annex order, or its Annex occupation running) comes first, whatever the village's
        # distance: its days are the order's walk + the rest of the siege, not the model's (a guess 18 days off while the
        # Annex landed 0.8 days later: killplan 20261217-223720 Fremen on Rab-mur)
        lbest, lbd = fb.reg(cx.t('ent.Structure')), fb.reg(cx.t('f64'))
        _live_annex(fb, b, cx, helpers, x, st, picked, lbest, lbd, orders=not pub)
        guess, tail, lpaid, nodue = _uid('vhgs'), _uid('vhtl'), _uid('vhlp'), _uid('vhnd')
        fb.op('JNull', reg=lbest, offset=guess)
        fb.op('Mov', dst=best, src=lbest)
        fb.op('Mov', dst=ve, src=lbest)
        fb.op('Mov', dst=cost, src=_annex_cost(fb, b, cx, lbest, x))
        fb.op('Add', dst=cum, a=cum, b=cost)  # its Authority is spent (or about to be): the guesses behind it wait for the rest
        lsg = b.field(lbest, 'siege')
        fb.op('JNull', reg=lsg, offset=lpaid)
        fb.op('JSGt', a=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', lsg), b=b.const('f64', 0), offset=lpaid)
        fb.op('Sub', dst=days, a=cost, b=stock)  # nothing paid yet: the Authority wait of its own cost
        fb.op('SDiv', dst=days, a=days, b=aprod)
        fb.op('JSLte', a=days, b=lbd, offset=lpaid)
        fb.op('Mov', dst=lbd, src=days)
        fb.label(lpaid)
        fb.op('Mul', dst=days, a=lbd, b=b.const('f64', DAY))
        fb.op('Add', dst=days, a=days, b=t)
        lvk = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=lvk, src=b.const('i32', 1))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_LIVE[k] + sfx), fb.dyn(x), fb.dyn(lvk))
        fb.op('JAlways', offset=tail)
        fb.label(guess)
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VH_LIVE[k] + sfx), fb.dyn(x))
        fb.op('JNull', reg=best, offset=none)
        # Authority wait for the cumulative cost, the nearest army's arrival, the Annex siege itself
        fb.op('Mov', dst=cost, src=_annex_cost(fb, b, cx, best, x))
        fb.op('Add', dst=cum, a=cum, b=cost)
        fb.op('Sub', dst=days, a=cum, b=stock)
        fb.op('SDiv', dst=days, a=days, b=aprod)
        if pub:
            fb.op('Mov', dst=days, src=b.const('f64', 0))  # no Authority term in the public picture (see the candidate choice)
        fb.op('Mov', dst=ve, src=best)
        fb.op('Mov', dst=tmin, src=b.const('f64', 10 ** 9))
        arr, alen = _my_armies(fb, b, x, adone)
        nm = _uid('vhm')
        ap = _army_loop(fb, b, arr, alen, i2, nm, adone)
        fb.op('Mov', dst=ae, src=ap)
        fb.op('Call3', dst=d, fun=helpers['eta'], arg0=x, arg1=ae, arg2=ve)
        fb.op('JSGte', a=d, b=tmin, offset=nm)
        fb.op('Mov', dst=tmin, src=d)
        fb.op('JAlways', offset=nm)
        fb.label(adone)
        fb.op('JSLt', a=tmin, b=b.const('f64', 10 ** 8), offset=have)
        fb.op('Call3', dst=tmin, fun=helpers['eta'], arg0=x, arg1=me, arg2=ve)  # no army: from the main base
        fb.label(have)
        fb.op('SDiv', dst=tmin, a=tmin, b=b.const('f64', DAY))
        gate = _uid('vhg')
        fb.op('JSGte', a=days, b=tmin, offset=gate)
        fb.op('Mov', dst=days, src=tmin)
        fb.label(gate)
        # the siege itself: an enemy village's Annex takes OCCUPY_DAYS, a neutral one's ANNEX_DAYS
        sd, occ = fb.reg(cx.t('f64')), _uid('vhoc')
        fb.op('Mov', dst=sd, src=_ratio(fb, b, ANNEX_DAYS))
        fb.op('JNull', reg=b.call('ent.Entity.get_owner', ve), offset=occ)
        fb.op('Mov', dst=sd, src=_ratio(fb, b, OCCUPY_DAYS))
        fb.label(occ)
        fb.op('Add', dst=days, a=days, b=sd)
        fb.op('Mul', dst=days, a=days, b=b.const('f64', DAY))
        fb.op('Add', dst=days, a=days, b=t)
        fb.op('JAlways', offset=nodue)  # a guess has no overdue clock (see below)
        fb.label(tail)
        # a landing time is a lower bound (the model sees no defender, no retake): one that has passed without the village
        # turning ours shows an opposition, so the capture is no nearer than the time it is already overdue. Only for a capture
        # that is EXECUTING (a live order or a running occupation that has not succeeded: that is the opposition). A guess is a
        # village nobody is taking yet: its landing passing says the faction has not picked it, not that it is blocked, and the
        # clock made every unpicked guess recede at 1 day per day (Atreides c1 21 -> 29 d and c2 52 -> 62 d over g2030-2280 with no
        # live slot, so the finish counted taxes only and read 105 d at g2100 for a real 53: killplan 20261218-000633)
        l0, od, dcur = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), b.call('haxe.ds.ObjectMap.get', due, fb.dyn(ve))
        setn, dn = _uid('vhdn'), _uid('vhdd')
        fb.op('JNull', reg=dcur, offset=setn)
        fb.op('SafeCast', dst=l0, src=dcur)
        fb.op('JSGt', a=l0, b=days, offset=setn)  # forecast earlier than any before: the clock restarts there
        fb.op('Sub', dst=od, a=t, b=l0)
        fb.op('JSLte', a=od, b=b.const('f64', 0), offset=dn)
        fb.op('Add', dst=od, a=od, b=t)
        fb.op('JSGte', a=days, b=od, offset=dn)
        fb.op('Mov', dst=days, src=od)
        fb.op('JAlways', offset=dn)
        fb.label(setn)
        b.call('haxe.ds.ObjectMap.set', due, fb.dyn(ve), fb.dyn(days))
        fb.label(dn)
        fb.label(nodue)
        cmk = _uid('vhcm')
        fb.op('JSLte', a=cost, b=cmax, offset=cmk)  # the dearest slot's cost: what the next village past the slots costs at least
        fb.op('Mov', dst=cmax, src=cost)
        fb.label(cmk)
        # what it adds: the village, plus a special region's bonus (its region's aiWeight, as rules/annex/valuation.py)
        val, spd = fb.reg(cx.t('f64')), _uid('vhsp')
        fb.op('Mov', dst=val, src=vv)
        zb = b.call('ent.Entity.get_zone', ve)
        fb.op('JNull', reg=zb, offset=spd)
        awd = fb.get(zb, 'inf', 'props', 'aiWeight')
        fb.op('JNull', reg=awd, offset=spd)
        awf = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=awf, src=awd)
        fb.op('JSLt', a=awf, b=b.const('f64', 20), offset=spd)
        fb.op('Add', dst=val, a=val, b=b.const('f64', VH_SPECIAL))
        fb.label(spd)
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, name), fb.dyn(x), fb.dyn(days))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_UIDS[k] + sfx), fb.dyn(x),
               fb.dyn(b.cast(fb.get(ve, '__uid'), 'i32')))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_VALS[k] + sfx), fb.dyn(x), fb.dyn(val))
        picked.append(best)
        nxt = _uid('vhk')
        fb.op('JAlways', offset=nxt)
        fb.label(none)
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, name), fb.dyn(x))
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VH_UIDS[k] + sfx), fb.dyn(x))
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VH_VALS[k] + sfx), fb.dyn(x))
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VH_LIVE[k] + sfx), fb.dyn(x))
        fb.label(nxt)
    cm0 = _uid('vhcz')
    cmap = _global_map(fb, b, cx, VH_COST + sfx)
    fb.op('JSGt', a=cmax, b=b.const('f64', 0), offset=cm0)
    b.call('haxe.ds.ObjectMap.remove', cmap, fb.dyn(x))
    fb.op('JAlways', offset=cm0 + 'e')
    fb.label(cm0)
    b.call('haxe.ds.ObjectMap.set', cmap, fb.dyn(x), fb.dyn(cmax))
    fb.label(cm0 + 'e')


def emit_heg_finish(fb, b, cx, helpers, x, st, t, h, prod, fin, win):
    """Emit, in the observation pass for faction register `x`: fin (f64 register, set to -1 first by the caller) = days
    until `x` reaches `win` hegemony. The passive part is the cached net production only (no past tax jump in the rate,
    so the next tax is not added twice); steps are the next payable spice taxes (the report date from
    `SpiceReport.getNextReportDate`, then every VH_PERIOD days; payable = the Spice stock covers `Contracts.getOutValue`;
    VH_TAX each; the next VH_TAXES as steps, the reports after them as a rate, `_bisect`) and the captures (neutral 1.5 days, enemy 6; a special region adds VH_SPECIAL) that land by then (`_scan_captures`, every VH_T s): a capture that lands after
    the finish counts for nothing, so a plan that needed it is dropped by construction (its Authority stays unreserved
    here; the Annex focus / goal hold own any reservation). Writes `fin` (-1 stays on any failure: the caller falls back
    to the rate formula), map `vhfin0` (the same without captures), map `vhtx` (game time of the next payable tax) and logs `vheg`
    (c1-c3 landing days, w1-w3 the Hegemony each capture adds; a slot's verdict is 1 when the finish without that capture
    alone is later; `lv` / `lq` the masks of the own / public slots with a LIVE Annex behind them, `fr` the faction's own finish:
    `fin` is the PUBLIC one, from maps `...p` (`_scan_captures(pub=True)`: occupations running, no order read, VH_GUESS_LAG on the rest)). A slot is filled first by the captures x is
    executing (`_live_annex`: its Annex orders in Preparation..Action, its Annex occupations running), then by the nearest
    villages (`_scan_captures`' Authority-wait model, a guess).
    Captures go on past the listed slots (`_tail`: from the last slot's landing, the slower of one village per VH_ORDER_GAP and
    what the Authority income pays for at the dearest slot's Annex cost, at most the free villages left; not in `vhfin0`), and a guess slot has no overdue clock (only an executing capture does; see `_scan_captures`).
    Not run at all when the game blocks the Hegemony victory (rules/bkill.py `eh` false, logged `vplan` `en` without bit 1: a
    Political-only scenario): no `vheg` row, no `vhtx` / `vhfin0` / capture-slot maps; every reader treats an absent key as none."""
    guard = fb.try_()
    end = _uid('vhe')
    scan_done = _uid('vhsd')
    vv = _heg_val(fb, b, cx, x, 'ControlledRegions', VH_VILLAGE)  # the running map's village / tax value, not the Medium figure
    tax = _heg_val(fb, b, cx, x, 'ImperialTaxPaid', VH_TAX)
    _throttle(fb, b, cx, 'vhscan', x, VH_T, scan_done)
    _scan_captures(fb, b, cx, helpers, x, st, t, scan_done, vv)  # x's own picture (its orders count)
    _scan_captures(fb, b, cx, helpers, x, st, t, scan_done, vv, pub=True)  # the public picture (no order read)
    fb.label(scan_done)
    pr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pr, src=prod)
    pok = _uid('vhp')
    fb.op('JSGte', a=pr, b=_ratio(fb, b, 0.001), offset=pok)
    fb.op('Mov', dst=pr, src=_ratio(fb, b, 0.001))
    fb.label(pok)
    # taxes: days to each (VH_BIG: not payable)
    tt = [fb.reg(cx.t('f64')) for _ in range(VH_TAXES)]
    for r_ in tt:
        fb.op('Mov', dst=r_, src=b.const('f64', VH_BIG))
    pay = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pay, src=b.const('i32', 0))
    nd, owed, spice, q = (fb.reg(cx.t('f64')) for _ in range(4))
    notax = _uid('vhn')
    sr = b.field(st, 'spiceReport')
    fb.op('JNull', reg=sr, offset=notax)
    cm = b.call('ent.Faction.get_contractManager', x)
    fb.op('JNull', reg=cm, offset=notax)
    fb.op('Mov', dst=nd, src=b.call('logic.state.SpiceReport.getNextReportDate', sr))
    fb.op('Mov', dst=owed, src=b.call('logic.faction.Contracts.getOutValue', cm))
    fb.op('Mov', dst=spice, src=b.call('ent.Faction.getResource', x, b.const('i32', 0)))
    fb.op('JSLte', a=owed, b=b.const('f64', 0), offset=notax)
    fb.op('JSLt', a=spice, b=owed, offset=notax)  # the stock does not cover it now: no tax is counted
    fb.op('Mov', dst=pay, src=b.const('i32', 1))
    fb.op('Sub', dst=q, a=nd, b=t)
    fb.op('SDiv', dst=q, a=q, b=b.const('f64', DAY))
    tok = _uid('vht')
    fb.op('JSGte', a=q, b=b.const('f64', 0), offset=tok)
    fb.op('Mov', dst=q, src=b.const('f64', 0))
    fb.label(tok)
    for k, r_ in enumerate(tt):
        fb.op('Add', dst=r_, a=q, b=b.const('f64', VH_PERIOD * k))
    fb.label(notax)
    # the next payable tax as a game time (map VH_TAXT, read by annex/focus.py: a village landing before it counts for it)
    txm, notx, txd = _global_map(fb, b, cx, VH_TAXT), _uid('vhtn'), _uid('vhtd')
    fb.op('JEq', a=pay, b=b.const('i32', 0), offset=notx)
    fb.op('Mul', dst=q, a=tt[0], b=b.const('f64', DAY))
    fb.op('Add', dst=q, a=q, b=t)
    b.call('haxe.ds.ObjectMap.set', txm, fb.dyn(x), fb.dyn(q))
    fb.op('JAlways', offset=txd)
    fb.label(notx)
    b.call('haxe.ds.ObjectMap.remove', txm, fb.dyn(x))
    fb.label(txd)
    # captures: days to each landing (VH_BIG: none)
    cd = [fb.reg(cx.t('f64')) for _ in VH_CAPS]
    for r_, name in zip(cd, VH_CAPS):
        cdone = _uid('vhq')
        fb.op('Mov', dst=r_, src=b.const('f64', VH_BIG))
        v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name), fb.dyn(x))
        fb.op('JNull', reg=v, offset=cdone)
        fb.op('SafeCast', dst=r_, src=v)
        fb.op('Sub', dst=r_, a=r_, b=t)
        fb.op('SDiv', dst=r_, a=r_, b=b.const('f64', DAY))
        fb.op('JSGte', a=r_, b=b.const('f64', 0), offset=cdone)
        fb.op('Mov', dst=r_, src=b.const('f64', 0))
        fb.label(cdone)
    # what each capture adds (map VH_VALS: the village, + a special region's bonus)
    am = [fb.reg(cx.t('f64')) for _ in VH_CAPS]
    for r_, name in zip(am, VH_VALS):
        vdone = _uid('vhv')
        fb.op('Mov', dst=r_, src=vv)
        v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name), fb.dyn(x))
        fb.op('JNull', reg=v, offset=vdone)
        fb.op('SafeCast', dst=r_, src=v)
        fb.label(vdone)
    # the PUBLIC picture's captures (maps `...p`: occupations running only, never an order): what every other faction reads
    cp = [fb.reg(cx.t('f64')) for _ in VH_CAPS]
    for r_, name in zip(cp, VH_CAPS):
        cdone = _uid('vhq')
        fb.op('Mov', dst=r_, src=b.const('f64', VH_BIG))
        v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name + 'p'), fb.dyn(x))
        fb.op('JNull', reg=v, offset=cdone)
        fb.op('SafeCast', dst=r_, src=v)
        fb.op('Sub', dst=r_, a=r_, b=t)
        fb.op('SDiv', dst=r_, a=r_, b=b.const('f64', DAY))
        fb.op('JSGte', a=r_, b=b.const('f64', 0), offset=cdone)
        fb.op('Mov', dst=r_, src=b.const('f64', 0))
        fb.label(cdone)
    ap = [fb.reg(cx.t('f64')) for _ in VH_CAPS]
    for r_, name in zip(ap, VH_VALS):
        vdone = _uid('vhv')
        fb.op('Mov', dst=r_, src=vv)
        v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name + 'p'), fb.dyn(x))
        fb.op('JNull', reg=v, offset=vdone)
        fb.op('SafeCast', dst=r_, src=v)
        fb.label(vdone)
    zero = b.const('f64', 0)
    f0, f1 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    # past the listed slots the captures go on (`_tail`; own picture from its last slot, public below)
    tail_o = _tail(fb, b, cx, x, cd, vv, '')
    _bisect(fb, b, cx, h, pr, tt, cd, [zero] * len(cd), win, f0, tax)  # without any capture
    _bisect(fb, b, cx, h, pr, tt, cd, am, win, f1, tax, tail_o)  # with those that land in time
    # the finish without capture k alone: what that capture saves (its verdict below)
    fm = [fb.reg(cx.t('f64')) for _ in cd]
    for k, r_ in enumerate(fm):
        _bisect(fb, b, cx, h, pr, tt, cd, [zero if j == k else am[j] for j in range(len(cd))], win, r_, tax, tail_o)
    # the PUBLISHED finish (`fin`, read by every AI) is built from public state only: the taxes, and the captures whose Annex
    # occupation is running on the village (maps `vhc1p`..: no order of any faction is read). A capture nobody occupies lands
    # VH_GUESS_LAG days later. f1 above is x's OWN picture (its orders count): the slot verdicts, annex/focus.py and `fr`.
    cl = [fb.reg(cx.t('f64')) for _ in cp]
    ph_ = fb.reg(cx.t('f64'))
    lvm, lpm = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    pg, sp_ = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # landing of the previous guess (the next order is a gap after it)
    fb.op('Mov', dst=pg, src=b.const('f64', -VH_ORDER_GAP))
    fb.op('Mov', dst=lvm, src=b.const('i32', 0))
    fb.op('Mov', dst=lpm, src=b.const('i32', 0))
    for k, (r_, l_) in enumerate(zip(cp, cl)):
        lvk_, lsk_, ons_ = _uid('vhk'), _uid('vhk'), _uid('vhk')
        fb.op('Mov', dst=l_, src=r_)
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_LIVE[k] + 'p'), fb.dyn(x)), offset=lvk_)
        lagr, lgd = fb.reg(cx.t('f64')), _uid('vhkg')
        fb.op('Mov', dst=lagr, src=b.const('f64', VH_GUESS_LAG))
        fb.op('Add', dst=ph_, a=h, b=ap[k])  # the Hegemony after it: a capture that closes the gap to the win is pushed
        fb.op('JSLt', a=ph_, b=b.const('f64', win), offset=lgd)
        fb.op('Mov', dst=lagr, src=b.const('f64', VH_GUESS_LAG_WIN))
        fb.label(lgd)
        fb.op('Add', dst=l_, a=l_, b=lagr)
        spk = _uid('vhsp')
        fb.op('Add', dst=sp_, a=pg, b=b.const('f64', VH_ORDER_GAP))
        fb.op('JSGte', a=l_, b=sp_, offset=spk)
        fb.op('Mov', dst=l_, src=sp_)
        fb.label(spk)
        fb.op('Mov', dst=pg, src=l_)
        fb.op('JAlways', offset=lsk_)
        fb.label(lvk_)
        fb.op('Add', dst=lpm, a=lpm, b=b.const('i32', 1 << k))
        fb.label(lsk_)
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_LIVE[k]), fb.dyn(x)), offset=ons_)
        fb.op('Add', dst=lvm, a=lvm, b=b.const('i32', 1 << k))
        fb.label(ons_)
    fg = fb.reg(cx.t('f64'))
    _bisect(fb, b, cx, h, pr, tt, cl, ap, win, fg, tax, _tail(fb, b, cx, x, cl, vv, 'p'))
    fb.op('Mov', dst=fin, src=fg)
    # what the finish depends on: the taxes and captures landed by it, the captures it dropped
    tn, cn, cm_ = (fb.reg(cx.t('i32')) for _ in range(3))
    for r_ in (tn, cn, cm_):
        fb.op('Mov', dst=r_, src=b.const('i32', 0))
    for regs, cnt, miss in ((tt, tn, None), (cd, cn, cm_)):
        for r_ in regs:
            skip, late = _uid('vhk'), _uid('vhw')
            fb.op('JSGte', a=r_, b=b.const('f64', ETA_MAX), offset=skip)  # absent
            fb.op('JSGt', a=r_, b=f1, offset=late)
            fb.op('Add', dst=cnt, a=cnt, b=b.const('i32', 1))
            fb.op('JAlways', offset=skip)
            fb.label(late)
            if miss is not None:
                fb.op('Add', dst=miss, a=miss, b=b.const('i32', 1))
            fb.label(skip)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'vhfin0'), fb.dyn(x), fb.dyn(f0))
    sv = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=sv, a=f0, b=fg)
    # the verdict per capture slot, every pass (annex/focus.py reads it): 1 saves days (the finish without this capture alone
    # is later), 3 counted without a saving, 2 dropped (lands after the finish); none at all once the finish is reached
    # without any capture (f0 ~ 0: every capture would read late)
    for r_, stat, fk in zip(cd, VH_STAT, fm):
        absent, late, done_, fin_ = _uid('vva'), _uid('vvl'), _uid('vvd'), _uid('vvf')
        mp = _global_map(fb, b, cx, stat)
        fb.op('JSGte', a=r_, b=b.const('f64', ETA_MAX), offset=absent)
        fb.op('JSLt', a=f0, b=_ratio(fb, b, 0.01), offset=absent)  # the finish is already reached (below the bisection step): no capture is late or saves
        fb.op('JSGt', a=r_, b=f1, offset=late)
        v = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=v, src=b.const('i32', 1))
        sk = fb.reg(cx.t('f64'))
        fb.op('Sub', dst=sk, a=fk, b=f1)
        fb.op('JSGt', a=sk, b=_ratio(fb, b, 0.001), offset=done_)
        fb.op('Mov', dst=v, src=b.const('i32', 3))
        fb.op('JAlways', offset=done_)
        fb.label(late)
        fb.op('Mov', dst=v, src=b.const('i32', 2))
        fb.label(done_)
        b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(x), fb.dyn(v))
        fb.op('JAlways', offset=fin_)
        fb.label(absent)
        b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(x))
        fb.label(fin_)
    _throttle(fb, b, cx, 'vhegl', x, VH_LOG, end)
    row = [('f', fb.get(x, 'kind')), ('h', h), ('p%', pr), ('tx', fb.dyn(pay)), ('td', tt[0]), ('tn', fb.dyn(tn)),
           ('cn', fb.dyn(cn)), ('cm', fb.dyn(cm_)), ('c1', cd[0]), ('c2', cd[1]), ('c3', cd[2]), ('w1', am[0]), ('w2', am[1]), ('w3', am[2]), ('fin', fg),
           ('fin0', f0), ('sv', sv), ('fr', f1), ('lv', fb.dyn(lvm)), ('lq', fb.dyn(lpm))]
    _log_ev(fb, b, cx, helpers, 'vheg', row)
    fb.label(end)
    fb.end_try(guard)
