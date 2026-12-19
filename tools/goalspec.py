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
COMMAND_VERSION = 4
ACCEPTED_VERSIONS = (1, 2, 3, 4)  # v1 capture updates stay valid; rules v2, request v3, command v4
RULES_VERSION = 2
UPDATE = ('v', 'match', 'faction', 'revision', 'observedGameS', 'expiresGameS', 'op', 'goal', 'rules', 'baseRevision',
          'requestId', 'action', 'decisionId', 'policyRev', 'expectedRev')
GOAL = ('kind', 'targetId', 'priority')
OPS = ('set', 'clear', 'rules', 'request', 'command')
VERSION_OF_OP = {'set': VERSION, 'clear': VERSION, 'rules': RULES_VERSION, 'request': REQUEST_VERSION,
                 'command': COMMAND_VERSION}
KINDS = ('capture',)  # kinds with an executor
PRIORITIES = ('normal', 'high')
RULE = ('kind', 'faction', 'untilGameS')  # one adviser rule; `untilGameS` null / absent = the whole match
RULE_KINDS = ('forbidDeclaration',)
MAX_RULES = 4  # rules per faction (the same number as rules/roleplay.py MAX_RULES)
SLOT_OF_OP = {'set': 'goal', 'clear': 'goal', 'rules': 'rules', 'request': 'request', 'command': 'command'}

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


# ---- v4 commands
# Delegated command kinds advertised in `gcap.cmd` (integer bitmask) only when the game build installs their executor.
COMMAND_KINDS = ('pledgeVote', 'quoteTrade', 'commitTrade', 'seekTruce', 'keepPeace', 'reviseDecision')
COMMAND_CAP_BITS = {
    'pledgeVote': 1,
    'quoteTrade': 2,
    'commitTrade': 4,
    'seekTruce': 8,
    'keepPeace': 16,
    'reviseDecision': 32,
}
TRADE_DIRECTIONS = ('send', 'receive')
COMMAND_STAGES = ('admitted', 'recorded', 'placed', 'committed', 'verified', 'attempt', 'sent', 'settled',
                  'refused', 'failed', 'blocked', 'expired', 'unknown', 'inapplicable', 'cancelled', 'unverifiable',
                  'effect')
COMMAND_TERMINAL_STAGES = ('verified', 'settled', 'refused', 'failed', 'blocked', 'expired', 'unknown',
                           'inapplicable', 'cancelled', 'unverifiable')
VOTE_STEP = 10


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_finite_num(v):
    import math
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _check_nonempty_str(label, v):
    if not isinstance(v, str) or not v:
        raise ValueError(f'{label} must be a non-empty str, got {v!r}')


def _check_int_min(label, v, low=0):
    if not _is_int(v) or v < low:
        raise ValueError(f'{label} must be an int >= {low}, got {v!r}')


def _check_pos_num(label, v):
    if not _is_finite_num(v) or v <= 0:
        raise ValueError(f'{label} must be a finite number > 0, got {v!r}')


def _check_trade_legs(label, legs):
    if not isinstance(legs, (list, tuple)):
        raise ValueError(f'{label} must be a list of {{"res", "qty"}}, got {legs!r}')
    for i, item in enumerate(legs):
        if not isinstance(item, dict) or set(item) != {'res', 'qty'}:
            raise ValueError(f'{label}[{i}] must have exact keys res and qty, got {item!r}')
        _check_nonempty_str(f'{label}[{i}].res', item['res'])
        _check_int_min(f'{label}[{i}].qty', item['qty'], 1)


def _check_treaties(label, treaties):
    if not isinstance(treaties, (list, tuple)):
        raise ValueError(f'{label} must be a list of non-empty strings, got {treaties!r}')
    for i, t in enumerate(treaties):
        _check_nonempty_str(f'{label}[{i}]', t)


