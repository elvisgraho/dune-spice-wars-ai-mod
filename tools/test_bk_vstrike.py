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

    def test_a_level_one_member_with_a_leader_village_runs_to_an_exit(self):
        # whether it takes this village (or any) is the plan's choice, judged live
        stop, _, _, _ = self._run(1)
        self.assertIn(stop, {'be_d', 'lv_vs'})

    def test_a_strike_pass_posts_its_membership_before_anything_reads_it(self):
        # the press / raid read `bcvsm` (vs_yield); the pass posts it at its entry, not with the power test
        stop, p, village, us = self._run(1)
        if stop == 'be_d':
            self.assertIs(p.maps[p.map_ids[bks.VS_MEM[0]]].get(us), village)

    def test_no_target_leaves_the_plans_own_capture(self):
        stop, p, _, _ = self._run(1, with_target=False)
        self.assertEqual(stop, 'lv_vs')
        self.assertFalse(p.regs.get(p.frame['vsm']))


class ArrivalSyncAndChain(unittest.TestCase):
    """The village strike's arrival sync (`vs_walk` / `vs_launch` / `vs_shift`) and the level-2 phase-0 entry (`vs_l2`) run in the muster's frame
    to a stop. Smoke only: who waits how long, and whether a stuck member takes the village, is judged in a live match."""

    def _fresh(self):
        p = Probe.shared()
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs = []
        p.wars = set()
        return p

    def test_the_launch_post_of_the_walk_and_the_wait_run(self):
        us, partner, village = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(posx=500, posy=0)
        p = self._fresh()
        p.setup('_emit_muster', fac=us, st=Obj(factions=[us, partner]), t=300.0, vsm=True, ffv=village, be=village, ffgk=500.0, ffneed=float(1 << 40),
                ffgo=True, gpq=0.0, fftu=0.0, ffjc=0.0)
        m = p.map_ids
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=300.0)))  # the vswait row reads the clock
        p.maps[m['bcvsw']][us] = 10.0
        p.maps[m['bcvsw']][partner] = 30.0
        p.maps[m['bcvsg']][partner], p.maps[m['bcvsgv']][partner], p.maps[m['bcvsgt']][partner] = 1000.0, village, 295.0
        p.maps[m[bks.FOOT_GO]] = {}
        self.assertEqual(p.run('ffgld', {'ffg_d'}), 'ffg_d')  # (the pack's own bar is out of reach: the launch itself is not run)
        self.assertIn(village, p.maps[m[bks.VS_DLY]])

    def test_a_launched_pack_waits_or_goes_by_its_own_walk(self):
        us, village = Obj(kind='Fremen'), Obj(posx=500, posy=0)
        for walk in (None, 10.0):
            with self.subTest(walk=walk):
                p = self._fresh()
                p.setup('_emit_muster', fac=us, t=300.0, vsm=True, ffv=village, be=village, ffgo=True, gpq=0.0)
                m = p.map_ids
                p.maps[m[bks.FOOT_GO]][village] = 290.0
                p.maps[m[bks.VS_DLY]][village] = 40.0
                if walk is not None:
                    p.maps[m['bcvsw']][us] = walk
                self.assertIn(p.run('ffg_p', {'ffg_d', 'ffg_k'}), {'ffg_d', 'ffg_k'})

    def test_the_backing_branch_runs_to_the_next_army(self):
        """`vs_back`: in a strike, an army within BC_DR_AT of the partner's besieged village gets one ArmySiege on it (no standing at the ring)."""
        us, village, army = Obj(kind='Fremen'), Obj(posx=500, posy=0), Obj(posx=300, posy=0)
        p = self._fresh()
        p.setup('_emit_muster', fac=us, t=300.0, vsm=True, x=army, fsv=village, be=village, n=0)
        by_name = {'ent.Entity.getActionDesc': lambda a: None, 'ent.Entity.doAction': lambda *a: None}
        p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=300.0)))
        self.assertEqual(p.run('mu_nff', {'mu'}), 'mu')

    def test_a_phase_zero_member_with_no_chain_village_ends_the_pass_or_enters_the_strike(self):
        for reach in (0.5, 2.0):
            with self.subTest(reach=reach):
                us = Obj(kind='Fremen')
                p = self._fresh()
                p.setup('_emit_muster', fac=us, t=300.0, ffv=None, fsv=None, att=True, lo=False, vsm=False, vs2=False, ffnk=0.0)
                p.maps[p.map_ids[bks.REACH]][us] = reach
                p.maps[p.map_ids[bks.REACH_T]][us] = 299.0
                self.assertIn(p.run('ff_xd', {'vsx_s', 'end'}), {'vsx_s', 'end'})

    def test_the_second_run_of_a_pass_logs_its_own_footx_row(self):
        """`footx` of the second run (`vs2`) has its own throttle: the first run's row of the same pass does not hide it."""
        by_name = {'ent.Faction.getResource': lambda f, i: 100.0, 'ent.Faction.getCachedResNetProd': lambda f, i: 5.0}
        us = Obj(kind='Fremen')
        p = self._fresh()
        p.setup('_emit_muster', vsm=True, vs2=True, fftu=0.0, ffjc=0.0, ffv=None, cpm=True, ffwy=5, ffnc=1.0, ffnk=0.0, ffnl=0.0, ffms=0.0, ffng=0.0,
                ffnl2=0.0, ffcm=1048576.0, t=100.0, fac=us, ld=Obj(), zero=0.0, be=Obj(posx=0, posy=0), ffnp=1.0, ffpb=1.0, ffpn=2.0, ffca=150.0,
                ffnf=0.0, ffrf=0.0, ffub=0.0, ffup=0.0, ffpd=0.0, fful=0.0)
        p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.maps[p.map_ids['bcffxx']][us] = 99.0  # the first run's row, 1 s ago
        self.assertEqual(p.run('ff_d', {'ff_xd'}), 'ff_xd')
        row = next(r for r in p.logs if r.get('act') == 'footx')
        self.assertTrue(row['v2'])


if __name__ == '__main__':
    unittest.main()
