"""Reader-boundary checks of tools/strategyreview.py with fixture rows: sessions, cut, stale observations, duplicates,
missing data, attribution and the health / strategy split. No assertion on a chosen partner, attack, route, timing,
win rate or scoring: the fixtures supply the inputs and the checks read what the reader reports about them."""
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import logdata
import logfeedback
import strategyreview as sr

FACS = ('Atreides', 'Harkonnen', 'Fremen', 'Smugglers')


def prep(*events):
    out = []
    for n, e in enumerate(events, 1):
        e = dict(e)
        e.setdefault('t', e.get('g', 0))
        e['_line'] = n
        out.append(e)
    return logdata.prepare(out)


def race_rows(g, h=10000.0, lead='Atreides', plan='intervene', fin=50.0):
    rows = []
    for f in FACS:
        rows.append({'e': 'vheg', 'f': f, 'g': g, 'h': h if f == lead else h / 2, 'p': 0, 'tx': 0, 'td': 1000000, 'tn': 0, 'cn': 0,
                     'cm': 0, 'fin': fin, 'fin0': fin, 'sv': 0})
        rows.append({'e': 'bthreat', 'f': f, 'g': g, 'h': h, 'r': 1, 'c': 1, 'gov': -1, 'eta': fin, 'd': fin, 'rt': 'heg'})
        rows.append({'e': 'vplan', 'f': f, 'g': g, 'plan': 'lead' if f == lead else plan, 'lead': lead, 'rl': 'heg', 'rs': 'heg',
                     'el': 9.0, 'es': 9.0, 'kd': 2.0, 'hp': 100, 'mode': '-', 'rej': '-', 'why': plan, 'lvl': 0, 'elr': 8.0,
                     'en': 7, 'need': '-', 'gap': '-', 'fb': '-', 'imm': 0, 'rev': g + 60, 'soon': lead, 'sd': 8.0, 'sr': 'heg',
                     'lim': '-', 'kr': 0})
    return rows


def camp(f, g, ph, hp=100):
    return {'e': 'bcamp', 'f': f, 'g': g, 'act': 'state', 'tgt': {'id': 7, 'k': 'Arrakeen', 'o': 'Atreides'}, 'ph': ph,
            'D': 1, 'M': 0, 'Mn': 0, 'P': 1, 'Pm': 0, 'Da': 1, 'Larm': 1, 'cg': 1, 'hp': hp}


def win(g, blk=1):
    return {'e': 'win', 'f': 'Atreides', 'v': 'Hegemony', 'blk': blk, 'g': g}


