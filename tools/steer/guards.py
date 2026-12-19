"""Guards and decision memory. In Step 1 the sidecar enforces these; Step 2 moves them
into the game. Pure logic over game seconds: no clock, no file, no network.

Guards.check says yes or no to an Edit and names the first failed check. A `clear` and a `noop` are free. A clear or set
requires a fresh view of the same goal revision. A `set` also needs a valid Expect, a target
from the digest (target), an unlocked domain (locked), the good-enough bar (bar), not already the goal (duplicate), a
named trigger (trigger), the dwell (dwell), no return (flip) and the budget (budget). A P0 event (a commitment ended or
its premise changed) lifts the bar and the dwell.

A rules edit (adviser roleplay rules, op `rules`) passes, in order: rules on, a fresh view (stale), the rules revision the
provider saw still the current one (stale: a delayed reply must not rebase onto a change made meanwhile), every change
legal against the digest's table (rule: only adviser rules by id, no scenario rule, victim an alive other faction, no
second rule on one victim, at most goalspec.MAX_RULES adviser rules, `until` after the digest's game time or null), a
named trigger, an effect (nothing), the dwell and the budget: the rule budget counts every CHANGED rule, so one batch
cannot spend what several edits would.

A request edit (v3, op `request`) passes, in order: requests on and a menu in the digest (request), a fresh view (stale: its
age, and the request-slot revision it saw still the current one), a menu entry the digest offered (menu: the provider
names an id, never an action), an entry whose kind the build executes (unsupported), a free slot (busy: one in flight and
the publisher's queue full), the same entry not already in flight (duplicate), a named trigger, the dwell and the request
budget. A request is never retried here: once written it is the game's, whatever happens."""
import goalspec
from steer.model import (DIRS, DOMAIN_GOAL, DOMAIN_REQUEST, DOMAIN_RULE, METRICS, OP_CLEAR, OP_NOOP, OP_REQUEST, OP_RULES, P0,
                         LedgerEntry, Rule, Verdict, resolve_rules, CH_ADD, CH_CHANGE)


