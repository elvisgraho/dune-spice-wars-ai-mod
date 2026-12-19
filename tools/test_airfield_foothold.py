"""Airfield spacing vs active base-kill campaign staging foothold (rules/build.py `build_airfield`, `_af_camp_stage_clear`):
ordinary villages within AF_SPACING of an existing Airfield stay vetoed (`afveto` `spaced`), while a faction's
forwardmost owned staging foothold for an active level-2 base-kill campaign is exempted (and boosted when remote)
unless an existing Airfield already sits at least as close to the target base or within AF_CAMP_DROP_R of it."""
import math
import unittest

from campaign_probe import Obj, Probe
from rules import bkstate as bks


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


class AirfieldFootholdTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def _run(self, target_spec, struct_specs, *, kind='Airfield', level=None, score=2.0):
        """Run `build_airfield` on a fresh world built from (x, y, kinds, own_land, hops) specs.
        `target_spec` is an index into `struct_specs`. Returns (res, logs) after asserting no trap fired."""
        p = self.p.setup('build_airfield')
        cx = p.frame['cx']
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs = []
        fac = Obj(kind='Harkonnen')
        enemy = Obj(kind='Atreides')
        carthag = Obj(posx=1555.0, posy=1122.0, mainBase=True, zone=Obj(owner=fac, hops=0), upgrades=Obj(kinds=()))
        arrakeen = Obj(posx=520.0, posy=887.0, mainBase=True, zone=Obj(owner=enemy), upgrades=Obj(kinds=()))
        fac['mainBases'] = [carthag]
        enemy['mainBases'] = [arrakeen]
        enemy['base'] = arrakeen
        structs = []
        for x, y, kinds, own_land, hops in struct_specs:
            owner = fac if own_land else enemy
            structs.append(Obj(posx=x, posy=y, zone=Obj(owner=owner, hops=hops), upgrades=Obj(kinds=kinds)))
        target = structs[target_spec]
        fac['structures'] = Arr([carthag] + structs)
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=5372.0, factions=Arr([fac, enemy]))))
        if level is not None:
            p.maps[p.map_ids[bks.PLAN_LEVEL]] = {fac: level}
            p.maps[p.map_ids[bks.V_TGT]] = {fac: enemy}
            p.maps[p.map_ids[bks.CAMP_BASE]] = {fac: arrakeen}
        ca = cx.fn('logic.Upgrades.checkAddUpgrade')
        cret = cx.code.types[ca.type.value].definition.ret.value
        rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[cret].definition.constructs]
        ok_idx = rnames.index('Success')
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)
        p.handlers = {
            p.frame['inner']: lambda *a: score,
            ids['ent.Zone.getDistanceToPlayerBase']: lambda z, f, *a: z.get('hops', 3),
            ids['logic.Upgrades.getKind']: lambda up, k, *a: Obj(uid=1) if k in up.get('kinds', ()) else None,
            ids['logic.Upgrades.checkAddUpgrade']: lambda up, k, *a: ok_idx,
        }
        p.regs.update({0: Obj(s=target, k=kind), 1: fac, 2: None, 3: None})
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertEqual([r for r in p.logs if r.get('e') == 'trap'], [])
        return p.regs[p.frame['res']], list(p.logs)

    def test_ordinary_spacing_veto_still_fires_without_level2_campaign(self):
        # Eshsud (1327, 852) has an Airfield 216 from Tuoin (1175, 1006).
        specs = [(1327.0, 852.0, ('Airfield',), True, 3), (1175.0, 1006.0, (), True, 3)]
        for level in (None, 0, 1):
            with self.subTest(level=level):
                res, logs = self._run(1, specs, level=level, score=2.0)
                self.assertTrue(math.isnan(res))
                vetos = [r for r in logs if r.get('e') == 'afveto']
                self.assertEqual(len(vetos), 1)
                self.assertEqual(vetos[0].get('why'), 'spaced')

    def test_campaign_staging_foothold_exempted_and_boosted_over_rear_airfield(self):
        # Live match 20261219-171421 geometry: Eshsud (808 from Arrakeen) has an Airfield 216 from Tuoin (666 from Arrakeen).
        specs = [(1327.0, 852.0, ('Airfield',), True, 3), (1175.0, 1006.0, (), True, 3)]
        res, logs = self._run(1, specs, level=2, score=2.0)
        self.assertFalse(math.isnan(res))
        self.assertGreater(res, 2.0)
        self.assertEqual([r for r in logs if r.get('e') == 'afveto'], [])
        self.assertEqual(len([r for r in logs if r.get('e') == 'afield']), 1)
        # MissileBattery on the same staging foothold defers until the Airfield goes up
        res_bat, _ = self._run(1, specs, kind='MissileBattery', level=2, score=5.0)
        self.assertTrue(math.isnan(res_bat))

    def test_non_staging_rear_village_stays_vetoed_during_campaign(self):
        specs = [
            (1327.0, 852.0, ('Airfield',), True, 3),   # Eshsud
            (1175.0, 1006.0, (), True, 3),             # Tuoin (staging foothold, 666 from Arrakeen)
            (1347.0, 945.0, (), True, 2),              # Aeg-Al'sud (rear village, 829 from Arrakeen)
        ]
        res, logs = self._run(2, specs, level=2, score=2.0)
        self.assertTrue(math.isnan(res))
        vetos = [r for r in logs if r.get('e') == 'afveto']
        self.assertEqual(len(vetos), 1)
        self.assertEqual(vetos[0].get('why'), 'spaced')

    def test_existing_airfield_within_drop_range_still_vetoes_staging_village(self):
        # Existing Airfield ~57 units from Tuoin (<= AF_CAMP_DROP_R 80) already covers Tuoin.
        specs = [(1230.0, 1020.0, ('Airfield',), True, 3), (1175.0, 1006.0, (), True, 3)]
        res, logs = self._run(1, specs, level=2, score=2.0)
        self.assertTrue(math.isnan(res))
        vetos = [r for r in logs if r.get('e') == 'afveto']
        self.assertEqual(len(vetos), 1)
        self.assertEqual(vetos[0].get('why'), 'spaced')

    def test_enemy_land_structure_closer_to_target_does_not_block_own_staging_foothold(self):
        # e.g. Smugglers UWHeadquarters in enemy territory closer to Arrakeen does not disqualify own staging village.
        specs = [
            (1327.0, 852.0, ('Airfield',), True, 3),   # Eshsud
            (1175.0, 1006.0, (), True, 3),             # Tuoin
            (700.0, 900.0, (), False, 4),              # enemy-land structure (not owned zone)
        ]
        res, logs = self._run(1, specs, level=2, score=2.0)
        self.assertFalse(math.isnan(res))
        self.assertGreater(res, 2.0)
        self.assertEqual([r for r in logs if r.get('e') == 'afveto'], [])


if __name__ == '__main__':
    unittest.main()
