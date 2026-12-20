"""The sidecar's book of v3 requests and v4 commands (docs/AUTONOMOUS-DIPLOMACY.md §4; docs/LLM-STEERING.md §1).

One request is one exact action the faction's game-side owner executes once or explains. The book follows each from the
frozen menu entry the provider chose to the game's last report, and keeps the stages apart: admission (`gack`), attempt,
send, settlement (`greq` / `gcmd` rows) and effect (what the faction later observed). It never decides: guards.py judges
an edit, the sidecar publishes, this module only remembers, freezes snapshots, validates against live menus, and
reconciles game facts."""
import hashlib
import json
import zlib
from collections import deque
from dataclasses import dataclass, field

from goalspec import (COMMAND_CAP_BITS, COMMAND_STAGES, COMMAND_TERMINAL_STAGES, REQUEST_KINDS, REQUEST_MAX_S,
                      TERMINAL_STAGES, canonical)
from steer.normalize import normalize_row

RANK = {'admitted': 1, 'attempt': 2, 'sent': 3, **{s: 4 for s in TERMINAL_STAGES}, 'cancelled': 4, 'effect': 5}
ENDED = ('rejected', 'cancelled', *TERMINAL_STAGES)

CMD_RANK = {
    'admitted': 1,
    'recorded': 2,
    'attempt': 2,
    'placed': 3,
    'sent': 3,
    'committed': 4,
    **{s: 5 for s in COMMAND_TERMINAL_STAGES},
    'effect': 6,
}
CMD_ENDED = ('rejected', *COMMAND_TERMINAL_STAGES)

QUOTE_ID_BASE = 1_000_000
QUOTE_ID_SPAN = 800_000


def menu_action_id(kind, action):
    """Deterministic immutable identity for a canonical menu action."""
    digest = hashlib.sha256(canonical(action).encode('utf-8')).hexdigest()[:16]
    return f'{kind}:{digest}'


def stable_menu_int(base, span, key_text):
    """Deterministic positive integer menu id in [base, base + span) that does not depend on sort order."""
    return base + (zlib.crc32(key_text.encode('utf-8')) & 0xFFFFFFFF) % span


@dataclass
class Req:
    rid: int
    kind: str
    action: dict
    menu_id: int = 0
    observed: float = 0.0
    expires: float = 0.0
    rev: int = None            # the revision the publisher gave it; None while queued
    state: str = 'queued'      # queued | written | admitted | attempt | sent | rejected | cancelled | terminal stage
    why: str = ''
    stages: dict = field(default_factory=dict)  # stage -> game s first seen
    rank: int = 0
    late: int = 0              # reports that arrived behind a stage already seen
    dup: int = 0               # `duplicate` acks
    owner: str = ''
    eng: str = ''
    link: int = 0
    cost: float = 0.0
    nx: float = 0.0
    adopted: bool = False      # learned from a row, not written by this sidecar
    action_id: str = ''
    policy_rev: int = 0
    conversation_rev: int = 0
    cancel_pending: bool = False  # pre-take cancellation requested; requires game ack before state == 'cancelled'

    @property
    def ended(self):
        return self.state in ENDED

    def brief(self):
        d = {'rid': self.rid, 'k': self.kind, 'st': self.state, 'stages': {k: round(v) for k, v in self.stages.items()}}
        if self.menu_id:
            d['menu'] = self.menu_id
        for key in ('why', 'owner', 'eng'):
            if getattr(self, key):
                d[key] = getattr(self, key)
        if self.link:
            d['link'] = self.link
        if self.cost:
            d['cost'] = round(self.cost)
        if self.nx:
            d['next'] = round(self.nx)
        if self.late:
            d['late'] = self.late
        if self.cancel_pending:
            d['cancel_pending'] = True
        return d


