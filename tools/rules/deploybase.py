"""Corrino 2nd/3rd Main Base (`DeployMainBase`) starvation fix and forward/hub deployment.

Two engine bugs kept Corrino at 1 ImpBase while starving gear & elite/drone recruitment:
1. `ResourceManager.dailyUpdate` reserves `3000 Solari + 100 Authority` at `aiPrio = 3` from day 50 on.
   That permanent `sres = 3000` blocks `checkEquipments` (prio 0), `C_Drone` (prio 1), `C_Elite` (prio 0),
   and CHOAM buying even when Solari is far below 3000.
   Fix (`build_deploybase_res`): wrap `AIController.reserveResources` call sites inside `ResourceManager.dailyUpdate`;
   while `sol < DEPLOY_RES_SOL (1200)`, living combat armies `< DEPLOY_RES_MIN_ARMIES (6)`, or `sol_net` is below
   `DEPLOY_RES_PEACE_NET (40)` (`DEPLOY_RES_FWD_NET (25)` when `fwd == 1`), clear any `DeployMainBase` reservation
   and skip re-reserving (dropping once active if `sol < 600`, armies `< 4`, `own_base_siege`, or `sol_net` collapses
   while still saving). Because `doctrine.py` keeps `RECRUIT_SAVE_SOL = 2200`, recruiting stays live while saving.
2. `AIController.checkMainBaseDeployment` refuses to deploy unless `compareGoals("Solari", ..., -3000) >= 0`,
   which stayed false for 6,200+ s even with 3,000+ Solari in hand, and vanilla scoring ignores `vtgt` and ring value.
   Fix (`build_deploybase_exec`): wrap `AIController.checkMainBaseDeployment` (called from `regularUpdate`);
   when `DeployMainBase` is unlocked, `countAllMainBases() < get_mainBaseMax()`, `au >= 100`, not `own_base_siege`,
   and solvency holds (live `AbilityManager.getCost` Solari cost + cushion: peacetime `fwd == 0` requires
   `sol_net >= 25` and `sol >= cost + 400` or `sol >= cost + 250` with `sol_net >= 55`; campaign `fwd == 1` requires
   `sol >= cost + 250`; both also preserve an active `bckrs` `MDefenseSabotage` Solari reserve + 20 pad and pending
   Action-phase Annex Authority), scan reconned neutral or own non-special, non-spice villages at least
   `DEPLOY_PEACE_MIN_D (180u)` from every existing own Main Base (never razing our home ring) and not actively
   fighting, occupied or overrun by visible hostile combat armies (`>= 2` within `120u`). Pick a forward staging village near
   `vtgt`'s main base when `bkv >= 2` (preferred pass `<= 400u` so `gfar` accepts assault armies, preferring `180..350u`
   with clamped near-side bias `-0.20 * max(0, own_d - 220)`), or score connected 1-hop ring hubs (`180..600u` from
   existing `ImpBase`s, peaking near `350u`, `>= 260u` from every enemy active Main Base, plus 1-hop neighbor ring
   value for neutral/owned villages, Spice, Special Regions, `PreciousMetals`, and Solari/Econ quirks, gently biased
   toward `vtgt` when falling back or the highest-threat living rival in peacetime). Both modes heavily penalize razing
   an own village (`-DEPLOY_OWN_PEN`) so neutral villages always win when available. Place via
   `getMainBaseDeployPlacement` (falling back to next candidates if null), invoke `AbilityManager.useAbilityOn`, and
   emit a throttled `depbase` (`r = -1`) diagnostic row if no candidate succeeds so deployment can never go dark.

Both wrappers are gated with `gate_site` + `vanilla_gate` so `VANILLA_FACTIONS` stay pure vanilla."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.solcarry import KIT_SOL_PAD, emit_kit_reserve
from rules.vgate import gate_site, vanilla_gate

DEPLOY_ABILITY = 'DeployMainBase'
DEPLOY_RES_MAP = 'dbres'        # global ObjectMap: faction -> 1.0 while DeployMainBase reserve hysteresis is active
DEPLOY_RES_SOL = 1200.0         # start reserving DeployMainBase once Solari >= 1200, armies >= 6, and net Solari is positive
DEPLOY_RES_MIN_ARMIES = 6       # ... minimum living combat armies to start reserving
DEPLOY_RES_DROP_SOL = 600.0     # hysteresis drop floor: once active, only cancel below 600 Solari ...
DEPLOY_RES_DROP_ARMIES = 4      # ... or below 4 living combat armies (or own_base_siege / collapsed sol_net)
DEPLOY_RES_PEACE_NET = 40.0     # peacetime minimum net Solari/day to activate DeployMainBase reservation
DEPLOY_RES_FWD_NET = 25.0       # active campaign (fwd == 1) minimum net Solari/day to activate DeployMainBase reservation
DEPLOY_RES_DROP_PEACE_NET = 15.0  # peacetime hysteresis drop floor on net Solari/day while still saving (< 3000 Sol)
DEPLOY_RES_DROP_FWD_NET = 0.0   # active campaign hysteresis drop floor on net Solari/day while still saving (< 3000 Sol)
DEPLOY_BASE_COST = 3000.0       # fallback Solari cost of DeployMainBase if AbilityManager.getCost is unavailable
DEPLOY_SOL = 3100               # legacy baseline (3000 + 100); live exec uses live cost + solvency cushions below
DEPLOY_AU = 100                 # deploy once Authority >= 100
DEPLOY_AU_FOLLOW = 230          # Base #2 drop (100) + immediate 1-hop neighbor annexation cushion (130)
DEPLOY_AU_FOLLOW_PRIO = 4       # > Annex aiPrio (3) so Annex preserves Base #2 + 1-hop Authority while dbres is active
DEPLOY_AU_FOLLOW_ID = 94202     # unique ERRManual key for the Base #2 follow-up Authority reserve
DEPLOY_AU_FOLLOW_MIN_SPICE = 2  # non-SPICE_ANY factions must own >= 2 Spice villages before locking DEPLOY_AU_FOLLOW
DEPLOY_AU_FOLLOW_SOL_LEAD = 600.0  # only lock DEPLOY_AU_FOLLOW once Solari >= deploy_sol_cost - 600 (~100-200s away)
DEPLOY_PEACE_MIN_NET = 25.0     # peacetime (fwd == 0) minimum net Solari/day to avoid post-deploy bankruptcy
DEPLOY_PEACE_STRONG_NET = 55.0  # peacetime net Solari/day qualifying for the lighter post-deploy Solari cushion
DEPLOY_PEACE_BUF_HI = 400.0     # peacetime post-deploy Solari cushion when sol_net is in [25, 55)
DEPLOY_PEACE_BUF_LO = 250.0     # peacetime post-deploy Solari cushion when sol_net >= 55 (clears sres=3000 cleanly)
DEPLOY_FWD_BUF = 250.0          # campaign (fwd == 1) post-deploy Solari cushion (shuttles & immediate upkeep)
RES_HEGEMONY = 7                # resource sheet row of Hegemony (ent.Faction.getResource)
DEPLOY_THREAT_CHOAM_W = 30000.0 # public CHOAM ratio weight when picking peacetime threat bias target (15% -> +4500)
DEPLOY_THREAT_WAR_W = 4000.0    # active war bonus when picking peacetime threat bias target
DEPLOY_OVERRUN_R = 120.0        # radius around candidate village to check for visible hostile combat armies
DEPLOY_OVERRUN_MIN = 2          # visible at-war combat armies within DEPLOY_OVERRUN_R -> overrun tile, hard-reject
DEPLOY_FWD_MIN = 180            # safe staging distance from vtgt's Main Base (outside base guns 80 + margin)
DEPLOY_FWD_IDEAL = 350          # strongly preferred forward staging upper bound (<= BC_FOOT_NEAR)
DEPLOY_FWD_MAX = 400            # preferred forward pass upper bound from vtgt's Main Base (falls back to econ_sc if empty)
DEPLOY_FWD_OWN_BIAS = 0.20      # near-side bias on fwd == 1 (-0.20 * max(0, own_d - DEPLOY_FWD_OWN_CLAMP)) vs cross-map islands
DEPLOY_FWD_OWN_CLAMP = 220.0    # floor below which fwd == 1 own_d bias is zero (never pull Base #2 toward Base #1)
DEPLOY_FB_TGT_BIAS = 0.25       # gentle forward bias (-0.25 * dist_to_tgt_mb) in econ_sc toward vtgt / leading threat
DEPLOY_PEACE_MIN_D = 180.0      # hard min distance from any existing own ImpBase in BOTH modes (protect home ring)
DEPLOY_PEACE_IDEAL_D = 350.0    # peacetime ideal 2-3 hop expansion staging distance from existing ImpBase(s)
DEPLOY_PEACE_MAX_D = 600.0      # peacetime hard max distance from existing ImpBase(s) (never split empire across map)
DEPLOY_PEACE_ENEMY_MIN = 260.0  # peacetime hard min distance from any enemy active Main Base (avoid vproact bait)
DEPLOY_OWN_PEN = 2500.0         # score penalty in BOTH modes for razing an own village (neutral always beats own; safe own still beats <180u enemy-gun zone)
DEPLOY_OWN_MIN_D = 260.0        # hard min distance from any existing own Main Base to raze an owned village
DEPLOY_OWN_MAX_BLD = 2          # hard-skip razing an owned village that already has >= 2 buildings
DEPLOY_OWN_KEEP_BLDS = ('Refinery', 'MilitaryBase', 'Airfield', 'SpacingGuildBranch')
DEPLOY_RING_VIL = 120.0         # 1-hop neutral/owned neighbor village bonus (+3W, -10% cost, +1 quirk stack, +10 Sol/d)
DEPLOY_RING_OWN_BONUS = 60.0    # extra 1-hop bonus when neighbor village is already owned by Corrino (immediate passive payoff)
DEPLOY_RING_NEU_BONUS = 150.0   # extra 1-hop bonus per non-overlapping neutral neighbor village (fresh Corrino ring)
DEPLOY_RING_HUB_MIN = 2         # >= 2 non-overlapping neutral 1-hop neighbors qualifies for fresh mid-map hub bonus
DEPLOY_RING_HUB_BONUS = 400.0   # hub bonus for sites opening >= DEPLOY_RING_HUB_MIN fresh neutral 1-hop neighbors
DEPLOY_ZERO_NEU_PEN = 500.0     # econ_sc penalty when a candidate yields 0 non-overlapping neutral 1-hop neighbors
DEPLOY_RING_SPICE = 180.0       # 1-hop neighbor Spice bonus (3x Harvester quirk stacking)
DEPLOY_RING_SPEC = 140.0        # 1-hop neighbor Special Region bonus (protects & doubles adjacent special region)
DEPLOY_RING_ECON = 100.0        # 1-hop neighbor PreciousMetals or Solari/Econ quirk bonus
DEPLOY_TRIES = 8                # max candidate villages tried per tick if placement returns null
DEPLOY_SITE_RETRY = 30.0        # give lower-ranked sites a turn after placement or site-specific ability failures
SOL_QUIRK_IDS = (
    'Merchants', 'DataBrokers', 'SupplyChains', 'WaterTraders', 'GlassSculptors',
    'IngeniousMind', 'HardWorkers', 'Versatile', 'DesertMiners', 'WellDiggers',
)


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


def _new_quirk_map(fb, b, cx, one_f):
    """Build a StringMap containing SOL_QUIRK_IDS -> 1.0 for O(1) villageTraits lookup."""
    qm, qv = fb.reg(cx.t('haxe.ds.StringMap')), fb.reg(cx.t('void'))
    fb.op('New', dst=qm)
    fb.op('Call1', dst=qv, fun=cx.fn('haxe.ds.$StringMap.__constructor__').findex.value, arg0=qm)
    qset, qone = cx.fn('haxe.ds.StringMap.set').findex.value, fb.dyn(one_f)
    for qid in SOL_QUIRK_IDS:
        fb.op('Call3', dst=qv, fun=qset, arg0=qm, arg1=fb.string(qid), arg2=qone)
    return qm


def _min_mb_dist(fb, b, fac, my_mbs, st_e, mb_e, mi, md, out_d, big_d, zero):
    """Store distance from `st_e` to `fac`'s nearest ImpBase (fallback `get_mainBase`) in `out_d`."""
    lp, fb_lbl, ok = _uid('mbl'), _uid('mbf'), _uid('mbk')
    fb.op('Mov', dst=out_d, src=big_d)
    fb.op('JNull', reg=my_mbs, offset=fb_lbl)
    fb.op('Mov', dst=mi, src=b.const('i32', 0))
    b.loop_head(lp)
    fb.op('JSGte', a=mi, b=b.field(my_mbs, 'length'), offset=fb_lbl)
    mbd = b.call('hl.types.ArrayObj.getDyn', my_mbs, mi)
    fb.op('Incr', dst=mi)
    mb = b.as_a(mbd, 'ent.Structure', lp)
    fb.op('Mov', dst=mb_e, src=mb)
    fb.op('Mov', dst=md, src=b.call('ent.Entity.getDistTo', st_e, mb_e))
    fb.op('JSGte', a=md, b=out_d, offset=lp)
    fb.op('Mov', dst=out_d, src=md)
    fb.op('JAlways', offset=lp)
    fb.label(fb_lbl)
    fb.op('JSLt', a=out_d, b=big_d, offset=ok)
    fb.op('Mov', dst=out_d, src=zero)
    mb0 = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb0, offset=ok)
    fb.op('Mov', dst=mb_e, src=mb0)
    fb.op('Mov', dst=out_d, src=b.call('ent.Entity.getDistTo', st_e, mb_e))
    fb.label(ok)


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


