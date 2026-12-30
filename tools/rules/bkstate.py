"""Base-kill campaign state (rules/bkill.py `build_bk_campaign`): every global map the campaign keeps, named once,
and typed accessors for the reads other rules make (rules/heal.py, strike.py, ...).

The map names are the strings the maps are stored under (logs, docs and the bcheck baseline refer to them), so the
strings stay as they are; the constants carry their meaning. B = the leader's main base (the campaign target), go =
one try (phase 2) from its go time `GO` on. Times are game seconds (State.time). The base-kill plan's own maps (`bkv`
level, `bkl` leader, `bke` / `bkc`: rules/bkill.py `build_bkill_tick`, read by common
`_bk_target`) are not campaign state; only the two the campaign and the ops brain read are named here (PLAN_LEVEL,
PLAN_ETA). The victory observation / decision maps are named below."""
import weakref

from rules.common import B, FB, GLOBALS, _age, _global_map, _log_ev, _map_val, _ratio, _state, _throttle, _uid
from rules.thresholds import (BC_M_R, BC_PRESS_LATE, CLAIM_TTL, DEF_FC_T, DEF_GATE, DEFENSE, DEN_FRESH,
                              LOCAL, RES_AUTHORITY)

# ---- per base B: the shared phase
PHASE = 'bcp'          # B -> phase (0 attrition, 1 muster, 2 go, 3 regroup)
PHASE_T = 'bcpt'       # B -> time of the last phase change
GO = 'bcgo'            # B -> the current go's start time
LEFT_ATT = 'bcat'      # B -> time the campaign last left attrition (BC_COMMIT)
SEEN = 'bcseen'        # B -> last campaign pass (a gap pauses the clocks, a go re-arms: bkcamp/phase.py; opsbrain / sdrop read it)
STRIKE = 'bcsk'        # B -> time the go's strike was committed (every member then razes directly)
COND_SINCE = 'bccs'    # per faction (_fac_map): B -> since when this member's phase-change condition holds
COND_PHASE = 'bccp'    # per faction (_fac_map): B -> the phase that condition started in
COND_TO = 'bccn'       # per faction (_fac_map): B -> the proposed destination phase

# ---- per member faction: readings posted each pass
D_OWN = 'bcd'          # faction -> its own defense reading D at B
D_OWN_T = 'bcdt'       # faction -> when D_OWN was posted
D_OWN_B = 'bcdb'       # faction -> the base D_OWN describes
DG_OWN = 'bcdg'        # faction -> its own gun-cover reading Dg at B, posted with D_OWN (same time / base maps); every member reads the largest fresh one
D_SHARED = 'bcdsh'     # faction -> the shared (trimmed) D its last pass used (heal.py: the raze fight balance)
M_POST = 'bcmm'        # faction -> its mustered power M
M_POST_T = 'bcmmt'     # faction -> when M_POST was posted
M_POST_B = 'bcmmb'     # faction -> the base B its M_POST is for
P_POST = 'bcpo'       # faction -> its own power P (all its armies), posted for the other members' P (numbers.py)
PM_POST = 'bcpq'      # faction -> its own reachable power Pm
MO_POST = 'bcmo'      # faction -> its own mustered power (reachable AND inside the staging circle), posted with PM_POST for the go bar's coalition M
GF_POST = 'bcgf'      # faction -> its gfar power at its last numbers pass (refused even at max supply; the `gomc` row's reading of a member's reach)
GO_MC = 'bcgmc'       # base -> 1 when the go started on the coalition's mustered power Mc (phase 1 -> 2), 0 / none on the fallback; read by gobasis
P_POST_T = 'bcpot'    # faction -> when P_POST / PM_POST were posted
P_POST_B = 'bcpob'    # faction -> the base B they are for
NEAR_PW = 'bcpm'       # faction -> its power near B this pass (cleared each pass)
GO_PW = 'bcgp'         # faction -> its go power (armies that can launch: supply-filtered)
GO_PW_T = 'bcgpt'      # faction -> when GO_PW was posted
GO_PW_NOW = 'bcgpr'    # faction -> its ready power on the ring point (the gate's armies, not the support near the base)
GO_PW_ARR = 'bcgpa'    # faction -> its power through the gate still on its way to the ring point
GO_PW_SUP = 'bcgps'    # faction -> its campaign power near the base (go.py `gsup`: the ring's, and the armies that walked in to fight), the melt commit's reading
STAGING = 'bcsg'       # faction -> its staging structure
GO_TIME = 'bcgt'       # faction -> the go time of its current go (heal.py's wave test)

# ---- per member faction: the go's launch / raze
LAUNCH = 'bcl'         # faction -> time it direct-razed in this go
RAZE_ACT = 'bcdr'      # faction -> last pass its direct raze acted (holds the go; heal.py: BK_DR_LIVE)
WAVE_GONE = 'bcdep'    # faction -> time this go's (last) wave left the strike point
WAVE_PW = 'bcdepw'     # faction -> the first wave's power (a second wave needs BC_WAVE2_K of it)
WORM_WAIT = 'bcpw'     # faction -> since when a worm-held walker holds the wave

# ---- per member faction / village: captures
FOOT_ANNEX = 'bcfan'   # faction -> its own foothold / step village (held through a go)
FOOT_CLAIM = 'bcffv'   # village -> the member faction that claimed it for a capture
FF_CLAIM_T = 60          # s before another member can take the village claim
FOOT_CLAIM_T = 'bcffvt'  # village -> when that claim was made / refreshed
FOOT_GO = 'bcffgo'     # faction -> actual departure time of its current capture pack
FOOT_GO_V = 'bcffgov'  # faction -> village at departure
FOOT_GO_O = 'bcffgoo'  # faction -> owner at departure (null for neutral)
FOOT_SEEN = 'bcffsn'   # village -> last time our capture's siege of it was seen live (go.py's hold: a seen siege that is gone is lost)
FOOT_CAND = 'bcffc'    # neutral village -> time a member's foothold / step scan last held it as a candidate (raid leaves it: FOOT_HOLD)

# ---- per army
CLAIMED = 'bcmc'       # army -> last time the campaign claimed it (strike / strand / heal read it)
CAPTURE_TARGET = 'bccap'  # army -> village at accepted muster claim, for ownership diagnostics only
SENT = 'bcdk'          # army -> last time the direct raze sent / kept it (heal.py: the resupply hold)
WAVE_LEFT = 'bcdpa'    # army -> time it left with a wave (in this go when >= GO_TIME)
COH_WAIT = 'bccw'      # army -> since when it waits for the column
BUSY_ORD = 'bcbo'      # army -> AIOrderType index of the foreign order that made `_ready_gate` call it busy (shared `_log_skip` row field `bo`)
MARCH_GO = 'bcmg'      # army -> the go time (GO of its base) it was admitted in: the march membership (see `march_member`)
MARCH_BASE = 'bcmb'    # army -> the exact base it marches on (bound with the army's own faction, and the go above)
MARCH_OUT = 'bcmout'   # army -> the go time it last lost its membership in (a rejoin in that go passes the route gate again)
OWN_HPL = 'bcol'      # our own main base -> its life ratio at the last sample (`own_base_sample`, one per member pass)
OWN_HPT = 'bcot'      # ... and when it was taken
OWN_HP0 = 'bco0'      # ... its life ratio when the current loss began (absent while it does not drop)
OWN_T0 = 'bcot0'      # ... and when that was
OWN_RATE = 'bcor'     # ... its observed loss rate, life ratio per s over the current loss (absent: no loss seen, time to fall unknown)

# ---- kit strike (rules/bkcamp; every member posts, every member reads)
KIT_BREACH = 'bckb'    # faction -> last pass it held Defense Breaches (MDefenseSabotage) unused: the go waits for one
KIT_SAB = 'bckg'       # faction -> last pass it held Defense Sabotage (MGearSabotage) unused (logged only)
LAND_L2 = 'bcl2'       # faction -> last pass its Landsraad level was 2 or more (posted by bkcamp/phase.py; opsbrain/designate.py ranks the kit preparer by it)
KIT_ETA = 'bcin'      # faction -> seconds until it can pay Defense Breaches (Intel and Solari against the engine's quote at its net production; 0 affordable now, KIT_ETA_NONE not on offer / locked / short with no income), posted with LAND_L2 (designate.post_land) and removed with it. The kit wait counts the least of the fresh posts; the preparer is the Landsraad 2 member with the least (killplan 5df0e23c: Smugglers at 367-399 Intel of 500 +0.13/s was ~800 s away; the old fixed 300 Intel bar passed it)
KIT_NEED = 'bckn'    # faction -> Intel the kit preparer still lacks for the engine's Defense Breaches quote (posted by opsbrain/buying.py's kit reserve each buying pass, removed when it has none; tradegoods.py asks the partners with spare Intel for it: killplan 040226, the preparer earned ~0.3 Intel/s against 500 per kit while Harkonnen, no Landsraad 2, sat on 410-490 unused)
KIT_KEEP = 'bckk'    # faction -> the kit's Intel quote while the kit reserve stands (posted and removed with KIT_NEED by opsbrain/buying.py): the trade gives (tradegoods.py `_pick_give`, trade.py tax give) keep that much Intel, so the preparer never pays Intel away for Solari while it saves 500 for Defense Breaches (killplan 043714: 230 Intel sent for 500 Solari at g1800 with a kit gap open)
KIT_ETA_NONE = 1e9    # KIT_ETA of a member that cannot pay the kit at all
KIT_DAY_S = 30        # game s per day (net production is per day)
PREP_FRESH = 15        # s: a kit / Landsraad post counts this long for the designation and the go's wait (the campaign pass runs every BC_T 5 s)
KS_RING_X = 'bcsrx'    # B -> the assembly ring point (x), shared by every member of the go
KS_RING_Y = 'bcsry'    # B -> ... (y)
KS_RING_T = 'bcsrt'    # B -> the go time it was picked for
GO_ARR_RL = 'bcgrl'    # army -> its best (smallest) remaining route to the ring seen while arriving (go.py `gr_ar`)
GO_ARR_PT = 'bcgrp'    # army -> when that remaining route last shrank
GO_ARR_SEEN = 'bcgrs'  # army -> when the arrival estimate last saw it (older than two passes: starts over)
GO_DUE = 'bcgdu'       # B -> the time the coalition's stacks are due on the ring: the go time + the longest member walk (go.py `kdue`, fixed at the first pass with a walk, moved later only by a member's late first send (go.py `ad_set`, <= BC_KS_SLIP_MAX); reset with the go)
KS_WAVE = 'bcsw'       # faction -> wave armies of this go still in its campaign area (posted every go pass)
KS_WAVE_T = 'bcswt'    # faction -> when KS_WAVE was posted
KS_PEAK = 'bcspk'      # B -> the most wave armies the coalition had at once in this go
KS_HP0 = 'bcsh0'       # B -> B's life ratio at the strike commit
KS_BAD = 'bcsbd'       # B -> since when the trade (base life lost per wave army lost) has read bad
KS_ARR_PK = 'bcsap'    # B -> the most ring + arriving power the coalition had in this go (the arrival plateau's baseline)
MFLUX = 'bcmx'        # own army -> its last M / Pm state code (bkcamp/numbers.py FLUX_*; the `mflux` change row)
KS_RING_PK = 'bcsrp'  # B -> the most near-base power (ring or support, the members summed: go.py `rnr`) this go had (the melt commit's baseline; reset with the go)
KS_ARR_T = 'bcsat'     # B -> when that power last grew by BC_KS_GROW x the floor (the plateau timer; reset with the go)
KS_DMG_HP = 'bcsdh'   # B -> B's life ratio at the strike's last damage reading (phase.py `kspent`: the strike is spent when it stops dropping)
KS_DMG_T = 'bcsdt'    # B -> when that reading was taken (reset with the go)
GO_APPR = 'bcapt'     # faction -> time its armies were first sent on the ring march this go (go.py `approach`: the stack's departure; older than the go time = not yet)
GO_ETA = 'bcget'      # faction -> s its stack needs from its staging to the ring (go.py `walk`; posted until it leaves, then frozen; removed when no army of it can walk to the base)
KS_GIVEUP = 'bcsgu'   # B -> time a member found the ring plus the arriving power under the floor: the phase regroups the go (read at p2)
KILL_FIT = 'bckf'     # faction -> game time its kill estimate (victory.py) stops fitting the leader's finish if the campaign only idles from now (the estimate grows with the days since the first damage while the leader's finish shrinks); posted while the response is intervene, removed otherwise. The kit wait ends when the kit cannot come inside it (phase.py kit_gate; killplan 043714: a 215 s wait for a kit still 90-700 s away ended in `rej kill`, no second wave)
KIT_TO = 'bckto'      # B -> time a member's kit wait ran out (phase.py kit_gate): the wait is over for the whole muster (the phase start <= this), whatever the l2 / kit posts read on later passes
KIT_WANT = 'bckwn'    # B -> last pass a member's kit gate (phase.py kit_gate) waited on Defense Breaches: the go bars are met and no kit is held, i.e. the strike is due. opsbrain/buying.py offers the base-kill ops only while this is fresh or the go runs (they were bought from a standing reserve and sat held uncast, match 20261218-164535)
REL_ARMY = 'bcrl'    # army -> last time the kit wait release left it unclaimed (muster.py): once the release ends the muster takes it back out of its own order (a siege / raid) for the go
SPARE_ARMY = 'bcsa'   # army -> last time the campaign left it unclaimed as spare (member.py quota `spo` / `spq`, muster.py and go.py): strat `_launch_ready` takes it for a leader village while the stamp is fresh (SPARE_FRESH)
PRESS_CUT = 'bcpc'    # faction -> game time its victory response last read `press` (victory.py: a hegemony leader whose whole base kill does not fit its finish, the campaign still strikes for damage); removed on every other pass. While posted, an army the go has not sent (not on the ring) once the stack's due (GO_DUE) passed with no strike committed is the leader's villages' (`press_late`), not the base's

