"""Spice tax probe (rules/taxprobe.py `build_tax_settle`, docs/LOG-CONTRACT.md `taxat`): the wrapper runs to its end and calls the
original `Contract.nextContract` exactly once with its arguments, whatever the reads give. Nothing is asserted on the row's
numbers or on paid / unpaid."""
import unittest

from campaign_probe import Obj, Probe

VANILLA = 'logic.faction.Contract.nextContract'


class TaxSettle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def run_wrapper(self, passed):
        called = []
        cm = Obj(passedContracts=passed, contract=Obj(payHistory=Obj(array=[True])))
        fac = Obj(kind='Fremen')
        ct = Obj(owner=fac, kind='ImperialTax', currentProdTax=100)
        p = self.p.setup('build_tax_settle')
        p.logs = []
        ref = Obj()
        p.regs.update({0: ct, 1: ref})
        by_name = {'ent.Faction.get_contractManager': lambda f: cm,
                   'ent.Faction.getCurrentContractCost': lambda f: 532.0,
                   'ent.Faction.getResource': lambda f, k: 597.0,
                   'ent.Faction.hasResource': lambda f, k, a: True,
                   'ent.Object.getAtbVal': lambda o, k, r, f: 1.0,
                   'logic.faction.Contract.getTotalCost': lambda c: 532,
                   'logic.faction.Contract.getBaseAmount': lambda c: 80,
                   'logic.faction.Contract.getCostMultiplier': lambda c: 1.0,
                   'String.lastIndexOf': lambda s, sub, start: s.rfind(sub),
                   VANILLA: lambda *a: called.append(a)}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        self.assertEqual(p.run(0, {'r'}), 'r')
        return called, ct, ref

    def test_the_original_runs_once_with_its_arguments(self):
        for passed in (0, 2):
            with self.subTest(passed=passed):
                called, ct, ref = self.run_wrapper(passed)
                self.assertEqual(len(called), 1)
                self.assertIs(called[0][0], ct)
                self.assertIs(called[0][1], ref)


if __name__ == '__main__':
    unittest.main()
