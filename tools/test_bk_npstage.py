"""Base-kill campaign, member at peace with the target (rules/bkcamp/__init__.py `_emit_npstage`): the emitted section runs over a
plain fixture without a trap and reaches its end, logging its `nowar` row. Smoke only: which armies are held at the staging and
for how long is judged in a live match (README "What offline tests may check")."""
import unittest

from campaign_probe import Obj, Probe


class NpStage(unittest.TestCase):
    def test_no_armies_runs_to_the_end(self):
        p = Probe.shared()
        fac, base, stg = Obj(kind='Fremen', armies=Obj(array=[])), Obj(posx=0, posy=0), Obj(posx=700, posy=0)
        ctrl = Obj(aiOrders=Obj(orders=Obj(array=[])))
        p.setup('_emit_npstage', fac=fac, be=base, stg=stg, t=100.0, ctrl=ctrl)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.assertEqual(p.run('npst_s', {'npst_d'}), 'npst_d')


if __name__ == '__main__':
    unittest.main()
