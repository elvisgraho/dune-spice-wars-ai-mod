"""Corrino 2nd/3rd Main Base (`DeployMainBase`) starvation fix and Dual-Mode Imperial Base Drop.

Two engine bugs kept Corrino at 1 ImpBase while starving gear & elite/drone recruitment:
1. `ResourceManager.dailyUpdate` reserves `3000 Solari + 100 Authority` at `aiPrio = 3` from day 50 on.
   Fix (`build_deploybase_res`): wrap `AIController.reserveResources` call sites inside `ResourceManager.dailyUpdate`;
   align mode thresholds via `_pick_deploy_mode` (`rules/deploybase_mode.py`), start reserving once
   `sol >= DEPLOY_RES_SOL (1200)`, living combat armies `>= DEPLOY_RES_MIN_ARMIES (6)`, and `sol_net` meets the
   mode's floor (`40` Mode A / `25` Mode B), with hysteresis drop floors (`600` Sol, `4` armies, `own_base_siege`, or
   collapsed `sol_net`). Lock `DEPLOY_AU_FOLLOW` (230 Au at prio 4) only once ready.
2. `AIController.checkMainBaseDeployment` refuses to deploy unless `compareGoals("Solari", ..., -3000) >= 0` and
   vanilla scoring ignores strategic mode, double-base ring overlap, and forward siege geometry.
   Fix (`build_deploybase_exec`): wrap `AIController.checkMainBaseDeployment` (called from `regularUpdate`) using
   `_pick_deploy_mode` for aligned Dual-Mode + Adaptive Base #3 + 60s Post-Elimination Hold:
   - **Mode A — Defensive Double-Base (`mode == 0`):** `own_d` in `[40, 600]`, `ed >= 300` from every enemy active
     Main Base, never razing developed own home-ring villages (`own == fac && cand_h == 1` requires `0` buildings/
     upgrades), topology bonus (`cand_h == 2`: `+500` diamond, `cand_h == 1`: `+400` triangle, `>= 3`:
     `max(0, 250 - 0.8 * own_d)`), `-0.5 * own_d`, rich 1-hop overlap (`nb_h == 1`) vs fresh (`nb_h > 1`) neighbor
     scoring (Spice, Special, windForce, PreciousMetals & `DEF_QUIRK_IDS`), overlap pair bonus (`dbl_cnt >= 2`:
     `+350`, `dbl_cnt == 0`: `-450`), and safe-flank bias `+0.15 * min(closest_en_d, 800)`.
   - **Mode B — Aggressive Forward Siege (`mode == 1`):** anti-suicide guard (`< 6` combat armies -> defer; `_reject_hot_tile`
     120u `>= 2` and 200u `>= 3` hard-skip / `== 2` `-1500`), `own_d >= 180`, preferred pass `fwd == 1` (`dd <= 480`
     from `tgt_mb`, proximity `10000 - 10 * dd` or `1000 - 10 * (140 - dd)` under `140`, `en_h == 1` `+1200` /
     `en_h == 2` `+400`, `dd <= 350` `+300`), directional fallback `fwd == 2` (`5000 - 3.0 * dd` within `own_d <= 900`),
     plus neighbor ring (`+80` neutral/own, `+120` Spice, `+80` Special, `+100` `tgt_fac`-owned) and near-side bias
     `-0.15 * max(0, own_d - 220)`.

Both wrappers are gated with `gate_site` + `vanilla_gate` so `VANILLA_FACTIONS` stay pure vanilla."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.deploybase_mode import (
    DEF_QUIRK_IDS, DEPLOY_WIDE_PEN, DEPLOY_WIDE_PEN_N,
    _emit_choam_accel_b3_skip, _min_mb_dist, _pick_deploy_mode, _refresh_alive_elim,
    _reject_dev_own, _reject_hot_tile,
)
from rules.solcarry import KIT_SOL_PAD, emit_kit_reserve
from rules.vgate import gate_site, vanilla_gate

DEPLOY_ABILITY = 'DeployMainBase'
DEPLOY_RES_MAP = 'dbres'        # global ObjectMap: faction -> 1.0 while DeployMainBase reserve hysteresis is active
DEPLOY_RES_SOL = 1200.0         # Base #3+: start reserving DeployMainBase once Solari >= 1200, armies >= 6, and net Solari is positive
DEPLOY_RES_SOL_B2 = 700.0       # Base #2 (nb == 1): lower Solari threshold to start reserving the mid-game power spike
DEPLOY_RES_MIN_ARMIES = 6       # ... minimum living combat armies to start reserving (also Mode B anti-suicide floor)
DEPLOY_RES_DROP_SOL = 600.0     # Base #3+ hysteresis drop floor: once active, only cancel below 600 Solari ...
DEPLOY_RES_DROP_SOL_B2 = 400.0  # Base #2 hysteresis drop floor on Solari
DEPLOY_RES_DROP_ARMIES = 4      # ... or below 4 living combat armies (or own_base_siege / collapsed sol_net)
DEPLOY_RES_PEACE_NET = 40.0     # Base #3+ Mode A minimum net Solari/day to activate DeployMainBase reservation
DEPLOY_RES_PEACE_NET_B2 = 15.0  # Base #2 Mode A minimum net Solari/day to activate DeployMainBase reservation
DEPLOY_RES_FWD_NET = 25.0       # Base #3+ Mode B minimum net Solari/day to activate DeployMainBase reservation
DEPLOY_RES_FWD_NET_B2 = 5.0     # Base #2 Mode B minimum net Solari/day to activate DeployMainBase reservation
DEPLOY_RES_DROP_PEACE_NET = 15.0    # Base #3+ Mode A hysteresis drop floor on net Solari/day while still saving (< 3000 Sol)
DEPLOY_RES_DROP_PEACE_NET_B2 = 0.0  # Base #2 Mode A hysteresis drop floor on net Solari/day (still yields if negative)
DEPLOY_RES_DROP_FWD_NET = 0.0   # Mode B hysteresis drop floor on net Solari/day while still saving (< 3000 Sol)
DEPLOY_BASE_COST = 3000.0       # fallback Solari cost of DeployMainBase if AbilityManager.getCost is unavailable
DEPLOY_SOL = 3100               # legacy baseline (3000 + 100); live exec uses live cost + solvency cushions below
DEPLOY_AU = 100                 # deploy once Authority >= 100
DEPLOY_AU_FOLLOW = 230          # Base #2 drop (100) + immediate 1-hop neighbor annexation cushion (130)
DEPLOY_AU_FOLLOW_PRIO = 4       # > Annex aiPrio (3) so Annex preserves Base #2 + 1-hop Authority while dbres is active
DEPLOY_AU_FOLLOW_ID = 94202     # unique ERRManual key for the Base #2 follow-up Authority reserve
DEPLOY_AU_FOLLOW_MIN_SPICE = 2  # non-SPICE_ANY factions must own >= 2 Spice villages before locking DEPLOY_AU_FOLLOW
DEPLOY_AU_FOLLOW_SOL_LEAD = 600.0  # only lock DEPLOY_AU_FOLLOW once Solari >= deploy_sol_cost - 600 (~100-200s away)
DEPLOY_PEACE_MIN_NET = 25.0     # Base #3+ Mode A minimum net Solari/day to avoid post-deploy bankruptcy
DEPLOY_PEACE_MIN_NET_B2 = 10.0  # Base #2 Mode A minimum net Solari/day at deploy execution
DEPLOY_PEACE_STRONG_NET = 55.0  # Mode A net Solari/day qualifying for the lighter post-deploy Solari cushion
DEPLOY_PEACE_BUF_HI = 400.0     # Mode A post-deploy Solari cushion when sol_net is in [25, 55)
DEPLOY_PEACE_BUF_LO = 250.0     # Mode A post-deploy Solari cushion when sol_net >= 55 (clears sres=3000 cleanly)
DEPLOY_FWD_BUF = 250.0          # Mode B post-deploy Solari cushion (shuttles & immediate upkeep)
DEPLOY_OWN_PEN = 2500.0         # score penalty in BOTH modes for razing an own village
DEPLOY_TRIES = 8                # max candidate villages tried per tick if placement returns null
DEPLOY_SITE_RETRY = 30.0        # give lower-ranked sites a turn after placement or site-specific ability failures

# Mode A — Defensive Double-Base scoring constants
MODEA_MIN_D = 40.0              # sanity min distance from own Main Base (no 180u home-ring floor)
MODEA_MAX_D = 600.0             # max distance from nearest own Main Base
MODEA_ENEMY_MIN = 300.0         # hard min distance from every enemy active Main Base
MODEA_TOPO_H2 = 500.0           # diamond (cand_h == 2): preserves all Base #1 1-hop slots
MODEA_TOPO_H1 = 400.0           # triangle (cand_h == 1)
MODEA_TOPO_H3_BASE = 250.0      # cand_h >= 3 base before -0.8 * own_d decay (clamped >= 0)
MODEA_TOPO_H3_DECAY = 0.8       # per-unit decay on cand_h >= 3 topology bonus
MODEA_DIST_PEN = 0.5            # -0.5 * own_d distance penalty
MODEA_OV_BASE = 380.0           # shared 1-hop overlap (nb_h == 1) base value
MODEA_OV_OWN = 220.0            # shared overlap bonus when neighbor is already owned
MODEA_OV_NEU = 120.0            # shared overlap bonus when neighbor is neutral
MODEA_OV_SPICE = 270.0          # shared overlap Spice bonus
MODEA_OV_SPEC = 210.0           # shared overlap Special Region bonus
MODEA_OV_WIND = 35.0            # shared overlap windForce multiplier
MODEA_OV_QUIRK = 180.0          # shared overlap PreciousMetals / DEF_QUIRK_IDS bonus
MODEA_FR_BASE = 120.0           # fresh non-overlap (nb_h > 1) base value
MODEA_FR_OWN = 100.0            # fresh non-overlap owned bonus
MODEA_FR_NEU = 80.0             # fresh non-overlap neutral bonus
MODEA_FR_SPICE = 180.0          # fresh non-overlap Spice bonus
MODEA_FR_SPEC = 140.0           # fresh non-overlap Special Region bonus
MODEA_FR_WIND = 20.0            # fresh non-overlap windForce multiplier
MODEA_FR_QUIRK = 100.0          # fresh non-overlap PreciousMetals / DEF_QUIRK_IDS bonus
MODEA_DBL_PAIR = 350.0          # overlap pair bonus when dbl_cnt >= 2
MODEA_DBL_ZERO_PEN = 450.0      # penalty when dbl_cnt == 0
MODEA_FLANK_W = 0.15            # safe-flank bias weight: +0.15 * min(closest_en_d, 800)
MODEA_FLANK_CAP = 800.0         # cap on closest_en_d for safe-flank bias

# Mode B — Aggressive Forward Siege scoring constants
MODEB_OWN_MIN = 180.0           # hard min distance from existing own Main Bases in Mode B
MODEB_FWD_MAX = 480.0           # preferred pass (fwd == 1) max distance from tgt_mb
MODEB_FB_OWN_MAX = 900.0        # fallback directional pass (fwd == 2) max distance from own Main Base
MODEB_FB_BASE = 5000.0          # fallback directional base score before -3.0 * dd
MODEB_FB_SLOPE = 3.0            # fallback directional distance slope
MODEB_NEAR_FLOOR = 140.0        # below 140u from tgt_mb: 1000 - 10 * (140 - dd) (avoid base gun overlap)
MODEB_NEAR_BASE = 1000.0        # base score when dd < 140u
MODEB_PROX_BASE = 10000.0       # dominant proximity base score when dd >= 140u: 10000 - 10 * dd
MODEB_PROX_SLOPE = 10.0         # dominant proximity distance slope
MODEB_ENH1_BONUS = 1200.0       # en_h == 1 (adjacent zone to tgt_fac Main Base)
MODEB_ENH2_BONUS = 400.0        # en_h == 2 (2-hop staging to tgt_fac Main Base)
MODEB_IDEAL_D = 350.0           # staging range bonus cutoff (dd <= 350 -> +300)
MODEB_IDEAL_BONUS = 300.0       # staging range bonus
MODEB_NB_NO = 80.0              # Mode B 1-hop neighbor bonus for neutral or own village
MODEB_NB_TGT = 100.0            # Mode B 1-hop neighbor bonus for tgt_fac-owned village
MODEB_NB_SPICE = 120.0          # Mode B 1-hop neighbor Spice bonus
MODEB_NB_SPEC = 80.0            # Mode B 1-hop neighbor Special Region bonus
MODEB_OWN_CLAMP = 220.0         # own_d floor below which Mode B near-side penalty is 0
MODEB_OWN_BIAS = 0.15           # -0.15 * max(0, own_d - 220)


def _has_fac_trait(fb, b, cx, obj, fac, tid, yes):
    """Jump to `yes` when `obj` has trait `tid` for `fac` (TraitsManager.has arg4=forFaction, FoW-safe)."""
    tm = b.call('ent.Object.get_traits', obj)
    no = _uid('db_hfn')
    fb.op('JNull', reg=tm, offset=no)
    hf = cx.fn('logic.TraitsManager.has')
    ha = [a.value for a in cx.code.types[hf.type.value].definition.args]
    assert ha[4] == cx.t('ent.Faction'), f'TraitsManager.has arg4 mismatch: {ha[4]}'
    regs = [tm, fb.string(tid)] + [fac if k == 4 else fb.reg(ha[k]) for k in range(2, len(ha))]
    for k in range(2, len(ha)):
        if k != 4:
            fb.op('Null', dst=regs[k])
    hr = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=hr, fun=hf.findex.value, args=regs)
    fb.op('JTrue', cond=hr, offset=yes)
    fb.label(no)


def _new_quirk_map(fb, b, cx, one_f, ids=DEF_QUIRK_IDS):
    """Build a StringMap containing `ids` -> 1.0 for O(1) villageTraits lookup."""
    qm, qv = fb.reg(cx.t('haxe.ds.StringMap')), fb.reg(cx.t('void'))
    fb.op('New', dst=qm)
    fb.op('Call1', dst=qv, fun=cx.fn('haxe.ds.$StringMap.__constructor__').findex.value, arg0=qm)
    qset, qone = cx.fn('haxe.ds.StringMap.set').findex.value, fb.dyn(one_f)
    for qid in ids:
        fb.op('Call3', dst=qv, fun=qset, arg0=qm, arg1=fb.string(qid), arg2=qone)
    return qm


def _deploy_sol_cost(fb, b, cx, fac, dt_t, dt_struct_idx):
    """f64 register = live Solari cost of `DeployMainBase` via `AbilityManager.getCost`, falling back to
    `DEPLOY_BASE_COST` (3000.0) when unavailable or non-positive (null-safe for minimal fixtures)."""
    fn = cx.fn('logic.faction.AbilityManager.getCost')
    ft = cx.code.types[fn.type.value].definition
    f64 = cx.t('f64')
    out, q = fb.reg(f64), fb.reg(f64)
    zero = b.const('f64', 0)
    fb.op('Mov', dst=out, src=zero)
    fb.op('Mov', dst=q, src=zero)
    fb_lbl, done, head = _uid('dc_fb'), _uid('dc_dn'), _uid('dc_lp')
    abm = b.call('ent.Faction.get_abilities', fac)
    fb.op('JNull', reg=abm, offset=fb_lbl)
    mb0 = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb0, offset=fb_lbl)
    data = fb.reg(cx.t('$Data'))
    fb.op('GetGlobal', dst=data, **{'global': cx.global_of('$Data')})
    fb.op('JNull', reg=data, offset=fb_lbl)
    ab_tab = b.field(data, 'ability')
    fb.op('JNull', reg=ab_tab, offset=fb_lbl)
    ab_by = b.field(ab_tab, 'byId')
    fb.op('JNull', reg=ab_by, offset=fb_lbl)
    inf = b.call('haxe.ds.StringMap.get', ab_by, fb.string(DEPLOY_ABILITY))
    fb.op('JNull', reg=inf, offset=fb_lbl)
    vinf = fb.reg(ft.args[1].value)
    fb.op('ToVirtual', dst=vinf, src=inf)
    pdt = fb.reg(dt_t)
    fb.op('MakeEnum', dst=pdt, construct=dt_struct_idx, args=[mb0])
    nref = fb.reg(ft.args[3].value)
    fb.op('Null', dst=nref)
    arr = fb.reg(ft.ret.value)
    fb.op('CallN', dst=arr, fun=fn.findex.value, args=[abm, vinf, pdt, nref])
    fb.op('JNull', reg=arr, offset=fb_lbl)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=fb_lbl)
    e = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=e, offset=head)
    rs = b.cast(fb.get(e, 'res'), 'String')
    fb.op('JNull', reg=rs, offset=head)
    fb.op('JNotEq', a=b.call('String.__compare', rs, fb.dyn(fb.string('Solari'))), b=b.const('i32', 0), offset=head)
    qd = fb.get(e, 'qty')
    fb.op('JNull', reg=qd, offset=head)
    fb.op('SafeCast', dst=q, src=qd)
    fb.op('Add', dst=out, a=out, b=q)
    fb.op('JAlways', offset=head)
    fb.label(fb_lbl)
    fb.op('JSGt', a=out, b=zero, offset=done)
    fb.op('Mov', dst=out, src=b.const('f64', DEPLOY_BASE_COST))
    fb.label(done)
    return out


def _clear_au_follow(fb, b, cx, ctrl, err_t, err_man_idx, removed=None):
    """Remove our `ERRManual(DEPLOY_AU_FOLLOW_ID)` Base #2 follow-up Authority reserve from `ctrl.resourceManager`."""
    u = _uid('caf')
    rm = b.field(ctrl, 'resourceManager')
    fb.op('JNull', reg=rm, offset=u)
    ms = fb.reg(err_t)
    fb.op('MakeEnum', dst=ms, construct=err_man_idx, args=[b.const('i32', DEPLOY_AU_FOLLOW_ID)])
    found = b.call('logic.ai.ResourceManager.removeReservedResources', rm, ms)
    if removed is not None:
        fb.op('Mov', dst=removed, src=found)
    fb.label(u)


