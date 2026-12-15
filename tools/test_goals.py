"""Goal transport (rules/goals.py) run as emitted bytecode against fixture files, JSON and clocks.

The probe has no exception model: a native that throws in the game (a failed read, bad JSON) returns null here, which
takes the same path as the trap that catches the throw. A cast that throws can't be modelled: an `updates` that isn't
a list is left to the game. AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import boot
from campaign_probe import Obj, Probe
from rules import common
from goalspec import GAME_PATH as PATH
from rules.thresholds import GOAL_MAX_BYTES, GOAL_POLL_T

NOW_MS = 1_765_000_000_000  # the wall clock of the session token


class GoalProbe(Probe):
    """Probe of aimod_goals only: Probe's own capture list has no build_goals, and GOALS_READ is off by default."""

    def __init__(self):
        self.frames = {}

        def capture(frame, event, arg):
            if event == 'return' and frame.f_code.co_name == 'build_goals':
                self.frames['build_goals'] = dict(frame.f_locals)

        self.code = boot.load(Path(__file__).resolve().parents[1] / 'backup' /
                              os.environ.get('AIMOD_TEST_BOOT', 'hlboot.dat'))
        sys.setprofile(capture)
        try:
            with patch('rules.goals.GOALS_READ', True):
                boot._ai_log(self.code, None)
        finally:
            sys.setprofile(None)
        self.names = {f.findex.value: boot._name(self.code, f) for f in self.code.functions}
        self.map_ids = {n: i for n, (code, i) in common.GLOBALS.items() if code is self.code}
        self.maps, self.calls, self.handlers, self.logs = {}, [], {}, []


def typeof(v):
    """Type.typeof's ValueType index; HashLink reports an integral float as TInt."""
    if v is None:
        return 0
    if isinstance(v, bool):
        return 3
    if isinstance(v, (int, float)):
        return 1 if float(v).is_integer() else 2
    return 4 if isinstance(v, dict) else 6


def parse(text):
    try:
        return json.loads(text, object_hook=Obj)
    except ValueError:
        return None  # JsonParser throws: the trap leaves the result null


def compare(s, v):
    return (s > v) - (s < v) if isinstance(v, str) else 1  # a non-String compares by pointer: never equal


def faction(kind, ai=True):
    return Obj(kind=kind, isAI=ai, aiController=Obj() if ai else None)


def update(rev, faction='Harkonnen', **fields):
    u = {'v': 1, 'faction': faction, 'revision': rev, 'op': 'set', 'expiresGameS': 900,
         'goal': {'kind': 'capture', 'targetId': 1304, 'priority': 'high'}}
    u.update(fields)
    return {k: v for k, v in u.items() if v is not None}


class GoalTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = GoalProbe()
        cls.game = cls.p.frames['build_goals']['cx'].global_of('$Game')

    @classmethod
    def tearDownClass(cls):
        # one build is ~1.1 GB: kept, every module's build stayed alive for the whole run (6-7 GB)
        cls.p = None

    def setUp(self):
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs.clear()
        self.files, self.mtime, self.locked = {}, 1_765_000_000, False
        self.state = Obj(time=100.0, villages=[Obj(__uid=1304), Obj(__uid=1310, isDead=True)],
                         factions=Obj(array=[faction('Harkonnen'), faction('Fremen'), faction('Atreides', ai=False)]))
        fid = {name: f for f, name in p.names.items()}
        natives = {
            'sys.$FileSystem.exists': lambda path: path in self.files,
            'sys.$FileSystem.stat': lambda path: Obj(size=len(self.files[path][0].encode()),
                                                     mtime=Obj(ms=self.files[path][1] * 1000.0)),
            'sys.io.$File.getContent': lambda path: None if self.locked else self.files[path][0],
            'haxe.format.$JsonParser.__constructor__': lambda parser, text: parser.update(text=text),
            'haxe.format.JsonParser.doParse': lambda parser: parse(parser['text']),
            'hl.types.ArrayDyn.get_length': len,
            'hl.types.ArrayDyn.getDyn': lambda arr, i: arr[i],
            '$Type.typeof': typeof,
            '$Reflect.fields': lambda o: list(o) if isinstance(o, dict) else [],
            '$Std.string': lambda v: json.dumps(v, sort_keys=True) if isinstance(v, dict) else str(v),
            '$String.__add__': lambda a, b: a + b,
            'String.__compare': compare,
            '$Date.now': lambda: Obj(ms=float(NOW_MS)),
            'Date.getTime': lambda d: d['ms'],
            '$Const.get_appTime': lambda: 12.5,
        }
        p.handlers = {fid[name]: fn for name, fn in natives.items()}

    def write(self, *updates, raw=None):
        """Replace the goal file the way tools/goalfeed.py does: new content, a later whole-second mtime."""
        self.mtime += 1
        self.files[PATH] = (raw if raw is not None else json.dumps({'updates': list(updates)}), self.mtime)

    def tick(self, t):
        p = self.p.setup('build_goals')
        self.state['time'] = t
        p.regs.update({0: Obj(), 1: 1.0})
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        p.run(0, {'end'}, limit=200000)
        return [name for name, _ in p.calls]

    def poll(self):
        """One due poll: GOAL_POLL_T after the last one."""
        return self.tick(self.state['time'] + GOAL_POLL_T)

    def acks(self):
        return [{k: v for k, v in log.items() if k != 'e'} for log in self.p.logs if log['e'] == 'gack']

    def events(self, kind):
        return [log for log in self.p.logs if log['e'] == kind]

    def test_switched_off_nothing_is_built(self):
        from rules import goals
        with patch('rules.goals.GOALS_READ', False):
            self.assertEqual(goals.build_goals(None, {}, []), [])

    def test_first_poll_opens_a_session_and_a_missing_file_is_skipped(self):
        calls = self.tick(100.0)
        self.assertEqual([log['tok'] for log in self.events('gsess')], [f'{NOW_MS // 1000}-12500'])
        self.assertIn('sys.$FileSystem.exists', calls)
        self.assertNotIn('sys.$FileSystem.stat', calls)
        self.assertEqual(self.p.logs[1:], [])

    def test_a_valid_capture_goal_is_accepted(self):
        self.write(update(3))
        self.tick(100.0)
        self.assertEqual(self.acks(), [{'f': 'Harkonnen', 'rev': 3, 'status': 'accepted', 'why': None,
                                        'kind': 'capture', 'tgt': 1304, 'exp': 900}])

    def test_polls_wait_the_poll_period_of_game_time(self):
        self.write(update(3))
        self.tick(100.0)
        self.write(update(4))
        for t in (101.0, 100.0 + GOAL_POLL_T - 0.1):
            self.assertNotIn('sys.$FileSystem.stat', self.tick(t))
        self.assertIn('sys.io.$File.getContent', self.tick(100.0 + GOAL_POLL_T))
        self.assertEqual([a['rev'] for a in self.acks()], [3, 4])

    def test_an_unchanged_file_is_not_read_again(self):
        self.write(update(3))
        self.tick(100.0)
        calls = self.poll()
        self.assertIn('sys.$FileSystem.stat', calls)
        self.assertNotIn('sys.io.$File.getContent', calls)

    def test_a_repeated_revision_is_a_duplicate_once(self):
        self.write(update(3))
        self.tick(100.0)
        for rev in (1, 2):  # the writer replaces the file for another faction
            self.write(update(3), update(rev, faction='Fremen'))
            self.poll()
        harkonnen = [(a['status'], a['why']) for a in self.acks() if a['f'] == 'Harkonnen']
        self.assertEqual(harkonnen, [('accepted', None), ('duplicate', 'accepted')])

    def test_changed_content_under_the_same_revision_is_rejected(self):
        self.write(update(3))
        self.tick(100.0)
        self.write(update(3, goal={'kind': 'capture', 'targetId': 1304, 'priority': 'normal'}))
        self.poll()
        self.assertEqual([(a['rev'], a['status'], a['why']) for a in self.acks()],
                         [(3, 'accepted', None), (3, 'rejected', 'changed')])

    def test_a_revision_below_the_last_accepted_one_is_rejected(self):
        self.write(update(3))
        self.tick(100.0)
        self.write(update(2))
        self.poll()
        self.assertEqual([(a['rev'], a['status'], a['why']) for a in self.acks()],
                         [(3, 'accepted', None), (2, 'rejected', 'stale')])

    def test_a_rejected_revision_does_not_raise_the_bar(self):
        self.write(update(5, op='attack'))
        self.tick(100.0)
        self.write(update(4))
        self.poll()
        self.assertEqual([(a['rev'], a['status'], a['why']) for a in self.acks()],
                         [(5, 'rejected', 'op'), (4, 'accepted', None)])

    def test_clear_needs_no_goal(self):
        self.write(update(1, op='clear', goal=None, expiresGameS=None))
        self.tick(100.0)
        self.write(update(2, op='clear'))
        self.poll()
        self.assertEqual([(a['status'], a['why']) for a in self.acks()], [('accepted', None), ('rejected', 'goal')])

    def test_requests_that_fail_closed(self):
        token = f'{NOW_MS // 1000}-12500'
        cases = {
            'op': update(1, op='attack'),
            'field': update(1, armies=[7]),
            'version': update(1, v=2),
            'match': update(1, match='old-session'),
            'expires': update(1, expiresGameS=100),
            'kind': update(1, goal={'kind': 'raid', 'targetId': 1304, 'priority': 'high'}),
            'priority': update(1, goal={'kind': 'capture', 'targetId': 1304}),
            'target': update(1, goal={'kind': 'capture', 'targetId': 1310, 'priority': 'high'}),
            'revision': update(0),
        }
        for why, u in cases.items():
            with self.subTest(why):
                self.setUp()
                self.write(u)
                self.tick(100.0)
                self.assertEqual([(a['status'], a['why']) for a in self.acks()], [('rejected', why)])
        with self.subTest('a field inside goal'):
            self.setUp()
            self.write(update(1, goal={'kind': 'capture', 'targetId': 1304, 'priority': 'high', 'army': 3}))
            self.tick(100.0)
            self.assertEqual([a['why'] for a in self.acks()], ['field'])
        with self.subTest('the session token matches'):
            self.setUp()
            self.write(update(1, match=token))
            self.tick(100.0)
            self.assertEqual([a['status'] for a in self.acks()], ['accepted'])

    def test_wrong_typed_fields_are_rejected_with_an_ack(self):
        # review 2026-12-15: a wrong JSON type must end in a `gack`, not in a silent trap
        goal = {'kind': 'capture', 'targetId': 1304, 'priority': 'high'}
        cases = {
            'op': update(1, op=3),
            'match': update(1, match=7),
            'version': update(1, v='1'),
            'expires': update(1, expiresGameS='900'),
            'goal': update(1, goal=[1304]),
            'kind': update(1, goal={**goal, 'kind': 5}),
            'priority': update(1, goal={**goal, 'priority': 2}),
            'target': update(1, goal={**goal, 'targetId': '1304'}),
            'revision': update('3'),
        }
        for why, u in cases.items():
            with self.subTest(why):
                self.setUp()
                self.write(u)
                self.tick(100.0)
                self.assertEqual([(a['status'], a['why']) for a in self.acks()], [('rejected', why)])
        for why, raw in (('faction', update(1, faction=5)), ('shape', 5), ('shape', 'set')):
            with self.subTest(why, raw=raw):
                self.setUp()
                self.write(raw)
                self.tick(100.0)
                self.assertEqual([(a['f'], a['status'], a['why']) for a in self.acks()], [(None, 'rejected', why)])

    def test_factions_that_cannot_take_a_goal(self):
        self.write(update(1, faction='Atreides'), update(1, faction='Smugglers'))
        self.tick(100.0)
        self.assertEqual([(a['f'], a['status'], a['why']) for a in self.acks()],
                         [('Atreides', 'rejected', 'faction'), (None, 'rejected', 'faction')])

    def test_acks_never_echo_the_file_strings(self):
        goal = {'kind': 'x' * 40, 'targetId': 'ab', 'priority': 'y'}
        self.write(update(1, faction='Fremen', op='<script>', goal=goal))
        self.tick(100.0)
        self.assertEqual(self.acks(), [{'f': 'Fremen', 'rev': 1, 'status': 'rejected', 'why': 'op', 'kind': None,
                                        'tgt': None, 'exp': 900}])

    def test_an_oversized_file_is_skipped_unread_and_logged_once(self):
        self.write(raw=' ' * (GOAL_MAX_BYTES + 1))
        calls = self.tick(100.0)
        self.poll()
        self.assertNotIn('sys.io.$File.getContent', calls)
        self.assertEqual([(g['why'], g['sz']) for g in self.events('gfile')], [('size', GOAL_MAX_BYTES + 1)])

    def test_bad_files_are_logged_once_per_version(self):
        for raw, why in (('{"updates": [', 'json'), ('[1, 2]', 'format'), ('{"updates": [], "x": 1}', 'format')):
            with self.subTest(raw):
                self.setUp()
                self.write(raw=raw)
                self.tick(100.0)
                self.poll()
                self.assertEqual([g['why'] for g in self.events('gfile')], [why])
                self.assertEqual(self.acks(), [])

    def test_a_failed_read_is_retried_at_the_next_poll(self):
        self.write(update(1))
        self.locked = True
        self.tick(100.0)
        self.locked = False
        self.poll()
        self.assertEqual([g['why'] for g in self.events('gfile')], ['read'])
        self.assertEqual([a['status'] for a in self.acks()], ['accepted'])


if __name__ == '__main__':
    unittest.main()
