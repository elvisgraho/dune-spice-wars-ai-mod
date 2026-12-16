"""Providers behind one interface (LLM-STEERING.md section 6, "A second provider must exist from day one").

    provider.decide(digest, events) -> Edit

The sidecar passes the same digest and events to every provider and runs the same guards on every answer, so the only
difference between arms is who chose. `makes_calls` False means decide() is never worth calling (`none`).

- none:   digest + ledger only, never decides (arm 1 with the sidecar's bookkeeping, or a dry look at the digest).
- random: a random edit from the same menu (noise control, arm 3). It proposes, the guards dispose, like the others.
- claude: Anthropic SDK, structured output for the edit. The SDK is imported and the key read only here, only when
          this provider is built.
A local model is another class with decide(); nothing else changes."""
import json
import random

from steer.model import DIRS, METRICS, Edit, Expect, OP_CLEAR, OP_NOOP, OP_SET, PRIORITIES

REVIEW_CHOICES = (300, 600, 900)  # game s ahead an Expect reviews, in the menu both machine providers use


def _expect(metric, dirn, by, now, review_in):
    return Expect(metric, dirn, float(by), float(now) + float(review_in))


class NoneProvider:
    name, makes_calls = 'none', False

    def decide(self, digest, events):
        return Edit(OP_NOOP, why='none provider')


class RandomProvider:
    name, makes_calls = 'random', True

    def __init__(self, seed=0, p_noop=0.3, p_clear=0.1):
        self.rng, self.p_noop, self.p_clear = random.Random(seed), p_noop, p_clear

    def decide(self, digest, events):
        rng, goal = self.rng, digest['goal']
        roll = rng.random()
        if roll < self.p_noop or not events:
            return Edit(OP_NOOP, why='random: noop')
        if goal['active'] and roll < self.p_noop + self.p_clear:
            return Edit(OP_CLEAR, trigger=rng.choice(events).kind, why='random: clear')
        targets = [t for t in digest['targets'] if t['id'] != goal['tgt']]
        if not targets:
            return Edit(OP_NOOP, why='random: no target')
        t = rng.choice(targets)
        return Edit(OP_SET, target_id=t['id'], priority=rng.choice(PRIORITIES), trigger=rng.choice(events).kind,
                    why='random: ' + str(t['name']),
                    expect=_expect('structs', 'up', 1, digest['g'], rng.choice(REVIEW_CHOICES)))


SYSTEM = """You advise one faction of a Dune: Spice Wars bot. The bot plays the whole game by itself with its own rules. \
You may only (a) set one capture goal on a village or (b) clear it. A goal weights that village in the faction's Annex \
choice; it never commands an army.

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
- "why" is one short sentence; it is kept in a log and never sent to the game."""

EDIT_SCHEMA = {
    'type': 'object',
    'properties': {
        'op': {'type': 'string', 'enum': [OP_NOOP, OP_SET, OP_CLEAR]},
        'target_id': {'type': 'integer'},
        'priority': {'type': 'string', 'enum': list(PRIORITIES)},
        'trigger': {'type': 'string'},
        'why': {'type': 'string'},
        'metric': {'type': 'string', 'enum': list(METRICS)},
        'dir': {'type': 'string', 'enum': list(DIRS)},
        'by': {'type': 'number'},
        'review_in': {'type': 'integer'},
    },
    'required': ['op', 'target_id', 'priority', 'trigger', 'why', 'metric', 'dir', 'by', 'review_in'],
    'additionalProperties': False,
}


def edit_from_reply(reply, now):
    """The Edit of a reply object (EDIT_SCHEMA shape). A malformed one becomes a noop: the guards would reject it
    anyway, and a provider fault must not stop the sidecar."""
    try:
        op = reply['op']
        if op == OP_NOOP:
            return Edit(OP_NOOP, why=str(reply.get('why', ''))[:200])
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


def make(name, seed=0, model=None):
    if name == 'none':
        return NoneProvider()
    if name == 'random':
        return RandomProvider(seed)
    if name == 'claude':
        return ClaudeProvider(model)
    raise ValueError(f'provider must be one of none, random, claude, got {name!r}')
