"""Shared AI tuning values (docs/AI-POLICY.md §4).

Keep derived values in dependency order. Bytecode emitters and mutable build state
belong in common.py; this module depends only on the game-data reader.
"""
from rules.game_data import game_rows, no_building_factions


def _attr_index(aid):
    """Row index of attribute `aid` in this build's vanilla data (= its attribute index in the game), like const_index:
    a game update that shifts or renames it fails the build here, never silently reads another attribute."""
    return [r['id'] for r in game_rows('attribute')].index(aid)



SAFE_R = 300       # radius around a healing structure for the safety check
TEN_T = 10         # s: contact tension tick (rules/tension.py, AI-POLICY §5c)
TEN_R = 140        # a village within this of ours is a contact partner (one turret range + a little)
TEN_NEAR = 60      # ... at this distance or closer tension rises at full speed ...
TEN_FAR_W = 0.25   # ... and at TEN_R at this share of it (linear in between)
TEN_UP = 0.056     # tension per tick at full speed: full after ~3 min
TEN_HOT = 2        # x while anyone besieges the partner or at-war armies stand at our village
TEN_DOWN = 0.1     # tension lost per tick without a partner
TEN_LOG = 30       # s: `tension` log throttle per faction
TEN_ENTER = 1.0    # contest entry at full tension (ENTER at 0): a capture next to our village is fought even
                   # slightly ahead (Atreides let Fremen take Aid-Al'ha, 85 from Qal-nit, while short of 1.5x)
TEN_GATE = 0.99    # tension at the cap: an at-war owner's partner village is listed for vanilla Annex / Pillage even at
                   # desiredStatus 0 (its other villages stay unlisted); strength checks (siege-join, launch) still decide
TEN_FAIL = 0.5     # a vanilla launch on a tension partner that creates no order (too strong for us) x this on that pair
HEAL_COMMIT = 15   # s: a fight retreat keeps the heal structure it picked first this long (rules/heal.py)
RG_T = 30          # s: a fight retreat's committed structure is the faction's fall-back point for that area this long
RETREAT_CLEAR = 150  # a fight-retreat heal target this close to the fight's centre is in the fight (= RALLY_MIN)
INFIGHT_T = 30     # s: an army that left its own heal structure while losing a fight there judges it at OWN_T this long
STICKY = 2.0       # current resupply target is abandoned only when threat > own * STICKY
PENALTY = 1 << 28  # overwhelming threat: added to squared distance (map ~2000 -> 4e6), so any safe structure wins
DETOUR = 250       # contested threat: key + DETOUR^2, i.e. a safe structure wins only if not much farther
OVERWHELM = 2.0    # threat > (own + self) * OVERWHELM = overwhelming
HORIZON = 20       # s: moving hostile armies that can reach the circle within this count as threat (speed ~6 u/s)
HUNT_R = 450       # our free armies within this distance of the target join
LOCAL = 250        # threat radius around the target
DEFEND_R = 500     # enter: prey must be within this of one of our structures (defensive posture)
LIB_REACH = 450    # a Liberate target farther than this from our land is no candidate (no free drop / worm ride)
LIB_KEEP = 0.5     # spacing: a Liberate / Raze leaves about half our army home; the hostile armies that reach our land
                   # before we are back (x ENTER) must be held by that (x OWN_T)
LEASH = 650        # abort: nearest group member farther than this from all our structures
WON_R = 150        # abort `won`: contest whose village is no longer besieged, group core this far from it (= CONTACT)
CONTACT = 150      # "in contact" distance (supply trigger only fires when out of contact)
CHECK = 3          # s between abort passes
START = 10         # s between start passes
HOME_R = 300       # enter: an enemy on its own zone is huntable only this close to one of our structures
HOME_EXIT = 400    # abort: ... and the hunt is cancelled once it is farther than this from all of them
BASE_KEEP = 250    # hunt: an at-war main base this close to the prey adds its defense to the threat, x (1 - d / this)
                   # (soft: no leash; its guns reach 80, the rest is the walk back under them on draining supply)
CRUSH_T = 10       # s: hunt `supply` abort waived while we are on the prey and crush it, for this much of it running at most
DRIFT_R = 575      # abort `drift`: nearest group member farther than this from our structures, none of ours in CONTACT
HUNT_TO = 2.5      # hunt force: nearest free armies until this x their side (prey + armies free to come within
                   # REACT_R) / terrain (KILL where the start needed KILL); Smugglers sent all 8 armies (271k) at one 40k
                   # H_Soldier and left their front empty
HUNT_CAP = 2       # ... and past HUNT_CAP x (prey group size) + 1 armies, stop as soon as the entry ratio holds
                   # (a loner: 3, a pair: 5); contests of our besieged villages take every free army
CONTEST_W = 10 ** 9 # start score offset for a contest (prey besieging a structure near us): outranks every chase
CONTEST_NEAR = HOME_R  # a contest of a village not ours counts as an objective (CONTEST_W, `objective`) this close
DIST0 = 100        # start score = H / (distance of our nearest free army + DIST0)^2 (+ CONTEST_W for a contest)
ENTER = 1.5        # policy enter ratio
ABORT = 0.7        # policy abort ratio (buffer: an even-ish open-field fight, 1-2 armies down, is kept)
OWN_T = 1.3        # terrain factor on our own zone: we heal and resupply there, they drain (defender advantage)
DECAY_ZONES = {'AcidLake': 0.1, 'AcidLake_Red': 0.1, 'AcidLake_Volcanic': 0.1, 'TheDesolation': 0.4}
                   # Zone.kind (region id) -> ground life lost per day there (cdb traits R_AcidLake / R_TheDesolation,
                   # Unit_Ground_LifeDecay_Flat): off our zone the terrain factor x max(DECAY_FLOOR, 1 - rate x DECAY_DAYS)
DECAY_DAYS = 2.5   # ... days (30 s) a fight / capture keeps us there (Fremen chased Smugglers through Acid Lakes past
                   # Aradah 24:12-25:09: balance 129 -> 0.06, retreat)
DECAY_FLOOR = 0.4  # ... never below this (The Desolation: 40% / day)
ENEMY_T = 0.8      # terrain factor on an at-war faction's zone: they heal, we drain (attack there needs 1.5/0.8)
RETREAT_LATCH_T = 10  # s: a forced retreat of ours (heal.py disengage / trespass) holds its fight at 0 this long
RETREAT = 0.65     # = data AI_WarzonePowerEstimation_RetreatRatio (patches/data.json); balance x terrain is compared
RETREAT_RELEASE = 1.0  # balance above which the latch of vanilla's own retreat ends before RETREAT_LATCH_T s (even odds: we are no longer the weaker side; heal/vlatch.py)
FLEE_ETA = 3       # s: 'imminent' = hostiles in contact range or able to get there within this
FLEE_R = 80        # contact range around a structure / army (warzone radius is 80)
HOME_HOLD_R = 2 * FLEE_R  # a fight whose centroid is this close to our main base is the base's fight (its warzone and the base's contact range overlap): held, never fled (heal/homehold.py)
AT_HOME_R = 120    # an army this close to a healing structure is 'at home': it stays unless attack is imminent
STRAND_NEAR_T = 15  # s: strand moves a supply-losing idle army next to our structure into it at most this often
HUNT_GAP = 30      # s between two hunt starts of one faction (policy commit; also covers vanilla early cancels)
MIN_LIFE = 0.9     # free army life ratio (= vanilla getUnits minLife)
MIN_SUPPLY = 0.9   # free army supply ratio (= vanilla getUnits minSupply)
SUP_U = 0.35       # supply budget per map unit to our land: drain 50/day (data Army_Supply_DailyDrain, 30 s day)
                   # = 1.67/s at ~6 u/s = 0.28/u, x1.25 margin
SUP_DRAIN_S = 50 / 30  # data Army_Supply_DailyDrain 50 per 30 s day: supply per second off our land (and in a fight)
SUP_RESERVE = SUP_DRAIN_S * 10  # ... plus this much in reserve (~10 s of drain, absolute: max supply ranges 65-440 by
                   # faction and upgrades, a share of it made the reserve 6-44). `short` = losing supply and below the budget
SUP_WALK = 0.28    # raw drain per map unit walked (SUP_U without the margin). Fight retreat: a short army with
                   # supply < SUP_WALK x distance to our land is `stranded`: fleeing starves it on the way anyway (and
                   # gets it shot in the back), so it isn't penalised and keeps a fight it is winning (Atreides left a
                   # 1.9:1 fight at 0 supply 250 from home: 4 of 5 armies died fleeing)
SUP_ENTER = 1.25   # hunt start: joining armies need this x the budget at the target (hysteresis vs abort `supply`)
SUP_PEN = 0.6      # fight retreat: balance x (1 - SUP_PEN x share of our fight power that is short on supply)
COVER_R = 130      # turret cover: a structure's turrets / main base guns reach this far from its centre (data: range
                   # 80 for MissileBattery and main bases, + turrets placed around the centre). Also the bunker pair
                   # distance: two villages this close cover each other
TURRET_SPREAD = 40 # a village turret covers a point within its own attack range of it in full, fading to 0 this much
                   # beyond (the fight's armies spread around the point); measured from the building, not the village
                   # centre: Ash-bat's battery (98 from Tuo-Al'waz) reached a few Atreides units yet counted in full
STAGE_R = COVER_R  # stage: a siege's regroup point stays this far from the target: out of its turrets (the militia
                   # trigger is almost at the village) and not loitering in it; Fremen's first 2 of 6 armies on Hadur
                   # stood 15-50 from it 150 s in Regroup and were shot down
STAGE_SEE = 320    # stage: a walking army is staged once this close (its own position then shows its approach side)
MB_GUN_W = 3       # main-base guns count this many times (our cover and vanilla's sizing): Fremen sized Sadnin, 113 from
                   # Arrakeen, at 1.7:1 and read 2-13 while the guns took 6 of 10 armies (provisional, one fight)
TURRET_H = 1500    # turret -> army power: offensivePotential x this HP (~one 3-unit army's health): a MissileBattery
                   # ~ one army, a main base ~ two ("feared more, not overwhelmingly"); calibrate from hunt `T`
BK_BAL_R = 400    # fight retreat: a fight this close to the main base our Raze order (Engage / Action) targets takes at
                  # least that order's live balance (heal.py `bkbal`), when one of its armies is within BK_BAL_NEAR
BK_BAL_NEAR = 160 # of the fight's centroid (match 39: Smugglers' 5:1 Raze cancelled by a fight 250 out)
BK_ENGAGE_R = 70  # a wave army of the base kill fights only what engages it at the main base: an army target farther than
                  # this from the base (siege stand-off ~31 + a Hawk's range 35) is no fight for it (micro.py `wchase`: the
                  # ArmyFight is refused; raze.py sends it back to ArmySiege). Killplan 190306: two Hawks at 70-110 out drew
                  # Smugglers' 12 wave armies 60-130 from Arrakeen, base 99 -> 86
BK_DR_LIVE = 15   # s: a direct raze (bkstate RAZE_ACT) that acted this recently is live: it holds the go (bkill)
                  # and fights near its base read the coalition (heal)
MARCH_JOIN_R = LOCAL  # fight retreat `mbal` / go join: the marching stack (our go's marchers and the plan partners') this close to a
                  # fight with one of our marchers in it counts as present (a stack that plows through fights as one stack); killplan 020953:
                  # the column was 100-135 long, the front half read raw 0.74 x 0.8 against 346k and fled while the rear half (stack 2.1 x) marched on
MARCH_LAW = 2 + next(r['value'] for r in game_rows('constant') if r['id'] == 'AI_PowerBalance_ArmyLengthFactor')  # exponent of the engine's warzone balance in
                  # the army count (valueCache[1117], 1.8; HPowerScore.computeAgainst: sum potential x sum health x count^factor): the march stack's raise is R^MARCH_LAW, R = power ratio (retreat.py `_rt_march`)
MARCH_JOIN_T = 15 # s: the engaged stack's fight point (`mfx` / `mfy` / `mft`) draws the marchers within MARCH_JOIN_R this long; the engaged point (`mex` / `mey` / `met`) holds the marchers inside FLEE_R in the fight this long
MARCH_TRADE_LOSS = 0.25  # the march stack's trade (retreat.py `_rt_march` `mtrd`): read once the stack lost this share of its power peak in the fight (a guess; killplan 082449 Harkonnen 417k -> 302k = 0.28, Fremen 15 -> 5 armies)
MARCH_TRADE_GAP = 30     # s: a march fight not read for this long is over; the next one starts a new peak
MARCH_TRADE_BASE = 0.6   # armies per 1% of the base's life taken that a fight earns (the kit strike's bar, phase.py BC_KS_TRADE): the base-damage credit of a trade
MARCH_BAD_T = 20         # s: a stack whose trade read bad this recently ends its go in regroup (bkcamp/phase.py `kfbad`)
SITE_WZ_R = 130    # fight retreat: a warzone whose centroid is this close to the sietch / renegade base of our running
                   # strike is that strike's fight (its garrison fights around the structure; = COVER_R)
OWN_COVER_ATK = 0.5  # our turret cover on an attack target (siege, raid, press) counts this share: a battery hits only
                     # units within ~80 of where it stands and doesn't follow the fight; in full when we defend.
                     # A sietch / renegade-base strike counts none (user rule; Harkonnen Tabmah: 1.39x passed, -98%)
KILL = 3.0         # "kill it on the way": a chase under enemy turret cover, or while we defend, only if the prey is
                   # in CONTACT of our free armies and we have KILL x (its threat + turret cover)
BUNKER_W = 1.3     # vanilla target score x this for a village that forms a bunker with ours (Annex / Liberate)
GATHER_R = 900     # contest of our OWN besieged village: free armies this far away join (vanilla Regroup gathers)
DEF_NEAR_R = 300   # aimod_defend / contest stake: a structure this close to our active main base is the home front
CONTEST_PIL_W = 0.5  # contest band (x CONTEST_W) of a pillage: below every capture contest, above every chase
CONTEST_HOME_W = 0.25  # ... + this for a contest within DEF_NEAR_R of our main base: home captures > far captures >
                     # home pillages > far pillages
HOME_RING_R = 250  # a neutral village this close to our active main base, besieged by an at-war faction, is defended
                   # like our own (aimod_defend: posture, contest from GATHER_R, our walking Annexes released)
RENEGADE_R = 150   # aimod_defend: a Renegade_Drop raid army this close to a raider-besieged village = a Takeover
NEUTRAL_AT = 60    # aimod_neutral: a raider not targeting us counts only this close to p (it never auto-engages us, REVERSING)
DEF_HOPE_IN = 1.0  # aimod_defend: skip a defense whose battle forecast side (defend, DEF_FC_T; = the dgate measure) is
DEF_HOPE_OUT = 1.2 # ... below this x their side there; it counts again at this (hysteresis)
DEF_HOPE_COMMIT = 0.7  # ... and within RALLY_COOL of a rally commit (map `rlyc`), below this only: the commit decided
                   # at >= even, a hopeless flip at even 10 s later dropped it (Harkonnen Eydak 8:55 commit 380k vs 312k,
                   # 9:05 dstop at 362k vs 363k: all armies fled, the 6 freed ones left for an Annex)
DEF_STAKE_K = 1.0  # defense stake (rules/vheg.py aimod_stake): the village's Hegemony weight (aimod_vheg: special region 1.0,
                   # Crafts Workshop 0.5 each) divides every defense bar (DEF_HOPE_IN / _OUT / _COMMIT, DEF_GATE, the rally's
                   # race / here / cap / timeout tests) by 1 + this x weight: losing it costs that much more of the race to 30k
                   # (Atreides' 1800-Hegemony Aldalus, conceded at forecast 0.88 and 0.71 to 16 Smugglers armies, g3080-3278)
DEF_STAKE_FLOOR = 0.5  # ... never below this x the bar: a stand against less than half their side is feeding armies, not wearing them down
BUNKER_MB = 1.5    # Annex score x this for a neutral village within BUNKER_R of our main base (was a hard redirect:
                   # Fremen took 3 such villages before any deep-desert ring village); lost ones are still redirected
ANNEX_EBASE_R = 200  # Annex score x ANNEX_EBASE_W for another faction's village this close to its owner's active main base
ANNEX_EBASE_W = 0.5  # ... (its home under the base guns: Zayras 110 from Tuek ranked over Had-fir 183 out; = DMZ_BASE_R)
RENEG_HOPS = 2     # a renegade base this many zones or fewer from our main base (one village between) is a home threat ...
RENEG_ADD = 100    # ... its Dismantle score max(vanilla, 0) + this: the first strike target when the gauge fires
OPER_ATB = _attr_index('Village_NotAdjacentToSelfRegion_GainTTrait')    # attribute Village_NotAdjacentToSelfRegion_GainTTrait (Smugglers' Stakkanov, OperativePassive): a village
                   # with no region of ours next to it gets +20% production, enemy sieges there take x2
OPER_ADD = 25      # ... with it: Annex score + this for a candidate with no neighbour region of ours or next to our main base
                   # (flat, ~one more resource field: a top special still outranks it, user)
OPER_LOSS = 15     # ... and - this for one next to an isolated village of ours (that village loses its +20% production)
BUNKER_R = 110     # villages this close to our main base are its bunker (guns reach 80, + a 30 margin; 200 counted
                   # Ur-Al'nun, 181 away, as under the guns): a lost one is the Annex target first
MILITARY, DEFENSE, RESUPPLY, DISCOVERY, PATROL = 1, 2, 4, 5, 6  # AIOrderType: Basic Military Defense Protect Resupply Discovery Patrol ...
ADJ_R = 100        # annex-spacing: no second siege on a structure this close to one we already target
                   # (village nearest-neighbour median 110-155)
T_STRUCT, T_GROUP = 5, 6  # AIOrderTargetType: Entity Unit Army Ornithopter Harvester Structure Group
RAID_R = 400       # raid: our armies within this of a village may pillage it (~65 s walk; the supply budget and the
                   # home race bound it further). 250 left an army stack idle at home next to pillageable villages
RAID_TO = KILL     # raid force: nearest raid-ready armies first, until they have this x (threat + cover + militia)
                   # / terrain there (at least ENTER); the rest stays home or raids elsewhere
