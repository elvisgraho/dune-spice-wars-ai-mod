"""Coalition village strike (§6) contract and smoke tests (`rules/bkcamp/vstrike.py`, `rules/bkcamp/muster.py`).

Verifies:
1. `vs_credit` revalidates current village ownership, contributor liveness, war with the village's current owner,
   and active commitment (`VS_MEM`), invalidating on owner change, peace, elimination, target change, withdrawal, and expiry.
2. Free (`VS_FREE`), gathered (`VS_GATH`), sent (`VS_SENT`), and arrived (`VS_ARR`) strengths remain strictly separate.
3. `_emit_vstrike` compares feasible arrival windows across intentionally offering participants (`VS_OFFER`), re-evaluates
   when a new partner joins before launch, and treats war-only partners (humans / vanilla AI) as uncertain with a safe
   independent fallback.
4. `muster` bounded wait (`vs_wait_check`, `vs_skip_check`, `vs_l2`) releases and reassesses when a necessary member drops
   out or progress stalls / times out, while preserving any executable base attack and protected base marchers."""
import unittest

from campaign_probe import Obj, Probe
from rules import bkstate as bks
from rules.bkcamp.vstrike import VS_FRESH, VS_SKIP_T, VS_WAIT_MAX_T, VS_WAIT_PROG_T


class Arr(list):
    """An ArrayObj stand-in: Reflect.field(it, 'array') returns the backing list (matching test_emitted_sections_run)."""

    def get(self, name):
        return self if name == 'array' else None


def _fresh():
    p = Probe.shared()
    p.maps = {i: {} for i in p.map_ids.values()}
    p.logs = []
    p.wars = set()
    return p


