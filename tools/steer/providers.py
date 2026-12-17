"""Providers behind one interface.

    provider.decide(digest, events) -> Edit

The sidecar passes the same digest and events to every provider and runs the same guards on every answer, so the only
difference between arms is who chose. `makes_calls` False means decide() is never worth calling (`none`).

- none:   digest + ledger only, never decides (arm 1 with the sidecar's bookkeeping, or a dry look at the digest).
- random: a random edit from the same menu (noise control, arm 3). It proposes, the guards dispose, like the others.
- scripted: a timed plan of rule edits from a JSON file (the live check of the adviser rules; see ScriptedProvider).
- claude: Anthropic SDK, structured output for the edit. The SDK is imported and the key read only here, only when
          this provider is built.
A local model is another class with decide(); nothing else changes."""
import json
import random

from steer.model import (CH_ADD, CHANGE_OPS, DIRS, METRICS, Edit, Expect, OP_CLEAR, OP_NOOP, OP_REQUEST, OP_RULES,
                         OP_SET, PRIORITIES, RuleChange, request_edit, rules_edit)

REVIEW_CHOICES = (300, 600, 900)  # game s ahead an Expect reviews, in the menu both machine providers use


def _expect(metric, dirn, by, now, review_in):
    return Expect(metric, dirn, float(by), float(now) + float(review_in))


class NoneProvider:
    name, makes_calls = 'none', False

    def decide(self, digest, events):
        return Edit(OP_NOOP, why='none provider')


class RandomProvider:
    name, makes_calls = 'random', True

    def __init__(self, seed=0, p_noop=0.3, p_clear=0.1, p_rules=0.1, p_request=0.1):
        self.rng, self.p_noop, self.p_clear, self.p_rules = random.Random(seed), p_noop, p_clear, p_rules
        self.p_request = p_request

    def decide(self, digest, events):
        rng, goal = self.rng, digest['goal']
        roll = rng.random()
        if roll < self.p_noop or not events:
            return Edit(OP_NOOP, why='random: noop')
        if goal['active'] and roll < self.p_noop + self.p_clear:
            return Edit(OP_CLEAR, trigger=rng.choice(events).kind, why='random: clear')
        if digest.get('rules') and roll < self.p_noop + self.p_clear + self.p_rules:
            return self._rules(digest, events)
        menu = (digest.get('req') or {}).get('menu')
        if menu and roll < self.p_noop + self.p_clear + self.p_rules + self.p_request:
            pick = rng.choice(menu)  # the same menu the model gets; the guards dispose
            return request_edit(pick['id'], digest['req']['rev'], rng.choice(events).kind, 'random: request ' + pick['k'])
        targets = [t for t in digest['targets'] if t['id'] != goal['tgt']]
        if not targets:
            return Edit(OP_NOOP, why='random: no target')
        t = rng.choice(targets)
        return Edit(OP_SET, target_id=t['id'], priority=rng.choice(PRIORITIES), trigger=rng.choice(events).kind,
                    why='random: ' + str(t['name']),
                    expect=_expect('structs', 'up', 1, digest['g'], rng.choice(REVIEW_CHOICES)))

    def _rules(self, digest, events):
        """One random change from the same menu the model gets: add a ban, move an expiry, or remove one."""
        rng, rules = self.rng, digest['rules']
        mine = [r for r in rules['items'] if r['src'] == 'adv']
        free = [v for v in rules['victims'] if v not in {r['to'] for r in rules['items']}]
        until = rng.choice((None, digest['g'] + 600, digest['g'] + 1800))
        kinds = (['add'] if free else []) + (['change', 'remove'] if mine else [])
        if not kinds:
            return Edit(OP_NOOP, why='random: no rule menu')
        pick = rng.choice(kinds)
        change = (RuleChange(CH_ADD, faction=rng.choice(free), until=until) if pick == 'add'
                  else RuleChange(pick, id=rng.choice(mine)['id'], until=until))
        return rules_edit([change], rules['rev'], rng.choice(events).kind, 'random: rule ' + pick)


