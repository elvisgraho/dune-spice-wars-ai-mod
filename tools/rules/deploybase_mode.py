"""Dual-mode Imperial Base Drop decision & safety helpers (shared by `rules/deploybase.py`).

Decides between:
- `mode == 0`: **Mode A — Defensive Double-Base** (stacking 1-hop overlap ring near Base #1 for 3x quirk/Harvester/
  building economy and mutual defense).
- `mode == 1`: **Mode B — Aggressive Forward Siege** (forward staging base `<= 480u` from `tgt_mb` to project assault
  armies, shuttles, and airfields onto the enemy capital).

Provides `_min_mb_dist`, `_pick_threat_mb`, `_refresh_alive_elim`, `_pick_deploy_mode`, `_reject_hot_tile`, and
`_reject_dev_own` so `build_deploybase_res` and `build_deploybase_exec` share identical mode selection and safety
filters while keeping `rules/deploybase.py` well below the 1,300-line module cap."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks

RES_HEGEMONY = 7                  # resource sheet row of Hegemony (ent.Faction.getResource)
DEPLOY_THREAT_CHOAM_W = 30000.0   # public CHOAM ratio weight when picking highest-threat living rival (15% -> +4500)
DEPLOY_THREAT_WAR_W = 4000.0      # active war bonus when picking highest-threat living rival
DEPLOY_OVERRUN_R = 120.0          # radius around candidate village for hard-rejecting overrun tiles
DEPLOY_OVERRUN_MIN = 2            # visible at-war combat armies within 120u -> hard-reject in both modes
DEPLOY_WIDE_R = 200.0             # wider threat scan radius for Mode B anti-suicide check
DEPLOY_WIDE_HARD = 3              # >= 3 visible at-war combat armies within 200u -> hard-skip in Mode B
DEPLOY_WIDE_PEN_N = 2             # == 2 visible at-war combat armies within 200u -> -1500 score penalty in Mode B
DEPLOY_WIDE_PEN = 1500.0          # Mode B score penalty when exactly 2 visible hostile combat armies sit within 200u
DEPLOY_OWN_MIN_D = 260.0          # Mode B hard min distance from own Main Base to raze an owned village
DEPLOY_OWN_MAX_BLD = 2            # hard-skip razing an owned village with >= 2 buildings or upgrades
DEPLOY_OWN_KEEP_BLDS = ('Refinery', 'MilitaryBase', 'Airfield', 'SpacingGuildBranch')
DEPLOY_CLUSTER_MAX_D = 420.0      # dist(MB1, MB2) <= 420u -> Base #2 was clustered (Double-Base)
DEPLOY_FWD_COVER_D = 480.0        # Base #3 spread: skip Mode B if tgt_mb is already <= 480u from an existing own MB
DEPLOY_CHOAM_PEACE_SH = 0.30      # CHOAM share ratio qualifying as active peaceful Economy route when bkv == 0 and not at war
DEPLOY_RIVAL_CHOAM_SH = 0.28      # living rival CHOAM share ratio that yields Base #3 reservation/deployment
DEPLOY_RIVAL_CHOAM_D = 55.0       # days: living rival ROUTE_CHOAM horizon that yields Base #3 reservation/deployment
DEPLOY_RIVAL_CHOAM_EMERG_SH = 0.44  # living rival CHOAM share ratio that still suppresses Base #3 during active intervene
DEPLOY_RIVAL_CHOAM_EMERG_D = 12.0   # days: living rival ROUTE_CHOAM horizon that still suppresses Base #3 during active intervene
DEPLOY_ELIM_HOLD_S = 60.0         # post-elimination Base #3 Mode A hold (s) so bkill/victory can lock the next rival
DEPLOY_ELIM_MODEB_S = 30.0        # post-elimination Base #3 hold (s) even on Mode B while V_TGT is null/dead
DEPLOY_ELIM_LATE_T = 3000.0       # late-game timestamp floor for fallback post-elimination bkv == 0 hold
DEPLOY_ALIVE_MAP = 'dbalvn'       # global ObjectMap: state -> last observed count of living factions
DEPLOY_ALIVE_T_MAP = 'dbalvt'     # global ObjectMap: state -> game time when dbalvn was last refreshed
DEPLOY_ALIVE_FRESH_S = 15.0       # only stamp dbelmt on an alive-count drop if dbalvn was refreshed within 15s
DEPLOY_ELIM_T_MAP = 'dbelmt'      # global ObjectMap: state -> game time when living faction count last dropped
DEPLOY_B3_HOLD_MAP = 'dbb3w'      # global ObjectMap: faction -> start time of post-elim bkv == 0 Base #3 hold window

SOL_QUIRK_IDS = (
    'Merchants', 'DataBrokers', 'SupplyChains', 'WaterTraders', 'GlassSculptors',
    'IngeniousMind', 'HardWorkers', 'Versatile', 'DesertMiners', 'WellDiggers',
)
DEF_QUIRK_IDS = (
    'Merchants', 'DataBrokers', 'SupplyChains', 'WaterTraders', 'GlassSculptors',
    'IngeniousMind', 'HardWorkers', 'Versatile', 'DesertMiners', 'WellDiggers',
    'IntersectingData', 'StrongNetwork', 'Scholarly', 'Industrious', 'Scientists',
    'SecretHolders', 'GoodHandymen', 'FormerSoldiers', 'Contacts', 'YouthfullEargerness',
)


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


def _pick_threat_mb(fb, b, cx, fac, st_g, facs, tgt_mb, tgt_fac=None):
    """Set `tgt_mb` (and `tgt_fac` if provided) to the highest-threat living rival's Main Base
    (public Hegemony + CHOAM share + active war bonus)."""
    u = _uid('ptm')
    done, lp, mkt_dn, no_ch, no_w = u + 'd', u + 'l', u + 'm', u + 'c', u + 'w'
    fb.op('JNull', reg=st_g, offset=done)
    fb.op('JNull', reg=facs, offset=done)
    f64, i32 = cx.t('f64'), cx.t('i32')
    mkt = b.field(st_g, 'choamMarket')
    mkt_open = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=mkt_open, value=False)
    fb.op('JNull', reg=mkt, offset=mkt_dn)
    fb.op('Mov', dst=mkt_open, src=b.call('logic.state.ChoamMarket.isMarketOpen', mkt))
    fb.label(mkt_dn)
    best_t, cur_t, ch_t = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('Neg', dst=best_t, src=b.const('f64', 1))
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
    if tgt_fac is not None:
        fb.op('Mov', dst=tgt_fac, src=rf)
    fb.op('JAlways', offset=lp)
    fb.label(done)


def _str_eq(fb, b, sreg, lit, yes):
    """Jump to `yes` when non-null String `sreg` equals `lit`."""
    no = _uid('seq')
    fb.op('JNull', reg=sreg, offset=no)
    fb.op('JEq', a=b.call('String.__compare', sreg, fb.dyn(fb.string(lit))), b=b.const('i32', 0), offset=yes)
    fb.label(no)


def _emit_choam_accel_b3_skip(fb, b, cx, fac, st_g, mb_cnt, skip_lbl):
    """Jump to `skip_lbl` to suppress Base #3+ (`mb_cnt >= 2`) Solari reservation and deployment when EITHER:
    (a) `fac` is accelerating (`V_RESP == 'accelerate'`) on a CHOAM win sprint (`ROUTE_NAME == 'choam'` or own
        `shareRatio >= 0.30`), OR
    (b) Economic victory is enabled and ANY living rival is in CHOAM block/emergency range (`shareRatio >= 0.28`
        or `ROUTE_CHOAM[rival] <= 55.0` days), freeing Solari (`sres`) for CHOAM blocking.
    Base #2 (`mb_cnt < 2`) is always unaffected."""
    u = _uid('cab3')
    zi = b.const('i32', 0)
    fb.op('JSLt', a=mb_cnt, b=b.const('i32', 2), offset=u + 'ok')
    fd = fb.dyn(fac)
    vr_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_RESP), fd)
    fb.op('JNull', reg=vr_v, offset=u + 'riv')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(vr_v, 'String'), fb.dyn(fb.string('accelerate'))),
          b=zi, offset=u + 'riv')
    rt_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_NAME), fd)
    fb.op('JNull', reg=rt_v, offset=u + 'sh')
    fb.op('JEq', a=b.call('String.__compare', b.cast(rt_v, 'String'), fb.dyn(fb.string('choam'))),
          b=zi, offset=skip_lbl)
    fb.label(u + 'sh')
    fb.op('JNull', reg=st_g, offset=u + 'ok')
    mkt0 = b.field(st_g, 'choamMarket')
    fb.op('JNull', reg=mkt0, offset=u + 'ok')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt0), offset=u + 'ok')
    fb.op('JSGte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt0, fac),
          b=_ratio(fb, b, DEPLOY_CHOAM_PEACE_SH), offset=skip_lbl)
    # Rival CHOAM emergency yield: release Base #3 Solari reserve so `choam.py` can fund `block` buys
    fb.label(u + 'riv')
    fb.op('JNull', reg=st_g, offset=u + 'ok')
    rr_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), fb.dyn(st_g))
    fb.op('JNull', reg=rr_v, offset=u + 'rmk')
    rr_i = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=rr_i, src=rr_v)
    fb.op('And', dst=rr_i, a=rr_i, b=b.const('i32', 2))
    fb.op('JEq', a=rr_i, b=zi, offset=u + 'ok')
    fb.label(u + 'rmk')
    mkt = b.field(st_g, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=u + 'ok')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset=u + 'ok')
    facs = b.cast(fb.get(st_g, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=u + 'ok')
    rcm = _global_map(fb, b, cx, bks.ROUTE_CHOAM)
    rsh_min = fb.reg(cx.t('f64'))
    rd_max = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rsh_min, src=_ratio(fb, b, DEPLOY_RIVAL_CHOAM_SH))
    fb.op('Mov', dst=rd_max, src=b.const('f64', DEPLOY_RIVAL_CHOAM_D))
    # Active `intervene` (Mode B siege campaign): only suppress Base #3 if a rival is in imminent CHOAM win emergency
    fb.op('JNull', reg=vr_v, offset=u + 'rth')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(vr_v, 'String'), fb.dyn(fb.string('intervene'))),
          b=zi, offset=u + 'rth')
    fb.op('Mov', dst=rsh_min, src=_ratio(fb, b, DEPLOY_RIVAL_CHOAM_EMERG_SH))
    fb.op('Mov', dst=rd_max, src=b.const('f64', DEPLOY_RIVAL_CHOAM_EMERG_D))
    fb.label(u + 'rth')
    ri = fb.reg(cx.t('i32'))
    rd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ri, src=zi)
    b.loop_head(u + 'rlp')
    fb.op('JSGte', a=ri, b=b.field(facs, 'length'), offset=u + 'ok')
    rf = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, ri), 'ent.Faction')
    fb.op('Incr', dst=ri)
    fb.op('JNull', reg=rf, offset=u + 'rlp')
    fb.op('JEq', a=rf, b=fac, offset=u + 'rlp')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', rf), offset=u + 'rlp')
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', mkt, rf), offset=u + 'rct')
    fb.op('JSGte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, rf),
          b=rsh_min, offset=skip_lbl)
    fb.label(u + 'rct')
    _map_val(fb, b, cx, rcm, rf, u + 'rlp', dst=rd)
    fb.op('JSLte', a=rd, b=rd_max, offset=skip_lbl)
    fb.op('JAlways', offset=u + 'rlp')
    fb.label(u + 'ok')


