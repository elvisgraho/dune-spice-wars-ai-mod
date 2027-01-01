"""Choose the coalition member that prepares Defense Breaches and Administrative Burden.

A member's plan level, held operations and agent levels are its own private state (AI-POLICY: a rival's plan is never
read). So "never stacked" is decided by a rule every member evaluates the same way from what any player sees (who is at
war with the leader, in the state's faction order) and from the two posts the members already make for the base kill
(like the muster's power posts): `bckb` (holds or has started Defense Breaches) and `bcl2` (meets the Landsraad
requirement, normally 2 or 1 with Tessia). Among live attackers of this exact base the preparer is the first with a fresh kit
post, else the one with the least ETA among those with a fresh readiness post (`bcin`, posted with `bcl2`: the seconds until its Intel
and Solari cover the engine's Defense Breaches quote at its own net production, `kit_eta`; killplan 590cda3d, first in order
gave the role to Harkonnen at 260 Intel while Fremen, at 462, spent its Intel on 100-Intel operations as a non-preparer; it
was the most Intel before 5df0e23c, which is the same pick only at equal income), else the first in order. A member that cannot reach Landsraad 2
(all agents placed elsewhere, 151125: Harkonnen at 0 for 1000 s) therefore yields to one that has it (Fremen), and a member
already holding the kit keeps the role. Each member checks only itself against that result, so they agree.
"""
from rules import bkstate as bks
from rules.common import RES_INTEL, RES_SOLARI, _age, _global_map, _uid, game_rows
from rules.factions.vernius.agents import mission_staffing
from rules.vgate import vanilla_gate


AG_LAND_N = next(q['level'] for m in game_rows('mission') if m['id'] == 'MDefenseSabotage'
                 for q in m['requiredLevels'] if q['category'] == 'ILandsraad')
DS_FINISH_HP = 0.20    # spend on immediate combat once the target has at most 20% life
DS_IMMINENT_ETA = 5.0  # days remaining before the rival wins, too late to save and prepare


def kit_target(fb, b, cx, fac, leader, no):
    """Return a live campaign base worth preparing Defense Breaches against.

    Buying, freeing a held slot and delaying an assassination must agree on this.
    """
    be = bks.camp_base(fb, b, cx, fac, leader, no)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', be), offset=no)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', b.as_a(be, 'ent.Structure', no)), offset=no)
    fb.op('JSLte', a=b.call('ent.Entity.get_lifeRatio', be), b=b.const('f64', DS_FINISH_HP), offset=no)
    ok = _uid('kto')
    ev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(leader))
    fb.op('JNull', reg=ev, offset=ok)
    eta = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=eta, src=ev)
    fb.op('JSLte', a=eta, b=b.const('f64', 0), offset=ok)
    fb.op('JSLte', a=eta, b=b.const('f64', DS_IMMINENT_ETA), offset=no)
    fb.label(ok)
    return be


def require_fresh_kit_post(fb, b, cx, fac, name, now, no):
    """Only trust a current report from an already checked wave member."""
    age = _age(fb, b, cx, _global_map(fb, b, cx, name), fac, now, no)
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=no)
    fb.op('JSGt', a=age, b=b.const('f64', bks.PREP_FRESH), offset=no)


def read_kit_eta(fb, b, cx, fac, now, eta, no):
    """Only a fresh Landsraad post with a reachable quote can justify relying on a partner."""
    require_fresh_kit_post(fb, b, cx, fac, bks.LAND_L2, now, no)
    iv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KIT_ETA), fb.dyn(fac))
    fb.op('JNull', reg=iv, offset=no)
    fb.op('SafeCast', dst=eta, src=iv)
    fb.op('JSLt', a=eta, b=b.const('f64', 0), offset=no)
    fb.op('JSGte', a=eta, b=b.const('f64', bks.KIT_ETA_NONE), offset=no)


def kit_land_target(fb, b, cx, fac):
    """Defense Breaches needs Landsraad 2, or 1 with Tessia. Keep observed levels raw."""
    return mission_staffing(fb, b, cx, fac, b.const('i32', AG_LAND_N))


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


