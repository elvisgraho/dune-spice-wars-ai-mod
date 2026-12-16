"""The goal file contract shared by its writer (tools/goalfeed.py) and the game hook that reads it (rules/goals.py).

docs/AI-REDESIGN.md "Live steering contract": {"updates": [update, ...]}, an update being {v, match?, faction, revision,
observedGameS?, expiresGameS?, op, goal?}. Extend a vocabulary here; the hook rejects anything else."""

GAME_PATH = 'ai-mod/work/goals.json'  # as the game opens it: relative to its working directory, the D4X folder
VERSION = 1
UPDATE = ('v', 'match', 'faction', 'revision', 'observedGameS', 'expiresGameS', 'op', 'goal')
GOAL = ('kind', 'targetId', 'priority')
OPS = ('set', 'clear')
KINDS = ('capture',)  # kinds with an executor (docs/strategy/LLM-STEERING.md "Kinds not offered" for what the others need)
PRIORITIES = ('normal', 'high')