class ScriptedProvider:
    """A timed plan of rule edits and requests, for the live check of the adviser rules (docs/TESTBED.md "Adviser rules live check").
    The plan is a JSON list of steps {at, changes, base_delta?, force?, why?}: the next unused step whose `at` (game s)
    the digest has reached is emitted, one per call, in file order; every other call is a noop. A change names its rule
    by victim (`faction`): the provider looks the id up in the digest, so a plan needs no ids. `base_delta` shifts the
    rules revision the edit carries (-1 = a stale baseRevision); `force` publishes the edit although the guards refuse
    it, which is how the game's own refusal (gack rejected stale / rule) is checked. `always_call`: the sidecar does
    not skip a call over an unchanged digest, the plan runs on the clock."""
    name, makes_calls, always_call = 'scripted', True, True

    def __init__(self, plan):
        steps = plan['steps'] if isinstance(plan, dict) else plan
        self.steps = sorted((dict(st) for st in steps), key=lambda st: st['at'])
        self.used = 0

    @classmethod
    def from_file(cls, path):
        import pathlib
        return cls(json.loads(pathlib.Path(path).read_text(encoding='utf-8')))

    def decide(self, digest, events):
        if self.used >= len(self.steps) or digest['g'] < self.steps[self.used]['at']:
            return Edit(OP_NOOP, why='scripted: wait')
        st = self.steps[self.used]
        if 'request' in st:  # {"request": {"kind": "probe", "base_delta"?: n, "menu_id"?: n}}: the menu entry of that kind
            self.used += 1
            want, req = st['request'], digest.get('req') or {}
            item = next((m for m in req.get('menu', []) if m['k'] == want.get('kind')), None)
            return request_edit(item['id'] if item else want.get('menu_id', 0), req.get('rev', 0) + want.get('base_delta', 0),
                                events[0].kind if events else '', st.get('why', f'scripted step {self.used}'))
        if not digest.get('rules'):
            return Edit(OP_NOOP, why='scripted: wait')
        self.used += 1
        rules = digest['rules']
        changes = []
        for c in st['changes']:
            ids = [r['id'] for r in rules['items'] if r['to'] == c.get('faction')]
            changes.append(RuleChange(c['op'], id=ids[0] if ids else -1, faction=c.get('faction', ''), until=c.get('until')))
        return rules_edit(changes, rules['rev'] + st.get('base_delta', 0), events[0].kind if events else '',
                          st.get('why', f'scripted step {self.used}'), bool(st.get('force')))


SYSTEM = """You advise one faction of a Dune: Spice Wars bot. The bot plays the whole game by itself with its own rules. \
You may only (a) set one capture goal on a village, (b) clear it, (c) change this faction's adviser rules or (d) pick one \
entry of digest.req.menu as a one-shot request. A goal \
weights that village in the faction's Annex choice; it never commands an army. A rule (digest.rules) is a hard ban: \
the faction may not voluntarily declare war on the victim until the game second `until` (0 = the whole match); it still \
defends. Roleplay costs win chances, so change rules only for a reason the digest shows.

Each call gives you a digest (this faction's own state, public win-ETAs, up to five candidate villages, your last \
decisions and the edits you have left) and the events that woke you.

Rules:
- The default reply is op "noop". If the faction's numbers look fine, or you are unsure, reply noop. Most replies \
should be noop.
- Never change a goal that is progressing (goal.progressing true) unless a P0 event (p 0) ended or invalidated it.
- A "set" needs: target_id from digest.targets, "trigger" equal to the kind of one event in this call, and an \
expectation: a metric from the list, the direction it should move, by how much (positive), and review_in game seconds \
(300 to 900) after which it is checked. Pick an expectation the edit can really cause and the digest can show.
- Do not return to a village you dropped in the last 10 minutes. Do not edit while budget.left is 0 or your domain \
is in budget.locked.
- Rules: op "rules" with "rules_rev" = digest.rules.rev and "rule_changes", each {op add (faction = a victim, until), \
change (id, until) or remove (id)}. Only items with src adv can be changed; src scn items are the player's and read \
only. A victim must be in digest.rules.victims, `until` must be after digest.g, at most digest.rules.max rules, and the \
rule budget (budget.rleft) counts every change. Use a noop when there is nothing to change.
- Requests: op "request" with "menu_id" = the id of one entry of digest.req.menu and "req_rev" = digest.req.rev. Offer \
nothing that is not in the menu: an empty menu (see digest.req.withheld) means no request is possible now. The game \
executes the entry's own terms once or says why not; it never retries, and an accepted request can still be refused by \
its counterparty. digest.focus and digest.req.last show how earlier requests ended; do not repeat one that failed unless \
an event shows what changed. digest.ops lists everything this build supports.
- "why" is one short sentence; it is kept in a log and never sent to the game."""

