"""Worm flee (rules/worm.py) with the escape evaluator, run as emitted bytecode over a fixture map. The evaluator's
choices are not pinned here; what is: a throw inside the evaluator still sends every army, and the flee runs to its end."""
import math
import unittest
from campaign_probe import Obj, Probe, Throw
from rules.common import ACTION, MILITARY, PATROL, REGROUP, RESUPPLY, T_STRUCT

WORM = Obj(posx=0, posy=-40)
ROCKS = ((20, 0, 7), (-20, 0, 7), (0, 46, 3))  # (x, y, radius): east, west and a small rock north, away from the worm


def army(x, y, dest=None, worm=WORM, target=False, moving=None):
    """An army on sand; with a destination it is also the worm's target walking there (target: without one;
    moving: walking or standing, by default walking when it has a destination)."""
    return Obj(posx=x, posy=y, sand=True, isWormTarget=target or dest is not None, targettedByWorm=worm,
               isMoving=moving if moving is not None else dest is not None,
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

    def flee(self, armies, orders, rocks=ROCKS, sand=None, keep_episodes=False, balance=None):
        """One worm-flee pass from the function start over `rocks` (sand: World.isSandAt in their place; keep_episodes: the last pass's open episodes stay; balance: the order
        balance handler (order -> number) behind AIUnits.getOrderPowerBalance). Returns
        ({army: its wesc log}, [(army, x, y) of each Move], [every other log])."""
        p = self.p.setup('build_worm_flee')
        episodes = self.maps[self.map_ids['wepi']] if keep_episodes else {}  # the open episodes of the last pass
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[p.map_ids['wepi']] = episodes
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
                    'ent.MobileEntity.getCurrentPathLength': lambda e: e.get('pathLength'),
                    'hl.types.ArrayObj.remove': lambda arr, x: arr.remove(x) is None,
                    'logic.ai.AIOrder.removeAbilitiesOfUnit': lambda o, x: None,
                    'logic.ai.AIOrder.stop': lambda o, why: o.update(stopped=True),
                    'ent.Entity.doAction': move,
                    'logic.ai.AIOrder.getTarget': lambda o: o.get('target'),
                    'ent.Structure.get_isMainBase': lambda st: st.get('mainBase', False),
                    'ent.comp.SiegeComponent.getOccupationActionProgress': lambda sg: sg.get('pr', 0.0),
                    'hl.types.ArrayObj.copy': list}
        if balance:
            handlers['logic.ai.AIUnits.getOrderPowerBalance'] = lambda aiu, o: balance(o)
        p.handlers = {fid: handlers[name] for fid, name in p.names.items() if name in handlers}
        fac = Obj(kind='Atreides', armies=Obj(array=armies), aiController=Obj(aiOrders=Obj(orders=orders)))
        p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=orders), aiUnits=Obj() if balance else None)), 1: 1.0})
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


class WormLetRunTests(FleeRun, unittest.TestCase):
    """An army walking to rock is left alone; one that stands on its spot is sent again, whatever its path end."""

    def test_a_walking_army_is_left_to_run(self):
        walker = army(0, 0, dest=(20, 0))
        _, moves, other = self.flee([walker], [resupply(7, walker)])
        self.assertEqual(moves, [])
        self.assertEqual([e['e'] for e in other], ['wlet'])

    def test_a_standing_army_with_a_path_end_is_sent(self):
        stuck = army(0, 0, dest=(20, 0), moving=False)
        _, moves, other = self.flee([stuck], [resupply(7, stuck)])
        self.assertEqual([m[0] for m in moves], [stuck])
        self.assertIn('wflee', [e['e'] for e in other])


class WormPatrolTests(FleeRun, unittest.TestCase):
    """A Patrol with other armies loses only the threatened ones; its last army ends it."""

    def test_the_patrol_keeps_its_far_armies(self):
        near, far = army(0, 0, target=True), army(0, 400, target=True)
        far['sand'] = True
        patrol = Obj(__uid=9, type=PATROL, phase=REGROUP, priority=1, units=[near, far])
        _, moves, _ = self.flee([near], [patrol])
        self.assertEqual([m[0] for m in moves], [near])
        self.assertEqual(patrol['units'], [far])
        self.assertFalse(patrol.get('stopped'))

    def test_a_patrol_of_one_is_stopped(self):
        lone = army(0, 0, target=True)
        patrol = Obj(__uid=9, type=PATROL, phase=REGROUP, priority=1, units=[lone])
        self.flee([lone], [patrol])
        self.assertTrue(patrol.get('stopped'))


class WormEpisodeTests(FleeRun, unittest.TestCase):
    """`wsafe` closes an episode once its army is off the sand; `wflee` carries the path length and standing."""

    def test_an_army_off_the_sand_closes_its_episode(self):
        a = army(0, 0, target=True)
        a['pathLength'] = 30
        self.flee([a], [resupply(7, a)])
        episode = self.maps[self.map_ids['wepi']][a]
        self.assertEqual(episode['n'], 1)
        a.update(sand=False, isWormTarget=False)
        self.flee([a], [resupply(7, a)], keep_episodes=True)
        self.assertNotIn(a, self.maps[self.map_ids['wepi']])


class WormSiegeRemnantTests(FleeRun, unittest.TestCase):
    """A siege in Action keeps its place when worm-threatened armies leave it; only a remnant that cannot hold the
    target (live order balance under the retreat ratio) is cancelled. The balance numbers are fixture inputs."""

    def siege(self):
        t1, t2 = army(0, 0, target=True), army(0, 6, target=True)
        t3 = army(0, 400, target=False)  # on its way, not the worm's target
        order = Obj(__uid=11, type=MILITARY, phase=ACTION, priority=3, targetType=T_STRUCT,
                    target=Obj(posx=300, posy=300, siege=Obj(pr=0.0)), units=[t1, t2, t3])
        return t1, t2, t3, order

    def test_a_remnant_reading_runs_after_the_flee(self):
        # whether a remnant is cut is the AI's choice (live: `wcut`); what holds is that the fled armies still leave, the
        # remnant stays in the order, and a cut stops the order with one `wcut` row
        t1, t2, t3, order = self.siege()
        _, moves, other = self.flee([t1, t2], [order], balance=lambda o: 4.0 if len(o['units']) >= 2 else 0.03)
        self.assertEqual([m[0] for m in moves], [t1, t2])
        self.assertEqual(order['units'], [t3])
        cuts = [e for e in other if e['e'] == 'wcut']
        self.assertEqual(len(cuts), 1 if order.get('stopped') else 0)

    def test_no_balance_answer_is_no_cut(self):
        t1, t2, t3, order = self.siege()
        self.flee([t1, t2], [order], balance=lambda o: 0.0)
        self.assertFalse(order.get('stopped'))


if __name__ == '__main__':
    unittest.main()
