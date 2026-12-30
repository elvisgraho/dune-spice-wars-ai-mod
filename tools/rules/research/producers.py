"""Research candidate producers (`build_research_producers` -> HL helper `aimod_rprod`).

Evaluates the shared runtime snapshot once (`emit_snap`), resolves `passive_live` and `choam_live`
in a single pass (caching `RR_CUTP`/`RR_CUTC` and cutting inactive nodes from `res`), and populates
multi-slot (`0..1`) candidate offers via declarative `ProdOffer` tables across `passive`, `choam`,
`cap`, `campaign`, and `grow` (assassination, Political Governor lane, and `factions/research.py` `PLANS`).
"""
from dataclasses import dataclass
from typing import Callable

from rules import bkstate as bks
from rules.annexstamp import auth_bound
from rules.armyclaims import _bk_target
from rules.bkstate import DAY, ETA_MAX, REAL_ETA
from rules.building_policy import emit_dfuel_active, emit_fac_upg_count
from rules.common import B, FB, _age, _global_map, _map_val, _ratio, _state, _uid
from rules.doctrine import _is_fac
from rules.factions.research import (
    ECON_MULT_PRIO, EV_GROW_CORE, EV_GROW_CORR_CORE, EV_GROW_CORR_LATE, EV_GROW_ECON,
    EV_GROW_MONUMENT, EV_GROW_OPP, Growth, PLANS, WORKSHOP_DAYS,
)
from rules.hegfinish import VH_CAPS, VH_SPECIAL, VH_VALS
from rules.research.catalog import (
    BONUS, BUILDINGS, CAMPAIGN, CAP, CHOAM, CHOAM_TECHS, COMMAND_POST, FACTION_CATALOG,
    FUSION_PLANT, GROW, KEYS, LANDSRAAD_QUARTERS, PASSIVE, K_ASN_CELL, K_ASN_UNIT, K_AUTH_PROP,
    K_CHOAM_SUP, K_CMD_POST, K_CP5, K_EQUIP_SLOT, K_FUSION, K_GRIDEX, K_HIGH_CMD, K_INTEL_NET,
    K_LANDSRAAD_Q, K_MIL_THREAT, K_POL_STR, K_SIEGE, K_WORKSHOP,
    candidates, effect_gain, factions,
)
from rules.research.state import (
    CHOAM_ROW, PASSIVE_ROW, RR_CUTC, RR_CUTP,
    RR_P_AUTH, RR_P_CAMPAIGN, RR_P_CAMPAIGN_URG, RR_P_CAP, RR_P_CAP2,
    RR_P_CAP_CAPPED, RR_P_CHOAM, RR_P_CORRINO_LATE,
    RR_P_FUEL_EARLY, RR_P_GROW, RR_P_PASSIVE, RR_PASSIVE_SOON,
    _live_row, clear_owner_slots, clear_slot, emit_snap, lit, post_candidate,
)
from rules.thresholds import CH_FINISH, CH_PLAN, CH_PLAN_TTL, CN_RES_STANDING
from rules.victory import VK_RAW, VP_ASM_D, VP_ASM_MIN_D

# ---- producer thresholds

CHOAM_REQ_MIN_SHARES, CHOAM_REQ_DEEP_SHARES = 0.10, 0.25
CHOAM_REQ_MAX_ETA, CHOAM_REQ_MIN_SOL = 90.0, 2000.0
VOL_MATURE_STRUCTS = 7
CAP_FUEL_MIN, CAP_MIL_THREAT_FC, CAP_FUEL_EARLY, CAP_FUEL_TIGHT = 25.0, 8.0, 10.0, 2.0
CAP_FUEL_MIN_STRUCTS, CAP_FUEL_EARLY_STRUCTS = 3, 5
CAP_FUEL_PRE_PRIO, CAP_FUEL_EARLY_SOL_NET, CAP_FUEL_EARLY_SOL = 43.5, 40.0, 600.0
FUEL_TECH_DFUEL_NET, FUEL_TECH_MIL_BONUS, FUEL_TECH_MKT_BONUS, FUEL_TECH_CUT_FLOOR = 10.0, 600.0, 500.0, -500.0
CAP_HC_PEACE_PRIO, CAP_CP5_EARLY_STRUCTS, CAP_CP5_EARLY_PRIO = 46.0, 5, 49.5
GRIDEX_MIN_STRUCTS, GRIDEX_MAX_SOL_NET = 6, 200.0
PREP_MIN_STRUCTS, PREP_MIN_CP_USED = 6, 30.0
PASSIVE_OWNED_STRUCTS, PASSIVE_OWNED_PRIO, PASSIVE_OWNED_VAL = 5, 52.5, 60.0
ASN_SPY_PRIO, ASN_CELL_PRIO, ASN_CELL_SPEC_PRIO = 49.5, 49.0, 46.5
ASN_SPY_VAL, ASN_CELL_VAL = 64.0, 62.0
GOV_STAND_GOAL, GOV_INF_CAP_GOAL = 450.0, 500.0
GOV_INTEL_PRIO, GOV_LQ_PRIO, GOV_POL_PRIO = 50.0, 49.5, 49.0
GOV_INTEL_VAL, GOV_LQ_VAL, GOV_POL_VAL = 64.0, 62.0, 58.0

# ---- evidence codes (`ev_code` written to `rre_*` and surfaced in `rdec.ev`)

EV_NONE, EV_PASSIVE_SPEC, EV_CHOAM_PLAN = 0.0, 1.0, 2.0
EV_CAP_CP, EV_CAP_FUEL, EV_CAP_FUEL_EARLY, EV_CAP_CMD, EV_CAP_AUTH = 10.0, 11.0, 12.0, 13.0, 14.0
EV_CAMP_URG, EV_CAMP_ACTIVE, EV_CAMP_PREP = 20.0, 21.0, 22.0
EV_GROW_ASN, EV_GROW_GOV = 36.0, 37.0

# ---- CDB-derived build durations & derived priority tiers

_CMD_POST_DAYS = float(BUILDINGS[COMMAND_POST]['build_days'])
_FUSION_DAYS = float(BUILDINGS[FUSION_PLANT]['build_days'])
_LQ_DAYS = float(BUILDINGS[LANDSRAAD_QUARTERS]['build_days'])
_VOL_LO_PRIO = float(max(1, RR_P_CHOAM - 1))
_VOL_MAT_SIEGE_PRIO = float(RR_P_GROW + 5)
_VOL_MAT_GEAR_PRIO = float(RR_P_GROW + 3)
_AUTH_CAP_PRIO = float(max(RR_P_CAP2, RR_P_AUTH))

# ---- declarative producer offer specs (mirrors rules/factions/research.py `Offer`)