HOME_M = 100       # raid home race: hostile armies within (target's distance to our land + this) of our land get
                   # there before the raiders could return (~17 s reaction margin)
RECALL_R = DEFEND_R  # raid abort `defend`: a pillage this close to our besieged structure yields its armies
RELEASE_SUP = 0.55  # release (rules/release.py): an army below this supply share stays on an occupation under way
                    # (0.9 trapped every unit that walked off-land; healthy combat units peel off immediately)
RELEASE_LIFE = 0.65  # ... on an Annex also one below this health (0.9 trapped every unit that took 1 hit)
RAID_GAP = 30      # s between two raid launches of one faction (commit, like HUNT_GAP)
PICK_LIFE = 0.5    # vanilla mission picks (sieges, Defense, Discovery) skip armies below this life unless fighting
DEF_GATE = 1.0     # vanilla Defense (checkStructures pick) goes only at this battle forecast with all our armies that can come (heal.py dgate)
DEF_FC_T = 60      # s: ... over this window
PICK_LOG_T = 30    # s: lowpick log throttle per army
RAID_LIFE = 0.6    # raid army life floor (a pillage is short; vanilla sieges want 0.9 and a full refill)
RAID_ARRIVE = SUP_DRAIN_S * 30  # raid: supply an army must still have on arrival: ~30 s of militia fight drain
                   # (absolute, *unverified*: Alwahad's fight drained 85 in ~50 s; a 25% share was 16-110 by faction)
REACT_R = 480      # raid: idle at-war armies this close can reach the village before a pillage ends (militia fight
                   # ~20 s + 2 days = 60 s, at ~6 u/s); fighting, besieging or elsewhere-bound ones don't count
RAID_FAR = round(1 / ENTER, 3)  # raid start: everything within REACT_R (with the village's side) needs only this x: an
                  # army away from the village commits only with ENTER x our raid; if it comes the abort pass decides
RAID_OWNED_FAR = 0.75  # ... an at-war village: everything within REACT_R x this (user: too safe harassing enemies;
                   # was ENTER: Fremen skipped Smugglers' Ad-Al'lab at 390k vs 408k); at the village still ENTER
DANGER_T = 180     # faction memory: a zone where our harvester was attacked stays dangerous this long (6 game days),
                   # linearly fading (cooldown); longer would strand good fields, shorter re-sends into the same raiders
GATHER_T = 1       # s: gather pass (Engage orders: leaders wait for the pack)
GATHER_ORD_R = 400 # armies of the order this close to the target count; farther ones are stragglers, not waited for
GATHER_GAP = 15    # an army more than this closer to the target than the farthest counted one waits (~2.5 s walk)
GATHER_MIN = 80    # ... unless already this close (in reach of the prey / militia) or fighting
GATHER_MAX = 20    # s: an order holds its leaders at most this long in all (a far laggard can't stall the attack;
                   # 10 released Atreides' fast A_Ship 17 ahead: it reached the renegade base alone, died, and its
                   # death as the only besieger cancelled the 9-army Dismantle)
DSTEP_R = 250      # desert step: our siege / raid armies in the deep desert within this of the target ...
DSTEP_IN = 40      # ... move to this far from the target on their side (the village's zone, still in the fight)
DSTEP_T = 8        # ... at most this often per army (micro re-engages; no move spam)
WORM_T = 1         # s: worm-flee pass (a targeted army has seconds before the worm arrives)
WORM_ESC_D = 60    # worm flee: an army walking whose path ends this much farther from the worm than it is now is left
                   # alone (it outruns it: aggro 30-60, strike <= 40 away, pre-attack 5-10 s; user: don't choke a move
                   # that makes it in time) ...
WORM_SAFE_REACH = 65  # ... as is one whose path ends off the sand / in a worm-free zone within this (was 30, but our
                   # own flee points lie 20-60 away: an army walking to one was re-sent every WFLEE_T s to another as far,
                   # Atreides A_Elite 17 Moves in 80 s with the worm 3-16 away, match 2026-10-05 02:29)
WORM_LET_D = 80    # ... but walking away counts only while the worm is at least this far: closer, it has aggroed (30-60)
                   # and strikes within seconds (Atreides 83:17: 4 armies let run at 3-16 from the worm, 312-326 of
                   # path left, 3 eaten 10 s later): the nearest rock is the only escape
WFLEE_T = 3        # s: a worm-targeted army on sand is re-sent to rock at most this often (vanilla orders move it back)
WORM_HOLD = 20     # s: an army sent off the sand isn't free for hunts / raids / strand (no relaunch onto the same sand)
WORM_NEAR = 150    # an army moved off the sand waits there (out of vanilla's Resupply / mission picks) while a worm is
                   # this close, at most WORM_HOLD s; worm-flee moves the order's other armies on sand this close to it
WORM_STEP = 20     # rock search: ring step ...
WORM_R = 200       # ... up to this radius (none found: this far straight away from the worm)
WORM_DETOUR = 30   # ... rings up to this much beyond the nearest land ring count when the army has a destination and
                   # the worm is >= WORM_LET_D away: the land point with the least escape + onward walk wins (user: the
                   # map's rocky middle on the way beats the nearest rock behind)
WORM_DEST_MIN = 30 # a path end at least this far is the army's destination for that choice
WORM_DEST_T = 60   # s: ... remembered per army this long (map `wdest`): after one flee its path ends at our flee point
WORM_DIRS = 16     # ... directions per ring
WORM_EDGE_M = 10   # a rock point goes this much farther along the escape ray when that is rock too: the ring's
                   # first land point sits on the sand edge (match 2026-12-15 21:03: 31 of 225 flee Moves reached their
                   # point within 3 and fled again from it, isOnSand true; Harkonnen 1880 stood 2 from its point for
                   # 20 s and was eaten). 0: the ring point as found
ZONE_NO_WORM = 1641  # attribute Zone_NoSandworm (trait WormCalling_Neighbors: regions next to a Decoy Thumper; vanilla
                     # canBeWormTarget: no worm target there)
WESC_W_WORM = 1    # shadow escape score: + per unit of the point's distance from the worm ...
WESC_WORM_CAP = 60 # ... counted up to this (a strike lands <= 40 from the marked unit, its bite < 15 around it)
WESC_W_PROG = 1    # ... + per unit the point is nearer the army's destination than the army (the flee weighs it 1 too)
WESC_W_WALK = 1    # ... - per unit of walk to the point (time still on the sand)
WESC_SEP = 25      # ... a point nearer than this to one chosen this pass for any army of the faction collides
                   # (bite < 15 + path-grid snap and arrival spread)
WESC_COLLIDE = 40  # ... - per collision: two extra rings of walk beat two armies on one landing point
WESC_DIFF = 20     # `wesc` diff: best and current choice farther apart than one ring step (WORM_STEP)
WESC_GAIN = 20     # ... one ring step (WORM_STEP) of walk: a smaller edge is no better than the next ring point's jitter.
                   # Match 2026-12-15 (259 `wesc`, validation/worm-test.json): best - own score < 10 on 105 rows (nothing
                   # to gain, equal points), 10-19 on 35, >= 20 on 119 (114 of the 163 `diff` rows). The two eaten loops
                   # (Harkonnen 1934 / 2061, nearest rock with the worm 5-30 away) gained 31-79; one collision (WESC_COLLIDE
                   # 40) minus a ring of extra walk (20) still clears it
WESC_LATE_D = 30   # worm escape in time: with the worm inside WORM_LET_D a point farther than this walk (5.5 units / game s
                   # measured over 100 flee legs = 5.5 s, the pre-attack's low end is 5 s) is scored late ...
WESC_W_LATE = 2    # ... - per unit of walk beyond it, on top of WESC_W_WALK. Match 2026-12-16: first flee walk >= 60
                   # 5 eaten of 35 episodes, under 60 8 of 372; the nearest ring's point is the one that makes it
WORM_CUT_B = RETREAT  # worm flee: a siege in Action whose live order balance (getOrderPowerBalance, all its armies left vs
                   # the defenders) falls below this once worm-threatened armies left it is cancelled with its remnant
                   # (vanilla's own retreat ratio, no new tuning). Choamcouncil 011037: 9 of Atreides' 12 left the Tuo-Al'mah
                   # Annex in one pass, b 4.1 -> 0.03, the 3 left died / fled worn 110 s later; retreat's village `bkbal`
                   # only raises and the warzone reads no militia, so nothing else pulled them
HFLEE_T = 20       # s: an attacked team harvester is released to vanilla's re-route at most this often (it packs up)
RALLY_T = 2        # s: rally pass (rules/rally.py): gather strength when a structure faces more than we can beat
RP_SNAP = 120      # rpoint: vanilla's recruit point belongs to our structure this close (its Airfield sits in the village)
RALLY_MIN_H = 80000  # ... and that power is at least this (a lone raider is vanilla Defense's business)
HOME_MIN_H = RALLY_MIN_H  # aimod_home: hostile power free to strike our land below this counts 0 (a raider band the
                   # village militia hold; the rally ignores it too): 20k FremenRaids vs no army home aborted pillages at 10%
SWEEP_T = 60        # s: map sweep (rules/sweep.py): dead armies / ended orders / ended fights leave our maps
STRIKE_T = 2        # s: en-route strike tick (rules/strike.py): our siege armies on the march ...
STRIKE_R = 90       # ... react to an at-war army this close, like a turret (MissileBattery range 80 + a little; user)
STRIKE_JOIN_R = 2 * STRIKE_R  # a strike counts and sends only order armies this close to the target (user: per army;
                   # Sad-po: 5 armies 220 back were sent at a target that ran 2 s later and turned back)
STRIKE_RATIO = 1.0  # ... and fight it when the order's armies within LOCAL are at least this x (its side + cover):
                    # even or better starts the fight (user), the vanilla fight retreat still judges it after 5 s
STRIKE_END_K = 0.75  # ... a running strike ends `weak` only below this x the start test (hysteresis)
STRIKE_MAX = 30     # s: ... a strike ends after this, then the march goes on
STRIKE_LEASH = 120  # ... or once the army is this far from where it started (a running enemy isn't chased; user)
STRIKE_TO = 1.5     # ... joined nearest first until this x the target's side (not every order army in reach: the rest marches on)
AA_R = 120          # Fremen F_Special_2 is an anti-air turret (trait: can only attack flying units, attack plane 2,
                    # range 80): installed only with an at-war flying army within this (80 + 40), and undeployed
                    # when none is (rules/deploy.py; 3 installed at Arkwaz held an Annex at balance 0 for 15 min)
STAND_R = 200      # turret steering (rules/build.py): at-war power within this of our village (turret range 80 +
                   # an idle stack at the next village, Gun-dah 115 from Annarekh) ...
STAND_MIN_H = RALLY_MIN_H  # ... at least this ...
STAND_T = 30       # s: ... standing there this long (a passing army is no standoff) ...
SPICE_FIRST_W = 100  # spice-first: a spice village's Refinery scores vanilla + this until it has one (rules/build.py)
REFINERY_PRIO = 4  # data building.Refinery props.aiPrio: spice-first's affordability test counts reservations above it
STAND_BONUS = 100  # ... lifts MissileBattery there to vanilla score + this (vanilla building scores ~10-40)
TURRET_EXPOSED = 2  # turret-steer: our village whose zone borders this many zones held by at-war factions is a front
                    # village: it gets a MissileBattery (+STAND_BONUS) without waiting for a standing stack (user:
                    # Atreides, weakest, was overrun by Fremen through such villages with no battery built)
TURRET_REMOTE = 3   # ... also a village this many zones or more from our main base (Zone.getDistanceToPlayerBase; 1 =
                    # bordering it): too far for a relief to arrive in time if something happens (user)
PATROL_AT = 100    # patrol-gate: an army this close to the patrolled village is already there (no new Patrol for it)
REMOTE_D = 350      # turret-steer / airfield-steer: a village this far (straight) from our main base is remote too, whatever
                    # its zone hops (Harkonnen's Odlab, 386 from Carthag, got no battery; Harur 309 is not remote)
AF_SPACING = 300    # airfield-steer: no Airfield within this of another of ours (range 80: neighbouring villages
                    # 100-200 apart don't both get one; user)
AF_BONUS = 100      # ... a remote village's Airfield scores vanilla + this (as STAND_BONUS for batteries)
TRANSIENT = ('IsInCombat', 'IsOccupied', 'StabilityTooLow')  # checkAddUpgrade results that pass: the battery /
                    # Airfield boost holds through them, so vanilla's reserved request is theirs, not a quirk building's
                    # picked while the new village was in combat (Atreides' Bir-ur: Data Center; Harkonnen's Aegnun, map
                    # centre: Data Center first; user, match 2026-10-23 19:32 / 20:1x). Not ConstructionInProgress:
                    # checkBuildings does nothing on it (no build request; verified 2026-10-24), a boosted pick would
                    # waste the faction's pick for the whole construction: turret-steer reserves the slot instead
AFW_T = 10          # s: ... and every other building there is dropped this long after its Airfield pair was boosted
WONDER_COST = {  # wonder-steer: cdb building (props.isWonder) -> base cost (sum of qty; the village's real cost / this
    'ExperimentalAlloyFurnace': 1500, 'ExperimentalAlloyFurnace_Fremen': 1500, 'MilitaryFactory': 1500,  # = discount)
    'MilitaryFactory_Fremen': 1500, 'ShaiHuludTemple': 1500, 'NuclearSilo': 3000, 'ResearchStation': 1500,
    'ResearchStation_Fremen': 1500, 'SpacingGuildBranch': 1500, 'RecyclingPlant': 1500}
WONDER_BOOST = {'SpacingGuildBranch': 'SpaceCruiserWreck', 'RecyclingPlant': 'SpaceCruiserWreck'}  # building ->
                   # zone kind prefix that boosts its production (cdb trait R_SpaceWreck: TBuilding_Built_TRes2Prod_Flat)
WONDER_BASE_R = 600  # wonder-steer: nearness to our main base 1 at it -> 0 at this distance ...
WONDER_DISC_W = 3.0  # ... a building discount d (1 - real / base cost) multiplies the score by 1 + this x d (large) ...
WONDER_BOOST_W = 1.3  # ... a production boost there by this (small)
WONDER_ADD = 10     # ... score = vanilla + this x m (additive: vanilla wonder scores are ~0 or below; ~ a building's
                    # own score at a good village, not above economy buildings)
WONDER_MIN_M = 0.75  # ... m below this (far from our base and towards the middle): not there (veto `far`)
TURRET_BASE_GATE = 1  # ... also a village bordering our main base's zone with this many zones of any other faction
                      # next to it (at war or not: treaties end): the way into our base (user)
TURRET_DEMOLISH = ('MonitoringStation', 'Marketplace', 'DataCenter', 'PlascreteFactory', 'ResearchHub')  # ... a full front village frees a slot (keep MaintenanceCenter:
                    # -20% building upkeep at 0 upkeep; ResearchHub last so turrets stop gutting midgame Knowledge); only when affordable now; none present: stays as is
TRES_T = 300        # s: after such a demolition, other buildings on that village are dropped from the scoring
                    # until its battery stands (vanilla would refill the slot and the next scoring demolish again)
ATTR_PEACE_FORCE = 30  # attribute row Allow_PeaceForce (Atreides): may impose ImproveRelations for Influence
ATTR_TREATY_OTHER_NOUPKEEP = 1109  # attribute row Treaty_OtherFaction_NoUpkeep (no holder in the data): its partner pays no treaty upkeep
ATTR_TREATY_BOTH_NOUPKEEP = 1110   # attribute row Treaty_BothFaction_NoUpkeep (JessicaPassive): neither side of its holder's treaties pays upkeep
CAP_DAY = 30      # s per game day (GENERAL "Time"; Const.DAY_DURATION)
CAP_DAYS_NEUTRAL = 1.5  # days: an Annex of a neutral village (GENERAL "Siege actions"); measured Fremen Annex of Tuoiel 72 s with defenders pausing it
CAP_DAYS_OWNED = 6      # days: an Annex / Liberate of an owned village (Govlead 065454: Liberate of Qadram apay g4390 -> end g4569 = 179 s)
CAP_DAYS_PILLAGE_N = 0.5  # days: a Pillage of a neutral village
CAP_DAYS_PILLAGE_O = 2    # days: a Pillage of an owned village
CAP_ATR_LIB = 1.1       # Atreides villages take 10% longer to liberate (Atreides.md; Aldalus g3082 -> g3278 = 196 s)
# an occupation's full length, before its progress rate is known (_cap_rem), from the action kind and the village's owner: not a flat guess
ATTR_TREATY_UPKEEP_M = 1164   # attribute row Treaty_UpkeepCost_MRatio: a product (1 with none); the Landsraad Representative charter makes it 0 (doGetResourceProductionDetail: upkeep = base x (1162 + 1163) x this)
ATTR_TREATY_COST_M = 1167     # attribute row Treaty_Cost_MRatio: the send-cost factor (getTreatyCosts: factor *= this); the same charter makes it 0
CAP_STALE = 300    # s: a progress record older than this is restarted
CONTEST_SPD = 6    # units/s: army speed for a contest's arrival time (aw spd 6-8.4)
CONTEST_SLACK = 10 # s: a contest still starts when it arrives this late (the capture may stall in the fight)
CONTEST_R = 600    # contest candidates: an at-war capture this close to our land (DEFEND_R + a short run; user: Atreides
                   # annexed Tab-riyah / Aegkus / Ars-sud 496-548 from Fremen's villages unopposed)
CONTEST_RIDE_R = 800  # ... up to this far while a thumper is free (the contest rides, rules/ride.py); our armies
                   # within HUNT_R + RIDE_LEG of it may join
GUARD_R = LOCAL     # capture guard (rules/hunt.py): an at-war army this close to a capture of ours in Action ...
GUARD_FC = 1.0      # ... whose battle forecast (with the capture's armies, GUARD_FC_T) is below this is huntable
GUARD_FC_T = 60     # s: ... however far from our land (user: Atreides' Taliel liberation thinned to 1 army)
GUARD_CW = 0.5      # its score + this x CONTEST_W: below our own villages' contests, above every chase
CONTEST_LEASH = CONTEST_RIDE_R + 50  # abort `leash` of a running contest (LEASH for chases); contests never `drift`
RING_IN = 10       # contest ring step: an army farther than village radius + this walks in (code: contenders stand within
                   # radius + Siege_Occupation_Distance 20; edge or centre distance *unverified*: 10 keeps a margin)
