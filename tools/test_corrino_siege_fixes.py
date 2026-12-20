"""Offline contract and Probe tests for the 4 data-driven Corrino / base-kill siege fixes.

Covers:
1. `rules/doctrine.py` (`parse_armory`): `/` alternatives prefer `(else)` or the fallback branch instead of
   matching `SmallFormation` via substring on `ARMORY-OPS.md`.
2. `rules/opsbrain/loadouts.py` (`WANTS`): Corrino, Ecaz, and Vernius include `MGearSabotage`.
3. `rules/opsbrain/designate.py` (`kit_preparer`): skips `VANILLA_FACTIONS` via `vanilla_gate` after `areAtWar`.
4. `rules/focus.py` (`struct_amp_units`, `build_focus`): data-derives structure-amplifying units (`{'C_Special'}`)
   and keeps them locked on the Main Base (`mocc` + `fgm`) during base-kill attacks (`order is None`).
"""
import ast
from pathlib import Path
import unittest

_ROOT = Path(__file__).resolve().parents[1]
_RULES = _ROOT / 'tools' / 'rules'
_HAS_DATA = (_ROOT / 'work' / 'data.original.cdb').is_file()
_HAS_PROBE = _HAS_DATA and (_ROOT / 'backup' / 'hlboot.dat').is_file()


def _parse(relpath):
    src = (_RULES / relpath).read_text(encoding='utf-8')
    return src, ast.parse(src)


def _find_func(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f'function {name} not found')


def _call_lines(node, match_fn):
    return sorted(n.lineno for n in ast.walk(node) if isinstance(n, ast.Call) and match_fn(n))


class CorrinoSiegeContractTests(unittest.TestCase):
    """Pure-Python AST/contract checks (run anywhere without CDB or hlboot)."""

    def test_kit_preparer_skips_vanilla_factions_after_are_at_war(self):
        _src, tree = _parse('opsbrain/designate.py')
        kp = _find_func(tree, 'kit_preparer')
        war_lines = _call_lines(
            kp,
            lambda c: any(isinstance(a, ast.Constant) and a.value == 'logic.state.State.areAtWar' for a in c.args),
        )
        vg_lines = _call_lines(
            kp,
            lambda c: isinstance(c.func, ast.Name) and c.func.id == 'vanilla_gate',
        )
        self.assertGreaterEqual(len(war_lines), 2, 'kit_preparer must check areAtWar for fac and each candidate f')
        self.assertEqual(len(vg_lines), 1)
        self.assertGreater(vg_lines[0], war_lines[-1])

    def test_focus_locks_struct_amp_units_in_campaign_group(self):
        src, tree = _parse('focus.py')
        bf = _find_func(tree, 'build_focus')
        sa_lines = _call_lines(
            bf,
            lambda c: isinstance(c.func, ast.Name) and c.func.id == 'struct_amp_units',
        )
        self.assertGreaterEqual(len(sa_lines), 1)
        self.assertIn("Unit_FightTarget_OnDamage_ApplyTTrait", src)
        self.assertIn("Entity_DamageReceived_ARatio", src)


@unittest.skipUnless(_HAS_DATA, 'requires work/data.original.cdb')
class CorrinoSiegeDataTests(unittest.TestCase):
    """Data-derived checks against work/data.original.cdb."""

    def test_parse_armory_corrino_field_and_siege(self):
        from rules.doctrine import parse_armory

        arm = parse_armory()
        corrino = arm['Corrino']
        self.assertEqual(corrino['C_Trooper']['Field'], ['LiveReformation', 'SupportingTactics'])
        self.assertEqual(corrino['C_Soldier']['Field'], ['LiveReformation', 'SupportingTactics'])
        self.assertNotIn('SmallFormation', corrino['C_Trooper']['Field'])
        self.assertNotIn('SmallFormation', corrino['C_Soldier']['Field'])
        self.assertEqual(corrino['C_Special']['Siege'], ['ExoticCompounds', 'TerrifyingMask'])

    def test_wants_include_gear_sabotage_for_corrino_ecaz_vernius(self):
        from rules.opsbrain.loadouts import WANTS

        for fac in ('Corrino', 'Ecaz', 'Vernius'):
            with self.subTest(faction=fac):
                self.assertIn(('MGearSabotage', None), WANTS[fac])

    def test_struct_amp_units_resolves_to_incinerator(self):
        from rules.focus import struct_amp_units

        self.assertEqual(struct_amp_units(), {'C_Special'})


