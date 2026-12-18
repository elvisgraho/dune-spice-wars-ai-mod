"""Fight retreat wrapper (heal/retreat.py build_retreat): it runs from its
entry to its `Ret` without a trap and logs its `retreat` row. The hold's
decisions (which armies, which bar) are judged in live matches, not here."""
import unittest

from campaign_probe import Obj, Probe
from rules.thresholds import FLEE_R

NOW, GO = 1000.0, 900.0


class Arr(list):
    """A faction's `armies` (an ArrayObj): Reflect.field(armies, 'array') is the backing array."""

    def get(self, key):
        return self if key == 'array' else None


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
            p.maps[ids['vtgt']][f] = ld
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
        h[fid['ent.Structure.isSietch']] = lambda st: False
        h[fid['ent.Structure.isRenegadeBase']] = lambda st: False
        h[fid['ent.Structure.get_isMainBase']] = lambda st: False
        h[fid['logic.ai.AIUnits.getOrderPowerBalance']] = lambda aiu, o: 1.0
        h[fid['haxe.ds.$ObjectMap.__constructor__']] = lambda m: None
        self.fid = fid

    def march(self, dist):
        """A second army of ours, a protected marcher of the base's current go, `dist` from the fight; the first one is a marcher too."""
        from rules.bkstate import GO, MARCH_BASE, MARCH_GO, PHASE
        p, ids = self.p, self.p.map_ids
        base = self.fac['aiController'] and next(f for f in self.state['factions'] if f is not self.fac).get('mainBase')
        base['mainBase'] = True
        m = Obj(posx=self.wave.get('posx') + dist, posy=0, power=300, owner=self.fac)
        self.fac['armies'].append(m)
        self.state['armies'].append(m)
        p.maps[ids[GO]][base] = 5.0
        p.maps[ids[PHASE]][base] = 2
        for a in (self.wave, m):
            p.maps[ids[MARCH_GO]][a] = 5.0
            p.maps[ids[MARCH_BASE]][a] = base
        return m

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
    def test_the_wrapper_runs_and_logs_its_row(self):
        p = Probe.shared()
        bal, logs = Wrapper(p).run()
        self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])
        self.assertIsNotNone(bal)

    def test_the_wrapper_runs_with_and_without_a_wave_army(self):
        p = Probe.shared()
        for kw in ({}, {'wave_left': None}, {'plan': False}, {'in_fight': False}):
            with self.subTest(kw=kw):
                bal, logs = Wrapper(p, **kw).run()
                self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])

    def test_the_wrapper_runs_with_a_marching_stack_around_the_fight(self):
        p = Probe.shared()
        for dist in (2 * FLEE_R, FLEE_R // 2):
            with self.subTest(dist=dist):
                w = Wrapper(p)
                w.march(dist)
                bal, logs = w.run()
                self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])

    def test_the_wrapper_runs_the_march_trade_on_a_second_pass(self):
        """The march stack's trade (heal/marchtrade.py): the first pass stores the fight's peak, the later ones read it; runs to its end."""
        p = Probe.shared()
        for dist in (2 * FLEE_R, FLEE_R // 2):
            with self.subTest(dist=dist):
                w = Wrapper(p, raw=0.3)
                w.march(dist)
                for _ in range(3):
                    bal, logs = w.run()
                    self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])

    def test_the_wrapper_runs_with_a_main_base_defense_walking_in(self):
        from rules.thresholds import DEFENSE
        p = Probe.shared()
        for raw in (0.0, 0.5):
            with self.subTest(raw=raw):
                w = Wrapper(p, raw=raw)
                base = Obj(posx=w.wave.get('posx') + 10, posy=0)
                far = Obj(posx=900, posy=0, power=100, owner=w.fac)
                w.fac['armies'].append(far)
                w.state['armies'].append(far)
                w.fac['aiController']['aiOrders']['orders'].append(Obj(type=(DEFENSE, base), priority=10, phase=0, units=[far]))
                bal, logs = w.run()
                self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])

    def test_the_wrapper_runs_with_our_main_base_at_the_fight(self):
        """The own-base hold with no Defense order (heal/homehold.py `_rt_mbd`): our main base near the centroid, and far from it."""
        from rules.thresholds import HOME_HOLD_R
        p = Probe.shared()
        for dist in (HOME_HOLD_R // 2, 3 * HOME_HOLD_R):
            with self.subTest(dist=dist):
                w = Wrapper(p, raw=0.0)
                w.fac['mainBase'] = Obj(posx=w.wave.get('posx') + dist, posy=0)
                bal, logs = w.run()
                self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])

    def test_the_wrapper_runs_a_retreat_latch_then_its_release(self):
        """The vanilla retreat latch (heal/vlatch.py): a low balance latches, the next calls run held and released, no trap."""
        p = Probe.shared()
        w = Wrapper(p, raw=0.3)
        w.march(FLEE_R // 2)
        for raw in (0.3, 0.3, 3.0, 3.0):
            with self.subTest(raw=raw):
                w.p.handlers[w.fid['$HAI.getWarzonePowerBalance']] = lambda wz, fac, x, v=raw: v
                bal, logs = w.run()
                self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])

    def test_the_wrapper_runs_with_a_running_siege_of_an_enemy_village(self):
        """The incoming-force judge (heal/retreat.py `_rt_sinc`): a Military siege of ours in Action on an at-war village at the
        fight, the battle forecast reading low and high. Which side wins is judged live."""
        from rules.thresholds import ACTION, MILITARY, T_STRUCT
        p = Probe.shared()
        # an at-war village, and a neutral one (an Annex race); the occupation at progress 0 (the militia fight), running, nearly done
        for fc, neutral, prog in ((0.1, False, 0.0), (5.0, False, 0.0), (0.1, True, 0.0), (0.1, True, 0.2), (0.1, False, 0.97)):
            with self.subTest(fc=fc, neutral=neutral, prog=prog):
                w = Wrapper(p, raw=2.0)
                enemy = next(f for f in w.state['armies'] if f is not w.wave).get('owner')
                village = Obj(posx=w.wave.get('posx') + 10, posy=0, owner=None if neutral else enemy, siege=Obj(progress=prog))
                w.fac['aiController']['aiOrders']['orders'].append(
                    Obj(type=(MILITARY,), targetType=(T_STRUCT,), priority=10, phase=ACTION, units=[w.wave], target=village))
                w.p.handlers[w.fid['logic.ai.AIOrder.getTarget']] = lambda o: o.get('target')
                w.p.handlers[w.p.frames['build_retreat']['helpers']['forecast']] = lambda fac, s, t, atk, units, v=fc: v
                bal, logs = w.run()
                self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])


if __name__ == '__main__':
    unittest.main()
