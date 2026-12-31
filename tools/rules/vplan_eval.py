"""Victory plan evaluation helpers (extracted from rules/victory.py; PLAN-CONSISTENCY Sections 2A & 2B).

Pure bytecode-emission helpers shared by `rules/victory.py`:
- `emit_obs_deadline`: normalize `CH_NONE` (99) vs `ETA_MAX` (999) and age route observations (`chtk` / `cntk`) by
  their observation timestamps using `DAY` once so an old ETA is never extended by adding it to current time.
- `clear_ej` / `emit_ej_record` / `emit_ej_bound`: key rejected-kill bounds (`VK_EJ`) by `(opponent, route)` with
  route-appropriate refresh checks (lost Hegemony for `heg`, lost CHOAM share for `choam`, expired or charter-reset
  jump for `gov`), clearing stale bounds whenever the rival or winning route changes.
- `emit_nh_intervene_ok`: single non-hegemony (`choam` / `gov`) intervention readiness check with incumbent continuity
  (enter at `NH_INTERVENE_ENTER = 5`, hold an active incumbent on the same target down to `NH_INTERVENE_HOLD = 3` when
  home-safe and non-bankrupt, or down to `PROACTIVE_KEEP_DMG = 1` when the target base is visibly damaged
  `<= PROACTIVE_DMG_HOLD_HP` and solvent).
- `emit_tgt2_and_trn`: compute `V_TGT2` with explicit add/clear reason (`t2r`) and emit sparse `vtrn` transition rows
  whenever `(thr, trl, pro, V_TGT2)` changes under the same decision ID (`did`)."""
from rules.common import *  # noqa: F401,F403  bytecode & map helpers
from rules import bkstate as bks
from rules.bkcamp.numbers import VK_UNR_D, VK_UNR_DT, emit_press_retry
from rules.bkstate import DAY, ETA_MAX, LATE_HEG, LATE_KEEP, VK_UNR_B, VK_UNR_T
from rules.thresholds import CH_FINISH, CH_NONE, CN_FINISH, CN_LIMIT, CONTEST_SPD, KILL_DAYS_DIV, RES_SOLARI, SPARE_FRESH
from rules.vproact import PROACTIVE_DMG_HOLD_HP, PROACTIVE_KEEP, PROACTIVE_KEEP_DMG, _own_combat_count

VK_EJ = 'vkej'       # faction -> leader's real finish (days) its last rejected kill read
VK_ET = 'vket'       # faction -> game time of that rejection
VK_EH = 'vkeh'       # faction -> route metric at rejection (Hegemony for heg, CHOAM share ratio for choam, 0 for gov)
VK_EO = 'vkeo'       # faction -> external threat opponent (`ldr`) the rejection belongs to
VK_ER = 'vker'       # faction -> external threat route (`rl`) the rejection belongs to
VK_EJ_MAPS = (VK_EJ, VK_ET, VK_EH, VK_EO, VK_ER)
VK_GOV_JUMP_D = 10.0  # days: Governor finish jumping > this above aged VK_EJ means charter lost / new term -> refresh
_VP_DAMAGED = 0.7     # matches victory.VP_DAMAGED

VT_THR = 'vtth'      # faction -> last pass external threat opponent (`thr`, absent when none)
VT_RT = 'vtrt'       # faction -> last pass external threat route (`trl`)
VT_PRO = 'vtpr'      # faction -> last pass voluntary status (`pro_i`)

NH_INTERVENE_ENTER = PROACTIVE_KEEP  # 5 living combat armies to launch a fresh CHOAM/Governor base-kill intervention
NH_INTERVENE_HOLD = 3                # living combat armies to hold an active CHOAM/Governor intervention (prevents 4/5 flip-flop)
NH_DISRUPT_MIN_ARMIES = 3            # living combat armies to run level-1 `disrupt` village harassment vs CHOAM/Gov leader
NH_DISRUPT_CH_D = 45.0               # days: credible CHOAM CH_FINISH / elr horizon for level-1 `disrupt` fallback
NH_DISRUPT_CH_SH = 0.30              # CHOAM share ratio floor (30%) for level-1 `disrupt` fallback
NH_DISRUPT_GOV_D = 45.0              # days: credible Political CN_FINISH horizon for level-1 `disrupt` fallback
NH_DISRUPT_GOV_CHARTER_D = 25.0      # days: stricter CN_FINISH cap when CN_LIMIT == 'charter' (matches charter hold)
VT2_FREERIDE_ETA = 45.0              # days: max finish ETA for a freeriding rival to open a 2nd front during PLAN_LEVEL >= 2
VT2_RIVAL_ETA = 45.0                 # days: max REAL_ETA / CH_FINISH recognizing a live non-V_TGT contender as V_TGT2
VT2_RIVAL_CHOAM = 0.25               # CHOAM share ratio recognizing a live CHOAM contender as V_TGT2 (with live path)
VT2_RIVAL_CH_HI = 0.38               # CHOAM share ratio unconditionally recognizing a CHOAM contender as V_TGT2
VT2_MIN_ARMIES = 10                  # min living combat armies to open a 2nd-front freeride war during PLAN_LEVEL >= 2
VT2_SPARE_MIN = 3                    # min living combat armies with fresh SPARE_ARMY stamp to open a 2nd front during lvl >= 2
VT2_ALLY_RATIO = 0.5                 # do not promote active war ally c2 to V_TGT2 when tdl < c2_eta * 0.5
VT2_ALLY_TDL_MAX = 15.0              # ... or when tdl <= 15d and c2_eta > 25d (let ally keep fighting #1 threat)
VT2_ALLY_C2_MIN = 25.0
VT2_CRISIS_ETA = 15.0                # days: imminent finish crisis bypasses front_budget admission on V_TGT2
VT2_ALLY_HEG_EXEMPT = 27000.0        # Hegemony at or above which a #2 racer is never suppressed as an ally
VP_CLOSEOUT_ELR_D = 15.0             # days: leader real finish too short for a non-Phase-2 (ph < 2) base-kill
VP_CLOSEOUT_MARGIN_D = 5.0           # days: max own ETA lag (es <= el + 5d) to pivot from ph < 2 into Hegemony close-out
VP_CLOSEOUT_HEG = 27500.0            # Hegemony floor: close enough to 30k to release Authority/Solari/armies and close out


