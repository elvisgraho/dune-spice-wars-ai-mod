"""Victory observation, decision, leader/rival/ETA, hegemony band, and proactive front memory state.

Split from `rules/bkstate.py` by domain (re-exported there for backwards compatibility).
The map names are the strings stored in global ObjectMaps (logs, docs, and bcheck refer to them)."""
from rules.common import _age, _global_map, _map_val, _state, _uid

RULE_LOG_GROUP = 'bkstate'

# ---- maps of other rules the campaign, sdrop and the ops brain read (the strings stay as stored: logs and docs name them)
PLAN_LEVEL = 'bkv'     # faction -> its military level, the one projection of the victory decision (0 none, 1 disrupt, 2 intervene;
                       # written only by rules/victory.py `build_victory_tick`, read by every consumer)
PLAN_ETA = 'bke'       # leader -> its win ETA in days for ratios, one day padded (rules/bkill.py; BC_URG_ETA)
LEADER = 'bkl'         # State -> consensus leader faction (written by rules/bkill.py `build_bkill_tick`)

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

# ---- the faction's own victory decision (rules/victory.py): response, target, next review, proactive front memory
V_RESP = 'vobj'        # faction -> String: none / lead / accelerate / intervene / disrupt / deny
V_TGT = 'vtgt'         # faction -> the leader the response is about (absent: none)
V_TGT2 = 'vtg2'        # faction -> the second racer (the other of the leader / its rival that is neither us nor `vtgt`; rules/victory.py, level >= 1
                       # only; absent: none): war and village denial, never the base campaign (`_bk_target2` in rules/armyclaims.py reads it)
V_REV = 'vrev'         # faction -> game time of the next review (the incumbent's hysteresis ends there)
V_DID = 'vdid'         # faction -> i32 decision id: the game second its current (response, target) began; stable across `vplan.rev`
V_PROACT = 'vpro'      # faction -> i32 1 when victory.py picked a voluntary/proactive target with no real victory deadline (absent otherwise)
V_STALL_SKIP = 'vpst'  # per faction (_fac_map): enemy faction -> game time it was stall-skipped (cooldown PROACTIVE_STALL_T)
VK_UNR_B = 'vkub'      # faction -> base entity last rejected from `mode=press` for sustained Phase-0 zero reach (`rcr == 0`)
VK_UNR_T = 'vkut'      # faction -> game time of the last failed reach check against VK_UNR_B
PREV_TGT = 'vpft'      # faction -> remembered previous enemy faction across army recovery (never holds active claims/marches)
PREV_BASE = 'vpfb'     # faction -> remembered previous enemy base entity (bound to PREV_TGT)
PREV_HP = 'vpfh'       # faction -> f64 last verified life ratio of PREV_BASE when remembered
PREV_T = 'vpftm'       # faction -> f64 game time the remembered front was stored (staleness TTL PREV_FRONT_TTL)
PREV_FRONT_TTL = 1200  # s (40 game days): remembered front expires without recovery
PREV_DMG_HP = 0.95     # base life ratio below which a remembered/candidate base counts as already damaged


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
