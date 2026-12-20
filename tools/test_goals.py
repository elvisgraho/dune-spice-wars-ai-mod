"""Goal transport (rules/goals.py) run as emitted bytecode against fixture files, JSON and clocks. Only what must
hold whatever the tuning: a bad file or a wrong-typed field never traps or crashes the game, logs never echo the
file's strings, an unread oversized file stays unread, and the goal sections run.

The fixture natives don't throw: a native that throws in the game (a failed read, bad JSON) returns null here, which
takes the same path as the trap that catches the throw. A cast that throws can't be modelled: an `updates` that isn't
a list is left to the game. AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import json
import unittest

from campaign_probe import Obj, Probe
from goalspec import GAME_PATH as PATH
from rules.thresholds import GOAL_MAX_BYTES, GOAL_POLL_T

NOW_MS = 1_765_000_000_000  # the wall clock of the session token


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


def rules_update(rev, faction='Harkonnen', base=0, rules=None, **fields):
    """A v2 op rules update: the faction's complete adviser list."""
    u = {'v': 2, 'faction': faction, 'revision': rev, 'op': 'rules', 'baseRevision': base,
         'rules': [{'kind': 'forbidDeclaration', 'faction': 'Fremen', 'untilGameS': 500}] if rules is None else rules}
    u.update(fields)
    return {k: v for k, v in u.items() if v is not None}


def request(rev, tok, rid=1, faction='Harkonnen', base=0, action=None, **fields):
    """A v3 op request update (probe unless `action` says otherwise); a field given as None is left out."""
    u = {'v': 3, 'faction': faction, 'revision': rev, 'op': 'request', 'match': tok, 'observedGameS': 100,
         'expiresGameS': 400, 'baseRevision': base, 'requestId': rid,
         'action': {'kind': 'probe'} if action is None else action}
    u.update(fields)
    return {k: v for k, v in u.items() if v is not None}


class GoalTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()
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

    def rules_run(self, why=None):
        """Poll with `aimod_rpadv` stubbed: it records (faction kind, list) and answers `why` (null = applied)."""
        p = self.p.setup('build_goals')
        self.state['time'] = self.state['time'] + GOAL_POLL_T
        p.regs.update({0: Obj(), 1: 1.0})
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        self.rpadv = []
        p.handlers[p.frame['helpers']['rpadv']] = lambda fac, lst: (self.rpadv.append((fac['kind'], lst)), why)[1]
        p.run(0, {'end'}, limit=200000)

    def test_a_rules_update_passes_the_list_to_rpadv_untouched_and_is_acked(self):
        lst = [{'kind': 'forbidDeclaration', 'faction': 'Fremen', 'untilGameS': 500}]
        self.write(rules_update(1, rules=lst))
        self.rules_run()
        self.assertEqual(self.rpadv, [('Harkonnen', lst)])
        self.assertEqual(self.acks(), [{'f': 'Harkonnen', 'rev': 1, 'status': 'accepted', 'why': None, 'op': 'rules',
                                        'kind': None, 'tgt': None, 'exp': None}])
        self.assertEqual(self.traps(), [])

    def test_rpadv_rejects_come_back_as_the_acks_why(self):
        for why in ('rule', 'scoped'):
            with self.subTest(why=why):
                self.setUp()
                self.write(rules_update(1))
                self.rules_run(why)
                self.assertEqual([(a['status'], a['why'], a['op']) for a in self.acks()], [('rejected', why, 'rules')])

    def test_a_rules_update_that_fails_a_check_never_reaches_rpadv(self):
        cases = {'version': rules_update(1, v=1), 'base': rules_update(1, base=-1), 'base ': rules_update(1, base='0'),
                 'base  ': rules_update(1, base=None), 'rule': rules_update(1, rules=7), 'rule ': rules_update(1, rules=None) | {'rules': None},
                 'goal': rules_update(1, goal={'kind': 'capture'}), 'field': rules_update(1, extra=1),
                 'faction': rules_update(1, faction='Atreides'), 'match': rules_update(1, match='other'),
                 'expires': rules_update(1, expiresGameS=50), 'observed': rules_update(1, observedGameS=-500.0)}
        for want, u in cases.items():
            with self.subTest(want=want):
                self.setUp()
                self.write({k: v for k, v in u.items() if v is not None or k == 'rules'})
                self.rules_run()
                self.assertEqual(self.rpadv, [])
                self.assertEqual(self.traps(), [])
                self.assertEqual(len(self.acks()), 1)
                if want.strip() in ('version', 'field', 'goal', 'faction', 'match', 'expires', 'observed'):
                    self.assertEqual(self.acks()[0]['why'], want.strip())

    def test_rules_revisions_are_stale_per_slot_and_base_may_not_lag(self):
        self.write(rules_update(2, base=0))
        self.rules_run()
        self.assertEqual([a['status'] for a in self.acks()], ['accepted'])
        for u in (rules_update(2, rules=[]), rules_update(1), rules_update(3, base=1)):  # changed, stale, base behind
            self.write(u)
            self.rules_run()
        self.assertEqual([(a['rev'], a['status'], a['why']) for a in self.acks()],
                         [(2, 'accepted', None), (2, 'rejected', 'changed'), (1, 'rejected', 'stale'),
                          (3, 'rejected', 'stale')])
        self.write(rules_update(4, base=2))
        self.rules_run()
        self.assertEqual(self.acks()[-1]['status'], 'accepted')
        self.assertEqual(len(self.rpadv), 1)

    def test_rules_and_capture_updates_do_not_disturb_each_other(self):
        fx = self.p.maps[self.p.map_ids['goalfx']]
        acks = lambda: [(a['rev'], a['op'], a['status']) for a in self.acks() if a['status'] != 'duplicate']  # noqa: E731
        self.write(update(1, v=2))
        self.rules_run()
        self.assertEqual(len(fx), 1)
        self.write(update(1, v=2), rules_update(2))  # both slots in one file, as goalfeed writes them
        self.rules_run()
        self.assertEqual(len(fx), 1)  # the capture focus stayed
        self.write(update(1, v=2), rules_update(3, base=2), update(4, op='clear', goal=None, expiresGameS=None))
        self.rules_run('rule')  # a rejected rules update leaves the capture state alone, and the clear still applies
        self.assertEqual(len(fx), 0)
        self.assertEqual(acks(), [(1, 'set', 'accepted'), (2, 'rules', 'accepted'), (3, 'rules', 'rejected'),
                                  (4, 'clear', 'accepted')])
        self.write(update(4, op='clear', goal=None, expiresGameS=None), rules_update(5, base=2))
        self.rules_run()  # the rejected rev 3 did not move the rules slot's last accepted revision
        self.assertEqual(acks()[-1], (5, 'rules', 'accepted'))

    def test_a_v1_capture_update_is_still_accepted(self):
        self.write(update(1))
        self.tick(100.0)
        self.assertEqual([(a['status'], a['op']) for a in self.acks()], [('accepted', 'set')])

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


    # ---- v3 requests (rules/goals.py "Requests"): only what must hold whatever the tuning
    def session(self):
        """Open the session (no file yet) and return its token."""
        self.tick(100.0)
        return self.events('gsess')[0]['tok']

    def greqs(self):
        return [(g['st'], g['why'], g['late']) for g in self.events('greq')]

    def test_the_build_reports_which_request_kinds_it_executes(self):
        self.session()
        caps = self.events('gcap')
        self.assertEqual([c['v'] for c in caps], [4])
        self.assertTrue(caps[0]['rq'] & 1)  # bit 0 = proposeTrade (rules/tradegoods.py)
        self.assertTrue(caps[0]['rq'] & 2)  # bit 1 = allocateBallot, registered by rules/council.py (behave.py)
        self.assertTrue(caps[0]['rq'] & 4)  # bit 2 = probe, the hook's own kind
        self.assertTrue(caps[0]['cmd'] & 1)  # v4 bit 0 = pledgeVote (rules/councilpledge.py)

    def test_a_probe_request_is_admitted_taken_once_and_settled(self):
        tok = self.session()
        self.write(request(1, tok))
        self.poll()
        self.assertEqual(self.acks(), [{'f': 'Harkonnen', 'rev': 1, 'status': 'accepted', 'why': None, 'op': 'request',
                                        'kind': 'probe', 'tgt': None, 'exp': 400}])
        self.assertEqual(self.greqs(), [])  # admission is the gack; nothing ran yet
        self.poll()
        self.assertEqual(self.greqs(), [('attempt', 'ok', 0), ('settled', 'ok', 0)])
        self.poll()
        self.poll()
        self.assertEqual(len(self.greqs()), 2)  # a settled request is never taken again
        self.assertEqual(self.traps(), [])

    def test_requests_that_fail_a_check_say_which_and_never_run(self):
        tok = self.session()
        cases = {'version': request(1, tok, v=2), 'match': request(1, None), 'observed': request(1, tok, observedGameS=None),
                 'expires': request(1, tok, expiresGameS=1000), 'goal': request(1, tok, goal={'kind': 'capture'}),
                 'rule': request(1, tok, rules=[]), 'request': request(1, tok, rid=0), 'action': request(1, tok, action=5),
                 'field': request(1, tok, action={'kind': 'probe', 'x': 1}), 'kind': request(1, tok, action={'kind': 'bogus'}),
                 'stale': request(1, tok, base=3)}
        for want, u in cases.items():
            with self.subTest(want=want):
                self.setUp()
                self.tick(100.0)
                self.write(u)
                self.poll()
                self.poll()
                self.assertEqual([(a['status'], a['why']) for a in self.acks()], [('rejected', want)])
                self.assertEqual(self.greqs(), [])
                self.assertEqual(self.traps(), [])

    def test_only_kinds_with_a_registered_executor_are_admitted(self):
        """Every kind of REQUEST_KINDS has an executor in the full build now, so `unsupported` cannot be provoked from the
        shared build; the admission list the check loops over is what decides it: `probe` alone, plus each registered owner."""
        from rules.goals import request_kinds
        self.assertEqual(request_kinds({}), ('probe',))
        self.assertEqual(request_kinds({'request_executors': ('allocateBallot',)}), ('allocateBallot', 'probe'))
        self.assertEqual(request_kinds({'request_executors': ('bogus',)}), ('probe',))

    def test_a_repeated_request_id_gets_its_recorded_phase_and_a_changed_one_is_refused(self):
        tok = self.session()
        self.write(request(1, tok, rid=2))
        self.poll()
        self.poll()  # taken and settled
        self.write(request(2, tok, rid=2, base=1))
        self.poll()
        self.write(request(3, tok, rid=2, base=1, action={'kind': 'probe', 'to': 'Fremen'}))
        self.poll()
        self.write(request(4, tok, rid=1, base=1))
        self.poll()
        self.assertEqual([(a['rev'], a['status'], a['why']) for a in self.acks()],
                         [(1, 'accepted', None), (2, 'duplicate', 'settled'), (3, 'rejected', 'changed'),
                          (4, 'rejected', 'request')])
        self.assertEqual(self.greqs(), [('attempt', 'ok', 0), ('settled', 'ok', 0)])  # the repeat ran nothing

    def test_one_request_is_in_flight_per_faction_and_its_end_frees_the_slot(self):
        tok = self.session()
        self.write(request(1, tok, rid=1), request(2, tok, rid=2, base=1))  # both in one file: the second finds the slot taken
        self.poll()
        self.assertEqual([(a['rev'], a['status'], a['why']) for a in self.acks()], [(1, 'accepted', None), (2, 'rejected', 'busy')])
        self.poll()
        self.write(request(3, tok, rid=2, base=1))
        self.poll()
        self.assertEqual(self.acks()[-1]['status'], 'accepted')

    def test_a_request_that_lapses_before_its_owner_took_it_is_withdrawn_unrun(self):
        tok = self.session()
        self.write(request(1, tok, expiresGameS=106))  # alive at the admission poll (t 105), gone at the next (t 110)
        self.poll()
        self.poll()
        self.assertEqual(self.greqs(), [('expired', 'lapsed', 0)])

    def test_a_human_takeover_blocks_an_admitted_request_without_running_it(self):
        tok = self.session()
        self.write(request(1, tok))
        self.poll()
        self.state['factions']['array'][0]['isAI'] = False
        self.poll()
        self.assertEqual(self.greqs(), [('blocked', 'control', 0)])  # no attempt row: it was never taken
        self.assertEqual(self.traps(), [])

    def test_a_request_of_a_human_faction_is_never_admitted(self):
        tok = self.session()
        self.write(request(1, tok, faction='Atreides'))
        self.poll()
        self.assertEqual([(a['status'], a['why']) for a in self.acks()], [('rejected', 'faction')])

    def test_requests_and_desired_state_do_not_disturb_each_other(self):
        fx = self.p.maps[self.p.map_ids['goalfx']]
        tok = self.session()
        self.write(update(1, v=2), request(2, tok))  # a capture goal and a request in one file
        self.poll()
        self.assertEqual([(a['rev'], a['op'], a['status']) for a in self.acks()], [(1, 'set', 'accepted'), (2, 'request', 'accepted')])
        self.assertEqual(len(fx), 1)
        self.write(update(1, v=2), rules_update(3), request(2, tok))
        self.rules_run()
        self.assertEqual(len(fx), 1)  # the goal stayed through the request's settlement and a rules write
        self.assertEqual(self.traps(), [])

    def test_set_and_clear_refuse_version_3(self):
        for u in (update(1, v=3), update(1, v=3, op='clear', goal=None, expiresGameS=None)):
            with self.subTest(op=u['op']):
                self.setUp()
                self.write(u)
                self.tick(100.0)
                self.assertEqual([(a['status'], a['why']) for a in self.acks()], [('rejected', 'version')])

    def test_command_capabilities_derive_from_installed_handlers(self):
        import itertools
        from goalspec import COMMAND_CAP_BITS, COMMAND_KINDS
        from rules.goals import command_handlers, command_kinds, command_mask
        from steer.model import Limits
        from steer.requests import RequestBook

        self.assertEqual(command_handlers({}), ())
        self.assertEqual(command_kinds({}), ())
        self.assertEqual(command_mask(()), 0)
        # Parallel tuple writes are ignored; None is missing; function ID 0 is installed.
        self.assertEqual(command_handlers({'command_executors': ('pledgeVote',)}), ())
        self.assertEqual(command_handlers({'cmd_pledgeVote': None}), ())
        self.assertEqual(command_handlers({'cmd_pledgeVote': 0}), (('pledgeVote', 0),))
        self.assertEqual(command_handlers({'cmd_bogus': 99}), ())

        # Sparse wire example independent of the mapping under test: cmd=17 <-> pledgeVote + keepPeace.
        sparse = command_handlers({'cmd_pledgeVote': 0, 'cmd_keepPeace': 7})
        self.assertEqual(sparse, (('pledgeVote', 0), ('keepPeace', 7)))
        self.assertEqual(command_mask(sparse), 17)
        sparse_book = RequestBook('Harkonnen', Limits())
        sparse_book.observe({'e': 'gcap', 'rq': 0, 'cmd': 17, 'v': 4, 'g': 0.0}, 0.0)
        self.assertEqual(sparse_book.cmd_caps, frozenset({'pledgeVote', 'keepPeace'}))

        # All 64 subsets agree between installed handlers, explicit bitmask, and sidecar decode.
        for bits in itertools.product((False, True), repeat=len(COMMAND_KINDS)):
            subset = tuple(k for k, on in zip(COMMAND_KINDS, bits) if on)
            helpers = {'cmd_' + k: i if on else None for i, (k, on) in enumerate(zip(COMMAND_KINDS, bits))}
            selected = command_handlers(helpers)
            self.assertEqual(tuple(k for k, _ in selected), subset)
            self.assertEqual(command_kinds(helpers), subset)
            mask = command_mask(selected)
            self.assertEqual(mask, sum(COMMAND_CAP_BITS[k] for k in subset))
            book = RequestBook('Harkonnen', Limits())
            book.observe({'e': 'gcap', 'rq': 0, 'cmd': mask, 'v': 4, 'g': 0.0}, 0.0)
            self.assertEqual(book.cmd_caps, frozenset(subset))

    def _build_partial_goals(self, partial_helpers):
        """Emit `build_goals` for a handler subset without mutating `Probe.shared().code`, `GLOBALS`, or `logschema`."""
        from copy import copy
        from types import SimpleNamespace
        from unittest.mock import patch
        import weakref
        import logschema
        from inject import FB
        from rules import common
        from rules.goals import build_goals

        frame = self.p.frames['build_goals']
        real_cx = frame['cx']
        real_code = real_cx.code

        class CodeProxy:
            def __init__(self):
                self.ints = list(real_code.ints)

            def __getattr__(self, name):
                return getattr(real_code, name)

            def add_i32(self, value):
                for i, entry in enumerate(self.ints):
                    if entry.value == value:
                        return SimpleNamespace(value=i)
                self.ints.append(SimpleNamespace(value=value))
                return SimpleNamespace(value=len(self.ints) - 1)

        code_proxy = CodeProxy()
        cx_proxy = copy(real_cx)
        cx_proxy.code = code_proxy
        built = {}

        def fake_build(fb_self):
            for idx, field, name in fb_self.fix:
                fb_self.ops[idx].df[field].value = fb_self.labels[name] - (idx + 1)
            built['fb'] = fb_self
            return -1

        saved_globals = {name: (weakref.ref(code_proxy), g) for name, g in self.p.map_ids.items()}
        with (patch.dict(common.GLOBALS, saved_globals, clear=True),
              patch.object(FB, 'build', fake_build),
              patch.object(FB, 'trap_hook', None),
              patch.object(FB, 'crumb', None),
              patch.object(logschema, 'declare', lambda *a, **kw: None)):
            build_goals(cx_proxy, partial_helpers, set())

        child = copy(self.p)
        child.code = code_proxy
        child.frame = {'fb': built['fb'], 'cx': cx_proxy, 'helpers': partial_helpers}
        child.fb = built['fb']
        child.maps = self.p.maps
        child.logs = self.p.logs
        child.handlers = dict(self.p.handlers)
        return child

    def test_missing_command_handlers_are_omitted_from_gcap_and_rejected_unsupported(self):
        from steer.model import Limits
        from steer.requests import RequestBook

        full_helpers = self.p.frames['build_goals']['helpers']
        partial = {k: v for k, v in full_helpers.items() if not (isinstance(k, str) and k.startswith('cmd_'))}
        partial['cmd_pledgeVote'] = full_helpers['cmd_pledgeVote']
        partial['cmd_keepPeace'] = full_helpers['cmd_keepPeace']
        partial['cmd_quoteTrade'] = None  # explicitly missing
        partial['command_executors'] = ('quoteTrade', 'commitTrade')  # ignored legacy key

        child = self._build_partial_goals(partial)
        dispatched = []
        child.handlers[partial['cmd_keepPeace']] = lambda fac, st, u, rec: (dispatched.append(u['action']['kind']), None)[1]

        def run_tick(t):
            self.state['time'] = t
            child.regs = {0: Obj(), 1: 1.0}
            child.traps = []
            child.calls = []
            child.maps[self.game] = Obj(inst=Obj(state=self.state))
            self.assertEqual(child.run(0, {'end'}, limit=200000), 'end')

        def cmd(rev, tok, did, action, base=0):
            return {'v': 4, 'match': tok, 'faction': 'Harkonnen', 'revision': rev, 'baseRevision': base,
                    'observedGameS': 100, 'expiresGameS': 400, 'op': 'command',
                    'decisionId': did, 'policyRev': 1, 'expectedRev': 0, 'action': action}

        run_tick(100.0)
        tok = self.events('gsess')[0]['tok']
        caps = self.events('gcap')
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0]['cmd'], 17)  # pledgeVote (1) | keepPeace (16)
        book = RequestBook('Harkonnen', Limits())
        book.observe(caps[0], 100.0)
        self.assertEqual(book.cmd_caps, frozenset({'pledgeVote', 'keepPeace'}))

        cases = [
            (1, 10, {'kind': 'quoteTrade', 'peer': 'Fremen', 'give': [{'res': 'Spice', 'qty': 10}],
                     'ask': [{'res': 'Solari', 'qty': 20}], 'direction': 'send'}),
            (2, 11, {'kind': 'commitTrade', 'quoteId': 'q1'}),
            (3, 12, {'kind': 'bogus'}),
            (4, 13, {'kind': 'probe'}),
            (5, 14, {'kind': 'keepPeace', 'peer': 'Fremen', 'until': 600}),
        ]
        for idx, (rev, did, action) in enumerate(cases, start=1):
            self.write(cmd(rev, tok, did, action))
            run_tick(100.0 + idx * GOAL_POLL_T)

        self.assertEqual(
            [(a['rev'], a['status'], a['why'], a['kind']) for a in self.acks()],
            [
                (1, 'rejected', 'unsupported', 'quoteTrade'),
                (2, 'rejected', 'unsupported', 'commitTrade'),
                (3, 'rejected', 'kind', None),
                (4, 'rejected', 'kind', 'probe'),
                (5, 'accepted', None, 'keepPeace'),
            ],
        )
        self.assertEqual(dispatched, ['keepPeace'])
        self.assertEqual(self.traps(), [])


if __name__ == '__main__':
    unittest.main()
