"""Order tracing (docs/TESTBED.md, rows `uleave` and `arm`): a Military siege's armies are listed with their distance to
the target when the order is made, changes phase, is stopped or ends, and each army that leaves it logs `uleave`.
The helpers and the removeUnit wrapper run here on fixtures; the full build is checked for its call sites and rows."""
import unittest

import aireport
import boot
import inject
import logdata
from campaign_probe import Obj, Probe, pristine
from inject import FB

def unit(uid, x, y=0):
    return Obj(__uid=uid, posx=x, posy=y)


def structure(besiegers=(), x=0, y=0):
    return Obj(posx=x, posy=y, siege=Obj(besiegers=Obj(array=list(besiegers))))


class Machine:
    """Runs functions the injector built (FB instances) on fixtures with the campaign probe's interpreter."""

    def __init__(self, code, names, fbs, helpers):
        self.code, self.names, self.fbs, self.helpers = code, names, fbs, helpers
        self.logs, self.original_calls = [], []
        self.fids = {v: k for k, v in names.items()}

    def call(self, fid, args, original=None):
        fb = self.fbs[fid]
        p = Probe.__new__(Probe)
        p.code, p.names, p.maps, p.calls, p.built, p.logs = self.code, self.names, {}, [], {}, self.logs
        p.frames = {}  # no emitted arrival gate here (Probe.call looks its frames up)
        p.frame = {'helpers': {'log': self.helpers['log'], 'ent': self.helpers['ent']}}
        p.handlers = {
            self.fids['$Std.string']: lambda x: str(x),
            self.fids['$String.__add__']: lambda a, b: a + b,
            self.fids['$Reflect.field']: lambda o, k: (len(o) if isinstance(o, list) else None) if k == 'length' and isinstance(o, list) else (o.get(k) if o is not None else None),
            self.fids['$Std.isOfType']: lambda v, cls: v is not None and cls in v.get('_is', ('ent.Entity', 'ent.Structure')),
            self.helpers['armu']: lambda *a: self.call(self.helpers['armu'], list(a)),
            self.helpers['arm']: lambda *a: self.call(self.helpers['arm'], list(a)),
        }
        if self.helpers.get('clock') is not None:  # rules/cost.py: the wrapper's laps call the trapped clock helper
            p.handlers[self.helpers['clock']] = lambda: 0.001
        if original is not None:
            p.handlers[original[0]] = lambda *a: (self.original_calls.append(a), original[1])[1]
        p.array_native = p.array_alloc = -1
        p.fb, p.regs, p.traps = fb, dict(enumerate(args)), []
        rets = {i for i, op in enumerate(fb.ops) if op.op == 'Ret'}
        stop = p.run(0, rets)
        return p.regs[fb.ops[stop].df['ret'].value]


