"""Request menu sources built from game rows (docs/AUTONOMOUS-DIPLOMACY.md section 4). A source gives the sidecar
`items(game_s) -> [MenuItem]`; the provider only ever picks an id, and the executable `action` is built here from facts.

BallotMenu: exact `allocateBallot` entries for the next council's Governor charter ballot (rules/ballotreq.py executes them
inside the faction's own `Politics.placeVotes`). The council opens on the council clock, which pauses the game clock, and the
executor runs once when the Votes phase starts, so the request has to be admitted BEFORE the council opens: the game writes
a `cnest` row with why `soon` once per council when it opens within CN_SOON_S s, and the entries exist only from then until
the opening is too close for an answer to arrive (MIN_LEAD_S). Sources, all rows of the game's council observer
(rules/council.py):

    `cnest` per faction   n (councils held: the next one is n + 1), ch (the charter chosen for it), el / hold (a candidate:
                          eligible, or the sitting governor), nx (days x100 to the opening), g (game s of the row)
    `cnest` of ours       inf (Influence), us (usable votes), rv (what our council objective keeps back)

One entry per candidate faction (a faction vote's choices are the eligible factions; a yes / no charter is not offered):
`votes` = the usable votes above the reserve in steps of 10 (the engine's step), `maxInfluence` = the Influence above the
reserve. Nothing here predicts the vote: the entry says what would be placed, and the game refuses it (`blocked`, why `room`
/ `cost` / `choice`) if the live ballot cannot take it."""
from steer.requests import MenuItem

VOTE_STEP = 10       # rules/thresholds.py CN_VOTE_STEP (Landsraad_VotesStep)
DAY_S = 30           # rules/thresholds.py CN_DAY_S
MIN_LEAD_S = 60.0    # game s before the opening below which no entry is offered (a request needs a poll to be admitted)
ID_BASE = 100        # menu ids: ID_BASE + the candidate's index among the kinds sorted by name (stable while the set is)


class BallotMenu:
    def __init__(self, faction, governor_kinds=('DuneGovernor', 'DuneGovernorConquest')):
        self.f = faction
        self.gov = tuple(governor_kinds)
        self.rows = {}   # faction kind -> its newest `cnest` row

    def observe(self, row):
        if row.get('e') == 'cnest' and isinstance(row.get('f'), str) and isinstance(row.get('g'), (int, float)):
            self.rows[row['f']] = row

    def reset(self):
        self.rows = {}

    def items(self, now):
        me = self.rows.get(self.f)
        if not me or me.get('ch') not in self.gov or not isinstance(me.get('n'), int):
            return []
        if not all(isinstance(me.get(k), (int, float)) for k in ('inf', 'us', 'rv', 'nx')):
            return []
        opens = me['g'] + me['nx'] / 100 * DAY_S    # game s the council opens: the row's own clock
        if me['nx'] <= 0 or opens - now < MIN_LEAD_S:
            return []
        votes = int(max(me['us'] - me['rv'], 0) // VOTE_STEP * VOTE_STEP)
        if votes <= 0:
            return []
        cap = int(max(me['inf'] - me['rv'], 0))
        cands = sorted(k for k, r in self.rows.items() if r.get('el') or r.get('hold'))
        out = []
        for i, kind in enumerate(cands):
            action = {'kind': 'allocateBallot', 'council': me['n'] + 1, 'resolution': me['ch'], 'choice': kind,
                      'votes': votes, 'maxInfluence': cap}
            view = {'what': f'back {kind} for the Governor charter at council {me["n"] + 1}', 'choice': kind,
                    'votes': votes, 'max_influence': cap, 'opens_in_s': round(opens - now), 'self': kind == self.f}
            out.append(MenuItem(ID_BASE + i, 'allocateBallot', action, view, until=opens - MIN_LEAD_S))
        return out
