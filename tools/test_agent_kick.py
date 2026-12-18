"""Smoke test of the agent kick (rules/opsbrain/agents.py build_agent_kick): the wrapper runs over a simulated spy manager and
reaches its end without a trap, and a move of an agent onto Landsraad always comes with exactly one well-formed `agmove` row.
Which inputs move is not checked here: that is the AI's choice, judged live."""
import unittest

from campaign_probe import Obj, Probe


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


class AgentKick(unittest.TestCase):
    def _run(self, level=2, slots=2, counts=None, kind='Harkonnen', refuse=False):
        us, lead = Obj(kind=kind), Obj(kind='Atreides' if kind != 'Atreides' else 'Fremen')
        state = Obj(time=400.0, factions=Arr([us, lead]))
        p = Probe.shared().setup('build_agent_kick')
        cx = p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[p.map_ids['bkv']][us] = level
        p.maps[p.map_ids['vtgt']][us] = lead
        us['spyManager'] = Obj()
        counts = dict(counts or {})
        agents = {}

        def donor(spying, cat, faction):
            if counts.get(cat, 0) <= 0:
                return None
            agents[cat] = agents.get(cat) or Obj(cat=cat)
            return agents[cat]

        def assign(agent, goal, *flags):
            if not refuse:
                counts[agent['cat']] -= 1
                counts[goal] = counts.get(goal, 0) + 1
                agent['cat'] = goal

        by_name = {'ent.Faction.get_spyManager': lambda f: f.get('spyManager'),
                   '$HSpying.getAssignmentFromInfiltration': lambda c, f: c,
                   'logic.faction.SpyManager.getNbSlots': lambda s, a: slots,
                   'logic.faction.SpyManager.getNbAgentsAssignedOnSlot': lambda s, a: counts.get(a, 0),
                   'logic.ai.Spying.getRandomAgentInAssignment': donor,
                   'logic.faction.Agent.assign': assign,
                   'logic.state.State.areAtWar': lambda s, a, b: True}
        for name, fn in by_name.items():
            p.handlers[cx.fn(name).findex.value] = fn
        spying = Obj(f=us)
        p.regs.update({0: spying})
        p.run(0, {'end'})
        return p, counts

    def moves(self, p):
        return [r for r in p.logs if r['e'] == 'agmove']

    def test_wrapper_runs_and_a_move_always_logs_one_row(self):
        # which inputs move an agent is the AI's choice and the live match's to judge; here only: no trap, and the agents
        # on Landsraad either stay or grow by one with exactly one well-formed `agmove` row
        base = {'ICounterIntel': 2, 'IField': 2, 'IChoam': 2, 'ISpaceGuild': 2}
        for kw in ({}, {'level': 1}, {'slots': 0}, {'slots': 1}, {'counts': base}, {'counts': dict(base, ILandsraad=1)},
                   {'counts': dict(base, ILandsraad=2)}, {'counts': {'IField': 3}}, {'counts': base, 'refuse': True},
                   {'kind': 'Atreides', 'counts': base}, {'kind': 'Atreides', 'counts': dict(base, ILandsraad=1)},
                   {'kind': 'Atreides', 'counts': {'ICounterIntel': 0, 'IField': 3}}, {'kind': 'Atreides', 'slots': 0}):
            with self.subTest(**kw):
                p, counts = self._run(**kw)
                self.assertFalse([r for r in p.logs if r['e'] == 'trap'])
                rows = self.moves(p)
                grown = counts.get('ILandsraad', 0) - kw.get('counts', {}).get('ILandsraad', 0)
                self.assertIn(grown, (0, 1))
                self.assertEqual(len(rows), grown)
                for r in rows:
                    self.assertEqual(r['f'], kw.get('kind', 'Harkonnen'))
                    self.assertIn('src', r)
                    self.assertIn('n', r)

if __name__ == '__main__':
    unittest.main()
