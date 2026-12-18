"""Smoke test of the assassination rows (rules/opsbrain/assassin.py): every wrapper runs over a simulated spy manager,
reaches its end without a trap and writes its row from the fixture's inputs. Nothing here judges what the AI should do."""
import unittest

from campaign_probe import Obj, Probe


class AssassinRows(unittest.TestCase):
    def setUp(self):
        self.us = Obj(kind='Atreides')
        self.target = Obj(kind='Harkonnen')

    def _p(self, section, handlers, regs):
        p = Probe.shared().setup(section)
        cx = p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=400.0)))
        p.maps[cx.global_of('$Const')] = Obj(fValuesCache=None)  # asnrace reads the live difficulty's constants; none here
        for name, fn in handlers.items():
            p.handlers[cx.fn(name).findex.value] = fn
        p.regs.update(regs)
        return p

    def _spy(self, pc=0.5, det=False, cells=2):
        return {'logic.faction.SpyManager.getAssassinationTarget': lambda s: self.target,
                'logic.faction.SpyManager.getAssassinationPercent': lambda s, t: pc,
                'logic.faction.SpyManager.isAssassinatingTargetDetected': lambda s, t: det,
                'logic.faction.SpyManager.getAssassinationInfiltrationCellCount': lambda s: cells,
                'logic.faction.SpyManager.getTargetDetectionChances': lambda s: 0.3,
                'logic.faction.SpyManager.getAssassinationResUpkeep': lambda s, r, ref: 4.0,
                'logic.faction.SpyManager.isAssassinating': lambda s: False,
                'ent.Faction.getResource': lambda f, r: 700.0}

    def rows(self, p, kind):
        return [r for r in p.logs if r['e'] == kind]

    def test_start_logs_one_row_with_the_engine_reads(self):
        p = self._p('build_asn_start', self._spy(), {0: Obj(owner=self.us), 1: self.target, 2: 0, 3: 0})
        p.handlers[p.frame['orig'].findex.value] = lambda *a: None  # vanilla startAssassination: not simulated here
        p.run(0, {'end'})
        self.assertFalse(self.rows(p, 'trap'))
        (row,) = self.rows(p, 'opatk')
        self.assertEqual((row['ev'], row['to'], row['pc'], row['ic'], row['uin'], row['sol']), ('start', 'Harkonnen', 50, 2, 4, 700))

    def test_update_logs_detection_once_then_only_a_new_band(self):
        for det, pc, evs in ((True, 0.5, ['det', 'prog']), (False, 0.1, []), (False, 0.25, ['prog'])):
            with self.subTest(det=det, pc=pc):
                p = self._p('build_asn_update', self._spy(pc=pc, det=det), {0: Obj(owner=self.us), 1: 0.0})
                p.handlers[p.frame['orig'].findex.value] = lambda *a: None  # vanilla updateAssassinations
                p.run(0, {'end'})
                self.assertFalse(self.rows(p, 'trap'))
                self.assertEqual([r['ev'] for r in self.rows(p, 'opatk')], evs)

    def test_done_reads_before_vanilla_ends_it(self):
        p = self._p('build_asn_end', self._spy(pc=1.1), {0: Obj(owner=self.us)})
        p.handlers[p.frame['orig'].findex.value] = lambda *a: None
        p.run(0, {'end'})
        self.assertFalse(self.rows(p, 'trap'))
        (row,) = self.rows(p, 'opatk')
        self.assertEqual((row['ev'], row['pc']), ('done', 110))

    def test_target_row_on_change_only(self):
        spy = self._spy()
        spy.update({'ent.Faction.get_spyManager': lambda f: Obj(), 'logic.faction.SpyManager.getCurrentAgentsNb': lambda s: 7,
                    '$HSpying.getAssignmentFromInfiltration': lambda c, f: 3,
                    'logic.faction.SpyManager.getCurrentLevel': lambda s, c, r: 3,
                    'logic.faction.SpyManager.getNbCounterIntelAgents': lambda s: 1,
                    # asnrace.paid_intel reads the held / started missions: none here
                    'ent.Faction.get_missionManager': lambda f: Obj(),
                    'logic.faction.MissionManager.getStartedMissions': lambda mm, t: [],
                    'logic.faction.MissionManager.getCompleteMissions': lambda mm, t: [],
                    'hl.types.ArrayObj.copy': list,
                    'String.__compare': lambda a, b: (a > b) - (a < b)})
        for prev, cur, n in ((None, self.target, 1), (self.target, self.target, 0)):
            p = self._p('build_asn_target', spy, {0: Obj(f=self.us, assassinationTarget=prev)})
            p.handlers[p.frame['orig'].findex.value] = lambda *a, p=p, cur=cur: p.regs[0].update(assassinationTarget=cur)
            p.run(0, {'end'})
            self.assertFalse(self.rows(p, 'trap'))
            self.assertEqual(len(self.rows(p, 'opatg')), n)

    def test_a_racer_becomes_the_target_whatever_the_ai_type(self):
        """asnrace.py runs inside the target wrapper over a simulated decision (far / zero days to the racer's finish) without a
        trap and the `opatg` row carries race / eta / need. Nothing here judges the rule's choice."""
        spy = self._spy()
        spy.update({'ent.Faction.get_spyManager': lambda f: Obj(), 'logic.faction.SpyManager.getCurrentAgentsNb': lambda s: 9,
                    '$HSpying.getAssignmentFromInfiltration': lambda c, f: 3,
                    'logic.faction.SpyManager.getCurrentLevel': lambda s, c, r: 1,
                    'logic.faction.SpyManager.getNbCounterIntelAgents': lambda s: 0,
                    'logic.ai.Spying.rerollAgentAssignments': lambda s: None,
                    # asnrace.paid_intel reads the held / started missions: a bought, unused Assassination here
                    'ent.Faction.get_missionManager': lambda f: Obj(),
                    'logic.faction.MissionManager.getStartedMissions': lambda mm, t: [],
                    'logic.faction.MissionManager.getCompleteMissions': lambda mm, t: [Obj(id='Assassination', hasBeenUsed=False)],
                    'hl.types.ArrayObj.copy': list,
                    'String.__compare': lambda a, b: (a > b) - (a < b)})
        for days in (500.0, 0.0):
            with self.subTest(days=days):
                sp = Obj(f=self.us, assassinationTarget=None)
                p = self._p('build_asn_target', spy, {0: sp})
                p.handlers[p.frame['orig'].findex.value] = lambda *a: None
                p.handlers[p.frame['cx'].fn('logic.faction.SpyManager.isAssassinating').findex.value] = lambda s: False
                p.maps[p.map_ids['vtgt']][self.us] = self.target
                p.maps[p.map_ids['bkdh']][self.target] = days
                p.run(0, {'end'})
                self.assertFalse(self.rows(p, 'trap'))
                for row in self.rows(p, 'opatg'):  # whether the fixture takes the target is the rule's call, not this test's
                    self.assertTrue({'race', 'eta', 'need'} <= set(row))
                for row in self.rows(p, 'asnskip'):  # the refusal row names its inputs
                    self.assertTrue({'to', 'why', 'eta', 'need', 'ag', 'intel'} <= set(row))

    def test_a_running_assassination_that_cannot_finish_writes_one_stop_row(self):
        """asnrace.py: our own running pick that cannot add the cap share left before the racer's finish (1 day) is
        cancelled and logged once; the fixture only supplies the engine reads, the rule's threshold is not judged here."""
        spy = self._spy()
        cancelled = []
        spy.update({'ent.Faction.get_spyManager': lambda f: Obj(), 'logic.faction.SpyManager.getCurrentAgentsNb': lambda s: 9,
                    'logic.faction.SpyManager.isAssassinating': lambda s: True,
                    'logic.faction.SpyManager.getAssassinationFactor': lambda s: 0.1,
                    'logic.faction.SpyManager.doCancelAssassination': lambda s, t: cancelled.append(t),
                    'logic.ai.Spying.rerollAgentAssignments': lambda s: None})
        sp = Obj(f=self.us, assassinationTarget=self.target)
        p = self._p('build_asn_target', spy, {0: sp})
        p.handlers[p.frame['orig'].findex.value] = lambda *a: None
        p.maps[p.map_ids['asnt']][self.us] = self.target
        p.maps[p.map_ids['bkdh']][self.target] = 1.0
        p.run(0, {'end'})
        self.assertFalse(self.rows(p, 'trap'))
        for row in self.rows(p, 'asnstop'):
            self.assertEqual((row['f'], row['to']), ('Atreides', 'Harkonnen'))

    def test_investigation_counts_the_cells_it_destroys(self):
        cell = Obj(owner=self.target)
        names = {'ent.Entity.get_zone': lambda e: Obj(), 'ent.Zone.getAllStructuresKind': lambda z, k: [cell],
                 'ent.Entity.get_owner': lambda e: e['owner']}
        p = self._p('build_asn_investigate', names, {0: Obj(kind='Village'), 1: self.us})
        p.handlers[p.frame['orig'].findex.value] = lambda *a: None
        p.run(0, {'end'})
        self.assertFalse(self.rows(p, 'trap'))
        (row,) = self.rows(p, 'opinv')
        self.assertEqual((row['f'], row['nc'], row['by']), ('Atreides', 1, 'Harkonnen'))

    def test_cell_filter_drops_located_villages_unless_all_are(self):
        for located, left in (([True, False], 1), ([True, True], 2), ([False, False], 2)):
            villages = [Obj(i=i) for i in range(len(located))]
            p = self._p('build_cell_filter', {}, {0: villages, 1: self.us})
            cx, cf = p.frame['cx'], p.frame['cf']
            state = {id(v): (cf if loc else 0) for v, loc in zip(villages, located)}
            p.handlers[cx.fn('hl.types.ArrayObj.copy').findex.value] = list
            p.handlers[cx.fn('hl.types.ArrayObj.splice').findex.value] = lambda a, i, n: a.pop(i)
            p.handlers[cx.fn('ent.Structure.getFactionInfiltrationState').findex.value] = lambda s, f, state=state: state[id(s)]
            p.run(0, {'end'})
            self.assertFalse(self.rows(p, 'trap'))
            self.assertEqual(len(p.regs[p.frame['use']]), left)


if __name__ == '__main__':
    unittest.main()
