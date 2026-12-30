"""namecheck resolves F405 names against real star-import exports (plain tool test: no boot, no emitted code)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import namecheck  # noqa: E402


class NameCheck(unittest.TestCase):
    def _run(self, files):
        with tempfile.TemporaryDirectory() as d:
            for name, text in files.items():
                (Path(d) / name).write_text(text, encoding='utf-8')
            return namecheck.check([Path(d) / 'use.py'])

    def test_name_missing_from_literal_all_is_reported(self):
        bad = self._run({'lib.py': "def a(): pass\ndef late(): pass\n__all__ = ['a']\n",
                         'use.py': "from lib import *\na()\nlate()\n"})
        self.assertEqual([n for _, _, n in bad], ['late'])

    def test_leftover_name_is_reported(self):  # a renamed parameter still used in the body
        bad = self._run({'lib.py': "def helper(): pass\n",
                         'use.py': "from lib import *\ndef f(x):\n    return helper() + u\n"})
        self.assertEqual([n for _, _, n in bad], ['u'])

    def test_resolved_names_are_quiet(self):
        self.assertEqual(self._run({'lib.py': "def helper(): pass\n", 'use.py': "from lib import *\nhelper()\n"}), [])

    def test_module_failing_at_import_is_still_resolved(self):  # nothing is imported
        lib = "raise RuntimeError('needs data')\ndef helper(): pass\n"
        self.assertEqual(self._run({'lib.py': lib, 'use.py': "from lib import *\nhelper()\n"}), [])
        bad = self._run({'lib.py': lib, 'use.py': "from lib import *\nmissing()\n"})
        self.assertEqual([n for _, _, n in bad], ['missing'])

    def test_binding_forms_and_nested_star_and_cycle(self):
        lib = ("from inner import *\nimport os.path\nimport numpy as np\nX, (Y, Z) = 1, (2, 3)\n"
               "try:\n    import tomllib\nexcept ImportError:\n    tomllib = None\nclass K: pass\n_private = 1\n")
        inner = "from lib import *\ndef deep(): pass\n"  # lib <-> inner cycle
        use = "from lib import *\nos, np, X, Y, Z, tomllib, K, deep\n_private\n"
        bad = self._run({'lib.py': lib, 'inner.py': inner, 'use.py': use})
        self.assertEqual([n for _, _, n in bad], ['_private'])

    def test_lazy_all_exports_underscore_names(self):  # module __getattr__('__all__') / non-literal __all__ pattern
        lib = "_h = 1\ndef __getattr__(name):\n    return [n for n in globals() if not n.startswith('__')]\n"
        self.assertEqual(self._run({'lib.py': lib, 'use.py': "from lib import *\n_h\n"}), [])
        lib2 = "_h = 1\n__all__ = [n for n in dir() if not n.startswith('__')]\n"
        self.assertEqual(self._run({'lib.py': lib2, 'use.py': "from lib import *\n_h\n"}), [])

    def test_unknown_module_resolves_names(self):  # stdlib / site package: exports unknown, so nothing is reported
        self.assertEqual(self._run({'use.py': "from os.path import *\nanything()\n"}), [])

    def _shadowed(self, files):
        with tempfile.TemporaryDirectory() as d:
            for name, text in files.items():
                (Path(d) / name).write_text(text, encoding='utf-8')
            return [(a, b, n) for _, a, b, n in namecheck.shadowed([Path(d) / 'use.py'])]

    def test_star_import_replacing_explicit_import_is_reported(self):  # goals.py: ACTION tuple replaced by an int
        files = {'spec.py': "ACTION = ('a', 'b')\n", 'common.py': "ACTION = 5\n",
                 'use.py': "from spec import ACTION\nfrom common import *\nfor k in ACTION: pass\n"}
        self.assertEqual(self._shadowed(files), [(1, 2, 'ACTION')])

    def test_shadowing_needs_a_read_after_the_star(self):
        files = {'spec.py': "ACTION = 1\n", 'common.py': "ACTION = 5\n",
                 'use.py': "from spec import ACTION\nACTION\nfrom common import *\n"}
        self.assertEqual(self._shadowed(files), [])

    def test_same_object_reexported_and_explicit_after_star_are_quiet(self):
        files = {'spec.py': "def f(): pass\nG = 1\n", 'common.py': "from spec import f\nG = 2\n",
                 'use.py': "from spec import f\nfrom common import *\nfrom spec import G\nf(); G\n"}
        self.assertEqual(self._shadowed(files), [])

    def _rebound(self, text):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'use.py').write_text(text, encoding='utf-8')
            return [(a, b, n) for _, a, b, n, _ in namecheck.reg_rebinds([Path(d) / 'use.py'])]

    def test_register_name_rebound_by_for_target_and_read_after_is_reported(self):  # rules/raid.py cf4f37e: k became 2
        src = ("def build(fb, cx):\n    k, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))\n    for k in range(3):\n"
               "        fb.op('Mov', dst=j, src=k)\n    fb.op('Incr', dst=k)\n")
        self.assertEqual(self._rebound(src), [(3, 2, 'k')])

    def test_registers_from_a_generator_unpack_count(self):  # build_raid: i, j, k, idx, ph = (fb.reg(..) for _ in range(5))
        src = ("def build(fb, cx):\n    i, k = (fb.reg(cx.t('i32')) for _ in range(2))\n    for k in range(3):\n"
               "        pass\n    use(k)\n")
        self.assertEqual(self._rebound(src), [(3, 2, 'k')])

    def test_register_name_rebound_by_with_and_plain_assignment_is_reported(self):
        self.assertEqual(self._rebound("def f(fb, b):\n    r = b.call('x')\n    with g() as r:\n        pass\n    use(r)\n"),
                         [(3, 2, 'r')])
        self.assertEqual(self._rebound("def f(fb):\n    r = fb.reg(1)\n    r = 0\n    use(r)\n"), [(3, 2, 'r')])

    def test_register_rebinding_is_quiet_when_not_a_clash(self):
        quiet = ["def f(fb):\n    k = fb.reg(1)\n    for k in range(3):\n        use(k)\n",  # spent name, never read after
                 "def f(fb, b):\n    r = fb.reg(1)\n    r = b.call('x')\n    use(r)\n",  # still a register
                 "def f(fb):\n    r = fb.reg(1)\n    r = helper(r)\n    use(r)\n",  # unknown call: may return a register
                 "def f(fb):\n    for k in range(3):\n        pass\n    k = fb.reg(1)\n    use(k)\n",  # int first, register later
                 "def f(fb):\n    k = fb.reg(1)\n    def g():\n        for k in range(3):\n            pass\n    use(k)\n",
                 "def f(fb):\n    k = fb.reg(1)\n    n = [k for k in range(3)]\n    use(k)\n"]
        for q in quiet:
            self.assertEqual(self._rebound(q), [], q)

    def test_live_register_rebound_to_another_kind_of_register_and_read_after_is_reported(self):
        # rules/heal/retreat.py 3818240: nnn, nbp, nsn = (fb.reg(f64) ..), then nsn = b.field(nsa, 'length'), nsn read after
        src = ("def build(fb, b, cx):\n    nnn, nsn = (fb.reg(cx.t('f64')) for _ in range(2))\n"
               "    fb.op('Mov', dst=nsn, src=nnn)\n    nsn = b.field(nsa, 'length')\n    fb.op('Add', dst=nnn, a=nnn, b=nsn)\n")
        self.assertEqual(self._rebound(src), [(4, 2, 'nsn')])
        helper = "def build(fb, b, cx):\n    k = _f(fb, cx)\n    use(k)\n    k = b.call('x')\n    use(k)\n"
        self.assertEqual(self._rebound(helper), [(4, 2, 'k')])

    def test_register_rebound_to_the_same_kind_of_register_is_quiet(self):
        for q in ["def f(fb, cx):\n    k = fb.reg(cx.t('i32'))\n    use(k)\n    k = fb.reg(cx.t('i32'))\n    use(k)\n",
                  "def f(fb, b):\n    v = b.call('m.get', 1)\n    use(v)\n    v = b.call('m.get', 2)\n    use(v)\n",
                  "def f(fb, cx):\n    if c:\n        u = fb.reg(cx.t('dyn'))\n    else:\n        u = b.call('x')\n    use(u)\n"]:
            self.assertEqual(self._rebound(q), [], q)

    def test_reg_rebind_marker_silences_that_line_only(self):
        src = ("def f(fb, b):\n    r = b.call('a')\n    use(r)\n    r = fb.reg(1)  # reg-rebind: second build\n    use(r)\n"
               "    use(r)\n    r = b.call('c')\n    use(r)\n")
        self.assertEqual(self._rebound(src), [(7, 2, 'r')])

    def test_map_issues_catches_throttle_collision_reserved_prefix_and_mixed_flat_nested(self):
        with tempfile.TemporaryDirectory() as d:
            p1 = Path(d) / 'a.py'
            p2 = Path(d) / 'b.py'
            p1.write_text(
                "def f(fb, b, cx, fac, x):\n"
                "    _global_map(fb, b, cx, 'bcgo')\n"
                "    _global_map(fb, b, cx, 'thr:bad')\n"
                "    _fac_map(fb, b, cx, 'nested', fac)\n",
                encoding='utf-8',
            )
            p2.write_text(
                "def g(fb, b, cx, fac, x):\n"
                "    _throttle(fb, b, cx, 'bcgo', x, 30, 'end')\n"
                "    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'nested'), fb.dyn(fac), fb.dyn(x))\n",
                encoding='utf-8',
            )
            issues = namecheck.map_issues([p1, p2])
            msgs = [m for _, _, m in issues]
            self.assertEqual(len(msgs), 3, msgs)
            self.assertTrue(any("reserved 'thr:'" in m for m in msgs), msgs)
            self.assertTrue(any("throttle key 'bcgo' collides" in m for m in msgs), msgs)
            self.assertTrue(any("mixed flat/nested" in m for m in msgs), msgs)

    def test_map_issues_catches_duplicate_state_constants_and_raw_canonical_literals(self):
        with tempfile.TemporaryDirectory() as d:
            p_reg = Path(d) / 'state_registry.py'
            p_v = Path(d) / 'victory_state.py'
            p_t = Path(d) / 'trade_state.py'
            p_use = Path(d) / 'use.py'
            p_reg.write_text("CANONICAL_KEYS = {'bkl': 'bkstate.LEADER'}\n", encoding='utf-8')
            p_v.write_text("LEADER = 'bkl'\nDUP_KEY = 'same'\n", encoding='utf-8')
            p_t.write_text("OTHER_KEY = 'same'\n", encoding='utf-8')
            p_use.write_text(
                "ALIAS_A = 'dbres'\n"
                "ALIAS_B = 'dbres'\n"
                "def f(fb, b, cx):\n"
                "    _global_map(fb, b, cx, 'bkl')\n"
                "    _global_map(fb, b, cx, ALIAS_A)\n",
                encoding='utf-8',
            )
            issues = namecheck.map_issues([p_reg, p_v, p_t, p_use])
            msgs = [m for _, _, m in issues]
            self.assertEqual(len(msgs), 3, msgs)
            self.assertTrue(any("OTHER_KEY = 'same'" in m for m in msgs), msgs)
            self.assertTrue(any("ALIAS_B = 'dbres'" in m for m in msgs), msgs)
            self.assertTrue(any("raw map key 'bkl' duplicates canonical constant" in m for m in msgs), msgs)

    def test_tree_is_clean(self):
        self.assertEqual(subprocess.run([sys.executable, str(TOOLS / 'namecheck.py')], capture_output=True).returncode, 0)


if __name__ == '__main__':
    unittest.main()
