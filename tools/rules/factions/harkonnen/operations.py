"""Spend Harkonnen combat missions only where the effect can reach a real fight.

Warzones can straddle zone boundaries. A common enemy at a base doesn't imply
alliance, and a pillage order can stay in Action long after its garrison dies.
"""
from rules import bkstate as bks
from rules.armyclaims import _bk_target
from rules.common import (
    ATTR_NOFIGHT, ATTR_OPBLOCK, ENGAGE_R, OPS_B_HI, OPS_FIGHT_H,
    _army_loop, _global_map, _ratio, _uid,
)
from rules.factions.common import jump_unless_councillor

RULE_LOG_GROUP = 'opsbrain'
OPS_BOLD = ('MSleeperAgents', 'MCombatDrugs')  # fight retreat x OPS_BOLD_K in their zone while they run
FIELD_MIN = 2       # avoid spending a mission on a lone skirmisher
BASE_MIN = 3        # wait for the assault group to arrive
BASE_DEF_MIN = 2    # Sleeper needs defenders, or one with at least OPS_FIGHT_H power
OPS_DRUG_HI = 1.4       # standalone Drugs only in a close field fight
OPS_DRUG_HI_KUDU = 1.75 # relaxed standalone Drugs cap with Umman Kudu (+1 armor during Harkonnen ops)
OPS_DRUG_SITE = 1.2     # no regeneration under Drugs, so require a winning garrison fight
OPS_SURPLUS_INT = 300.0        # abundant-Intel floor offering MEMPBomb & MScavengerTeam
OPS_SURPLUS_INT_PITER = 240.0  # lowered floor with Piter De Vries (-20% op cost per sacrifice)
DS_P0_BUY_MIN = 200.0          # Phase-0 Intel floor unlocking tactical ops
DS_P0_BUY_MIN_PITER = 160.0    # lowered Phase-0 floor with Piter De Vries


def emit_surplus_intel_floor(fb, b, cx, fac, dst_sur, dst_p0):
    """Set `(dst_sur, dst_p0)` f64 regs to `(300.0, 200.0)`, lowered to `(240.0, 160.0)` with Piter De Vries."""
    fb.op('Mov', dst=dst_sur, src=b.const('f64', OPS_SURPLUS_INT))
    fb.op('Mov', dst=dst_p0, src=b.const('f64', DS_P0_BUY_MIN))
    nopit = _uid('hkp')
    jump_unless_councillor(fb, b, cx, fac, 'piter', nopit)
    fb.op('Mov', dst=dst_sur, src=b.const('f64', OPS_SURPLUS_INT_PITER))
    fb.op('Mov', dst=dst_p0, src=b.const('f64', DS_P0_BUY_MIN_PITER))
    fb.label(nopit)


def _missions(ops, lst, miss):
    """Skip the army scans when neither mission is ready. Keep a null for each missing one."""
    fb, cx = ops.fb, ops.cx

    def optional(mid):
        done = _uid('hkheld')
        result = fb.reg(cx.t('logic.faction.Mission'))
        fb.op('Null', dst=result)
        ready = ops.held(lst, mid, done)
        fb.op('Mov', dst=result, src=ready)
        fb.label(done)
        return result

    drugs = optional('MCombatDrugs')
    sleeper = optional('MSleeperAgents')
    have = _uid('hkhave')
    fb.op('JNotNull', reg=drugs, offset=have)
    fb.op('JNull', reg=sleeper, offset=miss)
    fb.label(have)
    return drugs, sleeper


class _Support:
    """Registers for a single zone. Mechanical units still fight but cannot take Drugs or spawn sleepers."""

    def __init__(self, ops):
        self.fb, self.b = ops.fb, ops.b
        self.allies = ops.b.const('i32', 0)
        self.infantry = ops.b.const('i32', 0)
        self.can_spawn = ops.fb.reg(ops.cx.t('bool'))
        ops.fb.op('Bool', dst=self.can_spawn, value=False)

    def count(self, army, skip, *, ally):
        """Count a local participant. Permanent infantry on either side can produce sleepers."""
        fb, b = self.fb, self.b
        if ally:
            fb.op('Incr', dst=self.allies)
        fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', army), offset=skip)
        if ally:
            fb.op('Incr', dst=self.infantry)
        fb.op('JTrue', cond=b.call('ent.Entity.isTemporary', army), offset=skip)
        fb.op('Bool', dst=self.can_spawn, value=True)

    def fields(self):
        return [('n', self.fb.dyn(self.allies)), ('inf', self.fb.dyn(self.infantry))]


