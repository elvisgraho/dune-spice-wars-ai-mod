"""Base-kill rotation (BC_ROTATE, rules/rotate.py): the switch-off build has none of it, and with the switch on the emitted
sections run from their entry to their end without a trap: the fight retreat wrapper's start / scan block logs its `rot`
rows and the hold (aimod_striking) reads the rotation state. Which armies leave, at what life and how far is judged in
a live raze match (README "What offline tests may check"), not here."""
import copy
import unittest

from campaign_probe import Obj, Probe
from test_retreat_wave import Wrapper, NOW

def probe(on):
    return Probe.all_on() if on else Probe.shared()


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

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def test_the_switch_adds_the_rotation_state_and_row(self):
        self.assertIn('rotm', self.p.map_ids)
        self.assertIn('rot', self.p.log_schema)

    def test_the_retreat_wrapper_runs_with_a_wave_army_in_the_gun(self):
        fx = Fixture(copy.copy(self.p))
        bal, logs = fx.run()
        self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])

    def test_the_scan_runs_over_each_stage_of_a_rotation(self):
        for label, kw in (
                ('alive beyond the ring', dict(phase=0, out_ago=5, x=120)),
                ('life back', dict(phase=1, out_ago=5, x=130, life=0.95)),
                ('cap', dict(phase=1, out_ago=500, x=130)),
                ('back inside', dict(phase=2, out_ago=50, x=50, life=0.9)),
                ('dead', dict(phase=1, out_ago=20, x=130, dead=True))):
            with self.subTest(label):
                fx = Fixture(copy.copy(self.p), wave_left=None)
                fx.track(Obj(), **kw)
                bal, logs = fx.run()
                self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])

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


if __name__ == '__main__':
    unittest.main()
