"""Autonomous trade (rules/trade.py): execution contracts of the emitted sections over plain engine fixtures. No
assertion names a partner, a price, an amount, a threshold or whether a trade is made (AI choices are judged live):
what is checked is what must hold whatever the AI decides.

- the executor sends at most once per call, builds nothing from bad arguments, never touches a draft that is not its own,
  resets only the draft it started and only when the send was not made, keeps the engine's item limit per side and clears
  its in-progress mark;
- the incoming wrapper answers once: its own refusal or vanilla's judgement, never both;
- the tick sends at most once per pass and never twice to a pair inside the retry window."""
import unittest

from campaign_probe import Obj, Probe, Throw
from test_emitted_sections_run import Arr

SUCCESS = 1


def side(obj, items=()):
    return Obj(object=obj, list=Arr(items), agents=Arr(), treaties=Arr(), weight=0.0)


class TradeExec(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def world(self, section, **extra):
        """Us and one partner in a State at t=100, the engine handlers the sections call (by name), the call log."""
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs, p.wars = [], set()
        frame = p.frames[section]
        us = Obj(kind='Smugglers', mainBase=Obj(), tradeManager=Obj(activeTrade=None))
        them = Obj(kind='Atreides', mainBase=Obj())
        state = Obj(time=100.0, factions=Arr([us, them]), spiceReport=Obj(), diplomacy=Obj())
        p.setup(section)
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        calls = {'start': [], 'send': [], 'reset': [], 'items': 0}
        knobs = {'check': SUCCESS, 'send': SUCCESS, 'extra_items': 0, 'sw': 10.0, 'rw': 5.0}

        def start(tm, o):
            calls['start'].append(o)
            tm['activeTrade'] = Obj(time=0.0, sendRes=side(us), receiveRes=side(them))

        def add(tm, k, q, f):
            trade = tm['activeTrade']
            s = trade['sendRes'] if f is us else trade['receiveRes']
            for _ in range(1 + knobs['extra_items']):
                s['list'].append(Obj(res=k, qty=q))

        def recalc(tm, trade):
            trade['sendRes']['weight'], trade['receiveRes']['weight'] = knobs['sw'], knobs['rw']

        def send(tm, trade, style):
            calls['send'].append(trade)
            if knobs['send'] == SUCCESS:
                trade['time'] = 101.0
            return knobs['send']

        by_name = {'ent.Faction.getTradableResources': lambda f, o: Arr([Obj(id='Solari'), Obj(id='Spice')]),
                   'ent.Faction.getResource': lambda f, i: 500.0,
                   'logic.TradeManager.checkStartTrade': lambda tm, o: knobs['check'],
                   'logic.TradeManager.startTrade': start, 'logic.TradeManager.addResource': add,
                   'logic.TradeManager.addTreaty': lambda tm, k, f: None, 'logic.TradeManager.recalcWeights': recalc,
                   'logic.TradeManager.sendTrade': send,
                   'logic.TradeManager.resetTrade': lambda tm, t: calls['reset'].append(t),
                   '$HTrade.getItemCount': lambda r: len(r['list']) + len(r['treaties']), **extra}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        for fid, v in p.built.items():  # dipobs points every direct sendTrade call at its wrapper (same signature)
            if v[0].endswith('build_dip_send'):
                p.handlers[fid] = by_name['logic.TradeManager.sendTrade']
        return p, frame, us, them, calls, knobs

    def execute(self, us_args=None, **kw):
        p, frame, us, them, calls, knobs = self.world('build_trade_exec')
        knobs.update({k: v for k, v in kw.items() if k in knobs})
        args = {0: us, 1: them, 2: 'Solari', 3: 100.0, 4: 'Spice', 5: 40.0, 6: None, 7: 1.0, 8: 0}
        args.update(us_args or {})
        p.regs.update(args)
        if kw.get('busy'):
            p.maps[p.map_ids['tbusy']][us] = 99.0
        if kw.get('foreign'):
            us['tradeManager']['activeTrade'] = Obj(time=0.0, sendRes=side(us, [Obj(res='Solari', qty=5.0)]), receiveRes=side(them))
        self.assertIn(p.run(0, {'lend'}), {'lend'})
        return p, us, calls, p.regs[frame['res']]

    def test_a_normal_send_goes_out_once_and_clears_its_mark(self):
        p, us, calls, code = self.execute()
        self.assertLessEqual(len(calls['send']), 1)
        self.assertNotIn(us, p.maps[p.map_ids['tbusy']])  # the in-progress mark never outlives the attempt
        if calls['send']:
            self.assertEqual(calls['reset'], [])  # a sent draft is never reset
            for s in ('sendRes', 'receiveRes'):
                self.assertGreaterEqual(len(calls['send'][0][s]['list']), 1)

    def test_bad_arguments_touch_no_engine_state(self):
        for bad in ({3: float('nan')}, {3: 0.0}, {3: -4.0}, {5: 1e12}, {4: 'Solari'}, {2: None}, {1: None}):
            with self.subTest(bad=bad):
                p, us, calls, code = self.execute(bad)
                self.assertEqual((calls['start'], calls['send'], calls['reset']), ([], [], []))

    def test_a_busy_faction_starts_no_second_attempt(self):
        p, us, calls, code = self.execute(busy=True)
        self.assertEqual((calls['start'], calls['send'], calls['reset']), ([], [], []))

    def test_someone_elses_unsent_draft_is_left_alone(self):
        p, us, calls, code = self.execute(foreign=True)
        self.assertEqual((calls['start'], calls['send'], calls['reset']), ([], [], []))

    def test_only_the_draft_it_started_is_reset_and_only_when_unsent(self):
        for knob in ({'send': 16}, {'extra_items': 5}, {'sw': 1.0, 'rw': 5.0}, {'check': 16}):
            with self.subTest(knob=knob):
                p, us, calls, code = self.execute(**knob)
                self.assertLessEqual(len(calls['reset']), 1)
                for r in calls['reset']:
                    self.assertIn(r, [us['tradeManager']['activeTrade']])
                if 'check' in knob:
                    self.assertEqual((calls['start'], calls['send'], calls['reset']), ([], [], []))
                else:
                    self.assertEqual(calls['send'] == [], len(calls['reset']) == 1)  # unsent: reset; sent: not
                self.assertNotIn(us, p.maps[p.map_ids['tbusy']])

    def test_the_item_limit_is_kept_per_side(self):
        p, us, calls, code = self.execute(extra_items=6)
        self.assertEqual(calls['send'], [])
        p, us, calls, code = self.execute()
        for t in calls['send']:
            for s in ('sendRes', 'receiveRes'):
                self.assertLessEqual(len(t[s]['list']) + len(t[s]['treaties']), 5)


class TradeIncoming(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def answer(self, give, get, influence=100.0, fail=False, reserve=None, gaps=(0.0, 0.0)):
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs, p.wars = [], set()
        frame = p.frames['build_trade_incoming']
        us = Obj(kind='Smugglers', mainBase=Obj(), tradeManager=Obj())
        them = Obj(kind='Atreides', mainBase=Obj())
        p.setup('build_trade_incoming')
        calls = []
        _cancel, refuse, _confirm = sorted(f for f, v in p.built.items() if v[0].endswith('build_dip_answer'))

        def refused(tm, o):
            calls.append('refuse')
            if fail:
                raise Throw('interrupted trade')
            return 1

        names = {'$Type.enumParameters': lambda e: e, 'hl.types.ArrayDyn.get_length': len,
                 'hl.types.ArrayDyn.getDyn': lambda a, i: a[i], 'hl.BaseType.check': lambda c, o: True,
                 'ent.Faction.getResource': lambda f, i: influence}
        p.handlers = {fid: names[n] for fid, n in p.names.items() if n in names}
        p.handlers.update({frame['tid']: lambda *a: calls.append('vanilla'), refuse: refused,
                           frame['gap']: lambda f, d, h: gaps[0] if d == 0.0 else gaps[1]})
        if reserve is not None:
            p.maps[p.map_ids['cnres']][us] = reserve
        p.maps[p.map_ids['trem']][us] = 100.0
        res = lambda items: Arr([Obj(res=k, qty=q) for k, q in items])
        trade = Obj(sendRes=Obj(object=them, list=res(get), treaties=Arr()), receiveRes=Obj(object=us, list=res(give), treaties=Arr()))
        p.regs.update({0: Obj(owner=us), 1: Obj(fkind=[trade])})
        self.assertEqual(p.run(0, {'ret'}), 'ret')
        return calls

    def test_the_wrapper_answers_once_never_both(self):
        for case in ({'give': [('Spice', 50.0)], 'get': [], 'gaps': (0.0, 60.0)},
                     {'give': [('Influence', 90.0)], 'get': [], 'reserve': 50.0},
                     {'give': [('Solari', 10.0)], 'get': [('Spice', 5.0)]},
                     {'give': [('Spice', 50.0)], 'get': [], 'gaps': (0.0, 60.0), 'fail': True}):
            with self.subTest(case=case):
                calls = self.answer(**case)
                self.assertEqual(len(calls), 1)  # its refusal or vanilla's judgement; a failed refusal never replays vanilla


class TradeTick(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def tick(self, times=2, partner_spice=900.0):
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.logs, p.wars = [], set()
        frame = p.frames['build_trade_tick']
        us = Obj(kind='Smugglers', mainBase=Obj(), tradeManager=Obj(), contractManager=Obj(contract=Obj(payHistory=Obj(array=Arr([True])))))
        them = Obj(kind='Atreides', mainBase=Obj())
        state = Obj(time=100.0, factions=Arr([us, them]), spiceReport=Obj(), diplomacy=Obj())
        p.setup('build_trade_tick')
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        sent = []
        stock = {0: 0.0}

        def gap(f, d, h):
            p.maps[p.map_ids['trem']][f] = 120.0
            return 50.0 if h < 1 else 40.0

        names = {'ent.Faction.get_contractManager': lambda f: f.get('contractManager'),
                 'ent.Faction.getResource': lambda f, i: partner_spice if f is them else stock.get(i, 5000.0),
                 'ent.Faction.getCurrentContractCost': lambda f: 80.0,
                 'logic.TradeManager.checkStartTrade': lambda tm, o: 1,
                 'String.lastIndexOf': lambda s, sub, n: s.rfind(sub), '$Std.string': lambda x: str(x),
                 'ent.Faction.get_mainBase': lambda f: f.get('mainBase')}
        p.handlers = {fid: names[n] for fid, n in p.names.items() if n in names}
        p.handlers.update({frame['gap']: gap, frame['give']: lambda *a: 100.0,
                           frame['stance']: lambda f, e: 0,
                           frame['execf']: lambda *a: sent.append(a[:2]) or 1})
        for _ in range(times):
            p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
            self.assertEqual(p.run(0, {'end'}), 'end')
        return sent

    def test_one_offer_per_pass_and_no_repeat_inside_the_retry_window(self):
        self.assertLessEqual(len(self.tick(times=1)), 1)
        self.assertLessEqual(len(self.tick(times=2)), 1)  # the same pair is not offered twice at once


if __name__ == '__main__':
    unittest.main()
