"""Step 5 diagnostics scoping tests: context-scoped helpers (`5a`) and build-bound source maps (`5b`)."""
import ast
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
_TOOLS = _ROOT / 'tools'
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from inject import FB  # noqa: E402
import logarchive  # noqa: E402
import logdata  # noqa: E402
import mod  # noqa: E402
from test_tool_hash import _Sandbox, _log_args, _write  # noqa: E402

_HAS_CDB = (_ROOT / 'work' / 'data.original.cdb').is_file()
_HAS_PROBE = _HAS_CDB and (_ROOT / 'backup' / 'hlboot.dat').is_file()


def _load_behave_and_commands():
    """Import real `behave` and `rules.commands` when CDB data exists; otherwise compile their exact functions from
    disk into standalone ModuleType objects so pure-Python tests still execute the real implementations in isolated
    worktrees without game data."""
    if _HAS_CDB:
        import behave as behave_mod
        from rules import commands as commands_mod
        return behave_mod, commands_mod

    behave_path = _TOOLS / 'behave.py'
    behave_tree = ast.parse(behave_path.read_text(encoding='utf-8'), filename=str(behave_path))
    install_fn = next(n for n in behave_tree.body if isinstance(n, ast.FunctionDef) and n.name == 'install')
    behave_mod = ModuleType('behave_isolated')
    behave_mod.__dict__.update({
        '__file__': str(behave_path),
        'FB': FB,
        'TRAP_LOG': False,
        'CRUMBS': [],
        'build_traplog': lambda *_a: 0,
        'make_trap_hook': lambda *_a: None,
        '_install': None,
    })
    exec(compile(ast.Module(body=[install_fn], type_ignores=[]), str(behave_path), 'exec'), behave_mod.__dict__)

    cmd_path = _TOOLS / 'rules' / 'commands.py'
    cmd_tree = ast.parse(cmd_path.read_text(encoding='utf-8'), filename=str(cmd_path))
    cmd_body = [n for n in cmd_tree.body
                if not (isinstance(n, ast.ImportFrom) and n.module == 'rules.common')]
    uid_seq = [0]

    def _uid(prefix):
        uid_seq[0] += 1
        return f'{prefix}_{uid_seq[0]}'

    commands_mod = ModuleType('commands_isolated')
    commands_mod.__dict__.update({
        '__file__': str(cmd_path),
        '_uid': _uid,
        '_log_ev': lambda *_a, **_kw: None,
        '_global_map': lambda *_a, **_kw: None,
        '_state': lambda *_a, **_kw: None,
        '_throttle': lambda *_a, **_kw: None,
        'CANCEL': 0,
    })
    exec(compile(ast.Module(body=cmd_body, type_ignores=[]), str(cmd_path), 'exec'), commands_mod.__dict__)
    return behave_mod, commands_mod


behave, commands = _load_behave_and_commands()


class _FakeFB:
    """Minimal FB stand-in recording emitted ops and labels for pure-Python command-emitter checks."""

    def __init__(self, reg_types=None):
        self.regs = list(reg_types or ())
        self.ops = []
        self.tries = 0

    def reg(self, t):
        idx = len(self.regs)
        self.regs.append(t)
        return idx

    def op(self, name, **kw):
        self.ops.append((name, kw))

    def label(self, name):
        self.ops.append(('LABEL', {'name': name}))

    def try_(self):
        self.tries += 1
        tag = f'try_{self.tries}'
        self.ops.append(('TRY', {'tag': tag}))
        return tag

    def end_try(self, tag):
        self.ops.append(('END_TRY', {'tag': tag}))

    def get(self, reg, *fields):
        return ('get', reg, fields)

    def dyn(self, reg):
        return ('dyn', reg)

    def string(self, text):
        return ('str', text)


class _FakeB:
    def field(self, obj, name):
        return ('field', obj, name)

    def call(self, name, *args):
        return ('call', name, args)

    def const(self, kind, value):
        return ('const', kind, value)


