"""Supply Drop wanted for a payable Annex no army reaches (rules/annex/dropwant.py stamps map `sdwant`, rules/opsbrain/loadouts.py
`ops_scores` reads it inside the spyingMissions wrapper `build_sdrop_buy`). Smoke only: the wrapper runs to its end over a
fixture without a trap, with a fresh, a stale and no stamp. What the stamp does to the score, and which operation is
bought when, is judged in live matches. AIMOD_TEST_BOOT picks the boot."""
import unittest

from campaign_probe import Obj, Probe
from rules.thresholds import SD_WANT_T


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
        by_name = {'haxe.ds.StringMap.exists': lambda m, k: k in m, 'ent.Faction.get_missionManager': lambda f: None}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[frame['orig'].findex.value] = lambda *a: {'MSupplyDrop': 5.0}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, factions=Obj(array=[fac]))))
        if stamp is not None:
            p.maps[p.map_ids['sdwant']][fac] = stamp
        p.regs.update({0: None, 1: fac})
        self.assertIn(p.run(0, {'end'}), {'end'})
        return p.regs[p.frame['res']]

    def test_the_wrapper_runs_to_its_end_with_any_stamp(self):
        for stamp in (100.0 - SD_WANT_T / 2, 100.0 - SD_WANT_T - 1, None):
            with self.subTest(stamp=stamp):
                self.assertIn('MSupplyDrop', self._score(stamp))

if __name__ == '__main__':
    unittest.main()
