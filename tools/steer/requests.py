"""The sidecar's book of v3 requests (docs/AUTONOMOUS-DIPLOMACY.md section 4; the game side is rules/goals.py "Requests").

One request is one exact action the faction's game-side owner executes once or explains. The book follows each from the
menu entry the provider chose to the game's last report, and keeps the stages apart: admission (`gack`), attempt, send,
settlement (`greq` rows) and effect (what the faction later observed). It never decides: guards.py judges an edit, the
sidecar publishes, this module only remembers and reconciles.

    menu       the actions the sidecar may offer, each with a numeric id and an executable `action` the SIDECAR built from
               game facts (a quote row, a ballot row). The provider sees `view`, answers an id, and nothing it writes
               reaches the update. Entries need the session token, a build that executes their kind (`gcap`), a free
               slot and an unexpired `until`; one that lacks any of them is withheld, not shown with a caveat.
    rows       gcap (the build's executors), gack (op request: admission), greq (stages). They may arrive in any order and
               twice: a stage never moves a request backwards (a late one is counted), a greq seen before its gack
               still admits it, a row about a request this sidecar did not write (a restart) is adopted by id.
    unresolved a request whose expiry passed `req_grace` ago without a terminal report is closed `unknown` here and its
               slot freed at the publisher. It is never sent again."""
from collections import deque
from dataclasses import dataclass, field

from goalspec import REQUEST_KINDS, TERMINAL_STAGES

RANK = {'admitted': 1, 'attempt': 2, 'sent': 3, **{s: 4 for s in TERMINAL_STAGES}, 'effect': 5}  # = rules/goals.py PHASE_RANK
ENDED = ('rejected', *TERMINAL_STAGES)


@dataclass
class Req:
    rid: int
    kind: str
    action: dict
    menu_id: int = 0
    observed: float = 0.0
    expires: float = 0.0
    rev: int = None            # the revision the publisher gave it; None while queued
    state: str = 'queued'      # queued | written | admitted | attempt | sent | rejected | a terminal stage
    why: str = ''
    stages: dict = field(default_factory=dict)  # stage -> game s first seen (admission, attempt, send, settlement, effect)
    rank: int = 0
    late: int = 0              # reports that arrived behind a stage already seen
    dup: int = 0               # `duplicate` acks
    owner: str = ''
    eng: str = ''
    link: int = 0
    cost: float = 0.0
    nx: float = 0.0
    adopted: bool = False      # learned from a row, not written by this sidecar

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
        return d


@dataclass(frozen=True)
class MenuItem:
    """`action` is what is published (goalspec.ACTION keys; built by the sidecar, never by the provider); `view` is what the
    provider reads; `until` the game s after which the entry is withheld (a quote's deadline), None = while the session
    lasts."""
    id: int
    kind: str
    action: dict
    view: dict = field(default_factory=dict, compare=False)
    until: float = None


def quote_item(row, menu_id, faction):
    """The menu entry of one game `tquote` row (the goods pass found a deal it will not send itself because the concession
    exceeds its own bound: rules/tradegoods.py), or None when the row is not this faction's, lacks terms or has no deadline.
    The action is built here from the row's numbers, never from provider text: one give per resource, one ask, no treaty,
    `maxAttempts` 1. The entry lapses at the row's `until`; the game re-checks every term when it executes."""
    if row.get('e') != 'tquote' or row.get('f') != faction or not row.get('to'):
        return None
    give = [{'res': row[k], 'qty': row[q]} for k, q in (('gv', 'gq'), ('gv2', 'gq2')) if row.get(k) and row.get(q, 0) > 0]
    if not give or not row.get('av') or not row.get('aq', 0) > 0 or not isinstance(row.get('until'), (int, float)):
        return None
    ask = [{'res': row['av'], 'qty': row['aq']}]
    action = {'kind': 'proposeTrade', 'to': row['to'], 'style': 'Normal', 'give': give, 'ask': ask, 'treaties': [],
              'quoteId': f"q{int(row.get('qid', 0))}", 'maxAttempts': 1}
    return MenuItem(menu_id, 'proposeTrade', action, {'to': row['to'], 'give': give, 'ask': ask, 'why': 'concession over the local bound'},
                    until=row['until'])


