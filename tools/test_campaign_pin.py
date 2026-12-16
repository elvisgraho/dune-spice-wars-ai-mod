"""Scenario `campaignTarget`: a pinned village wins the campaign's foothold capture while it is alive and eligible; a
missing or ineligible pin leaves the normal choice (rules/bkcamp/muster.py). Run with the project's Python and unittest."""
import json
import unittest
from pathlib import Path

from campaign_probe import Obj, Probe
from rules.bkcamp.muster import parse_campaign_target

PIN = {'Harkonnen': 'Lardah'}
SCENARIOS = Path(__file__).resolve().parents[1] / 'testbed' / 'scenarios'


def village(name='Lardah', **kw):
    return Obj({'placeName': name, 'owner': None, **kw})


class PinConfigTests(unittest.TestCase):
    def test_the_lardah_scenario_pins_harkonnen(self):
        raw = json.loads((SCENARIOS / 'lardah.json').read_text(encoding='utf-8'))['campaignTarget']
        self.assertEqual(parse_campaign_target(raw), PIN)

    def test_malformed_pins_are_refused(self):
        for raw in ({}, [], {'Harkonnen': ''}, {'Harkonnen': 3}, {'': 'Lardah'}, 'Lardah'):
            with self.assertRaises(ValueError, msg=raw):
                parse_campaign_target(raw)


class PinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.default = Probe.shared()
        cls.p = Probe(campaign_target=PIN)

    @classmethod
    def tearDownClass(cls):
        cls.p = cls.default = None

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.handlers = {}
        self.p.logs = []

    def test_without_the_option_nothing_is_emitted(self):
        labels = self.default.frames['_emit_muster']['fb'].labels
        self.assertFalse([name for name in labels if name.startswith(('ffpn', 'ffpa', 'ffl_pin', 'ffl_np', 'ff_pl'))])
        self.assertIn('ffl_pick', labels)

    def test_the_pin_names_the_village_for_its_faction_only(self):
        for kind, expected in (('Harkonnen', 'Lardah'), ('Atreides', None)):
            p = self.p.setup('_emit_muster', fac=Obj(kind=kind))
            p.run('ffpn_s', {'ffpn0'})
            self.assertEqual(p.regs[p.frame['pn']], expected, kind)

    def alive(self, villages, fac):
        p = self.p.setup('_emit_muster', fac=fac, st=Obj(villages=villages), pn='Lardah')
        p.run('ffpa_s', {'ffpa_d'})
        return p.regs[p.frame['ffpa']]

    def test_a_standing_village_that_is_not_ours_is_alive(self):
        fac = Obj(kind='Harkonnen')
        self.assertTrue(self.alive([village('Other'), village()], fac))
        self.assertTrue(self.alive([village(owner=Obj(kind='Atreides'))], fac))

    def test_a_missing_or_owned_village_is_not_alive(self):
        fac = Obj(kind='Harkonnen')
        self.assertFalse(self.alive([village('Other')], fac))
        self.assertFalse(self.alive([], fac))
        self.assertFalse(self.alive(None, fac))
        self.assertFalse(self.alive([village(owner=fac)], fac))

    def gates(self, villages):
        p = self.p.setup('_emit_muster', fac=Obj(kind='Harkonnen'), st=Obj(villages=villages), fsv=Obj(),
                         stg=Obj(posx=0, posy=0), ocap=False)
        return p.run('fs_d', {'ff_srch', 'ff_d'})

    def test_a_live_pin_skips_the_partner_foothold_exit(self):
        self.assertEqual(self.gates([village()]), 'ff_srch')

    def test_a_dead_pin_keeps_the_partner_foothold_exit(self):
        self.assertEqual(self.gates([village('Other')]), 'ff_d')

    def scan(self, ffs, *, name='Lardah', alive=True, **regs):
        """One candidate through the scan from the pin test on; the loop head 'ffl' means it was skipped."""
        zone = Obj(desert=False)
        ffs.setdefault('zone', zone)
        ffs.setdefault('siege', Obj(besiegingFaction=regs.get('fac')))
        nearer = Obj(posx=999)
        p = self.p.setup('_emit_muster', ffs=ffs, ffc=ffs, ffdb=10, ffpa=alive, pn=name, ld=Obj(), stg=None,
                         ffst=False, ocap=False, ffbd=500, ffv=nearer, ffpk=False, ffpin=False, t=100, ffbv={}, ffbt={}, **regs)
        return p, p.run('ffl_pin', {'ffl', 'ffl_d'}), nearer

    def test_the_pinned_village_is_chosen_over_the_normal_pick(self):
        fac = Obj(kind='Harkonnen')
        p, stop, nearer = self.scan(village(), fac=fac)
        self.assertEqual(stop, 'ffl_d')
        self.assertEqual(p.regs[p.frame['ffv']].get('placeName'), 'Lardah')
        self.assertTrue(p.regs[p.frame['ffpk']])
        self.assertIsNot(p.regs[p.frame['ffv']], nearer)

    def test_the_pin_ignores_the_distance_gates(self):
        # 10 from the base is inside FF_MIN (the base's guns): a normal candidate is skipped there
        fac = Obj(kind='Harkonnen')
        p, stop, _ = self.scan(village('Other'), name='Lardah', fac=fac)
        self.assertEqual(stop, 'ffl')
        p, stop, _ = self.scan(village(), fac=fac)
        self.assertEqual(stop, 'ffl_d')

    def test_a_dead_pin_scans_the_normal_way(self):
        p, stop, nearer = self.scan(village(), alive=False, fac=Obj(kind='Harkonnen'))
        self.assertEqual(stop, 'ffl')
        self.assertIs(p.regs[p.frame['ffv']], nearer)
        self.assertFalse(p.regs[p.frame['ffpk']])

    def test_an_ineligible_pin_falls_back_to_the_normal_pick(self):
        fac = Obj(kind='Harkonnen')
        deep = village(zone=Obj(desert=True))
        p, stop, nearer = self.scan(deep, fac=fac)
        self.assertEqual(stop, 'ffl')
        self.assertIs(p.regs[p.frame['ffv']], nearer)
        self.assertFalse(p.regs[p.frame['ffpk']])
        besieged = village(siege=Obj(besiegingFaction=Obj(kind='Atreides')))
        p, stop, nearer = self.scan(besieged, fac=fac)
        self.assertEqual(stop, 'ffl')
        self.assertIs(p.regs[p.frame['ffv']], nearer)

    def test_a_running_capture_elsewhere_does_not_keep_the_choice_from_the_pin(self):
        running = Obj()
        p = self.p.setup('_emit_muster', ffc=village(), ffpin=True, ffst=False, ocap=True, oce=running, ffq=200,
                         ffbd=10, ffv=running, ffbs=False, ffpk=False)
        self.assertEqual(p.run('ffl_pick', {'ffl', 'ffl_d'}), 'ffl_d')
        self.assertIs(p.regs[p.frame['ffv']], p.regs[p.frame['ffc']])
        self.assertTrue(p.regs[p.frame['ffpk']])

    def test_the_pin_is_logged_once_per_faction(self):
        p = self.p.setup('_emit_muster', ffpk=True, ffv=village(), fac=Obj(kind='Harkonnen'))
        game = p.frame['cx'].global_of('$Game')
        for now, rows in ((100, 1), (400, 1)):
            p.maps[game] = Obj(inst=Obj(state=Obj(time=now)))
            p.run('ff_log', {'ff_pl'})
            self.assertEqual([r.get('act') for r in p.logs], ['pin'] * rows)
        self.assertEqual((p.logs[0]['f'], p.logs[0]['tgt'].get('placeName')), ('Harkonnen', 'Lardah'))

    def test_a_chosen_normal_village_logs_no_pin(self):
        p = self.p.setup('_emit_muster', ffpk=False, ffv=village(), fac=Obj(kind='Harkonnen'))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100)))
        p.run('ff_log', {'ff_pl'})
        self.assertEqual(p.logs, [])


if __name__ == '__main__':
    unittest.main()
