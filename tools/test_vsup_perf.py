"""Offline equivalence and invalidation contract tests for `rules/vsup.py` (`_vsup_walk` / `build_vsup_core`):
- Per-faction `vwk` cache (`_fac_map`): two factions evaluating the same village `s` within `VSUP_WALK_T` do NOT evict
  each other's cached path (`PathGrid.getFullPath` runs once per faction, not on every alternating call).
- Zone-run coalescing: consecutive segments in the same zone collapse into one `(zone, length)` run in `vwk`, and null
  zone segments are skipped without consuming `lim`, producing the exact same priced cost in `vsq`.
- Invalidation: changing a faction's `structures.array.length` invalidates only that faction's `vwk` entry, and entries
  expire cleanly once `state.time - t > VSUP_WALK_T`."""
import unittest

from campaign_probe import Obj, Probe
from rules.thresholds import VSUP_DAY, VSUP_WALK_T


class VsupWalkCacheEquiv(unittest.TestCase):
    def _setup_vsup(self):
        p = Probe.shared()
        p.setup('build_vsup_core')
        names = p.names
        fid = lambda suffix: next(i for i, n in names.items() if n.endswith(suffix))
        p.handlers[fid('Unit.isMechanical')] = lambda a: False
        p.handlers[fid('Army.getSupplyChanges')] = lambda a, *rest: -3.0
        p.handlers[fid('Unit.getSpeed')] = lambda a, *rest: 10.0
        p.handlers[fid('Object.clearSelfAtbCache')] = lambda a, *rest: None
        p.handlers[p.frame['land']] = lambda fac, e: 0.0
        return p, fid

    def _run_core(self, p, army, leg, target, lift=False):
        p.regs = {0: army, 1: leg, 2: lift, 3: target}
        p.traps = []
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p.regs[p.frame['res']], p.maps[p.map_ids['vsq']][army]

    def test_two_factions_same_target_no_eviction_coalescing_and_invalidation(self):
        p, fid = self._setup_vsup()
        pg_a, pg_b = Obj(), Obj()
        fac_a = Obj(pathGrid=pg_a, structures=Obj(array=[Obj()]))
        fac_b = Obj(pathGrid=pg_b, structures=Obj(array=[Obj(), Obj()]))
        z_ours_a = Obj(owner=fac_a, cells=[Obj()])
        z_shared = Obj(owner=None, cells=[Obj()])
        z_enemy_b = Obj(owner=None, cells=[Obj()])
        target = Obj(posx=120.0, posy=0.0)

        path_a = [Obj(x=0.0, y=0.0), Obj(x=30.0, y=0.0), Obj(x=60.0, y=0.0), Obj(x=90.0, y=0.0), Obj(x=120.0, y=0.0)]
        path_b = [Obj(x=0.0, y=100.0), Obj(x=30.0, y=100.0), Obj(x=60.0, y=100.0), Obj(x=90.0, y=100.0),
                  Obj(x=120.0, y=100.0)]
        full_path_calls = []

        def get_full_path(pg, *rest):
            full_path_calls.append(pg)
            return path_a if pg is pg_a else path_b

        def get_zone_at(wd, x, y):
            if y >= 50.0:
                return z_enemy_b
            return z_ours_a if x < 60.0 else z_shared

        p.handlers[fid('PathGrid.findNearest')] = lambda pg, q: Obj(x=0.0, y=0.0)
        p.handlers[fid('PathGrid.getFullPath')] = get_full_path
        p.handlers[fid('World.getZoneAt')] = get_zone_at

        state = Obj(time=100.0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state, world=Obj()))

        army_a = Obj(maxSupply=300.0, supply=200.0, owner=fac_a, posx=0.0, posy=0.0, cell=Obj())
        army_b = Obj(maxSupply=300.0, supply=200.0, owner=fac_b, posx=0.0, posy=0.0, cell=Obj())

        expected_a = 18.0 / VSUP_DAY
        expected_b = 36.0 / VSUP_DAY

        # 1) Alternating queries from two factions on the same village within VSUP_WALK_T:
        #    each faction computes its path once and never evicts the other's entry.
        for t in (100.0, 105.0, 115.0):
            state['time'] = t
            _, cost_a = self._run_core(p, army_a, 120.0, target)
            _, cost_b = self._run_core(p, army_b, 120.0, target)
            self.assertAlmostEqual(cost_a, expected_a, places=9)
            self.assertAlmostEqual(cost_b, expected_b, places=9)

        self.assertEqual(full_path_calls, [pg_a, pg_b])

        # 2) Cached entries are stored per-faction and coalesced into zone runs (not 4 raw segments).
        vwk = p.maps[p.map_ids['vwk']]
        rec_a = vwk[fac_a][target]
        rec_b = vwk[fac_b][target]
        self.assertEqual(rec_a['zs'], [z_shared, z_ours_a])
        self.assertEqual(rec_a['ls'], [60.0, 60.0])
        self.assertEqual(rec_b['zs'], [z_enemy_b])
        self.assertEqual(rec_b['ls'], [120.0])

        # 3) Shorter leg uses the same cached coalesced runs with zero extra A* calls.
        state['time'] = 119.0
        _, partial_a = self._run_core(p, army_a, 40.0, target)
        self.assertAlmostEqual(partial_a, 12.0 / VSUP_DAY, places=9)
        self.assertEqual(full_path_calls, [pg_a, pg_b])

        # 4) Territory count change invalidates ONLY fac_a's entry, leaving fac_b cached.
        fac_a['structures']['array'].append(Obj())
        _, cost_a2 = self._run_core(p, army_a, 120.0, target)
        _, cost_b2 = self._run_core(p, army_b, 120.0, target)
        self.assertAlmostEqual(cost_a2, expected_a, places=9)
        self.assertAlmostEqual(cost_b2, expected_b, places=9)
        self.assertEqual(full_path_calls, [pg_a, pg_b, pg_a])

        # 5) TTL expiry: after VSUP_WALK_T from fac_b's 100.0 build, fac_b recomputes while fac_a (119.0) still hits.
        state['time'] = 100.0 + VSUP_WALK_T + 1.0
        self._run_core(p, army_a, 120.0, target)
        self._run_core(p, army_b, 120.0, target)
        self.assertEqual(full_path_calls, [pg_a, pg_b, pg_a, pg_b])

        # 6) After VSUP_WALK_T from fac_a's 119.0 refresh, fac_a expires and recomputes too.
        state['time'] = 119.0 + VSUP_WALK_T + 1.0
        self._run_core(p, army_a, 120.0, target)
        self.assertEqual(full_path_calls, [pg_a, pg_b, pg_a, pg_b, pg_a])

    def test_null_zone_segments_skipped_and_flanking_runs_coalesced(self):
        p, fid = self._setup_vsup()
        pg = Obj()
        fac = Obj(pathGrid=pg)  # no `structures` field: sn falls back to -1 cleanly
        z_hostile = Obj(owner=None, cells=[Obj()])
        target = Obj(posx=90.0, posy=0.0)
        path = [Obj(x=0.0, y=0.0), Obj(x=30.0, y=0.0), Obj(x=60.0, y=0.0), Obj(x=90.0, y=0.0)]

        p.handlers[fid('PathGrid.findNearest')] = lambda pg_, q: Obj(x=0.0, y=0.0)
        p.handlers[fid('PathGrid.getFullPath')] = lambda *rest: path
        p.handlers[fid('World.getZoneAt')] = lambda wd, x, y: None if 30.0 < x < 60.0 else z_hostile

        state = Obj(time=50.0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state, world=Obj()))
        army = Obj(maxSupply=300.0, supply=200.0, owner=fac, posx=0.0, posy=0.0, cell=Obj())

        _, cost_full = self._run_core(p, army, 90.0, target)
        _, cost_part = self._run_core(p, army, 40.0, target)

        rec = p.maps[p.map_ids['vwk']][fac][target]
        self.assertEqual(rec['zs'], [z_hostile])
        self.assertEqual(rec['ls'], [60.0])
        self.assertAlmostEqual(cost_full, 18.0 / VSUP_DAY, places=9)
        self.assertAlmostEqual(cost_part, 12.0 / VSUP_DAY, places=9)


if __name__ == '__main__':
    unittest.main()