@dataclass(frozen=True)
class ProdOffer:
    """Declarative offer row for CAP / CAMPAIGN / ASN / GOV producer tables.

    `priority`, `deadline`, `use_days`, `value`, `evidence` accept float literals (auto-pooled
    in `_Scratch`) or string names of dynamic `f64` registers in `env`.
    """
    key: int
    priority: float | str
    use_days: float | str
    value: float | str
    evidence: float | str
    deadline: float | str = 0.0
    cond: str | None = None
    cat_flag: str | None = None
    kind: int | None = None
    not_kind: int | None = None
    guard: Callable | None = None
    post_emit: Callable | None = None


@dataclass(frozen=True)
class LivePassSpec:
    """Declarative single-pass live/cut/post descriptor shared by `passive` and `choam`."""
    owner: str
    cut_map: str
    row_map: str
    ev_tag: str
    ev_field: str
    key: int
    use_days: float
    evidence: float
    cut_techs: tuple[str, ...]


FUEL_TECH_BOOSTS = (
    ('MilitaryThreat', FUEL_TECH_MIL_BONUS),
    ('EnergyMarkets', FUEL_TECH_MKT_BONUS),
)
_PASSIVE_SPEC = LivePassSpec(
    PASSIVE, RR_CUTP, PASSIVE_ROW, 'rpass', 'live', K_WORKSHOP, WORKSHOP_DAYS, EV_PASSIVE_SPEC,
    tuple(sorted({t for fn in factions() for t, _ in candidates(fn, KEYS[K_WORKSHOP])})),
)
_CHOAM_SPEC = LivePassSpec(
    CHOAM, RR_CUTC, CHOAM_ROW, 'rchoam', 'plan', K_CHOAM_SUP, 0.0, EV_CHOAM_PLAN, CHOAM_TECHS,
)


def _cap_upkeep_guard(fb, b, cx, s, env, skip):
    snap = env['snap']
    fb.op('JSLt', a=snap.cp_used, b=s.f(30.0), offset=skip)
    fb.op('JSGte', a=snap.sol_net, b=s.f(45.0), offset=skip)


def _cap_s1_cmd_guard(fb, b, cx, s, env, skip):
    ok_ec = _uid('rsec')
    fb.op('JTrue', cond=env['capped'], offset=ok_ec)
    fb.op('JSLt', a=env['snap'].cp_used, b=s.f(30.0), offset=skip)
    fb.label(ok_ec)


def _cap_hc_auth_lift(fb, b, cx, s, cat, env, sl):
    if not cat['has_auth_prop']:
        return
    n_ha = _uid('rcha')
    fb.op('JFalse', cond=env['auth_b'], offset=n_ha)
    fb.op('JSGte', a=sl[2], b=s.f(_AUTH_CAP_PRIO), offset=n_ha)
    fb.op('Mov', dst=sl[2], src=s.f(_AUTH_CAP_PRIO))
    fb.label(n_ha)


CAP_SLOT0_OFFERS = (
    ProdOffer(K_CP5, RR_P_CAP_CAPPED, 0.0, 65.0, EV_CAP_CP, cond='capped', kind=1),
    ProdOffer(K_FUSION, 'f_pri', _FUSION_DAYS, 'f_val', 'f_ev', cat_flag='has_fusion', cond='dfuel_need', kind=2),
    ProdOffer(K_MIL_THREAT, RR_P_FUEL_EARLY, 0.0, 56.0, EV_CAP_FUEL_EARLY, cat_flag='has_mil_threat', cond='dfuel_mt', kind=2),
    ProdOffer(K_CP5, CAP_CP5_EARLY_PRIO, 0.0, 58.0, EV_CAP_CP, cond='cp5_early', kind=1),
    ProdOffer(K_CMD_POST, RR_P_CAP, _CMD_POST_DAYS, 46.0, EV_CAP_CMD, cat_flag='cp5_splits_cmd_post', cond='capped', kind=3),
    ProdOffer(K_HIGH_CMD, 'hc_pri', 0.0, 'hc_val', EV_CAP_CP, cond='capped', kind=4, post_emit=_cap_hc_auth_lift),
    ProdOffer(K_CMD_POST, RR_P_CAP, _CMD_POST_DAYS, 40.0, EV_CAP_CMD, guard=_cap_upkeep_guard, kind=3),
)
CAP_SLOT1_OFFERS = (
    ProdOffer(K_FUSION, 'f_pri', _FUSION_DAYS, 'f_val', 'f_ev', cat_flag='has_fusion', not_kind=2, cond='dfuel_need'),
    ProdOffer(K_MIL_THREAT, RR_P_FUEL_EARLY, 0.0, 56.0, EV_CAP_FUEL_EARLY, cat_flag='has_mil_threat', not_kind=2, cond='dfuel_mt'),
    ProdOffer(K_CP5, CAP_CP5_EARLY_PRIO, 0.0, 58.0, EV_CAP_CP, not_kind=1, cond='cp5_early'),
    ProdOffer(K_CMD_POST, RR_P_CAP, _CMD_POST_DAYS, 42.0, EV_CAP_CMD, cat_flag='cp5_splits_cmd_post', not_kind=3, guard=_cap_s1_cmd_guard),
    ProdOffer(K_AUTH_PROP, RR_P_AUTH, 0.0, 30.0, EV_CAP_AUTH, cat_flag='has_auth_prop', not_kind=4, cond='auth_b'),
    ProdOffer(K_HIGH_CMD, RR_P_CAP2, 0.0, 35.0, EV_CAP_CP, not_kind=4, cond='capped'),
)
CAMPAIGN_SLOT0_OFFERS = (
    ProdOffer(K_SIEGE, 'pri_s', 'use_s', 'val_s', 'ev_c', deadline='dl_s', cat_flag='has_siege', cond='want_siege'),
)
CAMPAIGN_SLOT1_OFFERS = (
    ProdOffer(K_EQUIP_SLOT, 'pri_g', 2.0, 'val_g', 'ev_c', deadline='dl_g'),
)
ASN_SLOT0_OFFERS = (
    ProdOffer(K_ASN_UNIT, ASN_SPY_PRIO, 0.0, ASN_SPY_VAL, EV_GROW_ASN, cond='asn_act'),
)
ASN_GOV_SLOT1_OFFERS = (
    ProdOffer(K_ASN_CELL, 'asn_cell_pri', 0.0, ASN_CELL_VAL, EV_GROW_ASN, cond='asn_act'),
    ProdOffer(K_INTEL_NET, GOV_INTEL_PRIO, 0.0, GOV_INTEL_VAL, EV_GROW_GOV, cond='gov_stand'),
    ProdOffer(K_LANDSRAAD_Q, GOV_LQ_PRIO, _LQ_DAYS, GOV_LQ_VAL, EV_GROW_GOV, cond='gov_lq'),
    ProdOffer(K_POL_STR, GOV_POL_PRIO, 0.0, GOV_POL_VAL, EV_GROW_GOV, cond='gov_inf'),
)
_ALL_OFFER_TABLES = (
    CAP_SLOT0_OFFERS, CAP_SLOT1_OFFERS, CAMPAIGN_SLOT0_OFFERS, CAMPAIGN_SLOT1_OFFERS,
    ASN_SLOT0_OFFERS, ASN_GOV_SLOT1_OFFERS,
)
_BASE_FLOATS = (
    0.0, 1.0, 2.0, 20.0, 22.0, 25.0, 30.0, 32.0, 34.0, 38.0, 44.0, 45.0, 46.0, 48.0, 52.0, 58.0, 65.0, 80.0, 95.0,
    DAY, ETA_MAX, RR_P_PASSIVE, RR_P_CHOAM, RR_P_CAP, RR_P_CAP2, RR_P_CAP_CAPPED, RR_P_FUEL_EARLY,
    RR_P_CAMPAIGN, RR_P_CAMPAIGN_URG, RR_P_GROW, _VOL_LO_PRIO, _VOL_MAT_SIEGE_PRIO, _VOL_MAT_GEAR_PRIO, _AUTH_CAP_PRIO,
    CAP_FUEL_MIN, CAP_MIL_THREAT_FC, CAP_FUEL_EARLY, CAP_FUEL_TIGHT, CAP_FUEL_PRE_PRIO, CAP_FUEL_EARLY_SOL_NET,
    CAP_FUEL_EARLY_SOL, CAP_HC_PEACE_PRIO, FUEL_TECH_DFUEL_NET, FUEL_TECH_CUT_FLOOR, GRIDEX_MAX_SOL_NET,
    PREP_MIN_CP_USED, PASSIVE_OWNED_PRIO, PASSIVE_OWNED_VAL, ASN_CELL_PRIO, ASN_CELL_SPEC_PRIO,
    CHOAM_REQ_MIN_SHARES, CHOAM_REQ_DEEP_SHARES, CHOAM_REQ_MAX_ETA, CHOAM_REQ_MIN_SOL, VP_ASM_D, VP_ASM_MIN_D,
    EV_NONE, EV_PASSIVE_SPEC, EV_CHOAM_PLAN, EV_CAP_FUEL, EV_CAP_FUEL_EARLY, EV_CAMP_URG, EV_CAMP_ACTIVE, EV_CAMP_PREP,
)


