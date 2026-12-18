"""Each emitted arrival gate (rules/bkcamp/shared.py `build_agate`, one function per flag set) runs over a plain fixture to its `yes`
or `no` label without a trap, an unsupported call or a runaway loop. Which one is the AI's choice, judged in live matches, not here."""
import math
import unittest

from campaign_probe import Obj, Probe


def _rlen(a, e, near):
    return math.hypot(a.get('posx', 0) - e.get('posx', 0), a.get('posy', 0) - e.get('posy', 0))


class AgateRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def test_every_flag_set_runs_to_a_verdict(self):
        p = self.p
        hp = p.frames['_emit_numbers']['helpers']
        agates = [k[1] for k in p.frames if isinstance(k, tuple) and k[0] == 'agate']
        self.assertEqual(len({hp[k] for k in hp if isinstance(k, tuple) and k[0] == 'agate'}), len(agates))
        self.assertTrue(agates)
        for fid in agates:
            for supply, dist in ((0.0, 50), (40.0, 900)):
                with self.subTest(fid=fid, supply=supply, dist=dist):
                    p.maps = {i: {} for i in p.map_ids.values()}
                    p.handlers = {hp['ndland']: lambda fac, e: 0.0, hp['rlenw']: _rlen, hp['rlenws']: _rlen}
                    p.calls, p.logs, p.wars = [], [], set()
                    fac = Obj(kind='Fremen')
                    p.maps[p.frames[('agate', fid)]['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, world=Obj()), world=Obj()))
                    army = Obj(posx=dist, posy=0, owner=fac, supply=supply, maxSupply=100.0, lifeRatio=1.0)
                    self.assertIn(p.agate(fid, army, Obj(posx=0, posy=0, owner=Obj(kind='Atreides'))), (True, False))


if __name__ == '__main__':
    unittest.main()
