"""Own-base siege detection, damage-rate sampling, and home-defense helpers.

Split from `rules/bkstate.py` by domain (re-exported there for backwards compatibility).
Preserves `RULE_LOG_GROUP = 'bkstate'` so emitted HL functions (`build_hl_own_base_siege`,
`build_home_defending`) keep identical trap/log identities."""
from rules.common import B, FB, _age, _global_map, _log_ev, _map_val, _ratio, _state, _throttle, _uid
from rules.thresholds import CLAIM_TTL, DEF_FC_T, DEF_GATE, DEFENSE, LOCAL
from rules.camp_state import OWN_HP0, OWN_HPL, OWN_HPT, OWN_RATE, OWN_T0, tgt_kind

RULE_LOG_GROUP = 'bkstate'

# ---- own base under real or imminent attack (own_base_siege)
SIEGE_NEAR_R = LOCAL      # units: the threat radius around a target; at-war armies seen within it of the base
SIEGE_READ_T = 5          # s: the threat reading's age (a loop over every army; the predicate runs per building pair)
OUTER_SIEGE_R = 320.0     # units: outer early-warning ring around our Main Base for approaching hostile stacks
OUTER_SIEGE_RATIO = 0.8   # trigger early recall when outer-ring hostile faction power > 0.8 * local defenders
OUTER_SIEGE_MIN_H = 150000.0  # minimum outer-ring hostile faction power (never false-alarm on 1-2 scouts)


def own_base_sample(fb, b, cx, fac, t):
    """Sample every active main base of faction `fac` once per member pass (`fac.mainBases`, including Corrino's 2nd/3rd
    deployed `ImpBase`s, with `get_mainBase` fallback when absent/empty; no regen counts while shot: REVERSING "Base
    regen window"). While a base's life ratio drops, its rate is the loss since the drop began over the time since
    (maps OWN_* keyed per base); a sample that does not drop ends the loss and clears the rate."""
    u = _uid('obs')
    hpl, hpt, hp0, t0, rate = (_global_map(fb, b, cx, n) for n in (OWN_HPL, OWN_HPT, OWN_HP0, OWN_T0, OWN_RATE))
    me = fb.reg(cx.t('ent.Entity'))
    lq, tq, dq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    mbs = b.field(fac, 'mainBases')
    k, seen = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=seen, src=b.const('i32', 0))
    fb.op('JNull', reg=mbs, offset=u + 'fb')
    b.loop_head(u + 'lp')
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=u + 'fb')
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ms, offset=u + 'lp')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms), offset=u + 'lp')
    fb.op('Mov', dst=me, src=ms)
    fb.op('Incr', dst=seen)
    fb.op('JAlways', offset=u + 'do')
    fb.label(u + 'fb')
    fb.op('JSGt', a=seen, b=b.const('i32', 0), offset=u + 'd')
    mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb, offset=u + 'd')
    fb.op('Mov', dst=me, src=mb)
    fb.op('Mov', dst=seen, src=b.const('i32', -1))
    fb.label(u + 'do')
    hp = b.call('ent.Entity.get_lifeRatio', me)
    lv = b.call('haxe.ds.ObjectMap.get', hpl, fb.dyn(me))
    fb.op('JNull', reg=lv, offset=u + 'set')
    fb.op('SafeCast', dst=lq, src=lv)
    fb.op('JSLt', a=hp, b=lq, offset=u + 'drop')
    for m in (hp0, t0, rate):  # not dropping: the loss ended
        b.call('haxe.ds.ObjectMap.remove', m, fb.dyn(me))
    fb.op('JAlways', offset=u + 'set')
    fb.label(u + 'drop')
    tv = b.call('haxe.ds.ObjectMap.get', t0, fb.dyn(me))
    fb.op('JNotNull', reg=tv, offset=u + 'has')
    b.call('haxe.ds.ObjectMap.set', hp0, fb.dyn(me), fb.dyn(lq))  # it began at the previous sample
    b.call('haxe.ds.ObjectMap.set', t0, fb.dyn(me), b.call('haxe.ds.ObjectMap.get', hpt, fb.dyn(me)))
    fb.label(u + 'has')
    _age(fb, b, cx, t0, me, t, u + 'set', dst=tq)  # time since the loss began
    fb.op('JSLte', a=tq, b=b.const('f64', 0), offset=u + 'set')
    fb.op('Mov', dst=dq, src=_map_val(fb, b, cx, hp0, me, u + 'set'))
    fb.op('Sub', dst=dq, a=dq, b=hp)
    fb.op('SDiv', dst=dq, a=dq, b=tq)
    b.call('haxe.ds.ObjectMap.set', rate, fb.dyn(me), fb.dyn(dq))
    fb.label(u + 'set')
    b.call('haxe.ds.ObjectMap.set', hpl, fb.dyn(me), fb.dyn(hp))
    b.call('haxe.ds.ObjectMap.set', hpt, fb.dyn(me), fb.dyn(t))
    fb.op('JSLt', a=seen, b=b.const('i32', 0), offset=u + 'd')
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'd')


