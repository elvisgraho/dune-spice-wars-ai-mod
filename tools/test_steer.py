"""Breakage smokes for the steering sidecar (tools/steer/) and the two goal-hook switches it needs (rules/goals.py
GOAL_HOLD_CAP, GOAL_STALE_CHECK). Per README "What offline tests may check": nothing here judges an AI choice or a
tuning number. The sidecar tests check contracts (what reaches goals.json, the digest cap, no network import); the
emitted-section tests check that the code reaches its end without a trap. AIMOD_TEST_BOOT picks the boot file."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import goalfeed
import test_goals as tg
from campaign_probe import Obj, Probe
from goalspec import GOAL, UPDATE
from rules import thresholds
from steer import guards, providers
from steer.digest import DigestBuilder, size
from steer.events import EventQueue
from steer.model import Edit, Event, Expect, Limits, OP_CLEAR, OP_NOOP, OP_SET, P0, P1, P2
from steer.sidecar import Sidecar

LIM = Limits()


def ent(i, name='Alifin', o=None):
    return {'id': i, 'k': 'Village', 'o': o, 'p': name, 'x': 1.0, 'y': 2.0}


def rows(f='Atreides', n_targets=3):
    """A short fake match: snaps, a strat row, candidate scores, an order, a village taken."""
    out = [{'e': 'snap', 'f': f, 'g': 0.0, 'sol': 100.0, 'wat': 5.0, 'pc': 1.0, 'structs': 2.0, 'armies': 3.0,
            'soln': 1.0, 'watn': 1.0, 'pcn': 1.0},
           {'e': 'strat', 'f': f, 'g': 10.0, 'post': 'expand', 'S': 5000.0, 'tgt': None},
           {'e': 'bthreat', 'f': f, 'g': 10.0, 'eta': 500.0}]
    out += [{'e': 'ascore', 'f': f, 'g': 20.0 + i, 's': 50.0 - i, 'tgt': ent(1000 + i, f'V{i}')} for i in range(n_targets)]
    out += [{'e': 'order', 'f': f, 'g': 30.0, 'oid': 1, 'type': 'Military', 'act': 'ArmySiege', 'n': 2, 'tgt': ent(1000)},
            {'e': 'end', 'f': f, 'g': 60.0, 'oid': 1, 'why': 'Success', 'tgt': ent(1000, o=f)}]
    return out


def goal_digest(active=False, progressing=False, tgt=None, g=100):
    return {'g': g, 'targets': [{'id': 1000, 'name': 'A', 's': 5, 'o': None}, {'id': 1001, 'name': 'B', 's': 4, 'o': None}],
            'goal': {'active': active, 'progressing': progressing, 'tgt': tgt}}


def set_edit(target=1000, trigger='taken', now=100.0, **kw):
    return Edit(OP_SET, target, 'normal', trigger, 'why', Expect('structs', 'up', 1.0, now + 600.0), **kw)


class DigestAndQueueTests(unittest.TestCase):
    def test_the_digest_stays_under_the_hard_cap_even_when_stuffed(self):
        b = DigestBuilder('Atreides', LIM)
        for r in rows(n_targets=40):
            b.observe(r)
        for oid in range(100, 140):
            b.observe({'e': 'order', 'f': 'Atreides', 'g': 70.0, 'oid': oid, 'type': 'Military', 'act': 'X' * 60,
                       'tgt': ent(oid, 'N' * 60)})
        big_ledger = [{'rev': i, 'g': i, 'edit': 'capture 1 high', 'st': 'rejected', 'why': 'trigger'} for i in range(60)]
        d = b.build({'left': 2, 'locked': []}, big_ledger)
        self.assertLessEqual(size(d), LIM.digest_hard)

    def test_unknown_rows_and_other_factions_are_ignored(self):
        b = DigestBuilder('Atreides', LIM)
        b.observe({'e': 'somenewrow', 'f': 'Atreides', 'g': 1.0, 'x': {'y': 1}})
        b.observe({'e': 'snap', 'f': 'Fremen', 'g': 2.0, 'sol': 9.0})
        self.assertNotIn('sol', b.build({'left': 2, 'locked': []}, [])['econ'])

    def test_the_queue_replaces_by_key_and_drops_over_capacity(self):
        q = EventQueue(LIM)
        for i in range(LIM.queue_cap * 2):
            q.push(Event('k', str(i), P2 if i % 2 else P1, float(i)))
        self.assertLessEqual(len(q), LIM.queue_cap)
        q.push(Event('k', str(LIM.queue_cap * 2 - 1), P0, 99.0))
        self.assertTrue(q.worth_a_call())
        self.assertTrue(q.drain())
        self.assertEqual(len(q), 0)


class GuardTests(unittest.TestCase):
    def test_noop_and_clear_are_free_and_a_set_needs_its_parts(self):
        g = guards.Guards(LIM)
        ev = [Event('taken', '1', P1, 100.0)]
        self.assertTrue(g.check(Edit(OP_NOOP), 100.0, goal_digest(), ev).ok)
        self.assertFalse(g.check(Edit(OP_CLEAR), 100.0, goal_digest(), ev).ok)  # nothing to clear
        self.assertTrue(g.check(Edit(OP_CLEAR), 100.0, goal_digest(active=True, tgt=1000), ev).ok)
        self.assertFalse(g.check(Edit(OP_SET, 1000, 'normal', 'taken'), 100.0, goal_digest(), ev).ok)  # no Expect
        self.assertTrue(g.check(set_edit(), 100.0, goal_digest(), ev).ok)

    def test_dwell_flip_budget_and_lock_reject_in_the_sidecar(self):
        g = guards.Guards(LIM)
        ev = [Event('taken', '1', P1, 100.0)]
        d = goal_digest()
        self.assertTrue(g.check(set_edit(), 100.0, d, ev).ok)
        g.commit(set_edit(), 100.0, d)
        active = goal_digest(active=True, tgt=1000, g=110)
        self.assertEqual(g.check(set_edit(1001, now=110.0), 110.0, active, ev).reason, 'dwell')
        g.commit(set_edit(1001, now=400.0), 400.0, active)  # replaced: 1000 is dropped
        later = goal_digest(active=True, tgt=1001, g=700)
        self.assertEqual(g.check(set_edit(1000, now=700.0), 700.0, later, ev).reason, 'flip')
        g.note_outcome('goal', 'miss', 500.0)
        g.note_outcome('goal', 'miss', 510.0)
        self.assertEqual(g.check(set_edit(1001, now=520.0), 520.0, goal_digest(g=520), ev).reason, 'locked')

    def test_a_view_older_than_the_bound_is_stale(self):
        g = guards.Guards(LIM)
        ev = [Event('taken', '1', P1, 100.0)]
        self.assertEqual(g.check(set_edit(now=1000.0), 1000.0, goal_digest(g=100), ev).reason, 'stale')

    def test_a_ledger_review_reads_the_metric(self):
        led = guards.Ledger()
        e = led.record(set_edit(), guards.Verdict(True, 'ok'), 100.0, base=2.0)
        self.assertEqual(guards.review(e, {'structs': 5.0}), 'hit')
        self.assertEqual(guards.review(e, {'structs': None}), 'miss')


class ProviderAndSidecarTests(unittest.TestCase):
    def test_no_network_library_is_imported_until_claude_is_built(self):
        src = Path(providers.__file__).read_text(encoding='utf-8').splitlines()
        self.assertEqual([ln for ln in src if ln.startswith(('import anthropic', 'from anthropic'))], [])
        with self.assertRaises(ValueError):
            providers.make('nope')
        self.assertEqual(providers.edit_from_reply({'op': 'set'}, 0.0).op, OP_NOOP)  # malformed: no edit

    def test_a_replayed_session_writes_only_updates_the_goal_hook_accepts_by_shape(self):
        for name in ('none', 'random'):
            with self.subTest(provider=name):
                sc = Sidecar('Atreides', providers.make(name, 1), LIM)
                for r in rows() + [{'e': 'strat', 'f': 'Atreides', 'g': 90.0 + 10 * i, 'post': 'hold', 'S': 1.0}
                                   for i in range(30)]:
                    sc.on_row(r)
                for u in sc.written:
                    self.assertLessEqual(set(u), set(UPDATE) - {'v', 'revision'})
                    self.assertLessEqual(set(u.get('goal', {})), set(GOAL))
                    self.assertIn('observedGameS', u)

    def test_the_live_publisher_writes_through_goalfeed(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            pub = goalfeed.publish({'faction': 'Atreides', 'op': 'clear', 'observedGameS': 5}, work)
            self.assertEqual(pub['revision'], 1)
            self.assertEqual(json.loads((work / 'goals.json').read_text())['updates'][0]['op'], 'clear')


class CapProbe(Probe):
    def __init__(self):
        super().__init__(wanted={'build_goals', 'build_goal_weight', 'build_goal_hold', 'build_goal_lead'}, build=caps_on)


def caps_on():
    from contextlib import ExitStack, contextmanager

    @contextmanager
    def on():
        with ExitStack() as stack:
            for name in ('GOALS_READ', 'GOALS_USE', 'GOAL_HOLD_CAP', 'GOAL_STALE_CHECK'):
                stack.enter_context(patch(f'rules.goals.{name}', True))
            yield
    return on()


class CappedGoalTests(tg.GoalTransportTests):
    """The transport tests again with GOAL_HOLD_CAP and GOAL_STALE_CHECK on, plus a smoke per new section."""

    @classmethod
    def setUpClass(cls):
        cls.p = CapProbe()
        cls.game = cls.p.frames['build_goals']['cx'].global_of('$Game')

    @classmethod
    def tearDownClass(cls):
        cls.p = cls.game = None

    def test_the_new_switches_default_off(self):
        self.assertIs(thresholds.GOAL_HOLD_CAP, False)
        self.assertIs(thresholds.GOAL_STALE_CHECK, False)

    def test_the_hold_cap_section_runs_before_and_after_the_cap(self):
        self.write(tg.update(3))
        self.tick(100.0)
        for t, qty in ((110.0, 26.5), (200.0, 26.5), (420.0, 26.5), (900.0, 20.0), (1500.0, 20.0)):
            self.state['time'] = t
            self.holds(1304, [Obj(res='Authority', qty=qty)])
        self.holds(1304, [])
        self.assertEqual(self.traps(), [])

    def test_the_observed_check_section_runs_with_fresh_old_and_wrong_typed_views(self):
        for rev, observed in ((3, 95), (4, 1), (5, 'x'), (6, None), (7, 2.5)):
            self.write(tg.update(rev, observedGameS=observed))
            self.poll()
        self.assertEqual(len(self.acks()), 5)
        self.assertEqual(self.traps(), [])


if __name__ == '__main__':
    unittest.main()
