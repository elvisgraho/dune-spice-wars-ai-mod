"""The main-base Defense pick of pick-life (rules/heal/picks.py `_pick_life_wrapper`, tag defense), from its end-of-pick block: the emitted
`clear_idle_alarm` (rules/heal/homespare.py) runs over a fixture whose main base nothing attacks (the pick is emptied and the block
reaches its end) and one whose base has `isUnderSiege` (it falls through to `home_spare`). Smoke only: which armies the Defense gets
is judged in a live match (README "What offline tests may check")."""
import unittest

from campaign_probe import Obj, Probe


class DefensePickBlock(unittest.TestCase):
    def run_block(self, under_siege, fighting=False, life=1.0, lost=0.0, picked=None):
        p = Probe.shared()
        p.setup(('pick_life', 'defense'))
        base = Obj(mainBase=True, isFighting=fighting, life=life, lifeLostInCombat=lost,
                   siege=Obj(isUnderSiege=under_siege, occupier=None, besiegers=Obj(array=[])))
        us = Obj(kind='Harkonnen', mainBases=[base], base=base)
        picked = [] if picked is None else picked
        by_name = {'hl.types.ArrayObj.splice': lambda a, pos, n: [a.pop(pos) for _ in range(min(n, len(a) - pos))]}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.logs = []
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))  # own_base_siege reads the clock
        p.regs.update({0: Obj(controller=Obj(owner=us)), p.frame['res']: picked, p.frame['prio']: 10})
        return p.run('mbsp', {'sp_end', 'sp_real'}), picked, [r for r in p.logs if r.get('e') == 'dquiet']

    def test_a_base_nothing_attacks_ends_the_block(self):
        stop, _, _ = self.run_block(False)
        self.assertIn(stop, ('sp_end', 'sp_real'))

    def test_a_base_under_siege_ends_the_block(self):
        stop, _, _ = self.run_block(True)
        self.assertIn(stop, ('sp_end', 'sp_real'))

    def test_stale_damage_while_shooting_empties_pick_and_combat_loss_keeps_it(self):
        stop, picked, rows = self.run_block(False, fighting=True, life=0.98, lost=0.0, picked=[Obj()])
        self.assertEqual(stop, 'sp_end')
        self.assertEqual(picked, [])
        self.assertEqual(len(rows), 1)
        stop2, picked2, rows2 = self.run_block(False, fighting=True, life=0.95, lost=200.0, picked=[Obj()])
        self.assertEqual(stop2, 'sp_real')
        self.assertEqual(len(picked2), 1)
        self.assertEqual(rows2, [])


if __name__ == '__main__':
    unittest.main()
