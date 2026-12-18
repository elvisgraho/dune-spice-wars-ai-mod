"""Cause of a fight-retreat cancel, for the `stop` row (`rc`).

`AIOrder.stop` called from `unitMicroManagement` is vanilla's fight retreat: our wrapper of `HAI.getWarzonePowerBalance` (heal/retreat.py)
decides the balance it tests, and several of its stages force it to 0 (`sinc`, `disengage`, `trespass`, ...). Killplan 20261218-112940: nine
Fremen Annexes ended `stop src AIUnits.unitMicroManagement why Cancel`, and the row said nothing about which side made the balance read low;
the `sinc` row of the same second was the cause (`sinc` fc 15-70, `apay` why retreat), found by joining rows by time.

A stage that forces the balance writes `rc_note` (map `rcause` faction -> its name, `rcaust` faction -> game time); the `stop` wrapper
(inject.py `_stop_before`) reads `rc_put`: the field `rc` is the name when the note is younger than RETREAT_LATCH_T (the latch the cancel
follows), absent otherwise. Absent = another stage (read the `retreat` rows of that second) or vanilla's own balance. Only stages that
call `rc_note` appear: `sinc`, `disengage`, `trespass`."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers


def rc_note(fb, b, cx, fac, name):
    """Record that a retreat stage forced the balance to 0 for faction `fac` (Faction register); `name` a str or a String register."""
    nm = fb.string(name) if isinstance(name, str) else name
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rcause'), fb.dyn(fac), fb.dyn(nm))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rcaust'), fb.dyn(fac), fb.dyn(b.field(_state(fb, b, cx), 'time')))


def rc_put(fb, b, cx, fac, put_field):
    """Falls through after calling `put_field(String register)` when `fac` has a note younger than RETREAT_LATCH_T; else emits nothing."""
    skip = _uid('rcp')
    fb.op('JNull', reg=fac, offset=skip)
    nv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rcause'), fb.dyn(fac))
    fb.op('JNull', reg=nv, offset=skip)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rcaust'), fb.dyn(fac))
    fb.op('JNull', reg=tv, offset=skip)
    age = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=age, src=tv)
    fb.op('Sub', dst=age, a=b.field(_state(fb, b, cx), 'time'), b=age)
    fb.op('JSGte', a=age, b=b.const('f64', RETREAT_LATCH_T), offset=skip)
    cause = fb.reg(cx.t('String'))
    fb.op('SafeCast', dst=cause, src=nv)
    put_field(cause)
    fb.label(skip)