def _zone_armies(ops, armies, zone, loop, done, *, visible=False):
    """Emit the loop head for live, deployed, non-harvester armies in the effect zone."""
    fb, b = ops.fb, ops.b
    fb.op('JNull', reg=armies, offset=done)
    army = _army_loop(fb, b, armies, b.field(armies, 'length'), fb.reg(ops.cx.t('i32')), loop, done)
    fb.op('JNotNull', reg=b.field(army, 'harvestComponent'), offset=loop)
    if visible:
        fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', army, ops.fac), offset=loop)
    else:
        fb.op('JNotEq', a=b.call('ent.Entity.get_owner', army), b=ops.fac, offset=loop)
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', army), b=zone, offset=loop)
    return army


def field_fight(ops, lst, zone, ours, enemies, balance, extra, miss, cast, *, bk_live=None, bk_zone=None):
    """Keep the warzone power estimate, but decide each mission from units in its actual zone.
    Preserves MCombatDrugs during a live Phase-2 base assault (`bk_live`) on zones other than `bk_zone`, and
    relaxes the standalone Drugs cap up to OPS_B_HI on own-village faction defenses (`zone.owner == fac`)."""
    fb, b = ops.fb, ops.b
    drugs, sleeper = _missions(ops, lst, miss)
    if bk_live is not None:
        keep_d = _uid('hkbd')
        fb.op('JFalse', cond=bk_live, offset=keep_d)
        if bk_zone is not None:
            fb.op('JNull', reg=bk_zone, offset=keep_d + 'n')
            fb.op('JEq', a=zone, b=bk_zone, offset=keep_d)
            fb.label(keep_d + 'n')
        fb.op('Null', dst=drugs)
        fb.op('JNull', reg=sleeper, offset=miss)
        fb.label(keep_d)
    ops.attr(zone, ATTR_NOFIGHT, miss)
    force = _Support(ops)
    army = _zone_armies(ops, ours, zone, 'hk_own', 'hk_ready')
    force.count(army, 'hk_own', ally=True)
    fb.op('JAlways', offset='hk_own')
    fb.label('hk_ready')
    fb.op('JSLt', a=force.allies, b=b.const('i32', FIELD_MIN), offset=miss)
    fields = extra + force.fields()
    fb.op('JNull', reg=sleeper, offset='hk_solo')
    ops.ztrait(zone, 'TSleeperAgents', 'hk_solo')
    fb.op('JTrue', cond=force.can_spawn, offset='hk_spawn')
    enemy = _zone_armies(ops, enemies, zone, 'hk_enemy', 'hk_solo', visible=True)
    force.count(enemy, 'hk_enemy', ally=False)
    fb.label('hk_spawn')
    ops.cast('MSleeperAgents', sleeper, 'fight', 'hk_solo', zone=zone, extra=fields)
    fb.op('JNull', reg=drugs, offset=cast)
    fb.op('JSLt', a=force.infantry, b=b.const('i32', FIELD_MIN), offset=cast)
    ops.ztrait(zone, 'TCombatDrugs', cast)
    ops.cast('MCombatDrugs', drugs, 'combo', cast, zone=zone, extra=fields)
    fb.op('JAlways', offset=cast)
    fb.label('hk_solo')
    fb.op('JNull', reg=drugs, offset=miss)
    fb.op('JSLt', a=force.infantry, b=b.const('i32', FIELD_MIN), offset=miss)
    drug_hi = _ratio(fb, b, OPS_DRUG_HI)
    nokudu = _uid('hkkd')
    jump_unless_councillor(fb, b, ops.cx, ops.fac, 'kudu', nokudu)
    fb.op('Mov', dst=drug_hi, src=_ratio(fb, b, OPS_DRUG_HI_KUDU))
    fb.label(nokudu)
    noodef = _uid('hkod')
    fb.op('JNotEq', a=b.field(zone, 'owner'), b=ops.fac, offset=noodef)
    fb.op('Mov', dst=drug_hi, src=_ratio(fb, b, OPS_B_HI))
    fb.label(noodef)
    fb.op('JSGt', a=balance, b=drug_hi, offset=miss)
    ops.ztrait(zone, 'TCombatDrugs', miss)
    ops.cast('MCombatDrugs', drugs, 'fight', miss, zone=zone, extra=fields)
    fb.op('JAlways', offset=cast)


