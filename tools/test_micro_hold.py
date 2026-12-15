"""Vanilla fight micro's our-hold (rules/micro.py) run as emitted bytecode: which micro commands reach an army.

AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import unittest

from campaign_probe import Obj, Probe
from rules.micro import OUR_HOLD_T


class MicroHoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()
        frame = cls.p.frames['_our_hold']  # the last of the three sites (Flee); all three wrappers are alike
        cls.game = frame['cx'].global_of('$Game')
        cls.orig, cls.wormonly = frame['orig'], frame['helpers']['wormonly']

    @classmethod
    def tearDownClass(cls):
        # one build is ~1.1 GB: kept, every module's build stayed alive for the whole run (6-7 GB)
        cls.p = None

    def sent(self, held, moved_ago=None):
        """Vanilla micro commands an army at t 100: True when the command reached it. held: aimod_wormonly's answer;
        moved_ago: s since one of our rules moved it (None: never)."""
        p = self.p.setup('_our_hold')
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[self.game] = Obj(inst=Obj(state=Obj(time=100.0)))
        army = Obj(owner=Obj(kind='Harkonnen'))
        if moved_ago is not None:
            p.maps[p.map_ids['ourmv']][army] = 100.0 - moved_ago
        p.regs.update({0: army, 1: 'ArmyFight', 2: Obj(), 3: Obj()})
        got = []
        p.handlers = {self.wormonly: lambda a: held, self.orig: lambda *a: got.append(a)}
        p.run(0, {'ret'})
        return bool(got)

    def test_micro_commands_an_army_no_rule_holds(self):
        self.assertTrue(self.sent(held=False))
        self.assertTrue(self.sent(held=False, moved_ago=OUR_HOLD_T + 1))

    def test_micro_waits_after_our_move(self):
        self.assertFalse(self.sent(held=False, moved_ago=1))

    def test_micro_leaves_an_army_a_worm_flee_holds(self):
        # Harkonnen 1952: micro's Attack on a drone 4-5 s after each of 6 flees to rock, past our 4 s hold; eaten
        # (wormtest match 2026-12-15 20:18)
        self.assertFalse(self.sent(held=True, moved_ago=OUR_HOLD_T + 1))
        self.assertFalse(self.sent(held=True))


if __name__ == '__main__':
    unittest.main()
