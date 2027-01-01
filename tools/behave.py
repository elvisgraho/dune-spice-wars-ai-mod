"""AI rules built on the enemy army awareness scan (testbed patch `aware-ai`, installed with `ai-log`): wiring only.
The code lives in tools/rules/: common (thresholds, bytecode helpers), world (shared queries), heal, hunt, siege, raid, strat, strand (+ patrol gate), memory, deploy, peace (+ treaty scope, force-peace proposals), pairs (pair stance and the one diplomatic decision per pair), build (turret steering), uhq (Underworld HQ cap, placement, extensions), orni (ornithopter count, harvester escorts, safe mode), army (army size: CP overflow, Manpower pick gate).
Thresholds and rationale: docs/AI-POLICY.md §4; mechanics and hook points: docs/REVERSING.md "AI rules".

Shared queries (appended functions): aimod_pw, aimod_threat(fac, p, r) (at-war power + neutral raiders targeting fac
within r, + movers heading there and arriving within HORIZON s; diplomacy read live), aimod_threat_now (FLEE_ETA
horizon), aimod_neutral (other neutral raiders), aimod_own(fac, p, r, exclude), aimod_terrain(fac,
zone), aimod_land (distance to our land), aimod_supok / aimod_short (supply budget for the way back), aimod_sieged,
aimod_free, aimod_unsafe, aimod_forecast (rules/forecast.py: the one fight measure; sizing via common._fc_theirs), aimod_hthreat (hunt: around the prey's faction; its rivals
skipped, its allies only if they arrive before the kill).
Rules: retreat-terrain (fight retreat balance x terrain x supply), safe-heal (healing-structure key penalties), hunt
(attack exposed at-war armies near our land, contest sieges near it, then neutral raiders; judged at the group's
core, early Engage),
annex-spacing (no parallel sieges on adjacent structures), turret/third-party-aware vanilla sizing, discovery-gate (no
lone world-event trips into superior at-war armies), siege-join (neutral targets need 1.25; the nearest idle armies
join a siege launch until 3x the defense), siege-engage (our siege orders leave Regroup once the armies near the
target suffice), strat (director: posture per faction, presses weak enemy villages next to us), raid (pillage with idle armies), strand (idle armies on hostile land walk home), undeploy (an
installed Fremen turret starving on hostile land gets mobile again), ability-gate (no emergency order abilities
without enemy power), memory (zone danger with cooldown; harvester field choice),
busy-siege
(vanilla null fix in the getUnits busy filter), shuttle-null (vanilla null fix in the order-termination Shuttle loop). Each logs its decisions: retreat, heal, hunt, space, bunker, disc, join, sengage, raid.
Entry and exit conditions of a rule measure the same quantity at the same place and are set apart (hysteresis), so a
plan can't start and stop on alternate checks."""
from inject import FB
from rules.common import build_chain
from rules.thresholds import DISC_HORIZON, FLEE_ETA, PICK_LIFE, RAID_LIFE
from rules.crumbs import CRUMBS, TRAP_LOG, build_traplog, make_trap_hook
from rules.world import (
    build_cover, build_free, build_home, build_land, build_militia,
    build_neutral, build_own, build_pw, build_raidsup, build_short,
    build_sieged, build_silence, build_supok, build_terrain, build_threat,
)
from rules.defend import build_defend
from rules.heal import (
    build_mission, fix_retreat_all, build_retreat, build_unsafe,
    safe_heal, build_flee_stamp, pick_life, no_regen_heal, build_base_alarm,
)
from rules.hunt import build_hunt
from rules.siege import (
    fix_busy_siege, build_owner_pw, build_turret_stats,
    build_spacing, build_wind_fallback,
)
from rules.ddclean import build_ddclean
from rules.annex import build_supply_block, build_scoring
from rules.join import build_join, build_siege_engage
from rules.disc import build_disc_abort, build_discovery
from rules.raid import build_raid
from rules.vsup import build_vsup_core, build_vsup
from rules.annexkeep import build_annex_keep, build_annex_wait
from rules.pressready import build_raid_why
from rules.pressmode import build_lib_list, build_lib_listed, build_press_mode
from rules.pressdiag import build_sup_diag, build_press_rej
from rules.oppcost import build_oppcost
from rules.strat import build_fpow, build_strat
from rules.stratlevers import strat_levers
from rules.strand import build_patrol_gate, build_strand
from rules.memory import build_danger, build_memory, harvest_fields, harvest_flee
from rules.deploy import build_aa_gate, build_ability_gate, build_air, build_undeploy
from rules.deployunits import build_deployunits
from rules.shipbrain import build_ship_ability_gate, build_ship_tick
from rules.peace import build_force_peace, build_peace_gate, build_treaty_scope
from rules.standpact import build_stand_pact
from rules.reputation import (
    build_coop_ally, build_pivot_state, build_rep_council, build_rep_delta,
    build_rep_tick, build_rep_treaty, build_rep_war, build_trust_ok, build_war_active,
)
from rules.frontcap import build_front_budget, build_front_peace, build_spare_pw
from rules.earlybully import build_early_bully_tick
from rules.armyclaims import build_bk_divert
from rules.dipobs import build_dip_observer
from rules.offercap import build_offer_cap
from rules.trade import build_spice_hold, build_trade
from rules.tradepledge import build_trade_cmd
from rules.pairs import build_pair_stance, build_pair_wake, build_pair_decide, build_order_war, build_order_nowar
from rules.cgwar import build_cg_war
from rules.worm import build_worm_flee, build_worm_release, build_wormheld, log_worm_kill
from rules.optest import build_op_test
from rules.winend import build_win_end
from rules.elim import build_elim
from rules.roleplay import build_roleplay_adv, build_roleplay_ban, build_roleplay_on
from rules.wormtest import build_worm_test
from rules.goals import build_goal_hold, build_goal_lead, build_goal_weight, build_goals
from rules.annex.focus import build_annex_focus
from rules.annex.powerdrop import build_power_drop
from rules.annex.stall import build_astall
from rules.desert import build_desert_step
from rules.stage import build_stage
from rules.gather import build_gather, gather_busy
from rules.rally import build_rally, build_rpoint
from rules.spos import build_keep_capture, build_spos
from rules.tension import build_tension, build_tension_tick
from rules.build import build_airfield, build_bpick, build_spice_first, build_turret_steer, build_wonder
from rules.uhq import (
    build_uhq_best_gain, build_uhq_cap, build_uhq_ext,
    build_uhq_pay, build_uhq_place, build_uhq_value,
)
from rules.blackmarket import build_black_market  # Spice tax: the black market's Spice for Solari
from rules.uhqgate import build_uhq_goal, build_uhq_try  # Underworld HQ install: Solari goal gate, refusal rows
from rules.sdiag import build_sact, build_sfire
from rules.release import build_release, build_relunits
from rules.bunker import build_bunker
from rules.pannex import build_pannex_gate
from rules.sdrop import build_sdrop, build_sdrop_buy, build_sdrop_trip
from rules.intel import build_intel
from rules.bkill import build_bkill_propose, build_bkill_tick
from rules.choam import build_choam_tick
from rules.council import build_council_tick, build_council_observer
from rules.council.pledge import build_pledge_cmd
from rules.peacepledge import build_peace_activate, build_peace_cmd, build_peace_hold
from rules.council.spk import build_council_speaker_observer
from rules.victory import build_victory_tick
from rules.bkcamp import build_bk_campaign
from rules.bkcamp.numbers import build_press_force
from rules.bkcamp.shared import BC_DEP_LIFE, BC_DEP_SUP, build_agate, build_ndland
from rules.denwait import build_denwait
from rules.bkcamp.gobasis import build_gobasis
from rules.micro import fix_micro_inputs
from rules.leave import build_leave
from rules.focus import build_focus
from rules.opsbrain import build_ops, build_ops_buy, build_agent_steer, build_assassin_rows
from rules.opsbrain.slots import build_drop_budget
from rules.drain import build_drain
from rules.sqlaw import build_sqr
from rules.orni import build_orni
from rules.rsguard import build_rsguard
from rules.leash import build_leash
from rules.opzone import build_opzone
from rules.travel import build_eta, build_trip, build_route, build_route_scr, build_ddline, build_rlen, build_rhop
from rules.forecast import build_forecast
from rules.fieldable import build_field
from rules.joint import build_joint, build_jsync
from rules.value import build_sval, build_aval
from rules.board import build_board
from rules.tasks import build_claim, build_held, build_tasks_tick
from rules.bscore import build_bscore
from rules.authbuild import build_auth_build
from rules.mainrank import build_main_rank
from rules.reserve import build_reserve_hold, build_sres_scrub
from rules.solcarry import build_sol_recruit, build_sol_balance, build_sol_buy
from rules.econ import build_econ_score, build_bres, build_demo_gate, build_goal_smooth
from rules.pcdump import build_pcdump
from rules.ride import build_wplan, build_wride, build_ride_tick
from rules.ops import build_ops_block, build_ops_gate
from rules.fopen import build_fopen
from rules.isai import build_isai_guard
from rules.vgate import gate_tick
from rules.dmz import build_dmz, build_dmz_site, build_dmzin, build_dmzv, build_encl, build_pguard
from rules.vheg import build_vheg, build_stake
from rules.claim import build_fclaim
from rules.strike import build_strike, build_striking, strike_skip
from rules.sweep import install_sweep, sweep_stub
from rules.army import (
    build_buy_log, build_cp_defense, build_cp_need, build_cp_overflow,
    build_defense_truce, build_mp_gate, build_peace_targets, build_treason_action,
)
from rules.doctrine import build_doctrine, build_gear_gate
from rules.doctrine_plan import build_mode_update
from rules.research import build_research_steer
from rules.deploybase import build_deploybase
from rules.siegespend import build_siege_choam
from rules.questhold import build_quest_hold, install_quest_claim
from rules.poiharvest import build_poi_harvest
from rules.taxprobe import build_tax_settle
from rules.factions.harkonnen.oppress import build_oppress
from rules.factions.vernius.patents import build_vernius_patents
from rules.orders import (
    build_empty_resupply, build_noslot_resupply, build_order_keep,
    build_siege_keep, build_stop_stamps, build_take_keep,
    build_term_cancel, build_term_probe, fix_shuttle_null,
)
from rules.defkeep import build_defense_keep
from rules.cfire import build_cfire, build_cfdec, build_cfocc, build_cfspare
from rules.occhold import build_occhold
from rules.combatobs import build_cobs_flush, build_combat_observer, build_edmg_emit
from rules.openobs import build_open_observer


