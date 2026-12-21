"""Shared research request state, multi-slot candidate API, attribution maps, and single-pass snapshot.

Keeps the legacy 6-bit `OWNERS` mask intact while allowing up to `MAX_CANDS_PER_OWNER = 2` distinct
candidates per owner (`slot_maps`: slot 0 preserves the legacy `rr{k,p,d,t}_{owner}` names plus
metadata `rr{u,v,e}_{owner}`; slot 1 appends `1`).

Also exposes the attribution maps (`RR_DEC_*`) written by `rules/research/select.py` and read by
`rules/research/obs.py` to emit `rsteer` and sparse `rdec` decision rows, plus backward-compatible
wrappers (`post_research_request`, `withdraw_research_request`, `_post_key_reg`, `_load_owner`,
`route_objective`, `_live_row`) and `emit_snap` for single-pass runtime fact collection.
"""
from rules import bkstate as bks
from rules.bkstate import ROUTE_NAME, V_RESP
from rules.common import _age, _global_map, _log_ev, _map_val, _uid
from rules.research.catalog import (
    CAMPAIGN,
    CAP,
    CHOAM,
    DEFEND,
    GROW,
    KEYS,
    OWNERS,
    PASSIVE,
    WHY,
)
from rules.thresholds import (
    RES_AUTHORITY,
    RES_CP,
    RES_FUEL,
    RES_KNOWLEDGE,
    RES_PLASCRETE,
    RES_SOLARI,
    RR_MAX_OWNERS,
    RR_P_AUTH,
    RR_P_CAMPAIGN,
    RR_P_CAP,
    RR_P_CAP2,
    RR_P_CHOAM,
    RR_P_DEFEND,
    RR_P_GROW,
    RR_P_PASSIVE,
    RR_PASSIVE_SOON,
    RR_TTL,
)

# ---- slots and priorities

MAX_CANDS_PER_OWNER = 2  # 2 distinct candidates per owner without widening the 6-bit OWNERS mask

# Boost added to the picked development in `res` (overrides `rules.thresholds.RR_W` = 1000):
# 1e7 cuts vanilla `pickWeight(pickMapBest(..., BestCount))` hijack chance to < 1e-5.
RR_W = 10000000.0

# Local priority refinements kept alongside `rules.thresholds.RR_P_*`
RR_P_CORRINO_CORE = 48.5
RR_P_CORRINO_LATE = 41.5
RR_P_FUEL_EARLY = 51
RR_P_CAP_CAPPED = 52
RR_P_CAMPAIGN_URG = 55

# ---- global map names (faction -> value)

RR_PICK = 'rrpk'       # String: last boosted development id ('-' none); read by `rdev` and `rsteer`
RR_SERVED = 'rrsv'     # f64: bitmask of owners served by the picked chain; read by `rdev` and `rsteer`
RR_GOAL = 'rrgoal'     # String: soft intention / endpoint development id ('-' none)
RR_SEQ = 'rrseq'       # f64: per-faction monotonic pick sequence counter
RR_CUTP = 'rrcutp'     # f64: passive cut active flag (1 cut / 0 live), resolved once before boost
RR_CUTC = 'rrcutc'     # f64: choam cut active flag (1 cut / 0 live), resolved once before boost
RR_LOG = 'rrl'         # String: last logged `rsteer` signature per faction
PASSIVE_ROW = 'rpsl'   # f64: last passive-unlock state logged as `rpass` (1 live / 0 cut)
CHOAM_ROW = 'rchl'     # f64: last stake-plan state logged as `rchoam` (1 live / 0 cut)

# ---- decision attribution maps (written by select.py, read by obs.py for `rdec` / `rsteer`)

