"""The steering sidecar: rows in, at most one capture goal edit per call out.

    Sidecar.on_row(row)   one parsed AIMOD row; may end in a provider call, a guarded edit and a goalfeed write
    follow(...)           feeds on_row from game.log as the game writes it (live)
    replay(...)           feeds on_row from an archived log, no waiting, nothing written (dry run)

One steered faction per run; every other faction is the control. Output goes through `publish`: tools/goalfeed.py in a
live run, a list in a dry run. The sidecar never decides alone: the provider proposes, Guards dispose.

v3 requests (docs/TESTBED.md "Requests (v3)"): a provider may choose one entry of the digest's request menu; the sidecar
publishes the entry's own action (never provider text) and then only watches. `feed` is the publisher's side of the
request lifecycle (tools/goalfeed.py ack_request / finish_request / new_session): the game's admission and terminal rows
free the faction's slot there and send the next queued request. A request is never sent again, whatever the result."""
import json
import time
from collections import Counter
from pathlib import Path

from steer import guards as G
from steer.digest import DigestBuilder, content_hash, size
from steer.world import Ownership
from steer.events import EventDetector, EventQueue, menu_events, request_events
from steer.model import (OP_NOOP, OP_REQUEST, OP_RULES, OP_SET, P0, P1, RULE_KIND, SRC_ADV, Event, Limits, Rule,
                         resolve_rules)
from steer.requests import MenuItem, RequestBook, quote_item

TOOLS = Path(__file__).resolve().parents[1]
GAME = TOOLS.parents[1]
GAME_LOG = GAME / 'game.log'
WORK = TOOLS.parent / 'work'


TERMINAL = ('goal_done', 'goal_expired', 'target_invalid')   # one per goal revision


class Stats:
    def __init__(self):
        self.rows = self.faction_rows = 0
        self.events = Counter()
        self.calls = self.would_call = self.skipped_same = self.skipped_no_news = 0
        self.proposals = Counter()   # op of each provider answer
        self.accepted = self.forced = 0
        self.digest_bytes = []
        self.reviews = Counter()
        self.feed_errors = 0
        self.ack_latency_g = []      # game s from a write to its gack
        self.g_first = self.g_last = None
        self.done_s = 0.0            # game s of earlier matches in this run

    def summary(self, sc):
        hours = max((self.done_s + (self.g_last or 0) - (self.g_first or 0)) / 3600.0, 1e-9)
        db = self.digest_bytes
        return {
            'game_hours': round(hours, 2), 'rows': self.rows, 'faction_rows': self.faction_rows,
            'events': dict(self.events), 'events_per_game_hour': round(sum(self.events.values()) / hours, 1),
            'queue_dropped': sc.queue.dropped, 'queue_replaced': sc.queue.replaced,
            'calls': self.calls, 'would_call_none': self.would_call,
            'skipped_same_digest': self.skipped_same, 'skipped_no_news': self.skipped_no_news,
            'proposals': dict(self.proposals), 'accepted_edits': self.accepted, 'forced_rule_edits': self.forced,
            'guard_rejections': dict(sc.guards.rejects),
            'digest_bytes': {'n': len(db), 'min': min(db, default=0), 'max': max(db, default=0),
                             'mean': round(sum(db) / len(db)) if db else 0},
            'reviews': dict(self.reviews), 'ack_latency_game_s': self.ack_latency_g,
            'locked': sc.guards.budget_view(self.g_last or 0)['locked'],
            'requests': dict(sc.book.count), 'feed_errors': self.feed_errors,
            'requests_unresolved': sum(1 for r in sc.book.by_rid.values() if not r.ended),
        }


