"""Offline contract, data, and Probe tests for Wave 1 (Corrino 2nd Base + Opening Freeze + DPS Doctrine + Research Guard).

Covers:
1. `docs/strategy/DOCTRINE.md` (`parse_doctrine`, `fuel_styles`): all 3 Corrino styles parse cleanly,
   field 15-20% `C_Special` and >= 20% `C_Drone` in Siege, and trigger `dfuel` (`True`) for all 3 styles.
2. `tools/rules/join.py` (`build_join`): opening expansion (`structs <= 2` or neutral 1-hop Annex)
   allows `cst = 110` at `sup = 150` (`0.85 * 150 = 127.5`), while non-opening still drops it at `SD_VAN_K (0.70)`.
3. `tools/rules/deploybase.py` (`build_deploybase_res`, `build_deploybase_exec`):
   - suppresses & clears `DeployMainBase` Solari/Authority reservations while `sol < DEPLOY_RES_SOL (1200)` or living combat armies `< DEPLOY_RES_MIN_ARMIES (6)`,
   - deploys 2nd `ImpBase` when `sol >= 3100 && au >= 100`,
   - selects a forward staging village near `vtgt` when `bkv >= 2` (and falls back on null placement),
   - selects an economic expansion village far from existing `ImpBase`s when `bkv < 2`,
   - respects `vanilla_gate` / `gate_site`.
4. `tools/rules/research.py` (`_choam_live`, `_choam_cut`, `_choam_request`):
   - does not request `CHOAMManipulation` (and cuts it in vanilla scores) when shares < 10% or Solari < 2000,
   - requests it when shares >= 10% and Solari >= 2000 with a fresh `CH_PLAN`.
"""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

_ROOT = Path(__file__).resolve().parents[1]
_RULES = _ROOT / 'tools' / 'rules'
_HAS_DATA = (_ROOT / 'work' / 'data.original.cdb').is_file()
_HAS_PROBE = _HAS_DATA and (_ROOT / 'backup' / 'hlboot.dat').is_file()


def _setup_built(p, suffix):
    """Point Probe `p` at any emitted function in `p.built` matching `suffix` (even if not in `Probe.WANTED`)."""
    fid = next(i for i, (src, _, _) in p.built.items() if src.endswith(suffix))
    _, labels, _ = p.built[fid]
    fn = p.code.fn(fid)
    base = next(f for f in p.frames.values() if 'cx' in f and 'helpers' in f)
    p.frame = {'cx': base['cx'], 'helpers': base['helpers']}
    p.fb = SimpleNamespace(ops=fn.ops, regs=[r.value for r in fn.regs], labels=labels)
    p.regs = {}
    p.traps = []
    p.calls = []
    p.logs = []
    p.maps = {i: {} for i in p.map_ids.values()}
    p.wars = set()
    p.handlers = {}
    return fid, base['cx'], base['helpers']


