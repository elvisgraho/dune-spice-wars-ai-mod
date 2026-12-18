"""Smoke test of the `astall` section (rules/annex/stall.py): over a plain fixture the tick pass runs to its end without a trap,
whatever the stock and the age of the stall, and a cancelled order writes one well-formed `astall` row. Which stalls are
cancelled, and after how long, is the rule's choice (judged live: the `astall` rows against `sfire` `od` / `pr`)."""
import unittest

from campaign_probe import Obj, Probe
from rules.thresholds import ACTION, ASTALL_T

MILITARY = 1


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


class AstallRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe(wanted=Probe.WANTED | {'build_astall'})

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def test_stalled_annex_pass_runs_and_logs_one_row(self):
        p = self.p
        game = p.frames['build_astall']['cx'].global_of('$Game')
        by_name = {n: f for f, n in p.names.items()}
        fac = Obj(kind='Smugglers')
        for stock, started in ((100.0, 0.0), (900.0, 0.0), (100.0, 95.0)):  # unpayable and old, payable (idle test), unpayable and new
            with self.subTest(stock=stock, started=started):
                siege = Obj(occupationAction=None)
                village = Obj(owner=Obj(kind='Atreides'), siege=siege)
                order = Obj({'type': MILITARY, 'phase': ACTION, 'siegeAction': 'Annex', 'target': village, '__uid': 7,
                             'units': Arr()})
                fac['aiController'] = Obj(aiOrders=Obj(orders=Arr([order])))
                called = []
                p.setup('build_astall')
                p.logs = []
                p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=Arr([order])))), 1: 1.0})
                p.maps[game] = Obj(inst=Obj(state=Obj(time=100.0)))
                p.maps[p.map_ids['astall0']][order] = started
                p.handlers = {by_name['logic.ai.AIOrder.getTarget']: lambda o: village,
                              by_name['ent.Faction.getResource']: lambda f, i: stock,
                              by_name['ent.comp.SiegeComponent.getOccupationActionCost']:
                                  lambda sg, k, a, f: Arr([Obj(qty=300.0)]),
                              by_name['ent.comp.SiegeComponent.getOccupierFaction']: lambda sg: None,
                              by_name['ent.comp.SiegeComponent.hasActiveMilitia']: lambda sg: False,
                              by_name['logic.ai.AIOrder.stop']: lambda *a: called.append(a)}
                self.assertIn(p.run(0, {'end'}), {'end'})
                rows = [r for r in p.logs if r.get('e') == 'astall']
                self.assertLessEqual(len(rows), 1)
                self.assertEqual(len(rows), len(called))
                for r in rows:
                    self.assertIn(r['why'], ('price', 'idle'))
                    self.assertGreaterEqual(r['age'], ASTALL_T)


if __name__ == '__main__':
    unittest.main()
