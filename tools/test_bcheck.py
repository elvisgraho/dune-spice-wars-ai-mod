"""The default build of the suite's boot passes tools/bcheck.py (its kind, trap, downcast, frame, unassigned and
untrapped lint), on the build every other test module shares: no second parse. `bcheck.py` builds the other boot and the
AIMOD_SWITCHES variants, and prints the source line of each finding."""
import os
import unittest
from types import SimpleNamespace

import bcheck
from inject import FB
from campaign_probe import Probe


class BcheckTests(unittest.TestCase):
    def test_default_build_has_no_new_lint_issues(self):
        p = Probe.shared()
        issues = bcheck.new_issues(p.code, p.n0, p.n1, p.built)
        self.assertEqual(issues, [], 'accept or fix them: python tools/bcheck.py --boot ' +
                         os.environ.get('AIMOD_TEST_BOOT', 'hlboot.dat'))


    def _fb(self):
        return FB(SimpleNamespace(code=None), [], None)

    @staticmethod
    def _resolve(fb):  # FB.build's offset fix-up, without a code object
        for idx, field, name in fb.fix:
            fb.ops[idx].df[field].value = fb.labels[name] - (idx + 1)
        return SimpleNamespace(ops=fb.ops)

    def test_label_emits_a_label_op_so_a_backward_jump_is_clean(self):
        fb = self._fb()
        fb.label('top')
        fb.op('JAlways', offset='top')
        self.assertEqual(fb.ops[fb.labels['top']].op, 'Label')
        self.assertEqual(bcheck.backward_non_label(self._resolve(fb)), [])

    def test_rule_flags_a_backward_jump_to_a_non_label(self):
        fb = self._fb()
        fb.op('JAlways', offset='x')  # op 0 jumps forward over nothing: target is op 1
        fb.op('JAlways', offset='x')  # op 1 jumps to itself's predecessor
        fb.labels['x'] = 0            # a bare index, as the old label() recorded it
        self.assertEqual(bcheck.backward_non_label(self._resolve(fb)), [(0, 0, 'JAlways'), (1, 0, 'JAlways')])


if __name__ == '__main__':
    unittest.main()