class _Scratch:
    """Unconditionally initialized constants, string pool, and 2-slot candidate registers."""

    def __init__(self, fb, b, cx):
        f64, bl = cx.t('f64'), cx.t('bool')
        all_f = {float(v) for v in _BASE_FLOATS} | {float(ki) for ki in range(len(KEYS))}
        all_f.update(float(bonus) for _, bonus in FUEL_TECH_BOOSTS)
        for tbl in _ALL_OFFER_TABLES:
            for o in tbl:
                all_f.update(float(v) for v in (o.priority, o.deadline, o.use_days, o.value, o.evidence)
                             if isinstance(v, (int, float)))
        for plan in PLANS.values():
            for o in (*plan.foundations, *plan.opportunities, *plan.fallbacks):
                all_f.update(map(float, (o.priority, o.use_days, o.value, o.evidence)))
                if o.low_income:
                    all_f.update(map(float, o.low_income))
        self.fc = {v: b.const('f64', v) for v in sorted(all_f)}
        self.f0, self.f1 = self.fc[0.0], self.fc[1.0]
        self.i0, self.i1 = b.const('i32', 0), b.const('i32', 1)
        self.s0 = (fb.reg(bl),) + tuple(fb.reg(f64) for _ in range(6))
        self.s1 = (fb.reg(bl),) + tuple(fb.reg(f64) for _ in range(6))
        _reset_slots(fb, self)
        devs = set(CHOAM_TECHS) | {cid for cid, _ in FUEL_TECH_BOOSTS}
        devs.update(t for fn in factions() for key in KEYS for t, _ in candidates(fn, key))
        self.strs = {cid: fb.string(cid) for cid in sorted(devs)}

    def f(self, v):
        return self.fc[float(v)]

    def str(self, cid):
        return self.strs[cid]


def _reset_slots(fb, s):
    for sl in (s.s0, s.s1):
        fb.op('Bool', dst=sl[0], value=False)
        for reg in sl[1:]:
            fb.op('Mov', dst=reg, src=s.f0)


def _movs(fb, s, *pairs):
    for dst, val in pairs:
        fb.op('Mov', dst=dst, src=s.f(val))


def _set_flag(fb, op, a, rhs, dst):
    """Set `dst = True` unless jump opcode `op(a, rhs)` skips it."""
    skip = _uid('rfl')
    fb.op(op, a=a, b=rhs, offset=skip)
    fb.op('Bool', dst=dst, value=True)
    fb.label(skip)


def _set_flag_map(fb, b, cx, map_name, key, dst):
    skip = _uid('rfm')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, map_name), fb.dyn(key)), offset=skip)
    fb.op('Bool', dst=dst, value=True)
    fb.label(skip)


def _src_f64(fb, cx, s, val):
    if isinstance(val, float):
        return s.fc[val]
    if isinstance(val, int) and not isinstance(val, bool):
        if not 0 <= val < len(fb.regs) or fb.regs[val] != cx.t('f64'):
            raise ValueError(f'producers: expected f64 reg or float literal, got {val!r}')
        return val
    raise TypeError(f'producers: unsupported f64 source {val!r}')


def _resolve_f64(val, env):
    return env[val] if isinstance(val, str) else lit(val)


def _set_slot(fb, cx, sl, s, key_idx, prio, dl, use_d, val_d, ev_code):
    ok, kr, pr, dr, ur, vr, er = sl
    fb.op('Bool', dst=ok, value=True)
    for dst, val in ((kr, key_idx), (pr, prio), (dr, dl), (ur, use_d), (vr, val_d), (er, ev_code)):
        fb.op('Mov', dst=dst, src=_src_f64(fb, cx, s, val))


def _commit_owner(fb, b, cx, fac, owner, s, now):
    for slot_i, sl in enumerate((s.s0, s.s1)):
        ok, kr, pr, dr, ur, vr, er = sl
        clr, dn = _uid('rco'), _uid('rcd')
        fb.op('JFalse', cond=ok, offset=clr)
        post_candidate(fb, b, cx, fac, owner, slot_i, kr, pr, dr, ur, vr, er, now)
        fb.op('JAlways', offset=dn)
        fb.label(clr)
        clear_slot(fb, b, cx, fac, owner, slot_i)
        fb.label(dn)


def _avail_key(fb, b, res, s, fac_name, ki, miss_lbl):
    cands = candidates(fac_name, KEYS[ki])
    if not cands:
        fb.op('JAlways', offset=miss_lbl)
        return
    if len(cands) == 1:
        fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, s.str(cands[0][0])), offset=miss_lbl)
        return
    hit = _uid('rav')
    for t, _ in cands:
        fb.op('JNotNull', reg=b.call('haxe.ds.StringMap.get', res, s.str(t)), offset=hit)
    fb.op('JAlways', offset=miss_lbl)
    fb.label(hit)


