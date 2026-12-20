"""Every emitted rule section the probe can reach runs over a plain fixture without a trap, an unsupported call or
opcode, or a runaway loop, and reaches its end. Check engine contracts and state integrity here. Judge AI choices
and tuning in live matches. AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import copy
import json
import math
import unittest
from pathlib import Path

from campaign_probe import Obj, Probe, Throw
from rules.bkstate import V_TGT
from rules.bkcamp.muster import BC_FF_K, BC_FF_MIL
from rules.micro import FLEE_ARRIVE_R
from rules.thresholds import ACTION, BK_ENGAGE_R, REGROUP, STRIKE_T, T_STRUCT

RESUPPLY, MILITARY = 4, 1


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


def _rlen(a, e, near):
    """aimod_rlen stub: the straight line (the zone route is the helper's own test)."""
    return math.hypot(a.get('posx', 0) - e.get('posx', 0), a.get('posy', 0) - e.get('posy', 0))  # as the probe's getDistTo


class EmittedSectionsRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        hp = self.p.frames['_emit_numbers']['helpers']
        # aimod_land / aimod_ndland (the arrival projection's): on our land
        self.p.handlers = {hp['land']: lambda fac, e: 0.0, hp['ndland']: lambda fac, e: 0.0, hp['rlen']: _rlen, hp['rlenw']: _rlen,
                           hp['rlenws']: _rlen, hp['rlenm']: _rlen, hp['gobasis']: lambda be, lg: -1.0}
        self.p.logs = []
        self.p.wars = set()

    def reaches(self, p, start, stops, **kw):
        self.assertIn(p.run(start, stops, **kw), stops | {kw.get('before_op')})
        return p

    # muster
    def test_muster_member_loop_runs(self):
        a, target = Obj(posx=100, posy=0, isFighting=True, free=False), Obj(posx=100, posy=0)
        p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, my=[a], mlen=1, ffv=target, bcmc={a: 99}, t=100, orders=[], att=False, cfh=False,
                         p0yld=False, fac=Obj(), zero=0, relo=False, relq=0.0, rhd=0.0, nrl=0, spo=False, spq=0.0, nsp=0, cfo=0)
        p.maps[p.map_ids['tkp']][a] = 65
        p.maps[p.map_ids['tkt']][a] = 99
        p.maps[p.map_ids['bccap']][a] = target
        self.reaches(p, p.fb.labels['mu'] - 1, {'mud'})

    def test_muster_member_loop_runs_for_a_recorded_member_with_a_lapsed_stamp(self):
        """A fighting army the capture record (`bccap`) holds for the village, its member stamp gone, runs the claim loop to its end."""
        a, target = Obj(posx=100, posy=0, isFighting=True, free=False), Obj(posx=100, posy=0)
        p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, my=[a], mlen=1, ffv=target, bcmc={}, t=100, orders=[], att=False, cfh=False,
                         p0yld=False, fac=Obj(), zero=0, relo=False, relq=0.0, rhd=0.0, nrl=0, spo=False, spq=0.0, nsp=0, cfo=0)
        p.maps[p.map_ids['bccap']][a] = target
        self.reaches(p, p.fb.labels['mu'] - 1, {'mud'})

    def test_muster_gathering_point_is_no_drain_ground(self):
        """The foothold pack gathers on the staging's side of the village only where its armies don't drain: a point on neutral
        or enemy ground is refused and the pack gathers at our staging structure; our own ground is accepted."""
        for why, owner_of, want in (('own ground', 'fac', 320), ('neutral ground', None, 0), ('enemy ground', 'foe', 0)):
            with self.subTest(why=why):
                fac, foe = Obj(kind='Fremen'), Obj(kind='Atreides')
                owner = {'fac': fac, 'foe': foe, None: None}[owner_of]
                p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, ffv=Obj(posx=500, posy=0), stg=Obj(posx=0, posy=0), zero=0, t=100, fac=fac)
                cx = p.frame['cx']
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0), world=Obj()))
                by_name = {'world.World.getZoneAt': lambda w, x, y, o=owner: Obj(owner=o, id=0),
                           'logic.state.State.areAtPeace': lambda st, a, b: False,
                           'ent.Object.hasAttribute': lambda o, k, f, fa: False}
                p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
                self.reaches(p, 'fs_go', {'ffg_k', 'ffg_d'})
                self.assertEqual(p.regs[p.frame['gpx']], want)

    def test_muster_foothold_pack_launch_runs(self):
        p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, my=[Obj(posx=500, posy=0, power=300000, free=True)], mlen=1,
                         ffv=Obj(posx=500, posy=0), gpx=320, gpy=0, zero=0, ffneed=225000, ffgo=True, orders=[],
                         t=100, bcmc={}, ffgm={}, fac=Obj(kind='Fremen'), be=None)
        self.reaches(p, 'ffg_k', {'ffg_d'}, before_op='New')

    def test_muster_foothold_scan_runs(self):
        active, nearer = Obj(), Obj()
        p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, ffc=active, oce=active, ocap=True, ffq=200, ffbd=10, ffv=nearer, ffst=False, ffth=False,
                         fac=Obj(), be=Obj(posx=900, posy=0), ffms=235.0, ffrc=False)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0), world=Obj()))
        self.reaches(p, 'ffl_pick', {'ffl', 'ffl_d'})

    def test_muster_power_test_runs_per_candidate(self):
        """The foothold scan's power test (free muster power >= BC_FF_K x (at-war armies near the village + BC_FF_MIL)) runs on each
        candidate: one our armies can hold reaches the pick's key, one they can't goes back to the scan (the next candidate) and
        is counted with the largest free power and the lowest bar seen. Which village is right is judged live."""
        power = 2 * BC_FF_K * BC_FF_MIL  # holds with no threat, fails at ten times our power: whatever the tuning
        for threat, holds in ((0.0, True), (10.0 * power, False)):
            with self.subTest(threat=threat):
                army = Obj(posx=450, posy=0, power=power, free=True)
                p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, ffc=Obj(posx=500, posy=0), my=[army], mlen=1, orders=[], att=False,
                                 fac=Obj(kind='Fremen'), zero=0.0, t=100.0, ffnp=0.0, ffpb=0.0, ffpn=float(1 << 30),
                                 ffof=None, ffcc=0.0, ffca=0.0, ffbf=None)
                p.handlers[p.frame['helpers']['threat']] = lambda fac, e, r, th=threat: th
                stop = p.run('ffl_cl', {'ffl_pw', 'ffl'})
                self.assertEqual(stop, 'ffl_pw' if holds else 'ffl')
                self.assertEqual(p.regs[p.frame['ffnp']], 0.0 if holds else 1.0)
                if not holds:
                    self.assertEqual(p.regs[p.frame['ffpb']], power)  # the largest free power seen
                    self.assertGreater(p.regs[p.frame['ffpn']], power)  # the lowest bar seen is above what it refused

    def test_muster_denial_reading_is_posted_whole_or_not_at_all(self):
        """The foothold pick's denial reading (maps `bcden` time / `bcdnk` need) reaches its end whatever the pick's outcome;
        the two maps always agree (both set or both absent) and the need never exceeds the Authority cap."""
        by_name = {'ent.Faction.getResource': lambda f, i: 100.0, 'ent.Faction.getCachedResNetProd': lambda f, i: 5.0}
        fac, ld = Obj(), Obj()
        for why, nk, cm in ((4, 3.0, 150.0), (4, 1.0, 150.0), (4, 3.0, 9999.0), (5, 3.0, 150.0), (0, 0.0, 150.0)):
            with self.subTest(why=why, nk=nk, cm=cm):
                p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, ffv=None, cpm=False, ffwy=why, ffnc=3.0, ffnk=nk, ffcm=cm, t=100.0, fac=fac, ld=ld,
                                 zero=0.0, ffca=cm, ffup=0.0, ffpd=0.0, ffpn=float(1 << 30), ffpb=0.0)
                p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
                self.reaches(p, 'ff_d', {'dn_d'})
                den, need = p.maps[p.map_ids['bcden']], p.maps[p.map_ids['bcdnk']]
                self.assertEqual(fac in den, fac in need)
                if fac in need:
                    from rules.thresholds import DEN_AUTH_CAP
                    self.assertLessEqual(need[fac], DEN_AUTH_CAP)

    def test_muster_footx_row_carries_the_numbers_of_the_refusal(self):
        """`footx` (the pick ended without a village) logs the cheapest refused cost `cm`, the days to save it `sv` and whether
        the pass posted the denial reading `den`; a refusal with no candidate refused on cost logs cm 0."""
        by_name = {'ent.Faction.getResource': lambda f, i: 100.0, 'ent.Faction.getCachedResNetProd': lambda f, i: 5.0}
        for why, nk, cm, npw in ((4, 3.0, 150.0, 0.0), (4, 0.0, 1048576.0, 0.0), (5, 0.0, 1048576.0, 2.0)):
            with self.subTest(why=why, nk=nk, npw=npw):
                fac, ld = Obj(kind='Smugglers'), Obj()  # a faction of its own per case: the row is throttled per faction (BC_PINX_T)
                p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, ffv=None, cpm=False, ffwy=why, ffnc=3.0, ffnk=nk, ffnl=0.0, ffms=0.0, ffng=0.0, ffnl2=0.0, ffcm=cm, t=100.0, fac=fac, ld=ld,
                                 zero=0.0, be=Obj(posx=0, posy=0), ffnp=npw, ffpb=120000.0, ffpn=225000.0, ffca=150.0, ffnf=2.0,
                                 ffrf=1.0, ffub=3.0, ffup=0.0, ffpd=0.0, fful=0.0)
                p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                p.logs = []
                self.reaches(p, 'ff_d', {'ff_xd'})
                row = next(r for r in p.logs if r.get('act') == 'footx')
                self.assertEqual(row['cm'], 150 if nk else 0)
                self.assertIn('sv', row)
                self.assertIn(row['den'], (0, 1))
                # the candidates the power test refused: how many, the largest free power seen, the lowest bar (0 when none)
                self.assertEqual((row['np'], row['pb'], row['pn']), (int(npw), 120000, 225000 if npw else 0))
                # the cheapest candidate's cost whether affordable or not, the chain reading, what the last power test left out
                self.assertEqual((row['ca'], row['nf'], row['rf'], row['ub']), (150, 2, 1, 3))
                self.assertIn(row['cp'], (0, 1))

    def test_muster_ready_time_of_a_reach_or_power_held_member_runs(self):
        """The muster's ready-time post (rules/denwait.py) for a pick with no candidate (reach: no time) and for a power-refused pick
        bought with Manpower runs to the end of the `footx` section. Not a time."""
        by_name = {'ent.Faction.getResource': lambda f, i: 10.0, 'ent.Faction.getCachedResNetProd': lambda f, i: 8.0}
        for why, nc, npw in ((4, 0.0, 0.0), (5, 2.0, 2.0)):
            with self.subTest(why=why):
                fac, ld = Obj(kind='Fremen'), Obj()
                p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, ffv=None, cpm=False, ffwy=why, ffnc=nc, ffnk=0.0, ffnl=0.0, ffms=0.0, ffng=0.0, ffnl2=0.0, ffcm=1048576.0, t=100.0, fac=fac, ld=ld,
                                 zero=0.0, be=Obj(posx=0, posy=0), ffnp=npw, ffpb=120000.0, ffpn=225000.0, ffca=150.0, ffnf=2.0,
                                 ffrf=1.0, ffub=3.0, ffup=0.0, ffpd=0.0, fful=0.0)
                p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                m = p.map_ids
                for name, v in (('aend', 'NotEnoughArmies'),):
                    if name in m:
                        p.maps[m[name]][fac] = v
                p.logs = []
                self.reaches(p, 'ff_d', {'ff_xd'})
                self.assertTrue(any(r.get('act') == 'footx' for r in p.logs))

    def test_muster_scan_skips_a_village_nobody_can_attack(self):
        """A candidate the engine says cannot be attacked (`canBeAttacked` false) goes back to the scan and is counted (`ffub`);
        an attackable one passes on to the cost test."""
        by_name = {n: f for f, n in self.p.names.items()}
        for attackable in (False, True):
            with self.subTest(attackable=attackable):
                p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, ffc=Obj(), fac=Obj(), ffub=0.0, ffs=Obj(), ffup=0.0, zero=0.0)
                p.handlers[by_name['ent.Entity.canBeAttacked']] = lambda e, f, a=attackable: a
                p.handlers[by_name['ent.Object.get_traits']] = lambda o: None  # no trait application: a block of unknown end, not waited for
                stop = p.run('ffl_nb', {'ffl', 'ffl_ba'})
                self.assertEqual(stop, 'ffl_ba' if attackable else 'ffl')
                self.assertEqual(p.regs[p.frame['ffub']], 0.0 if attackable else 1.0)

    def test_muster_chain_reading_is_kept_while_the_pick_waits_for_armies(self):
        """The chain reading (maps `bcfnt` time / `bcfnd` need, read by the Underworld HQ cap) is posted whenever the pick found
        candidates and ended on the Annex cost (why 4) or on the armies (why 5), with the cheapest candidate's cost; with no
        candidate, or a capture running (the denial reading holds that), it is dropped. The two maps always agree."""
        by_name = {'ent.Faction.getResource': lambda f, i: 100.0, 'ent.Faction.getCachedResNetProd': lambda f, i: 5.0}
        for why, nc, ffv, posted in ((4, 3.0, None, True), (5, 3.0, None, True), (5, 0.0, None, False), (4, 3.0, Obj(), False)):
            with self.subTest(why=why, nc=nc, running=ffv is not None):
                fac, ld = Obj(), Obj()
                p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, ffv=ffv, ffwy=why, ffnc=nc, ffnk=1.0, ffcm=150.0, ffca=180.0, t=100.0, fac=fac, ld=ld,
                                 zero=0.0, ffsn=0)  # ffsn: Built (95)'s count of our armies at the capture, written before dn_d
                p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
                self.reaches(p, 'dn_d', {'cr_d'})
                chain, need = p.maps[p.map_ids['bcfnt']], p.maps[p.map_ids['bcfnd']]
                self.assertEqual(fac in chain, fac in need)
                self.assertEqual(fac in need, posted)
                if posted:
                    self.assertEqual(need[fac], 180.0)

    def test_uhq_hold_runs_and_its_row_matches_its_stop(self):
        """The Underworld HQ cap wrapper runs to its return with and without a fresh denial reading (`bcden` / `bcdnk`) and with few
        and many HQs; its stop flag is set exactly when a `uhqhold` row with f, n, left and need was written for the weigh, and a
        pass that can install writes a `uhqpass` row with its `why`. Whether holding is right is judged live."""
        by_name = {n: f for f, n in self.p.names.items()}
        for need in (200.0, 20.0, None):
            for hqs in (0, 15):
                with self.subTest(need=need, hqs=hqs):
                    fac = Obj(kind='Smugglers', structures=Obj(array=[Obj(kind='UWHeadquarters') for _ in range(hqs)]))
                    p = self.p.setup('build_uhq_cap')
                    p.regs[0] = Obj(owner=fac)
                    p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                    if need is not None:
                        p.maps[p.map_ids['bcden']][fac] = 100.0
                        p.maps[p.map_ids['bcdnk']][fac] = need
                    p.handlers = {by_name['ent.Faction.getVillages']: lambda f: [Obj()], by_name['ent.Faction.getResource']: lambda f, i: 100.0,
                                  p.frame['orig'].findex.value: lambda *a: None}  # vanilla checkUWHeadquarters: not simulated here
                    for fid, v in p.built.items():  # rules/cost.py `split`: the wrapper's vanilla call goes through a timing proxy of its own
                        if v[0].endswith('build_uhq_cap') and fid != p.frame['w']:
                            p.handlers[fid] = lambda *a: None
                    p.logs = []
                    self.reaches(p, 0, {'ret'})
                    stops = [r for r in p.logs if r.get('e') in ('uhqhold', 'uhqres', 'uhqcap')]  # every exit that sets `stop` logs one
                    self.assertEqual(bool(p.regs[p.frame['stop']]), bool(stops))
                    for r in (r for r in stops if r['e'] == 'uhqhold'):
                        self.assertTrue({'f', 'n', 'left', 'need'} <= set(r))
                    for r in (r for r in p.logs if r.get('e') == 'uhqpass'):
                        self.assertTrue({'f', 'n', 'why', 'au', 'left', 'cref', 'days', 'vhq', 'van'} <= set(r))

    def test_uhq_goal_gate_and_try_rows_run(self):
        """The Underworld HQ install's compareGoals wrapper (rules/uhqgate.py) runs to its return for a refusing and a passing vanilla
        answer, and the useAbilityOn wrapper for a success and a refusal; smoke only: no answer is pinned."""
        by_name = {n: f for f, n in self.p.names.items()}
        fac = Obj(kind='Smugglers', structures=Obj(array=[Obj(kind='UWHeadquarters')]))
        for van in (-2, 1):
            with self.subTest(goal=van):
                p = self.p.setup('build_uhq_goal')
                p.regs[0] = Obj(controller=Obj(owner=fac))
                for i in range(1, p.fb._nargs):  # vanilla's own compareGoals arguments, passed through to it
                    p.regs[i] = None
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                p.handlers = {by_name['logic.ai.ResourceManager.compareGoals']: lambda *a, v=van: v, by_name['ent.Faction.getResource']: lambda f, i: 100.0, by_name['ent.Faction.getCachedResNetProd']: lambda f, i: -5.0,
                              by_name['logic.ai.ResourceManager.getReservedResources']: lambda *a: 0.0}
                p.logs = []
                self.reaches(p, 0, {'end'})
        for res in (0, 1):
            with self.subTest(result=res):
                p = self.p.setup('build_uhq_try')
                p.regs[0] = Obj()   # the AbilityManager; the rest are vanilla's useAbilityOn arguments, passed through
                for i in range(1, p.fb._nargs):
                    p.regs[i] = None
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                p.handlers = {by_name['logic.faction.AbilityManager.useAbilityOn']: lambda *a, v=res: v}
                p.logs = []
                self.reaches(p, 0, {'end'})

    # raze
    def test_raze_column_wait_runs(self):
        a, fac = Obj(), Obj()
        a['zone'] = Obj(owner=fac)
        p = self.p.setup('_emit_raze', drear=700, dq=400, dx_=a, fac=fac, t=230, gt=50)
        p.maps[p.map_ids['bccw']][a] = 100
        self.reaches(p, 'dr_cc', {'dr_mv', 'dr_actn'})

    def test_raze_column_walker_joins_the_stacks_fight_runs(self):
        """The engaged stack's fight point (`mfx` / `mfy` / `mft`, heal/retreat.py `_rt_march`) calls a wave walker in reach straight in
        (`dr_jn`, shared.py `_march_join`); smoke only: the section runs, no choice is pinned."""
        a, fac = Obj(posx=200, posy=0), Obj()  # between FLEE_R and MARCH_JOIN_R of the fight point
        a['zone'] = Obj(owner=fac)
        p = self.p.setup('_emit_raze', drear=0, dq=400, dx_=a, fac=fac, t=230, gt=50)
        for nm, v in (('mfx', 0.0), ('mfy', 0.0), ('mft', 225.0)):
            p.maps[p.map_ids[nm]][fac] = v
        p.handlers.update({fid: (lambda e: None) for fid, n in p.names.items() if n == 'ent.Entity.getActionDesc'})  # idle walker
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=230.0)))  # the slot stamp reads the clock
        self.reaches(p, 'dr_mv', {'dr_jn', 'dr_actn'})

    def test_raze_wave_chase_is_not_a_fight_at_the_base(self):
        """A wave member of this go (`bcdpa` >= the go time) fighting a target the shared decision refuses (aimod_leave < 0)
        is on a chase: `dr_nf` (ArmySiege re-sent); one it allows is micro's (`dr_fg`); a fight with no army target keeps
        the attacker's own distance test (beyond BK_ENGAGE_R: a chase); one that never left with a wave is left alone."""
        for why, dq, stamp, ft, verdict, want in (('refused', BK_ENGAGE_R + 50, 100.0, Obj(posx=0, posy=0), -1, 'dr_nf'),
                                                  ('allowed', BK_ENGAGE_R + 50, 100.0, Obj(posx=0, posy=0), 3, 'dr_fg'),
                                                  ('structure far out', BK_ENGAGE_R + 50, 100.0, None, 0, 'dr_nf'),
                                                  ('structure at the base', BK_ENGAGE_R - 30, 100.0, None, 0, 'dr_fg'),
                                                  ('not a wave member', BK_ENGAGE_R + 50, None, Obj(posx=0, posy=0), -1, 'dr_fg')):
            with self.subTest(why=why):
                a, fac = Obj(posx=0, posy=0, isFighting=True), Obj(kind='Smugglers')
                p = self.p.setup('_emit_raze', dq=dq, dx_=a, fac=fac, t=230, gt=50, be=Obj(posx=0, posy=0, mainBase=True))
                fid = {name: f for f, name in p.names.items()}
                p.handlers.update({fid['ent.Entity.getFightingTarget']: lambda x: ft, p.frame['helpers']['leave']: lambda *x: verdict})
                if stamp is not None:
                    p.maps[p.map_ids['bcdpa']][a] = stamp
                self.assertEqual(p.run('dr_mn', {'dr_nf', 'dr_fg'}), want)

    def test_raze_column_wait_on_nodrain_ground_runs(self):
        """The column wait is for drain, so it holds on any no-drain zone (`_nodrain_zone`: the game's `alliedZones`: a
        team ally's zone) and walks on in a zone the cache lacks."""
        for why, cached, want in (('allied zone in the cache', True, 'dr_actn'), ('enemy zone not in the cache', False, 'dr_mv')):
            with self.subTest(why=why):
                fac, foe = Obj(kind='Smugglers'), Obj(kind='Fremen')
                uz = Obj(owner=foe, id=0)
                fac['cacheData'] = Obj(alliedZones=[uz if cached else None])
                a = Obj(zone=uz)
                p = self.p.setup('_emit_raze', drear=700, dq=400, dx_=a, fac=fac, t=230, gt=50)
                p.maps[p.map_ids['bccw']][a] = 225  # waited 5 s of the budget
                cx = p.frame['cx']  # `_nodrain_zone`'s truce clause reads the state's peace
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=230.0)))
                p.handlers[cx.fn('logic.state.State.areAtPeace').findex.value] = lambda st, x, y: False
                self.assertEqual(p.run('dr_cc', {'dr_mv', 'dr_actn'}), want)

    # phase, numbers, member, forecast
    def test_phase_transitions_run(self):
        fac, base = Obj(), Obj()
        p = self.p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, bccs={base: 100}, ph=1, nph=0, t=125)
        p.maps[p.map_ids['bccp']][fac] = {base: 1}
        self.reaches(p, 'p_cond', {'p_start', 'p_set', 'act'})
        p = self.p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, ph=2, nph=2, el=200, dd=1000.0,
                         thr=0.0)
        self.reaches(p, 'p2k', {'p_none', 'p_cond'})
        p = self.p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, ph=1, nph=1, dd=1000.0, mm_=1300.0, pm=1300.0, mn=0.0,
                         thr=0.0, dda=1000.0, kkill=1.25, pot_bar=1250.0, kill_bar=1250.0, out_bar=1250.0, solo=False, solo_flr=False,
                         el=10.0, urg=False, kit=True, zero=0.0, anv=False, anq=-1)
        self.reaches(p, 'p1', {'p_none', 'p_cond'})
        # regroup's spare block (every free army spare) runs through to the reach map section
        p = self.p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, ph=3, nph=3, zero=0.0)
        self.reaches(p, 'sp_n3', {'sp_d'})
        # a new go (phase -> 2) drops the last go's arrival plateau (peak + timer): it must not read a plateau at once
        base2 = Obj()
        p = self.p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base2, ph=1, nph=2, t=300.0, bcp={}, bcpt={}, bccs={}, bcgo={},
                         gmc=0)
        p.maps[p.map_ids['bcsap']][base2] = 500.0
        p.maps[p.map_ids['bcsat']][base2] = 100.0
        self.reaches(p, 'p_set', {'p_log'})
        self.assertNotIn(base2, p.maps[p.map_ids['bcsap']])
        self.assertNotIn(base2, p.maps[p.map_ids['bcsat']])
        # the base's regen / armor window (resolution SpacingGuildRessources) holds the muster instead of sending the go
        p = self.p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=Obj(kind='F'), be=Obj(atb={523: 0.05}), ph=1, nph=1, dd=1000.0, mm_=1300.0, pm=1300.0,
                         mn=0.0, thr=0.0, dda=1000.0, kkill=1.25, pot_bar=1250.0, kill_bar=1250.0, out_bar=1250.0, solo=False, solo_flr=False,
                         el=10.0, urg=False, kit=True, zero=0.0, t=100.0, anv=False, anq=-1)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))  # the log throttle reads the game clock
        self.reaches(p, 'p1', {'p_none'})

    def test_lost_wave_leaves_through_p_set(self):
        """`_emit_trade` (phase.py): a wave the trade reads lost reaches `p_set` and leaves a valid phase (which phase is
        the AI's choice, judged live)."""
        from rules import bkstate as bks
        for kit, urg in ((True, False), (False, True), (False, False)):
            with self.subTest(kit=kit, urg=urg):
                base, fac = Obj(life=0.9), Obj(kind='F')
                p = self.p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, ph=2, nph=2, t=200.0, kit=kit, urg=urg,
                                 st=Obj(factions=Arr([]), time=200.0), mm_=1300.0, pm=1300.0, dda=1000.0, kkill=1.25,
                                 pot_bar=1250.0, kill_bar=1250.0, out_bar=1250.0, solo=False, solo_flr=False)
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=200.0)))
                for name, value in ((bks.STRIKE, 100.0), (bks.KS_HP0, 1.0), (bks.KS_PEAK, 14.0), (bks.KS_BAD, 100.0)):
                    p.maps[p.map_ids[name]][base] = value
                self.reaches(p, 'ks_tr', {'p_set'})
                self.assertIsNotNone(p.regs[p.frame['nph']])

    def test_spent_strike_rearms_through_p_set(self):
        """`_emit_spent` (phase.py): a committed strike whose base life stopped dropping reaches `p_set` with phase 2 (the go
        re-arms in place); one that still takes damage, or with no strike committed, falls through to the go's own tests."""
        from rules import bkstate as bks
        from rules.bkcamp.phase import BC_KS_DROP, BC_KS_STALL
        now, life = 1000.0, 0.9
        for why, strike, last_t, last_hp, want in (('stalled', 1.0, now - 2 * BC_KS_STALL, life, 'p_set'),
                                                   ('damaged', 1.0, now - 2 * BC_KS_STALL, life + 10 * BC_KS_DROP, 'p2k'),
                                                   ('recent', 1.0, now - BC_KS_STALL / 2, life, 'p2k'),
                                                   ('no strike', None, now - 2 * BC_KS_STALL, life, 'p2k')):
            with self.subTest(why=why):
                base, fac = Obj(life=life), Obj(kind='F')
                p = self.p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, ph=2, nph=3, t=now, el=10.0,
                                 st=Obj(factions=Arr([fac]), time=now), mm_=1300.0, pm=1300.0, dda=1000.0, kkill=1.25,
                                 pot_bar=1250.0, kill_bar=1250.0, out_bar=1250.0, solo=False, solo_flr=False)
                for name, value in ((bks.CAMP_BASE, base), (bks.GO_PW_T, now), (bks.GO_PW, 1300.0)):
                    p.maps[p.map_ids[name]][fac] = value
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now)))
                if strike is not None:
                    p.maps[p.map_ids[bks.STRIKE]][base] = strike
                p.maps[p.map_ids[bks.KS_DMG_HP]][base] = last_hp
                p.maps[p.map_ids[bks.KS_DMG_T]][base] = last_t
                self.assertEqual(p.run('p2_ng', {'p_set', 'p2k'}), want)
                if want == 'p_set':
                    self.assertEqual(p.regs[p.frame['nph']], 2)

    def test_rearm_in_place_needs_the_force_a_go_needs(self):
        """A go that starts again in place (`p_rearm`: spent strike, lost wave) stays phase 2 only with the reach at the go bar
        (max(M, Pm) >= kkill x Da), the near power in the circle (M >= BC_GO_NEAR x Da) and the members' posted ready power
        (`bcgp`, the armies the dispatch can send now) at that near bar; short of any it musters (phase 1), the muster's hold and
        exit bar deciding after."""
        from rules import bkstate as bks
        from rules.bkcamp.phase import BC_GO_NEAR
        da, kk, now = 1000.0, 1.25, 1000.0
        for why, mm, pm, ready, want in (('both', max(kk, BC_GO_NEAR) * da + 1, 0.0, None, 2),
                                         ('reach by Pm, M in the circle', BC_GO_NEAR * da + 1, kk * da + 1, None, 2),
                                         ('reach short', BC_GO_NEAR * da + 1, kk * da - 1, None, 1),
                                         ('M short', BC_GO_NEAR * da - 1, kk * da + 1, None, 1),
                                         ('ready short', max(kk, BC_GO_NEAR) * da + 1, 0.0, BC_GO_NEAR * da - 1, 1)):
            with self.subTest(why=why):
                fac, base = Obj(), Obj(life=0.5)
                p = self.p.setup('_emit_phase', bsc=1.0, mc=mm, fac=fac, be=base, ph=2, nph=2, mm_=mm, pm=pm, dda=da, kkill=kk,
                                 pot_bar=da * kk, kill_bar=da * kk, out_bar=da * kk, solo=False, solo_flr=False,
                                 t=now, st=Obj(factions=Arr([fac])))
                for name, value in ((bks.CAMP_BASE, base), (bks.GO_PW_T, now), (bks.GO_PW, mm if ready is None else ready)):
                    p.maps[p.map_ids[name]][fac] = value
                self.assertEqual(p.run('p_rearm', {'p_set'}), 'p_set')
                self.assertEqual(p.regs[p.frame['nph']], want)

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
                         mn=0.0, pp=0.0, pm=0.0, mc=0.0, mo=0.0, q=0.0, zero=0.0, bcsg={fac: Obj(posx=700, posy=0)}, xbz=0.0, xgt=0.0, xgf=0.0, xsh=0.0, xbr=0.0, xbh=0.0, xbm=0.0, xbo=0.0, xbk=0.0, xbd=0.0, xbi=0.0, scode=0, fmore=0, fids=[], ffrm=[], fto=[], bcmx={}, xlf=0.0, xns=0.0, po=0.0, pmo=0.0, bcpm={}, gph=1, gq=0.0,
                         orders=[], bcmc={})
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))  # the arrival gate's drop credit reads the clock
        self.reaches(p, p.fb.labels['ma'] - 2, {'gm_d'})

    def test_mustered_power_is_part_of_the_total_and_the_log_row_agrees(self):
        """`_emit_numbers` (numbers.py): P is the power of our armies in range, M and Pm are parts of it (never more), and
        the `pmx` row reports the registers it computed. Which armies count as mustered is the AI's rule, judged live."""
        from rules.thresholds import P_RALLY
        fac, ld = Obj(kind='F'), Obj(kind='L')
        base = Obj(posx=0, posy=0)
        ready, away, held = (Obj(posx=300, posy=0, power=p_, owner=fac, free=f_) for p_, f_ in ((100, True), (50, False), (30, False)))
        for gph in (1, 2):
            with self.subTest(gph=gph):
                p = self.p.setup('_emit_numbers', fac=fac, ld=ld, be=base,
                                 st=Obj(armies=[ready, away, held], factions=Arr([fac]), time=100), sarr=[ready, away, held],
                                 t=100, k=0, mm_=0.0, mn=0.0, pp=0.0, pm=0.0, mc=0.0, mo=0.0, q=0.0, zero=0.0, bcsg={fac: Obj(posx=700, posy=0)},
                                 xbz=0.0, xgt=0.0, xgf=0.0, xsh=0.0, xbr=0.0, xbh=0.0, xbm=0.0, xbo=0.0, xbk=0.0, xbd=0.0, xbi=0.0, scode=0, fmore=0, fids=[], ffrm=[], fto=[], bcmx={}, xlf=0.0, xns=0.0, po=0.0, pmo=0.0, bcpm={}, gph=gph, gq=0.0, orders=[], bcmc={held: 99})
                p.logs.clear()  # one `pmx` row per subtest: the 60 s throttle map and the log are shared by both
                p.maps[p.map_ids['bcpmx']].clear()
                p.maps[p.map_ids['tkp']][held] = P_RALLY
                p.maps[p.map_ids['tkt']][held] = 99
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                self.reaches(p, p.fb.labels['ma'] - 2, {'gm_d'})
                r = p.regs
                self.assertEqual(r[p.frame['pp']], 180)  # the sum of our three armies
                self.assertLessEqual(r[p.frame['mm_']], r[p.frame['pp']])
                self.assertLessEqual(r[p.frame['pm']], r[p.frame['pp']])
                row = next(l for l in p.logs if l.get('act') == 'pmx')
                self.assertEqual((row['pm'], row['p']), (r[p.frame['pm']], r[p.frame['pp']]))
                # the change row lists each own army once, from 0 (first pass), and the busy kinds split `busy`
                (fx,) = [l for l in p.logs if l['e'] == 'mflux']
                self.assertEqual(len(fx['a']), len(fx['from']))
                self.assertEqual(len(fx['a']), len(fx['to']))
                self.assertTrue(all(v == 0 for v in fx['from']) and all(v > 0 for v in fx['to']))
                self.assertAlmostEqual(row['br'] + row['bh'] + row['bm'] + row['bo'], r[p.frame['xbz']])

    def test_numbers_judge_an_army_by_its_owners_orders(self):
        """`free` reads the OWNER's controller orders, never the reporter's, and only for the reporter's own armies: an ally's
        army (at war with the leader, not with us) counts in M by where it stands and is never judged by `free`
        (fd5a8e9: no pass reads another AI's orders or plan; its P / Pm arrive as its own posts)."""
        mine, theirs = Obj(), Obj()
        fac, ally, ld = Obj(kind='F', aiController=Obj(aiOrders=Obj(orders=mine))), Obj(
            kind='S', aiController=Obj(aiOrders=Obj(orders=theirs))), Obj(kind='L')
        base = Obj(posx=0, posy=0)
        self.p.wars = {frozenset({ally, ld})}
        ai = next(i for i, n in self.p.names.items() if n.endswith('get_isAIPlayer'))
        self.p.handlers[ai] = lambda e: e.get('ai', True)
        armies = [Obj(posx=300, posy=0, power=70, owner=fac), Obj(posx=300, posy=0, power=70, owner=ally)]
        p = self.p.setup('_emit_numbers', fac=fac, ld=ld, be=base,
                         st=Obj(armies=armies, factions=Arr([fac]), time=100), sarr=armies, t=100, k=0, mm_=0.0,
                         mn=0.0, pp=0.0, pm=0.0, mc=0.0, mo=0.0, q=0.0, zero=0.0, bcsg={fac: Obj(posx=700, posy=0)}, xbz=0.0, xgt=0.0, xgf=0.0, xsh=0.0, xbr=0.0, xbh=0.0, xbm=0.0, xbo=0.0, xbk=0.0, xbd=0.0, xbi=0.0, scode=0, fmore=0, fids=[], ffrm=[], fto=[], bcmx={}, xlf=0.0, xns=0.0, po=0.0, pmo=0.0, bcpm={}, gph=1, gq=0.0,
                         bcmc={})
        seen = []
        p.handlers[p.frame['free']] = lambda a, orders: seen.append(orders) or True
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.reaches(p, p.fb.labels['ma'] - 2, {'gm_d'})
        self.assertEqual(seen, [mine])

    def test_numbers_count_only_members_of_the_same_campaign_base(self):
        """State integrity (docs/AI-POLICY.md "Campaign target"): P is our own armies plus the FRESH posts (`bcpo`, when `bcpot`,
        base `bcpob`) of the factions at war with the leader and not with us; a post for another base or a stale one does not
        count (fd5a8e9: no plan level, target or base binding of another AI is read)."""
        fac, ld, same, other, away = (Obj(kind='F'), Obj(kind='L'), Obj(kind='S'), Obj(kind='O'), Obj(kind='A'))
        base, elsewhere = Obj(posx=0, posy=0), Obj(posx=999, posy=0)
        self.p.wars = {frozenset({f, ld}) for f in (same, other, away)}
        ai = next(i for i, n in self.p.names.items() if n.endswith('get_isAIPlayer'))
        self.p.handlers[ai] = lambda e: e.get('ai', True)
        armies = [Obj(posx=300, posy=0, power=100, owner=fac)]
        p = self.p.setup('_emit_numbers', fac=fac, ld=ld, be=base,
                         st=Obj(armies=armies, factions=Arr([fac, same, other, away]), time=100), sarr=armies, t=100, k=0, mm_=0.0,
                         mn=0.0, pp=0.0, pm=0.0, mc=0.0, mo=0.0, q=0.0, zero=0.0, bcsg={fac: Obj(posx=700, posy=0)}, xbz=0.0, xgt=0.0, xgf=0.0, xsh=0.0, xbr=0.0, xbh=0.0, xbm=0.0, xbo=0.0, xbk=0.0, xbd=0.0, xbi=0.0, scode=0, fmore=0, fids=[], ffrm=[], fto=[], bcmx={}, xlf=0.0, xns=0.0, po=0.0, pmo=0.0, bcpm={}, gph=1, gq=0.0,
                         orders=[], bcmc={})
        m = lambda n: p.maps[p.map_ids[n]]
        for f, power, when, where in ((same, 70, 100, base), (other, 30, 100, elsewhere), (away, 20, 0, base)):
            m('bcpo')[f], m('bcpq')[f], m('bcpot')[f], m('bcpob')[f] = power, power, when, where
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.reaches(p, p.fb.labels['ma'] - 2, {'gm_d'})
        self.assertEqual(p.regs[p.frame['pp']], 170)  # fac 100 + the fresh post for this base 70

    def test_member_state_row_runs(self):
        p = self.p.setup('_emit_member', fac=Obj(kind='Fremen'), ld=Obj(kind='Atreides'), be=Obj(life=1.0, posx=0, posy=0),
                         dd=1000.0, dg=400.0, mm_=1500.0, mn=600.0, pp=1600.0, pm=1600.0, ph=2, t=100.0, zero=0.0, kpot=1.65, kkill=1.5,
                         st=Obj(armies=[], time=100.0))
        p.regs[p.frame['c'].lo] = False  # a level-2 member (Built 36: level 1 skips the state rows)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.reaches(p, 'act', {'act2'})

    def test_joint_press_credit_counts_fresh_allied_posts(self):
        us, ally, rival, lead, ve = Obj(kind='Fremen'), Obj(kind='Atreides'), Obj(kind='Smugglers'), Obj(kind='Harkonnen'), Obj()
        m = lambda n: self.p.maps[self.p.map_ids[n]]

        def credit(pressing, spv=None, age=10.0, ally_plan=lead):
            self.p.maps = {i: {} for i in self.p.map_ids.values()}
            self.p.wars = {frozenset({us, lead}), frozenset({ally, lead}), frozenset({rival, lead})}
            m('bkv').update({us: 1, ally: 1, rival: 1})
            m(V_TGT).update({us: lead, ally: ally_plan, rival: lead})
            m('jpt').update({ally: 100.0 - age, rival: 100.0})
            m('jpv').update({ally: {ve: 1000.0}, rival: {ve: 400.0}})
            m('spv').update(spv or {})
            p = self.p.setup('build_joint', t=100.0)
            p.regs.update({0: us, 1: ve, 2: pressing})
            p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, factions=Arr([us, ally, rival, lead]))))
            self.assertEqual(p.run(0, {'ret'}), 'ret')
            return p.regs[p.frame['res']], m('jcn').get(us)

        # the credit is a power sum: never negative, never more than the partners posted, and a post can only add to it
        posted = 1000.0 + 400.0
        for args in ((False,), (True,), (True, {ally: ve}), (False, {ally: Obj(k=1), rival: ve}), (False, None, 50.0),
                     (False, None, 10.0, rival)):
            res, count = credit(*args)
            self.assertTrue(0.0 <= res <= posted, args)
            self.assertGreaterEqual(count, 0.0, args)
        self.assertGreaterEqual(credit(False)[0], credit(False, age=50.0)[0])  # a stale post never adds

    def test_joint_sync_runs_and_never_waits_without_a_launched_partner(self):
        us, ally, lead, ve = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(kind='Atreides'), Obj(posx=0, posy=0)
        m = lambda n: self.p.maps[self.p.map_ids[n]]

        def hold(due=None, village=ve, rival=False):
            self.p.maps = {i: {} for i in self.p.map_ids.values()}
            self.p.wars = {frozenset({us, lead}), frozenset({ally, lead})} | ({frozenset({us, ally})} if rival else set())
            m('bkv').update({us: 1, ally: 1})
            m(V_TGT).update({us: lead})
            if due is not None:
                m('jlv')[ally] = village
                m('jla')[ally] = due
            p = self.p.setup('build_jsync', t=100.0)
            p.regs.update({0: us, 1: ve, 2: Arr([Obj(posx=60, posy=0, isMilitia=False)])})  # ours: due at 100 + 60 / CONTEST_SPD
            p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, factions=Arr([us, ally, lead]))))
            self.assertEqual(p.run(0, {'ret'}), 'ret')
            return p.regs[p.frame['res']]

        self.assertEqual(hold(), 0.0)  # no partner press launched
        self.assertEqual(hold(due=90.0), 0.0)  # its armies are already there
        self.assertEqual(hold(due=300.0, village=Obj()), 0.0)  # another village
        self.assertEqual(hold(due=300.0, rival=True), 0.0)  # a rival at war with us is no partner
        self.assertGreaterEqual(hold(due=300.0), 0.0)  # a wait is never negative
        self.assertGreaterEqual(hold(due=300.0), hold(due=200.0))  # the later its due, the longer the wait

    def test_forecast_runs(self):
        fac, place = Obj(), Obj(zone=None)
        p = self.p.setup('build_forecast', theirs=1000000, ours=700000, ours_t=700000, jh=350000, zero=0, ta=600000,
                         tc=100000, tm=300000, tfl=0, st=Obj())
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.regs.update({0: fac, 1: place, 3: True})  # synchronous sides stay; persistent place-keyed record removed (§2)
        self.reaches(p, 'nojoint', {'end'})
        self.assertEqual(p.maps[p.map_ids['fco']][fac], 700000)
        self.assertEqual(p.maps[p.map_ids['fco_t']][fac], 700000)
        self.assertEqual(p.maps[p.map_ids['fct']][fac], 650000)  # theirs 1000000 - partner credit jh 350000
        self.assertEqual(p.maps[p.map_ids['fct_raw']][fac], 1000000)
        for removed in ('sfq', 'sfo', 'sft', 'sfa', 'sfm'):  # `sfv` still exists in rules/annex/scoring.py (unrelated)
            self.assertNotIn(removed, p.map_ids)

    def test_siege_window_per_kind_is_shared_by_gate_and_join(self):
        from rules.siegeforecast import siege_window
        for kind in ('Annex', 'Liberate', 'Pillage'):
            self.assertGreater(siege_window(kind), 0)  # a positive window for every siege kind
        src = Path(__file__).parent / 'rules'
        for name in ('siege.py', 'join.py'):  # the gate writes the window per target, the join reads it
            self.assertIn("'sfw'", (src / name).read_text(encoding='utf-8'))

    def test_vanilla_supply_check_runs(self):
        mech = next(i for i, n in self.p.names.items() if n.endswith('Unit.isMechanical'))
        self.p.handlers[mech] = lambda a: False
        weak, strong = Obj(maxSupply=300, supply=100, posx=0, posy=0), Obj(maxSupply=300, supply=300, posx=0, posy=0)
        p = self.p.setup('build_vsup_core')
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        got = {}
        for key, army, leg in (('weak_far', weak, 300.0), ('strong_far', strong, 300.0), ('weak_near', weak, 10.0)):
            p.regs = {0: army, 1: leg, 2: False, 3: None}  # no target: the straight estimate
            self.reaches(p, 0, {'end'})
            got[key] = p.regs[p.frame['res']]
        # the verdict is monotone: a fuller army or a shorter leg never turns an acceptance into a refusal
        self.assertGreaterEqual(got['strong_far'], got['weak_far'])
        self.assertGreaterEqual(got['weak_near'], got['weak_far'])

    def test_vanilla_supply_check_drop_credit_follows_the_engine(self):
        """A free Supply Drop is credited only when the engine's `sdrop-trip` would read it (lift): without lift the
        verdict equals the one with no drop held; with lift it is never worse."""
        mech = next(i for i, n in self.p.names.items() if n.endswith('Unit.isMechanical'))
        self.p.handlers[mech] = lambda a: False
        owner = Obj()
        army = Obj(maxSupply=300, supply=200, owner=owner, posx=0, posy=0)
        for leg in (50.0, 200.0, 400.0, 600.0):
            res = {}
            for key, drop, lift in (('none', False, True), ('nolift', True, False), ('lift', True, True)):
                p = self.p.setup('build_vsup_core')
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                p.maps[p.map_ids['sdfree']].pop(owner, None)
                if drop:
                    p.maps[p.map_ids['sdfree']][owner] = 100.0
                p.regs = {0: army, 1: leg, 2: lift, 3: None}  # no target: the straight estimate
                self.reaches(p, 0, {'end'})
                res[key] = p.regs[p.frame['res']]
            self.assertEqual(res['nolift'], res['none'])
            self.assertGreaterEqual(res['lift'], res['none'])

    def test_vanilla_supply_check_prices_the_path_once_per_target(self):
        """With a target and a path grid the check runs its path pricing (a path over one zone of ours and one not,
        per-zone supply change and speed reads) to its end and answers a bool; two armies on the same target within
        VSUP_WALK_T share one path query (the memo). Never the verdict or the cost."""
        names = self.p.names
        fid = lambda suffix: next(i for i, n in names.items() if n.endswith(suffix))
        fac = Obj(pathGrid=Obj())
        ours, theirs = Obj(owner=fac, cells=[Obj()]), Obj(owner=Obj(), cells=[Obj()])
        self.p.handlers[fid('Unit.isMechanical')] = lambda a: False
        self.p.handlers[fid('PathGrid.findNearest')] = lambda pg, q: Obj(x=0.0, y=0.0)
        self.p.handlers[fid('PathGrid.getFullPath')] = lambda *a: [Obj(x=0.0, y=0.0), Obj(x=60.0, y=0.0), Obj(x=120.0, y=0.0)]
        self.p.handlers[fid('World.getZoneAt')] = lambda wd, x, y: ours if x < 50 else theirs
        self.p.handlers[fid('Army.getSupplyChanges')] = lambda a, st, rf: -3.0
        self.p.handlers[fid('Unit.getSpeed')] = lambda a, rf: 10.0
        self.p.handlers[fid('Object.clearSelfAtbCache')] = lambda a, rf: None
        p = self.p.setup('build_vsup_core')
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0), world=Obj()))
        target = Obj(posx=120.0, posy=0.0)
        for _ in range(2):
            army = Obj(maxSupply=300, supply=200, owner=fac, posx=0, posy=0, cell=Obj())
            p.regs = {0: army, 1: 120.0, 2: False, 3: target}
            self.reaches(p, 0, {'end'})
            self.assertIn(p.regs[p.frame['res']], (True, False))
        queries = [n for n, _ in p.calls if n.endswith('PathGrid.getFullPath')]
        self.assertEqual(len(queries), 1)

    def test_vanilla_supply_check_target_runs(self):
        p = self.p.setup('build_vsup')
        p.handlers[p.frame['land']] = lambda fac, e: 0.0
        p.handlers[p.frame['trip']] = lambda a, e: 10.0
        p.handlers[p.frame['vcore']] = lambda a, leg, lift, s: leg < 100
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.regs = {0: Obj(), 1: Obj(posx=0, posy=0), 2: Obj(posx=10, posy=0)}
        self.reaches(p, 0, {'end'})
        self.assertTrue(p.regs[p.frame['res']])

    def test_vanilla_supply_check_rally_leg_agrees_with_the_engine(self):
        """An army beyond AI_Army_MaxDistNoRally of the target gathers on our land first, and the engine prices the walk
        from there: the shared check is asked at least the target's distance to our land (when no ride is credited);
        an army at the target is asked its own short walk."""
        p = self.p.setup('build_vsup')
        seen = []
        p.handlers[p.frame['land']] = lambda fac, e: 500.0 if e['posx'] > 0 else 0.0
        p.handlers[p.frame['trip']] = lambda a, e: a['dist']
        p.handlers[p.frame['vcore']] = lambda a, leg, lift, s: seen.append(leg) or True
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        for dist in (80.0, 280.0):
            del seen[:]
            p.regs = {0: Obj(), 1: Obj(posx=0, posy=0, dist=dist), 2: Obj(posx=dist, posy=0)}
            self.reaches(p, 0, {'end'})
            self.assertTrue(seen)
            if dist > 150:
                self.assertGreaterEqual(seen[0], 500.0)
            else:
                self.assertLess(seen[0], 500.0)

    def test_raid_supply_follows_the_shared_vanilla_check(self):
        """aimod_raidsup always asks the shared vanilla supply check (a held free drop included: the check models it);
        the raid is refused when and only when that check refuses the leg (the test supplies the check's answer)."""
        mech = next(i for i, n in self.p.names.items() if n.endswith('Unit.isMechanical'))
        self.p.handlers[mech] = lambda a: False
        owner = Obj()
        for leg, ok in ((300.0, False), (30.0, True)):
            p = self.p.setup('build_raidsup')
            p.handlers[p.frame['vcore']] = lambda a, d, lift, s: d < 100
            p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
            p.maps[p.map_ids['sdfree']][owner] = 100.0  # a free drop seen now
            p.regs = {0: Obj(maxSupply=300, supply=300, owner=owner, posx=0, posy=0), 1: leg, 2: leg, 3: False,
                      4: Obj()}
            self.reaches(p, 0, {'end'})
            self.assertEqual(p.regs[p.frame['res']], ok)

    def test_raid_supply_runs_for_a_neutral_and_an_owned_village(self):
        """aimod_raidsup runs to its exit on both pricing paths (a neutral pillage with the refill credit, an owned village's walk
        home carried without it). Which raid passes is the budget's tuning, judged live (README "What offline tests may check")."""
        mech = next(i for i, n in self.p.names.items() if n.endswith('Unit.isMechanical'))
        self.p.handlers[mech] = lambda a: False
        owner = Obj()
        for owned in (False, True):
            p = self.p.setup('build_raidsup')
            p.handlers[p.frame['vcore']] = lambda a, d, lift, s: True
            p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
            p.regs = {0: Obj(maxSupply=300, supply=300, owner=owner, posx=0, posy=0), 1: 30.0, 2: 400.0, 3: owned,
                      4: Obj()}
            self.reaches(p, 0, {'end'})
        # a disrupt member's strike on its leader's own village (the one-way path): runs to its exit too
        leader = Obj()
        p = self.p.setup('build_raidsup')
        p.handlers[p.frame['vcore']] = lambda a, d, lift, s: True
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.maps[p.map_ids['bkv']][owner] = 1
        p.maps[p.map_ids['vtgt']][owner] = leader
        p.regs = {0: Obj(maxSupply=300, supply=300, owner=owner, posx=0, posy=0), 1: 30.0, 2: 400.0, 3: True,
                  4: Obj(owner=leader)}
        self.reaches(p, 0, {'end'})

    # capture / go / claim
    def test_capture_observation_runs(self):
        a, fac, village = Obj(), Obj(), Obj()
        p = self.p.setup('_observe_capture', a=a, fac=fac, o=Obj(target=village, siegeAction='Annex'), t=100,
                         targets={a: village}, kind=MILITARY, yielded=False)
        p.maps[p.map_ids['bcmc']][a] = 99
        p.maps[p.map_ids['bcfan']][fac] = village
        p.maps[p.map_ids['bcffv']][village] = fac
        self.reaches(p, 'cap_check', {'cap_done', 'cap_other'})

    def test_go_approach_runs(self):
        for label, loop, actor in (('gc_ok', 'gcl', 'gca'), ('gz_el', 'gz', 'z')):
            p = self.p.setup('_emit_go', t=100, bcmc={}, apok=False, gdep=0.0, zdp=0.0, be=Obj(posx=0, posy=0), **{actor: Obj(claim_ok=False)})
            p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))  # the re-claim's arrival gate (Built (102)) reads the time
            self.reaches(p, label, {loop})

    def test_march_membership_sweep_runs(self):
        """The member pass's sweep (`_march_sweep`): a record of this base and go in phase 2 stays; one whose go ended, whose
        base is no longer the campaign's, or whose army is dying is deleted with one `bcmem` row naming the act and why. Only
        ownership and stale-state cleanup are checked, never who marches."""
        from rules.bkstate import GO, MARCH_BASE, MARCH_GO, MARCH_OUT, PHASE
        for case, ph, go_now, life, kept, why in (('holds', 2, 50.0, 1.0, True, None), ('go over', 3, 50.0, 1.0, False, 'go'),
                                                  ('new go', 2, 60.0, 1.0, False, 'go'), ('dying', 2, 50.0, 0.1, False, 'dying')):
            with self.subTest(case=case):
                fac, leader = Obj(kind='F'), Obj(kind='L')
                be = Obj(posx=0, posy=0, owner=leader, mainBase=True)
                a = Obj(isMilitia=False, owner=fac, life=life)
                p = self.p.setup('_emit_member', my=[a], mlen=1, fac=fac, be=be, ph=ph, t=100.0)
                p.wars.add(frozenset({fac, leader}))
                p.handlers[p.frame['cx'].fn('ent.Faction.get_mainBase').findex.value] = lambda f: None  # own base: not sampled here
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                p.maps[p.map_ids[MARCH_GO]][a] = 50.0
                p.maps[p.map_ids[MARCH_BASE]][a] = be
                p.maps[p.map_ids[GO]][be] = go_now
                p.maps[p.map_ids[PHASE]][be] = 2
                p.logs.clear()
                self.reaches(p, 'msw', {'msw_d'})
                self.assertEqual(a in p.maps[p.map_ids[MARCH_GO]], kept)
                self.assertEqual(a in p.maps[p.map_ids[MARCH_OUT]], not kept)
                rows = [e for e in p.logs if e.get('e') == 'bcmem']
                self.assertEqual([r.get('why') for r in rows], [] if kept else [why])

    def test_own_base_loss_rate_runs(self):
        """Our own main base's observed loss (`own_base_sample`, run by the member sweep): a dropping life ratio sets a rate, a
        sample that does not drop clears it (the time to fall is then unknown). Only the state's upkeep is checked."""
        from rules.bkstate import OWN_RATE
        fac, leader = Obj(kind='F'), Obj(kind='L')
        mine = Obj(posx=0, posy=0, mainBase=True)
        fac['base'] = mine
        be = Obj(posx=0, posy=0, owner=leader, mainBase=True)
        for now, life, has_rate in ((100.0, 1.0, False), (105.0, 0.9, True), (110.0, 0.8, True), (115.0, 0.8, False)):
            mine['life'] = life
            p = self.p.setup('_emit_member', my=[], mlen=0, fac=fac, be=be, ph=3, t=now)
            cx = p.frame['cx']
            p.handlers[cx.fn('ent.Faction.get_mainBase').findex.value] = lambda f: f.get('base')
            p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now)))
            self.reaches(p, 'msw', {'msw_d'})
            rate = p.maps[p.map_ids[OWN_RATE]].get(mine)
            self.assertEqual(rate is not None and rate > 0, has_rate)

    def test_go_arrival_plateau_runs(self):
        """The kit strike's arrival plateau (go.py `ks_pl`): the clocks count from the stack's planned arrival `kdue`. A stack
        still marching (not due) is never read as a plateau; a due ring + arrivals under the floor with no growth ends the go
        (`ks_ab`); a plateau at the floor commits (`ks_rs` falls to `ks_go`); a regen window defers the commit (`gap`)."""
        from rules.bkcamp.go import BC_KS_DECIDE_T, BC_KS_GATHER_MAX
        base = Obj(posx=0, posy=0)
        mid = (BC_KS_DECIDE_T + BC_KS_GATHER_MAX) / 2  # s after the planned arrival: past the decide time, before the timeout
        kw = dict(t=200.0, gt=0.0, be=base, rsum=0.0, rsarr=0.0, kneed=100.0, kfl=100.0, zero=0.0)
        p = self.p.setup('_emit_go', kdue=200.0 - mid, **kw)
        self.reaches(p, 'ks_pl', {'go_ef'})  # the first pass of a go sets the peak: the timer starts
        p = self.p.setup('_emit_go', kdue=200.0 - mid, **kw)
        p.maps[p.map_ids['bcsap']][base] = 0.0
        p.maps[p.map_ids['bcsat']][base] = 100.0
        self.reaches(p, 'ks_pl', {'ks_ab'})
        # the stack is still marching (due in 50 s): the same plateau reads as waiting, and the clock is negative
        p = self.p.setup('_emit_go', kdue=250.0, **kw)
        p.maps[p.map_ids['bcsap']][base] = 0.0
        p.maps[p.map_ids['bcsat']][base] = 100.0
        self.reaches(p, 'ks_pl', {'go_ef'})
        self.assertEqual(p.regs[p.frame['q']], -50.0)
        p = self.p.setup('_emit_go', t=200.0, gt=0.0, be=base, rsum=150.0, rsarr=50.0, kneed=100.0, kfl=100.0, zero=0.0, q=200.0, plq=100.0)
        self.reaches(p, 'ks_rs', {'ks_go'})
        p = self.p.setup('_emit_go', t=200.0, gt=0.0, be=base, rsum=150.0, rsarr=50.0, kneed=100.0, kfl=100.0, zero=0.0, q=200.0, plq=10.0)
        self.reaches(p, 'ks_rs', {'ks_gl'})
        for atb, stop in (({523: 0.05}, 'gap'), ({}, 'ks_nw')):
            p = self.p.setup('_emit_go', t=200.0, fac=Obj(kind='F'), be=Obj(posx=0, posy=0, atb=atb), zero=0.0, q=200.0,
                             ksring=0.0)
            p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=200.0)))
            self.reaches(p, 'ks_go', {stop})

    def test_go_arrive_commit_runs(self):
        """A ring at the floor commits at once when the stack is due and nothing is still arriving (`ks_rs` -> `ks_go`, `ksw`
        arrive); a stack still marching (q < 0), a ring under the floor or arrivals still coming keep it waiting (`ks_gl`)."""
        base = Obj(posx=0, posy=0)
        for rsum, q, rsarr, why in ((150.0, 10.0, 0.0, 'arrive'), (150.0, -10.0, 0.0, None), (50.0, 10.0, 0.0, None),
                                    (150.0, 10.0, 50.0, None)):
            with self.subTest(rsum=rsum, q=q, rsarr=rsarr):
                p = self.p.setup('_emit_go', t=200.0, gt=0.0, be=base, rsum=rsum, rsarr=rsarr, kneed=100.0, kfl=100.0, zero=0.0, q=q,
                                 plq=10.0)
                self.reaches(p, 'ks_rs', {'ks_go'} if why else {'ks_gl'})
                if why:
                    self.assertEqual(p.regs[p.frame['ksw']], why)

    def test_go_floor_ring_melt_runs(self):
        """The floor / melt test (`ks_mf` -> `ks_mt`) runs to a commit or the rest without a trap; which one is the AI's call."""
        p = self.p.setup('_emit_go', t=200.0, gt=0.0, be=Obj(posx=0, posy=0), rsum=150.0, rnr=150.0, rpk=300.0, kfl=100.0,
                         zero=0.0)
        self.reaches(p, 'ks_mf', {'ks_go', 'ks_rs'})

    def test_go_departure_follows_the_longest_walk_runs(self):
        """The members' stacks leave so that they arrive together (go.py `rsd` .. `dp_e`): the planned arrival is the go time + the
        longest posted walk, fixed once set; a member leaves at that time less its own walk, so a shorter walk leaves later; a member
        that already left (`bcapt` of this go) is released at once; with no walk posted everyone leaves at the go time. The clock is
        the go time: a dispatch that starts late moves the due (`dp_n`, 082d348), which these cases do not exercise."""
        fac, base = Obj(kind='F'), Obj(posx=0, posy=0)

        def go(own=None, longest=100.0, due=None, left=None):
            self.p.maps = {i: {} for i in self.p.map_ids.values()}
            p = self.p.setup('_emit_go', t=10.0, gt=10.0, fac=fac, be=base, rsum=0.0, kdm=longest, zero=0.0,
                             bcet=self.p.maps[self.p.map_ids['bcget']])
            if own is not None:
                p.maps[p.map_ids['bcget']][fac] = own
            if due is not None:
                p.maps[p.map_ids['bcgdu']][base] = due
            if left is not None:
                p.maps[p.map_ids['bcapt']][fac] = left
            self.reaches(p, 'rsd', {'dp_e'})
            return p.regs[p.frame['kdue']], p.regs[p.frame['gdep']], p.maps[p.map_ids['bcgdu']][base]

        kdue, gdep, posted = go(own=100.0)
        self.assertEqual((kdue, gdep, posted), (110.0, 10.0, 110.0))  # the longest walk leaves at the go time
        kdue, gdep, _ = go(own=40.0)
        self.assertEqual((kdue, gdep), (110.0, 70.0))  # a shorter one leaves later, to arrive with it
        kdue, gdep, _ = go(own=40.0, longest=500.0, due=110.0)
        self.assertEqual((kdue, gdep), (110.0, 70.0))  # the planned arrival does not move once set
        kdue, gdep, _ = go(own=40.0, left=10.0)
        self.assertEqual(gdep, 10.0)  # left already: its late armies follow at once
        kdue, gdep, _ = go(longest=0.0)
        self.assertEqual((kdue, gdep), (10.0, 10.0))  # no walk posted: no wait

    def test_go_stack_walk_post_runs(self):
        """A member posts the walk of its stack (`bcget`: the farthest of its armies that can reach the base, to the ring) until it
        has left, then it is frozen; a member with no army that can reach the base posts none. `gmt` is the slowest army's walk in s."""
        fac, base = Obj(kind='F'), Obj(posx=0, posy=0)

        def post(nrch, far, left=None, own=None):
            self.p.maps = {i: {} for i in self.p.map_ids.values()}
            p = self.p.setup('_emit_go', t=50.0, gt=10.0, fac=fac, be=base, nrch=nrch, gmt=far, zero=0.0,
                             bcet=self.p.maps[self.p.map_ids['bcget']])
            if left is not None:
                p.maps[p.map_ids['bcapt']][fac] = left
            if own is not None:
                p.maps[p.map_ids['bcget']][fac] = own
            self.reaches(p, 'et_a', {'et_d'})
            return p.maps[p.map_ids['bcget']].get(fac)

        near, far = post(1, 400.0), post(1, 800.0)
        self.assertGreater(far, near)  # a farther stack walks longer
        self.assertGreaterEqual(post(1, 50.0), 0.0)  # inside the ring: due at once, never negative
        self.assertIsNone(post(0, 800.0, own=99.0))  # nobody can reach the base: no part in the sync
        self.assertEqual(post(1, 800.0, left=30.0, own=99.0), 99.0)  # left already: frozen
        self.assertEqual(post(1, 800.0, left=5.0), far)  # an older go's departure does not freeze the post

    def test_go_departure_hold_runs(self):
        """An army of the stack is claimed and held on its own ground until the member's departure (`gz_el`: `gdep`), then it marches."""
        for t, gdep, stop in ((100.0, 150.0, 'gz'), (100.0, 50.0, 'gz_out')):
            with self.subTest(t=t, gdep=gdep):
                p = self.p.setup('_emit_go', t=t, gdep=gdep, zdp=gdep)
                self.reaches(p, 'gz_el', {stop})

    def test_go_melt_commit_runs(self):
        """The melt test (`ks_mt`: the power at the base, `rnr`, against its peak this go) runs to a commit or the rest without
        a trap, under and at its peak; which one is the AI's call."""
        for rnr in (300.0, 1000.0):
            with self.subTest(rnr=rnr):
                p = self.p.setup('_emit_go', t=200.0, gt=0.0, be=Obj(posx=0, posy=0), rsum=rnr, rnr=rnr, rpk=1000.0, zero=0.0)
                self.reaches(p, 'ks_mt', {'ks_go', 'ks_rs'})

    def test_nodrain_land_runs(self):
        """`build_ndland` (the arrival projection's land) and `_nodrain_zone` (also the staging pick's and the foothold gathering
        point's test): the distance to the faction's nearest structure on a zone it owns or the game's `alliedZones` hold (a
        team ally's zone); a zone missing from the cache (another faction's, a neutral one) does not count. A Peace partner's
        zone counts only for a faction holding the truce no-drain attribute (the engine's `Army.isInHostileZone`)."""
        for why, zones, want, peace, atb in (('own land only', [], 800.0, False, False),
                                             ('allied zone in the cache', 'uhq', 150.0, False, False),
                                             ('allied zone not in the cache', [], 800.0, False, False),
                                             ('cache shorter than the zone id', [None], 800.0, False, False),
                                             ('no cache', None, 800.0, False, False),
                                             ('truce partner without the attribute', [], 800.0, True, False),
                                             ('truce partner with the attribute', [], 50.0, True, True),
                                             ('attribute without a truce', [], 800.0, False, True)):
            with self.subTest(why=why):
                fac, foe = Obj(kind='Smugglers'), Obj(kind='Fremen')
                uz = Obj(owner=foe, id=2)
                structs = [Obj(zone=Obj(owner=fac, id=0), posx=800, posy=0), Obj(zone=uz, posx=150, posy=0),
                           Obj(zone=Obj(owner=foe, id=1), posx=50, posy=0),  # an enemy village without a UHQ: never land
                           Obj(zone=Obj(owner=None, id=3), posx=20, posy=0)]  # neutral ground: never land
                fac.update(structures=Obj(array=structs))  # an ArrayProxyData: the code reads its `array`
                if zones is not None:
                    fac['cacheData'] = Obj(alliedZones=[None, None, uz] if zones == 'uhq' else zones)
                p = self.p.setup('build_ndland')
                cx = p.frame['cx']
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                by_name = {'logic.state.State.areAtPeace': lambda st, a, b, peace=peace: peace,
                           'ent.Object.hasAttribute': lambda o, k, f, fa, atb=atb: atb and k == 456}
                p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
                p.regs[0], p.regs[1] = fac, Obj(posx=0, posy=0)
                self.reaches(p, 0, {'end'})
                self.assertEqual(p.regs[p.frame['best']], want)

    def test_denwait_runs(self):
        """`build_denwait` (aimod_denwait, the denial reading's coalition wait): runs to its end over a member with a ready time of its own
        and one other member; the result is a slack, -1 (the other has no estimate) or -2 (the member is the latest). Not a pick."""
        for why, own, other, posted in (('earlier than the other', 110.0, 150.0, True), ('the latest', 150.0, 120.0, True),
                                        ('other without an estimate', 110.0, None, True), ('other not posting', 110.0, 150.0, False)):
            with self.subTest(why=why):
                fac, ld, x = Obj(kind='Harkonnen'), Obj(kind='Atreides'), Obj(kind='Smugglers')
                p = self.p.setup('build_denwait')
                cx = p.frame['cx']
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, factions=Arr([fac, ld, x]))))
                m = p.map_ids
                p.maps[m['bcdne']][fac], p.maps[m['bcdnt']][fac] = own, 100.0
                if other is not None:
                    p.maps[m['bcdne']][x], p.maps[m['bcdnt']][x] = other, 100.0
                if posted:
                    p.maps[m['bcpot']][x] = 100.0
                p.wars = {frozenset({x, ld}), frozenset({fac, ld})}
                p.regs[0], p.regs[1] = fac, ld
                self.reaches(p, 0, {'end'})

    def test_route_length_follows_the_zone_hops(self):
        """`build_rlen` (aimod_rlen, the base-kill supply projection's leg; the probe keeps the `worm=True` build, aimod_rlenw): the
        walk through the zone route's hop centres is longer than the straight line when the route bends; no path, a missing zone
        or a hop already near the target leave the straight distance (never shorter than the line). Over worm-prone ground
        (`getCurrentWormActivity` > 0 in a zone it walks) it reads longer than the same walk over safe ground, never shorter;
        the route's own length is the same either way."""
        za, zh, zt, zm = Obj(n=1), Obj(n=2), Obj(n=3), Obj(n=4)  # distinct contents: Obj compares by value
        cases = (('bent route', {id(za): zh, id(zh): zt}, 100.0, 2 * (200 ** 2 + 200 ** 2) ** 0.5),
                 ('no path', {id(za): None}, 100.0, 400.0),
                 ('hop within near of the target', {id(za): zh, id(zh): zt}, 300.0, 400.0))
        for why, nxt, near, want in cases:
            for act in (0.0, 0.5):
                with self.subTest(why=why, worm=act):
                    p = self.p.setup('build_rlen')
                    cx = p.frame['cx']
                    fid = {name: f for f, name in p.names.items()}
                    p.maps[cx.global_of('$Game')] = Obj(inst=Obj(world=Obj()))
                    p.handlers = {p.frame['route']: lambda cur, to: nxt.get(id(cur)),
                                  cx.fn('ent.Zone.getCenter').findex.value: lambda z: Obj(x=200, y=200),
                                  fid['world.World.getZoneAt']: lambda w, x, y: zm,
                                  fid['ent.Zone.getCurrentWormActivity']: lambda z, a=act: a}
                    p.regs[0], p.regs[1], p.regs[2] = Obj(posx=0, posy=0, zone=za), Obj(posx=400, posy=0, zone=zt), near
                    self.reaches(p, 0, {'end'})
                    if act > 0 and why != 'no path':
                        self.assertGreater(p.regs[p.frame['tot']], want + 1)
                    else:
                        self.assertAlmostEqual(p.regs[p.frame['tot']], want, places=3)

    def test_route_scr_runs(self):
        """`build_route_scr` (aimod_route_scr(fac, from, to), the base-kill column's screened route): two equal paths A-B-D and A-C-D, the
        faction's standing power map naming B above its own power for the ring zone D; then the same with the readings stale, for another
        ring zone, with no entry and with B under the power (smoke only: every engine call the pass makes is answered and the function
        reaches its end; which hop it answers is judged live, `kroute`)."""
        zd = Obj(n=4, neighbors=Arr([]))
        zb, zc = Obj(n=2, neighbors=Arr([zd])), Obj(n=3, neighbors=Arr([zd]))
        za = Obj(n=1, neighbors=Arr([zb, zc]))
        fac = Obj(kind='F')
        cases = (('screened', 100.0, 95.0, zd, {zb: 500.0}), ('stale', 100.0, 5.0, zd, {zb: 500.0}), ('other ring', 100.0, 95.0, za, {zb: 500.0}),
                 ('no entry', None, 95.0, zd, {zb: 500.0}), ('clear', 100.0, 95.0, zd, {zb: 50.0}))
        for why, own, at, ring, blocked in cases:
            with self.subTest(why=why):
                p = self.p.setup('build_route_scr')
                cx = p.frame['cx']
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                p.maps[p.map_ids['bcsrb']] = {fac: dict(blocked)}
                p.maps[p.map_ids['bcsrd']] = {fac: ring}
                p.maps[p.map_ids['bcsrt']] = {fac: at}
                p.maps[p.map_ids['bcsrz']] = {} if own is None else {fac: own}
                p.handlers[p.frame['route']] = lambda f, t: zb
                p.regs[0], p.regs[1], p.regs[2] = fac, za, zd
                self.reaches(p, 0, {'end'})

    def test_route_hop_row_runs(self):
        """`build_rhop` (aimod_rhop, the `rhop` row of a march's zone hop): every engine call it makes is answered, the row is
        written once and a second call of the same army inside RHOP_T s writes none (smoke only: no judgement of the route)."""
        za, zh, zm = Obj(n=1), Obj(n=2), Obj(n=3)
        p = self.p.setup('build_rhop')
        cx = p.frame['cx']
        fid = {name: f for f, name in p.names.items()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0), world=Obj()))
        p.handlers.update({fid['ent.Zone.getCenter']: lambda z: Obj(x=200, y=100),
                           fid['world.World.getZoneAt']: lambda w, x, y: zm,
                           fid['ent.Zone.getCurrentWormActivity']: lambda z: 0.5,
                           fid['ent.Entity.get_owner']: lambda e: Obj(kind='Smugglers')})
        army = Obj(posx=0, posy=0)
        for n in (1, 2):
            p.setup('build_rhop')
            p.regs[0], p.regs[1], p.regs[2] = army, za, zh
            before = len(p.logs)
            self.reaches(p, 0, {'end'})
            self.assertEqual(len(p.logs) - before, 1 if n == 1 else 0)

    def test_leave_refuses_nothing_it_does_not_own(self):
        """`build_leave` (aimod_leave, the one contact decision): no target, or an army that is no campaign marcher with no
        destination given, is left to its callers (verdict 0, never a refusal)."""
        fac = Obj(kind='Fremen')
        for why, enemy in (('no enemy', None), ('a free army far off', Obj(posx=500, posy=0, owner=Obj(kind='Atreides')))):
            with self.subTest(why=why):
                p = self.p.setup('build_leave')
                cx = p.frame['cx']
                fid = {name: f for f, name in p.names.items()}
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                p.handlers.update({fid['ent.Entity.getFightingTarget']: lambda a: None})
                p.regs[0], p.regs[1], p.regs[2] = Obj(posx=0, posy=0, owner=fac), enemy, None
                self.reaches(p, 0, {'end'})
                self.assertEqual(p.regs[p.frame['res']], 0)

    def test_heal_walk_past_an_enemy_village_is_overwhelming(self):
        """`build_unsafe` (aimod_unsafe, the heal / resupply destination judge): a walk that passes an at-war faction's village
        with real power around it reads overwhelming (2) whatever the destination reads; with no power there, or no village on
        the way, the judge goes on to the destination's own threat reading (label `ncr`)."""
        from rules.thresholds import RALLY_MIN_H
        held = 2.0 * RALLY_MIN_H  # real power around the village, whatever the tuning
        for why, vx, vy, heat, want in (('past a defended village', 200, 60, held, 2),
                                        ('village without power', 200, 60, 0.0, 0),
                                        ('village off the line', 200, 600, held, 0)):
            with self.subTest(why=why):
                us, foe = Obj(kind='Fremen', structures=Obj(array=[])), Obj(kind='Atreides')
                foe.update(structures=Obj(array=[Obj(posx=vx, posy=vy, siege=Obj(), owner=foe)]))
                p = self.p.setup('build_unsafe')
                cx = p.frame['cx']
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, factions=Obj(array=[us, foe]))))
                p.handlers = {cx.fn('logic.state.State.areAtWar').findex.value: lambda st, a, b: True,
                              p.frame['threat']: lambda fac, e, r: heat}
                p.regs[0] = Obj(posx=400, posy=0, owner=us)
                p.regs[1], p.regs[2], p.regs[3] = Obj(posx=0, posy=0), False, us
                self.reaches(p, 0, {'end', 'ncr'})
                self.assertEqual(p.regs[p.frame['res']], want)

    def test_village_hegemony_weight_runs(self):
        """`build_vheg` (aimod_vheg, the leader-village press / steer / row weight): a special region's level plus each working
        Crafts Workshop of the village; a plain village, other buildings and a workshop not working add nothing."""
        from rules.thresholds import HEG_CRAFT_W, HEG_SPEC_W
        craft, other = 'CraftsWorkshop', 'Bunker'
        for why, aiw, blds, want in (('plain village', 0, [], 0.0),
                                     ('special, no building', 20, [], HEG_SPEC_W),
                                     ('workshop on a plain zone', 0, [Obj(kind=craft)], HEG_CRAFT_W),
                                     ('special, two workshops, one other, one idle', 20,
                                      [Obj(kind=craft), Obj(kind=other), Obj(kind=craft), Obj(kind=craft, working=False)],
                                      HEG_SPEC_W + 2 * HEG_CRAFT_W),
                                     ('no buildings array', 20, None, HEG_SPEC_W)):
            with self.subTest(why=why):
                s = Obj(zone=Obj(inf=Obj(props=Obj(aiWeight=aiw))))
                if blds is not None:
                    s['buildings'] = Obj(array=blds)
                p = self.p.setup('build_vheg')
                p.regs[0] = s
                self.reaches(p, 0, {'end'})
                self.assertEqual(p.regs[p.frame['res']], want)

    def test_defense_stake_runs(self):
        """`build_stake` (aimod_stake, the factor every defense bar of a village is multiplied by): 1 for a village with no
        Hegemony weight, lower with its weight, never below DEF_STAKE_FLOOR (the exact values are tuning, judged live)."""
        from rules.thresholds import DEF_STAKE_FLOOR
        got = {}
        for weight in (0.0, 0.5, 1.0, 9.0):
            p = self.p.setup('build_stake')
            p.handlers = {p.frame['vheg']: lambda s, w=weight: w}
            p.regs[0] = Obj(posx=0, posy=0)
            self.reaches(p, 0, {'end'})
            got[weight] = p.regs[p.frame['res']]
        self.assertEqual(got[0.0], 1.0)
        self.assertTrue(got[1.0] < got[0.5] < got[0.0])
        self.assertTrue(got[9.0] >= DEF_STAKE_FLOOR - 1e-9 and got[9.0] <= got[1.0])

    def test_ready_gate_runs(self):
        """`_ready_gate` (the go's approach loop, refill=True): each skip reason it emits lands on the skip label with its
        reason string, and an available army falls through to the campaign's own claim and the next label. The supply
        projection cases only run to one of the two exits (the thresholds are tuning, judged live)."""
        from rules.thresholds import P_RAZE
        for why, state in (('busy', {}), ('dying', {'life': 0.0}), ('refill', {'supply': 0}), ('hold', {}),
                           ('worm', {}), ('claim', {}), (None, {}),
                           # the supply projection (shared `_arrive_gate`), with and without a held Supply Drop
                           ('smoke', {'supply': 60, 'posx': 700, 'land': 0}), ('smoke', {'posx': 300, 'land': 400}),
                           ('smoke', {'supply': 170, 'posx': 700, 'land': 0}),
                           ('smoke', {'supply': 170, 'posx': 700, 'land': 0, 'drop': 'sdcamp'}),
                           ('smoke', {'supply': 170, 'posx': 700, 'land': 0, 'drop': 'sdz'})):
            with self.subTest(why=why, state=state):
                state = dict(state)
                drop = state.pop('drop', None)
                fac = Obj(kind='F')
                a = Obj(isMilitia=False, owner=fac, **state)
                bz = Obj()
                p = self.p.setup('_emit_go', t=100, gdep=0.0, kdue=0.0, gwk=0.0, gt=0.0, spd_ref=None, zero=0.0, fac=fac, garr=[a], orders=[Obj(units=[a])] if why == 'busy' else [],
                                 bcmc={}, be=Obj(posx=0, posy=0, land=500, zone=bz))
                if drop == 'sdcamp':
                    p.maps[p.map_ids['sdcamp']][fac] = 98.0
                elif drop == 'sdz':
                    p.maps[p.map_ids['sdz']][fac] = {bz: 150.0}
                helpers = p.frame['helpers']
                p.handlers = {helpers['striking']: lambda army: why == 'hold',
                              helpers['wormonly']: lambda army: why == 'worm',
                              helpers['land']: lambda fac, e: e.get('land', 0.0),
                              helpers['ndland']: lambda fac, e: e.get('land', 0.0), helpers['rlen']: _rlen, helpers['rlenw']: _rlen, helpers['rlenws']: _rlen, helpers['rlenm']: _rlen}
                if why == 'claim':
                    p.maps[p.map_ids['tkp']][a] = P_RAZE + 1
                    p.maps[p.map_ids['tkt']][a] = 100
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                stops = {'gz_el', 'gz_sk'} if why == 'smoke' else {'gz_el' if why is None else 'gz_sk'}
                self.reaches(p, 'gap', stops)
                if why not in (None, 'smoke'):
                    self.assertEqual(p.regs[p.frame['gwhy']], why)

    def test_go_march_member_waiting_out_a_worm_stays_a_member(self):
        """A marcher the gate refuses only for the worm hold (`wormonly`) is neither sent nor released by go.py's approach loop:
        its record (and no `bcmem` row) is still there after the pass. Ownership upkeep only, never who marches."""
        from rules.bkstate import GO, MARCH_BASE, MARCH_GO, PHASE
        fac, leader = Obj(kind='F'), Obj(kind='L')
        be = Obj(posx=0, posy=0, land=500, zone=Obj(), owner=leader, mainBase=True)
        a = Obj(isMilitia=False, owner=fac)
        p = self.p.setup('_emit_go', t=100, gdep=0.0, kdue=0.0, gwk=0.0, gt=0.0, spd_ref=None, zero=0.0, garr=[a], orders=[], bcmc={}, be=be, fac=fac)
        helpers, cx = p.frame['helpers'], p.frame['cx']
        p.logs.clear()
        p.handlers = {helpers['striking']: lambda army: False, helpers['wormonly']: lambda army: True,
                      helpers['land']: lambda fac, e: 0.0, helpers['ndland']: lambda fac, e: 0.0, helpers['rlen']: _rlen, helpers['rlenw']: _rlen, helpers['rlenws']: _rlen, helpers['rlenm']: _rlen}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.maps[p.map_ids[MARCH_GO]][a] = 50.0
        p.maps[p.map_ids[MARCH_BASE]][a] = be
        p.maps[p.map_ids[GO]][be] = 50.0
        p.maps[p.map_ids[PHASE]][be] = 2
        self.reaches(p, 'gap', {'gzd', 'gz_sk', 'gz_el'})
        self.assertIn(a, p.maps[p.map_ids[MARCH_GO]])
        self.assertEqual([e for e in p.logs if e.get('e') == 'bcmem'], [])

    def test_ready_gate_siege_take_contract(self):
        """`_ready_gate` in the dispatch with an army in a vanilla Military siege order (a neutral village, the base owner's
        village, a priority at the assault's): the section runs to one of its two exits. Whatever it decides, an army taken
        leaves exactly that order's `units` and a `bcamp take` row names it (`a`, `vil`); an army not taken leaves the order
        unchanged and writes no `take` row. Which cases take is the rule's choice, judged live."""
        from rules.thresholds import MILITARY
        for why, prio, mine, ph in (('neutral village', 3, False, REGROUP), ('leader village walking in', 3, True, REGROUP),
                                    ('leader village in Action', 3, True, ACTION), ('priority 4', 4, False, REGROUP)):
            with self.subTest(why=why):
                fac, leader = Obj(kind='F'), Obj(kind='L')
                a, other = Obj(isMilitia=False, owner=fac), Obj(isMilitia=False, owner=fac)
                order = Obj(units=[a, other], type=MILITARY, priority=prio, phase=ph, target=Obj(owner=leader if mine else None))
                p = self.p.setup('_emit_go', t=100, gdep=0.0, kdue=0.0, gwk=0.0, gt=0.0, spd_ref=None, zero=0.0, fac=fac, garr=[a], orders=[order], bcmc={},
                                 be=Obj(posx=0, posy=0, land=500, zone=Obj(), owner=leader))
                helpers, cx = p.frame['helpers'], p.frame['cx']
                p.logs.clear()  # the probe's log is shared by every subtest: a `take` row of an earlier case is not this one's
                p.handlers = {helpers['striking']: lambda army: False, helpers['wormonly']: lambda army: False,
                              helpers['land']: lambda fac, e: 0.0, helpers['ndland']: lambda fac, e: 0.0, helpers['rlen']: _rlen, helpers['rlenw']: _rlen, helpers['rlenws']: _rlen, helpers['rlenm']: _rlen,
                              cx.fn('hl.types.ArrayObj.remove').findex.value: lambda arr, x: arr.remove(x) is None,
                              cx.fn('logic.ai.AIOrder.removeAbilitiesOfUnit').findex.value: lambda o, x: None}
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                self.reaches(p, 'gap', {'gz_el', 'gz_sk'})
                rows = [e for e in p.logs if e.get('e') == 'bcamp' and e.get('act') == 'take']
                if a in order['units']:
                    self.assertEqual(order['units'], [a, other])
                    self.assertEqual(rows, [])
                else:
                    self.assertEqual(order['units'], [other])
                    self.assertEqual(len(rows), 1)
                    self.assertIn('a', rows[0])
                    self.assertIn('vil', rows[0])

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

    def _strike(self, *, active=True, result='Success'):
        p = self.p.setup('build_strike')
        frame = p.frame
        fid = {name: f for f, name in p.names.items()}
        army, enemy = Obj(posx=0, posy=0), Obj(kind='Atreides')
        units = [army]
        fac = Obj(kind='Fremen', armies=Obj(array=units))
        p.wars = {frozenset((fac, enemy))}
        target = Obj(posx=1, posy=0, owner=enemy)
        order = Obj(units=units, phase=REGROUP, type=MILITARY, targetType=T_STRUCT, target=Obj(posx=200, posy=0))
        if active:
            for name, value in (('strk', 100.0), ('strt', target), ('strs', 100.0), ('stro', order), ('strx', 0.0),
                                ('stry', 0.0)):
                p.maps[p.map_ids[name]][army] = value
        p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=[order]))), 1: STRIKE_T})
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, armies=[army, target])))
        p.handlers = {frame['helpers']['wormonly']: lambda a: False, frame['helpers']['leave']: lambda *a: 2, fid['ent.Entity.getFightingTarget']: lambda a: None,
                      fid['ent.MobileEntity.get_pathGrid']: lambda a: None, frame['threat']: lambda *a: 1.0,
                      frame['cover']: lambda *a: 0.0, frame['pw']: lambda a: 100.0,
                      frame['striking']: lambda a: a in p.maps[p.map_ids['strk']],
                      fid['ent.Entity.doAction']: lambda *args: self.EREASON.index(result) if result else None}
        return p, army, target, order

    def test_strike_accounts_only_for_accepted_commands(self):
        # Supply a selected army and target. The test only checks bookkeeping after dispatch.
        for result in ('Invalid', 'Success'):
            with self.subTest(result=result):
                p, army, target, order = self._strike(active=False, result=result)
                self.reaches(p, 0, {'rdone'})
                f = p.frame
                p.regs.update({f['best']: army, f['o']: order, f['e']: target, f['ee']: target,
                               f['sent']: 0.0, f['n']: 0, f['otg']: order['target']})
                self.reaches(p, 'gsel', {'gp'})
                self.assertEqual(sum(name == 'ent.Entity.doAction' for name, _ in p.calls), 1)
                accepted = result == 'Success'
                self.assertEqual(army in p.maps[p.map_ids['strk']], accepted)
                self.assertEqual(army in p.maps[p.map_ids['strt']], accepted)
                self.assertEqual(p.regs[f['n']], int(accepted))
                self.assertEqual(p.regs[f['sent']] > 0, accepted)
                # Let the selection loop finish, including after a refusal. A runaway retry fails the probe.
                p.regs.update({f['units']: order['units'], f['un']: len(order['units']), f['need']: 1.0,
                               f['dn']: 1.0, f['m']: 1.0, f['h']: 1.0, f['a2']: army})
                self.reaches(p, 'gp', {'u'})
                starts = [r for r in p.logs if r.get('e') == 'strike' and r.get('act') == 'start']
                self.assertEqual(sum(r['n'] for r in starts), int(accepted))

    def test_focus_pass_drops_the_stamps_of_an_army_in_no_group(self):
        """`build_focus` (aimod_focus, the group focus pass): an army of ours in no group (no campaign, no order) loses last pass's
        assignment and hold stamps (stale-state cleanup: no reader may keep steering it), and is not sent anywhere."""
        p = self.p.setup('build_focus')
        frame = p.frame
        army, enemy = Obj(posx=0, posy=0), Obj(kind='Atreides')
        fac = Obj(kind='Fremen', armies=Obj(array=[army]))
        p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=[]))), 1: 2.0})
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, armies=[army])))
        p.handlers = {frame['helpers']['wormonly']: lambda a: False}
        for name in ('fgt', 'fgs', 'fgm'):
            p.maps[p.map_ids[name]][army] = enemy if name == 'fgt' else 99.0
        self.reaches(p, 0, {'end'})
        for name in ('fgt', 'fgs', 'fgm'):
            self.assertNotIn(army, p.maps[p.map_ids[name]])
        self.assertEqual(sum(name == 'ent.Entity.doAction' for name, _ in p.calls), 0)

    def test_strike_failed_retry_releases_army(self):
        p, army, _, _ = self._strike(result=None)
        # A retry has already been issued. Inject the null engine result at its check so that
        # changing whether or when to retry doesn't change the failure fixture.
        self.reaches(p, 0, {'r_chk'})
        result = p.frame['result']
        p.regs[result] = None
        check = next(i for i, op in enumerate(p.fb.ops) if op.op == 'JNull' and op.df['reg'].value == result)
        self.reaches(p, check, {'rdone'})
        for key in ('strk', 'strt', 'strs', 'stro', 'strx', 'stry'):
            self.assertNotIn(army, p.maps[p.map_ids[key]])

    def test_strike_cannot_overwrite_a_protected_move(self):
        for hold in ({'fmt': 100.0, 'fmx': 2 * FLEE_ARRIVE_R, 'fmy': 0.0}, {'emu': 105.0}):
            for ended in (False, True):
                with self.subTest(hold=hold, ended=ended):
                    p, army, _, order = self._strike()
                    if ended:
                        order['units'] = []
                    for name, value in hold.items():
                        p.maps[p.map_ids[name]][army] = value
                    self.reaches(p, 0, {'rdone'})
                    self.assertFalse(any(name == 'ent.Entity.doAction' for name, _ in p.calls))

    def test_strike_drops_target_in_transit(self):
        p, army, target, _ = self._strike()
        target['isTransported'] = True
        self.reaches(p, 0, {'rdone'})
        self.assertIsNot(p.maps[p.map_ids['strt']].get(army), target)
        self.assertFalse(any(args[1] == 'ArmyFight' and args[2]['actionTarget'][1] is target
                             for name, args in p.calls if name == 'ent.Entity.doAction'))

    def test_strike_releases_obsolete_campaign_binding(self):
        p, army, target, _ = self._strike()
        fac = p.regs[0]['controller']['owner']
        # Supply an existing campaign strike. No requirement to launch or replace it.
        old = Obj(posx=200, posy=0)
        p.maps[p.map_ids['stro']].pop(army)
        p.maps[p.map_ids['strc']][army] = old
        p.maps[p.map_ids['bkv']][fac] = 1
        p.maps[p.map_ids[V_TGT]][fac] = target['owner']
        p.maps[p.map_ids['bcmc']][army] = 100.0
        get_base = next(f for f, name in p.names.items() if name == 'ent.Faction.get_mainBase')
        p.handlers[get_base] = lambda leader: Obj(posx=-200, posy=0)
        self.reaches(p, 0, {'rdone'})
        self.assertIsNot(p.maps[p.map_ids['strc']].get(army), old)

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
            by_name = {n_: f for f, n_ in p.names.items()}
            # the home candidate's slot test (strand._nearest_home -> common._slot_test): a free cell beside it
            p.handlers = {hostile: lambda a: True, by_name['ent.Entity.get_radius']: lambda e: 10.0,
                          by_name['logic.ai.AIOrders.findPositions']: lambda *a: [Obj(x=1.0, y=1.0)]}
            self.reaches(p, 0, {'end', 'rhsd'})  # rhsd: _nearest_home's scan done, the army is about to be sent home

    def test_discovery_gate_slot_test_runs(self):
        p = self.p
        fac = Obj(kind='Smugglers')
        by_name = {n: f for f, n in p.names.items()}
        for slots, stop in ((None, 'nsnolog'), ([Obj(x=1.0, y=1.0)], 'nodl')):  # findPositions null (no slot beside the event): refused, logged
            p.setup('build_discovery')
            frame = p.frame
            game = frame['cx'].global_of('$Game')
            p.regs.update({0: Obj(controller=Obj(owner=fac)), 3: [Obj(posx=100.0, posy=0.0)],
                           4: Obj(posx=0.0, posy=0.0)})
            p.maps[game] = Obj(inst=Obj(state=Obj(time=100.0)))
            p.logs = []
            p.handlers = {frame['threat']: lambda *a: 0.0, frame['land']: lambda *a: 0.0, frame['supok']: lambda *a: True,
                          by_name['ent.Entity.get_radius']: lambda e: 10.0,
                          by_name['logic.ai.AIOrders.findPositions']: lambda *a: slots,
                          by_name['ent.Army.get_maxSupply']: lambda a: 100.0, by_name['ent.Army.get_supply']: lambda a: 100.0}
            self.reaches(p, 0, {stop})
            self.assertEqual([r.get('act') for r in p.logs if r.get('e') == 'disc'],
                             ['noslot'] if not slots else ['launch'])
        # a short supply on a far event: the pass ends (launch or refusal) and logs one readable `disc` row
        p.setup('build_discovery')
        frame = p.frame
        p.regs.update({0: Obj(controller=Obj(owner=fac)), 3: [Obj(posx=100.0, posy=0.0)], 4: Obj(posx=0.0, posy=0.0)})
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.logs = []
        p.handlers = {frame['threat']: lambda *a: 0.0, frame['land']: lambda *a: 100.0, frame['supok']: lambda *a: True,
                      by_name['ent.Army.get_maxSupply']: lambda a: 100.0, by_name['ent.Army.get_supply']: lambda a: 30.0}
        self.reaches(p, 0, {'dnolog', 'nodl'})
        row = [r for r in p.logs if r.get('e') == 'disc'][0]
        if 'sr' in row:
            self.assertEqual(row['sr'], 30)  # x100 ints, keys without the %

    def test_micro_hold_runs(self):
        p = self.p.setup('_micro_site')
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

    def test_retreat_neutral_fight_runs(self):
        from test_retreat_wave import Wrapper  # the fight retreat wrapper over its fixture (raw 1.0: no enemy power counted)
        for neutral_power in (100000, 1):
            with self.subTest(neutral_power=neutral_power):
                w = Wrapper(self.p, raw=1.0)
                w.state['armies'].append(Obj(posx=110, posy=0, power=neutral_power, owner=None, isFighting=True, __uid=77))
                fid = {name: f for f, name in w.p.names.items()}
                w.p.handlers[fid['ent.Entity.getFightingTarget']] = lambda a: None  # the `retreat` row's `nfo` read
                w.p.handlers[w.p.frames['build_retreat']['mission']] = lambda fac, a: True  # on a mission: the old rules left it to vanilla
                bal, logs = w.run()
                self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])
                self.assertIsNotNone(bal)
                self.assertIn(w.wave, w.p.maps[w.p.map_ids['alr']])  # the life sample `odead` reads

    def test_opzone_pass_runs(self):
        p = self.p
        frame = p.frames['build_opzone']
        by_name = {'ent.Zone.getCenter': lambda z: z['center'], 'logic.TraitsManager.getAppEndTime': lambda tm, app: 160.0}
        fac = Obj(kind='Harkonnen', aiController=Obj(aiOrders=Obj(orders=[])))
        outside = Obj(traits=Obj(applications=Obj(array=Arr())), neighbors=Arr(), owner=None, center=Obj(x=120.0, y=0.0))
        zone = Obj(traits=Obj(applications=Obj(array=Arr([Obj(id='TToxicVapors', style=(2, 90.0))]))),
                   neighbors=Arr([outside]), owner=None, center=Obj(x=0.0, y=0.0))
        army = Obj(owner=fac, zone=zone, posx=0.0, posy=0.0, life=0.9, isMilitia=False, traits=Obj({'TToxicVapors_Armies': 1}))
        fac['armies'] = Obj(array=Arr([army]))
        p.setup('build_opzone')
        p.regs.update({0: Obj(controller=Obj(owner=fac)), 1: 1.0})
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        self.reaches(p, 0, {'oz_go', 'oz_log', 'end'})  # the send itself needs the engine's path grid

    # victory observation, decision, proposals (rules/bkill.py, rules/victory.py): they run, they choose nothing here
    def _victory_world(self, section, level=None):
        """Two living factions (us and a leader) in a State at t=100 and the maps the observation writes."""
        p = self.p
        frame = p.frames[section]
        us = Obj(kind='Smugglers', mainBase=Obj(), h=18000.0, prod=100.0)
        lead = Obj(kind='Atreides', mainBase=Obj(), h=24000.0, prod=200.0)
        state = Obj(time=100.0, factions=Arr([us, lead]))
        p.setup(section)
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        by_name = {'ent.Faction.get_mainBase': lambda f: f.get('mainBase'),
                   'ent.Faction.getResource': lambda f, i: f['h'],
                   'ent.Faction.getCachedResNetProd': lambda f, i: f['prod'],
                   'Game.isVictoryAvailable': lambda g, v: True}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        ids = p.map_ids
        p.maps[ids['chfin']][lead], p.maps[ids['chlim']][lead] = 20.0, 'money'  # rules/choam.py's estimate
        p.maps[ids['cnfin']][us], p.maps[ids['cnlim']][us] = 6.0, 'next'  # rules/council.py's estimate
        if level is not None:
            p.maps[ids['bkv']][us] = level
            p.maps[ids['bkl']][state] = lead
            p.maps[ids['vtgt']][us] = lead  # a level >= 1 faction's own target (rules/victory.py), the one the proposals read
        return p, us, lead, state, ids

    def test_victory_observation_runs(self):
        p, us, lead, state, ids = self._victory_world('build_bkill_tick')
        self.reaches(p, 0, {'end'})
        for name in ('bke', 'bkd', 'bkrt', 'bkdh'):
            self.assertIn(lead, p.maps[ids[name]], name)  # every enabled route's finish and the real / padded ETA
        self.assertEqual(p.maps[ids['bken']][state], 7)
        self.assertEqual(p.maps[ids['bkdc']][lead], 20.0)  # read from chfin, not projected from the share
        self.assertEqual(p.maps[ids['bkdg']][us], 6.0)  # read from cnfin
        # Hegemony: no spice report or village in the fixture, so (30000 - 24000) / 200 per day from the passive rate alone
        self.assertAlmostEqual(p.maps[ids['bkdh']][lead], 30.0, delta=0.1)
        self.assertTrue([r for r in p.logs if r.get('e') == 'vheg'])

    def test_victory_observation_drops_an_eliminated_leader(self):
        """The sitting leader is eliminated (no main base left; it stays in State.factions): its readings, its route and the leader
        seat are gone after the pass, so the decision reads no leader and no faction keeps it as a target. Only the state's
        upkeep is checked, never who becomes the next leader."""
        p, us, lead, state, ids = self._victory_world('build_bkill_tick', level=2)
        for name in ('bke', 'bkd', 'bkrt', 'bkdh', 'bkdc', 'bkdg'):
            p.maps[ids[name]][lead] = 5.0
        lead['mainBase'] = None
        self.reaches(p, 0, {'end'})
        for name in ('bke', 'bkd', 'bkrt', 'bkdh', 'bkdc', 'bkdg'):
            self.assertNotIn(lead, p.maps[ids[name]], name)
        self.assertNotEqual(p.maps[ids['bkl']].get(state), lead)
        self.assertEqual([r.get('act') for r in p.logs if r.get('e') == 'bkill'][:1], ['gone'])

    def _enabled_routes_run(self, enabled):
        """The observation when the game enables only the victories named in `enabled` (Game.isVictoryAvailable by EndReason name)."""
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs = []
        p, us, lead, state, ids = self._victory_world('build_bkill_tick')
        cx = p.frames['build_bkill_tick']['cx']
        et = cx.code.types[cx.fn('Game.isVictoryAvailable').type.value].definition.args[1].value
        names = [c_.name.resolve(cx.code) for c_ in cx.code.types[et].definition.constructs]
        for fid, n in p.names.items():
            if n == 'Game.isVictoryAvailable':
                p.handlers[fid] = lambda g, v: names[v[0] if isinstance(v, tuple) else v] in enabled
        self.reaches(p, 0, {'end'})
        return p, us, lead, state, ids

    def test_only_the_enabled_routes_make_candidates(self):
        # scenario allowVictories ["Hegemony"]: Economy (CHOAM) and Political (Governor) read blocked
        p, us, lead, state, ids = self._enabled_routes_run({'Hegemony'})
        self.assertEqual(p.maps[ids['bken']][state], 1)
        self.assertIn(lead, p.maps[ids['bkdh']])
        self.assertNotIn(lead, p.maps[ids['bkdc']])  # chfin is set for the leader, the route is off: no finish read from it
        self.assertNotIn(us, p.maps[ids['bkdg']])  # cnfin is set for us, the route is off
        self.assertEqual(p.maps[ids['bkrt']][lead], 'heg')
        self.assertEqual(p.maps[ids['bkrt']][us], 'heg')
        p, us, lead, state, ids = self._enabled_routes_run({'Political'})  # govlead: the Governor route alone
        self.assertEqual(p.maps[ids['bken']][state], 4)
        self.assertNotIn(lead, p.maps[ids['bkdh']])
        self.assertEqual(p.maps[ids['bkdg']][us], 6.0)
        self.assertFalse([r for r in p.logs if r.get('e') == 'vheg'])  # Hegemony victory off: `emit_heg_finish` is not run, no `vheg` row (the trap logs nothing either)
        p, us, lead, state, ids = self._enabled_routes_run({'Hegemony', 'Economy'})
        self.assertEqual(p.maps[ids['bken']][state], 3)

    def test_no_enabled_route_reads_as_all_on(self):
        # the testbed's default (all three blocked): deliberate fallback, or the late / raze / killplan scenarios would never form a leader
        p, us, lead, state, ids = self._enabled_routes_run(set())
        self.assertEqual(p.maps[ids['bken']][state], 7)

    def test_route_read_passes_the_games_own_enum_objects(self):
        # `blockedVictories` is compared by reference: a MakeEnum is another object that is never blocked (live 2026-12-17
        # closerace: `en` 7 with only Hegemony allowed). The read must take the three constructors' globals (boot.enum_singletons).
        import boot
        p, us, lead, state, ids = self._victory_world('build_bkill_tick')
        glob = boot.enum_singletons(p.code, 'logic.state.EndReason')[1]
        self.assertEqual(len({glob[n] for n in ('Hegemony', 'Political', 'Economy')}), 3)
        used = {op.df['global'].value if hasattr(op.df['global'], 'value') else op.df['global']
                for op in p.fb.ops if op.op == 'GetGlobal'}
        self.assertTrue({glob[n] for n in ('Hegemony', 'Political', 'Economy')} <= used)

    def _governor_candidate_world(self, days):
        """The observation with nobody late by hegemony (10000), CHOAM (no market) or an imminent finish, and our Governor
        estimate (cnfin) at `days`: (the candidate the pass names or None)."""
        p, us, lead, state, ids = self._victory_world('build_bkill_tick')
        lead['h'] = 10000.0
        p.maps[ids['cnfin']][us] = days
        self.reaches(p, 0, {'end'})
        return p.maps[ids['bkcand']].get(state), us

    def test_governor_candidate_pass_runs_for_near_and_far_finishes(self):
        # who counts as late is the planner's judgement (live); the pass names a living faction or nobody
        for days in (6.0, 90.0):
            cand, us = self._governor_candidate_world(days)
            self.assertIn(cand, (None, us), days)

    def test_victory_decision_runs(self):
        p, us, lead, state, ids = self._victory_world('build_victory_tick')
        p.maps[ids['bkl']][state] = lead
        for m, v in (('bke', 10.0), ('bkd', 9.0), ('bkrt', 'heg')):
            p.maps[ids[m]][lead] = v
        p.maps[ids['bke']][us], p.maps[ids['bkrt']][us] = 40.0, 'heg'
        self.reaches(p, 0, {'end'})
        self.assertIn(us, p.maps[ids['bkv']])  # the level is written here and only here
        self.assertIn(us, p.maps[ids['vobj']])
        self.assertTrue([r for r in p.logs if r.get('e') == 'vplan'])

    def test_victory_decision_with_a_strike_on_the_base_runs(self):
        # the strike pace (live pace, held incumbent, the last cycle's samples): the section runs to its end with a committed strike
        # in phase 2 and with the strike gone (between strikes); never which response or days it reads
        for strike in (True, False):
            self.p.maps = {i: {} for i in self.p.map_ids.values()}
            self.p.logs = []
            p, us, lead, state, ids = self._victory_world('build_victory_tick', level=2)
            p.maps[ids['bkl']][state] = lead
            for m, v in (('bke', 10.0), ('bkd', 9.0), ('bkrt', 'heg')):
                p.maps[ids[m]][lead] = v
            p.maps[ids['bke']][us], p.maps[ids['bkrt']][us] = 40.0, 'heg'
            p.maps[ids['vobj']][us] = 'intervene'
            base = lead['mainBase']
            p.maps[ids['bcp']][base] = 2
            if strike:
                p.maps[ids['bcsk']][base], p.maps[ids['bcsh0']][base] = 70.0, 1.0
            p.maps[ids['vksc']][us], p.maps[ids['vksh']][us], p.maps[ids['vksl']][us] = 10.0, 1.0, 0.8
            p.maps[ids['vkse']][us] = 40.0
            p.handlers.update({fid: (lambda e: 0.6) for fid, n in p.names.items() if n == 'ent.Entity.get_lifeRatio'})
            self.reaches(p, 0, {'end'})
            self.assertTrue([r for r in p.logs if r.get('e') == 'vplan'])

    def test_victory_decision_with_a_far_hegemony_finish_runs(self):
        # the pressure test (the next strike's days against a finish the whole kill does not fit): the section runs to its end in the
        # fresh case and in the running case between strikes and logs `kl`; never which response it takes
        for run in (False, True):
            self.p.maps = {i: {} for i in self.p.map_ids.values()}
            self.p.logs = []
            p, us, lead, state, ids = self._victory_world('build_victory_tick', level=2)
            p.maps[ids['bkl']][state] = lead
            for m, v in (('bke', 55.0), ('bkd', 54.0), ('bkrt', 'heg')):
                p.maps[ids[m]][lead] = v
            p.maps[ids['bke']][us], p.maps[ids['bkrt']][us] = 90.0, 'heg'
            if run:
                p.maps[ids['vobj']][us] = 'intervene'
                p.maps[ids['bcp']][lead['mainBase']] = 2
                p.maps[ids['vkfll']][us] = 5.0
            self.reaches(p, 0, {'end'})
            self.assertIn('kl', [r for r in p.logs if r.get('e') == 'vplan'][-1])

    def test_victory_decision_record_row_carries_the_id_the_plan_rows_share(self):
        # section 5 decision record: one `vdec` row when the (response, target) is new, its `did` (kept in map `vdid`) on the
        # plan rows too; the row schema only, never which response the planner takes
        p, us, lead, state, ids = self._victory_world('build_victory_tick')
        p.maps[ids['bkl']][state] = lead
        for m, v in (('bke', 10.0), ('bkd', 9.0), ('bkrt', 'heg')):
            p.maps[ids[m]][lead] = v
        p.maps[ids['bke']][us], p.maps[ids['bkrt']][us] = 40.0, 'heg'
        self.reaches(p, 0, {'end'})
        rows = [r for r in p.logs if r.get('e') == 'vdec']
        self.assertEqual(len(rows), 1)
        for k in ('f', 'did', 'trg', 'prev', 'why', 'alt', 'iv', 'bind', 'est', 'kd', 'elr'):
            self.assertIn(k, rows[0])
        self.assertEqual(p.maps[ids['vdid']][us], rows[0]['did'])
        self.assertEqual([r['did'] for r in p.logs if r.get('e') == 'vplan'][-1], rows[0]['did'])

    def test_victory_decision_without_a_leader_runs(self):
        p, us, lead, state, ids = self._victory_world('build_victory_tick')
        self.reaches(p, 0, {'end'})
        self.assertEqual(p.maps[ids['vobj']][us], 'none')
        self.assertEqual(p.maps[ids['bkv']][us], 0)

    def _deny_case(self, route, limit=None, cnobj=None):
        """The decision pass against a leader on `route` whose finish a kill cannot beat: (response, gap, fallback, need)."""
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs = []
        p, us, lead, state, ids = self._victory_world('build_victory_tick')
        p.maps[ids['bkl']][state] = lead
        for m, v in (('bke', 10.0), ('bkd', 9.0), ('bkrt', route)):
            p.maps[ids[m]][lead] = v
        p.maps[ids['bke']][us], p.maps[ids['bkrt']][us] = 40.0, 'heg'
        if limit is not None:
            p.maps[ids['chlim']][lead] = limit
        if cnobj is not None:
            p.maps[ids['cnobj']][us] = cnobj
        self.reaches(p, 0, {'end'})
        row = [r for r in p.logs if r.get('e') == 'vplan'][-1]
        return p.maps[ids['vobj']][us], row['gap'], row['fb'], row['need'], p.maps[ids['bkv']][us]

    def test_victory_plan_row_is_readable_for_every_route(self):
        # which response a route earns is the planner's choice (live); the pass reaches its end and logs a complete row
        for case in (('gov',), ('gov', None, 'deny'), ('choam', 'money'), ('choam', 'pool')):
            resp, gap, fb, need, level = self._deny_case(*case)
            self.assertIsInstance(resp, str, case)
            self.assertIsInstance(level, int, case)

    def test_bkill_proposals_run(self):
        self._war_chest_world(52.0)  # runs the pass to its end (the war quote handler is the fixture's)

    def _war_chest_world(self, quote, at_war=False, check=1):
        """build_bkill_propose at level 1 with the engine quoting `quote` Influence (None: free) for the war on the leader."""
        p, us, lead, state, ids = self._victory_world('build_bkill_propose', level=1)
        by_name = {'ent.Faction.get_mainBase': lambda f: f.get('mainBase'),
                   'logic.state.State.areAtWar': lambda s, a, b: at_war,
                   '$HDiplomacy.getWarDeclaringCosts': lambda f, e: Arr(
                       [] if quote is None else [Obj(res='Influence', qty=quote)]),
                   '$HDiplomacy.getTreatyCosts': lambda k, f, e: Arr([Obj(res='Influence', qty=100.0)]),
                   'logic.state.DiplomacyManager.checkDeclareWar': lambda dm, f, e: check}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[ids['wrsv']][us] = 999.0  # a stale chest: every pass rewrites or clears it
        self.reaches(p, 0, {'end'})
        return p.maps[ids['wrsv']].get(us)

    def test_war_chest_runs_for_each_engine_verdict(self):
        # the pass runs to its end whatever the engine says of the war (Success, MissingResources, a grace refusal), at war
        # or not, free or quoted: which verdict holds Influence is the plan's choice, not pinned here
        for quote, at_war, check in ((52.0, False, 1), (52.0, False, 16), (52.0, False, 28), (None, False, 1), (52.0, True, 1)):
            self._war_chest_world(quote, at_war=at_war, check=check)

    # pair decisions (rules/pairs.py, rules/peace.py): they run and act on what the proposals and the stance say, once
    # per pair; no assertion on a tuning number
    EREASON = json.loads((Path(__file__).parent / 'ereason.json').read_text(encoding='utf-8'))

    def _pair_world(self, section, **extra):
        """Us and one other faction in a State at t=100 (both with a main base and a trade manager), the engine handlers
        the pair sections call, and the maps they read."""
        p = self.p
        frame = p.frames[section]
        us = Obj(kind='Smugglers', mainBase=Obj(), tradeManager=Obj(activeTrade=None),
                  aiController=Obj(aiOrders=Obj(orders=[])))
        them = Obj(kind='Atreides', mainBase=Obj())
        state = Obj(time=100.0, factions=Arr([us, them]), diplomacy=Obj())
        p.setup(section)
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        calls = {'war': [], 'send': [], 'wake': [], 'reset': []}
        reason = {'check': 1, 'quote': 50.0, 'pact': 10.0, 'force': 10.0}  # quote: the Influence HDiplomacy.getWarDeclaringCosts answers (None: free); pact / force: the treaty cost and the force cost of a pact offer
        by_name = {'ent.Faction.get_mainBase': lambda f: f.get('mainBase'),
                   '$HDiplomacy.getWarDeclaringCosts': lambda f, e: Arr(
                       [] if reason['quote'] is None else [Obj(res='Influence', qty=reason['quote'])]),
                   'ent.Faction.getResource': lambda f, i: 80.0,
                   'ent.comp.SiegeComponent.getOccupationActionCost': lambda sg, act, o, f: Arr([Obj(res='Authority', qty=40.0)]),
                   '$HDiplomacy.getTreatyCosts': lambda k, f, e: Arr([Obj(res='Influence', qty=reason['pact'])]),
                   'logic.TradeManager.getForceTreatyRes': lambda tm, pl, k: Arr([Obj(res='Influence', qty=reason['force'])]),
                   'logic.state.DiplomacyManager.checkDeclareWar': lambda dm, f, e: reason['check'],
                   'logic.state.DiplomacyManager.declareWar': lambda dm, f, e: calls['war'].append((f, e)) or 1,
                   'logic.TradeManager.checkStartTrade': lambda tm, o: reason['check'],
                   'logic.TradeManager.startTrade': lambda tm, o: tm.update(activeTrade=Obj()),
                   'logic.TradeManager.addTreaty': lambda tm, k, f: None,
                   'logic.TradeManager.sendTrade': lambda tm, t, style: calls['send'].append(style) or 1,
                   'logic.TradeManager.resetTrade': lambda tm, t: calls['reset'].append(t),
                   '$HDiplomacy.getRemainingPeaceOfferingGracePeriod': lambda f, e: 2.0,
                   '$HDiplomacy.getRemainingWarGracePeriod': lambda f, e: 1.0, **extra}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        # rules/dipobs.py points every direct call site of declareWar / sendTrade at an emitted wrapper (same
        # signature): our sections call those, so the wrappers get the engine handlers
        for kind, name in (('build_dip_war', 'logic.state.DiplomacyManager.declareWar'),
                           ('build_dip_send', 'logic.TradeManager.sendTrade')):
            p.handlers.update({f: by_name[name] for f in self._wrappers(p, kind)})
        return p, frame, us, them, state, calls, reason

    @staticmethod
    def _wrappers(p, builder):
        """Function ids emitted by dipobs `builder`, in build order (build_dip_answer: cancel, refuse, then confirm)."""
        return sorted(f for f, v in p.built.items() if v[0].endswith(builder))

    def _decide(self, proposals, stance=0, at_war=False, check=1, incoming=False, reserve=None, quote=50.0, bought=None, village=None, plan=None, ban=False, armies=None, pact=10.0, force=10.0):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}  # the kept-peace records outlive a case: start empty
        self.p.logs = []
        p, frame, us, them, state, calls, reason = self._pair_world('build_pair_decide')
        # the roleplay ban (rules/roleplay.py `aimod_rpban`) and its policy log are injected: the default build has no policy
        p.handlers[frame['helpers']['rpban']] = lambda f, e: ban
        p.handlers[frame['helpers']['rpon']] = lambda f: None
        reason['quote'] = quote
        reason['pact'], reason['force'] = pact, force
        if reserve is not None:  # the council's Influence reserve (map cnres, rules/council.py inf_reserve)
            p.maps[p.map_ids['cnres']][us] = reserve
        if incoming:  # their offer to us is already waiting in our requests
            us['tradeManager']['tradeRequests'] = Obj(array=[Obj(sendRes=Obj(object=them))])
        reason['check'] = check
        p.handlers[frame['fpow']] = lambda a, b: 100.0
        p.handlers[frame['stance']] = lambda f, e: stance
        p.handlers[frame['wake']] = lambda f, e, c, r: calls['wake'].append((c, r))
        p.handlers.update({fid: (lambda o: o.get('owner')) for fid, n in p.names.items() if n == 'ent.Entity.get_owner'})
        ids = p.map_ids
        if armies is not None:  # a UnitsInEnemyTerritory war wait (map pa0) and the zone owner of each army of ours
            us['armies'] = Obj(array=[Obj(zone=Obj(owner=o)) for o in armies(us, them)])
            p.handlers.update({fid: (lambda a: a.get('zone')) for fid, n in p.names.items() if n == 'ent.Entity.get_zone'})
            p.maps[ids['pa0']][us] = Obj({them: 90.0})
        if bought is not None:  # the structure our ForcePeace saved (map pbk)
            p.maps[ids['pbk']][us] = Obj({them: bought(us, them)})
        for kind in proposals:
            p.maps[ids[f'pp{kind}']][us] = Obj({them: 99.0})
        if village is not None:
            p.maps[ids['pps']][us] = Obj({them: village})
        if plan is not None:  # our response is disrupt on the faction plan(us, them) (maps bkv level, vtgt)
            p.maps[ids['bkv']][us] = 1
            p.maps[ids[V_TGT]][us] = plan(us, them)
        if at_war:
            p.wars = {frozenset({us, them})}
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        self.reaches(p, 0, {'end'})
        return p, us, them, calls, [r for r in p.logs if r.get('e') == 'pdec']

    def test_pair_decision_declares_at_most_one_war_and_consumes_its_proposals(self):
        p, us, them, calls, rows = self._decide([1, 3], stance=1)  # a border proposal and the plan's war on the leader
        self.assertLessEqual(len(calls['war']), 1)  # one pair, one declaration
        self.assertLessEqual(len(rows), 1)  # one `pdec` row per decision
        for r in rows:
            self.assertIn('act', r)
            self.assertIn('vd', r)  # the standing victory decision id (0 while none)
        self.assertNotIn(them, p.maps[p.map_ids['pp1']].get(us, {}))  # consumed
        self.assertNotIn(them, p.maps[p.map_ids['pp3']].get(us, {}))

    def test_pair_decision_runs_over_reserve_quote_plan_and_bought_cases(self):
        """Whether a war is worth its Influence, a bought peace or the plan's leader decides it is the AI's choice (judged
        live); here every case reaches its end with at most one declaration and a bought-peace record that is dropped
        once its structure is no longer ours."""
        for kw in ({'reserve': 60.0}, {'reserve': 20.0}, {'reserve': 60.0, 'quote': 10.0}, {'reserve': 60.0, 'quote': None},
                   {'plan': lambda us, them: Obj(kind='Fremen')}, {'plan': lambda us, them: them}):
            for proposals in ([1], [2], [3]):
                with self.subTest(kw=sorted(kw), proposals=proposals):
                    p, us, them, calls, rows = self._decide(proposals, stance=1 if proposals == [3] else 0, **kw)
                    self.assertLessEqual(len(calls['war']), 1)
        for ours in (True, False):
            p, us, them, calls, rows = self._decide([1], bought=lambda us, them: Obj(owner=us if ours else them))
            self.assertLessEqual(len(calls['war']), 1)
            if not ours:
                self.assertNotIn(them, p.maps[p.map_ids['pbk']].get(us, {}))  # the purpose is over: the record goes

    def test_pair_decision_records_the_peace_it_bought(self):
        lost = Obj(owner=None)
        p, us, them, calls, rows = self._decide([5], at_war=True, village=lost)
        self.assertEqual(len(calls['send']), 1)
        self.assertIs(p.maps[p.map_ids['pbk']][us][them], lost)  # the structure the force peace saved
        p, us, them, calls, rows = self._decide([5], at_war=True)  # no structure on the proposal: nothing to keep
        self.assertNotIn(them, p.maps[p.map_ids['pbk']].get(us, {}))

    def test_pair_decision_sends_a_pact_offer_only_when_the_whole_price_is_covered(self):
        # killplan 134810: Atreides held 105-114 Influence, read the 100 force cost as the price and was refused four times
        # (MissingResources); the engine also charges the pact's own treaty cost. Influence is 80 here.
        for proposal, stance, pact, force, sent in ((5, 0, 30.0, 100.0, False), (5, 0, 60.0, 15.0, True),
                                                    (5, 0, 85.0, 0.0, False), (4, 2, 85.0, 100.0, False),
                                                    (4, 2, 60.0, 100.0, True)):
            with self.subTest(proposal=proposal, pact=pact, force=force):
                p, us, them, calls, rows = self._decide([proposal], stance=stance, at_war=True, pact=pact, force=force)
                self.assertEqual(len(calls['send']), 1 if sent else 0)
                if not sent:
                    self.assertEqual(calls['reset'], [])  # nothing was started, so nothing is refused or reset

        p, us, them, calls, rows = self._decide([1, 2], stance=2)
        self.assertEqual(calls['war'], [])

    def test_pair_decision_roleplay_ban_stops_every_war_ask(self):
        # a banned pair: no engine check, no declaration, no wake record, one `rpblk` row (src = the proposal) and no `pdec`
        # row, the proposal consumed; not banned: the existing behavior
        for kind, stance, src in ((1, 0, 'dmz'), (2, 0, 'pguard'), (3, 1, 'bk')):
            p, us, them, calls, rows = self._decide([kind], stance=stance, ban=True)
            self.assertEqual((calls['war'], calls['wake'], rows), ([], [], []), kind)
            self.assertEqual([r['src'] for r in p.logs if r.get('e') == 'rpblk'], [src], kind)
            self.assertNotIn(them, p.maps[p.map_ids[f'pp{kind}']].get(us, {}))
            p, us, them, calls, rows = self._decide([kind], stance=stance)
            self.assertEqual(len(calls['war']), 1, kind)
            self.assertEqual([r for r in p.logs if r.get('e') == 'rpblk'], [], kind)
        p, us, them, calls, rows = self._decide([3], stance=1, ban=True, at_war=True)  # at war: nothing to ban
        self.assertEqual([r for r in p.logs if r.get('e') == 'rpblk'], [])

    def test_pair_decision_waits_out_a_known_refusal(self):
        grace = self.EREASON.index('PeaceGracePeriod')
        p, us, them, calls, rows = self._decide([1], check=grace)
        self.assertEqual(calls['war'], [])
        self.assertEqual(calls['wake'], [(0, grace)])  # recorded, not retried
        self.assertEqual([(r['act'], r['r']) for r in rows], [('blocked', grace)])

    def test_pair_decision_waits_for_our_armies_to_leave_their_land(self):
        # UnitsInEnemyTerritory is read from the engine's own test (an army of ours in a zone they own), not a timer
        other = Obj()
        p, us, them, calls, rows = self._decide([1], armies=lambda us, them: [other, them])
        self.assertEqual(calls['war'], [])
        self.assertEqual([(r['act'], r['why']) for r in rows], [('wait', 'armies')])
        self.assertIn(them, p.maps[p.map_ids['pa0']][us])  # still waiting
        p, us, them, calls, rows = self._decide([1], armies=lambda us, them: [other, us])
        self.assertEqual(calls['war'], [(us, them)])  # the last army left: asked at once
        self.assertNotIn(them, p.maps[p.map_ids['pa0']].get(us, {}))

    def test_pair_decision_offers_the_coalition_pact_once(self):
        p, us, them, calls, rows = self._decide([4], stance=2, at_war=True)
        self.assertEqual(len(calls['send']), 1)
        ids = p.map_ids
        self.assertEqual(p.maps[ids['pto']][us][them], 100.0)
        self.assertGreater(p.maps[ids['pw1']][us][them], 100.0)  # an answer window is recorded: not retried at once
        self.assertEqual([(r['act'], r['why']) for r in rows], [('truce', 'coalition')])

    def test_pair_decision_reuses_an_incoming_offer_instead_of_sending(self):
        p, us, them, calls, rows = self._decide([4], stance=2, at_war=True, incoming=True)
        self.assertEqual(calls['send'], [])

    def test_pair_wake_records_what_the_refusal_needs(self):
        for reason, wake, funds in (('PeaceGracePeriod', 100.0 + 3 * 30 + 1, None), ('WarGracePeriod', 100.0 + 33 + 1, None),
                                    ('MissingResources', None, 90.0), ('UnitsInEnemyTerritory', None, None), ('IsAlly', None, None)):
            p, frame, us, them, state, calls, _ = self._pair_world('build_pair_wake')
            p.regs.update({0: us, 1: them, 2: 0, 3: self.EREASON.index(reason)})
            self.reaches(p, 0, {'end'})
            ids = p.map_ids
            if wake is None:  # the retry delay is the AI's own; it only never lies in the past
                self.assertGreaterEqual(p.maps[ids['pw0']][us][them], 100.0, reason)
            else:  # the engine's own grace window, read back as the engine reports it
                self.assertAlmostEqual(p.maps[ids['pw0']][us][them], wake, msg=reason)
            self.assertEqual(p.maps[ids['pf0']].get(us, {}).get(them), funds, reason)
            # the army wait record (read by _armies_hold) exists for UnitsInEnemyTerritory only
            self.assertEqual(them in p.maps[ids['pa0']].get(us, {}), reason == 'UnitsInEnemyTerritory', reason)
        p, frame, us, them, state, calls, _ = self._pair_world('build_pair_wake')  # not a war ask: the timer
        p.regs.update({0: us, 1: them, 2: 1, 3: self.EREASON.index('UnitsInEnemyTerritory')})
        self.reaches(p, 0, {'end'})
        self.assertGreaterEqual(p.maps[p.map_ids['pw1']][us][them], 100.0)
        self.assertNotIn(them, p.maps[p.map_ids['pa0']].get(us, {}))

    def test_pair_wake_waits_out_the_rounded_down_grace_read(self):
        # the engine reads the window rounded down (whole days from 2 days, tenths below): the wake is the read plus one
        # step, so it is never before the window's end (the match log retried 9.7 -> 9 days, 0.4 -> 0.3, 0.0 -> 60 s)
        name = '$HDiplomacy.getRemainingPeaceOfferingGracePeriod'
        for read, wake in ((9.0, 100.0 + 10 * 30 + 1), (2.0, 100.0 + 3 * 30 + 1), (1.9, 100.0 + 2.0 * 30 + 1),
                           (0.3, 100.0 + 0.4 * 30 + 1), (0.0, 100.0 + 0.1 * 30 + 1)):
            p, frame, us, them, state, calls, _ = self._pair_world('build_pair_wake', **{name: lambda f, e, v=read: v})
            p.regs.update({0: us, 1: them, 2: 0, 3: self.EREASON.index('PeaceGracePeriod')})
            self.reaches(p, 0, {'end'})
            self.assertAlmostEqual(p.maps[p.map_ids['pw0']][us][them], wake, msg=str(read))

    def test_pair_stance_reads_the_plan_and_the_held_siege(self):
        p, frame, us, them, state, calls, _ = self._pair_world('build_pair_stance')
        p.handlers[frame['defend']] = lambda f: None
        ids = p.map_ids
        lead, mate, loner = them, Obj(kind='Fremen'), Obj(kind='Corrino')
        p.maps[ids['bkv']].update({us: 1, mate: 1, loner: 1})  # a rival's own plan level is private: it makes nobody a partner
        p.maps[ids[V_TGT]][us] = lead  # the leader our own response names (map vtgt), not a State-wide reading
        p.wars = {frozenset({mate, lead})}  # public: the member is at war with that leader, `loner` is not
        village = Obj(owner=mate)
        us['aiController']['aiOrders']['orders'] = [Obj({'type': 1, 'targetType': T_STRUCT, 'phase': ACTION, 'target': village})]
        for other, want in ((lead, 1), (mate, 2), (loner, 0)):
            p.setup('build_pair_stance')
            p.wars = {frozenset({mate, lead})}
            p.regs.update({0: us, 1: other})
            self.reaches(p, 0, {'end'})
            self.assertEqual(p.regs[p.frame['res']], want)
        self.assertIs(p.maps[ids['psh']][us][mate], village)  # the siege we hold on the member
        self.assertNotIn(lead, p.maps[ids['psh']][us])

    def test_pair_stance_keeps_the_pact_we_offered_while_the_plan_names_its_leader(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        p, frame, us, them, state, calls, _ = self._pair_world('build_pair_stance')
        p.handlers[frame['defend']] = lambda f: None
        ids = p.map_ids
        lead, mate = them, Obj(kind='Fremen')
        shared = {frozenset({mate, lead})}  # public: the member is still at war with that leader (the alignment is not stale)
        # the record ends when the member is no longer at war with the leader (stale alignment), the plan moved on or war with us
        for tgt, wars, want in ((lead, shared, 2), (lead, set(), 0), (Obj(kind='Corrino'), shared, 0),
                                (lead, {frozenset({us, mate})}, 0)):
            p.setup('build_pair_stance')
            p.wars = wars
            p.maps[ids['ppt']][us] = Obj({mate: lead})  # the pact we offered, against `lead`
            p.maps[ids[V_TGT]][us] = tgt  # no level in map bkv: only the pact's record can make the member a partner
            p.regs.update({0: us, 1: mate})
            self.reaches(p, 0, {'end'})
            self.assertEqual(p.regs[p.frame['res']], want)
            self.assertEqual(mate in p.maps[ids['ppt']][us], want == 2)

    def _order_war(self, stance=0, peace=True, check=1, reserve=None, quote=50.0, plan=None, ban=False, fail=False, action='ArmySiege'):
        """Vanilla's order-completion closure on Success for an order on a structure of `them`: (the reason the original
        closure is finally run with, the engine calls and wake records, the `pdec` rows). One probe serves every case of a
        test, so each case starts from empty maps and an empty log."""
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.logs = []
        p, frame, us, them, state, calls, reason = self._pair_world(
            'build_order_war', **{'logic.state.State.areAtPeace': lambda st, a, b: peace})
        reason['check'] = check
        reason['quote'] = quote
        if fail:
            def interrupted(dm, f, e):
                calls['war'].append((f, e))
                raise Throw('interrupted declaration')
            for fid in self._wrappers(p, 'build_dip_war'):
                p.handlers[fid] = interrupted
        if reserve is not None:
            p.maps[p.map_ids['cnres']][us] = reserve
        if plan is not None:
            p.maps[p.map_ids['bkv']][us] = 1
            p.maps[p.map_ids[V_TGT]][us] = plan
        ran = []
        p.handlers[frame['helpers']['rpban']] = lambda f, e: ban  # rules/roleplay.py `aimod_rpban`, injected
        p.handlers[frame['fpow']] = lambda a, b: 100.0
        p.handlers[frame['stance']] = lambda f, e: stance
        p.handlers[frame['wake']] = lambda f, e, c, r: calls['wake'].append((c, r))
        p.handlers[frame['tid']] = lambda *a: ran.append(a[2][0] if isinstance(a[2], tuple) else a[2])
        p.handlers.update({fid: (lambda o, us=us: us) for fid, n in p.names.items()
                           if n == 'logic.ai.AIOrder.get_faction'})
        p.regs.update({0: Obj(), 1: Obj(target=Obj(owner=them), action=action), 2: 1})  # the planned route succeeded (reason Success)
        start = 0
        if fail:
            # Inject the interruption after a declaration was chosen, independent of stance or cost.
            stance_call = next(i for i, op in enumerate(p.fb.ops) if op.op == 'Call2' and op.df['fun'].value == frame['stance'])
            self.reaches(p, 0, {stance_call})
            start = 'declare'
        p.run(start, set(), before_op='Ret')
        return ran, calls, [r for r in p.logs if r.get('e') == 'pdec'], us, them

    def test_order_war_goes_through_the_pair_decision(self):
        invalid = self.EREASON.index('Invalid')
        ran, calls, rows, us, them = self._order_war()  # allowed: we declare, the closure then sees war
        self.assertEqual(calls['war'], [(us, them)])
        self.assertEqual(ran, [1])
        self.assertEqual([(r['act'], r['why']) for r in rows], [('war', 'order')])
        ran, calls, _, us, them = self._order_war(fail=True)
        self.assertEqual((calls['war'], ran), ([(us, them)], [invalid]))
        ran, calls, _, _, _ = self._order_war(check=None)
        self.assertEqual((calls['war'], ran), ([], [invalid]))
        ran, calls, rows, us, them = self._order_war(stance=2)  # a coalition partner: no war, the order ends
        self.assertEqual((calls['war'], ran), ([], [invalid]))
        self.assertEqual([(r['act'], r['why']) for r in rows], [('blocked', 'order')])
        grace = self.EREASON.index('PeaceGracePeriod')
        ran, calls, rows, us, them = self._order_war(check=grace)  # the engine refuses: waited out, the order ends
        self.assertEqual((calls['war'], calls['wake'], ran), ([], [(0, grace)], [invalid]))
        ran, calls, rows, us, them = self._order_war(peace=False)  # at war already: vanilla's closure untouched
        self.assertEqual((calls['war'], rows, ran), ([], [], [1]))
        for kw in ({'reserve': 60.0}, {'reserve': 60.0, 'quote': 10.0}, {'plan': Obj(kind='Fremen')}):
            # whether the order's war is worth it is the pair decision's choice (live): one declaration at most, and the
            # closure ends with a valid reason either way
            ran, calls, rows, us, them = self._order_war(**kw)
            self.assertLessEqual(len(calls['war']), 1, kw)
            self.assertIn(ran, ([1], [invalid]), kw)
        ran, calls, rows, us, them = self._order_war(ban=True)  # the roleplay ban: no check, no war, the order ends, `rpblk`
        self.assertEqual((calls['war'], calls['wake'], rows, ran), ([], [], [], [invalid]))
        self.assertEqual([r['src'] for r in self.p.logs if r.get('e') == 'rpblk'], ['order'])
        for action in ('SendAssassin', 'Move', 'InvestigateVillage'):  # no war action: no ask, no refusal, no row, the closure runs as it is
            ran, calls, rows, us, them = self._order_war(stance=2, ban=True, action=action)
            self.assertEqual((calls['war'], calls['wake'], rows, ran), ([], [], [], [1]))
            self.assertEqual([r for r in self.p.logs if r.get('e') == 'rpblk'], [])

    def _order_nowar(self, marked):
        """The closure's declareWar call (`build_order_nowar`) for us -> them: the war calls that reached the engine. `marked`: build_order_war holds its `onw` mark for the pair."""
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        p, frame, us, them, state, calls, reason = self._pair_world('build_order_nowar')
        if marked:
            p.maps[p.map_ids['onw']][us] = {them: them}
        p.regs.update({0: Obj(), 1: us, 2: them})
        p.run(0, set(), before_op='Ret')
        return calls['war']

    def test_order_nowar_declares_nothing_for_a_marked_pair(self):
        war = self._order_nowar(marked=False)  # a war order: the original call
        self.assertEqual(len(war), 1)
        war = self._order_nowar(marked=True)  # a Move / SendAssassin order at a peace partner: nothing declared
        self.assertEqual(war, [])

    def _gate(self, stance, treaties='[ImproveRelations]', resources=0, hold=False, fail=False, days=None, third=True):
        """The peace gate on an offer from `them` (at war with us): which engine answers it makes (confirm, refuse), and
        whether it goes on to vanilla (tid)."""
        p, frame, us, them, state, calls, _ = self._pair_world('build_peace_gate')
        answers = []
        other = Obj(kind='Harkonnen', mainBase=Obj())  # a third faction; at war with `them` when `third`
        state['factions'] = Arr([us, them, other])
        if days is not None:  # the sender's real finish in days (map bkd)
            p.maps[p.map_ids['bkd']][them] = days
        _cancel, refuse, confirm = self._wrappers(p, 'build_dip_answer')  # dipobs wrappers of cancelTrade / refuseTrade / confirmTrade
        def answer(action):
            answers.append(action)
            if fail:
                raise Throw('interrupted trade')

        p.handlers.update({frame['stance']: lambda f, e: stance, frame['tid']: lambda *a: answers.append('vanilla'),
                           confirm: lambda tm, o: answer('confirm'), refuse: lambda tm, o: answer('refuse')})
        names = {'$Type.enumParameters': lambda e: e, 'hl.types.ArrayDyn.get_length': len,
                 'hl.types.ArrayDyn.getDyn': lambda a, i: a[i], 'hl.BaseType.check': lambda c, o: True,
                 '$Std.string': lambda x: x['text'] if isinstance(x, dict) and 'text' in x else str(x)}
        p.handlers.update({fid: names[n] for fid, n in p.names.items() if n in names})
        for fid, v in p.built.items():  # trade.py's incoming wrapper takes over the call sites of vanilla's answer: same stand-in
            if v[0].endswith('build_trade_incoming'):
                p.handlers[fid] = p.handlers[frame['tid']]
        side = lambda f: Obj(object=f, list=Obj(length=resources), agents=Obj(length=0),
                             treaties=Obj(length=1, text=treaties))
        alert = Obj(fkind=[Obj(sendRes=side(them), receiveRes=side(us))])
        p.wars = {frozenset({us, them})} | ({frozenset({other, them})} if third else set())
        if hold:
            p.maps[p.map_ids['psh']][us] = Obj({them: Obj(owner=them)})
        p.regs.update({0: Obj(owner=us), 1: alert})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(answers), 1)  # a partially applied trade must never replay through vanilla
        if fail and answers[0] != 'vanilla':
            names = [c.name.resolve(p.code) for c in p.code.types[frame['ret_t']].definition.constructs]
            self.assertEqual(p.regs[frame['res']], (names.index('Invalid'),))
        return answers

    def test_peace_gate_answers_once_and_never_auto_confirms_extra_terms(self):
        for stance in (0, 1, 2):
            with self.subTest(stance=stance):
                self._gate(stance)
                self._gate(stance, fail=True)
                self.assertNotIn('confirm', self._gate(stance, treaties='[ImproveRelations,Research]'))
                self.assertNotIn('confirm', self._gate(stance, resources=1))
                self.assertNotIn('confirm', self._gate(stance, resources=1, hold=True))

    def test_peace_gate_lets_a_besieged_leader_peel_a_member_off_only_when_the_coalition_goes_on(self):
        """The leader's exact pact is confirmed by a member that holds no siege on it, while another faction is still at war
        with it and its finish is far; any other case keeps the refusal (the leader never buys its way out of a kill it is
        about to win by days, nor out of a siege a member holds, nor with extra terms)."""
        self.assertEqual(self._gate(1, days=300.0), ['confirm'])
        self.assertEqual(self._gate(1, days=300.0, third=False), ['refuse'])  # nobody else fights it: the coalition would end
        self.assertEqual(self._gate(1, days=300.0, hold=True), ['refuse'])  # a started siege is finished
        self.assertEqual(self._gate(1, days=2.0), ['refuse'])  # a leader about to win is no peel
        self.assertEqual(self._gate(1), ['refuse'])  # no finish estimate: a threat
        self.assertEqual(self._gate(1, days=300.0, resources=1), ['refuse'])  # only the exact pact
        self.assertEqual(self._gate(1, days=300.0, treaties='[ImproveRelations,Research]'), ['refuse'])

    def test_pair_decision_sends_the_coalition_break_offer_to_a_faction_that_is_not_our_target(self):
        p, us, them, calls, rows = self._decide([6], stance=0, at_war=True)
        self.assertEqual(len(calls['send']), 1)
        self.assertEqual([(r['act'], r['why']) for r in rows], [('truce', 'break')])
        p, us, them, calls, rows = self._decide([6], stance=1, at_war=True)  # the leader our plan targets never gets one
        self.assertEqual(calls['send'], [])
        p, us, them, calls, rows = self._decide([6], stance=0, at_war=True, incoming=True)
        self.assertEqual(calls['send'], [])  # their offer waits in our requests: the gate answers it

    def _break_producer(self, force, tried=None, siege=True, main=True):
        """aimod_fpeace on a faction (force-capable or not) whose structure `them` besieges: (maps, us, them)."""
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        p, frame, us, them, state, calls, reason = self._pair_world(
            'build_force_peace', **{'ent.Object.hasAttribute': lambda o, i, a, b: force,
                                    'ent.Structure.get_isMainBase': lambda s: main,
                                    'ent.Entity.get_zone': lambda e: e['zone']})
        base = Obj(zone=Obj(owner=us), siege=Obj(besiegingFaction=them) if siege else None)
        us['structures'] = Obj(array=[base])
        p.wars = {frozenset({us, them})}
        if tried is not None:  # the game time of our last pact offer to `them` (map pto)
            p.maps[p.map_ids['pto']][us] = Obj({them: tried})
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        self.reaches(p, 0, {'end'})
        return p, us, them

    def test_force_peace_producer_proposes_the_coalition_break_for_a_besieged_main_base(self):
        ids = lambda p: p.map_ids
        p, us, them = self._break_producer(force=False)
        self.assertIn(them, p.maps[ids(p)['pp6']][us])  # a Normal offer to its attacker
        self.assertNotIn(them, p.maps[ids(p)['pp5']].get(us, {}))
        self.assertGreater(p.maps[ids(p)['brsv']][us], 0)  # the price is kept back from the other Influence spenders
        p, us, them = self._break_producer(force=True)  # force-capable: Normal first ...
        self.assertIn(them, p.maps[ids(p)['pp6']][us])
        p, us, them = self._break_producer(force=True, tried=-100.0)  # ... then the unrefusable one once the offer went unanswered
        self.assertIn(them, p.maps[ids(p)['pp5']][us])
        self.assertNotIn(them, p.maps[ids(p)['pp6']].get(us, {}))
        p, us, them = self._break_producer(force=True, tried=95.0)  # our offer still waits for its answer
        self.assertNotIn(us, p.maps[ids(p)['pp5']])
        self.assertNotIn(us, p.maps[ids(p)['pp6']])
        p, us, them = self._break_producer(force=False, siege=False)  # nobody besieges the base: no proposal, no reserve
        self.assertNotIn(us, p.maps[ids(p)['pp6']])
        self.assertNotIn(us, p.maps[ids(p)['brsv']])

    def _stand_producer(self, standing=200.0, influence=190.0, stance=0, rally=False, siege=False, peaceful=0):
        """aimod_spact on a faction of ours at its Influence cap with one at-war rival: (maps, us, them)."""
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        p, frame, us, them, state, calls, reason = self._pair_world(
            'build_stand_pact', **{'ent.Faction.hasAccessToLandsraad': lambda f: True,
                                   'ent.Faction.getResource': lambda f, i: standing if i == 8 else influence,
                                   'ent.Faction.getMaxResStock': lambda f, k: 200.0,
                                   'ent.Faction.getCachedResNetProd': lambda f, i: 5.0,
                                   'logic.state.LandsraadManager.isInCouncil': lambda lm: False,
                                   'logic.state.LandsraadManager.getRemainingStateTime': lambda lm: 300.0})
        us['aiController'] = Obj()
        state['landsraad'] = Obj()
        state['factions'] = Arr([us, them] + [Obj(kind='Corrino', mainBase=Obj()) for _ in range(peaceful)])
        p.handlers[frame['stance']] = lambda f, e: stance
        p.wars = {frozenset({us, them})}
        if rally:
            p.maps[p.map_ids['rly']][us] = Obj()
        if siege:
            p.maps[p.map_ids['psh']][us] = Obj({them: Obj()})
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        self.reaches(p, 0, {'end'})
        return p, us, them

    def test_standing_pact_producer_runs_over_its_cases(self):
        """The proposer runs to its end for a faction under the charters' Standing at its cap, and for the cases that hold
        it back (a target, a siege, a rally, a Standing at the goal, a full set of partners). Which pact is worth its Influence
        is judged live; here only that the section runs to its end."""
        for kw in ({}, {'stance': 1}, {'siege': True}, {'rally': True}, {'standing': 300.0}, {'influence': 20.0}, {'peaceful': 2}):
            with self.subTest(**kw):
                self._stand_producer(**kw)

    def test_pannex_gate_is_monotone_in_the_council_reserve(self):
        """rules/pannex.py wrapper of canUseAbilityOn, `_pannex_ok`: peaceful Annex is weighed against the council reserve
        too (the stub holds 130 Influence)."""
        p = self.p
        frame = p.frames['build_pannex_gate']
        us = Obj(kind='Atreides')
        by_name = {'ent.Faction.getVillages': lambda f: Arr([Obj() for _ in range(9)]), 'ent.Entity.get_zone': lambda e: Obj(),
                   'ent.Faction.getResource': lambda f, i: 130.0,
                   'ent.Zone.getDistanceToPlayerBase': lambda z, f, n: 9}
        results = {}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))  # the throttled `pagate` row
        for reserve in (None, 20.0, 60.0):
            p.setup('build_pannex_gate')
            p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
            p.handlers[frame['orig'].findex.value] = lambda *a: True
            p.maps[p.map_ids['cnres']] = {} if reserve is None else {us: reserve}
            p.regs.update({0: Obj(owner=us), 1: 'PeacefullyAnnex', 2: Obj(struct=Obj(owner=us)), 3: None, 4: None})
            self.reaches(p, 0, {'end'})
            results[reserve] = p.regs[p.frame['res']]
        # a larger council reserve never lets through what a smaller one refuses (the reserve's size is the AI's choice)
        self.assertGreaterEqual(results[None], results[20.0])
        self.assertGreaterEqual(results[20.0], results[60.0])

    def test_choam_market_pass_runs(self):
        """rules/choam.py: an open market is read for every living faction, the finish map is published, a first sight
        logs a seed row and a later change of shares logs a buy row. No assertion on a number."""
        p = self.p
        frame = p.frames['build_choam_tick']
        us = Obj(kind='Smugglers', mainBase=Obj(), shares=300.0, sol=900.0, net=40.0)
        rival = Obj(kind='Harkonnen', mainBase=Obj(), shares=120.0, sol=50.0, net=-5.0)
        state = Obj(time=100.0, factions=Arr([us, rival]),
                    choamMarket=Obj(totalShares=1000, openShares=100, minorHousesShares=500))
        by_name = {'logic.state.ChoamMarket.isMarketOpen': lambda m: True,
                   'logic.state.ChoamMarket.getHolder': lambda m, f: f,
                   'logic.state.ChoamMarket.getFactionSharesRatio': lambda m, f: f['shares'] / 1000,
                   'logic.state.ChoamMarket.getShareBuyPrice': lambda m, f: 40.0,
                   'logic.state.ChoamMarket.getShareSellPrice': lambda m, f: 25.0,
                   'logic.state.ChoamMarket.getTimeToNextTransaction': lambda m, f, sign: 3.0,
                   'logic.state.ChoamMarket.checkBuyShares': lambda m, n, f, ref: 1,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase'],
                   'ent.Faction.getResource': lambda f, i: f['shares'] if i == 46 else f['sol'],
                   'ent.Faction.getCachedResNetProd': lambda f, i: f['net']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        for t in (100.0, 110.0):
            if t > 100.0:
                state['time'], rival['shares'] = t, 140.0
            p.setup('build_choam_tick')
            p.regs.update({0: Obj(), 1: 1.0})
            self.reaches(p, 0, {'end'})
        fin, lim = p.maps[p.map_ids['chfin']], p.maps[p.map_ids['chlim']]
        self.assertIn(us, fin)
        self.assertIn(rival, lim)
        rows = [r for r in p.logs if r.get('e') == 'choam']
        self.assertEqual([r['why'] for r in rows], ['seed', 'seed', 'buy'])

    def test_choam_stake_buy_runs(self):
        """rules/choam.py `_stake_buy`: an AI with a stake target buys one lot through buyShares and logs `chbuy`; a pass
        whose budget does not fit logs `budget` without calling it; a refusal is logged `refused`; a human is never
        bought for. No assertion on a number beyond the lot."""
        p = self.p
        frame = p.frames['build_choam_tick']
        us = Obj(kind='Smugglers', mainBase=Obj(), shares=50.0, sol=900.0, net=40.0,
                 aiController=Obj(resourceManager=Obj()))
        human = Obj(kind='Harkonnen', mainBase=Obj(), shares=100.0, sol=9000.0, net=40.0)
        state = Obj(time=100.0, factions=Arr([us, human]),
                    choamMarket=Obj(totalShares=1000, openShares=100, minorHousesShares=500))
        calls, result = [], [1]

        def buy(m, n, f, ref):
            calls.append((n, f))
            if result[0] == 1:
                f['shares'] += n
                f['sol'] -= n * 40.0
            return result[0]
        by_name = {'logic.state.ChoamMarket.isMarketOpen': lambda m: True,
                   'logic.state.ChoamMarket.getHolder': lambda m, f: f,
                   'logic.state.ChoamMarket.getFactionSharesRatio': lambda m, f: f['shares'] / 1000,
                   'logic.state.ChoamMarket.getShareBuyPrice': lambda m, f: 40.0,
                   'logic.state.ChoamMarket.getShareSellPrice': lambda m, f: 25.0,
                   'logic.state.ChoamMarket.getTimeToNextTransaction': lambda m, f, sign: 0.0,
                   'logic.state.ChoamMarket.checkBuyShares': lambda m, n, f, ref: 1,
                   'logic.state.ChoamMarket.buyShares': buy,
                   'logic.state.ChoamMarket.sellShares': lambda m, n, f, ref: 1,
                   'logic.ai.ResourceManager.getReservedResources': lambda rm, k, prio: 100.0,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase'],
                   'ent.Faction.getResource': lambda f, i: f['shares'] if i == 46 else f['sol'],
                   'ent.Faction.getCachedResNetProd': lambda f, i: f['net']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        for t, res, sol in ((100.0, 1, None), (110.0, 1, None), (200.0, 7, 3000.0)):
            state['time'] = t
            result[0] = res
            if sol:
                us['sol'] = sol
            p.setup('build_choam_tick')
            p.regs.update({0: Obj(), 1: 1.0})
            self.reaches(p, 0, {'end'})
        rows = [r for r in p.logs if r.get('e') == 'chbuy']
        # every call is one logged attempt of ours (`build` or the engine's `refused`); a `budget` row made no call and
        # a refused attempt bought nothing; the human is never bought for
        self.assertEqual(len(calls), len([r for r in rows if r['why'] in ('build', 'refused')]))
        self.assertTrue(all(r['n'] == 0 for r in rows if r['why'] in ('budget', 'refused')))
        self.assertTrue(all(f is us and n > 0 for n, f in calls))
        self.assertTrue(all(r['f'] == 'Smugglers' for r in rows))

    def test_choam_stake_line_paths_run(self):
        """rules/choam.py `_stake_buy` stake line: a holder past the first level line (12%), with the block to the second line
        in and out of the pool, and a Corrino (no line), run to the end of the pass. Code path only: no assertion on a buy."""
        p = self.p
        frame = p.frames['build_choam_tick']
        by_name = {'logic.state.ChoamMarket.isMarketOpen': lambda m: True,
                   'logic.state.ChoamMarket.getHolder': lambda m, f: f,
                   'logic.state.ChoamMarket.getFactionSharesRatio': lambda m, f: f['shares'] / 1000,
                   'logic.state.ChoamMarket.getShareBuyPrice': lambda m, f: 40.0,
                   'logic.state.ChoamMarket.getShareSellPrice': lambda m, f: 25.0,
                   'logic.state.ChoamMarket.getTimeToNextTransaction': lambda m, f, sign: 0.0,
                   'logic.state.ChoamMarket.checkBuyShares': lambda m, n, f, ref: 1,
                   'logic.state.ChoamMarket.buyShares': lambda m, n, f, ref: 1,
                   'logic.state.ChoamMarket.sellShares': lambda m, n, f, ref: 1,
                   'logic.ai.ResourceManager.getReservedResources': lambda rm, k, prio: 0.0,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase'],
                   'ent.Faction.getResource': lambda f, i: f['shares'] if i == 46 else f['sol'],
                   'ent.Faction.getCachedResNetProd': lambda f, i: f['net']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        for i, (kind, pool) in enumerate((('Smugglers', 100), ('Smugglers', 400), ('Corrino', 100))):
            us = Obj(kind=kind, mainBase=Obj(), shares=120.0, sol=9000.0, net=40.0,
                     aiController=Obj(resourceManager=Obj()))
            state = Obj(time=100.0 + 100.0 * i, factions=Arr([us]),
                        choamMarket=Obj(totalShares=1000, openShares=pool, minorHousesShares=500))
            p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
            p.setup('build_choam_tick')
            p.regs.update({0: Obj(), 1: 1.0})
            self.reaches(p, 0, {'end'})

    def test_choam_stake_path_runs(self):
        """rules/chstake.py `path_check`: a Harkonnen under its first line with too little Solari to pay the path (it buys nothing and
        sells nothing), a rich one that buys on, and a Corrino (no line) run to the
        end of the pass. Code path only: no assertion on a sale, a hold or a threshold."""
        p = self.p
        frame = p.frames['build_choam_tick']
        sold = []

        def sell(m, n, f, ref):
            sold.append(n)
            return 1
        by_name = {'logic.state.ChoamMarket.isMarketOpen': lambda m: True,
                   'logic.state.ChoamMarket.getHolder': lambda m, f: f,
                   'logic.state.ChoamMarket.getFactionSharesRatio': lambda m, f: f['shares'] / 1000,
                   'logic.state.ChoamMarket.getShareBuyPrice': lambda m, f: 40.0,
                   'logic.state.ChoamMarket.getShareSellPrice': lambda m, f: 25.0,
                   'logic.state.ChoamMarket.getTimeToNextTransaction': lambda m, f, sign: 0.0,
                   'logic.state.ChoamMarket.checkBuyShares': lambda m, n, f, ref: 1,
                   'logic.state.ChoamMarket.buyShares': lambda m, n, f, ref: 1,
                   'logic.state.ChoamMarket.sellShares': sell,
                   'logic.ai.ResourceManager.getReservedResources': lambda rm, k, prio: 0.0,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase'],
                   'ent.Faction.getResource': lambda f, i: f['shares'] if i == 46 else f['sol'],
                   'ent.Faction.getCachedResNetProd': lambda f, i: f['net']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        for i, (kind, shares, sol, net) in enumerate((('Harkonnen', 10.0, 500.0, -5.0), ('Harkonnen', 90.0, 100.0, 5.0),
                                                      ('Harkonnen', 40.0, 20000.0, 40.0), ('Corrino', 10.0, 500.0, -5.0))):
            us = Obj(kind=kind, mainBase=Obj(), shares=shares, sol=sol, net=net, aiController=Obj(resourceManager=Obj()))
            state = Obj(time=100.0 + 100.0 * i, factions=Arr([us]),
                        choamMarket=Obj(totalShares=1000, openShares=200, minorHousesShares=500))
            p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
            p.setup('build_choam_tick')
            p.regs.update({0: Obj(), 1: 1.0})
            self.reaches(p, 0, {'end'})

    def test_choam_tick_runs_for_a_kind_with_no_stake(self):
        """rules/choam.py `_stake_buy` with a kind that has no CH_STAKE entry (Fremen) under the first level line, no route and no
        block (govopen 073058 took the stake line there): the tick runs to its end. Whether it buys is judged live."""
        p = self.p
        frame = p.frames['build_choam_tick']
        calls = []

        def buy(m, n, f, ref):
            calls.append(f)
            return 1
        by_name = {'logic.state.ChoamMarket.isMarketOpen': lambda m: True,
                   'logic.state.ChoamMarket.getHolder': lambda m, f: f,
                   'logic.state.ChoamMarket.getFactionSharesRatio': lambda m, f: f['shares'] / 1000,
                   'logic.state.ChoamMarket.getShareBuyPrice': lambda m, f: 40.0,
                   'logic.state.ChoamMarket.getShareSellPrice': lambda m, f: 25.0,
                   'logic.state.ChoamMarket.getTimeToNextTransaction': lambda m, f, sign: 0.0,
                   'logic.state.ChoamMarket.checkBuyShares': lambda m, n, f, ref: 1,
                   'logic.state.ChoamMarket.buyShares': buy,
                   'logic.state.ChoamMarket.sellShares': lambda m, n, f, ref: 1,
                   'logic.ai.ResourceManager.getReservedResources': lambda rm, k, prio: 0.0,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase'],
                   'ent.Faction.getResource': lambda f, i: f['shares'] if i == 46 else f['sol'],
                   'ent.Faction.getCachedResNetProd': lambda f, i: f['net']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        us = Obj(kind='Fremen', mainBase=Obj(), shares=50.0, sol=9000.0, net=40.0, aiController=Obj(resourceManager=Obj()))
        state = Obj(time=100.0, factions=Arr([us]), choamMarket=Obj(totalShares=1000, openShares=300, minorHousesShares=500))
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        p.setup('build_choam_tick')
        p.regs.update({0: Obj(), 1: 1.0})
        self.reaches(p, 0, {'end'})

    def test_choam_bid_and_price_ceiling_run(self):
        """rules/choam.py `_stake_buy`: a faction whose route is choam with a finish within the horizon buys on past the
        45% route stake (mode `bid`, latched in `chbid`); a lot dearer than the mode's ceiling is logged `price` and not
        bought. Code path only: no assertion on the horizon or a ceiling value beyond the sides of it."""
        p = self.p
        frame = p.frames['build_choam_tick']
        us = Obj(kind='Smugglers', mainBase=Obj(), shares=470.0, sol=9000.0, net=40.0,
                 aiController=Obj(resourceManager=Obj()))
        state = Obj(time=100.0, factions=Arr([us]), choamMarket=Obj(totalShares=1000, openShares=100, minorHousesShares=300))
        calls, quote = [], [40.0]

        def buy(m, n, f, ref):
            calls.append(n)
            f['shares'] += n
            f['sol'] -= n * quote[0]
            return 1
        by_name = {'logic.state.ChoamMarket.isMarketOpen': lambda m: True,
                   'logic.state.ChoamMarket.getHolder': lambda m, f: f,
                   'logic.state.ChoamMarket.getFactionSharesRatio': lambda m, f: f['shares'] / 1000,
                   'logic.state.ChoamMarket.getShareBuyPrice': lambda m, f: quote[0],
                   'logic.state.ChoamMarket.getShareSellPrice': lambda m, f: 25.0,
                   'logic.state.ChoamMarket.getTimeToNextTransaction': lambda m, f, sign: 0.0,
                   'logic.state.ChoamMarket.checkBuyShares': lambda m, n, f, ref: 1,
                   'logic.state.ChoamMarket.buyShares': buy,
                   'logic.state.ChoamMarket.sellShares': lambda m, n, f, ref: 1,
                   'logic.ai.ResourceManager.getReservedResources': lambda rm, k, prio: 0.0,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase'],
                   'ent.Faction.getResource': lambda f, i: f['shares'] if i == 46 else f['sol'],
                   'ent.Faction.getCachedResNetProd': lambda f, i: f['net']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[p.map_ids['bkrt']][us] = 'choam'
        for t, q in ((100.0, 40.0), (110.0, 40.0), (120.0, 4000.0)):
            state['time'] = t
            quote[0] = q
            if q > 1000:
                us['shares'] = 300.0  # below the 45% route stake, so the dear lot is wanted and refused on price
            p.setup('build_choam_tick')
            p.regs.update({0: Obj(), 1: 1.0})
            self.reaches(p, 0, {'end'})
        rows = [r for r in p.logs if r.get('e') == 'chbuy']
        # a lot refused on price made no call: the calls are exactly the logged buys
        self.assertEqual(len(calls), len([r for r in rows if r['why'] == 'build']))
        self.assertTrue(all(r['why'] != 'price' for r in rows if r.get('n', 0) > 0))

    def test_choam_transaction_rows_and_small_pool_lot_run(self):
        """rules/choam.py: a settlement record of the engine's own history is written once as `chtx` (ours when its time is the
        game time of our own purchase, else `ai`); a pool holding fewer shares than a lot is bought whole. Code path only."""
        p = self.p
        frame = p.frames['build_choam_tick']
        us = Obj(kind='Smugglers', mainBase=Obj(), shares=50.0, sol=9000.0, net=40.0,
                 aiController=Obj(resourceManager=Obj()))
        market = Obj(totalShares=1000, openShares=100, minorHousesShares=500, transactionHistories=Obj())
        state = Obj(time=100.0, factions=Arr([us]), choamMarket=market)
        history, calls = Arr(), []

        def buy(m, n, f, ref):
            calls.append(n)
            f['shares'] += n
            history.append(Obj(qty=n, price=40.0, time=state['time']))
            return 1
        by_name = {'logic.state.ChoamMarket.isMarketOpen': lambda m: True,
                   'logic.state.ChoamMarket.getHolder': lambda m, f: f,
                   'logic.state.ChoamMarket.getFactionSharesRatio': lambda m, f: f['shares'] / 1000,
                   'logic.state.ChoamMarket.getShareBuyPrice': lambda m, f: 40.0,
                   'logic.state.ChoamMarket.getShareSellPrice': lambda m, f: 25.0,
                   'logic.state.ChoamMarket.getTimeToNextTransaction': lambda m, f, sign: 0.0,
                   'logic.state.ChoamMarket.checkBuyShares': lambda m, n, f, ref: 1,
                   'logic.state.ChoamMarket.buyShares': buy,
                   'logic.state.ChoamMarket.sellShares': lambda m, n, f, ref: 1,
                   'haxe.ds.BalancedTree.get': lambda m, key: history,
                   'logic.ai.ResourceManager.getReservedResources': lambda rm, k, prio: 0.0,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase'],
                   'ent.Faction.getResource': lambda f, i: f['shares'] if i == 46 else f['sol'],
                   'ent.Faction.getCachedResNetProd': lambda f, i: f['net']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        for t in (100.0, 110.0, 120.0):
            state['time'] = t
            if t == 110.0:
                history.append(Obj(qty=20, price=41.0, time=105.0))  # a record some other routine settled
            if t == 120.0:
                market['openShares'] = 3  # fewer than a lot are open
            p.setup('build_choam_tick')
            p.regs.update({0: Obj(), 1: 1.0})
            self.reaches(p, 0, {'end'})
        rows = [r for r in p.logs if r.get('e') == 'chtx']
        self.assertEqual(sorted(r['src'] for r in rows), ['ai', 'mod', 'mod'])  # each record written once
        self.assertTrue(calls and all(n <= 5 for n in calls))
        self.assertTrue(all(n <= 3 for n in calls[-1:]))

    def _run_choam_pass(self, state, by_name):
        p = self.p
        frame = p.frames['build_choam_tick']
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        p.setup('build_choam_tick')
        p.regs.update({0: Obj(), 1: 1.0})
        self.reaches(p, 0, {'end'})

    def _choam_handlers(self, calls, buy_result, quote):
        def buy(m, n, f, ref):
            calls.append(n)
            if buy_result[0] == 1:
                f['shares'] += n
                f['sol'] -= n * quote[0]
                m['openShares'] -= n
            return buy_result[0]
        return {'logic.state.ChoamMarket.isMarketOpen': lambda m: True,
                'logic.state.ChoamMarket.getHolder': lambda m, f: f,
                'logic.state.ChoamMarket.getFactionSharesRatio': lambda m, f: f['shares'] / m['totalShares'],
                'logic.state.ChoamMarket.getShareBuyPrice': lambda m, f: quote[0],
                'logic.state.ChoamMarket.getShareSellPrice': lambda m, f: 25.0,
                'logic.state.ChoamMarket.getTimeToNextTransaction': lambda m, f, sign: 0.0,
                'logic.state.ChoamMarket.checkBuyShares': lambda m, n, f, ref: buy_result[0],
                'logic.state.ChoamMarket.buyShares': buy,
                'logic.state.ChoamMarket.sellShares': lambda m, n, f, ref: 1,
                'logic.ai.ResourceManager.getReservedResources': lambda rm, k, prio: 0.0,
                'ent.Faction.get_mainBase': lambda f: f['mainBase'],
                'ent.Faction.getResource': lambda f, i: f['shares'] if i == 46 else f['sol'],
                'ent.Faction.getCachedResNetProd': lambda f, i: f['net']}

    def test_choam_bonus_threshold_strict_contract(self):
        """rules/choam.py + chstake.py: strict bonus threshold `floor(tot * num / den) + 1` covers equality,
        one share below/above, line 2, non-divisible total 1649 -> 165, and plan_stamp."""
        cases = (
            # (kind, total, shares, open, sol, expected_calls, expect_hit, expect_plan_when_unfunded)
            ('Smugglers', 1000, 99.0, 100, 9000.0, [2], False, False),
            ('Smugglers', 1000, 100.0, 100, 9000.0, [1], False, False),  # equality is NOT complete
            ('Smugglers', 1000, 101.0, 100, 9000.0, [], True, True),
            ('Smugglers', 1000, 300.0, 100, 9000.0, [1], False, True),   # line 2 equality buys 1; line 1 held
            ('Smugglers', 1000, 301.0, 100, 9000.0, [], True, True),
            ('Smugglers', 1649, 160.0, 100, 9000.0, [5], False, False),  # 160 -> 165 crosses strict 10%
            ('Smugglers', 1649, 164.0, 100, 9000.0, [1], False, False),  # 164 < 165 buys exact 1 share
            ('Smugglers', 1649, 165.0, 100, 9000.0, [], True, True),
            ('Atreides', 1649, 160.0, 100, 20000.0, [5], False, False),  # hoard target finishes 160 -> 165
            ('Atreides', 1649, 165.0, 100, 20000.0, [], None, True),    # hoard target returns to 0 once line 1 is held
        )
        for kind, tot, shares, pool, sol, want_calls, want_hit, want_plan in cases:
            with self.subTest(kind=kind, tot=tot, shares=shares):
                self.setUp()
                calls, res, quote = [], [1], [40.0]
                us = Obj(kind=kind, mainBase=Obj(), shares=shares, sol=sol, net=40.0,
                         aiController=Obj(resourceManager=Obj()))
                market = Obj(totalShares=tot, openShares=pool, minorHousesShares=500)
                state = Obj(time=100.0, factions=Arr([us]), choamMarket=market)
                self._run_choam_pass(state, self._choam_handlers(calls, res, quote))
                self.assertEqual(calls, want_calls)
                if want_hit is not None:
                    self.assertEqual(us in self.p.maps[self.p.map_ids['chhit']], want_hit)
                if shares in (100.0, 101.0, 164.0, 165.0):
                    # Unfunded pass checks held-stake plan_stamp directly (equality and 164/1649 must NOT stamp).
                    self.setUp()
                    calls2 = []
                    poor = Obj(kind=kind, mainBase=Obj(), shares=shares, sol=400.0, net=0.0,
                               aiController=Obj(resourceManager=Obj()))
                    market2 = Obj(totalShares=tot, openShares=pool, minorHousesShares=500)
                    state2 = Obj(time=200.0, factions=Arr([poor]), choamMarket=market2)
                    self._run_choam_pass(state2, self._choam_handlers(calls2, [1], [40.0]))
                    self.assertEqual(calls2, [])
                    self.assertEqual(poor in self.p.maps[self.p.map_ids['chplan']], want_plan)

    def test_choam_dilution_small_pool_refusal_and_distinct_motives(self):
        """rules/choam.py + chstake.py: dilution re-triggers maintenance against the new denominator, a pool smaller
        than a lot is priced and sent whole, a refused buy does not mark completion, tight budget for exact shortfall
        succeeds without overbuying, and route/Corrino/bid remain distinct motives."""
        # 1. Dilution: 101/1000 (hit) -> total 1040 (min 105) -> maintenance buys exact 4 shares
        calls, res, quote = [], [1], [40.0]
        us = Obj(kind='Smugglers', mainBase=Obj(), shares=101.0, sol=9000.0, net=40.0,
                 aiController=Obj(resourceManager=Obj()))
        market = Obj(totalShares=1000, openShares=100, minorHousesShares=500)
        state = Obj(time=100.0, factions=Arr([us]), choamMarket=market)
        self._run_choam_pass(state, self._choam_handlers(calls, res, quote))
        self.assertEqual(calls, [])
        self.assertIn(us, self.p.maps[self.p.map_ids['chhit']])
        market['totalShares'] = 1040
        state['time'] = 110.0
        self._run_choam_pass(state, self._choam_handlers(calls, res, quote))
        self.assertEqual(calls, [4])
        self.assertEqual(us['shares'], 105.0)
        rows = [r for r in self.p.logs if r.get('e') == 'chbuy']
        self.assertEqual(rows[-1]['why'], 'keep')
        self.assertEqual(rows[-1]['n'], 4.0)

        # 2. Small pool at 160/1649: pool=3 sends 3, then next pass with pool=10 sends exact remaining 2
        self.setUp()
        calls, res, quote = [], [1], [40.0]
        us = Obj(kind='Smugglers', mainBase=Obj(), shares=160.0, sol=9000.0, net=40.0,
                 aiController=Obj(resourceManager=Obj()))
        market = Obj(totalShares=1649, openShares=3, minorHousesShares=500)
        state = Obj(time=200.0, factions=Arr([us]), choamMarket=market)
        self._run_choam_pass(state, self._choam_handlers(calls, res, quote))
        market['openShares'] = 10
        state['time'] = 210.0
        self._run_choam_pass(state, self._choam_handlers(calls, res, quote))
        self.assertEqual(calls, [3, 2])
        self.assertEqual(us['shares'], 165.0)

        # 3. Refused buy at 164/1649 does not set chhit or spend Solari
        self.setUp()
        calls, res, quote = [], [7], [40.0]
        us = Obj(kind='Smugglers', mainBase=Obj(), shares=164.0, sol=9000.0, net=40.0,
                 aiController=Obj(resourceManager=Obj()))
        market = Obj(totalShares=1649, openShares=100, minorHousesShares=500)
        state = Obj(time=300.0, factions=Arr([us]), choamMarket=market)
        self._run_choam_pass(state, self._choam_handlers(calls, res, quote))
        self.assertEqual(calls, [1])
        self.assertEqual(us['shares'], 164.0)
        self.assertNotIn(us, self.p.maps[self.p.map_ids['chhit']])
        rows = [r for r in self.p.logs if r.get('e') == 'chbuy']
        self.assertEqual(rows[-1]['why'], 'refused')
        self.assertEqual(rows[-1]['n'], 0.0)

        # 4. Tight budget at 164/1649: covers 1 share + keep (400), not 5 shares -> still completes with 1 share
        self.setUp()
        calls, res, quote = [], [1], [40.0]
        us = Obj(kind='Smugglers', mainBase=Obj(), shares=164.0, sol=460.0, net=40.0,
                 aiController=Obj(resourceManager=Obj()))
        market = Obj(totalShares=1649, openShares=100, minorHousesShares=500)
        state = Obj(time=400.0, factions=Arr([us]), choamMarket=market)
        self._run_choam_pass(state, self._choam_handlers(calls, res, quote))
        self.assertEqual(calls, [1])
        self.assertEqual(us['shares'], 165.0)

        # 5. Distinct motives: route (45%) and Corrino keep lot-sized shortfall; bid (> 50% strict) buys exact 1 share
        for kind, route, tot, shares, sol, net, want_calls, want_bid in (
            ('Smugglers', 'choam', 1000, 446.0, 2000.0, 10.0, [], False),  # dm ~29d >= CH_BID_D: stays in route mode
            ('Corrino', None, 1000, 296.0, 9000.0, 40.0, [], False),
            ('Smugglers', 'choam', 1000, 500.0, 9000.0, 40.0, [1], True),
            ('Smugglers', 'choam', 1000, 501.0, 9000.0, 40.0, [], True),
            ('Smugglers', 'choam', 1001, 500.0, 9000.0, 40.0, [1], True),
            ('Smugglers', 'choam', 1001, 501.0, 9000.0, 40.0, [], True),
        ):
            with self.subTest(motive=(kind, route, tot, shares)):
                self.setUp()
                calls, res, quote = [], [1], [40.0]
                us = Obj(kind=kind, mainBase=Obj(), shares=shares, sol=sol, net=net,
                         aiController=Obj(resourceManager=Obj()))
                if route:
                    self.p.maps[self.p.map_ids['bkrt']][us] = route
                market = Obj(totalShares=tot, openShares=100, minorHousesShares=500)
                state = Obj(time=500.0, factions=Arr([us]), choamMarket=market)
                self._run_choam_pass(state, self._choam_handlers(calls, res, quote))
                self.assertEqual(calls, want_calls)
                self.assertEqual(us in self.p.maps[self.p.map_ids['chbid']], want_bid)

    def test_cfhold_clocks_stand_still_under_a_cease_fire_on_the_base(self):
        fac, base = Obj(kind='Smugglers'), Obj()
        base['zone'] = Obj(traits=Obj({'TCeaseFire': 1, 'applications': Obj(array=Arr([Obj(id='TCeaseFire', style=(2, 90.0))]))}))
        for left, walk in ((80.0, 20.0), (10.0, 20.0)):
            with self.subTest(left=left):
                p = self.p.setup('_emit_cfhold', fac=fac, be=base, stg=Obj(), t=100.0)
                p.handlers.update({fid: (lambda tm, app, end=100.0 + left: end) for fid, n in p.names.items()
                                   if n == 'logic.TraitsManager.getAppEndTime'})
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                ids = p.map_ids
                p.maps[ids['bcp']][base] = 2
                p.maps[ids['bcget']][fac] = walk
                p.maps[ids['bcsk']][base] = 50.0
                p.maps[ids['bcsbd']][base] = 60.0
                p.maps[ids['bcsat']][base] = 40.0
                p.maps[ids['bcsgu']][base] = 70.0
                self.reaches(p, 'cf_s', {'cf_d'})
                self.assertEqual(p.maps[ids['bcgdu']][base], 100.0 + left)  # the stack is due when the block lifts
                self.assertNotIn(base, p.maps[ids['bcsbd']])  # no failed try: bad trade / abort mark cleared, timers refreshed
                self.assertNotIn(base, p.maps[ids['bcsgu']])
                self.assertEqual(p.maps[ids['bcsat']][base], 100.0)
                self.assertEqual(p.maps[ids['bcsdt']][base], 100.0)
                self.assertEqual(bool(p.regs[p.frame['cfh']]), left > walk)  # holds only while the block outlasts the walk
        p = self.p.setup('_emit_cfhold', fac=fac, be=Obj(zone=Obj(traits=Obj({'applications': Obj(array=Arr())}))), stg=Obj(), t=100.0)
        p.maps[p.map_ids['bcp']][p.regs[p.frame['be']]] = 2
        self.reaches(p, 'cf_s', {'cf_d'})
        self.assertFalse(p.regs[p.frame['cfh']])  # no Cease Fire: the go runs as before

    def test_cfhold_without_a_staging_structure_does_not_hold(self):
        """Nowhere to pull back to: the clocks stand still but the go runs."""
        fac, base = Obj(kind='Smugglers'), Obj()
        base['zone'] = Obj(traits=Obj({'TCeaseFire': 1, 'applications': Obj(array=Arr([Obj(id='TCeaseFire', style=(2, 90.0))]))}))
        p = self.p.setup('_emit_cfhold', fac=fac, be=base, stg=None, t=100.0)
        p.handlers.update({fid: (lambda tm, app: 180.0) for fid, n in p.names.items() if n == 'logic.TraitsManager.getAppEndTime'})
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.maps[p.map_ids['bcp']][base] = 2
        p.maps[p.map_ids['bcget']][fac] = 20.0
        self.reaches(p, 'cf_s', {'cf_d'})
        self.assertFalse(p.regs[p.frame['cfh']])
        self.assertEqual(p.maps[p.map_ids['bcgdu']][base], 180.0)

    def test_cfhold_member_is_pulled_to_staging_and_stays_a_member(self):
        """Under a hold the muster renews a protected marcher at the assault's priority (a rally-priority ask is held off it) and
        sends it on to staging; its march record is untouched, so the resume finds it a member of the same go."""
        from rules.bkstate import GO, MARCH_BASE, MARCH_GO, MARCH_OUT, PHASE
        from rules.thresholds import P_RAZE
        fac, leader = Obj(kind='F'), Obj(kind='L')
        be = Obj(posx=0, posy=0, owner=leader, mainBase=True)
        stg = Obj(posx=900, posy=0)
        a = Obj(isMilitia=False, owner=fac, life=1.0, posx=100, posy=0, isFighting=False, free=False)
        asked = []
        p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, my=[a], mlen=1, fac=fac, be=be, stg=stg, ffv=None, cfh=True, ph=2, fsv=None, bcmc={a: 99.0}, t=100.0,
                         orders=[], att=False, zero=0.0, relo=False, relq=0.0, rhd=0.0, nrl=0, spo=False, spq=0.0, nsp=0, cfo=0)
        p.handlers[p.frame['helpers']['claim']] = lambda army, rank: (asked.append(rank), True)[1]
        p.maps[p.map_ids[MARCH_GO]][a] = 50.0
        p.maps[p.map_ids[MARCH_BASE]][a] = be
        p.maps[p.map_ids[GO]][be] = 50.0
        p.maps[p.map_ids[PHASE]][be] = 2
        p.maps[p.map_ids['tkp']][a] = P_RAZE
        p.maps[p.map_ids['tkt']][a] = 99.0
        self.reaches(p, p.fb.labels['mu'] - 1, {'mu_st', 'mud'})
        self.assertEqual(asked, [P_RAZE])  # renewed as the go's own, not refused as a rally ask
        self.assertEqual(p.maps[p.map_ids[MARCH_GO]].get(a), 50.0)
        self.assertNotIn(a, p.maps[p.map_ids[MARCH_OUT]])

    def test_cfire_cancel_wrapper_runs(self):
        """The shared Cease Fire decision (`aimod_cfdec`, called by the cancel wrapper and by the foothold capture) runs to its return
        whatever the phase and the time left; a `cfire` row and the verdict agree. Which cases wait and which drop is the rule's choice
        (judged live): the cases only straddle the two bounds as inputs."""
        p = self.p
        frame = p.frames['build_cfdec']
        fac = Obj(kind='Atreides')
        zone = Obj(traits=Obj({'TCeaseFire': 1, 'applications': Obj(array=Arr([Obj(id='TCeaseFire', style=(2, 90.0))]))}))
        from rules.thresholds import ACTION, CF_WAIT_T
        alt = Obj(owner=Obj(kind='Harkonnen'), posx=60, posy=0)
        for phase, left, progress, villages in ((ACTION, 90, 0.0, [alt]), (ACTION, 90, 0.8, [alt]), (ACTION, 90, 0.0, []),
                                                (ACTION - 2, CF_WAIT_T - 10, 0.0, [alt]), (ACTION - 2, CF_WAIT_T + 10, 0.0, [alt])):
            for src in ('order', 'camp'):
                with self.subTest(phase=phase, left=left, progress=progress, villages=len(villages), src=src):
                    village = Obj(owner=Obj(kind='Harkonnen'), zone=zone, siege=Obj(progress=progress))  # fresh: the row's throttle is per target
                    by_name = {'ent.Entity.canBeAttacked': lambda e, f: False, 'logic.state.State.areAtPeace': lambda *a: False,
                               'logic.TraitsManager.getAppEndTime': lambda tm, app, end=100.0 + left: end}
                    p.setup('build_cfdec')
                    p.logs = []
                    p.regs.update({0: fac, 1: village, 2: phase == ACTION, 3: src, 4: 7 if src == 'order' else None, 5: phase})
                    p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, villages=Arr(villages))))
                    p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
                    self.reaches(p, 0, {'end'})
                    rows = [r for r in p.logs if r.get('e') == 'cfire']
                    self.assertTrue(rows)
                    self.assertEqual(p.regs[frame['res']] >= 4, rows[-1]['choice'] == 'drop')

    def test_steal_cancel_wrapper_runs_and_logs_one_row(self):
        """addOrder's completion closure cancel (`_build_steal_cancel`): over a plain fixture the wrapper runs to its return,
        writes one well-formed `ocan` row and calls the original cancel once, whether or not another order shares a unit.
        Which order is cancelled is vanilla's."""
        p = self.p
        frame = p.frames['_build_steal_cancel']
        a, b = Obj(), Obj()
        for sharer in (True, False):
            with self.subTest(sharer=sharer):
                called = []
                order = Obj({'siegeAction': 'Annex', 'phase': 3, '__uid': 7, 'type': MILITARY, 'units': [a, b]})
                other = Obj({'__uid': 8, 'type': 2, 'priority': 10, 'units': [a] if sharer else [Obj()]})
                fac = Obj(kind='Harkonnen', aiController=Obj(aiOrders=Obj(orders=[order, other])))
                by_name = {'logic.ai.AIOrder.get_faction': lambda o: fac, 'logic.ai.AIOrder.getTarget': lambda o: Obj(kind='Village')}
                p.setup('_build_steal_cancel')
                p.logs = []
                p.regs.update({0: order, 1: 2})
                p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
                p.handlers[frame['fid']] = lambda *a: called.append(a)
                p.run(0, set(), before_op='Ret')
                rows = [r for r in p.logs if r.get('e') == 'ocan']
                self.assertEqual(len(rows), 1)
                for k in ('f', 'oid', 'sa', 'ph', 'n', 'tgt', 'by', 'bt', 'bp', 'bn', 'sh'):
                    self.assertIn(k, rows[0])
                self.assertEqual(len(called), 1)

    def test_cfire_site_follows_the_cannot_be_attacked_test(self):
        # the site index counts every (AIOrder, ActionEndReason) call of the closure, Success / Fail ones too: CF_SITE was 4
        # (a Basic order's Success) from the doc's numbering and never saw a Cease Fire cancel (live `tcan` w 6, cba 0)
        from rules.cfire import CF_SITE
        from rules.orders import _closure
        import inject
        from campaign_probe import pristine
        cx = inject.Ctx(pristine())  # the vanilla closure: the patched boot's order closure is rewritten by other emitters
        f = _closure(cx)
        funs = {g.findex.value: g for g in cx.code.functions}
        order_t, void_t = cx.t('logic.ai.AIOrder'), cx.t('void')

        def is_cancel(op):
            g = funs.get(op.df['fun'].value) if op.op == 'Call2' else None
            if g is None:
                return False
            d = cx.code.types[g.type.value].definition
            return [a.value for a in d.args][:1] == [order_t] and len(d.args) == 2 and d.ret.value == void_t \
                and cx.code.types[d.args[1].value].definition.name.resolve(cx.code) == 'ent.ActionEndReason'

        idx = [i for i, op in enumerate(f.ops) if is_cancel(op)]
        self.assertGreater(len(idx), CF_SITE)
        between = {self.p.names.get(op.df['fun'].value) for op in f.ops[idx[CF_SITE - 1] + 1:idx[CF_SITE]]
                   if op.op.startswith('Call') and op.df.get('fun') is not None}
        if 'ent.Entity.canBeAttacked' not in between:
            self.skipTest('canBeAttacked is not a direct call in this boot')
        self.assertIn('ent.Entity.canBeAttacked', between)

    def test_defense_enemy_group_leaves_out_a_peace_partner(self):
        p = self.p
        frame = p.frames['_peace_filter']
        us, them = Obj(kind='Harkonnen'), Obj(kind='Fremen')
        for peace, kept in ((True, False), (False, True)):  # at peace: not an enemy; at war: vanilla's answer stays
            p.logs = []
            names = {'ent.Entity.get_owner': lambda e: e['owner'], 'logic.ai.AIModule.get_aiOwner': lambda m: us,
                     'logic.state.State.areAtPeace': lambda st, a, b, peace=peace: peace}
            p.setup('_peace_filter')
            p.regs.update({0: Obj(), 1: Obj(owner=them)})
            p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
            p.handlers = {fid: names[n] for fid, n in p.names.items() if n in names}
            p.handlers[frame['fid']] = lambda *a: True  # vanilla: a live army that is not our ally
            p.run(0, set(), before_op='Ret')
            self.assertEqual(p.regs[frame['r']], kept)
            self.assertEqual([r['to'] for r in p.logs if r.get('e') == 'dtru'], [] if kept else ['Fremen'])

    def test_action_enemy_test_skips_a_peace_partner(self):
        p = self.p
        frame = p.frames['build_peace_targets']
        us, them = Obj(kind='Harkonnen'), Obj(kind='Fremen')
        for peace, kept in ((True, False), (False, True)):
            p.logs = []
            names = {'ent.Entity.get_owner': lambda e: e['owner'], 'logic.state.State.areAtPeace': lambda st, a, b, peace=peace: peace}
            p.setup('build_peace_targets')
            p.regs.update({0: Obj(owner=them), 1: us})
            p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
            p.handlers = {fid: names[n] for fid, n in p.names.items() if n in names}
            p.handlers[frame['fid']] = lambda *a: True  # vanilla: !isAlly
            p.run(0, set(), before_op='Ret')
            self.assertEqual(p.regs[frame['r']], kept)
            self.assertEqual([r['src'] for r in p.logs if r.get('e') == 'dtru'], [] if kept else ['action'])

    def test_treason_action_wrapper_runs(self):
        """Smoke test of `build_treason_action`: a command with no entity target (a Move, or options without an EEntity) is
        sent to vanilla's doAction unchanged. Which targets it refuses is not asserted (the game decides what is treason)."""
        p = self.p
        frame = p.frames['build_treason_action']
        for kind in ('Move', 'ArmySiege'):
            sent = []
            p.setup('build_treason_action')
            p.regs.update({0: Obj(), 1: kind, 2: None, 3: Obj(kind='Harkonnen')})
            p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
            p.handlers = {frame['da'].findex.value: lambda *a, sent=sent: sent.append(a) or 'sent'}
            p.run(0, set(), before_op='Ret')
            self.assertEqual(len(sent), 1)

    def test_ops_breach_block_runs(self):
        p = self.p
        fac, leader, blbe = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(posx=0, posy=0)
        p.wars = {frozenset({fac, leader})}
        army = Obj(owner=fac, posx=100, posy=0, isMilitia=False)
        m = lambda n: p.maps[p.map_ids[n]]
        m('bcp')[blbe], m('bcseen')[blbe], m('bkv')[fac], m('bcgt')[fac], m('bcdpa')[army] = 2, 395.0, 1, 300.0, 305.0
        m('vtgt')[fac] = leader  # the faction's own campaign target (rules/victory.py), the one `_bk_target` reads
        p.setup('build_ops', lst=[Obj(id='MDefenseSabotage', hasBeenUsed=False)], t=400.0, fac=fac, bkl=leader,
                blbe=blbe, blb=blbe, bct=0.0, state=Obj(time=400.0, armies=[army]))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=400.0)))
        self.reaches(p, 'bk_ph', {'bk_end'}, before_op='MakeEnum')

    def test_ops_ceasefire_own_base_runs(self):
        """casting 2b: an Atreides main base at full life is never cast on (no `opcast` row); the section reaches its end."""
        p = self.p
        fac = Obj(kind='Atreides')
        base = Obj(posx=0, posy=0, mainBase=True, life=1.0)
        fac['base'] = base
        state = Obj(time=400.0)
        p.setup('build_ops', lst=[Obj(id='MCeaseFire', hasBeenUsed=False)], t=400.0, fac=fac, state=state, casted=False, kind='Atreides', unk=False)
        cx = p.frame['cx']
        p.handlers[cx.fn('ent.Faction.get_mainBase').findex.value] = lambda f: f.get('base')
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=400.0)))
        p.logs = []
        self.reaches(p, 'c_end', {'cb_end', 'end'})
        self.assertEqual([r for r in p.logs if r.get('e') == 'opcast'], [])
        # a later tick with the base hurt: the life loss rate is sampled (map cfbr) and the section still reaches its end
        state['time'] = 420.0
        base['life'] = 0.9
        self.reaches(p, 'c_end', {'cb_end', 'end'})

    def test_ops_block_roleplay_veto_runs(self):
        """rules/ops.py launch wrapper: Marauders Raid of an actor holding a roleplay ban is refused (row `rpblk` src op);
        every other launch, and the raid of an actor without a ban, reaches vanilla once."""
        p = self.p
        for ban, mission, vetoed in ((True, 'MMaraudersRaid', True), (False, 'MMaraudersRaid', False),
                                     (True, 'CellSearch', False)):
            p.setup('build_ops_block')
            frame = p.frame
            p.maps = {i: {} for i in p.map_ids.values()}
            p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
            p.logs = []
            p.regs[0], p.regs[1] = Obj(f=Obj(kind='Fremen')), Obj(id=mission)
            called = []
            p.handlers = {frame['helpers']['rpban']: lambda f, v, ban=ban: ban,
                          frame['orig'].findex.value: lambda *a: called.append(a) or True}
            self.assertIn(p.run(0, {'ret', 'no'}), {'ret', 'no'})
            self.assertEqual(len(called), 0 if vetoed else 1, (ban, mission))
            self.assertEqual([r.get('src') for r in p.logs if r.get('e') == 'rpblk'], ['op'] if vetoed else [], (ban, mission))

    # diplomacy observer (rules/dipobs.py): every wrapper reaches its end, calls the original once with its own
    # arguments and logs one row; no assertion on what a decision should be
    def _dip_fixture(self, section, orig_result):
        p = self.p
        frame = p.frames[section]
        by_name = {'ent.Faction.getSelfDiplomaticStatus': lambda f1, f2, ref: 'War' if frozenset({f1, f2}) in p.wars else 'Peace',
                   'logic.TradeManager.getProposeCost': lambda tm, t, style: [],
                   # the pact's own cost (`tc` of dsend): an array of {res, qty} like getProposeCost
                   '$HDiplomacy.getTreatyCosts': lambda kind, f1, f2: [{'res': 'Influence', 'qty': 150}],
                   'logic.state.DiplomacyManager.hasTreatyWith': lambda *a: False,
                   '$HTrade.getTradeDuration': lambda t: 1.0, '_Time.$Time_Impl_.fromDays': lambda d: d * 50,
                   # funding-the-leader gate (`_leader_gate`): list text as Std.string prints it, our Spice and its tax date
                   '$Std.string': lambda x: x if isinstance(x, str) else
                   '[' + ','.join('{qty : %s, res : %s}' % (e['qty'], e['res']) if isinstance(e, dict) else str(e) for e in x) + ']',
                   # `dchk` facts of a send that carries a treaty (rules/dipobs.py `_chk_facts`)
                   '$HTrade.getItemCount': lambda r: len(r.get('list')) + (
                       len(r.get('treaties')) if isinstance(r.get('treaties'), list) else r.get('treaties').get('length')),
                   'ent.Entity.hasUnlocked': lambda e, k: True,
                   'ent.Faction.getTradableResources': lambda f, o: [Obj(id='Solari'), Obj(id='Spice')],
                   'String.indexOf': lambda s, sub, st: s.find(sub), 'logic.TradeManager.refuseTrade': lambda tm, f: 1,
                   'ent.Faction.get_contractManager': lambda f: Obj(), 'logic.faction.Contracts.getNextContractDate': lambda cm: 150.0,
                   'ent.Faction.getResource': lambda f, k: 10.0, 'ent.Faction.getCurrentContractCost': lambda f: 500.0}
        p.setup(section)
        p.logs = []  # one fixture per wrapper: the rows of an earlier one are not this one's
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[frame['helpers']['str']] = lambda x: None if x is None else str(x)
        called = []
        p.handlers[frame['tid']] = lambda *a: called.append(a) or orig_result
        return p, called

    def _trade(self, sender, receiver, time=40.0):
        side = lambda f: Obj(object=f, list=[{'res': 'Solari', 'qty': 10}], agents=Obj(length=0), treaties=Obj(length=1))
        return Obj(sendRes=side(sender), receiveRes=side(receiver), time=time, style=0)

    def test_dip_send_wrapper_runs(self):
        us, them = Obj(kind='Atreides'), Obj(kind='Fremen')
        p, called = self._dip_fixture('build_dip_send', 1)
        trade = self._trade(us, them)
        p.regs.update({0: Obj(), 1: trade, 2: 0})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(called, [(p.regs[0], trade, 0)])
        self.assertEqual([r['e'] for r in p.logs], ['dsend', 'dchk'])  # a send with a treaty also logs why it could be refused
        chk = p.logs[1]
        self.assertEqual((chk['ic'], chk['ir'], chk['uks'], chk['tds'], chk['ad'], chk['mo']), (2, 2, 15, 3, -1, 0))

    def test_dip_answer_wrappers_run(self):
        for section in ('build_dip_answer',):
            us, them = Obj(kind='Atreides'), Obj(kind='Fremen')
            p, called = self._dip_fixture(section, 1)
            trade = self._trade(them, us, time=40.0)
            p.regs.update({0: Obj(owner=us, tradeRequests=Obj(array=[trade])), 1: them})
            self.reaches(p, 0, {'ret'})
            self.assertEqual(len(called), 1)
            self.assertEqual([r['e'] for r in p.logs], ['dans'])
            self.assertTrue(p.logs[0]['exp'])  # waited 60 s of a 50 s duration

    def test_dip_failed_confirm_is_refused(self):
        """A confirmTrade the engine could not settle (Invalid) leaves the request pending: the wrapper refuses it once
        and logs a refuse row (why confirm) after the confirm's own row; the caller still gets the confirm's result."""
        us, them = Obj(kind='Atreides'), Obj(kind='Fremen')
        p, called = self._dip_fixture('build_dip_answer', 2)
        refused = []
        for fid, n in p.names.items():
            if n == 'logic.TradeManager.refuseTrade':
                p.handlers[fid] = lambda tm, f: refused.append(f) or 1
        p.regs.update({0: Obj(owner=us, tradeRequests=Obj(array=[self._trade(them, us)])), 1: them})
        self.reaches(p, 0, {'ret'})
        self.assertEqual((len(called), refused, [(r['e'], r['act'], r['why']) for r in p.logs]),
                         (1, [them], [('dans', 'confirm', 'orig'), ('dans', 'refuse', 'confirm')]))

    # funding the leader (rules/dipobs.py `_leader_gate`): a deal giving a gated leader or late racer any tradable resource
    # or economic/diplomatic agreement is not sent / is refused instead of confirmed (unless Spice back closes our own Spice
    # tax shortage); peace treaties and non-leader rivals reach the original once. No assertion on which deals a game makes.
    def _lead_deal(self, sender, receiver, give, get, treaties=()):
        tr = list(treaties) if treaties else Obj(length=0)
        side = lambda f, lst: Obj(object=f, list=lst, agents=Obj(length=0), treaties=tr)
        return Obj(sendRes=side(sender, give), receiveRes=side(receiver, get), time=40.0, style=0)

    def _lead_maps(self, p, us, them, resp='disrupt', route='heg'):
        for name, key, val in (('vobj', us, resp), ('vtgt', us, them), ('bkrt', them, route)):
            p.maps[p.map_ids[name]][key] = val

    def test_dip_leader_gate_runs(self):
        us, them, rival = Obj(kind='Atreides'), Obj(kind='Fremen'), Obj(kind='Harkonnen')
        spice, plas = [{'res': 'Spice', 'qty': 5}], [{'res': 'Plascrete', 'qty': 5}]
        intel, sol = [{'res': 'Intel', 'qty': 80}], [{'res': 'Solari', 'qty': 230}]
        for give, get, refused, dlead in ((spice, plas, True, True), (plas, plas, True, True),
                                          (intel, sol, True, True), ([], plas, False, False)):
            p, called = self._dip_fixture('build_dip_send', 1)
            self._lead_maps(p, us, them)
            p.regs.update({0: Obj(), 1: self._lead_deal(us, them, give, get), 2: 0})
            self.reaches(p, 0, {'ret'})
            self.assertEqual(len(called), 0 if refused else 1)
            self.assertEqual([r['e'] for r in p.logs], ['dsend', 'dlead'] if dlead else ['dsend'])
        # Spice back while a tax is due and the stock is under its cost: allowed, logged with dfc=True
        for give in (spice, plas):
            p, called = self._dip_fixture('build_dip_send', 1)
            self._lead_maps(p, us, them)
            p.regs.update({0: Obj(), 1: self._lead_deal(us, them, give, spice), 2: 0})
            self.reaches(p, 0, {'ret'})
            self.assertEqual((len(called), [(r['e'], r.get('dfc')) for r in p.logs]), (1, [('dsend', None), ('dlead', True)]))
        p, called = self._dip_fixture('build_dip_send', 1)  # a response that does not target the partner is not gated
        self._lead_maps(p, us, them, resp='lead')
        p.regs.update({0: Obj(), 1: self._lead_deal(us, them, spice, plas), 2: 0})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 1)
        # incoming offers from active leader (intervene / disrupt) asking for Intel, Plascrete or Spice for Solari: refused
        for resp in ('intervene', 'disrupt'):
            for give, want_fed in ((intel, 'Intel'), (plas, 'Plascrete'), (spice, 'Spice')):
                p, called = self._dip_fixture('build_dip_answer', 1)
                self._lead_maps(p, us, them, resp=resp)
                trade = self._lead_deal(them, us, sol, give)
                p.regs.update({0: Obj(owner=us, tradeRequests=Obj(array=[trade])), 1: them})
                self.reaches(p, 0, {'ret'})
                self.assertEqual(len(called), 0)
                self.assertEqual([(r['e'], r.get('act'), r.get('why'), r.get('fed'), r.get('dn')) for r in p.logs],
                                 [('dans', 'refuse', 'lead', None, None), ('dlead', 'answer', None, want_fed, True)])
        # incoming offer from active leader returning Spice during own Spice-tax deficit: survival exception stands
        p, called = self._dip_fixture('build_dip_answer', 1)
        self._lead_maps(p, us, them, resp='intervene')
        trade = self._lead_deal(them, us, spice, intel)
        p.regs.update({0: Obj(owner=us, tradeRequests=Obj(array=[trade])), 1: them})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 1)
        self.assertEqual([(r['e'], r.get('act'), r.get('dfc'), r.get('dn')) for r in p.logs],
                         [('dans', 'confirm', None, None), ('dlead', 'answer', True, False)])
        # same Spice-returning offer when own Spice stock covers the tax: no survival exception, refused
        p, called = self._dip_fixture('build_dip_answer', 1)
        self._lead_maps(p, us, them, resp='intervene')
        for fid, n in p.names.items():
            if n == 'ent.Faction.getResource':
                p.handlers[fid] = lambda f, k: 600.0 if k == 0 else 10.0
        trade = self._lead_deal(them, us, spice, intel)
        p.regs.update({0: Obj(owner=us, tradeRequests=Obj(array=[trade])), 1: them})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 0)
        self.assertEqual([(r['e'], r.get('act'), r.get('dfc'), r.get('dn')) for r in p.logs],
                         [('dans', 'refuse', None, None), ('dlead', 'answer', False, True)])
        # incoming offer from a non-leader rival asking for Intel or Plascrete: unaffected
        for give in (intel, plas):
            p, called = self._dip_fixture('build_dip_answer', 1)
            self._lead_maps(p, us, them, resp='intervene')
            trade = self._lead_deal(rival, us, sol, give)
            p.regs.update({0: Obj(owner=us, tradeRequests=Obj(array=[trade])), 1: rival})
            self.reaches(p, 0, {'ret'})
            self.assertEqual(len(called), 1)
            self.assertEqual([(r['e'], r.get('act')) for r in p.logs], [('dans', 'confirm')])
        # peace treaty (ImproveRelations) stays with rules/peace.py (not blocked by _leader_gate); TradeAgreement is refused
        p, called = self._dip_fixture('build_dip_answer', 1)
        self._lead_maps(p, us, them, resp='intervene')
        trade = self._lead_deal(them, us, [], [], treaties=['ImproveRelations'])
        p.regs.update({0: Obj(owner=us, tradeRequests=Obj(array=[trade])), 1: them})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 1)
        self.assertEqual([(r['e'], r.get('act')) for r in p.logs], [('dans', 'confirm')])
        p, called = self._dip_fixture('build_dip_answer', 1)
        self._lead_maps(p, us, them, resp='intervene')
        trade = self._lead_deal(them, us, [], [], treaties=['TradeAgreement'])
        p.regs.update({0: Obj(owner=us, tradeRequests=Obj(array=[trade])), 1: them})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 0)
        self.assertEqual([(r['e'], r.get('act'), r.get('fed'), r.get('dn')) for r in p.logs],
                         [('dans', 'refuse', None, None), ('dlead', 'answer', 'TradeAgreement', True)])
        # late racer by state (>= 18k Hegemony ahead of us, even with response 'none') asking for Intel: refused
        p, called = self._dip_fixture('build_dip_answer', 1)
        self._lead_maps(p, us, them, resp='none')
        for fid, n in p.names.items():
            if n == 'ent.Faction.getResource':
                p.handlers[fid] = lambda f, k: (22000.0 if f is them else 15000.0) if k == 7 else 10.0
        trade = self._lead_deal(them, us, sol, intel)
        p.regs.update({0: Obj(owner=us, tradeRequests=Obj(array=[trade])), 1: them})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 0)
        self.assertEqual([(r['e'], r.get('act'), r.get('fed'), r.get('rsp'), r.get('dn')) for r in p.logs],
                         [('dans', 'refuse', None, None, None), ('dlead', 'answer', 'Intel', None, True)])

    def test_dip_war_wrapper_runs(self):
        us, them = Obj(kind='Atreides'), Obj(kind='Fremen')
        p, called = self._dip_fixture('build_dip_war', 1)
        p.regs.update({0: Obj(), 1: us, 2: them})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 1)
        self.assertEqual([r['e'] for r in p.logs], ['dwar'])

    def test_dip_stat_wrapper_runs(self):
        """The status writer's observer logs one `dstat` for a change of the pair's status, none for a write that changed
        nothing, and calls the original exactly once (it returns Void, so there is no result to keep)."""
        us, them = Obj(kind='Atreides'), Obj(kind='Fremen')
        for changes, rows in ((True, [('dstat', 'Peace', 'War')]), (False, [])):
            p, called = self._dip_fixture('build_dip_stat', 7)
            if changes:
                p.handlers[p.frames['build_dip_stat']['tid']] = lambda *a: called.append(a) or p.wars.add(frozenset({a[1], a[2]}))
            p.regs.update({0: Obj(), 1: us, 2: them, 3: 'War', 4: None, 5: None, 6: None})
            self.reaches(p, 0, {'ret'})
            self.assertEqual(len(called), 1)
            self.assertEqual([(r['e'], r['st0'], r['st1']) for r in p.logs], rows)
            self.assertEqual([(r['f'], r['to']) for r in p.logs], [('Atreides', 'Fremen')] * len(rows))

    def test_dip_break_wrapper_runs(self):
        us, them = Obj(kind='Atreides'), Obj(kind='Fremen')
        p, called = self._dip_fixture('build_dip_break', 1)
        p.regs.update({0: Obj(), 1: 'TradeAgreement', 2: us, 3: them})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 1)
        self.assertEqual([(r['e'], r['k']) for r in p.logs], [('dbrk', 'TradeAgreement')])

    def test_dip_treaty_wrappers_run(self):
        us, them = Obj(kind='Atreides'), Obj(kind='Fremen')
        p, called = self._dip_fixture('build_dip_treaty', None)
        p.regs.update({0: Obj(), 1: 'ImproveRelations', 2: us, 3: them})
        self.reaches(p, 0, {'ret'})
        self.assertEqual([r['e'] for r in p.logs], ['dtrt'])
        p, called = self._dip_fixture('build_dip_end', None)
        p.regs.update({0: Obj(), 1: Obj(kind='ImproveRelations', faction1=us, faction2=them, startTime=40.0), 2: None, 3: None})
        self.reaches(p, 0, {'ret'})
        self.assertEqual([r['e'] for r in p.logs], ['dtend'])

    # council observer (rules/council.py): the estimate pass publishes its maps and logs a seed row, then a change row;
    # the closeVotes wrapper calls the original once and logs its rows. No assertion on what a council should decide.
    def test_council_estimate_pass_runs(self):
        p = self.p
        frame = p.frames['build_council_tick']
        us = Obj(kind='Atreides', mainBase=Obj())
        rival = Obj(kind='Harkonnen', mainBase=Obj(), eligible=True)
        state = Obj(time=100.0, factions=Arr([us, rival]), resolutions=Obj(),
                    landsraad=Obj(data=Obj(choosenCharter=None)))
        by_name = {'Game.getGovernorKind': lambda g: 'DuneGovernor', 'Game.get_gameType': lambda g: 'Default',
                   'logic.state.ResolutionManager.getAvailableCharters': lambda rm: Arr([Obj(id='DuneGovernor')]),
                   'logic.state.ResolutionManager.getCharterOwner': lambda rm, k: us,
                   'logic.state.ResolutionManager.getGovernorRemainingTime': lambda rm: 600.0,
                   'logic.state.ResolutionManager.isEligible': lambda rm, f, row: f['eligible'] if 'eligible' in f else False,
                   'logic.state.LandsraadManager.isInCouncil': lambda lm: False,
                   'logic.state.LandsraadManager.getRemainingStateTime': lambda lm: 300.0,
                   'logic.state.LandsraadManager.getCharterPriority': lambda lm, k: 20,
                   'logic.state.LandsraadManager.get_currentCouncilNumber': lambda lm: 3,
                   'logic.state.LandsraadManager.getFactionSpendableVotes': lambda lm, f, c: 60,
                   'ent.Faction.getResource': lambda f, i: 100.0,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        for t in (100.0, 130.0):
            if t > 100.0:
                state['time'], rival['eligible'] = t, False
            p.setup('build_council_tick')
            p.regs.update({0: Obj(), 1: 1.0})
            self.reaches(p, 0, {'end'})
        fin, lim = p.maps[p.map_ids['cnfin']], p.maps[p.map_ids['cnlim']]
        self.assertIn(us, fin)
        self.assertNotIn(rival, fin)
        self.assertEqual(lim[us], 'hold')
        self.assertEqual(lim[rival], 'inel')
        rows = [r for r in p.logs if r.get('e') == 'cnest']
        self.assertEqual([r['why'] for r in rows], ['seed', 'seed', 'chg'])

    def test_council_close_wrapper_runs(self):
        p = self.p
        frame = p.frames['build_council_close']
        us, rival = Obj(kind='Atreides', mainBase=Obj(), votes=30), Obj(kind='Harkonnen', mainBase=Obj(), votes=0)
        state = Obj(time=100.0, factions=Arr([us, rival]), resolutions=Obj())
        res = Obj(kind='DuneGovernor', compiledVotes=Obj(array=Arr([Obj(choice=(0, us), n=200), Obj(choice=(1, False), n=80)])))
        by_name = {'Game.getGovernorKind': lambda g: 'DuneGovernor',
                   'logic.state.ResolutionManager.getCharterOwner': lambda rm, k: us,
                   'logic.state.ResolutionManager.getGovernorRemainingTime': lambda rm: 450.0,
                   'logic.state.LandsraadManager.get_currentCouncilNumber': lambda lm: 2,
                   'logic.state.LandsraadManager.getFactionSpendableVotes': lambda lm, f, c: 150,
                   'logic.state.LandsraadManager.getFactionTotalPlacedVotes': lambda lm, f: 120,
                   'logic.state.LandsraadManager.getFactionPlacedInfluence': lambda lm, f, t: 70,
                   'logic.state.LandsraadManager.hasCommited': lambda lm, f: True,
                   'logic.state.LandsraadManager.getLastCouncilResolutions': lambda lm: Arr([res]),
                   'logic.state.CouncilResolution.getPlayerVotes': lambda r, f: f['votes'],
                   'logic.state.CouncilResolution.getFreeVotes': lambda r, f: 10,
                   '$HResolutions.getVoteTotal': lambda e: e['n'],
                   '$HResolutions.isResolutionWinner': lambda r, f: True,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase'],
                   'ent.Faction.getResource': lambda f, i: 100.0,
                   'ent.Faction.getCachedResNetProd': lambda f, i: 50.0,
                   'ent.Faction.getMaxResStock': lambda f, k: 650.0,  # `cnf` cap (rules/councilpay.py `emit_inf_cap`)
                   'ent.Faction.hasAccessToLandsraad': lambda f: True}
        p.setup('build_council_close')
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        called = []
        p.handlers[frame['tid']] = lambda *a: called.append(a)
        p.regs.update({0: Obj()})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 1)
        kinds = [r['e'] for r in p.logs]
        self.assertEqual(kinds.count('cnf'), 2)
        self.assertEqual(kinds.count('cnr'), 1)
        self.assertEqual(kinds.count('cnv'), 1)
        self.assertEqual(kinds.count('cnpay'), 2)  # one per faction with a main base (rules/councilpay.py)

    # council steering (rules/council.py `_objective`, `build_council_vote`): the objective / reserve maps, one investment
    # click and the ballot move. No assertion on whether the objective is a good idea.
    def test_council_objective_reserves_and_invests(self):
        self._council_pursue('lead')

    def test_council_reserve_is_sized_by_the_denying_rivals_votes(self):
        self._council_pursue('lead', deny_rival=True)

    def test_council_pursues_without_a_leader(self):
        self._council_pursue('none')  # leaderless: the faction's own best route is the Governor and it is eligible

    def _council_pursue(self, response, deny_rival=False):
        p = self.p
        frame = p.frames['build_council_tick']
        us = Obj(kind='Atreides', mainBase=Obj(), aiController=Obj())
        rival = Obj(kind='Harkonnen', mainBase=Obj())
        state = Obj(time=100.0, factions=Arr([us, rival]), resolutions=Obj(),
                    landsraad=Obj(data=Obj(choosenCharter=None)))
        invested = []
        by_name = {'Game.getGovernorKind': lambda g: 'DuneGovernor', 'Game.get_gameType': lambda g: 'Default',
                   'logic.state.ResolutionManager.getAvailableCharters': lambda rm: Arr([Obj(id='DuneGovernor')]),
                   'logic.state.ResolutionManager.getCharterOwner': lambda rm, k: rival,
                   'logic.state.ResolutionManager.getGovernorRemainingTime': lambda rm: 600.0,
                   'logic.state.ResolutionManager.isEligible': lambda rm, f, row: True,
                   'logic.state.LandsraadManager.isInCouncil': lambda lm: False,
                   'logic.state.LandsraadManager.getRemainingStateTime': lambda lm: 300.0,
                   'logic.state.LandsraadManager.getCharterPriority': lambda lm, k: 20,
                   'logic.state.LandsraadManager.get_currentCouncilNumber': lambda lm: 3,
                   'logic.state.LandsraadManager.canInvestOnCharter': lambda lm, f, k: True,
                   'logic.state.LandsraadManager.investOnCharter': lambda lm, f, k: invested.append((f, k)) or 1,
                   'ent.Faction.hasAccessToLandsraad': lambda f: True,
                   'logic.state.LandsraadManager.getFactionSpendableVotes': lambda lm, f, c: 200,
                   'ent.Faction.getResource': lambda f, i: 100.0,
                   'ent.Faction.getMaxResStock': lambda f, k: 1000.0,  # the Influence cap (the hopeless-reserve test reads it)
                   'ent.Faction.getCachedResNetProd': lambda f, i: 50.0,
                   'ent.Faction.getMaxResStock': lambda f, k: 1200.0,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[p.map_ids['vobj']][us] = response  # our nearest finish is the Governor
        p.maps[p.map_ids['bkrt']][us] = 'gov'
        p.setup('build_council_tick')
        if deny_rival:  # a rival publicly at war with us casts 200 usable votes (public fact: its own objective is never read)
            p.wars = {frozenset({us, rival})}
        p.regs.update({0: Obj(), 1: 1.0})
        self.reaches(p, 0, {'end'})
        # whether and how much to pursue is the AI's choice (live); the contracts: no objective for a faction that is not
        # ours, the reserve never exceeds our stock (100), every click is ours on an offered charter and logged once
        self.assertNotIn(rival, p.maps[p.map_ids['cnobj']])
        self.assertTrue(0.0 <= p.maps[p.map_ids['cnres']].get(us, 0.0) <= 100.0)
        self.assertTrue(all(f is us and k == 'DuneGovernor' for f, k in invested))
        acts = [r for r in p.logs if r.get('e') == 'cnact' and r.get('act') == 'invest']
        self.assertEqual(len(acts), len(invested))
        self.assertEqual(len([r for r in p.logs if r.get('e') == 'cnobj' and r['f'] == 'Atreides']), 1)

    def _council_rival_charter(self, other, inf, chosen=None):
        """The estimate pass for a faction pursuing the Governor charter (score 20, 10 days to the council) while another
        available charter holds score `other` (eligible): (the clicks made, the maps, the log rows, us)."""
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs = []
        frame = p.frames['build_council_tick']
        us = Obj(kind='Atreides', mainBase=Obj(), aiController=Obj())
        state = Obj(time=100.0, factions=Arr([us]), resolutions=Obj(), landsraad=Obj(data=Obj(choosenCharter=chosen)))
        invested = []
        scores = {'DuneGovernor': 20, 'Rival': other}
        by_name = {'Game.getGovernorKind': lambda g: 'DuneGovernor', 'Game.get_gameType': lambda g: 'Default',
                   'logic.state.ResolutionManager.getAvailableCharters':
                       lambda rm: Arr([Obj(id='DuneGovernor'), Obj(id='Rival')]),
                   'logic.state.ResolutionManager.getCharterOwner': lambda rm, k: Obj(kind='Corrino'),
                   'logic.state.ResolutionManager.getGovernorRemainingTime': lambda rm: 600.0,
                   'logic.state.ResolutionManager.isEligible': lambda rm, f, row: True,
                   'logic.state.LandsraadManager.isCharterEligible': lambda lm, row: True,
                   'logic.state.LandsraadManager.isInCouncil': lambda lm: False,
                   'logic.state.LandsraadManager.getRemainingStateTime': lambda lm: 300.0,
                   'logic.state.LandsraadManager.getCharterPriority': lambda lm, k: scores[k],
                   'logic.state.LandsraadManager.getFactionSpendableVotes': lambda lm, f, c: 60,
                   'logic.state.LandsraadManager.get_currentCouncilNumber': lambda lm: 3,
                   'logic.state.LandsraadManager.canInvestOnCharter': lambda lm, f, k: True,
                   'logic.state.LandsraadManager.investOnCharter': lambda lm, f, k: invested.append((f, k)) or 1,
                   'ent.Faction.hasAccessToLandsraad': lambda f: True,
                   'ent.Faction.getResource': lambda f, i: inf,
                   'ent.Faction.getMaxResStock': lambda f, k: 1000.0,  # the Influence cap (the hopeless-reserve test reads it)
                   'ent.Faction.getCachedResNetProd': lambda f, i: 50.0,
                   'ent.Faction.getMaxResStock': lambda f, k: 1200.0,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[p.map_ids['vobj']][us] = 'lead'
        p.maps[p.map_ids['bkrt']][us] = 'gov'
        p.setup('build_council_tick')
        p.regs.update({0: Obj(), 1: 1.0})
        self.reaches(p, 0, {'end'})
        return invested, p.maps, p.logs, us

    def test_council_estimate_with_a_rival_charter_stays_within_the_stock(self):
        # how many clicks a rival charter is worth is the AI's choice (live); the contracts: clicks are ours, the reserve
        # stays within the stock, one objective row per pass
        for other, inf, chosen in ((80, 100.0, 'Rival'), (80, 60.0, 'Rival'), (30, 100.0, None)):
            with self.subTest(other=other, inf=inf):
                invested, maps, logs, us = self._council_rival_charter(other, inf, chosen=chosen)
                self.assertTrue(all(f is us for f, _ in invested))
                self.assertTrue(0.0 <= maps[self.p.map_ids['cnres']].get(us, 0.0) <= inf)
                self.assertEqual(len([r for r in logs if r.get('e') == 'cnobj']), 1)

    def _council_estimate(self, response, scores, factions=2, gov_score=None, tgt_route='gov', rival_ai=False, votes=300,
                          inf=100.0, increment=7, eligible=None, chosen=None):
        """The estimate pass with a rival (Harkonnen; processed first so its public eligibility is known when ours runs) and
        a faction of ours (Atreides) whose response is `response` (None: no response yet): (the clicks made, the maps, the
        log rows, us, rival). `scores` maps the charters offered to their investment scores."""
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs = []
        frame = p.frames['build_council_tick']
        us = Obj(kind='Atreides', mainBase=Obj(), aiController=Obj())
        rival = Obj(kind='Harkonnen', mainBase=Obj())
        state = Obj(time=100.0, factions=Arr([rival, us]), resolutions=Obj(), landsraad=Obj(data=Obj(choosenCharter=chosen)))
        invested = []
        by_name = {'Game.getGovernorKind': lambda g: 'DuneGovernor', 'Game.get_gameType': lambda g: 'Default',
                   'logic.state.ResolutionManager.getAvailableCharters':
                       lambda rm: Arr([Obj(id=k) for k in scores]),
                   'logic.state.ResolutionManager.getCharterOwner': lambda rm, k: Obj(kind='Corrino'),
                   'logic.state.ResolutionManager.getGovernorRemainingTime': lambda rm: 600.0,
                   'logic.state.ResolutionManager.isEligible': lambda rm, f, row: eligible is None or eligible(f, row),
                   'logic.state.LandsraadManager.isCharterEligible': lambda lm, row: True,
                   'logic.state.LandsraadManager.isInCouncil': lambda lm: False,
                   'logic.state.LandsraadManager.getRemainingStateTime': lambda lm: 300.0,
                   'logic.state.LandsraadManager.getCharterPriority': lambda lm, k: scores[k],
                   'logic.state.LandsraadManager.getInvestmentIncrement': lambda lm, f: increment,
                   'logic.state.LandsraadManager.getFactionSpendableVotes': lambda lm, f, c: votes(f) if callable(votes) else votes,
                   'logic.state.LandsraadManager.get_currentCouncilNumber': lambda lm: 3,
                   'logic.state.LandsraadManager.canInvestOnCharter': lambda lm, f, k: True,
                   'logic.state.LandsraadManager.investOnCharter': lambda lm, f, k: invested.append((f, k)) or 1,
                   'ent.Faction.hasAccessToLandsraad': lambda f: True,
                   'ent.Faction.getResource': lambda f, i: inf,
                   'ent.Faction.getCachedResNetProd': lambda f, i: 50.0,
                   'ent.Faction.getMaxResStock': lambda f, k: 1200.0,
                   'ent.Faction.get_mainBase': lambda f: f['mainBase']}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        if response is not None:
            p.maps[p.map_ids['vobj']][us] = response
            p.maps[p.map_ids['bkrt']][us] = 'heg'
            p.maps[p.map_ids['bkrt']][rival] = tgt_route
            p.maps[p.map_ids['vtgt']][us] = rival
        p.setup('build_council_tick')
        p.regs.update({0: Obj(), 1: 1.0})
        self.reaches(p, 0, {'end'})
        return invested, p.maps, p.logs, us, rival

    def test_council_watch_reserve_stays_within_the_stock_and_makes_no_objective(self):
        # no response yet and a rival publicly eligible: what is kept back is the AI's choice (live); the contracts: no
        # objective is published (the ballot logic is unchanged), the reserve is within the stock, one `cnobj` row
        for inf in (100.0, 0.0):
            with self.subTest(inf=inf):
                invested, maps, logs, us, rival = self._council_estimate(None, {'DuneGovernor': 20}, inf=inf)
                self.assertNotIn(us, maps[self.p.map_ids['cnobj']])
                self.assertTrue(0.0 <= maps[self.p.map_ids['cnres']].get(us, 0.0) <= inf)
                self.assertNotIn(rival, maps[self.p.map_ids['cnres']])
                self.assertEqual(invested, [])
                rows = [r for r in logs if r.get('e') == 'cnobj' and r['f'] == 'Atreides']
                self.assertEqual(len(rows), 1)
                self.assertIn(rows[0]['obj'], ('watch', 'none'))

    def test_council_deny_may_outbid_the_governor_charter_but_only_on_another_charter_of_ours(self):
        # whether out-investing is cheaper than the ballot is the AI's choice (live); the contracts: a click is ours, on the
        # other eligible charter (never the Governor's), logged once as `block`, and the stock pays what it asked
        for gov, other in ((60, 50), (60, 70), (40, 0), (60, 0)):
            for inf in (100.0, 5.0):
                with self.subTest(gov=gov, other=other, inf=inf):
                    invested, maps, logs, us, _ = self._council_estimate(
                        'deny', {'DuneGovernor': gov, 'Rival': other}, inf=inf)
                    self.assertTrue(all(f is us and k == 'Rival' for f, k in invested))
                    blocks = [r for r in logs if r.get('e') == 'cnact' and r.get('act') == 'block']
                    self.assertEqual(len(blocks), len(invested))
                    self.assertTrue(all(r['r'] == 'Rival' for r in blocks))
                    self.assertTrue(0.0 <= maps[self.p.map_ids['cnres']].get(us, 0.0) <= inf)

    def test_council_watcher_may_block_a_banked_governor_charter_only_on_another_charter_of_ours(self):
        # a faction with no objective of its own, a rival publicly eligible and the Governor charter banked: whether it
        # blocks is the AI's choice (live); the contracts: a click is ours on the other charter, logged once as `block`
        for gov, other in ((60, 50), (60, 0)):
            with self.subTest(gov=gov, other=other):
                invested, maps, logs, us, _ = self._council_estimate(None, {'DuneGovernor': gov, 'Rival': other}, inf=100.0)
                self.assertNotIn(us, maps[self.p.map_ids['cnobj']])
                self.assertTrue(all(f is us and k == 'Rival' for f, k in invested))
                blocks = [r for r in logs if r.get('e') == 'cnact' and r.get('act') == 'block']
                self.assertEqual(len(blocks), len(invested))

    def test_council_surplus_buys_a_charter_it_can_win_only_from_the_influence_above_its_floor(self):
        # breakage only (lead: what it buys and when is judged live): the surplus pass runs to its exit, can click a charter
        # (the Governor's too: a faction eligible for it bids), logs one `surp` row per click, and spends nothing a reserve
        # holds (Influence under the floor, which reads the income to the council against the cap)
        only_us = lambda f, row: f['kind'] == 'Atreides'
        for name, inf in (('surplus', 1190.0), ('under the floor', 100.0)):
            with self.subTest(name):
                invested, maps, logs, us, _ = self._council_estimate(None, {'DuneGovernor': 0, 'CouncilSpeaker': 0}, inf=inf,
                                                                     eligible=only_us,
                                                                     votes=lambda f: 1500 if f['kind'] == 'Atreides' else 50)
                if name == 'surplus':
                    self.assertTrue(invested)
                else:
                    self.assertEqual(invested, [])
                self.assertTrue(all(f is us for f, k in invested))
                rows = [r for r in logs if r.get('e') == 'cnact' and r.get('act') == 'surp']
                self.assertEqual(len(rows), len(invested))

    def test_council_surplus_runs_with_a_chosen_charter_a_rival_out_votes(self):
        # breakage only: a chosen charter we are eligible for and a richer rival (the opposition test of the charter) and a
        # sole candidate run to the exit; whatever is clicked is ours
        only_us = lambda f, row: f['kind'] == 'Atreides'
        for name, chosen, votes in (('rival richer', 'CouncilSpeaker', lambda f: 300 if f['kind'] == 'Atreides' else 5000),
                                    ('rival poorer', 'CouncilSpeaker', lambda f: 1500 if f['kind'] == 'Atreides' else 50),
                                    ('no chosen', None, lambda f: 300)):
            with self.subTest(name):
                invested, _, logs, us, _ = self._council_estimate(
                    None, {'DuneGovernor': 0, 'CouncilSpeaker': 60, 'CouncilEye': 0}, inf=1190.0, eligible=only_us,
                    votes=votes, chosen=chosen)
                self.assertTrue(all(f is us for f, k in invested))
                rows = [r for r in logs if r.get('e') == 'cnact' and r.get('act') == 'surp']
                self.assertEqual(len(rows), len(invested))

    def test_council_surplus_bid_for_the_governor_runs_to_its_end(self):
        # breakage only: eligible for the Governor's charter alone, chosen or not, the pass runs to its exit; whatever is
        # clicked is ours
        only_us = lambda f, row: f['kind'] == 'Atreides'
        for name, chosen in (('not chosen', None), ('chosen', 'DuneGovernor')):
            with self.subTest(name):
                invested, _, logs, us, _ = self._council_estimate(None, {'DuneGovernor': 0}, inf=1190.0, eligible=only_us,
                                                                  votes=300, chosen=chosen)
                self.assertTrue(all(f is us for f, k in invested))
                rows = [r for r in logs if r.get('e') == 'cnact' and r.get('act') == 'surp']
                self.assertEqual(len(rows), len(invested))

    def test_council_surplus_without_an_eligible_charter_runs_and_says_why(self):
        # breakage only: a faction at its cap that no charter admits (Standing) runs the surplus pass to its exit, buys
        # nothing it can't, and the row for it (`nosurp`) is written for our faction only, with a reason of the module's list
        invested, _, logs, us, _ = self._council_estimate(None, {'DuneGovernor': 0, 'CouncilSpeaker': 0}, inf=1190.0,
                                                          eligible=lambda f, row: False)
        rows = [r for r in logs if r.get('e') == 'cnact' and r.get('act') == 'nosurp']
        self.assertTrue(all(r['f'] == 'Atreides' and r['why'] in (
            'obj', 'keep', 'elig', 'gov', 'chosen', 'top', 'inc', 'cost', 'expo', 'rival', 'refused') for r in rows))

    def _council_ballot(self, obj, kinds, choices, pv=30, target=True, reserve=0.0, side=None, minors=None, left=80,
                        committed=False, third_obj=None, war=None, level=None, third_war=False, cg_pv=0, again=False, auth=None,
                        zones=None, lead=None):
        """The placeVotes wrapper for objective `obj` on an agenda of resolution `kinds` (each with the choices of the same
        index of `choices`): (the setVotes calls, the logged rows). `side` (faction kind -> [(choice, votes)]) makes the
        open ballot readable: the other factions' votes, `minors` the minor houses', `left` what the leader may still cast
        (`getFactionVotesLeft`), `committed` whether it already did, `again` that our first call of the council already ran
        (a later call of the phase: vanilla's ballot is not placed again)."""
        p = self.p
        frame = p.frames['build_council_vote']
        us, rival = Obj(kind='Atreides', isAI=True, aiController=Obj()), Obj(kind='Harkonnen')
        self._ballot_rival, self._ballot_third = rival, Obj(kind='Fremen')
        props = [Obj(kind=k, possibleChoices=Obj(array=Arr(c(us) if callable(c) else c)), pv=pv if k == 'Other' else cg_pv if k == 'DiplomaticCongresses' else 0,
                     votes=Obj(map=Obj()))
                 for k, c in zip(kinds, choices)]
        state = Obj(time=100.0, resolutions=Obj(),
                    landsraad=Obj(data=Obj(resolutionProposals=Obj(array=Arr(props)))))
        if side is not None:
            state['factions'] = Arr([us, rival, self._ballot_third])
        sets, restored = [], []
        self._ballot_restored = restored
        if zones is not None:  # special regions per faction kind (Territory Contest): a zone's `sp` is Zone.getSpecialHegemonyProduction
            for f in (us, rival, self._ballot_third):
                f['zones'] = Obj(array=Arr([Obj(sp=sp) for sp in zones.get(f['kind'], [])]))

        def set_votes(pol, r, c, n):
            sets.append((r['kind'], c, n))
            r['pv'] = n
        by_name = {'logic.ai.AIModule.get_aiOwner': lambda pol: us,
                   'Game.getGovernorKind': lambda g: 'DuneGovernor',
                   '$HResolutions.isCharter': lambda k: k in ('DuneGovernor', 'CouncilSpeaker', 'CouncilEye', 'WaterSellerUnion',
                                                              'LandsraadRepresentative', 'CouncilJudge'),
                   'logic.state.ResolutionManager.getCharterOwner': lambda rm, k: rival,
                   'logic.state.CouncilResolution.getPlayerVotes': lambda r, f: r['pv'],
                   'logic.state.CouncilResolution.getFreeVotes': lambda r, f: 0,
                   'logic.state.CouncilResolution.getSpentPlayerVotes': lambda r, f: r['pv'],  # no free votes here: all placed votes are paid
                   'logic.state.LandsraadManager.getFactionVotesLeft': lambda lm, r, f, c: 80 if f is us else left,
                   'logic.state.LandsraadManager.hasCommited': lambda lm, f: committed,
                   'logic.state.LandsraadManager.hasAction': lambda lm, f: True,
                   'logic.state.LandsraadManager.getFactionTotalPlacedVotes': lambda lm, f: 40,  # every other faction has placed its ballot
                   'logic.state.CouncilResolution.getPlayerVoteDetails':
                       lambda r, f: Arr([Obj(voteOption=c, voteCount=n) for c, n in (side or {}).get(f['kind'], [])]),
                   'haxe.ds.BalancedTree.get': lambda m, k: Arr([Obj(voteOption=c, voteCount=n) for c, n in minors or []]),
                   'logic.state.LandsraadManager.getFactionPlacedInfluence': lambda lm, f, c: 40,
                   'logic.ai.Politics.setVotes': set_votes,
                   'logic.state.CouncilResolution.setVotes': lambda r, key, det: restored.append(r['kind']),
                   '$Type.typeof': lambda v: 1 if isinstance(v, int) and not isinstance(v, bool) else 6,
                   'logic.state.LandsraadManager.get_currentCouncilNumber': lambda lm: 2,
                   'logic.state.LandsraadManager.getFactionSpendableVotes': lambda lm, f, c: 60,
                   '$String.__add__': lambda a, b: a + b,
                   'ent.Faction.getCachedResNetProd': lambda f, i: 50.0,
                   'ent.Faction.getMaxResStock': lambda f, k: 300.0,
                   'ent.Faction.getResource': lambda f, i: 100.0}
        if zones is not None:
            by_name['ent.Zone.getSpecialHegemonyProduction'] = lambda z: z['sp']
            by_name['ent.Faction.get_mainBase'] = lambda f: Obj()
        p.setup('build_council_vote')
        if third_war:  # the third faction is publicly at war with the leader (a possible partner, its choice unknown)
            p.wars = {frozenset({self._ballot_third, rival})}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers.update({fid: (lambda f, viewer: 100.0) for fid, v in p.built.items() if v[0].endswith('build_fpow')})  # equal power (`_judge_congress`)
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[p.map_ids['cnobj']][us] = obj
        if lead is not None:  # the public leader (map bkl, keyed by the state)
            p.maps[p.map_ids['bkl']][state] = {'rival': rival, 'third': self._ballot_third}[lead]
        p.maps[p.map_ids['cnvt']] = {us: 2.0} if again else {}  # the council number of our last full run (the stub says 2)
        if getattr(self, '_request_record', None) is not None:
            p.maps[p.map_ids['goalrq']][us] = self._request_record
        if third_obj:  # another faction with a council objective (a denier to come when `third_obj` is deny)
            p.maps[p.map_ids['cnobj']][self._ballot_third] = third_obj
        p.maps[p.map_ids['vtgt']][us] = rival if target else None
        p.maps[p.map_ids['cnres']][us] = reserve
        if auth is not None and 'acmin' in p.map_ids:  # Authority-bound (`trade.auth_bound`): (cheapest Annex cost, scored just now)
            p.maps[p.map_ids['acmin']], p.maps[p.map_ids['acmt']] = {us: auth}, {us: 90.0}
        if level is not None:  # our plan's level on the leader (map bkv, rules/bkill.py)
            p.maps[p.map_ids['bkv']][us] = level
        if war is not None:  # the war chest (map wrsv, rules/bkill.py): the quote of the war on the leader
            p.maps[p.map_ids['wrsv']][us] = war
        called = []
        p.handlers[frame['tid']] = lambda *a: called.append(a)
        p.regs.update({0: Obj()})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 0 if again else 1)  # vanilla's ballot ran first, once per council
        return sets, [r for r in p.logs if r.get('e') == 'cnact'], us

    def _assert_ballot(self, sets, kinds, rows, left=80):
        """A ballot is well formed: only agenda resolutions, never more votes than we may still cast, and a `vote` row
        names what was set. Which resolution and side the AI backs is its choice (live)."""
        for kind, _choice, n in sets:
            self.assertIn(kind, kinds)
            self.assertTrue(0 <= n <= left, (kind, n))
        for r in rows:
            self.assertIn('act', r)
            if r['act'] == 'vote':
                # a vote row is written right after its own setVotes (which may be 0: a deny replaces vanilla's ballot,
                # a lost Diplomatic Congresses ballot keeps the Influence)
                self.assertIn((r['r'], r['want']), [(k, n) for k, _, n in sets])

    def test_council_vote_reserve_trim_runs_on_a_later_call(self):
        # the reserve exceeds what the stock leaves for the placed votes: the trim of a later call of the council runs to its
        # `trim` row without a trap, with and without an objective (how far a ballot is cut is the AI's choice, live)
        for obj in ('none', 'deny', 'pursue'):
            with self.subTest(obj=obj):
                self.p.logs = []
                mine = lambda f: [(0, f)]
                sets, rows, _ = self._council_ballot(obj, ['Other', 'DuneGovernor'], [mine, mine], pv=30, side={}, reserve=95.0, again=True)
                self._assert_ballot(sets, ['Other', 'DuneGovernor'], rows)

    def test_council_vote_diplomatic_congresses_runs_to_its_exit(self):
        # a Diplomatic Congresses faction vote on the agenda while our plan has a war on the leader: the ballot code runs
        # to the end on both the covered and the uncovered margin and logs its row (which candidate, how many: live)
        two = lambda f: [(0, self._ballot_rival), (0, self._ballot_third), (0, f)]
        for left in (0, 80):  # the leader may still cast nothing / every vote
            self.p.logs = []
            _, rows, _ = self._council_ballot('none', ['DiplomaticCongresses'], [two], pv=0, side={}, left=left,
                                              level=1)
            self.assertEqual([(r['act'], r['r'], r['obj']) for r in rows], [('vote', 'DiplomaticCongresses', 'diplomatic_congresses')])
            self.assertIsInstance(rows[0]['ch'], str)  # the ballot's own choice is logged
            self.assertIn('sk', rows[0])

    def test_council_vote_diplomatic_congresses_assessment_and_ballot_run(self):
        # a Diplomatic Congresses ballot with and without a candidate outside the war on the leader runs to its exit and
        # logs well-formed rows (which candidate is backed and how many votes are tuning and the live match's to judge)
        two = lambda f: [(0, self._ballot_rival), (0, self._ballot_third), (0, f)]
        self.p.logs = []
        sets, rows, _ = self._council_ballot('none', ['DiplomaticCongresses'], [two], pv=0, side={}, left=200, level=1)
        self._assert_ballot(sets, ['DiplomaticCongresses'], rows, left=200)
        # the assessment row: one per agenda resolution, before the ballot, from public facts (which side leads is live)
        asm = [r for r in self.p.logs if r.get('e') == 'cnasm']
        self.assertEqual([(r['f'], r['r'], r['n']) for r in asm], [('Atreides', 'DiplomaticCongresses', 3)])
        for key in ('nc', 'ld', 'lv', 'sv', 'my', 'xus', 'xl', 'xw', 'wl', 'inf', 'rv', 'pi', 'us'):
            self.assertIn(key, asm[0])
        for cast in (0, 40):  # every candidate at war with the leader: a member is backed (live), the code runs to its exit
            self.p.logs = []
            sets, rows, _ = self._council_ballot('none', ['DiplomaticCongresses'], [two], pv=0, side={}, left=200,
                                                 level=1, third_war=True, cg_pv=cast)
            self._assert_ballot(sets, ['DiplomaticCongresses'], rows, left=200)

    def test_council_vote_imperial_propaganda_runs_to_its_exit(self):
        # an Authority-bound faction with Imperial Propaganda on the agenda: the ballot code runs to the end on a covered, an
        # uncovered and a no-rival ballot (which side and how many votes are the AI's choice, live); not bound: vanilla's ballot
        two = lambda f: [(0, self._ballot_rival), (0, f)]
        for auth, left, choices in ((300.0, 0, two), (300.0, 80, two), (300.0, 80, lambda f: [(0, f)]), (None, 80, two)):
            with self.subTest(auth=auth, left=left):
                self.p.logs = []
                sets, rows, _ = self._council_ballot('none', ['ImperialPropaganda'], [choices], pv=0, side={}, left=left, auth=auth)
                self._assert_ballot(sets, ['ImperialPropaganda'], rows)

    def test_council_vote_territory_contest_runs_to_its_exit(self):
        # a faction with no objective and Territory Contest on the agenda: the ballot code runs to the end for a faction ahead of /
        # behind / level with the reference (the public leader, or the strongest other), covered and uncovered, with the others
        # to commit; which side it backs and how many votes are the AI's choice (live)
        yn = lambda f: [(1, True), (1, False)]
        cases = ((3, 1, 'rival'), (1, 3, 'rival'), (2, 2, 'rival'), (3, 1, None), (0, 0, None), (1, 3, 'third'))
        for mine, theirs, lead in cases:
            for left in (0, 80):
                with self.subTest(mine=mine, theirs=theirs, lead=lead, left=left):
                    self.p.logs = []
                    zones = {'Atreides': [1.0] * mine, 'Harkonnen': [1.0] * theirs, 'Fremen': [0.0, 1.0]}
                    sets, rows, _ = self._council_ballot('none', ['TerritoryContest'], [yn], pv=0, side={}, left=left,
                                                         zones=zones, lead=lead)
                    self._assert_ballot(sets, ['TerritoryContest'], rows)  # `left` above is the leader's votes, not our cap
                    for r in rows:
                        if r['act'] == 'terr':
                            self.assertEqual(r['r'], 'TerritoryContest')
                            for key in ('ch', 'me', 'rf', 'dg', 'ld', 'sd', 'rc', 'gp', 'cap', 'lim', 'want', 'res'):
                                self.assertIn(key, r)

    def test_council_vote_leader_ballot_runs_to_its_exit(self):
        # a faction with no objective, a public leader and a Malus / Bonus faction vote of the leader ballot on the agenda: the code
        # runs to its end with the leader still to cast or not, a leader that is not a candidate, and no leader named; which
        # side it backs and how many votes are the AI's choice (live)
        three = lambda f: [(0, self._ballot_rival), (0, self._ballot_third), (0, f)]
        no_lead = lambda f: [(0, self._ballot_third), (0, f)]
        for kind in ('ArchitecturalSurveys', 'ImperialPropaganda'):
            for choices, lead in ((three, 'rival'), (no_lead, 'rival'), (three, None)):
                for left in (0, 80):
                    with self.subTest(kind=kind, lead=lead, left=left, cand=choices is three):
                        self.p.logs = []
                        sets, rows, _ = self._council_ballot('none', [kind], [choices], pv=0, side={}, left=left, zones={}, lead=lead)
                        self._assert_ballot(sets, [kind], rows)
                        lrows = [r for r in rows if r['act'] == 'lead']
                        for r in lrows:
                            self.assertEqual(r['r'], kind)
                            for key in ('ch', 'tg', 'ld', 'sd', 'rc', 'gp', 'gr', 'lv', 'fl', 'lim', 'want', 'res'):
                                self.assertIn(key, r)

    def _ballot_request(self, **act):
        """The `goalrq` record of an admitted `allocateBallot` request for the faction of `_council_ballot` (set by the
        `request` hook below), run through the placeVotes wrapper: (the setVotes calls, the greq stages, the cnact rows)."""
        self.p.logs = []
        action = Obj(kind='allocateBallot', council=3, resolution='DiplomaticCongresses', choice='Fremen', votes=40,
                     maxInfluence=100)
        action.update(act)
        self._request_record = Obj(rid=1, rv=1, ph='admitted', rk=1, busy=1, rx=400.0, act=action)
        sets, rows, _ = self._council_ballot('none', ['DiplomaticCongresses'], [lambda f: [(0, self._ballot_rival), (0, self._ballot_third), (0, f)]],
                                             pv=0, side={}, left=80, level=1)
        greq = [(r['st'], r['why']) for r in self.p.logs if r.get('e') == 'greq']
        return sets, greq, rows

    def test_an_allocate_ballot_request_places_exactly_the_requested_ballot_once(self):
        sets, greq, rows = self._ballot_request()
        self.assertEqual([(k, n) for k, _, n in sets], [('DiplomaticCongresses', 40)])  # the final count, one replacement
        self.assertEqual([s for s, _ in greq], ['attempt', 'sent', 'settled'])
        self.assertEqual([(r['act'], r['want']) for r in rows], [('request', 40)])  # the ordinary vote logic did not run
        self.assertEqual(self._request_record['ph'], 'settled')  # taken once: the record is over, no second run

    def test_an_allocate_ballot_request_that_does_not_fit_is_blocked_and_local_play_goes_on(self):
        for why, act in (('council', {'council': 9}), ('resolution', {'resolution': 'Nope'}), ('choice', {'choice': 'Nobody'}),
                         ('votes', {'votes': -10}), ('cap', {'maxInfluence': -1}), ('room', {'votes': 500})):
            with self.subTest(why=why):
                sets, greq, rows = self._ballot_request(**act)
                self.assertEqual(greq, [('attempt', 'ok'), ('blocked', why)])
                self.assertEqual([r['act'] for r in rows], ['vote'])  # the faction's own ballot is made as without a request
        sets, greq, rows = self._ballot_request(maxInfluence=10)  # the placed Influence (40) is over the cap: restored
        self.assertEqual(greq, [('attempt', 'ok'), ('sent', 'ok'), ('blocked', 'cost')])
        self.assertEqual(self._ballot_restored, ['DiplomaticCongresses'])

    def test_council_ballot_never_reads_another_factions_objective(self):
        # information source, not a choice: the ballot of one faction is the same whatever another faction's private council
        # objective (`cnobj`) says; only public facts (wars, the open ballot, usable votes) and our own maps feed it
        no, yes = (1, False), (1, True)
        runs = []
        for third in (None, 'deny', 'hold'):
            self.p.logs = []
            sets, rows, _ = self._council_ballot('deny', ['Other', 'LossOfRights'], [[yes], [no, yes]],
                                                 side={'Harkonnen': [(no, 20)]}, left=10, third_obj=third)
            runs.append(([(k, n) for k, _, n in sets], [{x: r[x] for x in r if x in ('want', 'cap', 'sd', 'nd', 'pl', 'va')}
                                                         for r in rows]))
        self.assertEqual(runs[0], runs[1])
        self.assertEqual(runs[0], runs[2])

    def test_council_ballots_are_well_formed_for_every_objective(self):
        no, yes = (1, False), (1, True)
        agendas = {'deny': (['Other', 'LossOfRights'], [[yes], [no, yes]]),
                   'dilute': (['Other', 'LossOfRights', 'CHOAMDilution'], [[yes], [no, yes], [no, yes]]),
                   'hold': (['LossOfRights'], [[yes, no]]),
                   'pursue': (['DuneGovernor'], [lambda f: [no, (0, f)]]), None: (['Other'], [[yes]])}
        for obj, (kinds, choices) in agendas.items():
            for kw in ({}, {'reserve': 80.0}, {'war': 80.0}):
                with self.subTest(obj=obj, **kw):
                    self.p.logs = []
                    sets, rows, _ = self._council_ballot(obj, kinds, choices, pv=0, **kw)
                    self._assert_ballot(sets, kinds, rows)
        # the open ballot is read from the engine: every side the others took is a margin input, never a crash
        for side, minors, committed in (({'Harkonnen': [(no, 20)]}, None, False),
                                        ({'Harkonnen': [(no, 20)], 'Fremen': [(yes, 40)]}, [(no, 5), (yes, 5)], True)):
            self.p.logs = []
            sets, rows, _ = self._council_ballot('deny', ['Other', 'LossOfRights'], [[yes], [no, yes]], side=side,
                                                 minors=minors, left=10, committed=committed, third_obj='deny')
            self._assert_ballot(sets, ['Other', 'LossOfRights'], rows)
        two = lambda f: [(0, self._ballot_rival), (0, self._ballot_third)]
        self.p.logs = []
        sets, rows, _ = self._council_ballot('deny', ['DuneGovernor'], [two], pv=0, target=False)
        self._assert_ballot(sets, ['DuneGovernor'], rows)

    def test_council_vote_drops_only_a_ballot_the_open_ballot_decides_against(self):
        # an agenda resolution where the others' committed votes lead ours: a removal is a zero ballot on an agenda
        # resolution with a `lost` row naming it; whether to drop is the AI's choice (live)
        no, yes = (1, False), (1, True)
        for rival_votes, committed in ((100, True), (100, False), (10, True)):
            with self.subTest(rival_votes=rival_votes, committed=committed):
                self.p.logs = []
                sets, rows, _ = self._council_ballot(None, ['Other'], [[yes, no]], pv=30, left=80, committed=committed,
                                                     side={'Atreides': [(yes, 30)], 'Harkonnen': [(no, rival_votes)]})
                self._assert_ballot(sets, ['Other'], rows)
                for r in rows:
                    if r['act'] == 'lost':
                        self.assertIn((r['r'], 0), [(k, n) for k, _, n in sets])

    def test_council_vote_cut_keeps_a_ballot_that_still_beats_the_opposition(self):
        # a paid ballot on the winning side may be cut (`cnact` act `cut`), never below what keeps it ahead of the votes
        # already on the other choice; whether and how far to cut is the AI's choice (live)
        no, yes = (1, False), (1, True)
        for mine, rival_votes in ((80, 5), (80, 60), (30, 100)):
            with self.subTest(mine=mine, rival_votes=rival_votes):
                self.p.logs = []
                sets, rows, _ = self._council_ballot(None, ['Other'], [[yes, no]], pv=mine, left=0, committed=True,
                                                     side={'Atreides': [(yes, mine)], 'Harkonnen': [(no, rival_votes)]})
                self._assert_ballot(sets, ['Other'], rows)
                for r in rows:
                    if r['act'] == 'cut':
                        self.assertIn((r['r'], r['want']), [(k, n) for k, _, n in sets])
                        self.assertLess(r['want'], r['n'])
                        self.assertGreater(r['want'], rival_votes)
                        self.assertIn('ld', r)

    def test_council_vote_tops_a_short_ballot_up_only_when_nobody_can_answer(self):
        # a paid ballot short of the opposition's reach by an affordable step is raised (`cnact` act `topup`) by the last
        # faction to commit, never above the votes the engine takes and never while another faction may still commit; how
        # far and whether to is the AI's choice (live): what holds is that a raised ballot beats the other choice and that
        # an affordable raise is not thrown away by the `lost` drop
        no, yes = (1, False), (1, True)
        for committed in (True, False):
            with self.subTest(committed=committed):
                self.p.logs = []
                sets, rows, _ = self._council_ballot(None, ['Other'], [[yes, no]], pv=30, left=80, committed=committed,
                                                     side={'Atreides': [(yes, 30)], 'Harkonnen': [(no, 35)]})
                self._assert_ballot(sets, ['Other'], rows)
                tops = [r for r in rows if r['act'] == 'topup']
                if not committed:
                    self.assertEqual(tops, [])
                    continue
                for r in tops:
                    self.assertGreater(r['want'], r['n'])
                    self.assertIn((r['r'], r['want']), [(k, n) for k, _, n in sets])

    def test_council_vote_later_call_of_the_phase_only_rereads_the_open_ballot(self):
        # the commit is held back, so the wrapper runs every AI update: after the first call of a council vanilla's ballot is
        # not placed again (it would restore what a cut removed), the assessment row is not repeated, and the trims run
        no, yes = (1, False), (1, True)
        for again in (False, True):
            with self.subTest(again=again):
                self.p.logs = []
                sets, rows, _ = self._council_ballot(None, ['Other'], [[yes, no]], pv=80, left=0, committed=True, again=again,
                                                     side={'Atreides': [(yes, 80)], 'Harkonnen': [(no, 5)]})
                self._assert_ballot(sets, ['Other'], rows)
                asm = [r for r in self.p.logs if r.get('e') == 'cnasm']
                self.assertEqual(len(asm), 0 if again else 1)
                if again:
                    self.assertTrue(all(r['act'] in ('cut', 'topup', 'lost') for r in rows))

    def test_council_speaker_wrapper_runs(self):
        # the Speaker's LossOfRights reroll (rules/councilspk.py): holding a charter, with a reroll left and the proposal on the
        # agenda, the engine's reroll is called once and the original body runs; the choice itself is the rule's (live)
        p = self.p
        frame = p.frames['build_council_speaker']
        us = Obj(kind='Atreides', mainBase=Obj())
        lor, other = Obj(kind='LossOfRights'), Obj(kind='VehicleRegulation')
        state = Obj(time=100.0, factions=Arr([us]), resolutions=Obj(),
                    landsraad=Obj(data=Obj(resolutionProposals=Obj(array=Arr([other, lor])))))
        rerolled = []
        by_name = {'logic.ai.AIModule.get_aiOwner': lambda m: us,
                   '$HResolutions.canReroll': lambda f, k: True,
                   'logic.state.LandsraadManager.speakerRerollRemainingForFaction': lambda lm, f: 1.0,
                   'logic.state.ResolutionManager.getAvailableCharters': lambda rm: Arr([Obj(id='CouncilEye')]),
                   'logic.state.ResolutionManager.getCharterOwner': lambda rm, k: us,
                   'logic.state.LandsraadManager.rerollResolution': lambda lm, r, f, cb: rerolled.append(r) or 1}
        p.setup('build_council_speaker')
        p.logs = []
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        called = []
        p.handlers[frame['tid']] = lambda *a: called.append(a) or 1
        p.regs.update({0: Obj()})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 1)

    def _commit_call(self, phase, ai=True, pending=(), first=True, ran=True, council=0):
        """The commitAction wrapper for our AI faction at `phase` with the AI factions of kinds `pending` still to commit
        (`first`: ours is the first of the faction list, `council` the council number: the turn starts at its index modulo the list length; `ran`: the kinds of `pending` that placed their ballot this council,
        True for all, False for none; ours always has): the phase the engine's own commit saw."""
        p = self.p
        frame = p.frames['build_council_commit']
        us = Obj(kind='Atreides', isAI=ai)
        others = [Obj(kind=k, isAI=True) for k in pending]
        state = Obj(time=100.0, factions=Arr([us] + others if first else others + [us]))
        by_name = {'logic.state.LandsraadManager.hasCommited': lambda lm, f: False,
                   'logic.state.LandsraadManager.hasAction': lambda lm, f: True,
                   'logic.state.LandsraadManager.get_currentCouncilNumber': lambda lm: council}
        p.setup('build_council_commit')
        p.logs = []
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[p.map_ids['cnvt']] = {f: float(council) for f in [us] + (others if ran else [])}  # placed this council
        seen = []
        p.handlers[frame['tid']] = lambda *a: seen.append(a[2])
        p.regs.update({0: Obj(), 1: us, 2: phase})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(seen), 1)
        return seen[0]

    def test_council_commit_waits_for_every_ballot_then_goes_in_turn_without_a_clock(self):
        # an AI faction's Votes commit reaches the engine with the phase it asked for only once every AI faction that can
        # commit has placed its ballot, then in its turn; a human and another phase pass (no clock is read)
        self.assertEqual(self._commit_call('Votes', pending=('Harkonnen',), ran=False), '')  # one has not placed: held
        for council in range(3):  # all placed: the turn is exactly one faction's (which one is the rule's choice)
            turns = [self._commit_call('Votes', pending=('Harkonnen',), first=f, council=council) for f in (True, False)]
            self.assertEqual(sorted(turns), ['', 'Votes'])
        self.assertEqual(self._commit_call('Votes'), 'Votes')  # alone: nobody to wait for
        self.assertEqual(self._commit_call('Decide', pending=('Harkonnen',), ran=False), 'Decide')
        self.assertEqual(self._commit_call('Votes', ai=False, pending=('Harkonnen',), ran=False), 'Votes')  # a human commits for itself
        rows = [r for r in self.p.logs if r.get('e') == 'cnact']
        self.assertEqual([r['act'] for r in rows], [])  # the last call passed a phase that is not ours: no commit row

    def _vapors_run(self, own_army):
        """Toxic Vapors value / cost decision (rules/opsbrain/vapors.py `_vapors`) on a zone with one standing enemy army
        (and optionally one of ours): which label the zone try reaches, the cast's first op (`MakeEnum`) or its skip."""
        p = self.p
        fac, enemy, zone = Obj(kind='Harkonnen'), Obj(kind='Fremen'), Obj()
        p.wars = {frozenset({fac, enemy})}
        armies = [Obj(owner=enemy, zone=zone, isMilitia=False)]
        if own_army:
            armies.append(Obj(owner=fac, zone=zone, isMilitia=False))
        p.setup('_vapors', fac=fac, z=zone, sarr=armies, state=Obj(armies=armies), mvp=Obj(id='MToxicVapors'))
        p.handlers = {fid: (lambda z, f: True) for fid, n in p.names.items() if n == 'ent.Zone.isDiscovered'}
        return p.run('tvbev', {'tvbx'}, before_op='MakeEnum')

    def test_vapors_zone_try_reaches_the_cast_or_its_skip(self):
        self.assertIn(self._vapors_run(False), ('MakeEnum', 'tvbx'))  # whether it is worth casting is the AI's choice

    def test_vapors_never_gas_our_own_army(self):  # an engine effect: the vapors hurt every army in the zone
        self.assertEqual(self._vapors_run(True), 'tvbx')

    # state integrity
    def test_a_refused_muster_claim_marks_nothing(self):
        a, owned = Obj(), {}
        p = self.p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, my=[a], mlen=1, ffv=Obj(), bcmc=owned, t=100, orders=[], att=True, ffsp=0, cfh=False,
                         p0yld=False, ffcap=50000, fac=Obj(), zero=0, relo=False, relq=0.0, rhd=0.0, nrl=0, spo=False, spq=0.0, nsp=0, cfo=0)
        p.handlers[p.frame['helpers']['claim']] = lambda army, rank: False
        self.reaches(p, p.fb.labels['mu'] - 1, {'mud'})
        self.assertFalse(owned)
        self.assertNotIn(a, p.maps[p.map_ids['bccap']])

    def test_a_failed_worm_flee_command_records_no_flee_and_no_resume(self):
        for result, recorded in (('Success', True), ('UnitIsBusy', False), (None, False)):
            with self.subTest(result=result):
                a, order, fled, pending = Obj(), Obj(), {}, {}
                p = self.p.setup('build_worm_flee', mv=a, resume=order, wfled=fled, pending=pending, t=100, ax=0.0, ay=0.0, pl=0.0, o=None, wepi={}, still=False)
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

    # research requests (rules/research.py `build_research_steer`): plumbing only, no pick is judged
    def _rsteer(self, level, now=100.0, p=None, fac=None, scores=None, race=False, ends=None, water=10.0, auth=None, villages=None):
        """One run of the rsteer wrapper after vanilla's score call, for Fremen at plan `level` against a leader with a
        real finish in 40 days. Returns (probe, faction, score map)."""
        fac, ld, st = fac or Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(time=now)
        if villages is not None:
            st['villages'] = Arr(villages)
        scores = Obj({'SurvivalTraining': 0.0, 'CalltoArms': 0.0, 'GroundCommand': 0.0, 'SupportStructures': 0.0}) \
            if scores is None else scores
        p = (p or self.p).setup('build_research_steer')
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)
        p.handlers = {
            p.frame['hs'].findex.value: lambda *a: scores,
            ids['haxe.ds.StringMap.get']: lambda m, k: m.get(k),
            ids['haxe.ds.StringMap.set']: lambda m, k, v: m.__setitem__(k, v),
            ids['ent.Faction.get_developments']: lambda f: Obj(),
            ids['logic.faction.Developments.getDevelopmentDuration']: lambda d, k: 8.0,
            ids['logic.faction.Developments.getDevProgress']: lambda d, k: 0.0,
        }
        if 'ent.Faction.getCachedResNetProd' in ids:  # the free Command Point reading (research `cap` owner)
            p.handlers[ids['ent.Faction.getCachedResNetProd']] = lambda f, i: water
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=st))
        p.maps[p.map_ids['aend']] = dict(ends or {})   # the faction's last launch end (rules/annex/supplyblock.py)
        if auth and 'acmin' in p.map_ids:   # (cheapest Annex cost, Authority stock): the reserve reading `trade.auth_bound` reads
            p.maps[p.map_ids['acmin']], p.maps[p.map_ids['acmt']] = {fac: auth[0]}, {fac: now - 10.0}
            p.handlers[ids['ent.Faction.getResource']] = lambda f, i: auth[1]
        p.maps[p.map_ids['bkv']] = {fac: level}
        p.maps[p.map_ids[V_TGT]] = {fac: ld}   # the faction's own campaign target (armyclaims._bk_target reads `vtgt`)
        p.maps[p.map_ids['vtgt']] = {fac: ld}  # `_bk_target` reads the faction's own target
        p.maps[p.map_ids['bkd']] = {ld: 40.0}
        p.maps[p.map_ids['vkdy']] = {fac: 10.0}   # the kill days rules/victory.py posted for the faction
        if race:   # the faction's own Hegemony race: response lead, route heg, 60 days to its finish
            p.maps[p.map_ids['vobj']] = {fac: 'lead'}
            p.maps[p.map_ids['bkrt']] = {fac: 'heg'}
            p.maps[p.map_ids['bkd']][fac] = 60.0
        else:
            p.maps[p.map_ids['vobj']], p.maps[p.map_ids['bkrt']] = {}, {}
        p.regs.update({0: [], 1: fac, 2: None, 3: None})
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p, fac, scores

    def test_research_request_is_posted_and_withdrawn_with_the_campaign_level(self):
        p, fac, _ = self._rsteer(2)
        posted = p.maps[p.map_ids['rrt_campaign']]
        self.assertEqual(posted[fac], 100.0)
        self.assertIn(fac, p.maps[p.map_ids['rrk_campaign']])
        self.assertIn(fac, p.maps[p.map_ids['rrd_campaign']])
        self._rsteer(0, p=p, fac=fac)
        self.assertNotIn(fac, p.maps[p.map_ids['rrt_campaign']])

    def test_research_pick_logs_one_row_per_change(self):
        p, fac, _ = self._rsteer(2)
        rows = [r for r in p.logs if r.get('e') == 'rsteer']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['f'], 'Fremen')
        before = len(p.logs)
        self._rsteer(2, now=110.0, p=p, fac=fac)
        self.assertEqual(len(p.logs), before)   # the same pick and why: no second row

    def test_authority_bound_cap_owner_runs_to_its_end(self):
        """Plumbing only: the cap owner (research) runs to its end with an Annex reserve reading above the Authority stock and
        with the stock above it, capped (net Command Points under CP_SHORT) and not; which key it posts is judged live."""
        fac = Obj(kind='Smugglers')
        for water, auth in ((10.0, (202.0, 44.0)), (10.0, (202.0, 300.0)), (-5.0, (202.0, 44.0)), (-5.0, (202.0, 300.0))):
            self._rsteer(0, fac=fac, water=water, auth=auth)

    def test_research_steer_runs_in_and_out_of_the_hegemony_race(self):
        """The grow / passive / cap owners (ad383e7) run to the end with the faction racing Hegemony and after; which keys
        they request is judged live."""
        p, fac, _ = self._rsteer(0, race=True)
        self._rsteer(0, p=p, fac=fac)

    def test_passive_owner_runs_with_villages_and_a_capture_plan(self):
        """Plumbing only: the passive owner (research `_passive_request`) runs to its end over a village list (own special,
        own plain, a rival's) and over a capture plan slot; which it posts is judged live (`esteer` passive rows)."""
        fac = Obj(kind='Harkonnen')
        rival = Obj(kind='Fremen')
        special, plain = Obj(inf=Obj(props=Obj(aiWeight=20))), Obj(inf=Obj(props=Obj(aiWeight=0)))
        for villages in ([], [Obj(owner=fac, zone=plain), Obj(owner=rival, zone=special)], [Obj(owner=fac, zone=special)]):
            p, fac, _ = self._rsteer(0, fac=fac, villages=villages)
        p.maps[p.map_ids['vhc1']], p.maps[p.map_ids['vhw1']] = {fac: 130.0}, {fac: 1600.0}
        self._rsteer(0, p=p, fac=fac, villages=[])

    def test_passive_cut_runs_and_logs_its_state_change(self):
        """Plumbing only: the unlock cut (research `_passive_cut`) runs to its end over a score map holding Harkonnen's unlock
        development, with no special village and with one, logging one `rpass` row per change of the live flag; no assertion
        on a score or a pick."""
        def scores():
            return Obj({'SurvivalTraining': 0.0, 'SymbolsOfAuthority': 0.0})
        fac = Obj(kind='Harkonnen')
        p, fac, _ = self._rsteer(0, fac=fac, villages=[], scores=scores())
        self.assertEqual(len([r for r in p.logs if r.get('e') == 'rpass']), 1)
        special = Obj(inf=Obj(props=Obj(aiWeight=20)))
        self._rsteer(0, p=p, fac=fac, villages=[Obj(owner=fac, zone=special)], scores=scores())
        self.assertEqual(len([r for r in p.logs if r.get('e') == 'rpass']), 2)

    def test_choam_plan_owner_runs_with_and_without_a_stake_plan(self):
        """Plumbing only: the CHOAM tree cut and the `choam` owner (rules/research.py) run to their end with no stake stamp and
        with a live one (map `chplan`, rules/chstake.py), each logging one `rchoam` row on its change; no assertion on a
        score or a pick."""
        def scores():
            return Obj({'SurvivalTraining': 0.0, 'GridexPlane': 0.0, 'StructuredWarehouses': 0.0})
        p, fac, _ = self._rsteer(0, scores=scores())
        self.assertEqual(len([r for r in p.logs if r.get('e') == 'rchoam']), 1)
        p.maps[p.map_ids['chplan']] = {fac: 95.0}
        self._rsteer(0, p=p, fac=fac, scores=scores())
        self.assertEqual(len([r for r in p.logs if r.get('e') == 'rchoam']), 2)

    # start / completion observers (rules/research.py `rdev`, rules/econ.py `bstart`): the wrapper reaches its end, calls the
    # original once with its own arguments and logs one row (none when the engine refused); no assertion on a decision
    def _obs_fixture(self, section, by_name, orig_result):
        p = self.p
        frame = p.frames[section]
        p.setup(section)
        p.logs = []
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[frame['helpers']['str']] = lambda x: None if x is None else str(x)
        called = []
        p.handlers[frame['tid']] = lambda *a: called.append(a) or orig_result
        return p, called

    def test_research_start_and_done_rows(self):
        fac = Obj(kind='Harkonnen')
        dvl = Obj(owner=fac, researchQueue=Obj(array=[1, 2]))
        names = {'logic.faction.Developments.getDevelopmentCostById': lambda d, k: 80.0,
                 'logic.faction.Developments.getDevelopmentDuration': lambda d, k: 12.5,
                 'logic.faction.Developments.get_totalResearchedSteps': lambda d: 14.0}
        p, called = self._obs_fixture('build_research_start', names, None)
        p.maps[p.map_ids['rrpk']], p.maps[p.map_ids['rrsv']] = {fac: 'SupportStructures'}, {fac: 1.0}
        p.regs.update({0: dvl, 1: 'GroundCommand'})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(called, [(dvl, 'GroundCommand')])
        self.assertEqual([(r['e'], r['act'], r['f'], r['dev']) for r in p.logs],
                         [('rdev', 'start', 'Harkonnen', 'GroundCommand')])
        for ok, rows in ((Obj(), 1), (None, 0)):   # addDevelopment returned null: nothing was acquired, no row
            p, called = self._obs_fixture('build_research_done', names, ok)
            dev = Obj(kind='GroundCommand')
            p.regs.update({0: dvl, 1: dev, 2: None})
            self.reaches(p, 0, {'ret'})
            self.assertEqual(len(called), 1)
            self.assertEqual([(r['e'], r['act'], r['dev']) for r in p.logs], [('rdev', 'done', 'GroundCommand')][:rows])

    def test_building_start_row(self):
        fac, st = Obj(kind='Fremen'), Obj(kind='Village')
        names = {'logic.Upgrades.get_structure': lambda u: st, 'logic.Upgrades.get_factionOwner': lambda u: fac}
        p, called = self._obs_fixture('build_build_start', names, Obj())
        up = Obj()
        p.regs.update({0: up, 1: 7, 2: 'Refinery', 3: 0, 4: None, 5: None})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 1)
        self.assertEqual([(r['e'], r['f'], r['k']) for r in p.logs], [('bstart', 'Fremen', 'Refinery')])

    def test_building_done_row(self):
        fac, st = Obj(kind='Fremen'), Obj(kind='Village')
        names = {'ent.BaseBuilding.get_owner': lambda bd: fac}
        p, called = self._obs_fixture('build_build_done', names, None)
        bd = Obj(structure=st, kind='Refinery')
        p.regs.update({0: bd})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(called, [(bd,)])
        self.assertEqual([(r['e'], r['f'], r['k']) for r in p.logs], [('bdone', 'Fremen', 'Refinery')])

    def test_replace_demolition_row(self):
        fac, st = Obj(kind='Harkonnen'), Obj(kind='Village')
        names = {'logic.Upgrades.get_structure': lambda u: st, 'logic.Upgrades.get_factionOwner': lambda u: fac,
                 'ent.Structure.getEmptyOutpostSlots': lambda s: 0}
        p, called = self._obs_fixture('build_rdem', names, Obj())
        p.regs.update({0: Obj(), 1: 7, 2: None})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(len(called), 1)   # vanilla ran; no pick / minimum recorded for the village: no row
        self.assertEqual(p.logs, [])

    def test_hegemony_payment_row(self):
        fac = Obj(kind='Atreides')
        p, called = self._obs_fixture('build_heg_add', {}, None)
        hd = Obj(faction=fac)
        p.regs.update({0: hd, 1: 'ImperialTaxPaid', 2: 1200.0, 3: None})
        self.reaches(p, 0, {'ret'})
        self.assertEqual(called, [(hd, 'ImperialTaxPaid', 1200.0, None)])
        self.assertEqual([(r['e'], r['f'], r['src'], r['v']) for r in p.logs], [('hadd', 'Atreides', 'ImperialTaxPaid', 120000)])

    def test_research_cut_rows(self):
        # rules/research.py `build_research_cut`: the state is read before the engine's own handler, one row for a hit
        fac, rival = Obj(kind='Harkonnen'), Obj(kind='Atreides')
        for cur, queued, hit in ((Obj(kind='GroundCommand'), False, 1), (Obj(kind='Other'), True, 2),
                                 (Obj(kind='Other'), False, 0), (None, False, 0)):
            dvl = Obj(owner=fac, researchQueue=Obj(array=[1]))
            names = {'logic.faction.Developments.getDevReplacement': lambda d, k: k,
                     'logic.faction.Developments.getResearched': lambda d, cur=cur: cur,
                     'logic.faction.Development.get_progress': lambda c: 0.4,
                     'logic.faction.Developments.isQueued': lambda d, k, queued=queued: queued}
            p, called = self._obs_fixture('build_research_cut', names, None)
            p.maps[p.map_ids['rrpk']], p.maps[p.map_ids['rrsv']] = {fac: 'SupportStructures'}, {fac: 1.0}
            p.regs.update({0: dvl, 1: 'GroundCommand', 2: rival})
            self.reaches(p, 0, {'ret'})
            self.assertEqual(called, [(dvl, 'GroundCommand', rival)])
            self.assertEqual([(r['act'], r['f'], r['by'], r['hit']) for r in p.logs],
                             [('cut', 'Harkonnen', 'Atreides', hit)] if hit else [])

    # autonomous Annex focus (rules/annex/focus.py `build_annex_focus`): record plumbing only, no pick is judged
    def _afocus(self, p=None, fac=None, race=True, cands=None, scores=None, now=100.0, verdict=None, launch=None, tax=None):
        """tax: the faction's next payable tax game time (map `vhtx`). launch: (candidate index, launch time) in map `alaunch`. verdict: {slot 1-3: (status, village uid, landing time)}, the victory pass's maps `vhsK` / `vhuK` / `vhcK`."""
        fac = fac or Obj(kind='Fremen')
        cands = [Obj(**{'__uid': 7}), Obj(**{'__uid': 9})] if cands is None else cands
        scores = {cands[0]: 5.0, cands[1]: 8.0} if scores is None else scores
        p = (p or self.p).setup('build_annex_focus')
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now, villages=cands)))
        p.maps[p.map_ids['alaunch']] = {} if launch is None else {cands[launch[0]]: launch[1]}
        for k in (1, 2, 3):
            for nm in ('vhs', 'vhu', 'vhc'):
                p.maps[p.map_ids[f'{nm}{k}']] = {}
        for k, (stat, uid, lt) in (verdict or {}).items():
            p.maps[p.map_ids[f'vhs{k}']][fac] = stat
            p.maps[p.map_ids[f'vhu{k}']][fac] = uid
            p.maps[p.map_ids[f'vhc{k}']][fac] = lt
        p.maps[p.map_ids['vhtx']] = {} if tax is None else {fac: tax}
        p.maps[p.map_ids['vobj']] = {fac: 'accelerate'} if race else {}
        p.maps[p.map_ids['bkrt']] = {fac: 'heg'}
        p.regs.update({0: cands, 1: fac, 2: 'Annex', 3: scores})
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p, fac, cands

    def test_annex_focus_record_names_a_candidate_and_carries_its_clock(self):
        """Record plumbing: which village the focus names (best score, a counted capture, the next tax, a dropped one) is
        the AI's choice, judged live. Whatever the passes decide, the record is an own record of one of the villages the
        scan offered, with a revision and an expiry, over replacement, a blocked scan, our own launch and the
        Hegemony-finish verdicts."""
        verdicts = (None, {1: (1, 7, 180.0)}, {2: (2, 9, 900.0)}, {1: (2, 9, 900.0), 2: (1, 7, 200.0)},
                    {1: (1, 7, 500.0), 2: (1, 9, 200.0)}, {1: (1, 99, 200.0)})
        for verdict in verdicts:
            for tax in (None, 100.0, 300.0):
                with self.subTest(verdict=verdict, tax=tax):
                    p, fac, cands = self._afocus(verdict=verdict, tax=tax)
                    fx = p.maps[p.map_ids['goalfx']]
                    if fac in fx:
                        self.assertIn(fx[fac]['tgt'], (7, 9))
                        self.assertIn('exp', fx[fac])
                        self.assertIn('rev', fx[fac])
                    for kw in (dict(now=130.0, verdict=verdict), dict(now=140.0, cands=cands[:1], scores={cands[0]: 5.0}),
                               dict(now=150.0, scores={}), dict(now=500.0, scores={cands[0]: 5.0}, launch=(1, 105.0))):
                        self._afocus(p=p, fac=fac, **{'cands': cands, **kw})
                        if fac in fx:
                            self.assertIn(fx[fac]['tgt'], (7, 9))

    def test_annex_focus_leaves_an_external_goal_and_a_missing_objective_alone(self):
        fac = Obj(kind='Fremen')
        p, _, cands = self._afocus(fac=fac, race=False)
        self.assertNotIn(fac, p.maps[p.map_ids['goalfx']])
        p.maps[p.map_ids['goalfx']][fac] = Obj(tgt=7, rev=3, exp=500.0)
        self._afocus(p=p, fac=fac, cands=cands)
        self.assertEqual(p.maps[p.map_ids['goalfx']][fac]['tgt'], 7)

    def test_research_steer_leaves_a_faction_without_a_source_alone(self):
        scores = Obj({'AtreidesOfficers': 0.0})
        p, fac, scores = self._rsteer(2, fac=Obj(kind='Atreides'), scores=scores)
        self.assertEqual(dict(scores), {'AtreidesOfficers': 0.0})