def _check_fwd(fb, b, cx, fac, tgt_mb=None):
    """i32 register: 1 when `fac` has an active level-2 base-kill target (`bkv >= 2` with living `vtgt` main base),
    else 0. If `tgt_mb` (`ent.Entity` register) is given, stores the target's main base there when returning 1."""
    u = _uid('cfwd')
    fwd = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fwd, src=b.const('i32', 0))
    bkv_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=bkv_v, offset=u)
    bkv_f = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=bkv_f, src=bkv_v)
    fb.op('JSLt', a=bkv_f, b=b.const('f64', 2), offset=u)
    vt_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=vt_v, offset=u)
    vf = b.as_a(vt_v, 'ent.Faction', u)
    vmb = b.call('ent.Faction.get_mainBase', vf)
    fb.op('JNull', reg=vmb, offset=u)
    if tgt_mb is not None:
        fb.op('Mov', dst=tgt_mb, src=vmb)
    fb.op('Mov', dst=fwd, src=b.const('i32', 1))
    fb.label(u)
    return fwd


def _pick_threat_mb(fb, b, cx, fac, st_g, facs, tgt_mb):
    """Set `tgt_mb` to the highest-threat living rival's Main Base (public Hegemony + CHOAM share + at-war bonus)
    so peacetime `econ_sc` biases connected 1-hop ring hubs toward the leading rival / contested mid-map."""
    u = _uid('ptm')
    done, lp, mkt_dn, no_ch, no_w = u + 'd', u + 'l', u + 'm', u + 'c', u + 'w'
    fb.op('JNull', reg=facs, offset=done)
    f64, i32 = cx.t('f64'), cx.t('i32')
    mkt = b.field(st_g, 'choamMarket')
    mkt_open = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=mkt_open, value=False)
    fb.op('JNull', reg=mkt, offset=mkt_dn)
    fb.op('Mov', dst=mkt_open, src=b.call('logic.state.ChoamMarket.isMarketOpen', mkt))
    fb.label(mkt_dn)
    best_t, cur_t, ch_t = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('Neg', dst=best_t, src=b.const('f64', 1.0))
    fb.op('Mov', dst=cur_t, src=b.const('f64', 0))
    fb.op('Mov', dst=ch_t, src=b.const('f64', 0))
    bi = fb.reg(i32)
    fb.op('Mov', dst=bi, src=b.const('i32', 0))
    b.loop_head(lp)
    fb.op('JSGte', a=bi, b=b.field(facs, 'length'), offset=done)
    rf = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, bi), 'ent.Faction')
    fb.op('Incr', dst=bi)
    fb.op('JNull', reg=rf, offset=lp)
    fb.op('JEq', a=rf, b=fac, offset=lp)
    rmb = b.call('ent.Faction.get_mainBase', rf)
    fb.op('JNull', reg=rmb, offset=lp)
    fb.op('Mov', dst=cur_t, src=b.call('ent.Faction.getResource', rf, b.const('i32', RES_HEGEMONY)))
    fb.op('JFalse', cond=mkt_open, offset=no_ch)
    fb.op('Mul', dst=ch_t, a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, rf),
          b=b.const('f64', DEPLOY_THREAT_CHOAM_W))
    fb.op('Add', dst=cur_t, a=cur_t, b=ch_t)
    fb.label(no_ch)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st_g, fac, rf), offset=no_w)
    fb.op('Add', dst=cur_t, a=cur_t, b=b.const('f64', DEPLOY_THREAT_WAR_W))
    fb.label(no_w)
    fb.op('JSLte', a=cur_t, b=best_t, offset=lp)
    fb.op('Mov', dst=best_t, src=cur_t)
    fb.op('Mov', dst=tgt_mb, src=rmb)
    fb.op('JAlways', offset=lp)
    fb.label(done)


