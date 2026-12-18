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
walk) + the run (`Assassination_Score_Required` / (`Assassination_Progress_Per_Agent` x 3 agents on the target x the mean factor of a decay cycle) + the Intel still missing for the cells and the start at what 3 agents on the
target's Faction category produce (`IFaction` productionPerAgent, per day). Taken only when the racer's days to its Hegemony
finish (map ROUTE_HEG) cover it, with at least ASN_AGENTS agents (the required levels' sum). A running assassination is never
retargeted; a target that stops being a racer is dropped before the start."""
import math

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
# `SpyManager.getAssassinationSpeedProgress` = days x Const.valueCache[490] (Assassination_Progress_Per_Agent, 1) x the agents on the
# target x `assassination.factor`; `updateAssassinationFactor` multiplies the factor each tick by exp(Assassination_Progress_Per_CounterAgent
# (-0.065) x the target's counter-intel agents x days): the exposure time per counter-intel agent (the engine's own
# `getAssassinationEstimatedTime` reads the same). It is not a cap: an assassin sent into one of the target's villages
# (`OnAssassinSentEnemyVillage`) calls `resetFactorAssassination` (factor 1), which vanilla's `checkAssassins` does whenever
# the factor is under AI_Assassination_Factor_SendAssassin (needs one of our cells in the target's zones; alert
# "AssassinationFactorReset": the defender must find and remove the remaining cells). The cap is valueCache[492]
# (Assassination_Score_Required, 50); the index of a constant is its row index in the data. Over a decay cycle from 1 to
# the resend threshold t the mean factor is (1 - t) / ln(1 / t), whatever the counter-intel count (unseen: NbAgents is only
# the total); the lowest threshold of the table (Easy) is the slowest case.
_THR = min(v['val'] for r in game_rows('constant') if r['id'] == 'AI_Assassination_Factor_SendAssassin' for v in r['values'])
ASN_FACTOR_MEAN = (1 - _THR) / math.log(1 / _THR)
ASN_RUN_D = _const('Assassination_Score_Required') / (_const('Assassination_Progress_Per_Agent') * ASN_FAC_AGENTS * ASN_FACTOR_MEAN)
ASN_RATE_K = ASN_FAC_AGENTS * _const('Assassination_Progress_Per_Agent') / _const('Assassination_Score_Required')   # share of the cap per day at factor 1, 3 agents
ASN_LEAD_D = 15    # days: the agent reroll (AI_Spying_RerollAgents_Cooldown_Days, 10 on Hard), cells placed, the assassin's walk


def emit_race(fb, b, cx, helpers, sp, f, race, eta, need, done):
    """Inside `checkAssassinationTarget`'s wrapper after vanilla ran: register `sp` is the Spying, `f` its faction. Sets
    `race` (i32, 1 = the target is ours by this rule), `eta` / `need` (f64, days: the racer's finish, the assassination)
    for the `opatg` row; jumps to `done` when nothing is to be changed."""
    vanilla_gate_path(fb, b, sp, ('f',), done)  # rules/vgate.py: a vanilla faction keeps vanilla's target
    spm = b.call('ent.Faction.get_spyManager', f)
    fb.op('JNull', reg=spm, offset=done)
    asn = _global_map(fb, b, cx, bks.ASN_TARGET)
    blk = _global_map(fb, b, cx, bks.ASN_BLOCK)
    own = b.cast(b.call('haxe.ds.ObjectMap.get', asn, fb.dyn(f)), 'ent.Faction')
    cur = b.field(sp, 'assassinationTarget')
    idle = _uid('aridle')
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinating', spm), offset=idle)
    # a running one is never retargeted. Ours stops only when it cannot finish before the racer does even at its best rate (the
    # factor at 1, 3 agents: `ASN_RATE_K` of the cap per day, the rate every reset by an assassin restores): the share of the
    # cap still `left` against what that rate adds in the racer's days to its finish. The decay itself is no evidence (the
    # vanilla assassin resets it); a lost cell cancels the run in the engine (`checkCancelAssassination`)
    fb.op('JNull', reg=own, offset=done)
    fb.op('JNotEq', a=cur, b=own, offset=done)
    sev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_HEG), fb.dyn(own))
    fb.op('JNull', reg=sev, offset=done)
    fb.op('SafeCast', dst=eta, src=sev)
    fac_ = b.call('logic.faction.SpyManager.getAssassinationFactor', spm)
    left = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=left, a=b.const('f64', 1), b=b.call('logic.faction.SpyManager.getAssassinationPercent', spm, own))
    fb.op('Mul', dst=need, a=b.const('f64', ASN_RATE_K), b=eta)  # the share of the cap the best rate still adds before the racer finishes
    fb.op('JSGte', a=need, b=left, offset=done)
    b.call('logic.faction.SpyManager.doCancelAssassination', spm, own)
    b.call('haxe.ds.ObjectMap.set', blk, fb.dyn(f), fb.dyn(own))
    b.call('haxe.ds.ObjectMap.remove', asn, fb.dyn(f))
    v0 = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v0, fun=cx.fn('logic.ai.Spying.rerollAgentAssignments').findex.value, arg0=sp)  # the agents go back to the loadout
    _throttle(fb, b, cx, 'asnstop', f, 30, done)
    _log_ev(fb, b, cx, helpers, 'asnstop', [('f', fb.get(f, 'kind')), ('to', fb.get(own, 'kind')), ('fac', fac_),
                                                ('left', left), ('eta', eta)])
    fb.op('JAlways', offset=done)
    fb.label(idle)
    # a stopped racer stays blocked while our decision still names it
    bv = b.cast(b.call('haxe.ds.ObjectMap.get', blk, fb.dyn(f)), 'ent.Faction')
    t1 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(f)), 'ent.Faction')
    t2 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT2), fb.dyn(f)), 'ent.Faction')
    nb = _uid('arnb')
    fb.op('JNull', reg=bv, offset=nb)
    fb.op('JEq', a=bv, b=t1, offset=nb)
    fb.op('JEq', a=bv, b=t2, offset=nb)
    b.call('haxe.ds.ObjectMap.remove', blk, fb.dyn(f))
    fb.label(nb)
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
    fb.op('Add', dst=need, a=need, b=b.const('f64', ASN_LEAD_D + ASN_RUN_D))
    for t in (t1, t2):
        nx = _uid('arn')
        fb.op('JNotNull', reg=want, offset=nx)
        fb.op('JNull', reg=t, offset=nx)
        fb.op('JEq', a=t, b=f, offset=nx)
        fb.op('JEq', a=t, b=bv, offset=nx)  # its assassination was stopped on our own rate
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