class Sidecar:
    def __init__(self, faction, provider, limits=None, publish=None, ledger_path=None, digest_log=None,
                 sim_latency=30.0, drain=None, feed=None, menu_sources=()):
        """publish(update dict) -> the update as written (with its revision), or None in a dry run.
        drain(): live only, feeds the rows the game wrote while the provider was thinking (so `now` is real).
        feed: the publisher's request lifecycle (module doc), None in a dry run. menu_sources: objects with
        items(game_s) -> [MenuItem], the request menu's only origin."""
        self.f, self.provider, self.lim = faction, provider, limits or Limits()
        self.feed, self.menu_sources, self.req_entry = feed, tuple(menu_sources), {}
        self.ledger = G.Ledger(ledger_path)
        self._fresh_match_state()
        self.publish, self.drain, self.sim_latency = publish, drain, sim_latency
        self.digest_log = digest_log
        self.stats, self.match = Stats(), None
        self.in_call, self.session_n = False, 0
        self.written = []    # every update handed to publish (dry run: what would have been written)

    def _fresh_match_state(self):
        """Everything keyed to one match's game clock. A new match restarts that clock at 0, so keeping any of it
        (last_call_g above all: `ready` needs g - last_call_g >= gap) leaves the sidecar silent until the new clock
        passes the old one."""
        self.world = Ownership()
        self.book = RequestBook(self.f, self.lim)
        self.builder = DigestBuilder(self.f, self.lim, self.world, self.book)
        self.req_entry = {}  # request id -> (LedgerEntry, game s of the write), closed when the game reports it over
        self.offered = set()  # menu ids the digest showed at the last row: a new one is an `opportunity`
        for src in self.menu_sources:  # a new match restarts the game clock: row-built entries belong to the old one
            if hasattr(src, 'reset'):
                src.reset()
        self.detector = EventDetector(self.f, self.lim, self._goal_target)
        self.queue = EventQueue(self.lim)
        rejects = getattr(getattr(self, 'guards', None), 'rejects', {})
        self.guards = G.Guards(self.lim)
        self.guards.rejects = rejects  # a cumulative metric, not game state
        self.last_call_g, self.last_hash = None, None
        self.pending = {}    # revision -> (LedgerEntry, game s of the write)
        self.ended = set()   # goal revisions that already produced their one terminal event

    def reset(self):
        """A new match began (new gsess token, or the log shrank): drop the old match's state. Goal edits still
        awaiting review there are closed unreviewed, since their review times belong to the old clock."""
        for entry in self.ledger.entries:
            if entry.status == 'active':
                entry.status, entry.reason = 'closed', 'new match'
                self.ledger._write(entry)
        self.session_n += 1
        self.match = None
        self._fresh_match_state()
        st = self.stats
        st.done_s += (st.g_last or 0) - (st.g_first or 0)
        st.g_first = st.g_last = None

    def _goal_target(self):
        return self.builder.goal.get('tgt') if self.builder.goal_active() else None

    # ---- one row
    def on_row(self, row, *, defer_call=False):
        if row.get('e') == 'gsess' and self.match is not None and row.get('tok') != self.match:
            self.reset()
        st = self.stats
        st.rows += 1
        g = row.get('g')
        if isinstance(g, (int, float)):
            st.g_first = g if st.g_first is None else st.g_first
            st.g_last = max(st.g_last or 0, g)
        if row.get('e') == 'gsess':
            self.match = self.book.match = row.get('tok')
            self._feed('new_session', self.f, self.match)  # a new session voids what the publisher still holds
            self._restore_requests()
        if row.get('e') == 'gack' and row.get('f') == self.f:
            self._ack(row)
        if row.get('f') == self.f:
            st.faction_rows += 1
        before = self._goal_state()          # sampled before the row: a row that advances the clock past `exp` ends it
        villages = self.world.observe(row) if row.get('f') == self.f else ()
        self.builder.observe(row)
        for ev in self.detector.observe(row, villages):
            if ev.kind in TERMINAL and not self._first_end(row.get('rev') if row.get('e') == 'gfx' else None):
                continue
            st.events[ev.kind] += 1
            self.queue.push(ev)
            if ev.kind == 'goal_done' and (row.get('e') != 'gfx' or row.get('rev') == self.builder.goal.get('rev')):
                self.builder.goal['done'] = True
        now = self.builder.g
        gl = self.builder.goal
        if before[0] and gl.get('rev') == before[1] and not self.builder.goal_active() and gl.get('tgt') \
                and not gl.get('done') and self._first_end():
            ev = Event('goal_expired', str(gl.get('tgt')), P0, now)  # lapsed without the village
            st.events[ev.kind] += 1
            self.queue.push(ev)
        self._review(now)
        self._requests(row, now)
        if not defer_call:
            self.call_if_ready()

    def call_if_ready(self):
        now = self.builder.g
        if not self.in_call and self.queue.ready(now, self.last_call_g):
            self._call(now)

    def _goal_state(self):
        return self.builder.goal_active(), self.builder.goal.get('rev')

    def _first_end(self, rev=None):
        """True once per goal revision: the terminal event (done, expired, invalid) is reported by whichever source
        sees it first."""
        rev = rev if rev is not None else self.builder.goal.get('rev')
        if rev in self.ended:
            return False
        self.ended.add(rev)
        return True

    def _feed(self, name, *args, **kw):
        """A call into the publisher. A publisher fault (a locked file, a refused payload) is counted and never stops the
        sidecar or the game: the request stays where the game has it."""
        fn = getattr(self.feed, name, None)
        if fn is None:
            return None
        try:
            return fn(*args, **kw)
        except (OSError, TimeoutError, ValueError):
            self.stats.feed_errors += 1
            return None

    def _restore_requests(self):
        """A sidecar restarted mid-match finds the publisher's record of this faction: the last accepted request revision (the
        next baseRevision), the last id used, and a request still in flight, which it adopts so the game's report frees it."""
        st = self._feed('request_state', self.f)
        if not st:
            return
        self.book.next_rid = max(self.book.next_rid, st.get('last_rid', 0) + 1)
        self.book.rev_acc = max(self.book.rev_acc, st.get('acc', 0))
        if st.get('flight') and st['match'] == self.match:
            self.book.adopt(st['flight'], self.builder.g)

    def _requests(self, row, now):
        """Fold request rows into the book, free the publisher's slot when the game ended a request, wake on the news."""
        book = self.book
        for src in self.menu_sources:  # a source that learns from rows (QuoteMenu: the game's `tquote`)
            if hasattr(src, 'observe'):
                src.observe(row)
        for name, req in (notices := book.observe(row, now)):
            if name == 'admitted':
                self._feed('ack_request', self.f, req.rev, 'accepted', now=now)
            elif name == 'rejected':
                self._promoted(self._feed('ack_request', self.f, req.rev, 'rejected', now=now), now)
                self._close_request(req)
            elif name.startswith('stage:') and req.ended:
                self._promoted(self._feed('finish_request', self.f, req.rid, now=now), now)
                self._close_request(req)
        gone = book.unresolved(now)  # the game's own report is the truth; this only frees a slot nobody will report on
        if gone is not None:
            self._promoted(self._feed('finish_request', self.f, gone.rid, now=now), now)
            self._close_request(gone)
            notices = [*notices, ('stage:unknown', gone)]
        for ev in request_events(notices, now):
            self.stats.events[ev.kind] += 1
            self.queue.push(ev)
        for src in self.menu_sources:  # sources built from game rows read them here (steer/menus.py)
            if hasattr(src, 'observe'):
                src.observe(row)
        if self.menu_sources:
            book.set_menu([m for src in self.menu_sources for m in src.items(now)])
        offered = {m['id']: m for m in book.menu_view(now)}  # what the digest would show now, for whatever reason it changed
        fresh = [m for m in book.menu if m.id in offered and m.id not in self.offered]
        self.offered = set(offered)
        for ev in menu_events(fresh, now):
            self.stats.events[ev.kind] += 1
            self.queue.push(ev)

    def _promoted(self, result, now):
        """`result` = (update the publisher sent from its queue | None, rids it dropped), or None."""
        if result is None:
            return
        update, dropped = result
        self.book.promoted(update, dropped, now)
        for rid in dropped:
            self._close_request(self.book.by_rid.get(rid))
        if update is not None and update.get('requestId') in self.req_entry:
            self.pending[update['revision']] = (self.req_entry[update['requestId']][0], now)

    def _close_request(self, req):
        """The ledger entry of a request that is over: status closed, reason = how it ended."""
        hit = self.req_entry.pop(req.rid, None) if req is not None else None
        if hit is not None and hit[0].status == 'active':
            hit[0].status, hit[0].reason = 'closed', req.state if req.state != 'rejected' else f'game:{req.why}'
            self.ledger._write(hit[0])

    def _ack(self, row):
        hit = self.pending.pop(row.get('rev'), None)
        if hit is None:
            return
        entry, wrote_g = hit
        self.stats.ack_latency_g.append(round(row['g'] - wrote_g, 1))
        if row.get('status') == 'rejected':
            entry.status, entry.reason = 'rejected', f"game:{row.get('why')}"
            self.guards.release(entry.domain, wrote_g)  # the game refused it: no budget or dwell was used
            self.ledger._write(entry)

    def _review(self, now):
        for entry in self.ledger.due(now):
            outcome = G.review(entry, self.builder.metrics())
            self.ledger.close(entry, outcome)
            self.guards.note_outcome(entry.domain, outcome, now)
            self.stats.reviews[outcome] += 1

    # ---- one call
    def _call(self, now):
        events = self.queue.drain()
        digest = self.builder.build(self.guards.budget_view(now), self.ledger.tail(self.lim.ledger_tail), events)
        digest_hash = content_hash(digest)
        if (not any(e.prio <= P1 for e in events) and digest_hash == self.last_hash
                and not getattr(self.provider, 'always_call', False)):
            self.stats.skipped_same += 1  # a lone heartbeat over an unchanged situation: no call
            return
        self.last_call_g, self.last_hash = now, digest_hash
        nbytes = size(digest)
        self.stats.digest_bytes.append(nbytes)
        if self.digest_log is not None:
            with self.digest_log.open('a', encoding='utf-8') as fh:
                fh.write(json.dumps({'bytes': nbytes, 'events': [e.brief() for e in events], 'digest': digest},
                                    separators=(',', ':')) + '\n')
        if not self.provider.makes_calls:
            self.stats.would_call += 1
            return
        self.stats.calls += 1
        self.in_call = True
        session, match = self.session_n, self.match
        goal_rev = self.builder.goal.get('rev')
        try:
            edit = self.provider.decide(digest, events)
            decided = self._clock_after(now)
        finally:
            self.in_call = False
        if session != self.session_n or match != self.match:
            return  # a new match began while the provider was thinking: its answer is about the old one
        self.stats.proposals[edit.op] += 1
        # the digest is as old as the call: judge the reply against the goal and the owners as they are now
        now_digest = dict(digest, goal=self.builder.goal_view())
        if self.lim.rules_on:
            now_digest['rules'] = self.builder.rules_view()  # a rules edit must still fit the table and revision as they are now
        if self.lim.req_on:
            now_digest['req'] = self.book.view(decided)  # a request must still be on the menu, with the same slot revision
        verdict = self.guards.check(edit, decided, now_digest, events, {t['id'] for t in self.builder.targets()},
                                    goal_changed=goal_rev != self.builder.goal.get('rev'))
        base = self.builder.metrics().get(edit.expect.metric) if edit.expect else None
        entry = self.ledger.record(edit, verdict, decided, base)
        if verdict.ok and edit.op != OP_NOOP:
            self.guards.commit(edit, decided, now_digest)
            self.stats.accepted += 1
            self._write(edit, entry, decided, now_digest if edit.op == OP_RULES else digest)
        elif edit.op == OP_RULES and edit.force and self.publish is not None:
            self.stats.forced += 1  # the scripted provider's way to show the game's own refusal
            self._write_rules(edit, entry, decided, now_digest)

    def _clock_after(self, call_g):
        """Game time when the provider's answer lands: live, the rows the game wrote meanwhile are fed first (the
        staleness bound is then measured, not assumed); a replay adds sim_latency."""
        if self.drain is not None:
            self.drain()
            return max(self.builder.g, call_g)
        return call_g + self.sim_latency

    def _write(self, edit, entry, now, digest):
        if edit.op == OP_RULES:
            return self._write_rules(edit, entry, now, digest)
        if edit.op == OP_REQUEST:
            return self._write_request(edit, entry, now, digest)
        update = {'faction': self.f, 'op': edit.op, 'observedGameS': digest['g']}
        if self.match:
            update['match'] = self.match
        if edit.op == OP_SET:
            update['expiresGameS'] = int(edit.expect.review_g + self.lim.expiry_slack)
            update['goal'] = {'kind': edit.kind, 'targetId': edit.target_id, 'priority': edit.priority}
        written = self.publish(update) if self.publish else None
        self.written.append(update)
        if written is not None:
            self.pending[written['revision']] = (entry, now)
        elif self.publish is None:
            self._fake_ack(update, now)

    def _write_rules(self, edit, entry, now, digest):
        """Publish the faction's COMPLETE adviser list (the edit applied to the table of `digest`) as one goals-file
        `rules` update. Nothing is published when the adviser has no rule before and none after: an empty or disabled
        adviser leaves the scenario's table as it was."""
        import goalfeed
        table = [Rule(r['id'], r['to'], r['until'], r['src']) for r in digest['rules']['items']]
        adv, _ = resolve_rules(table, edit.changes)
        if not adv and not any(r.src == SRC_ADV for r in table):
            return
        rules = [{'kind': RULE_KIND, 'faction': r.faction, 'untilGameS': None if r.until is None else int(r.until)}
                 for r in adv]
        update = goalfeed.rules_update(self.f, rules, edit.base_rev, digest['g'])
        if self.match:
            update.setdefault('match', self.match)
        written = self.publish(update) if self.publish else None
        self.written.append(update)
        if written is not None:
            self.pending[written['revision']] = (entry, now)
            self.builder.expect_rules(written['revision'], rules)
        elif self.publish is None:
            rev = len(self.written)
            self.builder.expect_rules(rev, rules)
            self.builder.observe({'e': 'gack', 'f': self.f, 'rev': rev, 'status': 'accepted', 'g': now})

    def _write_request(self, edit, entry, now, digest):
        """Publish the menu entry the provider chose as a v3 request. The action is the sidecar's own (MenuItem.action):
        nothing the provider wrote reaches the update. Publishing is the last thing this sidecar does for it."""
        import goalfeed
        item = self.book.item(edit.menu_id)
        st = self._feed('request_state', self.f)
        if st:
            self.book.next_rid = max(self.book.next_rid, st.get('last_rid', 0) + 1)
        req = self.book.new(item, digest['g'], now)
        try:
            update = goalfeed.request_update(self.f, req.action, edit.base_req_rev, digest['g'], req.expires, self.match,
                                             req.rid)
            self.req_entry[req.rid] = (entry, now)
            written = self._publish_request(update)
        except (ValueError, OSError, TimeoutError):  # the payload was refused or the file is locked: nothing was written
            self.stats.feed_errors += 1
            self.req_entry.pop(req.rid, None)
            self.book.by_rid.pop(req.rid, None)
            entry.status, entry.reason = 'rejected', 'publish'
            self.guards.release(entry.domain, now)
            self.ledger._write(entry)
            return
        self.written.append(update)
        if written is None:  # dry run: nothing was written, so the game answers nothing
            self.book.written(req, {'revision': len(self.written), 'observedGameS': digest['g']}, now)
            self._requests({'e': 'gack', 'f': self.f, 'rev': len(self.written), 'op': 'request', 'status': 'accepted'}, now)
            self._requests({'e': 'greq', 'f': self.f, 'rid': req.rid, 'rev': len(self.written), 'st': 'settled',
                            'owner': 'dry'}, now)
            return
        self.book.written(req, written, now)
        if 'queued' not in written:
            self.pending[written['revision']] = (entry, now)

    def _publish_request(self, update):
        """The publisher's answer for a request: the update as written, {'queued': n, ...}, or None (dry run). A refused
        payload is an error of this call, not of the sidecar: the request simply never existed."""
        if not self.publish:
            return None
        return self.publish(update)

    def _fake_ack(self, update, now):
        """Dry run: the ack the game would log for an accepted edit, so the digest shows the goal."""
        goal = update.get('goal', {})
        self.builder.observe({'e': 'gack', 'f': self.f, 'rev': len(self.written), 'status': 'accepted',
                              'kind': goal.get('kind'), 'tgt': goal.get('targetId'),
                              'exp': update.get('expiresGameS'), 'g': now})


