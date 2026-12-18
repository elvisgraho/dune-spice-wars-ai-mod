"""Assassination of a racer to 30k Hegemony (AI-POLICY "Assassination of a racer").

Engine facts (decompiled, killplan 153731): `Spying.checkAssassinationTarget` runs only for a Statecraft AI (> 5 agents) and
picks its target by `HScoring.factions`; the `Assassination` / `InfiltrationCells` candidates exist for ANY AI type once
`Spying.assassinationTarget` equals the mission's target (filter closure f41384), and the rest is vanilla's: cells (100
Intel, Faction level 1), the start (500 Intel + 1000 Solari, Faction level 3 on the target + level 1 in each other category),
assassins walking to the cells, progress (`updateAssassinations`: over `Assassination_Score_Required` the target is out of the
match, `State.losePlayer(target, Assassinated)`). Vanilla's `assassination needs no war` holds (REVERSING "Assassination
against us": `build_order_nowar`). So the decision is the target: a faction whose victory decision (`vtgt`, else `vtg2`)
names a racer to 30k, or the nearest real finish of the whole table (State map `bkn`, the ETA leader the AI already forecasts),
that can still be assassinated before it finishes takes it as `assassinationTarget` early, whatever its AI type, and agent steering
(agents.py), the purchase scores (loadouts.py) and the Intel bank (buying.py) follow from the map ASN_TARGET: a plan, not a late gate.
Kilplan 164535: the racer was named at fin 61 days and the assassination needs ~48, with 40-390 Intel in stock, so it never started.

The time an assassination needs, from data constants: `ASN_LEAD_D` (agents re-picked at the reroll, cells placed, assassin
walk) + the run (`Assassination_Score_Required` / (`Assassination_Progress_Per_Agent` x 3 agents on the target x the mean factor of a decay cycle) + the Intel still missing for the cells and the start at what 3 agents on the
target's Faction category produce (`IFaction` productionPerAgent, per day). Taken only when the racer's days to its Hegemony
finish (map ROUTE_HEG) cover it, with at least ASN_AGENTS agents (the required levels' sum). A running assassination is never
retargeted; a target that stops being a racer is dropped before the start."""
import math

from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403
from rules.game_data import const_index
from rules.vgate import vanilla_gate_path


def _const(cid):
    return next(r['value'] for r in game_rows('constant') if r['id'] == cid)


_ASN = next(r for r in game_rows('mission') if r['id'] == 'Assassination')
_CELLS = next(r for r in game_rows('mission') if r['id'] == 'InfiltrationCells')
_FAC = next(r for r in game_rows('infiltration') if r['id'] == 'IFaction')
ASN_AGENTS = sum(q['level'] for q in _ASN['requiredLevels'])  # 3 on the target + 1 in each other category
ASN_FAC_AGENTS = next(q['level'] for q in _ASN['requiredLevels'] if q['category'] == 'IFaction')
ASN_START_INTEL = sum(q['qty'] for q in _ASN['cost'] if q['res'] == 'Intel')    # paid when the Assassination mission is bought
ASN_CELLS_INTEL = sum(q['qty'] for q in _CELLS['cost'] if q['res'] == 'Intel')  # paid when the InfiltrationCells mission is bought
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
_THRS = sorted({v['val'] for r in game_rows('constant') if r['id'] == 'AI_Assassination_Factor_SendAssassin' for v in r['values']})


def _run_days(thr):
    """Days of a run at the resend threshold `thr`: the cap / (per-agent rate x agents x the mean factor of a decay cycle)."""
    return _const('Assassination_Score_Required') / (_const('Assassination_Progress_Per_Agent') * ASN_FAC_AGENTS
                                                      * ((1 - thr) / math.log(1 / thr)))


ASN_RUN_D = _run_days(_THRS[0])   # the slowest case, used only when the live difficulty cannot be read
ASN_RATE_K = ASN_FAC_AGENTS * _const('Assassination_Progress_Per_Agent') / _const('Assassination_Score_Required')   # share of the cap per day at factor 1, 3 agents
ASN_LEAD_D = 15    # days: the agent reroll (AI_Spying_RerollAgents_Cooldown_Days, 10 on Hard), cells placed, the assassin's walk


