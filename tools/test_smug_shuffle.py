"""Contract and smoke tests for Smugglers Arkanim / army-shuffle fixes (`rules/bkcamp/capkeep.py`, `muster.py`, `vstrike.py`).

Verifies:
1. `ff_gather_point` / `nearest_nodrain_struct` anchors the capture gathering point to our own no-drain structure nearest
   `ffv` (not `stg` nearest `be`, and skipping enemy-zone UHQs).
2. `pillage_order_on` and `_pillaging` stop `muster.py` from hijacking our own Pillage raid or Pillage occupation as `ffv`,
   while keeping our own Liberate / Annex capture.
3. `siege_ours` at `ffg_p` keeps `ffgo` True after `FOOT_GO` expires while we still besiege or occupy `ffv`.
4. `vs_power` keeps an already-launched village strike above `VS_KEEP_K` (1.0x H) against minor jitter, while still
   refusing pre-launch entry below `BK_PRESS` (1.2x H) and aborting post-launch when outnumbered (< 1.0x H)."""
import unittest

from campaign_probe import Obj, Probe
from rules import bkstate as bks
from rules.common import MILITARY
from rules.bkcamp.muster import BC_FF_MIL


class Arr(list):
    """An ArrayObj stand-in: Reflect.field(it, 'array') returns the backing list."""

    def get(self, name):
        return self if name == 'array' else None


