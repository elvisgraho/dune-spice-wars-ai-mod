"""Operation cast helpers and the ordered per-faction trigger pass.

The trigger order is unchanged: slot maintenance, extraction, defense, worm
responses, combat and siege support. Detailed conditions: docs/AI-POLICY.md.
"""
from rules import bkstate as bks
from rules.armyclaims import _bk_target
from rules.common import (
    ACTION, ATTR_NOFIGHT, ATTR_OPBLOCK, B, BK_AB_MIN, BK_AB_PEAK_T, BK_AB_WIPE, BK_LIVE_T,
    CONTEST_SPD, FB, LOCAL, MILITARY, OPS_BIGFIGHT, OPS_BOLD_K, OPS_B_HI, OPS_B_LO, OPS_CHECK,
    OPS_FIGHT_H, OPS_SAB_SHARE, OPS_SCAV_B, OPS_SCAV_H, OPS_THUMP_DEPTH, OPS_THUMP_HOPE, OPS_THUMP_NEAR,
    OPS_THUMP_PW, OPS_WZB_T, RALLY_R, REGROUP, RES_INTEL, RETREAT, _army_loop, _fac_map,
    _global_map, _log_ev, _my_armies, _new_array, _ratio, _state, _strong_site, _throttle, _tick,
    _uid,
)
from rules.factions.hooks import BOLD_OPS, OpCastCtx, emit_faction_op_cast_hooks
from rules.opsbrain.fieldops import (
    BREACH_R, _basedef_ops, _bk_cd, _bk_emp_op, _bk_live_go, _bk_live_phase, _bk_wave_arrival,
    _field_fight_ops, _field_foot_siege_ops, _zone_guns,
)
from rules.opsbrain.kinds import KNOWN_KINDS
from rules.opsbrain.slots import _slot_arbiter

RULE_LOG_GROUP = 'opsbrain'  # stable dact source; independent of this module's physical filename


ENGAGE = 4
SAB_R = 130  # Defense Sabotage: cast once an order army is this close to the target (turret range 80 + ~8 s)
OPH_T = 60   # s: `ophold` snapshot period per faction
OPS_ABILITY = {
    'MScavengerTeam': 'ScavengerTeam', 'MDecoyThumper': 'WormCalling', 'MGearSabotage': 'GearSabotage',
    'MCeaseFire': 'CeaseFire', 'MCombatDrugs': 'CombatDrugs', 'MSleeperAgents': 'SleeperAgent',
    'MCommunicationJamming': 'CommunicationJamming', 'MPoisonReserves': 'PoisonReserves',
    'MSmugglingOperation': 'ExtractionNetwork', 'MSandCloak': 'SandCloak', 'MAwakePeople': 'CrowdManipulation',
    'MDefenseSabotage': 'DefenseSabotage', 'MAdministrativeBurden': 'AdministrativeBurden', 'MToxicVapors': 'ToxicVapors',
    'MOrbitalStrike': 'OrbitalStrike', 'MInterdictionZone': 'InterdictionZone', 'MEMPBomb': 'EMPBomb',
    'MAmbientConnection': 'AmbientConnection', 'MEmpiricalData': 'EmpiricalData', 'MHiddenBackdoor': 'HiddenBackdoor',
}
OPS_DUR = 90  # s: an operation's effect (3 days)
OPS_DEF_B_LO = 0.45  # own-village Harkonnen defense floor (OPS_BOLD_K 1.5x lifts 0.45 > RETREAT 0.65)
OPS_FC_T = RALLY_R // CONTEST_SPD  # s: the forecast window for 'can we hold it' (the walk of RALLY_R)