# ---- maps of other rules the campaign, sdrop and the ops brain read (the strings stay as stored: logs and docs name them)
PLAN_LEVEL = 'bkv'     # faction -> its military level, the one projection of the victory decision (0 none, 1 disrupt, 2 intervene;
                       # written only by rules/victory.py `build_victory_tick`, read by every consumer)
PLAN_ETA = 'bke'       # leader -> its win ETA in days for ratios, one day padded (rules/bkill.py; BC_URG_ETA)

# ---- the victory observation (rules/bkill.py `build_bkill_tick`, every BK_T s per faction) and decision (rules/victory.py)
BK_T = 10              # s between passes per faction (observation, decision and proposals fire on the same ticks, in chain order)
DAY = 30               # s per game day
ETA_MAX = 999          # days: no finish
IMMINENT_D = 5         # days: a real finish this near is examined in leader confirmation at once (no clear-holder / LEAD_RATIO gate,
                       # no LEAD_CONFIRM wait); not measured, a tax step and its ETA jitter are a few days
# ---- the hegemony position band (rules/bkill.py leader, the stance in rules/pairs.py, the coalition truce)
H_WIN = 30000      # const Game_Victory_HegemonyScore
LATE_HEG = 20000   # const 9 (near victory): nobody is a threat before someone reaches it (or a governor / CHOAM threat)
LEAD_HEG = 3500    # GENERAL "Leader containment": whoever leads hegemony by ~3-4k is attacked by the others. A late (>= LATE_HEG)
#                    hegemony lead this big over the next faction makes its holder the leader whatever the ETA says (the ETA of a
#                    leader that gains in jumps, villages and taxes, reads far too long: killplan g870-1960, Atreides 4-5k ahead
#                    with no finish estimate, 30k at g3130)
LEAD_KEEP = 0.5    # the sitting leader keeps that role down to this x LEAD_HEG (no drop and re-crown at the edge). 0.7 -> 0.5: killplan
#                    20261217-151125 Atreides fell 20.6k -> 18.8k at g~1080 (a village cut, 2.2k ahead of Fremen's 16.6k) and 0.7 x 3500
#                    = 2.45k dropped it; keeping it only widens the hold (the ETA-switch rules of aa81306 are untouched)
LATE_KEEP = 0.9    # ... and the sitting leader stays "late" down to this x LATE_HEG hegemony: the coalition's own village cuts (18.8-19.6k,
#                    g1080-1500) read as nobody late, the leader was dropped at g1170 and every member's plan fell to level 0 until g1600
OVERTAKE_K = 0.175  # = LEAD_HEG x LEAD_KEEP / (H_WIN - LATE_HEG): the lead another faction needs over the sitting leader to replace it is
#                    this x its own distance to the win line (1750 at LATE_HEG, 1100 at 23.7k, 260 at 28.5k): a jump (a tax, an Annex, our
#                    own denial) is ~1-2k, so far from 30k a lead of a few hundred is a race, not a new leader; near it a few hundred decide
RACE_LEAD = 1      # a RACE (the second faction is past LATE_HEG too, bkill.py): the late hegemony top is the leader at any lead, not only at
#                    LEAD_HEG. Killplans 125938 / 140258 (normal, Atreides won by Hegemony both times): Atreides 20.7k vs Fremen 21.1k at g5090,
#                    24.5k vs 26.1k g6010, 26.4k vs 27.3k g6630, a tie crowned nobody, every `vplan` read none / level 0 for 58 game days
#                    of 20k-30k and the first `bkill act leader` came g6850; the game ends at 30k, so two factions past 20k are both threats
RIVAL_KEEP = 1.4   # the sitting rival (the other racer) is kept while the leader leads it by less than LEAD_HEG x this (4900): above
#                    LEAD_HEG the race is decided on position and the leader stands alone (a lead that wanders around the edge must not
#                    flip the leader's own response between race war and `lead`)
RIVAL = 'bkrv'         # State -> the leader's rival, the other racer (late, within LEAD_HEG of the leader; absent: the leader races alone).
                       # Written by rules/bkill.py `build_bkill_tick`; read only by rules/victory.py, which makes the rival the TARGET of the
                       # leader's own decision (the leader is no target of itself): every reader of a faction's target (`_bk_target`, the
                       # stance, the truces, the campaign) then follows it
REAL_ETA = 'bkd'       # faction -> days to its nearest enabled finish, not padded (a deadline; `bke` is the padded ratio ETA)
OWN_ETA = 'bkown'      # faction -> unpadded private race days, same qualifying routes as PLAN_ETA. Only read for self.
ROUTE_HEG = 'bkdh'     # faction -> days to its Hegemony finish (absent: route off or no rate)
ROUTE_CHOAM = 'bkdc'   # faction -> days to its CHOAM finish (absent: route off or under CHOAM_SEEN of the shares)
ROUTE_GOV = 'bkdg'     # faction -> days left on its Governor countdown (absent: route off or not the charter owner)
ROUTE_NAME = 'bkrt'    # faction -> the route of REAL_ETA: "heg" / "choam" / "gov" / "none"
ROUTES_ON = 'bken'     # State -> bit mask of the enabled routes (1 heg, 2 choam, 4 gov), Game.isVictoryAvailable
ROUTES_RAW = 'bkenr'   # State -> raw pre-fallback bit mask (0..7) of Game.isVictoryAvailable (0 = Domination-only)
SOON = 'bkn'           # State -> the faction with the nearest real finish (consensus leader or not)
SOON_D = 'bkns'        # State -> its days
# the faction's own victory decision (rules/victory.py): response, target, fallback, next review, what it still needs
V_RESP = 'vobj'        # faction -> String: none / lead / accelerate / intervene / disrupt / deny
V_TGT = 'vtgt'         # faction -> the leader the response is about (absent: none)
V_TGT2 = 'vtg2'        # faction -> the second racer (the other of the leader / its rival that is neither us nor `vtgt`; rules/victory.py, level >= 1
                       # only; absent: none): war and village denial, never the base campaign (`_bk_target2` in rules/armyclaims.py reads it)
V_FALL = 'vfb'       # faction -> String: the response it falls back to when this one lapses
V_REV = 'vrev'         # faction -> game time of the next review (the incumbent's hysteresis ends there)
V_NEED = 'vneed'       # faction -> String: what the response still needs (route / kit / villages / market / vote)
V_DID = 'vdid'         # faction -> i32 decision id: the game second its current (response, target) began; stable across `vplan.rev`
V_PROACT = 'vpro'      # faction -> i32 1 when victory.py picked a voluntary/proactive target with no real victory deadline (absent otherwise)
V_STALL_SKIP = 'vpst'  # per faction (_fac_map): enemy faction -> game time it was stall-skipped (cooldown PROACTIVE_STALL_T)
PREV_TGT = 'vpft'      # faction -> remembered previous enemy faction across army recovery (never holds active claims/marches)
PREV_BASE = 'vpfb'     # faction -> remembered previous enemy base entity (bound to PREV_TGT)
PREV_HP = 'vpfh'       # faction -> f64 last verified life ratio of PREV_BASE when remembered
PREV_T = 'vpftm'       # faction -> f64 game time the remembered front was stored (staleness TTL PREV_FRONT_TTL)
PREV_FRONT_TTL = 1200  # s (40 game days): remembered front expires without recovery
PREV_DMG_HP = 0.95     # base life ratio below which a remembered/candidate base counts as already damaged
BC_D_FRESH = 30        # s: posted defense / power readings (D_OWN, P_POST, PM_POST) count this long (matches bkcamp/numbers.py)
SIEGE_MARK = 'dsiege'  # faction -> time its doctrine Siege mode was last marked (rules/tasks.py `_siege_mark`; doctrine.py reads it)
STAY_LOG = 'murs'      # army -> last `stay` refill log of the muster (one per 30 s)
WIN_MEDIAN = 'bcdam'   # faction -> running median of Da (the strike window, bkcamp/member.py)
WIN_START = 'bcdaw'    # faction -> since when Da has read under half of that median
WIN_OPEN = 'bcdao'     # faction -> start of the open window (logged `window` close)
GEAR_SAB_CAST = 'bcgs'  # B -> time the coalition last cast Defense Sabotage (MGearSabotage) on it (opsbrain/casting.py)
BREACH_CAST = 'bcds'   # B -> time the coalition last cast Defense Breaches on it (opsbrain/casting.py; raze throttle is 'bcdr_t')
BURDEN_CAST = 'bcab'   # B -> time the coalition last cast Administrative Burden on it
DROP_ZONES = 'sdz'     # per faction (_fac_map): zone -> expiry of its own Supply Drop there (rules/sdrop.py)
DROP_LOCK = 'sdlk'     # faction -> the order its Supply Drop is locked to (rules/sdrop.py)
DROP_FREE = 'sdfree'   # faction -> last time it held a free Supply Drop (rules/sdrop.py; raids and hunts read it)
DROP_CAMP = 'sdcamp'   # faction -> last sdrop pass that held a ready Supply Drop reserved for its live campaign (rules/sdrop.py
                       # writes it; the campaign's supply projection `shared._drop_credit` reads it within SD_FRESH)
