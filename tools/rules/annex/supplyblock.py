"""No-target cooldown right after an InsufficientSupply launch end (`build_supply_block`, behave.py) and its army state row.

Moved out of scoring.py (rule size limit); scoring.py re-exports `build_supply_block`.
"""
from rules.common import *  # noqa: F401,F403
from rules.vgate import gate_site

AREACH_TTL = 60.0  # s: expire sticky NotEnoughArmies / ArmyNotStrongEnough `aend` lockout in `areach`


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


def emit_base1_reach(fb, b, cx, fac, ent, has_army, gdb, gnull, yes):
    """Jump to `yes` (keep candidate reachable) when `fac` has >= 1 combat army (`has_army`) and `ent`'s zone
    borders ANY active player Main Base (`getDistanceToPlayerBase(fac) == 1`, including ImpBase #2)."""
    sk = _uid('rkb1')
    fb.op('JFalse', cond=has_army, offset=sk)
    z = b.call('ent.Entity.get_zone', ent)
    fb.op('JNull', reg=z, offset=sk)
    hp = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=hp, fun=gdb.findex.value, arg0=z, arg1=fac, arg2=gnull)
    fb.op('JEq', a=hp, b=b.const('i32', 1), offset=yes)
    fb.label(sk)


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
