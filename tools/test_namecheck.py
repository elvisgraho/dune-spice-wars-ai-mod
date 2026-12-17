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
        sys.modules.pop('lib', None)  # each case writes its own lib.py
        with tempfile.TemporaryDirectory() as d:
            for name, text in files.items():
                (Path(d) / name).write_text(text, encoding='utf-8')
            return namecheck.check([Path(d) / 'use.py'])

    def test_export_after_hand_all_is_reported(self):  # the NameError class: a def placed after __all__
        bad = self._run({'lib.py': "def a(): pass\n__all__ = [n for n in dir() if not n.startswith('__')]\ndef late(): pass\n",
                         'use.py': "from lib import *\na()\nlate()\n"})
        self.assertEqual([n for _, _, n in bad], ['late'])

    def test_leftover_name_is_reported(self):  # a renamed parameter still used in the body
        bad = self._run({'lib.py': "def helper(): pass\n",
                         'use.py': "from lib import *\ndef f(x):\n    return helper() + u\n"})
        self.assertEqual([n for _, _, n in bad], ['u'])

    def test_resolved_names_are_quiet(self):
        self.assertEqual(self._run({'lib.py': "def helper(): pass\n", 'use.py': "from lib import *\nhelper()\n"}), [])

    def test_rules_common_exports_every_name(self):  # rules.common's lazy __all__ covers names defined anywhere in it
        import rules.common as c
        self.assertTrue({'_ratio', '_fcache_int', 'B', 'FB'} <= set(c.__all__))

    def test_tree_is_clean(self):
        self.assertEqual(subprocess.run([sys.executable, str(TOOLS / 'namecheck.py')], capture_output=True).returncode, 0)


if __name__ == '__main__':
    unittest.main()
