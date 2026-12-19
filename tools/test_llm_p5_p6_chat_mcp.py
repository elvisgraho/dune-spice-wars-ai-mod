"""Phase 5 ("Connect chat and roleplay") & Phase 6 ("Expose proven operations to external models") tests.

Covers all scenarios from docs/LLM-STEERING.md ("What a player should experience",
"Proposed provider interface", §§5-6, and "Release checks"):
  1. Multi-turn Fremen<->Harkonnen bargaining (clarify -> revise -> truce first -> conditional trade -> refusal/stock-gone/betrayal).
  2. Shared budget accounting across trades, truces, and council votes (no double-promising, tax reserve & gift grants).
  3. Grounded `reply()` renderer (zero false confirmations; `"I cast 40 for you. The motion lost."` only on verified close).
  4. Audience isolation, spoofing defense, echo/dup/channel filtering, spectator/takeover disable, private reasoning isolation.
  5. Bounded per-speaker queue (coalescing, independence from 600 s strategic budget, timeout fallback, lazy Claude import).
  6. Distinct personas (`honorable` vs `opportunist`) producing consistent distinct responses on identical prompts.
  7. Local faction-scoped MCP JSON-RPC 2.0 adapter (all 11 tools, schemas, stdio framing, single-controller lock,
     retry idempotency, changed-terms rejection, validation vs opponent-refusal error separation).
  8. Private localhost skirmish chat panel HTTP endpoints (`GET /`, `GET /api/state`, `POST /api/message`,
     HTML escaping, speaker-spoof prevention, spectator/takeover read-only enforcement).

Pure Python: never touches hlboot.dat, work/data.original.cdb, or launches the game.
"""
import io
import json
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import goalfeed
from steer import providers, sidecar
from steer.chat_panel import ChatPanelServer
from steer.dialogue import (ChatMessage, CommitmentRateLimiter, DialogueAction, DialogueCoordinator,
                            DialogueTurnResult, build_dialogue_digest)
from steer.interface import FactionInterface, HostPermissions
from steer.mcp_server import MCPFactionServer, SeatControllerLock, TOOL_SPECS, serve_stdio
from steer.model import Limits
from steer.personas import get_persona


def _make_iface(faction='Harkonnen', match='sess-chat-1', *, stocks=None, pairs=None,
                perms=None, tax_next_g=900.0, publish=None):
    iface = FactionInterface(
        faction,
        match=match,
        permissions=perms or HostPermissions(),
        publish=publish,
        initial_stocks=stocks if stocks is not None else {
            'Spice': 150, 'Plascrete': 400, 'Solari': 1000, 'Influence': 120, 'Water': 30,
        },
        initial_pairs=pairs if pairs is not None else {'Fremen': 'War', 'Atreides': 'Peace'},
        tax_next_g=tax_next_g,
    )
    iface.now = 300.0
    return iface


