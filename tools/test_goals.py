"""Goal transport (rules/goals.py) run as emitted bytecode against fixture files, JSON and clocks.

The fixture natives don't throw: a native that throws in the game (a failed read, bad JSON) returns null here, which
takes the same path as the trap that catches the throw. A cast that throws can't be modelled: an `updates` that isn't
a list is left to the game. AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import contextlib
import json
import unittest
from unittest.mock import patch

from campaign_probe import Obj, Probe
from goalspec import GAME_PATH as PATH
from rules.thresholds import GOAL_LEAD, GOAL_LOG_T, GOAL_MAX_BYTES, GOAL_POLL_T, GOAL_W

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


    # an accepted capture goal in the target scores (aimod_goalw), fed by the same emitted goal transport

    def weigh(self, scores, action='Annex', faction=0):
        """aimod_goalw over candidates {uid: score} for state faction `faction`; the scores it leaves, by uid."""
        p = self.p.setup('build_goal_weight')
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        res = {Obj(__uid=uid): score for uid, score in scores.items()}
        p.regs.update({0: list(res), 1: self.state['factions']['array'][faction], 2: action, 3: res})
        p.run(0, {'end'}, limit=20000)
        return {s['__uid']: v for s, v in res.items()}

    def gfx(self):
        return [{k: v for k, v in log.items() if k not in ('e', 'f')} for log in self.events('gfx')]

    def test_switched_off_no_weight_is_built(self):
        from rules import goals
        with patch('rules.goals.GOALS_USE', False):
            self.assertIsNone(goals.build_goal_weight(None, {}, []))

    def test_a_high_goal_leads_its_factions_annex_scan(self):
        self.write(update(3))
        self.tick(100.0)
        self.assertEqual(self.weigh({1304: 5.0, 1400: 8.0}), {1304: 5.0 * GOAL_W['high'], 1400: 8.0})
        self.assertEqual(self.gfx(), [{'st': 'boost', 'rev': 3, 'tgt': 1304, 'sc0': 5.0, 'sc': 50.0}])

    def test_a_normal_goal_weighs_less(self):
        self.write(update(3, goal={'kind': 'capture', 'targetId': 1304, 'priority': 'normal'}))
        self.tick(100.0)
        self.assertEqual(self.weigh({1304: 5.0}), {1304: 5.0 * GOAL_W['normal']})

    def test_other_scans_and_factions_are_untouched(self):
        self.write(update(3))
        self.tick(100.0)
        self.assertEqual(self.weigh({1304: 5.0}, action='Pillage'), {1304: 5.0})
        self.assertEqual(self.weigh({1304: 5.0}, faction=1), {1304: 5.0})
        self.assertEqual(self.gfx(), [])

    def test_clear_and_expiry_end_the_weight(self):
        self.write(update(3))
        self.tick(100.0)
        self.write(update(4, op='clear', goal=None, expiresGameS=None))
        self.poll()
        self.assertEqual(self.weigh({1304: 5.0}), {1304: 5.0})
        self.write(update(5))
        self.poll()
        self.state['time'] = 900.0
        self.assertEqual(self.weigh({1304: 5.0}), {1304: 5.0})

    def test_a_rejected_update_keeps_the_last_goal(self):
        self.write(update(3))
        self.tick(100.0)
        self.write(update(4, goal={'kind': 'capture', 'targetId': 1310, 'priority': 'high'}))
        self.poll()
        self.assertEqual([a['why'] for a in self.acks()], [None, 'target'])
        self.assertEqual(self.weigh({1304: 5.0, 1310: 7.0}), {1304: 50.0, 1310: 7.0})

    def test_a_target_that_is_no_candidate_gets_nothing_and_is_reported(self):
        self.write(update(3))
        self.tick(100.0)
        self.assertEqual(self.weigh({1400: 8.0}), {1400: 8.0})
        self.weigh({1400: 8.0})
        self.state['time'] += GOAL_LOG_T
        self.weigh({1400: 8.0})
        self.assertEqual(self.gfx(), [{'st': 'nocand', 'rev': 3, 'tgt': 1304, 'n': 1}] * 2)


    # ... and its Authority hold: the Annex value's swap leaves an unaffordable goal target standing (aimod_goalhold)

    def holds(self, uid, faction=0, missing=None):
        p = self.p.setup('build_goal_hold')
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        p.regs.update({0: self.state['factions']['array'][faction], 1: Obj(__uid=uid), 2: missing})
        p.run(0, {'end'}, limit=20000)
        return p.regs[p.frame['r']]

    def test_switched_off_no_hold_is_built(self):
        from rules import goals
        with patch('rules.goals.GOALS_USE', False):
            self.assertIsNone(goals.build_goal_hold(None, {}, []))

    def test_an_unaffordable_goal_target_stands_and_says_what_it_lacks(self):
        self.write(update(3))
        self.tick(100.0)
        lacks = [Obj(res='Authority', qty=26.5), Obj(res='Solari', qty=40.0)]
        self.assertEqual([self.holds(1304, missing=lacks), self.holds(1400, missing=lacks),
                          self.holds(1304, faction=1, missing=lacks)], [True, False, False])
        self.assertEqual(self.gfx(), [{'st': 'wait', 'rev': 3, 'tgt': 1304, 'need': 'Authority', 'qty': 26}])

    def test_a_hold_without_a_known_shortfall_still_stands(self):
        self.write(update(3))
        self.tick(100.0)
        self.assertTrue(self.holds(1304, missing=[]))
        self.assertEqual(self.gfx(), [{'st': 'wait', 'rev': 3, 'tgt': 1304, 'need': '?', 'qty': 0}])

    def test_no_hold_without_a_live_goal(self):
        self.assertFalse(self.holds(1304))
        self.write(update(3))
        self.tick(100.0)
        self.state['time'] = 900.0
        self.assertFalse(self.holds(1304))
        self.write(update(4, op='clear', goal=None, expiresGameS=None))
        self.poll()
        self.assertFalse(self.holds(1304))


    # ... a high goal leads the choice outright (aimod_goallead: the Annex value fixes `best` on it)

    def lead(self, scores, faction=0):
        """aimod_goallead over candidates {uid: score}: (the uid it returns or None, the scores it leaves, by uid)."""
        p = self.p.setup('build_goal_lead')
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        res = {Obj(__uid=uid): score for uid, score in scores.items()}
        p.regs.update({0: list(res), 1: self.state['factions']['array'][faction], 2: res})
        p.run(0, {'end'}, limit=20000)
        got = p.regs[p.frame['r']]
        return (got['__uid'] if got else None), {s['__uid']: v for s, v in res.items()}

    def test_switched_off_no_lead_is_built(self):
        from rules import goals
        with patch('rules.goals.GOALS_USE', False):
            self.assertIsNone(goals.build_goal_lead(None, {}, []))
        with patch('rules.goals.GOALS_READ', False):
            self.assertIsNone(goals.build_goal_lead(None, {}, []))

    def test_a_high_goal_on_a_near_zero_target_becomes_the_best(self):
        self.write(update(3))
        self.tick(100.0)
        won = 80.0 * GOAL_LEAD
        self.assertEqual(self.lead({1304: 3.0, 1400: 80.0, 1500: 40.0}), (1304, {1304: won, 1400: 80.0, 1500: 40.0}))
        self.assertEqual(self.gfx(), [{'st': 'lead', 'rev': 3, 'tgt': 1304, 'sc0': 3, 'sc': 80}])  # the log holds ints

    def test_a_target_already_ahead_keeps_its_score(self):
        self.write(update(3))
        self.tick(100.0)
        self.assertEqual(self.lead({1304: 90.0, 1400: 80.0}), (1304, {1304: 90.0, 1400: 80.0}))
        self.assertEqual(self.gfx(), [{'st': 'lead', 'rev': 3, 'tgt': 1304, 'sc0': 90.0, 'sc': 90.0}])

    def test_a_normal_goal_does_not_lead(self):
        self.write(update(3, goal={'kind': 'capture', 'targetId': 1304, 'priority': 'normal'}))
        self.tick(100.0)
        self.assertEqual(self.lead({1304: 0.5, 1400: 80.0}), (None, {1304: 0.5, 1400: 80.0}))
        self.assertEqual(self.gfx(), [])

    def test_a_target_that_is_no_valid_candidate_leaves_the_choice_alone(self):
        self.write(update(3))
        self.tick(100.0)
        for scores in ({1400: 80.0}, {1304: 0.0, 1400: 80.0}, {1304: -12.0, 1400: 80.0}):
            with self.subTest(scores):
                self.assertEqual(self.lead(scores), (None, scores))
        self.assertEqual(self.gfx(), [])

    def test_no_lead_for_another_faction_after_a_clear_or_at_expiry(self):
        self.write(update(3))
        self.tick(100.0)
        self.assertEqual(self.lead({1304: 0.5, 1400: 80.0}, faction=1)[0], None)
        self.state['time'] = 900.0
        self.assertEqual(self.lead({1304: 0.5, 1400: 80.0})[0], None)
        self.state['time'] = 100.0
        self.write(update(4, op='clear', goal=None, expiresGameS=None))
        self.poll()
        self.assertEqual(self.lead({1304: 0.5, 1400: 80.0})[0], None)

    def test_an_unaffordable_leading_target_still_holds(self):
        self.write(update(3))
        self.tick(100.0)
        self.assertEqual(self.lead({1304: 0.5, 1400: 80.0})[0], 1304)
        self.assertTrue(self.holds(1304, missing=[Obj(res='Authority', qty=26.5)]))

    def test_the_lead_row_is_throttled_per_faction(self):
        self.write(update(3))
        self.tick(100.0)
        for _ in range(2):
            self.lead({1304: 0.5, 1400: 80.0})
        self.state['time'] += GOAL_LOG_T
        self.lead({1304: 0.5, 1400: 80.0})
        self.assertEqual([g['st'] for g in self.gfx()], ['lead'] * 2)


if __name__ == '__main__':
    unittest.main()
