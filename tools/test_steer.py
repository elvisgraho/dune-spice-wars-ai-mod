"""Breakage smokes for the steering sidecar (tools/steer/) and the two goal hooks it needs (rules/goals.py: the
Authority hold cap, the stale-view check). Per README "What offline tests may check": nothing here judges an AI choice or a
tuning number. The sidecar tests check contracts (what reaches goals.json, the digest cap, no network import); the
emitted-section tests check that the code reaches its end without a trap. AIMOD_TEST_BOOT picks the boot file."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import goalfeed
import goalspec
try:
    import test_goals as tg
    from campaign_probe import Obj, Probe
except FileNotFoundError:
    tg = Obj = Probe = None
from goalspec import GOAL, UPDATE
from steer import guards, providers
from steer.digest import DigestBuilder, size
from steer.events import EventQueue
from steer.model import (CH_ADD, CH_CHANGE, CH_REMOVE, Edit, Event, Expect, Limits, OP_CLEAR, OP_NOOP, OP_RULES, OP_SET, P0,
                         P1, P2, RuleChange, rules_edit)
from steer.sidecar import Sidecar, follow
from steer.world import Ownership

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
    return Edit(OP_SET, target, 'normal', trigger=trigger, why='why', expect=Expect('structs', 'up', 1.0, now + 600.0), **kw)


class DigestAndQueueTests(unittest.TestCase):
    def test_the_digest_stays_under_the_hard_cap_even_when_stuffed(self):
        b = DigestBuilder('Atreides', LIM, Ownership())
        for r in rows(n_targets=40):
            b.observe(r)
        for oid in range(100, 140):
            b.observe({'e': 'order', 'f': 'Atreides', 'g': 70.0, 'oid': oid, 'type': 'Military', 'act': 'X' * 60,
                       'tgt': ent(oid, 'N' * 60)})
        big_ledger = [{'rev': i, 'g': i, 'edit': 'capture 1 high', 'st': 'rejected', 'why': 'trigger'} for i in range(60)]
        d = b.build({'left': 2, 'locked': []}, big_ledger)
        self.assertLessEqual(size(d), LIM.digest_hard)

    def test_unknown_rows_and_other_factions_are_ignored(self):
        b = DigestBuilder('Atreides', LIM, Ownership())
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
        self.assertFalse(g.check(Edit(OP_SET, 1000, 'normal', trigger='taken'), 100.0, goal_digest(), ev).ok)  # no Expect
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
        self.assertEqual(g.check(Edit(OP_CLEAR), 1000.0, goal_digest(active=True), ev).reason, 'stale')

    def test_a_ledger_review_reads_the_metric(self):
        led = guards.Ledger()
        e = led.record(set_edit(), guards.Verdict(True, 'ok'), 100.0, base=2.0)
        self.assertEqual(guards.review(e, {'structs': 5.0}), 'hit')
        self.assertEqual(guards.review(e, {'structs': None}), 'miss')


class ProviderAndSidecarTests(unittest.TestCase):
    def test_only_real_diplomatic_changes_count_as_war_or_peace(self):
        sc = Sidecar('Atreides', providers.make('none'))
        sc.on_row({'e': 'peace', 'act': 'refuse', 'f': sc.f, 'from': 'Fremen', 'g': 1})
        sc.on_row({'e': 'dmz', 'act': 'war', 'f': sc.f, 'vs': 'Fremen', 'r': 3, 'g': 2})
        self.assertFalse(sc.stats.events.get('peace'))
        self.assertFalse(sc.stats.events.get('war'))
        sc.on_row({'e': 'dstat', 'f': 'Fremen', 'to': sc.f, 'st0': 'War', 'st1': 'Peace', 'g': 3})
        sc.on_row({'e': 'dstat', 'f': sc.f, 'to': 'Fremen', 'st0': 'Peace', 'st1': 'War', 'g': 4})
        self.assertEqual(sc.stats.events.get('peace'), 1)
        self.assertEqual(sc.stats.events.get('war'), 1)

    def test_live_batch_and_inflight_clear_respect_newer_goals(self):
        provider = mock.Mock(makes_calls=True)
        provider.decide.return_value = Edit(OP_CLEAR)
        sc = Sidecar('Atreides', provider, Limits(heartbeat=1, wake=0), publish=mock.Mock())

        def ack(rev):
            return f'AIMOD {{e : gack, f : Atreides, status : accepted, op : set, rev : {rev}, tgt : {10+rev}, exp : 500, g : {rev}}}'

        with mock.patch('steer.sidecar.Follower') as source:
            source.return_value.restarted = False
            source.return_value.lines.side_effect = [[ack(1), ack(2)], [ack(3)]]
            follow(sc, max_real_s=-1)
        self.assertEqual(provider.decide.call_args.args[0]['goal']['tgt'], 12)
        self.assertEqual(sc.builder.goal['tgt'], 13)
        self.assertEqual(sc.guards.rejects, {'stale': 1})
        sc.publish.assert_not_called()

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
                    self.assertLessEqual(set(u), (set(UPDATE) | {'rules', 'baseRevision'}) - {'v', 'revision'})
                    self.assertLessEqual(set(u.get('goal', {})), set(GOAL))
                    self.assertIn('observedGameS', u)

    def test_the_live_publisher_writes_through_goalfeed(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            pub = goalfeed.publish({'faction': 'Atreides', 'op': 'clear', 'observedGameS': 5}, work)
            self.assertEqual(pub['revision'], 1)
            self.assertEqual(json.loads((work / 'goals.json').read_text())['updates'][0]['op'], 'clear')


def fake_rules_update(faction, rules, base_revision, observed):
    """Stands in for goalfeed.rules_update (piece B): the update dict of one faction's complete rule list."""
    return {'faction': faction, 'op': 'rules', 'rules': rules, 'baseRevision': base_revision, 'observedGameS': observed,
            'expiresGameS': 99999}


