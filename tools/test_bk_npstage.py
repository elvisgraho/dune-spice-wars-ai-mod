"""Base-kill campaign, member at peace with the target (rules/bkcamp/__init__.py `_emit_npstage` + `_emit_npstage_call`):
pure-Python boundary/attribution contract checks (run anywhere, including isolated worktrees) and emitted-bytecode Probe
tests covering the extracted helper function, its parent call from `build_bk_campaign`, and all peace-staging fixtures."""
import ast
import copy
from pathlib import Path
import sys
import unittest

_ROOT = Path(__file__).resolve().parents[1]
_TOOLS = _ROOT / 'tools'
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

_HAS_PROBE = (_ROOT / 'work' / 'data.original.cdb').is_file() and (_ROOT / 'backup' / 'hlboot.dat').is_file()


def _parse(relpath):
    src = (_TOOLS / relpath).read_text(encoding='utf-8')
    return src, ast.parse(src)


def _find_func(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f'function {name} not found')


def _is_attr(node, attr):
    return isinstance(node, ast.Attribute) and node.attr == attr


def _is_name(node, name):
    return isinstance(node, ast.Name) and node.id == name


def _op_calls(node, op_name):
    return [n for n in ast.walk(node)
            if isinstance(n, ast.Call) and _is_attr(n.func, 'op')
            and n.args and isinstance(n.args[0], ast.Constant) and n.args[0].value == op_name]


def _kw_value(call, name):
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