def kit_eta(fb, b, cx, fac, eta):
    """eta (f64 reg) = seconds until `fac` can pay Defense Breaches (MDefenseSabotage): the engine's quote (`getMissionCost` of
    its available-missions entry, as slots._campaign_buyable) against its Intel and Solari stock at its net production per day
    (`getCachedResNetProd`, 30 s a day; the longer of the two). 0: payable now. bks.KIT_ETA_NONE: not on its list, locked
    (below Landsraad 2), or short of a resource it does not produce. Falls through."""
    u = _uid('ke')
    done = u + 'd'
    fb.op('Mov', dst=eta, src=b.const('f64', bks.KIT_ETA_NONE))
    mm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=mm, offset=done)
    avm = b.call('logic.faction.MissionManager.getAvailableMissions', mm)
    fb.op('JNull', reg=avm, offset=done)
    avc = b.call('hl.types.ArrayObj.copy', avm)  # the engine's mission arrays are shared statics
    j = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head(u)
    fb.op('JSGte', a=j, b=b.field(avc, 'length'), offset=done)
    el = b.call('hl.types.ArrayObj.getDyn', avc, j)
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=el, offset=u)
    inf = fb.get(el, 'inf')
    fb.op('JNull', reg=inf, offset=u)
    mid = b.cast(fb.get(inf, 'id'), 'String')
    fb.op('JNull', reg=mid, offset=u)
    fb.op('JNotEq', a=b.call('String.__compare', mid, fb.dyn(fb.string('MDefenseSabotage'))), b=b.const('i32', 0), offset=u)
    tf = b.cast(fb.get(el, 'targetFaction'), 'ent.Faction')
    fb.op('JTrue', cond=b.call('logic.faction.MissionManager.isMissionLocked', mm, inf, tf), offset=done)
    cost = b.call('logic.faction.MissionManager.getMissionCost', mm, inf, tf)
    fb.op('JNull', reg=cost, offset=done)
    fb.op('Mov', dst=eta, src=b.const('f64', 0))
    need, rate = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    for name, rid in (('Intel', RES_INTEL), ('Solari', RES_SOLARI)):
        nx = _uid('kr')
        fb.op('Sub', dst=need, a=b.call('$HTools.getResAmount', fb.string(name), cost),
              b=b.call('ent.Faction.getResource', fac, b.const('i32', rid)))
        fb.op('JSLte', a=need, b=b.const('f64', 0), offset=nx)
        fb.op('Mov', dst=rate, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', rid)))
        short = _uid('ks')
        fb.op('JSGt', a=rate, b=b.const('f64', 0), offset=short)
        fb.op('Mov', dst=eta, src=b.const('f64', bks.KIT_ETA_NONE))
        fb.op('JAlways', offset=done)
        fb.label(short)
        fb.op('SDiv', dst=need, a=need, b=rate)
        fb.op('Mul', dst=need, a=need, b=b.const('f64', bks.KIT_DAY_S))
        fb.op('JSLte', a=need, b=eta, offset=nx)
        fb.op('Mov', dst=eta, src=need)
        fb.label(nx)
    fb.label(done)


def post_land(fb, b, cx, fac, t):
    """Post readiness at this faction's required level. The engine quote still checks mission locks."""
    mp = _global_map(fb, b, cx, bks.LAND_L2)
    ip = _global_map(fb, b, cx, bks.KIT_ETA)
    lv = land_level(fb, b, cx, fac)
    no, done = _uid('pln'), _uid('pld')
    fb.op('JSLt', a=lv, b=kit_land_target(fb, b, cx, fac), offset=no)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(fac), fb.dyn(t))
    eta = fb.reg(cx.t('f64'))
    kit_eta(fb, b, cx, fac, eta)
    b.call('haxe.ds.ObjectMap.set', ip, fb.dyn(fac), fb.dyn(eta))
    fb.op('JAlways', offset=done)
    fb.label(no)
    b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', ip, fb.dyn(fac))
    fb.label(done)


