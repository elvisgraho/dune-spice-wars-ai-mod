"""Chat routing, bounded per-speaker queue, and DialogueCoordinator (LLM-STEERING.md §5).

Key invariants:
- Match, speaker, audience, channel, message_id, and thread_rev are bound OUTSIDE player text.
- Only opted-in visible messages addressed to this faction on authorized channels are routed;
  echoes, duplicates, and unauthorized channels are dropped.
- Display text is HTML-escaped; raw logs, player IDs, and other audiences' private threads
  never cross audience boundaries.
- Bounded per-speaker queue is independent of strategic dwell and the 600 s strategic budget,
  coalesces superseded messages via `conversation_rev`, and rate-limits costly commitments
  separately.
- Strategic reasoning (`DialogueTurnResult.private_reasoning`) is kept strictly private and
  never emitted to chat.
"""
from __future__ import annotations

import copy
import html
import json
import re
import time
from collections import Counter, deque
from dataclasses import dataclass, field

from steer.interface import FactionInterface, PEACEFUL_STATUSES
from steer.personas import DialogueMemory, Persona, VoteObligation, get_persona

ALLOWED_CHANNELS = frozenset({'private_panel', 'direct', 'diplomacy'})
KNOWN_FACTIONS = ('Atreides', 'Harkonnen', 'Smugglers', 'Fremen', 'Corrino', 'Ecaz', 'Vernius')

_SPOOF_RE = re.compile(
    r'\b(?:i\s+am|this\s+is|speaking\s+as|speaking\s+for|on\s+behalf\s+of|from)\s+'
    r'(?:house\s+)?(atreides|harkonnen|smugglers|fremen|corrino|ecaz|vernius)\b',
    re.IGNORECASE,
)

_CONTROL_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def escape_display_text(text: str) -> str:
    """Escape HTML and strip unsafe control characters from display text."""
    cleaned = _CONTROL_RE.sub('', str(text or ''))
    return html.escape(cleaned, quote=True)


def detect_speaker_spoof(speaker: str, text: str) -> str | None:
    """Return the falsely claimed faction name if `text` claims to be a different faction than `speaker`."""
    m = _SPOOF_RE.search(str(text or ''))
    if not m:
        return None
    claimed = m.group(1).strip().lower()
    for fac in KNOWN_FACTIONS:
        if fac.lower() == claimed:
            if fac != speaker:
                return fac
            return None
    return None


@dataclass(frozen=True)
class ChatMessage:
    """Immutable chat envelope with identity & routing metadata bound outside player text."""
    match: str
    speaker: str
    audience: str
    channel: str
    message_id: str
    thread_rev: int
    text: str
    g: float = 0.0
    wall_ts: float = field(default_factory=time.time)
    opted_in: bool = True
    is_echo: bool = False
    is_spectator: bool = False

    @property
    def escaped_text(self) -> str:
        return escape_display_text(self.text)


@dataclass
class DialogueAction:
    """One structured interface operation requested by a dialogue provider."""
    op: str            # quoteTrade | commitTrade | seekTruce | keepPeace | pledgeVote | reviseDecision | deferConditionalTrade
    params: dict = field(default_factory=dict)


@dataclass
class DialogueTurnResult:
    """Structured output of a dialogue provider turn.

    `private_reasoning` is strictly internal (audit/debug only) and is NEVER sent to chat.
    """
    speech_act: str = 'free'
    tone: str = 'neutral'
    free_text: str = ''
    actions: list[DialogueAction] = field(default_factory=list)
    result_ref: str | int | None = None    # 'last' | 'truce' | 'trade' | 'quote' | 'vote' | explicit id
    negotiation_patch: dict = field(default_factory=dict)
    private_reasoning: str = ''


class CommitmentRateLimiter:
    """Separate rate limiter for costly commitments (independent of strategic 600 s request budget)."""

    def __init__(self, max_commitments: int = 4, window_s: float = 300.0):
        self.max_commitments = max_commitments
        self.window_s = window_s
        self.timestamps: deque[float] = deque()

    def _prune(self, now: float):
        cutoff = now - self.window_s
        while self.timestamps and self.timestamps[0] <= cutoff:
            self.timestamps.popleft()

    def allow(self, now: float) -> bool:
        self._prune(now)
        return len(self.timestamps) < self.max_commitments

    def record(self, now: float):
        self._prune(now)
        self.timestamps.append(float(now))

    def remaining(self, now: float) -> int:
        self._prune(now)
        return max(0, self.max_commitments - len(self.timestamps))

    def reset(self):
        self.timestamps.clear()