def _reject_hot_tile(fb, b, cx, fac, st_g, st, st_e, own, armies, ai, en_cnt, hot):
    """Jump to `hot` when candidate village `st` is known to be fighting (including sieges and occupations)
    or has `>= DEPLOY_OVERRUN_MIN` visible at-war hostile combat armies within `DEPLOY_OVERRUN_R` (FoW-safe)."""
    u = _uid('rht')
    sg_ok, ov_lp, ov_ok = u + 'so', u + 'ol', u + 'oo'
    # Structure.isFighting includes our own siege, occupation and ordinary combat. Only query known sites.
    fb.op('JEq', a=own, b=fac, offset=u + 'known')
    fb.op('JTrue', cond=b.call('ent.Entity.isVisibleForFaction', st_e, fac), offset=u + 'known')
    sg = b.field(st, 'siege')
    fb.op('JNull', reg=sg, offset=sg_ok)
    fb.op('JNotEq', a=b.field(sg, 'besiegingFaction'), b=fac, offset=sg_ok)
    fb.label(u + 'known')
    fb.op('JTrue', cond=b.call('ent.Structure.isFighting', st), offset=hot)
    fb.label(sg_ok)
    fb.op('JNull', reg=armies, offset=ov_ok)
    fb.op('Mov', dst=en_cnt, src=b.const('i32', 0))
    ea = _army_loop(fb, b, armies, b.field(armies, 'length'), ai, ov_lp, ov_ok)
    fb.op('JNotNull', reg=b.field(ea, 'harvestComponent'), offset=ov_lp)
    eo = b.call('ent.Entity.get_owner', ea)
    fb.op('JNull', reg=eo, offset=ov_lp)
    fb.op('JEq', a=eo, b=fac, offset=ov_lp)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ea, fac), offset=ov_lp)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', st_e, ea), b=b.const('f64', DEPLOY_OVERRUN_R), offset=ov_lp)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st_g, fac, eo), offset=ov_lp)
    fb.op('Incr', dst=en_cnt)
    fb.op('JSGte', a=en_cnt, b=b.const('i32', DEPLOY_OVERRUN_MIN), offset=hot)
    fb.op('JAlways', offset=ov_lp)
    fb.label(ov_ok)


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
    1. Non-`SPICE_ANY` factions must already own `>= DEPLOY_AU_FOLLOW_MIN_SPICE` (2) Spice villages (never starve Spice #2).
    2. `sol >= deploy_sol_cost - DEPLOY_AU_FOLLOW_SOL_LEAD` (Base #2 is ~100-200s away, not 2,000s away at sol=1200)."""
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


def _reject_dev_own(fb, b, cx, st, own, fac, own_d, gk, gkn, ku, dc, dc_nstr, dc_ndist, skip):
    """Jump to `skip` when `st` is owned by `fac` (`own == fac`) and is too close to an existing own Main Base
    (`< DEPLOY_OWN_MIN_D` 260u), has `>= DEPLOY_OWN_MAX_BLD` (2) buildings, or holds any key building in
    `DEPLOY_OWN_KEEP_BLDS` (`Refinery`, `MilitaryBase`, `Airfield`, `SpacingGuildBranch`)."""
    u = _uid('rdo')
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    fb.op('JNotEq', a=own, b=fac, offset=u + 'ok')
    fb.op('JSLt', a=own_d, b=b.const('f64', DEPLOY_OWN_MIN_D), offset=skip)
    bcnt, bi = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=bcnt, src=zi)
    fb.op('Mov', dst=bi, src=zi)
    bde = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=bde)
    bp = b.field(st, 'buildings')
    fb.op('JNull', reg=bp, offset=u + 'up')
    barr = b.cast(b.field(bp, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=barr, offset=u + 'up')
    b.loop_head(u + 'bl')
    fb.op('JSGte', a=bi, b=b.field(barr, 'length'), offset=u + 'up')
    bd = b.cast(b.call('hl.types.ArrayObj.getDyn', barr, bi), 'ent.BaseBuilding')
    fb.op('Incr', dst=bi)
    fb.op('JNull', reg=bd, offset=u + 'bl')
    fb.op('Mov', dst=bde, src=bd)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', bde), offset=u + 'bl')
    fb.op('Incr', dst=bcnt)
    fb.op('JSGte', a=bcnt, b=b.const('i32', DEPLOY_OWN_MAX_BLD), offset=skip)
    bk = b.field(bd, 'kind')
    fb.op('JNull', reg=bk, offset=u + 'bl')
    for kname in DEPLOY_OWN_KEEP_BLDS:
        fb.op('JEq', a=b.call('String.__compare', bk, fb.dyn(fb.string(kname))), b=zi, offset=skip)
    fb.op('JAlways', offset=u + 'bl')
    fb.label(u + 'up')
    up = b.field(st, 'upgrades')
    fb.op('JNull', reg=up, offset=u + 'ok')
    for kname in DEPLOY_OWN_KEEP_BLDS:
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[up, fb.string(kname)] + gkn)
        fb.op('JNotNull', reg=ku, offset=skip)
    ucnt, ud = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=ucnt, src=zi)
    fb.op('Mov', dst=ud, src=zi)
    for dname in ('Economy', 'Statecraft', 'Military'):
        fb.op('Call4', dst=ud, fun=dc.findex.value, arg0=up, arg1=fb.string(dname), arg2=dc_nstr, arg3=dc_ndist)
        fb.op('Add', dst=ucnt, a=ucnt, b=ud)
    fb.op('JSGte', a=ucnt, b=b.const('i32', DEPLOY_OWN_MAX_BLD), offset=skip)
    fb.label(u + 'ok')


