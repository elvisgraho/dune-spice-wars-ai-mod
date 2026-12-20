"""Unified faction-scoped provider interface (LLM-STEERING.md §§1-6).

Used identically by scripted tests, the dialogue sidecar, model providers, and the local MCP
adapter. Binds `faction`, `match`/session, and `HostPermissions` strictly OUTSIDE the model
and chat participants: no chat message or tool argument can escalate host grants.

Operations exposed:
  readPair(peer)
  quoteTrade(peer, give, ask, direction='send', ...)
  commitTrade(quoteId=None, ...)
  seekTruce(peer, by, keepUntil, maxInfluence, ...)
  keepPeace(peer, until, ...)
  readCouncil(council=None)
  pledgeVote(council, resolution, choice, votes, maxInfluence, ...)
  readCommitments(audience=None)
  reviseDecision(id, expectedRevision, replacement, ...)
  getResult(id)
  reply(thread, speechAct, resultId=None, tone='neutral', freeText='')
"""
from __future__ import annotations

import copy
import hashlib
import math
from dataclasses import dataclass, field

import goalfeed
import goalspec
from steer.normalize import normalize_row

RESOURCE_ALIASES = {
    'spice': 'Spice', 'spi': 'Spice',
    'solari': 'Solari', 'sol': 'Solari',
    'plascrete': 'Plascrete', 'pc': 'Plascrete',
    'water': 'Water', 'wat': 'Water',
    'influence': 'Influence', 'inf': 'Influence',
    'authority': 'Authority', 'au': 'Authority',
    'manpower': 'Manpower', 'mp': 'Manpower',
    'intel': 'Intel', 'int': 'Intel',
    'fuelcell': 'FuelCell', 'fc': 'FuelCell',
}

SNAP_RESOURCE_MAP = {
    'spi': 'Spice', 'sol': 'Solari', 'pc': 'Plascrete', 'wat': 'Water',
    'inf': 'Influence', 'au': 'Authority', 'mp': 'Manpower',
}

PEACEFUL_STATUSES = frozenset({'Peace', 'TributeLiege', 'TributeSubject', 'Alliance'})

VERIFIED_STAGES = frozenset({
    'recorded', 'quoted', 'placed', 'sent', 'active', 'committed', 'verified',
    'refused', 'inapplicable', 'failed', 'betrayed', 'cancelled', 'expired', 'unknown',
})

IMMUTABLE_STAGES = frozenset({
    'sent', 'committed', 'verified', 'refused', 'inapplicable', 'failed', 'betrayed', 'cancelled', 'expired',
})

TERMINAL_STAGES = frozenset({
    'verified', 'refused', 'inapplicable', 'failed', 'betrayed', 'cancelled', 'expired', 'unknown',
})

DEFAULT_ROLLING_CAPS = {
    'Spice': 500,
    'Solari': 2500,
    'Plascrete': 800,
    'Water': 60,
    'Influence': 250,
    'Authority': 150,
    'Manpower': 200,
}

DEFAULT_PER_DEAL_CAPS = {
    'Spice': 300,
    'Solari': 1500,
    'Plascrete': 500,
    'Water': 40,
    'Influence': 150,
    'Authority': 100,
    'Manpower': 120,
}

DAY_S = 30.0
QUOTE_TTL_S = 60.0
DEFAULT_ADMISSION_TTL_S = 180.0


def canonical_resource(name: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f'resource name must be a non-empty string, got {name!r}')
    key = name.strip().lower()
    if key in RESOURCE_ALIASES:
        return RESOURCE_ALIASES[key]
    return name.strip()


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_pos_finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0


def _normalize_legs(legs) -> list[dict]:
    if legs is None:
        return []
    if not isinstance(legs, (list, tuple)):
        raise ValueError(f'resource legs must be a list, got {legs!r}')
    merged: dict[str, int] = {}
    for idx, item in enumerate(legs):
        if not isinstance(item, dict) or set(item) != {'res', 'qty'}:
            raise ValueError(f'leg[{idx}] must have exact keys res and qty, got {item!r}')
        res = canonical_resource(item['res'])
        qty = item['qty']
        if not _is_int(qty) or qty <= 0:
            raise ValueError(f'leg[{idx}].qty must be a positive int, got {qty!r}')
        merged[res] = merged.get(res, 0) + qty
    return [{'res': r, 'qty': merged[r]} for r in sorted(merged)]


def _legs_to_map(legs) -> dict[str, int]:
    out: dict[str, int] = {}
    for item in legs:
        out[item['res']] = out.get(item['res'], 0) + int(item['qty'])
    return out


def _format_legs(legs) -> str:
    if not legs:
        return 'nothing'
    return ', '.join(f"{item['qty']} {item['res']}" for item in legs)


@dataclass(frozen=True)
class HostPermissions:
    """Host-configured authority bounds bound strictly outside models and chat participants."""
    delegated: bool = True
    actor_human_takeover: bool = False
    spectator_only: bool = False
    allow_ordinary_trade: bool = True
    allow_truce: bool = True
    allow_vote_pledge: bool = True
    allow_gifts: bool = False
    allow_force_peace: bool = False
    allow_tax_reserve_spend: bool = False
    allow_betrayal: bool = False
    rolling_window_s: float = 600.0
    rolling_caps: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_ROLLING_CAPS))
    per_deal_caps: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_PER_DEAL_CAPS))
    tax_reserves: dict[str, int] = field(default_factory=dict)
    allowed_peers: frozenset[str] | None = None
    banned_peers: frozenset[str] = field(default_factory=frozenset)
    max_peace_duration_s: float = 3600.0
    truce_influence_cost: int = 20
    policy_rev: int = 0

    def can_deal(self) -> tuple[bool, str]:
        if not self.delegated:
            return False, 'not_delegated'
        if self.spectator_only:
            return False, 'spectator_readonly'
        if self.actor_human_takeover:
            return False, 'human_takeover'
        return True, ''

    def peer_allowed(self, peer: str) -> tuple[bool, str]:
        if not isinstance(peer, str) or not peer:
            return False, 'invalid_peer'
        if peer in self.banned_peers:
            return False, 'peer_banned'
        if self.allowed_peers is not None and peer not in self.allowed_peers:
            return False, 'peer_not_allowed'
        return True, ''


@dataclass
class ResourceClaim:
    decision_id: int
    kind: str
    resources: dict[str, int]
    created_g: float
    debited: bool = False
    released: bool = False


