"""Supply Drop wanted for a payable Annex no army reaches (rules/annex/dropwant.py stamps map `sdwant`, rules/opsbrain/loadouts.py
`ops_scores` reads it inside the spyingMissions wrapper `build_sdrop_buy`). Smoke only: the wrapper runs to its end over a
fixture without a trap and a fresh stamp makes the Supply Drop score the first want. Which operation is bought when is
judged in live matches. AIMOD_TEST_BOOT picks the boot."""
import unittest

from campaign_probe import Obj, Probe
from rules.thresholds import OPS_W, OPS_W_STEP, SD_WANT_T


class SdropWant(unittest.TestCase):
    def _score(self, stamp):
        p = Probe.shared()
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs = []
        p.wars = set()
        fac = Obj(kind='Harkonnen')
        frame = p.frames['build_sdrop_buy']
        p.setup('build_sdrop_buy')
        cx = frame['cx']
        by_name = {'haxe.ds.StringMap.exists': lambda m, k: k in m}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[frame['orig'].findex.value] = lambda *a: {'MSupplyDrop': 5.0}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, factions=Obj(array=[fac]))))
        if stamp is not None:
            p.maps[p.map_ids['sdwant']][fac] = stamp
        p.regs.update({0: None, 1: fac})
        self.assertIn(p.run(0, {'end'}), {'end'})
        return p.regs[p.frame['res']]

    def test_fresh_stamp_ranks_the_drop_first(self):
        self.assertEqual(self._score(100.0 - SD_WANT_T / 2)['MSupplyDrop'], OPS_W + 3 * OPS_W_STEP)

    def test_stale_or_missing_stamp_leaves_the_loadout_score(self):
        for stamp in (None, 100.0 - SD_WANT_T - 1):
            self.assertNotEqual(self._score(stamp).get('MSupplyDrop'), OPS_W + 3 * OPS_W_STEP)


if __name__ == '__main__':
    unittest.main()