RING_K = 0.5       # ... to the point radius x this from the village centre, on its own side
RING_MOVE_T = 5    # s: a ring move is re-sent to one army at most this often (a walk needs time to progress)
ASWAP_WAIT = 120   # s: Annex value: nothing affordable in the top 3 this long -> the best affordable candidate anywhere
RES_INFLUENCE = 10  # resource sheet index of Influence (ent.Faction.getResource)
RES_AUTHORITY = 6   # resource sheet index of Authority
ANNEX_RISE = 20     # Annex reserve: price rise per village we gain before the next capture starts (per owned outpost
                    # 10 x n^1.2: +18 at 8 villages, +21 at 16)
ASTALL_CHECK = 5    # annex/stall.py `astall`: scan period, s
ASTALL_T = 45       # s: an Annex that cannot pay (another faction's village above our Authority) or whose occupation never
                    # started an action stays this long before the order is cancelled (killplan 005819: 297 s at pr 0)
PANNEX_INF = 100   # peaceful annex (siege.py launch gate): Atreides use PeacefullyAnnex (50 Influence) only with at least
                   # this much Influence, so force peace / diplomacy keep a reserve
PANNEX_COST = 50   # the ability's own Influence price (data); the floor of a Peaceful Annex on a village no army reaches
PANNEX_MIN_VILLAGES = 4  # ... and only once we own this many villages: the opening's idle armies annex for free
                   # while Influence is scarce (user: early peaceful annexes wasted it)
OPS_CHECK = 2      # s: operations pass (rules/opsbrain.py) per AI faction holding an op
OPS_W = 100        # opsbuy: a wanted op scores this minus OPS_W_STEP x its loadout rank (vanilla data weights 0-10)
OPS_W_STEP = 15
SD_WANT_T = 120   # s: a Supply Drop stays the first want this long after an Annex no army reaches was dropped with its Authority banked (rules/annex/dropwant.py, ops_scores)
SURV_T = 30        # s: opsbrain slot arbiter: assassination response / Cell Search release retry period per faction
BKD_T = 60         # s: opsbrain slot arbiter: campaign Supply Drop slot request retry period per faction
OPS_EXTRACT_B = 0.45  # Extraction Network: our armies at the siege below this x their side there ...
OPS_EXTRACT_LAND = 300  # ... and the target at least this far from our land (a long walk home)
OPS_EXTRACT_HP = 0.5  # ... and those armies down to this share of their health (power-weighted): the last-moment escape
OPS_EXTRACT_MIN = 80000  # ... and the armies that would use its circle (still fighting, within 3 x EXTRACT_R of the village)
                         # worth this much (user: cast for one 29k S_Trooper walking home, out of the circle's reach)
OPS_EXTRACT_N = 3  # ... and at least this many armies (both triggers; user 2026-10-25: ~500 Intel, never for 1-2 units)
OPS_LATE = 0.75    # Cease Fire: only while the enemy capture of our village is below this progress
OPS_CF_MIN = 0.3   # ... and at least this (delay: the attacker commits first); never on a Pillage (user)
OPS_CF_HOPE = 0.9  # ... and the battle forecast there (defend, opsbrain.OPS_FC_T) is below this
OPS_CFB_LIFE = 0.75  # Cease Fire on our own main base (casting 2b): only once its life ratio is below this (the base is being razed; same forecast bar as above)
OPS_CFB_FALL = 180  # s: Cease Fire on our own main base also when its observed life loss rate empties it within this (two Cease Fire durations: the army forecast may say 'we win' while the base falls; killplan 20261217-221611: 100 hp/s on 40000)
OPS_CFB_WIN = 10   # s: the window the base's life loss rate is sampled over (casting 2b, map cfbr)
OPS_BIGFIGHT = 120000  # fight ops: both sides' power together at least this (~3 armies; 250k skipped every Harkonnen-Fremen fight of match 23:36: 2-3 armies a side, 169-181k)
OPS_B_LO = 0.7     # combat ops in fights with balance (ours / theirs) in [OPS_B_LO, OPS_B_HI]: they swing it
OPS_B_HI = 2.0
OPS_DRUG_HI = 1.4  # Combat Drugs alone (no Sleeper held) only up to this balance
OPS_SCAV_B = 0.8  # Scavenger Team on a big fight from this balance (their dead pay; ours would too, but we lose less)
OPS_BOLD_K = 1.5   # fight retreat balance x this in a zone where our Sleeper Agent / Combat Drugs runs (0.65 -> ~0.43)
OPS_THUMP_PW = 150000  # deny thumper: their visible group in its zone at least this ...
OPS_THUMP_DEPTH = 200  # ... still this far from its path end (a long desert walk: it can't just step out) ...
OPS_THUMP_NEAR = 150   # ... which lies this close to a structure of ours ...
OPS_THUMP_HOPE = 1.0   # ... and the battle forecast there (defend, opsbrain.OPS_FC_T) below this
OPS_WZB_T = 10      # s: our fight retreat's balance for a warzone counts for the fight ops this long
OPS_FIGHT_H = 60000  # fight ops: their visible side at least this (B is ours / theirs; a mop-up is no fight)
OPS_SCAV_H = 120000  # Scavenger Team on a fight: their side at least this (their dead pay)
OPS_DRUG_SITE = 1.2  # Harkonnen Combat Drugs on a sietch / renegade garrison fight only while winning by this
OPS_SAB_SHARE = 0.3  # Defense Sabotage: enemy turret cover at the target at least this share of their side
VAP_MIN_L = 60000    # Toxic Vapors (rules/opsbrain/vapors.py): expected life removed from visible enemy armies, in power (~1 army worth), at least this
VAP_LIFE = 0.9       # ... an army that stays the full 90 s loses this life share (OPZ_VAPOR_RATE 0.01 / s x OPS_DUR 90)
VAP_MOVE_K = 0.3     # ... a moving army stays this share of it (it walks out; a besieging / defending one stands)
VAP_FRIEND_K = 3     # ... and at least this x the same sum over our / allied / neutral armies in the zone (it hurts them too)
VAP_ARR_MIN_T = 90   # s: a Military order's target zone: its nearest army still this far away (the vapors are over on arrival) ...
VAP_ARR_MAX_T = 150  # ... and no farther than this (the cast stays near the fight)
VAP_PH_MAX = 4       # ... order phase Regroup (REGROUP) .. Engage (this)
SD_OP = 'MSupplyDrop'  # Supply Drop operation (rules/sdrop.py): ability SupplyDrop, zone effect TSupplyDrop: allied
                   # non-mech units in the zone +80 supply / day and no supply loss, 3 days
SD_DUR = 90        # s: its duration (3 days x 30 s)
SD_LOW = 0.1       # Supply Drop: cast only for an army at most this share of its max supply (user: at ~5%)
SD_CHECK = 3       # s: sdrop pass period
DWF_T = 20         # s: retreat lock: an army whose Defense vanilla cancelled in Waiting isn't picked for a Defense
RLOCK_FLEE_T = 15  # s: retreat lock: an army vanilla's micro set to Flee this recently isn't picked for a Defense
SD_NEED_SHARE = 0.34  # locked drop: the short armies at the target hold at least this share of the order's power there
SD_CAST_R = 150    # a locked task's drop is cast once an order army is this close to the target (Engage: the armies
                   # are entering the target zone; the militia fight follows)
SD_CAST_FIGHT = SUP_DRAIN_S * 20  # a locked drop is cast when an order army losing supply holds <= the walk home
                   # + this: ~20 s of fight drain left (earlier wastes the 3 days; a plain occupation never drains)
SD_EMERG = SUP_DRAIN_S * 20  # emergency drop: an army off our land with less supply than ~20 s of drain ...
SD_EMERG_LAND = 150  # ... at least this far from our land (and short for the walk home), staying in its zone
SD_FRESH = SD_CHECK * 2 + 1  # s: raid supply budget counts on a free (unlocked) drop seen this recently
VSUP_PATH = 1.5    # vanilla prices the real path: its cost exceeded SUP_U x the straight leg by 1.07-1.3 in 3 of 7 Waiting InsufficientSupply cancels (20261216-190930; was 1.3, 7f52b93); 3 more passed the 1.3 filter at 1.31-1.33 (match 125641 20261217: Fremen Pillage Zay-dak est 121 vs cap 124 twice, Liberate Aegnih est 260 vs cap 262), so the real factor is above 1.33; a lower bound only, the cost is not constant (wind, deep desert)
VSUP_WALK_T = 20    # s a target's priced path (map `vwk`: the faction's path from our nearest land to the target, zone runs) is reused: the A* runs once per target, not per army (rules/world.py `_vsup_walk`)
VSUP_DAY = 30.0     # s per game day: the engine's Const.DAY_DURATION that AIOrders.estimateSupplyCost divides the daily supply change by
RALLY_NONE_R = 150  # engine constant AI_Army_MaxDistNoRally (1084): an army farther than this from the target of a siege walk
                   # gathers at a rally point ON OUR LAND first, and vanilla's supply check prices the walk from there
                   # (REVERSING "Siege order supply check"): the leg off our land is the target's distance to our land
SD_VAN_K = 0.7     # vanilla siege supply check (AIOrders.hx:1943): InsufficientSupply when the path cost > 0.7 x the
                   # lowest army supply (30% kept for the target fight and the way home: a drop at the target covers
                   # both, so with one the trip may use all but SUP_RESERVE; never more: at 0 supply an army loses up to
                   # 100% max health per day, data Army_Supply_NoSupplies_MaxHealthDamageRatio)
SD_REFILL = 80 * 2  # supply a drop refills during a 2-day pillage (TSupplyDrop_Armies +80 / day): the raid budget
                   # counts it toward the walk home
RAID_WALK_U = 0.7  # raid supply budget (aimod_raidsup): supply per map unit walked off our land, the raid's own measure (SUP_U x 2;
                   # vanilla's mirror `aimod_vsupc` keeps SUP_U). Killplan 030945: 8 raids of 3 factions (Smugglers, Harkonnen) spent
                   # 0.76-1.02 per unit from the order's rally point to Action (116-472 units, the first clearing fight in it)
RAID_STALL = SUP_DRAIN_S * 20  # supply an army must keep above the way home before a stalled Liberate is called off (raid.py `starve`)
SD_ZONES = 1      # extra zones of siege-target reach while we hold a free (unlocked) drop: vanilla lists targets within
                   # ~1 zone of our land; the drop is what makes a far Annex / Liberation / pillage affordable (a leader's
                   # land, Smugglers' far Annexes). Locked or used: back to normal reach (`sdfree` stops)
DRY_DEATH_D = 180  # map units an army can walk at 0 supply before it has lost its whole health: up to 100% max health per
                   # day dry (Army_Supply_NoSupplies_MaxHealthDamageRatio) x 30 s per day x ~6 units / s (drain 50 / 30 s
                   # over SUP_WALK 0.28 per unit)
DOOM_SHARE = 0.5   # fight retreat: when doomed armies (the walk home's dry stretch >= DRY_DEATH_D x their health ratio:
DOOM_HOLD = 1.0    # ... fleeing kills them) hold this share of our power in the fight, its balance is at least DOOM_HOLD:
                   # they fight it out instead of dying on the way back (user: no turning back into death)
SD_WIN = 1.0       # emergency drop for a fighting army: the battle forecast at it (over SD_FC_T) >= this (a lost fight
                   # retreats anyway: a drop there is wasted)
SD_FC_T = LOCAL // CONTEST_SPD  # s: ... the forecast window (the walk of LOCAL: the fight is now)
PANNEX_HOPS = 2   # ... and only on a village this many zones or more from our main base (Zone.getDistanceToPlayerBase:
                   # 1 = bordering it): one touching the base is an army's free walk (user: don't waste it there)
# Underworld HQs (rules/uhq.py; Smugglers). Vanilla installs whenever <= 1 HQ has an empty extension list (no cap: all
# Authority went into HQs) and scores regular extensions only by cdb aiWeights (Whisperers Lair on no-Intel villages).
UHQ_MIN = 3        # HQ cap = max(UHQ_MIN, UHQ_PER_VILLAGE x our villages); built ones are never removed
UHQ_PER_VILLAGE = 3
UHQ_AUTH = 5       # an install's Authority = this x (HQs + 1) at face (data: InstallUWHeadquarter 5 + RCostPerExistingHQ 5 per existing; Criminal Barons / Foot in the Door cut it, killplan 091121 paid ~0.68 of it)
UHQ_HEG_DAY = 1.0  # Hegemony per day one HQ yields (GENERAL; killplan 091121 `vheg` p rose 120 per HQ per game hour = 1 a day)
UHQ_DAYS_UNKNOWN = 120  # days of a match when no faction has a finish forecast yet (`vhfin0`): the horizon counts from this less the days played
UHQ_MB_R = 500     # placement: a host village within this of its owner's main base scores up to ...
UHQ_MB_W = 1.0     # ... x (1 + this) at the base (falls linearly to x 1 at UHQ_MB_R): hardly ever recaptured there
UHQ_PLACE_W = 1.0  # placement: + this x the best production-extension gain at the village (vanilla score ~20-60)
UHQ_EXT_BASE = 10  # extension score = this (vanilla AI_BuildingScore_BaseValue) + gain (Solari-equivalent / day), only
                   # when the host produces at least one listed resource's minimum; else no score: the slot waits
UHQ_HU = 40        # Harvesters' Union (id TraffickingStation, +2% spice for us and allies): first everywhere
# An install is weighed against the Annex it delays (rules/uhq.py "Weigh"): it passes when days left x UHQ_HEG_DAY / its Authority
# reaches the village's Hegemony / the Annex's Authority. The old age gates (UHQ_RES_T / UHQ_LV_T), the soft / near gates and the Solari pay lift are gone.
RES_SOLARI, RES_PLASCRETE, RES_FUEL, RES_WATER, RES_KNOWLEDGE, RES_INTEL = 1, 2, 4, 5, 9, 54  # resource sheet rows
# extension id -> flat score, or [(resource row, share of the host's production, Solari-equivalent weight, minimum host
# production / day for the extension to qualify: any one listed resource at its minimum)]; an id not
# listed scores nothing on a regular HQ (host-gain ones: Worker's Guild, Water Network / Seller, Activist Quarters;
# Contraband Caches, Scavenger Caches, Hidden Explosives, Covert Recruiters, Local Gang, Back-Alley Doctor,
# Propaganda Cell, Dead Drops, Corrupted Administrators: unused in expert play). Major HQs stay vanilla.
UHQ_EXT = {
    'TraffickingStation': UHQ_HU,
    'BootlegMarket': [(RES_SOLARI, 0.3, 1, 8), (RES_PLASCRETE, 0.3, 1, 8)],  # plascrete paid as Solari (user: >= 8)
    'WaterSmugglers': [(RES_WATER, 0.3, 3, 9)],  # user: >= 9 water
    'WhisperersLair': [(RES_INTEL, 0.3, 6, 2), (RES_INFLUENCE, 0.3, 6, 2)],  # influence paid as Intel
    'Spywares': [(RES_KNOWLEDGE, 0.3, 5, 1)],  # user: knowledge 1
    'EnergyDiversions': [(RES_FUEL, 0.3, 8, 2)],
}
FP_RETRY = 60      # s: force-peace (rules/peace.py) tries at most this often per faction
FP_SKIP = ('Fremen',)  # never forced: they break treaties at no Landsraad cost, the Influence is wasted
# coalition break (rules/peace.py `aimod_fpeace`, `peace` gate; AI-POLICY "Own base under a coalition")
BREAK_RESERVE = 'brsv'  # map: faction -> f64 Influence a besieged main base needs for the pact (or ForcePeace) on its cheapest attacker
                        # (written each START pass while the base is besieged, removed otherwise); council.inf_reserve reads the
                        # max of CN_RESERVE, WAR_RESERVE and this, so the council ballot, the Annex floor and trades keep it
PEEL_ETA = 80           # days (= bkill.ETA_Q): a member accepts the besieged leader's pact only while the leader's real finish
                        # (map `bkd`) is farther than this; a leader that is a threat by its days is never peeled from the coalition,
                        # nor one at LATE_HEG x LATE_KEEP hegemony or more (rules/peace.py `peel`)
RALLY_R = 600      # our defenders within this of the danger structure count and are gathered
RALLY_MIN = 150    # the rally point is at least this far from the danger structure; structures this close aren't
                   # healed / fled to while the rally runs (aimod_unsafe overwhelming)
DMZ_T = 5          # s: DMZ pass (rules/dmz.py): border-village counts per faction pair, truce check
DMZ_WAR = 2        # at war: E holding this many villages in regions next to ours -> those are capture targets
DMZ_PEACE = 3      # at peace / truce: E holding this many (or one less while capturing another) -> declare war
DMZ_B = 1.0        # ... only when our army power >= this x E's
DMZ_B_FREMEN = 0.8 # ... Fremen (no Standing: breaking a truce costs them least)
DMZ_COOL = 120     # s: at most one declaration attempt per faction pair
DMZ_LOG = 60       # s: `dmz` act=on log period per pair
DMZ_W = 1.5        # vanilla Annex / Liberate score x this for a DMZ village
DMZ_ANNEX_OUT = 0.7   # ... but its Annex score x this when it isn't inside our side (aimod_dmzin): the DMZ leans to Liberate
DMZ_BETWEEN_K = 1.2   # aimod_dmzin: v between our main base B and our village W when d(B,v) + d(v,W) <= this x d(B,W)
DMZ_HOME_R = 400  # a DMZ village farther than this from our main base whose Annex costs more Authority than we hold
                  # is a plain Pillage target (user: "never burnt" makes sense near our base)
DMZ_PREF = 0.5     # press: a DMZ village's distance x this (ranks first)
DMZ_BASE_R = 200   # a village of E this close to E's active main base is E's home, never a DMZ village (base guns
                   # COVER_R 130 + its defenders' reach; Tsimron 118 from Arrakeen; Fon-Al'lulah 233 was taken)