class CoalitionCreditRevalidation(unittest.TestCase):
    """`vs_credit` invalidates on owner change, peace with owner, elimination, target change, withdrawal, and expiry."""

    def _run_launch(self, mutate=None, t=300.0):
        us = Obj(kind='Fremen')
        partner = Obj(kind='Harkonnen')
        leader = Obj(kind='Atreides')
        third = Obj(kind='Smugglers')
        village = Obj(posx=500, posy=0, owner=leader)
        other = Obj(posx=800, posy=0, owner=leader)
        p = _fresh()
        p.setup('_emit_muster', fac=us, st=Obj(factions=Arr([us, partner, leader, third])), t=t, vsm=True,
                ffv=village, be=village, ffgk=100.0, ffneed=float(1 << 40), ffgo=False, gpq=0.0,
                fftu=0.0, ffjc=0.0, zero=0.0)
        m = p.map_ids
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=t)))
        p.wars = {frozenset({us, leader}), frozenset({partner, leader})}
        p.maps[m[bks.VS_VIL]][leader] = village
        p.maps[m[bks.VS_MEM[0]]][partner] = village
        p.maps[m[bks.VS_MEM[1]]][partner] = t - 5.0
        p.maps[m[bks.VS_GATH[0]]][partner] = 600.0
        p.maps[m[bks.VS_GATH[1]]][partner] = village
        p.maps[m[bks.VS_GATH[2]]][partner] = t - 5.0
        p.maps[m[bks.VS_WALK[0]]][partner] = 35.0
        p.maps[m[bks.VS_WALK[1]]][partner] = t - 5.0
        if mutate is not None:
            mutate(p, m, us, partner, leader, third, village, other, t)
        self.assertEqual(p.run('ffgld', {'ffg_d'}), 'ffg_d')
        return p.regs[p.frame['ffgt']] - 100.0, p.maps[m[bks.VS_DLY]].get(village)

    def test_valid_partner_commitment_credits_gathered_power_and_walk(self):
        gc, dly = self._run_launch()
        self.assertEqual(gc, 600.0)
        self.assertEqual(dly, 35.0)

    def test_invalidates_on_every_stale_or_broken_condition(self):
        cases = {
            'owner_neutral': lambda p, m, u, g, l, th, v, o, t: v.__setitem__('owner', None),
            'owner_ours': lambda p, m, u, g, l, th, v, o, t: v.__setitem__('owner', u),
            'owner_third_peace': lambda p, m, u, g, l, th, v, o, t: v.__setitem__('owner', th),
            'owner_eliminated': lambda p, m, u, g, l, th, v, o, t: l.__setitem__('base', None),
            'contributor_peace_with_owner': lambda p, m, u, g, l, th, v, o, t: p.wars.discard(frozenset({g, l})),
            'contributor_war_with_us': lambda p, m, u, g, l, th, v, o, t: p.wars.add(frozenset({u, g})),
            'contributor_eliminated': lambda p, m, u, g, l, th, v, o, t: g.__setitem__('base', None),
            'coalition_target_changed': lambda p, m, u, g, l, th, v, o, t: p.maps[m[bks.VS_VIL]].__setitem__(l, o),
            'contributor_target_changed': lambda p, m, u, g, l, th, v, o, t: p.maps[m[bks.VS_MEM[0]]].__setitem__(g, o),
            'contributor_withdrawn': lambda p, m, u, g, l, th, v, o, t: p.maps[m[bks.VS_MEM[0]]].pop(g),
            'commitment_expired': lambda p, m, u, g, l, th, v, o, t: p.maps[m[bks.VS_MEM[1]]].__setitem__(g, t - VS_FRESH - 1.0),
            'post_expired': lambda p, m, u, g, l, th, v, o, t: p.maps[m[bks.VS_GATH[2]]].__setitem__(g, t - VS_FRESH - 1.0),
            'zero_post': lambda p, m, u, g, l, th, v, o, t: p.maps[m[bks.VS_GATH[0]]].__setitem__(g, 0.0),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                gc, _ = self._run_launch(mutate)
                self.assertEqual(gc, 0.0, f'{name} must not grant partner credit')


class StrengthSeparation(unittest.TestCase):
    """Free (`VS_FREE`), gathered (`VS_GATH`), sent (`VS_SENT`), and arrived (`VS_ARR`) stay strictly distinct."""

    def test_launch_reads_only_gathered_not_free_sent_or_arrived(self):
        us, partner, leader = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(kind='Atreides')
        village = Obj(posx=500, posy=0, owner=leader)
        t = 300.0
        p = _fresh()
        p.setup('_emit_muster', fac=us, st=Obj(factions=Arr([us, partner, leader])), t=t, vsm=True,
                ffv=village, be=village, ffgk=100.0, ffneed=float(1 << 40), ffgo=False, gpq=0.0,
                fftu=0.0, ffjc=0.0, zero=0.0)
        m = p.map_ids
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=t)))
        p.wars = {frozenset({us, leader}), frozenset({partner, leader})}
        p.maps[m[bks.VS_VIL]][leader] = village
        p.maps[m[bks.VS_MEM[0]]][partner], p.maps[m[bks.VS_MEM[1]]][partner] = village, t - 2.0
        for kind, val in ((bks.VS_FREE, 900.0), (bks.VS_SENT, 800.0), (bks.VS_ARR, 700.0)):
            p.maps[m[kind[0]]][partner], p.maps[m[kind[1]]][partner], p.maps[m[kind[2]]][partner] = val, village, t - 2.0
        self.assertEqual(p.run('ffgld', {'ffg_d'}), 'ffg_d')
        self.assertEqual(p.regs[p.frame['ffgt']], 100.0)

    def test_power_uses_free_before_launch_and_arrived_plus_sent_after_launch(self):
        us, partner, leader = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(kind='Atreides')
        village = Obj(posx=500, posy=0, owner=leader)
        t = 300.0
        for launched, arr, sent, want in ((False, 250000.0, 120000.0, 500000.0),
                                          (True, 250000.0, 120000.0, 370000.0),
                                          (True, 0.0, 120000.0, 120000.0),
                                          (True, 250000.0, 0.0, 250000.0)):
            with self.subTest(launched=launched, arr=arr, sent=sent):
                p = _fresh()
                p.setup('_emit_muster', fac=us, st=Obj(factions=Arr([us, partner, leader])), t=t, vsm=True, att=True,
                        ffv=village, be=village, my=[], mlen=0, orders=[], bcmc={}, zero=0.0,
                        ffp=0.0, ffh=0.0, ffq=0.0, ffjc=0.0, fftu=0.0, ffnf=0.0, ffrf=0.0, ffwy=0)
                m = p.map_ids
                p.wars = {frozenset({us, leader}), frozenset({partner, leader})}
                p.maps[m[bks.VS_VIL]][leader] = village
                p.maps[m[bks.VS_MEM[0]]][partner], p.maps[m[bks.VS_MEM[1]]][partner] = village, t - 2.0
                for kind, val in ((bks.VS_FREE, 500000.0), (bks.VS_GATH, 888888.0), (bks.VS_ARR, arr), (bks.VS_SENT, sent)):
                    if val > 0:
                        p.maps[m[kind[0]]][partner], p.maps[m[kind[1]]][partner], p.maps[m[kind[2]]][partner] = val, village, t - 2.0
                if launched:
                    p.maps[m[bks.FOOT_GO]][village] = t - 10.0
                self.assertIn(p.run('ffl_h', {'ff_ok', 'ff_d'}), {'ff_ok', 'ff_d'})
                self.assertEqual(p.regs[p.frame['ffjc']], want)

    def test_vs_held_separates_arrived_from_sent_and_excludes_unlaunched_gathering(self):
        us = Obj(kind='Fremen')
        village = Obj(posx=500, posy=0)
        # ring (dist 80 <= BC_AT_RING), gather point (dist 180 <= BC_DR_AT), walking (dist 350 -> 38.3 s <= VS_ARR_T), far (dist 1000)
        armies = [
            Obj(posx=420, posy=0, power=100000.0, speed=6.0),
            Obj(posx=320, posy=0, power=200000.0, speed=6.0),
            Obj(posx=150, posy=0, power=300000.0, speed=6.0),
            Obj(posx=-500, posy=0, power=400000.0, speed=6.0),
        ]
        for ffgo, want_arr, want_sent in ((False, 100000.0, 0.0), (True, 300000.0, 300000.0)):
            with self.subTest(ffgo=ffgo):
                p = _fresh()
                p.setup('_emit_muster', fac=us, vsm=True, ffv=village, fsv=None, be=village, ffgo=ffgo, t=300.0,
                        my=armies, mlen=len(armies), ngl=0, ngs=0)
                self.assertEqual(p.run('mud', {'mu_nsk', 'mu_sk'}), 'mu_nsk')
                m = p.map_ids
                self.assertEqual(p.maps[m[bks.VS_ARR[0]]].get(us), want_arr)
                self.assertEqual(p.maps[m[bks.VS_SENT[0]]].get(us), want_sent)
                self.assertNotIn(us, p.maps[m[bks.VS_FREE[0]]])
                self.assertNotIn(us, p.maps[m[bks.VS_GATH[0]]])


