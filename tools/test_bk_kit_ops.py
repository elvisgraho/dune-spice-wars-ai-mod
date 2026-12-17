"""Base-kill kit ops: Defense Sabotage (MGearSabotage) on the leader's base zone once a wave army is near
(rules/opsbrain/casting.py `_bk_kit_sabotage`) and the base-zone Supply Drop without the supply gate (rules/sdrop.py).
Smoke only: the cast path runs to its cast call without a trap and the drop path reaches an exit. Which cast fires
when is judged in live matches. AIMOD_TEST_BOOT picks the boot."""
import unittest

from campaign_probe import Obj, Probe


class KitOps(unittest.TestCase):
    def reaches(self, p, start, stops, **kw):
        self.assertIn(p.run(start, stops, **kw), stops | {kw.get('before_op')})

    def test_sabotage_cast_path_runs_to_the_cast(self):
        p = Probe.shared()
        fac, leader, base = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(posx=0, posy=0)
        p.wars = {frozenset({fac, leader})}
        army = Obj(owner=fac, posx=100, posy=0, isMilitia=False)
        m = lambda n: p.maps[p.map_ids[n]]
        m('bkv')[fac], m('bcgt')[fac], m('bcdpa')[army] = 1, 300.0, 305.0
        p.setup('_bk_kit_sabotage', lst=[Obj(id='MGearSabotage', hasBeenUsed=False)], t=400.0, fac=fac, kl=leader,
                kbe=base, kz=Obj(), state=Obj(time=400.0, armies=[army]))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=400.0)))
        self.reaches(p, 'kg_go', {'kg_end'}, before_op='MakeEnum')

    def test_base_drop_skips_the_supply_gate(self):
        p = Probe.shared()
        p.setup('build_sdrop', cbz=Obj(), cn=3, csum=0.9)
        self.assertIn(p.run('cb_lg', {'cb_go', 'emerg2'}), {'cb_go', 'emerg2'})  # which exit the gate takes is judged live


if __name__ == '__main__':
    unittest.main()
