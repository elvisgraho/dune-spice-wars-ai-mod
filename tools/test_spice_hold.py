"""Spice exchange hold (docs/AI-POLICY.md "Trade", rules/trade.py `build_spice_hold`): the section runs after vanilla's
`checkSpiceExchange`. Invariants only: vanilla always runs, a ratio it sets is above the one it found and at most 1, a stock that
covers the tax sets nothing. Which ratio, and when production cannot reach the tax, is judged in a live match."""
import unittest

from campaign_probe import Obj, Probe

VANILLA = 'logic.ai.ResourceManager.checkSpiceExchange'


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


class SpiceHold(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def run_wrapper(self, ratio, stock, cost, prod, rem=300.0, now=1000.0):
        """(vanilla ran, ratios set, rows) for a faction with the given contract state."""
        called, sets = [], []
        cm = Obj(tradeRatio=ratio)
        fac = Obj(kind='Harkonnen')
        p = self.p.setup('build_spice_hold')
        frame = p.frame
        p.logs = []
        p.regs.update({0: Obj(controller=Obj(owner=fac), storedSpiceMultiplier=1.1)})
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now, factions=Arr([]))))
        by_name = {'ent.Faction.get_contractManager': lambda f: cm,
                   'ent.Faction.getCurrentContractCost': lambda f: cost,
                   'ent.Faction.getResource': lambda f, k: stock,
                   'ent.Faction.getCachedResProd': lambda f, k: prod,
                   'logic.faction.Contracts.getNextContractDate': lambda c: now + rem,
                   'logic.faction.Contracts.setTradeRatio': lambda c, v: sets.append(v),
                   VANILLA: lambda *a: called.append(a)}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        self.assertEqual(p.run(0, {'r'}), 'r')
        return bool(called), sets, [r for r in p.logs if r.get('e') == 'spxhold']

    def test_the_ratio_is_only_ever_raised_and_stays_within_one(self):
        for stock, prod in ((300, 15.0), (300, 90.0), (500, 0.0), (700, 30.0)):
            with self.subTest(stock=stock, prod=prod):
                ran, sets, rows = self.run_wrapper(0.2, stock, 750, prod)
                self.assertTrue(ran)
                self.assertTrue(all(0.2 < v <= 1.0 for v in sets))
                self.assertEqual(len(rows), len(sets))

    def test_a_stock_that_covers_the_tax_leaves_vanillas_ratio(self):
        ran, sets, rows = self.run_wrapper(0.0, 900, 750, prod=100.0)
        self.assertTrue(ran)
        self.assertEqual((sets, rows), ([], []))