def install(cx, helpers, new_ids):
    """Rule builds with logging trap handlers (rules.crumbs.make_trap_hook); the hook is cleared after, so the next
    boot file (other function ids) and inject's own wrappers never get it."""
    FB.trap_hook = None  # aimod_traplog's own trap: no logging handler
    if TRAP_LOG:
        traplog = build_traplog(cx, helpers)
        new_ids.add(traplog)
        FB.trap_hook = make_trap_hook(traplog)
    CRUMBS.clear()
    had_helpers = hasattr(cx, 'helpers')
    prev_helpers = cx.helpers if had_helpers else None
    cx.helpers = helpers  # rules/commands.py and rules/bkstate.py read this build's helpers from the context
    try:
        report, tick = _install(cx, helpers, new_ids)
        report['crumbs'] = list(CRUMBS)
        return report, tick
    finally:
        if had_helpers:
            cx.helpers = prev_helpers
        elif hasattr(cx, 'helpers'):
            delattr(cx, 'helpers')
        FB.trap_hook = None


def _install(cx, helpers, new_ids):
    """Build the queries, the redirects and the per-faction tick. Returns (report, tick findex): tick(mil, dt) runs
    memory (record danger events first), strat (posture / press), hunt, raid, siege-engage, undeploy, then strand (a new hunt / raid claims its armies
    before idle ones are sent home)."""
    busy = fix_busy_siege(cx)
    busy.update(fix_shuttle_null(cx))  # rules/orders.py: vanilla null fix in the order-termination Shuttle loop
    helpers['wormonly'] = build_wormheld(cx, rally=False)  # aimod_wormonly before the micro fixes: our-hold asks it (rules/micro.py)
    helpers['wormnear'] = build_wormheld(cx, rally=False, zone=False)
    new_ids.add(helpers['wormnear'])
    helpers['leave'] = build_leave(cx, new_ids)  # rules/leave.py: whether contact warrants leaving the route (micro, strike, raze read it)
    new_ids.add(helpers['leave'])
    busy.update(fix_micro_inputs(cx, helpers, new_ids))  # rules/micro.py: vanilla micro re-sends every tick
    pw = build_pw(cx)
    helpers['pw'] = pw
    threat = build_threat(cx, pw)
    helpers['faction_threat'] = build_threat(cx, pw, factions_only=True)
    new_ids.add(helpers['faction_threat'])
    helpers['threat'] = threat  # first: the launch gate's `sfc` row reads it (rules/siege.py); the Annex value's missing ring village under at-war threat (rules/annex/valuation.py)
    neutral = build_neutral(cx, pw)
    own = build_own(cx, pw)
    helpers['own'] = own  # rules/heal/picks.py no-regen-heal: our power at a fight (the Resupply pull holds a winning army)
    free = build_free(cx, pw, min_supply=0)  # supply: the hunt's trip budget (absolute), not a share
    terrain = build_terrain(cx)
    # heal / retreat / strand safety: full threat, no busy / outside discounts (an army rests there)
    hsafe = build_threat(cx, pw, discount=False)
    threat_now = build_threat(cx, pw, FLEE_ETA, discount=False)
    unsafe = build_unsafe(cx, hsafe, own, pw, terrain)
    helpers['unsafe'] = unsafe  # _nearest_home (rotation, built in build_retreat; rsguard, leash) rates structures with it
    land = build_land(cx)
    helpers['land'] = land  # shared by fieldable / capcontest / siege / join / annex scoring (get_vsup_1hop + Liberate reach)
    supok = build_supok(cx)
    short = build_short(cx, land, supok)
    helpers['short'] = short  # vanilla Defense picks: absolute supply test (rules/heal.py pick-life)
    sieged = build_sieged(cx)
    cover = build_cover(cx, helpers)
    helpers['cover'] = cover  # bkcamp's Dg / Da log split (rules/bkcamp/numbers.py)
    new_ids.add(helpers['cover1'])
    # the battle forecast and its inputs first: aimod_defend's hopeless test reads it (rules/forecast.py)
    mission = build_mission(cx)
    new_ids.add(mission)
    militia = build_militia(cx)
    owner_pw = build_owner_pw(cx, pw)  # rules/siege.py: an at-war village owner's armies by our knowledge
    new_ids.add(owner_pw)
    helpers['owner_pw'] = owner_pw  # the foothold capture's H floor (rules/bkcamp/muster.py `_ff_power`)
    eta = build_eta(cx)  # rules/travel.py: travel time walking or via our airfields
    new_ids.add(eta)
    helpers['eta'] = eta
    helpers['eta_public'] = build_eta(cx, public=True)
    new_ids.add(helpers['eta_public'])
    dthreat = build_threat(cx, pw, prey=True, rival_local=True)  # the forecast's their side at an owned village (rules/forecast.py)
    helpers['dthreat'] = dthreat
    new_ids.add(dthreat)
    forecast = build_forecast(cx, helpers, pw, threat, cover, terrain, eta, militia, mission, owner_pw, dthreat)  # rules/forecast.py
    new_ids.add(forecast)
    helpers['forecast'] = forecast
    helpers['forecast_c'] = build_forecast(cx, helpers, pw, threat, cover, terrain, eta, militia, mission, owner_pw, dthreat,
                                           contest=True)  # the hunt's contest sizing (rules/forecast.py)
    new_ids.add(helpers['forecast_c'])
    helpers['joint'] = build_joint(cx)  # rules/joint.py: the other plan members' power at a leader village (joint press)
    new_ids.add(helpers['joint'])
    helpers['jsync'] = build_jsync(cx)  # rules/joint.py: the wait that makes the plan members arrive together
    new_ids.add(helpers['jsync'])
    helpers['vheg'] = build_vheg(cx)  # Hegemony weight of a village (rules/vheg.py): press pick, village-reach steer, rows
    new_ids.add(helpers['vheg'])
    helpers['stake'] = build_stake(cx, helpers['vheg'])  # defense bar factor of a village by its Hegemony (rules/vheg.py): defend, rally, dgate
    new_ids.add(helpers['stake'])
    silence = build_silence(cx)
    defend = build_defend(cx, sieged, helpers, threat, neutral, own, cover, terrain)
    new_ids.update({pw, threat, hsafe, neutral, own, free, unsafe, land, terrain, threat_now, supok, short, sieged, cover, silence,
                    defend})
    report = safe_heal(cx, unsafe, new_ids, threat_now, own, pw, hsafe, helpers)
    helpers['trip'] = build_trip(cx)  # Supply distance for siege rotation and later march checks.
    new_ids.add(helpers['trip'])
    report.update(build_retreat(cx, terrain, new_ids, helpers, pw, short, mission, land))
    report.update(fix_retreat_all(cx))  # rules/heal.py: vanilla retreat checks every fight, not only gathered orders
    report.update(busy)
    helpers['ddclean'] = build_ddclean(cx, threat=threat)  # Fremen ring test: raid / pillage-press exclusion
    helpers['ddhold'] = build_ddclean(cx, strict=True, threat=threat)  # ... strict: Annex hold, launch-gate tries
    new_ids.update({helpers['ddclean'], helpers['ddhold']})
    home = build_home(cx, pw, land)
    helpers['home'] = home
    homeown = build_home(cx, pw, land, own=True)
    helpers['fopen'] = build_fopen(cx, helpers)  # rules/fopen.py: Fremen opening scout hold (read by the launch gate)
    new_ids.add(helpers['fopen'])
    threat_stats = build_threat(cx, pw, stats=True)
    new_ids.add(threat_stats)
    report.update(build_turret_stats(cx, cover, silence, threat_stats, new_ids, pw))
    report['discovery-gate'] = build_discovery(cx, helpers, threat, pw, terrain, land, supok, new_ids)
    threat_far = build_threat(cx, pw, DISC_HORIZON)
    discabort = build_disc_abort(cx, helpers, pw, threat_far, terrain)
    sqr = build_sqr(cx)  # rules/sqlaw.py: square-law ratio vs a village's militia
    new_ids.add(sqr)
    helpers['claim'], helpers['held'] = build_claim(cx, helpers), build_held(cx)  # rules/tasks.py: task claims
    new_ids.update({helpers['claim'], helpers['held']})
    vcore = build_vsup_core(cx, land, helpers['trip'])  # shared siege supply check (raidsup, siege-join)
    helpers['vsupd'] = build_vsup(cx, land, helpers['trip'], vcore, lifted=True)  # first: campaign_probe keeps the LAST build's frame (the plain one)
    helpers['vsup'] = build_vsup(cx, land, helpers['trip'], vcore)
    new_ids.update({vcore, helpers['vsup'], helpers['vsupd']})
    helpers['field'] = build_field(cx, helpers, new_ids)  # rules/fieldable.py: the pool of a siege order (the launch gate's forecast `units`)
    new_ids.add(helpers['field'])
    # after vsupd: the launch gate refuses a neutral Pillage of a village we can annex now (capcontest.annex_now)
    spacing = build_spacing(cx, helpers, defend, land, home, homeown, new_ids)
    new_ids.add(spacing)
    report['annex-spacing'] = 1
    helpers['route'] = build_route(cx)  # rules/travel.py: next zone on a path around the deep desert
    helpers['route_nw'] = build_route(cx, worm=False)  # ... the same without the worm-activity pass
    helpers['ddline'] = build_ddline(cx)  # rules/travel.py: a straight line crosses deep desert
    new_ids.update({helpers['route'], helpers['route_nw'], helpers['ddline']})
    helpers['route_scr'] = build_route_scr(cx, helpers['route'])  # ... the base-kill column's screened route (screen.py; the plain one for everyone else)
    helpers['rlenws'] = build_rlen(cx, helpers['route'], worm=True, mode='scr', route_scr=helpers['route_scr'])  # the gate's first try: the screened walk
    helpers['rlenm'] = build_rlen(cx, helpers['route'], mode='flag', route_scr=helpers['route_scr'])  # the go's own walk times: the screened walk of an army whose gate took it
    new_ids.update({helpers['route_scr'], helpers['rlenws'], helpers['rlenm']})
    # (the plain rlen / rlenw below are built last: campaign_probe keeps the last build's frame)
    helpers['rlen'] = build_rlen(cx, helpers['route'])  # rules/travel.py: the length of the zone-route walk (the supply projection's leg)
    new_ids.add(helpers['rlen'])
    helpers['rlenw'] = build_rlen(cx, helpers['route'], worm=True)  # ... plus the worm hold of a walk over worm-prone ground (`_arrive_gate`, `_village_leg`)
    new_ids.add(helpers['rlenw'])
    helpers['rhop'] = build_rhop(cx, helpers)  # rules/travel.py: the `rhop` row of a route hop (which zone, worm activity)
    new_ids.add(helpers['rhop'])
    helpers['sval'], helpers['aval'] = build_sval(cx), build_aval(cx, pw)  # rules/value.py: task values (step 2 stage 2)
    new_ids.update({helpers['sval'], helpers['aval']})
    helpers['board'] = build_board(cx, helpers)  # rules/board.py: task board, shadow gate (step 2 stage 3b)
    new_ids.add(helpers['board'])
    report.update(build_join(cx, helpers, supok, land, pw, threat, cover, militia, terrain, new_ids, neutral, sqr))
    helpers['tension'] = build_tension(cx)  # contact tension query (rules/tension.py): scoring, hunt, strat
    new_ids.add(helpers['tension'])
    helpers['dmzv'] = build_dmzv(cx)  # DMZ village test (rules/dmz.py): scoring, raid, strat
    helpers['dmzin'] = build_dmzin(cx)  # DMZ village inside our side (rules/dmz.py): annex, else liberate
    helpers['encl'] = build_encl(cx)  # enclave test (rules/dmz.py): dmzv, strat press
    new_ids.add(helpers['dmzv'])
    helpers['fclaim'] = build_fclaim(cx, forecast)  # free Annex gate (rules/claim.py): scoring
    new_ids.add(helpers['fclaim'])
    goalw = build_goal_weight(cx, helpers, new_ids)  # capture goal weight in the target scores (rules/goals.py)
    if goalw is not None:
        helpers['goalw'] = goalw
        helpers['goalhold'] = build_goal_hold(cx, helpers, new_ids)  # ... and its Authority hold (annex valuation)
        helpers['goallead'] = build_goal_lead(cx, helpers, new_ids)  # ... and a high goal's lead (annex valuation)
        helpers['afocus'] = build_annex_focus(cx, helpers, new_ids)  # ... and the faction's own Hegemony-race focus (rules/annex/focus.py)
    helpers['denwait'] = build_denwait(cx)  # rules/denwait.py: the coalition's wait for a held member's Authority (annex/scoring.py denial reading)
    new_ids.add(helpers['denwait'])
    helpers['pdrop'] = build_power_drop(cx, helpers, new_ids)  # rules/annex/powerdrop.py: an enemy village the launch gate refuses for power leaves the pick
    report.update(build_scoring(cx, new_ids, helpers))
    report.update(build_supply_block(cx, helpers, new_ids))  # rules/annex/scoring.py: no target right after InsufficientSupply
    hthreat = build_threat(cx, pw, prey=True)
    ttick = build_tension_tick(cx, helpers, threat)
    new_ids.add(ttick)
    # a contest of our own besieged village also counts and takes the armies refilling at a Resupply order, from PICK_LIFE
    helpers['dfree'] = build_free(cx, pw, PICK_LIFE, 0, resupply_ok=True)
    new_ids.add(helpers['dfree'])
    hunt = build_hunt(cx, helpers, pw, free, hthreat, land, terrain, supok, short, sieged, cover, defend, neutral,
                      owner_pw)
    raidable = build_free(cx, pw, RAID_LIFE, 0, resupply_ok=True)
    raidsup = build_raidsup(cx, vcore)
    helpers['ndland'] = build_ndland(cx)  # strat `_launch_ready` / keep read the campaign's arrival gate (bkcamp `_arrive_gate`); built before raid / strat
    for k_, fn_ in (('cfdec', build_cfdec), ('cfocc', build_cfocc), ('cfspare', build_cfspare)):  # rules/cfire.py: the Cease Fire decision shared by the order wrapper and the foothold capture (before the campaign)
        helpers[k_] = fn_(cx, helpers)
        new_ids.add(helpers[k_])
    for flags in ((True, True, False, True), (False, True, True, False), (False, True, False, False), (True, True, False, False), (False, False, False, False)):
        helpers[('agate',) + flags] = build_agate(cx, helpers, **dict(zip(('full', 'route', 'march', 'idle'), flags)))  # bkcamp/shared.py: the arrival gate, one function per flag set (`_arrive_gate` calls it)
        new_ids.add(helpers[('agate',) + flags])
    for key, drop in (('press_reach', False), ('press_drop_reach', True)):
        helpers[key] = build_agate(cx, helpers, full=True, route=True, idle=True, remember_route=False, assume_drop=drop)
        new_ids.add(helpers[key])
    helpers['press_force'] = build_press_force(cx, helpers)
    new_ids.add(helpers['press_force'])
    helpers['drop_budget'] = build_drop_budget(cx)
    new_ids.add(helpers['drop_budget'])
    helpers['gobasis'] = build_gobasis(cx, helpers)  # bkcamp/gobasis.py: the go's sendable power until an army is sent (phase.py `_emit_gobasis`)
    new_ids.add(helpers['gobasis'])
    relunits = build_relunits(cx, pw)  # rules/release.py: who leaves an occupation under way (release, raid split)
    new_ids.add(relunits)
    helpers['raidwhy'] = build_raid_why(cx, pw)  # rules/pressready.py: first failing gate of _launch_ready / raidable
    helpers['liblist'] = build_lib_list(cx)
    helpers['liblisted'] = build_lib_listed(cx, helpers['liblist'])
    new_ids.add(helpers['liblist'])
    helpers['pressmode'] = build_press_mode(cx, helpers)  # rules/pressmode.py: executable press mode (after dmzv, dmzin, ddclean, liblisted)
    helpers['supdiag'] = build_sup_diag(cx, helpers, land)  # rules/pressdiag.py: cached raidsup failure classification
    helpers['pressrej'] = build_press_rej(cx, helpers)  # rules/pressdiag.py: change-gated selector rejection row
    helpers['oppcost'] = build_oppcost(cx, helpers)  # rules/oppcost.py: 20-day incremental opportunity-cost & race-delta check
    new_ids.update({helpers['raidwhy'], helpers['liblisted'], helpers['pressmode'],
                    helpers['supdiag'], helpers['pressrej'], helpers['oppcost']})
    raid = build_raid(cx, helpers, pw, raidable, land, terrain, raidsup, cover, defend, militia, threat, free,
                      home, homeown, helpers['scores'], neutral, relunits, sqr)
    fpow = build_fpow(cx, pw)
    helpers['fpow'] = fpow  # rules/opsbrain/casting.py: the leader's army after a wipe (Administrative Burden)
    threat_in = build_threat(cx, pw, 0)  # strat keep: armies within r only (r = what arrives before our capture ends)
    helpers['threat_in'] = threat_in
    new_ids.add(threat_in)
    helpers['dmode_update'] = build_mode_update(cx, helpers)
    new_ids.add(helpers['dmode_update'])
    strat = build_strat(cx, helpers, pw, fpow, raidable, land, terrain, cover, defend, home,
                        short, neutral, threat)
    report.update(strat_levers(cx, new_ids))
    stance = build_pair_stance(cx)  # rules/pairs.py: the directed pair reading (leader / member / held siege); the war producers read it too
    helpers['peace_hold'] = build_peace_hold(cx, helpers)  # rules/peacepledge.py: unified pair-protection lookup (read by roleplay.aimod_rpban)
    helpers['peace_activate'] = build_peace_activate(cx, helpers)  # rules/peacepledge.py: immediate activation on incoming truce confirm (peace.py)
    new_ids.update({helpers['peace_hold'], helpers['peace_activate']})
    helpers['rpon'] = build_roleplay_on(cx, helpers)
    helpers['rpban'] = build_roleplay_ban(cx, helpers)  # orders may ask before the first pair tick
    helpers['rpadv'] = build_roleplay_adv(cx, helpers)  # rules/roleplay.py: the adviser's ban list entry (after rpon: it calls it)
    new_ids.update({helpers['rpban'], helpers['rpon'], helpers['rpadv']})
    # Step 31b: observable reputation, cooperation, timed silent pivots, and unified front-capacity budget (built before all consumers)
    helpers['war_active'] = build_war_active(cx)
    helpers['coop_ally'] = build_coop_ally(cx)
    helpers['spare_pw'] = build_spare_pw(cx, helpers)
    helpers['front_budget'] = build_front_budget(cx, helpers)
    helpers['trust_ok'] = build_trust_ok(cx, helpers)
    helpers['dmz_site'] = build_dmz_site(cx, helpers)
    new_ids.add(helpers['dmz_site'])
    helpers['pivot_state'] = build_pivot_state(cx, helpers)
    helpers['rep_delta'] = build_rep_delta(cx)
    helpers['rep_war'] = build_rep_war(cx)
    helpers['rep_treaty'] = build_rep_treaty(cx)
    helpers['rep_council'] = build_rep_council(cx)
    rep_tick = build_rep_tick(cx, helpers)
    front_peace = build_front_peace(cx, helpers, stance)
    new_ids.update({
        helpers['war_active'], helpers['coop_ally'], helpers['spare_pw'], helpers['front_budget'],
        helpers['trust_ok'], helpers['pivot_state'], helpers['pivot_update'], helpers['rep_delta'],
        helpers['rep_war'], helpers['rep_treaty'], helpers['rep_council'], rep_tick, front_peace,
        build_bk_divert(cx),
    })
    dmz = build_dmz(cx, helpers, fpow, defend, stance)  # rules/dmz.py: border observation, truce-break proposal
    early_bully = build_early_bully_tick(cx, helpers, fpow, defend, land, stance)  # rules/earlybully.py: map-layout-dependent early 1v1 bully target selector
    new_ids.add(early_bully)
    pguard = build_pguard(cx, helpers, fpow, defend, pw, stance)  # rules/dmz.py: truce-break proposal over our next Annex
    pwake = build_pair_wake(cx)  # rules/pairs.py: wake records of refused actions
    new_ids.update({stance, pwake})
    build_cg_war(cx, helpers, stance, fpow, new_ids)  # rules/cgwar.py: what a war is worth to us (the Diplomatic Congresses vote reads it)
    new_ids.add(build_order_war(cx, helpers, fpow, stance, pwake))  # rules/pairs.py: vanilla's war on a new order's peace target goes through the pair decision
    build_order_nowar(cx, new_ids)  # rules/pairs.py: a Move / Investigate / SendAssassin order at a peace partner completes without vanilla's war (after build_order_war)
    report.update(build_peace_gate(cx, helpers, stance, new_ids))  # reuses the stance synchronously
    report.update(build_treaty_scope(cx, helpers, new_ids))
    # Underworld HQs (rules/uhq.py): cap, placement, extension scores (under turret-steer on the same scoring call)
    uhqval, uhqgain = build_uhq_value(cx), build_uhq_best_gain(cx)
    uhqpay = build_uhq_pay(cx, uhqgain)
    new_ids.update({uhqval, uhqgain, uhqpay})
    report.update(build_uhq_cap(cx, helpers, uhqpay, new_ids))
    report.update(build_orni(cx, helpers, new_ids, land))  # rules/orni.py: 4+ ornithopters, harvester escorts in safe mode
    report.update(build_uhq_place(cx, helpers, uhqgain, uhqpay, new_ids))
    report.update(build_uhq_goal(cx, helpers, new_ids))  # rules/uhqgate.py: the install is not refused by the Solari goals
    report.update(build_uhq_try(cx, helpers, new_ids))  # rules/uhqgate.py: row of the install's result
    uhqx = build_uhq_ext(cx, helpers, uhqval, new_ids)
    spf = build_spice_first(cx, helpers, new_ids)  # Refinery first on a spice village (rules/build.py)
    eco = build_econ_score(cx, helpers, new_ids)  # stall bans, water need, extractor / intel (rules/econ.py)
    aub = build_auth_build(cx, helpers, new_ids)  # Authority buildings by the Authority they add, noted into the reservation (rules/authbuild.py)
    wnd = build_wonder(cx, helpers, new_ids)  # wonders: near our base, away from the middle, on discounts (rules/build.py; inside main-rank so vetoed sites stay NaN before SGB put_cost)
    mrk = build_main_rank(cx, helpers, new_ids)  # main-base buildings above village buildings once the income supports them, noted into the reservation (rules/mainrank.py)
    afw = build_airfield(cx, helpers, threat, new_ids)  # remote villages: Airfield first, spaced (rules/build.py)
    trt = build_turret_steer(cx, helpers, threat, cover, new_ids)  # exposed/standing-threat MissileBattery steering (rules/build.py)
    rsv = build_reserve_hold(cx, helpers, new_ids)  # the reservation's hold is the outermost stage (rules/reserve.py)
    report.update(build_bscore(cx, helpers, new_ids, [
        ('uhq-ext', uhqx, False),
        ('spice-first', spf, False),
        ('econ-score', eco, False),
        ('auth-build', aub, False),
        ('wonder-steer', wnd, True),
        ('main-rank', mrk, False),
        ('airfield-steer', afw, False),
        ('turret-steer', trt, False),
        ('reserve-hold', rsv, False),
    ]))
    report.update(build_bpick(cx, helpers, new_ids))  # diagnostics: the building pair vanilla picks (rules/build.py)
    report.update(build_bres(cx, helpers, new_ids))  # picked-building results, stall bans (rules/econ.py)
    sengage = build_siege_engage(cx, helpers, pw, threat, cover, militia, terrain, neutral)
    idle = build_free(cx, pw, 0, 0, patrol_ok=False)
    helpers['wormheld'] = build_wormheld(cx)  # worm-flee hold: out of vanilla's Resupply / mission picks
    new_ids.update({helpers['wormheld'], helpers['wormonly']})
    report.update(pick_life(cx, helpers, idle, new_ids))
    report.update(build_flee_stamp(cx, helpers, new_ids))  # rules/heal.py: map `fled` for the retreat lock
    helpers['occhold'] = build_occhold(cx, helpers)  # rules/occhold.py: an occupier in range stays out of vanilla's Resupply (no_regen_heal reads it)
    new_ids.add(helpers['occhold'])
    report.update(no_regen_heal(cx, helpers, new_ids))
    report.update(build_mp_gate(cx, helpers, new_ids))  # ... unit picks ignore the Manpower goals
    report.update(build_cp_need(cx, helpers, new_ids))  # ... CP building scored when the army is capped
    report.update(build_cp_defense(cx, helpers, new_ids))  # ... no all-in defense because CP is full
    report.update(build_sol_recruit(cx, helpers, new_ids))  # rules/solcarry.py: no recruit the Solari net + stock cannot carry
    report.update(build_sol_buy(cx, helpers, new_ids))  # ... a recruit's upkeep is debited from the net's means at once
    report.update(build_sol_balance(cx, helpers, new_ids, pw))  # ... in debt the armies with least power per upkeep are disbanded
    report.update(build_quest_hold(cx, helpers, new_ids))  # rules/questhold.py: a Spice-costing quest waits while the tax would go uncovered
    report.update(install_quest_claim(cx, helpers, new_ids))  # rules/questhold.py: legitimate smart quest claiming & reward selection
    report.update(build_spice_hold(cx, helpers, new_ids))  # rules/trade.py: vanilla's Spice exchange keeps the share the tax needs
    report.update(build_tax_settle(cx, helpers, new_ids))  # rules/taxprobe.py: log the contract's numbers at the settle (`taxat`)
    report.update(build_siege_choam(cx, helpers, new_ids))  # rules/siegespend.py: vanilla's CHOAM share buy waits while our base is besieged
    report.update(build_defense_truce(cx, helpers, new_ids))  # ... a Defense's enemy group never holds a peace partner's army
    report.update(build_base_alarm(cx, new_ids))  # rules/heal/homehold.py: our main base's Defense at the first enemy within 80, not at the siege
    report.update(build_peace_targets(cx, helpers, new_ids))  # ... no worm ride / ArmyFight action on a peace partner's army
    report.update(build_treason_action(cx, helpers, new_ids))  # ... no ArmyFight / ArmySiege from checkActionOrder on a faction we are not at war with (treason)
    report.update(build_buy_log(cx, helpers, new_ids))  # ... `buyx`: why a unit buy failed (diagnostic)
    report.update(build_doctrine(cx, helpers, new_ids))  # rules/doctrine.py: unit mixes + gear sets from docs/strategy
    report.update(build_cp_overflow(cx, helpers, new_ids, idle))  # roster upgrades read the active doctrine
    report.update(build_gear_gate(cx, helpers, new_ids))  # rules/doctrine.py: armory gear Solari goal gate
    report.update(build_research_steer(cx, helpers, new_ids))  # rules/research.py: Siege Incentives while a leader must be killed
    report.update(build_deploybase(cx, helpers, new_ids))  # rules/deploybase.py: unblock DeployMainBase sres=3000 starvation & forward 2nd/3rd ImpBase deployment
    report.update(build_oppress(cx, helpers, new_ids))  # Harkonnen oppress when Manpower >= OPP_MP
    report.update(build_vernius_patents(cx, helpers, new_ids))  # Vernius smart PatentDev & BlackoutDev (WaterSellersContacts banned from Blackout)
    report.update(build_term_probe(cx, helpers, new_ids))  # rules/orders.py (before order-keep, which redirects the closure's removeUnits): logs why an order dies at once (refused Shuttle step)
    report.update(build_term_cancel(cx, helpers, new_ids))  # rules/orders.py (before siege-keep): logs `tcan` (canBeAttacked / isUnderSiege / areAtPeace) at every siege cancel of the termination closure
    report.update(build_cfire(cx, helpers, new_ids))  # rules/cfire.py (after term-cancel): a siege on a Cease Fire target waits out a short block
    report.update(build_siege_keep(cx, helpers, new_ids))  # rules/orders.py: a dead lone besieger doesn't scrap the siege (before order-keep: it finds the closure by its removeUnits call)
    report.update(build_defense_keep(cx, helpers, new_ids))  # rules/defkeep.py (before order-keep: it finds the closure by its removeUnits call): the main base's Defense is not ended Success while the base is really attacked
    report.update(build_order_keep(cx, helpers, new_ids))  # rules/orders.py: one dead unit doesn't scrap a siege before Action
    report.update(build_win_end(cx, helpers, new_ids))  # rules/winend.py: the `win` row at the first victory the game would have given (match.ps1 ends the match there)
    report.update(build_elim(cx, helpers, new_ids))  # rules/elim.py: the `elim` row at a faction's elimination, no result screen (it stops game time), so the match plays on
    report.update(build_take_keep(cx, helpers, new_ids))  # rules/orders.py: one army taken by another order doesn't scrap it
    strand = build_strand(cx, helpers, idle, unsafe)
    report.update(build_patrol_gate(cx, helpers, hsafe, own, pw, new_ids))
    report.update(build_rpoint(cx, helpers, threat, new_ids))  # rules/rally.py: recruits not delivered into a lost fight
    air = build_air(cx)  # rules/deploy.py: at-war flying armies near a unit (what an installed F_Special_2 can hit)
    helpers['air'] = air  # rules/deployunits.py: Fremen F_Special AA deploy / undeploy
    new_ids.add(air)
    undeploy = build_undeploy(cx, helpers, air)
    report.update(build_ability_gate(cx, new_ids))
    report.update(build_aa_gate(cx, helpers, air, new_ids))
    report.update(build_ship_ability_gate(cx, helpers, new_ids))  # rules/shipbrain/: composes on top of aa-gate
    report.update(build_pannex_gate(cx, helpers, new_ids))  # rules/pannex.py: vanilla's PeacefullyAnnex gated
    report.update(build_ops_block(cx, helpers, new_ids))  # rules/ops.py: vanilla launches no military op
    report.update(build_ops_gate(cx, helpers, new_ids))  # rules/ops.py: siege orders carry no op lists
    report.update(build_ops_buy(cx, helpers, new_ids))  # rules/opsbrain/buying.py: buy candidates = loadout wants
    report.update(build_agent_steer(cx, helpers, new_ids))  # rules/opsbrain/agents.py: agents fill the loadout infiltrations
    report.update(build_assassin_rows(cx, helpers, new_ids))  # rules/opsbrain/assassin.py: assassination rows, Cell Search filter
    report.update(build_isai_guard(cx, helpers, new_ids))  # rules/isai.py: `ai true` leaves running AIs alone
    sdrop = build_sdrop(cx, helpers, pw, land, supok, threat)  # rules/sdrop.py: our Supply Drop use (task lock, emergency)
    report.update(build_sdrop_buy(cx, helpers, new_ids))  # rules/sdrop.py: no second unlocked drop bought
    report.update(build_sdrop_trip(cx, helpers, new_ids))  # rules/sdrop.py: a locked drop lifts vanilla's InsufficientSupply cancel
    report.update(build_wplan(cx, helpers, new_ids))  # rules/ride.py: worm or walk plan (thumpers claimed at once)
    report.update(build_wride(cx, helpers, new_ids))  # rules/ride.py: ride results, stalled Worm steps walk
    ride = build_ride_tick(cx, helpers)  # rules/ride.py: map `wfree` (reach, trip budgets, contest ETA), `tstk`
    danger = build_danger(cx)
    memory = build_memory(cx, helpers, danger, threat, own)
    report.update(harvest_fields(cx, danger, helpers, new_ids))
    report.update(harvest_flee(cx, danger, threat, helpers, new_ids))
    wormflee = build_worm_flee(cx, helpers)
    wormrel = build_worm_release(cx, helpers)  # rules/worm.py: re-send a siege army whose worm hold ended
    striking = build_striking(cx)  # en-route strike state (rules/strike.py): read by dstep / stage / gather / spos
    helpers['striking'] = striking
    report.update(strike_skip(cx, new_ids, striking, helpers['wormonly'], helpers))
    strike = build_strike(cx, helpers, pw, threat, cover, striking)
    new_ids.update({striking, strike})
    dstep = build_desert_step(cx, helpers)
    stage = build_stage(cx, helpers)
    gather = build_gather(cx, helpers)
    # rally: active threat at D and rally-point safety count movers only when they arrive there (not border shuffles)
    threat_arrive = build_threat(cx, pw, arrive=True)
    rally = build_rally(cx, helpers, pw, threat_arrive, mission, forecast)
    fpeace = build_force_peace(cx, helpers, stance)
    spact = build_stand_pact(cx, helpers, stance)  # rules/standpact.py: Influence at the cap buys a pact for Standing (proposal; pdec sends)
    spos = build_spos(cx, helpers, cover)
    report.update(build_keep_capture(cx, helpers, new_ids))
    report.update(gather_busy(cx, new_ids))
    sact = build_sact(cx, helpers, pw, militia)  # diagnostics only (rules/sdiag.py)
    sfire = build_sfire(cx, helpers, cover)  # diagnostics only (rules/sdiag.py): siege fire samples
    focus = build_focus(cx, helpers)  # rules/focus.py: which enemy a local group on one mission fights (micro, raze, strike read its stamps)
    release = build_release(cx, helpers, relunits, threat, neutral, cover)  # rules/release.py
    bunker = build_bunker(cx, helpers, pw, militia)  # rules/bunker.py: silence a capture's bunker partner
    sweep = sweep_stub(cx)  # the map sweep: swapped for the real one at the end (every map exists by then)
    edmg_emit = build_edmg_emit(cx, helpers, new_ids)  # rules/combatobs.py: shared `edmg` row emitter
    cobs_flush = build_cobs_flush(cx, edmg_emit)  # rules/combatobs.py: bounded periodic flush of `cdmg` / prune of `cocc`
    openobs = build_open_observer(cx, helpers, pw, militia, new_ids)  # rules/openobs.py: read-only pre-selector opening observer
    new_ids.update({sweep, cobs_flush})
    # next Annex choices kept from raid and vanilla's Pillage gauge (rules/annexkeep.py; before raid, which reads them)
    akeep = build_annex_keep(cx, helpers, helpers['scores'])
    new_ids.add(akeep)
    ops = build_ops(cx, helpers, pw, threat, cover, militia, land)  # rules/opsbrain/casting.py: our operation casts
    drain = build_drain(cx, helpers, militia, cover)  # rules/drain.py: worn-down sieges called off
    astall = build_astall(cx, helpers)  # rules/annex/stall.py: an Annex that can't pay or start its capture is called off
    rsguard = build_rsguard(cx, helpers)  # rules/rsguard.py: a resupply walk away from its target turned around
    pcdump = build_pcdump(cx, helpers)  # rules/econ.py: late plascrete factories out of full villages
    sres_scrub = build_sres_scrub(cx, helpers)  # rules/reserve.py: scrub orphaned vanilla ERRStructureBuilding reservations
    leash = build_leash(cx, helpers, cover, pw)  # rules/leash.py: worn chase armies out of enemy land / guns
    opzone = build_opzone(cx, helpers)  # rules/opzone.py: armies out of Toxic Vapors / Orbital Strike zones
    intel = build_intel(cx, helpers, pw, land)  # rules/intel.py: fog of war, sightings first
    tasks = build_tasks_tick(cx, helpers, new_ids)  # rules/tasks.py: claims refreshed from our orders
    new_ids.add(tasks)
    choam = build_choam_tick(cx, helpers)  # rules/choam.py: CHOAM market row + per-faction finish estimate (maps chfin / chlim)
    new_ids.add(choam)
    council = build_council_tick(cx, helpers)  # rules/council.py: Governor finish estimate (maps cnfin / cnlim) + `cnest` row
    new_ids.add(council)
    helpers['request_executors'] = (*helpers.get('request_executors', ()), 'allocateBallot')  # rules/ballotreq.py runs it in the placeVotes wrapper (before build_goals reads the kinds)
    helpers['cmd_pledgeVote'] = build_pledge_cmd(cx, helpers, new_ids)  # rules/councilpledge.py: v4 pledgeVote admission
    ptick = build_peace_cmd(cx, helpers, new_ids)  # rules/peacepledge.py: v4 seekTruce/keepPeace/reviseDecision + lifecycle tick
    bkill = build_bkill_tick(cx, helpers)  # rules/bkill.py: victory observation (routes, ETAs, leader)
    victory = build_victory_tick(cx, helpers)  # rules/victory.py: the one victory decision, level = its projection
    bkprop = build_bkill_propose(cx, helpers)  # rules/bkill.py: proposals: war on the leader, coalition truce offers
    trtick = build_trade(cx, helpers, stance, new_ids)  # rules/trade.py: Spice need, offer, executor, incoming (after the peace gate, before the dip observer)
    tcmd = build_trade_cmd(cx, helpers, stance, new_ids)  # rules/tradepledge.py: v4 quoteTrade/commitTrade + directed-pair reconciliation ahead of autonomous initiation
    trtick = [tcmd, *trtick]
    bmarket = build_black_market(cx, helpers, new_ids)  # rules/blackmarket.py: a Spice tax gap the markets cannot close is bought from a black market
    poih = build_poi_harvest(cx, helpers, new_ids)  # rules/poiharvest.py: background FieldAgents & PayResources POI harvester
    pdec = build_pair_decide(cx, helpers, fpow, stance, pwake)  # rules/pairs.py: the one decision per pair (after every producer)
    # the campaign's own entry test: life / supply at its refill floor (BC_DEP_*), not vanilla's 0.9 (an army between the floors
    # fell to vanilla's Resupply trip, 400-900 away, while M counted it); below the floor vanilla heals it
    bkfree = build_free(cx, pw, BC_DEP_LIFE, BC_DEP_SUP)
    bkcamp = build_bk_campaign(cx, helpers, pw, bkfree, new_ids)  # rules/bkcamp/: stage 3 campaign (muster / go / regroup)
    shipbrain = build_ship_tick(cx, helpers, new_ids)  # rules/shipbrain/: ship & frigate survival, abilities, Altar gear
    depunits = build_deployunits(cx, helpers, new_ids)  # rules/deployunits.py: ground deployables (Artillery, Repair, AA)
    new_ids.update({bkcamp, shipbrain, depunits})
    new_ids.update({bkill, victory, bkprop, pdec})
    # Play order per faction tick (wrapped by gate_tick below so VANILLA_FACTIONS skip the whole chain).
    # Build order matters too: register executors above before build_goals reads them inline here;
    # lifted vsupd / screened rlenws build before plain vsup / rlen (campaign_probe keeps the last frame);
    # late redirects (wind_fallback, observers, resupply guards) and install_sweep's stub swap run after.
    chain = build_chain(cx, [
        # 1. Intel, task claims, opening snapshot, worm/route state, danger memory, worm holds (ahead of selection)
        intel, tasks, openobs, ride, memory, wormflee, wormrel,
        # 2. Inline test harnesses and goal/command selection (build_goals reads registered executors above)
        *build_worm_test(cx, helpers, new_ids),
        *build_op_test(cx, helpers, new_ids),
        *build_goals(cx, helpers, new_ids),
        # 3. Diplomacy, economy, victory, and pair-decision producers (trtick reconciles commands ahead of autonomous trading)
        ptick, ttick, rep_tick, dmz, pguard, choam, council, bkill, victory, early_bully, bkprop, fpeace, front_peace, spact,
        *trtick, bmarket, poih,
        # 4. Pair decisions (one diplomatic decision per pair, after every producer above)
        pdec,
        # 5. Strategic posture, campaigns, combat picks, and economy cleanup (akeep before raid; hunt/raid claim armies)
        shipbrain, depunits, bkcamp, strat, hunt, leash, opzone, pcdump, sres_scrub, akeep, sdrop, raid, rally, ops,
        # 6. Group focus owns its detachment before strike recruits the remaining marchers.
        drain, astall, rsguard, sengage, focus, strike, stage, gather, spos, dstep, discabort, undeploy, strand, release, bunker,
        # 7. Diagnostics, combat observer flush, and map sweep at the end (stub here; install_sweep swaps in the real sweep last)
        sact, sfire, cobs_flush, sweep,
    ])
    tick = gate_tick(cx, chain, new_ids)  # rules/vgate.py: VANILLA_FACTIONS skip the chain (unchanged when empty)
    new_ids.update({bunker, drain, astall, rsguard, leash, opzone, pcdump, sres_scrub, ride, sdrop, dmz, pguard, sact, sfire, focus, release, hthreat, hunt, raidable, raidsup, militia, home, homeown, raid, fpow, strat, sengage, threat_far, discabort, idle, strand, undeploy, danger, wormflee, wormrel, dstep, stage, gather, rally, threat_arrive, fpeace, spact, spos,
                    memory, intel, ops, tick})
    report['strand'] = 1
    report['worm-flee'] = 1
    report['desert-step'] = 1
    report['stage'] = 1
    report.update(log_worm_kill(cx, helpers, new_ids))
    report.update(build_wind_fallback(cx, helpers, new_ids))  # last: also redirects our own rules' calls
    report.update(build_dip_observer(cx, helpers, new_ids))  # rules/dipobs.py: `dsend` `dans` `dwar` `dtrt` `dtend` rows (observer only)
    report.update(build_combat_observer(cx, helpers, new_ids, edmg_emit))  # rules/combatobs.py: `sown` `sdone` `edmg` `edead` `bdead` `occ` rows (observer only)
    report.update(build_offer_cap(cx))  # rules/offercap.py: vanilla doTrade's offer gives its own finalQty, not the whole stock
    report.update(build_council_observer(cx, helpers, new_ids))  # rules/council.py: `cnf` `cnr` `cnv` rows at each council's close (observer only)
    report.update(build_council_speaker_observer(cx, helpers, new_ids))  # rules/councilspk.py: the Speaker rerolls LossOfRights while it holds a charter
    report['undeploy'] = 1
    report['shipbrain'] = 1
    report['deployunits'] = 1
    report['raid'] = 1
    report['bunker-split'] = 1
    report['annex-wait'] = build_annex_wait(cx, helpers, new_ids)
    report.update(build_stop_stamps(cx, helpers, new_ids))
    report.update(build_empty_resupply(cx, helpers, new_ids))  # rules/orders.py: no empty retreat Resupply orders
    report.update(build_noslot_resupply(cx, helpers, new_ids))  # rules/orders.py: no Resupply to a target with no slot beside it
    report['strat'] = 1
    report.update(install_sweep(cx, helpers, new_ids, chain, sweep))  # last: sees every added map; its stub is in the chain
    report.update(build_demo_gate(cx, helpers, new_ids))  # rules/econ.py: vanilla surplus demolition only when it lasts
    report.update(build_goal_smooth(cx, helpers, new_ids))  # ... over / under-producing readings averaged (after cp-need)
    return report, tick
