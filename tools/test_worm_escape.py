"""Worm flee (rules/worm.py) with the escape evaluator, run as emitted bytecode over a fixture map. The evaluator's
choices are not pinned here; what is: the shadow never changes what the flee sends, a throw inside the evaluator
still sends every army, and the enforcing build runs to its end."""
import math
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from campaign_probe import Obj, Probe, Throw
from rules import worm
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
    """Emits build_worm_flee once with `switches` patched and runs it over a fixture map."""
    switches = {'WORM_ESC_SHADOW': True}

    @classmethod
    def setUpClass(cls):
        if all(getattr(worm, name) == value for name, value in cls.switches.items()):
            cls.p = Probe.shared()  # the switches are as shipped: the default build
            return
        with ExitStack() as stack:
            for name, value in cls.switches.items():
                stack.enter_context(patch.object(worm, name, value))
            cls.p = Probe()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def flee(self, armies, orders, skip_shadow=False, rocks=ROCKS, sand=None):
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
        if skip_shadow:
            stops.add('wesc')
        pc = 0
        while (at := p.run(pc, stops)) != 'end':
            if at == 'wesc':
                pc = fb.labels['wesc_done']
                continue
            df = fb.ops[at].df  # MakeEnum (the Cancel reason, a Move target): an Obj holding its arguments
            p.regs[df['dst'].value] = Obj(args=[p.regs[x.value] for x in df['args'].value])
            pc = at + 1
        self.maps, self.map_ids = p.maps, p.map_ids
        shadow = {log['a']: log for log in p.logs if log['e'] == 'wesc'}
        return shadow, moves, [dict(log) for log in p.logs if log['e'] != 'wesc']


class WormEscapeShadowTests(FleeRun, unittest.TestCase):
    def test_the_shadow_never_changes_what_the_flee_sends(self):
        a, b2 = army(0, 0, dest=(300, 0)), army(0, 6)
        orders = [resupply(7, a, b2)]
        shadow, moves, other = self.flee([a, b2], orders)
        quiet, moves_without, other_without = self.flee([a, b2], orders, skip_shadow=True)
        self.assertTrue(shadow, 'the evaluator ran')
        self.assertEqual(moves, moves_without)
        self.assertEqual(other, other_without)
        self.assertEqual(quiet, {})


class WormEscapeEnforceTests(FleeRun, unittest.TestCase):
    """WORM_ESC_USE: the evaluator decides the Move's point."""
    switches = {'WORM_ESC_SHADOW': True, 'WORM_ESC_USE': True}

    def pair(self):
        a, b2 = army(0, 0, target=True), army(0, 6, target=True)
        return a, b2, [resupply(7, a), resupply(8, b2)]

    def test_every_army_gets_a_move(self):
        a, b2, orders = self.pair()
        _, moves, _ = self.flee([a, b2], orders)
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
