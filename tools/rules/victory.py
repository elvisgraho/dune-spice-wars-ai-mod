"""Victory decision (docs/AI-POLICY.md "Victory planner"; rules/bkill.py observes, this file decides).

`build_victory_tick` runs in the tick chain right after `aimod_bkill` (the observation) and before `aimod_bkprop` (the
diplomatic proposals), every BK_T s per faction. It is the one owner of the faction's victory response, its target, its
reason and the actions it still needs. Nothing else sets a level: the military level every consumer reads (map `bkv`,
common._bk_target) is the projection of the response, written here and only here:

    intervene -> 2 (assault: the base kill that finishes before the leader's win; rules/bkcamp)
    disrupt   -> 1 (war on the leader, its villages are the targets; hegemony leader whose win a kill cannot beat)
    accelerate, lead, deny, none -> 0

What it reads (rules/bkill.py, shared per State): the consensus leader (map `bkl`), every faction's padded ETA for ratios
(`bke`), its real days to the nearest enabled finish (`bkd`, a deadline: not padded) and that route (`bkrt`: heg / choam /
gov / none), the routes the game enables (`bken`) and the nearest real finish with no consensus leader needed (`bkn`,
`bkns`).

The response, from the leader's ETA `el` and ours `es` (padded days, the ratio) and the leader's real finish `elr`:
- lead        we are the leader: our own route. No military level.
- accelerate  es <= el x SELF_RACE (x LVL_HYST while it is the incumbent): we race, we do not join a coalition. The one
              edge: the old bkill race edge (1.25) and the old vplan accelerate edge (x1.1) disagreed, so a leader at 10
              days and us at 12 logged `deny` at level 0 while a fresh base was open; the two are one function now.
- intervene   the base kill ends before the leader's real finish (below), level 2.
- disrupt     the kill cannot finish in time and the leader wins by hegemony: cut its economy (pillage / liberate its
              villages: a village is 600 / 1000 hegemony, a special +1000, GENERAL sources), level 1.
- deny        the same for CHOAM / governor: the counter is the market or the charter vote, which no rule implements yet.
              The label alone changes nothing: level 0, no war; the row says `gap` (market / vote) so the missing counter
              is visible instead of looking handled.
- none        no leader.
The days a kill needs depend on the campaign's state (`need`, row field `kd`; lr = the leader's main base life ratio):
- fresh   no campaign runs and the base is whole (lr > VP_DAMAGED): VP_KILL_D x VP_SAFE, the full time incl. setup.
- finish  the base is damaged (lr <= VP_DAMAGED): the remaining hp only, VP_KILL_D x lr x VP_SAFE (healing not read).
- run     our response already is intervene on this leader: VP_KILL_D x lr x VP_KEEP, below the start edge, so deadline
          jitter (45 -> 40 -> 29 days) does not downgrade and relaunch it.
It compares against `elr`, the real days (the +1 day of `bke` is for ratios only).

Persistence (rules/bkstate.py V_*): per faction the incumbent response (`vobj`) with its target (`vtgt`), the fallback it
would take when this one lapses (`vfb`), the next review time (`vrev`) and what it still needs (`vneed`). A response
change, a new target or a due review re-arms the review (VR_REVIEW s, VR_REVIEW_NEAR s while the leader's finish is
imminent); the accelerate hysteresis holds until it. A different leader starts a fresh decision. No base identity is
stored: the campaign target is the leader's main base through `bkl`.

Rows: `bkill` act level (f, lvl, tgt, why = the response, eta_l, eta_s, need, fb) when the response changes, and `vplan`
(f, lead, plan, rl, rs, el, es, kd, hp%, mode, rej, why, lvl; elr real finish, en route mask, need, gap, fb, imm 1 when
the leader's finish is within IMMINENT_D, rev next review, soon / sd the nearest finish with or without a leader) every
VPLAN_LOG s. `plan` and `why` are both the response. VP_KILL_D is read from match 20261216-152618 (its best go: 2528 hp
in about 66 s = 38 hp/s with 3-7 armies inside 80 of a 40000 hp main base, `kstrike` / base-hp rows, match-152618.md):
40000 / 38 / 30 s per day = 35 days of a go that never breaks off; no base died in that match, so it is the best measured
rate, not a kill time. It is longer than the governor charter's 30 days (a base kill never beats that route: deny), so a
fresh intervene needs a leader finish past VP_KILL_D x VP_SAFE. Fails safe: in the trap."""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules import bkstate as bks
from rules.bkstate import BK_T, ETA_MAX, IMMINENT_D