def _update_alive_elim(fb, b, cx, st_g, alive_all, now):
    """Update `dbalvn` / `dbalvt` for non-null `st_g`, stamping `dbelmt` with `now` when `alive_all` drops within
    `DEPLOY_ALIVE_FRESH_S` (15s) so stale readings never trigger a spurious post-elimination hold."""
    u = _uid('uae')
    zero = b.const('f64', 0)
    prev_al = fb.reg(cx.t('i32'))
    al_age = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=prev_al, src=b.const('i32', 0))
    fb.op('Mov', dst=al_age, src=zero)
    sk = fb.dyn(st_g)
    al_m = _global_map(fb, b, cx, DEPLOY_ALIVE_MAP)
    alt_m = _global_map(fb, b, cx, DEPLOY_ALIVE_T_MAP)
    el_m = _global_map(fb, b, cx, DEPLOY_ELIM_T_MAP)
    al_v = b.call('haxe.ds.ObjectMap.get', al_m, sk)
    fb.op('JNull', reg=al_v, offset=u + 'al_set')
    fb.op('SafeCast', dst=prev_al, src=al_v)
    fb.op('JSGte', a=alive_all, b=prev_al, offset=u + 'al_chk')
    _age(fb, b, cx, alt_m, st_g, now, u + 'al_set', dst=al_age)
    fb.op('JSLt', a=al_age, b=zero, offset=u + 'al_set')
    fb.op('JSGt', a=al_age, b=b.const('f64', DEPLOY_ALIVE_FRESH_S), offset=u + 'al_set')
    b.call('haxe.ds.ObjectMap.set', el_m, sk, fb.dyn(now))
    fb.op('JAlways', offset=u + 'al_set')
    fb.label(u + 'al_chk')
    fb.op('JEq', a=alive_all, b=prev_al, offset=u + 'al_ts')
    fb.label(u + 'al_set')
    b.call('haxe.ds.ObjectMap.set', al_m, sk, fb.dyn(alive_all))
    fb.label(u + 'al_ts')
    b.call('haxe.ds.ObjectMap.set', alt_m, sk, fb.dyn(now))


