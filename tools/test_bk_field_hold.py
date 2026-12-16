"""BK_FIELD_HOLD (thresholds.py; rules/bkcamp/raze.py field target): the default build (switch off) emits none of the hold,
and the build with it on emits the hold's section. Smoke only: which field army is held, how far out and how long in the
fog is judged in a live raze match (razecheck "Field hysteresis"), not here. AIMOD_TEST_BOOT picks the boot."""
import contextlib
import copy
import unittest
from unittest.mock import patch

from campaign_probe import Probe

_ON = {}


@contextlib.contextmanager
def hold_on():
    with patch('rules.bkcamp.raze.BK_FIELD_HOLD', True):
        yield


def probe(on):
    if not on:
        return Probe.shared()
    if 'p' not in _ON:
        _ON['p'] = Probe(build=hold_on)
    return copy.copy(_ON['p'])


def tearDownModule():
    _ON.clear()


class FieldHold(unittest.TestCase):
    def test_switch_off_emits_none_of_it(self):
        off, on = probe(False), probe(True)
        self.assertNotIn('ft_hold', off.frames['_emit_raze']['fb'].labels)
        self.assertIn('ft_hold', on.frames['_emit_raze']['fb'].labels)


if __name__ == '__main__':
    unittest.main()
