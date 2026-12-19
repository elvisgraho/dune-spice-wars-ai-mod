"""Contract and smoke tests for coalition conversion fixes (`rules/bkcamp/go.py`, `vstrike.py`, `muster.py`).

Verifies:
1. `go.py` `dp_n` + `gz_el` departure sync (20261219-120413 g5635 / g6155-6205):
   - normal pass-cadence lag (`0 < t - gdep <= BC_T`) does not slide shared `GO_DUE`;
   - once another member bound to `be` has already departed (`GO_APPR >= gt`), `dp_n` never slides `GO_DUE` forward;
   - an initial late dispatch (`t - gdep > BC_T`, `t - gt <= BC_KS_SLIP_MAX`, no member departed) still shifts `GO_DUE = t + gwk`;
   - `gz_el` tolerates IEEE-754 `(t + gwk) - gwk > t` ULP rounding and half-pass `BC_DEP_TOL`, while still holding armies well before `zdp`;
   - ready-army walk (`gmtr`) overrides `gmt` at `gad` when ready armies exist and falls back to `gmt` when none are ready.
2. `muster.py` + `vstrike.py` 0-Authority Liberate in a village strike (20261219-125941 g5710-6490 / g6070-6365):
   - in `vsm=True`, any leader village (`ffo == ld`, not only `be`) bypasses `ffl_pay` when Authority < Annex cost, while neutral villages
     and non-strike passes still enforce Authority;
   - in `vsm=True`, `ff_alt` never falls back to `Pillage` on any leader village (`owner == ld`) when Annex and Liberate do not start.
3. `vstrike.py` `vs_wait_check` transit & target-switch hygiene (20261219-125941 g6535-6690):
   - `ffgt <= 0` (armies still walking to the gathering point) does not start/burn `VS_WAIT` timers while still enforcing `nopartner`/`KILL_FIT`;
   - switching `ffv` away from `be` (or clearing `ffv`) clears stale `VS_WAIT` timers."""
import unittest

from campaign_probe import Obj, Probe
from rules import bkstate as bks
from rules.bkcamp.go import BC_DEP_TOL
from rules.bkcamp.shared import BC_T


class Arr(list):
    """An ArrayObj stand-in: Reflect.field(it, 'array') returns the backing list."""

    def get(self, name):
        return self if name == 'array' else None


def _fresh():
    p = Probe.shared()
    p.maps = {i: {} for i in p.map_ids.values()}
    p.logs = []
    p.wars = set()
    return p


