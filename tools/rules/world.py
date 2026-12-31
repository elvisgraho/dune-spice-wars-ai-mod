"""World model queries every rule reads (AI-POLICY §3): power, threat (at-war armies + neutral raiders targeting
us), neutral raiders, terrain, own power, free armies, our land, supply budget, turret cover, siege state,
defensive posture. Each builder appends one function and returns its findex."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_split, _claimed, _bk_target
from rules import bkstate as bks
from rules.intel import _ghost, _seen_map
from rules.objectivechain import chain_direct

ASSASSIN_KINDS = ('Assassin', 'Assassin_Resolution', 'Assassin_Conquest')


def _is_assassin(fb, b, cx, army, yes):
    """Jump to `yes` when `army` carries `Assassin_Trait` or has an Assassin unit kind."""
    no = _uid('nasn')
    _has_trait(fb, b, cx, army, 'Assassin_Trait', yes)
    kd = b.field(army, 'kind')
    fb.op('JNull', reg=kd, offset=no)
    zi = b.const('i32', 0)
    for nm in ASSASSIN_KINDS:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(nm))), b=zi, offset=yes)
    fb.label(no)


def build_pw(cx):
    """aimod_pw(army) -> its power (HPowerScore.singlePowerScore of its unitCombatStats), the same value for every caller
    at one game time: the sighting pass (INTEL_T 1 s) and every threat query ask it for the same armies from all seven
    factions in one frame, and it is the costliest call of each. Map `pwc` holds the powers read at the stamp it keeps
    under the State; a new game time empties it. A null army goes to vanilla's call as before (its error reaches the
    caller's trap)."""
    fb = FB(cx, [cx.t('ent.Unit')], cx.t('f64'))
    b = B(fb)
    r = fb.reg(cx.t('f64'))
    fb.op('JNull', reg=0, offset='calc')
    st = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    m = _global_map(fb, b, cx, 'pwc')
    sv = b.call('haxe.ds.ObjectMap.get', m, fb.dyn(st))
    fb.op('JNull', reg=sv, offset='reset')
    ts = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ts, src=sv)
    fb.op('JEq', a=ts, b=t, offset='look')
    fb.label('reset')
    b.call('haxe.ds.ObjectMap.clear', m)
    b.call('haxe.ds.ObjectMap.set', m, fb.dyn(st), fb.dyn(t))
    fb.label('look')
    v = b.call('haxe.ds.ObjectMap.get', m, fb.dyn(0))
    fb.op('JNull', reg=v, offset='fill')
    fb.op('SafeCast', dst=r, src=v)
    fb.op('Ret', ret=r)
    fb.label('fill')
    fb.op('Mov', dst=r, src=b.call('$HPowerScore.singlePowerScore', b.call('$HCombatStats.unitCombatStats', 0)))
    zero = b.const('f64', 0)
    fb.op('JSGt', a=r, b=zero, offset='store')
    fb.op('JTrue', cond=b.call('ent.Unit.isFrigate', 0), offset='proxy')
    fb.op('JFalse', cond=b.call('ent.Unit.isShip', 0), offset='store')
    fb.label('proxy')
    ml = b.call('ent.Entity.get_maxLife', 0)
    fb.op('JSLte', a=ml, b=zero, offset='store')
    lr = b.call('ent.Entity.get_lifeRatio', 0)
    fb.op('JSLte', a=lr, b=zero, offset='store')
    arm = b.call('ent.Entity.get_armor', 0)
    fb.op('JSGte', a=arm, b=zero, offset='arm_ok')
    fb.op('Mov', dst=arm, src=zero)
    fb.label('arm_ok')
    k = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=k, a=arm, b=b.const('f64', 0.1))
    fb.op('Add', dst=k, a=k, b=b.const('f64', 1.0))
    fb.op('Mul', dst=k, a=k, b=b.const('f64', 60.0))
    fb.op('Mul', dst=r, a=ml, b=lr)
    fb.op('Mul', dst=r, a=r, b=k)
    fb.label('store')
    b.call('haxe.ds.ObjectMap.set', m, fb.dyn(0), fb.dyn(r))
    fb.op('Ret', ret=r)
    fb.label('calc')
    fb.op('Mov', dst=r, src=b.call('$HPowerScore.singlePowerScore', b.call('$HCombatStats.unitCombatStats', 0)))
    fb.op('Ret', ret=r)
    return fb.build()


def _raider_vs(fb, b, x, fac, yes, no):
    """Jump to `yes` if army x (owner null) is a neutral raider whose raid targets fac (Raid.targetFaction; the
    raid's own hostility test, Raid.isHostileWith), to `no` otherwise (not a raider, or raiding someone else)."""
    rd = b.field(x, 'raid')
    fb.op('JNull', reg=rd, offset=no)
    fb.op('JEq', a=b.field(rd, 'targetFaction'), b=fac, offset=yes)
    fb.op('JAlways', offset=no)


def _approaching(fb, b, cx, x, p, d, skip, r=None, *, require_path=False):
    """Fall through if mover x heads towards entity p (its path ends nearer to p than x is now, or no path is
    known); jump to `skip` if it is moving elsewhere (e.g. milling around its own base). With r (a register): its
    path must also end within r of p, i.e. it arrives: Atreides' Patrol / Resupply shuffles at Gun-dah ended
    ~90-100 from Smugglers' Annarekh, read as an attack within FLEE_R, and the rally pulled Smugglers' hunters home
    (22:02-22:28). With require_path, unknown movement cannot be used as evidence of support."""
    pe = b.call('ent.MobileEntity.getCurrentPathEnd', x)
    ok = f'appr{len(fb.ops)}'
    fb.op('JNull', reg=pe, offset=skip if require_path else ok)
    dx, dy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dx, a=b.field(pe, 'x'), b=b.field(p, 'posx'))
    fb.op('Sub', dst=dy, a=b.field(pe, 'y'), b=b.field(p, 'posy'))
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('Mul', dst=dy, a=d, b=d)
    fb.op('JSGte', a=dx, b=dy, offset=skip)
    if r is not None:
        fb.op('Mul', dst=dy, a=r, b=r)
        fb.op('JSGt', a=dx, b=dy, offset=skip)
    fb.label(ok)


def partner_support(fb, b, cx, observer, army, target, owner, distance, skip):
    """For a visible partner, require local engagement, a nearby screen or a path into the fight."""
    u = _uid('support')
    radius = b.const('f64', ENGAGE_R)
    fighting = b.call('ent.Entity.getFightingTarget', army)
    fb.op('JNull', reg=fighting, offset=u + 'free')
    fb.op('JEq', a=fighting, b=target, offset=u + 'ok')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', fighting, observer), offset=skip)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', fighting), b=owner, offset=skip)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', fighting, target), b=radius, offset=skip)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'free')
    fb.op('JNotNull', reg=b.field(army, 'occupiedStructure'), offset=skip)
    fb.op('JTrue', cond=b.call('ent.Unit.isMoving', army), offset=u + 'moving')
    fb.op('JSGt', a=distance, b=radius, offset=skip)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'moving')
    _approaching(fb, b, cx, army, target, distance, skip, r=radius, require_path=True)
    fb.label(u + 'ok')


