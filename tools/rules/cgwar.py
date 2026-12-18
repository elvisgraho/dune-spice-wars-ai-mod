"""`aimod_cgwar(fac, x)`: what a war of faction `fac` with faction `x` is worth to it, read by the Diplomatic Congresses vote
(rules/ballotviews.py `_judge_congress`, docs/AI-POLICY.md "Diplomatic Congresses"). The vote's winner is forced into peace
with every player it is not at peace with (`Faction_ForceTruce`, docs/REVERSING.md), so a faction asks which of its own wars
a candidate's win would end and whether it wants them ended:

- +1 a war worth keeping: `x` is the leader our victory response targets (pair stance 1: the base kill and its coalition),
  or we hold a siege on `x` (pair map `psh`: one of our Military orders on a structure of `x` in Engage / Action, set by
  `aimod_pstance` and only while none of our structures is besieged), or none of our structures is besieged and our army
  power on the field (`fpow`) exceeds `x`'s: a war we are winning, or `x` is a racer (the public leader or in the late
  Hegemony band, rules/racewar.py) and we are not one: the war is the pressure on the race and ends only for a besieged
  structure (the unfavourable power of a trailer against a racer is why it fights at all; a peace would let the racer run);
- -1 a war we want ended: one of our structures is besieged now (pair map `pbs`: peace may save it, the peace gate's own
  rule, docs/AI-POLICY.md §3b), or `x`'s visible power is not below ours (`x` not a racer);
- 0 not at war with `x` (or `x` is us, gone, or without a main base).

The stance is called first, so `psh` / `pbs` are as fresh as this call. Public facts and our own state only: `x`'s plans are
never read."""
from rules.common import *  # noqa: F401,F403
from rules.pairs import _pair_map, ST_LEADER
from rules.racewar import emit_racer


def build_cg_war(cx, helpers, stance, fpow, new_ids):
    """Build `aimod_cgwar(fac, x) -> i32` (see the module doc) and publish it as helpers['cgwar']."""
    i32, f64 = cx.t('i32'), cx.t('f64')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], i32)
    b = B(fb)
    res = fb.reg(i32)
    fb.op('Mov', dst=res, src=b.const('i32', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JEq', a=0, b=1, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', 1), offset='end')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, 1), offset='end')
    stc = fb.reg(i32)
    fb.op('Call2', dst=stc, fun=stance, arg0=0, arg1=1)  # also rewrites `psh` / `pbs` for this pair
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'pbs', 0), fb.dyn(1)), offset='unw')
    fb.op('JEq', a=stc, b=b.const('i32', ST_LEADER), offset='keep')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'psh', 0), fb.dyn(1)), offset='keep')
    # a trailer's war on a racer is the race's pressure, however the armies compare (racers fight each other on the power test)
    emit_racer(fb, b, cx, st, 0, 'rcr')
    emit_racer(fb, b, cx, st, 1, 'keep')
    fb.label('rcr')
    mp, ep = fb.reg(f64), fb.reg(f64)
    fb.op('Call2', dst=mp, fun=fpow, arg0=0, arg1=0)
    fb.op('Call2', dst=ep, fun=fpow, arg0=1, arg1=0)
    fb.op('JSGt', a=mp, b=ep, offset='keep')
    fb.label('unw')
    fb.op('Mov', dst=res, src=b.const('i32', -1))
    fb.op('JAlways', offset='end')
    fb.label('keep')
    fb.op('Mov', dst=res, src=b.const('i32', 1))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    helpers['cgwar'] = fid
    return fid
