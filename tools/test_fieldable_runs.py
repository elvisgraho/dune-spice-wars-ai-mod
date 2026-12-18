"""The siege pool (rules/fieldable.py `build_field`): the emitted helper runs over a plain fixture of three armies (two in the engine's idle list, one a
harvester) and reaches its end. Smoke only: which armies a siege order takes is judged in a live match (README "What offline
tests may check")."""
import unittest

from campaign_probe import Obj, Probe


class FieldPool(unittest.TestCase):
    def test_the_pool_scan_runs_to_its_end(self):
        p = Probe.shared()
        us = Obj(kind='Smugglers', aiController=Obj(aiOrders=Obj(orders=Obj(array=[])), aiUnits=Obj()),
                 armies=Obj(array=[Obj(posx=10, posy=0, free=True), Obj(posx=20, posy=0, free=False),
                                   Obj(posx=30, posy=0, free=True, harvestComponent=Obj())]))
        village = Obj(posx=500, posy=0)
        p.setup('build_field')
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        armies = us['armies']['array']
        by_name = {'$HAI.getDefaultUnitQueryArgs': lambda k: {}, 'logic.ai.AIUnits.getUnits': lambda u, q: armies[:2],  # the engine's idle list
                   'ent.Entity.get_lifeRatio': lambda e: 1.0, 'ent.Entity.isFighting': lambda e: False}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[p.frame['helpers']['eta']] = lambda f, a, s: 10.0
        p.handlers[p.frame['helpers']['vsupd']] = lambda f, a, s: True
        p.regs.update({0: us, 1: village, 2: 300.0, 3: 'Liberate'})
        p.logs = []
        self.assertEqual(p.run(0, {'end'}), 'end')


if __name__ == '__main__':
    unittest.main()
