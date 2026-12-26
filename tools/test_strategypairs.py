"""tools/strategypairs.py on fixture rows: attribution of a status change (forced / voluntary / council / declaration /
unattributed), offer reconstruction in any row order, missing data and the cutoff. Rows only (no boot, no log files).
Nothing here pins a preferred partner, attack or timing: only what a row says."""
import random
import unittest

import strategypairs as sp

A, H, F, S = 'Atreides', 'Harkonnen', 'Fremen', 'Smugglers'


def row(e, g, line, **kw):
    return dict(kw, e=e, g=float(g), t=float(g), _line=line, _session=1, _validation_errors=[])


def forced(g=3370.07, sender=A, to=S, send_row=True):
    ot = g
    rows = [row('dstat', g, 10, f=sender, to=to, st0='War', st1='Peace'),
            row('dtrt', g, 11, f=sender, to=to, k='ImproveRelations', re=False, st0='War', st1='Peace'),
            row('dans', g, 12, f=to, **{'from': sender}, act='confirm', why='orig', r=1, stl='ForcePeace', ot=ot, age=0,
                exp=False, stre='[ImproveRelations]', rtre='[ImproveRelations]'),
            row('pdec', g, 14, f=sender, to=to, act='force', why='force', r=1, st=0, inf=131),
            row('pdec', g + 0.05, 15, f=to, to=sender, act='blocked', why='bk', r=28, st=1, inf=175),
            row('stop', g, 13, f=to, oid=51570, act='ArmySiege', sa='Liberate', why='Cancel',
                tgt={'id': 868, 'k': 'Village', 'o': sender})]
    if send_row:
        rows.append(row('dsend', g, 16, f=sender, to=to, r=1, stl='ForcePeace', ot=ot, sres=[], rres=[],
                        stre='[ImproveRelations]', rtre='[ImproveRelations]', cost=[{'qty': 100, 'res': 'Influence'}]))
    return rows


def truce(g=850.5, sender=S, to=H, accept_row=True):
    ot = g - 1.0
    rows = [row('dsend', ot, 1, f=sender, to=to, r=1, stl='Normal', ot=ot, sres=[], rres=[], stre='[ImproveRelations]',
                rtre='[ImproveRelations]', cost=[]),
            row('dstat', g, 2, f=sender, to=to, st0='War', st1='Peace'),
            row('dtrt', g, 3, f=sender, to=to, k='ImproveRelations', re=False, st0='War', st1='Peace'),
            row('dans', g, 4, f=to, **{'from': sender}, act='confirm', why='orig', r=1, stl='Normal', ot=ot, age=100, exp=False,
                stre='[ImproveRelations]', rtre='[ImproveRelations]')]
    if accept_row:
        rows.append(row('peace', g, 5, f=to, act='accept', **{'from': sender}, why='coalition', nt=2))
    return rows


