"""No-target cooldown right after an InsufficientSupply launch end (`build_supply_block`, behave.py) and its army state row.

Moved out of scoring.py (rule size limit); scoring.py re-exports `build_supply_block`.
"""
from rules.common import *  # noqa: F401,F403
from rules.annex.dropwant import emit_drop_want
from rules.annex.pannexreach import emit_pannex_reach
from rules.goals import _capture_focus
from rules.pannexpolicy import _pannex_holder
from rules.quirks import _emit_mb_adj_hops
from rules.vgate import gate_site
from rules.world import _is_assassin

AREACH_TTL = 60.0  # s: expire sticky NotEnoughArmies / ArmyNotStrongEnough `aend` lockout in `areach`
OPEN_VSUP_K = 0.85        # supply cap factor for Path 1 (opening expansion / neutral 1-hop `vsq` check)
ADJ_VSUP_K = 0.80         # supply cap factor for Path 2 (1-hop non-deep-desert village raw `SUP_WALK` check)
ADJ_OWN_ZONE_R = 85.0     # u: own-territory interior radius (units do not drain Supply while crossing own zone)
ADJ_MIN_SUP_RATIO = 0.70  # min sup/maxSupply for 1-hop/opening supply pass (rejects low-supply <50-70% units)


def emit_aend_fresh(fb, b, cx, fac, reasons, yes, no):
    """Jump to `yes` when `fac`'s last action-end reason (`aend`) matches one of `reasons` AND its timestamp
    (`aendt`) is within AREACH_TTL s; otherwise jump to `no` (or fall through into `no`)."""
    rkv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'aend'), fb.dyn(fac))
    fb.op('JNull', reg=rkv, offset=no)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'aendt'), fb.dyn(fac))
    fb.op('JNull', reg=tv, offset=no)
    ts = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ts, src=tv)
    fb.op('Sub', dst=ts, a=b.field(_state(fb, b, cx), 'time'), b=ts)
    fb.op('JSGt', a=ts, b=b.const('f64', AREACH_TTL), offset=no)
    rks = b.cast(rkv, 'String')
    for nm_ in reasons:
        fb.op('JEq', a=b.call('String.__compare', rks, fb.dyn(fb.string(nm_))), b=b.const('i32', 0), offset=yes)


