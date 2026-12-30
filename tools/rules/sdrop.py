"""Supply Drop: our use only (AI-POLICY "Supply Drop").

Why: vanilla `Spying.tryLaunchOperation` (case MSupplyDrop) wastes it: (1) on any attack order of 8+ armies already in
Action, where occupying doesn't drain supply anyway; (2) on the zone of armies low on supply within 1-2 zones of our
territory, which then walk home out of the zone. The drop is a zone effect (TSupplyDrop, 3 days = SD_DUR): allied
non-mech units in that zone gain 80 supply / day and lose none. It pays off only where armies stay: a far siege's
militia fight, a fight off our land, a stranded army.

- vanilla never launches it (rules/ops.py ops-block, like every military op).
- `aimod_sdrop(mil, dt)` (tick chain before raid, every SD_CHECK s), only while we hold a ready MSupplyDrop
  (MissionManager.getCompleteMissions):
  1. Locked task (map `sdlk` faction -> order, one slot): kept while the order lives (phase <= Action) and its
     target zone isn't ours; cast on the target zone (Engage or Action) only when it is needed: a non-mech order
     army within SD_CAST_R of the target is losing supply now (a fight: a plain capture / pillage doesn't drain)
     and holds no more than the walk home from the target (SUP_WALK x aimod_land + SUP_RESERVE) + SD_CAST_FIGHT
     and the armies passing that test hold >= SD_NEED_SHARE of the order's power within SD_CAST_R (else act hold
     why share: one straggler doesn't buy it) (act cast why lock); otherwise the lock just reserves the drop. Else
     unlock (act unlock why gone / own). While it waits, a second drop held (sdrop-buy allows one) goes on to the
     emergency step, never to a second lock or the free flag.
  2. No lock: lock the newest Military siege order (structure target, Preparation .. Action) off our zone with a
     non-mech army arriving below max(RAID_ARRIVE, the walk home from the target: SUP_U x aimod_land + SUP_RESERVE)
     (arrival = supply - SUP_U x distance): the far task the drop is for (act lock).
  3. No task: emergency, the strongest non-mech army off our zone >= SD_EMERG_LAND from our land, short for the
     walk home (aimod_supok k 1), with no drop of ours there yet (map `sdz` zone -> expiry), that stays in its zone:
     fighting in place (not moving: a chase leaves the zone) with our side >= SD_WIN x the threat within LOCAL (a
     relief at our occupation: vanilla's 8-army
     occupation case was right that those fights run long), or standing with supply < SD_EMERG (act cast why emerg).
     Under the drop the army isn't losing supply, so `short` / recall / the retreat's supply penalty leave it. Nothing cast: map `sdfree` faction ->
     now, read by aimod_raidsup: a raid may then arrive with SUP_RESERVE instead of RAID_ARRIVE (the drop covers its
     militia fight, and its refill SD_REFILL counts toward the walk home); its order is locked by step 2 on the
     next pass.
- `sdrop-trip`: the supply read in vanilla's siege supply check (AIOrders.hx:1943: InsufficientSupply when the path
  cost > SD_VAN_K x the lowest army supply; closure found by its estimateSupplyCost call) -> wrapper: for a non-mech
  army whose order holds our lock, or (then locking it: act lock why trip) whose faction holds a free drop and whose
  target lies beyond vanilla's reach (zones from our territory > maxSupplyDistZones: reached through SD_ZONES), or
  lies within it but fails the plain read by the shared check (`aimod_vsup`: a faction at max supply 105 reaches ~139 off
  its land, one zone is 140+; killplan 065454), it reads (supply - SUP_RESERVE) / SD_VAN_K: the trip may spend all but
  the reserve, the drop at the target covers the fight and refills for the way home.
Cast = `AbilityManager.canUseAbilityOn` / `useAbilityOn("SupplyDrop", {src: DisplayTarget.Spying(fac), zone})` as
vanilla's case. Fails safe: in a trap."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target
from rules import bkstate as bks
from rules.opsbrain.missions import mission_present
from rules.opsbrain.loadouts import ops_scores
from rules.bkcamp.shared import BC_DEEP_LOG_D, BC_DEEP_AF_D
from rules.bkcamp.vleg import BC_VIL_ARR
from rules.sdrop_helper import _find_starve_zone, _small_neutral_pillage, _zone_log
from rules.vgate import vanilla_gate

ENGAGE = 4  # AIOrder.phase Engage (common: REGROUP 3, ACTION 5)
PREP = 2    # AIOrder.phase Preparation


BC_SD_BASE_R = 140  # base-zone drop: our armies this close to the leader's base (or active foothold) count toward dropping on its zone
BC_SD_R = 260       # widened deep-sand / campaign wave rescue radius (Match #30: 10 units starved in 20 s at 156-267u from Carthag)
BC_SD_N = 3         # ... at least this many non-mech armies off our land ...
BC_SD_STRIKE_N = 5         # Phase-2 strike drop: require >= 5 units OR >= BC_SD_STRIKE_SHARE of committed strike force (stops 3-unit vanguard burn)
BC_SD_STRIKE_SHARE = 0.45  # ... >= 45% of committed Phase-2 non-mech strike power or unit count
BC_SD_PRE_LOW = 0.4      # ... before STRIKE commits, only cast on the base's zone if BC_SD_N+ non-mech armies are already INSIDE it and at least one is <= this supply share
BC_SD_STRIKE_LOW = 0.35  # ... once STRIKE commits and main force is engaged at base, cast proactively when lowest combat unit hits <= 35% ...
BC_SD_STRIKE_MEAN = 0.45 # ... OR mean supply share across the engaged assault cluster hits <= 45%
BC_SD_BASE_PREF = 0.50   # Phase-2 Main Base zone priority: prefer `cbbz` over adjacent skirmish zones when >= 2 draining armies in `cbbz` need supply (<= 50%)
BC_SD_CRIT_LOW = 0.20    # critical starvation floor (<= 20%): bypasses vanguard share gate when already in base zone (or >= 2 critically starving off-base), and gates pre-strike off-base rescue
BC_SD_OFFBASE_MEAN = 0.30  # post-STRIKE off-base zone fallback (oz != cbbz): require deeper starvation so marching waves save the drop for the base zone
BC_SD_DEEP_LOW = 0.35    # ... deep-sand / Phase 1-3 retreating campaign wave cluster rescue: cast on the cluster's zone when >= BC_SD_N armies have at least one <= 35% supply
BC_SD_FOOT_RESCUE = 0.25 # pre-strike level-2 neutral foothold without MDefenseSabotage: cast only on urgent supply rescue (<= 25% share) instead of casual BC_VIL_ARR (~40-45%)
SD_LOCK_PIL_MIN = 3      # neutral Pillage orders with fewer than this many units (or < 2 hops from own territory) never lock MSupplyDrop
SD_LOCK_STARVE = 0.08    # locked-order starvation override: strictly <= SD_LOW (0.10); hostile/sand >= 2 or neutral rock >= BC_SD_N draining short order units <= 8%
SD_LOCK_CRIT = 0.06      # ... or >= BC_SD_N order units with >= 1 draining short <= 6% (or 2 neutral-rock draining short both <= 6%)
SD_CLUST_CRIT = 0.20     # critical neutral-rock multi-unit starvation fallback: >= BC_SD_N off-land armies with >= 2 draining & unable to walk home <= 20%
SD_HERO_MIN_N = 2        # emergency cluster drop when Hero itself is draining & short at <= 35% in a >= 2-unit hostile/sand cluster


def _ready_drops(fb, b, cx, fac, none):
    """Count complete, unused drops. Jump to none if availability cannot be confirmed."""
    zi = b.const('i32', 0)
    mm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=mm, offset=none)
    gcm = cx.fn('logic.faction.MissionManager.getCompleteMissions')
    fnull = fb.reg(cx.code.types[gcm.type.value].definition.args[1].value)
    fb.op('Null', dst=fnull)
    ops = b.call('logic.faction.MissionManager.getCompleteMissions', mm, fnull)
    fb.op('JNull', reg=ops, offset=none)
    i, nd = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))  # nd = ready drops held (the buy gate allows a 2nd while locked)
    sdop = fb.dyn(fb.string(SD_OP))
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=nd, src=zi)
    b.loop_head('op')
    fb.op('JSGte', a=i, b=b.field(ops, 'length'), offset='opdone')
    m = b.cast(b.call('hl.types.ArrayObj.getDyn', ops, i), 'logic.faction.Mission')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=m, offset='op')
    mid = b.field(m, 'id')
    fb.op('JNull', reg=mid, offset='op')
    fb.op('JNotEq', a=b.call('String.__compare', mid, sdop), b=zi, offset='op')
    fb.op('JTrue', cond=b.field(m, 'hasBeenUsed'), offset='op')
    fb.op('Incr', dst=nd)
    fb.op('JAlways', offset='op')
    fb.label('opdone')
    fb.op('JSLte', a=nd, b=zi, offset=none)
    return nd


def _started_drop(fb, b, cx, fac, yes):
    """Jump to `yes` when faction `fac` has a Supply Drop started (in preparation); else fall through."""
    u = _uid('sdp')
    zi = b.const('i32', 0)
    mm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=mm, offset=u + 'd')
    gsm = cx.fn('logic.faction.MissionManager.getStartedMissions')
    fnull = fb.reg(cx.code.types[gsm.type.value].definition.args[1].value)
    fb.op('Null', dst=fnull)
    ops = b.call('logic.faction.MissionManager.getStartedMissions', mm, fnull)
    fb.op('JNull', reg=ops, offset=u + 'd')
    i = fb.reg(cx.t('i32'))
    sdop = fb.dyn(fb.string(SD_OP))
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(u + 'l')
    fb.op('JSGte', a=i, b=b.field(ops, 'length'), offset=u + 'd')
    m = b.cast(b.call('hl.types.ArrayObj.getDyn', ops, i), 'logic.faction.Mission')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=m, offset=u + 'l')
    mid = b.field(m, 'id')
    fb.op('JNull', reg=mid, offset=u + 'l')
    fb.op('JEq', a=b.call('String.__compare', mid, sdop), b=zi, offset=yes)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')


def build_sdrop(cx, helpers, pw, land, supok, threat):
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _tick(fb, b, cx, t, SD_CHECK, 'end')
    # A previous free reading must not survive a cast, lock or campaign reservation. Only 'free' renews it.
    free = _global_map(fb, b, cx, bks.DROP_FREE)
    b.call('haxe.ds.ObjectMap.remove', free, fb.dyn(fac))
    # the campaign's credit (`bks.DROP_CAMP`): written only below, where the ready drop is reserved for the live campaign
    camp = _global_map(fb, b, cx, bks.DROP_CAMP)
    b.call('haxe.ds.ObjectMap.remove', camp, fb.dyn(fac))
    lk = _global_map(fb, b, cx, bks.DROP_LOCK)
    # a drop held at all (the entry projection of the base-kill muster counts it: the reservation below starts only once the
    # muster has begun, and the muster begins only when the projection reaches the base; killplan 120610)
    held = _global_map(fb, b, cx, bks.DROP_HELD)
    b.call('haxe.ds.ObjectMap.remove', held, fb.dyn(fac))
    prep = _global_map(fb, b, cx, bks.DROP_PREP)
    b.call('haxe.ds.ObjectMap.remove', prep, fb.dyn(fac))
    _started_drop(fb, b, cx, fac, 'sd_pr_y')
    fb.op('JAlways', offset='sd_pr_d')
    fb.label('sd_pr_y')
    b.call('haxe.ds.ObjectMap.set', prep, fb.dyn(fac), fb.dyn(t))
    fb.label('sd_pr_d')
    nd = _ready_drops(fb, b, cx, fac, 'nodrop')
    b.call('haxe.ds.ObjectMap.set', held, fb.dyn(fac), fb.dyn(t))
    zi, zero, one_f = b.const('i32', 0), b.const('f64', 0), b.const('f64', 1)

    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    # `sdz` per faction (zone -> expiry of OUR drop there): a drop resupplies its owner's armies only (user
    # 2026-10-25); one map for all read a partner's drop as ours (no cast of our own there, hunt's supply waiver)
    sdz = _fac_map(fb, b, cx, bks.DROP_ZONES, fac)
    ve = fb.reg(cx.t('ent.Entity'))
    s = fb.reg(cx.t('ent.Structure'))
    z = fb.reg(cx.t('ent.Zone'))
    ph = fb.reg(cx.t('i32'))
    d, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    k = fb.reg(cx.t('i32'))
    ae = fb.reg(cx.t('ent.Entity'))

    # the cast (vanilla's case: useAbilityOn(ability id, {src: Spying(f), zone}))
    cua = cx.fn('logic.faction.AbilityManager.canUseAbilityOn')
    uao = cx.fn('logic.faction.AbilityManager.useAbilityOn')
    cua_a = [a.value for a in cx.code.types[cua.type.value].definition.args]
    uao_a = [a.value for a in cx.code.types[uao.type.value].definition.args]
    dt_t = cx.t('DisplayTarget')
    dt_names = [c.name.resolve(cx.code) for c in cx.code.types[dt_t].definition.constructs]
    rt = cx.code.types[uao.type.value].definition.ret.value
    rnames = [c.name.resolve(cx.code) for c in cx.code.types[rt].definition.constructs]
    abid = fb.string('SupplyDrop')
    cres = fb.reg(rt)
    cix = fb.reg(cx.t('i32'))

    def _low(army, skip):
        """Jump to `skip` unless army's supply is at most SD_LOW of its max (user: a drop at 30-50% was wasted)."""
        lr = fb.reg(cx.t('f64'))
        ms = b.call('ent.Army.get_maxSupply', army)
        fb.op('JSLte', a=ms, b=b.const('f64', 0), offset=skip)
        fb.op('SDiv', dst=lr, a=b.call('ent.Army.get_supply', army), b=ms)
        fb.op('JSGt', a=lr, b=_ratio(fb, b, SD_LOW), offset=skip)

    def can_cast_zone(zreg, fail):
        """Jump to `fail` unless `fac` can cast SupplyDrop on `zreg` now (discovered + AbilityManager.canUseAbilityOn)."""
        fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', zreg, fb.dyn(fac)), offset=fail)
        abm = b.call('ent.Faction.get_abilities', fac)
        fb.op('JNull', reg=abm, offset=fail)
        pdt = fb.reg(dt_t)
        fb.op('MakeEnum', dst=pdt, construct=dt_names.index('Spying'), args=[fac])
        pdo = fb.reg(cx.t('dynobj'))
        fb.op('New', dst=pdo)
        fb.op('DynSet', obj=pdo, field=cx.s('src'), src=fb.dyn(pdt))
        fb.op('DynSet', obj=pdo, field=cx.s('zone'), src=fb.dyn(zreg))
        ca = fb.reg(cua_a[2])
        fb.op('ToVirtual', dst=ca, src=pdo)
        c3, c4 = fb.reg(cua_a[3]), fb.reg(cua_a[4])
        fb.op('Null', dst=c3)
        fb.op('Null', dst=c4)
        ok = fb.reg(cx.t('bool'))
        fb.op('CallN', dst=ok, fun=cua.findex.value, args=[abm, abid, ca, c3, c4])
        fb.op('JFalse', cond=ok, offset=fail)

    def cast_drop(fail):
        """cast on zone z; falls through on success (sdz[z] = now + SD_DUR), else jumps to `fail`."""
        abm = b.call('ent.Faction.get_abilities', fac)
        fb.op('JNull', reg=abm, offset=fail)
        pdt = fb.reg(dt_t)
        fb.op('MakeEnum', dst=pdt, construct=dt_names.index('Spying'), args=[fac])
        pdo = fb.reg(cx.t('dynobj'))
        fb.op('New', dst=pdo)
        fb.op('DynSet', obj=pdo, field=cx.s('src'), src=fb.dyn(pdt))
        fb.op('DynSet', obj=pdo, field=cx.s('zone'), src=fb.dyn(z))
        ca, ua = fb.reg(cua_a[2]), fb.reg(uao_a[2])
        fb.op('ToVirtual', dst=ca, src=pdo)
        fb.op('ToVirtual', dst=ua, src=pdo)
        c3, c4, u3, u4 = fb.reg(cua_a[3]), fb.reg(cua_a[4]), fb.reg(uao_a[3]), fb.reg(uao_a[4])
        for r in (c3, c4, u3, u4):
            fb.op('Null', dst=r)
        ok = fb.reg(cx.t('bool'))
        fb.op('CallN', dst=ok, fun=cua.findex.value, args=[abm, abid, ca, c3, c4])
        fb.op('JFalse', cond=ok, offset=fail)
        fb.op('CallN', dst=cres, fun=uao.findex.value, args=[abm, abid, ua, u3, u4])
        fb.op('EnumIndex', dst=cix, value=cres)
        fb.op('JNotEq', a=cix, b=b.const('i32', rnames.index('Success')), offset=fail)
        exp = fb.reg(cx.t('f64'))
        fb.op('Add', dst=exp, a=t, b=b.const('f64', SD_DUR))
        b.call('haxe.ds.ObjectMap.set', sdz, fb.dyn(z), fb.dyn(exp))
        b.call('haxe.ds.ObjectMap.remove', camp, fb.dyn(fac))  # spent: the zone's expiry (`sdz`) is the credit now

    def struct_target(order, skip):
        """s / ve / z = the order's structure target and its zone; jump to `skip` when it has none."""
        fb.op('Mov', dst=s, src=b.as_a(b.call('logic.ai.AIOrder.getTarget', order), 'ent.Structure', skip))
        fb.op('Mov', dst=ve, src=s)
        fb.op('Mov', dst=z, src=b.call('ent.Entity.get_zone', ve))
        fb.op('JNull', reg=z, offset=skip)

    # 1. the locked task — while our lvl>=2 campaign on the leader's base is phase 1/2 and live, reserve the drop
    # for the campaign trigger below (no lock / trip / foot / emerg / free use).
    rsv, lk_only = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rsv, value=False)
    fb.op('Bool', dst=lk_only, value=False)
    sr_z = fb.reg(cx.t('ent.Zone'))
    cb_pref_z, cbbz = fb.reg(cx.t('ent.Zone')), fb.reg(cx.t('ent.Zone'))
    fb.op('Null', dst=cb_pref_z)
    fb.op('Null', dst=cbbz)
    cpi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cpi, src=zi)
    ccrit_lo = _ratio(fb, b, BC_SD_CRIT_LOW)
    sr_n, sr_l = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    sr_pw = fb.reg(cx.t('f64'))
    rbl = _bk_target(fb, b, cx, fac, 'rsv_d')
    rbe = bks.camp_base(fb, b, cx, fac, rbl, 'rsv_d')  # the base our campaign is bound to (a Corrino second main base)
    # plan level 2 (the level the buy score and the drop slot start at, opsbrain loadouts / slots) and only while the
    # campaign on the base is in phase 1 / 2 and live (`bcp`, `bcseen`)
    bks.plan_level_below(fb, b, cx, fac, 2, 'rsv_d')
    rpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(rbe))
    fb.op('JNull', reg=rpv, offset='rsv_d')
    rpi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=rpi, src=rpv)
    fb.op('JSLt', a=rpi, b=b.const('i32', 1), offset='rsv_d')
    fb.op('JSGt', a=rpi, b=b.const('i32', 2), offset='rsv_d')
    rsn = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SEEN), fb.dyn(rbe))
    fb.op('JNull', reg=rsn, offset='rsv_d')
    rsq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rsq, src=rsn)
    fb.op('Sub', dst=rsq, a=t, b=rsq)
    fb.op('JSGt', a=rsq, b=b.const('f64', BK_LIVE_T), offset='rsv_d')
    fb.op('Bool', dst=rsv, value=True)
    b.call('haxe.ds.ObjectMap.set', camp, fb.dyn(fac), fb.dyn(t))  # held and reserved: the march counts on it
    b.call('haxe.ds.ObjectMap.remove', lk, fb.dyn(fac))  # the previous trip can no longer spend this drop
    fb.op('JAlways', offset='emerg')
    fb.label('rsv_d')
    cur = b.call('haxe.ds.ObjectMap.get', lk, fb.dyn(fac))
    fb.op('JNull', reg=cur, offset='nolock')
    fb.op('Mov', dst=o, src=b.cast(cur, 'logic.ai.AIOrder'))
    fb.op('JNull', reg=o, offset='un_gone')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', orders, fb.dyn(o)), offset='un_gone')
    fb.op('Mov', dst=ph, src=b.field(o, 'phase'))
    fb.op('JSGt', a=ph, b=b.const('i32', ACTION), offset='un_gone')
    struct_target(o, 'un_gone')
    fb.op('JEq', a=b.field(z, 'owner'), b=fac, offset='un_own')
    # Engage / Action: the lock reserves the drop, the cast waits for the need. An order army at the target that is
    # losing supply now (a fight; a plain occupation doesn't drain) with no more than the walk home from the target
    # (SUP_WALK x aimod_land + SUP_RESERVE) + SD_CAST_FIGHT left. Harkonnen cast at Harnun at 125-135 of 225 with
    # ~100 needed for the way home (lock 3 s after Action, order cancelled 43 s later).
    fb.op('JSLt', a=ph, b=b.const('i32', ENGAGE), offset='lk_hold_d')  # still gathering / walking: hold lock (no lock_starve)
    cneed = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=cneed, fun=land, arg0=fac, arg1=ve)
    fb.op('Mul', dst=cneed, a=cneed, b=_ratio(fb, b, SUP_WALK))
    fb.op('Add', dst=cneed, a=cneed, b=_ratio(fb, b, SUP_RESERVE + SD_CAST_FIGHT))
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='lk_hold')
    a = _army_loop(fb, b, units, b.field(units, 'length'), k, 'lka', 'lk_hold')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, ve), b=b.const('f64', SD_CAST_R), offset='lka')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', a), offset='lka')
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', a), offset='lka')
    fb.op('JSGt', a=b.call('ent.Army.get_supply', a), b=cneed, offset='lka')
    _low(a, 'lka')
    # ... and the short armies (same test) hold >= SD_NEED_SHARE of the order's power at the target: one straggler
    # doesn't buy the drop (Fremen's 11-army renegade-base strike at 3:1, cast 23 s into Action for one
    # Discovery_Marauder at 8 supply, the base fell a minute later; match 2026-10-04 19:16, 65:51)
    sh_tot, sh_need, sh_p = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sh_tot, src=zero)
    fb.op('Mov', dst=sh_need, src=zero)
    sk = fb.reg(cx.t('i32'))
    sa_ = _army_loop(fb, b, units, b.field(units, 'length'), sk, 'lks', 'lksd')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', sa_, ve), b=b.const('f64', SD_CAST_R), offset='lks')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', sa_), offset='lks')  # mech units never use Supply Drop; must not dilute sh_tot
    fb.op('Call1', dst=sh_p, fun=pw, arg0=sa_)
    fb.op('Add', dst=sh_tot, a=sh_tot, b=sh_p)
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', sa_), offset='lks')
    fb.op('JSGt', a=b.call('ent.Army.get_supply', sa_), b=cneed, offset='lks')
    fb.op('Add', dst=sh_need, a=sh_need, b=sh_p)
    fb.op('JAlways', offset='lks')
    fb.label('lksd')
    fb.op('Mul', dst=sh_tot, a=sh_tot, b=_ratio(fb, b, SD_NEED_SHARE))
    fb.op('JSGte', a=sh_need, b=sh_tot, offset='lk_cast')
    _throttle(fb, b, cx, 'sdshare', fac, 30, 'lk_hold')
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'hold'), ('why', 'share'), ('tgt', ve),
                                          ('need', sh_need), ('tot', sh_tot)])
    fb.op('JAlways', offset='lk_hold')
    fb.label('lk_cast')
    cast_drop('lk_fail')
    b.call('haxe.ds.ObjectMap.remove', lk, fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'cast'), ('why', 'lock'), ('tgt', ve),
                                          ('sa', fb.get(o, 'siegeAction')), ('a', a),
                                          ('sup', b.call('ent.Army.get_supply', a)),
                                          ('ms', b.call('ent.Army.get_maxSupply', a))])
    fb.op('JAlways', offset='end')
    fb.label('lk_fail')
    _throttle(fb, b, cx, 'sdfail', fac, 30, 'lk_hold_d')
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'fail'), ('why', 'lock'), ('tgt', ve)])
    fb.op('JAlways', offset='lk_hold_d')
    # locked-order starvation override: only in Engage/Action once >= SD_NEED_SHARE of non-mech order units are in
    # the target zone `z`, and a starving cluster is actively losing supply & unable to walk home (`require_short`).
    fb.label('lk_hold')
    lku = b.field(o, 'units')
    fb.op('JNull', reg=lku, offset='lk_hold_d')
    lk_i, lkt, lkin = (fb.reg(cx.t('i32')) for _ in range(3))
    fb.op('Mov', dst=lkt, src=zi)
    fb.op('Mov', dst=lkin, src=zi)
    lka_ = _army_loop(fb, b, lku, b.field(lku, 'length'), lk_i, 'lkh', 'lkhd')
    fb.op('JNotNull', reg=b.field(lka_, 'harvestComponent'), offset='lkh')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', lka_), offset='lkh')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', lka_), b=zero, offset='lkh')
    fb.op('Incr', dst=lkt)
    fb.op('Mov', dst=ae, src=lka_)
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', ae), b=z, offset='lkh')
    fb.op('Incr', dst=lkin)
    fb.op('JAlways', offset='lkh')
    fb.label('lkhd')
    fb.op('JSLte', a=lkt, b=zi, offset='lk_hold_d')
    lkin_f, lkt_f = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=lkin_f, src=lkin)
    fb.op('ToSFloat', dst=lkt_f, src=lkt)
    fb.op('Mul', dst=lkt_f, a=lkt_f, b=_ratio(fb, b, SD_NEED_SHARE))
    fb.op('JSLt', a=lkin_f, b=lkt_f, offset='lk_hold_d')
    _find_starve_zone(fb, b, cx, fac, lku, b.field(lku, 'length'), sdz, t, pw, land, supok, can_cast_zone,
                      SD_LOCK_STARVE, SD_LOCK_CRIT, BC_SD_N, sr_z, sr_n, sr_l, sr_pw, 'lk_hold_d',
                      allow_two_low=True, require_short=True)
    fb.op('Mov', dst=z, src=sr_z)
    cast_drop('lk_fail')
    b.call('haxe.ds.ObjectMap.remove', lk, fb.dyn(fac))
    lzs, lzid = _zone_log(fb, b, cx, sr_z)
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'cast'), ('why', 'lock_starve'),
                                          ('tgt', ve), ('sa', fb.get(o, 'siegeAction')),
                                          ('n', fb.dyn(sr_n)), ('low', fb.dyn(sr_l)), ('z', lzid), ('zs', lzs)])
    fb.op('JAlways', offset='end')
    # the lock waits: a second drop held serves full emergencies; even with nd == 1, never hold a drop idle while a
    # cluster starves in a hostile or sand zone (Match #41 Talno / Arrakeen) — run `emerg2` before preserving the lock
    fb.label('lk_hold_d')
    fb.op('JSGte', a=nd, b=b.const('i32', 2), offset='emerg')
    fb.op('Bool', dst=lk_only, value=True)
    fb.op('JAlways', offset='emerg2')
    for why in ('gone', 'own'):
        fb.label('un_' + why)
        b.call('haxe.ds.ObjectMap.remove', lk, fb.dyn(fac))
        _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'unlock'), ('why', why)])
        fb.op('JAlways', offset='nolock')

    # 2. lock a far task: a siege order whose armies arrive short for the militia fight
    fb.label('nolock')
    fb.op('Mov', dst=k, src=b.field(orders, 'length'))
    ix = fb.reg(cx.t('i32'))
    j = fb.reg(cx.t('i32'))
    arrive, su = fb.reg(cx.t('f64')), _ratio(fb, b, SUP_U)
    ra = _ratio(fb, b, RAID_ARRIVE)
    b.loop_head('lo')
    fb.op('JSLte', a=k, b=zi, offset='emerg')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    fb.op('Mov', dst=o, src=b.cast(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder'))
    fb.op('JNull', reg=o, offset='lo')
    fb.op('EnumIndex', dst=ix, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset='lo')
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset='lo')
    fb.op('EnumIndex', dst=ix, value=tt)
    fb.op('JNotEq', a=ix, b=b.const('i32', T_STRUCT), offset='lo')
    fb.op('Mov', dst=ph, src=b.field(o, 'phase'))
    fb.op('JSLt', a=ph, b=b.const('i32', PREP), offset='lo')
    fb.op('JSGt', a=ph, b=b.const('i32', ACTION), offset='lo')
    struct_target(o, 'lo')
    fb.op('JEq', a=b.field(z, 'owner'), b=fac, offset='lo')
    _small_neutral_pillage(fb, b, cx, fac, o, z, 'lo', SD_LOCK_PIL_MIN)
    # denial reading (bkstate `denial_need`: our foothold capture is bound by Authority, the base is out of our reach): the
    # drop is for the leader's village or our foothold capture, not for a neutral trip; the order stays unlocked and the
    # drop stays free (`sdfree`) for the raid / the campaign
    bks.denial_need(fb, b, cx, fac, 'lo_dn')
    dnl = _bk_target(fb, b, cx, fac, 'lo_dn')
    fb.op('JEq', a=b.field(z, 'owner'), b=dnl, offset='lo_dn')
    fb.op('JEq', a=fb.dyn(ve), b=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(fac)),
          offset='lo_dn')
    fb.op('JAlways', offset='lo')
    fb.label('lo_dn')
    # active foothold / step capture (`FOOT_ANNEX` claimed fresh by us): keep our free drop for it (or a leader village)
    # so an unrelated neutral vanilla trip does not steal the drop while `_village_leg` counts on it
    fafv = bks.active_foothold(fb, b, cx, fac, t, 'lo_fa')
    fb.op('JEq', a=ve, b=fafv, offset='lo_fa')
    fal = _bk_target(fb, b, cx, fac, 'lo_fa2')
    fb.op('JEq', a=b.field(z, 'owner'), b=fal, offset='lo_fa')
    fb.label('lo_fa2')
    fb.op('JAlways', offset='lo')
    fb.label('lo_fa')
    # need = what an army must still hold at the target: the militia fight (RAID_ARRIVE) and the walk home from it
    tland, tneed = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Call2', dst=tland, fun=land, arg0=fac, arg1=ve)
    fb.op('Mul', dst=tneed, a=tland, b=su)
    fb.op('Add', dst=tneed, a=tneed, b=_ratio(fb, b, SUP_RESERVE))
    fb.op('JSGte', a=tneed, b=ra, offset='tneed_ok')
    fb.op('Mov', dst=tneed, src=ra)
    fb.label('tneed_ok')
    lu = b.field(o, 'units')
    fb.op('JNull', reg=lu, offset='lo')
    a = _army_loop(fb, b, lu, b.field(lu, 'length'), j, 'lu', 'lo')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', a), offset='lu')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', a), b=zero, offset='lu')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', a, ve))
    # Inside own territory there is zero supply drain: cap charged walk distance at `land(fac, ve)`
    fb.op('Mov', dst=ae, src=a)
    azo = b.call('ent.Entity.get_zone', ae)
    fb.op('JNull', reg=azo, offset='lu_d')
    fb.op('JNotEq', a=b.field(azo, 'owner'), b=fac, offset='lu_d')
    fb.op('JSLte', a=d, b=tland, offset='lu_d')
    fb.op('Mov', dst=d, src=tland)
    fb.label('lu_d')
    fb.op('Mul', dst=d, a=d, b=su)
    fb.op('Sub', dst=arrive, a=b.call('ent.Army.get_supply', a), b=d)
    fb.op('JSGte', a=arrive, b=tneed, offset='lu')
    b.call('haxe.ds.ObjectMap.set', lk, fb.dyn(fac), fb.dyn(o))
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'lock'), ('tgt', ve),
                                          ('sa', fb.get(o, 'siegeAction')), ('arr', arrive),
                                          ('n', b.field(lu, 'length'))])
    fb.op('Bool', dst=lk_only, value=True)
    fb.op('JAlways', offset='emerg2')

    # 3. emergency: the strongest stranded army that stays in its zone
    fb.label('emerg')
    # Base-kill campaign (rules/bkill.py): Phase 2 drops on base zone (<= 35% / 45% mean under STRIKE, <= 40% in-zone
    # pre-STRIKE); Phases 1-3 army-relative fallback (`cb_fb`) rescues clusters within BC_SD_R (260u) of `cbe`.
    cbl = _bk_target(fb, b, cx, fac, 'emerg2')
    cbe = bks.camp_base(fb, b, cx, fac, cbl, 'emerg2')
    cpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cbe))
    fb.op('JNull', reg=cpv, offset='emerg2')
    fb.op('SafeCast', dst=cpi, src=cpv)
    fb.op('JSLt', a=cpi, b=b.const('i32', 1), offset='emerg2')
    fb.op('JSGt', a=cpi, b=b.const('i32', 3), offset='emerg2')
    csv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SEEN), fb.dyn(cbe))
    fb.op('JNull', reg=csv, offset='emerg2')
    cq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cq, src=csv)
    fb.op('Sub', dst=cq, a=t, b=cq)
    fb.op('JSGt', a=cq, b=b.const('f64', BK_LIVE_T), offset='emerg2')
    cmy, cmlen = _my_armies(fb, b, fac, 'emerg2')
    cn, cinz, ctot_n, cb_dr_n = (fb.reg(cx.t('i32')) for _ in range(4))
    for r_ in (cn, cinz, ctot_n, cb_dr_n):
        fb.op('Mov', dst=r_, src=zi)
    csum, cbest, cp_, cr, cpw, ctot_pw, cgo = (fb.reg(cx.t('f64')) for _ in range(7))
    for r_ in (csum, cbest, cpw, ctot_pw, cgo):
        fb.op('Mov', dst=r_, src=zero)
    cbz = fb.reg(cx.t('ent.Zone'))
    fb.op('Null', dst=cbz)
    fb.op('Mov', dst=cbbz, src=b.call('ent.Entity.get_zone', cbe))
    m_sent = _global_map(fb, b, cx, bks.SENT)
    cgov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO), fb.dyn(cbe))
    chas_go, csk, clow, csklow, ccrit, cb_dr_low = (fb.reg(cx.t('bool')) for _ in range(6))
    for r_ in (chas_go, csk, clow, csklow, ccrit, cb_dr_low):
        fb.op('Bool', dst=r_, value=False)
    fb.op('JNull', reg=cgov, offset='cb_ngo')
    fb.op('SafeCast', dst=cgo, src=cgov)
    fb.op('Bool', dst=chas_go, value=True)
    fb.label('cb_ngo')
    fb.op('JFalse', cond=chas_go, offset='cb_nsk')
    cskv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(cbe))
    fb.op('JNull', reg=cskv, offset='cb_nsk')
    fb.op('SafeCast', dst=cq, src=cskv)
    fb.op('JSLt', a=cq, b=cgo, offset='cb_nsk')
    fb.op('Bool', dst=csk, value=True)
    fb.label('cb_nsk')

    def _camp_army(areg, aent, yes, no):
        """Jump to `yes` when `areg` is within BC_SD_R (260 u) of `cbe` OR belongs to `fac`'s active campaign on `cbe`
        (march_member, fresh SENT, or current-go WAVE_LEFT >= cgo); else jump to `no`."""
        u = _uid('cma')
        fb.op('JSLte', a=b.call('ent.Entity.getDistTo', aent, cbe), b=b.const('f64', BC_SD_R), offset=yes)
        bks.march_member(fb, b, cx, areg, yes, u + 's', be=cbe, fac=fac)
        fb.label(u + 's')
        sv = b.call('haxe.ds.ObjectMap.get', m_sent, fb.dyn(areg))
        fb.op('JNull', reg=sv, offset=u + 'w')
        sq = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=sq, src=sv)
        fb.op('Sub', dst=sq, a=t, b=sq)
        fb.op('JSLte', a=sq, b=b.const('f64', BK_DR_LIVE), offset=yes)
        fb.label(u + 'w')
        fb.op('JFalse', cond=chas_go, offset=no)
        wq = bks.wave_left(fb, b, cx, areg, no)
        fb.op('JSGte', a=wq, b=cgo, offset=yes)
        fb.op('JAlways', offset=no)

    cpre_lo = _ratio(fb, b, BC_SD_PRE_LOW)
    csk_lo = _ratio(fb, b, BC_SD_STRIKE_LOW)
    csk_mean = _ratio(fb, b, BC_SD_STRIKE_MEAN)
    cbase_pref = _ratio(fb, b, BC_SD_BASE_PREF)
    coff_mean = _ratio(fb, b, BC_SD_OFFBASE_MEAN)
    cdeep_lo = _ratio(fb, b, BC_SD_DEEP_LOW)
    cshare = _ratio(fb, b, BC_SD_STRIKE_SHARE)
    sh_a, sh_b = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))

    def _share_ok(nreg, pwreg, ok_lbl, fail_lbl):
        """Jump to `ok_lbl` if cluster `(nreg, pwreg)` holds >= BC_SD_STRIKE_N (5) units OR >= BC_SD_STRIKE_SHARE
        (45%) of committed Phase-2 strike power / unit count; else jump to `fail_lbl`."""
        u = _uid('sdsh')
        fb.op('JSGte', a=nreg, b=b.const('i32', BC_SD_STRIKE_N), offset=ok_lbl)
        fb.op('JSLte', a=ctot_pw, b=zero, offset=u + 'n')
        fb.op('Mul', dst=sh_a, a=ctot_pw, b=cshare)
        fb.op('JSGte', a=pwreg, b=sh_a, offset=ok_lbl)
        fb.label(u + 'n')
        fb.op('JSLte', a=ctot_n, b=zi, offset=fail_lbl)
        fb.op('ToSFloat', dst=sh_a, src=nreg)
        fb.op('ToSFloat', dst=sh_b, src=ctot_n)
        fb.op('Mul', dst=sh_b, a=sh_b, b=cshare)
        fb.op('JSGte', a=sh_a, b=sh_b, offset=ok_lbl)
        fb.op('JAlways', offset=fail_lbl)

    fb.op('JNotEq', a=cpi, b=b.const('i32', 2), offset='cb_fb')  # Phase 1 / 3: skip base-zone cast, run army-relative deep-sand rescue
    ck = fb.reg(cx.t('i32'))
    cae = fb.reg(cx.t('ent.Entity'))
    ca = _army_loop(fb, b, cmy, cmlen, ck, 'cbk', 'cbkd')
    fb.op('JNotNull', reg=b.field(ca, 'harvestComponent'), offset='cbk')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', ca), offset='cbk')
    cms = b.call('ent.Army.get_maxSupply', ca)
    fb.op('JSLte', a=cms, b=zero, offset='cbk')
    fb.op('Mov', dst=cae, src=ca)
    cza = b.call('ent.Entity.get_zone', cae)
    fb.op('JNull', reg=cza, offset='cbk')
    fb.op('JEq', a=b.field(cza, 'owner'), b=fac, offset='cbk')  # our land: no drain there, never counts toward base drop
    fb.op('Call1', dst=cp_, fun=pw, arg0=ca)
    _camp_army(ca, cae, 'cbk_cm', 'cbk_nc')
    fb.label('cbk_cm')
    fb.op('Incr', dst=ctot_n)
    fb.op('Add', dst=ctot_pw, a=ctot_pw, b=cp_)
    fb.label('cbk_nc')
    fb.op('JNull', reg=cbbz, offset='cb_dr_d')
    fb.op('JNotEq', a=cza, b=cbbz, offset='cb_dr_d')
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', ca), offset='cb_dr_d')
    fb.op('Incr', dst=cb_dr_n)
    fb.op('SDiv', dst=cr, a=b.call('ent.Army.get_supply', ca), b=cms)
    fb.op('JSGt', a=cr, b=cbase_pref, offset='cb_dr_d')
    fb.op('Bool', dst=cb_dr_low, value=True)
    fb.label('cb_dr_d')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', cae, cbe), b=b.const('f64', BC_SD_BASE_R), offset='cbk')
    fb.op('SDiv', dst=cr, a=b.call('ent.Army.get_supply', ca), b=cms)
    fb.op('Add', dst=csum, a=csum, b=cr)
    fb.op('Add', dst=cpw, a=cpw, b=cp_)
    fb.op('Incr', dst=cn)
    fb.op('JSGt', a=cr, b=csk_lo, offset='cb_nsl')
    fb.op('Bool', dst=csklow, value=True)
    fb.op('JSGt', a=cr, b=ccrit_lo, offset='cb_nsl')
    fb.op('Bool', dst=ccrit, value=True)
    fb.label('cb_nsl')
    fb.op('JNull', reg=cbbz, offset='cb_nz')
    fb.op('JNotEq', a=cza, b=cbbz, offset='cb_nz')
    fb.op('Incr', dst=cinz)
    fb.op('JSGt', a=cr, b=cpre_lo, offset='cb_nz')
    fb.op('Bool', dst=clow, value=True)
    fb.label('cb_nz')
    fb.op('JSLte', a=cp_, b=cbest, offset='cbk')
    fb.op('Mov', dst=cbest, src=cp_)
    fb.op('Mov', dst=cbz, src=cza)
    fb.op('JAlways', offset='cbk')
    fb.label('cbkd')
    cnf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=cnf, src=cn)
    fb.op('JSLte', a=cn, b=zi, offset='cb_mean')
    fb.op('SDiv', dst=csum, a=csum, b=cnf)
    fb.label('cb_mean')
    # Record `cb_pref_z = cbbz` when >= 2 draining non-mech armies inside the Main Base's zone need supply (<= 50%)
    # and `cbbz` has no active drop & can be cast on: prevents adjacent non-base skirmishes from stealing the drop.
    fb.op('JNull', reg=cbbz, offset='cb_pref_d')
    fb.op('JSLt', a=cb_dr_n, b=b.const('i32', 2), offset='cb_pref_d')
    fb.op('JFalse', cond=cb_dr_low, offset='cb_pref_d')
    pxp = b.call('haxe.ds.ObjectMap.get', sdz, fb.dyn(cbbz))
    fb.op('JNull', reg=pxp, offset='cb_pref_c')
    fb.op('SafeCast', dst=cq, src=pxp)
    fb.op('JSGt', a=cq, b=t, offset='cb_pref_d')
    fb.label('cb_pref_c')
    can_cast_zone(cbbz, 'cb_pref_d')
    fb.op('Mov', dst=cb_pref_z, src=cbbz)
    fb.label('cb_pref_d')
    # before bks.STRIKE commits, hold the 90 s base-zone drop unless BC_SD_N+ non-mech armies are already inside the
    # base's own zone (`cbbz`) and at least one is down to <= BC_SD_PRE_LOW supply share.
    # Once bks.STRIKE commits, require a meaningful share of the committed strike force (>= 5 units or >= 45% power/
    # units, unless >= BC_SD_N units inside `cbbz` are critically starving <= 20%) so 3 vanguard units never burn the
    # campaign's only Supply Drop, then drop proactively once mean <= 42% or lowest combat unit <= 30%.
    fb.op('JTrue', cond=csk, offset='cb_sk')
    fb.op('JSLt', a=cinz, b=b.const('i32', BC_SD_N), offset='cb_hold')
    fb.op('JTrue', cond=clow, offset='cb_base')
    fb.op('JAlways', offset='cb_hold')
    fb.label('cb_sk')
    fb.op('JSLt', a=cn, b=b.const('i32', BC_SD_N), offset='cb_hold')
    fb.op('JFalse', cond=ccrit, offset='cb_sh')
    fb.op('JSGte', a=cinz, b=b.const('i32', BC_SD_N), offset='cb_base')
    fb.label('cb_sh')
    _share_ok(cn, cpw, 'cb_sgo', 'cb_hold')
    fb.label('cb_sgo')
    fb.op('JTrue', cond=csklow, offset='cb_base')
    fb.op('JSLte', a=csum, b=csk_mean, offset='cb_base')
    fb.label('cb_hold')
    fb.op('JAlways', offset='cb_fb')
    fb.label('cb_base')
    # on the base's own zone only when BC_SD_N+ units are actually inside it; if the wave has retreated into an
    # adjacent zone (still within BC_SD_BASE_R = 140 u of the base), fall through to cb_fb so we drop on THEIR zone
    # instead of the empty base zone (Match #35 Carthag: units starving at 80-126 u inside Qartwahad / Har-Al'bu).
    fb.op('JSLt', a=cinz, b=b.const('i32', BC_SD_N), offset='cb_fb')
    fb.op('JNull', reg=cbbz, offset='cb_b0')
    fb.op('Mov', dst=cbz, src=cbbz)
    fb.label('cb_b0')
    fb.op('JNull', reg=cbz, offset='cb_fb')
    fb.op('JSLt', a=cn, b=b.const('i32', BC_SD_N), offset='cb_fb')
    cxp0 = b.call('haxe.ds.ObjectMap.get', sdz, fb.dyn(cbz))
    fb.op('JNull', reg=cxp0, offset='cb_b1')
    fb.op('SafeCast', dst=cq, src=cxp0)
    fb.op('JSGt', a=cq, b=t, offset='cb_fb')
    fb.label('cb_b1')
    can_cast_zone(cbz, 'cb_fb')
    fb.op('Mov', dst=cbest, src=cpw)
    fb.op('JAlways', offset='cb_ok')
    # Army-relative deep-sand & campaign cluster rescue (Phases 1, 2, 3): if the 140 u base-zone check did not trigger
    # (e.g. wave starving at 156-267 u from Carthag, or retreating after a Phase 2->1 dip while `rsv` holds the drop),
    # scan campaign / within-260u off-land non-mech armies. In Phase 2 pre-STRIKE, require critical starvation (<= 20%)
    # + meaningful share so staging waves never burn the drop before kstrike; post-STRIKE off-base zones require deeper
    # starvation (<= 20% min or <= 30% mean) + meaningful share so marching waves save the drop for the base zone.
    fb.label('cb_fb')
    fb.op('Null', dst=cbz)
    fb_bz = fb.reg(cx.t('ent.Zone'))
    fb.op('Null', dst=fb_bz)
    fb_bn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fb_bn, src=zi)
    fb_bsum, fb_bpw = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=fb_bsum, src=zero)
    fb.op('Mov', dst=fb_bpw, src=zero)
    co_k, ci_k, zn = (fb.reg(cx.t('i32')) for _ in range(3))
    oae, iae = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    zsum, zpw, znf, ir, ipw, zld = (fb.reg(cx.t('f64')) for _ in range(6))
    zlow, zdeep, zcrit, zhero, zsok = (fb.reg(cx.t('bool')) for _ in range(5))
    zcrit_n, zdeep_n = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    vsup_k = b.const('f64', VSUP_PATH)
    fb.op('Mov', dst=zn, src=zi)
    fb.op('Mov', dst=zcrit_n, src=zi)
    fb.op('Mov', dst=zdeep_n, src=zi)
    fb.op('Mov', dst=zsum, src=zero)
    fb.op('Mov', dst=zpw, src=zero)
    for r_ in (zlow, zdeep, zcrit, zhero):
        fb.op('Bool', dst=r_, value=False)
    oa = _army_loop(fb, b, cmy, cmlen, co_k, 'cbf_o', 'cbf_d')
    fb.op('JNotNull', reg=b.field(oa, 'harvestComponent'), offset='cbf_o')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', oa), offset='cbf_o')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', oa), b=zero, offset='cbf_o')
    fb.op('Mov', dst=oae, src=oa)
    oz = b.call('ent.Entity.get_zone', oae)
    fb.op('JNull', reg=oz, offset='cbf_o')
    fb.op('JEq', a=b.field(oz, 'owner'), b=fac, offset='cbf_o')
    _camp_army(oa, oae, 'cbf_om', 'cbf_o')
    fb.label('cbf_om')
    oxp = b.call('haxe.ds.ObjectMap.get', sdz, fb.dyn(oz))
    fb.op('JNull', reg=oxp, offset='cbf_on')
    fb.op('SafeCast', dst=cq, src=oxp)
    fb.op('JSGt', a=cq, b=t, offset='cbf_o')  # our drop already runs in this zone
    fb.label('cbf_on')
    fb.op('Mov', dst=zn, src=zi)
    fb.op('Mov', dst=zcrit_n, src=zi)
    fb.op('Mov', dst=zdeep_n, src=zi)
    fb.op('Mov', dst=zsum, src=zero)
    fb.op('Mov', dst=zpw, src=zero)
    for r_ in (zlow, zdeep, zcrit, zhero):
        fb.op('Bool', dst=r_, value=False)
    ia = _army_loop(fb, b, cmy, cmlen, ci_k, 'cbf_i', 'cbf_id')
    fb.op('JNotNull', reg=b.field(ia, 'harvestComponent'), offset='cbf_i')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', ia), offset='cbf_i')
    ims = b.call('ent.Army.get_maxSupply', ia)
    fb.op('JSLte', a=ims, b=zero, offset='cbf_i')
    fb.op('Mov', dst=iae, src=ia)
    iz = b.call('ent.Entity.get_zone', iae)
    fb.op('JNotEq', a=iz, b=oz, offset='cbf_i')
    _camp_army(ia, iae, 'cbf_im', 'cbf_i')
    fb.label('cbf_im')
    # Dedup: an earlier eligible campaign army in `cmy` already lives in `oz`, so `oz` was already evaluated
    fb.op('JSLt', a=ci_k, b=co_k, offset='cbf_o')
    fb.op('SDiv', dst=ir, a=b.call('ent.Army.get_supply', ia), b=ims)
    fb.op('Add', dst=zsum, a=zsum, b=ir)
    fb.op('Incr', dst=zn)
    fb.op('JSGt', a=ir, b=cdeep_lo, offset='cbf_inl')
    fb.op('Bool', dst=zdeep, value=True)
    fb.op('Call2', dst=zld, fun=land, arg0=fac, arg1=iae)
    fb.op('Call3', dst=zsok, fun=supok, arg0=ia, arg1=zld, arg2=vsup_k)
    fb.op('JTrue', cond=zsok, offset='cbf_ind')
    fb.op('Incr', dst=zdeep_n)
    fb.op('JFalse', cond=b.call('ent.Unit.isHero', ia), offset='cbf_ind')
    fb.op('JTrue', cond=b.call('ent.Entity.isOnSand', iae), offset='cbf_ihy')
    fb.op('JNull', reg=b.field(oz, 'owner'), offset='cbf_ind')
    fb.label('cbf_ihy')
    fb.op('Bool', dst=zhero, value=True)
    fb.label('cbf_ind')
    fb.op('JSGt', a=ir, b=csk_lo, offset='cbf_inl')
    fb.op('Bool', dst=zlow, value=True)
    fb.op('JSGt', a=ir, b=ccrit_lo, offset='cbf_inl')
    fb.op('Bool', dst=zcrit, value=True)
    fb.op('Incr', dst=zcrit_n)
    fb.label('cbf_inl')
    fb.op('Call1', dst=ipw, fun=pw, arg0=ia)
    fb.op('Add', dst=zpw, a=zpw, b=ipw)
    fb.op('JAlways', offset='cbf_i')
    fb.label('cbf_id')
    fb.op('JSLt', a=zn, b=b.const('i32', BC_SD_N), offset='cbf_o')
    fb.op('ToSFloat', dst=znf, src=zn)
    fb.op('SDiv', dst=zsum, a=zsum, b=znf)
    fb.op('JEq', a=cpi, b=b.const('i32', 2), offset='cbf_p2')
    fb.op('JFalse', cond=zdeep, offset='cbf_o')  # Phase 1 / 3: require genuine deep-sand starvation (<= 35%)
    fb.op('JAlways', offset='cbf_lo')
    fb.label('cbf_p2')
    # Base-kill zone discipline: when PLAN_LEVEL >= 2, PHASE == 2, nd < 2, and oz != cbbz,
    # save our only drop for the target Main Base zone unless oz cluster is genuinely starving (<= 30% mean & crit).
    fb.op('JFalse', cond=rsv, offset='cbf_p2n')
    fb.op('JSGte', a=nd, b=b.const('i32', 2), offset='cbf_p2n')
    fb.op('JNull', reg=cbbz, offset='cbf_p2n')
    fb.op('JEq', a=oz, b=cbbz, offset='cbf_p2n')
    fb.op('JFalse', cond=zcrit, offset='cbf_o')
    fb.op('JSGt', a=zsum, b=coff_mean, offset='cbf_o')
    fb.op('JSGte', a=zcrit_n, b=b.const('i32', 2), offset='cbf_lo')
    _share_ok(zn, zpw, 'cbf_lo', 'cbf_o')
    fb.label('cbf_p2n')
    fb.op('JSGte', a=zdeep_n, b=b.const('i32', BC_SD_N), offset='cbf_lo')  # >= 3 units <= 35% & short for walk home
    fb.op('JTrue', cond=zhero, offset='cbf_lo')  # Hero <= 35% & short on sand/hostile zone in >= 3-unit cluster
    fb.op('JTrue', cond=csk, offset='cbf_p2s')
    fb.op('JFalse', cond=zcrit, offset='cbf_o')  # pre-STRIKE: rescue only critical starvation (<= 20%)
    _share_ok(zn, zpw, 'cbf_lo', 'cbf_o')
    fb.label('cbf_p2s')
    fb.op('JSLt', a=zcrit_n, b=b.const('i32', 2), offset='cbf_p2c')
    fb.op('JSLte', a=zsum, b=coff_mean, offset='cbf_lo')  # >= 2 crit units in genuinely starving off-base cluster (<= 30% mean)
    fb.label('cbf_p2c')
    fb.op('JFalse', cond=zcrit, offset='cbf_p2sh')
    fb.op('JNull', reg=cbbz, offset='cbf_p2sh')
    fb.op('JEq', a=oz, b=cbbz, offset='cbf_lo')  # critical starvation inside base zone bypasses share gate
    fb.label('cbf_p2sh')
    _share_ok(zn, zpw, 'cbf_p2ok', 'cbf_o')
    fb.label('cbf_p2ok')
    fb.op('JNull', reg=cbbz, offset='cbf_off')
    fb.op('JNotEq', a=oz, b=cbbz, offset='cbf_off')
    fb.op('JTrue', cond=zlow, offset='cbf_lo')
    fb.op('JSGt', a=zsum, b=csk_mean, offset='cbf_o')
    fb.op('JAlways', offset='cbf_lo')
    fb.label('cbf_off')
    fb.op('JSGt', a=zsum, b=coff_mean, offset='cbf_o')
    fb.label('cbf_lo')
    # During active Phase-2 base siege, never let an adjacent non-base zone beat `cbbz`, and always prefer `cbbz`.
    fb.op('JNotEq', a=cpi, b=b.const('i32', 2), offset='cbf_cmp')
    fb.op('JNull', reg=cbbz, offset='cbf_cmp')
    fb.op('JEq', a=oz, b=cbbz, offset='cbf_bz')
    fb.op('JEq', a=fb_bz, b=cbbz, offset='cbf_o')
    fb.op('JAlways', offset='cbf_cmp')
    fb.label('cbf_bz')
    fb.op('JNotEq', a=fb_bz, b=cbbz, offset='cbf_ck')
    fb.label('cbf_cmp')
    fb.op('JSLt', a=zn, b=fb_bn, offset='cbf_o')
    fb.op('JSGt', a=zn, b=fb_bn, offset='cbf_ck')
    fb.op('JSLte', a=zpw, b=fb_bpw, offset='cbf_o')
    fb.label('cbf_ck')
    can_cast_zone(oz, 'cbf_o')
    fb.op('Mov', dst=fb_bz, src=oz)
    fb.op('Mov', dst=fb_bn, src=zn)
    fb.op('Mov', dst=fb_bsum, src=zsum)
    fb.op('Mov', dst=fb_bpw, src=zpw)
    fb.op('JAlways', offset='cbf_o')
    fb.label('cbf_d')
    fb.op('JNull', reg=fb_bz, offset='cb_ok')
    fb.op('JNull', reg=cb_pref_z, offset='cbf_use')
    fb.op('Mov', dst=fb_bz, src=cb_pref_z)
    fb.label('cbf_use')
    fb.op('Mov', dst=cbz, src=fb_bz)
    fb.op('Mov', dst=cn, src=fb_bn)
    fb.op('Mov', dst=csum, src=fb_bsum)
    fb.op('Mov', dst=cbest, src=fb_bpw)
    fb.label('cb_ok')
    # what the trigger saw, every 30 s in a live go (skip `see` spam during healthy Phase 1 / 3 unless casting)
    fb.op('JNotEq', a=cpi, b=b.const('i32', 2), offset='cb_lg')
    _throttle(fb, b, cx, 'sdbkl', fac, 30, 'cb_lg')
    bzs, bzid = _zone_log(fb, b, cx, cbz)
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'see'), ('why', 'basekill'),
                                          ('n', fb.dyn(cn)), ('sup%', csum), ('z', bzid), ('zs', bzs)])
    fb.label('cb_lg')
    fb.op('JNull', reg=cbz, offset='emerg2')
    fb.op('JSLt', a=cn, b=b.const('i32', BC_SD_N), offset='emerg2')
    cxp = b.call('haxe.ds.ObjectMap.get', sdz, fb.dyn(cbz))
    fb.op('JNull', reg=cxp, offset='cb_new')
    fb.op('SafeCast', dst=cq, src=cxp)
    fb.op('JSGt', a=cq, b=t, offset='emerg2')  # a drop already runs there
    fb.label('cb_new')
    fb.op('Mov', dst=z, src=cbz)
    cast_drop('cb_fail')
    czs, czid = _zone_log(fb, b, cx, cbz)
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'cast'), ('why', 'basekill'),
                                          ('n', fb.dyn(cn)), ('sup%', csum), ('pw', cbest), ('z', czid), ('zs', czs)])
    fb.op('JAlways', offset='end')
    fb.label('cb_fail')
    _throttle(fb, b, cx, 'sdbkf', fac, 30, 'emerg2')
    czs2, czid2 = _zone_log(fb, b, cx, cbz)
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'fail'), ('why', 'basekill'),
                                          ('z', czid2), ('zs', czs2)])
    fb.label('emerg2')
    # Universal multi-unit cluster starvation rescue (<= 35% draining & short in hostile/sand, or <= 20% neutral rock).
    smy, smlen = _my_armies(fb, b, fac, 'sr_done')
    _find_starve_zone(fb, b, cx, fac, smy, smlen, sdz, t, pw, land, supok, can_cast_zone,
                      BC_SD_DEEP_LOW, SD_CLUST_CRIT, BC_SD_N, sr_z, sr_n, sr_l, sr_pw, 'sr_done',
                      draining_cluster=True, hero_min_n=SD_HERO_MIN_N)
    fb.op('JNull', reg=cb_pref_z, offset='sr_z_ok')
    fb.op('Mov', dst=sr_z, src=cb_pref_z)
    fb.label('sr_z_ok')
    # Base-kill zone discipline: when PLAN_LEVEL >= 2, PHASE == 2, nd < 2, and sr_z != cbbz, require an actively
    # draining non-mech unit in sr_z at <= BC_SD_CRIT_LOW (20%) so transit zones do not steal the base-kill drop.
    fb.op('JFalse', cond=rsv, offset='sr_go')
    fb.op('JNotEq', a=cpi, b=b.const('i32', 2), offset='sr_go')
    fb.op('JSGte', a=nd, b=b.const('i32', 2), offset='sr_go')
    fb.op('JNull', reg=cbbz, offset='sr_go')
    fb.op('JEq', a=sr_z, b=cbbz, offset='sr_go')
    sr_k = fb.reg(cx.t('i32'))
    sr_a = _army_loop(fb, b, smy, smlen, sr_k, 'srcr', 'sr_done')
    fb.op('JNotNull', reg=b.field(sr_a, 'harvestComponent'), offset='srcr')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', sr_a), offset='srcr')
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', sr_a), offset='srcr')
    fb.op('Mov', dst=ae, src=sr_a)
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', ae), b=sr_z, offset='srcr')
    sr_ms = b.call('ent.Army.get_maxSupply', sr_a)
    fb.op('JSLte', a=sr_ms, b=zero, offset='srcr')
    fb.op('SDiv', dst=q, a=b.call('ent.Army.get_supply', sr_a), b=sr_ms)
    fb.op('JSGt', a=q, b=ccrit_lo, offset='srcr')
    fb.label('sr_go')
    fb.op('Mov', dst=z, src=sr_z)
    cast_drop('sr_fail')
    b.call('haxe.ds.ObjectMap.remove', lk, fb.dyn(fac))
    szs, szid = _zone_log(fb, b, cx, sr_z)
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'cast'), ('why', 'starve'),
                                          ('n', fb.dyn(sr_n)), ('low', fb.dyn(sr_l)), ('pw', sr_pw),
                                          ('z', szid), ('zs', szs)])
    fb.op('JAlways', offset='end')
    fb.label('sr_fail')
    _throttle(fb, b, cx, 'sdfail', fac, 30, 'sr_done')
    fzs, fzid = _zone_log(fb, b, cx, sr_z)
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'fail'), ('why', 'starve'),
                                          ('z', fzid), ('zs', fzs)])
    fb.label('sr_done')
    fb.op('JTrue', cond=rsv, offset='end')  # reserved for the campaign
    fb.op('JTrue', cond=lk_only, offset='end')  # locked to an order (nd == 1); preserve lock when no cluster starves
    # foothold / step capture drop: `_village_leg` lowers the arrival floor from BC_VIL_ARR to SUP_RESERVE when a free
    # drop is held, so cast on our active FOOT_ANNEX zone once BC_SD_N+ non-mech armies are within BC_SD_R of it and
    # at least one is losing supply below BC_VIL_ARR (or <= SD_LOW of max supply)
    ftv = bks.active_foothold(fb, b, cx, fac, t, 'ft_end')
    ftz = b.call('ent.Entity.get_zone', ftv)
    fb.op('JNull', reg=ftz, offset='ft_end')
    fb.op('JEq', a=b.field(ftz, 'owner'), b=fac, offset='ft_end')
    ftx = b.call('haxe.ds.ObjectMap.get', sdz, fb.dyn(ftz))
    fb.op('JNull', reg=ftx, offset='ft_new')
    fb.op('SafeCast', dst=q, src=ftx)
    fb.op('JSGt', a=q, b=t, offset='ft_end')  # our drop already runs there
    fb.label('ft_new')
    # Save our last/only held MSupplyDrop for an active intervene:2 base-kill strike when nd > BC_DEEP_LOG_D,
    # no forward live Airfield <= BC_DEEP_AF_D exists, and either Phase >= 1 or P >= 0.7 * D (why=starve above
    # already rescues genuinely starving clusters).
    fb.op('JSGte', a=nd, b=b.const('i32', 2), offset='ft_sv_no')
    bks.plan_level_below(fb, b, cx, fac, 2, 'ft_sv_no')
    sv_bl = _bk_target(fb, b, cx, fac, 'ft_sv_no')
    sv_be = bks.camp_base(fb, b, cx, fac, sv_bl, 'ft_sv_no')
    sv_nd = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=sv_nd, fun=helpers['ndland'], arg0=fac, arg1=sv_be)
    fb.op('JSLte', a=sv_nd, b=b.const('f64', float(BC_DEEP_LOG_D)), offset='ft_sv_no')
    sv_pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(sv_be))
    fb.op('JNull', reg=sv_pv, offset='ft_sv_pd')
    sv_pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=sv_pi, src=sv_pv)
    fb.op('JSGte', a=sv_pi, b=b.const('i32', 1), offset='ft_sv_af')
    fb.label('ft_sv_pd')
    sv_pp = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.P_POST), fb.dyn(fac))
    fb.op('JNull', reg=sv_pp, offset='ft_sv_no')
    sv_p, sv_d = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sv_p, src=sv_pp)
    sv_dp = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=sv_dp, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.D_SHARED), fb.dyn(fac)))
    fb.op('JNotNull', reg=sv_dp, offset='ft_sv_dk')
    fb.op('Mov', dst=sv_dp, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.D_OWN), fb.dyn(fac)))
    fb.op('JNull', reg=sv_dp, offset='ft_sv_no')
    fb.label('ft_sv_dk')
    fb.op('SafeCast', dst=sv_d, src=sv_dp)
    fb.op('JSLte', a=sv_d, b=zero, offset='ft_sv_no')
    fb.op('Mul', dst=sv_d, a=sv_d, b=_ratio(fb, b, 0.7))
    fb.op('JSLt', a=sv_p, b=sv_d, offset='ft_sv_no')
    fb.label('ft_sv_af')
    sv_ga = cx.fn('ent.Faction.getAirfields')
    sv_gn = fb.reg(cx.code.types[sv_ga.type.value].definition.args[1].value)
    fb.op('Null', dst=sv_gn)
    sv_a0 = fb.reg(cx.code.types[sv_ga.type.value].definition.ret.value)
    fb.op('Call2', dst=sv_a0, fun=sv_ga.findex.value, arg0=fac, arg1=sv_gn)
    fb.op('JNull', reg=sv_a0, offset='ft_end')
    sv_as = b.call('hl.types.ArrayObj.copy', b.cast(fb.dyn(sv_a0), 'hl.types.ArrayObj'))
    fb.op('JSLt', a=b.field(sv_as, 'length'), b=b.const('i32', 2), offset='ft_end')
    sv_ai, sv_al = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    sv_an = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=sv_ai, src=zi)
    fb.op('Mov', dst=sv_al, src=zi)
    fb.op('Bool', dst=sv_an, value=False)
    b.loop_head('ft_afl')
    fb.op('JSGte', a=sv_ai, b=b.field(sv_as, 'length'), offset='ft_afd')
    sv_ae = b.as_a(b.call('hl.types.ArrayObj.getDyn', sv_as, sv_ai), 'ent.Entity', 'ft_afi')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', sv_ae), offset='ft_afi')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', sv_ae), b=fac, offset='ft_afi')
    fb.op('Incr', dst=sv_al)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', sv_ae, sv_be), b=b.const('f64', float(BC_DEEP_AF_D)), offset='ft_afi')
    fb.op('Bool', dst=sv_an, value=True)
    fb.label('ft_afi')
    fb.op('Incr', dst=sv_ai)
    fb.op('JAlways', offset='ft_afl')
    fb.label('ft_afd')
    fb.op('JSLt', a=sv_al, b=b.const('i32', 2), offset='ft_end')
    fb.op('JFalse', cond=sv_an, offset='ft_end')
    fb.label('ft_sv_no')
    # Pre-strike neutral foothold guard (Match #22 g3441 Mimbat): when PLAN_LEVEL >= 2, PHASE != 2,
    # and MDefenseSabotage is not started/held (so buying.py's Intel reserve blocks replacing a spent
    # Supply Drop), do not casually spend our only drop at BC_VIL_ARR (~40-45% supply) on a neutral
    # foothold — require genuine supply-death danger (supply share <= BC_SD_FOOT_RESCUE).
    ft_guard = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ft_guard, value=False)
    fb.op('JNotNull', reg=b.field(ftz, 'owner'), offset='ft_gn')  # enemy foothold: normal threshold
    bks.plan_level_below(fb, b, cx, fac, 2, 'ft_gn')
    ft_bl = _bk_target(fb, b, cx, fac, 'ft_gph')
    ft_be = bks.camp_base(fb, b, cx, fac, ft_bl, 'ft_gph')
    ft_pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(ft_be))
    fb.op('JNull', reg=ft_pv, offset='ft_gph')
    ft_pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ft_pi, src=ft_pv)
    fb.op('JEq', a=ft_pi, b=b.const('i32', 2), offset='ft_gn')  # Phase-2 strike: not pre-strike
    fb.label('ft_gph')
    ft_mm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=ft_mm, offset='ft_gy')
    mission_present(fb, b, cx, ft_mm, 'MDefenseSabotage', 'ft_gn')
    fb.label('ft_gy')
    fb.op('Bool', dst=ft_guard, value=True)
    fb.label('ft_gn')
    fmy, fmlen = _my_armies(fb, b, fac, 'ft_end')
    fn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fn, src=zi)
    fneed = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fneed, value=False)
    f_arr = _ratio(fb, b, BC_VIL_ARR)
    f_low = _ratio(fb, b, SD_LOW)
    f_resc = _ratio(fb, b, BC_SD_FOOT_RESCUE)
    fk = fb.reg(cx.t('i32'))
    fae = fb.reg(cx.t('ent.Entity'))
    fsu, fms, flr = (fb.reg(cx.t('f64')) for _ in range(3))
    fa = _army_loop(fb, b, fmy, fmlen, fk, 'fta', 'ftad')
    fb.op('JNotNull', reg=b.field(fa, 'harvestComponent'), offset='fta')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', fa), offset='fta')
    fb.op('Mov', dst=fms, src=b.call('ent.Army.get_maxSupply', fa))
    fb.op('JSLte', a=fms, b=zero, offset='fta')
    fb.op('Mov', dst=fae, src=fa)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', fae, ftv), b=b.const('f64', BC_SD_BASE_R), offset='fta')
    fb.op('Incr', dst=fn)
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', fa), offset='fta')
    fb.op('Mov', dst=fsu, src=b.call('ent.Army.get_supply', fa))
    fb.op('SDiv', dst=flr, a=fsu, b=fms)
    fb.op('JTrue', cond=ft_guard, offset='ft_gd')
    fb.op('JSLte', a=fsu, b=f_arr, offset='ft_lo')
    fb.op('JSGt', a=flr, b=f_low, offset='fta')
    fb.op('JAlways', offset='ft_lo')
    fb.label('ft_gd')
    fb.op('JSGt', a=flr, b=f_resc, offset='fta')
    fb.label('ft_lo')
    fb.op('Bool', dst=fneed, value=True)
    fb.op('JAlways', offset='fta')
    fb.label('ftad')
    fb.op('JFalse', cond=fneed, offset='ft_end')
    fb.op('JSLt', a=fn, b=b.const('i32', BC_SD_N), offset='ft_end')
    fb.op('Mov', dst=z, src=ftz)
    cast_drop('ft_fail')
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'cast'), ('why', 'foot'),
                                          ('tgt', ftv), ('n', fb.dyn(fn))])
    fb.op('JAlways', offset='end')
    fb.label('ft_fail')
    _throttle(fb, b, cx, 'sdftf', fac, 30, 'ft_end')
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'fail'), ('why', 'foot'), ('tgt', ftv)])
    fb.label('ft_end')
    my, mlen = _my_armies(fb, b, fac, 'end')
    best, p, ld, bsup, bld = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=best, src=zero)
    ba = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=ba)
    bz = fb.reg(cx.t('ent.Zone'))
    fb.op('Null', dst=bz)
    sup = fb.reg(cx.t('f64'))
    emerg, eland = _ratio(fb, b, SD_EMERG), b.const('f64', SD_EMERG_LAND)
    win = _ratio(fb, b, SD_WIN)
    no_army = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=no_army)
    a = _army_loop(fb, b, my, mlen, j, 'ea', 'eadone')
    fb.op('Mov', dst=ae, src=a)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='ea')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', a), offset='ea')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', a), b=zero, offset='ea')
    fb.op('Mov', dst=sup, src=b.call('ent.Army.get_supply', a))
    _low(a, 'ea')
    fb.op('Call2', dst=ld, fun=land, arg0=fac, arg1=ae)
    fb.op('JSLt', a=ld, b=eland, offset='ea')
    sok = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=sok, fun=supok, arg0=a, arg1=ld, arg2=one_f)
    fb.op('JTrue', cond=sok, offset='ea')  # can still walk home
    za = b.call('ent.Entity.get_zone', ae)
    fb.op('JNull', reg=za, offset='ea')
    fb.op('JEq', a=b.field(za, 'owner'), b=fac, offset='ea')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='efight')
    fb.op('JTrue', cond=b.call('ent.Unit.isMoving', a), offset='ea')  # walking out: a drop here is wasted
    fb.op('JSGte', a=sup, b=emerg, offset='ea')  # standing: only near empty
    fb.op('JAlways', offset='estay')
    # fighting (a relief at our occupation, a long field fight): as soon as it is short, if our side holds; the drop
    # stops the drain, so `short` (Army.isLosingSupply) clears and no recall / supply penalty pulls it out
    fb.label('efight')
    fb.op('JTrue', cond=b.call('ent.Unit.isMoving', a), offset='ea')  # a chase leaves the zone: wasted there
    # our side holds: the battle forecast at the army (the shared measure, rules/forecast.py; was aimod_own vs
    # aimod_threat within LOCAL) over SD_FC_T >= SD_WIN
    sfa = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sfa, value=True)
    sna = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=sna)
    fb.op('CallN', dst=q, fun=helpers['forecast'], args=[fac, ae, b.const('f64', SD_FC_T), sfa, sna])
    fb.op('JSLt', a=q, b=win, offset='ea')  # losing: the fight retreat decides
    fb.label('estay')
    exp = b.call('haxe.ds.ObjectMap.get', sdz, fb.dyn(za))
    fb.op('JNull', reg=exp, offset='enew')
    fb.op('SafeCast', dst=q, src=exp)
    fb.op('JSGt', a=q, b=t, offset='ea')  # our drop already there
    fb.label('enew')
    fb.op('Call1', dst=p, fun=pw, arg0=a)
    fb.op('JSLte', a=p, b=best, offset='ea')
    fb.op('Mov', dst=best, src=p)
    fb.op('Mov', dst=ba, src=ae)
    fb.op('Mov', dst=bz, src=za)
    fb.op('Mov', dst=bsup, src=sup)
    fb.op('Mov', dst=bld, src=ld)
    fb.op('JAlways', offset='ea')
    fb.label('eadone')
    fb.op('JNull', reg=ba, offset='free')
    fb.op('Mov', dst=z, src=bz)
    cast_drop('e_fail')
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'cast'), ('why', 'emerg'), ('a', ba),
                                          ('sup', bsup), ('land', bld), ('pw', best)])
    fb.op('JAlways', offset='end')
    fb.label('e_fail')
    _throttle(fb, b, cx, 'sdfail', fac, 30, 'free')
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(fac, 'kind')), ('act', 'fail'), ('why', 'emerg'), ('a', ba)])
    # a free drop: raids may count on it (aimod_raidsup)
    fb.label('free')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', lk, fb.dyn(fac)), offset='end')  # a 2nd drop: emergencies only
    b.call('haxe.ds.ObjectMap.set', free, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset='end')
    fb.label('nodrop')  # used or never bought: no lock may outlive it (it would block the next drop's trip)
    b.call('haxe.ds.ObjectMap.remove', lk, fb.dyn(fac))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def build_sdrop_trip(cx, helpers, new_ids):
    """Wrap the supply read of vanilla's siege supply check (see module doc)."""
    est = cx.fn('logic.ai.AIOrders.estimateSupplyCost').findex.value
    gs = cx.fn('ent.Army.get_supply')
    floats = cx.code.floats

    def fval(op):
        try:
            return floats[op.df['ptr'].value].value
        except Exception:
            return None

    sites = []
    for f in cx.code.functions:
        if not any(op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == est
                   for op in f.ops):
            continue
        for n, op in enumerate(f.ops):
            if op.op != 'Call1' or op.df['fun'].value != gs.findex.value:
                continue
            dst = op.df['dst'].value
            nxt = f.ops[n + 1:n + 6]
            k = [x for x in nxt if x.op == 'Float' and fval(x) is not None and abs(fval(x) - SD_VAN_K) < 1e-9]
            if k and any(x.op == 'Mul' and dst in (x.df['a'].value, x.df['b'].value) for x in nxt):
                sites.append(op)
    if len(sites) != 1:
        raise ValueError(f'sdrop-trip: expected 1 supply x {SD_VAN_K} read next to estimateSupplyCost, found {len(sites)}')
    fb = FB(cx, [cx.t('ent.Army')], cx.t('f64'))
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=res, fun=gs.findex.value, arg0=0)  # vanilla, outside any trap
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', 0), offset='end')  # the drop feeds non-mech units only
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=0)
    own = b.call('ent.Entity.get_owner', ae)
    fb.op('JNull', reg=own, offset='end')
    vanilla_gate(fb, b, own, 'end')  # rules/vgate.py: a vanilla faction keeps vanilla's supply read
    lk, free = _global_map(fb, b, cx, bks.DROP_LOCK), _global_map(fb, b, cx, bks.DROP_FREE)
    ordr = fb.reg(cx.t('logic.ai.AIOrder'))
    _order_of(fb, b, cx, own, ae, ordr, 'end')  # the order being checked (Unit.aiOrder is never maintained)
    cur = b.call('haxe.ds.ObjectMap.get', lk, fb.dyn(own))
    fb.op('JNull', reg=cur, offset='chkfree')
    fb.op('JNull', reg=ordr, offset='end')
    fb.op('JEq', a=b.cast(cur, 'logic.ai.AIOrder'), b=ordr, offset='verify')  # another army of the locked trip
    fb.op('JAlways', offset='end')  # the drop is locked to another task
    fb.label('chkfree')
    seen = b.call('haxe.ds.ObjectMap.get', free, fb.dyn(own))
    fb.op('JNull', reg=seen, offset='end')
    ts = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ts, src=seen)
    fb.op('Sub', dst=ts, a=b.field(_state(fb, b, cx), 'time'), b=ts)
    fb.op('JSGt', a=ts, b=b.const('f64', SD_FRESH), offset='end')
    # a trip beyond vanilla's own reach needs it; a near order only when its plain read fails (below)
    fb.op('JNull', reg=ordr, offset='end')
    tz = b.call('ent.Entity.get_zone', b.call('logic.ai.AIOrder.getTarget', ordr))
    fb.op('JNull', reg=tz, offset='end')
    _small_neutral_pillage(fb, b, cx, own, ordr, tz, 'end', SD_LOCK_PIL_MIN)
    mil = b.field(b.field(own, 'aiController'), 'aiMilitary')
    fb.op('JNull', reg=mil, offset='end')
    gd = cx.fn('ent.Zone.getDistanceToPlayerTerritory')
    gdt = [x.value for x in cx.code.types[gd.type.value].definition.args]
    pf, tr = fb.reg(gdt[1]), fb.reg(gdt[2])
    fb.op('Mov', dst=pf, src=own)
    _box_true(fb, cx, tr)  # considerAirfields is Null<Bool>: box it (a raw Bool there threw in the trap)
    zd = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=zd, fun=gd.findex.value, arg0=tz, arg1=pf, arg2=tr)
    fb.op('JSGt', a=zd, b=b.field(mil, 'maxSupplyDistZones'), offset='tr_far')
    # a near order (killplan 065454: Fremen at max supply 105, net water 11, every enemy village 143+ off its land, 17 armies and a
    # ready drop idle for 1200 s) needs the drop exactly when the shared check says its plain read fails: aimod_vsup is the plain
    # verdict for a near target (the lift counts only beyond vanilla's reach); `aimod_vsupd` (the launch filters) credits the same lift
    nte = b.call('logic.ai.AIOrder.getTarget', ordr)
    fb.op('JNull', reg=nte, offset='end')
    nok = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=nok, fun=helpers['vsup'], arg0=own, arg1=0, arg2=nte)
    fb.op('JTrue', cond=nok, offset='end')
    fb.label('tr_far')
    # denial reading (step 2's filter, bkstate `denial_need`): while our foothold capture is bound by Authority and the base
    # is out of reach, a new trip lock only on the leader's village or our foothold capture; a neutral trip keeps vanilla's
    # read and the drop stays free for the raid / the campaign
    bks.denial_need(fb, b, cx, own, 'tr_dn')
    dnl = _bk_target(fb, b, cx, own, 'tr_dn')
    fb.op('JEq', a=b.field(tz, 'owner'), b=dnl, offset='tr_dn')
    fb.op('JEq', a=fb.dyn(b.call('logic.ai.AIOrder.getTarget', ordr)),
          b=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(own)), offset='tr_dn')
    fb.op('JAlways', offset='end')
    fb.label('tr_dn')
    # active foothold / step capture: same filter as step 2 so unrelated neutral trips don't steal the free drop
    tft = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tft, src=b.field(_state(fb, b, cx), 'time'))
    tfv = bks.active_foothold(fb, b, cx, own, tft, 'tr_fa')
    fb.op('JEq', a=fb.dyn(b.call('logic.ai.AIOrder.getTarget', ordr)), b=fb.dyn(tfv), offset='tr_fa')
    tfl = _bk_target(fb, b, cx, own, 'tr_fa2')
    fb.op('JEq', a=b.field(tz, 'owner'), b=tfl, offset='tr_fa')
    fb.label('tr_fa2')
    fb.op('JAlways', offset='end')
    fb.label('tr_fa')
    # Expiry or a slot cancellation can take the drop between passes, even from a locked trip.
    fb.label('verify')
    _ready_drops(fb, b, cx, own, 'gone')
    fb.op('JNotNull', reg=cur, offset='bypass')
    b.call('haxe.ds.ObjectMap.remove', free, fb.dyn(own))  # one drop, one trip
    b.call('haxe.ds.ObjectMap.set', lk, fb.dyn(own), fb.dyn(ordr))
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(own, 'kind')), ('act', 'lock'), ('why', 'trip'), ('a', ae),
                                          ('tgt', b.call('logic.ai.AIOrder.getTarget', ordr)), ('sup', res)])
    fb.label('bypass')
    q = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=q, a=res, b=_ratio(fb, b, SUP_RESERVE))
    fb.op('SDiv', dst=q, a=q, b=_ratio(fb, b, SD_VAN_K))
    fb.op('JSLte', a=q, b=res, offset='end')  # never less than vanilla's own read
    fb.op('Mov', dst=res, src=q)
    fb.op('JAlways', offset='end')
    fb.label('gone')
    b.call('haxe.ds.ObjectMap.remove', free, fb.dyn(own))
    b.call('haxe.ds.ObjectMap.remove', lk, fb.dyn(own))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    for op in sites:
        op.df['fun'].value = w
    return {'sdrop-trip': len(sites)}


