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
the leader's finish is within IMMINENT_D, rev next review, soon / sd the nearest finish with or without a leader, sr / lim
its route and the limit rules/choam.py or rules/council.py publish for it) every
VPLAN_LOG s. `plan` and `why` are both the response. VP_KILL_D is read from match 20261216-152618 (its best go: 2528 hp
in about 66 s = 38 hp/s with 3-7 armies inside 80 of a 40000 hp main base, `kstrike` / base-hp rows, match-152618.md):
40000 / 38 / 30 s per day = 35 days of a go that never breaks off; no base died in that match, so it is the best measured
rate, not a kill time. It is longer than the governor charter's 30 days (a base kill never beats that route: deny), so a
fresh intervene needs a leader finish past VP_KILL_D x VP_SAFE. Fails safe: in the trap."""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules import bkstate as bks
from rules.bkstate import BK_T, DAY, ETA_MAX, IMMINENT_D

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
    row = [('f', fb.get(fac, 'kind')), ('plan', fb.dyn(resp)), ('rl', fb.dyn(rl)), ('rs', fb.dyn(rs)), ('el', el),
           ('es', es), ('kd', need), ('hp%', lr), ('mode', fb.dyn(mode)), ('rej', fb.dyn(rj)),
           ('why', fb.dyn(resp)), ('lvl', fb.dyn(lvl)), ('elr', elr), ('en', fb.dyn(en)), ('need', fb.dyn(nd)),
           ('gap', fb.dyn(gap)), ('fb', fb.dyn(fbk)), ('imm', fb.dyn(imm)), ('rev', rev), ('soon', fb.get(soon, 'kind')),
           ('sd', sd), ('sr', fb.dyn(sr)), ('lim', fb.dyn(lim))]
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
    rows are unreadable (medium map village 600, `ImperialTaxPaid` 1000, `CCT_Spice_Report_Frequency` 25)."""
    try:
        rows = {r['id']: r for r in game_rows('hegemony')}
        vil = next(a['val'] for a in rows['ControlledRegions']['amount'] if a.get('mapType') == 'Medium')
        tax = rows['ImperialTaxPaid']['amount'][0]['val']
        per = next(r['value'] for r in game_rows('constant') if r['id'] == 'CCT_Spice_Report_Frequency')
        return int(vil), int(tax), int(per)
    except (KeyError, StopIteration, IndexError, TypeError):
        return 600, 1000, 25


VH_VILLAGE, VH_TAX, VH_PERIOD = _heg_data()
VH_T = 30          # s between capture scans per faction (the heavy part; the estimate itself runs every pass)
VH_N = 3           # captures kept: the nearest neutral villages to the main base, in that order
VH_TAXES = 3       # spice taxes projected (one per report, the next payable one and the two after it)
ANNEX_DAYS = 1.5   # GENERAL "Siege actions": a neutral village's Annex siege (units in the circle)
VH_ITER = 18       # bisection steps over [0, ETA_MAX] days: 999 / 2^18 days
VH_BIG = 1000000  # days: no such tax / capture
VH_LOG = 60        # s between `vheg` rows per faction
VH_CAPS = ('vhc1', 'vhc2', 'vhc3')  # faction -> game time its k-th capture lands (absent: none); written by the scan
VH_UIDS = ('vhu1', 'vhu2', 'vhu3')   # faction -> `__uid` (i32) of that k-th village; written by the scan
VH_STAT = ('vhs1', 'vhs2', 'vhs3')   # faction -> the k-th capture's verdict (absent: none): 1 counted and saves days, 2 dropped
#                                      (lands after the finish), 3 counted without a saving; rewritten every pass; read by annex/focus.py


def _bisect(fb, b, cx, h, pr, taxes, caps, amt, win, out):
    """out = the smallest days d in [0, ETA_MAX] with h + pr x d + the taxes and captures landed by d >= win (ETA_MAX when
    none): bisection, the sum is non-decreasing in d. taxes / caps: f64 registers of days (VH_BIG: absent); amt: the
    hegemony of one capture (0 counts none)."""
    lo, hi, mid, tot = (fb.reg(cx.t('f64')) for _ in range(4))
    it = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=lo, src=b.const('f64', 0))
    fb.op('Mov', dst=hi, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=it, src=b.const('i32', 0))
    head, below, nxt = _uid('vhb'), _uid('vhl'), _uid('vhn')
    b.loop_head(head)
    fb.op('Add', dst=mid, a=lo, b=hi)
    fb.op('Mul', dst=mid, a=mid, b=_ratio(fb, b, 0.5))
    fb.op('Mul', dst=tot, a=pr, b=mid)
    fb.op('Add', dst=tot, a=tot, b=h)
    for regs, val in ((taxes, VH_TAX), (caps, None)):
        for r_ in regs:
            skip = _uid('vhs')
            fb.op('JSGt', a=r_, b=mid, offset=skip)
            fb.op('Add', dst=tot, a=tot, b=b.const('f64', val) if val is not None else amt)
            fb.label(skip)
    fb.op('JSLt', a=tot, b=b.const('f64', win), offset=below)
    fb.op('Mov', dst=hi, src=mid)
    fb.op('JAlways', offset=nxt)
    fb.label(below)
    fb.op('Mov', dst=lo, src=mid)
    fb.label(nxt)
    fb.op('Incr', dst=it)
    fb.op('JSLt', a=it, b=b.const('i32', VH_ITER), offset=head)
    fb.op('Mov', dst=out, src=hi)


