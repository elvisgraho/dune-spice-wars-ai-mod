"""Base-kill campaign section: the numbers (D, P, M, the strongest member's M)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _rallying, _campaign_owned, _emerg_held
from rules import bkstate as bks
from rules.micro import flee_owned
from rules.focus import struct_amp_units
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.join import _is_assassin
from rules.leave import can_hit_target
from rules.world import partner_support

BC_FC_T = 120        # s: the base's defense = the battle forecast's their side at it over this window
BC_D_FRESH = 30      # s: a member's posted defense reading counts this long
BC_AMP_MIN = 2       # living controllable structure-amplifying units (e.g. Corrino C_Special) needed for burn-stacking credit
BC_AMP_K = 1.0       # power multiplier for po / pmo (and mo when >= BC_AMP_MIN in muster); 1.0 keeps raw army power authoritative (burn-stacking adds 0 power vs enemy armies Da)
BC_UNR_ND_GAIN = 30.0  # u: ndland improvement that allows testing a new Supply Drop before cooldown expires
BC_UNR_DROP_CD = 180.0  # s: cooldown between drop-range retries when ndland did not improve (prevents 30s oscillation)
BC_UNR_MIN_N = 3        # minimum reachable combat armies, including retries that need a new Supply Drop
BC_UNR_MIN_SH = 0.35    # minimum reachable share of combat army power needed to clear `VK_UNR_B`
VK_UNR_D = 'vkud'    # faction -> base -> last no-drain distance for a drop retry
VK_UNR_DT = 'vkudt'  # faction -> base -> game time of last drop retry / initial unreachable stamp


# the `mflux` state codes: where an own army stood in the member's M / Pm this pass (0 = not seen before)
FLUX_M, FLUX_PM, FLUX_SHORT, FLUX_GFAR, FLUX_LIFE, FLUX_NOSTG = 1, 2, 3, 4, 5, 6  # M + Pm, Pm only (outside the circle), Pm only (short of supply now), refused at max supply, below life floor, no staging
FLUX_BRES, FLUX_BHEAL, FLUX_BMIL, FLUX_BOTH, FLUX_PRESS = 7, 8, 9, 10, 11  # busy: Resupply order, heal trip, Military order, other; a leader-village press (Pm only)
FLUX_BRESK = 12      # busy in a Resupply order but counted in Pm (reaches the base once resupplied: life floor and max-supply projection pass)
FLUX_BDEF, FLUX_BDIS = 13, 14  # busy: Defense order, Discovery order (split out of 10)
FLUX_MAX = 12        # armies listed per `mflux` row


def _flux(fb, b, cx, a, sc, mxm, fids, ffrm, fto, fmore):
    """Record army `a`'s state code `sc` in map `mxm`; when it differs from the last one list (id, from, to) in the three arrays
    (at most FLUX_MAX per pass: `fmore` counts the rest). The one change row per pass keeps the log bounded."""
    u = _uid('fx')
    prev = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=prev, src=b.const('i32', 0))
    pv = b.call('haxe.ds.ObjectMap.get', mxm, fb.dyn(a))
    fb.op('JNull', reg=pv, offset=u + 'n')
    fb.op('SafeCast', dst=prev, src=pv)
    fb.label(u + 'n')
    fb.op('JEq', a=prev, b=sc, offset=u + 'd')
    b.call('haxe.ds.ObjectMap.set', mxm, fb.dyn(a), fb.dyn(sc))
    fb.op('JSGte', a=b.field(fids, 'length'), b=b.const('i32', FLUX_MAX), offset=u + 'm')
    b.call('hl.types.ArrayObj.push', fids, fb.dyn(fb.get(a, '__uid')))
    b.call('hl.types.ArrayObj.push', ffrm, fb.dyn(prev))
    b.call('hl.types.ArrayObj.push', fto, fb.dyn(sc))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'm')
    fb.op('Incr', dst=fmore)
    fb.label(u + 'd')


def _combat_army(fb, b, cx, a, be, skip):
    """Same exclusions for a live campaign and a prospective retry."""
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=skip)
    _is_assassin(fb, b, cx, a, skip)
    ground = _uid('mafg')
    fb.op('JFalse', cond=b.call('ent.Unit.isFrigate', a), offset=ground)
    can_hit_target(fb, b, cx, a, be, skip)
    fb.label(ground)


def _partner_loop(fb, b, cx, st, fac, ld, be, t, loop, done):
    """Next living partner with a fresh power post for this exact base."""
    ppt = _global_map(fb, b, cx, bks.P_POST_T)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset=done)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(loop)
    fb.op('JSGte', a=i, b=b.field(fs, 'length'), offset=done)
    x = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, i), 'ent.Faction')
    fb.op('Incr', dst=i)
    fb.op('JEq', a=x, b=fac, offset=loop)
    bks.live_attacker(fb, b, st, x, ld, loop)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, x), offset=loop)
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.P_POST_B), fb.dyn(x)), b=fb.dyn(be), offset=loop)
    age = _age(fb, b, cx, ppt, x, t, loop)
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=loop)
    fb.op('JSGt', a=age, b=b.const('f64', BC_D_FRESH), offset=loop)
    return x


def _skip_retreating(fb, b, cx, helpers, a, t, busy):
    """Emergency owners and accepted retreats outrank the campaign even before a strike is committed."""
    u = _uid('bkret')
    held = fb.reg(cx.t('bool'))
    _emerg_held(fb, b, cx, a, held, u + 'free')
    fb.op('JAlways', offset=busy)
    fb.label(u + 'free')
    flee_owned(fb, b, cx, a, t, u + 'nf')
    fb.op('JAlways', offset=busy)
    fb.label(u + 'nf')
    fb.op('Call1', dst=held, fun=helpers['wormonly'], arg0=a)
    fb.op('JTrue', cond=held, offset=busy)


def build_press_force(cx, helpers):
    """Can enough healthy combat power reach this base, with actual logistics or one prospective drop?"""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('bool')], cx.t('bool'))
    b = B(fb)
    fac, be, t, drop = 0, 1, 2, 3
    u = _uid('vpf')
    rch_n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rch_n, src=b.const('i32', 0))
    tot_pw = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tot_pw, src=b.const('f64', 0.0))
    rch_pw = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rch_pw, src=b.const('f64', 0.0))
    apw = fb.reg(cx.t('f64'))
    arr, n = _my_armies(fb, b, fac, 'no')
    a = _army_loop(fb, b, arr, n, fb.reg(cx.t('i32')), u + 'a', u + 'chk')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', a), offset=u + 'a')
    _combat_army(fb, b, cx, a, be, u + 'a')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, BC_DEP_LIFE), offset=u + 'a')
    fb.op('Call1', dst=apw, fun=helpers['pw'], arg0=a)
    fb.op('JSLte', a=apw, b=b.const('f64', 0), offset=u + 'a')
    fb.op('Add', dst=tot_pw, a=tot_pw, b=apw)
    _skip_retreating(fb, b, cx, helpers, a, t, u + 'a')
    ok = fb.reg(cx.t('bool'))
    fb.op('JFalse', cond=drop, offset=u + 'normal')
    fb.op('Call2', dst=ok, fun=helpers['press_drop_reach'], arg0=a, arg1=be)
    fb.op('JAlways', offset=u + 'tested')
    fb.label(u + 'normal')
    fb.op('Call2', dst=ok, fun=helpers['press_reach'], arg0=a, arg1=be)
    fb.label(u + 'tested')
    fb.op('JFalse', cond=ok, offset=u + 'a')
    fb.op('Incr', dst=rch_n)
    fb.op('Add', dst=rch_pw, a=rch_pw, b=apw)
    fb.op('JAlways', offset=u + 'a')
    fb.label(u + 'chk')
    fb.op('JSLt', a=rch_n, b=b.const('i32', BC_UNR_MIN_N), offset='no')
    req_pw = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=req_pw, a=tot_pw, b=b.const('f64', BC_UNR_MIN_SH))
    fb.op('JSLt', a=rch_pw, b=req_pw, offset='no')
    fb.op('Bool', dst=ok, value=True)
    fb.op('Ret', ret=ok)
    fb.label('no')
    fb.op('Bool', dst=ok, value=False)
    fb.op('Ret', ret=ok)
    return fb.build()


def emit_press_retry(fb, b, cx, helpers, st, fac, ld, be, t, retry, blocked):
    """Retry on fresh partner reach or a viable own force. A better foothold or elapsed cooldown only
    permits testing a new Supply Drop. Neither one proves the force could actually make the walk."""
    u = _uid('vpre')
    x = _partner_loop(fb, b, cx, st, fac, ld, be, t, u + 'p', u + 'own')
    pm = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PM_POST), x, u + 'p')
    fb.op('JSGt', a=pm, b=b.const('f64', 0), offset=retry)
    fb.op('JAlways', offset=u + 'p')
    fb.label(u + 'own')
    ok, drop = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=drop, value=False)
    fb.op('Call4', dst=ok, fun=helpers['press_force'], arg0=fac, arg1=be, arg2=t, arg3=drop)
    fb.op('JTrue', cond=ok, offset=retry)
    # Already included in the projection above: a second drop cannot stack its credit.
    _drop_credit(fb, b, cx, fac, be, blocked, prep=True)
    nd = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=nd, fun=helpers['ndland'], arg0=fac, arg1=be)
    unrd = _fac_map(fb, b, cx, VK_UNR_D, fac)
    unrdt = _fac_map(fb, b, cx, VK_UNR_DT, fac)
    fb.op('JSGt', a=nd, b=b.const('f64', float(BC_DROP_MAX_LB + BC_ARR_RING)), offset=u + 'far')
    prev_d = _map_val(fb, b, cx, unrd, be, u + 'cd')
    fb.op('Sub', dst=prev_d, a=prev_d, b=b.const('f64', BC_UNR_ND_GAIN))
    fb.op('JSLte', a=nd, b=prev_d, offset=u + 'dok')
    fb.label(u + 'cd')
    age = _age(fb, b, cx, unrdt, be, t, u + 'dok')
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=u + 'dok')
    fb.op('JSLt', a=age, b=b.const('f64', BC_UNR_DROP_CD), offset=blocked)
    fb.label(u + 'dok')
    fb.op('Bool', dst=drop, value=True)
    fb.op('Call2', dst=ok, fun=helpers['drop_budget'], arg0=fac, arg1=drop)
    fb.op('JFalse', cond=ok, offset=blocked)
    fb.op('Call4', dst=ok, fun=helpers['press_force'], arg0=fac, arg1=be, arg2=t, arg3=drop)
    fb.op('JFalse', cond=ok, offset=blocked)
    b.call('haxe.ds.ObjectMap.set', unrd, fb.dyn(be), fb.dyn(nd))
    b.call('haxe.ds.ObjectMap.set', unrdt, fb.dyn(be), fb.dyn(t))
    fb.op('JAlways', offset=retry)
    fb.label(u + 'far')
    b.call('haxe.ds.ObjectMap.set', unrd, fb.dyn(be), fb.dyn(nd))
    fb.op('JAlways', offset=blocked)


def _emit_numbers(c):
    """The numbers: the shared defense reading D, member power P and mustered M, the strongest member's M."""
    (b, bcsg, be, cx, fac, fb, free, helpers, ld, pw, st, t, zero,) = _take(c, 'b bcsg be cx fac fb free helpers ld pw st t zero')
    # the numbers
    dd, mm_, pp, q, gq = (fb.reg(cx.t('f64')) for _ in range(5))
    _fc_theirs(fb, b, cx, helpers, fac, be, dd, T=BC_FC_T, partner_credit=False)
    # one shared D: every member posts its own reading (fog: Smugglers read 70k while Fremen read 1.5M at the same
    # base, match 2026-10-24 15:00); the phase uses the trimmed mean of the fresh ones (<= BC_D_FRESH s; highest and
    # lowest dropped from 3 or more, the higher of 2, our own alone) (maps `bcd` / `bcdt` faction -> D / when)
    bcd, bcdt = _global_map(fb, b, cx, bks.D_OWN), _global_map(fb, b, cx, bks.D_OWN_T)
    b.call('haxe.ds.ObjectMap.set', bcd, fb.dyn(fac), fb.dyn(dd))
    # Dg = the base's own gun cover (the forecast's cover term): 0 in the reading of a member that never reconned an
    # enemy structure (match 152618: Harkonnen's Dg 0 beside Fremen's Da 0.52M while its own Da read 1.1M), so the
    # shared Dg is the largest fresh one posted for this base (map `bcdg`, fresh / base by the D maps); Da = D - Dg
    # is the defender's army side (member.py logs both; the ring bar and the phase bars read it)
    dg = fb.reg(cx.t('f64'))
    dg_ne = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=dg_ne)
    dg_na = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=dg_na)
    dg_f = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=dg_f, value=False)
    fb.op('CallN', dst=dg, fun=helpers['cover'], args=[fac, be, dg_ne, dg_f, dg_na])
    bcdg = _global_map(fb, b, cx, bks.DG_OWN)
    b.call('haxe.ds.ObjectMap.set', bcdg, fb.dyn(fac), fb.dyn(dg))
    b.call('haxe.ds.ObjectMap.set', bcdt, fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.D_OWN_B), fb.dyn(fac), fb.dyn(be))
    dsum, dmax, dmin, dv = (fb.reg(cx.t('f64')) for _ in range(4))
    dn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=dsum, src=b.const('f64', 0))
    fb.op('Mov', dst=dmax, src=b.const('f64', 0))
    fb.op('Mov', dst=dmin, src=b.const('f64', 1 << 30))
    fb.op('Mov', dst=dn, src=b.const('i32', 0))
    dfs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=dfs, offset='dd_d')
    dk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=dk, src=b.const('i32', 0))
    b.loop_head('dd')
    fb.op('JSGte', a=dk, b=b.field(dfs, 'length'), offset='dd_d')
    dfx = b.cast(b.call('hl.types.ArrayObj.getDyn', dfs, dk), 'ent.Faction')
    fb.op('Incr', dst=dk)
    fb.op('JEq', a=dfx, b=fac, offset='dd_m')
    bks.live_attacker(fb, b, st, dfx, ld, 'dd')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, dfx), offset='dd')
    fb.label('dd_m')
    dbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.D_OWN_B), fb.dyn(dfx))
    fb.op('JNotEq', a=dbv, b=fb.dyn(be), offset='dd')
    _age(fb, b, cx, bcdt, dfx, t, 'dd', dst=dv)
    fb.op('JSLt', a=dv, b=zero, offset='dd')
    fb.op('JSGt', a=dv, b=b.const('f64', BC_D_FRESH), offset='dd')
    ddv = b.call('haxe.ds.ObjectMap.get', bcd, fb.dyn(dfx))
    fb.op('JNull', reg=ddv, offset='dd')
    fb.op('SafeCast', dst=dv, src=ddv)
    dgv = b.call('haxe.ds.ObjectMap.get', bcdg, fb.dyn(dfx))
    fb.op('JNull', reg=dgv, offset='dd_g')
    dgq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=dgq, src=dgv)
    fb.op('JSLte', a=dgq, b=dg, offset='dd_g')
    fb.op('Mov', dst=dg, src=dgq)
    fb.label('dd_g')
    fb.op('Add', dst=dsum, a=dsum, b=dv)
    fb.op('Incr', dst=dn)
    fb.op('JSLte', a=dv, b=dmax, offset='dd_x')
    fb.op('Mov', dst=dmax, src=dv)
    fb.label('dd_x')
    fb.op('JSGte', a=dv, b=dmin, offset='dd')
    fb.op('Mov', dst=dmin, src=dv)
    fb.op('JAlways', offset='dd')
    fb.label('dd_d')
    fb.op('JSLt', a=dn, b=b.const('i32', 2), offset='dd_own')
    fb.op('JSGt', a=dn, b=b.const('i32', 2), offset='dd_trim')
    fb.op('Mov', dst=dd, src=dmax)  # two readings: the higher (cautious)
    fb.op('JAlways', offset='dd_own')
    fb.label('dd_trim')
    fb.op('Sub', dst=dsum, a=dsum, b=dmax)
    fb.op('Sub', dst=dsum, a=dsum, b=dmin)
    dnf = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dn, a=dn, b=b.const('i32', 2))
    fb.op('ToSFloat', dst=dnf, src=dn)
    fb.op('SDiv', dst=dd, a=dsum, b=dnf)
    fb.label('dd_own')
    # the shared D this pass used (heal.py's raze fight retreat reads it: a member's own reading ran 135k-912k for one
    # base, match 70) (map `bcdsh` faction -> D)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.D_SHARED), fb.dyn(fac), fb.dyn(dd))
    fb.op('Mov', dst=mm_, src=zero)
    fb.op('Mov', dst=pp, src=zero)
    # Pm = the part of P the muster can reach: armies of members with a staging point or already within BC_MUSTER_R of B,
    # through the same arrival / free-or-claimed gate as M (the phase's entry and exit bars read it, not P: a member
    # without a staging counts only what is already at the base, refilling / busy armies never arrive)
    pm, inm = fb.reg(cx.t('f64')), fb.reg(cx.t('bool'))
    fb.op('Mov', dst=pm, src=zero)
    # the near M: the part of M within BC_M_R of B (logged as `Mn` only)
    mn = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=mn, src=zero)
    # the coalition's mustered power `mc` = this member's own gated in-circle power `mo` + the other members' posts (`bcmo`): M is the
    # reporter's own circle (plus allied armies near the base), so the go bar read one member's circle against a reach of the whole
    # coalition: killplan 20261218-091121 go 1 went at Pm 1.32M with M 618k, Harkonnen's armies still on their way from 1230, 140 out,
    # and the stack left in two columns that met the defenders apart
    mc, mo = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=mc, src=zero)
    fb.op('Mov', dst=mo, src=zero)
    # the muster's own entry test, read before the go (`m_fok` below): the army OWNER's controller orders (`free` counts a
    # non-Patrol order as busy; none: no order test; read per army below: every reporter gets the same answer for an ally's
    # army, where the reporter's own orders showed an ally's busy army as free), the campaign's claim map and the scratch registers
    orders = fb.reg(cx.t('hl.types.ArrayObj'))
    mot, moo = fb.reg(cx.t('i32')), fb.reg(cx.t('logic.ai.AIOrder'))  # the order behind a foreign one (shared `_takeable`)
    # power the muster can't reach this pass, by reason (the `pmx` row): busy, gate, life, nostg
    xbz, xgt, xlf, xns, xgf, xsh = (fb.reg(cx.t('f64')) for _ in range(6))
    for xr in (xbz, xgt, xlf, xns, xgf, xsh):
        fb.op('Mov', dst=xr, src=zero)
    # `busy` by what the army is doing: a Resupply order (`br`), a heal trip (our P_HEAL claim, `bh`), a Military order
    # (vanilla siege / annex, `bm`), any other (a Defense / Discovery order, an emergency owner, a flee, free's own floors: `bo`)
    xbr, xbh, xbm, xbo, xbk, xbd, xbi = (fb.reg(cx.t('f64')) for _ in range(7))
    for xr in (xbr, xbh, xbm, xbo, xbk, xbd, xbi):
        fb.op('Mov', dst=xr, src=zero)
    # the change row (`mflux`): the army's state code this pass (FLUX_*) against map `bcmx` army -> last code; at most FLUX_MAX
    # changes are listed per pass, the rest counted
    scode, fmore = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=scode, src=b.const('i32', 0))
    fb.op('Mov', dst=fmore, src=b.const('i32', 0))
    fids, ffrm, fto = _new_array(fb, b, cx), _new_array(fb, b, cx), _new_array(fb, b, cx)
    bcmx = _global_map(fb, b, cx, bks.MFLUX)
    # this member's own share of P / Pm (the `pmx` row's po / pmo: `p` and `pm` are the coalition's, equal for every reporter, so
    # a member that sends nothing (Smugglers, killplan 134810) was invisible in them)
    po, pmo = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=po, src=zero)
    fb.op('Mov', dst=pmo, src=zero)
    bcmc = _global_map(fb, b, cx, bks.CLAIMED)
    mok, mage = fb.reg(cx.t('bool')), fb.reg(cx.t('f64'))
    # per member: its power near the base this pass (map `bcpm`, reset each pass): the lead besieges, the rest fight
    bcpm = _global_map(fb, b, cx, bks.NEAR_PW)
    b.call('haxe.ds.ObjectMap.clear', bcpm)
    gph = fb.reg(cx.t('i32'))  # this base's shared phase (0 attrition, 1 muster, 2 go, 3 regroup)
    fb.op('Mov', dst=gph, src=b.const('i32', 0))
    gpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(be))
    fb.op('JNull', reg=gpv, offset='gph_n')
    fb.op('SafeCast', dst=gph, src=gpv)
    fb.label('gph_n')
    sarr = b.field(st, 'armies')
    fb.op('JNull', reg=sarr, offset='end')
    k = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, sarr, b.field(sarr, 'length'), k, 'ma', 'mad')
    ao = b.call('ent.Entity.get_owner', a)
    fb.op('JNull', reg=ao, offset='ma')
    fb.op('JEq', a=ao, b=ld, offset='ma')
    fb.op('JEq', a=ao, b=fac, offset='ma_visible')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', a, fac), offset='ma')
    fb.label('ma_visible')
    _combat_army(fb, b, cx, a, be, 'ma')
    fb.op('JEq', a=ao, b=fac, offset='mcount')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, ao), offset='ma')  # not a partner of ours
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, ao, ld), offset='ma')
    # Treat visible support from human and AI partners alike. A staging commitment out of
    # sight can still contribute via explicit P / Pm / Mc posts below.
    partner_d = b.call('ent.Entity.getDistTo', a, be)
    fb.op('JSGt', a=partner_d, b=b.const('f64', BC_MUSTER_R), offset='ma')
    partner_support(fb, b, cx, fac, a, be, ld, partner_d, 'ma')
    fb.op('Call1', dst=q, fun=pw, arg0=a)
    fb.op('Add', dst=mm_, a=mm_, b=q)
    fb.op('JSGt', a=partner_d, b=b.const('f64', BC_M_R), offset='ma')
    fb.op('Add', dst=mn, a=mn, b=q)
    fb.op('JAlways', offset='ma')
    fb.label('mcount')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', a), offset='ma')  # skip uncontrollable companions (e.g. C_LazaTiger) that fail aimod_free and leak into bo
    fb.op('Mov', dst=mot, src=b.const('i32', -1))  # the busy kind below reads the order this army was found in, none yet
    fb.op('Call1', dst=q, fun=pw, arg0=a)
    fb.op('Add', dst=pp, a=pp, b=q)
    fb.op('JNotEq', a=ao, b=fac, offset='mc_po')
    fb.op('Add', dst=po, a=po, b=q)
    fb.label('mc_po')
    fb.op('Bool', dst=inm, value=True)  # in M's place: within BC_MUSTER_R, or inside the member's staging circle below
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', a, be), b=b.const('f64', BC_MUSTER_R), offset='m_in')
    msg = b.call('haxe.ds.ObjectMap.get', bcsg, fb.dyn(ao))
    fb.op('JNull', reg=msg, offset='m_ns')
    mse = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=mse, src=msg)
    # at the member's staging point or anywhere nearer the base (armies marching in from it stay mustered: the
    # supporters' approach left the staging circle and the 450 ring counted them only on arrival)
    msd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=msd, src=b.call('ent.Entity.getDistTo', mse, be))
    fb.op('Add', dst=msd, a=msd, b=b.const('f64', BC_STAGE_AT + 50))
    fb.op('Bool', dst=inm, value=False)  # a member with a staging: its armies are reachable (Pm), M counts them inside the circle
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, be), b=msd, offset='m_in')
    # ... and on the staging side (no farther from the staging point than the base is: else a 1000-far staging made
    # the ring all of the member's land, M = P; review 2026-10-24)
    fb.op('Sub', dst=msd, a=msd, b=b.const('f64', 50))
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, mse), b=msd, offset='m_in')
    fb.op('Bool', dst=inm, value=True)
    fb.label('m_in')
    _skip_retreating(fb, b, cx, helpers, a, t, 'm_bz')
    # mustered = can launch: before the go an army the dispatch refills first (BC_DEP_LIFE / BC_DEP_SUP, the muster's and the
    # ring march's `_ready_gate`) is power, not mustered power (match 20261216-202515: M = P = 1.2M at the go while 34
    # armies were skipped `refill`, the ring read 0 and the go aborted at 160 s). From the go on the same two tests run for an
    # army the campaign does not hold: the dispatch skips it the same way (`skip refill` / `busy`; match 20261217-112322: Smugglers
    # 150 and Harkonnen 111 `skip refill` rows while M read 1.6-1.8M against a ring of 90-283k + arr 160-470k, so the ring bars on
    # 0.65 x the strongest M were out of reach and the strike waited for the plateau). An army the campaign already holds
    # (claimed within CLAIM_TTL by the march, the ring or the wave: `bcmc`) is the wave itself and counts as it is: a hurt wave
    # must not end its go by shrinking M. The near-power sum below still takes it.
    fb.op('JSLt', a=gph, b=b.const('i32', 2), offset='m_pre')
    _campaign_owned(fb, b, cx, a, t, 'm_own0', 'm_pre')
    # ... only once the strike is committed (`bcsk`): before it a claimed army the dispatch would skip (`skip refill`: supply or life
    # under the gate, no order) is no mustered power. Killplan 194621 go 2: Fremen armies at su 26-38 % held a claim, M read 1.157M
    # against a ring of 535k with nothing else coming, and the mass bar 0.65 x M (752k) held the commit; the same two tests as the dispatch
    fb.label('m_own0')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be)), offset='m_own')
    fb.op('JAlways', offset='m_pre')
    # the wave counts as it is, but not an army that has since taken a foreign order (a Resupply after a flee, a Defense, a
    # strike of another plan): the dispatch skips it `busy`, so counting it overstated the force the go could ever bring
    # (killplan 122247: strikes of 183k, 18-36k against a 1.14M defense while M read 845k)
    fb.label('m_own')
    fb.op('Null', dst=orders)
    octl0 = b.field(ao, 'aiController')
    fb.op('JNull', reg=octl0, offset='m_ng')
    oaio0 = b.field(octl0, 'aiOrders')
    fb.op('JNull', reg=oaio0, offset='m_ng')
    fb.op('Mov', dst=orders, src=b.field(oaio0, 'orders'))
    fb.op('Mov', dst=mot, src=b.const('i32', -1))
    fb.op('Null', dst=moo)
    _foreign_order(fb, b, cx, orders, a, 'm_fx', mot, moo)
    fb.op('JAlways', offset='m_fn')
    fb.label('m_fx')  # the dispatch takes an army out of a siege of a village that is not the leader's (`_ready_gate`): available
    _takeable(fb, b, cx, a, mot, moo, be, 'm_bz')
    fb.label('m_fn')
    # ... nor one still far from the base that cannot arrive (a claimed army waiting at a far staging: the dispatch skips it
    # `refill`, so counting it kept the ring's mass bar out of reach); the wave and the ring march stay as they are
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', a, be), b=b.const('f64', BC_MUSTER_R), offset='m_ng')
    _arrive_gate(fb, b, cx, helpers, a, be, 'm_rf', 'm_ngo', route=True)  # places 'm_ngo' itself, after its test: a pass falls through
    fb.op('JAlways', offset='m_ng')
    fb.label('m_pre')
    _arrive_gate(fb, b, cx, helpers, a, be, 'm_rf', 'm_rok', route=True)
    # ... and the muster must be able to take it (muster.py's entry: `free`, or one the campaign already claimed): an army in a
    # Resupply / Defense / Discovery / Military order, or between BC_DEP_* and vanilla's 0.9 resupply trigger with no claim of ours,
    # is on a heal trip (vanilla sends it 400-900 away, `skip busy`), not mustered. Counting it let the go start on M 1.2-1.5M
    # with a ring of 0.1-0.3M (match 20261217-013103: ring / M 0.27 at best, 0 at three aborts)
    fb.op('Null', dst=orders)
    octl = b.field(ao, 'aiController')  # null for a human player
    fb.op('JNull', reg=octl, offset='m_ord')
    oaio = b.field(octl, 'aiOrders')
    fb.op('JNull', reg=oaio, offset='m_ord')
    fb.op('Mov', dst=orders, src=b.field(oaio, 'orders'))
    fb.label('m_ord')
    fb.op('Call2', dst=mok, fun=free, arg0=a, arg1=orders)
    fb.op('JTrue', cond=mok, offset='m_fok')
    fb.op('Mov', dst=mot, src=b.const('i32', -1))
    fb.op('Null', dst=moo)
    _foreign_order(fb, b, cx, orders, a, 'm_tx', mot, moo)
    fb.op('JAlways', offset='m_tn')
    fb.label('m_tx')  # a siege the dispatch would take counts as free (the same `_takeable`)
    _takeable(fb, b, cx, a, mot, moo, be, 'm_lq')
    fb.op('JAlways', offset='m_fok')
    # a leader-village press (Military siege of the base owner's village) before the go: its army is reachable power. The press
    # yields once the campaign leaves attrition (strat `drop why camp`; an occupation under way finishes), so counting it only
    # in the entry reach ends the deadlock where Pm excluded the army, the base read out of reach, and phase 0 kept pressing
    # (killplan 20261217-151125: Fremen's 12 armies sat 740k in Annex / Liberate sieges of Atreides villages g3330-4155 while Pm
    # read 57-570k against an entry bar of ~1.0M). Pm only: M and the dispatch still treat the army as busy
    fb.label('m_lq')
    fb.op('JSGte', a=gph, b=b.const('i32', 2), offset='m_tn')
    _leader_press(fb, b, cx, mot, moo, be, 'm_tn')
    fb.op('Add', dst=pm, a=pm, b=q)
    fb.op('JNotEq', a=ao, b=fac, offset='ma')
    fb.op('Add', dst=pmo, a=pmo, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_PRESS))
    _flux(fb, b, cx, a, scode, bcmx, fids, ffrm, fto, fmore)
    fb.op('JAlways', offset='ma')
    fb.label('m_tn')
    _age(fb, b, cx, bcmc, a, t, 'm_bz', dst=mage)
    fb.op('JSGt', a=mage, b=b.const('f64', CLAIM_TTL), offset='m_bz')
    _rallying(fb, b, cx, a, t, 'm_fok', 'm_tm')
    fb.label('m_tm')
    # departing / on-ring Phase-2 marchers hold P_RAZE + march_member (rejected by `_rallying` -> `m_tm`);
    # count them in M (matching member.py `_ours_claimed`) unless held by a non-takeable foreign order (`mot >= 0`)
    fb.op('JSGte', a=mot, b=b.const('i32', 0), offset='m_bz')
    bks.march_member(fb, b, cx, a, 'm_fok', 'm_bz', be=be, fac=fac)
    fb.label('m_fok')
    fb.label('m_ng')
    fb.op('Add', dst=pm, a=pm, b=q)
    fb.op('JNotEq', a=ao, b=fac, offset='mg_pmo')
    fb.op('Add', dst=pmo, a=pmo, b=q)
    fb.label('mg_pmo')
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_PM))  # in Pm only (outside the circle) ...
    fb.op('JFalse', cond=inm, offset='m_nn')
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_M))  # ... or in M and Pm
    fb.op('Add', dst=mm_, a=mm_, b=q)
    # `mo` (the go bar's coalition reading, Mc) counts only an army the go can send: the march's reach test (`nrch`), read in this pass
    _arrive_gate(fb, b, cx, helpers, a, be, 'm_mo', 'm_mok', full=True, route=True, idle=True)
    fb.op('Add', dst=mo, a=mo, b=q)
    fb.label('m_mo')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, be), b=b.const('f64', BC_M_R), offset='m_nn')
    fb.op('Add', dst=mn, a=mn, b=q)
    fb.label('m_nn')
    _flux(fb, b, cx, a, scode, bcmx, fids, ffrm, fto, fmore)
    fb.op('JFalse', cond=inm, offset='ma')  # outside the circle: reachable (Pm) but not near power
    pmv = b.call('haxe.ds.ObjectMap.get', bcpm, fb.dyn(ao))
    pmq = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pmq, src=zero)
    fb.op('JNull', reg=pmv, offset='pm_n')
    fb.op('SafeCast', dst=pmq, src=pmv)
    fb.label('pm_n')
    fb.op('Add', dst=pmq, a=pmq, b=q)
    b.call('haxe.ds.ObjectMap.set', bcpm, fb.dyn(ao), fb.dyn(pmq))
    fb.op('JAlways', offset='ma')
    # Pm's exclusions (each branch adds the army's power q, then rejoins its old path): no staging structure beyond
    # BC_MUSTER_R (`nostg`), below the life floor (`life`) or failing the arrival projection (`gate`) at the arrival gate,
    # not free and not claimed (`busy`: an order, or free's own life / supply floors)
    fb.label('m_ns')
    fb.op('Add', dst=xns, a=xns, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_NOSTG))
    _flux(fb, b, cx, a, scode, bcmx, fids, ffrm, fto, fmore)
    fb.op('JAlways', offset='ma')
    fb.label('m_bz')
    # an army on a Resupply trip before the go is reachable power (killplan 173548: 244 of 250 armies that left for Resupply were
    # back in the muster's states within 120 s, 6 later; Pm sat 0.4-0.7M against Da 0.3-0.5M for 1420 s while P was 1.5M). Pm
    # only, like the leader press: M and the dispatch still treat it as busy. It must pass the life floor and the max-supply
    # projection (the same tests as an army short of supply now): a trip that would end 400+ out never arrives
    fb.op('JNotEq', a=mot, b=b.const('i32', RESUPPLY), offset='m_bz2')
    fb.op('JSGte', a=gph, b=b.const('i32', 2), offset='m_bz2')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, BC_DEP_LIFE), offset='m_bz2')
    _arrive_gate(fb, b, cx, helpers, a, be, 'm_bz2', 'm_brk', full=True, route=True)
    fb.op('Add', dst=xbk, a=xbk, b=q)
    fb.op('Add', dst=pm, a=pm, b=q)
    fb.op('Add', dst=pmo, a=pmo, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_BRESK))
    _flux(fb, b, cx, a, scode, bcmx, fids, ffrm, fto, fmore)
    fb.op('JAlways', offset='ma')  # Pm only: never the near power (`m_nn` adds an in-circle army to `bcpm`)
    fb.label('m_bz2')
    fb.op('Add', dst=xbz, a=xbz, b=q)
    fb.op('JEq', a=mot, b=b.const('i32', RESUPPLY), offset='m_br')
    fb.op('JEq', a=mot, b=b.const('i32', MILITARY), offset='m_bm')
    fb.op('JEq', a=mot, b=b.const('i32', DEFENSE), offset='m_bd')
    fb.op('JEq', a=mot, b=b.const('i32', DISCOVERY), offset='m_bi')
    fb.op('JSGt', a=mot, b=b.const('i32', 0), offset='m_bo')
    hcp, hcv = fb.reg(cx.t('f64')), b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkp'), fb.dyn(a))
    fb.op('JNull', reg=hcv, offset='m_bo')
    fb.op('SafeCast', dst=hcp, src=hcv)
    fb.op('JNotEq', a=hcp, b=b.const('f64', P_HEAL), offset='m_bo')
    _age(fb, b, cx, _global_map(fb, b, cx, 'tkt'), a, t, 'm_bo', dst=mage)  # a live claim (refreshed within CLAIM_TTL)
    fb.op('JSGt', a=mage, b=b.const('f64', CLAIM_TTL), offset='m_bo')
    fb.op('Add', dst=xbh, a=xbh, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_BHEAL))
    fb.op('JAlways', offset='m_nn')
    fb.label('m_br')
    fb.op('Add', dst=xbr, a=xbr, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_BRES))
    fb.op('JAlways', offset='m_nn')
    fb.label('m_bm')
    fb.op('Add', dst=xbm, a=xbm, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_BMIL))
    fb.op('JAlways', offset='m_nn')
    fb.label('m_bd')
    fb.op('Add', dst=xbd, a=xbd, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_BDEF))
    fb.op('JAlways', offset='m_nn')
    fb.label('m_bi')
    fb.op('Add', dst=xbi, a=xbi, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_BDIS))
    fb.op('JAlways', offset='m_nn')
    fb.label('m_bo')
    fb.op('Add', dst=xbo, a=xbo, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_BOTH))
    fb.op('JAlways', offset='m_nn')
    fb.label('m_rf')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, BC_DEP_LIFE), offset='m_lf')
    # `gfar`, a part of `gate`: refused even at max supply (the walk off our land costs more than the army carries, a Supply
    # Drop's credit included; max supply only for an army under vanilla's 90 % resupply trigger, else its own supply: killplan 052625,
    # 12 Smugglers armies at su 93-99 % counted `sh` (Pm 652k opened the go) and sat `skip refill`, nothing ever refilled them). An army that
    # passes at max supply and is only short now arrives once it is resupplied: it is
    # reachable power, so Pm counts it (`sh` on the `pmx` row; M still does not: the go sends what is ready). Killplan 165117:
    # Smugglers' Pm share swung 31k - 460k and Harkonnen's 0 - 312k between rows 60 s apart with P steady at ~1.46M, `gate`
    # minus `gfar` up to 323k / 277k: armies cross the supply floor as they resupply and walk, and every swing under the 1.5 x Da
    # go bar reset the phase's 20 s hold
    _arrive_gate(fb, b, cx, helpers, a, be, 'm_gf', 'm_gp', full=True, route=True, idle=True)
    fb.op('Add', dst=xsh, a=xsh, b=q)
    fb.op('Add', dst=pm, a=pm, b=q)
    fb.op('Add', dst=pmo, a=pmo, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_SHORT))
    fb.op('JAlways', offset='m_nn')
    fb.label('m_gf')
    fb.op('Add', dst=xgt, a=xgt, b=q)
    fb.op('Add', dst=xgf, a=xgf, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_GFAR))
    fb.op('JAlways', offset='m_nn')
    fb.label('m_lf')
    fb.op('Add', dst=xlf, a=xlf, b=q)
    fb.op('Mov', dst=scode, src=b.const('i32', FLUX_LIFE))
    fb.op('JAlways', offset='m_nn')
    fb.label('mad')
    # the `mflux` row: the armies that changed state (id, from code, to code) in this pass, FLUX_MAX at most, `more` = the rest
    fb.op('JSGt', a=b.field(fids, 'length'), b=b.const('i32', 0), offset='mf_log')
    fb.op('JSLte', a=fmore, b=b.const('i32', 0), offset='mf_end')
    fb.label('mf_log')
    _log_ev(fb, b, cx, helpers, 'mflux', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('tf', bks.tgt_kind(fb, b, cx, be)), ('a', fids), ('from', ffrm), ('to', fto), ('more', fb.dyn(fmore))])
    fb.label('mf_end')
    # credit data-derived structure-amplifying units (focus.struct_amp_units(), e.g. Corrino C_Special Incinerators):
    # >= BC_AMP_MIN living controllable units in fac's stack activates ExoticCompounds burn-stacking (x BC_AMP_K on
    # po / pmo, and on mo / mm_ when >= BC_AMP_MIN are in muster FLUX_M). Runs after `mad` so `ma - 2` stays intact.
    amp_kinds = sorted(struct_amp_units())
    if amp_kinds:
        amp_n, amp_m = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
        fb.op('Mov', dst=amp_n, src=b.const('i32', 0))
        fb.op('Mov', dst=amp_m, src=b.const('i32', 0))
        ama = _army_loop(fb, b, sarr, b.field(sarr, 'length'), k, 'amp_l', 'amp_d')
        fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ama), b=fac, offset='amp_l')
        fb.op('JNotNull', reg=b.field(ama, 'harvestComponent'), offset='amp_l')
        fb.op('JFalse', cond=b.call('ent.Unit.hasControl', ama), offset='amp_l')
        amk = b.cast(fb.get(ama, 'kind'), 'String')
        fb.op('JNull', reg=amk, offset='amp_l')
        for ak_ in amp_kinds:
            fb.op('JEq', a=b.call('String.__compare', amk, fb.dyn(fb.string(ak_))), b=b.const('i32', 0), offset='amp_hit')
        fb.op('JAlways', offset='amp_l')
        fb.label('amp_hit')
        fb.op('Incr', dst=amp_n)
        amv = b.call('haxe.ds.ObjectMap.get', bcmx, fb.dyn(ama))
        fb.op('JNull', reg=amv, offset='amp_l')
        fb.op('SafeCast', dst=scode, src=amv)
        fb.op('JNotEq', a=scode, b=b.const('i32', FLUX_M), offset='amp_l')
        fb.op('Incr', dst=amp_m)
        fb.op('JAlways', offset='amp_l')
        fb.label('amp_d')
        fb.op('JSLt', a=amp_n, b=b.const('i32', BC_AMP_MIN), offset='amp_ns')
        fb.op('Mul', dst=q, a=po, b=_ratio(fb, b, BC_AMP_K - 1.0))
        fb.op('Add', dst=po, a=po, b=q)
        fb.op('Add', dst=pp, a=pp, b=q)
        fb.op('Mul', dst=q, a=pmo, b=_ratio(fb, b, BC_AMP_K - 1.0))
        fb.op('Add', dst=pmo, a=pmo, b=q)
        fb.op('Add', dst=pm, a=pm, b=q)
        fb.label('amp_ns')
        fb.op('JSLt', a=amp_m, b=b.const('i32', BC_AMP_MIN), offset='amp_end')
        fb.op('Mul', dst=q, a=mo, b=_ratio(fb, b, BC_AMP_K - 1.0))
        fb.op('Add', dst=mo, a=mo, b=q)
        fb.op('Add', dst=mm_, a=mm_, b=q)
        fb.label('amp_end')
    # the `pmx` row (diagnostic, no behavior): why P exceeds Pm, per reason (a pass's armies sum to P - Pm; one row per
    # faction per 60 s)
    # this member's own P / Pm, posted for the others (maps `bcpo` / `bcpq` faction -> power, `bcpot` when, `bcpob` the base): every
    # reporter's P / Pm is its own armies plus the fresh posts of the factions at war with the leader and not with it
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.P_POST), fb.dyn(fac), fb.dyn(po))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.PM_POST), fb.dyn(fac), fb.dyn(pmo))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.MO_POST), fb.dyn(fac), fb.dyn(mo))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.GF_POST), fb.dyn(fac), fb.dyn(xgf))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.P_POST_T), fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.P_POST_B), fb.dyn(fac), fb.dyn(be))
    ppost, ppq = _global_map(fb, b, cx, bks.P_POST), fb.reg(cx.t('f64'))
    pfx = _partner_loop(fb, b, cx, st, fac, ld, be, t, 'pql', 'pq_d')
    pfv = b.call('haxe.ds.ObjectMap.get', ppost, fb.dyn(pfx))
    fb.op('JNull', reg=pfv, offset='pql')
    fb.op('SafeCast', dst=ppq, src=pfv)
    fb.op('Add', dst=pp, a=pp, b=ppq)
    pfw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PM_POST), fb.dyn(pfx))
    fb.op('JNull', reg=pfw, offset='pql')
    fb.op('SafeCast', dst=ppq, src=pfw)
    fb.op('Add', dst=pm, a=pm, b=ppq)
    pfm = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.MO_POST), fb.dyn(pfx))
    fb.op('JNull', reg=pfm, offset='pql')
    fb.op('SafeCast', dst=ppq, src=pfm)
    fb.op('Add', dst=mc, a=mc, b=ppq)
    fb.op('JAlways', offset='pql')
    fb.label('pq_d')
    fb.op('Add', dst=mc, a=mc, b=mo)
    _throttle(fb, b, cx, 'bcpmx', fac, 60, 'pmx_d')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'pmx'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('busy', xbz), ('gate', xgt),
                                          ('gfar', xgf), ('sh', xsh), ('br', xbr), ('brk', xbk), ('bh', xbh), ('bm', xbm), ('bd', xbd), ('bi', xbi), ('bo', xbo), ('life', xlf), ('nostg', xns), ('pm', pm), ('p', pp), ('pmo', pmo), ('po', po)])
    fb.label('pmx_d')
    # the go ends on the strongest member's M (maps `bcmm` / `bcmmt` faction -> M / when, fresh <= BC_D_FRESH s; match
    # 65: Harkonnen, at war with Fremen, counted only its own 313k and ended the shared go 30 s in, while Fremen's 857k
    # walked in: Fremen's 11 armies turned back to muster)
    bcmm, bcmmt = _global_map(fb, b, cx, bks.M_POST), _global_map(fb, b, cx, bks.M_POST_T)
    b.call('haxe.ds.ObjectMap.set', bcmm, fb.dyn(fac), fb.dyn(mm_))
    b.call('haxe.ds.ObjectMap.set', bcmmt, fb.dyn(fac), fb.dyn(t))
    bcmmb = _global_map(fb, b, cx, bks.M_POST_B)  # ... posted for this base (another campaign's M doesn't count)
    b.call('haxe.ds.ObjectMap.set', bcmmb, fb.dyn(fac), fb.dyn(be))
    gm, gmq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gm, src=mm_)
    gmfs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=gmfs, offset='gm_d')
    gmk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=gmk, src=b.const('i32', 0))
    b.loop_head('gml')
    fb.op('JSGte', a=gmk, b=b.field(gmfs, 'length'), offset='gm_d')
    gmx = b.call('hl.types.ArrayObj.getDyn', gmfs, gmk)
    fb.op('Incr', dst=gmk)
    bks.wave_member(fb, b, cx, st, gmx, be, 'gml')
    bks.power_post(fb, b, gmx, fb.dyn(be), bcmmb, bcmmt, t, BC_D_FRESH, gmq, 'gml')
    gmv = b.call('haxe.ds.ObjectMap.get', bcmm, gmx)
    fb.op('JNull', reg=gmv, offset='gml')
    fb.op('SafeCast', dst=gmq, src=gmv)
    fb.op('JSLte', a=gmq, b=gm, offset='gml')
    fb.op('Mov', dst=gm, src=gmq)
    fb.op('JAlways', offset='gml')
    fb.label('gm_d')
    _give(c, dd=dd, dg=dg, dk=dk, gm=gm, mc=mc, mm_=mm_, mn=mn, pm=pm, pmo=pmo, po=po, pp=pp, q=q, sarr=sarr)