class Ops:
    """Bytecode helpers for one built function (fb / b) acting for faction register `fac`."""

    def __init__(self, cx, fb, b, helpers, fac, t):
        self.cx, self.fb, self.b, self.helpers, self.fac, self.t = cx, fb, b, helpers, fac, t
        cua = cx.fn('logic.faction.AbilityManager.canUseAbilityOn')
        uao = cx.fn('logic.faction.AbilityManager.useAbilityOn')
        self.cua, self.uao = cua, uao
        self.cua_a = [a.value for a in cx.code.types[cua.type.value].definition.args]
        self.uao_a = [a.value for a in cx.code.types[uao.type.value].definition.args]
        dt_t = cx.t('DisplayTarget')
        self.dt_t = dt_t
        self.dt_names = [c.name.resolve(cx.code) for c in cx.code.types[dt_t].definition.constructs]
        rt = cx.code.types[uao.type.value].definition.ret.value
        self.rt = rt
        self.rnames = [c.name.resolve(cx.code) for c in cx.code.types[rt].definition.constructs]
        has = cx.fn('ent.Object.hasAttribute')
        self.has = has
        self.hat = [a.value for a in cx.code.types[has.type.value].definition.args]

    def held(self, lst, mid, miss):
        """Mission register: an unused complete mission `mid` in lst; jump to `miss` when none."""
        fb, b, cx = self.fb, self.b, self.cx
        u = _uid('hl')
        m = fb.reg(cx.t('logic.faction.Mission'))
        i = fb.reg(cx.t('i32'))
        fb.op('JNull', reg=lst, offset=miss)
        fb.op('Mov', dst=i, src=b.const('i32', 0))
        b.loop_head(u)
        fb.op('JSGte', a=i, b=b.field(lst, 'length'), offset=miss)
        fb.op('Mov', dst=m, src=b.cast(b.call('hl.types.ArrayObj.getDyn', lst, i), 'logic.faction.Mission'))
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=m, offset=u)
        mi = b.field(m, 'id')
        fb.op('JNull', reg=mi, offset=u)
        fb.op('JNotEq', a=b.call('String.__compare', mi, fb.dyn(fb.string(mid))), b=b.const('i32', 0), offset=u)
        fb.op('JTrue', cond=b.field(m, 'hasBeenUsed'), offset=u)
        return m

    def attr(self, z, atb, yes):
        """Jump to `yes` when zone z (ent.Zone) has attribute atb (any source)."""
        fb, b, cx = self.fb, self.b, self.cx
        zo, n2, n3 = fb.reg(self.hat[0]), fb.reg(self.hat[2]), fb.reg(self.hat[3])
        fb.op('Mov', dst=zo, src=z)
        fb.op('Null', dst=n2)
        fb.op('Null', dst=n3)
        hr = fb.reg(cx.t('bool'))
        fb.op('Call4', dst=hr, fun=self.has.findex.value, arg0=zo, arg1=b.const('i32', atb), arg2=n2, arg3=n3)
        fb.op('JTrue', cond=hr, offset=yes)

    def ztrait(self, z, tid, yes):
        """Jump to `yes` when zone z carries trait `tid` (TraitsManager.has(id, null...))."""
        fb, b, cx = self.fb, self.b, self.cx
        tm = b.call('ent.Object.get_traits', z)
        no = _uid('ztn')
        fb.op('JNull', reg=tm, offset=no)
        hf = cx.fn('logic.TraitsManager.has')
        ha = [a.value for a in cx.code.types[hf.type.value].definition.args]
        regs = [tm, fb.string(tid)]
        for k in range(2, len(ha)):
            r = fb.reg(ha[k])
            fb.op('Null', dst=r)
            regs.append(r)
        hr = fb.reg(cx.t('bool'))
        fb.op('CallN', dst=hr, fun=hf.findex.value, args=regs)
        fb.op('JTrue', cond=hr, offset=yes)
        fb.label(no)

    def active(self, mid, yes):
        """Jump to `yes` when mission `mid`'s ability is already active for `DisplayTarget.Spying(fac)`.
        Matches `AbilityManager.checkDisplayable` (`getActiveAbility(id, src, null) != null` -> `AbilityAlreadyActive`),
        preventing `opfail` (`r=290`) when casting on a different zone while a faction-scoped instance is still live."""
        fb, b, cx = self.fb, self.b, self.cx
        abm = b.call('ent.Faction.get_abilities', self.fac)
        no = _uid('actn')
        fb.op('JNull', reg=abm, offset=no)
        pdt = fb.reg(self.dt_t)
        fb.op('MakeEnum', dst=pdt, construct=self.dt_names.index('Spying'), args=[self.fac])
        gaa = cx.fn('logic.faction.AbilityManager.getActiveAbility')
        gaa_a = [a.value for a in cx.code.types[gaa.type.value].definition.args]
        n3 = fb.reg(gaa_a[3])
        fb.op('Null', dst=n3)
        aa = fb.reg(cx.code.types[gaa.type.value].definition.ret.value)
        fb.op('Call4', dst=aa, fun=gaa.findex.value, arg0=abm, arg1=fb.string(OPS_ABILITY[mid]), arg2=pdt, arg3=n3)
        fb.op('JNotNull', reg=aa, offset=yes)
        fb.label(no)

    def cast(self, mid, m, why, fail, zone=None, struct=None, extra=()):
        """Cast held mission m (`mid`) for the faction: args {src: Spying(fac), zone | struct}; canUseAbilityOn,
        then useAbilityOn; falls through on Success (logs opcast, records map `opz` zone -> expiry), else logs
        opfail (throttled per faction + op) and jumps to `fail`."""
        fb, b, cx = self.fb, self.b, self.cx
        abid = fb.string(OPS_ABILITY[mid])
        u = _uid('oc')
        abm = b.call('ent.Faction.get_abilities', self.fac)
        fb.op('JNull', reg=abm, offset=fail)
        if zone is not None:
            # the casting faction's own discovery of the zone (Zone.isDiscovered, the engine's ZoneNotDiscovered
            # predicate), never an ally's presence: skip the cast (no opfail row) until its fog lifts, no retry ban
            fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', zone, fb.dyn(self.fac)), offset=fail)
        pdt =fb.reg(self.dt_t)
        fb.op('MakeEnum', dst=pdt, construct=self.dt_names.index('Spying'), args=[self.fac])
        pdo = fb.reg(cx.t('dynobj'))
        fb.op('New', dst=pdo)
        fb.op('DynSet', obj=pdo, field=cx.s('src'), src=fb.dyn(pdt))
        if zone is not None:
            fb.op('DynSet', obj=pdo, field=cx.s('zone'), src=fb.dyn(zone))
        if struct is not None:
            fb.op('DynSet', obj=pdo, field=cx.s('struct'), src=fb.dyn(struct))
        ca, ua = fb.reg(self.cua_a[2]), fb.reg(self.uao_a[2])
        fb.op('ToVirtual', dst=ca, src=pdo)
        fb.op('ToVirtual', dst=ua, src=pdo)
        c3, c4, u3, u4 = fb.reg(self.cua_a[3]), fb.reg(self.cua_a[4]), fb.reg(self.uao_a[3]), fb.reg(self.uao_a[4])
        for r in (c3, c4, u3, u4):
            fb.op('Null', dst=r)
        # checkUseAbilityOn (canUseAbilityOn = its result == Success): its index goes into `opfail` (r; names:
        # REVERSING EReason). A string switch over every reason at each cast site made the game quit at match start
        chk = cx.fn('logic.faction.AbilityManager.checkUseAbilityOn')
        rt2 = cx.code.types[chk.type.value].definition.ret.value
        rnames2 = [c_.name.resolve(cx.code) for c_ in cx.code.types[rt2].definition.constructs]
        cres0 = fb.reg(rt2)
        fb.op('CallN', dst=cres0, fun=chk.findex.value, args=[abm, abid, ca, c3, c4])
        why_ = fb.reg(cx.t('i32'))
        fb.op('EnumIndex', dst=why_, value=cres0)
        fb.op('JNotEq', a=why_, b=b.const('i32', rnames2.index('Success')), offset=u + 'f')
        cres = fb.reg(self.rt)
        cix = fb.reg(cx.t('i32'))
        fb.op('CallN', dst=cres, fun=self.uao.findex.value, args=[abm, abid, ua, u3, u4])
        fb.op('Mov', dst=why_, src=b.const('i32', -1))  # passed the check, refused on use
        fb.op('EnumIndex', dst=cix, value=cres)
        fb.op('JNotEq', a=cix, b=b.const('i32', self.rnames.index('Success')), offset=u + 'f')
        fields = [('f', fb.get(self.fac, 'kind')), ('op', mid), ('why', why)]
        if struct is not None:
            se = fb.reg(cx.t('ent.Entity'))
            fb.op('Mov', dst=se, src=struct)
            fields.append(('s', se))
        if zone is not None:
            zv = b.call('ent.Zone.getVillage', zone)
            zs = fb.reg(cx.t('ent.Entity'))
            fb.op('Null', dst=zs)
            fb.op('JNull', reg=zv, offset=u + 'nz')
            fb.op('Mov', dst=zs, src=zv)
            fb.label(u + 'nz')
            fields.append(('zs', zs))
            fields.append(('zid', fb.dyn(b.field(zone, 'id'))))
        fields.extend(extra)
        _log_ev(fb, b, cx, self.helpers, 'opcast', fields)
        if zone is not None and mid in BOLD_OPS:  # hold the fight while it runs (rules/heal.py)
            exp = fb.reg(cx.t('f64'))
            fb.op('Add', dst=exp, a=self.t, b=b.const('f64', OPS_DUR))
            b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'opbold', self.fac), fb.dyn(zone), fb.dyn(exp))
        fb.op('JAlways', offset=u + 'ok')
        fb.label(u + 'f')
        # throttled per held mission object (one per faction and op)
        _throttle(fb, b, cx, 'opfail', m, 30, fail)
        ff = [('f', fb.get(self.fac, 'kind')), ('op', mid), ('why', why), ('r', fb.dyn(why_))]
        if struct is not None:
            se2 = fb.reg(cx.t('ent.Entity'))
            fb.op('Mov', dst=se2, src=struct)
            ff.append(('s', se2))
        if zone is not None:
            ff.append(('zid', fb.dyn(b.field(zone, 'id'))))
        _log_ev(fb, b, cx, self.helpers, 'opfail', ff + list(extra))
        fb.op('JAlways', offset=fail)
        fb.label(u + 'ok')


def _bk_kit_sabotage(fb, b, cx, o_, lst, fac, t, state):
    """Kit ops: Defense Sabotage (MGearSabotage, -30% gun power, 90 s) on leader's base zone once the strike is committed
    and the wave is genuinely locked in on the base (`_bk_wave_arrival`, `rad=BREACH_R`). One cast per base per OPS_DUR (`bcgs`)."""
    g = fb.try_()
    kl = _bk_target(fb, b, cx, fac, 'kg_end')
    kbe = bks.camp_base(fb, b, cx, fac, kl, 'kg_end')
    mgs = o_.held(lst, 'MGearSabotage', 'kg_end')
    ct = fb.reg(cx.t('f64'))
    _bk_live_go(fb, b, cx, kbe, t, ct, 'kg_end')
    bcgs = _global_map(fb, b, cx, bks.GEAR_SAB_CAST)
    _bk_cd(fb, b, bcgs, kbe, t, ct, 'kg_end', 'kg_go')
    kz = b.call('ent.Entity.get_zone', kbe)
    fb.op('JNull', reg=kz, offset='kg_end')
    o_.attr(kz, ATTR_OPBLOCK, 'kg_end')
    o_.attr(kz, ATTR_NOFIGHT, 'kg_end')
    o_.ztrait(kz, 'TGearSabotage', 'kg_end')
    kax, kd = _bk_wave_arrival(fb, b, cx, state, kl, kbe, 'kg_a', 'kg_end', 'kg_end', rad=BREACH_R)
    o_.cast('MGearSabotage', mgs, 'basekill', 'kg_end', zone=kz, extra=[('a', kax), ('d', kd)])
    b.call('haxe.ds.ObjectMap.set', bcgs, fb.dyn(kbe), fb.dyn(t))
    fb.label('kg_end')
    fb.end_try(g)


