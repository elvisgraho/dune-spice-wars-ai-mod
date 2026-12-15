"""Shadow escape evaluator (rules/worm.py _esc_shadow) run as emitted worm-flee bytecode over a fixture map."""
import math
import unittest
from unittest.mock import patch

from campaign_probe import Obj, Probe
from rules import worm
from rules.common import REGROUP, RESUPPLY, WESC_SEP

WORM = Obj(posx=0, posy=-40)
ROCKS = ((20, 0, 7), (-20, 0, 7), (0, 46, 3))  # (x, y, radius): east, west and a small rock north, away from the worm


def army(x, y, dest=None, worm=WORM):
    """An army on sand; with a destination it is also the worm's target walking there."""
    return Obj(posx=x, posy=y, sand=True, isWormTarget=dest is not None, targettedByWorm=worm,
               pathEnd=None if dest is None else Obj(x=dest[0], y=dest[1]))


def resupply(oid, *units):
    return Obj(__uid=oid, type=RESUPPLY, phase=REGROUP, priority=1, units=list(units))


class WormEscapeShadowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(worm, 'WORM_ESC_SHADOW', True):
            cls.p = Probe()

    def flee(self, armies, orders, skip_shadow=False):
        """One worm-flee pass from the function start. Returns ({army: its wesc log}, [(army, x, y) of each Move],
        [every other log])."""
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
            return any(math.hypot(x - rx, y - ry) < rr for rx, ry, rr in ROCKS)

        handlers = {'world.WorldBase.isSandAt': lambda w, x, y: not on_rock(x, y),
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
        shadow = {log['a']: log for log in p.logs if log['e'] == 'wesc'}
        return shadow, moves, [dict(log) for log in p.logs if log['e'] != 'wesc']

    def test_prefers_the_rock_on_the_objective_side(self):
        for side in (1, -1):
            with self.subTest(side=side):
                # the worm leans to the objective side: the other rock is farther from it, this one on the way
                a = army(0, 0, dest=(300 * side, 0), worm=Obj(posx=10 * side, posy=-40))
                shadow, _, _ = self.flee([a], [resupply(7, a)])
                log = shadow[a]
                self.assertEqual(log['n'], 2)  # the east and the west rock
                self.assertEqual((log['bx'], log['by'], log['oid'], log['diff']), (20 * side, 0, 7, False))

    def test_a_point_another_army_of_the_order_took_is_penalised(self):
        a, b2 = army(0, 0, dest=(300, 0)), army(0, 6)
        shadow, _, _ = self.flee([a, b2], [resupply(7, a, b2)])
        self.assertEqual((shadow[a]['bx'], shadow[a]['by']), (20, 0))
        log = shadow[b2]
        self.assertLess(math.hypot(log['cx'] - 20, log['cy'] - 0), WESC_SEP)  # the flee sends b2 next to a's point
        self.assertEqual((log['cx'], log['cy'], log['bx'], log['by'], log['n']), (20, 6, 0, 46, 5))
        self.assertGreaterEqual(math.hypot(log['bx'] - 20, log['by'] - 0), WESC_SEP)
        self.assertLess(log['cs'], log['bs'])
        self.assertTrue(log['diff'])

    def test_armies_of_different_orders_of_one_faction_are_separated(self):
        # the same two armies, each in its own Resupply order (Atreides 2129 / 2169 / 2219, 2026-12-15): the faction's
        # points count, not the order's, so b2 is steered off the point a took
        a, b2 = army(0, 0, dest=(300, 0)), army(0, 6, dest=(300, 0))
        shadow, _, _ = self.flee([a, b2], [resupply(7, a), resupply(8, b2)])
        self.assertEqual((shadow[a]['bx'], shadow[a]['by']), (20, 0))
        log = shadow[b2]
        self.assertEqual((log['oid'], log['cx'], log['cy'], log['bx'], log['by'], log['n']), (8, 20, 6, 0, 46, 5))
        self.assertGreaterEqual(math.hypot(log['bx'] - 20, log['by'] - 0), WESC_SEP)
        self.assertLess(log['cs'], log['bs'])
        self.assertTrue(log['diff'])

    def test_the_shadow_never_changes_what_the_flee_sends(self):
        a, b2 = army(0, 0, dest=(300, 0)), army(0, 6)
        orders = [resupply(7, a, b2)]
        shadow, moves, other = self.flee([a, b2], orders)
        quiet, moves_without, other_without = self.flee([a, b2], orders, skip_shadow=True)
        self.assertEqual(moves, moves_without)
        self.assertEqual(moves, [(a, 20, 0), (b2, 20, 6)])  # the flee's own points go out ...
        self.assertTrue(shadow[b2]['diff'])  # ... although the shadow would send b2 elsewhere
        self.assertEqual(other, other_without)  # wflee, dact: every other log too
        self.assertEqual(quiet, {})


if __name__ == '__main__':
    unittest.main()
