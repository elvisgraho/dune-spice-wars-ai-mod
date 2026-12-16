"""Goal transport (rules/goals.py) run as emitted bytecode against fixture files, JSON and clocks. Only what must
hold whatever the tuning: a bad file or a wrong-typed field never traps or crashes the game, logs never echo the
file's strings, an unread oversized file stays unread, the goal sections run, and the switches build nothing.

The fixture natives don't throw: a native that throws in the game (a failed read, bad JSON) returns null here, which
takes the same path as the trap that catches the throw. A cast that throws can't be modelled: an `updates` that isn't
a list is left to the game. AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import contextlib
import json
import unittest
from unittest.mock import patch

from campaign_probe import Obj, Probe
from goalspec import GAME_PATH as PATH
from rules.thresholds import GOAL_MAX_BYTES, GOAL_POLL_T

NOW_MS = 1_765_000_000_000  # the wall clock of the session token


class GoalProbe(Probe):
    """Probe of aimod_goals, aimod_goalw, aimod_goallead and aimod_goalhold (Probe's own capture list has none), built with
    GOALS_READ and GOALS_USE on."""

    def __init__(self):
        super().__init__(wanted={'build_goals', 'build_goal_weight', 'build_goal_hold', 'build_goal_lead'}, build=switches_on)


@contextlib.contextmanager
def switches_on():
    with patch('rules.goals.GOALS_READ', True), patch('rules.goals.GOALS_USE', True):
        yield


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

    def test_the_switches_off_build_nothing(self):
        from rules import goals
        with patch('rules.goals.GOALS_READ', False):
            self.assertEqual(goals.build_goals(None, {}, []), [])
            self.assertIsNone(goals.build_goal_lead(None, {}, []))
        with patch('rules.goals.GOALS_USE', False):
            self.assertIsNone(goals.build_goal_weight(None, {}, []))
            self.assertIsNone(goals.build_goal_hold(None, {}, []))
            self.assertIsNone(goals.build_goal_lead(None, {}, []))

    def traps(self):
        return self.events('trap')

    def test_a_missing_file_is_skipped_without_a_stat(self):
        calls = self.tick(100.0)
        self.assertNotIn('sys.$FileSystem.stat', calls)
        self.assertEqual(self.traps(), [])

    def test_wrong_typed_fields_end_in_an_ack_not_a_trap(self):
        goal = {'kind': 'capture', 'targetId': 1304, 'priority': 'high'}
        cases = [update(1, op=3), update(1, match=7), update(1, v='1'), update(1, expiresGameS='900'),
                 update(1, goal=[1304]), update(1, goal={**goal, 'kind': 5}), update(1, goal={**goal, 'priority': 2}),
                 update(1, goal={**goal, 'targetId': '1304'}), update('3'), update(1, faction=5), 5, 'set']
        for u in cases:
            with self.subTest(u=u):
                self.setUp()
                self.write(u)
                self.tick(100.0)
                self.assertEqual(self.traps(), [])
                self.assertEqual(len(self.acks()), 1)

    def test_bad_files_do_not_trap_and_are_logged_once_per_version(self):
        for raw in ('{"updates": [', '[1, 2]', '{"updates": [], "x": 1}'):
            with self.subTest(raw):
                self.setUp()
                self.write(raw=raw)
                self.tick(100.0)
                self.poll()
                self.assertEqual(len(self.events('gfile')), 1)
                self.assertEqual(self.traps(), [])

    def test_an_oversized_file_is_never_read(self):
        self.write(raw=' ' * (GOAL_MAX_BYTES + 1))
        self.assertNotIn('sys.io.$File.getContent', self.tick(100.0))
        self.assertNotIn('sys.io.$File.getContent', self.poll())

    def test_a_failed_read_is_retried_at_the_next_poll(self):
        self.write(update(1))
        self.locked = True
        self.tick(100.0)
        self.locked = False
        self.poll()
        self.assertEqual(len(self.acks()), 1)

    def test_logs_never_echo_the_file_strings(self):
        goal = {'kind': 'x' * 40, 'targetId': 'ab', 'priority': 'y'}
        self.write(update(1, faction='Fremen', op='<script>', goal=goal))
        self.tick(100.0)
        text = json.dumps(self.p.logs, default=str)
        self.assertNotIn('<script>', text)
        self.assertNotIn('x' * 40, text)

    def weigh(self, scores, action='Annex', faction=0):
        p = self.p.setup('build_goal_weight')
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        res = {Obj(__uid=uid): score for uid, score in scores.items()}
        p.regs.update({0: list(res), 1: self.state['factions']['array'][faction], 2: action, 3: res})
        self.assertEqual(p.run(0, {'end'}, limit=20000), 'end')

    def holds(self, uid, missing):
        p = self.p.setup('build_goal_hold')
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        p.regs.update({0: self.state['factions']['array'][0], 1: Obj(__uid=uid), 2: missing})
        self.assertEqual(p.run(0, {'end'}, limit=20000), 'end')

    def lead(self, scores):
        p = self.p.setup('build_goal_lead')
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        res = {Obj(__uid=uid): score for uid, score in scores.items()}
        p.regs.update({0: list(res), 1: self.state['factions']['array'][0], 2: res})
        self.assertEqual(p.run(0, {'end'}, limit=20000), 'end')

    def test_the_weight_hold_and_lead_sections_run_with_and_without_a_goal(self):
        for goal in (False, True):
            with self.subTest(goal=goal):
                if goal:
                    self.write(update(3))
                    self.tick(100.0)
                self.weigh({1304: 5.0, 1400: 8.0})
                self.weigh({1304: 5.0}, action='Pillage')
                self.holds(1304, [Obj(res='Authority', qty=26.5)])
                self.holds(1304, [])
                self.lead({1304: 3.0, 1400: 80.0})
                self.lead({1304: 0.0, 1400: 80.0})
                self.assertEqual(self.traps(), [])


if __name__ == '__main__':
    unittest.main()