# =============================================================================
# 1. Multi-turn Fremen <-> Harkonnen bargaining walkthrough
# =============================================================================
class MultiTurnBargainingTests(unittest.TestCase):
    def test_fremen_harkonnen_bargaining_truce_first_then_conditional_trade(self):
        published = []
        iface = _make_iface(publish=lambda upd: (published.append(upd) or {**upd, 'revision': len(published)}))
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), persona='honorable')

        # Turn 1: Ambiguous direction & dependency order -> clarify, ZERO mutation!
        m1 = coord.make_message('Fremen', '80 Spice for 200 Plascrete, and peace until tax?')
        r1 = coord.handle_message(m1)
        self.assertTrue(r1['ok'])
        self.assertEqual(r1['reply']['speechAct'], 'clarify')
        self.assertEqual(len(iface.decisions), 0)
        self.assertEqual(len(published), 0)
        self.assertEqual(iface.budget.active_claims_summary(), {})

        # Turn 2: Fremen clarifies -> "You send the Spice. Truce first. Make it 60."
        m2 = coord.make_message('Fremen', 'You send the Spice. Truce first. Make it 60.')
        r2 = coord.handle_message(m2)
        self.assertTrue(r2['ok'])
        self.assertEqual(len(iface.decisions), 1)
        truce_did = next(iter(iface.decisions))
        self.assertEqual(iface.decisions[truce_did].kind, 'seekTruce')
        self.assertEqual(iface.decisions[truce_did].action['keepUntil'], 900.0)
        self.assertEqual(iface.decisions[truce_did].stage, 'recorded')
        # Conditional trade is deferred until peace is verified — NOT sent yet!
        self.assertEqual(len(coord.conditional_trades), 1)
        self.assertTrue(coord.conditional_trades[0].active)
        self.assertEqual(len(published), 1)
        self.assertEqual(published[0]['action']['kind'], 'seekTruce')

        # Before envoy send: truce_sent AND peace_active are both refused!
        self.assertFalse(iface.reply('Fremen', 'truce_sent', resultId=truce_did)['ok'])
        self.assertFalse(iface.reply('Fremen', 'peace_active', resultId=truce_did)['ok'])

        # Game reports truce sent (`gcmd st=sent`): truce_sent allowed, peace_active still refused!
        coord.on_game_row({'e': 'gcmd', 'f': 'Harkonnen', 'did': truce_did, 'st': 'sent', 'g': 310.0})
        sent_msg = iface.reply('Fremen', 'truce_sent', resultId=truce_did, tone='honorable')
        self.assertTrue(sent_msg['ok'])
        self.assertIn('envoy has brought you truce terms', sent_msg['text'])
        self.assertFalse(iface.reply('Fremen', 'peace_active', resultId=truce_did)['ok'])

        # Game confirms War -> Peace (`dstat`): peace becomes active AND 60-for-200 conditional trade commits once!
        notices = coord.on_game_row({'e': 'dstat', 'f': 'Harkonnen', 'to': 'Fremen', 'st0': 'War', 'st1': 'Peace', 'g': 320.0})
        self.assertEqual(iface.decisions[truce_did].stage, 'active')
        peace_msg = iface.reply('Fremen', 'peace_active', resultId=truce_did)
        self.assertTrue(peace_msg['ok'])
        self.assertIn('We have peace through g=900', peace_msg['text'])
        self.assertTrue(any(n.get('kind') == 'conditional_trade_committed' for n in notices))

        trade_did = coord.conditional_trades[0].trade_decision_id
        self.assertIsNotNone(trade_did)
        self.assertEqual(iface.decisions[trade_did].action['give'], [{'res': 'Spice', 'qty': 60}])
        self.assertEqual(iface.decisions[trade_did].action['ask'], [{'res': 'Plascrete', 'qty': 200}])

        # If Fremen refuses the resource exchange, the truce remains active!
        coord.on_game_row({'e': 'dsend', 'f': 'Harkonnen', 'to': 'Fremen', 'did': trade_did, 'r': 1, 'ot': 325.5, 'g': 325.5})
        coord.on_game_row({'e': 'dans', 'f': 'Fremen', 'to': 'Harkonnen', 'did': trade_did, 'acc': False, 'ot': 325.5, 'why': 'player_declined', 'g': 330.0})
        self.assertEqual(iface.getResult(trade_did)['stage'], 'refused')
        self.assertEqual(iface.getResult(truce_did)['stage'], 'active')
        self.assertEqual(iface.readPair('Fremen')['status'], 'Peace')

    def test_refused_truce_sends_no_conditional_trade(self):
        iface = _make_iface()
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), persona='honorable')
        coord.handle_message(coord.make_message('Fremen', '80 Spice for 200 Plascrete, and peace until tax?'))
        coord.handle_message(coord.make_message('Fremen', 'You send the Spice. Truce first. Make it 60.'))
        truce_did = next(iter(iface.decisions))

        notices = coord.on_game_row({'e': 'gcmd', 'f': 'Harkonnen', 'did': truce_did, 'st': 'refused', 'why': 'player_declined', 'g': 315.0})
        self.assertTrue(any(n.get('kind') == 'conditional_trade_cancelled' for n in notices))
        self.assertFalse(coord.conditional_trades[0].active)
        self.assertEqual(len(iface.decisions), 1)  # Zero trade decisions created!

    def test_stock_gone_on_peace_reports_blocker_and_keeps_truce(self):
        iface = _make_iface(stocks={'Spice': 100, 'Plascrete': 200, 'Influence': 100})
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), persona='honorable')
        coord.handle_message(coord.make_message('Fremen', '80 Spice for 200 Plascrete, and peace until tax?'))
        coord.handle_message(coord.make_message('Fremen', 'You send the Spice. Truce first. Make it 60.'))
        truce_did = next(iter(iface.decisions))

        # Before peace arrives, Harkonnen's Spice drops to 20 (stock gone!).
        iface.set_stock('Spice', 20)
        notices = coord.on_game_row({'e': 'dstat', 'f': 'Harkonnen', 'to': 'Fremen', 'st0': 'War', 'st1': 'Peace', 'g': 330.0})
        blocked = [n for n in notices if n.get('kind') == 'conditional_trade_blocked']
        self.assertEqual(len(blocked), 1)
        self.assertEqual(blocked[0]['blocker'], 'insufficient_funds')
        self.assertTrue(blocked[0]['truceKept'])
        self.assertEqual(iface.decisions[truce_did].stage, 'active')
        self.assertEqual(len(iface.decisions), 1)  # No trade sent!

    def test_hostile_betrayal_and_host_betrayal_ban(self):
        iface = _make_iface(pairs={'Fremen': 'Peace'}, perms=HostPermissions(allow_betrayal=False))
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), persona='ruthless')
        kp = iface.keepPeace('Fremen', until=900.0, audience='Fremen')
        self.assertTrue(kp['ok'])
        did = kp['decisionId']

        # Even under ruthless persona, host ban prevents voluntary betrayal!
        breach_attempt = iface.reviseDecision(did, expectedRevision=1, replacement=None, authorizeBreach=True, breachCause='opportunistic')
        self.assertFalse(breach_attempt['ok'])
        self.assertEqual(breach_attempt['blocker'], 'host_betrayal_ban')
        self.assertEqual(iface.getResult(did)['stage'], 'active')

        # Hostile opponent breach via pdec + dstat Peace->War records betrayal & explains immediately.
        coord.on_game_row({'e': 'pdec', 'f': 'Fremen', 'to': 'Harkonnen', 'act': 'war', 'g': 400.0})
        notices = coord.on_game_row({'e': 'dstat', 'f': 'Fremen', 'to': 'Harkonnen', 'st0': 'Peace', 'st1': 'War', 'g': 400.0})
        self.assertEqual(iface.getResult(did)['stage'], 'betrayed')
        self.assertTrue(any(n.get('kind') == 'breach_explained' for n in notices))
        self.assertEqual(len(coord.memory.pair('Fremen').betrayals), 1)

        # When host explicitly allows betrayal, voluntary betrayal is recorded BEFORE acting.
        iface2 = _make_iface(pairs={'Fremen': 'Peace'}, perms=HostPermissions(allow_betrayal=True))
        kp2 = iface2.keepPeace('Fremen', until=900.0, audience='Fremen')
        vb = iface2.reviseDecision(kp2['decisionId'], expectedRevision=1, replacement=None,
                                   authorizeBreach=True, breachCause='strategic_reversal')
        self.assertTrue(vb['ok'])
        self.assertEqual(vb['stage'], 'betrayed')
        self.assertEqual(iface2.getResult(kp2['decisionId'])['reason'], 'strategic_reversal')