DROP_HELD = 'sdhd'     # faction -> last sdrop pass that found a complete, unused Supply Drop (whatever it is locked to): the muster's
                       # entry projection counts it, because the reservation (`sdcamp`) only starts once the muster has begun
DROP_PREP = 'sdpr'     # faction -> last sdrop pass that found a Supply Drop started (in preparation, <= ~60 s to ready):
                       # `_drop_credit(prep=True)` counts it in `full=True` reach projections (Pm / gfar / _foot_reach) so renewing a drop
                       # does not cliff-drop Pm during phase 0/1; actual go dispatch (`full=False`) still requires a complete drop

# ---- the per-faction campaign target (docs/AI-POLICY.md "Campaign target"). The enemy faction is the faction's own victory
# decision (`V_TGT`, read through common `_bk_target`); these two name the exact base and the generation.
CAMP_BASE = 'bcb'      # faction -> the exact base entity its campaign is bound to (bound by bkcamp each pass; a reader without a
                       # bound base, or one whose base left the leader's active main bases, falls to the leader's main base)
CAMP_GEN = 'bcgn'      # faction -> campaign generation: +1 each time the faction binds to a different base (logged `cg`)
# Invalidate post timestamps too. A quick switch back to the same base starts a new wave.
REBIND_RESET = (D_OWN_T, P_POST_T, M_POST_T, GO_PW_T, GO_APPR,
                'bcdep', 'bcdepw', 'bcpw', 'bcl', 'bcdr', 'bcgt', 'bcsw', 'bcswt', 'bcrch',
                'bcrr', 'bcrrt', 'bcrrs', 'bcrrz', 'bcrrb', 'bcrrg',
                'bcsol', 'bcurg', 'bclate', 'bckit', 'bcsmc', 'bcsfl', 'bcanv',
                'bcsbt', 'bcbtt', 'bcbttt', 'bcbht', 'bcbhd', 'bckrit')  # fac-keyed wave, reach, phase/bait side-channel,
                       # and kit-blip state of the base it left, dropped at a rebind
                       # (nobody else's: the shared per-base maps are keyed by the base and stay)

# ---- per order
FIGHT_ORDER = 'bcfo'   # order -> B: never written since the order-Raze path was removed (hunt/running.py and tasks.py still read it)


# ---- the denial reading (AI-POLICY "Denial reading"): the member's foothold / step capture is bound by Authority, so the
# leader's territory is the denial it can still afford. Written by bkcamp/muster.py every pass, read by annex/scoring.py,
# annex/valuation.py, strat.py and sdrop.py through `denial_need`
DENY = 'bcden'         # faction -> game time of its last denial reading (absent or older than DEN_FRESH: none)
DENY_NEED = 'bcdnk'    # faction -> the Authority cost of the capture the campaign wants (the cheapest refused candidate, or the running one)
DEN_READY = 'bcdne'    # faction -> the game time its foothold capture can start as far as Authority goes (now + days to save the missing cost at its net
                       # production; now when its pick needs no foothold, `footx` why 3 / 1). Absent = unknown: a power / reach bound pick (why 5, no
                       # candidate, a running capture) or no reading. Posted by bkcamp/muster.py, read through rules/denwait.py `aimod_denwait`
DEN_READY_T = 'bcdnt'  # faction -> game time DEN_READY was posted (absent or older than DEN_FRESH: unknown)
CHAIN = 'bcfnt'        # faction -> game time of its last chain reading (absent or older than DEN_FRESH: none)
CHAIN_NEED = 'bcfnd'   # faction -> the Authority cost of the cheapest candidate of its foothold / step pick (affordable or not; the HQ cap holds it)


FOOT_COST = 'bcfco'   # faction -> the Authority cost of the last foothold / step candidate it priced (the running capture's, or the cheapest of the pick);
                       # persistent: no freshness, it is the last real cost (written by bkcamp/muster.py, read by annex/scoring.py's race reading)


FOOT_REACH = 'bcrch'  # faction -> game time its muster pick last found no foothold needed: our staging already within BC_FOOT_NEAR of
                       # the base (`footx` why 3) or a partner's foothold backed (why 1). Persistent until a pick prices a foothold, a capture
                       # runs, or the campaign rebinds (REBIND_RESET); read by annex/scoring.py: nothing to reserve Authority for

FOOT_IDLE = 'bcfid'   # faction -> game time since which its foothold waits on armies / power, not on Authority (`footx` why 5, or a capture running with none of
                       # our armies at its village). Set by bkcamp/muster.py's chain block, removed when the pick is cost-bound (why 4), no candidate stands, or
                       # an army is at the capture's village; read by foot_idle_made (annex/scoring.py's denial reading)

CAP_VIL = 'bccv'      # faction -> its capture-mode target village (an at-war faction's village the stack hops toward; bkcamp/capmode.py)
CAP_VIL_T = 'bccvt'   # faction -> game time CAP_VIL was picked
CAP_IDLE = 'bccid'    # faction -> since when its free stack stood idle (capture mode starts after CAP_IDLE_T of it; removed when the stack is busy)

# ---- coalition village strike (rules/bkcamp/vstrike.py + muster.py).
# Ownership is documented beside every map: (writer | key | perspective | validity | release path).
# All per-member maps are short-lived intentional offers/commitments written ONLY by `fac` for itself; no reader queries another player's private orders.
VS_VIL = 'bcvsv'      # writer: vstrike._emit_vstrike | key: leader faction | perspective: shared strike target V for that leader (public territory + intentional offers) | validity: owner==leader, leader alive, canBeAttacked, live siege or age < VS_STALE_T or fresh VS_GO | release: overwritten on rotation / re-pick or ignored when owner/attackability fails
VS_VIL_T = 'bcvst'    # writer: vstrike._emit_vstrike | key: leader faction | perspective: shared pick / live-siege refresh time for VS_VIL | validity: paired with VS_VIL (VS_STALE_T) | release: overwritten on re-pick / refresh
VS_VIL_N = 'bcvsn'    # writer: vstrike._emit_vstrike | key: leader faction | perspective: f64 count of offering participants when VS_VIL was chosen (lets a newly joining partner re-evaluate arrival windows before any siege or launch) | validity: paired with VS_VIL | release: overwritten on re-pick / refresh
VS_OFFER = ('bcvso', 'bcvsot')  # writer: vstrike._emit_vstrike (fac only) | key: member faction | perspective: intentional public coalition offer (leader, time); humans/vanilla AI never post it | validity: alive member at war with leader and not with reader, age <= VS_FRESH | release: vs_withdraw on exit/release or expires after VS_FRESH
VS_FREE = ('bcvsf', 'bcvsfv', 'bcvsft')  # writer: vstrike.vs_power (fac only) | key: member faction | perspective: free muster power fac could bring to V (potential pooled power; never conflated with gathered/sent/arrived) | validity: revalidated in vs_credit (live owner, war, alive, live VS_MEM, age <= VS_FRESH) | release: vs_withdraw or expires after VS_FRESH
VS_GATH = ('bcvsg', 'bcvsgv', 'bcvsgt')  # faction -> ready power, village, time. vs_launch posts, scheduled_departure refreshes while waiting and consumes on departure.
VS_SENT = ('bcvss', 'bcvssv', 'bcvsst')  # writer: vstrike.vs_held (fac only) | key: member faction | perspective: power of armies actually dispatched toward V (launched ffgo or backing fsv, outside BC_DR_AT, arriving within VS_ARR_T; 0 before launch) | validity: revalidated in vs_credit (age <= VS_FRESH) | release: vs_withdraw / cleared by vs_held when off V or expires after VS_FRESH
VS_ARR = ('bcvsa', 'bcvsav', 'bcvsat')   # writer: vstrike.vs_held (fac only) | key: member faction | perspective: power of armies actually arrived at V (<= BC_DR_AT once launched/backing, else <= BC_AT_RING) | validity: revalidated in vs_credit (age <= VS_FRESH) | release: vs_withdraw / cleared by vs_held when off V or expires after VS_FRESH
VS_WALK = ('bcvsw', 'bcvswt')  # writer: vstrike.vs_walk (fac only) | key: member faction | perspective: longest walk (s) of fac's counted pack armies to V (restarted each pass by bcvswt) | validity: age <= VS_FRESH | release: vs_withdraw or expires after VS_FRESH
VS_DLY = 'bcvsd'      # V -> longest walk at the latest gather test, used only to estimate waiting
VS_GO = 'bcvsgo'      # per village owner: V -> time a strike was agreed, for target rotation and raid holds
VS_JOIN = ('bcvsjv', 'bcvsjo', 'bcvsjl', 'bcvsjd')  # contributor -> village, owner, initiator, scheduled departure
VS_MEM = ('bcvsm', 'bcvsmt')  # writer: vstrike._emit_vstrike (fac only) | key: member faction | perspective: active strike-target commitment (V, pass time), posted first every strike pass (read by vs_credit and vs_yield) | validity: matches V, age <= VS_FRESH | release: vs_withdraw on exit/bounded-wait release or expires after VS_FRESH
VS_WAIT = ('bcvwv', 'bcvwt', 'bcvwpt', 'bcvwpk')  # writer: vstrike.vs_wait_check via muster (fac only) | key: member faction | perspective: private bounded-wait tracker (village, start_t, last_progress_t, peak_gathered_pw) | validity: bound to ffv==be while waiting pre-launch | release: cleared on launch (ffgo) or bounded-wait release
VS_SKIP = ('bcvsk', 'bcvskt')  # writer: vstrike.vs_wait_check via muster (fac only) | key: member faction | perspective: private cooldown skip (village, skip_t) after bounded wait ends without launch so muster reassesses a weaker target | validity: age < VS_SKIP_T | release: expires after VS_SKIP_T or overwritten


def foot_go_age(fb, b, cx, fac, village, t, missing):
    """Age of this member's departure for this village under its current owner, never a partner's launch."""
    df = fb.dyn(fac)
    target = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, FOOT_GO_V), df)
    fb.op('JNull', reg=target, offset=missing)
    fb.op('JNotEq', a=target, b=fb.dyn(village), offset=missing)
    owner = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, FOOT_GO_O), df)
    fb.op('JNotEq', a=owner, b=fb.dyn(b.call('ent.Entity.get_owner', village)), offset=missing)
    age = _age(fb, b, cx, _global_map(fb, b, cx, FOOT_GO), fac, t, missing)
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=missing)
    return age


def foot_depart(fb, b, cx, fac, village, t):
    """Publish only after this member clears the gathering and synchronization gates."""
    df = fb.dyn(fac)
    for key, value in ((FOOT_GO_V, village), (FOOT_GO_O, b.call('ent.Entity.get_owner', village)), (FOOT_GO, t)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, key), df, fb.dyn(value))


def foot_reach(fb, b, cx, fac, no):
    """Jump to `no` unless faction `fac`'s muster last found the base in reach with no foothold to buy (map FOOT_REACH); falls through
    when it did."""
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, FOOT_REACH), fb.dyn(fac))
    fb.op('JNull', reg=v, offset=no)


def foot_cost(fb, b, cx, fac, none):
    """f64 register: the last foothold cost `fac`'s muster priced (map FOOT_COST); jump to `none` when it never priced one."""
    return _map_val(fb, b, cx, _global_map(fb, b, cx, FOOT_COST), fac, none)


