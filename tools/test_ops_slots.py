"""Operation slot cleanup in the emitted casting pass, with a simulated mission manager."""
import unittest

from campaign_probe import Obj, Probe


class OperationSlots(unittest.TestCase):
    def run_slots(self, held, *, detected=False, refuse=False):
        # Enter just before the campaign slot check, then run the stale Cell Search cleanup.
        fac = Obj(kind='Harkonnen', stateData=Obj(assassinationDetected=Obj(array=[Obj()] if detected else [])))
        p = Probe.shared().setup('build_ops', fac=fac, mm=Obj(), lst=list(held))
        cx = p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=400.0)))
        p.maps[p.map_ids['bkv']][fac] = 2
        slots, requested = len(held), []

        def cancel(manager, mid, target, flag):
            requested.append(mid)
            if not refuse:
                # The engine takes id and target. Simulate choosing the first of two identical offers.
                held.remove(next(m for m in held if m['id'] == mid and m.get('targetFaction') is target))

        for name, handler in (
            ('hl.types.ArrayObj.copy', list),
            ('logic.faction.MissionManager.getStartedMissions', lambda mm, target: []),
            ('logic.faction.MissionManager.getCompleteMissions', lambda mm, target: held),
            ('logic.faction.MissionManager.getOperationNbSlots', lambda mm: slots),
            ('logic.faction.MissionManager.cancelMission', cancel),
        ):
            p.handlers[cx.fn(name).findex.value] = handler
        p.run('cs_end', {'cd_end'})
        snapshot = p.regs[p.frame['lst']]
        self.assertIsNot(snapshot, held)
        self.assertEqual(snapshot, held)
        self.assertFalse(any(row['e'] == 'trap' for row in p.logs))
        return requested, [row['drop'] for row in p.logs if row['e'] == 'opcell']

    def test_expired_search_already_frees_the_one_needed_slot(self):
        held = [Obj(id='MSleeperAgents', hasBeenUsed=False), Obj(id='CellSearch', hasBeenUsed=False)]
        self.assertEqual(self.run_slots(held), (['CellSearch'], ['CellSearch']))

    def test_active_search_is_protected_but_still_occupies_a_slot(self):
        held = [Obj(id='CellSearch', hasBeenUsed=False), Obj(id='MSleeperAgents', hasBeenUsed=False)]
        self.assertEqual(self.run_slots(held, detected=True), (['MSleeperAgents'], ['MSleeperAgents']))

    def test_refused_cancellation_keeps_the_held_operation(self):
        held = [Obj(id='MSleeperAgents', hasBeenUsed=False)]
        self.assertEqual(self.run_slots(held, refuse=True), (['MSleeperAgents'], []))

    def test_another_instance_removed_does_not_hide_the_survivor(self):
        first, last = (Obj(id='MSleeperAgents', hasBeenUsed=False) for _ in range(2))
        held = [first, last]
        self.assertEqual(self.run_slots(held), (['MSleeperAgents'], []))
        self.assertIs(held[0], last)
