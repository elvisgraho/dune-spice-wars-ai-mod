"""Press readiness helpers shared by strat.py (press pick / keep) and raid.py (leader-village raids): which armies the base
campaign holds, an army's reach to a press village, and whether an army may launch (campaign hold, spare / release stamps,
supply budget). Split out of strat.py (rule size limit)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target
from rules import bkstate as bks
from rules.bkcamp.shared import _arrive_gate


def _camp_holds(fb, b, cx, fac, ve, held, base):
    """held (bool register) = True when the base-kill campaign is past attrition and village ve is its leader's: fac is a member
    (level >= 2), the campaign bound to the leader's base is live (a member ran it within BK_LIVE_T, map `bcseen`: the phase map
    keeps a stale phase) and in muster, go or regroup. `base` (Entity register) = that base. The campaign then counts and
    claims the armies its arrival gate (bkcamp `_arrive_gate`) admits; every other army of the member is free for the leader's
    villages (`_launch_ready`: a press takes only an army the gate refuses; the keep `camp` drop releases a walking press that
    holds an admitted one). Attrition (phase 0) and a faction outside the campaign leave all armies to the press."""
    u = _uid('cph')
    fb.op('Bool', dst=held, value=False)
    fb.op('Null', dst=base)
    bkt = _bk_target(fb, b, cx, fac, u + 'n')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=bkt, offset=u + 'n')
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=u + 'n')
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JSLt', a=li, b=b.const('i32', 2), offset=u + 'n')
    cb = bks.camp_base(fb, b, cx, fac, bkt, u + 'n')
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cb))
    fb.op('JNull', reg=pv, offset=u + 'n')
    ph = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ph, src=pv)
    fb.op('JEq', a=ph, b=b.const('i32', 0), offset=u + 'n')
    age = _age(fb, b, cx, _global_map(fb, b, cx, bks.SEEN), cb, b.field(_state(fb, b, cx), 'time'), u + 'n')
    fb.op('JSGt', a=age, b=b.const('f64', BK_LIVE_T), offset=u + 'n')
    fb.op('Mov', dst=base, src=cb)
    fb.op('Bool', dst=held, value=True)
    fb.label(u + 'n')


def _press_reach(fb, b, cx, fac, ve, prr):
    """prr = how far from village ve a spare army may stand and still count for the press: PRESS_R, BK_PRESS_R for
    the base-kill leader's village, BK_ATT_PRESS_R while the campaign's bound base is in attrition (phase 0: its
    reachable power Pm is under the muster entry bar, so the base is out of reach and the leader's villages are the
    denial; the walk is still bounded by `_launch_ready`'s supply budget). Muster and later phases (the armies are the
    campaign's claims) read BK_PRESS_R again. The pick, the keep and raid's launch use this one reach."""
    u = _uid('prr')
    fb.op('Mov', dst=prr, src=b.const('f64', PRESS_R))
    bkt = _bk_target(fb, b, cx, fac, u + 'nb')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=bkt, offset=u + 'nb')
    fb.op('Mov', dst=prr, src=b.const('f64', BK_PRESS_R))
    cb = bks.camp_base(fb, b, cx, fac, bkt, u + 'nb')
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cb))
    fb.op('JNull', reg=pv, offset=u + 'att')  # no phase yet: attrition
    ph = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ph, src=pv)
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset=u + 'nb')
    fb.label(u + 'att')
    fb.op('Mov', dst=prr, src=b.const('f64', BK_ATT_PRESS_R))
    fb.label(u + 'nb')


def _launch_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, skip, sup_skip=None, hold_skip=None):
    """Jump to `skip` unless army y is one a siege launch on village ve can take: not fighting, raidable (no order of
    another kind) and within the supply budget of the walk (aimod_raidsup; sd = our land's distance to ve). One test
    for the press pick, the keep (`_press_force`) and raid's count and selection (rules/raid.py). `sup_skip`: where an army
    that fails only the supply budget goes (the `bkpress` diagnostic counts those apart), else `skip`; `hold_skip`: likewise for an army
    the live campaign holds (admitted by its gate and not spare)."""
    u = _uid('lrd')
    ok = fb.reg(cx.t('bool'))
    # a live campaign past attrition keeps every army its arrival gate admits (the muster counts and claims it): only an army the
    # gate refuses (below BC_DEP_LIFE, or cannot arrive at the ring with enough supply) may take a leader village
    chd = fb.reg(cx.t('bool'))
    chb = fb.reg(cx.t('ent.Entity'))
    cho = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=cho, src=b.call('ent.Entity.get_owner', y))
    _camp_holds(fb, b, cx, cho, ve, chd, chb)
    fb.op('JFalse', cond=chd, offset=u + 'nh')
    # an army the campaign left unclaimed as spare (member.py quota `spo` / `spq`: beyond this member's share of BC_SPARE_K x the go
    # bar, no strike committed) or the kit wait release freed (muster.py) is free for the leader's villages while its stamp is fresh
    tnow = b.field(_state(fb, b, cx), 'time')
    spa = _age(fb, b, cx, _global_map(fb, b, cx, bks.SPARE_ARMY), y, tnow, u + 'ns')
    fb.op('JSLte', a=spa, b=b.const('f64', SPARE_FRESH), offset=u + 'sf')
    fb.label(u + 'ns')
    rla = _age(fb, b, cx, _global_map(fb, b, cx, bks.REL_ARMY), y, tnow, u + 'nr')
    fb.op('JSLte', a=rla, b=b.const('f64', SPARE_FRESH), offset=u + 'sf')
    fb.label(u + 'nr')
    fb.op('JAlways', offset=u + 'sg')
    # a fresh stamp frees the army only while the go is not on: a stamp left from muster / regroup must not let a press take a go army
    fb.label(u + 'sf')
    spp = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(chb))
    fb.op('JNull', reg=spp, offset=u + 'nh')
    spi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=spi, src=spp)
    fb.op('JNotEq', a=spi, b=b.const('i32', 2), offset=u + 'nh')
    fb.label(u + 'sg')
    _arrive_gate(fb, b, cx, helpers, y, chb, u + 'nh', u + 'ag')
    fb.op('JAlways', offset=hold_skip or skip)
    fb.label(u + 'nh')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', y), offset=skip)
    fb.op('Call2', dst=ok, fun=raidable, arg0=y, arg1=orders)
    fb.op('JFalse', cond=ok, offset=skip)
    rdo = fb.reg(cx.t('bool'))  # an owned village: a worm ride may carry the army there (ride.py `npil`)
    fb.op('Bool', dst=rdo, value=False)
    fb.op('JNull', reg=b.call('ent.Entity.get_owner', ve), offset=u + 'n')
    fb.op('Bool', dst=rdo, value=True)
    fb.label(u + 'n')
    tdy = fb.reg(cx.t('f64'))  # the walk's supply distance: deep desert at its real drain (rules/travel.py)
    fb.op('Call2', dst=tdy, fun=helpers['trip'], arg0=y, arg1=ve)
    fb.op('CallN', dst=ok, fun=helpers['raidsup'], args=[y, tdy, sd, rdo, ve])
    fb.op('JFalse', cond=ok, offset=sup_skip or skip)


def _army_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, skip, sup_skip=None, hold_skip=None):
    """The press's test for a spare army (pick and keep): the launch's (`_launch_ready`)."""
    _launch_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, skip, sup_skip, hold_skip)