def kit_preparer(fb, b, cx, state, fac, bkl, no, *, base=None, unstaffed=None, supplied=None):
    """Fall through for the preparer. Reuse the election for staffing and budget decisions.

    Agents use `unstaffed` to keep staffing before war or without viable help.
    Buyers use `supplied` to release the reserve when a partner has the mission.
    """
    u = _uid('kp')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, bkl), offset=unstaffed or no)
    if base is None:
        base = bks.camp_base(fb, b, cx, fac, bkl, no)
    fs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset=unstaffed or no)
    t = b.field(state, 'time')
    best = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=best)
    bt, tr = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=bt, src=b.const('i32', -1))
    bi, ci = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # kit ETA of the best so far / of this candidate (rank 1 ties)
    fb.op('Mov', dst=bi, src=b.const('f64', bks.KIT_ETA_NONE))
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(u)
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset=u + 'd')
    key = b.call('hl.types.ArrayObj.getDyn', fs, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=key, offset=u)
    f = bks.wave_member(fb, b, cx, state, key, base, u)
    vanilla_gate(fb, b, f, u)  # vanilla factions do not run our opsbrain and must not win kit-preparer ties
    fb.op('Mov', dst=tr, src=b.const('i32', 0))
    fb.op('Mov', dst=ci, src=b.const('f64', bks.KIT_ETA_NONE))
    require_fresh_kit_post(fb, b, cx, f, bks.KIT_BREACH, t, u + 'land')
    fb.op('Mov', dst=tr, src=b.const('i32', 2))
    fb.op('JAlways', offset=u + 'ni')
    fb.label(u + 'land')
    read_kit_eta(fb, b, cx, f, t, ci, u + 'ni')
    fb.op('Mov', dst=tr, src=b.const('i32', 1))
    fb.label(u + 'ni')
    fb.op('JSLt', a=tr, b=bt, offset=u)
    fb.op('JSGt', a=tr, b=bt, offset=u + 'tk')
    fb.op('JNotEq', a=tr, b=b.const('i32', 1), offset=u)  # a tie: the first of a kit rank keeps it; rank 1 goes to the soonest kit
    fb.op('JSGte', a=ci, b=bi, offset=u)
    fb.label(u + 'tk')
    fb.op('Mov', dst=bt, src=tr)
    fb.op('Mov', dst=bi, src=ci)
    fb.op('Mov', dst=best, src=f)
    fb.op('JAlways', offset=u)
    fb.label(u + 'd')
    if unstaffed is not None:
        fb.op('JSLt', a=bt, b=b.const('i32', 1), offset=unstaffed)
    # A remembered front may have no bound participants yet. Prepare locally.
    fb.op('JNull', reg=best, offset=u + 'ok')
    fb.op('JEq', a=best, b=fac, offset=u + 'ok')
    # Coalition self-prep fallback (Match #113): when no war partner currently holds/prepares MDefenseSabotage
    # (bt < 2), allow an actively assaulting member (PLAN_LEVEL >= 2, PHASE >= 1, ILandsraad >= 2) to also
    # self-prep the kit so a stalling/Phase-0 designated preparer never locks coalition waves into full base armor.
    fb.op('JSGte', a=bt, b=b.const('i32', 2), offset=supplied or no)
    bks.plan_level_below(fb, b, cx, fac, 2, no)
    fb.op('JSLt', a=land_level(fb, b, cx, fac), b=kit_land_target(fb, b, cx, fac), offset=no)
    kp_phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(base))
    fb.op('JNull', reg=kp_phv, offset=no)
    kp_phi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=kp_phi, src=kp_phv)
    fb.op('JSLt', a=kp_phi, b=b.const('i32', 1), offset=no)
    fb.label(u + 'ok')


KIT_DUE_T = 90  # s: a kit request (map KIT_WANT) counts this long as 'the strike is due'


def kit_due(fb, b, cx, state, fac, be, no):
    """Fall through when the strike against the checked base `be` is due. The kit gate
    waited on Defense Breaches within KIT_DUE_T s (map KIT_WANT, posted by bkcamp/phase.py `kit_gate`: the go bars are met and no kit
    is held) or the go runs (phase 2); else jump to `no`. Atreides with its base under siege is not due (Cease Fire first: own_base_siege).
    One test for the kit's purchase (opsbrain/buying.py) and the slot the arbiter frees for it (slots.py rule 4): no held op is
    cancelled for a kit that is not offered. Not a gate on the attack: the go and its kit wait are the campaign's."""
    u = _uid('kd')
    ph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(be))
    fb.op('JNull', reg=ph, offset=u + 'nw')
    pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=pi, src=ph)
    fb.op('JEq', a=pi, b=b.const('i32', 2), offset=u + 'dy')
    fb.label(u + 'nw')
    wv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KIT_WANT), fb.dyn(be))
    fb.op('JNull', reg=wv, offset=no)
    wt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=wt, src=wv)
    fb.op('Sub', dst=wt, a=b.field(state, 'time'), b=wt)
    fb.op('JSLt', a=wt, b=b.const('f64', 0), offset=no)
    fb.op('JSGt', a=wt, b=b.const('f64', KIT_DUE_T), offset=no)
    fb.label(u + 'dy')
    kd = b.cast(fb.get(fac, 'kind'), 'String')
    fb.op('JNull', reg=kd, offset=u + 'ns')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('Atreides'))), b=b.const('i32', 0), offset=u + 'ns')
    bks.own_base_siege(fb, b, cx, fac, no)
    fb.label(u + 'ns')