def _emit_vt2_budget_ok(fb, b, cx, helpers, st, fac, cand, bkd, v2_ec, v2_chf, ok_lbl, deny_lbl,
                        *, fb_r, fb_eta, cand_eta=None):
    """Gate non-at-war `V_TGT2` admission through `helpers['front_budget'](fac, cand, FC_URG_SEC)` (unless already at
    war with `fac` OR `cand`'s finish ETA <= `VT2_CRISIS_ETA` 15d) to prevent zombie `ST_LEADER` diplomacy blocks."""
    if not helpers or 'front_budget' not in helpers:
        fb.op('JAlways', offset=ok_lbl)
        return
    from rules.frontcap import FC_URG_SEC
    u = _uid('vtb')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, cand), offset=ok_lbl)
    if cand_eta is not None:
        fb.op('JSLte', a=cand_eta, b=b.const('f64', VT2_CRISIS_ETA), offset=ok_lbl)
    else:
        fb.op('Mov', dst=fb_eta, src=b.const('f64', ETA_MAX))
        _map_val(fb, b, cx, bkd, cand, u + 'ch', dst=fb_eta)
        fb.op('JSLte', a=fb_eta, b=b.const('f64', VT2_CRISIS_ETA), offset=ok_lbl)
        fb.label(u + 'ch')
        fb.op('JEq', a=v2_ec, b=b.const('i32', 0), offset=u + 'fb')
        _map_val(fb, b, cx, v2_chf, cand, u + 'fb', dst=fb_eta)
        fb.op('JSLte', a=fb_eta, b=b.const('f64', VT2_CRISIS_ETA), offset=ok_lbl)
        fb.label(u + 'fb')
    fb.op('Call3', dst=fb_r, fun=helpers['front_budget'], arg0=fac, arg1=cand, arg2=b.const('i32', FC_URG_SEC))
    fb.op('JSLte', a=fb_r, b=b.const('i32', 0), offset=deny_lbl)
    fb.op('JAlways', offset=ok_lbl)


def _emit_ally_defer(fb, b, cx, tdl, c2_eta, defer_lbl, *, lvl, c2, heg_on):
    """Jump to `defer_lbl` when primary target `tg` is much closer to winning than active war ally `c2`
    (`tdl < c2_eta * VT2_ALLY_RATIO` OR (`tdl <= VT2_ALLY_TDL_MAX` and `c2_eta > VT2_ALLY_C2_MIN`)),
    OR while in `disrupt:1` (`lvl == 1`) unless `c2` is strictly overtaking `tg` (`c2_eta < tdl`).
    Never suppresses a close #2 wincon threat (`c2_eta <= VT2_CRISIS_ETA` or `heg(c2) >= VT2_ALLY_HEG_EXEMPT`)."""
    u = _uid('vad')
    fb.op('JSLte', a=c2_eta, b=b.const('f64', VT2_CRISIS_ETA), offset=u + 'ok')
    fb.op('JEq', a=heg_on, b=b.const('i32', 0), offset=u + 'ratio')
    fb.op('JSGte', a=b.call('ent.Faction.getResource', c2, b.const('i32', 7)),
          b=b.const('f64', VT2_ALLY_HEG_EXEMPT), offset=u + 'ok')
    fb.label(u + 'ratio')
    fb.op('JNotEq', a=lvl, b=b.const('i32', 1), offset=u + 'n1')
    fb.op('JSGte', a=c2_eta, b=tdl, offset=defer_lbl)
    fb.label(u + 'n1')
    q = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=q, a=c2_eta, b=_ratio(fb, b, VT2_ALLY_RATIO))
    fb.op('JSLt', a=tdl, b=q, offset=defer_lbl)
    fb.op('JSGt', a=tdl, b=b.const('f64', VT2_ALLY_TDL_MAX), offset=u + 'ok')
    fb.op('JSGt', a=c2_eta, b=b.const('f64', VT2_ALLY_C2_MIN), offset=defer_lbl)
    fb.label(u + 'ok')


def emit_press_reach_gate(fb, b, cx, helpers, st, fac, ld, be, rl, clo, liv, rcr, lr, t, ob, reason,
                          vk_unr_b, vk_unr_t, vp_unr_t, vp_unr_cd, vp_dmg, rej_lbl):
    """Hegemony `press` reach gate: drop to `disrupt` (lvl 1) only after continuous true zero-reach (`REACH_ZERO_S`,
    `rcr <= 0`, `Pm <= 0`, not defending home) for `vp_unr_t` s. Once posts stop, retry the same undamaged base only
    if a new arrival is possible. Enforces an already-stamped `vk_unr_b[fac] == be` across route switches (e.g.
    `heg -> gov`) and refreshes `vk_unr_t` on every confirmed zero-reach post so cooldown does not expire early."""
    u = _uid('vpr')
    fb.op('JTrue', cond=clo, offset=u + 'rok')
    fb.op('JTrue', cond=liv, offset=u + 'rok')
    fb.op('JNull', reg=be, offset=u + 'rok')
    unrb, unrt = _global_map(fb, b, cx, vk_unr_b), _global_map(fb, b, cx, vk_unr_t)
    unrd, unrdt = _fac_map(fb, b, cx, VK_UNR_D, fac), _fac_map(fb, b, cx, VK_UNR_DT, fac)
    fb.op('JEq', a=b.call('haxe.ds.ObjectMap.get', unrb, fb.dyn(fac)), b=fb.dyn(be), offset=u + 'chk')
    _ne(fb, b, rl, 'heg', u + 'rok')
    fb.label(u + 'chk')
    fb.op('JSGt', a=rcr, b=b.const('f64', 0), offset=u + 'clr')
    fb.op('JSLt', a=rcr, b=b.const('f64', 0), offset=u + 'unk')
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.P_POST_B), fb.dyn(fac)),
          b=fb.dyn(be), offset=u + 'rs')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.P_POST_T), fac, t, u + 'rs', dst=ob)
    fb.op('JSGt', a=ob, b=b.const('f64', bks.BC_D_FRESH), offset=u + 'rs')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PM_POST), fac, u + 'rs', dst=ob)
    fb.op('JSGt', a=ob, b=b.const('f64', 0), offset=u + 'clr')
    fb.label(u + 'rs')
    # Confirmed zero-reach on an already-stamped base: refresh VK_UNR_T so the retry cooldown runs from the
    # latest zero-reach post instead of expiring immediately when rcr ages to -1 (Match #128).
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', unrb, fb.dyn(fac)), b=fb.dyn(be), offset=u + 'nh')
    b.call('haxe.ds.ObjectMap.set', unrt, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset=u + 'deny')
    fb.label(u + 'nh')
    hdef = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=hdef, fun=bks.build_home_defending(cx), arg0=fac)
    fb.op('JTrue', cond=hdef, offset=u + 'rok')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.REACH_ZERO_S), fac, t, u + 'rok', dst=ob)
    fb.op('JSLt', a=ob, b=b.const('f64', vp_unr_t), offset=u + 'rok')
    fb.op('JAlways', offset=u + 'stamp')
    fb.label(u + 'unk')
    fb.op('JSLte', a=lr, b=_ratio(fb, b, vp_dmg), offset=u + 'clr')
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', unrb, fb.dyn(fac)), b=fb.dyn(be), offset=u + 'clr')
    _age(fb, b, cx, unrt, fac, t, u + 'clr', dst=ob)
    fb.op('JSLt', a=ob, b=b.const('f64', 0), offset=u + 'clr')
    fb.op('JSLt', a=ob, b=b.const('f64', vp_unr_cd), offset=u + 'deny')
    emit_press_retry(fb, b, cx, helpers, st, fac, ld, be, t, u + 'clr_r', u + 'stamp')
    fb.label(u + 'stamp')
    if 'ndland' in helpers:
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', unrd, fb.dyn(be)), offset=u + 'sd')
        nd0 = fb.reg(cx.t('f64'))
        fb.op('Call2', dst=nd0, fun=helpers['ndland'], arg0=fac, arg1=be)
        b.call('haxe.ds.ObjectMap.set', unrd, fb.dyn(be), fb.dyn(nd0))
        fb.label(u + 'sd')
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', unrdt, fb.dyn(be)), offset=u + 'sdt')
        b.call('haxe.ds.ObjectMap.set', unrdt, fb.dyn(be), fb.dyn(t))
        fb.label(u + 'sdt')
    b.call('haxe.ds.ObjectMap.set', unrb, fb.dyn(fac), fb.dyn(be))
    b.call('haxe.ds.ObjectMap.set', unrt, fb.dyn(fac), fb.dyn(t))
    fb.label(u + 'deny')
    fb.op('Mov', dst=reason, src=fb.string('unreachable'))
    fb.op('JAlways', offset=rej_lbl)
    fb.label(u + 'clr')
    b.call('haxe.ds.ObjectMap.remove', unrd, fb.dyn(be))
    b.call('haxe.ds.ObjectMap.remove', unrdt, fb.dyn(be))
    fb.label(u + 'clr_r')
    b.call('haxe.ds.ObjectMap.remove', unrb, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', unrt, fb.dyn(fac))
    fb.label(u + 'rok')


def _emit_spare_ok(fb, b, cx, st, fac, ok_lbl, no_lbl):
    """Jump to `ok_lbl` when `fac` has genuine spare army capacity beyond its primary base-kill campaign (no active
    home-defense rally, >= VT2_MIN_ARMIES total living combat armies, and >= VT2_SPARE_MIN with fresh `SPARE_ARMY`
    stamps <= SPARE_FRESH); otherwise jump to `no_lbl`."""
    u = _uid('vsp')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(fac)), offset=no_lbl)
    arr, alen = _my_armies(fb, b, fac, no_lbl)
    tnow = b.field(st, 'time')
    spm = _global_map(fb, b, cx, bks.SPARE_ARMY)
    i, tot, sp = (fb.reg(cx.t('i32')) for _ in range(3))
    fb.op('Mov', dst=tot, src=b.const('i32', 0))
    fb.op('Mov', dst=sp, src=b.const('i32', 0))
    aq = fb.reg(cx.t('f64'))
    a = _army_loop(fb, b, arr, alen, i, u + 'lp', u + 'dn', transported=True)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u + 'lp')
    fb.op('Incr', dst=tot)
    _age(fb, b, cx, spm, a, tnow, u + 'lp', dst=aq)
    fb.op('JSGt', a=aq, b=b.const('f64', SPARE_FRESH), offset=u + 'lp')
    fb.op('Incr', dst=sp)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'dn')
    fb.op('JSLt', a=tot, b=b.const('i32', VT2_MIN_ARMIES), offset=no_lbl)
    fb.op('JSLt', a=sp, b=b.const('i32', VT2_SPARE_MIN), offset=no_lbl)
    fb.op('JAlways', offset=ok_lbl)


