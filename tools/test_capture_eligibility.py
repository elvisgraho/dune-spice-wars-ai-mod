"""Capture method and target eligibility smoke / contract tests (rules/annex/eligibility.py, §3a).

Covers:
- CastleDB contract (`TARGET_BLOCK_TRAITS` and `PEACE_BLOCK_TRAITS` against `work/data.original.cdb` when present).
- `build_pannex_gate` (vanilla `canUseAbilityOn` wrapper): `RenegadeControl`, `Devastated`, blocker removed, `HostileVillage`.
- `build_bkill_tick` (`hegfinish._scan_captures`, `VH_FREE` / `_tail` input, `_peace_ok`, military route):
  `RenegadeControl` and `Devastated` excluded from both slots and `VH_FREE`; removing the blocker restores eligibility;
  `HostileVillage` blocks the peaceful route while leaving the military route open.

Emission and contract checks only: no tuning or ranking assertions.
"""
import json
import unittest
from pathlib import Path

from campaign_probe import Obj, Probe
from test_emitted_sections_run import Arr
from rules.annex.eligibility import PEACE_BLOCK_TRAITS, TARGET_BLOCK_TRAITS
from rules.hegfinish import VH_FREE, VH_PKM, VH_VIL

WORK = Path(__file__).resolve().parent.parent / 'work'


class CaptureEligibilityDataContract(unittest.TestCase):
    def test_trait_tables_match_castle_db(self):
        cdb = WORK / 'data.original.cdb'
        if not cdb.is_file():
            self.skipTest('work/data.original.cdb not present')
        data = json.loads(cdb.read_text(encoding='utf-8'))
        rows = {r['id']: r for s in data['sheets'] if s['name'] == 'trait' for r in s['lines']}
        for tid, _chg in TARGET_BLOCK_TRAITS:
            attrs = rows[tid].get('attributes') or []
            refs = {a.get('ref') for a in attrs}
            pa_blocked = any(a.get('ref') == 'TAbility_Block' and (a.get('target') or {}).get('ability') == 'PeacefullyAnnex'
                             for a in attrs)
            self.assertIn('Untargetable', refs, tid)
            self.assertTrue(pa_blocked or 'NoCapture' in refs, tid)
        for tid, _chg in PEACE_BLOCK_TRAITS:
            attrs = rows[tid].get('attributes') or []
            refs = {a.get('ref') for a in attrs}
            pa_blocked = any(a.get('ref') == 'TAbility_Block' and (a.get('target') or {}).get('ability') == 'PeacefullyAnnex'
                             for a in attrs)
            self.assertTrue(pa_blocked, tid)
            self.assertNotIn('Untargetable', refs, tid)