def build_threat(cx, pw, horizon_s=HORIZON, stats=False, prey=False, discount=True, arrive=False, rival_local=False,
                 factions_only=False):
    """aimod_threat(fac, p, r) -> power of the armies hostile to fac within r of p, or heading there and able to
    arrive within horizon_s (a mover whose path ends farther from p than it is now doesn't count; arrive=True: nor one
    whose path ends outside r, for the rally, see _approaching). Hostile = owned
    by a faction at war with fac, or a neutral raider (Army.raid: rebels, Fremen raids, marauders, ...) whose raid
    targets fac.
    factions_only=True: exclude neutral raids when checking whether a home alarm needs campaign troops.
    stats=True: aimod_threat_stats(fac, p, r, skip, res, zone), same armies minus those owned by `skip`, each also
    pushed into res as unitSimulatedCombatStats(army, zone) (for vanilla power reports).
    (reach=R, aimod_react, was deleted 2026-10-24: sizing reads the battle forecast's their side, common._fc_theirs.)
    prey=True: aimod_hthreat(fac, p, r, pf, dn), the hunt measure around prey faction pf. Against raiders (pf null)
    a visible enemy faction outside r must have a path into the fight. Against a faction, count pf's
    armies as above; a third party at war with pf is skipped (it fights the prey too); one allied / at peace with pf
    counts within max(r, dn + ALLY_WIN), dn = our nearest army's distance (it arrives before we finish the kill).
    The same faction and range rules apply to sightings, allowing for movement since last seen.
    rival_local=True (prey mode, aimod_dthreat: the siege forecast's measure at a village its owner pf defends): the prey's
    rival is no defender and does not come to pf's aid, but it is at war with us too and fights whoever stands next to it:
    its armies count only within LOCAL of p (a Harkonnen stack 500 away from Atreides' Hay-ur read as Atreides' defence
    against Smugglers, match 140258), not skipped as in the hunt.
    discount=False (heal / retreat / strand safety: where an army rests, it is still there when the capture ends or
    the stack walks in): no BUSY_W / OCC_W / OUT_W, every army at full power (Atreides retreated at 0 supply to
    Ars-sud 92 from 4 Fremen armies annexing Sindalus, counted at 25%, and lost 180k there)."""
    extra = [cx.t('ent.Faction'), cx.t('hl.types.ArrayObj'), cx.t('ent.Zone')] if stats else []
    if prey:
        extra = [cx.t('ent.Faction'), cx.t('f64')]
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')] + extra, cx.t('f64'))
    b = B(fb)
    from rules import cost  # lazy: rules.cost imports the log helpers of rules.common
    t0 = cost.start(fb, cx)
    tot = b.const('f64', 0)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    state = _state(fb, b, cx)
    armies = b.field(state, 'armies')
    alen = b.field(armies, 'length')
    horizon, zero = b.const('f64', horizon_s), b.const('f64', 0)
    i = fb.reg(cx.t('i32'))
    d, eta, p = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    ref_t = cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value
    noref = fb.reg(ref_t)
    fb.op('Null', dst=noref)
    # fog of war (rules/intel.py): unseen armies count from fac's sightings only
    mp = _seen_map(fb, b, cx, 0)
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(state, 'time'))
    qx, qy = b.field(1, 'posx'), b.field(1, 'posy')
    # Hoist loop-invariant properties of query entity `1` and single-call 1-entry war memo (no cross-call state)
    lxo = fb.reg(cx.t('ent.Faction'))
    lwar = fb.reg(cx.t('bool'))
    fb.op('Null', dst=lxo)
    fb.op('Bool', dst=lwar, value=False)
    if discount:
        p_ours = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=p_ours, value=False)
        qz0 = b.call('ent.Entity.get_zone', 1)
        po_d = _uid('pod')
        fb.op('JNull', reg=qz0, offset=po_d)
        fb.op('JNotEq', a=b.field(qz0, 'owner'), b=0, offset=po_d)
        fb.op('Bool', dst=p_ours, value=True)
        fb.label(po_d)
        psg = fb.get(1, 'siege')
        p_own = fb.reg(cx.t('ent.Faction'))
        fb.op('Null', dst=p_own)
        ps_d = _uid('psd')
        fb.op('JNull', reg=psg, offset=ps_d)
        fb.op('Mov', dst=p_own, src=b.call('ent.Entity.get_owner', 1))
        fb.label(ps_d)

    if prey:
        win = fb.reg(cx.t('f64'))
        fb.op('Add', dst=win, a=4, b=b.const('f64', ALLY_WIN))
        fb.op('JSGte', a=win, b=2, offset='winok')
        fb.op('Mov', dst=win, src=2)
        fb.label('winok')
        lpxo = fb.reg(cx.t('ent.Faction'))
        lpwar = fb.reg(cx.t('bool'))
        fb.op('Null', dst=lpxo)
        fb.op('Bool', dst=lpwar, value=False)

    def ghost(live, radius=2):
        gp = _ghost(fb, b, cx, 0, mp, now, x, live, 'loop', qx, qy, radius, busy=discount)
        fb.op('Add', dst=tot, a=tot, b=gp)
        if stats:
            fb.op('JNull', reg=4, offset='loop')
            fb.op('JNull', reg=5, offset='loop')
            b.call('hl.types.ArrayObj.push', 4, fb.dyn(b.call('$HCombatStats.unitSimulatedCombatStats', x, 5)))
        fb.op('JAlways', offset='loop')

    x = _army_loop(fb, b, armies, alen, i, 'loop', 'done', transported=True)  # riders: by memory (_ghost)
    xo = b.call('ent.Entity.get_owner', x)
    if factions_only:
        fb.op('JNull', reg=xo, offset='loop')
    else:
        fb.op('JNotNull', reg=xo, offset='owned')
        _raider_vs(fb, b, x, 0, 'rvis', 'loop')
        fb.label('rvis')
        ghost('near')
        fb.label('owned')
    fb.op('JEq', a=xo, b=0, offset='loop')
    war_chk, war_ok = _uid('wc'), _uid('wo')
    fb.op('JNotEq', a=xo, b=lxo, offset=war_chk)
    fb.op('JTrue', cond=lwar, offset=war_ok)
    fb.op('JAlways', offset='loop')
    fb.label(war_chk)
    fb.op('Mov', dst=lxo, src=xo)
    fb.op('Mov', dst=lwar, src=b.call('logic.state.State.areAtWar', state, 0, xo))
    fb.op('JFalse', cond=lwar, offset='loop')
    fb.label(war_ok)
    if stats:
        fb.op('JEq', a=xo, b=3, offset='loop')
    # Decide whose reinforcements these are before _ghost can add their remembered power.
    radius = 2
    if prey:
        radius, third = fb.reg(cx.t('f64')), fb.reg(cx.t('bool'))
        fb.op('Mov', dst=radius, src=2)
        fb.op('Bool', dst=third, value=False)
        fb.op('JNull', reg=3, offset='range_ready')
        fb.op('JEq', a=xo, b=3, offset='range_ready')  # the prey's own armies
        pw_ok = _uid('pwo')
        fb.op('JEq', a=xo, b=lpxo, offset=pw_ok)
        fb.op('Mov', dst=lpxo, src=xo)
        fb.op('Mov', dst=lpwar, src=b.call('logic.state.State.areAtWar', state, 3, xo))
        fb.label(pw_ok)
        if rival_local:
            fb.op('JFalse', cond=lpwar, offset='notrival')  # the prey's rival:
            fb.op('Mov', dst=radius, src=b.const('f64', LOCAL))  # not a defender, in the fight only where it stands (sightings
            fb.op('Bool', dst=third, value=True)  # and live armies by the third-party range test below, fog-aware like the rest)
            fb.op('JAlways', offset='range_ready')
            fb.label('notrival')
        else:
            fb.op('JTrue', cond=lpwar, offset='loop')  # the prey's rival
        fb.op('Mov', dst=radius, src=win)
        fb.op('Bool', dst=third, value=True)
        fb.label('range_ready')
    ghost('olive', radius)
    fb.label('olive')
    if prey:
        fb.op('JFalse', cond=third, offset='near')
        fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', x, 1))
        fb.op('JSLte', a=d, b=radius, offset='count')
        fb.op('JAlways', offset='loop')
    fb.label('near')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', x, 1))
    fb.op('JSLte', a=d, b=2, offset='count')
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', x), offset='loop')
    spd = b.call('ent.Unit.getSpeed', x, noref)
    fb.op('JSLte', a=spd, b=zero, offset='loop')
    fb.op('Sub', dst=eta, a=d, b=2)
    fb.op('SDiv', dst=eta, a=eta, b=spd)
    fb.op('JSGt', a=eta, b=horizon, offset='loop')
    if prey and not rival_local:
        # A nearby army moving around another objective can briefly head our way.
        # Require a route into the fight before it can deter relief against a raid.
        fb.op('JNotNull', reg=3, offset='ordinary_move')
        fb.op('JNull', reg=xo, offset='ordinary_move')
        _approaching(fb, b, cx, x, 1, d, 'loop', r=2, require_path=True)
        fb.op('JAlways', offset='count')
        fb.label('ordinary_move')
    _approaching(fb, b, cx, x, 1, d, 'loop', r=2 if arrive else None)
    fb.label('count')
    if not discount:
        fb.op('Call1', dst=p, fun=pw, arg0=x)
        fb.op('Add', dst=tot, a=tot, b=p)
        if stats:
            fb.op('JNull', reg=4, offset='loop')
            fb.op('JNull', reg=5, offset='loop')
            st = b.call('$HCombatStats.unitSimulatedCombatStats', x, 5)
            b.call('hl.types.ArrayObj.push', 4, fb.dyn(st))
        fb.op('JAlways', offset='loop')
    else:
        # busy capturing a structure away from p (> BUSY_R): counts BUSY_W, not pushed as stats; at its own capture
        # (a contest, a hunt on it) full (Atreides held every defender in `rally` at Qal-nit for 12 Fremen armies
        # occupying Halnah 133-157 away, and let neutral attackers hit Qal-nit)
        full = _uid('full')
        occ = b.field(x, 'occupiedStructure')
        fb.op('JNull', reg=occ, offset=full)
        oe = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=oe, src=occ)
        fb.op('JEq', a=b.call('ent.Entity.get_owner', oe), b=xo, offset=full)  # resting home
        fb.op('JSLte', a=b.call('ent.Entity.getDistTo', oe, 1), b=b.const('f64', BUSY_R), offset=full)
        # p is a structure of the army's own faction (we attack its village): its Defense outranks the capture, it
        # comes at full strength (Smugglers raided Aidval next to Fremen's Annex of Gur-Al'lulah, counted at OCC_W)
        fb.op('JNull', reg=xo, offset=full + 'o')
        fb.op('JNull', reg=psg, offset=full + 'o')  # p a structure (a hunted army gets no Defense)
        fb.op('JEq', a=p_own, b=xo, offset=full)
        fb.label(full + 'o')
        fb.op('Call1', dst=p, fun=pw, arg0=x)
        # defending (p on our land): BUSY_W; an offensive (p off our land: hunt / raid / press target): OCC_W, the
        # break-off weight, so a busy stack next door still deters attacks on it
        bw = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=bw, src=_ratio(fb, b, OCC_W))
        fb.op('JFalse', cond=p_ours, offset=full + 'w')
        fb.op('Mov', dst=bw, src=_ratio(fb, b, BUSY_W))
        fb.label(full + 'w')
        fb.op('Mul', dst=p, a=p, b=bw)
        fb.op('Add', dst=tot, a=tot, b=p)
        fb.op('JAlways', offset='loop')
        fb.label(full)
        fb.op('Call1', dst=p, fun=pw, arg0=x)
        # p on our land, the army off it and not moving: OUT_W (it has to walk in first; Atreides should defend inside
        # their land while Fremen stand liberating outside it)
        inl = _uid('inl')
        fb.op('JFalse', cond=p_ours, offset=inl)
        xz = b.call('ent.Entity.get_zone', x)
        fb.op('JNull', reg=xz, offset=inl)
        fb.op('JEq', a=b.field(xz, 'owner'), b=0, offset=inl)
        fb.op('JTrue', cond=b.call('ent.Unit.isMoving', x), offset=inl)
        fb.op('JSLte', a=d, b=b.const('f64', OUT_R), offset=inl)  # at the border
        fb.op('Mul', dst=p, a=p, b=_ratio(fb, b, OUT_W))
        fb.label(inl)
        fb.op('Add', dst=tot, a=tot, b=p)
        if stats:
            fb.op('JNull', reg=4, offset='loop')
            fb.op('JNull', reg=5, offset='loop')
            st = b.call('$HCombatStats.unitSimulatedCombatStats', x, 5)
            b.call('hl.types.ArrayObj.push', 4, fb.dyn(st))
        fb.op('JAlways', offset='loop')
    fb.label('done')
    fb.label('end')
    cost.stop(fb, b, cx, 'hook.threat_stats' if stats else 'hook.hthreat' if prey and not rival_local else 'hook.dthreat' if prey else 'hook.threat' if discount else 'hook.threat_heal', t0)
    fb.op('Ret', ret=tot)
    return fb.build()