# ---- sources
def live_publish(work=WORK):
    import goalfeed

    def publish(update):
        return goalfeed.publish(dict(update), work)  # locks work/goals.lock itself
    return publish


def replay(sc, path, max_lines=None):
    from aireport import parse_lines
    with open(path, encoding='utf-8', errors='replace') as fh:
        for n, line in enumerate(fh, 1):
            if max_lines and n > max_lines:
                break
            if 'AIMOD {' in line:
                for row in parse_lines([line]):
                    sc.on_row(row)


class Follower:
    """Reads new complete lines of game.log. A file that shrank is a new match: read from its start."""

    def __init__(self, path, from_start=False):
        self.path, self.pos = Path(path), 0 if from_start else (Path(path).stat().st_size if Path(path).exists() else 0)
        self.partial = b''
        self.restarted = False  # set when the file shrank; the caller resets the sidecar and clears it

    def lines(self):
        if not self.path.exists():
            return []
        if self.path.stat().st_size < self.pos:
            self.pos, self.partial, self.restarted = 0, b'', True
        with open(self.path, 'rb') as fh:
            fh.seek(self.pos)
            data = fh.read()
            self.pos = fh.tell()
        data = self.partial + data
        *complete, self.partial = data.split(b'\n')
        return [c.decode('utf-8', errors='replace') for c in complete]