class _FakeCx:
    def __init__(self, has_helpers=False, helpers=None):
        self._types = {'i32': 1, 'f64': 2, 'dyn': 3}
        if has_helpers:
            self.helpers = helpers

    def t(self, name):
        return self._types[name]


class _FakeMoveCx:
    """Minimal Ctx shape required by `commands._move_to`."""

    def __init__(self, helpers=None, set_helpers=False):
        class _Ref:
            def __init__(self, value):
                self.value = value

        class _Name:
            def __init__(self, text):
                self._text = text

            def resolve(self, _code):
                return self._text

        class _Field:
            def __init__(self, name, t):
                self.name = _Name(name)
                self.type = _Ref(t)

        class _Construct:
            def __init__(self, name, params=()):
                self.name = _Name(name)
                self.params = [_Ref(p) for p in params]

        class _Type:
            def __init__(self, **kw):
                self.definition = SimpleNamespace(**kw)

        self.code = SimpleNamespace(types={
            1: _Type(),  # i32
            2: _Type(),  # f64
            3: _Type(),  # dyn
            10: _Type(),  # Entity
            11: _Type(),  # String
            12: _Type(fields=[_Field('actionTarget', 13)]),  # options
            13: _Type(constructs=[_Construct('EEntity', [10]), _Construct('EWorldPosition', [14])]),
            14: _Type(fields=[_Field('x', 2), _Field('y', 2)]),  # point
            15: _Type(),  # Faction
            16: _Type(constructs=[_Construct('Invalid'), _Construct('Success')]),  # EReason
            17: _Type(args=[_Ref(10), _Ref(11), _Ref(12), _Ref(15)], ret=_Ref(16)),  # doAction fn type
            18: _Type(),  # PathGrid
            19: _Type(fields=[_Field('x', 2), _Field('y', 2)]),  # query pt
            20: _Type(),  # ref
            21: _Type(),  # bool
            22: _Type(args=[_Ref(18), _Ref(19), _Ref(20)], ret=_Ref(21)),  # getCollide fn type
            23: _Type(args=[_Ref(18), _Ref(19), _Ref(20)], ret=_Ref(19)),  # firstValidPathPoint fn type
        })
        self._fns = {
            'ent.Entity.doAction': SimpleNamespace(findex=_Ref(501), type=_Ref(17)),
            'world.PathGrid.getCollide': SimpleNamespace(findex=_Ref(502), type=_Ref(22)),
            'world.PathGrid.firstValidPathPoint': SimpleNamespace(findex=_Ref(503), type=_Ref(23)),
        }
        self._t = {'i32': 1, 'f64': 2, 'dyn': 3}
        if set_helpers:
            self.helpers = helpers

    def t(self, name):
        return self._t[name]

    def fn(self, name):
        return self._fns[name]


