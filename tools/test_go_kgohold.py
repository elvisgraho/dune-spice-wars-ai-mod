"""Contract and regression tests for the coalition `go` / `kgohold` / `GO_PW` fixes (20261219-163040 g5415-5480, 20261219-120413 g5620-6135).

Verifies:
1. `go.py` + `shared.py` (`GO_PW` / `bcgp`, `_ready_gate` count call, `ga` staging circle):
   - ready armies standing at staging (far from the ring, `dist > BC_APPROACH + 60`) are summed into `GO_PW` (`bcgp`),
     not dropped by the removed legacy `rarr` ring filter;
   - `gfar` / unready / already-wave-launched armies are excluded from `GO_PW`;
   - armies in takeable vanilla orders (e.g. a walking neutral Annex) pass the count gate into `GO_PW` without mutating
     the order's `units`;
   - armies inside `numbers.py`'s staging circle (`dist(y, be) <= gcr` and `dist(y, stg) <= gcr - 50`) enter `garr` and
     `GO_PW`, while armies behind staging (`dist(y, be) > gcr`) stay excluded.
2. `gobasis.py` (`build_gobasis`):
   - waits (returns `-1.0`) while an active level-2 at-war bound member has not yet posted `GO_PW_T >= gt` inside the
     first `2 * BC_T` s of a go (no premature partial-post `kgohold`);
   - once all active members post, returns the exact sum across fresh posts;
   - ignores non-active bound members (level < 2 or at peace with the base owner) so they never block evaluation;
   - ignores stale posts (`now - pt > 2 * BC_T + 1`) and stops waiting once `now - gt >= 2 * BC_T`;
   - returns `-1.0` once any member has departed (`GO_APPR >= gt`).
3. `phase.py` (`p_held` / `BC_GOHOLD`):
   - `2 -> 1` (`kgohold`) holds on Pass 1 (`q < BC_GOHOLD`) and transitions to `p_set` on Pass 2 (`q >= BC_GOHOLD`,
     inside `go.py`'s `2 * BC_T + 1` pre-departure sync window), while `1 -> 0` still requires `BC_HOLD`.
4. `screen.py` (`emit_screen`):
   - populates `bcsrz` from `MO_POST` on pass 1 when `GO_PW` is absent/0 and refreshes `bcsrz` from `GO_PW` on subsequent
     passes even while the 20 s village scan stays throttled."""
import math
import unittest

from campaign_probe import Obj, Probe
from rules import bkstate as bks
from rules.bkcamp.phase import BC_GOHOLD, BC_HOLD
from rules.bkcamp.shared import BC_T
from rules.thresholds import MILITARY, REGROUP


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


