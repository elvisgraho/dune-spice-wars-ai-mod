"""Task board force budget (rules/board.py `_portfolio`): breakage only. The default build declares the `tpick` row from board.py (log_schema: kind -> variants with their src site). AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import unittest

from campaign_probe import Probe


class BoardPortfolio(unittest.TestCase):
    def test_build_emits_budget_row(self):
        p = Probe.shared()
        self.assertTrue(any('board.py' in v['src'] for v in p.log_schema.get('tpick', [])))


if __name__ == '__main__':
    unittest.main()