class ContextHelpersScopeTests(unittest.TestCase):
    def _run_install(self, cx, helpers, fake_install):
        with patch.object(behave, 'TRAP_LOG', False), \
                patch.object(behave, '_install', side_effect=fake_install):
            return behave.install(cx, helpers, set())

    def test_commands_module_has_no_dact_global(self):
        self.assertFalse(hasattr(commands, 'DACT'))

    def test_successive_builds_bind_and_clear_cx_helpers_without_stale_leak(self):
        cx = SimpleNamespace()
        seen = []

        def fake_install(got_cx, got_helpers, _new_ids):
            seen.append((got_cx.helpers, got_helpers))
            return {'ok': len(seen)}, 10 + len(seen)

        h1 = {'log': 1, 'ent': 2}
        h2 = {'log': 3, 'ent': 4}
        self._run_install(cx, h1, fake_install)
        self.assertFalse(hasattr(cx, 'helpers'))
        self.assertIsNone(FB.trap_hook)

        self._run_install(cx, h2, fake_install)
        self.assertFalse(hasattr(cx, 'helpers'))
        self.assertIsNone(FB.trap_hook)

        self.assertEqual(len(seen), 2)
        self.assertIs(seen[0][0], h1)
        self.assertIs(seen[1][0], h2)

    def test_existing_cx_helpers_is_restored_including_explicit_none(self):
        for prior in ({'prior': True}, None):
            with self.subTest(prior=prior):
                cx = SimpleNamespace(helpers=prior)
                build_helpers = {'log': 99}
                observed = []

                def fake_install(got_cx, _helpers, _new_ids):
                    observed.append(got_cx.helpers)
                    return {}, 1

                self._run_install(cx, build_helpers, fake_install)
                self.assertIs(observed[0], build_helpers)
                self.assertTrue(hasattr(cx, 'helpers'))
                self.assertIs(cx.helpers, prior)

    def test_failed_install_restores_cx_helpers_and_absence_and_clears_trap_hook(self):
        def boom(_cx, _helpers, _new_ids):
            raise RuntimeError('injected _install failure')

        for has_prior, prior in ((False, None), (True, {'keep': 1}), (True, None)):
            with self.subTest(has_prior=has_prior, prior=prior):
                cx = SimpleNamespace(helpers=prior) if has_prior else SimpleNamespace()
                with patch.object(behave, 'TRAP_LOG', True), \
                        patch.object(behave, 'build_traplog', return_value=42), \
                        patch.object(behave, 'make_trap_hook', return_value=lambda *a: None), \
                        patch.object(behave, '_install', side_effect=boom):
                    with self.assertRaisesRegex(RuntimeError, 'injected _install failure'):
                        behave.install(cx, {'log': 7}, set())
                self.assertIsNone(FB.trap_hook)
                if has_prior:
                    self.assertTrue(hasattr(cx, 'helpers'))
                    self.assertIs(cx.helpers, prior)
                else:
                    self.assertFalse(hasattr(cx, 'helpers'))


