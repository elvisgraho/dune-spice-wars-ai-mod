"""Contract and regression tests for base-kill conversion fixes (20261219-194701 + 13-match audit).

Verifies:
1. `bkcamp/go.py` + `raze.py`:
   - (1a) `gr_mk` bypasses `_ready_gate`'s `striking` rejection for protected marchers in `strc` (en-route strike),
     preserving `GO_PW` and `GO_PW_NOW` instead of zeroing them;
   - (1b) when `apok=True`, ready armies inside `BC_KS_RING + BC_KS_AT`, or departed marchers / fighting armies within
     `BC_APPROACH + 60` of `be`, count into `GO_PW_NOW` (`gprs`) while staging / non-fighting foothold armies stay out;
     and `raze.py` `dr_wv_ok` launches those near-base armies directly into the wave (`dr_sp`) instead of walking them
     back to `(apx, apy)`;
   - (1c) `gobasis.py`, `go.py`, `screen.py` ignore stale/cross-base `GO_PW` / `GO_APPR` posts (`GO_PW_B`, `GO_APPR_B`,
     and `gt == 0` on a new base's first `gomc` row);
   - (1d) `ring.py` (`kring`) prefers any safe non-sand bearing on the non-crossing semicircle over open sand, while
     never crossing the base's guns for rock.
2. `bkcamp/phase.py`:
   - (2a) `press` ETA (`sp_pk`), Phase-1 near bar (`p1`), `BC_MUSTER_MAX` fallback (`p1b`), and `p_rearm` compare
     pooled coalition power `max(mm_, mc)` against coalition bars while blocking an empty faction (`mm_ == 0`) from
     solo-triggering;
   - (2b) `keta` scan (`ks_ll`) requires `bks.same_base(fx2, be)` and `areAtWar(fx2, ld)`.
3. `bkcamp/raze.py`:
   - `_route_move` zone hops at `dr_mv` route through `dr_hop` -> `_march_admit` (`MARCH_GO`, `MARCH_BASE`, `P_RAZE`
     claim) without double-incrementing `n`.
4. `bkcamp/muster.py`:
   - `cfhold` pullback marchers (`cfm=True`) jump to `mu_st` instead of diverting to an active foothold `ffv`.
5. `sdrop.py`:
   - pre-strike (`bks.STRIKE` absent), base-kill Supply Drop holds for armies outside `cbbz` or at high supply inside
     `cbbz`, and casts when `BC_SD_N+` non-mech armies are inside `cbbz` with low supply (`<= BC_SD_PRE_LOW`);
     once `bks.STRIKE` is active, casts for `BC_SD_N+` off-own-land armies within `BC_SD_R` at any supply.
6. `victory.py`:
   - overdue Phase-1 `asm` clock (`pex >= VP_ASM_D`, no `GO_DUE`) clamps `pdu` / `lnd` to `0.0` instead of inflating
     `abs(VP_ASM_D - pex)`."""
import math
import unittest

from campaign_probe import Obj, Probe
from rules import bkstate as bks
from rules.bkcamp.gobasis import GO_APPR_B, GO_PW_B
from rules.bkcamp.phase import BC_MUSTER_MAX, BC_PRESS_RATE_T
from rules.sdrop import BC_SD_N, BC_SD_PRE_LOW, BC_SD_R
from rules.victory import VP_ASM_D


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