def session_rows(path, max_bytes=4_000_000):
    """The newest gsess and gcap rows in the last `max_bytes` of the log: a sidecar started mid-match has not seen them and
    a request cannot be written without the session token. Missing from that tail = no session known = no menu."""
    from aireport import parse_lines
    p = Path(path)
    if not p.exists():
        return []
    with open(p, 'rb') as fh:
        size = fh.seek(0, 2)
        fh.seek(max(0, size - max_bytes))
        data = fh.read()
    last = {}
    for line in data.split(b'\n'):
        if b'AIMOD {' in line and (b'gsess' in line or b'gcap' in line):
            for row in parse_lines([line.decode('utf-8', errors='replace')]):
                if row.get('e') in ('gsess', 'gcap'):
                    last[row['e']] = row
    return [last[k] for k in ('gsess', 'gcap') if k in last]


class ProbeMenu:
    """A request menu with one `probe` entry: the live check of the whole request path (nothing is executed in the
    game). Offered to the scripted provider only (steer/__main__.py), never to a model."""

    def items(self, now):
        return [MenuItem(1, 'probe', {'kind': 'probe'}, {'what': 'probe'})]


class QuoteMenu:
    """The `proposeTrade` entries of the game's `tquote` rows (rules/tradegoods.py: a deal the goods pass found but would not send
    because its concession is over the local bound). One entry per quote of this faction, newest `keep` of them, each lapsing at the
    row's `until`; the action is built by `steer.requests.quote_item` from the row's numbers, never from provider text. The entry id
    is the quote's game second, so the same quote keeps its id from one digest to the next."""

    def __init__(self, faction, keep=2):
        self.f, self.keep, self.quotes = faction, keep, {}

    def observe(self, row):
        if row.get('e') == 'gsess':
            self.quotes.clear()
        item = quote_item(row, int(row.get('qid') or 0), self.f)
        if item is not None and item.id > 1:  # id 1 is the probe's
            self.quotes[item.id] = item
            for old in sorted(self.quotes)[:-self.keep]:
                del self.quotes[old]

    def items(self, now):
        return [m for m in self.quotes.values() if m.until is None or m.until > now]


