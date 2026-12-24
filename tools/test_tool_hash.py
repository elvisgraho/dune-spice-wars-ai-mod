"""Real mod.tool_hash invalidation, per-boot reuse, and cmd_log trust tests (no real game/doc edits)."""
import argparse
import contextlib
import hashlib
import importlib.metadata
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import logarchive
import mod


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding='utf-8')
    return path


def _log_args(**overrides):
    defaults = {
        'file': None, 'faction': None, 'all': False, 'raw': False, 'details': False,
        'json': False, 'events_jsonl': False, 'event': None, 'entity': None,
        'order': None, 'session': None, 'strict': False, 'score': False,
        'around': None, 'worm_episodes': False, 'window': 60,
    }
    defaults.update(overrides)
    return argparse.Namespace(**defaults)


class _Sandbox:
    """Isolated temporary ai-mod + game directory exercising the real mod.tool_hash and mod.build_sources."""

    def __init__(self, root):
        self.root = Path(root)
        self.game = self.root / 'game'
        self.mod_dir = self.game / 'ai-mod'
        self.work = self.mod_dir / 'work'
        self.backup = self.mod_dir / 'backup'
        self.state_path = self.work / 'state.json'
        self.game.mkdir(parents=True)

        self.vanilla = {}
        for name in mod.BOOTS:
            data = b'vanilla ' + name.encode()
            _write(self.game / name, data)
            self.vanilla[name] = hashlib.sha256(data).hexdigest()

        # Minimal Python build graph matching BUILD_ROOTS, tools/rules/, and an imported helper.
        tools = self.mod_dir / 'tools'
        for name in mod.BUILD_ROOTS:
            body = 'import helper\n' if name == 'behave.py' else f'NAME = {name!r}\n'
            _write(tools / name, body)
        _write(tools / 'helper.py', 'VALUE = 1\n')
        _write(tools / 'unreferenced.py', 'UNUSED = 1\n')
        _write(tools / 'rules' / 'doctrine.py', 'RULE_V = 1\n')

        # Compiled non-Python inputs.
        self.ailog = _write(self.mod_dir / 'testbed' / 'ailog.json', '{"micro_repeats": false}\n')
        self.doctrine = _write(
            self.mod_dir / 'docs' / 'strategy' / 'DOCTRINE.md',
            '## Atreides\n#### Style Line (45)\n| Unit | Early | Late | Siege | Hold |\n',
        )
        self.armory = _write(
            self.mod_dir / 'docs' / 'strategy' / 'ARMORY-OPS.md',
            '### Atreides\n| Unit | Field | Siege | Hold |\n| Trooper | A | B | C |\n',
        )
        self.original_cdb = _write(self.work / 'data.original.cdb', '{"sheets": [{"name": "unit", "lines": []}]}\n')
        self.effective_cdb = _write(self.work / 'data.effective.cdb', '{"sheets": [{"name": "unit", "lines": []}]}\n')

        # Unrelated docs prose that must NOT be hashed.
        self.unrelated_strategy = _write(self.mod_dir / 'docs' / 'strategy' / 'GENERAL.md', 'General strategy prose.\n')
        self.unrelated_doc = _write(self.mod_dir / 'docs' / 'AI-POLICY.md', 'Policy notes.\n')

        self.stack = contextlib.ExitStack()
        self.built = None

    def __enter__(self):
        # Stub builder deliberately returns identical bytes every time to prove invalidation relies on tool_hash,
        # not on offline output byte comparison.
        def stub_build(todo, patch_ids, wormtest=None, campaign_target=None, optest=None, roleplay=None):
            return {name: (b'patched-' + name.encode(), {'ai-log': {'ok': True, 'crumbs': ['rules/doctrine.py:1']}})
                    for name in todo}

        self.stack.enter_context(patch.object(mod, 'MOD', self.mod_dir))
        self.stack.enter_context(patch.object(mod, 'GAME', self.game))
        self.stack.enter_context(patch.object(mod, 'WORK', self.work))
        self.stack.enter_context(patch.object(mod, 'BACKUP', self.backup))
        self.stack.enter_context(patch.object(mod, 'STATE', self.state_path))
        self.stack.enter_context(patch.object(mod, 'BASELINE', {'files': self.vanilla}))
        self.stack.enter_context(patch.object(mod, 'require_game_closed'))
        self.built = self.stack.enter_context(patch.object(mod, 'build_boots', side_effect=stub_build))
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        return self

    def __exit__(self, *exc):
        self.stack.close()

    def last_todo(self):
        return list(self.built.call_args.args[0])


