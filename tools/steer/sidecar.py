"""The steering sidecar: rows in, at most one guarded edit per call out.

    Sidecar.on_row(row)     one parsed AIMOD row (normalized at the input boundary)
    Sidecar.catchup(rows)   reconstruct session state with zero provider calls and zero file writes
    follow(...)             catches up from latest gsess, then follows game.log live
    replay(...)             feeds on_row from an archived log, no waiting, nothing written (dry run)

One steered faction per run; every other faction is the control. Output goes through `publish`: tools/goalfeed.py in a
live run, a list in a dry run. The sidecar never decides alone: the provider proposes, Guards dispose. Live edits are
always session-pinned (`match`)."""
import inspect
import json
import time
from collections import Counter
from pathlib import Path

from steer import guards as G
from steer.digest import DigestBuilder, content_hash, size
from steer.events import EventDetector, EventQueue, menu_events, request_events
from steer.model import (OP_NOOP, OP_REQUEST, OP_RULES, OP_SET, P0, P1, RULE_KIND, SRC_ADV, Event, Limits, Rule,
                         resolve_rules)
from steer.normalize import normalize_row, parse_normalized_lines
from steer.requests import MenuItem, RequestBook, quote_item
from steer.world import Ownership

TOOLS = Path(__file__).resolve().parents[1]
GAME = TOOLS.parents[1]
GAME_LOG = GAME / 'game.log'
WORK = TOOLS.parent / 'work'

TERMINAL = ('goal_done', 'goal_expired', 'target_invalid')   # one per goal revision
_CATCHUP_CHUNK = 262_144


