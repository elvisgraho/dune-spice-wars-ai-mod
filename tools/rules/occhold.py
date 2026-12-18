"""Occupiers stay (`aimod_occhold`): an army that occupies a village its faction is taking is not sent to vanilla's Resupply.

Why (killplan 20261218-100309, Fremen on Arn-Al'nit, g1850-1890): the Annex started (`footann` g1850) with 14 armies inside the 20 range at
63-65% supply (135-139 of 215). Vanilla's checkUnits orders Resupply(1, 1) for every army under AI_UnitSupply_LowValue 0.9 that nothing holds, so
eight seconds later 14 armies walked 150 to Qafwan, the gauge fell (`SiegeComponent.updateOccupation`: progress falls while no army of ours is
within `Siege_Occupation_Distance`), the second `footann` found the action gone and the capture landed 1100 g later (g3020). The armies were
losing nothing there: `Army.isInHostileZone` is false while `occupiedStructure.siege.isInOccupationRange(army)` (REVERSING "Supply"), and the
Atreides `aw` rows show it: the same armies read sup 135 / 139 at g1850 and again at g1860, `hz` false, `oc` Arn-Al'nit, against 141-188 falling
at g1840 while the siege fight still ran. The occupation costs no supply in range and the captured village resupplies them (Structure.canSupply);
walking off is what costs the gauge. The pick's walk test (`_village_leg`, BC_VIL_ARR) already prices the only drain there is, the walk and the
siege fight before the occupation range is entered.

Rule: `aimod_occhold(army) -> bool`, read by heal/picks.py `no_regen_heal` (the Resupply pull): true when the army occupies (`occupiedStructure`) a
village that is not a main base, its faction is the village's occupier with an occupation action running, it is still within the occupation
range, its life is at least LIFE_CRIT and its supply share at least DR_HOLD_SUP (the floors every other stay uses: a dying or starving army
leaves). The engine state is the test, not the claim: the muster's claim and `bccap` mission only held it while they were renewed. A main
base's occupation is the base-kill campaign's own. False on any error (the Resupply runs as vanilla's)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers


def build_occhold(cx, helpers):
    fb = FB(cx, [cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    oc = b.field(0, 'occupiedStructure')
    fb.op('JNull', reg=oc, offset='end')
    sg = b.field(oc, 'siege')
    fb.op('JNull', reg=sg, offset='end')
    fb.op('JNull', reg=b.field(sg, 'occupationAction'), offset='end')  # no action running: nothing to hold the gauge for
    own = b.call('ent.Entity.get_owner', 0)
    fb.op('JNull', reg=own, offset='end')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=own, offset='end')  # not our occupation
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', oc), offset='end')  # the base-kill campaign's own
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, 0), offset='end')  # out of range: it holds nothing
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', 0), b=_ratio(fb, b, LIFE_CRIT), offset='end')
    q = _supply_share(fb, b, cx, 0, 'end')
    fb.op('JSLt', a=q, b=_ratio(fb, b, DR_HOLD_SUP), offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()
