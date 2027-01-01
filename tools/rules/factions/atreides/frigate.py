"""Atreides A_Frigate (Kraken): medevac pickup of critical allies + smart Disembark."""
from rules.common import FB, B, _army_loop, _log_ev, _my_armies, _ratio
from rules.shipbrain import _cached_fn, _ship_use_ability

AFRIG_PICK_R = 45.0
AFRIG_PICK_HP = 0.35
AFRIG_EJECT_HP = 0.25
AFRIG_DROP_HP = 0.60
AFRIG_TROOP_HP = 0.70
AFRIG_SAFE_R = 60.0
AFRIG_COMBAT_R = 90.0


def build_atreides_frigate(cx, helpers, new_ids):
    """Atreides A_Frigate (Kraken): medevac pickup of critical allies (<35% HP within 45u) + smart Disembark."""
    def _build():
        fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('logic.faction.AbilityManager')], cx.t('void'))
        b = B(fb)
        void = fb.reg(cx.t('void'))
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        fb.op('JNull', reg=1, offset='end')
        fb.op('JNull', reg=2, offset='end')
        cc = b.field(1, 'carrierComp')
        fb.op('JNull', reg=cc, offset='end')
        ae = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ae, src=1)
        carr = b.cast(fb.get(cc, 'carried', 'array'), 'hl.types.ArrayObj')
        fb.op('JNull', reg=carr, offset='end')
        zero = b.const('i32', 0)
        khp = b.call('ent.Entity.get_lifeRatio', ae)
        # Check unconditional unloading first. Otherwise a ship at home or about
        # to die can repeatedly pick up and immediately eject the same wounded.
        fb.op('JSLt', a=khp, b=_ratio(fb, b, AFRIG_EJECT_HP), offset='do_dis')
        fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='pickup')
        z = b.call('ent.Entity.get_zone', ae)
        fb.op('JNull', reg=z, offset='pickup')
        fb.op('JNotEq', a=b.field(z, 'owner'), b=0, offset='pickup')
        th = fb.reg(cx.t('f64'))
        fb.op('Call3', dst=th, fun=helpers['threat'], arg0=0, arg1=ae, arg2=b.const('f64', AFRIG_SAFE_R))
        fb.op('JSLte', a=th, b=b.const('f64', 0), offset='do_dis')

        fb.label('pickup')
        picked = b.var_i32()
        fb.op('JSLte', a=b.call('ent.comp.CarrierComponent.getCapacityLeft', cc), b=zero, offset='chk_dis')
        arr, alen = _my_armies(fb, b, 0, 'chk_dis')
        i = fb.reg(cx.t('i32'))
        r_pk, hp_pk = b.const('f64', AFRIG_PICK_R), _ratio(fb, b, AFRIG_PICK_HP)
        ally_e = fb.reg(cx.t('ent.Entity'))
        ally = _army_loop(fb, b, arr, alen, i, 'mlp', 'chk_dis')
        fb.op('JEq', a=ally, b=1, offset='mlp')
        fb.op('JNotNull', reg=b.field(ally, 'harvestComponent'), offset='mlp')
        fb.op('JNotNull', reg=b.field(ally, 'occupiedStructure'), offset='mlp')
        fb.op('JTrue', cond=b.call('ent.Unit.isFlying', ally), offset='mlp')
        fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', ally), offset='mlp')
        fb.op('Mov', dst=ally_e, src=ally)
        fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', ally_e), b=hp_pk, offset='mlp')
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ae, ally_e), b=r_pk, offset='mlp')
        fb.op('JFalse', cond=b.call('ent.Entity.canCarryEntity', ae, ally_e), offset='mlp')
        result = b.call('ent.Entity.carryEntity', ae, ally_e)
        fb.op('JNull', reg=result, offset='mlp')
        reasons = cx.code.types[fb.regs[result]].definition.constructs
        success = [r.name.resolve(cx.code) for r in reasons].index('Success')
        ix = fb.reg(cx.t('i32'))
        fb.op('EnumIndex', dst=ix, value=result)
        fb.op('JNotEq', a=ix, b=b.const('i32', success), offset='mlp')
        fb.op('Incr', dst=picked)
        left = b.call('ent.comp.CarrierComponent.getCapacityLeft', cc)
        _log_ev(fb, b, cx, helpers, 'shipab', [('f', fb.get(0, 'kind')), ('u', ae), ('ab', 'Medevac'),
                                              ('act', 'medevac'), ('passenger', ally_e), ('left', left)])
        fb.op('JSGt', a=left, b=zero, offset='mlp')

        # Disembark releases everyone. A single recovered soldier cannot make
        # a mixed group ready for a combat drop.
        fb.label('chk_dis')
        fb.op('JSGt', a=picked, b=zero, offset='end')
        fb.op('JSLte', a=b.field(carr, 'length'), b=zero, offset='end')
        fb.op('JSLt', a=khp, b=_ratio(fb, b, AFRIG_DROP_HP), offset='end')
        th2 = fb.reg(cx.t('f64'))
        fb.op('Call3', dst=th2, fun=helpers['threat'], arg0=0, arg1=ae, arg2=b.const('f64', AFRIG_COMBAT_R))
        fb.op('JSLte', a=th2, b=b.const('f64', 0), offset='end')
        k = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=k, src=b.const('i32', 0))
        hp_tr = _ratio(fb, b, AFRIG_TROOP_HP)
        b.loop_head('clp')
        fb.op('JSGte', a=k, b=b.field(carr, 'length'), offset='do_dis')
        ce = b.as_a(b.call('hl.types.ArrayObj.getDyn', carr, k), 'ent.Entity', 'end')
        fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ce), b=hp_tr, offset='end')
        fb.op('Incr', dst=k)
        fb.op('JAlways', offset='clp')
        fb.label('do_dis')
        fb.op('JSLte', a=b.field(carr, 'length'), b=zero, offset='end')
        ok = _ship_use_ability(fb, b, cx, 2, 1, 'Disembark', new_ids=new_ids)
        fb.op('JFalse', cond=ok, offset='end')
        _log_ev(fb, b, cx, helpers, 'shipab', [('f', fb.get(0, 'kind')), ('u', ae), ('ab', 'Disembark'), ('act', 'disembark')])
        fb.label('end')
        fb.end_try(guard)
        fb.op('Ret', ret=void)
        return fb.build()

    return _cached_fn(cx, '_ship_atreides_frig', new_ids, _build)