def _call_with_supported_kwargs(fn, args, kw):
    """Call `fn(*args, **filtered_kw)` passing only keyword arguments accepted by `fn`'s signature."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(*args)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
        return fn(*args, **kw)
    accepted = {k: v for k, v in kw.items() if k in sig.parameters}
    return fn(*args, **accepted)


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
        self.capacity_errors = 0
        self.norm_errors = 0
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
            'capacity_errors': self.capacity_errors, 'norm_errors': self.norm_errors,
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
        self.last_error = ''
        self.row_observers = []  # optional callbacks(row) for FactionInterface / DialogueCoordinator

    def register_observer(self, fn):
        """Register a read-only observer callback invoked with every normalized row in `on_row`."""
        if fn not in self.row_observers:
            self.row_observers.append(fn)
        return fn

    def publish_command(self, update):
        """Publish a session-pinned v4 command update through this sidecar's publisher."""
        if not update.get('match'):
            raise ValueError('refusing to publish unpinned v4 command without session match token')
        if self.publish is None:
            self.written.append(update)
            return None
        written = self.publish(update)
        self.written.append(update)
        return written

    def _fresh_match_state(self):
        """Everything keyed to one match's game clock. A new match restarts that clock at 0, so keeping any of it
        leaves the sidecar silent or carrying stale revisions."""
        self.world = Ownership()
        prev_book = getattr(self, 'book', None)
        self.book = RequestBook(self.f, self.lim)
        if prev_book is not None:
            self.book.next_rid = max(self.book.next_rid, prev_book.next_rid)
            self.book.next_did = max(self.book.next_did, prev_book.next_did)
        self.builder = DigestBuilder(self.f, self.lim, self.world, self.book)
        self.req_entry = {}  # request id -> (LedgerEntry, game s of the write), closed when the game reports it over
        self.offered = set()  # menu ids the digest showed at the last row: a new one is an `opportunity`
        self.conversation_rev = 0  # separate revision counter for user/dialogue corrections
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
        """A new match began (new gsess token, or the log shrank): drop the old match's state."""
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

    def bump_conversation_rev(self, reason=''):
        """Advance the separate user/dialogue correction revision so obsolete drafts are invalidated."""
        self.conversation_rev += 1
        return self.conversation_rev

    def cancel_request(self, rid, now=None):
        """Request pre-take cancellation of `rid`. A published request stays `cancel_pending` until game ack."""
        return self.book.request_cancel(rid, self.builder.g if now is None else now)

    def _goal_target(self):
        return self.builder.goal.get('tgt') if self.builder.goal_active() else None

    # ---- startup catch-up (zero provider calls, zero file writes)
    def catchup(self, rows):
        """Reconstruct active rules, revisions, request/command book state, menus, and pending work from `rows`
        with ZERO provider calls and ZERO file writes."""
        count = 0
        for row in rows:
            self.on_row(row, defer_call=True, catchup=True)
            count += 1
        self.queue.drain()  # drop historical catch-up events so they do not trigger a spurious immediate call
        now = self.builder.g
        self.offered = {m['id'] for m in self.book.menu_view(now)}
        if self.match is not None:
            self._restore_requests()  # read-only merge of same-session publisher state
        return count

    def catchup_log(self, path):
        """Locate the latest complete session (`gsess`) in `path` (even for logs > 4 MB) and reconstruct state
        with zero provider calls and zero file writes. Returns (rows_read, next_byte_pos)."""
        rows, next_pos = catchup_rows(path, include_final=True)
        return self.catchup(rows), next_pos

    # ---- one row
    def on_row(self, row, *, defer_call=False, catchup=False):
        norm_errs = []
        row = normalize_row(row, errors=norm_errs)
        if norm_errs:
            self.stats.norm_errors += len(norm_errs)
        if row.get('e') == 'gsess' and self.match is not None and row.get('tok') != self.match:
            self.reset()
        st = self.stats
        st.rows += 1
        g = row.get('g')
        if isinstance(g, (int, float)) and not isinstance(g, bool):
            st.g_first = g if st.g_first is None else st.g_first
            st.g_last = max(st.g_last or 0, g)
        if row.get('e') == 'gsess':
            tok = row.get('tok')
            if isinstance(tok, str) and tok:
                self.match = self.book.match = tok
                if not catchup:
                    self._feed_adopt_session(self.f, self.match)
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
            if not catchup:
                self.queue.push(ev)
            if ev.kind == 'goal_done' and (row.get('e') != 'gfx' or row.get('rev') == self.builder.goal.get('rev')):
                self.builder.goal['done'] = True
        now = self.builder.g
        gl = self.builder.goal
        if before[0] and gl.get('rev') == before[1] and not self.builder.goal_active() and gl.get('tgt') \
                and not gl.get('done') and self._first_end():
            ev = Event('goal_expired', str(gl.get('tgt')), P0, now)  # lapsed without the village
            st.events[ev.kind] += 1
            if not catchup:
                self.queue.push(ev)
        if not catchup:
            self._review(now)
        self._requests(row, now, catchup=catchup)
        for obs in self.row_observers:
            obs(row)
        if not defer_call and not catchup:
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
            return _call_with_supported_kwargs(fn, args, kw)
        except (OSError, TimeoutError, ValueError) as exc:
            self.stats.feed_errors += 1
            self.last_error = str(exc)
            return None

    def _feed_adopt_session(self, faction, match):
        if getattr(self.feed, 'adopt_session', None) is not None:
            return self._feed('adopt_session', faction, match)
        return self._feed('new_session', faction, match)

    def _restore_requests(self):
        """A sidecar restarted mid-match reads the publisher's record of this faction (read-only): preserves monotonic
        requestId / decisionId across sessions, and restores accepted revisions + in-flight work ONLY for the same
        session token."""
        st = self._feed('request_state', self.f)
        if st:
            self.book.next_rid = max(self.book.next_rid, st.get('last_rid', 0) + 1)
            if st.get('match') == self.match:
                self.book.rev_acc = max(self.book.rev_acc, st.get('acc', 0))
                if st.get('flight'):
                    self.book.adopt(st['flight'], self.builder.g)
        cst = self._feed('command_state', self.f)
        if cst:
            self.book.next_did = max(self.book.next_did, cst.get('last_did', 0) + 1)
            if cst.get('match') == self.match:
                self.book.cmd_rev_acc = max(self.book.cmd_rev_acc, cst.get('acc', 0))
                if cst.get('flight'):
                    self.book.adopt_command(cst['flight'], self.builder.g)

    def _can_promote_request(self, nxt):
        """Recheck session, policy revision, conversation revision, and live menu match before promoting queued work."""
        if nxt.get('match') != self.match:
            return False
        rid = nxt.get('requestId')
        req = self.book.by_rid.get(rid)
        if req is not None:
            if req.policy_rev != self.builder.rev or req.conversation_rev != self.conversation_rev:
                return False
        if self.menu_sources and not self.book.live_matches_action(nxt['action'], self.builder.g):
            return False
        return True

    def _requests(self, row, now, *, catchup=False):
        """Fold request/command rows into the book, feed each menu source ONCE per row, free the publisher's slot
        when the game ended a request (outside catch-up), and wake on news."""
        book = self.book
        for src in self.menu_sources:  # single-pass menu reading: each source observes each row exactly once
            if hasattr(src, 'observe'):
                src.observe(row)
        notices = book.observe(row, now)
        if not catchup:
            promo_kw = {'now': now, 'match': self.match, 'policy_rev': self.builder.rev,
                        'conv_rev': self.conversation_rev, 'can_promote': self._can_promote_request}
            for name, item in notices:
                if name == 'admitted':
                    self._feed('ack_request', self.f, item.rev, 'accepted', **promo_kw)
                elif name == 'rejected':
                    self._promoted(self._feed('ack_request', self.f, item.rev, 'rejected', **promo_kw), now)
                    self._close_request(item)
                elif name.startswith('stage:') and item.ended:
                    self._promoted(self._feed('finish_request', self.f, item.rid, **promo_kw), now)
                    self._close_request(item)
                elif name == 'cmd_admitted':
                    self._feed('ack_command', self.f, item.rev, 'accepted', now=now, match=self.match,
                               policy_rev=self.builder.rev, conv_rev=self.conversation_rev)
                elif name == 'cmd_rejected':
                    self._feed('ack_command', self.f, item.rev, 'rejected', now=now, match=self.match,
                               policy_rev=self.builder.rev, conv_rev=self.conversation_rev)
                elif name.startswith('cmd_stage:') and item.ended:
                    self._feed('finish_command', self.f, item.did, now=now, match=self.match, status=item.state,
                               policy_rev=self.builder.rev, conv_rev=self.conversation_rev)
            gone = book.unresolved(now)
            if gone is not None:
                self._promoted(self._feed('finish_request', self.f, gone.rid, **promo_kw), now)
                self._close_request(gone)
                notices = [*notices, ('stage:unknown', gone)]
            for ev in request_events(notices, now):
                self.stats.events[ev.kind] += 1
                self.queue.push(ev)
        if self.menu_sources:
            book.set_menu([m for src in self.menu_sources for m in src.items(now)])
        if not catchup:
            offered = {m['id']: m for m in book.menu_view(now)}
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
        tok = row.get('match') if row.get('match') is not None else row.get('tok')
        if tok is not None and self.match is not None and tok != self.match:
            return
        hit = self.pending.pop(row.get('rev'), None)
        if hit is None:
            return
        entry, wrote_g = hit
        if isinstance(row.get('g'), (int, float)) and not isinstance(row.get('g'), bool):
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
        frozen_menu = (self.book.freeze_menu(digest['g'], policy_rev=self.builder.rev,
                                             conversation_rev=self.conversation_rev, now=now)
                       if self.lim.req_on else None)
        try:
            edit = self.provider.decide(digest, events)
            decided = self._clock_after(now)
        finally:
            self.in_call = False
        if session != self.session_n or match != self.match:
            return  # a new match began while the provider was thinking: its answer is about the old one
        self.stats.proposals[edit.op] += 1
        # the digest is as old as the call: judge the reply against the goal, rules, and frozen+live menus as they are now
        now_digest = dict(digest, goal=self.builder.goal_view())
        if self.lim.rules_on:
            now_digest['rules'] = self.builder.rules_view()
        if self.lim.req_on:
            now_digest['req'] = self.book.view(decided)
        verdict = self.guards.check(edit, decided, now_digest, events, {t['id'] for t in self.builder.targets()},
                                    goal_changed=goal_rev != self.builder.goal.get('rev'),
                                    frozen_menu=frozen_menu, book=self.book,
                                    policy_rev=self.builder.rev, conversation_rev=self.conversation_rev)
        # Never publish unpinned sidecar edits (live publish requires a session token from `gsess`).
        if verdict.ok and edit.op != OP_NOOP and self.publish is not None and not self.match:
            verdict = G.Verdict(False, 'no_session')
            self.guards.rejects['no_session'] = self.guards.rejects.get('no_session', 0) + 1
        base = self.builder.metrics().get(edit.expect.metric) if edit.expect else None
        entry = self.ledger.record(edit, verdict, decided, base)
        if verdict.ok and edit.op != OP_NOOP:
            self.guards.commit(edit, decided, now_digest)
            self.stats.accepted += 1
            frozen_entry = frozen_menu.get(edit.menu_id) if (edit.op == OP_REQUEST and frozen_menu is not None) else None
            self._write(edit, entry, decided, now_digest if edit.op == OP_RULES else digest, frozen_entry=frozen_entry)
        elif edit.op == OP_RULES and edit.force and self.publish is not None and self.match:
            self.stats.forced += 1  # the scripted provider's way to show the game's own refusal
            self._write_rules(edit, entry, decided, now_digest)

    def _clock_after(self, call_g):
        """Game time when the provider's answer lands: live, the rows the game wrote meanwhile are fed first (the
        staleness bound is then measured, not assumed); a replay adds sim_latency."""
        if self.drain is not None:
            self.drain()
            return max(self.builder.g, call_g)
        return call_g + self.sim_latency

    def _fail_publish(self, entry, now, exc):
        import goalfeed
        if isinstance(exc, goalfeed.CapacityError):
            self.stats.capacity_errors += 1
            reason = 'capacity'
        elif isinstance(exc, goalfeed.StaleSessionError):
            self.stats.feed_errors += 1
            reason = 'stale'
        else:
            self.stats.feed_errors += 1
            reason = 'publish'
        self.last_error = str(exc)
        entry.status, entry.reason = 'rejected', reason
        self.guards.release(entry.domain, now)
        self.stats.accepted = max(0, self.stats.accepted - 1)
        self.ledger._write(entry)

    def _write(self, edit, entry, now, digest, *, frozen_entry=None):
        if edit.op == OP_RULES:
            return self._write_rules(edit, entry, now, digest)
        if edit.op == OP_REQUEST:
            return self._write_request(edit, entry, now, digest, frozen_entry=frozen_entry)
        update = {'faction': self.f, 'op': edit.op, 'observedGameS': digest['g']}
        if self.match:
            update['match'] = self.match
        if edit.op == OP_SET:
            update['expiresGameS'] = int(edit.expect.review_g + self.lim.expiry_slack)
            update['goal'] = {'kind': edit.kind, 'targetId': edit.target_id, 'priority': edit.priority}
        try:
            written = self.publish(update) if self.publish else None
        except (ValueError, OSError, TimeoutError) as exc:
            self._fail_publish(entry, now, exc)
            return
        self.written.append(update)
        if written is not None:
            self.pending[written['revision']] = (entry, now)
        elif self.publish is None:
            self._fake_ack(update, now)

    def _write_rules(self, edit, entry, now, digest):
        """Publish the faction's COMPLETE adviser list as one goals-file `rules` update."""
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
        try:
            written = self.publish(update) if self.publish else None
        except (ValueError, OSError, TimeoutError) as exc:
            self._fail_publish(entry, now, exc)
            return
        self.written.append(update)
        if written is not None:
            self.pending[written['revision']] = (entry, now)
            self.builder.expect_rules(written['revision'], rules)
        elif self.publish is None:
            rev = len(self.written)
            self.builder.expect_rules(rev, rules)
            self.builder.observe({'e': 'gack', 'f': self.f, 'rev': rev, 'status': 'accepted', 'g': now})

    def _write_request(self, edit, entry, now, digest, *, frozen_entry=None):
        """Publish the frozen canonical menu entry the provider chose as a v3 request. Never re-fetches a mutable
        action from a shifted menu index."""
        import goalfeed
        source_item = frozen_entry if frozen_entry is not None else self.book.item(edit.menu_id)
        if source_item is None:
            self._fail_publish(entry, now, ValueError('menu entry vanished before write'))
            return
        st = self._feed('request_state', self.f)
        if st:
            self.book.next_rid = max(self.book.next_rid, st.get('last_rid', 0) + 1)
        prev_next_rid = self.book.next_rid
        req = self.book.new(source_item, digest['g'], now,
                            policy_rev=self.builder.rev, conversation_rev=self.conversation_rev)
        if req.expires <= max(digest['g'], now):
            self.book.by_rid.pop(req.rid, None)
            self.book.next_rid = prev_next_rid
            self._fail_publish(entry, now, ValueError(f'request expired before write ({req.expires} <= {now})'))
            return
        try:
            update = goalfeed.request_update(self.f, req.action, edit.base_req_rev, digest['g'], req.expires,
                                             self.match, req.rid)
            self.req_entry[req.rid] = (entry, now)
            written = self._publish_request(update)
        except (ValueError, OSError, TimeoutError) as exc:
            self.req_entry.pop(req.rid, None)
            self.book.by_rid.pop(req.rid, None)
            self.book.next_rid = prev_next_rid
            self._fail_publish(entry, now, exc)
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
        """The publisher's answer for a request: the update as written, {'queued': n, ...}, or None (dry run)."""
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
        if not update.get('match'):
            raise ValueError('refusing to publish unpinned sidecar edit without a session match token')
        return goalfeed.publish(dict(update), work)  # locks work/goals.lock itself
    return publish