class GoReadyPowerAndStagingCircle(unittest.TestCase):
    """`go.py` posts dispatch-ready power (`GO_PW`) for armies at staging, not only armies on the legacy ring."""

    def _run_ga(self, armies, *, stg, gcr, fac=None, orders=None, t=5415.2, gt=5415.0, wave_left=None):
        fac = fac if fac is not None else Obj(kind='Fremen')
        leader = Obj(kind='Atreides')
        base = Obj(posx=0.0, posy=0.0, owner=leader)
        p = _fresh()
        p.setup('_emit_go', fac=fac, be=base, stg=stg, gcr=gcr, my=armies, mlen=len(armies), j=0,
                orders=orders or [], t=t, gt=gt, zero=0.0, spd_ref=None, gmt=0.0, gmtr=0.0,
                apok=True, apx=130.0, apy=0.0, garr=[], grdy=[], gpw=0.0, gprs=0.0, gsup=0.0,
                gparr=0.0, ghold=0.0, gpn=0, gp80=0, nlow=0, nlsp=0, nbusy=0, ndd=0, nrch=0)
        hp, cx = p.frame['helpers'], p.frame['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=t)))
        if wave_left:
            for a, wt in wave_left.items():
                p.maps[p.map_ids[bks.WAVE_LEFT]][a] = wt
        p.handlers.update({
            hp['rlenm']: lambda e, b, pad: math.hypot(e.get('posx', 0.0) - b.get('posx', 0.0),
                                                      e.get('posy', 0.0) - b.get('posy', 0.0)),
            hp[('agate', True, True, False, True)]: lambda a, b: a.get('reach', True),
            hp[('agate', False, True, False, False)]: lambda a, b: a.get('ready_reach', a.get('reach', True)),
            hp[('agate', False, True, True, False)]: lambda a, b: a.get('march_ok', True),
        })
        self.assertEqual(p.run('ga', {'ksw'}), 'ksw')
        return p, fac

    def test_staging_armies_populate_go_pw_while_gfar_and_wave_armies_stay_out(self):
        stg = Obj(posx=600.0, posy=0.0)
        # All armies stand near staging (600 away from base, well outside BC_APPROACH + 60 = 310 and BC_KS_AT = 45)
        ready1 = Obj(posx=590.0, posy=10.0, power=250000.0, reach=True)
        ready2 = Obj(posx=610.0, posy=-10.0, power=300000.0, reach=True)
        gfar = Obj(posx=600.0, posy=20.0, power=400000.0, reach=False)
        refill = Obj(posx=605.0, posy=0.0, power=150000.0, reach=True, ready_reach=False)
        launched = Obj(posx=120.0, posy=0.0, power=200000.0, reach=True)
        p, fac = self._run_ga([ready1, ready2, gfar, refill, launched], stg=stg, gcr=800.0,
                              wave_left={launched: 5415.1})
        self.assertEqual(p.maps[p.map_ids[bks.GO_PW]][fac], 550000.0)
        self.assertEqual(p.maps[p.map_ids[bks.GO_PW_T]][fac], 5415.2)
        self.assertEqual(p.maps[p.map_ids[bks.GO_PW_NOW]][fac], 0.0)  # none on the ring yet

    def test_takeable_neutral_siege_counts_in_go_pw_without_mutating_order(self):
        stg = Obj(posx=500.0, posy=0.0)
        fac = Obj(kind='Fremen')
        a_siege = Obj(posx=510.0, posy=0.0, power=180000.0, owner=fac, reach=True)
        a_other = Obj(posx=515.0, posy=0.0, power=90000.0, owner=fac, reach=True)
        # Neutral village beyond BC_FOOT_NEAR (350): takeable by `_takeable`
        order = Obj(units=[a_siege, a_other], type=MILITARY, priority=3, phase=REGROUP,
                    target=Obj(posx=700.0, posy=0.0, owner=None))
        p, f_out = self._run_ga([a_siege], stg=stg, gcr=700.0, fac=fac, orders=[order])
        self.assertEqual(p.maps[p.map_ids[bks.GO_PW]][f_out], 180000.0)
        self.assertEqual(order['units'], [a_siege, a_other])  # count pass never mutates the order

    def test_staging_circle_matches_numbers_inm(self):
        # stg at (600, 0), gcr = 800 -> in_circle at (500, 260): dist(B)=563 <= 800, dist(stg)=278 <= 750
        # behind at (850, 0): dist(B)=850 > 800 -> excluded
        stg = Obj(posx=600.0, posy=0.0)
        in_circle = Obj(posx=500.0, posy=260.0, power=210000.0, reach=True)
        behind = Obj(posx=850.0, posy=0.0, power=330000.0, reach=True)
        p, fac = self._run_ga([in_circle, behind], stg=stg, gcr=800.0)
        self.assertEqual(p.maps[p.map_ids[bks.GO_PW]][fac], 210000.0)


class GobasisCoalitionSync(unittest.TestCase):
    """`gobasis.py` (`build_gobasis`) waits for all active phase-2 members inside 2 * BC_T and drops stale posts."""

    def _call_gobasis(self, *, now, gt, members, lg=False):
        leader = Obj(kind='Atreides')
        base = Obj(posx=0.0, posy=0.0, owner=leader)
        factions = [leader]
        p = _fresh()
        m = p.map_ids
        p.maps[m[bks.GO]][base] = gt
        for f, spec in members:
            factions.append(f)
            if spec.get('bound', True):
                p.maps[m[bks.CAMP_BASE]][f] = base
            if 'level' in spec:
                p.maps[m[bks.PLAN_LEVEL]][f] = spec['level']
            if spec.get('war', True):
                p.wars.add(frozenset({f, leader}))
            if 'gp' in spec:
                p.maps[m[bks.GO_PW]][f] = spec['gp']
            if 'gpt' in spec:
                p.maps[m[bks.GO_PW_T]][f] = spec['gpt']
            if 'appr' in spec:
                p.maps[m[bks.GO_APPR]][f] = spec['appr']
        st = Obj(time=now, factions=Arr(factions))
        p.setup('build_gobasis', be=base, lg=lg)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=st))
        self.assertEqual(p.run(0, {'end'}), 'end')
        return p.regs[p.frame['res']]

    def test_waits_for_unposted_active_member_inside_two_passes(self):
        # 163040 / 120413 g5415.1: Harkonnen posted 0 at gt, Smugglers & Fremen have not run phase 2 yet
        hark, smug, frem = Obj(kind='Harkonnen'), Obj(kind='Smugglers'), Obj(kind='Fremen')
        res = self._call_gobasis(now=5415.1, gt=5415.0, members=[
            (hark, {'level': 2, 'gp': 0.0, 'gpt': 5415.0}),
            (smug, {'level': 2}),
            (frem, {'level': 2}),
        ])
        self.assertEqual(res, -1.0)

    def test_returns_sum_once_all_active_members_posted(self):
        hark, smug, frem = Obj(kind='Harkonnen'), Obj(kind='Smugglers'), Obj(kind='Fremen')
        res = self._call_gobasis(now=5420.0, gt=5415.0, members=[
            (hark, {'level': 2, 'gp': 424000.0, 'gpt': 5415.0}),
            (smug, {'level': 2, 'gp': 0.0, 'gpt': 5415.1}),
            (frem, {'level': 2, 'gp': 865000.0, 'gpt': 5415.2}),
        ])
        self.assertEqual(res, 1289000.0)

    def test_non_active_bound_members_do_not_block_evaluation(self):
        # Smugglers at peace and Harkonnen at level 1 disrupt never run phase 2: Fremen's fresh post stands immediately
        hark, smug, frem = Obj(kind='Harkonnen'), Obj(kind='Smugglers'), Obj(kind='Fremen')
        res = self._call_gobasis(now=5416.0, gt=5415.0, members=[
            (hark, {'level': 1, 'war': True}),
            (smug, {'level': 2, 'war': False}),
            (frem, {'level': 2, 'war': True, 'gp': 751000.0, 'gpt': 5415.2}),
        ])
        self.assertEqual(res, 751000.0)

    def test_stale_post_excluded_and_missing_member_bounded_by_two_passes(self):
        # After 2 * BC_T, a missing member does not deadlock; a post older than 2 * BC_T + 1 is dropped as stale
        hark, frem = Obj(kind='Harkonnen'), Obj(kind='Fremen')
        res = self._call_gobasis(now=5430.0, gt=5415.0, members=[
            (hark, {'level': 2, 'gp': 500000.0, 'gpt': 5415.0}),  # age 15 > 11: stale
            (frem, {'level': 2, 'gp': 750000.0, 'gpt': 5425.2}),  # age 4.8 <= 11: fresh
        ])
        self.assertEqual(res, 750000.0)

    def test_departed_member_disables_gobasis(self):
        hark, frem = Obj(kind='Harkonnen'), Obj(kind='Fremen')
        res = self._call_gobasis(now=5435.0, gt=5415.0, members=[
            (hark, {'level': 2, 'gp': 0.0, 'gpt': 5430.0}),
            (frem, {'level': 2, 'gp': 750000.0, 'gpt': 5430.2, 'appr': 5430.2}),
        ])
        self.assertEqual(res, -1.0)