def mission_present(fb, b, cx, mm, mid, yes):
    """Jump to `yes` when mission `mid` is started or held (complete, unused) in mission manager `mm`; else fall through."""
    u = _uid('msp')
    gsm = cx.fn('logic.faction.MissionManager.getStartedMissions')
    snull = fb.reg(cx.code.types[gsm.type.value].definition.args[1].value)
    fb.op('Null', dst=snull)
    gcm = cx.fn('logic.faction.MissionManager.getCompleteMissions')
    fnull = fb.reg(cx.code.types[gcm.type.value].definition.args[1].value)
    fb.op('Null', dst=fnull)
    for k_, raw in enumerate((b.call('logic.faction.MissionManager.getStartedMissions', mm, snull),
                              b.call('logic.faction.MissionManager.getCompleteMissions', mm, fnull))):
        w = f'{u}{k_}'
        fb.op('JNull', reg=raw, offset=w + 'd')
        arr = b.call('hl.types.ArrayObj.copy', raw)  # the engine's mission arrays are shared statics
        i = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=i, src=b.const('i32', 0))
        b.loop_head(w)
        fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=w + 'd')
        m = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'logic.faction.Mission')
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=m, offset=w)
        if k_:
            fb.op('JTrue', cond=b.field(m, 'hasBeenUsed'), offset=w)
        mi = b.field(m, 'id')
        fb.op('JNull', reg=mi, offset=w)
        fb.op('JEq', a=b.call('String.__compare', mi, fb.dyn(fb.string(mid))), b=b.const('i32', 0), offset=yes)
        fb.op('JAlways', offset=w)
        fb.label(w + 'd')


def paid_intel(fb, b, cx, f):
    """f64 register: the Intel of the assassination chain faction `f` has already paid (sunk). The start's when the Assassination
    mission is held or running (`SpyManager.isAssassinating`); the cells' when InfiltrationCells is held / started or the run
    has cells placed (`getAssassinationInfiltrationCellCount` is 0 without a run)."""
    paid = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=paid, src=b.const('f64', 0))
    mm = b.call('ent.Faction.get_missionManager', f)
    spm = b.call('ent.Faction.get_spyManager', f)
    u = _uid('pdi')
    fb.op('JNull', reg=mm, offset=u + 'e')
    fb.op('JNull', reg=spm, offset=u + 'e')
    fb.op('JTrue', cond=b.call('logic.faction.SpyManager.isAssassinating', spm), offset=u + 'a')
    mission_present(fb, b, cx, mm, 'Assassination', u + 'a')
    fb.op('JAlways', offset=u + 'c')
    fb.label(u + 'a')
    fb.op('Add', dst=paid, a=paid, b=b.const('f64', ASN_START_INTEL))
    fb.label(u + 'c')
    fb.op('JSGt', a=b.call('logic.faction.SpyManager.getAssassinationInfiltrationCellCount', spm), b=b.const('i32', 0),
          offset=u + 'p')
    mission_present(fb, b, cx, mm, 'InfiltrationCells', u + 'p')
    fb.op('JAlways', offset=u + 'e')
    fb.label(u + 'p')
    fb.op('Add', dst=paid, a=paid, b=b.const('f64', ASN_CELLS_INTEL))
    fb.label(u + 'e')
    return paid


