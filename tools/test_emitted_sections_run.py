"""Engine contract tests for victory gating (`winend`) and elimination logging (`elim`).
AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import unittest

from campaign_probe import Obj, Probe


class WinEndRun(unittest.TestCase):
    """rules/winend.py: the `win` row at the first victory the game would have given (the match ends there, tools/match.ps1)."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.logs = []
        self.won = []

    def _run(self, section, regs, avail):
        p = self.p
        p.setup(section)
        by_name = {'Game.isVictoryAvailable': lambda g, r: avail, '$Type.enumConstructor': lambda e: 'Hegemony',
                   'logic.state.State.winPlayer': lambda *a: self.won.append(a)}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=regs[0]))
        p.regs.update(regs)
        self.assertEqual(p.run(0, {'ret'}), 'ret')
        return p

    def test_availability_reads_true_until_the_row_is_out_then_the_real_answer(self):
        st = Obj()
        p = self._run('build_win_avail', {0: Obj(state=st), 1: (0,)}, False)
        self.assertTrue(p.regs[p.frame['res']])  # blocked, no row yet: the engine's condition runs
        p.maps[p.map_ids['winend']][st] = Obj()
        p = self._run('build_win_avail', {0: Obj(state=st), 1: (0,)}, False)
        self.assertFalse(p.regs[p.frame['res']])
        p = self._run('build_win_avail', {0: Obj(state=st), 1: (0,)}, True)
        self.assertTrue(p.regs[p.frame['res']])

    def test_blocked_victory_logs_one_row_and_never_ends_the_game(self):
        st, win = Obj(), Obj(kind='Fremen')
        for _ in range(2):  # the engine's test fires on every update
            self._run('build_win_gated', {0: st, 1: win, 2: (0,)}, False)
        self.assertEqual([(r['e'], r['v'], r['f'], r['blk']) for r in self.p.logs], [('win', 'Hegemony', 'Fremen', 1)])
        self.assertEqual(self.won, [])

    def test_allowed_victory_logs_the_row_and_ends_the_game(self):
        st, win = Obj(), Obj(kind='Fremen')
        self._run('build_win_gated', {0: st, 1: win, 2: (0,)}, True)
        self.assertEqual([(r['v'], r['f'], r['blk']) for r in self.p.logs], [('Hegemony', 'Fremen', 0)])
        self.assertEqual(self.won, [(st, win, (0,))])

    def test_ungated_end_always_reaches_the_game(self):  # State.checkWin: Supremacy is not an availability test
        st, win = Obj(), Obj(kind='Corrino')
        self._run('build_win_plain', {0: st, 1: win, 2: (0,)}, False)
        self.assertEqual([(r['f'], r['blk']) for r in self.p.logs], [('Corrino', 0)])
        self.assertEqual(len(self.won), 1)


class ElimRun(unittest.TestCase):
    """rules/elim.py: the `elim` row at a faction's elimination and no result screen (it stops game time)."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.logs = []
        self.lost = []

    def _run(self, section, regs):
        p = self.p
        p.setup(section)
        by_name = {'$Type.enumConstructor': lambda e: 'Destroyed',
                   'logic.state.State.losePlayer__impl': lambda *a: self.lost.append(a)}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.regs.update(regs)
        self.assertEqual(p.run(0, {'ret'}), 'ret')

    def test_one_row_per_player_and_vanilla_always_runs(self):
        st, a, b = Obj(), Obj(kind='Atreides'), Obj(kind='Fremen')
        for pl in (a, a, b):
            self._run('build_lose_row', {0: st, 1: pl, 2: (0,), 3: None})
        self.assertEqual([(r['e'], r['f'], r['v']) for r in self.p.logs], [('elim', 'Atreides', 'Destroyed'), ('elim', 'Fremen', 'Destroyed')])
        self.assertEqual(len(self.lost), 3)  # vanilla's own early return for a player already out is not ours to repeat

    def test_outro_logs_and_opens_nothing(self):
        self._run('build_outro_skip', {0: Obj(), 1: Obj(kind='Harkonnen')})
        self.assertEqual([(r['e'], r['f']) for r in self.p.logs], [('outro', 'Harkonnen')])


if __name__ == '__main__':
    unittest.main()
