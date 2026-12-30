"""Shared faction checks. Councilor identity comes from the permanent passive applied by assignCouncilor."""
from rules.common import _has_trait, _uid, game_rows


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