def _emit_offer_row(fb, b, cx, res, s, name, cat, sl, offer, env, next_lbl, hit_lbl,
                    distinct_from_s0=False, s0_kind=None, kind_consts=None):
    """Emit one declarative `ProdOffer` row into `sl`. Returns False when statically inactive for `name`."""
    if (offer.cat_flag and not cat[offer.cat_flag]) or not candidates(name, KEYS[offer.key]):
        return False
    if distinct_from_s0:
        fb.op('JEq', a=s.s0[1], b=s.f(offer.key), offset=next_lbl)
    if offer.not_kind is not None and s0_kind is not None:
        fb.op('JEq', a=s0_kind, b=kind_consts[offer.not_kind], offset=next_lbl)
    if offer.cond is not None:
        fb.op('JFalse', cond=env[offer.cond], offset=next_lbl)
    if offer.guard is not None:
        offer.guard(fb, b, cx, s, env, next_lbl)
    _avail_key(fb, b, res, s, name, offer.key, next_lbl)
    _set_slot(
        fb, cx, sl, s, lit(offer.key),
        _resolve_f64(offer.priority, env), _resolve_f64(offer.deadline, env),
        _resolve_f64(offer.use_days, env), _resolve_f64(offer.value, env),
        _resolve_f64(offer.evidence, env),
    )
    if offer.post_emit is not None:
        offer.post_emit(fb, b, cx, s, cat, env, sl)
    if offer.kind is not None and s0_kind is not None:
        fb.op('Mov', dst=s0_kind, src=kind_consts[offer.kind])
    if hit_lbl is not None:
        fb.op('JAlways', offset=hit_lbl)
    return True


def _emit_offer_table(fb, b, cx, res, s, name, cat, sl, offers, env, hit_lbl,
                      distinct_from_s0=False, s0_kind=None, kind_consts=None):
    for offer in offers:
        nxt = _uid('rpr')
        if _emit_offer_row(
            fb, b, cx, res, s, name, cat, sl, offer, env, nxt, hit_lbl,
            distinct_from_s0=distinct_from_s0, s0_kind=s0_kind, kind_consts=kind_consts,
        ):
            fb.label(nxt)


def _emit_faction_dispatch(fb, b, cx, fac, body_fn, done_lbl):
    for name in factions():
        nf = _uid('rfd')
        _is_fac(fb, b, cx, fac, name, nf)
        body_fn(name, FACTION_CATALOG[name], done_lbl)
        fb.op('JAlways', offset=done_lbl)
        fb.label(nf)


def _clamp_dl_from_days(fb, dst, days_reg, now, s):
    cl = _uid('cmcl')
    fb.op('Mul', dst=dst, a=days_reg, b=s.f(DAY))
    fb.op('Add', dst=dst, a=dst, b=now)
    fb.op('JSGte', a=dst, b=s.f1, offset=cl)
    fb.op('Mov', dst=dst, src=s.f1)
    fb.label(cl)


def _emit_live_pass_commit(fb, b, cx, helpers, fac, res, now, s, spec, live_cond, prio, val):
    live_f, cut_f = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=live_f, src=s.f0)
    fb.op('Mov', dst=cut_f, src=s.f1)
    cut_lbl, done_lbl = _uid('rlc'), _uid('rle')
    fb.op('JFalse', cond=live_cond, offset=cut_lbl)
    fb.op('Mov', dst=live_f, src=s.f1)
    fb.op('Mov', dst=cut_f, src=s.f0)
    post_candidate(fb, b, cx, fac, spec.owner, 0, lit(spec.key), prio, lit(0.0), lit(spec.use_days), val, lit(spec.evidence), now)
    clear_slot(fb, b, cx, fac, spec.owner, 1)
    fb.op('JAlways', offset=done_lbl)
    fb.label(cut_lbl)
    clear_owner_slots(fb, b, cx, fac, spec.owner)
    for t in spec.cut_techs:
        b.call('haxe.ds.StringMap.remove', res, s.str(t))
    fb.label(done_lbl)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, spec.cut_map), fb.dyn(fac), fb.dyn(cut_f))
    _live_row(fb, b, cx, helpers, fac, live_f, spec.row_map, spec.ev_tag, spec.ev_field)


# ---- 0. direct FuelCell follow-up tech lift (MilitaryThreat / EnergyMarkets)

def _emit_fuel_tech_boost(fb, b, cx, fac, res, dvl, snap, s):
    fuel_ready = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fuel_ready, value=False)
    done_lbl, chk_cap, do_chk, not_fr = _uid('rftd'), _uid('rftc'), _uid('rftg'), _uid('rftf')
    _is_fac(fb, b, cx, fac, 'Fremen', not_fr)
    fb.op('JAlways', offset=done_lbl)
    fb.label(not_fr)
    fb.op('JSLt', a=snap.structs, b=b.const('i32', CAP_FUEL_EARLY_STRUCTS), offset=done_lbl)
    emit_dfuel_active(fb, b, cx, fac, miss_lbl=chk_cap)
    fb.op('JSLt', a=snap.fc_net, b=s.f(FUEL_TECH_DFUEL_NET), offset=do_chk)
    fb.label(chk_cap)
    fb.op('JSLte', a=snap.fc_cap, b=s.f0, offset=done_lbl)
    fb.op('JSGt', a=snap.fc_net, b=s.f(CAP_FUEL_TIGHT), offset=done_lbl)
    fb.label(do_chk)
    sc = fb.reg(cx.t('f64'))
    for cid, bonus in FUEL_TECH_BOOSTS:
        nx, cs = _uid('rftn'), s.str(cid)
        val = b.call('haxe.ds.StringMap.get', res, cs)
        fb.op('JNull', reg=val, offset=nx)
        fb.op('SafeCast', dst=sc, src=val)
        fb.op('JSLt', a=sc, b=s.f(FUEL_TECH_CUT_FLOOR), offset=nx)
        fb.op('JFalse', cond=b.call('logic.faction.Developments.canStartResearch', dvl, cs), offset=nx)
        fb.op('Add', dst=sc, a=sc, b=s.f(bonus))
        b.call('haxe.ds.StringMap.set', res, cs, fb.dyn(sc))
        fb.op('Bool', dst=fuel_ready, value=True)
        fb.label(nx)
    fb.label(done_lbl)
    return fuel_ready


# ---- 1. single-pass passive & CHOAM live / cut / request