def build_ops(cx, helpers, pw, threat, cover, militia, land):
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(state, 'time'))
    _tick(fb, b, cx, t, OPS_CHECK, 'end')
    o_ = Ops(cx, fb, b, helpers, fac, t)
    mm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=mm, offset='end')
    gcm = cx.fn('logic.faction.MissionManager.getCompleteMissions')
    fnull = fb.reg(cx.code.types[gcm.type.value].definition.args[1].value)
    fb.op('Null', dst=fnull)
    # getMissions returns one shared static array (MissionManager.missionsTmp): copy before any other mission call
    lst0 = b.call('logic.faction.MissionManager.getCompleteMissions', mm, fnull)
    fb.op('JNull', reg=lst0, offset='end')
    lst = b.call('hl.types.ArrayObj.copy', lst0)

    # every request for a free operation slot (assassination response, campaign Supply Drop, release): rules/opsbrain/slots.py
    _slot_arbiter(fb, b, cx, helpers, fac, mm, lst)

    # `ophold` every OPH_T per faction: held / started ops, Intel, agents
    gh = fb.try_()
    _throttle(fb, b, cx, 'ophold', fac, OPH_T, 'oh_end')
    spm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=spm, offset='oh_end')
    gsm = cx.fn('logic.faction.MissionManager.getStartedMissions')
    snull = fb.reg(cx.code.types[gsm.type.value].definition.args[1].value)
    fb.op('Null', dst=snull)
    stl0 = b.call('logic.faction.MissionManager.getStartedMissions', mm, snull)
    stl = b.call('hl.types.ArrayObj.copy', stl0)
    outs = []
    for nm, arr in (('held', lst), ('started', stl)):
        out = _new_array(fb, b, cx)
        u = _uid('oh')
        hi = fb.reg(cx.t('i32'))
        fb.op('JNull', reg=arr, offset=u + 'd')
        fb.op('Mov', dst=hi, src=b.const('i32', 0))
        b.loop_head(u)
        fb.op('JSGte', a=hi, b=b.field(arr, 'length'), offset=u + 'd')
        hm = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, hi), 'logic.faction.Mission')
        fb.op('Incr', dst=hi)
        fb.op('JNull', reg=hm, offset=u)
        if nm == 'held':
            fb.op('JTrue', cond=b.field(hm, 'hasBeenUsed'), offset=u)
        b.call('hl.types.ArrayObj.push', out, fb.dyn(b.field(hm, 'id')))
        fb.op('JAlways', offset=u)
        fb.label(u + 'd')
        outs.append((nm, out))
    # infiltration per category: level / slots / agents there (`inf`: [{c, l, s, a}])
    infs = _new_array(fb, b, cx)
    gaf = cx.fn('$HSpying.getAssignmentFromInfiltration')
    gaf_a = [a_.value for a_ in cx.code.types[gaf.type.value].definition.args]
    gcl = cx.fn('logic.faction.SpyManager.getCurrentLevel')
    gcl_a = [a_.value for a_ in cx.code.types[gcl.type.value].definition.args]
    tnul, rnul = fb.reg(gaf_a[1]), fb.reg(gcl_a[2])
    fb.op('Null', dst=tnul)
    fb.op('Null', dst=rnul)
    for cat in ('IField', 'ISpaceGuild', 'IChoam', 'ILandsraad', 'ICounterIntel'):
        asg = fb.reg(cx.code.types[gaf.type.value].definition.ret.value)
        fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string(cat), arg1=tnul)
        lv = fb.reg(cx.t('i32'))
        fb.op('Call3', dst=lv, fun=gcl.findex.value, arg0=spm, arg1=asg, arg2=rnul)
        e_ = fb.reg(cx.t('dynobj'))
        fb.op('New', dst=e_)
        b.put(e_, 'c', fb.string(cat))
        b.put(e_, 'l', lv)
        b.put(e_, 's', b.call('logic.faction.SpyManager.getNbSlots', spm, asg))
        b.put(e_, 'a', b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, asg))
        b.call('hl.types.ArrayObj.push', infs, fb.dyn(e_))
    outs.append(('inf', infs))
    _log_ev(fb, b, cx, helpers, 'ophold', [('f', fb.get(fac, 'kind')),
                                           ('intel', b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL))),
                                           ('ag', b.call('logic.faction.SpyManager.getCurrentAgentsNb', spm)),
                                           ('agmax', b.call('logic.faction.SpyManager.getMaxAgentsNb', spm)),
                                           ('slots', b.call('logic.faction.MissionManager.getOperationNbSlots', mm))]
            + outs)
    fb.label('oh_end')
    fb.end_try(gh)

    # ---- open-effect maintenance (e.g. Smugglers extraction circle): rules/factions/hooks.py
    op_ctx = OpCastCtx(fb=fb, b=b, cx=cx, helpers=helpers, ops=o_, ctrl=ctrl, fac=fac, t=t,
                       state=state, lst=lst, pw=pw, threat=threat, cover=cover, militia=militia,
                       land=land, fc_t=OPS_FC_T)
    emit_faction_op_cast_hooks('tick_open', op_ctx)

    fb.op('JSLte', a=b.field(lst, 'length'), b=b.const('i32', 0), offset='end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    gs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    world = b.field(b.field(gs, 'inst'), 'world')
    fb.op('JNull', reg=world, offset='end')
    zero, local = b.const('f64', 0), b.const('f64', LOCAL)
    casted = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=casted, value=False)
    home_siege = b.var_bool(False)
    hs_d = _uid('hs')
    bks.own_base_siege(fb, b, cx, fac, hs_d + 'y')
    fb.op('JAlways', offset=hs_d)
    fb.label(hs_d + 'y')
    fb.op('Bool', dst=home_siege, value=True)
    fb.label(hs_d)
    kind = b.cast(fb.get(fac, 'kind'), 'String')

    # a kind none of KNOWN_KINDS names (modded) passes every is_kind: the kind-specific blocks below are gated by the op
    # being held, so it plays the generic version of each (rules/opsbrain/kinds.py)
    unk, ukd = fb.reg(cx.t('bool')), _uid('uk')
    fb.op('Bool', dst=unk, value=False)
    fb.op('JNull', reg=kind, offset=ukd)
    for kk in KNOWN_KINDS:
        fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(kk))), b=b.const('i32', 0), offset=ukd)
    fb.op('Bool', dst=unk, value=True)
    fb.label(ukd)

    def is_kind(name, no):
        ok = _uid('ik')
        fb.op('JNull', reg=kind, offset=no)
        fb.op('JTrue', cond=unk, offset=ok)
        fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(name))), b=b.const('i32', 0), offset=no)
        fb.label(ok)

    k = fb.reg(cx.t('i32'))
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    s = fb.reg(cx.t('ent.Structure'))
    se = fb.reg(cx.t('ent.Entity'))
    z = fb.reg(cx.t('ent.Zone'))
    ph, idx = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    mpow, hpow, q, d = (fb.reg(cx.t('f64')) for _ in range(4))
    nul_a = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=nul_a)
    nul_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=nul_e)
    nul_arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=nul_arr)
    fno, ftrue = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fno, value=False)
    fb.op('Bool', dst=ftrue, value=True)

    def order_loop(name, done, min_ph, max_ph):
        """Loop over our Military orders on structures in phase [min_ph, max_ph]: sets o, s, se, z, ph."""
        fb.op('Mov', dst=k, src=b.field(orders, 'length'))
        b.loop_head(name)
        fb.op('JSLte', a=k, b=b.const('i32', 0), offset=done)
        fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
        fb.op('Mov', dst=o, src=b.cast(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder'))
        fb.op('JNull', reg=o, offset=name)
        fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
        fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset=name)
        fb.op('Mov', dst=ph, src=b.field(o, 'phase'))
        fb.op('JSLt', a=ph, b=b.const('i32', min_ph), offset=name)
        fb.op('JSGt', a=ph, b=b.const('i32', max_ph), offset=name)
        # a Military order's target is a structure or an AIEntityGroup (an army group): structures only
        fb.op('Mov', dst=s, src=b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', name))
        fb.op('Mov', dst=se, src=s)
        fb.op('Mov', dst=z, src=b.call('ent.Entity.get_zone', se))
        fb.op('JNull', reg=z, offset=name)

    def order_power(dst, r):
        """dst = power of order o's armies within r of se."""
        un = b.field(o, 'units')
        fb.op('Mov', dst=dst, src=zero)
        u = _uid('op')
        fb.op('JNull', reg=un, offset=u + 'd')
        j = fb.reg(cx.t('i32'))
        pv = fb.reg(cx.t('f64'))
        x = _army_loop(fb, b, un, b.field(un, 'length'), j, u, u + 'd')
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, se), b=b.const('f64', r), offset=u)
        fb.op('Call1', dst=pv, fun=pw, arg0=x)
        fb.op('Add', dst=dst, a=dst, b=pv)
        fb.op('JAlways', offset=u)
        fb.label(u + 'd')

    def their_side(dst):
        """Include all guns covering the fight. A village battery fires until occupation."""
        part = fb.reg(cx.t('f64'))
        fb.op('Call3', dst=dst, fun=threat, arg0=fac, arg1=se, arg2=local)
        fb.op('Call1', dst=part, fun=militia, arg0=s)
        fb.op('Add', dst=dst, a=dst, b=part)
        fb.op('CallN', dst=part, fun=cover, args=[fac, se, nul_e, fno, nul_arr])
        fb.op('Add', dst=dst, a=dst, b=part)

    op_ctx.orders = orders
    op_ctx.world = world
    op_ctx.local = local
    op_ctx.casted = casted
    op_ctx.is_kind = is_kind
    op_ctx.k = k
    op_ctx.o = o
    op_ctx.s = s
    op_ctx.se = se
    op_ctx.z = z
    op_ctx.mpow = mpow
    op_ctx.hpow = hpow
    op_ctx.nul_arr = nul_arr
    op_ctx.order_loop = order_loop
    op_ctx.order_power = order_power
    op_ctx.their_side = their_side

    # ---- 0a top-priority own-Main-Base & territory defense (Atreides CeaseFire, shared _basedef_ops, Harkonnen)
    emit_faction_op_cast_hooks('defend_territory', op_ctx, stop_on_cast='end')
    _basedef_ops(fb, b, cx, o_, lst, fac, state, ATTR_OPBLOCK, casted)
    fb.op('JTrue', cond=casted, offset='end')
    emit_faction_op_cast_hooks('base_defense', op_ctx, wrap_try=True, stop_on_cast='end')

    # ---- 0 base kill (common.BK_OPS): Administrative Burden once leader's army was wiped (fpow <= BK_AB_WIPE x peak
    # within BK_AB_PEAK_T, maps `bkpk`/`bkpkt`); Defense Breaches during live committed strike (`bcp==2`, `STRIKE[blbe]`)
    # once the wave is in multi-unit base contact (`_bk_wave_arrival`, `rad=BREACH_R`). Cooldown OPS_DUR (`bcab`/`bcds`).
    g0 = fb.try_()
    bkl = _bk_target(fb, b, cx, fac, 'bk_end')
    blbe = bks.camp_base(fb, b, cx, fac, bkl, 'bk_end')  # the base this faction's campaign is bound to
    blb = b.cast(blbe, 'ent.Structure')  # a main base is a Structure
    bct = fb.reg(cx.t('f64'))
    # the leader's army peak (every holder's tick updates it)
    bcur, bpk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Call2', dst=bcur, fun=helpers['fpow'], arg0=bkl, arg1=fac)
    bkpk, bkpkt = _global_map(fb, b, cx, 'bkpk'), _global_map(fb, b, cx, 'bkpkt')
    bpv = b.call('haxe.ds.ObjectMap.get', bkpk, fb.dyn(bkl))
    fb.op('JNull', reg=bpv, offset='bk_pk_set')
    fb.op('SafeCast', dst=bpk, src=bpv)
    fb.op('JSGt', a=bcur, b=bpk, offset='bk_pk_set')
    bptv = b.call('haxe.ds.ObjectMap.get', bkpkt, fb.dyn(bkl))
    fb.op('JNull', reg=bptv, offset='bk_pk_set')
    fb.op('SafeCast', dst=bct, src=bptv)
    fb.op('Sub', dst=bct, a=t, b=bct)
    fb.op('JSLte', a=bct, b=b.const('f64', BK_AB_PEAK_T), offset='bk_pk_ok')
    fb.label('bk_pk_set')
    fb.op('Mov', dst=bpk, src=bcur)
    b.call('haxe.ds.ObjectMap.set', bkpk, fb.dyn(bkl), fb.dyn(bcur))
    b.call('haxe.ds.ObjectMap.set', bkpkt, fb.dyn(bkl), fb.dyn(t))
    fb.label('bk_pk_ok')
    bcab = _global_map(fb, b, cx, bks.BURDEN_CAST)
    mab = o_.held(lst, 'MAdministrativeBurden', 'bk_ph')
    fb.op('JSLt', a=bpk, b=b.const('f64', BK_AB_MIN), offset='bk_ph')
    bwq = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=bwq, a=bpk, b=_ratio(fb, b, BK_AB_WIPE))
    fb.op('JSGt', a=bcur, b=bwq, offset='bk_ph')
    _bk_cd(fb, b, bcab, blbe, t, bct, 'bk_ph', 'bk_ab')
    o_.cast('MAdministrativeBurden', mab, 'wiped', 'bk_ph', struct=blb, extra=[('H', bcur), ('pk', bpk)])
    b.call('haxe.ds.ObjectMap.set', bcab, fb.dyn(blbe), fb.dyn(t))
    fb.op('JAlways', offset='bk_end')  # one cast per tick
    fb.label('bk_ph')
    # `bkopx` (f, why) logs the gate that stopped a holder once per 60 s.
    bcds = _global_map(fb, b, cx, bks.BREACH_CAST)
    mds = o_.held(lst, 'MDefenseSabotage', 'bk_end')
    bkowhy = fb.reg(cx.t('String'))
    fb.op('Mov', dst=bkowhy, src=fb.string('phase'))
    bphv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(blbe))
    fb.op('JNull', reg=bphv, offset='bk_ox')
    bph = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=bph, src=bphv)
    fb.op('JNotEq', a=bph, b=b.const('i32', 2), offset='bk_ox')
    fb.op('Mov', dst=bkowhy, src=fb.string('stale'))
    # live campaign only (`bcseen` within BK_LIVE_T; phase map keeps a stale go if all members drop out of level 2)
    bsnv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SEEN), fb.dyn(blbe))
    fb.op('JNull', reg=bsnv, offset='bk_ox')
    fb.op('SafeCast', dst=bct, src=bsnv)
    fb.op('Sub', dst=bct, a=t, b=bct)
    fb.op('JSLt', a=bct, b=b.const('f64', 0), offset='bk_ox')
    fb.op('JSGt', a=bct, b=b.const('f64', BK_LIVE_T), offset='bk_ox')
    fb.op('Mov', dst=bkowhy, src=fb.string('recent'))
    _bk_cd(fb, b, bcds, blbe, t, bct, 'bk_ox', 'bk_ds2')
    fb.op('Mov', dst=bkowhy, src=fb.string('trait'))
    # never stack while the base still carries the effect, whoever cast it
    o_.ztrait(blb, 'TDefenseSabotage_MainBase', 'bk_ox')
    fb.op('Mov', dst=bkowhy, src=fb.string('blocked'))
    bz = b.call('ent.Entity.get_zone', blbe)
    fb.op('JNull', reg=bz, offset='bk_ox')
    o_.attr(bz, ATTR_NOFIGHT, 'bk_ox')
    o_.attr(bz, ATTR_OPBLOCK, 'bk_ox')
    fb.op('Mov', dst=bkowhy, src=fb.string('noarmy'))
    bax, bdd = _bk_wave_arrival(fb, b, cx, state, bkl, blbe, 'bk_a', 'bk_ox', 'bk_end', rad=BREACH_R, require_base_hit=True)
    o_.cast('MDefenseSabotage', mds, 'basekill', 'bk_end', struct=blb, extra=[('a', bax), ('d', bdd)])
    b.call('haxe.ds.ObjectMap.set', bcds, fb.dyn(blbe), fb.dyn(t))
    fb.op('JAlways', offset='bk_end')
    fb.label('bk_ox')
    _throttle(fb, b, cx, 'bkopx', fac, 60, 'bk_end')
    _log_ev(fb, b, cx, helpers, 'bkopx', [('f', fb.get(fac, 'kind')), ('why', bkowhy)])
    fb.label('bk_end')
    fb.end_try(g0)
    _bk_kit_sabotage(fb, b, cx, o_, lst, fac, t, state)
    _bk_emp_op(fb, b, cx, o_, lst, fac, t, state, ATTR_OPBLOCK)
    emit_faction_op_cast_hooks('base_kill', op_ctx)

    # ---- 1 faction siege extraction (e.g. Smugglers Extraction Network)
    emit_faction_op_cast_hooks('siege_extract', op_ctx, wrap_try=True, stop_on_cast='end')

    # ---- 3 thumper: our army on sand targeted by a worm -> worm called next door
    g = fb.try_()
    mt = o_.held(lst, 'MDecoyThumper', 't_end')
    arr2, alen2 = _my_armies(fb, b, fac, 't_end')
    j2 = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, arr2, alen2, j2, 't_a', 't_end')
    fb.op('JFalse', cond=b.call('ent.Unit.isWormTarget', a), offset='t_a')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='t_a')  # harvesters: worm-flee / recall
    fb.op('JFalse', cond=b.call('ent.Entity.isOnSand', a), offset='t_a')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=a)
    az = b.call('ent.Entity.get_zone', ae)
    fb.op('JNull', reg=az, offset='t_a')
    fb.op('JEq', a=b.field(az, 'owner'), b=fac, offset='t_a')  # on our own land: no thumper for an alert (user)
    nb = b.field(az, 'neighbors')
    fb.op('JNull', reg=nb, offset='t_a')
    best = fb.reg(cx.t('ent.Zone'))
    bsc, sc = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Null', dst=best)
    fb.op('Mov', dst=bsc, src=b.const('i32', -1))
    kk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kk, src=b.const('i32', 0))
    b.loop_head('t_n')
    fb.op('JSGte', a=kk, b=b.field(nb, 'length'), offset='t_nd')
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', nb, kk), 'ent.Zone')
    fb.op('Incr', dst=kk)
    fb.op('JNull', reg=nz, offset='t_n')
    fb.op('JSLte', a=b.call('ent.Zone.getCurrentWormActivity', nz), b=zero, offset='t_n')
    fb.op('JEq', a=b.field(nz, 'owner'), b=fac, offset='t_n')  # never a worm into our own region (user)
    o_.attr(nz, ATTR_OPBLOCK, 't_n')
    # none of our armies in it
    j3 = fb.reg(cx.t('i32'))
    y = _army_loop(fb, b, arr2, alen2, j3, 't_m', 't_md')
    ye = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ye, src=y)
    fb.op('JEq', a=b.call('ent.Entity.get_zone', ye), b=nz, offset='t_n')
    fb.op('JAlways', offset='t_m')
    fb.label('t_md')
    # only onto a player's army (user: never against militia / rebels: Harkonnen called a worm for an H_Elite on a
    # Discovery walk): a visible army of a faction at war with us stands in it
    tsa = b.field(state, 'armies')
    fb.op('JNull', reg=tsa, offset='t_n')
    jt = fb.reg(cx.t('i32'))
    w5 = _army_loop(fb, b, tsa, b.field(tsa, 'length'), jt, 't_w', 't_n')
    wo5 = b.call('ent.Entity.get_owner', w5)
    fb.op('JNull', reg=wo5, offset='t_w')
    fb.op('JEq', a=wo5, b=fac, offset='t_w')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, wo5), offset='t_w')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', w5, fac), offset='t_w')
    w5e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=w5e, src=w5)
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', w5e), b=nz, offset='t_w')
    fb.op('Mov', dst=sc, src=b.const('i32', 0))
    no_ = b.field(nz, 'owner')
    fb.op('JNull', reg=no_, offset='t_sc')
    fb.op('JEq', a=no_, b=fac, offset='t_sc')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, no_), offset='t_sc')
    fb.op('Mov', dst=sc, src=b.const('i32', 1))
    fb.label('t_sc')
    fb.op('JSLte', a=sc, b=bsc, offset='t_n')
    fb.op('Mov', dst=bsc, src=sc)
    fb.op('Mov', dst=best, src=nz)
    fb.op('JAlways', offset='t_n')
    fb.label('t_nd')
    fb.op('JNull', reg=best, offset='t_a')
    o_.cast('MDecoyThumper', mt, 'worm', 't_a', zone=best, extra=[('a', ae)])
    fb.op('Bool', dst=casted, value=True)
    fb.label('t_end')
    fb.end_try(g)
    fb.op('JTrue', cond=casted, offset='end')

    # ---- 3b deny thumper (user): a big visible hostile group on sand still far from the village of ours its path
    # ends at (>= OPS_THUMP_DEPTH to go), which we can't hold there (our armies within RALLY_R + our cover < theirs
    # x OPS_THUMP_HOPE): the worm is called into its zone (ours too); none of our armies in it
    g = fb.try_()
    mt2 = o_.held(lst, 'MDecoyThumper', 'd_end')
    sarr = b.field(state, 'armies')
    fb.op('JNull', reg=sarr, offset='d_end')
    ours = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ours, offset='d_end')
    marr, mlen = _my_armies(fb, b, fac, 'd_end')
    jd = fb.reg(cx.t('i32'))
    dx_, dy_, dd_, bd_, gp_, pv2 = (fb.reg(cx.t('f64')) for _ in range(6))
    tv = fb.reg(cx.t('ent.Structure'))
    x5 = _army_loop(fb, b, sarr, b.field(sarr, 'length'), jd, 'd_x', 'd_end')
    xo5 = b.call('ent.Entity.get_owner', x5)
    fb.op('JNull', reg=xo5, offset='d_x')
    fb.op('JEq', a=xo5, b=fac, offset='d_x')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, xo5), offset='d_x')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', x5, fac), offset='d_x')
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', x5), offset='d_x')
    fb.op('JFalse', cond=b.call('ent.Entity.isOnSand', x5), offset='d_x')
    x5e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=x5e, src=x5)
    xz5 = b.call('ent.Entity.get_zone', x5e)
    fb.op('JNull', reg=xz5, offset='d_x')
    fb.op('JSLte', a=b.call('ent.Zone.getCurrentWormActivity', xz5), b=zero, offset='d_x')
    fb.op('JEq', a=b.field(xz5, 'owner'), b=xo5, offset='d_x')  # on its own land it is home before any worm
    o_.attr(xz5, ATTR_OPBLOCK, 'd_x')
    pe5 = b.call('ent.MobileEntity.getCurrentPathEnd', x5)
    fb.op('JNull', reg=pe5, offset='d_x')
    ex5, ey5 = b.field(pe5, 'x'), b.field(pe5, 'y')
    # still far to go
    fb.op('Sub', dst=dx_, a=ex5, b=b.field(x5, 'posx'))
    fb.op('Sub', dst=dy_, a=ey5, b=b.field(x5, 'posy'))
    fb.op('Mul', dst=dx_, a=dx_, b=dx_)
    fb.op('Mul', dst=dy_, a=dy_, b=dy_)
    fb.op('Add', dst=dd_, a=dx_, b=dy_)
    fb.op('JSLt', a=dd_, b=b.const('f64', OPS_THUMP_DEPTH * OPS_THUMP_DEPTH), offset='d_x')
    # headed for one of our structures: the one nearest its path end, within OPS_THUMP_NEAR
    fb.op('Null', dst=tv)
    fb.op('Mov', dst=bd_, src=b.const('f64', OPS_THUMP_NEAR * OPS_THUMP_NEAR))
    ks = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ks, src=b.const('i32', 0))
    b.loop_head('d_s')
    fb.op('JSGte', a=ks, b=b.field(ours, 'length'), offset='d_sd')
    sv = b.cast(b.call('hl.types.ArrayObj.getDyn', ours, ks), 'ent.Structure')
    fb.op('Incr', dst=ks)
    fb.op('JNull', reg=sv, offset='d_s')
    fb.op('Sub', dst=dx_, a=ex5, b=b.field(sv, 'posx'))
    fb.op('Sub', dst=dy_, a=ey5, b=b.field(sv, 'posy'))
    fb.op('Mul', dst=dx_, a=dx_, b=dx_)
    fb.op('Mul', dst=dy_, a=dy_, b=dy_)
    fb.op('Add', dst=dd_, a=dx_, b=dy_)
    fb.op('JSGte', a=dd_, b=bd_, offset='d_s')
    fb.op('Mov', dst=bd_, src=dd_)
    fb.op('Mov', dst=tv, src=sv)
    fb.op('JAlways', offset='d_s')
    fb.label('d_sd')
    fb.op('JNull', reg=tv, offset='d_x')
    # their group in that zone (visible, at war)
    fb.op('Mov', dst=gp_, src=zero)
    jg = fb.reg(cx.t('i32'))
    y5 = _army_loop(fb, b, sarr, b.field(sarr, 'length'), jg, 'd_g', 'd_gd')
    yo5 = b.call('ent.Entity.get_owner', y5)
    fb.op('JNull', reg=yo5, offset='d_g')
    fb.op('JEq', a=yo5, b=fac, offset='d_g')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, yo5), offset='d_g')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', y5, fac), offset='d_g')
    y5e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=y5e, src=y5)
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', y5e), b=xz5, offset='d_g')
    fb.op('Call1', dst=pv2, fun=pw, arg0=y5)
    fb.op('Add', dst=gp_, a=gp_, b=pv2)
    fb.op('JAlways', offset='d_g')
    fb.label('d_gd')
    fb.op('JSLt', a=gp_, b=b.const('f64', OPS_THUMP_PW), offset='d_x')
    # none of our armies in that zone
    jm = fb.reg(cx.t('i32'))
    m5 = _army_loop(fb, b, marr, mlen, jm, 'd_m', 'd_md')
    m5e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=m5e, src=m5)
    fb.op('JEq', a=b.call('ent.Entity.get_zone', m5e), b=xz5, offset='d_x')
    fb.op('JAlways', offset='d_m')
    fb.label('d_md')
    # we can't hold the village: the battle forecast there < OPS_THUMP_HOPE (was aimod_own within RALLY_R + cover vs
    # their group)
    tve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=tve, src=tv)
    tfc = fb.reg(cx.t('f64'))
    tfa = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=tfa, value=False)
    fb.op('CallN', dst=tfc, fun=helpers['forecast'], args=[fac, tve, b.const('f64', OPS_FC_T), tfa, nul_arr])
    fb.op('JSGte', a=tfc, b=_ratio(fb, b, OPS_THUMP_HOPE), offset='d_x')
    o_.cast('MDecoyThumper', mt2, 'deny', 'd_x', zone=xz5, extra=[('s', tve), ('a', x5e), ('fc%', tfc), ('H', gp_)])
    fb.op('Bool', dst=casted, value=True)
    fb.label('d_end')
    fb.end_try(g)
    fb.op('JTrue', cond=casted, offset='end')

    # Shared live Phase-2 base-kill flag + base zone: reserves base-kill ops (MGearSabotage / MEMPBomb /
    # MInterdictionZone / Harkonnen MCombatDrugs) for the Main Base during a live Phase-2 go.
    bk_live = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=bk_live, value=False)
    bk_muster = b.var_bool(False)
    keep_gear = b.var_bool(False)
    bk_zone = fb.reg(cx.t('ent.Zone'))
    fb.op('Null', dst=bk_zone)
    gbkl = fb.try_()
    s_bkl = _bk_target(fb, b, cx, fac, 'bkl_nlv')
    s_kbe = bks.camp_base(fb, b, cx, fac, s_bkl, 'bkl_nlv')
    s_ct = fb.reg(cx.t('f64'))
    s_phase = _bk_live_phase(fb, b, cx, s_kbe, t, s_ct, 'bkl_nlv')
    fb.op('JEq', a=s_phase, b=b.const('i32', 2), offset='bkl_go')
    # Keep the second half of a prepared breach pair while this faction can reach the same base.
    fb.op('JNotEq', a=s_phase, b=b.const('i32', 1), offset='bkl_nlv')
    bks.plan_level_below(fb, b, cx, fac, 2, 'bkl_nlv')
    fb.op('Bool', dst=bk_muster, value=True)
    s_reach = bks.read_reach(fb, b, cx, fac, s_kbe, t, 'bkl_nlv', max_age=BK_LIVE_T)
    fb.op('JSLt', a=s_reach, b=b.const('f64', 1), offset='bkl_nlv')
    o_.held(lst, 'MDefenseSabotage', 'bkl_nlv')
    fb.op('Bool', dst=keep_gear, value=True)
    fb.op('JAlways', offset='bkl_nlv')
    fb.label('bkl_go')
    fb.op('Bool', dst=bk_live, value=True)
    fb.op('Mov', dst=bk_zone, src=b.call('ent.Entity.get_zone', s_kbe))
    fb.label('bkl_nlv')
    fb.end_try(gbkl)
    op_ctx.bk_live = bk_live
    op_ctx.bk_zone = bk_zone

    # ---- 4 fights
    g = fb.try_()
    wza = b.cast(b.field(b.field(b.field(state, 'warzones'), 'warzones'), 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=wza, offset='f_end')
    gfa = cx.fn('logic.state.Warzone.getFactionArmies')
    gfa_a = [a_.value for a_ in cx.code.types[gfa.type.value].definition.args]
    gea = cx.fn('logic.state.Warzone.getEnemyArmies')
    gea_a = [a_.value for a_ in cx.code.types[gea.type.value].definition.args]
    fq1, fq2, eq1, eq2 = fb.reg(gfa_a[2]), fb.reg(gfa_a[3]), fb.reg(gea_a[2]), fb.reg(gea_a[3])
    for r in (fq1, fq2, eq1, eq2):
        fb.op('Null', dst=r)
    bal, tot = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    bal_hi = fb.reg(cx.t('bool'))
    nours, nlose, n_en = (fb.reg(cx.t('i32')) for _ in range(3))
    wz = fb.reg(cx.t('logic.state.Warzone'))
    pv = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('f_w')
    fb.op('JSGte', a=k, b=b.field(wza, 'length'), offset='f_end')
    fb.op('Mov', dst=wz, src=b.cast(b.call('hl.types.ArrayObj.getDyn', wza, k), 'logic.state.Warzone'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=wz, offset='f_w')
    fb.op('JFalse', cond=b.call('logic.state.Warzone.isInvolved', wz, fac), offset='f_w')
    # our / their power and counts
    fb.op('Mov', dst=mpow, src=zero)
    fb.op('Mov', dst=hpow, src=zero)
    fb.op('Mov', dst=nours, src=b.const('i32', 0))
    fb.op('Mov', dst=nlose, src=b.const('i32', 0))
    fb.op('Mov', dst=n_en, src=b.const('i32', 0))
    oa = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('CallN', dst=oa, fun=gfa.findex.value, args=[wz, fac, fq1, fq2])
    fb.op('JNull', reg=oa, offset='f_od')
    j4 = fb.reg(cx.t('i32'))
    x4 = _army_loop(fb, b, oa, b.field(oa, 'length'), j4, 'f_o', 'f_od')
    fb.op('JNotNull', reg=b.field(x4, 'harvestComponent'), offset='f_o')
    fb.op('Call1', dst=pv, fun=pw, arg0=x4)
    fb.op('Add', dst=mpow, a=mpow, b=pv)
    fb.op('Incr', dst=nours)
    fb.op('JAlways', offset='f_o')
    fb.label('f_od')
    ea = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('CallN', dst=ea, fun=gea.findex.value, args=[wz, fac, eq1, eq2])
    fb.op('JNull', reg=ea, offset='f_ed')
    j5 = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=j5, src=b.const('i32', 0))
    b.loop_head('f_e')
    fb.op('JSGte', a=j5, b=b.field(ea, 'length'), offset='f_ed')
    ex = b.cast(b.call('hl.types.ArrayObj.getDyn', ea, j5), 'ent.Army')
    fb.op('Incr', dst=j5)
    fb.op('JNull', reg=ex, offset='f_e')
    # militia isn't a real fight (user: Harkonnen spent Combat Drugs + Scavenger Team on Fremen's Fondak, militia
    # only, H 158k, match 2026-10-04 20:5x): only armies count; the capture's militia fight needs no op
    # ... except a sietch / renegade base's garrison (user: beating those is a real fight)
    fb.op('JFalse', cond=b.field(ex, 'isMilitia'), offset='f_ecnt')
    _strong_site(fb, b, b.field(ex, 'militiaSource'), 'f_ecnt')
    fb.op('JAlways', offset='f_e')
    fb.label('f_ecnt')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ex, fac), offset='f_e')  # fog
    fb.op('Call1', dst=pv, fun=pw, arg0=ex)
    fb.op('Add', dst=hpow, a=hpow, b=pv)
    fb.op('Incr', dst=n_en)
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', ex), offset='f_e')
    fb.op('Incr', dst=nlose)
    fb.op('JAlways', offset='f_e')
    fb.label('f_ed')
    # their side also as our fog-aware threat around our first army there (the warzone's enemy list missed a relief
    # stack: Smugglers' Scavenger at Sinriyah 52:24 read H 147k while its fight retreat read 424k and was retreating)
    x0e = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=x0e)
    fb.op('JNull', reg=oa, offset='f_th')
    fb.op('JSLte', a=b.field(oa, 'length'), b=b.const('i32', 0), offset='f_th')
    x0 = b.as_a(b.call('hl.types.ArrayObj.getDyn', oa, b.const('i32', 0)), 'ent.Army', 'f_th')
    fb.op('Mov', dst=x0e, src=x0)
    fb.op('Call3', dst=q, fun=threat, arg0=fac, arg1=x0e, arg2=local)
    fb.op('JSLte', a=q, b=hpow, offset='f_th')
    fb.op('Mov', dst=hpow, src=q)
    fb.label('f_th')
    opp = b.call('logic.state.Warzone.getMainOpponent', wz, fac)
    # `opfz` (every 20 s per faction): a fight of ours with an at-war faction's armies we see (why no combat op)
    fb.op('JSLt', a=hpow, b=b.const('f64', OPS_FIGHT_H), offset='f_nl')
    _throttle(fb, b, cx, 'opfz', fac, 20, 'f_nl')
    oppk = fb.reg(cx.t('String'))
    fb.op('Null', dst=oppk)
    fb.op('JNull', reg=opp, offset='f_lg')
    fb.op('Mov', dst=oppk, src=b.cast(fb.get(opp, 'kind'), 'String'))
    fb.label('f_lg')
    _log_ev(fb, b, cx, helpers, 'opfz', [('f', fb.get(fac, 'kind')), ('opp', oppk), ('M', mpow), ('H', hpow),
                                         ('n', fb.dyn(nours)), ('nl', fb.dyn(nlose))])
    fb.label('f_nl')
    fb.op('JNull', reg=opp, offset='f_w')  # militia / raiders: no faction opponent
    fb.op('JEq', a=opp, b=fac, offset='f_w')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, opp), offset='f_w')
    c = b.call('logic.state.Warzone.get_centroid', wz)
    fb.op('JNull', reg=c, offset='f_w')
    fb.op('Mov', dst=z, src=b.call('world.World.getZoneAt', world, b.field(c, 'x'), b.field(c, 'y')))
    fb.op('JNull', reg=z, offset='f_w')
    # While our own Main Base is under siege, do not spend combat ops on unrelated villages or enemy zones.
    fb.op('JFalse', cond=home_siege, offset='f_hs_ok')
    fb.op('JNotEq', a=b.field(z, 'owner'), b=fac, offset='f_w')
    fb.op('JNotNull', reg=b.call('ent.Zone.getVillage', z), offset='f_w')
    fb.label('f_hs_ok')
    o_.attr(z, ATTR_OPBLOCK, 'f_w')
    fb.op('Add', dst=tot, a=mpow, b=hpow)
    fb.op('JSLt', a=tot, b=b.const('f64', OPS_BIGFIGHT), offset='f_w')
    # our fight retreat's balance there (rules/heal.py, < OPS_WZB_T s old): `rv` <= RETREAT = leaving anyway
    # (Harkonnen's Sleeper + Drugs at Ayn-tar 43:34 / 58:28 went out while it read 0.20-0.35 and retreated)
    rv = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rv, src=b.const('f64', 99))
    wbt = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'wzbt', fac), fb.dyn(wz))
    fb.op('JNull', reg=wbt, offset='f_rv')
    fb.op('SafeCast', dst=q, src=wbt)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', OPS_WZB_T), offset='f_rv')
    wbv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'wzbv', fac), fb.dyn(wz))
    fb.op('JNull', reg=wbv, offset='f_rv')
    fb.op('SafeCast', dst=rv, src=wbv)
    fb.label('f_rv')
    op_ctx.oa = oa
    op_ctx.ea = ea
    op_ctx.rv = rv
    op_ctx.bal = bal
    op_ctx.nlose = nlose
    op_ctx.cast_lbl = 'f_cast'
    emit_faction_op_cast_hooks('fight_escape', op_ctx)
    fb.op('Mul', dst=q, a=rv, b=_ratio(fb, b, OPS_BOLD_K))
    fb.op('JSLte', a=q, b=_ratio(fb, b, RETREAT), offset='f_w')  # even bold would leave
    # B = ours / theirs from what we see (getWarzonePowerBalance reads 1.0 when it finds no enemy power)
    fb.op('JSLt', a=hpow, b=b.const('f64', OPS_FIGHT_H), offset='f_w')
    fb.op('SDiv', dst=bal, a=mpow, b=hpow)
    fb.op('JSGte', a=bal, b=_ratio(fb, b, OPS_B_LO), offset='f_blo_ok')
    # Own-village defense (Harkonnen OPS_BOLD_K 1.5x): allow contested outnumbered defenses down to OPS_DEF_B_LO
    # when >= 2 own combat armies are fighting >= 2 visible enemy faction armies in our own zone.
    fb.op('JNotEq', a=b.field(z, 'owner'), b=fac, offset='f_w')
    fb.op('JSLt', a=nours, b=b.const('i32', 2), offset='f_w')
    fb.op('JSLt', a=n_en, b=b.const('i32', 2), offset='f_w')
    fb.op('JSLt', a=bal, b=_ratio(fb, b, OPS_DEF_B_LO), offset='f_w')
    fb.label('f_blo_ok')
    ext = [('B%', bal), ('M', mpow), ('H', hpow)]
    op_ctx.ext = ext
    fb.op('Bool', dst=bal_hi, value=False)
    fb.op('JSLte', a=bal, b=_ratio(fb, b, OPS_B_HI), offset='f_cb')
    fb.op('JSLte', a=rv, b=_ratio(fb, b, RETREAT), offset='f_sm')
    fb.op('Bool', dst=bal_hi, value=True)
    fb.op('JAlways', offset='f_fld')  # lopsided: skip faction swing ops; abundant major field ops or Scavenger may pay
    fb.label('f_cb')
    emit_faction_op_cast_hooks('fight_bold', op_ctx)
    fb.op('JSLt', a=bal, b=_ratio(fb, b, OPS_B_LO), offset='f_w')
    fb.op('JSLte', a=rv, b=_ratio(fb, b, RETREAT), offset='f_w')  # the rest don't hold a fight
    emit_faction_op_cast_hooks('fight_normal', op_ctx)
    fb.label('f_fld')
    # Real multi-unit field-battle combat ops (MEMPBomb / MGearSabotage / Corrino MInterdictionZone): fieldops.py
    _field_fight_ops(fb, b, cx, o_, lst, fac, state, opp, z, x0e, nours, n_en, ea, ext, bk_live,
                     bal_hi, keep_gear, ATTR_OPBLOCK, 'f_sm', 'f_cast', home_siege=home_siege)
    fb.label('f_sm')
    # anyone: Scavenger Team on a won-ish big fight
    msc = o_.held(lst, 'MScavengerTeam', 'f_w')
    fb.op('JSLt', a=bal, b=_ratio(fb, b, OPS_SCAV_B), offset='f_w')
    fb.op('JSLt', a=hpow, b=b.const('f64', OPS_SCAV_H), offset='f_w')  # their dead must be worth it
    o_.cast('MScavengerTeam', msc, 'fight', 'f_w', zone=z, extra=ext)
    fb.op('JAlways', offset='f_cast')
    fb.op('JAlways', offset='f_w')
    fb.label('f_cast')
    fb.op('Bool', dst=casted, value=True)
    fb.label('f_end')
    fb.end_try(g)
    fb.op('JTrue', cond=casted, offset='end')

    # ---- 5 sieges
    g = fb.try_()
    order_loop('s_o', 's_end', REGROUP, ACTION)
    op_ctx.cast_lbl = 's_cast'
    emit_faction_op_cast_hooks('siege_pre_block', op_ctx)
    o_.attr(z, ATTR_OPBLOCK, 's_o')
    # sietch / renegade base in Action: Scavenger Team + registered faction site hooks
    fb.op('JSLt', a=ph, b=b.const('i32', ACTION), offset='s_ns')
    _strong_site(fb, b, s, 's_site')
    fb.op('JAlways', offset='s_ns')
    fb.label('s_site')
    msc2 = o_.held(lst, 'MScavengerTeam', 's_dr')
    o_.cast('MScavengerTeam', msc2, 'pillage', 's_dr', zone=z, extra=[('s', se)])
    fb.op('Bool', dst=casted, value=True)
    fb.label('s_dr')
    emit_faction_op_cast_hooks('siege_site', op_ctx)
    fb.op('JTrue', cond=casted, offset='s_cast')
    fb.op('JAlways', offset='s_o')  # a sietch / renegade base: nothing else applies
    fb.label('s_ns')
    # an at-war village
    so = b.call('ent.Entity.get_owner', se)
    fb.op('JNull', reg=so, offset='s_o')
    fb.op('JEq', a=so, b=fac, offset='s_o')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, so), offset='s_o')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset='s_o')  # main base: reserved (base kill)
    fb.op('JTrue', cond=home_siege, offset='s_o')  # own Main Base under siege: hold ops for home defense
    op_ctx.so = so
    emit_faction_op_cast_hooks('siege_village', op_ctx)
    # Only guns in this region benefit from the debuff. In Engage they must account for OPS_SAB_SHARE
    # of the total defense, including hostile fire from adjacent regions.
    fb.op('JTrue', cond=bk_live, offset='s_o')
    fb.op('JSLt', a=ph, b=b.const('i32', ENGAGE), offset='s_o')
    o_.attr(z, ATTR_NOFIGHT, 's_o')
    order_power(mpow, SAB_R)
    fb.op('JSLte', a=mpow, b=zero, offset='s_o')
    guns = fb.reg(cx.t('f64'))
    _zone_guns(fb, cx, fac, z, se, guns)
    fb.op('JSLte', a=guns, b=zero, offset='s_o')
    their_side(hpow)
    fb.op('JEq', a=ph, b=b.const('i32', ACTION), offset='s_gs_try')
    fb.op('Mul', dst=d, a=hpow, b=_ratio(fb, b, OPS_SAB_SHARE))
    fb.op('JSLt', a=guns, b=d, offset='s_o')
    fb.label('s_gs_try')
    fb.op('JTrue', cond=keep_gear, offset='s_emp')
    mgs = o_.held(lst, 'MGearSabotage', 's_emp')
    o_.ztrait(z, 'TGearSabotage', 's_emp')
    o_.cast('MGearSabotage', mgs, 'turrets', 's_emp', zone=z, extra=[('s', se), ('T', guns), ('H', hpow)])
    fb.op('JAlways', offset='s_cast')
    fb.label('s_emp')
    mep = o_.held(lst, 'MEMPBomb', 's_o')
    o_.ztrait(z, 'TEMPBomb', 's_o')
    o_.cast('MEMPBomb', mep, 'turrets', 's_o', zone=z, extra=[('s', se), ('T', guns), ('H', hpow)])
    fb.op('JAlways', offset='s_cast')
    fb.label('s_cast')
    fb.op('Bool', dst=casted, value=True)
    fb.label('s_end')
    fb.end_try(g)
    fb.op('JTrue', cond=casted, offset='end')

    # ---- 5b border-siege / foothold & abundant enemy-village siege ops: fieldops.py
    _field_foot_siege_ops(fb, b, cx, o_, lst, fac, t, state, orders, bk_live, bk_muster, keep_gear,
                          ATTR_OPBLOCK, casted, home_siege=home_siege)
    fb.op('JTrue', cond=casted, offset='end')

    # ---- 6 post-siege faction ops (e.g. Harkonnen Toxic Vapors)
    emit_faction_op_cast_hooks('post_siege', op_ctx)

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