def foot_idle_made(fb, b, cx, fac):
    """f64 register: the Authority faction `fac` produced since its foothold began waiting on armies / power (map FOOT_IDLE; age in days
    x net production per day); 0 when it is not waiting or produces none. The wait so far stands for the wait left (a guess): an Annex
    that the stock above the capture's need plus this production pays leaves the need back by the time the armies come, so holding
    Authority against it no longer pays (annex/scoring.py denial reading, which adds the stock above the need)."""
    r = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=r, src=b.const('f64', 0))
    u = _uid('fim')
    age = _age(fb, b, cx, _global_map(fb, b, cx, FOOT_IDLE), fac, b.field(_state(fb, b, cx), 'time'), u)
    prod = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLte', a=prod, b=b.const('f64', 0), offset=u)
    fb.op('Mul', dst=r, a=age, b=prod)
    fb.op('SDiv', dst=r, a=r, b=b.const('f64', DAY))
    fb.label(u)
    return r


def denial_need(fb, b, cx, fac, none):
    """f64 register: the Authority cost of faction `fac`'s fresh denial reading (map DENY within DEN_FRESH); jump to `none`
    when there is no fresh reading. Read-only: only the campaign's muster pass writes the two maps."""
    t = b.field(_state(fb, b, cx), 'time')
    _age_r = _age(fb, b, cx, _global_map(fb, b, cx, DENY), fac, t, none)
    fb.op('JSGt', a=_age_r, b=b.const('f64', DEN_FRESH), offset=none)
    return _map_val(fb, b, cx, _global_map(fb, b, cx, DENY_NEED), fac, none)


def chain_need(fb, b, cx, fac, none):
    """f64 register: the Authority cost of faction `fac`'s fresh chain reading (map CHAIN within DEN_FRESH); jump to `none`
    when there is no fresh reading. Read-only: only the campaign's muster pass writes the two maps. Unlike the denial reading
    it is also posted while the pick is refused on its armies (`footx` why 5), so the Authority that just reached the cost is
    not spent elsewhere before the armies are free."""
    t = b.field(_state(fb, b, cx), 'time')
    _age_r = _age(fb, b, cx, _global_map(fb, b, cx, CHAIN), fac, t, none)
    fb.op('JSGt', a=_age_r, b=b.const('f64', DEN_FRESH), offset=none)
    return _map_val(fb, b, cx, _global_map(fb, b, cx, CHAIN_NEED), fac, none)


def plan_did(fb, b, cx, fac):
    """The id of faction `fac`'s standing victory decision (map V_DID, rules/victory.py) in a new i32 register; 0 while it has
    none. Downstream rows (`pdec`, `chbuy`, `cnact`) carry it as `vd`, so a commitment joins back to the `vdec` row that began it."""
    u = _uid('pdd')
    d = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=d, src=b.const('i32', 0))
    _map_val(fb, b, cx, _global_map(fb, b, cx, V_DID), fac, u, dst=d, typ='i32')
    fb.label(u)
    return d


def plan_level_below(fb, b, cx, fac, level, skip):
    """Jump to `skip` unless faction `fac`'s base-kill plan level (map PLAN_LEVEL) is at least `level` (no level: skip).
    The one level test of sdrop (reserve), opsbrain loadouts (buy score) and slots (drop slot)."""
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=skip)
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JSLt', a=li, b=b.const('i32', level), offset=skip)


def plan_voluntary(fb, b, cx, fac, no):
    """Jump to `no` unless `fac` has an active voluntary/proactive plan (V_PROACT == 1)."""
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_PROACT), fb.dyn(fac))
    fb.op('JNull', reg=pv, offset=no)
    pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=pi, src=pv)
    fb.op('JNotEq', a=pi, b=b.const('i32', 1), offset=no)


def set_prev_front(fb, b, cx, fac, enemy, base, hp, t):
    """Record a bounded remembered front `(enemy, base, hp, t)` for `fac` across army recovery (separate from active claims)."""
    u = _uid('spf')
    fb.op('JNull', reg=enemy, offset=u)
    fb.op('JNull', reg=base, offset=u)
    fb.op('JEq', a=enemy, b=fac, offset=u)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, PREV_TGT), fb.dyn(fac), fb.dyn(enemy))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, PREV_BASE), fb.dyn(fac), fb.dyn(base))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, PREV_HP), fb.dyn(fac), fb.dyn(hp))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, PREV_T), fb.dyn(fac), fb.dyn(t))
    fb.label(u)


def clear_prev_front(fb, b, cx, fac):
    """Clear any remembered front for `fac`."""
    for name in (PREV_TGT, PREV_BASE, PREV_HP, PREV_T):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, name), fb.dyn(fac))


def valid_prev_front(fb, b, cx, st, fac, t, dst_fac, dst_base, dst_hp, missing, ttl=PREV_FRONT_TTL):
    """Read and revalidate `fac`'s remembered front into `(dst_fac, dst_base, dst_hp)` (live HP ratio).
    Clears stale, dead, inactive-base, or explicit-Peace records and jumps to `missing` when none is valid."""
    u = _uid('vpf')
    ptv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, PREV_TGT), fb.dyn(fac))
    fb.op('JNull', reg=ptv, offset=missing)
    pbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, PREV_BASE), fb.dyn(fac))
    fb.op('JNull', reg=pbv, offset=u + 'clr')
    age = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, PREV_T), fac, t, u + 'clr', dst=age)
    fb.op('JSGt', a=age, b=b.const('f64', ttl), offset=u + 'clr')
    ef = b.as_a(ptv, 'ent.Faction', u + 'clr')
    fb.op('JEq', a=ef, b=fac, offset=u + 'clr')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtPeace', st, fac, ef), offset=u + 'clr')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', ef), offset=u + 'clr')
    bs = b.as_a(pbv, 'ent.Structure', u + 'clr')
    be = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=be, src=bs)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', be), offset=u + 'clr')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', bs), offset=u + 'clr')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', be), b=ef, offset=u + 'clr')
    fb.op('Mov', dst=dst_fac, src=ef)
    fb.op('Mov', dst=dst_base, src=be)
    fb.op('Mov', dst=dst_hp, src=b.call('ent.Entity.get_lifeRatio', be))
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'clr')
    clear_prev_front(fb, b, cx, fac)
    fb.op('JAlways', offset=missing)
    fb.label(u + 'ok')


def revalidate_prev_front(fb, b, cx, st, fac, t, ttl=PREV_FRONT_TTL):
    """Clear `fac`'s remembered front when stale, dead, no longer an active Main Base, or at explicit Peace."""
    u = _uid('rpf')
    df = fb.reg(cx.t('ent.Faction'))
    db = fb.reg(cx.t('ent.Entity'))
    dh = fb.reg(cx.t('f64'))
    valid_prev_front(fb, b, cx, st, fac, t, df, db, dh, u, ttl=ttl)
    fb.label(u)


def active_foothold(fb, b, cx, fac, t, no):
    """Return `ent.Entity` register holding `fac`'s active foothold / step capture (`FOOT_ANNEX`, not owned by `fac` yet,
    fresh `FOOT_CLAIM` by `fac` within `FF_CLAIM_T`), else jump to `no`."""
    fv = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=fv)
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, FOOT_ANNEX), fb.dyn(fac))
    fb.op('JNull', reg=v, offset=no)
    fb.op('SafeCast', dst=fv, src=v)
    fb.op('JNull', reg=fv, offset=no)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', fv), offset=no)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', fv), b=fac, offset=no)
    cl = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, FOOT_CLAIM), fb.dyn(fv))
    fb.op('JNull', reg=cl, offset=no)
    fb.op('JNotEq', a=b.cast(cl, 'ent.Faction'), b=fac, offset=no)
    age = _age(fb, b, cx, _global_map(fb, b, cx, FOOT_CLAIM_T), fv, t, no)
    fb.op('JSGte', a=age, b=b.const('f64', FF_CLAIM_T), offset=no)
    return fv


def wave_left(fb, b, cx, army, missing, dst=None):
    """The time `army` left with a wave (map WAVE_LEFT) in an f64 register; jump to `missing` when it never did."""
    return _map_val(fb, b, cx, _global_map(fb, b, cx, WAVE_LEFT), army, missing, dst)


def press_late(fb, b, cx, fac, be, army, no):
    """Fall through when `army` of faction `fac` is released from the base campaign on `be` to the leader's villages; else jump to
    `no`. The campaign's base strike cannot end a hegemony leader's win in time (victory.py `press`, map PRESS_CUT fresh), so what it
    holds past its own due serves nothing: no strike committed, the stack's due on the ring (GO_DUE) passed by BC_PRESS_LATE s, and the
    army is not on the ring (BC_M_R from the base). The go's own gather stays (an army near the base, a marcher: it holds an order the
    press does not take). Same test for the press's hold (pressready `_launch_ready`), its keep (strat `camp` drop) and the dispatch's
    take of a leader-village press (shared `_takeable`): one release, no flip between them (docs/AI-POLICY.md "Victory planner" press)."""
    pc = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, PRESS_CUT), fb.dyn(fac))
    fb.op('JNull', reg=pc, offset=no)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, STRIKE), fb.dyn(be)), offset=no)
    dv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, GO_DUE), fb.dyn(be))
    fb.op('JNull', reg=dv, offset=no)
    due = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=due, src=dv)
    fb.op('Add', dst=due, a=due, b=b.const('f64', BC_PRESS_LATE))
    fb.op('JSLt', a=b.field(_state(fb, b, cx), 'time'), b=due, offset=no)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', army, be), b=b.const('f64', BC_M_R), offset=no)


def _gmap_id(cx, name):
    """Global index of added ObjectMap `name` (registering its global slot without allocating function registers)."""
    if name not in GLOBALS or GLOBALS[name][0]() is not cx.code:
        from crashlink.core import tIndex
        ti = tIndex()
        ti.value = cx.t('haxe.ds.ObjectMap')
        cx.code.global_types.append(ti)
        GLOBALS[name] = (weakref.ref(cx.code), len(cx.code.global_types) - 1)
    return GLOBALS[name][1]


