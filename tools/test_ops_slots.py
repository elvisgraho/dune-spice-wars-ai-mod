"""Operation slot cleanup in the emitted casting pass, with a simulated mission manager."""
import unittest

from campaign_probe import Obj, Probe


class OperationSlots(unittest.TestCase):
    def run_slots(self, held, *, detected=False, refuse=False, slots=None, kit=False, started=()):
        # The arbiter pass (rules/opsbrain/slots.py `_slot_arbiter`) over a simulated mission manager.
        fac = Obj(kind='Harkonnen', stateData=Obj(assassinationDetected=Obj(array=[Obj()] if detected else [])))
        p = Probe.shared().setup('build_ops', fac=fac, mm=Obj(), lst=list(held))
        cx = p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=400.0)))
        p.maps[p.map_ids['bkv']][fac] = 2
        base = Obj(kind='Main')
        if kit:  # the designated kit preparer: at war with the leader, a fresh Landsraad 2 post, the quote affordable, the strike due
            leader = Obj(kind='Atreides', mainBases=[base])
            p.maps[p.map_ids['bckwn']][base] = 399.0  # the kit gate waited on Defense Breaches a pass ago (designate.kit_due)
            p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=400.0, factions=Obj(array=[fac, leader]))))
            p.maps[p.map_ids['vtgt']][fac] = leader
            p.maps[p.map_ids['bcl2']][fac] = 399.0
        slots, requested = slots or len(held), []

        def cancel(manager, mid, target, flag):
            requested.append(mid)
            if not refuse:
                # The engine takes id and target. Simulate choosing the first of two identical offers.
                held.remove(next(m for m in held if m['id'] == mid and m.get('targetFaction') is target))

        for name, handler in (
            ('hl.types.ArrayObj.copy', list),
            ('logic.faction.MissionManager.getStartedMissions', lambda mm, target: list(started)),
            ('logic.faction.MissionManager.getCompleteMissions', lambda mm, target: held),
            ('logic.faction.MissionManager.getOperationNbSlots', lambda mm: slots),
            ('logic.faction.MissionManager.cancelMission', cancel),
            # the engine's Solari quote of the Cell Search offer (`_cs_quote`): 200 against the fixture's 1000 Solari
            ('logic.faction.MissionManager.getAvailableMissions',
             lambda mm: [Obj(inf=Obj(id='CellSearch'), targetFaction=None), Obj(inf=Obj(id='MDefenseSabotage'), targetFaction=None)]),
            ('logic.faction.MissionManager.isMissionLocked', lambda mm, inf, target: False),
            ('logic.state.State.areAtWar', lambda state, a, b: True),
            ('logic.faction.MissionManager.getMissionCost', lambda mm, inf, target: Obj(cost=200.0)),
            ('$HTools.getResAmount', lambda res, cost: cost['cost']),
            ('ent.Faction.get_spyManager', lambda f: Obj()),
            ('ent.Faction.get_mainBase', lambda f: base),
            ('logic.faction.SpyManager.getAssassinationPercent', lambda s, f: 0.25),
            ('ent.Faction.getResource', lambda f, r: 1000.0),
            ('logic.faction.SpyManager.getNbCounterIntelAgents', lambda s: 2),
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

    def _ids(self, *ids):
        return [Obj(id=i, hasBeenUsed=False) for i in ids]

    def test_every_accepted_cancel_frees_exactly_that_held_operation(self):
        """Which operation the arbiter gives up for a needed slot (expired search, protected drop, detection) is its
        choice, judged live. Contract: the requests name held operations, each accepted one leaves the list and is
        logged as dropped once, and no row is a trap."""
        cases = ((('MSleeperAgents', 'CellSearch'), {}), (('CellSearch', 'MSleeperAgents'), {'detected': True}),
                 (('MSleeperAgents', 'MScavengerTeam'), {'detected': True}), (('MSupplyDrop', 'MSleeperAgents'), {'detected': True}),
                 (('MSupplyDrop',), {'detected': True}), (('MSleeperAgents', 'MScavengerTeam'), {'detected': True, 'slots': 3}))
        for ids, kw in cases:
            with self.subTest(ids=ids, **kw):
                held = self._ids(*ids)
                before = list(held)
                requested, dropped = self.run_slots(held, **kw)
                self.assertTrue(set(requested) <= set(ids))
                self.assertEqual(dropped, requested)
                self.assertEqual(len(held), len(before) - len(requested))

    def test_kit_preparer_frees_a_slot_for_defense_breaches(self):
        """Contract: a kit preparer whose strike is due, with every slot full, cancels one held op that is not part of the base-kill plan (never
        Defense Sabotage / Supply Drop), logged `opcell` why kitdrop; with Defense Breaches already started it cancels none;
        without the preparer role (no Landsraad 2 post) it cancels none."""
        protected = {'MGearSabotage', 'MSupplyDrop', 'MDefenseSabotage', 'CellSearch', 'MCeaseFire', 'MAdministrativeBurden'}
        ids = ('MGearSabotage', 'MDecoyThumper', 'MSupplyDrop', 'MScavengerTeam', 'MCombatDrugs')
        held = self._ids(*ids)
        requested, dropped = self.run_slots(held, kit=True)
        self.assertEqual(len(requested), 1)
        self.assertNotIn(requested[0], protected)
        self.assertEqual([r['why'] for r in self.rows('opcell')], ['kitdrop'])
        held = self._ids(*ids)
        requested, _ = self.run_slots(held, kit=True, started=self._ids('MDefenseSabotage'))
        self.assertEqual(requested, [])
        held = self._ids(*ids)
        requested, _ = self.run_slots(held)
        self.assertEqual(requested, [])

    def test_refused_cancellation_keeps_the_held_operation(self):
        held = self._ids('MSleeperAgents')
        requested, dropped = self.run_slots(held, refuse=True)
        self.assertEqual(dropped, [])
        self.assertEqual(len(held), 1)

    def test_another_instance_removed_does_not_hide_the_survivor(self):
        first, last = (Obj(id='MSleeperAgents', hasBeenUsed=False) for _ in range(2))
        held = [first, last]
        requested, dropped = self.run_slots(held)
        self.assertLessEqual(len(requested), 1)  # the engine takes id and target: one request names one instance
        self.assertEqual(len(held), 2 - len(requested))
        if requested:
            self.assertIs(held[0], last)

    def test_a_refusal_logs_opcfail_and_keeps_the_list(self):
        held = self._ids('MSleeperAgents')
        requested, _ = self.run_slots(held, detected=True, refuse=True)
        self.assertEqual(len(self.rows('opcfail')), len(requested))
        self.assertEqual(len(held), 1)

    def test_survival_row_logs_the_change_once(self):
        held = self._ids('MSleeperAgents', 'MScavengerTeam')
        self.run_slots(held, detected=True)
        (row,) = self.rows('opsurv')
        # the row reports the fixture's own inputs: detection, the engine's 25 percent, two held, two slots, 1000 Solari
        self.assertEqual((row['det'], row['pc'], row['n'], row['sl'], row['sol']), (1, 25, 2, 2, 1000))
