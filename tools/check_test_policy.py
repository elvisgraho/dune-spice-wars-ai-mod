"""Enforce the repository Testing Policy over ai-mod/tools/test_*.py (no boot, <1 s).

Policy summary (see CLAUDE.md and ai-mod/README.md):
  1. No new `campaign_probe` tests — only the frozen legacy allowlist may import `campaign_probe`.
  2. No new `rules.*` unit tests — only the frozen contract allowlist may import `rules` / `tools.rules`.
  3. No reading `tools/rules/*.py` source text in tests — only allowlisted legacy/linter files.

Bytecode and section validity across both boots (`hlboot.dat`, `hlbootdx.dat`) is checked by
`tools/bcheck.py` and `tools/namecheck.py`. Live matches (`mod.cmd match`) judge AI play.

Run from ai-mod: .venv\\Scripts\\python.exe tools\\check_test_policy.py
"""
import ast
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent

# Frozen allowlist of existing kept tests that import `campaign_probe`.
# Do NOT add new files here; remove entries when legacy tests are retired.
ALLOWED_PROBE_TESTS = frozenset({
    'test_bcheck.py',
    'test_combatobs.py',
    'test_cost.py',
    'test_downcast.py',
    'test_early_pressure.py',
    'test_emitted_sections_run.py',
    'test_forecast_link.py',
    'test_goals.py',
    'test_llm_p2_voting.py',
    'test_llm_p3_trade.py',
    'test_llm_p4_peace.py',
    'test_log_schema.py',
    'test_microtrace.py',
    'test_offer_cap.py',
    'test_openobs.py',
    'test_optest.py',
    'test_order_trace.py',
    'test_scenario_config.py',
    'test_scope_diagnostics.py',
    'test_steer.py',
    'test_trade.py',
    'test_visibility_separation.py',
    'test_wormtest.py',
})

# Frozen allowlist of existing kept contract tests that import from `rules` / `tools.rules`.
# Do NOT add new files here; `bcheck.py` + `namecheck.py` + live matches verify rules.
ALLOWED_RULE_CONTRACT_TESTS = frozenset({
    'test_capture_eligibility.py',
    'test_combatobs.py',
    'test_early_pressure.py',
    'test_forecast_link.py',
    'test_goals.py',
    'test_llm_p2_voting.py',
    'test_llm_p3_trade.py',
    'test_llm_p4_peace.py',
    'test_offer_cap.py',
    'test_openobs.py',
    'test_optest.py',
    'test_research_steer.py',
    'test_scenario_config.py',
    'test_scope_diagnostics.py',
    'test_visibility_separation.py',
    'test_wormtest.py',
})

# Frozen allowlist of existing files that legitimately scan or read `tools/rules/*.py` source text.
# Do NOT add new files here; never regex/substring-assert rule source or tuning constants in tests.
ALLOWED_RULE_SOURCE_READERS = frozenset({
    'test_early_pressure.py',
    'test_forecast_link.py',
    'test_names.py',
    'test_scope_diagnostics.py',
})

_SUBPROCESS_RULE_IMPORT_RE = re.compile(r'\b(?:import|from)\s+(?:tools\.)?rules\b')
_SUBPROCESS_PROBE_IMPORT_RE = re.compile(r'\b(?:import|from)\s+(?:tools\.)?campaign_probe\b')
_PATH_CTORS = frozenset({'Path', 'PurePath', 'PurePosixPath', 'PureWindowsPath', 'join'})
_PATH_KEEP_METHODS = frozenset({'joinpath', 'with_name', 'with_suffix', 'with_stem', 'resolve', 'absolute'})
_READ_METHODS = frozenset({'read_text', 'read_bytes', 'glob', 'rglob'})
_WRITE_ONLY_MODES = frozenset({'w', 'wb', 'wt', 'x', 'xb', 'xt', 'a', 'ab', 'at'})
_GETSOURCE_NAMES = frozenset({'getsource', 'getsourcelines'})


def _is_probe_mod(name):
    return name == 'campaign_probe' or name.endswith('.campaign_probe')


