"""RS_DEAD_RETREAT (rules/orders.py empty-resupply) and CAP_YIELD (rules/tasks.py capture observer): the default build
(switch off) emits none of either section, and the build with them on emits it. Smoke only: whether a retreat's
Resupply to a dead structure should be issued, and which Patrol order a campaign member leaves, are judged in a live
match (`mod log --strict`: no "repeatedly cancelled in Waiting" / capture-overlap findings), not here.
AIMOD_TEST_BOOT picks the boot."""
import contextlib
import copy
import unittest
from unittest.mock import patch

from campaign_probe import Probe

_ON = {}


@contextlib.contextmanager
def both_on():
    with patch('rules.orders.RS_DEAD_RETREAT', True), patch('rules.tasks.CAP_YIELD', True):
        yield


@contextlib.contextmanager
def muster_on():
    with patch('rules.bkcamp.muster.MU_DEAD_STAGE', True):
        yield


def probe(on):
    if not on:
        return Probe(wanted=set(Probe.WANTED) | {'build_empty_resupply'})
    if 'p' not in _ON:
        _ON['p'] = Probe(wanted=set(Probe.WANTED) | {'build_empty_resupply'}, build=both_on)
    return copy.copy(_ON['p'])


def tearDownModule():
    _ON.clear()


def labels(p, name):
    return [str(x) for x in p.frames[name]['fb'].labels]


class OrderThrash(unittest.TestCase):
    def test_switch_off_emits_none_of_it(self):
        off, on = probe(False), probe(True)
        self.assertNotIn('rd_dead', labels(off, 'build_empty_resupply'))
        self.assertIn('rd_dead', labels(on, 'build_empty_resupply'))
        self.assertFalse(any(x.startswith('cy') for x in labels(off, '_observe_capture')))
        self.assertTrue(any(x.startswith('cy') for x in labels(on, '_observe_capture')))

    def test_muster_dead_stage_label(self):
        off = Probe(wanted=set(Probe.WANTED))
        on = Probe(wanted=set(Probe.WANTED), build=muster_on)
        self.assertNotIn('mu_mv', labels(off, '_emit_muster'))
        self.assertIn('mu_mv', labels(on, '_emit_muster'))


if __name__ == '__main__':
    unittest.main()
