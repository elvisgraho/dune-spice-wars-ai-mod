"""Unified fast parallel offline verifier for ai-mod.

Runs 100% of offline checks and unit tests in two stages:
  Stage 1 (fail-fast, ~2 s): check_rule_size.py, check_test_policy.py, check_order_contracts.py, namecheck.py
  Stage 2 (parallel subprocesses):
    - 4 mutually exclusive, exhaustive unittest buckets (at most 1 boot parse/build each):
        tests-shared   : Probe.shared() tests (including test_bcheck.py on default/hlboot.dat)
        tests-worm     : Probe.worm() tests (skipped when empty)
        tests-pristine : boot.pristine() / pristine() tests + fast pure-Python tests
        tests-subproc  : subprocess-heavy pure-Python tests
    - Parallel bcheck.py workers for every (scenario, boot) not already linted by test_bcheck.py.

Usage (from ai-mod):
  .venv\\Scripts\\python.exe tools\\verify.py
  .venv\\Scripts\\python.exe tools\\verify.py --scenario default --scenario corrino-dom
  .venv\\Scripts\\python.exe tools\\verify.py --no-tests
  .venv\\Scripts\\python.exe tools\\verify.py --no-bcheck -v
"""
import argparse
import ast
import concurrent.futures
import dataclasses
import os
import re
import subprocess
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
MOD = TOOLS.parent
BOOTS = ('hlboot.dat', 'hlbootdx.dat')
DEFAULT_SCENARIOS = ('default', 'corrino-dom')
DEFAULT_MAX_WORKERS = 7
HEAVY_PURE_BYTES = 40_000  # large pure-Python test modules share the 0-boot tests-subproc bucket
BUCKET_ORDER = ('tests-shared', 'tests-worm', 'tests-pristine', 'tests-subproc')
STAGE1_CHECKS = (
    ('check_rule_size', 'check_rule_size.py'),
    ('check_test_policy', 'check_test_policy.py'),
    ('check_order_contracts', 'check_order_contracts.py'),
    ('namecheck', 'namecheck.py'),
)

_RAN_RE = re.compile(r'^Ran (\d+) tests? in ([0-9.]+)s$', re.MULTILINE)
_FAIL_RE = re.compile(r'\bfailures=(\d+)')
_ERR_RE = re.compile(r'\berrors=(\d+)')
_SKIP_RE = re.compile(r'\bskipped=(\d+)')
_BCHECK_LINE_RE = re.compile(r'^(hlboot\w*\.dat:\s+.*)$', re.MULTILINE)


@dataclasses.dataclass
class WorkerResult:
    name: str
    kind: str  # 'static' | 'test' | 'bcheck'
    ok: bool
    returncode: int
    elapsed: float
    stdout: str = ''
    stderr: str = ''
    targets: int = 0
    tests_run: int = 0
    failed: int = 0
    errored: int = 0
    skipped: int = 0
    detail: str = ''


def _boot_modes_in(node):
    """Return subset of {'shared', 'worm', 'pristine'} referenced inside AST `node`."""
    modes = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == 'Probe':
            if n.attr == 'shared':
                modes.add('shared')
            elif n.attr == 'worm':
                modes.add('worm')
        elif isinstance(n, ast.Call):
            fn = n.func
            if isinstance(fn, ast.Name) and fn.id == 'pristine':
                modes.add('pristine')
            elif isinstance(fn, ast.Attribute):
                if fn.attr == 'pristine':
                    modes.add('pristine')
                elif fn.attr == 'load' and isinstance(fn.value, ast.Name) and fn.value.id == 'boot':
                    modes.add('pristine')
    return modes


def _uses_subprocess(tree):
    for n in ast.walk(tree):
        if isinstance(n, ast.Import) and any(a.name == 'subprocess' for a in n.names):
            return True
        if isinstance(n, ast.ImportFrom) and n.module == 'subprocess':
            return True
    return False