def _reserve_au_follow(fb, b, cx, ctrl, err_man_idx):
    """Install the same non-stacking hold on daily refresh and after a refused deployment."""
    rr = cx.fn('logic.ai.AIController.reserveResources')
    ft = cx.code.types[rr.type.value].definition
    args = [a.value for a in ft.args]
    guard = fb.try_()
    src = fb.reg(args[1])
    fb.op('MakeEnum', dst=src, construct=err_man_idx, args=[b.const('i32', DEPLOY_AU_FOLLOW_ID)])
    qty, prio, timer, stack, conds = (fb.reg(t) for t in args[3:])
    fb.op('ToDyn', dst=qty, src=b.const('f64', DEPLOY_AU_FOLLOW))
    fb.op('ToDyn', dst=prio, src=b.const('i32', DEPLOY_AU_FOLLOW_PRIO))
    fb.op('Null', dst=timer)
    allow = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=allow, value=False)
    fb.op('ToDyn', dst=stack, src=allow)
    fb.op('Null', dst=conds)
    fb.op('CallN', dst=fb.reg(ft.ret.value), fun=rr.findex.value,
          args=[ctrl, src, fb.string('Authority'), qty, prio, timer, stack, conds])
    fb.end_try(guard)


def _can_lock_au_follow(fb, b, cx, fac, sol, dt_t, dt_struct_idx, no_lbl):
    """Jump to `no_lbl` unless `fac` may lock `DEPLOY_AU_FOLLOW` (230 Au at prio 4):
    1. Non-`SPICE_ANY` factions must already own `>= DEPLOY_AU_FOLLOW_MIN_SPICE` (2) Spice villages.
    2. `sol >= deploy_sol_cost - DEPLOY_AU_FOLLOW_SOL_LEAD` (~100-200s away)."""
    u = _uid('claf')
    i32 = cx.t('i32')
    fkd = b.field(fac, 'kind')
    fb.op('JNull', reg=fkd, offset=u + 'sp_cnt')
    for sp_nm in SPICE_ANY:
        fb.op('JEq', a=b.call('String.__compare', fkd, fb.dyn(fb.string(sp_nm))), b=b.const('i32', 0), offset=u + 'sp_ok')
    fb.label(u + 'sp_cnt')
    mine = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=mine, offset=no_lbl)
    sp_cnt, si = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=sp_cnt, src=b.const('i32', 0))
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=se)
    b.loop_head(u + 'sl')
    fb.op('JSGte', a=si, b=b.field(mine, 'length'), offset=u + 'sd')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', mine, si), 'ent.Structure')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=st, offset=u + 'sl')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', st), offset=u + 'sl')
    fb.op('Mov', dst=se, src=st)
    sz = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=sz, offset=u + 'sl')
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', sz), offset=u + 'sl')
    fb.op('Incr', dst=sp_cnt)
    fb.op('JAlways', offset=u + 'sl')
    fb.label(u + 'sd')
    fb.op('JSLt', a=sp_cnt, b=b.const('i32', DEPLOY_AU_FOLLOW_MIN_SPICE), offset=no_lbl)
    fb.label(u + 'sp_ok')
    cost = _deploy_sol_cost(fb, b, cx, fac, dt_t, dt_struct_idx)
    gate = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=gate, a=cost, b=b.const('f64', DEPLOY_AU_FOLLOW_SOL_LEAD))
    fb.op('JSLt', a=sol, b=gate, offset=no_lbl)


