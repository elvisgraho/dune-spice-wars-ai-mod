"""Contract and regression tests for Hegemony finish public Authority ledger and negative-income math
(`tools/rules/hegfinish.py`, `tools/rules/hegledger.py`).

Checks pure invariants only (no tuned gameplay thresholds or ranking assertions):
1. Public Authority ledger (`VH_STK`) debits non-PA military captures when village ownership changes
   publicly (using `lastCaptureCost + lastCaptureNoRefund` with `_annex_cost` fallback), without
   debiting pre-existing scan-1 villages or double-debiting on later scans.
2. Public Authority ledger drains below 0 under negative Authority net production, and positive
   Authority deficits with `aprod <= 0` yield unreachable `VH_BIG` waits (never `0.01`-clamped waits).
3. Aborted Peaceful Annexations refund `VH_STK` and clear `VH_PAID`, so a retry debits cleanly and
   a completed Peaceful Annexation never double-debits on ownership transfer.
4. `_tail` clamps negative Authority production to 0 so an affordable capture with `aprod < 0` never
   subtracts Hegemony and pushes `fin` / `fr` past `fin0`.
"""
import unittest

from campaign_probe import Obj, Probe
from test_emitted_sections_run import Arr
from rules.bkstate import DAY, ROUTE_HEG
from rules.hegfinish import (
    PA_KIND, VH_BIG, VH_CAPS, VH_OWNM, VH_PAID, VH_STK, VH_T,
)