VPLAN_LOG = 60    # s between `vplan` rows per faction
SELF_RACE = 1.25  # our own ETA within this x the leader's: we race, we don't join
LVL_HYST = 1.3    # the race edge holds while accelerate is the incumbent: up to SELF_RACE x this
VP_KILL_D = 35    # days a base kill takes: 40000 hp / 38 hp/s (152618's best go) / 30 s per day
VP_SAFE = 1.25    # a kill that starts must end before the leader's win with this margin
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
    # ---- the numbers (padded ETAs for the ratio, the leader's real finish for the deadline)
    cur = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=cur, src=b.cast(b.call('haxe.ds.ObjectMap.get', bkl, sk), 'ent.Faction'))
    el, es, elr, lr, need, q = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Mov', dst=el, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=es, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=elr, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=lr, src=_ratio(fb, b, 1))
    fb.op('Mov', dst=need, src=_ratio(fb, b, VP_KILL_D * VP_SAFE))
    resp, rl, rs, rj, mode, nd, fbk, gap = (fb.reg(cx.t('String')) for _ in range(8))
    for r_, s_ in ((resp, 'none'), (rl, 'none'), (rs, 'none'), (rj, '-'), (mode, '-'), (nd, '-'), (fbk, '-'), (gap, '-')):
        fb.op('Mov', dst=r_, src=fb.string(s_))
    imm = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=imm, src=b.const('i32', 0))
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
    fb.op('Mov', dst=rq, src=_ratio(fb, b, SELF_RACE))
    fb.op('JFalse', cond=held, offset='v_rq')
    _ne(fb, b, inc, 'accelerate', 'v_rq')
    fb.op('Mov', dst=rq, src=_ratio(fb, b, SELF_RACE * LVL_HYST))
    fb.label('v_rq')
    fb.op('Mul', dst=q, a=el, b=rq)
    fb.op('JSGt', a=es, b=q, offset='v_nrace')
    fb.op('Mov', dst=resp, src=fb.string('accelerate'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_nrace')
    # ---- intervene: the kill days still needed against the leader's real finish
    be = b.call('ent.Faction.get_mainBase', cur)
    fb.op('JNull', reg=be, offset='v_lr')
    fb.op('Mov', dst=lr, src=b.call('ent.Entity.get_lifeRatio', be))
    fb.label('v_lr')
    fb.op('Mul', dst=need, a=lr, b=b.const('f64', VP_KILL_D))
    _ne(fb, b, inc, 'intervene', 'v_nrun')
    fb.op('Mov', dst=mode, src=fb.string('run'))
    fb.op('Mul', dst=need, a=need, b=_ratio(fb, b, VP_KEEP))
    fb.op('JAlways', offset='v_need')
    fb.label('v_nrun')
    fb.op('JSGt', a=lr, b=_ratio(fb, b, VP_DAMAGED), offset='v_full')
    fb.op('Mov', dst=mode, src=fb.string('finish'))
    fb.op('Mul', dst=need, a=need, b=_ratio(fb, b, VP_SAFE))
    fb.op('JAlways', offset='v_need')
    fb.label('v_full')
    fb.op('Mov', dst=need, src=_ratio(fb, b, VP_KILL_D * VP_SAFE))
    fb.op('Mov', dst=mode, src=fb.string('fresh'))
    fb.label('v_need')
    fb.op('JSGt', a=need, b=elr, offset='v_rej')
    fb.op('Mov', dst=resp, src=fb.string('intervene'))
    fb.op('JAlways', offset='v_set')
    fb.label('v_rej')
    fb.op('Mov', dst=rj, src=fb.string('kill'))
    _ne(fb, b, rl, 'heg', 'v_deny')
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
    # a denial's counter (the market for CHOAM, the charter vote for the governor) is not implemented: the gap is named
    skip = _uid('vwh')
    _ne(fb, b, resp, 'deny', skip)
    _ne(fb, b, rl, 'choam', 'v_gv')
    fb.op('Mov', dst=nd, src=fb.string('market'))
    fb.label('v_gv')
    fb.op('Mov', dst=gap, src=nd)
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
    fb.op('JTrue', cond=rch, offset='v_cd')
    otg = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=otg, src=b.cast(b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac)), 'ent.Faction'))
    fb.op('JNotEq', a=otg, b=tg, offset='v_cd')
    rv2 = b.call('haxe.ds.ObjectMap.get', vrev, fb.dyn(fac))
    fb.op('JNull', reg=rv2, offset='v_cd')
    fb.op('SafeCast', dst=q, src=rv2)
    fb.op('JSGte', a=t, b=q, offset='v_cd')
    fb.op('Bool', dst=chg, value=False)
    fb.label('v_cd')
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
                                          ('eta_s', es), ('need', fb.dyn(nd)), ('fb', fb.dyn(fbk))])
    fb.label('v_nolvl')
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
    row = [('f', fb.get(fac, 'kind')), ('plan', fb.dyn(resp)), ('rl', fb.dyn(rl)), ('rs', fb.dyn(rs)), ('el', el),
           ('es', es), ('kd', need), ('hp%', lr), ('mode', fb.dyn(mode)), ('rej', fb.dyn(rj)),
           ('why', fb.dyn(resp)), ('lvl', fb.dyn(lvl)), ('elr', elr), ('en', fb.dyn(en)), ('need', fb.dyn(nd)),
           ('gap', fb.dyn(gap)), ('fb', fb.dyn(fbk)), ('imm', fb.dyn(imm)), ('rev', rev), ('soon', fb.get(soon, 'kind')),
           ('sd', sd)]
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