def replay(sc, path, max_lines=None):
    with open(path, encoding='utf-8', errors='replace') as fh:
        for n, line in enumerate(fh, 1):
            if max_lines and n > max_lines:
                break
            if 'AIMOD {' in line:
                for row in parse_normalized_lines([line]):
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


def find_latest_session_offset(path, chunk_size=_CATCHUP_CHUNK, end_pos=None):
    """Scan `path` backward in chunks to find the exact byte offset of the latest complete `gsess` row, even in
    finished logs much larger than 4 MB. Returns int byte offset or None."""
    p = Path(path)
    if not p.exists():
        return None
    file_size = p.stat().st_size
    limit = file_size if end_pos is None else min(end_pos, file_size)
    if limit <= 0:
        return None
    with open(p, 'rb') as fh:
        pos = limit
        tail = b''
        while pos > 0:
            read_start = max(0, pos - chunk_size)
            fh.seek(read_start)
            buf = fh.read(pos - read_start) + tail
            if read_start > 0:
                nl = buf.find(b'\n')
                if nl < 0:
                    tail = buf
                    pos = read_start
                    continue
                tail = buf[:nl]
                scan = buf[nl + 1:]
                base_offset = read_start + nl + 1
            else:
                tail = b''
                scan = buf
                base_offset = 0
            # Walk lines in `scan` from newest to oldest, computing exact byte offsets.
            cursor = len(scan)
            while cursor > 0:
                if scan[cursor - 1:cursor] == b'\n':
                    line_end = cursor - 1
                else:
                    line_end = cursor
                prev_nl = scan.rfind(b'\n', 0, line_end)
                line_start = prev_nl + 1
                line = scan[line_start:line_end]
                if b'AIMOD {' in line and b'gsess' in line:
                    rows = parse_normalized_lines([line.decode('utf-8', errors='replace')])
                    if any(r.get('e') == 'gsess' and isinstance(r.get('tok'), str) and r['tok'] for r in rows):
                        return base_offset + line_start
                cursor = prev_nl + 1 if prev_nl >= 0 else 0
            pos = read_start
        if tail and b'AIMOD {' in tail and b'gsess' in tail:
            rows = parse_normalized_lines([tail.decode('utf-8', errors='replace')])
            if any(r.get('e') == 'gsess' and isinstance(r.get('tok'), str) and r['tok'] for r in rows):
                return 0
    return None


