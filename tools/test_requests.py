"""v3 request transport, the pieces that run without a game: the publisher (tools/goalfeed.py), the sidecar's request book
and menu (tools/steer/requests.py), the guards and the sidecar loop around a fake game. The game's own admission is
tools/test_goals.py (emitted bytecode). These are contract tests: they pin that a stale, reordered, repeated, oversized,
unsupported or abandoned request is handled once and never retried, not which request, partner, price or vote anyone
prefers. Nothing here builds a boot."""
import json
import tempfile
import unittest
from pathlib import Path

import goalfeed
import goalspec
from steer import guards as G
from steer import sidecar
from steer.digest import DigestBuilder
from steer.events import menu_events, request_events
from steer.model import OP_NOOP, Edit, Event, Limits, P0, P1, request_edit
from steer.providers import RandomProvider, ScriptedProvider, edit_from_reply
from steer.requests import MenuItem, RequestBook
from steer.world import Ownership

F, TOK = 'Atreides', 'tok-1'


def action(**fields):
    return {'kind': 'probe', **fields}


class Feed:
    """The publisher's request lifecycle bound to a work dir, as steer/sidecar.py live_feed() gives it."""

    def __init__(self, work):
        self.work = work

    def ack_request(self, faction, revision, status, now=None):
        return goalfeed.ack_request(faction, revision, status, self.work, now)

    def finish_request(self, faction, rid, now=None):
        return goalfeed.finish_request(faction, rid, self.work, now)

    def new_session(self, faction, match):
        return goalfeed.new_session(faction, match, self.work)

    def request_state(self, faction):
        return goalfeed.request_state(faction, self.work)


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name)

    def req(self, base=0, observed=100, expires=300, rid=None, **fields):
        return goalfeed.request_update(F, action(**fields), base, observed, expires, TOK, rid)

    def pub(self, update):
        return goalfeed.publish(update, self.work)

    def updates(self):
        return json.loads((self.work / 'goals.json').read_text(encoding='utf-8'))['updates']

    def slots(self):
        return sorted((u['faction'], u['op']) for u in self.updates())

    def test_an_unacknowledged_request_survives_unrelated_writes(self):
        sent = self.pub(self.req())
        self.pub(goalfeed.set_update(F, 1304))
        self.pub(goalfeed.rules_update(F, [], 0, 100))
        self.pub(goalfeed.clear_update(F))
        got = [u for u in self.updates() if u['op'] == 'request']
        self.assertEqual(got, [sent])
        self.assertEqual(sent['v'], 3)
        self.assertEqual(sent['requestId'], 1)

    def test_a_second_request_waits_in_the_publisher_and_goes_when_the_first_ends(self):
        first = self.pub(self.req())
        queued = self.pub(self.req(observed=105, expires=305))
        self.assertEqual(queued, {'queued': 1, 'faction': F, 'requestId': 2})
        self.assertEqual([u['requestId'] for u in self.updates()], [1])  # the file still holds the first, unchanged
        self.assertEqual(goalfeed.ack_request(F, first['revision'], 'accepted', self.work, 110), (None, []))
        self.assertEqual([u['requestId'] for u in self.updates()], [1])  # admitted is not over
        sent, dropped = goalfeed.finish_request(F, 1, self.work, now=120)
        self.assertEqual((sent['requestId'], dropped), (2, []))
        self.assertEqual(sent['baseRevision'], first['revision'])  # re-based on what the game accepted
        self.assertEqual([u['requestId'] for u in self.updates()], [2])

    def test_a_queued_request_that_lost_its_time_is_dropped_not_sent(self):
        first = self.pub(self.req())
        self.pub(self.req(observed=100, expires=200))  # expires at 200
        self.pub(self.req(observed=105, expires=700 - 100))  # observed 105: stale by 300
        goalfeed.ack_request(F, first['revision'], 'accepted', self.work, 110)
        sent, dropped = goalfeed.finish_request(F, 1, self.work, now=300)
        self.assertIsNone(sent)
        self.assertEqual(dropped, [2, 3])
        self.assertEqual(self.updates(), [])
        self.assertIsNone(goalfeed.request_state(F, self.work)['flight'])

    def test_a_rejection_frees_the_slot_a_duplicate_ack_and_a_stale_ack_change_nothing(self):
        first = self.pub(self.req())
        self.assertEqual(goalfeed.ack_request(F, first['revision'], 'duplicate', self.work, 1), (None, []))
        self.assertEqual(goalfeed.ack_request(F, 99, 'rejected', self.work, 1), (None, []))  # another revision: a late ack
        self.assertIsNotNone(goalfeed.request_state(F, self.work)['flight'])
        goalfeed.ack_request(F, first['revision'], 'rejected', self.work, 1)
        self.assertIsNone(goalfeed.request_state(F, self.work)['flight'])
        self.assertEqual(goalfeed.finish_request(F, 1, self.work, now=2), (None, []))  # repeated: nothing to do
        self.assertEqual(self.pub(self.req())['requestId'], 2)

    def test_request_ids_only_go_up_and_the_queue_is_bounded(self):
        self.pub(self.req(rid=5))
        with self.assertRaises(ValueError):
            self.pub(self.req(rid=5))
        with self.assertRaises(ValueError):
            self.pub(self.req(rid=3))
        for _ in range(goalspec.MAX_QUEUE):
            self.pub(self.req())
        with self.assertRaises(ValueError):
            self.pub(self.req())

    def test_an_oversized_payload_is_refused_before_any_state_advances(self):
        self.pub(goalfeed.set_update(F, 1304))
        before = {p.name: p.read_bytes() for p in self.work.iterdir() if p.is_file() and p.suffix == '.json'}
        huge = goalfeed.request_update(F, {'kind': 'proposeTrade', 'give': [{'res': 'Spice', 'qty': i} for i in range(400)]},
                                       0, 100, 300, TOK)
        with self.assertRaises(ValueError):
            self.pub(huge)
        after = {p.name: p.read_bytes() for p in self.work.iterdir() if p.is_file() and p.suffix == '.json'}
        self.assertEqual(before, after)  # neither goals.json nor the counters moved
        self.assertEqual(self.pub(goalfeed.clear_update(F))['revision'], 2)  # the refused request used no revision

    def test_a_failed_replacement_leaves_the_prior_accepted_state_intact(self):
        self.pub(goalfeed.set_update(F, 1304))
        state, goals = (self.work / 'goals.state.json'), (self.work / 'goals.json')
        before = (state.read_bytes(), goals.read_bytes())
        real = goalfeed.write_atomic

        def failing(path, text, after=None):
            if path.name == 'goals.json':
                raise PermissionError('the game holds the file')
            return real(path, text, after)
        goalfeed.write_atomic = failing
        try:
            with self.assertRaises(PermissionError):
                self.pub(self.req())
        finally:
            goalfeed.write_atomic = real
        self.assertEqual((state.read_bytes(), goals.read_bytes()), before)
        again = self.pub(self.req())  # the same request goes through afterwards, with the revision the failed one would have had
        self.assertEqual((again['revision'], again['requestId']), (2, 1))

    def test_a_damaged_state_file_is_an_error_not_a_silent_reset(self):
        self.pub(goalfeed.set_update(F, 1304))
        (self.work / 'goals.state.json').write_text('{"revisions": ', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.pub(self.req())

    def test_a_new_session_voids_what_the_old_one_held(self):
        self.pub(self.req())
        self.pub(self.req())
        goalfeed.new_session(F, 'tok-2', self.work)
        st = goalfeed.request_state(F, self.work)
        self.assertEqual((st['flight'], st['queue'], st['match']), (None, [], 'tok-2'))
        self.assertEqual([u for u in self.updates() if u['op'] == 'request'], [])
        other = goalfeed.request_update(F, action(), 0, 100, 300, 'tok-3')
        with self.assertRaises(goalfeed.StaleSessionError):
            self.pub(other)  # explicit session adoption is the only way to switch matches
        goalfeed.adopt_session(F, 'tok-3', self.work)
        self.pub(other)
        goalfeed.adopt_session(F, 'tok-4', self.work)
        self.pub(goalfeed.request_update(F, action(), 0, 100, 300, 'tok-4'))
        self.assertEqual(goalfeed.request_state(F, self.work)['queue'], [])

    def test_the_builder_refuses_what_the_game_would_call_malformed(self):
        bad = [dict(action=5), dict(action={'kind': 'bogus'}), dict(action={'kind': 'probe', 'x': 1}),
               dict(base_revision=-1), dict(base_revision=True), dict(observed=0), dict(expires=100), dict(expires=100 + 601),
               dict(match=''), dict(match=None), dict(observed=float('nan'))]
        for over in bad:
            with self.subTest(over=over):
                args = dict(faction=F, action=action(), base_revision=0, observed=100, expires=300, match=TOK)
                args.update(over)
                with self.assertRaises(ValueError):
                    goalfeed.request_update(**args)

    def test_a_published_request_has_the_canonical_content_the_game_fingerprints(self):
        sent = self.pub(self.req(to='Fremen'))
        self.assertEqual(json.dumps(self.updates()[0]['action'], sort_keys=True), json.dumps(sent['action'], sort_keys=True))
        raw = (self.work / 'goals.json').read_text(encoding='utf-8')
        self.assertEqual(raw, json.dumps(json.loads(raw), sort_keys=True))  # keys sorted: the game reads the same order every time


class BookTests(unittest.TestCase):
    def setUp(self):
        self.lim = Limits()
        self.book = RequestBook(F, self.lim)
        self.book.match, self.book.caps = TOK, frozenset({'probe'})
        self.item = MenuItem(1, 'probe', action(), {'what': 'probe'})
        self.book.set_menu([self.item])

    def sent(self, rev=1, rid=None):
        req = self.book.new(self.item, 100, 100)
        self.book.written(req, {'revision': rev, 'observedGameS': 100, 'expiresGameS': 400}, 101)
        return req

    def ack(self, rev, status='accepted', why=None, g=102):
        return self.book.observe({'e': 'gack', 'f': F, 'rev': rev, 'op': 'request', 'status': status, 'why': why}, g)

    def greq(self, rid, st, g=103, **kw):
        return self.book.observe({'e': 'greq', 'f': F, 'rid': rid, 'rev': 1, 'st': st, 'why': kw.pop('why', 'ok'), **kw}, g)

    def test_the_stages_are_kept_apart(self):
        req = self.sent()
        self.ack(1)
        self.greq(1, 'attempt', 103)
        self.greq(1, 'sent', 104, link=77)
        self.greq(1, 'refused', 110, eng='Refused')
        self.greq(1, 'effect', 130)
        self.assertEqual({k: round(v) for k, v in req.stages.items()},
                         {'written': 101, 'admitted': 102, 'attempt': 103, 'sent': 104, 'refused': 110, 'effect': 130})
        self.assertEqual((req.state, req.link, req.eng), ('refused', 77, 'Refused'))

    def test_a_synchronous_answer_seen_before_its_send_is_reconciled_not_regressed(self):
        req = self.sent()
        self.greq(1, 'attempt')
        notices = self.greq(1, 'settled', 104)
        self.assertEqual([n for n, _ in notices], ['stage:settled'])
        late = self.greq(1, 'sent', 105)
        self.assertEqual([n for n, _ in late], ['late'])
        self.assertEqual((req.state, req.late), ('settled', 1))
        self.assertTrue(req.ended)

    def test_a_result_before_its_admission_ack_still_admits_and_ends_it(self):
        req = self.sent()
        self.greq(1, 'settled')
        self.ack(1)  # the ack row arrives last
        self.assertEqual(req.state, 'settled')
        self.assertEqual(self.book.rev_acc, 1)
        self.assertIsNone(self.book.flight)

    def test_a_repeated_or_reordered_row_changes_nothing(self):
        req = self.sent()
        self.ack(1)
        self.ack(1, 'duplicate')
        self.greq(1, 'sent')
        self.greq(1, 'attempt')  # behind `sent`
        self.greq(1, 'sent')
        self.assertEqual((req.state, req.late, req.dup), ('sent', 2, 1))

    def test_a_rejection_ends_it_with_the_games_why_and_a_late_rejection_of_a_running_one_is_ignored(self):
        req = self.sent()
        self.ack(1, 'rejected', 'unsupported')
        self.assertEqual((req.state, req.why, self.book.count['rejected:unsupported']), ('rejected', 'unsupported', 1))
        self.assertIsNone(self.book.flight)
        run = self.sent(2)
        self.greq(run.rid, 'attempt')
        self.assertEqual(self.ack(2, 'rejected', 'busy'), [])
        self.assertEqual(run.state, 'attempt')

    def test_a_row_about_a_request_this_sidecar_did_not_write_is_adopted(self):
        notices = self.greq(41, 'settled')
        self.assertEqual([n for n, _ in notices], ['stage:settled'])
        self.assertTrue(self.book.by_rid[41].adopted)
        self.assertEqual(self.book.count['adopted'], 1)

    def test_a_request_nobody_reports_on_closes_unknown_and_is_not_resent(self):
        req = self.sent()
        self.greq(1, 'attempt')
        self.assertIsNone(self.book.unresolved(400 + self.lim.req_grace))
        gone = self.book.unresolved(400 + self.lim.req_grace + 1)
        self.assertIs(gone, req)
        self.assertEqual((req.state, req.why), ('unknown', 'silent'))
        self.assertIsNone(self.book.unresolved(9999))

    def test_the_menu_is_withheld_without_its_context(self):
        for what, setup in (('no_session', lambda b: setattr(b, 'match', None)),
                            ('no_executor', lambda b: setattr(b, 'caps', frozenset())),
                            ('off', lambda b: None)):
            with self.subTest(what=what):
                book = RequestBook(F, Limits(req_on=what != 'off'))
                book.match, book.caps = TOK, frozenset({'probe'})
                book.set_menu([self.item])
                setup(book)
                view = book.view(100)
                self.assertEqual(view['menu'], [])
                self.assertIn(what, view['withheld'])
        self.assertEqual([m['id'] for m in self.book.view(100)['menu']], [1])

    def test_a_menu_entry_is_withheld_after_its_deadline_and_for_a_kind_the_build_lacks(self):
        self.book.set_menu([MenuItem(1, 'probe', action(), until=150), MenuItem(2, 'proposeTrade', {'kind': 'proposeTrade'})])
        self.assertEqual([m['id'] for m in self.book.view(100)['menu']], [1])
        self.assertEqual(self.book.view(150)['menu'], [])

    def test_the_slot_is_busy_while_one_is_in_flight_and_the_queue_is_full(self):
        self.sent()
        self.assertEqual(self.book.view(100)['menu'][0]['id'], 1)  # one queue place is still free
        self.book.queue.append(object())
        self.assertIn('busy', self.book.view(100)['withheld'])


class GuardTests(unittest.TestCase):
    def digest(self, **req):
        view = {'rev': 0, 'caps': ['probe'], 'menu': [{'id': 1, 'k': 'probe'}], 'inflight': None, 'queued': 0, **req}
        return {'g': 100, 'goal': {'active': False}, 'req': view}

    def check(self, edit, digest=None, now=110, events=(Event('opportunity', 'probe', P1, 100),), guards=None):
        g = guards or G.Guards(Limits())
        return g.check(edit, now, digest or self.digest(), list(events)).reason

    def test_a_request_must_name_a_menu_entry_the_digest_offered(self):
        ok = request_edit(1, 0, 'opportunity')
        self.assertEqual(self.check(ok), 'ok')
        self.assertEqual(self.check(request_edit(9, 0, 'opportunity')), 'menu')
        self.assertEqual(self.check(request_edit(1, 0, 'opportunity'), self.digest(menu=[])), 'menu')

    def test_stale_unsupported_busy_duplicate_trigger_are_each_refused(self):
        self.assertEqual(self.check(request_edit(1, 0, 'opportunity'), now=100 + Limits().stale_s + 1), 'stale')
        self.assertEqual(self.check(request_edit(1, 3, 'opportunity')), 'stale')  # the slot moved since the digest
        self.assertEqual(self.check(request_edit(1, 0, 'opportunity'), self.digest(caps=[])), 'unsupported')
        busy = self.digest(inflight={'rid': 1, 'menu': 7, 'st': 'sent'}, queued=Limits().req_queue)
        self.assertEqual(self.check(request_edit(1, 0, 'opportunity'), busy), 'busy')
        same = self.digest(inflight={'rid': 1, 'menu': 1, 'st': 'sent'})
        self.assertEqual(self.check(request_edit(1, 0, 'opportunity'), same), 'duplicate')
        self.assertEqual(self.check(request_edit(1, 0, 'nothing happened')), 'trigger')

    def test_the_request_budget_is_its_own_and_costs_other_domains_nothing(self):
        g = G.Guards(Limits())
        edit = request_edit(1, 0, 'opportunity')
        g.commit(edit, 100, self.digest())
        view = g.budget_view(101)
        self.assertEqual((view['left'], view['qleft']), (2, 1))  # capture goals keep their own budget
        later, wake = request_edit(1, 0, 'opportunity'), (Event('opportunity', 'probe', P0, 100),)  # a P0 event lifts the dwell
        self.assertEqual(self.check(later, now=110, events=wake, guards=g), 'ok')  # one request left
        g.commit(later, 110, self.digest())
        self.assertEqual(self.check(later, now=111, events=wake, guards=g), 'budget')
        self.assertEqual(g.check(Edit(OP_NOOP), 410, self.digest(), []).reason, 'noop')

    def test_requests_off_refuses_every_request(self):
        g = G.Guards(Limits(req_on=False))
        self.assertEqual(self.check(request_edit(1, 0, 'opportunity'), guards=g), 'request')


class FakeGame:
    """The game's side of a request, as rows: what rules/goals.py would log for the updates in the work dir. A script
    maps a request id to the rows it answers with; the default is admitted + attempt + settled."""

    def __init__(self, work, faction=F):
        self.work, self.f, self.seen = work, faction, set()
        self.answers = {}

    def rows(self, g):
        out = []
        path = self.work / 'goals.json'
        if not path.exists():  # nothing was published yet (a late or dead provider): the game has nothing to answer
            return out
        for u in json.loads(path.read_text(encoding='utf-8'))['updates']:
            if u['faction'] != self.f or u['op'] != 'request' or u['revision'] in self.seen:
                continue
            self.seen.add(u['revision'])
            rid, rev = u['requestId'], u['revision']
            ack = {'e': 'gack', 'f': self.f, 'rev': rev, 'status': 'accepted', 'why': None, 'op': 'request',
                   'kind': u['action']['kind'], 'g': g}
            stages = self.answers.get(rid, ['attempt', 'settled'])
            if stages and stages[0] == 'reject':
                out.append({**ack, 'status': 'rejected', 'why': stages[1]})
                continue
            out.append(ack)
            out += [{'e': 'greq', 'f': self.f, 'rid': rid, 'rev': rev, 'st': st, 'why': 'ok', 'owner': 'hook', 'eng': '',
                     'link': 0, 'cost': 0, 'nx': 0, 'late': 0, 'g': g + i + 1} for i, st in enumerate(stages)]
        return out


class SidecarFlowTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name)
        self.game = FakeGame(self.work)

    def make(self, plan=None, **kw):
        plan = plan if plan is not None else [{'at': 0, 'request': {'kind': 'probe'}}]
        sc = sidecar.Sidecar(F, ScriptedProvider(plan), Limits(), lambda u: goalfeed.publish(dict(u), self.work), None, None,
                             feed=Feed(self.work), menu_sources=[sidecar.ProbeMenu()], **kw)
        return sc

    def start(self, sc, caps=4, g=0):
        sc.on_row({'e': 'gsess', 'tok': TOK, 'g': g})
        sc.on_row({'e': 'gcap', 'rq': caps, 'v': 3, 'g': g})

    def tick(self, sc, g):
        """A row at game time g, then the rows the fake game answers the updates written so far with."""
        sc.on_row({'e': 'snap', 'f': F, 'g': g})
        for row in self.game.rows(g):
            sc.on_row(row)

    def written(self):
        path = self.work / 'goals.json'
        if not path.exists():
            return []
        return [u for u in json.loads(path.read_text(encoding='utf-8'))['updates'] if u['op'] == 'request']

    def test_a_request_is_published_once_followed_to_its_end_and_never_resent(self):
        sc = self.make()
        self.start(sc)
        self.tick(sc, 25)  # the menu opened with the session: an opportunity wakes the provider
        self.assertEqual(len(sc.written), 1)
        update = sc.written[0]
        self.assertEqual((update['op'], update['match'], update['action']), ('request', TOK, {'kind': 'probe'}))
        self.assertEqual(update['baseRevision'], 0)
        for g in range(30, 400, 10):
            self.tick(sc, g)
        self.assertEqual(len(sc.written), 1)  # the step was used; nothing resends it, whatever the result
        self.assertEqual(sc.book.by_rid[1].state, 'settled')
        self.assertEqual((sc.ledger.entries[0].status, sc.ledger.entries[0].reason), ('closed', 'settled'))
        self.assertIsNone(goalfeed.request_state(F, self.work)['flight'])
        self.assertEqual(self.written(), [])  # the finished request left the file
        self.assertEqual(sc.stats.events['req_done'], 1)

    def test_a_late_reply_loses_to_local_play(self):
        holder = []

        def drain():  # the game moved on a long way while the provider thought
            holder[0].on_row({'e': 'snap', 'f': F, 'g': 400}, defer_call=True)
        sc = self.make(drain=drain)
        holder.append(sc)
        self.start(sc)
        self.tick(sc, 25)
        self.assertEqual(sc.written, [])
        self.assertEqual(sc.guards.rejects.get('stale'), 1)
        self.assertEqual(self.written(), [])

    def test_a_request_the_game_refuses_is_not_retried_and_frees_the_slot(self):
        self.game.answers[1] = ['reject', 'unsupported']
        sc = self.make()
        self.start(sc)
        for g in range(25, 300, 10):
            self.tick(sc, g)
        self.assertEqual(sc.book.by_rid[1].why, 'unsupported')
        self.assertEqual(sc.ledger.entries[0].status, 'rejected')
        self.assertEqual(sc.book.count['rejected:unsupported'], 1)
        self.assertEqual(sc.guards.budget_view(300)['qleft'], 2)  # a refusal gave its budget back
        self.assertEqual(len(sc.written), 1)
        self.assertIsNone(goalfeed.request_state(F, self.work)['flight'])

    def test_a_human_takeover_ends_the_request_without_blocking_anything_else(self):
        self.game.answers[1] = ['blocked']
        sc = self.make()
        self.start(sc)
        for g in range(25, 200, 10):
            self.tick(sc, g)
        req = sc.book.by_rid[1]
        self.assertEqual(req.state, 'blocked')
        self.assertEqual(sc.stats.events['req_blocked'], 1)
        self.assertIsNone(sc.book.flight)
        self.assertIsNone(goalfeed.request_state(F, self.work)['flight'])  # the slot is free again
        self.assertEqual(sc.guards.budget_view(200)['left'], 2)  # the goal domain spent nothing

    def test_a_dead_provider_leaves_local_play_and_the_file_alone(self):
        class Dead:
            name, makes_calls = 'dead', True

            def decide(self, digest, events):
                return Edit(OP_NOOP, why='api error')
        sc = sidecar.Sidecar(F, Dead(), Limits(), lambda u: goalfeed.publish(dict(u), self.work), None, None, feed=Feed(self.work),
                             menu_sources=[sidecar.ProbeMenu()])
        self.start(sc)
        for g in range(25, 300, 10):
            self.tick(sc, g)
        self.assertEqual((sc.written, self.written()), ([], []))
        self.assertFalse((self.work / 'goals.json').exists())

    def test_a_restart_adopts_the_request_in_flight_and_its_result_frees_the_slot(self):
        sc = self.make()
        self.start(sc)
        self.game.answers[1] = []  # admitted, then silence
        self.tick(sc, 25)
        self.assertIsNotNone(goalfeed.request_state(F, self.work)['flight'])
        again = self.make()  # a new process: no memory but the files
        self.start(again, g=60)
        self.assertEqual(again.book.next_rid, 2)
        self.assertEqual(again.book.rev_acc, 1)
        self.assertEqual(again.book.flight.rid, 1)
        again.on_row({'e': 'greq', 'f': F, 'rid': 1, 'rev': 1, 'st': 'settled', 'why': 'ok', 'late': 0, 'g': 70})
        self.assertIsNone(goalfeed.request_state(F, self.work)['flight'])
        self.assertEqual(again.book.count['adopted'], 1)

    def test_a_new_session_drops_requests_of_the_old_one(self):
        sc = self.make()
        self.start(sc)
        self.game.answers[1] = []
        self.tick(sc, 25)
        sc.on_row({'e': 'gsess', 'tok': 'tok-2', 'g': 1})  # a new match: the clock restarts
        self.assertIsNone(sc.book.flight)
        self.assertEqual(goalfeed.request_state(F, self.work)['match'], 'tok-2')
        self.assertEqual(self.written(), [])

    def test_a_request_nobody_answers_is_closed_unknown_after_its_expiry(self):
        self.game.answers[1] = []
        sc = self.make()
        self.start(sc)
        self.tick(sc, 25)
        for g in range(30, 25 + int(Limits().req_ttl) + int(Limits().req_grace) + 40, 10):
            self.tick(sc, g)
        self.assertEqual(sc.book.by_rid[1].state, 'unknown')
        self.assertEqual(sc.stats.events['req_blocked'], 1)
        self.assertIsNone(goalfeed.request_state(F, self.work)['flight'])
        self.assertEqual(len(sc.written), 1)  # never resubmitted

    def test_without_a_session_or_an_executor_nothing_is_offered(self):
        for caps, session in ((0, True), (4, False)):
            with self.subTest(caps=caps, session=session):
                sc = self.make()
                if session:
                    sc.on_row({'e': 'gsess', 'tok': TOK, 'g': 0})
                sc.on_row({'e': 'gcap', 'rq': caps, 'v': 3, 'g': 0})
                for g in (25, 60, 90):
                    self.tick(sc, g)
                self.assertEqual(sc.written, [])


