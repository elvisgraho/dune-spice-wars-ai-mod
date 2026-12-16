"""Base-kill campaign state (rules/bkill.py `build_bk_campaign`): every global map the campaign keeps, named once,
and typed accessors for the reads other rules make (rules/heal.py, strike.py, ...).

The map names are the strings the maps are stored under (logs, docs and the bcheck baseline refer to them), so the
strings stay as they are; the constants carry their meaning. B = the leader's main base (the campaign target), go =
one try (phase 2) from its go time `GO` on. Times are game seconds (State.time). The base-kill plan's own maps (`bkv`
level, `bkl` leader, `bkw` / `bke` / `bkc` / `bkh0` / `bkt0` / `bkr`: rules/bkill.py `build_bk_tick`, read by common
`_bk_target`) are not campaign state; only the two the campaign and the ops brain read are named here (PLAN_LEVEL,
PLAN_ETA)."""
from rules.common import _global_map, _map_val

# ---- per base B: the shared phase
PHASE = 'bcp'          # B -> phase (0 attrition, 1 muster, 2 go, 3 regroup)
PHASE_T = 'bcpt'       # B -> time of the last phase change
GO = 'bcgo'            # B -> the current go's start time
LEFT_ATT = 'bcat'      # B -> time the campaign last left attrition (BC_COMMIT)
SEEN = 'bcseen'        # B -> last campaign pass (stale -> starts over in attrition; opsbrain / sdrop read it)
STRIKE = 'bcsk'        # B -> time the go's strike was committed (every member then razes directly)
COND_SINCE = 'bccs'    # per faction (_fac_map): B -> since when this member's phase-change condition holds
COND_PHASE = 'bccp'    # per faction (_fac_map): B -> the phase that condition started in
COND_TO = 'bccn'       # per faction (_fac_map): B -> the proposed destination phase

# ---- per member faction: readings posted each pass
D_OWN = 'bcd'          # faction -> its own defense reading D at B
D_OWN_T = 'bcdt'       # faction -> when D_OWN was posted
D_OWN_B = 'bcdb'       # faction -> the base D_OWN describes
D_SHARED = 'bcdsh'     # faction -> the shared (trimmed) D its last pass used (heal.py: the raze fight balance)
M_POST = 'bcmm'        # faction -> its mustered power M
M_POST_T = 'bcmmt'     # faction -> when M_POST was posted
M_POST_B = 'bcmmb'     # faction -> the base B its M_POST is for
M_NEAR_POST = 'bcmn'   # faction -> its near M (the part of M within BC_M_R of B; BC_M_NEAR), posted with M_POST
NEAR_PW = 'bcpm'       # faction -> its power near B this pass (cleared each pass)
GO_PW = 'bcgp'         # faction -> its go power (armies that can launch: supply-filtered)
GO_PW_T = 'bcgpt'      # faction -> when GO_PW was posted
GO_PW_NOW = 'bcgpr'    # faction -> its present power at B
STAGING = 'bcsg'       # faction -> its staging structure
WALK = 'bcwd'          # faction -> its walk from the strike point to B (staggered departure)
WALK_T = 'bcwdt'       # faction -> when WALK was posted
GO_TIME = 'bcgt'       # faction -> the go time of its current go (heal.py's wave test)

# ---- per member faction: the go's launch / raze
LAUNCH = 'bcl'         # faction -> time it direct-razed in this go
RAZE_ACT = 'bcdr'      # faction -> last pass its direct raze acted (holds the go; heal.py: BK_DR_LIVE)
WAVE_GONE = 'bcdep'    # faction -> time this go's (last) wave left the strike point
WAVE_PW = 'bcdepw'     # faction -> the first wave's power (a second wave needs BC_WAVE2_K of it)
WORM_WAIT = 'bcpw'     # faction -> since when a worm-held walker holds the wave
FIELD = 'bcfa'         # faction -> the field-army target (sticky while alive, visible, in range)
FIELD_SEEN = 'bcfas'   # faction -> when that target was last visible (fog grace BC_FIELD_FOG_T)
LATCH = 'bclat'        # faction -> the go time of the go whose wave latched onto the base (raze.py: B is the objective for it)

# ---- per member faction / village: captures
FOOT_ANNEX = 'bcfan'   # faction -> its own foothold / step village (held through a go)
FOOT_CLAIM = 'bcffv'   # village -> the member faction that claimed it for a capture
FOOT_CLAIM_T = 'bcffvt'  # village -> when that claim was made / refreshed
FOOT_GO = 'bcffgo'     # village -> time the capture pack launched (BC_FF_GO_T)

