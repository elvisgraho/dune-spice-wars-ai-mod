"""Assassination of a racer to 30k Hegemony (AI-POLICY "Assassination of a racer").

Engine facts (decompiled, killplan 153731): `Spying.checkAssassinationTarget` runs only for a Statecraft AI (> 5 agents) and
picks its target by `HScoring.factions`; the `Assassination` / `InfiltrationCells` candidates exist for ANY AI type once
`Spying.assassinationTarget` equals the mission's target (filter closure f41384), and the rest is vanilla's: cells (100
Intel, Faction level 1), the start (500 Intel + 1000 Solari, Faction level 3 on the target + level 1 in each other category),
assassins walking to the cells, progress (`updateAssassinations`: over `Assassination_Score_Required` the target is out of the
match, `State.losePlayer(target, Assassinated)`). Vanilla's `assassination needs no war` holds (REVERSING "Assassination
against us": `build_order_nowar`). So the decision is the target: a faction whose victory decision (`vtgt`, else `vtg2`)
names a racer to 30k that will not finish before an assassination can complete takes it as `assassinationTarget`, whatever
its AI type, and agent steering (agents.py) and the purchase scores (loadouts.py) follow from the map ASN_TARGET.

The time an assassination needs, from data constants: `ASN_LEAD_D` (agents re-picked at the reroll, cells placed, assassin
walk) + the run (`Assassination_Score_Required` / (`Assassination_Progress_Per_Agent` x 3 agents on the target, x
`ASN_RUN_K` for its counter-intel agents) + the Intel still missing for the cells and the start at what 3 agents on the
target's Faction category produce (`IFaction` productionPerAgent, per day). Taken only when the racer's days to its Hegemony
finish (map ROUTE_HEG) cover it, with at least ASN_AGENTS agents (the required levels' sum). A running assassination is never
retargeted; a target that stops being a racer is dropped before the start."""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403
from rules.vgate import vanilla_gate_path


def _const(cid):
    return next(r['value'] for r in game_rows('constant') if r['id'] == cid)


_ASN = next(r for r in game_rows('mission') if r['id'] == 'Assassination')
_CELLS = next(r for r in game_rows('mission') if r['id'] == 'InfiltrationCells')
_FAC = next(r for r in game_rows('infiltration') if r['id'] == 'IFaction')
ASN_AGENTS = sum(q['level'] for q in _ASN['requiredLevels'])  # 3 on the target + 1 in each other category
ASN_FAC_AGENTS = next(q['level'] for q in _ASN['requiredLevels'] if q['category'] == 'IFaction')
ASN_INTEL = sum(q['qty'] for m in (_ASN, _CELLS) for q in m['cost'] if q['res'] == 'Intel')
ASN_INTEL_DAY = next(q['qty'] for q in _FAC['productionPerAgent'] if q['res'] == 'Intel') * ASN_FAC_AGENTS  # per day
ASN_RUN_D = _const('Assassination_Score_Required') / (_const('Assassination_Progress_Per_Agent') * ASN_FAC_AGENTS)
ASN_RUN_K = 1.5    # the target's counter-intel agents slow the run (Assassination_Progress_Per_CounterAgent): margin, not a number
ASN_LEAD_D = 15    # days: the agent reroll (AI_Spying_RerollAgents_Cooldown_Days, 10 on Hard), cells placed, the assassin's walk


def emit_race(fb, b, cx, sp, f, race, eta, need, done):
    """Inside `checkAssassinationTarget`'s wrapper after vanilla ran: register `sp` is the Spying, `f` its faction. Sets
    `race` (i32, 1 = the target is ours by this rule), `eta` / `need` (f64, days: the racer's finish, the assassination)
    for the `opatg` row; jumps to `done` when nothing is to be changed."""
    vanilla_gate_path(fb, b, sp, ('f',), done)  # rules/vgate.py: a vanilla faction keeps vanilla's target
    spm = b.call('ent.Faction.get_spyManager', f)
    fb.op('JNull', reg=spm, offset=done)
    fb.op('JTrue', cond=b.call('logic.faction.SpyManager.isAssassinating', spm), offset=done)  # never retarget a running one
    asn = _global_map(fb, b, cx, bks.ASN_TARGET)
    own = b.cast(b.call('haxe.ds.ObjectMap.get', asn, fb.dyn(f)), 'ent.Faction')
    cur = b.field(sp, 'assassinationTarget')
    t1 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(f)), 'ent.Faction')
    t2 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT2), fb.dyn(f)), 'ent.Faction')
    # our own pick stays while it is still a racer of our decision (the setup's agents and Intel are spent)
    keep = _uid('arkeep')
    fb.op('JNull', reg=own, offset=keep)
    fb.op('JNotEq', a=cur, b=own, offset=keep)
    fb.op('JEq', a=own, b=t1, offset=done)
    fb.op('JEq', a=own, b=t2, offset=done)
    fb.label(keep)
    want = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=want)
    fb.op('Mov', dst=race, src=b.const('i32', 0))
    nag = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nag, src=b.call('logic.faction.SpyManager.getCurrentAgentsNb', spm))
    gap = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=gap, a=b.const('f64', ASN_INTEL), b=b.call('ent.Faction.getResource', f, b.const('i32', RES_INTEL)))
    ag_ = _uid('arg')
    fb.op('JSGte', a=gap, b=b.const('f64', 0), offset=ag_)
    fb.op('Mov', dst=gap, src=b.const('f64', 0))
    fb.label(ag_)
    fb.op('SDiv', dst=need, a=gap, b=b.const('f64', ASN_INTEL_DAY))
    fb.op('Add', dst=need, a=need, b=b.const('f64', ASN_LEAD_D + ASN_RUN_D * ASN_RUN_K))
    for t in (t1, t2):
        nx = _uid('arn')
        fb.op('JNotNull', reg=want, offset=nx)
        fb.op('JNull', reg=t, offset=nx)
        fb.op('JEq', a=t, b=f, offset=nx)
        ev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_HEG), fb.dyn(t))
        fb.op('JNull', reg=ev, offset=nx)  # not on the Hegemony route: no racer
        fb.op('SafeCast', dst=eta, src=ev)
        fb.op('JSLt', a=eta, b=need, offset=nx)  # it finishes before an assassination can
        fb.op('JSLt', a=nag, b=b.const('i32', ASN_AGENTS), offset=nx)
        fb.op('Mov', dst=want, src=t)
        fb.label(nx)
    sk = _uid('ars')
    fb.op('JNotNull', reg=want, offset=sk)
    # no racer to take: drop the target this rule took (an own pick that ended up not a racer, before its start)
    fb.op('JNull', reg=own, offset=done)
    b.call('haxe.ds.ObjectMap.remove', asn, fb.dyn(f))
    fb.op('JNotEq', a=cur, b=own, offset=done)
    nul = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=nul)
    fb.op('SetField', obj=sp, field=cx.field(fb.regs[sp], 'assassinationTarget'), src=nul)
    fb.op('JAlways', offset=done)
    fb.label(sk)
    fb.op('JEq', a=cur, b=want, offset=done)
    b.call('haxe.ds.ObjectMap.set', asn, fb.dyn(f), fb.dyn(want))
    fb.op('SetField', obj=sp, field=cx.field(fb.regs[sp], 'assassinationTarget'), src=want)
    fb.op('Mov', dst=race, src=b.const('i32', 1))
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=cx.fn('logic.ai.Spying.rerollAgentAssignments').findex.value, arg0=sp)  # as vanilla does on a pick