@unittest.skipUnless(_HAS_PROBE, 'requires work/data.original.cdb and backup/hlboot.dat')
class CorrinoFocusProbeTests(unittest.TestCase):
    """Emitted-bytecode contract tests via Probe.shared()."""

    @classmethod
    def setUpClass(cls):
        from campaign_probe import Probe
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _run_campaign_focus(self, my_units, enemies):
        from campaign_probe import Obj
        from rules import bkstate as bks

        p = self.p.setup('build_focus')
        frame = p.frame
        fid = {n: i for i, n in p.names.items()}
        fac = Obj(kind='Corrino', armies=Obj(array=list(my_units)))
        foe = Obj(kind='Atreides')
        cbase = Obj(_cls='ent.Structure', posx=0.0, posy=0.0, life=10000.0, armor=0.0, owner=foe, mainBase=True)
        foe['base'] = cbase
        foe['mainBase'] = cbase
        foe['mainBases'] = [cbase]
        for u in my_units:
            u['owner'] = fac
        for e in enemies:
            e['owner'] = foe

        now, go_t, strike_t = 100.0, 90.0, 95.0
        p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=[]))), 1: 2.0})
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now, armies=list(my_units) + list(enemies))))
        p.wars = {frozenset((fac, foe))}
        p.maps[p.map_ids['bkv']][fac] = 2
        p.maps[p.map_ids[bks.V_TGT]][fac] = foe
        p.maps[p.map_ids[bks.CAMP_BASE]][fac] = cbase
        p.maps[p.map_ids[bks.PHASE]][cbase] = 2
        p.maps[p.map_ids[bks.GO]][cbase] = go_t
        p.maps[p.map_ids[bks.STRIKE]][cbase] = strike_t
        for u in my_units:
            p.maps[p.map_ids[bks.CLAIMED]][u] = now - 1.0
            p.maps[p.map_ids[bks.MARCH_GO]][u] = go_t
            p.maps[p.map_ids[bks.MARCH_BASE]][u] = cbase

        p.logs = []
        p.calls = []
        da = frame['cx'].fn('ent.Entity.doAction')
        da_ret = p.code.types[p.code.types[da.type.value].definition.ret.value].definition
        ok_idx = [c.name.resolve(p.code) for c in da_ret.constructs].index('Success')
        p.handlers = {
            frame['helpers']['wormonly']: lambda a: False,
            frame['helpers']['leave']: lambda a, e, d: 0,
            fid['ent.Entity.get_armor']: lambda e: e.get('armor', 0.0),
            fid['ent.Entity.get_attackRange']: lambda e: e.get('attackRange', 10.0),
            fid['ent.Entity.canBeAttacked']: lambda e, f: e.get('attackable', True),
            fid['ent.Entity.canFightWith']: lambda a, e, ref: True,
            fid['ent.Entity.getFightingTarget']: lambda a: a.get('fightingTarget'),
            fid['ent.Entity.doAction']: lambda *a: (ok_idx,),
            fid['ent.Structure.get_isActiveMainBase']: lambda s: bool(s.get('mainBase', False)),
            fid['ent.Unit.hasSafeRegen']: lambda a: a.get('safeRegen', True),
            fid['$HCombatStats.unitCombatStats']: lambda a: a.get('stats', Obj(op=50.0)),
            fid['$HCombatStats.structureCombatStats']: lambda s: [],
            fid['$HPowerScore.offensivePotential']: lambda st, arm: st.get('op', 50.0),
        }
        stop = p.run(0, {'end'}, limit=80000)
        self.assertEqual(stop, 'end')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return p.maps[p.map_ids['fgt']], p.maps[p.map_ids['fgm']]

    def test_incinerator_stays_locked_on_main_base_while_non_amplifier_detaches(self):
        from campaign_probe import Obj

        incin = Obj(_cls='ent.Army', kind='C_Special', posx=30.0, posy=0.0, life=1000.0, stats=Obj(op=100.0))
        trooper = Obj(_cls='ent.Army', kind='C_Trooper', posx=35.0, posy=0.0, life=1000.0, stats=Obj(op=100.0))
        defender = Obj(_cls='ent.Army', kind='A_Trooper', posx=25.0, posy=0.0, life=400.0, attackRange=20.0, stats=Obj(op=80.0))

        fgt, fgm = self._run_campaign_focus([incin, trooper], [defender])
        self.assertNotIn(incin, fgt)
        self.assertIn(incin, fgm)
        self.assertIs(fgt.get(trooper), defender)

    def test_sole_incinerator_stays_held_on_main_base(self):
        from campaign_probe import Obj

        incin = Obj(_cls='ent.Army', kind='C_Special', posx=30.0, posy=0.0, life=1000.0, stats=Obj(op=100.0))
        defender = Obj(_cls='ent.Army', kind='A_Trooper', posx=25.0, posy=0.0, life=400.0, attackRange=20.0, stats=Obj(op=80.0))

        fgt, fgm = self._run_campaign_focus([incin], [defender])
        self.assertNotIn(incin, fgt)
        self.assertIn(incin, fgm)


if __name__ == '__main__':
    unittest.main()