class DeployBaseContractTests(unittest.TestCase):
    """Pure-Python AST/contract checks (run anywhere without CDB or hlboot)."""

    def test_deploybase_uses_vanilla_gate_and_gate_site(self):
        src = (_RULES / 'deploybase.py').read_text(encoding='utf-8')
        tree = ast.parse(src)
        for fn_name in ('build_deploybase_res', 'build_deploybase_exec'):
            fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == fn_name)
            calls = {n.func.id for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            self.assertIn('vanilla_gate', calls, fn_name)
            self.assertIn('gate_site', calls, fn_name)


@unittest.skipUnless(_HAS_DATA, 'requires work/data.original.cdb')
class CorrinoDoctrineTests(unittest.TestCase):
    """Data-backed checks on docs/strategy/DOCTRINE.md via parse_doctrine() and fuel_styles()."""

    def test_corrino_styles_rebalanced_and_all_trigger_dfuel(self):
        from rules.doctrine import fuel_styles, parse_doctrine

        doc = parse_doctrine()
        fuel = fuel_styles(doc)
        corrino = doc['Corrino']
        self.assertEqual(len(corrino), 3)
        for st_name, _weight, tab in corrino:
            with self.subTest(style=st_name):
                self.assertTrue(fuel[('Corrino', st_name)], f'{st_name} must trigger dfuel')
                for col_idx, col_name in ((1, 'Late'), (2, 'Siege')):
                    c_spec = tab['C_Special'][col_idx]
                    c_drone = tab['C_Drone'][col_idx]
                    c_elite = tab['C_Elite'][col_idx]
                    self.assertTrue(15 <= c_spec <= 20, f'{st_name} {col_name} C_Special={c_spec}')
                    self.assertTrue(20 <= c_drone <= 35, f'{st_name} {col_name} C_Drone={c_drone}')
                    self.assertTrue(15 <= c_elite <= 20, f'{st_name} {col_name} C_Elite={c_elite}')


@unittest.skipUnless(_HAS_PROBE, 'requires work/data.original.cdb and backup/hlboot.dat')
class CorrinoOpeningAndDeployProbeTests(unittest.TestCase):
    """Emitted-bytecode tests via Probe.shared()."""

    @classmethod
    def setUpClass(cls):
        from campaign_probe import Probe
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _run_join_step0(self, structs_n, cst, sup, target_owner=None, adj_owned=False):
        from campaign_probe import Obj

        p = self.p
        _, cx, helpers = _setup_built(p, 'join.build_join')
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)

        fac = Obj(kind='Corrino', structures=Obj(array=[Obj() for _ in range(structs_n)]))
        own_zone = Obj(_cls='ent.Zone', owner=fac)
        other_zone = Obj(_cls='ent.Zone', owner=None)
        tgt_zone = Obj(_cls='ent.Zone', owner=target_owner, neighbors=[own_zone if adj_owned else other_zone])
        tgt = Obj(_cls='ent.Structure', posx=179.0, posy=0.0, owner=target_owner, zone=tgt_zone)
        army = Obj(_cls='ent.Army', posx=0.0, posy=0.0, owner=fac, supply=float(sup), maxSupply=float(sup))
        cand = [army]

        ctrl = Obj(owner=fac, aiOrders=Obj(orders=[]))
        ai_units = Obj(controller=ctrl)
        params = Obj(
            simulatePendingArmies=False,
            enemyStructure=tgt,
            consideredUnits=cand,
            targetFaction=target_owner,
            requiredPowerBalance=1.0,
        )

        def fake_vsupd(f, a, s):
            cap = 0.70 * a['supply']
            p.maps[p.map_ids['vsq']][a] = float(cst)
            p.maps[p.map_ids['vsk']][a] = cap
            return cst <= cap

        def arr_remove(arr, item):
            if item in arr:
                arr.remove(item)
                return True
            return False

        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.handlers = {
            helpers['vsupd']: fake_vsupd,
            ids['logic.ai.AIModule.get_aiOwner']: lambda m: fac,
            ids['ent.Faction.getVillages']: lambda f: [],
            ids['ent.Structure.isSietch']: lambda s: False,
            ids['ent.Structure.isRenegadeBase']: lambda s: False,
            ids['ent.Structure.isVillage']: lambda s: True,
            ids['hl.types.ArrayObj.remove']: arr_remove,
        }
        p.regs.update({0: ai_units, 1: params})
        stop = p.run(0, {'fd_done'}, limit=40000)
        self.assertEqual(stop, 'fd_done')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return cand

    def test_join_opening_expansion_allows_cst_110_at_sup_150(self):
        # Opening expansion (<= 2 structs): cst=110 <= 0.85 * 150 = 127.5 -> kept in cand
        self.assertEqual(len(self._run_join_step0(structs_n=1, cst=110.0, sup=150.0)), 1)
        self.assertEqual(len(self._run_join_step0(structs_n=2, cst=110.0, sup=150.0)), 1)
        # Still drops an unsafe walk exceeding 0.85 * 150 = 127.5
        self.assertEqual(len(self._run_join_step0(structs_n=1, cst=135.0, sup=150.0)), 0)
        # Non-opening (> 2 structs), non-adjacent neutral: keeps strict SD_VAN_K (0.70 * 150 = 105) -> dropped
        self.assertEqual(len(self._run_join_step0(structs_n=4, cst=110.0, sup=150.0, adj_owned=False)), 0)
        # Neutral 1-hop Annex (adjacent to our zone even with > 2 structs): allowed at 0.85
        self.assertEqual(len(self._run_join_step0(structs_n=4, cst=110.0, sup=150.0, adj_owned=True)), 1)

    def test_deploybase_res_suppresses_below_2200_and_passes_above(self):
        from campaign_probe import Obj
        from rules.deploybase import DEPLOY_RES_MIN_ARMIES, DEPLOY_RES_SOL

        p = self.p
        _, cx, _ = _setup_built(p, 'deploybase.build_deploybase_res')
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)

        def _combat_armies(n):
            return Obj(array=[Obj(isMilitia=False, isDead=False, harvestComponent=None) for _ in range(n)])

        removed, reserved = [], []
        rm = Obj()
        fac = Obj(kind='Corrino', sol=float(DEPLOY_RES_SOL - 200), armies=_combat_armies(DEPLOY_RES_MIN_ARMIES))
        ctrl = Obj(owner=fac, resourceManager=rm)
        p.handlers = {
            ids['ent.Faction.getResource']: lambda f, r: f['sol'],
            ids['logic.ai.ResourceManager.removeReservedResources']: lambda m, src: (removed.append(src) or True),
            ids['logic.ai.AIController.reserveResources']: lambda *a: (reserved.append(a[2]) or []),
        }
        # (a) Below DEPLOY_RES_SOL (even with >= DEPLOY_RES_MIN_ARMIES living combat armies): suppressed
        p.regs.update({0: ctrl, 1: (3, 'DeployMainBase'), 2: 'Solari', 3: 3000.0, 4: 3, 5: 900.0, 6: False, 7: None})
        self.assertEqual(p.run(0, {'ret'}, limit=20000), 'ret')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        self.assertEqual(len(removed), 1)
        self.assertEqual(reserved, [])

        # (b) At/above DEPLOY_RES_SOL (1500.0) but living combat armies < DEPLOY_RES_MIN_ARMIES (3): suppressed
        fac['sol'] = float(DEPLOY_RES_SOL + 300)
        fac['armies'] = _combat_armies(max(0, DEPLOY_RES_MIN_ARMIES - 3))
        removed.clear()
        p.regs.update({0: ctrl, 1: (3, 'DeployMainBase'), 2: 'Solari', 3: 3000.0, 4: 3, 5: 900.0, 6: False, 7: None})
        self.assertEqual(p.run(0, {'ret'}, limit=20000), 'ret')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        self.assertEqual(len(removed), 1)
        self.assertEqual(reserved, [])

        # (c) At/above DEPLOY_RES_SOL (1500.0) AND living combat armies >= DEPLOY_RES_MIN_ARMIES (6): passes through
        fac['sol'] = float(DEPLOY_RES_SOL + 300)
        fac['armies'] = _combat_armies(DEPLOY_RES_MIN_ARMIES)
        removed.clear()
        p.regs.update({0: ctrl, 1: (3, 'DeployMainBase'), 2: 'Solari', 3: 3000.0, 4: 3, 5: 900.0, 6: False, 7: None})
        self.assertEqual(p.run(0, {'ret'}, limit=20000), 'ret')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        self.assertEqual(removed, [])
        self.assertEqual(reserved, ['Solari'])

    def _run_deploybase_exec(self, *, sol, au, villages, bkv=0, vtgt_base=None, my_bases=None, unlocked=True,
                             mb_count=1, mb_max=2, null_pt_for=()):
        from campaign_probe import Obj
        from rules import bkstate as bks
        from rules.thresholds import RES_AUTHORITY, RES_SOLARI

        p = self.p
        _, cx, _ = _setup_built(p, 'deploybase.build_deploybase_exec')
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)
        succ_idx = [c.name.resolve(p.code) for c in p.code.types[cx.t('EReason')].definition.constructs].index('Success')

        mb0 = Obj(_cls='ent.Structure', posx=0.0, posy=0.0, mainBase=True)
        bases = my_bases if my_bases is not None else [mb0]
        fac = Obj(kind='Corrino', base=bases[0], mainBases=bases, abilities=Obj())
        ctrl = Obj(owner=fac)
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=3000.0, villages=list(villages))))
        if bkv:
            p.maps[p.map_ids[bks.PLAN_LEVEL]][fac] = float(bkv)
        if vtgt_base is not None:
            foe = Obj(_cls='ent.Faction', kind='Atreides', base=vtgt_base)
            p.maps[p.map_ids[bks.V_TGT]][fac] = foe

        used, vanilla_called = [], []

        def use_ab(abm, ab_id, args, n3, n4):
            used.append((ab_id, args))
            return (succ_idx,)

        p.handlers = {
            ids['ent.Entity.hasUnlocked']: lambda e, k: unlocked,
            ids['ent.Faction.countAllMainBases']: lambda f: mb_count,
            ids['ent.Faction.get_mainBaseMax']: lambda f: mb_max,
            ids['ent.Faction.getResource']: lambda f, r: float(sol) if r == RES_SOLARI else float(au) if r == RES_AUTHORITY else 0.0,
            ids['ent.Faction.getAllMainBases']: lambda f: f['mainBases'],
            ids['ent.Structure.isReconnedFaction']: lambda s, f: s.get('reconned', True),
            ids['ent.Zone.isInteresting']: lambda z: z.get('interesting', False),
            ids['ent.Zone.hasSpice']: lambda z: z.get('spice', False),
            ids['logic.ai.AIController.getMainBaseDeployPlacement']: lambda c, s: None if s in null_pt_for else Obj(x=s['posx'] + 5.0, y=s['posy']),
            ids['logic.faction.AbilityManager.useAbilityOn']: use_ab,
            ids['logic.ai.AIController.checkMainBaseDeployment']: lambda c: vanilla_called.append(True),
        }
        p.regs.update({0: ctrl})
        stop = p.run(0, {'ret'}, limit=40000)
        self.assertEqual(stop, 'ret')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return used, vanilla_called, p.logs

    def test_deploybase_deploys_forward_near_vtgt_when_bkv_ge_2(self):
        from campaign_probe import Obj

        vtgt_mb = Obj(_cls='ent.Structure', posx=1000.0, posy=0.0, mainBase=True)
        z_plain = Obj(_cls='ent.Zone', interesting=False, spice=False)
        z_spice = Obj(_cls='ent.Zone', interesting=False, spice=True)
        z_spec = Obj(_cls='ent.Zone', interesting=True, spice=False)
        v_too_close = Obj(_cls='ent.Structure', posx=900.0, posy=0.0, owner=None, zone=z_plain)   # d=100 (< 180)
        v_spice = Obj(_cls='ent.Structure', posx=800.0, posy=0.0, owner=None, zone=z_spice)       # excluded: spice
        v_spec = Obj(_cls='ent.Structure', posx=790.0, posy=0.0, owner=None, zone=z_spec)         # excluded: special
        v_fwd_best = Obj(_cls='ent.Structure', posx=760.0, posy=0.0, owner=None, zone=z_plain)    # d=240 (in 180..450)
        v_fwd_far = Obj(_cls='ent.Structure', posx=600.0, posy=0.0, owner=None, zone=z_plain)     # d=400 (in 180..450)
        v_home = Obj(_cls='ent.Structure', posx=200.0, posy=0.0, owner=None, zone=z_plain)        # d=800

        used, vanilla, logs = self._run_deploybase_exec(
            sol=3100, au=100,
            villages=[v_too_close, v_spice, v_spec, v_fwd_best, v_fwd_far, v_home],
            bkv=2, vtgt_base=vtgt_mb,
        )
        self.assertEqual(len(used), 1)
        self.assertEqual(used[0][0], 'DeployMainBase')
        self.assertIs(used[0][1]['struct'], v_fwd_best)
        self.assertEqual(vanilla, [])
        self.assertTrue(any(e.get('e') == 'depbase' and e.get('fwd') == 1 for e in logs))

        # Placement returns null on v_fwd_best -> falls back to next forward staging candidate v_fwd_far
        used2, _, _ = self._run_deploybase_exec(
            sol=3200, au=120,
            villages=[v_too_close, v_fwd_best, v_fwd_far, v_home],
            bkv=2, vtgt_base=vtgt_mb, null_pt_for=(v_fwd_best,),
        )
        self.assertEqual(len(used2), 1)
        self.assertIs(used2[0][1]['struct'], v_fwd_far)

        # Below sol=3100 -> does not deploy via our wrapper
        used3, _, _ = self._run_deploybase_exec(
            sol=2900, au=100,
            villages=[v_fwd_best], bkv=2, vtgt_base=vtgt_mb,
        )
        self.assertEqual(used3, [])

    def test_deploybase_economic_mode_picks_village_far_from_existing_bases(self):
        from campaign_probe import Obj

        z_plain = Obj(_cls='ent.Zone', interesting=False, spice=False)
        v_near = Obj(_cls='ent.Structure', posx=150.0, posy=0.0, owner=None, zone=z_plain)
        v_far = Obj(_cls='ent.Structure', posx=750.0, posy=0.0, owner=None, zone=z_plain)
        used, _, logs = self._run_deploybase_exec(sol=3150, au=110, villages=[v_near, v_far], bkv=0)
        self.assertEqual(len(used), 1)
        self.assertIs(used[0][1]['struct'], v_far)
        self.assertTrue(any(e.get('e') == 'depbase' and e.get('fwd') == 0 for e in logs))

    def test_research_choam_guard_blocks_low_shares_or_low_solari(self):
        from campaign_probe import Obj
        from rules.thresholds import CH_PLAN, RES_SOLARI

        for shares, sol, want_req in ((0.04, 3000.0, False), (0.12, 1500.0, False), (0.12, 2500.0, True)):
            with self.subTest(shares=shares, sol=sol):
                p = self.p
                p.setup('build_research_steer')
                p.maps = {i: {} for i in p.map_ids.values()}
                p.logs = []
                ids = {}
                for i, n in p.names.items():
                    ids.setdefault(n, i)
                fac = Obj(kind='Corrino')
                mkt = Obj()
                st = Obj(time=100.0, choamMarket=mkt)
                scores = Obj({'GridexPlane': 10.0, 'CHOAMManipulation': 10.0, 'SupportStructures': 5.0})
                p.handlers = {
                    p.frame['hs'].findex.value: lambda *a: scores,
                    ids['haxe.ds.StringMap.get']: lambda m, k: m.get(k),
                    ids['haxe.ds.StringMap.set']: lambda m, k, v: m.__setitem__(k, v),
                    ids['ent.Faction.get_developments']: lambda f: Obj(),
                    ids['logic.faction.Developments.getDevelopmentDuration']: lambda d, k: 8.0,
                    ids['logic.faction.Developments.getDevProgress']: lambda d, k: 0.0,
                    ids['ent.Faction.getCachedResNetProd']: lambda f, i: 10.0,
                    ids['logic.state.ChoamMarket.getFactionSharesRatio']: lambda m, f: shares,
                    ids['ent.Faction.getResource']: lambda f, i: sol if i == RES_SOLARI else 0.0,
                }
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=st))
                p.maps[p.map_ids[CH_PLAN]][fac] = 95.0
                p.regs.update({0: [], 1: fac, 2: None, 3: None})
                self.assertEqual(p.run(0, {'end'}), 'end')
                if want_req:
                    self.assertEqual(p.maps[p.map_ids['rrt_choam']].get(fac), 100.0)
                    self.assertGreater(scores['CHOAMManipulation'], 0.0)
                else:
                    self.assertNotIn(fac, p.maps[p.map_ids['rrt_choam']])
                    self.assertLess(scores['CHOAMManipulation'], 0.0)


if __name__ == '__main__':
    unittest.main()
