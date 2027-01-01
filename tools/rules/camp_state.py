"""Base-kill campaign map-key constants and lightweight state accessors.

Split from `rules/bkstate.py` by domain (re-exported there for backwards compatibility).
March/base-binding/reach helpers live in `rules/camp_march.py`; own-base siege & home-defense
helpers live in `rules/camp_home.py`."""
from rules.common import _age, _global_map, _map_val, _state, _uid
from rules.thresholds import BC_M_R, BC_PRESS_LATE, DEN_FRESH, RES_AUTHORITY
from rules.victory_state import DAY

RULE_LOG_GROUP = 'bkstate'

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
NEAR_PW = 'bcpm'      # faction -> its power near B this pass (cleared each pass)
GO_PW = 'bcgp'        # faction -> its go power (armies that can launch: supply-filtered)
GO_PW_T = 'bcgpt'     # faction -> when GO_PW was posted
GO_PW_NOW = 'bcgpr'   # faction -> its ready power on the ring point (the gate's armies, not the support near the base)
GO_PW_ARR = 'bcgpa'   # faction -> its power through the gate still on its way to the ring point
GO_PW_SUP = 'bcgps'   # faction -> its campaign power near the base (go.py `gsup`: the ring's, and the armies that walked in to fight), the melt commit's reading
STAGING = 'bcsg'      # faction -> its staging structure
GO_TIME = 'bcgt'      # faction -> the go time of its current go (heal.py's wave test)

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
FOOT_OCC = ('bcffocc', 'bcffocco')  # faction -> village and enemy owner when our Annex/Liberate started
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
KIT_ETA = 'bcin'       # faction -> seconds until it can pay Defense Breaches (Intel and Solari against the engine's quote at its net production; 0 affordable now, KIT_ETA_NONE not on offer / locked / short with no income), posted with LAND_L2 (designate.post_land) and removed with it
KIT_NEED = 'bckn'      # faction -> Intel the kit preparer still lacks for the engine's Defense Breaches quote (posted by opsbrain/buying.py's kit reserve each buying pass, removed when it has none; tradegoods.py asks the partners with spare Intel for it)
KIT_KEEP = 'bckk'      # faction -> the kit's Intel quote while the kit reserve stands (posted and removed with KIT_NEED by opsbrain/buying.py): trade gives keep that much Intel
KIT_ETA_NONE = 1e9     # KIT_ETA of a member that cannot pay the kit at all
KIT_DAY_S = 30         # game s per day (net production is per day)
PREP_FRESH = 15        # s: a kit / Landsraad post counts this long for the designation and the go's wait (the campaign pass runs every BC_T 5 s)
KS_RING_X = 'bcsrx'    # B -> the assembly ring point (x), shared by every member of the go
KS_RING_Y = 'bcsry'    # B -> ... (y)
KS_RING_T = 'bcsrt'    # B -> the go time it was picked for
SCREEN_T = 'bcscrtime'   # faction -> last complete defender scan
SCREEN_BASE = 'bcscrbase'  # faction -> base that the scan covered
GO_ARR_RL = 'bcgrl'    # army -> its best (smallest) remaining route to the ring seen while arriving (go.py `gr_ar`)
GO_ARR_PT = 'bcgrp'    # army -> when that remaining route last shrank
GO_ARR_SEEN = 'bcgrs'  # army -> when the arrival estimate last saw it (older than two passes: starts over)
GO_DUE = 'bcgdu'       # B -> the time the coalition's stacks are due on the ring
KS_WAVE = 'bcsw'       # faction -> wave armies of this go still in its campaign area (posted every go pass)
KS_WAVE_T = 'bcswt'    # faction -> when KS_WAVE was posted
KS_PEAK = 'bcspk'      # B -> the most wave armies the coalition had at once in this go
KS_HP0 = 'bcsh0'       # B -> B's life ratio at the strike commit
KS_BAD = 'bcsbd'       # B -> since when the trade (base life lost per wave army lost) has read bad
KS_ARR_PK = 'bcsap'    # B -> the most ring + arriving power the coalition had in this go (the arrival plateau's baseline)
MFLUX = 'bcmx'         # own army -> its last M / Pm state code (bkcamp/numbers.py FLUX_*; the `mflux` change row)
KS_RING_PK = 'bcsrp'   # B -> the most near-base power (ring or support, the members summed: go.py `rnr`) this go had (the melt commit's baseline; reset with the go)
KS_ARR_T = 'bcsat'     # B -> when that power last grew by BC_KS_GROW x the floor (the plateau timer; reset with the go)
KS_DMG_HP = 'bcsdh'    # B -> B's life ratio at the strike's last damage reading (phase.py `kspent`: the strike is spent when it stops dropping)
KS_DMG_T = 'bcsdt'     # B -> when that reading was taken (reset with the go)
GO_APPR = 'bcapt'      # faction -> time its armies were first sent on the ring march this go (go.py `approach`: the stack's departure; older than the go time = not yet)
GO_ETA = 'bcget'       # faction -> s its stack needs from its staging to the ring (go.py `walk`; posted until it leaves, then frozen; removed when no army of it can walk to the base)
KS_GIVEUP = 'bcsgu'    # B -> time a member found the ring plus the arriving power under the floor: the phase regroups the go (read at p2)
KILL_FIT = 'bckf'      # faction -> game time its kill estimate (victory.py) stops fitting the leader's finish if the campaign only idles from now
KIT_TO = 'bckto'       # B -> time a member's kit wait ran out (phase.py kit_gate): the wait is over for the whole muster
KIT_WANT = 'bckwn'     # B -> last pass a member's kit gate (phase.py kit_gate) waited on Defense Breaches
REL_ARMY = 'bcrl'      # army -> last time the kit wait release left it unclaimed (muster.py)
SPARE_ARMY = 'bcsa'    # army -> last time the campaign left it unclaimed as spare (member.py quota `spo` / `spq`, muster.py and go.py)
PRESS_CUT = 'bcpc'     # faction -> game time its victory response last read `press` (victory.py)