class Attribution(unittest.TestCase):
    def test_attempts_belong_only_to_their_own_interval_including_the_closing_tick(self):
        rows = truce(100, A, H) + [
            row('dwar', 410, 10, f=H, to=A, r=1),
            row('dstat', 410, 11, f=H, to=A, st0='Peace', st1='War'),
            row('dstat', 750, 12, f=A, to=H, st0='War', st1='Peace'),
            row('dwar', 1100, 13, f=A, to=H, r=1),
            row('pdec', 1100, 14, f=A, to=H, act='force', why='force', r=29)]
        peace, war, later, last = sp.pair_histories(rows)['changes']

        def attempts(change):
            return {k['faction']: k['first_attempt_after'] for k in change['constrained']}

        self.assertIsNone(attempts(peace)[A])
        self.assertEqual(attempts(peace)[H]['g'], 410)
        self.assertIsNone(attempts(war)[A])
        self.assertEqual(attempts(later)[A]['g'], 1100)
        self.assertEqual(attempts(last)[A]['reason'], 'WarGracePeriod')

    def test_first_war_attempt_includes_engine_refusal_but_skips_unrelated_or_gated_rows(self):
        rows = truce(100, A, H) + [
            row('pdec', 200, 6, f=A, to=H, act='blocked', why='order', r=-1),
            row('pdec', 205, 7, f=A, to=H, act='blocked', why='coalition', r=16),
            row('pdec', 415, 8, f=A, to=H, act='blocked', why='bk', r=16, vd=401),
            row('dwar', 450, 9, f=A, to=H, r=1)]
        first = next(k['first_attempt_after'] for k in sp.pair_histories(rows)['changes'][0]['constrained']
                     if k['faction'] == A)
        self.assertEqual((first['g'], first['reason'], first['did']), (415, 'MissingResources', 401))
        self.assertFalse(first['inside_window'])

    def test_partial_log_keeps_all_seats_and_decodes_mixed_proposals(self):
        rows = [row('dwar', 50, 1, f='Ecaz', to='Vernius', r=1),
                row('dtrt', 80, 2, f='Vernius', to='Corrino', k='TradeAgreement')]
        pairs = sp.pair_histories(rows)['pairs']
        self.assertEqual(pairs['Ecaz|Vernius']['attempts'][0]['f'], 'Ecaz')
        self.assertEqual(pairs['Corrino|Vernius']['treaties'][0]['k'], 'TradeAgreement')
        self.assertEqual(sp._proposal_kinds(4 | 32 | 64 | 128), ['bk', 'break', 'stand', 'pledge'])

    def test_a_forced_peace_is_attributed_to_the_sender_whatever_the_row_order(self):
        rows = forced()
        for seed in range(6):
            random.Random(seed).shuffle(rows)
            c = sp.pair_histories(rows)['changes'][0]
            self.assertEqual((c['category'], c['actor'], c['target']), ('forced_peace', A, S))
            self.assertEqual(c['voluntary'], {A: True, S: False})
            self.assertEqual(c['paid'][A], [{'qty': 100, 'res': 'Influence'}])

    def test_the_confirmation_before_its_send_row_is_one_offer(self):
        res = sp.pair_histories(forced())
        (offer,) = res['pairs'][sp._pair(A, S)]['offers']
        self.assertEqual((offer['sender'], offer['recipient'], offer['style'], offer['outcome']), (A, S, 'ForcePeace', 'accepted'))
        self.assertTrue(offer['confirmed_before_send'] or offer['sent'] is not None)
        self.assertEqual(offer['change'], 0)

    def test_the_forced_peace_names_who_is_barred_and_when(self):
        c = sp.pair_histories(forced(3370.0))['changes'][0]
        self.assertEqual({k['faction'] for k in c['constrained']}, {A, S})
        self.assertTrue(all(k['barred'] == 'declare_war' and k['until_g'] == 3370.0 + 300 for k in c['constrained']))
        sm = [k for k in c['constrained'] if k['faction'] == S][0]
        self.assertEqual(sm['first_attempt_after']['reason'], 'PeaceGracePeriod')
        self.assertTrue(sm['first_attempt_after']['inside_window'])
        self.assertEqual([o['oid'] for o in c['cancelled_orders']], [51570])

    def test_a_forced_peace_without_its_send_row_is_still_attributed_and_flagged(self):
        c = sp.pair_histories(forced(send_row=False))['changes'][0]
        self.assertEqual((c['category'], c['actor']), ('forced_peace', A))
        self.assertFalse(c['detail']['offer_send_row'])

    def test_a_voluntary_truce_differs_from_a_forced_one(self):
        res = sp.pair_histories(truce() + forced(3370.07))
        cats = {c['pair']: c for c in res['changes']}
        v = cats[sp._pair(S, H)]
        self.assertEqual((v['category'], v['actor'], v['target']), ('voluntary_deal', S, H))
        self.assertEqual(v['voluntary'], {S: True, H: True})
        self.assertEqual(cats[sp._pair(A, S)]['category'], 'forced_peace')

    def test_two_truces_at_one_tick_each_join_their_own_offer(self):
        rows = [dict(r, _line=r['_line'] + 100, **({'to': F} if r['e'] in ('dsend', 'dstat', 'dtrt') else {}),
                     **({'f': F} if r['e'] in ('dans', 'peace') else {})) for r in truce(850.5, S, F)] + truce(850.5, S, H)
        res = sp.pair_histories(rows)
        self.assertEqual(sorted((c['actor'], c['target']) for c in res['changes']), [(S, F), (S, H)])
        self.assertTrue(all(c['category'] == 'voluntary_deal' for c in res['changes']))

    def test_a_peace_at_a_won_diplomatic_congress_is_a_council_effect(self):
        rows = [row('dstat', 3002.0, 1, f=A, to=F, st0='War', st1='Peace'),
                row('dtrt', 3002.0, 2, f=A, to=F, k='ImproveRelations', re=False, st0='War', st1='Peace'),
                row('cnr', 3002.0, 3, n=5, r='DiplomaticCongresses', nc=4, v0=293, v1=48, wi=0, wk=A),
                row('cnv', 3002.0, 4, n=5, r='DiplomaticCongresses', f=A, v=290, fr=0, w=True)]
        c = sp.pair_histories(rows)['changes'][0]
        self.assertEqual((c['category'], c['actor']), ('council_effect', A))
        self.assertEqual(c['voluntary'], {A: True, F: False})
        self.assertEqual(c['detail']['ballots'][0]['v'], 290)

    def test_a_declared_war_is_an_explicit_declaration_and_a_war_without_dwar_is_unattributed(self):
        rows = [row('dtend', 2130, 1, f=H, to=A, k='ImproveRelations', **{'age': 105295}),
                row('dstat', 2130, 2, f=H, to=A, st0='Peace', st1='War'),
                row('dwar', 2130, 3, f=H, to=A, r=1, st0='Peace', st1='War'),
                row('dtend', 3006.6, 4, f=A, to=F, k='ImproveRelations', **{'age': 46000}),
                row('dstat', 3006.6, 5, f=A, to=F, st0='Peace', st1='War')]
        c0, c1 = sp.pair_histories(rows)['changes']
        self.assertEqual((c0['category'], c0['actor'], c0['target']), ('explicit_declaration', H, A))
        self.assertEqual(c0['voluntary'], {H: True, A: False})
        self.assertAlmostEqual(c0['detail']['broke_truce_age_s'], 1052.95)
        self.assertEqual((c1['category'], c1['actor']), ('unattributed', None))
        self.assertIn('no expiry', c1['detail']['note'])

    def test_a_peace_with_no_evidence_stays_unattributed(self):
        c = sp.pair_histories([row('dstat', 100, 1, f=A, to=H, st0='War', st1='Peace')])['changes'][0]
        self.assertEqual((c['category'], c['actor'], c['voluntary']), ('unattributed', None, {A: None, H: None}))

    def test_a_confirmed_resource_trade_is_not_taken_for_the_truce(self):
        rows = [row('dstat', 100, 1, f=A, to=H, st0='War', st1='Peace'),
                row('dans', 100, 2, f=H, **{'from': A}, act='confirm', why='orig', r=1, stl='Normal', ot=90, age=100, exp=False,
                    stre='[]', rtre='[]')]
        c = sp.pair_histories(rows)['changes'][0]
        self.assertEqual(c['category'], 'unattributed')
        self.assertTrue(c['ambiguity'])