def catchup_rows(path, end_pos=None, *, include_final=False):
    """Read and normalize every AIMOD row from the latest `gsess` in `path` forward up to `end_pos` (or EOF).
    Returns (rows, next_byte_pos) where `next_byte_pos` is right after the last complete line consumed."""
    p = Path(path)
    if not p.exists():
        return [], 0
    file_size = p.stat().st_size
    limit = file_size if end_pos is None else min(end_pos, file_size)
    start = find_latest_session_offset(p, end_pos=limit)
    if start is None:
        return [], limit
    rows = []
    consumed = start
    with open(p, 'rb') as fh:
        fh.seek(start)
        while consumed < limit:
            raw = fh.readline(limit - consumed)
            if not raw:
                break
            if not raw.endswith(b'\n') and not include_final:
                break  # leave an incomplete live trailing line for Follower
            consumed += len(raw)
            if b'AIMOD {' in raw:
                rows.extend(parse_normalized_lines([raw.decode('utf-8', errors='replace')]))
    return rows, consumed


def session_rows(path, max_bytes=None):
    """The newest normalized `gsess` and `gcap` rows of the latest session in `path`. Scans backward with no 4 MB
    truncation when `max_bytes` is None."""
    p = Path(path)
    if not p.exists():
        return []
    if max_bytes is None:
        rows, _ = catchup_rows(p, include_final=True)
    else:
        with open(p, 'rb') as fh:
            size_b = fh.seek(0, 2)
            fh.seek(max(0, size_b - max_bytes))
            data = fh.read()
        rows = []
        for line in data.split(b'\n'):
            if b'AIMOD {' in line and (b'gsess' in line or b'gcap' in line):
                rows.extend(parse_normalized_lines([line.decode('utf-8', errors='replace')]))
    last = {}
    for row in rows:
        if row.get('e') in ('gsess', 'gcap'):
            last[row['e']] = row
    return [last[k] for k in ('gsess', 'gcap') if k in last]


