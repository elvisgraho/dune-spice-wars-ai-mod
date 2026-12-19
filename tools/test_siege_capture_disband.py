"""Contract tests for:
1. `rules/join.py` (`sengcut` enabled on neutral villages, skipped on sietches/renegade bases/main bases)
   + `strategypush.py` (`rc='sinc'` on `stop` rows recognized and not misreported as `siege_abandoned`).
2. `rules/tasks.py` (`_observe_capture` yields Patrol/Discovery and distant non-main-base Defense without
   logging `capconflict`; preserves main-base P_MAINBASE and close-by village Defense; `build_tasks_tick`
   iterates backwards over `units` so all hijacked armies yield in one pass).
3. `rules/solcarry.py` (`build_sol_balance` treats defenders near threatened owned villages, fighting units,
   and Defense-ordered armies as committed so idle/rear units are shed first, while still allowing cuts under
   persistent insolvency when no other cuts exist).

Pure-Python `strategypush` and AST/emitter contract tests always run (no `hlboot.dat` / `data.original.cdb`
required); Probe bytecode execution tests run whenever `backup/hlboot.dat` and `work/data.original.cdb`
are present.
"""
import ast
import unittest
from pathlib import Path

import strategypush as sp
import strategyreview as sr
from test_strategyreview import prep, race_rows, win

ROOT = Path(__file__).resolve().parent.parent


class Arr(list):
    """An ArrayObj stand-in: Reflect.field(it, 'array') returns the backing list."""

    def get(self, name):
        return self if name == 'array' else None


def _func_source(rel_path, fn_name):
    text = (ROOT / rel_path).read_text(encoding='utf-8')
    tree = ast.parse(text)
    lines = text.splitlines()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == fn_name:
            return '\n'.join(lines[node.lineno - 1:node.end_lineno]), node
    raise AssertionError(f'{fn_name} not found in {rel_path}')


