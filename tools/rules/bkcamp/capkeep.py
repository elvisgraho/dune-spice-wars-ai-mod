"""Base-kill campaign section: a running capture keeps its armies (`capkeep`).

Why (killplan 20261218-100309, Fremen on Arn-Al'nit, g1840-1858): the pick was `footcap` Arn-Al'nit at g1840 (P 835684 vs the bar 1.5 x H
556473 = 834709), our 14 armies were in the siege fight there (`footsg` `bs` Fremen, `nf` 10), and the fight cost them 3% of their power: at
g1845 P read 811791 < 834709, the power test dropped the pick (`footx` why 5, `pb` 811791 `pn` 834709) and that pass claimed nobody (a pass
with no village sends no one to it and claims no army at it). The member stamps (`bcmc`) then aged past CLAIM_TTL, and the claim loop's fight
gate renews an army in a fight only while its stamp is live ("a fight suspends commands, not ownership; never recruit by proximity alone",
27e6ad0), so no later pass renewed an army that was still `isFighting`: the pick was back at g1850 (the occupation had begun, so the
occupier test held it: `footann`), but the 14 armies' claims were gone for good (`bcgo` age 8 at g1848, `ownrel` why order at g1858), and
vanilla's Resupply walked them off.

Two readings, both the engine's own state:
 - `siege_ours`: the capture's siege is ours when its occupier faction or its `besiegingFaction` is the faction. REVERSING "Besieging
   faction": `updateSiege` keeps `besiegingFaction` while one of its besiegers remains, and whichever faction holds the siege when the life
   reaches 0 conquers. The power test judges a start (free power against the armies near the village); it is not asked again of a siege that
   runs, whose armies' own fight lowers the reading. It ends when the siege is no longer ours (the armies died or left it: the besieging
   faction changes or clears) or the capture is taken.
 - `owned_member`: an army the muster's own capture record (map `bccap`, set at an accepted capture claim, ended by `ownrel` / a refused claim)
   holds for the village is a member whatever its stamp says. The claim itself still decides (`_claim_member`: another owner's higher
   claim refuses it and ends the record). An army never recorded is not taken by proximity."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkcamp.shared import *  # noqa: F401,F403


def siege_ours(fb, b, cx, fac, village, yes):
    """Jump to `yes` when `fac` holds the siege of structure register `village` (it occupies it, or is its besieging faction), else fall
    through. `village` is not null."""
    u = _uid('cks')
    sg = b.field(b.cast(fb.dyn(village), 'ent.Structure'), 'siege')
    fb.op('JNull', reg=sg, offset=u + 'n')
    fb.op('JEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset=yes)
    fb.op('JEq', a=b.field(sg, 'besiegingFaction'), b=fac, offset=yes)
    fb.label(u + 'n')


def owned_member(fb, b, cx, army, village, yes):
    """Jump to `yes` when the capture record (map `bccap`) holds `army` for entity register `village`, else fall through (also when
    `village` is null)."""
    u = _uid('ckm')
    fb.op('JNull', reg=village, offset=u + 'n')
    ow = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAPTURE_TARGET), fb.dyn(army))
    fb.op('JNull', reg=ow, offset=u + 'n')
    oe = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=oe, src=ow)
    fb.op('JEq', a=oe, b=village, offset=yes)
    fb.label(u + 'n')


def pillage_order_on(fb, b, cx, orders, target, yes):
    """Jump to `yes` when `orders` (fac's live AIOrder array, may be null) holds a Military Pillage order targeting structure
    register `target` (`ent.Structure`), else fall through. Prevents `muster.py` from adopting our own Pillage raid as a
    campaign capture (111248 Smugglers `Yein` g6240-6340: 5-army Pillage raid `oid 76764` hijacked all 18 campaign armies)."""
    u = _uid('plo')
    fb.op('JNull', reg=orders, offset=u + 'd')
    i, idx = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.field(orders, 'length'))
    b.loop_head(u + 'l')
    fb.op('JSLte', a=i, b=b.const('i32', 0), offset=u + 'd')
    fb.op('Sub', dst=i, a=i, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder', u + 'l')
    ot = b.field(o, 'type')
    fb.op('JNull', reg=ot, offset=u + 'l')
    fb.op('EnumIndex', dst=idx, value=ot)
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset=u + 'l')
    sa = b.cast(fb.get(o, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset=u + 'l')
    fb.op('JNotEq', a=b.call('String.__compare', sa, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset=u + 'l')
    ts = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', u + 'l')
    fb.op('JEq', a=ts, b=target, offset=yes)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')


def nearest_nodrain_struct(fb, b, cx, fac, target, fallback, dst):
    """`dst` (ent.Entity reg) = `fac`'s own structure on a no-drain zone (`_nodrain_zone`) nearest entity register `target`,
    or `fallback` (may be null) when `fac` has none. Keeps a capture village's gathering point anchored beside the village
    itself rather than beside `be`'s staging (`stg`): switching `be` (`Arrakeen` -> `Gur-nun`) must never yank an unchanged
    capture's gathering point across the map (111248 Smugglers `Arkanim` g6145-6225: `Eygah` 331 -> `Shatar` 216 instead of
    `Hay-ur` 176)."""
    u = _uid('nns')
    fb.op('Mov', dst=dst, src=fallback)
    fb.op('JNull', reg=fac, offset=u + 'd')
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset=u + 'd')
    i = fb.reg(cx.t('i32'))
    bd, d = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    fb.op('Mov', dst=bd, src=b.const('f64', 1 << 20))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=i, b=b.field(ss, 'length'), offset=u + 'd')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, i), 'ent.Entity')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=u + 'l')
    sz = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=sz, offset=u + 'l')
    _nodrain_zone(fb, b, cx, fac, sz, u + 'l')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', s, target))
    fb.op('JSGte', a=d, b=bd, offset=u + 'l')
    fb.op('Mov', dst=bd, src=d)
    fb.op('Mov', dst=dst, src=s)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')


def ff_gather_point(fb, b, cx, fac, ffv, stg, gather_d, gpx, gpy, gpq, gpd, done):
    """Set `(gpx, gpy)` to the no-drain gathering point for capture village `ffv`: `gather_d` from `ffv` toward our own
    no-drain structure nearest `ffv` (`ffgs`, fallback `stg`) when that point is on no-drain ground and `dist >= gather_d + 20`,
    else at `ffgs`. Jumps to `done` (or falls through when `done` is placed right after)."""
    u = _uid('ffgp')
    fb.op('Mov', dst=gpx, src=b.field(ffv, 'posx'))
    fb.op('Mov', dst=gpy, src=b.field(ffv, 'posy'))
    ffgs = fb.reg(cx.t('ent.Entity'))
    nearest_nodrain_struct(fb, b, cx, fac, ffv, stg, ffgs)
    fb.op('JNull', reg=ffgs, offset=done)
    fb.op('Sub', dst=gpq, a=b.field(ffgs, 'posx'), b=gpx)
    fb.op('Sub', dst=gpd, a=b.field(ffgs, 'posy'), b=gpy)
    ffgl = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ffgl, src=b.call('ent.Entity.getDistTo', ffgs, ffv))
    fb.op('JSLt', a=ffgl, b=b.const('f64', gather_d + 20), offset=u + 'h')
    fb.op('SDiv', dst=gpq, a=gpq, b=ffgl)
    fb.op('SDiv', dst=gpd, a=gpd, b=ffgl)
    fb.op('Mul', dst=gpq, a=gpq, b=b.const('f64', gather_d))
    fb.op('Mul', dst=gpd, a=gpd, b=b.const('f64', gather_d))
    fb.op('Add', dst=gpx, a=gpx, b=gpq)
    fb.op('Add', dst=gpy, a=gpy, b=gpd)
    # the pack waits only where its armies don't drain (`_nodrain_zone`): a point on neutral or enemy ground falls back to `ffgs`
    fgg0 = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=fgg0, **{'global': cx.global_of('$Game')})
    fgw0 = b.field(b.field(fgg0, 'inst'), 'world')
    fb.op('JNull', reg=fgw0, offset=u + 'h')
    fgz0 = b.call('world.World.getZoneAt', fgw0, gpx, gpy)
    fb.op('JNull', reg=fgz0, offset=u + 'h')
    _nodrain_zone(fb, b, cx, fac, fgz0, u + 'h')
    fb.op('JAlways', offset=done)
    fb.label(u + 'h')
    fb.op('Mov', dst=gpx, src=b.field(ffgs, 'posx'))
    fb.op('Mov', dst=gpy, src=b.field(ffgs, 'posy'))
