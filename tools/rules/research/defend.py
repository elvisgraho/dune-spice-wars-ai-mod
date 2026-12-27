"""Defensive research threat evaluator (`build_research_defend` -> HL helper `aimod_rdef`).

Populates the `defend` owner's two candidate slots (`0..1`) in strict threat priority order,
without touching any building demolition or unit recall policy:
  1. Active own-base siege (`own_base_siege`):
     - Slot 0: `K_CP5` (fallback `K_HIGH_CMD` if `K_CP5` is already owned)
     - Slot 1: `K_EQUIP_SLOT` (fallback `K_SPEC_IMG` only when late-game `structs >= 8`)
     - Urgent priority `RR_P_CAMPAIGN_URG` (55.0), tight deadline `now + 12 * DAY`, `val_d = 120.0`.
  2. Detected enemy assassination against `fac` (`opsbrain/slots._assassination`, null-safe):
     - Slot 0: `K_COUNTER_M` (`CounterMeasures` / Corrino `EmperorEyes` / etc.) at priority 53.0,
       deadline `now + 20 * DAY`, `val_d = 90.0` (falls through to Priority 3 if already owned).
  3. Late-game front-runner / large-target defense (`structs >= 8` AND (`V_RESP` in
     `{'lead', 'accelerate'}` OR ((`Hegemony >= 18000` OR open-market `CHOAM >= 0.30`) AND
     (`under_pressure` OR at war with >= 2 living rivals)))):
     - Slot 0: `K_SPEC_IMG` (`SpectralImaging` / `VeteranMilitia` / `AdvancedThumpers` / `PridefulCrown`)
       at priority 42.0, `val_d = 38.0`.
     - Slot 1: `K_BORDER_DEF` (`BorderDefense` / `AutomatedDefenses`) at priority 39.5, `val_d = 34.0`
       ONLY when `under_pressure` (`spost == defend` OR an owned structure is actively besieged/occupied/contested
       by a hostile faction) AND `sol_net >= 35` & `structs >= 8` (never forces 1,000s+ BorderDefense while cruising
       in `expand` posture).
"""
from rules.bkstate import DAY, V_RESP
from rules.common import B, FB, _global_map, _state, _uid
from rules.doctrine import _is_fac
from rules.opsbrain.slots import _assassination
from rules.research.catalog import (
    BUILDINGS,
    DEFEND,
    K_BORDER_DEF,
    K_COUNTER_M,
    K_CP5,
    K_EQUIP_SLOT,
    K_HIGH_CMD,
    K_SPEC_IMG,
    KEYS,
    candidates,
    factions,
)
from rules.research.state import (
    RR_P_CAMPAIGN_URG,
    clear_owner_slots,
    clear_slot,
    emit_snap,
    lit,
    post_candidate,
)

# ---- defense priorities, deadlines, and thresholds

DEF_PRIO_SIEGE = float(RR_P_CAMPAIGN_URG)  # 55.0
DEF_PRIO_ASSASSIN = 53.0
DEF_PRIO_WAR_MIL = 42.0
DEF_PRIO_WAR_BORDER = 39.5

DEF_SIEGE_DL_DAYS = 12.0
DEF_ASSASSIN_DL_DAYS = 20.0
DEF_WAR_MIN_STRUCTS = 8
DEF_BORDER_MIN_STRUCTS = 8
DEF_BORDER_MIN_SOL_NET = 35.0
DEF_LATE_HEG = 18000.0
DEF_LATE_CHOAM = 0.30
DEF_LATE_MIN_WARS = 2
DEF_POST_DEFEND = 1  # rules/strat.py POSTURES[1] == 'defend'
DEF_RES_HEG = 7      # resource sheet row for Hegemony (ent.Faction.getResource)

DEF_SIEGE_VAL = 120.0
DEF_ASSASSIN_VAL = 90.0
DEF_WAR_MIL_VAL = 38.0
DEF_WAR_BORDER_VAL = 34.0