class Review(unittest.TestCase):
    def test_sessions_never_mix(self):
        first = race_rows(100.0, h=12000.0) + [win(120.0)]
        second = race_rows(10.0, h=500.0, lead='Fremen')   # the clock resets: a second session
        revs = sr.review_all(prep(*first, *second))
        self.assertEqual(sorted(revs), [1, 2])
        self.assertEqual(revs[1]['result']['category'], 'milestone')
        self.assertEqual(revs[2]['result']['category'], 'censored')
        self.assertEqual(revs[2]['factions']['Atreides']['finish']['h'], 250.0)   # nothing of session 1 leaks in

    def test_cut_at_first_win_row_and_later_rows_are_inert(self):
        before = race_rows(100.0, h=12000.0) + [win(101.0)]
        after = race_rows(200.0, h=29999.0, plan='none') + [win(201.0), camp('Fremen', 202.0, 2, 10)]
        a, b = sr.review(prep(*before)), sr.review(prep(*before, *after))
        self.assertEqual(b['result']['rows_after_cut'], len(after))
        for key in ('factions', 'timeline', 'episodes', 'counts', 'chains', 'campaigns'):
            self.assertEqual(a[key], b[key], key)
        self.assertEqual(b['result']['g'], 101.0)

    def test_win_with_blk_zero_is_a_win_and_no_win_is_censored(self):
        self.assertEqual(sr.review(prep(*race_rows(10.0), win(11.0, blk=0)))['result']['category'], 'win')
        rev = sr.review(prep(*race_rows(10.0)))
        self.assertEqual(rev['result']['category'], 'censored')
        self.assertIsNone(rev['result']['faction'])

    def test_stale_observation_keeps_its_age(self):
        rows = race_rows(10.0) + [{'e': 'snap', 'f': 'Fremen', 'g': 400.0, 'inf': 5, 'sol': 6}, win(401.0)]
        rows[0] = dict(rows[0], h=777.0)   # the Atreides vheg at g10 is never refreshed
        rev = sr.review(prep(*rows))
        fin = rev['factions']['Atreides']['finish']
        self.assertEqual(fin['h'], 777.0)
        self.assertAlmostEqual(fin['age_s'], 391.0)
        late = rev['timeline'][-1]['state']['Atreides']['vheg']
        self.assertAlmostEqual(late['age'], 391.0)

    def test_forecasts_are_not_observations(self):
        rev = sr.review(prep(*race_rows(10.0, fin=3.0), win(11.0)))
        state = rev['timeline'][-1]['state']['Harkonnen']
        self.assertEqual(set(state['vplan']['forecast']) & {'el', 'es', 'elr', 'kd', 'rev'}, {'el', 'es', 'elr', 'kd', 'rev'})
        self.assertFalse(set(state['vplan']['obs']) & {'el', 'es', 'elr', 'kd', 'rev'})
        self.assertFalse(set(state['vheg']['obs']) & {'fin', 'fin0'})
        self.assertFalse(set(state['bthreat']['obs']) & {'eta', 'd'})

    def test_duplicate_end_and_stop_rows_count_one_order(self):
        order = {'e': 'order', 'oid': 5, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'g': 20.0,
                 'tgt': {'id': 9, 'k': 'Village', 'o': 'Atreides', 'p': 'V'}}
        end = {'e': 'end', 'oid': 5, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'g': 30.0,
               'tgt': order['tgt']}
        rows = race_rows(10.0) + [order, dict(order), end, dict(end, e='stop', src='x'), win(40.0)]
        rev = sr.review(prep(*rows))
        fremen = rev['factions']['Fremen']
        self.assertEqual(fremen['attack_orders'], 1)
        self.assertEqual(fremen['cost'].get('orders cancelled (any target)'), 1)
        self.assertEqual(fremen['episodes'][0]['order_ends'], {'Cancel': 1})

    def test_missing_and_unusable_rows_are_coverage_not_evidence(self):
        self.assertFalse(sr.review(prep())['available'])
        rows = race_rows(10.0) + [{'e': 'vheg', 'f': 'Atreides', 'g': float('nan'), 'h': 1}, {'e': 'vheg', 'f': 'Atreides', 'h': 1, 't': 10.0}]
        rev = sr.review(prep(*rows))
        self.assertTrue(rev['available'])
        self.assertEqual(rev['coverage']['rows'] - rev['coverage']['usable'], sum(rev['coverage']['dropped'].values()))
        self.assertGreaterEqual(rev['coverage']['rows'] - rev['coverage']['usable'], 1)

    def test_player_without_any_attack_is_reported_as_such(self):
        rows = race_rows(10.0) + [{'e': 'raid', 'f': 'Harkonnen', 'g': 11.0, 'act': 'refuse', 'why': 'weak'}, win(12.0)]
        d = sr.review(prep(*rows))['factions']['Harkonnen']
        self.assertTrue(d['never_attacked'])
        self.assertEqual(d['raids'], {'starts': 0, 'refusals': 1, 'refusal_reasons': {'weak': 1}})
        self.assertIn('never attacked', sr.format_short(sr.review(prep(*rows))))

    def test_forced_peace_is_attributed_to_the_buyer_and_its_linked_effects(self):
        tgt = {'id': 9, 'k': 'Village', 'o': 'Atreides', 'p': 'V'}
        rows = race_rows(10.0) + [
            {'e': 'end', 'oid': 8, 'f': 'Smugglers', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'g': 100.0, 'tgt': tgt},
            {'e': 'dsend', 'f': 'Atreides', 'to': 'Smugglers', 'stl': 'ForcePeace', 'ot': 100.0, 'g': 100.0,
             'cost': [{'qty': 100, 'res': 'Influence'}]},
            {'e': 'pdec', 'f': 'Smugglers', 'to': 'Atreides', 'act': 'blocked', 'why': 'bk', 'r': 28, 'g': 100.0},
            {'e': 'end', 'oid': 9, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'g': 100.0, 'tgt': tgt},
            win(110.0)]
        rev = sr.review(prep(*rows))
        chain = next(c for c in rev['chains'] if c['kind'] == 'forced_peace')
        self.assertEqual((chain['actor'], chain['affected'], chain['cost']), ('Atreides', 'Smugglers', {'Influence': 100}))
        self.assertEqual(sum('cancelled in that tick' in x for x in chain['observed']), 1)   # Fremen's own cancel is not this pair's
        self.assertTrue(any('PeaceGracePeriod' in x for x in chain['observed']))
        self.assertEqual(rev['factions']['Atreides']['cost'].get('Influence'), 100)

    def test_decision_view_hides_private_rows_of_others(self):
        rev = sr.review(prep(*race_rows(10.0), camp('Fremen', 10.0, 0), win(11.0)))
        entry = rev['timeline'][-1]
        view = sr.decision_view(entry, 'Harkonnen')
        self.assertIn('vplan', view['Harkonnen'])
        self.assertEqual(set(view['Fremen']), set(sr.PUBLIC_KINDS) & set(entry['state']['Fremen']))
        self.assertIn('camp', entry['state']['Fremen'])   # the retrospective view keeps it

    def test_shared_battle_is_one_campaign_with_participants(self):
        rows = race_rows(10.0) + [camp('Fremen', 12.0, 0), camp('Harkonnen', 12.0, 1, 90), win(20.0)]
        camps = sr.review(prep(*rows))['campaigns']
        self.assertEqual(len(camps), 1)
        self.assertEqual(sorted(camps[0]['participants']), ['Fremen', 'Harkonnen'])
        self.assertEqual(camps[0]['min_hp'], 90)


