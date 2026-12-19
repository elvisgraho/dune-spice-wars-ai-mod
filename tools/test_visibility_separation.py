"""Visibility separation contract tests (§4): altering hidden orders, private reserve maps, internal claims,
unseen troop positions, and hidden rival siege progress must leave public outputs (`pub=True` Hegemony slots /
`bkdh`, `chfin` / `chlim`, and an uninformed viewer's `DigestBuilder` output) unchanged, while preserving
documented public Peaceful Annexations (`Structure.capture.captures`).

Contract checks only: no tuning or ranking assertions."""
import unittest

from campaign_probe import Obj, Probe
from test_emitted_sections_run import Arr
from steer.digest import DigestBuilder
from steer.model import Limits
from steer.world import Ownership
from rules.bkstate import ROUTE_HEG
from rules.hegfinish import PA_KIND, VH_CAPS, VH_FREE, VH_LIVE, VH_PKM, VH_UIDS, VH_VALS, VH_VIL, VH_WEAK
from rules.thresholds import ACTION, MILITARY, T_STRUCT


class DigestVisibilitySeparation(unittest.TestCase):
    def test_private_or_other_viewer_bthreat_does_not_leak_into_digest(self):
        def make():
            b = DigestBuilder('Atreides', Limits(), Ownership())
            b.observe({'e': 'bthreat', 'f': 'Atreides', 'g': 10.0, 'eta': 500.0})
            b.observe({'e': 'bthreat', 'f': 'Harkonnen', 'g': 10.0, 'eta': 400.0})
            return b

        base, mut = make(), make()
        mut.observe({'e': 'bthreat', 'f': 'Harkonnen', 'g': 20.0, 'eta': 5.0, 'pub': False})
        mut.observe({'e': 'bthreat', 'f': 'Fremen', 'g': 20.0, 'eta': 3.0, 'viewer': 'Harkonnen'})
        mut.observe({'e': 'bthreat', 'f': 'Corrino', 'g': 20.0, 'eta': 2.0, 'pub': False})

        db = base.build({'left': 2, 'rleft': 3, 'locked': []}, [])
        dm = mut.build({'left': 2, 'rleft': 3, 'locked': []}, [])
        self.assertEqual(db['threat'], dm['threat'])
        self.assertEqual(db['rules']['victims'], ['Harkonnen'])
        self.assertEqual(dm['rules']['victims'], ['Harkonnen'])

        # A bthreat explicitly addressed to this viewer IS accepted.
        mut.observe({'e': 'bthreat', 'f': 'Fremen', 'g': 20.0, 'eta': 9.0, 'viewer': 'Atreides'})
        dm2 = mut.build({'left': 2, 'rleft': 3, 'locked': []}, [])
        self.assertEqual(dm2['threat']['leader'], 'Fremen')


class ChoamPublicVisibility(unittest.TestCase):
    def _run_choam(self, sres, held_sol):
        p = Probe.shared()
        frame = p.frames['build_choam_tick']
        us = Obj(kind='Smugglers', mainBase=Obj(), shares=200.0, sol=1000.0, net=20.0,
                 aiController=Obj(resourceManager=Obj()))
        state = Obj(time=100.0, factions=Arr([us]),
                    choamMarket=Obj(totalShares=1000, openShares=400, minorHousesShares=400))
        by_name = {
            'logic.state.ChoamMarket.isMarketOpen': lambda m: True,
            'logic.state.ChoamMarket.getHolder': lambda m, f: f,
            'logic.state.ChoamMarket.getFactionSharesRatio': lambda m, f: f['shares'] / 1000.0,
            'logic.state.ChoamMarket.getShareBuyPrice': lambda m, f: 40.0,
            'logic.state.ChoamMarket.getShareSellPrice': lambda m, f: 25.0,
            'logic.state.ChoamMarket.getTimeToNextTransaction': lambda m, f, sign: 0.0,
            'logic.state.ChoamMarket.checkBuyShares': lambda m, n, f, ref: 1,
            'logic.state.ChoamMarket.buyShares': lambda m, n, f, ref: 16,  # refuse: keep sol untouched
            'logic.ai.ResourceManager.getReservedResources': lambda rm, k, prio: sres,
            'ent.Faction.get_mainBase': lambda f: f['mainBase'],
            'ent.Faction.getResource': lambda f, i: f['shares'] if i == 46 else f['sol'],
            'ent.Faction.getCachedResNetProd': lambda f, i: f['net'],
        }
        p.setup('build_choam_tick')
        p.logs = []
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        if held_sol > 0:
            p.maps[p.map_ids['rvc']][us] = {'Solari': held_sol}
            p.maps[p.map_ids['rvt']][us] = {'Solari': 100.0}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.regs.update({0: Obj(), 1: 1.0})
        stop = p.run(0, {'end'})
        self.assertEqual(stop, 'end')
        return p.maps[p.map_ids['chfin']].get(us), p.maps[p.map_ids['chlim']].get(us)

    def test_chfin_and_chlim_ignore_reserved_solari(self):
        base = self._run_choam(sres=0.0, held_sol=0.0)
        mut = self._run_choam(sres=900.0, held_sol=900.0)
        self.assertIsNotNone(base[0])
        self.assertEqual(base, mut)


