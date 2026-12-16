"""Research steering data (rules/research.py): the chain tables read from the data resolve and end in Siege
Incentives. The wrapper itself is built by bcheck / every boot build; no AI choice is tested here."""
import unittest

from rules.research import GOAL, chains


class ResearchChains(unittest.TestCase):
    def test_chains_resolve(self):
        table, gain = chains()
        self.assertGreater(gain, 1.0)
        self.assertTrue(table)
        for fac, chain in table.items():
            self.assertEqual(chain[-1][0], GOAL, fac)
            self.assertTrue(all(g > 1.0 for _, g in chain), fac)


if __name__ == '__main__':
    unittest.main()
