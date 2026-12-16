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
        self.mod.apply_scenario(base, self.mod.load_scenario('raze'))
        self.mod.apply_scenario(granted, self._scenario({}))
        self.assertEqual(base.row('trait', 'Fremen'), granted.row('trait', 'Fremen'))

    def test_unknown_faction_or_development_is_refused(self):
        for grants in ({'Nope': ['SupportStructures']}, {'Fremen': ['Nope']}):
            with self.assertRaises(SystemExit, msg=grants):
                self.mod.apply_scenario(self.mod.Db(self.raw), self._scenario(grants))


if __name__ == '__main__':
    unittest.main()
