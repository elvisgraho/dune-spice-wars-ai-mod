"""Rally: gather strength instead of feeding armies one at a time (AI-POLICY §1.6 concentrate, defense).

The failure: Fremen took Atreides' Aeganim with 10 armies (~350k) against Atreides' 7 (~235k, too few even at home
x1.3). Vanilla had no answer between "Defense with enough power" and nothing: 2 armies idled 330 away, 2 stopped 140
short, and 2 kept healing at Sadnin 84 from the siege: Fremen units reached them, they fought (balance 0), fled 26 to
Sadnin, healed, fought again, while another army walked in alone. Safe-heal saw no threat within 80 of Sadnin.

Every RALLY_T s per faction: the danger structure D = our structure on our land with the most at-war power around it
(aimod_react within LOCAL, at least RALLY_MIN_H; active: aimod_threat (arrive variant: movers count only if their path ends there) within FLEE_R minus at-war armies standing still
on their own faction's zone there > 0: someone at it or heading there, not a standoff at the border) that our defenders within RALLY_R (non-harvester armies not on a Military mission) plus our
turret cover there, x terrain, can't beat by ENTER (enough: nothing to do, the contest hunt / vanilla Defense fight
it with everyone). The rally point R = our structure on our land at least RALLY_MIN from D with no at-war power
within RALLY_SAFE, the nearest to D (main base RALLY_MB closer: its guns fight with us; one whose walk from the
defenders' centroid passes within CROSS_R of D, i.e. on the enemy's side, loses to any on their side; never farther than
RALLY_PT_MAX from D: none = no rally). Each defender not fighting
(a fight in contact is the retreat logic's), not on a Defense of a structure farther than RALLY_MIN from D (that fight is its own),
and farther than R's radius + RALLY_AT from R (and, on hostile land, with supply for the walk: SUP_WALK x distance +
SUP_RESERVE): its order (Resupply / Defense / Patrol; never a vanilla Investigate: vanilla re-issues it at once and takes the army out of our Patrol again; never a Resupply of an army below PICK_LIFE: that trip is a real need) is stopped and it walks to the
gather point RALLY_OFF outside R's radius on D's side (a Patrol order to R, prio 0, "Move": vanilla plans the path, shuttles included; a plain Move never flies; an army
whose approach side of R has no move slot (`common._slot_test`), or whose order is refused or emptied at once, falls back to doAction Move; every RALLY_MOVE_T s at most, and an army already in our Patrol to R is
left alone; R's centre is unreachable for a main base: armies were re-sent there every 5 s); a live P_RALLY claim (rules/tasks.py) keeps
it out of vanilla's Resupply / mission picks (aimod_wormheld, claims) while it walks, except a Defense of a structure
farther than RALLY_MIN from D (pick-life wrappers: Atreides' Tuo-tar Defense against a lone raider found 0 candidates
while all armies were held for Tuonah). Map `rly` faction -> D (`rlyt` time):
aimod_unsafe rates every structure within RALLY_MIN of D overwhelming, so vanilla doesn't send heal / flee trips
next to the enemy. Once the gathered force (all within RALLY_R of D) passes ENTER, the rally stops and the contest
hunt (own village besieged) or vanilla's Defense takes them in together. The rally point is kept while it still
qualifies (map `rlyp`). A rally still short after RALLY_GIVEUP s (map `rly0` = since when) commits when the gathered force is at least even
(M >= DEF_HOPE_IN x H, terrain-adjusted; always for a main base): the rally ends, D and its neighbours within LOCAL
(map `rlyk` faction -> committed D) aren't rally targets for RALLY_COOL s (map `rlyc`), vanilla's Defense and the
contest hunt fight it (log act commit). Below even, or judged hopeless (`dhl` < 30 s), it concedes D for RALLY_COOL s
(map `rlygu` structure -> time, `rlyguh` -> the local threat then (aimod_threat within FLEE_R): reopened (log act reopen) as soon
as that same measure drops below CONCEDE_DROP x it, not within CONCEDE_HOLD s of the concession; never a main base; every pass first stops our running Defense orders of a conceded
or hopeless (`dhl` < 30 s) structure, log `dstop`: vanilla's Defense re-sends idle members at the enemy one by one): D and its neighbours within LOCAL (map `rlyg`) can't be picked again, aimod_defend skips it, vanilla's Defense
of it gets no armies (no trickle into a lost cause), and the armies are free for other work (log act giveup).
During a capture race, the forecast and minimum mobile force both use the remaining occupation time
plus CONTEST_SLACK, allowing travel on foot or by shuttle. Commit or concede immediately.
While D's occupation progresses, the rally commits as soon as the gathered force is at least DEF_HOPE_IN x H
(terrain-adjusted; not on a D judged hopeless within 30 s): log act commit why cap (timeout: why time).
Before any of this: when the defenders already within RALLY_HERE of D (+ turrets, x terrain) are at least
DEF_HOPE_IN x H, the rally commits at once (log act here, M = that force, Mall = all within RALLY_R): gathering
elsewhere would walk an army that stands together at D away and back (Harkonnen at Qafiel).
Logs `rally` (D, R, H, M, new dispatches, trips kept and blocked attempts) once per faction per 10 s. In a trap."""
from rules.commands import (
    _move_to, _moving_to_point, _order_change, _patrol_precheck, _patrol_to,
    _safe_pos, _take_army, _world_collide,
)
from rules.travel import SHUTTLE_MIN, SHUTTLE_SOLARI, SH_WALK_MAX_D, require_walk_budget
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.armyclaims import _at_rally_point, _campaign_owned
from rules.defend import _core_stake
from rules.defaf import _struct_has_working_af
from rules.defkeep import ZOMBIE_DEF_COOL, ZOMBIE_DEF_HOLD_T, active_mb_attacked, is_zombie_mb_defense
from rules.vgate import gate_site

INVESTIGATE_T = 7  # AIOrderType Investigate (Basic Military Defense Protect Resupply Discovery Patrol Investigate)

RALLY_FC_T = RALLY_R // CONTEST_SPD  # s: the rally's pick, off and commit tests read the battle forecast at D over this window
RP_FC_T = LOCAL // CONTEST_SPD  # s: the recruit point's forecast window (the fight there is now)
RALLY_HERE_MOB_K = 0.55      # min raw mobile-army / enemy ratio within RALLY_HERE for act=here (blocks static base guns spoofing M >= H)
RALLY_COMMIT_MOB_K = 0.50    # minimum mobile / enemy power for village commits, within the race deadline or RALLY_R
RALLY_MB_LAST_STAND_HP = 0.80  # Main Base life ratio below which act=here bypasses the mobile-power guard for last-stand defense
RALLY_MB_PT_MAX = RALLY_HERE   # max rally point distance (u) when dz is an active Main Base (never march 482u away)
RALLY_KEEP_HOLD_T = 40.0     # s: hold a still-owned, still-safe rlyp through shuttle transit (skip _crosses eviction)
RALLY_AF_MIN = 80.0          # min distance from D for a non-MainBase village with a standing usable Airfield
RALLY_AF_SAFE = 90.0         # safety radius (threat <= 0) for that Airfield village rally point
RALLY_FLIP_MAX_D = 300.0     # max distance (u) a mid-rally rlyp switch may jump while old rlyp is alive/owned & not overwhelmed
RALLY_KEEP_SIEGE_H = RALLY_MIN_H  # threat at old rlyp below this never evicts an active rally point (minor raider/passerby)


def _require_gather_point(fb, b, point, fac, skip):
    """A village can still belong to us during occupation, including a neutral raid."""
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', point), offset=skip)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', point), b=fac, offset=skip)
    zone = b.call('ent.Entity.get_zone', point)
    fb.op('JNull', reg=zone, offset=skip)
    fb.op('JNotEq', a=b.field(zone, 'owner'), b=fac, offset=skip)
    siege = b.field(point, 'siege')
    clear = _uid('rgclear')
    fb.op('JNull', reg=siege, offset=clear)
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.isOccupied', siege), offset=skip)
    fb.label(clear)


def _own_mission(fb, b, cx, a, ok, tag):
    """ok = true when army a is on a Military mission or belongs to the base-kill campaign (armyclaims._campaign_owned): a
    ring / raze army is the campaign's until its go ends, like an army in a Military order: the rally neither counts
    it as a defender nor walks it."""
    u = _uid('om' + tag)
    fb.op('JTrue', cond=ok, offset=u + 'e')
    _campaign_owned(fb, b, cx, a, b.field(_state(fb, b, cx), 'time'), u + 'y', u + 'e')
    fb.label(u + 'y')
    fb.op('Bool', dst=ok, value=True)
    fb.label(u + 'e')


