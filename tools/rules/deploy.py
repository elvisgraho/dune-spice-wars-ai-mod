"""Deploy: the Fremen artillery turret (F_Special_2) never gets mobile again once the AI installs it (AI-POLICY §5a
goal 1: armies never starve outside our land).

Vanilla gap, three parts:
- `AIOrders.tryUseOrderAbilities` fires "emergency" abilities (ai state CombatPowerBalanceLow, e.g. FSpecialInstall)
  in Action of Military/Defense/Protect orders while the order balance < AI_InCombatAbilities_MinPowerBalance (Insane
  4). `HPowerScore.compute` returns exactly 1.0 when no enemy power is left (a neutral village whose militia died), so
  the turret is installed, and hero last stands etc. are spent, with nobody to fight.
- F_Special_2 has speed 0; `ent.Unit.canAutoUndeploy` is hard-coded false for it (Move orders never undeploy it) and
  its FSpecialLeave ability has ai state Ignored, which no vanilla path fires.
- The order keeps the Install ability in `noMoveAbilities` (never cleared; same unit entity after `convertToUnitKind`),
  so `checkActionOrder` never sends it the Move into occupation range.
Log: Fremen Annex on Alwahad, F_Special_2 installed 35 from the village during the militia fight, the 3 melee armies
stepped into occupation range (drain stops) once the militia died, the turret stood there at 0 supply until dead;
~10 such starvations across the archived logs.

Fix:
- `ability-gate`: the 3 balance calls in tryUseOrderAbilities go through a wrapper: exactly 1.0 (no enemy power)
  returns NO_ENEMY, so no emergency ability fires without an enemy. Any other value passes unchanged.
- F_Special_2 is an anti-air turret (trait F_Special2_Trait "can only attack flying units", attack F_Turret_Attack
  plane 2): installed in a ground fight it shoots nothing and sits camouflaged (TAmbushCamouflage_Buff gives
  Army_Supply_Protected, so `Army.isInHostileZone` reads false). Log: 3 installed 47 from Atreides' Arkwaz held
  Fremen's Annex there in Action at order balance 0.00-0.01 for 15 min after the rest died (65:32-80:01); the
  pending Annex also held Fremen's Authority reserve, so no other Annex launched meanwhile.
- `aa-gate`: the AbilityManager.canUseAbilityOn call in AIOrder.useAbilities goes through a wrapper: FSpecialInstall
  on a unit with no at-war flying army (`aimod_air`) within AA_R is refused (vanilla skips it: no install, no
  noMoveAbilities entry); logs `aagate` (a) once per unit per 30 s. Every other ability passes unchanged.
- `undeploy` (every CHECK s per faction, before strand): each of our armies that vanilla can't auto-undeploy but
  that can undeploy (`canUndeploy`: an installed F_Special_2 whose Leave is usable) and has nothing to shoot (no
  at-war flying army within AA_R: the gate's measure, so no install / undeploy flip), or is not fighting on hostile
  land (`Army.isInHostileZone`: it drains; an occupying army doesn't) -> `tryUndeploy(auto=false)`, then its stale
  `noMoveAbilities` entries are removed from every order (vanilla's own `type_enum_eq(src, Unit(u))` test), so
  vanilla's Action phase walks it into occupation range, or a Resupply / strand Patrol walks it home. Once per army
  per UNDEPLOY_GAP s (an enemy that stays near without fighting could make vanilla re-install it).
Logs `undeploy` (a army, ok, nm = blocks removed, sup, air = flying hostiles in reach). Fails safe: in a trap, nothing done on error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site

NO_ENEMY = 1 << 20   # order balance returned instead of vanilla's 1.0 "no enemy power": above every ability threshold
UNDEPLOY_GAP = 20    # s between two undeploy attempts on one army (bounds an install / undeploy loop)
UNIT_TGT = 3         # DisplayTarget construct Unit(u) (moveBlockedByAbility / tryUseOrderAbilities)
AA_DEPLOY_R = 95.0   # Fremen F_Special_2 install radius (hysteresis vs AA_UNDEPLOY_R)
AA_UNDEPLOY_R = 135.0  # Fremen F_Special_2 undeploy radius (40u hysteresis deadband)
REP_ELITE_R = 35.0   # V_Elite repair station aura radius (Medium_Range)
REP_NUWA_R = 50.0    # V_Hero_1 Nuwa repair station aura radius (Long_Range)
REP_GATE_HP = 0.45   # min lifeRatio to allow vanilla repair-station / AA-turret activation
REP_NEED_HP = 0.95   # friendly Drone lifeRatio below which repair station is needed
DRONE_FLAG = 23      # ent.Unit.hasFlag(u, 23): Drone unit bit
DEP_REDEP_CD = 8.0   # s: matches deployunits.DEP_REDEP_CD cooldown after undeploy
DEP_OWN_TTL = 15.0   # s: matches deployunits.DEP_OWN_TTL tactical escape / retreat TTL
DEP_ART_HP = 0.55    # min lifeRatio to allow vanilla C_Drone auto-deploy (matches DEP_ART_DEP_HP)
DEP_ARRIVE_R2 = 20.25  # 4.5^2: matches deployunits._DRT_ARRIVE_R^2
WHITMORE_SKILL_HP = 0.60  # max lifeRatio to allow E_Hero_1_Skill (burns a +100 Hegemony trophy every 4s)
DRISQ_MIN_INTEL = 250.0   # min faction Intel stock to allow S_Hero_1_Skill (costs 100 Intel)
CTAIR_SKILL_HP = 0.65     # max lifeRatio to allow V_Hero_2_Skill (Evasion: untargetable + execute, 3d CD)


def _deploy_hold_jump(fb, b, cx, u, ue, fac, now, hp_min, deny_lbl):
    """Jump to `deny_lbl` when `deployunits` cooldown (`dut`), active escape (`drt`/`drp`), recent Flee (`fmsent`),
    worm flee (`wfled`/`wepi`), `RESUPPLY` order, or low HP (`hp_min`) forbids vanilla from re-deploying unit `u`."""
    uid = _uid('dph')
    if hp_min is not None:
        fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ue), b=_ratio(fb, b, hp_min), offset=deny_lbl)
    q, q2, rx, ry = (fb.reg(cx.t('f64')) for _ in range(4))
    for mkey, ttl in (('dut', DEP_REDEP_CD), ('drp', DEP_OWN_TTL), ('fmsent', DEP_REDEP_CD), ('wfled', WORM_HOLD)):
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mkey), fb.dyn(u))
        nxt = f'{uid}_{mkey}'
        fb.op('JNull', reg=mv, offset=nxt)
        fb.op('SafeCast', dst=q, src=mv)
        fb.op('Sub', dst=q, a=now, b=q)
        fb.op('JSLt', a=q, b=b.const('f64', ttl), offset=deny_lbl)
        fb.label(nxt)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wepi'), fb.dyn(u)), offset=deny_lbl)
    drv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'drt'), fb.dyn(u))
    fb.op('JNull', reg=drv, offset=uid + 'rs')
    fb.op('SafeCast', dst=q, src=drv)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', DEP_OWN_TTL), offset=uid + 'rs')
    vx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'drx'), fb.dyn(u))
    vy = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dry'), fb.dyn(u))
    fb.op('JNull', reg=vx, offset=uid + 'rs')
    fb.op('JNull', reg=vy, offset=uid + 'rs')
    fb.op('SafeCast', dst=rx, src=vx)
    fb.op('SafeCast', dst=ry, src=vy)
    _dist2(fb, b, ue, rx, ry, q, q2)
    fb.op('JSGt', a=q, b=b.const('f64', DEP_ARRIVE_R2), offset=deny_lbl)
    fb.label(uid + 'rs')
    ua = b.as_a(u, 'ent.Army', uid + 'd')
    ord_r = fb.reg(cx.t('logic.ai.AIOrder'))
    _order_of(fb, b, cx, fac, ua, ord_r, uid + 'd')
    ot = b.field(ord_r, 'type')
    fb.op('JNull', reg=ot, offset=uid + 'd')
    oix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=oix, value=ot)
    fb.op('JEq', a=oix, b=b.const('i32', RESUPPLY), offset=deny_lbl)
    fb.label(uid + 'd')


def _build_trydeploy_gate(cx, new_ids):
    """Wrap `ent.Army.regularUpdateState`'s `ent.Unit.tryDeploy` call: stops vanilla engine auto-redeploy of
    `C_Drone` (`requiresDeployToAttack`) 2.5 s after `deployunits` undeploys it (`dut`/`drt`/`drp`/`fmsent`/`hp`)."""
    orig = cx.fn('ent.Unit.tryDeploy')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 1 or ft.ret.value != cx.t('bool'):
        raise ValueError('deploy-gate: ent.Unit.tryDeploy(Unit) -> Bool expected')
    caller = cx.fn('ent.Army.regularUpdateState')
    sites = [op for op in caller.ops if op.op == 'Call1' and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'deploy-gate: expected 1 tryDeploy call in regularUpdateState, found {len(sites)}')
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    deny = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=deny, value=False)
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.const('f64', 0))
    g = fb.try_()
    fb.op('JNull', reg=0, offset='g_end')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', 0), offset='g_end')
    ue = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ue, src=0)
    fac = b.call('ent.Entity.get_owner', ue)
    fb.op('JNull', reg=fac, offset='g_end')
    fb.op('JFalse', cond=b.field(fac, 'isAI'), offset='g_end')  # never interfere with human players
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    _deploy_hold_jump(fb, b, cx, 0, ue, fac, now, DEP_ART_HP, 'g_deny')
    fb.op('JAlways', offset='g_end')
    fb.label('g_deny')
    fb.op('Bool', dst=deny, value=True)
    fb.label('g_end')
    fb.end_try(g)
    fb.op('JTrue', cond=deny, offset='ret')
    fb.op('Call1', dst=res, fun=orig.findex.value, arg0=0)
    fb.op('JFalse', cond=res, offset='ret')
    g2 = fb.try_()
    fb.op('JSLte', a=now, b=b.const('f64', 0), offset='g2_end')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'dpt'), fb.dyn(0), fb.dyn(now))
    fb.label('g2_end')
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    gate_site(cx, sites[0], w, new_ids, 0, ('@owner',))  # rules/vgate.py
    return len(sites)


def _get_drone_need_fn(cx, new_ids):
    """Cached standalone HL fn: `(fac: Faction, center: Entity, r: f64, hp_thr: f64) -> i32`.
    Counts live friendly non-harvester Drones (`hasFlag(23)`) within `r` of `center` that are damaged
    (`< hp_thr`) or actively fighting (`isFighting`)."""
    fid = cx.__dict__.get('_aimod_drone_need')
    if fid is not None:
        new_ids.add(fid)
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('f64')], cx.t('i32'))
    b = B(fb)
    cnt = b.const('i32', 0)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    arr, alen = _my_armies(fb, b, 0, 'end')
    i = fb.reg(cx.t('i32'))
    xe = fb.reg(cx.t('ent.Entity'))
    flag = b.const('i32', DRONE_FLAG)
    x = _army_loop(fb, b, arr, alen, i, 'loop', 'end')
    fb.op('JNotNull', reg=b.field(x, 'harvestComponent'), offset='loop')
    fb.op('Mov', dst=xe, src=x)
    fb.op('JEq', a=xe, b=1, offset='loop')
    fb.op('JFalse', cond=b.call('ent.Unit.hasFlag', x, flag), offset='loop')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', xe, 1), b=2, offset='loop')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', xe), offset='hit')
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', xe), b=3, offset='loop')
    fb.label('hit')
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=cnt)
    fid = fb.build()
    cx.__dict__['_aimod_drone_need'] = fid
    new_ids.add(fid)
    return fid


def build_ability_gate(cx, new_ids):
    """Wrap the order-balance calls of tryUseOrderAbilities (unnamed (AIUnits, AIOrder) -> f64 helper, 3 sites)."""
    f = cx.fn('logic.ai.AIOrders.tryUseOrderAbilities')
    f64 = cx.t('f64')
    units_t, order_t = cx.t('logic.ai.AIUnits'), cx.t('logic.ai.AIOrder')
    sites = [op for op in f.ops if op.op == 'Call2' and f.regs[op.df['dst'].value].value == f64
             and f.regs[op.df['arg0'].value].value == units_t and f.regs[op.df['arg1'].value].value == order_t]
    tids = {op.df['fun'].value for op in sites}
    if len(sites) != 3 or len(tids) != 1:
        raise ValueError(f'ability-gate: expected 3 calls to one balance helper, found {len(sites)} to {tids}')
    tid = tids.pop()
    fb = FB(cx, [units_t, order_t], f64)
    b = B(fb)
    bal = fb.reg(f64)
    fb.op('Call2', dst=bal, fun=tid, arg0=0, arg1=1)
    fb.op('JNotEq', a=bal, b=b.const('f64', 1), offset='end')  # compare and move: nothing here can throw
    fb.op('Mov', dst=bal, src=b.const('f64', NO_ENEMY))
    fb.label('end')
    fb.op('Ret', ret=bal)
    w = fb.build()
    new_ids.add(w)
    for op in sites:
        gate_site(cx, op, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    return {'ability-gate': len(sites)}


def build_air(cx):
    """aimod_air(fac, p, r) -> number of armies of factions at war with fac flying (Unit.isFlying: ships, frigates)
    within r of p: what an installed F_Special_2 can shoot."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')], cx.t('i32'))
    b = B(fb)
    n = b.const('i32', 0)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    st = _state(fb, b, cx)
    armies = b.field(st, 'armies')
    fb.op('JNull', reg=armies, offset='end')
    alen = b.field(armies, 'length')
    i = fb.reg(cx.t('i32'))
    x = _army_loop(fb, b, armies, alen, i, 'loop', 'end')
    o = b.call('ent.Entity.get_owner', x)
    fb.op('JNull', reg=o, offset='loop')
    fb.op('JEq', a=o, b=0, offset='loop')
    fb.op('JFalse', cond=b.call('ent.Unit.isFlying', x), offset='loop')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', x, 0), offset='loop')  # fog: seen flyers only
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, 1), b=2, offset='loop')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, o), offset='loop')
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    fb.op('Ret', ret=n)
    return fb.build()


