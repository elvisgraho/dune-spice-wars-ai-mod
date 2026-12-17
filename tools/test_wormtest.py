"""Worm test lever (rules/wormtest.py) run as emitted bytecode, and its episode report (logfeedback.worm_episodes)."""
import contextlib
import hashlib
import io
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import logdata
import logfeedback
import mod
from campaign_probe import WORMTEST_CONFIG, Obj, Probe
from rules.common import WORM_NEAR
from rules.wormtest import KINDS, WTEST_R, build_worm_test, parse_config

CONFIG = WORMTEST_CONFIG


class Console(io.StringIO):
    def reconfigure(self, **_):  # mod.main sets the console encoding
        pass


def army(x, y, **flags):
    return Obj({'posx': x, 'posy': y, 'canBeWormTarget': True, **flags})


def order(oid, kind, *units):
    otype, phase = KINDS[kind]
    return Obj(__uid=oid, type=otype, phase=phase, priority=1, units=list(units))


class WormTestRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.worm()

    @classmethod
    def tearDownClass(cls):
        # one build is ~1.1 GB: kept, every module's build stayed alive for the whole run (6-7 GB)
        cls.p = None

    def setUp(self):
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs.clear()
        self.spawns, self.sand, self.zone = [], lambda x, y: True, Obj(wormActivity=1, attributes=())
        fid = {name: f for f, name in p.names.items()}
        p.handlers = {fid['world.WorldBase.isSandAt']: lambda w, x, y: self.sand(x, y),
                      fid['world.World.getZoneAt']: lambda w, x, y: self.zone,
                      fid['logic.state.State.spawnDebugWorm']: lambda *args: self.spawns.append(args)}
        self.state = Obj(time=100.5, worms=[])

    def tick(self, armies, orders, t=None):
        p = self.p.setup('build_worm_test')
        if t is not None:
            self.state['time'] = t
        fac = Obj(kind='Atreides', armies=Obj(array=armies), aiController=Obj(aiOrders=Obj(orders=orders)))
        p.regs.update({0: Obj(controller=Obj(owner=fac)), 1: 1.0})
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=self.state, world=Obj()))
        p.run(0, {'end'})
        return p

    def record(self):
        return self.p.maps[self.p.map_ids['wtest']][self.state]

    def test_the_lever_spawns_a_worm_beside_an_army_and_logs_the_episode(self):
        engage, regroup = army(100, 200), army(500, 600)
        self.tick([engage, regroup], [order(7, 'Engage', engage), order(9, 'Regroup', regroup)])
        (st, pt, instant, show), = self.spawns
        self.assertIs(st, self.state)
        self.assertEqual((pt['x'], pt['y'], instant, show), (500 + WTEST_R, 600, None, None))
        log, = self.p.logs
        self.assertEqual((log['e'], log['oid'], log['k']), ('wtest', 9, 'Regroup'))

    def test_no_worm_spawns_for_an_army_the_engine_cannot_mark_or_a_worm_already_near(self):
        cases = {'already a worm target': (army(0, 0, isWormTarget=True), 'Regroup'),
                 'engine says no worm can mark it': (army(0, 0, canBeWormTarget=False), 'Regroup'),
                 'dead': (army(0, 0, isDead=True), 'Regroup'),
                 'transported': (army(0, 0, isTransported=True), 'Regroup')}
        for why, (a, kind) in cases.items():
            with self.subTest(why):
                self.setUp()
                self.tick([a], [order(9, kind, a)])
                self.assertEqual(self.spawns, [])
        with self.subTest('order in another phase'):
            self.setUp()
            a = army(0, 0)
            o = order(9, 'Regroup', a)
            o['phase'] = KINDS['Regroup'][1] + 2
            self.tick([a], [o])
            self.assertEqual(self.spawns, [])
        with self.subTest('a worm already near'):
            self.setUp()
            a = army(0, 0)
            self.state['worms'] = [Obj(posx=WORM_NEAR - 1, posy=0)]
            self.tick([a], [order(9, 'Regroup', a)])
            self.assertEqual(self.spawns, [])
        with self.subTest('a worm beyond WORM_NEAR does not block'):
            self.setUp()
            a = army(0, 0)
            self.state['worms'] = [Obj(posx=WORM_NEAR + 1, posy=0)]
            self.tick([a], [order(9, 'Regroup', a)])
            self.assertEqual(len(self.spawns), 1)

    def test_no_worm_spawns_on_rock_or_in_a_main_base_zone(self):
        a = army(100, 200)
        self.sand = lambda x, y: x < 120  # east (the first direction) is rock
        self.tick([a], [order(9, 'Regroup', a)])
        (_, pt, _, _), = self.spawns
        self.assertLess(pt['x'], 120)
        self.assertAlmostEqual(math.hypot(pt['x'] - 100, pt['y'] - 200), WTEST_R, delta=1)

        self.setUp()
        self.zone = Obj(wormActivity=0, attributes=())  # main-base zone everywhere
        self.tick([a], [order(9, 'Regroup', a)])
        self.assertEqual(self.spawns, [])

        self.setUp()
        self.sand = lambda x, y: False
        self.tick([a], [order(9, 'Regroup', a)])
        self.assertEqual(self.spawns, [])