def _base_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _top_level_testcase_classes(tree):
    """Return top-level unittest.TestCase subclasses in declaration order, or None if unsafe to split."""
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.name == 'load_tests':
            return None
    top_classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    tc_names = set()
    changed = True
    while changed:
        changed = False
        for cls in top_classes:
            if cls.name not in tc_names and any(_base_name(b) == 'TestCase' or _base_name(b) in tc_names for b in cls.bases):
                tc_names.add(cls.name)
                changed = True
    top_set = set(top_classes)
    for n in ast.walk(tree):
        if isinstance(n, ast.ClassDef) and n not in top_set:
            if any(_base_name(b) == 'TestCase' or _base_name(b) in tc_names for b in n.bases):
                return None
    return [cls for cls in top_classes if cls.name in tc_names]


def _bucket_for_modes(modes, uses_subproc):
    if 'shared' in modes:
        return 'tests-shared'
    if 'worm' in modes:
        return 'tests-worm'
    if 'pristine' in modes:
        return 'tests-pristine'
    return 'tests-subproc' if uses_subproc else 'tests-pristine'


def classify_tests(tools_dir=TOOLS):
    """Dynamically classify every `tools/test_*.py` into mutually exclusive, exhaustive buckets.

    Files whose TestCase classes mix two distinct boot modes (e.g. `test_order_trace.py` mixing
    pristine() and Probe.shared()) are split by TestCase class so each bucket builds/parses at
    most one boot. Empty buckets (such as `tests-worm` when no Probe.worm() tests exist) are
    skipped cleanly. Raises RuntimeError if union != discovered or any target/file is duplicated.
    """
    discovered = sorted(Path(tools_dir).glob('test_*.py'))
    buckets = {name: [] for name in BUCKET_ORDER}
    split_expected = {}  # stem -> set of TestCase class names

    for path in discovered:
        src = path.read_text(encoding='utf-8')
        tree = ast.parse(src, filename=path.name)
        modes = _boot_modes_in(tree)
        heavy_pure = _uses_subprocess(tree) or len(src.encode('utf-8')) >= HEAVY_PURE_BYTES
        stem = path.stem

        if len(modes) > 1:
            tc_classes = _top_level_testcase_classes(tree)
            if tc_classes:
                split_expected[stem] = {cls.name for cls in tc_classes}
                for cls in tc_classes:
                    cmodes = _boot_modes_in(cls)
                    bucket = _bucket_for_modes(cmodes, heavy_pure)
                    buckets[bucket].append(f'{stem}.{cls.name}')
                continue

        bucket = _bucket_for_modes(modes, heavy_pure)
        buckets[bucket].append(stem)

    # Verify disjointness and exhaustiveness across all discovered test files.
    all_targets = [t for name in BUCKET_ORDER for t in buckets[name]]
    if len(all_targets) != len(set(all_targets)):
        seen = set()
        dups = sorted({t for t in all_targets if t in seen or seen.add(t)})
        raise RuntimeError(f'duplicate test targets across buckets: {dups}')

    whole_files = set()
    split_assigned = {}
    for target in all_targets:
        if '.' in target:
            stem, cls_name = target.split('.', 1)
            split_assigned.setdefault(stem, set()).add(cls_name)
        else:
            whole_files.add(target)

    overlap = whole_files & set(split_assigned)
    if overlap:
        raise RuntimeError(f'test files both whole and split: {sorted(overlap)}')

    for stem, expected_classes in split_expected.items():
        actual_classes = split_assigned.get(stem, set())
        if actual_classes != expected_classes:
            raise RuntimeError(
                f'split mismatch for {stem}: expected {sorted(expected_classes)}, got {sorted(actual_classes)}'
            )

    discovered_stems = {p.stem for p in discovered}
    covered_stems = whole_files | set(split_assigned)
    if covered_stems != discovered_stems:
        missing = sorted(discovered_stems - covered_stems)
        extra = sorted(covered_stems - discovered_stems)
        raise RuntimeError(f'bucket coverage mismatch: missing={missing}, extra={extra}')

    return buckets, len(discovered)


