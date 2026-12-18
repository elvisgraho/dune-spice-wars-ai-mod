"""The resource need (rules/need.py, read through econ's `_res_value`) runs to its end inside the task-value helper (rules/value.py
`aimod_sval`, from its price block on): with no record, a fresh record of a waiting pick's shortfall, a stale one, a rich and a poor
stock. Plumbing only: which value a resource gets, and what a Plascrete Factory scores, are judged in live matches (rows `esteer`
why `value`, `rwait`), not here."""
import unittest

from campaign_probe import Obj, Probe


class NeedRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def _run(self, stock, net, shortfall=None, noted=90.0):
        fac = Obj(kind='Atreides')
        p = self.p.setup('build_sval')
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)
        p.logs = []
        p.handlers = {
            ids['ent.Faction.getCachedResNetProd']: lambda f, i: net,
            ids['ent.Faction.getResource']: lambda f, i: stock,
            ids['haxe.ds.StringMap.get']: lambda m, k: m.get(k),
            ids['haxe.ds.StringMap.set']: lambda m, k, v: m.__setitem__(k, v),
            ids['haxe.ds.$StringMap.__constructor__']: lambda m: None,
            ids['ent.Entity.get_zone']: lambda s: None,
            ids['ent.Entity.get_owner']: lambda s: None,
        }
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        if shortfall is not None:
            p.maps[p.map_ids['rvs']] = {fac: {'Plascrete': 13.0}}
            p.maps[p.map_ids['rvt']] = {fac: {'Plascrete': noted}}
            p.maps[p.map_ids['rvq']] = {fac: {'Plascrete': shortfall}}
        p.regs.update({0: fac, 1: Obj(upgrades=None)})
        self.assertEqual(p.run('nomb', {'end'}), 'end')

    def test_the_prices_run_to_their_end(self):
        for stock, net, shortfall, noted in ((32.0, 70.0, None, 90.0), (32.0, 70.0, 468.0, 90.0), (32.0, 70.0, 468.0, 0.0),
                                             (24000.0, -199.0, None, 90.0), (24000.0, -199.0, 468.0, 90.0), (0.0, 0.0, 468.0, 90.0),
                                             (500.0, 5.0, 0.0, 90.0)):
            with self.subTest(stock=stock, net=net, shortfall=shortfall, noted=noted):
                self._run(stock, net, shortfall, noted)


if __name__ == '__main__':
    unittest.main()
