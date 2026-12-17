"""The goal file contract shared by its writer (tools/goalfeed.py) and the game hook that reads it (rules/goals.py).

Live steering contract: {"updates": [update, ...]}, an update being {v, match?, faction, revision, observedGameS?,
expiresGameS?, op, goal?, rules?, baseRevision?, requestId?, action?}. Extend a vocabulary here; the hook rejects
anything else.

Version 2 adds op `rules`: `rules` is the faction's COMPLETE adviser list (each element {kind, faction, untilGameS?}),
`baseRevision` the last rules revision the writer saw accepted (0 = none yet). A v1 update (set / clear) is still
accepted: the hook takes v in ACCEPTED_VERSIONS, and only a `rules` update must be v 2.

Version 3 adds op `request`, the one-shot exact request (docs/AUTONOMOUS-DIPLOMACY.md section 4). A request is NOT
desired state: it is executed once or not at all. It must carry the session token (`match`), `observedGameS` within
GOAL_STALE_MAX of game time, `expiresGameS` in the future and at most REQUEST_MAX_S ahead, `baseRevision` equal to the
last accepted revision of the request slot (0 = none yet), `requestId` (a positive integer, strictly increasing per
faction) and `action` ({kind in REQUEST_KINDS, ...}). Only `request` may be v 3; set / clear stay v 1 or 2, rules v 2.

Desired state (versioned by revision + baseRevision, kept until replaced or expired): the capture goal (slot `goal`) and
the adviser restrictions (slot `rules`). Preference and objective have no game-side owner in this build (CAPABILITIES).

Slots: the file keeps the newest update per (faction, slot), slot = 'rules' for op rules, 'goal' for set / clear,
'request' for op request, so publishing one never drops another (an unacknowledged request survives every unrelated
write). Revisions are ONE counter per faction shared by all slots (strictly increasing across them, so a `gack` row's
(f, rev) names one update); the game keeps the last accepted revision per faction and slot and judges stale per slot."""

GAME_PATH = 'ai-mod/work/goals.json'  # as the game opens it: relative to its working directory, the D4X folder
VERSION = 2  # the version a set / clear / rules update is written with; VERSION_OF_OP names the others
REQUEST_VERSION = 3
ACCEPTED_VERSIONS = (1, 2, 3)  # v1 capture updates stay valid; op `rules` needs RULES_VERSION, op `request` v 3
RULES_VERSION = 2
UPDATE = ('v', 'match', 'faction', 'revision', 'observedGameS', 'expiresGameS', 'op', 'goal', 'rules', 'baseRevision',
          'requestId', 'action')
GOAL = ('kind', 'targetId', 'priority')
OPS = ('set', 'clear', 'rules', 'request')
VERSION_OF_OP = {'set': VERSION, 'clear': VERSION, 'rules': RULES_VERSION, 'request': REQUEST_VERSION}
KINDS = ('capture',)  # kinds with an executor
PRIORITIES = ('normal', 'high')
RULE = ('kind', 'faction', 'untilGameS')  # one adviser rule; `untilGameS` null / absent = the whole match
RULE_KINDS = ('forbidDeclaration',)
MAX_RULES = 4  # rules per faction (the same number as rules/roleplay.py MAX_RULES)
SLOT_OF_OP = {'set': 'goal', 'clear': 'goal', 'rules': 'rules', 'request': 'request'}

# ---- v3 requests
# One-shot kinds. `probe` has an owner in the hook itself (it executes nothing and settles at once): a live check of the
# whole request path that no provider is offered. proposeTrade / allocateBallot execute through another rule's owner
# (docs/AUTONOMOUS-DIPLOMACY.md section 2 D; allocateBallot: rules/ballotreq.py); until that owner reports itself (helpers['request_executors'],
# rules/goals.py) the hook rejects them `unsupported` at admission.
REQUEST_KINDS = ('proposeTrade', 'allocateBallot', 'probe')
ACTION = ('kind', 'to', 'style', 'give', 'ask', 'treaties', 'quoteId', 'maxAttempts',
          'council', 'resolution', 'choice', 'votes', 'maxInfluence')  # every key any kind may carry
# The exact shape of an action by kind, one source for the publisher (goalfeed) and the sidecar's tests: key -> (type, minimum
# or None). `allocateBallot` (rules/ballotreq.py): the council that closes (rows `cnf` n: 1 = the first), the resolution kind
# on its agenda, the choice (a faction kind or yes / no), the FINAL votes on it, the most the whole ballot may cost. `probe`
# and proposeTrade have none here: its shape belongs to its executor (rules/trade.py) and is checked there.
ACTION_SHAPE = {
    'allocateBallot': {'council': (int, 1), 'resolution': (str, None), 'choice': (str, None), 'votes': (int, 0),
                       'maxInfluence': (int, 0)},
}


