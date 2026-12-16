"""Smoke checks for goal expiry / revalidation tooling (breakage only; README "What offline tests may check")."""
import json
import tempfile
import unittest
from pathlib import Path

import goalfeed
import logfeedback
from steer.guards import Guards
from steer.model import Edit, Event, Expect, Limits, P2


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


if __name__ == '__main__':
    unittest.main()
