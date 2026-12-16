"""Vanilla fight micro's our-hold (rules/micro.py) run as emitted bytecode: which micro commands reach an army.

AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import unittest

from campaign_probe import Obj, Probe
from rules.micro import OUR_HOLD_T
from rules.thresholds import WORM_HOLD


class MicroHoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()
        frame = cls.p.frames['_our_hold']  # the last of the three sites (Flee); all three wrappers are alike
        cls.game = frame['cx'].global_of('$Game')
        cls.orig, cls.wormonly = frame['orig'], frame['helpers']['wormonly']
        cls.wormnear = frame['helpers']['wormnear']
        cx = frame['cx']
        da = cx.code.types[cx.fn('ent.Entity.doAction').type.value].definition
        et = cx.code.types[cx.code.types[da.args[2].value].definition.fields[0].type.value].definition
        cls.target = {k.name.resolve(cx.code): i for i, k in enumerate(et.constructs)}

    @classmethod
    def tearDownClass(cls):
        # one build is ~1.1 GB: kept, every module's build stayed alive for the whole run (6-7 GB)
        cls.p = None

    def sent(self, held, moved_ago=None, fled_ago=None, activity=1.0, worms=(), near=False, to=None):
        """Vanilla micro commands an army at t 100: True when the command reached it. held: aimod_wormonly's answer;
        moved_ago: s since one of our rules moved it (None: never); fled_ago: s since a worm flee moved it; activity:
        its zone's worm activity; worms: each sandworm's distance; near: aimod_wormnear's answer (the hold without the
        protected-zone exemption); to: the worm activity of the zone at the command's target point (None: no
        target). The log rows are in self.logs."""
        p = self.p.setup('_our_hold')
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs.clear()
        sandworms = [Obj(posx=d, posy=0.0) for d in worms]
        p.maps[self.game] = Obj(inst=Obj(state=Obj(time=100.0, worms=sandworms)))
        army = Obj(owner=Obj(kind='Harkonnen'), posx=0.0, posy=0.0)
        if moved_ago is not None:
            p.maps[p.map_ids['ourmv']][army] = 100.0 - moved_ago
        if fled_ago is not None:
            p.maps[p.map_ids['wfled']][army] = 100.0 - fled_ago
        here, there = Obj(act=activity), Obj(act=to)
        p.maps[self.game]['inst']['world'] = Obj()
        opts = Obj(actionTarget=None if to is None else (self.target['EWorldPosition'], Obj(x=500.0, y=0.0)))
        p.regs.update({0: army, 1: 'Move', 2: opts, 3: Obj()})
        got = []
        by_name = {'ent.Entity.get_zone': lambda e: here, 'ent.Zone.getCurrentWormActivity': lambda z: z['act'],
                   'world.World.getZoneAt': lambda w, x, y: there,
                   'ent.Object.hasAttribute': lambda *a: False, 'ent.Entity.get_owner': lambda e: e['owner']}
        p.handlers = {fid: by_name[name] for fid, name in p.names.items() if name in by_name}
        p.handlers.update({self.wormonly: lambda a: held, self.wormnear: lambda a: near,
                           self.orig: lambda *a: got.append(a)})
        p.run(0, {'ret'})
        self.logs = [dict(log) for log in p.logs]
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

    def test_a_command_let_through_after_a_worm_flee_says_why(self):
        # Smugglers 2430: micro's Flee Move 4 s after each of 4 flees to rock next to a worm (wormtest 2026-12-15 22:00)
        for activity, worms, nz, wd in ((0.0, (40.0,), True, 40.0), (1.0, (300.0, 200.0), False, 200.0),
                                        (1.0, (), False, -1.0)):
            with self.subTest(activity=activity, worms=worms):
                self.assertTrue(self.sent(held=False, fled_ago=OUR_HOLD_T + 1, activity=activity, worms=worms))
                (row,) = [r for r in self.logs if r['e'] == 'wfree']
                self.assertEqual((row['q'], row['nz'], row['wd'], row['wn']), (OUR_HOLD_T + 1, nz, wd, len(worms)))

    def test_in_a_protected_zone_micro_may_not_walk_back_onto_open_sand(self):
        # Fremen 2817 waited on its flee point inside a protected zone; micro's Flee Move to a point 400 away walked
        # it across the border and the worm turned on it 2 s later, 4 times in 25 s (wormtest 2026-12-16 00:40)
        self.assertFalse(self.sent(held=False, near=True, activity=0.0, to=1.0))
        self.assertTrue(self.sent(held=False, near=True, activity=0.0, to=0.0))  # a target inside a protected zone
        self.assertTrue(self.sent(held=False, near=True, activity=0.0))  # no target point
        self.assertTrue(self.sent(held=False, near=False, activity=1.0, to=1.0))  # no worm near: not held

    def test_no_wfree_row_past_the_worm_hold_or_for_a_held_command(self):
        self.sent(held=False, fled_ago=WORM_HOLD + 1, worms=(40.0,))
        self.assertEqual([r for r in self.logs if r['e'] == 'wfree'], [])
        self.sent(held=True, fled_ago=OUR_HOLD_T + 1, worms=(40.0,))
        self.assertEqual([r for r in self.logs if r['e'] == 'wfree'], [])


if __name__ == '__main__':
    unittest.main()
