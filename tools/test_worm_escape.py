"""Shadow escape evaluator (rules/worm.py _esc_shadow) run as emitted worm-flee bytecode over a fixture map."""
import math
import unittest
from contextlib import ExitStack, contextmanager
from unittest.mock import patch

from campaign_probe import Obj, Probe, Throw
from rules import worm
from rules.common import REGROUP, RESUPPLY, WESC_COLLIDE, WESC_GAIN, WESC_SEP, WORM_EDGE_M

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


class WormEscapeEnforceTests(FleeRun, unittest.TestCase):
    """WORM_ESC_USE: the evaluator decides the Move's point. No destination: the flee takes the first land point of the
    first ring, the east rock for armies at x = 0; the west rock, 20 off, is the evaluator's alternative."""
    switches = {'WORM_ESC_SHADOW': True, 'WORM_ESC_USE': True}

    @contextmanager
    def gain(self, value):
        """The flee emitted with WESC_GAIN = value (a threshold is baked into the bytecode): `flee` runs on it inside.
        The build is dropped on exit, so at most two are alive at once (each ~1.1 GB)."""
        with ExitStack() as stack:
            for name, v in {**self.switches, 'WESC_GAIN': value}.items():
                stack.enter_context(patch.object(worm, name, v))
            probe = Probe()
        with patch.object(type(self), 'p', probe):
            yield

    def pair(self):
        """Two armies of one faction in their own Resupply orders, 6 apart: the flee sends both to the east rock."""
        a, b2 = army(0, 0, target=True), army(0, 6, target=True)
        return a, b2, [resupply(7, a), resupply(8, b2)]

    def test_the_move_goes_to_the_best_point_when_it_gains_enough(self):
        a, b2, orders = self.pair()
        shadow, moves, other = self.flee([a, b2], orders)
        self.assertEqual(moves, [(a, 20, 0), (b2, -20, 6)])  # the flee's own point for b2 was (20, 6), 6 from a's
        self.assertEqual((shadow[a]['use'], shadow[a]['bx'], shadow[a]['by']), (False, 20, 0))
        log = shadow[b2]
        self.assertEqual((log['cx'], log['cy'], log['bx'], log['by'], log['use']), (20, 6, -20, 6, True))
        self.assertGreaterEqual(log['bs'] - log['cs'], WESC_GAIN)
        # the `wflee` of b2 describes the point it went to (the west rock, 20 from it), on land
        flee = {e['a']: e for e in other if e['e'] == 'wflee'}
        self.assertEqual((flee[b2]['d'], flee[b2]['rock']), (20, True))
        self.assertEqual(flee[a]['d'], 20)

    def test_a_point_on_the_next_ring_is_sent_and_logged_at_its_distance(self):
        # the only other rock is two rings out: b2's gain is its collision (40) less a ring of walk (20) plus the worm
        # distance it adds (60, capped, against 50.2), 29.8; `wflee` d then says 40, the point b2 went to, not its own 20
        a, b2, orders = self.pair()
        shadow, moves, other = self.flee([a, b2], orders, rocks=((20, 0, 7), (-40, 0, 7)))
        self.assertEqual(moves, [(a, 20, 0), (b2, -40, 6)])
        self.assertEqual((shadow[a]['use'], shadow[b2]['use']), (False, True))
        flee = {e['a']: e for e in other if e['e'] == 'wflee'}
        self.assertEqual((flee[a]['d'], flee[b2]['d'], flee[b2]['rock']), (20, 40, True))

    def test_an_army_with_no_order_is_kept_off_a_taken_point(self):
        a, b2, orders = self.pair()
        shadow, moves, _ = self.flee([a, b2], orders[:1])
        self.assertEqual(moves, [(a, 20, 0), (b2, -20, 6)])
        self.assertIsNone(shadow[b2]['oid'])

    def test_a_throw_inside_the_evaluator_sends_the_flees_own_point(self):
        # only the evaluator looks at the second ring (y > 30 here): its search throws, the flee's own points go out
        a, b2, orders = self.pair()

        def sand(w, x, y):
            if y > 30:
                raise Throw('isSandAt')
            return not any(math.hypot(x - rx, y - ry) < rr for rx, ry, rr in ROCKS)
        shadow, moves, other = self.flee([a, b2], orders, sand=sand)
        self.assertEqual(moves, [(a, 20, 0), (b2, 20, 6)])
        self.assertEqual(shadow, {})  # the evaluator's log is lost with it
        # the handler reports it, once per army's evaluator (the probe's aimod_traplog has no throttle)
        self.assertEqual([(e['src'], e['err']) for e in other if e['e'] == 'trap'], [('worm.build_worm_flee', 'isSandAt')] * 2)
        self.assertEqual({e['a']: e['d'] for e in other if e['e'] == 'wflee'}, {a: 20, b2: 20})

    def test_below_the_gain_the_flee_keeps_its_own_point(self):
        a, b2, orders = self.pair()
        # the east and west points of b2 are the same walk and the same distance from the worm: its gain is exactly the
        # one collision (WESC_COLLIDE), so the threshold sits on it
        for threshold, point, used in ((WESC_COLLIDE, (-20, 6), True), (WESC_COLLIDE + 1, (20, 6), False)):
            with self.subTest(threshold=threshold), self.gain(threshold):
                shadow, moves, other = self.flee([a, b2], orders)
                self.assertEqual(moves[1], (b2, *point))
                self.assertEqual(shadow[b2]['use'], used)
                self.assertEqual((shadow[b2]['bx'], shadow[b2]['by']), (-20, 6))  # the evaluator's best either way
                self.assertEqual({e['a']: e['d'] for e in other if e['e'] == 'wflee'}[b2], 20)

    def test_the_maps_and_later_armies_follow_the_point_moved_to(self):
        a, b2, orders = self.pair()
        self.flee([a, b2], orders)
        self.assertEqual(self.maps[self.map_ids['wfled']], {a: 100.5, b2: 100.5})  # the hold reads the army, its time
        self.assertEqual(self.maps[self.map_ids['wresume']], {a: orders[0], b2: orders[1]})
        # b2's point kept (a gain no one reaches): `chosen` holds (20, 6) that went out, not the unused best (-20, 6).
        # c, 3 from a and b2 on the same side, has two collisions at its own east point and none at the west rock;
        # were the unused best in `chosen`, the west would collide too and c's best would stay its own point
        c = army(0, 3, target=True)
        with self.gain(1000):
            kept, moves, _ = self.flee([a, b2, c], orders + [resupply(9, c)])
        self.assertEqual((kept[b2]['use'], kept[b2]['bx'], kept[b2]['by']), (False, -20, 6))
        self.assertEqual([m[1:] for m in moves], [(20, 0), (20, 6), (20, 3)])  # all kept
        self.assertEqual((kept[c]['bx'], kept[c]['by']), (-20, 3))