def live_feed():
    import goalfeed
    return goalfeed


def follow(sc, path=GAME_LOG, from_start=False, poll=0.5, max_real_s=None, idle_exit=None):
    from aireport import parse_lines
    fol = Follower(path, from_start)
    if not from_start:
        for row in session_rows(path):
            sc.on_row(row, defer_call=True)

    def pump():
        got = 0
        lines = fol.lines()
        if fol.restarted:
            fol.restarted = False
            sc.reset()
        for line in lines:
            if 'AIMOD {' in line:
                for row in parse_lines([line]):
                    # Follower already advanced to the end of this batch. A provider call here could
                    # drain newer rows before the rest of this batch, even across a session change.
                    sc.on_row(row, defer_call=True)
                    got += 1
        if got:
            sc.call_if_ready()
        return got
    sc.drain = pump
    start = last_rows = time.monotonic()
    while True:
        if pump():
            last_rows = time.monotonic()
        if max_real_s and time.monotonic() - start > max_real_s:
            return 'max_real_s'
        if idle_exit and time.monotonic() - last_rows > idle_exit:
            return 'idle'
        time.sleep(poll)


def report(sc):
    out = sc.stats.summary(sc)
    out['faction'], out['provider'] = sc.f, sc.provider.name
    hit, done = sc.ledger.hit_rate()
    out['ledger'] = {'entries': len(sc.ledger.entries), 'hit': hit, 'reviewed': done,
                     'noop_share': round(sum(e.status == 'noop' for e in sc.ledger.entries) / max(len(sc.ledger.entries), 1), 2)}
    for key in ('calls', 'in_tokens', 'out_tokens', 'errors'):
        if hasattr(sc.provider, key):
            out.setdefault('provider_usage', {})[key] = getattr(sc.provider, key)
    return out

