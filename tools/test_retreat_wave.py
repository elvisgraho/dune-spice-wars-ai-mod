"""Fight retreat and the base campaign's wave: the `retreat` row's `wave` / `dB` fields (always logged) and the
DR_RETREAT_HOLD switch (a wave army within BC_DR_AT of B keeps a fight whose balance is >= DR_RETREAT_ADJ). The emitted
wrapper (heal/retreat.py build_retreat) runs through the probe, from its entry to its `Ret`, on both boots."""
import contextlib
import copy
import unittest
from unittest.mock import patch

from campaign_probe import Obj, Probe
from rules.bkcamp.shared import BC_DR_AT
from rules.thresholds import BK_DR_LIVE, DR_RETREAT_ADJ, DR_WAVE_T, FLEE_R, RETREAT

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


class RetreatRow(unittest.TestCase):
    """Switch off: the `retreat` row carries wave / dB, the balance is untouched."""
    ON = False

    @classmethod
    def setUpClass(cls):
        cls.p = probe(cls.ON)

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def row(self, **kw):
        bal, logs = Wrapper(self.p, **kw).run()
        rows = [e for e in logs if e.get('e') == 'retreat']
        self.assertEqual(len(rows), 1, logs)
        return bal, rows[0], logs

    def test_wave_army_in_the_fight(self):
        bal, row, _ = self.row(wave_x=100)
        self.assertEqual((row['wave'], row['dB']), (1, 100))
        self.assertEqual(row['act'], 'retreat')

    def test_nearest_wave_army_counts(self):
        w = Wrapper(self.p, wave_x=120)
        w.fac['armies'].append(Obj(posx=60, posy=0, power=100, owner=w.fac))
        w.p.maps[w.p.map_ids['bcdpa']][w.fac['armies'][1]] = GO
        w.state['armies'].append(w.fac['armies'][1])
        _, logs = w.run()
        row = w.rows(logs, 'retreat')[0]
        self.assertEqual((row['wave'], row['dB']), (1, 60))

    def test_not_a_wave_army(self):
        for kw in ({'wave_left': GO - 1}, {'wave_left': None}, {'wave_left': NOW - DR_WAVE_T - 1, 'go': 0.0}):
            with self.subTest(kw=kw):
                _, row, _ = self.row(**kw)
                self.assertEqual((row['wave'], row['dB']), (0, -1))

    def test_no_go_or_no_plan(self):
        for kw in ({'go': None}, {'plan': False}):
            with self.subTest(kw=kw):
                _, row, _ = self.row(**kw)
                self.assertEqual((row['wave'], row['dB']), (0, -1))

    def test_wave_army_outside_the_fight(self):
        _, row, _ = self.row(in_fight=False)
        self.assertEqual((row['wave'], row['dB']), (0, -1))

    def test_far_wave_army_keeps_its_distance(self):
        _, row, _ = self.row(wave_x=BC_DR_AT + 50)
        self.assertEqual((row['wave'], row['dB']), (1, BC_DR_AT + 50))

    def test_balance_unchanged_when_off(self):
        if self.ON:
            self.skipTest('the switch is on')
        bal, _, logs = self.row(raw=0.5)
        self.assertEqual(bal, 0.5)
        self.assertFalse([e for e in logs if e.get('e') == 'stay'])


class RetreatHold(unittest.TestCase):
    """Switch on."""

    @classmethod
    def setUpClass(cls):
        cls.p = probe(True)

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def go(self, **kw):
        w = Wrapper(self.p, **kw)
        bal, logs = w.run()
        return bal, w.rows(logs, 'stay'), w.rows(logs, 'retreat')

    def test_holds_a_wave_army_at_the_base(self):
        bal, stay, retreat = self.go(raw=0.5)
        self.assertGreater(bal, RETREAT)
        self.assertEqual(len(stay), 1)
        self.assertEqual((stay[0]['f'], stay[0]['why'], stay[0]['adj'], stay[0]['dB']), ('Fremen', 'wraze', 50, 100))
        self.assertEqual(len(retreat), 1)  # the row says what the balance read before the hold

    def test_the_bar(self):
        for raw, held in ((DR_RETREAT_ADJ - 0.01, False), (DR_RETREAT_ADJ, True), (RETREAT, True),
                          (RETREAT + 0.1, False)):
            with self.subTest(raw=raw):
                bal, stay, _ = self.go(raw=raw)
                self.assertEqual(bool(stay), held)
                self.assertEqual(bal > RETREAT, held or raw > RETREAT)
                if not held:
                    self.assertAlmostEqual(bal, raw)

    def test_the_reach(self):
        _, stay, _ = self.go(wave_x=BC_DR_AT)
        self.assertEqual(len(stay), 1)
        _, stay, _ = self.go(wave_x=BC_DR_AT + 1)
        self.assertFalse(stay)

    def test_not_held(self):
        for kw in ({'wave_left': GO - 1}, {'wave_left': None}, {'go': None}, {'plan': False}, {'in_fight': False},
                   {'raze_age': BK_DR_LIVE + 1}, {'raze_age': None}):
            with self.subTest(kw=kw):
                bal, stay, _ = self.go(raw=0.5, **kw)
                self.assertFalse(stay)
                self.assertAlmostEqual(bal, 0.5)

    def test_the_coalition_raise_counts(self):
        """bkdr raises the balance after the row: M 100 / D 160 = 0.625 is in the band, so it is held; the final balance
        decides, not the row's adj (0.2)."""
        bal, stay, retreat = self.go(raw=0.2, d_shared=160)
        self.assertEqual(len(stay), 1)
        self.assertEqual(stay[0]['adj'], 62)
        self.assertEqual(retreat[0]['adj'], 20)
        self.assertGreater(bal, RETREAT)


class OffIsUnchanged(unittest.TestCase):
    """DR_RETREAT_HOLD False emits what the hold-less wrapper emits: switching it on changes only the hold block."""

    @staticmethod
    def shape(p):
        fb = p.frames['build_retreat']['fb']
        code = p.frames['build_retreat']['cx'].code
        return [(o.op, tuple(sorted((k, v.value) for k, v in o.df.items()))) for o in fb.ops], len(code.strings.value), \
            len(code.ints), sorted(p.map_ids)

    def test_off_build_has_no_hold(self):
        off, on = probe(False), probe(True)
        a, b = self.shape(off), self.shape(on)
        self.assertNotIn('wraze', off.frames['build_retreat']['cx'].code.strings.value)
        self.assertNotIn('wraze', off.map_ids)
        self.assertIn('wraze', on.map_ids)
        self.assertLess(len(a[0]), len(b[0]))

    def test_on_minus_hold_is_off(self):
        """Run the on-switch emitter with the hold block replaced by nothing: it equals the default build."""
        off = self.shape(probe(False))
        with patch('rules.heal.retreat._wave_hold', lambda *a, **k: None), hold_on():
            p = Probe()
        self.assertEqual(self.shape(p), off)


if __name__ == '__main__':
    unittest.main()