class Guards:
    def __init__(self, limits):
        self.lim = limits
        self.accepted = []          # (g, domain) of accepted sets, for the budget window
        self.last_set = {}          # domain -> g of the last accepted set
        self.dropped = {}           # target id -> g the LLM dropped it (replaced or cleared)
        self.streak = {}            # domain -> misses in a row
        self.locked_until = {}      # domain -> g
        self.rejects = {}           # reason -> count (the steering metric "rejected edits by reason")

    def _window(self, now):
        return [d for g, d in self.accepted if now - g < self.lim.window]

    def budget_view(self, now):
        used = self._window(now)
        left = min(self.lim.budget_goal - used.count(DOMAIN_GOAL), self.lim.budget_total - len(used))
        rleft = min(self.lim.budget_rule - used.count(DOMAIN_RULE), self.lim.budget_total - len(used))
        qleft = min(self.lim.budget_request - used.count(DOMAIN_REQUEST), self.lim.budget_total - len(used))
        return {'left': max(left, 0), 'rleft': max(rleft, 0), 'qleft': max(qleft, 0),
                'locked': [d for d, until in self.locked_until.items() if until > now]}

    def check(self, edit, now, digest, events, fresh_targets=None, *, goal_changed=False,
              frozen_menu=None, book=None, policy_rev=0, conversation_rev=0):
        """fresh_targets: the candidate ids at `now` (after the provider's latency). A set must still name one, else
        `target`: the digest it chose from is as old as the call. When `frozen_menu` and `book` are supplied for a
        request edit, the chosen entry must match in both the frozen snapshot and the live menu."""
        if goal_changed and edit.op not in (OP_NOOP, OP_RULES, OP_REQUEST):
            v = Verdict(False, 'stale')
        else:
            v = self._check(edit, now, digest, events, frozen_menu=frozen_menu, book=book,
                            policy_rev=policy_rev, conversation_rev=conversation_rev)
        if (v.ok and edit.op not in (OP_NOOP, OP_CLEAR, OP_RULES, OP_REQUEST) and fresh_targets is not None
                and edit.target_id not in fresh_targets):
            v = Verdict(False, 'target')
        if not v.ok:
            self.rejects[v.reason] = self.rejects.get(v.reason, 0) + 1
        return v

    def _check(self, edit, now, digest, events, *, frozen_menu=None, book=None, policy_rev=0, conversation_rev=0):
        lim, goal = self.lim, digest['goal']
        if edit.op == OP_NOOP:
            return Verdict(True, 'noop')
        if edit.op == OP_RULES:
            return self._check_rules(edit, now, digest, events)
        if edit.op == OP_REQUEST:
            return self._check_request(edit, now, digest, events, frozen_menu=frozen_menu, book=book,
                                       policy_rev=policy_rev, conversation_rev=conversation_rev)
        if now - digest['g'] > lim.stale_s:
            return Verdict(False, 'stale')
        if edit.op == OP_CLEAR:
            return Verdict(bool(goal['active']), 'ok' if goal['active'] else 'nothing')
        ex = edit.expect
        if (ex is None or ex.metric not in METRICS or ex.dir not in DIRS or not ex.by > 0
                or not lim.review_min <= ex.review_g - now <= lim.review_max):
            return Verdict(False, 'expect')
        if edit.target_id not in {t['id'] for t in digest['targets']}:
            return Verdict(False, 'target')
        if self.locked_until.get(edit.domain, 0) > now:
            return Verdict(False, 'locked')
        p0 = any(e.prio == P0 for e in events)
        if goal['active'] and goal['progressing'] and not p0:
            return Verdict(False, 'bar')
        if goal['active'] and goal['tgt'] == edit.target_id:
            return Verdict(False, 'duplicate')
        if edit.trigger not in {e.kind for e in events}:
            return Verdict(False, 'trigger')
        last = self.last_set.get(edit.domain)
        if last is not None and now - last < lim.dwell and not p0:
            return Verdict(False, 'dwell')
        if now - self.dropped.get(edit.target_id, -1e9) < lim.flip_window:
            return Verdict(False, 'flip')
        if self.budget_view(now)['left'] <= 0:
            return Verdict(False, 'budget')
        return Verdict(True, 'ok')

    def _check_rules(self, edit, now, digest, events):
        lim, rules = self.lim, digest.get('rules')
        if not lim.rules_on or not rules:
            return Verdict(False, 'rule')
        if now - digest['g'] > lim.stale_s or edit.base_rev != rules['rev']:
            return Verdict(False, 'stale')
        table = [_rule(r) for r in rules['items']]
        adv, err = resolve_rules(table, edit.changes)
        if err or not edit.changes:
            return Verdict(False, 'rule')
        if len(adv) > goalspec.MAX_RULES:
            return Verdict(False, 'rule')
        for c in edit.changes:
            if c.op == CH_ADD and c.faction not in rules['victims']:
                return Verdict(False, 'rule')
            if c.op in (CH_ADD, CH_CHANGE) and c.until is not None and not (
                    isinstance(c.until, (int, float)) and not isinstance(c.until, bool) and c.until > digest['g']):
                return Verdict(False, 'rule')
        if edit.trigger not in {e.kind for e in events}:
            return Verdict(False, 'trigger')
        if sorted((r.faction, r.until) for r in adv) == sorted((r.faction, r.until) for r in table if r.src == 'adv'):
            return Verdict(False, 'nothing')
        last = self.last_set.get(DOMAIN_RULE)
        if last is not None and now - last < lim.dwell and not any(e.prio == P0 for e in events):
            return Verdict(False, 'dwell')
        if len(edit.changes) > self.budget_view(now)['rleft']:
            return Verdict(False, 'budget')
        return Verdict(True, 'ok')

    def _check_request(self, edit, now, digest, events, *, frozen_menu=None, book=None, policy_rev=0, conversation_rev=0):
        lim, req = self.lim, digest.get('req')
        if not lim.req_on or not req:
            return Verdict(False, 'request')
        if now - digest['g'] > lim.stale_s or edit.base_req_rev != req['rev']:
            return Verdict(False, 'stale')
        if frozen_menu is not None and book is not None:
            entry, why = book.validate_frozen_choice(frozen_menu, edit.menu_id, now,
                                                     policy_rev=policy_rev, conversation_rev=conversation_rev)
            if entry is None:
                return Verdict(False, why)
        item = next((m for m in req['menu'] if m['id'] == edit.menu_id), None)
        if item is None:
            return Verdict(False, 'menu')  # withheld, expired or never offered
        if item['k'] not in req['caps']:
            return Verdict(False, 'unsupported')
        if req['inflight'] and req['queued'] >= lim.req_queue:
            return Verdict(False, 'busy')
        if req['inflight'] and req['inflight'].get('menu') == edit.menu_id:
            return Verdict(False, 'duplicate')
        if edit.trigger not in {e.kind for e in events}:
            return Verdict(False, 'trigger')
        last = self.last_set.get(DOMAIN_REQUEST)
        if last is not None and now - last < lim.dwell and not any(e.prio == P0 for e in events):
            return Verdict(False, 'dwell')
        if self.budget_view(now)['qleft'] <= 0:
            return Verdict(False, 'budget')
        return Verdict(True, 'ok')

    def commit(self, edit, now, digest):
        """Book an accepted edit: budget, dwell, and the target it drops."""
        goal = digest['goal']
        if edit.op == OP_NOOP:
            return
        if edit.op == OP_REQUEST:
            self.accepted.append((now, DOMAIN_REQUEST))
            self.last_set[DOMAIN_REQUEST] = now
            return
        if edit.op == OP_RULES:
            self.accepted += [(now, DOMAIN_RULE)] * len(edit.changes)
            self.last_set[DOMAIN_RULE] = now
            return
        if goal['active'] and goal['tgt'] and (edit.op == OP_CLEAR or goal['tgt'] != edit.target_id):
            self.dropped[goal['tgt']] = now
        if edit.op != OP_CLEAR:
            self.accepted.append((now, edit.domain))
            self.last_set[edit.domain] = now

    def release(self, domain, g):
        """Undo `commit`'s budget and dwell for an edit the game then refused."""
        self.accepted = [a for a in self.accepted if a != (g, domain)]  # a rules edit booked one entry per change
        times = [t for t, d in self.accepted if d == domain]
        if times:
            self.last_set[domain] = max(times)
        else:
            self.last_set.pop(domain, None)

    def note_outcome(self, domain, outcome, now):
        """A reviewed Expect: two misses in a row lock the domain for lock_s."""
        if outcome == 'hit':
            self.streak[domain] = 0
            return
        self.streak[domain] = self.streak.get(domain, 0) + 1
        if self.streak[domain] >= self.lim.lock_misses:
            self.streak[domain] = 0
            self.locked_until[domain] = now + self.lim.lock_s