def _refresh_alive_elim(fb, b, cx, st_g):
    """Refresh living-faction count (`dbalvn` / `dbalvt`) and stamp `dbelmt` on any drop for `st_g`.
    Called from `build_deploybase_exec` before early exits (`hasUnlocked`, `mb_cnt >= mainBaseMax`, `au < DEPLOY_AU`,
    siege, CHOAM skip) so `dbalvt` stays fresh even while `mb_cnt == mainBaseMax`."""
    u = _uid('rae')
    zi = b.const('i32', 0)
    fb.op('JNull', reg=st_g, offset=u + 'dn')
    facs = b.cast(fb.get(st_g, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=u + 'dn')
    fi, alive_all = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fi, src=zi)
    fb.op('Mov', dst=alive_all, src=zi)
    b.loop_head(u + 'lp')
    fb.op('JSGte', a=fi, b=b.field(facs, 'length'), offset=u + 'end')
    rf = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction')
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=rf, offset=u + 'lp')
    rmb = b.call('ent.Faction.get_mainBase', rf)
    fb.op('JNull', reg=rmb, offset=u + 'lp')
    fb.op('Incr', dst=alive_all)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'end')
    _update_alive_elim(fb, b, cx, st_g, alive_all, b.field(st_g, 'time'))
    fb.label(u + 'dn')


