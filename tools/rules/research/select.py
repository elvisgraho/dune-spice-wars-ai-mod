"""Research pricing engine, shared-node merger, A-vs-B delay comparator, and one-node selector.

Emits `aimod_rsel(fac, res, dvl, now)` (called by `obs.build_research_steer` after `aimod_rprod` and
`aimod_rdef`), dispatching per playable faction to a compact sibling helper (`rsel_<fac>`) backed by
tiny shared leaf helpers so every HL frame stays well under `FRAME_BUDGET` (~7-10 KB per faction
helper; total call chain ~26 KB << 160 KB `CHAIN_BUDGET`).

Semantics (`docs/RESEARCH.md` Steps 3-7):
1. Checks `Developments.areDevelopmentsBlocked(dvl)` first; if blocked, writes clean defaults with
   `why='blocked'` and leaves vanilla's score map untouched.
2. Evaluates each faction's unique nodes once using `hasSelf` (never treating `hasProxy` as owned),
   `canStartResearch` / `isBasicUnlocked`, finite non-cut score map presence (`res[cid] >= -500.0`,
   catching `null`, `NaN`, `-inf`, and `-RR_W` cuts), `getDevelopmentDuration`, `getDevProgress`,
   and runtime `getStepFactor` (`hxd.$Math.pow(DEV_SCALE, tier_steps * max(sf, 0.0))`).
3. Rejects infeasible deadlines (`now + (chain_days + use_d) * DAY > dl`), discounts `hasProxy`
   marginal value, merges live candidates sharing the same first missing legal `next_node` (unions
   `served` owner bitmask, sums cross-owner value while taking max within the same owner), ranks
   distinct candidates (Tier-1 emergency/tight-deadline above Tier-2 strategic prio + WSJF delay
   cost + continuity hysteresis), and runs an explicit pairwise A-then-B vs B-then-A step-growth &
   window-preservation check on the top two distinct candidates.
4. Commits ONE step only: adds `+RR_W` to `res[w_next]` (never `res[w_goal]` when distinct),
   updates `RR_PICK`, `RR_SERVED`, `RR_GOAL`, `RR_SEQ`, and every `RR_DEC_*` map read by `obs.py`.
"""
from rules.common import B, FB, _global_map, _map_val, _uid
from rules.research.catalog import CHOAM, DEV_SCALE, KEYS, OWNERS, PASSIVE, candidates_steps, factions
from rules.research.state import (
    MAX_CANDS_PER_OWNER, RR_CUTC, RR_CUTP, RR_DEC_AN, RR_DEC_AO, RR_DEC_DL, RR_DEC_DLSRC,
    RR_DEC_ETA, RR_DEC_EV, RR_DEC_N, RR_DEC_USE, RR_DEC_WG, RR_DEC_WHY, RR_DEC_WN, RR_DEC_WO,
    RR_GOAL, RR_P_CAMPAIGN_URG, RR_PICK, RR_SEQ, RR_SERVED, RR_W, load_slot,
)
from rules.bkstate import DAY

REJECT_WHY = ('none', 'tree', 'have', 'cut', 'nospeed', 'late')
W_NONE, W_TREE, W_HAVE, W_CUT, W_NOSPEED, W_LATE = range(len(REJECT_WHY))

CUT_FLOOR = -500.0      # below any vanilla HScoring score (~-60..+100), above -RR_W cuts
TIER1_PRIO = 55.0       # emergency / urgent campaign priority threshold
TIER1_DL_D = 25.0       # tight feasible deadline threshold (days)
HYST_BONUS = 1.5        # continuity bonus when goal matches previous RR_GOAL
FINISH_BONUS = 4.0      # completion bonus when n_left == 1 on the active RR_GOAL multi-step (len >= 2) chain with prio >= 44.0
FINISH_MIN_PRIO = 44.0  # minimum priority eligible for the finish-what-you-started completion bonus
WSJF_CAP = 25.0         # cap on Tier-2 WSJF term so it never overrides Tier 1
PROXY_PRIO_PENALTY = 5.0  # Tier-2 priority discount when target is already proxy-owned (hasProxy)
SWAP_BAND = 2.0         # close Tier-2 priority band for pairwise step-growth A-vs-B swap (keeps lower-prio military from jumping econ multipliers)
WINDOW_GAP = 15.0       # max priority gap for deadline-window preservation swap

_SLOTS = [(oi, sl) for oi in range(len(OWNERS)) for sl in range(MAX_CANDS_PER_OWNER)]
_DLSRC_BY_OWNER = ('vol', 'grow', 'passive', 'siege', 'cap', 'choam')


# ---- small Python emitter helpers

def _movs(fb, pairs):
    for dst, src in pairs:
        fb.op('Mov', dst=dst, src=src)


def _clamp_lo(fb, reg, lo):
    ok = _uid('clo')
    fb.op('JSGte', a=reg, b=lo, offset=ok)
    fb.op('Mov', dst=reg, src=lo)
    fb.label(ok)


def _clamp_hi(fb, reg, hi):
    ok = _uid('chi')
    fb.op('JSLte', a=reg, b=hi, offset=ok)
    fb.op('Mov', dst=reg, src=hi)
    fb.label(ok)


def _note_why(fb, why_reg, code_reg):
    """Keep the highest-precedence rejection reason code in `why_reg`."""
    sk = _uid('rnw')
    fb.op('JSGte', a=why_reg, b=code_reg, offset=sk)
    fb.op('Mov', dst=why_reg, src=code_reg)
    fb.label(sk)


def _lookup_str(fb, idx_reg, dst_str, consts, strs, i0):
    end = _uid('lsd')
    fb.op('JSLt', a=idx_reg, b=i0, offset=end)
    for k_i, (c_reg, s_reg) in enumerate(zip(consts, strs)):
        nx = _uid(f'ls{k_i}')
        fb.op('JNotEq', a=idx_reg, b=c_reg, offset=nx)
        fb.op('Mov', dst=dst_str, src=s_reg)
        fb.op('JAlways', offset=end)
        fb.label(nx)
    fb.label(end)


def _finish(fb, ret_reg, new_ids):
    fb.op('Ret', ret=ret_reg)
    fid = fb.build()
    new_ids.add(fid)
    return fid


# ---- tiny shared HL leaf helpers (each < 0.5 KB frame)

def _build_res_state(cx, new_ids):
    """`(res: StringMap, cid: String) -> i32`: 1 present & finite & >= CUT_FLOOR, 0 null, -1 cut/NaN."""
    i32, f64 = cx.t('i32'), cx.t('f64')
    fb = FB(cx, [cx.t('haxe.ds.StringMap'), cx.t('String')], i32)
    b = B(fb)
    out = fb.reg(i32)
    fb.op('Mov', dst=out, src=b.const('i32', 0))
    val = b.call('haxe.ds.StringMap.get', 0, 1)
    fb.op('JNull', reg=val, offset='ret')
    sc = fb.reg(f64)
    fb.op('SafeCast', dst=sc, src=val)
    fb.op('Mov', dst=out, src=b.const('i32', -1))
    fb.op('JSGte', a=sc, b=b.const('f64', CUT_FLOOR), offset='ok')
    fb.op('JAlways', offset='ret')
    fb.label('ok')
    fb.op('Mov', dst=out, src=b.const('i32', 1))
    fb.label('ret')
    return _finish(fb, out, new_ids)