def rule_item(i, to, until=None, src='adv'):
    return {'id': i, 'to': to, 'until': until, 'src': src}


def rules_digest(items=(), rev=2, g=100, victims=('Fremen', 'Harkonnen', 'Corrino')):
    return {**goal_digest(g=g), 'rules': {'rev': rev, 'victims': list(victims), 'items': list(items), 'max': 4}}


class RulesTestCase(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(goalspec, 'MAX_RULES', 4, create=True),
                  mock.patch.object(goalspec, 'RULE_KINDS', ('forbidDeclaration',), create=True),
                  mock.patch.object(goalfeed, 'rules_update', fake_rules_update, create=True)):
            p.start()
            self.addCleanup(p.stop)


class RuleParseAndDigestTests(RulesTestCase):
    def test_a_rules_reply_parses_to_changes_and_a_malformed_one_is_a_noop(self):
        reply = {'op': 'rules', 'rules_rev': 2, 'trigger': 'heartbeat', 'why': 'w', 'rule_changes': [
            {'op': 'add', 'id': 0, 'faction': 'Fremen', 'until': 0}, {'op': 'change', 'id': 3, 'faction': '', 'until': 900}]}
        e = providers.edit_from_reply(reply, 100.0)
        self.assertEqual((e.op, e.base_rev, e.trigger), (OP_RULES, 2, 'heartbeat'))
        self.assertEqual(e.changes, (RuleChange(CH_ADD, 0, 'Fremen', None), RuleChange(CH_CHANGE, 3, '', 900.0)))
        self.assertEqual(providers.edit_from_reply({'op': 'rules', 'rules_rev': 2}, 0.0).op, OP_NOOP)
        self.assertIn(OP_RULES, providers.EDIT_SCHEMA['properties']['op']['enum'])

    def feed(self):
        b = DigestBuilder('Atreides', LIM, Ownership())
        for r in rows():
            b.observe(r)
        for f, g in (('Atreides', 10.0), ('Fremen', 20.0), ('Harkonnen', 30.0), ('Corrino', 40.0)):
            b.observe({'e': 'bthreat', 'f': f, 'g': g, 'eta': 500.0})
        b.observe({'e': 'rpon', 'f': 'Atreides', 'g': 50.0, 'to': 'Harkonnen', 'until': None, 'rule': 0})
        b.observe({'e': 'rpon', 'f': 'Fremen', 'g': 50.0, 'to': 'Atreides', 'until': 2400, 'rule': 0})  # not ours
        return b

    def test_the_digest_offers_alive_others_and_the_table_with_stable_ids(self):
        b = self.feed()
        r = b.build({'left': 2, 'rleft': 3, 'locked': []}, [])['rules']
        self.assertEqual(r['victims'], ['Corrino', 'Fremen', 'Harkonnen'])  # not Atreides itself
        self.assertEqual(r['items'], [rule_item(1, 'Harkonnen', None, 'scn')])
        b.observe({'e': 'bthreat', 'f': 'Fremen', 'g': 2000.0, 'eta': 500.0})  # the others stopped reporting: eliminated
        self.assertEqual(b.rules_view()['victims'], ['Fremen'])
        b = self.feed()
        b.expect_rules(7, [{'kind': 'forbidDeclaration', 'faction': 'Fremen', 'untilGameS': 900}])
        b.observe({'e': 'gack', 'f': 'Atreides', 'g': 60.0, 'rev': 7, 'status': 'accepted'})
        r = b.rules_view()
        self.assertEqual((r['rev'], r['items'][1]), (7, rule_item(2, 'Fremen', 900)))
        self.assertFalse(b.goal)  # the ack of a rules update is not a goal
        b.observe({'e': 'rpoff', 'f': 'Atreides', 'g': 70.0, 'to': 'Fremen', 'src': 'adv'})
        self.assertEqual([i['to'] for i in b.rules_view()['items']], ['Harkonnen'])
        b.observe({'e': 'strat', 'f': 'Atreides', 'g': 5000.0})  # g past every until: the scenario's open ban stays
        self.assertEqual(len(b.rules_view()['items']), 1)

    def test_a_rejected_rules_ack_changes_neither_the_list_nor_the_revision(self):
        b = self.feed()
        b.expect_rules(4, [{'kind': 'forbidDeclaration', 'faction': 'Fremen', 'untilGameS': None}])
        b.observe({'e': 'gack', 'f': 'Atreides', 'g': 60.0, 'rev': 4, 'status': 'rejected', 'why': 'stale'})
        self.assertEqual((b.rules_view()['rev'], len(b.rules_view()['items'])), (0, 1))

    def test_manual_rules_and_goal_acknowledgements_have_independent_state(self):
        b = self.feed()
        ack = {'e': 'gack', 'f': b.f, 'status': 'accepted'}
        b.observe(dict(ack, op='set', rev=6, tgt=42, exp=500))
        b.observe({'e': 'rpon', 'f': b.f, 'to': 'Fremen', 'src': 'adv', 'until': 300})
        b.observe(dict(ack, op='rules', rev=7))
        self.assertTrue(b.goal_active())
        self.assertEqual(b.adv, {'Fremen': 300})
        b.observe(dict(ack, op='clear', rev=8))
        self.assertEqual(b.rules_view()['rev'], 7)
        b.observe({'e': 'rpoff', 'f': b.f, 'to': 'Fremen', 'why': 'removed'})  # older log
        self.assertFalse(b.adv)

    def test_trimming_never_touches_the_rules_block_or_its_ids(self):
        b = self.feed()
        for r in rows(n_targets=40):
            b.observe(r)
        before = b.rules_view()
        d = b.build({'left': 2, 'rleft': 3, 'locked': []}, [{'rev': i, 'g': i, 'edit': 'x' * 80, 'st': 'noop'} for i in range(60)])
        self.assertLessEqual(size(d), LIM.digest_hard)
        self.assertEqual(d['rules'], before)

    def test_rules_off_leaves_the_block_out(self):
        b = DigestBuilder('Atreides', Limits(rules_on=False), Ownership())
        self.assertNotIn('rules', b.build({'left': 2, 'rleft': 3, 'locked': []}, []))


