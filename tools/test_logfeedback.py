"""Regression cases from real logs: enum points, duplicate callbacks and misleading health."""
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import aireport
import logarchive
import logfeedback
from logtest_support import folder
import mod


def event(kind, time=0, **fields):
    if kind == 'snap':
        fields = {'armies': 0, 'structs': 1, **fields}
    return {'e': kind, 'g': time, 'f': 'Fremen', **fields}


class CheckRunnerTests(unittest.TestCase):
    def test_build_falls_back_to_serial_when_the_process_pool_is_denied(self):
        with patch('concurrent.futures.ProcessPoolExecutor', side_effect=PermissionError), \
                patch('boot.apply', side_effect=lambda path, *_: path.name) as build:
            results = mod.build_boots(mod.BOOTS, [])
            self.assertEqual(list(results.values()), list(mod.BOOTS))
            self.assertEqual(build.call_count, 2)

    def test_a_match_never_launches_after_a_failed_install(self):
        with patch.object(sys, 'argv', ['mod', 'check-lardah']), patch.object(mod, 'run_match') as run, \
                patch.object(mod, 'cmd_testbed', side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                mod.main()
            run.assert_not_called()

    def test_a_stale_game_log_is_refused_and_a_new_one_is_checked_strictly(self):
        with folder() as root, patch.object(mod, 'GAME', root), patch.object(mod, 'cmd_testbed') as install, \
                patch.object(sys, 'argv', ['mod', 'check-lardah']), patch.object(mod, 'run_match') as run, \
                patch.object(mod, 'cmd_log', return_value=([], {'health': 'HEALTH OK'})) as log:
            path = root / 'game.log'
            path.write_text('old')
            with self.assertRaisesRegex(SystemExit, 'No new game.log'):
                mod.main()
            log.assert_not_called()
            self.assertEqual(install.call_args.args[0].scenario, 'lardah')
            run.assert_called_once_with(10)
            run.side_effect = lambda _: path.write_text('new')
            with contextlib.suppress(SystemExit):  # whether the new log covers the scenario is the grader's call
                mod.main()
            self.assertTrue(log.call_args.args[0].strict)

class ParserTests(unittest.TestCase):
    def test_nested_enum_points_do_not_swallow_the_fields_after_them(self):
        lines = ['game header', 'AIMOD {e : micro, f : Fremen, from : [ent.Army => Idle, '
                 'ent.Army => Flee({556.4,910},[])], to : Flee({556.4,910},[]), n : 2, g : 78.6}']
        e = aireport.parse_lines(lines)[0]
        self.assertEqual((e['_parse'], e['_line'], e['n'], e['g']), ('full', 2, 2, 78.6))
        self.assertEqual(e['to'], 'Flee({556.4,910},[])')

    def test_a_damaged_row_is_flagged_failed_with_its_source_line(self):
        e = aireport.parse_lines(['AIMOD {e : broken, x : [{'])[0]
        self.assertEqual(e['_parse'], 'failed')
        self.assertEqual(e['_line'], 1)
        self.assertIn('_raw', e)

    def test_a_malformed_faction_does_not_crash_analysis(self):
        events = aireport.parse_lines(['AIMOD {e : order, f : {bad : x}, g : 1}'])
        self.assertEqual(events[0]['_parse'], 'failed')
        self.assertTrue(logfeedback.analyze(events)['findings'])

    def test_a_kitend_row_hp_is_not_the_bases_life(self):
        """`kitend` carries the wave's lost base share in `hp` in older logs: the campaign line reads the base's rows only."""
        tgt = {'id': 2122, 'k': 'Arrakeen', 'o': 'Atreides'}
        events = [event('bcamp', 10, act='state', tgt=tgt, hp=100), event('bcamp', 20, act='bcp', tgt=tgt, hp=76),
                  event('bcamp', 30, act='kitend', tgt=tgt, hp=23)]
        campaign = logfeedback.analyze(events)['campaigns'][0]
        self.assertEqual(campaign['min_hp'], 76)

    def test_the_base_series_reads_structure_life_and_ignores_a_skip_rows_army_hp(self):
        tgt = {'id': 2122, 'k': 'Arrakeen', 'o': 'Atreides'}
        events = [event('bcamp', 10, act='bcp', tgt=tgt, life=40000, lifemax=40000),
                  event('bcamp', 20, act='skip', tgt=tgt, hp=2),
                  event('bcamp', 30, act='bcp', tgt=tgt, life=10000, lifemax=40000),
                  event('bcamp', 40, act='skip', tgt=tgt, hp=90)]
        campaign = logfeedback.analyze(events)['campaigns'][0]
        self.assertEqual((campaign['first_hp'], campaign['last_hp'], campaign['min_hp']), (100, 25, 25))

    def test_a_zero_game_clock_is_not_replaced_by_app_time(self):
        self.assertEqual(aireport.when({'g': 0, 't': 100}, 10), 0)

class LogReadingTests(unittest.TestCase):
    def test_conflicts_track_successive_accepted_commands_by_actor_and_target_id(self):
        def click(t, kind, target=None, source=None, result='Success', actor=8):
            return event('dact', t, a={'id': actor}, k=kind, src=source, result=result,
                         tgt={'id': target, 'x': t} if target else None)

        rows = [click(1, 'ArmyFight', 10, 'strike'), click(1, 'Move', result='Invalid'),
                click(1, 'ArmyFight', 20, 'focus'), click(1.1, 'ArmyFight', 20, 'focus'),
                click(1.2, 'Move', actor=9), click(1.6, 'ArmySiege', 30), click(1.7, 'Move'),
                click(2.3, 'ArmyFight', 20), click(2.4, 'ArmyFight'), click(2.5, 'ArmyFight', 30)]
        report = logfeedback.analyze(rows)
        pairs = report['command_conflicts']
        self.assertEqual([(p['before'], p['after'], p['count']) for p in pairs], [
            ('strike ArmyFight', 'focus ArmyFight', 1), ('focus ArmyFight', 'micro ArmySiege', 1),
            ('micro ArmySiege', 'micro Move', 1)])
        self.assertEqual([f['count'] for f in report['findings'] if f['kind'] == 'command_conflict'], [3])
        self.assertIn('strike ArmyFight -> focus ArmyFight', logfeedback.format_feedback(report))

    def test_repeat_counts_use_actual_move_points_and_only_same_source_successes(self):
        def move(t, **fields):
            return event('dact', t, a={'id': 42}, k='Move', result='Success', **fields)

        rows = [move(0), move(.1), move(1, tx=5, ty=2), move(1.5, tx=5, ty=3),
                move(2, tx=5, ty=3, src='stage'), move(4.05, tx=5, ty=3, src='stage'),
                move(7, tx=5, ty=3, src='stage')]
        self.assertEqual(logfeedback.analyze(rows)['command_repeats'], [
            {'faction': 'Fremen', 'army': 42, 'source': 'stage', 'action': 'Move', 'count': 1}])

    def test_move_reversals_exclude_arrivals_stops_and_unknown_points(self):
        def move(t, x, tx):
            return event('dact', t, a={'id': 42, 'x': x, 'y': 0}, k='Move', result='Success', tx=tx, ty=0)

        rows = [move(1, 0, 40), move(1.2, 1, -30), move(1.3, 0, -50), move(1.4, 0, 0),
                move(2, 0, 4), move(2.4, 3, -15), move(2.5, 3, None)]
        self.assertEqual(logfeedback.analyze(rows)['command_conflicts'], [
            {'faction': 'Fremen', 'before': 'micro Move', 'after': 'micro Move', 'count': 1}])

    def test_approach_repeats_measure_actor_progress_across_writers(self):
        def siege(t, x, tx, src=None):
            return event('dact', t, a={'id': 42, 'x': x, 'y': 0}, k='ArmySiege', result='Success',
                         src=src, tgt={'id': 7, 'x': tx, 'y': 0})

        rows = [siege(1, 0, 50), siege(6.05, 10, 50, 'campaign'), siege(7, 10, 30),
                siege(8, None, 30), siege(9, 15, 30), siege(15, 20, 30)]
        self.assertEqual(logfeedback.analyze(rows)['approach_repeats'], [
            {'faction': 'Fremen', 'before': 'micro', 'after': 'campaign', 'action': 'ArmySiege', 'count': 1}])

    def test_a_duplicate_end_callback_is_counted_once_but_distinct_orders_are_not(self):
        events = [event('end', 10, oid=1, type='Military', why='Success'),
                  event('end', 11, oid=1, type='Military', why='Success'),
                  event('end', 11, oid=2, type='Military', why='Success')]
        self.assertEqual(logfeedback.analyze(events)['factions'][0]['end_Success'], 2)

    def test_an_order_row_with_the_stopped_oid_is_no_reissue(self):
        tgt = {'id': 5, 'k': 'Relic'}

        def run(reissue_oid):
            events = []
            for i in range(10):  # cancelled in Waiting inside addOrder: the wrapper then logs that same order
                events += [event('stop', 10 * i, oid=100 + i, type='Discovery', tgt=tgt, why='Cancel', ph=1, n=1),
                           event('order', 10 * i, oid=reissue_oid(i), type='Discovery', tgt=tgt, n=1)]
            return [f['kind'] for f in logfeedback.analyze(events)['findings']]

        self.assertNotIn('order_churn', run(lambda i: 100 + i))
        self.assertNotIn('order_churn', run(lambda i: None))
        self.assertIn('order_churn', run(lambda i: 500 + i))

    def test_refused_attempt_does_not_downgrade_order_id_coverage(self):
        report = logfeedback.analyze([event('order', 1, oid=None, type='Military'),
                                      event('order', 2, oid=19, type='Military')])
        self.assertEqual(report['factions'][0]['order_attempts'], 2)
        self.assertEqual(report['coverage']['order_correlation'], 'ids')
        self.assertEqual(report['coverage']['order_ids'], {'available': 1, 'total': 1})

    def test_a_capture_conflict_already_yielded_from_a_patrol_is_no_overlap(self):
        """The rule takes the member out of a Patrol / Discovery order and logs the conflict in the same pass."""
        def kinds(ot, rows):
            events = [event('capconflict', 10, ot=ot, a={'id': 1}, oid=7), *rows]
            return [f['kind'] for f in logfeedback.analyze(events)['findings']]

        yielded = [event('capyield', 10, ot=6, a={'id': 1}, oid=7)]
        self.assertNotIn('capture_overlap', kinds(6, yielded))
        self.assertIn('capture_overlap', kinds(1, yielded))  # a Military order still holds it
        self.assertIn('capture_overlap', kinds(6, []))  # a log from before the yield: every row stays

    def test_a_faction_filter_does_not_hide_unparsable_rows(self):
        events = [event('snap'), {'e': 'unparsed', '_parse': 'failed', '_line': 9}]
        report = logfeedback.analyze(events, faction='Fremen')
        self.assertEqual(report['coverage']['selected_events'], 1)
        self.assertEqual(report['findings'][0]['source_lines'], [9])

    def test_an_injected_rule_failure_is_an_error_that_names_its_source(self):
        report = logfeedback.analyze([event('rfail', 12, r='hunt', at=0)], crumbs=['running.py:55'])
        self.assertEqual(report['findings'][0]['severity'], 'error')
        self.assertIn('running.py:55', report['findings'][0]['message'])



class ArchiveAndCliTests(unittest.TestCase):
    def test_archive_keeps_game_exceptions_and_freezes_the_first_source_map(self):
        with folder() as path:
            text = '1 [Game] Null access\n hxd/App.hx line 0\nAIMOD {e : rfail, r : hunt, at : 0, g : 1}\n'
            saved = logarchive.archive(text, path, {'crumbs': ['old.py:1'], 'source_map_matches_build': True})
            same = logarchive.archive(text, path, {'crumbs': ['new.py:999'], 'source_map_matches_build': True})
            self.assertEqual(saved, same)
            self.assertEqual(saved.read_text(encoding='utf-8'), text)
            self.assertEqual(logarchive.source_map(saved), ['old.py:1'])
            self.assertIn('INJECTED CODE IS FAILING', mod.health(saved))

    def test_a_silent_rule_failure_never_reads_as_health_ok(self):
        with folder() as path:
            log = path / 'fixture.log'
            log.write_text('1 [Game] Started\nAIMOD {e : rfail, r : hunt, at : 2, g : 4}\n', encoding='utf-8')
            self.assertTrue(mod.health(log).startswith('HEALTH ERROR'))

    def test_cli_json_and_raw_filters_select_the_right_rows(self):
        with folder() as path:
            log = path / 'fixture.log'
            log.write_text('AIMOD {e : snap, f : Fremen, g : 0}\n'
                           'AIMOD {e : dact, f : Atreides, g : 1, k : Fremen}\n', encoding='utf-8')
            command = [sys.executable, str(Path(mod.__file__)), 'log', str(log)]
            env = dict(os.environ, PYTHONIOENCODING='utf-8')
            report = json.loads(subprocess.check_output(command + ['--json'], text=True, env=env))
            self.assertEqual(report['coverage']['input_events'], 2)
            self.assertIn('unavailable', report['health'])
            filtered = json.loads(subprocess.check_output(command + ['--json', '--event', 'dact'], text=True, env=env))
            self.assertEqual(filtered['coverage']['input_events'], 2)
            self.assertEqual(filtered['coverage']['selected_events'], 1)
            raw = subprocess.check_output(command + ['--raw', '--faction', 'Fremen'], text=True, env=env)
            self.assertIn('e : snap', raw)
            self.assertNotIn('e : dact', raw)


if __name__ == '__main__':
    unittest.main()
