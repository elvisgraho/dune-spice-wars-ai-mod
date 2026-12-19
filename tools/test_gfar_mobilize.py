"""Contract and regression tests for far-partner `gfar` mobilization fixes (20261219-171421, 172353, 174920).

Verifies:
1. `_village_leg` (rules/bkcamp/vleg.py, called from muster.py):
   - uses `rlen` (not `rlenw`), so adjacent stepping stones (e.g. `172353` Harkonnen `Sand-fir -> Zay-dak` 147 at
     `ms = 140..150`, `Smugglers` `Run-riyah -> Za-iel` 165 at `ms = 145`) pass even when `rlenw` adds `RLEN_WORM_D`;
   - in the candidate scan (`from_land=True`), measures from `nearest_nodrain_struct(fac, tgt, stg)` (`Tuoin` 147 from
     `Lardah`, not `Eyno` 250 route from `Lardah`: `174920` Harkonnen);
   - credits a fresh `DROP_FREE` Supply Drop (lowering arrival floor `BC_VIL_ARR` -> `SUP_RESERVE`) for non-mechanical
     stacks so 2-hop jumps across a peaceful partner buffer (`d = 320` at `ms = 150`) pass while truly unreachable hops
     (`d = 450` at `ms = 150`) stay refused; mechanical armies never get drop credit.
2. `_drop_credit` & `_foot_reach` (rules/bkcamp/shared.py):
   - `DROP_PREP` (`sdpr`, fresh within `SD_FRESH`) counts in `build_agate(full=True, ...)` (`Pm`/`gfar` projection) so
     renewing `MSupplyDrop` does not cliff-drop `Pm` (`174920` Fremen `g=5328`, Harkonnen `g=5628`), while
     `build_agate(full=False, ...)` (actual `go` dispatch) still requires a complete drop (`sdhd`/`sdcamp`/`sdz`);
   - `_foot_reach` credits `DROP_HELD` / `DROP_PREP` consistently with `_arrive_gate(full=True)`.
3. `sdrop.py` (`build_sdrop`):
   - stamps `DROP_PREP` (`sdpr`) when `MSupplyDrop` is in `getStartedMissions` (even with 0 complete drops) and clears it
     otherwise;
   - casts `SupplyDrop` (`why='foot'`) on an active `FOOT_ANNEX` zone once `BC_SD_N` (3+) non-mech armies are within
     `BC_SD_R` and at least one is losing supply below `BC_VIL_ARR`, and holds it when armies arrive near full supply;
   - protects the free drop from being locked by an unrelated neutral order while `FOOT_ANNEX` is freshly claimed.
4. `opsbrain/agents.py` (`build_agent_kick`):
   - level >= 2 base-kill member with Landsraad satisfied (or non-preparer) and `ISpaceGuild == 0` moves one excess agent
     onto `ISpaceGuild` (`agmove`) to unlock `MSupplyDrop`, never taking from `ILandsraad` or dropping `IField` below
     `AG_AUTH_N`, and leaving level < 2 factions untouched."""
import math
import unittest

from campaign_probe import Obj, Probe
from rules import bkstate as bks
from rules.thresholds import MILITARY, SD_CHECK, SD_OP, T_STRUCT


class Arr(list):
    """An ArrayObj stand-in: Reflect.field(it, 'array') returns the backing list."""

    def get(self, name):
        return self if name == 'array' else None


def _fresh():
    p = Probe.shared()
    p.maps = {i: {} for i in p.map_ids.values()}
    p.logs = []
    p.wars = set()
    p.handlers = {}
    return p


def _straight(a, e, near=0.0):
    return math.hypot(a.get('posx', 0.0) - e.get('posx', 0.0), a.get('posy', 0.0) - e.get('posy', 0.0))


