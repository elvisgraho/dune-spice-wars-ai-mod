"""Proactive 1-by-1 base-kill targeting (extracted from rules/victory.py, EARLY-PRESSURE Stage 3A; CORRINO-FRONT #1b & #4).

Runs when a faction has no real victory deadline (Domination-only, no consensus leader, or leading with no rival):
- Preserves a half-dead sticky incumbent (`lifeRatio <= vp_close`) and counters any detected assassin immediately.
- When an active level-2 campaign drops below `PROACTIVE_KEEP` combat armies: if the incumbent target base is already
  visibly damaged (`lifeRatio <= PROACTIVE_DMG_HOLD_HP`), keep `PLAN_LEVEL = 2` alive down to `PROACTIVE_KEEP_DMG`
  armies while solvent (`sol >= 0`, `sol_net >= 0`) and not under own-base siege so `bkcamp` regroups & rebuilds;
  otherwise record a bounded remembered front (`bks.PREV_TGT`/`PREV_BASE`/`PREV_HP`/`PREV_T`) and drop cleanly.
- Validates `P_POST` / `PM_POST` / `GF_POST` against the incumbent's bound base (`P_POST_B`), freshness
  (`P_POST_T <= BC_D_FRESH`), inactive campaign phase (`PHASE < 1`), and absence of recent `GO`/`STRIKE`
  (`< PROACTIVE_STALL_T`), and recognizes active village siege progress (`spv[fac]` owned by `ot` with
  `siege.besiegingFaction == fac`) before declaring a stall.
- On stall, records a `V_STALL_SKIP` cooldown (`PROACTIVE_STALL_T - 5` s to absorb tick jitter) for `ot`, clears any
  remembered front, and re-picks across all legal enemies, releasing cleanly to `none`/`lead` when none exist.
- On a fresh pick (`stall == False`), avoids locking onto a guaranteed-`gfar` far target (`act_ok == 0`,
  `bdist > FRONT_R`) when a closer living non-self enemy exists (e.g. on a short Peace grace period).
- Ranks legal candidates by actionability first (enemy base or village within `FRONT_R`, or already-damaged remembered
  front), then effective distance blending actual combat army proximity (`PROACT_ARMY_W` = 75%) and nearest own active
  base distance (25%), adjusted for active War, Peace/Truce break cost, prior base damage, and valid remembered front,
  then lowest fog-visible `fpow`."""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules import bkstate as bks
from rules.pairs import _reasons
from rules.supply import build_nodrain_dist

PROACTIVE_START = 10      # living combat armies (non-militia, non-harvester) to launch a proactive 1-by-1 base kill
PROACTIVE_MIN_CP = 60.0   # minimum CP cap (`getCachedResProd(fac, RES_CP)`) to launch a fresh proactive base kill
PROACTIVE_MIN_PW = 600000.0  # minimum living combat power to launch a fresh proactive base kill
PROACTIVE_MAX_ENEMY_K = 0.90  # skip fresh undamaged candidate whose fog-visible `fpow` > this x own combat power
PROACTIVE_KEEP = 5        # ... to keep an already-active proactive base kill on an undamaged target across battle losses
PROACTIVE_KEEP_DMG = 1    # ... lowered floor when the incumbent target base is visibly damaged (<= PROACTIVE_DMG_HOLD_HP)
PROACTIVE_DMG_HOLD_HP = 0.85  # incumbent base life ratio at or below which post-wave casualties regroup instead of dropping lvl=2
PROACTIVE_MIN_STRUCTS = 9 # minimum owned structures to launch a fresh proactive base kill (null-safe if absent)
PROACTIVE_STALL_HP = 0.95 # sticky proactive target still above this life ratio can trigger the gfar stall breaker
PROACTIVE_STALL_T = 300   # s on an undamaged sticky proactive target with fresh P > 0 and Pm <= 0 before stall-skip
PROACT_ARMY_W = 0.75      # share of actual combat army mean distance vs nearest active own base distance (0.25)
PROACT_WAR_BONUS = 150.0  # effective distance credit (u) for continuing an active War
PROACT_PEACE_PEN = 250.0  # effective distance penalty (u) for breaking Peace / Truce
PROACT_DMG_BONUS = 400.0  # effective distance credit (u) x (1 - lifeRatio) when base lifeRatio < PREV_DMG_HP
PROACT_PREV_BONUS = 300.0 # effective distance credit (u) for resuming a valid damaged remembered front
PROACT_CHOAM_MIN = 0.15   # public CHOAM share ratio threshold for proactive threat priority
PROACT_CHOAM_BASE = 0.12  # baseline subtracted before scaling CHOAM threat credit
PROACT_CHOAM_K = 4500.0   # effective distance credit (u) per unit of (choam_ratio - PROACT_CHOAM_BASE)
PROACT_HEG_MIN = 12000.0  # public Hegemony threshold for proactive threat priority
PROACT_HEG_BASE = 10000.0 # baseline subtracted before scaling Hegemony threat credit
PROACT_HEG_K = 0.08       # effective distance credit (u) per point of (heg - PROACT_HEG_BASE)
PROACT_NODMG_T = 750      # s on an undamaged (>= PROACTIVE_STALL_HP) proactive target before threat-switch check
PROACT_SWITCH_MARGIN = 250.0  # min eff_d advantage (u) another legal rival needs to preempt a stalled undamaged target
PROACT_WIN_ETA = 22.0     # days: skip fresh proactive war if our own real non-military finish ETA <= this and fastest
PROACT_WIN_FAR_ETA = 40.0 # days: skip fresh unreachable-gfar (> PROACT_GFAR_D, act_ok == 0) war if own win ETA <= this and fastest
PROACT_GFAR_D = 900.0     # units: mean combat army distance above which a non-actionable fresh target is guaranteed gfar
PROACT_TRUCE_REACH_D = 450.0  # units: nodrain distance beyond which breaking Peace/Truce requires foothold Authority
PROACT_TRUCE_AU = 240.0   # Authority needed to immediately afford a stepping-stone foothold before breaking Peace/Truce


def _own_combat_count(fb, b, cx, fac):
    """i32 register: count of `fac`'s living non-militia, non-harvester combat armies (transported included so worm/shuttle
    transit does not flicker readiness; null/missing `armies` returns 0 cleanly)."""
    cnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    done, lp = _uid('occ'), _uid('ocl')
    arr, alen = _my_armies(fb, b, fac, done)
    i = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, arr, alen, i, lp, done, transported=True)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=lp)
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset=lp)
    fb.label(done)
    return cnt