def build_neutral(cx, pw):
    """aimod_neutral(fac, p, r) -> power of the neutral raiders within r of p that aimod_threat doesn't count
    (raiding someone else: they never auto-engage us and we never auto-engage them, `Entity.canAutoFightWith` skips
    a raid army whose targetFaction is not the engager's owner; they fight only where we attack them or at the
    village they occupy). So only those within NEUTRAL_AT of p count, whatever r the caller passes (O-waz 2026-10-27:
    230k of renegades 110 away, bound elsewhere, cancelled a Liberate)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')], cx.t('f64'))
    b = B(fb)
    tot = b.const('f64', 0)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JSLte', a=2, b=b.const('f64', NEUTRAL_AT), offset='rok')
    fb.op('Mov', dst=2, src=b.const('f64', NEUTRAL_AT))
    fb.label('rok')
    armies = b.field(_state(fb, b, cx), 'armies')
    alen = b.field(armies, 'length')
    i = fb.reg(cx.t('i32'))
    p = fb.reg(cx.t('f64'))
    mp = _seen_map(fb, b, cx, 0)
    now = b.field(_state(fb, b, cx), 'time')
    qx, qy = b.field(1, 'posx'), b.field(1, 'posy')
    x = _army_loop(fb, b, armies, alen, i, 'loop', 'end', transported=True)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', x), offset='loop')
    fb.op('JNull', reg=b.field(x, 'raid'), offset='loop')
    _raider_vs(fb, b, x, 0, 'loop', 'other')
    fb.label('other')
    gp = _ghost(fb, b, cx, 0, mp, now, x, 'nlive', 'loop', qx, qy, 2)  # fog: unseen raiders from memory
    fb.op('Add', dst=tot, a=tot, b=gp)
    fb.op('JAlways', offset='loop')
    fb.label('nlive')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, 1), b=2, offset='loop')
    fb.op('Call1', dst=p, fun=pw, arg0=x)
    fb.op('Add', dst=tot, a=tot, b=p)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    fb.op('Ret', ret=tot)
    return fb.build()


def build_terrain(cx):
    """aimod_terrain(fac, zone) -> OWN_T on our zone, ENEMY_T on the zone of a faction at war with us, else 1;
    off our zone also x max(DECAY_FLOOR, 1 - rate x DECAY_DAYS) in a region that drains ground life (DECAY_ZONES by
    Zone.kind: Acid Lakes, The Desolation; on our zone we heal at our structures). Multiplies a power ratio (ours /
    theirs) before comparing it with ENTER / ABORT / RETREAT."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Zone')], cx.t('f64'))
    b = B(fb)
    res = b.const('f64', 1)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    o = b.field(1, 'owner')
    fb.op('JNull', reg=o, offset='decay')
    fb.op('JNotEq', a=o, b=0, offset='other')
    fb.op('Mov', dst=res, src=_ratio(fb, b, OWN_T))
    fb.op('JAlways', offset='end')
    fb.label('other')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 0, o), offset='decay')
    fb.op('Mov', dst=res, src=_ratio(fb, b, ENEMY_T))
    fb.label('decay')
    kd = b.field(1, 'kind')
    fb.op('JNull', reg=kd, offset='end')
    for i, (name, rate) in enumerate(sorted(DECAY_ZONES.items())):
        fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(name))), b=b.const('i32', 0),
              offset=f'dz{i}')
        fb.op('Mul', dst=res, a=res, b=_ratio(fb, b, max(DECAY_FLOOR, 1 - rate * DECAY_DAYS)))
        fb.op('JAlways', offset='end')
        fb.label(f'dz{i}')
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def build_own(cx, pw):
    """aimod_own(fac, p, r, exclude) -> own non-militia army power within r of p, excluding `exclude`."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('ent.Army')], cx.t('f64'))
    b = B(fb)
    from rules import cost  # lazy: rules.cost imports the log helpers of rules.common
    t0 = cost.start(fb, cx)
    tot = b.const('f64', 0)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    arr, alen = _my_armies(fb, b, 0, 'end')
    i = fb.reg(cx.t('i32'))
    p = fb.reg(cx.t('f64'))
    x = _army_loop(fb, b, arr, alen, i, 'loop', 'end')
    fb.op('JEq', a=x, b=3, offset='loop')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, 1), b=2, offset='loop')
    fb.op('Call1', dst=p, fun=pw, arg0=x)
    fb.op('Add', dst=tot, a=tot, b=p)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    cost.stop(fb, b, cx, 'hook.own', t0)
    fb.op('Ret', ret=tot)
    return fb.build()


def build_free(cx, pw, min_life=MIN_LIFE, min_supply=MIN_SUPPLY, resupply_ok=False, patrol_ok=True):
    """aimod_free(a, orders): may join a hunt (alive, controllable, combat army (not a harvester: Fremen harvesters
    are armies with power, moved by direct commands, not orders), life and supply >= 90%, and in no order except
    Patrol). Busy = in any non-Patrol order of `orders` (scanned: Unit.aiOrder is never maintained),
    so Resupply/Discovery/hunts/sieges keep their armies (healing comes first, policy §5).
    Variant (raid): other life / supply floors, and a Resupply order doesn't count as busy (a raid that refills
    supply beats walking home, when the supply budget allows it: aimod_raidsup).
    Variant patrol_ok=False (strand): a Patrol order counts as busy too (idle = in no order at all).
    Hunts pass min_supply 0: a share of max supply says nothing about the walk (a max-supply rise left Atreides' 6
    armies at Sandkus at 82/125 while Harkonnen took Sandsud); every hunt army passes the absolute trip budget
    (aimod_supok) instead."""
    fb = FB(cx, [cx.t('ent.Army'), cx.t('hl.types.ArrayObj')], cx.t('bool'))
    b = B(fb)
    no, yes = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=no, value=False)
    fb.op('Bool', dst=yes, value=True)
    fb.op('JNull', reg=0, offset='no')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', 0), offset='no')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', 0), offset='no')
    fb.op('JTrue', cond=b.field(0, 'isMilitia'), offset='no')
    fb.op('JTrue', cond=b.call('ent.Entity.isTransported', 0), offset='no')
    fb.op('JNotNull', reg=b.field(0, 'harvestComponent'), offset='no')  # harvesters (Fremen: armies, pw > 0)
    _is_assassin(fb, b, cx, 0, 'no')
    # sent off the sand by worm-flee within WORM_HOLD s, or fight-retreated (fled) within RLOCK_FLEE_T s
    wf = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfled'), fb.dyn(0))
    fb.op('JNull', reg=wf, offset='wf_ok')
    wft = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=wft, src=wf)
    fb.op('Sub', dst=wft, a=b.field(_state(fb, b, cx), 'time'), b=wft)
    fb.op('JSLt', a=wft, b=b.const('f64', WORM_HOLD), offset='no')
    fb.label('wf_ok')
    fl = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'fled'), fb.dyn(0))
    fb.op('JNull', reg=fl, offset='fl_ok')
    flt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=flt, src=fl)
    fb.op('Sub', dst=flt, a=b.field(_state(fb, b, cx), 'time'), b=flt)
    fb.op('JSLt', a=flt, b=b.const('f64', RLOCK_FLEE_T), offset='no')
    fb.label('fl_ok')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', 0), b=_ratio(fb, b, min_life), offset='no')
    ms = b.call('ent.Army.get_maxSupply', 0)
    zero = b.const('f64', 0)
    fb.op('JSLte', a=ms, b=zero, offset='sup_ok')
    sr = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=sr, a=b.call('ent.Army.get_supply', 0), b=ms)
    fb.op('JSLt', a=sr, b=_ratio(fb, b, min_supply), offset='no')
    fb.label('sup_ok')
    p = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=p, fun=pw, arg0=0)
    fb.op('JSLte', a=p, b=zero, offset='no')
    # held by a task claim above a chase (rules/tasks.py: a rally gather walk, a capture, a contest, a defense)
    clt = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=clt, src=b.field(_state(fb, b, cx), 'time'))
    _claimed(fb, b, cx, 0, b.const('f64', FREE_P), clt, 'no', 'clfree')
    fb.label('clfree')
    idx = fb.reg(cx.t('i32'))
    patrol = b.const('i32', PATROL)
    resupply = b.const('i32', RESUPPLY) if resupply_ok else None
    # busy = in an order of `orders` (never Unit.aiOrder: written only on controller start / save load, so null all
    # match and stale after a load, where it kept every army of a saved order busy for good); null orders = the
    # caller's own order units (hunt objective check): no order test
    fb.op('JNull', reg=1, offset='yes')
    n = b.field(1, 'length')
    i = b.const('i32', 0)
    me = fb.dyn(0)
    b.loop_head('ord')
    fb.op('JSGte', a=i, b=n, offset='yes')
    oo = b.cast(b.call('hl.types.ArrayObj.getDyn', 1, i), 'logic.ai.AIOrder')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=oo, offset='ord')
    fb.op('EnumIndex', dst=idx, value=b.field(oo, 'type'))
    if patrol_ok:
        fb.op('JEq', a=idx, b=patrol, offset='ord')
    if resupply_ok:
        fb.op('JEq', a=idx, b=resupply, offset='ord')
    units = b.field(oo, 'units')
    fb.op('JNull', reg=units, offset='ord')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', units, me), offset='no')
    fb.op('JAlways', offset='ord')
    fb.label('no')
    fb.op('Ret', ret=no)
    fb.label('yes')
    fb.op('Ret', ret=yes)
    return fb.build()


def build_land(cx):
    """aimod_land(fac, e) -> distance from e to fac's nearest structure standing on a zone fac owns (2^30 if none).
    'Our land': excludes structures inside other factions' zones (Smugglers' UWHeadquarters sit in enemy villages)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity')], cx.t('f64'))
    b = B(fb)
    best = b.const('f64', 1 << 30)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    structs = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset='end')
    n = b.field(structs, 'length')
    i = b.const('i32', 0)
    b.loop_head('loop')
    fb.op('JSGte', a=i, b=n, offset='end')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', structs, i), 'ent.Entity')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset='loop')
    z = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=z, offset='loop')
    fb.op('JNotEq', a=b.field(z, 'owner'), b=0, offset='loop')
    d = b.call('ent.Entity.getDistTo', 1, s)
    fb.op('JSGte', a=d, b=best, offset='loop')
    fb.op('Mov', dst=best, src=d)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    fb.op('Ret', ret=best)
    return fb.build()


