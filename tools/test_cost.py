"""rules/cost.py: the real-time cost of our sections (row `cost`, `mod log` summary). Breakage only: that every measured
entry point reads the clock around its work, that the flush logs the called slots and zeroes them, and that the log
reader sums the rows. What the numbers say is judged in a live match."""
import types
import unittest

import aireport
import logdata
import logfeedback
from campaign_probe import Obj, Probe

ROW = ('AIMOD {e : cost, k : 2, a : [{s : tick, us : %d, n : %d},{s : log, us : %d, n : 5}], t : %s, g : %s}')


class CostBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()
        cls.cx = next(f['cx'] for f in cls.p.frames.values() if 'cx' in f)
        cls.slots = cls.cx.__dict__['_cost_slots']
        cls.by_rule = {}
        for fid, v in cls.p.built.items():
            cls.by_rule.setdefault(v[0], []).append(fid)
        cls.clock = cls.cx.__dict__['_cost_clock']  # aimod_clock: the trapped clock read the laps call

    @classmethod
    def tearDownClass(cls):
        cls.p = cls.cx = cls.slots = cls.by_rule = None

    def fn(self, fid):
        return next(f for f in self.p.code.functions if f.findex.value == fid)

    def test_the_entry_points_have_a_slot(self):
        names = set(self.slots)
        for want in ('vanilla.updateBlockers', 'aware.scan', 'tick', 'log', 'obs.fpw', 'obs.fightb', 'obs.micro'):
            self.assertIn(want, names)
        self.assertTrue(any(n.startswith('hunt.') for n in names), sorted(names)[:20])
        self.assertTrue(any(n.startswith('redir.') for n in names), sorted(names)[:20])
        self.assertEqual(len(names), len(self.slots))

    def test_the_chain_reads_the_clock_once_per_rule_plus_one(self):
        (chain,) = self.by_rule['common.build_chain']
        ops = self.fn(chain).ops
        calls = [o for o in ops if o.op == 'Call2']
        clocks = [o for o in ops if o.op == 'Call0' and o.df['fun'].value == self.clock]
        self.assertGreater(len(calls), 20)
        self.assertEqual(len(clocks), len(calls) + 1)

    def test_the_flush_is_called_by_the_tick_wrapper_only(self):
        (flush,) = self.by_rule['cost.build_flush']
        callers = [f.findex.value for f in self.p.code.functions
                   if any(o.op == 'Call2' and o.df['fun'].value == flush for o in f.ops)]
        self.assertEqual(len(callers), 1)

    def test_the_row_is_declared_and_the_log_reader_reads_it(self):
        (decl,) = self.p.log_schema['cost']
        self.assertEqual(decl['fields'], {'k': 'int', 'a': 'list'})
        row = logdata.prepare(aireport.parse_lines([ROW % (4000, 10, 1000, '10.5', '60')]), self.p.log_schema)[0]
        self.assertEqual((row['_parse'], row['_validation_errors']), ('full', []))

    def test_the_flush_logs_the_called_slots_and_zeroes_them(self):
        p, cx = self.p, self.cx
        (flush,) = self.by_rule['cost.build_flush']
        f = self.fn(flush)
        gs, gn = self.slots['tick']
        names = {v: k for k, v in p.names.items()}
        p.handlers[names['$Std.string']] = lambda x: str(x)
        p.handlers[self.clock] = lambda: 0.001
        p.handlers[names['$String.__add__']] = lambda a, b: a + b
        (log,) = [fid for fid, v in p.built.items() if v[0].endswith('build_log')]
        p.frame = {'helpers': {'log': log, 'ent': -1}}
        p.fb = types.SimpleNamespace(ops=f.ops, labels=p.built[flush][1], regs=[r.value for r in f.regs])
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.maps[gs], p.maps[gn] = 0.002, 3.0
        p.regs, p.traps, p.logs = {0: Obj(), 1: 0.0}, [], []
        p.run(0, {len(f.ops) - 1})
        (row,) = p.logs
        self.assertEqual((row['e'], row['k']), ('cost', 1))
        self.assertIn('tick', row['a'])
        self.assertIn("'us': 2000", row['a'])
        self.assertEqual((p.maps[gs], p.maps[gn]), (0.0, 0.0))
        p.logs.clear()
        p.regs = {0: Obj(), 1: 0.0}
        p.run(0, {len(f.ops) - 1})
        self.assertEqual(p.logs, [])  # the 60 s throttle: no second row at the same game time


class CostSummary(unittest.TestCase):
    def rows(self, specs):
        lines = [ROW % spec for spec in specs]
        return logdata.prepare(aireport.parse_lines(lines), None)

    def test_sections_are_summed_over_the_rows_with_their_share_of_the_real_time(self):
        rows = self.rows([(0, 0, 0, '10.0', '60'), (4000, 10, 1000, '20.0', '120'), (6000, 20, 1000, '30.0', '180')])
        # the checked-by-contract rows only: without a schema `cost` is unknown, so mark them valid for the summary
        for r in rows:
            r['_validation_errors'] = []
        s = logfeedback.cost_summary(rows)
        self.assertEqual(s['rows'], 3)
        self.assertEqual((s['real_s'], s['game_s']), (20.0, 120.0))
        top = s['sections'][0]
        self.assertEqual((top['section'], top['ms'], top['calls']), ('tick', 10.0, 30.0))
        self.assertAlmostEqual(top['share'], 10.0 / 1000 / 20.0)
        self.assertAlmostEqual(top['late_share'], 6.0 / 1000 / 10.0)
        text = '\n'.join(logfeedback.format_cost(s))
        self.assertIn('tick', text)

    def test_no_row_no_summary(self):
        self.assertIsNone(logfeedback.cost_summary([]))
        self.assertEqual(logfeedback.format_cost(None), [])


if __name__ == '__main__':
    unittest.main()
