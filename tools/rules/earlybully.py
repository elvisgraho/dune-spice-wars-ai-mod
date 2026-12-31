"""Smart, map-layout-dependent early-game bully system (100% FoW-safe, clean 1v1).

Selects at most one exposed early-game neighbor (`BULLY_TGT` / `'bltg'`) for factions listed in
`factions.profiles.EARLY_BULLY_FACS` (`Fremen`, `Smugglers`, `Harkonnen`) while `PLAN_LEVEL == 0`,
economy & home are healthy, and the opening is settled (`>= 2` villages, `>= min_armies`).

Consumers read `emit_bully_tgt(fb, b, cx, fac)` (cached HL helper `hl_bully_tgt`):
- `frontcap.py`: skip `bltg` for `PK_CONSOL` (truce other neighbors -> clean 1v1)
- `peace.py`: refuse incoming voluntary truces from `bltg` (after `pbs` own-base-siege exception)
- `standpact.py`: skip `bltg` for `PK_STAND`
- `dmz.py`: allow `PK_DMZ` with `>= 1` exposed border village when `active_wars == 0`
- `strat.py`: relax softness bar to `BULLY_PRESS`, bypass `gveto` at `>= BULLY_GVETO_SOFT`, rank x`BULLY_STRAT_RANK`
- `pressmode.py`: `prefer_liberate` factions with Jamis or `SpreadingTheFaith` prefer `PM_LIBERATE` over `PM_PILLAGE`
- `raidlaunch.py`: rank `bltg`'s exposed non-bunker villages x`BULLY_RAID_RANK`
- `doctrine.py`: skip `WAIT_MIN_UNITS` quality waits while `cp_used < BULLY_DOC_CP` and Solari carry > 0
"""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.factions.common import jump_if_councillor
from rules.factions.hooks import emit_is_in_factions
from rules.factions.profiles import EARLY_BULLY_FACS
from rules.pairs import ST_PARTNER, _pair_map
from rules.solcarry import solari_carry
from rules.state_registry import BULLY_HOT, BULLY_STALE, BULLY_TGT  # noqa: F401
from rules.vgate import vanilla_gate

BULLY_T = 10            # s: target-selector tick interval per modded faction
BULLY_STALE_T = 120.0   # s: incumbent kept while waiting for next exposed attackable village
BULLY_HOT_GRACE = 90.0  # s: grace window for incumbent `bltg` when `hot_cnt == 2` so `frontcap` truces the other rival
BULLY_HYST = 0.85       # incumbent power hysteresis factor (keeps until fpow(E) > mp / (pow_ratio * 0.85))
BULLY_LOG_T = 30        # s: `ebully` log throttle per faction
BULLY_PRESS = 1.35      # relaxed softness bar in `strat.py` for `vo == bltg[fac]`
BULLY_GVETO_SOFT = 1.5  # local softness threshold bypassing global `gveto` in `strat.py`
BULLY_STRAT_RANK = 0.65 # candidate rank distance multiplier in `strat.py`
BULLY_RAID_RANK = 0.45  # candidate rank distance multiplier in `raidlaunch.py`
BULLY_DOC_CP = 28.0     # CP used ceiling for skipping `WAIT_MIN_UNITS` quality waits in `doctrine.py`

_PREFER_LIB_FACS = tuple(fk for fk, cfg in EARLY_BULLY_FACS.items() if cfg[5])


def _build_hl_bully_tgt(cx):
    """hl_bully_tgt(fac: ent.Faction) -> ent.Faction: cached lookup of `BULLY_TGT[fac]` (null when none)."""
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('ent.Faction'))
    b = B(fb)
    res = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=res)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, BULLY_TGT), fb.dyn(0))
    fb.op('JNull', reg=v, offset='end')
    fb.op('Mov', dst=res, src=b.as_a(v, 'ent.Faction', 'end'))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def emit_bully_tgt(fb, b, cx, fac, dst=None):
    """Return `ent.Faction` reg holding `BULLY_TGT[fac]` (null when inactive)."""
    out = dst if dst is not None else fb.reg(cx.t('ent.Faction'))
    fb.op('Call1', dst=out, fun=cx.emit_once('hl_bully_tgt', _build_hl_bully_tgt), arg0=fac)
    return out