def _ne(fb, b, s, lit, skip):
    """Jump to `skip` unless String register `s` equals the literal `lit`."""
    fb.op('JNotEq', a=b.call('String.__compare', s, fb.dyn(fb.string(lit))), b=b.const('i32', 0), offset=skip)


def _when(fb, b, s, lit, sets):
    """If String register `s` equals `lit`: set each (String register, literal) of `sets`."""
    skip = _uid('vwh')
    _ne(fb, b, s, lit, skip)
    for r_, text in sets:
        fb.op('Mov', dst=r_, src=fb.string(text))
    fb.label(skip)


def _map_str(fb, b, m, key, dst, missing):
    """dst (String register) = map `m`[key]; jump to `missing` when absent."""
    v = b.call('haxe.ds.ObjectMap.get', m, fb.dyn(key))
    fb.op('JNull', reg=v, offset=missing)
    fb.op('Mov', dst=dst, src=b.cast(v, 'String'))


def _emit_travel_d(fb, b, cx, fac, cbe, dst, vp_asm_min_d, vp_asm_d):
    """dst (f64) = remaining walk days from staging (or own main base) to `cbe`, clamped to [vp_asm_min_d, vp_asm_d]."""
    u = _uid('vtr')
    fb.op('Mov', dst=dst, src=_ratio(fb, b, vp_asm_min_d))
    fb.op('JNull', reg=cbe, offset=u + 'd')
    fb.op('JNull', reg=fac, offset=u + 'd')
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=se)
    stv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STAGING), fb.dyn(fac))
    fb.op('JNull', reg=stv, offset=u + 'mb')
    fb.op('Mov', dst=se, src=b.cast(stv, 'ent.Entity'))
    fb.op('JAlways', offset=u + 'go')
    fb.label(u + 'mb')
    mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb, offset=u + 'd')
    fb.op('Mov', dst=se, src=mb)
    fb.label(u + 'go')
    fb.op('JNull', reg=se, offset=u + 'd')
    dd_ = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dd_, src=b.call('ent.Entity.getDistTo', se, cbe))
    fb.op('JSLte', a=dd_, b=b.const('f64', 0), offset=u + 'd')
    fb.op('SDiv', dst=dd_, a=dd_, b=b.const('f64', float(CONTEST_SPD * DAY * KILL_DAYS_DIV)))
    fb.op('JSLt', a=dd_, b=_ratio(fb, b, vp_asm_min_d), offset=u + 'd')
    fb.op('Mov', dst=dst, src=dd_)
    fb.op('JSLte', a=dst, b=_ratio(fb, b, vp_asm_d), offset=u + 'd')
    fb.op('Mov', dst=dst, src=_ratio(fb, b, vp_asm_d))
    fb.label(u + 'd')


def emit_heg_press_deadline(fb, b, cx, fac, be, inc, clo, liv, landing, deadline, cost, crisis_d, reason, reject):
    """Keep the last-chance margin waiver, but never borrow travel time from the KEEP discount.
    A Phase-2 march on our bound base already has troops in transit. Leave its abort to the campaign.
    Dec 31, g7490: Fremen kept mustering for a 9-day strike with 1 day left to stop Smugglers."""
    u = _uid('vhp')
    fb.op('JTrue', cond=clo, offset=u + 'done')
    fb.op('JTrue', cond=liv, offset=u + 'done')
    fb.op('JSGt', a=deadline, b=b.const('f64', crisis_d), offset=u + 'done')
    fb.op('JSLte', a=landing, b=deadline, offset=u + 'fit')
    _ne(fb, b, inc, 'intervene', u + 'miss')
    fb.op('JNull', reg=be, offset=u + 'miss')
    bound = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAMP_BASE), fb.dyn(fac))
    fb.op('JNotEq', a=bound, b=fb.dyn(be), offset=u + 'miss')
    phase = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PHASE), be, u + 'miss', typ='i32')
    fb.op('JEq', a=phase, b=b.const('i32', 2), offset=u + 'done')
    fb.label(u + 'miss')
    fb.op('Mov', dst=reason, src=fb.string('arrival'))
    fb.op('JAlways', offset=reject)
    fb.label(u + 'fit')
    # KILL_FIT also uses this cost to bound how long we can wait for operations.
    fb.op('JSGte', a=cost, b=landing, offset=u + 'done')
    fb.op('Mov', dst=cost, src=landing)
    fb.label(u + 'done')