class GoStrcAndNearBaseRingTests(unittest.TestCase):
    """Bugs 1a & 1b: `gr_mk` `strc` bypass, `gprs` near-base counting, and `raze.py` `dr_wv_ok` consistency."""

    def _run_ga(self, armies, *, stg, gcr=800.0, fac=None, t=5420.0, gt=5415.0,
                marchers=(), strc=(), striking_set=()):
        fac = fac if fac is not None else Obj(kind='Fremen')
        leader = Obj(kind='Atreides')
        base = Obj(posx=0.0, posy=0.0, owner=leader, mainBase=True)
        p = _fresh()
        m = p.map_ids
        p.maps[m[bks.GO]][base] = gt
        p.maps[m[bks.PHASE]][base] = 2
        for a in marchers:
            a['owner'] = fac
            p.maps[m[bks.MARCH_GO]][a] = gt
            p.maps[m[bks.MARCH_BASE]][a] = base
        for a in strc:
            p.maps[m['strc']][a] = 1
        p.setup('_emit_go', fac=fac, be=base, stg=stg, gcr=gcr, my=armies, mlen=len(armies), j=0,
                orders=[], t=t, gt=gt, zero=0.0, spd_ref=None, gmt=0.0, gmtr=0.0,
                apok=True, apx=130.0, apy=0.0, garr=[], grdy=[], gpw=0.0, gprs=0.0, gsup=0.0,
                gparr=0.0, ghold=0.0, gpn=0, gp80=0, nlow=0, nlsp=0, nbusy=0, ndd=0, nrch=0,
                amp_g=0, amp_r=0)
        hp, cx = p.frame['helpers'], p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=t)))
        by_name = {'ent.Entity.isFighting': lambda e: e.get('fighting', False)}
        p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
        p.handlers.update({
            hp['striking']: lambda e: e in striking_set,
            hp['wormonly']: lambda e: False,
            hp['rlenm']: lambda e, b, pad: math.hypot(e.get('posx', 0.0) - b.get('posx', 0.0),
                                                      e.get('posy', 0.0) - b.get('posy', 0.0)),
            hp[('agate', True, True, False, True)]: lambda a, b: True,
            hp[('agate', False, True, False, False)]: lambda a, b: True,
            hp[('agate', False, True, True, False)]: lambda a, b: a.get('march_ok', True),
        })
        self.assertEqual(p.run('ga', {'ksw'}), 'ksw')
        return p, fac, base

    def test_1a_strc_marcher_keeps_go_pw_and_gprs(self):
        stg = Obj(posx=600.0, posy=0.0)
        a_strc = Obj(posx=125.0, posy=5.0, power=240000.0)
        a_other_strike = Obj(posx=125.0, posy=10.0, power=180000.0)
        p, fac, _ = self._run_ga(
            [a_strc, a_other_strike], stg=stg,
            marchers=(a_strc, a_other_strike),
            strc=(a_strc,),
            striking_set={a_strc, a_other_strike},
        )
        self.assertEqual(p.maps[p.map_ids[bks.GO_PW]][fac], 240000.0)
        self.assertEqual(p.maps[p.map_ids[bks.GO_PW_NOW]][fac], 240000.0)

    def test_1b_near_base_fighters_and_marchers_count_in_gprs_while_staging_and_idle_foothold_stay_out(self):
        stg = Obj(posx=600.0, posy=0.0)
        # Inside BC_KS_RING + BC_KS_AT (175), off ap=(130, 0) by > 45
        in_ring_radius = Obj(posx=0.0, posy=120.0, power=110000.0)
        # Departed marcher within BC_APPROACH + 60 (310), off ap=(130, 0)
        near_marcher = Obj(posx=200.0, posy=150.0, power=130000.0)
        # Fighting army within BC_APPROACH + 60 (310)
        near_fighter = Obj(posx=-220.0, posy=0.0, power=150000.0, fighting=True, isFighting=True)
        # Idle non-marcher at a foothold (250 from base, > 175): must NOT solo-trigger gprs
        idle_foothold = Obj(posx=250.0, posy=0.0, power=200000.0)
        # Far staging army (600 from base): must NOT count in gprs
        far_staging = Obj(posx=600.0, posy=0.0, power=300000.0)
        p, fac, _ = self._run_ga(
            [in_ring_radius, near_marcher, near_fighter, idle_foothold, far_staging],
            stg=stg, marchers=(near_marcher,),
        )
        self.assertEqual(p.maps[p.map_ids[bks.GO_PW]][fac], 890000.0)
        self.assertEqual(p.maps[p.map_ids[bks.GO_PW_NOW]][fac], 390000.0)

    def test_1b_raze_dr_wv_ok_launches_near_base_armies_into_wave(self):
        fac = Obj(kind='Fremen')
        base = Obj(posx=0.0, posy=0.0, mainBase=True)
        gt = 5415.0
        for name, army, is_marcher, want in (
            ('inside ring radius off ap', Obj(posx=0.0, posy=120.0, owner=fac), False, 'dr_sp'),
            ('marcher within approach+60', Obj(posx=200.0, posy=150.0, owner=fac), True, 'dr_sp'),
            ('non-marcher at 250 walks to ap', Obj(posx=250.0, posy=0.0, owner=fac), False, 'dr_wvm'),
        ):
            with self.subTest(name=name):
                p = _fresh()
                m = p.map_ids
                p.maps[m[bks.GO]][base] = gt
                p.maps[m[bks.PHASE]][base] = 2
                if is_marcher:
                    p.maps[m[bks.MARCH_GO]][army] = gt
                    p.maps[m[bks.MARCH_BASE]][army] = base
                dq = math.hypot(army['posx'], army['posy'])
                p.setup('_emit_raze', fac=fac, be=base, dx_=army, dq=dq, apx=130.0, apy=0.0, dpq=0.0, dwm=0.0)
                self.assertEqual(p.run('dr_wv_ok', {'dr_sp', 'dr_wvm'}), want)


