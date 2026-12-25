"""Order-linked forecast attribution (AI-IMPROVEMENT-PLAN §2): offline reader and schema checks.

Tests:
1. scorecard._live_liberate distinguishes linked, unlinked, and historic unverified place-only rows,
   keeps absent forecast (None) distinct from zero (0), and reports sfca and sdmg counts.
2. logschema types aid / cid as int and accepts None and 0.
"""
import unittest

import logschema
import scorecard


class ForecastLinkReaderContract(unittest.TestCase):
    def test_scorecard_counts_linked_unlinked_historic_and_absent_vs_zero(self):
        ev = {
            'sfc': [{'f': 'Fremen', 'aid': 1, 'tgt': {'id': 11, 'k': 'Village'}, 'pc': 0, 'g': 100.0}],
            'sfca': [{'f': 'Fremen', 'aid': 2, 'tgt': {'id': 11, 'k': 'Village'}, 'g': 102.0}],
            'end': [],
            'wfail': [],
            'sdmg': [{'f': 'Fremen', 'oid': 75457, 'aid': 1, 'dt': 6.0, 'why': 'tgt', 'g': 256.0}],
            'sact': [
                # Order-linked row with real forecast (fo/ft non-zero).
                {'f': 'Fremen', 'oid': 75457, 'aid': 1, 'lk': True, 'sa': 'Liberate',
                 'M': 500.0, 'H': 400.0, 'fo': 600.0, 'ft': 400.0, 'g': 250.0},
                # Order-linked row with legitimate zero forecast.
                {'f': 'Fremen', 'oid': 75458, 'aid': 3, 'lk': True, 'sa': 'Liberate',
                 'M': 500.0, 'H': 400.0, 'fo': 0.0, 'ft': 0.0, 'g': 260.0},
                # Unlinked row with absent forecast (None, never counted as 0).
                {'f': 'Atreides', 'oid': 75459, 'aid': None, 'lk': False, 'sa': 'Liberate',
                 'M': 500.0, 'H': 400.0, 'fo': None, 'ft': None, 'g': 270.0},
                # Historic pre-§2 place-only row (no lk / oid).
                {'f': 'Harkonnen', 'sa': 'Liberate',
                 'M': 500.0, 'H': 400.0, 'fo': 300.0, 'ft': 200.0, 'g': 280.0},
            ],
        }
        text = '\n'.join(scorecard._live_liberate(ev))
        self.assertIn('sfca 1', text)
        self.assertIn('sdmg 1', text)
        self.assertIn('linked 2, unlinked 1, historic unverified (place-only) 1', text)
        self.assertIn('sact Liberate [unverified] 1', text)
        # Linked fo/M includes real 0.0 (0/500 = 0.0) and 600/500 = 1.2, NOT absent None.
        self.assertIn('sact Liberate 2: fo/M', text)

    def test_logschema_key_tags_for_aid_and_cid(self):
        self.assertEqual(logschema.KEY_TAGS['aid'], 'int')
        self.assertEqual(logschema.KEY_TAGS['cid'], 'int')
        self.assertTrue(logschema._fits(None, 'int'))
        self.assertTrue(logschema._fits(0, 'int'))
        self.assertTrue(logschema._fits(12, 'int'))
        self.assertFalse(logschema._fits(12.5, 'int'))


if __name__ == '__main__':
    unittest.main()
