"""Mechanics of tools/matchoutcome.py and the launch binding of tools/logarchive.py, on fixture rows: session isolation, the
cut at the win row, censoring by cause, damaged rows, dedupe by hash, route views, per-revision counts. No win rate, route or
timing is asserted: the fixtures only decide which category the rules give."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import logarchive  # noqa: E402
import logdata  # noqa: E402
import matchoutcome as mo  # noqa: E402


def snap(f, g, line):
    return {'e': 'snap', 'f': f, 'armies': 1.0, 'structs': 1.0, 'g': g, 't': g / 5, '_line': line, '_parse': 'full'}


def win(blk, f='Atreides', v='Hegemony', g=100.0, line=50):
    return {'e': 'win', 'v': v, 'f': f, 'blk': float(blk), 'g': g, 't': g / 5, '_line': line, '_parse': 'full'}


def rows(*events):
    """Prepared rows in the order given (line numbers as set by the fixtures)."""
    return logdata.prepare([dict(e) for e in events])


def base(extra=(), g_win=None):
    out = [snap(f, 10.0 * i, 10 + i) for i, f in enumerate(mo.FACTIONS)]
    return out + list(extra)


class Classify(unittest.TestCase):
    def test_unblocked_win_gives_reward_to_winner_only(self):
        out = mo.classify(rows(*base([win(0, 'Fremen')])))
        self.assertEqual((out['category'], out['winner']), ('win', 'Fremen'))
        self.assertEqual(out['reward']['Fremen'], 1)
        self.assertEqual([f for f, r in out['reward'].items() if r == 0], [f for f in mo.FACTIONS if f != 'Fremen'])

    def test_blocked_row_is_a_milestone_with_no_reward_and_cuts_the_review(self):
        events = base([win(1), snap('Atreides', 200.0, 60), {'e': 'trap', 'src': 'x.y', 'g': 300.0, 't': 60.0, '_line': 70, '_parse': 'full'}])
        prepared = rows(*events)
        out = mo.classify(prepared)
        self.assertEqual((out['category'], out['cut_line']), ('milestone', 50))
        self.assertIsNone(out['reward'])
        self.assertEqual([e['_line'] for e in mo.cut_rows(prepared, out)][-1], 50)
        record = mo.session_record(prepared)
        self.assertEqual(record['findings']['traps'], {'x.y': 1})  # the damage after the cut stays visible
        self.assertEqual(record['before_cut']['traps'], {})
        self.assertNotIn('trap', record['flags'])

    def test_no_win_row_is_censored_by_cause(self):
        prepared = rows(*base())
        self.assertEqual(mo.classify(prepared, stop='time')['reason'], 'timeout')
        self.assertEqual(mo.classify(prepared, stop='frozen')['reason'], 'truncated')
        self.assertEqual(mo.classify(prepared)['reason'], 'unknown_stop')
        self.assertEqual(mo.classify(prepared, last_session=False, stop='time')['reason'], 'truncated')
        self.assertEqual(mo.classify(prepared, schema={'snap': []}, stop='time')['reason'], 'missing_hook')
        for stop in (None, 'time'):
            out = mo.classify(prepared, stop=stop)
            self.assertEqual(out['category'], 'censored')
            self.assertIsNone(out['reward'])

    def test_unreadable_or_unnamed_winner_is_censored_and_still_cuts(self):
        out = mo.classify(rows(*base([win(0, 'Nobody')])))
        self.assertEqual((out['category'], out['reason'], out['cut_line']), ('censored', 'unknown_winner', 50))
        damaged = {'e': 'unparsed', '_raw': 'AIMOD {e : win, v : Hegemony, f : Atr', '_parse': 'failed', 'g': 100.0, '_line': 50}
        out = mo.classify(rows(*base([damaged])))
        self.assertEqual((out['reason'], out['cut_line']), ('unknown_winner', 50))
        self.assertEqual(mo.classify(rows(*base([win(0), win(0, 'Fremen', line=51)])))['reason'], 'unknown_winner')

    def test_repeated_identical_win_rows_count_once(self):
        out = mo.classify(rows(*base([win(0), win(0, line=51)])))
        self.assertEqual((out['category'], out['n_win_rows']), ('win', 2))

    def test_one_session_only(self):
        both = rows(*base(), snap('Atreides', 1.0, 90))  # the clock resets: a second session
        self.assertEqual(logdata.sessions(both), [1, 2])
        with self.assertRaises(ValueError):
            mo.classify(both)
        by = mo.split_sessions(both)
        self.assertEqual(sorted(by), [1, 2])
        self.assertEqual(mo.classify(by[1], last_session=False)['reason'], 'truncated')

    def test_exercise_censored_only_when_an_intended_route_is_named(self):
        launch = {'setup': {'blocking': True, 'enabled_victories': ['Political', 'Supremacy'], 'blocked_victories': ['Hegemony', 'Economy']}}
        out = mo.classify(rows(*base([win(1)])), scenario_routes=mo.engine_routes(launch))
        self.assertTrue(out['exercise_censored'])
        none = {'setup': {'blocking': True, 'enabled_victories': ['Supremacy'], 'blocked_victories': list(mo.BLOCKABLE)}}
        self.assertIsNone(mo.classify(rows(*base([win(1)])), scenario_routes=mo.engine_routes(none))['exercise_censored'])


class Damage(unittest.TestCase):
    def test_flags_and_clean(self):
        gap = [snap('Atreides', 2000.0, 80)]
        g_trap = 10.0 * len(mo.FACTIONS) + 1.0
        trap = {'e': 'trap', 'src': 'a.b', 'g': g_trap, 't': g_trap / 5, '_line': 20, '_parse': 'full'}
        record = mo.session_record(rows(*base([trap]), *gap))
        self.assertIn('trap', record['flags'])
        self.assertIn('gap', record['flags'])
        self.assertFalse(record['clean'])

    def test_game_exceptions_make_a_bad_build_and_truncation_a_partial(self):
        record = mo.session_record(rows(*base()), health='HEALTH: 3 game exceptions', launch={'match': {'stop': 'crash'}})
        self.assertIn('bad_build', record['flags'])
        self.assertIn('partial', record['flags'])

    def test_ai_off_periods_open_and_closed(self):
        def call(f, on, g, line):
            return {'e': 'call', 'fn': 'Faction.set_isAI', 'f': f, 'a1': on, 'r': on, 'g': g, 't': g, '_line': line, '_parse': 'full'}
        periods = mo.ai_off_periods(rows(call('Fremen', False, 0.0, 1), call('Fremen', True, 2.0, 2), call('Atreides', False, 5.0, 3)))
        self.assertEqual(periods, [('Fremen', 0.0, 2.0), ('Atreides', 5.0, None)])


class Routes(unittest.TestCase):
    def test_planner_mask_is_not_the_engine_view(self):
        vplan = {'e': 'vplan', 'f': 'Fremen', 'en': 7.0, 'g': 10.0, 't': 1.0, '_line': 30, '_parse': 'full'}
        self.assertEqual(mo.planner_routes(rows(*base([vplan])))['considered'], ['Hegemony', 'Economy', 'Political'])
        self.assertFalse(mo.engine_routes(None)['known'])
        self.assertFalse(mo.engine_routes({'setup': {'blocking': None}})['known'])


class Archive(unittest.TestCase):
    def test_dedupe_keeps_one_of_identical_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            digest = logarchive.digest(b'same')
            a, b = tmp / f'20260101-000000-aaaaaaaa-{digest[:10]}.log', tmp / f'20260102-000000-bbbbbbbb-{digest[:10]}.log'
            other = tmp / '20260103-000000-cccccccc-0123456789.log'
            for path, data in ((a, b'same'), (b, b'same'), (other, b'other')):
                path.write_bytes(data)
            groups = logarchive.dedupe([a, b, other])
            self.assertEqual(sorted((str(k.name), len(d)) for k, d in groups), [(a.name, 1), (other.name, 0)])

    def test_unbound_logs_are_never_stamped_with_a_scenario(self):
        launch = logarchive.launch_record('x', {'factions': ['A'], 'humanSlot': 0, 'macros': {}}, {'revision': None}, None, {}, None,
                                          __import__('datetime').datetime.now().astimezone())
        self.assertEqual(logarchive.bind_launch(None, 10, True)['status'], 'unknown')
        self.assertEqual(logarchive.bind_launch(launch, 10, False)['status'], 'unknown')
        self.assertEqual(logarchive.bind_launch(launch, launch['at_ns'] - 1, True)['status'], 'unknown')
        self.assertEqual(logarchive.bind_launch(launch, launch['at_ns'] + 1, True)['status'], 'bound_launch_only')
        launch['match'] = {'started_ns': launch['at_ns'] + 5, 'ended_ns': launch['at_ns'] + 10, 'stop': 'time'}
        self.assertEqual(logarchive.bind_launch(launch, launch['at_ns'] + 6, True)['status'], 'bound')
        self.assertIsNone(logarchive.bind_launch(launch, launch['at_ns'] + 10 ** 12, True)['match'])

    def test_stop_reason_reads_the_runner_output(self):
        self.assertEqual(logarchive.stop_reason(0, '[12:00:00] end: time\n')[0], 'time')
        self.assertEqual(logarchive.stop_reason(0, 'end: win Hegemony Atreides g3614\n')[0], 'win')
        self.assertEqual(logarchive.stop_reason(4, 'game time frozen')[0], 'frozen')
        self.assertEqual(logarchive.stop_reason(0, 'nothing')[0], 'error')

    def test_tally_counts_every_session_per_build(self):
        def rec(build, category, reason, flags):
            return {'build': build, 'dirty': None, 'sessions': [{'category': category, 'reason': reason, 'flags': flags,
                                                                'clean': not flags, 'cohort': 'ffa4', 'issues': []}]}
        t = mo.tally([rec('r1', 'win', None, []), rec('r1', 'censored', 'truncated', ['partial']), rec('r2', 'censored', 'timeout', [])])
        self.assertEqual(t['r1']['sessions'], 2)
        self.assertEqual(t['r1']['flags'], {'partial': 1})
        self.assertEqual(t['r2']['censored'], {'timeout': 1})


if __name__ == '__main__':
    unittest.main()
