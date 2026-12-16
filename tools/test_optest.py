"""Op-zone test lever (rules/optest.py) run as emitted bytecode, its scenario config and the `check-opzone` report. Asserts the
cast itself (what the game's ToxicVapors ability applies) and the report's arithmetic, no AI decision."""
import contextlib
import io
import json
import unittest
from pathlib import Path

import mod
from campaign_probe import OPTEST_CONFIG, Obj, Probe
from rules.game_data import game_rows
from rules.optest import OPS, build_op_test, parse_config
from rules.thresholds import OPZ_OP_T

SCENARIOS = Path(__file__).resolve().parents[1] / 'testbed' / 'scenarios'


def army(zone, **flags):
    return Obj(zone=zone, posx=0.0, posy=0.0, **flags)


class OpTestRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.worm()  # the one other build: it also emits rules/optest.py

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def setUp(self):
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs.clear()
        self.applied, self.result = [], Obj()
        fid = {name: f for f, name in p.names.items()}
        p.handlers = {fid['ent.Zone.getCenter']: lambda z: z['center'],
                      fid['logic.TraitsManager.apply']: lambda *args: self.applied.append(args) or self.result}
        self.state = Obj(time=100.5)

    def zone(self, *traits):
        return Obj(traits=Obj({t: 1 for t in traits}), center=Obj(x=12.0, y=34.0))

    def tick(self, armies, t=None):
        p = self.p.setup('build_op_test')
        if t is not None:
            self.state['time'] = t
        fac = Obj(kind='Atreides', armies=Obj(array=armies))
        p.regs.update({0: Obj(controller=Obj(owner=fac)), 1: 1.0})
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=self.state))
        p.run(0, {'end'})
        return p

    def test_the_lever_applies_the_ability_zone_trait_once_and_logs_it(self):
        z = self.zone()
        a = army(z)
        self.tick([a])
        (tm, trait, src, caster, style, instigator, *conditions), = self.applied
        self.assertIs(tm, z['traits'])
        self.assertEqual(trait, 'TToxicVapors')
        self.assertEqual(src[1], 'ToxicVapors')
        self.assertEqual(style[1], OPZ_OP_T)
        self.assertEqual([caster, instigator, *conditions], [None] * 4)
        log, = self.p.logs
        self.assertEqual((log['e'], log['f'], log['op'], log['ok'], log['zx'], log['zy']),
                         ('optest', 'Atreides', 'TToxicVapors', 1, 12, 34))

    def test_a_refused_application_is_logged_as_not_ok(self):
        self.result = None
        self.tick([army(self.zone())])
        self.assertEqual(self.p.logs[0]['ok'], 0)

    def test_it_waits_every_seconds_and_stops_after_max(self):
        a = army(self.zone())
        self.tick([a], 100.5)
        self.tick([a], 100.5 + OPTEST_CONFIG['every'] - 1)
        self.assertEqual(len(self.applied), 1)
        self.tick([a], 100.5 + OPTEST_CONFIG['every'])
        self.assertEqual(len(self.applied), 2)
        self.tick([a], 100.5 + 3 * OPTEST_CONFIG['every'])
        self.assertEqual(len(self.applied), OPTEST_CONFIG['max'])

    def test_a_zone_already_under_the_trait_a_harvester_and_a_zoneless_army_are_skipped(self):
        self.tick([army(self.zone('TToxicVapors')), army(self.zone(), harvestComponent=Obj()), army(None)])
        self.assertEqual(self.applied, [])
        self.assertEqual(self.p.logs, [])


class OpTestConfigTests(unittest.TestCase):
    def test_without_a_scenario_key_nothing_is_built(self):
        self.assertEqual(build_op_test(None, {'optest': None}, set()), [])

    def test_the_default_op_and_a_bad_config(self):
        self.assertEqual(parse_config({'every': 30, 'max': 2}), (30, 2, 'TToxicVapors'))
        for raw in ({'every': 30}, {'every': 0, 'max': 3}, {'every': 30, 'max': True}, {'every': 30, 'max': 3, 'x': 1},
                    {'every': 30, 'max': 3, 'op': 'OrbitalStrike'}, [30, 3]):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_config(raw)

    def test_the_opzone_scenario_is_valid_and_its_ops_name_real_ability_rows(self):
        sc = json.loads((SCENARIOS / 'opzone.json').read_text(encoding='utf-8'))
        parse_config(sc['opTest'])
        ids = {r['id'] for r in game_rows('ability')}
        self.assertTrue(set(OPS.values()) <= ids)
        self.assertIn('opTest', json.dumps(mod.load_scenario('opzone')))


class OpZoneReportTests(unittest.TestCase):
    @staticmethod
    def ev(e, g, army=7, **kw):
        return {'e': e, 'g': g, 'f': 'Atreides', 'a': {'id': army, 'k': 'Trooper'}, **kw}

    def report(self, rows):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            covered = mod.opzone_report(rows)
        return covered, out.getvalue()

    def test_covered_when_each_applied_cast_got_an_opz_row_in_the_window(self):
        rows = [self.ev('optest', 60, ok=1), self.ev('opz', 62, ch='go', left=88, hp=90, gain=40, ex=5),
                self.ev('opz', 64, ch='stay'), self.ev('optest', 120, army=8, ok=1),
                self.ev('opz', 122, army=8, ch='stay', left=80, hp=90, gain=1, ex=5)]
        covered, text = self.report(rows)
        self.assertTrue(covered)
        self.assertIn('go 1, stay 2', text)

    def test_inconclusive_for_a_refused_cast_a_late_row_or_no_cast(self):
        late = self.ev('opz', 60 + mod.OPZ_WINDOW_S + 1, ch='go')
        for why, rows in {'refused': [self.ev('optest', 60, ok=0), self.ev('opz', 62, ch='go')],
                          'late': [self.ev('optest', 60, ok=1), late], 'other army': [
                              self.ev('optest', 60, ok=1), self.ev('opz', 62, army=9, ch='go')], 'no cast': []}.items():
            with self.subTest(why):
                self.assertFalse(self.report(rows)[0])


if __name__ == '__main__':
    unittest.main()
