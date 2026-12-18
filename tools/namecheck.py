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

Second check (no ruff, pure ast): a name bound explicitly (import, assignment, def, class) and then rebound by a LATER
star import that exports the same name with a different origin, then read afterwards. The star import silently
replaces the author's object (goalspec.ACTION tuple replaced by thresholds.ACTION int). Origin = (defining file, name),
following `from M import n` chains and nested stars; same origin means the same object re-exported, so it is quiet.
Explicit binding after the star is normal Python (the later one wins) and is not flagged.

Third check (pure ast, per function): a name first bound to a register (`fb.reg(...)`, or `b.call/cast/field/const/...`
on the builders `fb` / `b`, or another register name) and later rebound by a `for` target, `with ... as`, `except ... as`,
or an assignment of something that is plainly not a register (literal, arithmetic, `range(...)`, a list ...), and the
name is READ after that statement ends (a loop variable reusing a spent register name, never read again, is quiet; a
read inside the statement's own body is the new value). Rule code
holds registers as ints, so the rebinding silently turns the register into a Python int (rules/raid.py cf4f37e: `for k in
range(3)` over the register `k`; the later `Int`/`Incr` then hit register 2). Assignments from unknown calls or names are
not flagged (a helper may return a register). Nested defs/lambdas/comprehensions are their own scopes.

    python tools/namecheck.py [files or folders...]      (default: tools/rules)
"""
import ast
import functools
import json
import re
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent


@functools.lru_cache(maxsize=None)
def _parse_resolved(path):
    return ast.parse(path.read_text(encoding='utf-8'))


def _parse(path):
    return _parse_resolved(Path(path).resolve())


def _find(parts, roots):
    return _find_cached(tuple(parts), tuple(roots))


@functools.lru_cache(maxsize=None)
def _find_cached(parts, roots):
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


_EXPORTS = {}


def module_exports(path, seen=None):
    """Memoised for top-level calls (a nested call may be cut short by an import cycle)."""
    if seen is None:
        key = Path(path).resolve()
        if key not in _EXPORTS:
            _EXPORTS[key] = _module_exports(path, None)
        return _EXPORTS[key]
    return _module_exports(path, seen)


def _module_exports(path, seen=None):
    """(names, unknown): what `from <module at path> import *` binds, and whether some star import was unresolvable."""
    seen = set() if seen is None else seen
    path = Path(path).resolve()
    if path in seen:
        return set(), False
    seen.add(path)
    tree = _parse(path)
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
                sub, u = _module_exports(src, seen)
                names |= sub
                unknown |= u
    lazy = lit is None or any(isinstance(st, ast.FunctionDef) and st.name == '__getattr__' for st in tree.body)
    keep = (lambda n: not n.startswith('__')) if lazy else (lambda n: not n.startswith('_'))
    return {n for n in names if keep(n)}, unknown


def star_exports(path):
    """(names, unknown) over the file's `from X import *` lines (what Python itself would bind)."""
    path = Path(path).resolve()
    names, unknown = set(), False
    for node in ast.walk(_parse(path)):
        if isinstance(node, ast.ImportFrom) and any(a.name == '*' for a in node.names):
            src = _star_source(path, node)
            if src is None:
                unknown = True
            else:
                sub, u = module_exports(src)
                names |= sub
                unknown |= u
    return names, unknown


def _top_events(stmts, out):
    """(line, kind, payload) for explicit bindings and star imports at module level, in source order."""
    for st in stmts:
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.append((st.lineno, 'def', st.name, None))
        elif isinstance(st, ast.Import):
            for a in st.names:
                out.append((st.lineno, 'import', a.asname or a.name.split('.')[0], a.name if a.asname else a.name.split('.')[0]))
        elif isinstance(st, ast.ImportFrom):
            for a in st.names:
                out.append((st.lineno, 'star' if a.name == '*' else 'from', a.asname or a.name, (st, a.name)))
        elif isinstance(st, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            names = set()
            for t in (st.targets if isinstance(st, ast.Assign) else [st.target]):
                _targets(t, names)
            out.extend((st.lineno, 'assign', n, None) for n in names)
        else:
            names = set()
            if isinstance(st, (ast.For, ast.AsyncFor)):
                _targets(st.target, names)
            for it in getattr(st, 'items', []):
                if it.optional_vars is not None:
                    _targets(it.optional_vars, names)
            out.extend((st.lineno, 'assign', n, None) for n in names)
            for field in ('body', 'orelse', 'finalbody'):
                _top_events(getattr(st, field, []), out)
            for h in getattr(st, 'handlers', []):
                _top_events(h.body, out)


_ORIGINS = {}


def _events(path):
    tree = _parse(path)
    events = []
    _top_events(tree.body, events)
    events.sort(key=lambda e: e[0])
    return events


def _origin_of(path, ev, seen=()):
    """Origin id of an explicit binding event in module `path`."""
    line, kind, name, extra = ev
    if kind == 'from':
        node, orig = extra
        src = _star_source(path, node)
        if src is None:
            return ('ext', ('.' * node.level) + (node.module or ''), orig)
        return origin(src, orig, seen)
    if kind == 'import':
        return ('mod', extra)
    return (str(path), name)


def origin(path, name, seen=()):
    """(defining file, name) of what `from <module at path> import *` binds to `name`: the last binding wins, and
    `from M import n` / nested star chains are followed. Memoised per (module, name); an import cycle falls back
    to the module's own name."""
    path = Path(path).resolve()
    key = (path, name)
    if key in _ORIGINS:
        return _ORIGINS[key]
    if key in seen:
        return (str(path), name)
    seen = (*seen, key)
    res = (str(path), name)
    for ev in reversed(_events(path)):
        if ev[1] == 'star':
            src = _star_source(path, ev[3][0])
            if src is not None and name in module_exports(src)[0]:
                res = origin(src, name, seen)
                break
        elif ev[2] == name:
            res = _origin_of(path, ev, seen)
            break
    _ORIGINS[key] = res
    return res


def shadowed(files):
    """[(file, explicit_line, star_line, name)]: explicit binding overridden by a later star import that exports the
    same name from a different origin, and the name is read after the star import (or in any function)."""
    bad = []
    for f in files:
        path = Path(f).resolve()
        tree = _parse(path)
        cur, loads = {}, None
        for ev in _events(path):
            line, kind, name, extra = ev
            if kind != 'star':
                cur[name] = (line, _origin_of(path, ev, ()))
                continue
            src = _star_source(path, extra[0])
            if src is None:
                continue
            exp, _ = module_exports(src)
            for n in sorted(exp & cur.keys()):
                if origin(src, n) == cur[n][1]:
                    continue
                if loads is None:
                    loads = _loads(tree)
                if any(ln > line or in_fn for ln, in_fn in loads.get(n, ())):
                    bad.append((str(path), cur[n][0], line, n))
                cur.pop(n)  # reported once per binding
    return sorted(set(bad))


def _loads(tree):
    """{name: [(line, inside a function/lambda body)]} for every Load of a Name."""
    out = {}

    def walk(node, in_fn):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, ast.Name) and isinstance(ch.ctx, ast.Load):
                out.setdefault(ch.id, []).append((ch.lineno, in_fn))
            walk(ch, in_fn or isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)))
    walk(tree, False)
    return out


