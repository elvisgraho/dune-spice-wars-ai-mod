"""Kit strike (rules/bkcamp go / raze / phase): the emitted sections run over a plain fixture
without a trap and reach their end. Smoke only: which ring bearing is
picked, whether the kit gate holds a go or the trade ends one is judged in live matches. AIMOD_TEST_BOOT picks the boot."""
import unittest

from campaign_probe import Obj, Probe


class KitStrike(unittest.TestCase):
    def reaches(self, p, start, stops, **kw):
        self.assertIn(p.run(start, stops, **kw), stops | {kw.get('before_op')})

    def test_ring_pick_runs(self):
        p = Probe.shared()
        base, stg = Obj(posx=0, posy=0), Obj(posx=700, posy=0)
        village = Obj(posx=-100, posy=0, _cls='ent.Structure')
        ld = Obj(structures=Obj(array=[village]))
        ld['structures'] = type('Arr', (list,), {'get': lambda self, k: self if k == 'array' else None})([village])
        p.setup('_emit_go', fac=Obj(kind='Fremen'), be=base, ld=ld, stg=stg, gt=100.0, t=200.0, apx=0.0, apy=0.0,
                apok=False, zero=0.0, st=Obj(factions=Obj(array=[])))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=200.0), world=None))  # no world: no terrain term
        p.handlers[p.frame['helpers']['cover1']] = lambda se, sst, na: 1.0  # the village has turret cover
        self.reaches(p, 'ks_ring', {'ks_rd'})

    def test_kit_gate_and_trade_run(self):
        p = Probe.shared()
        fac, base = Obj(kind='Fremen'), Obj(posx=0, posy=0)
        p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, ph=1, nph=1, dd=1000.0, dg=600.0, mm_=2000.0, pm=2000.0, mn=0.0,
                thr=0.0, dda=400.0, kkill=1.5, el=10.0, t=100.0, urg=False, kit=False, ksab=False, keta=1e9, zero=0.0, anv=False,
                anq=-1, pmo=1000.0, relo=False, relq=0.0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.reaches(p, 'p1', {'p_none', 'p_cond'})
        p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, ph=2, nph=2, dd=1000.0, mm_=2000.0, pm=2000.0, thr=0.0,
                el=200.0, t=300.0, zero=0.0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=300.0)))
        self.reaches(p, 'p2k', {'p_none', 'p_set'})


if __name__ == '__main__':
    unittest.main()
