"""Cease Fire decision helpers (rules/cfire.py `build_cfocc`, `build_cfspare`): each emitted function runs over a plain fixture to its end
without a trap or an unsupported call. Smoke only: whether a block is waited and which armies stay is judged in a live match (README
"What offline tests may check")."""
import unittest

from campaign_probe import Obj, Probe


class CfireRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def _run(self, section, regs):
        p = self.p
        p.setup(section)
        p.regs.update(regs)
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, world=Obj()), world=Obj()))
        p.handlers, p.logs, p.wars = {}, [], set()
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p.regs[p.frame['res']]

    def test_spare_runs_over_a_stack(self):
        foe = Obj(kind='Atreides')
        village = Obj(posx=0, posy=0, owner=foe)
        stack = [Obj(posx=d, posy=0) for d in (5, 10, 15, 30, 50)]
        us = Obj(kind='Fremen', armies=Obj(array=stack))
        for army in (stack[0], stack[-1]):
            self.assertIn(self._run('build_cfspare', {0: us, 1: army, 2: village}), (True, False))

    def test_cfocc_runs_on_a_village_with_no_siege(self):
        foe = Obj(kind='Atreides')
        village = Obj(posx=0, posy=0, owner=foe)
        self.assertEqual(self._run('build_cfocc', {0: Obj(kind='Fremen'), 1: village}), 0)


if __name__ == '__main__':
    unittest.main()