# ---- evidence codes (`ev_code` written to `rre_defend*` and surfaced in `rdec.ev`)

EV_DEF_SIEGE = 40.0
EV_DEF_ASSASSIN = 41.0
EV_DEF_WAR_MILITIA = 42.0
EV_DEF_WAR_BORDER = 43.0

_BATTERY_DAYS = float(BUILDINGS['MissileBattery']['build_days'])
_DEF_KEYS = (K_CP5, K_HIGH_CMD, K_EQUIP_SLOT, K_COUNTER_M, K_SPEC_IMG, K_BORDER_DEF)


class _DefScratch:
    """Pre-initialized constants, dev string pool, and 2-slot candidate registers for `defend`."""

    def __init__(self, fb, b, cx):
        f64, bl = cx.t('f64'), cx.t('bool')
        floats = {
            0.0, 1.0,
            DEF_PRIO_SIEGE, DEF_PRIO_ASSASSIN, DEF_PRIO_WAR_MIL, DEF_PRIO_WAR_BORDER,
            DEF_SIEGE_DL_DAYS * DAY, DEF_ASSASSIN_DL_DAYS * DAY,
            DEF_BORDER_MIN_SOL_NET, DEF_LATE_HEG, DEF_LATE_CHOAM,
            DEF_SIEGE_VAL, DEF_ASSASSIN_VAL, DEF_WAR_MIL_VAL, DEF_WAR_BORDER_VAL,
            EV_DEF_SIEGE, EV_DEF_ASSASSIN, EV_DEF_WAR_MILITIA, EV_DEF_WAR_BORDER,
            _BATTERY_DAYS,
            *(float(ki) for ki in _DEF_KEYS),
        }
        self.fc = {v: b.const('f64', v) for v in sorted(floats)}
        self.f0 = self.fc[0.0]
        self.i0 = b.const('i32', 0)
        self.i_min_st = b.const('i32', DEF_WAR_MIN_STRUCTS)
        self.i_border_st = b.const('i32', DEF_BORDER_MIN_STRUCTS)
        self.s0 = (fb.reg(bl),) + tuple(fb.reg(f64) for _ in range(6))
        self.s1 = (fb.reg(bl),) + tuple(fb.reg(f64) for _ in range(6))
        for sl in (self.s0, self.s1):
            fb.op('Bool', dst=sl[0], value=False)
            for reg in sl[1:]:
                fb.op('Mov', dst=reg, src=self.f0)
        devs = {
            t
            for fac_name in factions()
            for ki in _DEF_KEYS
            for t, _ in candidates(fac_name, KEYS[ki])
        }
        self.strs = {cid: fb.string(cid) for cid in sorted(devs)}

    def f(self, v):
        return self.fc[float(v)]

    def str(self, cid):
        return self.strs[cid]


def _src_f64(fb, cx, s, val):
    if isinstance(val, float):
        return s.fc[val]
    if isinstance(val, int) and not isinstance(val, bool):
        if not 0 <= val < len(fb.regs) or fb.regs[val] != cx.t('f64'):
            raise ValueError(f'defend: expected f64 reg or float literal, got {val!r}')
        return val
    raise TypeError(f'defend: unsupported f64 source {val!r}')


def _set_slot(fb, cx, sl, s, key_idx, prio, dl, use_d, val_d, ev_code):
    ok, kr, pr, dr, ur, vr, er = sl
    fb.op('Bool', dst=ok, value=True)
    for dst, val in ((kr, key_idx), (pr, prio), (dr, dl), (ur, use_d), (vr, val_d), (er, ev_code)):
        fb.op('Mov', dst=dst, src=_src_f64(fb, cx, s, val))