def _pending_annex_au(fb, b, cx, ctrl, fac):
    """f64 register: total unpaid Authority cost of `fac`'s live pre-Retreat `MILITARY` `Annex` orders."""
    u = _uid('pau')
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi = b.const('i32', 0)
    pend_au = fb.reg(f64)
    fb.op('Mov', dst=pend_au, src=b.const('f64', 0))
    fb.op('JNull', reg=ctrl, offset=u + 'dn')
    ao = b.field(ctrl, 'aiOrders')
    fb.op('JNull', reg=ao, offset=u + 'dn')
    ords = b.field(ao, 'orders')
    fb.op('JNull', reg=ords, offset=u + 'dn')
    oi, oix = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=oi, src=zi)
    b.loop_head(u + 'lp')
    fb.op('JSGte', a=oi, b=b.field(ords, 'length'), offset=u + 'dn')
    ao_o = b.cast(b.call('hl.types.ArrayObj.getDyn', ords, oi), 'logic.ai.AIOrder')
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=ao_o, offset=u + 'lp')
    fb.op('JSGt', a=b.field(ao_o, 'phase'), b=b.const('i32', ACTION), offset=u + 'lp')
    fb.op('EnumIndex', dst=oix, value=b.field(ao_o, 'type'))
    fb.op('JNotEq', a=oix, b=b.const('i32', MILITARY), offset=u + 'lp')
    ao_sa = b.cast(fb.get(ao_o, 'siegeAction'), 'String')
    fb.op('JNull', reg=ao_sa, offset=u + 'lp')
    fb.op('JNotEq', a=b.call('String.__compare', ao_sa, fb.dyn(fb.string('Annex'))), b=zi, offset=u + 'lp')
    ao_t = b.call('logic.ai.AIOrder.getTarget', ao_o)
    fb.op('JNull', reg=ao_t, offset=u + 'lp')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', ao_t), b=fac, offset=u + 'lp')
    ao_s = b.as_a(ao_t, 'ent.Structure', u + 'lp')
    ao_sg = b.field(ao_s, 'siege')
    fb.op('JNull', reg=ao_sg, offset=u + 'lp')
    _occupation_matches(fb, b, fac, ao_sg, ao_sa, u + 'owe')
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'owe')
    fb.op('Add', dst=pend_au, a=pend_au, b=_annex_cost(fb, b, cx, ao_s, fac))
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'dn')
    return pend_au


def _count_combat_armies(fb, b, cx, fac):
    """i32 register: count of `fac`'s living non-militia, non-harvester combat armies (transported included)."""
    u = _uid('cca')
    cnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    arr, alen = _my_armies(fb, b, fac, u + 'dn')
    i = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, arr, alen, i, u + 'lp', u + 'dn', transported=True)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u + 'lp')
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'dn')
    return cnt


def _safe_state(fb, b, cx):
    """Return null-safe `logic.state.State` register from `$Game.inst.state`."""
    u = _uid('sst')
    st_g = fb.reg(cx.t('logic.state.State'))
    fb.op('Null', dst=st_g)
    gs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    fb.op('JNull', reg=gs, offset=u)
    gi = b.field(gs, 'inst')
    fb.op('JNull', reg=gi, offset=u)
    fb.op('Mov', dst=st_g, src=b.field(gi, 'state'))
    fb.label(u)
    return st_g