class OrderTraceHelpers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = pristine()
        cx = cls.cx = inject.Ctx(cls.code)
        cls.fbs = {}
        build = FB.build

        def record(fb):
            fid = build(fb)
            cls.fbs[fid] = fb
            return fid
        FB.build = record
        try:
            cls.helpers = {'log': inject.build_log(cx), 'ent': inject.build_ent(cx)}
            cls.helpers['armu'] = inject.build_armu(cx)
            cls.helpers['arm'] = inject.build_arm(cx, cls.helpers['armu'])
            cls.target = cx.fn('logic.ai.AIOrder.removeUnit')
            cls.targets = cx.fn('logic.ai.AIOrder.removeUnits')
            cls.one = inject.wrapper(cx, cls.target, 'uleave', inject._leave_one, None, cls.helpers)
            cls.many = inject.wrapper(cx, cls.targets, 'uleave', inject._leave_many, None, cls.helpers)
            cls.helpers['clock'] = cx.__dict__.get('_cost_clock')
        finally:
            FB.build = build
        cls.names = {f.findex.value: boot._name(cls.code, f) for f in cls.code.functions}

    @classmethod
    def tearDownClass(cls):
        cls.code = cls.cx = cls.fbs = cls.names = None

    def setUp(self):
        self.m = Machine(self.code, self.names, self.fbs, self.helpers)

    def armu(self, u, tgt):
        return self.m.call(self.helpers['armu'], [u, tgt])

    def test_army_text_never_crashes_on_missing_target_siege_or_army_data(self):
        a, b = unit(812, 100), unit(813, 30, 40)
        cases = [self.armu(a, structure([a])), self.armu(b, structure([a])), self.armu(a, None),
                 self.armu(a, Obj(posx=0, posy=0, _is=('ent.Entity',))), self.armu(None, structure()),
                 self.armu(a, Obj(posx=0, posy=0, siege=None)),
                 self.armu(a, Obj(posx=0, posy=0, siege=Obj(besiegers=None)))]
        arm = lambda units: self.m.call(self.helpers['arm'], [units, structure([a])])
        cases += [arm([a, b]), arm([]), arm(None)]
        self.assertTrue(all(isinstance(c, str) for c in cases), cases)
        self.assertLessEqual(len(arm([unit(i, i) for i in range(1, 60)]).split('|')), inject.ARM_MAX)

    def test_the_army_text_survives_the_log_reader(self):
        for text in ('812/100/b|813/50/-', '812/-1/-'):
            row = aireport.parse_lines([f'AIMOD {{e : order, oid : 5, arm : {text}, t : 2.5, g : 4.5}}'])[0]
            self.assertEqual((row['_parse'], row['arm']), ('full', text))

    def order(self, units, siege='Liberate'):
        return Obj(__uid=7, siegeAction=siege, units=units, phase=1, targetType='Structure', target=self.t,
                   orders=Obj(controller=Obj(owner=Obj(kind='Harkonnen'))))

    def leave(self, wrapper, original, order, arg):
        self.m.logs.clear()
        self.m.original_calls.clear()
        res = self.m.call(wrapper, [order, arg], original=(original.findex.value, 'vanilla'))
        return res, list(self.m.logs), list(self.m.original_calls)

    def test_remove_unit_logs_a_departing_siege_army_and_calls_vanilla_exactly_once(self):
        a, b = unit(812, 100), unit(813, 30, 40)
        self.t = structure([a])
        o = self.order([a, b])
        res, logs, calls = self.leave(self.one, self.target, o, b)
        self.assertEqual((res, calls), ('vanilla', [(o, b)]))
        self.assertEqual([row['e'] for row in logs], ['uleave'])

    def test_remove_unit_outside_a_siege_or_for_a_foreign_army_still_calls_vanilla_once(self):
        a, b = unit(812, 100), unit(813, 30, 40)
        self.t = structure()
        for name, o, who in (('no siege action', self.order([a, b], siege=None), b),
                             ('army not in the order', self.order([a]), b)):
            with self.subTest(name):
                res, logs, calls = self.leave(self.one, self.target, o, who)
                self.assertEqual((res, logs, len(calls)), ('vanilla', [], 1))

    def test_remove_units_logs_once_and_calls_vanilla_exactly_once(self):
        a, b, c = unit(812, 100), unit(813, 30, 40), unit(814, 0, 5)
        self.t = structure([a])
        o = self.order([a, b, c])
        res, logs, calls = self.leave(self.many, self.targets, o, [b, c])
        self.assertEqual((res, len(calls)), ('vanilla', 1))
        self.assertEqual([row['e'] for row in logs], ['uleave'])

class OrderTraceBuild(unittest.TestCase):
    """The whole build: rows carry the army list, and no vanilla removal call bypasses the wrappers."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def test_a_uleave_row_reads_back_valid_in_the_strict_check(self):
        text = ('AIMOD {e : uleave, via : removeUnit, oid : 7, f : Harkonnen, ph : 1, n : 2, '
                'tgt : {id : 3, k : Village, o : null, p : Marrekh, x : 1.5, y : 2.5}, arm : 813/50/-, t : 2.5, g : 4.5}')
        row = logdata.prepare(aireport.parse_lines([text]), self.p.log_schema)[0]
        self.assertEqual(row['_validation_errors'], [])

    def test_no_call_site_bypasses_the_leave_wrappers_to_reach_vanilla_removal(self):
        code = self.p.code
        strings = code.strings.value
        marker = strings.index('uleave')
        for name in ('logic.ai.AIOrder.removeUnit', 'logic.ai.AIOrder.removeUnits'):
            with self.subTest(name):
                fid = boot.func_by_name(code, name).findex.value
                callers = [f for f in code.functions if any(
                    op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == fid
                    for op in f.ops)]
                self.assertEqual(len(callers), 1, [self.p.names[f.findex.value] for f in callers])
                self.assertTrue(any(op.op == 'String' and op.df['ptr'].value == marker for op in callers[0].ops))


if __name__ == '__main__':
    unittest.main()
