"""BK_BREACH_KEEP (thresholds.py; rules/ops.py `build_ops_keep`): Spying.regularUpdate's cancel-after-15-days sweep skips
a held Defense Breaches. Smoke only: with the switch on the build finds the sweep's one filter closure and points it at
a new wrapper, and the default build (switch off) emits none of it. Whether the Breaches is then held until cast and cast
near the go is judged in a live match (`ophold` keeps MDefenseSabotage past ~490 g, `opcast` MDefenseSabotage follows a go).
AIMOD_TEST_BOOT picks the boot."""
import contextlib
import copy
import unittest
from unittest.mock import patch

from campaign_probe import Probe

WANTED = Probe.WANTED | {'build_ops_keep'}
_ON = {}


@contextlib.contextmanager
def keep_on():
    with patch('rules.ops.BK_BREACH_KEEP', True):
        yield


def probe(on):
    if 'p' not in _ON:
        _ON['p'] = Probe(wanted=WANTED, build=keep_on)
        _ON['off'] = Probe(wanted=WANTED)
    return copy.copy(_ON['p' if on else 'off'])


def tearDownModule():
    _ON.clear()


class BreachKeep(unittest.TestCase):
    def test_filter_closure_is_replaced_only_with_the_switch(self):
        self.assertNotIn('build_ops_keep', probe(False).frames)
        frame = probe(True).frames['build_ops_keep']
        self.assertEqual(frame['site'].df['fun'].value, frame['w'])
        self.assertNotEqual(frame['w'], frame['orig'].findex.value)


if __name__ == '__main__':
    unittest.main()
