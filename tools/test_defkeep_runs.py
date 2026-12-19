"""Defense keep (rules/defkeep.py `_defkeep_wrapper`, the stop call of the termination closure): engine contract for a
Defense(structure) order whose `AIOrder.getTarget()` is an `AIEntityGroup` (the enemies to fight) while the defended
structure sits in `order.type` (`AIOrderType.Defense(e)` parameter 0). Verifies wrapper call counts on each path:
original `AIOrder.stop(Success)` is skipped (with `dkeep2` logged on the base) when the main base is taking damage in
the current combat (`lifeLostInCombat > 0`), and called when the base has only stale damage (`lifeLostInCombat == 0`),
is quiet, or the order defends a non-main-base village."""
import unittest

from campaign_probe import Obj, Probe

SUCCESS, DEFENSE = 0, 2


class DefenseKeepRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def run_wrapper(self, base_fight, lost=0.0, life=1.0, main_base=True):
        p = self.p.setup('_defkeep_wrapper')
        frame = p.frame
        p.logs = []
        stopped = []
        base = Obj(_cls='ent.Structure', mainBase=main_base, isFighting=base_fight, life=life,
                   lifeLostInCombat=lost, siege=Obj())
        fac = Obj(kind='Fremen', base=base)
        base['owner'] = fac
        enemy_group = Obj(_cls='logic.ai.AIEntityGroup')
        order = Obj(__uid=77, type=(DEFENSE, base), target=enemy_group)
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=1000.0)))
        by_name = {'logic.ai.AIOrder.get_faction': lambda o: fac}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[frame['fid']] = lambda *a: stopped.append(a)
        p.handlers[frame['helpers']['threat']] = lambda *a: 0.0
        p.regs.update({0: order, 1: (SUCCESS,)})
        stop = p.run(0, {'ret'})
        return stop, len(stopped), [r for r in p.logs if r.get('e') == 'dkeep2'], base

    def test_main_base_taking_combat_damage_skips_stop_and_logs_dkeep2(self):
        stop, calls, rows, base = self.run_wrapper(True, lost=250.0, life=0.95)
        self.assertEqual(stop, 'ret')
        self.assertEqual(calls, 0)
        self.assertEqual(len(rows), 1)
        self.assertIs(rows[0]['s'], base)

    def test_stale_damage_without_current_combat_loss_falls_through_to_stop(self):
        stop, calls, rows, _ = self.run_wrapper(True, lost=0.0, life=0.98)
        self.assertEqual(stop, 'ret')
        self.assertEqual(calls, 1)
        self.assertEqual(rows, [])

    def test_quiet_base_and_village_defense_fall_through_to_stop(self):
        for kw in ({'base_fight': False, 'lost': 0.0, 'life': 1.0, 'main_base': True},
                   {'base_fight': True, 'lost': 250.0, 'life': 0.9, 'main_base': False}):
            with self.subTest(**kw):
                stop, calls, rows, _ = self.run_wrapper(**kw)
                self.assertEqual(stop, 'ret')
                self.assertEqual(calls, 1)
                self.assertEqual(rows, [])


if __name__ == '__main__':
    unittest.main()
