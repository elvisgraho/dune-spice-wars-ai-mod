"""Every emitted rule section the probe can reach runs over a plain fixture without a trap, an unsupported call or
opcode, or a runaway loop, and reaches its end. These tests assert no AI decision, radius or bar: the live matches
judge those. Two state-integrity checks sit at the bottom (a refused claim marks nothing, a failed engine command
records nothing). AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import unittest

from campaign_probe import Obj, Probe
from rules.thresholds import REGROUP

RESUPPLY, MILITARY = 4, 1


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


class EmittedSectionsRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.handlers = {}
        self.p.logs = []
        self.p.wars = set()

    def reaches(self, p, start, stops, **kw):
        self.assertIn(p.run(start, stops, **kw), stops | {kw.get('before_op')})
        return p

    # muster
    def test_muster_member_loop_runs(self):
        a, target = Obj(posx=100, posy=0, isFighting=True, free=False), Obj(posx=100, posy=0)
        p = self.p.setup('_emit_muster', my=[a], mlen=1, ffv=target, bcmc={a: 99}, t=100, orders=[], att=False,
                         fac=Obj(), zero=0)
        p.maps[p.map_ids['tkp']][a] = 65
        p.maps[p.map_ids['tkt']][a] = 99
        p.maps[p.map_ids['bccap']][a] = target
        self.reaches(p, p.fb.labels['mu'] - 1, {'mud'})

    def test_muster_gathering_point_runs(self):
        p = self.p.setup('_emit_muster', ffv=Obj(posx=500, posy=0), stg=Obj(posx=0, posy=0), zero=0, t=100)
        self.reaches(p, 'fs_go', {'ffg_k', 'ffg_d'})

    def test_muster_foothold_pack_launch_runs(self):
        p = self.p.setup('_emit_muster', my=[Obj(posx=500, posy=0, power=300000, free=True)], mlen=1,
                         ffv=Obj(posx=500, posy=0), gpx=320, gpy=0, zero=0, ffneed=225000, ffgo=True, orders=[],
                         t=100, bcmc={}, ffgm={}, fac=Obj(kind='Fremen'))
        self.reaches(p, 'ffg_k', {'ffg_d'}, before_op='New')

    def test_muster_foothold_scan_runs(self):
        active, nearer = Obj(), Obj()
        p = self.p.setup('_emit_muster', ffc=active, oce=active, ocap=True, ffq=200, ffbd=10, ffv=nearer, ffst=False)
        self.reaches(p, 'ffl_pick', {'ffl', 'ffl_d'})

    # raze
    def test_raze_column_wait_runs(self):
        a, fac = Obj(), Obj()
        a['zone'] = Obj(owner=fac)
        p = self.p.setup('_emit_raze', drear=700, dq=400, dx_=a, fac=fac, t=230, gt=50)
        p.maps[p.map_ids['bccw']][a] = 100
        self.reaches(p, 'dr_cc', {'dr_mv', 'dr_actn'})

    def test_raze_field_target_sticky_runs(self):
        fac, owner, base = Obj(kind='Fremen'), Obj(), Obj(posx=0, posy=0)
        tgt = Obj(owner=owner, visible=False, posx=200, posy=0)
        p = self.p.setup('_emit_raze', fte=tgt, fac=fac, ld=owner, be=base, t=100.0)
        p.maps[p.map_ids['bcfas']][fac] = 90.0
        self.reaches(p, 'ft_stk', {'ft_d', 'ftx_log'})

    def test_raze_objective_pick_and_turret_gate_run(self):
        fac, owner, base = Obj(kind='Fremen'), Obj(), Obj(posx=0, posy=0)
        armies = [Obj(posx=d, posy=0) for d in (400, 100)]
        base.update(_cls='ent.Structure')
        p = self.p.setup('_emit_raze', garr=armies, orders=[], fte=Obj(owner=owner, posx=200, posy=0),
                         tve=Obj(posx=150, posy=0), be=base, fac=fac, mm_=100.0, dd=100.0, gt=50.0, t=100.0, ld=owner)
        for a in armies:
            p.maps[p.map_ids['bcdpa']][a] = 60.0
        self.reaches(p, 'dob_lt', {'dob_d'})
        self.reaches(p, 'tv_gate', {'tv_sel', 'tv_e'})

    def test_raze_field_ratio_and_row_run(self):
        fac, owner, base = Obj(kind='Fremen'), Obj(), Obj(posx=0, posy=0)
        p = self.p.setup('_emit_raze', fts=300000.0, fto2=1000000.0)
        self.reaches(p, 'fts_d', {'ft_rc'})
        p = self.p.setup('_emit_raze', fte=Obj(owner=owner, posx=200, posy=0), fac=fac, ld=owner, be=base, t=100.0,
                         fts=300000.0, fto2=1000000.0, ftrt=0.3, ftbar=0.3, fthad=True, bcft={})
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.reaches(p, 'ft_d', {'ft_e'})

    # phase, numbers, member, forecast
    def test_phase_transitions_run(self):
        fac, base = Obj(), Obj()
        p = self.p.setup('_emit_phase', fac=fac, be=base, bccs={base: 100}, ph=1, nph=0, t=125)
        p.maps[p.map_ids['bccp']][fac] = {base: 1}
        self.reaches(p, 'p_cond', {'p_start', 'p_set', 'act'})
        p = self.p.setup('_emit_phase', fac=fac, be=base, ph=2, nph=2, el=200, dd=1000.0, gm=1500.0, gmn=300.0,
                         thr=0.0)
        self.reaches(p, 'p2k', {'p_none', 'p_cond'})
        p = self.p.setup('_emit_phase', fac=fac, be=base, ph=1, nph=1, dd=1000.0, mm_=1300.0, mn=0.0, gm=1300.0,
                         gmn=0.0, thr=0.0, kkill=1.25)
        self.reaches(p, 'p1', {'p_none', 'p_cond'})

    def test_numbers_defense_and_army_loops_run(self):
        fac, partner, base = Obj(), Obj(), Obj()
        p = self.p.setup('_emit_numbers', fac=fac, dfx=partner, be=base, bcd={partner: 999000}, bcdt={partner: 99},
                         t=100, dn=0, dsum=0, dmax=0, dmin=1 << 30)
        self.reaches(p, 'dd_m', {'dd'})
        fac, ld, human = Obj(kind='F'), Obj(kind='L'), Obj(kind='H', ai=False)
        self.p.wars = {frozenset({human, ld})}
        armies = [Obj(posx=300, posy=0, power=100, owner=fac), Obj(posx=400, posy=0, power=50, owner=human)]
        ai = next(i for i, n in self.p.names.items() if n.endswith('get_isAIPlayer'))
        self.p.handlers[ai] = lambda e: e.get('ai', True)
        p = self.p.setup('_emit_numbers', fac=fac, ld=ld, be=Obj(posx=0, posy=0),
                         st=Obj(armies=armies, factions=Arr([fac]), time=100), sarr=armies, t=100, k=0, mm_=0.0,
                         mn=0.0, pp=0.0, q=0.0, zero=0.0, bcsg={fac: Obj(posx=700, posy=0)}, bcpm={})
        self.reaches(p, p.fb.labels['ma'] - 2, {'gm_d'})

    def test_member_state_row_runs(self):
        p = self.p.setup('_emit_member', fac=Obj(kind='Fremen'), ld=Obj(kind='Atreides'), be=Obj(life=1.0, posx=0, posy=0),
                         dd=1000.0, dg=400.0, mm_=1500.0, mn=600.0, pp=1600.0, ph=2, t=100.0, zero=0.0,
                         st=Obj(armies=[], time=100.0))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.reaches(p, 'act', {'act2'})

    def test_forecast_runs(self):
        fac = Obj()
        p = self.p.setup('build_forecast', theirs=1000000, ours=700000, jh=350000, zero=0)
        p.regs.update({0: fac, 1: Obj(zone=None)})
        self.reaches(p, 'nojoint', {'end'})

    # capture / go / claim
    def test_capture_observation_runs(self):
        a, fac, village = Obj(), Obj(), Obj()
        p = self.p.setup('_observe_capture', a=a, fac=fac, o=Obj(target=village, siegeAction='Annex'), t=100,
                         targets={a: village}, kind=MILITARY)
        p.maps[p.map_ids['bcmc']][a] = 99
        p.maps[p.map_ids['bcfan']][fac] = village
        p.maps[p.map_ids['bcffv']][village] = fac
        self.reaches(p, 'cap_check', {'cap_done', 'cap_other'})

    def test_go_approach_runs(self):
        for label, loop, actor in (('gc_ok', 'gcl', 'gca'), ('gz_ok', 'gz', 'z')):
            p = self.p.setup('_emit_go', t=100, bcmc={}, **{actor: Obj(claim_ok=False)})
            self.reaches(p, label, {loop})

    def test_claim_runs(self):
        a = Obj(owner=Obj(kind=1))
        self.p.claim(a, 65, 100)
        self.p.claim(a, 50, 101)

    # worm release, strike, resupply guard, micro hold, retreat, ops
    def test_worm_release_runs(self):
        a = Obj(isFighting=False, isMoving=False)
        order = Obj(phase=REGROUP, priority=1, type=MILITARY, units=[a], target=Obj(),
                    unitPaths={a: Obj(current=0, steps=[Obj(mode=0, sync=None, to=Obj(x=31, y=57))])})
        fac = Obj(aiController=Obj(aiOrders=Obj(orders=[order])))
        p = self.p.setup('build_worm_release', fac=fac, my=[a], mlen=1, pending={a: order})
        p.handlers[p.frame['helpers']['wormonly']] = lambda army: False
        self.reaches(p, p.fb.labels['a'] - 1, {'end', 'resume_walk'})

    def test_strike_pass_runs(self):
        class Moved(Exception):
            pass

        def grid(army):
            raise Moved
        p = self.p
        frame = p.frames['build_strike']
        fid = {name: f for f, name in p.names.items()}
        fac, enemy, army = Obj(kind='Fremen'), Obj(kind='Atreides'), Obj(posx=0, posy=0)
        p.wars = {frozenset((fac, enemy))}
        fac['armies'] = Obj(array=[army])
        target, order = Obj(posx=60, posy=0, owner=enemy), Obj(units=[army], phase=REGROUP)
        for name, value in (('strk', 98.0), ('strt', target), ('strs', 95.0), ('stro', order), ('strx', 0.0),
                            ('stry', 0.0)):
            p.maps[p.map_ids[name]][army] = value
        mil = Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=[order])))
        p.setup('build_strike')
        p.regs.update({0: mil, 1: 1.0})
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, armies=[army, target])))
        p.handlers = {frame['helpers']['wormonly']: lambda a: False, fid['ent.Entity.getFightingTarget']: lambda a: None,
                      fid['ent.MobileEntity.get_pathGrid']: grid, frame['threat']: lambda *a: 0.0,
                      frame['cover']: lambda *a: 0.0}
        try:
            self.assertIn(p.run(0, {'rdone'}, before_op='MakeEnum'), {'rdone', 'MakeEnum'})
        except Moved:
            pass

    def test_resupply_guard_runs(self):
        p = self.p
        game = p.frames['build_rsguard']['cx'].global_of('$Game')
        hostile = next(f for f, n in p.names.items() if n == 'ent.Army.isInHostileZone')
        army, village = Obj(posx=15, posy=0), Obj(posx=0, posy=0)
        fac = Obj(kind='Harkonnen', structures=Obj(array=[Obj(posx=500, posy=0)]))
        order = Obj(type=RESUPPLY, targetType=1, target=village, units=[army])
        for t, x in ((100.0, 15), (130.0, 83)):
            army['posx'] = x
            p.setup('build_rsguard')
            p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=[order]))), 1: 1.0})
            p.maps[game] = Obj(inst=Obj(state=Obj(time=t)))
            p.handlers = {hostile: lambda a: True}
            self.reaches(p, 0, {'end', 'rhsd'})  # rhsd: _nearest_home's scan done, the army is about to be sent home

    def test_micro_hold_runs(self):
        p = self.p.setup('_our_hold')
        frame = p.frame
        cx = frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, worms=[]), world=Obj()))
        army = Obj(owner=Obj(kind='Harkonnen'), posx=0.0, posy=0.0)
        p.regs.update({0: army, 1: 'Move', 2: Obj(actionTarget=None), 3: Obj()})
        got = []
        by_name = {'ent.Entity.get_zone': lambda e: Obj(act=1.0), 'ent.Zone.getCurrentWormActivity': lambda z: z['act'],
                   'ent.Object.hasAttribute': lambda *a: False, 'ent.Entity.get_owner': lambda e: e['owner']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers.update({frame['helpers']['wormonly']: lambda a: False, frame['helpers']['wormnear']: lambda a: False,
                           frame['orig']: lambda *a: got.append(a)})
        self.reaches(p, 0, {'ret'})
        self.assertTrue(got, 'the vanilla micro command must reach an army no rule holds')

    def test_ops_breach_block_runs(self):
        p = self.p
        fac, leader, blbe = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(posx=0, posy=0)
        p.wars = {frozenset({fac, leader})}
        army = Obj(owner=fac, posx=100, posy=0, isMilitia=False)
        m = lambda n: p.maps[p.map_ids[n]]
        m('bcp')[blbe], m('bcseen')[blbe], m('bkv')[fac], m('bcgt')[fac], m('bcdpa')[army] = 2, 395.0, 1, 300.0, 305.0
        p.setup('build_ops', lst=[Obj(id='MDefenseSabotage', hasBeenUsed=False)], t=400.0, fac=fac, bkl=leader,
                blbe=blbe, blb=blbe, bct=0.0, state=Obj(time=400.0, armies=[army]))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=400.0)))
        self.reaches(p, 'bk_ph', {'bk_end'}, before_op='MakeEnum')

    # state integrity
    def test_a_refused_muster_claim_marks_nothing(self):
        a, owned = Obj(), {}
        p = self.p.setup('_emit_muster', my=[a], mlen=1, ffv=Obj(), bcmc=owned, t=100, orders=[], att=True, ffsp=0,
                         ffcap=50000, fac=Obj(), zero=0)
        p.handlers[p.frame['helpers']['claim']] = lambda army, rank: False
        self.reaches(p, p.fb.labels['mu'] - 1, {'mud'})
        self.assertFalse(owned)
        self.assertNotIn(a, p.maps[p.map_ids['bccap']])

    def test_a_failed_worm_flee_command_records_no_flee_and_no_resume(self):
        for result, recorded in (('Success', True), ('UnitIsBusy', False), (None, False)):
            with self.subTest(result=result):
                a, order, fled, pending = Obj(), Obj(), {}, {}
                p = self.p.setup('build_worm_flee', mv=a, resume=order, wfled=fled, pending=pending, t=100)
                p.maps[p.map_ids['ourmv']] = {}
                fb, res = p.fb, p.frame['res']
                names = [c.name.resolve(p.code) for c in p.code.types[fb.regs[res]].definition.constructs]
                p.regs[res] = names.index(result) if result else None
                send = next(op for op in fb.ops[fb.labels['go']:] if op.op == 'Call4' and op.df['dst'].value == res)
                p.regs[send.df['arg0'].value] = a
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100)))
                start = next(i for i in range(fb.labels['go'], fb.labels['nohv'])
                             if fb.ops[i].op == 'JNull' and fb.ops[i].df['reg'].value == res)
                self.reaches(p, start, {'nohv'})
                self.assertEqual((a in fled, a in pending), (recorded, recorded))


if __name__ == '__main__':
    unittest.main()