class StaleCrossBasePostsTests(unittest.TestCase):
    """Bug 1c: stale/cross-base GO_PW and GO_APPR posts are ignored across target base switches."""

    def test_gobasis_ignores_tabr_stale_posts_on_new_base_arrakeen(self):
        atreides = Obj(kind='Atreides')
        hark, frem = Obj(kind='Harkonnen'), Obj(kind='Fremen')
        tabr = Obj(posx=1000.0, posy=500.0, owner=Obj(kind='Fremen'))
        arrakeen = Obj(posx=0.0, posy=0.0, owner=atreides)
        p = _fresh()
        m = p.map_ids
        p.wars.add(frozenset({hark, atreides}))
        p.wars.add(frozenset({frem, atreides}))
        p.maps[m[bks.CAMP_BASE]][hark] = arrakeen
        p.maps[m[bks.CAMP_BASE]][frem] = arrakeen
        p.maps[m[bks.PLAN_LEVEL]][hark] = 2
        p.maps[m[bks.PLAN_LEVEL]][frem] = 2
        # Stale posts left behind from an earlier Tabr campaign
        p.maps[m[bks.GO_PW]][hark] = 407647.0
        p.maps[m[bks.GO_PW_T]][hark] = 4000.0
        p.maps[m[GO_PW_B]][hark] = tabr
        p.maps[m[bks.GO_APPR]][hark] = 4000.0
        p.maps[m[GO_APPR_B]][hark] = tabr
        p.maps[m[bks.MO_POST]][hark] = 350000.0
        p.maps[m[bks.P_POST_B]][hark] = arrakeen
        # Case 1: first-go gomc before bcgo[arrakeen] is set (gt == 0)
        st = Obj(time=5005.0, factions=Arr([atreides, hark]))
        p.setup('build_gobasis', be=arrakeen, lg=True)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=st))
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertEqual(p.regs[p.frame['res']], -1.0)
        gomc = [r for r in p.logs if r.get('e') == 'gomc']
        self.assertEqual(len(gomc), 1)
        self.assertEqual(gomc[0]['gp'], 0.0)
        self.assertEqual(gomc[0]['age'], -1.0)
        self.assertFalse(gomc[0]['sent'])
        # Case 2: active go on arrakeen; Harkonnen has recent Tabr post (even within 11 s), Fremen posted Arrakeen
        p.logs.clear()
        p.maps[m[bks.GO]][arrakeen] = 5000.0
        p.maps[m[bks.GO_PW_T]][hark] = 5002.0
        p.maps[m[bks.GO_APPR]][hark] = 5002.0  # Tabr departure must not set `anys` for Arrakeen
        p.maps[m[bks.GO_PW]][frem] = 600000.0
        p.maps[m[bks.GO_PW_T]][frem] = 5003.0
        p.maps[m[GO_PW_B]][frem] = arrakeen
        st2 = Obj(time=5012.0, factions=Arr([atreides, hark, frem]))
        p.setup('build_gobasis', be=arrakeen, lg=False)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=st2))
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertEqual(p.regs[p.frame['res']], 600000.0)

    def test_screen_ignores_wrong_base_or_stale_go_pw(self):
        fac, leader = Obj(kind='Harkonnen'), Obj(kind='Atreides', structures=Arr([]))
        tabr, arrakeen = Obj(posx=1000.0, posy=0.0, zone=Obj()), Obj(posx=0.0, posy=0.0, zone=Obj())
        apz = Obj()
        p = _fresh()
        m = p.map_ids
        p.maps[m[bks.MO_POST]][fac] = 500000.0
        p.maps[m[bks.GO_PW]][fac] = 407647.0
        p.maps[m[bks.GO_PW_T]][fac] = 5000.0
        p.maps[m[GO_PW_B]][fac] = tabr
        p.setup('_emit_go', fac=fac, be=arrakeen, ld=leader, apz=apz, t=5005.0, zero=0.0, my=[], mlen=0, j=0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=5005.0)))
        self.assertEqual(p.run('apz_d', {'ga'}), 'ga')
        self.assertEqual(p.maps[m['bcsrz']][fac], 500000.0)


