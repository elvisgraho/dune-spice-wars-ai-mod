"""Phase 3 delegated trade negotiation (`quoteTrade`, `commitTrade`, directed-pair settlement receipts,
single-use incoming preapproval, and single-decision `dipobs` leader-veto consistency; docs/LLM-STEERING.md §3)
tested as emitted bytecode via `Probe`. AIMOD_TEST_BOOT picks the boot file (hlboot.dat default)."""
import copy
import json
import unittest

from campaign_probe import Obj, Probe
from goalspec import GAME_PATH as PATH
from rules.goals import command_kinds
from rules.pairs import _reasons
from rules.thresholds import GOAL_POLL_T

NOW_MS = 1_765_000_000_000


class Arr(list):
    """ArrayObj stand-in: Reflect.field(it, 'array') returns itself."""

    def get(self, name):
        return self if name == 'array' else None


def typeof(v):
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


def make_side(obj, items=(), treaties=(), agents=()):
    return Obj(object=obj, list=Arr([Obj(res=r, qty=float(q)) for r, q in items]),
               treaties=Arr(list(treaties)), agents=Arr(list(agents)), weight=100.0)


def make_faction(kind, ai=True, stocks=None, tradable=None):
    st = {0: 400.0, 1: 1500.0, 2: 600.0, 4: 200.0, 5: 100.0, 7: 10000.0, 9: 50.0, 10: 250.0, 54: 300.0}
    if stocks:
        st.update(stocks)
    tr = ['Spice', 'Solari', 'Plascrete', 'FuelCell', 'Water', 'Knowledge', 'Influence', 'Intel'] if tradable is None else list(tradable)
    tm = Obj(activeTrade=None, tradeRequests=Obj(array=Arr([])))
    fac = Obj(kind=kind, isAI=ai, aiController=Obj() if ai else None, mainBase=Obj(),
              stocks=st, tradable=tr, tradeManager=tm, voteIncome=20.0)
    tm['owner'] = fac
    return fac


def cmd_update(rev, tok, did, action, faction='Harkonnen', base=0, pol=1, exrev=0, obs=100, exp=400):
    return {'v': 4, 'match': tok, 'faction': faction, 'revision': rev, 'baseRevision': base,
            'observedGameS': obs, 'expiresGameS': exp, 'op': 'command',
            'decisionId': did, 'policyRev': pol, 'expectedRev': exrev, 'action': action}


def quote_act(peer='Fremen', give=(('Spice', 80),), ask=(('Plascrete', 200),), direction='send',
              use_to=False, **extra):
    a = {'kind': 'quoteTrade', 'give': [{'res': r, 'qty': q} for r, q in give],
         'ask': [{'res': r, 'qty': q} for r, q in ask], 'direction': direction}
    a['to' if use_to else 'peer'] = peer
    a.update(extra)
    return a


def commit_act(quote_id=None, peer=None, give=None, ask=None, direction=None, use_to=False, **extra):
    a = {'kind': 'commitTrade'}
    if quote_id is not None:
        a['quoteId'] = quote_id
    if peer is not None:
        a['to' if use_to else 'peer'] = peer
    if give is not None:
        a['give'] = [{'res': r, 'qty': q} for r, q in give]
    if ask is not None:
        a['ask'] = [{'res': r, 'qty': q} for r, q in ask]
    if direction is not None:
        a['direction'] = direction
    a.update(extra)
    return a


