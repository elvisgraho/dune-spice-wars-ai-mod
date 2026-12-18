"""Occupier hold (rules/occhold.py `build_occhold`): the emitted function runs over plain fixtures to its end without a trap or an
unsupported call. Smoke only: whether a given army stays is judged in a live match (README "What offline tests may check")."""
import unittest

from campaign_probe import Obj, Probe


class OcchodRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def _run(self, army):
        p = self.p
        p.setup('build_occhold')
        p.regs.update({0: army})
        p.maps = {i: {} for i in p.map_ids.values()}
        p.handlers, p.logs, p.wars = {}, [], set()
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p.regs[p.frame['res']]

    def test_runs_for_an_army_that_occupies_nothing(self):
        self.assertIn(self._run(Obj(owner=Obj(kind='Fremen'), occupiedStructure=None)), (True, False))

    def test_runs_for_an_occupier(self):
        us = Obj(kind='Fremen')
        siege = Obj(occupationAction=Obj(), occupier=us)
        village = Obj(siege=siege)
        self.assertIn(self._run(Obj(owner=us, occupiedStructure=village)), (True, False))


if __name__ == '__main__':
    unittest.main()
