"""Base-kill campaign, coalition village strike (rules/bkcamp/vstrike.py `_emit_vstrike`): the emitted section runs over a plain fixture without a
trap and reaches its end, and the post / credit helpers run in the muster's frame (test_emitted_sections_run). Smoke only: which village is the
strike target, whether the coalition's power passes the bar and when the packs leave is judged in a live match (README "What offline tests may
check")."""
import unittest

from campaign_probe import Obj, Probe
from rules import bkstate as bks


class VillageStrike(unittest.TestCase):
    def _run(self, level, with_target=True):
        """The section for a faction at war with the leader over one leader village; the stop label it reached, the probe, the village and us."""
        p = Probe.shared()
        foe = Obj(kind='Atreides')
        village = Obj(posx=500, posy=0, owner=foe, zone=Obj())
        us = Obj(kind='Fremen')
        st = Obj(villages=[village], time=300.0)
        p.setup('_emit_vstrike', fac=us, st=st, t=300.0, lo=False, cpm=False, npc=True, vsm=False)
        cx = p.frame['cx']
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=300.0)))
        p.maps[p.map_ids['bkv']][us] = level
        if with_target:
            p.maps[p.map_ids[bks.V_TGT]][us] = foe
        by_name = {'ent.Faction.getVillages': lambda f: [Obj(), Obj(), Obj()], 'ent.Entity.canBeAttacked': lambda e, f: True}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[p.frame['helpers']['ndland']] = lambda f, e: 120.0
        p.handlers[p.frame['helpers']['vheg']] = lambda v: 1.5
        p.wars = {frozenset({us, foe})}
        p.logs = []
        return p.run('vsx_s', {'be_d', 'lv_vs'}), p, village, us

    def test_a_level_one_member_takes_the_leaders_village_as_the_strike_target(self):
        stop, p, village, us = self._run(1)
        self.assertEqual(stop, 'be_d')
        self.assertIs(p.regs[p.frame['be']], village)
        self.assertTrue(p.regs[p.frame['vsm']] and p.regs[p.frame['cpm']] and p.regs[p.frame['lo']])
        self.assertIn('vstrike', [r.get('act') for r in p.logs if r.get('e') == 'bcamp'])

    def test_no_target_leaves_the_plans_own_capture(self):
        stop, p, _, _ = self._run(1, with_target=False)
        self.assertEqual(stop, 'lv_vs')
        self.assertFalse(p.regs.get(p.frame['vsm']))


if __name__ == '__main__':
    unittest.main()
