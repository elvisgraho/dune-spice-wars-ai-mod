"""Offline synthetic tests for tools/benchmetrics.py seed-level aggregation: faction diffs within one map are averaged
before estimating uncertainty across maps, and 4 maps show all 4 differences and stay exploratory."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmetrics  # noqa: E402


class CompareBySeedTests(unittest.TestCase):
    def test_four_maps_show_four_differences_and_are_exploratory(self):
        # 4 seeds x 4 factions = 16 faction pairs, which the old compare() treated as n=16 independent pairs.
        # Aggregated within seed, there are only n_maps=4 observations -> MUST be exploratory with no CI/p verdict.
        units = []
        seed_effects = {10: 1.0, 20: 2.0, 30: -1.0, 40: 0.0}
        for seed, delta in seed_effects.items():
            for f in ('Atreides', 'Harkonnen', 'Smugglers', 'Fremen'):
                units.append({'unit': ('enabled', seed, 0, f), 'seed': seed, 'arm': 'A', 'm': {'villages_end': 5.0}})
                units.append({'unit': ('enabled', seed, 0, f), 'seed': seed, 'arm': 'B', 'm': {'villages_end': 5.0 + delta}})
        rows = benchmetrics.compare_by_seed(units, 'A', 'B', keys=['villages_end'])
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r['n_maps'], 4)
        self.assertEqual(r['n_units'], 16)
        self.assertTrue(r['exploratory'])
        self.assertEqual(r['seed_diffs'], seed_effects)
        self.assertAlmostEqual(r['diff'], 0.5)
        self.assertNotIn('lo', r)
        self.assertNotIn('p', r)
        self.assertIn('exploratory', r['verdict'])
        text = benchmetrics.format_compare_by_seed(rows, 'A', 'B')
        self.assertIn('exploratory (4 maps)', text)
        for s, d in seed_effects.items():
            self.assertIn(f'{s}:{d:+.2f}', text)

    def test_five_plus_maps_compute_ci_and_p_across_maps_not_factions(self):
        # 6 maps with identical per-faction diffs inside each map.
        units = []
        for i, delta in enumerate((1.0, 1.5, 2.0, 1.2, 1.8, 1.4)):
            seed = 100 + i
            for f in ('Atreides', 'Harkonnen', 'Smugglers', 'Fremen'):
                units.append({'unit': ('enabled', seed, 0, f), 'seed': seed, 'arm': 'A', 'm': {'villages_end': 4.0}})
                units.append({'unit': ('enabled', seed, 0, f), 'seed': seed, 'arm': 'B', 'm': {'villages_end': 4.0 + delta}})
        rows = benchmetrics.compare_by_seed(units, 'A', 'B', keys=['villages_end'])
        r = rows[0]
        self.assertEqual(r['n_maps'], 6)
        self.assertEqual(r['n_units'], 24)
        self.assertFalse(r['exploratory'])
        self.assertIn('lo', r)
        self.assertIn('p', r)
        self.assertEqual(r['verdict'], 'B better')
        # Exact sign-flip p for 6 all-positive differences is 2 / 64 = 0.03125 (NOT 2 / 2^24!).
        self.assertAlmostEqual(r['p'], 2 / 64)


if __name__ == '__main__':
    unittest.main()