def build_deploybase_res(cx, helpers, new_ids):
    """Wrap `AIController.reserveResources` calls inside `ResourceManager.dailyUpdate` with hysteresis (`dbres`):
    start reserving once `sol >= DEPLOY_RES_SOL (1200)`, living combat armies `>= DEPLOY_RES_MIN_ARMIES (6)`, and
    `sol_net >= DEPLOY_RES_PEACE_NET (40)` (`DEPLOY_RES_FWD_NET (25)` when `fwd == 1`); once active, cancel
    (`removeReservedResources`) if `sol < DEPLOY_RES_DROP_SOL (600)`, armies `< DEPLOY_RES_DROP_ARMIES (4)`,
    `own_base_siege`, or `sol_net` collapses while still saving (`< DEPLOY_BASE_COST`). While active, pass `Null`
    for `arg5` (timer) so the full `3000` Solari is reserved immediately instead of ramping over 30 days (`900s`)."""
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
    fwd = _check_fwd(fb, b, cx, fac)
    arr, alen = _my_armies(fb, b, fac, 'end')  # null-safe if fac.armies is absent
    cnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    i = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, arr, alen, i, 'arm_lp', 'arm_done', transported=True)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='arm_lp')
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset='arm_lp')
    fb.label('arm_done')
    dbm = _global_map(fb, b, cx, DEPLOY_RES_MAP)
    act = b.call('haxe.ds.ObjectMap.get', dbm, fb.dyn(fac))
    # own_base_siege cancels Base #2 saving immediately (guarded null-safe on $Game.inst.state for minimal fixtures)
    gs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    fb.op('JNull', reg=gs, offset='siege_ok')
    gi = b.field(gs, 'inst')
    fb.op('JNull', reg=gi, offset='siege_ok')
    fb.op('JNull', reg=b.field(gi, 'state'), offset='siege_ok')
    bks.own_base_siege(fb, b, cx, fac, 'suppress')
    fb.label('siege_ok')
    req_net = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=req_net, src=b.const('f64', 0))
    fb.op('JNotNull', reg=act, offset='active')
    fb.op('JSLt', a=sol, b=b.const('f64', DEPLOY_RES_SOL), offset='suppress')
    fb.op('JSLt', a=cnt, b=b.const('i32', DEPLOY_RES_MIN_ARMIES), offset='suppress')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_RES_PEACE_NET))
    fb.op('JEq', a=fwd, b=b.const('i32', 0), offset='act_net_chk')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_RES_FWD_NET))
    fb.label('act_net_chk')
    fb.op('JSLt', a=sol_net, b=req_net, offset='suppress')
    b.call('haxe.ds.ObjectMap.set', dbm, fb.dyn(fac), fb.dyn(b.const('f64', 1)))
    fb.op('JAlways', offset='keep_res')
    fb.label('active')
    fb.op('JSLt', a=sol, b=b.const('f64', DEPLOY_RES_DROP_SOL), offset='suppress')
    fb.op('JSLt', a=cnt, b=b.const('i32', DEPLOY_RES_DROP_ARMIES), offset='suppress')
    fb.op('JSGte', a=sol, b=b.const('f64', DEPLOY_BASE_COST), offset='keep_res')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_RES_DROP_PEACE_NET))
    fb.op('JEq', a=fwd, b=b.const('i32', 0), offset='drop_net_chk')
    fb.op('Mov', dst=req_net, src=b.const('f64', DEPLOY_RES_DROP_FWD_NET))
    fb.label('drop_net_chk')
    fb.op('JSLt', a=sol_net, b=req_net, offset='suppress')
    fb.label('keep_res')
    fb.op('Null', dst=t_arg)
    fb.op('JNull', reg=2, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Authority'))), b=b.const('i32', 0), offset='end')
    _can_lock_au_follow(fb, b, cx, fac, sol, dt_t, dt_struct_idx, 'clr_au_f')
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


def build_deploybase_exec(cx, helpers, new_ids):
    """Wrap `AIController.checkMainBaseDeployment` (in `AIController.regularUpdate`): reliably deploy Corrino's
    2nd/3rd `ImpBase` once `au >= DEPLOY_AU`, not `own_base_siege`, and economic solvency holds (mode-aware Solari
    cushion + peacetime `sol_net >= 25` + `bckrs` kit protection + pending Annex Authority), preferring a forward
    staging village near `vtgt`'s Main Base when `bkv >= 2` or a connected, enemy-capital-safe, overrun-safe 1-hop
    ring hub (`180..600u`, ideal `~350u`, biased toward the leading rival / contested mid-map) in peacetime."""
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
    ent_f = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ent_f, src=fac)
    ek = fb.reg(et)
    fb.op('MakeEnum', dst=ek, construct=k_ab, args=[fb.string(DEPLOY_ABILITY)])
    fb.op('JFalse', cond=b.call('ent.Entity.hasUnlocked', ent_f, ek), offset='end')
    fb.op('JSLt', a=b.call('ent.Faction.countAllMainBases', fac),
          b=b.call('ent.Faction.get_mainBaseMax', fac), offset='mb_need')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, DEPLOY_RES_MAP), fb.dyn(fac))
    _clear_au_follow(fb, b, cx, 0, err_t, err_man_idx)
    fb.op('JAlways', offset='end')
    fb.label('mb_need')
    au = b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))
    fb.op('JSLt', a=au, b=b.const('f64', DEPLOY_AU), offset='end')

    # Active base-kill target (bkv >= 2 with living vtgt main base) -> forward staging mode
    zero = b.const('f64', 0)
    tgt_mb = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=tgt_mb)
    fwd = _check_fwd(fb, b, cx, fac, tgt_mb=tgt_mb)

    # Null-safe State read (used for own_base_siege, bckrt freshness, village scan, and enemy proximity)
    st_g = fb.reg(cx.t('logic.state.State'))
    fb.op('Null', dst=st_g)
    gs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    fb.op('JNull', reg=gs, offset='st_ok')
    gi = b.field(gs, 'inst')
    fb.op('JNull', reg=gi, offset='st_ok')
    fb.op('Mov', dst=st_g, src=b.field(gi, 'state'))
    fb.op('JNull', reg=st_g, offset='st_ok')
    bks.own_base_siege(fb, b, cx, fac, 'defer_dep')
    fb.label('st_ok')

    # Economic solvency guard:
    # - fwd == 0 (peacetime): require sol_net >= 25 AND (sol >= cost + 400 OR (sol >= cost + 250 AND sol_net >= 55))
    # - fwd == 1 (active base-kill campaign): require sol >= cost + 250 (keeps shuttles & immediate upkeep funded)
    # - Both modes: if MDefenseSabotage kit Solari reserve (`bckrs` / `bckrt`) is fresh, keep sol >= cost + bckrs + 20.
    sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    sol_net = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI))
    cost = _deploy_sol_cost(fb, b, cx, fac, dt_t, dt_struct_idx)
    req_sol, krs, kreq = (fb.reg(f64) for _ in range(3))
    for _r in (req_sol, krs, kreq):
        fb.op('Mov', dst=_r, src=zero)
    fb.op('JNotEq', a=fwd, b=b.const('i32', 0), offset='sol_fwd')
    fb.op('JSLt', a=sol_net, b=b.const('f64', DEPLOY_PEACE_MIN_NET), offset='defer_dep')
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

    # Defer DeployMainBase while an active Action-phase Annex order still owes its Authority cost
    # (spending 100 Au right as militia dies starves the Annex into `astall why=idle`).
    ao = b.field(0, 'aiOrders')
    fb.op('JNull', reg=ao, offset='annex_ok')
    ords = b.field(ao, 'orders')
    fb.op('JNull', reg=ords, offset='annex_ok')
    pend_au = fb.reg(f64)
    fb.op('Mov', dst=pend_au, src=zero)
    oi, oix = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=oi, src=b.const('i32', 0))
    b.loop_head('ao_lp')
    fb.op('JSGte', a=oi, b=b.field(ords, 'length'), offset='ao_done')
    ao_o = b.cast(b.call('hl.types.ArrayObj.getDyn', ords, oi), 'logic.ai.AIOrder')
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=ao_o, offset='ao_lp')
    fb.op('JNotEq', a=b.field(ao_o, 'phase'), b=b.const('i32', ACTION), offset='ao_lp')
    fb.op('EnumIndex', dst=oix, value=b.field(ao_o, 'type'))
    fb.op('JNotEq', a=oix, b=b.const('i32', MILITARY), offset='ao_lp')
    ao_sa = b.cast(fb.get(ao_o, 'siegeAction'), 'String')
    fb.op('JNull', reg=ao_sa, offset='ao_lp')
    fb.op('JNotEq', a=b.call('String.__compare', ao_sa, fb.dyn(fb.string('Annex'))),
          b=b.const('i32', 0), offset='ao_lp')
    ao_t = b.call('logic.ai.AIOrder.getTarget', ao_o)
    fb.op('JNull', reg=ao_t, offset='ao_lp')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', ao_t), b=fac, offset='ao_lp')
    ao_s = b.as_a(ao_t, 'ent.Structure', 'ao_lp')
    ao_sg = b.field(ao_s, 'siege')
    fb.op('JNull', reg=ao_sg, offset='ao_lp')
    _occupation_matches(fb, b, fac, ao_sg, ao_sa, 'ao_owe')
    fb.op('JAlways', offset='ao_lp')
    fb.label('ao_owe')
    fb.op('Add', dst=pend_au, a=pend_au, b=_annex_cost(fb, b, cx, ao_s, fac))
    fb.op('JAlways', offset='ao_lp')
    fb.label('ao_done')
    fb.op('JSLte', a=pend_au, b=zero, offset='annex_ok')
    fb.op('Add', dst=pend_au, a=pend_au, b=b.const('f64', DEPLOY_AU))
    fb.op('JSGte', a=au, b=pend_au, offset='annex_ok')
    fb.op('JAlways', offset='defer_dep')
    fb.label('annex_ok')

    fb.op('JNull', reg=st_g, offset='end')
    my_mbs = b.call('ent.Faction.getAllMainBases', fac)
    vl = b.field(st_g, 'villages')
    fb.op('JNull', reg=vl, offset='end')
    facs = b.cast(fb.get(st_g, 'factions', 'array'), 'hl.types.ArrayObj')
    armies = b.field(st_g, 'armies')

    # Peacetime (fwd == 0) threat-hub bias: do NOT defer Base #2 when a rival booms; instead bias our connected
    # 1-hop ring hub toward the highest-threat living rival (public Hegemony + CHOAM + at-war) so Base #2 both
    # accelerates Corrino's double-building economy and projects a forward rally/shuttle hub onto contested mid-map.
    fb.op('JNotEq', a=fwd, b=b.const('i32', 0), offset='threat_ok')
    _pick_threat_mb(fb, b, cx, fac, st_g, facs, tgt_mb)
    fb.label('threat_ok')

    tried = _new_array(fb, b, cx)
    rejected = _fac_map(fb, b, cx, 'dbreject', fac)
    now = b.field(st_g, 'time')
    tries = fb.reg(i32)
    fb.op('Mov', dst=tries, src=b.const('i32', 0))
    big_d = b.const('f64', 1 << 30)
    neg_inf = fb.reg(f64)
    fb.op('Neg', dst=neg_inf, src=big_d)
    best = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=best)
    best_sc, best_d, sc, dd, md, ed, own_d = (fb.reg(f64) for _ in range(7))
    for _r in (best_sc, best_d, sc, dd, md, ed, own_d):
        fb.op('Mov', dst=_r, src=zero)
    vi, mi, fi, fmi, ni, qi, eri, neu_nb, nb_h = (fb.reg(i32) for _ in range(9))
    for _r in (vi, mi, fi, fmi, ni, qi, neu_nb, nb_h):
        fb.op('Mov', dst=_r, src=b.const('i32', 0))
    fb.op('Mov', dst=eri, src=b.const('i32', -1))
    st_e, mb_e, nv_e = (fb.reg(cx.t('ent.Entity')) for _ in range(3))
    for _r in (st_e, mb_e, nv_e):
        fb.op('Null', dst=_r)
    qmap = _new_quirk_map(fb, b, cx, b.const('f64', 1.0))
    fwd_bias = _ratio(fb, b, DEPLOY_FWD_OWN_BIAS)
    fb_bias = _ratio(fb, b, DEPLOY_FB_TGT_BIAS)

    b.loop_head('try_lp')
    fb.op('JSLt', a=tries, b=b.const('i32', DEPLOY_TRIES), offset='try_go')
    fb.op('JSGte', a=eri, b=b.const('i32', 0), offset='defer_dep')
    fb.op('JAlways', offset='no_cand')
    fb.label('try_go')
    fb.op('Incr', dst=tries)
    b.loop_head('scan_vl')
    fb.op('Null', dst=best)
    fb.op('Mov', dst=best_sc, src=neg_inf)
    fb.op('Mov', dst=best_d, src=zero)
    fb.op('Mov', dst=vi, src=b.const('i32', 0))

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

    # Hard spacing floor in BOTH modes: never drop Base #2/#3 < DEPLOY_PEACE_MIN_D (180u) from an own ImpBase
    _min_mb_dist(fb, b, fac, my_mbs, st_e, mb_e, mi, md, own_d, big_d, zero)
    fb.op('JSLt', a=own_d, b=b.const('f64', DEPLOY_PEACE_MIN_D), offset='vil_lp')
    # Hard-skip razing developed own villages (>= 2 buildings, key military/econ/wonder) or own villages < 260u from Base #1
    _reject_dev_own(fb, b, cx, st, own, fac, own_d, gk, gkn, ku, dc, dc_nstr, dc_ndist, 'vil_lp')
    # Hard safety filter in BOTH modes: never drop into an active enemy siege or hostile-overrun tile (FoW-safe)
    _reject_hot_tile(fb, b, cx, fac, st_g, st, st_e, own, armies, fmi, fi, 'vil_lp')

    fb.op('JNotEq', a=fwd, b=b.const('i32', 1), offset='econ_sc')
    fb.op('JNull', reg=tgt_mb, offset='econ_sc')
    fb.op('Mov', dst=dd, src=b.call('ent.Entity.getDistTo', st_e, tgt_mb))
    # Preferred forward pass <= DEPLOY_FWD_MAX (400u, inside gfar assault reach); if empty, vil_done falls back to econ_sc (fwd = 2)
    fb.op('JSGt', a=dd, b=b.const('f64', DEPLOY_FWD_MAX), offset='vil_lp')
    fb.op('JSGte', a=dd, b=b.const('f64', DEPLOY_FWD_MIN), offset='fwd_hi')
    fb.op('Sub', dst=sc, a=b.const('f64', DEPLOY_FWD_MIN), b=dd)
    fb.op('Sub', dst=sc, a=b.const('f64', 1000), b=sc)
    fb.op('JAlways', offset='fwd_own')
    fb.label('fwd_hi')
    fb.op('JSGt', a=dd, b=b.const('f64', DEPLOY_FWD_IDEAL), offset='fwd_far')
    fb.op('Sub', dst=sc, a=b.const('f64', 10000), b=dd)
    fb.op('JAlways', offset='fwd_own')
    fb.label('fwd_far')
    fb.op('Sub', dst=sc, a=b.const('f64', 9600), b=dd)
    fb.label('fwd_own')
    # Clamped near-side bias: only penalize cross-map distance past DEPLOY_FWD_OWN_CLAMP (220u), never pull toward Base #1
    fb.op('JSLte', a=own_d, b=b.const('f64', DEPLOY_FWD_OWN_CLAMP), offset='own_pen')
    fb.op('Sub', dst=md, a=own_d, b=b.const('f64', DEPLOY_FWD_OWN_CLAMP))
    fb.op('Mul', dst=md, a=md, b=fwd_bias)
    fb.op('Sub', dst=sc, a=sc, b=md)
    fb.op('JAlways', offset='own_pen')

    fb.label('econ_sc')
    fb.op('Mov', dst=dd, src=own_d)
    # Connected expansion sanity: never split empire > 600u across map or drop < 260u from an enemy Main Base
    fb.op('JSGt', a=dd, b=b.const('f64', DEPLOY_PEACE_MAX_D), offset='vil_lp')
    fb.op('JNull', reg=facs, offset='ef_done')
    fb.op('Mov', dst=fi, src=b.const('i32', 0))
    b.loop_head('ef_lp')
    fb.op('JSGte', a=fi, b=b.field(facs, 'length'), offset='ef_done')
    of = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction')
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=of, offset='ef_lp')
    fb.op('JEq', a=of, b=fac, offset='ef_lp')
    ombs = b.field(of, 'mainBases')
    fb.op('JNull', reg=ombs, offset='ef_lp')
    fb.op('Mov', dst=fmi, src=b.const('i32', 0))
    b.loop_head('emb_lp')
    fb.op('JSGte', a=fmi, b=b.field(ombs, 'length'), offset='ef_lp')
    omb = b.cast(b.call('hl.types.ArrayObj.getDyn', ombs, fmi), 'ent.Structure')
    fb.op('Incr', dst=fmi)
    fb.op('JNull', reg=omb, offset='emb_lp')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', omb), offset='emb_lp')
    fb.op('Mov', dst=mb_e, src=omb)
    fb.op('Mov', dst=ed, src=b.call('ent.Entity.getDistTo', st_e, mb_e))
    fb.op('JSLt', a=ed, b=b.const('f64', DEPLOY_PEACE_ENEMY_MIN), offset='vil_lp')
    fb.op('JAlways', offset='emb_lp')
    fb.label('ef_done')
    # Tent score peaking at DEPLOY_PEACE_IDEAL_D (350u): 1000 - |dd - 350|
    fb.op('Sub', dst=sc, a=dd, b=b.const('f64', DEPLOY_PEACE_IDEAL_D))
    fb.op('JSGte', a=sc, b=zero, offset='abs_ok')
    fb.op('Neg', dst=sc, src=sc)
    fb.label('abs_ok')
    fb.op('Sub', dst=sc, a=b.const('f64', 1000.0), b=sc)
    # Bias gently toward tgt_mb (vtgt on fwd == 2 fallback, or highest-threat living rival in peacetime)
    fb.op('JNull', reg=tgt_mb, offset='ring_sc')
    fb.op('Mov', dst=md, src=b.call('ent.Entity.getDistTo', st_e, tgt_mb))
    fb.op('Mul', dst=md, a=md, b=fb_bias)
    fb.op('Sub', dst=sc, a=sc, b=md)
    fb.label('ring_sc')
    # 1-hop neighbor ring economic scoring: skip zones already 1-hop from an existing own Main Base (no overlap),
    # and strongly reward fresh neutral 1-hop neighbors / >= 2-neutral mid-map hubs over 0-neutral dead ends.
    fb.op('Mov', dst=neu_nb, src=b.const('i32', 0))
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset='nb_done')
    fb.op('Mov', dst=ni, src=b.const('i32', 0))
    b.loop_head('nb_lp')
    fb.op('JSGte', a=ni, b=b.field(nb, 'length'), offset='nb_done')
    nzd = b.call('hl.types.ArrayObj.getDyn', nb, ni)
    fb.op('Incr', dst=ni)
    nz = b.as_a(nzd, 'ent.Zone', 'nb_lp')
    nv = b.call('ent.Zone.getVillage', nz)
    fb.op('JNull', reg=nv, offset='nb_lp')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', nv), offset='nb_lp')
    fb.op('Call3', dst=nb_h, fun=gdb.findex.value, arg0=nz, arg1=fac, arg2=gnull)
    fb.op('JEq', a=nb_h, b=b.const('i32', 1), offset='nb_lp')
    fb.op('Mov', dst=nv_e, src=nv)
    nvo = b.call('ent.Entity.get_owner', nv_e)
    fb.op('JNull', reg=nvo, offset='nb_neu')
    fb.op('JNotEq', a=nvo, b=fac, offset='nb_lp')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', DEPLOY_RING_OWN_BONUS))
    fb.op('JAlways', offset='nb_own_ok')
    fb.label('nb_neu')
    fb.op('Incr', dst=neu_nb)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', DEPLOY_RING_NEU_BONUS))
    fb.label('nb_own_ok')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', DEPLOY_RING_VIL))
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', nz), offset='nb_nsp')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', DEPLOY_RING_SPICE))
    fb.label('nb_nsp')
    fb.op('JFalse', cond=b.call('ent.Zone.isInteresting', nz), offset='nb_nspec')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', DEPLOY_RING_SPEC))
    fb.label('nb_nspec')
    # +100 if neighbor zone has PreciousMetals (FoW-safe) OR reconned neighbor village has a Solari/Econ quirk
    _has_fac_trait(fb, b, cx, nz, fac, 'PreciousMetals', 'nb_ec_y')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', nv, fac), offset='nb_lp')
    vta = b.cast(fb.get(nv, 'villageTraits', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=vta, offset='nb_lp')
    fb.op('Mov', dst=qi, src=b.const('i32', 0))
    b.loop_head('nb_qk_lp')
    fb.op('JSGte', a=qi, b=b.field(vta, 'length'), offset='nb_lp')
    qel = b.call('hl.types.ArrayObj.getDyn', vta, qi)
    fb.op('Incr', dst=qi)
    fb.op('JNull', reg=qel, offset='nb_qk_lp')
    fb.op('JNull', reg=b.call('haxe.ds.StringMap.get', qmap, b.cast(qel, 'String')), offset='nb_qk_lp')
    fb.label('nb_ec_y')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', DEPLOY_RING_ECON))
    fb.op('JAlways', offset='nb_lp')

    fb.label('nb_done')
    fb.op('JSLt', a=neu_nb, b=b.const('i32', DEPLOY_RING_HUB_MIN), offset='nb_no_hub')
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', DEPLOY_RING_HUB_BONUS))
    fb.op('JAlways', offset='own_pen')
    fb.label('nb_no_hub')
    fb.op('JNotEq', a=neu_nb, b=b.const('i32', 0), offset='own_pen')
    fb.op('Sub', dst=sc, a=sc, b=b.const('f64', DEPLOY_ZERO_NEU_PEN))

    fb.label('own_pen')
    # Shared own-village penalty in BOTH modes: neutral villages always beat razing a developed Corrino village
    fb.op('JNotEq', a=own, b=fac, offset='sc_cmp')
    fb.op('Sub', dst=sc, a=sc, b=b.const('f64', DEPLOY_OWN_PEN))

    fb.label('sc_cmp')
    fb.op('JSLte', a=sc, b=best_sc, offset='vil_lp')
    fb.op('Mov', dst=best, src=st)
    fb.op('Mov', dst=best_sc, src=sc)
    fb.op('Mov', dst=best_d, src=dd)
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
    # Release the priority-4 hold once for this synchronous batch of priority-3 attempts.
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
    # Remember only site failures, never penalize a village for faction-wide resource shortages.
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
        ('f', fb.get(fac, 'kind')), ('tgt', best), ('fwd', fwd), ('d', best_d),
        ('sol', sol), ('soln', sol_net), ('cost', cost), ('au', au), ('r', eri),
    ])
    fb.op('JSLt', a=eri, b=b.const('i32', 0), offset='defer_dep')
    fb.op('JNotEq', a=eri, b=b.const('i32', succ_idx), offset='try_lp')
    fb.label('defer_dep')
    fb.op('Bool', dst=done_dep, value=True)

    fb.label('end')
    fb.end_try(guard)
    # Also restore on a trapped attempt. Never create a hold if this batch didn't remove one.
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