class VillageLegTests(unittest.TestCase):
    """`_village_leg` (vleg.py) reach, nearest own structure anchor, and free-drop credit."""

    def _run_scan_leg(self, *, fac, stg, tgt, ms, rlen_fn, rlenw_fn=None, ndland_fn=None,
                      drop_free_t=None, t=1000.0):
        p = _fresh()
        p.setup('_emit_muster', fac=fac, stg=stg, ffse=stg, ffc=tgt, ffms=ms, ffst=False, ffng=0.0, ffnl2=0.0,
                t=t, vsm=False, vs2=False, cpm=False, zero=0.0)
        hp, cx = p.frame['helpers'], p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=t)))
        if drop_free_t is not None:
            p.maps[p.map_ids[bks.DROP_FREE]][fac] = drop_free_t
        by_name = {'logic.state.State.areAtPeace': lambda st, a, b: False}
        p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
        p.handlers[hp['rlen']] = rlen_fn
        p.handlers[hp['rlenw']] = rlenw_fn or (lambda a, e, near: rlen_fn(a, e, near) + 95.24)
        p.handlers[hp['ndland']] = ndland_fn or (lambda f, e: 0.0 if e.get('own') else _straight(stg, e))
        stop = p.run('ffl_sgk', {'ffl_k', 'ffl_nl'})
        self.assertEqual([r for r in p.logs if r.get('e') == 'trap'], [])
        return stop

    def test_adjacent_stepping_stone_passes_without_worm_hold_tax(self):
        # 172353 Harkonnen: Sand-fir -> Zay-dak (147 units) at ms=145; rlenw adds 95.24 (242.24 -> would fail), rlen=147 passes
        fac = Obj(kind='Harkonnen')
        own_z = Obj(owner=fac, id=1)
        sand_fir = Obj(posx=0.0, posy=0.0, zone=own_z, own=True)
        fac['structures'] = Arr([sand_fir])
        zay_dak = Obj(posx=147.0, posy=0.0, zone=Obj(owner=None, id=2))
        stop = self._run_scan_leg(fac=fac, stg=sand_fir, tgt=zay_dak, ms=145.0,
                                  rlen_fn=_straight,
                                  rlenw_fn=lambda a, e, n: _straight(a, e) + 95.24)
        self.assertEqual(stop, 'ffl_k')

    def test_scan_anchors_from_nearest_nodrain_struct_not_base_staging(self):
        # 174920 Harkonnen: stg=Eyno (250 route from Lardah), while owned Tuoin is 147 straight from Lardah
        fac = Obj(kind='Harkonnen')
        own_z = Obj(owner=fac, id=1)
        eyno = Obj(posx=0.0, posy=190.0, zone=own_z, own=True, name='Eyno')
        tuoin = Obj(posx=0.0, posy=0.0, zone=own_z, own=True, name='Tuoin')
        fac['structures'] = Arr([eyno, tuoin])
        lardah = Obj(posx=147.0, posy=0.0, zone=Obj(owner=None, id=2))

        def rlen_by_src(a, e, near):
            return 147.0 if a is tuoin else 340.0

        stop = self._run_scan_leg(fac=fac, stg=eyno, tgt=lardah, ms=150.0,
                                  rlen_fn=rlen_by_src,
                                  ndland_fn=lambda f, e: 0.0 if e.get('own') else 147.0)
        self.assertEqual(stop, 'ffl_k')

    def test_free_supply_drop_lifts_two_hop_step_and_unreachable_stays_refused(self):
        # ms=150: without drop max leg = (150 - 66.67)/0.35 = 238; with fresh DROP_FREE max leg = (150 - 16.67)/0.35 = 381
        fac = Obj(kind='Smugglers')
        own_z = Obj(owner=fac, id=1)
        run_riyah = Obj(posx=0.0, posy=0.0, zone=own_z, own=True)
        fac['structures'] = Arr([run_riyah])
        birnin = Obj(posx=320.0, posy=0.0, zone=Obj(owner=None, id=2))
        too_far = Obj(posx=450.0, posy=0.0, zone=Obj(owner=None, id=3))
        # No drop: 320 refused
        self.assertEqual(self._run_scan_leg(fac=fac, stg=run_riyah, tgt=birnin, ms=150.0, rlen_fn=_straight), 'ffl_nl')
        # Fresh free drop: 320 admitted, 450 still refused (supply safety preserved)
        self.assertEqual(self._run_scan_leg(fac=fac, stg=run_riyah, tgt=birnin, ms=150.0, rlen_fn=_straight,
                                            drop_free_t=998.0, t=1000.0), 'ffl_k')
        self.assertEqual(self._run_scan_leg(fac=fac, stg=run_riyah, tgt=too_far, ms=150.0, rlen_fn=_straight,
                                            drop_free_t=998.0, t=1000.0), 'ffl_nl')

    def test_mechanical_army_gets_no_village_drop_credit(self):
        # Army gate in claim loop (`mu`): 320-unit walk at supply 150 passes for non-mech with DROP_FREE, refused for mech
        fac = Obj(kind='Smugglers')
        tgt = Obj(posx=320.0, posy=0.0, zone=Obj(owner=None, id=2))
        for mech, want in ((False, 'muw_ok'), (True, 'mu_gs')):
            with self.subTest(mech=mech):
                p = _fresh()
                army = Obj(posx=0.0, posy=0.0, owner=fac, supply=150.0, maxSupply=150.0, life=1.0, mechanical=mech)
                p.setup('_emit_muster', fac=fac, x=army, mgt=tgt, be=Obj(posx=900.0, posy=0.0), ffv=tgt,
                        muwk=False, ngl=0, ngs=0, ngm=1e9, cfm=False, t=1000.0, vsm=False, vs2=False)
                hp, cx = p.frame['helpers'], p.frame['cx']
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=1000.0)))
                p.maps[p.map_ids[bks.DROP_FREE]][fac] = 998.0
                p.handlers[hp['rlen']] = _straight
                p.handlers[hp['ndland']] = lambda f, e: 0.0 if e is army else 320.0
                stop = p.run('muw_g', {'muw_ok', 'mu_gs', 'mu_gl'})
                self.assertEqual(stop, want)


