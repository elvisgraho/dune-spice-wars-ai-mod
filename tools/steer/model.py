"""Data shapes of the steering sidecar (docs/strategy/LLM-STEERING.md sections 2-4), named before any logic.

Everything that crosses a module boundary is one of these. Times are game seconds (the `g` of a log row = State.time,
the clock goal updates use). All numbers in `Limits` are the doc's proposals ([H]: no match has tested them).

    row (aireport.parse_lines dict) --DigestBuilder--> digest (dict, <= 4 KB JSON)
                                    --EventDetector--> Event --EventQueue--> call
    call: provider.decide(digest, events) -> Edit --Guards--> Verdict --> goalfeed (or nothing, dry run)
    every Edit that reaches Guards is one LedgerEntry; its Expect is read back at review_g (hit | miss)."""
from dataclasses import dataclass, field

DOMAIN_GOAL = 'goal'  # the only domain of Step 1: capture goals through goalfeed
OP_SET, OP_CLEAR, OP_NOOP = 'set', 'clear', 'noop'
PRIORITIES = ('normal', 'high')
P0, P1, P2 = 0, 1, 2  # event priorities: a commitment ended, a measured gap, the heartbeat

# digest numbers an Expect may name, and which way each should move to count as a hit
METRICS = ('structs', 'armies', 'sol', 'wat', 'win_eta')
DIRS = ('up', 'down')

# reject reasons a Guards verdict can carry (Verdict.reason); `ok` is the accepted one
REASONS = ('ok', 'noop', 'expect', 'target', 'locked', 'bar', 'duplicate', 'dwell', 'flip', 'trigger', 'budget',
           'stale', 'nothing', 'faction')


@dataclass(frozen=True)
class Limits:
    """Guard and queue numbers. Defaults are the doc's proposals; the command line may override a few."""
    dwell: float = 180.0        # min game s between two accepted goal edits (section 3 table)
    flip_window: float = 600.0  # a target the LLM dropped may not return for this long (no return)
    window: float = 600.0       # edit-budget window
    budget_goal: int = 2        # accepted goal edits per window
    budget_total: int = 4       # accepted edits per window, all domains
    lock_misses: int = 2        # misses in a row that lock a domain
    lock_s: float = 900.0       # how long a locked domain runs on its default
    stale_s: float = 120.0      # an edit may act on a view at most this old (matches rules/goals.py GOAL_STALE_MAX)
    review_min: float = 120.0   # an Expect reviews at least this long after the edit
    review_max: float = 1200.0
    expiry_slack: float = 120.0  # a goal lapses this long after its review
    wake: float = 20.0          # wait after the first queued event so related ones arrive in one call
    min_gap: float = 60.0       # between two calls for one faction
    p0_gap: float = 20.0        # ... when a P0 event is queued
    queue_cap: int = 16
    heartbeat: float = 600.0    # P2 event period
    targets_max: int = 5
    missions_max: int = 6
    ledger_tail: int = 8
    digest_soft: int = 2048     # bytes the digest is trimmed toward
    digest_hard: int = 4096     # bytes it never exceeds


@dataclass(frozen=True)
class Event:
    kind: str       # e.g. goal_done, posture, odead3, heartbeat
    subject: str    # what it is about: a target id, a resource, a faction; '' when none
    prio: int       # P0..P2
    g: float
    detail: dict = field(default_factory=dict, compare=False)

    @property
    def key(self):
        return (self.kind, self.subject)

    def brief(self):
        return {'k': self.kind, 's': self.subject, 'p': self.prio, 'g': round(self.g), **self.detail}


@dataclass(frozen=True)
class Expect:
    """What an edit promises: `metric` (from METRICS) moves `dir` by at least `by` between the edit and review_g."""
    metric: str
    dir: str
    by: float
    review_g: float


@dataclass(frozen=True)
class Edit:
    """A provider's answer. op noop = no change (the default reply); clear = back to the default plan (free);
    set = capture goal on target_id. `trigger` names an Event kind of this call; `why` stays in the sidecar."""
    op: str
    target_id: int = 0
    priority: str = 'normal'
    kind: str = 'capture'  # goalspec.KINDS; recover / victory carry no target
    trigger: str = ''
    why: str = ''
    expect: Expect = None
    domain: str = DOMAIN_GOAL

    def label(self):
        return 'noop' if self.op == OP_NOOP else 'clear' if self.op == OP_CLEAR else f'{self.kind} {self.target_id} {self.priority}'


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str  # one of REASONS


@dataclass
class LedgerEntry:
    """One decision. status: active (accepted, awaiting review), closed (reviewed: outcome hit | miss), rejected
    (a guard said no; reason says which), noop. `base` is the Expect metric when the edit was accepted."""
    rev: int
    g: float
    domain: str
    edit: str
    trigger: str
    why: str
    status: str
    reason: str = ''
    expect: dict = None
    base: float = None
    outcome: str = None
    target_id: int = 0

    def brief(self):
        d = {'rev': self.rev, 'g': round(self.g), 'edit': self.edit, 'st': self.status}
        if self.reason and self.reason != 'ok':
            d['why'] = self.reason
        if self.expect:
            d['exp'] = f"{self.expect['metric']} {self.expect['dir']}@{round(self.expect['review_g'])}"
        if self.outcome:
            d['out'] = self.outcome
        return d
