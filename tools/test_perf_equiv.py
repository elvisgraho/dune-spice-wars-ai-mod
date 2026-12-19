"""Offline equivalence and invalidation contract tests for §4 performance optimizations:
- `heal/destinations.py` (`_micro_owner` + `build_unsafe`): single-pass cache reuse within one micro pass, exact
  candidate-specific self exclusion / crossings / sticky / rally danger, zero-threat early exit, and full release on exit
  or tick change.
- `fieldable.py` (`build_field`): exact `eta` walk fast-path, `maxSupply <= 0` fast-path, and single-tick `fvsp` cache
  with invalidation on supply, position, target owner, mission/order membership, claims, horizon `T`, and tick time.
- `world.py` (`build_threat`): exact equivalence of hoisted target properties and local 1-entry war memo across war,
  visibility/sightings, army position, and zone-owner changes.
- `hegfinish.py` (`build_bkill_tick`): single-scan caching of both strong and weak (enemy & neutral) candidates across
  all three slots, with invalidation on the next scan time."""
import copy
import types
import unittest

from campaign_probe import Obj, Probe
from rules.hegfinish import VH_CAPS, VH_T, VH_VIL, VH_WEAK
from rules.thresholds import CROSS_R, LOCAL, OUT_R, RALLY_MIN_H, SAFE_R, SIEGE_P


class Arr(list):
    """ArrayObj / ArrayProxyData stand-in (same shape as test_emitted_sections_run.Arr)."""

    def get(self, key, default=None):
        return self if key == 'array' else default


