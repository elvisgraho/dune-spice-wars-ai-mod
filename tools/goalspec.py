"""The goal file contract shared by its writer (tools/goalfeed.py) and the game hook that reads it (rules/goals.py).

Live steering contract: {"updates": [update, ...]}, an update being {v, match?, faction, revision,
observedGameS?, expiresGameS?, op, goal?, rules?, baseRevision?}. Extend a vocabulary here; the hook rejects anything else.

Version 2 adds op `rules`: `rules` is the faction's COMPLETE adviser list (each element {kind, faction, untilGameS?}),
`baseRevision` the last rules revision the writer saw accepted (0 = none yet). A v1 update (set / clear) is still
accepted: the hook takes v in ACCEPTED_VERSIONS, and only a `rules` update must be v 2.

Slots: the file keeps the newest update per (faction, slot), slot = 'rules' for op rules, 'goal' for set / clear, so
publishing one never drops the other. Revisions are ONE counter per faction shared by both slots (strictly increasing
across them, so a `gack` row's (f, rev) names one update); the game keeps the last accepted revision per faction and
slot and judges stale per slot."""

GAME_PATH = 'ai-mod/work/goals.json'  # as the game opens it: relative to its working directory, the D4X folder
VERSION = 2
ACCEPTED_VERSIONS = (1, 2)  # v1 capture updates stay valid; op `rules` needs RULES_VERSION
RULES_VERSION = 2
UPDATE = ('v', 'match', 'faction', 'revision', 'observedGameS', 'expiresGameS', 'op', 'goal', 'rules', 'baseRevision')
GOAL = ('kind', 'targetId', 'priority')
OPS = ('set', 'clear', 'rules')
KINDS = ('capture',)  # kinds with an executor
PRIORITIES = ('normal', 'high')
RULE = ('kind', 'faction', 'untilGameS')  # one adviser rule; `untilGameS` null / absent = the whole match
RULE_KINDS = ('forbidDeclaration',)
MAX_RULES = 4  # rules per faction (the same number as rules/roleplay.py MAX_RULES)
SLOT_OF_OP = {'set': 'goal', 'clear': 'goal', 'rules': 'rules'}