class StrategypushSincContractTests(unittest.TestCase):
    def _review_with(self, extra):
        rows = race_rows(10.0, h=21000.0) + list(extra) + race_rows(200.0, h=21500.0) + [win(220.0)]
        return sr.review(prep(*rows))

    def test_sinc_stop_without_end_row_is_recognized_and_not_bad_action(self):
        tgt = {'id': 11, 'k': 'Village', 'o': None, 'p': 'NeutralV'}
        rows = [
            {'e': 'order', 'oid': 42, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'tgt': tgt, 'g': 50.0},
            {'e': 'stop', 'oid': 42, 'f': 'Fremen', 'src': 'AIUnits.unitMicroManagement', 'rc': 'sinc',
             'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'tgt': tgt, 'ph': 5, 'why': 'Cancel', 'g': 90.0},
        ]
        rev = self._review_with(rows)
        self.assertEqual(rev['push']['ledger']['Fremen'], [])
        cancels = [c for c in rev['push']['order_cancels'] if c['oid'] == 42]
        self.assertEqual(len(cancels), 1)
        self.assertEqual(cancels[0]['status'], 'observed')
        self.assertEqual(cancels[0]['stop_rc'], 'sinc')
        self.assertEqual(cancels[0]['observed_cause']['kind'], 'retreat_cancel')

    def test_not_a_bad_action_handles_stop_sinc_only(self):
        self.assertTrue(sp._not_a_bad_action({'e': 'stop', 'rc': 'sinc'}))
        self.assertFalse(sp._not_a_bad_action({'e': 'stop', 'rc': 'disengage'}))
        self.assertFalse(sp._not_a_bad_action({'e': 'stop', 'rc': None}))
        self.assertFalse(sp._not_a_bad_action({'e': 'stop', 'rc': '<none>'}))


class EmitterContractTests(unittest.TestCase):
    """Pure-Python contract checks on the rule emitters (no hlboot.dat / CastleDB needed)."""

    def test_join_sets_keepb_on_neutral_villages_but_not_strong_sites(self):
        src, _ = _func_source('tools/rules/join.py', 'build_siege_engage')
        i_strong = src.index("fb.label('strong')")
        i_nrb = src.index("fb.label('nrb')")
        i_ownv = src.index("fb.label('ownv')")
        i_owned = src.index("fb.label('owned')")
        strong_sec = src[i_strong:i_nrb]
        nrb_sec = src[i_nrb:i_ownv]
        ownv_sec = src[i_ownv:i_owned]
        self.assertNotIn('SIEGE_KEEP_BAR', strong_sec)
        self.assertIn('SIEGE_KEEP_BAR', nrb_sec)
        self.assertIn('SIEGE_KEEP_BAR', ownv_sec)

    def test_tasks_observe_capture_yields_distant_village_defense_and_skips_capconflict(self):
        src, node = _func_source('tools/rules/tasks.py', '_observe_capture')
        arg_names = [a.arg for a in node.args.args]
        self.assertIn('def_tgt', arg_names)
        self.assertEqual(len(node.args.defaults), 1)
        self.assertIsInstance(node.args.defaults[0], ast.Constant)
        self.assertIsNone(node.args.defaults[0].value)
        # Main-base defense and close-by village defense are preserved
        self.assertIn('P_MAINBASE', src)
        self.assertIn('LOCAL', src)
        self.assertIn('ent.Entity.getDistTo', src)
        # Yielding jumps to cap_done so resolved Patrol/Discovery/distant Defense do not log capconflict
        i_y = src.index("fb.label(yu + 'y')")
        i_n = src.index("fb.label(yu + 'n')")
        yield_sec = src[i_y:i_n]
        self.assertIn("_throttle(fb, b, cx, 'capyield', a, 30, 'cap_done')", yield_sec)
        self.assertIn("fb.op('JAlways', offset='cap_done')", yield_sec)

    def test_tasks_tick_resets_de_and_iterates_units_backwards(self):
        src, _ = _func_source('tools/rules/tasks.py', 'build_tasks_tick')
        self.assertIn("fb.op('Null', dst=de)", src)
        self.assertIn('def_tgt=de', src)
        self.assertIn("fb.op('JTrue', cond=cyd, offset='u')", src)

    def test_solcarry_protects_threatened_village_defenders_and_defense_orders(self):
        src, _ = _func_source('tools/rules/solcarry.py', 'build_sol_balance')
        self.assertIn("fb.get(fac, 'structures', 'array')", src)
        self.assertIn("helpers['threat']", src)
        self.assertIn("'isUnderSiege'", src)
        self.assertIn("'besiegingFaction'", src)
        self.assertIn("'ent.comp.SiegeComponent.getOccupierFaction'", src)
        self.assertIn("'ent.Entity.isFighting'", src)
        self.assertIn('DEFENSE', src)
        # Ensure AST parses cleanly and rule files stay under 1300 lines
        for rel in ('tools/rules/join.py', 'tools/rules/tasks.py', 'tools/rules/solcarry.py'):
            text = (ROOT / rel).read_text(encoding='utf-8')
            ast.parse(text)
            self.assertLessEqual(len(text.splitlines()), 1300, rel)


class ProbeBehaviorTests(unittest.TestCase):
    """Execute emitted bytecode for `_observe_capture` and `build_sol_balance` when `backup/hlboot.dat` is present."""

    @classmethod
    def setUpClass(cls):
        import os
        boot_file = ROOT / 'backup' / os.environ.get('AIMOD_TEST_BOOT', 'hlboot.dat')
        if not boot_file.is_file() or not (ROOT / 'work/data.original.cdb').is_file():
            raise unittest.SkipTest('backup/hlboot.dat or work/data.original.cdb not present in this worktree')
        from campaign_probe import Probe
        from rules.thresholds import DEFENSE, DISCOVERY, LOCAL, PATROL, P_DEFENSE, P_MAINBASE, REGROUP
        cls.DEFENSE, cls.DISCOVERY, cls.LOCAL = DEFENSE, DISCOVERY, LOCAL
        cls.PATROL, cls.P_DEFENSE, cls.P_MAINBASE, cls.REGROUP = PATROL, P_DEFENSE, P_MAINBASE, REGROUP
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _ids(self, p):
        ids = {}
        for i, n in p.names.items():
            ids.setdefault(n, i)
        return ids

    def _run_observe(self, kind, pr, army_pos=(0.0, 0.0), cap_pos=(15.0, 0.0), def_pos=(655.0, 0.0),
                     other_armies=1, def_tgt_none=False):
        from campaign_probe import Obj
        fac = Obj(kind='Harkonnen')
        cap_v = Obj(__uid=10, owner=None, posx=cap_pos[0], posy=cap_pos[1])
        def_v = None if def_tgt_none else Obj(__uid=20, owner=fac, posx=def_pos[0], posy=def_pos[1])
        a = Obj(__uid=1, posx=army_pos[0], posy=army_pos[1])
        extras = [Obj(__uid=2 + i) for i in range(other_armies)]
        units = Arr([a] + extras)
        order = Obj(__uid=500, units=units, unitPaths={}, phase=3, siegeAction=None,
                    orders=Obj(controller=Obj(owner=fac)))
        p = self.p.setup('_observe_capture', a=a, fac=fac, o=order, pr=float(pr), t=100.0,
                         targets={a: cap_v}, kind=kind, yielded=False, def_tgt=def_v)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.maps[p.map_ids['bcmc']][a] = 99.0
        p.maps[p.map_ids['bcfan']][fac] = cap_v
        p.maps[p.map_ids['bcffv']][cap_v] = fac
        stopped = []
        ids = self._ids(p)
        p.handlers = {
            ids['hl.types.ArrayObj.remove']: lambda arr, x: (arr.remove(x) or True) if x in arr else False,
            ids['logic.ai.AIOrder.removeAbilitiesOfUnit']: lambda o, u: None,
            ids['logic.ai.AIOrder.stop']: lambda o, reason: stopped.append(o),
        }
        p.logs = []
        stop = p.run('cap_check', {'cap_done'})
        self.assertEqual(stop, 'cap_done')
        return p.regs[p.frame['yielded']], a in units, stopped, p.logs

    def test_observe_capture_yields_patrol_and_discovery_without_capconflict(self):
        for kind in (self.PATROL, self.DISCOVERY):
            with self.subTest(kind=kind):
                yielded, still_in, _, logs = self._run_observe(kind, self.P_DEFENSE)
                self.assertTrue(yielded)
                self.assertFalse(still_in)
                self.assertTrue(any(e.get('e') == 'capyield' and e.get('ot') == kind for e in logs))
                self.assertFalse(any(e.get('e') == 'capconflict' for e in logs))

    def test_observe_capture_yields_distant_village_defense_but_preserves_mainbase_and_close_defense(self):
        # Distant non-main-base village defense (655 away vs 15 from capture target): yields cleanly
        yielded, still_in, _, logs = self._run_observe(self.DEFENSE, self.P_DEFENSE, cap_pos=(15.0, 0.0), def_pos=(655.0, 0.0))
        self.assertTrue(yielded)
        self.assertFalse(still_in)
        self.assertTrue(any(e.get('e') == 'capyield' and e.get('ot') == self.DEFENSE for e in logs))
        self.assertFalse(any(e.get('e') == 'capconflict' for e in logs))

        # Main-base defense (P_MAINBASE): never yielded regardless of distance
        yielded, still_in, _, _ = self._run_observe(self.DEFENSE, self.P_MAINBASE, cap_pos=(15.0, 0.0), def_pos=(655.0, 0.0))
        self.assertFalse(yielded)
        self.assertTrue(still_in)

        # Close-by village defense (<= LOCAL): never yielded
        yielded, still_in, _, _ = self._run_observe(self.DEFENSE, self.P_DEFENSE, cap_pos=(15.0, 0.0), def_pos=(self.LOCAL - 50.0, 0.0))
        self.assertFalse(yielded)
        self.assertTrue(still_in)

        # Army closer to defended village than to capture target: never yielded
        yielded, still_in, _, _ = self._run_observe(self.DEFENSE, self.P_DEFENSE, cap_pos=(450.0, 0.0), def_pos=(self.LOCAL + 50.0, 0.0))
        self.assertFalse(yielded)
        self.assertTrue(still_in)

    def _run_sol_balance(self, armies, structures=(), orders=(), threat_by_struct=None, net=-25.0, stock=-100.0):
        from campaign_probe import Obj
        p = self.p.setup('build_sol_balance')
        ids = self._ids(p)
        ups = {a: {13: 5.0, 1: 10.0} for a in armies}
        fac = Obj(kind='Smugglers', armies=Obj(array=Arr(armies)),
                  structures=Obj(array=Arr(list(structures))),
                  aiController=Obj(aiOrders=Obj(orders=Arr(list(orders)))))
        gone = []
        p.logs = []
        tmap = dict(threat_by_struct or {})
        p.handlers = {
            ids['ent.Faction.getCachedResNetProd']: lambda f, i: net,
            ids['ent.Faction.getResource']: lambda f, i: stock,
            ids['ent.Entity.getUpkeep']: lambda a, i, nul: ups[a][i],
            ids['hl.types.ArrayObj.remove']: lambda arr, x: arr.remove(x),
            ids['ent.Unit.disband']: lambda a: gone.append(a) or 1,
            ids['logic.ai.ResourceManager.checkManpower']: lambda rm: None,
            p.frame['helpers']['threat']: lambda f, ent, r: float(tmap.get(ent, 0.0)),
        }
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.regs.update({0: Obj(controller=Obj(owner=fac))})
        self.assertEqual(p.run(0, {'orig'}), 'orig')
        return gone

    def test_sol_balance_sheds_idle_rear_before_threatened_village_defender_and_still_cuts_if_alone(self):
        from campaign_probe import Obj
        foe = Obj(kind='Harkonnen')
        qafdud = Obj(__uid=1, mainBase=False, posx=1000.0, posy=0.0,
                     siege=Obj(isUnderSiege=True, besiegingFaction=foe, occupier=None))
        safe_v = Obj(__uid=2, mainBase=False, posx=0.0, posy=0.0, siege=None)
        # Defender has LOWER power than rear unit so without protection it would be cut first
        defender = Obj(__uid=101, power=1000.0, posx=1020.0, posy=0.0)
        rear = Obj(__uid=102, power=5000.0, posx=10.0, posy=0.0)
        gone = self._run_sol_balance([defender, rear], structures=[qafdud, safe_v], net=-5.0, stock=-10.0)
        self.assertEqual(gone, [rear])

        # Also protected when village has visible nearby threat > 0 (before siege starts)
        threat_v = Obj(__uid=3, mainBase=False, posx=1000.0, posy=0.0, siege=None)
        gone2 = self._run_sol_balance([defender, rear], structures=[threat_v, safe_v],
                                      threat_by_struct={threat_v: 50000.0}, net=-5.0, stock=-10.0)
        self.assertEqual(gone2, [rear])

        # Also protected when in a Defense order before REGROUP
        def_ord = Obj(phase=self.REGROUP - 1, type=(self.DEFENSE, safe_v), units=Arr([defender]))
        gone3 = self._run_sol_balance([defender, rear], structures=[safe_v], orders=[def_ord], net=-5.0, stock=-10.0)
        self.assertEqual(gone3, [rear])

        # Persistent insolvency with no idle/rear units left: still cuts defender so debt can be resolved
        gone4 = self._run_sol_balance([defender], structures=[qafdud], net=-5.0, stock=-10.0)
        self.assertEqual(gone4, [defender])


if __name__ == '__main__':
    unittest.main()
