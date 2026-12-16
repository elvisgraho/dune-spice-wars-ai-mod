"""The default build of the suite's boot passes tools/bcheck.py (its kind, trap, downcast, frame, unassigned and
untrapped lint), on the build every other test module shares: no second parse. `bcheck.py` builds the other boot and the
AIMOD_SWITCHES variants, and prints the source line of each finding."""
import os
import unittest

import bcheck
from campaign_probe import Probe


class BcheckTests(unittest.TestCase):
    def test_default_build_has_no_new_lint_issues(self):
        p = Probe.shared()
        issues = bcheck.new_issues(p.code, p.n0, p.n1, p.built)
        self.assertEqual(issues, [], 'accept or fix them: python tools/bcheck.py --boot ' +
                         os.environ.get('AIMOD_TEST_BOOT', 'hlboot.dat'))


if __name__ == '__main__':
    unittest.main()