class HegemonyPublicVisibility(unittest.TestCase):
    def _run_heg(self, *, mutate=False, with_pa=False):
        p = Probe.shared()
        frame = p.frames['build_bkill_tick']
        enemy = Obj(kind='Harkonnen')
        army = Obj(posx=2990.0 if mutate else 0.0, posy=0.0, harvestComponent=None)
        ord_list = []
        v_neu = Obj(__uid=11, owner=None, posx=3000.0, posy=0.0, siege=None, capture=None,
                    traits={}, attackable=True, mainBase=False)
        v_enm = Obj(__uid=22, owner=enemy, posx=600.0, posy=0.0,
                    siege=Obj(isUnderSiege=False, occupier=None, progress=0.0, kind=None),
                    capture=None, traits={}, attackable=True, mainBase=False)
        if mutate:
            v_enm['siege'] = Obj(isUnderSiege=True, occupier=None, progress=0.9, kind='Annex')
            ord_list.append(Obj(type=MILITARY, phase=ACTION, targetType=T_STRUCT,
                                units=Arr([army]), siegeAction='Annex', target=v_enm))
        if with_pa:
            v_neu['capture'] = Obj(entry=Obj(startTime=70.0, duration=150.0))

        us = Obj(kind='Atreides', base=Obj(posx=0.0, posy=0.0, mainBase=True),
                 h=18000.0, au=300.0, inf=200.0, prod=100.0, aprod=10.0,
                 armies=Obj(array=Arr([army])),
                 aiController=Obj(aiOrders=Obj(orders=Arr(ord_list))))
        state = Obj(time=100.0, factions=Arr([us, enemy]), villages=Arr([v_neu, v_enm]), spiceReport=None)
        p.setup('build_bkill_tick')
        p.logs = []
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[frame['cx'].global_of('$Data')] = Obj(ability=Obj(byId={'PeacefullyAnnex': Obj(id='PeacefullyAnnex')}))
        if mutate:
            # Private reserves and weak-candidate cache must affect own view only, never public view.
            for rmap in ('cnres', 'wrsv', 'brsv'):
                p.maps[p.map_ids[rmap]][us] = 9999.0
            p.maps[p.map_ids[VH_WEAK]][us] = {v_enm: 100.0}

        by_name = {
            'Game.isVictoryAvailable': lambda g, v: True,
            'ent.Faction.get_mainBase': lambda f: f.get('base'),
            'ent.Faction.getResource': lambda f, i: f['h'] if i == 7 else (f['au'] if i == 6 else (f['inf'] if i == 10 else 0.0)),
            'ent.Faction.getCachedResNetProd': lambda f, i: f['prod'] if i == 7 else (f['aprod'] if i == 6 else 0.0),
            'ent.Faction.getVillages': lambda f: Arr([Obj() for _ in range(9)]),
            'ent.Faction.get_hegemonyData': lambda f: None,
            'ent.Faction.isInVisibleCell': lambda f, e: False,
            'ent.Entity.get_zone': lambda e: Obj(),
            'ent.Entity.canBeAttacked': lambda e, f: e.get('attackable', True),
            'ent.Zone.getDistanceToPlayerBase': lambda z, f, n: 9,
            'logic.faction.$AbilityManager.isAbilityForFaction': lambda ab, f: f.get('kind') == 'Atreides',
            'logic.ai.AIOrder.getTarget': lambda o: o['target'],
            'ent.comp.CaptureComponent.get': lambda cc, f, k: cc.get('entry') if (f is us and k == PA_KIND) else None,
            'ent.comp.SiegeComponent.getOccupierFaction': lambda sg: us if mutate else None,
            'ent.comp.SiegeComponent.getOccupationActionCost': lambda sg, k, n, f: Arr([Obj(qty=120.0)]),
            'ent.comp.SiegeComponent.getOccupationActionKind': lambda sg: sg.get('kind'),
            'ent.comp.SiegeComponent.getOccupationActionProgress': lambda sg: sg.get('progress', 0.0),
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        helpers = p.frame['helpers']
        for name, fn in (('eta', lambda f, a, b: ((a['posx'] - b['posx']) ** 2 + (a['posy'] - b['posy']) ** 2) ** 0.5 / 10.0),
                         ('forecast', lambda *a: 0.1 if mutate else 2.0),
                         ('joint', lambda *a: 500.0 if mutate else 0.0),
                         ('field', lambda *a: None)):
            if name in helpers:
                p.handlers[helpers[name]] = fn
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        stop = p.run(0, {'end'})
        self.assertEqual(stop, 'end')
        ids = p.map_ids
        return {
            'fin': p.maps[ids[ROUTE_HEG]].get(us),
            'free': p.maps[ids[VH_FREE + 'p']].get(us),
            'pkm': p.maps[ids[VH_PKM + 'p']].get(us, 0),
            'caps': [p.maps[ids[m + 'p']].get(us) for m in VH_CAPS],
            'uids': [p.maps[ids[m + 'p']].get(us) for m in VH_UIDS],
            'vils': [v['__uid'] if (v := p.maps[ids[m + 'p']].get(us)) is not None else None for m in VH_VIL],
            'vals': [p.maps[ids[m + 'p']].get(us) for m in VH_VALS],
            'live': [p.maps[ids[m + 'p']].get(us) for m in VH_LIVE],
        }

    def test_public_hegemony_output_unchanged_by_private_state_and_hidden_siege(self):
        base = self._run_heg(mutate=False)
        mut = self._run_heg(mutate=True)
        self.assertEqual(base, mut)

    def test_public_peaceful_annexation_remains_visible(self):
        out = self._run_heg(mutate=False, with_pa=True)
        self.assertEqual(out['uids'][0], 11)
        self.assertEqual(out['live'][0], 1)
        self.assertEqual(out['pkm'] & 1, 1)


if __name__ == '__main__':
    unittest.main()
