"""The peaceful annex start row `pstart` (rules/pannex.py `_build_start_row`; docs/LOG-CONTRACT.md "Peaceful annex start row"):
the build declares one exact shape and a row of it reads back valid. Emission and contract only."""
import unittest

import logschema
from campaign_probe import Probe

FIELDS = {'f', 'tgt', 'au', 'inf', 'cost', 'ic', 'days'}


class PeacefulStartRow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = Probe.shared().log_schema

    @classmethod
    def tearDownClass(cls):
        cls.schema = None  # one build is ~1.1 GB

    def test_the_build_declares_one_exact_shape(self):
        variants = self.schema.get('pstart', [])
        self.assertEqual(len(variants), 1)
        self.assertTrue(variants[0]['exact'])
        self.assertEqual(set(variants[0]['fields']), FIELDS)

    def test_a_row_of_that_shape_reads_back_valid(self):
        village = {'id': 777, 'k': 'Village', 'o': None, 'p': 'Marnit', 'x': 1.5, 'y': 2.5}
        row = {'e': 'pstart', 'f': 'Atreides', 'tgt': village, 'au': 222, 'inf': 281, 'cost': 194, 'ic': 40, 'days': 5,
               't': 1.5, 'g': 2.5}
        self.assertEqual(logschema.check(row, self.schema), [])


if __name__ == '__main__':
    unittest.main()
