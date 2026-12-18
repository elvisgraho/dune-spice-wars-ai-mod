"""The resource reservation (rules/reserve.py) runs to its end: the hold wrapper over a pair with and without fresh records, the
wait writer over each answer of checkAddUpgrade with and without a payable shortfall. Plumbing only: which pair is held, which
record is written and for how long are judged in live matches (rows `rwait`, `rhold`), not here."""
import json
import unittest
from pathlib import Path

from campaign_probe import Obj, Probe


class ReserveRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def _setup(self, section, handlers):
        p = self.p.setup(section)
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)
        p.logs = []
        p.handlers = {
            ids['haxe.ds.StringMap.get']: lambda m, k: m.get(k),
            ids['haxe.ds.StringMap.set']: lambda m, k, v: m.__setitem__(k, v),
            ids['haxe.ds.StringMap.remove']: lambda m, k: m.pop(k, None) is not None,
            ids['haxe.ds.$StringMap.__constructor__']: lambda m: None,
            ids['haxe.ds.ObjectMap.get']: lambda m, k: None,   # reach_want: no supply reading
            **{ids[n]: f for n, f in handlers.items()},
        }
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        return p

    def _hold(self, kind, record=None, age=10.0, score=2.0):
        fac, up = Obj(kind='Atreides'), Obj()
        p = self._setup('build_reserve_hold', {})
        p.handlers[p.frame['inner']] = lambda *a: score
        p.maps[p.map_ids['rvs']] = {fac: {'Plascrete': record} if record is not None else {}}
        p.maps[p.map_ids['rvt']] = {fac: {'Plascrete': 100.0 - age} if record is not None else {}}
        p.regs.update({0: Obj(s=Obj(upgrades=up), k=kind), 1: fac, 2: None, 3: None})
        self.assertEqual(p.run(0, {'end'}), 'end')

    def test_the_hold_runs_to_its_end_with_and_without_a_record(self):
        for kind in ('MissileBattery', 'Marketplace', 'Main_Command'):
            for record, age, score in ((None, 0.0, 2.0), (13.0, 10.0, 2.0), (13.0, 10.0, 40.0), (13.0, 500.0, 2.0),
                                       (13.0, 10.0, float('nan'))):
                with self.subTest(kind=kind, record=record, age=age, score=score):
                    self._hold(kind, record, age, score)

    def _wait(self, add, net=8.0, missing=True, noted=True, record=None):
        fac = Obj(kind='Atreides', aiController=Obj(resourceManager=Obj()))
        up = Obj(entity=Obj(owner=fac))
        names = json.loads((Path(__file__).resolve().parents[1] / 'work' / 'eresult.json').read_text(encoding='utf-8'))
        p = self._setup('build_reserve_wait', {})
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)
        p.handlers.update({
            p.frame['cau'].findex.value: lambda *a: names.index(add),
            ids['logic.Upgrades.getCost']: lambda *a: [Obj(res='Plascrete', qty=500.0)],
            ids['logic.ai.AIController.getMissingResources']: lambda *a: [Obj(res='Plascrete', qty=300.0)] if missing else [],
            ids['ent.Faction.getCachedResNetProd']: lambda f, i: net,
            ids['ent.Faction.getResource']: lambda f, i: 40.0,
            ids['logic.ai.ResourceManager.getReservedResources']: lambda rm, k, prio: 0.0,
        })
        p.maps[p.map_ids['rsc']] = {up: {'Main_Command': 13.0}} if noted else {}
        p.maps[p.map_ids['rvs']] = {fac: {'Plascrete': record} if record is not None else {}}
        p.maps[p.map_ids['rvt']] = {fac: {'Plascrete': 90.0} if record is not None else {}}
        n_args = len(p.code.types[p.frame['cau'].type.value].definition.args)
        p.regs.update({i: None for i in range(n_args)})
        p.regs.update({0: up, 1: 'Main_Command'})
        self.assertEqual(p.run(0, {'end'}), 'end')

    def test_the_wait_writer_runs_to_its_end_for_every_answer(self):
        for add in ('MissingResources', 'Success', 'VillageUpgradesLimitReached'):
            for kw in ({}, {'net': 0.0}, {'net': 0.001}, {'net': 0.1}, {'missing': False}, {'noted': False}, {'record': 20.0}, {'record': 5.0}):
                with self.subTest(add=add, **kw):
                    self._wait(add, **kw)


if __name__ == '__main__':
    unittest.main()