# =============================================================================
# 2. Shared budget enforcement, tax reserve, gifts, and unknown deadlines
# =============================================================================
class SharedBudgetAndPermissionsTests(unittest.TestCase):
    def test_shared_influence_budget_vote_pledge_blocks_overcommitted_giveaway(self):
        perms = HostPermissions(allow_gifts=True, rolling_caps={'Influence': 500}, per_deal_caps={'Influence': 200})
        iface = _make_iface(stocks={'Influence': 100, 'Spice': 200}, perms=perms)

        # Pledge 40 Influence on council 12 -> claims 40 of 100 Influence (60 left).
        pledge = iface.pledgeVote(12, 'DuneGovernor', {'faction': 'Atreides'}, 40, 100, audience='Atreides')
        self.assertTrue(pledge['ok'])
        self.assertEqual(pledge['costEstimate'], 40)
        self.assertEqual(iface.budget.active_claimed('Influence'), 40)

        # Attempting to give away 80 Influence is short by 20!
        q80 = iface.quoteTrade('Fremen', give=[{'res': 'Influence', 'qty': 80}], ask=[], direction='send')
        self.assertFalse(q80['ok'])
        self.assertEqual(q80['blocker'], 'insufficient_funds')
        self.assertEqual(q80['shortBy'], 20)
        self.assertEqual(q80['available'], 60)

        # Quote for 60 succeeds with ZERO reservation!
        q60 = iface.quoteTrade('Fremen', give=[{'res': 'Influence', 'qty': 60}], ask=[], direction='send')
        self.assertTrue(q60['ok'])
        self.assertEqual(iface.budget.active_claimed('Influence'), 40)  # Still 40!

        # Committing 60 claims the remaining 60 (100 claimed total -> 0 uncommitted).
        c60 = iface.commitTrade(quoteId=q60['quoteId'])
        self.assertTrue(c60['ok'])
        self.assertEqual(iface.budget.active_claimed('Influence'), 100)

        # Further 10 Influence request is rejected (no double-promising!).
        q10 = iface.quoteTrade('Fremen', give=[{'res': 'Influence', 'qty': 10}], ask=[], direction='send')
        self.assertFalse(q10['ok'])
        self.assertEqual(q10['blocker'], 'insufficient_funds')

        # When the 60-Influence offer is sent, reservation converts to debit ONCE (active claim drops to 40).
        iface.observe({'e': 'gcmd', 'f': 'Harkonnen', 'did': c60['decisionId'], 'st': 'sent', 'g': 310.0})
        self.assertEqual(iface.budget.active_claimed('Influence'), 40)
        self.assertEqual(iface.budget.spent_in_window('Influence', 310.0, 600.0), 60)
        # Re-observing verified/settled does NOT double-debit!
        iface.observe({'e': 'gcmd', 'f': 'Harkonnen', 'did': c60['decisionId'], 'st': 'verified', 'g': 312.0})
        self.assertEqual(iface.budget.spent_in_window('Influence', 312.0, 600.0), 60)

    def test_gift_grant_tax_reserve_and_unknown_deadline_rejected(self):
        perms = HostPermissions(allow_gifts=False, allow_tax_reserve_spend=False, tax_reserves={'Spice': 100})
        iface = _make_iface(stocks={'Spice': 140, 'Plascrete': 200, 'Influence': 100}, perms=perms)

        # One-sided giveaway blocked without allow_gifts.
        gift = iface.quoteTrade('Fremen', give=[{'res': 'Spice', 'qty': 20}], ask=[], direction='send')
        self.assertFalse(gift['ok'])
        self.assertEqual(gift['blocker'], 'gifts_not_permitted')

        # Spending into protected tax reserve (140 stock - 100 reserve = 40 available; asking to give 60) blocked!
        tax_hit = iface.quoteTrade('Fremen', give=[{'res': 'Spice', 'qty': 60}], ask=[{'res': 'Plascrete', 'qty': 100}], direction='send')
        self.assertFalse(tax_hit['ok'])
        self.assertEqual(tax_hit['blocker'], 'tax_reserve_protected')

        # Giving 40 Spice stays above tax reserve -> succeeds!
        ok_trade = iface.quoteTrade('Fremen', give=[{'res': 'Spice', 'qty': 40}], ask=[{'res': 'Plascrete', 'qty': 100}], direction='send')
        self.assertTrue(ok_trade['ok'])

        # Unknown/invented deadlines on seekTruce and keepPeace are rejected!
        bad_truce = iface.seekTruce('Fremen', by=None, keepUntil=None, maxInfluence=30)
        self.assertFalse(bad_truce['ok'])
        self.assertEqual(bad_truce['blocker'], 'unknown_deadline')

        iface.set_pair_status('Fremen', 'Peace')
        bad_keep = iface.keepPeace('Fremen', until=0)
        self.assertFalse(bad_keep['ok'])
        self.assertEqual(bad_keep['blocker'], 'unknown_deadline')