class CaptureEligibilityProbe(unittest.TestCase):
    def _run_pannex_gate(self, traits):
        p = Probe.shared()
        frame = p.frames['build_pannex_gate']
        us = Obj(kind='Atreides')
        village = Obj(owner=None, traits=traits)
        by_name = {
            'ent.Faction.getVillages': lambda f: Arr([Obj() for _ in range(9)]),
            'ent.Entity.get_zone': lambda e: Obj(),
            'ent.Faction.getResource': lambda f, i: 200.0,
            'ent.Zone.getDistanceToPlayerBase': lambda z, f, n: 9,
        }
        p.setup('build_pannex_gate')
        p.logs = []
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[frame['orig'].findex.value] = lambda *a: True
        p.regs.update({0: Obj(owner=us), 1: 'PeacefullyAnnex', 2: Obj(struct=village), 3: None, 4: None})
        stop = p.run(0, {'end'})
        self.assertEqual(stop, 'end')
        return p.regs[p.frame['res']], p.logs

    def test_pannex_gate_blocks_renegade_devastated_and_hostile_then_allows_clear(self):
        for tid in ('RenegadeControl', 'Devastated', 'HostileVillage'):
            with self.subTest(trait=tid):
                res, logs = self._run_pannex_gate({tid: 1})
                self.assertFalse(res)
                self.assertTrue(any(r.get('e') == 'pagate' for r in logs))
        res, _logs = self._run_pannex_gate({})
        self.assertTrue(res)

    def _run_heg_scan(self, traits, attackable=True, eta=600.0):
        p = Probe.shared()
        frame = p.frames['build_bkill_tick']
        us = Obj(kind='Atreides', base=Obj(posx=0, posy=0, mainBase=True),
                 h=18000.0, au=300.0, inf=200.0, prod=100.0, aprod=10.0,
                 armies=Obj(array=Arr([])))
        village = Obj(__uid=42, owner=None, posx=3000, posy=0, siege=None, capture=None,
                      traits=traits, attackable=attackable, mainBase=False)
        state = Obj(time=100.0, factions=Arr([us]), villages=Arr([village]), spiceReport=None)
        p.setup('build_bkill_tick')
        p.logs = []
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[frame['cx'].global_of('$Data')] = Obj(ability=Obj(byId={'PeacefullyAnnex': Obj(id='PeacefullyAnnex')}))
        by_name = {
            'Game.isVictoryAvailable': lambda g, v: True,
            'ent.Faction.get_mainBase': lambda f: f.get('base'),
            'ent.Faction.getResource': lambda f, i: f['h'] if i == 7 else (f['au'] if i == 6 else (f['inf'] if i == 10 else 0.0)),
            'ent.Faction.getCachedResNetProd': lambda f, i: f['prod'] if i == 7 else (f['aprod'] if i == 6 else 0.0),
            'ent.Faction.getVillages': lambda f: Arr([Obj() for _ in range(9)]),
            'ent.Faction.get_hegemonyData': lambda f: None,
            'ent.Entity.get_zone': lambda e: Obj(),
            'ent.Entity.canBeAttacked': lambda e, f: e.get('attackable', True),
            'ent.Zone.getDistanceToPlayerBase': lambda z, f, n: 9,
            'logic.faction.$AbilityManager.isAbilityForFaction': lambda ab, f: f.get('kind') == 'Atreides',
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        helpers = p.frame['helpers']
        for name, fn in (('eta', lambda *a: eta), ('forecast', lambda *a: 2.0),
                         ('joint', lambda *a: 0.0), ('field', lambda *a: None)):
            if name in helpers:
                p.handlers[helpers[name]] = fn
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        stop = p.run(0, {'end'})
        self.assertEqual(stop, 'end')
        ids = p.map_ids
        return {
            'free': p.maps[ids[VH_FREE]].get(us),
            'freep': p.maps[ids[VH_FREE + 'p']].get(us),
            'vil': p.maps[ids[VH_VIL[0]]].get(us),
            'vilp': p.maps[ids[VH_VIL[0] + 'p']].get(us),
            'pkm': p.maps[ids[VH_PKM]].get(us, 0),
            'pkmp': p.maps[ids[VH_PKM + 'p']].get(us, 0),
            'logs': p.logs,
        }

    def test_hegfinish_excludes_renegade_and_devastated_from_slots_and_free(self):
        for tid in ('RenegadeControl', 'Devastated'):
            with self.subTest(trait=tid):
                out = self._run_heg_scan({tid: 1}, attackable=False)
                self.assertEqual(out['free'], 0.0)
                self.assertEqual(out['freep'], 0.0)
                self.assertIsNone(out['vil'])
                self.assertIsNone(out['vilp'])
        out_clear = self._run_heg_scan({}, attackable=True, eta=600.0)
        self.assertEqual(out_clear['free'], 1.0)
        self.assertEqual(out_clear['freep'], 1.0)
        self.assertIsNotNone(out_clear['vil'])
        self.assertIsNotNone(out_clear['vilp'])
        self.assertEqual(out_clear['pkm'] & 1, 1)
        self.assertEqual(out_clear['pkmp'] & 1, 1)

    def test_hegfinish_hostile_village_blocks_peaceful_keeps_military(self):
        out = self._run_heg_scan({'HostileVillage': 1}, attackable=True, eta=600.0)
        self.assertEqual(out['free'], 1.0)
        self.assertEqual(out['freep'], 1.0)
        self.assertIsNotNone(out['vil'])
        self.assertIsNotNone(out['vilp'])
        self.assertEqual(out['pkm'] & 1, 0)
        self.assertEqual(out['pkmp'] & 1, 0)


if __name__ == '__main__':
    unittest.main()