def build_aa_gate(cx, helpers, air, new_ids):
    """Wrap AIOrder.useAbilities' canUseAbilityOn call:
    - FSpecialInstall needs an at-war flying army within AA_DEPLOY_R (95u) of the unit (logs `aagate` per 30 s).
    - VEliteInstall / V_Hero_1_Skill: refuse if unit is already deployed (kills vanilla's 10 s toggle-OFF bug),
      has lifeRatio < REP_GATE_HP (0.45), or has 0 friendly damaged/fighting Drones within 35u / 50u.
    - E_Hero_1_Skill (Whitmore trophy-burn): allow only when lifeRatio < WHITMORE_SKILL_HP (0.60).
    - S_Hero_1_Skill (Drisq 100-Intel ability): allow only when faction Intel >= DRISQ_MIN_INTEL (250.0).
    - V_Hero_2_Skill (C'Tair Evasion): allow only when in combat and lifeRatio < CTAIR_SKILL_HP (0.65)."""
    orig = cx.fn('logic.faction.AbilityManager.canUseAbilityOn')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 5 or ft.ret.value != cx.t('bool') or args[1] != cx.t('String'):
        raise ValueError('aa-gate: canUseAbilityOn(mgr, id, args, ?, ?) -> Bool expected')
    drone_need = _get_drone_need_fn(cx, new_ids)
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=res, fun=orig.findex.value, args=[0, 1, 2, 3, 4])  # vanilla, outside any trap
    guard = fb.try_()
    fb.op('JFalse', cond=res, offset='end')
    fb.op('JNull', reg=1, offset='end')
    zi = b.const('i32', 0)
    kind_i = fb.reg(cx.t('i32'))  # 1=FSpecialInstall, 2=VEliteInstall, 3=V_Hero_1_Skill, 4=CDroneInstall, 5=E_Hero_1_Skill, 6=S_Hero_1_Skill, 7=V_Hero_2_Skill
    fb.op('Mov', dst=kind_i, src=zi)
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('FSpecialInstall'))), b=zi, offset='chk_ve')
    fb.op('Mov', dst=kind_i, src=b.const('i32', 1))
    fb.op('JAlways', offset='src_ok')
    fb.label('chk_ve')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('VEliteInstall'))), b=zi, offset='chk_vh')
    fb.op('Mov', dst=kind_i, src=b.const('i32', 2))
    fb.op('JAlways', offset='src_ok')
    fb.label('chk_vh')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('V_Hero_1_Skill'))), b=zi, offset='chk_cd')
    fb.op('Mov', dst=kind_i, src=b.const('i32', 3))
    fb.op('JAlways', offset='src_ok')
    fb.label('chk_cd')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('CDroneInstall'))), b=zi, offset='chk_eh')
    fb.op('Mov', dst=kind_i, src=b.const('i32', 4))
    fb.op('JAlways', offset='src_ok')
    fb.label('chk_eh')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('E_Hero_1_Skill'))), b=zi, offset='chk_sh_id')
    fb.op('Mov', dst=kind_i, src=b.const('i32', 5))
    fb.op('JAlways', offset='src_ok')
    fb.label('chk_sh_id')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('S_Hero_1_Skill'))), b=zi, offset='chk_vh2_id')
    fb.op('Mov', dst=kind_i, src=b.const('i32', 6))
    fb.op('JAlways', offset='src_ok')
    fb.label('chk_vh2_id')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('V_Hero_2_Skill'))), b=zi, offset='end')
    fb.op('Mov', dst=kind_i, src=b.const('i32', 7))
    fb.label('src_ok')
    srcd = fb.get(2, 'src')
    fb.op('JNull', reg=srcd, offset='end')
    dt = b.cast(srcd, 'DisplayTarget')
    fb.op('JNull', reg=dt, offset='end')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=dt)
    fb.op('JNotEq', a=ix, b=b.const('i32', UNIT_TGT), offset='end')
    u = fb.reg(cx.t('ent.Unit'))
    fb.op('EnumField', dst=u, value=dt, construct=UNIT_TGT, field=0)
    fb.op('JNull', reg=u, offset='end')
    ue = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ue, src=u)
    fac = b.call('ent.Entity.get_owner', ue)
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNotEq', a=kind_i, b=b.const('i32', 5), offset='chk_sh')
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', ue), b=_ratio(fb, b, WHITMORE_SKILL_HP), offset='rep_deny')
    fb.op('JAlways', offset='end')
    fb.label('chk_sh')
    fb.op('JNotEq', a=kind_i, b=b.const('i32', 6), offset='chk_vh2')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)),
          b=b.const('f64', DRISQ_MIN_INTEL), offset='rep_deny')
    fb.op('JAlways', offset='end')
    fb.label('chk_vh2')
    fb.op('JNotEq', a=kind_i, b=b.const('i32', 7), offset='chk_dep')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', ue), offset='rep_deny')
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', ue), b=_ratio(fb, b, CTAIR_SKILL_HP), offset='rep_deny')
    fb.op('JAlways', offset='end')
    fb.label('chk_dep')
    now = b.field(_state(fb, b, cx), 'time')
    _deploy_hold_jump(fb, b, cx, u, ue, fac, now, None, 'rep_deny')
    fb.op('JNotEq', a=kind_i, b=b.const('i32', 4), offset='chk_aa')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ue), b=_ratio(fb, b, DEP_ART_HP), offset='rep_deny')
    fb.op('JAlways', offset='end')
    fb.label('chk_aa')
    fb.op('JNotEq', a=kind_i, b=b.const('i32', 1), offset='rep_chk')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ue), b=_ratio(fb, b, REP_GATE_HP), offset='rep_deny')
    na = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=na, fun=air, arg0=fac, arg1=ue, arg2=b.const('f64', AA_DEPLOY_R))
    fb.op('JSGt', a=na, b=zi, offset='end')
    fb.op('Bool', dst=res, value=False)  # nothing it could shoot: no install
    _throttle(fb, b, cx, 'aagate', ue, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'aagate', [('f', fb.get(fac, 'kind')), ('a', ue)])
    fb.op('JAlways', offset='end')
    fb.label('rep_chk')
    fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', u), offset='rep_deny')  # kills 10s toggle-OFF bug
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ue), b=_ratio(fb, b, REP_GATE_HP), offset='rep_deny')
    rep_r = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rep_r, src=b.const('f64', REP_ELITE_R))
    fb.op('JNotEq', a=kind_i, b=b.const('i32', 3), offset='rep_cnt')
    fb.op('Mov', dst=rep_r, src=b.const('f64', REP_NUWA_R))
    fb.label('rep_cnt')
    nd = fb.reg(cx.t('i32'))
    fb.op('Call4', dst=nd, fun=drone_need, arg0=fac, arg1=ue, arg2=rep_r, arg3=_ratio(fb, b, REP_NEED_HP))
    fb.op('JSGt', a=nd, b=zi, offset='end')
    fb.label('rep_deny')
    fb.op('Bool', dst=res, value=False)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    caller = cx.fn('logic.ai.AIOrder.useAbilities')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'aa-gate: expected 1 canUseAbilityOn call in useAbilities, found {len(sites)}')
    for op in sites:
        gate_site(cx, op, w, new_ids, 0, ('owner',))  # rules/vgate.py
    n_td = _build_trydeploy_gate(cx, new_ids)
    return {'aa-gate': len(sites), 'deploy-gate': n_td}


