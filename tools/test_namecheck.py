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

    def test_tree_is_clean(self):
        self.assertEqual(subprocess.run([sys.executable, str(TOOLS / 'namecheck.py')], capture_output=True).returncode, 0)


if __name__ == '__main__':
    unittest.main()
