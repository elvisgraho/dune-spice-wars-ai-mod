"""The suite must not keep every module's boot build alive: a probe build is ~1.1 GB, and 8 kept builds made one
`unittest discover` hold 6-7 GB (2026-12-15). Each test class that builds in setUpClass drops it in tearDownClass."""
import ast
import unittest
from pathlib import Path


class SuiteMemoryTests(unittest.TestCase):
    def test_every_class_level_build_is_released(self):
        missing = []
        for path in sorted(Path(__file__).resolve().parent.glob('test_*.py')):
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(node, ast.ClassDef):
                    methods = {m.name for m in node.body if isinstance(m, ast.FunctionDef)}
                    if 'setUpClass' in methods and 'tearDownClass' not in methods:
                        missing.append(f'{path.name}:{node.lineno} {node.name}')
        self.assertEqual(missing, [], 'add a tearDownClass that sets the class-level build to None')


if __name__ == '__main__':
    unittest.main()
