"""Harkonnen H_Frigate (Overlord): drone-stock awareness + smart DecimationProtocols detonation."""
from rules.commands import LEASE_WITHDRAW, _move_to, _moving_to_point, cmd_lease_held
from rules.common import (
    FB,
    ROT_HOME_R,
    B,
    _global_map,
    _log_ev,
    _ratio,
    _state,
    _throttle,
)
from rules.shipbrain import (
    SHIP_RET_LOCK_MAP,
    _cached_fn,
    _hostile_army_loop,
    _ship_use_ability,
)

HFRIG_DECI_R = 25.0
HFRIG_PART_HP = 0.55


def build_harkonnen_frigate(cx, helpers, new_ids):
    """Harkonnen H_Frigate (Overlord): drone-stock awareness + smart DecimationProtocols detonation."""
    def _build():
        fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('logic.faction.AbilityManager')], cx.t('void'))
        b = B(fb)
        void = fb.reg(cx.t('void'))
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        fb.op('JNull', reg=1, offset='end')
        fb.op('JNull', reg=2, offset='end')
        sub = b.field(1, 'subUnitHandler')
        fb.op('JNull', reg=sub, offset='end')
        ae = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ae, src=1)
        stocked = b.field(sub, 'unitStocked')
        dep = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=dep, src=b.const('i32', 0))
        subs = b.cast(fb.get(sub, 'subUnits', 'array'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=subs, offset='sub_ok')
        fb.op('Mov', dst=dep, src=b.field(subs, 'length'))
        fb.label('sub_ok')
        tot = fb.reg(cx.t('i32'))
        fb.op('Add', dst=tot, a=stocked, b=dep)
        fb.op('JSGt', a=tot, b=b.const('i32', 1), offset='chk_deci')
        # Do not replace survival's chosen refuge or base standoff with a drone restock trip.
        retreat = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, SHIP_RET_LOCK_MAP), fb.dyn(1))
        fb.op('JNotNull', reg=retreat, offset='end')
        th, ow = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Call3', dst=th, fun=helpers['threat'], arg0=0, arg1=ae, arg2=b.const('f64', 75.0))
        fb.op('JSLte', a=th, b=b.const('f64', 0), offset='end')
        n_arm = fb.reg(cx.t('ent.Army'))
        fb.op('Null', dst=n_arm)
        fb.op('CallN', dst=ow, fun=helpers['own'], args=[0, ae, b.const('f64', 90.0), n_arm])
        fb.op('Mul', dst=th, a=th, b=_ratio(fb, b, 1.25))
        fb.op('JSGt', a=ow, b=th, offset='end')
        omb = b.call('ent.Faction.get_mainBase', 0)
        fb.op('JNull', reg=omb, offset='end')
        _moving_to_point(fb, b, cx, 1, b.field(omb, 'posx'), b.field(omb, 'posy'), ROT_HOME_R, 'end')
        cmd_lease_held(fb, b, cx, 1, LEASE_WITHDRAW, 'end', new_ids)
        _throttle(fb, b, cx, 'shphbk', 1, 5, 'end')
        _move_to(fb, b, cx, 1, b.field(omb, 'posx'), b.field(omb, 'posy'), 0)
        fb.op('JAlways', offset='end')

        fb.label('chk_deci')
        fb.op('JFalse', cond=b.call('ent.Entity.isFighting', ae), offset='end')
        fb.op('JSLt', a=dep, b=b.const('i32', 3), offset='end')
        fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ae), b=_ratio(fb, b, HFRIG_PART_HP), offset='fire')
        tgt = b.call('ent.Entity.getFightingTarget', ae)
        fb.op('JNull', reg=tgt, offset='end')
        ta = b.as_a(tgt, 'ent.Army', 'cnt_cl')
        fb.op('JSLte', a=b.field(tgt, 'life'), b=b.const('f64', 200.0), offset='cnt_cl')
        for pred in ('ent.Unit.isHero', 'ent.Unit.isFrigate', 'ent.Unit.isElite', 'ent.Unit.isDrone'):
            fb.op('JTrue', cond=b.call(pred, ta), offset='fire')
        fb.label('cnt_cl')
        st = _state(fb, b, cx)
        armies = b.field(st, 'armies')
        fb.op('JNull', reg=armies, offset='end')
        i, cnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
        fb.op('Mov', dst=cnt, src=b.const('i32', 0))
        r25 = b.const('f64', HFRIG_DECI_R)
        xe = fb.reg(cx.t('ent.Entity'))
        _hostile_army_loop(fb, b, st, 0, armies, b.field(armies, 'length'), i, 'clp', 'end', xe)
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', xe, tgt), b=r25, offset='clp')
        fb.op('Incr', dst=cnt)
        fb.op('JSLt', a=cnt, b=b.const('i32', 3), offset='clp')
        fb.label('fire')
        ok = _ship_use_ability(fb, b, cx, 2, 1, 'DecimationProtocols', new_ids=new_ids)
        fb.op('JFalse', cond=ok, offset='end')
        _log_ev(fb, b, cx, helpers, 'shipab', [('f', fb.get(0, 'kind')), ('u', ae), ('ab', 'DecimationProtocols'), ('act', 'cast')])
        fb.label('end')
        fb.end_try(guard)
        fb.op('Ret', ret=void)
        return fb.build()

    return _cached_fn(cx, '_ship_harkonnen_frig', new_ids, _build)
