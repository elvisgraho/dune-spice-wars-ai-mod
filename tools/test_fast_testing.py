"""Fast-testing levers: scenario `speed`, match.ps1 arguments.
Breakage only (README "What offline tests may check"): a key left off changes nothing, a bad value is refused.
No match, no boot file is written."""
import unittest

import mod


def scenario(**over):
    sc = mod.load_scenario('raze')
    sc.update(over)
    return sc


class SpeedKey(unittest.TestCase):
    def test_default_macros_unchanged(self):
        plain = scenario()
        plain.pop('speed', None)
        self.assertEqual(mod.expand_macros(plain), mod.expand_macros(scenario(speed=4)))
        self.assertIn('speed 4', mod.expand_macros(plain)[mod.MACRO_KEYS['F10']])

    def test_speed_replaces_the_x4_command_only(self):
        slots = mod.expand_macros(scenario(speed=8))
        self.assertEqual(slots[mod.MACRO_KEYS['F10']], ['speed 8'])
        self.assertIn('speed 8', slots[mod.MACRO_KEYS['P']])
        self.assertEqual(slots[mod.MACRO_KEYS['F9']], ['speed 2'])
        self.assertFalse(any('speed 4' in c for slot in slots for c in slot))

    def test_bad_speed_refused(self):
        for bad in (0, 0.5, 21, '8', True, None, [8]):
            with self.assertRaises(SystemExit, msg=repr(bad)):
                mod.check_fast_keys(scenario(speed=bad))

    def test_match_args(self):
        base = mod.match_args(scenario(lateMinutes=1), 10)
        self.assertNotIn('-LateGame', base)
        self.assertEqual(base[base.index('-LateMin') + 1], '1.0')
        fast = mod.match_args(scenario(lateMinutes=1, speed=8), 10)
        self.assertEqual(fast[fast.index('-LateMin') + 1], '0.5')
        self.assertIn('-LateGame', fast)
        self.assertNotIn('-InputMode', fast)
        self.assertEqual(mod.match_args(scenario(), 10, fg=True)[-2:], ['-InputMode', 'fg'])


if __name__ == '__main__':
    unittest.main()