def pillage(ops, lst, zone, target, order, pw, their_side, miss, cast, *, bk_live=None, bk_zone=None):
    """Require actual infantry contact and a meaningful garrison before paying for Drugs.
    Preserves MCombatDrugs during a live Phase-2 base assault (`bk_live`) on zones other than `bk_zone`."""
    fb, b, cx = ops.fb, ops.b, ops.cx
    if bk_live is not None:
        keep_p = _uid('hkbp')
        fb.op('JFalse', cond=bk_live, offset=keep_p)
        if bk_zone is not None:
            fb.op('JNull', reg=bk_zone, offset=keep_p + 'n')
            fb.op('JEq', a=zone, b=bk_zone, offset=keep_p)
            fb.label(keep_p + 'n')
        fb.op('JAlways', offset=miss)
        fb.label(keep_p)
    drugs = ops.held(lst, 'MCombatDrugs', miss)
    ops.attr(zone, ATTR_NOFIGHT, miss)
    ops.ztrait(zone, 'TCombatDrugs', miss)
    hostile = fb.reg(cx.t('f64'))
    their_side(hostile)
    fb.op('JSLt', a=hostile, b=b.const('f64', OPS_FIGHT_H), offset=miss)
    power, unit_power = b.const('f64', 0), fb.reg(cx.t('f64'))
    fighting = b.const('i32', 0)
    army = _zone_armies(ops, b.field(order, 'units'), zone, 'hk_site', 'hk_site_done')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', army, target), b=b.const('f64', ENGAGE_R), offset='hk_site')
    fb.op('Call1', dst=unit_power, fun=pw, arg0=army)
    fb.op('Add', dst=power, a=power, b=unit_power)
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', army), offset='hk_site')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', army), offset='hk_site')
    fb.op('Incr', dst=fighting)
    fb.op('JAlways', offset='hk_site')
    fb.label('hk_site_done')
    fb.op('JEq', a=fighting, b=b.const('i32', 0), offset=miss)
    balance = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=balance, a=power, b=hostile)
    fb.op('JSLt', a=balance, b=_ratio(fb, b, OPS_DRUG_SITE), offset=miss)
    fb.op('JSGt', a=balance, b=_ratio(fb, b, OPS_B_HI), offset=miss)
    ops.cast('MCombatDrugs', drugs, 'pillage', miss, zone=zone,
             extra=[('s', target), ('inf', fb.dyn(fighting)), ('M', power), ('H', hostile)])
    fb.op('JAlways', offset=cast)