class Cache(unittest.TestCase):
    def test_cache_by_hash_and_session_never_double_counts(self):
        rows = prep(*race_rows(10.0), win(11.0))
        sha = 'ab' * 32
        with tempfile.TemporaryDirectory() as d:
            one = sr.cached_review(rows, sha, 1, d)
            two = sr.cached_review(rows, sha, 1, d)
            self.assertEqual(one['result'], two['result'])
            sr.cached_review(rows, sha, 2, d)
            sr.cached_review(rows, 'cd' * 32, 1, d)
            self.assertEqual(len(list(Path(d).glob('*.json'))), 3)
            self.assertEqual(sr.summarize_cache(d)['sessions'], 3)

    def test_cache_ignores_other_analyzer_versions_and_damaged_files(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'x-s1-v1.json').write_text('{', encoding='utf-8')
            (Path(d) / 'y-s1-v1.json').write_text(json.dumps({'analyzer_version': 0, 'source_sha256': 'y' * 64}), encoding='utf-8')
            self.assertEqual(sr.load_cached(d), {})

    def test_unwritable_cache_does_not_fail_the_review(self):
        rows = prep(*race_rows(10.0), win(11.0))
        with tempfile.TemporaryDirectory() as d:
            blocker = Path(d) / 'file'
            blocker.write_text('x', encoding='utf-8')
            self.assertTrue(sr.cached_review(rows, 'ef' * 32, 1, blocker / 'sub')['available'])