def emit_need(fb, b, cx, f, intel_extra, need):
    """need (f64 days) = the days an assassination still takes for faction register `f` if `intel_extra` more Intel is spent
    elsewhere first: ASN_LEAD_D + the run at the LIVE difficulty's resend threshold (`Const.fValuesCache`) + the Intel still
    missing for the cells and the start at what 3 agents on the target's Faction category make (a planned count: the steering
    puts them there once the target is taken). Intel already paid is sunk (`paid_intel`): the start once the Assassination
    mission is held or running, the cells once InfiltrationCells is held / started or the run has placed them. Counting the full
    600 after the 500 was spent made the racer look out of reach and dropped the target of a mission already bought
    (20261218-182515: Fremen g4917 bought, g4918 `asnskip` need 87 against eta 74, held unused 1700 s)."""
    run = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=run, src=b.const('f64', ASN_RUN_D))
    d = _uid('anr')
    c = fb.reg(cx.t('$Const'))
    fb.op('GetGlobal', dst=c, **{'global': cx.global_of('$Const')})
    cache = b.field(c, 'fValuesCache')
    fb.op('JNull', reg=cache, offset=d)
    row = b.cast(b.call('hl.types.ArrayObj.getDyn', cache, b.const('i32', const_index('AI_Assassination_Factor_SendAssassin'))),
                 'hl.types.ArrayBytes_Float')
    fb.op('JNull', reg=row, offset=d)
    v = b.call('hl.types.ArrayBytes_Float.getDyn', row, b.call('ent.Faction.get_aiDifficulty', f))
    fb.op('JNull', reg=v, offset=d)
    t = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=t, src=v)
    for k, thr in enumerate(_THRS):
        if k < len(_THRS) - 1:
            nx = _uid('anrn')
            fb.op('JSGte', a=t, b=b.const('f64', (thr + _THRS[k + 1]) / 2), offset=nx)
            fb.op('Mov', dst=run, src=b.const('f64', _run_days(thr)))
            fb.op('JAlways', offset=d)
            fb.label(nx)
        else:
            fb.op('Mov', dst=run, src=b.const('f64', _run_days(thr)))
    fb.label(d)
    gap = fb.reg(cx.t('f64'))
    fb.op('Add', dst=gap, a=b.const('f64', ASN_START_INTEL + ASN_CELLS_INTEL), b=intel_extra)
    fb.op('Sub', dst=gap, a=gap, b=paid_intel(fb, b, cx, f))
    fb.op('Sub', dst=gap, a=gap, b=b.call('ent.Faction.getResource', f, b.const('i32', RES_INTEL)))
    g_ = _uid('ang')
    fb.op('JSGte', a=gap, b=b.const('f64', 0), offset=g_)
    fb.op('Mov', dst=gap, src=b.const('f64', 0))
    fb.label(g_)
    fb.op('SDiv', dst=need, a=gap, b=b.const('f64', ASN_INTEL_DAY))
    fb.op('Add', dst=need, a=need, b=run)
    fb.op('Add', dst=need, a=need, b=b.const('f64', ASN_LEAD_D))


