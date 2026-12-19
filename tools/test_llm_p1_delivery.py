"""Phase 1 ("Make one action trustworthy") & v4 command envelope contract tests.

Every log-driven test feeds raw AIMOD log text lines through the real `aireport.parse_lines` parser
(where numeric atoms arrive as Python floats) rather than injecting synthetic Python int dicts.
Pure Python: never loads hlboot.dat or work/data.original.cdb."""
import json
import tempfile
import unittest
from pathlib import Path

import aireport
import goalfeed
import goalspec
from steer import menus, sidecar
from steer.model import CH_ADD, Edit, Limits, OP_NOOP, RuleChange, request_edit, rules_edit
from steer.normalize import normalize_int, normalize_row, parse_normalized_lines
from steer.requests import MenuItem, RequestBook, quote_item

F = 'Harkonnen'
TOK_A = 'sess-A'
TOK_B = 'sess-B'


def aimod_line(fields):
    """Render an AIMOD log line in the exact Haxe format that `aireport.parse_lines` parses."""
    def fmt(v):
        if v is None:
            return 'null'
        if isinstance(v, bool):
            return 'true' if v else 'false'
        if isinstance(v, dict):
            return '{' + ', '.join(f'{k} : {fmt(val)}' for k, val in v.items()) + '}'
        if isinstance(v, list):
            return '[' + ','.join(fmt(x) for x in v) + ']'
        return str(v)
    return '0.00 AIMOD ' + fmt(fields)


class LiveFeedAdapter:
    """Thin adapter binding `goalfeed` functions to a temporary work directory."""

    def __init__(self, work):
        self.work = work

    def adopt_session(self, faction, match):
        return goalfeed.adopt_session(faction, match, self.work)

    def new_session(self, faction, match):
        return goalfeed.new_session(faction, match, self.work)

    def request_state(self, faction):
        return goalfeed.request_state(faction, self.work)

    def command_state(self, faction):
        return goalfeed.command_state(faction, self.work)

    def ack_request(self, faction, revision, status, now=None, **kw):
        return goalfeed.ack_request(faction, revision, status, self.work, now, **kw)

    def finish_request(self, faction, rid, now=None, **kw):
        return goalfeed.finish_request(faction, rid, self.work, now, **kw)

    def ack_command(self, faction, revision, status, now=None, **kw):
        return goalfeed.ack_command(faction, revision, status, self.work, now, **kw)

    def finish_command(self, faction, did, now=None, **kw):
        return goalfeed.finish_command(faction, did, self.work, now, **kw)


class OneShotProvider:
    """Deterministic provider that runs `choose(digest, events)` once, then noops."""
    name, makes_calls, always_call = 'oneshot', True, True

    def __init__(self, choose):
        self.choose = choose
        self.calls = 0

    def decide(self, digest, events):
        self.calls += 1
        if self.calls == 1:
            return self.choose(digest, events)
        return Edit(OP_NOOP, why='done')