def _rule(view):
    return Rule(view['id'], view['to'], view['until'], view['src'])


class Ledger:
    """The sidecar's decision memory: one LedgerEntry per Edit the guards saw (accepted, rejected or noop). Appended
    to a JSONL file when `path` is given. The `why` text lives here only; the game never sees it."""

    def __init__(self, path=None):
        self.entries, self.path, self.rev = [], path, 0
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('', encoding='utf-8')

    def record(self, edit, verdict, now, base=None):
        self.rev += 1
        if edit.op == OP_NOOP:
            status = 'noop'
        else:
            status = 'active' if verdict.ok and edit.op not in (OP_CLEAR, OP_RULES) else 'closed' if verdict.ok else 'rejected'  # a request stays active until the game reports it over
        ex = edit.expect
        entry = LedgerEntry(self.rev, now, edit.domain, edit.label(), edit.trigger, edit.why, status,
                            reason=verdict.reason, target_id=edit.target_id, base=base,
                            expect=None if ex is None else {'metric': ex.metric, 'dir': ex.dir, 'by': ex.by, 'review_g': ex.review_g})
        self.entries.append(entry)
        self._write(entry)
        return entry

    def _write(self, entry):
        if self.path is not None:
            import json
            from dataclasses import asdict
            with self.path.open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(asdict(entry), sort_keys=True) + '\n')

    def due(self, now):
        return [e for e in self.entries if e.status == 'active' and e.expect and e.expect['review_g'] <= now]

    def close(self, entry, outcome):
        entry.status, entry.outcome = 'closed', outcome
        self._write(entry)

    def tail(self, n):
        return [e.brief() for e in self.entries[-n:]]

    def hit_rate(self):
        done = [e for e in self.entries if e.outcome]
        return (sum(e.outcome == 'hit' for e in done), len(done))


def review(entry, metrics):
    """'hit' when the Expect's metric moved the promised way by at least `by` since the edit, else 'miss' (also when
    the metric is unreadable)."""
    ex, now = entry.expect, metrics.get(entry.expect['metric'])
    if not isinstance(now, (int, float)) or not isinstance(entry.base, (int, float)):
        return 'miss'
    moved = now - entry.base if ex['dir'] == 'up' else entry.base - now
    return 'hit' if moved >= ex['by'] else 'miss'
