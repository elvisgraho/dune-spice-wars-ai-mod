"""The Solari carry wrappers (rules/solcarry.py) run to their end over plain fixtures, with a stock above and below 0, a net above and
below 0, and armies held by an order or free: `sol-recruit` (the compareGoals wrapper of checkCommandPoint / buyUnit) and
`sol-balance` (the debt disband in checkResources). Plumbing only: whether a recruit is refused or an army goes, and at which
carry, is judged in live matches (rows `solgate`, `soldis`), not here."""
import unittest

from campaign_probe import Obj, Probe
from rules.thresholds import ACTION


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


class SolCarryRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def _ids(self, p):
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)
        return ids

    def _clock(self, p):
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))

    def _recruit(self, key='CommandPoint', net=-50.0, stock=-500.0, vanilla=-1):
        p = self.p.setup('build_sol_recruit')
        ids = self._ids(p)
        p.logs = []
        p.handlers = {
            ids['logic.ai.ResourceManager.compareGoals']: lambda *a: vanilla,
            ids['ent.Faction.getCachedResNetProd']: lambda f, i: net,
            ids['ent.Faction.getResource']: lambda f, i: stock,
        }
        self._clock(p)
        p.regs.update({0: Obj(controller=Obj(owner=Obj(kind='Smugglers'))), 1: key, 2: None, 3: None, 4: None, 5: None, 6: None, 7: None})
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p

    def test_recruit_runs_in_debt_and_in_credit(self):
        for kw in ({}, {'net': 40.0, 'stock': 2000.0}, {'net': -50.0, 'stock': 2000.0}, {'vanilla': 1}, {'vanilla': 0},
                   {'key': 'Solari'}, {'key': None}):
            with self.subTest(**kw):
                self._recruit(**kw)

    def _balance(self, net=-60.0, stock=-500.0, ordered=False, armies=3):
        p = self.p.setup('build_sol_balance')
        ids = self._ids(p)
        ups = {}
        army_list = []
        for n in range(armies):
            a = Obj(power=1000.0 * (n + 1))
            ups[a] = {13: 5.0, 1: 10.0}
            army_list.append(a)
        orders = Arr([Obj(phase=ACTION, units=Arr(army_list[:1]))] if ordered else [])
        fac = Obj(kind='Smugglers', armies=Obj(array=Arr(army_list)), aiController=Obj(aiOrders=Obj(orders=orders)))
        gone = []
        p.logs = []
        p.handlers = {
            ids['ent.Faction.getCachedResNetProd']: lambda f, i: net,
            ids['ent.Faction.getResource']: lambda f, i: stock,
            ids['ent.Entity.getUpkeep']: lambda a, i, nul: ups[a][i],
            ids['hl.types.ArrayObj.remove']: lambda arr, x: arr.remove(x),
            ids['ent.Unit.disband']: lambda a: gone.append(a) or 1,  # EReason Success (index 1): sol-balance credits only a Success
            ids['logic.ai.ResourceManager.checkManpower']: lambda rm: None,
        }
        self._clock(p)
        p.regs.update({0: Obj(controller=Obj(owner=fac))})
        self.assertEqual(p.run(0, {'orig'}), 'orig')
        return p

    def test_balance_runs_with_and_without_a_debt(self):
        for kw in ({}, {'ordered': True}, {'stock': 500.0}, {'net': 30.0}, {'armies': 0}, {'armies': 1, 'ordered': True}):
            with self.subTest(**kw):
                self._balance(**kw)

    def _buy(self, result=1, upkeep=6.0, row=True, kind='S_Trooper'):
        p = self.p.setup('build_sol_buy')
        ids = self._ids(p)
        p.logs = []
        fac = Obj(kind='Smugglers')
        p.handlers = {
            ids['ent.Structure.recruit']: lambda *a: result,   # EReason index: 1 = Success
            ids['ent.Entity.get_owner']: lambda s: fac,
            ids['haxe.ds.StringMap.get']: lambda m, k: Obj() if row else None,
            ids['ent.Faction.getUnitResUpkeep']: lambda f, u, i: upkeep,
            ids['ent.Faction.getCachedResNetProd']: lambda f, i: 10.0,
        }
        self._clock(p)
        p.maps[p.frame['cx'].global_of('$Data')] = Obj(unit=Obj(byId=Obj()))
        p.regs.update({0: Obj(), 1: kind, 2: None, 3: None, 4: None, 5: None, 6: None, 7: None, 8: None, 9: None, 10: None})
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p

    def test_buy_runs_on_a_success_a_refusal_and_a_missing_row(self):
        for kw in ({}, {'result': 0}, {'row': False}, {'upkeep': 0.0}, {'kind': None}):
            with self.subTest(**kw):
                self._buy(**kw)


if __name__ == '__main__':
    unittest.main()