class PhaseGoholdWindow(unittest.TestCase):
    """`phase.py` `p_held`: `2 -> 1` (`kgohold`) uses `BC_GOHOLD` (< BC_T) while other transitions keep `BC_HOLD`."""

    def _run_held(self, *, ph, nph, dt):
        fac, base = Obj(kind='Harkonnen'), Obj()
        t0 = 5420.0
        p = _fresh()
        p.setup('_emit_phase', fac=fac, be=base, ph=ph, nph=nph, t=t0 + dt,
                bccs={base: t0}, bcp={}, bcpt={}, bcgo={})
        p.maps[p.map_ids[bks.COND_PHASE]][fac] = {base: ph}
        p.maps[p.map_ids[bks.COND_TO]][fac] = {base: nph}
        return p.run('p_cond', {'act', 'p_set'})

    def test_kgohold_demotes_on_second_pass_before_departure_while_other_changes_keep_bc_hold(self):
        self.assertEqual(self._run_held(ph=2, nph=1, dt=BC_GOHOLD - 0.5), 'act')
        self.assertEqual(self._run_held(ph=2, nph=1, dt=float(BC_T)), 'p_set')
        # Normal phase transitions still require the full BC_HOLD (20 s)
        self.assertEqual(self._run_held(ph=1, nph=0, dt=float(BC_T)), 'act')
        self.assertEqual(self._run_held(ph=1, nph=0, dt=float(BC_HOLD)), 'p_set')


class ScreenColumnPowerRefresh(unittest.TestCase):
    """`screen.py` refreshes `bcsrz` from `MO_POST` on pass 1 and `GO_PW` on later passes even while throttled."""

    def test_bcsrz_falls_back_to_mo_post_then_updates_from_go_pw_while_throttled(self):
        fac, leader = Obj(kind='Fremen'), Obj(kind='Atreides', structures=Arr([]))
        base = Obj(posx=0.0, posy=0.0, zone=Obj())
        apz = Obj()
        p = _fresh()
        m = p.map_ids
        p.maps[m[bks.MO_POST]][fac] = 751740.0
        # Pass 1 (t = 5415.2): GO_PW absent -> bcsrz falls back to MO_POST and sets the 20 s village-scan throttle
        p.setup('_emit_go', fac=fac, be=base, ld=leader, apz=apz, t=5415.2, zero=0.0, my=[], mlen=0, j=0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=5415.2)))
        self.assertEqual(p.run('apz_d', {'ga'}), 'ga')
        self.assertEqual(p.maps[m['bcsrz']][fac], 751740.0)
        self.assertEqual(p.maps[m['bcsrt']][fac], 5415.2)
        # Pass 2 (t = 5420.2, still inside 20 s throttle): GO_PW is now posted -> bcsrz updates without waiting 20 s
        p.maps[m[bks.GO_PW]][fac] = 612000.0
        p.setup('_emit_go', fac=fac, be=base, ld=leader, apz=apz, t=5420.2, zero=0.0, my=[], mlen=0, j=0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=5420.2)))
        self.assertEqual(p.run('apz_d', {'ga'}), 'ga')
        self.assertEqual(p.maps[m['bcsrz']][fac], 612000.0)
        self.assertEqual(p.maps[m['bcsrt']][fac], 5415.2)


if __name__ == '__main__':
    unittest.main()