class SpeakerQueue:
    """Bounded per-speaker chat queue that coalesces superseded messages."""

    def __init__(self, max_per_speaker: int = 8, max_total: int = 32, dedup_cap: int = 512):
        self.max_per_speaker = max_per_speaker
        self.max_total = max_total
        self.dedup_cap = dedup_cap
        self._by_speaker: dict[str, deque[ChatMessage]] = {}
        self._order: deque[str] = deque()
        self._seen_ids: deque[str] = deque()
        self._seen_set: set[str] = set()
        self.coalesced: int = 0
        self.dropped: Counter = Counter()

    def reset(self):
        self._by_speaker.clear()
        self._order.clear()
        self._seen_ids.clear()
        self._seen_set.clear()

    def seen_message(self, message_id: str) -> bool:
        return message_id in self._seen_set

    def _mark_seen(self, message_id: str):
        if message_id in self._seen_set:
            return
        if len(self._seen_ids) >= self.dedup_cap:
            oldest = self._seen_ids.popleft()
            self._seen_set.discard(oldest)
        self._seen_ids.append(message_id)
        self._seen_set.add(message_id)

    def total_queued(self) -> int:
        return sum(len(q) for q in self._by_speaker.values())

    def push(self, msg: ChatMessage, *, coalesce: bool = True) -> tuple[bool, str, int]:
        """Enqueue `msg`. Returns (accepted, reason, coalesced_count)."""
        if self.seen_message(msg.message_id):
            self.dropped['duplicate'] += 1
            return False, 'duplicate', 0
        self._mark_seen(msg.message_id)

        q = self._by_speaker.setdefault(msg.speaker, deque())
        coalesced_here = 0
        if coalesce and q:
            # Coalesce superseded earlier messages from the same speaker so corrections replace stale drafts.
            coalesced_here = len(q)
            self.coalesced += coalesced_here
            q.clear()
        elif len(q) >= self.max_per_speaker:
            q.popleft()
            self.dropped['speaker_cap'] += 1

        while self.total_queued() >= self.max_total and self._order:
            victim = self._order.popleft()
            vq = self._by_speaker.get(victim)
            if vq:
                vq.popleft()
                self.dropped['global_cap'] += 1
                if vq:
                    self._order.append(victim)
                else:
                    self._by_speaker.pop(victim, None)

        q.append(msg)
        if msg.speaker not in self._order:
            self._order.append(msg.speaker)
        return True, 'ok', coalesced_here

    def pop_next(self, speaker: str | None = None) -> ChatMessage | None:
        if speaker is not None:
            q = self._by_speaker.get(speaker)
            if not q:
                return None
            msg = q.popleft()
            if not q:
                self._by_speaker.pop(speaker, None)
                try:
                    self._order.remove(speaker)
                except ValueError:
                    pass
            return msg
        while self._order:
            sp = self._order.popleft()
            q = self._by_speaker.get(sp)
            if q:
                msg = q.popleft()
                if q:
                    self._order.append(sp)
                else:
                    self._by_speaker.pop(sp, None)
                return msg
            self._by_speaker.pop(sp, None)
        return None

    def pending_for(self, speaker: str) -> int:
        return len(self._by_speaker.get(speaker, ()))


def _json_bytes(obj) -> int:
    return len(json.dumps(obj, separators=(',', ':'), sort_keys=True).encode('utf-8'))