def build_deploybase_res(cx, helpers, new_ids):
    """Wrap `AIController.reserveResources` calls inside `ResourceManager.dailyUpdate` with hysteresis (`dbres`):
    align mode thresholds via `_pick_deploy_mode` (`40` Mode A / `25` Mode B activate; `15` / `0` drop while saving),
    requiring `sol >= 1200` and combat armies `>= 6` to start (dropping below `600` Sol, `4` armies, `own_base_siege`,
    or collapsed `sol_net`). Passes `Null` for `arg5` (timer) while active so `3000` Solari reserves immediately."""
    du = cx.fn('logic.ai.ResourceManager.dailyUpdate')
    rr = cx.fn('logic.ai.AIController.reserveResources')
    sites = [op for op in du.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == rr.findex.value]
    if len(sites) != 2:
        raise ValueError(f'deploybase-res: expected 2 reserveResources calls in dailyUpdate, found {len(sites)}')
    ft = cx.code.types[rr.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 8 or cx.code.types[args[5]].kind.value != 19:
        raise ValueError('deploybase-res: reserveResources expected 8 args with Null<f64> timer at arg5')
    err_t = args[1]
    err_cons = cx.code.types[err_t].definition.constructs
    err_man_idx = [c.name.resolve(cx.code) for c in err_cons].index('ERRManual')
    if [p.value for p in err_cons[err_man_idx].params] != [cx.t('i32')]:
        raise ValueError('deploybase-res: ERRManual must take one i32')
    dt_t = cx.t('DisplayTarget')
    dt_struct_idx = [c.name.resolve(cx.code) for c in cx.code.types[dt_t].definition.constructs].index('Structure')
    fb = FB(cx, args, ft.ret.value, fun_type=rr.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Null', dst=res)
    skip = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip, value=False)
    add_au_f = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=add_au_f, value=False)
    t_arg = fb.reg(args[5])
    fb.op('Mov', dst=t_arg, src=5)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    vanilla_gate(fb, b, fac, 'end')
    sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    sol_net = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    st_g = _safe_state(fb, b, cx)
    mb_cnt = b.call('ent.Faction.countAllMainBases', fac)
    dbm = _global_map(fb, b, cx, DEPLOY_RES_MAP)
    _emit_choam_accel_b3_skip(fb, b, cx, fac, st_g, mb_cnt, 'suppress')
    mode, _mwhy, _tf, _tmb = _pick_deploy_mode(fb, b, cx, fac, st_g, mb_cnt)
    cnt = _count_combat_armies(fb, b, cx, fac)
    act = b.call('haxe.ds.ObjectMap.get', dbm, fb.dyn(fac))
    fb.op('JNull', reg=st_g, offset='siege_ok')
    bks.own_base_siege(fb, b, cx, fac, 'suppress')
    fb.label('siege_ok')
    req_net = fb.reg(cx.t('f64'))
    req_sol_r = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=req_net, src=b.const('f64', 0))
    fb.op('Mov', dst=req_sol_r, src=b.const('f64', DEPLOY_RES_SOL))
    fb.op('JNotNull', reg=act, offset='active')
    fb.op('JSGte', a=mb_cnt, b=b.const('i32', 2), offset='act_sol_chk')
    fb.op('Mov', dst=req_sol_r, src=b.const('f64', DEPLOY_RES_SOL_B2))
    fb.label('act_sol_chk')
    fb.op('JSLt', a=sol, b=req_sol_r, offset='suppress')
    fb.op('JSLt', a=cnt, b=b.const('i32', DEPLOY_RES_MIN_ARMIES), offset='suppress')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_RES_PEACE_NET))
    fb.op('JNotEq', a=mode, b=b.const('i32', 0), offset='act_net_fwd')
    fb.op('JSGte', a=mb_cnt, b=b.const('i32', 2), offset='act_net_chk')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_RES_PEACE_NET_B2))
    fb.op('JAlways', offset='act_net_chk')
    fb.label('act_net_fwd')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_RES_FWD_NET))
    fb.op('JSGte', a=mb_cnt, b=b.const('i32', 2), offset='act_net_chk')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_RES_FWD_NET_B2))
    fb.label('act_net_chk')
    fb.op('JSLt', a=sol_net, b=req_net, offset='suppress')
    b.call('haxe.ds.ObjectMap.set', dbm, fb.dyn(fac), fb.dyn(b.const('f64', 1)))
    fb.op('JAlways', offset='keep_res')
    fb.label('active')
    fb.op('Mov', dst=req_sol_r, src=b.const('f64', DEPLOY_RES_DROP_SOL))
    fb.op('JSGte', a=mb_cnt, b=b.const('i32', 2), offset='drop_sol_chk')
    fb.op('Mov', dst=req_sol_r, src=b.const('f64', DEPLOY_RES_DROP_SOL_B2))
    fb.label('drop_sol_chk')
    fb.op('JSLt', a=sol, b=req_sol_r, offset='suppress')
    fb.op('JSLt', a=cnt, b=b.const('i32', DEPLOY_RES_DROP_ARMIES), offset='suppress')
    fb.op('JNotEq', a=mode, b=b.const('i32', 0), offset='act_fwd_chk')
    fb.op('JSLt', a=sol, b=b.const('f64', DEPLOY_BASE_COST + DEPLOY_PEACE_BUF_HI), offset='act_peace_net')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_PEACE_MIN_NET))
    fb.op('JSGte', a=mb_cnt, b=b.const('i32', 2), offset='act_pmin_chk')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_PEACE_MIN_NET_B2))
    fb.label('act_pmin_chk')
    fb.op('JSGte', a=sol_net, b=req_net, offset='keep_res')
    fb.label('act_peace_net')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_RES_DROP_PEACE_NET))
    fb.op('JSGte', a=mb_cnt, b=b.const('i32', 2), offset='drop_net_chk')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_RES_DROP_PEACE_NET_B2))
    fb.op('JAlways', offset='drop_net_chk')
    fb.label('act_fwd_chk')
    fb.op('JSGte', a=sol, b=b.const('f64', DEPLOY_BASE_COST + DEPLOY_FWD_BUF), offset='keep_res')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_RES_DROP_FWD_NET))
    fb.label('drop_net_chk')
    fb.op('JSLt', a=sol_net, b=req_net, offset='suppress')
    fb.label('keep_res')
    fb.op('Null', dst=t_arg)
    fb.op('JNull', reg=2, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Authority'))), b=b.const('i32', 0), offset='end')
    _can_lock_au_follow(fb, b, cx, fac, sol, dt_t, dt_struct_idx, 'clr_au_f')
    pend_au = _pending_annex_au(fb, b, cx, 0, fac)
    fb.op('JSLte', a=pend_au, b=b.const('f64', 0), offset='au_f_ok')
    au = b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))
    fb.op('Add', dst=pend_au, a=pend_au, b=b.const('f64', DEPLOY_AU_FOLLOW))
    fb.op('JSLt', a=au, b=pend_au, offset='clr_au_f')
    fb.label('au_f_ok')
    fb.op('Bool', dst=add_au_f, value=True)
    fb.op('JAlways', offset='end')
    fb.label('clr_au_f')
    _clear_au_follow(fb, b, cx, 0, err_t, err_man_idx)
    fb.op('JAlways', offset='end')
    fb.label('suppress')
    b.call('haxe.ds.ObjectMap.remove', dbm, fb.dyn(fac))
    rm = b.field(0, 'resourceManager')
    fb.op('JNull', reg=rm, offset='rm_done')
    b.call('logic.ai.ResourceManager.removeReservedResources', rm, 1)
    ms_s = fb.reg(err_t)
    fb.op('MakeEnum', dst=ms_s, construct=err_man_idx, args=[b.const('i32', DEPLOY_AU_FOLLOW_ID)])
    b.call('logic.ai.ResourceManager.removeReservedResources', rm, ms_s)
    fb.label('rm_done')
    fb.op('Bool', dst=skip, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('JTrue', cond=skip, offset='ret')
    fb.op('CallN', dst=res, fun=rr.findex.value, args=[0, 1, 2, 3, 4, t_arg, 6, 7])
    fb.op('JFalse', cond=add_au_f, offset='ret')
    _reserve_au_follow(fb, b, cx, 0, err_man_idx)
    fb.label('ret')
    fb.op('Ret', ret=res)
    wf = fb.build()
    new_ids.add(wf)
    for op in sites:
        gate_site(cx, op, wf, new_ids, 0, ('owner',))
    return {'deploybase-res': len(sites)}


def _emit_nb_ring_tier(fb, b, cx, fac, nz, nv, nvo, wf_f, qmap, qi, sc, md,
                       base_w, own_w, neu_w, sp_w, spec_w, wf_w, qk_w, next_lbl):
    """Score one Mode A 1-hop neighbor village (`nz`/`nv`) for either shared overlap or fresh non-overlap tier."""
    u = _uid('nbt')
    zi = b.const('i32', 0)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', base_w))
    fb.op('JNull', reg=nvo, offset=u + 'neu')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', own_w))
    fb.op('JAlways', offset=u + 'sp')
    fb.label(u + 'neu')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', neu_w))
    fb.label(u + 'sp')
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', nz), offset=u + 'in')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', sp_w))
    fb.label(u + 'in')
    fb.op('JFalse', cond=b.call('ent.Zone.isInteresting', nz), offset=u + 'w')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', spec_w))
    fb.label(u + 'w')
    fb.op('Mul', dst=md, a=wf_f, b=b.const('f64', wf_w))
    fb.op('Add', dst=sc, a=sc, b=md)
    _has_fac_trait(fb, b, cx, nz, fac, 'PreciousMetals', u + 'qy')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', nv, fac), offset=next_lbl)
    vta = b.cast(fb.get(nv, 'villageTraits', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=vta, offset=next_lbl)
    fb.op('Mov', dst=qi, src=zi)
    b.loop_head(u + 'ql')
    fb.op('JSGte', a=qi, b=b.field(vta, 'length'), offset=next_lbl)
    qel = b.call('hl.types.ArrayObj.getDyn', vta, qi)
    fb.op('Incr', dst=qi)
    fb.op('JNull', reg=qel, offset=u + 'ql')
    fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', qmap, b.cast(qel, 'String')), offset=u + 'ql')
    fb.label(u + 'qy')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', qk_w))
    fb.op('JAlways', offset=next_lbl)


def _emit_mode_a_score(fb, b, cx, fac, z, own_d, cand_h, facs, st_e, mb_e, nv_e, gdb, gnull, qmap,
                       fi, fmi, ni, qi, nb_h, dbl_cnt, sc, md, ed, close_en, wf_f, zero,
                       r_h3dec, r_dist, r_flank, skip_lbl, done_lbl):
    """Mode A — Defensive Double-Base scoring (`mode == 0`):
    `own_d` in `[40, 600]`, `ed >= 300` from every enemy active Main Base, diamond/triangle topology, rich shared
    overlap (`nb_h == 1`) vs fresh (`nb_h > 1`) 1-hop neighbor ring, overlap pair bonus, and safe-flank bias."""
    u = _uid('ma')
    zi = b.const('i32', 0)
    fb.op('JSLt', a=own_d, b=b.const('f64', MODEA_MIN_D), offset=skip_lbl)
    fb.op('JSGt', a=own_d, b=b.const('f64', MODEA_MAX_D), offset=skip_lbl)
    fb.op('Mov', dst=close_en, src=b.const('f64', MODEA_FLANK_CAP))
    fb.op('JNull', reg=facs, offset=u + 'ef_dn')
    fb.op('Mov', dst=fi, src=zi)
    b.loop_head(u + 'ef_lp')
    fb.op('JSGte', a=fi, b=b.field(facs, 'length'), offset=u + 'ef_dn')
    of = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction')
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=of, offset=u + 'ef_lp')
    fb.op('JEq', a=of, b=fac, offset=u + 'ef_lp')
    ombs = b.field(of, 'mainBases')
    fb.op('JNull', reg=ombs, offset=u + 'ef_lp')
    fb.op('Mov', dst=fmi, src=zi)
    b.loop_head(u + 'emb_lp')
    fb.op('JSGte', a=fmi, b=b.field(ombs, 'length'), offset=u + 'ef_lp')
    omb = b.cast(b.call('hl.types.ArrayObj.getDyn', ombs, fmi), 'ent.Structure')
    fb.op('Incr', dst=fmi)
    fb.op('JNull', reg=omb, offset=u + 'emb_lp')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', omb), offset=u + 'emb_lp')
    fb.op('Mov', dst=mb_e, src=omb)
    fb.op('Mov', dst=ed, src=b.call('ent.Entity.getDistTo', st_e, mb_e))
    fb.op('JSLt', a=ed, b=b.const('f64', MODEA_ENEMY_MIN), offset=skip_lbl)
    fb.op('JSGte', a=ed, b=close_en, offset=u + 'emb_lp')
    fb.op('Mov', dst=close_en, src=ed)
    fb.op('JAlways', offset=u + 'emb_lp')
    fb.label(u + 'ef_dn')
    # Topology score: cand_h == 2 (+500 diamond), cand_h == 1 (+400 triangle), >= 3 (max(0, 250 - 0.8 * own_d))
    fb.op('JNotEq', a=cand_h, b=b.const('i32', 2), offset=u + 'th1')
    fb.op('Mov', dst=sc, src=b.const('f64', MODEA_TOPO_H2))
    fb.op('JAlways', offset=u + 'td')
    fb.label(u + 'th1')
    fb.op('JNotEq', a=cand_h, b=b.const('i32', 1), offset=u + 'th3')
    fb.op('Mov', dst=sc, src=b.const('f64', MODEA_TOPO_H1))
    fb.op('JAlways', offset=u + 'td')
    fb.label(u + 'th3')
    fb.op('Mul', dst=md, a=own_d, b=r_h3dec)
    fb.op('Sub', dst=sc, a=b.const('f64', MODEA_TOPO_H3_BASE), b=md)
    fb.op('JSGte', a=sc, b=zero, offset=u + 'td')
    fb.op('Mov', dst=sc, src=zero)
    fb.label(u + 'td')
    fb.op('Mul', dst=md, a=own_d, b=r_dist)
    fb.op('Sub', dst=sc, a=sc, b=md)
    # 1-hop neighbor ring: shared overlap (nb_h == 1) vs fresh non-overlap (nb_h > 1)
    fb.op('Mov', dst=dbl_cnt, src=zi)
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset=u + 'nb_dn')
    fb.op('Mov', dst=ni, src=zi)
    b.loop_head(u + 'nb_lp')
    fb.op('JSGte', a=ni, b=b.field(nb, 'length'), offset=u + 'nb_dn')
    nzd = b.call('hl.types.ArrayObj.getDyn', nb, ni)
    fb.op('Incr', dst=ni)
    nz = b.as_a(nzd, 'ent.Zone', u + 'nb_lp')
    nv = b.call('ent.Zone.getVillage', nz)
    fb.op('JNull', reg=nv, offset=u + 'nb_lp')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', nv), offset=u + 'nb_lp')
    fb.op('Mov', dst=nv_e, src=nv)
    nvo = b.call('ent.Entity.get_owner', nv_e)
    fb.op('JNull', reg=nvo, offset=u + 'nvo_ok')
    fb.op('JNotEq', a=nvo, b=fac, offset=u + 'nb_lp')
    fb.label(u + 'nvo_ok')
    fb.op('Call3', dst=nb_h, fun=gdb.findex.value, arg0=nz, arg1=fac, arg2=gnull)
    wf_raw = b.field(nz, 'windForce')
    fb.op('ToSFloat' if fb.regs[wf_raw] != cx.t('f64') else 'Mov', dst=wf_f, src=wf_raw)
    fb.op('JSGte', a=wf_f, b=zero, offset=u + 'wf_ok')
    fb.op('Mov', dst=wf_f, src=zero)
    fb.label(u + 'wf_ok')
    fb.op('JNotEq', a=nb_h, b=b.const('i32', 1), offset=u + 'fr')
    fb.op('Incr', dst=dbl_cnt)
    _emit_nb_ring_tier(
        fb, b, cx, fac, nz, nv, nvo, wf_f, qmap, qi, sc, md,
        MODEA_OV_BASE, MODEA_OV_OWN, MODEA_OV_NEU, MODEA_OV_SPICE, MODEA_OV_SPEC,
        MODEA_OV_WIND, MODEA_OV_QUIRK, u + 'nb_lp',
    )
    fb.label(u + 'fr')
    fb.op('JSLte', a=nb_h, b=b.const('i32', 1), offset=u + 'nb_lp')
    _emit_nb_ring_tier(
        fb, b, cx, fac, nz, nv, nvo, wf_f, qmap, qi, sc, md,
        MODEA_FR_BASE, MODEA_FR_OWN, MODEA_FR_NEU, MODEA_FR_SPICE, MODEA_FR_SPEC,
        MODEA_FR_WIND, MODEA_FR_QUIRK, u + 'nb_lp',
    )
    fb.label(u + 'nb_dn')
    # Overlap pair bonus & safe-flank bias
    fb.op('JSLt', a=dbl_cnt, b=b.const('i32', 2), offset=u + 'd0')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', MODEA_DBL_PAIR))
    fb.op('JAlways', offset=u + 'fl')
    fb.label(u + 'd0')
    fb.op('JNotEq', a=dbl_cnt, b=zi, offset=u + 'fl')
    fb.op('Sub', dst=sc, a=sc, b=b.const('f64', MODEA_DBL_ZERO_PEN))
    fb.label(u + 'fl')
    fb.op('Mul', dst=md, a=close_en, b=r_flank)
    fb.op('Add', dst=sc, a=sc, b=md)
    fb.op('JAlways', offset=done_lbl)