def _py_files(args):
    for a in args:
        a = Path(a)
        yield from (sorted(a.rglob('*.py')) if a.is_dir() else [a])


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


REG_CALLS = {'reg', 'call', 'cast', 'field', 'const', 'as_a', 'new', 'getdyn', 'dyn', 'tmp'}
REG_BUILDERS = {'fb', 'b', 'B'}
NOT_REG_CALLS = {'range', 'len', 'int', 'float', 'str', 'list', 'dict', 'set', 'tuple', 'sum', 'min', 'max', 'abs',
                 'enumerate', 'zip', 'sorted', 'reversed', 'round', 'bool', 'open'}


REG_HELPERS = {'_f', '_i', '_nul', '_arr', '_nan', '_age'}  # rules' own helpers returning a fresh register: helper(fb, ...)


def _is_reg_call(v):
    if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in REG_HELPERS and v.args \
            and isinstance(v.args[0], ast.Name) and v.args[0].id in REG_BUILDERS:
        return True
    return (isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute)
            and (v.func.attr == 'reg' or (v.func.attr in REG_CALLS and isinstance(v.func.value, ast.Name)
                                          and v.func.value.id in REG_BUILDERS)))


def _plainly_not_reg(v, regs):
    """The value of a rebinding that can't be a register (conservative: unknown calls and names are not flagged)."""
    if isinstance(v, ast.IfExp):
        return _plainly_not_reg(v.body, regs) and _plainly_not_reg(v.orelse, regs)
    if isinstance(v, ast.Call):
        return isinstance(v.func, ast.Name) and v.func.id in NOT_REG_CALLS
    if isinstance(v, ast.Name):
        return False
    return isinstance(v, (ast.Constant, ast.BinOp, ast.UnaryOp, ast.Compare, ast.BoolOp, ast.List, ast.Dict, ast.Set,
                          ast.Tuple, ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp, ast.JoinedStr))