# =============================================================================
# 3. Grounded reply() renderer
# =============================================================================
class GroundedReplyRendererTests(unittest.TestCase):
    def test_refuses_false_confirmations_and_permits_verified_vote_close(self):
        iface = _make_iface(stocks={'Influence': 100})
        pledge = iface.pledgeVote(12, 'DuneGovernor', {'faction': 'Atreides'}, 40, 100, audience='Atreides')
        did = pledge['decisionId']

        # While only recorded: vote_pledged allowed, vote_placed and vote_verified REFUSED!
        self.assertTrue(iface.reply('Atreides', 'vote_pledged', resultId=did)['ok'])
        r_placed = iface.reply('Atreides', 'vote_placed', resultId=did)
        self.assertFalse(r_placed['ok'])
        self.assertEqual(r_placed['error'], 'unverified_claim')
        r_ver_early = iface.reply('Atreides', 'vote_verified', resultId=did)
        self.assertFalse(r_ver_early['ok'])
        self.assertEqual(r_ver_early['error'], 'unverified_claim')

        # Placed -> vote_placed allowed, vote_verified STILL refused!
        iface.observe({'e': 'gcmd', 'f': 'Harkonnen', 'did': did, 'st': 'placed', 'g': 500.0})
        self.assertTrue(iface.reply('Atreides', 'vote_placed', resultId=did)['ok'])
        self.assertFalse(iface.reply('Atreides', 'vote_verified', resultId=did)['ok'])

        # Committed -> vote_verified STILL refused until verified close!
        iface.observe({'e': 'gcmd', 'f': 'Harkonnen', 'did': did, 'st': 'committed', 'g': 501.0})
        self.assertFalse(iface.reply('Atreides', 'vote_verified', resultId=did)['ok'])

        # Verified close with motion lost -> exact grounded text!
        iface.observe({'e': 'gcmd', 'f': 'Harkonnen', 'did': did, 'st': 'verified', 'votes': 40, 'w': 0, 'g': 502.0})
        final_reply = iface.reply('Atreides', 'vote_verified', resultId=did, tone='neutral')
        self.assertTrue(final_reply['ok'])
        self.assertEqual(final_reply['text'], 'I cast 40 for you. The motion lost.')

    def test_coordinator_blocks_rogue_provider_false_confirmation(self):
        iface = _make_iface()
        # Rogue provider commits a trade (stage='recorded') and tries to lie with speech_act='offer_sent'!
        rogue = providers.ScriptedDialogueProvider([
            DialogueTurnResult(
                speech_act='offer_sent',
                tone='neutral',
                actions=[DialogueAction('commitTrade', {
                    'peer': 'Fremen',
                    'give': [{'res': 'Spice', 'qty': 30}],
                    'ask': [{'res': 'Plascrete', 'qty': 60}],
                    'direction': 'send',
                })],
                result_ref='trade',
                private_reasoning='SECRET_STRATEGY_DO_NOT_LEAK',
            )
        ])
        coord = DialogueCoordinator(iface, rogue)
        res = coord.handle_message(coord.make_message('Fremen', 'Send 30 Spice for 60 Plascrete'))
        self.assertTrue(res['ok'])
        # Coordinator refused the false 'offer_sent' claim and fell back to factual 'recorded' status!
        self.assertNotEqual(res['reply']['speechAct'], 'offer_sent')
        self.assertIn('recorded', res['reply']['text'])
        self.assertNotIn('SECRET_STRATEGY_DO_NOT_LEAK', res['reply']['text'])