class UnsafePassCacheEquiv(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    def _run_unsafe(self, p, s, army, sticky, fac):
        child = copy.copy(p)
        child.setup('build_unsafe')
        child.regs.update({0: s, 1: army, 2: sticky, 3: fac})
        self.assertEqual(child.run(0, {'end'}), 'end')
        return child.regs[child.frame['res']]

    def test_zero_threat_early_exit_skips_own_and_preserves_safe(self):
        p = self.p
        p.setup('build_unsafe')
        cx = p.frame['cx']
        us = Obj(kind='Atreides', structures=Obj(array=[]))
        s = Obj(posx=0.0, posy=0.0, owner=us, zone=Obj(owner=us))
        army = Obj(posx=300.0, posy=0.0, owner=us)
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, factions=Obj(array=[us]))))
        counts = {'threat': 0, 'own': 0}
        p.handlers = {
            p.frame['threat']: lambda f, e, r: counts.__setitem__('threat', counts['threat'] + 1) or 0.0,
            p.frame['own']: lambda f, e, r, ex: counts.__setitem__('own', counts['own'] + 1) or 50.0,
            p.frame['pw']: lambda a: 50.0,
            p.frame['terrain']: lambda f, z: 1.0,
        }
        res = self._run_unsafe(p, s, army, False, us)
        self.assertEqual(res, 0)
        self.assertEqual(counts['threat'], 1)
        self.assertEqual(counts['own'], 0)

    def test_micro_pass_reuses_shared_components_keeps_candidate_specifics_and_releases(self):
        p = self.p
        p.setup('build_unsafe')
        cx = p.frame['cx']
        threat_fid = p.frame['threat']
        own_fid = p.frame['own']
        pw_fid = p.frame['pw']
        terrain_fid = p.frame['terrain']
        ai_owner_fid = cx.fn('logic.ai.AIModule.get_aiOwner').findex.value
        micro_fid = next(
            fid for fid, v in p.built.items()
            if v[0].endswith('safe_heal')
            and any(op.op.startswith('Call') and op.df.get('fun') is not None
                    and op.df['fun'].value == ai_owner_fid
                    for op in next(g for g in p.code.functions if g.findex.value == fid).ops)
        )
        orig_micro = cx.fn('logic.ai.AIUnits.unitMicroManagement')
        micro_fn = next(g for g in p.code.functions if g.findex.value == micro_fid)
        # Find the one non-traplog untrapped Call* inside _micro_owner (orig_micro, or its cost.split proxy)
        depth, micro_call_fid = 0, None
        for op in micro_fn.ops:
            if op.op == 'Trap':
                depth += 1
            elif op.op == 'EndTrap':
                depth -= 1
            elif depth == 0 and op.op.startswith('Call') and op.df.get('fun') is not None:
                fid = op.df['fun'].value
                if not p.built.get(fid, ('',))[0].endswith('build_traplog'):
                    micro_call_fid = fid
                    break
        self.assertIsNotNone(micro_call_fid)
        micro_nargs = len(cx.code.types[orig_micro.type.value].definition.args)

        us = Obj(kind='Fremen', structures=Obj(array=[]))
        foe = Obj(kind='Harkonnen', structures=Obj(array=[]))
        s_main = Obj(posx=400.0, posy=0.0, owner=us, zone=Obj(owner=us))
        far_a = Obj(posx=0.0, posy=0.0, owner=us)           # dist 400 > SAFE_R: shares own(us, s, SAFE_R, null)
        near_a = Obj(posx=400.0, posy=10.0, owner=us)       # dist 10 <= SAFE_R: must keep self-excluded own call
        enemy_v = Obj(posx=200.0, posy=40.0, owner=foe, siege=Obj())
        foe['structures']['array'].append(enemy_v)

        state = Obj(time=200.0, factions=Obj(array=[us, foe]))
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        p.wars = {frozenset((us, foe))}

        threat_val = {'s': 150.0, 'v': 0.0}
        own_calls = []
        threat_calls = []

        def h_threat(f, e, r):
            threat_calls.append((f, e, r))
            return threat_val['s'] if e is s_main else threat_val['v']

        def h_own(f, e, r, ex):
            own_calls.append((f, e, r, ex))
            return 100.0 if ex is None else 0.0

        base_handlers = {
            threat_fid: h_threat,
            own_fid: h_own,
            pw_fid: lambda a: 50.0,
            terrain_fid: lambda f, z: 1.0,
            cx.fn('logic.ai.AIModule.get_aiOwner').findex.value: lambda m: m['owner'],
        }

        inside_results = {}

        def micro_body(*_args):
            # 1) Warzone retreat (self=None) twice on s_main -> threat & own called once, second call hits cache
            inside_results['wz1'] = self._run_unsafe(p, s_main, None, False, us)
            inside_results['wz2'] = self._run_unsafe(p, s_main, None, False, us)
            # 2) Sticky flag changes threshold on the same cached threat/own (150 vs 100*STICKY=200 -> 0 safe)
            inside_results['sticky_false'] = self._run_unsafe(p, s_main, None, False, us)
            inside_results['sticky_true'] = self._run_unsafe(p, s_main, None, True, us)
            # 3) Far army (> SAFE_R) shares both threat and own(null) from cache; route crosses enemy_v (threat 0)
            inside_results['far'] = self._run_unsafe(p, s_main, far_a, False, us)
            # 4) Near army (<= SAFE_R) reuses threat from cache, but MUST call uncached own(us, s_main, SAFE_R, near_a)
            inside_results['near'] = self._run_unsafe(p, s_main, near_a, False, us)
            # 5) Rally danger remains candidate-specific even inside an active pass
            p.maps[p.map_ids['rly']][us] = s_main
            p.maps[p.map_ids['rlyt']][us] = 200.0
            inside_results['rally'] = self._run_unsafe(p, s_main, None, False, us)
            p.maps[p.map_ids['rly']].pop(us, None)
            p.maps[p.map_ids['rlyt']].pop(us, None)
            return None

        p.handlers = dict(base_handlers)
        p.handlers[micro_call_fid] = micro_body
        p.fb = types.SimpleNamespace(ops=micro_fn.ops, labels=p.built[micro_fid][1],
                                     regs=[r.value for r in micro_fn.regs])
        p.regs = {i: (Obj(owner=us) if i == 0 else 0.0) for i in range(micro_nargs)}
        p.traps = []
        p.run(0, {len(micro_fn.ops) - 1})

        # Exact equivalence of outputs:
        self.assertEqual(inside_results['wz1'], 1)
        self.assertEqual(inside_results['wz2'], 1)
        self.assertEqual(inside_results['sticky_false'], 1)
        self.assertEqual(inside_results['sticky_true'], 0)
        self.assertEqual(inside_results['far'], 1)    # own(null)=100, pw=50 -> m2=300 >= 150 -> 1 (contested)
        self.assertEqual(inside_results['near'], 2)   # own(near_a)=0, pw=50 -> m2=100 < 150 -> 2 (overwhelming)
        self.assertEqual(inside_results['rally'], 2)
        # Shared SAFE_R threat called ONCE across all 6 s_main evaluations; LOCAL threat called ONCE for crossed enemy_v
        safe_threats = [c for c in threat_calls if c[1] is s_main and c[2] == SAFE_R]
        loc_threats = [c for c in threat_calls if c[1] is enemy_v and c[2] == LOCAL]
        self.assertEqual(len(safe_threats), 1)
        self.assertEqual(len(loc_threats), 1)
        # Shared own(null) called ONCE (reused by wz2, sticky, far); near_a invoked exact self-excluded own(near_a)
        self.assertEqual(len([c for c in own_calls if c[3] is None]), 1)
        self.assertEqual(len([c for c in own_calls if c[3] is near_a]), 1)

        # Full release on _micro_owner exit: all pass maps emptied and umf/umt removed
        for nm in ('uht', 'uhtl', 'uho', 'umf', 'umt'):
            self.assertEqual(p.maps[p.map_ids[nm]], {}, f'map {nm} not released on exit')

        # Outside micro pass, mutating threat / war / owner is observed immediately with zero stale hits
        threat_val['s'] = 0.0
        self.assertEqual(self._run_unsafe(p, s_main, None, False, us), 0)
        threat_val['v'] = 2.0 * RALLY_MIN_H
        self.assertEqual(self._run_unsafe(p, s_main, far_a, False, us), 2)
        p.wars = set()  # war ended: enemy_v no longer blocks crossing
        self.assertEqual(self._run_unsafe(p, s_main, far_a, False, us), 0)

        # Even if umf/umt were stamped at t=200 and tick advances to t=201, stale pass cache is ignored
        p.maps[p.map_ids['umf']][state] = us
        p.maps[p.map_ids['umt']][state] = 200.0
        p.maps[p.map_ids['uht']][us] = {s_main: 0.0}
        state['time'] = 201.0
        threat_val['s'] = 999.0
        self.assertEqual(self._run_unsafe(p, s_main, None, False, us), 2)

    def test_loop1_checks_crosses_before_threat(self):
        """Our own sieged structure off the walk segment must NOT invoke threat(owner, ce, LOCAL)."""
        p = self.p
        p.setup('build_unsafe')
        cx = p.frame['cx']
        us = Obj(kind='Atreides', structures=Obj(array=[]))
        foe = Obj(kind='Harkonnen', structures=Obj(array=[]))
        off_line = Obj(posx=200.0, posy=500.0, owner=us, siege=Obj(besiegingFaction=foe))
        us['structures']['array'].append(off_line)
        s = Obj(posx=400.0, posy=0.0, owner=us, zone=Obj(owner=us))
        army = Obj(posx=0.0, posy=0.0, owner=us)
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, factions=Obj(array=[us, foe]))))
        p.wars = {frozenset((us, foe))}
        loc_calls = []
        p.handlers = {
            p.frame['threat']: lambda f, e, r: (loc_calls.append(e) if r == LOCAL else None) or 0.0,
            p.frame['own']: lambda f, e, r, ex: 0.0,
            p.frame['pw']: lambda a: 100.0,
            p.frame['terrain']: lambda f, z: 1.0,
        }
        self.assertEqual(self._run_unsafe(p, s, army, False, us), 0)
        self.assertEqual(loc_calls, [])
        # Moving off_line onto the segment DOES call LOCAL threat and returns 2 when threat >= RALLY_MIN_H
        off_line['posy'] = CROSS_R * 0.5
        p.handlers[p.frame['threat']] = lambda f, e, r: (loc_calls.append(e) if r == LOCAL else None) or (2.0 * RALLY_MIN_H)
        self.assertEqual(self._run_unsafe(p, s, army, False, us), 2)
        self.assertEqual(loc_calls, [off_line])