class DropPrepAndFootReachTests(unittest.TestCase):
    """`DROP_PREP` (`sdpr`) prevents `Pm` cliff-drops during renewal without letting unready drops dispatch `go`."""

    def test_drop_prep_counts_in_full_projection_only(self):
        p = _fresh()
        hp = p.frames['_emit_numbers']['helpers']
        full_fid = hp[('agate', True, True, False, True)]
        disp_fid = hp[('agate', False, True, False, False)]
        fac = Obj(kind='Fremen')
        base = Obj(posx=0.0, posy=0.0, owner=Obj(kind='Atreides'), zone=Obj(id=9))
        # dist = 560, ms = 185:
        # without drop: (560 - 130)*0.35 = 150.5, fight=50 -> short 15.5 -> dry 0.31 -> life 0.69 >= 0.6? Use dist=600, ms=180:
        # without drop: (600 - 130)*0.35 = 164.5, fight=50 -> short 34.5 -> dry 0.69 -> life 0.31 < 0.6 (FAIL)
        # with drop:    (600 - 60)*0.35 = 189.0, fight=0  -> short 9.0  -> dry 0.18 -> life 0.82 >= 0.6 (PASS)
        army = Obj(posx=600.0, posy=0.0, owner=fac, supply=180.0, maxSupply=180.0, life=1.0)
        p.handlers = {hp['ndland']: lambda f, e: 600.0, hp['rlenw']: _straight, hp['rlenws']: _straight}
        cx = p.frames[('agate', full_fid)]['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=5330.0)))
        # No drop at all: both fail
        self.assertFalse(p.agate(full_fid, army, base))
        self.assertFalse(p.agate(disp_fid, army, base))
        # Preparing drop (`sdpr` fresh): full=True (Pm/gfar) PASSES, full=False (go dispatch) STILL FAILS
        p.maps[p.map_ids[bks.DROP_PREP]][fac] = 5328.0
        self.assertTrue(p.agate(full_fid, army, base))
        self.assertFalse(p.agate(disp_fid, army, base))
        # Complete drop (`sdhd` fresh): both PASS
        p.maps[p.map_ids[bks.DROP_HELD]][fac] = 5329.0
        self.assertTrue(p.agate(disp_fid, army, base))

    def test_foot_reach_credits_held_or_preparing_drop(self):
        # Candidate 580 from base at ms=180: out of reach without drop (fail), in reach with DROP_PREP / DROP_HELD (pass)
        fac = Obj(kind='Harkonnen')
        cand = Obj(posx=580.0, posy=0.0)
        base = Obj(posx=0.0, posy=0.0, zone=Obj(id=9))
        for drop_map, want in ((None, False), (bks.DROP_PREP, True), (bks.DROP_HELD, True)):
            with self.subTest(drop_map=drop_map):
                p = _fresh()
                p.setup('_emit_muster', fac=fac, ffc=cand, be=base, ffms=180.0, ffrc=False, ffq=580.0,
                        ffst=True, ffth=False, vsm=False, vs2=False, ocap=False, ffbd=99999.0, stg=Obj(posx=700.0, posy=0.0),
                        ffse=Obj(posx=700.0, posy=0.0))
                hp, cx = p.frame['helpers'], p.frame['cx']
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=1000.0)))
                p.handlers[hp['ndland']] = lambda f, e: 700.0
                if drop_map is not None:
                    p.maps[p.map_ids[drop_map]][fac] = 999.0
                self.assertEqual(p.run('ffl_tk', {'ffl_rk'}), 'ffl_rk')
                self.assertEqual(p.regs[p.frame['ffrc']], want)


