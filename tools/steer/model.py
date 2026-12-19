"""Data shapes of the steering sidecar, named before any logic.

Everything that crosses a module boundary is one of these. Times are game seconds (the `g` of a log row = State.time,
the clock goal updates use). All numbers in `Limits` are the doc's proposals ([H]: no match has tested them).

    row (aireport.parse_lines dict) --DigestBuilder--> digest (dict, <= 4 KB JSON)
                                    --EventDetector--> Event --EventQueue--> call
    call: provider.decide(digest, events) -> Edit --Guards--> Verdict --> goalfeed (or nothing, dry run)
    every Edit that reaches Guards is one LedgerEntry; its Expect is read back at review_g (hit | miss)."""
from dataclasses import dataclass, field

DOMAIN_GOAL = 'goal'  # Step 1: capture goals through goalfeed
DOMAIN_RULE = 'rule'  # step 9: the faction's adviser roleplay rules (goals file v2 op `rules`)
DOMAIN_REQUEST = 'request'  # v3: one exact request from the digest's menu (goals file op `request`)
OP_SET, OP_CLEAR, OP_NOOP, OP_RULES, OP_REQUEST = 'set', 'clear', 'noop', 'rules', 'request'
RULE_KIND = 'forbidDeclaration'  # the one rule kind (goalspec.RULE_KINDS)
CH_ADD, CH_CHANGE, CH_REMOVE = 'add', 'change', 'remove'
CHANGE_OPS = (CH_ADD, CH_CHANGE, CH_REMOVE)
SRC_ADV, SRC_SCN = 'adv', 'scn'  # who owns a rule: this sidecar's adviser list, or the scenario (read-only)
PRIORITIES = ('normal', 'high')
P0, P1, P2 = 0, 1, 2  # event priorities: a commitment ended, a measured gap, the heartbeat

# digest numbers an Expect may name, and which way each should move to count as a hit
METRICS = ('structs', 'armies', 'sol', 'wat', 'win_eta')
DIRS = ('up', 'down')

# reject reasons a Guards verdict can carry (Verdict.reason); `ok` is the accepted one
REASONS = ('ok', 'noop', 'expect', 'target', 'locked', 'bar', 'duplicate', 'dwell', 'flip', 'trigger', 'budget',
           'stale', 'nothing', 'faction', 'rule', 'menu', 'unsupported', 'busy', 'request',
           'expired', 'changed', 'no_session', 'capacity', 'conversation')


@dataclass(frozen=True)
class Limits:
    """Guard and queue numbers. Defaults are the doc's proposals; the command line may override a few."""
    dwell: float = 180.0        # min game s between two accepted goal edits (section 3 table)
    flip_window: float = 600.0  # a target the LLM dropped may not return for this long (no return)
    window: float = 600.0       # edit-budget window
    budget_goal: int = 2        # accepted goal edits per window
    budget_total: int = 4       # accepted edits per window, all domains (a rule edit counts every rule it changes)
    budget_rule: int = 3        # changed rules per window (an add, a new expiry and a removal each count one)
    budget_request: int = 2     # accepted requests per window
    req_on: bool = True         # False: no request menu in the digest, every request edit refused
    req_ttl: float = 300.0      # game s a request lives after the observation it was decided on (goalspec.REQUEST_MAX_S bounds it)
    req_queue: int = 1          # requests that may wait behind the one in flight (the publisher holds them)
    req_grace: float = 30.0     # game s past a request's expiry the sidecar waits for the game's own report before it gives up
    menu_max: int = 4           # menu entries the digest offers
    rules_on: bool = True       # False: no rule menu in the digest, every rule edit refused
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
class RuleChange:
    """One change to the faction's adviser rule list. add: `faction` (victim kind) + `until`; change: `id` + new
    `until`; remove: `id`. until = absolute game s, None = the whole match."""
    op: str
    id: int = 0
    faction: str = ''
    until: float = None

    def label(self):
        t = '*' if self.until is None else round(self.until)
        return {CH_ADD: f'+{self.faction}@{t}', CH_CHANGE: f'~{self.id}@{t}'}.get(self.op, f'-{self.id}')


@dataclass(frozen=True)
class Rule:
    id: int
    faction: str   # the victim
    until: float   # None = the whole match
    src: str = SRC_ADV

    def view(self):
        return {'id': self.id, 'to': self.faction, 'until': None if self.until is None else round(self.until), 'src': self.src}


def resolve_rules(table, changes):
    """(adviser list after `changes`, error text or ''). `table`: every active Rule (adviser and scenario) of the
    faction. Ids a change names must be adviser rules in the table; a scenario rule or an unknown id is an error. New
    rules carry id 0 (the sidecar numbers them when the game accepts the list)."""
    adv = {r.id: r for r in table if r.src == SRC_ADV}
    scn = {r.id for r in table if r.src == SRC_SCN}
    taken = {r.faction for r in table}
    added, err = [], ''
    for c in changes:
        if c.op not in CHANGE_OPS:
            err = err or f'op {c.op}'
        elif c.op == CH_ADD:
            if c.faction in taken:
                err = err or f'{c.faction} already has a rule'
            taken.add(c.faction)
            added.append(Rule(0, c.faction, c.until))
        elif c.id in scn:
            err = err or f'id {c.id} is a scenario rule'
        elif c.id not in adv:
            err = err or f'id {c.id} unknown'
        elif c.op == CH_CHANGE:
            adv[c.id] = Rule(c.id, adv[c.id].faction, c.until)
        else:
            taken.discard(adv.pop(c.id).faction)
    return list(adv.values()) + added, err


def request_edit(menu_id, base_req_rev, trigger='', why=''):
    """A request edit: only the menu id the provider chose; the executable action is the sidecar's own menu entry."""
    return Edit(OP_REQUEST, domain=DOMAIN_REQUEST, menu_id=menu_id, base_req_rev=base_req_rev, trigger=trigger, why=why)


def rules_edit(changes, base_rev, trigger='', why='', force=False):
    return Edit(OP_RULES, trigger=trigger, why=why, domain=DOMAIN_RULE, changes=tuple(changes), base_rev=base_rev,
                force=force)


@dataclass(frozen=True)
class Edit:
    """A provider's answer. op noop = no change (the default reply); clear = back to the default plan (free);
    set = capture goal on target_id; rules = `changes` to the adviser rule list, bound to `base_rev` (the rules
    revision of the digest it chose from). `force` (the scripted provider only) publishes a rules edit even when the
    guards refused it, to show the game's own refusal. `trigger` names an Event kind of this call; `why` stays in the
    sidecar."""
    op: str
    target_id: int = 0
    priority: str = 'normal'
    kind: str = 'capture'  # goalspec.KINDS; recover / victory carry no target
    trigger: str = ''
    why: str = ''
    expect: Expect = None
    domain: str = DOMAIN_GOAL
    changes: tuple = ()
    base_rev: int = None
    force: bool = False
    menu_id: int = 0            # op request: the id of the digest's menu entry (never an action the provider wrote)
    base_req_rev: int = None    # op request: the request-slot revision of the digest it chose from

    def label(self):
        if self.op == OP_REQUEST:
            return f'request #{self.menu_id}'
        if self.op == OP_RULES:
            return 'rules ' + ' '.join(c.label() for c in self.changes)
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