class RingNonSandPreferenceTests(unittest.TestCase):
    """Bug 1d: `ring.py` (`kring`) strongly prefers safe non-sand bearings without crossing the base's guns."""

    def _pick_ring(self, *, sand_fn, stg_pos=(700.0, 0.0)):
        fac = Obj(kind='Fremen')
        ld = Obj(kind='Atreides', structures=Arr([]))
        base = Obj(posx=0.0, posy=0.0, owner=ld)
        stg = Obj(posx=stg_pos[0], posy=stg_pos[1])
        world = Obj()
        p = _fresh()
        m = p.map_ids
        p.maps[m[bks.CAMP_BASE]][fac] = base
        p.maps[m[bks.STAGING]][fac] = stg
        p.setup('_emit_go', fac=fac, be=base, ld=ld, stg=stg, gt=100.0, t=200.0, apx=0.0, apy=0.0,
                apok=False, zero=0.0, st=Obj(factions=Arr([fac, ld])))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=200.0), world=world))
        worm_zone = Obj(desert=False, wormActivity=1)
        by_name = {
            'world.WorldBase.isSandAt': lambda w, x, y: sand_fn(x, y),
            'world.World.getZoneAt': lambda w, x, y: worm_zone,
        }
        p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
        self.assertEqual(p.run('ks_ring', {'ks_rd'}), 'ks_rd')
        return p.regs[p.frame['apx']], p.regs[p.frame['apy']], [r for r in p.logs if r.get('act') == 'kring']

    def test_prefers_non_sand_bearing_over_closer_open_sand_bearing(self):
        # Staging at +x (700, 0). Only +y (0, 130) is rock (90 deg off, non-crossing); everything else is open sand.
        x, y, rows = self._pick_ring(sand_fn=lambda px, py: not (abs(px) < 10.0 and py > 100.0))
        self.assertAlmostEqual(x, 0.0, delta=5.0)
        self.assertGreater(y, 100.0)
        self.assertFalse(rows[0]['sand'])

    def test_never_crosses_guns_for_rock(self):
        # Staging at +x (700, 0). Only -x (-130, 0) is rock (180 deg off -> crosses guns, pen=10). Must stay on +x sand.
        x, _, rows = self._pick_ring(sand_fn=lambda px, py: not (px < -100.0))
        self.assertGreater(x, 100.0)
        self.assertTrue(rows[0]['sand'])