# ---- 1. Raw log text -> aireport.parse_lines -> input-boundary integer normalization
class NormalizationBoundaryTests(unittest.TestCase):
    def test_raw_log_lines_normalize_schema_ints_and_preserve_fractional_clocks(self):
        raw_lines = [
            aimod_line({'e': 'gsess', 'tok': TOK_A, 'g': 0.25, 't': 1.125}),
            aimod_line({'e': 'gcap', 'rq': 7, 'cmd': 5, 'v': 4, 'g': 0.5, 't': 1.25}),
            aimod_line({'e': 'gack', 'f': F, 'op': 'rules', 'rev': 42, 'status': 'accepted', 'g': 10.75}),
            aimod_line({'e': 'greq', 'f': F, 'rid': 5, 'rev': 43, 'st': 'settled', 'why': 'ok', 'late': 0, 'g': 12.5}),
            aimod_line({'e': 'cnest', 'f': F, 'n': 12, 'el': 1, 'hold': 0, 'ch': 'DuneGovernor', 'nx': 800,
                        'inf': 300.5, 'us': 350, 'rv': 40.5, 'g': 7260.375}),
            aimod_line({'e': 'cnasm', 'f': F, 'n': 12, 'my': 40, 'g': 7500.5}),
            aimod_line({'e': 'cnv', 'f': F, 'n': 12, 'v': 40, 'fr': 10, 'w': 1, 'g': 7500.5}),
            aimod_line({'e': 'cnr', 'n': 12, 'r': 'DuneGovernor', 'g': 7500.5}),
            aimod_line({'e': 'cnf', 'n': 12, 'g': 7500.5}),
            aimod_line({'e': 'gcmd', 'f': F, 'did': 9, 'rev': 50, 'pol': 42, 'st': 'recorded', 'late': 0,
                        'g': 7510.125, 'ot': 4740.1907527445655}),
        ]
        # Confirm the raw parser indeed yields floats for integers.
        parsed = aireport.parse_lines(raw_lines)
        self.assertIs(type(parsed[1]['rq']), float)
        self.assertIs(type(parsed[2]['rev']), float)
        self.assertIs(type(parsed[3]['rid']), float)
        self.assertIs(type(parsed[4]['n']), float)

        # Normalization converts declared integers to exact Python int and preserves fractional clocks.
        norm = parse_normalized_lines(raw_lines, strict=True)
        self.assertIs(type(norm[1]['rq']), int)
        self.assertEqual(norm[1]['rq'], 7)
        self.assertIs(type(norm[1]['cmd']), int)
        self.assertEqual(norm[1]['cmd'], 5)
        self.assertIs(type(norm[2]['rev']), int)
        self.assertEqual(norm[2]['rev'], 42)
        self.assertIs(type(norm[3]['rid']), int)
        self.assertEqual(norm[3]['rid'], 5)
        self.assertIs(type(norm[4]['n']), int)
        self.assertEqual(norm[4]['n'], 12)
        self.assertEqual(norm[4]['g'], 7260.375)
        self.assertEqual(norm[0]['t'], 1.125)
        self.assertEqual(norm[9]['ot'], 4740.1907527445655)
        for idx in (5, 6, 7, 8):
            self.assertIs(type(norm[idx]['n']), int)
            self.assertEqual(norm[idx]['n'], 12)
        self.assertEqual((norm[9]['did'], norm[9]['rev'], norm[9]['pol']), (9, 50, 42))
        self.assertTrue(all(type(norm[9][k]) is int for k in ('did', 'rev', 'pol')))

        # Feed the raw float rows directly into Sidecar.on_row: capabilities, ballot menu, rules rev 42, and greq rid 5 work!
        bmenu = menus.BallotMenu(F)
        sc = sidecar.Sidecar(F, OneShotProvider(lambda d, e: Edit(OP_NOOP)), Limits(), menu_sources=[bmenu])
        for row in parsed:
            sc.on_row(row, defer_call=True)
        self.assertEqual(sc.book.caps, frozenset(goalspec.REQUEST_KINDS))
        self.assertEqual(sc.book.cmd_caps, frozenset({'pledgeVote', 'commitTrade'}))
        self.assertEqual(sc.builder.rev, 42)
        self.assertEqual(sc.book.by_rid[5].state, 'settled')
        self.assertEqual(sc.book.cmds_by_did[9].state, 'recorded')
        self.assertEqual(len(bmenu.items(7260.375)), 1)
        self.assertEqual(bmenu.items(7260.375)[0].action['council'], 13)

    def test_booleans_fractions_nonfinite_and_out_of_range_are_rejected(self):
        for bad in (True, False, 7.5, -1, float('nan'), float('inf'), float('-inf'), '7'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    normalize_int(bad, lo=0, hi=100, label='test')
        # Strict mode rejects bad fields on rows.
        bad_rows = [
            {'e': 'gcap', 'rq': True, 'g': 1.0},
            {'e': 'gcap', 'rq': 7.5, 'g': 1.0},
            {'e': 'gcap', 'rq': float('nan'), 'g': 1.0},
            {'e': 'gcap', 'rq': -1, 'g': 1.0},
            {'e': 'gack', 'f': F, 'op': 'rules', 'rev': 42.5, 'status': 'accepted', 'g': 2.0},
            {'e': 'greq', 'f': F, 'rid': 0, 'st': 'settled', 'g': 3.0},
            {'e': 'cnest', 'f': F, 'n': False, 'g': 4.0},
            {'e': 'gcmd', 'f': F, 'did': float('inf'), 'st': 'recorded', 'g': 5.0},
            {'e': 'snap', 'f': F, 'g': float('nan')},
            {'e': 'snap', 'f': F, 'g': True},
        ]
        for row in bad_rows:
            with self.subTest(row=row):
                with self.assertRaises(ValueError):
                    normalize_row(row, strict=True)

        # Non-strict live mode strips bad fields, increments norm_errors, and never poisons caps/revs/book.
        sc = sidecar.Sidecar(F, OneShotProvider(lambda d, e: Edit(OP_NOOP)), Limits(), menu_sources=[menus.BallotMenu(F)])
        for row in bad_rows:
            sc.on_row(row, defer_call=True)
        self.assertEqual(sc.stats.norm_errors, len(bad_rows))
        self.assertIsNone(sc.book.caps)
        self.assertEqual(sc.builder.rev, 0)
        self.assertEqual(sc.book.by_rid, {})
        self.assertEqual(sc.book.cmds_by_did, {})

    def test_second_rules_edit_after_raw_log_ack_uses_reconstructed_rev_42(self):
        raw_lines = [
            aimod_line({'e': 'gsess', 'tok': TOK_A, 'g': 0.0}),
            aimod_line({'e': 'bthreat', 'f': 'Atreides', 'eta': 500.0, 'g': 10.0}),
            aimod_line({'e': 'bthreat', 'f': 'Fremen', 'eta': 500.0, 'g': 10.0}),
            aimod_line({'e': 'rpon', 'f': F, 'to': 'Fremen', 'src': 'adv', 'until': None, 'rule': -1, 'g': 15.0}),
            aimod_line({'e': 'gack', 'f': F, 'op': 'rules', 'rev': 42, 'status': 'accepted', 'g': 20.0}),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            prov = OneShotProvider(lambda d, evs: rules_edit(
                [RuleChange(CH_ADD, faction='Atreides', until=5000.0)],
                d['rules']['rev'], evs[0].kind, 'second rules edit'))
            sc = sidecar.Sidecar(F, prov, Limits(wake=0, heartbeat=10),
                                 publish=sidecar.live_publish(work), feed=LiveFeedAdapter(work))
            for row in aireport.parse_lines(raw_lines):
                sc.on_row(row, defer_call=True)
            self.assertEqual(sc.builder.rev, 42)
            # Trigger a live call with a P0 war event.
            for row in aireport.parse_lines([aimod_line({'e': 'dstat', 'f': F, 'to': 'Atreides',
                                                          'st0': 'Peace', 'st1': 'War', 'g': 50.0})]):
                sc.on_row(row)
            self.assertEqual(len(sc.written), 1)
            self.assertEqual(sc.written[0]['baseRevision'], 42)
            self.assertEqual(sc.written[0]['match'], TOK_A)


# ---- 2. Startup catch-up (> 4 MB log), single-pass menu reading, and no unpinned live publishes
class StartupCatchupAndPinningTests(unittest.TestCase):
    def test_finished_log_over_4mb_finds_latest_gsess_with_zero_calls_and_zero_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            log_path = work / 'finished.log'
            old_session = [
                aimod_line({'e': 'gsess', 'tok': 'sess-old', 'g': 0.0}),
                aimod_line({'e': 'gcap', 'rq': 1, 'v': 3, 'g': 0.1}),
                aimod_line({'e': 'rpon', 'f': F, 'to': 'Corrino', 'src': 'adv', 'until': None, 'rule': -1, 'g': 1.0}),
                aimod_line({'e': 'gack', 'f': F, 'op': 'rules', 'rev': 99, 'status': 'accepted', 'g': 2.0}),
            ]
            latest_session = [
                aimod_line({'e': 'gsess', 'tok': TOK_A, 'g': 0.0}),
                aimod_line({'e': 'gcap', 'rq': 7, 'cmd': 1, 'v': 4, 'g': 0.5}),
                aimod_line({'e': 'bthreat', 'f': 'Atreides', 'eta': 400.0, 'g': 5.0}),
                aimod_line({'e': 'rpon', 'f': F, 'to': 'Atreides', 'src': 'adv', 'until': 9000, 'rule': -1, 'g': 10.0}),
                aimod_line({'e': 'gack', 'f': F, 'op': 'rules', 'rev': 42, 'status': 'accepted', 'g': 11.0}),
                aimod_line({'e': 'gack', 'f': F, 'op': 'request', 'rev': 43, 'status': 'accepted', 'g': 20.0}),
                aimod_line({'e': 'greq', 'f': F, 'rid': 5, 'rev': 43, 'st': 'sent', 'why': 'ok', 'late': 0, 'g': 21.0}),
                aimod_line({'e': 'gack', 'f': F, 'op': 'command', 'rev': 44, 'status': 'accepted', 'g': 22.0}),
                aimod_line({'e': 'gcmd', 'f': F, 'did': 3, 'rev': 44, 'pol': 42, 'st': 'recorded', 'late': 0, 'g': 23.0}),
                aimod_line({'e': 'cnest', 'f': F, 'n': 12, 'el': 1, 'hold': 0, 'ch': 'DuneGovernor', 'nx': 800,
                            'inf': 300, 'us': 350, 'rv': 40, 'g': 100.0}),
            ]
            # Write > 4.6 MB of filler after latest_session so a 4 MB tail would completely miss gsess.
            filler_line = '0.00 noise ' + ('x' * 190) + '\n'
            with log_path.open('w', encoding='utf-8') as fh:
                for ln in old_session:
                    fh.write(ln + '\n')
                for ln in latest_session:
                    fh.write(ln + '\n')
                for _ in range(24_000):  # ~4.8 MB
                    fh.write(filler_line)
                fh.write(aimod_line({'e': 'snap', 'f': F, 'g': 150.0, 'sol': 500}) + '\n')
            self.assertGreater(log_path.stat().st_size, 4_500_000)

            # Verify session_rows finds gsess & gcap without 4 MB truncation.
            srows = sidecar.session_rows(log_path)
            self.assertEqual([r['e'] for r in srows], ['gsess', 'gcap'])
            self.assertEqual(srows[0]['tok'], TOK_A)
            self.assertEqual(srows[1]['rq'], 7)

            # Catch-up reconstructs everything from TOK_A (not sess-old) with ZERO provider calls and ZERO file writes.
            provider_called = []
            published = []
            prov = OneShotProvider(lambda d, e: (provider_called.append(1), Edit(OP_NOOP))[1])
            sc = sidecar.Sidecar(F, prov, Limits(wake=0), publish=published.append,
                                 feed=LiveFeedAdapter(work), menu_sources=[menus.BallotMenu(F)])
            sc.catchup_log(log_path)
            self.assertEqual(provider_called, [])
            self.assertEqual(published, [])
            self.assertFalse((work / 'goals.json').exists())
            self.assertFalse((work / 'goals.state.json').exists())
            self.assertEqual(sc.match, TOK_A)
            self.assertEqual(sc.builder.rev, 42)
            self.assertEqual(sc.builder.adv, {'Atreides': 9000.0})
            self.assertEqual(sc.book.caps, frozenset(goalspec.REQUEST_KINDS))
            self.assertEqual(sc.book.cmd_caps, frozenset({'pledgeVote'}))
            self.assertEqual(sc.book.rev_acc, 43)
            self.assertEqual(sc.book.next_rid, 6)
            self.assertIsNotNone(sc.book.flight)
            self.assertEqual((sc.book.flight.rid, sc.book.flight.state), (5, 'sent'))
            self.assertEqual(sc.book.cmd_rev_acc, 44)
            self.assertEqual(sc.book.cmds_by_did[3].state, 'recorded')
            self.assertEqual(len(sc.queue), 0)

    def test_each_menu_source_observes_each_row_exactly_once(self):
        class CountingMenu:
            def __init__(self):
                self.seen = 0

            def observe(self, row):
                self.seen += 1

            def items(self, now):
                return []

        counter = CountingMenu()
        sc = sidecar.Sidecar(F, OneShotProvider(lambda d, e: Edit(OP_NOOP)), Limits(), menu_sources=[counter])
        for g in (1.0, 2.0, 3.0, 4.0, 5.0):
            sc.on_row({'e': 'snap', 'f': F, 'g': g}, defer_call=True)
        self.assertEqual(counter.seen, 5)

    def test_sidecar_never_publishes_unpinned_edits_without_gsess(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            published = []
            prov = OneShotProvider(lambda d, evs: rules_edit(
                [RuleChange(CH_ADD, faction='Atreides', until=5000.0)],
                d['rules']['rev'], evs[0].kind, 'unpinned attempt'))
            sc = sidecar.Sidecar(F, prov, Limits(wake=0), publish=published.append)
            # Feed rows WITHOUT any gsess!
            sc.on_row({'e': 'bthreat', 'f': 'Atreides', 'eta': 500.0, 'g': 5.0}, defer_call=True)
            sc.on_row({'e': 'dstat', 'f': F, 'to': 'Atreides', 'st0': 'Peace', 'st1': 'War', 'g': 10.0})
            self.assertEqual(published, [])
            self.assertEqual(sc.written, [])
            self.assertEqual(sc.guards.rejects.get('no_session'), 1)
            # live_publish also rejects unpinned dicts directly.
            with self.assertRaises(ValueError):
                sidecar.live_publish(work)({'faction': F, 'op': 'clear', 'observedGameS': 10.0})


# ---- 3. Frozen immutable menu actions: delayed candidate shift, changed quantity, withdrawn, non-colliding IDs
class FrozenMenuAndShiftTests(unittest.TestCase):
    def test_delayed_candidate_shift_at_same_slot_is_rejected_with_zero_mutated_publish(self):
        """Reproduces LLM-STEERING.md 'The action can change during a call': slot 100 flips Harkonnen -> Atreides."""
        class MutatingSlotMenu:
            def __init__(self):
                self.choice = F

            def items(self, now):
                act = {'kind': 'allocateBallot', 'council': 12, 'resolution': 'DuneGovernor',
                       'choice': self.choice, 'votes': 200, 'maxInfluence': 150}
                return [MenuItem(100, 'allocateBallot', act, {'choice': self.choice, 'votes': 200}, until=300.0)]

        src = MutatingSlotMenu()
        holder = []

        def drain():
            # During provider latency at g130, slot 100 mutates from Harkonnen to Atreides!
            src.choice = 'Atreides'
            holder[0].on_row({'e': 'snap', 'f': F, 'g': 130.0}, defer_call=True)

        prov = OneShotProvider(lambda d, evs: request_edit(100, d['req']['rev'], evs[0].kind, 'back Harkonnen'))
        published = []
        sc = sidecar.Sidecar(F, prov, Limits(wake=0), publish=published.append, drain=drain, menu_sources=[src])
        holder.append(sc)
        for row in aireport.parse_lines([
            aimod_line({'e': 'gsess', 'tok': TOK_A, 'g': 121.0}),
            aimod_line({'e': 'gcap', 'rq': 7, 'v': 3, 'g': 121.0}),
            aimod_line({'e': 'snap', 'f': F, 'g': 121.0}),
        ]):
            sc.on_row(row)
        self.assertEqual(published, [])
        self.assertEqual(sc.written, [])
        self.assertEqual(sc.guards.rejects.get('changed'), 1)

    def test_changed_quantity_during_drain_is_rejected(self):
        class MutatingQtyMenu:
            def __init__(self):
                self.qty = 80

            def items(self, now):
                act = {'kind': 'proposeTrade', 'to': 'Fremen', 'style': 'Normal',
                       'give': [{'res': 'Spice', 'qty': self.qty}],
                       'ask': [{'res': 'Plascrete', 'qty': 200}],
                       'treaties': [], 'quoteId': 'q100', 'maxAttempts': 1}
                return [MenuItem(1_000_005, 'proposeTrade', act, {'to': 'Fremen', 'qty': self.qty}, until=200.0)]

        src = MutatingQtyMenu()
        holder = []

        def drain():
            src.qty = 120  # price changed while provider was thinking!
            holder[0].on_row({'e': 'snap', 'f': F, 'g': 115.0}, defer_call=True)

        prov = OneShotProvider(lambda d, evs: request_edit(1_000_005, d['req']['rev'], evs[0].kind, 'accept 80'))
        published = []
        sc = sidecar.Sidecar(F, prov, Limits(wake=0), publish=published.append, drain=drain, menu_sources=[src])
        holder.append(sc)
        for row in aireport.parse_lines([
            aimod_line({'e': 'gsess', 'tok': TOK_A, 'g': 100.0}),
            aimod_line({'e': 'gcap', 'rq': 7, 'v': 3, 'g': 100.0}),
            aimod_line({'e': 'snap', 'f': F, 'g': 100.0}),
        ]):
            sc.on_row(row)
        self.assertEqual(published, [])
        self.assertEqual(sc.guards.rejects.get('changed'), 1)

    def test_ballot_menu_stable_ids_survive_new_candidate_and_never_collide_with_quotes(self):
        bmenu = menus.BallotMenu(F)
        qmenu = sidecar.QuoteMenu(F)
        # Emit Harkonnen ballot + a quote at game second 100 (previously collided with ID_BASE=100!).
        lines = [
            aimod_line({'e': 'gsess', 'tok': TOK_A, 'g': 0.0}),
            aimod_line({'e': 'gcap', 'rq': 7, 'v': 3, 'g': 0.0}),
            aimod_line({'e': 'cnest', 'f': F, 'n': 11, 'el': 1, 'hold': 0, 'ch': 'DuneGovernor', 'nx': 800,
                        'inf': 250, 'us': 250, 'rv': 50, 'g': 100.0}),
            aimod_line({'e': 'tquote', 'f': F, 'to': 'Fremen', 'gv': 'Spice', 'gq': 80, 'av': 'Plascrete', 'aq': 200,
                        'qid': 100, 'until': 160.0, 'g': 100.0}),
        ]
        holder = []

        def drain():
            # Adding eligible Atreides during drain must NOT shift Harkonnen's deterministic ID.
            for r in aireport.parse_lines([
                aimod_line({'e': 'cnest', 'f': 'Atreides', 'n': 11, 'el': 1, 'hold': 0, 'ch': 'DuneGovernor',
                            'nx': 750, 'inf': 200, 'us': 200, 'rv': 40, 'g': 115.0}),
            ]):
                holder[0].on_row(r, defer_call=True)

        def pick_harkonnen(d, evs):
            ballot = next(m for m in d['req']['menu'] if m['k'] == 'allocateBallot')
            return request_edit(ballot['id'], d['req']['rev'], evs[0].kind, 'back self')

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            sc = sidecar.Sidecar(F, OneShotProvider(pick_harkonnen), Limits(wake=0),
                                 publish=sidecar.live_publish(work), drain=drain,
                                 feed=LiveFeedAdapter(work), menu_sources=[bmenu, qmenu])
            holder.append(sc)
            for row in aireport.parse_lines(lines):
                sc.on_row(row)
            # Ballot and quote IDs are distinct and non-colliding.
            b_ids = {m.id for m in bmenu.items(115.0)}
            q_ids = {m.id for m in qmenu.items(115.0)}
            self.assertEqual(len(b_ids), 2)
            self.assertEqual(len(q_ids), 1)
            self.assertFalse(b_ids & q_ids)
            # Published action is strictly the frozen Harkonnen ballot, NEVER Atreides.
            self.assertEqual(len(sc.written), 1)
            self.assertEqual(sc.written[0]['action']['choice'], F)
            self.assertEqual(sc.written[0]['action']['votes'], 200)


# ---- 4. Quote 60 s deadline capping & queued promotion rechecks
class DeadlineAndPromotionTests(unittest.TestCase):
    def test_quote_60s_deadline_caps_expiry_below_300s_and_expired_queued_work_is_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            raw_quote = aimod_line({'e': 'tquote', 'f': F, 'to': 'Fremen', 'gv': 'Spice', 'gq': 80,
                                    'av': 'Plascrete', 'aq': 200, 'qid': 100, 'until': 160.0, 'g': 100.0})
            qitem = quote_item(aireport.parse_lines([raw_quote])[0], None, F)
            self.assertIsNotNone(qitem)
            self.assertEqual(qitem.until, 160.0)

            book = RequestBook(F, Limits(req_ttl=300.0))
            book.match, book.caps = TOK_A, frozenset({'proposeTrade'})
            req = book.new(qitem, observed=100.0, g=100.0)
            # 60 s quote deadline caps the 300 s default TTL!
            self.assertEqual(req.expires, 160.0)

            # Publish a first request in flight, then queue the 60 s quote request behind it.
            goalfeed.adopt_session(F, TOK_A, work)
            first = goalfeed.publish(goalfeed.request_update(F, {'kind': 'probe'}, 0, 100.0, 400.0, TOK_A), work)
            queued = goalfeed.publish(goalfeed.request_update(F, qitem.action, 0, 100.0, req.expires, TOK_A), work)
            self.assertEqual(queued['queued'], 1)
            goalfeed.ack_request(F, first['revision'], 'accepted', work, now=110.0, match=TOK_A)
            # First finishes at now=165 (past the 160 quote deadline): queued quote MUST be dropped on promotion!
            sent, dropped = goalfeed.finish_request(F, first['requestId'], work, now=165.0, match=TOK_A)
            self.assertIsNone(sent)
            self.assertEqual(dropped, [queued['requestId']])

    def test_queued_work_is_not_silently_rebased_over_changed_policy_or_conversation(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            goalfeed.adopt_session(F, TOK_A, work)
            first = goalfeed.publish(goalfeed.request_update(F, {'kind': 'probe'}, 0, 100.0, 400.0, TOK_A), work)
            q_pol = {**goalfeed.request_update(F, {'kind': 'probe'}, 0, 100.0, 350.0, TOK_A), '_policy_rev': 1}
            q_conv = {**goalfeed.request_update(F, {'kind': 'probe'}, 0, 100.0, 350.0, TOK_A), '_conv_rev': 2}
            r2 = goalfeed.publish(q_pol, work)
            r3 = goalfeed.publish(q_conv, work)
            goalfeed.ack_request(F, first['revision'], 'accepted', work, now=110.0, match=TOK_A)
            # Policy moved to rev 2 and conversation moved to rev 3: both queued items must drop, not rebase!
            sent, dropped = goalfeed.finish_request(F, first['requestId'], work, now=120.0, match=TOK_A,
                                                    policy_rev=2, conv_rev=3)
            self.assertIsNone(sent)
            self.assertEqual(dropped, [r2['requestId'], r3['requestId']])


# ---- 5. Explicit session adoption, baseRevision reset, stale writer rejection, ack token check
class SessionAdoptionAndStaleWriterTests(unittest.TestCase):
    def test_session_switch_resets_base_revision_preserves_ids_and_rejects_stale_writer_without_touching_disk(self):
        """Reproduces LLM-STEERING.md 'A new game can inherit an impossible revision'."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            feed = LiveFeedAdapter(work)
            # Session A: admit and finish probe rev 1 -> acc becomes 1, last_rid becomes 1.
            self.assertTrue(goalfeed.adopt_session(F, TOK_A, work))
            u_a = goalfeed.publish(goalfeed.request_update(F, {'kind': 'probe'}, 0, 100.0, 300.0, TOK_A), work)
            goalfeed.ack_request(F, u_a['revision'], 'accepted', work, now=105.0, match=TOK_A)
            goalfeed.finish_request(F, u_a['requestId'], work, now=110.0, match=TOK_A)
            self.assertEqual(goalfeed.request_state(F, work)['acc'], 1)
            self.assertEqual(goalfeed.request_state(F, work)['last_rid'], 1)

            # Explicit switch to Session B: baseRevision resets to 0, monotonic requestId stays at 1 (next = 2).
            self.assertTrue(goalfeed.adopt_session(F, TOK_B, work))
            st_b = goalfeed.request_state(F, work)
            self.assertEqual(st_b['match'], TOK_B)
            self.assertEqual(st_b['acc'], 0)
            self.assertEqual(st_b['last_rid'], 1)
            self.assertEqual(goalfeed.slot_revisions(F, work), {'goal': 0, 'rules': 0, 'request': 0, 'command': 0})

            # Publish a valid request in Session B (baseRevision=0, requestId=2).
            u_b = goalfeed.publish(goalfeed.request_update(F, {'kind': 'probe'}, 0, 50.0, 250.0, TOK_B), work)
            self.assertEqual((u_b['baseRevision'], u_b['requestId'], u_b['match']), (0, 2, TOK_B))

            # Snapshot on-disk files; stale Session A writer MUST fail under lock without touching B's queue or disk!
            goals_before = (work / 'goals.json').read_bytes()
            state_before = (work / 'goals.state.json').read_bytes()
            for stale_update in (
                goalfeed.request_update(F, {'kind': 'probe'}, 0, 120.0, 300.0, TOK_A),
                goalfeed.set_update(F, 1304, match=TOK_A),
                goalfeed.rules_update(F, [], 0, 120.0, match=TOK_A),
                goalfeed.command_update(F, {'kind': 'keepPeace', 'peer': 'Atreides', 'until': 500.0},
                                        0, 120.0, 300.0, TOK_A),
            ):
                with self.subTest(op=stale_update['op']):
                    with self.assertRaises(goalfeed.StaleSessionError):
                        goalfeed.publish(stale_update, work)
            self.assertEqual((work / 'goals.json').read_bytes(), goals_before)
            self.assertEqual((work / 'goals.state.json').read_bytes(), state_before)

            # Stale Session A ack/finish calls must also be ignored without touching B's in-flight request!
            self.assertEqual(goalfeed.ack_request(F, u_b['revision'], 'rejected', work, now=60.0, match=TOK_A), (None, []))
            self.assertEqual(goalfeed.finish_request(F, u_b['requestId'], work, now=60.0, match=TOK_A), (None, []))
            self.assertEqual(goalfeed.request_state(F, work)['flight']['rid'], 2)

            # Sidecar switching A -> B via raw gsess lines also resets baseRevision to 0.
            sc = sidecar.Sidecar(F, OneShotProvider(lambda d, e: Edit(OP_NOOP)), Limits(),
                                 publish=sidecar.live_publish(work), feed=feed)
            for row in aireport.parse_lines([aimod_line({'e': 'gsess', 'tok': TOK_B, 'g': 55.0})]):
                sc.on_row(row, defer_call=True)
            self.assertEqual(sc.book.rev_acc, 0)
            self.assertEqual(sc.book.next_rid, 3)
            # Stale gack/greq/gcmd rows tagged with TOK_A are ignored while active match is TOK_B.
            sc.on_row({'e': 'gack', 'f': F, 'op': 'request', 'rev': 99, 'status': 'accepted', 'match': TOK_A, 'g': 60.0},
                      defer_call=True)
            sc.on_row({'e': 'greq', 'f': F, 'rid': 2, 'rev': u_b['revision'], 'st': 'settled', 'match': TOK_A, 'g': 61.0},
                      defer_call=True)
            self.assertEqual(sc.book.rev_acc, 0)
            self.assertEqual(sc.book.flight.rid, 2)


# ---- 6. Transport budget (MAX_FILE_BYTES = 4096) across 4 factions
class TransportBudgetTests(unittest.TestCase):
    def test_four_faction_file_over_4096_bytes_returns_capacity_error_and_preserves_disk_verbatim(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            factions = ('Atreides', 'Harkonnen', 'Fremen', 'Corrino')
            # Populate all 4 factions with goal + rules + two-resource trade request (real 4-faction load < 4096 B).
            for i, fac in enumerate(factions):
                goalfeed.adopt_session(fac, TOK_A, work)
                goalfeed.publish(goalfeed.set_update(fac, 1000 + i, match=TOK_A), work)
                other = factions[(i + 1) % len(factions)]
                goalfeed.publish(goalfeed.rules_update(
                    fac, [{'kind': 'forbidDeclaration', 'faction': other, 'untilGameS': 9000}], 0, 100.0, match=TOK_A), work)
                trade = {'kind': 'proposeTrade', 'to': other, 'style': 'Normal',
                         'give': [{'res': 'Spice', 'qty': 80}, {'res': 'Solari', 'qty': 200}],
                         'ask': [{'res': 'Plascrete', 'qty': 250}], 'treaties': [], 'quoteId': f'q{i}', 'maxAttempts': 1}
                goalfeed.publish(goalfeed.request_update(fac, trade, 0, 100.0, 260.0, TOK_A), work)

            goals_path, state_path = work / 'goals.json', work / 'goals.state.json'
            self.assertLessEqual(len(goals_path.read_bytes()), goalspec.MAX_FILE_BYTES)
            goals_before = goals_path.read_bytes()
            state_before = state_path.read_bytes()

            # Now attempt a v4 command whose payload pushes the 4-faction goals.json past 4096 bytes.
            big_trade = {'kind': 'quoteTrade', 'peer': 'Atreides', 'direction': 'send',
                         'give': [{'res': f'SpiceLot{j}', 'qty': 10 + j} for j in range(40)],
                         'ask': [{'res': 'Plascrete', 'qty': 100}]}
            with self.assertRaises(goalfeed.CapacityError):
                goalfeed.publish(goalfeed.command_update(F, big_trade, 0, 105.0, 260.0, TOK_A), work)
            # Both files are preserved byte-for-byte!
            self.assertEqual(goals_path.read_bytes(), goals_before)
            self.assertEqual(state_path.read_bytes(), state_before)

            # Sidecar handling of CapacityError records visible error and rolls back in-memory state.
            class OversizedMenu:
                def items(self, now):
                    act = {'kind': 'proposeTrade', 'to': 'Atreides', 'style': 'Normal',
                           'give': [{'res': f'SpiceLot{j}', 'qty': 10 + j} for j in range(40)],
                           'ask': [{'res': 'Plascrete', 'qty': 100}], 'treaties': [], 'quoteId': 'qbig', 'maxAttempts': 1}
                    return [MenuItem(2_000_001, 'proposeTrade', act, {'to': 'Atreides'}, until=300.0)]

            # Finish Harkonnen's existing request so the sidecar attempts to publish directly into the tight 4-faction file.
            goalfeed.finish_request(F, goalfeed.request_state(F, work)['flight']['rid'], work, now=110.0, match=TOK_A)
            goals_before_sc = goals_path.read_bytes()
            state_before_sc = state_path.read_bytes()
            prov = OneShotProvider(lambda d, evs: request_edit(2_000_001, d['req']['rev'], evs[0].kind, 'too big'))
            sc = sidecar.Sidecar(F, prov, Limits(wake=0), publish=sidecar.live_publish(work),
                                 feed=LiveFeedAdapter(work), menu_sources=[OversizedMenu()])
            for row in aireport.parse_lines([
                aimod_line({'e': 'gsess', 'tok': TOK_A, 'g': 111.0}),
                aimod_line({'e': 'gcap', 'rq': 7, 'v': 3, 'g': 111.0}),
                aimod_line({'e': 'snap', 'f': F, 'g': 112.0}),
            ]):
                sc.on_row(row)
            self.assertEqual(sc.stats.capacity_errors, 1)
            self.assertIn('4096', sc.last_error)
            self.assertEqual(sc.ledger.entries[-1].reason, 'capacity')
            self.assertEqual(sc.written, [])
            self.assertEqual(sc.book.by_rid, {})
            self.assertEqual(goals_path.read_bytes(), goals_before_sc)
            self.assertEqual(state_path.read_bytes(), state_before_sc)


# ---- 7. Separate conversation_rev and pre-take cancellation requiring game acknowledgment
class ConversationRevAndCancellationTests(unittest.TestCase):
    def test_conversation_rev_bump_during_call_rejects_obsolete_draft(self):
        holder = []

        def drain():
            # Player sent a correction while the model was thinking.
            holder[0].bump_conversation_rev('player changed 80 to 60')
            holder[0].on_row({'e': 'snap', 'f': F, 'g': 110.0}, defer_call=True)

        prov = OneShotProvider(lambda d, evs: request_edit(1, d['req']['rev'], evs[0].kind, 'old draft'))
        published = []
        sc = sidecar.Sidecar(F, prov, Limits(wake=0), publish=published.append, drain=drain,
                             menu_sources=[sidecar.ProbeMenu()])
        holder.append(sc)
        for row in aireport.parse_lines([
            aimod_line({'e': 'gsess', 'tok': TOK_A, 'g': 100.0}),
            aimod_line({'e': 'gcap', 'rq': 7, 'v': 3, 'g': 100.0}),
            aimod_line({'e': 'snap', 'f': F, 'g': 100.0}),
        ]):
            sc.on_row(row)
        self.assertEqual(published, [])
        self.assertEqual(sc.guards.rejects.get('conversation'), 1)

    def test_pre_take_cancellation_requires_game_ack_and_cannot_undo_post_take_execution(self):
        book = RequestBook(F, Limits())
        book.match, book.caps = TOK_A, frozenset({'probe'})
        item = MenuItem(1, 'probe', {'kind': 'probe'}, {'what': 'probe'})

        # Case A: Pre-take cancellation enters cancel_pending; only becomes cancelled on game ack.
        req1 = book.new(item, 100.0, 100.0)
        book.written(req1, {'revision': 1, 'observedGameS': 100.0, 'expiresGameS': 400.0}, 100.0)
        book.observe({'e': 'gack', 'f': F, 'op': 'request', 'rev': 1, 'status': 'accepted', 'g': 101.0}, 101.0)
        self.assertEqual(book.request_cancel(req1.rid, 102.0), 'cancel_pending')
        self.assertTrue(req1.cancel_pending)
        self.assertFalse(req1.ended)
        self.assertEqual(req1.state, 'admitted')
        # Game acknowledges cancellation -> now it is cancelled!
        book.observe({'e': 'greq', 'f': F, 'rid': req1.rid, 'rev': 1, 'st': 'cancelled', 'why': 'cancelled', 'g': 103.0}, 103.0)
        self.assertEqual(req1.state, 'cancelled')
        self.assertTrue(req1.ended)
        self.assertFalse(req1.cancel_pending)

        # Case B: Game already took & settled it despite cancel_pending -> actual engine outcome wins!
        req2 = book.new(item, 110.0, 110.0)
        book.written(req2, {'revision': 2, 'observedGameS': 110.0, 'expiresGameS': 410.0}, 110.0)
        self.assertEqual(book.request_cancel(req2.rid, 111.0), 'cancel_pending')
        book.observe({'e': 'greq', 'f': F, 'rid': req2.rid, 'rev': 2, 'st': 'attempt', 'g': 112.0}, 112.0)
        self.assertEqual(book.request_cancel(req2.rid, 113.0), 'already_taken')
        book.observe({'e': 'greq', 'f': F, 'rid': req2.rid, 'rev': 2, 'st': 'settled', 'g': 114.0}, 114.0)
        self.assertEqual(req2.state, 'settled')
        self.assertFalse(req2.cancel_pending)


# ---- 8. v4 command envelope & pledgeVote + all COMMAND_KINDS validation
class V4CommandContractTests(unittest.TestCase):
    def test_v4_constants_and_slot_wiring(self):
        self.assertEqual(goalspec.COMMAND_VERSION, 4)
        self.assertEqual(goalspec.ACCEPTED_VERSIONS, (1, 2, 3, 4))
        self.assertEqual(goalspec.OPS, ('set', 'clear', 'rules', 'request', 'command'))
        self.assertEqual(goalspec.SLOT_OF_OP['command'], 'command')
        self.assertEqual(goalspec.VERSION_OF_OP['command'], 4)
        for key in ('decisionId', 'policyRev', 'expectedRev'):
            self.assertIn(key, goalspec.UPDATE)
        self.assertEqual(goalspec.COMMAND_KINDS,
                         ('pledgeVote', 'quoteTrade', 'commitTrade', 'seekTruce', 'keepPeace', 'reviseDecision'))
        self.assertEqual(goalspec.COMMAND_CAP_BITS,
                         {'pledgeVote': 1, 'quoteTrade': 2, 'commitTrade': 4, 'seekTruce': 8, 'keepPeace': 16,
                          'reviseDecision': 32})

    def test_pledge_vote_valid_and_invalid_shapes(self):
        valid = [
            {'kind': 'pledgeVote', 'council': 12, 'resolution': 'DuneGovernor', 'choice': {'faction': 'Atreides'},
             'votes': 40, 'maxInfluence': 100},
            {'kind': 'pledgeVote', 'council': 1, 'resolution': 'SpiceTaxCut', 'choice': {'support': True},
             'votes': 20, 'maxInfluence': 50},
            {'kind': 'pledgeVote', 'council': 3, 'resolution': 'SpiceTaxCut', 'choice': {'support': False},
             'votes': 10, 'maxInfluence': 0},
            {'kind': 'pledgeVote', 'council': 5, 'resolution': 'DuneGovernor', 'choice': {'abstain': True},
             'votes': 0, 'maxInfluence': 0},
        ]
        for act in valid:
            with self.subTest(valid=act):
                goalspec.check_command_action(act)
                goalspec.check_action(act)

        base = valid[0]
        invalid = [
            {**base, 'choice': {}},
            {**base, 'choice': {'faction': 'Atreides', 'support': True}},
            {**base, 'choice': {'unknown': 'Atreides'}},
            {**base, 'choice': {'faction': ''}},
            {**base, 'choice': {'faction': 'Atreides'}, 'votes': 0},
            {**base, 'choice': {'faction': 'Atreides'}, 'votes': 15},
            {**base, 'choice': {'faction': 'Atreides'}, 'votes': -10},
            {**base, 'choice': {'support': 1}},
            {**base, 'choice': {'support': 'yes'}},
            {**base, 'choice': {'support': True}, 'votes': 0},
            {**base, 'choice': {'support': False}, 'votes': 25},
            {**base, 'choice': {'abstain': False}, 'votes': 0},
            {**base, 'choice': {'abstain': 1}, 'votes': 0},
            {**base, 'choice': {'abstain': True}, 'votes': 10},
            {**base, 'council': 0},
            {**base, 'council': True},
            {**base, 'votes': True},
            {**base, 'maxInfluence': False},
            {**base, 'maxInfluence': -1},
            {**base, 'resolution': ''},
            {**base, 'extra': 1},
            {k: v for k, v in base.items() if k != 'maxInfluence'},
        ]
        for act in invalid:
            with self.subTest(invalid=act):
                with self.assertRaises(ValueError):
                    goalspec.check_command_action(act)

    def test_other_v4_command_kinds_and_publisher_slot_coexistence(self):
        good_actions = [
            {'kind': 'quoteTrade', 'peer': 'Fremen', 'give': [{'res': 'Spice', 'qty': 80}],
             'ask': [{'res': 'Plascrete', 'qty': 200}], 'direction': 'send'},
            {'kind': 'commitTrade', 'quoteId': 'q12'},
            {'kind': 'seekTruce', 'peer': 'Fremen', 'by': 500.0, 'keepUntil': 1200.0, 'maxInfluence': 50},
            {'kind': 'keepPeace', 'peer': 'Fremen', 'until': 1200.0},
            {'kind': 'reviseDecision', 'id': 1, 'expectedRevision': 2, 'replacement': None},
            {'kind': 'reviseDecision', 'id': 1, 'expectedRevision': 2,
             'replacement': {'kind': 'keepPeace', 'peer': 'Fremen', 'until': 1500.0}},
        ]
        for act in good_actions:
            with self.subTest(kind=act['kind']):
                goalspec.check_command_action(act)

        bad_actions = [
            {'kind': 'quoteTrade', 'peer': 'Fremen', 'give': [], 'ask': [], 'direction': 'send'},
            {'kind': 'quoteTrade', 'peer': 'Fremen', 'give': [{'res': 'Spice', 'qty': True}],
             'ask': [{'res': 'Plascrete', 'qty': 10}], 'direction': 'send'},
            {'kind': 'quoteTrade', 'peer': 'Fremen', 'give': [{'res': 'Spice', 'qty': 10}],
             'ask': [], 'direction': 'bogus'},
            {'kind': 'commitTrade', 'quoteId': ''},
            {'kind': 'seekTruce', 'peer': 'Fremen', 'by': 600.0, 'keepUntil': 500.0, 'maxInfluence': 10},
            {'kind': 'keepPeace', 'peer': 'Fremen', 'until': 0},
            {'kind': 'reviseDecision', 'id': 0, 'expectedRevision': 0, 'replacement': None},
            {'kind': 'reviseDecision', 'id': 1, 'expectedRevision': 0,
             'replacement': {'kind': 'reviseDecision', 'id': 2, 'expectedRevision': 0, 'replacement': None}},
        ]
        for act in bad_actions:
            with self.subTest(bad=act):
                with self.assertRaises(ValueError):
                    goalspec.check_command_action(act)

        # Publish v4 command alongside v2 goal, v2 rules, and v3 request in the same goals.json file.
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            goalfeed.adopt_session(F, TOK_A, work)
            goalfeed.publish(goalfeed.set_update(F, 1304, match=TOK_A), work)
            goalfeed.publish(goalfeed.rules_update(F, [], 0, 100.0, match=TOK_A), work)
            goalfeed.publish(goalfeed.request_update(F, {'kind': 'probe'}, 0, 100.0, 300.0, TOK_A), work)
            pledge = {'kind': 'pledgeVote', 'council': 12, 'resolution': 'DuneGovernor',
                      'choice': {'faction': 'Atreides'}, 'votes': 40, 'maxInfluence': 100}
            cmd_u = goalfeed.command_update(F, pledge, base_revision=0, observed=100.0, expires=300.0,
                                            match=TOK_A, decision_id=1, policy_rev=2, expected_rev=3)
            stamped = goalfeed.publish(cmd_u, work)
            self.assertEqual(stamped['v'], 4)
            self.assertEqual(stamped['op'], 'command')
            self.assertEqual((stamped['decisionId'], stamped['policyRev'], stamped['expectedRev']), (1, 2, 3))
            self.assertLessEqual(set(stamped), set(goalspec.UPDATE))
            updates = json.loads((work / 'goals.json').read_text(encoding='utf-8'))['updates']
            self.assertEqual(sorted(u['op'] for u in updates), ['command', 'request', 'rules', 'set'])

            # Duplicate decisionId with identical terms returns existing status; different terms raises ValueError.
            dup = goalfeed.publish(cmd_u, work)
            self.assertTrue(dup['duplicate'])
            diff_pledge = {**pledge, 'votes': 60}
            with self.assertRaises(ValueError):
                goalfeed.publish(goalfeed.command_update(F, diff_pledge, 0, 100.0, 300.0, TOK_A, decision_id=1), work)

            # Admission releases the v4 command slot immediately once game takes responsibility.
            goalfeed.ack_command(F, stamped['revision'], 'accepted', work, now=105.0, match=TOK_A)
            self.assertIsNone(goalfeed.command_state(F, work)['flight'])
            self.assertEqual(goalfeed.command_state(F, work)['acc'], stamped['revision'])
            updates_after = json.loads((work / 'goals.json').read_text(encoding='utf-8'))['updates']
            self.assertEqual(sorted(u['op'] for u in updates_after), ['request', 'rules', 'set'])


if __name__ == '__main__':
    unittest.main()
