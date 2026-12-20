"""Contract tests for the three base-kill fixes:
1. `rules/research.py`: `KEYS[10]` (`Unlock_EquipmentSlot`) resolves the 2nd-equipment-slot tech for all 7 factions,
   and `_campaign_request` ladders `KEYS[10]` before `KEYS[0]` with `dl = 0` when `REAL_ETA` is absent or `>= ETA_MAX`.
2. `rules/bkstate.py` + `rules/bkill.py`: `ROUTES_RAW` (`bkenr`) records the raw `0..7` enabled-victory bitmask before
   `ROUTES_ON` (`bken`)'s all-on fallback (`bken == 7`, `bkenr == 0` when all three routes are blocked).
3. `rules/victory.py`: proactive 1-by-1 base-kill targeting works in Domination-only (`bkenr == 0`) AND when all
   victories are enabled (`bkenr == 7`, no leader or leading without a rival), sticks to a living target down to
   `PROACTIVE_KEEP`, switches immediately on elimination, and allows `press` against CHOAM/Governor leaders when ready.
4. `rules/peace.py`: `_active_bk_campaign` blocks `peel` and non-main-base `pbs` bypasses during an active base-kill
   campaign (`bkv >= 2`, `vtgt == sender`, `PHASE >= 1`), while still delegating to vanilla if our own main base is
   besieged."""
import unittest

from campaign_probe import Obj, Probe
from rules import bkstate as bks
from rules.army import CP_RES
from rules.bkcamp.shared import ATB_TRUCE_NODRAIN
from rules.pairs import PD_EVICT_T, PK_BKWAR, ST_LEADER
from rules.research import KEYS, candidates, factions
from rules.thresholds import CH_FINISH, CH_LIMIT, CH_LOT, RES_FUEL
from rules.victory import (
    PROACTIVE_MIN_STRUCTS, PROACTIVE_START, VK_EH, VK_EJ, VK_ET, VK_FLOORL, VK_L0, VK_T0, VP_ASM_D,
)


class Arr(list):
    """An ArrayObj stand-in: Reflect.field(it, 'array') returns itself."""

    def get(self, name):
        return self if name == 'array' else None


def _fresh():
    p = Probe.shared()
    p.maps = {i: {} for i in p.map_ids.values()}
    p.logs = []
    p.wars = set()
    p.handlers = {}
    return p


def _armies(n):
    return Obj(array=Arr([Obj(isMilitia=False, isDead=False, harvestComponent=None) for _ in range(n)]))


def _structs(n):
    return Obj(array=Arr([Obj() for _ in range(n)]))


class ResearchCampaignEquipSlotTests(unittest.TestCase):
    def test_keys_10_resolves_second_equipment_slot_for_all_seven_factions(self):
        want = {
            'Atreides': ['ArmyLogistics'],
            'Corrino': ['ImperialCommand'],
            'Ecaz': ['ArmyLogistics'],
            'Fremen': ['StalwartAlliance'],
            'Harkonnen': ['BloodCommand'],
            'Smugglers': ['IndustrialScavenging'],
            'Vernius': ['WaterBatteries'],
        }
        self.assertEqual(set(factions()), set(want))
        for fac, expected in want.items():
            got = [t for t, _ in candidates(fac, KEYS[10])]
            self.assertEqual(got, expected, fac)
            self.assertNotIn('SurvivalTraining', got, fac)

    def _run_rsteer(self, fac_kind, scores, real_eta, *, dfuel=False, res_prod=None):
        p = _fresh()
        fac = Obj(kind=fac_kind)
        ld = Obj(kind='Harkonnen')
        st = Obj(time=100.0)
        p.setup('build_research_steer')
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)
        p.handlers = {
            p.frame['hs'].findex.value: lambda *a: scores,
            ids['haxe.ds.StringMap.get']: lambda m, k: m.get(k),
            ids['haxe.ds.StringMap.set']: lambda m, k, v: m.__setitem__(k, v),
            ids['ent.Faction.get_developments']: lambda f: Obj(),
            ids['logic.faction.Developments.getDevelopmentDuration']: lambda d, k: 8.0,
            ids['logic.faction.Developments.getDevProgress']: lambda d, k: 0.0,
        }
        if 'ent.Faction.getCachedResNetProd' in ids:
            p.handlers[ids['ent.Faction.getCachedResNetProd']] = (
                (lambda f, i: res_prod.get(i, 10.0)) if res_prod is not None else (lambda f, i: 10.0))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=st))
        if dfuel:
            p.maps[p.map_ids['dfuel']][fac] = 1
        p.maps[p.map_ids['bkv']][fac] = 2
        p.maps[p.map_ids[bks.V_TGT]][fac] = ld
        if real_eta is not None:
            p.maps[p.map_ids[bks.REAL_ETA]][ld] = real_eta
        p.maps[p.map_ids['vkdy']][fac] = 10.0
        p.regs.update({0: [], 1: fac, 2: None, 3: None})
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p, fac

    def test_keys_11_resolves_fusion_plant_and_cap_requests_for_dfuel(self):
        want = {
            'Atreides': ['DefenseSystems'],
            'Corrino': ['DefenseSystems'],
            'Ecaz': ['InspiringStandart'],
            'Fremen': [],
            'Harkonnen': ['DefenseSystems'],
            'Smugglers': ['IndustrialScavenging'],
            'Vernius': ['DefenseSystems'],
        }
        self.assertEqual(set(factions()), set(want))
        for fac_name, expected in want.items():
            self.assertEqual([t for t, _ in candidates(fac_name, KEYS[11])], expected, fac_name)
        # dfuel set + FuelCell net prod < 5 (even before CP-capped): _cap_request asks for KEYS[11]
        scores = Obj({'SurvivalTraining': 0.0, 'DefenseSystems': 0.0})
        p, fac = self._run_rsteer('Corrino', scores, None, dfuel=True, res_prod={CP_RES: 10.0, RES_FUEL: 0.0})
        self.assertEqual(p.maps[p.map_ids['rrt_cap']].get(fac), 100.0)
        self.assertEqual(p.maps[p.map_ids['rrk_cap']].get(fac), 11.0)
        # CP-capped with stage-0 Command Post (CalltoArms) still unresearched: stage 0 wins first
        scores_both = Obj({'SurvivalTraining': 0.0, 'CalltoArms': 0.0, 'DefenseSystems': 0.0})
        p, fac = self._run_rsteer('Corrino', scores_both, None, dfuel=True, res_prod={CP_RES: 2.0, RES_FUEL: 0.0})
        self.assertEqual(p.maps[p.map_ids['rrk_cap']].get(fac), 5.0)
        # CP-capped after CalltoArms researched: requests KEYS[11] before HighCommand
        p, fac = self._run_rsteer('Corrino', scores, None, dfuel=True, res_prod={CP_RES: 2.0, RES_FUEL: 0.0})
        self.assertEqual(p.maps[p.map_ids['rrk_cap']].get(fac), 11.0)
        # FuelCell net prod >= 5 or dfuel unset or Fremen (no Main_FusionPlant): withdraws cap when uncapped
        for fac_name, df, fuel in (('Corrino', True, 5.0), ('Corrino', False, 0.0), ('Fremen', True, 0.0)):
            with self.subTest(fac=fac_name, dfuel=df, fuel=fuel):
                p, fac = self._run_rsteer(fac_name, scores, None, dfuel=df, res_prod={CP_RES: 10.0, RES_FUEL: fuel})
                self.assertNotIn(fac, p.maps[p.map_ids['rrt_cap']])

    def test_campaign_request_posts_without_deadline_and_ladders_equip_slot(self):
        # REAL_ETA absent or >= ETA_MAX: must post with dl == 0 (never withdraw), laddering KEYS[10] before KEYS[0]
        for real_eta in (None, float(bks.ETA_MAX)):
            with self.subTest(real_eta=real_eta, stage='equip'):
                scores = Obj({'SurvivalTraining': 0.0, 'ImperialCommand': 0.0, 'SupportStructures': 0.0})
                p, fac = self._run_rsteer('Corrino', scores, real_eta)
                self.assertEqual(p.maps[p.map_ids['rrt_campaign']].get(fac), 100.0)
                self.assertEqual(p.maps[p.map_ids['rrk_campaign']].get(fac), 10.0)
                self.assertEqual(p.maps[p.map_ids['rrd_campaign']].get(fac), 0.0)
            with self.subTest(real_eta=real_eta, stage='siege_after_equip'):
                scores = Obj({'SurvivalTraining': 0.0, 'CalltoArms': 0.0, 'GroundCommand': 0.0, 'SupportStructures': 0.0})
                p, fac = self._run_rsteer('Corrino', scores, real_eta)
                self.assertEqual(p.maps[p.map_ids['rrt_campaign']].get(fac), 100.0)
                self.assertEqual(p.maps[p.map_ids['rrk_campaign']].get(fac), 0.0)
                self.assertEqual(p.maps[p.map_ids['rrd_campaign']].get(fac), 0.0)