def _emit_passive_pass(fb, b, cx, helpers, fac, res, st, snap, now, s):
    pass_live, owned_spec = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=pass_live, value=False)
    fb.op('Bool', dst=owned_spec, value=False)
    yes_own, yes, nx, eval_done = _uid('rpo'), _uid('rpp'), _uid('rpn'), _uid('rpd')
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=nx)
    vi, awf = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=vi, src=s.i0)
    lp = _uid('rpl')
    b.loop_head(lp)
    fb.op('JSGte', a=vi, b=b.field(vl, 'length'), offset=nx)
    ve = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, vi), 'ent.Structure')
    fb.op('Incr', dst=vi)
    fb.op('JNull', reg=ve, offset=lp)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=fac, offset=lp)
    zb = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=zb, offset=lp)
    awd = fb.get(zb, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=awd, offset=lp)
    fb.op('SafeCast', dst=awf, src=awd)
    fb.op('JSLt', a=awf, b=s.f(20.0), offset=lp)
    fb.op('JAlways', offset=yes_own)
    fb.label(nx)
    soon_neg, vh_spec = b.const('f64', -RR_PASSIVE_SOON * DAY), b.const('f64', VH_SPECIAL)
    for cap_m, val_m in zip(VH_CAPS, VH_VALS):
        skip = _uid('rpk')
        fb.op('JSLt', a=_age(fb, b, cx, _global_map(fb, b, cx, cap_m), fac, now, skip), b=soon_neg, offset=skip)
        fb.op('JSLt', a=_map_val(fb, b, cx, _global_map(fb, b, cx, val_m), fac, skip), b=vh_spec, offset=skip)
        fb.op('JAlways', offset=yes)
        fb.label(skip)
    fb.op('JAlways', offset=eval_done)
    fb.label(yes_own)
    fb.op('Bool', dst=owned_spec, value=True)
    fb.label(yes)
    fb.op('Bool', dst=pass_live, value=True)
    fb.label(eval_done)

    prio_r, val_r = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _movs(fb, s, (prio_r, RR_P_PASSIVE), (val_r, 32.0))
    p_lift, p_ok = _uid('rplf'), _uid('rpw')
    fb.op('JFalse', cond=pass_live, offset=p_ok)
    fb.op('JTrue', cond=owned_spec, offset=p_lift)
    fb.op('JSLt', a=snap.structs, b=b.const('i32', PASSIVE_OWNED_STRUCTS), offset=p_ok)
    fb.label(p_lift)
    _movs(fb, s, (prio_r, PASSIVE_OWNED_PRIO), (val_r, PASSIVE_OWNED_VAL))
    fb.label(p_ok)
    _emit_live_pass_commit(fb, b, cx, helpers, fac, res, now, s, _PASSIVE_SPEC, pass_live, prio_r, val_r)
    return pass_live


def _emit_choam_pass(fb, b, cx, helpers, fac, res, st, snap, now, s):
    choam_live = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=choam_live, value=False)
    no_ch, viable_ok, eta_miss = _uid('rcn'), _uid('rcv'), _uid('rcx')
    fb.op('JTrue', cond=snap.base_siege, offset=no_ch)
    fb.op('JSGt', a=_age(fb, b, cx, _global_map(fb, b, cx, CH_PLAN), fac, now, no_ch), b=b.const('f64', CH_PLAN_TTL), offset=no_ch)
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=no_ch)
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset=no_ch)
    shr = b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, fac)
    fb.op('JSLt', a=shr, b=s.f(CHOAM_REQ_MIN_SHARES), offset=no_ch)
    fb.op('JSLt', a=snap.sol, b=s.f(CHOAM_REQ_MIN_SOL), offset=no_ch)
    ch_eta = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ch_eta, src=s.f(ETA_MAX))
    _map_val(fb, b, cx, _global_map(fb, b, cx, CH_FINISH), fac, eta_miss, dst=ch_eta)
    fb.op('JSLt', a=ch_eta, b=s.f(CHOAM_REQ_MAX_ETA), offset=viable_ok)
    fb.label(eta_miss)
    fb.op('JSLt', a=shr, b=s.f(CHOAM_REQ_DEEP_SHARES), offset=no_ch)
    fb.label(viable_ok)
    fb.op('Bool', dst=choam_live, value=True)
    fb.label(no_ch)
    _emit_live_pass_commit(fb, b, cx, helpers, fac, res, now, s, _CHOAM_SPEC, choam_live, lit(RR_P_CHOAM), lit(22.0))
    return choam_live


# ---- 2. cap owner (slots 0 & 1)