class NpStageContractTests(unittest.TestCase):
    """Pure-Python AST and source-attribution checks (no hlboot.dat or data.original.cdb needed)."""

    def test_npstage_extracted_as_non_builder_helper_function(self):
        _, tree = _parse('rules/bkcamp/__init__.py')
        helper = _find_func(tree, '_emit_npstage')
        caller = _find_func(tree, '_emit_npstage_call')
        self.assertFalse(helper.name.startswith('build_'))
        self.assertFalse(caller.name.startswith('build_'))

        # Builds its own void-returning FB, ends with Ret + fb.build(), adds no try_() or _tick().
        fb_inits = [n for n in ast.walk(helper)
                    if isinstance(n, ast.Call) and _is_name(n.func, 'FB')]
        self.assertEqual(len(fb_inits), 1)
        builds = [n for n in ast.walk(helper)
                  if isinstance(n, ast.Call) and _is_attr(n.func, 'build')]
        self.assertEqual(len(builds), 1)
        self.assertEqual(len(_op_calls(helper, 'Ret')), 1)
        self.assertEqual([n for n in ast.walk(helper)
                          if isinstance(n, ast.Call) and _is_attr(n.func, 'try_')], [])
        self.assertEqual([n for n in ast.walk(helper)
                          if isinstance(n, ast.Call) and _is_name(n.func, '_tick')], [])

        # No new persistent maps added directly in _emit_npstage.
        gmaps = [n for n in ast.walk(helper)
                 if isinstance(n, ast.Call) and _is_name(n.func, '_global_map')]
        self.assertEqual(len(gmaps), 1)
        self.assertTrue(_is_attr(gmaps[0].args[3], 'CLAIMED'))
        throttles = {n.args[3].value for n in ast.walk(helper)
                     if isinstance(n, ast.Call) and _is_name(n.func, '_throttle')
                     and len(n.args) > 3 and isinstance(n.args[3], ast.Constant)}
        self.assertEqual(throttles, {'bcnm', 'bcnw', 'bcnr'})

    def test_parent_call_boundary_guards_and_new_ids(self):
        _, tree = _parse('rules/bkcamp/__init__.py')
        parent = _find_func(tree, 'build_bk_campaign')
        caller = _find_func(tree, '_emit_npstage_call')

        # build_bk_campaign accepts new_ids and behave.py passes it.
        arg_names = [a.arg for a in parent.args.args]
        self.assertIn('new_ids', arg_names)
        _, behave_tree = _parse('behave.py')
        bk_calls = [n for n in ast.walk(behave_tree)
                    if isinstance(n, ast.Call) and _is_name(n.func, 'build_bk_campaign')]
        self.assertEqual(len(bk_calls), 1)
        self.assertTrue(any(_is_name(a, 'new_ids') for a in bk_calls[0].args)
                        or any(kw.arg == 'new_ids' for kw in bk_calls[0].keywords))

        # _emit_npstage_call registers the returned id in new_ids and emits CallN(fac, be, stg, t, ctrl).
        new_id_adds = [n for n in ast.walk(caller)
                       if isinstance(n, ast.Call) and _is_attr(n.func, 'add') and _is_name(n.func.value, 'new_ids')]
        self.assertEqual(len(new_id_adds), 1)
        callns = _op_calls(caller, 'CallN')
        self.assertEqual(len(callns), 1)
        args_node = _kw_value(callns[0], 'args')
        self.assertIsInstance(args_node, ast.List)
        self.assertEqual([e.id for e in args_node.elts], ['fac', 'be', 'stg', 't', 'ctrl'])

        # Parent retains npc and lo guards, calls _emit_npstage_call inside guard = fb.try_(), and jumps to end.
        try_lines = sorted(n.lineno for n in ast.walk(parent)
                           if isinstance(n, ast.Call) and _is_attr(n.func, 'try_'))
        end_try_lines = sorted(n.lineno for n in ast.walk(parent)
                               if isinstance(n, ast.Call) and _is_attr(n.func, 'end_try'))
        call_lines = [n.lineno for n in ast.walk(parent)
                      if isinstance(n, ast.Call) and _is_name(n.func, '_emit_npstage_call')]
        self.assertEqual(len(call_lines), 1)
        call_line = call_lines[0]
        self.assertGreater(call_line, try_lines[0])
        self.assertLess(call_line, end_try_lines[0])

        npc_guards = [n for n in _op_calls(parent, 'JFalse')
                      if _is_name(_kw_value(n, 'cond'), 'npc')
                      and isinstance(_kw_value(n, 'offset'), ast.Constant)
                      and _kw_value(n, 'offset').value == 'np_war']
        lo_guards = [n for n in _op_calls(parent, 'JTrue')
                     if _is_name(_kw_value(n, 'cond'), 'lo')
                     and isinstance(_kw_value(n, 'offset'), ast.Constant)
                     and _kw_value(n, 'offset').value == 'end']
        self.assertTrue(any(n.lineno < call_line for n in npc_guards))
        self.assertTrue(any(n.lineno < call_line for n in lo_guards))
        end_jumps = [n for n in _op_calls(parent, 'JAlways')
                     if isinstance(_kw_value(n, 'offset'), ast.Constant)
                     and _kw_value(n, 'offset').value == 'end'
                     and n.lineno == call_line + 1]
        self.assertEqual(len(end_jumps), 1)

        # BC_TRACE does not overlap npst_* labels (bcpass markers stay identical).
        bc_trace = next(n.value for n in tree.body
                        if isinstance(n, ast.Assign)
                        and any(_is_name(t, 'BC_TRACE') for t in n.targets))
        trace_names = {e.value for e in bc_trace.elts if isinstance(e, ast.Constant)}
        self.assertFalse(any(name.startswith('npst_') for name in trace_names))

    def test_trap_src_stays_on_build_bk_campaign(self):
        from inject import _trap_src

        ns = {'_trap_src': _trap_src}
        src = (
            'def _emit_npstage():\n'
            '    return _trap_src()\n'
            'def _emit_npstage_call():\n'
            '    return _emit_npstage()\n'
            'def build_bk_campaign():\n'
            '    return _emit_npstage_call()\n'
        )
        exec(compile(src, str(_TOOLS / 'rules' / 'bkcamp' / '__init__.py'), 'exec'), ns)
        self.assertEqual(ns['build_bk_campaign'](), 'bkcamp.build_bk_campaign')


