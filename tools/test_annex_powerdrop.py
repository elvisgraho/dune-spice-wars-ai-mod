"""Annex pick power drop (rules/annex/powerdrop.py `build_power_drop`): the emitted helper runs over a plain fixture, with a neutral
village and an enemy village in the list and a forecast above and below the bar, and reaches its end. Smoke only: which village the
pick keeps is judged in a live match (README "What offline tests may check")."""
import unittest

from campaign_probe import Obj, Probe


class PowerDrop(unittest.TestCase):
    def _run(self, ratio, kind='Annex', enemy_only=False):
        p = Probe.shared()
        us, foe = Obj(kind='Fremen'), Obj(kind='Atreides')
        neutral = Obj(posx=100, posy=0, owner=None, siege=None, __uid=11)
        enemy = Obj(posx=500, posy=0, owner=foe, siege=None, __uid=12)
        cands = [enemy] if enemy_only else [enemy, neutral]
        scores = {c: 100.0 for c in cands}
        p.setup('build_power_drop')
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=300.0)))
        p.maps[p.map_ids['fco']] = {us: 100.0}
        p.maps[p.map_ids['fct']] = {us: 100.0}
        by_name = {'ent.Structure.get_isMainBase': lambda s: False, 'ent.Faction.getResource': lambda f, i: 0.0}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[p.frame['helpers']['forecast']] = lambda *a: ratio
        p.handlers[p.frame['helpers']['joint']] = lambda *a: 0.0
        p.handlers[p.frame['helpers']['field']] = lambda *a: None  # the pool: null = every army in time
        p.regs.update({0: cands, 1: us, 2: kind, 3: scores})
        p.logs = []
        return p.run(0, {'end'}), p, scores

    def test_a_weak_enemy_village_and_a_strong_one_reach_the_end(self):
        for ratio in (0.3, 5.0):
            for enemy_only in (False, True):
                with self.subTest(ratio=ratio, enemy_only=enemy_only):
                    stop, _, _ = self._run(ratio, enemy_only=enemy_only)
                    self.assertEqual(stop, 'end')

    def test_other_kinds_reach_the_end_untouched(self):
        stop, _, scores = self._run(0.3, kind='Pillage')
        self.assertEqual(stop, 'end')
        self.assertEqual(len(scores), 2)


if __name__ == '__main__':
    unittest.main()
