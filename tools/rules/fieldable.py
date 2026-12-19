"""The armies a siege order can take (`aimod_field`), read by the launch gate's forecast (siege.emit_fc_ratio: gate 1d, the Annex pick's
power drop, capture mode) as its `units`, so our side is the pool the order really draws on, not every army that could walk there.

aimod_field(fac, s, T, kind) -> ArrayObj of fac's armies in the pool of a `kind` siege order on s that are there within T (aimod_eta):
- the pool is the engine's own idle list: `AIUnits.getUnits` with `HAI.getDefaultUnitQueryArgs(kind)` (the call tryArmyAction makes;
  REVERSING "getUnits"): alive, controllable, life MIN_LIFE where it has safe regen, supply MIN_SUPPLY where it has supply, and not in an
  order whose priority is >= the action's `aiPrio` (Annex 3, Pillage / Liberate 1, Raze 4) or in a Military order in Action at a
  besieged structure. An army in a lower-priority order (a Resupply, prio 0) is free, and the siege takes it. Called raw: none of
  the pick's wrappers' rows are written;
- then what the siege pick wrapper (heal/picks.py `_pick_life_wrapper`, tag siege) removes: life under PICK_LIFE, an
  army held by a task claim above SIEGE_P, a harvester; and an army in a fight (killplan 061533: micro owns it, it can't march);
- its walk passes vanilla's siege supply check (aimod_vsupd, the one siege-join and the raid launch ask).
The pick has no distance limit (pickUnits takes the idle list in order until its balance is met), so the pool is every such army in
time, not those near the village. The gate stores it (map `sfp`) with its bar (`sfb`) when it passes, and the siege-join's step 2b adds
from it, nearest first, until the order's side reaches the bar: the order fields what the gate judged. Match 140258, Smugglers' Liberate of Hay-ur: the
gate read ours 765k (every army that could walk there in the window, fc 186) and the order took 11 armies worth 353k vs 411k.
Null on any error (the forecast then counts every army in time, as before)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _claimed


def build_field(cx, helpers):
    gu = cx.fn('logic.ai.AIUnits.getUnits')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('String')], cx.t('hl.types.ArrayObj'))
    b = B(fb)
    from rules import cost  # lazy: rules.cost imports the log helpers of rules.common
    t0 = cost.start(fb, cx)
    res = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=res)
    guard = fb.try_()
    for r_ in (0, 1, 3):
        fb.op('JNull', reg=r_, offset='end')
    ctl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctl, offset='end')
    aiu = b.field(ctl, 'aiUnits')
    fb.op('JNull', reg=aiu, offset='end')
    qa = b.call('$HAI.getDefaultUnitQueryArgs', 3)  # the pick's own query for this kind
    idle = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Call2', dst=idle, fun=gu.findex.value, arg0=aiu, arg1=qa)
    fb.op('JNull', reg=idle, offset='end')
    out = _new_array(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    j = fb.reg(cx.t('i32'))
    ae = fb.reg(cx.t('ent.Entity'))
    ok = fb.reg(cx.t('bool'))
    d = fb.reg(cx.t('f64'))
    a = _army_loop(fb, b, idle, b.field(idle, 'length'), j, 'a', 'ret')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='a')
    fb.op('Mov', dst=ae, src=a)
    # an army in a fight is no part of it: micro / strike / flee own it and it can't march (killplan 061533: Fremen's Annex of Kul-Al'nin
    # lost 3 fighting joiners to Flee / ArmyFight, cancelled in Regroup; the siege-join leaves such an army out too)
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='a')
    # the pick wrapper's own removals: worn, and held by a task claim above a siege
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ae), b=_ratio(fb, b, PICK_LIFE), offset='a')
    _claimed(fb, b, cx, a, b.const('f64', SIEGE_P), t, 'a', 'cfree')
    fb.label('cfree')
    fb.op('Call3', dst=d, fun=helpers['eta'], arg0=0, arg1=ae, arg2=1)
    fb.op('JSGt', a=d, b=2, offset='a')
    fb.op('Call3', dst=ok, fun=helpers['vsupd'], arg0=0, arg1=a, arg2=1)
    fb.op('JFalse', cond=ok, offset='a')
    b.call('hl.types.ArrayObj.push', out, fb.dyn(a))
    fb.op('JAlways', offset='a')
    fb.label('ret')
    fb.op('Mov', dst=res, src=out)
    fb.label('end')
    fb.end_try(guard)
    cost.stop(fb, b, cx, 'hook.field', t0)
    fb.op('Ret', ret=res)
    return fb.build()
