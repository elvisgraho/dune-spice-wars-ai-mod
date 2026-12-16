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


if __name__ == '__main__':
    unittest.main()