def _pick_deploy_mode(fb, b, cx, fac, st_g, mb_cnt, my_mbs=None, defer_b3_lbl=None):
    """Choose Imperial Base Drop mode and target for `fac`. Returns `(mode, mode_why, tgt_fac, tgt_mb)`:
    - `mode` (i32): `0 = Mode A (Defensive Double-Base)`, `1 = Mode B (Aggressive Forward Siege)`.
    - `mode_why` (i32): 1 Dom-only, 2 active base-kill, 3 remembered front, 4 disrupt, 10 peaceful Gov,
      11 peaceful CHOAM, 12 deny+war/Mil, 13 deny->Mode A, 14 Mil/war tie-break, 15 default Mode A,
      20 Base#3 clustered peaceful, 21 Base#3 clustered->Mode B, 22 Base#3 spread->Mode B, 23 Base#3 spread->Mode A.
    - When `defer_b3_lbl` is set and Base #3 picks Mode A right after an enemy elimination, jumps to `defer_b3_lbl`."""
    u = _uid('pdm')
    i32, f64, bty = cx.t('i32'), cx.t('f64'), cx.t('bool')
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    big_d = b.const('f64', 1 << 30)
    mode, mode_why, bkv = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    routes_raw, routes_on, rbit = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    alive_en, dead_en, alive_all, fi, mi = (fb.reg(i32) for _ in range(5))
    for _r in (mode, bkv, rbit, alive_en, dead_en, alive_all, fi, mi):
        fb.op('Mov', dst=_r, src=zi)
    fb.op('Mov', dst=mode_why, src=b.const('i32', 15))
    fb.op('Mov', dst=routes_raw, src=b.const('i32', 7))
    fb.op('Mov', dst=routes_on, src=b.const('i32', 7))
    tgt_fac, v_tgt, pf_fac, war_fac = (fb.reg(cx.t('ent.Faction')) for _ in range(4))
    tgt_mb, v_mb, pf_mb, war_mb, mb0_e, mb1_e, tmp_e = (fb.reg(cx.t('ent.Entity')) for _ in range(7))
    for _r in (tgt_fac, v_tgt, pf_fac, war_fac, tgt_mb, v_mb, pf_mb, war_mb, mb0_e, mb1_e, tmp_e):
        fb.op('Null', dst=_r)
    facs = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=facs)
    mbs = fb.reg(cx.t('hl.types.ArrayObj'))
    if my_mbs is not None:
        fb.op('Mov', dst=mbs, src=my_mbs)
    else:
        fb.op('Null', dst=mbs)
    v_resp, rt_nm, cn_obj, ai_tp = (fb.reg(cx.t('String')) for _ in range(4))
    for _r in (v_resp, rt_nm, cn_obj, ai_tp):
        fb.op('Null', dst=_r)
    now, pf_hp, war_d, cur_d, mb_sep, t_own_d, h_age = (fb.reg(f64) for _ in range(7))
    for _r in (now, pf_hp, cur_d, mb_sep, t_own_d, h_age):
        fb.op('Mov', dst=_r, src=zero)
    fb.op('Mov', dst=war_d, src=big_d)
    has_prev, is_gov, is_choam, is_mil, is_stc, clustered, want_b3_fwd = (fb.reg(bty) for _ in range(7))
    for _r in (has_prev, is_gov, is_choam, is_mil, is_stc, clustered, want_b3_fwd):
        fb.op('Bool', dst=_r, value=False)
    fd = fb.dyn(fac)
    # 1. Read PLAN_LEVEL, V_RESP, V_TGT (living main base), ROUTE_NAME, CN_OBJ
    bkv_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fd)
    fb.op('JNull', reg=bkv_v, offset=u + 'nbkv')
    fb.op('SafeCast', dst=bkv, src=bkv_v)
    fb.label(u + 'nbkv')
    vr_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_RESP), fd)
    fb.op('JNull', reg=vr_v, offset=u + 'nvr')
    fb.op('Mov', dst=v_resp, src=b.cast(vr_v, 'String'))
    fb.label(u + 'nvr')
    vt_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fd)
    fb.op('JNull', reg=vt_v, offset=u + 'nvt')
    vtf = b.as_a(vt_v, 'ent.Faction', u + 'nvt')
    fb.op('JEq', a=vtf, b=fac, offset=u + 'nvt')
    vtmb = b.call('ent.Faction.get_mainBase', vtf)
    fb.op('JNull', reg=vtmb, offset=u + 'nvt')
    fb.op('Mov', dst=v_tgt, src=vtf)
    fb.op('Mov', dst=v_mb, src=vtmb)
    fb.label(u + 'nvt')
    rt_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_NAME), fd)
    fb.op('JNull', reg=rt_v, offset=u + 'nrt')
    fb.op('Mov', dst=rt_nm, src=b.cast(rt_v, 'String'))
    fb.label(u + 'nrt')
    cn_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CN_OBJ), fd)
    fb.op('JNull', reg=cn_v, offset=u + 'ncn')
    fb.op('Mov', dst=cn_obj, src=b.cast(cn_v, 'String'))
    fb.label(u + 'ncn')
    # 2. State reads: time, ROUTES_RAW, ROUTES_ON, living/dead rival counts, closest at-war rival, elimination clock
    fb.op('JNull', reg=st_g, offset=u + 'st_dn')
    fb.op('Mov', dst=now, src=b.field(st_g, 'time'))
    sk = fb.dyn(st_g)
    rr_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), sk)
    fb.op('JNull', reg=rr_v, offset=u + 'nrr')
    fb.op('SafeCast', dst=routes_raw, src=rr_v)
    fb.label(u + 'nrr')
    ro_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_ON), sk)
    fb.op('JNull', reg=ro_v, offset=u + 'nro')
    fb.op('SafeCast', dst=routes_on, src=ro_v)
    fb.label(u + 'nro')
    fb.op('Mov', dst=facs, src=b.cast(fb.get(st_g, 'factions', 'array'), 'hl.types.ArrayObj'))
    my_mb0 = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=my_mb0, offset=u + 'nm0')
    fb.op('Mov', dst=mb0_e, src=my_mb0)
    fb.label(u + 'nm0')
    fb.op('JNull', reg=facs, offset=u + 'f_dn')
    fb.op('Mov', dst=fi, src=zi)
    b.loop_head(u + 'f_lp')
    fb.op('JSGte', a=fi, b=b.field(facs, 'length'), offset=u + 'f_end')
    rf = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction')
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=rf, offset=u + 'f_lp')
    rmb = b.call('ent.Faction.get_mainBase', rf)
    fb.op('JNull', reg=rmb, offset=u + 'f_dd')
    fb.op('Incr', dst=alive_all)
    fb.op('JEq', a=rf, b=fac, offset=u + 'f_lp')
    fb.op('Incr', dst=alive_en)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st_g, fac, rf), offset=u + 'f_lp')
    fb.op('Mov', dst=tmp_e, src=rmb)
    fb.op('JNull', reg=mb0_e, offset=u + 'f_wn0')
    fb.op('Mov', dst=cur_d, src=b.call('ent.Entity.getDistTo', mb0_e, tmp_e))
    fb.op('JSGte', a=cur_d, b=war_d, offset=u + 'f_lp')
    fb.op('Mov', dst=war_d, src=cur_d)
    fb.op('Mov', dst=war_fac, src=rf)
    fb.op('Mov', dst=war_mb, src=tmp_e)
    fb.op('JAlways', offset=u + 'f_lp')
    fb.label(u + 'f_dd')
    fb.op('JEq', a=rf, b=fac, offset=u + 'f_lp')
    fb.op('Incr', dst=dead_en)
    fb.op('JAlways', offset=u + 'f_lp')
    fb.label(u + 'f_wn0')
    fb.op('JNotNull', reg=war_fac, offset=u + 'f_lp')
    fb.op('Mov', dst=war_fac, src=rf)
    fb.op('Mov', dst=war_mb, src=tmp_e)
    fb.op('JAlways', offset=u + 'f_lp')
    fb.label(u + 'f_end')
    # Track living-faction drops -> stamp elimination time per State for the Base #3 hold
    _update_alive_elim(fb, b, cx, st_g, alive_all, now)
    fb.label(u + 'f_dn')
    # Valid remembered damaged front (PREV_TGT + living active PREV_BASE, not at Peace)
    bks.valid_prev_front(fb, b, cx, st_g, fac, now, pf_fac, pf_mb, pf_hp, u + 'st_dn')
    fb.op('Bool', dst=has_prev, value=True)
    fb.label(u + 'st_dn')
    # 3. Peaceful Political / CHOAM plan flags
    _str_eq(fb, b, cn_obj, 'pursue', u + 'gov_y')
    _str_eq(fb, b, cn_obj, 'hold', u + 'gov_y')
    _str_eq(fb, b, rt_nm, 'gov', u + 'gov_y')
    fb.op('JNotEq', a=bkv, b=zi, offset=u + 'gov_n')
    fb.op('And', dst=rbit, a=routes_on, b=b.const('i32', 4))
    fb.op('JEq', a=rbit, b=zi, offset=u + 'gov_n')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CN_FINISH), fd), offset=u + 'gov_n')
    fb.label(u + 'gov_y')
    fb.op('Bool', dst=is_gov, value=True)
    fb.label(u + 'gov_n')
    _str_eq(fb, b, rt_nm, 'choam', u + 'ch_y')
    fb.op('JNull', reg=st_g, offset=u + 'ch_n')
    fb.op('JNotEq', a=bkv, b=zi, offset=u + 'ch_n')
    fb.op('JNotNull', reg=war_fac, offset=u + 'ch_n')
    fb.op('And', dst=rbit, a=routes_on, b=b.const('i32', 2))
    fb.op('JEq', a=rbit, b=zi, offset=u + 'ch_n')
    mkt = b.field(st_g, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=u + 'ch_n')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset=u + 'ch_n')
    fb.op('JSLt', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, fac),
          b=_ratio(fb, b, DEPLOY_CHOAM_PEACE_SH), offset=u + 'ch_n')
    fb.label(u + 'ch_y')
    fb.op('Bool', dst=is_choam, value=True)
    fb.label(u + 'ch_n')
    # 4. Split Base #2 (`mb_cnt < 2`) vs Adaptive Base #3 (`mb_cnt >= 2`)
    fb.op('JSGte', a=mb_cnt, b=b.const('i32', 2), offset=u + 'b3')
    # --- Base #2: Hard Aggressive -> Mode B ---
    fb.op('JNotEq', a=routes_raw, b=zi, offset=u + 'b2_bk')
    fb.op('Mov', dst=mode, src=b.const('i32', 1))
    fb.op('Mov', dst=mode_why, src=b.const('i32', 1))
    fb.op('JAlways', offset=u + 'pick_fwd')
    fb.label(u + 'b2_bk')
    fb.op('JNull', reg=v_mb, offset=u + 'b2_pf')
    fb.op('JSGte', a=bkv, b=b.const('i32', 2), offset=u + 'b2_bky')
    _str_eq(fb, b, v_resp, 'intervene', u + 'b2_bky')
    fb.op('JAlways', offset=u + 'b2_pf')
    fb.label(u + 'b2_bky')
    fb.op('Mov', dst=mode, src=b.const('i32', 1))
    fb.op('Mov', dst=mode_why, src=b.const('i32', 2))
    fb.op('Mov', dst=tgt_fac, src=v_tgt)
    fb.op('Mov', dst=tgt_mb, src=v_mb)
    fb.op('JAlways', offset=u + 'post')
    fb.label(u + 'b2_pf')
    fb.op('JFalse', cond=has_prev, offset=u + 'b2_dis')
    fb.op('Mov', dst=mode, src=b.const('i32', 1))
    fb.op('Mov', dst=mode_why, src=b.const('i32', 3))
    fb.op('Mov', dst=tgt_fac, src=pf_fac)
    fb.op('Mov', dst=tgt_mb, src=pf_mb)
    fb.op('JAlways', offset=u + 'post')
    fb.label(u + 'b2_dis')
    fb.op('JNull', reg=v_mb, offset=u + 'b2_peace')
    fb.op('JEq', a=bkv, b=b.const('i32', 1), offset=u + 'b2_disy')
    _str_eq(fb, b, v_resp, 'disrupt', u + 'b2_disy')
    fb.op('JAlways', offset=u + 'b2_peace')
    fb.label(u + 'b2_disy')
    fb.op('Mov', dst=mode, src=b.const('i32', 1))
    fb.op('Mov', dst=mode_why, src=b.const('i32', 4))
    fb.op('Mov', dst=tgt_fac, src=v_tgt)
    fb.op('Mov', dst=tgt_mb, src=v_mb)
    fb.op('JAlways', offset=u + 'post')
    # --- Base #2: Explicit Peaceful Political / Economy -> Mode A ---
    fb.label(u + 'b2_peace')
    fb.op('JFalse', cond=is_gov, offset=u + 'b2_pch')
    fb.op('Mov', dst=mode, src=zi)
    fb.op('Mov', dst=mode_why, src=b.const('i32', 10))
    fb.op('JAlways', offset=u + 'post')
    fb.label(u + 'b2_pch')
    fb.op('JFalse', cond=is_choam, offset=u + 'b2_tie')
    fb.op('Mov', dst=mode, src=zi)
    fb.op('Mov', dst=mode_why, src=b.const('i32', 11))
    fb.op('JAlways', offset=u + 'post')
    # --- Base #2: Neutral / Early-Mid Tie-Breaker ---
    fb.label(u + 'b2_tie')
    fb.op('Mov', dst=ai_tp, src=b.call('ent.Faction.get_aiType', fac))
    _str_eq(fb, b, ai_tp, 'Military', u + 'mil_y')
    fb.op('JAlways', offset=u + 'mil_n')
    fb.label(u + 'mil_y')
    fb.op('Bool', dst=is_mil, value=True)
    fb.label(u + 'mil_n')
    _str_eq(fb, b, ai_tp, 'Statecraft', u + 'stc_y')
    fb.op('JAlways', offset=u + 'stc_n')
    fb.label(u + 'stc_y')
    fb.op('Bool', dst=is_stc, value=True)
    fb.label(u + 'stc_n')
    _str_eq(fb, b, v_resp, 'deny', u + 'deny_b')
    # Non-Domination-only games (`ROUTES_RAW != 0`): never commit Base #2 to Mode B (`mwhy = 14`) at `PLAN_LEVEL == 0`
    # during an early border skirmish; prefer Mode A Double-Base economy until a real `PLAN_LEVEL >= 1` threat exists.
    fb.op('JEq', a=routes_raw, b=zi, offset=u + 't_dom')
    fb.op('JEq', a=bkv, b=zi, offset=u + 'tie_a')
    fb.label(u + 't_dom')
    fb.op('JTrue', cond=is_mil, offset=u + 'tie_b')
    fb.op('JNull', reg=war_fac, offset=u + 'tie_a')
    fb.op('JTrue', cond=is_stc, offset=u + 'tie_a')
    fb.label(u + 'tie_b')
    fb.op('Mov', dst=mode, src=b.const('i32', 1))
    fb.op('Mov', dst=mode_why, src=b.const('i32', 14))
    fb.op('JNull', reg=war_mb, offset=u + 'pick_thr')
    fb.op('Mov', dst=tgt_fac, src=war_fac)
    fb.op('Mov', dst=tgt_mb, src=war_mb)
    fb.op('JAlways', offset=u + 'post')
    fb.label(u + 'tie_a')
    fb.op('Mov', dst=mode, src=zi)
    fb.op('Mov', dst=mode_why, src=b.const('i32', 15))
    fb.op('JAlways', offset=u + 'post')
    fb.label(u + 'deny_b')
    fb.op('JTrue', cond=is_mil, offset=u + 'deny_fwd')
    fb.op('JNull', reg=v_tgt, offset=u + 'deny_a')
    fb.op('JNull', reg=st_g, offset=u + 'deny_a')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st_g, fac, v_tgt), offset=u + 'deny_a')
    fb.label(u + 'deny_fwd')
    fb.op('Mov', dst=mode, src=b.const('i32', 1))
    fb.op('Mov', dst=mode_why, src=b.const('i32', 12))
    fb.op('JAlways', offset=u + 'pick_fwd')
    fb.label(u + 'deny_a')
    fb.op('Mov', dst=mode, src=zi)
    fb.op('Mov', dst=mode_why, src=b.const('i32', 13))
    fb.op('JAlways', offset=u + 'post')
    # --- Base #3+ Adaptive Rule (`mb_cnt >= 2`) ---
    fb.label(u + 'b3')
    if my_mbs is None:
        fb.op('Mov', dst=mbs, src=b.call('ent.Faction.getAllMainBases', fac))
    fb.op('Null', dst=mb0_e)
    fb.op('Null', dst=mb1_e)
    fb.op('JNull', reg=mbs, offset=u + 'cl_dn')
    fb.op('Mov', dst=mi, src=zi)
    b.loop_head(u + 'cl_lp')
    fb.op('JSGte', a=mi, b=b.field(mbs, 'length'), offset=u + 'cl_dn')
    mbd = b.call('hl.types.ArrayObj.getDyn', mbs, mi)
    fb.op('Incr', dst=mi)
    mbs_s = b.as_a(mbd, 'ent.Structure', u + 'cl_lp')
    fb.op('JNotNull', reg=mb0_e, offset=u + 'cl_2')
    fb.op('Mov', dst=mb0_e, src=mbs_s)
    fb.op('JAlways', offset=u + 'cl_lp')
    fb.label(u + 'cl_2')
    fb.op('Mov', dst=mb1_e, src=mbs_s)
    fb.op('Mov', dst=mb_sep, src=b.call('ent.Entity.getDistTo', mb0_e, mb1_e))
    fb.op('JSGt', a=mb_sep, b=b.const('f64', DEPLOY_CLUSTER_MAX_D), offset=u + 'cl_dn')
    fb.op('Bool', dst=clustered, value=True)
    fb.label(u + 'cl_dn')
    fb.op('JFalse', cond=clustered, offset=u + 'b3_spr')
    # Clustered (Base #2 was Double-Base) -> Mode B unless closing out a peaceful Gov/CHOAM/accelerate win
    fb.op('JNotEq', a=bkv, b=zi, offset=u + 'b3_cfwd')
    fb.op('JEq', a=routes_raw, b=zi, offset=u + 'b3_cfwd')
    _str_eq(fb, b, v_resp, 'accelerate', u + 'b3_cp')
    fb.op('JTrue', cond=is_gov, offset=u + 'b3_cp')
    fb.op('JFalse', cond=is_choam, offset=u + 'b3_cfwd')
    fb.label(u + 'b3_cp')
    fb.op('Mov', dst=mode, src=zi)
    fb.op('Mov', dst=mode_why, src=b.const('i32', 20))
    fb.op('JAlways', offset=u + 'post')
    fb.label(u + 'b3_cfwd')
    fb.op('Mov', dst=mode, src=b.const('i32', 1))
    fb.op('Mov', dst=mode_why, src=b.const('i32', 21))
    fb.op('JAlways', offset=u + 'pick_fwd')
    # Spread (Base #2 was Forward Siege) -> Mode B if active kill/war/intervene/disrupt/Dom-only & tgt_mb > 480u from own MBs;
    # never Mode B when bkv == 0 on a non-Dom-only accelerate / Gov / CHOAM closeout (even with a leftover war).
    fb.label(u + 'b3_spr')
    fb.op('JSGte', a=bkv, b=b.const('i32', 1), offset=u + 'b3_sy')
    fb.op('JEq', a=routes_raw, b=zi, offset=u + 'b3_sy')
    _str_eq(fb, b, v_resp, 'accelerate', u + 'b3_sa')
    fb.op('JTrue', cond=is_gov, offset=u + 'b3_sa')
    fb.op('JTrue', cond=is_choam, offset=u + 'b3_sa')
    fb.op('JNotNull', reg=war_mb, offset=u + 'b3_sy')
    _str_eq(fb, b, v_resp, 'intervene', u + 'b3_sy')
    _str_eq(fb, b, v_resp, 'disrupt', u + 'b3_sy')
    fb.op('JFalse', cond=has_prev, offset=u + 'b3_sa')
    fb.label(u + 'b3_sy')
    fb.op('Bool', dst=want_b3_fwd, value=True)
    fb.op('JAlways', offset=u + 'pick_fwd')
    fb.label(u + 'b3_sc')
    fb.op('JNull', reg=tgt_mb, offset=u + 'b3_sa')
    _min_mb_dist(fb, b, fac, mbs, tgt_mb, tmp_e, mi, cur_d, t_own_d, big_d, zero)
    fb.op('JSLte', a=t_own_d, b=b.const('f64', DEPLOY_FWD_COVER_D), offset=u + 'b3_sa')
    fb.op('Mov', dst=mode, src=b.const('i32', 1))
    fb.op('Mov', dst=mode_why, src=b.const('i32', 22))
    fb.op('JAlways', offset=u + 'post')
    fb.label(u + 'b3_sa')
    fb.op('Mov', dst=mode, src=zi)
    fb.op('Mov', dst=mode_why, src=b.const('i32', 23))
    fb.op('JAlways', offset=u + 'post')
    # Shared forward target waterfall: V_TGT -> PREV_TGT -> closest at-war rival -> _pick_threat_mb
    fb.label(u + 'pick_fwd')
    fb.op('JNull', reg=v_mb, offset=u + 'pf_2')
    fb.op('Mov', dst=tgt_fac, src=v_tgt)
    fb.op('Mov', dst=tgt_mb, src=v_mb)
    fb.op('JAlways', offset=u + 'pf_done')
    fb.label(u + 'pf_2')
    fb.op('JFalse', cond=has_prev, offset=u + 'pf_3')
    fb.op('Mov', dst=tgt_fac, src=pf_fac)
    fb.op('Mov', dst=tgt_mb, src=pf_mb)
    fb.op('JAlways', offset=u + 'pf_done')
    fb.label(u + 'pf_3')
    fb.op('JNull', reg=war_mb, offset=u + 'pick_thr')
    fb.op('Mov', dst=tgt_fac, src=war_fac)
    fb.op('Mov', dst=tgt_mb, src=war_mb)
    fb.op('JAlways', offset=u + 'pf_done')
    fb.label(u + 'pick_thr')
    _pick_threat_mb(fb, b, cx, fac, st_g, facs, tgt_mb, tgt_fac=tgt_fac)
    fb.label(u + 'pf_done')
    fb.op('JTrue', cond=want_b3_fwd, offset=u + 'b3_sc')
    # 5. Final target sanity + Post-Elimination Base #3 60s Hold
    fb.label(u + 'post')
    fb.op('JNotEq', a=mode, b=b.const('i32', 1), offset=u + 'm_ok')
    fb.op('JNotNull', reg=tgt_mb, offset=u + 'm_ok')
    fb.op('Mov', dst=mode, src=zi)
    fb.label(u + 'm_ok')
    b3h_m = _global_map(fb, b, cx, DEPLOY_B3_HOLD_MAP)
    fb.op('JSGte', a=bkv, b=b.const('i32', 1), offset=u + 'h_clr')
    fb.op('JNull', reg=v_tgt, offset=u + 'h_chk')
    fb.label(u + 'h_clr')
    b.call('haxe.ds.ObjectMap.remove', b3h_m, fd)
    fb.label(u + 'h_chk')
    if defer_b3_lbl is not None:
        fb.op('JSLt', a=mb_cnt, b=b.const('i32', 2), offset=u + 'end')
        fb.op('JEq', a=mode_why, b=b.const('i32', 20), offset=u + 'end')
        fb.op('JNull', reg=st_g, offset=u + 'end')
        # Hold Base #3 while V_TGT is null or dead / has 0 active Main Bases whenever EITHER:
        # (1) within DEPLOY_ELIM_MODEB_S (30s) of an enemy elimination (Mode A or Mode B), OR
        # (2) an active basekill/disrupt plan (bkv >= 1) lost its target before vdec re-evaluated, so it cannot
        #     fall through pick_fwd into pf_3 (war_fac) and drop on the wrong front.
        _age(fb, b, cx, _global_map(fb, b, cx, DEPLOY_ELIM_T_MAP), st_g, now, u + 'h_bkv', dst=h_age)
        fb.op('JSLt', a=h_age, b=zero, offset=u + 'h_bkv')
        fb.op('JSLt', a=h_age, b=b.const('f64', DEPLOY_ELIM_MODEB_S), offset=u + 'h_vchk')
        fb.label(u + 'h_bkv')
        fb.op('JSLt', a=bkv, b=b.const('i32', 1), offset=u + 'h_ma')
        fb.label(u + 'h_vchk')
        fb.op('JNull', reg=v_tgt, offset=defer_b3_lbl)
        vmbs = b.field(v_tgt, 'mainBases')
        fb.op('JNull', reg=vmbs, offset=u + 'h_vfb')
        fb.op('JSLte', a=b.field(vmbs, 'length'), b=zi, offset=u + 'h_vfb')
        fb.op('Mov', dst=mi, src=zi)
        b.loop_head(u + 'h_vlp')
        fb.op('JSGte', a=mi, b=b.field(vmbs, 'length'), offset=defer_b3_lbl)
        v_ms = b.cast(b.call('hl.types.ArrayObj.getDyn', vmbs, mi), 'ent.Structure')
        fb.op('Incr', dst=mi)
        fb.op('JNull', reg=v_ms, offset=u + 'h_vlp')
        fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', v_ms), offset=u + 'h_vlp')
        fb.op('Mov', dst=tmp_e, src=v_ms)
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', tmp_e), offset=u + 'h_vlp')
        fb.op('JAlways', offset=u + 'h_ma')
        fb.label(u + 'h_vfb')
        fb.op('JNull', reg=v_mb, offset=defer_b3_lbl)
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', v_mb), offset=defer_b3_lbl)
        v_mbs = b.as_a(v_mb, 'ent.Structure', defer_b3_lbl)
        fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', v_mbs), offset=defer_b3_lbl)
        fb.label(u + 'h_ma')
        fb.op('JNotEq', a=mode, b=zi, offset=u + 'end')
        _age(fb, b, cx, _global_map(fb, b, cx, DEPLOY_ELIM_T_MAP), st_g, now, u + 'h_fb', dst=h_age)
        fb.op('JSLt', a=h_age, b=zero, offset=u + 'h_fb')
        fb.op('JSLt', a=h_age, b=b.const('f64', DEPLOY_ELIM_HOLD_S), offset=defer_b3_lbl)
        fb.label(u + 'h_fb')
        fb.op('JNotEq', a=bkv, b=zi, offset=u + 'end')
        fb.op('JSLt', a=now, b=b.const('f64', DEPLOY_ELIM_LATE_T), offset=u + 'end')
        fb.op('JSLte', a=alive_en, b=zi, offset=u + 'end')
        fb.op('JSLte', a=dead_en, b=zi, offset=u + 'end')
        fb.op('JNotNull', reg=v_tgt, offset=u + 'end')
        _age(fb, b, cx, b3h_m, fac, now, u + 'h_set', dst=h_age)
        fb.op('JSLt', a=h_age, b=b.const('f64', DEPLOY_ELIM_HOLD_S), offset=defer_b3_lbl)
        fb.op('JAlways', offset=u + 'end')
        fb.label(u + 'h_set')
        b.call('haxe.ds.ObjectMap.set', b3h_m, fd, fb.dyn(now))
        fb.op('JAlways', offset=defer_b3_lbl)
    fb.label(u + 'end')
    return mode, mode_why, tgt_fac, tgt_mb