class ArrivalWindowTargetSelection(unittest.TestCase):
    """`_emit_vstrike` compares feasible arrival windows across offering participants and keeps a safe independent fallback."""

    def _run_pick(self, partner_offers=False, prelock_solo=False):
        us, partner, leader = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(kind='Atreides')
        v1 = Obj(posx=200, posy=0, owner=leader, zone=Obj())
        v2 = Obj(posx=500, posy=0, owner=leader, zone=Obj())
        t = 300.0
        st = Obj(villages=[v1, v2], factions=Arr([us, partner, leader]), time=t)
        p = _fresh()
        p.setup('_emit_vstrike', fac=us, st=st, t=t, lo=False, cpm=False, npc=True, vsm=False)
        m = p.map_ids
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=t)))
        p.maps[m['bkv']][us] = 1
        p.maps[m[bks.V_TGT]][us] = leader
        p.wars = {frozenset({us, leader}), frozenset({partner, leader})}
        if partner_offers:
            p.maps[m[bks.VS_OFFER[0]]][partner] = leader
            p.maps[m[bks.VS_OFFER[1]]][partner] = t - 5.0
        if prelock_solo:
            p.maps[m[bks.VS_VIL]][leader] = v1
            p.maps[m[bks.VS_VIL_T]][leader] = t - 5.0
            p.maps[m[bks.VS_VIL_N]][leader] = 1.0
        dist = {(us, v1): 120.0, (us, v2): 250.0, (partner, v1): 800.0, (partner, v2): 270.0}
        by_name = {'ent.Faction.getVillages': lambda f: [Obj(), Obj(), Obj()], 'ent.Entity.canBeAttacked': lambda e, f: True}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[p.frame['helpers']['ndland']] = lambda f, e: dist[(f, e)]
        p.handlers[p.frame['helpers']['vheg']] = lambda v: 1.0
        self.assertEqual(p.run('vsx_s', {'be_d', 'lv_vs'}), 'be_d')
        return p, v1, v2, leader, m

    def test_prefers_mutually_feasible_arrival_window_with_offering_partner(self):
        p, _, v2, leader, m = self._run_pick(partner_offers=True)
        self.assertIs(p.regs[p.frame['be']], v2)
        self.assertIs(p.maps[m[bks.VS_VIL]][leader], v2)
        self.assertEqual(p.maps[m[bks.VS_VIL_N]][leader], 2.0)

    def test_war_only_partner_without_offer_uses_independent_fallback(self):
        p, v1, _, leader, m = self._run_pick(partner_offers=False)
        self.assertIs(p.regs[p.frame['be']], v1)
        self.assertEqual(p.maps[m[bks.VS_VIL_N]][leader], 1.0)

    def test_second_offering_partner_re_evaluates_solo_prelock_before_launch(self):
        p, _, v2, leader, m = self._run_pick(partner_offers=True, prelock_solo=True)
        self.assertIs(p.regs[p.frame['be']], v2)
        self.assertEqual(p.maps[m[bks.VS_VIL_N]][leader], 2.0)


