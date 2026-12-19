"""Regression and contract tests for the rally per-army Patrol slot test and empty-order Move fallback
(20261219-171421 Fremen `Patrol(ent.LocalSietch)` Waiting cancel loop x40).

Verifies `rules/rally.py` (`build_rally`, label `nord` -> `a`):
1. When `AIOrders.findPositions` returns `None` for the army's own approach side of `rp`, `build_rally` skips
   `AIOrders.addOrder` completely and falls back to `ent.Entity.doAction("Move", ...)` toward `(rgx, rgy)`.
2. When `findPositions` returns a slot and `addOrder` returns a live `Patrol(rp)` order (`units` non-empty),
   `addOrder` is used and `doAction("Move")` is not called.
3. When `addOrder` returns `None` or a synchronously cancelled/empty order (`units=[]` or `units=None`),
   `build_rally` still falls back to `doAction("Move")` toward `(rgx, rgy)` so the army never freezes.
4. Mixed-group geometry (`LocalSietch` with a slot on the east approach and no slot on the south approach):
   each army is tested from its own `(posx, posy)`, not the centroid — east army gets `Patrol(rp)`, south army
   skips `addOrder` and walks directly via `doAction("Move")`.
"""
import unittest

from campaign_probe import Obj, Probe
from rules.thresholds import PATROL


class RallyPatrolSlotFallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _run_nord(self, army, rp, *, find_positions, add_order_result=None, rgx=835.0, rgy=390.0):
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs = []
        p.wars = set()
        fac = Obj(kind='Fremen')
        ai_orders = Obj(orders=[])
        ctrl = Obj(owner=fac, aiOrders=ai_orders)
        p.setup('build_rally', ctrl=ctrl, fac=fac, zi=0, rp=rp, rgx=rgx, rgy=rgy, n=0, a=army)
        cx = p.frame['cx']
        by_name = {name: fid for fid, name in p.names.items()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))

        da_ret = cx.code.types[cx.fn('ent.Entity.doAction').type.value].definition.ret.value
        da_names = [c.name.resolve(cx.code) for c in cx.code.types[da_ret].definition.constructs]
        ok_enum = (da_names.index('Success'),)

        add_fid = p.frame['helpers'].get('addOrder', by_name['logic.ai.AIOrders.addOrder'])
        slot_queries = []
        order_calls = []
        move_calls = []

        def on_find_positions(orders, around, radius, count, flags, margin):
            slot_queries.append((orders, around.get('x'), around.get('y'), count))
            return find_positions(around)

        def on_add_order(*args):
            order_calls.append(args)
            return add_order_result

        def on_do_action(who, kind, arg, f):
            move_calls.append((who, kind, arg, f))
            return ok_enum

        p.handlers = {
            by_name['ent.Entity.get_radius']: lambda e: e.get('radius', 15.0),
            by_name['logic.ai.AIOrders.findPositions']: on_find_positions,
            add_fid: on_add_order,
            by_name['ent.MobileEntity.get_pathGrid']: lambda u: None,
            by_name['ent.Entity.doAction']: on_do_action,
        }
        stop = p.run('nord', {'a'})
        self.assertEqual(stop, 'a')
        self.assertEqual([r for r in p.logs if r.get('e') == 'trap'], [])
        return {
            'n': p.regs[p.frame['n']],
            'slot_queries': slot_queries,
            'order_calls': order_calls,
            'move_calls': move_calls,
            'ourmv': p.maps[p.map_ids['ourmv']].get(army),
        }

    def test_noslot_army_skips_addorder_and_walks_directly(self):
        rp = Obj(posx=846.35, posy=341.15, radius=15.0)
        south_army = Obj(posx=847.56, posy=509.18)
        res = self._run_nord(south_army, rp, find_positions=lambda pt: None)
        self.assertEqual(len(res['slot_queries']), 1)
        self.assertEqual(res['slot_queries'][0][3], 1)
        self.assertEqual(res['order_calls'], [])
        self.assertEqual(len(res['move_calls']), 1)
        self.assertIs(res['move_calls'][0][0], south_army)
        self.assertEqual(res['move_calls'][0][1], 'Move')
        self.assertEqual(res['ourmv'], 100.0)
        self.assertEqual(res['n'], 1)

    def test_valid_slot_army_issues_patrol_order_without_plain_move(self):
        rp = Obj(posx=846.35, posy=341.15, radius=15.0)
        east_army = Obj(posx=1280.01, posy=489.31)
        live_order = Obj(units=[east_army])
        res = self._run_nord(
            east_army, rp,
            find_positions=lambda pt: [Obj(x=pt['x'], y=pt['y'])],
            add_order_result=live_order,
        )
        self.assertEqual(len(res['slot_queries']), 1)
        self.assertEqual(len(res['order_calls']), 1)
        self.assertEqual(res['order_calls'][0][1], (PATROL, rp))
        self.assertEqual(res['order_calls'][0][3], [east_army])
        self.assertEqual(res['move_calls'], [])
        self.assertEqual(res['n'], 1)

    def test_empty_or_null_addorder_falls_back_to_plain_move(self):
        rp = Obj(posx=846.35, posy=341.15, radius=15.0)
        army = Obj(posx=1280.01, posy=489.31)
        for label, order_ret in (
            ('sync-cancelled empty units', Obj(units=[])),
            ('null units field', Obj(units=None)),
            ('null order', None),
        ):
            with self.subTest(case=label):
                res = self._run_nord(
                    army, rp,
                    find_positions=lambda pt: [Obj(x=pt['x'], y=pt['y'])],
                    add_order_result=order_ret,
                )
                self.assertEqual(len(res['order_calls']), 1)
                self.assertEqual(len(res['move_calls']), 1)
                self.assertEqual(res['move_calls'][0][1], 'Move')
                self.assertEqual(res['n'], 1)

    def test_mixed_approach_angles_test_each_army_position_not_centroid(self):
        rp = Obj(posx=846.35, posy=341.15, radius=15.0)
        east_army = Obj(posx=1280.01, posy=489.31)
        south_army = Obj(posx=847.56, posy=509.18)

        # East approach places the probe point at x ~ 865 (> 855); south approach places it at x ~ 846.5 (<= 855).
        def directional_slots(pt):
            return [Obj(x=pt['x'], y=pt['y'])] if pt['x'] > 855.0 else None

        east = self._run_nord(
            east_army, rp, find_positions=directional_slots, add_order_result=Obj(units=[east_army]),
        )
        south = self._run_nord(
            south_army, rp, find_positions=directional_slots, add_order_result=Obj(units=[south_army]),
        )
        self.assertGreater(east['slot_queries'][0][1], 855.0)
        self.assertLessEqual(south['slot_queries'][0][1], 855.0)
        self.assertEqual(len(east['order_calls']), 1)
        self.assertEqual(east['move_calls'], [])
        self.assertEqual(south['order_calls'], [])
        self.assertEqual(len(south['move_calls']), 1)


if __name__ == '__main__':
    unittest.main()
