"""Queries for detected assassinations and operations in preparation or ready to use."""
from rules.common import _uid


def _assassination(fb, b, fac, none):
    """Jump to `none` unless an assassination against fac is detected (stateData.assassinationDetected non-empty)."""
    det = b.cast(fb.get(fac, 'stateData', 'assassinationDetected', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=det, offset=none)
    fb.op('JSLte', a=b.field(det, 'length'), b=b.const('i32', 0), offset=none)


def jump_if_paid(fb, b, mm, target, mid, yes):
    """Credit only this rival's started or completed and unused operation."""
    done = _uid('apd')
    fb.op('JNull', reg=mm, offset=done)
    name = fb.string(mid)
    fb.op('JTrue', cond=b.call('logic.faction.MissionManager.isMissionStarted', mm, name, target), offset=yes)
    held = b.call('logic.faction.MissionManager.getCompleteMission', mm, name, target)
    fb.op('JNull', reg=held, offset=done)
    fb.op('JFalse', cond=b.field(held, 'hasBeenUsed'), offset=yes)
    fb.label(done)


def mission_present(fb, b, cx, mm, mid, yes):
    """Jump to `yes` when mission `mid` is started or held (complete, unused) in mission manager `mm`; else fall through."""
    u = _uid('msp')
    # Both queries return MissionManager.missionsTmp. Emit the full scan
    # before the next query overwrites it, including on an empty second list.
    for k_, method in enumerate(('getStartedMissions', 'getCompleteMissions')):
        fn = cx.fn('logic.faction.MissionManager.' + method)
        opt = fb.reg(cx.code.types[fn.type.value].definition.args[1].value)
        fb.op('Null', dst=opt)
        raw = b.call('logic.faction.MissionManager.' + method, mm, opt)
        w = f'{u}{k_}'
        fb.op('JNull', reg=raw, offset=w + 'd')
        i = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=i, src=b.const('i32', 0))
        b.loop_head(w)
        fb.op('JSGte', a=i, b=b.field(raw, 'length'), offset=w + 'd')
        m = b.cast(b.call('hl.types.ArrayObj.getDyn', raw, i), 'logic.faction.Mission')
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=m, offset=w)
        if k_:
            fb.op('JTrue', cond=b.field(m, 'hasBeenUsed'), offset=w)
        mi = b.field(m, 'id')
        fb.op('JNull', reg=mi, offset=w)
        fb.op('JEq', a=b.call('String.__compare', mi, fb.dyn(fb.string(mid))), b=b.const('i32', 0), offset=yes)
        fb.op('JAlways', offset=w)
        fb.label(w + 'd')