def emit_heg_closeout_ok(fb, b, cx, fac, cur, el, es, elr, routes, ok_lbl):
    """Endgame Hegemony close-out pivot: jump to `ok_lbl` (`accelerate`) when Hegemony victory is enabled,
    the leader's real finish `elr <= VP_CLOSEOUT_ELR_D` (too short for a ph < 2 base-kill to land), our own
    Hegemony is right at the finish line (`>= VP_CLOSEOUT_HEG`) with a close finish (`es < ETA_MAX` and
    `es <= el + VP_CLOSEOUT_MARGIN_D`), and we are NOT already in a Phase-2 (`go`/`kstrike`) wave on `cur`."""
    u = _uid('vhc')
    rbit = fb.reg(cx.t('i32'))
    fb.op('And', dst=rbit, a=routes, b=b.const('i32', 1))
    fb.op('JEq', a=rbit, b=b.const('i32', 0), offset=u + 'no')
    fb.op('JSGt', a=elr, b=b.const('f64', VP_CLOSEOUT_ELR_D), offset=u + 'no')
    fb.op('JSGte', a=es, b=b.const('f64', ETA_MAX), offset=u + 'no')
    lim = fb.reg(cx.t('f64'))
    fb.op('Add', dst=lim, a=el, b=b.const('f64', VP_CLOSEOUT_MARGIN_D))
    fb.op('JSGt', a=es, b=lim, offset=u + 'no')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', 7)),
          b=b.const('f64', VP_CLOSEOUT_HEG), offset=u + 'no')
    fb.op('JNull', reg=cur, offset=ok_lbl)
    cbe = bks.camp_base(fb, b, cx, fac, cur, ok_lbl)
    phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cbe))
    fb.op('JNull', reg=phv, offset=ok_lbl)
    phi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=phi, src=phv)
    fb.op('JEq', a=phi, b=b.const('i32', 2), offset=u + 'no')
    fb.op('JAlways', offset=ok_lbl)
    fb.label(u + 'no')


def emit_obs_deadline(fb, b, cx, st, rl, t, elr):
    """Normalize `CH_NONE` (99) vs `ETA_MAX` (999) and age `elr` (f64 days) by the route observation timestamp
    (`chtk[st.choamMarket]` for `choam`, `cntk[st.landsraad]` for `gov`) using `DAY` once, clamped >= 0."""
    u = _uid('vod')
    ov = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=ov)
    _ne(fb, b, rl, 'choam', u + 'nch')
    fb.op('JSLt', a=elr, b=b.const('f64', CH_NONE), offset=u + 'cha')
    fb.op('Mov', dst=elr, src=b.const('f64', ETA_MAX))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'cha')
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=u + 'd')
    fb.op('Mov', dst=ov, src=b.call('haxe.ds.ObjectMap.get', _throttle_map(fb, b, cx, 'chtk'), fb.dyn(mkt)))
    fb.op('JNull', reg=ov, offset=u + 'd')
    fb.op('JAlways', offset=u + 'age')
    fb.label(u + 'nch')
    _ne(fb, b, rl, 'gov', u + 'd')
    fb.op('JSGte', a=elr, b=b.const('f64', ETA_MAX), offset=u + 'd')
    lm = b.field(st, 'landsraad')
    fb.op('JNull', reg=lm, offset=u + 'd')
    fb.op('Mov', dst=ov, src=b.call('haxe.ds.ObjectMap.get', _throttle_map(fb, b, cx, 'cntk'), fb.dyn(lm)))
    fb.op('JNull', reg=ov, offset=u + 'd')
    fb.label(u + 'age')
    ot = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ot, src=ov)
    fb.op('Sub', dst=ot, a=t, b=ot)
    fb.op('JSLte', a=ot, b=b.const('f64', 0), offset=u + 'd')
    fb.op('SDiv', dst=ot, a=ot, b=b.const('f64', DAY))
    fb.op('Sub', dst=elr, a=elr, b=ot)
    fb.op('JSGte', a=elr, b=b.const('f64', 0), offset=u + 'd')
    fb.op('Mov', dst=elr, src=b.const('f64', 0))
    fb.label(u + 'd')


def clear_ej(fb, b, cx, fac):
    """Remove all rejected-kill deadline bound maps (`VK_EJ_MAPS`) for faction `fac`."""
    fd = fb.dyn(fac)
    for m_ in VK_EJ_MAPS:
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, m_), fd)


def _route_metric(fb, b, cx, st, ldr, rl, dst):
    """dst (f64) = route-specific progress metric of `ldr` for `VK_EH` refresh (Hegemony for `heg`, CHOAM share ratio
    for `choam`, 0 otherwise)."""
    u = _uid('vrm')
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    fb.op('JNull', reg=ldr, offset=u + 'd')
    _ne(fb, b, rl, 'heg', u + 'ch')
    fb.op('Mov', dst=dst, src=b.call('ent.Faction.getResource', ldr, b.const('i32', 7)))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'ch')
    _ne(fb, b, rl, 'choam', u + 'd')
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=u + 'd')
    fb.op('Mov', dst=dst, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, ldr))
    fb.label(u + 'd')


def emit_ej_record(fb, b, cx, st, fac, ldr, rl, t, elr):
    """Record a rejected-kill deadline bound keyed by `(ldr, rl)` with route-appropriate refresh metric."""
    u = _uid('vejr')
    fb.op('JNull', reg=ldr, offset=u + 'd')
    fd = fb.dyn(fac)
    met = fb.reg(cx.t('f64'))
    _route_metric(fb, b, cx, st, ldr, rl, met)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_EJ), fd, fb.dyn(elr))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_ET), fd, fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_EH), fd, fb.dyn(met))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_EO), fd, fb.dyn(ldr))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VK_ER), fd, fb.dyn(rl))
    fb.label(u + 'd')


