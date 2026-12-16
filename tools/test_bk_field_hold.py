"""BK_FIELD_HOLD (thresholds.py; rules/bkcamp/raze.py field target): the default build (switch off) emits none of the hold,
and the build with it on emits the hold's section. Smoke only: which field army is held, how far out and how long in the
fog is judged in a live raze match (razecheck "Field hysteresis"), not here. AIMOD_TEST_BOOT picks the boot."""
import unittest

from campaign_probe import Probe


def probe(on):
    return Probe.all_on() if on else Probe.shared()


class FieldHold(unittest.TestCase):
    def test_switch_off_emits_none_of_it(self):
        off, on = probe(False), probe(True)
        self.assertNotIn('ft_hold', off.frames['_emit_raze']['fb'].labels)
        self.assertIn('ft_hold', on.frames['_emit_raze']['fb'].labels)


if __name__ == '__main__':
    unittest.main()