class CommandLoggingTests(unittest.TestCase):
    def test_no_logging_path_when_cx_helpers_absent_or_none(self):
        for has_helpers in (False, True):
            with self.subTest(has_helpers=has_helpers):
                fb, b = _FakeFB(), _FakeB()
                cx = _FakeCx(has_helpers=has_helpers, helpers=None)
                with patch.object(commands, '_log_ev') as log_ev:
                    commands._dact_log(fb, b, cx, 1, 'Move', 2, 3, point=(10, 20, 11, 21), order=4)
                    commands._dstop_log(fb, b, cx, 4, 'removeUnit', army=5)
                log_ev.assert_not_called()
                self.assertEqual(fb.ops, [])

    def test_dact_and_dstop_read_cx_helpers_and_attribute_calling_rule(self):
        helpers = {'log': 77, 'ent': 88}
        cx = _FakeCx(has_helpers=True, helpers=helpers)
        captured = []

        def record_log(_fb, _b, _cx, got_helpers, kind, fields):
            captured.append((got_helpers, kind, dict(fields)))

        def build_sample_rule():
            fb, b = _FakeFB(), _FakeB()
            commands._dact_log(fb, b, cx, 1, 'Move', 2, 3, point=(10, 20, 11, 21), order=4)
            commands._dstop_log(fb, b, cx, 4, 'removeUnit', army=5)
            return fb

        with patch.object(commands, '_log_ev', side_effect=record_log):
            fb = build_sample_rule()

        self.assertEqual(len(captured), 2)
        dact_helpers, dact_kind, dact_fields = captured[0]
        self.assertIs(dact_helpers, helpers)
        self.assertEqual(dact_kind, 'dact')
        self.assertEqual(dact_fields['src'], 'test_scope_diagnostics.build_sample_rule')
        self.assertEqual(dact_fields['k'], 'Move')
        self.assertEqual((dact_fields['requestedX'], dact_fields['tx']), (10, 11))

        dstop_helpers, dstop_kind, dstop_fields = captured[1]
        self.assertIs(dstop_helpers, helpers)
        self.assertEqual(dstop_kind, 'dstop')
        self.assertEqual(dstop_fields['src'], 'test_scope_diagnostics.build_sample_rule')
        self.assertEqual(dstop_fields['k'], 'removeUnit')
        self.assertIn('a', dstop_fields)
        ent_calls = [kw for name, kw in fb.ops if name == 'Call1' and kw.get('fun') == 88]
        self.assertEqual(len(ent_calls), 1)

    def test_move_to_guards_ourmv_behind_rejection_check_with_and_without_helpers(self):
        for with_helpers in (True, False):
            with self.subTest(with_helpers=with_helpers):
                fb = _FakeFB(reg_types=[10, 2, 2, 15])
                b = _FakeB()

                def record_call(target, *args):
                    fb.op('BCALL', target=target, args=args)
                    return ('call', target, args)

                b.call = record_call
                helpers = {'log': 77, 'ent': 88}
                cx = _FakeMoveCx(helpers=helpers, set_helpers=with_helpers)
                logged = []

                def build_move_caller():
                    return commands._move_to(fb, b, cx, 0, 1, 2, 3)

                with patch.object(commands, '_log_ev', side_effect=lambda *_a: logged.append(_a)), \
                        patch.object(commands, '_global_map', return_value='OURMV_MAP'), \
                        patch.object(commands, '_state', return_value='STATE'):
                    build_move_caller()

                self.assertEqual(len(logged), 1 if with_helpers else 0)
                if with_helpers:
                    self.assertIs(logged[0][3], helpers)
                    self.assertEqual(logged[0][4], 'dact')
                    self.assertEqual(dict(logged[0][5])['src'], 'test_scope_diagnostics.build_move_caller')

                # Verify control flow: doAction -> JNull/EnumIndex/JNotEq(Success) -> ourmv set -> failed label.
                do_idx = next(i for i, (op, kw) in enumerate(fb.ops) if op == 'Call4' and kw['fun'] == 501)
                jne_idx, jne_kw = next(
                    (i, kw) for i, (op, kw) in enumerate(fb.ops) if op == 'JNotEq' and kw['b'] == ('const', 'i32', 1))
                failed_label = jne_kw['offset']
                ourmv_idx = next(
                    i for i, (op, kw) in enumerate(fb.ops)
                    if op == 'BCALL' and kw['target'] == 'haxe.ds.ObjectMap.set' and kw['args'][0] == 'OURMV_MAP')
                label_idx = next(
                    i for i, (op, kw) in enumerate(fb.ops) if op == 'LABEL' and kw['name'] == failed_label)
                self.assertLess(do_idx, jne_idx)
                self.assertLess(jne_idx, ourmv_idx)
                self.assertLess(ourmv_idx, label_idx)


