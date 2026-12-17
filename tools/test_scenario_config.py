"""Scenario options the mod tooling applies: the campaignTarget pin and resourceCaps. A malformed option is refused at
build time instead of reaching the game, and a scenario without the pin option emits no pin code."""
import json
import unittest
from pathlib import Path

from campaign_probe import Obj, Probe
from rules.bkcamp.muster import parse_campaign_target

SCENARIOS = Path(__file__).resolve().parents[1] / 'testbed' / 'scenarios'


class CampaignTargetConfigTests(unittest.TestCase):
    def test_the_lardah_scenario_pin_parses(self):
        raw = json.loads((SCENARIOS / 'lardah.json').read_text(encoding='utf-8'))['campaignTarget']
        self.assertTrue(parse_campaign_target(raw))

    def test_malformed_pins_are_refused(self):
        for raw in ({}, [], {'Harkonnen': ''}, {'Harkonnen': 3}, {'': 'Lardah'}, 'Lardah'):
            with self.assertRaises(ValueError, msg=raw):
                parse_campaign_target(raw)

    def test_without_the_option_no_pin_code_is_emitted(self):
        labels = Probe.shared().frames['_emit_muster']['fb'].labels
        self.assertFalse([n for n in labels if n.startswith(('ffpn', 'ffpa', 'ffl_pin', 'ffl_np', 'ff_pl', 'ff_px'))])


class ResourceCapsTests(unittest.TestCase):
    """The game clamps a start stock to the resource's cap; `resourceCaps` lifts it for a scenario."""

    @classmethod
    def setUpClass(cls):
        import mod
        cls.mod = mod
        cls.raw = (Path(__file__).resolve().parents[1] / 'work' / 'data.original.cdb').read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.raw = cls.mod = None

    def test_the_cap_covers_the_scenarios_start_stock(self):
        db = self.mod.Db(self.raw)
        self.mod.apply_scenario(db, self.mod.load_scenario('lardah'))
        start = next(e['qty'] for e in db.row('faction', 'Harkonnen')['startResources']
                     if e['res'] == 'Authority' and not e.get('gameMode'))
        self.assertGreaterEqual(db.row('resource', 'Authority')['stats'][0]['baseStock'], start)

    def test_every_capped_scenario_resource_ends_with_its_cap_in_the_patched_data(self):
        """Authority takes the same path as Influence (`DataCache.getMaxResStock` reads `stats[0].baseStock`, no
        per-resource special case), so the cap row of each `resourceCaps` key must hold the scenario's value."""
        for name in ('lardah', 'govlead', 'govhold', 'diplocase'):
            sc = self.mod.load_scenario(name)
            db = self.mod.Db(self.raw)
            self.mod.apply_scenario(db, sc)
            for res, cap in sc['resourceCaps'].items():
                with self.subTest(scenario=name, resource=res):
                    self.assertEqual(db.row('resource', res)['stats'][0]['baseStock'], cap)
                    self.assertGreaterEqual(cap, sc['startResources'].get(res, 0))

    def test_an_unknown_cap_resource_is_refused(self):
        db = self.mod.Db(self.raw)
        sc = self.mod.load_scenario('lardah')
        sc['resourceCaps'] = {'Nope': 5}
        with self.assertRaises(SystemExit):
            self.mod.apply_scenario(db, sc)


class GrantDevelopmentsTests(unittest.TestCase):
    """`grantDevelopments` lays a development's attributes on the faction's own trait."""

    @classmethod
    def setUpClass(cls):
        import mod
        cls.mod = mod
        cls.raw = (Path(__file__).resolve().parents[1] / 'work' / 'data.original.cdb').read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.raw = cls.mod = None

    def _scenario(self, grants):
        sc = self.mod.load_scenario('raze')
        sc['grantDevelopments'] = grants
        return sc

    def test_the_bonus_lands_on_the_faction_trait_only(self):
        db = self.mod.Db(self.raw)
        before = {f: len(db.row('trait', f)['attributes']) for f in ('Fremen', 'Harkonnen')}
        self.mod.apply_scenario(db, self._scenario({'Fremen': ['SupportStructures']}))
        refs = [a['ref'] for a in db.row('trait', 'Fremen')['attributes'][before['Fremen']:]]
        self.assertIn('Unit_DamageVsMainBases_ARatio', refs)
        self.assertEqual(len(db.row('trait', 'Harkonnen')['attributes']), before['Harkonnen'])

    def test_without_the_key_the_traits_are_unchanged(self):
        base, granted = self.mod.Db(self.raw), self.mod.Db(self.raw)
        plain = self.mod.load_scenario('raze')
        plain.pop('grantDevelopments', None)
        self.mod.apply_scenario(base, plain)
        self.mod.apply_scenario(granted, self._scenario({}))
        self.assertEqual(base.row('trait', 'Fremen'), granted.row('trait', 'Fremen'))

    def test_unknown_faction_or_development_is_refused(self):
        for grants in ({'Nope': ['SupportStructures']}, {'Fremen': ['Nope']}):
            with self.assertRaises(SystemExit, msg=grants):
                self.mod.apply_scenario(self.mod.Db(self.raw), self._scenario(grants))