def _reject_hot_tile(fb, b, cx, fac, st_g, st, st_e, own, armies, ai, en_cnt, hot, mode=None, wide_cnt=None):
    """Jump to `hot` when candidate village `st` is fighting (on known/own/our-siege tiles) or has
    `>= DEPLOY_OVERRUN_MIN` (2) visible at-war hostile combat armies within `DEPLOY_OVERRUN_R` (120u).
    When `mode` and `wide_cnt` are passed (Mode B anti-suicide check), also counts visible at-war combat armies
    within `DEPLOY_WIDE_R` (200u) into `wide_cnt` and jumps to `hot` when `mode == 1` and `wide_cnt >= 3`."""
    u = _uid('rht')
    sg_ok, ov_lp, ov_ok = u + 'so', u + 'ol', u + 'oo'
    zi = b.const('i32', 0)
    if wide_cnt is not None:
        fb.op('Mov', dst=wide_cnt, src=zi)
    fb.op('JEq', a=own, b=fac, offset=u + 'known')
    fb.op('JTrue', cond=b.call('ent.Entity.isVisibleForFaction', st_e, fac), offset=u + 'known')
    sg = b.field(st, 'siege')
    fb.op('JNull', reg=sg, offset=sg_ok)
    fb.op('JNotEq', a=b.field(sg, 'besiegingFaction'), b=fac, offset=sg_ok)
    fb.label(u + 'known')
    fb.op('JTrue', cond=b.call('ent.Structure.isFighting', st), offset=hot)
    fb.label(sg_ok)
    fb.op('JNull', reg=armies, offset=ov_ok)
    fb.op('Mov', dst=en_cnt, src=zi)
    ea = _army_loop(fb, b, armies, b.field(armies, 'length'), ai, ov_lp, ov_ok)
    fb.op('JNotNull', reg=b.field(ea, 'harvestComponent'), offset=ov_lp)
    eo = b.call('ent.Entity.get_owner', ea)
    fb.op('JNull', reg=eo, offset=ov_lp)
    fb.op('JEq', a=eo, b=fac, offset=ov_lp)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ea, fac), offset=ov_lp)
    ed = b.call('ent.Entity.getDistTo', st_e, ea)
    max_r = b.const('f64', DEPLOY_WIDE_R if wide_cnt is not None else DEPLOY_OVERRUN_R)
    fb.op('JSGt', a=ed, b=max_r, offset=ov_lp)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st_g, fac, eo), offset=ov_lp)
    if wide_cnt is not None:
        fb.op('Incr', dst=wide_cnt)
        if mode is not None:
            fb.op('JNotEq', a=mode, b=b.const('i32', 1), offset=u + 'w_ok')
            fb.op('JSGte', a=wide_cnt, b=b.const('i32', DEPLOY_WIDE_HARD), offset=hot)
            fb.label(u + 'w_ok')
        fb.op('JSGt', a=ed, b=b.const('f64', DEPLOY_OVERRUN_R), offset=ov_lp)
    fb.op('Incr', dst=en_cnt)
    fb.op('JSGte', a=en_cnt, b=b.const('i32', DEPLOY_OVERRUN_MIN), offset=hot)
    fb.op('JAlways', offset=ov_lp)
    fb.label(ov_ok)


