"""Reader-boundary and evidence-integrity regressions, including reused match IDs."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import aireport
import logarchive
import logdata
import logfeedback
import mod
from test_logfeedback import event, folder


class ValidationTests(unittest.TestCase):
    def test_an_incomplete_command_row_parses_but_fails_validation(self):
        rows = aireport.parse_lines(['AIMOD {e : dact, f : Fremen, k : Move, g : 1}'])
        self.assertEqual(rows[0]['_parse'], 'full')
        report = logfeedback.analyze(rows)
        self.assertEqual(report['coverage']['validation']['invalid_events'], 1)
        self.assertTrue(logfeedback.failed_validation(report))

    def test_nonfinite_numbers_are_flagged_and_exported_json_stays_strict(self):
        rows = logdata.prepare([event('dact', float('inf'), a={'id': 77.0}, k='Move', _line=4)])
        record = logdata.export_record(rows[0], 'a' * 64)
        encoded = json.dumps(record, allow_nan=False)
        self.assertIsNone(json.loads(encoded)['event']['g'])
        self.assertIsInstance(record['event']['a']['id'], int)
        self.assertTrue(record['validation_errors'])
        self.assertEqual(record['record_id'], 'a' * 64 + ':4')

    def test_a_null_end_reason_is_valid_but_a_missing_one_is_not(self):
        self.assertFalse(logdata.validate(event('end', type='Military', why=None)))
        self.assertTrue(logdata.validate(event('end', type='Military')))

    def test_a_row_without_a_game_clock_fails_validation_instead_of_using_app_time(self):
        rows = [{'e': 'dact', 't': 500, 'f': 'Fremen', 'a': {'id': 77}, 'k': 'Move'}]
        report = logfeedback.analyze(rows)
        self.assertEqual(report['coverage']['missing_game_clocks'], 1)
        self.assertTrue(logfeedback.failed_validation(report))

class SessionTests(unittest.TestCase):
    def test_reused_order_ids_in_concatenated_matches_stay_separate_sessions(self):
        rows = [event('order', 5, oid=1, type='Military'), event('end', 20, oid=1, type='Military', why='Success'),
                event('order', 0, oid=1, type='Military'), event('end', 10, oid=1, type='Military', why='Cancel')]
        report = logfeedback.analyze(rows)
        self.assertTrue(report['multiple_sessions'])
        self.assertEqual(len(report['sessions']), 2)
        self.assertEqual(report['sessions'][0]['factions'][0]['end_Success'], 1)
        self.assertEqual(report['sessions'][1]['factions'][0]['end_Cancel'], 1)
        self.assertEqual(logfeedback.analyze(rows, session=2)['session'], 2)

    def test_a_game_clock_reset_starts_a_session_but_tiny_reordering_does_not(self):
        rows = logdata.prepare([event('x', 20, t=10), event('x', 19.9, t=10.1), event('x', 20, t=0)])
        self.assertEqual([e['_session'] for e in rows], [1, 1, 2])

    def test_entity_filter_does_not_match_an_order_id_and_order_filter_does(self):
        e = logdata.prepare([event('aw', a=[{'id': 77}], n=1, oid=88)])[0]
        self.assertTrue(logdata.matches(e, entity=77))
        self.assertFalse(logdata.matches(e, entity=88))
        self.assertTrue(logdata.matches(e, order=88))


class IntegrityTests(unittest.TestCase):
    def test_memory_samples_survive_the_archive_and_print_one_line(self):
        samples = [[0.0, 10, 3000.4, 3500.0], [10.0, 1810, 4200.0, 4600.0], [20.0, 3610, 5400.0, 5800.0]]
        with folder() as path:
            log = logarchive.archive(b'x', path, {'memory': logarchive.memory_record(samples)})
            meta = logarchive.inspect_archive(log)['metadata']
        line = logarchive.memory_line(meta)
        self.assertEqual(line, 'memory: ws start/peak/last 3000/5400/5400 MB, private 3500/5800/5800 MB, '
                               'working set growth +2400 MB per game hour')
        self.assertIsNone(logarchive.memory_line({}))  # logs archived before memory sampling
        self.assertIsNone(logarchive.memory_record(None))

    def test_archive_keeps_raw_bytes_and_a_tampered_log_drops_its_source_map(self):
        with folder() as path:
            raw = b'header\r\nAIMOD {e : x, g : 1}\r\n\xff'
            log = logarchive.archive(raw, path, {'crumbs': ['old.py:7'], 'source_map_matches_build': True})
            self.assertEqual(log.read_bytes(), raw)
            self.assertEqual(logarchive.inspect_archive(log)['status'], 'verified')
            log.write_bytes(raw + b'changed')
            self.assertEqual(logarchive.inspect_archive(log)['status'], 'mismatch')
            self.assertIsNone(logarchive.source_map(log))

    def test_a_changed_or_swapped_sidecar_gives_no_source_map(self):
        with folder() as path:
            log = logarchive.archive('one', path, {'crumbs': ['a:1'], 'source_map_matches_build': True})
            other = logarchive.archive('two', path, {'crumbs': ['b:2'], 'source_map_matches_build': True})
            log.with_suffix('.meta.json').write_bytes(other.with_suffix('.meta.json').read_bytes())
            self.assertIsNone(logarchive.source_map(log))
            data = json.loads(other.with_suffix('.meta.json').read_text())
            data['crumbs'] = ['wrong:99']
            other.with_suffix('.meta.json').write_text(json.dumps(data))
            self.assertIsNone(logarchive.source_map(other))

    def test_invalid_and_legacy_metadata_give_no_source_map(self):
        with folder() as path:
            log = path / 'old.log'
            log.write_bytes(b'old')
            meta = log.with_suffix('.meta.json')
            meta.write_text('[]')
            self.assertEqual(logarchive.inspect_archive(log)['status'], 'invalid')
            meta.write_text('{"format": 2, "crumbs": ["unbound.py:1"]}')
            self.assertEqual(logarchive.inspect_archive(log)['status'], 'legacy_unbound')
            self.assertIsNone(logarchive.source_map(log))

    def test_an_interrupted_archive_is_never_reused_as_verified(self):
        with folder() as path:
            write = logarchive._atomic_write

            def interrupted(target, data):
                if target.name.endswith('.meta.json'):
                    raise OSError('simulated interruption')
                write(target, data)

            with patch.object(logarchive, '_atomic_write', side_effect=interrupted):
                with self.assertRaises(OSError):
                    logarchive.archive('data', path, {})
            orphan = next(path.glob('*.log'))
            self.assertEqual(logarchive.inspect_archive(orphan)['status'], 'missing')
            recovered = logarchive.archive('data', path, {})
            self.assertNotEqual(recovered, orphan)
            self.assertEqual(logarchive.inspect_archive(recovered)['status'], 'verified')
            self.assertEqual(orphan.read_text(), 'data')


class ExportCliTests(unittest.TestCase):
    def run_cli(self, log, *args):
        return subprocess.run([sys.executable, str(Path(mod.__file__)), 'log', str(log), *args],
                              text=True, capture_output=True, env=dict(os.environ, PYTHONIOENCODING='utf-8'))

    def test_jsonl_export_keeps_session_line_and_unique_record_ids(self):
        with folder() as path:
            log = path / 'combined.log'
            raw = (b'AIMOD {e : order, f : Fremen, oid : 1, type : Military, tgt : {id : 77}, g : 5}\n'
                   b'AIMOD {e : order, f : Fremen, oid : 1, type : Military, tgt : {id : 77}, g : 0}\n')
            log.write_bytes(raw)
            result = self.run_cli(log, '--events-jsonl', '--entity', '77')
            self.assertEqual(result.returncode, 0, result.stderr)
            records = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual([r['session'] for r in records], [1, 2])
            self.assertEqual([r['line'] for r in records], [1, 2])
            self.assertEqual(records[0]['source_sha256'], hashlib.sha256(raw).hexdigest())
            self.assertNotEqual(records[0]['record_id'], records[1]['record_id'])
            self.assertIsInstance(records[0]['event']['oid'], int)
            selected = self.run_cli(log, '--events-jsonl', '--order', '1', '--session', '2')
            self.assertEqual(len(selected.stdout.splitlines()), 1)
            self.assertNotEqual(self.run_cli(log, '--around', '00:01').returncode, 0)

    def test_strict_exits_nonzero_on_incomplete_data_after_valid_json(self):
        with folder() as path:
            log = path / 'bad.log'
            log.write_text('AIMOD {e : dact, f : Fremen, k : Move, g : 1}\n')
            result = self.run_cli(log, '--json', '--strict')
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout)['coverage']['validation']['invalid_events'], 1)


if __name__ == '__main__':
    unittest.main()