def build_undeploy(cx, helpers, air):
    """aimod_undeploy(mil, dt) (see module doc)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = b.field(_state(fb, b, cx), 'time')
    _tick(fb, b, cx, t, CHECK, 'end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    on = b.field(orders, 'length')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')
    tu = cx.fn('ent.Unit.tryUndeploy')
    ref_t = cx.code.types[tu.type.value].definition.args[1].value
    eq = [n.findex.value for n in cx.code.natives if n.name.resolve(cx.code) == 'type_enum_eq']
    if len(eq) != 1:
        raise ValueError(f'undeploy: expected one native type_enum_eq, found {eq}')
    i, k, j, nm = (fb.reg(cx.t('i32')) for _ in range(4))
    ok, same = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    auto, ref = fb.reg(cx.t('bool')), fb.reg(ref_t)
    unit = fb.reg(cx.t('ent.Unit'))
    tgt = fb.reg(cx.t('DisplayTarget'))
    zi, one = b.const('i32', 0), b.const('i32', 1)

    a = _army_loop(fb, b, my_armies, mlen, i, 'army', 'end')
    fb.op('JTrue', cond=b.call('ent.Unit.canAutoUndeploy', a), offset='army')
    fb.op('JFalse', cond=b.call('ent.Unit.canUndeploy', a), offset='army')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=a)
    na = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=na, fun=air, arg0=fac, arg1=ae, arg2=b.const('f64', AA_UNDEPLOY_R))
    fb.op('JSLte', a=na, b=zi, offset='go')  # an anti-air turret with nothing flying in reach: useless installed
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', a), offset='army')
    fb.op('JFalse', cond=b.call('ent.Army.isInHostileZone', a), offset='army')
    fb.label('go')
    _throttle(fb, b, cx, 'undeploy', a, UNDEPLOY_GAP, 'army')
    fb.op('Bool', dst=auto, value=False)
    fb.op('Ref', dst=ref, src=auto)
    fb.op('Call2', dst=ok, fun=tu.findex.value, arg0=a, arg1=ref)
    fb.op('Mov', dst=nm, src=zi)
    fb.op('JFalse', cond=ok, offset='lg')
    # drop the stale Install block of this unit from every order (vanilla moveBlockedByAbility test)
    fb.op('Mov', dst=unit, src=a)
    fb.op('MakeEnum', dst=tgt, construct=UNIT_TGT, args=[unit])
    fb.op('Mov', dst=k, src=zi)
    b.loop_head('ord')
    fb.op('JSGte', a=k, b=on, offset='lg')
    o = b.cast(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=o, offset='ord')
    blocks = b.field(o, 'noMoveAbilities')
    fb.op('JNull', reg=blocks, offset='ord')
    fb.op('Mov', dst=j, src=b.field(blocks, 'length'))
    b.loop_head('blk')  # backwards: removal keeps the lower indices valid
    fb.op('JSLte', a=j, b=zi, offset='ord')
    fb.op('Sub', dst=j, a=j, b=one)
    ab = b.as_a(b.call('hl.types.ArrayObj.getDyn', blocks, j), 'logic.faction.Ability', 'blk')
    fb.op('Call2', dst=same, fun=eq[0], arg0=b.field(ab, 'src'), arg1=tgt)
    fb.op('JFalse', cond=same, offset='blk')
    b.call('hl.types.ArrayObj.remove', blocks, fb.dyn(ab))
    fb.op('Incr', dst=nm)
    fb.op('JAlways', offset='blk')
    fb.label('lg')
    _log_ev(fb, b, cx, helpers, 'undeploy', [('f', fb.get(fac, 'kind')), ('a', a), ('ok', ok), ('nm', nm),
                                             ('sup', b.call('ent.Army.get_supply', a)), ('air', na)])
    fb.op('JAlways', offset='army')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