class PhaseCoalitionMcAndKetaTests(unittest.TestCase):
    """Bugs 2a & 2b: pooled coalition `mc` across all 4 phase.py sites and `keta` scan filtering."""

    def test_2a_press_eta_uses_pooled_mc(self):
        fac, base = Obj(kind='Fremen'), Obj(life=1.0)
        p = _fresh()
        p.maps[p.map_ids[bks.PRESS_CUT]][fac] = 100.0
        p.maps[p.map_ids[bks.KILL_FIT]][fac] = 450.0  # 350 s left; lead 150 s -> needs ETA <= 200 s
        # Local mm_ = 300k would imply (1.0M-300k)*60/300k = 140s + 150s = 290s vs... use tighter fit=330 (230s left, lead 150 -> need <= 80s):
        # mm_=300k -> (1.0M-300k)*60/300k = 140s + 150 = 290 > 230 (would zero spq!)
        # mc=900k  -> (1.0M-900k)*60/900k = 6.7s + 150 = 156.7 <= 230 (keeps spq!)
        p.maps[p.map_ids[bks.KILL_FIT]][fac] = 330.0
        p.setup('_emit_phase', fac=fac, be=base, el=float(BC_PRESS_RATE_T + 30), t=100.0,
                dda=800.0, kkill=1.25, pot_bar=1000.0, kill_bar=1000.0, out_bar=1000.0,
                solo=False, solo_flr=False, mm_=300.0, mc=900.0, spq=500.0, zero=0.0)
        self.assertEqual(p.run('sp_pk', {'sp_pn'}), 'sp_pn')
        self.assertEqual(p.regs[p.frame['spq']], 500.0)

    def test_2a_p1_near_bar_uses_mc_and_blocks_empty_faction(self):
        fac, base = Obj(kind='Fremen'), Obj(life=1.0)
        # dda=1000, kkill=1.25 -> go bar=1250, near bar=BC_GO_NEAR*1000=600
        # Active partner with mm_=400 (< 600), mc=1300 (>= 1250) -> advances to p_cond (nph=2)
        p = _fresh()
        p.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, ph=1, nph=1, dd=1000.0,
                mm_=400.0, pm=1300.0, mn=0.0, thr=0.0, dda=1000.0, kkill=1.25, kout=1.25,
                pot_bar=1250.0, kill_bar=1250.0, out_bar=1250.0, solo=False, solo_flr=False,
                el=10.0, t=100.0, urg=False, kit=True, ksab=False, keta=1e9, zero=0.0, anv=False, anq=-1, gmc=0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.assertEqual(p.run('p1', {'p_cond', 'p_none'}), 'p_cond')
        self.assertEqual(p.regs[p.frame['nph']], 2)
        # Empty faction (mm_=0, mc=1300) must NOT solo-trigger 1 -> 2
        p2 = _fresh()
        p2.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, ph=1, nph=1, dd=1000.0,
                 mm_=0.0, pm=1300.0, mn=0.0, thr=0.0, dda=1000.0, kkill=1.25, kout=1.25,
                 pot_bar=1250.0, kill_bar=1250.0, out_bar=1250.0, solo=False, solo_flr=False,
                 el=10.0, t=100.0, urg=False, kit=True, ksab=False, keta=1e9, zero=0.0, anv=False, anq=-1, gmc=0)
        p2.maps[p2.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        self.assertEqual(p2.run('p1', {'p_cond', 'p_none'}), 'p_none')

    def test_2a_p1b_even_fallback_and_rearm_use_mc(self):
        fac, base = Obj(kind='Fremen'), Obj(life=1.0)
        # p1b: el >= BC_MUSTER_MAX, dd=1000 -> BC_EVEN*dd=1000; mm_=450, mc=1100 -> p_set (nph=2)
        p = _fresh()
        p.setup('_emit_phase', bsc=1.0, mc=1100.0, fac=fac, be=base, ph=1, nph=1, dd=1000.0,
                mm_=450.0, pm=1100.0, thr=0.0, dda=1000.0, kkill=1.25, kout=1.25,
                pot_bar=1250.0, kill_bar=1250.0, out_bar=1250.0, solo=False, solo_flr=False,
                el=float(BC_MUSTER_MAX + 5), t=400.0, urg=False, kit=True, ksab=False, keta=1e9, zero=0.0, anv=False, anq=-1, gmc=0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=400.0)))
        self.assertEqual(p.run('p1b', {'p_set', 'p_none', 'p_cond'}), 'p_set')
        self.assertEqual(p.regs[p.frame['nph']], 2)
        # p_rearm: mm_=400 (< BC_GO_NEAR*1000=600), mc=1300, coalition GO_PW=800 -> stays phase 2
        partner = Obj(kind='Harkonnen')
        p2 = _fresh()
        m = p2.map_ids
        for f, gp in ((fac, 400.0), (partner, 400.0)):
            p2.maps[m[bks.CAMP_BASE]][f] = base
            p2.maps[m[bks.GO_PW_T]][f] = 1000.0
            p2.maps[m[bks.GO_PW]][f] = gp
            p2.maps[m[GO_PW_B]][f] = base
        p2.setup('_emit_phase', bsc=1.0, mc=1300.0, fac=fac, be=base, ph=2, nph=2, mm_=400.0, pm=1300.0,
                 dda=1000.0, kkill=1.25, pot_bar=1250.0, kill_bar=1250.0, out_bar=1250.0,
                 solo=False, solo_flr=False, t=1000.0, zero=0.0, st=Obj(factions=Arr([fac, partner])))
        self.assertEqual(p2.run('p_rearm', {'p_set'}), 'p_set')
        self.assertEqual(p2.regs[p2.frame['nph']], 2)

    def test_2b_keta_ignores_other_base_and_non_at_war_factions(self):
        fac, ld = Obj(kind='Fremen'), Obj(kind='Atreides')
        other_base_fac, peace_fac, valid_fac = Obj(kind='Smugglers'), Obj(kind='Corrino'), Obj(kind='Harkonnen')
        be, other_be = Obj(), Obj()
        p = _fresh()
        m = p.map_ids
        p.wars.add(frozenset({other_base_fac, ld}))
        p.wars.add(frozenset({valid_fac, ld}))
        # other_base_fac: at war, ETA=10, but bound to other_be -> ignored
        # peace_fac: bound to be, ETA=20, but NOT at war with ld -> ignored
        # ld itself: ETA=5, not at war with itself -> ignored
        # valid_fac: bound to be, at war with ld, ETA=180 -> chosen!
        for f, b_, eta in ((other_base_fac, other_be, 10.0), (peace_fac, be, 20.0), (ld, be, 5.0), (valid_fac, be, 180.0)):
            p.maps[m[bks.CAMP_BASE]][f] = b_
            p.maps[m[bks.LAND_L2]][f] = 998.0
            p.maps[m[bks.KIT_ETA]][f] = eta
        p.setup('_emit_phase', fac=fac, ld=ld, be=be, t=1000.0, st=Obj(factions=Arr([other_base_fac, peace_fac, ld, valid_fac])))
        self.assertEqual(p.run('ks_kd', {'ks_ld'}), 'ks_ld')
        self.assertEqual(p.regs[p.frame['keta']], 180.0)