RR_DEC_WN = 'rrdw_n'     # String: winner next missing node ('-' none)
RR_DEC_WG = 'rrdw_g'     # String: winner goal / endpoint development id ('-' none)
RR_DEC_WO = 'rrdw_o'     # String: winner owner name ('-' none)
RR_DEC_AN = 'rrda_n'     # String: runner-up different next missing node ('-' none)
RR_DEC_AO = 'rrda_o'     # String: runner-up owner name ('-' none)
RR_DEC_EV = 'rrde'       # f64: winner evidence code (0 none)
RR_DEC_ETA = 'rrdt'      # f64: winner chain ETA in days (0 none)
RR_DEC_USE = 'rrdu'      # f64: predicted days to first use (0 immediate / none)
RR_DEC_DLSRC = 'rrdd'    # String: deadline source ('-' none, 'race', 'vol', 'siege', ...)
RR_DEC_WHY = 'rrdy'      # String: decision / rejection / release reason ('pick', 'none', 'have', 'late', ...)
RR_DEC_SIG = 'rrds'      # String: last logged `rdec` signature per faction
RR_DEC_N = 'rrdn'        # f64: unresearched chain items left of the pick (for `rsteer.n`)
RR_DEC_DL = 'rrdl'       # f64: days left to the winner's deadline (for `rsteer.dl`)


# ---- per-(owner, slot) map naming

def _rr(field, owner, slot=0):
    """Global map name for one field of `(owner, slot)`: slot 0 keeps `rr{f}_{o}`, slot 1 uses `rr{f}_{o}1`."""
    suf = '' if slot == 0 else str(slot)
    return f'rr{field}_{owner}{suf}'


def slot_maps(owner, slot=0):
    """Return `(k_map, p_map, d_map, u_map, v_map, e_map, t_map)` for `(owner, slot)`.

    Slot 0 preserves legacy `rr{k,p,d,t}_{owner}` plus new metadata `rr{u,v,e}_{owner}`;
    slot 1 uses `rr{k,p,d,u,v,e,t}_{owner}1`.
    """
    if owner not in OWNERS or not isinstance(slot, int) or isinstance(slot, bool) or not 0 <= slot < MAX_CANDS_PER_OWNER:
        raise ValueError(f'research state: invalid candidate slot ({owner!r}, {slot!r})')
    return tuple(_rr(f, owner, slot) for f in ('k', 'p', 'd', 'u', 'v', 'e', 't'))


# ---- candidate emitters

def lit(v):
    """Explicit float literal marker for `post_candidate` numeric fields (avoids int/register ambiguity)."""
    return float(v)


def _to_f64(fb, b, cx, val):
    """Convert `None`, `bool`, `float` literal, or an `f64`/`i32` HL register to an `f64` register.

    Because `FB.reg()` returns plain Python `int`, numeric constants must be passed as `float`
    (e.g. `0.0`, `45.0`, `lit(ki)`) or `b.const('f64', ...)`; a plain `int` is treated as an HL
    register index and checked against `fb.regs` to prevent silent register/literal collisions.
    """
    if val is None:
        return b.const('f64', 0)
    if isinstance(val, bool):
        return b.const('f64', 1 if val else 0)
    if isinstance(val, float):
        return b.const('f64', val)
    if isinstance(val, int):
        f64, i32 = cx.t('f64'), cx.t('i32')
        if not 0 <= val < len(fb.regs):
            raise ValueError(
                f'research state: expected f64/i32 register or float literal, got int {val} (nregs={len(fb.regs)})'
            )
        rt = fb.regs[val]
        if rt == f64:
            return val
        if rt == i32:
            r = fb.reg(f64)
            fb.op('ToSFloat', dst=r, src=val)
            return r
        raise ValueError(
            f'research state: register {val} has type {rt}, expected f64/i32 (pass float/lit(...) for a constant)'
        )
    raise TypeError(f'research state: unsupported candidate field value {val!r}')


def post_candidate(fb, b, cx, fac, owner, slot, key_idx, prio, dl, use_d, val_d, ev_code, now):
    """Emit: write candidate slot `(owner, slot)` for faction register `fac`.

    `key_idx` accepts a `Key` namedtuple (resolved via `rules.research.catalog.KEYS`), a `float`
    literal (`float(ki)` / `lit(ki)`), or an `f64`/`i32` HL register.
    `prio`, `dl`, `use_d`, `val_d`, `ev_code` each accept `None` (0.0), a `float` literal, or an
    `f64`/`i32` HL register. `now` is the `f64` game-time register.
    """
    k_map, p_map, d_map, u_map, v_map, e_map, t_map = slot_maps(owner, slot)
    if hasattr(key_idx, 'kind') and hasattr(key_idx, 'ref'):
        if key_idx not in KEYS:
            raise ValueError(f'research candidate: {key_idx} is not in KEYS')
        kr = b.const('f64', KEYS.index(key_idx))
    else:
        kr = _to_f64(fb, b, cx, key_idx)
    pr = _to_f64(fb, b, cx, prio)
    dr = _to_f64(fb, b, cx, dl)
    ur = _to_f64(fb, b, cx, use_d)
    vr = _to_f64(fb, b, cx, val_d)
    er = _to_f64(fb, b, cx, ev_code)
    fd = fb.dyn(fac)
    for mname, reg in ((k_map, kr), (p_map, pr), (d_map, dr), (u_map, ur), (v_map, vr), (e_map, er), (t_map, now)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mname), fd, fb.dyn(reg))