def march_member(fb, b, cx, army, yes, no, be=None, fac=None):
    """Jump to `yes` when `army` is a protected marcher, else to `no` (docs/AI-POLICY.md "March membership"). The record (maps
    MARCH_GO / MARCH_BASE) is bound to the army's faction (`fac`, when given), the exact base (`be`, when given; else the
    recorded one), an active level-2 campaign on that target/base (when victory state is present), and the go: it holds only
    while that base is alive and an active main base, in phase 2 (the go), and its go time is the one the army was admitted in.
    When the owner leaves the level-2 campaign or switches target/base, MARCH_GO / MARCH_BASE are removed immediately so
    abandoned campaigns never permanently lock armies out of claims or Resupply; phase/go transitions leave the record for
    `_march_sweep` (bkcamp/shared.py) to delete and log why."""
    u = _uid('mm')
    inv, chk_cb, chk_go = u + 'inv', u + 'cb', u + 'go'
    get_fn = cx.fn('haxe.ds.ObjectMap.get').findex.value
    rm_fn = cx.fn('haxe.ds.ObjectMap.remove').findex.value
    own_fn = cx.fn('ent.Entity.get_owner').findex.value
    mp = fb.reg(cx.t('haxe.ds.ObjectMap'))
    ad = fb.dyn(army)
    gv, mb, dv = (fb.reg(cx.t('dyn')) for _ in range(3))
    g_mg, g_mb = _gmap_id(cx, MARCH_GO), _gmap_id(cx, MARCH_BASE)
    fb.op('GetGlobal', dst=mp, **{'global': g_mg})
    fb.op('JNull', reg=mp, offset=no)
    fb.op('Call2', dst=gv, fun=get_fn, arg0=mp, arg1=ad)
    fb.op('JNull', reg=gv, offset=no)
    fb.op('GetGlobal', dst=mp, **{'global': g_mb})
    fb.op('JNull', reg=mp, offset=no)
    fb.op('Call2', dst=mb, fun=get_fn, arg0=mp, arg1=ad)
    fb.op('JNull', reg=mb, offset=no)
    # a base that died (the kill, or the faction's elimination: `Structure.die`, state Dead) ends the march with no campaign pass to
    # say so: nobody runs the base's phase again, so its phase and go record would hold the army as a marcher for the rest of the match
    mbs = fb.reg(cx.t('ent.Structure'))
    mbe = fb.reg(cx.t('ent.Entity'))
    b1 = fb.reg(cx.t('bool'))
    fb.op('SafeCast', dst=mbs, src=mb)
    fb.op('Mov', dst=mbe, src=mbs)
    fb.op('Call1', dst=b1, fun=cx.fn('ent.Entity.isDead').findex.value, arg0=mbe)
    fb.op('JTrue', cond=b1, offset=no)
    fb.op('Call1', dst=b1, fun=cx.fn('ent.Structure.get_isActiveMainBase').findex.value, arg0=mbs)
    fb.op('JFalse', cond=b1, offset=no)
    if be is not None:
        fb.op('JNotEq', a=mb, b=fb.dyn(be), offset=no)
    own = fb.reg(cx.t('ent.Faction'))
    pi = fb.reg(cx.t('i32'))
    c2 = b.const('i32', 2)
    fb.op('Call1', dst=own, fun=own_fn, arg0=army)
    if fac is not None:
        fb.op('JNotEq', a=own, b=fac, offset=no)
    fb.op('JNull', reg=own, offset=chk_go)
    # Campaign membership check: when victory state (`PLAN_LEVEL`) is present for `own`, verify it is still in an active
    # level-2 campaign targeting `mb`'s owner (and `CAMP_BASE`, when present, still matches `mb`). Leaving or switching
    # campaigns removes MARCH_GO / MARCH_BASE immediately so abandoned marches never permanently lock units.
    od = fb.dyn(own)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, PLAN_LEVEL)})
    fb.op('JNull', reg=mp, offset=chk_cb)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=od)
    fb.op('JNull', reg=dv, offset=chk_cb)
    fb.op('SafeCast', dst=pi, src=dv)
    fb.op('JSLt', a=pi, b=c2, offset=inv)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, V_TGT)})
    fb.op('JNull', reg=mp, offset=inv)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=od)
    fb.op('JNull', reg=dv, offset=inv)
    f1, f2 = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    fb.op('SafeCast', dst=f1, src=dv)
    fb.op('Call1', dst=f2, fun=own_fn, arg0=mbe)
    fb.op('JNull', reg=f2, offset=inv)
    fb.op('JNotEq', a=f1, b=f2, offset=inv)
    fb.label(chk_cb)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, CAMP_BASE)})
    fb.op('JNull', reg=mp, offset=chk_go)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=od)
    fb.op('JNull', reg=dv, offset=chk_go)
    fb.op('JNotEq', a=dv, b=mb, offset=inv)
    fb.label(chk_go)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, GO)})
    fb.op('JNull', reg=mp, offset=no)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=mb)
    fb.op('JNull', reg=dv, offset=no)
    gq, cq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gq, src=gv)
    fb.op('SafeCast', dst=cq, src=dv)
    fb.op('JNotEq', a=gq, b=cq, offset=no)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, PHASE)})
    fb.op('JNull', reg=mp, offset=no)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=mb)
    fb.op('JNull', reg=dv, offset=no)
    fb.op('SafeCast', dst=pi, src=dv)
    fb.op('JNotEq', a=pi, b=c2, offset=no)
    fb.op('JAlways', offset=yes)
    fb.label(inv)
    fb.op('GetGlobal', dst=mp, **{'global': g_mg})
    fb.op('Call2', dst=b1, fun=rm_fn, arg0=mp, arg1=ad)
    fb.op('GetGlobal', dst=mp, **{'global': g_mb})
    fb.op('Call2', dst=b1, fun=rm_fn, arg0=mp, arg1=ad)
    fb.op('JAlways', offset=no)


def march_admit(fb, b, cx, helpers, army, fac, be):
    """Admit `army` to faction `fac`'s march on base `be` in the base's current go: the accepted departure (go.py's approach
    Move, raze.py's wave sends) or an explicit admission of an army already standing in the strike. Idempotent (a member of this
    base and go is only renewed, no row); a new row `bcmem` act admit (f, a, tgt, go) per army and go. Nothing without a go.
    The record the army lost in this go (MARCH_OUT) is gated by the caller (shared `_march_admit`) and cleared here."""
    u = _uid('mad')
    cur = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, GO), fb.dyn(be))
    fb.op('JNull', reg=cur, offset=u + 'd')
    gq, oq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gq, src=cur)
    mg, mbm = _global_map(fb, b, cx, MARCH_GO), _global_map(fb, b, cx, MARCH_BASE)
    ov = b.call('haxe.ds.ObjectMap.get', mg, fb.dyn(army))
    fb.op('JNull', reg=ov, offset=u + 'n')
    ob = b.call('haxe.ds.ObjectMap.get', mbm, fb.dyn(army))
    fb.op('JNull', reg=ob, offset=u + 'n')
    fb.op('JNotEq', a=ob, b=fb.dyn(be), offset=u + 'n')
    fb.op('SafeCast', dst=oq, src=ov)
    fb.op('JEq', a=oq, b=gq, offset=u + 'd')
    fb.label(u + 'n')
    b.call('haxe.ds.ObjectMap.set', mg, fb.dyn(army), fb.dyn(gq))
    b.call('haxe.ds.ObjectMap.set', mbm, fb.dyn(army), fb.dyn(be))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, MARCH_OUT), fb.dyn(army))
    g = fb.try_()
    _log_ev(fb, b, cx, helpers, 'bcmem', [('f', fb.get(fac, 'kind')), ('a', army), ('tf', tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('go', gq), ('act', 'admit'), ('why', 'dispatch')])
    fb.end_try(g)
    fb.label(u + 'd')


def march_release(fb, b, cx, helpers, army, act, why):
    """End `army`'s membership (nothing when it has none) and remember the go it lost it in (MARCH_OUT: the rejoin gate). `act`:
    'release' when the campaign ends it (the go is over, the target invalid, peace) or 'loss' when another owner took the army
    (a worm flee, a rotation / emergency hold, the fight retreat, a higher claim, a dying or starving army, a refused send);
    `why` the reason. Each is a str or a String register. One row `bcmem` (f, a, tgt = the base it marched on, go, act, why)."""
    u = _uid('mrl')
    mg, mbm = _global_map(fb, b, cx, MARCH_GO), _global_map(fb, b, cx, MARCH_BASE)
    gv = b.call('haxe.ds.ObjectMap.get', mg, fb.dyn(army))
    fb.op('JNull', reg=gv, offset=u + 'd')
    mb = b.call('haxe.ds.ObjectMap.get', mbm, fb.dyn(army))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, MARCH_OUT), fb.dyn(army), gv)
    b.call('haxe.ds.ObjectMap.remove', mg, fb.dyn(army))
    b.call('haxe.ds.ObjectMap.remove', mbm, fb.dyn(army))
    g = fb.try_()
    gq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gq, src=gv)
    be = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=be, src=b.cast(mb, 'ent.Entity'))
    _log_ev(fb, b, cx, helpers, 'bcmem', [('f', fb.get(b.call('ent.Entity.get_owner', army), 'kind')), ('a', army),
                                          ('tf', tgt_kind(fb, b, cx, be)), ('tgt', be), ('go', gq), ('act', act), ('why', why)])
    fb.end_try(g)
    fb.label(u + 'd')


def own_base_sample(fb, b, cx, fac, t):
    """Sample every active main base of faction `fac` once per member pass (`fac.mainBases`, including Corrino's 2nd/3rd
    deployed `ImpBase`s, with `get_mainBase` fallback when absent/empty; no regen counts while shot: REVERSING "Base
    regen window"). While a base's life ratio drops, its rate is the loss since the drop began over the time since
    (maps OWN_* keyed per base); a sample that does not drop ends the loss and clears the rate."""
    u = _uid('obs')
    hpl, hpt, hp0, t0, rate = (_global_map(fb, b, cx, n) for n in (OWN_HPL, OWN_HPT, OWN_HP0, OWN_T0, OWN_RATE))
    me = fb.reg(cx.t('ent.Entity'))
    lq, tq, dq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    mbs = b.field(fac, 'mainBases')
    k, seen = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=seen, src=b.const('i32', 0))
    fb.op('JNull', reg=mbs, offset=u + 'fb')
    b.loop_head(u + 'lp')
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=u + 'fb')
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ms, offset=u + 'lp')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms), offset=u + 'lp')
    fb.op('Mov', dst=me, src=ms)
    fb.op('Incr', dst=seen)
    fb.op('JAlways', offset=u + 'do')
    fb.label(u + 'fb')
    fb.op('JSGt', a=seen, b=b.const('i32', 0), offset=u + 'd')
    mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb, offset=u + 'd')
    fb.op('Mov', dst=me, src=mb)
    fb.op('Mov', dst=seen, src=b.const('i32', -1))
    fb.label(u + 'do')
    hp = b.call('ent.Entity.get_lifeRatio', me)
    lv = b.call('haxe.ds.ObjectMap.get', hpl, fb.dyn(me))
    fb.op('JNull', reg=lv, offset=u + 'set')
    fb.op('SafeCast', dst=lq, src=lv)
    fb.op('JSLt', a=hp, b=lq, offset=u + 'drop')
    for m in (hp0, t0, rate):  # not dropping: the loss ended
        b.call('haxe.ds.ObjectMap.remove', m, fb.dyn(me))
    fb.op('JAlways', offset=u + 'set')
    fb.label(u + 'drop')
    tv = b.call('haxe.ds.ObjectMap.get', t0, fb.dyn(me))
    fb.op('JNotNull', reg=tv, offset=u + 'has')
    b.call('haxe.ds.ObjectMap.set', hp0, fb.dyn(me), fb.dyn(lq))  # it began at the previous sample
    b.call('haxe.ds.ObjectMap.set', t0, fb.dyn(me), b.call('haxe.ds.ObjectMap.get', hpt, fb.dyn(me)))
    fb.label(u + 'has')
    _age(fb, b, cx, t0, me, t, u + 'set', dst=tq)  # time since the loss began
    fb.op('JSLte', a=tq, b=b.const('f64', 0), offset=u + 'set')
    fb.op('Mov', dst=dq, src=_map_val(fb, b, cx, hp0, me, u + 'set'))
    fb.op('Sub', dst=dq, a=dq, b=hp)
    fb.op('SDiv', dst=dq, a=dq, b=tq)
    b.call('haxe.ds.ObjectMap.set', rate, fb.dyn(me), fb.dyn(dq))
    fb.label(u + 'set')
    b.call('haxe.ds.ObjectMap.set', hpl, fb.dyn(me), fb.dyn(hp))
    b.call('haxe.ds.ObjectMap.set', hpt, fb.dyn(me), fb.dyn(t))
    fb.op('JSLt', a=seen, b=b.const('i32', 0), offset=u + 'd')
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'd')


