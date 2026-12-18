"""Smoke test of the agent kick (rules/opsbrain/agents.py build_agent_kick): the wrapper runs over a simulated spy manager,
reaches its end without a trap, and a kick (`rerollAgentsTime` 0) always comes with one `agkick` row. Which inputs kick is not
checked here: that is the AI's choice, judged live."""
import unittest

from campaign_probe import Obj, Probe


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


class AgentKick(unittest.TestCase):
    def _run(self, level=2, lvl_land=0, slots=1, on_land=0, free=0, target=True, agents=3, kind='Harkonnen'):
        us, lead = Obj(kind=kind), Obj(kind='Atreides' if kind != 'Atreides' else 'Fremen')
        state = Obj(time=400.0, factions=Arr([us, lead]))
        p = Probe.shared().setup('build_agent_kick')
        cx = p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[p.map_ids['bkv']][us] = level
        if target:
            p.maps[p.map_ids['vtgt']][us] = lead
        spm = Obj()
        us['spyManager'] = spm
        by_name = {'ent.Faction.get_spyManager': lambda f: f.get('spyManager'),
                   '$HSpying.getAssignmentFromInfiltration': lambda c, f: 7,
                   'logic.faction.SpyManager.getCurrentLevel': lambda s, c, r: lvl_land,
                   'logic.faction.SpyManager.getNbSlots': lambda s, a: slots,
                   'logic.faction.SpyManager.getNbAgentsAssignedOnSlot': lambda s, a: on_land,
                   'logic.faction.SpyManager.getAgentsUnassigned': lambda s: Arr([Obj()] * free),
                   'logic.faction.SpyManager.getCurrentAgentsNb': lambda s: agents,
                   'logic.state.State.areAtWar': lambda s, a, b: True}
        for name, fn in by_name.items():
            p.handlers[cx.fn(name).findex.value] = fn
        spying = Obj(f=us, rerollAgentsTime=9999.0)
        p.regs.update({0: spying})
        p.run(0, {'end'})
        return p, spying

    def kicks(self, p):
        return [r for r in p.logs if r['e'] == 'agkick']

    def test_wrapper_runs_and_a_kick_always_logs_one_row(self):
        # which inputs kick is the AI's choice and the live match's to judge; here only: no trap, and the reroll time is
        # either left alone with no row or zeroed with exactly one well-formed `agkick` row
        for kw in ({}, {'level': 1}, {'lvl_land': 2}, {'slots': 0}, {'on_land': 1}, {'free': 1}, {'target': False},
                   {'kind': 'Atreides'}, {'kind': 'Atreides', 'slots': 2, 'on_land': 1}, {'kind': 'Atreides', 'agents': 1}):
            with self.subTest(**kw):
                p, spying = self._run(**kw)
                self.assertFalse([r for r in p.logs if r['e'] == 'trap'])
                rows = self.kicks(p)
                self.assertIn(spying['rerollAgentsTime'], (0.0, 9999.0))
                self.assertEqual(len(rows), 1 if spying['rerollAgentsTime'] == 0.0 else 0)
                for r in rows:
                    self.assertEqual(r['f'], kw.get('kind', 'Harkonnen'))
                    self.assertIn('lvl', r)

if __name__ == '__main__':
    unittest.main()