# ---- per army
CLAIMED = 'bcmc'       # army -> last time the campaign claimed it (strike / strand / heal read it)
CAPTURE_TARGET = 'bccap'  # army -> village at accepted muster claim, for ownership diagnostics only
SENT = 'bcdk'          # army -> last time the direct raze sent / kept it (heal.py: the resupply hold)
WAVE_LEFT = 'bcdpa'    # army -> time it left with a wave (in this go when >= GO_TIME)
COH_WAIT = 'bccw'      # army -> since when it waits for the column
FIELD_SENT = 'bcdfe'   # army -> the field target it was last sent at

# ---- kit strike (BC_KIT_STRIKE, rules/bkcamp: the experiment lever; every member posts, every member reads)
KIT_BREACH = 'bckb'    # faction -> last pass it held Defense Breaches (MDefenseSabotage) unused: the go waits for one
KIT_SAB = 'bckg'       # faction -> last pass it held Defense Sabotage (MGearSabotage) unused (logged only)
KS_RING_X = 'bcsrx'    # B -> the assembly ring point (x), shared by every member of the go
KS_RING_Y = 'bcsry'    # B -> ... (y)
KS_RING_T = 'bcsrt'    # B -> the go time it was picked for
KS_WAVE = 'bcsw'       # faction -> wave armies of this go still in its campaign area (posted every go pass)
KS_WAVE_T = 'bcswt'    # faction -> when KS_WAVE was posted
KS_PEAK = 'bcspk'      # B -> the most wave armies the coalition had at once in this go
KS_HP0 = 'bcsh0'       # B -> B's life ratio at the strike commit
KS_BAD = 'bcsbd'       # B -> since when the trade (base life lost per wave army lost) has read bad

# ---- maps of other rules the campaign, sdrop and the ops brain read (the strings stay as stored: logs and docs name them)
PLAN_LEVEL = 'bkv'     # faction -> its base-kill plan level (0 none, 1 check, 2 assault; rules/bkill.py)
PLAN_ETA = 'bke'       # leader -> its win ETA in days (rules/bkill.py; BC_URG_ETA)
SIEGE_MARK = 'dsiege'  # faction -> time its doctrine Siege mode was last marked (rules/tasks.py `_siege_mark`; doctrine.py reads it)
STAY_LOG = 'murs'      # army -> last `stay` refill log of the muster (one per 30 s)
WIN_MEDIAN = 'bcdam'   # faction -> running median of Da (the strike window, bkcamp/member.py)
WIN_START = 'bcdaw'    # faction -> since when Da has read under half of that median
WIN_OPEN = 'bcdao'     # faction -> start of the open window (logged `window` close)
GEAR_SAB_CAST = 'bcgs'  # B -> time the coalition last cast Defense Sabotage (MGearSabotage) on it (opsbrain/casting.py)
BREACH_CAST = 'bcds'   # B -> time the coalition last cast Defense Breaches on it. The raze's per-army ArmySiege throttle is a second
                       # use of the same map name (army keys, bkcamp/raze.py `_throttle 'bcds'`): the keys never meet
BURDEN_CAST = 'bcab'   # B -> time the coalition last cast Administrative Burden on it
DROP_ZONES = 'sdz'     # per faction (_fac_map): zone -> expiry of its own Supply Drop there (rules/sdrop.py)
DROP_LOCK = 'sdlk'     # faction -> the order its Supply Drop is locked to (rules/sdrop.py)
DROP_FREE = 'sdfree'   # faction -> last time it held a free Supply Drop (rules/sdrop.py; raids and hunts read it)

# ---- per order
FIGHT_ORDER = 'bcfo'   # order -> B: never written since the order-Raze path was removed (hunt/running.py and tasks.py still read it)


def plan_level_below(fb, b, cx, fac, level, skip):
    """Jump to `skip` unless faction `fac`'s base-kill plan level (map PLAN_LEVEL) is at least `level` (no level: skip).
    The one level test of sdrop (reserve), opsbrain loadouts (buy score) and slots (drop slot)."""
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=skip)
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JSLt', a=li, b=b.const('i32', level), offset=skip)


def wave_left(fb, b, cx, army, missing, dst=None):
    """The time `army` left with a wave (map WAVE_LEFT) in an f64 register; jump to `missing` when it never did."""
    return _map_val(fb, b, cx, _global_map(fb, b, cx, WAVE_LEFT), army, missing, dst)


def shared_defense(fb, b, cx, fac, missing, dst=None):
    """The shared (trimmed) defense reading D faction `fac`'s last pass used (map D_SHARED)."""
    return _map_val(fb, b, cx, _global_map(fb, b, cx, D_SHARED), fac, missing, dst)

