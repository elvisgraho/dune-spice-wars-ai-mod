"""Held Defense Breaches (rules/ops.py `build_ops_keep`): Spying.regularUpdate's cancel-after-15-days sweep skips
a held Defense Breaches. Smoke only: the build finds the sweep's one filter closure and points it at
a new wrapper. Whether the Breaches is then held until cast and cast
near the go is judged in a live match (`ophold` keeps MDefenseSabotage past ~490 g, `opcast` MDefenseSabotage follows a go).
AIMOD_TEST_BOOT picks the boot."""
import unittest

from campaign_probe import Probe


class BreachKeep(unittest.TestCase):
    def test_filter_closure_is_replaced(self):
        frame = Probe.shared().frames['build_ops_keep']
        self.assertEqual(frame['site'].df['fun'].value, frame['w'])
        self.assertNotEqual(frame['w'], frame['orig'].findex.value)


if __name__ == '__main__':
    unittest.main()
