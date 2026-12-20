"""Phase 2 Landsraad voting (`pledgeVote` v4 command + durable pledge lifecycle, rules/goals.py,
rules/councilpledge.py, rules/ballotreq.py, rules/council.py, rules/councilsteer.py) run as emitted bytecode
against realistic Landsraad engine fixtures. AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import json
import unittest

from campaign_probe import Obj, Probe
from goalspec import GAME_PATH as PATH
from rules.goals import command_kinds
from rules.thresholds import GOAL_POLL_T

NOW_MS = 1_765_000_000_000


class Arr(list):
    """An ArrayObj stand-in: Reflect.field(it, 'array') returns the backing list."""

    def get(self, name):
        return self if name == 'array' else None


def typeof(v):
    """Type.typeof ValueType index matching HashLink / test_goals.py."""
    if v is None:
        return 0
    if isinstance(v, bool):
        return 3
    if isinstance(v, (int, float)):
        return 1 if float(v).is_integer() else 2
    return 4 if isinstance(v, dict) else 6


def parse_json(text):
    try:
        return json.loads(text, object_hook=Obj)
    except ValueError:
        return None


def str_cmp(s, v):
    return (s > v) - (s < v) if isinstance(v, str) else 1


def make_faction(kind, ai=True, income=50.0, influence=350.0):
    return Obj(kind=kind, isAI=ai, aiController=Obj() if ai else None, mainBase=Obj(),
               income=income, influence=influence, zones=Obj(array=Arr([])))


def pledge_update(rev, tok, did=1, faction='Harkonnen', base=0, pol=1, exrev=0,
                  council=3, resolution='DuneGovernor', choice=None, votes=40,
                  max_inf=100, action=None, **fields):
    act = {'kind': 'pledgeVote', 'council': council, 'resolution': resolution,
           'choice': {'faction': 'Atreides'} if choice is None else choice,
           'votes': votes, 'maxInfluence': max_inf} if action is None else action
    u = {'v': 4, 'match': tok, 'faction': faction, 'revision': rev, 'baseRevision': base,
         'observedGameS': 100, 'expiresGameS': 400, 'op': 'command',
         'decisionId': did, 'policyRev': pol, 'expectedRev': exrev, 'action': act}
    u.update(fields)
    return {k: v for k, v in u.items() if v is not None}


class BallotEngine:
    """Faithful in-memory simulation of LandsraadManager + CouncilResolution ballot state (docs/REVERSING.md)."""

    def __init__(self, factions, resolutions, council_closed=2, free_map=None, committed=None,
                 refuse_set_votes=False):
        self.factions = factions
        self.resolutions = resolutions
        self.council_closed = council_closed  # get_currentCouncilNumber() (0-based; closing council = +1)
        self.free_map = free_map or {}        # (res_kind, fac_kind) -> free votes
        self.committed = set(committed or ())
        self.refuse_set_votes = refuse_set_votes
        self.details = {}  # (res, fac) -> list[Obj(voteOption=ch, voteCount=n)]
        self.set_calls = []
        self.restore_calls = []

    def seed(self, res, fac, entries):
        self.details[(res, fac)] = [Obj(voteOption=c, voteCount=n) for c, n in entries]

    def get_details(self, res, fac):
        ent = self.details.get((res, fac))
        return None if ent is None else Arr(list(ent))

    def get_votes(self, res, fac):
        return sum(e['voteCount'] for e in self.details.get((res, fac), ()))

    def get_free(self, res, fac):
        return self.free_map.get((res['kind'], fac['kind']), 0)

    def get_spent(self, res, fac):
        return max(0, self.get_votes(res, fac) - self.get_free(res, fac))

    def total_placed(self, fac):
        return sum(self.get_votes(r, fac) for r in self.resolutions)

    def total_spent(self, fac):
        return sum(self.get_spent(r, fac) for r in self.resolutions)

    def spendable(self, fac):
        return int(fac['income'] + fac['influence'])

    def votes_left(self, res, fac):
        free_rem = max(0, self.get_free(res, fac) - self.get_votes(res, fac))
        spend_rem = max(0, self.spendable(fac) - self.total_spent(fac))
        return free_rem + spend_rem

    def placed_influence(self, fac):
        return max(0, self.total_spent(fac) - int(fac['income']))

    def politics_set_votes(self, pol, res, ch, n):
        self.set_calls.append((res['kind'], ch, n))
        fac = pol['owner']
        if self.refuse_set_votes or fac in self.committed:
            return
        need = n - self.get_votes(res, fac)
        if need > self.votes_left(res, fac):
            return
        self.details[(res, fac)] = [Obj(voteOption=ch, voteCount=n)] if n > 0 else []

    def cr_set_votes(self, res, key, det):
        fac = key[1]
        self.restore_calls.append(res['kind'])
        self.details[(res, fac)] = [Obj(voteOption=e['voteOption'], voteCount=e['voteCount']) for e in det]

    def handlers(self, owner, gov_owner=None):
        return {
            'logic.ai.AIModule.get_aiOwner': lambda pol: owner,
            'Game.getGovernorKind': lambda g: 'DuneGovernor',
            '$HResolutions.isCharter': lambda k: k in ('DuneGovernor', 'CouncilSpeaker', 'CouncilEye',
                                                       'WaterSellerUnion', 'LandsraadRepresentative', 'CouncilJudge'),
            '$HResolutions.getVoteTotal': lambda e: e['n'],
            '$HResolutions.isResolutionWinner': lambda r, f: False,
            'logic.state.ResolutionManager.getCharterOwner': lambda rm, k: gov_owner,
            'logic.state.ResolutionManager.getGovernorRemainingTime': lambda rm: 450.0 if gov_owner else None,
            'logic.state.LandsraadManager.get_currentCouncilNumber': lambda lm: self.council_closed,
            'logic.state.LandsraadManager.getFactionSpendableVotes': lambda lm, f, c: self.spendable(f),
            'logic.state.LandsraadManager.getFactionTotalPlacedVotes': lambda lm, f: self.total_placed(f),
            'logic.state.LandsraadManager.getFactionVotesLeft': lambda lm, r, f, c: self.votes_left(r, f),
            'logic.state.LandsraadManager.getFactionPlacedInfluence': lambda lm, f, c: self.placed_influence(f),
            'logic.state.LandsraadManager.hasCommited': lambda lm, f: f in self.committed,
            'logic.state.LandsraadManager.hasAction': lambda lm, f: True,
            'logic.state.LandsraadManager.getLastCouncilResolutions': lambda lm: Arr(self.resolutions),
            'logic.state.CouncilResolution.getPlayerVotes': lambda r, f: self.get_votes(r, f),
            'logic.state.CouncilResolution.getFreeVotes': lambda r, f: self.get_free(r, f),
            'logic.state.CouncilResolution.getSpentPlayerVotes': lambda r, f: self.get_spent(r, f),
            'logic.state.CouncilResolution.getPlayerVoteDetails': lambda r, f: self.get_details(r, f),
            'logic.state.CouncilResolution.setVotes': self.cr_set_votes,
            'logic.ai.Politics.setVotes': self.politics_set_votes,
            'haxe.ds.BalancedTree.get': lambda m, k: Arr([]),
            'ent.Faction.get_mainBase': lambda f: f['mainBase'],
            'ent.Faction.getResource': lambda f, i: f['influence'],
            'ent.Faction.getCachedResNetProd': lambda f, i: f['income'],
            'ent.Faction.getMaxResStock': lambda f, k: 650.0,
            'ent.Faction.hasAccessToLandsraad': lambda f: True,
            'ent.Zone.getSpecialHegemonyProduction': lambda z: z['sp'],
            '$Type.typeof': typeof,
            '$String.__add__': lambda a, b: a + b,
            'String.__compare': str_cmp,
        }


class VotingPledgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()
        cls.game = cls.p.frames['build_goals']['cx'].global_of('$Game')

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def setUp(self):
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs.clear()
        p.wars = set()
        self.files, self.mtime = {}, 1_765_000_000
        self.hark = make_faction('Harkonnen', ai=True, income=50.0, influence=350.0)
        self.atr = make_faction('Atreides', ai=True, income=50.0, influence=300.0)
        self.frem = make_faction('Fremen', ai=True, income=0.0, influence=200.0)
        self.human = make_faction('Corrino', ai=False, income=50.0, influence=200.0)
        self.council_closed = 2  # next council is 3
        self.lm = Obj(data=Obj(resolutionProposals=Obj(array=Arr([]))))
        self.state = Obj(time=100.0, villages=[], resolutions=Obj(), landsraad=self.lm,
                         factions=Obj(array=Arr([self.hark, self.atr, self.frem, self.human])))
        self._install_goal_handlers()

    def _install_goal_handlers(self):
        p = self.p
        fid = {name: f for f, name in p.names.items()}
        natives = {
            'sys.$FileSystem.exists': lambda path: path in self.files,
            'sys.$FileSystem.stat': lambda path: Obj(size=len(self.files[path][0].encode()),
                                                     mtime=Obj(ms=self.files[path][1] * 1000.0)),
            'sys.io.$File.getContent': lambda path: self.files[path][0],
            'haxe.format.$JsonParser.__constructor__': lambda parser, text: parser.update(text=text),
            'haxe.format.JsonParser.doParse': lambda parser: parse_json(parser['text']),
            'hl.types.ArrayDyn.get_length': len,
            'hl.types.ArrayDyn.getDyn': lambda arr, i: arr[i],
            '$Type.typeof': typeof,
            '$Reflect.fields': lambda o: list(o) if isinstance(o, dict) else [],
            '$Std.string': lambda v: json.dumps(v, sort_keys=True) if isinstance(v, dict) else str(v),
            '$String.__add__': lambda a, b: a + b,
            'String.__compare': str_cmp,
            '$Date.now': lambda: Obj(ms=float(NOW_MS)),
            'Date.getTime': lambda d: d['ms'],
            '$Const.get_appTime': lambda: 12.5,
            'logic.state.LandsraadManager.get_currentCouncilNumber': lambda lm: self.council_closed,
        }
        p.handlers = {fid[n]: fn for n, fn in natives.items() if n in fid}

    def write(self, *updates):
        self.mtime += 1
        self.files[PATH] = (json.dumps({'updates': list(updates)}), self.mtime)

    def tick(self, t=None):
        p = self.p.setup('build_goals')
        self._install_goal_handlers()
        if t is not None:
            self.state['time'] = t
        p.regs.update({0: Obj(), 1: 1.0})
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        self.assertEqual(p.run(0, {'end'}, limit=200000), 'end')

    def poll(self, dt=GOAL_POLL_T):
        self.tick(self.state['time'] + dt)

    def session(self):
        self.tick(100.0)
        return self.events('gsess')[0]['tok']

    def events(self, kind):
        return [r for r in self.p.logs if r.get('e') == kind]

    def gcmds(self):
        return [r for r in self.p.logs if r.get('e') == 'gcmd']

    def acks(self):
        return [r for r in self.p.logs if r.get('e') == 'gack']

    def traps(self):
        return self.events('trap')

    def run_vote(self, eng, fac, obj='none', reserve=0.0, again=False, lead=None, gov_owner=None):
        p = self.p
        frame = p.frames['build_council_vote']
        self.lm['data']['resolutionProposals'] = Obj(array=Arr(eng.resolutions))
        self.state['factions'] = Obj(array=Arr(eng.factions))
        p.setup('build_council_vote')
        by_name = eng.handlers(fac, gov_owner=gov_owner)
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers.update({fid: (lambda f, v: 100.0) for fid, v in p.built.items() if v[0].endswith('build_fpow')})
        p.handlers[frame['tid']] = lambda *a: None
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        if obj is not None:
            p.maps[p.map_ids['cnobj']][fac] = obj
        if reserve:
            p.maps[p.map_ids['cnres']][fac] = reserve
        if lead is not None:
            p.maps[p.map_ids['bkl']][self.state] = lead
        if again:
            p.maps[p.map_ids['cnvt']][fac] = float(eng.council_closed)
        else:
            p.maps[p.map_ids['cnvt']].pop(fac, None)
        p.regs.update({0: Obj(owner=fac)})
        self.assertEqual(p.run(0, {'ret'}, limit=200000), 'ret')
        self.assertEqual(self.traps(), [])

    def run_commit(self, eng, fac):
        p = self.p
        frame = p.frames['build_council_commit']
        self.state['factions'] = Obj(array=Arr(eng.factions))
        p.setup('build_council_commit')
        by_name = eng.handlers(fac)
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        seen = []
        p.handlers[frame['tid']] = lambda lm, f, ph: seen.append(ph) or 1
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        for f in eng.factions:
            if f['isAI']:
                p.maps[p.map_ids['cnvt']][f] = float(eng.council_closed)
        p.regs.update({0: self.lm, 1: fac, 2: 'Votes'})
        self.assertEqual(p.run(0, {'ret'}, limit=200000), 'ret')
        self.assertEqual(self.traps(), [])
        return seen

    def run_close(self, eng, gov_owner=None):
        p = self.p
        frame = p.frames['build_council_close']
        self.state['factions'] = Obj(array=Arr(eng.factions))
        p.setup('build_council_close')
        by_name = eng.handlers(eng.factions[0], gov_owner=gov_owner)
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[frame['tid']] = lambda lm: None
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        p.regs.update({0: self.lm})
        self.assertEqual(p.run(0, {'ret'}, limit=200000), 'ret')
        self.assertEqual(self.traps(), [])

    # ---- 1. Admission
    def test_admission_gcap_and_valid_choices_release_slot_immediately(self):
        self.assertEqual(command_kinds({'cmd_pledgeVote': 10}), ('pledgeVote',))
        self.assertEqual(command_kinds({'command_executors': ('pledgeVote',)}), ())
        tok = self.session()
        caps = self.events('gcap')
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0]['cmd'] & 1, 1)  # pledgeVote = bit 0
        # Valid faction, support true/false, and abstain on consecutive councils: slot releases immediately each time
        cases = [
            (1, 0, 10, 3, 'DuneGovernor', {'faction': 'Atreides'}, 40, 100),
            (2, 1, 11, 4, 'LossOfRights', {'support': True}, 20, 50),
            (3, 2, 12, 5, 'DuneGovernor', {'support': False}, 30, 80),
            (4, 3, 13, 6, 'ArchitecturalSurveys', {'abstain': True}, 0, 100),
        ]
        for rev, base, did, cn, res, ch, vo, cap in cases:
            self.write(pledge_update(rev, tok, did=did, base=base, council=cn, resolution=res,
                                     choice=ch, votes=vo, max_inf=cap))
            self.poll()
        self.assertEqual([(a['rev'], a['op'], a['kind'], a['status']) for a in self.acks()],
                         [(1, 'command', 'pledgeVote', 'accepted'), (2, 'command', 'pledgeVote', 'accepted'),
                          (3, 'command', 'pledgeVote', 'accepted'), (4, 'command', 'pledgeVote', 'accepted')])
        self.assertEqual([(g['did'], g['cn'], g['ch'], g['want'], g['stage']) for g in self.gcmds()],
                         [(10, 3, 'Atreides', 40, 'recorded'), (11, 4, 'yes', 20, 'recorded'),
                          (12, 5, 'no', 30, 'recorded'), (13, 6, 'abstain', 0, 'recorded')])
        self.assertEqual(self.traps(), [])

    def test_admission_idempotent_duplicate_and_conflict_rejection(self):
        tok = self.session()
        self.write(pledge_update(1, tok, did=7, base=0, council=3, votes=40, max_inf=100))
        self.poll()
        # Same decisionId with identical terms: idempotent duplicate returning recorded status, no second gcmd
        self.write(pledge_update(2, tok, did=7, base=1, council=3, votes=40, max_inf=100))
        self.poll()
        # Same decisionId with DIFFERENT terms: rejected conflict
        self.write(pledge_update(3, tok, did=7, base=1, council=3, votes=60, max_inf=100))
        self.poll()
        # Different decisionId on SAME (faction, council): rejected conflict naming existing edid=7
        self.write(pledge_update(4, tok, did=8, base=1, council=3, choice={'faction': 'Fremen'}, votes=20, max_inf=100))
        self.poll()
        self.assertEqual([(a['rev'], a['status'], a['why']) for a in self.acks()],
                         [(1, 'accepted', None), (2, 'duplicate', 'recorded'),
                          (3, 'rejected', 'conflict'), (4, 'rejected', 'conflict')])
        self.assertEqual([(g['did'], g['stage'], g['why'], g['edid']) for g in self.gcmds()],
                         [(7, 'recorded', 'ok', 0), (7, 'rejected', 'conflict', 7), (8, 'rejected', 'conflict', 7)])
        # Original pledge still intact in cnplg
        self.assertEqual(self.p.maps[self.p.map_ids['cnplg']][self.hark]['3']['did'], 7)
        self.assertEqual(self.p.maps[self.p.map_ids['cnplg']][self.hark]['3']['vo'], 40)

    def test_admission_late_and_malformed_rejections_and_durability_past_expiry(self):
        tok = self.session()
        bad = [
            ('late', dict(council=2)),                            # already closed (council_closed == 2)
            ('votes', dict(votes=15)),                            # non-multiple of 10
            ('votes', dict(votes=0)),                             # 0 without abstain
            ('votes', dict(choice={'abstain': True}, votes=10)),  # abstain with non-zero votes
            ('choice', dict(choice={'abstain': False}, votes=0)), # abstain: false
            ('choice', dict(choice={'faction': 'Atreides', 'support': True})),  # ambiguous multi-key
            ('choice', dict(choice={})),                          # empty choice
            ('resolution', dict(resolution='')),                  # empty resolution
            ('cap', dict(max_inf=-10)),                           # negative cap
            ('decision', dict(did=0)),                            # non-positive decisionId
            ('version', dict(v=3)),                               # wrong version for op command
        ]
        rev = 0
        for want, kw in bad:
            rev += 1
            with self.subTest(want=want, kw=kw):
                self.p.logs.clear()
                self.write(pledge_update(rev, tok, base=0, **{'did': 100 + rev, **kw}))
                self.poll()
                self.assertEqual([(a['status'], a['why']) for a in self.acks()], [('rejected', want)])
                self.assertEqual(self.traps(), [])
        # Late when council == cur + 1 and CN_VOTED already marked for current council
        self.p.maps[self.p.map_ids['cnvt']][self.hark] = float(self.council_closed)
        self.p.logs.clear()
        self.write(pledge_update(rev + 1, tok, did=200, base=0, council=3))
        self.poll()
        self.assertEqual([(a['status'], a['why']) for a in self.acks()], [('rejected', 'late')])
        self.p.maps[self.p.map_ids['cnvt']].pop(self.hark, None)
        # Durable pledge survives past expiresGameS and provider outage (missing goals.json)
        self.p.logs.clear()
        self.write(pledge_update(rev + 2, tok, did=201, base=0, council=3, expiresGameS=250))
        self.poll()
        self.assertEqual(self.acks()[0]['status'], 'accepted')
        self.files.clear()  # provider offline / file removed
        self.tick(9999.0)   # well past expiresGameS=250
        self.assertIn('3', self.p.maps[self.p.map_ids['cnplg']][self.hark])

    # ---- 2. First claim, reclaim, snapshot-restore, and v3 conflict
    def test_claim_reclaims_discretionary_votes_and_enforces_max_influence(self):
        tok = self.session()
        # Harkonnen has 50 income + 350 Influence = 400 usable; vanilla already spent 250 + 140 = 390 on other resolutions
        self.write(pledge_update(1, tok, did=21, base=0, council=3, resolution='DuneGovernor',
                                 choice={'faction': 'Atreides'}, votes=40, max_inf=100))
        self.poll()
        self.p.logs.clear()
        gov = Obj(kind='DuneGovernor', possibleChoices=Obj(array=Arr([(0, self.atr), (1, False)])), votes=Obj(map=Obj()))
        res_a = Obj(kind='WaterRegulation', possibleChoices=Obj(array=Arr([(1, True), (1, False)])), votes=Obj(map=Obj()))
        res_b = Obj(kind='ArchitecturalSurveys', possibleChoices=Obj(array=Arr([(0, self.atr), (0, self.frem)])), votes=Obj(map=Obj()))
        eng = BallotEngine([self.hark, self.atr, self.frem], [res_a, res_b, gov], council_closed=2)
        eng.seed(res_a, self.hark, [((1, True), 250)])
        eng.seed(res_b, self.hark, [((0, self.frem), 140)])
        self.run_vote(eng, self.hark, obj='none')
        self.assertEqual(eng.get_votes(gov, self.hark), 40)
        self.assertEqual(eng.get_details(gov, self.hark)[0]['voteOption'], (0, self.atr))
        self.assertLessEqual(eng.placed_influence(self.hark), 100)
        placed = [g for g in self.gcmds() if g['stage'] == 'placed']
        self.assertEqual(len(placed), 1)
        self.assertEqual((placed[0]['did'], placed[0]['v'], placed[0]['ch']), (21, 40, 'Atreides'))
        self.assertLessEqual(placed[0]['inf'], 100)

    def test_claim_impossible_cap_restores_full_snapshot_and_continues_local_play(self):
        tok = self.session()
        # Fremen has 0 income, 200 Influence -> 40 votes costs 40 Influence, which exceeds maxInfluence=20
        self.write(pledge_update(1, tok, did=22, faction='Fremen', base=0, council=3, resolution='DuneGovernor',
                                 choice={'faction': 'Atreides'}, votes=40, max_inf=20))
        self.poll()
        self.p.logs.clear()
        gov = Obj(kind='DuneGovernor', possibleChoices=Obj(array=Arr([(0, self.atr), (1, False)])), votes=Obj(map=Obj()))
        other = Obj(kind='WaterRegulation', possibleChoices=Obj(array=Arr([(1, True), (1, False)])), votes=Obj(map=Obj()))
        eng = BallotEngine([self.frem, self.atr, self.hark], [other, gov], council_closed=2)
        eng.seed(other, self.frem, [((1, True), 120)])
        eng.seed(gov, self.frem, [((1, False), 50)])
        self.run_vote(eng, self.frem, obj='none')
        failed = [g for g in self.gcmds() if g['stage'] == 'failed']
        self.assertEqual(len(failed), 1)
        self.assertEqual((failed[0]['did'], failed[0]['why']), (22, 'cost'))
        self.assertIn('WaterRegulation', eng.restore_calls)
        self.assertIn('DuneGovernor', eng.restore_calls)
        self.assertNotIn('3', self.p.maps[self.p.map_ids['cnplg']][self.frem])

    def test_claim_absent_and_missing_candidate_never_substitute_no(self):
        tok = self.session()
        # Missing faction candidate (only Harkonnen + No on Governor; pledged Atreides) -> choice_unavailable, NOT No!
        self.write(pledge_update(1, tok, did=23, base=0, council=3, resolution='DuneGovernor',
                                 choice={'faction': 'Atreides'}, votes=40, max_inf=100))
        self.poll()
        self.p.logs.clear()
        gov = Obj(kind='DuneGovernor', possibleChoices=Obj(array=Arr([(0, self.hark), (1, False)])), votes=Obj(map=Obj()))
        eng = BallotEngine([self.hark, self.atr], [gov], council_closed=2)
        self.run_vote(eng, self.hark, obj='none')
        self.assertEqual([(g['did'], g['stage'], g['why']) for g in self.gcmds()], [(23, 'inapplicable', 'choice_unavailable')])
        self.assertEqual(eng.get_votes(gov, self.hark), 0)
        # Absent proposal on the next council (rerolled away) -> inapplicable why=absent and claim released
        self.council_closed = 3
        self.p.logs.clear()
        self.write(pledge_update(2, tok, did=24, base=1, council=4, resolution='DuneGovernor',
                                 choice={'support': False}, votes=40, max_inf=100))
        self.poll()
        self.assertEqual([(a['status'], a['why']) for a in self.acks()], [('accepted', None)])
        self.p.logs.clear()
        other = Obj(kind='WaterRegulation', possibleChoices=Obj(array=Arr([(1, True), (1, False)])), votes=Obj(map=Obj()))
        eng2 = BallotEngine([self.hark, self.atr], [other], council_closed=3)
        self.run_vote(eng2, self.hark, obj='none')
        self.assertEqual([(g['did'], g['stage'], g['why']) for g in self.gcmds()], [(24, 'inapplicable', 'absent')])
        self.assertNotIn('4', self.p.maps[self.p.map_ids['cnplg']][self.hark])

    def test_claim_v3_allocate_ballot_rejected_with_conflict_when_pledge_active(self):
        tok = self.session()
        self.write(pledge_update(1, tok, did=25, base=0, council=3, resolution='DuneGovernor',
                                 choice={'faction': 'Atreides'}, votes=40, max_inf=100))
        self.poll()
        self.p.logs.clear()
        # Inject an admitted v3 allocateBallot request for the same (faction, council)
        v3_act = Obj(kind='allocateBallot', council=3, resolution='DuneGovernor', choice='Harkonnen', votes=60, maxInfluence=100)
        self.p.maps[self.p.map_ids['goalrq']][self.hark] = Obj(rid=1, rv=1, ph='admitted', rk=1, busy=1, rx=900.0, act=v3_act)
        gov = Obj(kind='DuneGovernor', possibleChoices=Obj(array=Arr([(0, self.atr), (0, self.hark)])), votes=Obj(map=Obj()))
        eng = BallotEngine([self.hark, self.atr], [gov], council_closed=2)
        self.run_vote(eng, self.hark, obj='none')
        greqs = [(r['st'], r['why']) for r in self.events('greq')]
        self.assertEqual(greqs, [('attempt', 'ok'), ('blocked', 'conflict')])
        self.assertEqual(eng.get_votes(gov, self.hark), 40)
        self.assertEqual(eng.get_details(gov, self.hark)[0]['voteOption'], (0, self.atr))

    # ---- 3. Protection across passes
    def test_protect_survives_losing_forecast_cuts_trims_lead_and_second_pass(self):
        tok = self.session()
        self.write(pledge_update(1, tok, did=31, base=0, council=3, resolution='DuneGovernor',
                                 choice={'faction': 'Atreides'}, votes=40, max_inf=80))
        self.poll()
        self.p.logs.clear()
        # Rival already committed 500 votes on No -> guaranteed losing forecast, high CN_RESERVE=320, plus ArchSurveys
        gov = Obj(kind='DuneGovernor', possibleChoices=Obj(array=Arr([(0, self.atr), (1, False)])), votes=Obj(map=Obj()))
        arch = Obj(kind='ArchitecturalSurveys', possibleChoices=Obj(array=Arr([(0, self.atr), (0, self.frem), (0, self.hark)])),
                   votes=Obj(map=Obj()))
        eng = BallotEngine([self.hark, self.atr, self.frem], [gov, arch], council_closed=2,
                           committed={self.atr, self.frem})
        eng.seed(gov, self.frem, [((1, False), 500)])
        eng.seed(gov, self.hark, [((1, False), 180)])
        eng.seed(arch, self.hark, [((0, self.atr), 120)])
        # Pass 1 with deny objective + huge reserve -> must keep exact 40 on Atreides and cap total Inf <= 80
        self.run_vote(eng, self.hark, obj='deny', reserve=320.0, again=False, lead=self.atr)
        self.assertEqual(eng.get_votes(gov, self.hark), 40)
        self.assertEqual(eng.get_details(gov, self.hark)[0]['voteOption'], (0, self.atr))
        self.assertLessEqual(eng.placed_influence(self.hark), 80)
        # Pass 2 (again=True) with obj='none' (triggers cut, topup, lost, lead, reserve trim)
        self.run_vote(eng, self.hark, obj='none', reserve=320.0, again=True, lead=self.atr)
        self.assertEqual(eng.get_votes(gov, self.hark), 40)
        self.assertEqual(eng.get_details(gov, self.hark)[0]['voteOption'], (0, self.atr))
        self.assertLessEqual(eng.placed_influence(self.hark), 80)

    def test_protect_abstain_keeps_target_at_zero_across_passes(self):
        tok = self.session()
        self.write(pledge_update(1, tok, did=32, base=0, council=3, resolution='ArchitecturalSurveys',
                                 choice={'abstain': True}, votes=0, max_inf=100))
        self.poll()
        self.p.logs.clear()
        arch = Obj(kind='ArchitecturalSurveys', possibleChoices=Obj(array=Arr([(0, self.atr), (0, self.frem), (0, self.hark)])),
                   votes=Obj(map=Obj()))
        eng = BallotEngine([self.hark, self.atr, self.frem], [arch], council_closed=2, committed={self.atr, self.frem})
        eng.seed(arch, self.hark, [((0, self.atr), 90)])
        self.run_vote(eng, self.hark, obj='none', again=False, lead=self.atr)
        self.assertEqual(eng.get_votes(arch, self.hark), 0)
        self.run_vote(eng, self.hark, obj='none', again=True, lead=self.atr)
        self.assertEqual(eng.get_votes(arch, self.hark), 0)
        self.assertEqual([g['stage'] for g in self.gcmds()], ['placed'])

    # ---- 4. Commit and close verification
    def test_close_verified_even_when_motion_lost_and_duplicate_returns_verified(self):
        tok = self.session()
        self.write(pledge_update(1, tok, did=41, base=0, council=3, resolution='DuneGovernor',
                                 choice={'faction': 'Atreides'}, votes=40, max_inf=100))
        self.poll()
        self.p.logs.clear()
        gov = Obj(kind='DuneGovernor', possibleChoices=Obj(array=Arr([(0, self.atr), (1, False)])),
                  compiledVotes=Obj(array=Arr([Obj(choice=(1, False), n=300), Obj(choice=(0, self.atr), n=40)])),
                  votes=Obj(map=Obj()))
        eng = BallotEngine([self.hark, self.atr], [gov], council_closed=2)
        self.run_vote(eng, self.hark, obj='none')
        self.run_commit(eng, self.hark)
        self.run_close(eng)
        stages = [(g['stage'], g['why'], g['v'], g['won']) for g in self.gcmds()]
        self.assertEqual(stages, [('placed', 'ok', 40, -1), ('committed', 'ok', 40, -1), ('verified', 'ok', 40, 0)])
        self.assertNotIn('3', self.p.maps[self.p.map_ids['cnplg']][self.hark])
        # Duplicate retry AFTER close returns verified cleanly (not late!)
        self.p.logs.clear()
        self.council_closed = 3
        self.write(pledge_update(2, tok, did=41, base=1, council=3, resolution='DuneGovernor',
                                 choice={'faction': 'Atreides'}, votes=40, max_inf=100))
        self.poll()
        self.assertEqual([(a['status'], a['why']) for a in self.acks()], [('duplicate', 'verified')])

    def test_close_rejects_wrong_side_extra_votes_resized_and_verifies_abstain(self):
        cases = [
            ('wrong_side', {'faction': 'Atreides'}, 40, [((1, False), 40)], 'failed', 'wrong_side', 0),
            ('extra_votes', {'faction': 'Atreides'}, 40, [((0, self.atr), 40), ((1, False), 10)], 'failed', 'extra_votes', 40),
            ('resized', {'faction': 'Atreides'}, 40, [((0, self.atr), 20)], 'failed', 'resized', 20),
            ('abstain_ok', {'abstain': True}, 0, [], 'verified', 'ok', 0),
            ('abstain_bad', {'abstain': True}, 0, [((1, False), 10)], 'failed', 'extra_votes', 10),
        ]
        for label, ch, vo, final_entries, want_stage, want_why, want_v in cases:
            with self.subTest(case=label):
                self.setUp()
                tok = self.session()
                self.write(pledge_update(1, tok, did=50, base=0, council=3, resolution='DuneGovernor',
                                         choice=ch, votes=vo, max_inf=100))
                self.poll()
                self.p.logs.clear()
                gov = Obj(kind='DuneGovernor', possibleChoices=Obj(array=Arr([(0, self.atr), (1, False)])),
                          compiledVotes=Obj(array=Arr([Obj(choice=(0, self.atr), n=200)])),
                          votes=Obj(map=Obj()))
                eng = BallotEngine([self.hark, self.atr], [gov], council_closed=2)
                eng.seed(gov, self.hark, final_entries)
                self.run_close(eng)
                self.assertEqual([(g['stage'], g['why'], g['v']) for g in self.gcmds()],
                                 [(want_stage, want_why, want_v)])
                self.assertNotIn('3', self.p.maps[self.p.map_ids['cnplg']][self.hark])


if __name__ == '__main__':
    unittest.main()
