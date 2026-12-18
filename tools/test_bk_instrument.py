"""Logging-only instrumentation of the base-kill campaign (Plan B shadow log) and the razecheck metrics built on it.
Smoke only: the emitted sections run and write their rows; razecheck
reads old and new row shapes without crashing. No AI choice, tuning number or grader cutoff is pinned here.
AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import unittest

import razecheck as rc
from rules import bkstate as bks
from campaign_probe import Obj, Probe

BASE = {'id': 100.0, 'k': 'Arrakeen', 'o': 'Atreides', 'p': None, 'x': 1000.0, 'y': 1000.0}
DEAD = {'id': 5.0, 'k': 'F_Trooper', 'o': 'Fremen', 'p': None, 'x': 1010.0, 'y': 1010.0}


class Arr(list):
    def get(self, name):
        return self if name == 'array' else None


class InstrumentRowsRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.handlers = {}
        self.p.logs = []
        self.p.wars = set()

    def run_member(self, ph, da_drop=False):
        fac, ld = Obj(kind='Fremen'), Obj(kind='Atreides')
        armies = [Obj(posx=10, posy=0, owner=fac), Obj(posx=300, posy=0, owner=ld)]
        p = self.p.setup('_emit_member', fac=fac, ld=ld, be=Obj(life=500.0, posx=0, posy=0), dd=1000.0, dg=400.0,
                         mm_=1500.0, mn=600.0, pp=1600.0, pm=1600.0, ph=ph, t=100.0, zero=0.0, kpot=1.65, kkill=1.5,
                         st=Obj(armies=armies, time=100.0))
        p.regs[p.frame['c'].lo] = False  # a level-2 member (Built 36: level 1 skips the state rows)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.assertIn(p.run('act', {'bki_end'}), {'bki_end'})
        return p

    def test_state_and_go_pass_rows_run(self):
        p = self.run_member(ph=2)
        acts = [l.get('act') for l in p.logs if l.get('e') == 'bcamp']
        self.assertIn('state', acts)
        self.assertIn('bcp', acts)

    def test_member_posts_the_home_army_count_for_the_anvil(self):
        p = self.run_member(ph=1)
        self.assertTrue(p.maps[p.map_ids[bks.WIN_NL]], 'the anvil reads the leader home army count from this map')

    def test_reach_map_names_are_distinct(self):
        names = [bks.REACH, bks.REACH_T, bks.REACH_S, bks.WIN_NL, bks.WIN_OPEN]
        self.assertEqual(len(names), len(set(names)))

    def test_no_go_pass_row_outside_a_go(self):
        p = self.run_member(ph=1)
        self.assertNotIn('bcp', [l.get('act') for l in p.logs if l.get('e') == 'bcamp'])


def bc(g, act, f='Fremen', **kw):
    return {'e': 'bcamp', 'f': f, 'act': act, 'tgt': BASE, 'g': g, **kw}


OLD_ROWS = [bc(0, 'state', hp=100.0), bc(60, 'state', hp=99.0), bc(120, 'state', hp=97.0),
            {'e': 'odead', 'f': 'Fremen', 'a': DEAD, 'tgt': BASE, 'g': 70}]
NEW_ROWS = OLD_ROWS + [bc(g, 'bcp', life=1000 - g, lifemax=1000, n80=2, D=100, Dg=40, Da=60) for g in range(100, 160, 5)] + [
    {'e': 'window', 'f': 'Fremen', 'w': 'open', 'tgt': BASE, 't0': 100, 'dur': 60, 'Da': 1, 'med': 9, 'g': 160},
    {'e': 'window', 'f': 'Fremen', 'w': 'close', 'tgt': BASE, 't0': 100, 'dur': 90, 'Da': 9, 'med': 9, 'g': 190},
    {'e': 'window', 'f': 'Smugglers', 'w': 'open', 'tgt': BASE, 't0': 300, 'dur': 60, 'Da': 1, 'med': 9, 'g': 360}]


class RazecheckMetrics(unittest.TestCase):
    def test_metrics_read_old_and_new_rows_without_crashing(self):
        for name, events in (('no rows', []), ('old rows', OLD_ROWS), ('new rows', NEW_ROWS),
                             ('new rows reversed', NEW_ROWS[::-1]), ('bare bcp row', [{'e': 'bcamp', 'act': 'bcp'}]),
                             ('bare window row', [{'e': 'window'}])):
            with self.subTest(name):
                out = rc.metrics(events)
                self.assertEqual(len(out), 3)
                self.assertTrue(all(isinstance(n, str) and isinstance(t, str) for n, t in out))

    def test_old_archive_reports_no_data_for_the_new_rows(self):
        out = dict(rc.metrics(OLD_ROWS))
        self.assertTrue(out['Siege rate'].startswith('no-data'))
        self.assertTrue(out['Strike windows'].startswith('no-data'))

    def test_new_rows_give_numbers(self):
        out = dict(rc.metrics(NEW_ROWS))
        self.assertIn('%/min', out['Siege rate'])
        self.assertIn('windows', out['Strike windows'])


if __name__ == '__main__':
    unittest.main()
