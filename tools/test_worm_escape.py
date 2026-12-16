"""Worm flee (rules/worm.py) with the escape evaluator, run as emitted bytecode over a fixture map. The evaluator's
choices are not pinned here; what is: a throw inside the evaluator still sends every army, and the flee runs to its end."""
import math
import unittest
from campaign_probe import Obj, Probe, Throw
from rules.common import REGROUP, RESUPPLY

WORM = Obj(posx=0, posy=-40)
ROCKS = ((20, 0, 7), (-20, 0, 7), (0, 46, 3))  # (x, y, radius): east, west and a small rock north, away from the worm


def army(x, y, dest=None, worm=WORM, target=False):
    """An army on sand; with a destination it is also the worm's target walking there (target: without one)."""
    return Obj(posx=x, posy=y, sand=True, isWormTarget=target or dest is not None, targettedByWorm=worm,
               pathEnd=None if dest is None else Obj(x=dest[0], y=dest[1]))


def resupply(oid, *units):
    return Obj(__uid=oid, type=RESUPPLY, phase=REGROUP, priority=1, units=list(units))


class FleeRun:
    """Runs the default build's build_worm_flee over a fixture map."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def flee(self, armies, orders, rocks=ROCKS, sand=None):
        """One worm-flee pass from the function start over `rocks` (sand: World.isSandAt in their place). Returns
        ({army: its wesc log}, [(army, x, y) of each Move], [every other log])."""
        p = self.p.setup('build_worm_flee')
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs.clear()
        moves = []
        fb, res = p.fb, p.frame['res']
        success = [c.name.resolve(p.code) for c in p.code.types[fb.regs[res]].definition.constructs].index('Success')

        def move(who, kind, arg, fac):
            (target,) = arg.values()
            (point,) = target['args']
            moves.append((who, point['x'], point['y']))
            return success

        def on_rock(x, y):
            return any(math.hypot(x - rx, y - ry) < rr for rx, ry, rr in rocks)

        handlers = {'world.WorldBase.isSandAt': sand or (lambda w, x, y: not on_rock(x, y)),
                    'world.World.getZoneAt': lambda w, x, y: None,
                    'ent.Entity.isOnSand': lambda e: e['sand'],
                    'ent.MobileEntity.getCurrentPathEnd': lambda e: e['pathEnd'],
                    'ent.MobileEntity.get_pathGrid': lambda e: None,
                    'ent.Entity.doAction': move,
                    'hl.types.ArrayObj.copy': list}
        p.handlers = {fid: handlers[name] for fid, name in p.names.items() if name in handlers}
        fac = Obj(kind='Atreides', armies=Obj(array=armies), aiController=Obj(aiOrders=Obj(orders=orders)))
        p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=orders))), 1: 1.0})
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.5), world=Obj()))
        p.maps[p.map_ids['mem']] = {fac: {}}  # the faction memory exists: its constructor isn't emulated
        stops = {i for i, op in enumerate(fb.ops) if op.op == 'MakeEnum'} | {'end'}
        pc = 0
        while (at := p.run(pc, stops)) != 'end':
            df = fb.ops[at].df  # MakeEnum (the Cancel reason, a Move target): an Obj holding its arguments
            p.regs[df['dst'].value] = Obj(args=[p.regs[x.value] for x in df['args'].value])
            pc = at + 1
        self.maps, self.map_ids = p.maps, p.map_ids
        shadow = {log['a']: log for log in p.logs if log['e'] == 'wesc'}
        return shadow, moves, [dict(log) for log in p.logs if log['e'] != 'wesc']


class WormEscapeTests(FleeRun, unittest.TestCase):
    """The evaluator decides the Move's point."""

    def pair(self):
        a, b2 = army(0, 0, target=True), army(0, 6, target=True)
        return a, b2, [resupply(7, a), resupply(8, b2)]

    def test_every_army_gets_a_move(self):
        a, b2, orders = self.pair()
        shadow, moves, _ = self.flee([a, b2], orders)
        self.assertTrue(shadow, 'the evaluator ran')
        self.assertEqual([m[0] for m in moves], [a, b2])

    def test_a_throw_inside_the_evaluator_still_sends_every_army_and_is_reported(self):
        a, b2, orders = self.pair()

        def sand(w, x, y):
            if y > 30:  # only the evaluator looks at the second ring
                raise Throw('isSandAt')
            return not any(math.hypot(x - rx, y - ry) < rr for rx, ry, rr in ROCKS)
        shadow, moves, other = self.flee([a, b2], orders, sand=sand)
        self.assertEqual([m[0] for m in moves], [a, b2])
        self.assertEqual([e['src'] for e in other if e['e'] == 'trap'], ['worm.build_worm_flee'] * 2)


if __name__ == '__main__':
    unittest.main()