class BuildBoundCrumbsTests(unittest.TestCase):
    def test_install_returns_crumbs_copy_and_never_writes_work_crumbs_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work = root / 'work'
            work.mkdir()
            fake_behave_file = root / 'tools' / 'behave.py'

            def build_a(_cx, _helpers, _new_ids):
                behave.CRUMBS.extend(['hunt.py:10', 'strat.py:20'])
                return {'ok': 1}, 100

            def build_b_fails(_cx, _helpers, _new_ids):
                behave.CRUMBS.extend(['broken.py:99'])
                raise RuntimeError('build B failed')

            with patch.object(behave, '__file__', str(fake_behave_file)), \
                    patch.object(behave, 'TRAP_LOG', False):
                with patch.object(behave, '_install', side_effect=build_a):
                    rep_a, tick_a = behave.install(SimpleNamespace(), {'log': 1}, set())
                self.assertEqual(tick_a, 100)
                self.assertEqual(rep_a['crumbs'], ['hunt.py:10', 'strat.py:20'])
                self.assertFalse((work / 'crumbs.json').exists())

                # Subsequent failed offline build mutates CRUMBS but must not touch rep_a or write work/crumbs.json.
                with patch.object(behave, '_install', side_effect=build_b_fails):
                    with self.assertRaisesRegex(RuntimeError, 'build B failed'):
                        behave.install(SimpleNamespace(), {'log': 2}, set())
                self.assertEqual(rep_a['crumbs'], ['hunt.py:10', 'strat.py:20'])
                self.assertFalse((work / 'crumbs.json').exists())
                self.assertEqual(list(work.glob('crumbs*.tmp')), [])

    def test_install_a_offline_b_failed_build_and_single_boot_rebuild_isolation(self):
        schema_a = {'rfail': [{'fields': {'f': 'str', 'r': 'str', 'at': 'int'}, 'exact': True, 'src': 'a.py:1'}]}
        crumbs_a = ['build_a.py:11']
        crumbs_b = ['build_b.py:99']

        with tempfile.TemporaryDirectory() as tmp, _Sandbox(tmp) as sb:
            state, ids = {}, list(mod.TESTBED_BOOT_PATCHES)
            current_build = {'tag': b'A', 'crumbs': crumbs_a, 'schema': schema_a, 'fail': False}

            def dynamic_build(todo, patch_ids, wormtest=None, campaign_target=None, optest=None, roleplay=None):
                if current_build['fail']:
                    raise RuntimeError('simulated build failure')
                return {
                    name: (
                        b'patched-' + current_build['tag'] + b'-' + name.encode(),
                        {'ai-log': {'ok': True, 'log_schema': current_build['schema'],
                                    'crumbs': list(current_build['crumbs'])}},
                    )
                    for name in todo
                }

            sb.built.side_effect = dynamic_build

            def run_rfail_log(g_clock):
                line = f'AIMOD {{e : rfail, f : Atreides, r : hunt, at : 0, g : {g_clock}, t : {g_clock}}}\n'
                log_path = _write(sb.game / 'game.log', line)
                newest_boot = max((sb.game / n).stat().st_mtime_ns for n in mod.BOOTS)
                os.utime(log_path, ns=(newest_boot + 1_000_000_000, newest_boot + 1_000_000_000))
                _, report = mod.cmd_log(_log_args())
                archived = Path(report['archive'])
                rfail_findings = [f for f in report['findings'] if f['kind'] == 'rfail']
                return report, archived, rfail_findings

            # 1. Install build A: crumbs popped from printable report and stored on both boot records.
            out_buf = io.StringIO()
            with contextlib.redirect_stdout(out_buf):
                mod.patch_boots(state, ids)
            printed = out_buf.getvalue()
            self.assertNotIn('build_a.py:11', printed)
            self.assertNotIn("'crumbs'", printed)
            self.assertNotIn("'log_schema'", printed)
            for name in mod.BOOTS:
                self.assertEqual(state['boot'][name]['crumbs'], crumbs_a)
                self.assertEqual(state['boot'][name]['log_schema'], schema_a)
            self.assertFalse((sb.work / 'crumbs.json').exists())

            report, archived, findings = run_rfail_log(10)
            self.assertTrue(report['source_map_available'])
            self.assertEqual(logarchive.source_map(archived), crumbs_a)
            self.assertEqual(logarchive.log_schema(archived), schema_a)
            self.assertEqual(findings[0]['message'], 'hunt: build_a.py:11')

            # 2. Offline build B (via behave.install) + even a stray work/crumbs.json cannot hijack A's logs.
            with patch.object(behave, 'TRAP_LOG', False), \
                    patch.object(behave, '_install', side_effect=lambda *_a: (behave.CRUMBS.extend(crumbs_b) or {'ok': 1}, 1)):
                offline_rep, _ = behave.install(SimpleNamespace(), {'log': 1}, set())
            self.assertEqual(offline_rep['crumbs'], crumbs_b)
            self.assertFalse((sb.work / 'crumbs.json').exists())
            _write(sb.work / 'crumbs.json', json.dumps(crumbs_b))  # stray file on disk must be ignored

            report, archived, findings = run_rfail_log(20)
            self.assertTrue(report['source_map_available'])
            self.assertEqual(logarchive.source_map(archived), crumbs_a)
            self.assertEqual(findings[0]['message'], 'hunt: build_a.py:11')

            # 3. A failed build_boots leaves installed state and A's source map untouched.
            first, second = mod.BOOTS
            _write(sb.game / first, b'vanilla ' + first.encode())
            current_build['fail'] = True
            with self.assertRaisesRegex(RuntimeError, 'simulated build failure'):
                mod.patch_boots(state, ids)
            self.assertEqual(state['boot'][first]['crumbs'], crumbs_a)
            self.assertEqual(state['boot'][second]['crumbs'], crumbs_a)
            # Restore first boot's patched bytes from build A to verify A's state stayed intact.
            _write(sb.game / first, b'patched-A-' + first.encode())
            report, archived, findings = run_rfail_log(30)
            self.assertTrue(report['source_map_available'])
            self.assertEqual(findings[0]['message'], 'hunt: build_a.py:11')

            # 4. Rebuilding ONLY one boot with build B's crumbs creates a conflict -> unknown source map (never B!).
            current_build.update(tag=b'B', crumbs=crumbs_b, fail=False)
            _write(sb.game / first, b'vanilla ' + first.encode())
            mod.patch_boots(state, ids)
            self.assertEqual(sb.last_todo(), [first])
            self.assertEqual(state['boot'][first]['crumbs'], crumbs_b)
            self.assertEqual(state['boot'][second]['crumbs'], crumbs_a)

            report, archived, findings = run_rfail_log(40)
            self.assertFalse(report['source_map_available'])
            self.assertIsNone(logarchive.source_map(archived))
            self.assertNotIn('build_b.py:99', findings[0]['message'])
            self.assertNotIn('build_a.py:11', findings[0]['message'])
            self.assertIn('step 0', findings[0]['message'])

            # 5. Once the second boot is also rebuilt with build B so both agree, build B's locations apply.
            _write(sb.game / second, b'vanilla ' + second.encode())
            mod.patch_boots(state, ids)
            self.assertEqual(sb.last_todo(), [second])
            report, archived, findings = run_rfail_log(50)
            self.assertTrue(report['source_map_available'])
            self.assertEqual(logarchive.source_map(archived), crumbs_b)
            self.assertEqual(findings[0]['message'], 'hunt: build_b.py:99')

            # 6. Source drift for build C without rebuilding both boots revokes trust (even if only one boot updates).
            _write(sb.mod_dir / 'tools' / 'rules' / 'doctrine.py', 'RULE_V = 99\n')
            report, archived, findings = run_rfail_log(60)
            self.assertFalse(report['source_map_available'])
            self.assertIsNone(logarchive.source_map(archived))
            self.assertIn('step 0', findings[0]['message'])
            # Simulate a partial state where only the first boot carries the new tool hash and crumbs.
            state['boot'][first]['tool'] = mod.tool_hash()
            state['boot'][first]['crumbs'] = ['build_c.py:77']
            mod.save_state(state)
            report, archived, findings = run_rfail_log(70)
            self.assertFalse(report['source_map_available'])
            self.assertIsNone(logarchive.source_map(archived))
            self.assertNotIn('build_c.py:77', findings[0]['message'])
            self.assertIn('step 0', findings[0]['message'])

    def test_legacy_boot_records_leave_source_map_unknown_while_preserving_verified_schema(self):
        schema = {'rfail': [{'fields': {'f': 'str', 'r': 'str', 'at': 'int'}, 'exact': True, 'src': 'legacy.py:1'}]}

        with tempfile.TemporaryDirectory() as tmp, _Sandbox(tmp) as sb:
            state, ids = {}, list(mod.TESTBED_BOOT_PATCHES)
            sb.built.side_effect = lambda todo, *_a, **_kw: {
                name: (b'patched-' + name.encode(), {'ai-log': {'ok': True, 'log_schema': schema}})
                for name in todo
            }
            mod.patch_boots(state, ids)
            # Strip 'crumbs' completely to simulate pre-5b state.json records, and plant a stray work/crumbs.json.
            for rec in state['boot'].values():
                rec.pop('crumbs', None)
            mod.save_state(state)
            _write(sb.work / 'crumbs.json', '["unverified.py:55"]\n')

            log_path = _write(sb.game / 'game.log',
                              'AIMOD {e : rfail, f : Atreides, r : hunt, at : 0, g : 15, t : 15}\n')
            newest_boot = max((sb.game / n).stat().st_mtime_ns for n in mod.BOOTS)
            os.utime(log_path, ns=(newest_boot + 1_000_000_000, newest_boot + 1_000_000_000))

            _, report = mod.cmd_log(_log_args())
            archived = Path(report['archive'])
            self.assertFalse(report['source_map_available'])
            self.assertIsNone(logarchive.source_map(archived))
            self.assertEqual(logarchive.log_schema(archived), schema)
            _, loaded_schema = logdata.load_prepared(archived)
            self.assertEqual(loaded_schema, schema)
            rfail = [f for f in report['findings'] if f['kind'] == 'rfail'][0]
            self.assertIn('step 0', rfail['message'])
            self.assertNotIn('unverified.py:55', rfail['message'])

    def test_existing_verified_archives_keep_frozen_source_map_and_schema(self):
        schema = {'rfail': [{'fields': {'f': 'str', 'r': 'str', 'at': 'int'}, 'exact': True, 'src': 'arch.py:1'}]}
        raw = b'AIMOD {e : rfail, f : Atreides, r : hunt, at : 0, g : 25, t : 25}\n'
        with tempfile.TemporaryDirectory() as tmp:
            # Pre-5b archive shape: top-level crumbs + source_map_matches_build, installed_boots without per-boot crumbs.
            archived = logarchive.archive(raw, Path(tmp), {
                'installed_boots': {
                    'hlboot.dat': {'log_schema': schema},
                    'hlbootdx.dat': {'log_schema': schema},
                },
                'crumbs': ['archived_rule.py:42'],
                'source_map_matches_build': True,
            })
            self.assertEqual(logarchive.source_map(archived), ['archived_rule.py:42'])
            self.assertEqual(logarchive.log_schema(archived), schema)
            _, loaded_schema = logdata.load_prepared(archived)
            self.assertEqual(loaded_schema, schema)

            with contextlib.redirect_stdout(io.StringIO()):
                _, report = mod.cmd_log(_log_args(file=str(archived)))
            self.assertTrue(report['source_map_available'])
            rfail = [f for f in report['findings'] if f['kind'] == 'rfail'][0]
            self.assertEqual(rfail['message'], 'hunt: archived_rule.py:42')


@unittest.skipUnless(_HAS_PROBE, 'requires work/data.original.cdb and backup/hlboot.dat')
class CommandProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from campaign_probe import Probe
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # release ~1.1 GB build (test_suite_memory.py)

    def test_probe_build_leaves_no_stale_cx_helpers(self):
        cx = next(f['cx'] for f in self.p.frames.values() if 'cx' in f)
        self.assertFalse(hasattr(cx, 'helpers'))
        self.assertIsNone(FB.trap_hook)

    def test_emitted_dact_and_dstop_declarations_present(self):
        self.assertIn('dact', self.p.log_schema)
        self.assertIn('dstop', self.p.log_schema)


if __name__ == '__main__':
    unittest.main()
