"""Engine contract tests for roleplay ban tables, victory gating (`winend`), and elimination logging (`elim`).
AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import copy
import unittest

from campaign_probe import Obj, Probe


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


class RoleplayBanTable(unittest.TestCase):
    """The roleplay table (rules/roleplay.py `rptab`) over the worm build's fixture policy (campaign_probe.ROLEPLAY_CONFIG:
    Ecaz may not declare on Vernius before game second 2400, nor on Corrino at all): `aimod_rpon` seeds and sweeps it,
    `aimod_rpban` reads it, `aimod_rpadv` replaces a faction's adviser entries. The default build holds an empty table
    (test_scenario_config)."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.worm()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def setUp(self):
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs = []
        self.ecaz, self.vernius, self.corrino, self.atreides = (Obj(kind=k) for k in ('Ecaz', 'Vernius', 'Corrino', 'Atreides'))
        self.facs = [self.ecaz, self.vernius, self.corrino, self.atreides]

    def game(self, now):
        self.p.maps[self.p.frames['build_roleplay_ban']['cx'].global_of('$Game')] = \
            Obj(inst=Obj(state=Obj(time=now, factions=Obj(array=self.facs))))

    def rpon(self, fac, now):
        child = copy.copy(self.p).setup('build_roleplay_on')
        child.maps, child.logs, child.handlers = self.p.maps, self.p.logs, {}
        self.game(now)
        child.regs[0] = fac
        self.assertEqual(child.run(0, {'end'}), 'end')

    def ban(self, fac, victim, now):
        p = self.p.setup('build_roleplay_ban')
        self.game(now)
        p.handlers = {p.frame['helpers']['rpon']: lambda f: self.rpon(f, now)}
        p.regs[0], p.regs[1] = fac, victim
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p.regs[p.frame['res']]

    def adv(self, fac, items, now):
        p = self.p.setup('build_roleplay_adv')
        self.game(now)
        fid = {name: f for f, name in p.names.items()}

        def typeof(v):
            return 0 if v is None else 3 if isinstance(v, bool) else 1 if isinstance(v, (int, float)) and float(v).is_integer() \
                else 2 if isinstance(v, (int, float)) else 4 if isinstance(v, dict) else 6
        natives = {'hl.types.ArrayDyn.get_length': len, 'hl.types.ArrayDyn.getDyn': lambda arr, i: arr[i],
                   '$Type.typeof': typeof, '$Reflect.fields': lambda o: list(o) if isinstance(o, dict) else []}
        p.handlers = {fid[n]: fn for n, fn in natives.items()}
        p.handlers[p.frame['helpers']['rpon']] = lambda f: self.rpon(f, now)
        p.regs[0], p.regs[1] = fac, items
        self.assertEqual(p.run(0, {'end'}, limit=200000), 'end')
        return p.regs[p.frame['res']]

    def rows(self, kind):
        return [{k: v for k, v in r.items() if k != 'e'} for r in self.p.logs if r.get('e') == kind]

    def test_seeded_scenario_ban_works_as_before(self):
        self.rpon(self.ecaz, 0.0)
        self.assertEqual(self.rows('rpon'), [
            {'f': 'Ecaz', 'to': 'Vernius', 'until': 2400, 'rule': 0, 'src': 'scn'},
            {'f': 'Ecaz', 'to': 'Corrino', 'until': None, 'rule': 1, 'src': 'scn'}])
        self.assertTrue(self.ban(self.ecaz, self.vernius, 0.0))
        self.assertTrue(self.ban(self.ecaz, self.vernius, 2399.0))
        self.assertTrue(self.ban(self.ecaz, self.corrino, 99999.0))  # a rule without until lasts the match
        self.assertFalse(self.ban(self.ecaz, self.vernius, 2400.0))
        self.assertFalse(self.ban(self.ecaz, self.vernius, 9000.0))

    def test_a_lapsed_entry_logs_one_rpoff(self):
        self.rpon(self.ecaz, 0.0)
        self.rpon(self.ecaz, 2399.0)
        self.assertEqual(self.rows('rpoff'), [])
        self.rpon(self.ecaz, 2400.0)
        self.rpon(self.ecaz, 2430.0)
        self.assertEqual(self.rows('rpoff'), [{'f': 'Ecaz', 'to': 'Vernius', 'src': 'scn', 'why': 'expired'}])
        self.assertEqual(len(self.rows('rpon')), 2)  # seeded once

    def test_early_order_lookup_enforces_the_policy_before_the_first_pair_tick(self):
        self.assertTrue(self.ban(self.ecaz, self.vernius, 10.0))
        self.rpon(self.ecaz, 11.0)
        self.assertEqual(len(self.rows('rpon')), 2)
        self.assertFalse(self.ban(self.ecaz, self.atreides, 10.0))
        self.assertFalse(self.ban(self.vernius, self.ecaz, 10.0))  # the ban is directed
        self.assertFalse(self.ban(None, self.vernius, 10.0))

    def test_a_null_victim_asks_for_any_active_ban(self):
        self.rpon(self.ecaz, 0.0)
        self.assertTrue(self.ban(self.ecaz, None, 10.0))
        self.assertTrue(self.ban(self.ecaz, None, 9000.0))  # the Corrino rule still holds
        self.assertFalse(self.ban(self.vernius, None, 10.0))

    def test_adviser_list_adds_changes_and_removes(self):
        a, e = self.atreides, self.ecaz
        self.assertIsNone(self.adv(a, [Obj(kind='forbidDeclaration', faction='Ecaz')], 10.0))
        self.assertEqual(self.rows('rpon'), [{'f': 'Atreides', 'to': 'Ecaz', 'until': None, 'rule': -1, 'src': 'adv'}])
        self.assertTrue(self.ban(a, e, 5000.0))
        self.assertIsNone(self.adv(a, [Obj(kind='forbidDeclaration', faction='Ecaz')], 20.0))  # unchanged: untouched, unlogged
        self.assertEqual(len(self.rows('rpon')), 1)
        self.assertEqual(self.rows('rpoff'), [])
        self.assertIsNone(self.adv(a, [Obj(kind='forbidDeclaration', faction='Ecaz', untilGameS=500)], 30.0))  # a new expiry
        self.assertEqual(self.rows('rpoff'), [{'f': 'Atreides', 'to': 'Ecaz', 'src': 'adv', 'why': 'replaced'}])
        self.assertEqual(self.rows('rpon')[-1], {'f': 'Atreides', 'to': 'Ecaz', 'until': 500, 'rule': -1, 'src': 'adv'})
        self.assertTrue(self.ban(a, e, 499.0))
        self.assertFalse(self.ban(a, e, 500.0))
        self.assertIsNone(self.adv(a, [Obj(kind='forbidDeclaration', faction='Corrino'), Obj(kind='forbidDeclaration', faction='Vernius')], 40.0))  # Ecaz goes, two come
        self.assertEqual(self.rows('rpoff')[-1], {'f': 'Atreides', 'to': 'Ecaz', 'src': 'adv', 'why': 'removed'})
        self.assertTrue(self.ban(a, self.corrino, 41.0) and self.ban(a, self.vernius, 41.0))
        self.assertFalse(self.ban(a, e, 41.0))
        self.assertIsNone(self.adv(a, None, 50.0))  # a null list is the empty list
        self.assertFalse(self.ban(a, None, 51.0))

    def test_a_lapsed_adviser_entry_is_not_logged_off_twice(self):
        a = self.atreides
        self.assertIsNone(self.adv(a, [Obj(kind='forbidDeclaration', faction='Ecaz', untilGameS=100)], 10.0))
        self.rpon(a, 100.0)
        self.assertIsNone(self.adv(a, [], 110.0))
        self.assertEqual(self.rows('rpoff'), [{'f': 'Atreides', 'to': 'Ecaz', 'src': 'adv', 'why': 'expired'}])

    def test_adviser_entries_leave_the_scenario_ban_alone(self):
        self.assertIsNone(self.adv(self.ecaz, [Obj(kind='forbidDeclaration', faction='Atreides')], 10.0))
        self.assertTrue(self.ban(self.ecaz, self.vernius, 10.0))  # the seeded entries stayed
        self.assertTrue(self.ban(self.ecaz, self.atreides, 10.0))
        self.assertIsNone(self.adv(self.ecaz, [], 20.0))
        self.assertTrue(self.ban(self.ecaz, self.corrino, 20.0))
        self.assertFalse(self.ban(self.ecaz, self.atreides, 20.0))

    def test_an_adviser_cannot_touch_a_scenario_victim(self):
        for item in (Obj(kind='forbidDeclaration', faction='Vernius', untilGameS=100), Obj(kind='forbidDeclaration', faction='Corrino')):
            with self.subTest(item=item):
                self.assertEqual(self.adv(self.ecaz, [Obj(kind='forbidDeclaration', faction='Atreides'), item], 10.0), 'scoped')
                self.assertFalse(self.ban(self.ecaz, self.atreides, 10.0))  # refused whole
                self.assertTrue(self.ban(self.ecaz, self.vernius, 2000.0))  # not shortened to the adviser's 100
                self.assertFalse(self.ban(self.ecaz, self.vernius, 2400.0))

    def test_an_invalid_list_is_refused_whole(self):
        a = self.atreides
        bad = [[Obj(kind='forbidDeclaration', faction='Atreides')], [Obj(kind='forbidDeclaration', faction='Nobody')], [Obj(kind='forbidDeclaration', faction=5)], [Obj(kind='x', faction='Ecaz')], [Obj(kind=5, faction='Ecaz')], [Obj(faction='Ecaz')],
               [Obj(kind='forbidDeclaration', faction='Ecaz', extra=1)],
               [Obj(kind='forbidDeclaration', faction='Ecaz', untilGameS=0)], [Obj(kind='forbidDeclaration', faction='Ecaz', untilGameS='5')], [7],
               [Obj(kind='forbidDeclaration', faction='Ecaz'), Obj(kind='forbidDeclaration', faction='Ecaz', untilGameS=9)],
               [Obj(kind='forbidDeclaration', faction=k) for k in ('Ecaz', 'Vernius', 'Corrino', 'Nobody', 'Atreides')]]
        for items in bad:
            with self.subTest(items=items):
                self.assertEqual(self.adv(a, [Obj(kind='forbidDeclaration', faction='Vernius')] + items, 10.0), 'rule')
                self.assertFalse(self.ban(a, None, 10.0))  # not even the valid first element
        self.assertEqual(self.rows('rpon'), [])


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