def build_rally(cx, helpers, pw, threat, mission, forecast):
    """aimod_rally(mil, dt) (see module doc)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _tick(fb, b, cx, t, RALLY_T, 'end')
    # a running Defense of a lost cause (map `rlygu`: conceded within RALLY_COOL; `dhl`: aimod_defend judged it
    # hopeless within 30 s) is stopped: vanilla's Defense sends every idle member back at the enemy, so armies the
    # fight retreat pulled out walked back in one by one (Smugglers' 9-army Defense of Qaf-Al'wan vs 640k Fremen ran
    # on in Action after the retreat; a 24% S_Elite and an S_Sneak went back alone and died)
    reason0 = cx.code.types[cx.fn('logic.ai.AIOrder.stop').type.value].definition.args[1].value
    cancel0 = fb.reg(reason0)
    fb.op('MakeEnum', dst=cancel0, construct=CANCEL, args=[])
    dords = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=dords, offset='ds_done')
    dk, dix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    dq = fb.reg(cx.t('f64'))
    dst_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=dk, src=b.field(dords, 'length'))
    b.loop_head('ds')  # backwards: stop() removes the order from the list
    fb.op('JSLte', a=dk, b=b.const('i32', 0), offset='ds_done')
    fb.op('Sub', dst=dk, a=dk, b=b.const('i32', 1))
    do_ = b.as_a(b.call('hl.types.ArrayObj.getDyn', dords, dk), 'logic.ai.AIOrder', 'ds')
    dot = b.field(do_, 'type')
    fb.op('EnumIndex', dst=dix, value=dot)
    fb.op('JNotEq', a=dix, b=b.const('i32', DEFENSE), offset='ds')
    fb.op('EnumField', dst=dst_e, value=dot, construct=DEFENSE, field=0)
    fb.op('JNull', reg=dst_e, offset='ds')
    for mname, lim in (('rlygu', RALLY_COOL), ('dhl', 30)):
        nx = _uid('dsn')
        mv_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mname), fb.dyn(dst_e))
        fb.op('JNull', reg=mv_, offset=nx)
        fb.op('SafeCast', dst=dq, src=mv_)
        fb.op('Sub', dst=dq, a=t, b=dq)
        fb.op('JSLt', a=dq, b=b.const('f64', lim), offset='ds_stop')
        fb.label(nx)
    # Stuck zombie Defense(MainBase) in Action (<= 3 units while MainBase is under attack/damaged and >= 6 combat
    # armies exist): after ZOMBIE_DEF_HOLD_T s, cancel so vanilla spawns a fresh full-strength Defense(MainBase).
    ds_st = b.as_a(dst_e, 'ent.Structure', 'ds')
    is_zombie_mb_defense(fb, b, cx, fac, do_, ds_st, 'ds_zmb', 'ds')
    fb.label('ds_zmb')
    dzmbt = _global_map(fb, b, cx, 'dzmbt')
    zmv = b.call('haxe.ds.ObjectMap.get', dzmbt, fb.dyn(do_))
    fb.op('JNotNull', reg=zmv, offset='ds_zchk')
    b.call('haxe.ds.ObjectMap.set', dzmbt, fb.dyn(do_), fb.dyn(t))
    fb.op('JAlways', offset='ds')
    fb.label('ds_zchk')
    fb.op('SafeCast', dst=dq, src=zmv)
    fb.op('Sub', dst=dq, a=t, b=dq)
    fb.op('JSLt', a=dq, b=b.const('f64', ZOMBIE_DEF_HOLD_T), offset='ds')
    _throttle(fb, b, cx, 'dzomb', dst_e, ZOMBIE_DEF_COOL, 'ds')
    b.call('haxe.ds.ObjectMap.remove', dzmbt, fb.dyn(do_))
    fb.label('ds_stop')
    _order_change(fb, b, cx, do_, 'stop', cancel0)
    _log_ev(fb, b, cx, helpers, 'dstop', [('f', fb.get(fac, 'kind')), ('s', dst_e), ('n', b.field(b.field(do_, 'units'), 'length'))])
    fb.op('JAlways', offset='ds')
    fb.label('ds_done')
    structs = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset='end')
    sn = b.field(structs, 'length')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')
    rly, rlyt = (_global_map(fb, b, cx, n) for n in ('rly', 'rlyt'))
    paused = _global_map(fb, b, cx, 'rlypaused')
    rly0, rlyp, rlypt, rlygu, rlyg, rlyc = (_global_map(fb, b, cx, n) for n in ('rly0', 'rlyp', 'rlypt', 'rlygu', 'rlyg', 'rlyc'))
    gq = fb.reg(cx.t('f64'))
    # the last conceded D (map `rlyg` faction -> D) while within RALLY_COOL: its neighbours within LOCAL face the
    # same stack, no new rally for them either
    gde = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=gde)
    lgv = b.call('haxe.ds.ObjectMap.get', rlyg, fb.dyn(fac))
    fb.op('JNull', reg=lgv, offset='lgdone')
    lgt = b.call('haxe.ds.ObjectMap.get', rlygu, lgv)
    fb.op('JNull', reg=lgt, offset='lgdone')
    fb.op('SafeCast', dst=gq, src=lgt)
    fb.op('Sub', dst=gq, a=t, b=gq)
    fb.op('JSGte', a=gq, b=b.const('f64', RALLY_COOL), offset='lgdone')
    fb.op('SafeCast', dst=gde, src=lgv)
    fb.label('lgdone')
    # the last committed D (map `rlyk` faction -> D, `here` / timeout commit) while within RALLY_COOL: its neighbours
    # within LOCAL face the same stack; a rally for one of them would walk the committed force at D away (vanilla's
    # Defense of D may not have picked them yet: its required ratio re-rolls every 0.5 s)
    gce = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=gce)
    lkv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rlyk'), fb.dyn(fac))
    fb.op('JNull', reg=lkv, offset='lkdone')
    lkt = b.call('haxe.ds.ObjectMap.get', rlyc, lkv)
    fb.op('JNull', reg=lkt, offset='lkdone')
    fb.op('SafeCast', dst=gq, src=lkt)
    fb.op('Sub', dst=gq, a=t, b=gq)
    fb.op('JSGte', a=gq, b=b.const('f64', RALLY_COOL), offset='lkdone')
    fb.op('SafeCast', dst=gce, src=lkv)
    fb.label('lkdone')
    zi = b.const('i32', 0)
    zero = b.const('f64', 0)
    i, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    h, m, p, tf, bh, bm, d, bd, cv, act = (fb.reg(cx.t('f64')) for _ in range(10))
    ok = fb.reg(cx.t('bool'))
    se, dz, rp = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    rr, local = b.const('f64', RALLY_R), b.const('f64', LOCAL)
    nul_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=nul_e)
    t_true, t_false, no_arr = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Bool', dst=t_true, value=True)
    fb.op('Bool', dst=t_false, value=False)
    fb.op('Null', dst=no_arr)

    def our_power(at, dst, lbl, rad=rr, excl=None, into=None, deadline=None):
        """Sum mobile defenders within rad, or within travel time `deadline` during a capture race.
        Skip harvesters and troops gathered at `excl`. Mission armies count only inside
        RALLY_HERE. When supplied, `into` collects the counted armies."""
        fb.op('Mov', dst=dst, src=zero)
        a = _army_loop(fb, b, my_armies, mlen, j, lbl, lbl + 'd')
        fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=lbl)
        if excl is not None:
            _at_rally_point(fb, b, cx, a, excl, t, lbl)
        fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', a, at))
        if deadline is None:
            fb.op('JSGt', a=d, b=rad, offset=lbl)
        fb.op('Call2', dst=ok, fun=mission, arg0=fac, arg1=a)
        _own_mission(fb, b, cx, a, ok, lbl)
        fb.op('JFalse', cond=ok, offset=lbl + 'c')
        fb.op('JSGt', a=d, b=b.const('f64', RALLY_HERE), offset=lbl)
        fb.label(lbl + 'c')
        if deadline is not None:
            arrival = fb.reg(cx.t('f64'))
            fb.op('Call3', dst=arrival, fun=helpers['eta'], arg0=fac, arg1=a, arg2=at)
            fb.op('JSGt', a=arrival, b=deadline, offset=lbl)
        fb.op('Call1', dst=p, fun=pw, arg0=a)
        fb.op('Add', dst=dst, a=dst, b=p)
        if into is not None:
            b.call('hl.types.ArrayObj.push', into, fb.dyn(a))
        fb.op('JAlways', offset=lbl)
        fb.label(lbl + 'd')

    # 1. the danger structure: most at-war power around it, our side short of ENTER (x RALLY_HYST while one runs)
    need = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=need, src=_ratio(fb, b, ENTER))
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', rly, fb.dyn(fac)), offset='hy')
    fb.op('Mul', dst=need, a=need, b=_ratio(fb, b, RALLY_HYST))
    fb.label('hy')
    fb.op('Null', dst=dz)
    fb.op('Mov', dst=bh, src=zero)
    fb.op('Mov', dst=bm, src=zero)
    best_mb, s_mb = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    best_mb_lr, s_lr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Bool', dst=best_mb, value=False)
    fb.op('Mov', dst=best_mb_lr, src=b.const('f64', 2.0))
    fb.op('Mov', dst=s_lr, src=b.const('f64', 2.0))
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('s')
    fb.op('JSGte', a=i, b=sn, offset='sdone')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', structs, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset='s')
    fb.op('Mov', dst=se, src=s)
    z = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=z, offset='s')
    fb.op('JNotEq', a=b.field(z, 'owner'), b=fac, offset='s')  # on our land
    # occupied only by raiders (rebels, a raid: no besieging / occupying faction): the contest hunt's and vanilla
    # Defense's, never a rally posture. Their side here was the forecast over RALLY_FC_T: the Fremen held in a fight at
    # Alifin 250-400 from Rabnah (734k against rebels worth 90k) made Rabnah the danger structure, walked the armies
    # standing beside the rebels 390 north to Sha-dud and conceded it twice (`race` late, g2878 / g2970): the village
    # stayed occupied the rest of the match. A faction army that comes to it besieges it: then it is a danger structure
    rsg = b.field(s, 'siege')
    fb.op('JNull', reg=rsg, offset='rsok')
    fb.op('JFalse', cond=b.field(rsg, 'isUnderSiege'), offset='rsok')
    fb.op('JNotNull', reg=b.field(rsg, 'besiegingFaction'), offset='rsok')
    fb.op('JNotNull', reg=b.call('ent.comp.SiegeComponent.getOccupierFaction', rsg), offset='rsok')
    fb.op('JAlways', offset='s')
    fb.label('rsok')
    # given up less than RALLY_COOL s ago (map `rlygu` structure -> time): conceded, the armies do other things
    guv = b.call('haxe.ds.ObjectMap.get', rlygu, fb.dyn(se))
    fb.op('JNull', reg=guv, offset='sgu')
    fb.op('SafeCast', dst=gq, src=guv)
    fb.op('Sub', dst=gq, a=t, b=gq)
    fb.op('JSGte', a=gq, b=b.const('f64', RALLY_COOL), offset='sgu')
    # reopened: the threat that made us concede has left (now < CONCEDE_DROP x their side then): the concession ends,
    # so vanilla's Defense, the contest hunt and the rally may take it back (Smugglers conceded Nunmah to 905k of
    # Fremen; Fremen left and a 23-power remnant finished the liberation inside the cooldown, match 2026-10-24 late)
    # ... but not within CONCEDE_HOLD s of the concession (one empty reading as the stack steps out of FLEE_R reopened
    # Smugglers' remote Nun-Al'khelon 15-22 s after each give-up, twice, armies walking back and forth)
    fb.op('JSLt', a=gq, b=b.const('f64', CONCEDE_HOLD), offset='s')
    ghv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rlyguh'), fb.dyn(se))
    fb.op('JNull', reg=ghv, offset='s')
    gh0, gh1 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gh0, src=ghv)
    fb.op('Mul', dst=gh0, a=gh0, b=_ratio(fb, b, CONCEDE_DROP))
    fb.op('Call3', dst=gh1, fun=threat, arg0=fac, arg1=se, arg2=b.const('f64', FLEE_R))
    fb.op('JSGte', a=gh1, b=gh0, offset='s')
    b.call('haxe.ds.ObjectMap.remove', rlygu, fb.dyn(se))
    _log_ev(fb, b, cx, helpers, 'rally', [('f', fb.get(fac, 'kind')), ('act', 'reopen'), ('s', se), ('H', gh1)])
    fb.label('sgu')
    # committed less than RALLY_COOL s ago (map `rlyc`): the gathered force is fighting it, no new rally
    cmv = b.call('haxe.ds.ObjectMap.get', rlyc, fb.dyn(se))
    fb.op('JNull', reg=cmv, offset='sgc')
    fb.op('SafeCast', dst=gq, src=cmv)
    fb.op('Sub', dst=gq, a=t, b=gq)
    fb.op('JSLt', a=gq, b=b.const('f64', RALLY_COOL), offset='s')
    fb.label('sgc')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset='sgn')  # the capital always rallies
    fb.op('JNull', reg=gde, offset='sgk')
    fb.op('JSLt', a=b.call('ent.Entity.getDistTo', se, gde), b=local, offset='s')
    fb.label('sgk')
    fb.op('JNull', reg=gce, offset='sgn')
    fb.op('JSLt', a=b.call('ent.Entity.getDistTo', se, gce), b=local, offset='s')
    fb.label('sgn')
    # nobody at it or heading there: no danger (the cheap gate before the forecast; the active test below refines it)
    fb.op('Call3', dst=act, fun=threat, arg0=fac, arg1=se, arg2=b.const('f64', FLEE_R))
    fb.op('JSLte', a=act, b=zero, offset='s')
    # both sides from the battle forecast at it over RALLY_FC_T, the window the rally's commit tests read (ARCHITECTURE-
    # PLAN step 1; was aimod_react within LOCAL + at-war cover vs our armies within RALLY_R + our cover x terrain: the
    # pick and the commit judged one fight on two measures). Theirs: who can be there, at-war turret cover (as
    # aimod_defend's hopeless test: Smugglers at Tuo-Al'waz once counted Ash-bat's battery on one side only); ours:
    # who arrives in time (Military missions only within RALLY_HERE), our cover, D's militia, x terrain
    dfc = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=dfc, fun=forecast, args=[fac, se, b.const('f64', RALLY_FC_T), t_false, no_arr])
    _fc_sides(fb, b, cx, fac, m, h, 's')
    fb.op('JSLt', a=h, b=b.const('f64', RALLY_MIN_H), offset='s')
    # Any qualifying active Main Base strictly beats any non-MainBase village; between two active Main Bases,
    # lower lifeRatio wins (tie-break: higher threat h).
    fb.op('Mov', dst=s_mb, src=b.call('ent.Structure.get_isActiveMainBase', s))
    fb.op('JTrue', cond=s_mb, offset='s_mb_cmp')
    fb.op('JTrue', cond=best_mb, offset='s')
    fb.op('JSLte', a=h, b=bh, offset='s')
    fb.op('JAlways', offset='s_cmp_ok')
    fb.label('s_mb_cmp')
    fb.op('Mov', dst=s_lr, src=b.call('ent.Entity.get_lifeRatio', se))
    fb.op('JFalse', cond=best_mb, offset='s_cmp_ok')
    fb.op('JSGt', a=s_lr, b=best_mb_lr, offset='s')
    fb.op('JSLt', a=s_lr, b=best_mb_lr, offset='s_cmp_ok')
    fb.op('JSLte', a=h, b=bh, offset='s')
    fb.label('s_cmp_ok')
    # active: an at-war army at it (FLEE_R) or heading there; a stack idling at its own border is a standoff, not
    # an attack (Smugglers walked 8 armies Shariyah -> Tuek -> Shariyah every 30-60 s: vanilla Patrol out, rally
    # home, for Atreides armies standing at Hadnin 113 away): `act` was read above
    # ... minus at-war armies standing still on their own land: a border standoff, not an attack (Atreides' 7 armies
    # idled 90 from Qafmah on their zone; Smugglers rallied, gave up and rallied again for minutes while vanilla
    # Patrols walked the same armies to Hul-Al'ha)
    sarr = b.field(_state(fb, b, cx), 'armies')
    fb.op('JNull', reg=sarr, offset='sok')
    sk = fb.reg(cx.t('i32'))
    sx = _army_loop(fb, b, sarr, b.field(sarr, 'length'), sk, 'so', 'sok')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', sx, fac), offset='so')  # fog: unseen ones stay counted
    sxo = b.call('ent.Entity.get_owner', sx)
    spe_t = cx.code.types[cx.fn('ent.MobileEntity.getCurrentPathEnd').type.value].definition.ret.value
    spe = fb.reg(spe_t)
    fb.op('JNotNull', reg=sxo, offset='so_ow')
    # ... and neutral raiders on us (rebels of a rebelling village, marauders): raider sieges are the contest hunt's
    # and vanilla Defense's, not a rally posture. Rebels at Harkonnen's Tab-esek, with Atreides' stack standing 82
    # away, made a rally -> giveup -> `dstop` of the Defense against the rebels every ~150 s: the rebellion never ended
    srd = b.field(sx, 'raid')
    fb.op('JNull', reg=srd, offset='so')
    fb.op('JNotEq', a=b.field(srd, 'targetFaction'), b=fac, offset='so')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', sx, se), b=b.const('f64', FLEE_R), offset='so_sub')
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', sx), offset='so')
    fb.op('Mov', dst=spe, src=b.call('ent.MobileEntity.getCurrentPathEnd', sx))
    fb.op('JNull', reg=spe, offset='so')
    fb.op('JAlways', offset='so_pe')
    fb.label('so_ow')
    # our own armies first: areAtWar(us, us) logs a vanilla warning + entity dump per call (12k in one match log)
    fb.op('JEq', a=sxo, b=fac, offset='so')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), fac, sxo), offset='so')
    sxz = b.call('ent.Entity.get_zone', sx)
    fb.op('JNull', reg=sxz, offset='so')
    fb.op('JNotEq', a=b.field(sxz, 'owner'), b=sxo, offset='so')
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', sx), offset='so_st')
    # a mover whose path ends on its own land too shuffles inside it (Patrol / Resupply at its border village):
    # Atreides' stack at Nundad, 82 from Harkonnen's Tab-esek, kept Harkonnen in rally -> giveup -> rally all match
    fb.op('Mov', dst=spe, src=b.call('ent.MobileEntity.getCurrentPathEnd', sx))
    fb.op('JNull', reg=spe, offset='so')
    sgs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=sgs, **{'global': cx.global_of('$Game')})
    swd = b.field(b.field(sgs, 'inst'), 'world')
    fb.op('JNull', reg=swd, offset='so')
    spz = b.call('world.World.getZoneAt', swd, b.field(spe, 'x'), b.field(spe, 'y'))
    fb.op('JNull', reg=spz, offset='so')
    fb.op('JNotEq', a=b.field(spz, 'owner'), b=sxo, offset='so')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', sx, se), b=b.const('f64', FLEE_R), offset='so_sub')
    fb.label('so_pe')
    sdx, sdy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # not near yet: counted only if its path ends within FLEE_R
    fb.op('Sub', dst=sdx, a=b.field(spe, 'x'), b=b.field(se, 'posx'))
    fb.op('Sub', dst=sdy, a=b.field(spe, 'y'), b=b.field(se, 'posy'))
    fb.op('Mul', dst=sdx, a=sdx, b=sdx)
    fb.op('Mul', dst=sdy, a=sdy, b=sdy)
    fb.op('Add', dst=sdx, a=sdx, b=sdy)
    fb.op('JSGt', a=sdx, b=b.const('f64', FLEE_R * FLEE_R), offset='so')
    fb.op('JAlways', offset='so_sub')
    fb.label('so_st')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', sx, se), b=b.const('f64', FLEE_R), offset='so')
    fb.label('so_sub')
    fb.op('Call1', dst=p, fun=pw, arg0=sx)
    fb.op('Sub', dst=act, a=act, b=p)
    fb.op('JAlways', offset='so')
    fb.label('sok')
    fb.op('JSLte', a=act, b=zero, offset='s')
    fb.op('JFalse', cond=s_mb, offset='s_dfc')
    active_mb_attacked(fb, b, cx, s, 's_win', 's_dfc')
    fb.label('s_dfc')
    fb.op('JSGte', a=dfc, b=need, offset='s')  # enough to fight it with everyone: not a rally
    fb.label('s_win')
    fb.op('Mov', dst=bh, src=h)
    fb.op('Mov', dst=bm, src=m)
    fb.op('Mov', dst=dz, src=se)
    fb.op('Mov', dst=best_mb, src=s_mb)
    fb.op('JFalse', cond=s_mb, offset='s')
    fb.op('Mov', dst=best_mb_lr, src=s_lr)
    fb.op('JAlways', offset='s')
    fb.label('sdone')
    fb.op('JNull', reg=dz, offset='off')
    # the stake of D (aimod_stake: its Hegemony weight lowers every bar below, 0.5 at a special-region village): hin = the
    # "at least even" bar, DEF_HOPE_IN x stake (Atreides gave up Aldalus at 0.88 and 0.71 of 16 Smugglers armies)
    hin = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hin, src=_ratio(fb, b, DEF_HOPE_IN))
    cmin = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cmin, src=_ratio(fb, b, DEF_HOPE_IN))
    hsk = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hsk, src=b.const('f64', 1))
    dz_mb = fb.reg(cx.t('bool'))
    dz_mb_dying = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=dz_mb, value=False)
    fb.op('Bool', dst=dz_mb_dying, value=False)
    dzst = b.as_a(dz, 'ent.Structure', 'nostake')
    fb.op('Mov', dst=dz_mb, src=b.call('ent.Structure.get_isMainBase', dzst))
    fb.op('JFalse', cond=dz_mb, offset='dz_mb_d')
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', dz), b=b.const('f64', RALLY_MB_LAST_STAND_HP), offset='dz_mb_d')
    fb.op('Bool', dst=dz_mb_dying, value=True)
    fb.label('dz_mb_d')
    fb.op('Call1', dst=hsk, fun=helpers['stake'], arg0=dzst)
    _core_stake(fb, b, cx, fac, dzst, hsk)
    fb.op('Mul', dst=hin, a=hin, b=hsk)
    fb.label('nostake')
    # Raw mobile defender power (excluding static base guns / turrets / militia / terrain) guards
    # village field commits and act=here against static structure cover (e.g. 600k Main Base guns) masking a tiny army.
    mob_all, mob_req, hmob = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=mob_all, src=zero)
    fb.op('Mov', dst=mob_req, src=zero)
    fb.op('Mov', dst=hmob, src=zero)
    # task board (rules/board.py): the danger structure, posted (a rally launches nothing itself)
    rbf = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rbf, src=b.const('f64', 0))
    fb.op('JSLte', a=bh, b=zero, offset='rb_z')
    fb.op('SDiv', dst=rbf, a=bm, b=bh)
    fb.label('rb_z')
    _bd = fb.reg(cx.t('bool'))
    _bk = fb.reg(cx.t('String'))
    fb.op('Mov', dst=_bk, src=fb.string('rally'))
    _bT = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=_bT, src=b.const('f64', RALLY_FC_T))
    _ba = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=_ba)
    _bq = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=_bq, value=False)
    _be = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=_be, src=dz)
    fb.op('CallN', dst=_bd, fun=helpers['board'], args=[fac, _bk, _be, rbf, _bT, _ba, _bq])

    # race (user: defense decisions must weigh arrival time): once D's capture progresses, gathering is too slow by
    # definition. Only defenders that reach D before the deadline (_cap_rem + CONTEST_SLACK) count, with our
    # turrets there, x terrain: at least DEF_HOPE_IN x their side -> commit now (they go straight in), else concede
    # now and free the armies. Smugglers committed for Dalsud 67 s before Harkonnen's Liberate ended, from Tuek, and
    # gathered for Qalnin at Aeg-tar until it was lost (match 2026-10-23 19:32). Main bases can't be captured: skipped
    cwhy = fb.reg(cx.t('String'))  # the commit's reason (log)
    # Active Main Base under attack or damaged: never rally away from it — jump directly to gcommit so rlyc
    # triggers allIn (picks.py) and pulls all available defenders straight to fight alongside its guns.
    fb.op('JFalse', cond=dz_mb, offset='mb_nocommit')
    active_mb_attacked(fb, b, cx, dzst, 'mb_commit', 'mb_nocommit')
    fb.label('mb_commit')
    fb.op('Mov', dst=cwhy, src=fb.string('mb'))
    fb.op('JAlways', offset='gcommit')
    fb.label('mb_nocommit')
    rs = b.as_a(dz, 'ent.Structure', 'norace')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', rs), offset='norace')
    rrem, _rp = _cap_rem(fb, b, cx, rs, t, 'norace', 'norace')
    # the battle forecast at D within the remaining time (rules/forecast.py: their armies that can be there, their
    # cover; ours that arrive in time, walking or flying, our cover and D's militia, x terrain)
    lim, fc = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Add', dst=lim, a=rrem, b=b.const('f64', CONTEST_SLACK))
    fb.op('CallN', dst=fc, fun=forecast, args=[fac, dz, lim, t_false, no_arr])
    _fc_sides(fb, b, cx, fac, bm, bh, 'norace')
    # Apply the forecast's arrival window to the mobile minimum too. Static cover can
    # win the ratio even when most of the nearby army will arrive after the capture.
    our_power(dz, mob_all, 'rmob', deadline=lim)
    rwhy = fb.reg(cx.t('String'))
    fb.op('Mov', dst=rwhy, src=fb.string('late'))
    # Replaceable village race commit: require M >= H (cmin) AND sufficient mobile army power (mob_all >= RALLY_COMMIT_MOB_K * H)
    # so stake/early discounts or adjacent base guns never march an outnumbered army into a wipe.
    fb.op('JSLt', a=fc, b=cmin, offset='rlog')
    fb.op('Mul', dst=mob_req, a=bh, b=_ratio(fb, b, RALLY_COMMIT_MOB_K))
    fb.op('JSLt', a=mob_all, b=mob_req, offset='rlog')
    fb.op('Mov', dst=rwhy, src=fb.string('race'))
    fb.label('rlog')
    _throttle(fb, b, cx, 'rrace', dz, 10, 'rgo')
    _log_ev(fb, b, cx, helpers, 'rally', [('f', fb.get(fac, 'kind')), ('act', 'race'), ('s', dz), ('H', bh),
                                          ('M', bm), ('mobile', mob_all), ('rem', rrem), ('why', rwhy)])
    fb.label('rgo')
    fb.op('JSLt', a=fc, b=cmin, offset='gcede')
    fb.op('Mul', dst=mob_req, a=bh, b=_ratio(fb, b, RALLY_COMMIT_MOB_K))
    fb.op('JSLt', a=mob_all, b=mob_req, offset='gcede')
    fb.op('Mov', dst=cwhy, src=fb.string('race'))
    fb.op('JAlways', offset='gcommit')
    fb.label('norace')
    our_power(dz, mob_all, 'cmob')
    # the defenders already at D (within RALLY_HERE) + our turrets there, x terrain, are at least even: fight it
    # now with them, the rest walks in (same commit as below, without the wait). Gathering elsewhere would walk an
    # army that is already together away from D and back: Harkonnen's 21 armies (1.28M vs 0.75-1.0M Fremen, all
    # within 170 of Qafiel) rallied to Had-tah, then Carthag 530 away, came back after the 60 s commit in three
    # waves 150 apart and lost the front ones at raw 0-20 (and again at 52:44 with 10 armies at the village)
    # never on a D aimod_defend judged hopeless within 30 s (map `dhl`, its own measure): its Defense would be
    # stopped by the dstop pass above every 2 s while RALLY_COOL keeps the rally off: armies idle at D
    hdv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dhl'), fb.dyn(dz))
    fb.op('JNull', reg=hdv, offset='hdok')
    fb.op('SafeCast', dst=gq, src=hdv)
    fb.op('Sub', dst=gq, a=t, b=gq)
    fb.op('JSLt', a=gq, b=b.const('f64', 30), offset='nothere')
    fb.label('hdok')
    # not the armies standing at the running rally point (the gathered force: Tabr, 236 from Grim-po)
    hrp = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=hrp)
    hpv = b.call('haxe.ds.ObjectMap.get', rlyp, fb.dyn(fac))
    fb.op('JNull', reg=hpv, offset='hrpn')
    previous = b.call('haxe.ds.ObjectMap.get', rly, fb.dyn(fac))
    fb.op('JNull', reg=previous, offset='hrpn')
    # The old gather point can itself come under attack, or belong to a different front.
    fb.op('JEq', a=hpv, b=fb.dyn(dz), offset='hrpn')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', b.cast(previous, 'ent.Entity'), dz), b=local, offset='hrpn')
    fb.op('SafeCast', dst=hrp, src=hpv)
    fb.label('hrpn')
    # the battle forecast at D (defend, RALLY_FC_T: their side as the pick read it) with only these armies (the
    # forecast adds our turrets at D, D's own included: aimod_cover silences a village under a faction's siege by
    # itself, and excluding D dropped a main base's guns, whose defenders the rally then walked away; D's militia;
    # x terrain) >= DEF_HOPE_IN (rules/forecast.py; was the same sum against the pick's side)
    harr = _new_array(fb, b, cx)
    our_power(dz, hmob, 'hp', b.const('f64', RALLY_HERE), hrp, into=harr)
    hfc = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=hfc, fun=forecast, args=[fac, dz, b.const('f64', RALLY_FC_T), t_false, harr])
    _fc_sides(fb, b, cx, fac, m, p, 'nothere')
    fb.op('JSLt', a=hfc, b=cmin, offset='nothere')
    # Guard against static structure cover (e.g. 600k Main Base guns) making a tiny mobile army commit into a wipe;
    # bypass only for a genuine Main Base last stand (Main Base already losing HP below RALLY_MB_LAST_STAND_HP).
    fb.op('JTrue', cond=dz_mb_dying, offset='here_go')
    fb.op('Mul', dst=mob_req, a=p, b=_ratio(fb, b, RALLY_HERE_MOB_K))
    fb.op('JSLt', a=hmob, b=mob_req, offset='nothere')
    fb.label('here_go')
    b.call('haxe.ds.ObjectMap.set', rlyc, fb.dyn(dz), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rlyk'), fb.dyn(fac), fb.dyn(dz))
    for mp in (rly, rly0, rlyp, rlypt):
        b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'rally', [('f', fb.get(fac, 'kind')), ('act', 'here'), ('s', dz), ('H', bh),
                                          ('M', m), ('Mall', bm)])
    fb.op('JAlways', offset='end')
    fb.label('nothere')
    # a rally running RALLY_GIVEUP s (map `rly0` = since when in this area) and still short (a running rally is
    # short by definition: the gathered force would have ended it): concede D for RALLY_COOL s instead of holding
    # every army for strength that never comes (Atreides rallied 4.5 min for Tuonah, 607k vs 600-900k Fremen,
    # while a raider hit Tuo-tar)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', rly, fb.dyn(fac)), offset='gnew')
    g0 = b.call('haxe.ds.ObjectMap.get', rly0, fb.dyn(fac))
    fb.op('JNull', reg=g0, offset='gnew')
    # D's capture is under way (occupation progress > 0): commit as soon as the gathered force is at least even
    # (terrain-adjusted, the timeout's measure), not at ENTER x RALLY_HYST or the timeout: the gathering costs the
    # village (Fremen held 443-468k vs 340-376k at Grimpo from 14:24 and committed at the 15:04 timeout, 30 s before
    # Smugglers' Liberate ended; user). Never on a D judged hopeless within 30 s (as `here`)
    fb.op('Mov', dst=cwhy, src=fb.string('time'))
    dzs = b.as_a(dz, 'ent.Structure', 'gtime')
    dsg = b.field(dzs, 'siege')
    fb.op('JNull', reg=dsg, offset='gtime')
    fb.op('JSLte', a=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', dsg), b=zero, offset='gtime')
    cdv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dhl'), fb.dyn(dz))
    fb.op('JNull', reg=cdv, offset='gcap_h')
    cq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cq, src=cdv)
    fb.op('Sub', dst=cq, a=t, b=cq)
    fb.op('JSLt', a=cq, b=b.const('f64', 30), offset='gtime')
    fb.label('gcap_h')
    # the battle forecast at D within RALLY_FC_T (everyone who can be there in that time, both sides)
    gfc = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=gfc, fun=forecast, args=[fac, dz, b.const('f64', RALLY_FC_T), t_false, no_arr])
    _fc_sides(fb, b, cx, fac, bm, bh, 'gtime')
    fb.op('JSLt', a=gfc, b=cmin, offset='gtime')
    fb.op('JTrue', cond=dz_mb_dying, offset='gcap_go')
    fb.op('Mul', dst=mob_req, a=bh, b=_ratio(fb, b, RALLY_COMMIT_MOB_K))
    fb.op('JSLt', a=mob_all, b=mob_req, offset='gtime')
    fb.label('gcap_go')
    fb.op('Mov', dst=cwhy, src=fb.string('cap'))
    fb.op('JAlways', offset='gcommit')
    fb.label('gtime')
    # the clock is for D's neighbourhood (the commit / concession covers D and its neighbours within LOCAL): a D more
    # than LOCAL from the one the running rally had last pass starts its own RALLY_GIVEUP (113 timeout decisions in 5
    # archives, 2026-12-16: 20 fell on a D whose neighbourhood had been on the clock under 45 s, 7 of them commits
    # with the force still gathering at, or walking to, the other D's point; Atreides' Ulval was conceded at 0.80
    # one second after becoming D)
    rdv = b.call('haxe.ds.ObjectMap.get', rly, fb.dyn(fac))
    fb.op('JNull', reg=rdv, offset='gclk')
    pde = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=pde, src=rdv)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', pde, dz), b=local, offset='gclk')
    fb.op('JAlways', offset='g0set')
    fb.label('gclk')
    fb.op('SafeCast', dst=gq, src=g0)
    fb.op('Sub', dst=gq, a=t, b=gq)
    fb.op('JSLte', a=gq, b=b.const('f64', RALLY_GIVEUP), offset='gkeep')
    # at least even (terrain-adjusted, as the hopeless test): commit, the gathered force fights it (Smugglers had 334k
    # vs Atreides' 284k at Qafmah, gave up for not reaching 1.7x, and its Defense got no armies while the pillage
    # ran); below even: concede (never the capital: a main base commits)
    # judged hopeless by aimod_defend within 30 s (map `dhl`, never a main base): concede, as for `here` (a commit
    # would leave the armies idle at D: dstop ends its Defense every pass while RALLY_COOL keeps the rally off)
    gdv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dhl'), fb.dyn(dz))
    fb.op('JNull', reg=gdv, offset='gnoh')
    fb.op('SafeCast', dst=gq, src=gdv)
    fb.op('Sub', dst=gq, a=t, b=gq)
    fb.op('JSLt', a=gq, b=b.const('f64', 30), offset='gcede')
    fb.label('gnoh')
    gfc2 = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=gfc2, fun=forecast, args=[fac, dz, b.const('f64', RALLY_FC_T), t_false, no_arr])
    _fc_sides(fb, b, cx, fac, bm, bh, 'gcede')
    fb.op('JTrue', cond=dz_mb, offset='gcommit')
    fb.op('JSLt', a=gfc2, b=cmin, offset='gcede')
    fb.op('Mul', dst=mob_req, a=bh, b=_ratio(fb, b, RALLY_COMMIT_MOB_K))
    fb.op('JSGte', a=mob_all, b=mob_req, offset='gcommit')
    fb.label('gcede')
    b.call('haxe.ds.ObjectMap.set', rlygu, fb.dyn(dz), fb.dyn(t))
    # the local threat when conceded, the same measure the reopen test reads (the forecast's side counts everything
    # that can arrive within its horizon: Guntar was conceded to 1.46M and reopened 2 s later at 247k local, 39 x)
    ghc = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=ghc, fun=threat, arg0=fac, arg1=dz, arg2=b.const('f64', FLEE_R))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rlyguh'), fb.dyn(dz), fb.dyn(ghc))
    b.call('haxe.ds.ObjectMap.set', rlyg, fb.dyn(fac), fb.dyn(dz))
    for mp in (rly, rly0, rlyp, rlypt):
        b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'rally', [('f', fb.get(fac, 'kind')), ('act', 'giveup'), ('s', dz), ('H', bh),
                                          ('M', bm)])
    fb.op('JAlways', offset='end')
    fb.label('gcommit')
    b.call('haxe.ds.ObjectMap.set', rlyc, fb.dyn(dz), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rlyk'), fb.dyn(fac), fb.dyn(dz))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'dhl'), fb.dyn(dz))
    for mp in (rly, rly0, rlyp, rlypt):
        b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'rally', [('f', fb.get(fac, 'kind')), ('act', 'commit'), ('s', dz), ('H', bh),
                                          ('M', bm), ('why', cwhy)])
    fb.op('JAlways', offset='end')
    fb.label('gnew')
    # A nearby rally back on within RALLY_RESUME s of its last qualifying pass keeps its clock: Smugglers
    # at Ashtar went rally / off / rally every 12-24 s for 2.5 min (23:54-26:16) and never reached RALLY_GIVEUP
    r0v = b.call('haxe.ds.ObjectMap.get', rly0, fb.dyn(fac))
    fb.op('JNull', reg=r0v, offset='g0set')
    prior = b.call('haxe.ds.ObjectMap.get', paused, fb.dyn(fac))
    fb.op('JNull', reg=prior, offset='g0set')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', b.cast(prior, 'ent.Entity'), dz), b=local, offset='g0set')
    rtv = b.call('haxe.ds.ObjectMap.get', rlyt, fb.dyn(fac))
    fb.op('JNull', reg=rtv, offset='g0set')
    fb.op('SafeCast', dst=gq, src=rtv)
    fb.op('Sub', dst=gq, a=t, b=gq)
    fb.op('JSLt', a=gq, b=b.const('f64', RALLY_RESUME), offset='gkeep')
    fb.label('g0set')
    b.call('haxe.ds.ObjectMap.set', rly0, fb.dyn(fac), fb.dyn(t))
    # Re-evaluate the gather point without the old front's transit hold and switch distance limit.
    for mp in (rlyp, rlypt):
        b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
    fb.label('gkeep')
    b.call('haxe.ds.ObjectMap.set', rly, fb.dyn(fac), fb.dyn(dz))
    b.call('haxe.ds.ObjectMap.set', rlyt, fb.dyn(fac), fb.dyn(t))
    # 2a. where the defenders stand (centroid of our non-harvester armies within RALLY_R of D): a rally point whose
    # walk from there passes D is on the enemy's side (Fremen liberating Tsimlat: Harkonnen's point Had-Al'riyah lay
    # behind them, the defenders stood at Tabiel / Carthag)
    gx, gy, gc = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    dpx, dpy, rpx, rpy = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=gx, src=zero)
    fb.op('Mov', dst=gy, src=zero)
    fb.op('Mov', dst=gc, src=zero)
    one = b.const('f64', 1)
    ga = _army_loop(fb, b, my_armies, mlen, j, 'gc', 'gcd')
    fb.op('JNotNull', reg=b.field(ga, 'harvestComponent'), offset='gc')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ga, dz), b=rr, offset='gc')
    fb.op('Add', dst=gx, a=gx, b=b.field(ga, 'posx'))
    fb.op('Add', dst=gy, a=gy, b=b.field(ga, 'posy'))
    fb.op('Add', dst=gc, a=gc, b=one)
    fb.op('JAlways', offset='gc')
    fb.label('gcd')
    fb.op('JSLte', a=gc, b=zero, offset='gcz')
    fb.op('SDiv', dst=gx, a=gx, b=gc)
    fb.op('SDiv', dst=gy, a=gy, b=gc)
    fb.label('gcz')
    fb.op('Mov', dst=dpx, src=b.field(dz, 'posx'))
    fb.op('Mov', dst=dpy, src=b.field(dz, 'posy'))
    # 2. the rally point: the last one while it still qualifies (map `rlyp`: armies don't walk between points as
    # the enemy moves: Atreides' went Arrakeen -> Pelsan -> Ultah -> Fondad -> Ursan in 3 min), else the nearest
    fb.op('Null', dst=rp)
    rpt_max = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rpt_max, src=b.const('f64', RALLY_PT_MAX))
    fb.op('JFalse', cond=dz_mb, offset='rpt_m_ok')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', dzst), offset='rpt_m_ok')
    fb.op('Mov', dst=rpt_max, src=b.const('f64', RALLY_MB_PT_MAX))
    fb.label('rpt_m_ok')
    old_rp = fb.reg(cx.t('ent.Entity'))
    old_ok = fb.reg(cx.t('bool'))
    fb.op('Null', dst=old_rp)
    fb.op('Bool', dst=old_ok, value=False)
    pv = b.call('haxe.ds.ObjectMap.get', rlyp, fb.dyn(fac))
    fb.op('JNull', reg=pv, offset='rnew')
    rks = b.cast(pv, 'ent.Structure')
    _require_gather_point(fb, b, rks, fac, 'rnew')
    fb.op('Mov', dst=se, src=rks)
    rmin, rsafe = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rmin, src=b.const('f64', RALLY_MIN))
    fb.op('Mov', dst=rsafe, src=b.const('f64', RALLY_SAFE))
    fb.op('JTrue', cond=b.call('ent.Structure.get_isActiveMainBase', rks), offset='rk_chk')
    _struct_has_working_af(fb, b, cx, rks, fac, 'rk_af', 'rk_chk')
    fb.label('rk_af')
    fb.op('Mov', dst=rmin, src=b.const('f64', RALLY_AF_MIN))
    fb.op('Mov', dst=rsafe, src=b.const('f64', RALLY_AF_SAFE))
    fb.label('rk_chk')
    rkd = b.call('ent.Entity.getDistTo', se, dz)
    fb.op('JSLt', a=rkd, b=rmin, offset='rnew')
    fb.op('JSGt', a=rkd, b=rpt_max, offset='rnew')
    fb.op('Call3', dst=h, fun=threat, arg0=fac, arg1=se, arg2=rsafe)
    fb.op('JSLte', a=h, b=zero, offset='rk_safe')
    # Threat near old rlyp: evict only under direct overwhelming siege (h >= RALLY_KEEP_SIEGE_H and forecast < hin);
    # lone raiders/passersby do not flip a live rally 640u across the map mid-shuttle.
    fb.op('JSLt', a=h, b=b.const('f64', RALLY_KEEP_SIEGE_H), offset='rk_safe')
    rkfc = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=rkfc, fun=forecast, args=[fac, se, b.const('f64', RP_FC_T), t_false, no_arr])
    fb.op('JSLt', a=rkfc, b=hin, offset='rnew')
    fb.label('rk_safe')
    fb.op('Mov', dst=old_rp, src=se)
    fb.op('Bool', dst=old_ok, value=True)
    fb.op('JSLte', a=gc, b=zero, offset='rkeep')
    # Hold a still-owned, still-safe `rlyp` across shuttle transit (within RALLY_KEEP_HOLD_T of `rlypt`, or while
    # any army still has an active `Patrol(se)`): airborne armies are excluded from centroid `(gx, gy)`, which
    # otherwise caused `_crosses` to flip `rlyp` mid-flight. Never run `_slot_test` in `rkeep`: once our own armies
    # gather on `se`, full move slots mean they are already there (per-army Step 3 falls back to direct Move).
    ptv_ = b.call('haxe.ds.ObjectMap.get', rlypt, fb.dyn(fac))
    fb.op('JNull', reg=ptv_, offset='rk_tr')
    fb.op('SafeCast', dst=gq, src=ptv_)
    fb.op('Sub', dst=gq, a=t, b=gq)
    fb.op('JSLt', a=gq, b=zero, offset='rk_tr')
    fb.op('JSLte', a=gq, b=b.const('f64', RALLY_KEEP_HOLD_T), offset='rkeep')
    fb.label('rk_tr')
    fb.op('JNull', reg=dords, offset='rk_cr')
    fb.op('Mov', dst=dk, src=b.field(dords, 'length'))
    b.loop_head('rk_ol')
    fb.op('JSLte', a=dk, b=zi, offset='rk_cr')
    fb.op('Sub', dst=dk, a=dk, b=b.const('i32', 1))
    rko = b.as_a(b.call('hl.types.ArrayObj.getDyn', dords, dk), 'logic.ai.AIOrder', 'rk_ol')
    rkot = b.field(rko, 'type')
    fb.op('JNull', reg=rkot, offset='rk_ol')
    fb.op('EnumIndex', dst=dix, value=rkot)
    fb.op('JNotEq', a=dix, b=b.const('i32', PATROL), offset='rk_ol')
    fb.op('JNotEq', a=b.call('logic.ai.AIOrder.getTarget', rko), b=se, offset='rk_ol')
    rkou = b.field(rko, 'units')
    fb.op('JNull', reg=rkou, offset='rk_ol')
    fb.op('JSGt', a=b.field(rkou, 'length'), b=zi, offset='rkeep')
    fb.op('JAlways', offset='rk_ol')
    fb.label('rk_cr')
    fb.op('Mov', dst=rpx, src=b.field(se, 'posx'))
    fb.op('Mov', dst=rpy, src=b.field(se, 'posy'))
    _crosses(fb, b, cx, gx, gy, rpx, rpy, dpx, dpy, CROSS_R, 'rnew')
    fb.label('rkeep')
    fb.op('Mov', dst=rp, src=se)
    fb.op('JAlways', offset='rp_ok')
    fb.label('rnew')
    rns = fb.reg(cx.t('bool'))
    raf = fb.reg(cx.t('bool'))
    rmb_ = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=bd, src=b.const('f64', 1 << 30))
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('r')
    fb.op('JSGte', a=i, b=sn, offset='rdone')
    s2 = b.cast(b.call('hl.types.ArrayObj.getDyn', structs, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s2, offset='r')
    _require_gather_point(fb, b, s2, fac, 'r')
    fb.op('Mov', dst=se, src=s2)
    fb.op('JFalse', cond=old_ok, offset='r_nd')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', se, old_rp), b=b.const('f64', RALLY_FLIP_MAX_D), offset='r')
    fb.label('r_nd')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', se, dz))
    fb.op('Mov', dst=rmb_, src=b.call('ent.Structure.get_isActiveMainBase', s2))
    fb.op('Bool', dst=raf, value=False)
    fb.op('Mov', dst=rmin, src=b.const('f64', RALLY_MIN))
    fb.op('Mov', dst=rsafe, src=b.const('f64', RALLY_SAFE))
    fb.op('JTrue', cond=rmb_, offset='rchk')
    _struct_has_working_af(fb, b, cx, s2, fac, 'raf_y', 'rchk')
    fb.label('raf_y')
    fb.op('Bool', dst=raf, value=True)
    fb.op('Mov', dst=rmin, src=b.const('f64', RALLY_AF_MIN))
    fb.op('Mov', dst=rsafe, src=b.const('f64', RALLY_AF_SAFE))
    fb.label('rchk')
    fb.op('JSLt', a=d, b=rmin, offset='r')
    # within reach of D (user: Smugglers' rally for Larbu, every nearer structure under at-war power, took Nun-Al'khelon
    # 860 away at the map's other end; 2 worn armies walked there across Atreides' land and starved): no point within
    # RALLY_PT_MAX (or RALLY_MB_PT_MAX for an active Main Base) = no rally (vanilla's Defense / the contest hunt decide)
    fb.op('JSGt', a=d, b=rpt_max, offset='r')
    fb.op('Call3', dst=h, fun=threat, arg0=fac, arg1=se, arg2=rsafe)
    fb.op('JSGt', a=h, b=zero, offset='r')
    fb.op('JTrue', cond=rmb_, offset='rmb_sub')
    fb.op('JFalse', cond=raf, offset='rmb')
    fb.label('rmb_sub')
    fb.op('Sub', dst=d, a=d, b=b.const('f64', RALLY_MB))
    fb.label('rmb')
    # on the enemy's side of D for the defenders: any point on their side wins
    fb.op('JSLte', a=gc, b=zero, offset='rside')
    fb.op('Bool', dst=rns, value=False)
    _slot_test(fb, b, cx, gx, gy, se, rns, b.field(ctrl, 'aiOrders'))  # a structure with no Patrol slot beside it is no gather point (see above)
    fb.op('JTrue', cond=rns, offset='r')
    fb.op('Mov', dst=rpx, src=b.field(se, 'posx'))
    fb.op('Mov', dst=rpy, src=b.field(se, 'posy'))
    _crosses(fb, b, cx, gx, gy, rpx, rpy, dpx, dpy, CROSS_R, 'rfar')
    fb.op('JAlways', offset='rside')
    fb.label('rfar')
    fb.op('Add', dst=d, a=d, b=b.const('f64', 4 * RALLY_R))
    fb.label('rside')
    fb.op('JSGte', a=d, b=bd, offset='r')
    fb.op('Mov', dst=bd, src=d)
    fb.op('Mov', dst=rp, src=se)
    fb.op('JAlways', offset='r')
    fb.label('rdone')
    fb.op('JNotNull', reg=rp, offset='rp_set')
    fb.op('JFalse', cond=old_ok, offset='r_nopt')
    fb.op('Mov', dst=rp, src=old_rp)
    fb.op('JAlways', offset='rp_ok')
    fb.label('r_nopt')
    # no rally point within reach: no rally at all (review: the state written above kept the faction 'rallying' with
    # nobody moving, sieges blocked, and conceded D after RALLY_GIVEUP); vanilla's Defense / the contest hunt decide
    for mp in (rly, rly0, rlyp, rlypt, rlyt):
        b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
    _throttle(fb, b, cx, 'rnopt', dz, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'rally', [('f', fb.get(fac, 'kind')), ('act', 'nopoint'), ('s', dz)])
    fb.op('JAlways', offset='end')
    fb.label('rp_set')
    b.call('haxe.ds.ObjectMap.set', rlyp, fb.dyn(fac), fb.dyn(rp))
    b.call('haxe.ds.ObjectMap.set', rlypt, fb.dyn(fac), fb.dyn(t))
    fb.label('rp_ok')
    # the gather point: just outside R's footprint on D's side (radius + RALLY_OFF), not its centre: armies can't
    # stand in a main base, never came within RALLY_AT of the centre and were re-sent every RALLY_MOVE_T s (user:
    # "spams base center"); arrived = within R's radius + RALLY_AT of R
    rgx, rgy, rgo, rgl = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Add', dst=rgo, a=b.call('ent.Entity.get_radius', rp), b=b.const('f64', RALLY_OFF))
    fb.op('Mov', dst=rgx, src=b.field(rp, 'posx'))
    fb.op('Mov', dst=rgy, src=b.field(rp, 'posy'))
    fb.op('Mov', dst=rgl, src=b.call('ent.Entity.getDistTo', rp, dz))
    fb.op('JSLte', a=rgl, b=rgo, offset='rg_c')
    fb.op('SDiv', dst=rgo, a=rgo, b=rgl)
    fb.op('Sub', dst=rgl, a=b.field(dz, 'posx'), b=rgx)
    fb.op('Mul', dst=rgl, a=rgl, b=rgo)
    fb.op('Add', dst=rgx, a=rgx, b=rgl)
    fb.op('Sub', dst=rgl, a=b.field(dz, 'posy'), b=rgy)
    fb.op('Mul', dst=rgl, a=rgl, b=rgo)
    fb.op('Add', dst=rgy, a=rgy, b=rgl)
    fb.label('rg_c')
    rgs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=rgs, **{'global': cx.global_of('$Game')})
    rwd = b.field(b.field(rgs, 'inst'), 'world')
    fb.op('JNull', reg=rwd, offset='rg_ok')
    rgz = b.call('world.World.getZoneAt', rwd, rgx, rgy)
    fb.op('JNull', reg=rgz, offset='rg_fb')
    fb.op('JNotEq', a=b.field(rgz, 'owner'), b=fac, offset='rg_fb')
    fb.op('JFalse', cond=_world_collide(fb, b, cx, rwd, rgx, rgy), offset='rg_ok')
    fb.label('rg_fb')
    _safe_pos(fb, b, cx, rp, b.field(dz, 'posx'), b.field(dz, 'posy'), rgx, rgy)
    fb.label('rg_ok')
    # 3. bring the defenders to it
    stock = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    n, kept, blocked = (fb.reg(cx.t('i32')) for _ in range(3))
    for counter in (n, kept, blocked):
        fb.op('Mov', dst=counter, src=zi)
    a = _army_loop(fb, b, my_armies, mlen, j, 'a', 'adone')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='a')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, dz), b=rr, offset='a')
    fb.op('Call2', dst=ok, fun=mission, arg0=fac, arg1=a)
    _own_mission(fb, b, cx, a, ok, 'rw')
    fb.op('JTrue', cond=ok, offset='a')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', a), offset='a')  # in contact: the retreat logic decides
    # Check eligibility without reserving the army or releasing its current mission.
    busy = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=busy, fun=helpers['held'], arg0=a, arg1=b.const('f64', P_RALLY))
    fb.op('JTrue', cond=busy, offset='a')
    # Keep a Defense of the gather point itself, even at a nearby forward airfield.
    # Defending another structure (vanilla Defense of one farther than RALLY_MIN from D): that fight is winnable on
    # its own (Atreides' rally for Tuonah stopped the Defense of Tuo-tar against a lone neutral raider)
    dse = fb.reg(cx.t('ent.Entity'))
    _defends(fb, b, cx, fac, a, dse, 'ndef')
    fb.op('JEq', a=dse, b=rp, offset='a')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', dse, dz), b=b.const('f64', RALLY_MIN), offset='a')
    fb.label('ndef')
    # its order (Army.aiOrder is unreliable: the order list): a Defense of D's surroundings is stopped even at the
    # rally point, any order once it must walk (Fremen's rally at Tabr for Ulmara: a vanilla Defense of Ulmara took
    # 2 armies from the point, walked them out, the rally walked them back, 45 s of tug-of-war; the 2-army Defense
    # then blocked vanilla's full one after the commit and went in alone at balance 0.25)
    rarr = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rarr, value=False)
    _at_rally_point(fb, b, cx, a, rp, t, 'rpt_in')
    rps = b.as_a(rp, 'ent.Structure', 'rptfar')
    rae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=rae, src=a)
    fb.op('JFalse', cond=b.call('ent.Structure.isInSupplyRange', rps, rae), offset='rptfar')
    fb.label('rpt_in')
    fb.op('Bool', dst=rarr, value=True)  # arrived
    fb.label('rptfar')
    rao = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('Null', dst=rao)
    fb.op('JNull', reg=dords, offset='rord')
    rk, rix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rk, src=b.field(dords, 'length'))
    b.loop_head('rol')
    fb.op('JSLte', a=rk, b=zi, offset='rord')
    fb.op('Sub', dst=rk, a=rk, b=b.const('i32', 1))
    ro = b.as_a(b.call('hl.types.ArrayObj.getDyn', dords, rk), 'logic.ai.AIOrder', 'rol')
    rou = b.field(ro, 'units')
    fb.op('JNull', reg=rou, offset='rol')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', rou, fb.dyn(a)), offset='rol')
    fb.op('Mov', dst=rao, src=ro)
    fb.label('rord')
    fb.op('JFalse', cond=rarr, offset='rwalk')
    # at the point: only a Defense is stopped (a Resupply / Patrol there is harmless)
    fb.op('JNull', reg=rao, offset='a')
    fb.op('EnumIndex', dst=rix, value=b.field(rao, 'type'))
    fb.op('JNotEq', a=rix, b=b.const('i32', DEFENSE), offset='a')
    _take_army(fb, b, cx, rao, a)  # the rest of a Defense of several armies keeps running
    fb.op('JAlways', offset='a')
    fb.label('rwalk')
    # on a vanilla Investigate (village scouting, prio 4): left alone. Vanilla re-issues it the next tick and takes the army
    # out of our Patrol again (Fremen, Tabr: 49 Patrols cancelled in Waiting, 0.16 s after each order, 7 min), so the walk
    # never happens; the trip is short, the army is ours once it ends
    fb.op('JNull', reg=rao, offset='rnoinv')
    fb.op('EnumIndex', dst=rix, value=b.field(rao, 'type'))
    fb.op('JEq', a=rix, b=b.const('i32', INVESTIGATE_T), offset='a')
    fb.label('rnoinv')
    # a Resupply trip is a real need (GENERAL / REVERSING: Resupply(1,1) runs until life 1; supply drains only in a
    # hostile zone, the payable test below): an army in one below PICK_LIFE (the life vanilla's own picks skip) stays,
    # its Defense / contest picks refuse it too. 34 of 139 rally takes in 151125 were Resupply(1,1) armies
    fb.op('JNull', reg=rao, offset='rnores')
    fb.op('EnumIndex', dst=rix, value=b.field(rao, 'type'))
    fb.op('JNotEq', a=rix, b=b.const('i32', RESUPPLY), offset='rnores')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=b.const('f64', PICK_LIFE), offset='a')
    fb.label('rnores')
    # already on its way in our Patrol or a Resupply order to the same rally point: leave it (it may be flying or refilling)
    fb.op('JNotNull', reg=rao, offset='rpat')
    _moving_to_point(fb, b, cx, a, rgx, rgy, 8, 'rkept')
    fb.op('JAlways', offset='rthr')
    fb.label('rpat')
    fb.op('EnumIndex', dst=rix, value=b.field(rao, 'type'))
    fb.op('JEq', a=rix, b=b.const('i32', PATROL), offset='rpat_t')
    fb.op('JNotEq', a=rix, b=b.const('i32', RESUPPLY), offset='rthr')
    fb.label('rpat_t')
    fb.op('JEq', a=b.call('logic.ai.AIOrder.getTarget', rao), b=rp, offset='rkept')
    fb.label('rthr')
    # Throttle failed attempts too, but only a successful dispatch extends the arrival radius.
    _throttle(fb, b, cx, 'rallytry', a, RALLY_MOVE_T, 'a')
    hostile = b.call('ent.Army.isInHostileZone', a)
    fb.op('JFalse', cond=hostile, offset='rroute')
    require_walk_budget(fb, b, cx, helpers, a, rp, 'rblocked')
    fb.label('rroute')
    ground_dist = b.call('ent.Entity.getDistTo', a, rp)
    fb.op('JSLt', a=ground_dist, b=b.const('f64', SHUTTLE_MIN), offset='rslot')
    fb.op('JSLt', a=stock, b=b.const('f64', SHUTTLE_SOLARI), offset='rm_mv')
    fb.label('rslot')
    # per-army slot test (common._slot_test): Step 2 tested R from the defenders' centroid (gx, gy), which can lie on a
    # side of R (e.g. Fremen's LocalSietch) with a free move slot while this army's approach side has none: vanilla's
    # fillMoveSteps cancels Patrol(R) synchronously in Waiting (InvalidMoveSlots), leaving the army frozen while rally
    # re-issues it every RALLY_MOVE_T s (x40 in 42 s, 20261219-171421). Walk it directly to (rgx, rgy) instead, matching
    # bkcamp/muster.py.
    raio = b.field(ctrl, 'aiOrders')
    fb.op('JNull', reg=raio, offset='rm_mv')
    _patrol_precheck(fb, b, cx, raio, a, rp, 'rm_mv', check_siege=True, check_slot=True)
    # Priority-zero Patrol needs the army free before addOrder. A direct Move can keep
    # the old order until success, including when a blocked slot, siege, or interdiction ruled out Patrol.
    fb.op('JNull', reg=rao, offset='nord')
    _take_army(fb, b, cx, rao, a)
    fb.op('Null', dst=rao)
    fb.label('nord')
    # a Patrol order to the point (vanilla checkPatrols' shape, as strand's): vanilla plans the path, shuttles
    # included (user: armies walked across the map where they'd fly from the main base); a plain Move never shuttles
    _patrol_to(fb, b, cx, helpers, raio, a, rp, 'rm_mv', prechecked=True)
    fb.op('JAlways', offset='rmok')
    fb.label('rm_mv')
    # No fare, no slot and synchronous Patrol refusal all turn a possible flight into a walk.
    fb.op('JSGt', a=ground_dist, b=b.const('f64', SH_WALK_MAX_D), offset='rblocked')
    _crosses(fb, b, cx, b.field(a, 'posx'), b.field(a, 'posy'), rgx, rgy, dpx, dpy, CROSS_R, 'rblocked')
    fb.op('JSLt', a=ground_dist, b=b.const('f64', SHUTTLE_MIN), offset='rmove')
    dest = b.as_a(rp, 'ent.Structure', 'rblocked')
    risk = fb.reg(cx.t('i32'))
    fb.op('Call4', dst=risk, fun=helpers['unsafe'], arg0=dest, arg1=a, arg2=t_false, arg3=fac)
    fb.op('JSGte', a=risk, b=b.const('i32', 2), offset='rblocked')
    fb.op('JTrue', cond=hostile, offset='rmove')  # already budgeted above
    require_walk_budget(fb, b, cx, helpers, a, rp, 'rblocked')
    fb.label('rmove')
    _move_to(fb, b, cx, a, rgx, rgy, fac, rejected='rblocked')
    fb.op('JNull', reg=rao, offset='rmok')
    _take_army(fb, b, cx, rao, a, preserve_action=True)
    fb.label('rmok')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rallymv'), fb.dyn(a), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rallydest'), fb.dyn(a), fb.dyn(rp))
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='rclaim')
    fb.label('rkept')
    fb.op('Incr', dst=kept)
    fb.label('rclaim')
    # Only an accepted dispatch or an existing trip earns a live rally claim.
    fb.op('Call2', dst=busy, fun=helpers['claim'], arg0=a, arg1=b.const('f64', P_RALLY))
    fb.op('JAlways', offset='a')
    fb.label('rblocked')
    fb.op('Incr', dst=blocked)
    fb.op('JAlways', offset='a')
    fb.label('adone')
    _throttle(fb, b, cx, 'rally', fac, 10, 'end')
    _log_ev(fb, b, cx, helpers, 'rally', [('f', fb.get(fac, 'kind')), ('act', 'rally'), ('s', dz), ('r', rp),
                                          ('H', bh), ('M', bm), ('n', n), ('kept', kept), ('blocked', blocked)])
    fb.op('JAlways', offset='end')
    fb.label('off')  # no danger structure: rally over
    pdv = b.call('haxe.ds.ObjectMap.get', rly, fb.dyn(fac))
    fb.op('JNull', reg=pdv, offset='end')
    # ... unless its D missed one pass only: the active test (an at-war army within FLEE_R or heading there) flickers
    # as a stack shuffles at 70-90 from D, and every `off` restarted RALLY_GIVEUP (map rly0): Atreides' rally on
    # Yawaz went rally / off every 4-8 s for 30 s (62:06-62:36, H 600k vs M 130k), never committing or conceding.
    # D keeps the rally for RALLY_OFF_T s since its last qualifying pass while our side there is still short
    # (same measure as the pick); a gathered force past ENTER x RALLY_HYST ends it at once
    pd = b.cast(pdv, 'ent.Entity')
    fb.op('JNull', reg=pd, offset='offgo')
    ptv = b.call('haxe.ds.ObjectMap.get', rlyt, fb.dyn(fac))
    fb.op('JNull', reg=ptv, offset='offgo')
    fb.op('SafeCast', dst=gq, src=ptv)
    fb.op('Sub', dst=gq, a=t, b=gq)
    fb.op('JSGte', a=gq, b=b.const('f64', RALLY_OFF_T), offset='offgo')
    ofc = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=ofc, fun=forecast, args=[fac, pd, b.const('f64', RALLY_FC_T), t_false, no_arr])
    _fc_sides(fb, b, cx, fac, m, h, 'offgo')
    fb.op('JSLt', a=h, b=b.const('f64', RALLY_MIN_H), offset='offgo')
    fb.op('JSLt', a=ofc, b=need, offset='end')  # still short at D: the rally holds through the gap
    fb.label('offgo')
    # Keep the location with the clock so a different front can't inherit a near-expired timeout.
    b.call('haxe.ds.ObjectMap.set', paused, fb.dyn(fac), pdv)
    for mp in (rly, rlyp, rlypt):
        b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'rally', [('f', fb.get(fac, 'kind')), ('act', 'off')])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def build_rpoint(cx, helpers, threat, new_ids):
    """Recruit point (user: "when enemies cap villages near my base, the spawn of my units should be set somewhere
    else, not to die 1 by 1"). Vanilla `AIUnits.checkRallyPoint` (every `buyUnit`) sets the faction rally point, where
    recruits are delivered, to our Airfield nearest the closest fight we are in (`getClosestAirfieldAsync`, closure
    calling `Faction.setRallyPoint`): with an enemy stack capturing a village next to it, every recruit lands in that
    fight alone. Prefer a live defensive rally, then campaign staging. Recheck a saved gather point or the
    structure at vanilla's point before sending recruits. Fall back to the main base's original recruit point
    for an invalid site or a losing village fight. Log `rpoint` once per faction per 30 s."""
    orig = cx.fn('ent.Faction.setRallyPoint')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 3:
        raise ValueError('rpoint: setRallyPoint(fac, x, y) expected')
    crp = cx.fn('logic.ai.AIUnits.checkRallyPoint')
    clo = [op.df['fun'].value for op in crp.ops if op.op in ('InstanceClosure', 'Closure')]
    if len(clo) != 1:
        raise ValueError(f'rpoint: expected 1 closure in checkRallyPoint, found {len(clo)}')
    cfn = next(f for f in cx.code.functions if f.findex.value == clo[0])
    sites = [op for op in cfn.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'rpoint: expected 1 setRallyPoint call in the checkRallyPoint closure, found {len(sites)}')
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    nx, ny = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=nx, src=1)
    fb.op('Mov', dst=ny, src=2)
    why = fb.reg(cx.t('String'))
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=se)
    h, m, d, bd = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=h, src=b.const('f64', 0))
    fb.op('Mov', dst=m, src=b.const('f64', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    # Revalidate the saved point when the recruit callback runs. Even an owned
    # point may have fallen under occupation or become a losing fight.
    rp = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rlyp'), fb.dyn(0))
    fb.op('JNull', reg=rp, offset='camp')
    fb.op('SafeCast', dst=se, src=rp)
    fb.op('JAlways', offset='check_point')
    fb.label('camp')
    # active level-2 campaign: deploy recruits to our forward staging airfield / main base (e.g. Corrino Base #2) or
    # safe forward staging village instead of leaving them at mainBases[0] (Base #1)
    clv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(0))
    fb.op('JNull', reg=clv, offset='judge')
    cli = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=cli, src=clv)
    fb.op('JSLt', a=cli, b=b.const('i32', 2), offset='judge')
    csv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STAGING), fb.dyn(0))
    fb.op('JNull', reg=csv, offset='judge')
    cs = b.cast(csv, 'ent.Entity')
    fb.op('JNull', reg=cs, offset='judge')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', cs), offset='judge')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', cs), b=0, offset='judge')
    cmb = b.call('ent.Faction.get_mainBase', 0)
    cmbe = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=cmbe)
    cafd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cafd, src=b.const('f64', 1 << 30))
    fb.op('JNull', reg=cmb, offset='c_nmb')
    fb.op('Mov', dst=cmbe, src=cmb)
    fb.op('Mov', dst=cafd, src=b.call('ent.Entity.getDistTo', cmbe, cs))
    fb.label('c_nmb')
    # prefer our own alive airfield (including active main bases like Base #2, airfieldRange 80) nearest `cs`
    # when strictly closer to `cs` than Base #1 (`cmbe`), so recruits shuttle straight to Base #2 / forward Airfield
    caf = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=caf)
    ga_ = cx.fn('ent.Faction.getAirfields')
    gat = [a_.value for a_ in cx.code.types[ga_.type.value].definition.args]
    gnul = fb.reg(gat[1])
    fb.op('Null', dst=gnul)
    afs0 = fb.reg(cx.code.types[ga_.type.value].definition.ret.value)
    fb.op('Call2', dst=afs0, fun=ga_.findex.value, arg0=0, arg1=gnul)
    fb.op('JNull', reg=afs0, offset='c_afd')
    afs = b.call('hl.types.ArrayObj.copy', b.cast(fb.dyn(afs0), 'hl.types.ArrayObj'))
    ci = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ci, src=b.const('i32', 0))
    cad = fb.reg(cx.t('f64'))
    b.loop_head('c_af')
    fb.op('JSGte', a=ci, b=b.field(afs, 'length'), offset='c_afd')
    ae = b.cast(b.call('hl.types.ArrayObj.getDyn', afs, ci), 'ent.Entity')
    fb.op('Incr', dst=ci)
    fb.op('JNull', reg=ae, offset='c_af')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ae), offset='c_af')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ae), b=0, offset='c_af')
    fb.op('JEq', a=ae, b=cmbe, offset='c_af')
    fb.op('Mov', dst=cad, src=b.call('ent.Entity.getDistTo', ae, cs))
    fb.op('JSGte', a=cad, b=cafd, offset='c_af')
    fb.op('Mov', dst=cafd, src=cad)
    fb.op('Mov', dst=caf, src=ae)
    fb.op('JAlways', offset='c_af')
    fb.label('c_afd')
    fb.op('JNull', reg=caf, offset='c_noaf')
    fb.op('Mov', dst=cs, src=caf)
    fb.op('JAlways', offset='c_safe')
    fb.label('c_noaf')
    fb.op('JEq', a=cs, b=cmbe, offset='judge')  # staging is Base #1 itself: keep native recruit point / judge
    if 'ddline' in helpers:
        fb.op('JNull', reg=cmbe, offset='c_safe')
        cdl = fb.reg(cx.t('bool'))
        fb.op('Call2', dst=cdl, fun=helpers['ddline'], arg0=cmbe, arg1=cs)
        fb.op('JTrue', cond=cdl, offset='judge')  # no forward airfield and deep desert in between: don't walk recruits into desert
    fb.label('c_safe')
    # Active own forward Main Base (e.g. Corrino Base #2 landed near an enemy base): safe whenever HP >= 0.85,
    # even if the enemy base's threat falls inside LOCAL (250u).
    cst = b.as_a(cs, 'ent.Structure', 'c_th')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', cst), offset='c_th')
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', cs), b=b.const('f64', 0.85), offset='c_ok')
    fb.label('c_th')
    fb.op('Call3', dst=h, fun=threat, arg0=0, arg1=cs, arg2=b.const('f64', LOCAL))
    fb.op('JSLt', a=h, b=b.const('f64', RALLY_MIN_H), offset='c_ok')
    cfa = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=cfa, value=False)
    cna = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=cna)
    fb.op('CallN', dst=m, fun=helpers['forecast'], args=[0, cs, b.const('f64', RP_FC_T), cfa, cna])
    fb.op('JSGte', a=m, b=b.const('f64', 1), offset='c_ok')
    fb.op('Mov', dst=h, src=b.const('f64', 0))
    fb.op('Mov', dst=m, src=b.const('f64', 0))
    fb.op('JAlways', offset='judge')
    fb.label('c_ok')
    fb.op('Mov', dst=se, src=cs)
    fb.op('Mov', dst=nx, src=b.field(cs, 'posx'))
    fb.op('Mov', dst=ny, src=b.field(cs, 'posy'))
    fb.op('Mov', dst=why, src=fb.string('camp'))
    fb.op('JAlways', offset='log')
    fb.label('judge')
    # the structure of ours at vanilla's point
    mine = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=mine, offset='end')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=bd, src=b.const('f64', RP_SNAP))
    lq, lr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    b.loop_head('st')
    fb.op('JSGte', a=k, b=b.field(mine, 'length'), offset='std')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', mine, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=st, offset='st')
    fb.op('Sub', dst=lq, a=b.field(st, 'posx'), b=1)
    fb.op('Mul', dst=lq, a=lq, b=lq)
    fb.op('Sub', dst=lr, a=b.field(st, 'posy'), b=2)
    fb.op('Mul', dst=lr, a=lr, b=lr)
    fb.op('Add', dst=d, a=lq, b=lr)
    fb.op('Mov', dst=d, src=b.call('hxd.$Math.sqrt', d))
    fb.op('JSGte', a=d, b=bd, offset='st')
    fb.op('Mov', dst=bd, src=d)
    fb.op('Mov', dst=se, src=st)
    fb.op('JAlways', offset='st')
    fb.label('std')
    fb.op('JNull', reg=se, offset='end')
    fb.label('check_point')
    point = b.cast(fb.dyn(se), 'ent.Structure')
    _require_gather_point(fb, b, point, 0, 'home')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', point), offset='safe')
    loc = b.const('f64', LOCAL)
    fb.op('Call3', dst=h, fun=threat, arg0=0, arg1=se, arg2=loc)
    fb.op('JSLt', a=h, b=b.const('f64', RALLY_MIN_H), offset='safe')
    # our side holds there (the battle forecast, defend, over RP_FC_T: rules/forecast.py; was aimod_own
    # within LOCAL x OWN_T vs the threat): recruits join a fight we win
    rfa = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rfa, value=False)
    rna = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=rna)
    fb.op('CallN', dst=m, fun=helpers['forecast'], args=[0, se, b.const('f64', RP_FC_T), rfa, rna])
    fb.op('JSLt', a=m, b=b.const('f64', 1), offset='home')
    fb.label('safe')
    fb.op('JNull', reg=rp, offset='end')  # keep the native coordinates
    fb.op('Mov', dst=nx, src=b.field(se, 'posx'))
    fb.op('Mov', dst=ny, src=b.field(se, 'posy'))
    fb.op('Mov', dst=why, src=fb.string('rally'))
    fb.op('JAlways', offset='log')
    fb.label('home')
    mb = b.call('ent.Faction.get_mainBase', 0)
    fb.op('JNull', reg=mb, offset='end')
    fb.op('Mov', dst=nx, src=b.field(mb, 'originalRecruitPointX'))
    fb.op('Mov', dst=ny, src=b.field(mb, 'originalRecruitPointY'))
    fb.op('Mov', dst=why, src=fb.string('danger'))
    fb.label('log')
    fac_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=fac_e, src=0)
    _throttle(fb, b, cx, 'rpoint', fac_e, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'rpoint', [('f', fb.get(0, 'kind')), ('why', why), ('s', se), ('h', h), ('fc%', m)])
    fb.label('end')
    fb.end_try(guard)
    res = fb.reg(ft.ret.value)
    fb.op('Call3', dst=res, fun=orig.findex.value, arg0=0, arg1=nx, arg2=ny)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    for op in sites:
        gate_site(cx, op, w, new_ids, 0, ())  # rules/vgate.py
    # When no warzone is active (or getClosestAirfieldAsync returned null), checkRallyPoint calls resetRallyPoint
    # directly: route it through `w` while a defensive rally or level-2 campaign staging is active so recruits still
    # deploy to Base #2 / the active front between fights.
    rst = cx.fn('ent.Faction.resetRallyPoint')
    rft = cx.code.types[rst.type.value].definition
    rargs = [a_.value for a_ in rft.args]
    rsites = [op for fn_ in (crp, cfn) for op in fn_.ops
              if op.op.startswith('Call') and op.df.get('fun') is not None
              and op.df['fun'].value == rst.findex.value]
    if rsites and len(rargs) == 1:
        rfb = FB(cx, rargs, rft.ret.value, fun_type=rst.type.value)
        rb = B(rfb)
        use = rfb.reg(cx.t('bool'))
        rfb.op('Bool', dst=use, value=False)
        mx, my = rfb.reg(cx.t('f64')), rfb.reg(cx.t('f64'))
        rfb.op('Mov', dst=mx, src=rb.const('f64', 0))
        rfb.op('Mov', dst=my, src=rb.const('f64', 0))
        rguard = rfb.try_()
        rfb.op('JNull', reg=0, offset='end')
        rfb.op('JNotNull', reg=rb.call('haxe.ds.ObjectMap.get', _global_map(rfb, rb, cx, 'rlyp'), rfb.dyn(0)), offset='hit')
        rlv = rb.call('haxe.ds.ObjectMap.get', _global_map(rfb, rb, cx, bks.PLAN_LEVEL), rfb.dyn(0))
        rfb.op('JNull', reg=rlv, offset='end')
        rli = rfb.reg(cx.t('i32'))
        rfb.op('SafeCast', dst=rli, src=rlv)
        rfb.op('JSLt', a=rli, b=rb.const('i32', 2), offset='end')
        rfb.op('JNull', reg=rb.call('haxe.ds.ObjectMap.get', _global_map(rfb, rb, cx, bks.STAGING), rfb.dyn(0)), offset='end')
        rfb.label('hit')
        rmb = rb.call('ent.Faction.get_mainBase', 0)
        rfb.op('JNull', reg=rmb, offset='end')
        rfb.op('Mov', dst=mx, src=rb.field(rmb, 'originalRecruitPointX'))
        rfb.op('Mov', dst=my, src=rb.field(rmb, 'originalRecruitPointY'))
        rfb.op('Bool', dst=use, value=True)
        rfb.label('end')
        rfb.end_try(rguard)
        rres = rfb.reg(rft.ret.value)
        rfb.op('JFalse', cond=use, offset='van')
        if rft.ret.value == ft.ret.value:
            rfb.op('Call3', dst=rres, fun=w, arg0=0, arg1=mx, arg2=my)
        else:
            wres = rfb.reg(ft.ret.value)
            rfb.op('Call3', dst=wres, fun=w, arg0=0, arg1=mx, arg2=my)
        rfb.op('Ret', ret=rres)
        rfb.label('van')
        rfb.op('Call1', dst=rres, fun=rst.findex.value, arg0=0)
        rfb.op('Ret', ret=rres)
        rw = rfb.build()
        new_ids.add(rw)
        for op in rsites:
            gate_site(cx, op, rw, new_ids, 0, ())  # rules/vgate.py
    return {'rpoint': len(sites) + (len(rsites) if len(rargs) == 1 else 0)}
