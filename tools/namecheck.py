"""Names a file uses that nothing defines: ruff's F405 hits (name "may be undefined, or defined from star imports")
resolved against what the file's star imports really export. Prints only names that resolve nowhere (file:line), exit 1
if any. Imports the star-imported source modules (rules.common, rules.thresholds ...): no boot load, takes seconds.

    python tools/namecheck.py [files or folders...]      (default: tools/rules)
"""
import ast
import importlib
import json
import re
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent


def _module_of(path, node):
    """Absolute dotted name of a star import's source module (relative imports resolved against `path`)."""
    if not node.level:
        return node.module
    pkg = list(path.resolve().relative_to(TOOLS).with_suffix('').parts)[:-1]  # the file's package (also for __init__)
    pkg = pkg[:len(pkg) - (node.level - 1)]
    return '.'.join(pkg + ([node.module] if node.module else []))


def star_exports(path):
    """Set of names the file's `from X import *` lines export (what Python itself would bind)."""
    names = set()
    for node in ast.walk(ast.parse(Path(path).read_text(encoding='utf-8'))):
        if isinstance(node, ast.ImportFrom) and any(a.name == '*' for a in node.names):
            sys.path.insert(0, str(Path(path).resolve().parent))  # sibling modules (scratch files)
            mod = importlib.import_module(_module_of(Path(path), node))
            exp = getattr(mod, '__all__', None)
            names |= set(exp) if exp is not None else {n for n in vars(mod) if not n.startswith('_')}
    return names


def check(files):
    """[(file, line, name)] for every F405 name no star import of that file exports."""
    sys.path.insert(0, str(TOOLS))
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
        if m and m.group(1) not in exports[f]:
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
