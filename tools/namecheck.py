"""Names a file uses that nothing defines: ruff's F405 hits (name "may be undefined, or defined from star imports")
resolved against what the file's star imports export. Prints only names that resolve nowhere (file:line), exit 1
if any. Exports are computed statically from source with `ast`: nothing is imported, so no data file or boot is
needed and import cycles or import-time errors cannot matter (runs in agent worktrees, ~1 s).

Export rule per module: a literal `__all__` list/tuple wins; otherwise every top-level bound name (def, class,
assignments, imports, also inside top-level if/try/with/for) plus the exports of its own star imports. Names starting
with `_` are dropped, except when the module has a non-literal `__all__` or a module `__getattr__` (rules.common,
rules.bkcamp.shared pattern): those export every name not starting with `__`, as their runtime `__all__` does.
Modules resolve to files under tools/ (tools/ is the import root; relative imports and the checked file's own folder
too). A star import whose module is no file there (stdlib, site package such as crashlink) has UNKNOWN exports: the
file's names are then reported as resolved rather than guessed.

    python tools/namecheck.py [files or folders...]      (default: tools/rules)
"""
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent


def _find(parts, roots):
    for root in roots:
        base = root.joinpath(*parts)
        for cand in (base.with_suffix('.py'), base / '__init__.py'):
            if parts and cand.is_file():
                return cand.resolve()
    return None


def _star_source(path, node):
    """File a star import reads (None: not a file under tools/ or the importer's folder)."""
    mod = node.module.split('.') if node.module else []
    if node.level:
        base = path.parent
        for _ in range(node.level - 1):
            base = base.parent
        return _find(mod, [base])
    return _find(mod, [TOOLS, path.parent])


def _targets(node, out):
    out.update(n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))


def _bound(stmts, out):
    """Names bound at module level (descending into if/try/with/for/while, not into def/class bodies)."""
    for st in stmts:
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(st.name)
        elif isinstance(st, (ast.Import, ast.ImportFrom)):
            out.update((a.asname or a.name.split('.')[0]) for a in st.names if a.name != '*')
        elif isinstance(st, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            for t in (st.targets if isinstance(st, ast.Assign) else [st.target]):
                _targets(t, out)
        else:
            if isinstance(st, (ast.For, ast.AsyncFor)):
                _targets(st.target, out)
            for it in getattr(st, 'items', []):  # with
                if it.optional_vars is not None:
                    _targets(it.optional_vars, out)
            for field in ('body', 'orelse', 'finalbody'):
                _bound(getattr(st, field, []), out)
            for h in getattr(st, 'handlers', []):
                _bound(h.body, out)


def _literal_all(tree):
    """(found, names): the module's `__all__` when every assignment to it is a literal list/tuple of strings."""
    found, names = False, []
    for st in tree.body:
        if isinstance(st, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            tg = st.targets if isinstance(st, ast.Assign) else [st.target]
            if any(isinstance(t, ast.Name) and t.id == '__all__' for t in tg):
                v = st.value
                if isinstance(v, (ast.List, ast.Tuple)) and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in v.elts):
                    names = ([] if isinstance(st, ast.Assign) else names) + [e.value for e in v.elts]
                    found = True
                else:
                    return None
    return names if found else False


def module_exports(path, seen=None):
    """(names, unknown): what `from <module at path> import *` binds, and whether some star import was unresolvable."""
    seen = set() if seen is None else seen
    path = Path(path).resolve()
    if path in seen:
        return set(), False
    seen.add(path)
    tree = ast.parse(path.read_text(encoding='utf-8'))
    lit = _literal_all(tree)
    if lit is not None and lit is not False:
        return set(lit), False
    names, unknown = set(), False
    _bound(tree.body, names)
    for st in tree.body:
        if isinstance(st, ast.ImportFrom) and any(a.name == '*' for a in st.names):
            src = _star_source(path, st)
            if src is None:
                unknown = True
            else:
                sub, u = module_exports(src, seen)
                names |= sub
                unknown |= u
    lazy = lit is None or any(isinstance(st, ast.FunctionDef) and st.name == '__getattr__' for st in tree.body)
    keep = (lambda n: not n.startswith('__')) if lazy else (lambda n: not n.startswith('_'))
    return {n for n in names if keep(n)}, unknown


def star_exports(path):
    """(names, unknown) over the file's `from X import *` lines (what Python itself would bind)."""
    path = Path(path).resolve()
    names, unknown = set(), False
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.ImportFrom) and any(a.name == '*' for a in node.names):
            src = _star_source(path, node)
            if src is None:
                unknown = True
            else:
                sub, u = module_exports(src)
                names |= sub
                unknown |= u
    return names, unknown


def check(files):
    """[(file, line, name)] for every F405 name no star import of that file exports."""
    out = subprocess.run(['ruff', 'check', '--select', 'F405', '--output-format', 'json', '--no-cache',
                          *map(str, files)], capture_output=True, text=True, encoding='utf-8')
    if out.returncode not in (0, 1):
        raise SystemExit(f'ruff failed: {out.stderr.strip()}')
    hits = json.loads(out.stdout or '[]')
    exports, bad = {}, set()
    for h in hits:
        m = re.search(r'`([^`]+)` may be undefined', h['message'])
        f = h['filename']
        if f not in exports:
            exports[f] = star_exports(f)
        names, unknown = exports[f]
        if m and not unknown and m.group(1) not in names:
            bad.add((f, h['location']['row'], m.group(1)))
    return sorted(bad)


def main(argv):
    args = [Path(a) for a in argv] or [TOOLS / 'rules']
    bad = check(args)
    for f, row, name in bad:
        print(f'{f}:{row}: undefined name {name}')
    print(f'namecheck: {len(bad)} unresolved name(s)')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