class SdropFootholdAndPrepTests(unittest.TestCase):
    """`build_sdrop` stamps `DROP_PREP`, protects active `FOOT_ANNEX` drops, and casts on low-supply foothold fights."""

    def _sdrop_handlers(self, cx, *, complete=(), started=(), can_use=True, use_ok=True):
        uao = cx.fn('logic.faction.AbilityManager.useAbilityOn')
        rt = cx.code.types[uao.type.value].definition.ret.value
        rnames = [c.name.resolve(cx.code) for c in cx.code.types[rt].definition.constructs]
        ok_idx = rnames.index('Success')
        fail_idx = next(i for i, n in enumerate(rnames) if n != 'Success')
        by_name = {
            'ent.Faction.get_missionManager': lambda f: Obj(),
            'logic.faction.MissionManager.getCompleteMissions': lambda mm, flt: list(complete),
            'logic.faction.MissionManager.getStartedMissions': lambda mm, flt: list(started),
            'ent.Army.isLosingSupply': lambda a: a.get('losing', False),
            'logic.faction.AbilityManager.canUseAbilityOn': lambda *a: can_use,
            'logic.faction.AbilityManager.useAbilityOn': lambda *a: ok_idx if use_ok else fail_idx,
        }
        return {cx.fn(n).findex.value: fn for n, fn in by_name.items()}

    def test_started_drop_stamps_drop_prep_even_with_zero_complete(self):
        p = _fresh()
        fac = Obj(kind='Fremen')
        ctrl = Obj(owner=fac, aiOrders=Obj(orders=[]))
        mil = Obj(controller=ctrl)
        p.setup('build_sdrop')
        cx = p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=500.0)))
        p.handlers.update(self._sdrop_handlers(cx, complete=[], started=[Obj(id=SD_OP)]))
        p.regs.update({0: mil, 1: float(SD_CHECK)})
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertEqual(p.maps[p.map_ids[bks.DROP_PREP]].get(fac), 500.0)
        self.assertNotIn(fac, p.maps[p.map_ids[bks.DROP_HELD]])

    def test_foothold_capture_drop_casts_when_low_and_holds_when_full(self):
        fac = Obj(kind='Smugglers')
        fz = Obj(owner=None, id=5)
        fv = Obj(posx=300.0, posy=0.0, owner=None, zone=fz)
        for sup, want_cast in ((40.0, True), (140.0, False)):
            with self.subTest(sup=sup):
                p = _fresh()
                armies = [Obj(posx=290.0, posy=0.0, owner=fac, supply=sup, maxSupply=150.0, losing=True) for _ in range(3)]
                fac['armies'] = Arr(armies)
                ctrl = Obj(owner=fac, aiOrders=Obj(orders=[]))
                mil = Obj(controller=ctrl)
                p.setup('build_sdrop')
                cx = p.frame['cx']
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=600.0)))
                p.maps[p.map_ids[bks.FOOT_ANNEX]][fac] = fv
                p.maps[p.map_ids[bks.FOOT_CLAIM]][fv] = fac
                p.maps[p.map_ids[bks.FOOT_CLAIM_T]][fv] = 595.0
                p.handlers.update(self._sdrop_handlers(cx, complete=[Obj(id=SD_OP, hasBeenUsed=False)]))
                p.regs.update({0: mil, 1: float(SD_CHECK)})
                self.assertEqual(p.run(0, {'end'}), 'end')
                self.assertEqual([r for r in p.logs if r.get('e') == 'trap'], [])
                casts = [r for r in p.logs if r.get('e') == 'sdrop' and r.get('act') == 'cast' and r.get('why') == 'foot']
                self.assertEqual(len(casts), 1 if want_cast else 0)
                if want_cast:
                    self.assertGreater(p.maps[p.map_ids[bks.DROP_ZONES]][fac][fz], 600.0)
                else:
                    self.assertEqual(p.maps[p.map_ids[bks.DROP_FREE]].get(fac), 600.0)

    def test_active_foot_annex_blocks_unrelated_neutral_trip_lock(self):
        p = _fresh()
        fac = Obj(kind='Smugglers')
        lead = Obj(kind='Atreides')
        fv = Obj(posx=300.0, posy=0.0, owner=None, zone=Obj(owner=None, id=5))
        other_v = Obj(posx=800.0, posy=0.0, owner=None, zone=Obj(owner=None, id=6))
        a = Obj(posx=200.0, posy=0.0, owner=fac, supply=100.0, maxSupply=150.0)
        order = Obj(type=MILITARY, targetType=T_STRUCT, phase=3, target=other_v, units=[a], siegeAction='Annex')
        fac['armies'] = Arr([])
        ctrl = Obj(owner=fac, aiOrders=Obj(orders=[order]))
        mil = Obj(controller=ctrl)
        p.setup('build_sdrop')
        cx = p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=700.0)))
        p.maps[p.map_ids[bks.V_TGT]][fac] = lead
        p.maps[p.map_ids[bks.FOOT_ANNEX]][fac] = fv
        p.maps[p.map_ids[bks.FOOT_CLAIM]][fv] = fac
        p.maps[p.map_ids[bks.FOOT_CLAIM_T]][fv] = 695.0
        p.handlers.update(self._sdrop_handlers(cx, complete=[Obj(id=SD_OP, hasBeenUsed=False)]))
        p.handlers[p.frame['land']] = lambda f, e: 400.0
        p.regs.update({0: mil, 1: float(SD_CHECK)})
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertNotIn(fac, p.maps[p.map_ids[bks.DROP_LOCK]])
        self.assertEqual(p.maps[p.map_ids[bks.DROP_FREE]].get(fac), 700.0)