class Offers(unittest.TestCase):
    def test_outcomes_accepted_refused_expired_unanswered_and_a_refused_draft(self):
        def send(ot, to, line):
            return row('dsend', ot, line, f=A, to=to, r=1, stl='Normal', ot=ot, sres=[{'qty': 5, 'res': 'Spice'}], rres=[],
                       stre='[]', rtre='[]')
        rows = [send(10, H, 1), row('dans', 12, 2, f=H, **{'from': A}, act='refuse', why='orig', r=1, ot=10, age=200, exp=False, sw=1, rw=2),
                send(20, F, 3), row('dans', 99, 4, f=F, **{'from': A}, act='refuse', why='orig', r=1, ot=20, age=7900, exp=True),
                send(30, S, 5),
                row('dsend', 40, 6, f=A, to=S, r=16, stl='ForcePeace', ot=0, cost=[{'qty': 100, 'res': 'Influence'}],
                    stre='[ImproveRelations]', rtre='[ImproveRelations]'),
                row('dans', 41, 7, f=H, **{'from': A}, act='confirm', why='orig', r=63, ot=None)]
        res = sp.pair_histories(rows, trade_days=4)
        out = {(o['recipient']): o['outcome'] for p in res['pairs'].values() for o in p['offers']}
        self.assertEqual(out, {H: 'refused', F: 'expired', S: 'unanswered'})
        unans = [o for p in res['pairs'].values() for o in p['offers'] if o['recipient'] == S][0]
        self.assertIsNone(sp.pair_histories(rows)['pairs'][sp._pair(A, S)]['offers'][0]['open_at_cutoff'])
        self.assertIn(unans['open_at_cutoff'], (True, False))
        (draft,) = res['pairs'][sp._pair(A, S)]['draft_refusals']
        self.assertEqual(draft['style'], 'ForcePeace')
        self.assertEqual(sum(res['noise'].values()), 1)

    def test_a_refusal_names_the_gate_row_that_made_it(self):
        rows = [row('dsend', 10, 1, f=A, to=H, r=1, stl='Normal', ot=10, sres=[], rres=[], stre='[ImproveRelations]', rtre='[ImproveRelations]'),
                row('dans', 12, 2, f=H, **{'from': A}, act='refuse', why='orig', r=1, ot=10, age=200, exp=False),
                row('peace', 12, 3, f=H, act='refuse', **{'from': A}, why='leader', nt=2)]
        (o,) = sp.pair_histories(rows)['pairs'][sp._pair(A, H)]['offers']
        self.assertEqual(o['gates'][0]['why'], 'leader')


