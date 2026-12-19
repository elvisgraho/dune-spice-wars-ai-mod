"""Smoke checks for goal expiry / revalidation tooling (breakage only; README "What offline tests may check")."""
import json
import tempfile
import unittest
from pathlib import Path

import goalfeed
import logfeedback
from steer.guards import Guards
from steer.model import Edit, Event, Expect, Limits, P2
from steer.sidecar import Sidecar


class GoalStaleSmoke(unittest.TestCase):
    def test_a_damaged_goal_file_does_not_stop_a_write(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            goalfeed.publish(goalfeed.set_update('Fremen', 11), work)
            (work / 'goals.json').write_text('{"updates": [', encoding='utf-8')
            goalfeed.publish(goalfeed.set_update('Harkonnen', 12), work)
            ups = json.loads((work / 'goals.json').read_text(encoding='utf-8'))['updates']
            self.assertEqual([u['faction'] for u in ups], ['Fremen', 'Harkonnen'])

    def test_a_kind_without_an_executor_is_refused(self):
        with self.assertRaises(ValueError):
            goalfeed.set_update('Fremen', 5, kind='recover')
        with self.assertRaises(ValueError):
            goalfeed.set_update('Fremen', None)

    def test_a_target_gone_after_the_call_is_rejected(self):
        g = Guards(Limits())
        digest = {'g': 100, 'targets': [{'id': 7}], 'goal': {'active': False, 'progressing': False, 'tgt': None}}
        edit = Edit('set', target_id=7, trigger='heartbeat', expect=Expect('structs', 'up', 1, 100 + 300))
        v = g.check(edit, 130, digest, [Event('heartbeat', '', P2, 130.0)], fresh_targets=set())
        self.assertEqual(v.reason, 'target')

    def test_goal_outcomes_reads_the_end(self):
        rows = [{'e': 'gack', 'f': 'Fremen', 'rev': 1, 'status': 'accepted', 'kind': 'capture', 'tgt': 7, 'exp': 500, 'g': 10},
                {'e': 'gfx', 'f': 'Fremen', 'rev': 1, 'st': 'boost', 'tgt': 7, 'g': 20},
                {'e': 'gfx', 'f': 'Fremen', 'rev': 1, 'st': 'expired', 'tgt': 7, 'g': 600}]
        out = logfeedback.goal_outcomes(rows)
        self.assertEqual(out[0]['outcome'], 'expired')

    def test_capture_verdict_survives_a_later_loss_and_unrelated_rules_edits(self):
        events = [row('gack', 1, rev=1, op='set', status='accepted', kind='capture', tgt=972),
                  row('gfx', 2, rev=1, st='holdend', tgt=972),
                  row('gack', 3, rev=2, op='rules', status='accepted'),
                  row('gfx', 4, rev=1, st='done', tgt=972),
                  row('ascore', 5, tgt=dict(VIL, o='Fremen'))]
        self.assertEqual([x['outcome'] for x in logfeedback.goal_outcomes(events)], ['done'])


F = 'Smugglers'
VIL = {'id': 972, 'k': 'Village', 'o': None, 'p': 'Tabbu'}


def row(e, g, **kw):
    return {'e': e, 'f': F, 'g': g, **kw}


class NoCalls:
    makes_calls, name = False, 'nocalls'


class Replier:
    """A provider that answers `set 972` and, while 'thinking', lets the game capture the village."""
    makes_calls, name = True, 'replier'

    def __init__(self, during):
        self.during = during

    def decide(self, digest, events):
        self.during()
        return Edit('set', target_id=972, trigger=events[0].kind, expect=Expect('structs', 'up', 1, digest['g'] + 300))


class SteerLifecycle(unittest.TestCase):
    def sidecar(self, provider=None, **kw):
        return Sidecar(F, provider or NoCalls(), Limits(), **kw)

    def test_a_phase_row_moves_the_mission_to_the_phase_it_entered(self):
        sc = self.sidecar()
        sc.on_row(row('order', 30.0, oid=4540, type='Military', act='ArmySiege', n=2, tgt=VIL))
        sc.on_row(row('phase', 38.1, oid=4540, type='Military', ph=4, to=5, tgt=VIL))
        self.assertEqual(sc.builder.build({'left': 2, 'locked': []}, [])['missions'][0]['ph'], 5)

    def test_a_captured_village_leaves_the_candidates_and_the_events_agree(self):
        sc = self.sidecar()
        sc.on_row(row('ascore', 25.0, s=178.0, tgt=VIL))
        self.assertEqual([t['id'] for t in sc.builder.targets()], [972])
        sc.on_row(row('end', 65.6, oid=1, why='Success', tgt=dict(VIL, o=F)))
        sc.on_row(row('snap', 90.0, sol=1.0))
        self.assertEqual(sc.builder.targets(), [])
        sc.on_row(row('ascore', 100.0, s=178.0, tgt=dict(VIL, o='Fremen')))   # another faction holds it: still a target
        self.assertEqual([(t['id'], t['o']) for t in sc.builder.targets()], [(972, 'Fremen')])
        self.assertEqual(sc.stats.events['taken'], 1)   # the neutral village became theirs, reported once
        self.assertEqual(sc.stats.events['lost'], 1)

    def test_a_reply_that_lands_after_the_capture_is_rejected_and_spends_nothing(self):
        sc = self.sidecar(publish=lambda u: {'revision': 1})
        sc.drain = lambda: sc.on_row(row('end', 59.0, oid=1, why='Success', tgt=dict(VIL, o=F)))
        sc.provider = Replier(sc.drain)
        sc.on_row(row('dstat', 200.0, st0='Peace', st1='War', to='Fremen'))
        sc.on_row(row('ascore', 290.0, s=178.0, tgt=VIL))
        sc.on_row(row('snap', 300.0, structs=2.0))
        self.assertEqual(sc.stats.calls, 1)
        self.assertEqual(sc.guards.rejects.get('target'), 1)
        self.assertEqual(sc.written, [])
        self.assertEqual(sc.guards.accepted, [])

    def test_a_goal_the_game_refused_gives_its_budget_back(self):
        sc = self.sidecar(publish=lambda u: {'revision': 7})
        sc.provider = Replier(lambda: None)
        sc.on_row({'e': 'gsess', 'g': 0.0, 'tok': 'tok-1'})
        sc.on_row(row('dstat', 200.0, st0='Peace', st1='War', to='Fremen'))
        sc.on_row(row('ascore', 290.0, s=178.0, tgt=VIL))
        sc.on_row(row('snap', 300.0, structs=2.0))
        self.assertEqual(len(sc.guards.accepted), 1)
        sc.on_row(row('gack', 310.0, rev=7, status='rejected', why='stale', tok='tok-1'))
        self.assertEqual(sc.guards.accepted, [])
        self.assertEqual(sc.guards.last_set, {})

    def goal(self, sc, exp=100):
        sc.on_row(row('gack', 10.0, rev=3, status='accepted', kind='capture', tgt=972, exp=exp))

    def test_a_clock_crossing_ends_the_goal_with_exactly_one_event(self):
        sc = self.sidecar()
        self.goal(sc)
        sc.on_row({'e': 'snap', 'f': 'Fremen', 'g': 150.0})     # another faction's row carries the clock past exp
        self.assertEqual(sc.stats.events['goal_expired'], 1)
        sc.on_row(row('gfx', 151.0, rev=3, st='expired', tgt=972))   # the game's own report of the same end
        sc.on_row(row('snap', 160.0, sol=1.0))
        self.assertEqual(sc.stats.events['goal_expired'], 1)

    def test_the_game_report_first_and_the_crossing_second_is_also_one_event(self):
        sc = self.sidecar()
        self.goal(sc)
        sc.on_row(row('gfx', 101.0, rev=3, st='expired', tgt=972))
        sc.on_row(row('snap', 150.0, sol=1.0))
        self.assertEqual(sc.stats.events['goal_expired'], 1)

    def test_a_new_revision_gets_its_own_terminal_event(self):
        sc = self.sidecar()
        self.goal(sc)
        sc.on_row({'e': 'snap', 'f': 'Fremen', 'g': 150.0})
        sc.on_row(row('gack', 151.0, rev=4, status='accepted', kind='capture', tgt=972, exp=200))
        sc.on_row({'e': 'snap', 'f': 'Fremen', 'g': 250.0})
        self.assertEqual(sc.stats.events['goal_expired'], 2)


if __name__ == '__main__':
    unittest.main()