class WormTestConfigTests(unittest.TestCase):
    def test_without_a_scenario_key_nothing_is_built(self):
        self.assertEqual(build_worm_test(None, {'wormtest': None}, set()), [])

    def test_a_bad_wormtest_config_fails_the_build(self):
        for raw in ({'every': 40}, {'every': 0, 'max': 3}, {'every': 40, 'max': True}, {'every': 40, 'max': 3, 'x': 1},
                    {'every': 40, 'max': 3, 'orders': []}, {'every': 40, 'max': 3, 'orders': ['Regroup', 'Regroup']},
                    {'every': 40, 'max': 3, 'orders': ['Retreat']}, [40, 3]):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_config(raw)

    def test_the_report_knows_every_kind_the_rule_spawns_for(self):
        self.assertEqual(tuple(KINDS), logfeedback.WORM_TEST_KINDS)


def ev(e, g, **fields):
    return {'e': e, 'g': g, 't': g, **fields}


def episode(kind, oid, army, at, *after):
    spawn = ev('wtest', at, f='Atreides', a={'id': army, 'k': 'Trooper'}, oid=oid, ot=1, ph=3, x=1, y=2, k=kind)
    return [spawn, *after]


def covering_events():
    """WORM_TEST_MIN warned episodes of each kind; the last row is the last Resupply episode's warning."""
    events, at = [], 100
    for kind in logfeedback.WORM_TEST_KINDS:
        for army in range(1, logfeedback.WORM_TEST_MIN + 1):
            at += 100
            events += episode(kind, at, army, at, ev('wlet', at + 2, f='Atreides', a={'id': army}))
    return events


class WormEpisodeTests(unittest.TestCase):
    def test_the_episode_report_reads_every_row_kind_the_rule_writes(self):
        a = {'id': 42}
        rows = logdata.prepare([
            ev('order', 90, f='Atreides', oid=8, type='Military'),
            *episode('Regroup', 8, 42, 100,
                     ev('wflee', 104, f='Atreides', a=a, ok=True),
                     ev('dact', 104, f='Atreides', a=a, k='Move', src='worm.build_worm_flee', oid=8, ph=3),
                     ev('end', 105, f='Atreides', oid=8, type='Military', why='Cancel', ph=3),
                     ev('order', 107, f='Atreides', oid=11, type='Military'),
                     ev('wrel', 120, f='Atreides', a=a),
                     ev('stop', 121, f='Atreides', oid=11, type='Military', why='Cancel', ph=3)),
            *episode('Resupply', 20, 43, 130,
                     ev('weaten', 140, o='Atreides', a={'id': 43}),
                     ev('phase', 145, f='Atreides', oid=20, to=4)),
        ])
        report = logfeedback.worm_episodes(rows)
        self.assertEqual(len(report['episodes']), 2)
        self.assertIn('Regroup', logfeedback.format_worm_episodes(report))


