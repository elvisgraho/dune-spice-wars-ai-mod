"""Kit strike follow-ups (rules/bkcamp go / phase / raze): the phase bars' Da section runs over a plain fixture without a
trap and reaches its end. Smoke only: whether a bar passes at the right ring share, or the feed beats the healing, is
judged in live matches. AIMOD_TEST_BOOT picks the boot."""
import unittest

from campaign_probe import Obj, Probe


class KitFollow(unittest.TestCase):
    def test_phase_da_bars_run(self):
        p = Probe.shared()
        fac, base = Obj(kind='Fremen'), Obj(posx=0, posy=0)
        p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, ph=0, nph=0, dd=1000.0, dg=600.0, mm_=2000.0, mn=0.0,
                pp=2000.0, pm=2000.0, thr=0.0, dda=400.0, kpot=1.0, kkill=1.5, el=10.0, t=100.0, urg=False, kit=False, ksab=False, zero=0.0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.assertIn(p.run('p0', {'p_none', 'p_cond'}), {'p_none', 'p_cond'})


if __name__ == '__main__':
    unittest.main()
