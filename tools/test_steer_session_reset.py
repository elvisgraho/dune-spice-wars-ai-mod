"""Tests for full match-state reset on gsess token change, RequestBook ID coordination,
and publisher replay parity (fake / none / failing).

Covers the independent steering fix in docs/REFACTOR-PLAN.md:
- Single match initializer used by both construction and token replacement.
- Changed gsess token processed before monotonic clock update.
- Full clearing of stock, tax boundary, pause state, council cursor, revisions, quotes,
  reservations, decisions, and observations while keeping host config intact.
- Preservation of first binding on a preconfigured interface and repeated identical tokens.
- Monotonic decisionId coordination with RequestBook / Sidecar across sessions.
- Replay parity across fake, absent (None), and failing publishers.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import goalfeed
import goalspec
from steer import providers, sidecar
from steer.dialogue import DialogueCoordinator
from steer.interface import FactionInterface, HostPermissions
from steer.model import Edit, Limits, OP_NOOP


class _LiveFeedAdapter:
    def __init__(self, work: Path):
        self.work = work

    def adopt_session(self, faction, match):
        return goalfeed.adopt_session(faction, match, self.work)

    def new_session(self, faction, match):
        return goalfeed.new_session(faction, match, self.work)

    def request_state(self, faction):
        return goalfeed.request_state(faction, self.work)

    def command_state(self, faction):
        return goalfeed.command_state(faction, self.work)

    def ack_request(self, faction, rev, status, *, now=None, match=None):
        return goalfeed.ack_request(faction, rev, status, self.work, now=now, match=match)

    def finish_request(self, faction, rid, *, now=None, match=None, can_promote=None):
        return goalfeed.finish_request(faction, rid, self.work, now=now, match=match, can_promote=can_promote)

    def ack_command(self, faction, rev, status, *, now=None, match=None):
        return goalfeed.ack_command(faction, rev, status, self.work, now=now, match=match)

    def finish_command(self, faction, did, *, now=None, match=None, status='settled', can_promote=None):
        return goalfeed.finish_command(
            faction, did, self.work, now=now, match=match, status=status, can_promote=can_promote
        )


class _NoopProvider:
    name = 'noop'
    makes_calls = False

    def decide(self, digest, events):
        return Edit(OP_NOOP, why='noop')


class SessionResetThroughCoordinatorTests(unittest.TestCase):
    def test_refactor_plan_stale_session_repro_through_coordinator(self):
        """Replays gsess A -> snap g=5000 (150 Spice) -> gsess B g=2 through DialogueCoordinator.on_game_row."""
        published: list[dict] = []

        def fake_publish(update: dict) -> dict:
            published.append(dict(update))
            return {**update, 'revision': len(published)}

        perms = HostPermissions(delegated=True, policy_rev=3)
        sc = sidecar.Sidecar('Harkonnen', _NoopProvider(), Limits())
        iface = FactionInterface('Harkonnen', permissions=perms, publish=fake_publish, sidecar=sc)
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), sidecar=sc)

        # Session A: g=0, then rich Harkonnen state at g=5000.
        coord.on_game_row({'e': 'gsess', 'tok': 'A', 'g': 0.0})
        coord.on_game_row({
            'e': 'snap', 'f': 'Harkonnen', 'g': 5000.0,
            'spi': 150, 'sol': 800, 'inf': 90, 'tax_g': 5200.0,
        })
        coord.on_game_row({'e': 'gack', 'f': 'Harkonnen', 'op': 'command', 'rev': 7, 'status': 'accepted', 'g': 5000.0})
        coord.on_game_row({'e': 'cnest', 'f': 'Harkonnen', 'n': 3, 'ch': 'LandsraadJudge', 'us': 120, 'inf': 90, 'g': 5000.0})
        coord.on_game_row({'e': 'pdec', 'f': 'Atreides', 'to': 'Harkonnen', 'act': 'war', 'g': 5000.0})
        coord.on_game_row({'e': 'dstat', 'f': 'Atreides', 'to': 'Harkonnen', 'st0': 'Peace', 'st1': 'War', 'g': 5000.0})

        quote_a = iface.quoteTrade('Atreides', [{'res': 'Spice', 'qty': 20}], [{'res': 'Plascrete', 'qty': 40}])
        self.assertTrue(quote_a['ok'])
        commit_a = iface.commitTrade(quoteId=quote_a['quoteId'], audience='Atreides')
        self.assertTrue(commit_a['ok'])
        did_a = commit_a['decisionId']
        self.assertEqual(did_a, 1)
        self.assertEqual(published[-1]['match'], 'A')
        self.assertEqual(published[-1]['observedGameS'], 5000.0)
        self.assertEqual(published[-1]['expiresGameS'], 5180.0)
        self.assertEqual(published[-1]['baseRevision'], 7)

        # Populate coordinator chat/queue/limiter/pause state in Session A too.
        coord.commitment_limiter.record(5000.0)
        coord.handle_message(coord.make_message('Atreides', 'Hello Harkonnen'))
        coord.route(coord.make_message('Fremen', 'Pending message before switch'))
        iface.paused = True

        # Switch to Session B at game second 2.
        coord.on_game_row({'e': 'gsess', 'tok': 'B', 'g': 2.0})

        # Persistent host config and references remain intact.
        self.assertEqual(iface.faction, 'Harkonnen')
        self.assertIs(iface.permissions, perms)
        self.assertIs(iface.publish, fake_publish)
        self.assertIs(iface.sidecar, sc)

        # All match-scoped state is cleared together and clock is on B's g=2 (NOT 5000).
        self.assertEqual(iface.match, 'B')
        self.assertEqual(iface.now, 2.0)
        self.assertEqual(iface.stocks, {})
        self.assertIsNone(iface.tax_next_g)
        self.assertFalse(iface.paused)
        self.assertEqual(iface.latest_council_num, 0)
        self.assertEqual(iface.councils, {})
        self.assertEqual(iface.pairs, {})
        self.assertEqual(iface._cmd_rev_acc, 0)
        self.assertEqual(iface.quotes, {})
        self.assertEqual(iface.decisions, {})
        self.assertEqual(iface.budget.claims, {})
        self.assertEqual(iface.budget.debits, [])
        self.assertEqual(iface._last_war_initiator, {})

        # Coordinator transient match state cleared too.
        self.assertEqual(coord.memory.transcripts, {})
        self.assertEqual(coord.memory.pairs, {})
        self.assertEqual(coord.memory.council_votes, {})
        self.assertEqual(coord.queue.total_queued(), 0)
        self.assertEqual(coord.conditional_trades, [])
        self.assertEqual(coord.pending_notifications, {})
        self.assertEqual(coord.thread_revs, {})
        self.assertEqual(len(coord.commitment_limiter.timestamps), 0)

        # Without a fresh snapshot in B, Session A's 150 Spice MUST be unavailable.
        q_no_snap = iface.quoteTrade('Atreides', [{'res': 'Spice', 'qty': 20}], [{'res': 'Plascrete', 'qty': 40}])
        self.assertFalse(q_no_snap['ok'])
        self.assertEqual(q_no_snap['blocker'], 'insufficient_funds')
        c_no_snap = iface.commitTrade(
            peer='Atreides', give=[{'res': 'Spice', 'qty': 20}], ask=[{'res': 'Plascrete', 'qty': 40}],
        )
        self.assertFalse(c_no_snap['ok'])
        self.assertEqual(c_no_snap['blocker'], 'insufficient_funds')
        c_old_quote = iface.commitTrade(quoteId=quote_a['quoteId'])
        self.assertFalse(c_old_quote['ok'])
        self.assertEqual(c_old_quote['blocker'], 'unknown_quote')
        self.assertEqual(len(published), 1)  # nothing published in B yet

        # Fresh snapshot in B at g=2 restores live Spice; published B envelope uses B's clock, token, revision.
        coord.on_game_row({'e': 'snap', 'f': 'Harkonnen', 'g': 2.0, 'spi': 150})
        quote_b = iface.quoteTrade('Atreides', [{'res': 'Spice', 'qty': 20}], [{'res': 'Plascrete', 'qty': 40}])
        self.assertTrue(quote_b['ok'])
        self.assertEqual(quote_b['createdG'], 2.0)
        self.assertEqual(quote_b['validUntil'], 62.0)
        self.assertEqual(quote_b['pairRev'], 0)

        commit_b = iface.commitTrade(quoteId=quote_b['quoteId'], audience='Atreides')
        self.assertTrue(commit_b['ok'])
        did_b = commit_b['decisionId']
        self.assertGreater(did_b, did_a)  # monotonic IDs never collide with A
        self.assertEqual(len(published), 2)
        env_b = published[-1]
        self.assertEqual(env_b['match'], 'B')
        self.assertEqual(env_b['baseRevision'], 0)
        self.assertEqual(env_b['expectedRev'], 0)
        self.assertEqual(env_b['observedGameS'], 2.0)
        self.assertEqual(env_b['expiresGameS'], 182.0)
        self.assertLessEqual(env_b['expiresGameS'] - 2.0, goalspec.REQUEST_MAX_S)
        self.assertEqual(env_b['decisionId'], did_b)

        # Late Session A results MUST NOT settle B's commitment or corrupt B's clock/revisions/stocks.
        coord.on_game_row({'e': 'gcmd', 'g': 3.0, 'f': 'Harkonnen', 'did': did_a, 'st': 'verified'})
        coord.on_game_row({'e': 'dans', 'g': 3.5, 'f': 'Harkonnen', 'to': 'Atreides', 'did': did_a, 'acc': 1})
        coord.on_game_row({'e': 'gcmd', 'g': 5005.0, 'f': 'Harkonnen', 'did': did_b, 'st': 'verified', 'match': 'A'})
        coord.on_game_row({'e': 'dans', 'g': 5006.0, 'f': 'Harkonnen', 'to': 'Atreides', 'did': did_b, 'acc': 1, 'match': 'A'})
        coord.on_game_row({'e': 'gack', 'g': 5007.0, 'f': 'Harkonnen', 'op': 'command', 'rev': 9, 'status': 'accepted', 'match': 'A'})
        coord.on_game_row({'e': 'snap', 'g': 5008.0, 'f': 'Harkonnen', 'spi': 999, 'match': 'A'})

        self.assertEqual(iface.getResult(did_b)['stage'], 'recorded')
        self.assertEqual(iface.budget.active_claimed('Spice'), 20)
        self.assertEqual(iface.budget.debits, [])
        self.assertEqual(iface.now, 3.5)
        self.assertEqual(iface._cmd_rev_acc, 0)
        self.assertEqual(iface.stocks['Spice'], 150)

        # Repeated identical gsess B tokens MUST leave active commitments, reservations, and memory intact.
        coord.handle_message(coord.make_message('Atreides', 'Checking on our B deal'))
        coord.on_game_row({'e': 'gsess', 'tok': 'B', 'g': 10.0})
        self.assertEqual(iface.match, 'B')
        self.assertEqual(iface.now, 10.0)
        self.assertIn(did_b, iface.decisions)
        self.assertEqual(iface.getResult(did_b)['stage'], 'recorded')
        self.assertEqual(iface.budget.active_claimed('Spice'), 20)
        self.assertEqual(iface.stocks['Spice'], 150)
        self.assertEqual(len(iface.readCommitments(audience='Atreides')['commitments']), 1)
        self.assertTrue(len(coord.memory.transcript_for('Atreides')) > 0)

    def test_first_binding_of_preconfigured_interface_and_repeated_token_preserved(self):
        """Preconfigured match=None interface preserves initial stocks/pairs/tax on first gsess binding."""
        iface = FactionInterface(
            'Harkonnen',
            initial_stocks={'Spice': 150, 'Influence': 60},
            initial_pairs={'Atreides': 'War'},
            tax_next_g=600.0,
        )
        # First binding: match None -> 'A' MUST NOT wipe preconfigured state.
        iface.observe({'e': 'gsess', 'tok': 'A', 'g': 5.0})
        self.assertEqual(iface.match, 'A')
        self.assertEqual(iface.now, 5.0)
        self.assertEqual(iface.stocks['Spice'], 150)
        self.assertEqual(iface.stocks['Influence'], 60)
        self.assertEqual(iface.readPair('Atreides')['status'], 'War')
        self.assertEqual(iface.tax_next_g, 600.0)

        # Active commitment survives repeated identical gsess A token.
        c = iface.commitTrade(
            peer='Atreides', give=[{'res': 'Spice', 'qty': 25}], ask=[{'res': 'Plascrete', 'qty': 50}],
            audience='Atreides',
        )
        self.assertTrue(c['ok'])
        iface.observe({'e': 'gsess', 'tok': 'A', 'g': 12.0})
        self.assertEqual(iface.now, 12.0)
        self.assertEqual(iface.getResult(c['decisionId'])['stage'], 'recorded')
        self.assertEqual(iface.budget.active_claimed('Spice'), 25)
        self.assertEqual(iface.tax_next_g, 600.0)

        # Token replacement A -> B clears preconfigured state and resets clock to B's g=1.
        iface.observe({'e': 'gsess', 'tok': 'B', 'g': 1.0})
        self.assertEqual(iface.match, 'B')
        self.assertEqual(iface.now, 1.0)
        self.assertEqual(iface.stocks, {})
        self.assertEqual(iface.pairs, {})
        self.assertIsNone(iface.tax_next_g)
        self.assertEqual(iface.decisions, {})
        self.assertEqual(iface.budget.claims, {})


class RequestBookCoordinationAndAutonomyTests(unittest.TestCase):
    def test_id_allocation_coordinated_with_request_book_and_goalfeed_across_sessions(self):
        """FactionInterface and Sidecar.book share monotonic decisionIds across gsess switches."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            feed = _LiveFeedAdapter(work)
            sc = sidecar.Sidecar(
                'Harkonnen',
                _NoopProvider(),
                Limits(),
                publish=sidecar.live_publish(work),
                feed=feed,
            )
            iface = FactionInterface('Harkonnen', publish=sc.publish_command, sidecar=sc)
            coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), sidecar=sc)
            sc.register_observer(coord.on_game_row)

            # Session A through Sidecar.on_row.
            sc.on_row({'e': 'gsess', 'tok': 'A', 'g': 0.0}, defer_call=True)
            sc.on_row({'e': 'snap', 'f': 'Harkonnen', 'g': 100.0, 'spi': 200, 'inf': 80}, defer_call=True)
            c1 = iface.commitTrade(
                peer='Atreides', give=[{'res': 'Spice', 'qty': 20}], ask=[{'res': 'Plascrete', 'qty': 40}],
                audience='Atreides',
            )
            self.assertTrue(c1['ok'])
            self.assertEqual(c1['decisionId'], 1)
            self.assertEqual(sc.book.next_did, 2)
            self.assertEqual(iface._next_did, 2)
            self.assertEqual(goalfeed.command_state('Harkonnen', work)['last_did'], 1)

            # External gcmd with higher did advances both RequestBook and FactionInterface.
            sc.on_row({'e': 'gcmd', 'f': 'Harkonnen', 'did': 5, 'st': 'settled', 'g': 110.0}, defer_call=True)
            self.assertEqual(sc.book.next_did, 6)
            self.assertEqual(iface._next_did, 6)

            # Switch to Session B: baseRevision resets to 0 while decisionId stays >= 6.
            sc.on_row({'e': 'gsess', 'tok': 'B', 'g': 2.0}, defer_call=True)
            self.assertEqual(sc.match, 'B')
            self.assertEqual(iface.match, 'B')
            self.assertEqual(iface.now, 2.0)
            self.assertEqual(sc.book.cmd_rev_acc, 0)
            self.assertEqual(iface._cmd_rev_acc, 0)
            self.assertEqual(sc.book.next_did, 6)
            self.assertEqual(iface._next_did, 6)

            # Without a B snapshot, old Spice is unavailable.
            self.assertFalse(
                iface.quoteTrade('Atreides', [{'res': 'Spice', 'qty': 20}], [{'res': 'Plascrete', 'qty': 40}])['ok']
            )

            # Fresh B snapshot -> live goalfeed.publish succeeds with decisionId=6, baseRevision=0, B clock.
            sc.on_row({'e': 'snap', 'f': 'Harkonnen', 'g': 2.0, 'spi': 200}, defer_call=True)
            c2 = iface.commitTrade(
                peer='Atreides', give=[{'res': 'Spice', 'qty': 20}], ask=[{'res': 'Plascrete', 'qty': 40}],
                audience='Atreides',
            )
            self.assertTrue(c2['ok'])
            self.assertEqual(c2['decisionId'], 6)
            self.assertEqual(sc.book.next_did, 7)
            self.assertEqual(iface._next_did, 7)
            env = sc.written[-1]
            self.assertEqual((env['match'], env['baseRevision'], env['decisionId']), ('B', 0, 6))
            self.assertEqual((env['observedGameS'], env['expiresGameS']), (2.0, 182.0))

    def test_sidecar_book_preserves_monotonic_ids_without_feed_and_autonomy_is_independent(self):
        """Even with feed=None, Sidecar.reset() keeps next_did monotonic and autonomous play needs no chat sidecar."""
        sc = sidecar.Sidecar('Harkonnen', _NoopProvider(), Limits())
        iface = FactionInterface('Harkonnen', sidecar=sc)
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), sidecar=sc)
        sc.register_observer(coord.on_game_row)

        sc.on_row({'e': 'gsess', 'tok': 'A', 'g': 0.0}, defer_call=True)
        sc.on_row({'e': 'snap', 'f': 'Harkonnen', 'g': 50.0, 'spi': 100}, defer_call=True)
        c1 = iface.commitTrade(peer='Atreides', give=[{'res': 'Spice', 'qty': 10}], ask=[{'res': 'Plascrete', 'qty': 20}])
        self.assertEqual(c1['decisionId'], 1)
        self.assertEqual(sc.book.next_did, 2)

        sc.on_row({'e': 'gsess', 'tok': 'B', 'g': 2.0}, defer_call=True)
        self.assertEqual(sc.book.next_did, 2)
        self.assertEqual(iface._next_did, 2)

        # Standalone Sidecar with no FactionInterface/DialogueCoordinator runs identically.
        standalone = sidecar.Sidecar('Harkonnen', _NoopProvider(), Limits())
        standalone.on_row({'e': 'gsess', 'tok': 'A', 'g': 0.0}, defer_call=True)
        standalone.on_row({'e': 'snap', 'f': 'Harkonnen', 'g': 50.0, 'spi': 100}, defer_call=True)
        standalone.on_row({'e': 'gsess', 'tok': 'B', 'g': 2.0}, defer_call=True)
        self.assertEqual(standalone.match, 'B')
        self.assertEqual(standalone.row_observers, [])