class SwitchesTests(unittest.TestCase):
    """A scenario's `switches` (config values such as VANILLA_FACTIONS, no behavior bools) reach the build through
    AIMOD_SWITCHES (rules/thresholds.py); a typo must stop the build, not silently test the defaults."""

    def test_every_scenario_names_config_values(self):
        from rules import thresholds
        for path in SCENARIOS.glob('*.json'):
            for name in json.loads(path.read_text(encoding='utf-8')).get('switches', {}):
                kind = (int, float) if name in thresholds._NUM_SWITCHES else bool if name in thresholds._FLAG_SWITCHES else tuple  # a number, a flag, or a list of faction kinds
                self.assertIsInstance(getattr(thresholds, name, None), kind, f'{path.name}: {name}')

    def test_the_override_applies_and_refuses_unknown_names(self):
        import os
        import subprocess
        import sys
        tools = Path(__file__).resolve().parent

        def run(switches):
            return subprocess.run([sys.executable, '-c', 'import rules.thresholds as t; print(t.VANILLA_FACTIONS)'], cwd=tools,
                                  env=dict(os.environ, AIMOD_SWITCHES=json.dumps(switches)), capture_output=True, text=True)
        self.assertEqual(run({'VANILLA_FACTIONS': ['Atreides']}).stdout.strip(), "('Atreides',)")
        self.assertNotEqual(run({'VANILLA_FACTION': ['Atreides']}).returncode, 0)
        self.assertNotEqual(run({'KILL_DAYS_DIV': 0}).returncode, 0)   # a number >= 1 only
        kd = [sys.executable, '-c', 'import rules.victory as v; print(v.VP_FULL_D, v.VP_ASM_D)']   # the lever divides both kill-day parts
        full1, asm1 = map(float, subprocess.run(kd, cwd=tools, env=dict(os.environ, AIMOD_SWITCHES='{}'),
                                                capture_output=True, text=True).stdout.split())
        full2, asm2 = map(float, subprocess.run(kd, cwd=tools, env=dict(os.environ, AIMOD_SWITCHES='{"KILL_DAYS_DIV": 10}'),
                                                capture_output=True, text=True).stdout.split())
        self.assertAlmostEqual(full1 / full2, 10)
        self.assertAlmostEqual(asm1 / asm2, 10)
        self.assertEqual(asm1, 11)                                     # the default build is unchanged
        flag = [sys.executable, '-c', 'import rules.thresholds as t; print(t.LOG_OFF)']
        self.assertEqual(subprocess.run(flag, cwd=tools, env=dict(os.environ, AIMOD_SWITCHES='{"LOG_OFF": true}'),
                                        capture_output=True, text=True).stdout.strip(), 'True')
        self.assertNotEqual(run({'LOG_OFF': 1}).returncode, 0)         # true / false only


class AllowVictoriesTests(unittest.TestCase):
    """`allowVictories` leaves the named victories unblocked in the scenario's build (boot patch `allow-victory-<name>`)."""

    @classmethod
    def setUpClass(cls):
        import mod
        cls.mod = mod

    @classmethod
    def tearDownClass(cls):
        cls.mod = None

    def test_names_become_patch_ids(self):
        sc = {'allowVictories': ['Political']}
        self.mod.check_fast_keys(dict(sc, speed=4))
        self.assertEqual(self.mod.testbed_patch_ids(sc), self.mod.TESTBED_BOOT_PATCHES + ['allow-victory-Political'])
        self.assertEqual(self.mod.testbed_patch_ids({}), self.mod.TESTBED_BOOT_PATCHES)

    def test_unknown_or_malformed_names_are_refused(self):
        for bad in (['Hegemon'], ['Politicl'], 'Political', ['Political', 'Political']):
            with self.assertRaises(SystemExit):
                self.mod.check_fast_keys({'allowVictories': bad})
        self.mod.check_fast_keys({'allowVictories': ['Hegemony']})

    def test_every_shipped_scenario_passes_the_key_check(self):
        for path in SCENARIOS.glob('*.json'):
            sc = json.loads(path.read_text(encoding='utf-8'))
            self.mod.check_fast_keys(dict(speed=4, **{k: v for k, v in sc.items() if k == 'allowVictories'}))