def _avail_key(fb, b, res, s, fac_name, ki, miss_lbl):
    """Fall through when `KEYS[ki]` has an unresearched target in `res`; else jump to `miss_lbl`."""
    cands = candidates(fac_name, KEYS[ki])
    if not cands:
        fb.op('JAlways', offset=miss_lbl)
        return
    if len(cands) == 1:
        fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', res, s.str(cands[0][0])), offset=miss_lbl)
        return
    hit = _uid('dav')
    for t, _ in cands:
        fb.op('JNotNull', reg=b.call('haxe.ds.StringMap.get', res, s.str(t)), offset=hit)
    fb.op('JAlways', offset=miss_lbl)
    fb.label(hit)


def _emit_late_target(fb, b, cx, st, fac, s, pressure, target_lbl, safe_lbl):
    """Set `pressure` (`spost == defend` or owned structure besieged/occupied/contested) and jump to `target_lbl`
    when `fac` is a late-game front-runner / large target; else jump to `safe_lbl`.

    Qualifies for `target_lbl` when EITHER:
      A. `V_RESP[fac]` is `'lead'` or `'accelerate'` (closing out a victory route; dogpile target), OR
      B. (`Hegemony >= DEF_LATE_HEG` OR (open CHOAM market & `CHOAM ratio >= DEF_LATE_CHOAM`))
         AND (`pressure` OR publicly at war with >= `DEF_LATE_MIN_WARS` living rival factions).
    """
    pr_y, no_vr, big_ok, no_sp, st_lp, no_st, war_lp = (
        _uid(p) for p in ('dpry', 'dvr', 'dbig', 'dsp', 'dstl', 'dnst', 'dwl')
    )
    fb.op('Bool', dst=pressure, value=False)
    # ---- Pressure check: `spost[fac] == defend` OR any owned structure actively besieged/occupied/contested
    sp = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spost'), fb.dyn(fac))
    fb.op('JNull', reg=sp, offset=no_sp)
    spi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=spi, src=sp)
    fb.op('JEq', a=spi, b=b.const('i32', DEF_POST_DEFEND), offset=pr_y)
    fb.label(no_sp)

    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=no_st)
    sln = b.field(sts, 'length')
    si = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=si, src=s.i0)
    b.loop_head(st_lp)
    fb.op('JSGte', a=si, b=sln, offset=no_st)
    st_e = b.cast(b.call('hl.types.ArrayObj.getDyn', sts, si), 'ent.Structure')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=st_e, offset=st_lp)
    sg = b.field(st_e, 'siege')
    fb.op('JNull', reg=sg, offset=st_lp)
    fb.op('JTrue', cond=b.field(sg, 'contested'), offset=pr_y)
    bf = b.field(sg, 'besiegingFaction')
    st_occ = _uid('dsoc')
    fb.op('JNull', reg=bf, offset=st_occ)
    fb.op('JNotEq', a=bf, b=fac, offset=pr_y)
    fb.label(st_occ)
    occ = b.call('ent.comp.SiegeComponent.getOccupierFaction', sg)
    fb.op('JNull', reg=occ, offset=st_lp)
    fb.op('JNotEq', a=occ, b=fac, offset=pr_y)
    fb.op('JAlways', offset=st_lp)
    fb.label(pr_y)
    fb.op('Bool', dst=pressure, value=True)
    fb.label(no_st)

    # ---- A: direct front-runner (`V_RESP` == 'lead' | 'accelerate')
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_RESP), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=no_vr)
    resp = b.cast(rv, 'String')
    fb.op('JEq', a=b.call('String.__compare', resp, fb.dyn(fb.string('lead'))), b=s.i0, offset=target_lbl)
    fb.op('JEq', a=b.call('String.__compare', resp, fb.dyn(fb.string('accelerate'))), b=s.i0, offset=target_lbl)
    fb.label(no_vr)

    # ---- B1: late-game wincon size (`Hegemony >= 18000` OR open-market `CHOAM >= 0.30`)
    heg = b.call('ent.Faction.getResource', fac, b.const('i32', DEF_RES_HEG))
    fb.op('JSGte', a=heg, b=s.f(DEF_LATE_HEG), offset=big_ok)
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=safe_lbl)
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset=safe_lbl)
    shr = b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, fac)
    fb.op('JSLt', a=shr, b=s.f(DEF_LATE_CHOAM), offset=safe_lbl)
    fb.label(big_ok)

    # ---- B2: active defensive pressure OR publicly at war with >= 2 living rival factions
    fb.op('JTrue', cond=pressure, offset=target_lbl)
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=safe_lbl)
    fln = b.field(facs, 'length')
    fi, wc = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fi, src=s.i0)
    fb.op('Mov', dst=wc, src=s.i0)
    min_w = b.const('i32', DEF_LATE_MIN_WARS)
    b.loop_head(war_lp)
    fb.op('JSGte', a=fi, b=fln, offset=safe_lbl)
    other = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction')
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=other, offset=war_lp)
    fb.op('JEq', a=other, b=fac, offset=war_lp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', other), offset=war_lp)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, other), offset=war_lp)
    fb.op('Incr', dst=wc)
    fb.op('JSGte', a=wc, b=min_w, offset=target_lbl)
    fb.op('JAlways', offset=war_lp)


def build_research_defend(cx, helpers, new_ids):
    """Build standalone HL helper `(fac, res, dvl, now) -> void` for the `defend` research owner."""
    _ = helpers
    fb = FB(cx, [
        cx.t('ent.Faction'),
        cx.t('haxe.ds.StringMap'),
        cx.t('logic.faction.Developments'),
        cx.t('f64'),
    ], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')

    clear_owner_slots(fb, b, cx, 0, DEFEND)
    snap = emit_snap(fb, b, cx, 0, st, 3)
    s = _DefScratch(fb, b, cx)

    dl_r = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dl_r, src=s.f0)

    # ---- Priority 1: Active own-base siege (`own_base_siege`)
    fb.op('JFalse', cond=snap.base_siege, offset='p2_ass')
    fb.op('Add', dst=dl_r, a=3, b=s.f(DEF_SIEGE_DL_DAYS * DAY))
    for name in factions():
        nf = _uid('dsf')
        _is_fac(fb, b, cx, 0, name, nf)
        s0_fb, s1_chk, s1_fb = _uid('ds0f'), _uid('ds1c'), _uid('ds1f')
        _avail_key(fb, b, 1, s, name, K_CP5, s0_fb)
        _set_slot(fb, cx, s.s0, s, lit(K_CP5), lit(DEF_PRIO_SIEGE), dl_r, lit(0.0), lit(DEF_SIEGE_VAL), lit(EV_DEF_SIEGE))
        fb.op('JAlways', offset=s1_chk)
        fb.label(s0_fb)
        _avail_key(fb, b, 1, s, name, K_HIGH_CMD, s1_chk)
        _set_slot(fb, cx, s.s0, s, lit(K_HIGH_CMD), lit(DEF_PRIO_SIEGE), dl_r, lit(0.0), lit(DEF_SIEGE_VAL), lit(EV_DEF_SIEGE))
        fb.label(s1_chk)
        _avail_key(fb, b, 1, s, name, K_EQUIP_SLOT, s1_fb)
        _set_slot(fb, cx, s.s1, s, lit(K_EQUIP_SLOT), lit(DEF_PRIO_SIEGE), dl_r, lit(1.0), lit(DEF_SIEGE_VAL), lit(EV_DEF_SIEGE))
        fb.op('JAlways', offset='commit_def')
        fb.label(s1_fb)
        fb.op('JSLt', a=snap.structs, b=s.i_min_st, offset='commit_def')
        _avail_key(fb, b, 1, s, name, K_SPEC_IMG, 'commit_def')
        _set_slot(fb, cx, s.s1, s, lit(K_SPEC_IMG), lit(DEF_PRIO_SIEGE), dl_r, lit(1.0), lit(DEF_SIEGE_VAL), lit(EV_DEF_SIEGE))
        fb.op('JAlways', offset='commit_def')
        fb.label(nf)
    fb.op('JAlways', offset='commit_def')

    # ---- Priority 2: Detected enemy assassination targeting `fac`
    fb.label('p2_ass')
    _assassination(fb, b, 0, 'p3_war')
    fb.op('Add', dst=dl_r, a=3, b=s.f(DEF_ASSASSIN_DL_DAYS * DAY))
    for name in factions():
        nf = _uid('daf')
        _is_fac(fb, b, cx, 0, name, nf)
        _avail_key(fb, b, 1, s, name, K_COUNTER_M, 'p3_war')
        _set_slot(fb, cx, s.s0, s, lit(K_COUNTER_M), lit(DEF_PRIO_ASSASSIN), dl_r, lit(0.0), lit(DEF_ASSASSIN_VAL), lit(EV_DEF_ASSASSIN))
        fb.op('JAlways', offset='commit_def')
        fb.label(nf)

    # ---- Priority 3: Late-game front-runner / large-target defense (`structs >= 8`)
    fb.label('p3_war')
    fb.op('JSLt', a=snap.structs, b=s.i_min_st, offset='end')
    pressure = fb.reg(cx.t('bool'))
    _emit_late_target(fb, b, cx, st, 0, s, pressure, 'at_war', 'end')
    fb.label('at_war')
    for name in factions():
        nf = _uid('dwf')
        _is_fac(fb, b, cx, 0, name, nf)
        w1 = _uid('dw1')
        _avail_key(fb, b, 1, s, name, K_SPEC_IMG, w1)
        _set_slot(fb, cx, s.s0, s, lit(K_SPEC_IMG), lit(DEF_PRIO_WAR_MIL), lit(0.0), lit(1.0), lit(DEF_WAR_MIL_VAL), lit(EV_DEF_WAR_MILITIA))
        fb.label(w1)
        fb.op('JFalse', cond=pressure, offset='commit_def')
        fb.op('JSLt', a=snap.structs, b=s.i_border_st, offset='commit_def')
        fb.op('JSLt', a=snap.sol_net, b=s.f(DEF_BORDER_MIN_SOL_NET), offset='commit_def')
        _avail_key(fb, b, 1, s, name, K_BORDER_DEF, 'commit_def')
        _set_slot(fb, cx, s.s1, s, lit(K_BORDER_DEF), lit(DEF_PRIO_WAR_BORDER), lit(0.0), lit(_BATTERY_DAYS), lit(DEF_WAR_BORDER_VAL), lit(EV_DEF_WAR_BORDER))
        fb.op('JAlways', offset='commit_def')
        fb.label(nf)

    # ---- shared 2-slot commit
    fb.label('commit_def')
    for slot_i, sl in enumerate((s.s0, s.s1)):
        ok, kr, pr, dr, ur, vr, er = sl
        clr, dn = _uid('dco'), _uid('dcd')
        fb.op('JFalse', cond=ok, offset=clr)
        post_candidate(fb, b, cx, 0, DEFEND, slot_i, kr, pr, dr, ur, vr, er, 3)
        fb.op('JAlways', offset=dn)
        fb.label(clr)
        clear_slot(fb, b, cx, 0, DEFEND, slot_i)
        fb.label(dn)

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    return fid


__all__ = [
    'DEF_PRIO_SIEGE', 'DEF_PRIO_ASSASSIN', 'DEF_PRIO_WAR_MIL', 'DEF_PRIO_WAR_BORDER',
    'DEF_SIEGE_DL_DAYS', 'DEF_ASSASSIN_DL_DAYS',
    'DEF_WAR_MIN_STRUCTS', 'DEF_BORDER_MIN_STRUCTS', 'DEF_BORDER_MIN_SOL_NET',
    'DEF_LATE_HEG', 'DEF_LATE_CHOAM', 'DEF_LATE_MIN_WARS',
    'EV_DEF_SIEGE', 'EV_DEF_ASSASSIN', 'EV_DEF_WAR_MILITIA', 'EV_DEF_WAR_BORDER',
    'build_research_defend',
]
