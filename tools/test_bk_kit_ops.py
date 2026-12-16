"""BK_KIT_OPS (thresholds.py): Defense Sabotage (MGearSabotage) on the leader's base zone once a wave army is near
(rules/opsbrain/casting.py `_bk_kit_sabotage`) and the base-zone Supply Drop without the supply gate (rules/sdrop.py).
Smoke only: the new cast path runs to its cast call without a trap, the drop path reaches its cast, and the default
build (switch off) emits none of it. Which cast fires when is judged in live matches. AIMOD_TEST_BOOT picks the boot."""
import contextlib
import copy
import unittest
from unittest.mock import patch

from campaign_probe import Obj, Probe

WANTED = Probe.WANTED | {'_bk_kit_sabotage', 'build_sdrop'}
_ON = {}


@contextlib.contextmanager
def kit_on():
    with patch('rules.opsbrain.casting.BK_KIT_OPS', True), patch('rules.sdrop.BK_KIT_OPS', True):
        yield


def probe(on):
    """A build with BK_KIT_OPS on (one per process), or with it off."""
    if 'p' not in _ON:
        _ON['p'] = Probe(wanted=WANTED, build=kit_on)
        _ON['off'] = Probe(wanted=WANTED)
    p = copy.copy(_ON['p' if on else 'off'])
    p.maps = {i: {} for i in p.map_ids.values()}
    p.calls, p.handlers, p.logs, p.wars = [], {}, [], set()
    return p


def tearDownModule():
    _ON.clear()


class KitOps(unittest.TestCase):
    def reaches(self, p, start, stops, **kw):
        self.assertIn(p.run(start, stops, **kw), stops | {kw.get('before_op')})

    def test_sabotage_cast_path_runs_to_the_cast(self):
        p = probe(True)
        fac, leader, base = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(posx=0, posy=0)
        p.wars = {frozenset({fac, leader})}
        army = Obj(owner=fac, posx=100, posy=0, isMilitia=False)
        m = lambda n: p.maps[p.map_ids[n]]
        m('bkv')[fac], m('bcgt')[fac], m('bcdpa')[army] = 1, 300.0, 305.0
        p.setup('_bk_kit_sabotage', lst=[Obj(id='MGearSabotage', hasBeenUsed=False)], t=400.0, fac=fac, kl=leader,
                kbe=base, kz=Obj(), state=Obj(time=400.0, armies=[army]))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=400.0)))
        self.reaches(p, 'kg_go', {'kg_end'}, before_op='MakeEnum')

    def test_sabotage_block_exists_only_with_the_switch(self):
        self.assertIn('kg_go', probe(True).frames['build_ops']['fb'].labels)
        self.assertNotIn('kg_go', probe(False).frames['build_ops']['fb'].labels)

    def test_base_drop_skips_the_supply_gate_only_with_the_switch(self):
        for on, stop in ((True, 'cb_go'), (False, 'emerg2')):
            with self.subTest(on=on):
                p = probe(on)
                p.setup('build_sdrop', cbz=Obj(), cdc=False, cn=3, csum=0.9)
                self.assertEqual(p.run('cb_lg', {'cb_go', 'emerg2'}), stop)


if __name__ == '__main__':
    unittest.main()