class RoleplayConfigTests(unittest.TestCase):
    """`roleplay` (rules/roleplay.py): the policy is admitted or refused as one unit before any build."""
    FACTIONS = ['Atreides', 'Harkonnen', 'Smugglers', 'Fremen']
    RULE = {'kind': 'forbidDeclaration', 'faction': 'Fremen'}

    def parse(self, raw, **kw):
        from rules.roleplay import parse_roleplay
        return parse_roleplay(raw, kw.pop('factions', self.FACTIONS), **kw)

    def test_the_shipped_scenario_is_admitted(self):
        import mod
        sc = mod.load_scenario('roleplay')
        mod.check_roleplay(sc)  # SystemExit when refused
        rules = self.parse(sc['roleplay'], factions=sc['factions'], human=sc['factions'][sc['humanSlot']],
                           macros=[c for cmds in sc['macros'].values() for c in cmds])
        self.assertEqual({(a, v) for a, v, _, _ in rules}, {('Atreides', 'Fremen'), ('Fremen', 'Atreides')})

    def test_rules_carry_victim_until_and_index(self):
        raw = {'Atreides': [self.RULE, {'kind': 'forbidDeclaration', 'faction': 'Harkonnen', 'untilGameS': 2400}]}
        self.assertEqual(self.parse(raw), (('Atreides', 'Fremen', None, 0), ('Atreides', 'Harkonnen', 2400, 1)))

    def test_no_policy_is_empty(self):
        self.assertEqual(self.parse(None), ())
        self.assertEqual(self.parse({}), ())

    def test_each_refusal_refuses_the_whole_policy(self):
        ok = {'Fremen': [{'kind': 'forbidDeclaration', 'faction': 'Atreides'}]}
        cases = {
            'unknown actor': {'Nope': [self.RULE]},
            'actor not in the match': {'Ecaz': [self.RULE]},
            'unknown victim': {'Atreides': [{'kind': 'forbidDeclaration', 'faction': 'Nope'}]},
            'victim not in the match': {'Atreides': [{'kind': 'forbidDeclaration', 'faction': 'Ecaz'}]},
            'self ban': {'Fremen': [self.RULE]},
            'duplicate pair': {'Atreides': [self.RULE, dict(self.RULE, untilGameS=100)]},
            'unsupported kind': {'Atreides': [{'kind': 'forbidTrade', 'faction': 'Fremen'}]},
            'missing kind': {'Atreides': [{'faction': 'Fremen'}]},
            'extra key': {'Atreides': [dict(self.RULE, why='x')]},
            'until zero': {'Atreides': [dict(self.RULE, untilGameS=0)]},
            'until negative': {'Atreides': [dict(self.RULE, untilGameS=-5)]},
            'until bool': {'Atreides': [dict(self.RULE, untilGameS=True)]},
            'until string': {'Atreides': [dict(self.RULE, untilGameS='2400')]},
            'until nan': {'Atreides': [dict(self.RULE, untilGameS=float('nan'))]},
            'until inf': {'Atreides': [dict(self.RULE, untilGameS=float('inf'))]},
            'five rules': {'Atreides': [dict(self.RULE, faction=f) for f in self.FACTIONS[1:]] * 2},
            'rule not an object': {'Atreides': ['Fremen']},
            'empty rule list': {'Atreides': []},
            'not a dict': [self.RULE],
        }
        for name, raw in cases.items():
            with self.assertRaises(ValueError, msg=name):
                self.parse(raw)
            with self.assertRaises(ValueError, msg=name + ' beside a good rule'):
                self.parse(dict(ok, **raw) if isinstance(raw, dict) else raw)

    def test_more_than_four_rules_per_faction(self):
        five = {'Atreides': [{'kind': 'forbidDeclaration', 'faction': f} for f in
                             ('Harkonnen', 'Smugglers', 'Fremen', 'Ecaz', 'Vernius')]}
        with self.assertRaises(ValueError):
            self.parse(five, factions=self.FACTIONS + ['Ecaz', 'Vernius'])

    def test_a_vanilla_actor_is_refused_but_a_vanilla_victim_is_fine(self):
        with self.assertRaises(ValueError):
            self.parse({'Atreides': [self.RULE]}, vanilla=('Atreides',))
        self.assertTrue(self.parse({'Atreides': [self.RULE]}, vanilla=('Fremen',)))

    def test_the_human_actor_needs_ai_true(self):
        raw = {'Atreides': [self.RULE]}
        with self.assertRaises(ValueError):
            self.parse(raw, human='Atreides', macros=['speed 4'])
        self.assertTrue(self.parse(raw, human='Atreides', macros=['speed 4', 'ai true']))
        self.assertTrue(self.parse(raw, human='Harkonnen', macros=[]))

    def test_admission_exits_with_the_scenario_error(self):
        import mod
        sc = mod.load_scenario('roleplay')
        sc['roleplay'] = {'Atreides': [{'kind': 'forbidDeclaration', 'faction': 'Atreides'}]}
        with self.assertRaises(SystemExit) as e:
            mod.check_roleplay(sc)
        self.assertIn('scenario roleplay', str(e.exception))

    def test_without_the_key_the_table_is_always_false(self):
        p = Probe.shared().setup('build_roleplay_ban')  # the default build: no scenario rules, an empty table
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=10.0)))
        for victim in (Obj(kind='Fremen'), None):
            p.regs[0], p.regs[1] = Obj(kind='Atreides'), victim
            self.assertEqual(p.run(0, {'end'}), 'end')
            self.assertFalse(p.regs[p.frame['res']])


if __name__ == '__main__':
    unittest.main()
