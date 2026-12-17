"""The goal writer (tools/goalfeed.py): atomic replacement, mtimes the game can tell apart, revisions per faction."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import goalfeed
from goalspec import GOAL, MAX_RULES, RULE, UPDATE


class GoalFeedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def updates(self):
        return json.loads((self.work / 'goals.json').read_text(encoding='utf-8'))['updates']

    def run_cli(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            goalfeed.main(list(argv), work=self.work)
        return json.loads(out.getvalue())

    def test_revisions_count_up_per_faction_and_the_file_keeps_each_latest(self):
        revs = [self.run_cli('set', 'Harkonnen', '1304')['revision'],
                self.run_cli('set', 'Fremen', '1310', '--priority', 'high')['revision'],
                self.run_cli('clear', 'Harkonnen')['revision']]
        self.assertEqual(revs, [1, 1, 2])
        self.assertEqual([(u['faction'], u['revision'], u['op']) for u in self.updates()],
                         [('Fremen', 1, 'set'), ('Harkonnen', 2, 'clear')])

    def test_the_counter_survives_a_lost_goal_file(self):
        self.run_cli('set', 'Harkonnen', '1304')
        (self.work / 'goals.json').unlink()
        self.assertEqual(self.run_cli('set', 'Harkonnen', '1304')['revision'], 2)

    def test_set_writes_the_contract(self):
        u = self.run_cli('set', 'Harkonnen', '1304', '--priority', 'high', '--expires', '1090', '--match', 'tok-1')
        self.assertEqual(u, {'v': 2, 'faction': 'Harkonnen', 'revision': 1, 'op': 'set', 'expiresGameS': 1090,
                             'match': 'tok-1', 'goal': {'kind': 'capture', 'targetId': 1304, 'priority': 'high'}})
        self.assertLessEqual(set(u), set(UPDATE))
        self.assertLessEqual(set(u['goal']), set(GOAL))
        self.assertEqual(self.updates(), [u])

    def test_rules_and_capture_updates_keep_separate_slots_and_share_the_counter(self):
        a = self.run_cli('set', 'Harkonnen', '1304')
        with self.assertRaises(ValueError):
            self.run_cli('rules', 'Harkonnen', '--ban', 'Fremen:nan')
        self.assertEqual(self.updates(), [a])
        b = self.run_cli('rules', 'Harkonnen', '--ban', 'Fremen:900', '--ban', 'Atreides', '--observed', '12.5', '--match', 'tok-1')
        c = self.run_cli('set', 'Fremen', '1310')
        d = self.run_cli('rules', 'Harkonnen', '--base', '2')  # an empty list: all adviser bans removed
        self.assertEqual([a['revision'], b['revision'], c['revision'], d['revision']], [1, 2, 1, 3])
        self.assertEqual(b, {'v': 2, 'faction': 'Harkonnen', 'revision': 2, 'op': 'rules', 'baseRevision': 0,
                             'expiresGameS': goalfeed.EXPIRES, 'observedGameS': 12.5, 'match': 'tok-1',
                             'rules': [{'kind': 'forbidDeclaration', 'faction': 'Fremen', 'untilGameS': 900.0},
                                       {'kind': 'forbidDeclaration', 'faction': 'Atreides', 'untilGameS': None}]})
        self.assertLessEqual(set(b), set(UPDATE))
        self.assertTrue(all(set(r) <= set(RULE) for r in b['rules']))
        self.assertEqual([(u['faction'], u['revision'], u['op']) for u in self.updates()],
                         [('Harkonnen', 1, 'set'), ('Fremen', 1, 'set'), ('Harkonnen', 3, 'rules')])
        self.run_cli('clear', 'Harkonnen')  # replaces only the goal slot
        self.assertEqual(sorted((u['faction'], u['op']) for u in self.updates()),
                         [('Fremen', 'set'), ('Harkonnen', 'clear'), ('Harkonnen', 'rules')])

    def test_rules_update_refuses_a_malformed_list_and_a_legacy_state_file_is_read(self):
        good = {'kind': 'forbidDeclaration', 'faction': 'Fremen', 'untilGameS': None}
        for rules, base in (([{**good, 'kind': 'x'}], 0), ([{**good, 'untilGameS': 0}], 0), ([{**good, 'extra': 1}], 0),
                            ([good] * (MAX_RULES + 1), 0), ('x', 0), ([good], -1), ([good], True), ([5], 0)):
            with self.subTest(rules=rules, base=base), self.assertRaises(ValueError):
                goalfeed.rules_update('Harkonnen', rules, base, 10.0)
        self.assertNotIn('observedGameS', goalfeed.rules_update('Harkonnen', [], 0, None))
        legacy = {'revisions': {'Harkonnen': 1}, 'updates': {'Harkonnen': {'v': 1, 'faction': 'Harkonnen', 'revision': 1,
                                                                            'op': 'set'}}}
        (self.work / 'goals.state.json').write_text(json.dumps(legacy), encoding='utf-8')
        self.run_cli('set', 'Harkonnen', '1304')
        self.assertEqual([u['revision'] for u in self.updates()], [2])  # the old entry was the goal slot's, replaced

    def test_writes_within_one_second_get_distinct_whole_second_mtimes(self):
        stamps = []
        for target in ('1304', '1305', '1306'):  # the same size each time: only the mtime tells them apart
            self.run_cli('set', 'Harkonnen', target)
            stamps.append((self.work / 'goals.json').stat().st_mtime)
        self.assertEqual(stamps, sorted(set(stamps)))
        self.assertTrue(all(s == int(s) for s in stamps))
        self.assertEqual(sorted(os.listdir(self.work)), ['goals.json', 'goals.lock', 'goals.state.json'])  # no temp file left

    def test_a_replace_refused_while_the_game_reads_is_retried(self):
        self.run_cli('set', 'Harkonnen', '1304')
        real, refusals = os.replace, [PermissionError('in use')] * 2

        def replace(src, dst):
            if refusals and Path(dst).name == 'goals.json':
                raise refusals.pop()
            return real(src, dst)

        with patch('goalfeed.os.replace', replace), patch('goalfeed.time.sleep'):
            self.run_cli('set', 'Harkonnen', '1305')
        self.assertEqual(self.updates()[0]['goal']['targetId'], 1305)

    def test_a_failed_write_leaves_the_old_file_whole(self):
        self.run_cli('set', 'Harkonnen', '1304')
        before = (self.work / 'goals.json').read_bytes()

        def replace(src, dst):
            raise PermissionError('in use')

        with patch('goalfeed.os.replace', replace), patch('goalfeed.time.sleep'):
            with self.assertRaises(PermissionError):
                goalfeed.publish(goalfeed.set_update('Harkonnen', 1305), self.work)
        self.assertEqual((self.work / 'goals.json').read_bytes(), before)
        self.assertEqual(sorted(os.listdir(self.work)), ['goals.json', 'goals.lock', 'goals.state.json'])

    def test_play_writes_each_update_at_its_real_time_offset(self):
        now, slept, written = [100.0], [], []

        def sleep(s):
            slept.append(round(s, 3))
            now[0] += s

        script = [{'at_real_s': 5, 'update': {'faction': 'Fremen', 'op': 'clear'}},
                  {'at_real_s': 0, 'update': {'faction': 'Harkonnen', 'op': 'attack'}},
                  {'at_real_s': 5, 'update': {'faction': 'Harkonnen', 'op': 'clear', 'revision': 1}}]
        goalfeed.play(script, self.work, clock=lambda: now[0], sleep=sleep, out=written.append)
        self.assertEqual(slept, [5.0])
        self.assertEqual([(u['faction'], u['revision'], u['op']) for u in map(json.loads, written)],
                         [('Harkonnen', 1, 'attack'), ('Fremen', 1, 'clear'), ('Harkonnen', 1, 'clear')])
        self.assertEqual(self.run_cli('clear', 'Harkonnen')['revision'], 2)

    def test_play_rejects_a_malformed_script_before_writing(self):
        for script in ([{'at_real_s': -1, 'update': {}}], [{'update': {'faction': 'Fremen'}}], ['x']):
            with self.subTest(script=script), self.assertRaises(ValueError):
                goalfeed.play(script, self.work, sleep=self.fail)
        self.assertFalse((self.work / 'goals.json').exists())


if __name__ == '__main__':
    unittest.main()