def _own_nodes(fn):
    """Nodes of a function's own scope, in source order (not nested defs / lambdas / comprehensions)."""
    out = []

    def walk(n):
        for ch in ast.iter_child_nodes(n):
            out.append(ch)
            if not isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef, ast.ListComp,
                                   ast.DictComp, ast.SetComp, ast.GeneratorExp)):
                walk(ch)
    walk(fn)
    return sorted(out, key=lambda n: (getattr(n, 'lineno', 0), getattr(n, 'col_offset', 0)))


def _pairs(target, value):
    """[(name node, value or None)] for an assignment target; tuple targets pair with a tuple value elementwise."""
    if isinstance(target, ast.Name):
        return [(target, value)]
    if isinstance(target, (ast.Tuple, ast.List)):
        if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts) \
                and not any(isinstance(e, ast.Starred) for e in target.elts + value.elts):
            return [p for t, v in zip(target.elts, value.elts) for p in _pairs(t, v)]
        return [p for t in target.elts for p in _pairs(t, None)]
    return []


def _reg_sig(v):
    """What kind of register a binding makes: fb.reg(T) is its type text, any other builder its method (and first string)."""
    if isinstance(v.func, ast.Name):
        return v.func.id
    a = v.args[0] if v.args else None
    if v.func.attr == 'reg':
        return 'reg:' + (ast.unparse(a) if a is not None else '')
    return v.func.attr + (':' + a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else '')


def _reg_clash(nm, stmt, regs, regend, loads, sigs, sig):
    """A register name bound again to a fresh register: the first binding was read before this statement (so it was
    live) and the name is read after it, so a later read may mean either one (retreat.py nsn: army count, then array
    length). Quiet: no read between the two bindings (branches, a spent name), or the same kind of register both times
    (fb.reg of one type, one builder call): that is the name reused for the next value of the same shape."""
    if nm.id not in regs or regs[nm.id] >= nm.lineno:
        return False
    if sigs.get(nm.id) == sig:
        return False
    first_end = regend[nm.id]
    ls = loads.get(nm.id, ())
    return any(first_end < ln < stmt.lineno for ln in ls) and any(ln > stmt.end_lineno for ln in ls)


# Rebinds of a live register name to another kind of register that were read and judged harmless (2026-12-18): the later
# reads all mean the new binding (loop temporaries reused as scores, one name per separate builder function, branches).
# Keyed by (path under rules/, name), so a new clash on another name, or in a new file, is still reported.
REBIND_REVIEWED = {
    ('annex/valuation.py', 'lz'),
    ('annex/valuation.py', 's2'),
    ('annex/valuation.py', 's3'),
    ('annex/valuation.py', 'tz'),
    ('hegfinish.py', 'v'),
    ('hunt/running.py', 'rv'),
    ('oppress.py', 'res'),
    ('raid.py', 'rr'),
    ('roleplay.py', 'u'),
    ('siege.py', 'ocn'),
    ('siege.py', 'po'),
    ('strat.py', 'pf'),
    ('strat.py', 'res'),
    ('vgate.py', 'cur'),
}