def _build_vsup_1hop(cx, land):
    """Standalone HL helper: `(fac, army, tgt) -> bool` shared by `join.py`, `annex/supplyblock.py` (`emit_areach`),
    `fieldable.py`, `capcontest.py`, and `siege.py`.
    PRECONDITION: callers MUST invoke `helpers['vsupd'](fac, army, tgt)` immediately before calling this helper so
    that global map `vsq[army]` holds the fresh priced supply cost for this `(fac, army, tgt)` pair (read by Path 1).
    Fallback when `vsupd` rejects `army` -> `tgt`, always requiring healthy supply (`sup >= 0.70 * ms`):
    1. Opening expansion (`structures.length <= 2`) or neutral village 1-hop from an own zone: pass if `vsq[army] <= 0.85 * sup`.
    2. 1-hop non-deep-desert village / renegade-base march (`!Zone.isDeepDesert(tz)`, `tgt.isVillage() || tgt.isRenegadeBase()`, and either bordering an
       own zone `own_nbr` OR 1-hop Main Base ring `hp == 1` via `getDistanceToPlayerBase` + `_emit_mb_adj_hops` for Base #1 & #2):
       when `army` stands inside `tz`, OR in OWN territory (`az.owner == fac`) that borders `tz` directly (`az_nbr`)
       or reaches `tz` purely through contiguous own territory (BFS over `owner == fac` neighbor zones, so armies
       walking across own land resupply along the way while armies in neutral/enemy desert or disconnected own islands
       still pay full desert supply), discount own-territory interior distance (`d_out = min(d, max(0, land(fac, tgt) - 85))`)
       — or use `d` if already inside `tz` — and pass if raw non-owned walk drain `d_out * SUP_WALK <= 0.80 * sup`."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    zero = b.const('f64', 0)
    ms, sup = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ms, src=b.call('ent.Army.get_maxSupply', 1))
    fb.op('JSGt', a=ms, b=zero, offset='has_ms')
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='end')
    fb.label('has_ms')
    fb.op('Mov', dst=sup, src=b.call('ent.Army.get_supply', 1))
    fb.op('JSLte', a=sup, b=zero, offset='end')
    smin = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=smin, a=ms, b=_ratio(fb, b, ADJ_MIN_SUP_RATIO))
    fb.op('JSLt', a=sup, b=smin, offset='end')
    is_open = fb.reg(cx.t('bool'))
    is_neut = fb.reg(cx.t('bool'))
    is_vil = fb.reg(cx.t('bool'))
    own_nbr = fb.reg(cx.t('bool'))
    az_nbr = fb.reg(cx.t('bool'))
    for _br in (is_open, is_neut, is_vil, own_nbr, az_nbr):
        fb.op('Bool', dst=_br, value=False)
    sa = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sa, offset='no_open')
    fb.op('JSGt', a=b.field(sa, 'length'), b=b.const('i32', 2), offset='no_open')
    fb.op('Bool', dst=is_open, value=True)
    fb.label('no_open')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', 2), offset='not_neut')
    fb.op('Bool', dst=is_neut, value=True)
    fb.label('not_neut')
    tst = b.as_a(2, 'ent.Structure', 'not_vil')
    fb.op('Mov', dst=is_vil, src=b.call('ent.Structure.isVillage', tst))
    fb.op('JTrue', cond=is_vil, offset='not_vil')
    fb.op('Mov', dst=is_vil, src=b.call('ent.Structure.isRenegadeBase', tst))
    fb.label('not_vil')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=1)
    az = b.call('ent.Entity.get_zone', ae)
    tz = b.call('ent.Entity.get_zone', 2)
    fb.op('JNull', reg=tz, offset='chk_p1')
    nbrs = b.field(tz, 'neighbors')
    fb.op('JNull', reg=nbrs, offset='chk_p1')
    ni = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ni, src=b.const('i32', 0))
    b.loop_head('nbl')
    fb.op('JSGte', a=ni, b=b.field(nbrs, 'length'), offset='nbd')
    nzd = b.call('hl.types.ArrayObj.getDyn', nbrs, ni)
    fb.op('Incr', dst=ni)
    fb.op('JNull', reg=nzd, offset='nbl')
    nz = b.as_a(nzd, 'ent.Zone', 'nbl')
    fb.op('JNotEq', a=b.field(nz, 'owner'), b=0, offset='nb_az')
    fb.op('Bool', dst=own_nbr, value=True)
    fb.label('nb_az')
    fb.op('JNull', reg=az, offset='nbl')
    fb.op('JNotEq', a=nz, b=az, offset='nbl')
    fb.op('Bool', dst=az_nbr, value=True)
    fb.op('JAlways', offset='nbl')
    fb.label('nbd')
    fb.op('JFalse', cond=is_neut, offset='chk_p1')
    fb.op('JFalse', cond=is_vil, offset='chk_p1')
    fb.op('JFalse', cond=own_nbr, offset='chk_p1')
    fb.op('Bool', dst=is_open, value=True)
    fb.label('chk_p1')
    cap = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=cap, a=sup, b=_ratio(fb, b, OPEN_VSUP_K))
    fb.op('JFalse', cond=is_open, offset='chk_p2')
    ov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'vsq'), fb.dyn(ae))
    fb.op('JNull', reg=ov, offset='chk_p2')
    oc = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=oc, src=ov)
    fb.op('JSGt', a=oc, b=cap, offset='chk_p2')
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='end')
    fb.label('chk_p2')
    fb.op('JNull', reg=tz, offset='end')
    fb.op('JTrue', cond=b.call('ent.Zone.isDeepDesert', tz), offset='end')
    fb.op('JFalse', cond=is_vil, offset='end')
    fb.op('JNull', reg=az, offset='end')
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    hp = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=hp, fun=gdb.findex.value, arg0=tz, arg1=0, arg2=gnull)
    _emit_mb_adj_hops(fb, b, cx, 0, tz, hp)
    fb.op('JEq', a=hp, b=b.const('i32', 1), offset='tgt_ok')
    fb.op('JFalse', cond=own_nbr, offset='end')
    fb.label('tgt_ok')
    d_out = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=d_out, src=b.call('ent.Entity.getDistTo', ae, 2))
    fb.op('JEq', a=az, b=tz, offset='chk_cost')
    fb.op('JNotEq', a=b.field(az, 'owner'), b=0, offset='end')
    fb.op('JTrue', cond=az_nbr, offset='az_ok')
    # Army is in an owned zone not directly bordering `tz`: BFS through contiguous own territory
    # (`owner == fac` neighbor zones) so multi-hop own-land walks resupply along the way, while armies in
    # disconnected own islands (separated by neutral/enemy desert) remain rejected.
    q = _new_array(fb, b, cx)
    b.call('hl.types.ArrayObj.push', q, fb.dyn(az))
    qi, bi = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=qi, src=b.const('i32', 0))
    fb.op('Mov', dst=bi, src=b.const('i32', 0))
    b.loop_head('bfs_q')
    fb.op('JSGte', a=qi, b=b.field(q, 'length'), offset='end')
    czd = b.call('hl.types.ArrayObj.getDyn', q, qi)
    fb.op('Incr', dst=qi)
    cz = b.as_a(czd, 'ent.Zone', 'bfs_q')
    cnb = b.field(cz, 'neighbors')
    fb.op('JNull', reg=cnb, offset='bfs_q')
    fb.op('Mov', dst=bi, src=b.const('i32', 0))
    b.loop_head('bfs_n')
    fb.op('JSGte', a=bi, b=b.field(cnb, 'length'), offset='bfs_q')
    nzd2 = b.call('hl.types.ArrayObj.getDyn', cnb, bi)
    fb.op('Incr', dst=bi)
    fb.op('JNull', reg=nzd2, offset='bfs_n')
    nz2 = b.as_a(nzd2, 'ent.Zone', 'bfs_n')
    fb.op('JEq', a=nz2, b=tz, offset='az_ok')
    fb.op('JNotEq', a=b.field(nz2, 'owner'), b=0, offset='bfs_n')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', q, fb.dyn(nz2)), offset='bfs_n')
    b.call('hl.types.ArrayObj.push', q, fb.dyn(nz2))
    fb.op('JAlways', offset='bfs_n')
    fb.label('az_ok')
    l2 = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=l2, fun=land, arg0=0, arg1=2)
    fb.op('Sub', dst=l2, a=l2, b=b.const('f64', ADJ_OWN_ZONE_R))
    fb.op('JSGte', a=l2, b=zero, offset='l2_pos')
    fb.op('Mov', dst=l2, src=zero)
    fb.label('l2_pos')
    fb.op('JSGte', a=l2, b=d_out, offset='chk_cost')
    fb.op('Mov', dst=d_out, src=l2)
    fb.label('chk_cost')
    fb.op('Mul', dst=cap, a=sup, b=_ratio(fb, b, ADJ_VSUP_K))
    cst = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=cst, a=d_out, b=_ratio(fb, b, SUP_WALK))
    fb.op('JSGt', a=cst, b=cap, offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def get_vsup_1hop(cx, helpers, land, new_ids=None):
    """Return cached HL function id for `_build_vsup_1hop(cx, land)`.
    PRECONDITION: callers MUST invoke `helpers['vsupd'](fac, army, tgt)` immediately prior so `vsq[army]` is fresh."""
    fid = helpers.get('_vsup_1hop')
    if fid is None:
        fid = _build_vsup_1hop(cx, land)
        helpers['_vsup_1hop'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def emit_areach(fb, b, cx, helpers, n, res, new_ids):
    """Supply reach drop & Peaceful Annexation reach check for `build_scoring` (extracted from `annex/scoring.py`).
    Runs on Annex / Pillage scoring passes: after a fresh NotEnoughArmies / ArmyNotStrongEnough launch end, drops
    candidates that no army can reach (`vsupd` or `get_vsup_1hop`); otherwise checks Peaceful Annexation for the
    capture focus on Annex passes. Logs `areach` (f, n dropped, pa) per faction per 60 s."""
    rk_go, rk_no = _uid('rkg'), _uid('rkn')
    fb.op('JEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=rk_go)
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset=rk_no)
    fb.label(rk_go)
    rkg = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rkg, value=False)
    rkt = fb.reg(cx.t('i32'))  # focus village `__uid` (read only when rkg is false; 0 on the drop path)
    fb.op('Mov', dst=rkt, src=b.const('i32', 0))
    rk_yes, rk_pa, rk_body = _uid('rky'), _uid('rkq'), _uid('rkb')
    emit_aend_fresh(fb, b, cx, 1, ('NotEnoughArmies', 'ArmyNotStrongEnough'), rk_yes, rk_pa)
    fb.label(rk_pa)
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=rk_no)
    _pannex_holder(fb, b, cx, 1, rk_no)
    _fx, rktg, _rev = _capture_focus(fb, b, cx, 1, rk_no)
    fb.op('Mov', dst=rkt, src=rktg)
    fb.op('JAlways', offset=rk_body)
    fb.label(rk_yes)
    fb.op('Bool', dst=rkg, value=True)
    fb.label(rk_body)
    rkd = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rkd, src=b.const('i32', 0))
    rkused = fb.reg(cx.t('bool'))  # a Peaceful Annexation was started this pass (one at a time)
    fb.op('Bool', dst=rkused, value=False)
    rkpw = fb.reg(cx.t('String'))  # why the ability was not used on the last neutral village dropped (row `areach`)
    fb.op('Null', dst=rkpw)
    rki, rkj = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rki, src=b.const('i32', 0))
    rke = fb.reg(cx.t('ent.Entity'))
    rkok = fb.reg(cx.t('bool'))
    rkv1 = get_vsup_1hop(cx, helpers, helpers['land'], new_ids)
    b.loop_head('rkc')
    fb.op('JSGte', a=rki, b=n, offset='rkdone')
    fb.op('Mov', dst=rke, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, rki), 'ent.Entity'))
    fb.op('Incr', dst=rki)
    fb.op('JNull', reg=rke, offset='rkc')
    rkuo = _uid('rku')
    fb.op('JTrue', cond=rkg, offset=rkuo)
    fb.op('JNotEq', a=b.cast(fb.get(rke, '__uid'), 'i32'), b=rkt, offset='rkc')  # no drop: only the focus is judged
    fb.label(rkuo)
    rka, rkl = _my_armies(fb, b, 1, 'rkc')
    rky = _army_loop(fb, b, rka, rkl, rkj, 'rka', 'rkrm')
    fb.op('JNotNull', reg=b.field(rky, 'harvestComponent'), offset='rka')
    _is_assassin(fb, b, cx, rky, 'rka')
    fb.op('Call3', dst=rkok, fun=helpers['vsupd'], arg0=1, arg1=rky, arg2=rke)
    fb.op('JTrue', cond=rkok, offset='rkc')
    fb.op('Call3', dst=rkok, fun=rkv1, arg0=1, arg1=rky, arg2=rke)  # same 1-hop/own-zone check as join.py trippick
    fb.op('JTrue', cond=rkok, offset='rkc')
    fb.op('JAlways', offset='rka')
    fb.label('rkrm')
    emit_drop_want(fb, b, cx, helpers, rke)  # a faction without the ability: a payable village behind supply wants a Supply Drop (annex/dropwant.py)
    emit_pannex_reach(fb, b, cx, helpers, rke, rkused, rkpw)  # neutral: the Peaceful Annexation first (annex/pannexreach.py)
    fb.op('JFalse', cond=rkg, offset='rkc')  # the focus stays a candidate: an army that comes within reach still annexes it
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(rke))
    fb.op('Incr', dst=rkd)
    fb.op('JAlways', offset='rkc')
    fb.label('rkdone')
    fb.op('JSLte', a=rkd, b=b.const('i32', 0), offset=rk_no)
    _throttle(fb, b, cx, 'areach', 1, 60, rk_no)
    rkf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=rkf, src=rkd)
    _log_ev(fb, b, cx, helpers, 'areach', [('f', fb.get(1, 'kind')), ('n', rkf), ('pa', rkpw)])
    fb.label(rk_no)


def _army_state_row(fb, b, cx, helpers, names, ix, fac, rsn):
    """Row `nlarm` (f, r, ms, mf, df, rs, pt, dc, ot, au) when a siege launch ended without an army (NoAvailableArmy / NotEnoughArmies /
    ArmyNotStrongEnough), once per 20 s per faction: the units held by each of our order kinds, the reading `nolaunch` lacks. ms = Military
    siege orders (ArmySiege: Pillage / Annex / ...), mf = Military ArmyFight, df = Defense, rs = Resupply, pt = Patrol, dc = Discovery, ot =
    any other order; au = the Authority stock. Vanilla's Annex idle query takes life >= 0.9 (safe-regen armies), supply >= 0.9 and no order
    of priority >= 3, so an army in a Resupply order (below both) or a fight / Defense (prio 5) is never in it (Harkonnen g1731-2074:
    12 armies, 5-7 in ArmyFight / Defense / Resupply at a time, `pick` cand 0 while the all-armies simulation had sel 3-6)."""
    nl_do, nl_no = _uid('nld'), _uid('nln')
    for nm in ('NoAvailableArmy', 'NotEnoughArmies', 'ArmyNotStrongEnough'):
        if nm in names:
            fb.op('JEq', a=ix, b=b.const('i32', names.index(nm)), offset=nl_do)
    fb.op('JAlways', offset=nl_no)
    fb.label(nl_do)
    _throttle(fb, b, cx, 'nlarm', fac, 20, nl_no)
    ords = b.field(b.field(b.field(0, 'controller'), 'aiOrders'), 'orders')
    cnt = {}
    for k in ('ms', 'mf', 'df', 'rs', 'pt', 'dc', 'ot', 'ar', 'lo', 'su', 'fr'):
        cnt[k] = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=cnt[k], src=b.const('i32', 0))
    fb.op('JNull', reg=ords, offset=nl_no + 'r')
    k, tix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    lp, ldone = _uid('nll'), _uid('nle')
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head(lp)
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset=ldone)
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', lp)
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset=lp)
    n = b.field(ou, 'length')
    ot = b.field(o, 'type')
    fb.op('JNull', reg=ot, offset=lp)
    fb.op('EnumIndex', dst=tix, value=ot)
    for code, key in ((DEFENSE, 'df'), (RESUPPLY, 'rs'), (PATROL, 'pt'), (DISCOVERY, 'dc')):
        nx = _uid('nlk')
        fb.op('JNotEq', a=tix, b=b.const('i32', code), offset=nx)
        fb.op('Add', dst=cnt[key], a=cnt[key], b=n)
        fb.op('JAlways', offset=lp)
        fb.label(nx)
    oth = _uid('nlo')
    fb.op('JNotEq', a=tix, b=b.const('i32', MILITARY), offset=oth)
    act = b.cast(fb.get(o, 'action'), 'String')
    fight = _uid('nlf')
    fb.op('JNull', reg=act, offset=fight + 's')
    fb.op('JEq', a=b.call('String.__compare', act, fb.dyn(fb.string('ArmyFight'))), b=b.const('i32', 0), offset=fight)
    fb.label(fight + 's')
    fb.op('Add', dst=cnt['ms'], a=cnt['ms'], b=n)
    fb.op('JAlways', offset=lp)
    fb.label(fight)
    fb.op('Add', dst=cnt['mf'], a=cnt['mf'], b=n)
    fb.op('JAlways', offset=lp)
    fb.label(oth)
    fb.op('Add', dst=cnt['ot'], a=cnt['ot'], b=n)
    fb.op('JAlways', offset=lp)
    fb.label(ldone)
    fb.label(nl_no + 'r')
    # per army, the first reason vanilla's idle query (getUnits) would drop it: lo = life below MIN_LIFE (safe-regen armies only),
    # su = supply below MIN_SUPPLY, otherwise in one of our orders (counted above), otherwise fr = free for the launch. ar = all
    # live armies. A launch that failed with fr > 0 lost its armies to the target (rules/join.py `trippick`: no walk passes
    # the supply check) or to its strength (`pick` sel 0); `id` = the idle list vanilla's query returned (map `sidle`, -1 none)
    nla_d = _uid('nlad')
    nla_arr, nla_len = _my_armies(fb, b, fac, nla_d)
    nai = fb.reg(cx.t('i32'))
    nla = _uid('nla')
    na = _army_loop(fb, b, nla_arr, nla_len, nai, nla, nla_d)
    fb.op('Incr', dst=cnt['ar'])
    nla_s, nla_o, nla_f = _uid('nlas'), _uid('nlao'), _uid('nlaf')
    fb.op('JFalse', cond=b.call('ent.Unit.hasSafeRegen', na), offset=nla_s)
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', na), b=_ratio(fb, b, MIN_LIFE), offset=nla_s)
    fb.op('Incr', dst=cnt['lo'])
    fb.op('JAlways', offset=nla)
    fb.label(nla_s)
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', na), offset=nla_o)
    nlm = b.call('ent.Army.get_maxSupply', na)
    fb.op('JSLte', a=nlm, b=b.const('f64', 0), offset=nla_o)
    nlr = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=nlr, a=b.call('ent.Army.get_supply', na), b=nlm)
    fb.op('JSGte', a=nlr, b=_ratio(fb, b, MIN_SUPPLY), offset=nla_o)
    fb.op('Incr', dst=cnt['su'])
    fb.op('JAlways', offset=nla)
    fb.label(nla_o)
    fb.op('JNull', reg=ords, offset=nla_f)
    nlk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nlk, src=b.field(ords, 'length'))
    nlq = _uid('nlq')
    b.loop_head(nlq)
    fb.op('JSLte', a=nlk, b=b.const('i32', 0), offset=nla_f)
    fb.op('Sub', dst=nlk, a=nlk, b=b.const('i32', 1))
    nlo = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, nlk), 'logic.ai.AIOrder', nlq)
    nlu = b.field(nlo, 'units')
    fb.op('JNull', reg=nlu, offset=nlq)
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', nlu, fb.dyn(na)), offset=nla)
    fb.op('JAlways', offset=nlq)
    fb.label(nla_f)
    fb.op('Incr', dst=cnt['fr'])
    fb.op('JAlways', offset=nla)
    fb.label(nla_d)
    nlid = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nlid, src=b.const('i32', -1))
    nlsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sidle'), fb.dyn(fac))
    nlsn = _uid('nlsn')
    fb.op('JNull', reg=nlsv, offset=nlsn)
    fb.op('SafeCast', dst=nlid, src=nlsv)
    fb.label(nlsn)
    _log_ev(fb, b, cx, helpers, 'nlarm', [('f', fb.get(fac, 'kind')), ('r', rsn)] + [(key, cnt[key]) for key in cnt]
            + [('id', nlid), ('au', b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))])
    fb.label(nl_no)


def build_supply_block(cx, helpers, new_ids):
    """`supblk`: AIMilitary.onActionEnd (every call site outside our wrappers) -> wrapper: an action ended
    InsufficientSupply (vanilla's path supply check at launch: the lowest army supply below the trip's cost) marks map
    `supf` faction -> now. The scoring wrapper's supply memory reads it (a target whose last order died in Waiting
    after that stamp died of supply, not of another cancel); there is no faction-wide block any more (was SUP_BLOCK
    120 s, dropped: it hid every target, near ones too, and kept no memory of the one that failed). Logs `supblk` (f, k)."""
    oe = cx.fn('logic.ai.AIMilitary.onActionEnd')
    ft = cx.code.types[oe.type.value].definition
    names = [c.name.resolve(cx.code) for c in cx.code.types[ft.args[2].value].definition.constructs]
    isup = names.index('InsufficientSupply')
    fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=oe.type.value)
    b = B(fb)
    r = fb.reg(ft.ret.value)
    fb.op('CallN', dst=r, fun=oe.findex.value, args=list(range(len(ft.args))))  # vanilla, outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=2, offset='end')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=2)
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    # the faction's last gauge end reason by name (map `aend`): rules/siege.py logs it as `nolaunch` when the launch it ended made no
    # order (NotEnoughArmies / ArmyNotStrongEnough / NoAvailableArmy: Fremen's Arn-Al'nit, 49 `stuck` rows without a cause)
    rsn = fb.reg(cx.t('String'))
    fb.op('Null', dst=rsn)
    for i_, nm_ in enumerate(names):
        nx_ = _uid('er')
        fb.op('JNotEq', a=ix, b=b.const('i32', i_), offset=nx_)
        fb.op('Mov', dst=rsn, src=fb.string(nm_))
        fb.op('JAlways', offset='er_d')
        fb.label(nx_)
    fb.label('er_d')
    fb.op('JNull', reg=rsn, offset='er_n')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'aend'), fb.dyn(fac), fb.dyn(rsn))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'aendt'), fb.dyn(fac), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.label('er_n')
    _army_state_row(fb, b, cx, helpers, names, ix, fac, rsn)
    fb.op('JNotEq', a=ix, b=b.const('i32', isup), offset='end')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'supf'), fb.dyn(fac), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    _log_ev(fb, b, cx, helpers, 'supblk', [('f', fb.get(fac, 'kind')), ('k', 1)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    new_ids.add(w)
    n = 0
    for f in cx.code.functions:  # every caller but this wrapper (the ai-log trace wrapper too: it chains)
        if f.findex.value == w:
            continue
        for op in f.ops:
            if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == oe.findex.value:
                gate_site(cx, op, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
                n += 1
    if not n:
        raise ValueError('supblk: no onActionEnd call site')
    return {'supply-block': n}
