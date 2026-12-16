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

    def _trapfb(self, body):
        """An FB with one try_() around body(fb), plain handler (no trap_hook), then Ret."""
        fb = self._fb()
        fb.cx = SimpleNamespace(t=lambda name: name)
        old, FB.trap_hook = FB.trap_hook, None
        try:
            tok = fb.try_()
            body(fb)
            fb.end_try(tok)
        finally:
            FB.trap_hook = old
        fb.op('Ret', ret=0)
        return fb

    def test_forwards_exempts_a_wrapped_original_and_an_appended_callee_only(self):
        fb = self._fb()
        fb.op('Call2', dst=2, fun=7, arg0=0, arg1=1)   # the original
        fb.op('Call2', dst=2, fun=8, arg0=0, arg1=1)   # another vanilla function
        fb.op('Call2', dst=2, fun=9, arg0=0, arg1=1)   # an appended function (followed and checked on its own)
        o = fb.ops
        self.assertTrue(bcheck._forwards(o[0], {7}, {9}))
        self.assertFalse(bcheck._forwards(o[1], {7}, {9}))
        self.assertTrue(bcheck._forwards(o[2], {7}, {9}))

    def test_leaks_ignore_a_log_row_built_on_a_fresh_object_but_not_a_field_read(self):
        fb = self._fb()
        fb.op('New', dst=1)
        fb.op('String', dst=2, ptr=0)
        fb.op('DynSet', obj=1, field=0, src=2)   # on our own New object: cannot throw
        fb.op('DynSet', obj=0, field=0, src=2)   # on a parameter: can be null
        fb.op('Field', dst=3, obj=0, field=0)
        fb.op('GetGlobal', dst=5, **{'global': 0})  # a global slot read cannot throw
        f = self._resolve(fb)
        self.assertEqual(bcheck._leaks(f, set(), set()), [3, 4])

    def test_guarded_covers_the_try_body_but_not_the_ops_after_it(self):
        fb = self._trapfb(lambda f: f.op('Call1', dst=1, fun=3, arg0=0))
        f = self._resolve(fb)
        names = [f.ops[i].op for i in sorted(bcheck._guarded(f))]
        self.assertIn('Call1', names)
        self.assertNotIn('Ret', names)

    def test_dead_trap_flags_a_try_over_ops_that_cannot_throw(self):
        for body, n in ((lambda f: f.op('Mov', dst=1, src=0), 1), (lambda f: f.op('Call1', dst=1, fun=3, arg0=0), 0)):
            f = self._resolve(self._trapfb(body))
            f.findex = SimpleNamespace(value=1)
            code = SimpleNamespace(functions=[f])
            self.assertEqual(len(bcheck.dead_traps(code, 0, 1, {})), n)


if __name__ == '__main__':
    unittest.main()