class WormTestGateTests(unittest.TestCase):
    def test_boots_are_rebuilt_when_the_wormtest_key_changes_and_not_otherwise(self):
        with tempfile.TemporaryDirectory() as tmp:
            game, backup = Path(tmp) / 'game', Path(tmp) / 'backup'
            game.mkdir()
            for name in mod.BOOTS:
                (game / name).write_bytes(b'vanilla ' + name.encode())
            vanilla = {name: hashlib.sha256((game / name).read_bytes()).hexdigest() for name in mod.BOOTS}

            def build(todo, patch_ids, wormtest, campaign_target=None, optest=None, roleplay=None):
                return {name: (repr((name, wormtest)).encode(), {}) for name in todo}

            with patch.object(mod, 'GAME', game), patch.object(mod, 'BACKUP', backup), \
                    patch.object(mod, 'STATE', Path(tmp) / 'state.json'), \
                    patch.object(mod, 'BASELINE', {'files': vanilla}), patch.object(mod, 'tool_hash', return_value='h'), \
                    patch.object(mod, 'build_boots', side_effect=build) as built, \
                    contextlib.redirect_stdout(io.StringIO()):
                state, ids = {}, ['admin-always-on', 'ai-log']
                for wormtest in (None, None, CONFIG, CONFIG, None):
                    mod.patch_boots(state, ids, wormtest)
                rebuilt = [(c.args[0], c.args[2]) for c in built.call_args_list if c.args[0]]
                self.assertEqual(rebuilt, [(list(mod.BOOTS), wormtest) for wormtest in (None, CONFIG, None)])
                for record in state['boot'].values():
                    del record['wormTest']  # a record from before the key existed
                mod.patch_boots(state, ids)
                self.assertEqual(built.call_args.args[0], [])

    def test_check_worm_installs_the_wormtest_scenario_and_checks_only_the_new_log(self):
        events = covering_events()
        with tempfile.TemporaryDirectory() as tmp, patch.object(mod, 'GAME', Path(tmp)), \
                patch.object(sys, 'argv', ['mod', 'check-worm']), patch.object(mod, 'cmd_testbed') as install, \
                patch.object(mod, 'run_match') as run, \
                patch.object(mod, 'cmd_log', return_value=(logdata.prepare(events), {'health': 'HEALTH OK'})) as log, \
                contextlib.redirect_stdout(Console()):
            run.side_effect = lambda _: (Path(tmp) / 'game.log').write_text(f'match {run.call_count}')
            mod.main()
            self.assertEqual(install.call_args.args[0].scenario, 'wormtest')
            run.assert_called_once_with(10)
            self.assertTrue(log.call_args.args[0].strict)

    def test_a_check_match_starts_without_the_last_matchs_goals(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(mod, 'GAME', Path(tmp)),                 patch.object(sys, 'argv', ['mod', 'check-worm']), patch.object(mod, 'cmd_testbed'),                 patch.object(mod, 'run_match') as run,                 patch.object(mod, 'cmd_log', return_value=(logdata.prepare(covering_events()), {'health': 'HEALTH OK'})),                 contextlib.redirect_stdout(Console()):
            goals = Path(tmp) / 'ai-mod' / 'work' / 'goals.json'
            goals.parent.mkdir(parents=True)
            goals.write_text('{"updates": ["last match"]}', encoding='utf-8')
            seen = []

            def match(_):
                seen.append(goals.exists())
                (Path(tmp) / 'game.log').write_text('match')

            run.side_effect = match
            mod.main()
            self.assertEqual(seen, [False])
            self.assertEqual(goals.with_name('goals.previous.json').read_text(encoding='utf-8'),
                             '{"updates": ["last match"]}')


if __name__ == '__main__':
    unittest.main()