def _build_node_legal(cx, f_res_state, new_ids):
    """`(res, dvl, cid) -> bool`: true iff `res[cid]` is finite non-cut and `(canStartResearch || isBasicUnlocked)`."""
    bl, i32 = cx.t('bool'), cx.t('i32')
    fb = FB(cx, [cx.t('haxe.ds.StringMap'), cx.t('logic.faction.Developments'), cx.t('String')], bl)
    b = B(fb)
    out, rst = fb.reg(bl), fb.reg(i32)
    fb.op('Bool', dst=out, value=False)
    fb.op('Call2', dst=rst, fun=f_res_state, arg0=0, arg1=2)
    fb.op('JNotEq', a=rst, b=b.const('i32', 1), offset='ret')
    fb.op('JTrue', cond=b.call('logic.faction.Developments.canStartResearch', 1, 2), offset='yes')
    fb.op('JFalse', cond=b.call('logic.faction.Developments.isBasicUnlocked', 1, 2), offset='ret')
    fb.label('yes')
    fb.op('Bool', dst=out, value=True)
    fb.label('ret')
    return _finish(fb, out, new_ids)


def _build_node_rem(cx, new_ids):
    """`(dvl, cid) -> f64`: remaining days `dur * clamp(1 - prog, 0, 1)`, or `-1.0` when `dur <= 0` / NaN."""
    f64 = cx.t('f64')
    fb = FB(cx, [cx.t('logic.faction.Developments'), cx.t('String')], f64)
    b = B(fb)
    f0, f1 = b.const('f64', 0), b.const('f64', 1)
    out = fb.reg(f64)
    fb.op('Mov', dst=out, src=b.const('f64', -1))
    dur = b.call('logic.faction.Developments.getDevelopmentDuration', 0, 1)
    fb.op('JSGt', a=dur, b=f0, offset='dur_ok')
    fb.op('JAlways', offset='ret')
    fb.label('dur_ok')
    frac = fb.reg(f64)
    fb.op('Sub', dst=frac, a=f1, b=b.call('logic.faction.Developments.getDevProgress', 0, 1))
    _clamp_lo(fb, frac, f0)
    _clamp_hi(fb, frac, f1)
    fb.op('Mul', dst=out, a=dur, b=frac)
    fb.label('ret')
    return _finish(fb, out, new_ids)


def _build_node_grow(cx, new_ids):
    """`(dvl, cid, tier_steps) -> f64`: `hxd.$Math.pow(DEV_SCALE, tier_steps * max(getStepFactor, 0))`."""
    f64 = cx.t('f64')
    fb = FB(cx, [cx.t('logic.faction.Developments'), cx.t('String'), f64], f64)
    b = B(fb)
    f0, f1 = b.const('f64', 0), b.const('f64', 1)
    sf = b.call('logic.faction.Developments.getStepFactor', 0, 1)
    _clamp_lo(fb, sf, f0)
    exp = fb.reg(f64)
    fb.op('Mul', dst=exp, a=2, b=sf)
    out = b.call('hxd.$Math.pow', b.const('f64', float(DEV_SCALE)), exp)
    _clamp_lo(fb, out, f1)
    return _finish(fb, out, new_ids)


def _build_boost_one(cx, new_ids):
    """`(res, cid) -> bool`: add `+RR_W` (`+1e7`) to `res[cid]` iff present, finite, and not cut (`>= CUT_FLOOR`)."""
    bl, f64 = cx.t('bool'), cx.t('f64')
    fb = FB(cx, [cx.t('haxe.ds.StringMap'), cx.t('String')], bl)
    b = B(fb)
    ok = fb.reg(bl)
    fb.op('Bool', dst=ok, value=False)
    val = b.call('haxe.ds.StringMap.get', 0, 1)
    fb.op('JNull', reg=val, offset='ret')
    sc = fb.reg(f64)
    fb.op('SafeCast', dst=sc, src=val)
    fb.op('JSGte', a=sc, b=b.const('f64', CUT_FLOOR), offset='fin')
    fb.op('JAlways', offset='ret')
    fb.label('fin')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', RR_W))
    b.call('haxe.ds.StringMap.set', 0, 1, fb.dyn(sc))
    fb.op('Bool', dst=ok, value=True)
    fb.label('ret')
    return _finish(fb, ok, new_ids)


def _build_read_goal(cx, new_ids):
    """`(fac: ent.Faction) -> String`: previous `RR_GOAL[fac]`, or `'-'` when unset."""
    st = cx.t('String')
    fb = FB(cx, [cx.t('ent.Faction')], st)
    b = B(fb)
    out = fb.reg(st)
    fb.op('Mov', dst=out, src=fb.string('-'))
    val = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, RR_GOAL), fb.dyn(0))
    fb.op('JNull', reg=val, offset='ret')
    fb.op('Mov', dst=out, src=b.cast(val, 'String'))
    fb.label('ret')
    return _finish(fb, out, new_ids)


