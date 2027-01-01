"""Shared faction checks. Councilor identity comes from the permanent passive applied by assignCouncilor."""
from rules.common import RES_AUTHORITY, _has_trait, _ratio, _uid, game_rows

GEO_TRAITS = ('GeothermalEnergy', 'R_Volcano')


# Rule keys -> character ids. Keep each house together and let CastleDB resolve passive names.
COUNCILLORS = {
    'Harkonnen': {'cron': 'Slavemaster', 'kudu': 'Umman', 'feyd': 'Feyd', 'piter': 'Piter'},
    'Corrino': {'irulan': 'Irulan', 'mohiam': 'Mohiam', 'garon': 'Zum', 'fenring': 'Fenring'},
    'Atreides': {'jessica': 'Jessica', 'paul': 'Paul', 'thufir': 'Thufir', 'yueh': 'Yueh'},
    'Fremen': {'jamis': 'Jamis', 'stilgar': 'Stilgar', 'shimoom': 'Shimoom', 'ramallo': 'Ramallo'},
    'Smugglers': {'stakkanov': 'Operative', 'staban': 'Staban', 'lingar': 'Lingar', 'intelbroker': 'Intelbroker'},
    'Ecaz': {'mesa': 'Mesa', 'sanya': 'Sanya', 'rivvy': 'Rivvy', 'ibbo': 'Ibbo'},
    'Vernius': {'bronso': 'Bronso', 'bolig': 'Bolig', 'cammar': 'Cammar', 'tessia': 'Tessia'},
}


def _passives():
    """Validate all playable rosters, including councilors with no special rule yet."""
    houses = {r['id']: r for r in game_rows('faction')}
    characters = {r['id']: r for r in game_rows('character')}
    traits = {r['id'] for r in game_rows('trait')}
    result = {}
    for house, roster in COUNCILLORS.items():
        playable = {r['id'] for r in houses[house]['characters']['councilors']}
        if set(roster.values()) != playable:
            raise ValueError(f'{house} councilor roster differs from CastleDB: {playable ^ set(roster.values())}')
        for key, character in roster.items():
            trait = characters[character].get('passiveTrait')
            if key in result or trait not in traits or trait in result.values():
                raise ValueError(f'Invalid or ambiguous councilor {house}/{key}: {trait!r}')
            result[key] = trait
    return result


PASSIVES = _passives()


def is_faction(fb, b, cx, fac, name, no_lbl):
    """Jump to `no_lbl` unless faction `fac`'s `kind` equals `name`."""
    k = b.cast(fb.get(fac, 'kind'), 'String')
    fb.op('JNull', reg=k, offset=no_lbl)
    fb.op('JNotEq', a=b.call('String.__compare', k, fb.dyn(fb.string(name))), b=b.const('i32', 0), offset=no_lbl)


def has_attr(fb, b, cx, obj, attr_idx, dst):
    """dst (bool register) = `ent.Object.hasAttribute(obj, attr_idx, null, null)`."""
    ha = cx.fn('ent.Object.hasAttribute')
    hat = [a.value for a in cx.code.types[ha.type.value].definition.args]
    ho, hr, hf = fb.reg(hat[0]), fb.reg(hat[2]), fb.reg(hat[3])
    fb.op('Mov', dst=ho, src=obj)
    fb.op('Null', dst=hr)
    fb.op('Null', dst=hf)
    fb.op('Call4', dst=dst, fun=ha.findex.value, arg0=ho, arg1=b.const('i32', attr_idx), arg2=hr, arg3=hf)


def jump_if_attr(fb, b, cx, obj, attr_idx, yes):
    """Jump to `yes` when `obj` carries attribute index `attr_idx`."""
    flag = fb.reg(cx.t('bool'))
    has_attr(fb, b, cx, obj, attr_idx, flag)
    fb.op('JTrue', cond=flag, offset=yes)


def jump_if_councillor(fb, b, cx, fac, key, yes):
    """Check this faction's active passive, independent of slot order and other bonuses."""
    obj = fb.reg(cx.t('ent.Object'))
    fb.op('Mov', dst=obj, src=fac)
    _has_trait(fb, b, cx, obj, PASSIVES[key], yes)