def build_sdrop_buy(cx, helpers, new_ids):
    """Wrap checkMissions' $HScoring.spyingMissions call: while we hold or prepare an unlocked Supply Drop, the score map
    loses MSupplyDrop (vanilla buys by a weighted random pick among the top scores with only a short per-mission
    cooldown: weighted 5 for every AI type and most ops 0, it could fill every operation slot with drops). One more
    may be bought while the held one is locked to a task (emergencies keep a drop). Log `sdrop` act nobuy (120 s)."""
    orig = cx.fn('logic.ai.$HScoring.spyingMissions')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 2 or args[1] != cx.t('ent.Faction') or ft.ret.value != cx.t('haxe.ds.StringMap'):
        raise ValueError('sdrop-buy: spyingMissions(missions, faction) -> StringMap expected')
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Call2', dst=res, fun=orig.findex.value, arg0=0, arg1=1)  # vanilla, outside any trap
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')
    fb.op('JNull', reg=1, offset='end')
    vanilla_gate(fb, b, 1, 'end')  # rules/vgate.py: a vanilla faction buys what vanilla scored
    ops_scores(fb, b, cx, res, 1)  # rules/opsbrain/loadouts.py: loadout rank scores
    mm = b.call('ent.Faction.get_missionManager', 1)
    fb.op('JNull', reg=mm, offset='end')
    n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    sdop = fb.dyn(fb.string(SD_OP))
    for k, getter in enumerate(('getStartedMissions', 'getCompleteMissions')):
        gf = cx.fn('logic.faction.MissionManager.' + getter)
        fn_ = fb.reg(cx.code.types[gf.type.value].definition.args[1].value)
        fb.op('Null', dst=fn_)
        lst = b.call('logic.faction.MissionManager.' + getter, mm, fn_)
        nxt = f'bl{k}d'
        fb.op('JNull', reg=lst, offset=nxt)
        i = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=i, src=b.const('i32', 0))
        b.loop_head(f'bl{k}')
        fb.op('JSGte', a=i, b=b.field(lst, 'length'), offset=nxt)
        m = b.cast(b.call('hl.types.ArrayObj.getDyn', lst, i), 'logic.faction.Mission')
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=m, offset=f'bl{k}')
        mid = b.field(m, 'id')
        fb.op('JNull', reg=mid, offset=f'bl{k}')
        fb.op('JNotEq', a=b.call('String.__compare', mid, sdop), b=b.const('i32', 0), offset=f'bl{k}')
        fb.op('JTrue', cond=b.field(m, 'hasBeenUsed'), offset=f'bl{k}')
        fb.op('Incr', dst=n)
        fb.op('JAlways', offset=f'bl{k}')
        fb.label(nxt)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_LOCK), fb.dyn(1)), offset='nolk')
    fb.op('Sub', dst=n, a=n, b=b.const('i32', 1))  # the locked one is spoken for
    fb.label('nolk')
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='end')
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.remove', res, fb.string(SD_OP)), offset='end')
    _throttle(fb, b, cx, 'sdnobuy', 1, 120, 'end')
    _log_ev(fb, b, cx, helpers, 'sdrop', [('f', fb.get(1, 'kind')), ('act', 'nobuy'), ('n', n)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    caller = cx.fn('logic.ai.Spying.checkMissions')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'sdrop-buy: expected 1 spyingMissions call in checkMissions, found {len(sites)}')
    for op in sites:
        op.df['fun'].value = w
    return {'sdrop-buy': len(sites)}
