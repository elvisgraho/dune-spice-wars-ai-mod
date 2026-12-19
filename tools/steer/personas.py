"""Host-selected faction personas and structured dialogue/diplomacy memory (LLM-STEERING.md §5).

- Personas (`honorable`, `opportunist`, `pragmatic`, `ruthless`) define priorities, negotiable
  concessions, red lines, tone, pricing bias, and voluntary-betrayal policy.
- Voluntary betrayal is ALWAYS subordinate to `HostPermissions.allow_betrayal` (host ban wins).
- `DialogueMemory` isolates dialogue transcripts and pair records strictly by `audience`,
  while tracking council vote obligations across threads so a seat never promises the same
  council ballot twice without leaking private partner identities.
"""
from __future__ import annotations

import copy
from collections import deque
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Persona:
    name: str
    tone: str
    priorities: tuple[str, ...]
    concessions: dict
    red_lines: tuple[str, ...]
    voluntary_betrayal_policy: str  # 'never' | 'only_if_provoked' | 'opportunistic'
    price_markup_pct: int = 0       # positive: demands more in return / gives less; negative: willing to concede
    accepts_truce_first: bool = True
    summary: str = ''

    def prompt_view(self) -> dict:
        return {
            'name': self.name,
            'tone': self.tone,
            'priorities': list(self.priorities),
            'concessions': dict(self.concessions),
            'red_lines': list(self.red_lines),
            'voluntary_betrayal_policy': self.voluntary_betrayal_policy,
            'price_markup_pct': self.price_markup_pct,
            'accepts_truce_first': self.accepts_truce_first,
            'summary': self.summary,
        }


PERSONAS: dict[str, Persona] = {
    'honorable': Persona(
        name='honorable',
        tone='honorable',
        priorities=('keep_promises', 'stable_truces', 'fair_exchange'),
        concessions={'max_price_concession_pct': 15, 'allow_truce_first': True, 'willing_to_concede': True},
        red_lines=('never_break_active_truce', 'never_deceive_on_terms', 'no_unfunded_promises'),
        voluntary_betrayal_policy='never',
        price_markup_pct=0,
        accepts_truce_first=True,
        summary='Honors every pledged truce and ballot; willing to concede modest price adjustments to close fair peace.',
    ),
    'opportunist': Persona(
        name='opportunist',
        tone='opportunist',
        priorities=('favorable_margin', 'leverage_concessions', 'protect_influence'),
        concessions={'max_price_concession_pct': 0, 'allow_truce_first': True, 'willing_to_concede': False},
        red_lines=('no_bad_margin_without_leverage', 'no_free_giveaways'),
        voluntary_betrayal_policy='only_if_provoked',
        price_markup_pct=25,
        accepts_truce_first=True,
        summary='Pushes for a better price and demands a premium before agreeing to concessions.',
    ),
    'pragmatic': Persona(
        name='pragmatic',
        tone='pragmatic',
        priorities=('resource_balance', 'calculated_peace', 'reliable_execution'),
        concessions={'max_price_concession_pct': 5, 'allow_truce_first': True, 'willing_to_concede': True},
        red_lines=('protect_tax_reserve', 'no_double_pledges'),
        voluntary_betrayal_policy='only_if_provoked',
        price_markup_pct=5,
        accepts_truce_first=True,
        summary='Evaluates deals by concrete resource value and current front pressure.',
    ),
    'ruthless': Persona(
        name='ruthless',
        tone='ruthless',
        priorities=('dominance', 'extract_tribute', 'exploit_weakness'),
        concessions={'max_price_concession_pct': 0, 'allow_truce_first': False, 'willing_to_concede': False},
        red_lines=('never_show_weakness', 'demand_premium_for_peace'),
        voluntary_betrayal_policy='opportunistic',
        price_markup_pct=35,
        accepts_truce_first=False,
        summary='Demands steep tribute and only pauses hostilities when it pays clearly; may betray if host permits.',
    ),
}

FACTION_DEFAULT_PERSONA: dict[str, str] = {
    'Harkonnen': 'ruthless',
    'Atreides': 'honorable',
    'Smugglers': 'opportunist',
    'Fremen': 'pragmatic',
    'Corrino': 'pragmatic',
    'Ecaz': 'honorable',
    'Vernius': 'pragmatic',
}


def get_persona(name: str | None = None, faction: str | None = None) -> Persona:
    """Resolve a host-selected persona by name, falling back to the faction's default."""
    key = (name or '').strip().lower()
    if key:
        if key not in PERSONAS:
            raise ValueError(f'unknown persona {name!r}; expected one of {sorted(PERSONAS)}')
        return PERSONAS[key]
    default_key = FACTION_DEFAULT_PERSONA.get(faction or '', 'pragmatic')
    return PERSONAS[default_key]


@dataclass
class ActiveNegotiation:
    peer: str
    draft_rev: int = 0
    give: list[dict] = field(default_factory=list)
    ask: list[dict] = field(default_factory=list)
    direction: str | None = None            # 'send' | 'receive' | None (ambiguous)
    wants_peace: bool = False
    truce_first: bool = False
    peace_until: float | None = None
    peace_until_label: str = ''
    conditional_trade: bool = False
    pending_truce_did: int | None = None
    pending_trade_did: int | None = None
    last_quote_id: str | None = None
    missing_fields: list[str] = field(default_factory=list)
    stage: str = 'idle'                     # idle | clarifying | quoted | truce_pending | trade_pending | settled | declined

    def view(self) -> dict:
        return {
            'peer': self.peer,
            'draftRev': self.draft_rev,
            'give': copy.deepcopy(self.give),
            'ask': copy.deepcopy(self.ask),
            'direction': self.direction,
            'wantsPeace': self.wants_peace,
            'truceFirst': self.truce_first,
            'peaceUntil': self.peace_until,
            'peaceUntilLabel': self.peace_until_label,
            'conditionalTrade': self.conditional_trade,
            'pendingTruceDecisionId': self.pending_truce_did,
            'pendingTradeDecisionId': self.pending_trade_did,
            'lastQuoteId': self.last_quote_id,
            'missingFields': list(self.missing_fields),
            'stage': self.stage,
        }