def _emit_cap_owner(fb, b, cx, fac, res, snap, now, s):
    from rules.army import CP_SHORT

    _reset_slots(fb, s)
    bl, i32, f64 = cx.t('bool'), cx.t('i32'), cx.t('f64')
    capped, cp5_early, dfuel_need, dfuel_mt, dfuel_low, dfuel_early, auth_b = (fb.reg(bl) for _ in range(7))
    s0_kind = fb.reg(i32)
    for fl in (capped, cp5_early, dfuel_need, dfuel_mt, dfuel_low, dfuel_early, auth_b):
        fb.op('Bool', dst=fl, value=False)
    fb.op('Mov', dst=s0_kind, src=s.i0)
    kind_consts = {1: s.i1, 2: b.const('i32', 2), 3: b.const('i32', 3), 4: b.const('i32', 4)}
    i_fe_st = b.const('i32', CAP_FUEL_EARLY_STRUCTS)

    _set_flag(fb, 'JSGte', snap.cp_free, b.const('f64', CP_SHORT), capped)
    _set_flag(fb, 'JSLt', snap.structs, b.const('i32', CAP_CP5_EARLY_STRUCTS), cp5_early)

    nfu, fu_alt, fu_go, fl_yes, nfe, fe_yes = (_uid(p) for p in ('rfu', 'rfa', 'rfg', 'rfly', 'rfe', 'rfey'))
    emit_dfuel_active(fb, b, cx, fac, miss_lbl=fu_alt)
    fb.op('JSLt', a=snap.structs, b=b.const('i32', CAP_FUEL_MIN_STRUCTS), offset=fu_alt)
    _set_flag(fb, 'JSGte', snap.fc_net, s.f(CAP_MIL_THREAT_FC), dfuel_mt)
    fb.op('JSLt', a=snap.fc_net, b=s.f(CAP_FUEL_MIN), offset=fu_go)
    fb.label(fu_alt)
    fb.op('JSLt', a=snap.structs, b=i_fe_st, offset=nfu)
    fb.op('JSGt', a=snap.fc_net, b=s.f(CAP_FUEL_TIGHT), offset=nfu)
    fb.label(fu_go)
    fb.op('Bool', dst=dfuel_need, value=True)
    fb.op('JSLt', a=snap.fc_cap, b=s.f(CAP_FUEL_EARLY), offset=fl_yes)
    fb.op('JSGt', a=snap.fc_net, b=s.f(CAP_FUEL_TIGHT), offset=nfe)
    fb.label(fl_yes)
    fb.op('Bool', dst=dfuel_low, value=True)
    fb.op('JSGte', a=snap.plan_lvl, b=kind_consts[2], offset=fe_yes)
    fb.op('JSLt', a=snap.structs, b=i_fe_st, offset=nfe)
    fb.op('JSGte', a=snap.sol_net, b=s.f(CAP_FUEL_EARLY_SOL_NET), offset=fe_yes)
    fb.op('JSLt', a=snap.sol, b=s.f(CAP_FUEL_EARLY_SOL), offset=nfe)
    fb.label(fe_yes)
    fb.op('Bool', dst=dfuel_early, value=True)
    fb.label(nfe)
    fb.label(nfu)

    nab = _uid('rab')
    auth_bound(fb, b, cx, fac, nab)
    fb.op('Bool', dst=auth_b, value=True)
    fb.label(nab)

    f_pri, f_val, f_ev, hc_pri, hc_val = (fb.reg(f64) for _ in range(5))
    _movs(fb, s, (f_pri, RR_P_CAP), (f_val, 38.0), (f_ev, EV_CAP_FUEL), (hc_pri, RR_P_CAP2), (hc_val, 34.0))
    nfe1, nfe2 = _uid('rfe1'), _uid('rfe2')
    fb.op('JFalse', cond=dfuel_low, offset=nfe2)
    _movs(fb, s, (f_pri, CAP_FUEL_PRE_PRIO), (f_val, 44.0))
    fb.op('JFalse', cond=dfuel_early, offset=nfe1)
    _movs(fb, s, (f_pri, RR_P_FUEL_EARLY), (f_val, 58.0), (f_ev, EV_CAP_FUEL_EARLY))
    fb.label(nfe1)
    fb.label(nfe2)

    nhc, nhc_war = _uid('rhc'), _uid('rhcw')
    fb.op('JSLt', a=snap.cp_used, b=s.f(45.0), offset=nhc)
    fb.op('JSLt', a=snap.sol_net, b=s.f(25.0), offset=nhc)
    _movs(fb, s, (hc_pri, CAP_HC_PEACE_PRIO), (hc_val, 46.0))
    fb.op('JSLt', a=snap.plan_lvl, b=kind_consts[2], offset=nhc_war)
    _movs(fb, s, (hc_pri, RR_P_CAP_CAPPED), (hc_val, 48.0))
    fb.label(nhc_war)
    fb.label(nhc)

    env = {
        'snap': snap, 'capped': capped, 'cp5_early': cp5_early, 'dfuel_need': dfuel_need,
        'dfuel_mt': dfuel_mt, 'auth_b': auth_b,
        'f_pri': f_pri, 'f_val': f_val, 'f_ev': f_ev, 'hc_pri': hc_pri, 'hc_val': hc_val,
    }
    cap_done = _uid('rcdn')

    def _cap_fac(name, cat, done_lbl):
        s1_lbl = _uid('rcs1')
        _emit_offer_table(fb, b, cx, res, s, name, cat, s.s0, CAP_SLOT0_OFFERS, env, s1_lbl, s0_kind=s0_kind, kind_consts=kind_consts)
        fb.label(s1_lbl)
        _emit_offer_table(fb, b, cx, res, s, name, cat, s.s1, CAP_SLOT1_OFFERS, env, done_lbl, s0_kind=s0_kind, kind_consts=kind_consts)

    _emit_faction_dispatch(fb, b, cx, fac, _cap_fac, cap_done)
    fb.label(cap_done)
    _commit_owner(fb, b, cx, fac, CAP, s, now)


# ---- 3. campaign owner (slots 0 & 1)

