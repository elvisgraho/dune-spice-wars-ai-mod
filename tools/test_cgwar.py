"""Smoke test of the Diplomatic Congresses war reading (rules/cgwar.py build_cg_war `aimod_cgwar(fac, x)`): the section runs over
plain fixtures to its end without a trap or an unsupported call and returns one of -1 / 0 / 1 (a racer on the other side included: the Hegemony reading); with no war it is 0 (there is
no war to value). Which wars it calls worth keeping is the AI's choice, judged live (`cnact` `cgs` / `cgr`)."""
import unittest

from campaign_probe import Obj, Probe


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


class CgWar(unittest.TestCase):
    def _run(self, war=True, stance=0, besieged=False, siege=False, mine=1.0, theirs=0.0, dead=False, heg=100.0):
        us, them = Obj(kind='Fremen', isAI=True), Obj(kind='Atreides')
        if dead:
            them['base'] = None
        p = Probe.shared().setup('build_cg_war')
        cx = p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, factions=Arr([us, them]))))
        p.wars = {frozenset({us, them})} if war else set()
        p.handlers[p.frame['stance']] = lambda f, e: stance
        p.handlers[p.frame['fpow']] = lambda x, viewer: mine if x is us else theirs
        if besieged:
            p.maps[p.map_ids['pbs']][us] = {them: Obj()}
        if siege:
            p.maps[p.map_ids['psh']][us] = {them: Obj()}
        p.handlers.update({fid: (lambda f, i: heg if f is them else 100.0) for fid, n in p.names.items() if n == 'ent.Faction.getResource'})
        p.regs.update({0: us, 1: them})
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertFalse([r for r in p.logs if r.get('e') == 'trap'])
        return p.regs[p.frame['res']]

    def test_section_runs_and_returns_a_reading(self):
        for kw in ({}, {'stance': 1}, {'besieged': True}, {'siege': True}, {'mine': 0.0, 'theirs': 5.0}, {'dead': True},
                   {'heg': 20000.0, 'mine': 0.0, 'theirs': 5.0}):
            with self.subTest(**kw):
                self.assertIn(self._run(**kw), (-1, 0, 1))

    def test_no_war_is_nothing_to_value(self):
        self.assertEqual(self._run(war=False), 0)


if __name__ == '__main__':
    unittest.main()