class GoDepartureSyncAndTolerance(unittest.TestCase):
    """`go.py` `dp_n`, `gz_el`, and `gad` ready-walk (`gmtr`) contracts."""

    def _run_dp(self, *, t, gt=100.0, due=189.0, gwk=52.0, partner_left=None):
        us, partner = Obj(kind='Fremen'), Obj(kind='Harkonnen')
        base = Obj(posx=0, posy=0)
        st = Obj(factions=Arr([us, partner]))
        p = _fresh()
        m = p.map_ids
        p.setup('_emit_go', t=t, gt=gt, fac=us, be=base, st=st, rsum=0.0, kdm=gwk, zero=0.0,
                bcet=p.maps[m[bks.GO_ETA]])
        p.maps[m[bks.CAMP_BASE]][us] = base
        p.maps[m[bks.CAMP_BASE]][partner] = base
        p.maps[m[bks.GO_ETA]][us] = gwk
        p.maps[m[bks.GO_DUE]][base] = due
        if partner_left is not None:
            p.maps[m[bks.GO_APPR]][partner] = partner_left
        self.assertEqual(p.run('rsd', {'dp_e'}), 'dp_e')
        return p.regs[p.frame['kdue']], p.regs[p.frame['gdep']], p.maps[m[bks.GO_DUE]][base]

    def test_pass_cadence_jitter_does_not_slide_due(self):
        # gdep = 189 - 52 = 137; t = 140.2 is only 3.2 s past gdep (<= BC_T) -> keep kdue 189
        kdue, gdep, posted = self._run_dp(t=140.2, gt=100.0, due=189.0, gwk=52.0)
        self.assertEqual((kdue, gdep, posted), (189.0, 137.0, 189.0))

    def test_departed_partner_blocks_due_slide_even_when_late(self):
        # partner departed at 115 >= gt 100; t = 155 is 18 s past gdep 137 -> still keep kdue 189
        kdue, gdep, posted = self._run_dp(t=155.0, gt=100.0, due=189.0, gwk=52.0, partner_left=115.0)
        self.assertEqual((kdue, gdep, posted), (189.0, 137.0, 189.0))

    def test_initial_late_dispatch_with_no_partner_departed_still_shifts_due(self):
        # 153731 case: gt=100, due=173, gwk=73, gdep=100, first pass t=115 (> BC_T late), nobody departed -> shift to 188
        kdue, gdep, posted = self._run_dp(t=115.0, gt=100.0, due=173.0, gwk=73.0, partner_left=None)
        self.assertEqual((kdue, gdep, posted), (188.0, 115.0, 188.0))

    def test_gz_el_tolerates_fp_ulp_and_half_pass_and_still_holds_early_armies(self):
        t = 6165.170758724546
        gwk = 51.5031038271577  # IEEE-754: (t + gwk) - gwk == t + 9.09e-13 > t
        zdp_ulp = (t + gwk) - gwk
        self.assertGreater(zdp_ulp, t)
        for zdp, want in ((zdp_ulp, 'gz_out'), (t + BC_DEP_TOL * 0.9, 'gz_out'), (t + BC_T + 5.0, 'gz')):
            with self.subTest(zdp=zdp, want=want):
                p = _fresh()
                p.setup('_emit_go', t=t, gdep=t, zdp=zdp)
                self.assertEqual(p.run('gz_el', {'gz', 'gz_out'}), want)

    def test_gad_prefers_ready_walk_and_falls_back_to_gmt(self):
        for gmtr, gmt, want in ((40.0, 75.0, 40.0), (0.0, 75.0, 75.0)):
            with self.subTest(gmtr=gmtr, gmt=gmt):
                p = _fresh()
                p.setup('_emit_go', gmtr=gmtr, gmt=gmt, zero=0.0)
                self.assertEqual(p.run('gad', {'et_rg'}), 'et_rg')
                self.assertEqual(p.regs[p.frame['gmt']], want)


class StrikeLeaderVillageLiberate(unittest.TestCase):
    """In `vsm=True`, any leader village bypasses Annex Authority cost for 0-Authority Liberate and never Pillages."""

    def test_vstrike_skips_annex_cost_for_any_leader_village_only(self):
        us, leader = Obj(kind='Smugglers'), Obj(kind='Atreides')
        v_strike = Obj(kind='Village', posx=500, posy=0, owner=leader, siege=Obj())
        v_other_leader = Obj(kind='Village', posx=300, posy=0, owner=leader, siege=Obj())
        v_neutral = Obj(kind='Village', posx=300, posy=0, owner=None, siege=Obj())
        cases = (
            ('vsm strike V short auth', True, v_strike, leader, 'ffl_pay'),
            ('vsm non-V leader vil short auth', True, v_other_leader, leader, 'ffl_pay'),
            ('vsm neutral vil short auth', True, v_neutral, None, 'ffl'),
            ('non-vsm leader vil short auth', False, v_other_leader, leader, 'ffl'),
        )
        for label, vsm, cand, owner, want in cases:
            with self.subTest(label=label):
                p = _fresh()
                p.setup('_emit_muster', fac=us, ld=leader, be=v_strike, vsm=vsm, ffc=cand, ffs=cand, ffo=owner,
                        ffnc=0.0, ffnk=0.0, ffcc=0.0, ffcm=float(1 << 20))
                by_name = {
                    'ent.comp.SiegeComponent.getOccupationActionCost': lambda *a: Arr([Obj(res='Authority', qty=250.0)]),
                    'ent.Faction.getResource': lambda f, r: 80.0,
                }
                p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
                self.assertEqual(p.run('ffl_nc', {'ffl_pay', 'ffl'}), want)

    def test_vstrike_never_pillages_any_leader_village_on_fallback(self):
        us, leader = Obj(kind='Smugglers'), Obj(kind='Atreides')
        v_strike = Obj(kind='Village', posx=500, posy=0, owner=leader)
        v_other_leader = Obj(kind='Village', posx=300, posy=0, owner=leader, siege=Obj(occupier=us, occupationAction=None))
        tried = []

        def start_occ(sg, action, fac, free_arg):
            tried.append(action)
            return None

        p = _fresh()
        m = p.map_ids
        p.setup('_emit_muster', fac=us, ld=leader, be=v_strike, vsm=True, ffv=v_other_leader,
                ffcap=0.0, ffneed=0.0, ffh=100.0, ffbv=p.maps[m[bks.FOOT_CLAIM]],
                ffbt=p.maps[m[bks.FOOT_CLAIM_T]], t=300.0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=300.0)))
        by_name = {'ent.comp.SiegeComponent.startOccupationAction': start_occ}
        p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})
        self.assertEqual(p.run('ff_ok', {'ff_log'}), 'ff_log')
        self.assertEqual(tried, ['Annex', 'Liberate'])