class RuleGuardTests(RulesTestCase):
    EV = [Event('heartbeat', '', P2, 100.0)]

    def check(self, changes, digest=None, base=2, g=None, ev=None, guard=None):
        guard = guard or guards.Guards(LIM)
        d = digest or rules_digest([rule_item(1, 'Harkonnen', None, 'scn'), rule_item(2, 'Fremen', 900)])
        e = rules_edit(changes, base, 'heartbeat')
        return guard.check(e, d['g'] if g is None else g, d, ev or self.EV).reason

    def test_a_legal_add_change_and_remove_pass(self):
        for c in (RuleChange(CH_ADD, faction='Corrino', until=500.0), RuleChange(CH_ADD, faction='Corrino'),
                  RuleChange(CH_CHANGE, 2, until=None), RuleChange(CH_REMOVE, 2)):
            with self.subTest(change=c):
                self.assertEqual(self.check([c]), 'ok')

    def test_the_scenarios_rule_and_bad_ids_victims_and_times_are_refused(self):
        bad = {'scenario id': RuleChange(CH_REMOVE, 1), 'scenario edit': RuleChange(CH_CHANGE, 1, until=500.0),
               'unknown id': RuleChange(CH_REMOVE, 9), 'not a victim': RuleChange(CH_ADD, faction='Nobody', until=500.0),
               'self': RuleChange(CH_ADD, faction='Atreides', until=500.0),
               'second rule on one victim': RuleChange(CH_ADD, faction='Fremen', until=500.0),
               'scenario victim': RuleChange(CH_ADD, faction='Harkonnen', until=500.0),
               'past time': RuleChange(CH_ADD, faction='Corrino', until=100.0),
               'earlier': RuleChange(CH_CHANGE, 2, until=50.0),
               'text time': RuleChange(CH_ADD, faction='Corrino', until='soon')}
        for why, c in bad.items():
            with self.subTest(why):
                self.assertEqual(self.check([c]), 'rule')
        self.assertEqual(self.check([]), 'rule')

    def test_more_than_max_rules_is_refused(self):
        d = rules_digest([rule_item(i, f'V{i}', None) for i in range(1, 5)], victims=('Corrino',))
        self.assertEqual(self.check([RuleChange(CH_ADD, faction='Corrino')], d), 'rule')

    def test_a_stale_base_revision_or_view_is_refused(self):
        c = [RuleChange(CH_ADD, faction='Corrino')]
        self.assertEqual(self.check(c, base=1), 'stale')
        self.assertEqual(self.check(c, base=3), 'stale')
        self.assertEqual(self.check(c, g=100 + LIM.stale_s + 1), 'stale')

    def test_the_trigger_and_an_edit_with_no_effect_are_refused(self):
        c = [RuleChange(CH_ADD, faction='Corrino')]
        self.assertEqual(self.check(c, ev=[Event('taken', '1', P1, 100.0)]), 'trigger')
        self.assertEqual(self.check([RuleChange(CH_CHANGE, 2, until=900.0)]), 'nothing')

    def test_the_rule_budget_counts_every_changed_rule_inside_the_global_one(self):
        g = guards.Guards(LIM)
        d = rules_digest(victims=('A', 'B', 'C', 'D'))
        four = [RuleChange(CH_ADD, faction=f, until=900.0) for f in 'ABCD']
        self.assertEqual(self.check(four, d, guard=g), 'budget')                   # four changes: over budget_rule 3
        e = rules_edit(four[:3], 2, 'heartbeat')
        self.assertTrue(g.check(e, 100.0, d, self.EV).ok)
        g.commit(e, 100.0, d)
        self.assertEqual(g.budget_view(100.0)['rleft'], 0)
        self.assertEqual(g.budget_view(100.0)['left'], 1)                          # the global budget (4) paid three
        later = rules_digest(victims=('A', 'B', 'C', 'D'), g=300)
        self.assertEqual(g.check(rules_edit([RuleChange(CH_REMOVE, 9)], 2, 'heartbeat'), 300.0, later, self.EV).reason, 'rule')
        self.assertEqual(g.check(rules_edit(four[3:], 2, 'heartbeat'), 300.0, later, self.EV).reason, 'budget')
        g.release('rule', 100.0)
        self.assertEqual(g.budget_view(100.0)['rleft'], 3)

    def test_rules_off_refuses_every_rule_edit(self):
        lim = Limits(rules_on=False)
        self.assertEqual(guards.Guards(lim).check(rules_edit([RuleChange(CH_ADD, faction='Corrino')], 2, 'heartbeat'),
                                                  100.0, goal_digest(), self.EV).reason, 'rule')


