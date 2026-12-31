"""Raid: pillage for loot with armies that have nothing better to do (AI-POLICY §5a goal 5b), and give pillages up when
something more important needs their armies.

Vanilla pillages only from its Pillage gauge, which barely rises, and only with idle armies at >= 90% supply: a
stack standing next to a weakly held enemy village walked home to resupply instead (Fremen at Od-lulah), and a stack
that can't annex (Smugglers short of authority) sat at home for minutes. A pillage loots the village's production,
refills OCC_REFILL of max supply and occupying doesn't drain. Its costs: the village is Devastated for 20 days
(production halved, no siege action possible) and the pillager's Annex authority cost there is doubled (trait
Pillaged). Even when a development waives that surcharge, the top neutral Annex
needs a funding window check before we can afford to lock ourselves out.

Abort pass, every CHECK s, over every Military ArmySiege "Pillage" order of ours (raid's and vanilla's), and while
aimod_defend is set over our "Annex" orders too (only the `defend` trigger, and only when its fit armies lift the
defense to `enter`; never on the defended village). In Action the militia fight (progress 0) is never broken off, and a
trigger on an occupation under way splits it instead of cancelling (aimod_relunits, rules/release.py: armies needing
the refill stay, else the weakest; the rest are released; logged act split). First trigger wins, else stop(Cancel):
- defend: our structure is besieged (aimod_defend) within RECALL_R of the target, our armies already at it (within
  LOCAL, any task) + free ones within GATHER_R (+ our cover) are short of ENTER x (threat + enemy cover) / terrain there, and the raid has armies fit to defend
  (life >= MIN_LIFE, what the contest hunt takes; supply is the hunt's absolute trip budget, not a share);
- home: hostile armies free to strike are closer to our land than the target + HOME_M (aimod_home) and our armies
  at home without the raid's (aimod_homeown) x OWN_T fall below ABORT x them;
- annex (our raid in Action, an Annex ending for lack of armies within RAID_ANNEX_MAX; the `vtgt` leader's village exempt): split, one army finishes (docs/AI-POLICY.md);
- starve (our own Liberate in Action at no progress, `rord`: every army that still has supply above the way home (RAID_WALK_U x its
  distance to our land + SUP_RESERVE) is within RAID_STALL of that line; one army with more keeps the siege; armies already
  below the line are ignored; logs H armies on the line, M armies; a pillage is never judged: its refill ends the stall);
- weak (still walking, phase < Engage; only raids we launched, map `rord`: vanilla's sieges are siege-join's): the battle forecast (rules/forecast.py) with the raid's armies over the raid window (raidlaunch RAID_FC_T / RAID_FC_T_OWN against an owned village)
  below ABORT (relief arrived; in the fight the vanilla fight retreat decides). The launch's final gate is the same
  forecast with the picked armies at RAID_FC_ENTER (refuse why fc).

Launch pass, every START s per faction, at most one launch per RAID_GAP s (extra CHECK passes for recent village
winners only, rules/objectivechain.py), never while defending (aimod_defend) or
while a Defense order of ours holds armies (logged act=refuse why=dfn, n its armies). While the
director's posture is RECOVER (most of our power worn, rules/strat.py) only a raid that is itself a recovery: each
of its armies has the village nearer than our land (the pillage refill replaces the walk home; a stack at home
doesn't go out) and the entry test is RAID_TO instead of ENTER (overwhelming, short). Logged rec=true:
- candidates: vanilla's own pillage list (AIMilitary.getSiegeableVillages "Pillage": pillage allowed for us, not
  Devastated, no order on it, in supply range, sandstorms, ...) with its desiredStatus gate lifted for this scan
  (map `rscan`, read by strat_levers: vanilla's daily wish is 0 toward most at-war factions, so the enemy village
  next to a won fight was never a candidate), owned by nobody or by a faction at war with us, not
  a main base, not besieged; minus the vanilla Annex choices (getSiegeableVillages "Annex" with tryAnnexation's
  aggressiveness gate, target scores, pickMapBest top RAID_KEEP) and the villages `annex-keep` listed within AKEEP_T
  (below; also kept out of vanilla's Pillage targets: siege.build_scoring), villages within
  BUNKER_R of our main base (the bunker redirect annexes them first), villages on an uncontested deep-desert ring
  we are closing (aimod_ddclean, Fremen), neutral villages on the ring of an unowned deep desert next to our land
  (Fremen / DD_ATB, user) unless another faction's main base is within DD_BASE_R or a hostile army stands at it (log
  act=skip why=ring), villages with our own Underworld HQ (our
  income there), villages our raid launched on less than RAID_RETRY s ago (aborted / cancelled at once: no loop)
  neutral villages that are no step toward the leader for a base-kill plan member (level >= 1: not nearer to a leader village than
  our land; act=skip why=race),
  and villages behind another faction's main base (`_behind`, BEHIND_E: counted as bh in the start / refuse rows;
  not when an army of ours within RAID_R already stands nearer the village than that base),
  and while we own fewer than RAID_GROW_N villages every neutral village within our Annex reach + RAID_GROW_ZONES
  (expansion room, user);
- force: our armies within RAID_R, not fighting (micro holds them; as a mission they'd escape the `pursuit` exit),
  that are free for a raid (aimod_free variant: life >= RAID_LIFE, any supply, a
  Resupply order doesn't count as busy) and pass the raid supply budget (aimod_raidsup);
- test: their power (+ our cover) >= ENTER x (aimod_react + enemy cover + militia) / terrain, and the home race: our
  armies within (target's distance to our land + HOME_M) of our land, minus what the raid takes, x OWN_T >= ENTER x
  the hostile armies as close (aimod_home). Enemy near home = only raids closer to home than it;
- pick: the candidate nearest to one of our armies; its nearest raid-ready armies join until RAID_TO x their side
  (at least one army). Order = Military prio 1 (Pillage aiPrio) ArmySiege "Pillage"; vanilla runs it like its own.
Logs `raid` act=start / abort (why defend | home | weak: fo / ft = the forecast's our / their side), and once per RAID_GAP per faction act=refuse for the nearest
refused candidate with our armies within RAID_R when nothing launched or it was nearer than the launched one (alt): why ready (no army passes life / supply budget), weak (H armies, C
turrets, Mi militia vs M, tf terrain) or home (hh hostile vs ms ours near home). ax = first ranked Annex choice.
The top RAID_KEEP choices pass through the protection checks in raidlaunch. `aa` counts a scored,
affordable and reachable neutral village (capcontest.annex_afford). nc = vanilla candidates.
Fails safe: in a trap, nothing launched or cancelled on error."""
from rules import bkstate as bks
from rules.bkstate import plan_did
from rules.commands import _order_change
from rules.common import (
    ABORT, ACTION, B, CANCEL, CHECK, ENTER, FB, GATHER_R, HOME_M, LOCAL, MILITARY, MIN_LIFE, OWN_T,
    RAID_ANNEX_FRESH, RAID_ANNEX_MAX, RAID_R, RAID_STALL, RAID_TO, RAID_WALK_U, RECALL_R, REGROUP,
    RES_AUTHORITY, SUP_RESERVE, T_STRUCT, _army_loop, _atk_cover, _fc_sides, _fc_theirs, _global_map,
    _log_ev, _my_armies, _ratio, _riding, _state, _throttle, _tick,
)
from rules.raidlaunch import raid_fc_window, raid_launch