ENCL_N = 2         # enclave (rules/dmz.py aimod_encl): another faction's village whose region borders this many of ours is
                   # a DMZ village at war (any border count), pressable against a stronger owner, and breaks a truce
CROSS_R = RALLY_MIN  # a heal / strand / rally walk passing this close to our structure under at-war siege (or the
                     # rally's danger structure) goes through the enemy (Harkonnen walked past Fremen at Tsimlat)
RALLY_SAFE = 150   # ... and has no at-war power within this
RALLY_PT_MAX = RALLY_R  # ... and is at most this far from the danger structure (defenders come from within RALLY_R)
RALLY_MB = 150     # the main base counts this much closer (its guns fight with us)
RALLY_AT = 60      # a defender this close to the rally point has arrived (no move, not held)
RALLY_OFF = 40     # the gather point lies this far outside the rally structure's radius, on the danger side
RALLY_AT_HYST = 40  # ... once sent there (within RALLY_HYST_T s) it stays arrived this much farther out
RALLY_HYST_T = 120
RALLY_MOVE_T = 5   # s: a defender is re-sent at most this often
RALLY_HOLD = 5     # s: a rallying army stays out of vanilla's picks this long after the last pass saw it walking
RALLY_HYST = 1.15  # a running rally ends only at ENTER x this (no on / off flicker at the threshold)
RALLY_OFF_T = 10   # s: a running rally whose D misses a pass (active test flicker) holds this long while still short there
RALLY_RESUME = 30  # s: a rally back on this soon after its last qualifying pass keeps its RALLY_GIVEUP clock
RALLY_GIVEUP = 60  # s: a rally on the same danger structure still short after this concedes it ...
CONCEDE_DROP = 0.3  # a conceded structure reopens once the threat there is below this x the side it was conceded to
CONCEDE_HOLD = 45    # s: ... and never sooner than this after the concession (no reopen on one empty reading)
RALLY_COOL = 90    # s: ... for this long (not a danger structure; vanilla Defense of it gets no armies, aimod_defend skips it)
RALLY_HERE = LOCAL # defenders this close to the danger structure are already there: if they (+ turrets, x terrain) are
                   # at least DEF_HOPE_IN x its threat, commit at once instead of walking them away to gather. Armies
                   # within RALLY_AT of the running rally point never count: that is the gathered force, not D's
                   # (Fremen's point Tabr, 236 from Grim-po, made the rally commit at once; 5 of 6 went in at 0.17)
SPOS_CHECK = 2     # s: siege-position pass (rules/spos.py)
SPOS_R = 250       # Action: our siege armies this close to the target are kept off enemy guns (chasers pulled back)
SPOS_IN = 80       # Engage: only armies already this close (walkers aren't pulled forward)
SPOS_OFF = 25      # the safe point: this far from the target's centre, away from the nearest enemy structure (inside
                   # the occupation range: occupiers seen up to ~30 from the village)
SPOS_T = 4         # s: an army is re-sent at most this often (micro re-engages in between)
SPOS_FIGHT_R = 60  # an army this close to an at-war army stays in its fight (no step away)
CAPL_R = 60        # capture leash (rules/spos.py): an Action occupier this far from the target with only fleeing
                   # at-war armies near it (moving, farther from the target) walks back to SPOS_OFF from it
CAPS_MIN = 100     # capture side fight (rules/heal.py): a losing fight this far (..LOCAL) from a capture of ours in Action
                   # whose armies at the target outweigh ours in it doesn't retreat (its cancel would end the capture)
BSPLIT_CHECK = 5   # s: bunker split pass (rules/bunker.py)
BSPLIT_K = 1.5     # ... armies sent to silence the bunker partner: until this x its militia (>= 1 army, <= half the order)
BSPLIT_R = 200     # ... only order armies within this of B (at the fight, not stragglers walking in)
DR_HOLD_T = 20     # s: an army the base-kill direct raze sent this recently (bkill `bcdk`) gets no vanilla Resupply ...
DR_WAVE_T = 600     # s: ... only one that left with a wave this recently (bkill `bcdpa`)
DR_HOLD_SUP = 0.15  # ... unless below this supply share (= bkill.BC_DR_SUP) or LIFE_CRIT life
ROT_LIFE = 0.40    # ... the exit bar: life below this (the measured gun kill takes 10-13 s from full)
ROT_R = 100        # ... only an army this close to B leaves; back `in` once it is this close again
ROT_HOME_R = 40    # ... the exit walks to our nearest safe structure (strand._nearest_home); no Move once this close to it
ROT_SAFE_D = 100   # ... `safe`: alive this far from B (it survived the walk out)
ROT_BACK = 0.70    # ... the re-entry bar: life at or above this releases the hold
ROT_CAP = 150      # s: ... or this long out (the walk to a village and the healing there; the hold stays until then)
ROT_TRACK_T = 240  # s: a released army is followed this long for `in` / `dead` rows
ROT_T = 1          # s: the rotation scan (rows, release, Move re-send) runs this often per faction
ROT_RESEND_T = 2   # s: an army still walking home gets its Move again this often (micro waits OUR_HOLD_T 4 s after one)
LIFE_CRIT = 0.25   # an army in a fight with others of ours leaves alone to heal only below this life (heal.py `stay`)
RS_GAP = 15        # s: vanilla's checkUnits Resupply for an army in a fight at most once per this (no 2 s re-issue loop)
BSPLIT_PRIO = 4    # ... split order priority: above the capture's (Annex 3), so addOrder moves the armies itself
BSPLIT_KEEP_MIN = 4   # = orders.KEEP_MIN: before Action a split needs an order this big ...
BSPLIT_KEEP_SHARE = 4 # = orders.KEEP_SHARE: ... and takes at most 1 / this of it (take-keep; more cancels the capture)
SCOUT_NEED = {1: (2, 0), 2: (3, 2), 3: (2, 2)}  # scout wait (rules/annex.py): structures owned (main base included) ->
                   # Annex candidates needed (Fremen / Vernius, others) before an early village is taken ...
SCOUT_WAIT = 120   # s: ... at most this long, then take it
ALONE_HOLD = 60    # s: raid skips a village the Annex value dropped as a plain lone candidate this recently
FOOT_HOLD = 30     # s: raid skips a neutral village a base-kill member's foothold / step scan held as a candidate this recently (bkstate FOOT_CAND)
DIST_COST_ATB = _attr_index('Outpost_DistanceCost_MRatio')  # Outpost_DistanceCost_MRatio: Annex cost grows with distance (> 0); Smugglers don't have it
FAR_ZONES = 1      # extra zones of siege-target reach for a faction without that cost (vanilla AI: 1 zone total)
RAID_ZONES = 1     # ... and this many more for raid's own pillage scan (any faction): raids judge their trip by the
                   # supply budget, so vanilla's 1-zone list left too few candidates (all Devastated between waves)
KEEP_R = 60        # keep-capture (rules/spos.py): an army this close to a village we besiege / occupy isn't pulled off
                   # by vanilla micro's 'defend our vulnerable structure' Reposition (occupiers stand at 4-30)
STUCK_R = 30       # unstick (rules/spos.py): an Action siege army this close to the target's centre ...
STUCK_MOVE = 3     # ... that moved less than this ...
STUCK_T = 12       # s: ... for this long while the target is neither besieged nor occupied is stuck in the village
                   # footprint (Fremen F_Sneak 4 from Tabwan's centre, Idle/Attack every 0.5 s for 2.5 min, no siege)
DISC_RELAUNCH = 30  # s: a world event vanilla launched a Discovery on isn't launched again this soon (a trip cancelled
                    # in Waiting, e.g. supply, was re-picked every 1.5-7 s for a minute)
RAID_GAUGE = 85    # a raid doesn't start while our Annexation gauge is this full: vanilla's Annex fires within seconds
                   # and takes the raid's armies (Fremen raid on Damrekh cancelled 8 s after start)
RAID_GAUGE_T = 20  # ... unless it stayed that full this many s: the Annex isn't coming (unaffordable, no army, ...)
RAID_ANNEX_FRESH = 15  # s: ... but an Annex that ended NotEnoughArmies / ArmyNotStrongEnough / NoAvailableArmy this recently
                   # holds raids (its armies are coming free) ...
RAID_ANNEX_MAX = 150   # s: ... for at most this long per failure streak (until an Annex succeeds): then raids go again
RAID_ANNEX_SOON = 45   # s: a neutral village counts as an affordable Annex (raid skip why annex, `aa`) when the Authority stock plus this many s of
                   # net production pays its cost (Fremen's Kul was 47 short of 139, g2180-2190, while its Sand-fir Pillage took 10 armies)
HRUN_T = 20        # s: an outgunned harvester under fire is sent to a safe field (or home) at most this often
INTEL_T = 1        # s: fog of war (rules/intel.py): sighting pass per AI faction
SEEN_T = 90        # s: a hostile army unseen this long is no longer counted by the local queries (aimod_fpow keeps it)
SEEN_HOME_T = 300  # s: ... but one last seen within SEEN_HOME_R of our land this long (user: a capturing stack at our
SEEN_HOME_R = 150  # conceded village went into stealth; we never saw it leave)
GHOST_SPD = 3      # units/s: an unseen army is assumed this much closer per second since its sighting (half of
                   # CONTEST_SPD: worst case it walks our way, most don't) ...
GHOST_R_MAX = 90   # ... capped at this: a remembered stack is expected near where it was seen
BUSY_SEEN_T = 30   # s: an army last seen fighting / capturing counts as busy (BUSY_W where the query discounts) this long
BUSY_W = 0.25      # aimod_threat family: an at-war army occupying a structure more than BUSY_R from the query point
MISSION_W = 0.5    # siege sizing (owner armies, siege._owner_armies): a seen owner army in a Military order on another
                   # structure counts this share (user: the threat read too large while the stack was out liberating)
BUSY_R = 60        # counts this share (busy capturing elsewhere: no scare for defending another place)
OUT_W = 0.5        # ... a query point on our land: an idle at-war army standing off our land counts this share (it
                   # must walk in first; movers heading in count fully)
OUT_R = 100        # ... only beyond this from the query point (an idle army at the border is a threat as is)
RIDE_MAX = 60      # s: hunt / raid judgement is held at most this long while an army is in transit / hidden
# worm rides (rules/ride.py; user: Fremen ride offensively and reach farther)
RIDE_RES = 15      # resource sheet index of Thumper (vanilla addOrder's hasAccessToRes(15) / getResource(15))
RIDE_MIN = 200     # a trip at least this long rides (cdb AI_WormRiding_MinDist, read by no vanilla code); shorter walks
RIDE_FAR = 350     # ... a trip this long (reach), a contest or a Defense may take the last free thumper; shorter ones ride
RIDE_SPARE = 2     # ... only while this many are free (stock 3 at start, none back before 5k hegemony: 3 short early
                   # Annex rides spent the whole stock by 6 min)
RIDE_LEG = 400     # the ride's part of a trip (WormRiding_MaxTravelDist without the range bonus): no supply spent on it
RIDE_SPD = 25      # TransportWorm speed (x2 with TruePeople): contest arrival time of a ride
RIDE_OVER = 15     # s: walk to the thumper point + pickup + arrival of a ride (contest arrival time)
RIDE_STALL_T = 40  # s: a Worm step vanilla keeps re-requesting without success becomes a Walk step (vanilla: forever;
                   # one worm per faction at a time, a ride lasts ~20 s)
RIDE_GAP = 5       # s: refusals further apart than this restart the stall clock (the order wasn't waiting meanwhile)
RIDE_CHECK = 3     # s: ride tick (map `wfree` refresh, `tstk` stock log)
RIDE_FRESH = RIDE_CHECK * 2 + 1  # s: `wfree` counts this long
RIDE_ZONES = 1     # extra zones of military target reach while a ride is available (like SD_ZONES)
RIDE_LOG_T = 60    # s: `tstk` thumper stock row per faction
RIDE_REACH_T = 20  # s: a worm-ride reach verdict for one target (common._ride_reach, map `wrch`) is reused this long
RIDE_SLOT_T = 60   # s: after the plan gate refused a ride's thumper slots (ride.py `_ride_slots`) the supply filters credit no ride to that target (map `wslot`)
RIDE_EMBARK_R = 30  # WormRiding_Embark_Radius (valueCache[184]): the thumper slots lie within this of the thumper point
RIDE_SLOT_SPACE = 1.5  # slot spacing in radii of the first order army (fillWormAttackSteps closure f@41182)
RIDE_SLOT_COST = 100  # maxCost of the engine's thumper-slot search (PathGrid.findPositions)
OCC_W = 0.5        # aimod_react: an at-war army within REACT_R busy occupying / contesting a structure counts this much
                   # (it can break off: Fremen left Ars-ha and hunted Atreides at their harvester)
DANGER_KEY = 600 * 600  # harvester field choice: squared-distance penalty at full danger (a field up to ~600 farther wins)
ALLY_WIN = 150    # hunt: a third party allied / at peace with the prey counts only if it is within our nearest army's
                   # distance + this (~25 s of fight at ~6 u/s): farther ones arrive after the kill. A third party at
                   # war with the prey doesn't count (it fights the prey too). Log: Harkonnen hunt on 3 Fremen next
                   # to an Atreides stack at war with both
ENGAGE_R = STAGE_R + 30  # siege-engage: order armies this close to the target are at it (staged or in the fight); farther
                   # ones are still walking and would arrive one by one (Harkonnen raid on Har-Al'sud)
PART_X = 2.0      # siege-engage: an early Engage with only part of the order's armies at the target needs this x the
                  # normal ratio (else it waits for the rest: Fremen's 2 of 3 on Haykus at 2.4x est., vanilla 1.5, lost one)
STRAG_R = ENGAGE_R + 180  # siege-engage: a missing member farther than this from the target (30 s forecast window x ~6 u/s
                  # beyond ENGAGE_R) doesn't reach the fight; when all missing members are, PART_X is not asked (killplan
                  # 061533, Fremen on Kul-Al'nin: 3 of 4 armies waited 200 s at the ring for a Sneak, regroup 271 s)
OCC_REFILL = 0.5   # = data Army_Supply_Resupply_OccupationRatio: share of max supply a finished pillage refills
NEUTRAL_REQ = 1.25 # siege launch: required ratio on a neutral target (vanilla 1.0). Below ENTER: militia is known and
                   # never reinforced, and siege-join adds the idle armies nearby on top
EARLY_VILLAGES = 2  # opening: while we own fewer villages than this, a neutral target needs only EARLY_REQ (vanilla)
OWNED_REQ = 1.3    # siege launch: required ratio on an owned (at-war) village (vanilla's own often 1.05-1.2: those lost)
OWNED_D0 = 200     # ... raised x (1 + (distance from our land - OWNED_D0) / OWNED_DK) beyond that distance
OWNED_DK = 600     # (415 away: x1.36 = 1.77; 600+ away: the cap)
OWNED_REQ_MAX = 1.8  # ... never above this (user: double their side must still attack, however far)
OWNED_REQ_TOP = 2.0  # ... and vanilla's own random draw (Insane 1.0-3.5) never above this on an owned target (user: double their army attacks)
EARLY_REQ = 1.0    # ... at launch and at the target: the 2 armies of a normal start vs a 2-defense village fall between
                   # 1.0 and NEUTRAL_REQ, and the AI waited instead of taking its first villages
JOIN_R = HUNT_R    # siege launch: idle armies this close to the target may join (vanilla sends the minimum) ...
JOIN_TO = KILL    # ... nearest first, until we have this x their power there (KILL: a fight over in seconds)
NEUTRAL_JOIN_TO = 1.8  # neutral village top-up multiple (down from 3.0 -> 3-5 units instead of 7-11; keeps SQ_MIN 1.5)
SIETCH_ARMIES = 8  # sietch / renegade-base strike: at least as many armies as the garrison it always spawns ...
RENEGADE_ARMIES = 10  # ... (8 sietch defenders, 10 renegade-base defenders)
SITE_REQ = HUNT_TO  # sietch strike (quadratic pickUnits ratio, 2.5). The garrison (< 8 sietch / < 10 renegade units)
                   # doesn't respawn, but the sietch's random harass tick (3 units, unrelated to the fight) can fire during a
                   # strike, on top of what the estimate counts (Harkonnen Ey-Al'wan 31:28: order balance 2.6 -> 0.52 in one
                   # tick, no army near, 9 armies at 1.53x, cancelled -4; Smugglers there 9:06, 11 at 1.58x, 3.05 -> 0.14,
                   # cancelled -4); ENTER 1.5 lost every logged strike
RENEG_PICK_REQ = 2.0  # renegade-base strike (quadratic pickUnits ratio; vanilla b=1.14 wiped, 2.5..3.5 wins)
RENEG_LIN_REQ = 1.5  # renegade-base linear aimod_pw / H ratio in sweak & siege-engage (1.5^2 = 2.25 quadratic)
SIETCH_LIN_REQ = 1.8  # sietch linear aimod_pw / H ratio in sweak & siege-engage (1.8^2 = 3.24 quadratic vs missiles + harass)
RETRY = 30         # s: a vanilla siege target launched again this soon after its last launch ended at once
                   # (e.g. InsufficientSupply at +0 s) is dropped from the target scores until then
RETRY_MAX = 240    # s: ... doubled per relaunch that came right after the block ran out (failing at once again), up
                   # to this; reset to RETRY once a launch lasted
UNREACH_T = 300    # s: a target whose last order died in Waiting (vanilla's path supply check: InsufficientSupply, or a
                   # refused Shuttle step) is out of reach this long from that launch: vanilla picks armies at >= 90%
                   # supply, so the path itself costs > 0.7 x max supply (Fremen's ring village Alifgah across deep
                   # desert, 3 launches 0:35-0:58 each cancelled at +0.06 s, 50 s of cycling instead of expanding);
                   # not while we hold a free Supply Drop (sdrop-trip lifts that check)
