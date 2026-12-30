"""Typed global/per-faction ObjectMap descriptor (`MapSlot`) for AI rules."""
from rules import common as _common


class MapSlot:
    """Typed descriptor for an added HL ObjectMap (global or per-faction).

    `name`: map key in `GLOBALS` (must not start with `'thr:'`, reserved for throttles).
    `val_type`: HL type name stored in the map (`'f64'`, `'i32'`, `'bool'`, `'String'`, `'ent.Entity'`, `'dyn'`, ...).
    `per_faction`: when True, map is `fac -> inner ObjectMap(key -> val)` and methods require `fac`.
    """

    __slots__ = ('name', 'val_type', 'per_faction')

    def __init__(self, name, val_type='f64', per_faction=False):
        if name.startswith(_common._THR_PREFIX):
            raise ValueError(f'MapSlot {name!r} uses reserved throttle prefix {_common._THR_PREFIX!r}')
        self.name = name
        self.val_type = val_type
        self.per_faction = per_faction

    def map_reg(self, fb, b, cx, fac=None):
        """Return the ObjectMap register for this slot (outer map, or `fac`'s inner map when `per_faction`)."""
        if self.per_faction:
            if fac is None:
                raise ValueError(f'MapSlot {self.name!r} is per_faction and requires fac')
            return _common._fac_map(fb, b, cx, self.name, fac)
        if fac is not None:
            raise ValueError(f'MapSlot {self.name!r} is global and does not take fac')
        return _common._global_map(fb, b, cx, self.name)

    def get_raw(self, fb, b, cx, key, fac=None):
        """Dyn register holding `map[key]` (null if absent)."""
        return b.call('haxe.ds.ObjectMap.get', self.map_reg(fb, b, cx, fac), fb.dyn(key))

    def get(self, fb, b, cx, key, missing, fac=None, dst=None):
        """Read `map[key]` cast to `self.val_type` into a register (or `dst`); jump to `missing` if absent."""
        v = self.get_raw(fb, b, cx, key, fac)
        fb.op('JNull', reg=v, offset=missing)
        if self.val_type == 'dyn':
            if dst is not None:
                fb.op('Mov', dst=dst, src=v)
                return dst
            return v
        q = dst if dst is not None else fb.reg(cx.t(self.val_type))
        fb.op('SafeCast', dst=q, src=v)
        return q

    def get_or(self, fb, b, cx, key, default_reg, fac=None):
        """Read `map[key]` into a fresh register of `self.val_type`, defaulting to `default_reg` when absent."""
        out = fb.reg(cx.t(self.val_type))
        fb.op('Mov', dst=out, src=default_reg)
        miss = _common._uid('msd')
        v = self.get_raw(fb, b, cx, key, fac)
        fb.op('JNull', reg=v, offset=miss)
        if self.val_type == 'dyn':
            fb.op('Mov', dst=out, src=v)
        else:
            fb.op('SafeCast', dst=out, src=v)
        fb.label(miss)
        return out

    def set(self, fb, b, cx, key, val, fac=None):
        """Write `map[key] = val`."""
        b.call('haxe.ds.ObjectMap.set', self.map_reg(fb, b, cx, fac), fb.dyn(key), fb.dyn(val))

    def remove(self, fb, b, cx, key, fac=None):
        """Remove `key` from the map (returns bool register)."""
        return b.call('haxe.ds.ObjectMap.remove', self.map_reg(fb, b, cx, fac), fb.dyn(key))

    def clear(self, fb, b, cx, fac=None):
        """Clear the map (or `fac`'s inner map)."""
        b.call('haxe.ds.ObjectMap.clear', self.map_reg(fb, b, cx, fac))

    def age(self, fb, b, cx, key, missing, fac=None, t=None, dst=None):
        """For f64 timestamp slots: `t - map[key]` in an f64 register; jump to `missing` if absent."""
        if self.val_type != 'f64':
            raise ValueError(f'MapSlot.age requires val_type="f64", got {self.val_type!r}')
        now = t if t is not None else b.field(_common._state(fb, b, cx), 'time')
        q = self.get(fb, b, cx, key, missing, fac=fac, dst=dst)
        fb.op('Sub', dst=q, a=now, b=q)
        return q
