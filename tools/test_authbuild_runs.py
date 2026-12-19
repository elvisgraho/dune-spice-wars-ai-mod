"""The Authority-building score wrapper (rules/authbuild.py `auth-build`) runs to its end over the fixtures below: the Authority kind
bound and short of its cost, bound and affordable, not bound, besieged, and another kind. Plumbing only: which score it returns, and
whether the reservation records it (rules/reserve.py; its own smoke test is test_reserve_runs.py), is judged in live matches (row
`aauth`), not here."""
import json
import unittest
from pathlib import Path

from campaign_probe import Obj, Probe
from rules.authbuild import auth_kinds


class AuthBuildRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def _run(self, kind, stock=40.0, auth_stock=40.0, net=8.0, add='MissingResources', siege=False):
        fac = Obj(kind='Atreides', base=Obj(isFighting=siege, life=0.5, lifeLostInCombat=200.0 if siege else 0.0,
                                            posx=0, posy=0, mainBase=True))
        p = self.p.setup('build_auth_build')
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)
        names = json.loads((Path(__file__).resolve().parents[1] / 'work' / 'eresult.json').read_text(encoding='utf-8'))
        p.logs = []
        p.handlers = {
            p.frame['inner']: lambda *a: 10.0,
            ids['logic.Upgrades.checkAddUpgrade']: lambda *a: names.index(add),
            ids['ent.Faction.getCachedResNetProd']: lambda f, i: net,
            ids['ent.Faction.getResource']: lambda f, i: auth_stock if i == 6 else stock,
            ids['haxe.ds.StringMap.get']: lambda m, k: m.get(k),
            ids['haxe.ds.StringMap.set']: lambda m, k, v: m.__setitem__(k, v),
            ids['haxe.ds.$StringMap.__constructor__']: lambda m: None,
        }
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.maps[p.map_ids['acmin']][fac] = 300.0   # the Annex reserve reading: fresh (`acmt`), above the stock unless auth_stock says otherwise
        p.maps[p.map_ids['acmt']][fac] = 100.0
        p.regs.update({0: Obj(s=Obj(upgrades=Obj()), k=kind), 1: fac, 2: None, 3: None})
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p

    def test_the_authority_kind_runs_to_its_end_bound_unbound_and_besieged(self):
        kind = sorted(auth_kinds())[0]
        for kw in ({}, {'stock': 5000.0}, {'auth_stock': 400.0}, {'net': 0.0}, {'add': 'VillageUpgradesLimitReached'},
                   {'siege': True}, {'siege': True, 'auth_stock': 400.0}):
            with self.subTest(**kw):
                self._run(kind, **kw)

    def test_another_kind_runs_to_its_end(self):
        for kind in ('MissileBattery', 'Marketplace', 'Main_Command'):
            for stock in (40.0, 5000.0):
                with self.subTest(kind=kind, stock=stock):
                    self._run(kind, stock=stock)


if __name__ == '__main__':
    unittest.main()