LOST_T = 900       # s: a siege target whose last order of ours reached Engage and lost >= 1 / LOST_SHARE_DEN of
LOST_SHARE_DEN = 2 # ... its armies is out of our target scores this long (lost-siege memory: no second assault the same way)
SQ_MIN = 1.5       # square law vs militia (rules/sqlaw.py): (our dps sum x hp sum) / theirs at least this (743 fights:
                   # >= 1.5 won 97%, below 55-61%)
DRAIN_HP = 0.45    # siege drain (rules/drain.py): a siege in Action whose armies' mean life fell below this ...
DRAIN_DROP = 0.25  # ... and at least this much since Action began ...
DRAIN_PR = 0.15    # ... with the capture there below this progress (a capture under way: the fight was won; 0.6 cancelled two won pillages at 40%): cancelled, target into lost-siege memory
NBUMP_K = 1.25     # a neutral village whose militia beat us (no lost-siege block, user): the next siege / raid there
NBUMP_T = 900      # brings this much more (launch ratio and square law) for this long
LOST_WIN = 600     # s: ... judged only within this of that launch (a capture that succeeded and was lost later stays a target)
FAIL_N = 3         # stuck: this many vanilla launches on one target ending without an order (ArmyNotStrongEnough,
FAIL_WIN = 120     # NotEnoughArmies, ...) within this many s drop it from the target scores for FAIL_BLOCK s, doubled
FAIL_BLOCK = 120   # up to FAIL_MAX while it keeps coming back (a thinking loop: the armies idle at a patrol meanwhile)
FAIL_MAX = 480
STUCK_IDLE = 0.5   # stuck counts only when vanilla's idle list held >= this x our free armies (else they were busy)
PURSUIT_T = 15    # s without progress that end a chase (hunt abort `chase`) or a mission-less fight (fight retreat
                   # `pursuit`): a fleeing army at our speed keeps its distance forever (~90 units per 15 s)
CATCH_T = 30      # s: closing in counts as chase progress only at a rate that reaches the prey within this (a raider
                   # running at ~4 u/s from 6 u/s hunters 205 away "closed" 30 per 15 s and was followed 57 s / 230 units)
CATCH_R = 40      # ... "reached" = this close (weapon range)
PROGRESS = 0.1     # progress = the enemy there lost this share of its power since the last progress ...
CLOSE = 30         # ... or (hunt) our nearest army got this much closer to the prey (~5 s of walking)
CHASE_LIFE = 0.35  # hunt: a prey running on its own land is followed only while a member is below this life (a kill is near)
HUNT_AREA_T = 60   # s: no chase / neutral hunt starts within LOCAL of where a hunt aborted on supply / weak / turret / desert
TRIVIAL = 0.1      # fight retreat `trivial`: off our zone, no mission, the enemy there worth < this x our power -> 0
WZB_T = 5          # s: diagnostic `wzb` row (fight balance raw / adjusted) per warzone at most this often
SIEGE_INC_T = 60   # s: fight retreat `sinc`: the horizon of a running siege's forecast (who can reach the village in a minute; the capture's remaining time when shorter, heal/siegekeep.py)
SIEGE_KEEP_BAR = 0.75  # ... the siege's own armies / their side (armies, turrets, militia, forecast.py) below this: the whole
                   # siege leaves at once (balance 0, the latch). The launch bar is SIEGE_FC_ENTER 1.2 over the whole window; the
                   # engine's balance goes with n^3.8 (0.75 -> ~0.33), so a siege above it stays and fights; a bar for STAYING, never for
                   # launching: an owned village launches at SIEGE_FC_ENTER (rules/siege.py gate 1d) and a neutral one at the same bar
                   # (join.py steps 2a / 4, annex/powerdrop.py; 164535: neutral launches at 0.75-0.9 lost armies)
SINC_T = 3         # s: `sinc` judges an order at most this often (a held verdict rides the RETREAT_LATCH_T latch)
SINC_NEUT_R = CONTACT  # neutral `sinc` gate: require raw < 1 or a visible hostile army within this (blocks ghost / 200-380u aborts)
SINC_WIN_RAW = 2.0 # owned `sinc`: when locally crushing enemy units (raw >= this, > vanilla's 1.0 no-enemy sentinel),
SINC_WIN_BAR = 0.50  # ... relax keep bar to this so winning sieges finish unless genuinely overwhelmed
PURSUIT_STALE = 3  # s: a warzone record not refreshed for this long belongs to an earlier fight (the balance is read
                   # every tick while the fight runs)
GIVEUP_T = 90      # s: an army a chase gave up on (`chase` abort) isn't chased again for this long (it outruns us;
                   # a new chase would end the same way 45 s later)
DISCOVERY = 5      # AIOrderType index of Discovery (Basic Military Defense Protect Resupply Discovery Patrol)
DISC_HORIZON = 40  # s: a running Discovery trip counts hostile movers that can reach the event within this (2 x the
                   # launch HORIZON): the lone army leaves while it still has a lead (Harkonnen H_Soldier at a relic saw
                   # 8 Smugglers armies walk 290 units at it for ~40 s and only left in contact, 1v8)
DISC_RETRY = 60    # s: a world event whose Discovery trip we gave up isn't sent to again this soon (no launch/abort loop)
DISC_SUPPLY_FLOOR = 0.5  # vanilla's Discovery termination (checkOrderTerminations, literal in f41156): any army under this share of its max supply cancels the order
RAID_KEEP = 3      # raid never hits the top this many Annex choices (vanilla's scores), affordable or not: the next
                   # annexes; the rest of the map is fair game (vanilla's 2-5 + Devastated own pillages left Smugglers idle)
AKEEP_T = 240      # s: a top-RAID_KEEP Annex choice stays protected this long after the last `annex-keep` scan listed
                   # it (every START s per faction, rules/raid.py), from raid and from vanilla's Pillage gauge (Smugglers' gauge pillaged its top Annex choices Arslulah x3,
                   # Ya-lab; raid hit Haywaz just after it left the top 3: Devastated + our Annex cost doubled)
BEHIND_E = 0.25    # raid: a village is behind another faction's main base M (seen from our nearest main base B) when
                   # M is nearer B than it and d(B,M) + d(M,v) <= d(B,v) x (1 + this): never raided
RAID_GROW_N = 3    # raid: while we own fewer villages, no neutral village within our Annex reach + RAID_GROW_ZONES (user:
RAID_GROW_ZONES = 1  # expansion room first; Harkonnen pillaged its 4 neighbours twice and sat at 1 village)
FEAR_ATB = _attr_index('Outpost_PreviouslyOwned_AnnexCost_MRatio')  # attribute only the Harkonnen development Instill Fear carries (data): its owner may
                   # pillage its own neutral Annex pick (rules/raidfear.py, C2): no Pillaged +100%, -10% Annex Authority per stack
FEAR_TRAIT = 'InstillFear'  # the village trait each pillage stacks (stackingLimit 9, no duration)
FEAR_STACKS = 9    # its stacking limit (data)
FEAR_MIN_D = 24    # days: a pillage locks the village 22 days (Devastated 20 + the 2-day pillage; no Annex meanwhile), so it only
                   # helps while the missing Authority at our production takes longer than this; shorter: wait and annex
PILL_ATB = _attr_index('AnnexationCost_PillagePenalty_MRatio')  # attribute only Smugglers' Illicit Methods carries (data AegisoftheUnderworld): its owner pays no Pillaged +100%
PILL_LOOT = 1000   # Solari a neutral Pillage looted (killplan 20261218-100309 `econ` sol across the end of Smugglers' Pillages: +987 Ara-Al'sud g818, +968 Qadwaz g2809, +1494 Ara-Al'sud g3015; GENERAL lists 500 at the neutral's start, the rest is its production)
PILL_DAYS = 90    # days the Pillaged +100% Annex cost lasts (data trait `Pillaged`, 2700 s / DAY): an Annex paid after it costs the base again, so only Authority reachable within this window is taxed
PILL_CAND_FRESH = 120  # s: a village listed by the faction's last Annex scoring pass within this is an Annex candidate for the Pillage cost (rules/annexstamp.py; scoring runs every few seconds)
RAID_RETRY = 150   # s: a village our raid left (aborted, or cancelled at once by vanilla) isn't raided again this soon
                   # (was 60: Atreides' Tab-Al'tar raid aborted `weak` 62:03 as Harkonnen's 423k came, relaunched 63:30 at
                   # 240k vs 230k and lost it, match 2026-10-04 23:14; a relief stays longer than a minute)
FRONT_R = 600      # director: enemy villages this close to our land are the front (policy §5b)
PRESS = KILL       # ... soft = the spare armies in reach have this x (armies in reach + cover + militia) / terrain
PRESS_R = HUNT_R   # ... spare armies this close to a village can take part (same reach as siege-join)
PRESS_KEEP = ABORT  # a press is dropped when our power there (any task) x terrain < this x their side
BK_PRESS = 1.2     # base-kill plan: the leader's villages are soft at this (not PRESS: the coalition shares the load;
                   # ENTER 1.5 still left 4-6 of 9 not soft, best 22-96%, match 2026-10-24 14:40; siege-join still sizes the launch;
                   # the forecast's leader side is split / net of partners; match 2026-10-24 14:20: best 13-84% vs 300%)
BK_PRESS_R = 2 * PRESS_R  # ... with our spare armies within this (a short walk; 3-4 of 9 leader villages had none in PRESS_R)
# base-kill denial fallback: while the campaign's bound base is in attrition (Pm under the muster entry bar: the base is out of
# reach) the leader's villages are the denial and take spare armies from this far (killplan 090152: 5-9 of 10 Fremen villages had
# none within BK_PRESS_R for 1600 s; `_launch_ready`'s supply budget still bounds the walk)
BK_ATT_PRESS_R = 4 * PRESS_R
# joint press (rules/joint.py): a plan member's own power at a leader village counts the other members' power posted for it
# (maps jpv / jpt: each member's reach-in-range power per village, refreshed every strat pass) x JOINT_W, in the pick, the
# keep, raid's launch and the siege forecast gate; each member still sends only its own armies. An ally already pressing
# the village makes it JOINT_PREF x nearer in the pick, so members converge on one village. Posts older than JOINT_TTL
# are ignored. Armies of an ally already within LOCAL of the leader's village are also taken off its side by the
# forecast (PARTNER_W 0.7), so JOINT_W stays under that: the overlap is a small overcount, never a double.
JOINT_W = 0.5
JOINT_PREF = 0.5
JOINT_TTL = 3 * START
# joint press, arrival (rules/joint.py `aimod_jsync`): a member whose press on a leader village is due there earlier than
# a partner's launched press waits, so the members meet at the village instead of arriving one by one against the
# leader's stack (killplan 120610: Birnin was launched solo by Fremen g1220 / g2020, Harkonnen g3320, Smugglers g3590, each
# dropped or aborted `weak` when the stack came). Due times differ by at most this before it launches: the launch pass
# period, the finest a launch can be timed.
JOINT_SLACK = START
PRESS_MAX = 240    # s: a press that never became an order by then is dropped (`slow`; a live order is exempt); enemy Annex ~ walk + militia + 6 days
PRESS_RETRY = 120  # s: a dropped press target isn't pressed again this soon
ANNEX_SPECIAL = 30  # Annex score + this for a village in a special region (region aiWeight >= 20, vanilla adds that
                    # weight once; specials yield more hegemony), before the cost ratio
ANNEX_SIETCH = 10  # Annex score + this for a village whose zone has a sietch (Zone.getSietch), before the cost ratio
ANNEX_SPICE1 = 4    # Annex score x this for a spice village while we own none (vanilla +100 too), after the cost
                    # ratio and every other term (x2 could lose to a +50 special x centre x compactness): the first capture is a spice field
                    # Not for SPICE_ANY factions (harvest anywhere)
ANNEX_SPICE2 = 3.0  # ... 2nd spice village multiplier (nsp == 1), post-cmin/c (beats Corrino 1-hop + CORRINO_ADJ_W=1.35)
ANNEX_SPICE2_ADD = 30  # ... flat pre-cmin/c bonus for 2nd spice village (nsp == 1; vanilla only adds +100 for Spice #1,
                       # leaving 2-hop Corrino spice fields at v0=10-30 under 3x distance penalty; also rescues sc <= 0)
ANNEX_SPICE3 = 1.7  # ... 3rd spice village multiplier (nsp == 2), post-cmin/c (beats 2-hop generic villages)
ANNEX_SPICE_WAIT_K = 2.5  # afswap / ASWAP_WAIT hold: wait for a Spice #1/#2 best (nsp < 2) over a non-spice pick while c1 <= this x c2
AF_NONE = no_building_factions('Airfield')  # never get one (vanilla: Fremen, worm rides instead; modded factions by data)
SPICE_ANY = ('Fremen', 'Vernius')  # their first-spice bonus (vanilla +100) is removed
ANNEX_SPICE_VAN = 40  # ... and vanilla's SpiceArea field value (+40) is removed for them too (they don't need spice fields)
ANNEX_ZONES = 1    # Annex target reach: vanilla's 1 zone from our territory + this (every faction; Smugglers get FAR_ZONES
                   # too): vanilla offered 1-2 candidates per pick, so scores had nothing to choose from
VAN_HOPS_CAP = 3   # vanilla's -10 per zone from our main base (AI_StructureScore_PerZone_Distance_Weight) counts at most
                   # this many zones: a central / special village a zone or two farther out can still win on value
CENTER_W = 0.08    # Annex score x (1 + CENTER_W x closeness to the map centre (mean village position; 1 there, 0 at the
                   # farthest village)): the middle gives wider map access (strategy GENERAL "Expansion")
CENTER_BASE_R = 350  # ... no centre bonus within this of another faction's main base (access, not parking at a capital)
ANNEX_SP_EARLY_N = 4  # special table: "early" specials count their early bonus while we own fewer villages than this
CLAIM_HOPS = 2      # free Annex (cost 0: Water Subsidies on Polar Sink) only within this many zones of our territory
                    # (Zone.getDistanceToPlayerTerritory: 1 = bordering, 2 = one zone between): no march to the middle
CLAIM_R = 600       # ... with the battle forecast over the walk of this (claim.CLAIM_FC_T) at least ENTER; each
                    # AI judges only itself: a weak or far one stays out, two strong neighbours meet there
CLAIM_ADD = 20      # ... bonus (score + this) for an AI that passes: the free village is worth taking now
ANNEX_SP_SMUG_CAP = 40  # Smugglers' special bonus at most this (no distance cost: never dragged across the map)
# special region -> (bonus for every faction, {faction: bonus}); region ids from data `region` (variants listed).
# Strategy GENERAL "Specials" table (T). Unlisted specials (aiWeight >= 20) keep ANNEX_SPECIAL; Desolation is unownable
_SP_FREMEN = {'Fremen': 50}
ANNEX_SPECIALS = {
    'Pit': (50, {'Corrino': 70, 'Fremen': 40}), 'Pit_Polar': (50, {'Corrino': 70, 'Fremen': 40}),
    'Pit_Volcanic': (50, {'Corrino': 70, 'Fremen': 40}),
    'SandFall': (50, {'Fremen': 40}), 'WormNest': (50, {'Fremen': 40}),  # Fremen 40: their deep desert first (user)
    'Pole': (20, {'Atreides': 50, 'Harkonnen': 50}),
    'ImperialBasin': (20, {'Smugglers': 50}),
    'MoonDewVale': (20, {'Fremen': 40, 'Smugglers': 50}), 'MoonDewVale_Volcanic': (20, {'Fremen': 40, 'Smugglers': 50}),
    'Volcano': (20, {'Fremen': 40, 'Corrino': 50, 'Vernius': 50}),
    'SpaceCruiserWreck': (20, _SP_FREMEN), 'SpaceCruiserWreck_Red': (20, _SP_FREMEN),
    'SpaceCruiserWreck_Polar': (20, _SP_FREMEN), 'SpaceCruiserWreck_Volcanic': (20, _SP_FREMEN),
    'CrescentRidge': (20, _SP_FREMEN), 'CrescentRidge_Red': (20, _SP_FREMEN), 'CrescentRidge_Idaho': (20, _SP_FREMEN),
    'CrescentRidge_Polar': (20, _SP_FREMEN),
    'ShieldWall': (10, {}), 'ShieldWall_Volcano': (10, {}), 'RichPit': (10, {}), 'RichPit_Volcanic': (10, {}),
    'RichPit_Red': (10, {}), 'AcidLake': (10, {}), 'AcidLake_Red': (10, {}), 'AcidLake_Volcanic': (10, {}),
}
ANNEX_SPECIALS_EARLY = {'MountIdaho': (40, 15), 'ObservatoryM': (40, 15)}  # (early, later)
ANNEX_GEOTHERMAL = 85  # flat Annex bonus for GeothermalEnergy zone trait (GeothermalEnergyArea -> FuelCellFactory +10 FC)
ANNEX_GEOTHERMAL_FACS = ('Corrino', 'Vernius')  # factions that always value GeothermalEnergy (plus any doctrine `dfuel` faction)
NEAR_W = 0.25       # Annex score x (1 + NEAR_W x (NEAR_REF - d) / NEAR_REF), clamped to 1 +- NEAR_W, d = distance to our
NEAR_REF = 400      # nearest structure on our land: compact land, short walks to defend (factions with distance
                    # annex costs only: Smugglers (Outpost_DistanceCost_MRatio 0) cap far villages by design)
DD_ATB = _attr_index('DeepDesert_Surounded_GainControl')       # attribute DeepDesert_Surounded_GainControl (Fremen_HegemonyBonus1): Zone.updateOwner gives a deep
                   # desert to the single owner of all its neighbours with a village or a main base
DD_W = 1.25        # Annex score x (1 + DD_W x sum over adjacent unowned deep deserts of chance / (1 + still missing
DD_W_PRE = 1.25    # after this one)), DD_W with the attribute, DD_W_PRE for Fremen before it (plan ahead: at 0.5
                   # the opening took a special and a spice village before the ring villages next door)
DD_ADD = 50        # + this x the best ring chance (contest-adjusted, x DD_LINK, x weight, x cmin / cost) for a ring
DD_ADD_UC = 100    # ... for an uncontested ring (no other faction's village / main base / at-war stack at its missing villages)
DD_MISS_K = 0.25   # uncontested ring: chance / (1 + this x (missing - 1)) instead of / missing (5 missing: 0.5, was 0.2)
                   # village: a flat bonus like ANNEX_SPECIAL (the multiplier alone shrinks to ~x1 on big rings)
