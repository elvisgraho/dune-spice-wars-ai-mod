"""Fight retreat wrapper (heal/retreat.py build_retreat) with and without the DR_RETREAT_HOLD switch: it runs from its
entry to its `Ret` without a trap, logs its `retreat` row, and the default build has no hold block. The hold's
decisions (which armies, which bar) are judged in live matches, not here."""
import contextlib
import copy
import unittest
from unittest.mock import patch

from campaign_probe import Obj, Probe
from rules.thresholds import FLEE_R

NOW, GO = 1000.0, 900.0


class Arr(list):
    """A faction's `armies` (an ArrayObj): Reflect.field(armies, 'array') is the backing array."""

    def get(self, key):
        return self if key == 'array' else None


@contextlib.contextmanager
def hold_on():
    with patch('rules.heal.retreat.DR_RETREAT_HOLD', True):
        yield


_ON = {}


def probe(on):
    """The default build (switch off), or one build with DR_RETREAT_HOLD on shared by the module's classes."""
    if not on:
        return Probe.shared()
    if 'p' not in _ON:
        _ON['p'] = Probe(build=hold_on)
    return copy.copy(_ON['p'])


def tearDownModule():
    _ON.clear()


class Wrapper:
    """One run of the emitted wrapper: our faction F fights at (fx, 0), the campaign base B is at the origin."""

    def __init__(self, p, raw=0.5, wave_x=100, wave_left=GO + 10, go=GO, raze_age=1, in_fight=True, d_shared=1e9,
                 plan=True):
        self.p = p
        f = self.fac = Obj(kind='Fremen', armies=Arr(), aiController=Obj(aiOrders=Obj(orders=[]), aiUnits=Obj()))
        ld = Obj(mainBase=Obj(posx=0, posy=0))
        enemy = Obj(kind='Harkonnen')
        wave = Obj(posx=wave_x, posy=0, power=100, owner=f)
        self.wave = wave
        f['armies'].append(wave)
        fx = wave_x if in_fight else wave_x + 5 * FLEE_R
        st = Obj(time=NOW, armies=[wave, Obj(posx=fx + 10, posy=0, power=900, owner=enemy)], factions=[f, ld])
        self.state = st
        self.wz = Obj()
        fn = p.frames['build_retreat']
        fid = {n: i for i, n in p.names.items()}
        p.maps = {i: {} for i in p.map_ids.values()}
        p.handlers = {}
        p.wars = {frozenset((f, enemy))}
        ids = p.map_ids
        if plan:
            p.maps[ids['bkv']][f] = 1
            p.maps[ids['bkl']][st] = ld
        if go is not None:
            p.maps[ids['bcgt']][f] = go
        if wave_left is not None:
            p.maps[ids['bcdpa']][wave] = wave_left
        if raze_age is not None:
            p.maps[ids['bcdr']][f] = NOW - raze_age
        p.maps[ids['bcdsh']][f] = d_shared
        p.maps[fn['cx'].global_of('$Game')] = Obj(inst=Obj(state=st, world=Obj()))
        h = p.handlers
        h[fid['$HAI.getWarzonePowerBalance']] = lambda wz, fac, x: raw
        h[fn['terrain']] = lambda fac, z: 1.0
        h[fn['short']] = lambda fac, a: False
        h[fn['mission']] = lambda fac, a: False
        h[fid['logic.state.Warzone.get_centroid']] = lambda wz: Obj(x=fx, y=0)
        h[fid['world.World.getZoneAt']] = lambda w, x, y: Obj()
        h[fid['ent.Faction.get_mainBase']] = lambda fac: fac.get('mainBase')
        h[fid['haxe.ds.$ObjectMap.__constructor__']] = lambda m: None
        self.fid = fid

    def run(self):
        p = self.p
        p.setup('build_retreat')
        fb = p.fb
        ret = next(i for i, o in enumerate(fb.ops) if o.op == 'Ret')
        p.regs[0], p.regs[1], p.regs[2] = self.wz, self.fac, None
        p.logs.clear()
        p.run(0, {ret}, limit=200000)
        return p.regs[p.frame['bal']], p.logs

    def rows(self, logs, kind):
        return [e for e in logs if e.get('e') == kind]


class RetreatWrapperRuns(unittest.TestCase):
    def test_the_default_build_runs_and_logs_its_row(self):
        p = probe(False)
        bal, logs = Wrapper(p).run()
        self.assertEqual(len([e for e in logs if e.get('e') == 'retreat']), 1)
        self.assertIsNotNone(bal)

    def test_the_hold_build_runs_with_and_without_a_wave_army(self):
        p = probe(True)
        for kw in ({}, {'wave_left': None}, {'plan': False}, {'in_fight': False}):
            with self.subTest(kw=kw):
                bal, logs = Wrapper(p, **kw).run()
                self.assertEqual(len([e for e in logs if e.get('e') == 'retreat']), 1)

    def test_the_switch_is_off_by_default(self):
        off, on = probe(False), probe(True)
        self.assertNotIn('wraze', off.frames['build_retreat']['cx'].code.strings.value)
        self.assertNotIn('wraze', off.map_ids)
        self.assertIn('wraze', on.map_ids)

    @classmethod
    def tearDownClass(cls):
        _ON.clear()


if __name__ == '__main__':
    unittest.main()
