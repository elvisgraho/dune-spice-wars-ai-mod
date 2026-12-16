"""Operation slot cleanup in the emitted casting pass, with a simulated mission manager."""
import unittest

from campaign_probe import Obj, Probe


class OperationSlots(unittest.TestCase):
    def run_slots(self, held, *, detected=False, refuse=False, slots=None):
        # The arbiter pass (rules/opsbrain/slots.py `_slot_arbiter`) over a simulated mission manager.
        fac = Obj(kind='Harkonnen', stateData=Obj(assassinationDetected=Obj(array=[Obj()] if detected else [])))
        p = Probe.shared().setup('build_ops', fac=fac, mm=Obj(), lst=list(held))
        cx = p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=400.0)))
        p.maps[p.map_ids['bkv']][fac] = 2
        slots, requested = slots or len(held), []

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
            ('ent.Faction.get_spyManager', lambda f: Obj()),
            ('logic.faction.SpyManager.getAssassinationPercent', lambda s, f: 0.25),
            ('ent.Faction.getResource', lambda f, r: 1000.0),
        ):
            p.handlers[cx.fn(name).findex.value] = handler
        p.run('sa_start', {'sa_end'})
        self.p = p
        snapshot = p.regs[p.frame['lst']]
        self.assertIsNot(snapshot, held)
        self.assertEqual(snapshot, held)
        self.assertFalse(any(row['e'] == 'trap' for row in p.logs))
        return requested, [row['drop'] for row in p.logs if row['e'] == 'opcell']

    def rows(self, kind):
        return [row for row in self.p.logs if row['e'] == kind]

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

    def test_detection_cancels_one_op_for_the_search_and_blocks_the_campaign_request(self):
        held = [Obj(id='MSleeperAgents', hasBeenUsed=False), Obj(id='MScavengerTeam', hasBeenUsed=False)]
        self.assertEqual(self.run_slots(held, detected=True), (['MScavengerTeam'], ['MScavengerTeam']))
        self.assertEqual([r['why'] for r in self.rows('opcell')], ['det'])

    def test_detection_spares_a_supply_drop_while_another_op_can_go(self):
        held = [Obj(id='MSupplyDrop', hasBeenUsed=False), Obj(id='MSleeperAgents', hasBeenUsed=False)]
        self.assertEqual(self.run_slots(held, detected=True), (['MSleeperAgents'], ['MSleeperAgents']))

    def test_detection_takes_a_protected_op_when_nothing_else_is_held(self):
        held = [Obj(id='MSupplyDrop', hasBeenUsed=False)]
        self.assertEqual(self.run_slots(held, detected=True), (['MSupplyDrop'], ['MSupplyDrop']))

    def test_a_pending_search_keeps_the_campaign_from_a_free_slot(self):
        held = [Obj(id='MSleeperAgents', hasBeenUsed=False), Obj(id='MScavengerTeam', hasBeenUsed=False)]
        self.assertEqual(self.run_slots(held, detected=True, slots=3), ([], []))

    def test_a_refusal_logs_opcfail_and_keeps_the_list(self):
        held = [Obj(id='MSleeperAgents', hasBeenUsed=False)]
        self.run_slots(held, detected=True, refuse=True)
        self.assertEqual([(r['why'], r['drop']) for r in self.rows('opcfail')], [('det', 'MSleeperAgents')])

    def test_survival_row_logs_the_change_once(self):
        held = [Obj(id='MSleeperAgents', hasBeenUsed=False), Obj(id='MScavengerTeam', hasBeenUsed=False)]
        self.run_slots(held, detected=True)
        (row,) = self.rows('opsurv')
        self.assertEqual((row['p'], row['m'], row['det'], row['pc'], row['n'], row['sl'], row['sol']),
                         (0, 1, 1, 25, 2, 2, 1000))
