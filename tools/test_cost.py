"""rules/cost.py: the `mod log` cost-row summary reader (`logfeedback.cost_summary`). Pure-Python offline check."""
import unittest

import aireport
import logdata
import logfeedback

ROW = ('AIMOD {e : cost, k : 2, a : [{s : tick, us : %d, n : %d},{s : log, us : %d, n : 5}], t : %s, g : %s}')


class CostSummary(unittest.TestCase):
    def rows(self, specs):
        lines = [ROW % spec for spec in specs]
        return logdata.prepare(aireport.parse_lines(lines), None)

    def test_sections_are_summed_over_the_rows_with_their_share_of_the_real_time(self):
        rows = self.rows([(0, 0, 0, '10.0', '60'), (4000, 10, 1000, '20.0', '120'), (6000, 20, 1000, '30.0', '180')])
        # the checked-by-contract rows only: without a schema `cost` is unknown, so mark them valid for the summary
        for r in rows:
            r['_validation_errors'] = []
        s = logfeedback.cost_summary(rows)
        self.assertEqual(s['rows'], 3)
        self.assertEqual((s['real_s'], s['game_s']), (20.0, 120.0))
        top = s['sections'][0]
        self.assertEqual((top['section'], top['ms'], top['calls']), ('tick', 10.0, 30.0))
        self.assertAlmostEqual(top['share'], 10.0 / 1000 / 20.0)
        self.assertAlmostEqual(top['late_share'], 6.0 / 1000 / 10.0)
        text = '\n'.join(logfeedback.format_cost(s))
        self.assertIn('tick', text)

    def test_no_row_no_summary(self):
        self.assertIsNone(logfeedback.cost_summary([]))
        self.assertEqual(logfeedback.format_cost(None), [])


if __name__ == '__main__':
    unittest.main()
