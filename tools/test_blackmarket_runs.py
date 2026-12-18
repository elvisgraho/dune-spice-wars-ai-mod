"""Black market Spice for the tax (rules/blackmarket.py `build_black_market`): the emitted tick runs over plain fixtures to its end without
a trap or an unsupported call, whether it buys or not. Smoke only: whether a faction buys is judged in a live match (README "What
offline tests may check")."""
import unittest

from campaign_probe import Obj, Probe
from test_emitted_sections_run import Arr


class BlackMarketRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def _run(self, gap=100.0, record=True, markets=1, kind='SmugglerBlackMarket', solari=2000.0, net=10.0):
        p = self.p
        p.setup('build_black_market')
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs, p.wars = [], set()
        us = Obj(kind='Smugglers')
        mil = Obj(controller=Obj(owner=us))
        found = [Obj(kind=kind, worldEvent=Obj()) for _ in range(markets)]
        state = Obj(time=100.0, worldEventManager=Obj(worldEvents=Arr(found)))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        if record:
            p.maps[p.map_ids['tneed']][us] = Obj(amt=gap, t=90.0)
        by_name = {'ent.Faction.getResource': lambda f, i: solari, 'ent.Faction.getCachedResNetProd': lambda f, i: net}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.regs.update({0: mil, 1: 1.0})
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertFalse([r for r in p.logs if r.get('e') == 'trap'])
        return p

    def test_runs_with_a_gap_and_a_market(self):
        self._run()

    def test_runs_with_a_gap_and_no_market(self):
        self._run(markets=0)

    def test_runs_with_no_tax_record(self):
        self._run(record=False)

    def test_runs_past_other_structures(self):
        self._run(kind='CrashedHarvester')

    def test_runs_with_a_gap_the_market_cannot_close(self):
        self._run(gap=400.0)

    def test_runs_when_the_carry_cannot_pay(self):
        self._run(solari=10.0, net=-5.0)


if __name__ == '__main__':
    unittest.main()