class FieldPoolEquiv(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    def _call_field(self, p, fac, target, T, kind='Annex'):
        p.setup('build_field')
        p.regs.update({0: fac, 1: target, 2: T, 3: kind})
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p.regs[p.frame['res']]

    def test_fast_paths_cache_hit_and_all_invalidations(self):
        p = self.p
        p.setup('build_field')
        cx = p.frame['cx']
        p.maps = {i: {} for i in p.map_ids.values()}
        state = Obj(time=100.0)
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))

        foe = Obj(kind='Harkonnen')
        a1 = Obj(posx=0.0, posy=0.0, supply=100.0, maxSupply=100.0, life=1.0)
        a_mech = Obj(posx=0.0, posy=0.0, supply=0.0, maxSupply=0.0, life=1.0)  # maxSupply <= 0 skips vsupd
        idle_pool = [a1, a_mech]
        us = Obj(kind='Smugglers', structures=Obj(array=[Obj()]),
                 aiController=Obj(aiOrders=Obj(orders=Obj(array=[])), aiUnits=Obj()))
        village = Obj(posx=300.0, posy=0.0, owner=foe)

        eta_calls = []
        vsup_calls = []
        vsup_allow = {a1: True}

        by_name = {
            '$HAI.getDefaultUnitQueryArgs': lambda k: {},
            'logic.ai.AIUnits.getUnits': lambda u, q: list(idle_pool),
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[p.frame['helpers']['eta']] = lambda f, a, s: eta_calls.append(a) or 30.0
        p.handlers[p.frame['helpers']['vsupd']] = lambda f, a, s: vsup_calls.append(a) or vsup_allow.get(a, True)

        # 1) First call: walk = 300/CONTEST_SPD (50) <= 180 skips eta; a_mech (maxSupply 0) skips vsupd; a1 calls vsupd once
        out1 = self._call_field(p, us, village, 180.0, 'Annex')
        self.assertEqual(out1, [a1, a_mech])
        self.assertEqual(eta_calls, [])
        self.assertEqual(vsup_calls, [a1])

        # 2) Identical second call at same tick: exact same result, ZERO extra vsupd calls
        vsup_calls.clear()
        out2 = self._call_field(p, us, village, 180.0, 'Annex')
        self.assertEqual(out2, [a1, a_mech])
        self.assertEqual(vsup_calls, [])

        # 3) Forecast horizon T shrinks so walk (50) > T (dist 300 >= SHUTTLE_MIN): calls eta;
        #    shuttle (30 <= 40) passes via eta fallback, while T=20 rejects (30 > 20) even with cached fvsp!
        self.assertEqual(self._call_field(p, us, village, 40.0, 'Annex'), [a1, a_mech])
        self.assertEqual(len(eta_calls), 2)
        self.assertEqual(vsup_calls, [])
        eta_calls.clear()
        self.assertEqual(self._call_field(p, us, village, 20.0, 'Annex'), [])
        self.assertEqual(len(eta_calls), 2)
        eta_calls.clear()

        # 4) Mission membership / claim change (same tick): removing a1 from getUnits OR claiming a1 drops it immediately
        idle_pool.remove(a1)
        self.assertEqual(self._call_field(p, us, village, 180.0, 'Annex'), [a_mech])
        idle_pool.insert(0, a1)
        p.maps[p.map_ids['tkp']][a1] = SIEGE_P + 1.0
        p.maps[p.map_ids['tkt']][a1] = 100.0
        self.assertEqual(self._call_field(p, us, village, 180.0, 'Annex'), [a_mech])
        p.maps[p.map_ids['tkp']].clear()
        p.maps[p.map_ids['tkt']].clear()

        # 5) Supply change (same tick) invalidates fvsp and re-calls vsupd
        vsup_calls.clear()
        a1['supply'] = 50.0
        vsup_allow[a1] = False
        self.assertEqual(self._call_field(p, us, village, 180.0, 'Annex'), [a_mech])
        self.assertEqual(vsup_calls, [a1])

        # 6) Army position change (same tick) invalidates fvsp and re-calls vsupd
        vsup_calls.clear()
        a1['posx'] = 10.0
        vsup_allow[a1] = True
        self.assertEqual(self._call_field(p, us, village, 180.0, 'Annex'), [a1, a_mech])
        self.assertEqual(vsup_calls, [a1])

        # 7) Target owner change (same tick) invalidates fvsp and re-calls vsupd
        vsup_calls.clear()
        village['owner'] = None
        vsup_allow[a1] = False
        self.assertEqual(self._call_field(p, us, village, 180.0, 'Annex'), [a_mech])
        self.assertEqual(vsup_calls, [a1])

        # 8) Tick time advances: clears fvsp and re-calls vsupd
        vsup_calls.clear()
        state['time'] = 101.0
        vsup_allow[a1] = True
        self.assertEqual(self._call_field(p, us, village, 180.0, 'Annex'), [a1, a_mech])
        self.assertEqual(vsup_calls, [a1])


class ThreatEquiv(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    def _run_threat(self, p, fid, fac, place, radius):
        f = next(g for g in p.code.functions if g.findex.value == fid)
        p.fb = types.SimpleNamespace(ops=f.ops, labels=p.built[fid][1], regs=[r.value for r in f.regs])
        p.regs = {0: fac, 1: place, 2: radius}
        p.traps = []
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p.regs[f.ops[-1].df['ret'].value]

    def test_war_visibility_position_and_zone_owner_changes(self):
        p = self.p
        p.setup('build_unsafe')
        cx = p.frame['cx']
        pw_fid = p.frame['pw']
        threat_fid = p.frames['build_field']['helpers']['threat']

        us = Obj(kind='Atreides')
        f1 = Obj(kind='Harkonnen')
        f2 = Obj(kind='Fremen')
        z_ours = Obj(owner=us)
        z_other = Obj(owner=f1)
        place = Obj(posx=0.0, posy=0.0, owner=us, zone=z_ours, siege=Obj())
        a1 = Obj(posx=20.0, posy=0.0, owner=f1, visible=True, power=100.0, zone=z_ours)
        a2 = Obj(posx=25.0, posy=0.0, owner=f1, visible=True, power=150.0, zone=z_ours)
        a3 = Obj(posx=30.0, posy=0.0, owner=f2, visible=True, power=200.0, zone=z_ours)
        state = Obj(time=100.0, armies=[a1, a2, a3])

        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        p.wars = {frozenset((us, f1))}
        p.handlers = {
            pw_fid: lambda a: a['power'],
            cx.fn('ent.MobileEntity.getCurrentPathEnd').findex.value: lambda a: None,
        }

        # F1 at war (2 armies, consecutive war memo hits), F2 at peace -> 100 + 150 = 250
        self.assertAlmostEqual(self._run_threat(p, threat_fid, us, place, 100.0), 250.0)

        # War change (F2 enters war): 250 + 200 = 450
        p.wars.add(frozenset((us, f2)))
        self.assertAlmostEqual(self._run_threat(p, threat_fid, us, place, 100.0), 450.0)

        # Visibility change (a2 hidden, no sighting -> dropped): 100 + 200 = 300
        a2['visible'] = False
        self.assertAlmostEqual(self._run_threat(p, threat_fid, us, place, 100.0), 300.0)

        # Army position change (a1 moves outside radius 100, not moving -> dropped): 200
        a1['posx'] = 500.0
        self.assertAlmostEqual(self._run_threat(p, threat_fid, us, place, 100.0), 200.0)

        # Zone owner change (place on our land vs enemy land affects OUT_W on off-land stationary a3 beyond OUT_R)
        a3['zone'] = z_other
        a3['posx'] = OUT_R + 50.0
        on_ours = self._run_threat(p, threat_fid, us, place, OUT_R + 100.0)
        place['zone'] = z_other
        on_theirs = self._run_threat(p, threat_fid, us, place, OUT_R + 100.0)
        self.assertLess(on_ours, on_theirs)
        self.assertAlmostEqual(on_theirs, 200.0)


class HegScanCacheEquiv(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    def test_single_scan_tests_each_village_once_and_invalidates_next_scan(self):
        p = self.p
        frame = p.frames['build_bkill_tick']
        cx = frame['cx']
        us = Obj(kind='Atreides', base=Obj(posx=0.0, posy=0.0, mainBase=True),
                 h=18000.0, au=500.0, inf=0.0, prod=50.0, aprod=10.0,
                 armies=Obj(array=Arr([Obj(posx=0.0, posy=0.0, harvestComponent=None)])),
                 aiController=Obj(aiOrders=Obj(orders=Arr([]))))
        v_weak = Obj(__uid=1, owner=None, posx=100.0, posy=0.0, siege=None, capture=None,
                     traits={}, attackable=True, mainBase=False)
        v_s1 = Obj(__uid=2, owner=None, posx=300.0, posy=0.0, siege=None, capture=None,
                   traits={}, attackable=True, mainBase=False)
        v_s2 = Obj(__uid=3, owner=None, posx=200.0, posy=0.0, siege=None, capture=None,
                   traits={}, attackable=True, mainBase=False)
        state = Obj(time=100.0, factions=Arr([us]), villages=Arr([v_weak, v_s1, v_s2]), spiceReport=None)

        p.setup('build_bkill_tick')
        p.logs = []
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[cx.global_of('$Data')] = Obj(ability=Obj(byId={'PeacefullyAnnex': Obj(id='PeacefullyAnnex')}))

        fc_calls = []
        fc_ratio = {v_weak: 0.1, v_s1: 2.0, v_s2: 2.0}

        by_name = {
            'Game.isVictoryAvailable': lambda g, v: True,
            'ent.Faction.get_mainBase': lambda f: f.get('base'),
            'ent.Faction.getResource': lambda f, i: f['h'] if i == 7 else (f['au'] if i == 6 else 0.0),
            'ent.Faction.getCachedResNetProd': lambda f, i: f['prod'] if i == 7 else (f['aprod'] if i == 6 else 0.0),
            'ent.Faction.getVillages': lambda f: Arr([Obj() for _ in range(9)]),
            'ent.Faction.get_hegemonyData': lambda f: None,
            'ent.Faction.isInVisibleCell': lambda f, e: False,
            'ent.Entity.get_zone': lambda e: Obj(),
            'ent.Entity.canBeAttacked': lambda e, f: True,
            'ent.Zone.getDistanceToPlayerBase': lambda z, f, n: 9,
            'logic.faction.$AbilityManager.isAbilityForFaction': lambda ab, f: False,
            'ent.comp.CaptureComponent.get': lambda cc, f, k: None,
            'ent.comp.SiegeComponent.getOccupationActionCost': lambda sg, k, n, f: Arr([Obj(qty=100.0)]),
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        helpers = p.frame['helpers']
        p.handlers[helpers['field']] = lambda *a: None
        p.handlers[helpers['joint']] = lambda *a: 0.0
        p.handlers[helpers['eta']] = lambda f, a, b: 10.0

        def fake_forecast(fac, place, T, attack, units):
            fc_calls.append(place['__uid'])
            r = fc_ratio[place]
            p.maps[p.map_ids['fco']][fac] = r * 100.0
            p.maps[p.map_ids['fct']][fac] = 100.0
            return r

        p.handlers[helpers['forecast']] = fake_forecast

        # Scan 1 (t=100): v_weak fails once (not re-tested in slots 1..2), v_s1 passes in slot 0 then reused in slot 1!
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertEqual(fc_calls.count(1), 1)  # neutral v_weak tested ONCE across all 3 slots
        self.assertEqual(fc_calls.count(2), 1)  # strong v_s1 tested ONCE across slots 0 & 1
        self.assertEqual(fc_calls.count(3), 1)
        picked1 = [v['__uid'] if (v := p.maps[p.map_ids[m]].get(us)) is not None else None for m in VH_VIL]
        self.assertEqual(picked1[:2], [3, 2])
        self.assertIsNone(picked1[2])
        # Strong entries stored as -(t+1) in VH_WEAK, weak entry as +t
        self.assertEqual(p.maps[p.map_ids[VH_WEAK]][us][v_weak], 100.0)
        self.assertEqual(p.maps[p.map_ids[VH_WEAK]][us][v_s1], -101.0)

        # Scan 2 (t = 100 + VH_T = 130, crossing BK_T=10 boundary with dt=1 and VH_T=30 throttle):
        # flipping v_weak to strong invalidates the previous scan's VH_WEAK entries (+100 and -101).
        fc_calls.clear()
        fc_ratio[v_weak] = 2.0
        state['time'] = 100.0 + VH_T
        p.setup('build_bkill_tick')
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertEqual(fc_calls.count(1), 1)
        self.assertEqual(fc_calls.count(2), 1)
        self.assertEqual(fc_calls.count(3), 1)
        picked2 = [v['__uid'] if (v := p.maps[p.map_ids[m]].get(us)) is not None else None for m in VH_VIL]
        self.assertEqual(picked2, [1, 3, 2])
        self.assertEqual(len([p.maps[p.map_ids[m]].get(us) for m in VH_CAPS]), 3)


if __name__ == '__main__':
    unittest.main()