def _emit_mode_b_score(fb, b, cx, fac, z, own_d, fwd, tgt_fac, tgt_mb, st_e, nv_e, gdb, gnull,
                       ni, en_h, wide_cnt, dd, sc, md, r_ownb, skip_lbl, done_lbl):
    """Mode B — Aggressive Forward Siege scoring (`mode == 1`):
    `own_d >= 180`, preferred pass `fwd == 1` (`dd <= 480`, dominant proximity + `en_h` + `<= 350`),
    fallback `fwd == 2` (`5000 - 3 * dd` within `own_d <= 900`), neighbor ring, near-side bias, and 200u threat pen."""
    u = _uid('mb')
    zi = b.const('i32', 0)
    fb.op('JSLt', a=own_d, b=b.const('f64', MODEB_OWN_MIN), offset=skip_lbl)
    fb.op('JNull', reg=tgt_mb, offset=skip_lbl)
    fb.op('Mov', dst=dd, src=b.call('ent.Entity.getDistTo', st_e, tgt_mb))
    fb.op('JNotEq', a=fwd, b=b.const('i32', 1), offset=u + 'fb')
    fb.op('JSGt', a=dd, b=b.const('f64', MODEB_FWD_MAX), offset=skip_lbl)
    fb.op('JSGte', a=dd, b=b.const('f64', MODEB_NEAR_FLOOR), offset=u + 'hi')
    fb.op('Sub', dst=md, a=b.const('f64', MODEB_NEAR_FLOOR), b=dd)
    fb.op('Mul', dst=md, a=md, b=b.const('f64', MODEB_PROX_SLOPE))
    fb.op('Sub', dst=sc, a=b.const('f64', MODEB_NEAR_BASE), b=md)
    fb.op('JAlways', offset=u + 'enh')
    fb.label(u + 'hi')
    fb.op('Mul', dst=md, a=dd, b=b.const('f64', MODEB_PROX_SLOPE))
    fb.op('Sub', dst=sc, a=b.const('f64', MODEB_PROX_BASE), b=md)
    fb.label(u + 'enh')
    fb.op('JNull', reg=tgt_fac, offset=u + 'id')
    fb.op('Call3', dst=en_h, fun=gdb.findex.value, arg0=z, arg1=tgt_fac, arg2=gnull)
    fb.op('JNotEq', a=en_h, b=b.const('i32', 1), offset=u + 'eh2')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', MODEB_ENH1_BONUS))
    fb.op('JAlways', offset=u + 'id')
    fb.label(u + 'eh2')
    fb.op('JNotEq', a=en_h, b=b.const('i32', 2), offset=u + 'id')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', MODEB_ENH2_BONUS))
    fb.label(u + 'id')
    fb.op('JSGt', a=dd, b=b.const('f64', MODEB_IDEAL_D), offset=u + 'nb')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', MODEB_IDEAL_BONUS))
    fb.op('JAlways', offset=u + 'nb')
    fb.label(u + 'fb')
    fb.op('JSGt', a=own_d, b=b.const('f64', MODEB_FB_OWN_MAX), offset=skip_lbl)
    fb.op('Mul', dst=md, a=dd, b=b.const('f64', MODEB_FB_SLOPE))
    fb.op('Sub', dst=sc, a=b.const('f64', MODEB_FB_BASE), b=md)
    fb.label(u + 'nb')
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset=u + 'nb_dn')
    fb.op('Mov', dst=ni, src=zi)
    b.loop_head(u + 'nb_lp')
    fb.op('JSGte', a=ni, b=b.field(nb, 'length'), offset=u + 'nb_dn')
    nzd = b.call('hl.types.ArrayObj.getDyn', nb, ni)
    fb.op('Incr', dst=ni)
    nz = b.as_a(nzd, 'ent.Zone', u + 'nb_lp')
    nv = b.call('ent.Zone.getVillage', nz)
    fb.op('JNull', reg=nv, offset=u + 'nb_lp')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', nv), offset=u + 'nb_lp')
    fb.op('Mov', dst=nv_e, src=nv)
    nvo = b.call('ent.Entity.get_owner', nv_e)
    fb.op('JNull', reg=nvo, offset=u + 'nb_no')
    fb.op('JEq', a=nvo, b=fac, offset=u + 'nb_no')
    fb.op('JNull', reg=tgt_fac, offset=u + 'nb_sp')
    fb.op('JNotEq', a=nvo, b=tgt_fac, offset=u + 'nb_sp')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', MODEB_NB_TGT))
    fb.op('JAlways', offset=u + 'nb_sp')
    fb.label(u + 'nb_no')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', MODEB_NB_NO))
    fb.label(u + 'nb_sp')
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', nz), offset=u + 'nb_in')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', MODEB_NB_SPICE))
    fb.label(u + 'nb_in')
    fb.op('JFalse', cond=b.call('ent.Zone.isInteresting', nz), offset=u + 'nb_lp')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', MODEB_NB_SPEC))
    fb.op('JAlways', offset=u + 'nb_lp')
    fb.label(u + 'nb_dn')
    # Near-side own_d bias: -0.15 * max(0, own_d - 220)
    fb.op('JSLte', a=own_d, b=b.const('f64', MODEB_OWN_CLAMP), offset=u + 'wp')
    fb.op('Sub', dst=md, a=own_d, b=b.const('f64', MODEB_OWN_CLAMP))
    fb.op('Mul', dst=md, a=md, b=r_ownb)
    fb.op('Sub', dst=sc, a=sc, b=md)
    fb.label(u + 'wp')
    # Wider 200u threat penalty (== 2 hostile combat armies -> -1500)
    fb.op('JNotEq', a=wide_cnt, b=b.const('i32', DEPLOY_WIDE_PEN_N), offset=done_lbl)
    fb.op('Sub', dst=sc, a=sc, b=b.const('f64', DEPLOY_WIDE_PEN))
    fb.op('JAlways', offset=done_lbl)


