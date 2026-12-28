"""Shared leaf bytecode & CDB helpers for building-scoring and economy rules (breaks circular imports)."""
from rules.common import _global_map, _uid, game_rows


def _nan_f(fb, b, cx):
    """f64 register holding NaN (0.0 / 0.0)."""
    r = fb.reg(cx.t('f64'))
    z = b.const('f64', 0)
    fb.op('SDiv', dst=r, a=z, b=z)
    return r


def _sub_map(fb, b, cx, name, key):
    """Per-key `haxe.ds.StringMap` stored inside global `ObjectMap` `name` (created on first access)."""
    gm, sm, u = _global_map(fb, b, cx, name), fb.reg(cx.t('haxe.ds.StringMap')), _uid('sm')
    got = b.call('haxe.ds.ObjectMap.get', gm, fb.dyn(key))
    fb.op('JNull', reg=got, offset=u)
    fb.op('SafeCast', dst=sm, src=got)
    fb.op('JNotNull', reg=sm, offset=u + 'd')
    fb.label(u)
    fb.op('New', dst=sm)
    fb.op('Call1', dst=fb.reg(cx.t('void')), fun=cx.fn('haxe.ds.$StringMap.__constructor__').findex.value, arg0=sm)
    b.call('haxe.ds.ObjectMap.set', gm, fb.dyn(key), fb.dyn(sm))
    fb.label(u + 'd')
    return sm


def _call_nulls(fb, cx, name, args):
    """Call `name(*args, null, ...)` filling remaining trailing optional parameters with typed nulls."""
    fn = cx.fn(name)
    ft = cx.code.types[fn.type.value].definition
    nulls = [fb.reg(a.value) for a in ft.args[len(args):]]
    for r_ in nulls:
        fb.op('Null', dst=r_)
    out = fb.reg(ft.ret.value)
    fb.op('CallN', dst=out, fun=fn.findex.value, args=list(args) + nulls)
    return out


def faction_limits():
    """{building id: int factionLimit} for every building with `props.factionLimit >= 1` in CDB."""
    out = {}
    for r in game_rows('building', False):
        fl = (r.get('props') or {}).get('factionLimit')
        if fl is not None and int(fl) >= 1:
            out[r['id']] = int(fl)
    return out