# ---- freshness, doctrine / window / cast / Supply Drop state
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
DROP_CAMP = 'sdcamp'   # faction -> last sdrop pass that held a ready Supply Drop reserved for its live campaign
DROP_HELD = 'sdhd'     # faction -> last sdrop pass that found a complete, unused Supply Drop (whatever it is locked to)
DROP_PREP = 'sdpr'     # faction -> last sdrop pass that found a Supply Drop started (in preparation, <= ~60 s to ready)

# ---- per-faction campaign target, reach & generation (docs/AI-POLICY.md "Campaign target", "Campaign reach")
CAMP_BASE = 'bcb'      # faction -> the exact base entity its campaign is bound to
CAMP_GEN = 'bcgn'      # faction -> campaign generation: +1 each time the faction binds to a different base (logged `cg`)
REACH = 'bcrr'         # faction -> Pm / (entry bar x Da): the share of the muster's entry bar the reachable power meets (>= 1: met)
REACH_T = 'bcrrt'      # faction -> when REACH was posted (a post older than REACH_FRESH s is no reading)
REACH_S = 'bcrrs'      # faction -> since when REACH has read under 1 with the campaign in attrition (removed when met or past phase 0)
REACH_ZERO_S = 'bcrrz' # faction -> since when REACH has read <= 0 continuously in attrition without active home defense
REACH_BASE = 'bcrrb'   # faction -> exact bound base entity REACH / REACH_T / REACH_S / REACH_ZERO_S were posted for
REACH_GEN = 'bcrrg'    # faction -> CAMP_GEN at the time REACH / REACH_T / REACH_S / REACH_ZERO_S were posted
REACH_FRESH = 60       # s: a reach post counts this long (the campaign pass runs every BC_T)
WIN_NL = 'bcwnl'       # faction -> the leader's armies within its home radius at the last pass (bkcamp/member.py posts it with the window)

# ---- per order & denial / capture-mode state
FIGHT_ORDER = 'bcfo'   # order -> B: never written since the order-Raze path was removed (hunt/running.py and tasks.py still read it)
DENY = 'bcden'         # faction -> game time of its last denial reading (absent or older than DEN_FRESH: none)
DENY_NEED = 'bcdnk'    # faction -> the Authority cost of the capture the campaign wants (the cheapest refused candidate, or the running one)
DEN_READY = 'bcdne'    # faction -> the game time its foothold capture can start as far as Authority goes
DEN_READY_T = 'bcdnt'  # faction -> game time DEN_READY was posted (absent or older than DEN_FRESH: unknown)
CHAIN = 'bcfnt'        # faction -> game time of its last chain reading (absent or older than DEN_FRESH: none)
CHAIN_NEED = 'bcfnd'   # faction -> the Authority cost of the cheapest candidate of its foothold / step pick (affordable or not; the HQ cap holds it)
FOOT_COST = 'bcfco'    # faction -> the Authority cost of the last foothold / step candidate it priced (persistent)
FOOT_REACH = 'bcrch'   # faction -> game time its muster pick last found no foothold needed (persistent until priced / rebind)
FOOT_IDLE = 'bcfid'    # faction -> game time since which its foothold waits on armies / power, not on Authority
CAP_VIL = 'bccv'       # faction -> its capture-mode target village (an at-war faction's village the stack hops toward; bkcamp/capmode.py)
CAP_VIL_T = 'bccvt'    # faction -> game time CAP_VIL was picked
CAP_IDLE = 'bccid'     # faction -> since when its free stack stood idle (capture mode starts after CAP_IDLE_T of it; removed when the stack is busy)