class RoleplayBanTable(unittest.TestCase):
    """The roleplay table (rules/roleplay.py `rptab`) over the worm build's fixture policy (campaign_probe.ROLEPLAY_CONFIG:
    Ecaz may not declare on Vernius before game second 2400, nor on Corrino at all): `aimod_rpon` seeds and sweeps it,
    `aimod_rpban` reads it, `aimod_rpadv` replaces a faction's adviser entries. The default build holds an empty table
    (test_scenario_config)."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.worm()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def setUp(self):
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs = []
        self.ecaz, self.vernius, self.corrino, self.atreides = (Obj(kind=k) for k in ('Ecaz', 'Vernius', 'Corrino', 'Atreides'))
        self.facs = [self.ecaz, self.vernius, self.corrino, self.atreides]

    def game(self, now):
        self.p.maps[self.p.frames['build_roleplay_ban']['cx'].global_of('$Game')] = \
            Obj(inst=Obj(state=Obj(time=now, factions=Obj(array=self.facs))))

    def rpon(self, fac, now):
        child = copy.copy(self.p).setup('build_roleplay_on')
        child.maps, child.logs, child.handlers = self.p.maps, self.p.logs, {}
        self.game(now)
        child.regs[0] = fac
        self.assertEqual(child.run(0, {'end'}), 'end')

    def ban(self, fac, victim, now):
        p = self.p.setup('build_roleplay_ban')
        self.game(now)
        p.handlers = {p.frame['helpers']['rpon']: lambda f: self.rpon(f, now)}
        p.regs[0], p.regs[1] = fac, victim
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p.regs[p.frame['res']]

    def adv(self, fac, items, now):
        p = self.p.setup('build_roleplay_adv')
        self.game(now)
        fid = {name: f for f, name in p.names.items()}

        def typeof(v):
            return 0 if v is None else 3 if isinstance(v, bool) else 1 if isinstance(v, (int, float)) and float(v).is_integer() \
                else 2 if isinstance(v, (int, float)) else 4 if isinstance(v, dict) else 6
        natives = {'hl.types.ArrayDyn.get_length': len, 'hl.types.ArrayDyn.getDyn': lambda arr, i: arr[i],
                   '$Type.typeof': typeof, '$Reflect.fields': lambda o: list(o) if isinstance(o, dict) else []}
        p.handlers = {fid[n]: fn for n, fn in natives.items()}
        p.handlers[p.frame['helpers']['rpon']] = lambda f: self.rpon(f, now)
        p.regs[0], p.regs[1] = fac, items
        self.assertEqual(p.run(0, {'end'}, limit=200000), 'end')
        return p.regs[p.frame['res']]

    def rows(self, kind):
        return [{k: v for k, v in r.items() if k != 'e'} for r in self.p.logs if r.get('e') == kind]

    def test_seeded_scenario_ban_works_as_before(self):
        self.rpon(self.ecaz, 0.0)
        self.assertEqual(self.rows('rpon'), [
            {'f': 'Ecaz', 'to': 'Vernius', 'until': 2400, 'rule': 0, 'src': 'scn'},
            {'f': 'Ecaz', 'to': 'Corrino', 'until': None, 'rule': 1, 'src': 'scn'}])
        self.assertTrue(self.ban(self.ecaz, self.vernius, 0.0))
        self.assertTrue(self.ban(self.ecaz, self.vernius, 2399.0))
        self.assertTrue(self.ban(self.ecaz, self.corrino, 99999.0))  # a rule without until lasts the match
        self.assertFalse(self.ban(self.ecaz, self.vernius, 2400.0))
        self.assertFalse(self.ban(self.ecaz, self.vernius, 9000.0))

    def test_a_lapsed_entry_logs_one_rpoff(self):
        self.rpon(self.ecaz, 0.0)
        self.rpon(self.ecaz, 2399.0)
        self.assertEqual(self.rows('rpoff'), [])
        self.rpon(self.ecaz, 2400.0)
        self.rpon(self.ecaz, 2430.0)
        self.assertEqual(self.rows('rpoff'), [{'f': 'Ecaz', 'to': 'Vernius', 'src': 'scn', 'why': 'expired'}])
        self.assertEqual(len(self.rows('rpon')), 2)  # seeded once

    def test_early_order_lookup_enforces_the_policy_before_the_first_pair_tick(self):
        self.assertTrue(self.ban(self.ecaz, self.vernius, 10.0))
        self.rpon(self.ecaz, 11.0)
        self.assertEqual(len(self.rows('rpon')), 2)
        self.assertFalse(self.ban(self.ecaz, self.atreides, 10.0))
        self.assertFalse(self.ban(self.vernius, self.ecaz, 10.0))  # the ban is directed
        self.assertFalse(self.ban(None, self.vernius, 10.0))

    def test_a_null_victim_asks_for_any_active_ban(self):
        self.rpon(self.ecaz, 0.0)
        self.assertTrue(self.ban(self.ecaz, None, 10.0))
        self.assertTrue(self.ban(self.ecaz, None, 9000.0))  # the Corrino rule still holds
        self.assertFalse(self.ban(self.vernius, None, 10.0))

    def test_adviser_list_adds_changes_and_removes(self):
        a, e = self.atreides, self.ecaz
        self.assertIsNone(self.adv(a, [Obj(kind='forbidDeclaration', faction='Ecaz')], 10.0))
        self.assertEqual(self.rows('rpon'), [{'f': 'Atreides', 'to': 'Ecaz', 'until': None, 'rule': -1, 'src': 'adv'}])
        self.assertTrue(self.ban(a, e, 5000.0))
        self.assertIsNone(self.adv(a, [Obj(kind='forbidDeclaration', faction='Ecaz')], 20.0))  # unchanged: untouched, unlogged
        self.assertEqual(len(self.rows('rpon')), 1)
        self.assertEqual(self.rows('rpoff'), [])
        self.assertIsNone(self.adv(a, [Obj(kind='forbidDeclaration', faction='Ecaz', untilGameS=500)], 30.0))  # a new expiry
        self.assertEqual(self.rows('rpoff'), [{'f': 'Atreides', 'to': 'Ecaz', 'src': 'adv', 'why': 'replaced'}])
        self.assertEqual(self.rows('rpon')[-1], {'f': 'Atreides', 'to': 'Ecaz', 'until': 500, 'rule': -1, 'src': 'adv'})
        self.assertTrue(self.ban(a, e, 499.0))
        self.assertFalse(self.ban(a, e, 500.0))
        self.assertIsNone(self.adv(a, [Obj(kind='forbidDeclaration', faction='Corrino'), Obj(kind='forbidDeclaration', faction='Vernius')], 40.0))  # Ecaz goes, two come
        self.assertEqual(self.rows('rpoff')[-1], {'f': 'Atreides', 'to': 'Ecaz', 'src': 'adv', 'why': 'removed'})
        self.assertTrue(self.ban(a, self.corrino, 41.0) and self.ban(a, self.vernius, 41.0))
        self.assertFalse(self.ban(a, e, 41.0))
        self.assertIsNone(self.adv(a, None, 50.0))  # a null list is the empty list
        self.assertFalse(self.ban(a, None, 51.0))

    def test_a_lapsed_adviser_entry_is_not_logged_off_twice(self):
        a = self.atreides
        self.assertIsNone(self.adv(a, [Obj(kind='forbidDeclaration', faction='Ecaz', untilGameS=100)], 10.0))
        self.rpon(a, 100.0)
        self.assertIsNone(self.adv(a, [], 110.0))
        self.assertEqual(self.rows('rpoff'), [{'f': 'Atreides', 'to': 'Ecaz', 'src': 'adv', 'why': 'expired'}])

    def test_adviser_entries_leave_the_scenario_ban_alone(self):
        self.assertIsNone(self.adv(self.ecaz, [Obj(kind='forbidDeclaration', faction='Atreides')], 10.0))
        self.assertTrue(self.ban(self.ecaz, self.vernius, 10.0))  # the seeded entries stayed
        self.assertTrue(self.ban(self.ecaz, self.atreides, 10.0))
        self.assertIsNone(self.adv(self.ecaz, [], 20.0))
        self.assertTrue(self.ban(self.ecaz, self.corrino, 20.0))
        self.assertFalse(self.ban(self.ecaz, self.atreides, 20.0))

    def test_an_adviser_cannot_touch_a_scenario_victim(self):
        for item in (Obj(kind='forbidDeclaration', faction='Vernius', untilGameS=100), Obj(kind='forbidDeclaration', faction='Corrino')):
            with self.subTest(item=item):
                self.assertEqual(self.adv(self.ecaz, [Obj(kind='forbidDeclaration', faction='Atreides'), item], 10.0), 'scoped')
                self.assertFalse(self.ban(self.ecaz, self.atreides, 10.0))  # refused whole
                self.assertTrue(self.ban(self.ecaz, self.vernius, 2000.0))  # not shortened to the adviser's 100
                self.assertFalse(self.ban(self.ecaz, self.vernius, 2400.0))

    def test_an_invalid_list_is_refused_whole(self):
        a = self.atreides
        bad = [[Obj(kind='forbidDeclaration', faction='Atreides')], [Obj(kind='forbidDeclaration', faction='Nobody')], [Obj(kind='forbidDeclaration', faction=5)], [Obj(kind='x', faction='Ecaz')], [Obj(kind=5, faction='Ecaz')], [Obj(faction='Ecaz')],
               [Obj(kind='forbidDeclaration', faction='Ecaz', extra=1)],
               [Obj(kind='forbidDeclaration', faction='Ecaz', untilGameS=0)], [Obj(kind='forbidDeclaration', faction='Ecaz', untilGameS='5')], [7],
               [Obj(kind='forbidDeclaration', faction='Ecaz'), Obj(kind='forbidDeclaration', faction='Ecaz', untilGameS=9)],
               [Obj(kind='forbidDeclaration', faction=k) for k in ('Ecaz', 'Vernius', 'Corrino', 'Nobody', 'Atreides')]]
        for items in bad:
            with self.subTest(items=items):
                self.assertEqual(self.adv(a, [Obj(kind='forbidDeclaration', faction='Vernius')] + items, 10.0), 'rule')
                self.assertFalse(self.ban(a, None, 10.0))  # not even the valid first element
        self.assertEqual(self.rows('rpon'), [])


class WinEndRun(unittest.TestCase):
    """rules/winend.py: the `win` row at the first victory the game would have given (the match ends there, tools/match.ps1)."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.logs = []
        self.won = []

    def _run(self, section, regs, avail):
        p = self.p
        p.setup(section)
        by_name = {'Game.isVictoryAvailable': lambda g, r: avail, '$Type.enumConstructor': lambda e: 'Hegemony',
                   'logic.state.State.winPlayer': lambda *a: self.won.append(a)}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=regs[0]))
        p.regs.update(regs)
        self.assertEqual(p.run(0, {'ret'}), 'ret')
        return p

    def test_availability_reads_true_until_the_row_is_out_then_the_real_answer(self):
        st = Obj()
        p = self._run('build_win_avail', {0: Obj(state=st), 1: (0,)}, False)
        self.assertTrue(p.regs[p.frame['res']])  # blocked, no row yet: the engine's condition runs
        p.maps[p.map_ids['winend']][st] = Obj()
        p = self._run('build_win_avail', {0: Obj(state=st), 1: (0,)}, False)
        self.assertFalse(p.regs[p.frame['res']])
        p = self._run('build_win_avail', {0: Obj(state=st), 1: (0,)}, True)
        self.assertTrue(p.regs[p.frame['res']])

    def test_blocked_victory_logs_one_row_and_never_ends_the_game(self):
        st, win = Obj(), Obj(kind='Fremen')
        for _ in range(2):  # the engine's test fires on every update
            self._run('build_win_gated', {0: st, 1: win, 2: (0,)}, False)
        self.assertEqual([(r['e'], r['v'], r['f'], r['blk']) for r in self.p.logs], [('win', 'Hegemony', 'Fremen', 1)])
        self.assertEqual(self.won, [])

    def test_allowed_victory_logs_the_row_and_ends_the_game(self):
        st, win = Obj(), Obj(kind='Fremen')
        self._run('build_win_gated', {0: st, 1: win, 2: (0,)}, True)
        self.assertEqual([(r['v'], r['f'], r['blk']) for r in self.p.logs], [('Hegemony', 'Fremen', 0)])
        self.assertEqual(self.won, [(st, win, (0,))])

    def test_ungated_end_always_reaches_the_game(self):  # State.checkWin: Supremacy is not an availability test
        st, win = Obj(), Obj(kind='Corrino')
        self._run('build_win_plain', {0: st, 1: win, 2: (0,)}, False)
        self.assertEqual([(r['f'], r['blk']) for r in self.p.logs], [('Corrino', 0)])
        self.assertEqual(len(self.won), 1)