@dataclass
class Cmd:
    """Tracked v4 command (op `command`, rows `gack` op='command' and `gcmd`)."""
    did: int
    kind: str
    action: dict = field(default_factory=dict)
    observed: float = 0.0
    expires: float = 0.0
    rev: int = None
    policy_rev: int = 0
    expected_rev: int = 0
    state: str = 'queued'
    why: str = ''
    stages: dict = field(default_factory=dict)
    rank: int = 0
    late: int = 0
    dup: int = 0
    adopted: bool = False
    cancel_pending: bool = False

    @property
    def ended(self):
        return self.state in CMD_ENDED

    def brief(self):
        d = {'did': self.did, 'k': self.kind, 'st': self.state, 'stages': {k: round(v) for k, v in self.stages.items()}}
        if self.why:
            d['why'] = self.why
        if self.late:
            d['late'] = self.late
        if self.cancel_pending:
            d['cancel_pending'] = True
        return d


@dataclass(frozen=True)
class MenuItem:
    """`action` is what is published (goalspec.ACTION keys; built by the sidecar, never by the provider); `view` is what the
    provider reads; `until` the game s after which the entry is withheld (a quote's deadline), None = while the session
    lasts. `action_id` is the immutable content identity; `costs` holds structured cost bounds."""
    id: int
    kind: str
    action: dict
    view: dict = field(default_factory=dict, compare=False)
    until: float = None
    action_id: str = ''
    costs: dict = field(default_factory=dict, compare=False)

    @property
    def immutable_id(self):
        return self.action_id or menu_action_id(self.kind, self.action)

    @property
    def canonical_action(self):
        return canonical(self.action)


@dataclass(frozen=True)
class FrozenEntry:
    """Immutable snapshot of one menu entry actually shown to a provider, keyed by (session, actor, kind, action_id)."""
    session: str
    actor: str
    kind: str
    action_id: str
    menu_id: int
    action_canonical: str
    costs_canonical: str
    policy_rev: int
    req_rev: int
    observed: float
    until: float
    expires: float

    @property
    def key(self):
        return (self.session, self.actor, self.kind, self.action_id)

    def action_copy(self):
        return json.loads(self.action_canonical)

    def costs_copy(self):
        return json.loads(self.costs_canonical)


@dataclass(frozen=True)
class FrozenMenu:
    """Immutable snapshot of the exact menu entries shown to a provider during one decide() call."""
    session: str
    actor: str
    observed: float
    policy_rev: int
    req_rev: int
    conversation_rev: int
    entries: tuple  # tuple[FrozenEntry, ...]

    def get(self, menu_id):
        for entry in self.entries:
            if entry.menu_id == menu_id:
                return entry
        return None

    def get_key(self, key):
        for entry in self.entries:
            if entry.key == key:
                return entry
        return None


def _qid_text(qid):
    if isinstance(qid, bool) or not isinstance(qid, (int, float)):
        return 'q0'
    if isinstance(qid, float) and qid.is_integer():
        return f'q{int(qid)}'
    return f'q{qid}'


def quote_item(row, menu_id=None, faction=None):
    """The menu entry of one game `tquote` row, or None when the row is not this faction's, lacks terms or has no deadline.
    The action is built here from normalized row numbers, never from provider text. When `menu_id` is None, assigns a
    deterministic non-colliding integer id in [QUOTE_ID_BASE, QUOTE_ID_BASE + QUOTE_ID_SPAN)."""
    row = normalize_row(row)
    if row.get('e') != 'tquote' or row.get('f') != faction or not row.get('to'):
        return None
    give = [{'res': row[k], 'qty': row[q]} for k, q in (('gv', 'gq'), ('gv2', 'gq2'))
            if isinstance(row.get(k), str) and row.get(k) and isinstance(row.get(q), int) and row[q] > 0]
    if (not give or not isinstance(row.get('av'), str) or not row.get('av')
            or not isinstance(row.get('aq'), int) or row['aq'] <= 0
            or isinstance(row.get('until'), bool) or not isinstance(row.get('until'), (int, float))):
        return None
    ask = [{'res': row['av'], 'qty': row['aq']}]
    qid = _qid_text(row.get('qid', 0))
    action = {'kind': 'proposeTrade', 'to': row['to'], 'style': 'Normal', 'give': give, 'ask': ask, 'treaties': [],
              'quoteId': qid, 'maxAttempts': 1}
    aid = menu_action_id('proposeTrade', action)
    mid = stable_menu_int(QUOTE_ID_BASE, QUOTE_ID_SPAN, f'quote:{faction}:{aid}') if menu_id is None else menu_id
    return MenuItem(mid, 'proposeTrade', action,
                    {'to': row['to'], 'give': give, 'ask': ask, 'why': 'concession over the local bound'},
                    until=float(row['until']), action_id=aid, costs={'give': give})