@unittest.skipUnless(_HAS_PROBE, 'requires work/data.original.cdb and backup/hlboot.dat')
class NpStage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from campaign_probe import Probe
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB (test_suite_memory.py)

    def _fresh_probe(self):
        p = copy.copy(self.p)
        p.maps = {i: {} for i in p.map_ids.values()}
        p.calls, p.handlers, p.logs, p.wars = [], {}, [], set()
        return p

    def _resolve_npstage_id(self, p):
        parent_id = p.frames['build_bk_campaign']['npstage']
        helper_id = p.frames['_emit_npstage']['fid']
        self.assertEqual(parent_id, helper_id)
        self.assertEqual(p.built[parent_id][0], 'bkcamp.build_bk_campaign')
        return parent_id

    def _do_action_results(self, cx):
        da = cx.fn('ent.Entity.doAction')
        ret_t = cx.code.types[da.type.value].definition.ret.value
        names = [c.name.resolve(cx.code) for c in cx.code.types[ret_t].definition.constructs]
        ok_idx = names.index('Success')
        bad_idx = next(i for i, n in enumerate(names) if i != ok_idx)
        return (ok_idx,), (bad_idx,)

    def _run_fixture(self, *, fac, base, stg, t=100.0, ctrl=None, days=0.0, via_parent=True,
                     npc=True, lo=False, move_ok=True, pre_maps=None, extra_handlers=None,
                     arm_parent_trap=False, stop_parent='tr_d'):
        from campaign_probe import Obj

        p = self._fresh_probe()
        ctrl = ctrl if ctrl is not None else Obj(aiOrders=Obj(orders=Obj(array=[])))
        npstage_id = self._resolve_npstage_id(p)
        cx = p.frames['_emit_npstage']['cx']
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=t)))
        if pre_maps:
            for name, entries in pre_maps.items():
                p.maps[p.map_ids[name]].update(entries)

        by_name = {n: f for f, n in p.names.items()}
        ok_res, bad_res = self._do_action_results(cx)
        do_actions = []

        def on_do_action(who, kind, arg, f):
            do_actions.append((who, kind, arg, f))
            return ok_res if move_ok else bad_res

        p.handlers[by_name['$HDiplomacy.getRemainingPeaceOfferingGracePeriod']] = lambda f, e: days
        p.handlers[by_name['ent.MobileEntity.get_pathGrid']] = lambda a: None
        p.handlers[by_name['ent.Entity.doAction']] = on_do_action
        if extra_handlers:
            for name_or_id, fn in extra_handlers.items():
                fid = by_name[name_or_id] if isinstance(name_or_id, str) else name_or_id
                p.handlers[fid] = fn

        helper_calls = []
        if via_parent:
            def run_helper(a_fac, a_be, a_stg, a_t, a_ctrl):
                helper_calls.append((a_fac, a_be, a_stg, a_t, a_ctrl))
                child = copy.copy(p)
                child.setup('_emit_npstage', fac=a_fac, be=a_be, stg=a_stg, t=a_t, ctrl=a_ctrl)
                child.maps = p.maps
                child.handlers = dict(p.handlers)
                child.logs = p.logs
                child.calls = p.calls
                child.wars = p.wars
                child.traps = []
                stop = child.run(0, {'npst_d'})
                self.assertEqual(stop, 'npst_d')
                return None

            p.handlers[npstage_id] = run_helper
            p.setup('build_bk_campaign', fac=fac, be=base, stg=stg, t=t, ctrl=ctrl,
                    npc=npc, lo=lo, step=0, tfac=fac)
            if arm_parent_trap:
                exc_reg, trap_label, _ = p.frame['guard']
                p.traps = [(p.fb.labels[trap_label], exc_reg)]
            stops = {stop_parent, 'np_war'} if stop_parent != 'np_war' else {'np_war'}
            stop = p.run('sg_ok', stops)
        else:
            p.setup('_emit_npstage', fac=fac, be=base, stg=stg, t=t, ctrl=ctrl)
            stop = p.run(0, {'npst_d'})

        return p, stop, helper_calls, do_actions, (ok_res, bad_res)

    def test_helper_boundary_and_parent_call_resolution(self):
        p = self._fresh_probe()
        npstage_id = self._resolve_npstage_id(p)

        parent_frame = p.frames['build_bk_campaign']
        helper_frame = p.frames['_emit_npstage']
        parent_fb, helper_fb = parent_frame['fb'], helper_frame['fb']

        # Exact caller types passed for (fac, be, stg, t, ctrl), returning void.
        want_args = [parent_fb.regs[parent_frame[n]] for n in ('fac', 'be', 'stg', 't', 'ctrl')]
        self.assertEqual(helper_fb.regs[:5], want_args)
        self.assertEqual(helper_fb.ret, helper_frame['cx'].t('void'))

        # Helper ends cleanly at npst_d -> Ret(void).
        done_pc = helper_fb.labels['npst_d']
        self.assertEqual(helper_fb.ops[done_pc + 1].op, 'Ret')
        self.assertEqual(helper_fb.ops[done_pc + 1].df['ret'].value, helper_frame['void'])

        # Parent calls npstage_id via CallN inside guard = fb.try_().
        call_pcs = [i for i, op in enumerate(parent_fb.ops)
                    if op.op == 'CallN' and op.df['fun'].value == npstage_id]
        self.assertEqual(len(call_pcs), 1)
        self.assertEqual(parent_fb.ops[call_pcs[0] + 1].op, 'JAlways')

        # Two emitted functions now share the diagnostic name `bkcamp.build_bk_campaign`.
        shared_name_ids = [fid for fid, info in p.built.items() if info[0] == 'bkcamp.build_bk_campaign']
        self.assertIn(npstage_id, shared_name_ids)
        self.assertGreaterEqual(len(shared_name_ids), 2)

    def test_parent_guards_and_exception_trap_propagation(self):
        from campaign_probe import Obj, Throw

        them = Obj(kind='Atreides')
        fac = Obj(kind='Fremen', armies=Obj(array=[]))
        base, stg = Obj(posx=0, posy=0, owner=them), Obj(posx=700, posy=0)

        # npc=False: jumps to np_war without calling the helper.
        p, stop, helper_calls, _, _ = self._run_fixture(
            fac=fac, base=base, stg=stg, via_parent=True, npc=False, lo=False)
        self.assertEqual(stop, 'np_war')
        self.assertEqual(helper_calls, [])

        # npc=True, lo=True (disrupt member at peace): skips helper, jumps to end -> bcpass.
        p, stop, helper_calls, _, _ = self._run_fixture(
            fac=fac, base=base, stg=stg, via_parent=True, npc=True, lo=True)
        self.assertEqual(stop, 'tr_d')
        self.assertEqual(helper_calls, [])
        self.assertEqual([r for r in p.logs if r.get('e') == 'bcamp'], [])
        bcpass = [r for r in p.logs if r.get('e') == 'bcpass']
        self.assertEqual(len(bcpass), 1)
        self.assertEqual(bcpass[0]['last'], 'pass')

        # Uncaught throw inside helper unwinds into parent's guard trap and still logs bcpass.
        def boom(entity):
            raise Throw('boom')

        p, stop, helper_calls, _, _ = self._run_fixture(
            fac=fac, base=base, stg=stg, via_parent=True, npc=True, lo=False,
            extra_handlers={'ent.Entity.get_owner': boom}, arm_parent_trap=True)
        self.assertEqual(stop, 'tr_d')
        self.assertEqual(len(helper_calls), 1)
        traps = [r for r in p.logs if r.get('e') == 'trap']
        self.assertEqual(len(traps), 1)
        self.assertEqual(traps[0]['src'], 'bkcamp.build_bk_campaign')
        self.assertEqual(traps[0]['err'], 'boom')
        bcpass = [r for r in p.logs if r.get('e') == 'bcpass']
        self.assertEqual(len(bcpass), 1)
        self.assertEqual(bcpass[0]['last'], 'pass')

    def test_absent_staging(self):
        from campaign_probe import Obj
        from rules import bkstate as bks

        for via_parent in (False, True):
            with self.subTest(via_parent=via_parent):
                them = Obj(kind='Atreides')
                army = Obj(posx=750, posy=0, free=True)
                fac = Obj(kind='Fremen', armies=Obj(array=[army]))
                base = Obj(posx=0, posy=0, owner=them)
                p, stop, helper_calls, do_actions, _ = self._run_fixture(
                    fac=fac, base=base, stg=None, days=1.0, via_parent=via_parent)
                self.assertEqual(stop, 'tr_d' if via_parent else 'npst_d')
                if via_parent:
                    self.assertEqual(len(helper_calls), 1)
                    self.assertIsNone(helper_calls[0][2])
                self.assertEqual(do_actions, [])
                self.assertEqual(p.maps[p.map_ids[bks.CLAIMED]], {})
                self.assertEqual(p.maps[p.map_ids['bcnm']], {})
                self.assertEqual(p.maps[p.map_ids['ourmv']], {})
                self.assertEqual(p.maps[p.map_ids['bcnr']], {})
                self.assertEqual(p.maps[p.map_ids['bcnw']], {fac: 100.0})
                rows = [r for r in p.logs if r.get('e') == 'bcamp']
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]['act'], 'nowar')
                self.assertEqual(rows[0]['n'], 0)
                self.assertIsNone(rows[0]['s'])
                self.assertIs(rows[0]['tgt'], base)
                self.assertEqual(rows[0]['tf'], 'Atreides')

    def test_no_armies(self):
        from campaign_probe import Obj
        from rules import bkstate as bks

        for days, want_act, map_key in ((0.0, 'nowar', 'bcnw'), (10.0, 'nrel', 'bcnr')):
            with self.subTest(days=days):
                them = Obj(kind='Atreides')
                fac = Obj(kind='Smugglers', armies=Obj(array=[]))
                base, stg = Obj(posx=0, posy=0, owner=them), Obj(posx=700, posy=0)
                p, stop, helper_calls, do_actions, _ = self._run_fixture(
                    fac=fac, base=base, stg=stg, days=days, via_parent=True)
                self.assertEqual(stop, 'tr_d')
                self.assertEqual(len(helper_calls), 1)
                self.assertEqual(do_actions, [])
                self.assertEqual(p.maps[p.map_ids[bks.CLAIMED]], {})
                self.assertEqual(p.maps[p.map_ids[map_key]], {fac: 100.0})
                rows = [r for r in p.logs if r.get('e') == 'bcamp']
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]['act'], want_act)
                self.assertEqual(rows[0]['n'], 0)
                if want_act == 'nrel':
                    self.assertEqual(rows[0]['na'], 0)
                    self.assertEqual(rows[0]['left'], int(days * bks.DAY))
                else:
                    self.assertIs(rows[0]['s'], stg)

    def test_release_during_long_peace(self):
        from campaign_probe import Obj
        from rules import bkstate as bks

        them = Obj(kind='Atreides')
        fac = Obj(kind='Smugglers')
        a_march = Obj(posx=300, posy=0, owner=fac, free=False)
        a_claimed = Obj(posx=720, posy=0, owner=fac, free=True)
        a_plain = Obj(posx=800, posy=0, owner=fac, free=True)
        fac['armies'] = Obj(array=[a_march, a_claimed, a_plain])
        base, stg = Obj(posx=0, posy=0, owner=them, mainBase=True), Obj(posx=700, posy=0)

        p, stop, helper_calls, do_actions, _ = self._run_fixture(
            fac=fac, base=base, stg=stg, days=10.0, via_parent=True,
            pre_maps={
                bks.CLAIMED: {a_march: 95.0, a_claimed: 96.0},
                bks.MARCH_GO: {a_march: 80.0},
                bks.MARCH_BASE: {a_march: base},
            })
        self.assertEqual(stop, 'tr_d')
        self.assertEqual(len(helper_calls), 1)
        self.assertEqual(do_actions, [])
        self.assertEqual(p.maps[p.map_ids[bks.CLAIMED]], {})
        self.assertEqual(p.maps[p.map_ids[bks.MARCH_GO]], {})
        self.assertEqual(p.maps[p.map_ids[bks.MARCH_BASE]], {})
        self.assertEqual(p.maps[p.map_ids[bks.MARCH_OUT]], {a_march: 80.0})
        self.assertEqual(p.maps[p.map_ids['bcnr']], {fac: 100.0})
        self.assertEqual(p.maps[p.map_ids['bcnw']], {})
        self.assertEqual(p.maps[p.map_ids['bcnm']], {})
        self.assertEqual(p.maps[p.map_ids['ourmv']], {})

        bcmem = [r for r in p.logs if r.get('e') == 'bcmem']
        self.assertEqual(len(bcmem), 1)
        self.assertIs(bcmem[0]['a'], a_march)
        self.assertEqual(bcmem[0]['act'], 'release')
        self.assertEqual(bcmem[0]['why'], 'peace')
        self.assertEqual(bcmem[0]['go'], 80)
        self.assertIs(bcmem[0]['tgt'], base)

        bcamp = [r for r in p.logs if r.get('e') == 'bcamp']
        self.assertEqual(len(bcamp), 1)
        self.assertEqual(bcamp[0]['act'], 'nrel')
        self.assertEqual(bcamp[0]['n'], 2)
        self.assertEqual(bcamp[0]['na'], 3)
        self.assertEqual(bcamp[0]['left'], int(10.0 * bks.DAY))

        bcpass = [r for r in p.logs if r.get('e') == 'bcpass']
        self.assertEqual(len(bcpass), 1)
        self.assertEqual(bcpass[0]['last'], 'pass')

    def test_short_grace_holds_near_and_recalls_far(self):
        from campaign_probe import Obj
        from rules import bkstate as bks

        them = Obj(kind='Atreides')
        fac = Obj(kind='Smugglers')
        a_near = Obj(posx=750, posy=0, owner=fac, free=True, life=1.0, supply=100, maxSupply=100, claim_ok=True)
        a_far = Obj(posx=1000, posy=0, owner=fac, free=True, life=1.0, supply=100, maxSupply=100, claim_ok=True)
        fac['armies'] = Obj(array=[a_near, a_far])
        base, stg = Obj(posx=0, posy=0, owner=them), Obj(posx=700, posy=0)

        p, stop, helper_calls, do_actions, (ok_res, _) = self._run_fixture(
            fac=fac, base=base, stg=stg, days=1.0, via_parent=True, move_ok=True)
        self.assertEqual(stop, 'tr_d')
        self.assertEqual(len(helper_calls), 1)
        self.assertEqual(p.maps[p.map_ids[bks.CLAIMED]], {a_near: 100.0, a_far: 100.0})
        self.assertEqual(p.maps[p.map_ids['bcnm']], {a_far: 100.0})
        self.assertEqual(p.maps[p.map_ids['ourmv']], {a_far: 100.0})
        self.assertEqual(p.maps[p.map_ids['bcnw']], {fac: 100.0})
        self.assertEqual(p.maps[p.map_ids['bcnr']], {})

        self.assertEqual(len(do_actions), 1)
        self.assertIs(do_actions[0][0], a_far)
        self.assertEqual(do_actions[0][1], 'Move')
        self.assertIs(do_actions[0][3], fac)

        dact = [r for r in p.logs if r.get('e') == 'dact']
        self.assertEqual(len(dact), 1)
        self.assertIs(dact[0]['a'], a_far)
        self.assertEqual(dact[0]['k'], 'Move')
        self.assertEqual(dact[0]['src'], 'bkcamp.build_bk_campaign')
        self.assertEqual(dact[0]['result'], ok_res)
        self.assertEqual((dact[0]['tx'], dact[0]['ty']), (700, 0))

        bcamp = [r for r in p.logs if r.get('e') == 'bcamp']
        self.assertEqual(len(bcamp), 1)
        self.assertEqual(bcamp[0]['act'], 'nowar')
        self.assertEqual(bcamp[0]['n'], 2)
        self.assertIs(bcamp[0]['s'], stg)
        self.assertIs(bcamp[0]['tgt'], base)

    def test_already_committed_marcher(self):
        from campaign_probe import Obj
        from rules import bkstate as bks
        from rules.thresholds import P_RALLY

        them = Obj(kind='Atreides')
        fac = Obj(kind='Smugglers')
        a_march = Obj(posx=400, posy=0, owner=fac, free=False, life=1.0, supply=100, maxSupply=100, claim_ok=True)
        a_rally = Obj(posx=740, posy=0, owner=fac, free=False, life=1.0, supply=100, maxSupply=100, claim_ok=True)
        fac['armies'] = Obj(array=[a_march, a_rally])
        base, stg = Obj(posx=0, posy=0, owner=them, mainBase=True), Obj(posx=700, posy=0)

        p, stop, helper_calls, do_actions, _ = self._run_fixture(
            fac=fac, base=base, stg=stg, days=1.0, via_parent=True,
            pre_maps={
                bks.CLAIMED: {a_march: 98.0, a_rally: 98.0},
                'tkp': {a_march: P_RALLY, a_rally: P_RALLY},
                'tkt': {a_march: 98.0, a_rally: 98.0},
                bks.MARCH_GO: {a_march: 80.0},
                bks.MARCH_BASE: {a_march: base},
                bks.GO: {base: 80.0},
                bks.PHASE: {base: 2},
            })
        self.assertEqual(stop, 'tr_d')
        self.assertEqual(len(helper_calls), 1)
        self.assertEqual(do_actions, [])
        # Committed marcher is untouched (not re-claimed, not moved, not released).
        self.assertEqual(p.maps[p.map_ids[bks.CLAIMED]][a_march], 98.0)
        self.assertEqual(p.maps[p.map_ids[bks.CLAIMED]][a_rally], 100.0)
        self.assertEqual(p.maps[p.map_ids[bks.MARCH_GO]], {a_march: 80.0})
        self.assertEqual(p.maps[p.map_ids[bks.MARCH_BASE]], {a_march: base})
        self.assertEqual(p.maps[p.map_ids[bks.MARCH_OUT]], {})
        self.assertEqual([r for r in p.logs if r.get('e') == 'bcmem'], [])
        self.assertEqual(p.maps[p.map_ids['bcnm']], {})
        self.assertEqual(p.maps[p.map_ids['ourmv']], {})

        bcamp = [r for r in p.logs if r.get('e') == 'bcamp']
        self.assertEqual(len(bcamp), 1)
        self.assertEqual(bcamp[0]['act'], 'nowar')
        self.assertEqual(bcamp[0]['n'], 1)

    def test_refused_move(self):
        from campaign_probe import Obj
        from rules import bkstate as bks

        them = Obj(kind='Atreides')
        fac = Obj(kind='Smugglers')
        a_far = Obj(posx=1000, posy=0, owner=fac, free=True, life=1.0, supply=100, maxSupply=100, claim_ok=True)
        fac['armies'] = Obj(array=[a_far])
        base, stg = Obj(posx=0, posy=0, owner=them), Obj(posx=700, posy=0)

        p, stop, helper_calls, do_actions, (_, bad_res) = self._run_fixture(
            fac=fac, base=base, stg=stg, days=1.0, via_parent=True, move_ok=False)
        self.assertEqual(stop, 'tr_d')
        self.assertEqual(len(helper_calls), 1)
        self.assertEqual(len(do_actions), 1)
        self.assertIs(do_actions[0][0], a_far)
        self.assertEqual(do_actions[0][1], 'Move')
        self.assertIs(do_actions[0][3], fac)

        # Refused Move must NOT stamp `ourmv`, while claim/throttle/nowar/dact stay recorded.
        self.assertEqual(p.maps[p.map_ids['ourmv']], {})
        self.assertEqual(p.maps[p.map_ids[bks.CLAIMED]], {a_far: 100.0})
        self.assertEqual(p.maps[p.map_ids['bcnm']], {a_far: 100.0})
        self.assertEqual(p.maps[p.map_ids['bcnw']], {fac: 100.0})

        dact = [r for r in p.logs if r.get('e') == 'dact']
        self.assertEqual(len(dact), 1)
        self.assertEqual(dact[0]['src'], 'bkcamp.build_bk_campaign')
        self.assertEqual(dact[0]['k'], 'Move')
        self.assertEqual(dact[0]['result'], bad_res)

        bcamp = [r for r in p.logs if r.get('e') == 'bcamp']
        self.assertEqual(len(bcamp), 1)
        self.assertEqual(bcamp[0]['act'], 'nowar')
        self.assertEqual(bcamp[0]['n'], 1)


if __name__ == '__main__':
    unittest.main()