def home_deadline(fb, b, cx, me, t, unknown):
    """Seconds until this base falls at its recent damage rate. Use the life left at decision time."""
    rate, fall, age = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', me), offset=unknown)
    fb.op('JSLte', a=b.field(me, 'lifeLostInCombat'), b=b.const('f64', 0), offset=unknown)
    _map_val(fb, b, cx, _global_map(fb, b, cx, OWN_RATE), me, unknown, dst=rate)
    fb.op('JSLte', a=rate, b=b.const('f64', 0), offset=unknown)
    _age(fb, b, cx, _global_map(fb, b, cx, OWN_HPT), me, t, unknown, dst=age)
    fb.op('JSGt', a=age, b=b.const('f64', CLAIM_TTL), offset=unknown)
    fb.op('SDiv', dst=fall, a=b.call('ent.Entity.get_lifeRatio', me), b=rate)
    return fall


def home_late(fb, b, cx, helpers, army, fac, mb, t, late):
    """Keep the marcher on attack if even the Defense order's walk or shuttle arrives too late."""
    u = _uid('hlt')
    me = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=me, src=mb)
    fall = home_deadline(fb, b, cx, me, t, u + 'ok')
    home = fb.reg(cx.t('f64'))
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=army)
    fb.op('Call3', dst=home, fun=helpers['eta'], arg0=fac, arg1=ae, arg2=me)
    fb.op('JSLte', a=home, b=fall, offset=u + 'ok')
    _throttle(fb, b, cx, 'bcmhl', army, 10, late)
    _log_ev(fb, b, cx, helpers, 'bcmem', [('f', fb.get(fac, 'kind')), ('a', army), ('tf', tgt_kind(fb, b, cx, me)), ('tgt', me),
                                          ('act', 'keep'), ('why', 'late'), ('home', home), ('fall', fall)])
    fb.op('JAlways', offset=late)
    fb.label(u + 'ok')


def base_raiders_only(fb, b, cx, helpers, fac, mb, local_only, done):
    """Classify one alarm per pick. Faction assaults, takeovers and active damage can recall the field army."""
    u = _uid('brd')
    fb.op('JNull', reg=fac, offset=done)
    fb.op('JNull', reg=mb, offset=done)
    sg = b.field(mb, 'siege')
    fb.op('JNull', reg=sg, offset=u + 't')
    fb.op('JNotNull', reg=b.field(sg, 'besiegingFaction'), offset=done)
    fb.op('JNotNull', reg=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), offset=done)
    fb.label(u + 't')
    me = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=me, src=mb)
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', me), offset=u + 'scan')
    fb.op('JSGt', a=b.field(me, 'lifeLostInCombat'), b=b.const('f64', 0), offset=done)
    fb.label(u + 'scan')
    from rules.defend import _renegades_at
    _renegades_at(fb, b, cx, me, done)
    th = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=th, fun=helpers['faction_threat'], arg0=fac, arg1=me, arg2=b.const('f64', LOCAL))
    fb.op('JSGt', a=th, b=b.const('f64', 0), offset=done)
    fb.op('Bool', dst=local_only, value=True)