class RequestBook:
    def __init__(self, faction, limits):
        self.f, self.lim = faction, limits
        self.match = None          # the gsess token of this match: no token, no request
        self.caps = None           # v3 kinds the build executes (gcap.rq), None until seen
        self.cmd_caps = None       # v4 kinds the build executes (gcap.cmd), None until seen
        self.rev_acc = 0           # last request revision the game accepted: the next baseRevision
        self.cmd_rev_acc = 0       # last v4 command revision the game accepted
        self.next_rid = 1
        self.next_did = 1
        self.by_rid, self.by_rev = {}, {}
        self.cmds_by_did, self.cmds_by_rev = {}, {}
        self.queue = []            # Req not yet written (the publisher holds the update; this is the book's mirror)
        self.done = deque(maxlen=6)
        self.cmds_done = deque(maxlen=6)
        self.menu = []             # [MenuItem]
        self.count = {}            # name -> n: admitted, rejected:<why>, attempt, sent, settled ..., late, dup, adopted, unresolved

    # ---- state
    @property
    def flight(self):
        return next((r for r in self.by_rid.values() if not r.ended and r.state != 'queued'), None)

    @property
    def cmd_flight(self):
        return next((c for c in self.cmds_by_did.values() if not c.ended and c.state != 'queued'), None)

    def version(self):
        """Changes whenever a request-relevant fact does: a digest and a later check of its edit compare these."""
        fl = self.flight
        return (self.rev_acc, fl.rid if fl else 0, fl.state if fl else '', len(self.queue), self.match)

    def _bump(self, name):
        self.count[name] = self.count.get(name, 0) + 1

    def _row_session_ok(self, row):
        tok = row.get('match') if row.get('match') is not None else row.get('tok')
        if tok is not None and self.match is not None and tok != self.match:
            return False
        return True

    # ---- the menu, freezing, and digest view
    def set_menu(self, items):
        self.menu = list(items)[:max(self.lim.menu_max, 0)]

    def withheld(self, now):
        """Why no menu is offered, or []. Context the executor needs and the sidecar lacks is not guessed."""
        why = []
        if not self.lim.req_on:
            why.append('off')
        if self.match is None:
            why.append('no_session')
        if not self.caps:
            why.append('no_executor')
        if self.flight and len(self.queue) >= self.lim.req_queue:
            why.append('busy')
        return why

    def offered_items(self, now):
        if self.withheld(now):
            return []
        return [m for m in self.menu if m.kind in self.caps and (m.until is None or m.until > now)]

    def menu_view(self, now):
        return [{'id': m.id, 'k': m.kind, **m.view} for m in self.offered_items(now)]

    def capped_expiry(self, observed, until=None):
        """Earliest applicable deadline: min(observed + min(req_ttl, REQUEST_MAX_S), until)."""
        ttl = min(float(self.lim.req_ttl), float(REQUEST_MAX_S))
        exp = float(observed) + ttl
        if until is not None:
            exp = min(exp, float(until))
        return exp

    def freeze_menu(self, observed, policy_rev=0, conversation_rev=0, now=None):
        """Freeze the exact menu entries currently offered to the provider into an immutable FrozenMenu snapshot."""
        check_now = observed if now is None else now
        frozen = []
        for m in self.offered_items(check_now):
            exp = self.capped_expiry(observed, m.until)
            if exp <= check_now:
                continue
            frozen.append(FrozenEntry(
                session=self.match or '',
                actor=self.f,
                kind=m.kind,
                action_id=m.immutable_id,
                menu_id=m.id,
                action_canonical=m.canonical_action,
                costs_canonical=canonical(m.costs),
                policy_rev=policy_rev,
                req_rev=self.rev_acc,
                observed=float(observed),
                until=m.until,
                expires=exp,
            ))
        return FrozenMenu(
            session=self.match or '',
            actor=self.f,
            observed=float(observed),
            policy_rev=policy_rev,
            req_rev=self.rev_acc,
            conversation_rev=conversation_rev,
            entries=tuple(frozen),
        )

    def validate_frozen_choice(self, frozen_menu, menu_id, now, policy_rev=0, conversation_rev=0):
        """Verify that `menu_id` matches in BOTH the frozen snapshot shown to the provider AND the live menu at `now`.
        Rejects unseen, withdrawn, shifted/changed, expired, or policy/req/conversation-stale choices.
        Returns (FrozenEntry | None, reason)."""
        if frozen_menu is None:
            return None, 'menu'
        entry = frozen_menu.get(menu_id)
        if entry is None:
            return None, 'menu'
        if frozen_menu.session != (self.match or '') or frozen_menu.actor != self.f:
            return None, 'stale'
        if frozen_menu.req_rev != self.rev_acc or frozen_menu.policy_rev != policy_rev:
            return None, 'stale'
        if frozen_menu.conversation_rev != conversation_rev:
            return None, 'conversation'
        if (entry.until is not None and now >= entry.until) or now >= entry.expires:
            return None, 'expired'
        if not self.caps or entry.kind not in self.caps:
            return None, 'unsupported'
        live = self.item(menu_id)
        if live is None:
            return None, 'menu'
        if live.kind != entry.kind or live.canonical_action != entry.action_canonical or live.immutable_id != entry.action_id:
            return None, 'changed'
        if live.until is not None and now >= live.until:
            return None, 'expired'
        return entry, 'ok'

    def live_matches_action(self, action, now):
        """True if any unexpired live menu entry matches `action` canonically."""
        canon = canonical(action)
        return any(m.canonical_action == canon and (m.until is None or m.until > now)
                   and self.caps and m.kind in self.caps for m in self.menu)

    def view(self, now, trim=0):
        """The digest's `req` block. trim 1 drops the history, 2 also the menu (withheld: its context did not fit)."""
        fl = self.flight
        out = {'rev': self.rev_acc, 'caps': sorted(self.caps or ()), 'menu': self.menu_view(now) if trim < 2 else [],
               'inflight': fl.brief() if fl else None, 'queued': len(self.queue)}
        why = self.withheld(now) or (['digest_cut'] if trim >= 2 else [])
        if why:
            out['withheld'] = why
        if trim < 1:
            out['last'] = [r.brief() for r in list(self.done)[-3:]]
        return out

    def item(self, menu_id):
        return next((m for m in self.menu if m.id == menu_id), None)

    # ---- writing
    def new(self, item, observed, g, *, policy_rev=0, conversation_rev=0):
        """Create a Req from a FrozenEntry or MenuItem, capping expiry at the earliest applicable deadline."""
        rid = self.next_rid
        self.next_rid += 1
        if isinstance(item, FrozenEntry):
            action = item.action_copy()
            expires = item.expires
            menu_id = item.menu_id
            aid = item.action_id
            pol = item.policy_rev
            kind = item.kind
        else:
            action = json.loads(canonical(item.action))
            expires = self.capped_expiry(observed, item.until)
            menu_id = item.id
            aid = item.immutable_id
            pol = policy_rev
            kind = item.kind
        req = Req(rid, kind, action, menu_id, float(observed), float(expires),
                  action_id=aid, policy_rev=pol, conversation_rev=conversation_rev)
        self.by_rid[rid] = req
        self._bump('proposed')
        return req

    def written(self, req, update, g):
        """The publisher took `req`: it was written (update has a revision) or queued behind the one in flight."""
        if 'queued' in update:
            req.state = 'queued'
            self.queue.append(req)
            self._bump('queued')
            return
        self._sent(req, update, g)

    def _sent(self, req, update, g):
        req.rev, req.state = update['revision'], 'written'
        req.observed, req.expires = update.get('observedGameS', req.observed), update.get('expiresGameS', req.expires)
        self.by_rev[req.rev] = req
        req.stages['written'] = g
        self._bump('written')

    def promoted(self, update, dropped, g):
        """After a request ended the publisher sent the next queued one (update) and dropped some (rids) that had lost
        their time, policy, thread, or menu match."""
        for rid in dropped:
            req = self.by_rid.get(rid)
            if req is not None and req in self.queue:
                self.queue.remove(req)
                req.state, req.why = 'expired', 'queue'
                req.stages['expired'] = g
                self.done.append(req)
                self._bump('queue_dropped')
        if update is not None:
            req = self.by_rid.get(update.get('requestId'))
            if req is not None:
                if req in self.queue:
                    self.queue.remove(req)
                self._sent(req, update, g)

    def request_cancel(self, rid, g):
        """Request pre-take cancellation of `rid`. A published request is NEVER marked cancelled locally: it enters
        `cancel_pending` until the game acknowledges cancellation. Once taken (`rank >= RANK['attempt']`), cancellation
        is refused and the game's actual outcome is reported."""
        req = self.by_rid.get(rid)
        if req is None:
            return 'unknown'
        if req.ended:
            return 'already_ended'
        if req.state == 'queued':
            if req in self.queue:
                self.queue.remove(req)
            req.state, req.why = 'cancelled', 'pre_publish'
            req.stages['cancelled'] = g
            self.done.append(req)
            self._bump('cancelled')
            return 'cancelled'
        if req.rank >= RANK['attempt']:
            return 'already_taken'
        req.cancel_pending = True
        req.stages.setdefault('cancel_requested', g)
        self._bump('cancel_pending')
        return 'cancel_pending'

    # ---- reading rows
    def observe(self, row, g):
        """Fold one normalized row in. Returns notices [(name, Req | Cmd)]."""
        row = normalize_row(row)
        kind = row.get('e')
        if kind == 'gsess':
            return []
        if kind == 'gcap':
            if isinstance(row.get('rq'), int):
                self.caps = frozenset(k for i, k in enumerate(REQUEST_KINDS) if row['rq'] >> i & 1)
            if isinstance(row.get('cmd'), int):
                self.cmd_caps = frozenset(k for k, bit in COMMAND_CAP_BITS.items() if row['cmd'] & bit)
            return []
        if row.get('f') != self.f:
            return []
        if not self._row_session_ok(row):
            return []
        if kind == 'gack' and row.get('op') == 'request':
            return self._on_ack(row, g)
        if kind == 'gack' and row.get('op') == 'command':
            return self._on_cmd_ack(row, g)
        if kind == 'greq':
            return self._on_greq(row, g)
        if kind == 'gcmd':
            return self._on_gcmd(row, g)
        return []

    def adopt(self, flight, g):
        """A request the publisher still holds in flight (goalfeed.request_state), learned after a restart."""
        rid = flight.get('rid')
        if rid in self.by_rid:
            return
        if isinstance(rid, int) and rid >= self.next_rid:
            self.next_rid = rid + 1
        req = Req(rid, '?', {}, expires=flight.get('exp') or g + self.lim.req_ttl, rev=flight.get('revision'),
                  state='admitted' if flight.get('admitted') else 'written', adopted=True)
        req.rank = RANK['admitted'] if flight.get('admitted') else 0
        self.by_rid[rid] = req
        self.by_rev[req.rev] = req
        self._bump('adopted')

    def adopt_command(self, flight, g):
        """A v4 command the publisher still holds in flight, learned after a restart."""
        did = flight.get('did')
        if did in self.cmds_by_did:
            return
        if isinstance(did, int) and did >= self.next_did:
            self.next_did = did + 1
        cmd = Cmd(did, '?', expires=flight.get('exp') or g + self.lim.req_ttl, rev=flight.get('revision'),
                  state='admitted' if flight.get('admitted') else 'written', adopted=True)
        cmd.rank = CMD_RANK['admitted'] if flight.get('admitted') else 0
        self.cmds_by_did[did] = cmd
        if isinstance(cmd.rev, int):
            self.cmds_by_rev[cmd.rev] = cmd
        self._bump('cmd_adopted')

    def _on_ack(self, row, g):
        rev = row.get('rev')
        status = row.get('status')
        if status == 'accepted' and isinstance(rev, int):
            self.rev_acc = max(self.rev_acc, rev)
        req = self.by_rev.get(rev)
        if req is None:
            return []
        if status == 'accepted':
            req.stages.setdefault('admitted', g)
            if req.rank < RANK['admitted']:
                req.rank, req.state = RANK['admitted'], 'admitted'
            self._bump('admitted')
            return [('admitted', req)]
        if status == 'duplicate':
            req.dup += 1
            self._bump('dup')
            return [('duplicate', req)]
        if req.ended or req.rank:
            return []  # a rejection of a revision the game already reported on: stale
        why = str(row.get('why'))
        if req.cancel_pending and why == 'cancelled':
            req.state, req.why, req.cancel_pending = 'cancelled', 'cancelled', False
            req.stages['cancelled'] = g
            self.done.append(req)
            self._bump('cancelled')
            return [('stage:cancelled', req)]
        req.state, req.why = 'rejected', why
        req.stages['rejected'] = g
        self.done.append(req)
        self._bump(f'rejected:{req.why}')
        return [('rejected', req)]

    def _on_greq(self, row, g):
        rid, stage = row.get('rid'), row.get('st')
        if stage not in RANK or not isinstance(rid, int):
            return []
        if rid >= self.next_rid:
            self.next_rid = rid + 1
        req = self.by_rid.get(rid)
        if req is None:
            req = Req(rid, '?', {}, expires=g + self.lim.req_ttl, state='written', adopted=True)
            req.rev = row.get('rev')
            self.by_rid[rid] = req
            if isinstance(req.rev, int):
                self.by_rev[req.rev] = req
            self._bump('adopted')
        if stage != 'effect':
            if row.get('late') or RANK[stage] <= req.rank:
                req.late += 1
                req.stages.setdefault(stage, g)
                self._bump('late')
                return [('late', req)]
            req.rank = RANK[stage]
            req.state = stage
            req.why = str(row.get('why') or '')
            if stage == 'cancelled' or req.rank >= RANK['attempt']:
                req.cancel_pending = False
        else:
            req.late += bool(row.get('late'))
        req.stages.setdefault(stage, g)
        req.owner = str(row.get('owner') or req.owner)
        req.eng = str(row.get('eng') or req.eng)
        for key, name in (('link', 'link'), ('cost', 'cost'), ('nx', 'nx')):
            if isinstance(row.get(key), (int, float)) and row[key]:
                setattr(req, name, row[key])
        self._bump(stage)
        if stage != 'effect' and req.ended:
            self.done.append(req)
        return [(f'stage:{stage}', req)]

    def _on_cmd_ack(self, row, g):
        rev = row.get('rev')
        status = row.get('status')
        if status == 'accepted' and isinstance(rev, int):
            self.cmd_rev_acc = max(self.cmd_rev_acc, rev)
        cmd = self.cmds_by_rev.get(rev)
        if cmd is None:
            return []
        if status == 'accepted':
            cmd.stages.setdefault('admitted', g)
            if cmd.rank < CMD_RANK['admitted']:
                cmd.rank, cmd.state = CMD_RANK['admitted'], 'admitted'
            self._bump('cmd_admitted')
            return [('cmd_admitted', cmd)]
        if status == 'duplicate':
            cmd.dup += 1
            self._bump('cmd_dup')
            return [('cmd_duplicate', cmd)]
        if cmd.ended or cmd.rank:
            return []
        cmd.state, cmd.why = 'rejected', str(row.get('why'))
        cmd.stages['rejected'] = g
        self.cmds_done.append(cmd)
        self._bump(f'cmd_rejected:{cmd.why}')
        return [('cmd_rejected', cmd)]

    def _on_gcmd(self, row, g):
        did, stage = row.get('did'), row.get('st')
        if stage not in COMMAND_STAGES or stage not in CMD_RANK or not isinstance(did, int):
            return []
        if did >= self.next_did:
            self.next_did = did + 1
        cmd = self.cmds_by_did.get(did)
        if cmd is None:
            cmd = Cmd(did, str(row.get('kind') or '?'), expires=g + self.lim.req_ttl,
                      rev=row.get('rev'), policy_rev=row.get('pol') or 0, state='written', adopted=True)
            self.cmds_by_did[did] = cmd
            if isinstance(cmd.rev, int):
                self.cmds_by_rev[cmd.rev] = cmd
            self._bump('cmd_adopted')
        if stage != 'effect':
            if row.get('late') or CMD_RANK[stage] <= cmd.rank:
                cmd.late += 1
                cmd.stages.setdefault(stage, g)
                self._bump('cmd_late')
                return [('cmd_late', cmd)]
            cmd.rank = CMD_RANK[stage]
            cmd.state = stage
            cmd.why = str(row.get('why') or '')
            if stage == 'cancelled' or cmd.rank >= CMD_RANK['attempt']:
                cmd.cancel_pending = False
        else:
            cmd.late += bool(row.get('late'))
        cmd.stages.setdefault(stage, g)
        self._bump(f'cmd:{stage}')
        if stage != 'effect' and cmd.ended:
            self.cmds_done.append(cmd)
        return [(f'cmd_stage:{stage}', cmd)]

    # ---- time
    def unresolved(self, now):
        """The request in flight whose expiry passed req_grace ago with no terminal report: closed `unknown` here."""
        fl = self.flight
        if fl is None or now <= fl.expires + self.lim.req_grace:
            return None
        fl.state, fl.why = 'unknown', 'silent'
        fl.stages['unknown'] = now
        self.done.append(fl)
        self._bump('unresolved')
        return fl

    def sync_next_did(self, min_next=1):
        """Keep v4 decisionId allocation monotonic with external callers (e.g. FactionInterface)."""
        if isinstance(min_next, int) and not isinstance(min_next, bool) and min_next > self.next_did:
            self.next_did = min_next
        return self.next_did

    def alloc_did(self, requested=None, min_next=1):
        """Allocate or reserve a positive monotonic v4 decisionId."""
        self.sync_next_did(min_next)
        if requested is not None:
            if isinstance(requested, bool) or not isinstance(requested, int) or requested < 1:
                raise ValueError(f'decisionId must be a positive integer, got {requested!r}')
            self.next_did = max(self.next_did, requested + 1)
            return requested
        did = self.next_did
        self.next_did += 1
        return did

    def reset(self):
        prev_rid, prev_did = self.next_rid, self.next_did
        self.__init__(self.f, self.lim)
        self.next_rid = max(self.next_rid, prev_rid)
        self.next_did = max(self.next_did, prev_did)