def home_deadline(fb, b, cx, me, t, unknown):
    """Seconds until this base falls at its recent damage rate. Use the life left at decision time."""
    rate, fall, age = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', me), offset=unknown)
    fb.op('JSLte', a=b.field(me, 'lifeLostInCombat'), b=b.const('f64', 0), offset=unknown)
    _map_val(fb, b, cx, _global_map(fb, b, cx, OWN_RATE), me, unknown, dst=rate)
    fb.op('JSLte', a=rate, b=b.const('f64', 0), offset=unknown)
    _age(fb, b, cx, _global_map(fb, b, cx, OWN_HPT), me, t, unknown, dst=age)
    fb.op('JSGt', a=age, b=b.const('f64', CLAIM_TTL), offset=unknown)
    fb.op('SDiv', dst=fall, a=b.call('ent.Entity.get_lifeRatio', me), b=rate)
    return fall


def home_late(fb, b, cx, helpers, army, fac, mb, t, late):
    """Keep the marcher on attack if even the Defense order's walk or shuttle arrives too late."""
    u = _uid('hlt')
    me = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=me, src=mb)
    fall = home_deadline(fb, b, cx, me, t, u + 'ok')
    home = fb.reg(cx.t('f64'))
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=army)
    fb.op('Call3', dst=home, fun=helpers['eta'], arg0=fac, arg1=ae, arg2=me)
    fb.op('JSLte', a=home, b=fall, offset=u + 'ok')
    _throttle(fb, b, cx, 'bcmhl', army, 10, late)
    _log_ev(fb, b, cx, helpers, 'bcmem', [('f', fb.get(fac, 'kind')), ('a', army), ('tf', tgt_kind(fb, b, cx, me)), ('tgt', me),
                                          ('act', 'keep'), ('why', 'late'), ('home', home), ('fall', fall)])
    fb.op('JAlways', offset=late)
    fb.label(u + 'ok')


def base_raiders_only(fb, b, cx, helpers, fac, mb, local_only, done):
    """Classify one alarm per pick. Faction assaults, takeovers and active damage can recall the field army."""
    u = _uid('brd')
    fb.op('JNull', reg=fac, offset=done)
    fb.op('JNull', reg=mb, offset=done)
    sg = b.field(mb, 'siege')
    fb.op('JNull', reg=sg, offset=u + 't')
    fb.op('JNotNull', reg=b.field(sg, 'besiegingFaction'), offset=done)
    fb.op('JNotNull', reg=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), offset=done)
    fb.label(u + 't')
    me = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=me, src=mb)
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', me), offset=u + 'scan')
    fb.op('JSGt', a=b.field(me, 'lifeLostInCombat'), b=b.const('f64', 0), offset=done)
    fb.label(u + 'scan')
    from rules.defend import _renegades_at
    _renegades_at(fb, b, cx, me, done)
    th = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=th, fun=helpers['faction_threat'], arg0=fac, arg1=me, arg2=b.const('f64', LOCAL))
    fb.op('JSGt', a=th, b=b.const('f64', 0), offset=done)
    fb.op('Bool', dst=local_only, value=True)


# ---- own base under real or imminent attack (own_base_siege)
SIEGE_NEAR_R = LOCAL      # units: the threat radius around a target; at-war armies seen within it of the base, 17% of 52 sampled minutes of killplan
                          # 20261218-100309 (`aw` rows), 70% at 370 and all 52 at 720 (a build's walk, 4 days x CONTEST_SPD: always on, as the campaign leg was)
SIEGE_READ_T = 5          # s: the threat reading's age (a loop over every army; the predicate runs per building pair)


def base_under_pressure(fb, b, cx, helpers, fac, me, yes, no):
    """The two own_base_siege tests scoped to the structure receiving this order."""
    zero, door = b.const('f64', 0), _uid('mbdoor')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', me), offset=door)
    fb.op('JSGt', a=b.field(me, 'lifeLostInCombat'), b=zero, offset=yes)
    fb.label(door)
    threat, ratio = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Call3', dst=threat, fun=helpers['threat'], arg0=fac, arg1=me, arg2=b.const('f64', SIEGE_NEAR_R))
    fb.op('JSLte', a=threat, b=zero, offset=no)
    units, attack = fb.reg(cx.t('hl.types.ArrayObj')), fb.reg(cx.t('bool'))
    fb.op('Null', dst=units)
    fb.op('Bool', dst=attack, value=False)
    fb.op('CallN', dst=ratio, fun=helpers['forecast'], args=[fac, me, b.const('f64', DEF_FC_T), attack, units])
    fb.op('JSLt', a=ratio, b=_ratio(fb, b, DEF_GATE), offset=yes)
    fb.op('JAlways', offset=no)


def own_base_siege(fb, b, cx, fac, yes):
    """Jump to `yes` when faction `fac`'s own main base is under real or imminent attack, else fall through (the one
    predicate of "the base needs its fighting power first"; AI-POLICY "Base siege spending"): (1) the base is in a fight
    (`Entity.isFighting`: combat infos) and has lost life in THIS combat (`Entity.lifeLostInCombat > 0`, reset to 0 by
    `startCombat`/`endCombat` and incremented by `set_life` on damage while fighting; reading `lifeRatio < 1` instead
    fired permanently after any earlier scratch because a main base never heals outside `SpacingGuildRessources`, so
    firing its own missiles at adjacent-village oppression rebels triggered `own_base_siege`, vetoed economy/CHOAM and
    launched prio-10 Defenses in both 20261219 normal matches), or (2) enemy armies are at the door: the fog-of-war threat
    reading (`aimod_threat`: at-war armies, or raiders aimed at `fac`, seen or remembered within SIEGE_NEAR_R = LOCAL of
    the base, plus movers that arrive within HORIZON s of that ring) is above 0 and our defense forecast at the base is
    below DEF_GATE. A campaign that is only planned or mustering far away is neither (it held a leader's whole economy shut
    for 2000 s with no army near: killplan 20261218-100309, the e2cc238 campaign-live leg). Reads engine state and
    sightings only, never the `own_base_sample` rate maps (written by a campaign member's sweep); leg 2 is read per
    faction every SIEGE_READ_T s (maps `sgnt` / `sgnv`). Row `sgnear` (f, th) per base per 30 s when only leg 2 holds.
    Checks every active main base in `fac.mainBases` (including Corrino's 2nd/3rd deployed `ImpBase`s, with
    `get_mainBase` fallback when absent/empty)."""
    u = _uid('obg')
    helpers = cx.helpers
    me = fb.reg(cx.t('ent.Entity'))
    mbs = b.field(fac, 'mainBases')
    k, seen = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=seen, src=b.const('i32', 0))
    fb.op('JNull', reg=mbs, offset=u + 'f1')
    b.loop_head(u + 'l1')
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=u + 'f1')
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ms, offset=u + 'l1')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms), offset=u + 'l1')
    fb.op('Mov', dst=me, src=ms)
    fb.op('Incr', dst=seen)
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', me), offset=u + 'l1')
    fb.op('JSGt', a=b.field(me, 'lifeLostInCombat'), b=b.const('f64', 0), offset=yes)
    fb.op('JAlways', offset=u + 'l1')
    fb.label(u + 'f1')
    fb.op('JSGt', a=seen, b=b.const('i32', 0), offset=u + 'c')
    mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb, offset=u + 'n')
    fb.op('Mov', dst=me, src=mb)
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', me), offset=u + 'c')
    fb.op('JSGt', a=b.field(me, 'lifeLostInCombat'), b=b.const('f64', 0), offset=yes)
    fb.label(u + 'c')
    t = b.field(_state(fb, b, cx), 'time')
    tm, vm = _global_map(fb, b, cx, 'sgnt'), _global_map(fb, b, cx, 'sgnv')
    th, mth, age = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _age(fb, b, cx, tm, fac, t, u + 'rd', dst=age)
    fb.op('JSGte', a=age, b=b.const('f64', SIEGE_READ_T), offset=u + 'rd')
    _map_val(fb, b, cx, vm, fac, u + 'rd', dst=mth)
    fb.op('JAlways', offset=u + 't')
    fb.label(u + 'rd')
    fb.op('Mov', dst=mth, src=b.const('f64', 0))
    fc, thr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    nul, atk = fb.reg(cx.t('hl.types.ArrayObj')), fb.reg(cx.t('bool'))
    fb.op('Null', dst=nul)
    fb.op('Bool', dst=atk, value=False)
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=seen, src=b.const('i32', 0))
    fb.op('JNull', reg=mbs, offset=u + 'f2')
    b.loop_head(u + 'l2')
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=u + 'f2')
    ms2 = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ms2, offset=u + 'l2')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms2), offset=u + 'l2')
    fb.op('Mov', dst=me, src=ms2)
    fb.op('Incr', dst=seen)
    fb.op('JAlways', offset=u + 'ck')
    fb.label(u + 'f2')
    fb.op('JSGt', a=seen, b=b.const('i32', 0), offset=u + 'sv')
    mb2 = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb2, offset=u + 'sv')
    fb.op('Mov', dst=me, src=mb2)
    fb.op('Mov', dst=seen, src=b.const('i32', -1))
    fb.label(u + 'ck')
    fb.op('Call3', dst=th, fun=helpers['threat'], arg0=fac, arg1=me, arg2=b.const('f64', SIEGE_NEAR_R))
    # a passing raid is not a siege: the forecast at the base (the Defense gate's measure, DEF_GATE over DEF_FC_T) must say our side
    # does not hold against what can be there; a base that holds spends as usual (killplan 20261218-112940: Smugglers' g437-470 raid
    # and 83066 at the door held its Refinery off until g613). Row `sgfc` (f, th, fc) per base per 30 s when the reading was > 0
    fb.op('JSLte', a=th, b=b.const('f64', 0), offset=u + 'nx')
    fb.op('Mov', dst=thr, src=th)
    fb.op('CallN', dst=fc, fun=helpers['forecast'], args=[fac, me, b.const('f64', DEF_FC_T), atk, nul])
    _throttle(fb, b, cx, 'sgfr', me, 30, u + 'fy')
    _log_ev(fb, b, cx, helpers, 'sgfc', [('f', fb.get(fac, 'kind')), ('th', thr), ('fc', fc)])
    fb.label(u + 'fy')
    fb.op('JSGte', a=fc, b=_ratio(fb, b, DEF_GATE), offset=u + 'nx')
    fb.op('JSLte', a=th, b=mth, offset=u + 'sg')
    fb.op('Mov', dst=mth, src=th)
    fb.label(u + 'sg')
    _throttle(fb, b, cx, 'sgnr', me, 30, u + 'nx')
    _log_ev(fb, b, cx, helpers, 'sgnear', [('f', fb.get(fac, 'kind')), ('th', th)])
    fb.label(u + 'nx')
    fb.op('JSLt', a=seen, b=b.const('i32', 0), offset=u + 'sv')
    fb.op('JAlways', offset=u + 'l2')
    fb.label(u + 'sv')
    b.call('haxe.ds.ObjectMap.set', tm, fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', vm, fb.dyn(fac), fb.dyn(mth))
    fb.label(u + 't')
    fb.op('JSLte', a=mth, b=b.const('f64', 0), offset=u + 'n')
    fb.op('JAlways', offset=yes)
    fb.label(u + 'n')


def shared_defense(fb, b, cx, fac, missing, dst=None):
    """The shared (trimmed) defense reading D faction `fac`'s last pass used (map D_SHARED)."""
    return _map_val(fb, b, cx, _global_map(fb, b, cx, D_SHARED), fac, missing, dst)



def camp_base(fb, b, cx, fac, ld, no, bind=False):
    """The exact base faction `fac`'s campaign against leader `ld` (a Faction register; from common `_bk_target`) is about,
    in an Entity register; jump to `no` when `ld` has no main base. The base the faction is bound to (map CAMP_BASE) holds while
    it is still one of `ld`'s active main bases (a Corrino base that fell is not the next one's campaign: the next pass takes
    `ld`'s main base); otherwise `ld`'s main base. `bind` (the campaign's own pass): writes the binding, and on a different
    base counts the generation (CAMP_GEN) and drops the faction's own wave state of the old one (REBIND_RESET). A reader
    (rotate, strike, ...) binds nothing."""
    u = _uid('cpb')
    cbm = _global_map(fb, b, cx, CAMP_BASE)
    be = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=be)
    ov = b.call('haxe.ds.ObjectMap.get', cbm, fb.dyn(fac))
    fb.op('JNull', reg=ov, offset=u + 'f')
    cand = b.cast(ov, 'ent.Entity')
    mbs = b.field(ld, 'mainBases')
    fb.op('JNull', reg=mbs, offset=u + 'f')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=u + 'f')
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ms, offset=u + 'l')
    me = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=me, src=ms)
    fb.op('JNotEq', a=me, b=cand, offset=u + 'l')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms), offset=u + 'l')
    fb.op('Mov', dst=be, src=cand)
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'f')
    mb = b.call('ent.Faction.get_mainBase', ld)
    fb.op('JNull', reg=mb, offset=no)
    fb.op('Mov', dst=be, src=mb)
    if bind:
        ov2 = b.call('haxe.ds.ObjectMap.get', cbm, fb.dyn(fac))
        fb.op('JNull', reg=ov2, offset=u + 'n')
        fb.op('JEq', a=ov2, b=fb.dyn(be), offset=u + 'd')  # the same base re-resolved: no new generation
        fb.label(u + 'n')
        b.call('haxe.ds.ObjectMap.set', cbm, fb.dyn(fac), fb.dyn(be))
        g = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=g, src=b.const('f64', 0))
        gm = _global_map(fb, b, cx, CAMP_GEN)
        gv = b.call('haxe.ds.ObjectMap.get', gm, fb.dyn(fac))
        fb.op('JNull', reg=gv, offset=u + 'g')
        fb.op('SafeCast', dst=g, src=gv)
        fb.label(u + 'g')
        fb.op('Add', dst=g, a=g, b=b.const('f64', 1))
        b.call('haxe.ds.ObjectMap.set', gm, fb.dyn(fac), fb.dyn(g))
        fac_d = fb.dyn(fac)
        rm_mp = fb.reg(cx.t('haxe.ds.ObjectMap'))
        rm_ok = fb.reg(cx.t('bool'))
        rm_fn = cx.fn('haxe.ds.ObjectMap.remove').findex.value
        for name in REBIND_RESET:
            sk = _uid('rbr')
            fb.op('GetGlobal', dst=rm_mp, **{'global': _gmap_id(cx, name)})
            fb.op('JNull', reg=rm_mp, offset=sk)
            fb.op('Call2', dst=rm_ok, fun=rm_fn, arg0=rm_mp, arg1=fac_d)
            fb.label(sk)
    fb.label(u + 'd')
    return be