def clear_slot(fb, b, cx, fac, owner, slot):
    """Emit: withdraw a single candidate slot `(owner, slot)` for faction `fac`."""
    t_map = slot_maps(owner, slot)[6]
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, t_map), fb.dyn(fac))


def clear_owner_slots(fb, b, cx, fac, owner):
    """Emit: withdraw all candidate slots (`0 .. MAX_CANDS_PER_OWNER - 1`) for `(fac, owner)`."""
    if owner not in OWNERS:
        raise ValueError(f'research state: unknown owner {owner!r}')
    fd = fb.dyn(fac)
    for slot in range(MAX_CANDS_PER_OWNER):
        t_map = slot_maps(owner, slot)[6]
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, t_map), fd)


def load_slot(fb, b, cx, fac, now, owner, slot=0):
    """Emit: load `(live, k, p, d, u, v, e)` registers for `(owner, slot)` when posted within `RR_TTL` s.

    Missing metadata maps (`u`, `v`, `e`) default to `0.0` without clearing `live`, so legacy writers
    that only populate `(k, p, d, t)` remain readable.
    """
    k_map, p_map, d_map, u_map, v_map, e_map, t_map = slot_maps(owner, slot)
    f64 = cx.t('f64')
    live = fb.reg(cx.t('bool'))
    k, p, d, u, v, e = (fb.reg(f64) for _ in range(6))
    f0 = b.const('f64', 0)
    fb.op('Bool', dst=live, value=False)
    for r in (k, p, d, u, v, e):
        fb.op('Mov', dst=r, src=f0)
    skip = _uid('rro')
    age = _age(fb, b, cx, _global_map(fb, b, cx, t_map), fac, now, skip)
    fb.op('JSGt', a=age, b=b.const('f64', RR_TTL), offset=skip)
    for mname, reg in ((k_map, k), (p_map, p), (d_map, d)):
        _map_val(fb, b, cx, _global_map(fb, b, cx, mname), fac, skip, reg)
    for mname, reg in ((u_map, u), (v_map, v), (e_map, e)):
        miss = _uid('rrm')
        _map_val(fb, b, cx, _global_map(fb, b, cx, mname), fac, miss, reg)
        fb.label(miss)
    fb.op('Bool', dst=live, value=True)
    fb.label(skip)
    return live, k, p, d, u, v, e


# ---- backward-compatible request & shared helper API

def post_research_request(fb, b, cx, fac, owner, key, pri, dl, now):
    """Legacy slot-0 post: owner asks `fac` for `key` (`KEYS` entry or int index) at priority register
    `pri` (f64) with absolute game-second deadline `dl` (f64; `None` or 0 = none). Clears slot 1."""
    if owner not in OWNERS:
        raise ValueError(f'research request: {owner!r} is not in OWNERS')
    if isinstance(key, int) and not isinstance(key, bool):
        ki = key
    else:
        if key not in KEYS:
            raise ValueError(f'research request: {key} is not in KEYS (rules/research/catalog.py)')
        ki = KEYS.index(key)
    _post_key_reg(fb, b, cx, fac, owner, b.const('f64', ki), pri, dl, now)


def _post_key_reg(fb, b, cx, fac, owner, kreg, pri, dl, now):
    """Legacy slot-0 post with the KEYS index already in `f64` register `kreg`; clears slot 1."""
    post_candidate(fb, b, cx, fac, owner, 0, kreg, pri, dl, 0.0, 0.0, 0.0, now)
    for slot in range(1, MAX_CANDS_PER_OWNER):
        clear_slot(fb, b, cx, fac, owner, slot)


def withdraw_research_request(fb, b, cx, fac, owner):
    """Legacy withdraw: clears all candidate slots for `(fac, owner)`."""
    clear_owner_slots(fb, b, cx, fac, owner)