def _emit_campaign_owner(fb, b, cx, fac, res, st, snap, now, gain, s):
    from rules.army import CP_SHORT

    _reset_slots(fb, s)
    f64 = cx.t('f64')
    want_siege = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=want_siege, value=True)
    pri_s, pri_g, dl_s, dl_g, use_s, val_s, val_g, ev_c = (fb.reg(f64) for _ in range(8))
    asm_d, days, kd, dmg_d, tmp = (fb.reg(f64) for _ in range(5))
    _movs(fb, s,
          (pri_s, RR_P_CAMPAIGN), (pri_g, RR_P_CAMPAIGN), (dl_s, 0.0), (dl_g, 0.0),
          (use_s, VP_ASM_D), (val_s, 65.0), (val_g, 58.0), (ev_c, EV_CAMP_ACTIVE), (asm_d, VP_ASM_D))

    prep_lbl, emit_lbl, wd_lbl = _uid('cmpr'), _uid('cmem'), _uid('cmwd')
    nvol_lbl, vlo_lbl, vdl_lbl = _uid('cmnv'), _uid('cmvl'), _uid('cmvd')

    fb.op('JSLt', a=snap.plan_lvl, b=b.const('i32', 2), offset=prep_lbl)
    ld = _bk_target(fb, b, cx, fac, prep_lbl)

    vpi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=vpi, src=s.i0)
    no_ph = _uid('cmnp')
    vbe = bks.camp_base(fb, b, cx, fac, ld, no_ph)
    vph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(vbe))
    fb.op('JNull', reg=vph, offset=no_ph)
    fb.op('SafeCast', dst=vpi, src=vph)
    fb.op('JSLt', a=vpi, b=s.i1, offset=no_ph)
    _movs(fb, s, (asm_d, VP_ASM_MIN_D), (use_s, VP_ASM_MIN_D))
    fb.label(no_ph)

    fb.op('JFalse', cond=snap.plan_vol, offset=nvol_lbl)
    fb.op('JSGte', a=vpi, b=s.i1, offset=vdl_lbl)
    fb.op('JSLt', a=snap.structs, b=b.const('i32', VOL_MATURE_STRUCTS), offset=vlo_lbl)
    _movs(fb, s, (pri_s, _VOL_MAT_SIEGE_PRIO), (pri_g, _VOL_MAT_GEAR_PRIO))
    fb.op('JAlways', offset=vdl_lbl)
    fb.label(vlo_lbl)
    _movs(fb, s, (pri_s, _VOL_LO_PRIO), (pri_g, _VOL_LO_PRIO))
    fb.op('JAlways', offset=vdl_lbl)

    fb.label(nvol_lbl)
    _map_val(fb, b, cx, _global_map(fb, b, cx, REAL_ETA), ld, emit_lbl, dst=days)
    fb.op('JSGte', a=days, b=s.f(ETA_MAX), offset=emit_lbl)
    _movs(fb, s, (pri_s, RR_P_CAMPAIGN_URG), (pri_g, RR_P_CAMPAIGN), (val_s, 95.0), (val_g, 80.0), (ev_c, EV_CAMP_URG))

    g_tight = _uid('cmgt')
    fb.op('Sub', dst=tmp, a=days, b=asm_d)
    fb.op('JSGt', a=tmp, b=s.f0, offset=g_tight)
    fb.op('Mov', dst=tmp, src=days)
    fb.label(g_tight)
    _clamp_dl_from_days(fb, dl_g, tmp, now, s)

    no_kd, dmg_ok = _uid('cmnk'), _uid('cmdo')
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_RAW), fac, no_kd, dst=kd)
    fb.op('Sub', dst=dmg_d, a=kd, b=asm_d)
    fb.op('JSGt', a=dmg_d, b=s.f0, offset=dmg_ok)
    fb.op('Mov', dst=dmg_d, src=s.f0)
    fb.label(dmg_ok)
    fb.op('SDiv', dst=dmg_d, a=dmg_d, b=_ratio(fb, b, gain))
    fb.op('Add', dst=tmp, a=asm_d, b=dmg_d)
    fb.op('Sub', dst=tmp, a=days, b=tmp)
    _clamp_dl_from_days(fb, dl_s, tmp, now, s)
    fb.op('JAlways', offset=emit_lbl)

    fb.label(no_kd)
    fb.op('Mov', dst=dl_s, src=dl_g)
    fb.op('JAlways', offset=emit_lbl)

    fb.label(prep_lbl)
    prep_l1, prep_ok = _uid('cmpl1'), _uid('cmpok')
    fb.op('JSGte', a=snap.plan_lvl, b=s.i1, offset=prep_l1)
    fb.op('JSLt', a=snap.structs, b=b.const('i32', PREP_MIN_STRUCTS), offset=wd_lbl)
    fb.op('JSLt', a=snap.cp_used, b=s.f(PREP_MIN_CP_USED), offset=wd_lbl)
    _movs(fb, s, (pri_s, RR_P_GROW), (pri_g, RR_P_GROW), (val_s, 44.0), (val_g, 48.0), (ev_c, EV_CAMP_PREP))
    ncp_p = _uid('cmcp')
    fb.op('JSGte', a=snap.cp_free, b=b.const('f64', CP_SHORT), offset=ncp_p)
    fb.op('Mov', dst=pri_g, src=s.f(46.0))
    fb.label(ncp_p)
    fb.op('JAlways', offset=prep_ok)

    fb.label(prep_l1)
    _movs(fb, s, (pri_s, 46.0), (pri_g, 46.0), (val_s, 48.0), (val_g, 52.0), (ev_c, EV_CAMP_PREP))
    fb.label(prep_ok)
    vr_ok, vr_no = _uid('cmvo'), _uid('cmvx')
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_RESP), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=vr_ok)
    resp_s = b.cast(rv, 'String')
    for lit_s in ('lead', 'accelerate'):
        fb.op('JEq', a=b.call('String.__compare', resp_s, fb.dyn(fb.string(lit_s))), b=s.i0, offset=vr_no)
    fb.op('JAlways', offset=vr_ok)
    fb.label(vr_no)
    fb.op('Bool', dst=want_siege, value=False)
    fb.label(vr_ok)

    fb.label(vdl_lbl)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.SOON_D), st, emit_lbl, dst=days)
    fb.op('JSGte', a=days, b=s.f(ETA_MAX), offset=emit_lbl)
    _clamp_dl_from_days(fb, dl_s, days, now, s)
    fb.op('Mov', dst=dl_g, src=dl_s)

    fb.label(emit_lbl)
    env = {
        'want_siege': want_siege, 'pri_s': pri_s, 'pri_g': pri_g,
        'dl_s': dl_s, 'dl_g': dl_g, 'use_s': use_s, 'val_s': val_s, 'val_g': val_g, 'ev_c': ev_c,
    }
    camp_done = _uid('cmdn')

    def _camp_fac(name, cat, done_lbl):
        s1_c = _uid('cms1')
        _emit_offer_table(fb, b, cx, res, s, name, cat, s.s0, CAMPAIGN_SLOT0_OFFERS, env, s1_c)
        fb.label(s1_c)
        _emit_offer_table(fb, b, cx, res, s, name, cat, s.s1, CAMPAIGN_SLOT1_OFFERS, env, done_lbl)

    _emit_faction_dispatch(fb, b, cx, fac, _camp_fac, camp_done)
    fb.label(wd_lbl)
    fb.label(camp_done)
    _commit_owner(fb, b, cx, fac, CAMPAIGN, s, now)


# ---- 4. grow owner (slots 0 & 1 — assassination, governor lane, foundations + faction opportunities)

def _emit_foundation_ladder(g, cx, res, s, name, done_lbl):
    fb, b = g.fb, g.b
    for offer in PLANS[name].foundations:
        nxt = _uid('rgn')
        if offer.priority <= RR_P_CORRINO_LATE:
            fb.op('JTrue', cond=g.fuel_ready, offset=nxt)
        if offer.key == K_GRIDEX:
            fb.op('JSLt', a=g.snap.structs, b=g.count(GRIDEX_MIN_STRUCTS), offset=nxt)
            fb.op('JSGte', a=g.snap.sol_net, b=s.f(GRIDEX_MAX_SOL_NET), offset=nxt)
        if offer.when:
            offer.when(g, nxt)
        _avail_key(fb, b, res, s, name, offer.key, nxt)
        _set_slot(fb, cx, s.s0, s, lit(offer.key), lit(offer.priority), lit(0.0),
                  lit(offer.use_days), lit(offer.value), lit(offer.evidence))
        fb.op('JAlways', offset=done_lbl)
        fb.label(nxt)


def _emit_opportunities(g, cx, res, s, name, done_lbl):
    fb, b = g.fb, g.b
    plan = PLANS[name]
    offers = plan.opportunities + plan.fallbacks
    fallback = _uid('rgfallback') if plan.fallbacks else None
    boundary = len(plan.opportunities)
    for index, offer in enumerate(offers):
        if index == boundary:
            fb.label(fallback)
        nxt = done_lbl if fallback and index == len(offers) - 1 else _uid('rgo')
        if offer.when:
            offer.when(g, fallback if fallback and index + 1 == boundary else nxt)
        priority, value = lit(offer.priority), lit(offer.value)
        if offer.low_income:
            threshold, low_priority, low_value = offer.low_income
            priority, value = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
            _movs(fb, s, (priority, offer.priority), (value, offer.value))
            normal = _uid('rgsol')
            fb.op('JSGte', a=g.snap.sol_net, b=s.f(threshold), offset=normal)
            _movs(fb, s, (priority, low_priority), (value, low_value))
            fb.label(normal)
        fb.op('JEq', a=s.s0[1], b=s.f(offer.key), offset=nxt)
        _avail_key(fb, b, res, s, name, offer.key, nxt)
        _set_slot(fb, cx, s.s1, s, lit(offer.key), priority, lit(0.0), lit(offer.use_days), value, lit(offer.evidence))
        fb.op('JAlways', offset=done_lbl)
        if nxt != done_lbl:
            fb.label(nxt)


