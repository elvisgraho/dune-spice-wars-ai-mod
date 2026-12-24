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
import econjoin
import logarchive
import logdata
import logfeedback
import mod
import tradeledger
from test_logfeedback import event, folder


class ValidationTests(unittest.TestCase):
    def test_worm_deaths_follow_owner_in_filtered_exports_feedback_and_timeline(self):
        events = aireport.parse_lines([
            f'AIMOD {{e : weaten, o : {owner}, a : {{id : {i}}}, fled : -1, moves : -1, g : 40, t : 5}}'
            for i, owner in enumerate(('Corrino', 'Fremen', 'null'), 1)])
        rows = logdata.prepare(events)
        self.assertEqual([e for e in rows if logdata.matches(e, 'Corrino')], rows[:1])
        self.assertNotIn('f', rows[0])
        self.assertFalse(logdata.matches({'e': 'other', 'o': 'Corrino'}, 'Corrino'))
        report = logfeedback.analyze(events, 'Corrino', ['weaten'])
        self.assertEqual(report['event_counts'], {'weaten': 1})
        self.assertEqual(aireport.around(rows, 40, 1, 'Corrino').count('weaten'), 1)

    def test_observer_rows_include_both_sides_without_attributing_unrelated_targets(self):
        ours, theirs = {'o': 'Corrino'}, {'o': 'Fremen'}
        for row in ({'e': 'edmg', 'v': ours, 'src': theirs},
                    {'e': 'edead', 'v': theirs, 'kl': ours},
                    {'e': 'bdead', 'o': 'Corrino', 'kl': theirs},
                    {'e': 'sown', 'o0': 'Corrino', 'o1': 'Fremen'}):
            self.assertTrue(logdata.matches(row, 'Corrino'))
            self.assertTrue(logdata.matches(row, 'Fremen'))
            self.assertFalse(logdata.matches(row, 'Atreides'))
        self.assertFalse(logdata.matches({'e': 'order', 'f': 'Fremen', 'tgt': ours}, 'Corrino'))
        self.assertFalse(logdata.matches({'e': 'edead', 'kl': None, 'v': 17}, 'Corrino'))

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

    def test_entity_filter_keeps_numeric_village_references_in_focus_and_goal_history(self):
        events = aireport.parse_lines([
            'AIMOD {e : afocus, f : Corrino, st : set, why : score, tgt : 857, sc : 91, g : 1}',
            'AIMOD {e : gfx, f : Corrino, st : nocand, rev : 0, tgt : 857, n : 27, g : 2}',
            'AIMOD {e : gack, f : Corrino, op : set, kind : capture, tgt : 857, rev : 2, g : 3}',
            'AIMOD {e : afocus, f : Corrino, st : set, tgt : 935, sc : 857, g : 4}',
            'AIMOD {e : chbuy, f : Corrino, tgt : 857, g : 5}',
        ])
        rows = logdata.prepare(events)
        self.assertEqual([e for e in rows if logdata.matches(e, entity=857)], rows[:3])
        report = logfeedback.analyze(events, faction='Corrino', entity=857)
        self.assertEqual(report['event_counts'], {'afocus': 1, 'gfx': 1, 'gack': 1})

    def test_entity_filter_follows_armies_without_matching_distances_counts_or_status_codes(self):
        events = aireport.parse_lines([
            'AIMOD {e : phase, oid : 111, arm : 3416/77/-|77/88/-, g : 4}',
            'AIMOD {e : occ, occ : [3416,77], con : [88], g : 5}',
            'AIMOD {e : open, a : [77,3416], tgts : [{id : 53, ps : 88}], g : 6}',
            'AIMOD {e : mflux, a : [77], from : [4], to : [10], g : 7}',
            'AIMOD {e : nlarm, id : 4, g : 8}',
            'AIMOD {e : bdead, uid : 4, psid : 88, b : {id : 53}, g : 9}',
        ])
        for uid, lines in [(77, [1, 2, 3, 4]), (88, [2, 3, 6]), (53, [3, 6]), (4, []), (341, [])]:
            self.assertEqual([e['_line'] for e in events if logdata.matches(e, entity=uid)], lines)
        self.assertTrue(logdata.matches({'e': 'sact', 'sel': [77, 88]}, entity=77))
        self.assertFalse(logdata.matches(events[0], entity=77, order=999))

    def test_faction_filter_keeps_observer_evidence_without_changing_the_killer(self):
        death = {'e': 'edead', 'lasts': {'o': 'Corrino'}, 'kl': {'o': 'Fremen'}}
        for row in ({'e': 'rsfull', 'a': {'o': 'Corrino'}},
                    {'e': 'rsnoslot', 's': {'o': 'Corrino'}}, death):
            self.assertTrue(logdata.matches(row, faction='Corrino'))
            self.assertFalse(logdata.matches(row, faction='Atreides'))
        self.assertEqual(death['kl']['o'], 'Fremen')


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

    def test_strict_log_without_telemetry_still_emits_json(self):
        with folder() as path:
            log = path / 'no_events.log'
            log.write_text('loading game\n')
            result = self.run_cli(log, '--json', '--strict')
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(json.loads(result.stdout)['coverage']['input_events'], 0)

    def test_strict_exits_nonzero_on_incomplete_data_after_valid_json(self):
        with folder() as path:
            log = path / 'bad.log'
            log.write_text('AIMOD {e : dact, f : Fremen, k : Move, g : 1}\n')
            result = self.run_cli(log, '--json', '--strict')
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout)['coverage']['validation']['invalid_events'], 1)