def jump_unless_councillor(fb, b, cx, fac, key, no):
    yes = _uid('hcu')
    jump_if_councillor(fb, b, cx, fac, key, yes)
    fb.op('JAlways', offset=no)
    fb.label(yes)


def has_councillor(fb, b, cx, fac, key, dst):
    fb.op('Bool', dst=dst, value=False)
    yes, done = _uid('hcy'), _uid('hcd')
    jump_if_councillor(fb, b, cx, fac, key, yes)
    fb.op('JAlways', offset=done)
    fb.label(yes)
    fb.op('Bool', dst=dst, value=True)
    fb.label(done)


def has_fac_trait(fb, b, cx, obj, fac, tid, yes):
    """Jump to `yes` when `obj` has trait `tid` for `fac` (TraitsManager.has arg4=forFaction, FoW-safe)."""
    tm = b.call('ent.Object.get_traits', obj)
    no = _uid('hfn')
    fb.op('JNull', reg=tm, offset=no)
    hf = cx.fn('logic.TraitsManager.has')
    ha = [a.value for a in cx.code.types[hf.type.value].definition.args]
    assert ha[4] == cx.t('ent.Faction'), f'TraitsManager.has arg4 mismatch: {ha[4]}'
    regs = [tm, fb.string(tid)] + [fac if k == 4 else fb.reg(ha[k]) for k in range(2, len(ha))]
    for k in range(2, len(ha)):
        if k != 4:
            fb.op('Null', dst=regs[k])
    hr = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=hr, fun=hf.findex.value, args=regs)
    fb.op('JTrue', cond=hr, offset=yes)
    fb.label(no)


def has_geo_trait(fb, b, cx, obj, fac, yes):
    """Jump to `yes` when `obj` has `GeothermalEnergy` or `R_Volcano` for `fac` (FoW-safe)."""
    for tid in GEO_TRAITS:
        has_fac_trait(fb, b, cx, obj, fac, tid, yes)


def emit_geo_priority_hold(fb, b, cx, fac, exempt, nsp, need_geo, t1, pick, cost_of, zero, c2, stand, wait_k):
    """Hold a needed 1st GeothermalEnergy / R_Volcano `t1` over a non-Geothermal `pick` while earning Authority
    and `c(t1) <= wait_k * c(pick)`. Never blocks an affordable Spice #1/#2 `pick` for non-SPICE_ANY factions."""
    sk, p_ok, t1_geo = _uid('gph'), _uid('gpp'), _uid('gpy')
    fb.op('JFalse', cond=need_geo, offset=sk)
    fb.op('JSLte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)), b=zero, offset=sk)
    zt1 = b.call('ent.Entity.get_zone', t1)
    fb.op('JNull', reg=zt1, offset=sk)
    zpk = b.call('ent.Entity.get_zone', pick)
    fb.op('JNull', reg=zpk, offset=sk)
    fb.op('JTrue', cond=exempt, offset=p_ok)
    fb.op('JSGte', a=nsp, b=b.const('i32', 2), offset=p_ok)
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', zpk), offset=sk)
    fb.label(p_ok)
    has_geo_trait(fb, b, cx, zt1, fac, t1_geo)
    fb.op('JAlways', offset=sk)
    fb.label(t1_geo)
    has_geo_trait(fb, b, cx, zpk, fac, sk)
    c1 = fb.reg(cx.t('f64'))
    cost_of(b.cast(fb.dyn(t1), 'ent.Structure'), c1)
    fb.op('JSLte', a=c1, b=zero, offset=sk)
    cost_of(b.cast(fb.dyn(pick), 'ent.Structure'), c2)
    fb.op('JSLte', a=c2, b=zero, offset=sk)
    fb.op('Mul', dst=c2, a=c2, b=_ratio(fb, b, wait_k))
    fb.op('JSLte', a=c1, b=c2, offset=stand)
    fb.label(sk)
