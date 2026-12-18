"""The main-base rank score wrapper (rules/mainrank.py `main-rank`) runs to its end over the fixtures below: a main-base kind short
of its cost, affordable, with no net production, one that cannot go up, an Authority kind and a village kind. Plumbing only: which
score it returns and whether the reservation records it (rules/reserve.py) are judged in live matches (row `mrank`), not here."""
import json
import unittest
from pathlib import Path

from campaign_probe import Obj, Probe
from rules.mainrank import main_kinds


class MainRankRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def _run(self, kind, stock=40.0, net=8.0, add='MissingResources', score=1.0):
        fac = Obj(kind='Atreides')
        p = self.p.setup('build_main_rank')
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)
        names = json.loads((Path(__file__).resolve().parents[1] / 'work' / 'eresult.json').read_text(encoding='utf-8'))
        p.logs = []
        p.handlers = {
            p.frame['inner']: lambda *a: score,
            ids['logic.Upgrades.checkAddUpgrade']: lambda *a: names.index(add),
            ids['ent.Faction.getCachedResNetProd']: lambda f, i: net,
            ids['ent.Faction.getResource']: lambda f, i: stock,
            ids['ent.Faction.getMaxResStock']: lambda f, k: 650.0,
            ids['haxe.ds.StringMap.get']: lambda m, k: m.get(k),
            ids['haxe.ds.StringMap.set']: lambda m, k, v: m.__setitem__(k, v),
            ids['haxe.ds.$StringMap.__constructor__']: lambda m: None,
            ids['haxe.ds.ObjectMap.get']: lambda m, k: None,   # no map reading
        }
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.regs.update({0: Obj(s=Obj(upgrades=Obj()), k=kind), 1: fac, 2: None, 3: None})
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p

    def test_a_main_base_kind_runs_to_its_end(self):
        kind = sorted(main_kinds())[0]
        for kw in ({}, {'stock': 5000.0}, {'net': 0.0}, {'net': 0.001}, {'add': 'Success'}, {'add': 'VillageUpgradesLimitReached'}, {'add': 'NotEnoughSpace'},
                   {'score': float('nan')}, {'score': -3.0}):
            with self.subTest(**kw):
                self._run(kind, **kw)

    def test_another_kind_runs_to_its_end(self):
        for kind in ('MissileBattery', 'Marketplace', 'Main_AdministrativeHall', 'Main_Command', 'Main_RecyclingVats',
                     'Main_MilitaryAcademy', 'Main_RecruitCenter', 'Main_LandsraadQuarters', 'Main_CouncilChamber'):
            with self.subTest(kind=kind):
                self._run(kind)


if __name__ == '__main__':
    unittest.main()
