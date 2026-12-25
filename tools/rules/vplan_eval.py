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
from rules.bkstate import DAY, ETA_MAX
from rules.thresholds import BK_URG_ETA, CH_NONE, CONTEST_SPD, KILL_DAYS_DIV, RES_SOLARI, SPARE_FRESH
from rules.vproact import PROACTIVE_DMG_HOLD_HP, PROACTIVE_KEEP, PROACTIVE_KEEP_DMG, _own_combat_count

VK_EJ = 'vkej'       # faction -> leader's real finish (days) its last rejected kill read
VK_ET = 'vket'       # faction -> game time of that rejection
VK_EH = 'vkeh'       # faction -> route metric at rejection (Hegemony for heg, CHOAM share ratio for choam, 0 for gov)
VK_EO = 'vkeo'       # faction -> external threat opponent (`ldr`) the rejection belongs to
VK_ER = 'vker'       # faction -> external threat route (`rl`) the rejection belongs to
VK_EJ_MAPS = (VK_EJ, VK_ET, VK_EH, VK_EO, VK_ER)
VK_GOV_JUMP_D = 10.0  # days: Governor finish jumping > this above aged VK_EJ means charter lost / new term -> refresh

VT_THR = 'vtth'      # faction -> last pass external threat opponent (`thr`, absent when none)
VT_RT = 'vtrt'       # faction -> last pass external threat route (`trl`)
VT_PRO = 'vtpr'      # faction -> last pass voluntary status (`pro_i`)

NH_INTERVENE_ENTER = PROACTIVE_KEEP  # 5 living combat armies to launch a fresh CHOAM/Governor base-kill intervention
NH_INTERVENE_HOLD = 3                # living combat armies to hold an active CHOAM/Governor intervention (prevents 4/5 flip-flop)
VT2_FREERIDE_ETA = 45.0              # days: max finish ETA for a freeriding rival to open a 2nd front during PLAN_LEVEL >= 2
VT2_MIN_ARMIES = 10                  # min living combat armies to open a 2nd-front freeride war during PLAN_LEVEL >= 2
VT2_SPARE_MIN = 3                    # min living combat armies with fresh SPARE_ARMY stamp to open a 2nd front during lvl >= 2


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
    fb.op('Mov', dst=ov, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'chtk'), fb.dyn(mkt)))
    fb.op('JNull', reg=ov, offset=u + 'd')
    fb.op('JAlways', offset=u + 'age')
    fb.label(u + 'nch')
    _ne(fb, b, rl, 'gov', u + 'd')
    fb.op('JSGte', a=elr, b=b.const('f64', ETA_MAX), offset=u + 'd')
    lm = b.field(st, 'landsraad')
    fb.op('JNull', reg=lm, offset=u + 'd')
    fb.op('Mov', dst=ov, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'cntk'), fb.dyn(lm)))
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
    fb.op('Bool', dst=out_ok, value=True)
    fb.op('JAlways', offset=u + 'd')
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
    fb.op('JSLte', a=lr, b=_ratio(fb, b, PROACTIVE_DMG_HOLD_HP), offset=u + 'ok')
    fb.op('JSGte', a=sol, b=b.const('f64', 0), offset=u + 'ok')
    fb.op('JSLt', a=snet, b=b.const('f64', 0), offset=u + 'd')
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'dmg')
    fb.op('JSGt', a=lr, b=_ratio(fb, b, PROACTIVE_DMG_HOLD_HP), offset=u + 'd')
    fb.op('JSLt', a=sol, b=b.const('f64', 0), offset=u + 'd')
    fb.op('JSLt', a=snet, b=b.const('f64', 0), offset=u + 'd')
    fb.label(u + 'ok')
    fb.op('Bool', dst=out_ok, value=True)
    fb.label(u + 'd')


def emit_tgt2_and_trn(fb, b, cx, helpers, st, sk, fac, tg, cur, thr, trl, tdl, resp, lvl, pro_i, ndc, did, nrk, bkd):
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
    v2r = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), sk)
    fb.op('JNull', reg=v2r, offset=u + 'r')
    v2i = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=v2i, src=v2r)
    fb.op('JNotEq', a=v2i, b=b.const('i32', 0), offset=u + 'r')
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
    c2 = fb.reg(cx.t('ent.Faction'))
    h2a, h2b = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    for mp_ in ('bkl', bks.RIVAL):
        nx_ = _uid('vt2n')
        fb.op('Mov', dst=c2, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mp_), sk), 'ent.Faction'))
        fb.op('JNull', reg=c2, offset=nx_)
        fb.op('JEq', a=c2, b=fac, offset=nx_)
        fb.op('JEq', a=c2, b=tg, offset=nx_)
        if mp_ == bks.RIVAL:
            ok_ = _uid('vt2k')
            al_ = _uid('vt2a')
            fr_ = _uid('vt2f')
            fr_no = _uid('vt2x')
            fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, c2, tg), offset=fr_)
            fb.op('Mov', dst=h2a, src=b.call('ent.Faction.getResource', c2, b.const('i32', 7)))
            fb.op('Mov', dst=h2b, src=b.call('ent.Faction.getResource', tg, b.const('i32', 7)))
            fb.op('Mov', dst=t2r, src=fb.string('heg'))
            fb.op('JSGte', a=h2a, b=h2b, offset=ok_)
            dv2 = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(c2))
            fb.op('JNull', reg=dv2, offset=al_)
            fb.op('SafeCast', dst=h2a, src=dv2)
            fb.op('JSGte', a=h2a, b=b.const('f64', ETA_MAX), offset=al_)
            fb.op('Mov', dst=t2r, src=fb.string('urg'))
            fb.op('JSLte', a=h2a, b=b.const('f64', BK_URG_ETA), offset=ok_)
            fb.op('Mov', dst=t2r, src=fb.string('fast'))
            dv1 = b.call('haxe.ds.ObjectMap.get', bkd, fb.dyn(tg))
            fb.op('JNull', reg=dv1, offset=ok_)
            fb.op('SafeCast', dst=h2b, src=dv1)
            fb.op('JSLte', a=h2a, b=h2b, offset=ok_)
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
            fb.op('JNull', reg=dvf, offset=fr_no)
            fb.op('SafeCast', dst=h2a, src=dvf)
            fb.op('JSGt', a=h2a, b=b.const('f64', VT2_FREERIDE_ETA), offset=fr_no)
            _emit_spare_ok(fb, b, cx, st, fac, ok_, fr_no)
            fb.label(fr_no)
            fb.op('Mov', dst=t2r, src=fb.string('defer'))
            fb.op('JAlways', offset=nx_)
            fb.label(ok_)
        else:
            fb.op('Mov', dst=t2r, src=fb.string('lead'))
        fb.op('Mov', dst=nt2, src=c2)
        b.call('haxe.ds.ObjectMap.set', vt2, fd, fb.dyn(c2))
        fb.op('JAlways', offset=u + 'd')
        fb.label(nx_)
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
