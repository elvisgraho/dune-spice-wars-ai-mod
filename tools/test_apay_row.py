"""The paid-capture row `apay` (rules/tasks.py `_pay_row`; docs/LOG-CONTRACT.md "Paid capture row"): the build emits it at
its three sites (the refresher's first sight, the fight retreat's stop, drain's cancel) with one declared shape that reads
back valid. Emission and contract only; whether a paid Annex should be held is judged in a live match."""
import unittest

import logschema
from campaign_probe import Probe

FIELDS = {'f', 's', 'sa', 'why', 'pr', 'ref', 'au', 'n'}


class PaidCaptureRow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = Probe.shared().log_schema

    @classmethod
    def tearDownClass(cls):
        cls.schema = None  # one build is ~1.1 GB

    def test_the_build_declares_one_exact_shape(self):
        variants = self.schema.get('apay', [])
        self.assertEqual(len(variants), 1)
        self.assertTrue(variants[0]['exact'])
        self.assertEqual(set(variants[0]['fields']), FIELDS)

    def test_a_row_of_that_shape_reads_back_valid(self):
        village = {'id': 777, 'k': 'Village', 'o': None, 'p': 'Gdak', 'x': 1.5, 'y': 2.5}
        for why in ('paid', 'retreat', 'drain'):
            with self.subTest(why=why):
                row = {'e': 'apay', 'f': 'Harkonnen', 's': village, 'sa': 'Annex', 'why': why, 'pr': 12, 'ref': 229,
                       'au': 89, 'n': 12, 't': 1.5, 'g': 2.5}
                self.assertEqual(logschema.check(row, self.schema), [])


if __name__ == '__main__':
    unittest.main()
