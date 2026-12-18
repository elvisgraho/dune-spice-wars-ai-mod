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