def emit_bully_strat_soft(fb, b, cx, fac, vo, prx):
    """In `strat.py`: relax softness bar `prx` to `BULLY_PRESS` (1.35) when `vo == bltg[fac]`."""
    u = _uid('bls')
    blt = emit_bully_tgt(fb, b, cx, fac)
    fb.op('JNull', reg=blt, offset=u + 'd')
    fb.op('JNotEq', a=vo, b=blt, offset=u + 'd')
    bp = _ratio(fb, b, BULLY_PRESS)
    fb.op('JSLte', a=prx, b=bp, offset=u + 'd')
    fb.op('Mov', dst=prx, src=bp)
    fb.label(u + 'd')


def emit_bully_strat_gveto(fb, b, cx, fac, vo, q, h, ok_lbl):
    """In `strat.py`: bypass global `gveto` when `vo == bltg[fac]` and local softness `q >= h * BULLY_GVETO_SOFT`."""
    u = _uid('blg')
    blt = emit_bully_tgt(fb, b, cx, fac)
    fb.op('JNull', reg=blt, offset=u + 'd')
    fb.op('JNotEq', a=vo, b=blt, offset=u + 'd')
    req = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=req, a=h, b=_ratio(fb, b, BULLY_GVETO_SOFT))
    fb.op('JSGte', a=q, b=req, offset=ok_lbl)
    fb.label(u + 'd')


def emit_bully_strat_rank(fb, b, cx, fac, vo, dm):
    """In `strat.py`: multiply candidate rank distance `dm` by `BULLY_STRAT_RANK` (0.65) for `vo == bltg[fac]`."""
    u = _uid('blr')
    blt = emit_bully_tgt(fb, b, cx, fac)
    fb.op('JNull', reg=blt, offset=u + 'd')
    fb.op('JNotEq', a=vo, b=blt, offset=u + 'd')
    fb.op('Mul', dst=dm, a=dm, b=_ratio(fb, b, BULLY_STRAT_RANK))
    fb.label(u + 'd')


def emit_bully_prefer_lib(fb, b, cx, fac, vo, yes):
    """In `pressmode.py`: jump to `yes` (prefer `PM_LIBERATE` ahead of `PM_PILLAGE`) when `fac` has
    `prefer_liberate` in `EARLY_BULLY_FACS`, `vo == bltg[fac]`, and (`has_councillor(jamis)` or `SpreadingTheFaith`)."""
    if not _PREFER_LIB_FACS:
        return
    u = _uid('bpl')
    blt = emit_bully_tgt(fb, b, cx, fac)
    fb.op('JNull', reg=blt, offset=u + 'd')
    fb.op('JNotEq', a=vo, b=blt, offset=u + 'd')
    is_pl = fb.reg(cx.t('bool'))
    emit_is_in_factions(fb, b, cx, fac, _PREFER_LIB_FACS, is_pl)
    fb.op('JFalse', cond=is_pl, offset=u + 'd')
    jump_if_councillor(fb, b, cx, fac, 'jamis', yes)
    dvl = b.call('ent.Faction.get_developments', fac)
    fb.op('JNull', reg=dvl, offset=u + 'd')
    fb.op('JTrue', cond=b.call('logic.faction.Developments.has', dvl, fb.string('SpreadingTheFaith')), offset=yes)
    fb.label(u + 'd')


def emit_bully_raid_rank(fb, b, cx, fac, vo, eff):
    """In `raidlaunch.py`: multiply `eff` by `BULLY_RAID_RANK` (0.45) for `vo == bltg[fac]` when not under `own_base_siege`."""
    u = _uid('bra')
    fb.op('JNull', reg=vo, offset=u + 'd')
    blt = emit_bully_tgt(fb, b, cx, fac)
    fb.op('JNull', reg=blt, offset=u + 'd')
    fb.op('JNotEq', a=vo, b=blt, offset=u + 'd')
    bks.own_base_siege(fb, b, cx, fac, u + 'd')
    fb.op('Mul', dst=eff, a=eff, b=_ratio(fb, b, BULLY_RAID_RANK))
    fb.label(u + 'd')