def base_assault(ops, lst, state, pw):
    """Support a live base strike. Only our troops and visible allies can receive Drugs."""
    # opsbrain exports build_ops, which imports this module during package initialization.
    from rules.opsbrain.fieldops import BREACH_R, _bk_cd, _bk_live_go

    fb, b, cx, fac, t = ops.fb, ops.b, ops.cx, ops.fac, ops.t
    g = fb.try_()
    leader = _bk_target(fb, b, cx, fac, 'hk_end')
    base = bks.camp_base(fb, b, cx, fac, leader, 'hk_end')
    drugs, sleeper = _missions(ops, lst, 'hk_end')
    elapsed = b.const('f64', 0)
    _bk_live_go(fb, b, cx, base, t, elapsed, 'hk_end')
    zone = b.call('ent.Entity.get_zone', base)
    fb.op('JNull', reg=zone, offset='hk_end')
    ops.attr(zone, ATTR_OPBLOCK, 'hk_end')
    ops.attr(zone, ATTR_NOFIGHT, 'hk_end')
    home = b.call('ent.Faction.get_mainBase', fac)
    force = _Support(ops)
    defenders = b.const('i32', 0)
    power, unit_power = b.const('f64', 0), fb.reg(cx.t('f64'))
    army = _zone_armies(ops, b.field(state, 'armies'), zone, 'hk_a', 'hk_ad', visible=True)
    owner = b.call('ent.Entity.get_owner', army)
    fb.op('JNull', reg=owner, offset='hk_a')
    fb.op('JEq', a=owner, b=leader, offset='hk_def')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, owner, leader), offset='hk_a')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', army, base), b=b.const('f64', BREACH_R), offset='hk_a')
    # Army.isAlly expects an entity owned by the caster. A rival may be attacking the same base.
    fb.op('JEq', a=owner, b=fac, offset='hk_ally')
    fb.op('JNull', reg=home, offset='hk_a')
    fb.op('JFalse', cond=b.call('ent.Army.isAlly', army, home), offset='hk_a')
    fb.label('hk_ally')
    force.count(army, 'hk_a', ally=True)
    fb.op('JAlways', offset='hk_a')
    fb.label('hk_def')
    fb.op('Incr', dst=defenders)
    fb.op('Call1', dst=unit_power, fun=pw, arg0=army)
    fb.op('Add', dst=power, a=power, b=unit_power)
    force.count(army, 'hk_a', ally=False)
    fb.op('JAlways', offset='hk_a')
    fb.label('hk_ad')
    fb.op('JSLt', a=force.allies, b=b.const('i32', BASE_MIN), offset='hk_end')
    fields = force.fields()
    fb.op('JNull', reg=drugs, offset='hk_sl')
    fb.op('JSLt', a=force.infantry, b=b.const('i32', BASE_MIN), offset='hk_sl')
    bccd = _global_map(fb, b, cx, 'bccd')
    _bk_cd(fb, b, bccd, base, t, elapsed, 'hk_sl', 'hk_cdg')
    ops.ztrait(zone, 'TCombatDrugs', 'hk_sl')
    ops.cast('MCombatDrugs', drugs, 'basekill', 'hk_sl', zone=zone, extra=fields)
    b.call('haxe.ds.ObjectMap.set', bccd, fb.dyn(base), fb.dyn(t))
    fb.label('hk_sl')
    fb.op('JNull', reg=sleeper, offset='hk_end')
    fb.op('JFalse', cond=force.can_spawn, offset='hk_end')
    fb.op('JSGte', a=defenders, b=b.const('i32', BASE_DEF_MIN), offset='hk_sld')
    fb.op('JSLt', a=power, b=b.const('f64', OPS_FIGHT_H), offset='hk_end')
    fb.label('hk_sld')
    bcsl = _global_map(fb, b, cx, 'bcsl')
    _bk_cd(fb, b, bcsl, base, t, elapsed, 'hk_end', 'hk_slg')
    ops.ztrait(zone, 'TSleeperAgents', 'hk_end')
    ops.cast('MSleeperAgents', sleeper, 'basekill', 'hk_end', zone=zone,
             extra=fields + [('nd', fb.dyn(defenders)), ('H', power)])
    b.call('haxe.ds.ObjectMap.set', bcsl, fb.dyn(base), fb.dyn(t))
    fb.label('hk_end')
    fb.end_try(g)