class ProbeMenu:
    """A request menu with one `probe` entry: the live check of the whole request path (nothing is executed in the
    game). Offered to the scripted provider only (steer/__main__.py), never to a model."""

    def items(self, now):
        return [MenuItem(1, 'probe', {'kind': 'probe'}, {'what': 'probe'})]


class QuoteMenu:
    """The `proposeTrade` entries of the game's `tquote` rows. Uses deterministic non-colliding menu ids
    (1_000_000..1_799_999) rather than bare game seconds so quotes never collide with ballots or probes."""

    def __init__(self, faction, keep=2):
        self.f, self.keep, self.quotes, self._seq = faction, keep, {}, 0

    def reset(self):
        self.quotes.clear()
        self._seq = 0

    def observe(self, row):
        row = normalize_row(row)
        if row.get('e') == 'gsess':
            self.reset()
            return
        item = quote_item(row, None, self.f)
        if item is not None:
            self._seq += 1
            self.quotes[item.id] = (self._seq, item)
            if len(self.quotes) > self.keep:
                oldest = sorted(self.quotes, key=lambda k: self.quotes[k][0])[:-self.keep]
                for old in oldest:
                    del self.quotes[old]

    def items(self, now):
        ordered = sorted(self.quotes.values(), key=lambda pair: pair[0])
        return [m for _, m in ordered if m.until is None or m.until > now]


def live_feed():
    import goalfeed
    return goalfeed


def follow(sc, path=GAME_LOG, from_start=False, poll=0.5, max_real_s=None, idle_exit=None):
    fol = Follower(path, from_start)
    if not from_start and Path(path).exists() and isinstance(fol.pos, int):
        rows, next_pos = catchup_rows(path, end_pos=fol.pos, include_final=False)
        fol.pos = next_pos
        sc.catchup(rows)

    def pump():
        got = 0
        lines = fol.lines()
        if fol.restarted:
            fol.restarted = False
            sc.reset()
        for line in lines:
            if 'AIMOD {' in line:
                for row in parse_normalized_lines([line]):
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