class TradeEngine:
    """In-memory engine simulation of TradeManager + dipobs wrappers for end-to-end Probe execution."""

    def __init__(self, p, state, factions):
        self.p = p
        self.state = state
        self.factions = factions
        self.starts = []
        self.sends = []
        self.resets = []
        self.confirms = []
        self.refuses = []
        self.cancels = []
        self.pending = {}          # (sender, receiver) -> trade Obj
        self.sync_answer = {}      # receiver -> 'confirm' | 'refuse' | None (None = stays pending / human)
        self.tamper_draft = None   # optional callback(trade) to inject extra item/treaty before send
        self.confirm_rc = {}       # (sender, receiver) -> EReason index (default SUCCESS)
        self.next_ot = 105.375     # fractional float offer time (proves no integer truncation!)
        self.stance_map = {}       # (fac, peer) -> ST_* int
        self.gap_val = -1000000000.0
        rnames = _reasons(p.frames['build_goals']['cx'])
        self.r_succ = rnames.index('Success')
        self.r_pend = rnames.index('AlreadyPendingTrade')
        self.r_miss = rnames.index('MissingResources')
        # Resolve emitted dipobs wrapper function ids in build order
        self.dip_send_fid = next(f for f, v in p.built.items() if v[0].endswith('build_dip_send'))
        self.dip_cancel_fid, self.dip_refuse_fid, self.dip_confirm_fid = sorted(
            f for f, v in p.built.items() if v[0].endswith('build_dip_answer'))
        self.exec_fid = next(f for f, v in p.built.items() if v[0].endswith('build_trade_exec'))
        self.orig_send_fid = next(f for f, n in p.names.items() if n == 'logic.TradeManager.sendTrade')
        self.orig_confirm_fid = next(f for f, n in p.names.items() if n == 'logic.TradeManager.confirmTrade')
        self.orig_refuse_fid = next(f for f, n in p.names.items() if n == 'logic.TradeManager.refuseTrade')
        self.orig_cancel_fid = next(f for f, n in p.names.items() if n == 'logic.TradeManager.cancelTrade')
        self.stance_fid = next(f for f, v in p.built.items() if v[0].endswith('build_pair_stance'))
        self.gap_fid = next(f for f, v in p.built.items() if v[0].endswith('build_trade_gap'))

    def _run_dip_answer_wrapper(self, act_name, tm, sender):
        fid = {'cancel': self.dip_cancel_fid, 'refuse': self.dip_refuse_fid,
               'confirm': self.dip_confirm_fid}[act_name]
        return self._run_emitted_fn(self.p.code.fn(fid), {0: tm, 1: sender})

    def _run_emitted_fn(self, fn_obj, args_dict):
        """Run any emitted function `fn_obj` (even when `frames` only kept the last build) via a thin FB view."""
        child = copy.copy(self.p)
        _, labels, _ = self.p.built[fn_obj.findex.value]
        fb_shim = type('FBShim', (), {'ops': fn_obj.ops, 'regs': [r.value for r in fn_obj.regs],
                                      'labels': labels, 'cx': self.p.frames['build_goals']['cx']})()
        child.frame = {'fb': fb_shim, 'cx': fb_shim.cx, 'helpers': self.p.frames['build_goals']['helpers']}
        child.fb = fb_shim
        child.regs = dict(args_dict)
        child.traps = []
        child.run(0, (), limit=200000, before_op='Ret')
        ret_op = next(op for op in reversed(fn_obj.ops) if op.op == 'Ret')
        return child.regs[ret_op.df['ret'].value]

    def orig_send(self, tm, trade, style):
        sender = trade['sendRes']['object']
        receiver = trade['receiveRes']['object']
        self.sends.append((sender, receiver, trade))
        trade['time'] = self.next_ot
        trade['style'] = style
        self.next_ot += 1.25
        # Engine deducts sender's give stock at send
        idx_map = {'Spice': 0, 'Solari': 1, 'Plascrete': 2, 'FuelCell': 4, 'Water': 5,
                   'Knowledge': 9, 'Influence': 10, 'Intel': 54}
        for e in trade['sendRes']['list']:
            sender['stocks'][idx_map[e['res']]] -= e['qty']
        self.pending[(sender, receiver)] = trade
        receiver['tradeManager']['tradeRequests']['array'].append(trade)
        # Optional synchronous AI answer inside sendTrade!
        ans = self.sync_answer.get(receiver)
        if ans == 'confirm':
            self.answer_offer('confirm', receiver, sender)
        elif ans == 'refuse':
            self.answer_offer('refuse', receiver, sender)
        return (self.r_succ,)

    def orig_confirm(self, tm, sender):
        receiver = tm['owner']
        rc = self.confirm_rc.get((sender, receiver), self.r_succ)
        self.confirms.append((receiver, sender, rc))
        if rc == self.r_succ:
            trade = self.pending.pop((sender, receiver), None)
            if trade is not None and trade in receiver['tradeManager']['tradeRequests']['array']:
                receiver['tradeManager']['tradeRequests']['array'].remove(trade)
        return (rc,)

    def orig_refuse(self, tm, sender):
        receiver = tm['owner']
        self.refuses.append((receiver, sender))
        trade = self.pending.pop((sender, receiver), None)
        if trade is not None and trade in receiver['tradeManager']['tradeRequests']['array']:
            receiver['tradeManager']['tradeRequests']['array'].remove(trade)
        return (self.r_succ,)

    def orig_cancel(self, tm, sender):
        receiver = tm['owner']
        self.cancels.append((receiver, sender))
        trade = self.pending.pop((sender, receiver), None)
        if trade is not None and trade in receiver['tradeManager']['tradeRequests']['array']:
            receiver['tradeManager']['tradeRequests']['array'].remove(trade)
        return (self.r_succ,)

    def answer_offer(self, act_name, receiver, sender):
        """Simulate the receiver answering a pending offer through the real emitted `dipobs.build_dip_answer`."""
        return self._run_dip_answer_wrapper(act_name, receiver['tradeManager'], sender)

    def handlers(self, extra=None):
        p = self.p

        def start_trade(tm, peer):
            self.starts.append((tm['owner'], peer))
            tm['activeTrade'] = Obj(time=0.0, sendRes=make_side(tm['owner']), receiveRes=make_side(peer))

        def add_res(tm, res_name, qty, owner_fac):
            tr = tm['activeTrade']
            side = tr['sendRes'] if owner_fac is tr['sendRes']['object'] else tr['receiveRes']
            side['list'].append(Obj(res=res_name, qty=float(qty)))
            if self.tamper_draft is not None and side is tr['receiveRes']:
                self.tamper_draft(tr)

        def add_treaty(tm, k, f):
            tr = tm['activeTrade']
            tr['sendRes']['treaties'].append(k)
            tr['receiveRes']['treaties'].append(k)

        def recalc(tm, tr):
            tr['sendRes']['weight'] = 200.0
            tr['receiveRes']['weight'] = 200.0

        def reset_trade(tm, tr):
            self.resets.append(tr)
            tm['activeTrade'] = None

        def check_start(tm, peer):
            return (self.r_pend,) if (tm['owner'], peer) in self.pending else (self.r_succ,)

        def fmt_list(lst):
            return '[' + ','.join(f'{{qty : {int(e["qty"])}, res : {e["res"]}}}' for e in lst) + ']'

        def std_str(v):
            if isinstance(v, list):
                if v and isinstance(v[0], dict) and 'res' in v[0]:
                    return fmt_list(v)
                return '[' + ','.join(str(x) for x in v) + ']'
            if isinstance(v, dict):
                return json.dumps(v, sort_keys=True)
            return 'null' if v is None else str(v)

        by_name = {
            'ent.Faction.get_mainBase': lambda f: f.get('mainBase'),
            'ent.Faction.getResource': lambda f, i: float(f['stocks'].get(i, 0.0)),
            'ent.Faction.getCachedResNetProd': lambda f, i: float(f.get('voteIncome', 0.0)),
            'ent.Faction.getTradableResources': lambda f, o: Arr([Obj(id=r) for r in f['tradable']]),
            'ent.Faction.getSelfDiplomaticStatus': lambda f, o, ui: 'War' if frozenset({f, o}) in p.wars else 'Peace',
            'ent.Faction.getCurrentContractCost': lambda f: 800.0,
            'ent.Faction.get_contractManager': lambda f: Obj(),
            'logic.faction.Contracts.getNextContractDate': lambda cm: 10000.0,
            'logic.state.LandsraadManager.get_currentCouncilNumber': lambda lm: 2,
            'logic.TradeManager.checkStartTrade': check_start,
            'logic.TradeManager.startTrade': start_trade,
            'logic.TradeManager.addResource': add_res,
            'logic.TradeManager.addTreaty': add_treaty,
            'logic.TradeManager.recalcWeights': recalc,
            'logic.TradeManager.resetTrade': reset_trade,
            'logic.TradeManager.getProposeCost': lambda tm, tr, st: Arr([]),
            'logic.TradeManager.sendTrade': self.orig_send,
            'logic.TradeManager.confirmTrade': self.orig_confirm,
            'logic.TradeManager.refuseTrade': self.orig_refuse,
            'logic.TradeManager.cancelTrade': self.orig_cancel,
            '$HDiplomacy.getTreatyCosts': lambda k, f1, f2: Arr([]),
            'logic.state.DiplomacyManager.hasTreatyWith': lambda *a: False,
            '$HTrade.getItemCount': lambda s: len(s['list']) + len(s['treaties']) + (1 if s.get('agents') else 0),
            '$HTrade.getTradeDuration': lambda tr: 2.0,
            '_Time.$Time_Impl_.fromDays': lambda d: d * 30.0,
            'ent.Entity.hasUnlocked': lambda e, k: True,
            'hl.BaseType.check': lambda c, o: isinstance(o, dict) and 'kind' in o,
            'hl.types.ArrayDyn.get_length': len,
            'hl.types.ArrayDyn.getDyn': lambda a, i: a[i],
            '$Type.typeof': typeof,
            '$Type.enumParameters': lambda e: e,
            '$Reflect.fields': lambda o: list(o) if isinstance(o, dict) else [],
            '$Std.string': std_str,
            '$String.__add__': lambda a, b: a + b,
            'String.__compare': str_cmp,
            'String.indexOf': lambda s, sub, st: s.find(sub),
        }
        if extra:
            by_name.update(extra)
        h = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        str_h = p.frames['build_goals']['helpers'].get('str')
        if str_h is not None:
            h[str_h] = lambda x: None if x is None else std_str(x)
        # Route calls to emitted wrappers (dipobs, texec, stance, gap) through real emitted bytecode or fixture!
        h[self.stance_fid] = lambda f, x: self.stance_map.get((f, x), 0)
        h[self.gap_fid] = lambda f, ds, hv: self.gap_val
        h[self.exec_fid] = lambda *a: self._run_emitted_fn(p.code.fn(self.exec_fid), dict(enumerate(a)))
        h[self.dip_send_fid] = lambda *a: self._run_emitted_fn(p.code.fn(self.dip_send_fid), dict(enumerate(a)))
        h[self.dip_confirm_fid] = lambda *a: self._run_emitted_fn(p.code.fn(self.dip_confirm_fid), dict(enumerate(a)))
        h[self.dip_refuse_fid] = lambda *a: self._run_emitted_fn(p.code.fn(self.dip_refuse_fid), dict(enumerate(a)))
        h[self.dip_cancel_fid] = lambda *a: self._run_emitted_fn(p.code.fn(self.dip_cancel_fid), dict(enumerate(a)))
        return h