def _build_write_none(cx, new_ids):
    """`(fac: ent.Faction, why: String) -> void`: write clean non-pick defaults to all `obs.py` maps."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('String')], cx.t('void'))
    b = B(fb)
    fd, dash_d, zero_d = fb.dyn(0), fb.dyn(fb.string('-')), fb.dyn(b.const('f64', 0))
    for mname in (RR_PICK, RR_GOAL, RR_DEC_WN, RR_DEC_WG, RR_DEC_WO, RR_DEC_AN, RR_DEC_AO, RR_DEC_DLSRC):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mname), fd, dash_d)
    for mname in (RR_SERVED, RR_DEC_EV, RR_DEC_ETA, RR_DEC_USE, RR_DEC_N, RR_DEC_DL):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mname), fd, zero_d)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, RR_DEC_WHY), fd, fb.dyn(1))
    return _finish(fb, fb.reg(cx.t('void')), new_ids)


def _build_write_pick(cx, new_ids):
    """`(fac, w_next, w_goal, w_own, alt_next, alt_own, dlsrc, mask, ev, eta, use_d, n_left, dl_d) -> void`."""
    st, f64 = cx.t('String'), cx.t('f64')
    fb = FB(cx, [cx.t('ent.Faction'), st, st, st, st, st, st, f64, f64, f64, f64, f64, f64], cx.t('void'))
    b = B(fb)
    fd = fb.dyn(0)
    seq_map, seq = _global_map(fb, b, cx, RR_SEQ), fb.reg(f64)
    fb.op('Mov', dst=seq, src=b.const('f64', 0))
    _map_val(fb, b, cx, seq_map, 0, 'seq_new', dst=seq)
    fb.label('seq_new')
    fb.op('Add', dst=seq, a=seq, b=b.const('f64', 1))
    b.call('haxe.ds.ObjectMap.set', seq_map, fd, fb.dyn(seq))
    pairs = (
        (RR_PICK, 1), (RR_GOAL, 2), (RR_DEC_WN, 1), (RR_DEC_WG, 2),
        (RR_DEC_WO, 3), (RR_DEC_AN, 4), (RR_DEC_AO, 5), (RR_DEC_DLSRC, 6),
        (RR_SERVED, 7), (RR_DEC_EV, 8), (RR_DEC_ETA, 9), (RR_DEC_USE, 10),
        (RR_DEC_N, 11), (RR_DEC_DL, 12),
    )
    for mname, reg_idx in pairs:
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mname), fd, fb.dyn(reg_idx))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, RR_DEC_WHY), fd, fb.dyn(fb.string('pick')))
    return _finish(fb, fb.reg(cx.t('void')), new_ids)


def _build_score_cand(cx, new_ids):
    """`(prio, val_d, next_days, use_d, dleft_d, has_dl, is_prev, is_fin) -> f64`: Tier-1 / Tier-2 WSJF score."""
    f64, bl = cx.t('f64'), cx.t('bool')
    fb = FB(cx, [f64, f64, f64, f64, f64, bl, bl, bl], f64)
    b = B(fb)
    f0, f1 = b.const('f64', 0), b.const('f64', 1)
    c_t1p, c_t1d, c_hyst = b.const('f64', TIER1_PRIO), b.const('f64', TIER1_DL_D), b.const('f64', HYST_BONUS)
    c_fbon, c_fmin = b.const('f64', FINISH_BONUS), b.const('f64', FINISH_MIN_PRIO)
    out = fb.reg(f64)
    fb.op('Mov', dst=out, src=f0)
    # Tier 1: emergency / urgent priority >= 55 or tight feasible deadline <= 25d.
    fb.op('JSGte', a=0, b=c_t1p, offset='tier1')
    fb.op('JFalse', cond=5, offset='tier2')
    fb.op('JSGt', a=4, b=c_t1d, offset='tier2')
    fb.label('tier1')
    fb.op('Mul', dst=out, a=0, b=b.const('f64', 10))
    fb.op('Add', dst=out, a=out, b=b.const('f64', 1000))
    fb.op('JFalse', cond=5, offset='hyst')
    rem_dl = fb.reg(f64)
    fb.op('Mov', dst=rem_dl, src=4)
    _clamp_lo(fb, rem_dl, f0)
    _clamp_hi(fb, rem_dl, c_t1d)
    fb.op('Sub', dst=rem_dl, a=c_t1d, b=rem_dl)
    fb.op('Mul', dst=rem_dl, a=rem_dl, b=b.const('f64', 2))
    fb.op('Add', dst=out, a=out, b=rem_dl)
    fb.op('JAlways', offset='hyst')
    # Tier 2: strategic priority + WSJF delay cost `val_d / (max(next_days, 1) + 0.25 * max(use_d, 0))`.
    fb.label('tier2')
    nd, ud, wsjf = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=nd, src=2)
    _clamp_lo(fb, nd, f1)
    fb.op('Mov', dst=ud, src=3)
    _clamp_lo(fb, ud, f0)
    fb.op('Mul', dst=ud, a=ud, b=b.const('f64', 0.25))
    fb.op('Add', dst=nd, a=nd, b=ud)
    fb.op('SDiv', dst=wsjf, a=1, b=nd)
    _clamp_lo(fb, wsjf, f0)
    _clamp_hi(fb, wsjf, b.const('f64', WSJF_CAP))
    fb.op('Add', dst=out, a=0, b=wsjf)
    fb.label('hyst')
    fb.op('JFalse', cond=6, offset='fin')
    fb.op('Add', dst=out, a=out, b=c_hyst)
    fb.label('fin')
    fb.op('JFalse', cond=7, offset='ret')
    fb.op('JSLt', a=0, b=c_fmin, offset='ret')
    fb.op('Add', dst=out, a=out, b=c_fbon)
    fb.label('ret')
    return _finish(fb, out, new_ids)


def _build_swap_ab(cx, new_ids):
    """Pairwise A-then-B vs B-then-A check on top two distinct candidates; returns true iff B should go first.

    Args: 0..8 = (pA, vA, ndA, etaA, useA, dlA, hdlA, gA, prevA);
          9..17 = B equivalents; 18..19 = (finA, finB).
    """
    f64, bl = cx.t('f64'), cx.t('bool')
    fb = FB(cx, [f64, f64, f64, f64, f64, f64, bl, f64, bl,
                 f64, f64, f64, f64, f64, f64, bl, f64, bl, bl, bl], bl)
    b = B(fb)
    f0, f1 = b.const('f64', 0), b.const('f64', 1)
    c_t1p, c_t1d = b.const('f64', TIER1_PRIO), b.const('f64', TIER1_DL_D)
    out, t1a, t1b = fb.reg(bl), fb.reg(bl), fb.reg(bl)
    for r_b in (out, t1a, t1b):
        fb.op('Bool', dst=r_b, value=False)
    for p_r, dl_r, hdl_r, dst_t1, tag in ((0, 5, 6, t1a, 'a'), (9, 14, 15, t1b, 'b')):
        fb.op('JSGte', a=p_r, b=c_t1p, offset=f'{tag}_t1')
        fb.op('JFalse', cond=hdl_r, offset=f'{tag}_td')
        fb.op('JSGt', a=dl_r, b=c_t1d, offset=f'{tag}_td')
        fb.label(f'{tag}_t1')
        fb.op('Bool', dst=dst_t1, value=True)
        fb.label(f'{tag}_td')
    # Never let a Tier-2 candidate displace a Tier-1 emergency/urgent candidate.
    fb.op('JFalse', cond=t1a, offset='no_t1_block')
    fb.op('JFalse', cond=t1b, offset='ret')
    fb.label('no_t1_block')
    tmp, b_after_a, a_after_b = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('Mul', dst=tmp, a=12, b=7)           # etaB * gA
    fb.op('Add', dst=b_after_a, a=2, b=tmp)
    fb.op('Add', dst=b_after_a, a=b_after_a, b=13)  # ndA + etaB * gA + useB
    fb.op('Mul', dst=tmp, a=3, b=16)           # etaA * gB
    fb.op('Add', dst=a_after_b, a=11, b=tmp)
    fb.op('Add', dst=a_after_b, a=a_after_b, b=4)   # ndB + etaA * gB + useA
    # 1. Window preservation: A-then-B breaks B's deadline while B-then-A keeps A feasible.
    fb.op('JFalse', cond=15, offset='wsjf_cmp')
    fb.op('JSLte', a=b_after_a, b=14, offset='wsjf_cmp')
    fb.op('Sub', dst=tmp, a=0, b=9)
    fb.op('JSGt', a=tmp, b=b.const('f64', WINDOW_GAP), offset='wsjf_cmp')
    fb.op('JFalse', cond=6, offset='do_swap')
    fb.op('JSLte', a=a_after_b, b=5, offset='do_swap')
    # 2. Step-growth delay-cost refinement in Tier 2 within close priority band.
    fb.label('wsjf_cmp')
    fb.op('JTrue', cond=t1a, offset='ret')
    fb.op('JTrue', cond=t1b, offset='ret')
    # Never let a non-finishing candidate displace a 1-step-left finishing candidate in Tier 2.
    fb.op('JFalse', cond=18, offset='no_fin_block')
    fb.op('JFalse', cond=19, offset='ret')
    fb.label('no_fin_block')
    c_band = b.const('f64', SWAP_BAND)
    fb.op('Sub', dst=tmp, a=0, b=9)
    fb.op('JSGt', a=tmp, b=c_band, offset='ret')
    fb.op('Sub', dst=tmp, a=9, b=0)
    fb.op('JSGt', a=tmp, b=c_band, offset='ret')
    fb.op('JFalse', cond=6, offset='a_dl_ok')
    fb.op('JSGt', a=a_after_b, b=5, offset='ret')
    fb.label('a_dl_ok')
    nda, ndb, d_ab, d_ba, loss_ab, loss_ba = (fb.reg(f64) for _ in range(6))
    fb.op('Mov', dst=nda, src=2)
    _clamp_lo(fb, nda, f1)
    fb.op('Mov', dst=ndb, src=11)
    _clamp_lo(fb, ndb, f1)
    fb.op('Sub', dst=tmp, a=7, b=f1)
    _clamp_lo(fb, tmp, f0)
    fb.op('Mul', dst=tmp, a=12, b=tmp)
    fb.op('Add', dst=d_ab, a=nda, b=tmp)        # max(ndA, 1) + etaB * max(gA - 1, 0)
    fb.op('Sub', dst=tmp, a=16, b=f1)
    _clamp_lo(fb, tmp, f0)
    fb.op('Mul', dst=tmp, a=3, b=tmp)
    fb.op('Add', dst=d_ba, a=ndb, b=tmp)        # max(ndB, 1) + etaA * max(gB - 1, 0)
    fb.op('Mul', dst=loss_ab, a=d_ab, b=10)
    fb.op('Mul', dst=loss_ba, a=d_ba, b=1)
    c_cont = b.const('f64', 1.1)
    fb.op('JFalse', cond=8, offset='no_pa')
    fb.op('Mul', dst=loss_ba, a=loss_ba, b=c_cont)
    fb.label('no_pa')
    fb.op('JFalse', cond=17, offset='no_pb')
    fb.op('Mul', dst=loss_ab, a=loss_ab, b=c_cont)
    fb.label('no_pb')
    fb.op('Mul', dst=tmp, a=loss_ba, b=b.const('f64', 1.05))
    fb.op('JSLte', a=loss_ab, b=tmp, offset='ret')
    fb.label('do_swap')
    fb.op('Bool', dst=out, value=True)
    fb.label('ret')
    return _finish(fb, out, new_ids)


# ---- per-faction selector helper (`rsel_<fac>`)

def _faction_data(fac_name):
    """Static tables for one faction: unique nodes, step counts, target set, and resolved key-chains."""
    raw = [(ki, t, ch) for ki, key in enumerate(KEYS) for t, ch in candidates_steps(fac_name, key)]
    node_steps = {cid: st for _, _, ch in raw for cid, st in ch}
    nodes = sorted(node_steps)
    node_idx = {cid: idx for idx, cid in enumerate(nodes)}
    cands = [(ki, node_idx[t], [node_idx[cid] for cid, _ in ch]) for ki, t, ch in raw]
    targets = sorted({tu for _, tu, _ in cands})
    by_key = {}
    for ci, (ki, tu, _) in enumerate(cands):
        by_key.setdefault(ki, []).append((ci, tu))
    return nodes, node_steps, cands, targets, by_key


def _build_faction_select(cx, fac_name, sh, new_ids):
    """Build `rsel_<fac>(fac, res, dvl, now, cutp, cutc) -> void` for ONE playable faction."""
    f64, i32, bl, st_t = cx.t('f64'), cx.t('i32'), cx.t('bool'), cx.t('String')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('haxe.ds.StringMap'),
                 cx.t('logic.faction.Developments'), f64, bl, bl], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    nodes, node_steps, cands, targets, by_key = _faction_data(fac_name)
    num_u, num_c, num_s = len(nodes), len(cands), len(_SLOTS)

    # ---- Phase 0: shared constants & string pool
    f0, f1, fday = b.const('f64', 0), b.const('f64', 1), b.const('f64', DAY)
    f20, fhalf, fneg_inf = b.const('f64', 20), b.const('f64', 0.5), b.const('f64', -1e9)
    furg, f_finmin = b.const('f64', RR_P_CAMPAIGN_URG), b.const('f64', FINISH_MIN_PRIO)
    f_t1p, f_prox_pen = b.const('f64', TIER1_PRIO), b.const('f64', PROXY_PRIO_PENALTY)
    i0, i1, ineg1 = b.const('i32', 0), b.const('i32', 1), b.const('i32', -1)
    s_dash, s_race = fb.string('-'), fb.string('race')
    u_consts = [b.const('i32', idx) for idx in range(num_u)]
    s_consts = [b.const('i32', idx) for idx in range(num_s)]
    o_consts = [b.const('i32', idx) for idx in range(len(OWNERS))]
    k_consts = {ki: b.const('i32', ki) for ki in by_key}
    why_consts = [b.const('i32', code) for code in range(len(REJECT_WHY))]
    step_consts = {sv: b.const('f64', float(sv)) for sv in sorted(set(node_steps.values()))}
    node_strs = [fb.string(cid) for cid in nodes]
    own_strs = [fb.string(name) for name in OWNERS]
    dlsrc_strs = [fb.string(name) for name in _DLSRC_BY_OWNER]

    prev_goal, why_reg = fb.reg(st_t), fb.reg(i32)
    fb.op('Call1', dst=prev_goal, fun=sh['read_goal'], arg0=0)
    fb.op('Mov', dst=why_reg, src=why_consts[W_NONE])

    # ---- Phase 1: evaluate every unique node once
    n_owned = [fb.reg(bl) for _ in range(num_u)]
    n_legal = [fb.reg(bl) for _ in range(num_u)]
    n_rem = [fb.reg(f64) for _ in range(num_u)]
    n_grow = [fb.reg(f64) for _ in range(num_u)]
    target_set = set(targets)
    n_res_st = {tu: fb.reg(i32) for tu in targets}
    n_prox = {tu: fb.reg(bl) for tu in targets}

    for u_idx in range(num_u):
        fb.op('Bool', dst=n_legal[u_idx], value=False)
        _movs(fb, ((n_rem[u_idx], f0), (n_grow[u_idx], f1)))
        if u_idx in target_set:
            fb.op('Mov', dst=n_res_st[u_idx], src=i1)
            fb.op('Bool', dst=n_prox[u_idx], value=False)
        fb.op('Mov', dst=n_owned[u_idx], src=b.call('logic.faction.Developments.hasSelf', 2, node_strs[u_idx]))
        sk_u = _uid('nu')
        fb.op('JTrue', cond=n_owned[u_idx], offset=sk_u)
        fb.op('Call3', dst=n_legal[u_idx], fun=sh['node_legal'], arg0=1, arg1=2, arg2=node_strs[u_idx])
        fb.op('Call2', dst=n_rem[u_idx], fun=sh['node_rem'], arg0=2, arg1=node_strs[u_idx])
        fb.op('Call3', dst=n_grow[u_idx], fun=sh['node_grow'], arg0=2, arg1=node_strs[u_idx],
              arg2=step_consts[node_steps[nodes[u_idx]]])
        if u_idx in target_set:
            fb.op('Call2', dst=n_res_st[u_idx], fun=sh['res_state'], arg0=1, arg1=node_strs[u_idx])
            fb.op('Mov', dst=n_prox[u_idx], src=b.call('logic.faction.Developments.hasProxy', 2, node_strs[u_idx]))
        fb.label(sk_u)

    # ---- Phase 2: price every candidate chain once
    c_tot = [fb.reg(f64) for _ in range(num_c)]
    c_nday = [fb.reg(f64) for _ in range(num_c)]
    c_ngrow = [fb.reg(f64) for _ in range(num_c)]
    c_nleft = [fb.reg(f64) for _ in range(num_c)]
    c_bad = [fb.reg(bl) for _ in range(num_c)]
    c_next = [fb.reg(i32) for _ in range(num_c)]
    sc_mult, sc_tmp = fb.reg(f64), fb.reg(f64)
    _movs(fb, ((sc_mult, f1), (sc_tmp, f0)))

    for c_idx, (_, t_u, ch_us) in enumerate(cands):
        _movs(fb, ((c_tot[c_idx], f0), (c_nday[c_idx], f0), (c_ngrow[c_idx], f1),
                   (c_nleft[c_idx], f0), (c_next[c_idx], ineg1)))
        fb.op('Bool', dst=c_bad[c_idx], value=False)
        sk_c = _uid('ch')
        fb.op('JTrue', cond=n_owned[t_u], offset=sk_c)
        fb.op('Mov', dst=sc_mult, src=f1)
        for u_idx in ch_us:
            sk_st, ok_d, sk_nx = _uid('cs'), _uid('cd'), _uid('cn')
            fb.op('JTrue', cond=n_owned[u_idx], offset=sk_st)
            fb.op('JSGte', a=n_rem[u_idx], b=f0, offset=ok_d)
            fb.op('Bool', dst=c_bad[c_idx], value=True)
            fb.op('JAlways', offset=sk_st)
            fb.label(ok_d)
            fb.op('Mul', dst=sc_tmp, a=n_rem[u_idx], b=sc_mult)
            fb.op('Add', dst=c_tot[c_idx], a=c_tot[c_idx], b=sc_tmp)
            fb.op('Add', dst=c_nleft[c_idx], a=c_nleft[c_idx], b=f1)
            fb.op('JNotEq', a=c_next[c_idx], b=ineg1, offset=sk_nx)
            fb.op('JFalse', cond=n_legal[u_idx], offset=sk_nx)
            _movs(fb, ((c_next[c_idx], u_consts[u_idx]), (c_nday[c_idx], sc_tmp), (c_ngrow[c_idx], n_grow[u_idx])))
            fb.label(sk_nx)
            fb.op('Mul', dst=sc_mult, a=sc_mult, b=n_grow[u_idx])
            fb.label(sk_st)
        fb.label(sk_c)

    # ---- Phase 3: load & resolve all `(owner, slot)` candidates
    s_ok = [fb.reg(bl) for _ in range(num_s)]
    s_hasdl = [fb.reg(bl) for _ in range(num_s)]
    s_prev = [fb.reg(bl) for _ in range(num_s)]
    s_fin = [fb.reg(bl) for _ in range(num_s)]
    s_next = [fb.reg(i32) for _ in range(num_s)]
    s_goal = [fb.reg(i32) for _ in range(num_s)]
    s_own = [fb.reg(i32) for _ in range(num_s)]
    s_mask = [fb.reg(i32) for _ in range(num_s)]
    s_prio = [fb.reg(f64) for _ in range(num_s)]
    s_val = [fb.reg(f64) for _ in range(num_s)]
    s_eta = [fb.reg(f64) for _ in range(num_s)]
    s_nday = [fb.reg(f64) for _ in range(num_s)]
    s_ngrow = [fb.reg(f64) for _ in range(num_s)]
    s_nleft = [fb.reg(f64) for _ in range(num_s)]
    s_use = [fb.reg(f64) for _ in range(num_s)]
    s_dleft = [fb.reg(f64) for _ in range(num_s)]
    s_ev = [fb.reg(f64) for _ in range(num_s)]
    s_sc = [fb.reg(f64) for _ in range(num_s)]

    r_ki, r_tu, r_rst, r_nx = (fb.reg(i32) for _ in range(4))
    r_have, r_bad, r_prox, r_multi = (fb.reg(bl) for _ in range(4))
    r_tot, r_nd, r_ng, r_nl, r_dlsec, r_need, r_use, r_val, r_prio = (fb.reg(f64) for _ in range(9))
    for r_i in (r_ki, r_tu, r_rst, r_nx):
        fb.op('Mov', dst=r_i, src=ineg1)
    for r_b in (r_have, r_bad, r_prox, r_multi):
        fb.op('Bool', dst=r_b, value=False)
    for r_f in (r_tot, r_nd, r_ng, r_nl, r_dlsec, r_need, r_use, r_val, r_prio):
        fb.op('Mov', dst=r_f, src=f0)

    for s_idx, (o_idx, sl_idx) in enumerate(_SLOTS):
        owner_name = OWNERS[o_idx]
        for r_b in (s_ok[s_idx], s_hasdl[s_idx], s_prev[s_idx], s_fin[s_idx]):
            fb.op('Bool', dst=r_b, value=False)
        _movs(fb, (
            (s_next[s_idx], ineg1), (s_goal[s_idx], ineg1), (s_own[s_idx], o_consts[o_idx]),
            (s_mask[s_idx], b.const('i32', 1 << o_idx)), (s_ngrow[s_idx], f1), (s_sc[s_idx], fneg_inf),
            (s_prio[s_idx], f0), (s_val[s_idx], f0), (s_eta[s_idx], f0), (s_nday[s_idx], f0),
            (s_nleft[s_idx], f0), (s_use[s_idx], f0), (s_dleft[s_idx], f0), (s_ev[s_idx], f0),
        ))

        t_live, t_k, t_p, t_d, t_use, t_v, t_e = load_slot(fb, b, cx, 0, 3, owner_name, sl_idx)
        sl_done, sl_found = _uid('sld'), _uid('slf')
        fb.op('JFalse', cond=t_live, offset=sl_done)
        if owner_name in (PASSIVE, CHOAM):
            cut_arg = 4 if owner_name == PASSIVE else 5
            ok_cut = _uid('sct')
            fb.op('JFalse', cond=cut_arg, offset=ok_cut)
            _note_why(fb, why_reg, why_consts[W_CUT])
            fb.op('JAlways', offset=sl_done)
            fb.label(ok_cut)

        fb.op('ToInt', dst=r_ki, src=t_k)
        for ki_val, entries in by_key.items():
            c_idx, tgt_u = entries[0]
            nx_k = _uid('sk')
            fb.op('JNotEq', a=r_ki, b=k_consts[ki_val], offset=nx_k)
            _movs(fb, (
                (r_tu, u_consts[tgt_u]), (r_have, n_owned[tgt_u]), (r_rst, n_res_st[tgt_u]),
                (r_prox, n_prox[tgt_u]), (r_bad, c_bad[c_idx]), (r_nx, c_next[c_idx]),
                (r_tot, c_tot[c_idx]), (r_nd, c_nday[c_idx]), (r_ng, c_ngrow[c_idx]), (r_nl, c_nleft[c_idx]),
            ))
            fb.op('Bool', dst=r_multi, value=(len(cands[c_idx][2]) >= 2))
            fb.op('JAlways', offset=sl_found)
            fb.label(nx_k)
        _note_why(fb, why_reg, why_consts[W_TREE])
        fb.op('JAlways', offset=sl_done)

        fb.label(sl_found)
        for op_name, kw, wcode in (
            ('JFalse', {'cond': r_have}, W_HAVE),
            ('JNotEq', {'a': r_rst, 'b': i0}, W_HAVE),
            ('JEq', {'a': r_rst, 'b': i1}, W_CUT),
            ('JFalse', {'cond': r_bad}, W_NOSPEED),
            ('JNotEq', {'a': r_nx, 'b': ineg1}, W_CUT),
        ):
            ok_l = _uid('rok')
            fb.op(op_name, offset=ok_l, **kw)
            _note_why(fb, why_reg, why_consts[wcode])
            fb.op('JAlways', offset=sl_done)
            fb.label(ok_l)

        # Clamp use_d >= 0 and test deadline feasibility: now + (tot + use_d) * DAY <= dl.
        fb.op('Mov', dst=r_use, src=t_use)
        _clamp_lo(fb, r_use, f0)
        l_dlok, l_dlp = _uid('dlk'), _uid('dlp')
        fb.op('JSLte', a=t_d, b=f0, offset=l_dlok)
        fb.op('Sub', dst=r_dlsec, a=t_d, b=3)
        fb.op('Add', dst=r_need, a=r_tot, b=r_use)
        fb.op('Mul', dst=r_need, a=r_need, b=fday)
        fb.op('JSLte', a=r_need, b=r_dlsec, offset=l_dlp)
        _note_why(fb, why_reg, why_consts[W_LATE])
        fb.op('JAlways', offset=sl_done)
        fb.label(l_dlp)
        fb.op('Bool', dst=s_hasdl[s_idx], value=True)
        fb.op('SDiv', dst=s_dleft[s_idx], a=r_dlsec, b=fday)
        fb.label(l_dlok)

        # Normalize effective value per day (priority fallback when caller passed val_d == 0; proxy x0.5 & Tier-2 prio -5).
        l_vok, l_npx, l_npxp = _uid('vok'), _uid('npx'), _uid('npxp')
        fb.op('Mov', dst=r_prio, src=t_p)
        fb.op('Mov', dst=r_val, src=t_v)
        fb.op('JSGt', a=r_val, b=f0, offset=l_vok)
        fb.op('Sub', dst=r_val, a=r_prio, b=f20)
        _clamp_lo(fb, r_val, f1)
        fb.op('Mul', dst=r_val, a=r_val, b=fhalf)
        fb.label(l_vok)
        fb.op('JFalse', cond=r_prox, offset=l_npx)
        fb.op('Mul', dst=r_val, a=r_val, b=fhalf)
        fb.op('JSGte', a=r_prio, b=f_t1p, offset=l_npxp)
        fb.op('Sub', dst=r_prio, a=r_prio, b=f_prox_pen)
        fb.label(l_npxp)
        fb.label(l_npx)

        fb.op('Bool', dst=s_ok[s_idx], value=True)
        l_nofin = _uid('nfn')
        fb.op('JFalse', cond=r_multi, offset=l_nofin)
        fb.op('JSGt', a=r_nl, b=f1, offset=l_nofin)
        fb.op('JSLt', a=r_prio, b=f_finmin, offset=l_nofin)
        fb.op('Bool', dst=s_fin[s_idx], value=True)
        fb.label(l_nofin)
        _movs(fb, (
            (s_next[s_idx], r_nx), (s_goal[s_idx], r_tu), (s_prio[s_idx], r_prio), (s_val[s_idx], r_val),
            (s_eta[s_idx], r_tot), (s_nday[s_idx], r_nd), (s_ngrow[s_idx], r_ng),
            (s_nleft[s_idx], r_nl), (s_use[s_idx], r_use), (s_ev[s_idx], t_e),
        ))
        fb.label(sl_done)

    # Mark continuity flag `s_prev[s]` once for feasible slots whose goal matches previous `RR_GOAL`.
    goal_eq = [fb.reg(bl) for _ in range(num_u)]
    for u_idx in range(num_u):
        fb.op('Bool', dst=goal_eq[u_idx], value=False)
        if u_idx in target_set:
            neq = _uid('gq')
            fb.op('JNotEq', a=b.call('String.__compare', node_strs[u_idx], fb.dyn(prev_goal)), b=i0, offset=neq)
            fb.op('Bool', dst=goal_eq[u_idx], value=True)
            fb.label(neq)
    for s_idx in range(num_s):
        sk_p, chk_f = _uid('gp'), _uid('gf')
        fb.op('JFalse', cond=s_ok[s_idx], offset=sk_p)
        for tu in targets:
            nt = _uid('gt')
            fb.op('JNotEq', a=s_goal[s_idx], b=u_consts[tu], offset=nt)
            fb.op('Mov', dst=s_prev[s_idx], src=goal_eq[tu])
            fb.op('JAlways', offset=chk_f)
            fb.label(nt)
        fb.label(chk_f)
        # Finish-what-you-started bonus applies only when continuing the active RR_GOAL (`s_prev`),
        # preventing unstarted military branches from hitchhiking on completed prerequisites.
        fb.op('JTrue', cond=s_prev[s_idx], offset=sk_p)
        fb.op('Bool', dst=s_fin[s_idx], value=False)
        fb.label(sk_p)

    # ---- Phase 4: merge candidates sharing the same `next_node`
    r_prom = fb.reg(bl)
    fb.op('Bool', dst=r_prom, value=False)
    for i_idx in range(num_s):
        sk_i = _uid('mi')
        fb.op('JFalse', cond=s_ok[i_idx], offset=sk_i)
        for j_idx in range(i_idx + 1, num_s):
            sk_j, l_so, l_vd, l_py, l_pn, l_pe, l_de, l_pv = (
                _uid('mj'), _uid('mso'), _uid('mvd'), _uid('mpy'), _uid('mpn'), _uid('mpe'), _uid('mde'), _uid('mpv')
            )
            fb.op('JFalse', cond=s_ok[j_idx], offset=sk_j)
            fb.op('JNotEq', a=s_next[i_idx], b=s_next[j_idx], offset=sk_j)
            fb.op('Bool', dst=r_prom, value=False)
            fb.op('JSGt', a=s_prio[j_idx], b=s_prio[i_idx], offset=l_py)
            fb.op('JNotEq', a=s_prio[j_idx], b=s_prio[i_idx], offset=l_pn)
            fb.op('JSLte', a=s_val[j_idx], b=s_val[i_idx], offset=l_pn)
            fb.label(l_py)
            fb.op('Bool', dst=r_prom, value=True)
            fb.label(l_pn)
            fb.op('Or', dst=s_mask[i_idx], a=s_mask[i_idx], b=s_mask[j_idx])
            fb.op('JEq', a=s_own[i_idx], b=s_own[j_idx], offset=l_so)
            fb.op('Add', dst=s_val[i_idx], a=s_val[i_idx], b=s_val[j_idx])
            fb.op('JAlways', offset=l_vd)
            fb.label(l_so)
            fb.op('JSLte', a=s_val[j_idx], b=s_val[i_idx], offset=l_vd)
            fb.op('Mov', dst=s_val[i_idx], src=s_val[j_idx])
            fb.label(l_vd)
            fb.op('JFalse', cond=r_prom, offset=l_pe)
            _movs(fb, (
                (s_prio[i_idx], s_prio[j_idx]), (s_goal[i_idx], s_goal[j_idx]), (s_own[i_idx], s_own[j_idx]),
                (s_ev[i_idx], s_ev[j_idx]), (s_eta[i_idx], s_eta[j_idx]),
                (s_nleft[i_idx], s_nleft[j_idx]), (s_use[i_idx], s_use[j_idx]),
            ))
            fb.label(l_pe)
            fb.op('JFalse', cond=s_hasdl[j_idx], offset=l_de)
            fb.op('JFalse', cond=s_hasdl[i_idx], offset=l_de + 's')
            fb.op('JSGte', a=s_dleft[j_idx], b=s_dleft[i_idx], offset=l_de)
            fb.label(l_de + 's')
            fb.op('Bool', dst=s_hasdl[i_idx], value=True)
            fb.op('Mov', dst=s_dleft[i_idx], src=s_dleft[j_idx])
            fb.label(l_de)
            fb.op('JFalse', cond=s_prev[j_idx], offset=l_pv)
            fb.op('Bool', dst=s_prev[i_idx], value=True)
            fb.label(l_pv)
            l_fn = _uid('mfn')
            fb.op('JFalse', cond=s_fin[j_idx], offset=l_fn)
            fb.op('Bool', dst=s_fin[i_idx], value=True)
            fb.label(l_fn)
            fb.op('Bool', dst=s_ok[j_idx], value=False)
            fb.label(sk_j)
        fb.label(sk_i)

    # ---- Phase 5: score distinct candidates and pick top-1 + runner-up
    best_i, alt_i = fb.reg(i32), fb.reg(i32)
    best_sc, alt_sc = fb.reg(f64), fb.reg(f64)
    _movs(fb, ((best_i, ineg1), (alt_i, ineg1), (best_sc, fneg_inf), (alt_sc, fneg_inf)))

    for s_idx in range(num_s):
        sk_s, l_alt = _uid('sc'), _uid('sa')
        fb.op('JFalse', cond=s_ok[s_idx], offset=sk_s)
        fb.op('CallN', dst=s_sc[s_idx], fun=sh['score_cand'], args=[
            s_prio[s_idx], s_val[s_idx], s_nday[s_idx], s_use[s_idx],
            s_dleft[s_idx], s_hasdl[s_idx], s_prev[s_idx], s_fin[s_idx],
        ])
        fb.op('JSLte', a=s_sc[s_idx], b=best_sc, offset=l_alt)
        _movs(fb, ((alt_i, best_i), (alt_sc, best_sc), (best_i, s_consts[s_idx]), (best_sc, s_sc[s_idx])))
        fb.op('JAlways', offset=sk_s)
        fb.label(l_alt)
        fb.op('JSLte', a=s_sc[s_idx], b=alt_sc, offset=sk_s)
        _movs(fb, ((alt_i, s_consts[s_idx]), (alt_sc, s_sc[s_idx])))
        fb.label(sk_s)

    l_has_pick = _uid('hpk')
    fb.op('JNotEq', a=best_i, b=ineg1, offset=l_has_pick)
    why_s = fb.reg(st_t)
    fb.op('Mov', dst=why_s, src=fb.string(REJECT_WHY[0]))
    _lookup_str(fb, why_reg, why_s, why_consts, [fb.string(w) for w in REJECT_WHY], i0)
    fb.op('Call2', dst=void, fun=sh['write_none'], arg0=0, arg1=why_s)
    fb.op('Ret', ret=void)

    # ---- Phase 6: extract winner (A) & runner-up (B), run pairwise A-vs-B reprice
    fb.label(l_has_pick)

    def _alloc_cand():
        tup = (
            fb.reg(i32), fb.reg(i32), fb.reg(i32), fb.reg(i32),    # 0..3: next, goal, own, mask
            fb.reg(f64), fb.reg(f64), fb.reg(f64), fb.reg(f64),    # 4..7: prio, val, eta, nday
            fb.reg(f64), fb.reg(f64), fb.reg(f64), fb.reg(f64),    # 8..11: ngrow, nleft, use, dleft
            fb.reg(bl), fb.reg(f64), fb.reg(bl), fb.reg(bl),       # 12..15: hasdl, ev, prev, fin
        )
        _movs(fb, [(tup[idx_r], ineg1) for idx_r in (0, 1, 2, 3)]
              + [(tup[idx_r], f0) for idx_r in (4, 5, 6, 7, 9, 10, 11, 13)] + [(tup[8], f1)])
        fb.op('Bool', dst=tup[12], value=False)
        fb.op('Bool', dst=tup[14], value=False)
        fb.op('Bool', dst=tup[15], value=False)
        return tup

    w_cand, b_cand, t_cand = _alloc_cand(), _alloc_cand(), _alloc_cand()

    def _slot_tuple(s_idx):
        return (
            s_next[s_idx], s_goal[s_idx], s_own[s_idx], s_mask[s_idx],
            s_prio[s_idx], s_val[s_idx], s_eta[s_idx], s_nday[s_idx],
            s_ngrow[s_idx], s_nleft[s_idx], s_use[s_idx], s_dleft[s_idx],
            s_hasdl[s_idx], s_ev[s_idx], s_prev[s_idx], s_fin[s_idx],
        )

    for idx_r, dst_c, tag in ((best_i, w_cand, 'w'), (alt_i, b_cand, 'b')):
        done_ex = _uid(f'{tag}ex')
        fb.op('JEq', a=idx_r, b=ineg1, offset=done_ex)
        for s_idx in range(num_s):
            nx = _uid(f'{tag}x')
            fb.op('JNotEq', a=idx_r, b=s_consts[s_idx], offset=nx)
            _movs(fb, zip(dst_c, _slot_tuple(s_idx)))
            fb.op('JAlways', offset=done_ex)
            fb.label(nx)
        fb.label(done_ex)

    l_no_alt = _uid('nalt')
    fb.op('JEq', a=alt_i, b=ineg1, offset=l_no_alt)
    do_swap = fb.reg(bl)
    fb.op('CallN', dst=do_swap, fun=sh['swap_ab'], args=[
        w_cand[4], w_cand[5], w_cand[7], w_cand[6], w_cand[10], w_cand[11], w_cand[12], w_cand[8], w_cand[14],
        b_cand[4], b_cand[5], b_cand[7], b_cand[6], b_cand[10], b_cand[11], b_cand[12], b_cand[8], b_cand[14],
        w_cand[15], b_cand[15],
    ])
    fb.op('JFalse', cond=do_swap, offset=l_no_alt)
    _movs(fb, zip(t_cand, w_cand))
    _movs(fb, zip(w_cand, b_cand))
    _movs(fb, zip(b_cand, t_cand))
    fb.label(l_no_alt)

    # ---- Phase 7: resolve strings, boost ONLY `res[w_next]`, and write decision maps
    w_next_s, w_goal_s, w_own_s, alt_next_s, alt_own_s, dlsrc_s = (fb.reg(st_t) for _ in range(6))
    for r_s in (w_next_s, w_goal_s, w_own_s, alt_next_s, alt_own_s, dlsrc_s):
        fb.op('Mov', dst=r_s, src=s_dash)
    _lookup_str(fb, w_cand[0], w_next_s, u_consts, node_strs, i0)
    _lookup_str(fb, w_cand[1], w_goal_s, u_consts, node_strs, i0)
    _lookup_str(fb, w_cand[2], w_own_s, o_consts, own_strs, i0)
    _lookup_str(fb, b_cand[0], alt_next_s, u_consts, node_strs, i0)
    _lookup_str(fb, b_cand[2], alt_own_s, o_consts, own_strs, i0)

    l_dls_end = _uid('dle')
    fb.op('JFalse', cond=w_cand[12], offset=l_dls_end)
    _lookup_str(fb, w_cand[2], dlsrc_s, o_consts, dlsrc_strs, i0)
    fb.op('JNotEq', a=w_cand[2], b=o_consts[0], offset=l_dls_end)
    fb.op('JSLt', a=w_cand[4], b=furg, offset=l_dls_end)
    fb.op('Mov', dst=dlsrc_s, src=s_race)
    fb.label(l_dls_end)

    boosted = fb.reg(bl)
    fb.op('Call2', dst=boosted, fun=sh['boost_one'], arg0=1, arg1=w_next_s)
    l_bok = _uid('bok')
    fb.op('JTrue', cond=boosted, offset=l_bok)
    fb.op('Call2', dst=void, fun=sh['write_none'], arg0=0, arg1=fb.string('cut'))
    fb.op('Ret', ret=void)
    fb.label(l_bok)

    w_mask_f = fb.reg(f64)
    fb.op('ToSFloat', dst=w_mask_f, src=w_cand[3])
    fb.op('CallN', dst=void, fun=sh['write_pick'], args=[
        0, w_next_s, w_goal_s, w_own_s, alt_next_s, alt_own_s, dlsrc_s,
        w_mask_f, w_cand[13], w_cand[6], w_cand[10], w_cand[9], w_cand[11],
    ])
    return _finish(fb, void, new_ids)


# ---- public entry point

def build_research_selector(cx, helpers, new_ids):
    """Build `aimod_rsel(fac: ent.Faction, res: StringMap, dvl: Developments, now: f64) -> void`.

    Checks `areDevelopmentsBlocked(dvl)` and dispatches by faction kind to compact per-faction
    sibling helpers (`rsel_<fac>`), keeping every HL stack frame tiny (~1-10 KB).
    """
    _ = helpers
    f_res_state = _build_res_state(cx, new_ids)
    sh = {
        'res_state': f_res_state,
        'node_legal': _build_node_legal(cx, f_res_state, new_ids),
        'node_rem': _build_node_rem(cx, new_ids),
        'node_grow': _build_node_grow(cx, new_ids),
        'boost_one': _build_boost_one(cx, new_ids),
        'read_goal': _build_read_goal(cx, new_ids),
        'write_none': _build_write_none(cx, new_ids),
        'write_pick': _build_write_pick(cx, new_ids),
        'score_cand': _build_score_cand(cx, new_ids),
        'swap_ab': _build_swap_ab(cx, new_ids),
    }
    fac_fns = {name: _build_faction_select(cx, name, sh, new_ids) for name in factions()}

    f64, bl = cx.t('f64'), cx.t('bool')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('haxe.ds.StringMap'),
                 cx.t('logic.faction.Developments'), f64], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    for arg_i in (0, 1, 2):
        fb.op('JNull', reg=arg_i, offset='end')
    fb.op('JFalse', cond=b.call('logic.faction.Developments.areDevelopmentsBlocked', 2), offset='not_blk')
    fb.op('Call2', dst=void, fun=sh['write_none'], arg0=0, arg1=fb.string('blocked'))
    fb.op('JAlways', offset='end')
    fb.label('not_blk')

    f0, fhalf = b.const('f64', 0), b.const('f64', 0.5)
    cutp, cutc, tmp_f = fb.reg(bl), fb.reg(bl), fb.reg(f64)
    for r_cut, mname, lbl in ((cutp, RR_CUTP, 'cp_m'), (cutc, RR_CUTC, 'cc_m')):
        fb.op('Bool', dst=r_cut, value=False)
        fb.op('Mov', dst=tmp_f, src=f0)
        _map_val(fb, b, cx, _global_map(fb, b, cx, mname), 0, lbl, dst=tmp_f)
        fb.op('JSLt', a=tmp_f, b=fhalf, offset=lbl)
        fb.op('Bool', dst=r_cut, value=True)
        fb.label(lbl)

    fac_kind = b.cast(fb.get(0, 'kind'), 'String')
    fb.op('JNull', reg=fac_kind, offset='end')
    i0 = b.const('i32', 0)
    for name, f_fac in fac_fns.items():
        nf = _uid('rsf')
        fb.op('JNotEq', a=b.call('String.__compare', fac_kind, fb.dyn(fb.string(name))), b=i0, offset=nf)
        fb.op('CallN', dst=void, fun=f_fac, args=[0, 1, 2, 3, cutp, cutc])
        fb.op('JAlways', offset='end')
        fb.label(nf)
    fb.op('Call2', dst=void, fun=sh['write_none'], arg0=0, arg1=fb.string('none'))
    fb.label('end')
    fb.end_try(guard)
    return _finish(fb, void, new_ids)


__all__ = ['build_research_selector']