def _is_rules_mod(name):
    return name in ('rules', 'tools.rules') or name.startswith(('rules.', 'tools.rules.'))


def _str_const(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _is_rules_path_str(text):
    norm = text.replace('\\', '/')
    return 'rules/' in norm or norm.endswith('/rules')


def _call_name(func):
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _open_is_write_only(call):
    mode = None
    if len(call.args) >= 2:
        mode = _str_const(call.args[1])
    for kw in call.keywords:
        if kw.arg == 'mode':
            mode = _str_const(kw.value)
    return mode in _WRITE_ONLY_MODES


def _is_tainted_rules_path(node, tainted):
    if isinstance(node, ast.Name):
        return node.id in tainted
    s = _str_const(node)
    if s is not None:
        return _is_rules_path_str(s)
    if isinstance(node, ast.JoinedStr):
        for val in node.values:
            vs = _str_const(val)
            if vs is not None and _is_rules_path_str(vs):
                return True
            if isinstance(val, ast.FormattedValue) and _is_tainted_rules_path(val.value, tainted):
                return True
        return False
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        if _is_tainted_rules_path(node.left, tainted):
            return True
        rs = _str_const(node.right)
        return rs == 'rules' or (rs is not None and _is_rules_path_str(rs))
    if isinstance(node, ast.Call):
        cname = _call_name(node.func)
        if isinstance(node.func, ast.Attribute) and cname in _PATH_KEEP_METHODS:
            if _is_tainted_rules_path(node.func.value, tainted):
                return True
        if cname in _PATH_CTORS:
            for arg in node.args:
                s_arg = _str_const(arg)
                if s_arg == 'rules' or _is_tainted_rules_path(arg, tainted):
                    return True
        if cname == 'str' and node.args and _is_tainted_rules_path(node.args[0], tainted):
            return True
    return False


def _collect_tainted_vars(tree):
    tainted = set()
    for _ in range(4):
        before = len(tainted)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                if _is_tainted_rules_path(node.value, tainted):
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            tainted.add(target.id)
            elif isinstance(node, ast.AnnAssign):
                if node.value is not None and isinstance(node.target, ast.Name):
                    if _is_tainted_rules_path(node.value, tainted):
                        tainted.add(node.target.id)
            elif isinstance(node, ast.NamedExpr):
                if isinstance(node.target, ast.Name) and _is_tainted_rules_path(node.value, tainted):
                    tainted.add(node.target.id)
            elif isinstance(node, ast.For):
                if isinstance(node.target, ast.Name) and isinstance(node.iter, ast.Call):
                    it = node.iter
                    if isinstance(it.func, ast.Attribute) and it.func.attr in {'glob', 'rglob', 'iterdir'}:
                        if _is_tainted_rules_path(it.func.value, tainted):
                            tainted.add(node.target.id)
        if len(tainted) == before:
            break
    return tainted


def check_source(filename, src):
    """Return a list of violation strings for one `test_*.py` file."""
    tree = ast.parse(src, filename=filename)
    probe_hits = []
    rules_hits = []
    source_read_hits = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _is_probe_mod(alias.name):
                    probe_hits.append((node.lineno, alias.name))
                if _is_rules_mod(alias.name):
                    rules_hits.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ''
            if _is_probe_mod(mod):
                probe_hits.append((node.lineno, mod))
            if _is_rules_mod(mod):
                rules_hits.append((node.lineno, mod))
            if mod in ('', 'tools'):
                for alias in node.names:
                    if alias.name == 'campaign_probe':
                        probe_hits.append((node.lineno, f'{mod}.campaign_probe' if mod else 'campaign_probe'))
                    if alias.name == 'rules':
                        rules_hits.append((node.lineno, f'{mod}.rules' if mod else 'rules'))
        elif isinstance(node, ast.Call):
            cname = _call_name(node.func)
            if cname in {'import_module', '__import__'} and node.args:
                arg = _str_const(node.args[0])
                if arg is not None:
                    if _is_probe_mod(arg):
                        probe_hits.append((node.lineno, arg))
                    if _is_rules_mod(arg):
                        rules_hits.append((node.lineno, arg))
            if cname in _GETSOURCE_NAMES:
                source_read_hits.append((node.lineno, f'{cname}()'))
            # Catch `subprocess.run([..., '-c', 'import rules...'])` workarounds.
            if cname in {'run', 'Popen', 'check_output', 'check_call'} and node.args:
                first = node.args[0]
                if isinstance(first, (ast.List, ast.Tuple)):
                    strs = [_str_const(elt) for elt in first.elts]
                    for idx, val in enumerate(strs[:-1]):
                        nxt = strs[idx + 1]
                        if val == '-c' and nxt is not None:
                            if _SUBPROCESS_PROBE_IMPORT_RE.search(nxt):
                                probe_hits.append((node.lineno, 'subprocess -c campaign_probe'))
                            if _SUBPROCESS_RULE_IMPORT_RE.search(nxt):
                                rules_hits.append((node.lineno, 'subprocess -c rules'))

    tainted = _collect_tainted_vars(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        cname = _call_name(node.func)
        if isinstance(node.func, ast.Attribute):
            if cname in _READ_METHODS and _is_tainted_rules_path(node.func.value, tainted):
                source_read_hits.append((node.lineno, f'.{cname}() on tools/rules path'))
            elif cname == 'open' and _is_tainted_rules_path(node.func.value, tainted) and not _open_is_write_only(node):
                source_read_hits.append((node.lineno, '.open() on tools/rules path'))
            elif cname in {'open', 'getlines', 'getline'} and node.args:
                if _is_tainted_rules_path(node.args[0], tainted) and (cname != 'open' or not _open_is_write_only(node)):
                    source_read_hits.append((node.lineno, f'{cname}() on tools/rules path'))
        elif cname == 'open' and node.args:
            if _is_tainted_rules_path(node.args[0], tainted) and not _open_is_write_only(node):
                source_read_hits.append((node.lineno, 'open() on tools/rules path'))

    violations = []
    if probe_hits and filename not in ALLOWED_PROBE_TESTS:
        line, target = sorted(probe_hits)[0]
        violations.append(
            f'FAIL: {filename}:{line}: imports {target!r} (forbidden by Testing Policy — '
            'do not write new campaign_probe / fake-engine / emitted-section tests; '
            'bcheck.py + live matches judge AI play; see CLAUDE.md and ai-mod/README.md)'
        )
    if rules_hits and filename not in ALLOWED_RULE_CONTRACT_TESTS:
        line, target = sorted(rules_hits)[0]
        violations.append(
            f'FAIL: {filename}:{line}: imports {target!r} (forbidden by Testing Policy — '
            'do not write new unit tests importing rules.*; '
            'bcheck.py + namecheck.py + live matches verify rules; see CLAUDE.md and ai-mod/README.md)'
        )
    if source_read_hits and filename not in ALLOWED_RULE_SOURCE_READERS:
        line, detail = sorted(source_read_hits)[0]
        violations.append(
            f'FAIL: {filename}:{line}: reads tools/rules/ source text via {detail} '
            '(forbidden by Testing Policy — do not regex/substring-assert rule source or tuning constants; '
            'see CLAUDE.md and ai-mod/README.md)'
        )
    return violations


def check_all(tools_dir=TOOLS):
    """Scan all `test_*.py` under `tools_dir`. Returns (file_count, violations)."""
    files = sorted(Path(tools_dir).glob('test_*.py'))
    violations = []
    for path in files:
        violations.extend(check_source(path.name, path.read_text(encoding='utf-8')))
    return len(files), violations


def main(argv=None):
    tools_dir = Path(argv[0]) if argv else TOOLS
    count, violations = check_all(tools_dir)
    for msg in violations:
        print(msg)
    if violations:
        print(f'FAIL: {len(violations)} test policy violation(s) across {count} test files')
        return 1
    print(
        f'PASS: {count} test files comply with Testing Policy '
        f'(allowlisted: {len(ALLOWED_PROBE_TESTS)} probe, '
        f'{len(ALLOWED_RULE_CONTRACT_TESTS)} rules-contract, '
        f'{len(ALLOWED_RULE_SOURCE_READERS)} rule-source-reader)'
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
