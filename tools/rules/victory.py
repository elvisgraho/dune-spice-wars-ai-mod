"""Victory planner (docs/AI-POLICY.md "Victory planner"; extends rules/bkill.py, which owns the win ETAs).

The game offers three wins (docs/REVERSING.md victory readers): hegemony 30000, CHOAM above 50% of the shares, and the
Governor charter held for 30 days (the Landsraad route). bkill's pass 2 computes every faction's ETA in game days as
the minimum of the three and stores which route set it (map `bkrt`: faction -> "heg" / "choam" / "gov" / "none").

`emit_vplan` runs once per bkill pass per faction, after the level is computed and before it is stored. From our ETA
`es`, the leader's ETA `el` and the leader's route it picks one plan:
- lead       we are the leader: accelerate our own route (nobody else is racing us to a plan).
- accelerate we win first (es x VP_MARGIN <= el): race, do not join a coalition.
- intervene  the base kill (below) ends before the leader's win: the military plan, level 2 (assault, why intervene).
- disrupt    the kill cannot finish in time (rej `kill`) and the leader wins by hegemony: cut its economy (pillage /
             liberate its villages: a village is 600 / 1000 hegemony, a special +1000, GENERAL sources) = level 1
             (check: war on the leader, the press and the siege scans pick only its villages), never the kill.
- deny       the same for CHOAM / governor: deny the objective (shares, charter vote); level 1.
There is no "lost" plan: a leader a few days from the win is out of reach of a kill, but GENERAL "Close-out pattern"
lists the counters that still work inside it (liberate / pillage / nuke the capture, ceasefire), so it is disrupt / deny.
This module is the one owner of the kill deadline and of level 2 (bkill.py has no ETA edge for assault). The days a kill
needs depend on the campaign's state (`need`, row field `kd`; lr = the leader's main base life ratio):
- fresh   no campaign runs and the base is whole (lr > VP_DAMAGED): VP_KILL_D x VP_SAFE, the full time incl. setup.
- finish  the base is damaged (lr <= VP_DAMAGED): the remaining hp only, VP_KILL_D x lr x VP_SAFE (healing not read).
- run     our campaign already targets this leader (map `vpt`: faction -> the leader it intervenes on): VP_KILL_D x lr x
          VP_KEEP, below the start edge, so deadline jitter (45 -> 40 -> 29 days) does not downgrade and relaunch it.
A campaign that falls under its `run` need drops to disrupt / deny and must clear the `fresh` edge to start again.
The `vplan` row (f, lead, plan, rl, rs, el, es, kd, hp, mode, rej, why, lvl) is emitted every VPLAN_LOG s per faction
after the level is applied, so `lvl` / `why` are the stored level and reason.
VP_KILL_D is read from match 20261216-152618 (its best go: 2528 hp in about 66 s = 38 hp/s with 3-7 armies inside 80
of a 40000 hp main base, `kstrike` / base-hp rows, match-152618.md): 40000 / 38 / 30 s per day = 35 days of a go that
never breaks off; no base died in that match, so it is the best measured rate, not a kill time. It is longer than the
governor charter's 30 days (a base kill never beats that route: deny), so a fresh intervene needs a leader ETA past
VP_KILL_D x VP_SAFE. Fails safe: in the bkill tick's trap."""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers

VPLAN_LOG = 60    # s between `vplan` rows per faction
VP_MARGIN = 1.1   # we win first when our ETA x this <= the leader's
VP_KILL_D = 35    # days a base kill takes: 40000 hp / 38 hp/s (152618's best go) / 30 s per day
VP_SAFE = 1.25    # a kill that starts must end before the leader's win with this margin
VP_KEEP = 0.8     # a running campaign continues while the remaining kill x this still fits (hysteresis below VP_SAFE)
VP_DAMAGED = 0.7  # leader main base life ratio at or below this: a finish of a damaged base, not a fresh campaign
P_NONE, P_LEAD, P_ACCEL, P_INTERVENE, P_DISRUPT, P_DENY = range(6)