class BoundedWaitAndBasePreservation(unittest.TestCase):
    """`muster` bounded wait releases/reassesses on dropout, stall, or timeout while preserving executable base attacks."""

    def _run_wait(self, *, t=300.0, partner_valid=True, vs2=False, att=True, ffgk=300000.0, ffgt=300000.0,
                  ffneed=1000000.0, setup_fn=None):
        us, partner, leader = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(kind='Atreides')
        village = Obj(posx=500, posy=0, owner=leader)
        base = Obj(posx=900, posy=0, owner=leader, mainBase=True)
        a_strike = Obj(posx=320, posy=0)
        a_march = Obj(posx=700, posy=0)
        p = _fresh()
        bcmc = {a_strike: t - 5.0, a_march: t - 5.0}
        p.setup('_emit_muster', st=Obj(factions=Arr([us, partner, leader])), t=t, fac=us, vsm=True, vs2=vs2, att=att,
                ffv=village, be=village, ffgo=False, vsw_sh=False, ffgk=ffgk, ffgt=ffgt, ffneed=ffneed,
                my=[a_strike, a_march], mlen=2, bcmc=bcmc)
        m = p.map_ids
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=t)))
        p.wars = {frozenset({us, leader})}
        p.maps[m[bks.VS_VIL]][leader] = village
        p.maps[m[bks.VS_MEM[0]]][us], p.maps[m[bks.VS_MEM[1]]][us] = village, t - 2.0
        p.maps[m[bks.VS_FREE[0]]][us], p.maps[m[bks.VS_FREE[1]]][us], p.maps[m[bks.VS_FREE[2]]][us] = 300000.0, village, t - 2.0
        p.maps[m[bks.FOOT_ANNEX]][us] = village
        p.maps[m[bks.FOOT_CLAIM]][village] = us
        p.maps[m[bks.CAPTURE_TARGET]][a_strike] = village
        p.maps[m[bks.MARCH_GO]][a_march] = 100.0  # protected base marcher: must survive village-strike release
        if partner_valid:
            p.wars.add(frozenset({partner, leader}))
            p.maps[m[bks.VS_MEM[0]]][partner], p.maps[m[bks.VS_MEM[1]]][partner] = village, t - 2.0
            p.maps[m[bks.VS_FREE[0]]][partner], p.maps[m[bks.VS_FREE[1]]][partner], p.maps[m[bks.VS_FREE[2]]][partner] = 800000.0, village, t - 2.0
        if setup_fn is not None:
            setup_fn(p, m, us, partner, leader, village, base, t)
        stop = p.run('vs_wt', {'vs_wt_d', 'end'})
        return stop, p, m, us, village, a_strike, a_march, bcmc

    def test_necessary_partner_dropout_releases_spare_and_preserves_base_marcher(self):
        stop, p, m, us, village, a_strike, a_march, bcmc = self._run_wait(partner_valid=False)
        self.assertEqual(stop, 'end')
        self.assertIsNone(p.regs[p.frame['ffv']])
        self.assertIs(p.maps[m[bks.VS_SKIP[0]]].get(us), village)
        self.assertNotIn(us, p.maps[m[bks.VS_MEM[0]]])
        self.assertNotIn(us, p.maps[m[bks.VS_FREE[0]]])
        self.assertNotIn(a_strike, bcmc)
        self.assertNotIn(a_strike, p.maps[m[bks.CAPTURE_TARGET]])
        self.assertIn(a_strike, p.maps[m[bks.SPARE_ARMY]])
        self.assertIn(a_march, bcmc)
        self.assertNotIn(a_march, p.maps[m[bks.SPARE_ARMY]])
        row = next(r for r in p.logs if r.get('act') == 'vsrel')
        self.assertEqual(row['why'], 'nopartner')
        self.assertEqual(row['n'], 1)

    def test_progress_keeps_waiting_while_stall_and_timeout_release(self):
        # growing gathered power refreshes progress timer and stays waiting
        def growing(p, m, u, g, l, v, b, t):
            p.maps[m[bks.VS_WAIT[0]]][u] = v
            p.maps[m[bks.VS_WAIT[1]]][u] = t - 50.0
            p.maps[m[bks.VS_WAIT[2]]][u] = t - 50.0
            p.maps[m[bks.VS_WAIT[3]]][u] = 300000.0
        stop, p, m, us, village, _, _, _ = self._run_wait(ffgt=350000.0, setup_fn=growing)
        self.assertEqual(stop, 'vs_wt_d')
        self.assertIs(p.regs[p.frame['ffv']], village)
        self.assertEqual(p.maps[m[bks.VS_WAIT[3]]][us], 350000.0)

        # no growth for >= VS_WAIT_PROG_T -> stall release
        def stalled(p, m, u, g, l, v, b, t):
            p.maps[m[bks.VS_WAIT[0]]][u] = v
            p.maps[m[bks.VS_WAIT[1]]][u] = t - VS_WAIT_PROG_T - 5.0
            p.maps[m[bks.VS_WAIT[2]]][u] = t - VS_WAIT_PROG_T - 5.0
            p.maps[m[bks.VS_WAIT[3]]][u] = 300000.0
        stop, p, m, us, village, _, _, _ = self._run_wait(ffgt=300000.0, setup_fn=stalled)
        self.assertEqual(stop, 'end')
        self.assertEqual(next(r for r in p.logs if r.get('act') == 'vsrel')['why'], 'stall')
        self.assertIs(p.maps[m[bks.VS_SKIP[0]]].get(us), village)

        # total wait >= VS_WAIT_MAX_T even with recent progress -> timeout release
        def timed_out(p, m, u, g, l, v, b, t):
            p.maps[m[bks.VS_WAIT[0]]][u] = v
            p.maps[m[bks.VS_WAIT[1]]][u] = t - VS_WAIT_MAX_T - 5.0
            p.maps[m[bks.VS_WAIT[2]]][u] = t - 10.0
            p.maps[m[bks.VS_WAIT[3]]][u] = 300000.0
        stop, p, m, us, village, _, _, _ = self._run_wait(ffgt=300000.0, setup_fn=timed_out)
        self.assertEqual(stop, 'end')
        self.assertEqual(next(r for r in p.logs if r.get('act') == 'vsrel')['why'], 'timeout')

    def test_vs_skip_redirects_candidate_scan_to_reassess_weaker_target(self):
        us = Obj(kind='Fremen')
        stalled_v, weaker_v = Obj(posx=500, posy=0), Obj(posx=400, posy=0)
        for cand, age, want in ((stalled_v, 10.0, 'ffl'), (stalled_v, VS_SKIP_T + 5.0, 'ffl_nb'), (weaker_v, 10.0, 'ffl_nb')):
            with self.subTest(same=cand is stalled_v, age=age):
                p = _fresh()
                p.setup('_emit_muster', fac=us, t=300.0, vsm=True, ffc=cand, ffs=cand, ffbf=None, ffof=None)
                m = p.map_ids
                p.maps[m[bks.VS_SKIP[0]]][us] = stalled_v
                p.maps[m[bks.VS_SKIP[1]]][us] = 300.0 - age
                self.assertEqual(p.run('ffl_oc', {'ffl', 'ffl_nb'}), want)

    def test_preserves_executable_base_attack_and_active_go_due(self):
        # 1. vs_l2 never hijacks phase >= 1 (att=False) or an active base campaign phase >= 1
        for att, base_ph, reach in ((False, 0, 0.5), (True, 2, 0.5), (True, 0, 1.2)):
            with self.subTest(att=att, base_ph=base_ph, reach=reach):
                us, base = Obj(kind='Fremen'), Obj(posx=900, posy=0, mainBase=True)
                p = _fresh()
                p.setup('_emit_muster', fac=us, t=300.0, ffv=None, fsv=None, stg=None, att=att, lo=False, vsm=False, vs2=False, ffnk=0.0)
                m = p.map_ids
                p.maps[m[bks.REACH]][us], p.maps[m[bks.REACH_T]][us] = reach, 299.0
                if base_ph:
                    p.maps[m[bks.CAMP_BASE]][us] = base
                    p.maps[m[bks.PHASE]][base] = base_ph
                self.assertEqual(p.run('ff_xd', {'vsx_s', 'end'}), 'end')

        # 2. vs_wt releases immediately with why='base' when REACH >= 1 (vs2) or GO_DUE is active on bound base
        def reach_ready(p, m, u, g, l, v, b, t):
            p.maps[m[bks.REACH]][u], p.maps[m[bks.REACH_T]][u] = 1.15, t - 2.0
        stop, p, m, us, _, _, _, _ = self._run_wait(vs2=True, setup_fn=reach_ready)
        self.assertEqual(stop, 'end')
        self.assertEqual(next(r for r in p.logs if r.get('act') == 'vsrel')['why'], 'base')
        self.assertNotIn(us, p.maps[m[bks.VS_SKIP[0]]])

        def go_due_active(p, m, u, g, l, v, b, t):
            p.maps[m[bks.CAMP_BASE]][u] = b
            p.maps[m[bks.PHASE]][b] = 2
            p.maps[m[bks.GO_DUE]][b] = t + 40.0
        stop, p, _, _, _, _, _, _ = self._run_wait(setup_fn=go_due_active)
        self.assertEqual(stop, 'end')
        self.assertEqual(next(r for r in p.logs if r.get('act') == 'vsrel')['why'], 'base')

        # 3. last useful departure against KILL_FIT releases with why='due'
        def past_kill_fit(p, m, u, g, l, v, b, t):
            p.maps[m[bks.VS_WAIT[0]]][u] = v
            p.maps[m[bks.VS_WAIT[1]]][u] = t - 20.0
            p.maps[m[bks.VS_WAIT[2]]][u] = t - 5.0
            p.maps[m[bks.VS_WAIT[3]]][u] = 300000.0
            p.maps[m[bks.KILL_FIT]][u] = t + 20.0
            p.maps[m[bks.VS_DLY]][v] = 30.0
        stop, p, _, _, _, _, _, _ = self._run_wait(setup_fn=past_kill_fit)
        self.assertEqual(stop, 'end')
        self.assertEqual(next(r for r in p.logs if r.get('act') == 'vsrel')['why'], 'due')


if __name__ == '__main__':
    unittest.main()
