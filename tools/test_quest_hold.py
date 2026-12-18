"""Quest hold (rules/questhold.py): the wrapper on the `Subquest.complete` call in `AIQuests.checkQuests` runs to its end for a
subquest that takes Spice and one that does not, with the tax covered and not. Which quest is held, and the Spice it keeps, are
judged in a live match (`qhold` rows)."""
import unittest

from campaign_probe import Obj, Probe


class QuestHold(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def run_wrapper(self, conds, stock, cost, net=2.0, rem=300.0, now=1000.0):
        """(the stop label, vanilla ran, rows) for a subquest with the data conditions `conds`."""
        called = []
        cm = Obj()
        fac = Obj(kind='Atreides')
        sq = Obj(inf=Obj(conditions=conds))
        p = self.p.setup('build_quest_hold')
        frame = p.frame
        p.logs = []
        p.regs.update({0: sq, 1: True})
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now)))
        by_name = {'logic.faction.Subquest.get_owner': lambda s: fac,
                   'ent.Faction.get_contractManager': lambda f: cm,
                   'ent.Faction.getCurrentContractCost': lambda f: cost,
                   'ent.Faction.getResource': lambda f, k: stock,
                   'ent.Faction.getCachedResNetProd': lambda f, k: net,
                   'logic.faction.Contracts.getNextContractDate': lambda c: now + rem}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[frame['fn'].findex.value] = lambda *a: called.append(a)  # vanilla Subquest.complete
        end = p.run(0, {'r', 'h'})
        return end, bool(called), [r for r in p.logs if r.get('e') == 'qhold']

    def test_runs_to_its_end_for_every_case(self):
        spice = [Obj(target=Obj(resource='Spice'), vals=[Obj(val=100)])]
        other = [Obj(target=Obj(resource='Intel'), vals=[Obj(val=100)])]
        for name, conds, stock, cost, rem in (('spice, short', spice, 300, 700, 300.0), ('spice, covered', spice, 900, 700, 300.0),
                                              ('no spice', other, 300, 700, 300.0), ('no conditions', [], 300, 700, 300.0),
                                              ('spice, tax due', spice, 405, 365, -0.5), ('spice, tax due, covered', spice, 900, 365, 0.0)):
            with self.subTest(case=name):
                end, ran, _rows = self.run_wrapper(conds, stock, cost, rem=rem)
                self.assertIn(end, {'r', 'h'})
                self.assertEqual(end == 'r', ran)


if __name__ == '__main__':
    unittest.main()