class TradeNegotiationTests(unittest.TestCase):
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
        self.hark = make_faction('Harkonnen', ai=True)
        self.frem = make_faction('Fremen', ai=True)
        self.atr = make_faction('Atreides', ai=True)
        self.human = make_faction('Corrino', ai=False)
        self.lm = Obj(data=Obj(resolutionProposals=Obj(array=Arr([]))))
        self.state = Obj(time=100.0, villages=[], landsraad=self.lm,
                         factions=Obj(array=Arr([self.hark, self.frem, self.atr, self.human])))
        self.eng = TradeEngine(p, self.state, [self.hark, self.frem, self.atr, self.human])
        self._install_handlers()

    def _install_handlers(self):
        file_io = {
            'sys.$FileSystem.exists': lambda path: path in self.files,
            'sys.$FileSystem.stat': lambda path: Obj(size=len(self.files[path][0].encode()),
                                                     mtime=Obj(ms=self.files[path][1] * 1000.0)),
            'sys.io.$File.getContent': lambda path: self.files[path][0],
            'haxe.format.$JsonParser.__constructor__': lambda parser, text: parser.update(text=text),
            'haxe.format.JsonParser.doParse': lambda parser: parse_json(parser['text']),
            '$Date.now': lambda: Obj(ms=float(NOW_MS)),
            'Date.getTime': lambda d: d['ms'],
            '$Const.get_appTime': lambda: 12.5,
        }
        self.p.handlers = self.eng.handlers(file_io)
        self.p.maps[self.game] = Obj(inst=Obj(state=self.state))

    def write(self, *updates):
        self.mtime += 1
        self.files[PATH] = (json.dumps({'updates': list(updates)}), self.mtime)

    def poll(self, t=None, dt=GOAL_POLL_T):
        p = self.p.setup('build_goals')
        self._install_handlers()
        self.state['time'] = self.state['time'] + dt if t is None else t
        p.regs.update({0: Obj(), 1: 1.0})
        self.assertEqual(p.run(0, {'end'}, limit=200000), 'end')

    def session(self):
        self.poll(t=100.0)
        return self.events('gsess')[0]['tok']

    def run_tcmd(self, fac=None, t=None):
        if t is not None:
            self.state['time'] = t
        p = self.p.setup('build_trade_cmd_tick')
        self._install_handlers()
        p.regs.update({0: Obj(controller=Obj(owner=fac or self.hark)), 1: 1.0})
        self.assertEqual(p.run(0, {'end'}, limit=200000), 'end')

    def run_incoming(self, receiver, sender, send_items, recv_items, treaties=(), ot=120.625):
        p = self.p.setup('build_trade_incoming')
        self._install_handlers()
        vanilla = []
        frame = p.frames['build_trade_incoming']
        p.handlers[frame['tid']] = lambda *a: vanilla.append('vanilla') or (self.eng.r_succ,)
        trade = Obj(time=ot, style=0,
                    sendRes=make_side(sender, send_items, treaties=treaties),
                    receiveRes=make_side(receiver, recv_items, treaties=treaties))
        self.eng.pending[(sender, receiver)] = trade
        receiver['tradeManager']['tradeRequests']['array'].append(trade)
        p.regs.update({0: Obj(owner=receiver), 1: Obj(fkind=[trade])})
        self.assertEqual(p.run(0, {'ret'}, limit=200000), 'ret')
        return trade, vanilla

    def events(self, kind):
        return [r for r in self.p.logs if r.get('e') == kind]

    def gcmds(self):
        return self.events('gcmd')

    def acks(self):
        return self.events('gack')

    def traps(self):
        return self.events('trap')

    # ---- 1. Read-only quoteTrade
    def test_quote_trade_readonly_war_and_leader_warnings_and_blockers(self):
        self.assertEqual(
            command_kinds({'cmd_pledgeVote': 10, 'cmd_quoteTrade': 11, 'cmd_commitTrade': 12}),
            ('pledgeVote', 'quoteTrade', 'commitTrade'),
        )
        tok = self.session()
        caps = self.events('gcap')
        self.assertEqual(caps[0]['cmd'] & 7, 7)  # bits 1 (pledgeVote) | 2 (quoteTrade) | 4 (commitTrade)

        # War + leader pair is ALLOWED (not blanket-banned!), produces warning, ZERO draft, ZERO reservation, ZERO tquote needed!
        self.p.wars = {frozenset({self.hark, self.frem})}
        self.eng.stance_map[(self.hark, self.frem)] = 1  # ST_LEADER
        self.write(cmd_update(1, tok, did=10, action=quote_act(peer='Fremen', give=(('Spice', 80),), ask=(('Plascrete', 200),))))
        self.poll()
        self.assertEqual([(a['rev'], a['status'], a['kind']) for a in self.acks()], [(1, 'accepted', 'quoteTrade')])
        qrows = [g for g in self.gcmds() if g['did'] == 10]
        self.assertEqual(len(qrows), 1)
        self.assertEqual((qrows[0]['stage'], qrows[0]['qid'], qrows[0]['to'], qrows[0]['warn']),
                         ('quoted', 'q10', 'Fremen', 'leader+war'))
        self.assertGreater(qrows[0]['dl'], self.state['time'])
        self.assertEqual((self.eng.starts, self.eng.sends), ([], []))
        self.assertEqual(self.p.maps[self.p.map_ids['trrsv']].get(self.hark, {}), {})

        # Insufficient stock blocked (and vote pledge Influence claim is respected!)
        # Harkonnen has 250 Influence, voteIncome=20 -> a recorded pledge for 220 votes claims 200 Influence -> only 50 available
        self.p.maps[self.p.map_ids['cnplg']][self.hark] = Obj({'3': Obj(vo=220, placed=0, cmt=0, cost=0)})
        self.write(cmd_update(2, tok, did=11, base=1, action=quote_act(peer='Atreides', give=(('Influence', 80),), ask=(('Solari', 200),))))
        self.poll()
        self.assertEqual(self.acks()[-1]['status'], 'rejected')
        self.assertEqual(self.acks()[-1]['why'], 'stock')
        self.assertEqual((self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']), ('blocked', 'stock'))

        # Counter at 50 Influence fits -> succeeds!
        self.write(cmd_update(3, tok, did=12, base=1, action=quote_act(peer='Atreides', give=(('Influence', 50),), ask=(('Solari', 120),))))
        self.poll()
        self.assertEqual(self.acks()[-1]['status'], 'accepted')
        self.assertEqual((self.gcmds()[-1]['stage'], self.gcmds()[-1]['qid']), ('quoted', 'q12'))

        # Untradable resource in either direction is blocked
        self.atr['tradable'] = ['Solari']  # Atreides cannot trade Plascrete to us
        self.write(cmd_update(4, tok, did=13, base=3, action=quote_act(peer='Atreides', give=(('Spice', 40),), ask=(('Plascrete', 100),))))
        self.poll()
        self.assertEqual((self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']), ('blocked', 'tradable'))

        # Non-empty treaty rejected for Normal resource exchange
        self.write(cmd_update(5, tok, did=14, base=3,
                              action=quote_act(peer='Fremen', give=(('Spice', 40),), ask=(('Plascrete', 100),),
                                               treaties=['TradeAgreement'])))
        self.poll()
        self.assertEqual((self.gcmds()[-1]['stage'], self.gcmds()[-1]['why']), ('rejected', 'treaty'))
        self.assertEqual(self.traps(), [])

    # ---- 2. commitTrade send: exact draft validation, dlead single-decision bypass, reservation release, directed-pair receipts
    def test_commit_send_bypasses_dlead_only_for_exact_decision_and_tracks_directed_pair_receipts(self):
        tok = self.session()
        # Make Atreides the targeted leader (so dipobs._leader_gate flags dlead!)
        self.p.maps[self.p.map_ids['vobj']][self.hark] = 'intervene'
        self.p.maps[self.p.map_ids['vtgt']][self.hark] = self.atr
        self.p.maps[self.p.map_ids['bkrt']][self.atr] = 'heg'
        self.eng.stance_map[(self.hark, self.atr)] = 1

        # 1-turn firm commitTrade (direction='send') directly without a prior quote
        self.write(cmd_update(1, tok, did=20, action=commit_act(
            peer='Atreides', give=(('Spice', 80),), ask=(('Plascrete', 200),), direction='send')))
        self.poll()
        self.assertEqual(self.acks()[-1]['status'], 'accepted')
        self.assertEqual(self.gcmds()[-1]['stage'], 'admitted')
        # Reservation is active in TR_RESV[hark]['Spice'] == 80 before send
        self.assertEqual(self.p.maps[self.p.map_ids['trrsv']][self.hark]['Spice'], 80.0)
        # Autonomous aimod_tgive respects TR_RESV (with 400 Spice - 80 reserved = 320, keep 300 -> cannot give 30)
        p_g = self.p.setup('build_trade_give')
        self._install_handlers()
        p_g.regs.update({0: self.hark, 1: 0, 2: 1.0, 3: 300.0, 4: 0.0, 5: 30.0})
        self.assertEqual(p_g.run(0, {'end'}), 'end')
        self.assertEqual(p_g.regs[p_g.frame['res']], -1.0)

        # Execute via aimod_tcmd -> aimod_texec -> dipobs.build_dip_send -> TradeManager.sendTrade (delayed reply: human-like)
        self.run_tcmd(self.hark)
        self.assertEqual(len(self.eng.sends), 1)
        # Reservation released immediately when engine deducted stock at send (no double counting!)
        self.assertNotIn('Spice', self.p.maps[self.p.map_ids['trrsv']].get(self.hark, {}))
        self.assertEqual(self.hark['stocks'][0], 320.0)
        # dlead warning WAS still logged (fed='Spice', dn=False!), and send reached the engine!
        dleads = self.events('dlead')
        self.assertEqual(len(dleads), 1)
        self.assertEqual((dleads[0]['to'], dleads[0]['fed'], dleads[0]['dn']), ('Atreides', 'Spice', False))
        # gcmd emitted stage=sent with FULL fractional float ot (105.375, not truncated 105!)
        sent_row = [g for g in self.gcmds() if g['did'] == 20 and g['stage'] == 'sent'][0]
        self.assertEqual(sent_row['ot'], 105.375)
        self.assertGreaterEqual(sent_row['att'], 1)

        # Unrelated autonomous send to the SAME leader Atreides is STILL BLOCKED by dlead!
        self.p.logs.clear()
        unrel_trade = Obj(time=0.0, sendRes=make_side(self.hark, [('Solari', 100)]),
                          receiveRes=make_side(self.atr, [('Plascrete', 100)]))
        res_unrel = self.eng._run_emitted_fn(self.p.code.fn(self.eng.dip_send_fid), {0: self.hark['tradeManager'], 1: unrel_trade, 2: 0})
        self.assertNotEqual(res_unrel[0], self.eng.r_succ)
        self.assertEqual(len(self.eng.sends), 1)  # still only the 1 authorized send!
        self.assertEqual(self.events('dlead')[-1]['dn'], True)

        # Concurrent autonomous trade on ANOTHER pair (Harkonnen -> Fremen) settles synchronously:
        # must NOT disturb or overwrite the pending delegated receipt for (Harkonnen -> Atreides)!
        self.eng.sync_answer[self.frem] = 'refuse'
        self.eng._run_emitted_fn(self.p.code.fn(self.eng.exec_fid),
                                 {0: self.hark, 1: self.frem, 2: 'Solari', 3: 100.0, 4: 'Plascrete', 5: 50.0,
                                  6: None, 7: 0.0, 8: 2, 9: None, 10: 0.0})
        self.run_tcmd(self.hark, t=500.0)  # even PAST original command deadline (400), pending receipt is KEPT!
        self.assertEqual([g for g in self.gcmds() if g['did'] == 20 and g['stage'] in ('settled', 'refused', 'expired', 'unknown')], [])
        self.assertEqual(self.eng.cancels, [])  # never calls cancelTrade!

        # Now Atreides confirms the delayed offer -> aimod_tcmd reconciles exact directed-pair receipt with full float ot!
        self.eng.answer_offer('confirm', self.atr, self.hark)
        self.run_tcmd(self.hark, t=510.0)
        settled = [g for g in self.gcmds() if g['did'] == 20 and g['stage'] == 'settled']
        self.assertEqual(len(settled), 1)
        self.assertEqual((settled[0]['to'], settled[0]['ot'], settled[0]['att']), ('Atreides', 105.375, sent_row['att']))
        self.assertEqual(self.traps(), [])

    def test_sync_refuse_and_failed_confirm_replaced_by_refuse_record_refused(self):
        tok = self.session()
        # Case A: Synchronous confirm inside sendTrade
        self.eng.sync_answer[self.frem] = 'confirm'
        self.write(cmd_update(1, tok, did=30, action=commit_act(
            peer='Fremen', give=(('Solari', 100),), ask=(('Plascrete', 100),), direction='send')))
        self.poll()
        self.run_tcmd(self.hark)
        stages_30 = [(g['stage'], g['ot']) for g in self.gcmds() if g['did'] == 30]
        self.assertEqual([s for s, _ in stages_30], ['admitted', 'sent', 'settled'])
        self.assertEqual(stages_30[1][1], stages_30[2][1])

        # Case B: Delayed confirm FAILS in engine (MissingResources) -> dipobs replaces with refuseTrade -> receipt records 'refused'!
        self.eng.sync_answer[self.frem] = None
        self.eng.confirm_rc[(self.hark, self.frem)] = self.eng.r_miss
        self.write(cmd_update(2, tok, did=31, base=1, action=commit_act(
            peer='Fremen', give=(('Solari', 100),), ask=(('Plascrete', 100),), direction='send')))
        self.poll()
        self.run_tcmd(self.hark)
        self.eng.answer_offer('confirm', self.frem, self.hark)
        self.run_tcmd(self.hark)
        stages_31 = [g['stage'] for g in self.gcmds() if g['did'] == 31]
        self.assertEqual(stages_31, ['admitted', 'sent', 'refused'])
        self.assertEqual(self.traps(), [])

    def test_draft_tampering_rejected_before_send(self):
        tok = self.session()
        # Inject an unexpected treaty onto the engine draft before sendTrade
        self.eng.tamper_draft = lambda tr: (tr['sendRes']['treaties'].append('ImproveRelations'),
                                            tr['receiveRes']['treaties'].append('ImproveRelations'))
        self.write(cmd_update(1, tok, did=35, action=commit_act(
            peer='Fremen', give=(('Spice', 80),), ask=(('Plascrete', 200),), direction='send')))
        self.poll()
        self.run_tcmd(self.hark)
        self.assertEqual(self.eng.sends, [])
        self.assertEqual(len(self.eng.resets), 1)
        self.assertEqual([(g['stage'], g['why']) for g in self.gcmds() if g['did'] == 35],
                         [('admitted', 'ok'), ('failed', 'draft_mismatch')])
        self.assertNotIn('Spice', self.p.maps[self.p.map_ids['trrsv']].get(self.hark, {}))
        self.assertEqual(self.traps(), [])

    # ---- 3. commitTrade accept/receive (single-use incoming preapproval)
    def test_incoming_preapproval_matches_once_bypasses_local_and_leader_vetoes_and_declines_tampered(self):
        tok = self.session()
        # Make Atreides a gated leader AND set high council Influence reserve (would normally block!)
        self.p.maps[self.p.map_ids['vobj']][self.hark] = 'intervene'
        self.p.maps[self.p.map_ids['vtgt']][self.hark] = self.atr
        self.p.maps[self.p.map_ids['bkrt']][self.atr] = 'heg'
        self.p.maps[self.p.map_ids['cnres']][self.hark] = 240.0  # giving 80 Influence drops below 240 reserve

        # Install incoming preapproval using alias direction='accept' (we give 80 Influence, ask 200 Plascrete)
        self.write(cmd_update(1, tok, did=40, action=commit_act(
            peer='Atreides', give=(('Influence', 80),), ask=(('Plascrete', 200),), direction='accept')))
        self.poll()
        self.assertEqual(self.gcmds()[-1]['stage'], 'admitted')
        self.assertEqual(self.p.maps[self.p.map_ids['trrsv']][self.hark]['Influence'], 80.0)

        # Unrelated offer from Fremen stays on the ordinary path (goes to vanilla!)
        _, van_unrel = self.run_incoming(self.hark, self.frem, [('Solari', 50)], [('Plascrete', 50)])
        self.assertEqual(van_unrel, ['vanilla'])
        self.assertEqual(self.p.maps[self.p.map_ids['trrsv']][self.hark]['Influence'], 80.0)  # untouched!

        # Exact reversed offer from Atreides (Atreides sends 200 Plascrete, asks 80 Influence from Harkonnen):
        # Confirmed ahead of reserve & leader vetoes, dlead warning logged with dn=False, consumed ONCE!
        self.p.logs.clear()
        _, van1 = self.run_incoming(self.hark, self.atr, [('Plascrete', 200)], [('Influence', 80)], ot=122.75)
        self.assertEqual(van1, [])
        self.assertEqual(len(self.eng.confirms), 1)
        self.assertNotIn('Influence', self.p.maps[self.p.map_ids['trrsv']].get(self.hark, {}))
        self.assertEqual([(g['did'], g['stage'], g['ot']) for g in self.gcmds()], [(40, 'settled', 122.75)])
        self.assertEqual([(d['fed'], d['dn']) for d in self.events('dlead')], [('Influence', False)])

        # Second identical offer from Atreides: preapproval already consumed -> refused by ordinary reserve veto!
        self.p.logs.clear()
        _, van2 = self.run_incoming(self.hark, self.atr, [('Plascrete', 200)], [('Influence', 80)], ot=125.0)
        self.assertEqual(van2, [])
        self.assertEqual(len(self.eng.confirms), 1)  # NOT confirmed a second time!
        self.assertEqual(len(self.eng.refuses), 1)

        # Peer tampers with quantity -> declined with gcmd stage=refused why=terms_mismatch!
        self.p.logs.clear()
        self.write(cmd_update(2, tok, did=41, base=1, action=commit_act(
            peer='Fremen', give=(('Spice', 80),), ask=(('Plascrete', 200),), direction='receive')))
        self.poll()
        _, van3 = self.run_incoming(self.hark, self.frem, [('Plascrete', 150)], [('Spice', 80)], ot=130.5)
        self.assertEqual(van3, [])
        self.assertEqual([(g['did'], g['stage'], g['why'], g['ot']) for g in self.gcmds() if g['did'] == 41],
                         [(41, 'admitted', 'ok', None), (41, 'refused', 'terms_mismatch', 130.5)])
        self.assertNotIn('Spice', self.p.maps[self.p.map_ids['trrsv']].get(self.hark, {}))

        # Peer adds an extra treaty to the agreed resource bundle -> declined with terms_mismatch!
        self.p.logs.clear()
        self.write(cmd_update(3, tok, did=42, base=2, action=commit_act(
            peer='Fremen', give=(('Spice', 80),), ask=(('Plascrete', 200),), direction='receive')))
        self.poll()
        _, van4 = self.run_incoming(self.hark, self.frem, [('Plascrete', 200)], [('Spice', 80)],
                                    treaties=['TradeAgreement'], ot=135.25)
        self.assertEqual(van4, [])
        self.assertEqual([(g['did'], g['stage'], g['why']) for g in self.gcmds() if g['did'] == 42],
                         [(42, 'admitted', 'ok'), (42, 'refused', 'terms_mismatch')])
        self.assertEqual(self.traps(), [])

    # ---- 4. Duplicate decisionId idempotency, quote reuse & conflict rejection
    def test_duplicate_decision_idempotency_and_conflicting_terms_rejection(self):
        tok = self.session()
        # Issue quote q50
        self.write(cmd_update(1, tok, did=50, action=quote_act(peer='Fremen', give=(('Spice', 80),), ask=(('Plascrete', 200),))))
        self.poll()
        # Duplicate quote did=50 with identical terms -> idempotent duplicate (no second gcmd!)
        self.write(cmd_update(2, tok, did=50, base=1, action=quote_act(peer='Fremen', give=(('Spice', 80),), ask=(('Plascrete', 200),))))
        self.poll()
        # Same did=50 with DIFFERENT terms -> rejected conflict
        self.write(cmd_update(3, tok, did=50, base=1, action=quote_act(peer='Fremen', give=(('Spice', 90),), ask=(('Plascrete', 200),))))
        self.poll()
        self.assertEqual([(a['rev'], a['status'], a['why']) for a in self.acks()],
                         [(1, 'accepted', None), (2, 'duplicate', 'quoted'), (3, 'rejected', 'conflict')])

        # Commit using quoteId q50 with mismatched optional ask -> rejected terms_mismatch (q50 still unconsumed!)
        self.write(cmd_update(4, tok, did=51, base=1, action=commit_act(
            quote_id='q50', ask=(('Plascrete', 150),))))
        self.poll()
        self.assertEqual((self.acks()[-1]['status'], self.acks()[-1]['why']), ('rejected', 'terms_mismatch'))

        # Commit using valid quoteId q50 -> admitted!
        self.write(cmd_update(5, tok, did=52, base=1, action=commit_act(quote_id='q50')))
        self.poll()
        self.assertEqual(self.acks()[-1]['status'], 'accepted')

        # Retry SAME decisionId=52 with quoteId q50 -> idempotent duplicate returning 'admitted', no double reservation!
        self.write(cmd_update(6, tok, did=52, base=5, action=commit_act(quote_id='q50')))
        self.poll()
        self.assertEqual((self.acks()[-1]['status'], self.acks()[-1]['why']), ('duplicate', 'admitted'))
        self.assertEqual(self.p.maps[self.p.map_ids['trrsv']][self.hark]['Spice'], 80.0)

        # Different decisionId=53 trying to reuse consumed quoteId q50 -> rejected conflict naming edid=52!
        self.write(cmd_update(7, tok, did=53, base=5, action=commit_act(quote_id='q50')))
        self.poll()
        self.assertEqual((self.acks()[-1]['status'], self.acks()[-1]['why']), ('rejected', 'conflict'))
        self.assertEqual(self.gcmds()[-1]['edid'], 52)

        # Different decisionId=54 trying a second send commitment to SAME peer Fremen -> rejected conflict naming edid=52!
        self.write(cmd_update(8, tok, did=54, base=5, action=commit_act(
            peer='Fremen', give=(('Solari', 100),), ask=(('Plascrete', 100),), direction='send')))
        self.poll()
        self.assertEqual((self.acks()[-1]['status'], self.acks()[-1]['why']), ('rejected', 'conflict'))
        self.assertEqual(self.gcmds()[-1]['edid'], 52)
        self.assertEqual(self.traps(), [])


if __name__ == '__main__':
    unittest.main()