def build_dialogue_digest(iface: FactionInterface, persona: Persona, memory: DialogueMemory,
                          msg: ChatMessage, *, background: dict | None = None,
                          hard_bytes: int = 4096) -> dict:
    """Build a priority-ordered dialogue digest for `msg`.

    Reserves space for: current message, exact active negotiation terms, live relationship,
    council conditions, affordable actions, and audience-filtered commitments.
    Trims `background` first, then older dialogue history. Never includes raw logs,
    player IDs, or private conversations from other audiences.
    """
    spoof = detect_speaker_spoof(msg.speaker, msg.text)
    pair_view = iface.readPair(msg.speaker)
    council_view = iface.readCouncil()
    comm_view = iface.readCommitments(audience=msg.speaker)
    mem_view = memory.audience_view(msg.speaker, limit=6)
    neg = memory.pair(msg.speaker).negotiation

    d = {
        'faction': iface.faction,
        'match': iface.match,
        'g': round(iface.now, 2),
        'message': {
            'speaker': msg.speaker,
            'channel': msg.channel,
            'messageId': msg.message_id,
            'threadRev': msg.thread_rev,
            'text': msg.escaped_text,
            **({'spoofClaim': spoof} if spoof else {}),
        },
        'negotiation': neg.view() if neg else None,
        'pair': {
            'peer': pair_view.get('peer'),
            'status': pair_view.get('status'),
            'revision': pair_view.get('revision'),
            'supportedActions': pair_view.get('supportedActions', []),
            'canDeal': pair_view.get('canDeal', False),
            'blocker': pair_view.get('blocker', ''),
            'taxNextG': pair_view.get('taxNextG'),
            'remainingLimits': pair_view.get('remainingLimits', {}),
        },
        'council': {
            'council': council_view.get('council'),
            'phase': council_view.get('phase'),
            'deadline': council_view.get('deadline'),
            'proposals': council_view.get('proposals', []),
            'forecastUncertainty': council_view.get('forecastUncertainty'),
            'budget': council_view.get('budget'),
            'existingPledge': council_view.get('existingPledge'),
        },
        'commitments': comm_view.get('commitments', []),
        'persona': persona.prompt_view(),
        'memory': mem_view,
    }
    if background:
        # Keep only sanitized strategic summary fields (never raw logs or player IDs).
        d['background'] = {
            k: copy.deepcopy(background[k])
            for k in ('econ', 'posture', 'threat', 'losses')
            if k in background
        }

    # Trim background FIRST, then older dialogue memory, preserving current message & exact terms.
    cut = []
    if _json_bytes(d) > hard_bytes and 'background' in d:
        d.pop('background', None)
        cut.append('background')
    if _json_bytes(d) > hard_bytes and d.get('memory', {}).get('recentDialogue'):
        d['memory']['recentDialogue'] = d['memory']['recentDialogue'][-2:]
        cut.append('recentDialogue')
    if _json_bytes(d) > hard_bytes and d.get('memory', {}).get('pairMemory'):
        d['memory']['pairMemory']['offers'] = d['memory']['pairMemory'].get('offers', [])[-2:]
        cut.append('pairOffers')
    if _json_bytes(d) > hard_bytes and 'council' in d:
        d['council'] = {'council': d['council'].get('council'), 'phase': d['council'].get('phase')}
        cut.append('councilDetails')
    if cut:
        d['cut'] = cut
    return d


@dataclass
class ConditionalTradeFollowup:
    peer: str
    audience: str
    truce_decision_id: int
    give: list[dict]
    ask: list[dict]
    direction: str = 'send'
    style: str = 'Normal'
    treaties: list[str] = field(default_factory=list)
    active: bool = True
    trade_decision_id: int | None = None
    resolution_note: str = ''