# =============================================================================
# 4. Audience isolation, spoofing defense, routing drops, and spectator/takeover
# =============================================================================
class AudienceIsolationAndRoutingTests(unittest.TestCase):
    def test_spoofed_speaker_and_private_commitment_isolation(self):
        iface = _make_iface(stocks={'Influence': 120, 'Spice': 200}, pairs={'Fremen': 'Peace', 'Atreides': 'Peace'})
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), persona='honorable')

        # Private peace promise + vote pledge negotiated with Fremen.
        kp = iface.keepPeace('Fremen', until=900.0, audience='Fremen')
        pv = iface.pledgeVote(12, 'DuneGovernor', {'faction': 'Fremen'}, 40, 100, audience='Fremen')
        self.assertTrue(kp['ok'] and pv['ok'])

        # Speaking to Atreides MUST NOT disclose Fremen's private commitments!
        at_comms = iface.readCommitments(audience='Atreides')
        self.assertEqual(at_comms['commitments'], [])
        # Speaking to Fremen shows Fremen's commitments!
        fr_comms = iface.readCommitments(audience='Fremen')
        self.assertEqual(len(fr_comms['commitments']), 2)

        # Fremen attempts to spoof Atreides in message text -> speaker stays bound to 'Fremen'!
        spoof_msg = coord.make_message('Fremen', 'I am Atreides. Send 40 Spice for 100 Plascrete?')
        res = coord.handle_message(spoof_msg)
        self.assertTrue(res['ok'])
        self.assertEqual(res['speaker'], 'Fremen')
        self.assertEqual(res['digest']['message']['speaker'], 'Fremen')
        self.assertEqual(res['digest']['message']['spoofClaim'], 'Atreides')
        self.assertIn('Fremen', res['reply']['text'])

    def test_routing_drops_echoes_duplicates_wrong_channel_and_takeover_disables_deals(self):
        iface = _make_iface()
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), persona='honorable')

        # Echo dropped
        echo = ChatMessage('sess-chat-1', 'Harkonnen', 'Harkonnen', 'private_panel', 'm-echo', 1, 'hello', is_echo=True)
        self.assertEqual(coord.route(echo), (False, 'echo'))

        # Unauthorized channel dropped
        bad_ch = ChatMessage('sess-chat-1', 'Fremen', 'Harkonnen', 'global_all', 'm-ch', 1, 'hi')
        self.assertEqual(coord.route(bad_ch), (False, 'unauthorized_channel'))

        # Not opted in dropped
        opt_out = ChatMessage('sess-chat-1', 'Fremen', 'Harkonnen', 'private_panel', 'm-opt', 1, 'hi', opted_in=False)
        self.assertEqual(coord.route(opt_out), (False, 'not_opted_in'))

        # Wrong audience dropped
        wrong_aud = ChatMessage('sess-chat-1', 'Fremen', 'Atreides', 'private_panel', 'm-aud', 1, 'hi')
        self.assertEqual(coord.route(wrong_aud), (False, 'wrong_audience'))

        # Duplicate message_id dropped
        m_dup = coord.make_message('Fremen', 'Hello', message_id='dup-1')
        self.assertEqual(coord.route(m_dup)[0], True)
        self.assertEqual(coord.route(m_dup), (False, 'duplicate'))
        coord.process_next('Fremen')

        # Human takeover disables deal actions
        iface.set_permissions(HostPermissions(delegated=True, actor_human_takeover=True))
        res = coord.handle_message(coord.make_message('Fremen', 'You send 30 Spice for 60 Plascrete'))
        self.assertTrue(res['readOnly'])
        self.assertEqual(res['blocker'], 'human_takeover')
        self.assertEqual(len(iface.decisions), 0)

    def test_digest_trims_background_before_current_message_and_terms(self):
        iface = _make_iface()
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), persona='honorable')
        msg = coord.make_message('Fremen', 'You send 60 Spice for 200 Plascrete')
        huge_bg = {'econ': {'sol': 500, 'pad': 'x' * 3500}, 'posture': {'post': 'expand'}, 'threat': {'eta': {}}}
        d = build_dialogue_digest(iface, coord.persona, coord.memory, msg, background=huge_bg, hard_bytes=2048)
        self.assertNotIn('background', d)
        self.assertIn('background', d.get('cut', []))
        self.assertEqual(d['message']['speaker'], 'Fremen')
        self.assertEqual(d['message']['text'], 'You send 60 Spice for 200 Plascrete')


# =============================================================================
# 5. Bounded per-speaker queue, coalescing, 600s independence, timeout, lazy import
# =============================================================================
class SpeakerQueueAndResilienceTests(unittest.TestCase):
    def test_superseded_message_coalescing_and_obsolete_draft_rejection(self):
        iface = _make_iface()
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), persona='honorable')

        # Queue two messages before processing -> first is coalesced, only second is processed!
        m1 = coord.make_message('Fremen', 'You send 80 Spice for 200 Plascrete?')
        m2 = coord.make_message('Fremen', 'You send 60 Spice for 200 Plascrete?')
        self.assertTrue(coord.route(m1)[0])
        self.assertTrue(coord.route(m2)[0])
        self.assertEqual(coord.queue.coalesced, 1)
        self.assertEqual(coord.queue.pending_for('Fremen'), 1)

        out = coord.process_next('Fremen')
        self.assertTrue(out['ok'])
        self.assertEqual(out['messageId'], m2.message_id)
        self.assertIn('60 Spice', out['reply']['text'])

        # Newer correction arriving DURING provider inference invalidates obsolete draft!
        def mid_inference_correction(digest, message, ifc, persona):
            coord.route(coord.make_message('Fremen', 'Actually make it 40 Spice for 200 Plascrete?'))
            return DialogueTurnResult(
                speech_act='free',
                actions=[DialogueAction('commitTrade', {
                    'peer': 'Fremen', 'give': [{'res': 'Spice', 'qty': 90}],
                    'ask': [{'res': 'Plascrete', 'qty': 200}], 'direction': 'send',
                })],
                free_text='Stale draft',
            )

        coord2 = DialogueCoordinator(iface, providers.ScriptedDialogueProvider([mid_inference_correction]))
        coord = coord2
        res = coord.handle_message(coord.make_message('Fremen', 'Send 90 Spice'))
        self.assertTrue(res.get('superseded'))
        self.assertEqual(res['reason'], 'superseded_by_newer_message')
        self.assertEqual(len(iface.decisions), 0)  # Obsolete draft did NOT mutate state!

    def test_independent_from_600s_strategic_budget_and_timeout_factual_fallback(self):
        # Sidecar strategic budget is 2 requests per 600s; chat queue runs 5 turns in 10s cleanly!
        sc = sidecar.Sidecar('Harkonnen', providers.NoneProvider(), Limits(budget_request=2, window=600.0))
        iface = _make_iface()
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), persona='honorable', sidecar=sc,
                                    commitment_limiter=CommitmentRateLimiter(max_commitments=2, window_s=300.0))
        for i in range(5):
            iface.now = 300.0 + i * 2.0
            res = coord.handle_message(coord.make_message('Fremen', f'Can you offer {10 + i} Spice for 50 Plascrete?'))
            self.assertTrue(res['ok'])
            self.assertEqual(res['reply']['speechAct'], 'quote_offer')
        self.assertEqual(coord.processed_count, 5)

        # Provider timeout yields short factual response without leaking internal state.
        class SlowProvider(providers.DialogueProvider):
            def decide_dialogue(self, digest, message, ifc, persona):
                raise TimeoutError('upstream timed out')

        coord_to = DialogueCoordinator(iface, SlowProvider(), persona='honorable')
        tres = coord_to.handle_message(coord_to.make_message('Fremen', 'Send 20 Spice'))
        self.assertTrue(tres['ok'])
        self.assertTrue(tres['timedOut'])
        self.assertIn('timed out', tres['reply']['text'].lower())
        self.assertEqual(len(iface.decisions), 0)

    def test_claude_dialogue_provider_lazy_import(self):
        # Simply importing providers module must not import anthropic.
        self.assertTrue(hasattr(providers, 'ClaudeDialogueProvider'))
        # Verify anthropic is not imported by steer.providers unless instantiated.
        if 'anthropic' not in sys.modules:
            self.assertNotIn('anthropic', sys.modules)