def build_home(cx, pw, land, own=False):
    """aimod_home(fac, d) -> power of the hostile armies (at war with fac, or raiders targeting it) within d of our
    land (aimod_land) that are free to strike it: not fighting, not occupying or contesting a structure. With armies
    of ours d away, these reach our land first (same speed). A total below HOME_MIN_H is 0. A home guard (where it will stand: position, or a mover's
    path end, on its own faction's zone and > OUT_R from our land) counts OUT_W.
    own=True: aimod_homeown(fac, d, exclude) -> power of our combat armies (no harvesters) within d of our land that
    are not in `exclude` (an order's units): who is home before them."""
    extra = [cx.t('hl.types.ArrayObj')] if own else []
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('f64')] + extra, cx.t('f64'))
    b = B(fb)
    tot = b.const('f64', 0)
    fb.op('JNull', reg=0, offset='end')
    i = fb.reg(cx.t('i32'))
    p, d = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    if own:
        arr, alen = _my_armies(fb, b, 0, 'end')
    else:
        state = _state(fb, b, cx)
        arr = b.field(state, 'armies')
        alen = b.field(arr, 'length')
        # home-guard test of movers (below): the world for the path end's zone, our structures for its distance
        world = fb.reg(cx.t('world.World'))
        fb.op('Null', dst=world)
        gs = fb.reg(cx.t('$Game'))
        fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
        fb.op('JNull', reg=gs, offset='nowd')
        gi = b.field(gs, 'inst')
        fb.op('JNull', reg=gi, offset='nowd')
        fb.op('Mov', dst=world, src=b.field(gi, 'world'))
        fb.label('nowd')
        ours = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
        on, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
        fb.op('Mov', dst=on, src=b.const('i32', 0))
        fb.op('JNull', reg=ours, offset='noours')
        fb.op('Mov', dst=on, src=b.field(ours, 'length'))
        fb.label('noours')
        qx, qy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        out2 = b.const('f64', OUT_R * OUT_R)
        mp = _seen_map(fb, b, cx, 0)
        now = b.field(state, 'time')
        # base-kill plan: the leader's armies count x BK_SPLIT in our home need while another plan member is at war with
        # it too (armyclaims._bk_split; user: every coalition member held home against the whole parked stack, none
        # attacked). Keep full weight at our structures and on visible approaches to our land.
        hsl = fb.reg(cx.t('ent.Faction'))
        fb.op('Null', dst=hsl)
        hsf = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=hsf, value=False)
        hbk = _bk_target(fb, b, cx, 0, 'hs_no')
        fb.op('Mov', dst=hsl, src=hbk)
        _bk_split(fb, b, cx, 0, hsl, 'hs_yes', 'hs_no')
        fb.label('hs_yes')
        fb.op('Bool', dst=hsf, value=True)
        fb.label('hs_no')
    x = _army_loop(fb, b, arr, alen, i, 'loop', 'end', transported=not own)
    if own:
        fb.op('JNotNull', reg=b.field(x, 'harvestComponent'), offset='loop')
        fb.op('JNull', reg=2, offset='mine')
        fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', 2, fb.dyn(x)), offset='loop')
        fb.label('mine')
    else:
        xo = b.call('ent.Entity.get_owner', x)
        fb.op('JNotNull', reg=xo, offset='owned')
        _raider_vs(fb, b, x, 0, 'hostile', 'loop')
        fb.label('owned')
        fb.op('JEq', a=xo, b=0, offset='loop')
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, 0, xo), offset='loop')
        fb.label('hostile')
        # fog: an unseen army by its sighting (land distance then, minus its possible walk since); last seen busy: out
        gp = _ghost(fb, b, cx, 0, mp, now, x, 'hlive', 'loop', dist=d, busy='skip')
        fb.op('JSGt', a=d, b=1, offset='loop')
        # Use the closest plausible distance for the coalition split. Never read a hidden guard's path or zone.
        fb.op('Mov', dst=p, src=gp)
        hg = _uid('hg')
        fb.op('JAlways', offset=hg)
        fb.label('hlive')
        fb.op('JTrue', cond=b.call('ent.Entity.isFighting', x), offset='loop')
        fb.op('JNotNull', reg=b.field(x, 'occupiedStructure'), offset='loop')
        fb.op('JNotNull', reg=b.field(x, 'contestingStructure'), offset='loop')
    xe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=xe, src=x)
    fb.op('Call2', dst=d, fun=land, arg0=0, arg1=xe)
    fb.op('JSGt', a=d, b=1, offset='loop')
    fb.op('Call1', dst=p, fun=pw, arg0=x)
    if not own:
        # a home guard counts OUT_W, as in aimod_threat for a point on our land: it has to walk in first. At full
        # weight two neighbours' guards held each other: Smugglers and Atreides each read need > their whole army from
        # the other's stack at Gun-dah / Annarekh (`hold` 67-69%). Judged where the army will stand: a stander at its
        # position, a mover at its path end (as the rally's standoff test). Guard = that point on its own faction's
        # zone and > OUT_R from every structure on our land. A vanilla Patrol inside Atreides land (3 of 8 armies
        # moving) read full and cancelled Fremen's Yelat pillage at 0% (`home` H 237k vs M 126k); they never came.
        # A mover heading for our border (path end within OUT_R) or off its land, or with no path end, stays full.
        mv, half, hsx = _uid('hgm'), _uid('hgh'), _uid('hsx')
        fb.op('JNull', reg=xo, offset=hg)  # a raider (no owner) is no home guard
        fb.op('JTrue', cond=b.call('ent.Unit.isMoving', x), offset=mv)
        xz = b.call('ent.Entity.get_zone', x)
        fb.op('JNull', reg=xz, offset=hg)
        fb.op('JNotEq', a=b.field(xz, 'owner'), b=xo, offset=hg)
        fb.op('JSLte', a=d, b=b.const('f64', OUT_R), offset=hg)  # right at our structures: full, as in aimod_threat
        fb.op('JAlways', offset=half)
        fb.label(mv)
        fb.op('JNull', reg=world, offset=hg)
        pe = b.call('ent.MobileEntity.getCurrentPathEnd', x)
        fb.op('JNull', reg=pe, offset=hg)
        ex, ey = b.field(pe, 'x'), b.field(pe, 'y')
        ez = b.call('world.World.getZoneAt', world, ex, ey)
        fb.op('JNull', reg=ez, offset=hg)
        end_owner = b.field(ez, 'owner')
        fb.op('JEq', a=end_owner, b=0, offset=hsx)
        # A visible destination on our border also overrides the coalition split,
        # even across a neutral zone. Other off-territory movers already count in full.
        check, outside = _uid('hgc'), _uid('hgoff')
        fb.op('JEq', a=end_owner, b=xo, offset=check)
        fb.op('JFalse', cond=hsf, offset=hsx)
        fb.op('JNotEq', a=xo, b=hsl, offset=hsx)
        fb.label(check)
        fb.op('JNull', reg=ours, offset=outside)
        fb.op('Mov', dst=j, src=b.const('i32', 0))
        ol = _uid('hgo')
        b.loop_head(ol)
        fb.op('JSGte', a=j, b=on, offset=outside)
        s = b.cast(b.call('hl.types.ArrayObj.getDyn', ours, j), 'ent.Entity')
        fb.op('Incr', dst=j)
        fb.op('JNull', reg=s, offset=ol)
        sz = b.call('ent.Entity.get_zone', s)
        fb.op('JNull', reg=sz, offset=ol)
        fb.op('JNotEq', a=b.field(sz, 'owner'), b=0, offset=ol)  # our land only (not UWHeadquarters in others' zones)
        fb.op('Sub', dst=qx, a=ex, b=b.field(s, 'posx'))
        fb.op('Sub', dst=qy, a=ey, b=b.field(s, 'posy'))
        fb.op('Mul', dst=qx, a=qx, b=qx)
        fb.op('Mul', dst=qy, a=qy, b=qy)
        fb.op('Add', dst=qx, a=qx, b=qy)
        fb.op('JSLte', a=qx, b=out2, offset=hsx)
        fb.op('JAlways', offset=ol)
        fb.label(outside)
        fb.op('JNotEq', a=end_owner, b=xo, offset=hg)
        fb.label(half)
        fb.op('Mul', dst=p, a=p, b=_ratio(fb, b, OUT_W))
        fb.label(hg)
        fb.op('JFalse', cond=hsf, offset=hsx)
        fb.op('JNotEq', a=xo, b=hsl, offset=hsx)
        fb.op('JSLte', a=d, b=b.const('f64', OUT_R), offset=hsx)
        fb.op('Mul', dst=p, a=p, b=_ratio(fb, b, BK_SPLIT))
        fb.label(hsx)
    fb.op('Add', dst=tot, a=tot, b=p)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    if not own:
        # below HOME_MIN_H no strike: a 20k raider band near Grimwan with no army of ours home (m 0) aborted Fremen's
        # pillage at 10% (`home` h20k m0k, 17:21), Smugglers' Fondah / Grimwan likewise (18:24, 23:06)
        fb.op('JSGte', a=tot, b=b.const('f64', HOME_MIN_H), offset='ret')
        fb.op('Mov', dst=tot, src=b.const('f64', 0))
        fb.label('ret')
    fb.op('Ret', ret=tot)
    return fb.build()