def tgt_kind(fb, b, cx, be):
    """The kind of the faction that owns base `be` (an Entity register: the campaign's bound base) in a new Dyn register,
    the `tf` of every `bcamp` row (whose base the campaign is against: the leader of the `vplan` / `bkill` rows). A public
    fact (the structure's owner); '-' when `be` is null or has no owner."""
    u = _uid('tfk')
    k = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=k)
    fb.op('JNull', reg=be, offset=u + 'n')
    tk = fb.get(b.call('ent.Entity.get_owner', be), 'kind')
    fb.op('Mov', dst=k, src=tk)
    fb.op('JNotNull', reg=k, offset=u + 'd')
    fb.label(u + 'n')
    fb.op('Mov', dst=k, src=fb.dyn(fb.string('-')))
    fb.label(u + 'd')
    fb.dyn_static[k] = fb.dyn_static.get(tk)
    return k


def camp_gen(fb, b, cx, fac):
    """Faction `fac`'s campaign generation (map CAMP_GEN) in an f64 register; 0 before its first binding."""
    g = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=g, src=b.const('f64', 0))
    gv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CAMP_GEN), fb.dyn(fac))
    u = _uid('cpg')
    fb.op('JNull', reg=gv, offset=u)
    fb.op('SafeCast', dst=g, src=gv)
    fb.label(u)
    return g


def same_base(fb, b, cx, key, be, no):
    """Jump to `no` unless the faction behind `key` (a Dynamic register: `fb.dyn(faction)`, or a State.factions element read
    with getDyn) is bound to base `be` (map CAMP_BASE): the test before another member's shared reading, post or sum is used
    (the same target base; its post's freshness is its own map's)."""
    cv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CAMP_BASE), key)
    fb.op('JNotEq', a=cv, b=fb.dyn(be), offset=no)


def live_attacker(fb, b, st, faction, leader, no):
    """Public eligibility for a contribution against leader, independent of the observer's alliances."""
    fb.op('JNull', reg=faction, offset=no)
    fb.op('JEq', a=faction, b=leader, offset=no)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', faction), offset=no)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, faction, leader), offset=no)


def wave_member(fb, b, cx, st, key, be, no):
    """Shared wave decisions can include mutual rivals, but only while both fight this base's owner."""
    same_base(fb, b, cx, key, be, no)
    leader = b.call('ent.Entity.get_owner', be)
    fb.op('JNull', reg=leader, offset=no)
    faction = b.cast(key, 'ent.Faction')
    live_attacker(fb, b, st, faction, leader, no)
    return faction


def post_time(fb, b, key, be_dyn, base_map, time_map, now, dst, no, since=None):
    """Read a timestamp for this exact base, optionally restricted to the current wave."""
    base = b.call('haxe.ds.ObjectMap.get', base_map, key)
    fb.op('JNotEq', a=base, b=be_dyn, offset=no)
    stamp = b.call('haxe.ds.ObjectMap.get', time_map, key)
    fb.op('JNull', reg=stamp, offset=no)
    fb.op('SafeCast', dst=dst, src=stamp)
    fb.op('JSGt', a=dst, b=now, offset=no)
    if since is not None:
        fb.op('JSLt', a=dst, b=since, offset=no)


def power_post(fb, b, key, be_dyn, base_map, time_map, now, max_age, age, no, since=None):
    """Read the age of a fresh power report. Regroup can read readiness across wave boundaries."""
    post_time(fb, b, key, be_dyn, base_map, time_map, now, age, no, since)
    fb.op('Sub', dst=age, a=now, b=age)
    fb.op('JSGt', a=age, b=b.const('f64', max_age), offset=no)


# ---- the campaign's reach map and the anvil (docs/AI-POLICY.md "Campaign reach", "Anvil"). Posted by bkcamp/phase.py every pass of a
# member at level 2 (via `write_reach`); read by victory.py / vstrike.py (via `read_reach`) and phase.py (anvil). Per faction, stamped
# with exact bound base (`REACH_BASE`) and generation (`REACH_GEN`), cleared on rebind (`REBIND_RESET`), and validated on every read.
REACH = 'bcrr'         # faction -> Pm / (entry bar x Da): the share of the muster's entry bar the reachable power meets (>= 1: met)
REACH_T = 'bcrrt'      # faction -> when REACH was posted (a post older than REACH_FRESH s is no reading)
REACH_S = 'bcrrs'      # faction -> since when REACH has read under 1 with the campaign in attrition (removed when met or past phase 0)
REACH_ZERO_S = 'bcrrz' # faction -> since when REACH has read <= 0 continuously in attrition without active home defense
REACH_BASE = 'bcrrb'   # faction -> exact bound base entity REACH / REACH_T / REACH_S / REACH_ZERO_S were posted for
REACH_GEN = 'bcrrg'    # faction -> CAMP_GEN at the time REACH / REACH_T / REACH_S / REACH_ZERO_S were posted
REACH_FRESH = 60       # s: a reach post counts this long (the campaign pass runs every BC_T)
WIN_NL = 'bcwnl'       # faction -> the leader's armies within its home radius at the last pass (bkcamp/member.py posts it with the window)


def reach_valid(fb, b, cx, fac, be, t, unknown, max_age=REACH_FRESH):
    """Fall through when faction `fac` has a fresh campaign reach post (`REACH_T` within `max_age` s) matching both
    exact bound base `be` (`CAMP_BASE == be` and `REACH_BASE == be`, non-null) and current campaign generation
    (`REACH_GEN == CAMP_GEN`, both present); jump to `unknown` otherwise (missing, stale, unbound, or different
    base/generation — no post means unknown)."""
    fb.op('JNull', reg=be, offset=unknown)
    fac_d, be_d = fb.dyn(fac), fb.dyn(be)
    get_fn = cx.fn('haxe.ds.ObjectMap.get').findex.value
    mp = fb.reg(cx.t('haxe.ds.ObjectMap'))
    dv = fb.reg(cx.t('dyn'))
    q1, q2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, REACH_T)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('SafeCast', dst=q1, src=dv)
    fb.op('Sub', dst=q1, a=t, b=q1)
    fb.op('JSLt', a=q1, b=b.const('f64', 0), offset=unknown)
    fb.op('JSGt', a=q1, b=b.const('f64', max_age), offset=unknown)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, CAMP_BASE)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('JNotEq', a=dv, b=be_d, offset=unknown)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, REACH_BASE)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('JNotEq', a=dv, b=be_d, offset=unknown)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, CAMP_GEN)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('SafeCast', dst=q1, src=dv)
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, REACH_GEN)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('SafeCast', dst=q2, src=dv)
    fb.op('JNotEq', a=q2, b=q1, offset=unknown)


def read_reach(fb, b, cx, fac, be, t, unknown, dst=None, max_age=REACH_FRESH):
    """Read faction `fac`'s validated campaign reach (`REACH`, f64) for exact base `be` at time `t` into `dst`
    (or a new f64 register). Validates freshness (`REACH_T` within `max_age` s), exact bound/posted base
    (`CAMP_BASE == be` and `REACH_BASE == be`), and current generation (`REACH_GEN == CAMP_GEN`); jumps to `unknown`
    without modifying `dst` when absent, stale, unbound, or mismatched (no post means unknown)."""
    reach_valid(fb, b, cx, fac, be, t, unknown, max_age=max_age)
    r = dst if dst is not None else fb.reg(cx.t('f64'))
    mp = fb.reg(cx.t('haxe.ds.ObjectMap'))
    dv = fb.reg(cx.t('dyn'))
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, REACH)})
    fb.op('JNull', reg=mp, offset=unknown)
    fb.op('Call2', dst=dv, fun=cx.fn('haxe.ds.ObjectMap.get').findex.value, arg0=mp, arg1=fb.dyn(fac))
    fb.op('JNull', reg=dv, offset=unknown)
    fb.op('SafeCast', dst=r, src=dv)
    return r


def build_home_defending(cx):
    """aimod_home_defending(fac: ent.Faction) -> bool: True when `fac` has an active home-defense rally (`rly[fac]`)
    or any live `Defense` AIOrder holding >= 1 unit (covers `FLUX_BDEF` home-defense dips). Cached per image."""
    fid = cx.__dict__.get('_bks_hdef_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(0)), offset='yes')
    ctl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctl, offset='end')
    aio = b.field(ctl, 'aiOrders')
    fb.op('JNull', reg=aio, offset='end')
    ords = b.field(aio, 'orders')
    fb.op('JNull', reg=ords, offset='end')
    k, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head('lp')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='end')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', 'lp')
    ot = b.field(o, 'type')
    fb.op('JNull', reg=ot, offset='lp')
    fb.op('EnumIndex', dst=ix, value=ot)
    fb.op('JNotEq', a=ix, b=b.const('i32', DEFENSE), offset='lp')
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset='lp')
    fb.op('JSLte', a=b.field(ou, 'length'), b=b.const('i32', 0), offset='lp')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_bks_hdef_fid'] = fid
    return fid


