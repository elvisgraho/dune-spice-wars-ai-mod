"""BC_KIT_STRIKE (thresholds.py; rules/bkcamp go / raze / phase): the kit strike's emitted sections run over a plain fixture
without a trap and reach their end, and the default build (switch off) emits none of it. Smoke only: which ring bearing is
picked, whether the kit gate holds a go or the trade ends one is judged in live matches. AIMOD_TEST_BOOT picks the boot."""
import contextlib
import copy
import unittest
from unittest.mock import patch

from campaign_probe import Obj, Probe

_ON = {}


@contextlib.contextmanager
def kit_on():
    with patch('rules.bkcamp.go.BC_KIT_STRIKE', True), patch('rules.bkcamp.raze.BC_KIT_STRIKE', True), \
            patch('rules.bkcamp.phase.BC_KIT_STRIKE', True):
        yield


def probe(on):
    """A build with BC_KIT_STRIKE on (one per process), or the default build."""
    if not on:
        return Probe.shared()
    if 'p' not in _ON:
        _ON['p'] = Probe(build=kit_on)
    p = copy.copy(_ON['p'])
    p.maps = {i: {} for i in p.map_ids.values()}
    p.calls, p.handlers, p.logs, p.wars = [], {}, [], set()
    return p


def tearDownModule():
    _ON.clear()


class KitStrike(unittest.TestCase):
    def reaches(self, p, start, stops, **kw):
        self.assertIn(p.run(start, stops, **kw), stops | {kw.get('before_op')})

    def test_ring_pick_runs(self):
        p = probe(True)
        base, stg = Obj(posx=0, posy=0), Obj(posx=700, posy=0)
        village = Obj(posx=-100, posy=0, _cls='ent.Structure')
        ld = Obj(structures=Obj(array=[village]))
        ld['structures'] = type('Arr', (list,), {'get': lambda self, k: self if k == 'array' else None})([village])
        p.setup('_emit_go', fac=Obj(kind='Fremen'), be=base, ld=ld, stg=stg, gt=100.0, t=200.0, apx=0.0, apy=0.0,
                apok=False, zero=0.0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=200.0)))
        p.handlers[p.frame['helpers']['cover1']] = lambda se, sst, na: 1.0  # the village has turret cover
        self.reaches(p, 'ks_ring', {'ks_rd'})

    def test_kit_gate_and_trade_run(self):
        p = probe(True)
        fac, base = Obj(kind='Fremen'), Obj(posx=0, posy=0)
        p.setup('_emit_phase', fac=fac, be=base, ph=1, nph=1, dd=1000.0, mm_=2000.0, mn=0.0, gm=2000.0, gmn=0.0,
                thr=0.0, kkill=1.5, el=10.0, t=100.0, urg=False, kit=False, ksab=False)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.reaches(p, 'p1', {'p_none', 'p_cond'})
        p.setup('_emit_phase', fac=fac, be=base, ph=2, nph=2, dd=1000.0, mm_=2000.0, gm=2000.0, gmn=0.0, thr=0.0,
                el=200.0, t=300.0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=300.0)))
        self.reaches(p, 'p2k', {'p_none', 'p_set'})

    def test_switch_off_emits_none_of_it(self):
        off, on = probe(False), probe(True)
        for label in ('ks_pick', 'ks_rd', 'ks_to', 'ks_bar', 'ks_go', 'ksw', 'kswd'):
            self.assertNotIn(label, off.frames['_emit_go']['fb'].labels, label)
            self.assertIn(label, on.frames['_emit_go']['fb'].labels, label)
        self.assertNotIn('ks_tl', off.frames['_emit_phase']['fb'].labels)
        self.assertIn('ks_tl', on.frames['_emit_phase']['fb'].labels)
        self.assertNotIn('kg_ok1', off.frames['_emit_phase']['fb'].labels)


if __name__ == '__main__':
    unittest.main()