class DigestAndEventTests(unittest.TestCase):
    def builder(self, **kw):
        lim = Limits(**kw)
        book = RequestBook(F, lim)
        book.match, book.caps = TOK, frozenset({'probe'})
        book.set_menu([MenuItem(1, 'probe', action(), {'what': 'probe'})])
        return DigestBuilder(F, lim, Ownership(), book), book

    def test_only_what_the_build_executes_is_advertised(self):
        builder, book = self.builder()
        d = builder.build({'left': 2, 'rleft': 3, 'qleft': 2, 'locked': []}, [])
        self.assertEqual(d['ops'], {'ops': ['noop', 'set', 'clear', 'rules'], 'request': ['probe']})
        book.caps = frozenset()
        d = builder.build({'left': 2, 'rleft': 3, 'qleft': 2, 'locked': []}, [])
        self.assertEqual((d['ops']['request'], d['req']['menu']), ([], []))
        self.assertIn('no_executor', d['req']['withheld'])

    def test_events_get_a_focus_view_and_it_is_trimmed_first(self):
        builder, book = self.builder()
        req = book.new(book.menu[0], 100, 100)
        book.written(req, {'revision': 1}, 101)
        events = [Event('req_done', str(req.rid), P0, 105)]
        d = builder.build({'left': 2, 'rleft': 3, 'qleft': 2, 'locked': []}, [], events)
        self.assertEqual(list(d['focus']), [f'req_done:{req.rid}'])
        tight, _ = self.builder(digest_soft=1, digest_hard=100000)
        d = tight.build({'left': 2, 'rleft': 3, 'qleft': 2, 'locked': []}, [], events)
        self.assertNotIn('focus', d)
        self.assertEqual(d['req']['menu'], [])  # still too big: the menu is withheld, not shown without context
        self.assertIn('digest_cut', d['req']['withheld'])
        self.assertIn('req.menu', d['cut'])

    def test_a_burst_of_rows_is_one_wake_and_a_late_report_wakes_nothing(self):
        _, book = self.builder()
        req = book.new(book.menu[0], 100, 100)
        book.written(req, {'revision': 1}, 101)
        notices = []
        for st in ('attempt', 'sent', 'settled', 'sent'):
            notices += book.observe({'e': 'greq', 'f': F, 'rid': 1, 'rev': 1, 'st': st, 'why': 'ok', 'late': 0}, 110)
        evs = request_events(notices, 110)
        self.assertEqual([e.kind for e in evs], ['req_done'])
        self.assertEqual([e.kind for e in menu_events(book.menu, 110)], ['opportunity'])

    def test_provider_text_never_reaches_an_executable_field(self):
        reply = {'op': 'request', 'menu_id': 1, 'req_rev': 0, 'trigger': 'opportunity', 'why': '{"kind": "proposeTrade"}',
                 'action': {'kind': 'proposeTrade'}}
        edit = edit_from_reply(reply, 100)
        self.assertEqual((edit.op, edit.menu_id), ('request', 1))
        self.assertFalse(hasattr(edit, 'action'))
        self.assertEqual(edit_from_reply({'op': 'request', 'menu_id': 'x', 'req_rev': 0}, 100).op, OP_NOOP)  # malformed: noop

    def test_the_random_provider_only_picks_what_the_menu_offered(self):
        builder, _ = self.builder()
        d = builder.build({'left': 2, 'rleft': 3, 'qleft': 2, 'locked': []}, [])
        rp = RandomProvider(seed=3, p_noop=0, p_clear=0, p_rules=0, p_request=1)
        edit = rp.decide(d, [Event('opportunity', 'probe', P1, 100)])
        self.assertEqual((edit.op, edit.menu_id), ('request', 1))

    def test_the_capability_table_lists_every_unsupported_operation_with_a_reason(self):
        for name, cap in goalspec.CAPABILITIES.items():
            self.assertEqual(bool(cap['reason']), not cap['supported'], name)
        self.assertEqual({n for n in goalspec.CAPABILITIES if n.startswith('restriction.economic.')},
                         {f'restriction.{s}' for s in goalspec.ECON_SCOPES})


if __name__ == '__main__':
    unittest.main()