def _reject_dev_own(fb, b, cx, st, own, fac, own_d, mode, cand_h, gk, gkn, ku, dc, dc_nstr, dc_ndist, skip):
    """Jump to `skip` when `st` is owned by `fac` (`own == fac`) and must not be razed:
    - Mode B (`mode == 1`): `< DEPLOY_OWN_MIN_D` (260u) from an own MB, `>= 2` buildings/upgrades, or any key building.
    - Mode A (`mode == 0`): owned home-ring (`cand_h == 1`) requires `0` buildings AND `0` upgrades; non-home-ring
      owned villages still reject `>= 2` buildings/upgrades or any key building in `DEPLOY_OWN_KEEP_BLDS`."""
    u = _uid('rdo')
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    fb.op('JNotEq', a=own, b=fac, offset=u + 'ok')
    fb.op('JNotEq', a=mode, b=b.const('i32', 1), offset=u + 'lim')
    fb.op('JSLt', a=own_d, b=b.const('f64', DEPLOY_OWN_MIN_D), offset=skip)
    fb.label(u + 'lim')
    max_bld = fb.reg(i32)
    fb.op('Mov', dst=max_bld, src=b.const('i32', DEPLOY_OWN_MAX_BLD))
    fb.op('JNotEq', a=mode, b=zi, offset=u + 'cnt')
    fb.op('JNotEq', a=cand_h, b=b.const('i32', 1), offset=u + 'cnt')
    fb.op('Mov', dst=max_bld, src=b.const('i32', 1))  # Mode A home-ring: 0 buildings & 0 upgrades allowed
    fb.label(u + 'cnt')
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
    fb.op('JSGte', a=bcnt, b=max_bld, offset=skip)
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
    fb.op('Add', dst=ucnt, a=ucnt, b=bcnt)
    fb.op('JSGte', a=ucnt, b=max_bld, offset=skip)
    fb.label(u + 'ok')
