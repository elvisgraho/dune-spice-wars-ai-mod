"""Phase 4 peace commitments (`seekTruce`, `keepPeace`, `reviseDecision` v4 commands + durable pair commitment
lifecycle, rules/peacepledge.py, rules/roleplay.py, rules/pairs.py, rules/peace.py, rules/pactkeep.py) run as emitted
bytecode against realistic diplomacy engine fixtures. AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import copy
import json
import unittest

from campaign_probe import Obj, Probe
from goalspec import COMMAND_CAP_BITS, GAME_PATH as PATH, check_command_action
from rules.bkstate import T_ANS, T_ANSF, V_TGT
from rules.goals import command_kinds
from rules.pairs import PK_BKWAR, PK_DMZ, PK_GUARD, ST_LEADER, WAR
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


def make_faction(kind, ai=True, influence=200.0):
    return Obj(
        kind=kind, isAI=ai, aiController=Obj(aiOrders=Obj(orders=[])) if ai else None,
        mainBase=Obj(), influence=influence, traits=set(),
        tradeManager=Obj(activeTrade=None, tradeRequests=Obj(array=Arr([]))),
    )


def cmd_update(rev, tok, action, did=1, faction='Harkonnen', base=0, pol=1, exrev=0,
               observed=100, expires=500, **fields):
    u = {'v': 4, 'match': tok, 'faction': faction, 'revision': rev, 'baseRevision': base,
         'observedGameS': observed, 'expiresGameS': expires, 'op': 'command',
         'decisionId': did, 'policyRev': pol, 'expectedRev': exrev, 'action': action}
    u.update(fields)
    return {k: v for k, v in u.items() if v is not None}


class PeacePledgeTests(unittest.TestCase):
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
        self.hark = make_faction('Harkonnen', ai=True, influence=200.0)
        self.atr = make_faction('Atreides', ai=True, influence=200.0)
        self.frem = make_faction('Fremen', ai=True, influence=200.0)
        self.state = Obj(time=100.0, villages=[], diplomacy=Obj(),
                         factions=Obj(array=Arr([self.hark, self.atr, self.frem])))
        self._install_goal_handlers()

    def _wrappers(self, builder):
        return sorted(f for f, v in self.p.built.items() if v[0].endswith(builder))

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
            'ent.Faction.get_mainBase': lambda f: f.get('mainBase'),
        }
        p.handlers = {fid[n]: fn for n, fn in natives.items() if n in fid}

    def write(self, *updates):
        self.mtime += 1
        self.files[PATH] = (json.dumps({'updates': list(updates)}), self.mtime)

    def tick_goals(self, t=None):
        p = self.p.setup('build_goals')
        self._install_goal_handlers()
        if t is not None:
            self.state['time'] = t
        p.regs.update({0: Obj(), 1: 1.0})
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        self.assertEqual(p.run(0, {'end'}, limit=200000), 'end')
        self.assertEqual(self.traps(), [])

    def poll(self, dt=GOAL_POLL_T):
        self.tick_goals(self.state['time'] + dt)

    def session(self):
        self.tick_goals(100.0)
        return self.events('gsess')[0]['tok']

    def events(self, kind):
        return [r for r in self.p.logs if r.get('e') == kind]

    def gcmds(self):
        return self.events('gcmd')

    def acks(self):
        return self.events('gack')

    def traps(self):
        return self.events('trap')

    def run_peace_tick(self, fac, t=None, war_grace=0.0):
        p = self.p.setup('build_peace_tick')
        if t is not None:
            self.state['time'] = t
        fid = {name: f for f, name in p.names.items()}
        p.handlers = {
            fid['ent.Faction.get_mainBase']: lambda f: f.get('mainBase'),
            fid['$HDiplomacy.getRemainingWarGracePeriod']: lambda a, b: war_grace,
            fid['String.__compare']: str_cmp,
        }
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        p.regs.update({0: Obj(controller=Obj(owner=fac)), 1: 1.0})
        self.assertEqual(p.run(0, {'ret'}, limit=200000), 'ret')
        self.assertEqual(self.traps(), [])

    def run_rpban(self, fac, victim, t=None):
        p = self.p.setup('build_roleplay_ban')
        if t is not None:
            self.state['time'] = t
        p.handlers = {p.frame['helpers']['rpon']: lambda f: None}
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        p.regs.update({0: fac, 1: victim})
        self.assertEqual(p.run(0, {'end'}, limit=200000), 'end')
        self.assertEqual(self.traps(), [])
        return p.regs[p.frame['res']]

    def run_pair_decide(self, fac, proposals=(), stance=0, t=None, pact_cost=60.0,
                        check=1, send_res=1, incoming=None, leader_target=None):
        p = self.p.setup('build_pair_decide')
        frame = p.frame
        if t is not None:
            self.state['time'] = t
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        if incoming is not None:
            fac['tradeManager']['tradeRequests'] = Obj(array=Arr(incoming))
        else:
            fac['tradeManager']['tradeRequests'] = Obj(array=Arr([]))
        if leader_target is not None:
            p.maps[p.map_ids['bkv']][fac] = 1
            p.maps[p.map_ids[V_TGT]][fac] = leader_target
        for kind in proposals:
            p.maps[p.map_ids[f'pp{kind}']][fac] = Obj({self.atr: self.state['time'] - 1.0})
        calls = {'war': [], 'send': [], 'reset': [], 'wake': []}
        by_name = {
            'ent.Faction.get_mainBase': lambda f: f.get('mainBase'),
            'ent.Faction.getResource': lambda f, i: f.get('influence', 200.0),
            '$HDiplomacy.getWarDeclaringCosts': lambda f, e: Arr([Obj(res='Influence', qty=50.0)]),
            '$HDiplomacy.getTreatyCosts': lambda k, f, e: Arr([Obj(res='Influence', qty=pact_cost)]),
            'logic.TradeManager.getForceTreatyRes': lambda tm, pl, k: Arr([Obj(res='Influence', qty=100.0)]),
            'logic.state.DiplomacyManager.checkDeclareWar': lambda dm, f, e: check,
            'logic.state.DiplomacyManager.declareWar': lambda dm, f, e: calls['war'].append((f, e)) or 1,
            'logic.TradeManager.checkStartTrade': lambda tm, o: check,
            'logic.TradeManager.startTrade': lambda tm, o: tm.update(activeTrade=Obj()),
            'logic.TradeManager.addTreaty': lambda tm, k, f: None,
            'logic.TradeManager.sendTrade': lambda tm, tr, stl: calls['send'].append(stl) or send_res,
            'logic.TradeManager.resetTrade': lambda tm, tr: calls['reset'].append(tr),
            'ent.Entity.get_owner': lambda o: o.get('owner'),
            'String.__compare': str_cmp,
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        for kind, name in (('build_dip_war', 'logic.state.DiplomacyManager.declareWar'),
                           ('build_dip_send', 'logic.TradeManager.sendTrade')):
            p.handlers.update({f: by_name[name] for f in self._wrappers(kind)})
        p.handlers[frame['helpers']['rpon']] = lambda f: None
        p.handlers[frame['helpers']['rpban']] = lambda f, e: self._run_rpban_child(f, e)
        p.handlers[frame['fpow']] = lambda a, b: 100.0
        p.handlers[frame['stance']] = lambda f, e: stance
        p.handlers[frame['wake']] = lambda f, e, c, r: calls['wake'].append((c, r))
        p.regs.update({0: Obj(controller=Obj(owner=fac)), 1: 1.0})
        self.assertEqual(p.run(0, {'end'}, limit=200000), 'end')
        self.assertEqual(self.traps(), [])
        return calls

    def _run_rpban_child(self, fac, victim):
        child = copy.copy(self.p).setup('build_roleplay_ban')
        child.maps, child.logs, child.wars = self.p.maps, self.p.logs, self.p.wars
        child.handlers = {child.frame['helpers']['rpon']: lambda f: None}
        child.regs.update({0: fac, 1: victim})
        self.assertEqual(child.run(0, {'end'}, limit=200000), 'end')
        return child.regs[child.frame['res']]

    def run_peace_gate(self, fac, sender, treaties='[ImproveRelations]', resources=0,
                       stance=ST_LEADER, hold=True, style='Normal', confirm_res=1):
        p = self.p.setup('build_peace_gate')
        frame = p.frame
        p.maps[self.game] = Obj(inst=Obj(state=self.state))
        if hold:
            p.maps[p.map_ids['psh']][fac] = Obj({sender: Obj(owner=sender)})
        answers = []
        _cancel, refuse, confirm = self._wrappers('build_dip_answer')

        def do_confirm(tm, o):
            answers.append('confirm')
            if confirm_res == 1:
                p.wars.discard(frozenset({fac, sender}))
            return (confirm_res,)

        def do_refuse(tm, o):
            answers.append('refuse')
            return (1,)

        by_name = {
            '$Type.enumParameters': lambda e: e,
            'hl.types.ArrayDyn.get_length': len,
            'hl.types.ArrayDyn.getDyn': lambda a, i: a[i],
            'hl.BaseType.check': lambda c, o: True,
            'ent.Faction.getResource': lambda f, i: f.get('influence', 200.0),
            '$Std.string': lambda x: x['text'] if isinstance(x, dict) and 'text' in x else str(x),
            'String.__compare': str_cmp,
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers.update({
            frame['stance']: lambda f, e: stance,
            frame['tid']: lambda *a: answers.append('vanilla') or (1,),
            confirm: do_confirm,
            refuse: do_refuse,
        })
        for fid, v in p.built.items():
            if v[0].endswith('build_trade_incoming'):
                p.handlers[fid] = p.handlers[frame['tid']]
        side = lambda f: Obj(object=f, list=Obj(length=resources), agents=Obj(length=0),
                             treaties=Obj(length=1, text=treaties))
        trade_obj = Obj(sendRes=side(sender), receiveRes=side(fac), style=style)
        alert = Obj(fkind=[trade_obj])
        p.regs.update({0: Obj(owner=fac), 1: alert})
        self.assertEqual(p.run(0, {'ret'}, limit=200000), 'ret')
        self.assertEqual(self.traps(), [])
        return answers

    # ---- 1. keepPeace admission & deadline validation
    def test_keep_peace_at_peace_activates_and_at_war_refuses(self):
        check_command_action({'kind': 'keepPeace', 'peer': 'Atreides', 'until': 600})
        self.assertEqual(
            command_kinds({'cmd_seekTruce': 20, 'cmd_keepPeace': 21, 'cmd_reviseDecision': 22}),
            ('seekTruce', 'keepPeace', 'reviseDecision'),
        )
        tok = self.session()
        caps = self.events('gcap')
        self.assertEqual(len(caps), 1)
        want_bits = COMMAND_CAP_BITS['seekTruce'] | COMMAND_CAP_BITS['keepPeace'] | COMMAND_CAP_BITS['reviseDecision']
        self.assertEqual(caps[0]['cmd'] & want_bits, want_bits)

        # At War: keepPeace refuses cleanly with not_at_peace
        self.p.wars = {frozenset({self.hark, self.atr})}
        self.write(cmd_update(1, tok, {'kind': 'keepPeace', 'peer': 'Atreides', 'until': 600}, did=10, base=0))
        self.poll()
        self.assertEqual([(a['rev'], a['status'], a['why']) for a in self.acks()],
                         [(1, 'rejected', 'not_at_peace')])
        self.assertEqual([(g['did'], g['stage'], g['why']) for g in self.gcmds()],
                         [(10, 'refused', 'not_at_peace')])
        self.assertFalse(self.run_rpban(self.hark, self.atr))

        # Past deadline rejected cleanly
        self.p.wars.clear()
        self.write(cmd_update(2, tok, {'kind': 'keepPeace', 'peer': 'Atreides', 'until': 50}, did=11, base=0))
        self.poll()
        self.assertEqual(self.acks()[-1]['why'], 'deadline')
        self.assertFalse(self.run_rpban(self.hark, self.atr))

        # At Peace with valid future until: activates immediately without sending anything and releases slot
        self.write(cmd_update(3, tok, {'kind': 'keepPeace', 'peer': 'Atreides', 'until': 600}, did=12, base=0))
        self.poll()
        self.assertEqual(self.acks()[-1]['status'], 'accepted')
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage'], self.gcmds()[-1]['why'],
                          self.gcmds()[-1]['until']), (12, 'active', 'ok', 600))
        self.assertTrue(self.run_rpban(self.hark, self.atr))
        self.assertTrue(self.run_rpban(self.hark, None))  # ops.py null-victim query
        self.assertFalse(self.run_rpban(self.hark, self.frem))  # directed pair only

    # ---- 2. seekTruce send via pairs.py, maxInfluence cap, incoming preapproval in peace.py, late_pending
    def test_seek_truce_routes_normal_pact_respects_cap_and_peace_gate_preapproves(self):
        tok = self.session()
        self.p.wars = {frozenset({self.hark, self.atr})}
        # Admit seekTruce with maxInfluence=60, by=250, keepUntil=700
        self.write(cmd_update(1, tok, {
            'kind': 'seekTruce', 'peer': 'Atreides', 'by': 250, 'keepUntil': 700, 'maxInfluence': 60
        }, did=20, base=0))
        self.poll()
        self.assertEqual(self.acks()[-1]['status'], 'accepted')
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage']), (20, 'waiting'))

        # Treaty cost above maxInfluence (80 > 60): pairs.py waits (`cap`) and does NOT send
        calls = self.run_pair_decide(self.hark, stance=ST_LEADER, t=115.0, pact_cost=80.0)
        self.assertEqual(calls['send'], [])
        self.assertEqual([(r['act'], r['why']) for r in self.events('pdec')][-1], ('wait', 'cap'))

        # Equivalent incoming Normal ImproveRelations pact waiting: pairs.py suppresses duplicate send
        in_pact = Obj(sendRes=Obj(object=self.atr, treaties=['ImproveRelations']),
                      receiveRes=Obj(object=self.hark, treaties=['ImproveRelations']))
        calls = self.run_pair_decide(self.hark, stance=ST_LEADER, t=120.0, pact_cost=50.0, incoming=[in_pact])
        self.assertEqual(calls['send'], [])

        # Treaty cost within cap (50 <= 60) and no incoming pact: sends Normal ImproveRelations even against ST_LEADER
        calls = self.run_pair_decide(self.hark, stance=ST_LEADER, t=125.0, pact_cost=50.0)
        self.assertEqual(len(calls['send']), 1)
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage'], self.gcmds()[-1]['inf']),
                         (20, 'offered', 50))

        # Reporting deadline `by` passes while offer still pending within PD_HOLD: marks late_pending
        self.run_peace_tick(self.hark, t=255.0)
        # sentAt=125, t=255 => age=130 >= PD_HOLD(120) -> timed out as refused! Let's test late_pending with age < PD_HOLD
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']),
                         (20, 'refused', 'timeout'))

        # New seekTruce where `by` passes while sent offer is still within PD_HOLD -> late_pending -> accepted in peace.py
        self.write(cmd_update(2, tok, {
            'kind': 'seekTruce', 'peer': 'Atreides', 'by': 300, 'keepUntil': 800, 'maxInfluence': 90
        }, did=21, base=1, observed=255, expires=600))
        self.poll()
        self.run_pair_decide(self.hark, stance=ST_LEADER, t=265.0, pact_cost=50.0)
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage']), (21, 'offered'))
        self.run_peace_tick(self.hark, t=310.0)  # past by=300, age=45 < PD_HOLD(120) -> late_pending
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']),
                         (21, 'late_pending', 'by_passed'))

        # peace.py rejects an incoming pact with extra demands (resources=1) or extra treaty
        self.assertEqual(self.run_peace_gate(self.hark, self.atr, resources=1, stance=ST_LEADER, hold=True), ['refuse'])
        self.assertEqual(self.run_peace_gate(self.hark, self.atr, treaties='[ImproveRelations,Research]',
                                             stance=ST_LEADER, hold=True), ['refuse'])
        self.assertIn(frozenset({self.hark, self.atr}), self.p.wars)

        # peace.py accepts preapproved exact bilateral Normal pact AHEAD of leader & siege vetoes and activates immediately!
        self.assertEqual(self.run_peace_gate(self.hark, self.atr, stance=ST_LEADER, hold=True), ['confirm'])
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']),
                         (21, 'active', 'late_accepted'))
        self.assertTrue(self.run_rpban(self.hark, self.atr, t=310.0))

    def test_seek_truce_when_already_at_peace_activates_without_send(self):
        tok = self.session()
        self.write(cmd_update(1, tok, {
            'kind': 'seekTruce', 'peer': 'Atreides', 'by': 200, 'keepUntil': 600, 'maxInfluence': 80
        }, did=25, base=0))
        self.poll()
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']),
                         (25, 'active', 'already_peace'))
        calls = self.run_pair_decide(self.hark, stance=ST_LEADER, t=115.0)
        self.assertEqual(calls['send'], [])
        self.assertTrue(self.run_rpban(self.hark, self.atr, t=115.0))

    # ---- 3. Active commitment blocks dmz/bk/pguard even vs consensus leader & clears stale war wakes on expiry
    def test_active_peace_blocks_voluntary_wars_and_clears_stale_wakes_on_expiry(self):
        tok = self.session()
        # Seed stale war wake record before peace commitment
        self.p.maps[self.p.map_ids[f'pw{WAR}']][self.hark] = Obj({self.atr: 500.0})
        self.p.maps[self.p.map_ids[f'pp{PK_DMZ}']][self.hark] = Obj({self.atr: 100.0})
        self.write(cmd_update(1, tok, {'kind': 'keepPeace', 'peer': 'Atreides', 'until': 400}, did=30, base=0))
        self.poll()
        # Admission immediately cleared stale war proposal & wake record
        self.assertNotIn(self.atr, self.p.maps[self.p.map_ids[f'pw{WAR}']][self.hark])
        self.assertNotIn(self.atr, self.p.maps[self.p.map_ids[f'pp{PK_DMZ}']][self.hark])

        # Even when Atreides becomes the consensus ST_LEADER with dmz + bk + pguard war proposals, ALL are blocked!
        calls = self.run_pair_decide(
            self.hark, proposals=(PK_BKWAR, PK_GUARD, PK_DMZ), stance=ST_LEADER,
            t=200.0, leader_target=self.atr,
        )
        self.assertEqual(calls['war'], [])
        rpblks = self.events('rpblk')
        self.assertEqual({r['src'] for r in rpblks}, {'bk', 'pguard', 'dmz'})
        self.assertTrue(all(r['by'] == 'peace' and r['until'] == 400 for r in rpblks))

        # Stray war wake seeded mid-commitment is dropped by peace_tick while active
        self.p.maps[self.p.map_ids[f'pw{WAR}']][self.hark] = Obj({self.atr: 350.0})
        self.run_peace_tick(self.hark, t=250.0)
        self.assertNotIn(self.atr, self.p.maps[self.p.map_ids[f'pw{WAR}']][self.hark])

        # Re-seed a stale wake record right before expiry; expiry must clear it cleanly and never replay an old war
        self.p.maps[self.p.map_ids[f'pw{WAR}']][self.hark] = Obj({self.atr: 405.0})
        self.p.maps[self.p.map_ids[f'pp{PK_DMZ}']][self.hark] = Obj({self.atr: 395.0})
        self.run_peace_tick(self.hark, t=400.0)
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']),
                         (30, 'expired', 'ok'))
        self.assertNotIn(self.atr, self.p.maps[self.p.map_ids[f'pw{WAR}']][self.hark])
        self.assertNotIn(self.atr, self.p.maps[self.p.map_ids[f'pp{PK_DMZ}']][self.hark])
        self.assertFalse(self.run_rpban(self.hark, self.atr, t=400.0))

        # With no fresh war proposal after expiry, pair_decide declares nothing
        calls = self.run_pair_decide(self.hark, proposals=(), stance=ST_LEADER, t=405.0)
        self.assertEqual(calls['war'], [])

    # ---- 4. Betrayal detection & immediate restraint release
    def test_opponent_betrayal_marks_betrayed_and_releases_restraint_immediately(self):
        tok = self.session()
        self.write(cmd_update(1, tok, {'kind': 'keepPeace', 'peer': 'Atreides', 'until': 600}, did=40, base=0))
        self.poll()
        self.assertTrue(self.run_rpban(self.hark, self.atr, t=150.0))

        # Opponent declares war mid-commitment (areAtWar flips true before until=600)
        self.p.wars = {frozenset({self.hark, self.atr})}
        # Even BEFORE peace_tick runs, aimod_rpban / aimod_peace_hold releases immediately for defense!
        self.assertFalse(self.run_rpban(self.hark, self.atr, t=200.0))

        # peace_tick classifies opponent initiation (war_grace > 0 -> opponent_war) and emits gcmd stage=betrayed
        self.run_peace_tick(self.hark, t=200.0, war_grace=9.0)
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']),
                         (40, 'betrayed', 'opponent_war'))

        # Forced war distinction (war_grace == 0, no Betrayed trait -> forced_war)
        self.p.wars.clear()
        self.write(cmd_update(2, tok, {'kind': 'keepPeace', 'peer': 'Atreides', 'until': 700}, did=41, base=1,
                              observed=200, expires=500))
        self.poll()
        self.p.wars = {frozenset({self.hark, self.atr})}
        self.run_peace_tick(self.hark, t=220.0, war_grace=0.0)
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']),
                         (41, 'betrayed', 'forced_war'))

        # Opponent treason distinction (Betrayed trait -> opponent_treason)
        self.p.wars.clear()
        self.write(cmd_update(3, tok, {'kind': 'keepPeace', 'peer': 'Atreides', 'until': 750}, did=42, base=2,
                              observed=220, expires=550))
        self.poll()
        self.hark['traits'].add('Betrayed')
        self.p.wars = {frozenset({self.hark, self.atr})}
        self.run_peace_tick(self.hark, t=230.0, war_grace=0.0)
        self.hark['traits'].discard('Betrayed')
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']),
                         (42, 'betrayed', 'opponent_treason'))

        # Immediate decline via T_ANS during offered seekTruce
        self.write(cmd_update(4, tok, {
            'kind': 'seekTruce', 'peer': 'Atreides', 'by': 400, 'keepUntil': 800, 'maxInfluence': 90
        }, did=43, base=3, observed=230, expires=600))
        self.poll()
        self.run_pair_decide(self.hark, stance=0, t=240.0, pact_cost=50.0)
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage']), (43, 'offered'))
        self.p.maps[self.p.map_ids[T_ANS]][self.hark] = 'declined'
        self.p.maps[self.p.map_ids[T_ANSF]][self.hark] = self.atr
        self.run_peace_tick(self.hark, t=245.0)
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']),
                         (43, 'refused', 'declined'))

    # ---- 5. Duplicate did, pair conflict, and reviseDecision
    def test_duplicate_conflict_and_revise_decision_rules(self):
        tok = self.session()
        self.p.wars = {frozenset({self.hark, self.atr})}
        act1 = {'kind': 'seekTruce', 'peer': 'Atreides', 'by': 350, 'keepUntil': 700, 'maxInfluence': 80}
        self.write(cmd_update(1, tok, act1, did=50, base=0))
        self.poll()
        self.assertEqual(self.acks()[-1]['status'], 'accepted')
        n_gcmd = len(self.gcmds())

        # Duplicate did with identical terms: idempotent dupcmd returning existing status ('waiting'), no extra gcmd
        self.write(cmd_update(2, tok, act1, did=50, base=1))
        self.poll()
        self.assertEqual((self.acks()[-1]['status'], self.acks()[-1]['why']), ('duplicate', 'waiting'))
        self.assertEqual(len(self.gcmds()), n_gcmd)

        # Same did with altered terms: rejected conflict
        self.write(cmd_update(3, tok, {**act1, 'maxInfluence': 99}, did=50, base=1))
        self.poll()
        self.assertEqual((self.acks()[-1]['status'], self.acks()[-1]['why']), ('rejected', 'conflict'))
        self.assertEqual((self.gcmds()[-1]['stage'], self.gcmds()[-1]['edid']), ('rejected', 50))

        # Conflicting new did on same (fac, peer): rejected atomically naming existing edid=50
        self.write(cmd_update(4, tok, {**act1, 'maxInfluence': 90}, did=51, base=1))
        self.poll()
        self.assertEqual((self.acks()[-1]['status'], self.acks()[-1]['why']), ('rejected', 'conflict'))
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['edid']), (51, 50))

        # reviseDecision with stale expectedRevision -> rejected stale
        self.write(cmd_update(5, tok, {'kind': 'reviseDecision', 'id': 50, 'expectedRevision': 99, 'replacement': None},
                              did=52, base=1))
        self.poll()
        self.assertEqual((self.acks()[-1]['status'], self.acks()[-1]['why']), ('rejected', 'stale'))

        # reviseDecision with invalid replacement leaves original waiting instruction intact
        self.write(cmd_update(6, tok, {
            'kind': 'reviseDecision', 'id': 50, 'expectedRevision': 1,
            'replacement': {'kind': 'keepPeace', 'peer': 'Atreides', 'until': 700},
        }, did=53, base=1))
        self.poll()
        self.assertEqual((self.acks()[-1]['status'], self.acks()[-1]['why']), ('rejected', 'not_at_peace'))

        # reviseDecision withdraws pending `waiting` instruction (expectedRevision=1)
        self.write(cmd_update(7, tok, {'kind': 'reviseDecision', 'id': 50, 'expectedRevision': 1, 'replacement': None},
                              did=54, base=1))
        self.poll()
        self.assertEqual(self.acks()[-1]['status'], 'accepted')
        self.assertEqual([(g['did'], g['stage'], g['why']) for g in self.gcmds()[-2:]],
                         [(50, 'cancelled', 'revised'), (54, 'settled', 'ok')])

        # Now pair is free: admit new seekTruce, send offer -> `offered`; reviseDecision refuses `already_sent`
        self.write(cmd_update(8, tok, act1, did=55, base=7))
        self.poll()
        self.run_pair_decide(self.hark, stance=0, t=145.0, pact_cost=50.0)
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage']), (55, 'offered'))
        self.write(cmd_update(9, tok, {'kind': 'reviseDecision', 'id': 55, 'expectedRevision': 8, 'replacement': None},
                              did=56, base=8))
        self.poll()
        self.assertEqual((self.acks()[-1]['status'], self.acks()[-1]['why']), ('rejected', 'already_sent'))

        # Opponent accepts -> active peace commitment; reviseDecision refuses silently erasing `active_commitment`
        self.p.wars.clear()
        self.run_peace_tick(self.hark, t=155.0)
        self.assertEqual((self.gcmds()[-1]['did'], self.gcmds()[-1]['stage']), (55, 'active'))
        self.write(cmd_update(10, tok, {'kind': 'reviseDecision', 'id': 55, 'expectedRevision': 8, 'replacement': None},
                              did=57, base=8))
        self.poll()
        self.assertEqual((self.acks()[-1]['status'], self.acks()[-1]['why']), ('rejected', 'active_commitment'))
        # Active commitment remains fully intact!
        self.assertTrue(self.run_rpban(self.hark, self.atr, t=160.0))


if __name__ == '__main__':
    unittest.main()