STEP_ROWS_EVERY = 30.0


class RuleSidecarTests(RulesTestCase):
    PLAN = [{'at': 100, 'changes': [{'op': 'add', 'faction': 'Fremen', 'until': 5000}]},
            {'at': 400, 'changes': [{'op': 'change', 'faction': 'Fremen', 'until': 6000}]},
            {'at': 700, 'changes': [{'op': 'remove', 'faction': 'Fremen'}]},
            {'at': 1000, 'changes': [{'op': 'remove', 'faction': 'Harkonnen'}]},
            {'at': 1300, 'base_delta': -1, 'force': True, 'changes': [{'op': 'add', 'faction': 'Fremen', 'until': 7000}]},
            {'at': 1600, 'force': True, 'changes': [{'op': 'add', 'faction': 'Nobody', 'until': 7000}]}]

    def run_plan(self, plan, lim=None, upto=2000.0):
        """The sidecar over a fake match; the fake game acks accepted revisions and rejects `forced` ones."""
        self.acks, self.revs = [], 0

        def publish(update):
            self.revs += 1
            self.acks.append((self.revs, update))
            return {**update, 'revision': self.revs}
        sc = Sidecar('Atreides', providers.ScriptedProvider(plan), lim or Limits(heartbeat=120.0, dwell=60.0), publish)
        sc.on_row({'e': 'gsess', 'g': 0.0, 'tok': 'm1'})
        sc.on_row({'e': 'rpon', 'f': 'Atreides', 'g': 1.0, 'to': 'Harkonnen', 'until': None, 'rule': 0})
        g = 10.0
        while g < upto:
            if g % 300 == 10.0:
                for f in ('Fremen', 'Harkonnen', 'Corrino'):
                    sc.on_row({'e': 'bthreat', 'f': f, 'g': g, 'eta': 500.0})
            sc.on_row({'e': 'strat', 'f': 'Atreides', 'g': g, 'post': 'hold', 'S': 1.0})
            while self.acks:
                rev, u = self.acks.pop(0)
                stale = u['baseRevision'] != max(self.accepted_revs, default=0)
                why = 'stale' if stale else 'rule' if any(r['faction'] == 'Nobody' for r in u['rules']) else None
                if why is None:
                    self.accepted_revs.append(rev)
                sc.on_row({'e': 'gack', 'f': 'Atreides', 'g': g + 1, 'rev': rev,
                           'status': 'rejected' if why else 'accepted', 'why': why})
            g += STEP_ROWS_EVERY
        return sc

    def setUp(self):
        super().setUp()
        self.accepted_revs = []

    def test_the_scripted_plan_publishes_complete_lists_and_the_guards_refuse_the_rest(self):
        sc = self.run_plan(self.PLAN)
        rules = [u['rules'] for u in sc.written]
        self.assertEqual([u['op'] for u in sc.written], [OP_RULES] * 5)  # the scenario-rule attempt published nothing
        self.assertEqual(rules[0], [{'kind': 'forbidDeclaration', 'faction': 'Fremen', 'untilGameS': 5000}])
        self.assertEqual(rules[1], [{'kind': 'forbidDeclaration', 'faction': 'Fremen', 'untilGameS': 6000}])
        self.assertEqual(rules[2], [])                                  # removal: the complete (empty) list
        self.assertEqual([u['baseRevision'] for u in sc.written[:3]], [0, 1, 2])
        self.assertEqual(sc.written[3]['baseRevision'], 2)              # forced, one behind the digest's revision 3
        self.assertTrue(all(u['match'] == 'm1' and 'observedGameS' in u for u in sc.written))
        reasons = [(e.edit.split()[0], e.reason) for e in sc.ledger.entries if e.edit != 'noop']
        self.assertEqual(reasons, [('rules', 'ok')] * 3 + [('rules', 'rule'), ('rules', 'game:stale'), ('rules', 'game:rule')])
        self.assertEqual(sc.builder.adv, {})                            # the adviser list ended empty
        self.assertEqual([i['src'] for i in sc.builder.rules_view()['items']], ['scn'])  # the scenario rule untouched
        self.assertEqual(sc.stats.accepted, 3)

    def test_an_empty_adviser_publishes_nothing(self):
        plan = [{'at': 100, 'force': True, 'changes': [{'op': 'remove', 'faction': 'Fremen'}]}]
        self.assertEqual(self.run_plan(plan, upto=600.0).written, [])
        plan = [{'at': 100, 'changes': [{'op': 'add', 'faction': 'Fremen', 'until': 5000}]}]
        self.assertEqual(self.run_plan(plan, Limits(heartbeat=120.0, rules_on=False), 600.0).written, [])

    def test_a_dry_run_applies_its_own_edits_to_the_table(self):
        sc = Sidecar('Atreides', providers.ScriptedProvider(self.PLAN[:1]), Limits(heartbeat=120.0))
        for f in ('Fremen', 'Harkonnen'):
            sc.on_row({'e': 'bthreat', 'f': f, 'g': 5.0, 'eta': 500.0})
        for g in range(10, 400, 30):
            sc.on_row({'e': 'strat', 'f': 'Atreides', 'g': float(g), 'post': 'hold', 'S': 1.0})
        self.assertEqual(sc.builder.adv, {'Fremen': 5000})

    def test_a_random_provider_only_offers_the_menu_the_guards_accept(self):
        d = rules_digest([rule_item(1, 'Harkonnen', None, 'scn'), rule_item(2, 'Fremen', 900)])
        ev = [Event('heartbeat', '', P2, 100.0)]
        seen = set()
        for seed in range(60):
            e = providers.RandomProvider(seed, p_noop=0, p_clear=0, p_rules=1.0).decide(d, ev)
            if e.op == OP_RULES:
                seen.update(c.op for c in e.changes)
                self.assertEqual(guards.Guards(LIM).check(e, 100.0, d, ev).reason, 'ok')
        self.assertEqual(seen, {CH_ADD, CH_CHANGE, CH_REMOVE})


if tg is not None:
    class CappedGoalTests(tg.GoalTransportTests):
        """The transport tests again, plus a smoke per hook section."""

        @classmethod
        def setUpClass(cls):
            cls.p = Probe.shared()
            cls.game = cls.p.frames['build_goals']['cx'].global_of('$Game')

        @classmethod
        def tearDownClass(cls):
            cls.p = cls.game = None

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