def emit_ej_bound(fb, b, cx, st, fac, ldr, rl, t, elr, skip_lbl):
    """Apply the aged rejected-kill finish bound (`VK_EJ`) to `elr` ONLY when opponent (`VK_EO == ldr`) AND route
    (`VK_ER == rl`) match; clear stale bounds immediately on opponent/route change, lost route progress (`heg` / `choam`),
    expiry (`efj <= 0`), or Governor charter reset (`elr > efj + VK_GOV_JUMP_D`)."""
    u = _uid('vejb')
    fb.op('JNull', reg=ldr, offset=skip_lbl)
    efj, eft, efh, met = (fb.reg(cx.t('f64')) for _ in range(4))
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_EJ), fac, skip_lbl, dst=efj)
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_ET), fac, u + 'clr', dst=eft)
    _map_val(fb, b, cx, _global_map(fb, b, cx, VK_EH), fac, u + 'clr', dst=efh)
    eov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VK_EO), fb.dyn(fac))
    fb.op('JNull', reg=eov, offset=u + 'clr')
    fb.op('JNotEq', a=b.cast(eov, 'ent.Faction'), b=ldr, offset=u + 'clr')
    erv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VK_ER), fb.dyn(fac))
    fb.op('JNull', reg=erv, offset=u + 'clr')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(erv, 'String'), fb.dyn(rl)), b=b.const('i32', 0), offset=u + 'clr')
    # Route-appropriate refresh test (never test lost Hegemony for CHOAM or Governor!)
    _ne(fb, b, rl, 'gov', u + 'met')
    fb.op('JAlways', offset=u + 'age')
    fb.label(u + 'met')
    _route_metric(fb, b, cx, st, ldr, rl, met)
    fb.op('JSLt', a=met, b=efh, offset=u + 'clr')
    fb.label(u + 'age')
    fb.op('Sub', dst=eft, a=t, b=eft)
    fb.op('JSGte', a=eft, b=b.const('f64', 0), offset=u + 'dt0')
    fb.op('Mov', dst=eft, src=b.const('f64', 0))
    fb.label(u + 'dt0')
    fb.op('SDiv', dst=eft, a=eft, b=b.const('f64', DAY))
    fb.op('Sub', dst=efj, a=efj, b=eft)
    fb.op('JSLte', a=efj, b=b.const('f64', 0), offset=u + 'clr')
    _ne(fb, b, rl, 'gov', u + 'cap')
    fb.op('Add', dst=met, a=efj, b=b.const('f64', VK_GOV_JUMP_D))
    fb.op('JSGt', a=elr, b=met, offset=u + 'clr')
    fb.label(u + 'cap')
    fb.op('JSGte', a=efj, b=elr, offset=skip_lbl)
    fb.op('Mov', dst=elr, src=efj)
    fb.op('JAlways', offset=skip_lbl)
    fb.label(u + 'clr')
    clear_ej(fb, b, cx, fac)


def emit_nh_intervene_ok(fb, b, cx, fac, cur, rl, inc, lr, vtgt, out_pcnt, out_ok):
    """Single non-hegemony (`choam` / `gov`) intervention readiness check with incumbent continuity:
    - Fresh entry requires `out_pcnt >= NH_INTERVENE_ENTER` (5 combat armies).
    - Active `intervene` incumbent on THIS exact target `cur` holds down to `NH_INTERVENE_HOLD` (3) when home-safe and
      non-bankrupt (`sol >= 0` or `sol_net >= 0` or `lr <= PROACTIVE_DMG_HOLD_HP`), and down to `PROACTIVE_KEEP_DMG` (1)
      when the target base is visibly damaged (`lr <= PROACTIVE_DMG_HOLD_HP`), solvent (`sol >= 0` and `sol_net >= 0`),
      and home-safe (matching `vproact`'s continuity and eliminating 4/5/4/5 -> lvl 1/2/1/2 churn)."""
    u = _uid('vnh')
    fb.op('Mov', dst=out_pcnt, src=b.const('i32', 0))
    fb.op('Bool', dst=out_ok, value=False)
    _ne(fb, b, rl, 'choam', u + 'gv')
    fb.op('JAlways', offset=u + 'rt')
    fb.label(u + 'gv')
    _ne(fb, b, rl, 'gov', u + 'd')
    fb.label(u + 'rt')
    fb.op('Mov', dst=out_pcnt, src=_own_combat_count(fb, b, cx, fac))
    fb.op('JSLt', a=out_pcnt, b=b.const('i32', NH_INTERVENE_ENTER), offset=u + 'inc')
    fb.op('JAlways', offset=u + 'unr')
    fb.label(u + 'inc')
    _ne(fb, b, inc, 'intervene', u + 'd')
    tv = b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(fac))
    fb.op('JNull', reg=tv, offset=u + 'd')
    fb.op('JNotEq', a=b.cast(tv, 'ent.Faction'), b=cur, offset=u + 'd')
    fb.op('JSLt', a=out_pcnt, b=b.const('i32', PROACTIVE_KEEP_DMG), offset=u + 'd')
    cx_h = getattr(cx, 'helpers', None) or {}
    if 'threat' in cx_h and 'forecast' in cx_h:
        bks.own_base_siege(fb, b, cx, fac, u + 'd')
    sol = fb.reg(cx.t('f64'))
    snet = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sol, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)))
    fb.op('Mov', dst=snet, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)))
    fb.op('JSLt', a=out_pcnt, b=b.const('i32', NH_INTERVENE_HOLD), offset=u + 'dmg')
    fb.op('JSLte', a=lr, b=_ratio(fb, b, PROACTIVE_DMG_HOLD_HP), offset=u + 'unr')
    fb.op('JSGte', a=sol, b=b.const('f64', 0), offset=u + 'unr')
    fb.op('JSLt', a=snet, b=b.const('f64', 0), offset=u + 'd')
    fb.op('JAlways', offset=u + 'unr')
    fb.label(u + 'dmg')
    fb.op('JSGt', a=lr, b=_ratio(fb, b, PROACTIVE_DMG_HOLD_HP), offset=u + 'd')
    fb.op('JSLt', a=sol, b=b.const('f64', 0), offset=u + 'd')
    fb.op('JSLt', a=snet, b=b.const('f64', 0), offset=u + 'd')
    fb.label(u + 'unr')
    # Enforce an already-stamped unreachable ban (`VK_UNR_B[fac] == be`) on non-hegemony routes (`gov`/`choam`)
    # so switching `heg -> gov` cannot bounce back into `intervene:2` via `v_nhg_iv`, while still letting
    # `emit_press_retry` reopen when a force can reach the same base.
    fb.op('JNull', reg=cur, offset=u + 'ok')
    ube = bks.camp_base(fb, b, cx, fac, cur, u + 'ok')
    unrb, unrt = _global_map(fb, b, cx, VK_UNR_B), _global_map(fb, b, cx, VK_UNR_T)
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', unrb, fb.dyn(fac)), b=fb.dyn(ube), offset=u + 'ok')
    fb.op('JSLte', a=lr, b=_ratio(fb, b, _VP_DAMAGED), offset=u + 'uclr_all')
    ust = _state(fb, b, cx)
    fb.op('JNull', reg=ust, offset=u + 'ok')
    ut = b.field(ust, 'time')
    uage = fb.reg(cx.t('f64'))
    _age(fb, b, cx, unrt, fac, ut, u + 'uclr_all', dst=uage)
    fb.op('JSLt', a=uage, b=b.const('f64', 0), offset=u + 'uclr_all')
    fb.op('JSLt', a=uage, b=b.const('f64', bks.REACH_FRESH), offset=u + 'd')
    cx_h2 = getattr(cx, 'helpers', None) or {}
    if 'press_force' in cx_h2:
        emit_press_retry(fb, b, cx, cx_h2, ust, fac, cur, ube, ut, u + 'uclr_r', u + 'ustp')
        fb.label(u + 'ustp')
        b.call('haxe.ds.ObjectMap.set', unrt, fb.dyn(fac), fb.dyn(ut))
        fb.op('JAlways', offset=u + 'd')
    else:
        fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'uclr_all')
    b.call('haxe.ds.ObjectMap.remove', _fac_map(fb, b, cx, VK_UNR_D, fac), fb.dyn(ube))
    b.call('haxe.ds.ObjectMap.remove', _fac_map(fb, b, cx, VK_UNR_DT, fac), fb.dyn(ube))
    fb.label(u + 'uclr_r')
    b.call('haxe.ds.ObjectMap.remove', unrb, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', unrt, fb.dyn(fac))
    fb.label(u + 'ok')
    fb.op('Bool', dst=out_ok, value=True)
    fb.label(u + 'd')


def emit_nh_disrupt_ok(fb, b, cx, st, fac, cur, rl, elr, routes, ok_lbl):
    """Jump to `ok_lbl` (`resp = 'disrupt'`, `PLAN_LEVEL = 1`) when level-2 `intervene` against a credible CHOAM
    (`chfin <= 45d` or `elr <= 45d` or `choam >= 30%`, only reached when no funded CHOAM block exists) or Political
    (sitting Governor, OR `cnfin <= 45d` AND (`CN_LIMIT != 'charter'` OR `cnfin <= 25d`)) leader was blocked, `fac` is
    not under active `own_base_siege`, and `fac` has >= `NH_DISRUPT_MIN_ARMIES` (3) living combat armies for safe
    border/village harassment (no Phase-2 Main Base raze)."""
    u = _uid('vnd')
    fb.op('JNull', reg=cur, offset=u + 'no')
    fb.op('JEq', a=cur, b=fac, offset=u + 'no')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', cur), offset=u + 'no')
    cx_h = getattr(cx, 'helpers', None) or {}
    if 'threat' in cx_h and 'forecast' in cx_h:
        bks.own_base_siege(fb, b, cx, fac, u + 'no')
    val = fb.reg(cx.t('f64'))
    rbit = fb.reg(cx.t('i32'))
    zi = b.const('i32', 0)
    _ne(fb, b, rl, 'choam', u + 'gv')
    fb.op('And', dst=rbit, a=routes, b=b.const('i32', 2))
    fb.op('JEq', a=rbit, b=zi, offset=u + 'no')
    fb.op('JSLte', a=elr, b=b.const('f64', NH_DISRUPT_CH_D), offset=u + 'arm')
    _map_val(fb, b, cx, _global_map(fb, b, cx, CH_FINISH), cur, u + 'csh', dst=val)
    fb.op('JSLte', a=val, b=b.const('f64', NH_DISRUPT_CH_D), offset=u + 'arm')
    fb.label(u + 'csh')
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=u + 'no')
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset=u + 'no')
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', mkt, cur), offset=u + 'no')
    fb.op('Mov', dst=val, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, cur))
    fb.op('JSGte', a=val, b=_ratio(fb, b, NH_DISRUPT_CH_SH), offset=u + 'arm')
    fb.op('JAlways', offset=u + 'no')
    fb.label(u + 'gv')
    _ne(fb, b, rl, 'gov', u + 'no')
    fb.op('And', dst=rbit, a=routes, b=b.const('i32', 4))
    fb.op('JEq', a=rbit, b=zi, offset=u + 'no')
    rmgr = b.field(st, 'resolutions')
    fb.op('JNull', reg=rmgr, offset=u + 'gfin')
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    gi = b.field(gm, 'inst')
    fb.op('JNull', reg=gi, offset=u + 'gfin')
    fb.op('JEq', a=b.call('logic.state.ResolutionManager.getCharterOwner', rmgr,
                          b.call('Game.getGovernorKind', gi)), b=cur, offset=u + 'arm')
    fb.label(u + 'gfin')
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_FINISH), cur, u + 'no', dst=val)
    fb.op('JSGt', a=val, b=b.const('f64', NH_DISRUPT_GOV_D), offset=u + 'no')
    glim = fb.reg(cx.t('String'))
    _map_str(fb, b, _global_map(fb, b, cx, CN_LIMIT), cur, glim, u + 'arm')
    _ne(fb, b, glim, 'charter', u + 'arm')
    fb.op('JSGt', a=val, b=b.const('f64', NH_DISRUPT_GOV_CHARTER_D), offset=u + 'no')
    fb.label(u + 'arm')
    acnt = _own_combat_count(fb, b, cx, fac)
    fb.op('JSGte', a=acnt, b=b.const('i32', NH_DISRUPT_MIN_ARMIES), offset=ok_lbl)
    fb.label(u + 'no')