def reg_rebinds(files):
    """[(file, rebind_line, reg_line, name, how)]: a register name rebound to a non-register in the same function."""
    bad = []
    for f in files:
        path = Path(f).resolve()
        for fn in (n for n in ast.walk(_parse(path)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            regs, loads, regend, sigs = {}, {}, {}, {}
            nodes = _own_nodes(fn)
            for n in nodes:
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                    loads.setdefault(n.id, []).append(n.lineno)
            for n in nodes:
                hits = []  # (name node, how)
                if isinstance(n, ast.Assign):
                    for t in n.targets:
                        gen = isinstance(n.value, (ast.GeneratorExp, ast.ListComp)) and _is_reg_call(n.value.elt)
                        for nm, v in (_pairs(t, None) if gen else _pairs(t, n.value)):
                            if gen and isinstance(t, (ast.Tuple, ast.List)) or v is not None and _is_reg_call(v):
                                sg = _reg_sig(n.value.elt if gen else v)
                                if _reg_clash(nm, n, regs, regend, loads, sigs, sg):
                                    bad.append((str(path), nm.lineno, regs[nm.id], nm.id, 'another kind of register'))
                                regs.setdefault(nm.id, nm.lineno)
                                regend.setdefault(nm.id, n.end_lineno)
                                sigs.setdefault(nm.id, sg)
                            elif v is not None and _plainly_not_reg(v, regs):
                                hits.append((nm, 'assigned a non-register', n.end_lineno))
                elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
                    if _is_reg_call(n.value):
                        sg = _reg_sig(n.value)
                        if _reg_clash(n.target, n, regs, regend, loads, sigs, sg):
                            bad.append((str(path), n.target.lineno, regs[n.target.id], n.target.id, 'another kind of register'))
                        regs.setdefault(n.target.id, n.target.lineno)
                        regend.setdefault(n.target.id, n.end_lineno)
                        sigs.setdefault(n.target.id, sg)
                    elif _plainly_not_reg(n.value, regs):
                        hits.append((n.target, 'assigned a non-register', n.end_lineno))
                elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
                    hits.append((n.target, 'augmented (a register is an int index)', n.end_lineno))
                elif isinstance(n, (ast.For, ast.AsyncFor)):
                    hits += [(nm, 'a for target', n.end_lineno) for nm, _ in _pairs(n.target, None)]
                elif isinstance(n, (ast.With, ast.AsyncWith)):
                    hits += [(nm, 'a with target', n.end_lineno) for it in n.items if it.optional_vars is not None
                             for nm, _ in _pairs(it.optional_vars, None)]
                elif isinstance(n, ast.ExceptHandler) and n.name:
                    hits.append((ast.Name(id=n.name, lineno=n.lineno), 'an except target', n.end_lineno))
                for nm, how, end in hits:
                    if nm.id in regs and regs[nm.id] < nm.lineno and any(ln > end for ln in loads.get(nm.id, ())):
                        bad.append((str(path), nm.lineno, regs[nm.id], nm.id, how))
    return sorted(set(bad))


def main(argv):
    args = [Path(a) for a in argv] or [TOOLS / 'rules']
    bad = check(args)
    for f, row, name in bad:
        print(f'{f}:{row}: undefined name {name}')
    shadow = shadowed(_py_files(args))
    for f, eline, sline, name in shadow:
        print(f'{f}:{eline}: {name} bound here is replaced by a star import at line {sline} (different object) and read after it')
    rebound = [h for h in reg_rebinds(_py_files(args))
               if not (h[4] == 'another kind of register'
                       and (Path(h[0]).relative_to(TOOLS / 'rules').as_posix() if TOOLS / 'rules' in Path(h[0]).parents
                            else '', h[3]) in REBIND_REVIEWED)]
    for f, line, rline, name, how in rebound:
        print(f'{f}:{line}: register {name} (bound at line {rline}) is rebound here as {how} and read after it: it is now a Python '
              f'value, so those reads emit the wrong register (rename it)')
    print(f'namecheck: {len(bad)} unresolved name(s), {len(shadow)} shadowed by star import, '
          f'{len(rebound)} register(s) rebound')
    return 1 if bad or shadow or rebound else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