def emit_bully_raid_skip(fb, b, cx, fac, vo, skip_lbl):
    """In `raidlaunch.py`: skip neutral (`vo == null`) Pillage targets while `bltg[fac]` is active
    and not under `own_base_siege` so idle early armies attack `bltg` instead of neutral villages."""
    u = _uid('brs')
    fb.op('JNotNull', reg=vo, offset=u + 'd')
    blt = emit_bully_tgt(fb, b, cx, fac)
    fb.op('JNull', reg=blt, offset=u + 'd')
    bks.own_base_siege(fb, b, cx, fac, u + 'd')
    fb.op('JAlways', offset=skip_lbl)
    fb.label(u + 'd')


def emit_bully_doctrine_skip(fb, b, cx, fac, skip_lbl):
    """In `doctrine.py`: jump to `skip_lbl` (skip `WAIT_MIN_UNITS` quality waits) while `bltg[fac] != null`,
    `cp_used < BULLY_DOC_CP` (28), and `solari_carry(fac) > 0`."""
    u = _uid('bds')
    blt = emit_bully_tgt(fb, b, cx, fac)
    fb.op('JNull', reg=blt, offset=u + 'd')
    c_cp = b.const('i32', RES_CP)
    cap = b.call('ent.Faction.getCachedResProd', fac, c_cp)
    free = b.call('ent.Faction.getCachedResNetProd', fac, c_cp)
    used = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=used, a=cap, b=free)
    fb.op('JSGte', a=used, b=b.const('f64', BULLY_DOC_CP), offset=u + 'd')
    _, _, carry = solari_carry(fb, b, cx, fac)
    fb.op('JSGt', a=carry, b=b.const('f64', 0), offset=skip_lbl)
    fb.label(u + 'd')


def _near_enemy_base(fb, b, cx, e, v, yes):
    """Jump to `yes` when village `v` stands within `DMZ_BASE_R` of an active main base of faction `e`."""
    no, lo = _uid('ebn'), _uid('ebl')
    mbs = b.field(e, 'mainBases')
    fb.op('JNull', reg=mbs, offset=no)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(lo)
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=no)
    mb = b.as_a(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure', lo)
    fb.op('Incr', dst=k)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset=lo)
    ve, me = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ve, src=v)
    fb.op('Mov', dst=me, src=mb)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ve, me), b=b.const('f64', DMZ_BASE_R), offset=yes)
    fb.op('JAlways', offset=lo)
    fb.label(no)