def build_raid(cx, helpers, pw, raidable, land, terrain, raidsup, cover, defend, militia, threat, free, home,
               homeown, scores, neutral, relunits, sqr):
    """aimod_raid(mil, dt) (see module doc)."""
    helpers['raidsup'] = raidsup  # the press pick and keep (rules/strat.py `_launch_ready`) run the same supply test
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    t = b.field(state, 'time')
    orders_obj = b.field(ctrl, 'aiOrders')
    orders = b.field(orders_obj, 'orders')
    fb.op('JNull', reg=orders, offset='end')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')

    zi, zero, big = b.const('i32', 0), b.const('f64', 0), b.const('f64', 1 << 30)
    one = b.const('i32', 1)
    raid_r, local = b.const('f64', RAID_R), b.const('f64', LOCAL)
    home_m, recall_r, gather_r = b.const('f64', HOME_M), b.const('f64', RECALL_R), b.const('f64', GATHER_R)
    enter, abort, own_t = _ratio(fb, b, ENTER), _ratio(fb, b, ABORT), _ratio(fb, b, OWN_T)
    raid_to = _ratio(fb, b, RAID_TO)
    min_life = _ratio(fb, b, MIN_LIFE)
    t_false, t_true = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_false, value=False)
    fb.op('Bool', dst=t_true, value=True)
    no_arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=no_arr)
    pillage_s = fb.string('Pillage')
    pillage = fb.dyn(pillage_s)
    lib_s = fb.string('Liberate')
    vlib, best_lib = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))  # DMZ: this candidate / the chosen one is liberated
    fb.op('Bool', dst=best_lib, value=False)
    i, j, k, idx, ph = (fb.reg(cx.t('i32')) for _ in range(5))
    h, m, p, q, r, sd, lim, dy, tf, pr, hh, ms, hp, hl = (fb.reg(cx.t('f64')) for _ in range(14))
    ok, anx = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    ve, de = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    ye = fb.reg(cx.t('ent.Entity'))

    no_ent = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=no_ent)

    def cover_at(dst, at, own, target=False, atk=False):
        """target: the structure at `at` is the raid target; its own turrets count (they fire until the pillage
        starts; aimod_cover silences a besieged village by itself). atk: our cover at the raid target counts
        x OWN_COVER_ATK."""
        fb.op('CallN', dst=dst, fun=cover, args=[fac, at, no_ent if target else at, t_true if own else t_false,
                                                 no_arr])
        if atk:
            _atk_cover(fb, b, dst)

    def their_side(dst, s):
        """dst = the forecast's their side at structure s (entity reg ve; common._fc_theirs: who can come, the
        owner's known armies, enemy turret cover, militia) + other raiders at it."""
        _fc_theirs(fb, b, cx, helpers, fac, ve, dst)
        fb.op('Call3', dst=q, fun=neutral, arg0=fac, arg1=ve, arg2=local)  # other raiders at it fight us too
        fb.op('Add', dst=dst, a=dst, b=q)

    # ---- 1. abort pass: re-check running pillages (backwards: stop() removes the order from the list)
    _tick(fb, b, cx, t, CHECK, 'new')
    dfs = fb.reg(cx.t('ent.Structure'))
    fb.op('Call1', dst=dfs, fun=defend, arg0=fac)
    reason = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel = fb.reg(reason)
    fb.op('MakeEnum', dst=cancel, construct=CANCEL, args=[])
    fb.op('Mov', dst=i, src=b.field(orders, 'length'))
    b.loop_head('ord')
    fb.op('JSLte', a=i, b=zi, offset='new')
    fb.op('Sub', dst=i, a=i, b=one)
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder', 'ord')
    fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset='ord')
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset='ord')
    fb.op('EnumIndex', dst=idx, value=tt)
    fb.op('JNotEq', a=idx, b=b.const('i32', T_STRUCT), offset='ord')
    sa = b.cast(fb.get(o, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset='ord')
    # a bunker split (rules/bunker.py, map `bspo`) is part of its capture, not a raid: the defenders fighting the
    # capture next door read as its side (Harkonnen's Liberate of Lar-dah aborted `weak` 0.27 s after the split)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bspo'), fb.dyn(o)), offset='ord')
    # our Annex orders too, for `defend` only (a capture next door outweighs a new village: Harkonnen annexed Gurlab
    # while Smugglers took Zadak 177 from Carthag); never the defended village itself
    fb.op('Bool', dst=anx, value=False)
    fb.op('JEq', a=b.call('String.__compare', sa, pillage), b=zi, offset='ispil')
    fb.op('JEq', a=b.call('String.__compare', sa, fb.dyn(fb.string('Liberate'))), b=zi, offset='ispil')  # DMZ
    fb.op('JNotEq', a=b.call('String.__compare', sa, fb.dyn(fb.string('Annex'))), b=zi, offset='ord')
    fb.op('JNull', reg=dfs, offset='ord')
    fb.op('Bool', dst=anx, value=True)
    fb.label('ispil')
    ov = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', 'ord')
    fb.op('Mov', dst=ve, src=ov)
    fb.op('JFalse', cond=anx, offset='notdf')
    fb.op('Mov', dst=de, src=dfs)
    fb.op('JEq', a=ve, b=de, offset='ord')
    fb.label('notdf')
    fb.op('Mov', dst=ph, src=b.field(o, 'phase'))
    fb.op('Mov', dst=pr, src=zero)
    osg = b.field(ov, 'siege')
    fb.op('JNull', reg=osg, offset='noprog')
    fb.op('Mov', dst=pr, src=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', osg))
    fb.label('noprog')
    # in Action the militia fight (progress 0) is never broken off, and an occupation under way is split, not
    # cancelled (ab_* below): one army finishes it (removeUnit cancels an order only before Action or when empty)
    fb.op('JNotEq', a=ph, b=b.const('i32', ACTION), offset='running')
    fb.op('JSGt', a=pr, b=zero, offset='running')
    # ... except `starve`: our own Liberate stalled at no progress (the owner's armies / militia in the circle) whose armies have
    # spent the supply above the way home (RAID_WALK_U x their distance to our land + SUP_RESERVE): it can still be walked
    # home now, and 6 days of siege cannot be carried on what is left (Smugglers' Liberate of Qadwaz, killplan 030945: 110 s at
    # no progress, 471 -> 6-34 supply 444 from home, 3 of 11 armies lost, no village). Called off while ANY army still has
    # RAID_STALL above that line (the siege goes on), only when every army sits between the line and the line + RAID_STALL
    # (stranded ones are ignored: nothing left to save); a pillage is not judged (its refill ends the stall)
    fb.op('JNotEq', a=b.call('String.__compare', sa, fb.dyn(fb.string('Liberate'))), b=zi, offset='ord')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rord'), fb.dyn(o)), offset='ord')
    svu = b.field(o, 'units')
    fb.op('JNull', reg=svu, offset='ord')
    svn = b.field(svu, 'length')
    sv_edge, sv_ok = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=sv_edge, src=zi)
    fb.op('Mov', dst=sv_ok, src=zi)
    sva = _army_loop(fb, b, svu, svn, j, 'sv', 'svdone')
    fb.op('Mov', dst=hp, src=b.call('ent.Army.get_maxSupply', sva))
    fb.op('JSLte', a=hp, b=zero, offset='sv_ok')  # an army without supply never starves
    fb.op('Mov', dst=ye, src=sva)
    fb.op('Call2', dst=hl, fun=land, arg0=fac, arg1=ye)
    fb.op('Mul', dst=q, a=hl, b=_ratio(fb, b, RAID_WALK_U))
    fb.op('Add', dst=q, a=q, b=_ratio(fb, b, SUP_RESERVE))
    fb.op('Sub', dst=r, a=b.call('ent.Army.get_supply', sva), b=q)  # supply above the way home
    fb.op('JSLt', a=r, b=zero, offset='sv')  # stranded already
    fb.op('JSLt', a=r, b=_ratio(fb, b, RAID_STALL), offset='sv_edge')
    fb.label('sv_ok')
    fb.op('Incr', dst=sv_ok)
    fb.op('JAlways', offset='sv')
    fb.label('sv_edge')
    fb.op('Incr', dst=sv_edge)
    fb.op('JAlways', offset='sv')
    fb.label('svdone')
    fb.op('JSGt', a=sv_ok, b=zi, offset='ord')
    fb.op('JSLte', a=sv_edge, b=zi, offset='ord')
    fb.op('Call2', dst=sd, fun=land, arg0=fac, arg1=ve)
    fb.op('ToSFloat', dst=h, src=sv_edge)
    fb.op('ToSFloat', dst=m, src=svn)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'jlv'), fb.dyn(fac))  # its press is off: no partner waits on it
    _order_change(fb, b, cx, o, 'stop', cancel)
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'abort'), ('why', 'starve'),
                                         ('tgt', ve), ('H', h), ('M', m), ('ph', ph), ('pr%', pr),
                                         ('sd', sd), ('n', svn), ('sa', sa)])  # H armies on the line, M armies in the order
    fb.op('JAlways', offset='ord')
    fb.label('running')
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='ord')
    un = b.field(units, 'length')
    _riding(fb, b, cx, helpers, fac, o, units, 'rride', 'ord')  # in transit: judged once it lands
    # raid power, and the part of it fit to defend (what the contest hunt / vanilla defense would take)
    fb.op('Mov', dst=m, src=zero)
    fb.op('Mov', dst=hp, src=zero)
    u = _army_loop(fb, b, units, un, j, 'u', 'udone')
    fb.op('Call1', dst=p, fun=pw, arg0=u)
    fb.op('Add', dst=m, a=m, b=p)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', u), b=min_life, offset='u')
    fb.op('Add', dst=hp, a=hp, b=p)
    fb.op('JAlways', offset='u')
    fb.label('udone')
    fb.op('Call2', dst=sd, fun=land, arg0=fac, arg1=ve)
    # defend: our besieged structure near the raid needs armies its free defenders lack
    fb.op('JNull', reg=dfs, offset='a_home')
    fb.op('JSLte', a=hp, b=zero, offset='a_home')
    fb.op('Mov', dst=de, src=dfs)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ve, de), b=recall_r, offset='a_home')
    fb.op('Call3', dst=h, fun=threat, arg0=fac, arg1=de, arg2=local)
    cover_at(q, de, False)
    fb.op('Add', dst=h, a=h, b=q)
    cover_at(r, de, True)
    y = _army_loop(fb, b, my_armies, mlen, k, 'df', 'dfdone')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', units, fb.dyn(y)), offset='df')
    fb.op('Mov', dst=dy, src=b.call('ent.Entity.getDistTo', y, de))
    fb.op('JSGt', a=dy, b=gather_r, offset='df')
    fb.op('JNotNull', reg=b.field(y, 'harvestComponent'), offset='df')
    fb.op('JSLte', a=dy, b=local, offset='dfin')  # already there (defending, in a contest hunt or idle)
    fb.op('Call2', dst=ok, fun=free, arg0=y, arg1=orders)
    fb.op('JFalse', cond=ok, offset='df')
    fb.label('dfin')
    fb.op('Call1', dst=p, fun=pw, arg0=y)
    fb.op('Add', dst=r, a=r, b=p)
    fb.op('JAlways', offset='df')
    fb.label('dfdone')
    fb.op('Call2', dst=tf, fun=terrain, arg0=fac, arg1=b.call('ent.Entity.get_zone', de))
    fb.op('Mul', dst=q, a=h, b=enter)
    fb.op('SDiv', dst=q, a=q, b=tf)
    # an Annex only yields when its armies make the defense winnable (hopeless: keep annexing)
    fb.op('JFalse', cond=anx, offset='dfwin')
    fb.op('Add', dst=lim, a=r, b=hp)
    fb.op('JSLt', a=lim, b=q, offset='ord')
    fb.label('dfwin')
    fb.op('JSLt', a=r, b=q, offset='ab_defend')
    # home: hostile armies closer to our land than the raid, and too few of ours at home without it. Off (user: react
    # to an attack on our structures only, `defend` above, which leaves one army to finish an occupation under way;
    # armies merely near our land don't recall a raid: Harkonnen's 9 armies left by Atreides' Cease Fire at Qal-val
    # never took Anna-ram next door, 360k hostile near home vs 66k there)
    fb.label('a_home')
    fb.op('JAlways', offset='a_ann')
    fb.op('JTrue', cond=anx, offset='ord')  # an Annex yields for `defend` only
    fb.op('Add', dst=lim, a=sd, b=home_m)
    fb.op('Call2', dst=hh, fun=home, arg0=fac, arg1=lim)
    fb.op('JSLte', a=hh, b=zero, offset='a_weak')
    fb.op('Call3', dst=ms, fun=homeown, arg0=fac, arg1=lim, arg2=units)
    fb.op('Mul', dst=q, a=ms, b=own_t)
    fb.op('Mul', dst=r, a=hh, b=abort)
    fb.op('JSLt', a=q, b=r, offset='ab_home')
    # weak: still walking and relief arrived at the target (in the fight the vanilla fight retreat decides)
    # annex: a raid of ours (Pillage / Liberate, not an Annex) in Action while an Annex keeps ending for lack of armies (maps `anea` /
    # `anea0`, rules/annexkeep.py: fresh within RAID_ANNEX_FRESH, streak within RAID_ANNEX_MAX, the same window as the launch pass's
    # `annexwait`): vanilla's idle query (AIUnits.getUnits closure f41297) counts an army busy when its order is in Action at a besieged
    # structure whatever the order's priority, so a priority-1 raid keeps its armies from an Annex (prio 3) that would take them from a
    # walking raid (priority below 3 is not busy): Fremen's Liberate of Ulval held 11 armies g1220-1570 (`nlarm` ms 11, 12 `nolaunch`,
    # au 149-295 against Annex costs 116-147). The occupation under way is split, as `defend` does (one army finishes it). The
    # village of the faction our victory response is about (map `vtgt`, the Hegemony leader) stays: taking it is the denial play (user)
    fb.label('a_ann')
    fb.op('JTrue', cond=anx, offset='a_weak')
    fb.op('JNotEq', a=ph, b=b.const('i32', ACTION), offset='a_weak')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rord'), fb.dyn(o)), offset='a_weak')
    anq = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'anea'), fb.dyn(fac))
    fb.op('JNull', reg=anq, offset='a_weak')
    aqt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=aqt, src=anq)
    fb.op('Sub', dst=aqt, a=t, b=aqt)
    fb.op('JSGt', a=aqt, b=b.const('f64', RAID_ANNEX_FRESH), offset='a_weak')
    anq0 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'anea0'), fb.dyn(fac))
    fb.op('JNull', reg=anq0, offset='a_weak')
    fb.op('SafeCast', dst=aqt, src=anq0)
    fb.op('Sub', dst=aqt, a=t, b=aqt)
    fb.op('JSGt', a=aqt, b=b.const('f64', RAID_ANNEX_MAX), offset='a_weak')
    avo = b.call('ent.Entity.get_owner', ve)
    fb.op('JNull', reg=avo, offset='a_ab')
    ald = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac)), 'ent.Faction')
    fb.op('JNull', reg=ald, offset='a_ab')
    fb.op('JEq', a=avo, b=ald, offset='a_weak')
    fb.label('a_ab')
    aus = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=aus, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JAlways', offset='ab_annex')
    fb.label('a_weak')
    # only our own raids (map `rord`): vanilla's sieges were sized by siege-join and are judged by their own rules
    # (siege-engage, drain, fight retreat); the raid's `weak` killed Smugglers' 13-army Liberate of Fasud 2 s after
    # launch (match 2026-10-23 22:01)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rord'), fb.dyn(o)), offset='ord')
    # the launch test scaled by ABORT / ENTER (the policy's enter -> abort gap) on both of its parts: the local side
    # (armies within LOCAL + cover + militia + raiders) at ABORT, everything in REACT_R at ABORT x RAID_FAR / ENTER.
    # A flat ABORT x all of it sat above the launch's RAID_FAR x all of it: Smugglers raided Ash-in at 92.4k vs
    # 132.6k (0.70 > 0.667) and aborted `weak` 1 s later on the same numbers
    fb.op('JSGte', a=ph, b=b.const('i32', REGROUP + 1), offset='ord')
    # the battle forecast with the raid's armies (the launch's final gate) below ABORT
    wfc = fb.reg(cx.t('f64'))
    w_atk = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=w_atk, value=True)
    fb.op('CallN', dst=wfc, fun=helpers['forecast'], args=[fac, ve, raid_fc_window(fb, b, cx, ve), w_atk, units])
    # the forecast's own sides for the abort row (fo / ft): Fremen's Tab-lab Liberate read 1.37 at launch and 0.65 nine
    # game-seconds later (killplan 070433) with no way to tell which side moved (read before the joint call below
    # overwrites the maps)
    wfo, wft = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=wfo, src=zero)
    fb.op('Mov', dst=wft, src=zero)
    _fc_sides(fb, b, cx, fac, wfo, wft, 'aw_sd')
    fb.label('aw_sd')
    # the press: the other plan members pressing this village count as at the launch's final gate (rjf below), else a
    # joint press that launched on their power was dropped `weak` on the first judgement that left them out
    wjq, wjo, wjt = (fb.reg(cx.t('f64')) for _ in range(3))
    wjb = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=wjb, value=True)
    fb.op('Call3', dst=wjq, fun=helpers['joint'], arg0=fac, arg1=ve, arg2=wjb)
    fb.op('JSLte', a=wjq, b=zero, offset='aw_nj')
    _fc_sides(fb, b, cx, fac, wjo, wjt, 'aw_nj')
    fb.op('JSLte', a=wjt, b=zero, offset='aw_nj')
    fb.op('Add', dst=wjo, a=wjo, b=wjq)
    fb.op('SDiv', dst=wfc, a=wjo, b=wjt)
    fb.label('aw_nj')
    # the log's H / M of a `weak` are percent (a ratio logged as an int read 0 / 0 in every row of 134810)
    wfc100, abort100 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mul', dst=wfc100, a=wfc, b=b.const('f64', 100))
    fb.op('Mul', dst=abort100, a=abort, b=b.const('f64', 100))
    fb.op('JSLt', a=wfc, b=abort, offset='ab_weak')
    fb.op('JAlways', offset='ord')
    rel = fb.reg(cx.t('i32'))
    for why, hr, mr in (('defend', h, r), ('home', hh, ms), ('annex', aus, zero), ('weak', wfc100, abort100)):  # weak: the forecast and ABORT it fell below, x100
        fb.label(f'ab_{why}')
        if why != 'weak':  # weak is tested while walking only
            # Action, occupation under way: split instead of cancel (aimod_relunits: armies needing the refill stay,
            # else the weakest; user: "1 unit can always finish things"): a 20k force starting a capture next door no
            # longer costs a pillage at 30%
            fb.op('JNotEq', a=ph, b=b.const('i32', ACTION), offset=f'ab_{why}_stop')
            # what stays must still hold the capture: ENTER x (at-war armies in reach + enemy cover + militia +
            # raiders at it) / terrain (aimod_relunits keep)
            kp = fb.reg(cx.t('f64'))
            their_side(kp, ov)
            fb.op('Mul', dst=kp, a=kp, b=enter)
            fb.op('Call2', dst=tf, fun=terrain, arg0=fac, arg1=b.call('ent.Entity.get_zone', ve))
            fb.op('SDiv', dst=kp, a=kp, b=tf)
            fb.op('Call3', dst=rel, fun=relunits, arg0=o, arg1=fac, arg2=kp)
            fb.op('JSGt', a=rel, b=zi, offset=f'ab_{why}_rel')
            # nobody may leave without losing the capture: it is held, the need stays unanswered (visible in the log)
            _throttle(fb, b, cx, 'rkeep', o, 30, 'ord')
            _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'keep'), ('why', why),
                                                 ('tgt', ve), ('H', hr), ('M', mr), ('pr%', pr), ('n', un), ('sa', sa),
                                                 ('kp', kp)])
            fb.op('JAlways', offset='ord')
            fb.label(f'ab_{why}_rel')
            relf = fb.reg(cx.t('f64'))
            fb.op('ToSFloat', dst=relf, src=rel)
            _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'split'), ('why', why),
                                                 ('tgt', ve), ('H', hr), ('M', mr), ('ph', ph), ('pr%', pr),
                                                 ('sd', sd), ('n', un), ('sa', sa), ('rel', relf)])
            fb.op('JAlways', offset='ord')
            fb.label(f'ab_{why}_stop')
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'jlv'), fb.dyn(fac))  # its press is off: no partner waits on it
        _order_change(fb, b, cx, o, 'stop', cancel)
        _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'abort'), ('why', why),
                                             ('tgt', ve), ('H', hr), ('M', mr), ('ph', ph), ('pr%', pr),
                                             ('sd', sd), ('n', un), ('sa', sa)] +
                ([('fo', wfo), ('ft', wft)] if why == 'weak' else []))  # weak: the forecast's sides (ours / theirs)
        fb.op('JAlways', offset='ord')

    # ---- 2. launch pass: at most one new raid
    fb.label('new')
    raid_launch(b, best_lib, big, cover_at, cx, de, defend, dfs, dy, enter, fac, fb, h, helpers, hh, home_m, homeown, i, idx, j, k, land, lib_s, lim, local, m, militia, mlen, ms, my_armies, neutral, ok, orders, orders_obj, own_t, p, pillage_s, pw, q, r, raid_r, raid_to, raidable, scores, sd, sqr, state, t, t_false, terrain, tf, threat, ve, vlib, y, ye, zero, zi)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