def base_under_pressure(fb, b, cx, helpers, fac, me, yes, no):
    """The two own_base_siege tests scoped to the structure receiving this order."""
    zero, door = b.const('f64', 0), _uid('mbdoor')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', me), offset=door)
    fb.op('JSGt', a=b.field(me, 'lifeLostInCombat'), b=zero, offset=yes)
    fb.label(door)
    threat, ratio = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Call3', dst=threat, fun=helpers['threat'], arg0=fac, arg1=me, arg2=b.const('f64', SIEGE_NEAR_R))
    fb.op('JSLte', a=threat, b=zero, offset=no)
    units, attack = fb.reg(cx.t('hl.types.ArrayObj')), fb.reg(cx.t('bool'))
    fb.op('Null', dst=units)
    fb.op('Bool', dst=attack, value=False)
    fb.op('CallN', dst=ratio, fun=helpers['forecast'], args=[fac, me, b.const('f64', DEF_FC_T), attack, units])
    fb.op('JSLt', a=ratio, b=_ratio(fb, b, DEF_GATE), offset=yes)
    fb.op('JAlways', offset=no)


def build_hl_own_base_siege(cx):
    """aimod_own_base_siege(fac: ent.Faction) -> bool: True when fac's own main base is under real or imminent attack."""
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = b.var_bool(False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='n')
    helpers = cx.helpers
    me = fb.reg(cx.t('ent.Entity'))
    mbs = b.field(0, 'mainBases')
    k, seen = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=seen, src=b.const('i32', 0))
    fb.op('JNull', reg=mbs, offset='f1')
    b.loop_head('l1')
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset='f1')
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ms, offset='l1')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms), offset='l1')
    fb.op('Mov', dst=me, src=ms)
    fb.op('Incr', dst=seen)
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', me), offset='l1')
    fb.op('JSGt', a=b.field(me, 'lifeLostInCombat'), b=b.const('f64', 0), offset='yes')
    fb.op('JAlways', offset='l1')
    fb.label('f1')
    fb.op('JSGt', a=seen, b=b.const('i32', 0), offset='c')
    mb = b.call('ent.Faction.get_mainBase', 0)
    fb.op('JNull', reg=mb, offset='n')
    fb.op('Mov', dst=me, src=mb)
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', me), offset='c')
    fb.op('JSGt', a=b.field(me, 'lifeLostInCombat'), b=b.const('f64', 0), offset='yes')
    fb.label('c')
    t = b.field(_state(fb, b, cx), 'time')
    tm, vm = _global_map(fb, b, cx, 'sgnt'), _global_map(fb, b, cx, 'sgnv')
    th, mth, age = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _age(fb, b, cx, tm, 0, t, 'rd', dst=age)
    fb.op('JSGte', a=age, b=b.const('f64', SIEGE_READ_T), offset='rd')
    _map_val(fb, b, cx, vm, 0, 'rd', dst=mth)
    fb.op('JAlways', offset='t')
    fb.label('rd')
    fb.op('Mov', dst=mth, src=b.const('f64', 0))
    fc, thr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    oth, odef, need = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    nul, atk = fb.reg(cx.t('hl.types.ArrayObj')), fb.reg(cx.t('bool'))
    nul_a = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=nul)
    fb.op('Null', dst=nul_a)
    fb.op('Bool', dst=atk, value=False)
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=seen, src=b.const('i32', 0))
    fb.op('JNull', reg=mbs, offset='f2')
    b.loop_head('l2')
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset='f2')
    ms2 = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ms2, offset='l2')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms2), offset='l2')
    fb.op('Mov', dst=me, src=ms2)
    fb.op('Incr', dst=seen)
    fb.op('JAlways', offset='ck')
    fb.label('f2')
    fb.op('JSGt', a=seen, b=b.const('i32', 0), offset='sv')
    mb2 = b.call('ent.Faction.get_mainBase', 0)
    fb.op('JNull', reg=mb2, offset='sv')
    fb.op('Mov', dst=me, src=mb2)
    fb.op('Mov', dst=seen, src=b.const('i32', -1))
    fb.label('ck')
    fb.op('Call3', dst=th, fun=helpers['threat'], arg0=0, arg1=me, arg2=b.const('f64', SIEGE_NEAR_R))
    fb.op('JSLte', a=th, b=b.const('f64', 0), offset='ck_out')
    fb.op('Mov', dst=thr, src=th)
    fb.op('CallN', dst=fc, fun=helpers['forecast'], args=[0, me, b.const('f64', DEF_FC_T), atk, nul])
    _throttle(fb, b, cx, 'sgfr', me, 30, 'fy')
    _log_ev(fb, b, cx, helpers, 'sgfc', [('f', fb.get(0, 'kind')), ('th', thr), ('fc', fc)])
    fb.label('fy')
    fb.op('JSGte', a=fc, b=_ratio(fb, b, DEF_GATE), offset='ck_out')
    fb.op('JSLte', a=th, b=mth, offset='sg')
    fb.op('Mov', dst=mth, src=th)
    fb.label('sg')
    _throttle(fb, b, cx, 'sgnr', me, 30, 'nx')
    _log_ev(fb, b, cx, helpers, 'sgnear', [('f', fb.get(0, 'kind')), ('th', th)])
    fb.op('JAlways', offset='nx')
    # Outer-ring early warning: visible at-war faction power (excludes neutral raiders) inside OUTER_SIEGE_R
    # exceeding both OUTER_SIEGE_MIN_H (ignores 1-2 scouts) and OUTER_SIEGE_RATIO * local defenders recalls early.
    fb.label('ck_out')
    fb.op('Call3', dst=oth, fun=helpers['faction_threat'], arg0=0, arg1=me, arg2=b.const('f64', OUTER_SIEGE_R))
    fb.op('JSLt', a=oth, b=b.const('f64', OUTER_SIEGE_MIN_H), offset='nx')
    fb.op('Call4', dst=odef, fun=helpers['own'], arg0=0, arg1=me, arg2=b.const('f64', OUTER_SIEGE_R), arg3=nul_a)
    fb.op('Mul', dst=need, a=odef, b=_ratio(fb, b, OUTER_SIEGE_RATIO))
    fb.op('JSLte', a=oth, b=need, offset='nx')
    fb.op('JSLte', a=oth, b=mth, offset='sgo')
    fb.op('Mov', dst=mth, src=oth)
    fb.label('sgo')
    _throttle(fb, b, cx, 'sgnro', me, 30, 'nx')
    _log_ev(fb, b, cx, helpers, 'sgnear', [('f', fb.get(0, 'kind')), ('th', oth)])
    fb.label('nx')
    fb.op('JSLt', a=seen, b=b.const('i32', 0), offset='sv')
    fb.op('JAlways', offset='l2')
    fb.label('sv')
    b.call('haxe.ds.ObjectMap.set', tm, fb.dyn(0), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', vm, fb.dyn(0), fb.dyn(mth))
    fb.label('t')
    fb.op('JSLte', a=mth, b=b.const('f64', 0), offset='n')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('n')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    return fb.build()


def own_base_siege(fb, b, cx, fac, yes):
    """Jump to `yes` when faction `fac`'s own main base is under real or imminent attack, else fall through (the one
    predicate of "the base needs its fighting power first"; AI-POLICY "Base siege spending")."""
    ok = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=ok, fun=cx.emit_once('hl_own_base_siege', build_hl_own_base_siege), arg0=fac)
    fb.op('JTrue', cond=ok, offset=yes)


def build_home_defending(cx):
    """aimod_home_defending(fac: ent.Faction) -> bool: True when `fac` has an active home-defense rally (`rly[fac]`)
    or any live `Defense` AIOrder holding >= 1 unit (covers `FLUX_BDEF` home-defense dips). Cached per image."""
    fid = cx.__dict__.get('_bks_hdef_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(0)), offset='yes')
    ctl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctl, offset='end')
    aio = b.field(ctl, 'aiOrders')
    fb.op('JNull', reg=aio, offset='end')
    ords = b.field(aio, 'orders')
    fb.op('JNull', reg=ords, offset='end')
    k, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head('lp')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='end')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', 'lp')
    ot = b.field(o, 'type')
    fb.op('JNull', reg=ot, offset='lp')
    fb.op('EnumIndex', dst=ix, value=ot)
    fb.op('JNotEq', a=ix, b=b.const('i32', DEFENSE), offset='lp')
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset='lp')
    fb.op('JSLte', a=b.field(ou, 'length'), b=b.const('i32', 0), offset='lp')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_bks_hdef_fid'] = fid
    return fid