def emit_vplan(fb, b, cx, helpers, fac, cur, el, es, lvl, why):
    """Emit the plan block (see the module doc). `cur` the leader (may be null), `el` / `es` its and our ETA (f64
    registers), `lvl` / `why` the level registers it raises to 2 (intervene)."""
    from rules.common import _global_map, _log_ev, _ratio, _throttle
    bkrt = _global_map(fb, b, cx, 'bkrt')
    pc = fb.reg(cx.t('i32'))
    pn, rl, rs, rj = (fb.reg(cx.t('String')) for _ in range(4))
    q, lr, need = (fb.reg(cx.t('f64')) for _ in range(3))
    mode = fb.reg(cx.t('String'))
    fb.op('Mov', dst=lr, src=_ratio(fb, b, 1))
    fb.op('Mov', dst=need, src=_ratio(fb, b, VP_KILL_D * VP_SAFE))
    fb.op('Mov', dst=mode, src=fb.string('-'))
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
    # kill days still needed: remaining base life x VP_KILL_D, per the campaign state (module doc)
    vpt = _global_map(fb, b, cx, 'vpt')
    fb.op('Mov', dst=lr, src=_ratio(fb, b, 1))
    be = b.call('ent.Faction.get_mainBase', cur)
    fb.op('JNull', reg=be, offset='vp_lr')
    fb.op('Mov', dst=lr, src=b.call('ent.Entity.get_lifeRatio', be))
    fb.label('vp_lr')
    fb.op('Mul', dst=need, a=lr, b=b.const('f64', VP_KILL_D))
    tv = b.call('haxe.ds.ObjectMap.get', vpt, fb.dyn(fac))
    fb.op('JNull', reg=tv, offset='vp_nrun')
    fb.op('JNotEq', a=b.cast(tv, 'ent.Faction'), b=cur, offset='vp_nrun')
    fb.op('Mov', dst=mode, src=fb.string('run'))
    fb.op('Mul', dst=need, a=need, b=_ratio(fb, b, VP_KEEP))
    fb.op('JAlways', offset='vp_need')
    fb.label('vp_nrun')
    fb.op('JSGt', a=lr, b=_ratio(fb, b, VP_DAMAGED), offset='vp_full')
    fb.op('Mov', dst=mode, src=fb.string('finish'))
    fb.op('Mul', dst=need, a=need, b=_ratio(fb, b, VP_SAFE))
    fb.op('JAlways', offset='vp_need')
    fb.label('vp_full')
    fb.op('Mov', dst=need, src=_ratio(fb, b, VP_KILL_D * VP_SAFE))
    fb.label('vp_need')
    fb.op('JSGt', a=need, b=el, offset='vp_rej')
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
    # the plan sets the level (the one place level 2 is decided); `vpt` remembers a running campaign's target
    vpt2 = _global_map(fb, b, cx, 'vpt')
    fb.op('JEq', a=pc, b=b.const('i32', P_INTERVENE), offset='vp_set')
    b.call('haxe.ds.ObjectMap.remove', vpt2, fb.dyn(fac))
    fb.op('JAlways', offset='vp_log')
    fb.label('vp_set')
    b.call('haxe.ds.ObjectMap.set', vpt2, fb.dyn(fac), fb.dyn(cur))
    fb.op('Mov', dst=lvl, src=b.const('i32', 2))
    fb.op('Mov', dst=why, src=fb.string('intervene'))
    fb.label('vp_log')
    _throttle(fb, b, cx, 'vplanl', fac, VPLAN_LOG, 'vp_end')
    row = [('f', fb.get(fac, 'kind')), ('plan', fb.dyn(pn)), ('rl', fb.dyn(rl)), ('rs', fb.dyn(rs)), ('el', el),
           ('es', es), ('kd', need), ('hp%', lr), ('mode', fb.dyn(mode)), ('rej', fb.dyn(rj)),
           ('why', fb.dyn(why)), ('lvl', fb.dyn(lvl))]
    fb.op('JNull', reg=cur, offset='vp_nolead')
    _log_ev(fb, b, cx, helpers, 'vplan', row[:1] + [('lead', fb.get(cur, 'kind'))] + row[1:])
    fb.op('JAlways', offset='vp_end')
    fb.label('vp_nolead')
    _log_ev(fb, b, cx, helpers, 'vplan', row)
    fb.label('vp_end')