def write_reach(fb, b, cx, fac, be, t, ph, reach_val):
    """Post faction `fac`'s campaign reach `reach_val` (f64) for bound base `be` at time `t` and phase `ph` (i32),
    stamping `REACH`, `REACH_T`, `REACH_BASE = be`, and `REACH_GEN = CAMP_GEN[fac]`. Maintains `REACH_S` (start of
    continuous attrition shortfall under 1) and `REACH_ZERO_S` (start of continuous true zero-reach `<= 0` in phase 0
    while not actively defending home via `rly` / live `Defense` orders); cleared on any gap, base/gen change, phase != 0,
    or positive reach. Skips posting when `be` is null or `CAMP_GEN[fac]` is absent (unbound)."""
    u = _uid('wrc')
    fb.op('JNull', reg=be, offset=u + 'd')
    fac_d, be_d, t_d = fb.dyn(fac), fb.dyn(be), fb.dyn(t)
    get_fn = cx.fn('haxe.ds.ObjectMap.get').findex.value
    rm_fn = cx.fn('haxe.ds.ObjectMap.remove').findex.value
    mp = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('GetGlobal', dst=mp, **{'global': _gmap_id(cx, CAMP_GEN)})
    fb.op('JNull', reg=mp, offset=u + 'd')
    gen_d = fb.reg(cx.t('dyn'))
    fb.op('Call2', dst=gen_d, fun=get_fn, arg0=mp, arg1=fac_d)
    fb.op('JNull', reg=gen_d, offset=u + 'd')
    rrs = _global_map(fb, b, cx, REACH_S)
    rrz = _global_map(fb, b, cx, REACH_ZERO_S)
    rm_ok = fb.reg(cx.t('bool'))
    # Keep REACH_S / REACH_ZERO_S only when the previous post is fresh and for this exact bound (be, gen)
    reach_valid(fb, b, cx, fac_d, be_d, t, u + 'gp')
    fb.op('JAlways', offset=u + 'gk')
    fb.label(u + 'gp')
    fb.op('Call2', dst=rm_ok, fun=rm_fn, arg0=rrs, arg1=fac_d)
    fb.op('Call2', dst=rm_ok, fun=rm_fn, arg0=rrz, arg1=fac_d)
    fb.label(u + 'gk')
    for name, val_d in ((REACH, fb.dyn(reach_val)), (REACH_T, t_d), (REACH_BASE, be_d), (REACH_GEN, gen_d)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, name), fac_d, val_d)
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset=u + 'clr')
    fb.op('JSGte', a=reach_val, b=b.const('f64', 1), offset=u + 'clr')
    sv = fb.reg(cx.t('dyn'))
    fb.op('Call2', dst=sv, fun=get_fn, arg0=rrs, arg1=fac_d)
    fb.op('JNotNull', reg=sv, offset=u + 'zchk')
    b.call('haxe.ds.ObjectMap.set', rrs, fac_d, t_d)
    fb.op('JAlways', offset=u + 'zchk')
    fb.label(u + 'clr')
    fb.op('Call2', dst=rm_ok, fun=rm_fn, arg0=rrs, arg1=fac_d)
    fb.label(u + 'zchk')
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset=u + 'zclr')
    fb.op('JSGt', a=reach_val, b=b.const('f64', 0), offset=u + 'zclr')
    hdef = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=hdef, fun=build_home_defending(cx), arg0=b.cast(fac_d, 'ent.Faction'))
    fb.op('JTrue', cond=hdef, offset=u + 'zclr')
    zv = fb.reg(cx.t('dyn'))
    fb.op('Call2', dst=zv, fun=get_fn, arg0=rrz, arg1=fac_d)
    fb.op('JNotNull', reg=zv, offset=u + 'd')
    b.call('haxe.ds.ObjectMap.set', rrz, fac_d, t_d)
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'zclr')
    fb.op('Call2', dst=rm_ok, fun=rm_fn, arg0=rrz, arg1=fac_d)
    fb.label(u + 'd')


# ---- trade state (rules/trade.py): every map is faction -> value unless noted
T_NEED = 'tneed'    # the published Spice need, a dyn object {amt, dl, cq, own, t}: amount (conservative gap), deadline (game s), consequence
                    # ('tax'), owner ('trade'), publish time; dead once older than TR_TTL
T_REM = 'trem'      # s to the next Spice tax, as the last `aimod_tgap` read it
T_COST = 'tcst'     # its cost
T_STOCK = 'tstk'    # Spice stock then
T_PROD = 'tprd'     # Spice harvest per game second then
T_BUSY = 'tbusy'    # time a trade attempt of the faction was marked in progress (before the engine call)
T_OT = 'tot'        # the offer id (trade.time) of its last sent offer
T_SETTLE = 'tstl'   # String: settled | refused | pending (the last sent offer's outcome at the send)
T_BASE = 'tpb'      # its ask resource stock before the send; T_PEER the partner (`tpx`); T_ASK the quantity (`tpq`)
T_PEER, T_ASK = 'tpx', 'tpq'
T_ROW = 'tpw'      # the ask resource's sheet row of that offer (the pending follow-up reads the stock of the resource asked, not Spice's)
T_WRATIO = 'tws'    # receive weight / send weight of its last draft (the engine's recalcWeights)
T_PREM = 'tpm'      # learned give-weight premium
T_TRIES = 'tcn'     # offers sent for the current tax; T_TAXKEY (`tcd`) the tax they belong to
T_TAXKEY = 'tcd'
T_ATT = 'tat'       # pair map: partner -> time of the last offer; T_REFUSED (`trf`) partner -> refusals counted
T_REFUSED = 'trf'
T_LOGGED = 'tlr'    # the tax whose need row was written; T_DKEY (`tdk`) the last decision row's key; T_CAND (`tcl`) the tax whose candidates were listed
T_DKEY, T_CAND = 'tdk', 'tcl'
T_PAYN = 'tph'      # length of the contract's pay history at the last pass
T_NEEDS = 'tnds'    # the other published needs, a dyn object {res, amt, dl, cq, own, alt, t} per faction (the goods pass; dead after TR_TTL)
T_SETTLED = 'tsc'   # pair map: partner -> offers of ours it accepted (acceptance estimate, with T_REFUSED)
T_CTR = 'tcr'       # pair map: sender -> {ot, t} of the incoming offer we refused (a fresh proposal to it links back, TR_CTR_TTL)
T_CTRO = 'tco'      # pair map: sender -> the refused offer's id (trade.time, a dyn), read with T_CTR's time
T_GDKEY = 'tgk'     # the goods pass's last decision row key per faction
T_NEEDAT = 'tna'    # faction -> dyn object {<resource>: time of the goods pass's last offer for that need} (a need offered for waits TR_RETRY)
T_FIN = 'tfn'       # faction -> String settled | refused: how the last pending offer ended (the adviser executor reports it)
T_ANS, T_ANSF = 'tans', 'tansf'  # sender -> 'accepted' / 'declined' (the receiver's answer, posted by the `dans` wrapper) and the receiver

# ---- delegated trade commands & directed-pair receipts (rules/tradepledge.py, docs/LLM-STEERING.md §3)
TR_QUOTES = 'trqts'     # actor -> StringMap(qid -> short-lived read-only quote dynobj)
TR_DID = 'trdid'        # actor -> StringMap(Std.string(did) -> decision record dynobj: idempotency & conflict ledger)
TR_RESV = 'trrsv'       # actor -> StringMap(resName -> f64 active reserved give amount across commitments)
TR_SEND = 'trsnd'       # pair map: actor -> (peer -> queued delegated send commitment dynobj)
TR_PRE = 'trpre'        # pair map: actor -> (peer -> active single-use incoming preapproval dynobj)
TR_RCPT = 'trrcp'       # pair map: sender -> (recipient -> active directed-pair settlement receipt dynobj)
TR_AUTH = 'trath'       # pair map: actor -> (peer -> one-shot exact final-veto auth dynobj for dipobs)
TR_SEND_CTX = 'trctx'   # actor -> active delegated send context dynobj during aimod_texec call
TR_SEQ = 'trseq'        # actor -> i32 monotonic local attempt ID counter


def raw_routes(fb, b, cx, st):
    """Enabled timed victories before the observation fallback. Missing config defaults to all on."""
    mask, done = fb.reg(cx.t('i32')), _uid('rraw')
    fb.op('Mov', dst=mask, src=b.const('i32', 7))
    _map_val(fb, b, cx, _global_map(fb, b, cx, ROUTES_RAW), st, done, dst=mask, typ='i32')
    fb.label(done)
    return mask


def heg_contender(fb, b, cx, x, leader, yes):
    """Jump to `yes` when faction register `x` is a hegemony contender of `leader` (register): late (>= LATE_KEEP x LATE_HEG) and not
    more than LEAD_HEG x LEAD_KEEP behind it (or ahead of it). The same band that keeps a sitting leader in `bkill.py`, public
    numbers only. Such a faction is no coalition partner and gets no truce: it is the other half of the race to 30k, and the
    coalition's denial of the leader (killplan 20261217-231522: Atreides 22.4k after the Annex of Birnin, Fremen 23.7k) must not
    hand it free time. Falls through otherwise."""
    xh, lh = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    skip = _uid('hct')
    heg = fb.reg(cx.t('i32'))
    fb.op('And', dst=heg, a=raw_routes(fb, b, cx, _state(fb, b, cx)), b=b.const('i32', 1))
    fb.op('JEq', a=heg, b=b.const('i32', 0), offset=skip)
    fb.op('Mov', dst=xh, src=b.call('ent.Faction.getResource', x, b.const('i32', 7)))
    fb.op('JSLt', a=xh, b=b.const('f64', LATE_HEG * LATE_KEEP), offset=skip)
    fb.op('Mov', dst=lh, src=b.call('ent.Faction.getResource', leader, b.const('i32', 7)))
    fb.op('Sub', dst=lh, a=lh, b=xh)
    fb.op('JSGte', a=lh, b=b.const('f64', LEAD_HEG * LEAD_KEEP), offset=skip)
    fb.op('JAlways', offset=yes)
    fb.label(skip)


ASN_TARGET = 'asnt'    # faction -> the racer it took as its assassination target (rules/opsbrain/asnrace.py; read by agents.py steering and loadouts.py scores; removed when dropped)
ASN_BLOCK = 'asnx'     # faction -> the racer whose assassination it stopped because its own progress rate fell short (rules/opsbrain/asnrace.py; no restart, no Cells / Assassination purchase on it while it stays a racer of our decision)


def _assert_unique_keys():
    """Verify every global map-key constant in this module has a unique string value."""
    seen = {}
    for name, val in globals().items():
        if not name.isupper() or name == 'REBIND_RESET':
            continue
        keys = (val,) if isinstance(val, str) else (
            val if isinstance(val, tuple) and val and all(isinstance(x, str) for x in val) else ())
        for k in keys:
            if k in seen:
                raise AssertionError(f'bkstate duplicate map key {k!r}: {seen[k]} vs {name}')
            seen[k] = name
    if len(REBIND_RESET) != len(set(REBIND_RESET)):
        raise AssertionError('bkstate REBIND_RESET contains duplicate keys')


_assert_unique_keys()