def build_supok(cx):
    """aimod_supok(a, d, k) -> supply >= k * (SUP_U * d + SUP_RESERVE): enough to walk d back to our land
    (true for armies without supply)."""
    fb = FB(cx, [cx.t('ent.Army'), cx.t('f64'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=True)
    fb.op('JNull', reg=0, offset='end')
    ms = b.call('ent.Army.get_maxSupply', 0)
    fb.op('JSLte', a=ms, b=b.const('f64', 0), offset='end')
    need, r = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mul', dst=need, a=1, b=_ratio(fb, b, SUP_U))
    fb.op('Mov', dst=r, src=_ratio(fb, b, SUP_RESERVE))
    fb.op('Add', dst=need, a=need, b=r)
    fb.op('Mul', dst=need, a=need, b=2)
    fb.op('JSGte', a=b.call('ent.Army.get_supply', 0), b=need, offset='end')
    fb.op('Bool', dst=res, value=False)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def _vreach(fb, b, cx, own, s, dst):
    """dst (bool reg) = our Supply Drop would lift vanilla's siege supply read for a walk to the entity s: s's zone lies
    farther from our territory than the AI's maxSupplyDistZones. The test of rules/sdrop.py `sdrop-trip` (the engine
    side); false on any null. own = the faction (reg), s = the target (ent.Entity reg)."""
    u = _uid('vrc')
    fb.op('Bool', dst=dst, value=False)
    fb.op('JNull', reg=own, offset=u)
    fb.op('JNull', reg=s, offset=u)
    tz = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=tz, offset=u)
    mil = b.field(b.field(own, 'aiController'), 'aiMilitary')
    fb.op('JNull', reg=mil, offset=u)
    gd = cx.fn('ent.Zone.getDistanceToPlayerTerritory')
    gdt = [x.value for x in cx.code.types[gd.type.value].definition.args]
    pf, tr = fb.reg(gdt[1]), fb.reg(gdt[2])
    fb.op('Mov', dst=pf, src=own)
    _box_true(fb, cx, tr)
    zd = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=zd, fun=gd.findex.value, arg0=tz, arg1=pf, arg2=tr)
    fb.op('JSLte', a=zd, b=b.field(mil, 'maxSupplyDistZones'), offset=u)
    fb.op('Bool', dst=dst, value=True)
    fb.label(u)