# Invalidate post timestamps too. A quick switch back to the same base starts a new wave.
REBIND_RESET = (D_OWN_T, P_POST_T, M_POST_T, GO_PW_T, GO_APPR,
                KIT_BREACH, KIT_SAB, LAND_L2, KIT_ETA,
                WAVE_GONE, WAVE_PW, WORM_WAIT, LAUNCH, RAZE_ACT, GO_TIME, KS_WAVE, KS_WAVE_T, FOOT_REACH,
                REACH, REACH_T, REACH_S, REACH_ZERO_S, REACH_BASE, REACH_GEN,
                'bcsol', 'bcurg', 'bclate', 'bckit', 'bcsmc', 'bcsfl', 'bcanv',
                'bcsbt', 'bcbtt', 'bcbttt', 'bcbht', 'bcbhd', 'bckrit')  # fac-keyed wave, reach, phase/bait side-channel,
                       # and kit-blip state of the base it left, dropped at a rebind
                       # (nobody else's: the shared per-base maps are keyed by the base and stay)

# ---- coalition village strike (rules/bkcamp/vstrike.py + muster.py).
# Ownership is documented beside every map: (writer | key | perspective | validity | release path).
# All per-member maps are short-lived intentional offers/commitments written ONLY by `fac` for itself; no reader queries another player's private orders.
VS_VIL = 'bcvsv'      # writer: vstrike._emit_vstrike | key: leader faction | perspective: shared strike target V for that leader
VS_VIL_T = 'bcvst'    # writer: vstrike._emit_vstrike | key: leader faction | perspective: shared pick / live-siege refresh time for VS_VIL
VS_VIL_N = 'bcvsn'    # writer: vstrike._emit_vstrike | key: leader faction | perspective: f64 count of offering participants when VS_VIL was chosen
VS_OFFER = ('bcvso', 'bcvsot')  # writer: vstrike._emit_vstrike (fac only) | key: member faction | perspective: intentional public coalition offer (leader, time)
VS_FREE = ('bcvsf', 'bcvsfv', 'bcvsft')  # writer: vstrike.vs_power (fac only) | key: member faction | perspective: free muster power fac could bring to V
VS_GATH = ('bcvsg', 'bcvsgv', 'bcvsgt')  # faction -> ready power, village, time. vs_launch posts, scheduled_departure refreshes while waiting and consumes on departure.
VS_SENT = ('bcvss', 'bcvssv', 'bcvsst')  # writer: vstrike.vs_held (fac only) | key: member faction | perspective: power of armies actually dispatched toward V
VS_ARR = ('bcvsa', 'bcvsav', 'bcvsat')   # writer: vstrike.vs_held (fac only) | key: member faction | perspective: power of armies actually arrived at V
VS_WALK = ('bcvsw', 'bcvswt')  # writer: vstrike.vs_walk (fac only) | key: member faction | perspective: longest walk (s) of fac's counted pack armies to V
VS_DLY = 'bcvsd'      # V -> longest walk at the latest gather test, used only to estimate waiting
VS_GO = 'bcvsgo'      # per village owner: V -> time a strike was agreed, for target rotation and raid holds
VS_JOIN = ('bcvsjv', 'bcvsjo', 'bcvsjl', 'bcvsjd')  # contributor -> village, owner, initiator, scheduled departure
VS_MEM = ('bcvsm', 'bcvsmt')  # writer: vstrike._emit_vstrike (fac only) | key: member faction | perspective: active strike-target commitment (V, pass time)
VS_WAIT = ('bcvwv', 'bcvwt', 'bcvwpt', 'bcvwpk')  # writer: vstrike.vs_wait_check via muster (fac only) | key: member faction | perspective: private bounded-wait tracker
VS_SKIP = ('bcvsk', 'bcvskt')  # writer: vstrike.vs_wait_check via muster (fac only) | key: member faction | perspective: private cooldown skip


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
    x net production per day); 0 when it is not waiting or produces none."""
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
    when there is no fresh reading. Read-only: only the campaign's muster pass writes the two maps."""
    t = b.field(_state(fb, b, cx), 'time')
    _age_r = _age(fb, b, cx, _global_map(fb, b, cx, CHAIN), fac, t, none)
    fb.op('JSGt', a=_age_r, b=b.const('f64', DEN_FRESH), offset=none)
    return _map_val(fb, b, cx, _global_map(fb, b, cx, CHAIN_NEED), fac, none)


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
    `no`. Same test for the press's hold (pressready `_launch_ready`), its keep (strat `camp` drop) and the dispatch's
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


def shared_defense(fb, b, cx, fac, missing, dst=None):
    """The shared (trimmed) defense reading D faction `fac`'s last pass used (map D_SHARED)."""
    return _map_val(fb, b, cx, _global_map(fb, b, cx, D_SHARED), fac, missing, dst)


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