def base_defense(ops, lst, state, casted):
    """Defend a living owned Main Base under active enemy siege with Combat Drugs and Sleeper Agents."""
    from rules.opsbrain.fieldops import (
        BASEDEF_DMG_HOST_MIN, BASEDEF_DMG_LR, BASEDEF_HOST_MIN, BASEDEF_R,
    )

    fb, b, cx, fac = ops.fb, ops.b, ops.cx, ops.fac
    g = fb.try_()
    fb.op('JTrue', cond=casted, offset='hkbd_end')
    drugs, sleeper = _missions(ops, lst, 'hkbd_end')
    ours = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ours, offset='hkbd_end')
    sarr = b.field(state, 'armies')
    fb.op('JNull', reg=sarr, offset='hkbd_end')
    si = fb.reg(cx.t('i32'))
    aj = fb.reg(cx.t('i32'))
    n_host = fb.reg(cx.t('i32'))
    se = fb.reg(cx.t('ent.Entity'))
    ae = fb.reg(cx.t('ent.Entity'))
    force = _Support(ops)
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    b.loop_head('hkbd_s')
    fb.op('JSGte', a=si, b=b.field(ours, 'length'), offset='hkbd_end')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', ours, si), 'ent.Structure')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=s, offset='hkbd_s')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', s), offset='hkbd_s')
    fb.op('Mov', dst=se, src=s)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='hkbd_s')
    zone = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=zone, offset='hkbd_s')
    ops.attr(zone, ATTR_OPBLOCK, 'hkbd_s')
    ops.attr(zone, ATTR_NOFIGHT, 'hkbd_s')
    fb.op('Mov', dst=force.allies, src=b.const('i32', 0))
    fb.op('Mov', dst=force.infantry, src=b.const('i32', 0))
    fb.op('Bool', dst=force.can_spawn, value=False)
    fb.op('Mov', dst=n_host, src=b.const('i32', 0))
    army = _army_loop(fb, b, sarr, b.field(sarr, 'length'), aj, 'hkbd_a', 'hkbd_ad')
    fb.op('JNotNull', reg=b.field(army, 'harvestComponent'), offset='hkbd_a')
    fb.op('Mov', dst=ae, src=army)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ae, se), b=b.const('f64', BASEDEF_R), offset='hkbd_a')
    owner = b.call('ent.Entity.get_owner', army)
    fb.op('JNull', reg=owner, offset='hkbd_a')
    fb.op('JEq', a=owner, b=fac, offset='hkbd_ally')
    fb.op('JTrue', cond=b.call('ent.Army.isAlly', army, se), offset='hkbd_ally')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, owner), offset='hkbd_a')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', army, fac), offset='hkbd_a')
    fb.op('Incr', dst=n_host)
    force.count(army, 'hkbd_a', ally=False)
    fb.op('JAlways', offset='hkbd_a')
    fb.label('hkbd_ally')
    force.count(army, 'hkbd_a', ally=True)
    fb.op('JAlways', offset='hkbd_a')
    fb.label('hkbd_ad')
    lr = b.call('ent.Entity.get_lifeRatio', se)
    fb.op('JSGte', a=n_host, b=b.const('i32', BASEDEF_HOST_MIN), offset='hkbd_go')
    fb.op('JSLt', a=n_host, b=b.const('i32', BASEDEF_DMG_HOST_MIN), offset='hkbd_s')
    fb.op('JSGte', a=lr, b=b.const('f64', BASEDEF_DMG_LR), offset='hkbd_s')
    fb.label('hkbd_go')
    fields = force.fields() + [('s', se), ('nh', fb.dyn(n_host)), ('lr', lr)]
    fb.op('JNull', reg=drugs, offset='hkbd_sl')
    fb.op('JSLt', a=force.infantry, b=b.const('i32', BASE_MIN), offset='hkbd_sl')
    ops.ztrait(zone, 'TCombatDrugs', 'hkbd_sl')
    ops.cast('MCombatDrugs', drugs, 'basedef', 'hkbd_sl', zone=zone, extra=fields)
    fb.op('Bool', dst=casted, value=True)
    fb.op('JAlways', offset='hkbd_end')
    fb.label('hkbd_sl')
    fb.op('JNull', reg=sleeper, offset='hkbd_s')
    fb.op('JFalse', cond=force.can_spawn, offset='hkbd_s')
    fb.op('JSLt', a=n_host, b=b.const('i32', BASEDEF_HOST_MIN), offset='hkbd_s')
    ops.ztrait(zone, 'TSleeperAgents', 'hkbd_s')
    ops.cast('MSleeperAgents', sleeper, 'basedef', 'hkbd_s', zone=zone, extra=fields)
    fb.op('Bool', dst=casted, value=True)
    fb.op('JAlways', offset='hkbd_end')
    fb.label('hkbd_end')
    fb.end_try(g)