DD_FAR = 0.5       # a deep desert more zone hops from our main base than the nearest ringable one: its ring chance x this
DD_LINK = 0.5      # ring bonus x this when the candidate touches none of our zones except deep desert: reaching it
                   # means crossing desert (supply), so the ring grows outward from land we hold
DD_CAP = 2         # ... sum capped (completing one = x2, one away = x1.5)
DD_ENEMY = 0.5     # chance x this per missing neighbour owned by another faction or within DD_BASE_R of another
DD_BASE_R = 350    # faction's main base (contested: progress there stalls); an enemy main-base zone among them = 0
DD_HOLD_MISS = 2   # the Annex hold needs a ring this close: at most this many villages missing besides the candidate
DD_TRIES = 3       # an uncontested ring village launched this often (two Annex attempts failed: resistance) stops
                   # holding the other Annex targets (Fremen: off-ring villages are pillaged while the ring is open)
ANNEX_FLOOR = 0.1   # a positive score never drops below this (vanilla pickWeight draws by score)
ASCORE_T = 30       # s: `ascore` log throttle per faction
PRESS_W = 10       # Annex score x this for the pressed village (vanilla picks at random among the top scores)
GAUGE_FIRE = 100   # = data AI_Gauge_GoalValue: a military gauge fires at this value (failures x0.85 sink it)
RECOVER_IN = 0.5   # director RECOVER: more than this share of our army power is worn (life < RAID_LIFE or short of
                   # supply for the way home): nothing new (no press, no raid launch), heal and gather (policy §5b #2)
RECOVER_OUT = 0.35  # ... and it ends only below this share (hysteresis: healing armies cross the line one by one)
RECOVER_POST = 6   # posture index of RECOVER in rules/strat.py POSTURES (read by raid through map `spost`)
STRAT_LOG = 60     # s: a `strat` row per faction at least this often, and on every posture / target change
CANCEL = 2      # ent.ActionEndReason: Success Fail Cancel Override
REGROUP = 3        # AIOrder.phase: Paused Waiting Preparation Regroup Engage Action Retreat
ACTION = 5
BEST_COUNT = 'AI_StructureScore_BestStructuresCount'  # constant id (const_index): vanilla picks its siege
                   # target at random among this many best scores (Insane 2 ... Easy 5)


FC_REACT_T = REACT_R // CONTEST_SPD  # s: the sizing window of `_fc_theirs` (the walk of REACT_R: who can come)


BK_SPLIT = 0.6     # base-kill plan: the leader's armies that aren't already at a place count this share there (user:
                   # the leader can be in one place only; its stack parked, every coalition member held home against all
                   # of it and none attacked: match 2026-10-24 12:2x)
BK_SPLIT_R = CONTEST_SPD * 90  # ... only beyond this from the village (= siege.OWNER_REACH_R: what an army walks in half a 180 s Annex).
                   # Inside it the leader's army is not tied up by the other members: it walks in within the window (match 153731: Atreides'
                   # idle Patrol stack, 11 armies 404 from Gur-nun, counted x0.6 at launch, stood at the ring 25 s after: H 515k -> 806k)


BK_OPS = ('MDefenseSabotage', 'MAdministrativeBurden')  # base-kill ops (main base only, need 4; user: the base attack
# uses ops its members prepare, never stacked): Defense Breaches (the base takes 1.5 x damage, -3 armor, 3 days),
# Administrative Burden (the target trains units / builds base buildings at 40% speed, 3 days)
BK_AB_WIPE = 0.4  # Administrative Burden (user: only useful once the enemy army was dropped, it adds rebuild time):
BK_AB_PEAK_T = 300  # ... cast when the leader's army (fpow, as we last saw it) <= BK_AB_WIPE x its peak within BK_AB_PEAK_T
BK_AB_MIN = 300000  # ... a peak at least this (a small army's losses are no wipe)
BK_URG_ETA = 10    # days: the base-kill leader this close to winning makes the plan urgent (rules/bkill.py BC_URG_ETA)
BK_RAID_LEADER = 0.5   # urgent plan: a raid candidate of the leader's counts this x nearer ...
BK_RAID_NEUTRAL = 3.0  # ... a neutral one this x farther (bleed the leader, not the map)
# Hegemony weight of a leader village (rules/vheg.py `aimod_vheg`, killplan 182854: Atreides' passive `p` 400 -> 3760 from Crafts
# Workshops g1586-2120, no member order on its villages): HEG_SPEC_W per special region (its +1000 ControlledRegions level, the
# unit) + HEG_CRAFT_W per working Crafts Workshop (8 / day, special regions only: ~60 days x 8 = ~0.5 of a special; guess).
# The press pick counts a leader village's distance / (1 + HEG_PREF x weight), the village-reach steer scores a stepping
# stone x (1 + HEG_STEER x weight of the village it steps toward) (guesses: HEG_PREF, HEG_STEER)
HEG_SPEC_W, HEG_CRAFT_W = 1.0, 0.5
HEG_PREF, HEG_STEER = 1.0, 0.5
BK_LIVE_T = 30  # s: base-kill ops are cast only while a member ran the campaign this recently (rules/bkill.py `bcseen`)
# spare armies of a live campaign (killplan 20261217-182854: Atreides won by Hegemony g3337; the three members held every army
# the arrival gate admits in muster / go for 1600 s with no strike committed, `bkpress` ar 60-105 ay 0, and placed no order on
# a leader village): while no strike is committed the campaign claims only this member's share of BC_SPARE_K x the go bar
# (Da x BC_KILL, split by reachable power like the kit wait release BC_REL_K); the armies beyond it are left unclaimed and
# strat takes them for a leader village (SPARE_FRESH s after the campaign last left one spare). Over BC_REL_K 1.2: the go may
# commit within a minute, so the held mass keeps a wider margin than in a kit wait (a guess)
BC_SPARE_K = 1.5
SPARE_FRESH = 20    # s: a spare stamp counts this long (campaign pass BC_T 5 + CLAIM_TTL 8: the old claim lapses before the press launches)
BC_BREACH_R = 130   # Defense Breaches / base-kill ops: cast once a wave army of the member's current go is this close to the leader's base (matches village SAB_R 130: main base range 80 + ~8 s walk-in)
BC_M_R = 450        # a member's armies this close to the base count in the near M (the muster ring BC_MUSTER_R; match 074636: of
                    # Fremen's M 1.55M only 0.59M stood within 250)
# a campaign member at peace with its target (bkcamp `_emit_npstage`): its armies are released to the rest of the AI while the peace
# has more than this left (s: a neutral Annex 1.5 days = 45 s plus the walk back to staging; a guess), recalled to the staging below it
BC_NP_BACK = 90
# the base campaign of a `press` response (victory.py: the whole kill does not fit a hegemony leader's finish; the strike is damage, not
# the win's stop): an army it has not sent to the ring this long after the stack's due (GO_DUE) with no strike committed is released to the
# leader's villages, the cut that does move Hegemony (killplan 20261218-140258: three members held every army in a go that never struck for
# 400 g, `nogo` low 4-15, dep -14..-230 s, Atreides won by Hegemony at g7559). A guess: half the ring's decide time (BC_KS_DECIDE_T 60)
BC_PRESS_LATE = 30
# ... and its muster share under that response: the base campaign claims only the go bar itself (x1.0, not BC_SPARE_K x1.5) of its members'
# reachable power, fading out as (pooled reachable power / go bar)^3 below the bar (the muster's M cannot exceed the pool, so no go can come of
# the hold; continuous at the bar, no step to flip on): the rest of the pool is the leader's villages' first. killplan 20261218-144005: Pm 1.25M against 1.5 x the go bar 1.26M left
# no spare army in 500 g of muster (no `spare` row until g5475), the Fremen Lardah Annex dropped `weak` at reach 26k against 480k ten
# seconds before, and no siege order hit an Atreides village in the match (Atreides won by Hegemony g7502). A guess: the go bar is what
# a go needs; the 0.5 slack was the refill margin of a base attack that now only does damage
BC_PRESS_SPARE_K = 1.0
BC_DR_AT = 300       # direct raze: an army this close to the base gets ArmySiege on it (the action walks it in; a Move
                     # to the base stopped short of 100 and nobody sieged, match 43), else it walks there
BC_FF_GO_T = 180     # foothold capture: once the siege is out (they hold BC_FF_K x H there), it stays out this many s


# ---- task claims (rules/tasks.py, AI-POLICY Task claims)
CLAIM_TTL = 8     # s: a claim not refreshed this long has lapsed (refresher every TASK_T 2 s, rally every RALLY_T)
TASK_T = 2        # s between refresher passes per faction
P_MAINBASE, P_CONTEST, P_CAPTURE, P_DEFENSE, P_SIEGE, P_CHASE, P_HEAL, P_IDLE = 100, 80, 70, 60, 50, 40, 30, 10
P_RALLY = 65      # a rally gather walk (rules/rally.py claims it explicitly: no order); its own value, so `_rallying`
                  # tells it from a Defense (was the `rallied` lock map)
SIEGE_P, DEFENSE_P, MAINBASE_P, DISC_P = P_HEAL, P_RALLY, P_MAINBASE, P_IDLE  # what vanilla's picks ask; a Defense
                  # asks P_RALLY: a rallying army is still a defender (Atreides' Tuo-tar Defense found 0 candidates while
                  # all were held for Tuonah; next to the rally's D the defense extras drop it); a siege
                  # launch asks P_HEAL: any order's armies above Resupply stay (taking one before Action cancels that
                  # order: Fremen's 8-army Liberate of Tuonah died when a prio-3 Annex took one; was the `keepord` lock)
P_RAZE = 90       # the base-kill direct raze (rules/bkill.py): above contests, below our own main base (match 55: a
                  # contest hunt on Rebels at Harkonnen's Gurlat took its 11 campaign armies off the walk to Arrakeen)
FREE_P = P_CHASE  # what aimod_free asks: an army held above a chase isn't free
SX_MIN = 3      # siege memory (rules/tasks.py): an Action this big at least ...
SX_MEM = 150      # s: ... that lost half its armies / retreated marks its target lost for its faction this long (was 600; 10 min locked out home ring)
SX_HOME_MEM = 60  # s: shorter lost-siege backoff for 1-hop Main Base ring villages (Base #1 or #2)
HOME_RECLAIM_W = 2.0  # Annex / Liberate score x this for an enemy-held 1-hop village bordering any owned Main Base
SX_FC = 1.0         # ... and the order's survivors read a battle forecast below this at the target (over SX_FC_T)
SX_FC_T = 60


# ---- external goal transport, read-only (rules/goals.py, docs/TESTBED.md)
GOAL_POLL_T = 5     # game s between polls, once over all factions
GOAL_MAX_BYTES = 4096  # a bigger goal file is skipped unread (logged once per file version)
GOAL_W = {'normal': 3, 'high': 10}  # Annex score x this for the goal's target (high = PRESS_W: it leads the scan)
GOAL_LEAD = 1.01  # a leading high goal's target scores this x the best of the other candidates (rules/goals.py)
GOAL_LOG_T = 30     # game s between `gfx` rows per faction and status
GOAL_HOLD_MAX = 300    # game s; the goal then stays a plain score weight and `aswap` resumes (`gfx` st holdend)
GOAL_STALE_MAX = 120   # game s: how old a view an edit may act on (about 40 real s at 3 game s per real s)


# ---- order thrash (rules/orders.py empty-resupply, rules/tasks.py capture observer; tools/test_order_thrash.py)

# ---- held Defense Breaches (rules/ops.py ops-keep; tools/test_bk_breach_keep.py): vanilla's Spying.regularUpdate cancels (and
# refunds) every held complete non-victory op after AI_Spying_MaximumOperationTime 15 days; the sweep skips MDefenseSabotage


# ---- base-kill audit fixes 2026-12-16 (docs/AI-POLICY.md base-kill campaign / Supply Drop)


# ---- core rules audit 2026-12-16 (C:/ct/w/audit-core.md)

# ---- kit strike: base-kill follow-ups from match 20261216-152618 (docs/AI-POLICY.md base-kill campaign, "Kit strike: ring share / phase Da / feed")



# ---- operation zones (rules/opzone.py, AI-POLICY "Operation zones"): armies leave a zone under Toxic Vapors / Orbital Strike
OPZ_T = 2             # s between passes per faction (the loss-rate sample window)
OPZ_OP_T = 90         # s: an operation's length (3 days) when the zone's trait application has no end time
OPZ_VAPOR_RATE = 0.01  # life share / s lost under Toxic Vapors (TToxicVapors_Armies: -0.3 / day, 1 day = 30 s, no regeneration)
OPZ_ORB_RATE = 0.01   # life share / s floor under Orbital Strike (UNVERIFIED guess: 1 missile / 2-6 s, power 40, radius 7); the observed loss wins when larger
OPZ_GAIN = 0.1        # life share: leave only when staying costs this much more than the walk out
OPZ_END_LIFE = 0.2    # life share an occupying army must still hold when its capture completes, else it leaves
OPZ_LOG_T = 6         # s: one `opz` row per army for a stay / skip decision (a leave always logs)
OPZ_NEAR_T = 3        # x OPZ_T: a loss / progress sample older than this is not a rate
OPZ_HOLD_T = 20       # s: an exit holds the army against every other commander this long at most (the walk out)
OPZ_RESEND_T = 6      # s: an army this rule moved is not decided again (the Move is on its way)

# ---- Cease Fire reaction (rules/cfire.py, AI-POLICY "Cease Fire on a siege target")
CF_WAIT_T = 40        # s: a siege order not yet in Action whose target is blocked by Cease Fire for at most this much longer keeps its armies (a re-march costs more; a full block is 90 s). In Action the choice is read: gauge at risk + the walk to the nearest other village vs the block's end (rules/cfire.py)
CF_LOG_T = 10         # s: one `cfire` row per target
CF_KEEP_N = 3         # armies of a foothold capture that stay in range of its village while a waited Cease Fire pauses the gauge (the engine needs one in range: progress falls only with none within CF_OCC_R; two more cover a loss); the rest is left to vanilla's planner (rules/cfire.py `aimod_cfspare`)
CF_OCC_R = 20         # `Siege_Occupation_Distance`: an army this near the village keeps its occupation gauge (REVERSING `Occupation contest`)


# ---- research requests (rules/research.py)
RR_W = 1000           # added to the picked development's score: vanilla's scores sit within a few tens of 0 (mean-centered + 20)
RR_TTL = 120          # s a request stays live after its owner last posted it (an owner posts every tick or withdraws)
RR_P_CAMPAIGN = 50    # priority of the base-kill campaign's request (Siege Incentives); 0-100: 100 survival, 50 campaign, 10 opportunistic
RR_MAX_OWNERS = 6     # owners in rules/research.py OWNERS (the `req` log mask and pick signature hold 6 bits)
RR_P_GROW = 45        # priority of the expansion request (cheaper Annex, Lay of the Land), under the campaign's, over the passive's
PASSIVE_HEG_PRICE = 12  # score units per Hegemony / day of a passive building (Crafts Workshop 8 / day: 96 at the start of the race, x (1 + h / 30000) later (killplan 20261218-144005: the share-left factor read 27-36 at 19-21k and Harkonnen built none); rules/econ.py
                      # `_passive_worth`, also the swap's worth of the workshop). Replaces the flat CRAFTS_BONUS 40 (killplan 20261218-140258: Atreides' first workshop came 1270 game s
                      # after its unlock at 40 - 25 Solari upkeep, Harkonnen's priced up to -5 while Solari was short and none was built; the value model's other producers
                      # score 10-40 a day, Water Extractor +50). Must clear the Main_* picks' 45 after the Solari upkeep (25 at value 1) so `reserve` (highest score holds the Plascrete) does not hold the 150 behind a 500 (Fremen g2720-4765, 140258: stock 495 waiting on a Main_ResearchCenter), and Smugglers' Eygah (full special village, workshop `new` 3-12, then -7) got a Missile Battery, Recruitment Office and Dew Collector first. A guess: the match is judged by the 30k that ends it, so a day of passive Hegemony beats a day of any resource
HEG_PRICE = 6         # Solari-equivalent value of 1 Hegemony point (rules/pillagecost.py only; the workshop swap used it until PASSIVE_HEG_PRICE). A guess
RR_P_PASSIVE = 44     # priority of the Crafts Workshop unlock request (passive Hegemony): under the campaign's, reach's and the expansion request's, over the cap owners' (killplan 20261218-140258: Atreides' HighCommand (RR_P_AUTH 41) ran g1721-2522, the unlock came g2945; each workshop pays 8 a day, the +20% Authority of HighCommand ~2-5)
RR_PASSIVE_SOON = 30  # days: the passive owner (rules/research.py `_passive_request`) asks for the Crafts Workshop unlock only while the faction owns a special-region village or its own capture plan lands one within this many days (about the unlock chain's research time, Harkonnen's three techs g534-1353 = 27 days); killplan 99cff71a
RR_P_CHOAM = 30      # priority of the CHOAM Support request of a faction with a live stake plan (CH_PLAN): under every other owner (rules/research.py `_choam_request`)
RR_P_CAP = 42         # priority of the capped army's request for the Command Post unlock (+CP): under the expansion request's and the passive's (RR_P_PASSIVE 44)
RR_P_CAP2 = 35        # ... for the Military T3 +10 CP slot: under every other owner but the campaign's deadline-less misses
RR_P_DEFEND = 100     # priority of the besieged base's request for the Command Post (its CP cap): the scale's own 100 = survival
RR_P_AUTH = 41        # priority of the cap owner's Military Propaganda (HighCommand) request while the faction is Authority-bound (`trade.auth_bound`: a fresh Annex reserve above the stock): +20% Authority production while no faction fields more CP (data trait TMilitaryPropaganda) and +10 CP; over the passive's 40 (8 Hegemony / day per workshop against ~2 Authority / day, one Authority ~4 Hegemony), under the expansion request's 45 (a cheaper Annex pays at once). Killplan 20261218-091121: Atreides aup 10.11 -> 8.14 (-19.5%) at g2520 when the trait went (researched g1624); Smugglers sat at cp 65 (cpf 0) g1080-3510 and never researched it
AFOC_TTL = 300        # s the autonomous Annex focus (rules/annex/focus.py) lives without a refresh while its objective stands
AFOC_W = 1.5          # its Annex score weight (the external goal's is GOAL_W 3 / 10): a lean, not a command