class RazeHopAdmitAndMusterCfholdTests(unittest.TestCase):
    """Fixes 3 & 4: `raze.py` `_route_move` hop admits wave reinforcements; `muster.py` `cfhold` skips `ffv`."""

    def test_3_raze_route_move_hop_admits_without_double_counting_n(self):
        fac = Obj(kind='Fremen')
        z_from, z_hop, z_to = Obj(id=1), Obj(id=2, center=Obj(x=300.0, y=0.0)), Obj(id=3)
        base = Obj(posx=0.0, posy=0.0, zone=z_to)
        army = Obj(posx=500.0, posy=0.0, owner=fac, zone=z_from, action=None)
        p = _fresh()
        m = p.map_ids
        p.maps[m[bks.GO]][base] = 100.0
        p.setup('_emit_raze', fac=fac, be=base, dob=base, dx_=army, ddep=True, n=0, t=150.0, gt=100.0, zero=0.0)
        hp, cx = p.frame['helpers'], p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=150.0)))
        claimed = []
        p.handlers.update({
            hp['route']: lambda a, b: z_hop,
            hp['route_nw']: lambda a, b: z_hop,
            hp['rhop']: lambda *a: None,
            hp['claim']: lambda a, pr: (claimed.append((a, pr)), True)[1],
        })
        da = cx.fn('ent.Entity.doAction')
        rt = cx.code.types[da.type.value].definition.ret.value
        ok_idx = [c.name.resolve(cx.code) for c in cx.code.types[rt].definition.constructs].index('Success')
        by_name = {
            'ent.Entity.getActionDesc': lambda e: None,
            'ent.MobileEntity.get_pathGrid': lambda e: None,
            'ent.Zone.getCenter': lambda z: z.get('center'),
            'ent.Entity.doAction': lambda *a: (ok_idx, ()),
        }
        p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
        self.assertEqual(p.run('dr_mv', {'dr', 'dr_mf'}), 'dr')
        self.assertEqual(p.regs[p.frame['n']], 1)  # incremented once, not twice
        self.assertEqual(p.maps[m[bks.MARCH_GO]][army], 100.0)
        self.assertIs(p.maps[m[bks.MARCH_BASE]][army], base)
        self.assertTrue(claimed)

    def test_4_muster_cfhold_marcher_skips_ffv_and_goes_to_mu_st(self):
        fac = Obj(kind='Fremen')
        stg = Obj(posx=600.0, posy=0.0)
        ffv = Obj(posx=300.0, posy=0.0)
        army = Obj(posx=200.0, posy=0.0, owner=fac)
        p = _fresh()
        p.setup('_emit_muster', fac=fac, x=army, stg=stg, ffv=ffv, fsv=None, cfm=True, fighting=False,
                att=False, vsm=False)
        hp = p.frame['helpers']
        p.handlers[hp['striking']] = lambda e: False
        p.handlers[hp['wormonly']] = lambda e: False
        self.assertEqual(p.run('mu_owned', {'mu_st', 'mu_nff', 'mu_ffl', 'mu'}), 'mu_st')