class RequestBook:
    def __init__(self, faction, limits):
        self.f, self.lim = faction, limits
        self.match = None          # the gsess token of this match: no token, no request
        self.caps = None           # kinds the build executes (gcap), None until seen
        self.rev_acc = 0           # the last request revision the game accepted: the next baseRevision
        self.next_rid = 1
        self.by_rid, self.by_rev = {}, {}
        self.queue = []            # Req not yet written (the publisher holds the update; this is the book's mirror)
        self.done = deque(maxlen=6)
        self.menu = []             # [MenuItem]
        self.count = {}            # name -> n: admitted, rejected:<why>, attempt, sent, settled ..., late, dup, adopted, unresolved

    # ---- state
    @property
    def flight(self):
        return next((r for r in self.by_rid.values() if not r.ended and r.state != 'queued'), None)

    def version(self):
        """Changes whenever a request-relevant fact does: a digest and a later check of its edit compare these."""
        fl = self.flight
        return (self.rev_acc, fl.rid if fl else 0, fl.state if fl else '', len(self.queue), self.match)

    def _bump(self, name):
        self.count[name] = self.count.get(name, 0) + 1

    # ---- the menu and the digest view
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

    def menu_view(self, now):
        if self.withheld(now):
            return []
        return [{'id': m.id, 'k': m.kind, **m.view} for m in self.menu
                if m.kind in self.caps and (m.until is None or m.until > now)]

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
    def new(self, item, observed, g):
        """A Req for menu `item`, decided on the view of game time `observed`, expiring req_ttl after it."""
        rid = self.next_rid
        self.next_rid += 1
        req = Req(rid, item.kind, dict(item.action), item.id, observed, observed + self.lim.req_ttl)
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
        their time."""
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

    # ---- reading rows
    def observe(self, row, g):
        """Fold one row in. Returns the notices [(name, Req)] it caused: admitted, rejected, stage:<stage>, duplicate."""
        kind = row.get('e')
        if kind == 'gsess':
            return []
        if kind == 'gcap' and isinstance(row.get('rq'), int):
            self.caps = frozenset(k for i, k in enumerate(REQUEST_KINDS) if row['rq'] >> i & 1)
            return []
        if row.get('f') != self.f:
            return []
        if kind == 'gack' and row.get('op') == 'request':
            return self._on_ack(row, g)
        if kind == 'greq':
            return self._on_greq(row, g)
        return []

    def adopt(self, flight, g):
        """A request the publisher still holds in flight (goalfeed.request_state), learned after a restart."""
        rid = flight.get('rid')
        if rid in self.by_rid:
            return
        req = Req(rid, '?', {}, expires=flight.get('exp') or g + self.lim.req_ttl, rev=flight.get('revision'),
                  state='admitted' if flight.get('admitted') else 'written', adopted=True)
        req.rank = RANK['admitted'] if flight.get('admitted') else 0
        self.by_rid[rid] = req
        self.by_rev[req.rev] = req
        self._bump('adopted')

    def _on_ack(self, row, g):
        req = self.by_rev.get(row.get('rev'))
        if req is None:
            return []
        status = row.get('status')
        if status == 'accepted':
            self.rev_acc = max(self.rev_acc, row['rev'])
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
        req.state, req.why = 'rejected', str(row.get('why'))
        req.stages['rejected'] = g
        self.done.append(req)
        self._bump(f'rejected:{req.why}')
        return [('rejected', req)]

    def _on_greq(self, row, g):
        rid, stage = row.get('rid'), row.get('st')
        if stage not in RANK or not isinstance(rid, int):
            return []
        req = self.by_rid.get(rid)
        if req is None:
            req = Req(rid, '?', {}, expires=g + self.lim.req_ttl, state='written', adopted=True)  # a restart: adopt what the game reports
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

    # ---- time
    def unresolved(self, now):
        """The request in flight whose expiry passed req_grace ago with no terminal report (the sidecar was away, or the
        game never wrote one): closed `unknown` here. Never sent again."""
        fl = self.flight
        if fl is None or now <= fl.expires + self.lim.req_grace:
            return None
        fl.state, fl.why = 'unknown', 'silent'
        fl.stages['unknown'] = now
        self.done.append(fl)
        self._bump('unresolved')
        return fl

    def reset(self):
        self.__init__(self.f, self.lim)
