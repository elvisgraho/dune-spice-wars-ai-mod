"""The siege pool (rules/fieldable.py `build_field`): the emitted helper runs over a plain fixture of three armies (idle, busy, a
harvester) and reaches its end. Smoke only: which armies a siege order takes is judged in a live match (README "What offline
tests may check")."""
import unittest

from campaign_probe import Obj, Probe


class FieldPool(unittest.TestCase):
    def test_the_pool_scan_runs_to_its_end(self):
        p = Probe.shared()
        us = Obj(kind='Smugglers', aiController=Obj(aiOrders=Obj(orders=Obj(array=[]))),
                 armies=Obj(array=[Obj(posx=10, posy=0, free=True), Obj(posx=20, posy=0, free=False),
                                   Obj(posx=30, posy=0, free=True, harvestComponent=Obj())]))
        village = Obj(posx=500, posy=0)
        p.setup('build_field')
        p.maps = {i: {} for i in p.map_ids.values()}
        p.handlers = {}
        p.handlers[p.frame['helpers']['eta']] = lambda f, a, s: 10.0
        p.handlers[p.frame['helpers']['vsupd']] = lambda f, a, s: True
        p.regs.update({0: us, 1: village, 2: 300.0})
        p.logs = []
        self.assertEqual(p.run(0, {'end'}), 'end')


if __name__ == '__main__':
    unittest.main()