def check_command_action(action, *, _allow_revise=True):
    """Raise ValueError unless `action` is a valid v4 command action (LLM-STEERING.md §§2-4)."""
    if not isinstance(action, dict):
        raise ValueError(f'command action must be a dict, got {action!r}')
    kind = action.get('kind')
    if kind not in COMMAND_KINDS:
        raise ValueError(f'command action kind must be one of {COMMAND_KINDS}, got {kind!r}')
    keys = set(action) - {'kind'}

    if kind == 'pledgeVote':
        req = {'council', 'resolution', 'choice', 'votes', 'maxInfluence'}
        if keys != req:
            raise ValueError(f'pledgeVote carries exactly {sorted(req)}, got {sorted(keys)}')
        _check_int_min('pledgeVote.council', action['council'], 1)
        _check_nonempty_str('pledgeVote.resolution', action['resolution'])
        _check_int_min('pledgeVote.votes', action['votes'], 0)
        _check_int_min('pledgeVote.maxInfluence', action['maxInfluence'], 0)
        choice = action['choice']
        if not isinstance(choice, dict) or len(choice) != 1:
            raise ValueError(f'pledgeVote.choice must be a single-key dict, got {choice!r}')
        votes = action['votes']
        ckey, cval = next(iter(choice.items()))
        if ckey == 'faction':
            _check_nonempty_str('pledgeVote.choice.faction', cval)
            if votes <= 0 or votes % VOTE_STEP != 0:
                raise ValueError(f'pledgeVote faction choice requires votes > 0 and multiple of {VOTE_STEP}, got {votes!r}')
        elif ckey == 'support':
            if not isinstance(cval, bool):
                raise ValueError(f'pledgeVote.choice.support must be bool, got {cval!r}')
            if votes <= 0 or votes % VOTE_STEP != 0:
                raise ValueError(f'pledgeVote support choice requires votes > 0 and multiple of {VOTE_STEP}, got {votes!r}')
        elif ckey == 'abstain':
            if cval is not True:
                raise ValueError(f'pledgeVote.choice.abstain must be True, got {cval!r}')
            if votes != 0:
                raise ValueError(f'pledgeVote abstain choice requires votes == 0, got {votes!r}')
        else:
            raise ValueError(f'pledgeVote.choice key must be faction, support, or abstain, got {ckey!r}')
        return

    if kind == 'quoteTrade':
        req, opt = {'peer', 'give', 'ask', 'direction'}, {'style', 'treaties'}
        if not (req <= keys <= (req | opt)):
            raise ValueError(f'quoteTrade requires {sorted(req)} (optional {sorted(opt)}), got {sorted(keys)}')
        _check_nonempty_str('quoteTrade.peer', action['peer'])
        _check_trade_legs('quoteTrade.give', action['give'])
        _check_trade_legs('quoteTrade.ask', action['ask'])
        if not action['give'] and not action['ask']:
            raise ValueError('quoteTrade must include at least one give or ask resource leg')
        if action['direction'] not in TRADE_DIRECTIONS:
            raise ValueError(f'quoteTrade.direction must be one of {TRADE_DIRECTIONS}, got {action["direction"]!r}')
        if 'style' in action and action['style'] != 'Normal':
            raise ValueError(f'quoteTrade.style must be Normal, got {action["style"]!r}')
        if 'treaties' in action:
            _check_treaties('quoteTrade.treaties', action['treaties'])
        return

    if kind == 'commitTrade':
        req, opt = {'quoteId'}, {'peer', 'give', 'ask', 'direction', 'style', 'treaties', 'maxAttempts'}
        if not (req <= keys <= (req | opt)):
            raise ValueError(f'commitTrade requires {sorted(req)} (optional {sorted(opt)}), got {sorted(keys)}')
        _check_nonempty_str('commitTrade.quoteId', action['quoteId'])
        if 'peer' in action:
            _check_nonempty_str('commitTrade.peer', action['peer'])
        if 'give' in action:
            _check_trade_legs('commitTrade.give', action['give'])
        if 'ask' in action:
            _check_trade_legs('commitTrade.ask', action['ask'])
        if 'direction' in action and action['direction'] not in TRADE_DIRECTIONS:
            raise ValueError(f'commitTrade.direction must be one of {TRADE_DIRECTIONS}, got {action["direction"]!r}')
        if 'style' in action and action['style'] != 'Normal':
            raise ValueError(f'commitTrade.style must be Normal, got {action["style"]!r}')
        if 'treaties' in action:
            _check_treaties('commitTrade.treaties', action['treaties'])
        if 'maxAttempts' in action:
            _check_int_min('commitTrade.maxAttempts', action['maxAttempts'], 1)
        return

    if kind == 'seekTruce':
        req, opt = {'peer', 'by', 'keepUntil', 'maxInfluence'}, {'standDown', 'strict'}
        if not (req <= keys <= (req | opt)):
            raise ValueError(f'seekTruce requires {sorted(req)} (optional {sorted(opt)}), got {sorted(keys)}')
        _check_nonempty_str('seekTruce.peer', action['peer'])
        _check_pos_num('seekTruce.by', action['by'])
        _check_pos_num('seekTruce.keepUntil', action['keepUntil'])
        if action['keepUntil'] < action['by']:
            raise ValueError(f'seekTruce.keepUntil ({action["keepUntil"]}) must be >= by ({action["by"]})')
        _check_int_min('seekTruce.maxInfluence', action['maxInfluence'], 0)
        for flag in ('standDown', 'strict'):
            if flag in action and not isinstance(action[flag], bool):
                raise ValueError(f'seekTruce.{flag} must be bool, got {action[flag]!r}')
        return

    if kind == 'keepPeace':
        req, opt = {'peer', 'until'}, {'standDown'}
        if not (req <= keys <= (req | opt)):
            raise ValueError(f'keepPeace requires {sorted(req)} (optional {sorted(opt)}), got {sorted(keys)}')
        _check_nonempty_str('keepPeace.peer', action['peer'])
        _check_pos_num('keepPeace.until', action['until'])
        if 'standDown' in action and not isinstance(action['standDown'], bool):
            raise ValueError(f'keepPeace.standDown must be bool, got {action["standDown"]!r}')
        return

    if kind == 'reviseDecision':
        if not _allow_revise:
            raise ValueError('reviseDecision.replacement cannot nest another reviseDecision')
        req = {'id', 'expectedRevision', 'replacement'}
        if keys != req:
            raise ValueError(f'reviseDecision carries exactly {sorted(req)}, got {sorted(keys)}')
        _check_int_min('reviseDecision.id', action['id'], 1)
        _check_int_min('reviseDecision.expectedRevision', action['expectedRevision'], 0)
        repl = action['replacement']
        if repl is not None:
            check_command_action(repl, _allow_revise=False)
        return


def check_action(action):
    """Raise ValueError unless `action` has exactly the keys and types its kind's ACTION_SHAPE names (kinds without a shape
    pass: their owner judges them). Booleans are never integers here. v4 command kinds validate via check_command_action."""
    if not isinstance(action, dict):
        raise ValueError(f'action must be a dict, got {action!r}')
    if action.get('kind') in COMMAND_KINDS:
        return check_command_action(action)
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
    'request.proposeTrade': {'supported': True, 'owner': 'rules/tradegoods.py (aimod_treq), registered by rules/trade.py build_trade',
                             'reason': ''},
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