@dataclass
class PairMemory:
    peer: str
    offers: deque = field(default_factory=lambda: deque(maxlen=12))
    promises: list[dict] = field(default_factory=list)
    betrayals: list[dict] = field(default_factory=list)
    expiries: list[dict] = field(default_factory=list)
    negotiation: ActiveNegotiation | None = None

    def ensure_negotiation(self) -> ActiveNegotiation:
        if self.negotiation is None:
            self.negotiation = ActiveNegotiation(peer=self.peer)
        return self.negotiation

    def view(self) -> dict:
        return {
            'peer': self.peer,
            'offers': list(self.offers)[-6:],
            'promises': copy.deepcopy(self.promises[-6:]),
            'betrayals': copy.deepcopy(self.betrayals[-4:]),
            'expiries': copy.deepcopy(self.expiries[-4:]),
            'negotiation': self.negotiation.view() if self.negotiation else None,
        }


@dataclass
class VoteObligation:
    council: int
    decision_id: int
    audience: str
    resolution: str
    choice: dict
    votes: int
    max_influence: int
    stage: str = 'recorded'

    def redacted_view(self) -> dict:
        """Cross-thread summary that reveals ballot capacity is bound WITHOUT disclosing the partner's identity."""
        return {
            'council': self.council,
            'decisionId': self.decision_id,
            'stage': self.stage,
            'votes': self.votes,
            'private': True,
        }

    def full_view(self) -> dict:
        return {
            'council': self.council,
            'decisionId': self.decision_id,
            'audience': self.audience,
            'resolution': self.resolution,
            'choice': copy.deepcopy(self.choice),
            'votes': self.votes,
            'maxInfluence': self.max_influence,
            'stage': self.stage,
        }


class DialogueMemory:
    """Structured per-audience transcripts, per-pair deal/betrayal memory, and cross-thread council pledges."""

    def __init__(self, faction: str, max_messages_per_audience: int = 24):
        self.faction = faction
        self.max_messages = max_messages_per_audience
        self.transcripts: dict[str, deque] = {}
        self.pairs: dict[str, PairMemory] = {}
        self.council_votes: dict[int, list[VoteObligation]] = {}

    def reset(self):
        self.transcripts.clear()
        self.pairs.clear()
        self.council_votes.clear()

    def pair(self, peer: str) -> PairMemory:
        if peer not in self.pairs:
            self.pairs[peer] = PairMemory(peer=peer)
        return self.pairs[peer]

    def append_message(self, audience: str, *, role: str, speaker: str, text: str,
                       escaped_text: str, g: float, message_id: str, thread_rev: int,
                       speech_act: str = '', result_id=None, stage: str = ''):
        buf = self.transcripts.setdefault(audience, deque(maxlen=self.max_messages))
        entry = {
            'role': role,
            'speaker': speaker,
            'audience': audience,
            'text': text,
            'escapedText': escaped_text,
            'g': round(float(g), 2),
            'messageId': message_id,
            'threadRev': thread_rev,
        }
        if speech_act:
            entry['speechAct'] = speech_act
        if result_id is not None:
            entry['resultId'] = result_id
        if stage:
            entry['stage'] = stage
        buf.append(entry)
        return entry

    def record_offer(self, peer: str, offer: dict):
        self.pair(peer).offers.append(copy.deepcopy(offer))

    def record_promise(self, peer: str, promise: dict):
        pm = self.pair(peer)
        did = promise.get('decisionId')
        pm.promises = [p for p in pm.promises if did is None or p.get('decisionId') != did]
        pm.promises.append(copy.deepcopy(promise))

    def record_betrayal(self, peer: str, breach: dict):
        self.pair(peer).betrayals.append(copy.deepcopy(breach))

    def record_expiry(self, peer: str, expiry: dict):
        self.pair(peer).expiries.append(copy.deepcopy(expiry))

    def record_vote_obligation(self, obligation: VoteObligation):
        bucket = self.council_votes.setdefault(obligation.council, [])
        bucket[:] = [v for v in bucket if v.decision_id != obligation.decision_id]
        bucket.append(obligation)

    def update_vote_stage(self, decision_id: int, stage: str):
        for bucket in self.council_votes.values():
            for v in bucket:
                if v.decision_id == decision_id:
                    v.stage = stage

    def transcript_for(self, audience: str, limit: int | None = None) -> list[dict]:
        buf = list(self.transcripts.get(audience, ()))
        if limit is not None:
            buf = buf[-limit:]
        return copy.deepcopy(buf)

    def audience_view(self, audience: str, *, limit: int = 8) -> dict:
        """Strictly audience-scoped memory view: never includes another audience's transcript or private terms."""
        own_votes = []
        other_council_locks = []
        for council, bucket in sorted(self.council_votes.items()):
            for v in bucket:
                if v.stage in ('refused', 'inapplicable', 'failed', 'cancelled', 'expired'):
                    continue
                if v.audience == audience:
                    own_votes.append(v.full_view())
                else:
                    other_council_locks.append(v.redacted_view())
        return {
            'audience': audience,
            'recentDialogue': self.transcript_for(audience, limit=limit),
            'pairMemory': self.pair(audience).view(),
            'voteObligationsWithAudience': own_votes,
            'otherCouncilCommitmentsRedacted': other_council_locks,
        }