class WormEdgeMarginTests(FleeRun, unittest.TestCase):
    """WORM_EDGE_M: the ring's first land point lies on the sand edge (21:03 match: 31 of 225 flees reached it and
    stood on sand), so a rock point goes WORM_EDGE_M farther along the ray when that is rock too."""

    def flee_one(self, rocks):
        a = army(0, 0, target=True)
        _, moves, other = self.flee([a], [resupply(7, a)], rocks=rocks)
        return a, moves, next(e for e in other if e['e'] == 'wflee')

    def test_a_point_on_wide_rock_goes_deeper(self):
        a, moves, flee = self.flee_one(((45, 0, 26),))  # only the east ring point (20, 0) is land; (30, 0) too
        self.assertEqual(moves, [(a, 20 + WORM_EDGE_M, 0)])
        self.assertEqual((flee['rock'], flee['deep'], flee['d']), (True, True, 20 + WORM_EDGE_M))

    def test_thin_rock_keeps_the_ring_point(self):
        a, moves, flee = self.flee_one(ROCKS)  # the east rock's radius is 7: (30, 0) is sand
        self.assertEqual(moves, [(a, 20, 0)])
        self.assertEqual((flee['deep'], flee['d']), (False, 20))

    def test_no_land_in_reach_is_not_moved_further(self):
        a, moves, flee = self.flee_one(())  # straight away from the worm, WORM_R
        self.assertEqual((flee['rock'], flee['deep']), (False, False))
        self.assertEqual(moves, [(a, 0, 200)])


if __name__ == '__main__':
    unittest.main()
