"""Scenario options the mod tooling applies: the campaignTarget pin and resourceCaps. A malformed option is refused at
build time instead of reaching the game, and a scenario without the pin option emits no pin code."""
import json
import unittest
from pathlib import Path

from campaign_probe import Probe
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
                kind = (int, float) if name in thresholds._NUM_SWITCHES else tuple  # a number, or a list of faction kinds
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
        for bad in (['Hegemony'], ['Politicl'], 'Political', ['Political', 'Political']):
            with self.assertRaises(SystemExit):
                self.mod.check_fast_keys({'allowVictories': bad})


if __name__ == '__main__':
    unittest.main()