def _scan_captures(fb, b, cx, helpers, x, st, t, skip):
    """The nearest VH_N neutral villages to x's main base: for each the days until it is ours = max(the nearest army's
    arrival (aimod_eta, walking or by airfield), the Authority wait for the cumulative Annex cost of it and the ones
    before it) + ANNEX_DAYS. Writes the landing game time into map VH_CAPS[k] (removed when there is no such village).
    The chosen force is checked here, not through the army-array forecast (which counts every supplied unit)."""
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
    for k, name in enumerate(VH_CAPS):
        best = fb.reg(cx.t('ent.Structure'))
        fb.op('Null', dst=best)
        fb.op('Mov', dst=bd, src=b.const('f64', 10 ** 9))
        fb.op('Mov', dst=j, src=b.const('i32', 0))
        lp, sdone, none, adone, have = (_uid(p) for p in ('vhj', 'vhd', 'vhx', 'vhz', 'vhh'))
        b.loop_head(lp)
        fb.op('JSGte', a=j, b=b.field(vl, 'length'), offset=sdone)
        w = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, j), 'ent.Structure')
        fb.op('Incr', dst=j)
        fb.op('JNull', reg=w, offset=lp)
        fb.op('Mov', dst=we, src=w)
        fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', we), offset=lp)  # neutral villages only
        fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', w), offset=lp)
        for ex in picked:
            fb.op('JEq', a=w, b=ex, offset=lp)
        fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', me, we))
        fb.op('JSGte', a=d, b=bd, offset=lp)
        fb.op('Mov', dst=bd, src=d)
        fb.op('Mov', dst=best, src=w)
        fb.op('JAlways', offset=lp)
        fb.label(sdone)
        fb.op('JNull', reg=best, offset=none)
        # Authority wait for the cumulative cost, the nearest army's arrival, the Annex siege itself
        fb.op('Mov', dst=cost, src=_annex_cost(fb, b, cx, best, x))
        fb.op('Add', dst=cum, a=cum, b=cost)
        fb.op('Sub', dst=days, a=cum, b=stock)
        fb.op('SDiv', dst=days, a=days, b=aprod)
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
        fb.op('Add', dst=days, a=days, b=_ratio(fb, b, ANNEX_DAYS))
        fb.op('Mul', dst=days, a=days, b=b.const('f64', DAY))
        fb.op('Add', dst=days, a=days, b=t)
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, name), fb.dyn(x), fb.dyn(days))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_UIDS[k]), fb.dyn(x),
               fb.dyn(b.cast(fb.get(ve, '__uid'), 'i32')))
        picked.append(best)
        nxt = _uid('vhk')
        fb.op('JAlways', offset=nxt)
        fb.label(none)
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, name), fb.dyn(x))
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, VH_UIDS[k]), fb.dyn(x))
        fb.label(nxt)


def emit_heg_finish(fb, b, cx, helpers, x, st, t, h, prod, fin, win):
    """Emit, in the observation pass for faction register `x`: fin (f64 register, set to -1 first by the caller) = days
    until `x` reaches `win` hegemony. The passive part is the cached net production only (no past tax jump in the rate,
    so the next tax is not added twice); steps are the next payable spice taxes (the report date from
    `SpiceReport.getNextReportDate`, then every VH_PERIOD days; payable = the Spice stock covers `Contracts.getOutValue`;
    VH_TAX each) and the neutral captures that land by then (`_scan_captures`, every VH_T s): a capture that lands after
    the finish counts for nothing, so a plan that needed it is dropped by construction (its Authority stays unreserved
    here; the Annex focus / goal hold own any reservation). Writes `fin` (-1 stays on any failure: the caller falls back
    to the rate formula), map `vhfin0` (the same without captures) and logs `vheg`."""
    guard = fb.try_()
    end = _uid('vhe')
    scan_done = _uid('vhsd')
    _throttle(fb, b, cx, 'vhscan', x, VH_T, scan_done)
    _scan_captures(fb, b, cx, helpers, x, st, t, scan_done)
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
    f0, f1 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _bisect(fb, b, cx, h, pr, tt, cd, b.const('f64', 0), win, f0)  # without any capture
    _bisect(fb, b, cx, h, pr, tt, cd, b.const('f64', VH_VILLAGE), win, f1)  # with those that land in time
    fb.op('Mov', dst=fin, src=f1)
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
    fb.op('Sub', dst=sv, a=f0, b=f1)
    # the verdict per capture slot, every pass (annex/focus.py reads it): 1 saves days, 3 counted without a saving, 2 dropped
    for r_, stat in zip(cd, VH_STAT):
        absent, late, done_, fin_ = _uid('vva'), _uid('vvl'), _uid('vvd'), _uid('vvf')
        mp = _global_map(fb, b, cx, stat)
        fb.op('JSGte', a=r_, b=b.const('f64', ETA_MAX), offset=absent)
        fb.op('JSGt', a=r_, b=f1, offset=late)
        v = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=v, src=b.const('i32', 1))
        fb.op('JSGt', a=sv, b=_ratio(fb, b, 0.001), offset=done_)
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
           ('cn', fb.dyn(cn)), ('cm', fb.dyn(cm_)), ('c1', cd[0]), ('c2', cd[1]), ('c3', cd[2]), ('fin', f1),
           ('fin0', f0), ('sv', sv)]
    _log_ev(fb, b, cx, helpers, 'vheg', row)
    fb.label(end)
    fb.end_try(guard)