class BudgetLedger:
    """Single shared accounting of available resources across trades, truces, and council votes.

    - Quotes reserve nothing.
    - Commitments claim resources immediately so the same funds are never promised twice.
    - When the engine debits an accepted/sent action, the reservation is converted into a
      single debit entry (never double-counted).
    - Refusals, failures, expiries, and cancellations release only their own claim.
    """

    def __init__(self):
        self.claims: dict[int, ResourceClaim] = {}
        self.debits: list[tuple[float, str, int]] = []

    def reset(self):
        self.claims.clear()
        self.debits.clear()

    def active_claimed(self, res: str) -> int:
        total = 0
        for claim in self.claims.values():
            if not claim.debited and not claim.released:
                total += claim.resources.get(res, 0)
        return total

    def active_claims_summary(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for claim in self.claims.values():
            if not claim.debited and not claim.released:
                for res, qty in claim.resources.items():
                    if qty > 0:
                        out[res] = out.get(res, 0) + qty
        return out

    def spent_in_window(self, res: str, now: float, window_s: float) -> int:
        cutoff = now - max(window_s, 0.0)
        return sum(qty for g, r, qty in self.debits if r == res and g >= cutoff)

    def available(self, res: str, live_stock: int, tax_reserve: int, allow_tax_reserve: bool) -> int:
        protected = 0 if allow_tax_reserve else max(0, int(tax_reserve))
        return max(0, int(live_stock) - protected - self.active_claimed(res))

    def remaining_rolling(self, res: str, now: float, perms: HostPermissions) -> int | None:
        cap = perms.rolling_caps.get(res)
        if cap is None:
            return None
        used = self.spent_in_window(res, now, perms.rolling_window_s) + self.active_claimed(res)
        return max(0, int(cap) - used)

    def check_resources(self, required: dict[str, int], now: float, stocks: dict[str, int],
                        perms: HostPermissions) -> tuple[bool, dict]:
        for res, qty in sorted(required.items()):
            if qty <= 0:
                continue
            deal_cap = perms.per_deal_caps.get(res)
            if deal_cap is not None and qty > deal_cap:
                return False, {
                    'blocker': 'per_deal_cap_exceeded',
                    'resource': res,
                    'required': qty,
                    'limit': deal_cap,
                    'shortBy': qty - deal_cap,
                    'reason': f'{qty} {res} exceeds per-deal limit of {deal_cap}',
                }
            live = int(stocks.get(res, 0))
            claimed = self.active_claimed(res)
            tax_res = int(perms.tax_reserves.get(res, 0))
            avail = self.available(res, live, tax_res, perms.allow_tax_reserve_spend)
            if qty > avail:
                unprotected_avail = max(0, live - claimed)
                if not perms.allow_tax_reserve_spend and tax_res > 0 and qty <= unprotected_avail:
                    return False, {
                        'blocker': 'tax_reserve_protected',
                        'resource': res,
                        'required': qty,
                        'available': avail,
                        'taxReserve': tax_res,
                        'shortBy': qty - avail,
                        'reason': f'spending {qty} {res} would breach protected tax reserve ({tax_res} {res})',
                    }
                return False, {
                    'blocker': 'insufficient_funds',
                    'resource': res,
                    'required': qty,
                    'available': avail,
                    'liveStock': live,
                    'claimed': claimed,
                    'shortBy': qty - avail,
                    'reason': f'need {qty} {res} but only {avail} uncommitted ({live} stock, {claimed} claimed); short by {qty - avail}',
                }
            rem_roll = self.remaining_rolling(res, now, perms)
            if rem_roll is not None and qty > rem_roll:
                return False, {
                    'blocker': 'rolling_cap_exceeded',
                    'resource': res,
                    'required': qty,
                    'remaining': rem_roll,
                    'shortBy': qty - rem_roll,
                    'reason': f'{qty} {res} exceeds remaining rolling allowance of {rem_roll}',
                }
        return True, {}

    def reserve(self, decision_id: int, kind: str, resources: dict[str, int], now: float):
        clean = {r: int(q) for r, q in resources.items() if int(q) > 0}
        if not clean:
            return
        self.claims[decision_id] = ResourceClaim(decision_id, kind, clean, float(now))

    def mark_debited(self, decision_id: int, now: float):
        claim = self.claims.get(decision_id)
        if claim is None or claim.debited or claim.released:
            return
        claim.debited = True
        for res, qty in claim.resources.items():
            self.debits.append((float(now), res, int(qty)))

    def release(self, decision_id: int):
        claim = self.claims.get(decision_id)
        if claim is None or claim.debited or claim.released:
            return
        claim.released = True


@dataclass(frozen=True)
class TradeQuote:
    quote_id: str
    match: str
    actor: str
    peer: str
    give: tuple[dict, ...]
    ask: tuple[dict, ...]
    direction: str
    style: str
    treaties: tuple[str, ...]
    created_g: float
    valid_until: float
    pair_rev: int
    policy_rev: int
    costs: dict[str, int]
    warnings: tuple[str, ...] = ()

    def view(self) -> dict:
        return {
            'quoteId': self.quote_id,
            'peer': self.peer,
            'give': [dict(x) for x in self.give],
            'ask': [dict(x) for x in self.ask],
            'direction': self.direction,
            'style': self.style,
            'treaties': list(self.treaties),
            'createdG': self.created_g,
            'validUntil': self.valid_until,
            'pairRev': self.pair_rev,
            'policyRev': self.policy_rev,
            'costs': dict(self.costs),
            'warnings': list(self.warnings),
            'stage': 'quoted',
        }


@dataclass
class DecisionRecord:
    decision_id: int
    kind: str
    match: str
    actor: str
    peer: str | None
    audience: str | None
    action: dict
    action_canon: str
    stage: str
    reason: str = ''
    next_opportunity: str | float | None = None
    revision: int = 1
    expected_rev: int = 0
    policy_rev: int = 0
    created_g: float = 0.0
    deadline_g: float | None = None
    accepted_commitment: bool = False
    release_terms: str = ''
    release_satisfied: bool = False
    details: dict = field(default_factory=dict)
    history: list[dict] = field(default_factory=list)

    def transition(self, stage: str, g: float, reason: str = '', **extra):
        self.stage = stage
        if reason:
            self.reason = reason
        if extra:
            self.details.update(extra)
        self.history.append({'stage': stage, 'g': float(g), 'reason': reason, **extra})

    @property
    def is_immutable(self) -> bool:
        return self.stage in IMMUTABLE_STAGES

    @property
    def is_active_commitment(self) -> bool:
        if not self.accepted_commitment:
            return False
        if self.stage in ('refused', 'inapplicable', 'failed', 'betrayed', 'cancelled', 'expired'):
            return False
        if self.kind == 'pledgeVote' and self.stage == 'verified':
            return False
        if self.kind == 'commitTrade' and self.stage == 'verified':
            return False
        return True

    def result_view(self) -> dict:
        return {
            'ok': True,
            'decisionId': self.decision_id,
            'kind': self.kind,
            'peer': self.peer,
            'stage': self.stage,
            'reason': self.reason,
            'nextOpportunity': self.next_opportunity,
            'revision': self.revision,
            'action': copy.deepcopy(self.action),
            'details': copy.deepcopy(self.details),
        }

    def commitment_view(self) -> dict:
        return {
            'decisionId': self.decision_id,
            'kind': self.kind,
            'peer': self.peer,
            'audience': self.audience,
            'stage': self.stage,
            'revision': self.revision,
            'deadline': self.deadline_g,
            'releaseTerms': self.release_terms,
            'terms': copy.deepcopy(self.action),
            'details': copy.deepcopy(self.details),
        }


@dataclass
class PairState:
    peer: str
    status: str = 'Peace'
    revision: int = 0
    pending_offers: list[dict] = field(default_factory=list)
    last_transition_g: float = 0.0
    breach_history: list[dict] = field(default_factory=list)


@dataclass
class CouncilState:
    council: int
    phase: str = 'pre_opening'  # pre_opening | review | votes | closed | unknown
    deadline: float | None = None
    predicted_charter: str | None = None
    proposals: list[dict] = field(default_factory=list)
    legal_choices: dict[str, list[str]] = field(default_factory=dict)
    agenda_slots_known: bool = False
    usable_votes: int = 0
    free_votes: dict[str, int] = field(default_factory=dict)
    vote_reserve: int = 0
    revision: int = 0
    results: dict[str, dict] = field(default_factory=dict)


class FactionInterface:
    """Faction-scoped gameplay & diplomacy interface shared by sidecar, tests, providers, and MCP."""

    def __init__(self, faction: str, *, match: str | None = None, permissions: HostPermissions | None = None,
                 publish=None, sidecar=None, initial_stocks: dict[str, int] | None = None,
                 initial_pairs: dict[str, str] | None = None, tax_next_g: float | None = None):
        if not isinstance(faction, str) or not faction:
            raise ValueError(f'faction must be a non-empty string, got {faction!r}')
        self.faction = faction
        self.permissions = permissions or HostPermissions()
        self.publish = publish
        self.sidecar = sidecar
        self._next_did = 1
        self._init_match_state(
            match,
            initial_stocks=initial_stocks,
            initial_pairs=initial_pairs,
            tax_next_g=tax_next_g,
        )

    def _init_match_state(self, match: str | None = None, *,
                          initial_stocks: dict[str, int] | None = None,
                          initial_pairs: dict[str, str] | None = None,
                          tax_next_g: float | None = None):
        """Initialize or reset all match-scoped state while preserving host config and monotonic IDs."""
        self.match: str | None = match if isinstance(match, str) and match else None
        self.now: float = 0.0
        self.paused: bool = False
        self.tax_next_g: float | None = None if tax_next_g is None else float(tax_next_g)
        self.stocks: dict[str, int] = {}
        if initial_stocks:
            for k, v in initial_stocks.items():
                self.stocks[canonical_resource(k)] = int(v)
        self.pairs: dict[str, PairState] = {}
        if initial_pairs:
            for p, st in initial_pairs.items():
                self.pairs[p] = PairState(peer=p, status=st)
        self.councils: dict[int, CouncilState] = {}
        self.latest_council_num: int = 0
        self.budget = BudgetLedger()
        self.quotes: dict[str, TradeQuote] = {}
        self.decisions: dict[int, DecisionRecord] = {}
        self._quote_seq = 0
        self._cmd_rev_acc = 0
        self._last_war_initiator: dict[str, tuple[str, float]] = {}
        self._sync_next_did()

    # ---- host / test configuration helpers (never exposed as model/MCP tools)
    def set_permissions(self, permissions: HostPermissions):
        self.permissions = permissions

    def set_stock(self, res: str, amount: int):
        self.stocks[canonical_resource(res)] = max(0, int(amount))

    def set_tax_boundary(self, tax_g: float | None):
        self.tax_next_g = None if tax_g is None else float(tax_g)

    def set_pair_status(self, peer: str, status: str, g: float | None = None):
        ps = self._pair(peer)
        if ps.status != status:
            ps.status = status
            ps.revision += 1
            ps.last_transition_g = self.now if g is None else float(g)

    def _pair(self, peer: str) -> PairState:
        if peer not in self.pairs:
            self.pairs[peer] = PairState(peer=peer, status='Peace')
        return self.pairs[peer]

    def _council(self, num: int) -> CouncilState:
        if num not in self.councils:
            self.councils[num] = CouncilState(council=num)
        return self.councils[num]

    def _sync_next_did(self) -> int:
        book = getattr(self.sidecar, 'book', None)
        if book is not None:
            if hasattr(book, 'sync_next_did'):
                self._next_did = max(self._next_did, book.sync_next_did(self._next_did))
            else:
                self._next_did = max(self._next_did, book.next_did)
                book.next_did = self._next_did
        return self._next_did

    def _alloc_did(self, requested: int | None = None) -> int:
        book = getattr(self.sidecar, 'book', None)
        if book is not None and hasattr(book, 'alloc_did'):
            did = book.alloc_did(requested, min_next=self._next_did)
            self._next_did = max(self._next_did, book.next_did)
            return did
        self._sync_next_did()
        if requested is not None:
            if not _is_int(requested) or requested < 1:
                raise ValueError(f'decisionId must be a positive integer, got {requested!r}')
            self._next_did = max(self._next_did, requested + 1)
            if book is not None:
                book.next_did = max(book.next_did, self._next_did)
            return requested
        did = self._next_did
        self._next_did += 1
        if book is not None:
            book.next_did = max(book.next_did, self._next_did)
        return did

    def _next_quote_id(self, action_canon: str) -> str:
        self._quote_seq += 1
        digest = hashlib.sha256(f'{self.match}:{self.faction}:{self._quote_seq}:{action_canon}'.encode('utf-8')).hexdigest()[:10]
        return f'q-{self._quote_seq}-{digest}'

    def _row_session_ok(self, row: dict) -> bool:
        tok = row.get('match') if row.get('match') is not None else row.get('tok')
        if tok is not None and self.match is not None and tok != self.match:
            return False
        return True

    # ---- game row observation
    def observe(self, row: dict) -> list[dict]:
        """Fold one normalized AIMOD row into live visible state. Returns notable state notices."""
        row = normalize_row(row)
        notices: list[dict] = []
        kind = row.get('e')
        g = row.get('g')
        valid_g = isinstance(g, (int, float)) and not isinstance(g, bool) and math.isfinite(g)
        if kind == 'gsess':
            tok = row.get('tok')
            if isinstance(tok, str) and tok:
                if tok != self.match:
                    if self.match is not None:
                        self._init_match_state(tok)
                    else:
                        self.match = tok
                if valid_g:
                    self.now = max(self.now, float(g))
            return notices
        if not self._row_session_ok(row):
            return notices
        if valid_g:
            self.now = max(self.now, float(g))
        if kind == 'snap' and row.get('f') == self.faction:
            for short, canon in SNAP_RESOURCE_MAP.items():
                val = row.get(short)
                if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
                    self.stocks[canon] = max(0, int(round(val)))
            if isinstance(row.get('tax_g'), (int, float)) and not isinstance(row.get('tax_g'), bool):
                self.tax_next_g = float(row['tax_g'])
            return notices
        if kind == 'tax' and row.get('f') in (None, self.faction):
            nxt = row.get('next_g') or row.get('due_g')
            if isinstance(nxt, (int, float)) and not isinstance(nxt, bool):
                self.tax_next_g = float(nxt)
            return notices
        if kind == 'pdec':
            # Track who initiated war for breach attribution.
            actor, target = row.get('f'), row.get('to')
            if row.get('act') == 'war' and isinstance(actor, str) and isinstance(target, str):
                if actor == self.faction or target == self.faction:
                    other = target if actor == self.faction else actor
                    self._last_war_initiator[other] = (actor, self.now)
            return notices
        if kind == 'dstat':
            return self._observe_dstat(row)
        if kind in ('dsend', 'dans'):
            return self._observe_trade_row(row)
        if kind in ('cnest', 'cnasm', 'cnr', 'cnv', 'cnf'):
            return self._observe_council_row(row)
        if kind == 'gack' and row.get('f') == self.faction and row.get('op') == 'command':
            rev = row.get('rev')
            if row.get('status') == 'accepted' and _is_int(rev):
                self._cmd_rev_acc = max(self._cmd_rev_acc, rev)
            return notices
        if kind == 'gcmd' and row.get('f') == self.faction:
            return self._observe_gcmd(row)
        return notices

    def _observe_dstat(self, row: dict) -> list[dict]:
        f, to = row.get('f'), row.get('to')
        if f != self.faction and to != self.faction:
            return []
        peer = to if f == self.faction else f
        if not isinstance(peer, str) or not peer:
            return []
        before, after = row.get('st0'), row.get('st1')
        if not isinstance(after, str) or not after:
            return []
        ps = self._pair(peer)
        prev = before or ps.status
        ps.status = after
        ps.revision += 1
        ps.last_transition_g = self.now
        notices: list[dict] = []

        # Transition into Peace verifies pending seekTruce / keepPeace commitments.
        if after in PEACEFUL_STATUSES:
            for rec in self.decisions.values():
                if rec.peer == peer and rec.kind in ('seekTruce', 'keepPeace') and rec.stage in ('recorded', 'sent'):
                    rec.accepted_commitment = True
                    rec.transition('active', self.now, 'peace_verified', pairStatus=after)
                    self.budget.mark_debited(rec.decision_id, self.now)
                    notices.append({'kind': 'peace_active', 'peer': peer, 'decisionId': rec.decision_id})

        # Transition to War while an active peace commitment holds is a breach/betrayal.
        if after == 'War' and prev in PEACEFUL_STATUSES:
            init_rec = self._last_war_initiator.get(peer)
            if init_rec and abs(self.now - init_rec[1]) <= 5.0:
                initiator = init_rec[0]
            else:
                initiator = row.get('by') or (peer if f == peer else 'unknown')
            cause = 'opponent_breach' if initiator == peer else ('self_breach' if initiator == self.faction else 'forced_or_unknown')
            for rec in self.decisions.values():
                if rec.peer == peer and rec.kind in ('seekTruce', 'keepPeace') and rec.is_active_commitment:
                    if rec.deadline_g is None or self.now < rec.deadline_g:
                        rec.transition('betrayed', self.now, cause, initiator=initiator)
                        self.budget.release(rec.decision_id)
                        breach = {'peer': peer, 'decisionId': rec.decision_id, 'initiator': initiator,
                                  'cause': cause, 'g': self.now}
                        ps.breach_history.append(breach)
                        notices.append({'kind': 'peace_betrayed', **breach})
        return notices

    def _observe_trade_row(self, row: dict) -> list[dict]:
        f, to = row.get('f'), row.get('to')
        if f != self.faction and to != self.faction:
            return []
        peer = to if f == self.faction else f
        if not isinstance(peer, str) or not peer:
            return []
        ps = self._pair(peer)
        ps.revision += 1
        notices: list[dict] = []
        did = row.get('did')
        kind = row.get('e')
        if kind == 'dsend' and row.get('r') == 1:
            offer = {'from': f, 'to': to, 'ot': row.get('ot'), 'did': did, 'give': row.get('give'), 'ask': row.get('ask')}
            ps.pending_offers.append(offer)
            if isinstance(did, int) and did in self.decisions:
                rec = self.decisions[did]
                if rec.kind == 'commitTrade' and rec.stage in ('recorded', 'quoted'):
                    rec.transition('sent', self.now, 'offer_sent', ot=row.get('ot'))
                    self.budget.mark_debited(did, self.now)
                    notices.append({'kind': 'trade_sent', 'peer': peer, 'decisionId': did})
        elif kind == 'dans':
            accepted = row.get('acc') if 'acc' in row else (row.get('r') == 1 and row.get('ans') != 'refuse')
            ot = row.get('ot')
            ps.pending_offers = [o for o in ps.pending_offers if ot is None or o.get('ot') != ot]
            if isinstance(did, int) and did in self.decisions:
                rec = self.decisions[did]
                if rec.kind == 'commitTrade':
                    if accepted:
                        rec.transition('verified', self.now, 'offer_accepted', ot=ot)
                        self.budget.mark_debited(did, self.now)
                        notices.append({'kind': 'trade_verified', 'peer': peer, 'decisionId': did})
                    else:
                        rec.transition('refused', self.now, str(row.get('why') or 'opponent_refused'), ot=ot)
                        self.budget.release(did)
                        notices.append({'kind': 'trade_refused', 'peer': peer, 'decisionId': did})
        return notices

    def _observe_council_row(self, row: dict) -> list[dict]:
        notices: list[dict] = []
        kind = row.get('e')
        n = row.get('n')
        if not isinstance(n, int):
            return notices
        if kind == 'cnest':
            council_num = n + 1
            self.latest_council_num = max(self.latest_council_num, council_num)
            cs = self._council(council_num)
            cs.revision += 1
            ch = row.get('ch')
            if isinstance(ch, str) and ch:
                cs.predicted_charter = ch
                if not cs.agenda_slots_known:
                    existing = [p for p in cs.proposals if p.get('resolution') != ch]
                    cs.proposals = [{'resolution': ch, 'predicted': True, 'certainty': 'predicted',
                                     'slot': 'charter'}] + existing
            fac = row.get('f')
            if isinstance(fac, str) and (row.get('el') or row.get('hold')):
                key = cs.predicted_charter or 'charter'
                cands = cs.legal_choices.setdefault(key, [])
                if fac not in cands:
                    cands.append(fac)
                    cands.sort()
            if fac == self.faction:
                if isinstance(row.get('inf'), (int, float)) and not isinstance(row.get('inf'), bool):
                    self.stocks['Influence'] = max(0, int(round(row['inf'])))
                if isinstance(row.get('us'), int):
                    cs.usable_votes = row['us']
                if isinstance(row.get('rv'), (int, float)) and not isinstance(row.get('rv'), bool):
                    cs.vote_reserve = max(0, int(round(row['rv'])))
                if isinstance(row.get('nx'), (int, float)) and not isinstance(row.get('nx'), bool) and row['nx'] > 0:
                    cs.deadline = self.now + (float(row['nx']) / 100.0) * DAY_S
            return notices

        self.latest_council_num = max(self.latest_council_num, n)
        cs = self._council(n)
        cs.revision += 1

        if kind == 'cnasm':
            cs.phase = 'votes'
            cs.agenda_slots_known = True
            return notices

        if kind == 'cnr':
            res = row.get('r')
            cs.agenda_slots_known = True
            if cs.phase == 'pre_opening':
                cs.phase = 'votes'
            if isinstance(res, str) and res:
                cs.proposals = [p for p in cs.proposals if p.get('resolution') != res]
                cs.proposals.append({'resolution': res, 'predicted': False, 'certainty': 'confirmed',
                                     'winner': row.get('win')})
                cs.results[res] = {'winner': row.get('win'), 'passed': row.get('passed')}
            return notices

        if kind == 'cnv' and row.get('f') == self.faction:
            # Only our own vote detail row is ever read; never expose other factions' private ballots.
            res = row.get('r')
            votes = row.get('v')
            choice = row.get('ch') or row.get('choice')
            charged = row.get('cost', row.get('inf'))
            won = row.get('w')
            for rec in self.decisions.values():
                if rec.kind == 'pledgeVote' and rec.action.get('council') == n:
                    if res is None or res == rec.action.get('resolution'):
                        rec.details['observedVotes'] = votes
                        rec.details['observedChoice'] = choice
                        if charged is not None:
                            rec.details['chargedInfluence'] = charged
                        if won is not None:
                            rec.details['motionWon'] = bool(won)
            return notices

        if kind == 'cnf':
            cs.phase = 'closed'
            cs.agenda_slots_known = True
            # Reconcile pledges at close if not already verified by gcmd.
            for rec in self.decisions.values():
                if rec.kind == 'pledgeVote' and rec.action.get('council') == n and rec.stage not in TERMINAL_STAGES:
                    res = rec.action['resolution']
                    if cs.proposals and not any(p.get('resolution') == res and not p.get('predicted') for p in cs.proposals):
                        rec.transition('inapplicable', self.now, 'resolution_absent')
                        self.budget.release(rec.decision_id)
                        notices.append({'kind': 'vote_inapplicable', 'decisionId': rec.decision_id})
            return notices
        return notices

    def _observe_gcmd(self, row: dict) -> list[dict]:
        notices: list[dict] = []
        did = row.get('did')
        stage = row.get('st')
        if not _is_int(did):
            return notices
        if did >= self._next_did:
            self._next_did = did + 1
            self._sync_next_did()
        if did not in self.decisions:
            return notices
        rec = self.decisions[did]
        why = str(row.get('why') or '')
        if stage == 'settled':
            stage = 'verified'
        if stage == 'blocked':
            stage = 'failed'
        if stage not in VERIFIED_STAGES:
            return notices
        extra = {}
        for k in ('motionWon', 'won', 'w', 'chargedInfluence', 'cost', 'verifiedVotes', 'votes', 'choice', 'ot'):
            if k in row and row[k] is not None:
                if k in ('won', 'w'):
                    extra['motionWon'] = bool(row[k])
                elif k == 'cost':
                    extra['chargedInfluence'] = row[k]
                elif k == 'votes':
                    extra['verifiedVotes'] = row[k]
                else:
                    extra[k] = row[k]
        rec.transition(stage, self.now, why, **extra)
        if stage in ('sent', 'active', 'committed', 'verified'):
            self.budget.mark_debited(did, self.now)
        elif stage in ('refused', 'inapplicable', 'failed', 'betrayed', 'cancelled', 'expired'):
            self.budget.release(did)
        if stage == 'active' and rec.kind in ('seekTruce', 'keepPeace'):
            rec.accepted_commitment = True
        notices.append({'kind': f'decision_{stage}', 'decisionId': did, 'stage': stage, 'why': why})
        return notices

    # ---- publisher bridge
    def _publish_v4(self, action: dict, decision_id: int, expected_rev: int) -> dict | None:
        if self.publish is None:
            return None
        if not self.match:
            raise ValueError('cannot publish v4 command without an active session match token')
        obs = max(self.now, 1.0)
        exp = obs + min(DEFAULT_ADMISSION_TTL_S, float(goalspec.REQUEST_MAX_S))
        update = goalfeed.command_update(
            self.faction,
            action,
            self._cmd_rev_acc,
            obs,
            exp,
            self.match,
            decision_id=decision_id,
            policy_rev=self.permissions.policy_rev,
            expected_rev=expected_rev,
        )
        return self.publish(update)

    def _check_idempotency(self, decision_id: int | None, action_canon: str) -> tuple[DecisionRecord | None, dict | None]:
        if decision_id is None:
            return None, None
        existing = self.decisions.get(decision_id)
        if existing is None:
            return None, None
        if existing.action_canon == action_canon:
            return existing, None
        return None, {
            'ok': False,
            'error': 'changed_terms',
            'reason': f'decisionId {decision_id} already exists with different terms; create a fresh decision',
            'decisionId': decision_id,
        }

    def _remaining_limits(self) -> dict:
        out = {}
        resources = sorted(set(self.permissions.rolling_caps) | set(self.permissions.per_deal_caps) | set(self.stocks))
        for res in resources:
            live = int(self.stocks.get(res, 0))
            tax_res = int(self.permissions.tax_reserves.get(res, 0))
            avail = self.budget.available(res, live, tax_res, self.permissions.allow_tax_reserve_spend)
            out[res] = {
                'stock': live,
                'claimed': self.budget.active_claimed(res),
                'available': avail,
                'taxReserve': tax_res,
                'perDealCap': self.permissions.per_deal_caps.get(res),
                'remainingRollingCap': self.budget.remaining_rolling(res, self.now, self.permissions),
            }
        return out

    # =========================================================================
    # 1. readPair
    # =========================================================================
    def readPair(self, peer: str) -> dict:
        if not isinstance(peer, str) or not peer or peer == self.faction:
            return {'ok': False, 'error': 'invalid_peer', 'reason': f'invalid peer {peer!r}'}
        ps = self._pair(peer)
        can_deal, blocker = self.permissions.can_deal()
        peer_ok, peer_blocker = self.permissions.peer_allowed(peer)
        if not peer_ok:
            can_deal, blocker = False, peer_blocker
        supported = []
        if can_deal:
            if self.permissions.allow_ordinary_trade:
                supported.extend(['quoteTrade', 'commitTrade'])
            if self.permissions.allow_truce:
                supported.append('seekTruce')
                if ps.status in PEACEFUL_STATUSES:
                    supported.append('keepPeace')
        commitments = [
            rec.commitment_view()
            for rec in self.decisions.values()
            if rec.is_active_commitment and (rec.audience == peer or (rec.peer == peer and rec.audience in (None, peer)))
        ]
        return {
            'ok': True,
            'faction': self.faction,
            'peer': peer,
            'match': self.match,
            'g': self.now,
            'status': ps.status,
            'pendingOffers': copy.deepcopy(ps.pending_offers),
            'activeCommitments': commitments,
            'supportedActions': supported,
            'remainingLimits': self._remaining_limits(),
            'taxNextG': self.tax_next_g,
            'revision': ps.revision,
            'policyRev': self.permissions.policy_rev,
            'delegated': self.permissions.delegated,
            'canDeal': can_deal,
            'blocker': blocker,
        }

    # =========================================================================
    # 2. quoteTrade (ZERO mutation, ZERO reservation)
    # =========================================================================
    def quoteTrade(self, peer: str, give, ask, direction: str = 'send',
                   style: str = 'Normal', treaties=()) -> dict:
        can_deal, blocker = self.permissions.can_deal()
        if not can_deal:
            return {'ok': False, 'stage': 'refused', 'blocker': blocker, 'reason': f'deal actions disabled: {blocker}'}
        if not self.permissions.allow_ordinary_trade:
            return {'ok': False, 'stage': 'refused', 'blocker': 'trade_disallowed', 'reason': 'host disabled trades'}
        if peer == self.faction:
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_peer', 'reason': 'cannot trade with self'}
        peer_ok, peer_blocker = self.permissions.peer_allowed(peer)
        if not peer_ok:
            return {'ok': False, 'stage': 'refused', 'blocker': peer_blocker, 'reason': f'peer {peer} blocked: {peer_blocker}'}
        if direction not in goalspec.TRADE_DIRECTIONS:
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_direction',
                    'reason': f'direction must be one of {goalspec.TRADE_DIRECTIONS}'}
        if style != 'Normal':
            return {'ok': False, 'stage': 'refused', 'blocker': 'unsupported_style',
                    'reason': f'only Normal trade style is supported, got {style!r}'}
        try:
            give_norm = _normalize_legs(give)
            ask_norm = _normalize_legs(ask)
        except ValueError as exc:
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_terms', 'reason': str(exc)}
        if not give_norm and not ask_norm:
            return {'ok': False, 'stage': 'refused', 'blocker': 'empty_trade', 'reason': 'trade must specify give or ask'}
        treaties_list = list(treaties or ())
        if any(not isinstance(t, str) or not t for t in treaties_list):
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_treaties', 'reason': 'treaties must be non-empty strings'}

        # One-sided giveaway (give without ask) requires explicit host allow_gifts grant.
        is_gift = bool(give_norm) and not bool(ask_norm)
        if is_gift and not self.permissions.allow_gifts:
            return {'ok': False, 'stage': 'refused', 'blocker': 'gifts_not_permitted',
                    'reason': 'one-sided giveaways require explicit host gift permission'}

        give_map = _legs_to_map(give_norm)
        ok_budget, err_info = self.budget.check_resources(give_map, self.now, self.stocks, self.permissions)
        if not ok_budget:
            return {'ok': False, 'stage': 'refused', **err_info}

        ps = self._pair(peer)
        warnings = []
        if ps.status == 'War':
            warnings.append('trading_at_war')
        if is_gift:
            warnings.append('one_sided_gift')

        action = {
            'kind': 'quoteTrade',
            'peer': peer,
            'give': give_norm,
            'ask': ask_norm,
            'direction': direction,
            'style': style,
            'treaties': treaties_list,
        }
        goalspec.check_command_action(action)
        qid = self._next_quote_id(goalspec.canonical(action))
        quote = TradeQuote(
            quote_id=qid,
            match=self.match or '',
            actor=self.faction,
            peer=peer,
            give=tuple(give_norm),
            ask=tuple(ask_norm),
            direction=direction,
            style=style,
            treaties=tuple(treaties_list),
            created_g=self.now,
            valid_until=self.now + QUOTE_TTL_S,
            pair_rev=ps.revision,
            policy_rev=self.permissions.policy_rev,
            costs=give_map,
            warnings=tuple(warnings),
        )
        # Store read-only immutable quote reference; ZERO reservation / ZERO mutation of budget or game state.
        self.quotes[qid] = quote
        return {'ok': True, **quote.view(), 'remainingLimits': self._remaining_limits()}

    # =========================================================================
    # 3. commitTrade (from quoteId OR 1-turn firm quote+commit composition)
    # =========================================================================
    def commitTrade(self, quoteId: str | None = None, *, peer: str | None = None, give=None, ask=None,
                    direction: str = 'send', style: str = 'Normal', treaties=(), maxAttempts: int = 1,
                    decisionId: int | None = None, audience: str | None = None,
                    expectedRevision: int | None = None) -> dict:
        can_deal, blocker = self.permissions.can_deal()
        if not can_deal:
            return {'ok': False, 'stage': 'refused', 'blocker': blocker, 'reason': f'deal actions disabled: {blocker}'}
        if self.paused:
            return {'ok': False, 'stage': 'refused', 'blocker': 'paused', 'reason': 'match is paused'}

        quote: TradeQuote | None = None
        if quoteId is not None:
            quote = self.quotes.get(quoteId)
            if quote is None:
                return {'ok': False, 'stage': 'refused', 'blocker': 'unknown_quote',
                        'reason': f'quoteId {quoteId!r} not found'}
            if quote.match != (self.match or ''):
                return {'ok': False, 'stage': 'refused', 'blocker': 'stale_session',
                        'reason': 'quote belongs to a different match session'}
            if self.now > quote.valid_until:
                return {'ok': False, 'stage': 'expired', 'blocker': 'quote_expired',
                        'reason': f'quoteId {quoteId} expired at g={quote.valid_until}'}
            if quote.policy_rev != self.permissions.policy_rev:
                return {'ok': False, 'stage': 'refused', 'blocker': 'policy_changed',
                        'reason': 'host permissions changed since quote was issued'}
        else:
            if peer is None:
                return {'ok': False, 'stage': 'refused', 'blocker': 'missing_quote_or_terms',
                        'reason': 'commitTrade requires quoteId or explicit (peer, give, ask, direction)'}
            qres = self.quoteTrade(peer, give, ask, direction=direction, style=style, treaties=treaties)
            if not qres.get('ok'):
                return qres
            quote = self.quotes[qres['quoteId']]

        ps = self._pair(quote.peer)
        if expectedRevision is not None and expectedRevision != ps.revision:
            return {'ok': False, 'stage': 'refused', 'blocker': 'stale_revision',
                    'reason': f'expected pair revision {expectedRevision}, live is {ps.revision}'}

        # Recheck affordability at commitment time (another deal may have landed since quote!).
        is_gift = bool(quote.give) and not bool(quote.ask)
        if is_gift and not self.permissions.allow_gifts:
            return {'ok': False, 'stage': 'refused', 'blocker': 'gifts_not_permitted',
                    'reason': 'one-sided giveaways require explicit host gift permission'}
        ok_budget, err_info = self.budget.check_resources(quote.costs, self.now, self.stocks, self.permissions)
        if not ok_budget:
            return {'ok': False, 'stage': 'refused', **err_info}

        action = {
            'kind': 'commitTrade',
            'quoteId': quote.quote_id,
            'peer': quote.peer,
            'give': [dict(x) for x in quote.give],
            'ask': [dict(x) for x in quote.ask],
            'direction': quote.direction,
            'style': quote.style,
            'treaties': list(quote.treaties),
            'maxAttempts': int(maxAttempts),
        }
        try:
            goalspec.check_command_action(action)
        except ValueError as exc:
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_action', 'reason': str(exc)}
        canon = goalspec.canonical(action)

        existing, conflict = self._check_idempotency(decisionId, canon)
        if conflict is not None:
            return conflict
        if existing is not None:
            return {**existing.result_view(), 'duplicate': True, 'quoteId': quote.quote_id}

        did = self._alloc_did(decisionId)
        try:
            pub = self._publish_v4(action, did, ps.revision)
        except (ValueError, OSError, TimeoutError) as exc:
            return {'ok': False, 'stage': 'failed', 'blocker': 'publish_error', 'reason': str(exc)}

        self.budget.reserve(did, 'trade', quote.costs, self.now)
        rec = DecisionRecord(
            decision_id=did,
            kind='commitTrade',
            match=self.match or '',
            actor=self.faction,
            peer=quote.peer,
            audience=audience or quote.peer,
            action=action,
            action_canon=canon,
            stage='recorded',
            reason='trade_committed_awaiting_send' if quote.direction == 'send' else 'incoming_preapproval_installed',
            next_opportunity='next_trade_tick',
            expected_rev=ps.revision,
            policy_rev=self.permissions.policy_rev,
            created_g=self.now,
            deadline_g=quote.valid_until,
            accepted_commitment=True,
            details={'quoteId': quote.quote_id, 'direction': quote.direction, 'give': [dict(x) for x in quote.give],
                     'ask': [dict(x) for x in quote.ask], 'published': pub is not None},
        )
        rec.history.append({'stage': 'recorded', 'g': self.now, 'reason': rec.reason})
        self.decisions[did] = rec
        ps.revision += 1
        return {
            'ok': True,
            'decisionId': did,
            'quoteId': quote.quote_id,
            'stage': rec.stage,
            'reason': rec.reason,
            'revision': rec.revision,
            'terms': copy.deepcopy(action),
            'remainingLimits': self._remaining_limits(),
        }

    # =========================================================================
    # 4. seekTruce
    # =========================================================================
    def seekTruce(self, peer: str, by, keepUntil, maxInfluence: int, *, standDown: bool = False,
                  strict: bool = False, decisionId: int | None = None, audience: str | None = None,
                  expectedRevision: int | None = None) -> dict:
        can_deal, blocker = self.permissions.can_deal()
        if not can_deal:
            return {'ok': False, 'stage': 'refused', 'blocker': blocker, 'reason': f'deal actions disabled: {blocker}'}
        if not self.permissions.allow_truce:
            return {'ok': False, 'stage': 'refused', 'blocker': 'truce_disallowed', 'reason': 'host disabled truces'}
        if self.paused:
            return {'ok': False, 'stage': 'refused', 'blocker': 'paused', 'reason': 'match is paused'}
        if peer == self.faction:
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_peer', 'reason': 'cannot seek truce with self'}
        peer_ok, peer_blocker = self.permissions.peer_allowed(peer)
        if not peer_ok:
            return {'ok': False, 'stage': 'refused', 'blocker': peer_blocker, 'reason': f'peer {peer} blocked'}

        # Reject unknown or invented deadlines explicitly!
        if not _is_pos_finite(by) or not _is_pos_finite(keepUntil):
            return {'ok': False, 'stage': 'refused', 'blocker': 'unknown_deadline',
                    'reason': 'seekTruce requires explicit finite positive deadlines (by, keepUntil); never invent a duration'}
        by_f, keep_f = float(by), float(keepUntil)
        if by_f <= self.now:
            return {'ok': False, 'stage': 'refused', 'blocker': 'deadline_in_past',
                    'reason': f'truce deadline by={by_f} must be after current game time {self.now}'}
        if keep_f < by_f:
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_interval',
                    'reason': f'keepUntil ({keep_f}) must be >= by ({by_f})'}
        if keep_f - self.now > self.permissions.max_peace_duration_s:
            return {'ok': False, 'stage': 'refused', 'blocker': 'duration_exceeds_limit',
                    'reason': f'peace duration {keep_f - self.now:.0f}s exceeds host max {self.permissions.max_peace_duration_s:.0f}s'}
        if not _is_int(maxInfluence) or maxInfluence < 0:
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_max_influence',
                    'reason': f'maxInfluence must be an int >= 0, got {maxInfluence!r}'}

        ps = self._pair(peer)
        if expectedRevision is not None and expectedRevision != ps.revision:
            return {'ok': False, 'stage': 'refused', 'blocker': 'stale_revision',
                    'reason': f'expected pair revision {expectedRevision}, live is {ps.revision}'}

        # If peace already holds, record protection without sending a duplicate pact!
        already_peace = ps.status in PEACEFUL_STATUSES
        est_cost = 0 if already_peace else int(self.permissions.truce_influence_cost)
        if not already_peace:
            if est_cost > maxInfluence:
                return {'ok': False, 'stage': 'refused', 'blocker': 'cost_exceeds_max_influence',
                        'reason': f'truce requires {est_cost} Influence, above maxInfluence {maxInfluence}'}
            ok_budget, err_info = self.budget.check_resources({'Influence': est_cost}, self.now, self.stocks, self.permissions)
            if not ok_budget:
                return {'ok': False, 'stage': 'refused', **err_info}

        action = {
            'kind': 'seekTruce',
            'peer': peer,
            'by': by_f,
            'keepUntil': keep_f,
            'maxInfluence': int(maxInfluence),
            'standDown': bool(standDown),
            'strict': bool(strict),
        }
        try:
            goalspec.check_command_action(action)
        except ValueError as exc:
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_action', 'reason': str(exc)}
        canon = goalspec.canonical(action)

        existing, conflict = self._check_idempotency(decisionId, canon)
        if conflict is not None:
            return conflict
        if existing is not None:
            return {**existing.result_view(), 'duplicate': True}

        did = self._alloc_did(decisionId)
        try:
            pub = self._publish_v4(action, did, ps.revision)
        except (ValueError, OSError, TimeoutError) as exc:
            return {'ok': False, 'stage': 'failed', 'blocker': 'publish_error', 'reason': str(exc)}

        if est_cost > 0:
            self.budget.reserve(did, 'truce', {'Influence': est_cost}, self.now)

        stage = 'active' if already_peace else 'recorded'
        reason = 'already_at_peace_protection_active' if already_peace else 'truce_recorded_awaiting_send'
        rec = DecisionRecord(
            decision_id=did,
            kind='seekTruce',
            match=self.match or '',
            actor=self.faction,
            peer=peer,
            audience=audience or peer,
            action=action,
            action_canon=canon,
            stage=stage,
            reason=reason,
            next_opportunity=None if already_peace else 'next_diplomacy_tick',
            expected_rev=ps.revision,
            policy_rev=self.permissions.policy_rev,
            created_g=self.now,
            deadline_g=keep_f,
            accepted_commitment=True,
            release_terms='opponent_breach_or_expiry',
            details={'by': by_f, 'keepUntil': keep_f, 'costEstimate': est_cost, 'standDown': bool(standDown),
                     'published': pub is not None},
        )
        rec.history.append({'stage': stage, 'g': self.now, 'reason': reason})
        self.decisions[did] = rec
        ps.revision += 1
        return {
            'ok': True,
            'decisionId': did,
            'stage': stage,
            'reason': reason,
            'costEstimate': est_cost,
            'keepUntil': keep_f,
            'revision': rec.revision,
            'terms': copy.deepcopy(action),
        }

    # =========================================================================
    # 5. keepPeace
    # =========================================================================
    def keepPeace(self, peer: str, until, *, standDown: bool = False, decisionId: int | None = None,
                  audience: str | None = None, expectedRevision: int | None = None) -> dict:
        can_deal, blocker = self.permissions.can_deal()
        if not can_deal:
            return {'ok': False, 'stage': 'refused', 'blocker': blocker, 'reason': f'deal actions disabled: {blocker}'}
        if not self.permissions.allow_truce:
            return {'ok': False, 'stage': 'refused', 'blocker': 'truce_disallowed', 'reason': 'host disabled peace pledges'}
        if self.paused:
            return {'ok': False, 'stage': 'refused', 'blocker': 'paused', 'reason': 'match is paused'}
        if peer == self.faction:
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_peer', 'reason': 'invalid peer'}
        peer_ok, peer_blocker = self.permissions.peer_allowed(peer)
        if not peer_ok:
            return {'ok': False, 'stage': 'refused', 'blocker': peer_blocker, 'reason': f'peer {peer} blocked'}
        if not _is_pos_finite(until):
            return {'ok': False, 'stage': 'refused', 'blocker': 'unknown_deadline',
                    'reason': 'keepPeace requires an explicit known finite positive deadline (until)'}
        until_f = float(until)
        if until_f <= self.now:
            return {'ok': False, 'stage': 'refused', 'blocker': 'deadline_in_past',
                    'reason': f'until ({until_f}) must be after current game time {self.now}'}
        if until_f - self.now > self.permissions.max_peace_duration_s:
            return {'ok': False, 'stage': 'refused', 'blocker': 'duration_exceeds_limit',
                    'reason': f'peace duration exceeds host max {self.permissions.max_peace_duration_s:.0f}s'}

        ps = self._pair(peer)
        if ps.status not in PEACEFUL_STATUSES:
            return {'ok': False, 'stage': 'refused', 'blocker': 'not_at_peace',
                    'reason': f'keepPeace requires existing peace with {peer} (current status: {ps.status})'}
        if expectedRevision is not None and expectedRevision != ps.revision:
            return {'ok': False, 'stage': 'refused', 'blocker': 'stale_revision',
                    'reason': f'expected pair revision {expectedRevision}, live is {ps.revision}'}

        action = {'kind': 'keepPeace', 'peer': peer, 'until': until_f, 'standDown': bool(standDown)}
        try:
            goalspec.check_command_action(action)
        except ValueError as exc:
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_action', 'reason': str(exc)}
        canon = goalspec.canonical(action)

        existing, conflict = self._check_idempotency(decisionId, canon)
        if conflict is not None:
            return conflict
        if existing is not None:
            return {**existing.result_view(), 'duplicate': True}

        did = self._alloc_did(decisionId)
        try:
            pub = self._publish_v4(action, did, ps.revision)
        except (ValueError, OSError, TimeoutError) as exc:
            return {'ok': False, 'stage': 'failed', 'blocker': 'publish_error', 'reason': str(exc)}

        rec = DecisionRecord(
            decision_id=did,
            kind='keepPeace',
            match=self.match or '',
            actor=self.faction,
            peer=peer,
            audience=audience or peer,
            action=action,
            action_canon=canon,
            stage='active',
            reason='peace_protection_active',
            expected_rev=ps.revision,
            policy_rev=self.permissions.policy_rev,
            created_g=self.now,
            deadline_g=until_f,
            accepted_commitment=True,
            release_terms='opponent_breach_or_expiry',
            details={'keepUntil': until_f, 'standDown': bool(standDown), 'published': pub is not None},
        )
        rec.history.append({'stage': 'active', 'g': self.now, 'reason': rec.reason})
        self.decisions[did] = rec
        ps.revision += 1
        return {
            'ok': True,
            'decisionId': did,
            'stage': 'active',
            'reason': rec.reason,
            'keepUntil': until_f,
            'revision': rec.revision,
            'terms': copy.deepcopy(action),
        }

    # =========================================================================
    # 6. readCouncil (never exposes private ballots or unpublished plans)
    # =========================================================================
    def readCouncil(self, council: int | None = None) -> dict:
        num = council if council is not None else (self.latest_council_num or 1)
        if not _is_int(num) or num < 1:
            return {'ok': False, 'error': 'invalid_council', 'reason': f'council must be int >= 1, got {council!r}'}
        cs = self._council(num)
        live_inf = int(self.stocks.get('Influence', 0))
        tax_inf = int(self.permissions.tax_reserves.get('Influence', 0))
        avail_inf = self.budget.available('Influence', live_inf, tax_inf, self.permissions.allow_tax_reserve_spend)
        existing_pledge = next(
            (rec.commitment_view() for rec in self.decisions.values()
             if rec.kind == 'pledgeVote' and rec.action.get('council') == num and rec.is_active_commitment),
            None,
        )
        # Clearly mark forecast uncertainty before council opening.
        if cs.phase == 'pre_opening' and not cs.agenda_slots_known:
            uncertainty = {
                'predictedCharter': cs.predicted_charter,
                'charterCertainty': 'predicted' if cs.predicted_charter else 'unknown',
                'agendaSlotsKnown': False,
                'unknownSlots': True,
                'note': 'Pre-opening forecast: charter may change via investment and ordinary agenda slots are unknown until opening.',
            }
        else:
            uncertainty = {
                'predictedCharter': cs.predicted_charter,
                'charterCertainty': 'confirmed',
                'agendaSlotsKnown': cs.agenda_slots_known,
                'unknownSlots': not cs.agenda_slots_known,
                'note': 'Council agenda visible.' if cs.agenda_slots_known else 'Agenda partially known.',
            }
        return {
            'ok': True,
            'faction': self.faction,
            'council': num,
            'phase': cs.phase,
            'deadline': cs.deadline,
            'proposals': copy.deepcopy(cs.proposals),
            'legalChoices': copy.deepcopy(cs.legal_choices),
            'forecastUncertainty': uncertainty,
            'budget': {
                'liveInfluence': live_inf,
                'claimedInfluence': self.budget.active_claimed('Influence'),
                'availableInfluence': avail_inf,
                'usableVotes': cs.usable_votes,
                'voteReserve': cs.vote_reserve,
                'remainingRollingInfluence': self.budget.remaining_rolling('Influence', self.now, self.permissions),
            },
            'existingPledge': existing_pledge,
            'revision': cs.revision,
        }

    # =========================================================================
    # 7. pledgeVote
    # =========================================================================
    def pledgeVote(self, council: int, resolution: str, choice: dict, votes: int, maxInfluence: int, *,
                   decisionId: int | None = None, audience: str | None = None,
                   expectedRevision: int | None = None) -> dict:
        can_deal, blocker = self.permissions.can_deal()
        if not can_deal:
            return {'ok': False, 'stage': 'refused', 'blocker': blocker, 'reason': f'deal actions disabled: {blocker}'}
        if not self.permissions.allow_vote_pledge:
            return {'ok': False, 'stage': 'refused', 'blocker': 'vote_pledge_disallowed',
                    'reason': 'host disabled vote pledges'}
        if self.paused:
            return {'ok': False, 'stage': 'refused', 'blocker': 'paused', 'reason': 'match is paused'}

        action = {
            'kind': 'pledgeVote',
            'council': council,
            'resolution': resolution,
            'choice': copy.deepcopy(choice),
            'votes': votes,
            'maxInfluence': maxInfluence,
        }
        try:
            goalspec.check_command_action(action)
        except ValueError as exc:
            return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_pledge', 'reason': str(exc)}
        canon = goalspec.canonical(action)

        existing_dup, conflict = self._check_idempotency(decisionId, canon)
        if conflict is not None:
            return conflict
        if existing_dup is not None:
            return {**existing_dup.result_view(), 'duplicate': True}

        cs = self._council(council)
        if cs.phase == 'closed':
            return {'ok': False, 'stage': 'refused', 'blocker': 'council_closed',
                    'reason': f'council {council} is already closed'}
        if expectedRevision is not None and expectedRevision != cs.revision:
            return {'ok': False, 'stage': 'refused', 'blocker': 'stale_revision',
                    'reason': f'expected council revision {expectedRevision}, live is {cs.revision}'}

        # Reject conflicting active pledge on this (seat, council), even from a different partner!
        prior = next(
            (rec for rec in self.decisions.values()
             if rec.kind == 'pledgeVote' and rec.action.get('council') == council and rec.is_active_commitment),
            None,
        )
        if prior is not None:
            return {
                'ok': False,
                'stage': 'refused',
                'blocker': 'conflicting_pledge',
                'existingCommitmentId': prior.decision_id,
                'reason': f'council {council} already has an active vote pledge (decision #{prior.decision_id})',
            }

        # Estimate paid Influence needed to protect the pledge (raw votes minus resolution free votes).
        free_v = int(cs.free_votes.get(resolution, 0))
        paid_influence = max(0, int(votes) - free_v)
        if paid_influence > maxInfluence:
            return {
                'ok': False,
                'stage': 'refused',
                'blocker': 'cost_exceeds_max_influence',
                'costEstimate': paid_influence,
                'maxInfluence': maxInfluence,
                'reason': f'pledge requires {paid_influence} paid Influence, above whole-ballot cap {maxInfluence}',
            }

        if paid_influence > 0:
            ok_budget, err_info = self.budget.check_resources(
                {'Influence': paid_influence}, self.now, self.stocks, self.permissions
            )
            if not ok_budget:
                return {'ok': False, 'stage': 'refused', **err_info}

        did = self._alloc_did(decisionId)
        try:
            pub = self._publish_v4(action, did, cs.revision)
        except (ValueError, OSError, TimeoutError) as exc:
            return {'ok': False, 'stage': 'failed', 'blocker': 'publish_error', 'reason': str(exc)}

        if paid_influence > 0:
            self.budget.reserve(did, 'vote', {'Influence': paid_influence}, self.now)

        beneficiary = choice.get('faction') if isinstance(choice, dict) else None
        bound_conditions = {
            'council': council,
            'resolution': resolution,
            'choice': copy.deepcopy(choice),
            'votes': votes,
            'wholeBallotMaxInfluence': maxInfluence,
            'requiresAgendaMatch': not cs.agenda_slots_known,
            'beneficiary': beneficiary,
        }
        rec = DecisionRecord(
            decision_id=did,
            kind='pledgeVote',
            match=self.match or '',
            actor=self.faction,
            peer=audience or beneficiary,
            audience=audience,
            action=action,
            action_canon=canon,
            stage='recorded',
            reason='pledge_recorded',
            next_opportunity=cs.deadline or 'council_votes_phase',
            expected_rev=cs.revision,
            policy_rev=self.permissions.policy_rev,
            created_g=self.now,
            deadline_g=cs.deadline,
            accepted_commitment=True,
            release_terms='council_close_or_resolution_absent',
            details={'boundConditions': bound_conditions, 'costEstimate': paid_influence,
                     'published': pub is not None},
        )
        rec.history.append({'stage': 'recorded', 'g': self.now, 'reason': rec.reason})
        self.decisions[did] = rec
        cs.revision += 1
        return {
            'ok': True,
            'decisionId': did,
            'stage': 'recorded',
            'reason': rec.reason,
            'boundConditions': bound_conditions,
            'costEstimate': paid_influence,
            'revision': rec.revision,
            'remainingLimits': self._remaining_limits(),
        }

    # =========================================================================
    # 8. readCommitments (strict audience filtering!)
    # =========================================================================
    def readCommitments(self, audience: str | None = None) -> dict:
        items = []
        for rec in self.decisions.values():
            if not rec.is_active_commitment:
                continue
            if audience is not None:
                # Strict audience isolation: never leak private commitments made to another party!
                if rec.audience is not None:
                    if rec.audience != audience:
                        continue
                elif rec.peer != audience:
                    continue
            items.append(rec.commitment_view())
        return {
            'ok': True,
            'faction': self.faction,
            'audience': audience,
            'commitments': items,
            'remainingLimits': self._remaining_limits(),
            'activeClaims': self.budget.active_claims_summary(),
        }

    # =========================================================================
    # 9. reviseDecision
    # =========================================================================
    def reviseDecision(self, id: int, expectedRevision: int, replacement, *,
                       renegotiated: bool = False, authorizeBreach: bool = False,
                       breachCause: str = '') -> dict:
        if not _is_int(id) or id not in self.decisions:
            return {'ok': False, 'stage': 'refused', 'blocker': 'unknown_decision',
                    'reason': f'decisionId {id!r} not found'}
        rec = self.decisions[id]
        if expectedRevision != rec.revision:
            return {'ok': False, 'stage': 'refused', 'blocker': 'stale_revision',
                    'reason': f'expected revision {expectedRevision}, current is {rec.revision}'}

        # Never rewrite a sent offer or committed/verified ballot!
        if rec.is_immutable:
            return {'ok': False, 'stage': 'refused', 'blocker': 'immutable_stage',
                    'reason': f'cannot revise decision #{id} in immutable stage {rec.stage!r}'}

        if replacement is not None:
            try:
                goalspec.check_command_action(replacement, _allow_revise=False)
            except ValueError as exc:
                return {'ok': False, 'stage': 'refused', 'blocker': 'invalid_replacement', 'reason': str(exc)}

        # Accepted promises require release terms, explicit renegotiation, or host-authorized breach.
        if rec.accepted_commitment and rec.stage in ('active', 'recorded', 'placed'):
            if not (rec.release_satisfied or renegotiated or authorizeBreach):
                return {'ok': False, 'stage': 'refused', 'blocker': 'commitment_protected',
                        'reason': f'decision #{id} is an accepted commitment; requires release terms, explicit renegotiation, or host-authorized breach'}
            if authorizeBreach and not (rec.release_satisfied or renegotiated):
                if not self.permissions.allow_betrayal:
                    return {'ok': False, 'stage': 'refused', 'blocker': 'host_betrayal_ban',
                            'reason': 'host permissions forbid voluntary betrayal of accepted commitments'}
                # Record voluntary betrayal BEFORE acting.
                rec.revision += 1
                rec.transition('betrayed', self.now, breachCause or 'voluntary_betrayal', voluntary=True)
                self.budget.release(id)
                return {
                    'ok': True,
                    'decisionId': id,
                    'stage': 'betrayed',
                    'reason': rec.reason,
                    'revision': rec.revision,
                }

        # Validate replacement resource delta BEFORE releasing prior obligation!
        rev_action = {'kind': 'reviseDecision', 'id': id, 'expectedRevision': expectedRevision, 'replacement': replacement}
        goalspec.check_command_action(rev_action)
        try:
            self._publish_v4(rev_action, self._alloc_did(), rec.revision)
        except (ValueError, OSError, TimeoutError) as exc:
            return {'ok': False, 'stage': 'failed', 'blocker': 'publish_error', 'reason': str(exc)}

        if replacement is None:
            rec.revision += 1
            rec.transition('cancelled', self.now, 'withdrawn_by_revision')
            self.budget.release(id)
            return {'ok': True, 'decisionId': id, 'stage': 'cancelled', 'revision': rec.revision}

        rec.action = copy.deepcopy(replacement)
        rec.action_canon = goalspec.canonical(replacement)
        rec.revision += 1
        rec.transition('recorded', self.now, 'revised')
        return {'ok': True, 'decisionId': id, 'stage': rec.stage, 'revision': rec.revision,
                'action': copy.deepcopy(rec.action)}

    # =========================================================================
    # 10. getResult
    # =========================================================================
    def getResult(self, id) -> dict:
        if isinstance(id, str) and id in self.quotes:
            q = self.quotes[id]
            expired = self.now > q.valid_until
            return {
                'ok': True,
                'quoteId': id,
                'kind': 'quoteTrade',
                'peer': q.peer,
                'stage': 'expired' if expired else 'quoted',
                'reason': 'quote_expired' if expired else 'valid_quote',
                'nextOpportunity': None if expired else q.valid_until,
                'terms': q.view(),
            }
        if not _is_int(id) or id not in self.decisions:
            return {
                'ok': False,
                'error': 'unknown_decision',
                'stage': 'unknown',
                'reason': f'no decision or quote with id {id!r}',
                'nextOpportunity': None,
            }
        return self.decisions[id].result_view()

    # =========================================================================
    # 11. reply (strictly grounded transactional renderer)
    # =========================================================================
    def reply(self, thread: str, speechAct: str, resultId=None, tone: str = 'neutral', freeText: str = '') -> dict:
        """Render a grounded player-facing message.

        All transactional quantities, promise scopes, and action statuses are derived STRICTLY
        from verified records (`quotes` / `decisions`). Any attempt to emit a confirmation
        without a matching verified record is rejected with `unverified_claim`.
        """
        if not isinstance(thread, str) or not thread:
            return {'ok': False, 'error': 'invalid_thread', 'reason': 'thread must be a non-empty string'}
        if not isinstance(speechAct, str) or not speechAct:
            return {'ok': False, 'error': 'invalid_speech_act', 'reason': 'speechAct must be a non-empty string'}

        prefix = _tone_prefix(tone)

        # ---- Non-transactional / conversational speech acts
        if speechAct in ('free', 'clarify', 'decline', 'counter', 'acknowledge', 'explain_breach'):
            body = (freeText or '').strip()
            if not body:
                defaults = {
                    'clarify': 'Clarify who sends which resource and whether the pact must come first.',
                    'decline': 'I must decline those terms.',
                    'counter': 'Those terms will not do; propose a better offer.',
                    'acknowledge': 'Understood.',
                    'explain_breach': 'Our truce was broken; we are responding accordingly.',
                    'free': 'Speak plainly.',
                }
                body = defaults[speechAct]
            if resultId is not None:
                res = self.getResult(resultId)
                if not res.get('ok'):
                    return {'ok': False, 'error': 'unknown_result', 'reason': res.get('reason', 'unknown resultId')}
                if speechAct == 'explain_breach' and res.get('stage') != 'betrayed':
                    return {'ok': False, 'error': 'unverified_claim',
                            'reason': f'explain_breach requires stage betrayed, got {res.get("stage")}',
                            'actualStage': res.get('stage')}
            return {
                'ok': True,
                'thread': thread,
                'speechAct': speechAct,
                'resultId': resultId,
                'tone': tone,
                'grounded': True,
                'text': f'{prefix}{body}',
            }

        # ---- Transactional speech acts: MUST resolve a verified quote or decision record!
        if resultId is None:
            return {'ok': False, 'error': 'unverified_claim',
                    'reason': f'transactional speechAct {speechAct!r} requires a verified resultId'}

        if speechAct == 'quote_offer':
            if not isinstance(resultId, str) or resultId not in self.quotes:
                return {'ok': False, 'error': 'unverified_claim',
                        'reason': f'quote_offer requires a valid quoteId, got {resultId!r}'}
            q = self.quotes[resultId]
            if self.now > q.valid_until:
                return {'ok': False, 'error': 'unverified_claim',
                        'reason': f'quote {resultId} is expired', 'actualStage': 'expired'}
            give_txt = _format_legs(q.give)
            ask_txt = _format_legs(q.ask)
            verb = 'I can offer' if q.direction == 'send' else 'I can accept your offer of'
            if q.direction == 'send':
                fact = f'{verb} {give_txt} for {ask_txt}.'
            else:
                fact = f'{verb} {ask_txt} in exchange for my {give_txt}.'
            return {'ok': True, 'thread': thread, 'speechAct': speechAct, 'resultId': resultId,
                    'stage': 'quoted', 'tone': tone, 'grounded': True, 'text': f'{prefix}{fact}'}

        if not _is_int(resultId) or resultId not in self.decisions:
            return {'ok': False, 'error': 'unverified_claim',
                    'reason': f'unknown decisionId {resultId!r} for {speechAct!r}'}
        rec = self.decisions[resultId]

        if speechAct == 'offer_sent':
            if rec.stage not in ('sent', 'active', 'verified'):
                return {'ok': False, 'error': 'unverified_claim',
                        'reason': f'offer_sent requires verified sent stage, current stage is {rec.stage!r}',
                        'actualStage': rec.stage}
            if rec.kind == 'commitTrade':
                give_txt = _format_legs(rec.action.get('give', []))
                ask_txt = _format_legs(rec.action.get('ask', []))
                fact = f'Offer sent: {give_txt} for {ask_txt} to {rec.peer}.'
            else:
                fact = f'My envoy has brought you terms ({rec.kind} #{rec.decision_id}).'
            return {'ok': True, 'thread': thread, 'speechAct': speechAct, 'resultId': resultId,
                    'stage': rec.stage, 'tone': tone, 'grounded': True, 'text': f'{prefix}{fact}'}

        if speechAct == 'truce_sent':
            if rec.kind != 'seekTruce' or rec.stage not in ('sent', 'active', 'verified'):
                return {'ok': False, 'error': 'unverified_claim',
                        'reason': f'truce_sent requires seekTruce in sent/active stage, got {rec.kind}:{rec.stage}',
                        'actualStage': rec.stage}
            fact = f'My envoy has brought you truce terms through g={round(rec.action["keepUntil"])}.'
            return {'ok': True, 'thread': thread, 'speechAct': speechAct, 'resultId': resultId,
                    'stage': rec.stage, 'tone': tone, 'grounded': True, 'text': f'{prefix}{fact}'}

        if speechAct == 'peace_active':
            if rec.kind not in ('seekTruce', 'keepPeace') or rec.stage not in ('active', 'verified'):
                return {'ok': False, 'error': 'unverified_claim',
                        'reason': f'peace_active requires verified active peace, current stage is {rec.stage!r}',
                        'actualStage': rec.stage}
            ps = self._pair(rec.peer or '')
            if ps.status not in PEACEFUL_STATUSES:
                return {'ok': False, 'error': 'unverified_claim',
                        'reason': f'live relationship with {rec.peer} is {ps.status!r}, not Peace',
                        'actualStage': ps.status}
            until_g = rec.action.get('keepUntil', rec.action.get('until'))
            fact = f'We have peace through g={round(until_g)}.'
            return {'ok': True, 'thread': thread, 'speechAct': speechAct, 'resultId': resultId,
                    'stage': rec.stage, 'tone': tone, 'grounded': True, 'text': f'{prefix}{fact}'}

        if speechAct == 'vote_pledged':
            if rec.kind != 'pledgeVote' or rec.stage not in ('recorded', 'placed', 'committed', 'verified'):
                return {'ok': False, 'error': 'unverified_claim',
                        'reason': f'vote_pledged requires recorded/placed/committed/verified pledgeVote, got {rec.stage!r}',
                        'actualStage': rec.stage}
            council = rec.action['council']
            res_name = rec.action['resolution']
            votes = rec.action['votes']
            choice_str = _choice_text(rec.action['choice'])
            cond = rec.details.get('boundConditions', {}).get('requiresAgendaMatch', True)
            if cond:
                fact = (f'If {res_name} appears on council {council}, I pledge {votes} votes ({choice_str}) '
                        f'within a whole-ballot cap of {rec.action["maxInfluence"]} Influence.')
            else:
                fact = (f'For {res_name} on council {council}, I pledge {votes} votes ({choice_str}) '
                        f'within a whole-ballot cap of {rec.action["maxInfluence"]} Influence.')
            return {'ok': True, 'thread': thread, 'speechAct': speechAct, 'resultId': resultId,
                    'stage': rec.stage, 'tone': tone, 'grounded': True, 'text': f'{prefix}{fact}'}

        if speechAct == 'vote_placed':
            if rec.kind != 'pledgeVote' or rec.stage not in ('placed', 'committed', 'verified'):
                return {'ok': False, 'error': 'unverified_claim',
                        'reason': f'vote_placed requires placed/committed/verified stage, got {rec.stage!r}',
                        'actualStage': rec.stage}
            fact = f'{rec.action["votes"]} votes ({_choice_text(rec.action["choice"])}) are placed on {rec.action["resolution"]} for council {rec.action["council"]}.'
            return {'ok': True, 'thread': thread, 'speechAct': speechAct, 'resultId': resultId,
                    'stage': rec.stage, 'tone': tone, 'grounded': True, 'text': f'{prefix}{fact}'}

        if speechAct == 'vote_verified':
            if rec.kind != 'pledgeVote' or rec.stage != 'verified':
                return {'ok': False, 'error': 'unverified_claim',
                        'reason': f'vote_verified requires verified closed council outcome, current stage is {rec.stage!r}',
                        'actualStage': rec.stage}
            votes = rec.details.get('verifiedVotes', rec.action['votes'])
            choice = rec.action['choice']
            if choice.get('abstain'):
                core = f'I abstained with 0 votes on {rec.action["resolution"]}.'
            elif choice.get('faction') and choice.get('faction') in (thread, rec.audience):
                core = f'I cast {votes} for you.'
            else:
                core = f'I cast {votes} for {_choice_text(choice)}.'
            won = rec.details.get('motionWon')
            if won is True:
                outcome = ' The motion passed.'
            elif won is False:
                outcome = ' The motion lost.'
            else:
                outcome = ''
            return {'ok': True, 'thread': thread, 'speechAct': speechAct, 'resultId': resultId,
                    'stage': 'verified', 'tone': tone, 'grounded': True, 'text': f'{prefix}{core}{outcome}'}

        if speechAct in ('action_failed', 'stock_gone', 'refused', 'inapplicable'):
            if rec.stage not in ('refused', 'failed', 'inapplicable', 'expired', 'betrayed', 'unknown'):
                return {'ok': False, 'error': 'unverified_claim',
                        'reason': f'{speechAct!r} requires a non-success stage, got {rec.stage!r}',
                        'actualStage': rec.stage}
            why = rec.reason or rec.stage
            if speechAct == 'stock_gone':
                fact = f'My stock is no longer sufficient ({why}); the trade cannot be sent.'
            elif speechAct == 'inapplicable':
                fact = f'The condition did not occur ({why}), so the obligation did not trigger.'
            elif speechAct == 'refused':
                fact = f'The offer was refused ({why}).'
            else:
                fact = f'Action #{rec.decision_id} ended in {rec.stage} ({why}).'
            return {'ok': True, 'thread': thread, 'speechAct': speechAct, 'resultId': resultId,
                    'stage': rec.stage, 'tone': tone, 'grounded': True, 'text': f'{prefix}{fact}'}

        return {'ok': False, 'error': 'unknown_speech_act', 'reason': f'unsupported speechAct {speechAct!r}'}


def _choice_text(choice: dict) -> str:
    if 'faction' in choice:
        return str(choice['faction'])
    if 'support' in choice:
        return 'Yes' if choice['support'] else 'No'
    if choice.get('abstain'):
        return 'Abstain'
    return str(choice)


def _tone_prefix(tone: str) -> str:
    return {
        'honorable': 'By my word: ',
        'opportunist': 'Listen closely: ',
        'ruthless': 'Hear this: ',
        'pragmatic': '',
        'formal': 'Officially: ',
        'terse': '',
        'neutral': '',
    }.get(tone, '')