def build_raidsup(cx, vcore):
    """aimod_raidsup(a, d_to, d_home, ride, s) -> a can raid a village d_to away that lies d_home from our land (a free Supply
    Drop, rules/sdrop.py: non-mech armies need only SUP_RESERVE on arrival and get SD_REFILL more): it arrives
    with >= RAID_ARRIVE supply (supply - SUP_U x d_to, RAID_WALK_U at an owned village; fighting the militia drains too), occupying doesn't
    drain (Army.isInHostileZone is false in occupation range), a finished pillage of a neutral village refills OCC_REFILL x max
    (data Army_Supply_Resupply_OccupationRatio; not counted at an owned village, whose armies stall the siege and where
    the refill comes only with its end), and then it still has the budget home (SUP_U / RAID_WALK_U x d_home +
    SUP_RESERVE), and its walk passes vanilla's siege supply check (aimod_vsupc: leg off our land x SUP_U x
    VSUP_PATH <= SD_VAN_K x supply, a free drop lifting the cap only for a target beyond vanilla's reach: s, the
    village). The leg of that check is d_home (the target's distance to our land: the army gathers at a rally point
    on our land and vanilla prices the walk from there) when d_to > RALLY_NONE_R and no worm ride is credited; the
    ride's own leg (d_to less the ride) otherwise. True for armies without supply. ride false (a neutral target):
    no worm leg (ride.py walks a neutral Pillage). A disrupt member (`bkv` 1) striking its leader's own village needs no way
    home: the way-home term is skipped (arrival and vanilla's check still bind)."""
    fb = FB(cx, [cx.t('ent.Army'), cx.t('f64'), cx.t('f64'), cx.t('bool'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=True)
    fb.op('JNull', reg=0, offset='ret')
    rsw = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rsw, src=b.const('i32', 0))
    ms = b.call('ent.Army.get_maxSupply', 0)
    fb.op('JSLte', a=ms, b=b.const('f64', 0), offset='end')
    fb.op('Bool', dst=res, value=False)
    # an owned village: the walk is priced at the raid's own measure (killplan 030945: RAID_WALK_U), a neutral one at SUP_U as before
    su = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=su, src=_ratio(fb, b, SUP_U))
    fb.op('JFalse', cond=3, offset='swk')
    fb.op('Mov', dst=su, src=_ratio(fb, b, RAID_WALK_U))
    fb.label('swk')
    arrive, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    # a worm ride available (rules/ride.py): only the walking leg there costs supply
    dto, dto0 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dto, src=1)
    fb.op('Mov', dst=dto0, src=1)
    rae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=rae, src=0)
    rown = b.call('ent.Entity.get_owner', rae)
    fb.op('JNull', reg=rown, offset='rleg_no')
    fb.op('JFalse', cond=3, offset='rleg_no')  # a neutral village: raids walk there (ride.py `npil`)
    _ride_leg(fb, b, cx, rown, b.field(_state(fb, b, cx), 'time'), dto, s=4)  # s: no ride credit where the engine refuses the plan
    fb.label('rleg_no')
    fb.op('Mul', dst=q, a=dto, b=su)
    fb.op('Sub', dst=arrive, a=b.call('ent.Army.get_supply', 0), b=q)
    fb.op('Mov', dst=q, src=_ratio(fb, b, RAID_ARRIVE))
    # a free Supply Drop (rules/sdrop.py map `sdfree`, seen within SD_FRESH s) covers the militia fight of a non-mech
    # army: it only needs the reserve on arrival; sdrop then locks the drop to this raid
    sdok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sdok, value=False)
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', 0), offset='sdno')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=0)
    own = b.call('ent.Entity.get_owner', ae)
    fb.op('JNull', reg=own, offset='sdno')
    seen = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_FREE), fb.dyn(own))
    fb.op('JNull', reg=seen, offset='sdno')
    ts = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ts, src=seen)
    fb.op('Sub', dst=ts, a=b.field(_state(fb, b, cx), 'time'), b=ts)
    fb.op('JSGt', a=ts, b=b.const('f64', SD_FRESH), offset='sdno')
    fb.op('Mov', dst=q, src=_ratio(fb, b, SUP_RESERVE))
    fb.op('Bool', dst=sdok, value=True)
    fb.label('sdno')
    # vanilla's siege supply check (InsufficientSupply in Waiting when the path cost > SD_VAN_K x the lowest order army's
    # supply; a free drop lifts it: sdrop-trip): the leg off our land, min(d_to, the target's distance to our land)
    # x SUP_U (raids died in Waiting 0-1 s after launch 4-8 times a match, Harkonnen relaunched Tabsan 3x, matches
    # 2026-10-04 21:42 / 22:05). Always run: the shared check models a free drop itself (cap = supply - SUP_RESERVE);
    # skipping it for a held drop let Smugglers' raids launch 11 armies 523 off our land at supply 205 (cap 188,
    # cost ~238): InsufficientSupply in Waiting, matches 2026-12-17 02:2x
    vleg, vok = fb.reg(cx.t('f64')), fb.reg(cx.t('bool'))
    fb.op('Mov', dst=vleg, src=dto)
    fb.op('JSLte', a=vleg, b=2, offset='vleg_ok')
    fb.op('Mov', dst=vleg, src=2)
    fb.label('vleg_ok')
    # no ride credited and the army starts beyond AI_Army_MaxDistNoRally of the target: the order rallies on our land
    # and vanilla prices the walk from there, the target's whole distance to our land (not the straight trip: Smugglers'
    # armies 216-286 from Grimmur, 560 off our land, died in Waiting InsufficientSupply, 2026-12-17 10:31)
    fb.op('JSLt', a=dto, b=dto0, offset='vrl')
    fb.op('JSLte', a=dto0, b=b.const('f64', RALLY_NONE_R), offset='vrl')
    chain_direct(fb, b, cx, 0, dto0, 'vrl')  # fresh PCHAIN survivor within CHAIN_REACH walks directly (no home rally)
    fb.op('Mov', dst=vleg, src=2)
    fb.label('vrl')
    lift = fb.reg(cx.t('bool'))
    _vreach(fb, b, cx, rown, 4, lift)  # a free drop only counts where the engine's sdrop-trip lifts the read
    fb.op('Call4', dst=vok, fun=vcore, arg0=0, arg1=vleg, arg2=lift, arg3=4)  # the shared vanilla check (build_vsup_core)
    fb.op('Mov', dst=rsw, src=b.const('i32', 1))  # 1 = engine path check
    fb.op('JFalse', cond=vok, offset='end')
    fb.op('Mov', dst=rsw, src=b.const('i32', 2))  # 2 = arrival reserve
    fb.op('JSLt', a=arrive, b=q, offset='end')
    # an owned village: the refill is earned only when the siege ends, and the owner's armies stall it (Smugglers' Liberate of
    # Qadwaz: 3 Fremen armies in the circle, 110 s at no progress, armies 444 from home at 6-34 supply): the way home must be
    # carried, so no refill is counted there (a neutral pillage is militia only and short: it keeps the credit)
    fb.op('JTrue', cond=3, offset='noocc')
    fb.op('Mul', dst=q, a=ms, b=_ratio(fb, b, OCC_REFILL))
    fb.op('Add', dst=arrive, a=arrive, b=q)
    fb.label('noocc')
    fb.op('JFalse', cond=sdok, offset='sdnr')
    fb.op('Add', dst=arrive, a=arrive, b=b.const('f64', SD_REFILL))  # the drop refills during the pillage
    fb.label('sdnr')
    fb.op('JSLte', a=arrive, b=ms, offset='capped')
    fb.op('Mov', dst=arrive, src=ms)
    fb.label('capped')
    # a disrupt member's strike on the leader's own village is one-way (user, killplan 20261218-052625: Fremen's 15 armies at
    # supply 175-205, 141-232 from its land, `refuse ready` ns 15 n 0 for g3410-3800 while Atreides sat at 29.3k: the engine check
    # above passes them, the way-home term below asks 0.7 x (walk in + walk back) = 285+, more than any of them holds): the
    # village taken or liberated is the point, the army does not walk home. They arrive with RAID_ARRIVE (the check above); the
    # engine's InsufficientSupply check (vok) still binds. Level 1 only (disrupt): a base-kill member (level 2) keeps its stack
    sdo = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=sdo, src=b.call('ent.Entity.get_owner', 4))
    fb.op('JNull', reg=sdo, offset='ow_no')
    fb.op('JNull', reg=rown, offset='ow_no')
    owl = _bk_target(fb, b, cx, rown, 'ow_no')
    fb.op('JNotEq', a=sdo, b=owl, offset='ow_no')
    owv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(rown))
    owi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=owi, src=owv)
    fb.op('JSGt', a=owi, b=b.const('i32', 1), offset='ow_no')
    fb.op('Mov', dst=rsw, src=b.const('i32', 0))
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='end')
    fb.label('ow_no')
    fb.op('Mul', dst=q, a=2, b=su)
    need = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=need, src=_ratio(fb, b, SUP_RESERVE))
    fb.op('Add', dst=need, a=need, b=q)
    fb.op('Mov', dst=rsw, src=b.const('i32', 3))  # 3 = return trip
    fb.op('JSLt', a=arrive, b=need, offset='end')
    fb.op('Mov', dst=rsw, src=b.const('i32', 0))  # 0 = ok
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rswhy'), fb.dyn(0), fb.dyn(rsw))
    fb.label('ret')
    fb.op('Ret', ret=res)
    return fb.build()