class HegemonyLedgerAndFinishAccuracy(unittest.TestCase):
    def _make_probe(self, us, villages, *, cost=100.0, t0=100.0, is_pa_faction=False):
        p = Probe.shared()
        frame = p.frames['build_bkill_tick']
        state = Obj(time=t0, factions=Arr([us]), villages=Arr(villages), spiceReport=None)
        p.setup('build_bkill_tick')
        p.logs = []
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[frame['cx'].global_of('$Data')] = Obj(ability=Obj(byId={'PeacefullyAnnex': Obj(id='PeacefullyAnnex')}))

        by_name = {
            'Game.isVictoryAvailable': lambda g, v: True,
            'ent.Faction.get_mainBase': lambda f: f.get('base'),
            'ent.Faction.get_abilities': lambda f: None,
            'ent.Faction.getResource': lambda f, i: f['h'] if i == 7 else (f['au'] if i == 6 else (f['inf'] if i == 10 else 0.0)),
            'ent.Faction.getCachedResNetProd': lambda f, i: f['prod'] if i == 7 else (f['aprod'] if i == 6 else 0.0),
            'ent.Faction.getVillages': lambda f: Arr([Obj() for _ in range(9)]),
            'ent.Faction.get_hegemonyData': lambda f: None,
            'ent.Faction.isInVisibleCell': lambda f, e: False,
            'ent.Entity.get_zone': lambda e: Obj(),
            'ent.Entity.canBeAttacked': lambda e, f: True,
            'ent.Zone.getDistanceToPlayerBase': lambda z, f, n: 9,
            'ent.Structure.hasUWHeadquarters': lambda s, f: False,
            'logic.faction.$AbilityManager.isAbilityForFaction': lambda ab, f: is_pa_faction,
            'ent.comp.CaptureComponent.get': lambda cc, f, k: cc.get('entry') if (f is us and k == PA_KIND) else None,
            'ent.comp.SiegeComponent.getOccupierFaction': lambda sg: None,
            'ent.comp.SiegeComponent.getOccupationActionCost': lambda sg, k, n, f: Arr([Obj(qty=cost)]),
            'ent.comp.SiegeComponent.getOccupationActionKind': lambda sg: None,
            'ent.comp.SiegeComponent.getOccupationActionProgress': lambda sg: 0.0,
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        helpers = p.frame['helpers']
        for name, fn in (('eta', lambda f, a, b: 10.0),
                         ('forecast', lambda *a: 2.0),
                         ('joint', lambda *a: 0.0),
                         ('field', lambda *a: None)):
            if name in helpers:
                p.handlers[helpers[name]] = fn
        return p, state

    def _tick(self, p, us, state, t):
        state['time'] = t
        p.setup('build_bkill_tick')
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        self.assertEqual(p.run(0, {'end'}), 'end')

    def _make_faction(self, *, kind='Fremen', h=20000.0, au=300.0, prod=50.0, aprod=0.0):
        return Obj(kind=kind, base=Obj(posx=0.0, posy=0.0, mainBase=True),
                   h=h, au=au, inf=200.0, prod=prod, aprod=aprod,
                   armies=Obj(array=Arr([Obj(posx=0.0, posy=0.0, harvestComponent=None)])),
                   aiController=Obj(aiOrders=Obj(orders=Arr([]))))

    def test_public_ledger_debits_military_capture_on_ownership_change_without_double_debit(self):
        us = self._make_faction(au=300.0, aprod=0.0)
        v_start = Obj(__uid=1, owner=us, posx=100.0, posy=0.0, siege=Obj(), capture=None,
                      factionData=Obj(map={us: Obj(lastCaptureCost=90.0, lastCaptureNoRefund=10.0)}),
                      traits={}, attackable=True, mainBase=False)
        v_cap = Obj(__uid=2, owner=None, posx=200.0, posy=0.0, siege=Obj(), capture=None,
                    factionData=Obj(map={us: Obj(lastCaptureCost=160.0, lastCaptureNoRefund=20.0)}),
                    traits={}, attackable=True, mainBase=False)
        v_fb = Obj(__uid=3, owner=None, posx=300.0, posy=0.0, siege=Obj(), capture=None,
                   factionData=None, traits={}, attackable=True, mainBase=False)
        p, state = self._make_probe(us, [v_start, v_cap, v_fb], cost=100.0)
        ids = p.map_ids

        # Scan 1: starting village is recorded in VH_OWNM without debiting VH_STK.
        self._tick(p, us, state, 100.0)
        self.assertAlmostEqual(p.maps[ids[VH_STK]][us], 300.0)
        self.assertIn(v_start, p.maps[ids[VH_OWNM]][us])

        # Scan 2: v_cap captured militarily -> debits lastCaptureCost + lastCaptureNoRefund (180).
        v_cap['owner'] = us
        self._tick(p, us, state, 100.0 + VH_T)
        self.assertAlmostEqual(p.maps[ids[VH_STK]][us], 120.0)

        # Scan 3: steady ownership -> no double-debit.
        self._tick(p, us, state, 100.0 + 2 * VH_T)
        self.assertAlmostEqual(p.maps[ids[VH_STK]][us], 120.0)

        # Scan 4: v_fb captured without factionData -> falls back to _annex_cost (100).
        v_fb['owner'] = us
        self._tick(p, us, state, 100.0 + 3 * VH_T)
        self.assertAlmostEqual(p.maps[ids[VH_STK]][us], 20.0)

    def test_public_ledger_drains_under_negative_income_and_blocks_unaffordable_wait(self):
        us = self._make_faction(au=10.0, aprod=-2.0)
        v1 = Obj(__uid=11, owner=None, posx=100.0, posy=0.0, siege=Obj(), capture=None,
                 factionData=None, traits={}, attackable=True, mainBase=False)
        p, state = self._make_probe(us, [v1], cost=100.0)
        ids = p.map_ids

        self._tick(p, us, state, 100.0)
        self.assertAlmostEqual(p.maps[ids[VH_STK]][us], 10.0)
        cap_days = (p.maps[ids[VH_CAPS[0] + 'p']][us] - 100.0) / DAY
        self.assertGreaterEqual(cap_days, VH_BIG)

        # After 10 game days at -2/day, public ledger drains below 0 to -10.
        self._tick(p, us, state, 100.0 + 10.0 * DAY)
        self.assertAlmostEqual(p.maps[ids[VH_STK]][us], -10.0)

    def test_aborted_peaceful_annexation_refunds_ledger_and_recharges_on_retry(self):
        us = self._make_faction(kind='Atreides', au=300.0, aprod=0.0)
        v1 = Obj(__uid=21, owner=None, posx=200.0, posy=0.0, siege=Obj(),
                 capture=Obj(entry=Obj(startTime=90.0, duration=150.0)),
                 factionData=None, traits={}, attackable=True, mainBase=False)
        p, state = self._make_probe(us, [v1], cost=120.0, is_pa_faction=True)
        ids = p.map_ids

        # Scan 1: running PA debits 120 and records cost in VH_PAID.
        self._tick(p, us, state, 100.0)
        self.assertAlmostEqual(p.maps[ids[VH_STK]][us], 180.0)
        self.assertIn(v1, p.maps[ids[VH_PAID]][us])

        # Scan 2: PA aborts (capture cleared, village still neutral) -> refunded and cleared from VH_PAID.
        v1['capture'] = None
        self._tick(p, us, state, 100.0 + VH_T)
        self.assertAlmostEqual(p.maps[ids[VH_STK]][us], 300.0)
        self.assertNotIn(v1, p.maps[ids[VH_PAID]][us])

        # Scan 3: PA restarted on same village -> debited cleanly again.
        v1['capture'] = Obj(entry=Obj(startTime=150.0, duration=150.0))
        self._tick(p, us, state, 100.0 + 2 * VH_T)
        self.assertAlmostEqual(p.maps[ids[VH_STK]][us], 180.0)

        # Scan 4: PA completes (village owned) -> clears VH_PAID without double-debiting.
        v1['owner'] = us
        v1['capture'] = None
        self._tick(p, us, state, 100.0 + 3 * VH_T)
        self.assertAlmostEqual(p.maps[ids[VH_STK]][us], 180.0)
        self.assertNotIn(v1, p.maps[ids[VH_PAID]][us])

    def test_negative_authority_income_tail_never_slows_finish_past_fin0(self):
        # prod=10/d, aprod=-2/d: without clamping _tail's Authority-bought rate at >= 0,
        # rate = -2 * 600 / 100 = -12/d exceeds prod=10/d and drives fin to ETA_MAX >> fin0.
        us = self._make_faction(h=28000.0, au=150.0, prod=10.0, aprod=-2.0)
        v1 = Obj(__uid=31, owner=None, posx=100.0, posy=0.0, siege=Obj(), capture=None,
                 factionData=None, traits={}, attackable=True, mainBase=False)
        v2 = Obj(__uid=32, owner=None, posx=200.0, posy=0.0, siege=Obj(), capture=None,
                 factionData=None, traits={}, attackable=True, mainBase=False)
        p, state = self._make_probe(us, [v1, v2], cost=100.0)
        ids = p.map_ids

        self._tick(p, us, state, 100.0)
        fin = p.maps[ids[ROUTE_HEG]][us]
        fin0 = p.maps[ids['vhfin0']][us]
        self.assertLess(fin, fin0)


if __name__ == '__main__':
    unittest.main()