def _load_owner(fb, b, cx, fac, now, owner):
    """Legacy slot-0 loader: `(live, k, p, d)` registers for `owner` posted within `RR_TTL` s."""
    live = fb.reg(cx.t('bool'))
    k, p, d = (fb.reg(cx.t('f64')) for _ in range(3))
    f0 = b.const('f64', 0)
    fb.op('Bool', dst=live, value=False)
    for r in (k, p, d):
        fb.op('Mov', dst=r, src=f0)
    skip = _uid('rro')
    age = _age(fb, b, cx, _global_map(fb, b, cx, _rr('t', owner, 0)), fac, now, skip)
    fb.op('JSGt', a=age, b=b.const('f64', RR_TTL), offset=skip)
    for field, reg in (('k', k), ('p', p), ('d', d)):
        _map_val(fb, b, cx, _global_map(fb, b, cx, _rr(field, owner, 0)), fac, skip, reg)
    fb.op('Bool', dst=live, value=True)
    fb.label(skip)
    return live, k, p, d


def route_objective(fb, b, cx, fac, no):
    """Jump to `no` unless faction register `fac` grows its own Hegemony route (victory response != none
    and `bkrt` == 'heg'). Kept for `rules/annex/focus.py` and `rules/econ.py`."""
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_RESP), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=no)
    resp = b.cast(rv, 'String')
    yes = _uid('rtl')
    for lit_s in ('lead', 'accelerate', 'intervene', 'disrupt', 'deny'):
        fb.op('JEq', a=b.call('String.__compare', resp, fb.dyn(fb.string(lit_s))), b=b.const('i32', 0), offset=yes)
    fb.op('JAlways', offset=no)
    fb.label(yes)
    rt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, ROUTE_NAME), fb.dyn(fac))
    fb.op('JNull', reg=rt, offset=no)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(rt, 'String'), fb.dyn(fb.string('heg'))), b=b.const('i32', 0),
          offset=no)


def _live_row(fb, b, cx, helpers, fac, st, row_map, event, field):
    """Log `event` (`f`, `field` = `f64` register `st`) once when `st` differs from `row_map[fac]`."""
    f64 = cx.t('f64')
    lm = _global_map(fb, b, cx, row_map)
    lv, last = b.call('haxe.ds.ObjectMap.get', lm, fb.dyn(fac)), fb.reg(f64)
    fb.op('Mov', dst=last, src=b.const('f64', -1))
    nl, same = _uid('rcl'), _uid('rcs')
    fb.op('JNull', reg=lv, offset=nl)
    fb.op('SafeCast', dst=last, src=lv)
    fb.label(nl)
    fb.op('JEq', a=st, b=last, offset=same)
    b.call('haxe.ds.ObjectMap.set', lm, fb.dyn(fac), fb.dyn(st))
    _log_ev(fb, b, cx, helpers, event, [('f', fb.get(fac, 'kind')), (field, st)])
    fb.label(same)


# ---- single-pass runtime snapshot for producers.py and defend.py

SNAP_KEYS = (
    'sol', 'sol_net', 'pc_net', 'kn_net', 'au', 'au_net',
    'fc_net', 'fc_cap', 'cp_cap', 'cp_free', 'cp_used',
    'structs', 'plan_lvl', 'plan_vol', 'base_siege',
)


