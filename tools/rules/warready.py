"""Shared war-readiness estimate (docs/PLAN-CONSISTENCY.md §1C): one pair-owner reading of the earliest plausible
war declaration for directed pair `(fac, victim)`, reused by `bkcamp._emit_npstage`, `pressready._np_released`,
`pressready._camp_live`, and `raidlaunch.py`.

Combines:
- live war status (`State.areAtWar`) and engine legality (`DiplomacyManager.checkDeclareWar`),
- pair-owner bans / commitments / offer window (`rptab`, `pcplgl`, `pto`) and wake deadline (`pw0`),
- live grace remaining (`$HDiplomacy.getRemainingPeaceOfferingGracePeriod` / `getRemainingWarGracePeriod`),
- live Influence quote (`pairs._war_quote`, carrying validity separately) plus obligations due strictly before
  declaration (currently placed open-council ballot Influence, or `CN_RESERVE` when the next council falls before
  the time blocker — never adding `WAR_RESERVE` so the same war is never reserved twice),
- concurrent saving against daily net Influence income (`ent.Faction.getCachedResNetProd(..., RES_INFLUENCE)`):
  `fund_wait = max(0, required - stock) / daily_net * DAY`, `wait_s = max(time_wait, fund_wait)`.

Emitted once per image as trap-guarded HL helper `aimod_war_ready(fac, victim) -> f64` (cached on `cx.__dict__`,
adding minimal frame pressure to callers). Negative sentinels distinguish unknown data, standing prohibitions,
nonpositive-income deficits, and units that must leave enemy territory."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.ballotviews import _null_arg
from rules.pairs import _reasons, _war_quote
from rules.peacepledge import _list_arr as _pp_arr
from rules.roleplay import _arr as _rp_arr

WR_READY = 0       # already at war or ready to declare now (wait_s == 0)
WR_WAIT = 1        # known finite delay wait_s > 0 (grace / wake / timed ban / positive-income funding)
WR_UNKNOWN = 2     # missing / unreadable data (keep short safety margin; live war check stays authoritative)
WR_FORBIDDEN = 3   # standing prohibition, nonpositive-income deficit, or units in enemy territory (indefinite block)

# Encoded f64 return values of aimod_war_ready(fac, victim):
#   >= 0.0 : earliest plausible wait in game seconds (0.0 => WR_READY, > 0.0 => WR_WAIT)
#   <  0.0 : negative dependency sentinels
WR_CODE_READY = 0.0
WR_CODE_UNKNOWN = -1.0    # missing / unreadable data (null arg, null quote, null check, quote/engine mismatch, trap)
WR_CODE_FORBIDDEN = -2.0  # standing prohibition (IsAlly, NoDeclareWarAsTributeLiege, DefeatedPlayer, permanent ban)
WR_CODE_DEFICIT = -3.0    # nonpositive Influence income with funding deficit
WR_CODE_UNITS = -4.0      # UnitsInEnemyTerritory (units must leave enemy territory first)
WR_INDEF_WAIT = 1e9       # f64 sentinel wait_s reported for WR_FORBIDDEN / indefinite blocks

_LM = 'logic.state.LandsraadManager.'


def _pair_get_f64(fb, b, cx, name, fac, victim, missing, dst):
    """Read-only lookup of pair map `name`[fac][victim] into f64 register `dst`; jump to `missing` when absent."""
    outer = _global_map(fb, b, cx, name)
    inner_d = b.call('haxe.ds.ObjectMap.get', outer, fb.dyn(fac))
    fb.op('JNull', reg=inner_d, offset=missing)
    inner = b.cast(inner_d, 'haxe.ds.ObjectMap')
    fb.op('JNull', reg=inner, offset=missing)
    val = b.call('haxe.ds.ObjectMap.get', inner, fb.dyn(victim))
    fb.op('JNull', reg=val, offset=missing)
    fb.op('SafeCast', dst=dst, src=val)


def build_war_ready(cx):
    """aimod_war_ready(fac: ent.Faction, victim: ent.Faction) -> f64: shared trap-guarded war-readiness estimator.
    Built once per image and cached on `cx.__dict__['_war_ready_fid']` (same pattern as `cost.build_clock`)."""
    fid = cx.__dict__.get('_war_ready_fid')
    if fid is not None:
        return fid

    f64, i32 = cx.t('f64'), cx.t('i32')
    names = _reasons(cx)
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], f64)
    b = B(fb)

    res = fb.reg(f64)
    fb.op('Mov', dst=res, src=b.const('f64', WR_CODE_UNKNOWN))
    guard = fb.try_()

    # ---- 0. Null guards, self-check, live state & war status
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JEq', a=0, b=1, offset='forbid')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    zero = b.const('f64', 0)
    zi, one = b.const('i32', 0), b.const('i32', 1)
    t = fb.reg(f64)
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, 1), offset='not_war')
    fb.op('Mov', dst=res, src=zero)
    fb.op('JAlways', offset='end')

    fb.label('not_war')
    tw = fb.reg(f64)
    fb.op('Mov', dst=tw, src=zero)
    tmp = fb.reg(f64)
    fb.op('Mov', dst=tmp, src=zero)

    def bump_tw(val):
        sk = _uid('btw')
        fb.op('JSLte', a=val, b=tw, offset=sk)
        fb.op('Mov', dst=tw, src=val)
        fb.label(sk)

    # ---- 1. Standing policy bans & timed holds (roleplay `rptab`, peace commitments `pcplgl`, own offer window `pto`)
    vk = b.field(1, 'kind')
    fb.op('JNull', reg=vk, offset='no_pol')

    rp_arr = _rp_arr(fb, b, cx, 0, False)
    fb.op('JNull', reg=rp_arr, offset='pp_chk')
    ri_k = fb.reg(i32)
    fb.op('Mov', dst=ri_k, src=zi)
    b.loop_head('rp_lp')
    fb.op('JSGte', a=ri_k, b=b.field(rp_arr, 'length'), offset='pp_chk')
    rpe = b.call('hl.types.ArrayObj.getDyn', rp_arr, ri_k)
    fb.op('Incr', dst=ri_k)
    fb.op('JNull', reg=rpe, offset='rp_lp')
    fb.op('JNotEq', a=b.call('String.__compare', vk, fb.get(rpe, 'to')), b=zi, offset='rp_lp')
    rpu = fb.get(rpe, 'until')
    fb.op('JNull', reg=rpu, offset='forbid')  # permanent roleplay prohibition
    fb.op('Sub', dst=tmp, a=b.cast(rpu, 'f64'), b=t)
    bump_tw(tmp)
    fb.op('JAlways', offset='rp_lp')

    fb.label('pp_chk')
    pp_arr = _pp_arr(fb, b, cx, 0, False)
    fb.op('JNull', reg=pp_arr, offset='no_pol')
    pi_k, pp_lv, pp_sd = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    pp_un = fb.reg(f64)
    fb.op('Mov', dst=pi_k, src=zi)
    b.loop_head('pp_lp')
    fb.op('JSGte', a=pi_k, b=b.field(pp_arr, 'length'), offset='no_pol')
    ppc = b.call('hl.types.ArrayObj.getDyn', pp_arr, pi_k)
    fb.op('Incr', dst=pi_k)
    fb.op('JNull', reg=ppc, offset='pp_lp')
    fb.op('DynGet', dst=pp_lv, obj=ppc, field=cx.s('live'))
    fb.op('JNotEq', a=pp_lv, b=one, offset='pp_lp')
    fb.op('DynGet', dst=pp_un, obj=ppc, field=cx.s('until'))
    fb.op('JSGte', a=t, b=pp_un, offset='pp_lp')
    fb.op('JNotEq', a=b.call('String.__compare', vk, fb.get(ppc, 'peer')), b=zi, offset='pp_lp')
    fb.op('JEq', a=b.call('String.__compare', fb.string('active'), fb.get(ppc, 'st')), b=zi, offset='pp_hit')
    fb.op('DynGet', dst=pp_sd, obj=ppc, field=cx.s('sdown'))
    fb.op('JNotEq', a=pp_sd, b=one, offset='pp_lp')
    fb.label('pp_hit')
    fb.op('Sub', dst=tmp, a=pp_un, b=t)
    bump_tw(tmp)
    fb.op('JAlways', offset='pp_lp')

    fb.label('no_pol')
    _pair_get_f64(fb, b, cx, 'pto', 0, 1, 'no_pto', dst=tmp)
    fb.op('Sub', dst=tmp, a=t, b=tmp)
    fb.op('JSLt', a=tmp, b=zero, offset='no_pto')
    fb.op('JSGt', a=tmp, b=b.const('f64', PD_HOLD), offset='no_pto')
    fb.op('Sub', dst=tmp, a=b.const('f64', PD_HOLD), b=tmp)
    bump_tw(tmp)
    fb.label('no_pto')

    # ---- 2. Authoritative live engine legality (`checkDeclareWar`)
    dm = b.field(st, 'diplomacy')
    fb.op('JNull', reg=dm, offset='end')
    ck = b.call('logic.state.DiplomacyManager.checkDeclareWar', dm, 0, 1)
    fb.op('JNull', reg=ck, offset='end')
    ri = fb.reg(i32)
    fb.op('EnumIndex', dst=ri, value=ck)
    fb.op('JEq', a=ri, b=b.const('i32', names.index('AlreadyAtWar')), offset='ready_now')
    for forbid_name in ('IsAlly', 'NoDeclareWarAsTributeLiege', 'DefeatedPlayer'):
        if forbid_name in names:
            fb.op('JEq', a=ri, b=b.const('i32', names.index(forbid_name)), offset='forbid')
    fb.op('JEq', a=ri, b=b.const('i32', names.index('UnitsInEnemyTerritory')), offset='units')
    for ok_name in ('Success', 'MissingResources', 'PeaceGracePeriod', 'WarGracePeriod'):
        fb.op('JEq', a=ri, b=b.const('i32', names.index(ok_name)), offset='ck_ok')
    fb.op('JAlways', offset='end')  # unrecognized engine block -> WR_CODE_UNKNOWN

    fb.label('ck_ok')
    # ---- 3. Live grace remaining + pair owner wake time (`pw0`)
    day = b.const('f64', bks.DAY)
    gq = b.call('$HDiplomacy.getRemainingPeaceOfferingGracePeriod', 0, 1)
    fb.op('JSLte', a=gq, b=zero, offset='pg_zero')
    fb.op('Mul', dst=tmp, a=gq, b=day)
    bump_tw(tmp)
    fb.op('JAlways', offset='pg_done')
    fb.label('pg_zero')
    fb.op('JNotEq', a=ri, b=b.const('i32', names.index('PeaceGracePeriod')), offset='pg_done')
    fb.op('Mov', dst=tmp, src=b.const('f64', 0.1 * bks.DAY))  # rounded down to 0 (< 0.1 d left)
    bump_tw(tmp)
    fb.label('pg_done')

    fb.op('JNotEq', a=ri, b=b.const('i32', names.index('WarGracePeriod')), offset='wg_done')
    wg = b.call('$HDiplomacy.getRemainingWarGracePeriod', 0, 1)
    fb.op('JSLte', a=wg, b=zero, offset='wg_zero')
    fb.op('Mul', dst=tmp, a=wg, b=day)
    bump_tw(tmp)
    fb.op('JAlways', offset='wg_done')
    fb.label('wg_zero')
    fb.op('Mov', dst=tmp, src=b.const('f64', 0.1 * bks.DAY))
    bump_tw(tmp)
    fb.label('wg_done')

    _pair_get_f64(fb, b, cx, 'pw0', 0, 1, 'no_pw0', dst=tmp)
    fb.op('Sub', dst=tmp, a=tmp, b=t)
    bump_tw(tmp)
    fb.label('no_pw0')

    # ---- 4. Live Influence quote (`pairs._war_quote`), due obligations, and concurrent saving
    cost, valid = _war_quote(fb, b, cx, 0, 1)
    fb.op('JFalse', cond=valid, offset='end')  # unknown / unreadable quote -> WR_CODE_UNKNOWN

    # Open-council placed ballot Influence is due immediately (deducted at closeVotes); never add WAR_RESERVE
    # (would reserve the same war twice).
    oblig = fb.reg(f64)
    fb.op('Mov', dst=oblig, src=zero)
    in_cn = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=in_cn, value=False)
    lm = b.field(st, 'landsraad')
    fb.op('JNull', reg=lm, offset='ob_open_done')
    fb.op('Mov', dst=in_cn, src=b.call(_LM + 'isInCouncil', lm))
    fb.op('JFalse', cond=in_cn, offset='ob_open_done')
    nulp = _null_arg(fb, cx, _LM + 'getFactionPlacedInfluence', 2)
    fb.op('ToSFloat', dst=tmp, src=b.call(_LM + 'getFactionPlacedInfluence', lm, 0, nulp))
    fb.op('JSLte', a=tmp, b=zero, offset='ob_open_done')
    fb.op('Add', dst=oblig, a=oblig, b=tmp)
    fb.label('ob_open_done')

    req = fb.reg(f64)
    fb.op('Add', dst=req, a=cost, b=oblig)
    stock = b.call('ent.Faction.getResource', 0, b.const('i32', RES_INFLUENCE))
    need = fb.reg(f64)
    fb.op('Sub', dst=need, a=req, b=stock)
    net = fb.reg(f64)
    fb.op('Mov', dst=net, src=zero)
    have_net = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=have_net, value=False)
    fb.op('JSLte', a=need, b=zero, offset='chk_mismatch')
    fb.op('Mov', dst=net, src=b.call('ent.Faction.getCachedResNetProd', 0, b.const('i32', RES_INFLUENCE)))
    fb.op('Bool', dst=have_net, value=True)
    fb.op('JSLte', a=net, b=zero, offset='deficit')
    fb.op('SDiv', dst=tmp, a=need, b=net)
    fb.op('Mul', dst=tmp, a=tmp, b=day)
    bump_tw(tmp)  # grace and saving run concurrently: later completion time
    fb.op('JAlways', offset='chk_future_cn')

    fb.label('chk_mismatch')
    # Apparent stock covers quote + immediate obligations; if engine still says MissingResources with no wake retry
    # timer, treat quote as inconsistent/unknown rather than falsely ready.
    fb.op('JNotEq', a=ri, b=b.const('i32', names.index('MissingResources')), offset='chk_future_cn')
    fb.op('JSLte', a=tw, b=zero, offset='end')

    # Include an upcoming council reserve (CN_RESERVE) only when that council falls strictly before `tw`
    # (the earliest date allowed by grace/wake/ban and base funding).
    fb.label('chk_future_cn')
    fb.op('JNull', reg=lm, offset='ret_tw')
    fb.op('JTrue', cond=in_cn, offset='ret_tw')
    fb.op('JSLte', a=tw, b=zero, offset='ret_tw')
    nx_s = b.call(_LM + 'getRemainingStateTime', lm)
    fb.op('JSLt', a=nx_s, b=zero, offset='ret_tw')
    fb.op('JSGte', a=nx_s, b=tw, offset='ret_tw')
    _map_val(fb, b, cx, _global_map(fb, b, cx, CN_RESERVE), 0, 'ret_tw', dst=tmp)
    fb.op('JSLte', a=tmp, b=zero, offset='ret_tw')
    fb.op('Add', dst=req, a=req, b=tmp)
    fb.op('Sub', dst=need, a=req, b=stock)
    fb.op('JSLte', a=need, b=zero, offset='ret_tw')
    fb.op('JTrue', cond=have_net, offset='cn_has_net')
    fb.op('Mov', dst=net, src=b.call('ent.Faction.getCachedResNetProd', 0, b.const('i32', RES_INFLUENCE)))
    fb.op('Bool', dst=have_net, value=True)
    fb.label('cn_has_net')
    fb.op('JSLte', a=net, b=zero, offset='deficit')
    fb.op('SDiv', dst=tmp, a=need, b=net)
    fb.op('Mul', dst=tmp, a=tmp, b=day)
    bump_tw(tmp)

    fb.label('ret_tw')
    fb.op('Mov', dst=res, src=tw)
    fb.op('JAlways', offset='end')

    fb.label('ready_now')
    fb.op('Mov', dst=res, src=zero)
    fb.op('JAlways', offset='end')
    fb.label('forbid')
    fb.op('Mov', dst=res, src=b.const('f64', WR_CODE_FORBIDDEN))
    fb.op('JAlways', offset='end')
    fb.label('deficit')
    fb.op('Mov', dst=res, src=b.const('f64', WR_CODE_DEFICIT))
    fb.op('JAlways', offset='end')
    fb.label('units')
    fb.op('Mov', dst=res, src=b.const('f64', WR_CODE_UNITS))

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_war_ready_fid'] = fid
    return fid


def emit_war_ready_eta(fb, b, cx, fac, victim, now, dst_wait_s, *, dst_state=None, dst_code=None,
                       unknown_lbl=None, forbidden_lbl=None):
    """Emit one shared war-readiness read for `(fac, victim)` via `aimod_war_ready`.

    Writes `dst_wait_s` (f64 register):
    - `WR_READY` (0): `0.0` (already at war or ready to declare now) -> falls through
    - `WR_WAIT` (1): finite wait in game seconds (`> 0.0`) -> falls through
    - `WR_UNKNOWN` (2): `0.0` (missing/unreadable data; retain short safety margin) -> jumps to `unknown_lbl` if set
    - `WR_FORBIDDEN` (3): `WR_INDEF_WAIT` (`1e9`; standing prohibition, nonpositive-income deficit, or units in enemy
      territory) -> jumps to `forbidden_lbl` if set

    Optionally writes `dst_state` (i32 register: `WR_READY..WR_FORBIDDEN`) and `dst_code` (f64 raw return code)."""
    del now  # aimod_war_ready reads live State.time inside its own trap for single-source clock consistency
    fid = build_war_ready(cx)
    raw = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=raw, fun=fid, arg0=fac, arg1=victim)
    if dst_code is not None:
        fb.op('Mov', dst=dst_code, src=raw)
    u = _uid('wre')
    zero = b.const('f64', 0)
    fb.op('JSLt', a=raw, b=zero, offset=u + 'neg')
    fb.op('Mov', dst=dst_wait_s, src=raw)
    if dst_state is not None:
        fb.op('Mov', dst=dst_state, src=b.const('i32', WR_READY))
        fb.op('JSLte', a=raw, b=zero, offset=u + 'done')
        fb.op('Mov', dst=dst_state, src=b.const('i32', WR_WAIT))
    fb.op('JAlways', offset=u + 'done')
    fb.label(u + 'neg')
    fb.op('JSLte', a=raw, b=b.const('f64', -1.5), offset=u + 'forb')
    fb.op('Mov', dst=dst_wait_s, src=zero)
    if dst_state is not None:
        fb.op('Mov', dst=dst_state, src=b.const('i32', WR_UNKNOWN))
    fb.op('JAlways', offset=unknown_lbl or (u + 'done'))
    fb.label(u + 'forb')
    fb.op('Mov', dst=dst_wait_s, src=b.const('f64', WR_INDEF_WAIT))
    if dst_state is not None:
        fb.op('Mov', dst=dst_state, src=b.const('i32', WR_FORBIDDEN))
    fb.op('JAlways', offset=forbidden_lbl or (u + 'done'))
    fb.label(u + 'done')


def emit_war_released(fb, b, cx, fac, victim, window_s, released_lbl, *, wait_s=None, state=None, unknown_lbl=None):
    """Jump to `released_lbl` when `(fac, victim)` cannot plausibly declare war within `window_s` game seconds
    (known finite wait `> window_s`, or indefinite `WR_FORBIDDEN` block). On `WR_UNKNOWN` (missing/unreadable data)
    jump to `unknown_lbl` if set, else fall through (retain short safety margin). Falls through on `WR_READY` or
    `WR_WAIT <= window_s`."""
    u = _uid('wrl')
    ws = fb.reg(cx.t('f64')) if wait_s is None else wait_s
    emit_war_ready_eta(fb, b, cx, fac, victim, None, ws, dst_state=state,
                       unknown_lbl=unknown_lbl or (u + 'done'), forbidden_lbl=released_lbl)
    fb.op('JSGt', a=ws, b=b.const('f64', window_s), offset=released_lbl)
    fb.label(u + 'done')
