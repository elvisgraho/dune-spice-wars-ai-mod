"""Fast-testing levers (docs/strategy/FAST-TESTING.md): scenario `speed`, `noRender3d`, match.ps1 arguments.
Breakage only (README "What offline tests may check"): a key left off changes nothing, a bad value is refused, the
boot patch finds its calls on this boot. No match, no boot file is written."""
import os
import unittest
from pathlib import Path

import boot
import mod

BOOT = os.environ.get('AIMOD_TEST_BOOT', 'hlboot.dat')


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


class RenderKey(unittest.TestCase):
    def test_off_adds_no_patch(self):
        self.assertEqual(mod.testbed_patch_ids(scenario()), mod.TESTBED_BOOT_PATCHES)
        self.assertEqual(mod.testbed_patch_ids(scenario(noRender3d=False)), mod.TESTBED_BOOT_PATCHES)
        self.assertEqual(mod.testbed_patch_ids(scenario(noRender3d=True)), mod.TESTBED_BOOT_PATCHES + ['no-render3d'])

    def test_non_bool_refused(self):
        for bad in (1, 'true', None):
            with self.assertRaises(SystemExit, msg=repr(bad)):
                mod.check_fast_keys(scenario(noRender3d=bad))

    def test_patch_skips_both_world_renders(self):
        code = boot.load(Path(mod.BACKUP) / BOOT)
        before = len(boot._render3d_calls(code)[1])
        self.assertEqual(before, 2)
        boot._no_render3d(code)
        f, left = boot._render3d_calls(code)
        self.assertEqual(left, [])
        self.assertTrue(any(op.op == 'Call2' for op in f.ops))  # s2d.render and the rest of the function stay


if __name__ == '__main__':
    unittest.main()
