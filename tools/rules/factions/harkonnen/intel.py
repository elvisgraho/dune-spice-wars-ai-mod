"""Piter's permanent discount is earned separately for each mission."""
from rules.common import _uid, game_rows
from rules.factions.common import jump_unless_councillor

PITER_RATIO = next(a['val'] for t in game_rows('trait') if t['id'] == 'PiterPassive'
                   for a in t['attributes'] if a['ref'] == 'Agt_SacrificeUsed_DecreaseOperationCost_MRatio')
MIN_FLOOR_RATIO = 0.80  # keep the existing reserve cushion even after repeated sacrifices


def sacrifice_counts(fb, b, cx, fac):
    """Borrow the same mission-id map as MissionManager.getMissionRawCost for this pass."""
    counts = fb.reg(cx.t('haxe.ds.StringMap'))
    fb.op('Null', dst=counts)
    done = _uid('pit')
    jump_unless_councillor(fb, b, cx, fac, 'piter', done)
    spm = b.call('ent.Faction.get_spyManager', fac)
    raw = fb.get(spm, 'sacrificedAgentsOnMission', 'map')
    fb.op('Mov', dst=counts, src=b.as_a(raw, 'haxe.ds.StringMap', done))
    fb.label(done)
    return counts


def intel_floor(fb, b, cx, counts, mid, base):
    """Return a spending threshold, never a substitute for the engine's actual quote."""
    floor = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=floor, src=b.const('f64', base))
    done = _uid('pif')
    fb.op('JNull', reg=counts, offset=done)
    raw = b.call('haxe.ds.StringMap.get', counts, mid)
    fb.op('JNull', reg=raw, offset=done)
    n = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=n, src=raw)
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset=done)
    fb.op('Mov', dst=floor, src=b.const('f64', base * PITER_RATIO))
    fb.op('JEq', a=n, b=b.const('i32', 1), offset=done)
    fb.op('Mov', dst=floor, src=b.const('f64', base * MIN_FLOOR_RATIO))
    fb.label(done)
    return floor