class CaptureGatherAndPillageGuard(unittest.TestCase):
    """Gathering point anchor, Pillage raid exclusion, and active-siege `ffgo` retention in `muster.py`."""

    def test_gather_point_anchors_to_nearest_own_nodrain_struct(self):
        fac, foe = Obj(kind='Smugglers'), Obj(kind='Atreides')
        far_stg = Obj(posx=853, posy=1551, zone=Obj(owner=fac, id=1))
        near_own = Obj(posx=1090, posy=1411, zone=Obj(owner=fac, id=2))
        uhq_hostile = Obj(posx=1005, posy=1257, zone=Obj(owner=foe, id=3))
        fac['structures'] = Arr([far_stg, near_own, uhq_hostile])
        ffv = Obj(posx=1005, posy=1257)
        p = Probe.shared()
        p.setup('_emit_muster', vsm=False, vs2=False, fftu=0.0, ffjc=0.0, ffv=ffv, stg=far_stg, zero=0.0, t=100.0, fac=fac)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0), world=Obj()))
        by_name = {'world.World.getZoneAt': lambda w, x, y: Obj(owner=None, id=0),
                   'logic.state.State.areAtPeace': lambda st, a, b: False,
                   'ent.Object.hasAttribute': lambda o, k, f, fa: False}
        p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
        self.assertIn(p.run('fs_go', {'ffg_k', 'ffg_d'}), {'ffg_k', 'ffg_d'})
        self.assertEqual(p.regs[p.frame['gpx']], 1090)
        self.assertEqual(p.regs[p.frame['gpy']], 1411)

    def test_pillage_order_and_occupation_never_hijacked_as_capture(self):
        fac = Obj(kind='Smugglers')
        yein = Obj(posx=696, posy=1667, siege=Obj())
        yein_occ = Obj(posx=696, posy=1667, siege=Obj(occKind='Pillage'))
        arkan_lib = Obj(posx=1005, posy=1257, siege=Obj(occKind='Liberate'))
        pill_ord = Obj(type=(MILITARY,), siegeAction='Pillage', target=yein)
        cases = (
            ('pillage raid besieging', yein, fac, None, [pill_ord], 'ffl'),
            ('pillage occupation', yein_occ, None, fac, [], 'ffl'),
            ('our liberate capture kept', arkan_lib, fac, None, [], 'ffl_pay'),
        )
        for label, s, bf, of, orders, want in cases:
            with self.subTest(label=label):
                p = Probe.shared()
                p.setup('_emit_muster', fac=fac, t=300.0, vsm=True, ffc=s, ffs=s, ffbf=bf, ffof=of, orders=orders)
                self.assertEqual(p.run('ffl_oc', {'ffl', 'ffl_pay', 'ffl_nb'}), want)

    def test_siege_ours_keeps_ffgo_true_after_foot_go_expires(self):
        fac = Obj(kind='Smugglers')
        cases = (
            ('occupier', Obj(occupier=fac), 'ffg_d'),
            ('besieging', Obj(besiegingFaction=fac), 'ffg_d'),
            ('no siege expired', Obj(), 'ffg_k'),
        )
        for label, sg, want in cases:
            with self.subTest(label=label):
                ffv = Obj(posx=1005, posy=1257, siege=sg)
                p = Probe.shared()
                p.setup('_emit_muster', fac=fac, t=300.0, vsm=False, ffv=ffv, be=None, ffgo=True, gpq=0.0)
                p.maps[p.map_ids[bks.FOOT_GO]][ffv] = 0.0  # expired (> BC_FF_GO_T)
                self.assertEqual(p.run('ffg_p', {'ffg_d', 'ffg_k'}), want)
                if want == 'ffg_d':
                    self.assertTrue(p.regs[p.frame['ffgo']])

    def test_vstrike_post_launch_keep_bar_hysteresis(self):
        us, partner, leader = Obj(kind='Smugglers'), Obj(kind='Harkonnen'), Obj(kind='Atreides')
        village = Obj(posx=1005, posy=1257, owner=leader)
        t = 300.0
        threat = 500000.0
        h_total = threat + BC_FF_MIL  # 650k; entry bar 1.2x = 780k, post-launch keep bar 1.0x = 650k
        cases = (
            ('pre-launch under 1.2x refused', False, 400000.0, 300000.0, 0.0, 'ff_d'),
            ('post-launch 1.08x kept', True, 400000.0, 0.0, 300000.0, 'ff_ok'),
            ('post-launch outnumbered aborted', True, 400000.0, 0.0, 0.0, 'ff_d'),
        )
        for label, launched, own_pw, p_free, p_arr, want in cases:
            with self.subTest(label=label):
                army = Obj(posx=1005, posy=1257, power=own_pw, free=True)
                p = Probe.shared()
                p.setup('_emit_muster', fac=us, st=Obj(factions=Arr([us, partner, leader])), t=t, vsm=True, att=True,
                        ffv=village, be=village, my=[army], mlen=1, orders=[], bcmc={}, zero=0.0,
                        ffp=0.0, ffh=0.0, ffq=0.0, ffjc=0.0, fftu=0.0, ffnf=0.0, ffrf=0.0, ffwy=0)
                m = p.map_ids
                p.wars = {frozenset({us, leader}), frozenset({partner, leader})}
                p.maps[m[bks.VS_VIL]][leader] = village
                p.maps[m[bks.VS_MEM[0]]][partner], p.maps[m[bks.VS_MEM[1]]][partner] = village, t - 2.0
                if p_free > 0:
                    p.maps[m[bks.VS_FREE[0]]][partner], p.maps[m[bks.VS_FREE[1]]][partner], p.maps[m[bks.VS_FREE[2]]][partner] = p_free, village, t - 2.0
                if p_arr > 0:
                    p.maps[m[bks.VS_ARR[0]]][partner], p.maps[m[bks.VS_ARR[1]]][partner], p.maps[m[bks.VS_ARR[2]]][partner] = p_arr, village, t - 2.0
                if launched:
                    p.maps[m[bks.FOOT_GO]][village] = t - 10.0
                p.handlers[p.frame['helpers']['threat']] = lambda f, e, r: threat
                p.handlers[p.frame['helpers']['owner_pw']] = lambda f, e: 0.0
                p.handlers[p.frame['helpers']['cover']] = lambda *a: 0.0
                self.assertEqual(p.run('ffl_h', {'ff_ok', 'ff_d'}), want)
                self.assertAlmostEqual(p.regs[p.frame['ffh']], h_total)
