"""bcheck's downcast rule and B.as_a: a SafeCast to another class throws, so `cast, then JNull` never skips a wrong
class (micro._resend_pre threw on every structure target until the trap log showed it, 2026-12-16)."""
import types
import unittest

from aware import B
from bcheck import _unguarded_downcast
from campaign_probe import Probe
from inject import FB


def flagged(emit):
    """The SafeCasts bcheck's downcast rule flags in what emit(fb, b) builds (not added to the code)."""
    cx = next(f['cx'] for f in Probe.shared().frames.values() if 'cx' in f)
    fb = FB(cx, [cx.t('ent.Entity')], cx.t('void'))
    emit(fb, B(fb))
    fb.label('no')
    f = types.SimpleNamespace(ops=fb.ops)
    return [_unguarded_downcast(cx.code, f, i, fb.regs, cx.code.types)
            for i, o in enumerate(fb.ops) if o.op == 'SafeCast' and _unguarded_downcast(cx.code, f, i, fb.regs,
                                                                                         cx.code.types)]


class DowncastTests(unittest.TestCase):
    def test_a_cast_then_jnull_on_an_entity_is_flagged(self):
        def emit(fb, b):
            a = b.cast(fb.dyn(0), 'ent.Army')
            fb.op('JNull', reg=a, offset='no')
        self.assertEqual(flagged(emit), [('ent.Entity', 'ent.Army')])

    def test_unrelated_class_safecast_is_flagged_without_jnull(self):
        cx = next(f['cx'] for f in Probe.shared().frames.values() if 'cx' in f)
        fb = FB(cx, [cx.t('ent.Army')], cx.t('void'))
        b = B(fb)
        b.cast(fb.dyn(0), 'ent.Structure')
        f = types.SimpleNamespace(ops=fb.ops)
        found = [_unguarded_downcast(cx.code, f, i, fb.regs, cx.code.types)
                 for i, o in enumerate(fb.ops) if o.op == 'SafeCast' and _unguarded_downcast(cx.code, f, i, fb.regs, cx.code.types)]
        self.assertEqual(found, [('ent.Army', 'ent.Structure')])

    def test_as_a_is_not_flagged_even_with_a_jnull_after_it(self):
        def emit(fb, b):
            a = b.as_a(0, 'ent.Army', 'no')
            fb.op('JNull', reg=a, offset='no')
        self.assertEqual(flagged(emit), [])

    def test_as_a_skips_another_class_and_keeps_its_result_null(self):
        p = Probe.shared()
        cx = next(f['cx'] for f in p.frames.values() if 'cx' in f)
        fb = FB(cx, [cx.t('ent.Entity')], cx.t('void'))
        b = B(fb)
        a = b.as_a(0, 'ent.Army', 'no')
        fb.label('no')
        for idx, field, name in fb.fix:  # the jump offsets FB.build sets, without adding the function to the code
            fb.ops[idx].df[field].value = fb.labels[name] - (idx + 1)
        p.frame, p.fb, p.regs, p.traps = {}, fb, {}, []
        for ent, want in ((dict(_cls='ent.Structure'), None), (dict(_cls='ent.Army'), 'same'), (None, None)):
            with self.subTest(ent=ent):
                p.regs = {0: ent}
                p.run(0, {'no'})
                self.assertIs(p.regs[a], ent if want else None)


if __name__ == '__main__':
    unittest.main()