def emit_race(fb, b, cx, helpers, sp, f, race, eta, need, done):
    """Inside `checkAssassinationTarget`'s wrapper after vanilla ran: register `sp` is the Spying, `f` its faction. Sets
    `race` (i32, 1 = the target is ours by this rule), `eta` / `need` (f64, days: the racer's finish, the assassination)
    for the `opatg` row; jumps to `done` when nothing is to be changed. Candidates in order: the decision's racer (`vtgt`),
    the second (`vtg2`), the ETA leader of the table (State map `bkn`)."""
    vanilla_gate_path(fb, b, sp, ('f',), done)  # rules/vgate.py: a vanilla faction keeps vanilla's target
    spm = b.call('ent.Faction.get_spyManager', f)
    fb.op('JNull', reg=spm, offset=done)
    asn = _global_map(fb, b, cx, bks.ASN_TARGET)
    blk = _global_map(fb, b, cx, bks.ASN_BLOCK)
    own = b.cast(b.call('haxe.ds.ObjectMap.get', asn, fb.dyn(f)), 'ent.Faction')
    cur = b.field(sp, 'assassinationTarget')
    heg = _global_map(fb, b, cx, bks.ROUTE_HEG)
    idle = _uid('aridle')
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinating', spm), offset=idle)
    # a running one is never retargeted. Ours stops only when it cannot finish before the racer does even at its best rate (the
    # factor at 1, 3 agents: `ASN_RATE_K` of the cap per day, the rate every reset by an assassin restores): the share of the
    # cap still `left` against what that rate adds in the racer's days to its finish. The decay itself is no evidence (the
    # vanilla assassin resets it); a lost cell cancels the run in the engine (`checkCancelAssassination`)
    fb.op('JNull', reg=own, offset=done)
    fb.op('JNotEq', a=cur, b=own, offset=done)
    sev = b.call('haxe.ds.ObjectMap.get', heg, fb.dyn(own))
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
    t1 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(f)), 'ent.Faction')
    t2 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT2), fb.dyn(f)), 'ent.Faction')
    t3 = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SOON), fb.dyn(_state(fb, b, cx))), 'ent.Faction')
    # a stopped racer stays blocked while any of the three still names it
    bv = b.cast(b.call('haxe.ds.ObjectMap.get', blk, fb.dyn(f)), 'ent.Faction')
    nb = _uid('arnb')
    fb.op('JNull', reg=bv, offset=nb)
    for t in (t1, t2, t3):
        fb.op('JEq', a=bv, b=t, offset=nb)
    b.call('haxe.ds.ObjectMap.remove', blk, fb.dyn(f))
    fb.label(nb)
    nag = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nag, src=b.call('logic.faction.SpyManager.getCurrentAgentsNb', spm))
    zero = b.const('f64', 0)
    emit_need(fb, b, cx, f, zero, need)
    # our own pick stays while the table still names it (hysteresis: a changing ETA leader must not move the agents) and
    # an assassination can still finish before it does at the Intel we hold
    keep = _uid('arkeep')
    fb.op('JNull', reg=own, offset=keep)
    fb.op('JNotEq', a=cur, b=own, offset=keep)
    kev = b.call('haxe.ds.ObjectMap.get', heg, fb.dyn(own))
    fb.op('JNull', reg=kev, offset=keep)
    fb.op('SafeCast', dst=eta, src=kev)
    fb.op('JSLt', a=eta, b=need, offset=keep)
    for t in (t1, t2, t3):
        fb.op('JEq', a=own, b=t, offset=done)
    fb.label(keep)
    want = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=want)
    cand = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=cand)
    why = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=why, src=b.const('i32', 0))
    fb.op('Mov', dst=race, src=b.const('i32', 0))
    for t in (t1, t2, t3):
        nx = _uid('arn')
        fb.op('JNotNull', reg=want, offset=nx)
        fb.op('JNull', reg=t, offset=nx)
        fb.op('JEq', a=t, b=f, offset=nx)
        fb.op('Mov', dst=cand, src=t)
        fb.op('Mov', dst=why, src=b.const('i32', 4))  # blocked: its assassination was stopped on our own rate
        fb.op('JEq', a=t, b=bv, offset=nx)
        ev = b.call('haxe.ds.ObjectMap.get', heg, fb.dyn(t))
        fb.op('Mov', dst=why, src=b.const('i32', 1))  # not on the Hegemony route: no racer
        fb.op('JNull', reg=ev, offset=nx)
        fb.op('SafeCast', dst=eta, src=ev)
        fb.op('Mov', dst=why, src=b.const('i32', 2))  # it finishes before an assassination can
        fb.op('JSLt', a=eta, b=need, offset=nx)
        fb.op('Mov', dst=why, src=b.const('i32', 3))  # too few agents to staff the Faction category
        fb.op('JSLt', a=nag, b=b.const('i32', ASN_FAC_AGENTS), offset=nx)
        fb.op('Mov', dst=why, src=b.const('i32', 0))
        fb.op('Mov', dst=want, src=t)
        fb.label(nx)
    sk = _uid('ars')
    fb.op('JNotNull', reg=want, offset=sk)
    # the refusal, once per 60 s per faction (why 1 no route, 2 eta < need, 3 agents < the Faction category's, 4 blocked)
    nl = _uid('arnl')
    fb.op('JNull', reg=cand, offset=nl)
    _throttle(fb, b, cx, 'asnskip', f, 60, nl)
    _log_ev(fb, b, cx, helpers, 'asnskip', [('f', fb.get(f, 'kind')), ('to', fb.get(cand, 'kind')), ('why', fb.dyn(why)),
                                            ('eta', eta), ('need', need), ('ag', fb.dyn(nag)),
                                            ('intel', b.call('ent.Faction.getResource', f, b.const('i32', RES_INTEL)))])
    fb.label(nl)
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
