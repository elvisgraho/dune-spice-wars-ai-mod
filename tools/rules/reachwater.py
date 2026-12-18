"""The reach reading of the water rules (docs/AI-POLICY.md "Reach is water"; research owner `reach` in rules/research.py, build
rule `reach-water` in rules/build.py).

An army's max supply is the faction's base + attribute 134 x the owner's net Water (engine `Army.getMaxResStock("Supply")`),
and every walk off our land is paid from it, so a faction at 5 water / day reaches a third of what one at 25 does. The
gauge's own refusal is the reading that the reach is what holds a capture back: its last launch ended NotEnoughArmies or
ArmyNotStrongEnough (map `aend`, rules/annex/supplyblock.py; the end that makes annex/scoring.py drop the unreachable
candidates, row `areach`) while the faction's net water is below REACH_WAT. Killplan 20261218-091121: Fremen at 5.3 water / day
g1000-2460, au 500, 10-17 candidates dropped every 60 s, no Annex for 2200 s; the first Desert Trekkers day (+10) made
every Annex order of the next 900 s."""
from rules.common import *  # noqa: F401,F403
from rules.common import _global_map, _uid

BLOCKED_ENDS = ('NotEnoughArmies', 'ArmyNotStrongEnough')


def reach_short(fb, b, cx, fac, no):
    """Jump to `no` unless faction register `fac` is held back by its reach: its last gauge launch ended in a BLOCKED_ENDS
    refusal and its net water per day is below REACH_WAT. Falls through when it is."""
    ok = _uid('rwo')
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'aend'), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=no)
    rs = b.cast(rv, 'String')
    for nm in BLOCKED_ENDS:
        fb.op('JEq', a=b.call('String.__compare', rs, fb.dyn(fb.string(nm))), b=b.const('i32', 0), offset=ok)
    fb.op('JAlways', offset=no)
    fb.label(ok)
    fb.op('JSGte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER)),
          b=b.const('f64', REACH_WAT), offset=no)