def _child_env(include_tools_pythonpath=False):
    env = os.environ.copy()
    env['PYTHONUTF8'] = '1'
    if include_tools_pythonpath:
        existing = env.get('PYTHONPATH', '')
        tools_str = str(TOOLS)
        env['PYTHONPATH'] = f'{tools_str}{os.pathsep}{existing}' if existing else tools_str
    return env


def _run_static_check(name, script_name):
    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, str(TOOLS / script_name)],
        cwd=str(MOD),
        env=_child_env(),
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
    )
    elapsed = time.perf_counter() - t0
    lines = [ln.strip() for ln in (proc.stdout + '\n' + proc.stderr).splitlines() if ln.strip()]
    detail = lines[-1] if lines else f'exit {proc.returncode}'
    return WorkerResult(
        name=name,
        kind='static',
        ok=(proc.returncode == 0),
        returncode=proc.returncode,
        elapsed=elapsed,
        stdout=proc.stdout,
        stderr=proc.stderr,
        detail=detail,
    )


def _parse_unittest_output(text, returncode):
    ran_m = _RAN_RE.search(text)
    tests_run = int(ran_m.group(1)) if ran_m else 0
    tail = text[ran_m.end():] if ran_m else text
    failed = sum(int(m.group(1)) for m in _FAIL_RE.finditer(tail))
    errored = sum(int(m.group(1)) for m in _ERR_RE.finditer(tail))
    skipped = sum(int(m.group(1)) for m in _SKIP_RE.finditer(tail))
    if returncode != 0 and failed == 0 and errored == 0:
        errored = 1
    return tests_run, failed, errored, skipped


def _run_test_bucket(name, targets, verbose=False):
    cmd = [sys.executable, '-m', 'unittest']
    if verbose:
        cmd.append('-v')
    cmd.extend(targets)
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=str(MOD),
        env=_child_env(include_tools_pythonpath=True),
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
    )
    elapsed = time.perf_counter() - t0
    combined = proc.stderr + '\n' + proc.stdout
    tests_run, failed, errored, skipped = _parse_unittest_output(combined, proc.returncode)
    ok = (proc.returncode == 0 and failed == 0 and errored == 0)
    parts = [f'{tests_run} tests']
    if skipped:
        parts.append(f'{skipped} skipped')
    if failed:
        parts.append(f'{failed} failed')
    if errored:
        parts.append(f'{errored} errored')
    return WorkerResult(
        name=name,
        kind='test',
        ok=ok,
        returncode=proc.returncode,
        elapsed=elapsed,
        stdout=proc.stdout,
        stderr=proc.stderr,
        targets=len(targets),
        tests_run=tests_run,
        failed=failed,
        errored=errored,
        skipped=skipped,
        detail=', '.join(parts),
    )


def _run_bcheck(scenario, boot_name):
    name = f'bcheck:{scenario}/{boot_name}'
    cmd = [sys.executable, str(TOOLS / 'bcheck.py')]
    if scenario != 'default':
        cmd.extend(['--scenario', scenario])
    cmd.extend(['--boot', boot_name])
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=str(MOD),
        env=_child_env(),
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
    )
    elapsed = time.perf_counter() - t0
    m = _BCHECK_LINE_RE.search(proc.stdout)
    if m:
        detail = m.group(1)
    else:
        lines = [ln.strip() for ln in (proc.stdout + '\n' + proc.stderr).splitlines() if ln.strip()]
        detail = lines[-1] if lines else f'exit {proc.returncode}'
    return WorkerResult(
        name=name,
        kind='bcheck',
        ok=(proc.returncode == 0),
        returncode=proc.returncode,
        elapsed=elapsed,
        stdout=proc.stdout,
        stderr=proc.stderr,
        detail=detail,
    )