def check_action(action):
    """Raise ValueError unless `action` has exactly the keys and types its kind's ACTION_SHAPE names (kinds without a shape
    pass: their owner judges them). Booleans are never integers here."""
    shape = ACTION_SHAPE.get(action.get('kind'))
    if shape is None:
        return
    if set(action) - {'kind'} != set(shape):
        raise ValueError(f"a {action['kind']} action carries exactly {sorted(shape)}, got {sorted(set(action) - {'kind'})}")
    for key, (typ, low) in shape.items():
        v = action[key]
        if isinstance(v, bool) or not isinstance(v, typ) or (low is not None and v < low) or (typ is str and not v):
            raise ValueError(f'{action["kind"]}.{key} must be a {typ.__name__}' + (f' >= {low}' if low is not None else ', not empty')
                             + f', got {v!r}')


REQUEST_MAX_S = 600  # game s: the furthest an expiry may lie ahead of game time (about 200 real s at 3 game s per real s)
REQUEST_STAGES = ('admitted', 'attempt', 'sent', 'settled', 'refused', 'failed', 'blocked', 'expired', 'unknown', 'effect')
TERMINAL_STAGES = ('settled', 'refused', 'failed', 'blocked', 'expired', 'unknown')  # the request is over (effect may follow)
MAX_QUEUE = 4  # requests the publisher holds per faction behind the one in flight
MAX_FILE_BYTES = 4096  # rules/thresholds.py GOAL_MAX_BYTES: the hook skips a bigger file, so the writer refuses to render one

# ---- what the adviser may be offered in this build: an operation is advertised only when `supported`. `owner` is the game
# code that checks, executes and verifies it; `reason` says why not when it is missing.
CAPABILITIES = {
    'goal.capture': {'supported': True, 'owner': 'rules/goals.py + annex scoring', 'reason': ''},
    'restriction.forbidDeclaration': {
        'supported': True, 'owner': 'rules/roleplay.py (aimod_rpban) at pairs.py war() and the order-war closure, ops.py',
        'reason': ''},
    'restriction.noGifts': {'supported': False, 'owner': None, 'reason': 'no writer is gated: trade.py (new) owns outgoing terms'},
    'restriction.noIntelTransfer': {'supported': False, 'owner': None, 'reason': 'vanilla Trading.regularUpdate and incoming accepts are ungated'},
    'restriction.noAssassination': {'supported': False, 'owner': None, 'reason': 'vanilla Spying operations start without a gate for this'},
    'restriction.economic.prefer': {'supported': False, 'owner': None, 'reason': 'victory.py has no adviser input'},
    'restriction.economic.exclude': {'supported': False, 'owner': None, 'reason': 'finish choice (victory.py) and route spending (choam.py) have no adviser input'},
    'restriction.economic.purchaseBan': {
        'supported': False, 'owner': None,
        'reason': 'buyShares is reached by choam.py _stake_buy and by vanilla checkCHOAMShares (virtual dispatch, no veto)'},
    'preference': {'supported': False, 'owner': None, 'reason': 'no ranking owner reads an adviser preference'},
    'objective': {'supported': False, 'owner': None, 'reason': 'no planner owns deadline objectives yet'},
    'request.proposeTrade': {'supported': False, 'owner': 'rules/tradegoods.py (aimod_treq)', 'reason': 'advertised only when the build\'s gcap row lists the kind (an unrun build has no verdict)'},
    'request.allocateBallot': {'supported': True, 'owner': 'rules/ballotreq.py in the rules/council.py placeVotes wrapper (one exact ballot, before the Votes phase)',
                               'reason': ''},
}
ECON_SCOPES = ('economic.prefer', 'economic.exclude', 'economic.purchaseBan')  # the three meanings of "avoid economic victory"


def supported(name, extra=()):
    """True when capability `name` is supported in this build; `extra` names more (a build that registered executors)."""
    return name in extra or CAPABILITIES.get(name, {}).get('supported', False)


def canonical(obj):
    """The canonical text of a request action: sorted keys, no spaces. The game compares what Std.string gives of the
    parsed object, so a writer that sorts keys (goalfeed does) round-trips to the same fingerprint."""
    import json
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False)