class WaitTimerTransitAndSwitchHygiene(unittest.TestCase):
    """`vs_wait_check` does not burn wait budget at `ffgt == 0` and clears stale wait state when `ffv != be`."""

    def test_zero_gathered_does_not_initialize_or_burn_wait_timer(self):
        us, partner, leader = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(kind='Atreides')
        village = Obj(posx=500, posy=0, owner=leader)
        t = 6535.0
        p = _fresh()
        p.setup('_emit_muster', st=Obj(factions=Arr([us, partner, leader])), t=t, fac=us, vsm=True, vs2=False, att=True,
                ffv=village, be=village, ffgo=False, vsw_sh=False, ffgk=0.0, ffgt=0.0, ffneed=500000.0,
                my=[], mlen=0, bcmc={})
        m = p.map_ids
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=t)))
        p.wars = {frozenset({us, leader}), frozenset({partner, leader})}
        p.maps[m[bks.VS_VIL]][leader] = village
        p.maps[m[bks.VS_MEM[0]]][us], p.maps[m[bks.VS_MEM[1]]][us] = village, t - 2.0
        p.maps[m[bks.VS_FREE[0]]][us], p.maps[m[bks.VS_FREE[1]]][us], p.maps[m[bks.VS_FREE[2]]][us] = 745000.0, village, t - 2.0
        self.assertEqual(p.run('vs_wt', {'vs_wt_d', 'end'}), 'vs_wt_d')
        self.assertNotIn(us, p.maps[m[bks.VS_WAIT[1]]])

    def test_switching_away_from_v_clears_stale_wait_timer(self):
        us, leader = Obj(kind='Fremen'), Obj(kind='Atreides')
        v_strike = Obj(posx=357, posy=704, owner=leader)
        v_fallback = Obj(posx=1095, posy=822, owner=leader)
        p = _fresh()
        p.setup('_emit_muster', st=Obj(factions=Arr([us, leader])), t=6660.0, fac=us, vsm=True, vs2=False, att=True,
                ffv=v_fallback, be=v_strike, ffgo=False, vsw_sh=False, ffgk=0.0, ffgt=0.0, ffneed=500000.0,
                my=[], mlen=0, bcmc={})
        m = p.map_ids
        p.maps[m[bks.VS_WAIT[0]]][us] = v_strike
        p.maps[m[bks.VS_WAIT[1]]][us] = 6535.0
        p.maps[m[bks.VS_WAIT[2]]][us] = 6595.0
        p.maps[m[bks.VS_WAIT[3]]][us] = 348418.0
        self.assertEqual(p.run('vs_wt', {'vs_wt_d', 'end'}), 'vs_wt_d')
        for k in bks.VS_WAIT:
            self.assertNotIn(us, p.maps[m[k]])


if __name__ == '__main__':
    unittest.main()
