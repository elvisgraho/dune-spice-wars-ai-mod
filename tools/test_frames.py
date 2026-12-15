"""Stack frames of the emitted functions (bcheck.frame_bytes): the game quits natively when one gets too large.

AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import unittest

from bcheck import FRAME_BUDGET, frame_bytes
from campaign_probe import Probe


class FrameTests(unittest.TestCase):
    def test_every_emitted_function_fits_the_frame_budget(self):
        # TRAP_LOG's first handlers took ~15 registers each: the function with 1324 traps reached 528 KB and the game
        # quit at the first AI frame (2026-12-16)
        p = Probe.shared()
        built = [f for f in p.code.functions if f.findex.value in p.built]
        self.assertTrue(built)
        over = {p.names[f.findex.value]: frame_bytes(f) for f in built if frame_bytes(f) > FRAME_BUDGET}
        self.assertEqual(over, {})



if __name__ == '__main__':
    unittest.main()