def build_deploybase_exec(cx, helpers, new_ids):
    """Wrap `AIController.checkMainBaseDeployment` (in `AIController.regularUpdate`): Dual-Mode Imperial Base Drop
    (Mode A Defensive Double-Base vs Mode B Aggressive Forward Siege + Adaptive Base #3 & 60s Post-Elimination Hold)."""
    ru = cx.fn('logic.ai.AIController.regularUpdate')
    orig = cx.fn('logic.ai.AIController.checkMainBaseDeployment')
    sites = [op for op in ru.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'deploybase: expected 1 checkMainBaseDeployment call in regularUpdate, found {len(sites)}')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    void = fb.reg(ft.ret.value)
    done_dep = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=done_dep, value=False)
    restore_au = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=restore_au, value=False)

    # Resolve enum indices and virtual types at build time
    et = cx.code.types[cx.fn('ent.Entity.hasUnlocked').type.value].definition.args[1].value
    et_cons = cx.code.types[et].definition.constructs
    k_ab = [c.name.resolve(cx.code) for c in et_cons].index('ETAbility')
    if [p.value for p in et_cons[k_ab].params] != [cx.t('String')]:
        raise ValueError('deploybase: ETAbility must take one String')
    dt_t = cx.t('DisplayTarget')
    dt_struct_idx = [c.name.resolve(cx.code) for c in cx.code.types[dt_t].definition.constructs].index('Structure')
    uao = cx.fn('logic.faction.AbilityManager.useAbilityOn')
    uao_ft = cx.code.types[uao.type.value].definition
    args_vt = uao_ft.args[2].value
    pt_vt = next(f.type.value for f in cx.code.types[args_vt].definition.fields if f.name.resolve(cx.code) == 'point')
    reasons = [c.name.resolve(cx.code) for c in cx.code.types[cx.t('EReason')].definition.constructs]
    succ_idx = reasons.index('Success')
    rmr = cx.fn('logic.ai.ResourceManager.removeReservedResources')
    err_t = cx.code.types[rmr.type.value].definition.args[1].value
    err_man_idx = [c.name.resolve(cx.code) for c in cx.code.types[err_t].definition.constructs].index('ERRManual')
    gk = cx.fn('logic.Upgrades.getKind')
    gkt = [a.value for a in cx.code.types[gk.type.value].definition.args]
    gkn = []
    for t_ in gkt[2:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        gkn.append(r_)
    ku = fb.reg(cx.code.types[gk.type.value].definition.ret.value)
    fb.op('Null', dst=ku)
    dc = cx.fn('logic.Upgrades.domainCount')
    dc_nstr = fb.reg(cx.t('String'))
    dc_ndist = fb.reg(cx.code.types[dc.type.value].definition.args[3].value)
    fb.op('Null', dst=dc_nstr)
    fb.op('Null', dst=dc_ndist)
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)

    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    vanilla_gate(fb, b, fac, 'end')
    st_g = _safe_state(fb, b, cx)
    _refresh_alive_elim(fb, b, cx, st_g)
    ent_f = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ent_f, src=fac)
    ek = fb.reg(et)
    fb.op('MakeEnum', dst=ek, construct=k_ab, args=[fb.string(DEPLOY_ABILITY)])
    fb.op('JFalse', cond=b.call('ent.Entity.hasUnlocked', ent_f, ek), offset='end')
    mb_cnt = b.call('ent.Faction.countAllMainBases', fac)
    fb.op('JSLt', a=mb_cnt, b=b.call('ent.Faction.get_mainBaseMax', fac), offset='mb_need')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, DEPLOY_RES_MAP), fb.dyn(fac))
    _clear_au_follow(fb, b, cx, 0, err_t, err_man_idx)
    fb.op('JAlways', offset='end')
    fb.label('mb_need')
    au = b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))
    fb.op('JSLt', a=au, b=b.const('f64', DEPLOY_AU), offset='defer_dep')

    fb.op('JNull', reg=st_g, offset='st_ok')
    bks.own_base_siege(fb, b, cx, fac, 'defer_dep')
    fb.label('st_ok')
    _emit_choam_accel_b3_skip(fb, b, cx, fac, st_g, mb_cnt, 'b3_ch_skip')
    fb.op('JAlways', offset='b3_ch_ok')
    fb.label('b3_ch_skip')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, DEPLOY_RES_MAP), fb.dyn(fac))
    _clear_au_follow(fb, b, cx, 0, err_t, err_man_idx)
    fb.op('JAlways', offset='defer_dep')
    fb.label('b3_ch_ok')

    my_mbs = b.call('ent.Faction.getAllMainBases', fac)
    mode, mode_why, tgt_fac, tgt_mb = _pick_deploy_mode(
        fb, b, cx, fac, st_g, mb_cnt, my_mbs=my_mbs, defer_b3_lbl='defer_dep',
    )
    # Mode B anti-suicide guard: defer forward drop if < 6 living combat armies
    fb.op('JNotEq', a=mode, b=b.const('i32', 1), offset='arm_ok')
    arm_cnt = _count_combat_armies(fb, b, cx, fac)
    fb.op('JSLt', a=arm_cnt, b=b.const('i32', DEPLOY_RES_MIN_ARMIES), offset='defer_dep')
    fb.label('arm_ok')

    # Economic solvency guard (aligned with build_deploybase_res via `mode`)
    sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    sol_net = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    cost = _deploy_sol_cost(fb, b, cx, fac, dt_t, dt_struct_idx)
    req_sol, krs, kreq = (fb.reg(f64) for _ in range(3))
    for _r in (req_sol, krs, kreq):
        fb.op('Mov', dst=_r, src=zero)
    fb.op('JNotEq', a=mode, b=zi, offset='sol_fwd')
    pmin = fb.reg(f64)
    fb.op('Mov', dst=pmin, src=b.const('f64', DEPLOY_PEACE_MIN_NET))
    fb.op('JSGte', a=mb_cnt, b=b.const('i32', 2), offset='sol_pmin_chk')
    fb.op('Mov', dst=pmin, src=b.const('f64', DEPLOY_PEACE_MIN_NET_B2))
    fb.label('sol_pmin_chk')
    fb.op('JSLt', a=sol_net, b=pmin, offset='defer_dep')
    fb.op('JSGte', a=sol_net, b=b.const('f64', DEPLOY_PEACE_STRONG_NET), offset='sol_peace_lo')
    fb.op('Add', dst=req_sol, a=cost, b=b.const('f64', DEPLOY_PEACE_BUF_HI))
    fb.op('JAlways', offset='sol_kit')
    fb.label('sol_peace_lo')
    fb.op('Add', dst=req_sol, a=cost, b=b.const('f64', DEPLOY_PEACE_BUF_LO))
    fb.op('JAlways', offset='sol_kit')
    fb.label('sol_fwd')
    fb.op('Add', dst=req_sol, a=cost, b=b.const('f64', DEPLOY_FWD_BUF))
    fb.label('sol_kit')
    fb.op('JNull', reg=st_g, offset='kit_done')
    emit_kit_reserve(fb, b, cx, fac, b.field(st_g, 'time'), krs, pad=KIT_SOL_PAD, missing='kit_done', state=st_g)
    fb.op('Add', dst=kreq, a=cost, b=krs)
    fb.op('JSLte', a=kreq, b=req_sol, offset='kit_done')
    fb.op('Mov', dst=req_sol, src=kreq)
    fb.label('kit_done')
    fb.op('JSLt', a=sol, b=req_sol, offset='defer_dep')

    # Defer DeployMainBase while any live pre-Retreat Annex order still owes its Authority cost
    pend_au = _pending_annex_au(fb, b, cx, 0, fac)
    fb.op('JSLte', a=pend_au, b=zero, offset='annex_ok')
    fb.op('Add', dst=pend_au, a=pend_au, b=b.const('f64', DEPLOY_AU))
    fb.op('JSGte', a=au, b=pend_au, offset='annex_ok')
    fb.op('JAlways', offset='defer_dep')
    fb.label('annex_ok')

    fb.op('JNull', reg=st_g, offset='end')
    vl = b.field(st_g, 'villages')
    fb.op('JNull', reg=vl, offset='end')
    facs = b.cast(fb.get(st_g, 'factions', 'array'), 'hl.types.ArrayObj')
    armies = b.field(st_g, 'armies')

    tried = _new_array(fb, b, cx)
    rejected = _fac_map(fb, b, cx, 'dbreject', fac)
    now = b.field(st_g, 'time')
    tries, fwd = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=tries, src=zi)
    fb.op('Mov', dst=fwd, src=mode)  # 0 = Mode A, 1 = Mode B preferred (<= 480u), 2 = Mode B directional fallback
    big_d = b.const('f64', 1 << 30)
    neg_inf = fb.reg(f64)
    fb.op('Neg', dst=neg_inf, src=big_d)
    best = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=best)
    best_sc, best_d, sc, dd, md, ed, own_d, close_en, wf_f = (fb.reg(f64) for _ in range(9))
    for _r in (best_sc, best_d, sc, dd, md, ed, own_d, close_en, wf_f):
        fb.op('Mov', dst=_r, src=zero)
    vi, mi, fi, fmi, ni, qi, eri, cand_h, nb_h, en_h, dbl_cnt, best_dbl, wide_cnt = (fb.reg(i32) for _ in range(13))
    for _r in (vi, mi, fi, fmi, ni, qi, cand_h, nb_h, en_h, dbl_cnt, best_dbl, wide_cnt):
        fb.op('Mov', dst=_r, src=zi)
    fb.op('Mov', dst=eri, src=b.const('i32', -1))
    st_e, mb_e, nv_e = (fb.reg(cx.t('ent.Entity')) for _ in range(3))
    for _r in (st_e, mb_e, nv_e):
        fb.op('Null', dst=_r)
    qmap = _new_quirk_map(fb, b, cx, b.const('f64', 1), ids=DEF_QUIRK_IDS)
    r_h3dec = _ratio(fb, b, MODEA_TOPO_H3_DECAY)
    r_dist = _ratio(fb, b, MODEA_DIST_PEN)
    r_flank = _ratio(fb, b, MODEA_FLANK_W)
    r_ownb = _ratio(fb, b, MODEB_OWN_BIAS)

    b.loop_head('try_lp')
    fb.op('JSLt', a=tries, b=b.const('i32', DEPLOY_TRIES), offset='try_go')
    fb.op('JSGte', a=eri, b=zi, offset='defer_dep')
    fb.op('JAlways', offset='no_cand')
    fb.label('try_go')
    fb.op('Incr', dst=tries)
    b.loop_head('scan_vl')
    fb.op('Null', dst=best)
    fb.op('Mov', dst=best_sc, src=neg_inf)
    fb.op('Mov', dst=best_d, src=zero)
    fb.op('Mov', dst=best_dbl, src=zi)
    fb.op('Mov', dst=vi, src=zi)

    b.loop_head('vil_lp')
    fb.op('JSGte', a=vi, b=b.field(vl, 'length'), offset='vil_done')
    vd = b.call('hl.types.ArrayObj.getDyn', vl, vi)
    fb.op('Incr', dst=vi)
    st = b.as_a(vd, 'ent.Structure', 'vil_lp')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', tried, fb.dyn(st)), offset='vil_lp')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', st), offset='vil_lp')
    fb.op('Mov', dst=st_e, src=st)
    own = b.call('ent.Entity.get_owner', st_e)
    fb.op('JNull', reg=own, offset='own_ok')
    fb.op('JNotEq', a=own, b=fac, offset='vil_lp')
    fb.label('own_ok')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', st, fac), offset='vil_lp')
    age = _age(fb, b, cx, rejected, st, now, 'site_ready')
    fb.op('JSLt', a=age, b=b.const('f64', DEPLOY_SITE_RETRY), offset='vil_lp')
    fb.label('site_ready')
    z = b.call('ent.Entity.get_zone', st_e)
    fb.op('JNull', reg=z, offset='vil_lp')
    fb.op('JTrue', cond=b.call('ent.Zone.isInteresting', z), offset='vil_lp')
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', z), offset='vil_lp')

    _min_mb_dist(fb, b, fac, my_mbs, st_e, mb_e, mi, md, own_d, big_d, zero)
    fb.op('Call3', dst=cand_h, fun=gdb.findex.value, arg0=z, arg1=fac, arg2=gnull)
    _reject_dev_own(fb, b, cx, st, own, fac, own_d, mode, cand_h, gk, gkn, ku, dc, dc_nstr, dc_ndist, 'vil_lp')
    _reject_hot_tile(fb, b, cx, fac, st_g, st, st_e, own, armies, fmi, fi, 'vil_lp', mode=mode, wide_cnt=wide_cnt)

    fb.op('Mov', dst=dd, src=own_d)
    fb.op('Mov', dst=dbl_cnt, src=zi)
    fb.op('JNotEq', a=mode, b=zi, offset='sc_mode_b')
    _emit_mode_a_score(
        fb, b, cx, fac, z, own_d, cand_h, facs, st_e, mb_e, nv_e, gdb, gnull, qmap,
        fi, fmi, ni, qi, nb_h, dbl_cnt, sc, md, ed, close_en, wf_f, zero,
        r_h3dec, r_dist, r_flank, 'vil_lp', 'own_pen',
    )
    fb.label('sc_mode_b')
    _emit_mode_b_score(
        fb, b, cx, fac, z, own_d, fwd, tgt_fac, tgt_mb, st_e, nv_e, gdb, gnull,
        ni, en_h, wide_cnt, dd, sc, md, r_ownb, 'vil_lp', 'own_pen',
    )

    fb.label('own_pen')
    fb.op('JNotEq', a=own, b=fac, offset='sc_cmp')
    fb.op('Sub', dst=sc, a=sc, b=b.const('f64', DEPLOY_OWN_PEN))

    fb.label('sc_cmp')
    fb.op('JSLte', a=sc, b=best_sc, offset='vil_lp')
    fb.op('Mov', dst=best, src=st)
    fb.op('Mov', dst=best_sc, src=sc)
    fb.op('Mov', dst=best_d, src=dd)
    fb.op('Mov', dst=best_dbl, src=dbl_cnt)
    fb.op('JAlways', offset='vil_lp')

    fb.label('vil_done')
    fb.op('JNotNull', reg=best, offset='has_best')
    fb.op('JNotEq', a=fwd, b=b.const('i32', 1), offset='no_cand')
    fb.op('Mov', dst=fwd, src=b.const('i32', 2))
    fb.op('JAlways', offset='scan_vl')
    fb.label('has_best')
    b.call('hl.types.ArrayObj.push', tried, fb.dyn(best))
    pt = b.call('logic.ai.AIController.getMainBaseDeployPlacement', 0, best)
    fb.op('JNotNull', reg=pt, offset='placed')
    b.call('haxe.ds.ObjectMap.set', rejected, fb.dyn(best), fb.dyn(now))
    fb.op('JAlways', offset='try_lp')
    fb.label('placed')

    abm = b.call('ent.Faction.get_abilities', fac)
    fb.op('JNull', reg=abm, offset='end')
    pdt = fb.reg(dt_t)
    fb.op('MakeEnum', dst=pdt, construct=dt_struct_idx, args=[best])
    pdo = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=pdo)
    fb.op('DynSet', obj=pdo, field=cx.s('src'), src=fb.dyn(pdt))
    fb.op('DynSet', obj=pdo, field=cx.s('struct'), src=fb.dyn(best))
    pv = fb.reg(pt_vt)
    fb.op('ToVirtual', dst=pv, src=pt)
    fb.op('DynSet', obj=pdo, field=cx.s('point'), src=fb.dyn(pv))
    pva = fb.reg(args_vt)
    fb.op('ToVirtual', dst=pva, src=pdo)
    n3, n4 = fb.reg(uao_ft.args[3].value), fb.reg(uao_ft.args[4].value)
    fb.op('Null', dst=n3)
    fb.op('Null', dst=n4)
    er = fb.reg(uao_ft.ret.value)
    fb.op('JTrue', cond=restore_au, offset='use_deploy')
    _clear_au_follow(fb, b, cx, 0, err_t, err_man_idx, removed=restore_au)
    fb.label('use_deploy')
    fb.op('CallN', dst=er, fun=uao.findex.value, args=[abm, fb.string(DEPLOY_ABILITY), pva, n3, n4])
    fb.op('EnumIndex', dst=eri, value=er)
    fb.op('JNotEq', a=eri, b=b.const('i32', succ_idx), offset='dep_failed')
    fb.op('Bool', dst=restore_au, value=False)
    fb.op('Bool', dst=done_dep, value=True)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, DEPLOY_RES_MAP), fb.dyn(fac))
    fb.op('JAlways', offset='dep_log')
    fb.label('dep_failed')
    fb.op('JEq', a=eri, b=b.const('i32', reasons.index('IsInCombat')), offset='site_failed')
    fb.op('JNotEq', a=eri, b=b.const('i32', reasons.index('RenegadeBaseInZone')), offset='dep_throttle')
    fb.label('site_failed')
    b.call('haxe.ds.ObjectMap.set', rejected, fb.dyn(best), fb.dyn(now))
    fb.label('dep_throttle')
    _throttle(fb, b, cx, 'depbase_f', fac, 60, 'try_lp')
    fb.op('JAlways', offset='dep_log')
    fb.label('no_cand')
    _throttle(fb, b, cx, 'depbase_nc', fac, 60, 'defer_dep')
    fb.op('Mov', dst=eri, src=b.const('i32', -1))
    fb.label('dep_log')
    _log_ev(fb, b, cx, helpers, 'depbase', [
        ('f', fb.get(fac, 'kind')), ('tgt', best), ('fwd', fwd), ('mode', mode),
        ('mwhy', mode_why), ('mbn', mb_cnt), ('dbl', best_dbl), ('d', best_d),
        ('sol', sol), ('soln', sol_net), ('cost', cost), ('au', au), ('r', eri),
    ])
    fb.op('JSLt', a=eri, b=zi, offset='defer_dep')
    fb.op('JNotEq', a=eri, b=b.const('i32', succ_idx), offset='try_lp')
    fb.label('defer_dep')
    fb.op('Bool', dst=done_dep, value=True)

    fb.label('end')
    fb.end_try(guard)
    fb.op('JFalse', cond=restore_au, offset='fallback')
    _reserve_au_follow(fb, b, cx, 0, err_man_idx)
    fb.op('JAlways', offset='ret')
    fb.label('fallback')
    fb.op('JTrue', cond=done_dep, offset='ret')
    fb.op('Call1', dst=void, fun=orig.findex.value, arg0=0)
    fb.label('ret')
    fb.op('Ret', ret=void)
    wf = fb.build()
    new_ids.add(wf)
    gate_site(cx, sites[0], wf, new_ids, 0, ('owner',))
    return {'deploybase': len(sites)}


def build_deploybase(cx, helpers, new_ids):
    return {**build_deploybase_res(cx, helpers, new_ids), **build_deploybase_exec(cx, helpers, new_ids)}