def _own_combat_pw(fb, b, cx, helpers, fac):
    """f64 register: total living combat power of `fac`'s non-militia, non-harvester armies (transported included so
    worm/shuttle transit does not flicker readiness; null/missing `armies` returns 0.0 cleanly)."""
    tot = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tot, src=b.const('f64', 0))
    done, lp = _uid('ocp'), _uid('ocpl')
    arr, alen = _my_armies(fb, b, fac, done)
    i, ap = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    a = _army_loop(fb, b, arr, alen, i, lp, done, transported=True)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=lp)
    fb.op('Call1', dst=ap, fun=helpers['pw'], arg0=a)
    fb.op('Add', dst=tot, a=tot, b=ap)
    fb.op('JAlways', offset=lp)
    fb.label(done)
    return tot


def _army_mean_dist(fb, b, cx, fac, target_e, fallback_d, dst):
    """dst (f64) = mean distance of `fac`'s living ground combat armies (non-militia, non-harvester) to `target_e`,
    falling back to `fallback_d` when none exist."""
    u = _uid('amd')
    fb.op('Mov', dst=dst, src=fallback_d)
    fb.op('JNull', reg=target_e, offset=u + 'd')
    arr, alen = _my_armies(fb, b, fac, u + 'd')
    i = fb.reg(cx.t('i32'))
    n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    acc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=acc, src=b.const('f64', 0))
    ae = fb.reg(cx.t('ent.Entity'))
    a = _army_loop(fb, b, arr, alen, i, u + 'lp', u + 'fn', transported=False)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u + 'lp')
    fb.op('Mov', dst=ae, src=a)
    fb.op('Add', dst=acc, a=acc, b=b.call('ent.Entity.getDistTo', ae, target_e))
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'fn')
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset=u + 'd')
    nf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=nf, src=n)
    fb.op('SDiv', dst=dst, a=acc, b=nf)
    fb.label(u + 'd')


def _emit_vdec_diag(fb, b, cx, fac, t, otg, tg, lcnt, cad, cbd):
    """Populate decision-switch diagnostics on `vdec` (only runs when `ndc` is True): returns `(ob_e, tb_e, pa_age, pf_e)`
    and fills `lcnt` / `cad` / `cbd` when not already set by `_proactive_target`."""
    u = _uid('vdd')
    ob_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=ob_e)
    fb.op('JNull', reg=otg, offset=u + 'nob')
    fb.op('Mov', dst=ob_e, src=bks.camp_base(fb, b, cx, fac, otg, u + 'nob'))
    fb.label(u + 'nob')
    tb_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=tb_e)
    fb.op('JNull', reg=tg, offset=u + 'ntb')
    fb.op('Mov', dst=tb_e, src=bks.camp_base(fb, b, cx, fac, tg, u + 'ntb'))
    fb.label(u + 'ntb')
    pa_age = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pa_age, src=b.const('f64', -1))
    _age(fb, b, cx, _global_map(fb, b, cx, bks.P_POST_T), fac, t, u + 'npa', dst=pa_age)
    fb.label(u + 'npa')
    pf_e = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=pf_e)
    pfv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PREV_TGT), fb.dyn(fac))
    fb.op('JNull', reg=pfv, offset=u + 'npf')
    fb.op('Mov', dst=pf_e, src=b.as_a(pfv, 'ent.Faction', u + 'npf'))
    fb.label(u + 'npf')
    fb.op('JSGte', a=lcnt, b=b.const('i32', 0), offset=u + 'cnt')
    fb.op('Mov', dst=lcnt, src=_own_combat_count(fb, b, cx, fac))
    fb.label(u + 'cnt')
    fb.op('JNull', reg=tb_e, offset=u + 'dad')
    fb.op('JSGte', a=cbd, b=b.const('f64', 0), offset=u + 'dad')
    dd = _base_dist(fb, b, tb_e, fac)
    fb.op('JSGte', a=dd, b=b.const('f64', 1 << 29), offset=u + 'bdf')
    fb.op('Mov', dst=cbd, src=dd)
    fb.op('JAlways', offset=u + 'bdo')
    fb.label(u + 'bdf')
    omb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=omb, offset=u + 'dad')
    oe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=oe, src=omb)
    fb.op('Mov', dst=cbd, src=b.call('ent.Entity.getDistTo', oe, tb_e))
    fb.label(u + 'bdo')
    _army_mean_dist(fb, b, cx, fac, tb_e, cbd, cad)
    fb.label(u + 'dad')
    return ob_e, tb_e, pa_age, pf_e