class PublisherReplayParityTests(unittest.TestCase):
    """Replay the same calls and engine receipts with a fake publisher, no publisher, and a failing one."""

    def _run_replay(self, mode: str) -> dict:
        envelopes: list[dict] = []

        if mode == 'fake':
            def pub(update: dict) -> dict:
                envelopes.append(dict(update))
                return {**update, 'revision': len(envelopes)}
        elif mode == 'none':
            pub = None
        elif mode == 'failing':
            def pub(update: dict) -> dict:
                raise OSError('simulated publisher failure')
        else:
            raise ValueError(mode)

        iface = FactionInterface('Harkonnen', publish=pub)
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider())

        coord.on_game_row({'e': 'gsess', 'tok': 'A', 'g': 0.0})
        coord.on_game_row({'e': 'snap', 'f': 'Harkonnen', 'g': 100.0, 'spi': 100, 'inf': 60})
        coord.on_game_row({'e': 'cnest', 'f': 'Harkonnen', 'n': 0, 'ch': 'SpiceTax', 'us': 60, 'inf': 60, 'g': 100.0})
        coord.on_game_row({'e': 'dstat', 'f': 'Fremen', 'to': 'Harkonnen', 'st0': 'Peace', 'st1': 'War', 'g': 100.0})

        # 1. Quote (zero reservation, zero publish)
        q = iface.quoteTrade('Atreides', [{'res': 'Spice', 'qty': 60}], [{'res': 'Plascrete', 'qty': 120}])

        # 2. Trade commit with explicit decisionId=10 (audience Atreides)
        c_trade = iface.commitTrade(quoteId=q['quoteId'], decisionId=10, audience='Atreides')
        trade_confirm_when_recorded = iface.reply('Atreides', 'offer_sent', resultId=10)

        # 3. Trade duplicate check: because 60 Spice is already claimed out of 100 (40 left < 60),
        #    commitTrade's affordability check runs BEFORE idempotency (preserved behavior).
        c_trade_dup_low_funds = iface.commitTrade(quoteId=q['quoteId'], decisionId=10, audience='Atreides')
        # With enough Spice for a small trade, duplicate returns duplicate=True and different terms returns changed_terms.
        q_small = iface.quoteTrade('Atreides', [{'res': 'Spice', 'qty': 15}], [{'res': 'Plascrete', 'qty': 30}])
        c_small = iface.commitTrade(quoteId=q_small['quoteId'], decisionId=11, audience='Atreides')
        c_small_dup = iface.commitTrade(quoteId=q_small['quoteId'], decisionId=11, audience='Atreides')
        q_small_diff = iface.quoteTrade('Atreides', [{'res': 'Spice', 'qty': 10}], [{'res': 'Plascrete', 'qty': 20}])
        c_small_conflict = iface.commitTrade(quoteId=q_small_diff['quoteId'], decisionId=11, audience='Atreides')

        # 4. Vote pledge with explicit decisionId=20 (audience Fremen)
        c_vote = iface.pledgeVote(
            1, 'SpiceTax', {'support': True}, 40, 40, decisionId=20, audience='Fremen',
        )
        vote_placed_when_recorded = iface.reply('Fremen', 'vote_placed', resultId=20)
        vote_verified_when_recorded = iface.reply('Fremen', 'vote_verified', resultId=20)

        # 5. Vote duplicate check runs BEFORE conflicting_pledge and affordability (preserved behavior):
        #    even though council 1 has an active pledge and only 20 Influence remains, same decisionId=20 returns duplicate=True.
        c_vote_dup = iface.pledgeVote(
            1, 'SpiceTax', {'support': True}, 40, 40, decisionId=20, audience='Fremen',
        )
        c_vote_conflict = iface.pledgeVote(
            1, 'SpiceTax', {'support': False}, 40, 40, decisionId=20, audience='Fremen',
        )

        # 6. Audience visibility while both commitments are active
        vis_atreides = iface.readCommitments(audience='Atreides')
        vis_fremen = iface.readCommitments(audience='Fremen')
        claims_before_refusal = dict(iface.budget.active_claims_summary())

        # 7. Refusal releases ONLY the refused decision's claim
        coord.on_game_row({'e': 'dans', 'g': 110.0, 'f': 'Harkonnen', 'to': 'Atreides', 'did': 10, 'acc': 0, 'why': 'refused'})
        claims_after_trade_refusal = dict(iface.budget.active_claims_summary())
        trade_after_refusal = iface.getResult(10)

        # 8. Engine receipts verify small trade (dsend -> dans acc=1) and close vote (gcmd verified)
        coord.on_game_row({'e': 'dsend', 'g': 112.0, 'f': 'Harkonnen', 'to': 'Atreides', 'did': 11, 'r': 1, 'ot': 'ot-11'})
        trade_confirm_after_send = iface.reply('Atreides', 'offer_sent', resultId=11)
        coord.on_game_row({'e': 'dans', 'g': 115.0, 'f': 'Harkonnen', 'to': 'Atreides', 'did': 11, 'acc': 1, 'ot': 'ot-11'})
        coord.on_game_row({'e': 'gcmd', 'g': 120.0, 'f': 'Harkonnen', 'did': 20, 'st': 'verified', 'votes': 40, 'won': True})
        vote_confirm_after_verified = iface.reply('Fremen', 'vote_verified', resultId=20)
        claims_after_settle = dict(iface.budget.active_claims_summary())

        # 9. Session reset clears all state in every publisher mode
        coord.on_game_row({'e': 'gsess', 'tok': 'B', 'g': 2.0})
        after_reset = {
            'match': iface.match,
            'now': iface.now,
            'stocks': dict(iface.stocks),
            'decisions': dict(iface.decisions),
            'quotes': dict(iface.quotes),
            'claims': dict(iface.budget.active_claims_summary()),
            'debits': list(iface.budget.debits),
        }

        return {
            'envelopes': envelopes,
            'q': q,
            'c_trade': c_trade,
            'trade_confirm_when_recorded': trade_confirm_when_recorded,
            'c_trade_dup_low_funds': c_trade_dup_low_funds,
            'c_small': c_small,
            'c_small_dup': c_small_dup,
            'c_small_conflict': c_small_conflict,
            'c_vote': c_vote,
            'vote_placed_when_recorded': vote_placed_when_recorded,
            'vote_verified_when_recorded': vote_verified_when_recorded,
            'c_vote_dup': c_vote_dup,
            'c_vote_conflict': c_vote_conflict,
            'vis_atreides': vis_atreides,
            'vis_fremen': vis_fremen,
            'claims_before_refusal': claims_before_refusal,
            'claims_after_trade_refusal': claims_after_trade_refusal,
            'trade_after_refusal': trade_after_refusal,
            'trade_confirm_after_send': trade_confirm_after_send,
            'vote_confirm_after_verified': vote_confirm_after_verified,
            'claims_after_settle': claims_after_settle,
            'after_reset': after_reset,
        }

    def test_fake_none_and_failing_publishers_replay_comparison(self):
        fake = self._run_replay('fake')
        none = self._run_replay('none')
        fail = self._run_replay('failing')

        # Envelopes: fake publishes exactly 3 commands (trade 10, small trade 11, vote 20; duplicates publish nothing);
        # none and failing publish 0 envelopes.
        self.assertEqual([e['decisionId'] for e in fake['envelopes']], [10, 11, 20])
        for env in fake['envelopes']:
            self.assertEqual(env['match'], 'A')
            self.assertEqual(env['observedGameS'], 100.0)
            self.assertEqual(env['expiresGameS'], 280.0)
            goalspec.check_command_action(env['action'])
        self.assertEqual(none['envelopes'], [])
        self.assertEqual(fail['envelopes'], [])

        # Fake vs None: replay recording works without a publisher with matching stages, IDs, reservations,
        # refusals, and audience visibility!
        for mode_res in (fake, none):
            self.assertTrue(mode_res['c_trade']['ok'])
            self.assertEqual(mode_res['c_trade']['stage'], 'recorded')
            self.assertTrue(mode_res['c_small']['ok'])
            self.assertTrue(mode_res['c_small_dup'].get('duplicate'))
            self.assertFalse(mode_res['c_small_conflict']['ok'])
            self.assertEqual(mode_res['c_small_conflict']['error'], 'changed_terms')

            # Preserved different duplicate-check points: trade checks affordability before idempotency,
            # while voting checks idempotency before conflicting_pledge/affordability.
            self.assertFalse(mode_res['c_trade_dup_low_funds']['ok'])
            self.assertEqual(mode_res['c_trade_dup_low_funds']['blocker'], 'insufficient_funds')
            self.assertTrue(mode_res['c_vote']['ok'])
            self.assertTrue(mode_res['c_vote_dup'].get('duplicate'))
            self.assertFalse(mode_res['c_vote_conflict']['ok'])
            self.assertEqual(mode_res['c_vote_conflict']['error'], 'changed_terms')

            # Recorded request alone NEVER confirms a trade or vote.
            self.assertFalse(mode_res['trade_confirm_when_recorded']['ok'])
            self.assertEqual(mode_res['trade_confirm_when_recorded']['error'], 'unverified_claim')
            self.assertFalse(mode_res['vote_placed_when_recorded']['ok'])
            self.assertEqual(mode_res['vote_placed_when_recorded']['error'], 'unverified_claim')
            self.assertFalse(mode_res['vote_verified_when_recorded']['ok'])
            self.assertEqual(mode_res['vote_verified_when_recorded']['error'], 'unverified_claim')

            # Genuine engine receipts unlock grounded confirmations.
            self.assertTrue(mode_res['trade_confirm_after_send']['ok'])
            self.assertTrue(mode_res['vote_confirm_after_verified']['ok'])

            # Reservations and release on refusal.
            self.assertEqual(mode_res['claims_before_refusal'], {'Spice': 75, 'Influence': 40})
            self.assertEqual(mode_res['claims_after_trade_refusal'], {'Spice': 15, 'Influence': 40})
            self.assertEqual(mode_res['trade_after_refusal']['stage'], 'refused')
            self.assertEqual(mode_res['claims_after_settle'], {})

            # Audience isolation: Atreides only sees Atreides trades, Fremen only sees Fremen vote pledge.
            self.assertEqual([c['decisionId'] for c in mode_res['vis_atreides']['commitments']], [10, 11])
            self.assertEqual([c['decisionId'] for c in mode_res['vis_fremen']['commitments']], [20])

        # Failing publisher: returns publish_error, creates zero reservations, records zero decisions,
        # leaks nothing to any audience, and never confirms trades or votes.
        self.assertTrue(fail['q']['ok'])  # quoteTrade does not publish
        self.assertFalse(fail['c_trade']['ok'])
        self.assertEqual(fail['c_trade']['blocker'], 'publish_error')
        self.assertFalse(fail['c_vote']['ok'])
        self.assertEqual(fail['c_vote']['blocker'], 'publish_error')
        self.assertEqual(fail['claims_before_refusal'], {})
        self.assertEqual(fail['vis_atreides']['commitments'], [])
        self.assertEqual(fail['vis_fremen']['commitments'], [])
        self.assertFalse(fail['trade_confirm_when_recorded']['ok'])
        self.assertFalse(fail['trade_confirm_after_send']['ok'])
        self.assertFalse(fail['vote_confirm_after_verified']['ok'])

        # Session reset leaves identical clean B state across all 3 publisher modes.
        expected_reset = {
            'match': 'B',
            'now': 2.0,
            'stocks': {},
            'decisions': {},
            'quotes': {},
            'claims': {},
            'debits': [],
        }
        self.assertEqual(fake['after_reset'], expected_reset)
        self.assertEqual(none['after_reset'], expected_reset)
        self.assertEqual(fail['after_reset'], expected_reset)

    def test_truce_peace_and_revise_across_fake_none_and_failing_publishers(self):
        """seekTruce, keepPeace, and reviseDecision behave consistently across fake, None, and failing publishers."""
        for mode in ('fake', 'none', 'failing'):
            with self.subTest(mode=mode):
                envelopes: list[dict] = []
                if mode == 'fake':
                    def pub(u):
                        envelopes.append(dict(u))
                        return {**u, 'revision': len(envelopes)}
                elif mode == 'none':
                    pub = None
                else:
                    def pub(u):
                        raise TimeoutError('publisher timeout')

                iface = FactionInterface('Harkonnen', publish=pub)
                iface.observe({'e': 'gsess', 'tok': 'A', 'g': 0.0})
                iface.observe({'e': 'snap', 'f': 'Harkonnen', 'g': 50.0, 'inf': 60})
                iface.observe({'e': 'dstat', 'f': 'Fremen', 'to': 'Harkonnen', 'st0': 'Peace', 'st1': 'War', 'g': 50.0})

                truce = iface.seekTruce('Fremen', by=120.0, keepUntil=300.0, maxInfluence=30, decisionId=30, audience='Fremen')
                keep = iface.keepPeace('Atreides', until=300.0, decisionId=31, audience='Atreides')

                if mode == 'failing':
                    self.assertFalse(truce['ok'])
                    self.assertEqual(truce['blocker'], 'publish_error')
                    self.assertFalse(keep['ok'])
                    self.assertEqual(keep['blocker'], 'publish_error')
                    self.assertEqual(iface.budget.active_claims_summary(), {})
                    self.assertEqual(iface.decisions, {})
                    continue

                self.assertTrue(truce['ok'])
                self.assertEqual(truce['stage'], 'recorded')
                self.assertEqual(iface.budget.active_claimed('Influence'), 20)
                self.assertFalse(iface.reply('Fremen', 'truce_sent', resultId=30)['ok'])
                self.assertTrue(keep['ok'])
                self.assertEqual(keep['stage'], 'active')

                # Audience isolation between Fremen truce and Atreides keepPeace.
                self.assertEqual([c['decisionId'] for c in iface.readCommitments(audience='Fremen')['commitments']], [30])
                self.assertEqual([c['decisionId'] for c in iface.readCommitments(audience='Atreides')['commitments']], [31])

                # Refusal on truce releases only its Influence claim.
                iface.observe({'e': 'gcmd', 'g': 60.0, 'f': 'Harkonnen', 'did': 30, 'st': 'refused', 'why': 'rejected'})
                self.assertEqual(iface.budget.active_claimed('Influence'), 0)
                self.assertEqual(iface.getResult(30)['stage'], 'refused')

                # Cancel keepPeace via reviseDecision (renegotiated=True).
                rev = iface.reviseDecision(31, expectedRevision=1, replacement=None, renegotiated=True)
                self.assertTrue(rev['ok'])
                self.assertEqual(rev['stage'], 'cancelled')
                if mode == 'fake':
                    self.assertEqual([e['action']['kind'] for e in envelopes], ['seekTruce', 'keepPeace', 'reviseDecision'])
                else:
                    self.assertEqual(envelopes, [])

        # Failing publisher during reviseDecision leaves prior active commitment and reservation intact.
        should_fail = [False]

        def flaky_pub(u):
            if should_fail[0]:
                raise OSError('transient write failure')
            return {**u, 'revision': 1}

        iface = FactionInterface('Harkonnen', publish=flaky_pub)
        iface.observe({'e': 'gsess', 'tok': 'A', 'g': 0.0})
        iface.observe({'e': 'snap', 'f': 'Harkonnen', 'g': 50.0, 'inf': 60})
        pledge = iface.pledgeVote(1, 'SpiceTax', {'support': True}, 30, 30, decisionId=40, audience='Atreides')
        self.assertTrue(pledge['ok'])
        self.assertEqual(iface.budget.active_claimed('Influence'), 30)
        should_fail[0] = True
        rev_fail = iface.reviseDecision(40, expectedRevision=1, replacement=None, renegotiated=True)
        self.assertFalse(rev_fail['ok'])
        self.assertEqual(rev_fail['blocker'], 'publish_error')
        self.assertEqual(iface.getResult(40)['stage'], 'recorded')
        self.assertEqual(iface.budget.active_claimed('Influence'), 30)


if __name__ == '__main__':
    unittest.main()
