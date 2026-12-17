"""The one coalition member that prepares the base-kill kit (Landsraad 2 agents, Defense Breaches / Administrative
Burden purchases).

A member's plan level, held operations and agent levels are its own private state (AI-POLICY: a rival's plan is never
read). So "never stacked" is decided by a rule every member evaluates the same way from what any player sees (who is at
war with the leader, in the state's faction order) and from the two posts the members already make for the base kill
(like the muster's power posts): `bckb` (holds or has started Defense Breaches) and `bcl2` (its Landsraad level is 2:
it can buy the kit now). Among the factions publicly at war with the leader the preparer is the first with a fresh kit
post, else the one with the most Intel among those with a fresh Landsraad 2 post (`bcin`, posted with `bcl2`: the closest to
the 500 Intel Defense Breaches costs; killplan 590cda3d, first in order gave the role to Harkonnen at 260 Intel while Fremen,
at 462, spent its Intel on 100-Intel operations as a non-preparer), else the first in order. A member that cannot reach Landsraad 2
(all agents placed elsewhere, 151125: Harkonnen at 0 for 1000 s) therefore yields to one that has it (Fremen), and a member
already holding the kit keeps the role. Each member checks only itself against that result, so they agree.
"""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403


def land_level(fb, b, cx, fac):
    """i32 register: `fac`'s own Landsraad infiltration level (0 when it has no spy manager)."""
    gaf = cx.fn('$HSpying.getAssignmentFromInfiltration')
    gaf_a = [a_.value for a_ in cx.code.types[gaf.type.value].definition.args]
    gcl = cx.fn('logic.faction.SpyManager.getCurrentLevel')
    gcl_a = [a_.value for a_ in cx.code.types[gcl.type.value].definition.args]
    tn, rn = fb.reg(gaf_a[1]), fb.reg(gcl_a[2])
    fb.op('Null', dst=tn)
    fb.op('Null', dst=rn)
    lv = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=lv, src=b.const('i32', 0))
    done = _uid('ll')
    spm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=spm, offset=done)
    asg = fb.reg(cx.code.types[gaf.type.value].definition.ret.value)
    fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string('ILandsraad'), arg1=tn)
    fb.op('Call3', dst=lv, fun=gcl.findex.value, arg0=spm, arg1=asg, arg2=rn)
    fb.label(done)
    return lv


def post_land(fb, b, cx, fac, t):
    """Post (map `bcl2` faction -> pass time) while `fac`'s Landsraad level is 2 or more, remove it otherwise."""
    mp = _global_map(fb, b, cx, bks.LAND_L2)
    ip = _global_map(fb, b, cx, bks.KIT_INTEL)
    lv = land_level(fb, b, cx, fac)
    no, done = _uid('pln'), _uid('pld')
    fb.op('JSLt', a=lv, b=b.const('i32', 2), offset=no)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', ip, fb.dyn(fac), fb.dyn(b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL))))
    fb.op('JAlways', offset=done)
    fb.label(no)
    b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', ip, fb.dyn(fac))
    fb.label(done)


def kit_preparer(fb, b, cx, state, fac, bkl, no):
    """Fall through when `fac` prepares the kit against leader `bkl`; jump to `no` when `fac` is not at war with it or
    another faction publicly at war with it ranks before (module doc). Reads State.factions, areAtWar and the two posts."""
    u = _uid('kp')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, bkl), offset=no)
    fs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset=no)
    t = b.field(state, 'time')
    best = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=best)
    bt, tr = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=bt, src=b.const('i32', -1))
    bi, ci = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # Intel of the best so far / of this candidate (rank 1 ties)
    fb.op('Mov', dst=bi, src=b.const('f64', 0))
    q = fb.reg(cx.t('f64'))
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(u)
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset=u + 'd')
    f = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=f, offset=u)
    fb.op('JEq', a=f, b=bkl, offset=u)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, f, bkl), offset=u)
    fb.op('Mov', dst=tr, src=b.const('i32', 0))
    for name, rank in ((bks.LAND_L2, 1), (bks.KIT_BREACH, 2)):
        nx = _uid('kpn')
        pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name), fb.dyn(f))
        fb.op('JNull', reg=pv, offset=nx)
        fb.op('SafeCast', dst=q, src=pv)
        fb.op('Sub', dst=q, a=t, b=q)
        fb.op('JSGt', a=q, b=b.const('f64', bks.PREP_FRESH), offset=nx)
        fb.op('Mov', dst=tr, src=b.const('i32', rank))
        fb.label(nx)
    fb.op('Mov', dst=ci, src=b.const('f64', 0))
    iv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KIT_INTEL), fb.dyn(f))
    fb.op('JNull', reg=iv, offset=u + 'ni')
    fb.op('SafeCast', dst=ci, src=iv)
    fb.label(u + 'ni')
    fb.op('JSLt', a=tr, b=bt, offset=u)
    fb.op('JSGt', a=tr, b=bt, offset=u + 'tk')
    fb.op('JNotEq', a=tr, b=b.const('i32', 1), offset=u)  # a tie: the first of a kit rank keeps it; rank 1 goes to the most Intel
    fb.op('JSLte', a=ci, b=bi, offset=u)
    fb.label(u + 'tk')
    fb.op('Mov', dst=bt, src=tr)
    fb.op('Mov', dst=bi, src=ci)
    fb.op('Mov', dst=best, src=f)
    fb.op('JAlways', offset=u)
    fb.label(u + 'd')
    fb.op('JNotEq', a=best, b=fac, offset=no)
