"""Code-proven campaign failures. Run with the project's Python and unittest."""
import unittest
from campaign_probe import Obj, Probe


class CampaignReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        # one build is ~1.1 GB: kept, every module's build stayed alive for the whole run (6-7 GB)
        cls.p = None

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.handlers = {}

    def test_short_staging_gathers_at_home_instead_of_village(self):
        p = self.p.setup('_emit_muster', ffv=Obj(posx=500, posy=0), stg=Obj(posx=350, posy=0), zero=0, t=100)
        p.run('fs_go', {'ffg_k', 'ffg_d'})
        self.assertEqual((p.regs[p.frame['gpx']], p.regs[p.frame['gpy']]), (350, 0))

    def test_distant_staging_keeps_the_existing_approach_distance(self):
        p = self.p.setup('_emit_muster', ffv=Obj(posx=500, posy=0), stg=Obj(posx=0, posy=0), zero=0, t=100)
        p.run('fs_go', {'ffg_k', 'ffg_d'})
        self.assertEqual((p.regs[p.frame['gpx']], p.regs[p.frame['gpy']]), (320, 0))

    def test_busy_army_does_not_launch_the_foothold_pack(self):
        p = self.p.setup('_emit_muster', my=[Obj(posx=500, posy=0, power=300000, free=False)], mlen=1,
                         ffv=Obj(posx=500, posy=0), gpx=320, gpy=0, zero=0, ffneed=225000,
                         ffgo=True, orders=[], t=100, bcmc={}, ffgm={}, fac=Obj(kind='Fremen'))
        p.run('ffg_k', {'ffg_d'}, before_op='New')
        self.assertFalse(p.regs[p.frame['ffgo']])

    def test_continuous_column_wait_is_capped_once_per_go(self):
        a, fac = Obj(), Obj()
        a['zone'] = Obj(owner=fac)
        p = self.p.setup('_emit_raze', drear=700, dq=400, dx_=a, fac=fac, t=230, gt=50)
        p.maps[p.map_ids['bccw']][a] = 100
        self.assertEqual(p.run('dr_cc', {'dr_mv', 'dr_actn'}), 'dr_mv')

    def test_recent_column_wait_still_holds(self):
        a, fac = Obj(), Obj()
        a['zone'] = Obj(owner=fac)
        p = self.p.setup('_emit_raze', drear=700, dq=400, dx_=a, fac=fac, t=130, gt=50)
        p.maps[p.map_ids['bccw']][a] = 100
        self.assertEqual(p.run('dr_cc', {'dr_mv', 'dr_actn'}), 'dr_actn')

    def field_sticky(self, visible, seen):
        """The direct raze's sticky field target at 200 from the base, game time 100, last seen at `seen`: the label
        it reaches (ft_d kept, ftx_log let go) and the probe."""
        fac, owner, base = Obj(kind='Fremen'), Obj(), Obj(posx=0, posy=0)
        tgt = Obj(owner=owner, visible=visible, posx=200, posy=0)
        p = self.p.setup('_emit_raze', fte=tgt, fac=fac, ld=owner, be=base, t=100.0)
        if seen is not None:
            p.maps[p.map_ids['bcfas']][fac] = seen
        return p.run('ft_stk', {'ft_d', 'ftx_log'}), p, fac

    def test_a_field_target_in_fog_is_kept_shortly_after_it_was_seen(self):
        self.assertEqual(self.field_sticky(visible=False, seen=90.0)[0], 'ft_d')

    def test_a_field_target_long_in_fog_is_let_go_as_fog(self):
        where, p, _ = self.field_sticky(visible=False, seen=70.0)
        self.assertEqual((where, p.regs[p.frame['ftwhy']]), ('ftx_log', 'fog'))
        self.assertEqual(self.field_sticky(visible=False, seen=None)[0], 'ftx_log')

    def test_a_visible_field_target_renews_its_sight_time(self):
        where, p, fac = self.field_sticky(visible=True, seen=10.0)
        self.assertEqual((where, p.maps[p.map_ids['bcfas']][fac]), ('ft_d', 100.0))

    def latch_objective(self, dists, field=True, turret=True, mm=100.0, latched=None, gt=50.0, wave=60.0, maps=None,
                        order=None, **army):
        """Run the direct raze's objective pick with one wave army at each distance from the base B (go time gt, game
        time 100), a valid field army and a turret village, the member's M `mm` against D 100 (keep bar 70) and the
        latch map holding `latched` for the member. `order` ('base' / 'village', else none) is the target of the
        AIOrder every army is in. Returns the probe with .dob / .base / .fte / .tve / .fac set."""
        fac, owner, base = Obj(kind='Fremen'), Obj(), Obj(posx=0, posy=0)
        fte = Obj(owner=owner, posx=200, posy=0) if field else None
        tve = Obj(posx=150, posy=0) if turret else None
        armies = [Obj(posx=d, posy=0, **army) for d in dists]
        base.update(_cls='ent.Structure')
        order = {'base': base, 'village': Obj(_cls='ent.Structure', posx=150, posy=0)}.get(order)
        orders = [] if order is None else [Obj(units=armies, target=order)]
        p = self.p.setup('_emit_raze', garr=armies, orders=orders, fte=fte, tve=tve, be=base, fac=fac, mm_=mm, dd=100.0, gt=gt,
                         t=100.0, ld=owner)
        p.logs = []
        if maps is not None:
            p.maps = maps
        for a in armies:
            if wave is not None:
                p.maps[p.map_ids['bcdpa']][a] = wave
        if latched is not None:
            p.maps[p.map_ids['bclat']][fac] = latched
        p.run('dob_lt', {'dob_d'})
        p.gate = lambda: self.turret_gate(p)
        p.dob, p.base, p.fte, p.tve, p.fac = p.regs[p.frame['dob']], base, fte, tve, fac
        return p

    def turret_gate(self, p):
        """Where the turret-village pick goes next with the probe's maps: 'tv_sel' (it runs) or 'tv_e' (skipped)."""
        return p.run('tv_gate', {'tv_sel', 'tv_e'})

    def latch_rows(self, p):
        return [e for e in p.logs if e.get('act') == 'latch']

    def test_a_wave_army_near_the_base_makes_it_the_objective_over_a_field_army(self):
        p = self.latch_objective([400, 100])
        self.assertIs(p.dob, p.base)
        self.assertEqual(p.maps[p.map_ids['bclat']][p.fac], 50.0)
        rows = self.latch_rows(p)
        self.assertEqual([r['d'] for r in rows], [100])
        self.assertEqual([r['ot'] for r in rows], ['none'])

    def test_an_army_at_the_approach_ring_latches(self):
        p = self.latch_objective([400, 200])
        self.assertIs(p.dob, p.base)
        self.assertEqual([r['d'] for r in self.latch_rows(p)], [200])

    def test_an_army_ordered_at_the_base_latches_and_logs_it(self):
        p = self.latch_objective([200], order='base')
        self.assertIs(p.dob, p.base)
        self.assertEqual([r['ot'] for r in self.latch_rows(p)], ['base'])

    def test_an_army_in_the_ring_ordered_at_a_village_does_not_latch(self):
        p = self.latch_objective([200], order='village')
        self.assertIs(p.dob, p.fte)
        self.assertEqual(self.latch_rows(p), [])
        self.assertNotIn(p.fac, p.maps[p.map_ids['bclat']])
        p = self.latch_objective([200, 240], order='village', field=False)
        self.assertIs(p.dob, p.tve)

    def test_an_army_beyond_the_ring_does_not_latch(self):
        p = self.latch_objective([260])
        self.assertIs(p.dob, p.fte)

    def test_no_turret_village_is_chosen_once_latched_in_this_go(self):
        p = self.latch_objective([400])
        self.assertEqual(p.gate(), 'tv_sel')
        p.maps[p.map_ids['bclat']][p.fac] = 50.0
        self.assertEqual(p.gate(), 'tv_e')
        p.maps[p.map_ids['bclat']][p.fac] = 30.0
        self.assertEqual(p.gate(), 'tv_sel', 'an earlier go latched')
        p.maps[p.map_ids['bclat']][p.fac] = 50.0
        p.regs[p.frame['mm_']] = 60.0
        self.assertEqual(p.gate(), 'tv_sel', 'below the keep bar')

    def test_without_an_army_in_the_latch_radius_the_old_order_stands(self):
        p = self.latch_objective([400, 300])
        self.assertIs(p.dob, p.fte)
        self.assertNotIn(p.fac, p.maps[p.map_ids['bclat']])
        self.assertEqual(self.latch_rows(p), [])
        p = self.latch_objective([400, 300], field=False)
        self.assertIs(p.dob, p.tve)

    def test_the_latch_holds_after_the_army_steps_back_out_in_the_same_go(self):
        first = self.latch_objective([100])
        again = self.latch_objective([400], maps=first.maps, latched=50.0)
        self.assertIs(again.dob, again.base)
        self.assertEqual(self.latch_rows(again), [], 'the latch row is logged once per go')

    def test_a_new_go_starts_unlatched(self):
        p = self.latch_objective([400], latched=30.0)
        self.assertIs(p.dob, p.fte)

    def test_a_dying_or_non_wave_army_does_not_latch(self):
        for kw in ({'life': 0.1}, {'wave': None}, {'wave': 10.0}):
            p = self.latch_objective([100], **kw)
            self.assertIs(p.dob, p.fte, kw)

    def test_a_member_below_the_keep_bar_does_not_latch_or_hold_the_latch(self):
        p = self.latch_objective([100], mm=60.0)
        self.assertIs(p.dob, p.fte)
        p = self.latch_objective([400], mm=60.0, latched=50.0)
        self.assertIs(p.dob, p.fte)

    def test_field_pick_ratio_is_the_owners_power_over_ours_and_is_logged(self):
        fac, owner, base = Obj(kind='Fremen'), Obj(), Obj(posx=0, posy=0)
        tgt = Obj(owner=owner, posx=200, posy=0)
        p = self.p.setup('_emit_raze', fts=300000.0, fto2=1000000.0)
        p.run('fts_d', {'ft_rc'})
        self.assertAlmostEqual(p.regs[p.frame['ftrt']], 0.3)
        p = self.p.setup('_emit_raze', fts=300000.0, fto2=0.0)
        p.run('fts_d', {'ft_rc'})
        self.assertEqual(p.regs[p.frame['ftrt']], 1000, 'ours near B is 0: the ratio is capped')
        for ours, act in ((1000000.0, 'field'), (4000000.0, 'fdrop')):
            p = self.p.setup('_emit_raze', fte=tgt, fac=fac, ld=owner, be=base, t=100.0, fts=300000.0, fto2=ours,
                             ftrt=0.3 if act == 'field' else 0.075, ftbar=0.3, fthad=True, bcft={})
            p.logs = []
            p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
            p.run('ft_d', {'ft_e'})
            self.assertEqual([r['ratio'] for r in p.logs if r.get('act') == act], [30 if act == 'field' else 7], act)

    def test_phase_hold_restarts_when_desired_transition_changes(self):
        fac, base = Obj(), Obj()
        p = self.p.setup('_emit_phase', fac=fac, be=base, bccs={base: 100}, ph=1, nph=0, t=125)
        p.maps[p.map_ids['bccp']][fac] = {base: 1}
        # The old timer belongs to muster -> go, not the newly requested muster -> attrition.
        if 'bccn' in p.map_ids:
            p.maps[p.map_ids['bccn']][fac] = {base: 2}
        self.assertEqual(p.run('p_cond', {'p_start', 'p_set', 'act'}), 'p_start')

    def test_unchanged_phase_condition_can_complete_its_hold(self):
        fac, base = Obj(), Obj()
        p = self.p.setup('_emit_phase', fac=fac, be=base, bccs={base: 100}, ph=1, nph=0, t=125)
        p.maps[p.map_ids['bccp']][fac] = {base: 1}
        if 'bccn' in p.map_ids:
            p.maps[p.map_ids['bccn']][fac] = {base: 0}
        self.assertEqual(p.run('p_cond', {'p_start', 'p_set', 'act'}), 'p_set')

    def test_denied_raze_claim_stops_before_command_or_ownership_marks(self):
        p = self.p.setup('_emit_raze', dx_=Obj(claim_ok=False), t=100, bcmc={})
        fb = p.fb
        claim = p.frame['helpers']['claim']
        pc = next(i for i in range(fb.labels['drb_d'], fb.labels['dr_nf'])
                  if fb.ops[i].op == 'Call2' and fb.ops[i].df['fun'].value == claim)
        result_reg = fb.ops[pc].df['dst'].value
        p.regs[result_reg] = False
        # A refusal must branch back to the army loop before the strike/worm query.
        self.assertEqual(fb.ops[pc + 1].op, 'JFalse')
        self.assertEqual(pc + 2 + fb.ops[pc + 1].df['offset'].value, fb.labels['dr'])

    def test_defense_readings_are_bound_to_the_base(self):
        fac, partner, base, previous_base = Obj(), Obj(), Obj(), Obj()
        p = self.p.setup('_emit_numbers', fac=fac, dfx=partner, be=base, bcd={partner: 999000},
                         bcdt={partner: 99}, t=100, dn=0, dsum=0, dmax=0, dmin=1 << 30)
        if 'bcdb' in p.map_ids:
            p.maps[p.map_ids['bcdb']][partner] = previous_base
        p.run('dd_m', {'dd'})
        self.assertEqual(p.regs[p.frame['dn']], 0, 'a fresh reading of another base entered the mean')

    def test_current_base_defense_readings_still_count(self):
        fac, partner, base = Obj(), Obj(), Obj()
        p = self.p.setup('_emit_numbers', fac=fac, dfx=partner, be=base, bcd={partner: 999000},
                         bcdt={partner: 99}, t=100, dn=0, dsum=0, dmax=0, dmin=1 << 30)
        if 'bcdb' in p.map_ids:
            p.maps[p.map_ids['bcdb']][partner] = base
        p.run('dd_m', {'dd'})
        self.assertEqual(p.regs[p.frame['dn']], 1)
        self.assertEqual(p.regs[p.frame['dsum']], 999000)

    def test_campaign_checks_war_before_posting_or_taking_armies(self):
        p = self.p
        frame = p.frames['build_bk_campaign']
        fb = frame['fb']
        calls = [(i, op) for i, op in enumerate(fb.ops[:fb.labels['sg']])
                 if op.op.startswith('Call') and p.names.get(op.df.get('fun').value, '').endswith('areAtWar')]
        self.assertEqual(len(calls), 1, 'assault level does not guarantee declareWar succeeded')

    def test_campaign_reads_enemy_power_without_partner_discount(self):
        fac, target = Obj(), Obj(zone=None)
        p = self.p.setup('build_forecast', theirs=1000000, ours=700000, jh=350000, zero=0)
        p.regs.update({0: fac, 1: target})
        p.run('nojoint', {'end'})
        self.assertEqual(p.maps[p.map_ids['fct']][fac], 650000,
                         'ordinary forecast callers retain their existing partner credit')
        stored = p.maps[p.map_ids.get('fct_raw', p.map_ids['fct'])][fac]
        self.assertEqual(stored, 1000000, 'campaign must count coalition support only in its own M')
        frame = p.frames['_emit_numbers']
        fb = frame['fb']
        selected = [op.df['global'].value for op in fb.ops[:fb.labels['dd']]
                    if op.op == 'GetGlobal']
        self.assertIn(p.map_ids['fct_raw'], selected)

    def test_active_foothold_keeps_its_target_during_candidate_scan(self):
        active, nearer = Obj(), Obj()
        p = self.p.setup('_emit_muster', ffc=active, oce=active, ocap=True, ffq=200, ffbd=10,
                         ffv=nearer, ffst=False)
        p.run('ffl_pick', {'ffl', 'ffl_d'})
        self.assertIs(p.regs[p.frame['ffv']], active)

    def test_inactive_foothold_keeps_the_nearer_candidate(self):
        candidate, nearer = Obj(), Obj()
        p = self.p.setup('_emit_muster', ffc=candidate, oce=candidate, ocap=False, ffq=200, ffbd=10,
                         ffv=nearer, ffst=False)
        p.run('ffl_pick', {'ffl', 'ffl_d'})
        self.assertIs(p.regs[p.frame['ffv']], nearer)

    def test_prelaunch_route_uses_the_gathering_point(self):
        p = self.p
        f = p.frames['_emit_muster']
        fb = f['fb']
        # The route's target coordinates must be the gathering point, before any ArmySiege launch.
        start, end = fb.labels['mu_att'], fb.labels['mu_ffgd']
        writes = [(op.df['dst'].value, op.df['src'].value) for op in fb.ops[start:end] if op.op == 'Mov']
        self.assertTrue(any(src == f['gpx'] for _, src in writes), 'route currently heads for the village zone')


if __name__ == '__main__':
    unittest.main()