class Limits(unittest.TestCase):
    def test_no_rows_and_rows_without_game_time_give_an_empty_result_not_an_error(self):
        res = sp.pair_histories([])
        self.assertEqual((res['pairs'], res['changes']), ({}, []))
        res = sp.pair_histories([{'e': 'dstat', 'f': A, 'to': H, 'st1': 'Peace', '_session': 1, '_validation_errors': []}])
        self.assertEqual(res['changes'], [])
        self.assertEqual(res['coverage']['skipped'], {'no g (dstat)': 1})
        self.assertIn('dstat', res['coverage']['missing_kinds'])

    def test_a_truce_known_only_from_its_treaty_row_is_derived_and_marked(self):
        res = sp.pair_histories([row('dtrt', 50, 1, f=A, to=H, k='ImproveRelations', re=False, st0='War', st1='Peace')])
        self.assertTrue(res['changes'][0]['derived_from_dtrt_dwar'])

    def test_rows_after_the_win_row_do_not_change_the_review(self):
        base = forced(1000.0)
        after = [row('win', 1010, 90, v='Hegemony', f=A, blk=1)] + [dict(r, _line=r['_line'] + 100) for r in forced(1100.0, sender=H, to=F)]
        res = sp.pair_histories(base + after)
        self.assertEqual(len(res['changes']), 1)
        self.assertEqual(res['coverage']['cut']['g'], 1010)
        self.assertEqual(res['coverage']['skipped'].get('after the cut row'), len(forced(1100.0, sender=H, to=F)))   # the cut is matchoutcome's: by source line

    def test_a_window_that_outlasts_the_log_is_open_at_cutoff(self):
        c = sp.pair_histories(forced(1000.0) + [row('pdec', 1100, 99, f=A, to=H, act='wait', why='none', r=-1)])['changes'][0]
        self.assertTrue(all(k['open_at_cutoff'] for k in c['constrained']))

    def test_several_sessions_are_refused(self):
        with self.assertRaises(ValueError):
            sp.pair_histories(forced() + [dict(forced()[0], _session=2)])

    def test_belief_is_unknown_and_nothing_is_ranked(self):
        c = sp.pair_histories(forced() + truce(850.5, F, H))['changes'][0]
        a = list(c['third_parties'].values())[0]['assessment']
        self.assertEqual(a['can_still_win']['belief'], 'unknown')
        self.assertEqual(a['preferred_outcome']['belief'], 'unknown')
        self.assertIsNone(a['preferred_outcome']['ranking'])

    def test_the_text_formatter_runs_and_says_who_forced_the_peace(self):
        text = sp.format_pairs(sp.pair_histories(forced() + truce(850.5, F, H)))
        self.assertIn('forced peace by Atreides on Smugglers', text)
        self.assertIn('belief unknown', text)


if __name__ == '__main__':
    unittest.main()