EDIT_SCHEMA = {
    'type': 'object',
    'properties': {
        'op': {'type': 'string', 'enum': [OP_NOOP, OP_SET, OP_CLEAR, OP_RULES, OP_REQUEST]},
        'target_id': {'type': 'integer'},
        'priority': {'type': 'string', 'enum': list(PRIORITIES)},
        'trigger': {'type': 'string'},
        'why': {'type': 'string'},
        'metric': {'type': 'string', 'enum': list(METRICS)},
        'dir': {'type': 'string', 'enum': list(DIRS)},
        'by': {'type': 'number'},
        'review_in': {'type': 'integer'},
        'rules_rev': {'type': 'integer'},
        'menu_id': {'type': 'integer'},
        'req_rev': {'type': 'integer'},
        'rule_changes': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {'op': {'type': 'string', 'enum': list(CHANGE_OPS)}, 'id': {'type': 'integer'},
                           'faction': {'type': 'string'}, 'until': {'type': 'integer'}},
            'required': ['op', 'id', 'faction', 'until'], 'additionalProperties': False}},
    },
    'required': ['op', 'target_id', 'priority', 'trigger', 'why', 'metric', 'dir', 'by', 'review_in', 'rules_rev',
                 'rule_changes', 'menu_id', 'req_rev'],
    'additionalProperties': False,
}


def edit_from_reply(reply, now):
    """The Edit of a reply object (EDIT_SCHEMA shape). A malformed one becomes a noop: the guards would reject it
    anyway, and a provider fault must not stop the sidecar."""
    try:
        op = reply['op']
        if op == OP_NOOP:
            return Edit(OP_NOOP, why=str(reply.get('why', ''))[:200])
        if op == OP_REQUEST:  # only a menu id: the action is the sidecar's own entry
            return request_edit(int(reply['menu_id']), int(reply['req_rev']), str(reply.get('trigger', '')),
                                str(reply.get('why', ''))[:200])
        if op == OP_RULES:  # until 0 = the whole match (the schema has no null)
            changes = [RuleChange(c['op'], int(c['id']), str(c['faction']), float(c['until']) if c['until'] else None)
                       for c in reply['rule_changes']]
            return rules_edit(changes, int(reply['rules_rev']), str(reply.get('trigger', '')), str(reply.get('why', ''))[:200])
        ex = None if op == OP_CLEAR else _expect(reply['metric'], reply['dir'], reply['by'], now, reply['review_in'])
        return Edit(op, target_id=int(reply['target_id']), priority=reply['priority'], trigger=reply['trigger'],
                    why=str(reply.get('why', ''))[:200], expect=ex)
    except (KeyError, TypeError, ValueError):
        return Edit(OP_NOOP, why='malformed reply')


class ClaudeProvider:
    name, makes_calls = 'claude', True
    TIMEOUT_S = 45.0
    MODEL = 'claude-opus-5-5'  # the skill's default; --model overrides (e.g. claude-sonnet-5-5 for cost)

    def __init__(self, model=None):
        import anthropic  # only here: no other provider needs the SDK or a key
        # reads ANTHROPIC_API_KEY (or an `ant auth login` profile). The SDK default is a 10 minute timeout with 2
        # retries, and decide() blocks the follow loop: bound it well under Limits.stale_s.
        self.client = anthropic.Anthropic(timeout=self.TIMEOUT_S, max_retries=1)
        self.anthropic = anthropic
        self.model = model or self.MODEL
        self.calls = self.in_tokens = self.out_tokens = self.errors = 0
        self.last_error = ''

    def decide(self, digest, events):
        prompt = json.dumps({'digest': digest, 'events': [e.brief() for e in events]}, separators=(',', ':'))
        try:
            msg = self.client.messages.create(
                model=self.model, max_tokens=2000, system=SYSTEM,
                output_config={'effort': 'low', 'format': {'type': 'json_schema', 'schema': EDIT_SCHEMA}},
                messages=[{'role': 'user', 'content': prompt}])
        except self.anthropic.APIError as e:  # connection, status, timeout: the SDK already retried
            self.errors += 1
            self.last_error = f'{type(e).__name__}: {e}'[:200]
            return Edit(OP_NOOP, why='api error')
        self.calls += 1
        self.in_tokens += msg.usage.input_tokens
        self.out_tokens += msg.usage.output_tokens
        if msg.stop_reason != 'end_turn':  # refusal or max_tokens: no edit
            return Edit(OP_NOOP, why=f'stop {msg.stop_reason}')
        text = next((b.text for b in msg.content if b.type == 'text'), '')
        try:
            reply = json.loads(text)
        except ValueError:
            return Edit(OP_NOOP, why='unparsable reply')
        return edit_from_reply(reply, digest['g'])


def make(name, seed=0, model=None, plan=None):
    if name == 'none':
        return NoneProvider()
    if name == 'random':
        return RandomProvider(seed)
    if name == 'scripted':
        return ScriptedProvider.from_file(plan)
    if name == 'claude':
        return ClaudeProvider(model)
    raise ValueError(f'provider must be one of none, random, scripted, claude, got {name!r}')