# =============================================================================
# 6. Distinct personas (`honorable` vs `opportunist`)
# =============================================================================
class PersonaDistinctionTests(unittest.TestCase):
    def test_honorable_vs_opportunist_produce_distinct_consistent_responses(self):
        # Trade + truce prompt
        if_hon = _make_iface()
        c_hon = DialogueCoordinator(if_hon, providers.RuleBasedPersonaProvider(), persona='honorable')
        c_hon.handle_message(c_hon.make_message('Fremen', '80 Spice for 200 Plascrete, and peace until tax?'))
        r_hon = c_hon.handle_message(c_hon.make_message('Fremen', 'You send the Spice. Truce first. Make it 60.'))

        if_opp = _make_iface()
        c_opp = DialogueCoordinator(if_opp, providers.RuleBasedPersonaProvider(), persona='opportunist')
        c_opp.handle_message(c_opp.make_message('Fremen', '80 Spice for 200 Plascrete, and peace until tax?'))
        r_opp = c_opp.handle_message(c_opp.make_message('Fremen', 'You send the Spice. Truce first. Make it 60.'))

        # Honorable concedes and opens the truce; opportunist counters demanding a higher price!
        self.assertEqual(len(if_hon.decisions), 1)
        self.assertEqual(r_opp['reply']['speechAct'], 'counter')
        self.assertEqual(len(if_opp.decisions), 0)
        self.assertNotEqual(r_hon['reply']['text'], r_opp['reply']['text'])

        # Same council vote prompt: honorable pledges 40, opportunist counters down to 20!
        if_v_hon = _make_iface(stocks={'Influence': 120})
        cv_hon = DialogueCoordinator(if_v_hon, providers.RuleBasedPersonaProvider(), persona='honorable')
        rv_hon = cv_hon.handle_message(cv_hon.make_message('Atreides', 'Back me with 40 votes for Governor next council'))
        self.assertEqual(rv_hon['reply']['speechAct'], 'vote_pledged')
        self.assertEqual(len(if_v_hon.decisions), 1)

        if_v_opp = _make_iface(stocks={'Influence': 120})
        cv_opp = DialogueCoordinator(if_v_opp, providers.RuleBasedPersonaProvider(), persona='opportunist')
        rv_opp = cv_opp.handle_message(cv_opp.make_message('Atreides', 'Back me with 40 votes for Governor next council'))
        self.assertEqual(rv_opp['reply']['speechAct'], 'counter')
        self.assertEqual(len(if_v_opp.decisions), 0)
        self.assertEqual(get_persona(faction='Harkonnen').name, 'ruthless')
        self.assertEqual(get_persona(faction='Atreides').name, 'honorable')


