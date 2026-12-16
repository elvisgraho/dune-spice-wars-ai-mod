"""razecheck is a log grader. Offline we only check that it reads every row format it is fed without crashing.
Its pass/fail cutoffs are tuning, judged by live matches, not pinned here."""
import unittest

import razecheck as rc

BASE = {'id': 100.0, 'k': 'Arrakeen', 'o': 'Atreides', 'p': None, 'x': 1000.0, 'y': 1000.0}
VILLAGE = {'id': 707.0, 'k': 'Village', 'o': 'Atreides', 'p': 'Eydalus', 'x': 1000.0, 'y': 1200.0}
ARMY = {'id': 1.0, 'k': 'F_Trooper', 'o': 'Fremen', 'p': None, 'x': 1000.0, 'y': 1100.0}
ENEMY = {'id': 9.0, 'k': 'A_Trooper', 'o': 'Atreides', 'p': None, 'x': 1000.0, 'y': 1050.0}


def bcamp(g, act, tgt=BASE, **kw):
    return {'e': 'bcamp', 'f': 'Fremen', 'act': act, 'tgt': tgt, 'g': g, **kw}


def cmd(g, kind, tgt=None, **kw):
    e = {'e': 'dact', 'a': ARMY, 'k': kind, 'src': 'bkcamp.build_bk_campaign', 'f': 'Fremen', 'g': g, **kw}
    if tgt is not None:
        e['tgt'] = tgt
    return e


EVERY_ROW_KIND = [
    bcamp(0, 'state', hp=100.0), bcamp(60, 'direct', hp=99.0), bcamp(100, 'field', ENEMY, pw=1.0, ratio=20.0),
    bcamp(110, 'fdrop', ENEMY, why='dead', ratio=25.0), bcamp(120, 'latch', d=90.0, army=ARMY),
    bcamp(130, 'farstage'), bcamp(131, 'muster'), bcamp(140, 'turocc', VILLAGE, r='Success'),
    bcamp(150, 'turret', VILLAGE), bcamp(160, 'phase', **{'from': 2, 'to': 3}),
    cmd(100, 'ArmyFight', ENEMY), cmd(101, 'ArmySiege', BASE), cmd(102, 'Move', requestedX=1000.0, requestedY=1010.0),
    {'e': 'opcast', 'f': 'Fremen', 'op': 'MDefenseSabotage', 'why': 'basekill', 's': BASE, 'g': 205},
    {'e': 'end', 'f': 'Fremen', 'type': 'Military', 'sa': 'Annex', 'tgt': VILLAGE, 'why': 'Success', 'g': 150},
    {'e': 'trap', 'src': 'micro', 'err': 'x', 'g': 101},
]


class GraderReadsLogRows(unittest.TestCase):
    def test_grader_returns_a_known_verdict_for_every_row_format_without_crashing(self):
        for name, events in (('no rows', []), ('every row kind', EVERY_ROW_KIND),
                             ('rows in reverse order', EVERY_ROW_KIND[::-1])):
            with self.subTest(name):
                rows = rc.grade(events)
                self.assertTrue(rows)
                for r in rows:
                    self.assertIn(r['verdict'], ('pass', 'fail', 'no-data'))
                    self.assertIsInstance(r['check'], str)


if __name__ == '__main__':
    unittest.main()