def emit_tgt2_and_trn(fb, b, cx, helpers, st, sk, fac, tg, cur, thr, trl, tdl, resp, lvl, pro_i, ndc, did, nrk, bkd, routes):
    """Update `V_TGT2` with explicit add/clear reason `t2r`, persist `(VT_THR, VT_RT, VT_PRO)`, and emit a sparse
    `vtrn` transition row whenever `(thr, trl, pro_i, V_TGT2)` changes under the same `did` (`ndc == False`).
    Returns `(nt2, t2r)` for inclusion in `vdec` / `vplan`."""
    u = _uid('vt2')
    fd = fb.dyn(fac)
    vt2 = _global_map(fb, b, cx, bks.V_TGT2)
    ot2 = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=ot2)
    ot2v = b.call('haxe.ds.ObjectMap.get', vt2, fd)
    fb.op('JNull', reg=ot2v, offset=u + 'ot2')
    fb.op('Mov', dst=ot2, src=b.cast(ot2v, 'ent.Faction'))
    fb.label(u + 'ot2')
    b.call('haxe.ds.ObjectMap.remove', vt2, fd)
    nt2 = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=nt2)
    t2r = fb.reg(cx.t('String'))
    fb.op('Mov', dst=t2r, src=fb.string('none'))
    fb.op('JNotEq', a=routes, b=b.const('i32', 0), offset=u + 'r')
    fb.op('Mov', dst=t2r, src=fb.string('dom'))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'r')
    fb.op('JNotNull', reg=tg, offset=u + 'tg')
    fb.op('Mov', dst=t2r, src=fb.string('notgt'))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'tg')
    fb.op('JSGte', a=lvl, b=b.const('i32', 1), offset=u + 'lv')
    fb.op('Mov', dst=t2r, src=fb.string('lvl0'))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'lv')
    v2_heg = fb.reg(cx.t('i32'))
    fb.op('And', dst=v2_heg, a=routes, b=b.const('i32', 1))
    v2_ec = fb.reg(cx.t('i32'))
    fb.op('And', dst=v2_ec, a=routes, b=b.const('i32', 2))
    v2_mkt = b.field(st, 'choamMarket')
    v2_chf = _global_map(fb, b, cx, CH_FINISH)
    c_vch, c_vchh = _ratio(fb, b, VT2_RIVAL_CHOAM), _ratio(fb, b, VT2_RIVAL_CH_HI)
    c2 = fb.reg(cx.t('ent.Faction'))
    h2a, h2b = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    v2_fbr, v2_fbe = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    for mp_ in (bks.LEADER, bks.RIVAL):
        nx_ = _uid('vt2n')
        fb.op('Mov', dst=c2, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mp_), sk), 'ent.Faction'))
        fb.op('JNull', reg=c2, offset=nx_)
        fb.op('JEq', a=c2, b=fac, offset=nx_)
        fb.op('JEq', a=c2, b=tg, offset=nx_)
        if mp_ == bks.RIVAL:
            ok_ = _uid('vt2k')
            al_ = _uid('vt2a')
            ch_ = _uid('vt2c')
            ch_sh = _uid('vt2cs')
            fr_ = _uid('vt2f')
            fr_ch = _uid('vt2fc')
            fr_sp = _uid('vt2fs')
            fr_no = _uid('vt2x')
            fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, c2, tg), offset=fr_)
            fb.op('JEq', a=v2_heg, b=b.const('i32', 0), offset=u + 'ally_eta')
            fb.op('Mov', dst=h2a, src=b.call('ent.Faction.getResource', c2, b.const('i32', 7)))
            fb.op('Mov', dst=h2b, src=b.call('ent.Faction.getResource', tg, b.const('i32', 7)))
            fb.op('JSLt', a=h2a, b=h2b, offset=u + 'ally_eta')
            fb.op('Mov', dst=t2r, src=fb.string('heg'))
            fb.op('JSGte', a=h2a, b=b.const('f64', LATE_HEG * LATE_KEEP), offset=ok_)
            dv2h = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(c2))
            fb.op('JNull', reg=dv2h, offset=u + 'ally_eta')
            fb.op('SafeCast', dst=h2b, src=dv2h)
            fb.op('JSLte', a=h2b, b=b.const('f64', VT2_RIVAL_ETA), offset=ok_)
            fb.label(u + 'ally_eta')
            dv2 = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(c2))
            fb.op('JNull', reg=dv2, offset=ch_)
            fb.op('SafeCast', dst=h2a, src=dv2)
            fb.op('JSGte', a=h2a, b=b.const('f64', ETA_MAX), offset=ch_)
            _emit_ally_defer(fb, b, cx, tdl, h2a, ch_, lvl=lvl, c2=c2, heg_on=v2_heg)
            fb.op('Mov', dst=t2r, src=fb.string('urg'))
            fb.op('JSLte', a=h2a, b=b.const('f64', VT2_RIVAL_ETA), offset=ok_)
            fb.op('Mov', dst=t2r, src=fb.string('fast'))
            dv1 = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(tg))
            fb.op('JNull', reg=dv1, offset=ok_)
            fb.op('SafeCast', dst=h2b, src=dv1)
            fb.op('JSLte', a=h2a, b=h2b, offset=ok_)
            fb.label(ch_)
            # Live CHOAM contender (Economy enabled): CH_FINISH <= 45d, or >= 25% with live finish (< CH_NONE) / >= 38%.
            fb.op('JEq', a=v2_ec, b=b.const('i32', 0), offset=al_)
            fb.op('Mov', dst=h2b, src=b.const('f64', ETA_MAX))
            _map_val(fb, b, cx, v2_chf, c2, ch_sh, dst=h2b)
            fb.op('JSGt', a=h2b, b=b.const('f64', VT2_RIVAL_ETA), offset=ch_sh)
            _emit_ally_defer(fb, b, cx, tdl, h2b, ch_sh, lvl=lvl, c2=c2, heg_on=v2_heg)
            fb.op('Mov', dst=t2r, src=fb.string('choam'))
            fb.op('JAlways', offset=ok_)
            fb.label(ch_sh)
            fb.op('JNull', reg=v2_mkt, offset=al_)
            fb.op('Mov', dst=h2a, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', v2_mkt, c2))
            fb.op('JSLt', a=h2a, b=c_vch, offset=al_)
            fb.op('Mov', dst=t2r, src=fb.string('choam'))
            fb.op('JSGte', a=h2a, b=c_vchh, offset=ok_)
            fb.op('JSGte', a=h2b, b=b.const('f64', CH_NONE), offset=al_)
            _emit_ally_defer(fb, b, cx, tdl, h2b, al_, lvl=lvl, c2=c2, heg_on=v2_heg)
            fb.op('JAlways', offset=ok_)
            fb.label(al_)
            fb.op('Mov', dst=t2r, src=fb.string('ally'))
            fb.op('JAlways', offset=nx_)
            fb.label(fr_)
            # Freeriding rival (c2 not at war with tg): at lvl >= 2 (all-in base kill on tg), do not open a new
            # 2nd-front rear war unless c2 has an urgent finish ETA (<= VT2_FREERIDE_ETA) AND fac has genuine spare
            # army capacity; keep tracking if already at war with c2 or below lvl 2.
            fb.op('Mov', dst=t2r, src=fb.string('freeride'))
            fb.op('JSLt', a=lvl, b=b.const('i32', 2), offset=ok_)
            fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, c2), offset=ok_)
            dvf = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(c2))
            fb.op('JNull', reg=dvf, offset=fr_ch)
            fb.op('SafeCast', dst=h2a, src=dvf)
            fb.op('JSLte', a=h2a, b=b.const('f64', VT2_FREERIDE_ETA), offset=fr_sp)
            fb.label(fr_ch)
            fb.op('JEq', a=v2_ec, b=b.const('i32', 0), offset=fr_no)
            _map_val(fb, b, cx, v2_chf, c2, fr_no, dst=h2a)
            fb.op('JSGt', a=h2a, b=b.const('f64', VT2_FREERIDE_ETA), offset=fr_no)
            fb.label(fr_sp)
            _emit_spare_ok(fb, b, cx, st, fac, ok_, fr_no)
            fb.label(fr_no)
            fb.op('Mov', dst=t2r, src=fb.string('defer'))
            fb.op('JAlways', offset=nx_)
            fb.label(ok_)
        else:
            fb.op('Mov', dst=t2r, src=fb.string('lead'))
        cm_, bd_ = _uid('vt2m'), _uid('vt2b')
        _emit_vt2_budget_ok(fb, b, cx, helpers, st, fac, c2, bkd, v2_ec, v2_chf, cm_, bd_, fb_r=v2_fbr, fb_eta=v2_fbe)
        fb.label(bd_)
        fb.op('Mov', dst=t2r, src=fb.string('budget'))
        fb.op('JAlways', offset=nx_)
        fb.label(cm_)
        fb.op('Mov', dst=nt2, src=c2)
        b.call('haxe.ds.ObjectMap.set', vt2, fd, fb.dyn(c2))
        fb.op('JAlways', offset=u + 'd')
        fb.label(nx_)
    # Fallback scan when neither `bkl` nor `RIVAL` yielded `V_TGT2` (e.g. 3-way race or held target): pick the most
    # urgent live rival != fac, != tg with REAL_ETA <= 45d or live CHOAM threat (CH_FINISH <= 45d, or >= 25% active / >= 38%).
    v2_fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=v2_fs, offset=u + 'd')
    v2_bst, v2_x = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    v2_bd, v2_bs, v2_xd, v2_xch, v2_xsh = (fb.reg(cx.t('f64')) for _ in range(5))
    v2_k = fb.reg(cx.t('i32'))
    fb.op('Null', dst=v2_bst)
    fb.op('Mov', dst=v2_bd, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=v2_bs, src=b.const('f64', 0))
    fb.op('Mov', dst=v2_k, src=b.const('i32', 0))
    b.loop_head(u + 'fl')
    fb.op('JSGte', a=v2_k, b=b.field(v2_fs, 'length'), offset=u + 'fd')
    fb.op('Mov', dst=v2_x, src=b.cast(b.call('hl.types.ArrayObj.getDyn', v2_fs, v2_k), 'ent.Faction'))
    fb.op('Incr', dst=v2_k)
    fb.op('JNull', reg=v2_x, offset=u + 'fl')
    fb.op('JEq', a=v2_x, b=fac, offset=u + 'fl')
    fb.op('JEq', a=v2_x, b=tg, offset=u + 'fl')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', v2_x), offset=u + 'fl')
    fb.op('Mov', dst=v2_xd, src=b.const('f64', ETA_MAX))
    _map_val(fb, b, cx, bkd, v2_x, u + 'fe', dst=v2_xd)
    fb.label(u + 'fe')
    fb.op('Mov', dst=v2_xch, src=b.const('f64', ETA_MAX))
    fb.op('Mov', dst=v2_xsh, src=b.const('f64', 0))
    fb.op('JEq', a=v2_ec, b=b.const('i32', 0), offset=u + 'fc')
    _map_val(fb, b, cx, v2_chf, v2_x, u + 'fcs', dst=v2_xch)
    fb.label(u + 'fcs')
    fb.op('JNull', reg=v2_mkt, offset=u + 'fc')
    fb.op('Mov', dst=v2_xsh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', v2_mkt, v2_x))
    fb.label(u + 'fc')
    fb.op('JSGte', a=v2_xch, b=b.const('f64', CH_NONE), offset=u + 'fm')
    fb.op('JSGte', a=v2_xch, b=v2_xd, offset=u + 'fm')
    fb.op('Mov', dst=v2_xd, src=v2_xch)
    fb.label(u + 'fm')
    fb.op('JSLte', a=v2_xd, b=b.const('f64', VT2_RIVAL_ETA), offset=u + 'fok')
    fb.op('JEq', a=v2_ec, b=b.const('i32', 0), offset=u + 'fl')
    fb.op('JSLt', a=v2_xsh, b=c_vch, offset=u + 'fl')
    fb.op('JSLt', a=v2_xch, b=b.const('f64', CH_NONE), offset=u + 'fok')
    fb.op('JSLt', a=v2_xsh, b=c_vchh, offset=u + 'fl')
    fb.label(u + 'fok')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, v2_x, tg), offset=u + 'fok2')
    fb.op('JSGte', a=v2_xsh, b=c_vchh, offset=u + 'fok2')
    _emit_ally_defer(fb, b, cx, tdl, v2_xd, u + 'fl', lvl=lvl, c2=v2_x, heg_on=v2_heg)
    fb.label(u + 'fok2')
    fb.op('JNull', reg=v2_bst, offset=u + 'ftk')
    fb.op('JSLt', a=v2_xd, b=v2_bd, offset=u + 'ftk')
    fb.op('JSGt', a=v2_xd, b=v2_bd, offset=u + 'fl')
    fb.op('JSLte', a=v2_xsh, b=v2_bs, offset=u + 'fl')
    fb.label(u + 'ftk')
    fb.op('Mov', dst=v2_bst, src=v2_x)
    fb.op('Mov', dst=v2_bd, src=v2_xd)
    fb.op('Mov', dst=v2_bs, src=v2_xsh)
    fb.op('JAlways', offset=u + 'fl')
    fb.label(u + 'fd')
    fb.op('JNull', reg=v2_bst, offset=u + 'd')
    fb.op('JSLt', a=lvl, b=b.const('i32', 2), offset=u + 'fgo')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, v2_bst), offset=u + 'fgo')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, v2_bst, tg), offset=u + 'fgo')
    _emit_spare_ok(fb, b, cx, st, fac, u + 'fgo', u + 'fdf')
    fb.label(u + 'fdf')
    fb.op('Mov', dst=t2r, src=fb.string('defer'))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'fgo')
    _emit_vt2_budget_ok(fb, b, cx, helpers, st, fac, v2_bst, bkd, v2_ec, v2_chf, u + 'fcm', u + 'fbd',
                        fb_r=v2_fbr, fb_eta=v2_fbe, cand_eta=v2_bd)
    fb.label(u + 'fbd')
    fb.op('Mov', dst=t2r, src=fb.string('budget'))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'fcm')
    fb.op('Mov', dst=t2r, src=fb.string('contend'))
    fb.op('Mov', dst=nt2, src=v2_bst)
    b.call('haxe.ds.ObjectMap.set', vt2, fd, fb.dyn(v2_bst))
    fb.label(u + 'd')
    # Read prior attribution state, update it, and emit a sparse `vtrn` when anything changed under the same `did`.
    tm_thr, tm_rt, tm_pro = (_global_map(fb, b, cx, n) for n in (VT_THR, VT_RT, VT_PRO))
    othr = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=othr)
    othv = b.call('haxe.ds.ObjectMap.get', tm_thr, fd)
    fb.op('JNull', reg=othv, offset=u + 'oth')
    fb.op('Mov', dst=othr, src=b.cast(othv, 'ent.Faction'))
    fb.label(u + 'oth')
    otrt = fb.reg(cx.t('String'))
    fb.op('Mov', dst=otrt, src=fb.string('none'))
    _map_str(fb, b, tm_rt, fac, otrt, u + 'ort')
    fb.label(u + 'ort')
    opro = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=opro, src=b.const('i32', 0))
    _map_val(fb, b, cx, tm_pro, fac, u + 'opr', dst=opro, typ='i32')
    fb.label(u + 'opr')
    fb.op('JNull', reg=thr, offset=u + 'stx')
    b.call('haxe.ds.ObjectMap.set', tm_thr, fd, fb.dyn(thr))
    fb.op('JAlways', offset=u + 'std')
    fb.label(u + 'stx')
    b.call('haxe.ds.ObjectMap.remove', tm_thr, fd)
    fb.label(u + 'std')
    b.call('haxe.ds.ObjectMap.set', tm_rt, fd, fb.dyn(trl))
    b.call('haxe.ds.ObjectMap.set', tm_pro, fd, fb.dyn(pro_i))
    fb.op('JTrue', cond=ndc, offset=u + 'end')
    fb.op('JNotEq', a=thr, b=othr, offset=u + 'log')
    fb.op('JNotEq', a=b.call('String.__compare', trl, fb.dyn(otrt)), b=b.const('i32', 0), offset=u + 'log')
    fb.op('JNotEq', a=pro_i, b=opro, offset=u + 'log')
    fb.op('JEq', a=nt2, b=ot2, offset=u + 'end')
    fb.label(u + 'log')
    _log_ev(fb, b, cx, helpers, 'vtrn', [('f', fb.get(fac, 'kind')), ('did', did), ('why', fb.dyn(resp)),
                                         ('lvl', fb.dyn(lvl)), ('tgt', fb.get(cur, 'kind')),
                                         ('thr', fb.get(thr, 'kind')), ('othr', fb.get(othr, 'kind')),
                                         ('trl', fb.dyn(trl)), ('otrl', fb.dyn(otrt)),
                                         ('pro', fb.dyn(pro_i)), ('opro', fb.dyn(opro)),
                                         ('t2', fb.get(nt2, 'kind')), ('ot2', fb.get(ot2, 'kind')),
                                         ('t2r', fb.dyn(t2r)), ('tdl', tdl), ('res', fb.dyn(nrk))])
    fb.label(u + 'end')
    return nt2, t2r