def build_early_bully_tick(cx, helpers, fpow, defend, land, stance):
    """aimod_early_bully(mil, dt): 100% FoW-safe map-layout-dependent early bully target selector (every 10s)."""
    f64, i32, b_t = cx.t('f64'), cx.t('i32'), cx.t('bool')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), f64], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=b.field(fac, 'aiController'), offset='end')
    vanilla_gate(fb, b, fac, 'end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    t = fb.reg(f64)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    _tick(fb, b, cx, t, BULLY_T, 'end')

    bltg_m = _global_map(fb, b, cx, BULLY_TGT)
    blts_m = _global_map(fb, b, cx, BULLY_STALE)
    blth_m = _global_map(fb, b, cx, BULLY_HOT)
    inc = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=inc)
    inc_v = b.call('haxe.ds.ObjectMap.get', bltg_m, fb.dyn(fac))
    fb.op('JNull', reg=inc_v, offset='no_inc')
    fb.op('Mov', dst=inc, src=b.as_a(inc_v, 'ent.Faction', 'no_inc'))
    fb.label('no_inc')

    # ---- Profile lookup for EARLY_BULLY_FACS
    zi, zero, big = b.const('i32', 0), b.const('f64', 0), b.const('f64', 1 << 30)
    p_start, p_end, p_ratio, p_dist = (fb.reg(f64) for _ in range(4))
    p_min_a = fb.reg(i32)
    fk = b.field(fac, 'kind')
    fb.op('JNull', reg=fk, offset='clear')
    for fname, (s_s, e_s, m_a, p_r, m_d, _pl) in EARLY_BULLY_FACS.items():
        nx = _uid('ebk')
        fb.op('JNotEq', a=b.call('String.__compare', fk, fb.dyn(fb.string(fname))), b=zi, offset=nx)
        fb.op('Mov', dst=p_start, src=b.const('f64', s_s))
        fb.op('Mov', dst=p_end, src=b.const('f64', e_s))
        fb.op('Mov', dst=p_min_a, src=b.const('i32', m_a))
        fb.op('Mov', dst=p_ratio, src=_ratio(fb, b, p_r))
        fb.op('Mov', dst=p_dist, src=b.const('f64', m_d))
        fb.op('JAlways', offset='prof_ok')
        fb.label(nx)
    fb.op('JAlways', offset='clear')
    fb.label('prof_ok')

    # ---- Eligibility & Off-Ramps (any failure clears BULLY_TGT immediately)
    fb.op('JSLt', a=t, b=p_start, offset='clear')
    fb.op('JSGt', a=t, b=p_end, offset='clear')
    # PLAN_LEVEL[fac] == 0
    plv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=plv, offset='pl_ok')
    pli = fb.reg(i32)
    fb.op('SafeCast', dst=pli, src=plv)
    fb.op('JNotEq', a=pli, b=zi, offset='clear')
    fb.label('pl_ok')
    # No home crisis: own_base_siege and RECOVER_POST always clear; ordinary village defend / rly
    # only block fresh picks so brief border skirmishes never clear an incumbent `bltg` (and never
    # cause `frontcap.py` to truce `bltg` mid-skirmish; `raidlaunch.py` and `strat.py` already pause
    # attacking while `defend != null`).
    bks.own_base_siege(fb, b, cx, fac, 'clear')
    fb.op('JNotNull', reg=inc, offset='def_ok')
    dfs = fb.reg(cx.t('ent.Structure'))
    fb.op('Call1', dst=dfs, fun=defend, arg0=fac)
    fb.op('JNotNull', reg=dfs, offset='clear')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(fac)), offset='clear')
    fb.label('def_ok')
    spv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spost'), fb.dyn(fac))
    fb.op('JNull', reg=spv, offset='sp_ok')
    spi = fb.reg(i32)
    fb.op('SafeCast', dst=spi, src=spv)
    fb.op('JEq', a=spi, b=b.const('i32', RECOVER_POST), offset='clear')
    fb.label('sp_ok')
    # Economy healthy: Solari >= 0, solari_carry >= 0, Water >= 0
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)), b=zero, offset='clear')
    _, _, carry = solari_carry(fb, b, cx, fac)
    fb.op('JSLt', a=carry, b=zero, offset='clear')
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER)), b=zero, offset='clear')
    # Opening settled: owned villages >= 2
    my_vils = b.call('ent.Faction.getVillages', fac)
    fb.op('JNull', reg=my_vils, offset='clear')
    fb.op('JSLt', a=b.field(my_vils, 'length'), b=b.const('i32', 2), offset='clear')
    # Force ready: living combat armies >= min_armies and mp >= RALLY_MIN_H
    marr, mlen = _my_armies(fb, b, fac, 'clear')
    ai, na = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=na, src=zi)
    ma = _army_loop(fb, b, marr, mlen, ai, 'ma_l', 'ma_d')
    fb.op('JNotNull', reg=b.field(ma, 'harvestComponent'), offset='ma_l')
    fb.op('Incr', dst=na)
    fb.op('JAlways', offset='ma_l')
    fb.label('ma_d')
    fb.op('JSLt', a=na, b=p_min_a, offset='clear')
    mp = fb.reg(f64)
    fb.op('Call2', dst=mp, fun=fpow, arg0=fac, arg1=fac)
    fb.op('JSLt', a=mp, b=b.const('f64', RALLY_MIN_H), offset='clear')

    # ---- Precompute clean-1v1 hot-war rivals (living at-war W with visible/reconned structure <= FRONT_R)
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='clear')
    villages = b.field(st, 'villages')
    fb.op('JNull', reg=villages, offset='clear')
    vn = b.field(villages, 'length')
    hot_cnt, fi, si, vi = (fb.reg(i32) for _ in range(4))
    hot_only = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=hot_cnt, src=zi)
    fb.op('Null', dst=hot_only)
    se, ve = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    d = fb.reg(f64)
    fb.op('Mov', dst=fi, src=zi)
    b.loop_head('hw_f')
    fb.op('JSGte', a=fi, b=b.field(facs, 'length'), offset='hw_done')
    wf = b.as_a(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction', 'hw_fnx')
    fb.op('JEq', a=wf, b=fac, offset='hw_fnx')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', wf), offset='hw_fnx')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, wf), offset='hw_fnx')
    wsts = b.cast(fb.get(wf, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=wsts, offset='hw_fnx')
    fb.op('Mov', dst=si, src=zi)
    b.loop_head('hw_s')
    fb.op('JSGte', a=si, b=b.field(wsts, 'length'), offset='hw_fnx')
    ws = b.as_a(b.call('hl.types.ArrayObj.getDyn', wsts, si), 'ent.Structure', 'hw_snx')
    fb.op('Mov', dst=se, src=ws)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='hw_snx')
    wsz = b.call('ent.Entity.get_zone', ws)
    fb.op('JNull', reg=wsz, offset='hw_snx')
    fb.op('JNotEq', a=b.field(wsz, 'owner'), b=wf, offset='hw_snx')
    fb.op('JTrue', cond=b.call('ent.Structure.isReconnedFaction', ws, fac), offset='hw_vis')
    fb.op('JFalse', cond=b.call('ent.Faction.isInVisibleCell', fac, se), offset='hw_snx')
    fb.label('hw_vis')
    fb.op('Call2', dst=d, fun=land, arg0=fac, arg1=se)
    fb.op('JSGt', a=d, b=b.const('f64', FRONT_R), offset='hw_snx')
    fb.op('Incr', dst=hot_cnt)
    fb.op('Mov', dst=hot_only, src=wf)
    fb.op('JAlways', offset='hw_fnx')
    fb.label('hw_snx')
    fb.op('Incr', dst=si)
    fb.op('JAlways', offset='hw_s')
    fb.label('hw_fnx')
    fb.op('Incr', dst=fi)
    fb.op('JAlways', offset='hw_f')
    fb.label('hw_done')
    # When `hot_cnt >= 3`: clear immediately. When `hot_cnt == 2` and an incumbent `bltg` is already set & at war,
    # grant a `BULLY_HOT_GRACE` (90 s) window so `frontcap.py` (`consol`) truces the non-bully rival instead of `bltg`.
    fb.op('JSGte', a=hot_cnt, b=b.const('i32', 3), offset='clear')
    fb.op('JSLt', a=hot_cnt, b=b.const('i32', 2), offset='hw_clr_h')
    fb.op('JNull', reg=inc, offset='clear')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, inc), offset='clear')
    hw_age = fb.reg(f64)
    _age(fb, b, cx, blth_m, fac, t, 'hw_set_h', dst=hw_age)
    fb.op('JSGt', a=hw_age, b=b.const('f64', BULLY_HOT_GRACE), offset='clear')
    fb.op('JAlways', offset='hw_ok')
    fb.label('hw_set_h')
    b.call('haxe.ds.ObjectMap.set', blth_m, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset='hw_ok')
    fb.label('hw_clr_h')
    b.call('haxe.ds.ObjectMap.remove', blth_m, fb.dyn(fac))
    fb.label('hw_ok')

    # ---- 100% FoW-Safe Neighbor Scan (rank: at-war > min d_land > lowest visible fpow)
    dmz_m = _pair_map(fb, b, cx, 'dmz', fac)
    best_e = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=best_e)
    best_war, ewar, is_inc, has_exp, has_atk, rp_hit = (fb.reg(b_t) for _ in range(6))
    fb.op('Bool', dst=best_war, value=False)
    best_d, best_ep, ep, req, min_d, min_ad, st_age = (fb.reg(f64) for _ in range(7))
    fb.op('Mov', dst=best_d, src=big)
    fb.op('Mov', dst=best_ep, src=big)
    stc, dmz_n = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=fi, src=zi)
    b.loop_head('ef')
    fb.op('JSGte', a=fi, b=b.field(facs, 'length'), offset='ef_done')
    e = b.as_a(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction', 'ef_nx')
    fb.op('JEq', a=e, b=fac, offset='ef_nx')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', e), offset='ef_nx')
    # Skip truced rivals (`State.areAtPeace` == Truce; `canBeAttacked` can still return true during a Truce)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtPeace', st, fac, e), offset='ef_nx')
    # Clean 1v1 gate: if already in 1 hot war, only that rival may be targeted; during hot_cnt == 2 grace, only incumbent
    fb.op('JSLte', a=hot_cnt, b=zi, offset='ef_1v1')
    fb.op('JEq', a=hot_cnt, b=b.const('i32', 2), offset='ef_2h')
    fb.op('JNotEq', a=e, b=hot_only, offset='ef_nx')
    fb.op('JAlways', offset='ef_1v1')
    fb.label('ef_2h')
    fb.op('JNotEq', a=e, b=inc, offset='ef_nx')
    fb.label('ef_1v1')
    # Roleplay ban & coalition partner checks
    if 'rpban' in helpers:
        fb.op('Call2', dst=rp_hit, fun=helpers['rpban'], arg0=fac, arg1=e)
        fb.op('JTrue', cond=rp_hit, offset='ef_nx')
    fb.op('Call2', dst=stc, fun=stance, arg0=fac, arg1=e)
    fb.op('JEq', a=stc, b=b.const('i32', ST_PARTNER), offset='ef_nx')
    # FoW-safe strength gate (with 0.85 hysteresis for incumbent)
    fb.op('Bool', dst=is_inc, value=False)
    fb.op('JNotEq', a=e, b=inc, offset='ef_ninc')
    fb.op('Bool', dst=is_inc, value=True)
    fb.label('ef_ninc')
    fb.op('Call2', dst=ep, fun=fpow, arg0=e, arg1=fac)
    fb.op('Mul', dst=req, a=ep, b=p_ratio)
    fb.op('JFalse', cond=is_inc, offset='ef_str')
    fb.op('Mul', dst=req, a=req, b=_ratio(fb, b, BULLY_HYST))
    fb.label('ef_str')
    fb.op('JSLt', a=mp, b=req, offset='ef_nx')
    # DMZ border count for (fac, e)
    fb.op('Mov', dst=dmz_n, src=zi)
    dv_raw = b.call('haxe.ds.ObjectMap.get', dmz_m, fb.dyn(e))
    fb.op('JNull', reg=dv_raw, offset='ef_dmz_d')
    fb.op('SafeCast', dst=dmz_n, src=dv_raw)
    fb.label('ef_dmz_d')
    # Scan E's reconned/visible non-main-base exposed villages
    fb.op('Bool', dst=has_exp, value=False)
    fb.op('Bool', dst=has_atk, value=False)
    fb.op('Mov', dst=min_d, src=big)
    fb.op('Mov', dst=min_ad, src=big)
    fb.op('Mov', dst=vi, src=zi)
    b.loop_head('ev')
    fb.op('JSGte', a=vi, b=vn, offset='ev_done')
    v = b.as_a(b.call('hl.types.ArrayObj.getDyn', villages, vi), 'ent.Structure', 'ev_nx')
    fb.op('Mov', dst=ve, src=v)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ve), offset='ev_nx')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', v), offset='ev_nx')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=e, offset='ev_nx')
    # FoW-safe visibility: reconned OR currently visible
    fb.op('JTrue', cond=b.call('ent.Structure.isReconnedFaction', v, fac), offset='ev_vis')
    fb.op('JFalse', cond=b.call('ent.Faction.isInVisibleCell', fac, ve), offset='ev_nx')
    fb.label('ev_vis')
    # Skip villages under E's main-base guns
    _near_enemy_base(fb, b, cx, e, v, 'ev_nx')
    # Exposure: d_land <= max_dist_u OR dmz[fac][e] >= 1
    fb.op('Call2', dst=d, fun=land, arg0=fac, arg1=ve)
    fb.op('JSLte', a=d, b=p_dist, offset='ev_exp')
    fb.op('JSLt', a=dmz_n, b=b.const('i32', 1), offset='ev_nx')
    fb.label('ev_exp')
    fb.op('Bool', dst=has_exp, value=True)
    fb.op('JSGte', a=d, b=min_d, offset='ev_chk_atk')
    fb.op('Mov', dst=min_d, src=d)
    fb.label('ev_chk_atk')
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', ve, fac), offset='ev_nx')
    fb.op('Bool', dst=has_atk, value=True)
    fb.op('JSGte', a=d, b=min_ad, offset='ev_nx')
    fb.op('Mov', dst=min_ad, src=d)
    fb.label('ev_nx')
    fb.op('Incr', dst=vi)
    fb.op('JAlways', offset='ev')
    fb.label('ev_done')
    fb.op('JFalse', cond=has_exp, offset='ef_nx')
    fb.op('JTrue', cond=has_atk, offset='ef_atk_ok')
    # No currently attackable exposed village: reject fresh picks; incumbent allowed up to BULLY_STALE_T
    fb.op('JFalse', cond=is_inc, offset='ef_nx')
    _age(fb, b, cx, blts_m, fac, t, 'ef_st_set', dst=st_age)
    fb.op('JSGt', a=st_age, b=b.const('f64', BULLY_STALE_T), offset='ef_nx')
    fb.op('JAlways', offset='ef_rank')
    fb.label('ef_st_set')
    b.call('haxe.ds.ObjectMap.set', blts_m, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset='ef_rank')
    fb.label('ef_atk_ok')
    fb.op('Mov', dst=min_d, src=min_ad)
    fb.op('JFalse', cond=is_inc, offset='ef_rank')
    b.call('haxe.ds.ObjectMap.remove', blts_m, fb.dyn(fac))
    # Rank: (1) already at war, (2) shortest min_d, (3) lowest visible ep
    fb.label('ef_rank')
    fb.op('Mov', dst=ewar, src=b.call('logic.state.State.areAtWar', st, fac, e))
    fb.op('JNull', reg=best_e, offset='ef_take')
    fb.op('JFalse', cond=ewar, offset='ef_r_nw')
    fb.op('JFalse', cond=best_war, offset='ef_take')
    fb.op('JAlways', offset='ef_r_d')
    fb.label('ef_r_nw')
    fb.op('JTrue', cond=best_war, offset='ef_nx')
    fb.label('ef_r_d')
    fb.op('JSLt', a=min_d, b=best_d, offset='ef_take')
    fb.op('JSGt', a=min_d, b=best_d, offset='ef_nx')
    fb.op('JSGte', a=ep, b=best_ep, offset='ef_nx')
    fb.label('ef_take')
    fb.op('Mov', dst=best_e, src=e)
    fb.op('Mov', dst=best_war, src=ewar)
    fb.op('Mov', dst=best_d, src=min_d)
    fb.op('Mov', dst=best_ep, src=ep)
    fb.label('ef_nx')
    fb.op('Incr', dst=fi)
    fb.op('JAlways', offset='ef')
    fb.label('ef_done')

    fb.op('JNull', reg=best_e, offset='clear')
    fb.op('JEq', a=best_e, b=inc, offset='same_tgt')
    b.call('haxe.ds.ObjectMap.remove', blts_m, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.set', bltg_m, fb.dyn(fac), fb.dyn(best_e))
    b.call('haxe.ds.ObjectMap.set', _throttle_map(fb, b, cx, 'ebul'), fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset='log_set')
    fb.label('same_tgt')
    b.call('haxe.ds.ObjectMap.set', bltg_m, fb.dyn(fac), fb.dyn(best_e))
    _throttle(fb, b, cx, 'ebul', fac, BULLY_LOG_T, 'end')
    fb.label('log_set')
    _log_ev(fb, b, cx, helpers, 'ebully', [('f', fb.get(fac, 'kind')), ('act', fb.string('set')),
                                           ('tgt', fb.get(best_e, 'kind')), ('war', best_war),
                                           ('d', best_d), ('mp', mp), ('ep', best_ep)])
    fb.op('JAlways', offset='end')

    fb.label('clear')
    b.call('haxe.ds.ObjectMap.remove', bltg_m, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', blts_m, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', blth_m, fb.dyn(fac))
    fb.op('JNull', reg=inc, offset='end')
    _log_ev(fb, b, cx, helpers, 'ebully', [('f', fb.get(fac, 'kind')), ('act', fb.string('clear')),
                                           ('tgt', fb.get(inc, 'kind'))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