class AgentKickGuildTests(unittest.TestCase):
    """`build_agent_kick` secures `ISpaceGuild 1` (`MSupplyDrop`) for level >= 2 base-kill campaign members."""

    def _run_kick(self, *, level, counts, kind='Harkonnen', preparer=True, slots=2):
        us = Obj(kind=kind)
        other = Obj(kind='Fremen')
        lead = Obj(kind='Atreides')
        facs = [us, lead] if preparer else [other, us, lead]
        state = Obj(time=1200.0, factions=Arr(facs))
        p = _fresh()
        p.setup('build_agent_kick')
        cx = p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[p.map_ids[bks.PLAN_LEVEL]][us] = level
        p.maps[p.map_ids[bks.V_TGT]][us] = lead
        us['spyManager'] = Obj()
        counts = dict(counts)
        agents = {}

        def donor(spying, cat, faction):
            if counts.get(cat, 0) <= 0:
                return None
            agents[cat] = agents.get(cat) or Obj(cat=cat)
            return agents[cat]

        def assign(agent, goal, *flags):
            counts[agent['cat']] -= 1
            counts[goal] = counts.get(goal, 0) + 1
            agent['cat'] = goal

        by_name = {
            'ent.Faction.get_spyManager': lambda f: f.get('spyManager'),
            '$HSpying.getAssignmentFromInfiltration': lambda c, f: c,
            'logic.faction.SpyManager.getNbSlots': lambda s, a: slots,
            'logic.faction.SpyManager.getNbAgentsAssignedOnSlot': lambda s, a: counts.get(a, 0),
            'logic.ai.Spying.getRandomAgentInAssignment': donor,
            'logic.faction.Agent.assign': assign,
            'logic.state.State.areAtWar': lambda s, a, b: True,
        }
        for name, fn in by_name.items():
            p.handlers[cx.fn(name).findex.value] = fn
        p.regs[0] = Obj(f=us)
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertEqual([r for r in p.logs if r.get('e') == 'trap'], [])
        return p, counts

    def test_preparer_with_landsraad_satisfied_moves_excess_field_agent_to_guild(self):
        # 172353 Harkonnen at g=1170: IField=3, ILandsraad=2, IChoam=1, ISpaceGuild=0
        p, counts = self._run_kick(level=2, counts={'IField': 3, 'ILandsraad': 2, 'IChoam': 1, 'ISpaceGuild': 0})
        self.assertEqual(counts['ISpaceGuild'], 1)
        self.assertEqual(counts['IField'], 2)
        self.assertEqual(counts['ILandsraad'], 2)
        moves = [r for r in p.logs if r.get('e') == 'agmove']
        self.assertEqual(len(moves), 1)
        self.assertEqual(moves[0]['src'], 'IField')

    def test_non_preparer_level2_member_gets_guild_without_touching_landsraad(self):
        p, counts = self._run_kick(level=2, preparer=False, counts={'IField': 2, 'IChoam': 2, 'ISpaceGuild': 0})
        self.assertEqual(counts['ISpaceGuild'], 1)
        self.assertEqual(counts['IChoam'], 1)
        self.assertEqual(counts.get('ILandsraad', 0), 0)

    def test_never_steals_below_floors_or_for_level_below_2(self):
        _, c1 = self._run_kick(level=2, counts={'IField': 2, 'ILandsraad': 2, 'IChoam': 1, 'ISpaceGuild': 0})
        self.assertEqual(c1['ISpaceGuild'], 0)
        _, c2 = self._run_kick(level=1, counts={'IField': 4, 'IChoam': 3, 'ISpaceGuild': 0})
        self.assertEqual(c2['ISpaceGuild'], 0)


if __name__ == '__main__':
    unittest.main()
