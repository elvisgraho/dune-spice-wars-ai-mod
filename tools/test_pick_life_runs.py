"""The main-base Defense pick of pick-life (rules/heal/picks.py `_pick_life_wrapper`, tag defense), from its end-of-pick block: the emitted
`clear_idle_alarm` (rules/heal/homespare.py) runs over a fixture whose main base nothing attacks (the pick is emptied and the block
reaches its end) and one whose base has `isUnderSiege` (it falls through to `home_spare`). Smoke only: which armies the Defense gets
is judged in a live match (README "What offline tests may check")."""
import unittest

from campaign_probe import Obj, Probe


class DefensePickBlock(unittest.TestCase):
    def run_block(self, under_siege):
        p = Probe.shared()
        p.setup(('pick_life', 'defense'))
        base = Obj(mainBase=True, siege=Obj(isUnderSiege=under_siege, occupier=None, besiegers=Obj(array=[])))
        us = Obj(kind='Harkonnen', mainBases=[base], base=base)
        picked = []
        by_name = {'hl.types.ArrayObj.splice': lambda a, pos, n: [a.pop(pos) for _ in range(min(n, len(a) - pos))]}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.logs = []
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))  # own_base_siege reads the clock
        p.regs.update({0: Obj(controller=Obj(owner=us)), p.frame['res']: picked, p.frame['prio']: 10})
        return p.run('mbsp', {'sp_end', 'sp_real'})

    def test_a_base_nothing_attacks_ends_the_block(self):
        self.assertIn(self.run_block(False), ('sp_end', 'sp_real'))

    def test_a_base_under_siege_ends_the_block(self):
        self.assertIn(self.run_block(True), ('sp_end', 'sp_real'))


if __name__ == '__main__':
    unittest.main()
