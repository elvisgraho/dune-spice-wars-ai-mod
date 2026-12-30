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
    def test_build_metadata_only_describes_functions_in_this_build(self):
        p = Probe.shared()
        emitted = {f.findex.value for f in p.code.functions[p.n0:p.n1]}
        self.assertEqual(p.built.keys() - emitted, set())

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
        fb.op('StaticClosure', dst=3, fun=7)
        fb.op('CallClosure', dst=2, fun=3, args=[0, 1])  # vgate passes through to the original
        fb.op('CallClosure', dst=2, fun=7, args=[])  # register 7 is not function 7
        fb.op('StaticClosure', dst=3, fun=8)
        fb.op('CallClosure', dst=2, fun=3, args=[])  # unrelated vanilla function
        f = self._resolve(fb)
        self.assertEqual(list(bcheck._static_calls(f)), [(0, 7), (1, 8), (2, 9), (4, 7), (7, 8)])
        self.assertEqual(bcheck._leaks(f, {7}, {9}), [1, 5, 7])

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

    def test_chain_sums_the_frames_of_nested_appended_functions(self):
        # every frame fits FRAME_BUDGET, the path through them does not: a wrapper holds its frame while its inner one runs
        def fn(i, regs, *calls):
            fb = self._fb()
            for t in calls:
                fb.op('Call1', dst=0, fun=t, arg0=0)
            return SimpleNamespace(findex=SimpleNamespace(value=i), regs=[0] * regs, ops=fb.ops)
        big = bcheck.CHAIN_BUDGET // 8 // 2 + 1          # registers: a little over half the budget
        code = SimpleNamespace(functions=[fn(1, big, 2), fn(2, big, 3), fn(3, 10), fn(4, big)])   # 1 > 2 > 3 over, 4 alone fits
        issues = bcheck.chain_issues(code, 0, 4, {})
        self.assertEqual(len(issues), 1)
        self.assertTrue(issues[0].startswith('chain '), issues[0])
        self.assertIn('f@1', issues[0])
        self.assertNotIn('f@4', issues[0])
        code.functions[0] = fn(1, big)                    # the same two frames with no call between them: fits
        self.assertEqual(bcheck.chain_issues(code, 0, 4, {}), [])

    def test_budget_warnings_fire_above_warn_threshold_without_failing(self):
        def fn(i, regs, *calls):
            fb = self._fb()
            for t in calls:
                fb.op('Call1', dst=0, fun=t, arg0=0)
            return SimpleNamespace(findex=SimpleNamespace(value=i), regs=[0] * regs, ops=fb.ops)
        warn_frame = bcheck.FRAME_WARN // 8 + 1           # > 112 KB, <= 128 KB
        half_chain = bcheck.CHAIN_WARN // 8 // 2 + 1      # 2x > 140 KB, <= 160 KB
        code = SimpleNamespace(functions=[fn(1, warn_frame), fn(2, half_chain, 3), fn(3, half_chain)])
        self.assertEqual(bcheck.chain_issues(code, 0, 3, {}), [])
        warns = bcheck.budget_warnings(code, 0, 3, {})
        self.assertEqual(len(warns), 2, warns)
        self.assertTrue(any('FRAME_WARN' in w and 'f@1' in w for w in warns), warns)
        self.assertTrue(any('CHAIN_WARN' in w and 'f@2' in w for w in warns), warns)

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

    def test_enum_rule_flags_a_make_enum_with_the_wrong_argument_count_or_kind(self):
        """The JIT crashes D4X.exe at load on a MakeEnum whose argument count is not the construct's (2026-12-17)."""
        named = lambda n: SimpleNamespace(resolve=lambda code: n)  # noqa: E731
        con = lambda n, *ps: SimpleNamespace(name=named(n), params=[SimpleNamespace(value=p) for p in ps])  # noqa: E731
        enum = SimpleNamespace(kind=SimpleNamespace(value=18), definition=SimpleNamespace(
            name=named('EReason'), constructs=[con('Success'), con('Refused', 1), con('Pair', 1, 2)]))
        T = [enum, SimpleNamespace(kind=SimpleNamespace(value=11)), SimpleNamespace(kind=SimpleNamespace(value=3))]
        cls = lambda t: {11: 'ptr', 3: 'i3'}.get(T[t].kind.value, 'enum')  # noqa: E731
        R = [0, 1, 2]  # r0 enum, r1 String, r2 i32

        def issue(construct, args, name='MakeEnum', **kw):
            fb = self._fb()
            fb.op(name, dst=0, construct=construct, **({'args': args} if name == 'MakeEnum' else {}), **kw)
            return bcheck._enum_issue(None, SimpleNamespace(ops=fb.ops), 0, R, T, cls)

        self.assertIsNone(issue(0, []))
        self.assertIsNone(issue(1, [1]))
        self.assertIsNone(issue(2, [1, 2]))
        self.assertIn('gets 0 args, the construct has 1', issue(1, []))   # the dipobs crash
        self.assertIn('Success gets 1 args, the construct has 0', issue(0, [1]))
        self.assertIn('arg kind mismatch', issue(1, [2]))
        self.assertIn('out of range', issue(3, []))
        self.assertIn('field 1 but it has 1 parameters', issue(1, None, 'EnumField', value=0, field=1))

    def _argtype_world(self, op_src_reg):
        """Types: 0 dynobj, 1 Dyn, 2 Virtual[prodGoal, stockGoal], 3 i32, 4 fun(Virtual) -> i32, 5 class Base,
        6 class Sub extends Base, 7 fun(Base) -> i32. Registers r0 dynobj, r1 Dyn, r2 Virtual, r3 Sub, r4 Base, r5 i32.
        Returns the findings of one `Call1 r5 = callee(r<op_src_reg>)`."""
        named = lambda n: SimpleNamespace(resolve=lambda code: n)  # noqa: E731
        ty = lambda k, **d: SimpleNamespace(kind=SimpleNamespace(value=k), definition=SimpleNamespace(**d))  # noqa: E731
        idx = lambda v: SimpleNamespace(value=v)  # noqa: E731
        fld = lambda n: SimpleNamespace(name=named(n), type=idx(3))  # noqa: E731
        T = [ty(16), ty(9), ty(15, fields=[fld('prodGoal'), fld('stockGoal')]), ty(3),
             ty(10, args=[idx(2)], ret=idx(3)), ty(11, name=named('Base'), super=idx(-1), protos=[]),
             ty(11, name=named('Sub'), super=idx(5), protos=[]), ty(10, args=[idx(5)], ret=idx(3))]
        cls = lambda t: 'i3' if T[t].kind.value == 3 else 'ptr'  # noqa: E731
        callee = SimpleNamespace(findex=idx(9), type=idx(4))
        fb = self._fb()
        fb.op('Call1', dst=5, fun=9, arg0=op_src_reg)
        f = SimpleNamespace(ops=fb.ops, regs=[idx(t) for t in (0, 1, 2, 6, 5, 3)])
        return bcheck.call_arg_issues(None, T, f, {9: callee}, cls), T, cls

    def test_argtype_flags_a_dynobj_or_dyn_register_in_a_virtual_parameter_but_not_after_to_virtual(self):
        """compareGoals took a bare dynobj in its Virtual[prodGoal, stockGoal] parameter: the callee's SetField
        faulted on every pass (2026-12-17). The correct form is ToVirtual first, then the call with the Virtual."""
        for reg in (0, 1):  # the dynobj, and the dynobj Mov'd to a Dyn register (inject.FB.dyn)
            found, _, _ = self._argtype_world(reg)
            self.assertEqual(len(found), 1)
            self.assertIn('arg 0', found[0][1])
            self.assertIn('parameter virtual{prodGoal, stockGoal}', found[0][1])
            self.assertIn('ToVirtual', found[0][1])
        self.assertEqual(self._argtype_world(2)[0], [])   # r2 = ToVirtual(r0), the fixed emit

    def test_argtype_accepts_an_upcast_and_flags_a_downcast_or_bare_bytes_in_dyn(self):
        _, T, cls = self._argtype_world(2)
        code = None
        self.assertIsNone(bcheck.arg_type_issue(code, T, 6, 5, cls))        # Sub into a Base parameter
        self.assertIsNotNone(bcheck.arg_type_issue(code, T, 5, 6, cls))     # Base into a Sub parameter
        self.assertIsNone(bcheck.arg_type_issue(code, T, 5, 1, cls))        # an obj into Dyn
        self.assertIsNone(bcheck.arg_type_issue(code, T, 1, 5, cls))        # Dyn into a class: not judged
        bytes_t = SimpleNamespace(kind=SimpleNamespace(value=8), definition=None)
        T.append(bytes_t)
        self.assertIn('ToDyn', bcheck.arg_type_issue(code, T, len(T) - 1, 1, cls))

    def test_optimize_and_compact_maps_labels_on_removed_ops_and_end_without_keyerror(self):
        code = SimpleNamespace(ints=[SimpleNamespace(value=42)], floats=[], strings=SimpleNamespace(value=[]))
        cx = SimpleNamespace(
            code=code,
            objs={},
            funcs={},
            _alloc_fid=-1,
            t=lambda name: {'i32': 1, 'f64': 2, 'bytes': 3, 'String': 4, 'haxe.ds.ObjectMap': 5}[name],
            fn=lambda name: (_ for _ in ()).throw(KeyError(name)),
            i32=lambda v: 0,
        )
        fb = FB(cx, [], 1)
        r0, r1, r2 = fb.reg(1), fb.reg(1), fb.reg(1)
        fb.op('Int', dst=r0, ptr=0)   # op 0: hoisted & removed
        fb.labels['on_removed'] = 1
        fb.op('Int', dst=r1, ptr=0)   # op 1: CSE duplicate & removed
        fb.op('Add', dst=r2, a=r0, b=r1)  # op 2: survives
        fb.op('Ret', ret=r2)              # op 3: survives
        fb.labels['at_end'] = len(fb.ops)
        fb._optimize_and_compact()
        self.assertEqual(fb.ops[fb.labels['on_removed']].op, 'Add')
        self.assertEqual(fb.labels['at_end'], len(fb.ops))


if __name__ == '__main__':
    unittest.main()
