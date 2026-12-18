"""Base-kill campaign, capture mode (rules/bkcamp/capmode.py `_emit_capmode`): the emitted section runs over a plain fixture without a
trap and reaches its end. Smoke only: which village is the right target and what the stack takes on the way is judged in a live match
(README "What offline tests may check")."""
import unittest

from campaign_probe import Obj, Probe
from rules.bkcamp.capmode import CAP_ARMIES, CAP_IDLE_T


class CapMode(unittest.TestCase):
    def _run(self, nfree, idle_for, resp=None, ratio=5.0):
        """The section over `nfree` free armies whose idle clock started `idle_for` s ago, one enemy village at war with us; the stop
        label it reached, the probe, and the fixture's pieces."""
        p = Probe.shared()
        foe = Obj(kind='Atreides')
        village = Obj(posx=500, posy=0, owner=foe, zone=Obj())
        us = Obj(kind='Fremen', armies=Obj(array=[Obj(posx=0, posy=0, free=True) for _ in range(nfree)]))
        ctrl = Obj(aiOrders=Obj(orders=Obj(array=[])))
        st = Obj(villages=[village], time=300.0)
        p.setup('_emit_capmode', fac=us, st=st, t=300.0, ctrl=ctrl, lo=False, cpm=False, npc=True)
        cx = p.frame['cx']
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=300.0)))
        if idle_for is not None:
            p.maps[p.map_ids['bccid']][us] = 300.0 - idle_for
        if resp:
            p.maps[p.map_ids['vobj']][us] = resp
        p.maps[p.map_ids['fco']] = {us: 100.0}
        p.maps[p.map_ids['fct']] = {us: 100.0}
        by_name = {'ent.Faction.getVillages': lambda f: [Obj(), Obj(), Obj()], 'ent.Entity.canBeAttacked': lambda e, f: True,
                   'ent.Structure.get_isMainBase': lambda s: False, 'ent.Faction.getResource': lambda f, i: 0.0}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[p.frame['helpers']['forecast']] = lambda *a: ratio  # the launch gate's forecast (siege.emit_fc_ratio)
        p.handlers[p.frame['helpers']['joint']] = lambda *a: 0.0
        p.handlers[p.frame['helpers']['field']] = lambda *a: None  # the pool: null = every army in time
        p.handlers[p.frame['helpers']['ndland']] = lambda f, e: 120.0
        p.wars = {frozenset({us, foe})}
        p.logs = []
        return p.run('cmd_s', {'be_d', 'end'}), p, village, us

    def test_idle_stack_takes_the_nearest_enemy_village_as_its_target(self):
        stop, p, village, us = self._run(CAP_ARMIES + 1, CAP_IDLE_T + 10)
        self.assertEqual(stop, 'be_d')
        self.assertIs(p.regs[p.frame['be']], village)
        self.assertTrue(p.regs[p.frame['cpm']] and p.regs[p.frame['lo']] and not p.regs[p.frame['npc']])
        self.assertIs(p.maps[p.map_ids['bccv']][us], village)
        self.assertIn('cmode', [r.get('act') for r in p.logs if r.get('e') == 'bcamp'])

    def test_a_village_under_the_gate_bar_runs_the_pass_to_its_end(self):
        stop, p, _, us = self._run(CAP_ARMIES + 1, CAP_IDLE_T + 10, ratio=0.3)
        self.assertEqual(stop, 'end')

    def test_a_busy_stack_or_a_young_clock_or_a_deny_response_makes_no_target(self):
        for why, args in (('few free', (CAP_ARMIES - 1, CAP_IDLE_T + 10)), ('young clock', (CAP_ARMIES + 1, 5.0)),
                          ('deny', (CAP_ARMIES + 1, CAP_IDLE_T + 10, 'deny'))):
            with self.subTest(why=why):
                stop, p, _, us = self._run(*args)
                self.assertEqual(stop, 'end')
                self.assertNotIn(us, p.maps[p.map_ids['bccv']])


if __name__ == '__main__':
    unittest.main()
