"""Ordinary village Defense vs marching Annex diversion (`rules/heal/defdiv.py` `build_defdiv`):
smoke/contract tests for ownership, cache/membership hygiene, and safe exits without a game boot.
What to defend or cancel in real play is judged in live matches (README "What offline tests may check")."""
import unittest

from campaign_probe import Obj, Probe

MILITARY, DEFENSE, ACTION, T_STRUCT = 1, 2, 5, 5


def _army(uid, x=0.0, y=0.0, is_dead=False, is_transported=False, pw=100.0):
    a = Obj(__uid=uid, posx=x, posy=y, isDead=is_dead, isTransported=is_transported, isMilitia=False, pw=pw)
    return a


class DefenseDiversionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _run_defdiv(self, *, all_in=False, main_base=False, siege_action='Annex', phase=3,
                    occ_kind=None, progress=0.5, besieger=None, occupier=None,
                    village_x=0.0, target_x=400.0, armies=None, free_armies=None,
                    cand=None, etas=None, forecast_fn=None, sval_map=None, vheg_map=None,
                    stake=1.0, now=100.0, pre_maps=None, order=None):
        p = self.p.setup('build_defdiv')
        h = p.frame['helpers']
        us = Obj(kind='Harkonnen')
        foe = Obj(kind='Atreides')
        if besieger is None and occupier is None:
            besieger = foe
        sg = Obj(besiegingFaction=besieger, occupier=occupier, occKind=occ_kind, progress=progress)
        village = Obj(__uid=10, placeName='HomeV', mainBase=main_base, owner=us, posx=village_x, posy=0.0, siege=sg)
        target = Obj(__uid=20, placeName='TargetV', mainBase=False, owner=foe, posx=target_x, posy=0.0, siege=Obj())
        armies = list(armies or [])
        free_armies = list(free_armies or [])
        if order is None:
            order = Obj(__uid=41342, type=(MILITARY,), phase=phase, targetType=(T_STRUCT,),
                        siegeAction=siege_action, target=target, units=armies)
        else:
            order['phase'] = phase
            order['units'] = armies
            order['target'] = target
            order['siegeAction'] = siege_action
        orders = [order]
        if cand is None:
            cand = list(armies) + list(free_armies)
        else:
            cand = list(cand)
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now, villages=[village, target])))
        for mn, data in (pre_maps or {}).items():
            if mn in p.map_ids:
                p.maps[p.map_ids[mn]].update(data)
        p.logs = []
        p.calls = []
        fco_t_id = p.map_ids['fco_t']
        fct_id = p.map_ids['fct']

        def _default_fc(fac, place, T, attack, units):
            if forecast_fn is not None:
                ot, th = forecast_fn(place, T, attack, units or [])
            else:
                ot = sum(u.get('pw', 100.0) for u in (units or []) if not u.get('isDead', False))
                th = 100.0
            p.maps[fco_t_id][fac] = float(ot)
            p.maps[fct_id][fac] = float(th)
            return ot / th if th > 0 else 1e6

        by_name = {
            'hl.types.ArrayObj.remove': lambda arr, item: (arr.remove(item) or True) if item in arr else False,
            'hl.types.ArrayObj.copy': lambda arr: list(arr),
            'hl.types.ArrayObj.splice': lambda arr, pos, n: [arr.pop(pos) for _ in range(min(n, max(0, len(arr) - pos)))],
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[h['forecast']] = _default_fc
        p.handlers[h['eta']] = lambda fac, src, dst: float((etas or {}).get((src.get('__uid'), dst.get('__uid')), 20.0))
        p.handlers[h['stake']] = lambda s: float(stake)
        p.handlers[h['vheg']] = lambda s: float((vheg_map or {}).get(s.get('__uid'), 0.0))
        p.handlers[h['sval']] = lambda fac, s: float((sval_map or {}).get(s.get('__uid'), 500.0))
        p.handlers[h['aval']] = lambda a: float(a.get('pw', 100.0))
        p.handlers[h['ent']] = lambda e: {'uid': e.get('__uid'), 'k': e.get('placeName', '')}
        p.regs.update({0: us, 1: village, 2: cand, 3: orders, 4: all_in})
        end = p.run(0, {'end'})
        return end, cand, order, village, target, p.logs, p.maps

    def test_cover_or_free_responders_suffice_leaves_march_alone(self):
        march = [_army(i, pw=100.0) for i in range(1, 6)]
        free = [_army(101, pw=200.0)]
        def fc(place, T, attack, units):
            if place.get('__uid') == 10:
                return sum(u.get('pw', 0.0) for u in units), 150.0
            return sum(u.get('pw', 0.0) for u in units), 100.0
        end, cand, order, village, _, logs, maps = self._run_defdiv(armies=march, free_armies=free, forecast_fn=fc)
        self.assertEqual(end, 'end')
        # Overlapping marching armies are removed from Defense candidates; free responder stays.
        for a in march:
            self.assertNotIn(a, cand)
        self.assertIn(free[0], cand)
        ev = [row for row in logs if row.get('e') == 'defdiv']
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]['act'], 'keep')
        self.assertEqual(ev[0]['why'], 'cover')
        self.assertIn(order, maps[self.p.map_ids['ddvc']])

    def test_late_marchers_do_not_sacrifice_annex(self):
        march = [_army(i, pw=100.0) for i in range(1, 6)]
        etas = {(a.get('__uid'), 10): 200.0 for a in march}  # later than remaining occupation (90 s)
        end, cand, _, _, _, logs, _ = self._run_defdiv(armies=march, etas=etas, progress=0.5)
        self.assertEqual(end, 'end')
        self.assertEqual(cand, [])
        ev = [row for row in logs if row.get('e') == 'defdiv']
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]['act'], 'keep')
        self.assertEqual(ev[0]['why'], 'late')

    def test_unwinnable_defense_does_not_sacrifice_annex(self):
        march = [_army(i, pw=100.0) for i in range(1, 6)]
        def fc(place, T, attack, units):
            if place.get('__uid') == 10:
                return sum(u.get('pw', 0.0) for u in units), 2000.0
            return sum(u.get('pw', 0.0) for u in units), 100.0
        end, cand, _, _, _, logs, _ = self._run_defdiv(armies=march, forecast_fn=fc)
        self.assertEqual(end, 'end')
        self.assertEqual(cand, [])
        ev = [row for row in logs if row.get('e') == 'defdiv']
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]['act'], 'keep')
        self.assertEqual(ev[0]['why'], 'unwin')

    def test_safe_detach_keeps_both_objectives_and_records_decision(self):
        # 5-army order: orders.py allows detaching 1 (max_safe = 1); strongest timely unit covers defense.
        strong = _army(1, pw=250.0)
        rest = [_army(i, pw=100.0) for i in range(2, 6)]
        march = [strong] + rest
        def fc(place, T, attack, units):
            tot = sum(u.get('pw', 0.0) for u in units)
            if place.get('__uid') == 10:
                return tot, 200.0
            return tot, 200.0  # remaining 400 >= 1.2 * 200 = 240
        end, cand, order, _, _, logs, maps = self._run_defdiv(armies=march, forecast_fn=fc)
        self.assertEqual(end, 'end')
        self.assertEqual(cand, [strong])
        ev = [row for row in logs if row.get('e') == 'defdiv']
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]['act'], 'detach')
        self.assertEqual(ev[0]['why'], 'detach')
        self.assertEqual(ev[0]['n_d'], 1)
        self.assertEqual(ev[0]['ms'], 1)
        self.assertIn(order, maps[self.p.map_ids['ddvc']])

    def test_unsafe_detach_compares_values_and_action_clears_cache(self):
        # 3-army order: orders.py max_safe = 0 (any unit removed cancels whole order).
        march = [_army(i, pw=150.0) for i in range(1, 4)]
        def fc(place, T, attack, units):
            tot = sum(u.get('pw', 0.0) for u in units)
            if place.get('__uid') == 10:
                return tot, 200.0
            return tot, 200.0
        end, cand, order, _, _, logs, maps = self._run_defdiv(
            armies=march, forecast_fn=fc, sval_map={10: 1500.0, 20: 400.0}
        )
        self.assertEqual(end, 'end')
        self.assertEqual(len(cand), 3)  # recall leaves overlap eligible for Defense
        ev = [row for row in logs if row.get('e') == 'defdiv']
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]['act'], 'recall')
        self.assertEqual(ev[0]['why'], 'val_def')
        self.assertIn(order, maps[self.p.map_ids['ddvc']])

        # Once the order reaches Action, its cache entry is cleared and candidates stay untouched.
        end2, cand2, _, _, _, logs2, maps2 = self._run_defdiv(
            armies=march, phase=ACTION, forecast_fn=fc, order=order,
            pre_maps={'ddvc': {order: Obj(v=None, t=100.0, act=2, n_ord=3, th=200.0, detach=[])}}
        )
        self.assertEqual(end2, 'end')
        self.assertEqual(len(cand2), 3)
        self.assertEqual(logs2, [])
        self.assertEqual(maps2[self.p.map_ids['ddvc']], {})

    def test_protected_main_base_and_non_annex_untouched(self):
        march = [_army(i, pw=100.0) for i in range(1, 6)]
        for kwargs in (
            {'all_in': True, 'armies': march},
            {'main_base': True, 'armies': march},
            {'siege_action': 'Pillage', 'armies': march},
        ):
            end, cand, _, _, _, logs, _ = self._run_defdiv(**kwargs)
            self.assertEqual(end, 'end')
            self.assertEqual(len(cand), 5)
            self.assertEqual(logs, [])


if __name__ == '__main__':
    unittest.main()