def _proactive_target(fb, b, cx, helpers, fac, st, vtgt, vdid, t, dst, no, routes, vp_close=0.55,
                      out_br=None, out_cnt=None, out_ad=None, out_bd=None):
    """Select a proactive 1-by-1 base-kill target into `dst` (ent.Faction) and fall through; jump to `no` when `fac`
    lacks military readiness or has no legal replacement.
    1. Below `PROACTIVE_KEEP`: if on an active level-2 campaign against a live active Main Base (not at Peace) that is
       already visibly damaged (`lifeRatio <= PROACTIVE_DMG_HOLD_HP`), hold `PLAN_LEVEL = 2` down to `PROACTIVE_KEEP_DMG`
       armies while solvent (`sol >= 0`, `sol_net >= 0`) and not under own-base siege; otherwise record
       `(enemy, base, hp, t)` into `bks.PREV_*` (when `< PREV_DMG_HP`) and drop cleanly without holding claims.
    2. Sticky incumbent check (`bkv >= 2` on a living `vtgt != fac` with `get_mainBase != null`, down to `PROACTIVE_KEEP`
       combat armies): if the incumbent base is already heavily damaged (`lifeRatio <= vp_close`), finish the kill.
    3. Active-assassination counter-target override: if `fac.stateData.assassinationDetected[0]` is a living enemy
       (`!= fac`, `get_mainBase != null`), target it immediately and clear any remembered front.
    4. Sticky incumbent hold & validated stall breaker: keep sticky incumbent `ot` while alive unless its base is still
       near full HP (`lifeRatio > PROACTIVE_STALL_HP`), we have been on `ot` for at least `PROACTIVE_STALL_T` s, no
       active village siege against `ot` is underway (`spv[fac]`), and a fresh (`<= BC_D_FRESH`) base-bound
       (`P_POST_B == ot_be`) reading reports `P_POST > 0` and `PM_POST <= 0`. On stall, stamp `V_STALL_SKIP[fac][ot] = t`,
       clear remembered front, and search legal alternatives, releasing cleanly (`no`) if none exist.
    5. Otherwise require `PROACTIVE_START` combat armies, `getCachedResProd(fac, RES_CP) >= PROACTIVE_MIN_CP`,
       `fac.structures.array.length >= PROACTIVE_MIN_STRUCTS` (null-safe if `structures` absent), and living combat
       power `_own_combat_pw >= PROACTIVE_MIN_PW`, revalidate any remembered front (`bks.valid_prev_front`), skip
       undamaged candidates (`lifeRatio > PROACTIVE_DMG_HOLD_HP`) whose fog-visible `fpow > PROACTIVE_MAX_ENEMY_K * own_pw`,
       and pick the best legal, non-stall-skipped living enemy ranked by `(act_ok DESC, eff_d ASC, fpow ASC)` where
       `eff_d` blends actual combat army proximity (75%) + base distance (25%), adjusted for War/Peace, base damage,
       and remembered front."""
    u = _uid('pro')

    def _br(text):
        if out_br is not None:
            fb.op('Mov', dst=out_br, src=fb.string(text))

    _br('low')
    if out_cnt is not None:
        fb.op('Mov', dst=out_cnt, src=b.const('i32', 0))
    if out_ad is not None:
        fb.op('Mov', dst=out_ad, src=b.const('f64', -1))
    if out_bd is not None:
        fb.op('Mov', dst=out_bd, src=b.const('f64', -1))
    own_mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=own_mb, offset=no)
    cnt = _own_combat_count(fb, b, cx, fac)
    if out_cnt is not None:
        fb.op('Mov', dst=out_cnt, src=cnt)
    fb.op('JSGte', a=cnt, b=b.const('i32', PROACTIVE_KEEP), offset=u + 'kpok')
    # Dropping below PROACTIVE_KEEP: remember the active level-2 front (without keeping claims or PLAN_LEVEL=2).
    bks.plan_level_below(fb, b, cx, fac, 2, u + 'kpl')
    dr_v = b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac))
    fb.op('JNull', reg=dr_v, offset=u + 'kpl')
    dr_f = b.as_a(dr_v, 'ent.Faction', u + 'kpl')
    fb.op('JEq', a=dr_f, b=fac, offset=u + 'kpl')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtPeace', st, fac, dr_f), offset=u + 'kpl')
    dr_be = bks.camp_base(fb, b, cx, fac, dr_f, u + 'kpl')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', dr_be), offset=u + 'kpl')
    dr_bs = b.as_a(dr_be, 'ent.Structure', u + 'kpl')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', dr_bs), offset=u + 'kpl')
    dr_hp = b.call('ent.Entity.get_lifeRatio', dr_be)
    # Damaged incumbent hold: when the incumbent target base is already visibly damaged (<= PROACTIVE_DMG_HOLD_HP),
    # keep lvl=2 down to PROACTIVE_KEEP_DMG armies (while solvent and not under own-base siege) so bkcamp cleanly
    # regroups and rebuilds instead of tearing down the campaign after every wave.
    fb.op('JSLt', a=cnt, b=b.const('i32', PROACTIVE_KEEP_DMG), offset=u + 'kdr')
    fb.op('JSGt', a=dr_hp, b=_ratio(fb, b, PROACTIVE_DMG_HOLD_HP), offset=u + 'kdr')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)), b=b.const('f64', 0), offset=u + 'kdr')
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)), b=b.const('f64', 0), offset=u + 'kdr')
    cx_h = getattr(cx, 'helpers', None) or {}
    if 'threat' in cx_h and 'forecast' in cx_h:
        bks.own_base_siege(fb, b, cx, fac, u + 'kdr')
    _br('keep')
    fb.op('JSGt', a=dr_hp, b=_ratio(fb, b, vp_close), offset=u + 'kdh')
    _br('close')
    fb.label(u + 'kdh')
    fb.op('Mov', dst=dst, src=dr_f)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'kdr')
    fb.op('JSGte', a=dr_hp, b=_ratio(fb, b, bks.PREV_DMG_HP), offset=u + 'kpc')
    bks.set_prev_front(fb, b, cx, fac, dr_f, dr_be, dr_hp, t)
    fb.op('JAlways', offset=u + 'kpd')
    fb.label(u + 'kpc')
    bks.clear_prev_front(fb, b, cx, fac)
    fb.label(u + 'kpd')
    _br('drop')
    fb.op('JAlways', offset=no)
    fb.label(u + 'kpl')
    _br('low')
    fb.op('JAlways', offset=no)
    fb.label(u + 'kpok')
    ot = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=ot)
    ot_mb = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=ot_mb)
    ot_lr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ot_lr, src=b.const('f64', 1))
    stall = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=stall, value=False)
    ndmg_chk = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ndmg_chk, value=False)
    own_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=own_e, src=own_mb)
    xe = fb.reg(cx.t('ent.Entity'))
    bks.plan_level_below(fb, b, cx, fac, 2, u + 'asn')
    otv = b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac))
    fb.op('JNull', reg=otv, offset=u + 'asn')
    ot0 = b.cast(otv, 'ent.Faction')
    fb.op('JEq', a=ot0, b=fac, offset=u + 'asn')
    ot_mb0 = bks.camp_base(fb, b, cx, fac, ot0, u + 'asn')
    fb.op('Mov', dst=ot, src=ot0)
    fb.op('Mov', dst=ot_mb, src=ot_mb0)
    fb.op('Mov', dst=ot_lr, src=b.call('ent.Entity.get_lifeRatio', ot_mb))
    fb.op('JSGt', a=ot_lr, b=_ratio(fb, b, vp_close), offset=u + 'asn')
    _br('close')
    fb.op('Mov', dst=dst, src=ot)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'asn')
    det = b.cast(fb.get(fac, 'stateData', 'assassinationDetected', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=det, offset=u + 'stk')
    fb.op('JSLte', a=b.field(det, 'length'), b=b.const('i32', 0), offset=u + 'stk')
    att = b.cast(b.call('hl.types.ArrayObj.getDyn', det, b.const('i32', 0)), 'ent.Faction')
    fb.op('JNull', reg=att, offset=u + 'stk')
    fb.op('JEq', a=att, b=fac, offset=u + 'stk')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', att), offset=u + 'stk')
    bks.clear_prev_front(fb, b, cx, fac)
    _br('asn')
    fb.op('Mov', dst=dst, src=att)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'stk')
    # Count living non-self rival factions (`alive_en`) and read own vs fastest rival real non-military finish ETA
    # (`REAL_ETA`, skipped in Domination-only mode where `ROUTES_RAW == 0`).
    alive_en = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=alive_en, src=b.const('i32', 0))
    own_eta = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=own_eta, src=b.const('f64', bks.ETA_MAX))
    best_en_eta = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best_en_eta, src=b.const('f64', bks.ETA_MAX))
    bkd = _global_map(fb, b, cx, bks.REAL_ETA)
    fb.op('JEq', a=routes, b=b.const('i32', 0), offset=u + 'eod')
    # Use our private Hegemony forecast. Even a contested CHOAM finish can justify
    # postponing an optional war, though only a clear holder can commit to racing.
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.OWN_ETA), fac, u + 'eo_ch', dst=own_eta)
    fb.label(u + 'eo_ch')
    own_ch = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.ROUTE_CHOAM), fac, u + 'eo_ok', dst=own_ch)
    fb.op('JSGte', a=own_ch, b=own_eta, offset=u + 'eo_ok')
    fb.op('Mov', dst=own_eta, src=own_ch)
    fb.label(u + 'eo_ok')
    fb.op('JSGte', a=own_eta, b=b.const('f64', 0), offset=u + 'eod')
    fb.op('Mov', dst=own_eta, src=b.const('f64', bks.ETA_MAX))
    fb.label(u + 'eod')
    en_eta = fb.reg(cx.t('f64'))
    al_facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=al_facs, offset=u + 'ald')
    al_i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=al_i, src=b.const('i32', 0))
    al_f = fb.reg(cx.t('ent.Faction'))
    al_e = fb.reg(cx.t('ent.Entity'))
    b.loop_head(u + 'all')
    fb.op('JSGte', a=al_i, b=b.field(al_facs, 'length'), offset=u + 'ald')
    fb.op('Mov', dst=al_f, src=b.cast(b.call('hl.types.ArrayObj.getDyn', al_facs, al_i), 'ent.Faction'))
    fb.op('Incr', dst=al_i)
    fb.op('JNull', reg=al_f, offset=u + 'all')
    fb.op('JEq', a=al_f, b=fac, offset=u + 'all')
    al_mb = b.call('ent.Faction.get_mainBase', al_f)
    fb.op('JNull', reg=al_mb, offset=u + 'all')
    fb.op('Mov', dst=al_e, src=al_mb)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', al_e), offset=u + 'all')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', al_mb), offset=u + 'all')
    fb.op('Incr', dst=alive_en)
    _map_val(fb, b, cx, bkd, al_f, u + 'all', dst=en_eta)
    fb.op('JSLt', a=en_eta, b=b.const('f64', 0), offset=u + 'all')
    fb.op('JSGte', a=en_eta, b=best_en_eta, offset=u + 'all')
    fb.op('Mov', dst=best_en_eta, src=en_eta)
    fb.op('JAlways', offset=u + 'all')
    fb.label(u + 'ald')
    fb.op('JNull', reg=ot, offset=u + 'new')
    fb.op('JSLt', a=ot_lr, b=_ratio(fb, b, PROACTIVE_STALL_HP), offset=u + 'keep')
    did_i = fb.reg(cx.t('i32'))
    _map_val(fb, b, cx, vdid, fac, u + 'keep', dst=did_i, typ='i32')
    age = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=age, src=did_i)
    fb.op('Sub', dst=age, a=t, b=age)
    fb.op('JSLt', a=age, b=b.const('f64', PROACTIVE_STALL_T), offset=u + 'keep')
    # Active village siege/occupation against `ot` is real progress for the gfar stall breaker (but still
    # subject to the 750s undamaged-base progress check below).
    spv_raw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spv'), fb.dyn(fac))
    fb.op('JNull', reg=spv_raw, offset=u + 'nvs')
    pvs = b.cast(spv_raw, 'ent.Structure')
    fb.op('JNull', reg=pvs, offset=u + 'nvs')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', pvs), b=ot, offset=u + 'nvs')
    psg = b.field(pvs, 'siege')
    fb.op('JNull', reg=psg, offset=u + 'nvs')
    fb.op('JEq', a=b.field(psg, 'besiegingFaction'), b=fac, offset=u + 'ndmg')
    fb.label(u + 'nvs')
    # Active campaign phase (1=muster, 2=go/strike, 3=regroup) or recent go/strike (< PROACTIVE_STALL_T) is NOT gfar-stalled.
    ot_be = bks.camp_base(fb, b, cx, fac, ot, u + 'ndmg')
    phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(ot_be))
    fb.op('JNull', reg=phv, offset=u + 'nph')
    phi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=phi, src=phv)
    fb.op('JSGte', a=phi, b=b.const('i32', 1), offset=u + 'ndmg')
    fb.label(u + 'nph')
    go_age = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, bks.GO), ot_be, t, u + 'ngo', dst=go_age)
    fb.op('JSLt', a=go_age, b=b.const('f64', PROACTIVE_STALL_T), offset=u + 'ndmg')
    fb.label(u + 'ngo')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.STRIKE), ot_be, t, u + 'nstr', dst=go_age)
    fb.op('JSLt', a=go_age, b=b.const('f64', PROACTIVE_STALL_T), offset=u + 'ndmg')
    fb.label(u + 'nstr')
    # Validate that P_POST / PM_POST belong to `ot`'s campaign base and are fresh (<= BC_D_FRESH).
    ppb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.P_POST_B), fb.dyn(fac))
    fb.op('JNotEq', a=ppb, b=fb.dyn(ot_be), offset=u + 'ndmg')
    ppt = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, bks.P_POST_T), fac, t, u + 'ndmg', dst=ppt)
    fb.op('JSGt', a=ppt, b=b.const('f64', bks.BC_D_FRESH), offset=u + 'ndmg')
    pv = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.P_POST), fac, u + 'ndmg', dst=pv)
    fb.op('JSLte', a=pv, b=b.const('f64', 0), offset=u + 'ndmg')
    pmv = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PM_POST), fac, u + 'ndmg', dst=pmv)
    fb.op('JSGt', a=pmv, b=b.const('f64', 0), offset=u + 'ndmg')
    # Confirm gfar caused Pm == 0: explicit GF_POST <= 0 (always written with P_POST in live games) means transient
    # busy/flee/heal/resupply rather than gfar -> fall through to nodmg check (absent/null triggers stall for minimal fixtures).
    gfv = fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.GF_POST), fac, u + 'ngf', dst=gfv)
    fb.op('JSLte', a=gfv, b=b.const('f64', 0), offset=u + 'ndmg')
    fb.label(u + 'ngf')
    fb.op('JSGt', a=alive_en, b=b.const('i32', 1), offset=u + 'stgo')
    # 1v1 retention guard: keep fighting the sole rival when no non-military win is viable (e.g. Domination-only)
    # or the campaign isn't voluntary; if a 1v1 voluntary campaign is gfar-deadlocked at phase 0 (Pm <= 0, M == 0,
    # GF > 0) for >= PROACTIVE_STALL_T while our own non-military win is viable (`own_eta < ETA_MAX`), drop cleanly
    # and stamp V_STALL_SKIP so `vplan` can accelerate instead of locking forever (Match #51 107:10-116:40).
    bks.plan_voluntary(fb, b, cx, fac, u + 'keep')
    fb.op('JSGte', a=own_eta, b=b.const('f64', bks.ETA_MAX), offset=u + 'keep')
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.M_POST_B), fb.dyn(fac)),
          b=fb.dyn(ot_be), offset=u + '1vd')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.M_POST_T), fac, t, u + '1vd', dst=ppt)
    fb.op('JSGt', a=ppt, b=b.const('f64', bks.BC_D_FRESH), offset=u + '1vd')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.M_POST), fac, u + '1vd', dst=pmv)
    fb.op('JSGt', a=pmv, b=b.const('f64', 0), offset=u + 'keep')
    fb.label(u + '1vd')
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, bks.V_STALL_SKIP, fac), fb.dyn(ot), fb.dyn(t))
    bks.clear_prev_front(fb, b, cx, fac)
    fb.op('JAlways', offset=u + 'non')
    fb.label(u + 'stgo')
    fb.op('Bool', dst=stall, value=True)
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, bks.V_STALL_SKIP, fac), fb.dyn(ot), fb.dyn(t))
    bks.clear_prev_front(fb, b, cx, fac)
    fb.op('JAlways', offset=u + 'new')
    fb.label(u + 'ndmg')
    # Base-damage progress check: if a proactive campaign has run >= PROACT_NODMG_T (750s) with < 5% base damage
    # (lifeRatio >= 0.95), re-score rivals and switch if another legal rival beats `ot` by >= PROACT_SWITCH_MARGIN.
    bks.plan_voluntary(fb, b, cx, fac, u + 'keep')
    fb.op('JSLt', a=age, b=b.const('f64', PROACT_NODMG_T), offset=u + 'keep')
    fb.op('Bool', dst=ndmg_chk, value=True)
    fb.op('JAlways', offset=u + 'new')
    fb.label(u + 'keep')
    _br('keep')
    fb.op('Mov', dst=dst, src=ot)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'new')
    # Switching fronts is a new commitment. Re-scoring alone never cancels a viable incumbent,
    # but a confirmed unreachable front still releases when no replacement is affordable.
    # Imminent-win guard: do not launch a fresh voluntary war when our own non-military win ETA is already short
    # (<= PROACT_WIN_ETA) and faster than every living rival (Match #51 Corrino CHOAM 39.5%, es=27d).
    fb.op('JSGt', a=own_eta, b=b.const('f64', PROACT_WIN_ETA), offset=u + 'nwok')
    fb.op('JSGte', a=own_eta, b=best_en_eta, offset=u + 'nwok')
    fb.op('JTrue', cond=ndmg_chk, offset=u + 'keep')
    fb.op('JAlways', offset=u + 'non')
    fb.label(u + 'nwok')
    fb.op('JSLt', a=cnt, b=b.const('i32', PROACTIVE_START), offset=u + 'lo2')
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResProd', fac, b.const('i32', RES_CP)),
          b=b.const('f64', PROACTIVE_MIN_CP), offset=u + 'lo2')
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset=u + 'pick')
    fb.op('JSGte', a=b.field(sts, 'length'), b=b.const('i32', PROACTIVE_MIN_STRUCTS), offset=u + 'pick')
    fb.label(u + 'lo2')
    fb.op('JTrue', cond=ndmg_chk, offset=u + 'keep')
    _br('low')
    fb.op('JAlways', offset=no)
    fb.label(u + 'pick')
    own_pw = _own_combat_pw(fb, b, cx, helpers, fac)
    fb.op('JSGte', a=own_pw, b=b.const('f64', PROACTIVE_MIN_PW), offset=u + 'opok')
    fb.op('JAlways', offset=u + 'lo2')
    fb.label(u + 'opok')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=u + 'non')
    pf_f = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=pf_f)
    pf_b = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=pf_b)
    pf_hp = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pf_hp, src=b.const('f64', 1))
    bks.valid_prev_front(fb, b, cx, st, fac, t, pf_f, pf_b, pf_hp, u + 'npf')
    fb.op('JSLt', a=pf_hp, b=_ratio(fb, b, bks.PREV_DMG_HP), offset=u + 'npf')
    bks.clear_prev_front(fb, b, cx, fac)
    fb.op('Null', dst=pf_f)
    fb.op('Null', dst=pf_b)
    fb.label(u + 'npf')
    market = b.field(st, 'choamMarket')
    heg_on, econ_on = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('And', dst=heg_on, a=routes, b=b.const('i32', 1))
    fb.op('And', dst=econ_on, a=routes, b=b.const('i32', 2))
    skm = _fac_map(fb, b, cx, bks.V_STALL_SKIP, fac)
    own_sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    rnames = _reasons(cx)
    ok_suc = b.const('i32', rnames.index('Success'))
    ok_res = b.const('i32', rnames.index('MissingResources'))
    dip = b.field(st, 'diplomacy')
    front_r = b.const('f64', FRONT_R)
    best = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=best)
    bpw, bdist, beff, badist = (fb.reg(cx.t('f64')) for _ in range(4))
    for r_ in (bpw, bdist, beff, badist):
        fb.op('Mov', dst=r_, src=b.const('f64', 0))
    bact, act_ok, cki, ot_act = (fb.reg(cx.t('i32')) for _ in range(4))
    fb.op('Mov', dst=bact, src=b.const('i32', 0))
    fb.op('Mov', dst=ot_act, src=b.const('i32', 0))
    b_pf, b_war, at_war, is_pf, ot_seen = (fb.reg(cx.t('bool')) for _ in range(5))
    fb.op('Bool', dst=b_pf, value=False)
    fb.op('Bool', dst=b_war, value=False)
    fb.op('Bool', dst=ot_seen, value=False)
    i, vi, mi = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    xf = fb.reg(cx.t('ent.Faction'))
    pw, dist, army_d, eff_d, tmp_d, xlr, skt, vd, min_dist, ot_eff, xch, xheg = (fb.reg(cx.t('f64')) for _ in range(12))
    fb.op('Mov', dst=min_dist, src=b.const('f64', 1 << 30))
    fb.op('Mov', dst=ot_eff, src=b.const('f64', 0))
    ve, me = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    nd_fid = build_nodrain_dist(cx)
    own_au = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=own_au, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    nd_d = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=nd_d, src=b.const('f64', 0))
    ts_i = fb.reg(cx.t('i32'))
    ts_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(u + 'lp')
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset=u + 'ld')
    fb.op('Mov', dst=xf, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=xf, offset=u + 'lp')
    fb.op('JEq', a=xf, b=fac, offset=u + 'lp')
    fb.op('JFalse', cond=stall, offset=u + 'not')
    fb.op('JSLte', a=alive_en, b=b.const('i32', 1), offset=u + 'not')
    fb.op('JEq', a=xf, b=ot, offset=u + 'lp')
    fb.label(u + 'not')
    # Stall-skip cooldown (`V_STALL_SKIP[fac][xf]`, PROACTIVE_STALL_T - 5 s to absorb tick jitter).
    # In a 1v1 (`alive_en <= 1`), honor the cooldown when our own non-military win is viable (`own_eta < ETA_MAX`),
    # and only bypass it when no non-military win is viable (e.g. Domination-only).
    # During `ndmg_chk`, always score incumbent `ot` fairly so its score can be compared against rivals.
    fb.op('JSGt', a=alive_en, b=b.const('i32', 1), offset=u + 'sk1')
    fb.op('JSGte', a=own_eta, b=b.const('f64', bks.ETA_MAX), offset=u + 'nsk')
    fb.label(u + 'sk1')
    fb.op('JFalse', cond=ndmg_chk, offset=u + 'skc')
    fb.op('JEq', a=xf, b=ot, offset=u + 'nsk')
    fb.label(u + 'skc')
    _age(fb, b, cx, skm, xf, t, u + 'nsk', dst=skt)
    fb.op('JSLt', a=skt, b=b.const('f64', PROACTIVE_STALL_T - 5), offset=u + 'lp')
    fb.label(u + 'nsk')
    xmb = b.call('ent.Faction.get_mainBase', xf)
    fb.op('JNull', reg=xmb, offset=u + 'lp')
    fb.op('Mov', dst=xe, src=xmb)
    fb.op('JNull', reg=pf_f, offset=u + 'xbe')
    fb.op('JNotEq', a=xf, b=pf_f, offset=u + 'xbe')
    fb.op('JNull', reg=pf_b, offset=u + 'xbe')
    fb.op('Mov', dst=xe, src=pf_b)
    fb.label(u + 'xbe')
    # Compute base distance for every living non-self enemy before legality so `min_dist` sees Peace-grace neighbors.
    fb.op('Mov', dst=dist, src=_base_dist(fb, b, xe, fac))
    fb.op('JSLt', a=dist, b=b.const('f64', 1 << 29), offset=u + 'bd')
    fb.op('Mov', dst=dist, src=b.call('ent.Entity.getDistTo', own_e, xe))
    fb.label(u + 'bd')
    fb.op('JSGte', a=dist, b=min_dist, offset=u + 'nmd')
    fb.op('Mov', dst=min_dist, src=dist)
    fb.label(u + 'nmd')
    # Legality: already at war, or checkDeclareWar in {Success, MissingResources} (null-safe when diplomacy absent).
    fb.op('Mov', dst=at_war, src=b.call('logic.state.State.areAtWar', st, fac, xf))
    fb.op('JTrue', cond=at_war, offset=u + 'leg')
    fb.op('JNull', reg=dip, offset=u + 'leg')
    ck = b.call('logic.state.DiplomacyManager.checkDeclareWar', dip, fac, xf)
    fb.op('JNull', reg=ck, offset=u + 'leg')
    fb.op('EnumIndex', dst=cki, value=ck)
    fb.op('JEq', a=cki, b=ok_suc, offset=u + 'leg')
    fb.op('JNotEq', a=cki, b=ok_res, offset=u + 'lp')
    fb.label(u + 'leg')
    if 'front_budget' in helpers:
        fb.op('JTrue', cond=at_war, offset=u + 'fcok')
        pfc = fb.reg(cx.t('i32'))
        fb.op('Call3', dst=pfc, fun=helpers['front_budget'], arg0=fac, arg1=xf, arg2=b.const('i32', 0))
        fb.op('JSLte', a=pfc, b=b.const('i32', 0), offset=u + 'lp')
        fb.label(u + 'fcok')
    fb.op('Mov', dst=xlr, src=b.call('ent.Entity.get_lifeRatio', xe))
    # Actionability (`act_ok`): 1 if base is within FRONT_R, or damaged remembered front, or village within FRONT_R.
    fb.op('Mov', dst=act_ok, src=b.const('i32', 0))
    fb.op('JSLte', a=dist, b=front_r, offset=u + 'act1')
    fb.op('JNull', reg=pf_f, offset=u + 'av')
    fb.op('JNotEq', a=xf, b=pf_f, offset=u + 'av')
    fb.op('JSLt', a=xlr, b=_ratio(fb, b, bks.PREV_DMG_HP), offset=u + 'act1')
    fb.label(u + 'av')
    xst = b.cast(fb.get(xf, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=xst, offset=u + 'actd')
    fb.op('Mov', dst=vi, src=b.const('i32', 0))
    b.loop_head(u + 'vl')
    fb.op('JSGte', a=vi, b=b.field(xst, 'length'), offset=u + 'actd')
    vs = b.cast(b.call('hl.types.ArrayObj.getDyn', xst, vi), 'ent.Structure')
    fb.op('Incr', dst=vi)
    fb.op('JNull', reg=vs, offset=u + 'vl')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', vs), offset=u + 'vl')
    fb.op('Mov', dst=ve, src=vs)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ve), offset=u + 'vl')
    vz = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=vz, offset=u + 'vzo')
    fb.op('JNotEq', a=b.field(vz, 'owner'), b=xf, offset=u + 'vl')
    fb.label(u + 'vzo')
    fb.op('Mov', dst=vd, src=_base_dist(fb, b, vs, fac))
    fb.op('JSLt', a=vd, b=b.const('f64', 1 << 29), offset=u + 'vbd')
    fb.op('Mov', dst=vd, src=b.call('ent.Entity.getDistTo', own_e, ve))
    fb.label(u + 'vbd')
    fb.op('JSLte', a=vd, b=front_r, offset=u + 'act1')
    fb.op('JNull', reg=own_sts, offset=u + 'vl')
    fb.op('Mov', dst=mi, src=b.const('i32', 0))
    b.loop_head(u + 'ml')
    fb.op('JSGte', a=mi, b=b.field(own_sts, 'length'), offset=u + 'vl')
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', own_sts, mi), 'ent.Structure')
    fb.op('Incr', dst=mi)
    fb.op('JNull', reg=ms, offset=u + 'ml')
    fb.op('Mov', dst=me, src=ms)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', me), offset=u + 'ml')
    mz = b.call('ent.Entity.get_zone', me)
    fb.op('JNull', reg=mz, offset=u + 'ml')
    fb.op('JNotEq', a=b.field(mz, 'owner'), b=fac, offset=u + 'ml')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ve, me), b=front_r, offset=u + 'act1')
    fb.op('JAlways', offset=u + 'ml')
    fb.label(u + 'act1')
    fb.op('Mov', dst=act_ok, src=b.const('i32', 1))
    fb.label(u + 'actd')
    # Real combat army proximity blended with nearest active base distance, plus war/peace, damage, and remembered front.
    _army_mean_dist(fb, b, cx, fac, xe, dist, army_d)
    fb.op('Mul', dst=eff_d, a=army_d, b=_ratio(fb, b, PROACT_ARMY_W))
    fb.op('Mul', dst=tmp_d, a=dist, b=_ratio(fb, b, 1.0 - PROACT_ARMY_W))
    fb.op('Add', dst=eff_d, a=eff_d, b=tmp_d)
    fb.op('JFalse', cond=at_war, offset=u + 'nwr')
    fb.op('Sub', dst=eff_d, a=eff_d, b=b.const('f64', PROACT_WAR_BONUS))
    fb.op('JAlways', offset=u + 'dpd')
    fb.label(u + 'nwr')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtPeace', st, fac, xf), offset=u + 'dpd')
    # Gate voluntary Peace/Truce-break on reach or immediate foothold affordability: skip deep-desert unreachable
    # targets (`nodrain_dist > PROACT_TRUCE_REACH_D`) when `au < PROACT_TRUCE_AU`.
    fb.op('JSGte', a=own_au, b=b.const('f64', PROACT_TRUCE_AU), offset=u + 'trp')
    fb.op('Call2', dst=nd_d, fun=nd_fid, arg0=fac, arg1=xe)
    fb.op('JSGt', a=nd_d, b=b.const('f64', 0), offset=u + 'trd')
    # Under Corrino `ATB_TRUCE_NODRAIN` (456), `aimod_nodrain_dist` returns 0.0 on a Peace partner's own zone,
    # which vanishes the instant we break the truce; fall back to distance from our own living structures.
    fb.op('Mov', dst=nd_d, src=dist)
    fb.op('JNull', reg=own_sts, offset=u + 'trd')
    fb.op('Mov', dst=ts_i, src=b.const('i32', 0))
    b.loop_head(u + 'tsl')
    fb.op('JSGte', a=ts_i, b=b.field(own_sts, 'length'), offset=u + 'trd')
    ts_s = b.cast(b.call('hl.types.ArrayObj.getDyn', own_sts, ts_i), 'ent.Structure')
    fb.op('Incr', dst=ts_i)
    fb.op('JNull', reg=ts_s, offset=u + 'tsl')
    fb.op('Mov', dst=ts_e, src=ts_s)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ts_e), offset=u + 'tsl')
    ts_z = b.call('ent.Entity.get_zone', ts_e)
    fb.op('JNull', reg=ts_z, offset=u + 'tsl')
    fb.op('JNotEq', a=b.field(ts_z, 'owner'), b=fac, offset=u + 'tsl')
    fb.op('Mov', dst=tmp_d, src=b.call('ent.Entity.getDistTo', xe, ts_e))
    fb.op('JSGte', a=tmp_d, b=nd_d, offset=u + 'tsl')
    fb.op('Mov', dst=nd_d, src=tmp_d)
    fb.op('JAlways', offset=u + 'tsl')
    fb.label(u + 'trd')
    fb.op('JSGt', a=nd_d, b=b.const('f64', PROACT_TRUCE_REACH_D), offset=u + 'lp')
    fb.label(u + 'trp')
    fb.op('Add', dst=eff_d, a=eff_d, b=b.const('f64', PROACT_PEACE_PEN))
    fb.label(u + 'dpd')
    fb.op('JSGte', a=xlr, b=_ratio(fb, b, bks.PREV_DMG_HP), offset=u + 'ndg')
    fb.op('Sub', dst=tmp_d, a=_ratio(fb, b, 1.0), b=xlr)
    fb.op('JSLte', a=tmp_d, b=b.const('f64', 0), offset=u + 'ndg')
    fb.op('Mul', dst=tmp_d, a=tmp_d, b=b.const('f64', PROACT_DMG_BONUS))
    fb.op('Sub', dst=eff_d, a=eff_d, b=tmp_d)
    fb.label(u + 'ndg')
    fb.op('Bool', dst=is_pf, value=False)
    fb.op('JNull', reg=pf_f, offset=u + 'npb')
    fb.op('JNotEq', a=xf, b=pf_f, offset=u + 'npb')
    fb.op('JSGte', a=xlr, b=_ratio(fb, b, bks.PREV_DMG_HP), offset=u + 'npb')
    fb.op('Bool', dst=is_pf, value=True)
    fb.op('Sub', dst=eff_d, a=eff_d, b=b.const('f64', PROACT_PREV_BONUS))
    fb.label(u + 'npb')
    # Threat-adjusted priority (public CHOAM share ratio + public Hegemony) so booming rivals outrank idle neighbors.
    fb.op('JEq', a=econ_on, b=b.const('i32', 0), offset=u + 'nch')
    fb.op('JNull', reg=market, offset=u + 'nch')
    fb.op('Mov', dst=xch, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', market, xf))
    fb.op('JSLt', a=xch, b=_ratio(fb, b, PROACT_CHOAM_MIN), offset=u + 'nch')
    fb.op('Sub', dst=tmp_d, a=xch, b=_ratio(fb, b, PROACT_CHOAM_BASE))
    fb.op('Mul', dst=tmp_d, a=tmp_d, b=b.const('f64', PROACT_CHOAM_K))
    fb.op('Sub', dst=eff_d, a=eff_d, b=tmp_d)
    fb.label(u + 'nch')
    fb.op('JEq', a=heg_on, b=b.const('i32', 0), offset=u + 'nhg')
    fb.op('Mov', dst=xheg, src=b.call('ent.Faction.getResource', xf, b.const('i32', 7)))
    fb.op('JSLt', a=xheg, b=b.const('f64', PROACT_HEG_MIN), offset=u + 'nhg')
    fb.op('Sub', dst=tmp_d, a=xheg, b=b.const('f64', PROACT_HEG_BASE))
    fb.op('Mul', dst=tmp_d, a=tmp_d, b=_ratio(fb, b, PROACT_HEG_K))
    fb.op('Sub', dst=eff_d, a=eff_d, b=tmp_d)
    fb.label(u + 'nhg')
    # During `ndmg_chk`, record incumbent `ot`'s score separately and let only other rivals compete for `best`.
    fb.op('JFalse', cond=ndmg_chk, offset=u + 'notc')
    fb.op('JNotEq', a=xf, b=ot, offset=u + 'notc')
    fb.op('Bool', dst=ot_seen, value=True)
    fb.op('Mov', dst=ot_act, src=act_ok)
    fb.op('Mov', dst=ot_eff, src=eff_d)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'notc')
    fb.op('Call2', dst=pw, fun=helpers['fpow'], arg0=xf, arg1=fac)
    # Enemy-army comprehension: skip an undamaged candidate whose fog-visible field army alone exceeds
    # PROACTIVE_MAX_ENEMY_K * own_pw (we still face a 600k Main Base gun on top of their field army).
    fb.op('JSLte', a=xlr, b=_ratio(fb, b, PROACTIVE_DMG_HOLD_HP), offset=u + 'epok')
    fb.op('JSLte', a=own_pw, b=b.const('f64', 0), offset=u + 'epok')
    fb.op('Mul', dst=tmp_d, a=own_pw, b=_ratio(fb, b, PROACTIVE_MAX_ENEMY_K))
    fb.op('JSGt', a=pw, b=tmp_d, offset=u + 'lp')
    fb.label(u + 'epok')
    fb.op('JNull', reg=best, offset=u + 'take')
    fb.op('JSLt', a=act_ok, b=bact, offset=u + 'lp')
    fb.op('JSGt', a=act_ok, b=bact, offset=u + 'take')
    fb.op('JSGt', a=eff_d, b=beff, offset=u + 'lp')
    fb.op('JSLt', a=eff_d, b=beff, offset=u + 'take')
    fb.op('JSGte', a=pw, b=bpw, offset=u + 'lp')
    fb.label(u + 'take')
    fb.op('Mov', dst=best, src=xf)
    fb.op('Mov', dst=bact, src=act_ok)
    fb.op('Mov', dst=bpw, src=pw)
    fb.op('Mov', dst=bdist, src=dist)
    fb.op('Mov', dst=beff, src=eff_d)
    fb.op('Mov', dst=badist, src=army_d)
    fb.op('Mov', dst=b_pf, src=is_pf)
    fb.op('Mov', dst=b_war, src=at_war)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'ld')
    fb.op('JFalse', cond=ndmg_chk, offset=u + 'ndd')
    fb.op('JNull', reg=best, offset=u + 'keep')
    fb.op('JFalse', cond=ot_seen, offset=u + 'use')
    fb.op('JSLt', a=bact, b=ot_act, offset=u + 'keep')
    fb.op('JSGt', a=bact, b=ot_act, offset=u + 'use')
    fb.op('Sub', dst=tmp_d, a=ot_eff, b=beff)
    fb.op('JSLt', a=tmp_d, b=b.const('f64', PROACT_SWITCH_MARGIN), offset=u + 'keep')
    fb.op('JAlways', offset=u + 'use')
    fb.label(u + 'ndd')
    fb.op('JNull', reg=best, offset=u + 'non')
    # Fresh pick: don't lock onto a guaranteed-gfar far target (`bact == 0`, `bdist > FRONT_R`) when a closer living
    # enemy exists (e.g. on a short Peace grace period), OR when our armies are > PROACT_GFAR_D away with no reachable
    # assault path while our own non-military win is close (<= PROACT_WIN_FAR_ETA and fastest).
    fb.op('JTrue', cond=stall, offset=u + 'use')
    fb.op('JNotEq', a=bact, b=b.const('i32', 0), offset=u + 'use')
    fb.op('JSLte', a=bdist, b=front_r, offset=u + 'use')
    fb.op('JSLt', a=min_dist, b=bdist, offset=u + 'non')
    fb.op('JSLte', a=badist, b=b.const('f64', PROACT_GFAR_D), offset=u + 'use')
    fb.op('JSGt', a=own_eta, b=b.const('f64', PROACT_WIN_FAR_ETA), offset=u + 'use')
    fb.op('JSLt', a=own_eta, b=best_en_eta, offset=u + 'non')
    fb.label(u + 'use')
    bks.clear_prev_front(fb, b, cx, fac)
    if out_ad is not None:
        fb.op('Mov', dst=out_ad, src=badist)
    if out_bd is not None:
        fb.op('Mov', dst=out_bd, src=bdist)
    if out_br is not None:
        fb.op('Mov', dst=out_br, src=fb.string('army'))
        fb.op('JFalse', cond=b_war, offset=u + 'br1')
        fb.op('Mov', dst=out_br, src=fb.string('war'))
        fb.label(u + 'br1')
        fb.op('JFalse', cond=b_pf, offset=u + 'br2')
        fb.op('Mov', dst=out_br, src=fb.string('prev'))
        fb.label(u + 'br2')
        fb.op('JFalse', cond=stall, offset=u + 'br3')
        fb.op('Mov', dst=out_br, src=fb.string('stall'))
        fb.label(u + 'br3')
        fb.op('JFalse', cond=ndmg_chk, offset=u + 'br4')
        fb.op('Mov', dst=out_br, src=fb.string('nodmg'))
        fb.label(u + 'br4')
    fb.op('Mov', dst=dst, src=best)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'non')
    _br('none')
    fb.op('JAlways', offset=no)
    fb.label(u + 'ok')
