"""En-route strike (rules/strike.py) pass 1 run as emitted bytecode: which re-judged strikes command their army.

AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import unittest

from campaign_probe import Obj, Probe
from rules.thresholds import REGROUP, STRIKE_LEASH


class Moved(Exception):
    """The army got a Move (the stop path's _move_to reached its path-grid snap)."""


class StrikeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()
        frame = cls.p.frames['build_strike']
        cls.game = frame['cx'].global_of('$Game')
        fid = {name: f for f, name in cls.p.names.items()}
        cls.target_of = fid['ent.Entity.getFightingTarget']
        cls.grid = fid['ent.MobileEntity.get_pathGrid']
        cls.wormonly = frame['helpers']['wormonly']
        cls.threat, cls.cover = frame['threat'], frame['cover']

    @classmethod
    def tearDownClass(cls):
        # one build is ~1.1 GB: kept, every module's build stayed alive for the whole run (6-7 GB)
        cls.p = None

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.logs.clear()
        self.fac, enemy = Obj(kind='Fremen'), Obj(kind='Atreides')
        self.p.wars = {frozenset((self.fac, enemy))}
        self.army = Obj(posx=0, posy=0)
        self.fac['armies'] = Obj(array=[self.army])
        self.target = Obj(posx=60, posy=0, owner=enemy)
        self.order = Obj(units=[self.army], phase=REGROUP)
        # a strike started 5 s ago from (0, 0), refreshed 2 s ago
        t = 100.0
        for name, value in (('strk', t - 2), ('strt', self.target), ('strs', t - 5), ('stro', self.order),
                            ('strx', 0.0), ('stry', 0.0)):
            self.p.maps[self.p.map_ids[name]][self.army] = value

    def pass1(self, held):
        """One strike pass 1 at t 100 with the army knocked off its target (not fighting): 'fight' when it was sent
        at the target again, 'move' when it was stopped, None when it was left alone. held: aimod_wormonly's answer."""
        mil = Obj(controller=Obj(owner=self.fac, aiOrders=Obj(orders=[self.order])))
        p = self.p.setup('build_strike')
        p.regs.update({0: mil, 1: 1.0})
        p.maps[self.game] = Obj(inst=Obj(state=Obj(time=100.0, armies=[self.army, self.target])))

        def grid(army):
            raise Moved

        p.handlers = {self.wormonly: lambda army: held, self.target_of: lambda army: None, self.grid: grid,
                      self.threat: lambda *a: 0.0, self.cover: lambda *a: 0.0}
        try:
            return {'rdone': None, 'MakeEnum': 'fight'}[p.run(0, {'rdone'}, before_op='MakeEnum')]
        except Moved:
            return 'move'

    def test_a_strike_knocked_off_its_target_is_sent_at_it_again(self):
        self.assertEqual(self.pass1(held=False), 'fight')

    def test_a_worm_flee_is_not_undone_by_the_strike(self):
        # Fremen 2677: 4 flees to rock in 13 s, each followed by the strike's re-send onto the sand, eaten
        # (wormtest match 2026-12-15 19:56)
        self.assertIsNone(self.pass1(held=True))
        self.assertIn(self.army, self.p.maps[self.p.map_ids['strk']])  # still striking: re-judged next pass

    def test_a_leashed_strike_stops_its_army(self):
        self.army['posx'] = STRIKE_LEASH + 10
        self.assertEqual(self.pass1(held=False), 'move')
        self.assertNotIn(self.army, self.p.maps[self.p.map_ids['strk']])

    def test_a_leashed_strike_ends_without_stopping_a_worm_flee(self):
        self.army['posx'] = STRIKE_LEASH + 10
        self.assertIsNone(self.pass1(held=True))
        self.assertNotIn(self.army, self.p.maps[self.p.map_ids['strk']])
        self.assertEqual([(e.get('act'), e.get('why')) for e in self.p.logs if e.get('e') == 'strike'],
                         [('end', 'ran')])


if __name__ == '__main__':
    unittest.main()