def _print_output_block(res):
    tag = 'PASS' if res.ok else f'FAIL (exit {res.returncode})'
    print(f'\n=== {tag}: {res.name} ({res.elapsed:.1f}s) ===')
    if res.stdout.strip():
        print(res.stdout.rstrip())
    if res.stderr.strip():
        print(res.stderr.rstrip())


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description='Unified fast parallel offline verifier (static checks + unittest buckets + bcheck).'
    )
    p.add_argument(
        '--scenario',
        action='append',
        dest='scenarios',
        metavar='NAME',
        help='Scenario(s) for bcheck.py (repeatable; default: default, corrino-dom). '
             "'default' runs bcheck.py without --scenario.",
    )
    p.add_argument('--no-tests', action='store_true', help='Skip unittest buckets (run all bcheck workers).')
    p.add_argument('--no-bcheck', action='store_true', help='Skip standalone bcheck.py workers.')
    p.add_argument(
        '--max-workers',
        type=int,
        default=DEFAULT_MAX_WORKERS,
        help=f'Max concurrent Stage 2 worker subprocesses (default: {DEFAULT_MAX_WORKERS}).',
    )
    p.add_argument('-v', '--verbose', action='store_true', help='Verbose unittest output and print passing worker logs.')
    args = p.parse_args(argv)
    if args.max_workers < 1:
        p.error('--max-workers must be >= 1')
    args.scenarios = list(dict.fromkeys(args.scenarios or DEFAULT_SCENARIOS))
    return args