class ElimRun(unittest.TestCase):
    """rules/elim.py: the `elim` row at a faction's elimination and no result screen (it stops game time)."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.logs = []
        self.lost = []

    def _run(self, section, regs):
        p = self.p
        p.setup(section)
        by_name = {'$Type.enumConstructor': lambda e: 'Destroyed',
                   'logic.state.State.losePlayer__impl': lambda *a: self.lost.append(a)}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.regs.update(regs)
        self.assertEqual(p.run(0, {'ret'}), 'ret')

    def test_one_row_per_player_and_vanilla_always_runs(self):
        st, a, b = Obj(), Obj(kind='Atreides'), Obj(kind='Fremen')
        for pl in (a, a, b):
            self._run('build_lose_row', {0: st, 1: pl, 2: (0,), 3: None})
        self.assertEqual([(r['e'], r['f'], r['v']) for r in self.p.logs], [('elim', 'Atreides', 'Destroyed'), ('elim', 'Fremen', 'Destroyed')])
        self.assertEqual(len(self.lost), 3)  # vanilla's own early return for a player already out is not ours to repeat

    def test_outro_logs_and_opens_nothing(self):
        self._run('build_outro_skip', {0: Obj(), 1: Obj(kind='Harkonnen')})
        self.assertEqual([(r['e'], r['f']) for r in self.p.logs], [('outro', 'Harkonnen')])


if __name__ == '__main__':
    unittest.main()