class SdropBasekillAndVictoryAsmTests(unittest.TestCase):
    """Fixes 5 & 6: `sdrop.py` pre-strike/post-strike gating and `victory.py` overdue `asm` clamp."""

    def _run_basekill_sdrop(self, armies, *, strike=False, base_zone=None, fac=None, leader=None):
        fac = fac if fac is not None else Obj(kind='Fremen')
        leader = leader if leader is not None else Obj(kind='Atreides')
        bz = base_zone if base_zone is not None else Obj(owner=leader, id=9)
        base = Obj(posx=0.0, posy=0.0, owner=leader, zone=bz, mainBase=True)
        leader['base'] = base
        leader['mainBases'] = [base]
        p = _fresh()
        m = p.map_ids
        p.maps[m[bks.PLAN_LEVEL]][fac] = 2
        p.maps[m[bks.V_TGT]][fac] = leader
        p.maps[m[bks.CAMP_BASE]][fac] = base
        p.maps[m[bks.PHASE]][base] = 2
        p.maps[m[bks.SEEN]][base] = 1000.0
        if strike:
            p.maps[m[bks.STRIKE]][base] = 990.0
        fac['armies'] = Arr(armies)
        p.setup('build_sdrop', fac=fac, t=1000.0, zi=0, zero=0.0, sdz={})
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=1000.0)))
        return p.run('emerg', {'cb_go', 'emerg2'}), p

    def test_5_pre_strike_holds_outside_or_high_supply_and_casts_when_in_zone_low_or_post_strike(self):
        fac, leader = Obj(kind='Fremen'), Obj(kind='Atreides')
        bz = Obj(owner=leader, id=9)
        adj_z = Obj(owner=leader, id=8)
        own_z = Obj(owner=fac, id=1)
        # Pre-strike, 3 armies outside bz (in adjacent enemy zone within BC_SD_R): HOLD
        in_r = float(BC_SD_R - 10)
        outside = [Obj(posx=in_r, posy=0.0, supply=30.0, maxSupply=100.0, zone=adj_z, power=100.0) for _ in range(BC_SD_N)]
        stop, _ = self._run_basekill_sdrop(outside, strike=False, base_zone=bz, fac=fac, leader=leader)
        self.assertEqual(stop, 'emerg2')
        # Pre-strike, 3 armies inside bz at high supply (0.85 > BC_SD_PRE_LOW): HOLD
        in_high = [Obj(posx=100.0, posy=0.0, supply=85.0, maxSupply=100.0, zone=bz, power=100.0) for _ in range(BC_SD_N)]
        stop, _ = self._run_basekill_sdrop(in_high, strike=False, base_zone=bz, fac=fac, leader=leader)
        self.assertEqual(stop, 'emerg2')
        # Pre-strike, 3 armies inside bz with one <= BC_SD_PRE_LOW: CAST (`cb_go`)
        in_low = [
            Obj(posx=100.0, posy=0.0, supply=80.0, maxSupply=100.0, zone=bz, power=100.0),
            Obj(posx=100.0, posy=0.0, supply=70.0, maxSupply=100.0, zone=bz, power=100.0),
            Obj(posx=100.0, posy=0.0, supply=BC_SD_PRE_LOW * 100.0, maxSupply=100.0, zone=bz, power=100.0),
        ]
        stop, _ = self._run_basekill_sdrop(in_low, strike=False, base_zone=bz, fac=fac, leader=leader)
        self.assertEqual(stop, 'cb_go')
        # Post-strike, 3 armies off own land within BC_SD_R at high supply: CAST (`cb_go`)
        stop, _ = self._run_basekill_sdrop(outside, strike=True, base_zone=bz, fac=fac, leader=leader)
        self.assertEqual(stop, 'cb_go')
        # Post-strike, armies on own land do NOT count toward BC_SD_N
        on_own = [Obj(posx=in_r, posy=0.0, supply=80.0, maxSupply=100.0, zone=own_z, power=100.0) for _ in range(BC_SD_N)]
        stop, _ = self._run_basekill_sdrop(on_own, strike=True, base_zone=bz, fac=fac, leader=leader)
        self.assertEqual(stop, 'emerg2')

    def test_6_victory_overdue_asm_clamps_to_zero(self):
        for pex, want_lnd in ((VP_ASM_D + 15.0, 0.0), (2.0, VP_ASM_D - 2.0)):
            with self.subTest(pex=pex):
                p = _fresh()
                p.setup('build_victory_tick', cpi=1, pex=pex, dd=12.0, pdu=0.0, raw=0.0, lnd=0.0, mode='')
                self.assertEqual(p.run('v_nodue', {'v_run'}), 'v_run')
                self.assertAlmostEqual(p.regs[p.frame['lnd']], want_lnd, places=6)
                self.assertAlmostEqual(p.regs[p.frame['raw']], 12.0 + want_lnd, places=6)


if __name__ == '__main__':
    unittest.main()