class HealthSplit(unittest.TestCase):
    def test_strategy_section_is_json_and_never_a_health_finding(self):
        events = [dict(e, t=e['g'], _line=n) for n, e in enumerate(race_rows(10.0) + [win(11.0)], 1)]
        report = logfeedback.analyze(events)
        self.assertTrue(report['strategy']['available'])
        json.dumps(report, allow_nan=False)
        self.assertFalse(any('strategy' in f['kind'] for f in report['findings']))
        self.assertIn('Strategy review', logfeedback.format_feedback(report))

    def test_an_analyzer_defect_stays_out_of_strict(self):
        events = [dict(e, t=e['g'], _line=n) for n, e in enumerate(race_rows(10.0), 1)]
        base = logfeedback.failed_validation(logfeedback.analyze(events))
        with patch.object(sr, 'review', side_effect=RuntimeError('boom')):
            report = logfeedback.analyze(events)
        self.assertFalse(report['strategy']['available'])
        self.assertIn('boom', report['strategy']['error'])
        self.assertEqual(logfeedback.failed_validation(report), base)


if __name__ == '__main__':
    unittest.main()


class Wiring(unittest.TestCase):
    """The review reads matchoutcome's category and cut, strategypairs' pair histories and the AI-off periods."""

    def test_pairs_fill_the_section_and_a_forced_peace_is_one_chain(self):
        rows = race_rows(100.0) + [
            {'e': 'dsend', 'f': 'Atreides', 'to': 'Smugglers', 'g': 105.0, 'r': 1, 'stl': 'ForcePeace', 'ot': 105.0, 'sres': [], 'rres': [],
             'stre': '[ImproveRelations]', 'rtre': '[ImproveRelations]', 'cost': [{'qty': 100, 'res': 'Influence'}]},
            {'e': 'dans', 'f': 'Smugglers', 'from': 'Atreides', 'g': 105.0, 'act': 'confirm', 'why': 'orig', 'r': 1, 'stl': 'ForcePeace',
             'ot': 105.0, 'age': 0, 'exp': False, 'stre': '[ImproveRelations]', 'rtre': '[ImproveRelations]'},
            {'e': 'dstat', 'f': 'Atreides', 'to': 'Smugglers', 'g': 105.0, 'st0': 'War', 'st1': 'Peace'}, win(110.0)]
        rev = sr.review(prep(*rows))
        self.assertTrue(rev['sections']['pairs']['pairs'])
        self.assertEqual([c['kind'] for c in rev['chains']].count('forced_peace'), 1)
        self.assertTrue(any('Atreides - Smugglers' in x and 'forced peace by Atreides' in x for x in sr.short(rev)['pairs']))

    def test_pairs_and_review_share_the_cut(self):
        rev = sr.review(prep(*race_rows(100.0), win(101.0), *race_rows(200.0)))
        self.assertEqual(rev['sections']['pairs']['coverage']['cut']['line'], rev['result']['line'])

    def test_censor_reason_and_flags_reach_the_result_and_coverage(self):
        rev = sr.review(prep(*race_rows(10.0)))
        self.assertEqual((rev['result']['category'], rev['result']['reason']), ('censored', 'unknown_stop'))
        self.assertEqual(rev['coverage']['censor_reason'], 'unknown_stop')

    def test_an_ai_off_span_ends_a_window_and_excludes_its_rows(self):
        off = {'e': 'call', 'fn': 'x.set_isAI', 'f': 'Harkonnen', 'a1': False, 'g': 125.0}
        rows = race_rows(100.0) + [off] + race_rows(160.0) + [win(170.0)]
        rev = sr.review(prep(*rows))
        eps = [e for e in rev['episodes'] if e['faction'] == 'Harkonnen']
        self.assertTrue(eps and all(e['g1'] <= 125.0 for e in eps))
        self.assertGreaterEqual(rev['coverage']['plan_rows_excluded_ai_off'].get('Harkonnen', 0), 1)

    def test_cache_key_carries_the_versions_of_the_embedded_tools(self):
        import matchoutcome
        import strategypairs
        self.assertIn(f'p{strategypairs.VERSION}', sr.ANALYZER_VERSION)
        self.assertIn(f'm{matchoutcome.VERSION}', sr.ANALYZER_VERSION)
