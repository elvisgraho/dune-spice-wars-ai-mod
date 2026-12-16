"""Victory planner (docs/AI-POLICY.md "Victory planner"; extends rules/bkill.py, which owns the win ETAs).

The game offers three wins (docs/REVERSING.md victory readers): hegemony 30000, CHOAM above 50% of the shares, and the
Governor charter held for 30 days (the Landsraad route). bkill's pass 2 computes every faction's ETA in game days as
the minimum of the three and stores which route set it (map `bkrt`: faction -> "heg" / "choam" / "gov" / "none").

`emit_vplan` runs once per bkill pass per faction, after the level is computed and before it is stored. From our ETA
`es`, the leader's ETA `el` and the leader's route it picks one plan:
- lead       we are the leader: accelerate our own route (nobody else is racing us to a plan).
- accelerate we win first (es x VP_MARGIN <= el): race, do not join a coalition.
- intervene  a base kill (VP_KILL_D days) ends before the leader's win with VP_SAFE margin: the military plan.
- disrupt    the base kill cannot finish in time (rej `kill`) and the leader wins by hegemony: cut its economy
             (pillage / liberate its villages: a village is 600 / 1000 hegemony, a special +1000, GENERAL sources).
- deny       the same for CHOAM / governor: deny the objective (shares, charter vote).
There is no "lost" plan: a leader a few days from the win is out of reach of a kill, but GENERAL "Close-out pattern"
lists the counters that still work inside it (liberate / pillage / nuke the capture, ceasefire), so it is disrupt / deny.
The `vplan` row (f, lead, plan, rl, rs, el, es, kd, rej, lvl) is emitted every VPLAN_LOG s per faction. Plan
`intervene` raises the plan level to assault (2, why `vplan`); every other plan only logs.
VP_KILL_D is read from match 20261216-152618 (its best go: 2528 hp in about 66 s = 38 hp/s with 3-7 armies inside 80
of a 40000 hp main base, `kstrike` / base-hp rows, match-152618.md): 40000 / 38 / 30 s per day = 35 days of a go that
never breaks off; no base died in that match, so it is the best measured rate, not a kill time. It is longer than the
governor charter's 30 days (a base kill never beats that route: deny) and longer than ASSAULT_ETA (30 days), so intervene
is what starts the assault early enough. Fails safe: in the bkill tick's trap."""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers

VPLAN_LOG = 60    # s between `vplan` rows per faction
VP_MARGIN = 1.1   # we win first when our ETA x this <= the leader's
VP_KILL_D = 35    # days a base kill takes: 40000 hp / 38 hp/s (152618's best go) / 30 s per day
VP_SAFE = 1.25    # the kill must end before the leader's win with this margin
P_NONE, P_LEAD, P_ACCEL, P_INTERVENE, P_DISRUPT, P_DENY = range(6)


def emit_vplan(fb, b, cx, helpers, fac, cur, el, es, lvl, why):
    """Emit the plan block (see the module doc). `cur` the leader (may be null), `el` / `es` its and our ETA (f64
    registers), `lvl` / `why` the level registers it may raise."""
    from rules.common import _global_map, _log_ev, _ratio, _throttle
    bkrt = _global_map(fb, b, cx, 'bkrt')
    pc = fb.reg(cx.t('i32'))
    pn, rl, rs, rj = (fb.reg(cx.t('String')) for _ in range(4))
    q = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pc, src=b.const('i32', P_NONE))
    for r_, s_ in ((pn, 'none'), (rl, 'none'), (rs, 'none'), (rj, '-')):
        fb.op('Mov', dst=r_, src=fb.string(s_))

    def plan(code, name):
        fb.op('Mov', dst=pc, src=b.const('i32', code))
        fb.op('Mov', dst=pn, src=fb.string(name))

    fb.op('JNull', reg=cur, offset='vp_act')
    rv = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(cur))
    fb.op('JNull', reg=rv, offset='vp_rs')
    fb.op('Mov', dst=rl, src=b.cast(rv, 'String'))
    fb.label('vp_rs')
    sv = b.call('haxe.ds.ObjectMap.get', bkrt, fb.dyn(fac))
    fb.op('JNull', reg=sv, offset='vp_pl')
    fb.op('Mov', dst=rs, src=b.cast(sv, 'String'))
    fb.label('vp_pl')
    fb.op('JNotEq', a=cur, b=fac, offset='vp_nl')
    plan(P_LEAD, 'lead')
    fb.op('JAlways', offset='vp_act')
    fb.label('vp_nl')
    fb.op('Mul', dst=q, a=es, b=_ratio(fb, b, VP_MARGIN))
    fb.op('JSGt', a=q, b=el, offset='vp_stop')
    plan(P_ACCEL, 'accelerate')
    fb.op('JAlways', offset='vp_act')
    fb.label('vp_stop')
    fb.op('Mov', dst=q, src=_ratio(fb, b, VP_KILL_D * VP_SAFE))
    fb.op('JSGt', a=q, b=el, offset='vp_rej')
    plan(P_INTERVENE, 'intervene')
    fb.op('JAlways', offset='vp_act')
    fb.label('vp_rej')
    fb.op('Mov', dst=rj, src=fb.string('kill'))
    fb.op('JNotEq', a=b.call('String.__compare', rl, fb.dyn(fb.string('heg'))), b=b.const('i32', 0), offset='vp_deny')
    plan(P_DISRUPT, 'disrupt')
    fb.op('JAlways', offset='vp_act')
    fb.label('vp_deny')
    plan(P_DENY, 'deny')
    fb.label('vp_act')
    fb.op('JNotEq', a=pc, b=b.const('i32', P_INTERVENE), offset='vp_log')
    fb.op('JSGte', a=lvl, b=b.const('i32', 2), offset='vp_log')
    fb.op('Mov', dst=lvl, src=b.const('i32', 2))
    fb.op('Mov', dst=why, src=fb.string('vplan'))
    fb.label('vp_log')
    _throttle(fb, b, cx, 'vplanl', fac, VPLAN_LOG, 'vp_end')
    kd = b.const('f64', VP_KILL_D)
    row = [('f', fb.get(fac, 'kind')), ('plan', fb.dyn(pn)), ('rl', fb.dyn(rl)), ('rs', fb.dyn(rs)), ('el', el),
           ('es', es), ('kd', kd), ('rej', fb.dyn(rj)), ('lvl', fb.dyn(lvl))]
    fb.op('JNull', reg=cur, offset='vp_nolead')
    _log_ev(fb, b, cx, helpers, 'vplan', row[:1] + [('lead', fb.get(cur, 'kind'))] + row[1:])
    fb.op('JAlways', offset='vp_end')
    fb.label('vp_nolead')
    _log_ev(fb, b, cx, helpers, 'vplan', row)
    fb.label('vp_end')