class ReaderTests(unittest.TestCase):
    def test_five_line_fixture_keeps_lines_sessions_parse_failure_and_reader_parity(self):
        with folder() as path:
            log = path / 'fixture.log'
            log.write_text('\n'.join([
                'AIMOD {e : snap, f : Atreides, armies : 1, structs : 2, g : 10, t : 10}',
                'unrelated engine text',
                'AIMOD {e : noise, f : Atreides, g : 100, t : 100}',
                'AIMOD {e : snap, f : Atreides, armies : 1, structs : 2, g : 2, t : 2}',
                'AIMOD {e : snap, f : Atreides, armies : 1',
            ]) + '\n', encoding='utf-8')

            prepared, schema = logdata.load_prepared(log, ('snap',))
            self.assertIsNone(schema)
            self.assertEqual([e['_line'] for e in prepared], [1, 4, 5])
            self.assertEqual([e['_session'] for e in prepared], [1, 2, 2])
            self.assertEqual([e['_parse'] for e in prepared], ['full', 'full', 'failed'])

            events, dropped = logdata.load_events(log, ('snap',))
            self.assertEqual([e['_line'] for e in events], [1, 4])
            self.assertEqual([e['_session'] for e in events], [1, 2])
            self.assertEqual(dropped, {'failed': 1})

            for reader in (econjoin.load_rows, tradeledger.load_rows):
                rows, reader_schema = reader(log)
                self.assertIsNone(reader_schema)
                self.assertEqual(rows, events)

    def test_kinds_filter_preserves_blank_lines_and_runs_before_session_detection(self):
        with folder() as path:
            log = path / 'reset_in_filtered_kind.log'
            log.write_text('\n'.join([
                'AIMOD {e : snap, f : Atreides, armies : 1, structs : 2, g : 10, t : 10}',
                'AIMOD {e : noise, f : Atreides, g : 1, t : 1}',
                'AIMOD {e : snap, f : Atreides, armies : 1, structs : 2, g : 20, t : 20}',
            ]) + '\n', encoding='utf-8')

            all_rows, _ = logdata.load_prepared(log)
            self.assertEqual([(e['_line'], e['_session']) for e in all_rows], [(1, 1), (2, 2), (3, 2)])

            filtered, _ = logdata.load_prepared(log, ('snap',))
            self.assertEqual([(e['_line'], e['_session']) for e in filtered], [(1, 1), (3, 1)])
            for reader in (econjoin.load_rows, tradeledger.load_rows):
                rows, _ = reader(log)
                self.assertEqual([(e['_line'], e['_session']) for e in rows], [(1, 1), (3, 1)])

    def test_verified_archive_returns_schema_and_counts_dropped_rows(self):
        schema = {'snap': [{'fields': {'f': 'str', 'armies': 'int', 'structs': 'int'}, 'exact': True, 'src': 'test.py:1'}]}
        raw = ('\n'.join([
            'AIMOD {e : snap, f : Atreides, armies : 1, structs : 2, g : 10, t : 10}',
            'AIMOD {e : snap, f : Atreides, armies : 1, structs : 2, extra : 9, g : 20, t : 20}',
            'AIMOD {e : snap, f : Atreides, g : 30, bad : [1',
            'AIMOD {e : snap, f : Atreides, armies : 1',
        ]) + '\n').encode('utf-8')
        with folder() as path:
            log = logarchive.archive(raw, path, {'source_map_matches_build': True,
                                                 'installed_boots': {'hlboot.dat': {'log_schema': schema}}})
            prepared, got_schema = logdata.load_prepared(log, ('snap',))
            self.assertEqual(got_schema, schema)
            self.assertEqual([e['_line'] for e in prepared], [1, 2, 3, 4])
            self.assertTrue(prepared[1]['_validation_errors'])

            events, dropped = logdata.load_events(log, ('snap',))
            self.assertEqual([e['_line'] for e in events], [1])
            self.assertEqual(dropped, {'invalid': 1, 'salvaged': 1, 'failed': 1})

            for reader in (econjoin.load_rows, tradeledger.load_rows):
                rows, reader_schema = reader(log)
                self.assertEqual(reader_schema, schema)
                self.assertEqual(rows, events)


if __name__ == '__main__':
    unittest.main()