class ResearchSnap(dict):
    """Dict of HL registers produced by `emit_snap`, supporting both `snap['sol']` and `snap.sol`."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc


def emit_snap(fb, b, cx, fac, st, now):
    """Single-pass snapshot reading common runtime facts for `fac` into a `ResearchSnap` dict of HL registers.

    Register types:
      f64:  sol, sol_net, pc_net, kn_net, au, au_net, fc_net, fc_cap, cp_cap, cp_free, cp_used
      i32:  structs, plan_lvl
      bool: plan_vol, base_siege
    """
    _ = (st, now)
    c_sol = b.const('i32', RES_SOLARI)
    c_pc = b.const('i32', RES_PLASCRETE)
    c_kn = b.const('i32', RES_KNOWLEDGE)
    c_au = b.const('i32', RES_AUTHORITY)
    c_fc = b.const('i32', RES_FUEL)
    c_cp = b.const('i32', RES_CP)

    sol = b.call('ent.Faction.getResource', fac, c_sol)
    sol_net = b.call('ent.Faction.getCachedResNetProd', fac, c_sol)
    pc_net = b.call('ent.Faction.getCachedResNetProd', fac, c_pc)
    kn_net = b.call('ent.Faction.getCachedResNetProd', fac, c_kn)
    au = b.call('ent.Faction.getResource', fac, c_au)
    au_net = b.call('ent.Faction.getCachedResNetProd', fac, c_au)
    fc_net = b.call('ent.Faction.getCachedResNetProd', fac, c_fc)
    fc_cap = b.call('ent.Faction.getCachedResProd', fac, c_fc)
    cp_cap = b.call('ent.Faction.getCachedResProd', fac, c_cp)
    cp_free = b.call('ent.Faction.getCachedResNetProd', fac, c_cp)
    cp_used = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=cp_used, a=cp_cap, b=cp_free)

    structs = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=structs, src=b.const('i32', 0))
    vst = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    ns = _uid('rsst')
    fb.op('JNull', reg=vst, offset=ns)
    fb.op('Mov', dst=structs, src=b.field(vst, 'length'))
    fb.label(ns)

    plan_lvl = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=plan_lvl, src=b.const('i32', 0))
    nlv = _uid('rspl')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PLAN_LEVEL), fac, nlv, dst=plan_lvl, typ='i32')
    fb.label(nlv)

    plan_vol = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=plan_vol, value=False)
    nvl = _uid('rspv')
    bks.plan_voluntary(fb, b, cx, fac, nvl)
    fb.op('Bool', dst=plan_vol, value=True)
    fb.label(nvl)

    base_siege = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=base_siege, value=False)
    bsy, bsd = _uid('rsby'), _uid('rsbd')
    bks.own_base_siege(fb, b, cx, fac, bsy)
    fb.op('JAlways', offset=bsd)
    fb.label(bsy)
    fb.op('Bool', dst=base_siege, value=True)
    fb.label(bsd)

    return ResearchSnap({
        'sol': sol,
        'sol_net': sol_net,
        'pc_net': pc_net,
        'kn_net': kn_net,
        'au': au,
        'au_net': au_net,
        'fc_net': fc_net,
        'fc_cap': fc_cap,
        'cp_cap': cp_cap,
        'cp_free': cp_free,
        'cp_used': cp_used,
        'structs': structs,
        'plan_lvl': plan_lvl,
        'plan_vol': plan_vol,
        'base_siege': base_siege,
    })


__all__ = [
    'MAX_CANDS_PER_OWNER',
    'OWNERS', 'CAMPAIGN', 'GROW', 'PASSIVE', 'DEFEND', 'CAP', 'CHOAM',
    'WHY',
    'RR_W', 'RR_TTL', 'RR_MAX_OWNERS',
    'RR_P_CAMPAIGN', 'RR_P_GROW', 'RR_P_PASSIVE', 'RR_P_CHOAM',
    'RR_P_CAP', 'RR_P_CAP2', 'RR_P_DEFEND', 'RR_P_AUTH', 'RR_PASSIVE_SOON',
    'RR_P_CORRINO_CORE', 'RR_P_CORRINO_LATE', 'RR_P_FUEL_EARLY', 'RR_P_CAP_CAPPED', 'RR_P_CAMPAIGN_URG',
    'RR_PICK', 'RR_SERVED', 'RR_GOAL', 'RR_SEQ', 'RR_CUTP', 'RR_CUTC', 'RR_LOG',
    'PASSIVE_ROW', 'CHOAM_ROW',
    'RR_DEC_WN', 'RR_DEC_WG', 'RR_DEC_WO', 'RR_DEC_AN', 'RR_DEC_AO',
    'RR_DEC_EV', 'RR_DEC_ETA', 'RR_DEC_USE', 'RR_DEC_DLSRC', 'RR_DEC_WHY', 'RR_DEC_SIG',
    'RR_DEC_N', 'RR_DEC_DL',
    '_rr', 'slot_maps', 'lit',
    'post_candidate', 'clear_slot', 'clear_owner_slots', 'load_slot',
    'post_research_request', '_post_key_reg', 'withdraw_research_request', '_load_owner',
    'route_objective', '_live_row',
    'SNAP_KEYS', 'ResearchSnap', 'emit_snap',
]