# ---- denial: Authority and Supply Drop for the leader's territory while the base is out of reach (AI-POLICY "Denial reading";
# written by rules/bkcamp/muster.py `bcden`, read by rules/annex/scoring.py + valuation.py, rules/strat.py, rules/sdrop.py)
DEN_FRESH = 60        # s a denial reading lives without a refresh (the muster pass posts it every BK_T = 10 s; 6 passes)
DEN_SAVE_FRAC = 0.5   # the missing Authority must be saved within this share of the days to the leader's finish (the rest is the Annex, the walk, the strike)
DEN_MIN_D = 10        # days: a leader finish nearer than this leaves no time for a foothold (Annex 6 days, GENERAL, + the walk)
DEN_AUTH_CAP = 500    # the Authority stock cap (GENERAL): a capture dearer than the cap can never be saved for
DEN_CHEAP = 0.35      # a neutral Annex under this share of the capture's cost delays it by that little (not held back)
DEN_LEAD_W = 1.6      # the leader's own village: its Annex score x this under the reading (instead of BK_ANX 1.3)
DEN_CAP_W = 1.5       # a neutral village among the leader's counted captures (public `vhu*p` within the published finish, capcontest.public_slot_uid): its Annex score x this (annex/scoring.py leader capture contest; a guess)
CAP_RAID_W = 0.5      # raid: a neutral village among the leader's counted captures (public `vhu*p` within the published finish, capcontest.public_slot_uid) ranks this x nearer for a plan member (a guess)
CAP_ANNEX_RACE_D = 3  # days: a neutral village among the leader's counted captures lands within this: we cannot Annex it first (1.5 d on the spot + the walk), so Pillage it (a guess); later: Annex it ourselves
CAP_PUB_SLACK_D = 1  # days: a public forecast slot (`vhu*p`) counts as a leader capture while its public landing (`vhc*p`) is within the published
                     # finish (`bkdh`) + this: the closing capture lands AT the finish by construction and the scan is 30 s (1 d) old (killplan 20261218-082449:
                     # the own verdict `vhs` read the leader's OWN finish `fr` 3-5 d against the published `fin` 10-22 d and dropped slots 2 / 3, so Hal-Al'fir
                     # g2980 read `skip race`)
CAP_PA_NEAR_R = 350   # a neutral village this near one of an Atreides leader's villages that it can Peaceful-Annex counts for raid's race skip (capcontest.pa_near; a guess: Qal-ur 290 from Yanit, Rabnah 220 from Arrakeen, Marnit 150)
CAP_PA_FIN_D = 45     # days: ... while the leader's published finish (`bkdh`) is within this (a guess; 091121 `fin` was 1-40 d from g1700)
RACE_REF = 275        # Authority a level-2 member keeps for the foothold while no denial reading is fresh AND the muster never priced a foothold (bks.foot_cost wins; annex/scoring.py race reading; killplan 20261217-231522 `footx` cm 241-309, why-4 cost 275-280)
DEN_HOLD_GAP = 0.4   # the leader's village is saved for (no swap to a cheaper neutral) while its missing Authority is under this share of its cost
# ready time of a power-held coalition member (rules/denwait.py, Built (105)); every one reads as a lower bound of the real time
DEN_PW_MP = 1090    # power one Manpower buys (H_Trooper 43.6k power for 40 Manpower, as VAL_PW_K); elite units buy more, so the time is the early side
DEN_RES_MP = 3      # resource sheet index of Manpower
# Annex holds yield (rules/annex/hold.py): a dearer target saved for (ring village, own focus) stands only while its missing Authority
# arrives within AHOLD_SOON game s at the net production; else an affordable candidate is taken now (Fremen g2184-2364: Kul c 139,
# 47 short at ~0.25 / s, held Ulval c 87 away for ~180 s)
AHOLD_SOON = 60     # s
AHOLD_SCORE = 0.5   # the affordable candidate must score at least this share of the held ring village (ring hold only)

# ---- CHOAM market observation and finish estimate (rules/choam.py; REVERSING "CHOAM market")
RES_SHARE = 46        # resource sheet row CHOAMShare: a faction's shares are `getResource(46)`; ratio = that / market.totalShares
CH_T = 5              # s: market pass pace (one pass for all factions, whichever controller ticks)
CH_BEAT = 90          # s: a faction's `choam` row at least this often while nothing changed (3 game days)
CH_LOT = 20           # shares: the lot of the `can` refusal check = vanilla's own lot (its checkCHOAMShares tries only the 20-lot); the lot WE buy is CH_BUY_LOT (row field `can5` checks that one)
CH_SAME_CD_D = 25     # days: CMarket_Transaction_Same_Cooldown, a same-direction cooldown is this x qty / totalShares days
CH_GEN_D = 0.002      # share of totalShares added per day on average (generateShares: 0.2 x days since last, in %, +-3 %)
CH_MH_RELEASE_D = 0.015  # share of totalShares per day the Minor Houses release into openShares under buying pressure (half of
                         # CMarket_MinorHouses_Reactivity 0.03, decompiled ChoamMarket.minorHousesSales f@14266: reac x (1 - targetPrice / sharePrice)
                         # at sharePrice ~ 2 x targetPrice; verified against engine sim: 20.3 shares/day at tot=1284 = 0.0158 x tot)
CH_IMPACT = 0.75      # price rise per share bought / totalShares averaged over a purchase (CMarket_Share_Price_IncreasePerShareTransaction 1.5 / 2)
CH_NONE = 99          # days: no plausible finish within this (also the cap of every limiter)
CH_DAY_S = 30         # s per game day
CH_NET_EMA_D = 10     # days: public Solari net-production EMA window for chfin / chcap (matches NEED_DAYS; public inputs only, sec4)
CH_NET_EMA = 'chne'   # map: faction -> public smoothed Solari net production / day (no private reserves or solema)
CH_NET_T = 'chnt'     # map: faction -> last state.time updating CH_NET_EMA
CH_FINISH = 'chfin'   # map: faction -> days to its plausible CHOAM majority (absent: market closed / faction dead); capability, not intent
CH_LIMIT = 'chlim'    # map: faction -> String, what bounds that finish: "now" / "money" / "cd" / "pool" / "win"
# the stake purchase (rules/choam.py; AI-POLICY "CHOAM stake"): one legal verb, `ChoamMarket.buyShares` (the call vanilla's
# checkCHOAMShares makes), for a faction with a stake target
CH_STAKE = (('Corrino', 0.30), ('Harkonnen', 0.30), ('Smugglers', 0.30))  # kind -> standing stake (share of the total): 30% is the vote /
                       # Corrino-buff line (GENERAL "CHOAM"), Harkonnen / Smugglers are the best CHOAM factions. Others hold none.
CH_LINE_1 = 0.10       # the first CHOAM level line (CMarket_Bonus_Thresholds 0.1; data CMarket_Bonus_1 "Prime Investor": Mercenaries, +2 Influence
                       # production; the 15% army power and +200 max Influence are CMarket_Bonus_2 at 0.3 = CH_STAKE). A stake between the lines
                       # returns nothing, so the stake of Harkonnen / Smugglers climbs to 0.3 only while the whole remaining block is in the pool,
                       # under CH_STAKE_PX on average and inside the free Solari; otherwise it holds the first line (rules/choam.py `_stake_buy`).
                       # Corrino is not line-bound: CHOAM Manipulation pays per 1% held.
CH_HOARD_SHARE = 0.75  # a kind with no CH_STAKE entry takes the first line (CH_LINE_1) only while the whole path to it costs at most this share of its idle
                       # Solari (free less the war's and CH_KEEP_SOL; rules/chstake.py `hoard_target`). Refines 339f553 (no first-line target for Atreides / Fremen):
                       # a faction on 3.5k-16.4k Solari for 4600 s (140258 / 125938 Atreides, 0.7% of CHOAM) has no better use of the stock; a poor one never starts
CH_ROUTE_STAKE = 0.45  # a faction whose nearest finish is CHOAM (map bkrt) aims at this until it can bid
CH_BID_D = 6           # days: a CHOAM-route faction whose own finish estimate (`chfin`) is within this bids: buys on to > 50% (strict)
CH_BID_HYST = 1.5      # the bid, once on (map CH_BID), holds while the estimate stays within CH_BID_D x this (the lots' own price impact
                       # lengthens it; dropping out half way would leave the shares bought at the raised price without the win)
# price ceilings: the most a share may cost on average over the lot (quote x the lot's price impact, Solari). Value ranks win > route > stake.
# First values from match 20261216-215326 (quotes 53 at opening, 150-290 from day 50 as the pool drained, 420-530 late): the stake is a
# buff / vote line and is bought in the cheap part of the game, the route's accumulation pays up to the late quote, the bid is the win.
CH_STAKE_PX = 200
CH_ROUTE_PX = 450
CH_BID_PX = 1000
CH_BID = 'chbid'       # map: faction -> 1 while its bid is on (hysteresis latch)
# the block purchase (rules/choam.py; AI-POLICY "CHOAM block"): the shares the OTHER holders together still need so that faction X cannot
# pass half of the total within CH_NONE days (its shares only come from the pool; REVERSING "CHOAM market"), and what that costs
CH_BLOCK = 'chblk'     # map: faction -> shares the others must still add (absent: nothing to add = already held, or no estimate)
CH_BLOCK_COST = 'chblc'  # map: faction -> Solari those shares cost at the quote with the price impact
CH_RIVAL_MIN = 0.10    # share of the total at which a holder counts as an active CHOAM buyer (the 0.1 level of CMarket_Bonus_Thresholds:
                       # it has visibly entered the market; uniform for AIs and humans — overturns 9b5e284's unconditional CH_STAKE inclusion,
                       # which falsely marked lim=held in 20261219-102441 when 0 shares had been bought)
CH_CAP = 'chcap'       # map: faction -> shares an active buyer's Solari stock + smoothed net x CH_NONE days buy at its own quote (0: not a buyer)
CH_CAP_CASH = 'chcc'   # map: faction -> active buyer's cash-in-shares (Solari / quote; 0: not a buyer)
CH_CAP_RATE = 'chcr'   # map: faction -> active buyer's daily smoothed Solari income in shares (max(0, net_ema) / quote; 0: not a buyer)
CH_TAKE = 'chtake'     # map: faction -> shares the OTHER active buyers can take within this faction's own finish horizon (money, cooldown & supply)
CH_BLOCK_PX = 600      # most a share may cost on average for a block (first value: between the route ceiling and the bid's)
CH_BUY_LOT = 5         # shares per purchase at most (CMarket_Transaction_Options 5, the engine's small option); a pool under it is bought whole (`implInlineBuyShares` takes any amount)
CH_KEEP_SOL = 400      # Solari a purchase never takes below, on top of vanilla's reserve (sres)
CH_KEEP_D = 3          # days of a Solari deficit (negative net rate) kept in stock as well
RES_CP = 13            # resource sheet row of CommandPoint (the cap is `getCachedResProd`, as army.py CP_RES)
# The war's own Solari comes before a plain stake (rules/choam.py `_stake_buy`, why `war`): while the faction's plan is a war on a leader
# whose route is not CHOAM, a stake lot is bought only from what is left after (1) the kit's Solari, (2) refilling the command-point cap,
# (3) the Solari deficit carried until the leader's finish. Killplan 20261218-082449 (84e362b): Harkonnen 20.9k -> 12.6k and Smugglers
# 14.6k -> 6.5k on the 10% line at g900-1265 while both stood in `vplan intervene` on the Hegemony leader; Solari net was -100 / day for
# Harkonnen (stock 12.6k -> 6k by g3000) and the 10% line yields CMarket_Bonus_1 only (Mercenaries, +2 Influence production).
CH_WAR_KIT_SOL = 500   # Solari of Defense Breaches (MDefenseSabotage, GENERAL operations table: 500 Intel + 500 Solari), the kit a strike waits for
CH_WAR_CP_SOL = 20     # Solari per command point of the cap to refill an army after a strike. Measured over 22 refills of the log (CP freed >= 4 within
                       # 40 s, Solari spent plus net income per CP): median 10 (infantry costs Manpower; elites 20 / CP, drones 33-100 / CP pay Solari),
                       # so 2 x the median covers the Solari-paid units. Re-recruiting is Manpower-limited first (buyx mp 36-125), not Solari
CH_REFUSE_LOG = 60     # s between `chbuy` rows of one faction that did not buy (budget / refused)
CH_HIT = 'chhit'       # map: faction -> 1 once it reached its stake (later purchases are maintenance, why `keep`)
CH_PLAN = 'chplan'     # map: faction -> game time it last held the first CHOAM line or had its stake path paid (rules/chstake.py `plan_stamp`; the research steer reads it)
CH_PLAN_TTL = 300      # s a stamp counts as a live stake plan (the pass runs every CH_T; a besieged / unfunded pass stamps nothing, so the plan lapses after this)
CH_REFUSED = 'chbr'    # map: faction -> time of its last unbought `chbuy` row (throttle)
# share-change attribution (rules/choam.py; LOG-CONTRACT "CHOAM stake row"): who bought, what lot, what the stock did. Read-only observation
CH_MINE = 'chmine'     # map: faction -> game time of the last purchase WE made for it (a settlement record with that time is ours: `chtx` src mod)
CH_TXN = 'chtn'        # map: faction -> number of its settlement records (ChoamMarket.transactionHistories) already written as `chtx` rows
CH_LAST_OPEN = 'chop'  # map: faction -> the pool (openShares) at its last pass (the `dopn` delta of a `choam` row)
CH_LAST_SOL = 'chsl'   # map: faction -> its Solari at its last pass (the `dsol` delta)
CH_CHECK_MUL = 1000    # the `choam` refusal-change key is can x this + can5 (EReason has 354 constructors)

# ---- pair decision (rules/pairs.py, docs/AI-POLICY.md): producers propose, one dispatcher decides
PD_T = 5           # s: dispatcher pass per faction (the producers' own ticks are DMZ_T 5 / BK_T 10 / START 10)
PD_TTL = 30        # s: a proposal older than this is dead (its producer rewrites it every tick while it still holds)
PD_HOLD = 120      # s: after our own truce / force offer to a faction, no war declaration on it (the offer's own life)
PD_FUNDS = 10      # Influence: a MissingResources refusal wakes when Influence has grown by this since it
PD_OTHER = 60      # s: wake delay after a refusal whose circumstance has no reader (shuttle ...; units in their land is read: pairs.py `_armies_hold`)
PD_STATUS = 300    # s: wake delay after IsAlly / tribute refusals (only a status change lifts them: 10 game days)
PD_SLACK = 1       # s: added to a legal window so the retry lands after it, not on its last second
PD_LOG = 60        # s: `pdec` act=wait log period per pair

# ---- autonomous trade (rules/trade.py, docs/AI-POLICY.md "Trade"): the Spice shortfall before a tax
TR_T = 10            # s: trade pass per faction
TR_WINDOW = 270      # s before the tax inside which a shortfall is acted on (9 game days: inside dipobs LEAD_TAX_D, so the Spice we buy stays allowed)
TR_LATE = 90         # s: a shortfall only the conservative case shows waits until the tax is this close
TR_MINREM = 8        # s: closer than this nothing is sent (the tax lands first)
TR_HARVEST = 0.7     # conservative share of the credible harvest (raids, a lost harvester)
TR_UNIT = 10         # resource.stats.tradeUnit: quantities are multiples of it
TR_MARGIN = 10       # Spice bought above the conservative gap
TR_PREM = 1.15       # first give-weight premium over the ask (the engine's own recalcWeights corrects it: map `tpm`)
TR_PREM_MAX = 3      # cap of the learned premium
TR_SHARE = 0.5       # of a partner's Spice above its own tax that one ask may take (vanilla asks 0.5 of the stock)
TR_PEN_W = 2500      # trade weight a missed tax is worth at most (Imperial Tax unpaid: no +1000 Hegemony, -20 Influence, -20 Standing): the concession bound
TR_RETRY = 150       # s: no second offer to a pair sooner (a refusal is not retried by the clock alone)
TR_TRIES = 3         # offers per faction and tax
TR_TTL = 60          # s: a published need not refreshed is dead
TR_BUSY = 3          # s: a trade attempt marked in progress blocks a second one this long
SPX_LOG_T = 60       # s: `spxhold` log throttle per faction (a diagnostic pace)
SPX_BUYS = 2         # black-market purchases (150 Spice each for 300 Solari) the Spice hold counts as reach when the Solari stock pays them (rules/trade.py `build_spice_hold`)
QH_LOG_T = 60        # s: `qhold` log throttle per faction (a diagnostic pace; rules/questhold.py)
TR_IN_WIN = 450      # s before the tax inside which an incoming deal is read against the shortfall (15 game days)
TR_IN_EPS = 5        # Spice: an incoming deal that deepens the gap by no more than this passes
TR_KEEP_SOLARI = 1000    # stock kept before a resource is offered (the lowest-opportunity-cost give is the one furthest above its keep)
TR_KEEP_PLASCRETE = 300
TR_KEEP_INTEL = 150
TR_KEEP_INFLUENCE = 100  # above the council reserve (rules/council.py inf_reserve)
TR_WEIGHT = {'Solari': 2, 'Plascrete': 2, 'Intel': 5, 'Influence': 25}  # resource.stats.tradeValue[0] (data/original); Spice: 1 + 1.5 x CHOAM rate
TR_RES = {'Solari': 1, 'Plascrete': 2, 'Intel': 54, 'Influence': 10}    # resource sheet rows (ent.Faction.getResource)
TR_GT = 20            # s: goods pass per faction (needs other than the Spice tax, the Spice sale, treaty offers)
TR_GOOD_W = 1200      # trade weight a non-tax need is worth at most (the concession bound of the goods pass)
TR_SELL_AT = 0.9      # Spice stock / its maximum stock above which the overflow is for sale
TR_SELL_KEEP = 1.5    # x the next tax stays unsold
TR_CTR_TTL = 600      # s: a refused incoming offer's sender is a counter-proposal candidate this long
TR_ACC_N = 2          # pseudo-observations of the acceptance prior (vanilla AI: accepts an overpaying offer; a human: 1 in 2)
TR_AUTH_MIN = 40      # Authority kept after a treaty proposal (10) and its upkeep before an agreement is offered
TR_AB_FRESH = 300     # s: the Annex reserve reading (`acmin`) counts as 'Authority-bound' this long after its last scoring (scans pause up to 290 s)
TR_QUOTE_TTL = 60     # s: a `tquote` (the adviser's menu entry) is offered this long
TR_NEED_GOAL = {'Solari': 500, 'Plascrete': 150, 'Intel': 75}  # the lump a below-goal resource asks for (the goal's own size is not read)
# idle stock buys what the faction lacks (rules/tradegoods.py `_pick_give`, the need loop; docs/AI-POLICY.md "Idle stock in goods trades").
# Match 140258 / 125938: Atreides sat at the Manpower cap from g4620 and on 3.5k-16.4k Solari while Plascrete stood 58-145 (a Command Post
# waited g3145-3631) and every goods offer was 30-150 Plascrete for 40-180 Solari.
TR_RICH_SOL = 6000    # Solari above the held picks from which the stock is idle: a Plascrete / Intel need then asks TR_NEED_RICH, not the lump
TR_NEED_RICH = {'Plascrete': 450, 'Intel': 150}  # the idle faction's lump (still inside TR_GOOD_W at weight 2 / 5 x the premium 1.15)