class ToolHashInvalidationTests(unittest.TestCase):
    def test_each_compiled_input_rebuilds_both_boots_once_and_next_run_reuses(self):
        with tempfile.TemporaryDirectory() as tmp, _Sandbox(tmp) as sb:
            state, ids = {}, list(mod.TESTBED_BOOT_PATCHES)

            # Initial patch builds both boots.
            mod.patch_boots(state, ids)
            self.assertEqual(sb.last_todo(), list(mod.BOOTS))
            # Immediate repeat reuses both boots.
            mod.patch_boots(state, ids)
            self.assertEqual(sb.last_todo(), [])

            mutations = [
                ('DOCTRINE.md weight edit', lambda: _write(
                    sb.doctrine,
                    '## Atreides\n#### Style Line (46)\n| Unit | Early | Late | Siege | Hold |\n',
                )),
                ('ARMORY-OPS.md gear edit', lambda: _write(
                    sb.armory,
                    '### Atreides\n| Unit | Field | Siege | Hold |\n| Trooper | A + D | B | C |\n',
                )),
                ('data.original.cdb edit with effective present', lambda: _write(
                    sb.original_cdb,
                    '{"sheets": [{"name": "unit", "lines": [{"id": "U1"}]}]}\n',
                )),
                ('data.effective.cdb edit', lambda: _write(
                    sb.effective_cdb,
                    '{"sheets": [{"name": "unit", "lines": [{"id": "U2"}]}]}\n',
                )),
                ('data.effective.cdb removed', lambda: sb.effective_cdb.unlink()),
                ('data.original.cdb edit without effective', lambda: _write(
                    sb.original_cdb,
                    '{"sheets": [{"name": "unit", "lines": [{"id": "U3"}]}]}\n',
                )),
                ('data.original.cdb removed', lambda: sb.original_cdb.unlink()),
                ('data.original.cdb added back', lambda: _write(
                    sb.original_cdb,
                    '{"sheets": [{"name": "unit", "lines": [{"id": "U3b"}]}]}\n',
                )),
                ('data.effective.cdb added back', lambda: _write(
                    sb.effective_cdb,
                    '{"sheets": [{"name": "unit", "lines": [{"id": "U4"}]}]}\n',
                )),
                ('BUILD_ROOTS python edit', lambda: _write(
                    sb.mod_dir / 'tools' / 'boot.py',
                    'NAME = "boot.py"\nCHANGED = True\n',
                )),
                ('rules/ python edit', lambda: _write(
                    sb.mod_dir / 'tools' / 'rules' / 'doctrine.py',
                    'RULE_V = 2\n',
                )),
                ('imported helper python edit', lambda: _write(
                    sb.mod_dir / 'tools' / 'helper.py',
                    'VALUE = 2\n',
                )),
                ('ailog.json edit', lambda: _write(
                    sb.ailog,
                    '{"micro_repeats": true}\n',
                )),
            ]

            for label, mutate in mutations:
                with self.subTest(label):
                    before_hash = mod.tool_hash()
                    mutate()
                    after_hash = mod.tool_hash()
                    self.assertNotEqual(after_hash, before_hash, f'tool_hash did not change for {label}')

                    # First run after mutation rebuilds both boots (even though stub output bytes are identical).
                    mod.patch_boots(state, ids)
                    self.assertEqual(sb.last_todo(), list(mod.BOOTS))
                    self.assertEqual({r['tool'] for r in state['boot'].values()}, {after_hash})

                    # Next unchanged run reuses both boots.
                    mod.patch_boots(state, ids)
                    self.assertEqual(sb.last_todo(), [])

    def test_crashlink_version_change_invalidates_tool_hash(self):
        with tempfile.TemporaryDirectory() as tmp, _Sandbox(tmp) as sb:
            state, ids = {}, list(mod.TESTBED_BOOT_PATCHES)
            with patch.object(importlib.metadata, 'version', return_value='1.0.0'):
                h1 = mod.tool_hash()
                mod.patch_boots(state, ids)
                self.assertEqual(sb.last_todo(), list(mod.BOOTS))
                mod.patch_boots(state, ids)
                self.assertEqual(sb.last_todo(), [])

            with patch.object(importlib.metadata, 'version', return_value='1.0.1'):
                h2 = mod.tool_hash()
                self.assertNotEqual(h2, h1)
                mod.patch_boots(state, ids)
                self.assertEqual(sb.last_todo(), list(mod.BOOTS))
                mod.patch_boots(state, ids)
                self.assertEqual(sb.last_todo(), [])

    def test_unrelated_docs_and_unimported_tools_do_not_change_hash_or_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp, _Sandbox(tmp) as sb:
            state, ids = {}, list(mod.TESTBED_BOOT_PATCHES)
            mod.patch_boots(state, ids)
            self.assertEqual(sb.last_todo(), list(mod.BOOTS))
            baseline_hash = mod.tool_hash()

            edits = [
                ('docs/strategy/GENERAL.md prose edit', lambda: _write(sb.unrelated_strategy, 'Updated prose.\n')),
                ('docs/AI-POLICY.md prose edit', lambda: _write(sb.unrelated_doc, 'Updated policy.\n')),
                ('new unrelated doc file', lambda: _write(sb.mod_dir / 'docs' / 'strategy' / 'Atreides.md', 'Notes.\n')),
                ('unimported tools/ python file', lambda: _write(sb.mod_dir / 'tools' / 'unreferenced.py', 'UNUSED = 2\n')),
            ]
            for label, mutate in edits:
                with self.subTest(label):
                    mutate()
                    self.assertEqual(mod.tool_hash(), baseline_hash)
                    mod.patch_boots(state, ids)
                    self.assertEqual(sb.last_todo(), [])

    def test_per_boot_reuse_and_atomic_cleanup_preserved(self):
        with tempfile.TemporaryDirectory() as tmp, _Sandbox(tmp) as sb:
            state, ids = {}, list(mod.TESTBED_BOOT_PATCHES)
            mod.patch_boots(state, ids)
            self.assertEqual(sb.last_todo(), list(mod.BOOTS))

            # Restore only the first boot back to vanilla while keeping the second patched and up to date.
            first, second = mod.BOOTS
            _write(sb.game / first, b'vanilla ' + first.encode())

            mod.patch_boots(state, ids)
            self.assertEqual(sb.last_todo(), [first])
            self.assertNotIn('pending', state)
            self.assertEqual(list(sb.game.glob('*.aimod.tmp')), [])
            # Next run reuses both boots.
            mod.patch_boots(state, ids)
            self.assertEqual(sb.last_todo(), [])

    def test_cmd_log_trusts_matching_build_and_rejects_drifted_compiled_data(self):
        with tempfile.TemporaryDirectory() as tmp, _Sandbox(tmp) as sb:
            state, ids = {}, list(mod.TESTBED_BOOT_PATCHES)
            mod.patch_boots(state, ids)
            boots = {n: state['boot'][n]['patched'] for n in mod.BOOTS}
            state['launch'] = {'scenario': {'speed': 8}, 'boot_sha256': boots, 'at_ns': 1}
            mod.save_state(state)

            def run_log(tag):
                payload = json.dumps({'e': 'dmode', 'g': 10, 't': 10, 'f': 'Atreides', 'm': 1, 'tag': tag})
                log_path = _write(sb.game / 'game.log', f'AIMOD {payload}\n')
                newest_boot = max((sb.game / n).stat().st_mtime_ns for n in mod.BOOTS)
                os.utime(log_path, ns=(newest_boot + 1_000_000_000, newest_boot + 1_000_000_000))
                _, report = mod.cmd_log(_log_args())
                meta = logarchive.inspect_archive(Path(report['archive']))['metadata']
                return report, meta

            # Matching build: trusted.
            report, meta = run_log('matching')
            self.assertTrue(report['source_map_available'])
            self.assertTrue(meta['source_map_matches_build'])
            self.assertEqual(meta['launch']['status'], 'bound_launch_only')

            # A stale launch shouldn't inherit a newer build's valid source map as proof of the run.
            state['launch']['boot_sha256'] = {**boots, mod.BOOTS[0]: 'earlier-boot'}
            mod.save_state(state)
            report, meta = run_log('different-launch')
            self.assertTrue(report['source_map_available'])
            self.assertEqual(meta['launch']['status'], 'unknown')
            state['launch']['boot_sha256'] = boots
            mod.save_state(state)

            # A half-written rule or interrupted memory sample mustn't lose the only copy of a match.
            with patch.object(mod, 'tool_hash', side_effect=SyntaxError('mid-edit')), contextlib.redirect_stderr(io.StringIO()):
                memory = _write(sb.game / 'game.memory.json', '[[0,')
                report, meta = run_log('mid-edit')
                self.assertFalse(report['source_map_available'])
                self.assertIsNone(meta['memory'])
                self.assertEqual(meta['launch']['status'], 'bound_launch_only')
                memory.unlink()

            # Unrelated prose edit: still trusted.
            _write(sb.unrelated_strategy, 'More unrelated prose.\n')
            report, meta = run_log('unrelated-doc')
            self.assertTrue(report['source_map_available'])
            self.assertTrue(meta['source_map_matches_build'])

            # Drift in any newly-hashed compiled input without rebuilding boots revokes trust.
            for tag, mutate in (
                ('doctrine-drift', lambda: _write(
                    sb.doctrine, '## Atreides\n#### Style Line (46)\n| Unit | Early | Late | Siege | Hold |\n')),
                ('armory-drift', lambda: _write(
                    sb.armory, '### Atreides\n| Unit | Field | Siege | Hold |\n| Trooper | A + D | B | C |\n')),
                ('original-cdb-drift', lambda: _write(
                    sb.original_cdb, '{"sheets": [{"name": "unit", "lines": [{"id": "DRIFT"}]}]}\n')),
            ):
                with self.subTest(tag):
                    mutate()
                    report, meta = run_log(tag)
                    self.assertFalse(report['source_map_available'])
                    self.assertFalse(meta['source_map_matches_build'])
                    self.assertEqual(meta['launch']['status'], 'bound_launch_only')
                    # Rebuilding restores trust.
                    mod.patch_boots(state, ids)
                    mod.save_state(state)
                    report, meta = run_log(tag + '-rebuilt')
                    self.assertTrue(report['source_map_available'])
                    self.assertTrue(meta['source_map_matches_build'])

    def test_real_repo_build_inputs_include_compiled_tables_only(self):
        labels = {label for label, _ in mod.build_inputs()}
        self.assertIn('testbed/ailog.json', labels)
        self.assertIn('docs/strategy/DOCTRINE.md', labels)
        self.assertIn('docs/strategy/ARMORY-OPS.md', labels)
        self.assertNotIn('docs/strategy/GENERAL.md', labels)
        self.assertNotIn('docs/AI-POLICY.md', labels)
        self.assertEqual(len(mod.tool_hash()), 16)


if __name__ == '__main__':
    unittest.main()
