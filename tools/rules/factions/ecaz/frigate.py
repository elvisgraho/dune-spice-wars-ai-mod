"""Ecaz E_Frigate (Monument): Lullaby / WarAnthem switching by nearby non-mech power."""
from rules.common import FB, B, _age, _army_loop, _global_map, _log_ev, _ratio, _state
from rules.shipbrain import SHIP_SONG_MAP, _cached_fn, _ship_use_ability

EFRIG_SONG_R = 50.0
EFRIG_SONG_CD = 8.0


def build_ecaz_frigate(cx, helpers, new_ids):
    """Ecaz E_Frigate (Monument): 8s hysteresis (`shpsng`) switching between Lullaby & WarAnthem by non-mech power."""
    def _build():
        pw_fn = helpers.get('pw') or cx.__dict__.get('_ship_pw')
        if pw_fn is None:
            from rules.world import build_pw
            pw_fn = build_pw(cx)
            cx.__dict__['_ship_pw'] = pw_fn
        if new_ids is not None:
            new_ids.add(pw_fn)
        fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('logic.faction.AbilityManager'), cx.t('f64')], cx.t('void'))
        b = B(fb)
        void = fb.reg(cx.t('void'))
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        fb.op('JNull', reg=1, offset='end')
        fb.op('JNull', reg=2, offset='end')
        smap = _global_map(fb, b, cx, SHIP_SONG_MAP)
        age = fb.reg(cx.t('f64'))
        _age(fb, b, cx, smap, 1, 3, 'cd_ok', dst=age)
        fb.op('JSLt', a=age, b=b.const('f64', EFRIG_SONG_CD), offset='end')
        fb.label('cd_ok')
        ae = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ae, src=1)
        st = _state(fb, b, cx)
        armies = b.field(st, 'armies')
        fb.op('JNull', reg=armies, offset='end')
        f64 = cx.t('f64')
        ally_h, en_h, pw_v, cmp_v = (fb.reg(f64) for _ in range(4))
        zero = b.const('f64', 0)
        fb.op('Mov', dst=ally_h, src=zero)
        fb.op('Mov', dst=en_h, src=zero)
        r50 = b.const('f64', EFRIG_SONG_R)
        i = fb.reg(cx.t('i32'))
        xe = fb.reg(cx.t('ent.Entity'))
        x = _army_loop(fb, b, armies, b.field(armies, 'length'), i, 'loop', 'decide')
        fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', x), offset='loop')
        fb.op('Mov', dst=xe, src=x)
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', xe, ae), b=r50, offset='loop')
        o = b.call('ent.Entity.get_owner', x)
        fb.op('JNull', reg=o, offset='loop')
        fb.op('JEq', a=o, b=0, offset='add_ally')
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, o), offset='loop')
        fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', xe, 0), offset='loop')
        fb.op('Call1', dst=pw_v, fun=pw_fn, arg0=x)
        fb.op('Add', dst=en_h, a=en_h, b=pw_v)
        fb.op('JAlways', offset='loop')
        fb.label('add_ally')
        fb.op('Call1', dst=pw_v, fun=pw_fn, arg0=x)
        fb.op('Add', dst=ally_h, a=ally_h, b=pw_v)
        fb.op('JAlways', offset='loop')

        fb.label('decide')
        fb.op('JSLte', a=en_h, b=zero, offset='chk_ant')
        fb.op('Mul', dst=cmp_v, a=ally_h, b=_ratio(fb, b, 1.5))
        fb.op('JSLt', a=en_h, b=cmp_v, offset='chk_ant')
        ok1 = _ship_use_ability(fb, b, cx, 2, 1, 'EFrigate_Lullaby', new_ids=new_ids)
        fb.op('JFalse', cond=ok1, offset='end')
        b.call('haxe.ds.ObjectMap.set', smap, fb.dyn(1), fb.dyn(3))
        _log_ev(fb, b, cx, helpers, 'shipab', [('f', fb.get(0, 'kind')), ('u', ae), ('ab', 'EFrigate_Lullaby'), ('act', 'lullaby')])
        fb.op('JAlways', offset='end')
        fb.label('chk_ant')
        fb.op('JSLte', a=ally_h, b=zero, offset='end')
        fb.op('Mul', dst=cmp_v, a=en_h, b=_ratio(fb, b, 0.85))
        fb.op('JSLt', a=ally_h, b=cmp_v, offset='end')
        ok2 = _ship_use_ability(fb, b, cx, 2, 1, 'EFrigate_WarAnthem', new_ids=new_ids)
        fb.op('JFalse', cond=ok2, offset='end')
        b.call('haxe.ds.ObjectMap.set', smap, fb.dyn(1), fb.dyn(3))
        _log_ev(fb, b, cx, helpers, 'shipab', [('f', fb.get(0, 'kind')), ('u', ae), ('ab', 'EFrigate_WarAnthem'), ('act', 'anthem')])
        fb.label('end')
        fb.end_try(guard)
        fb.op('Ret', ret=void)
        return fb.build()

    return _cached_fn(cx, '_ship_ecaz_frig', new_ids, _build)