class RoutesRawTests(unittest.TestCase):
    def _run_routes(self, enabled):
        p = _fresh()
        us = Obj(kind='Corrino', mainBase=Obj(), h=18000.0, prod=100.0)
        lead = Obj(kind='Atreides', mainBase=Obj(), h=24000.0, prod=200.0)
        state = Obj(time=100.0, factions=Arr([us, lead]))
        p.setup('build_bkill_tick')
        cx = p.frame['cx']
        et = cx.code.types[cx.fn('Game.isVictoryAvailable').type.value].definition.args[1].value
        names = [c_.name.resolve(cx.code) for c_ in cx.code.types[et].definition.constructs]
        by_name = {
            'ent.Faction.get_mainBase': lambda f: f.get('mainBase'),
            'ent.Faction.getResource': lambda f, i: f['h'],
            'ent.Faction.getCachedResNetProd': lambda f, i: f['prod'],
            'Game.isVictoryAvailable': lambda g, v: names[v[0] if isinstance(v, tuple) else v] in enabled,
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p.maps[p.map_ids[bks.ROUTES_ON]][state], p.maps[p.map_ids[bks.ROUTES_RAW]][state]

    def test_routes_enabled_writes_both_bken_and_bkenr(self):
        self.assertEqual(self._run_routes(set()), (7, 0))
        self.assertEqual(self._run_routes({'Hegemony'}), (1, 1))
        self.assertEqual(self._run_routes({'Hegemony', 'Economy', 'Political'}), (7, 7))


class ProactiveBaseKillVictoryTests(unittest.TestCase):
    def _run_victory(self, *, us, others, bkenr, bkl=None, bke=None, bkd=None, bkrt=None,
                     prev_bkv=None, prev_vtgt=None, prev_vobj=None, prev_vdid=None,
                     p_post=None, pm_post=None, p_post_b=None, p_post_t=None,
                     fpow=None, now=100.0, wars=None, extra_maps=None):
        p = _fresh()
        state = Obj(time=now, factions=Arr([us, *others]))
        p.setup('build_victory_tick')
        cx = p.frame['cx']
        ids = p.map_ids
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        if wars:
            p.wars = set(wars)
        if bkenr is not None:
            p.maps[ids[bks.ROUTES_RAW]][state] = bkenr
        if bkl is not None:
            p.maps[ids['bkl']][state] = bkl
        for f, v in (bke or {}).items():
            p.maps[ids[bks.PLAN_ETA]][f] = v
        for f, v in (bkd or {}).items():
            p.maps[ids[bks.REAL_ETA]][f] = v
        for f, v in (bkrt or {}).items():
            p.maps[ids[bks.ROUTE_NAME]][f] = v
        if prev_bkv is not None:
            p.maps[ids[bks.PLAN_LEVEL]][us] = prev_bkv
        if prev_vtgt is not None:
            p.maps[ids[bks.V_TGT]][us] = prev_vtgt
        if prev_vobj is not None:
            p.maps[ids[bks.V_RESP]][us] = prev_vobj
        if prev_vdid is not None:
            p.maps[ids[bks.V_DID]][us] = prev_vdid
        if p_post is not None:
            p.maps[ids[bks.P_POST]][us] = p_post
        if pm_post is not None:
            p.maps[ids[bks.PM_POST]][us] = pm_post
        if p_post_b is not None:
            p.maps[ids[bks.P_POST_B]][us] = p_post_b
        if p_post_t is not None:
            p.maps[ids[bks.P_POST_T]][us] = p_post_t
        for mname, entries in (extra_maps or {}).items():
            for k, v in entries.items():
                p.maps[ids[mname]][k] = v
        by_name = {
            'ent.Faction.get_mainBase': lambda f: f.get('mainBase'),
            'ent.Faction.getResource': lambda f, i: f.get('h', 0.0),
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[p.frame['helpers']['fpow']] = fpow or (lambda f, obs: f.get('pw', 0.0))
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        self.assertEqual(p.run(0, {'end'}), 'end')
        self._last_probe = p
        return (p.maps[ids[bks.V_RESP]].get(us), p.maps[ids[bks.PLAN_LEVEL]].get(us),
                p.maps[ids[bks.V_TGT]].get(us), p.maps[ids[bks.V_TGT2]].get(us))

    def test_domination_only_selects_sticks_and_switches_on_elimination(self):
        e1 = Obj(kind='Atreides', mainBase=Obj(posx=100.0, posy=0.0, mainBase=True), h=35000.0, pw=100.0)
        e2 = Obj(kind='Fremen', mainBase=Obj(posx=200.0, posy=0.0, mainBase=True), h=15000.0, pw=300.0)
        # 0 armies in Domination-only -> stays none / 0 even if bkl is populated
        us0 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=36000.0)
        resp, lvl, tgt, tg2 = self._run_victory(
            us=us0, others=[e1, e2], bkenr=0, bkl=us0, bke={us0: 5.0, e1: 1.0}, bkd={e1: 1.0}, bkrt={e1: 'heg'})
        self.assertEqual((resp, lvl, tgt, tg2), ('none', 0, None, None))
        # >= PROACTIVE_START armies -> selects nearest enemy e1 at bkv=2 even when us would be `lead` or e1 > 30k Hegemony; vtg2 unset
        us8 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=36000.0,
                  armies=_armies(PROACTIVE_START), structures=_structs(PROACTIVE_MIN_STRUCTS))
        resp, lvl, tgt, tg2 = self._run_victory(
            us=us8, others=[e1, e2], bkenr=0, bkl=e2, bke={us8: 5.0, e1: 1.0, e2: 2.0}, bkd={e1: 1.0, e2: 2.0}, bkrt={e2: 'heg'})
        self.assertEqual((resp, lvl, tgt, tg2), ('intervene', 2, e1, None))
        # Sticky while e1 is alive even at 5 armies and even if e2 is now weaker
        e2['pw'] = 10.0
        us5 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=20000.0, armies=_armies(5))
        resp, lvl, tgt, _ = self._run_victory(
            us=us5, others=[e1, e2], bkenr=0, prev_bkv=2, prev_vtgt=e1, prev_vobj='intervene')
        self.assertEqual((resp, lvl, tgt), ('intervene', 2, e1))
        # Immediately switches to e2 once e1 is eliminated (mainBase == None)
        e1['mainBase'] = None
        resp, lvl, tgt, _ = self._run_victory(
            us=us8, others=[e1, e2], bkenr=0, prev_bkv=2, prev_vtgt=e1, prev_vobj='intervene')
        self.assertEqual((resp, lvl, tgt), ('intervene', 2, e2))

    def test_all_victories_enabled_proactive_when_no_leader_or_leading(self):
        e1 = Obj(kind='Atreides', mainBase=Obj(posx=300.0, posy=0.0, mainBase=True), h=10000.0, pw=0.0)
        e2 = Obj(kind='Fremen', mainBase=Obj(posx=100.0, posy=0.0, mainBase=True), h=10000.0, pw=0.0)
        # No leader, 0 armies -> none / 0
        us0 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0)
        self.assertEqual(self._run_victory(us=us0, others=[e1, e2], bkenr=7)[:3], ('none', 0, None))
        # No leader, PROACTIVE_START armies -> proactive target picked (nearest on equal known power: e2)
        us8 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0,
                  armies=_armies(PROACTIVE_START), structures=_structs(PROACTIVE_MIN_STRUCTS))
        self.assertEqual(self._run_victory(us=us8, others=[e1, e2], bkenr=7)[:3], ('intervene', 2, e2))
        # Leading without a rival, 8 armies -> proactive target picked instead of idling in `lead`
        self.assertEqual(
            self._run_victory(us=us8, others=[e1, e2], bkenr=7, bkl=us8, bke={us8: 25.0}, bkd={us8: 24.0}, bkrt={us8: 'heg'})[:3],
            ('intervene', 2, e2))

    def test_distance_first_and_multi_base_selection(self):
        near = Obj(kind='Harkonnen', mainBase=Obj(posx=416.0, posy=0.0, mainBase=True), h=14000.0, pw=500.0)
        far = Obj(kind='Smugglers', mainBase=Obj(posx=951.0, posy=0.0, mainBase=True), h=10000.0, pw=100.0)
        # Closer stronger neighbor beats weaker cross-map enemy (fallback to get_mainBase when mainBases is absent)
        us = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0,
                 armies=_armies(PROACTIVE_START), structures=_structs(PROACTIVE_MIN_STRUCTS))
        self.assertEqual(self._run_victory(us=us, others=[far, near], bkenr=0)[:3], ('intervene', 2, near))
        # Equal distance breaks ties by lowest fog-visible fpow
        eq_hi = Obj(kind='Harkonnen', mainBase=Obj(posx=400.0, posy=0.0, mainBase=True), h=12000.0, pw=500.0)
        eq_lo = Obj(kind='Smugglers', mainBase=Obj(posx=-400.0, posy=0.0, mainBase=True), h=12000.0, pw=100.0)
        self.assertEqual(self._run_victory(us=us, others=[eq_hi, eq_lo], bkenr=0)[:3], ('intervene', 2, eq_lo))
        # Multi-base (_base_dist): 2nd active ImpBase near `far` makes `far` closer (101 vs 416)
        mb1 = Obj(posx=0.0, posy=0.0, mainBase=True)
        mb2 = Obj(posx=850.0, posy=0.0, mainBase=True)
        us_2b = Obj(kind='Corrino', mainBase=mb1, mainBases=Arr([mb1, mb2]), h=12000.0,
                    armies=_armies(PROACTIVE_START), structures=_structs(PROACTIVE_MIN_STRUCTS))
        self.assertEqual(self._run_victory(us=us_2b, others=[near, far], bkenr=0)[:3], ('intervene', 2, far))
        # Inactive 2nd base is ignored by _base_dist -> picks `near`
        mb2_off = Obj(posx=850.0, posy=0.0, mainBase=False)
        us_1a = Obj(kind='Corrino', mainBase=mb1, mainBases=Arr([mb1, mb2_off]), h=12000.0,
                    armies=_armies(PROACTIVE_START), structures=_structs(PROACTIVE_MIN_STRUCTS))
        self.assertEqual(self._run_victory(us=us_1a, others=[near, far], bkenr=0)[:3], ('intervene', 2, near))

    def test_active_assassination_override_and_vp_close_finish(self):
        e1 = Obj(kind='Smugglers', mainBase=Obj(posx=100.0, posy=0.0, mainBase=True, life=1.0), h=10000.0, pw=100.0)
        att = Obj(kind='Harkonnen', mainBase=Obj(posx=900.0, posy=0.0, mainBase=True, life=1.0), h=12000.0, pw=500.0)
        # Detected assassin overrides undamaged sticky incumbent even at PROACTIVE_KEEP (5 armies)
        us5 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0, armies=_armies(5),
                  stateData=Obj(assassinationDetected=Arr([att])))
        self.assertEqual(
            self._run_victory(us=us5, others=[e1, att], bkenr=0, prev_bkv=2, prev_vtgt=e1, prev_vobj='intervene')[:3],
            ('intervene', 2, att))
        # Fresh pick also immediately targets detected assassin over closer enemy
        us8 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0, armies=_armies(8),
                  stateData=Obj(assassinationDetected=Arr([att])))
        self.assertEqual(self._run_victory(us=us8, others=[e1, att], bkenr=0)[:3], ('intervene', 2, att))
        # Sticky incumbent above VP_CLOSE = 0.55 (0.65) yields to assassin override
        e1['mainBase']['life'] = 0.65
        self.assertEqual(
            self._run_victory(us=us5, others=[e1, att], bkenr=0, prev_bkv=2, prev_vtgt=e1, prev_vobj='intervene')[:3],
            ('intervene', 2, att))
        # Half-dead sticky incumbent (lifeRatio = 0.48 <= VP_CLOSE = 0.55) finishes the kill instead of switching
        e1['mainBase']['life'] = 0.48
        self.assertEqual(
            self._run_victory(us=us5, others=[e1, att], bkenr=0, prev_bkv=2, prev_vtgt=e1, prev_vobj='intervene')[:3],
            ('intervene', 2, e1))
        # Consensus-leader switch: 0.48-HP base stays to finish kill while 0.65-HP base switches to new consensus leader
        self.assertEqual(
            self._run_victory(us=us8, others=[e1, att], bkenr=7, bkl=att,
                              bke={att: 61.0, us8: 120.0}, bkd={att: 60.0}, bkrt={att: 'heg', us8: 'heg'},
                              prev_bkv=2, prev_vtgt=e1, prev_vobj='intervene', wars={frozenset({us8, e1})})[:3],
            ('intervene', 2, e1))
        e1['mainBase']['life'] = 0.65
        self.assertEqual(
            self._run_victory(us=us8, others=[e1, att], bkenr=7, bkl=att,
                              bke={att: 61.0, us8: 120.0}, bkd={att: 60.0}, bkrt={att: 'heg', us8: 'heg'},
                              prev_bkv=2, prev_vtgt=e1, prev_vobj='intervene', wars={frozenset({us8, e1})})[:3],
            ('intervene', 2, att))
        # Eliminated assassin or self-entry does not override sticky incumbent
        e1['mainBase']['life'] = 1.0
        dead_att = Obj(kind='Harkonnen', mainBase=None, h=12000.0, pw=100.0)
        us5_dead = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0, armies=_armies(5),
                       stateData=Obj(assassinationDetected=Arr([dead_att])))
        self.assertEqual(
            self._run_victory(us=us5_dead, others=[e1, dead_att], bkenr=0,
                              prev_bkv=2, prev_vtgt=e1, prev_vobj='intervene')[:3],
            ('intervene', 2, e1))

    def test_gfar_stall_breaker_on_sticky_incumbent(self):
        far = Obj(kind='Smugglers', mainBase=Obj(posx=951.0, posy=0.0, mainBase=True, life=1.0), h=10000.0, pw=100.0)
        near = Obj(kind='Harkonnen', mainBase=Obj(posx=416.0, posy=0.0, mainBase=True, life=1.0), h=12000.0, pw=500.0)
        us8 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0, armies=_armies(8))
        # Undamaged sticky target + >= 300s + fresh base-bound P_POST > 0 + PM_POST <= 0 -> breaks sticky and picks closer neighbor
        self.assertEqual(
            self._run_victory(us=us8, others=[far, near], bkenr=0, prev_bkv=2, prev_vtgt=far,
                              prev_vobj='intervene', prev_vdid=100, now=400.0, p_post=800.0, pm_post=0.0,
                              p_post_b=far['mainBase'], p_post_t=400.0)[:3],
            ('intervene', 2, near))
        # Under 300s -> stays sticky
        self.assertEqual(
            self._run_victory(us=us8, others=[far, near], bkenr=0, prev_bkv=2, prev_vtgt=far,
                              prev_vobj='intervene', prev_vdid=100, now=399.0, p_post=800.0, pm_post=0.0,
                              p_post_b=far['mainBase'], p_post_t=399.0)[:3],
            ('intervene', 2, far))
        # Reachable force present (PM_POST > 0) -> stays sticky
        self.assertEqual(
            self._run_victory(us=us8, others=[far, near], bkenr=0, prev_bkv=2, prev_vtgt=far,
                              prev_vobj='intervene', prev_vdid=100, now=500.0, p_post=800.0, pm_post=150.0,
                              p_post_b=far['mainBase'], p_post_t=500.0)[:3],
            ('intervene', 2, far))
        # Missing or zero P_POST -> stays sticky
        self.assertEqual(
            self._run_victory(us=us8, others=[far, near], bkenr=0, prev_bkv=2, prev_vtgt=far,
                              prev_vobj='intervene', prev_vdid=100, now=500.0, p_post=0.0, pm_post=0.0,
                              p_post_b=far['mainBase'], p_post_t=500.0)[:3],
            ('intervene', 2, far))
        # Damaged target (lifeRatio <= 0.95) -> stays sticky even with PM_POST == 0 after 300s
        far['mainBase']['life'] = 0.90
        self.assertEqual(
            self._run_victory(us=us8, others=[far, near], bkenr=0, prev_bkv=2, prev_vtgt=far,
                              prev_vobj='intervene', prev_vdid=100, now=500.0, p_post=800.0, pm_post=0.0,
                              p_post_b=far['mainBase'], p_post_t=500.0)[:3],
            ('intervene', 2, far))
        # Stall breaker at cnt == 6 (PROACTIVE_KEEP <= cnt < PROACTIVE_START): switches across all legal
        # alternatives (not locked to strictly closer bases), and releases cleanly to none (lvl=0) when none exists.
        far['mainBase']['life'] = 1.0
        us6 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0, armies=_armies(6))
        self.assertEqual(
            self._run_victory(us=us6, others=[far, near], bkenr=0, prev_bkv=2, prev_vtgt=far,
                              prev_vobj='intervene', prev_vdid=100, now=400.0, p_post=800.0, pm_post=0.0,
                              p_post_b=far['mainBase'], p_post_t=400.0)[:3],
            ('intervene', 2, near))
        self.assertEqual(
            self._run_victory(us=us6, others=[far, near], bkenr=0, prev_bkv=2, prev_vtgt=near,
                              prev_vobj='intervene', prev_vdid=100, now=400.0, p_post=800.0, pm_post=0.0,
                              p_post_b=near['mainBase'], p_post_t=400.0)[:3],
            ('intervene', 2, far))
        self.assertEqual(
            self._run_victory(us=us6, others=[far], bkenr=0, prev_bkv=2, prev_vtgt=far,
                              prev_vobj='intervene', prev_vdid=100, now=400.0, p_post=800.0, pm_post=0.0,
                              p_post_b=far['mainBase'], p_post_t=400.0)[:3],
            ('none', 0, None))

    def test_proactive_early_maturity_gate_only_gates_fresh_launches(self):
        near = Obj(kind='Harkonnen', mainBase=Obj(posx=200.0, posy=0.0, mainBase=True, life=1.0), h=12000.0, pw=200.0)
        att = Obj(kind='Smugglers', mainBase=Obj(posx=800.0, posy=0.0, mainBase=True, life=1.0), h=12000.0, pw=300.0)
        # Fresh launch blocked when structures < PROACTIVE_MIN_STRUCTS; launches at >= PROACTIVE_MIN_STRUCTS
        us_early = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0,
                       armies=_armies(PROACTIVE_START), structures=_structs(PROACTIVE_MIN_STRUCTS - 1))
        self.assertEqual(self._run_victory(us=us_early, others=[near], bkenr=7)[:3], ('none', 0, None))
        us_mature = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0,
                        armies=_armies(PROACTIVE_START), structures=_structs(PROACTIVE_MIN_STRUCTS))
        self.assertEqual(self._run_victory(us=us_mature, others=[near], bkenr=7)[:3], ('intervene', 2, near))
        # Sticky incumbent and active-assassination override are NOT gated on structures >= PROACTIVE_MIN_STRUCTS
        us_stk = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0,
                     armies=_armies(5), structures=_structs(1))
        self.assertEqual(
            self._run_victory(us=us_stk, others=[near], bkenr=0, prev_bkv=2, prev_vtgt=near, prev_vobj='intervene')[:3],
            ('intervene', 2, near))
        us_asn = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=12000.0,
                     armies=_armies(5), structures=_structs(1), stateData=Obj(assassinationDetected=Arr([att])))
        self.assertEqual(self._run_victory(us=us_asn, others=[near, att], bkenr=0)[:3], ('intervene', 2, att))

    def test_expired_vk_ej_clears_instead_of_poisoning_elr_negative(self):
        lead = Obj(kind='Atreides', mainBase=Obj(posx=100.0, posy=0.0, mainBase=True, life=1.0), h=21000.0, pw=200.0)
        us = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=14000.0, armies=_armies(8))
        # Old rejected deadline (2d at t=100) aged 44 days -> efj = -42 <= 0: must clear VK_EJ, keep fresh elr=30,
        # and allow intervene (lvl=2) instead of locking it out with a negative elr.
        now = 100.0 + 44.0 * bks.DAY
        resp, lvl, tgt, _ = self._run_victory(
            us=us, others=[lead], bkenr=7, bkl=lead,
            bke={lead: 31.0, us: 90.0}, bkd={lead: 30.0}, bkrt={lead: 'heg', us: 'heg'},
            prev_bkv=1, prev_vtgt=lead, prev_vobj='disrupt', now=now,
            extra_maps={VK_EJ: {us: 2.0}, VK_ET: {us: 100.0}, VK_EH: {us: 20000.0}})
        p = self._last_probe
        self.assertEqual((resp, lvl, tgt), ('intervene', 2, lead))
        self.assertNotIn(us, p.maps[p.map_ids[VK_EJ]])
        vplans = [r for r in p.logs if r.get('e') == 'vplan']
        self.assertTrue(vplans and vplans[-1]['elr'] >= 0)
        # Even when intervene is rejected (0 armies on gov threat), expired VK_EJ is ignored and raw negative elr floors at 0
        us0 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=14000.0)
        resp0, lvl0, _, _ = self._run_victory(
            us=us0, others=[lead], bkenr=7, bkl=lead,
            bke={lead: 1.0, us0: 90.0}, bkd={lead: -5.0}, bkrt={lead: 'gov', us0: 'heg'},
            prev_bkv=0, prev_vtgt=lead, prev_vobj='deny', now=now,
            extra_maps={VK_EJ: {us0: 2.0}, VK_ET: {us0: 100.0}, VK_EH: {us0: 20000.0}})
        p0 = self._last_probe
        self.assertEqual((resp0, lvl0), ('deny', 0))
        self.assertGreaterEqual(p0.maps[p0.map_ids[VK_EJ]][us0], 0.0)

    def test_choam_and_gov_short_elr_stays_intervene_when_combat_ready(self):
        lead = Obj(kind='Atreides', mainBase=Obj(posx=100.0, posy=0.0, mainBase=True, life=1.0), h=18000.0, pw=200.0)
        us5 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=14000.0, armies=_armies(5))
        us0 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=14000.0)
        for route, lim in (('choam', 'pool'), ('choam', 'cd'), ('gov', None)):
            extra = {CH_LIMIT: {lead: lim}} if lim is not None else None
            for elr in (1.0, 5.0):
                with self.subTest(route=route, lim=lim, elr=elr):
                    resp, lvl, tgt, _ = self._run_victory(
                        us=us5, others=[lead], bkenr=7, bkl=lead,
                        bke={lead: elr + 1.0, us5: 80.0}, bkd={lead: elr}, bkrt={lead: route, us5: 'heg'},
                        extra_maps=extra)
                    self.assertEqual((resp, lvl, tgt), ('intervene', 2, lead))
                    self.assertEqual(self._last_probe.maps[self._last_probe.map_ids[bks.KILL_FIT]][us5], 100.0)
            # Without a combat army (pcnt == 0 < PROACTIVE_KEEP), fallback stays deny (lvl=0)
            resp0, lvl0, _, _ = self._run_victory(
                us=us0, others=[lead], bkenr=7, bkl=lead,
                bke={lead: 2.0, us0: 80.0}, bkd={lead: 1.0}, bkrt={lead: route, us0: 'heg'},
                extra_maps=extra)
            self.assertEqual((resp0, lvl0), ('deny', 0))

    def test_non_heg_press_launches_when_ready_and_strike_fits(self):
        lead = Obj(kind='Atreides', mainBase=Obj(posx=100.0, posy=0.0, mainBase=True), h=18000.0, pw=200.0)
        us8 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=14000.0, armies=_armies(8))
        for route in ('choam', 'gov'):
            with self.subTest(route=route):
                resp, lvl, tgt, _ = self._run_victory(
                    us=us8, others=[lead], bkenr=7, bkl=lead,
                    bke={lead: 31.0, us8: 80.0}, bkd={lead: 30.0}, bkrt={lead: route, us8: 'heg'})
                self.assertEqual((resp, lvl, tgt), ('intervene', 2, lead))

    def test_v_att_large_pex_keeps_vp_asm_d_without_poisoning_vk_floorl(self):
        # 40 elapsed days in Phase-0 attrition must keep lnd/kl == VP_ASM_D (11), never reject press or poison VK_FLOORL
        lead_base = Obj(posx=100.0, posy=0.0, mainBase=True, life=1.0)
        lead = Obj(kind='Atreides', mainBase=lead_base, h=20000.0, pw=200.0)
        us = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=14000.0, armies=_armies(8))
        now = 100.0 + 40.0 * bks.DAY
        resp, lvl, tgt, _ = self._run_victory(
            us=us, others=[lead], bkenr=7, bkl=lead,
            bke={lead: 31.0, us: 80.0}, bkd={lead: 30.0}, bkrt={lead: 'heg', us: 'heg'},
            prev_bkv=2, prev_vtgt=lead, prev_vobj='intervene', now=now,
            extra_maps={VK_T0: {us: 100.0}, VK_L0: {us: 1.0}, bks.PHASE: {lead_base: 0}})
        p = self._last_probe
        self.assertEqual((resp, lvl, tgt), ('intervene', 2, lead))
        self.assertAlmostEqual(p.regs[p.frame['lnd']], VP_ASM_D, places=6)
        self.assertNotIn(us, p.maps[p.map_ids[VK_FLOORL]])
        vplans = [r for r in p.logs if r.get('e') == 'vplan']
        self.assertTrue(vplans)
        self.assertEqual(vplans[-1]['kl'], int(VP_ASM_D))

    def test_phase2_active_strike_incumbent_protected_against_new_leader(self):
        carthag = Obj(posx=100.0, posy=0.0, mainBase=True, life=1.0)
        hark = Obj(kind='Harkonnen', mainBase=carthag, h=14000.0, pw=200.0)
        atr = Obj(kind='Atreides', mainBase=Obj(posx=500.0, posy=0.0, mainBase=True, life=1.0), h=20500.0, pw=300.0)
        us = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=14000.0, armies=_armies(8))
        wars = {frozenset({us, hark})}
        # Active Phase-2 strike at 100% HP holds incumbent when new leader has elr = 96d or 50d
        for elr in (96.0, 50.0):
            with self.subTest(elr=elr, phase=2):
                resp, lvl, tgt, _ = self._run_victory(
                    us=us, others=[hark, atr], bkenr=7, bkl=atr,
                    bke={atr: elr + 1.0, us: 180.0}, bkd={atr: elr}, bkrt={atr: 'heg', us: 'heg'},
                    prev_bkv=2, prev_vtgt=hark, prev_vobj='intervene', wars=wars,
                    extra_maps={bks.PHASE: {carthag: 2}, VK_T0: {us: 50.0}, VK_L0: {us: 1.0}})
                self.assertEqual((resp, lvl, tgt), ('intervene', 2, hark))
        # Non-hegemony new leader with < PROACTIVE_KEEP armies still holds active Phase-2 strike at elr = 60d
        us3 = Obj(kind='Corrino', mainBase=Obj(posx=0.0, posy=0.0, mainBase=True), h=14000.0, armies=_armies(3))
        resp, lvl, tgt, _ = self._run_victory(
            us=us3, others=[hark, atr], bkenr=7, bkl=atr,
            bke={atr: 61.0, us3: 180.0}, bkd={atr: 60.0}, bkrt={atr: 'choam', us3: 'heg'},
            prev_bkv=2, prev_vtgt=hark, prev_vobj='intervene', wars={frozenset({us3, hark})},
            extra_maps={bks.PHASE: {carthag: 2}})
        self.assertEqual((resp, lvl, tgt), ('intervene', 2, hark))
        # Yields when PHASE == 3 (regroup) or PHASE == 0 (attrition)
        for ph in (3, 0):
            with self.subTest(phase=ph):
                _, _, tgt, _ = self._run_victory(
                    us=us, others=[hark, atr], bkenr=7, bkl=atr,
                    bke={atr: 97.0, us: 180.0}, bkd={atr: 96.0}, bkrt={atr: 'heg', us: 'heg'},
                    prev_bkv=2, prev_vtgt=hark, prev_vobj='intervene', wars=wars,
                    extra_maps={bks.PHASE: {carthag: ph}})
                self.assertIs(tgt, atr)
        # Yields when new leader is urgent (elr = 20d < 45d) even in PHASE == 2
        _, _, tgt, _ = self._run_victory(
            us=us, others=[hark, atr], bkenr=7, bkl=atr,
            bke={atr: 21.0, us: 180.0}, bkd={atr: 20.0}, bkrt={atr: 'heg', us: 'heg'},
            prev_bkv=2, prev_vtgt=hark, prev_vobj='intervene', wars=wars,
            extra_maps={bks.PHASE: {carthag: 2}})
        self.assertIs(tgt, atr)
        # Multi-base incumbent (Corrino 2nd base bound via CAMP_BASE) keys PHASE on the bound base
        b1 = Obj(posx=100.0, posy=0.0, mainBase=True, life=1.0)
        b2 = Obj(posx=150.0, posy=0.0, mainBase=True, life=1.0)
        cor_tgt = Obj(kind='Corrino', mainBase=b1, mainBases=Arr([b1, b2]), h=14000.0, pw=200.0)
        resp, lvl, tgt, _ = self._run_victory(
            us=us, others=[cor_tgt, atr], bkenr=7, bkl=atr,
            bke={atr: 97.0, us: 180.0}, bkd={atr: 96.0}, bkrt={atr: 'heg', us: 'heg'},
            prev_bkv=2, prev_vtgt=cor_tgt, prev_vobj='intervene', wars={frozenset({us, cor_tgt})},
            extra_maps={bks.CAMP_BASE: {us: b2}, bks.PHASE: {b1: 0, b2: 2}})
        self.assertEqual((resp, lvl, tgt), ('intervene', 2, cor_tgt))