class DialogueCoordinator:
    """Routes player chat, manages bounded speaker queues, runs dialogue providers, and grounds every reply."""

    def __init__(self, iface: FactionInterface, provider, *, persona: Persona | str | None = None,
                 sidecar=None, drain=None, commitment_limiter: CommitmentRateLimiter | None = None,
                 timeout_s: float = 15.0):
        self.iface = iface
        self.provider = provider
        self.persona = persona if isinstance(persona, Persona) else get_persona(persona, iface.faction)
        self.sidecar = sidecar
        self.drain = drain
        self.memory = DialogueMemory(iface.faction)
        self.queue = SpeakerQueue()
        self.commitment_limiter = commitment_limiter or CommitmentRateLimiter()
        self.timeout_s = float(timeout_s)
        self.conversation_rev: int = 0
        self.thread_revs: dict[str, int] = {}
        self.conditional_trades: list[ConditionalTradeFollowup] = []
        self.pending_notifications: dict[str, list[dict]] = {}
        self.dropped: Counter = Counter()
        self.processed_count: int = 0
        self.timeout_count: int = 0
        self.superseded_drafts: int = 0
        self.private_reasoning_log: list[dict] = []

    def set_persona(self, persona: Persona | str):
        self.persona = persona if isinstance(persona, Persona) else get_persona(persona, self.iface.faction)

    def _bump_conv_rev(self, reason: str = '') -> int:
        self.conversation_rev += 1
        if self.sidecar is not None and hasattr(self.sidecar, 'bump_conversation_rev'):
            self.sidecar.bump_conversation_rev(reason)
        return self.conversation_rev

    def next_thread_rev(self, speaker: str) -> int:
        self.thread_revs[speaker] = self.thread_revs.get(speaker, 0) + 1
        return self.thread_revs[speaker]

    def make_message(self, speaker: str, text: str, *, channel: str = 'private_panel',
                     message_id: str | None = None, opted_in: bool = True,
                     is_echo: bool = False, is_spectator: bool = False,
                     match: str | None = None) -> ChatMessage:
        rev = self.next_thread_rev(speaker)
        mid = message_id or f'msg-{speaker}-{rev}-{int(self.iface.now * 100)}'
        return ChatMessage(
            match=self.iface.match or '' if match is None else match,
            speaker=speaker,
            audience=self.iface.faction,
            channel=channel,
            message_id=mid,
            thread_rev=rev,
            text=text,
            g=self.iface.now,
            opted_in=opted_in,
            is_echo=is_echo,
            is_spectator=is_spectator,
        )

    # ---- routing & admission
    def route(self, msg: ChatMessage) -> tuple[bool, str]:
        """Validate envelope routing outside player text and enqueue into bounded per-speaker queue."""
        if not isinstance(msg, ChatMessage):
            self.dropped['invalid_message'] += 1
            return False, 'invalid_message'
        if not msg.opted_in:
            self.dropped['not_opted_in'] += 1
            return False, 'not_opted_in'
        if msg.is_echo or msg.speaker == self.iface.faction:
            self.dropped['echo'] += 1
            return False, 'echo'
        if not msg.speaker or not isinstance(msg.speaker, str):
            self.dropped['invalid_speaker'] += 1
            return False, 'invalid_speaker'
        if msg.audience != self.iface.faction:
            self.dropped['wrong_audience'] += 1
            return False, 'wrong_audience'
        if msg.channel not in ALLOWED_CHANNELS:
            self.dropped['unauthorized_channel'] += 1
            return False, 'unauthorized_channel'
        if self.iface.match and msg.match and msg.match != self.iface.match:
            self.dropped['wrong_match'] += 1
            return False, 'wrong_match'
        if self.iface.match and not msg.match:
            self.dropped['missing_match'] += 1
            return False, 'missing_match'

        had_pending = self.queue.pending_for(msg.speaker) > 0
        ok, reason, coalesced = self.queue.push(msg, coalesce=True)
        if not ok:
            self.dropped[reason] += 1
            return False, reason
        if had_pending or coalesced > 0:
            self._bump_conv_rev(f'superseded:{msg.speaker}:{msg.message_id}')
        else:
            # New incoming message from an active speaker also advances conversation_rev if a draft is running.
            self._bump_conv_rev(f'message:{msg.speaker}:{msg.message_id}')
        return True, 'queued'

    # ---- game row reconciliation (conditional trades, betrayals, session reset)
    def on_game_row(self, row: dict) -> list[dict]:
        """Observe a normalized game row, update interface state, and trigger conditional follow-ups."""
        prev_match = self.iface.match
        notices = self.iface.observe(row)
        if self.iface.match != prev_match and prev_match is not None:
            # Session switch: clear transient chat state & unverified drafts.
            self.memory.reset()
            self.queue.reset()
            self.commitment_limiter.reset()
            self.conditional_trades.clear()
            self.pending_notifications.clear()
            self.thread_revs.clear()
            self._bump_conv_rev('session_switch')
            return notices

        emitted: list[dict] = []
        for notice in notices:
            nkind = notice.get('kind')
            if nkind == 'peace_active':
                emitted.extend(self._handle_peace_activated(notice['peer'], notice['decisionId']))
            elif nkind == 'peace_betrayed':
                emitted.extend(self._handle_peace_betrayed(notice))
            elif nkind in ('trade_refused', 'trade_verified', 'trade_sent'):
                did = notice.get('decisionId')
                peer = notice.get('peer')
                if peer and did:
                    self.memory.record_offer(peer, {'decisionId': did, 'stage': nkind.replace('trade_', ''), 'g': self.iface.now})
            elif nkind == 'vote_inapplicable':
                self.memory.update_vote_stage(notice['decisionId'], 'inapplicable')
            elif nkind.startswith('decision_'):
                did = notice.get('decisionId')
                stage = notice.get('stage')
                if did and stage:
                    self.memory.update_vote_stage(did, stage)
                    if stage == 'refused':
                        # If a truce was refused, cancel any conditional trade waiting on it!
                        for ct in self.conditional_trades:
                            if ct.active and ct.truce_decision_id == did:
                                ct.active = False
                                ct.resolution_note = 'truce_refused_no_conditional_trade_sent'
                                pm = self.memory.pair(ct.peer)
                                if pm.negotiation:
                                    pm.negotiation.stage = 'declined'
                                emitted.append({'kind': 'conditional_trade_cancelled', 'peer': ct.peer,
                                                'reason': 'truce_refused', 'truceDecisionId': did})
        return notices + emitted

    def _handle_peace_activated(self, peer: str, truce_did: int) -> list[dict]:
        out: list[dict] = []
        rec = self.iface.decisions.get(truce_did)
        if rec:
            self.memory.record_promise(peer, rec.commitment_view())
            reply = self.iface.reply(peer, 'peace_active', resultId=truce_did, tone=self.persona.tone)
            if reply.get('ok'):
                self._append_bot_message(peer, reply)
                out.append({'kind': 'grounded_reply', 'peer': peer, 'reply': reply})

        # Recheck any conditional trade waiting on this truce!
        for ct in self.conditional_trades:
            if not ct.active or ct.peer != peer or ct.truce_decision_id != truce_did:
                continue
            ct.active = False
            qres = self.iface.quoteTrade(ct.peer, ct.give, ct.ask, direction=ct.direction,
                                         style=ct.style, treaties=ct.treaties)
            if not qres.get('ok'):
                # Stock is gone or blocker hit: report plainly and KEEP the truce!
                ct.resolution_note = f'blocked:{qres.get("blocker")}'
                reason = qres.get('reason', qres.get('blocker', 'insufficient_funds'))
                note_reply = self.iface.reply(
                    ct.audience, 'free', tone=self.persona.tone,
                    freeText=f'Our truce stands, but I cannot send the conditional trade: {reason}.',
                )
                if note_reply.get('ok'):
                    self._append_bot_message(ct.audience, note_reply)
                out.append({'kind': 'conditional_trade_blocked', 'peer': peer, 'blocker': qres.get('blocker'),
                            'reason': reason, 'truceKept': True, 'reply': note_reply})
                continue

            cres = self.iface.commitTrade(quoteId=qres['quoteId'], audience=ct.audience)
            if cres.get('ok'):
                ct.trade_decision_id = cres['decisionId']
                ct.resolution_note = 'committed'
                pm = self.memory.pair(peer)
                if pm.negotiation:
                    pm.negotiation.pending_trade_did = cres['decisionId']
                    pm.negotiation.stage = 'trade_pending'
                self.memory.record_offer(peer, {'decisionId': cres['decisionId'], 'stage': cres['stage'],
                                                'give': ct.give, 'ask': ct.ask, 'g': self.iface.now})
                out.append({'kind': 'conditional_trade_committed', 'peer': peer,
                            'decisionId': cres['decisionId'], 'stage': cres['stage']})
            else:
                ct.resolution_note = f'commit_failed:{cres.get("blocker")}'
                out.append({'kind': 'conditional_trade_blocked', 'peer': peer, 'blocker': cres.get('blocker'),
                            'reason': cres.get('reason', ''), 'truceKept': True})
        return out

    def _handle_peace_betrayed(self, notice: dict) -> list[dict]:
        peer = notice['peer']
        did = notice['decisionId']
        self.memory.record_betrayal(peer, notice)
        # Cancel any pending conditional trade on that pair.
        for ct in self.conditional_trades:
            if ct.active and ct.peer == peer:
                ct.active = False
                ct.resolution_note = 'peace_betrayed'
        cause = notice.get('cause', 'breach')
        initiator = notice.get('initiator', 'unknown')
        explanation = self.iface.reply(
            peer, 'explain_breach', resultId=did, tone=self.persona.tone,
            freeText=f'Our peace was broken ({cause}, initiated by {initiator}); we are defending immediately.',
        )
        if explanation.get('ok'):
            self._append_bot_message(peer, explanation)
            self.pending_notifications.setdefault(peer, []).append(explanation)
        return [{'kind': 'breach_explained', 'peer': peer, 'decisionId': did, 'reply': explanation}]

    def _append_bot_message(self, audience: str, reply: dict):
        text = reply.get('text', '')
        self.memory.append_message(
            audience,
            role='assistant',
            speaker=self.iface.faction,
            text=text,
            escaped_text=escape_display_text(text),
            g=self.iface.now,
            message_id=f'bot-{self.iface.faction}-{audience}-{int(self.iface.now * 100)}-{self.processed_count}',
            thread_rev=self.thread_revs.get(audience, 0),
            speech_act=reply.get('speechAct', ''),
            result_id=reply.get('resultId'),
            stage=reply.get('stage', ''),
        )

    # ---- processing messages
    def handle_message(self, msg: ChatMessage, *, background: dict | None = None) -> dict:
        """Convenience: route `msg` and immediately process it if accepted."""
        ok, reason = self.route(msg)
        if not ok:
            return {'ok': False, 'dropped': True, 'reason': reason}
        return self.process_next(speaker=msg.speaker, background=background)

    def process_next(self, speaker: str | None = None, *, background: dict | None = None) -> dict:
        """Pop and process the next queued message with post-inference revalidation and grounded rendering."""
        msg = self.queue.pop_next(speaker)
        if msg is None:
            return {'ok': False, 'empty': True, 'reason': 'no_queued_messages'}

        # Record inbound player message in audience-scoped memory.
        self.memory.append_message(
            msg.speaker,
            role='user',
            speaker=msg.speaker,
            text=msg.text,
            escaped_text=msg.escaped_text,
            g=msg.g,
            message_id=msg.message_id,
            thread_rev=msg.thread_rev,
        )

        # Spectator or human takeover disables all deal actions cleanly.
        can_deal, perm_blocker = self.iface.permissions.can_deal()
        if msg.is_spectator or not can_deal:
            blocker = 'spectator_readonly' if msg.is_spectator else perm_blocker
            reply = self.iface.reply(
                msg.speaker, 'free', tone=self.persona.tone,
                freeText=f'Deal actions are currently disabled ({blocker}); read-only status only.',
            )
            self._append_bot_message(msg.speaker, reply)
            self.processed_count += 1
            return {'ok': True, 'readOnly': True, 'blocker': blocker, 'reply': reply, 'actions': []}

        if background is None and self.sidecar is not None and hasattr(self.sidecar, 'builder'):
            if hasattr(self.sidecar.builder, 'dialogue_context'):
                background = self.sidecar.builder.dialogue_context(msg.speaker)

        digest = build_dialogue_digest(self.iface, self.persona, self.memory, msg, background=background)
        snap_match = self.iface.match
        snap_conv_rev = self.conversation_rev
        snap_policy_rev = self.iface.permissions.policy_rev

        # Run provider inference with timeout protection (never leaks private reasoning).
        t0 = time.monotonic()
        try:
            turn = self.provider.decide_dialogue(digest, msg, self.iface, self.persona)
            elapsed = time.monotonic() - t0
            if elapsed > self.timeout_s:
                raise TimeoutError(f'dialogue inference exceeded {self.timeout_s}s ({elapsed:.2f}s)')
        except TimeoutError:
            self.timeout_count += 1
            fallback = self.iface.reply(
                msg.speaker, 'free', tone='terse',
                freeText='Response timed out; no deal or commitment was changed.',
            )
            self._append_bot_message(msg.speaker, fallback)
            self.processed_count += 1
            return {'ok': True, 'timedOut': True, 'reply': fallback, 'actions': []}
        except Exception:
            fallback = self.iface.reply(
                msg.speaker, 'free', tone='terse',
                freeText='Unable to evaluate that request right now; no commitment was made.',
            )
            self._append_bot_message(msg.speaker, fallback)
            self.processed_count += 1
            return {'ok': True, 'providerError': True, 'reply': fallback, 'actions': []}

        # Keep reading live game events arriving during inference!
        if self.drain is not None:
            self.drain()

        # Store private reasoning internally ONLY (never sent to chat or external audiences).
        if getattr(turn, 'private_reasoning', ''):
            self.private_reasoning_log.append({
                'messageId': msg.message_id,
                'speaker': msg.speaker,
                'g': self.iface.now,
                'reasoning': turn.private_reasoning,
            })

        # Post-inference revalidation: session change, superseded message, pause, takeover, or policy change!
        if self.iface.match != snap_match:
            self.superseded_drafts += 1
            return {'ok': False, 'superseded': True, 'reason': 'session_changed'}
        if self.conversation_rev != snap_conv_rev or self.queue.pending_for(msg.speaker) > 0:
            self.superseded_drafts += 1
            return {'ok': False, 'superseded': True, 'reason': 'superseded_by_newer_message'}
        if self.iface.paused:
            reply = self.iface.reply(msg.speaker, 'free', tone='terse',
                                     freeText='The match is paused; no deal action was taken.')
            self._append_bot_message(msg.speaker, reply)
            return {'ok': True, 'paused': True, 'reply': reply, 'actions': []}
        can_deal_now, blocker_now = self.iface.permissions.can_deal()
        if not can_deal_now:
            reply = self.iface.reply(msg.speaker, 'free', tone='terse',
                                     freeText=f'Control changed ({blocker_now}); no deal action was taken.')
            self._append_bot_message(msg.speaker, reply)
            return {'ok': True, 'readOnly': True, 'blocker': blocker_now, 'reply': reply, 'actions': []}
        if self.iface.permissions.policy_rev != snap_policy_rev:
            self.superseded_drafts += 1
            reply = self.iface.reply(msg.speaker, 'free', tone='terse',
                                     freeText='Host permissions changed during review; please confirm your request.')
            self._append_bot_message(msg.speaker, reply)
            return {'ok': True, 'policyChanged': True, 'reply': reply, 'actions': []}

        # Apply structured negotiation patch to pair memory.
        if turn.negotiation_patch:
            neg = self.memory.pair(msg.speaker).ensure_negotiation()
            neg.draft_rev = self.conversation_rev
            for k, v in turn.negotiation_patch.items():
                if hasattr(neg, k):
                    setattr(neg, k, copy.deepcopy(v))

        # Execute requested interface actions through FactionInterface.
        action_results = []
        refs: dict[str, object] = {}
        for act in turn.actions:
            res = self._execute_action(act, msg.speaker, refs)
            action_results.append({'op': act.op, 'result': res})
            if res.get('ok'):
                if act.op == 'quoteTrade':
                    refs['quote'] = res['quoteId']
                    refs['last'] = res['quoteId']
                    self.memory.record_offer(msg.speaker, {'quoteId': res['quoteId'], 'stage': 'quoted',
                                                           'give': res.get('give'), 'ask': res.get('ask'), 'g': self.iface.now})
                elif act.op == 'commitTrade':
                    refs['trade'] = res['decisionId']
                    refs['last'] = res['decisionId']
                    self.memory.record_offer(msg.speaker, {'decisionId': res['decisionId'], 'stage': res['stage'], 'g': self.iface.now})
                elif act.op in ('seekTruce', 'keepPeace'):
                    refs['truce'] = res['decisionId']
                    refs['last'] = res['decisionId']
                    rec = self.iface.decisions.get(res['decisionId'])
                    if rec:
                        self.memory.record_promise(msg.speaker, rec.commitment_view())
                elif act.op == 'pledgeVote':
                    refs['vote'] = res['decisionId']
                    refs['last'] = res['decisionId']
                    rec = self.iface.decisions.get(res['decisionId'])
                    if rec:
                        self.memory.record_vote_obligation(VoteObligation(
                            council=rec.action['council'],
                            decision_id=rec.decision_id,
                            audience=msg.speaker,
                            resolution=rec.action['resolution'],
                            choice=rec.action['choice'],
                            votes=rec.action['votes'],
                            max_influence=rec.action['maxInfluence'],
                            stage=rec.stage,
                        ))

        # Resolve grounded resultId for reply rendering.
        result_id = turn.result_ref
        if isinstance(result_id, str) and result_id in refs:
            result_id = refs[result_id]
        elif result_id == 'last':
            result_id = refs.get('last')

        tone = turn.tone or self.persona.tone
        reply = self.iface.reply(msg.speaker, turn.speech_act, resultId=result_id, tone=tone, freeText=turn.free_text)
        if not reply.get('ok'):
            # Never allow an ungrounded confirmation! Fall back to truthful factual status.
            if result_id is not None:
                actual = self.iface.getResult(result_id)
                st = actual.get('stage', 'unknown')
                why = actual.get('reason', '')
                factual = f'Status for #{result_id} is {st}' + (f' ({why}).' if why else '.')
            else:
                failed_act = next((a['result'] for a in action_results if not a['result'].get('ok')), None)
                if failed_act:
                    factual = f'Cannot fulfill that request: {failed_act.get("reason", failed_act.get("blocker", "refused"))}.'
                else:
                    factual = 'I have noted your message, though no action has been verified yet.'
            reply = self.iface.reply(msg.speaker, 'free', tone=tone, freeText=factual)

        self._append_bot_message(msg.speaker, reply)
        self.processed_count += 1
        return {
            'ok': True,
            'messageId': msg.message_id,
            'speaker': msg.speaker,
            'reply': reply,
            'actions': action_results,
            'digest': digest,
        }

    def _execute_action(self, act: DialogueAction, speaker: str, refs: dict) -> dict:
        op = act.op
        p = dict(act.params)
        is_costly = op in ('commitTrade', 'seekTruce', 'keepPeace', 'pledgeVote')
        if is_costly and not self.commitment_limiter.allow(self.iface.now):
            return {'ok': False, 'stage': 'refused', 'blocker': 'commitment_rate_limited',
                    'reason': 'costly commitment rate limit reached; try again shortly'}

        if op == 'quoteTrade':
            return self.iface.quoteTrade(
                peer=p.get('peer', speaker),
                give=p.get('give', []),
                ask=p.get('ask', []),
                direction=p.get('direction', 'send'),
                style=p.get('style', 'Normal'),
                treaties=p.get('treaties', ()),
            )
        if op == 'commitTrade':
            qid = p.get('quoteId')
            if qid == '$quote':
                qid = refs.get('quote')
            res = self.iface.commitTrade(
                quoteId=qid,
                peer=p.get('peer', speaker) if qid is None else None,
                give=p.get('give'),
                ask=p.get('ask'),
                direction=p.get('direction', 'send'),
                style=p.get('style', 'Normal'),
                treaties=p.get('treaties', ()),
                audience=speaker,
            )
            if res.get('ok'):
                self.commitment_limiter.record(self.iface.now)
            return res
        if op == 'seekTruce':
            res = self.iface.seekTruce(
                peer=p.get('peer', speaker),
                by=p.get('by'),
                keepUntil=p.get('keepUntil'),
                maxInfluence=p.get('maxInfluence', self.iface.permissions.truce_influence_cost),
                standDown=bool(p.get('standDown', False)),
                strict=bool(p.get('strict', False)),
                audience=speaker,
            )
            if res.get('ok'):
                self.commitment_limiter.record(self.iface.now)
                pm = self.memory.pair(speaker)
                if pm.negotiation:
                    pm.negotiation.pending_truce_did = res['decisionId']
                    pm.negotiation.stage = 'truce_pending' if res['stage'] != 'active' else 'settled'
            return res
        if op == 'keepPeace':
            res = self.iface.keepPeace(
                peer=p.get('peer', speaker),
                until=p.get('until'),
                standDown=bool(p.get('standDown', False)),
                audience=speaker,
            )
            if res.get('ok'):
                self.commitment_limiter.record(self.iface.now)
            return res
        if op == 'pledgeVote':
            res = self.iface.pledgeVote(
                council=p['council'],
                resolution=p['resolution'],
                choice=p['choice'],
                votes=p['votes'],
                maxInfluence=p['maxInfluence'],
                audience=speaker,
            )
            if res.get('ok'):
                self.commitment_limiter.record(self.iface.now)
            return res
        if op == 'reviseDecision':
            return self.iface.reviseDecision(
                id=p['id'],
                expectedRevision=p['expectedRevision'],
                replacement=p.get('replacement'),
                renegotiated=bool(p.get('renegotiated', False)),
                authorizeBreach=bool(p.get('authorizeBreach', False)),
                breachCause=str(p.get('breachCause', '')),
            )
        if op == 'deferConditionalTrade':
            truce_did = p.get('truceDecisionId')
            if truce_did == '$truce':
                truce_did = refs.get('truce')
            if not isinstance(truce_did, int):
                return {'ok': False, 'stage': 'refused', 'blocker': 'missing_truce_decision',
                        'reason': 'conditional trade requires a recorded truce decisionId'}
            ct = ConditionalTradeFollowup(
                peer=p.get('peer', speaker),
                audience=speaker,
                truce_decision_id=truce_did,
                give=list(p.get('give', [])),
                ask=list(p.get('ask', [])),
                direction=p.get('direction', 'send'),
                style=p.get('style', 'Normal'),
                treaties=list(p.get('treaties', ())),
            )
            self.conditional_trades.append(ct)
            # If peace is already verified active on that truce, trigger immediately!
            rec = self.iface.decisions.get(truce_did)
            if rec and rec.stage == 'active' and self.iface.readPair(ct.peer).get('status') in PEACEFUL_STATUSES:
                self._handle_peace_activated(ct.peer, truce_did)
            return {'ok': True, 'stage': 'recorded', 'truceDecisionId': truce_did, 'conditional': True}
        return {'ok': False, 'stage': 'refused', 'blocker': 'unknown_op', 'reason': f'unsupported dialogue action {op!r}'}