def main(argv=None):
    args = parse_args(argv)
    wall_t0 = time.perf_counter()

    # Stage 1: fast static checks (parallel, fail-fast before Stage 2).
    print('Stage 1: static checks', flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(STAGE1_CHECKS)) as pool:
        futs = [(name, pool.submit(_run_static_check, name, script_name)) for name, script_name in STAGE1_CHECKS]
        stage1_results = [fut.result() for _, fut in futs]
    stage1_failed = []
    for res in stage1_results:
        status = 'PASS' if res.ok else 'FAIL'
        print(f'  [{status}] {res.name:<20s} {res.elapsed:5.2f}s  {res.detail}', flush=True)
        if not res.ok:
            stage1_failed.append(res)
    if stage1_failed:
        for res in stage1_failed:
            _print_output_block(res)
        total_s = time.perf_counter() - wall_t0
        names = ', '.join(r.name for r in stage1_failed)
        print(f'\nFAIL: Stage 1 failed ({names}) after {total_s:.2f}s (Stage 2 skipped).')
        return 1
    if args.verbose:
        for res in stage1_results:
            _print_output_block(res)

    # Plan Stage 2 workers.
    jobs = []  # list of (order_key, kind, label, callable)
    bcheck_plan = []  # list of (scenario, boot_name, covered_by_tests)
    covered_pair = None if args.no_tests else ('default', os.environ.get('AIMOD_TEST_BOOT', 'hlboot.dat'))

    buckets = {}
    file_count = 0
    if not args.no_tests:
        buckets, file_count = classify_tests(TOOLS)
        for bname in BUCKET_ORDER:
            targets = buckets[bname]
            if targets:
                jobs.append((bname, 'test', lambda n=bname, t=targets: _run_test_bucket(n, t, verbose=args.verbose)))

    if not args.no_bcheck:
        for scenario in args.scenarios:
            for boot_name in BOOTS:
                covered = (covered_pair is not None and (scenario, boot_name) == covered_pair)
                bcheck_plan.append((scenario, boot_name, covered))
                if not covered:
                    label = f'bcheck:{scenario}/{boot_name}'
                    jobs.append((label, 'bcheck', lambda s=scenario, b=boot_name: _run_bcheck(s, b)))

    if not jobs:
        total_s = time.perf_counter() - wall_t0
        print(f'\nPASS: Stage 1 passed ({total_s:.2f}s); no Stage 2 workers selected.')
        return 0

    n_workers = min(args.max_workers, len(jobs))
    bucket_summary = ', '.join(f'{k}={len(buckets[k])}' for k in BUCKET_ORDER if buckets.get(k))
    print(
        f'\nStage 2: launching {len(jobs)} workers (max_workers={n_workers}'
        + (f'; {file_count} test files -> {bucket_summary}' if not args.no_tests else '')
        + ')',
        flush=True,
    )

    results_by_name = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=n_workers) as pool:
        future_map = {pool.submit(fn): label for label, _, fn in jobs}
        for fut in concurrent.futures.as_completed(future_map):
            res = fut.result()
            results_by_name[res.name] = res
            status = 'PASS' if res.ok else 'FAIL'
            print(f'  [{status}] {res.name:<34s} {res.elapsed:6.1f}s  {res.detail}', flush=True)

    # Print full output for any failing worker (and passing workers if -v).
    ordered_results = [results_by_name[label] for label, _, _ in jobs]
    for res in ordered_results:
        if not res.ok or args.verbose:
            _print_output_block(res)

    # Crisp summary table.
    wall_s = time.perf_counter() - wall_t0
    print('\n=== Offline Verification Summary ===')
    print(f'{"Worker":<36s} {"Status":<6s} {"Time":>7s}  Detail')
    print('-' * 92)
    for res in stage1_results:
        print(f'{res.name:<36s} {"PASS" if res.ok else "FAIL":<6s} {res.elapsed:6.2f}s  {res.detail}')
    if not args.no_tests:
        for bname in BUCKET_ORDER:
            if bname in results_by_name:
                res = results_by_name[bname]
                print(f'{res.name:<36s} {"PASS" if res.ok else "FAIL":<6s} {res.elapsed:6.1f}s  {res.detail} ({res.targets} targets)')
    if not args.no_bcheck:
        shared_res = results_by_name.get('tests-shared')
        shared_bcheck_ok = bool(
            shared_res
            and shared_res.tests_run > 0
            and 'test_bcheck.' not in (shared_res.stderr + '\n' + shared_res.stdout)
        )
        for scenario, boot_name, covered in bcheck_plan:
            label = f'bcheck:{scenario}/{boot_name}'
            if covered:
                st = 'PASS' if shared_bcheck_ok else 'FAIL'
                print(f'{label:<36s} {st:<6s} {"(shrd)":>7s}  covered by test_bcheck.py in tests-shared')
            else:
                res = results_by_name[label]
                print(f'{res.name:<36s} {"PASS" if res.ok else "FAIL":<6s} {res.elapsed:6.1f}s  {res.detail}')
    print('-' * 92)

    test_results = [r for r in ordered_results if r.kind == 'test']
    bcheck_results = [r for r in ordered_results if r.kind == 'bcheck']
    total_tests = sum(r.tests_run for r in test_results)
    total_failed = sum(r.failed for r in test_results)
    total_errored = sum(r.errored for r in test_results)
    total_skipped = sum(r.skipped for r in test_results)
    all_ok = all(r.ok for r in stage1_results) and all(r.ok for r in ordered_results)

    summary_parts = []
    if not args.no_tests:
        summary_parts.append(
            f'tests: {total_tests} run, {total_failed} failed, {total_errored} errored'
            + (f', {total_skipped} skipped' if total_skipped else '')
        )
    if not args.no_bcheck:
        b_ok = sum(1 for r in bcheck_results if r.ok)
        cov_count = sum(1 for _, _, cov in bcheck_plan if cov)
        shared_ok = 1 if (cov_count and shared_bcheck_ok) else 0
        summary_parts.append(f'bcheck: {b_ok + shared_ok}/{len(bcheck_plan)} passed')

    verdict = 'PASS' if all_ok else 'FAIL'
    print(f'{verdict}: ' + ' | '.join(summary_parts) + f' | wall {wall_s:.1f}s')
    return 0 if all_ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