class PeaceGateActiveCampaignTests(unittest.TestCase):
    def _run_gate(self, *, active_phase=None, pbs_struct=None, days=300.0, resources=0):
        p = _fresh()
        us = Obj(kind='Corrino', mainBase=Obj(mainBase=True), tradeManager=Obj(activeTrade=None),
                 aiController=Obj(aiOrders=Obj(orders=[])))
        them_base = Obj(mainBase=True)
        them = Obj(kind='Atreides', mainBase=them_base)
        other = Obj(kind='Harkonnen', mainBase=Obj(mainBase=True))
        state = Obj(time=100.0, factions=Arr([us, them, other]), diplomacy=Obj())
        p.setup('build_peace_gate')
        frame = p.frame
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[p.map_ids[bks.REAL_ETA]][them] = days
        if active_phase is not None:
            p.maps[p.map_ids[bks.PLAN_LEVEL]][us] = 2
            p.maps[p.map_ids[bks.V_TGT]][us] = them
            p.maps[p.map_ids[bks.PHASE]][them_base] = active_phase
        if pbs_struct is not None:
            p.maps[p.map_ids['pbs']][us] = Obj({them: pbs_struct})
        answers = []
        _cancel, refuse, confirm = sorted(f for f, v in p.built.items() if v[0].endswith('build_dip_answer'))
        by_name = {
            'ent.Faction.get_mainBase': lambda f: f.get('mainBase'),
            'ent.Faction.getResource': lambda f, i: 12000.0,
            '$Type.enumParameters': lambda e: e,
            'hl.types.ArrayDyn.get_length': len,
            'hl.types.ArrayDyn.getDyn': lambda a, i: a[i],
            'hl.BaseType.check': lambda c, o: True,
            '$Std.string': lambda x: x['text'] if isinstance(x, dict) and 'text' in x else str(x),
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers.update({
            frame['stance']: lambda f, e: ST_LEADER,
            frame['tid']: lambda *a: answers.append('vanilla'),
            confirm: lambda tm, o: answers.append('confirm'),
            refuse: lambda tm, o: answers.append('refuse'),
        })
        for fid, v in p.built.items():
            if v[0].endswith('build_trade_incoming'):
                p.handlers[fid] = p.handlers[frame['tid']]
        side = lambda f: Obj(object=f, list=Obj(length=resources), agents=Obj(length=0),
                             treaties=Obj(length=1, text='[ImproveRelations]'))
        alert = Obj(fkind=[Obj(sendRes=side(them), receiveRes=side(us))])
        p.wars = {frozenset({us, them}), frozenset({other, them})}
        p.regs.update({0: Obj(owner=us), 1: alert})
        self.assertEqual(p.run(0, {'ret'}), 'ret')
        return answers

    def test_peace_gate_refuses_peel_during_active_bk_campaign(self):
        self.assertEqual(self._run_gate(active_phase=None), ['confirm'])
        self.assertEqual(self._run_gate(active_phase=0), ['confirm'])
        self.assertEqual(self._run_gate(active_phase=1), ['refuse'])
        self.assertEqual(self._run_gate(active_phase=2), ['refuse'])

    def test_peace_gate_pbs_bypass_blocks_minor_village_raid_during_active_campaign_but_allows_main_base(self):
        village = Obj(mainBase=False)
        own_base = Obj(mainBase=True)
        # Active base-kill campaign + minor village raid -> refuse (do not abort live base assault)
        self.assertEqual(self._run_gate(active_phase=2, pbs_struct=village), ['refuse'])
        # Active base-kill campaign + our own main base besieged -> vanilla (peace may save our main base)
        self.assertEqual(self._run_gate(active_phase=2, pbs_struct=own_base), ['vanilla'])
        # Phase 0 (or no phase yet) + minor village raid + bundled truce -> refuse (never sell out active war target)
        self.assertEqual(self._run_gate(active_phase=0, pbs_struct=village, resources=1), ['refuse'])
        self.assertEqual(self._run_gate(active_phase=None, pbs_struct=village, resources=1), ['refuse'])
        # Phase 0 (or no phase yet) + our own main base besieged -> vanilla (peace may save our capital)
        self.assertEqual(self._run_gate(active_phase=0, pbs_struct=own_base, resources=1), ['vanilla'])
        self.assertEqual(self._run_gate(active_phase=None, pbs_struct=own_base, resources=1), ['vanilla'])


class ChoamStalledPoolEtaTests(unittest.TestCase):
    def _run_chfin(self, open_shares, *, shares=575.0, total=1250, mh=400):
        p = _fresh()
        us = Obj(kind='Atreides', mainBase=Obj(), shares=shares, sol=50000.0, net=500.0,
                 aiController=Obj(resourceManager=Obj()))
        market = Obj(totalShares=total, openShares=open_shares, minorHousesShares=mh)
        state = Obj(time=100.0, factions=Arr([us]), choamMarket=market)
        p.setup('build_choam_tick')
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        by_name = {
            'logic.state.ChoamMarket.isMarketOpen': lambda m: True,
            'logic.state.ChoamMarket.getHolder': lambda m, f: f,
            'logic.state.ChoamMarket.getFactionSharesRatio': lambda m, f: f['shares'] / m['totalShares'],
            'logic.state.ChoamMarket.getShareBuyPrice': lambda m, f: 40.0,
            'logic.state.ChoamMarket.getShareSellPrice': lambda m, f: 25.0,
            'logic.state.ChoamMarket.getTimeToNextTransaction': lambda m, f, sign: 0.0,
            'logic.state.ChoamMarket.checkBuyShares': lambda m, n, f, ref: 1,
            'logic.state.ChoamMarket.buyShares': lambda m, n, f, ref: 1,
            'logic.state.ChoamMarket.sellShares': lambda m, n, f, ref: 1,
            'logic.ai.ResourceManager.getReservedResources': lambda rm, k, prio: 0.0,
            'ent.Faction.get_mainBase': lambda f: f['mainBase'],
            'ent.Faction.getResource': lambda f, i: f['shares'] if i == 46 else f['sol'],
            'ent.Faction.getCachedResNetProd': lambda f, i: f['net'],
            'ent.Faction.getCachedResProd': lambda f, i: 50.0,
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.regs.update({0: Obj(), 1: 1.0})
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p.maps[p.map_ids[CH_FINISH]][us], p.maps[p.map_ids[CH_LIMIT]][us]

    def test_open_below_lot_paces_at_generation_rate_not_mh_release(self):
        # Need ~51 shares: when openShares < CH_LOT (14 < 20), pool wait uses CH_GEN_D (slow), not CH_MH_RELEASE_D;
        # once openShares >= CH_LOT (20), Minor Houses release applies and ETA drops sharply.
        eta_stalled, lim_stalled = self._run_chfin(CH_LOT - 6)
        eta_active, _ = self._run_chfin(CH_LOT)
        self.assertEqual(lim_stalled, 'pool')
        self.assertGreater(eta_stalled, eta_active * 3.0)
        # When openShares already covers the shortfall (open >= need), pool wait is 0 even if open < CH_LOT.
        eta_covered, lim_covered = self._run_chfin(CH_LOT - 5, shares=616.0)
        self.assertNotEqual(lim_covered, 'pool')
        self.assertLess(eta_covered, eta_stalled)


class StagingAndPairsEvictionTests(unittest.TestCase):
    """Regression contracts for InfiltrationCell / target-zone staging deadlock and pairs.py armies_wait eviction."""

    def test_bkcamp_staging_rejects_infiltration_cell_and_target_zone_under_imperial_command(self):
        # Probe objects built with explicit factions so Peace + ATB_TRUCE_NODRAIN makes _nodrain_zone True
        p = _fresh()
        ld = Obj(kind='Smugglers')
        ally = Obj(kind='Atreides')
        fac = Obj(kind='Corrino', attributes={ATB_TRUCE_NODRAIN})
        be = Obj(posx=0.0, posy=0.0, owner=ld)
        cell_in_tgt = Obj(kind='InfiltrationCell', posx=150.0, posy=0.0, zone=Obj(owner=ld))
        hq_in_tgt = Obj(kind='UWHeadquarters', posx=180.0, posy=0.0, zone=Obj(owner=ld))
        cell_in_ally = Obj(kind='InfiltrationCell', posx=200.0, posy=0.0, zone=Obj(owner=ally))
        own_village = Obj(kind='Village', posx=350.0, posy=0.0, zone=Obj(owner=fac))

        def pick(structs):
            fac['structures'] = Obj(array=Arr(structs))
            p.setup('build_bk_campaign', fac=fac, ld=ld, be=be)
            cx = p.frame['cx']
            p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
            peace = {frozenset({fac, ld}), frozenset({fac, ally})}
            p.handlers = {
                fid: (lambda st, a, b: frozenset({a, b}) in peace)
                for fid, n in p.names.items() if n == 'logic.state.State.areAtPeace'
            }
            self.assertEqual(p.run('be_d', {'sgd'}), 'sgd')
            return p.regs[p.frame['stg']]

        # Rejects closer InfiltrationCell in target zone, non-cell structure in target zone, and InfiltrationCell in ally zone
        self.assertIs(pick([cell_in_tgt, hq_in_tgt, cell_in_ally, own_village]), own_village)
        # When only invalid candidates exist, selects None instead of staging in enemy territory or on an InfiltrationCell
        self.assertIsNone(pick([cell_in_tgt, hq_in_tgt, cell_in_ally]))

    def test_pairs_armies_wait_blocks_war_evicts_toward_main_base_and_is_null_safe(self):
        p = _fresh()
        p.setup('build_pair_decide')
        frame = p.frame
        cx = frame['cx']
        ids = p.map_ids
        da = cx.fn('ent.Entity.doAction')
        da_ret = cx.code.types[da.type.value].definition.ret.value
        ok_idx = [c.name.resolve(cx.code) for c in cx.code.types[da_ret].definition.constructs].index('Success')

        them = Obj(kind='Smugglers', mainBase=Obj(posx=900.0, posy=0.0, zone=Obj(owner=None)))
        us = Obj(kind='Corrino', tradeManager=Obj(activeTrade=None),
                 aiController=Obj(aiOrders=Obj(orders=[])))
        us['mainBase'] = Obj(posx=120.0, posy=240.0, zone=Obj(owner=us))
        combat_in_enemy = Obj(zone=Obj(owner=them), isMilitia=False, isDead=False, harvestComponent=None)
        harv_in_enemy = Obj(zone=Obj(owner=them), isMilitia=False, isDead=False, harvestComponent=Obj())
        militia_in_enemy = Obj(zone=Obj(owner=them), isMilitia=True, isDead=False, harvestComponent=None)
        combat_at_home = Obj(zone=Obj(owner=us), isMilitia=False, isDead=False, harvestComponent=None)
        us['armies'] = Obj(array=Arr([combat_in_enemy, harv_in_enemy, militia_in_enemy, combat_at_home]))

        moves, war_checks, wars_decl = [], [], []
        by_name = {
            'ent.Faction.get_mainBase': lambda f: f.get('mainBase'),
            'ent.Faction.getResource': lambda f, i: 200.0,
            'ent.MobileEntity.get_pathGrid': lambda a: None,
            'ent.Entity.doAction': lambda a, k, opt, f: (
                moves.append((a, k, opt['actionTarget'][1]['x'], opt['actionTarget'][1]['y'])), (ok_idx,))[1],
            'logic.state.DiplomacyManager.checkDeclareWar': lambda dm, f, e: (war_checks.append((f, e)), (ok_idx,))[1],
            'logic.state.DiplomacyManager.declareWar': lambda dm, f, e: (wars_decl.append((f, e)), (ok_idx,))[1],
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        for fid, v in p.built.items():
            if v[0].endswith('build_dip_war'):
                p.handlers[fid] = by_name['logic.state.DiplomacyManager.declareWar']
        p.handlers[frame['helpers']['rpon']] = lambda f: None
        p.handlers[frame['helpers']['rpban']] = lambda f, e: False
        p.handlers[frame['fpow']] = lambda a, b: 100.0
        p.handlers[frame['stance']] = lambda f, e: ST_LEADER
        p.handlers[frame['wake']] = lambda f, e, c, r: None

        def step(now):
            state = Obj(time=now, factions=Arr([us, them]), diplomacy=Obj())
            p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
            p.maps[ids['pa0']][us] = Obj({them: 90.0})
            p.maps[ids[f'pp{PK_BKWAR}']][us] = Obj({them: now - 1.0})
            p.regs.clear()
            p.traps.clear()
            p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
            self.assertEqual(p.run(0, {'end'}), 'end')

        # First pass: war stays blocked, only living combat army in enemy territory gets evicted toward main base
        step(100.0)
        self.assertEqual((war_checks, wars_decl), ([], []))
        self.assertIn(them, p.maps[ids['pa0']][us])
        self.assertEqual(moves, [(combat_in_enemy, 'Move', 120.0, 240.0)])
        # Second pass within PD_EVICT_T: throttled (no move spam)
        step(105.0)
        self.assertEqual(len(moves), 1)
        # Third pass after PD_EVICT_T: eviction re-issued
        step(100.0 + PD_EVICT_T + 5.0)
        self.assertEqual(len(moves), 2)
        # Null-safe when mainBase is None: war still blocked, no moves, no trap
        moves.clear()
        p.maps[ids['pwev']].clear()
        us['mainBase'] = None
        step(100.0 + 2 * PD_EVICT_T + 10.0)
        self.assertEqual((war_checks, wars_decl, moves), ([], [], []))
        self.assertEqual([r for r in p.logs if r.get('e') == 'trap'], [])


if __name__ == '__main__':
    unittest.main()
