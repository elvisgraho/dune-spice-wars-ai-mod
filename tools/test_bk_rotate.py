"""Base-kill rotation (BC_ROTATE, rules/rotate.py): the switch-off build has none of it, and with the switch on the emitted
sections run from their entry to their end without a trap: the fight retreat wrapper's start / scan block logs its `rot`
rows and the hold (aimod_striking) reads the rotation state. Which armies leave, at what life and how far is judged in
a live raze match (README "What offline tests may check"), not here."""
import contextlib
import copy
import unittest
from unittest.mock import patch

from campaign_probe import Obj, Probe
from test_retreat_wave import Wrapper, NOW

_ON = {}


@contextlib.contextmanager
def rotate_on():
    with patch('rules.heal.retreat.BC_ROTATE', True), patch('rules.strike.BC_ROTATE', True):
        yield


def probe(on):
    if not on:
        return Probe.shared()
    if 'p' not in _ON:
        _ON['p'] = Probe(wanted=Probe.WANTED | {'build_striking'}, build=rotate_on)
    return copy.copy(_ON['p'])


def tearDownModule():
    _ON.clear()


class Fixture(Wrapper):
    """The fight retreat wrapper of test_retreat_wave with the handlers the rotation Move needs; `moves` collects them."""

    def __init__(self, p, **kw):
        kw.setdefault('raw', 0.9)
        kw.setdefault('wave_x', 60)
        super().__init__(p, **kw)
        self.moves = []
        fid = self.fid
        da = p.frames['build_retreat']['cx'].fn('ent.Entity.doAction')
        ret = p.code.types[da.type.value].definition.ret.value
        names = [c.name.resolve(p.code) for c in p.code.types[ret].definition.constructs]
        h = p.handlers
        h[fid['ent.MobileEntity.get_pathGrid']] = lambda a: None
        h[fid['ent.Entity.doAction']] = lambda a, kind, opt, fac: (self.moves.append((a, kind)), names.index('Success'))[1]
        h[fid['hl.types.ArrayObj.remove']] = lambda arr, x: arr.remove(x) is None
        self.wave['life'] = 0.1
        self.maps = {n: p.maps[p.map_ids[n]] for n in ('rotm', 'rotp', 'rotl') if n in p.map_ids}

    def track(self, army, phase, out_ago, x, life=0.2, dead=False):
        """A rotating army of ours: in the faction's list, `phase`, out `out_ago` s ago, at distance x from B."""
        army.update(posx=x, posy=0, life=life, isDead=dead)
        self.maps['rotl'].setdefault(self.fac, []).append(army)
        self.maps['rotm'][army] = NOW - out_ago
        self.maps['rotp'][army] = phase
        return army

    def rot(self, logs, act=None):
        return [e for e in logs if e.get('e') == 'rot' and (act is None or e.get('act') == act)]


class SwitchOff(unittest.TestCase):
    def test_the_default_build_has_no_rotation(self):
        off = probe(False)
        self.assertNotIn('rotm', off.map_ids)
        self.assertNotIn('rot', off.log_schema)


class RotationRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = probe(True)

    def test_the_switch_adds_the_rotation_state_and_row(self):
        self.assertIn('rotm', self.p.map_ids)
        self.assertIn('rot', self.p.log_schema)

    def test_a_wave_army_in_the_gun_leaves_with_a_move_and_a_row(self):
        fx = Fixture(copy.copy(self.p))
        bal, logs = fx.run()
        self.assertEqual(len(fx.rot(logs, 'out')), 1)
        self.assertEqual([k for _, k in fx.moves], ['Move'])
        self.assertIn(fx.wave, fx.maps['rotm'])
        self.assertEqual(fx.maps['rotl'][fx.fac], [fx.wave])
        self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])

    def test_the_scan_logs_each_stage_of_a_rotation(self):
        for label, kw, act in (
                ('alive beyond the ring', dict(phase=0, out_ago=5, x=120), 'safe'),
                ('life back', dict(phase=1, out_ago=5, x=130, life=0.95), 'back'),
                ('cap', dict(phase=1, out_ago=500, x=130), 'back'),
                ('back inside', dict(phase=2, out_ago=50, x=50, life=0.9), 'in'),
                ('dead', dict(phase=1, out_ago=20, x=130, dead=True), 'dead')):
            with self.subTest(label):
                fx = Fixture(copy.copy(self.p), wave_left=None)
                army = fx.track(Obj(), **kw)
                bal, logs = fx.run()
                self.assertEqual(len(fx.rot(logs, act)), 1, logs)
                self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])
                if act in ('in', 'dead'):
                    self.assertNotIn(army, fx.maps['rotl'][fx.fac])

    def test_an_army_still_walking_out_gets_its_move_again(self):
        fx = Fixture(copy.copy(self.p), wave_left=None)
        fx.track(Obj(), phase=0, out_ago=5, x=80)
        fx.run()
        self.assertEqual([k for _, k in fx.moves], ['Move'])

    def test_the_hold_reads_the_rotation_state(self):
        p = copy.copy(self.p)
        fb_cx = p.frames['build_striking']['cx']
        for label, phase, out_ago, held in (('walking out', 0, 5, True), ('released', 2, 5, False),
                                            ('past the cap', 1, 500, False), ('no state', None, 0, False)):
            with self.subTest(label):
                p.maps = {i: {} for i in p.map_ids.values()}
                army = Obj()
                if phase is not None:
                    p.maps[p.map_ids['rotp']][army] = phase
                    p.maps[p.map_ids['rotm']][army] = NOW - out_ago
                p.maps[fb_cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=NOW)))
                p.handlers = {}
                p.setup('build_striking')
                fb = p.fb
                ret = next(i for i, o in enumerate(fb.ops) if o.op == 'Ret')
                p.regs[0] = army
                p.run(0, {ret})
                self.assertEqual(p.regs[p.frame['ok']], held)

    @classmethod
    def tearDownClass(cls):
        _ON.clear()


if __name__ == '__main__':
    unittest.main()