# ---- Landsraad council observation and Governor finish estimate (rules/council.py; REVERSING "Landsraad council")
CN_RES_STANDING = 8   # resource sheet row Standing (the Governor's non-Fremen prerequisite: >= 450)
CN_RES_VOTE = 12      # resource sheet row CouncilVote: LandsraadManager.getFactionSpendableVotes = floor(net rate of this + Influence stock)
CN_T = 30             # s: estimate pass pace (one pass for all factions, whichever controller ticks)
CN_BEAT = 300         # s: a faction's `cnest` row at least this often while nothing changed (10 game days)
CN_DAY_S = 30         # s per game day
CN_SOON_S = 270        # s before a council opens at which each faction's `cnest` row says `soon` (once per council): the adviser's ballot menu (steer/menus.py) and its `council_soon` wake
CN_GOV_DAYS = 30      # Game_Victory_GovernorDuration, default game (read from the engine for a sitting governor)
CN_GOV_DAYS_KANLY = 25  # ... Kanly (Game.get_gameType "Kanly")
CN_CHARTER_MIN = 50   # Landsraad_MinimumCharterInvestment: a charter needs this score to be the next council's charter
CN_FINISH = 'cnfin'   # map: faction -> days to its earliest Governor win (absent: not eligible / victory off); capability, not intent
CN_LIMIT = 'cnlim'    # map: faction -> String: "hold" (sitting governor, exact) / "next" (eligible, charter set for the next council)
                      # / "charter" (eligible, the Governor charter is not yet the next council's) / "inel" / "off"
# council steering (rules/council.py: the objective, the Influence reserve, charter investment, the ballot)
CN_OBJ = 'cnobj'      # map: faction -> String objective: "deny" (our response is deny on a Governor-route leader) / "hold" (we
                      # lead on the Governor route and sit on it) / "pursue" (we lead on it, are eligible, not yet governor) /
                      # "dilute" (our response is deny on a CHOAM-route leader and our own stake is under CN_DIL_OWN); absent: none
CN_DIL_OWN = 0.25     # our CHOAM share ratio under which we vote CHOAMDilution yes (it takes 20% of every player's own shares: a faction
                      # at its 30% stake line would fall under it); a tuning guess, judged live
CN_RESERVE = 'cnres'  # map: faction -> f64 Influence the objective needs by the next council (absent / 0: none); every other Influence
                      # spender keeps its stock above it (council.inf_reserve is the reader)
WAR_RESERVE = 'wrsv'  # map: faction -> f64 Influence the war on the leader our plan names costs (the engine's quote, rules/bkill.py
                      # `build_bkill_propose` writes it each pass while we are in the plan and not at war with it; absent: none);
                      # council.inf_reserve reads max(CN_RESERVE, this): vanilla's council ballot (30 Influence of Harkonnen's 20-49
                      # at g2400 / g3000, killplan 71cad88c) and the Annex floor no longer eat the war chest
CN_INV_COST = 10      # Landsraad_CharterInvestmentCost: Influence a charter investment click costs (attributes 833 / 834 may change it)
CN_PLAN = 'cnpl'      # map: faction -> f64 game time of the last estimate pass at which its surplus charter / Governor investment (rules/councilinv.py `emit_surplus_invest`) had a target and the Influence to click it; read by rules/mainrank.py (Landsraad Quarters halves every click: attribute 834 in `getInvestmentCost`) within CN_BEAT
CN_VOTE_STEP = 10     # Landsraad_VotesStep: ballots move in steps of this many votes
CN_CONDUCT = 'cncd'   # pair map: faction -> (faction -> game time): a faction publicly at war with the leader that had voted at our Diplomatic Congresses / deny ballot with nothing on our choice (observed conduct, read only by our own ballot: rules/council.py)
CN_DEF_TTL = 900      # s (30 game days): how long such a record discounts that faction's votes still to come from the plausible support (`pl`; the margin never counted them)
CN_CUT_MARGIN = 10    # votes: slack above the opposition's reach (+ the tie-breaker) that a surplus cut keeps (`cnact` act `cut`, rules/councilsteer.py): compileVotes scales votes by attributes 1104 / 1105 / 1142 (unread), so the open tally is not exact. A guess, one vote step
CN_VOTED = 'cnvt'     # map: faction -> f64 number of the council whose Votes phase our placeVotes wrapper already ran its full logic for (later calls of the phase only re-read the open ballot: `lost` / `cut` / `topup`)
CN_TENT_MARGIN = 30   # votes: what a faction that has placed a ballot but not committed may still move onto the choice we face (`lost` / `cut` / `topup`: its ballot on the open tally counts as cast, plus this); one that has placed nothing counts its whole `getFactionVotesLeft`. A guess, 3 vote steps
PROP_AUTH_RATIO = 0.3   # Res_ImperialPropaganda: TRes_Prod_ARatio 0.3 on Authority production (data `trait`), to the winner of the faction vote (resolution `ImperialPropaganda`, type 2, 20 days)
AUTHB_HEG_SCORE = 0.1   # build rule `auth-build` (rules/authbuild.py): score per Hegemony of worth (Authority the building adds x a village's Hegemony / the next Annex's Authority); an hall worth ~450 scores +45 on vanilla's -1..17
RESERVE_T = 75         # s: how long a resource reservation record (rules/reserve.py: the score of the highest-valued pick waiting on a resource) holds lower-valued pairs off it after its last write; the pick is noted every checkBuildings pass (~30 s, `bpick`), so it covers two missed passes and lapses once the pick is built, banned, no longer picked or out of reach
RESERVE_DAYS = 20       # days: the longest a pick's shortfall (units short / net production of that resource) may be for the reservation (rules/reserve.py, rules/authbuild.py, rules/mainrank.py) to hold it, and for the stall ban (econ `bres`) to leave it waiting. normal stock: a main-base building is 500 Plascrete at +30-35 a day = 15-17 days (killplan 20261218-112940: Atreides' Hall `rwait` w 4-10); 20 days = 600 s, twice BSTALL_RES_T (tuned on the boosted testbed where the wait was under a day). A Solari shortfall at ~0 net production is hundreds of days: not held
MAINB_RANK = 45         # score a main-base building (`Main_*` kind, data) is lifted by once its shortfall is within RESERVE_DAYS (rules/mainrank.py): above the highest village building `bpick` scored in match 20261218-112940 (ResearchHub 41, ProcessingPlant 37, FuelCellFactory 33); a battery is held by its worth (STAND_BONUS x the uncovered share of the standing power, rules/reserve.py `tdv`), not by its +100 pick bonus
MAIN_AIPRIO = 5         # building `props.aiPrio` of every `Main_*` row (patches/data.json): vanilla's own reservations (ResourceManager.getReservedResources: priority strictly above the pick's) never count against a main-base pick; village kinds top out at 4 (Refinery, Spice Silos, Dew Collector, Wind Trap, Military Base), the ceiling is AI_ReservedResources_MaxPrio 10
PROP_DAYS = 20          # days the trait lasts (`resolution` props.duration 20; trait duration 600 s)
PROP_VOTES_PER_AUTH = 6.0  # votes (one Influence each beyond the free ones) an Authority-bound faction pays at most per Authority the resolution gives (a guess: the Influence it holds idle has no other Authority use, GENERAL "Authority sources and sinks"); the price is the best rival's reach + 1
TERR_HEG = 500   # Res_TerritoryContest: THegemony_BaseGain_Flat 500 per controlled special region, to every faction at the next council (data `trait`; hadd src TerritoryContest)
TERR_VOTES_PER_HEG = 0.1  # votes (one Influence each beyond the free ones) a faction pays at most per Hegemony point of its gain over its reference on the Territory Contest vote (a guess: 500 Hegemony, about half an Annex's ~800, is worth 50 votes; judge live, docs/AI-POLICY.md)
CN_CYCLE_DAYS = 20     # days between councils (GENERAL Landsraad): the income a faction refills before the next one, read by the leader ballot's idle line (rules/councillead.py)
CN_TOPUP_MAX = 60     # votes: the most a ballot is raised by one `topup` (the last faction to commit, `cnact` act `topup`); also bounded by `getFactionVotesLeft` and by the Influence above the reserve. A guess
CN_SURPLUS_KEEP = 0.75  # share of the Influence cap (`getMaxResStock`) a faction means to bring to a council as its ballot bank; the income to the council (rules/infplan.py) refills part of it, only the rest is held back before it buys a charter / the Governor's investment (rules/councilinv.py `emit_surplus_invest`; govlead 065454: all four sat at their cap nearly all game; c563968: a flat 0.75 x cap left Atreides 163 spendable at its 650 cap)
SP_T = 10         # s: the Standing pact producer's pass (rules/standpact.py `aimod_spact`; its proposal lives PD_TTL = 30 s)
SP_GOAL = 250     # Standing a non-Governor charter asks (data `eligibilityConds`: CouncilSpeaker / Judge / Eye / WaterSellerUnion 250; LandsraadRepresentative 350, the Governor 450, cap 500): below it Influence at the cap has no charter to buy, a Non-aggression Pact's +4 Standing per council is the Influence use that moves it. Not raised to 450 (c563968: +4 a council per pact, 2 pacts, against Standing 298 -> 450 is 19 councils; the Governor's 450 came from Atreides' Embassy income, +26 a council, and the pact's price would compete with the Governor's investment for the same surplus)
SP_MAX = 2        # peace partners (pacts of any purpose) a faction holds before it stops buying Standing: a truce ends our wars on that pair
CN_PURSUE_MARGIN = 10   # votes: slack above the opposition's reach (open votes + what the uncommitted factions may still cast, + the tie-breaker) that a `pursue` Governor ballot asks for instead of every vote the engine takes (rules/councilpool.py `emit_pursue_ask`). One vote step, for `compileVotes` scaling the open tally by attributes 1104 / 1105 / 1142 (unread; CN_CUT_MARGIN's reason). Nothing is added for Influence the others may gain before the close: the clock is paused while a council is open (`cn_nx`: nx 0) and govopen 073058 C1 placed all four ballots within 0.4 real s at one game time (g600.07), so `getFactionVotesLeft` is exactly what each can still cast. Was 200, a guess (abd80f4: 'covers what ballots still to come may add'); 073058 C1 asked 680 for a reach of 475 (163 + 30 + 189 + 83 + 9 + 1) and the tally ended 730-163

# ---- mixed play (rules/vgate.py)
# Group focus (rules/focus.py, COMBAT-PUSH item 3): which enemy a local group on one mission fights. Provisional, first build.
FGRP_T = 2          # s: pass period (one `aimod_focus` pass per faction)
FGRP_FRESH_T = 5    # s: a pass's assignment / hold stamp is trusted this long (two passes and a little)
FGRP_MEM_R = 300    # a group member is an order / campaign army within this of the mission's structure (the column's reach, = STRIKE_CAMP_R)
FGRP_CAMP_T = 20    # s: an army the base-kill campaign claimed this recently is one of its group (= STRIKE_BC_T)
FGRP_QUICK_T = 8    # s: a kill this quick needs no more attackers: the rest (excess damage) stays on the structure
FGRP_GAIN = 0.15    # an attacker joins the detachment only if it shortens the kill by this share (a late arrival does not)
FGRP_STICK_K = 1.5  # a challenger replaces the standing focus only above this x its benefit rate (materially better)
FGRP_OBS_T = 6      # s: a focus / structure is observed this long before its health loss may stand in for the estimate
FGRP_OBS_K = 3      # ... and does when the estimated and the observed rates differ by more than this factor
FGRP_STALL_T = 10   # s: a focus whose health has not dropped this long is unproductive and dropped
FGRP_BAN_T = 10     # s: a dropped (unproductive) focus is not picked again this soon
FGRP_RESEND_T = 4   # s: the pass re-sends a member's ArmyFight at most this often (not while it already fights the focus)
FGRP_LOG_T = 10     # s: one `fgrp keep` row per group at most this often (set / end rows always)
VANILLA_FACTIONS = ()  # faction kinds ("Atreides", ...) that run vanilla AI: the tick chain returns at once for them and every
                       # wrapper that calls vanilla_gate passes through to vanilla. Crash / null fixes and the ai-log rows stay on.
                       # Set by a scenario's `"switches": {"VANILLA_FACTIONS": ["Atreides"]}` (a list of strings, no bool).
                       # (): the build is unchanged (the gate emits nothing)
VP_LIVE_MIN = 0.01     # life ratio a committed strike must have taken off the base before its live pace prices the kill (rules/victory.py "strike pace"). Under it the strike has just begun (no pace to read): the plan holds. 1%: the same floor the first-damage anchor uses (a hit is 0.01 or more); killplan 082449: strike 3 read 4% in 5 s at g2460 (36102 -> 35658 at 150-290 hp/s)
VP_REARM_S = 570      # s: the base-kill campaign's own timetable from the end of a strike to the next one's first damage: BC_REGROUP 120 + BC_MUSTER_MAX 300 + BC_KS_LEAD 150 (rules/bkcamp/phase.py; keep in step). victory.py prices the strikes still needed at (the last strike's span + this) each. Killplan 082449: the tries were 1000 s apart (g1370 / g2455) with the muster short of mass, the bar scaled down by a struck base; a guess for the next one
VP_YIELD_MIN = 0.02    # life ratio a finished strike must have taken for its cycle to be a pace sample (victory.py): under it the cycle's rate would divide by a few hits. A guess; killplan 082449's three tries took 100 -> 96% (g1370-1490, `kspent`), -> 90% (`kabort` g2000) and 90 -> 57% (g2455-2550)
KILL_DAYS_DIV = 1      # test lever, not behavior: divides victory.py's VP_FULL_D (the damage days of a whole base) and VP_ASM_D (the assembly days). 1: the build is
                       # unchanged. Set by a scenario's `"switches": {"KILL_DAYS_DIV": 40}` (a number >= 1): a short scenario prices the kill in its own
                       # clock. A normal match needs none: the pace prior is the measured 96 days of a whole base and a hegemony leader's next strike
                       # is priced apart (victory.py "press"), so a base campaign starts at a normal finish (the old 527-day prior never did)
LOG_OFF = False        # test lever, not behavior: `aimod_log` (inject.build_log) returns at once, so no AIMOD row is written (memory
                       # experiment `vanilla4quiet`). False: the build is unchanged. Set by a scenario's `"switches": {"LOG_OFF": true}`
COST_LOG = True        # measurement, not behavior: our entry points add their real time to per-section totals and the tick wrapper logs
                       # them as `cost` every 60 game s (rules/cost.py). False: no clock read, no row, the build is unchanged.
                       # Set by a scenario's `"switches": {"COST_LOG": false}`
_FACTION_KINDS = ('Atreides', 'Harkonnen', 'Smugglers', 'Fremen', 'Corrino', 'Ecaz', 'Vernius')
_LIST_SWITCHES = ('VANILLA_FACTIONS',)
_NUM_SWITCHES = ('KILL_DAYS_DIV',)
_FLAG_SWITCHES = ('LOG_OFF', 'COST_LOG')


def _switch_override():
    """A test build's config values: AIMOD_SWITCHES, JSON {name: list of faction kinds} (mod.py `testbed on` sets it from a
    scenario's `switches`). Applied here, at import, because every rule module copies these values when it imports them.
    Only the names in _LIST_SWITCHES are accepted (stored as a tuple; an unknown name or kind fails the build instead of
    testing nothing)."""
    import json
    import os
    for name, value in json.loads(os.environ.get('AIMOD_SWITCHES') or '{}').items():
        if name in _NUM_SWITCHES:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 1:
                raise ValueError(f'AIMOD_SWITCHES: {name}={value!r}: expected a number >= 1')
            globals()[name] = value
            continue
        if name in _FLAG_SWITCHES:
            if not isinstance(value, bool):
                raise ValueError(f'AIMOD_SWITCHES: {name}={value!r}: expected true or false')
            globals()[name] = value
            continue
        if name not in _LIST_SWITCHES:
            raise ValueError(f'AIMOD_SWITCHES: {name}: not a config value of rules/thresholds.py ({_LIST_SWITCHES + _NUM_SWITCHES + _FLAG_SWITCHES})')
        if (not isinstance(value, list) or len(set(value)) != len(value)
                or any(k not in _FACTION_KINDS for k in value)):
            raise ValueError(f'AIMOD_SWITCHES: {name}={value!r}: expected a list of distinct faction kinds {_FACTION_KINDS}')
        globals()[name] = tuple(value)


_switch_override()

__all__ = [name for name in globals() if name.isupper()]