def build_militia(cx):
    """aimod_militia(s) -> power of s's own defenders that have health (village militia; turrets are health-less
    and counted by aimod_cover instead), on the aimod_pw scale."""
    fb = FB(cx, [cx.t('ent.Structure')], cx.t('f64'))
    b = B(fb)
    tot = b.const('f64', 0)
    zero = b.const('f64', 0)
    fb.op('JNull', reg=0, offset='end')
    arr = b.call('$HCombatStats.structureCombatStats', 0)
    fb.op('JNull', reg=arr, offset='end')
    n = b.field(arr, 'length')
    i = b.const('i32', 0)
    p = fb.reg(cx.t('f64'))
    b.loop_head('l')
    fb.op('JSGte', a=i, b=n, offset='end')
    st = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=st, offset='l')
    fb.op('Mov', dst=p, src=b.call('$HPowerScore.singlePowerScore', st))
    fb.op('JSLte', a=p, b=zero, offset='l')
    fb.op('Add', dst=tot, a=tot, b=p)
    fb.op('JAlways', offset='l')
    fb.label('end')
    fb.op('Ret', ret=tot)
    return fb.build()


def build_short(cx, land, supok):
    """aimod_short(fac, a) -> a is losing supply and has less than the budget back to fac's land (supok, k = 1)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=1, offset='end')
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', 1), offset='end')
    e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=e, src=1)
    d, ok = fb.reg(cx.t('f64')), fb.reg(cx.t('bool'))
    fb.op('Call2', dst=d, fun=land, arg0=0, arg1=e)
    fb.op('Call3', dst=ok, fun=supok, arg0=1, arg1=d, arg2=b.const('f64', 1))
    fb.op('JTrue', cond=ok, offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def _build_cover1(cx, *, building_kinds=None):
    """aimod_cover1(e, s, res) -> turret cover of structure s at entity e (aimod_cover's per-structure body), -1 when
    reading s threw. A supplied building filter limits the gun score to the structures an operation can affect.
    The local trap isolates failures that previously stopped hunt / strat every 10-30 s for Smugglers,
    Harkonnen and Fremen (`rfail` at hunt.py:133 / strat.py:127 / strat.py:206)."""
    fb = FB(cx, [cx.t('ent.Entity'), cx.t('ent.Structure'), cx.t('hl.types.ArrayObj')], cx.t('f64'))
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=b.const('f64', -1))  # stays -1 if the trap fires
    n0 = fb.reg(cx.t('i32'))  # report length before this structure (rolled back to it on a throw)
    fb.op('Mov', dst=n0, src=b.const('i32', 0))
    fb.op('JNull', reg=2, offset='n0d')
    fb.op('Mov', dst=n0, src=b.field(2, 'length'))
    fb.label('n0d')
    guard = fb.try_()
    tot = b.const('f64', 0)
    zero = b.const('f64', 0)
    th = b.const('f64', TURRET_H)
    op_ = fb.reg(cx.t('f64'))
    k = fb.reg(cx.t('i32'))
    s = 1
    sde = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=sde, src=s)
    sd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sd, src=b.call('ent.Entity.getDistTo', 0, sde))
    # every turret building (main base districts too) from where it stands: past this nothing reaches e
    fb.op('JSGt', a=sd, b=b.const('f64', COVER_R + TURRET_SPREAD), offset='done')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', s), offset='village')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', s), offset='done')
    # main base guns: live reach = attackRange + radius (~97u unupgraded; matches Structure.getMissileBatteriesRangePolys)
    mbr = b.call('ent.Entity.get_attackRange', sde)
    fb.op('JSLte', a=mbr, b=zero, offset='stats')
    fb.op('Add', dst=mbr, a=mbr, b=b.call('ent.Entity.get_radius', sde))
    fb.op('JSGt', a=sd, b=mbr, offset='stats')
    mst = b.call('$HCombatStats.mainBaseCombatStats', s)
    fb.op('JNull', reg=mst, offset='stats')
    fb.op('Mov', dst=op_, src=b.call('$HPowerScore.offensivePotential', fb.dyn(mst), zero))
    fb.op('Mul', dst=op_, a=op_, b=th)
    fb.op('Mul', dst=op_, a=op_, b=b.const('f64', MB_GUN_W))  # main-base guns hit far above their power score
    fb.op('Add', dst=tot, a=tot, b=op_)
    fb.op('JNull', reg=2, offset='stats')
    for _ in range(MB_GUN_W):  # ... in vanilla's report too: the same stats again
        b.call('hl.types.ArrayObj.push', 2, fb.dyn(mst))
    fb.op('JAlways', offset='stats')  # a main base is never silenced by a siege
    fb.label('village')
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset='stats')
    # AutoAttackComponent.isFightReady (f@11717 std / f@11716 dx) silences village buildings on
    # siege.isOccupied() (occupier != null), not besiegingFaction != null: batteries keep firing during the militia fight
    fb.op('JNotNull', reg=b.field(sg, 'occupier'), offset='done')
    # turrets: each powered, combat-ready, working building from where it stands, by its own attack range (+ TURRET_SPREAD fade); a
    # powered building without an attack (range 0), unable to fight, or non-working (status 2 disabled / 3 construction) never covers
    fb.label('stats')
    bp = b.field(s, 'buildings')
    fb.op('JNull', reg=bp, offset='done')
    arr = b.cast(b.field(bp, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset='done')
    an = b.field(arr, 'length')
    spread = b.const('f64', TURRET_SPREAD)
    one = b.const('f64', 1)
    w = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('kl')
    fb.op('JSGte', a=k, b=an, offset='done')
    bd = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, k), 'ent.BaseBuilding')  # main-base districts / HQ parts are plain BaseBuildings ($BaseBuilding.create): a cast to Building threw
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=bd, offset='kl')
    if building_kinds is not None:
        kind = b.field(bd, 'kind')
        fb.op('JNull', reg=kind, offset='kl')
        for name in sorted(building_kinds):
            fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(name))), b=b.const('i32', 0), offset='eligible')
        fb.op('JAlways', offset='kl')
        fb.label('eligible')
    fb.op('JSLte', a=b.call('ent.Entity.get_power', bd), b=zero, offset='kl')
    fb.op('JFalse', cond=b.call('ent.Entity.canFight', bd), offset='kl')  # dead or NoFight (AutoAttackComponent.isFightReady)
    fb.op('JFalse', cond=b.call('ent.BaseBuilding.get_isWorking', bd), offset='kl')  # status 2 disabled or 3 in construction
    # w = (range + SPREAD - d) / SPREAD, capped at 1: full within range, 0 at range + SPREAD
    fb.op('Mov', dst=w, src=b.call('ent.Entity.get_attackRange', bd))
    fb.op('JSLte', a=w, b=zero, offset='kl')
    fb.op('Add', dst=w, a=w, b=spread)
    fb.op('Sub', dst=w, a=w, b=b.call('ent.Entity.getDistTo', 0, bd))
    fb.op('JSLte', a=w, b=zero, offset='kl')
    fb.op('SDiv', dst=w, a=w, b=spread)
    fb.op('JSLte', a=w, b=one, offset='wok')
    fb.op('Mov', dst=w, src=one)
    fb.label('wok')
    st = b.call('$HCombatStats.buildingCombatStats', bd)
    fb.op('JNull', reg=st, offset='kl')
    fb.op('Mov', dst=op_, src=b.call('$HPowerScore.offensivePotential', fb.dyn(st), zero))
    fb.op('Mul', dst=op_, a=op_, b=th)
    fb.op('Mul', dst=op_, a=op_, b=w)
    fb.op('Add', dst=tot, a=tot, b=op_)
    fb.op('JNull', reg=2, offset='kl')
    fb.op('JSLt', a=w, b=_ratio(fb, b, 0.5), offset='kl')  # vanilla report: only turrets mostly in reach
    b.call('hl.types.ArrayObj.push', 2, fb.dyn(st))
    fb.op('JAlways', offset='kl')
    fb.label('done')
    fb.op('Mov', dst=res, src=tot)
    fb.end_try(guard)
    # threw part-way: its stats already pushed would stay in vanilla's report (a Smugglers HQ's building stats with
    # health read 43M enemy power at Atreides' Uliel Annex, order balance 0.007): drop them
    fb.op('JSGte', a=res, b=b.const('f64', 0), offset='ret')
    fb.op('JNull', reg=2, offset='ret')
    nx = fb.reg(cx.t('i32'))
    fb.op('Sub', dst=nx, a=b.field(2, 'length'), b=n0)
    fb.op('JSLte', a=nx, b=b.const('i32', 0), offset='ret')
    g2 = fb.try_()
    b.call('hl.types.ArrayObj.splice', 2, n0, nx)
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    return fb.build()


def build_cover(cx, helpers):
    """aimod_cover(fac, e, exclude, own, res) -> turret cover at e: for every structure within COVER_R + TURRET_SPREAD of e (not
    `exclude`) owned by fac (own) or by a faction at war with fac (not own), each of its combat stats without health
    (turrets = buildings with power within their own attack range + TURRET_SPREAD fade; active main base guns within
    live `get_attackRange + get_radius`; militia have health and are skipped) adds offensivePotential x
    TURRET_H to the result (an active main base's guns x MB_GUN_W), and is pushed into `res` when res is not null
    (for vanilla power reports; a main base's MB_GUN_W times). Silent: an occupied village (`SiegeComponent.occupier != null`,
    matching `AutoAttackComponent.isFightReady`; turrets still fire during the militia fight) and dead main bases. Guest structures (zone owner != their owner: Smugglers' Underworld
    HQs) are skipped. Each structure is read by aimod_cover1 in its own trap: one that throws adds nothing (its
    pushes into res are rolled back) and is logged `cvbad` (f = asking faction, s = the structure, own; once per structure per 60 s)."""
    one_s = _build_cover1(cx)
    helpers['cover1'] = one_s  # behave adds it to new_ids (no call-site redirects inside)
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Entity'), cx.t('bool'),
                 cx.t('hl.types.ArrayObj')], cx.t('f64'))
    b = B(fb)
    tot = b.const('f64', 0)
    zero = b.const('f64', 0)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    state = _state(fb, b, cx)
    facs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    n = b.field(facs, 'length')
    i, j = (fb.reg(cx.t('i32')) for _ in range(2))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    op_ = fb.reg(cx.t('f64'))
    se = fb.reg(cx.t('ent.Entity'))
    b.loop_head('fl')
    fb.op('JSGte', a=i, b=n, offset='end')
    f = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=f, offset='fl')
    fb.op('JFalse', cond=3, offset='enemy')
    fb.op('JNotEq', a=f, b=0, offset='fl')
    fb.op('JAlways', offset='fok')
    fb.label('enemy')
    fb.op('JEq', a=f, b=0, offset='fl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, 0, f), offset='fl')
    fb.label('fok')
    sts = b.cast(fb.get(f, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset='fl')
    sn = b.field(sts, 'length')
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('sl')
    fb.op('JSGte', a=j, b=sn, offset='fl')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', sts, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=s, offset='sl')
    fb.op('Mov', dst=se, src=s)
    fb.op('JEq', a=se, b=2, offset='sl')
    # fog: an enemy structure we never surveyed has unknown turrets (Structure.isReconnedFaction)
    fb.op('JTrue', cond=3, offset='rcn')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', s, 0), offset='sl')
    fb.label('rcn')
    # far structures first (most of the map): no call / trap per structure past turret reach
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', 1, se), b=b.const('f64', COVER_R + TURRET_SPREAD), offset='sl')
    gz = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=gz, offset='gok')
    fb.op('JNotEq', a=b.field(gz, 'owner'), b=f, offset='sl')  # a guest (Underworld HQ): no turrets, not counted
    fb.label('gok')
    fb.op('Call3', dst=op_, fun=one_s, arg0=1, arg1=s, arg2=4)
    fb.op('JSLt', a=op_, b=zero, offset='bad')
    fb.op('Add', dst=tot, a=tot, b=op_)
    fb.op('JAlways', offset='sl')
    fb.label('bad')
    _throttle(fb, b, cx, 'cvbad', se, 60, 'sl')
    _log_ev(fb, b, cx, helpers, 'cvbad', [('f', fb.get(0, 'kind')), ('s', se), ('own', 3)])
    fb.op('JAlways', offset='sl')
    fb.label('end')
    fb.op('Ret', ret=tot)
    return fb.build()


def build_silence(cx):
    """aimod_silence(res, s, c): remove the health-less stats (turrets) among res[0..c) = s's own structure stats,
    unless s is a main base: a village's turrets stop while it is annexed / pillaged."""
    fb = FB(cx, [cx.t('hl.types.ArrayObj'), cx.t('ent.Structure'), cx.t('i32')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zero = b.const('f64', 0)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', 1), offset='end')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=2)
    n = b.field(0, 'length')
    fb.op('JSLte', a=i, b=n, offset='ok')
    fb.op('Mov', dst=i, src=n)
    fb.label('ok')
    one = b.const('i32', 1)
    zi = b.const('i32', 0)
    b.loop_head('l')
    fb.op('JSLte', a=i, b=zi, offset='end')
    fb.op('Sub', dst=i, a=i, b=one)
    st = b.call('hl.types.ArrayObj.getDyn', 0, i)
    fb.op('JNull', reg=st, offset='l')
    fb.op('JSGt', a=b.call('$HPowerScore.singlePowerScore', st), b=zero, offset='l')
    b.call('hl.types.ArrayObj.splice', 0, i, one)
    fb.op('JAlways', offset='l')
    fb.label('end')
    fb.op('Ret', ret=void)
    return fb.build()


def build_sieged(cx):
    """aimod_sieged(fac, s) -> s is besieged or occupied by a faction at war with fac (or by neutral raiders: no
    faction set), and s is neutral, ours, or belongs to a faction not at war with us (a capture we want to stop);
    raiders count only on a neutral village or ours. Reads the structure's own siege state
    (as vanilla micro does), so it sees human and AI sieges alike (Army.aiOrder is often null on besiegers)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    sg = b.field(1, 'siege')
    fb.op('JNull', reg=sg, offset='end')
    bf = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=bf, src=b.field(sg, 'besiegingFaction'))
    fb.op('JNotNull', reg=bf, offset='have')
    fb.op('Mov', dst=bf, src=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg))
    fb.op('JNotNull', reg=bf, offset='have')
    # no faction: a neutral raider besieging / occupying it (liberating, pillaging) blocks every faction's Annex /
    # Pillage / Liberate there until it dies (Raider_Ranged liberating Qal-nit)
    # ... only on a neutral village or ours: raiders on a third faction's village hurt only that faction (Fremen
    # cancelled a chase `objective` for a raider siege of Harkonnen's O-ram, 830 away, and no contest followed)
    fb.op('JTrue', cond=b.field(sg, 'isUnderSiege'), offset='rown')
    fb.op('JNull', reg=b.field(sg, 'occupier'), offset='end')
    fb.label('rown')
    ro = b.call('ent.Entity.get_owner', 1)
    fb.op('JNull', reg=ro, offset='yes')
    fb.op('JEq', a=ro, b=0, offset='yes')
    fb.op('JAlways', offset='end')
    fb.label('have')
    fb.op('JEq', a=bf, b=0, offset='end')
    state = _state(fb, b, cx)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, 0, bf), offset='end')
    fb.label('own')
    state = _state(fb, b, cx)
    o = b.call('ent.Entity.get_owner', 1)
    fb.op('JNull', reg=o, offset='yes')
    fb.op('JEq', a=o, b=0, offset='yes')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', state, 0, o), offset='end')
    fb.label('yes')
    # fog: another faction's / a neutral village's siege state only while we see its cell (ours: the game alerts us)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', 1), b=0, offset='vok')
    fb.op('JFalse', cond=b.call('ent.Faction.isInVisibleCell', 0, 1), offset='end')
    fb.label('vok')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()
