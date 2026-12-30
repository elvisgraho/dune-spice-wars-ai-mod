"""Smugglers S_Frigate (Wraith): ToxicPurge gating against ground / high-value clusters."""
from rules.common import FB, B, _log_ev, _ratio, _state
from rules.shipbrain import _cached_fn, _hostile_army_loop, _ship_use_ability

SFRIG_MIN_HP = 0.55
SFRIG_PURGE_R = 35.0


def build_smugglers_frigate(cx, helpers, new_ids):
    """Smugglers S_Frigate (Wraith): ToxicPurge ONLY when hp >= 0.55 and >= 3 ground or >= 2 Heroes/Elites within 35u."""
    def _build():
        fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('logic.faction.AbilityManager')], cx.t('void'))
        b = B(fb)
        void = fb.reg(cx.t('void'))
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        fb.op('JNull', reg=1, offset='end')
        fb.op('JNull', reg=2, offset='end')
        ae = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ae, src=1)
        fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ae), b=_ratio(fb, b, SFRIG_MIN_HP), offset='end')
        st = _state(fb, b, cx)
        armies = b.field(st, 'armies')
        fb.op('JNull', reg=armies, offset='end')
        i, ng, nhv = (fb.reg(cx.t('i32')) for _ in range(3))
        fb.op('Mov', dst=ng, src=b.const('i32', 0))
        fb.op('Mov', dst=nhv, src=b.const('i32', 0))
        r35 = b.const('f64', SFRIG_PURGE_R)
        xe = fb.reg(cx.t('ent.Entity'))
        x = _hostile_army_loop(fb, b, st, 0, armies, b.field(armies, 'length'), i, 'loop', 'done_cnt', xe)
        fb.op('JTrue', cond=b.call('ent.Unit.isFlying', x), offset='loop')
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', xe, ae), b=r35, offset='loop')
        fb.op('Incr', dst=ng)
        fb.op('JTrue', cond=b.call('ent.Unit.isHero', x), offset='is_hv')
        fb.op('JFalse', cond=b.call('ent.Unit.isElite', x), offset='loop')
        fb.label('is_hv')
        fb.op('Incr', dst=nhv)
        fb.op('JAlways', offset='loop')
        fb.label('done_cnt')
        fb.op('JSGte', a=ng, b=b.const('i32', 3), offset='fire')
        fb.op('JSLt', a=nhv, b=b.const('i32', 2), offset='end')
        fb.label('fire')
        ok = _ship_use_ability(fb, b, cx, 2, 1, 'ToxicPurge', new_ids=new_ids)
        fb.op('JFalse', cond=ok, offset='end')
        _log_ev(fb, b, cx, helpers, 'shipab', [('f', fb.get(0, 'kind')), ('u', ae), ('ab', 'ToxicPurge'), ('act', 'cast')])
        fb.label('end')
        fb.end_try(guard)
        fb.op('Ret', ret=void)
        return fb.build()

    return _cached_fn(cx, '_ship_smugglers_frig', new_ids, _build)
