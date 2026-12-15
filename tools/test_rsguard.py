"""Resupply guard (rules/rsguard.py) run as emitted bytecode: which walks it turns around.

AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import unittest

from campaign_probe import Obj, Probe

RESUPPLY = 4


class ResupplyGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()
        cls.game = cls.p.frames['build_rsguard']['cx'].global_of('$Game')
        fid = {name: f for f, name in cls.p.names.items()}
        cls.hostile = fid['ent.Army.isInHostileZone']

    @classmethod
    def tearDownClass(cls):
        # one build is ~1.1 GB: kept, every module's build stayed alive for the whole run (6-7 GB)
        cls.p = None

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.logs.clear()
        self.village = Obj(posx=0, posy=0)
        self.home = Obj(posx=500, posy=0)
        self.army = Obj(posx=15, posy=0)

    def tick(self, t, order):
        """One rsguard pass at game time t with `order` as the faction's only order; True when it turned a walk
        around (reached the structure search after every check passed)."""
        fac = Obj(kind='Harkonnen', structures=Obj(array=[self.home]))
        mil = Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=[order])))
        p = self.p.setup('build_rsguard')
        p.regs.update({0: mil, 1: 1.0})
        p.maps[self.game] = Obj(inst=Obj(state=Obj(time=t)))
        p.handlers = {self.hostile: lambda army: True}
        return p.run(0, {'end', 'sd'}) == 'sd'

    def order(self):
        return Obj(type=RESUPPLY, targetType=1, target=self.village, units=[self.army])

    def test_a_walk_away_from_its_best_is_turned_around(self):
        walk = self.order()
        self.assertFalse(self.tick(100.0, walk))
        self.army['posx'] = 83
        self.assertTrue(self.tick(130.0, walk))

    def test_a_new_order_to_the_same_target_starts_its_best_over(self):
        # Harkonnen 1865 refilled at Aeg-Al'sud (best 15), was walked off, and vanilla's next Resupply there was
        # stopped 10 s in (match 2026-12-15 18:16)
        self.assertFalse(self.tick(100.0, self.order()))
        self.army['posx'] = 83
        fresh = self.order()
        self.assertFalse(self.tick(130.0, fresh))
        self.assertFalse(self.tick(152.0, fresh))  # its own best is 83 now: not farther yet
        self.army['posx'] = 130
        self.assertTrue(self.tick(174.0, fresh))  # RSG_T past that best and RSG_GROW farther


if __name__ == '__main__':
    unittest.main()