def _emit_grow_owner(fb, b, cx, helpers, new_ids, fac, res, snap, pass_live, fuel_ready, now, s):
    from rules.army import CP_SHORT
    from rules.deploybase import DEPLOY_RES_MAP
    from rules.govlane import gov_lane

    _reset_slots(fb, s)
    bl = cx.t('bool')
    capped, db_saving, asn_act, gov_stand, gov_lq, gov_inf = (fb.reg(bl) for _ in range(6))
    asn_cell_pri = fb.reg(cx.t('f64'))
    for fl in (capped, db_saving, asn_act, gov_stand, gov_lq, gov_inf):
        fb.op('Bool', dst=fl, value=False)
    fb.op('Mov', dst=asn_cell_pri, src=s.f(ASN_CELL_SPEC_PRIO))

    _set_flag(fb, 'JSGte', snap.cp_free, b.const('f64', CP_SHORT), capped)
    _set_flag_map(fb, b, cx, DEPLOY_RES_MAP, fac, db_saving)
    _set_flag_map(fb, b, cx, bks.ASN_TARGET, fac, asn_act)

    asn_d = _uid('rgad')
    aspm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=aspm, offset=asn_d)
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinating', aspm), offset=asn_d)
    fb.op('Bool', dst=asn_act, value=True)
    fb.op('Mov', dst=asn_cell_pri, src=s.f(ASN_CELL_PRIO))
    fb.label(asn_d)

    gov_on = fb.reg(cx.t('i32'))
    gov_lane(fb, b, cx, helpers, fac, gov_on, new_ids=new_ids)
    gov_skip = _uid('rggk')
    fb.op('JEq', a=gov_on, b=s.i0, offset=gov_skip)
    _set_flag(fb, 'JSGte', b.call('ent.Faction.getResource', fac, b.const('i32', CN_RES_STANDING)),
              b.const('f64', GOV_STAND_GOAL), gov_stand)
    _set_flag(fb, 'JSGt', emit_fac_upg_count(fb, cx, fac, fb.string(LANDSRAAD_QUARTERS)), s.i0, gov_lq)
    inf_mx = b.call('ent.Faction.getMaxResStock', fac, fb.string('Influence'))
    fb.op('JNull', reg=inf_mx, offset=gov_skip)
    inf_cap = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=inf_cap, src=inf_mx)
    _set_flag(fb, 'JSGte', inf_cap, b.const('f64', GOV_INF_CAP_GOAL), gov_inf)
    fb.label(gov_skip)

    env = {
        'asn_act': asn_act, 'asn_cell_pri': asn_cell_pri,
        'gov_stand': gov_stand, 'gov_lq': gov_lq, 'gov_inf': gov_inf,
    }
    counts = {n: b.const('i32', n) for n in (2, 4, 5, 6, 7)}
    growth = Growth(fb, b, fac, snap, s.fc, counts, capped, db_saving, fuel_ready, pass_live)
    grow_done = _uid('rgdn')

    def _grow_fac(name, cat, done_lbl):
        opp_lbl = _uid('rgop')
        _emit_offer_table(fb, b, cx, res, s, name, cat, s.s0, ASN_SLOT0_OFFERS, env, opp_lbl)
        _emit_foundation_ladder(growth, cx, res, s, name, opp_lbl)
        fb.label(opp_lbl)
        _emit_offer_table(fb, b, cx, res, s, name, cat, s.s1, ASN_GOV_SLOT1_OFFERS, env, done_lbl, distinct_from_s0=True)
        _emit_opportunities(growth, cx, res, s, name, done_lbl)

    _emit_faction_dispatch(fb, b, cx, fac, _grow_fac, grow_done)
    fb.label(grow_done)
    _commit_owner(fb, b, cx, fac, GROW, s, now)


# ---- public HL helper builder

def build_research_producers(cx, helpers, new_ids):
    """Build standalone HL helper `(fac, res, dvl, now) -> void` populating all non-defend research candidates."""
    gain = effect_gain(BONUS)
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('haxe.ds.StringMap'), cx.t('logic.faction.Developments'), cx.t('f64')], cx.t('void'))
    b, void = B(fb), fb.reg(cx.t('void'))
    guard = fb.try_()
    for reg_i in (0, 1, 2):
        fb.op('JNull', reg=reg_i, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    snap, s = emit_snap(fb, b, cx, 0, st, 3), _Scratch(fb, b, cx)
    fuel_ready = _emit_fuel_tech_boost(fb, b, cx, 0, 1, 2, snap, s)
    pass_live = _emit_passive_pass(fb, b, cx, helpers, 0, 1, st, snap, 3, s)
    _emit_choam_pass(fb, b, cx, helpers, 0, 1, st, snap, 3, s)
    _emit_cap_owner(fb, b, cx, 0, 1, snap, 3, s)
    _emit_campaign_owner(fb, b, cx, 0, 1, st, snap, 3, gain, s)
    _emit_grow_owner(fb, b, cx, helpers, new_ids, 0, 1, snap, pass_live, fuel_ready, 3, s)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


__all__ = [
    'ProdOffer', 'LivePassSpec', 'FUEL_TECH_BOOSTS',
    'CAP_SLOT0_OFFERS', 'CAP_SLOT1_OFFERS', 'CAMPAIGN_SLOT0_OFFERS', 'CAMPAIGN_SLOT1_OFFERS',
    'ASN_SLOT0_OFFERS', 'ASN_GOV_SLOT1_OFFERS',
    'CHOAM_REQ_MIN_SHARES', 'CHOAM_REQ_DEEP_SHARES', 'CHOAM_REQ_MAX_ETA', 'CHOAM_REQ_MIN_SOL',
    'VOL_MATURE_STRUCTS', 'CAP_FUEL_MIN', 'CAP_FUEL_EARLY', 'CAP_HC_PEACE_PRIO', 'ECON_MULT_PRIO',
    'PREP_MIN_STRUCTS', 'PREP_MIN_CP_USED',
    'EV_NONE', 'EV_PASSIVE_SPEC', 'EV_CHOAM_PLAN', 'EV_CAP_CP', 'EV_CAP_FUEL', 'EV_CAP_FUEL_EARLY',
    'EV_CAP_CMD', 'EV_CAP_AUTH', 'EV_CAMP_URG', 'EV_CAMP_ACTIVE', 'EV_CAMP_PREP',
    'EV_GROW_CORE', 'EV_GROW_OPP', 'EV_GROW_CORR_CORE', 'EV_GROW_CORR_LATE',
    'EV_GROW_MONUMENT', 'EV_GROW_ECON', 'EV_GROW_ASN', 'EV_GROW_GOV',
    'ASN_SPY_PRIO', 'ASN_CELL_PRIO', 'ASN_CELL_SPEC_PRIO',
    'GOV_INTEL_PRIO', 'GOV_LQ_PRIO', 'GOV_POL_PRIO',
    'GRIDEX_MIN_STRUCTS', 'GRIDEX_MAX_SOL_NET', 'build_research_producers',
]
