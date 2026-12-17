"""Smoke test of the agent kick (rules/opsbrain/agents.py build_agent_kick): the wrapper runs over a simulated spy manager,
reaches its end without a trap, and sets `rerollAgentsTime` / writes `agkick` only for the kit preparer without a Landsraad
agent. Nothing here judges what the AI should do."""
import unittest

from campaign_probe import Obj, Probe


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


class AgentKick(unittest.TestCase):
    def _run(self, level=2, lvl_land=0, slots=1, on_land=0, free=0, target=True):
        us, lead = Obj(kind='Harkonnen'), Obj(kind='Atreides')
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
                   'logic.state.State.areAtWar': lambda s, a, b: True}
        for name, fn in by_name.items():
            p.handlers[cx.fn(name).findex.value] = fn
        spying = Obj(f=us, rerollAgentsTime=9999.0)
        p.regs.update({0: spying})
        p.run(0, {'end'})
        return p, spying

    def kicks(self, p):
        return [r for r in p.logs if r['e'] == 'agkick']

    def test_preparer_without_a_landsraad_agent_forces_the_reroll(self):
        p, spying = self._run()
        self.assertFalse([r for r in p.logs if r['e'] == 'trap'])
        self.assertEqual(spying['rerollAgentsTime'], 0.0)
        (row,) = self.kicks(p)
        self.assertEqual((row['f'], row['lvl']), ('Harkonnen', 0))

    def test_no_kick_when_the_conditions_do_not_hold(self):
        for kw in ({'level': 1}, {'lvl_land': 2}, {'slots': 0}, {'on_land': 1}, {'free': 1}, {'target': False}):
            with self.subTest(**kw):
                p, spying = self._run(**kw)
                self.assertFalse([r for r in p.logs if r['e'] == 'trap'])
                self.assertEqual(spying['rerollAgentsTime'], 9999.0)
                self.assertFalse(self.kicks(p))


if __name__ == '__main__':
    unittest.main()