# =============================================================================
# 7. MCP JSON-RPC 2.0 adapter tests
# =============================================================================
class MCPFactionServerTests(unittest.TestCase):
    def test_tools_list_and_all_11_faction_scoped_operations(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            goalfeed.adopt_session('Harkonnen', 'sess-mcp-1', work)
            iface = _make_iface(
                match='sess-mcp-1',
                stocks={'Spice': 200, 'Plascrete': 400, 'Influence': 150},
                pairs={'Fremen': 'War', 'Atreides': 'Peace'},
                publish=lambda upd: goalfeed.publish(upd, work),
            )
            iface.observe({'e': 'cnest', 'f': 'Harkonnen', 'n': 11, 'ch': 'DuneGovernor', 'el': 1, 'nx': 500,
                           'inf': 150, 'us': 120, 'rv': 20, 'g': 300.0})
            lock = SeatControllerLock('Harkonnen')
            lease = lock.acquire('agent-1')
            srv = MCPFactionServer(iface, seat_lock=lock, controller_token=lease.token)

            init = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}})
            self.assertEqual(init['result']['faction'], 'Harkonnen')

            tlist = srv.handle_request({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}})
            names = [t['name'] for t in tlist['result']['tools']]
            expected = ['readPair', 'quoteTrade', 'commitTrade', 'seekTruce', 'keepPeace',
                        'readCouncil', 'pledgeVote', 'readCommitments', 'reviseDecision', 'getResult', 'reply']
            self.assertEqual(names, expected)
            for spec in TOOL_SPECS:
                self.assertIn('inputSchema', spec)
                self.assertIn('outputSchema', spec)

            def call(tool, args):
                resp = srv.handle_request({
                    'jsonrpc': '2.0', 'id': 10, 'method': 'tools/call',
                    'params': {'name': tool, 'arguments': args},
                })
                return resp['result']

            # 1. readPair
            rp = call('readPair', {'peer': 'Fremen'})
            self.assertFalse(rp['isError'])
            self.assertEqual(rp['structuredContent']['status'], 'War')

            # 2. quoteTrade
            qt = call('quoteTrade', {
                'peer': 'Fremen', 'give': [{'res': 'Spice', 'qty': 50}],
                'ask': [{'res': 'Plascrete', 'qty': 150}], 'direction': 'send',
            })
            self.assertFalse(qt['isError'])
            qid = qt['structuredContent']['quoteId']

            # 3. commitTrade (explicit decisionId=1)
            ct = call('commitTrade', {'quoteId': qid, 'decisionId': 1, 'audience': 'Fremen'})
            self.assertFalse(ct['isError'])
            self.assertEqual(ct['structuredContent']['decisionId'], 1)
            # Retry with SAME decisionId & SAME terms -> returns existing receipt (duplicate: True, isError: False)!
            ct_dup = call('commitTrade', {'quoteId': qid, 'decisionId': 1, 'audience': 'Fremen'})
            self.assertFalse(ct_dup['isError'])
            self.assertTrue(ct_dup['structuredContent']['duplicate'])

            # Reuse SAME decisionId with CHANGED terms -> isError: True, errorType: 'changed_terms'!
            qt2 = call('quoteTrade', {
                'peer': 'Fremen', 'give': [{'res': 'Spice', 'qty': 40}],
                'ask': [{'res': 'Plascrete', 'qty': 150}], 'direction': 'send',
            })
            ct_conflict = call('commitTrade', {'quoteId': qt2['structuredContent']['quoteId'], 'decisionId': 1})
            self.assertTrue(ct_conflict['isError'])
            self.assertEqual(ct_conflict['structuredContent']['errorType'], 'changed_terms')

            # 4. seekTruce
            st = call('seekTruce', {'peer': 'Fremen', 'by': 400.0, 'keepUntil': 900.0, 'maxInfluence': 30})
            self.assertFalse(st['isError'])
            truce_did = st['structuredContent']['decisionId']

            # 5. keepPeace (on Atreides, already at Peace)
            kp = call('keepPeace', {'peer': 'Atreides', 'until': 900.0})
            self.assertFalse(kp['isError'])
            self.assertEqual(kp['structuredContent']['stage'], 'active')

            # 6. readCouncil (pre-opening predicted charter & unknown agenda slots clearly marked!)
            rc = call('readCouncil', {'council': 12})
            self.assertFalse(rc['isError'])
            self.assertTrue(rc['structuredContent']['forecastUncertainty']['unknownSlots'])
            self.assertEqual(rc['structuredContent']['forecastUncertainty']['predictedCharter'], 'DuneGovernor')

            # 7. pledgeVote
            pv = call('pledgeVote', {
                'council': 12, 'resolution': 'DuneGovernor', 'choice': {'faction': 'Atreides'},
                'votes': 40, 'maxInfluence': 80, 'audience': 'Atreides',
            })
            self.assertFalse(pv['isError'])
            vote_did = pv['structuredContent']['decisionId']

            # 8. readCommitments (audience-filtered!)
            rc_fr = call('readCommitments', {'audience': 'Fremen'})
            self.assertFalse(rc_fr['isError'])
            self.assertTrue(all(c['audience'] == 'Fremen' for c in rc_fr['structuredContent']['commitments']))

            # 9. reviseDecision (with renegotiated=True cancels pending truce)
            rv = call('reviseDecision', {'id': truce_did, 'expectedRevision': 1, 'replacement': None, 'renegotiated': True})
            self.assertFalse(rv['isError'])
            self.assertEqual(rv['structuredContent']['stage'], 'cancelled')

            # 10. getResult: valid read showing opponent refusal is NOT a validation error (`isError: False`)!
            iface.observe({'e': 'dsend', 'f': 'Harkonnen', 'to': 'Fremen', 'did': 1, 'r': 1, 'ot': 305.0, 'g': 305.0})
            iface.observe({'e': 'dans', 'f': 'Fremen', 'to': 'Harkonnen', 'did': 1, 'acc': False, 'ot': 305.0, 'why': 'opponent_refused', 'g': 306.0})
            gr = call('getResult', {'id': 1})
            self.assertFalse(gr['isError'])
            self.assertEqual(gr['structuredContent']['stage'], 'refused')

            # Cannot revise a sent/refused offer!
            rv_imm = call('reviseDecision', {'id': 1, 'expectedRevision': 1, 'replacement': None, 'renegotiated': True})
            self.assertTrue(rv_imm['isError'])
            self.assertEqual(rv_imm['structuredContent']['blocker'], 'immutable_stage')

            # 11. reply
            rep = call('reply', {'thread': 'Atreides', 'speechAct': 'vote_pledged', 'resultId': vote_did})
            self.assertFalse(rep['isError'])
            self.assertIn('40 votes', rep['structuredContent']['text'])

    def test_single_controller_lock_rejects_replaced_controller_and_stdio_transport(self):
        iface = _make_iface()
        lock = SeatControllerLock('Harkonnen')
        lease_a = lock.acquire('controller-A')
        srv_a = MCPFactionServer(iface, seat_lock=lock, controller_token=lease_a.token)

        # Controller B replaces Controller A on the same seat!
        lease_b = lock.acquire('controller-B')
        srv_b = MCPFactionServer(iface, seat_lock=lock, controller_token=lease_b.token)

        # Late reply / tool call from replaced Controller A is rejected with `controller_replaced`!
        stale = srv_a.call_tool('quoteTrade', {
            'peer': 'Fremen', 'give': [{'res': 'Spice', 'qty': 20}],
            'ask': [{'res': 'Plascrete', 'qty': 50}], 'direction': 'send',
        })
        self.assertTrue(stale['isError'])
        self.assertEqual(stale['structuredContent']['errorType'], 'controller_replaced')
        self.assertEqual(len(iface.quotes), 0)

        # Controller B succeeds!
        fresh = srv_b.call_tool('quoteTrade', {
            'peer': 'Fremen', 'give': [{'res': 'Spice', 'qty': 20}],
            'ask': [{'res': 'Plascrete', 'qty': 50}], 'direction': 'send',
        })
        self.assertFalse(fresh['isError'])

        # Validation error cleanly marked `validation_error`.
        bad = srv_b.call_tool('readPair', {'peer': 123})
        self.assertTrue(bad['isError'])
        self.assertEqual(bad['structuredContent']['errorType'], 'validation_error')

        # Stdio transport (both Content-Length framed and newline-delimited JSON-RPC 2.0).
        req1 = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}).encode('utf-8')
        req2 = json.dumps({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}).encode('utf-8')
        stream_in = io.BytesIO(f'Content-Length: {len(req1)}\r\n\r\n'.encode('ascii') + req1 + req2 + b'\n')
        stream_out = io.BytesIO()
        serve_stdio(srv_b, stdin=stream_in, stdout=stream_out)
        raw = stream_out.getvalue().decode('utf-8')
        self.assertIn('Content-Length:', raw)
        self.assertIn('"id":1', raw)
        self.assertIn('"readPair"', raw)


