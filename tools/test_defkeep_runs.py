"""Defense keep (rules/defkeep.py `_defkeep_wrapper`, the stop call of the termination closure): the emitted wrapper runs over a
Defense order that vanilla ends `Success` at our main base, for a base in a fight below full life and for a quiet one, and reaches its
end (the original stop or the skip). Smoke only: whether the Defense stays is judged in a live match (README "What offline tests
may check")."""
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

    def run_wrapper(self, base_fight):
        p = self.p.setup('_defkeep_wrapper')
        frame = p.frame
        p.logs = []
        base = Obj(mainBase=True, isFighting=base_fight, life=0.6 if base_fight else 1.0, siege=Obj())
        fac = Obj(kind='Fremen', base=base)
        base['owner'] = fac
        order = Obj(type=(DEFENSE, base), target=base)
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=1000.0)))
        by_name = {'logic.ai.AIOrder.get_faction': lambda o: fac}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[frame['fid']] = lambda *a: None
        p.handlers[frame['helpers']['threat']] = lambda *a: 0.0
        p.regs.update({0: order, 1: (SUCCESS,)})
        return p.run(0, {'ret'})

    def test_a_base_in_a_fight_runs_to_its_end(self):
        self.assertEqual(self.run_wrapper(True), 'ret')

    def test_a_quiet_base_runs_to_its_end(self):
        self.assertEqual(self.run_wrapper(False), 'ret')


if __name__ == '__main__':
    unittest.main()
