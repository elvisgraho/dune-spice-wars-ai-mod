"""Undefined global names in star-importing modules (ruff ignores F405 there, so lint cannot see them).

For every module under tools/rules/ and every tools/*.py that does `from x import *`, import the module and check each
global-scope name load inside its functions, lambdas, comprehensions and class bodies (Python's symtable decides what is
local, parameter, closure or class-level). The name must be in the module's globals (star imports included), in
builtins, or assigned through `global` somewhere in the module. A load inside the body of a `try` whose handler catches
NameError is a deliberate guard and is skipped. No boot is built (strike.py once used an undefined `b`, found only by
a build)."""
import ast
import builtins
import importlib
import symtable
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp,
          ast.GeneratorExp, ast.ClassDef)
IMPLICIT = {'__class__', '__file__', '__name__', '__doc__', '__package__', '__spec__', '__loader__', '__builtins__'}


def star_importing(path):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    return any(isinstance(n, ast.ImportFrom) and any(a.name == '*' for a in n.names) for n in ast.walk(tree))


def targets():
    """(module name, path) of every module the check covers."""
    out = []
    for p in sorted((TOOLS / 'rules').rglob('*.py')):
        rel = p.relative_to(TOOLS).with_suffix('')
        parts = rel.parts[:-1] if rel.name == '__init__' else rel.parts
        out.append(('.'.join(parts), p))
    out += [(p.stem, p) for p in sorted(TOOLS.glob('*.py')) if not p.name.startswith('test_') and star_importing(p)]
    return out


def catches_name_error(h):
    if h.type is None:
        return False
    types = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
    return any(isinstance(t, ast.Name) and t.id == 'NameError' for t in types)


def guarded_lines(tree):
    """Line numbers inside the body of a `try` that has a NameError handler."""
    lines = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Try) and any(catches_name_error(h) for h in n.handlers):
            for s in n.body:
                lines.update(range(s.lineno, s.end_lineno + 1))
    return lines


def global_assigned(tree):
    """Names a function declares `global`: they exist once that function ran, so reading them is not an error."""
    return {name for n in ast.walk(tree) if isinstance(n, ast.Global) for name in n.names}


def tables(t):
    yield t
    for c in t.get_children():
        yield from tables(c)


def undefined(modname, path):
    """[(function, name, line)] for global loads in `path` that the imported module does not define."""
    mod = importlib.import_module(modname)
    src = path.read_text(encoding='utf-8')
    tree = ast.parse(src)
    top = symtable.symtable(src, str(path), 'exec')
    known = set(vars(mod)) | set(vars(builtins)) | IMPLICIT | global_assigned(tree)
    guarded = guarded_lines(tree)
    scope_nodes = [n for n in ast.walk(tree) if isinstance(n, SCOPES)]
    found = []
    for t in tables(top):
        if t is top:
            continue
        for s in t.get_symbols():
            if not s.is_global() or not s.is_referenced() or s.get_name() in known:
                continue
            name = s.get_name()
            nodes = [n for n in scope_nodes if n.lineno == t.get_lineno()]
            loads = sorted({x.lineno for n in nodes for x in ast.walk(n)
                            if isinstance(x, ast.Name) and x.id == name and isinstance(x.ctx, ast.Load)})
            live = [ln for ln in loads if ln not in guarded]
            if loads and not live:
                continue
            for ln in live or [t.get_lineno()]:
                found.append((t.get_name(), name, ln))
    return sorted(set(found), key=lambda r: (r[2], r[0], r[1]))


class UndefinedNameTests(unittest.TestCase):
    def test_no_module_loads_a_name_it_never_defines(self):
        bad = []
        mods = targets()
        self.assertGreater(len(mods), 60, 'module discovery broke')
        for modname, path in mods:
            for fn, name, line in undefined(modname, path):
                bad.append(f'{modname}.{fn}: undefined name {name!r} at {path.name}:{line}')
        self.assertEqual(bad, [], '\n' + '\n'.join(bad))

    def test_the_check_sees_an_undefined_name_and_honors_guards(self):
        import sys
        import tempfile
        src = ('from os.path import *\n'
               'ok = 1\n'
               'def f(a):\n    return [x + a + ok + join for x in range(3)] + [b]\n'
               'def g():\n    try:\n        return zzz\n    except NameError:\n        return 0\n'
               'def h():\n    global later\n    later = 1\n'
               'def i():\n    return later, len, (lambda: nope)()\n'
               'class C:\n    k = 1\n    def m(self):\n        return k\n')
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'zz_names_probe.py'
            p.write_text(src, encoding='utf-8')
            sys.path.insert(0, d)
            try:
                got = undefined('zz_names_probe', p)
            finally:
                sys.path.remove(d)
                sys.modules.pop('zz_names_probe', None)
        self.assertEqual(got, [('f', 'b', 4), ('lambda', 'nope', 14), ('m', 'k', 18)])


if __name__ == '__main__':
    unittest.main()