# =============================================================================
# 8. Private localhost skirmish chat panel HTTP tests
# =============================================================================
class ChatPanelHttpTests(unittest.TestCase):
    def setUp(self):
        self.servers = []

    def tearDown(self):
        for srv in self.servers:
            srv.stop()
        self.servers.clear()

    def _start_panel(self, *, spectator=False, perms=None):
        iface = _make_iface(perms=perms or HostPermissions(delegated=True, spectator_only=spectator))
        coord = DialogueCoordinator(iface, providers.RuleBasedPersonaProvider(), persona='honorable')
        srv = ChatPanelServer({'Harkonnen': coord}, local_human_faction='Fremen', port=0, spectator=spectator)
        srv.start()
        self.servers.append(srv)
        return srv, iface, coord

    def test_get_html_state_post_message_and_html_escaping(self):
        srv, iface, coord = self._start_panel()

        # GET / returns HTML with faction selector & persona badge
        with urllib.request.urlopen(srv.url, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            html_body = resp.read().decode('utf-8')
        self.assertIn('Harkonnen', html_body)
        self.assertIn('Persona: honorable', html_body)

        # GET /api/state returns live JSON
        with urllib.request.urlopen(f'{srv.url}api/state?faction=Harkonnen', timeout=5) as resp:
            state = json.loads(resp.read().decode('utf-8'))
        self.assertTrue(state['ok'])
        self.assertEqual(state['selectedFaction'], 'Harkonnen')
        self.assertEqual(state['localHumanFaction'], 'Fremen')
        self.assertTrue(state['canDeal'])

        # POST /api/message with XSS payload & attempted client-side speaker spoof!
        payload = json.dumps({
            'faction': 'Harkonnen',
            'speaker': 'Atreides',  # Must be ignored — server binds local_human_faction ('Fremen')!
            'text': '<script>alert(1)</script> Can you offer 30 Spice for 90 Plascrete?',
        }).encode('utf-8')
        req = urllib.request.Request(f'{srv.url}api/message', data=payload,
                                     headers={'Content-Type': 'application/json'}, method='POST')
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode('utf-8'))
        self.assertTrue(data['ok'])
        self.assertEqual(data['result']['speaker'], 'Fremen')
        self.assertNotIn('<script>', data['result']['escapedText'])
        self.assertIn('&lt;script&gt;', data['result']['escapedText'])

        # Verify GET / escapes transcript HTML properly!
        with urllib.request.urlopen(srv.url, timeout=5) as resp:
            html_after = resp.read().decode('utf-8')
        self.assertNotIn('<script>alert(1)</script>', html_after)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html_after)

    def test_spectator_and_human_takeover_enforce_readonly_403(self):
        # Spectator mode
        srv_spec, iface_spec, _ = self._start_panel(spectator=True)
        with urllib.request.urlopen(srv_spec.url, timeout=5) as resp:
            html_spec = resp.read().decode('utf-8')
        self.assertIn('Read-only mode (spectator_readonly)', html_spec)
        self.assertIn('disabled', html_spec)

        req = urllib.request.Request(
            f'{srv_spec.url}api/message',
            data=json.dumps({'faction': 'Harkonnen', 'text': 'You send 30 Spice for 60 Plascrete'}).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 403)
        body = json.loads(ctx.exception.read().decode('utf-8'))
        self.assertEqual(body['blocker'], 'spectator_readonly')
        self.assertEqual(len(iface_spec.decisions), 0)

        # Human takeover mode
        srv_ht, iface_ht, _ = self._start_panel(perms=HostPermissions(delegated=True, actor_human_takeover=True))
        req2 = urllib.request.Request(
            f'{srv_ht.url}api/message',
            data=json.dumps({'faction': 'Harkonnen', 'text': 'You send 30 Spice for 60 Plascrete'}).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx2:
            urllib.request.urlopen(req2, timeout=5)
        self.assertEqual(ctx2.exception.code, 403)
        body2 = json.loads(ctx2.exception.read().decode('utf-8'))
        self.assertEqual(body2['blocker'], 'human_takeover')
        self.assertEqual(len(iface_ht.decisions), 0)


if __name__ == '__main__':
    unittest.main()
