"""Army size (user rule: always max out the army; the economy is steered separately).

Vanilla recruits only while free CP exceeds a reserve by data (resource.CommandPoint.prodGoals, removed by
patches/data.json) and gates unit picks on Manpower goals; on a CP overflow (net CP < 0, e.g. free temporary
Mercenaries on top of a full army) its deficit path refunds the weakest army of the worst-scored kind every 15 s,
which can be a permanent unit, or nothing at all when only unbuyable kinds carry CP upkeep.

- cp-overflow: the checkCommandPoint call in ResourceManager.checkResources is wrapped. While net CP < 0 and
  vanilla's disband time is due, temporary armies (CP upkeep > 0, no safe regen: Temporary_Trait*) are disbanded,
  lowest life first (one holding our order in Action, e.g. a capture's keeper, last), until their CP covers the overflow; then nextDisbandTime = now + CP_DISBAND_T so vanilla
  refunds no permanent unit in the same pass. No temporary army: vanilla's refund runs unchanged. Logs `cpdis`
  (f, a, cp = its CP upkeep, free = net CP before).
- hero: before vanilla's checkCommandPoint, the hero is chosen / rebuilt whenever its recruit check passes (_hero_step).
- mp-gate: the Manpower goal tests in $AIUnits.pickBuyableUnit (compareGoals < -1 -> no unit; belowGoal per unit,
  the same test since units have no Manpower upkeep) are lifted: a unit is picked whenever it is affordable
  (canRecruit / the recruit cost check still apply). Logs `mpgate` (f, mp = Manpower stock) once per faction per
  MP_LOG_T s when the gate would have blocked."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site
from rules.efc import econ_row
from rules.commands import HOSTILE_ACTIONS, _action_entity, _treason_target, _treason_log, _order_change

CP_RES = 13          # resource sheet index of CommandPoint
MP_RES = 3           # ... of Manpower
CP_DISBAND_T = 15    # s: vanilla's own deficit pacing (checkCommandPoint sets nextDisbandTime = now + 15)
MP_LOG_T = 60        # s: `mpgate` log throttle per faction
ACT_LAST = 10        # cp-overflow key: life ratio (<= 1) + this for an army in one of our orders in Action


def _one_site(cx, caller, target):
    tid = cx.fn(target).findex.value
    sites = [op for op in cx.fn(caller).ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == tid]
    if len(sites) != 1:
        raise ValueError(f'army: expected 1 {target} call in {caller}, found {len(sites)}')
    return sites[0]


HERO_T = 10          # s: hero step pace per faction
HERO_LOG_T = 60      # s: `hero` refusal log throttle per faction


def _hero_step(fb, b, cx, helpers):
    """hero (user: the hero is a strong unit: pick it when available, rebuild it when possible): in the cp-overflow
    wrapper (reg 0 = ResourceManager), every HERO_T s per faction: no hero chosen yet and isAllowedToChooseHero, or the
    hero dead (isHeroAlive false) and recruited before (stateData.heroRecruited > 0) -> AIUnits.buyHero() (its own
    checkRecruit decides what is affordable). Vanilla tries it only while compareGoals("Solari") >= 0 and, for a
    rebuild, with Standing above valueCache[1048]: an AI below its Solari goal left a dead hero dead (Atreides' at 63
    min, match 2026-10-24 05:52). Logs `hero` (f, act choose / rebuild, r = EReason index) on Success, else once per
    HERO_LOG_T."""
    g = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.cast(b.field(ctrl, 'owner'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='h_end')
    _throttle(fb, b, cx, 'herot', fac, HERO_T, 'h_end')
    act = fb.reg(cx.t('String'))
    sd = b.field(fac, 'stateData')
    fb.op('JNull', reg=sd, offset='h_end')
    fb.op('Mov', dst=act, src=fb.string('choose'))
    fb.op('JNotNull', reg=fb.get(sd, 'choosenHero'), offset='h_reb')
    fb.op('JFalse', cond=b.call('ent.Faction.isAllowedToChooseHero', fac), offset='h_end')
    fb.op('JAlways', offset='h_go')
    fb.label('h_reb')
    fb.op('Mov', dst=act, src=fb.string('rebuild'))
    fb.op('JTrue', cond=b.call('ent.Faction.isHeroAlive', fac), offset='h_end')
    hr = fb.reg(cx.t('i32'))
    hrv = fb.get(sd, 'heroRecruited')
    fb.op('JNull', reg=hrv, offset='h_end')
    fb.op('SafeCast', dst=hr, src=hrv)
    fb.op('JSLte', a=hr, b=b.const('i32', 0), offset='h_end')
    fb.label('h_go')
    units = b.field(ctrl, 'aiUnits')
    fb.op('JNull', reg=units, offset='h_end')
    r = b.call('logic.ai.AIUnits.buyHero', units)
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=r)
    fb.op('JEq', a=ri, b=b.const('i32', 1), offset='h_log')  # Success
    _throttle(fb, b, cx, 'herol', fac, HERO_LOG_T, 'h_end')
    fb.label('h_log')
    rf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=rf, src=ri)
    _log_ev(fb, b, cx, helpers, 'hero', [('f', fb.get(fac, 'kind')), ('act', fb.dyn(act)), ('r', rf)])
    fb.label('h_end')
    fb.end_try(g)


def build_cp_overflow(cx, helpers, new_ids):
    """cp-overflow wrapper (see module doc): (ResourceManager) -> void, then vanilla checkCommandPoint."""
    ccp = cx.fn('logic.ai.ResourceManager.checkCommandPoint')
    site = _one_site(cx, 'logic.ai.ResourceManager.checkResources', 'logic.ai.ResourceManager.checkCommandPoint')
    up_t = cx.code.types[cx.fn('ent.Entity.getUpkeep').type.value].definition.args[2].value
    fb = FB(cx, [cx.t('logic.ai.ResourceManager')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    _hero_step(fb, b, cx, helpers)
    guard = fb.try_()
    fac = b.cast(b.field(b.field(0, 'controller'), 'owner'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='orig')
    econ_row(fb, b, cx, helpers, fac)
    ki = b.const('i32', CP_RES)
    zero = b.const('f64', 0)
    free = b.call('ent.Faction.getCachedResNetProd', fac, ki)
    fb.op('JSGte', a=free, b=zero, offset='orig')
    t = b.field(_state(fb, b, cx), 'time')
    fb.op('JSLt', a=t, b=b.field(0, 'nextDisbandTime'), offset='orig')
    nul = fb.reg(up_t)
    fb.op('Null', dst=nul)
    # candidates: temporary armies carrying CP upkeep
    cands = _new_array(fb, b, cx)
    arr, alen = _my_armies(fb, b, fac, 'orig')
    i = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, arr, alen, i, 'scan', 'pick')
    fb.op('JSLte', a=b.call('ent.Entity.getUpkeep', a, ki, nul), b=zero, offset='scan')
    fb.op('JTrue', cond=b.call('ent.Unit.hasSafeRegen', a), offset='scan')
    b.call('hl.types.ArrayObj.push', cands, fb.dyn(a))
    fb.op('JAlways', offset='scan')
    fb.label('pick')
    need, got = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=need, a=zero, b=free)
    fb.op('Mov', dst=got, src=zero)
    n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    best, bl, k = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    b.loop_head('sel')
    fb.op('JSGte', a=got, b=need, offset='done')
    # lowest life first
    fb.op('Null', dst=best)
    fb.op('Mov', dst=bl, src=b.const('f64', 1000))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('mn')
    fb.op('JSGte', a=k, b=b.field(cands, 'length'), offset='mnd')
    c = b.cast(b.call('hl.types.ArrayObj.getDyn', cands, k), 'ent.Army')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset='mn')
    lr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=lr, src=b.call('ent.Entity.get_lifeRatio', c))
    # an army holding one of our orders in Action (a capture's keeper) goes last: + ACT_LAST
    ords = b.field(b.field(b.field(fac, 'aiController'), 'aiOrders'), 'orders')
    fb.op('JNull', reg=ords, offset='mk')
    oi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=oi, src=b.const('i32', 0))
    b.loop_head('ol')
    fb.op('JSGte', a=oi, b=b.field(ords, 'length'), offset='mk')
    oo = b.cast(b.call('hl.types.ArrayObj.getDyn', ords, oi), 'logic.ai.AIOrder')
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=oo, offset='ol')
    fb.op('JSLt', a=b.field(oo, 'phase'), b=b.const('i32', ACTION), offset='ol')
    ou = b.field(oo, 'units')
    fb.op('JNull', reg=ou, offset='ol')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ou, fb.dyn(c)), offset='ol')
    fb.op('Add', dst=lr, a=lr, b=b.const('f64', ACT_LAST))
    fb.label('mk')
    fb.op('JSGte', a=lr, b=bl, offset='mn')
    fb.op('Mov', dst=bl, src=lr)
    fb.op('Mov', dst=best, src=c)
    fb.op('JAlways', offset='mn')
    fb.label('mnd')
    fb.op('JNull', reg=best, offset='done')
    b.call('hl.types.ArrayObj.remove', cands, fb.dyn(best))
    upb = b.call('ent.Entity.getUpkeep', best, ki, nul)
    fb.op('Add', dst=got, a=got, b=upb)
    fb.op('Incr', dst=n)
    _log_ev(fb, b, cx, helpers, 'cpdis', [('f', fb.get(fac, 'kind')), ('a', best), ('cp', upb), ('free', free)])
    b.call('ent.Unit.disband', best)
    fb.op('JAlways', offset='sel')
    fb.label('done')
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='orig')
    nt = fb.reg(cx.t('f64'))
    fb.op('Add', dst=nt, a=t, b=b.const('f64', CP_DISBAND_T))
    fb.op('SetField', obj=0, field=cx.field(fb.regs[0], 'nextDisbandTime'), src=nt)
    fb.label('orig')
    fb.end_try(guard)
    fb.op('Call1', dst=void, fun=ccp.findex.value, arg0=0)
    fb.op('Ret', ret=void)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'cp-overflow': 1}


def build_mp_gate(cx, helpers, new_ids):
    """mp-gate wrappers (see module doc) on the compareGoals / belowGoal calls in $AIUnits.pickBuyableUnit."""
    pick = 'logic.ai.$AIUnits.pickBuyableUnit'
    cg = cx.fn('logic.ai.ResourceManager.compareGoals')
    bg = cx.fn('logic.ai.ResourceManager.belowGoal')
    cg_site = _one_site(cx, pick, 'logic.ai.ResourceManager.compareGoals')
    bg_site = _one_site(cx, pick, 'logic.ai.ResourceManager.belowGoal')
    # compareGoals: vanilla result, at least -1 (the pick returns null below -1)
    ct = cx.code.types[cg.type.value].definition
    fb = FB(cx, [x.value for x in ct.args], ct.ret.value, fun_type=cg.type.value)
    b = B(fb)
    r = fb.reg(ct.ret.value)
    fb.op('CallN', dst=r, fun=cg.findex.value, args=list(range(len(ct.args))))
    guard = fb.try_()
    m1 = b.const('i32', -1)
    fb.op('JSGte', a=r, b=m1, offset='end')
    fb.op('Mov', dst=r, src=m1)
    fac = b.cast(b.field(b.field(0, 'controller'), 'owner'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='end')
    _throttle(fb, b, cx, 'mpgate', fac, MP_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'mpgate', [('f', fb.get(fac, 'kind')),
                                           ('mp', b.call('ent.Faction.getResource', fac, b.const('i32', MP_RES)))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    wc = fb.build()
    # belowGoal (per-unit Manpower filter): never below
    bt = cx.code.types[bg.type.value].definition
    fb = FB(cx, [x.value for x in bt.args], bt.ret.value, fun_type=bg.type.value)
    no = fb.reg(bt.ret.value)
    fb.op('Bool', dst=no, value=False)
    fb.op('Ret', ret=no)
    wb = fb.build()
    gate_site(cx, cg_site, wc, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    gate_site(cx, bg_site, wb, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.update({wc, wb})
    return {'mp-gate': 1}


CP_SHORT = 5         # free CP below this = the army is at its cap (units cost 3-5 CP): more CP is needed
DFULL_LOG_T = 30     # s: `dfull` log throttle per faction


def build_cp_need(cx, helpers, new_ids):
    """cp-need: HScoring.prepareContext lists a resource as under-producing when compareGoals < 0 (its
    aiRelatedBuildings get AI_BuildingScore_UnderProducingResource_Weight, over-producing ones -2). CommandPoint's
    goals are inverted (< 0 = much free CP: buy units), so its building Main_Command (+10 CP) was pushed while CP
    was plentiful and penalised once the army was full. The compareGoals call there is wrapped: for "CommandPoint"
    the answer is -1 (under) when free CP (Faction.getCachedResNetProd) < CP_SHORT, else 0; other resources vanilla."""
    cg = cx.fn('logic.ai.ResourceManager.compareGoals')
    site = _one_site(cx, 'logic.ai.$HScoring.prepareContext', 'logic.ai.ResourceManager.compareGoals')
    ct = cx.code.types[cg.type.value].definition
    fb = FB(cx, [x.value for x in ct.args], ct.ret.value, fun_type=cg.type.value)
    b = B(fb)
    r = fb.reg(ct.ret.value)
    fb.op('CallN', dst=r, fun=cg.findex.value, args=list(range(len(ct.args))))
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('CommandPoint'))), b=b.const('i32', 0),
          offset='end')
    fac = b.cast(b.field(b.field(0, 'controller'), 'owner'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='end')
    free = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CP_RES))
    fb.op('Mov', dst=r, src=b.const('i32', 0))
    fb.op('JSGte', a=free, b=b.const('f64', CP_SHORT), offset='end')
    fb.op('Mov', dst=r, src=b.const('i32', -1))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'cp-need': 1}


def build_cp_defense(cx, helpers, new_ids):
    """cp-defense: AIMilitary.checkStructures, when its defense pick comes back empty (not enough power, or our
    pick-life / rally / hopeless filters emptied it) for a structure that isn't a main base, asks whether any of our
    unit kinds still fits in free CP (Faction.hasResource CommandPoint): yes -> sends nothing (recruit first), no ->
    sends every idle army (idleUnits) into the fight it just judged too strong, past every filter of ours (a
    conceded / hopeless village got the whole idle army). With the army always at full CP the second branch fired
    every time. That hasResource call is wrapped to answer true (logs `dfull` f once per faction per DFULL_LOG_T s
    when vanilla's answer was false): an insufficient defense sends nothing; rally / hunts gather the real one."""
    hr = cx.fn('ent.Faction.hasResource')
    site = _one_site(cx, 'logic.ai.AIMilitary.checkStructures', 'ent.Faction.hasResource')
    ht = cx.code.types[hr.type.value].definition
    fb = FB(cx, [x.value for x in ht.args], ht.ret.value, fun_type=hr.type.value)
    b = B(fb)
    r = fb.reg(ht.ret.value)
    fb.op('CallN', dst=r, fun=hr.findex.value, args=list(range(len(ht.args))))
    guard = fb.try_()
    fb.op('JTrue', cond=r, offset='end')
    fb.op('Bool', dst=r, value=True)
    fb.op('JNull', reg=0, offset='end')
    _throttle(fb, b, cx, 'dfull', 0, DFULL_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'dfull', [('f', fb.get(0, 'kind'))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ())  # rules/vgate.py
    new_ids.add(w)
    return {'cp-defense': 1}


DTRU_LOG_T = 30      # s: `dtru` log throttle per faction


def _peace_drop(fb, b, cx, helpers, r, fac, own, ue, src):
    """Inside a trap with label `end`: when the entity `ue` (owner `own`) is of a faction at Peace with `fac`, set the
    Bool register `r` false and log `dtru`; otherwise fall through to `end`."""
    fb.op('JEq', a=own, b=fac, offset='end')  # State calls with one faction twice log a vanilla warning
    fb.op('JFalse', cond=b.call('logic.state.State.areAtPeace', _state(fb, b, cx), fac, own), offset='end')
    fb.op('Bool', dst=r, value=False)
    _throttle(fb, b, cx, 'dtru', fac, DTRU_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'dtru', [('f', fb.get(fac, 'kind')), ('a', ue), ('to', fb.get(own, 'kind')),
                                         ('src', src)])


def _peace_filter(cx, helpers, new_ids, site, src):
    """Wrap the enemy predicate closure bound at InstanceClosure op `site` (signature (AIModule, ent.Unit) -> Bool, true =
    an enemy of the AI owner): a unit the original accepts whose owner is at Peace with the faction (State.areAtPeace:
    Peace / TributeLiege / TributeSubject, the statuses of Combat_Disallowed) is not an enemy. Attacking one is treason
    (`Faction.onHostileAction` sets War outside the pair decision). Logs `dtru` (f, a = the unit, to = its owner's kind,
    src = the site) once per faction per DTRU_LOG_T s. Every wrapped site calls this one helper."""
    by_id = {f.findex.value: f for f in cx.code.functions}
    orig = by_id[site.df['fun'].value]
    fid = orig.findex.value
    ft = cx.code.types[orig.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    r = fb.reg(ft.ret.value)
    fb.op('Call2', dst=r, fun=fid, arg0=0, arg1=1)  # vanilla, outside the trap
    guard = fb.try_()
    fb.op('JFalse', cond=r, offset='end')
    fb.op('JNull', reg=1, offset='end')
    ue = b.cast(1, 'ent.Entity')
    own = b.call('ent.Entity.get_owner', ue)
    fb.op('JNull', reg=own, offset='end')
    fac = b.call('logic.ai.AIModule.get_aiOwner', 0)
    fb.op('JNull', reg=fac, offset='end')
    _peace_drop(fb, b, cx, helpers, r, fac, own, ue, src)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)


def _unit_closures(cx, caller):
    """The InstanceClosure ops of `caller` whose function is (context, ent.Unit) -> Bool."""
    by_id = {f.findex.value: f for f in cx.code.functions}
    unit_t, bool_t = cx.t('ent.Unit'), cx.t('bool')
    out = []
    for op in cx.fn(caller).ops:
        if op.op == 'InstanceClosure':
            d = cx.code.types[by_id[op.df['fun'].value].type.value].definition
            if [a.value for a in d.args][1:] == [unit_t] and d.ret.value == bool_t:
                out.append(op)
    return out


def build_defense_truce(cx, helpers, new_ids):
    """defense-truce: AIMilitary.checkStructures builds a Defense's enemy group from every army within 80 of the
    attacked structure that is `!u.isAlly(owner)` (closure f41107: not dead, not a team ally, an Army). A truce partner's
    army standing there passed (Team is Alliance only), so the Defense's ArmyFight group included it: Harkonnen's
    Defense of Qadwaz (match f10f15b1, 86:03) fought a Fremen army at peace with it, `Faction.onHostileAction`
    ruled that treason and set War with no `pdec` (the group target has no owner, so addOrder's completion closure,
    the pair decision's gate, never saw a peace owner). The Unit predicate closure of checkStructures goes through
    `_peace_filter` (src `defense`). Wars stay with the pair decision."""
    sites = _unit_closures(cx, 'logic.ai.AIMilitary.checkStructures')
    if len(sites) != 1:
        raise ValueError(f'defense-truce: expected 1 Unit predicate closure in checkStructures, found {len(sites)}')
    _peace_filter(cx, helpers, new_ids, sites[0], 'defense')
    return {'defense-truce': 1}


def build_peace_targets(cx, helpers, new_ids):
    """peace-targets: every other vanilla test that takes a truce partner's army for an enemy (scan of the logic.ai
    functions and their closures for isAlly / isEnemy / areAtWar / areAtPeace / canBeAttacked, 2026-12-17; the engine's
    own auto-engage keeps Combat_Disallowed itself and the village pickers go through the pair decision, see
    docs/REVERSING.md):
    - `AIOrders.addOrder`'s Defense case: the same `!isAlly` Unit predicate (closure f41114) feeds `hasFactionArmy`, which
      lets the order plan its route as a worm ride to the enemy armies; a partner's army must not count (src `defworm`).
    - `AIOrders.checkActionOrder`, "ArmyFight" in the Action phase: the order's first enemy (`getEnemies()[0]`) is attacked
      when `isEnemy(faction)`, which is `!isAlly`, so ANY ArmyFight order whose target is a partner's unit or group
      member (a producer of ours or vanilla's) hit a truce partner. The call is wrapped: a target of a faction at Peace
      is no enemy, the order does nothing in Action and ends through its own termination checks (src `action`).
    Logs `dtru` like the Defense filter."""
    sites = _unit_closures(cx, 'logic.ai.AIOrders.addOrder')
    if len(sites) != 1:
        raise ValueError(f'peace-targets: expected 1 Unit predicate closure in addOrder, found {len(sites)}')
    _peace_filter(cx, helpers, new_ids, sites[0], 'defworm')
    ie = cx.fn('ent.Entity.isEnemy')
    fid = ie.findex.value
    hit = [op for op in cx.fn('logic.ai.AIOrders.checkActionOrder').ops if op.op.startswith('Call')
           and op.df.get('fun') is not None and op.df['fun'].value == fid]
    if len(hit) != 1:
        raise ValueError(f'peace-targets: expected 1 isEnemy call in checkActionOrder, found {len(hit)}')
    ft = cx.code.types[ie.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=ie.type.value)
    b = B(fb)
    r = fb.reg(ft.ret.value)
    fb.op('Call2', dst=r, fun=fid, arg0=0, arg1=1)  # vanilla, outside the trap
    guard = fb.try_()
    fb.op('JFalse', cond=r, offset='end')
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    own = b.call('ent.Entity.get_owner', 0)
    fb.op('JNull', reg=own, offset='end')
    fac = b.as_a(1, 'ent.Faction', 'end')
    _peace_drop(fb, b, cx, helpers, r, fac, own, 0, 'action')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    gate_site(cx, hit[0], w, new_ids, 1, ())  # rules/vgate.py: reg 1 is the faction
    new_ids.add(w)
    return {'peace-targets': 2}


def build_treason_action(cx, helpers, new_ids):
    """treason-action: the 3 doAction calls of `AIOrders.checkActionOrder` (ArmyFight in Action, the idle armies' ArmySiege in
    SiegeAction, the Move into occupation range) go through a wrapper of doAction's signature. An ArmyFight / ArmySiege
    on a target whose diplomatic owner (commands._diplomatic_owner) is a faction we are not at war with is not sent
    (result Invalid): vanilla's order termination cancels a siege whose village owner is at Peace (`tcan` w 5, areAtPeace on
    get_owner), but a running order is re-sent every pass until that check runs, and a neutral sietch (no owner, Fremen
    diplomatic owner) or an Alliance owner is not cancelled at all (REVERSING "Treason"). Logs `dtru` src `doact`, once per army per TREASON_LOG_T s. A Move is never refused."""
    da = cx.fn('ent.Entity.doAction')
    sites = [op for op in cx.fn('logic.ai.AIOrders.checkActionOrder').ops if op.op == 'Call4'
             and op.df.get('fun') is not None and op.df['fun'].value == da.findex.value]
    if len(sites) != 3:
        raise ValueError(f'treason-action: expected 3 doAction calls in checkActionOrder, found {len(sites)}')
    ft = cx.code.types[da.type.value].definition
    args = [a.value for a in ft.args]  # entity, kind, options {actionTarget}, faction
    fb = FB(cx, args, ft.ret.value, fun_type=da.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    skip = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    for kind in HOSTILE_ACTIONS:
        fb.op('JEq', a=b.call('String.__compare', 1, fb.dyn(fb.string(kind))), b=b.const('i32', 0), offset='hostile')
    fb.op('JAlways', offset='end')
    fb.label('hostile')
    te = _action_entity(fb, b, cx, args[2], 2, 'end')
    ow = _treason_target(fb, b, cx, 3, te, 'bad')
    fb.op('JAlways', offset='end')
    fb.label('bad')
    fb.op('Bool', dst=skip, value=True)
    _treason_log(fb, b, cx, helpers, 3, te, ow, 'doact', 0)
    fb.label('end')
    fb.end_try(guard)
    fb.op('JFalse', cond=skip, offset='send')
    from rules.pairs import invalid_reason
    invalid_reason(fb, cx, res)
    fb.op('Ret', ret=res)
    fb.label('send')
    fb.op('Call4', dst=res, fun=da.findex.value, arg0=0, arg1=1, arg2=2, arg3=3)
    fb.op('Ret', ret=res)
    w = fb.build()
    for site in sites:
        gate_site(cx, site, w, new_ids, 3, ())  # rules/vgate.py: reg 3 is the faction
    new_ids.add(w)
    _treason_order_end(cx, helpers, new_ids)
    return {'treason-action': 3, 'treason-order-end': 1}


def _treason_order_end(cx, helpers, new_ids):
    """The entry of `AIOrders.checkActionOrder` (one call, in checkOrder): an order whose action is ArmyFight / ArmySiege /
    ArmySiegeSietch and whose target (`AIOrder.getTarget`) has a diplomatic owner we are not at war with is ended with
    `AIOrder.stop(order, Cancel)` (logged `dstop` k stop, `dtru` src `orderend`) and checkActionOrder does not run: its armies
    are free for the next pass, as after vanilla's own cancel. A refused doAction alone would leave them parked on the order
    (a running siege when a peace lands, a neutral-sietch order made before a pact with the Fremen player; vanilla's
    termination closure cancels only an owner at Peace by `get_owner`). A group-target order has no `getTarget` entity: the
    isEnemy filter and the doAction wrapper cover it."""
    cao = cx.fn('logic.ai.AIOrders.checkActionOrder')
    sites = [op for op in cx.fn('logic.ai.AIOrders.checkOrder').ops if op.op.startswith('Call')
             and op.df.get('fun') is not None and op.df['fun'].value == cao.findex.value]
    if len(sites) != 1:
        raise ValueError(f'treason-order-end: expected 1 checkActionOrder call in checkOrder, found {len(sites)}')
    ft = cx.code.types[cao.type.value].definition
    args = [a.value for a in ft.args]  # AIOrders, AIOrder
    fb = FB(cx, args, ft.ret.value, fun_type=cao.type.value)
    b = B(fb)
    void = fb.reg(ft.ret.value)
    end = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=end, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='fin')
    act = b.cast(fb.get(1, 'action'), 'String')
    fb.op('JNull', reg=act, offset='fin')
    for kind in HOSTILE_ACTIONS:
        fb.op('JEq', a=b.call('String.__compare', act, fb.dyn(fb.string(kind))), b=b.const('i32', 0), offset='hostile')
    fb.op('JAlways', offset='fin')
    fb.label('hostile')
    tgt = b.call('logic.ai.AIOrder.getTarget', 1)
    fb.op('JNull', reg=tgt, offset='fin')
    fac = b.call('logic.ai.AIOrder.get_faction', 1)
    fb.op('JNull', reg=fac, offset='fin')
    ow = _treason_target(fb, b, cx, fac, tgt, 'bad')
    fb.op('JAlways', offset='fin')
    fb.label('bad')
    fb.op('Bool', dst=end, value=True)
    _treason_log(fb, b, cx, helpers, fac, tgt, ow, 'orderend', fac)
    fb.label('fin')
    fb.end_try(guard)
    fb.op('JFalse', cond=end, offset='run')
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    _order_change(fb, b, cx, 1, 'stop', cancel)
    fb.op('Ret', ret=void)
    fb.label('run')
    fb.op('Call2', dst=void, fun=cao.findex.value, arg0=0, arg1=1)
    fb.op('Ret', ret=void)
    w = fb.build()
    gate_site(cx, sites[0], w, new_ids, 1, ('orders', 'controller', 'owner'))
    new_ids.add(w)


BUY_LOG_T = 30       # s: `buyx` log throttle per faction


def build_buy_log(cx, helpers, new_ids):
    """buyx (diagnostic; user: Smugglers / Harkonnen sat at 30+ free CP with 300 Manpower and Solari banked, never
    refilling after a wipe): the two AIUnits.buyUnit calls in ResourceManager.checkCommandPoint and the main-base
    checkRecruit call in buyUnit are wrapped; a result other than Success logs `buyx` (f, at = buy / check, k = the
    unit kind for check, r = EReason index (work/eresult.json), cpf = free CP, sol, mp) once per faction per
    BUY_LOG_T s each. buy Invalid without a check row = pickBuyableUnit found nothing (or CP goal > 0)."""
    bu = cx.fn('logic.ai.AIUnits.buyUnit')
    ccp = cx.fn('logic.ai.ResourceManager.checkCommandPoint')
    sites = [op for op in ccp.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == bu.findex.value]
    if len(sites) != 2:
        raise ValueError(f'buyx: expected 2 buyUnit calls in checkCommandPoint, found {len(sites)}')
    cr_site = _one_site(cx, 'logic.ai.AIUnits.buyUnit', 'ent.Structure.checkRecruit')
    cr = cx.fn('ent.Structure.checkRecruit')
    out = []
    for fn_, fac_of, at in ((bu, lambda fb, b: b.call('logic.ai.AIModule.get_aiOwner', b.cast(fb.dyn(0), 'logic.ai.AIModule')), 'buy'),
                            (cr, lambda fb, b: b.call('ent.Entity.get_owner', b.cast(fb.dyn(0), 'ent.Entity')), 'check')):
        ft = cx.code.types[fn_.type.value].definition
        fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=fn_.type.value)
        b = B(fb)
        r = fb.reg(ft.ret.value)
        fb.op('CallN', dst=r, fun=fn_.findex.value, args=list(range(len(ft.args))))  # vanilla, outside the trap
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        ri = fb.reg(cx.t('i32'))
        fb.op('EnumIndex', dst=ri, value=r)
        fb.op('JEq', a=ri, b=b.const('i32', 1), offset='end')  # Success
        fac = b.as_a(fac_of(fb, b), 'ent.Faction', 'end')
        _throttle(fb, b, cx, 'buyx' + at, fac, BUY_LOG_T, 'end')
        rf = fb.reg(cx.t('f64'))
        fb.op('ToSFloat', dst=rf, src=ri)
        kv = [('f', fb.get(fac, 'kind')), ('at', fb.string(at)), ('r', rf),
              ('cpf', b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CP_RES))),
              ('sol', b.call('ent.Faction.getResource', fac, b.const('i32', 1))),
              ('mp', b.call('ent.Faction.getResource', fac, b.const('i32', MP_RES)))]
        if at == 'check':
            kv.append(('k', 1))
        _log_ev(fb, b, cx, helpers, 'buyx', kv)
        fb.label('end')
        fb.end_try(guard)
        fb.op('Ret', ret=r)
        out.append(fb.build())
    for s in sites:
        s.df['fun'].value = out[0]
    cr_site.df['fun'].value = out[1]
    new_ids.update(out)
    return {'buyx': 3}
